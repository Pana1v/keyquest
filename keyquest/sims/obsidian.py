"""Obsidian simulator: file list, tabs with back/forward history, editor and reading view, quick switcher, palette."""
import re

from keyquest import keys
from keyquest.sims import base
from keyquest.sims.base import merge, overlay, rank, word_at

SIDEBAR_W = 26
LIST_ROWS = 8
VAULT = "rover-notes"

NOTES = {
    "Inbox.md": """- Ask about the firmware update
- Check the battery log from robot2""",
    "Daily/2026-12-14.md": """## Standup
- Dock approach: alignment drifts after relocalization
- Nav2 tuning: MPPI critics still too aggressive near racks

## Today
- [ ] Retune MPPI critics in mppi.yaml
- [ ] Replay nav_run_0412.mcap and check alignment
- [x] Rebase fix/odom-drift on dev""",
    "Projects/Dock approach.md": """The rover docks between two guide posts at the end of the aisle.

## Status
- Branch: fix/odom-drift
- Lateral error after relocalization: 4 cm, target under 1 cm

## Open items
- [ ] Add a dead band to dock_aligner
- [ ] Log lateral error to the rosbag
- [x] Reproduce on the warehouse map

## Notes
Run `colcon build --packages-select rover_nav` before testing.""",
    "Projects/Nav2 tuning.md": """MPPI controller on the rover base, params in mppi.yaml.

## Settings
- vx_max: 0.5
- vy_max: 0.5
- batch_size: 2000

## Open items
- [ ] Lower temperature, critics fight near racks
- [ ] Compare against DWB on nav_run_0412.mcap""",
    "Projects/Worktrees.md": """One worktree per branch under rover_wt.

- fix/odom-drift
- feat/relocalization
- dev

git worktree add ../rover_wt/fix-odom-drift fix/odom-drift""",
    "Reference/colcon cheatsheet.md": """colcon build --packages-select rover_nav
colcon build --symlink-install
colcon test --packages-select rover_nav
colcon test-result --verbose""",
    "Reference/rosbag cheatsheet.md": """ros2 bag record -a -o nav_run_0412
ros2 bag play nav_run_0412 --clock
ros2 bag info nav_run_0412""",
}

# (label, action id); labels follow Obsidian's command names.
COMMANDS = [
    ("Open quick switcher", "switcher:open"),
    ("Create new note", "file-explorer:new-file"),
    ("Navigate back", "app:go-back"),
    ("Navigate forward", "app:go-forward"),
    ("Toggle reading view", "markdown:toggle-preview"),
    ("Editor: Toggle bold", "editor:toggle-bold"),
    ("Editor: Toggle italics", "editor:toggle-italics"),
    ("Editor: Toggle strikethrough", "editor:toggle-strikethrough"),
    ("Editor: Insert Markdown link", "editor:insert-link"),
    ("Editor: Toggle checkbox status", "editor:toggle-checklist-status"),
    ("Search: Search in all files", "global-search:open"),
    ("Graph view: Open graph view", "graph:open"),
    ("Close current tab", "workspace:close"),
    ("Open settings", "app:open-settings"),
]

LINE_PREFIX = re.compile(r"^(\s*)((?:[-*+]|\d+[.)]) )?(\[(.)\] )?")
INLINE = re.compile(r"(\*\*.+?\*\*|~~.+?~~|\*.+?\*|`.+?`|\[[^\]]*\]\([^)]*\))")


def title_of(path):
    return path.rsplit("/", 1)[-1][:-3]


def folder_of(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""








def inline_segs(text):
    """Reading-view rendering of one line's inline markdown."""
    out = []
    for part in INLINE.split(text):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append((part[2:-2], "accent"))
        elif part.startswith("~~") and part.endswith("~~") and len(part) > 4:
            out.append((part[2:-2], "err"))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append((part[1:-1], "dim"))
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            out.append((part[1:-1], "hl"))
        elif part.startswith("[") and "](" in part:
            out.append((part[1:part.index("](")], "hl"))
        elif part:
            out.append((part, "fg"))
    return out


class ObsidianSim(base.Sim):
    tool = "obsidian"
    HANDLERS = {
        "switcher:open": "open_switcher",
        "command-palette:open": "open_palette",
        "file-explorer:new-file": "new_note",
        "app:go-back": "go_back",
        "app:go-forward": "go_forward",
        "markdown:toggle-preview": "toggle_mode",
        "editor:toggle-bold": "bold",
        "editor:toggle-italics": "italics",
        "editor:toggle-strikethrough": "strike",
        "editor:insert-link": "insert_link",
        "editor:toggle-checklist-status": "checklist",
        "workspace:close": "close_tab",
    }

    def setup(self, start):
        self.text = {p: t.split("\n") for p, t in NOTES.items()}
        self.tabs, self.cur = [], 0
        self.caret, self.sel = {}, None
        self.mru = []
        self.kind, self.psel = "", 0
        hist = [self._path(t) for t in start.get("history", [start["open"]] if "open" in start else [])]
        if hist:
            self.tabs = [{"hist": hist, "pos": start.get("pos", len(hist) - 1), "mode": start.get("mode", "edit")}]
            self.mru = hist[::-1]
        self.visited = {title_of(self._active())} if hist else set()
        path = self._active()
        if path and "cursor" in start:
            line, col = start["cursor"]
            self.caret[path] = (line - 1, col)
        if path and "sel" in start:
            line, c0, c1 = start["sel"]
            self.caret[path], self.sel = (line - 1, c1), (line - 1, c0, c1)

    # ---- state helpers ----
    def _path(self, title):
        return next(p for p in self.text if title_of(p) == title)

    def _tab(self):
        return self.tabs[self.cur] if self.tabs else None

    def _active(self):
        tab = self._tab()
        return tab["hist"][tab["pos"]] if tab else None

    def _caret(self, path):
        return self.caret.setdefault(path, (0, 0))

    def _key(self, action):
        ks = self.km.keys(action) if action in self.km.table else []
        return keys.pretty(ks[0]) if ks else ""

    def _shown(self):
        path = self._active()
        if path:
            self.visited.add(title_of(path))
            self.mru = [path] + [p for p in self.mru if p != path]
        self.sel = None

    def _open_here(self, path):
        if not self.tabs:
            self.tabs, self.cur = [{"hist": [], "pos": -1, "mode": "edit"}], 0
        tab = self._tab()
        if tab["pos"] >= 0 and tab["hist"][tab["pos"]] == path:
            return
        tab["hist"] = tab["hist"][:tab["pos"] + 1] + [path]
        tab["pos"] += 1
        self._shown()

    # ---- navigation ----
    def go_back(self, seq):
        tab = self._tab()
        if tab and tab["pos"] > 0:
            tab["pos"] -= 1
            self._shown()

    def go_forward(self, seq):
        tab = self._tab()
        if tab and tab["pos"] < len(tab["hist"]) - 1:
            tab["pos"] += 1
            self._shown()

    def toggle_mode(self, seq):
        tab = self._tab()
        if tab:
            tab["mode"] = "read" if tab["mode"] == "edit" else "edit"

    def close_tab(self, seq):
        if not self.tabs:
            return
        self.tabs.pop(self.cur)
        self.cur = max(0, min(self.cur, len(self.tabs) - 1))
        self._shown()

    def new_note(self, seq):
        n, path = 0, "Untitled.md"
        while path in self.text:
            n += 1
            path = f"Untitled {n}.md"
        self.text[path] = [""]
        self.tabs.append({"hist": [path], "pos": 0, "mode": "edit"})
        self.cur = len(self.tabs) - 1
        self._shown()
        self.kind = "title"
        self.ask("", "", on_submit=lambda name: self._rename(path, name.strip()))

    def _rename(self, path, name):
        new = f"{name}.md" if name and "/" not in name else path
        if new == path or new in self.text:
            return
        self.text[new] = self.text.pop(path)
        self.caret[new] = self.caret.pop(path, (0, 0))
        self.mru = [new if p == path else p for p in self.mru]
        for tab in self.tabs:
            tab["hist"] = [new if p == path else p for p in tab["hist"]]

    # ---- quick switcher and palette ----
    def _prompt(self, kind):
        self.kind, self.psel = kind, 0
        self.ask("", "", on_submit=self._accept, on_change=lambda _b: setattr(self, "psel", 0))

    def open_switcher(self, seq):
        self._prompt("switcher")

    def open_palette(self, seq):
        self._prompt("palette")

    def _items(self, q):
        """[(label, detail, run)] for the open prompt."""
        q = q.strip()
        if self.kind == "palette":
            ranked = sorted((rank(q, label, label), i) for i, (label, _) in enumerate(COMMANDS) if rank(q, label, label) is not None)
            return [(COMMANDS[i][0], self._key(COMMANDS[i][1]), lambda a=COMMANDS[i][1]: self._run(a)) for _, i in ranked]
        recent = {p: i for i, p in enumerate(self.mru)}
        order = sorted(self.text, key=lambda p: (recent.get(p, len(recent)), p))
        ranked = sorted((rank(q, title_of(p), p), i, p) for i, p in enumerate(order) if rank(q, title_of(p), p) is not None)
        return [(title_of(p), folder_of(p), lambda p=p: self._open_here(p)) for _, _, p in ranked]

    def _accept(self, buf):
        items = self._items(buf)
        if items:
            items[min(self.psel, len(items) - 1)][2]()

    def _run(self, action):
        name = self.HANDLERS.get(action)
        if not name:
            self.toast = "not part of this drill"
            return
        getattr(self, name)("")

    def press(self, c):
        if self.modal is not None and self.kind in ("switcher", "palette") and c in ("Up", "Down"):
            n = len(self._items(self.modal["buf"]))
            self.psel = max(0, min(n - 1, self.psel + (1 if c == "Down" else -1)))
            return ("typed", c)
        return super().press(c)

    # ---- editing ----
    def fallback(self, c):
        path = self._active()
        if path is None or self._tab()["mode"] != "edit":
            return False
        lines = self.text[path]
        line, col = self._caret(path)
        if c in ("Left", "Right", "Up", "Down", "Home", "End"):
            line = min(len(lines) - 1, max(0, line + {"Up": -1, "Down": 1}.get(c, 0)))
            col = {"Left": col - 1, "Right": col + 1, "Home": 0, "End": len(lines[line])}.get(c, col)
            self.caret[path], self.sel = (line, min(len(lines[line]), max(0, col))), None
            return True
        if c not in ("BackSpace", "Return") and base.char_of(c) is None:
            return False
        if self.sel:
            _, c0, c1 = self.sel
            lines[line] = lines[line][:c0] + lines[line][c1:]
            col, self.sel = c0, None
            self.caret[path] = (line, col)
            if c == "BackSpace":
                return True
        if c == "BackSpace" and col > 0:
            lines[line] = lines[line][:col - 1] + lines[line][col:]
            self.caret[path] = (line, col - 1)
            return True
        if c == "Return":
            self._newline(lines, line, col, path)
            return True
        if base.char_of(c) is None:
            return False
        lines[line] = lines[line][:col] + base.char_of(c) + lines[line][col:]
        self.caret[path] = (line, col + 1)
        return True

    def _newline(self, lines, line, col, path):
        """Enter continues a list item, like the editor does."""
        head, tail = lines[line][:col], lines[line][col:]
        m = LINE_PREFIX.match(head)
        prefix = ""
        if m.group(2) and head[m.end():].strip():
            prefix = m.group(1) + m.group(2) + ("[ ] " if m.group(3) else "")
        lines[line] = head
        lines.insert(line + 1, prefix + tail)
        self.caret[path] = (line + 1, len(prefix))

    def bold(self, seq):
        self._wrap("**")

    def italics(self, seq):
        self._wrap("*")

    def strike(self, seq):
        self._wrap("~~")

    def _wrap(self, mark):
        """Wrap the selection, else the word under the caret, else insert an empty pair."""
        path = self._active()
        if path is None or self._tab()["mode"] != "edit":
            return
        line, col = self._caret(path)
        text, n = self.text[path][line], len(mark)
        had_sel = self.sel is not None
        if had_sel:
            _, c0, c1 = self.sel
        else:
            span = word_at(text, col)
            if span is None:
                self.text[path][line] = text[:col] + mark * 2 + text[col:]
                self.caret[path] = (line, col + n)
                return
            c0, c1 = span
        outside = text[c0 - n:c0] == mark and text[c1:c1 + n] == mark and not (mark == "*" and text[c0 - 2:c0] == "**")
        inner = text[c0:c1]
        if outside:
            text, c0, c1 = text[:c0 - n] + inner + text[c1 + n:], c0 - n, c1 - n
        elif len(inner) >= 2 * n and inner.startswith(mark) and inner.endswith(mark):
            text, c1 = text[:c0] + inner[n:-n] + text[c1:], c1 - 2 * n
        else:
            text, c0, c1 = text[:c0] + mark + inner + mark + text[c1:], c0 + n, c1 + n
        self.text[path][line] = text
        self.sel = (line, c0, c1) if had_sel else None
        shift = -n if outside else n
        self.caret[path] = (line, c1 if had_sel else min(len(text), max(0, col + shift)))

    def insert_link(self, seq):
        path = self._active()
        if path is None or self._tab()["mode"] != "edit":
            return
        line, col = self._caret(path)
        text = self.text[path][line]
        if self.sel:
            _, c0, c1 = self.sel
            self.text[path][line] = text[:c0] + "[" + text[c0:c1] + "]()" + text[c1:]
            self.caret[path] = (line, c1 + 3)
        else:
            self.text[path][line] = text[:col] + "[]()" + text[col:]
            self.caret[path] = (line, col + 1)
        self.sel = None

    def checklist(self, seq):
        path = self._active()
        if path is None or self._tab()["mode"] != "edit":
            return
        line, col = self._caret(path)
        text = self.text[path][line]
        m = LINE_PREFIX.match(text)
        box = "[x] " if m.group(4) == " " else "[ ] "
        new = m.group(1) + (m.group(2) or "- ") + box + text[m.end():]
        self.text[path][line] = new
        self.caret[path] = (line, max(0, col + len(new) - len(text)))
        self.sel = None

    # ---- facts ----
    def facts(self):
        path, tab = self._active(), self._tab()
        f = {"note": title_of(path) if path else "", "tabs": len(self.tabs), "mode": tab["mode"] if tab else "",
             "can_back": bool(tab and tab["pos"] > 0), "can_forward": bool(tab and tab["pos"] < len(tab["hist"]) - 1),
             "visited": sorted(self.visited), "notes": len(self.text)}
        if path:
            line, col = self._caret(path)
            f.update({"line": line + 1, "line_text": self.text[path][line]})
        return f

    def exists(self, path):
        return any(p == path or title_of(p) == path for p in self.text)

    # ---- render ----
    def render(self, cols, rows):
        sw = SIDEBAR_W if cols >= 60 else 0
        mw, bh = cols - 3 - sw, rows
        side = self._side(sw, bh) if sw else [[] for _ in range(bh)]
        main = self._main(mw, bh)
        out = [base.pad([(" ", "fg"), ("o" if i == 0 else " ", "accent"), (" ", "fg")] + side[i] + main[i], cols) for i in range(bh)]
        if self.modal is not None and self.kind in ("switcher", "palette"):
            self._draw_list(out, cols)
        elif self.modal is not None and self.kind != "title":
            w = min(60, cols - 6)
            overlay(out, base.box("", self.modal_rows(w), w, 3, True), 3, (cols - w) // 2)
        return out

    def _side(self, w, h):
        body = [[(" Files", "dim")]]
        folders = sorted({folder_of(p) for p in self.text} - {""})
        for folder in folders:
            body.append([(f" ▾ {folder}", "fg")])
            body += [[(f"     {title_of(p)}", "sel" if p == self._active() else "fg")] for p in sorted(self.text) if folder_of(p) == folder]
        body += [[(f"   {title_of(p)}", "sel" if p == self._active() else "fg")] for p in sorted(self.text) if not folder_of(p)]
        rows = [base.pad(body[i], w) if i < len(body) else base.pad([], w) for i in range(h)]
        rows[-1] = base.pad([(f" {VAULT}", "dim")], w)
        return rows

    def _main(self, w, h):
        tab, path = self._tab(), self._active()
        tabs = [(f" {title_of(t['hist'][t['pos']])} × ", "sel" if i == self.cur else "dim") for i, t in enumerate(self.tabs)]
        rows = [base.pad(tabs, w)]
        if path is None:
            hints = [("Create new note", "file-explorer:new-file"), ("Go to file", "switcher:open"), ("Close", "workspace:close")]
            rows += [[]] * 4 + [[("   " + f"{label:<18}{self._key(a)}", "dim")] for label, a in hints]
            return [base.pad(r, w) for r in (rows + [[]] * h)[:h]]
        back = "accent" if tab["pos"] > 0 else "dim"
        fwd = "accent" if tab["pos"] < len(tab["hist"]) - 1 else "dim"
        mode = "Editing" if tab["mode"] == "edit" else "Reading"
        crumb = (folder_of(path) + " / " if folder_of(path) else "") + title_of(path)
        head = [(" ‹ ", back), ("› ", fwd), ("  " + crumb, "dim")]
        rows.append(base.pad(head, w - len(mode) - 1) + [(mode + " ", "dim")])
        rows.append(self._title_row(path))
        rows.append([])
        rows += self._body(path, tab["mode"] == "edit", h - 5, w)
        rows = [base.pad(r, w) for r in (rows + [[]] * h)[:h - 1]]
        return rows + [self._status(path, w)]

    def _title_row(self, path):
        if self.modal is not None and self.kind == "title":
            buf = self.modal["buf"]
            return [("  ", "fg")] + ([(buf, "fg"), (" ", "cursor")] if buf else [(title_of(path), "hl")])
        return [("  " + title_of(path), "accent")]

    def _body(self, path, editing, h, w):
        lines = self.text[path]
        line, col = self._caret(path)
        top = 0 if line < h else line - h + 1
        out = []
        for i in range(top, min(len(lines), top + h)):
            text = lines[i]
            if not editing:
                out.append(self._read_row(text))
                continue
            style = "accent" if text.startswith("#") else "fg"
            cells = [(ch, style) for ch in text] + [(" ", "fg")]
            if self.sel and self.sel[0] == i:
                for j in range(self.sel[1], self.sel[2]):
                    cells[j] = (cells[j][0], "hl")
            elif i == line:
                cells[col] = (cells[col][0], "cursor")
            out.append([("  ", "fg")] + merge(cells[:w - 2]))
        return out

    def _read_row(self, text):
        if text.startswith("#"):
            return [("  " + text.lstrip("# "), "accent")]
        m = LINE_PREFIX.match(text)
        rest = text[m.end():]
        if m.group(3):
            box = ("[x] ", "ok") if m.group(4) != " " else ("[ ] ", "fg")
            return [("  " + m.group(1) + "• ", "fg"), box] + inline_segs(rest)
        if m.group(2):
            return [("  " + m.group(1) + "• ", "fg")] + inline_segs(rest)
        return [("  ", "fg")] + inline_segs(text)

    def _status(self, path, w):
        body = "\n".join(self.text[path])
        links = sum(1 for p, ls in self.text.items() if p != path and f"[[{title_of(path)}]]" in "\n".join(ls))
        right = f"{links} backlinks   {len(body.split())} words   {len(body)} characters "
        return base.pad([(" " * max(0, w - len(right)) + right, "dim")], w)

    def _draw_list(self, out, cols):
        w = min(60, cols - 6)
        inner = w - 2
        buf, cur = self.modal["buf"], self.modal["cur"]
        items = self._items(buf)
        sel = min(self.psel, max(0, len(items) - 1))
        top = max(0, sel - LIST_ROWS + 1)
        hint = "Find or create a note..." if self.kind == "switcher" else "Select a command..."
        field = [(" " + buf[:cur], "fg"), (buf[cur:cur + 1] or " ", "cursor"), (buf[cur + 1:], "fg")] if buf else [(" ", "fg"), (" ", "cursor"), (hint, "dim")]
        body = [field, [("─" * inner, "dim")]]
        for i, (label, detail, _) in enumerate(items[top:top + LIST_ROWS]):
            room = max(0, inner - len(detail) - 1)
            body.append([((" " + label).ljust(room)[:room] + detail + " ", "sel" if top + i == sel else "fg")])
        if not items:
            body.append([(" No matching results", "dim")])
        body.append([(" ↑↓ navigate   Enter open   Esc dismiss", "dim")])
        overlay(out, base.box("", body, w, len(body) + 2, True), 2, (cols - w) // 2)


SIM = ObsidianSim
