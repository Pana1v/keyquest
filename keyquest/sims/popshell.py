"""Pop Shell (GNOME tiling extension) on one monitor, tile-by-default on, gaps 0, active hint on.

Behaviour follows the extension source (tiling.js, auto_tiler.js, forest.js, fork.js, focus.js):
- Windows live in a binary tree of forks. Logic runs on a fixed 100x28 grid, render() scales it.
- Normal mode: focus, float, orientation, stacking. Adjust mode (tile-enter): move, resize, swap,
  orientation, stacking, accept, reject. Each mode's keys are off in the other mode.
- Move and resize edit the tree immediately; only swap and floating-window changes wait for accept.
- Escape only leaves adjust mode. A pending swap survives it (exit() never clears swap_window).
"""
import math

from keyquest import keys

from . import base

W, H = 100, 28
SIDE_MIN_W, SIDE_MIN_H = 4, 3
PCT_STEP, PCT_MIN, PCT_MAX = 10 / 3, 10, 90  # source resizes 64px of a 1920px screen per press
FLOAT_STEP_X, FLOAT_STEP_Y = 3, 2        # one overlay grid unit
FLOAT_MIN_W, FLOAT_MIN_H = 6, 4

APPS = {
    "Terminator": ("dev@robot1: ~/rover_ws", [
        "$ colcon build --packages-select rover_bringup",
        "Starting >>> rover_bringup",
        "Finished <<< rover_bringup [4.2s]",
        "$ ros2 launch rover_bringup nav2.launch.py",
        "[controller_server]: Configuring controller 'FollowPath'",
        "[controller_server]: Created MPPI controller",
    ]),
    "Brave": ("MPPI Controller - Nav2 - Brave", [
        "Nav2 documentation",
        "MPPI Controller",
        "  Parameters: motion_model, batch_size,",
        "  time_steps, vx_max, critics",
    ]),
    "VS Code": ("nav2_params.yaml - rover_ws - Visual Studio Code", [
        "controller_server:",
        "  ros__parameters:",
        "    FollowPath:",
        "      plugin: nav2_mppi_controller::MPPIController",
        "      batch_size: 2000",
    ]),
    "Foxglove": ("nav_run_0412.mcap - Foxglove", [
        "3D  /tf  /scan  /odom",
        "/cmd_vel  vx 0.42 vy 0.00 wz 0.05",
        "Playback 00:01:12 / 00:04:30",
    ]),
    "Obsidian": ("Daily note - Obsidian", [
        "# 2026-12-14",
        "- [ ] review fix/odom-drift",
        "- [ ] re-record nav_run bag",
    ]),
}

# direction -> (is the candidate on that side, candidate edge, focused edge)
DIRS = {
    "left": (lambda a, f: a[0] < f[0], "e", "w"),
    "right": (lambda a, f: a[0] > f[0], "w", "e"),
    "up": (lambda a, f: a[1] < f[1], "s", "n"),
    "down": (lambda a, f: a[1] > f[1], "n", "s"),
}
GROWS = ("right", "down")


def edge(r, side):
    x, y, w, h = r
    return {"w": (x, y + h / 2), "e": (x + w, y + h / 2), "n": (x + w / 2, y), "s": (x + w / 2, y + h)}[side]


def dist(a, b):
    return math.hypot(a[0] - b[0], 2 * (a[1] - b[1]))  # a cell is about twice as tall as wide


def orient_for(r):
    return "H" if r[2] > 2 * r[3] else "V"


def build(spec):
    if isinstance(spec, str):
        return spec
    o, pct, left, right = spec
    return {"o": o, "pct": pct, "l": build(left), "r": build(right), "tog": 0}


def same(a, b):
    return a is b or (isinstance(a, str) and a == b)


def sig(node):
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    return f"{node['o']}({sig(node['l'])},{sig(node['r'])})"


def swap_leaves(node, a, b):
    if isinstance(node, str):
        return b if node == a else a if node == b else node
    node["l"], node["r"] = swap_leaves(node["l"], a, b), swap_leaves(node["r"], a, b)
    return node


class PopShellSim(base.Sim):
    tool = "popshell"
    HANDLERS = {
        "focus-left": "h_focus", "focus-right": "h_focus", "focus-up": "h_focus", "focus-down": "h_focus",
        "tile-move-left": "h_move", "tile-move-right": "h_move", "tile-move-up": "h_move", "tile-move-down": "h_move",
        "tile-resize-left": "h_resize", "tile-resize-right": "h_resize",
        "tile-resize-up": "h_resize", "tile-resize-down": "h_resize",
        "tile-swap-left": "h_swap", "tile-swap-right": "h_swap", "tile-swap-up": "h_swap", "tile-swap-down": "h_swap",
        "tile-enter": "enter", "tile-accept": "accept", "tile-reject": "reject",
        "tile-orientation": "orient_normal", "management-orientation": "orient_adjust",
        "toggle-floating": "h_float", "toggle-stacking-global": "stack_normal", "toggle-stacking": "stack_adjust",
    }

    def setup(self, start):
        self.tree = build(start.get("tree", ["H", 50, "Terminator", ["V", 50, "Brave", "VS Code"]]))
        self.floats = {n: list(r) for n, r in start.get("floating", {}).items()}
        self.stacked = set(start.get("stacked", []))
        self.focus = start.get("focus") or next(iter(self.rects()))
        self.prev = None     # window focused before the current one, where re-tiling attaches
        self.mode = "normal"
        self.swap_with = None     # pending swap partner
        self.ov = None       # adjust-mode overlay rect

    # ---- geometry ----
    def _lay(self, node, r, out):
        if node is None:
            return
        out[node if isinstance(node, str) else id(node)] = r
        if isinstance(node, str):
            return
        x, y, w, h = r
        if node["o"] == "H":
            lw = min(max(round(w * node["pct"] / 100), SIDE_MIN_W), w - SIDE_MIN_W)
            self._lay(node["l"], (x, y, lw, h), out)
            self._lay(node["r"], (x + lw, y, w - lw, h), out)
            return
        lh = min(max(round(h * node["pct"] / 100), SIDE_MIN_H), h - SIDE_MIN_H)
        self._lay(node["l"], (x, y, w, lh), out)
        self._lay(node["r"], (x, y + lh, w, h - lh), out)

    def layout(self):
        out = {}
        self._lay(self.tree, (0, 0, W, H), out)
        return out

    def rects(self):
        out = {k: v for k, v in self.layout().items() if isinstance(k, str)}
        out.update({n: tuple(r) for n, r in self.floats.items()})
        return out

    def _node_rect(self, node):
        return self.layout()[node if isinstance(node, str) else id(node)]

    def _neighbor(self, frm, d, tiled_only=False):
        """Closest window past frm's edge; ties go to the first window, like the extension's sort."""
        rects = self.rects()
        test, cand_side, from_side = DIRS[d]
        best = None
        for name, r in rects.items():
            if name == frm or not test(r, rects[frm]) or (tiled_only and name in self.floats):
                continue
            dd = dist(edge(r, cand_side), edge(rects[frm], from_side))
            if best is None or dd < best[0]:
                best = (dd, name)
        return best[1] if best else None

    # ---- tree edits ----
    def _forks(self, node=None):
        node = self.tree if node is None else node
        if not isinstance(node, dict):
            return
        yield node
        yield from self._forks(node["l"])
        yield from self._forks(node["r"])

    def _parent(self, node):
        return next((f for f in self._forks() if same(f["l"], node) or same(f["r"], node)), None)

    def _replace(self, old, new):
        if same(self.tree, old):
            self.tree = new
            return
        parent = self._parent(old)
        parent["l" if same(parent["l"], old) else "r"] = new

    def _detach(self, name):
        parent = self._parent(name)
        if parent is None:
            self.tree = None
            return
        self._replace(parent, parent["r"] if same(parent["l"], name) else parent["l"])

    def _attach_to(self, onto, name, src=None):
        """Split onto's cell; src (the mover's old rect) puts it on the nearer half, like place_by_keyboard."""
        x, y, w, h = r = self._node_rect(onto)
        o = orient_for(r)
        node = {"o": o, "pct": 50, "l": onto, "r": name, "tog": 0}
        if src:
            halves = ((x, y, w // 2, h), (x + w // 2, y, w - w // 2, h)) if o == "H" else \
                     ((x, y, w, h // 2), (x, y + h // 2, w, h - h // 2))
            origin = (src[0] + src[2] / 2, src[1] + src[3] / 2)
            near = [min(dist(origin, edge(half, s)) for s in "wnes") for half in halves]
            if near[0] < near[1]:
                node["l"], node["r"] = name, onto
        self._replace(onto, node)

    def _attach_workspace(self, name):
        if self.tree is None:
            self.tree = name
        elif isinstance(self.tree, str):
            self.tree = {"o": orient_for((0, 0, W, H)), "pct": 50, "l": self.tree, "r": name, "tog": 0}
        else:
            left = self.tree["l"]
            self.tree["l"] = {"o": orient_for(self._node_rect(left)), "pct": 50, "l": left, "r": self.tree["r"], "tog": 0}
            self.tree["r"] = name

    def _rebalance(self, fork):
        for side in ("l", "r"):
            child = fork[side]
            if isinstance(child, dict):
                child["o"] = orient_for(self._node_rect(child))
                self._rebalance(child)

    # ---- helpers ----
    def _set_focus(self, name):
        if name != self.focus:
            self.prev = self.focus
            self.focus = name

    def _dir(self, seq, prefix):
        act = next(a for a in self.km.actions_for(seq) if a.startswith(prefix))
        return act.rsplit("-", 1)[1]

    def _only(self, mode):
        if self.mode == mode:
            return True
        enter = keys.pretty(self.km.keys("tile-enter")[0])
        self.toast = "Press Esc or Enter to leave adjust mode first" if mode == "normal" else f"Press {enter} to adjust first"
        return False

    def _sync_ov(self):
        self.ov = list(self.rects()[self.focus])

    # ---- normal mode ----
    def h_focus(self, seq):
        if not self._only("normal"):
            return
        target = self._neighbor(self.focus, self._dir(seq, "focus-"))
        if target:
            self._set_focus(target)

    def h_float(self, seq):
        if not self._only("normal"):
            return
        name = self.focus
        if name not in self.floats:
            self.floats[name] = list(self.rects()[name])
            self._detach(name)
            return
        self._unfloat()

    def _orient(self):
        parent = self._parent(self.focus)
        if self.focus in self.floats or parent is None:
            return
        parent["o"] = "V" if parent["o"] == "H" else "H"
        if parent["tog"] == 1:
            parent["l"], parent["r"] = parent["r"], parent["l"]
            parent["tog"] = 0
        else:
            parent["tog"] += 1
        self._rebalance(parent)

    def orient_normal(self, seq):
        if self._only("normal"):
            self._orient()

    def _stack(self):
        if self.focus in self.floats:
            self._unfloat()
        self.stacked ^= {self.focus}

    def _unfloat(self):
        del self.floats[self.focus]
        if self.prev and self.prev not in self.floats:
            self._attach_to(self.prev, self.focus)
        else:
            self._attach_workspace(self.focus)

    def stack_normal(self, seq):
        if self._only("normal"):
            self._stack()

    # ---- adjust mode ----
    def enter(self, seq):
        if self.mode == "adjust":
            return
        self.mode = "adjust"
        self._sync_ov()

    def reject(self, seq):
        if self._only("adjust"):
            self.mode, self.ov = "normal", None

    def accept(self, seq):
        if not self._only("adjust"):
            return
        a, b = self.swap_with, self.focus
        if a is not None:
            if a != b and a not in self.floats and b not in self.floats:
                self.tree = swap_leaves(self.tree, a, b)
                sa, sb = a in self.stacked, b in self.stacked
                self.stacked -= {a, b}
                self.stacked |= ({b} if sa else set()) | ({a} if sb else set())
        elif b in self.floats:
            self.floats[b] = list(self.ov)
        self.swap_with = None
        self.mode, self.ov = "normal", None

    def h_move(self, seq):
        if not self._only("adjust"):
            return
        d = self._dir(seq, "tile-move-")
        name = self.focus
        if name in self.floats:
            self.swap_with = None  # the source drops a pending swap on a floating move
            x, y, w, h = self.ov
            dx, dy = {"left": (-FLOAT_STEP_X, 0), "right": (FLOAT_STEP_X, 0), "up": (0, -FLOAT_STEP_Y), "down": (0, FLOAT_STEP_Y)}[d]
            self.ov = [min(max(x + dx, 0), W - w), min(max(y + dy, 0), H - h), w, h]
            return
        if name in self.stacked:
            self.stacked.discard(name)  # a stack of one just unstacks
            return
        target = self._neighbor(name, d, tiled_only=True)
        if target is None:
            return
        parent = self._parent(name)
        if parent is not None and (same(parent["l"], target) or same(parent["r"], target)):
            parent["l"], parent["r"] = parent["r"], parent["l"]
        else:
            src = self.rects()[name]
            self._detach(name)
            self._attach_to(target, name, src)
        self._sync_ov()

    def h_resize(self, seq):
        if not self._only("adjust"):
            return
        d = self._dir(seq, "tile-resize-")
        grow = d in GROWS
        name = self.focus
        if name in self.floats:
            self.swap_with = None
            x, y, w, h = self.ov
            if d in ("left", "right"):
                w = min(max(w + (FLOAT_STEP_X if grow else -FLOAT_STEP_X), FLOAT_MIN_W), W - x)
            else:
                h = min(max(h + (FLOAT_STEP_Y if grow else -FLOAT_STEP_Y), FLOAT_MIN_H), H - y)
            self.ov = [x, y, w, h]
            return
        axis = "H" if d in ("left", "right") else "V"
        child = name
        while (fork := self._parent(child)) is not None:
            if fork["o"] == axis:
                step = PCT_STEP if grow == same(fork["l"], child) else -PCT_STEP
                fork["pct"] = min(max(fork["pct"] + step, PCT_MIN), PCT_MAX)
                break
            child = fork
        self._sync_ov()

    def h_swap(self, seq):
        if not self._only("adjust"):
            return
        target = self._neighbor(self.swap_with or self.focus, self._dir(seq, "tile-swap-"))
        if target is None:
            return
        self.swap_with = target
        self.ov = list(self.rects()[target])

    def orient_adjust(self, seq):
        if self._only("adjust"):
            self._orient()
            self._sync_ov()

    def stack_adjust(self, seq):
        if self._only("adjust"):
            self._stack()

    # ---- state ----
    def facts(self):
        f = {"focus": self.focus, "mode": self.mode, "layout": sig(self.tree),
             "floating": sorted(self.floats), "stacked": sorted(self.stacked)}
        f.update({f"width:{n}": r[2] for n, r in self.rects().items()})
        return f

    # ---- render ----
    def render(self, cols, rows):
        sh = rows - 2
        grid = [[(" ", "fg")] * cols for _ in range(sh)]

        def fit(r):
            x0, y0 = round(r[0] * cols / W), round(r[1] * sh / H)
            return x0, y0, round((r[0] + r[2]) * cols / W) - x0, round((r[1] + r[3]) * sh / H) - y0

        def blit(x, y, block):
            for dy, row in enumerate(block):
                col = x
                for text, style in row:
                    for ch in text:
                        if 0 <= y + dy < sh and 0 <= col < cols:
                            grid[y + dy][col] = (ch, style)
                        col += 1

        rects = self.rects()
        for name in sorted(rects, key=lambda n: (n in self.floats, n == self.focus)):
            x, y, w, h = fit(rects[name])
            if w < 3 or h < 2:
                continue
            title, lines = APPS.get(name, (name, []))
            body = [[(" " + ln, "fg")] for ln in lines]
            if name in self.stacked:
                body.insert(0, [(f" [{name}] ", "hl")])
            blit(x, y, base.box(title, body, w, h, active=name == self.focus))

        if self.mode == "adjust" and self.ov:
            x, y, w, h = fit(self.ov)
            for yy in range(max(y, 0), min(y + h, sh)):
                for xx in range(max(x, 0), min(x + w, cols)):
                    grid[yy][xx] = (grid[yy][xx][0], "sel")

        out = [base.pad([(" Activities", "fg"), ("    1  2  3", "dim"), ("          Mon 14 Dec  14:03", "dim")], cols)]
        for line in grid:
            row = []
            for ch, style in line:
                if row and row[-1][1] == style:
                    row[-1] = (row[-1][0] + ch, style)
                else:
                    row.append((ch, style))
            out.append(row)
        if self.mode == "adjust":
            accept, reject = (keys.pretty(self.km.keys(a)[0]) for a in ("tile-accept", "tile-reject"))
            out.append(base.pad([(" ADJUST ", "accent"), (f" {self.focus}   {accept} accept, {reject} leave", "fg")], cols))
        else:
            out.append(base.pad([], cols))
        return out


SIM = PopShellSim
