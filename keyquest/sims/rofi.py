"""rofi launcher over a desktop, laid out like a themed rice.rasi card: header, input, list, mode footer.

The mode ring is all twelve of his modi so Tab and Shift+Tab land where they do for real; only drun, windows,
run and ssh have entries, the rest show an empty list.
Unverified against a live rofi (no X server here): query kept across mode switch, Return with no
match acting as custom input, windows and the others cycling at the ends.
"""
from . import base

MODES = [("drun", "APPS"), ("windows", "WINDOWS"), ("run", "RUN"), ("calc", "CALC"), ("ssh", "SSH"),
         ("filebrowser", "FILES"), ("cheatsheet", "KEYS"), ("power", "POWER"), ("bots", "BOTS"),
         ("emoji", "EMOJI"), ("time", "TIME"), ("grab", "GRAB")]
NO_CUSTOM = {"windows"} | {m for m, _ in MODES} - {"drun", "run", "ssh"}  # windows.py sets no-custom; the rest are not simulated
LIST_LINES = 8
CARD_WIDTH = 92

ENTRIES = {
    "drun": [("Brave", "Web Browser"), ("Terminator", "Terminal Emulator"), ("Visual Studio Code", "Text Editor"),
             ("Files", "File Manager"), ("Obsidian", "Notes"), ("Slack", "Chat"), ("Foxglove Studio", "Visualization"),
             ("RViz2", "ROS Visualizer"), ("Settings", "System Settings"), ("Blender", "3D Creation"),
             ("Calculator", "Calculator"), ("Calendar", "Calendar"), ("Disks", "Disk Utility"),
             ("Document Viewer", "Document Viewer"), ("Extensions", "Shell Extensions"),
             ("Logs", "System Logs"), ("Passwords and Keys", "Passwords"), ("System Monitor", "Resources"),
             ("Tweaks", "Advanced Settings"), ("Weather", "Weather")],
    "windows": [("~/rover_ws", "Terminator · ws 1"), ("nav_run_0412.mcap", "Foxglove Studio · ws 2"),
                ("Nav2 docs", "Brave · ws 1"), ("mppi.yaml", "Code · ws 3")],
    "run": [("bash", ""), ("blender", ""), ("brave-browser", ""), ("code", ""), ("colcon", ""), ("foxglove-studio", ""),
            ("htop", ""), ("nvim", ""), ("python3", ""), ("ros2", ""), ("rqt_graph", ""), ("rviz2", ""), ("tmux", "")],
    "ssh": [("robot1", ""), ("robot2", ""), ("robot3", ""), ("build-host", ""), ("bag-store", "")],
}


def match(query, hay):
    """(rank, matched positions) or None. Every space-separated token must match, fuzzy like rofi."""
    rank, pos, low = 0, set(), hay.lower()
    for tok in query.lower().split():
        at = low.find(tok)
        if at >= 0:
            rank += (0 if at == 0 else 1) * 1000 + at
            pos |= set(range(at, at + len(tok)))
            continue
        hits, i = [], 0
        for ch in tok:
            i = low.find(ch, i)
            if i < 0:
                return None
            hits.append(i)
            i += 1
        rank += 2000 + (hits[-1] - hits[0]) * 10 + hits[0]
        pos |= set(hits)
    return rank, pos


class RofiSim(base.Sim):
    tool = "rofi"
    HANDLERS = {
        "kb-row-down": "row_down", "kb-row-up": "row_up", "kb-row-first": "row_first", "kb-row-last": "row_last",
        "kb-accept-entry": "accept", "kb-accept-custom": "accept_custom", "kb-cancel": "cancel",
        "kb-mode-next": "mode_next", "kb-mode-previous": "mode_prev",
        "kb-clear-line": "clear_line", "kb-remove-to-sol": "kill_sol",
        "kb-remove-to-eol": "kill_eol", "kb-remove-char-back": "backspace", "kb-remove-char-forward": "delete",
        "kb-remove-word-back": "word_back", "kb-move-front": "front", "kb-move-end": "end",
        "kb-move-char-back": "left", "kb-move-char-forward": "right",
    }

    def setup(self, start):
        self.mode = [m for m, _ in MODES].index(start.get("mode", "drun"))
        self.query = start.get("query", "")
        self.cur = len(self.query)
        self.sel = 0
        self.closed = False
        self.launched = self.focused = self.ran = None

    # ---- state ----
    def hits(self):
        """Visible rows as (label, generic, matched positions); drun/run keep list order when the query is empty."""
        found = []
        for label, generic in ENTRIES.get(MODES[self.mode][0], []):
            m = match(self.query, f"{label} {generic}".strip())
            if m:
                found.append((m[0], label, generic, m[1]))
        found.sort(key=lambda h: h[0])
        return [h[1:] for h in found]

    def set_query(self, q, cur):
        self.query, self.cur, self.sel = q, cur, 0

    def fallback(self, c):
        ch = base.char_of(c)
        if ch is None or self.closed:
            return False
        self.set_query(self.query[:self.cur] + ch + self.query[self.cur:], self.cur + 1)
        return True

    def facts(self):
        hits = self.hits()
        return {"mode": MODES[self.mode][0], "query": self.query, "closed": self.closed,
                "selected": hits[self.sel][0] if hits else None,
                "launched": self.launched, "focused": self.focused, "ran": self.ran}

    # ---- rows ----
    def row_down(self, seq):
        n = len(self.hits())
        self.sel = (self.sel + 1) % n if n else 0

    def row_up(self, seq):
        n = len(self.hits())
        self.sel = (self.sel - 1) % n if n else 0

    def row_first(self, seq):
        self.sel = 0

    def row_last(self, seq):
        self.sel = max(0, len(self.hits()) - 1)

    # ---- accept / cancel ----
    def close(self, toast):
        self.closed = True
        self.toast = toast

    def run_text(self, cmd):
        self.ran = cmd
        self.close(f"ran: {cmd}")

    def accept(self, seq):
        if self.closed:
            return
        hits, mode = self.hits(), MODES[self.mode][0]
        if not hits:
            if mode not in NO_CUSTOM and self.query:
                self.run_text(self.query)
            return
        label = hits[self.sel][0]
        if mode == "drun":
            self.launched = label
            self.close(f"launched {label}")
        elif mode == "windows":
            self.focused = label
            self.close(f"focused {label}")
        elif mode == "ssh":
            self.run_text(f"ssh {label}")
        else:
            self.run_text(label)

    def accept_custom(self, seq):
        if self.closed or MODES[self.mode][0] in NO_CUSTOM or not self.query:
            return
        self.run_text(self.query)

    def cancel(self, seq):
        self.close("rofi closed")

    def switch(self, step):
        self.mode = (self.mode + step) % len(MODES)
        self.sel = 0

    def mode_next(self, seq):
        self.switch(1)

    def mode_prev(self, seq):
        self.switch(-1)

    # ---- input line ----
    def clear_line(self, seq):
        self.set_query("", 0)

    def kill_sol(self, seq):
        self.set_query(self.query[self.cur:], 0)

    def kill_eol(self, seq):
        self.set_query(self.query[:self.cur], self.cur)

    def backspace(self, seq):
        if self.cur == 0:
            return
        self.set_query(self.query[:self.cur - 1] + self.query[self.cur:], self.cur - 1)

    def delete(self, seq):
        self.set_query(self.query[:self.cur] + self.query[self.cur + 1:], self.cur)

    def word_back(self, seq):
        head = self.query[:self.cur].rstrip(" ")
        start = head.rfind(" ") + 1
        self.set_query(self.query[:start] + self.query[self.cur:], start)

    def front(self, seq):
        self.cur = 0

    def end(self, seq):
        self.cur = len(self.query)

    def left(self, seq):
        self.cur = max(0, self.cur - 1)

    def right(self, seq):
        self.cur = min(len(self.query), self.cur + 1)

    # ---- render ----
    def render(self, cols, rows):
        width = min(cols, CARD_WIDTH)
        inner = width - 2
        if self.closed:
            body = [[(" " + self.toast, "dim")]]
            card = base.box("", body, width, 3)
        else:
            card = base.box("", self.card_body(inner), width, len(self.card_body(inner)) + 2)
        card = card[:rows]
        top = max(0, (rows - len(card)) // 2)
        left = [("", "fg")] if width >= cols else [(" " * ((cols - width) // 2), "fg")]
        screen = [[] for _ in range(top)] + [left + r for r in card]
        screen += [[] for _ in range(rows - len(screen))]
        return [base.pad(r, cols) for r in screen]

    def card_body(self, inner):
        hits, name = self.hits(), MODES[self.mode][1]
        total = len(ENTRIES.get(MODES[self.mode][0], []))
        count = f"{len(hits)} / {total}"
        q, cur = self.query, self.cur
        rule = [(" ", "fg"), (("· " * inner)[:inner - 2], "dim")]
        body = [[(f" {name}", "accent"), (" " * (inner - len(name) - len(count) - 4), "fg"),
                 (f"{len(hits)}", "fg"), (f" / {total} ", "dim")],
                [(" > ", "accent"), (q[:cur], "fg"), ((q[cur:cur + 1] or " "), "cursor"), (q[cur + 1:], "fg")]
                + ([("search", "dim")] if not q else []),
                rule]
        first = max(0, min(self.sel - LIST_LINES + 1, len(hits) - LIST_LINES)) if self.sel >= LIST_LINES else 0
        for i, (label, generic, pos) in enumerate(hits[first:first + LIST_LINES], first):
            body.append(self.entry_row(label, generic, pos, i == self.sel, inner))
        if not hits and MODES[self.mode][0] not in ENTRIES:
            body.append([("  not part of this drill", "dim")])
        body += [rule, self.footer(inner)]
        return body

    def entry_row(self, label, generic, pos, selected, inner):
        text = f"  {label}" + (f"  {generic}" if generic else "")
        if selected:
            return [(text.ljust(inner), "sel")]
        row = [("  ", "fg")]
        row += [(ch, "hl" if i in pos else "fg") for i, ch in enumerate(label)]
        return row + ([(f"  {generic}", "dim")] if generic else [])

    def footer(self, inner):
        row = [(" ", "fg")]
        for i, (_, name) in enumerate(MODES):
            row += [(name, "accent" if i == self.mode else "dim"), (" ", "fg")]
        hint = "TAB  MODE    ESC  CLOSE"
        used = sum(len(t) for t, _ in row)
        return row + [(" " * max(1, inner - used - len(hint) - 1), "fg"), (hint, "dim")]


SIM = RofiSim
