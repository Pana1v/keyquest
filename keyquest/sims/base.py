"""Shared simulator core: key dispatch, modal text input, rendering helpers, mission checks.

A sim is a small state machine for one tool. The app feeds it canonical chords (keys.chord form)
and draws what render() returns. Missions are data (missions/<tool>.json) checked against facts().

Render format: a list of rows; each row is a list of (text, style) segments.
Styles: "fg" normal, "dim" secondary, "accent" active border/title, "sel" selected row,
"hl" highlight (match, marked item), "ok" added/staged, "err" removed/error, "cursor" text cursor.
"""

import re

PRINTABLE_EXTRA = {"space": " "}


def char_of(c):
    """The character a chord types, or None ('A' -> 'A', 'space' -> ' ', 'Ctrl+a' -> None)."""
    if c in PRINTABLE_EXTRA:
        return PRINTABLE_EXTRA[c]
    return c if len(c) == 1 else None


class Sim:
    tool = ""
    HANDLERS = {}  # action id -> method name; method(self, seq) where seq is the chord sequence pressed

    def __init__(self, km, start=None):
        self.km = km            # keys.Keymap for this tool and mode
        self.pending = ""       # started multi-key sequence ("g", "Ctrl+b")
        self.toast = ""         # one-line feedback shown under the stage
        self.modal = None       # {"title": str, "buf": str, "on_submit": fn(buf), "on_cancel": fn() | None}
        self.setup(start or {})

    # ---- override points ----
    def setup(self, start):
        """Build the world from the mission's "start" dict."""

    def contexts(self):
        """Key contexts to search, most specific first (yazi: ("mgr",), lazygit: ("files", "universal"))."""
        return ("",)

    def fallback(self, c):
        """Unbound chord outside a modal. Return True if consumed (shell / editor typing)."""
        return False

    def facts(self):
        """Flat dict of observable state for mission checks."""
        return {}

    def exists(self, path):
        """For "exists"/"missing" checks; file-manager style sims override."""
        return False

    def render(self, cols, rows):
        return []

    def hint_keys(self, action):
        """Full key sequences shown in hints; a sim with a prefix key (tmux) prepends it."""
        return self.km.keys(action)

    # ---- dispatch ----
    def press(self, c):
        """Feed one chord. Returns (kind, detail):
        ("action", id) handled, ("pending", seq) waiting for more keys, ("typed", c) went to a text field,
        ("unsim", id) bound but not simulated, ("unbound", seq) nothing happened."""
        self.toast = ""
        if self.modal is not None:
            return self._modal_key(c)
        seq = f"{self.pending} {c}" if self.pending else c
        acts = self.km.actions_for(seq, self.contexts())
        if acts:
            self.pending = ""
            for a in acts:
                name = self.HANDLERS.get(a)
                if name:
                    getattr(self, name)(seq)
                    return ("action", a)
            self.toast = f"{self.km.table[acts[0]]['desc']}: not part of this drill"
            return ("unsim", acts[0])
        if self.km.is_prefix(seq, self.contexts()):
            self.pending = seq
            return ("pending", seq)
        self.pending = ""
        if self.fallback(c):
            return ("typed", c)
        self.toast = f"{seq} does nothing here"
        return ("unbound", seq)

    def ask(self, title, buf="", on_submit=None, on_cancel=None, cursor=None, on_change=None):
        """Open a one-line text prompt. Return submits, Escape cancels, BackSpace deletes.
        on_change(buf) runs after every edit (yazi filter, live search)."""
        self.modal = {"title": title, "buf": buf, "cur": len(buf) if cursor is None else cursor,
                      "on_submit": on_submit, "on_cancel": on_cancel, "on_change": on_change}

    def confirm(self, title, on_yes):
        """Yes/no prompt: Return or y confirms, Escape or n cancels."""
        self.modal = {"title": title, "confirm": True, "on_submit": lambda _b: on_yes(), "on_cancel": None}

    def _modal_key(self, c):
        m = self.modal
        if c == "Escape" or (m.get("confirm") and c == "n"):
            self.modal = None
            if m["on_cancel"]:
                m["on_cancel"]()
            return ("typed", c)
        if c == "Return" or (m.get("confirm") and c == "y"):
            self.modal = None
            if m["on_submit"]:
                m["on_submit"](m.get("buf", ""))
            return ("typed", c)
        if m.get("confirm"):
            return ("unbound", c)
        if c == "BackSpace":
            if m["cur"] > 0:
                m["buf"] = m["buf"][:m["cur"] - 1] + m["buf"][m["cur"]:]
                m["cur"] -= 1
        elif c == "Left":
            m["cur"] = max(0, m["cur"] - 1)
        elif c == "Right":
            m["cur"] = min(len(m["buf"]), m["cur"] + 1)
        elif char_of(c) is not None:
            m["buf"] = m["buf"][:m["cur"]] + char_of(c) + m["buf"][m["cur"]:]
            m["cur"] += 1
        else:
            return ("unbound", c)
        if m.get("on_change"):
            m["on_change"](m["buf"])
        return ("typed", c)

    def modal_rows(self, cols):
        """Rows for the open prompt, for render() to append at the bottom."""
        if self.modal is None:
            return []
        m = self.modal
        if m.get("confirm"):
            return [[(f" {m['title']} ", "accent"), ("  y/Enter yes, n/Esc no", "dim")]]
        buf, cur = m["buf"], m["cur"]
        return [[(f" {m['title']}: ", "accent"), (buf[:cur], "fg"), ((buf[cur:cur + 1] or " "), "cursor"),
                 (buf[cur + 1:], "fg")]]


# ---- render helpers ----

def pad(row, width):
    """Clip or pad a row of segments to exactly width cells."""
    out, used = [], 0
    for text, style in row:
        if used >= width:
            break
        text = text[:width - used]
        out.append((text, style))
        used += len(text)
    if used < width:
        out.append((" " * (width - used), "fg"))
    return out


def box(title, body, width, height, active=False):
    """Rounded box (lazygit/yazi borders) around body rows; returns height rows of width cells."""
    style = "accent" if active else "dim"
    inner = width - 2
    t = f" {title} " if title else ""
    rows = [[("╭", style), (t[:inner], style), ("─" * max(0, inner - len(t)), style), ("╮", style)]]
    for i in range(height - 2):
        line = body[i] if i < len(body) else []
        rows.append([("│", style)] + pad(line, inner) + [("│", style)])
    rows.append([("╰" + "─" * inner + "╯", style)])
    return rows


def hstack(*blocks):
    """Join equal-height blocks side by side."""
    return [sum((b[i] for b in blocks), []) for i in range(len(blocks[0]))]


def cut(row, a, b):
    """Segments of row covering cells [a, b)."""
    out, pos = [], 0
    for text, style in row:
        lo, hi = max(a, pos), min(b, pos + len(text))
        if lo < hi:
            out.append((text[lo - pos:hi - pos], style))
        pos += len(text)
    return out


def overlay(rows, block, top, left):
    """Draw block (rows of segments) over rows at (top, left), clipped to the bottom edge."""
    for i, brow in enumerate(block):
        if top + i >= len(rows):
            break
        width = sum(len(t) for t, _ in brow)
        old = rows[top + i]
        rows[top + i] = cut(old, 0, left) + brow + cut(old, left + width, 10 ** 6)


def merge(cells):
    """[(char, style)] -> segments."""
    out = []
    for ch, style in cells:
        if out and out[-1][1] == style:
            out[-1] = (out[-1][0] + ch, style)
        else:
            out.append((ch, style))
    return out


# ---- fuzzy matching ----

def subseq(q, s):
    it = iter(s)
    return all(ch in it for ch in q)


def rank(q, label, full):
    """Quick-switcher ordering: substring of the name, fuzzy name, fuzzy path. None when no match."""
    q, label, full = q.lower(), label.lower(), full.lower()
    if q in label:
        return 0
    if subseq(q, label):
        return 1
    return 2 if subseq(q, full) else None


def word_at(text, col):
    for m in re.finditer(r"\w+", text):
        if m.start() <= col <= m.end():
            return m.start(), m.end()
    return None


# ---- missions ----

def solution_for(mission, mode):
    """Action list for this mode, or None when the mission can't be done with these keys."""
    sol = mission["solution"]
    return sol.get(mode) if isinstance(sol, dict) else sol


def chords_for(km, solution):
    """Expand a solution into the chords a perfect player presses.
    Steps: an action id (its first key in this mode), or {"type": "text"} typed char by char,
    or {"keys": "Return"} a literal chord sequence. Returns None if an action has no key in this mode."""
    out = []
    for step in solution:
        if isinstance(step, dict) and "type" in step:
            out += ["space" if ch == " " else ch for ch in step["type"]]
        elif isinstance(step, dict):
            out += step["keys"].split(" ")
        else:
            ks = km.keys(step) if step in km.table else []
            if not ks:
                return None
            out += ks[0].split(" ")
    return out


def check(sim, spec):
    """True when the sim's state meets a mission's "check" dict.
    Keys: "exists": [paths], "missing": [paths], anything else compared to facts()[key]."""
    facts = sim.facts()
    for k, v in spec.items():
        if k == "exists":
            if not all(sim.exists(p) for p in v):
                return False
        elif k == "missing":
            if any(sim.exists(p) for p in v):
                return False
        elif facts.get(k) != v:
            return False
    return True
