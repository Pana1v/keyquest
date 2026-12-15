"""bash readline in a terminal, plus fzf (Ctrl+t, Alt+c), atuin (Ctrl+r) and zoxide (z).

Which keys do what comes only from the keymap, so stock and mine differ the way the real shell does:
stock Up is previous-history, mine Up is a prefix search; stock Ctrl+r is incremental search, mine is atuin;
stock Ctrl+t transposes, mine opens the fzf file picker.
"""
from . import base
from .base import char_of

HOME_ABS = "/home/dev"
PROMPT = "❯ "
SCROLLBACK = 200
ATUIN_VERSION = "v18.24.4"


HISTORY = [
    "git status",
    "colcon build --symlink-install --packages-select nav2_planner",
    "ros2 bag record -o run_11 /scan /odom /tf",
    "source install/setup.bash",
    "colcon build --symlink-install --packages-select rover_nav",
    "ros2 launch rover_bringup bringup.launch.py use_sim_time:=true map:=warehouse_a",
    "ros2 bag play run_11 --rate 0.5",
    "colcon test --packages-select rover_nav",
    "ros2 topic echo /cmd_vel --once",
    "ros2 bag record -o run_12 /scan /odom",
    "ros2 topic hz /scan",
    "ros2 param set /controller_server goal_checker.xy_goal_tolerance 0.25",
    "ros2 topic list | grep tracker",
    "ls ~/bags/run_12",
    "git diff --stat",
    "ros2 node list",
]
# Newest first. Extra entries make single-character searches ambiguous, like a real history.
AGES = ["2m", "5m", "9m", "14m", "21m", "40m", "1h", "2h", "3h", "5h", "8h", "1d", "1d", "2d", "2d", "3d",
        "4d", "5d", "6d", "8d", "9d", "11d", "2w"]

FILES = sorted([
    "~/.bashrc",
    "~/rover_ws/.gitignore",
    "~/rover_ws/colcon_defaults.yaml",
    "~/rover_ws/src/rover_bringup/package.xml",
    "~/rover_ws/src/rover_bringup/launch/bringup.launch.py",
    "~/rover_ws/src/rover_bringup/config/ekf.yaml",
    "~/rover_ws/src/rover_nav/package.xml",
    "~/rover_ws/src/rover_nav/config/nav2_params.yaml",
    "~/rover_ws/src/rover_nav/config/mppi.yaml",
    "~/rover_ws/src/rover_nav/launch/navigation.launch.py",
    "~/rover_ws/src/nav2_planner/package.xml",
    "~/workspaces/rover_wt/jazzy/colcon_defaults.yaml",
    "~/workspaces/rover_wt/jazzy/src/rover_nav/config/nav2_params.yaml",
    "~/workspaces/rover_wt/fix-odom-drift/src/rover_nav/config/nav2_params.yaml",
    "~/bags/run_11/metadata.yaml",
    "~/bags/run_11/run_11_0.mcap",
    "~/bags/run_12/metadata.yaml",
    "~/bags/run_12/run_12_0.mcap",
])

PREVIEW = {
    "nav2_params.yaml": ["controller_server:", "  ros__parameters:", "    controller_frequency: 20.0",
                         "    FollowPath:", "      plugin: \"nav2_mppi_controller::MPPIController\""],
    "mppi.yaml": ["FollowPath:", "  plugin: nav2_mppi_controller::MPPIController", "  time_steps: 56",
                  "  batch_size: 2000", "  motion_model: Omni"],
    "ekf.yaml": ["ekf_filter_node:", "  ros__parameters:", "    frequency: 50.0", "    two_d_mode: true"],
}

# Frecency scores, like `zoxide query -ls`.
ZDB = {
    "~/rover_ws": 140.0,
    "~/workspaces/rover_wt/fix-odom-drift": 75.0,
    "~/workspaces/rover_wt/jazzy": 60.0,
    "~/rover_ws/src/rover_nav": 90.0,
    "~/bags": 30.0,
}


def _dirs():
    out = {"~"}
    for f in FILES:
        parts = f.split("/")[:-1]
        out |= {"/".join(parts[:i]) for i in range(1, len(parts) + 1)}
    return out


DIRS = _dirs()


def wend(s, i):
    """End of the next word. Readline words are letters and digits only: use_sim_time is three words."""
    while i < len(s) and not s[i].isalnum():
        i += 1
    while i < len(s) and s[i].isalnum():
        i += 1
    return i


def wstart(s, i):
    while i > 0 and not s[i - 1].isalnum():
        i -= 1
    while i > 0 and s[i - 1].isalnum():
        i -= 1
    return i


def fuzzy(items, query):
    """fzf-style: every space-separated term is a subsequence; substring hits rank first, then shorter."""
    terms = query.lower().split()
    if not terms:
        return list(items)

    hits = [p for p in items if all(base.subseq(t, p.lower()) for t in terms)]
    return sorted(hits, key=lambda p: (sum(t not in p.lower() for t in terms),
                                       sum(t not in p.rsplit("/", 1)[-1].lower() for t in terms), len(p), p))


def cells_rows(cells, width):
    """Wrap (char, style) cells to width and turn them into segment rows."""
    rows = []
    for i in range(0, max(len(cells), 1), width):
        rows.append([(ch, st) for ch, st in cells[i:i + width]])
    return rows


class ShellSim(base.Sim):
    tool = "shell"
    HANDLERS = {
        "readline.beginning-of-line": "bol", "readline.end-of-line": "eol",
        "readline.backward-char": "back_char", "readline.forward-char": "fwd_char",
        "readline.backward-word": "back_word", "readline.forward-word": "fwd_word",
        "readline.backward-delete-char": "rubout", "readline.delete-char": "delete",
        "readline.kill-word": "kill_word", "readline.backward-kill-word": "back_kill_word",
        "readline.unix-word-rubout": "word_rubout", "readline.kill-line": "kill_line",
        "readline.unix-line-discard": "line_discard", "readline.backward-kill-line": "line_discard",
        "readline.yank": "yank", "readline.transpose-chars": "transpose_chars",
        "readline.transpose-words": "transpose_words", "readline.upcase-word": "upcase",
        "readline.downcase-word": "downcase", "readline.capitalize-word": "capitalize",
        "readline.accept-line": "accept", "readline.clear-screen": "clear_screen",
        "readline.previous-history": "prev_hist", "readline.next-history": "next_hist",
        "readline.beginning-of-history": "first_hist", "readline.end-of-history": "last_hist",
        "readline.history-search-backward": "search_back", "readline.history-search-forward": "search_fwd",
        "readline.undo": "undo", "readline.revert-line": "revert", "readline.abort": "noop",
        "readline.insert-last-argument": "last_arg", "readline.yank-last-arg": "last_arg",
        "readline.reverse-search-history": "isearch",
        "atuin.search history": "atuin", "fzf.insert a file path": "fzf_file", "fzf.cd into a subfolder": "fzf_dir",
    }

    def setup(self, start):
        self.cwd = start.get("cwd", "~/rover_ws")
        self.hist = list(start.get("history", HISTORY))
        self.line = start.get("line", "")
        self.cur = len(self.line) if start.get("cursor", "end") == "end" else start["cursor"]
        self.pos = len(self.hist)   # index into hist while browsing, len = the line being typed
        self.saved = ""             # the line being typed, parked while browsing history
        self.undo_stack = []
        self.ring = []
        self.last = ""              # kind of the previous command: "type", "kill", "move", "edit"
        self.last_run = None
        self.prefix = ""            # prefix of the running history search
        self.lastarg = (0, 0)       # (history depth, start of the inserted word)
        self.screen = []            # scrollback rows above the prompt
        self.zdb = dict(ZDB)
        self.search = None          # stock incremental search state
        self.pick = None            # atuin / fzf picker state

    # ---- state ----
    def facts(self):
        return {"cwd": self.cwd, "line": self.line, "cursor": self.cur, "last_run": self.last_run}

    def _set(self, line, cur, kind="edit"):
        grouped = kind == "type" and self.last == "type"
        if line != self.line and not grouped:
            self.undo_stack.append((self.line, self.cur))
        self.line, self.cur, self.last = line, cur, kind

    def _move(self, cur):
        self.cur, self.last = max(0, min(len(self.line), cur)), "move"

    def _kill(self, start, end, forward):
        text = self.line[start:end]
        if self.last == "kill" and self.ring:
            self.ring[-1] = self.ring[-1] + text if forward else text + self.ring[-1]
        elif text:
            self.ring.append(text)
        self._set(self.line[:start] + self.line[end:], start, "kill")

    def _insert(self, text):
        self._set(self.line[:self.cur] + text + self.line[self.cur:], self.cur + len(text))

    # ---- moving ----
    def bol(self, seq):
        self._move(0)

    def eol(self, seq):
        self._move(len(self.line))

    def back_char(self, seq):
        self._move(self.cur - 1)

    def fwd_char(self, seq):
        self._move(self.cur + 1)

    def back_word(self, seq):
        self._move(wstart(self.line, self.cur))

    def fwd_word(self, seq):
        self._move(wend(self.line, self.cur))

    # ---- deleting ----
    def rubout(self, seq):
        if self.cur > 0:
            self._set(self.line[:self.cur - 1] + self.line[self.cur:], self.cur - 1)

    def delete(self, seq):
        self._set(self.line[:self.cur] + self.line[self.cur + 1:], self.cur)

    def kill_word(self, seq):
        self._kill(self.cur, wend(self.line, self.cur), True)

    def back_kill_word(self, seq):
        self._kill(wstart(self.line, self.cur), self.cur, False)

    def word_rubout(self, seq):
        s, i = self.line, self.cur
        while i > 0 and s[i - 1].isspace():
            i -= 1
        while i > 0 and not s[i - 1].isspace():
            i -= 1
        self._kill(i, self.cur, False)

    def kill_line(self, seq):
        self._kill(self.cur, len(self.line), True)

    def line_discard(self, seq):
        self._kill(0, self.cur, False)

    def yank(self, seq):
        if self.ring:
            self._insert(self.ring[-1])

    def last_arg(self, seq):
        # Pressed again, it swaps the word for the last argument of the next older line.
        again = self.last == "lastarg"
        n = self.lastarg[0] + 1 if again else 1
        words = self.hist[-n].split() if n <= len(self.hist) else []
        if not words:
            return
        start = self.lastarg[1] if again else self.cur
        self._set(self.line[:start] + words[-1] + self.line[self.cur:], start + len(words[-1]), "lastarg")
        self.lastarg = (n, start)

    def undo(self, seq):
        if self.undo_stack:
            self.line, self.cur = self.undo_stack.pop()
        self.last = "undo"

    def revert(self, seq):
        original = self.hist[self.pos] if self.pos < len(self.hist) else ""
        if self.line != original:
            self._set(original, len(original))

    def noop(self, seq):
        self.last = "move"

    # ---- editing words ----
    def transpose_chars(self, seq):
        s, i = self.line, self.cur
        if i == 0 or len(s) < 2:
            return
        if i == len(s):
            self._set(s[:-2] + s[-1] + s[-2], i)
            return
        self._set(s[:i - 1] + s[i] + s[i - 1] + s[i + 1:], i + 1)

    def transpose_words(self, seq):
        s = self.line
        e2 = wend(s, self.cur)
        s2 = wstart(s, e2)
        s1 = wstart(s, s2)
        e1 = wend(s, s1)
        if s1 == s2 or e1 > s2:
            return
        self._set(s[:s1] + s[s2:e2] + s[e1:s2] + s[s1:e1] + s[e2:], e2)

    def _case(self, fn):
        end = wend(self.line, self.cur)
        self._set(self.line[:self.cur] + fn(self.line[self.cur:end]) + self.line[end:], end)

    def upcase(self, seq):
        self._case(str.upper)

    def downcase(self, seq):
        self._case(str.lower)

    def capitalize(self, seq):
        def cap(chunk):
            i = next((k for k, ch in enumerate(chunk) if ch.isalnum()), len(chunk))
            return chunk[:i] + chunk[i:i + 1].upper() + chunk[i + 1:].lower()
        self._case(cap)

    def fallback(self, c):
        ch = char_of(c)
        if ch is None:
            return False
        self._set(self.line[:self.cur] + ch + self.line[self.cur:], self.cur + 1, "type")
        return True

    # ---- history ----
    def _show(self, text, cur=None):
        self.line = text
        self.cur = len(text) if cur is None else cur
        self.last = "hist"

    def _goto(self, pos, cur=None):
        if self.pos == len(self.hist):
            self.saved = self.line
        self.pos = pos
        self._show(self.saved if pos == len(self.hist) else self.hist[pos], cur)

    def prev_hist(self, seq):
        if self.pos > 0:
            self._goto(self.pos - 1)

    def next_hist(self, seq):
        if self.pos < len(self.hist):
            self._goto(self.pos + 1)

    def first_hist(self, seq):
        self._goto(0)

    def last_hist(self, seq):
        self._goto(len(self.hist))

    def _hsearch(self, step):
        # Prefix is the text before the cursor when the run of searches began; the cursor stays put.
        if self.last != "hsearch":
            self.prefix = self.line[:self.cur]
        cur = self.cur
        if not self.prefix:  # empty prefix: readline falls back to plain history
            self._goto(max(0, min(len(self.hist), self.pos + step)))
        else:
            i = self.pos + step
            while 0 <= i < len(self.hist) and not self.hist[i].startswith(self.prefix):
                i += step
            if 0 <= i < len(self.hist):
                self._goto(i, cur)
        self.last = "hsearch"

    def search_back(self, seq):
        self._hsearch(-1)

    def search_fwd(self, seq):
        self._hsearch(1)

    # ---- running a line ----
    def accept(self, seq):
        cmd = self.line
        self.screen.append(self._prompt_row(cmd))
        self.line, self.cur, self.last = "", 0, "move"
        self.undo_stack, self.saved = [], ""
        self.pos = len(self.hist)
        if not cmd.strip():
            return
        self._record(cmd)
        self.last_run = cmd
        self._run(cmd)
        self.screen = self.screen[-SCROLLBACK:]

    def _record(self, cmd):
        # HISTCONTROL=ignoreboth: no leading-space lines, no repeat of the previous line.
        if not cmd.startswith(" ") and (not self.hist or self.hist[-1] != cmd):
            self.hist.append(cmd)
        self.pos = len(self.hist)

    def _out(self, text, style="fg"):
        self.screen.append([(text, style)])

    def _run(self, cmd):
        words = cmd.split()
        head, args = words[0], words[1:]
        if head == "clear":
            self.screen = []
            return
        if head == "cd":
            self._cd(args[0] if args else "~")
            return
        if head == "z":
            self._z(args)
            return
        for line in self._stub(cmd, words):
            self._out(line)

    def _cd(self, arg):
        path = self._resolve(arg)
        if path is None:
            self._out(f"bash: cd: {arg}: No such file or directory", "err")
            return
        self._enter(path)

    def _enter(self, path):
        self.cwd = path
        self.zdb[path] = self.zdb.get(path, 0.0) + 1.0

    def _resolve(self, arg):
        if not arg.startswith("~") and arg.startswith("/"):
            return None
        out = []
        for part in (arg if arg.startswith("~") else self.cwd + "/" + arg).split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                out = out[:-1] if len(out) > 1 else out
                continue
            out.append(part)
        path = "/".join(out)
        return path if path in DIRS else None

    def _z(self, words):
        if not words:
            self._enter("~")
            return
        keys = [w.lower() for w in words]
        for path in sorted(self.zdb, key=lambda p: -self.zdb[p]):
            low = path.lower()
            if path == self.cwd or path not in DIRS or keys[-1] not in low.rsplit("/", 1)[-1]:
                continue
            at, ok = 0, True
            for k in keys[:-1]:
                i = low.find(k, at)
                ok = ok and i >= 0
                at = i + len(k) if i >= 0 else at
            if ok:
                self._enter(path)
                return
        self._out("zoxide: no match found", "err")

    def _stub(self, cmd, words):
        if cmd.startswith(("colcon build", "colcon test")):
            pkgs = []
            if "--packages-select" in words:
                for w in words[words.index("--packages-select") + 1:]:
                    if w.startswith("-"):
                        break
                    pkgs.append(w)
            out = []
            for p in pkgs:
                out += [f"Starting >>> {p}", f"Finished <<< {p} [2.31s]"]
            return out + ["", f"Summary: {len(pkgs)} package finished [2.9s]"] if pkgs else []
        if cmd.startswith("ros2 launch"):
            return ["[INFO] [launch]: All log files can be found below /home/dev/.ros/log/2026-12-14-10-12-01",
                    "[INFO] [launch]: Default logging verbosity is set to INFO"]
        if cmd.startswith("git status"):
            return ["On branch fix/odom-drift", "nothing to commit, working tree clean"]
        return []

    def clear_screen(self, seq):
        self.screen = []
        self.last = "move"

    # ---- stock incremental search (Ctrl+r without atuin) ----
    def isearch(self, seq):
        self.search = {"q": "", "idx": None, "failed": False, "saved": (self.line, self.cur)}
        self.last = "move"

    def _find(self, q, start):
        for i in range(start, -1, -1):
            if q in self.hist[i]:
                return i
        return None

    def _search_key(self, c):
        s = self.search
        if c in ("Ctrl+g", "Ctrl+c"):
            self.line, self.cur = s["saved"]
            self.search = None
            return ("typed", c)
        if c in ("Return", "Ctrl+j"):
            self._leave_search()
            self.accept("")
            return ("typed", c)
        if c == "Escape":
            self._leave_search()
            return ("typed", c)
        if c == "Ctrl+r":
            start = (s["idx"] if s["idx"] is not None else len(self.hist)) - 1
            self._search_step(s["q"], start)
            return ("typed", c)
        if c == "BackSpace":
            s["q"], s["failed"] = s["q"][:-1], False  # the current match still contains the shorter text
            return ("typed", c)
        ch = char_of(c)
        if ch is None:
            self._leave_search()
            return super().press(c)
        start = s["idx"] if s["idx"] is not None else len(self.hist) - 1
        self._search_step(s["q"] + ch, start)
        return ("typed", c)

    def _search_step(self, q, start):
        s = self.search
        hit = self._find(q, start)
        s["failed"] = hit is None
        s["q"] = q
        if hit is not None:
            s["idx"] = hit

    def _leave_search(self):
        s, self.search = self.search, None
        if s["idx"] is None:
            return
        self.pos = len(self.hist)
        text = self.hist[s["idx"]]
        self.line, self.cur, self.last = text, max(0, text.find(s["q"])), "move"

    # ---- pickers ----
    def atuin(self, seq):
        self.pick = {"kind": "atuin", "q": self.line, "sel": 0}

    def fzf_file(self, seq):
        self.pick = {"kind": "file", "q": "", "sel": 0}

    def fzf_dir(self, seq):
        self.pick = {"kind": "dir", "q": "", "sel": 0}

    def _rel(self, paths):
        prefix = self.cwd + "/"
        return [p[len(prefix):] for p in paths if p.startswith(prefix)]

    def items(self):
        p = self.pick
        if p["kind"] == "atuin":
            terms = p["q"].lower().split()
            return [c for c in reversed(self.hist) if all(t in c.lower() for t in terms)]
        if p["kind"] == "file":
            return fuzzy(self._rel(FILES), p["q"])
        return fuzzy(sorted(self._rel(DIRS)), p["q"])

    def _pick_key(self, c):
        p = self.pick
        n = len(self.items())
        atuin = p["kind"] == "atuin"
        # Atuin lists newest at the bottom (Up = older); fzf --reverse lists best at the top (Down = next).
        older, newer = ("Up", "Ctrl+p"), ("Down", "Ctrl+n")
        step = (1 if c in older else -1 if c in newer else 0) * (1 if atuin else -1)
        if step:
            p["sel"] = max(0, min(n - 1, p["sel"] + step))
        elif c in ("Escape", "Ctrl+c", "Ctrl+g"):
            self._close_pick(None)
        elif c in ("Return", "Tab") and atuin or c == "Return":
            self._close_pick(self.items()[p["sel"]] if n else None)
        elif c == "BackSpace":
            p["q"], p["sel"] = p["q"][:-1], 0
        elif c == "Ctrl+u":
            p["q"], p["sel"] = "", 0
        elif char_of(c) is not None:
            p["q"], p["sel"] = p["q"] + char_of(c), 0
        else:
            return ("unbound", c)
        return ("typed", c)

    def _close_pick(self, choice):
        kind = self.pick["kind"]
        self.pick = None
        if choice is None:
            return
        self.last = "move"
        if kind == "atuin":
            # enter_accept is unset in this config, so Enter puts the command on the line.
            self.line, self.cur = choice, len(choice)
        elif kind == "file":
            self._insert(choice + " ")
        else:
            target = self.cwd + "/" + choice
            self.screen.append(self._prompt_row("builtin cd -- " + HOME_ABS + target[1:]))
            self._record("builtin cd -- " + HOME_ABS + target[1:])
            self._enter(target)

    def press(self, c):
        self.toast = ""
        if self.search:
            return self._search_key(c)
        if self.pick:
            return self._pick_key(c)
        return super().press(c)

    # ---- drawing ----
    def _prompt_row(self, text):
        return [(PROMPT, "ok"), (text, "fg")]

    def _cells(self, prefix, text, cur):
        cells = [(ch, "fg") for ch in prefix + text + " "]
        if prefix == PROMPT:
            cells[0] = (cells[0][0], "ok")
        if cur is not None:
            at = len(prefix) + cur
            cells[at] = (cells[at][0], "cursor")
        return cells

    def render(self, cols, rows):
        if self.pick and self.pick["kind"] == "atuin":
            return self._atuin(cols, rows)
        width, height = cols - 2, rows - 2
        body = list(self.screen)
        if self.pick:
            # fzf runs inline in the lower part of the terminal (--height 40%, min 20 lines).
            block_h = min(height, max(height * 40 // 100, 20))
            body += cells_rows(self._cells(PROMPT, self.line, None), width)
            body = body[-(height - block_h):] if height > block_h else []
            return base.box(self.cwd, body + self._fzf(width, block_h), cols, rows, active=True)
        if self.search:
            body += cells_rows(self._search_cells(), width)
        else:
            body += cells_rows(self._cells(PROMPT, self.line, self.cur), width)
        return base.box(self.cwd, body[-height:], cols, rows, active=True)

    def _search_cells(self):
        s = self.search
        label = "failed reverse-i-search" if s["failed"] else "reverse-i-search"
        prefix = f"({label})`{s['q']}': "
        if s["idx"] is None:
            text, cur = self.line, self.cur
        else:
            text = self.hist[s["idx"]]
            cur = max(0, text.find(s["q"]))
        return self._cells(prefix, text, cur)

    def _atuin(self, cols, rows):
        p, items = self.pick, self.items()
        help_text = "<esc>: exit, <tab>: edit, <enter>: edit, <ctrl-o>: inspect"
        count = f"history count: {len(self.hist)}"
        head = f" Atuin {ATUIN_VERSION}  {help_text}"
        out = [base.pad([(head, "dim"), (" " * max(1, cols - len(head) - len(count) - 1), "fg"), (count, "dim")], cols),
               base.pad([("  ", "fg"), ("Search", "accent"), (" │ Inspect", "dim")], cols)]
        area = rows - 4
        offset = max(0, p["sel"] - area + 1)
        shown = []
        for slot in range(area):
            i = offset + slot
            if i >= len(items):
                shown.append([])
                continue
            cmd = items[i]
            age = AGES[min(self.hist[::-1].index(cmd), len(AGES) - 1)]
            dur = "41s" if cmd.startswith("colcon build") else "0s"
            mark = ">" if i == p["sel"] else str(i - p["sel"]) if i > p["sel"] else ""
            shown.append([(f" {mark:>2}  {dur:>4}  {age + ' ago':>8} {cmd}", "sel" if i == p["sel"] else "fg")])
        out += [base.pad(r, cols) for r in reversed(shown)]
        out.append(base.pad([(" [     GLOBAL     ] ", "accent"), (p["q"], "fg"), (" ", "cursor")], cols))
        out.append(base.pad([(" " + (items[p["sel"]] if items else ""), "dim")], cols))
        return out

    def _fzf(self, cols, rows):
        p, items = self.pick, self.items()
        inner, height = cols - 2, rows - 2
        preview_w = int(inner * 0.6)
        left_w = inner - preview_w
        total = len(self._rel(FILES if p["kind"] == "file" else DIRS))
        left = [[("> ", "ok"), (p["q"], "fg"), (" ", "cursor")],
                [(f"  {len(items)}/{total} (0) ", "dim"), ("─" * left_w, "dim")]]
        visible = height - 2
        offset = max(0, p["sel"] - visible + 1)
        for i in range(offset, min(len(items), offset + visible)):
            text = items[i]
            room = left_w - 3
            text = "··" + text[-(room - 2):] if len(text) > room else text
            left.append([("▌ ", "ok") if i == p["sel"] else ("  ", "fg"), (text, "sel" if i == p["sel"] else "fg")])
        preview = base.box("", self._preview(items[p["sel"]] if items else None), preview_w, height)
        body = [base.pad(left[i] if i < len(left) else [], left_w) + preview[i] for i in range(height)]
        return base.box("", body, cols, rows)

    def _preview(self, item):
        if item is None:
            return []
        if self.pick["kind"] == "file":
            return [[(line, "fg")] for line in PREVIEW.get(item.rsplit("/", 1)[-1], [])]
        path = self.cwd + "/" + item
        kids = sorted({f[len(path) + 1:].split("/")[0] for f in FILES if f.startswith(path + "/")})
        return [[(item, "accent")]] + [[("└── " if k == kids[-1] else "├── ", "dim"), (k, "fg")] for k in kids]


SIM = ShellSim
