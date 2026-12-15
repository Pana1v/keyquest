"""tmux: pane tree, windows, copy-mode search, resurrect save. Behaviour checked against tmux 3.6:
-h splits side by side, plain split is top/bottom, select-pane and split-window unzoom, directional
select-pane wraps, copy-mode search is case-insensitive only for all-lowercase patterns."""
import copy

from keyquest.sims import base

PROMPT = "dev@robot1:~/rover_ws$ "
SESSION = "rover"
# Logical window size for geometry decisions; render() lays out at the real size.
WIN_W, WIN_H = 100, 29


def launch_log():
    lines = ["[INFO] [launch]: All log files in ~/.ros/log"]
    for i, node in enumerate(["map_server", "amcl", "controller_server", "planner_server",
                              "bt_navigator", "behavior_server", "velocity_smoother",
                              "lifecycle_manager"], 1):
        lines.append(f"[INFO] [{node}-{i}]: process started")
    for node in ["map_server", "amcl", "planner_server", "bt_navigator", "behavior_server"]:
        lines += [f"[INFO] [{node}]: Configuring", f"[INFO] [{node}]: Activating"]
    lines += ["[INFO] [controller_server]: Configuring controller",
              "[INFO] [controller_server]: Creating critics",
              "[WARN] [controller_server]: ConstraintCritic off",
              "[ERROR] [controller_server]: Plugin mppi.yaml",
              "[ERROR] [controller_server]: Failed to create",
              "[ERROR] [lifecycle_manager]: Failed to bring up",
              "[INFO] [lifecycle_manager]: Shutting down nodes"]
    for i in range(1, 56):
        lines.append(f"[INFO] [amcl]: Pose estimate {i:02d} ok")
    return lines


def leaves(t):
    return [t] if isinstance(t, int) else leaves(t[1]) + leaves(t[2])


def split_leaf(t, target, d, new):
    if isinstance(t, int):
        return (d, t, new) if t == target else t
    return (t[0], split_leaf(t[1], target, d, new), split_leaf(t[2], target, d, new))


def remove_leaf(t, target):
    if isinstance(t, int):
        return t
    d, a, b = t
    if a == target:
        return b
    if b == target:
        return a
    return (d, remove_leaf(a, target), remove_leaf(b, target))


def desc(t):
    return "p" if isinstance(t, int) else f"{t[0]}({desc(t[1])},{desc(t[2])})"


def rects(t, x, y, w, h, out, seps):
    """Pane rectangles and border lines. The first child gets the extra cell, like tmux."""
    if isinstance(t, int):
        out[t] = (x, y, w, h)
        return
    d, a, b = t
    if d == "h":
        wa = w // 2
        rects(a, x, y, wa, h, out, seps)
        seps.append(("v", x + wa, y, h))
        rects(b, x + wa + 1, y, w - wa - 1, h, out, seps)
        return
    ha = h // 2
    rects(a, x, y, w, ha, out, seps)
    seps.append(("h", y + ha, x, w))
    rects(b, x, y + ha + 1, w, h - ha - 1, out, seps)


def build_tree(spec, panes):
    if spec == "p":
        panes.append(len(panes))
        return panes[-1]
    return (spec[0], build_tree(spec[1], panes), build_tree(spec[2], panes))


def adjacent(d, r, a, ww, wh):
    x, y, w, h = r
    ax, ay, aw, ah = a
    vert = d in "LR"
    lo = max(ay, y) if vert else max(ax, x)
    hi = min(ay + ah, y + h) if vert else min(ax + aw, x + w)
    if hi <= lo:
        return None
    near = {"L": x + w + 1 == ax, "R": x == ax + aw + 1, "U": y + h + 1 == ay, "D": y == ay + ah + 1}[d]
    wrap = {"L": x + w == ww, "R": x == 0, "U": y + h == wh, "D": y == 0}[d]
    return (0 if near else 1 if wrap else None, -(hi - lo))


class TmuxSim(base.Sim):
    tool = "tmux"
    COPY_SEARCH_UP = ('copy-mode.command-prompt -i -I "#{pane_search_string}" -T search -p "(search up)" '
                      '{ send-keys -X search-backward-incremental -- "%%" }')
    COPY_SEARCH_DOWN = ('copy-mode.command-prompt -i -I "#{pane_search_string}" -T search -p "(search down)" '
                        '{ send-keys -X search-forward-incremental -- "%%" }')
    HANDLERS = {
        "prefix.split-window": "split_v",
        "prefix.split-window -h": "split_h",
        "prefix.select-pane -L": "pane_left",
        "prefix.select-pane -R": "pane_right",
        "prefix.select-pane -U": "pane_up",
        "prefix.select-pane -D": "pane_down",
        "prefix.select-pane -t :.+": "pane_next",
        "prefix.last-pane": "pane_last",
        "prefix.resize-pane -Z": "zoom",
        'prefix.confirm-before -p "kill-pane #P? (y/n)" kill-pane': "kill_pane",
        "prefix.new-window": "new_window",
        "prefix.next-window": "window_next",
        "prefix.previous-window": "window_prev",
        "prefix.last-window": "window_last",
        'prefix.command-prompt -I "#W" { rename-window "%%" }': "rename_window",
        "prefix.copy-mode": "copy_enter",
        "prefix.copy-mode -u": "copy_enter_up",
        "prefix.detach-client": "detach",
        "prefix.resurrect save": "save",
        "prefix.resurrect restore": "restore",
        **{f"prefix.select-window -t :={i}": "window_number" for i in range(10)},
        "copy-mode.send-keys -X cancel": "copy_exit",
        "copy-mode.send-keys -X cursor-up": "copy_up",
        "copy-mode.send-keys -X cursor-down": "copy_down",
        "copy-mode.send-keys -X page-up": "copy_page_up",
        "copy-mode.send-keys -X page-down": "copy_page_down",
        "copy-mode.send-keys -X history-top": "copy_top",
        "copy-mode.send-keys -X history-bottom": "copy_bottom",
        "copy-mode.send-keys -X search-again": "search_again",
        "copy-mode.send-keys -X search-reverse": "search_reverse",
        COPY_SEARCH_UP: "search_up",
        COPY_SEARCH_DOWN: "search_down",
    }

    def setup(self, start):
        ids = []
        root = build_tree(start.get("layout", "p"), ids)
        self.panes = {i: {"lines": [], "buf": ""} for i in ids}
        self.panes[0]["lines"] = launch_log()
        self.next_pane = len(ids)
        self.windows = {0: {"name": "launch", "root": root, "active": ids[start.get("active", 0)],
                            "last": None, "zoom": False}}
        self.cur, self.last_win = 0, None
        self.cm = None
        self.search, self.search_back = "", True
        self.armed = False
        self.msg = ""
        self.saved = None
        self.ended = ""

    # ---- state helpers ----
    def win(self):
        return self.windows[self.cur]

    def active(self):
        return self.win()["active"]

    def geometry(self):
        out = {}
        rects(self.win()["root"], 0, 0, WIN_W, WIN_H, out, [])
        return out

    def all_lines(self, pid):
        return self.panes[pid]["lines"] + [PROMPT + self.panes[pid]["buf"]]

    def in_copy(self):
        return self.cm is not None and self.cm["pane"] == self.active()

    def contexts(self):
        if self.armed:
            return ("prefix",)
        return ("copy-mode",) if self.in_copy() else ()

    def facts(self):
        w = self.win()
        line = self.all_lines(self.cm["pane"])[self.cm["cy"]] if self.cm is not None else ""
        # a committed search that left the cursor on an ERROR line
        on_error = self.search != "" and self.modal is None and "[ERROR]" in line and \
            self.search.lower() in line.lower()
        return {"windows": len(self.windows), "window": self.cur, "window_name": w["name"],
                "panes": len(leaves(w["root"])), "layout": desc(w["root"]),
                "active": leaves(w["root"]).index(w["active"]), "zoomed": w["zoom"],
                "copy_mode": self.in_copy(), "on_error": on_error,
                "search": self.search, "search_back": self.search_back,
                "saved": self.saved is not None, "ended": self.ended}

    # ---- input ----
    def hint_keys(self, action):
        prefix = self.km.keys("prefix.send-prefix")[:1]
        if not action.startswith("prefix.") or action == "prefix.send-prefix" or not prefix:
            return self.km.keys(action)
        return [f"{prefix[0]} {k}" for k in self.km.keys(action)]

    def press(self, c):
        self.msg = ""
        if self.ended:
            self.toast = "no session, restart tmux"
            return ("unbound", c)
        if self.modal is None and not self.armed and c in self.km.keys("prefix.send-prefix"):
            self.toast = ""
            self.armed = True
            return ("pending", c)
        try:
            return super().press(c)
        finally:
            self.armed = False

    def _modal_key(self, c):
        # confirm-before takes a single key: y confirms, any other key (Enter too) dismisses it.
        if self.modal.get("confirm") and c != "y":
            self.modal = None
            return ("typed", c)
        return super()._modal_key(c)

    def fallback(self, c):
        if self.armed or self.in_copy():
            return False
        pane = self.panes[self.active()]
        if c == "Return":
            pane["lines"].append(PROMPT + pane["buf"])
            pane["buf"] = ""
            return True
        if c == "BackSpace":
            pane["buf"] = pane["buf"][:-1]
            return True
        ch = base.char_of(c)
        if ch is None:
            return False
        pane["buf"] += ch
        return True

    # ---- panes ----
    def split(self, d):
        w = self.win()
        pid = self.next_pane
        self.next_pane += 1
        self.panes[pid] = {"lines": [], "buf": ""}
        w["root"] = split_leaf(w["root"], w["active"], d, pid)
        w["last"], w["active"], w["zoom"] = w["active"], pid, False

    def split_v(self, seq):
        self.split("v")

    def split_h(self, seq):
        self.split("h")

    def move(self, d):
        w = self.win()
        geo = self.geometry()
        best = None
        for pid, r in geo.items():
            if pid == w["active"]:
                continue
            score = adjacent(d, r, geo[w["active"]], WIN_W, WIN_H)
            if score and score[0] is not None and (best is None or score < best[0]):
                best = (score, pid)
        w["zoom"] = False
        if best:
            w["last"], w["active"] = w["active"], best[1]

    def pane_left(self, seq):
        self.move("L")

    def pane_right(self, seq):
        self.move("R")

    def pane_up(self, seq):
        self.move("U")

    def pane_down(self, seq):
        self.move("D")

    def pane_next(self, seq):
        w = self.win()
        order = leaves(w["root"])
        w["last"], w["active"] = w["active"], order[(order.index(w["active"]) + 1) % len(order)]
        w["zoom"] = False

    def pane_last(self, seq):
        w = self.win()
        if w["last"] not in leaves(w["root"]):
            self.msg = "no last pane"
            return
        w["last"], w["active"] = w["active"], w["last"]
        w["zoom"] = False

    def zoom(self, seq):
        w = self.win()
        if len(leaves(w["root"])) > 1:
            w["zoom"] = not w["zoom"]

    def kill_pane(self, seq):
        idx = leaves(self.win()["root"]).index(self.active())
        self.confirm(f"kill-pane {idx}? (y/n)", self.drop_pane)

    def drop_pane(self):
        w = self.win()
        gone = w["active"]
        if len(leaves(w["root"])) == 1:
            del self.windows[self.cur]
            if not self.windows:
                self.ended = "exited"
                return
            self.cur = self.last_win if self.last_win in self.windows else min(self.windows)
            return
        w["root"] = remove_leaf(w["root"], gone)
        order = leaves(w["root"])
        w["active"] = w["last"] if w["last"] in order else order[0]
        w["zoom"] = False
        del self.panes[gone]
        if self.cm and self.cm["pane"] == gone:
            self.cm = None

    # ---- windows ----
    def goto(self, idx):
        if idx == self.cur:
            return
        self.last_win, self.cur = self.cur, idx

    def new_window(self, seq):
        idx = next(i for i in range(len(self.windows) + 1) if i not in self.windows)
        self.panes[self.next_pane] = {"lines": [], "buf": ""}
        self.windows[idx] = {"name": "bash", "root": self.next_pane, "active": self.next_pane,
                             "last": None, "zoom": False}
        self.next_pane += 1
        self.goto(idx)

    def window_step(self, step):
        order = sorted(self.windows)
        self.goto(order[(order.index(self.cur) + step) % len(order)])

    def window_next(self, seq):
        self.window_step(1)

    def window_prev(self, seq):
        self.window_step(-1)

    def window_last(self, seq):
        if self.last_win not in self.windows:
            self.msg = "no last window"
            return
        self.goto(self.last_win)

    def window_number(self, seq):
        idx = int(seq)
        if idx not in self.windows:
            self.msg = f"can't find window: {idx}"
            return
        self.goto(idx)

    def rename_window(self, seq):
        self.ask("(rename-window)", self.win()["name"], on_submit=lambda b: self.win().update(name=b))

    def detach(self, seq):
        self.ended = "detached"

    # ---- resurrect ----
    def save(self, seq):
        self.saved = copy.deepcopy((self.windows, self.cur, self.last_win))
        self.msg = "Tmux environment saved!"

    def restore(self, seq):
        if self.saved is None:
            self.msg = "Tmux resurrect file not found!"
            return
        self.windows, self.cur, self.last_win = copy.deepcopy(self.saved)
        self.cm = None
        self.msg = "Tmux restore complete!"

    # ---- copy mode ----
    def copy_enter(self, seq):
        pid = self.active()
        self.cm = {"pane": pid, "cy": len(self.all_lines(pid)) - 1, "cx": 0, "scroll": 0}

    def copy_enter_up(self, seq):
        self.copy_enter(seq)
        self.copy_page_up(seq)

    def copy_exit(self, seq):
        self.cm = None

    def height(self):
        return self.geometry()[self.cm["pane"]][3]

    def fit(self):
        """Scroll just enough to keep the cursor row visible."""
        n, h = len(self.all_lines(self.cm["pane"])), self.height()
        top = n - h - self.cm["scroll"]
        cy = self.cm["cy"]
        if cy < top:
            top = cy
        elif cy > top + h - 1:
            top = cy - h + 1
        self.cm["scroll"] = max(0, n - h - top)

    def copy_up(self, seq):
        self.cm["cy"], self.cm["cx"] = max(0, self.cm["cy"] - 1), 0
        self.fit()

    def copy_down(self, seq):
        n = len(self.all_lines(self.cm["pane"]))
        self.cm["cy"], self.cm["cx"] = min(n - 1, self.cm["cy"] + 1), 0
        self.fit()

    def copy_page_up(self, seq):
        self.cm["cy"], self.cm["cx"] = max(0, self.cm["cy"] - self.height()), 0
        self.fit()

    def copy_page_down(self, seq):
        n = len(self.all_lines(self.cm["pane"]))
        self.cm["cy"], self.cm["cx"] = min(n - 1, self.cm["cy"] + self.height()), 0
        self.fit()

    def copy_top(self, seq):
        self.cm["cy"], self.cm["cx"] = 0, 0
        self.fit()

    def copy_bottom(self, seq):
        self.cm["cy"], self.cm["cx"] = len(self.all_lines(self.cm["pane"])) - 1, 0
        self.fit()

    def find(self, text, back, start):
        """Nearest matching line from start, wrapping round the history like wrap-search."""
        lines = self.all_lines(self.cm["pane"])
        n = len(lines)
        order = [*range(start - 1, -1, -1), *range(n - 1, start - 1, -1)] if back else \
            [*range(start + 1, n), *range(0, start + 1)]
        smart = text.lower() == text
        for i in order:
            hay = lines[i].lower() if smart else lines[i]
            col = hay.find(text)
            if col >= 0:
                return i, col
        return None

    def jump(self, hit, back):
        if hit is None:
            return
        cm = self.cm
        cm["cy"], cm["cx"] = hit
        n, h = len(self.all_lines(cm["pane"])), self.height()
        top = n - h - cm["scroll"]
        if top <= cm["cy"] < top + h:
            return
        # tmux lands a backward hit on the second-last row, a forward hit on the second row
        top = cm["cy"] - (h - 2 if back else 1)
        cm["scroll"] = n - h - min(max(0, top), max(0, n - h))

    def search_prompt(self, title, back):
        cm = self.cm
        origin = dict(cm)

        def live(buf):
            cm.update(origin)
            if buf:
                self.jump(self.find(buf, back, origin["cy"]), back)

        def commit(buf):
            self.search, self.search_back = buf, back

        self.ask(title, self.search, on_submit=commit, on_cancel=lambda: cm.update(origin), on_change=live)

    def search_up(self, seq):
        self.search_prompt("(search up)", True)

    def search_down(self, seq):
        self.search_prompt("(search down)", False)

    def repeat(self, back):
        if self.search:
            self.jump(self.find(self.search, back, self.cm["cy"]), back)

    def search_again(self, seq):
        self.repeat(self.search_back)

    def search_reverse(self, seq):
        self.repeat(not self.search_back)

    # ---- render ----
    def draw_pane(self, grid, pid, rect, active):
        x, y, w, h = rect
        lines = self.all_lines(pid)
        n = len(lines)
        cm = self.cm if self.cm and self.cm["pane"] == pid else None
        top = max(0, n - h)
        if cm:
            top = n - h - cm["scroll"]
            top = min(top, cm["cy"]) if cm["cy"] < top else max(top, cm["cy"] - h + 1)
            top = max(0, top)
        for r in range(h):
            i = top + r
            if i >= n:
                break
            text = lines[i][:w]
            style = "err" if "[ERROR]" in text else "fg"
            for k, ch in enumerate(text):
                grid[y + r][x + k] = (ch, style)
            if cm and self.search:
                self.mark(grid, y + r, x, text, style)
            if cm and i == cm["cy"] and cm["cx"] < w:
                grid[y + r][x + cm["cx"]] = ((text + " ")[cm["cx"]], "cursor")
            if not cm and active and i == n - 1 and len(text) < w:
                grid[y + r][x + len(text)] = (" ", "cursor")
        if cm:
            tag = f"[{max(0, n - h - top)}/{max(0, n - h)}]"
            for k, ch in enumerate(tag[:w]):
                grid[y][x + w - len(tag) + k] = (ch, "hl")

    def mark(self, grid, row, x, text, style):
        needle = self.search
        hay = text.lower() if needle.lower() == needle else text
        col = hay.find(needle)
        while col >= 0:
            for k in range(col, col + len(needle)):
                grid[row][x + k] = (text[k], "hl")
            col = hay.find(needle, col + 1)

    def status(self, cols):
        if self.modal is not None:
            m = self.modal
            if m.get("confirm"):
                return base.pad([(m["title"] + " ", "hl")], cols)
            cur = (m["buf"][m["cur"]:m["cur"] + 1] or " ")
            return base.pad([(m["title"] + " " + m["buf"][:m["cur"]], "hl"), (cur, "cursor"),
                             (m["buf"][m["cur"] + 1:], "hl")], cols)
        if self.msg:
            return base.pad([(self.msg.ljust(cols), "hl")], cols)
        row = [(f"[{SESSION}] ", "ok")]
        for i in sorted(self.windows):
            w = self.windows[i]
            flag = "*" if i == self.cur else "-" if i == self.last_win else ""
            flag += "Z" if w["zoom"] else ""
            row.append((f"{i}:{w['name']}{flag}", "sel" if i == self.cur else "ok"))
            row.append((" ", "ok"))
        right = ' "robot1" 14:05 14-Dec-26'
        used = sum(len(t) for t, _ in row)
        row.append((" " * max(0, cols - used - len(right)), "ok"))
        row.append((right, "ok"))
        return base.pad(row, cols)

    def render(self, cols, rows):
        if self.ended:
            text = "[exited]" if self.ended == "exited" else f"[detached (from session {SESSION})]"
            return [base.pad([(text, "fg")], cols)] + [base.pad([], cols) for _ in range(rows - 1)]
        h = rows - 1
        w = self.win()
        grid = [[(" ", "fg")] * cols for _ in range(h)]
        geo, seps = {}, []
        if w["zoom"]:
            geo[w["active"]] = (0, 0, cols, h)
        else:
            rects(w["root"], 0, 0, cols, h, geo, seps)
        for pid, rect in geo.items():
            self.draw_pane(grid, pid, rect, pid == w["active"])
        ax, ay, aw, ah = geo[w["active"]]
        for kind, pos, start, length in seps:
            for k in range(length):
                if kind == "v":
                    hot = ay <= start + k < ay + ah and pos in (ax + aw, ax - 1)
                    grid[start + k][pos] = ("│", "ok" if hot else "dim")
                    continue
                hot = ax <= start + k < ax + aw and pos in (ay + ah, ay - 1)
                grid[pos][start + k] = ("─", "ok" if hot else "dim")
        return [base.merge(r) for r in grid] + [self.status(cols)]


SIM = TmuxSim
