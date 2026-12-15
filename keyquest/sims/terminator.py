"""Terminator 2.1.5 window: tabs, a tree of splits, broadcast.

Verified in terminatorlib (container.py, paned.py, window.py, util.py, titlebar.py):
  split_horiz -> VPaned: panes stacked top/bottom. split_vert -> HPaned: side by side.
  The new pane is the second child and takes focus.
  go_<dir> unzooms first, then picks the nearest pane fully in that direction (edges inclusive,
  ties broken by the cursor position, else first in tree order). go_next/prev and cycle_* walk the
  breadth-first pane list (terminals of a container before its sub-containers) and wrap. Tab switching wraps and unzooms. A new tab is appended and focused.
  Zoom only hides the notebook; splitting, closing and tab changes unzoom first.
  Broadcast "all" sends typed keys to every pane of every tab; the focused title bar stays
  "transmit", the others turn "receive". The start mode is "group" (broadcast_default), which only
  fans out to panes that share a group; group_all puts every pane in one, ungroup_all undoes it.
Not verified: tab focus after closing a tab (GTK notebook: next page, else previous),
  new-pane sizes (half the parent, one cell handle), tmux status text.
"""
from . import base

W, H = 180, 45           # virtual window in cells, so geometry does not depend on the preview size
HANDLE = 1
CELL_W, CELL_H = 9, 20   # split_auto compares pixels, not cells
TITLE_BASE = 0x3f2a9c10
AXES = {"split_horiz": "stack", "split_vert": "side"}


class TerminatorSim(base.Sim):
    tool = "terminator"
    HANDLERS = {
        "split_horiz": "split_stack", "split_vert": "split_side", "split_auto": "split_auto",
        "close_term": "close_pane", "toggle_zoom": "zoom",
        "go_left": "go_left", "go_right": "go_right", "go_up": "go_up", "go_down": "go_down",
        "go_next": "go_next", "cycle_next": "go_next", "go_prev": "go_prev", "cycle_prev": "go_prev",
        "new_tab": "new_tab", "next_tab": "next_tab", "prev_tab": "prev_tab",
        "resize_left": "resize_left", "resize_right": "resize_right",
        "resize_up": "resize_up", "resize_down": "resize_down",
        "broadcast_all": "broadcast_all", "broadcast_off": "broadcast_off",
        "group_all": "group_all", "ungroup_all": "ungroup_all",
    }

    def press(self, c):
        if self.closed:
            return ("unbound", c)
        return super().press(c)

    def setup(self, start):
        self.count = 0
        self.zoomed = False
        self.zooms = 0
        self.closed = False
        self.broadcast = "group"
        self.fanned = False
        self.tabs = [self._tab(spec) for spec in start.get("tabs", ["~/rover_ws"])]
        self.cur = start.get("active_tab", 1) - 1
        leaves = list(self._rects(self.tabs[self.cur]))
        self.tabs[self.cur]["active"] = leaves[start.get("focus", 0)]

    # ---- tree ----
    def _leaf(self, cwd):
        self.count += 1
        return {"id": self.count, "cwd": cwd, "hist": [], "line": "", "grp": False}

    def _node(self, spec, w, h):
        if isinstance(spec, str):
            return self._leaf(spec)
        axis, (a, b) = next(iter(spec.items()))
        pos = ((w if axis == "side" else h) - HANDLE) // 2
        aw, ah, bw, bh = (pos, h, w - pos - HANDLE, h) if axis == "side" else (w, pos, w, h - pos - HANDLE)
        return {"axis": axis, "pos": pos, "a": self._node(a, aw, ah), "b": self._node(b, bw, bh)}

    def _tab(self, spec):
        root = self._node(spec, W, H)
        return {"root": root, "active": next(iter(self._leaves(root)))}

    def _leaves(self, node):
        if "axis" not in node:
            return {node["id"]: node}
        return {**self._leaves(node["a"]), **self._leaves(node["b"])}

    def _rects(self, tab):
        out = {}

        def walk(node, x, y, w, h):
            if "axis" not in node:
                out[node["id"]] = (x, y, w, h)
                return
            pos = node["pos"]
            if node["axis"] == "side":
                walk(node["a"], x, y, pos, h)
                walk(node["b"], x + pos + HANDLE, y, w - pos - HANDLE, h)
                return
            walk(node["a"], x, y, w, pos)
            walk(node["b"], x, y + pos + HANDLE, w, h - pos - HANDLE)

        walk(tab["root"], 0, 0, W, H)
        return out

    def _bfs(self, tab):
        # mirrors terminatorlib enumerate_descendants: a popped container adds its terminals
        # at once and queues its sub-containers
        order, queue = [], [tab["root"]]
        if "axis" not in queue[0]:
            return [queue[0]["id"]]
        while queue:
            for kid in (queue[0]["a"], queue[0]["b"]):
                if "axis" in kid:
                    queue.append(kid)
                    continue
                order.append(kid["id"])
            queue.pop(0)
        return order

    def _parent(self, node, target):
        if "axis" not in node:
            return None
        if node["a"] is target or node["b"] is target:
            return node
        return self._parent(node["a"], target) or self._parent(node["b"], target)

    def _swap(self, tab, old, new):
        parent = self._parent(tab["root"], old)
        if parent is None:
            tab["root"] = new
            return
        parent["a" if parent["a"] is old else "b"] = new

    @property
    def tab(self):
        return self.tabs[self.cur]

    @property
    def pane(self):
        return self._leaves(self.tab["root"])[self.tab["active"]]

    def _unzoom(self):
        self.zoomed = False

    # ---- actions ----
    def _split(self, axis):
        self._unzoom()
        old, tab = self.pane, self.tab
        _, _, w, h = self._rects(tab)[old["id"]]
        new = self._leaf(old["cwd"])
        size = w if axis == "side" else h
        self._swap(tab, old, {"axis": axis, "pos": (size - HANDLE) // 2, "a": old, "b": new})
        tab["active"] = new["id"]

    def split_stack(self, seq):
        self._split("stack")

    def split_side(self, seq):
        self._split("side")

    def split_auto(self, seq):
        _, _, w, h = self._rects(self.tab)[self.pane["id"]]
        self._split("side" if w * CELL_W > h * CELL_H else "stack")

    def close_pane(self, seq):
        self._unzoom()
        tab, old = self.tab, self.pane
        parent = self._parent(tab["root"], old)
        if parent is None:
            self._close_tab()
            return
        sibling = parent["b"] if parent["a"] is old else parent["a"]
        self._swap(tab, parent, sibling)
        tab["active"] = next(iter(self._leaves(sibling)))

    def _close_tab(self):
        del self.tabs[self.cur]
        if not self.tabs:
            self.closed = True
            return
        self.cur = min(self.cur, len(self.tabs) - 1)

    def zoom(self, seq):
        if self.zoomed:
            self.zoomed = False
            return
        if len(self.tabs) == 1 and len(self._rects(self.tab)) == 1:
            return
        self.zoomed = True
        self.zooms += 1

    def _go(self, direction):
        self._unzoom()
        tab = self.tab
        rects = self._rects(tab)
        if len(rects) <= 1:
            return
        x, y, w, h = rects[tab["active"]]
        edge, p1, p2 = {"left": (x, y, y + h), "right": (x + w, y, y + h),
                        "up": (y, x, x + w), "down": (y + h, x, x + w)}[direction]
        offsets = {}
        for i, (rx, ry, rw, rh) in rects.items():
            if i == tab["active"]:
                continue
            if direction == "left" and rx + rw <= edge and ry <= p2 and ry + rh >= p1:
                offsets[i] = edge - (rx + rw)
            elif direction == "right" and rx >= edge and ry <= p2 and ry + rh >= p1:
                offsets[i] = rx - edge
            elif direction == "up" and ry + rh <= edge and rx <= p2 and rx + rw >= p1:
                offsets[i] = edge - (ry + rh)
            elif direction == "down" and ry >= edge and rx <= p2 and rx + rw >= p1:
                offsets[i] = ry - edge
        if not offsets:
            return
        best = min(offsets.values())
        winners = [i for i, d in offsets.items() if d == best]
        cx, cy = x + w / 2, y + h / 2
        for i in winners:
            rx, ry, rw, rh = rects[i]
            inside = ry <= cy <= ry + rh if direction in ("left", "right") else rx <= cx <= rx + rw
            if inside:
                tab["active"] = i
                return
        tab["active"] = winners[0]

    def go_left(self, seq):
        self._go("left")

    def go_right(self, seq):
        self._go("right")

    def go_up(self, seq):
        self._go("up")

    def go_down(self, seq):
        self._go("down")

    def _cycle(self, step):
        self._unzoom()
        order = self._bfs(self.tab)
        if len(order) <= 1:
            return
        self.tab["active"] = order[(order.index(self.tab["active"]) + step) % len(order)]

    def go_next(self, seq):
        self._cycle(1)

    def go_prev(self, seq):
        self._cycle(-1)

    def new_tab(self, seq):
        self._unzoom()
        self.tabs.append(self._tab(self.pane["cwd"]))
        self.cur = len(self.tabs) - 1

    def _switch(self, n):
        self._unzoom()
        if 0 <= n < len(self.tabs):
            self.cur = n

    def next_tab(self, seq):
        self._switch((self.cur + 1) % len(self.tabs))

    def prev_tab(self, seq):
        self._switch((self.cur - 1) % len(self.tabs))

    def _resize(self, axis, step):
        self._unzoom()
        node = self.pane
        tab = self.tab
        while True:
            parent = self._parent(tab["root"], node)
            if parent is None:
                return
            if parent["axis"] == axis:
                parent["pos"] = max(1, parent["pos"] + step)
                return
            node = parent

    def resize_left(self, seq):
        self._resize("side", -1)

    def resize_right(self, seq):
        self._resize("side", 1)

    def resize_up(self, seq):
        self._resize("stack", -1)

    def resize_down(self, seq):
        self._resize("stack", 1)

    def broadcast_all(self, seq):
        self.broadcast = "all"

    def broadcast_off(self, seq):
        self.broadcast = "off"

    def _all_panes(self):
        return [p for t in self.tabs for p in self._leaves(t["root"]).values()]

    def group_all(self, seq):
        for p in self._all_panes():
            p["grp"] = True

    def ungroup_all(self, seq):
        for p in self._all_panes():
            p["grp"] = False

    def _targets(self):
        if self.broadcast == "all":
            return self._all_panes()
        if self.broadcast == "group" and self.pane["grp"]:
            return [p for p in self._all_panes() if p["grp"]]
        return [self.pane]

    # ---- typing goes to the shell in the focused pane, or every pane when broadcasting ----
    def fallback(self, c):
        if self.closed:
            return False
        ch = base.char_of(c)
        if ch is None and c not in ("BackSpace", "Return"):
            return False
        targets = self._targets()
        self.fanned = self.fanned or (c == "Return" and len(targets) > 1)
        for p in targets:
            if c == "Return":
                p["hist"].append(p["line"])
                p["line"] = ""
            elif c == "BackSpace":
                p["line"] = p["line"][:-1]
            else:
                p["line"] += ch
        return True

    # ---- state ----
    def facts(self):
        if self.closed:
            return {"closed": True, "tabs": 0}
        x, y, w, h = self._rects(self.tab)[self.tab["active"]]
        cx, cy = x + w / 2, y + h / 2
        col = "left" if cx < W / 3 else "right" if cx > 2 * W / 3 else ""
        row = "top" if cy < H / 3 else "bottom" if cy > 2 * H / 3 else ""
        last = {p["hist"][-1] if p["hist"] else "" for p in self._all_panes()}
        return {
            "closed": False, "tabs": len(self.tabs), "tab": self.cur + 1,
            "panes": len(self._rects(self.tab)),
            "active_at": "-".join(s for s in (row, col) if s) or "center",
            "zoomed": self.zoomed, "zooms": self.zooms, "broadcast": self.broadcast,
            "sending": self.broadcast if self.broadcast == "all" or (self.broadcast == "group" and self.pane["grp"]) else "off", "fanned": self.fanned,
            "layout": self._shape(self.tab["root"]),
            "all_ran": last.pop() if len(last) == 1 else "",
        }

    def _shape(self, node):
        if "axis" not in node:
            return "pane"
        return f"{node['axis']}({self._shape(node['a'])},{self._shape(node['b'])})"

    # ---- render ----
    @staticmethod
    def _title(p):
        return f"term-{TITLE_BASE + p['id'] * 0x1a3:08x}"

    def _pane(self, p, w, h, active):
        if active:
            style = "cursor"
        else:
            style = "sel" if any(q is p for q in self._targets()) else "dim"
        title = self._title(p)
        rows = [[(f" {title}".ljust(w)[:w], style)]]
        lines = [f"{p['cwd']}$ {cmd}" for cmd in p["hist"]]
        prompt = f"{p['cwd']}$ {p['line']}"
        body = [[(t[:w], "fg")] for t in lines[-(h - 3):]] if h > 3 else []
        body.append([(prompt[:w - 1], "fg")] + ([(" ", "cursor")] if active else []))
        rows += body[-(h - 2):]
        rows += [[]] * (h - 1 - len(rows))
        rows.append([(f"[{title}] 0:bash*".ljust(w)[:w], "dim")])
        return self._fit(rows, w, h)

    @staticmethod
    def _fit(rows, w, h):
        # splits deeper than the preview is tall must still fill exactly w x h cells
        w, h = max(w, 0), max(h, 0)
        out = [base.pad(r, w) for r in rows[:h]]
        return out + [base.pad([], w)] * (h - len(out))

    def _draw(self, node, vw, vh, w, h):
        if "axis" not in node:
            return self._pane(node, w, h, node["id"] == self.tab["active"])
        pos = node["pos"]
        if node["axis"] == "side":
            aw = max(1, min(max(3, round(pos / max(1, vw - 1) * (w - 1))), w - 4))
            left = self._draw(node["a"], pos, vh, aw, h)
            right = self._draw(node["b"], vw - pos - HANDLE, vh, w - aw - 1, h)
            return self._fit(base.hstack(left, [[("│", "dim")]] * h, right), w, h)
        ah = max(1, min(max(3, round(pos / max(1, vh - 1) * (h - 1))), h - 4))
        top = self._draw(node["a"], vw, pos, w, ah)
        bottom = self._draw(node["b"], vw, vh - pos - HANDLE, w, h - ah - 1)
        return self._fit(top + [[("─" * w, "dim")]] + bottom, w, h)

    def render(self, cols, rows):
        if self.closed:
            return [base.pad([("window closed" if i == 0 else "", "dim")], cols) for i in range(rows)]
        show_tabs = len(self.tabs) > 1 and not self.zoomed
        out = []
        if show_tabs:
            segs = []
            for i, t in enumerate(self.tabs):
                label = f" {self._title(self._leaves(t['root'])[t['active']])} "
                segs += [(label, "sel" if i == self.cur else "dim"), ("│", "dim")]
            out.append(base.pad(segs, cols))
        height = rows - len(out)
        if self.zoomed:
            out += self._pane(self.pane, cols, height, True)
        else:
            out += self._draw(self.tab["root"], W, H, cols, height)
        return out


for _n in range(1, 10):
    TerminatorSim.HANDLERS[f"switch_to_tab_{_n}"] = f"tab_{_n}"
    setattr(TerminatorSim, f"tab_{_n}", lambda self, seq, n=_n - 1: self._switch(n))

SIM = TerminatorSim
