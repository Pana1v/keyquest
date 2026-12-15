"""fresh 0.5.7 terminal editor: multi-cursor text editing in a small ROS 2 repo.
Cursors are (head, anchor) offsets into one string, so every edit is a splice."""
import copy

from keyquest import keys
from keyquest.sims import base

FILES = {
    "config/mppi.yaml": """controller_server:
  ros__parameters:
    controller_frequency: 20.0
    controller_plugins: ["FollowPath"]
    FollowPath:
      plugin: "nav2_mppi_controller::MPPIController"
      time_steps: 56
      model_dt: 0.05
      batch_size: 2000
      vx_max: 0.5
      vx_min: -0.35
      vy_max: 0.5
      wz_max: 1.9
      motion_model: "Omni"
      TrajectoryVisualizer:
        trajectory_step: 5
        time_step: 3
local_costmap:
  local_costmap:
    ros__parameters:
      global_frame: odom
      robot_base_frame: base_link
      update_frequency: 5.0
global_costmap:
  global_costmap:
    ros__parameters:
      global_frame: map
      robot_base_frame: base_link
      resolution: 0.05
bt_navigator:
  ros__parameters:
    global_frame: map
    robot_base_frame: base_link
    odom_topic: /odom
""",
    "launch/nav_bringup.launch.py": """from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    use_sim_time = LaunchConfiguration('use_sim_time')
    params_file = LaunchConfiguration('params_file')

    return LaunchDescription([
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('params_file'),
        Node(
            package='nav2_controller',
            executable='controller_server',
            parameters=[params_file, {'use_sim_time': use_sim_time}],
        ),
    ])
""",
    "nav2_params.yaml": """amcl:
  ros__parameters:
    use_sim_time: false
    alpha1: 0.2
    base_frame_id: "base_link"
    global_frame_id: map
    laser_model_type: "likelihood_field"
    max_particles: 2000
    min_particles: 500
planner_server:
  ros__parameters:
    expected_planner_frequency: 20.0
    planner_plugins: ["GridBased"]
    GridBased:
      plugin: "nav2_navfn_planner::NavfnPlanner"
      tolerance: 0.5
      use_astar: false
      allow_unknown: true
smoother_server:
  ros__parameters:
    smoother_plugins: ["simple_smoother"]
    simple_smoother:
      plugin: "nav2_smoother::SimpleSmoother"
      tolerance: 1.0e-10
      max_its: 1000
""",
    "package.xml": """<?xml version="1.0"?>
<package format="3">
  <name>rover_navigation</name>
  <version>0.4.1</version>
</package>
""",
}

LANGS = {"yaml": "YAML", "py": "Python", "xml": "XML"}
COMMANDS = ["Add Cursor at Next Match", "Go to Line", "Move Line Up", "Move Line Down", "Save File",
            "Toggle Comment", "Undo"]
POPUP_ROWS = 6


def lc(t, p):
    return t.count("\n", 0, p), p - (t.rfind("\n", 0, p) + 1)


def at(t, line, col):
    lines = t.split("\n")
    line = max(0, min(line, len(lines) - 1))
    return sum(len(x) + 1 for x in lines[:line]) + max(0, min(col, len(lines[line])))


def isw(ch):
    return ch.isalnum() or ch == "_"


def word_at(t, p):
    s = e = p
    while s > 0 and isw(t[s - 1]):
        s -= 1
    while e < len(t) and isw(t[e]):
        e += 1
    return s, e


def left(t, p):
    return max(0, p - 1)


def right(t, p):
    return min(len(t), p + 1)


def up(t, p):
    l, c = lc(t, p)
    return at(t, l - 1, c) if l else p


def down(t, p):
    l, c = lc(t, p)
    return at(t, l + 1, c)


def run_class(ch):
    return "w" if isw(ch) else "s" if ch.isspace() else "p"


def word_right(t, p):
    while p < len(t) and t[p].isspace():
        p += 1
    kind = run_class(t[p]) if p < len(t) else ""
    while p < len(t) and run_class(t[p]) == kind:
        p += 1
    return p


def word_left(t, p):
    while p > 0 and t[p - 1].isspace():
        p -= 1
    kind = run_class(t[p - 1]) if p else ""
    while p > 0 and run_class(t[p - 1]) == kind:
        p -= 1
    return p


def line_end(t, p):
    e = t.find("\n", p)
    return len(t) if e < 0 else e


def smart_home(t, p):
    s = t.rfind("\n", 0, p) + 1
    first = s
    while first < len(t) and t[first] in " \t":
        first += 1
    return s if p == first else first


MOTIONS = {  # action -> (motion, extends selection)
    "normal.move_left": (left, False), "normal.move_right": (right, False),
    "normal.move_up": (up, False), "normal.move_down": (down, False),
    "normal.move_word_end": (word_right, False), "normal.move_word_left": (word_left, False),
    "normal.move_line_end": (line_end, False), "normal.smart_home": (smart_home, False),
    "normal.move_document_start": (lambda t, p: 0, False),
    "normal.move_document_end": (lambda t, p: len(t), False),
    "normal.select_left": (left, True), "normal.select_right": (right, True),
    "normal.select_up": (up, True), "normal.select_down": (down, True),
    "normal.select_word_end": (word_right, True), "normal.select_word_left": (word_left, True),
    "normal.select_line_end": (line_end, True), "normal.select_smart_home": (smart_home, True),
    "normal.select_document_start": (lambda t, p: 0, True),
    "normal.select_document_end": (lambda t, p: len(t), True),
}


class Buf:
    def __init__(self, path, text):
        self.path, self.text, self.cur = path, text, [[0, 0]]  # cur: [head, anchor], last is primary
        self.undo, self.redo, self.query = [], [], ""

    def dirty(self, disk):
        return self.text != disk[self.path]


class FreshSim(base.Sim):
    tool = "fresh"
    HANDLERS = {a: "motion" for a in MOTIONS}
    HANDLERS.update({
        "normal.add_cursor_next_match": "next_match", "normal.add_cursor_above": "cursor_above",
        "normal.add_cursor_below": "cursor_below", "normal.remove_secondary_cursors": "one_cursor",
        "normal.delete_backward": "del_back", "normal.delete_forward": "del_fwd",
        "normal.delete_word_backward": "del_word", "normal.delete_to_line_end": "del_eol",
        "normal.insert_newline": "newline", "normal.goto_line": "goto", "normal.search": "search",
        "normal.find_next": "find_next", "normal.find_previous": "find_prev",
        "global.quick_open": "open_palette", "global.quick_open_files": "open_files",
        "global.quick_open_buffers": "open_buffers", "normal.save": "save", "normal.toggle_comment": "comment",
        "normal.move_line_up": "line_up", "normal.move_line_down": "line_down",
        "normal.undo": "undo", "normal.redo": "redo", "normal.close_tab": "close_tab",
        "normal.select_all": "select_all",
    })

    def setup(self, start):
        self.disk = copy.deepcopy(FILES)
        self.bufs, self.active, self.top = [], None, 0
        self.msg, self.group, self.edited, self.qo = "", None, False, None
        self.count_words = start.get("count", [])
        self.open_file(start.get("open", "config/mppi.yaml"))
        b = self.buf
        if "at" in start:
            p = b.text.index(start["at"]) + len(start["at"]) // 2
            b.cur = [[p, p]]
        if "line" in start:
            p = at(b.text, start["line"] - 1, 0)
            b.cur = [[p, p]]

    def contexts(self):
        return ("normal", "global")

    @property
    def buf(self):
        return self.bufs[self.active] if self.bufs else None

    def open_file(self, path):
        for i, b in enumerate(self.bufs):
            if b.path == path:
                self.active = i
                return
        self.bufs.append(Buf(path, self.disk[path]))
        self.active = len(self.bufs) - 1

    def press(self, c):
        self.msg, self.edited = "", False
        if self.modal is not None and self.qo is not None and c in ("Up", "Down"):
            n = len(self.candidates(self.modal["buf"]))
            self.qo["sel"] = max(0, min(n - 1, self.qo["sel"] + (1 if c == "Down" else -1)))
            return ("typed", c)
        res = super().press(c)
        if not self.edited:
            self.group = None
        return res

    def fallback(self, c):
        ch = base.char_of(c)
        if ch is None or not self.buf:
            return False
        self.edit(lambda t, s, e: (s, e, ch), "type")
        return True

    # ---- editing core ----
    def snap(self):
        b = self.buf
        b.undo.append((b.text, [list(c) for c in b.cur]))
        b.redo = []

    def edit(self, fn, group=None):
        """fn(text, start, end) -> (start, end, replacement) for each cursor, left to right."""
        b = self.buf
        if not (group and group == self.group):
            self.snap()
        self.group, self.edited = group, True
        delta, new = 0, []
        for h, a in sorted(b.cur, key=lambda c: min(c)):
            s, e, r = fn(b.text, min(h, a) + delta, max(h, a) + delta)
            b.text = b.text[:s] + r + b.text[e:]
            delta += len(r) - (e - s)
            new.append([s + len(r)] * 2)
        b.cur = new

    def merge(self):
        seen, out = set(), []
        for c in self.buf.cur:
            if c[0] not in seen:
                seen.add(c[0])
                out.append(c)
        self.buf.cur = out

    # ---- movement ----
    def motion(self, seq):
        act = next(a for a in self.km.actions_for(seq, self.contexts()) if a in MOTIONS)
        fn, ext = MOTIONS[act]
        b = self.buf
        for c in b.cur:
            h, a = c
            if not ext and h != a and fn in (left, right):
                c[0] = c[1] = min(h, a) if fn is left else max(h, a)
                continue
            c[0] = fn(b.text, h)
            if not ext:
                c[1] = c[0]
        self.merge()

    def select_all(self, seq):
        self.buf.cur = [[len(self.buf.text), 0]]

    def next_match(self, seq):
        b = self.buf
        h, a = b.cur[-1]
        if h == a:
            s, e = word_at(b.text, h)
            if s == e:
                self.msg = "No word under cursor"
                return
            b.cur[-1] = [e, s]
            return
        word = b.text[min(h, a):max(h, a)]
        taken = {min(c) for c in b.cur}
        start = max(h, a)
        for p in [i for i in range(len(b.text)) if b.text.startswith(word, i)]:
            if p >= start and p not in taken:
                break
        else:
            later = [i for i in range(len(b.text)) if b.text.startswith(word, i) and i not in taken]
            if not later:
                self.msg = "No more matches"
                return
            p = later[0]
        b.cur.append([p + len(word), p])
        self.msg = f"{len(b.cur)} cursors, added cursor at next match"

    def add_cursor_line(self, step):
        b = self.buf
        h = b.cur[-1][0]
        l, c = lc(b.text, h)
        p = at(b.text, l + step, c)
        if p != h and not any(x[0] == p for x in b.cur):
            b.cur.append([p, p])

    def cursor_above(self, seq):
        self.add_cursor_line(-1)

    def cursor_below(self, seq):
        self.add_cursor_line(1)

    def one_cursor(self, seq):
        b = self.buf
        b.cur = [b.cur[-1]] if len(b.cur) > 1 else [[b.cur[-1][0]] * 2]

    # ---- deletion and typing ----
    def del_back(self, seq):
        self.edit(lambda t, s, e: (s, e, "") if s != e else (max(0, s - 1), e, ""))

    def del_fwd(self, seq):
        self.edit(lambda t, s, e: (s, e, "") if s != e else (s, min(len(t), e + 1), ""))

    def del_word(self, seq):
        self.edit(lambda t, s, e: (s, e, "") if s != e else (word_left(t, s), e, ""))

    def del_eol(self, seq):
        self.edit(lambda t, s, e: (s, line_end(t, e), ""))

    def newline(self, seq):
        def nl(t, s, e):
            ls = t.rfind("\n", 0, s) + 1
            return s, e, "\n" + t[ls:len(t[ls:]) - len(t[ls:].lstrip(" ")) + ls]
        self.edit(nl)

    # ---- prompts ----
    def goto(self, seq):
        def go(buf):
            if not buf.isdigit():
                return
            p = at(self.buf.text, int(buf) - 1, 0)
            self.buf.cur = [[p, p]]
        self.ask("Go to line", on_submit=go)

    def search(self, seq):
        def go(buf):
            if buf:
                self.buf.query = buf
                self.jump_match(1)
                n = len(self.matches())
                self.msg = f"Found {n} match{'es' if n != 1 else ''} for '{buf}'" if n else self.msg
        self.ask("Search", on_submit=go)

    def matches(self):
        b = self.buf
        return [i for i in range(len(b.text)) if b.query and b.text.startswith(b.query, i)]

    def jump_match(self, step):
        b = self.buf
        ms = self.matches()
        if not ms:
            self.msg = f"No matches found for '{b.query}'"
            return
        h = b.cur[-1][0]
        after = [m for m in ms if m > h] if step > 0 else [m for m in ms if m < h]
        p = (after or ms)[0 if step > 0 else -1]
        b.cur = [[p, p]]
        self.msg = f"Match {ms.index(p) + 1} of {len(ms)}"

    def find_next(self, seq):
        self.jump_match(1)

    def find_prev(self, seq):
        self.jump_match(-1)

    def candidates(self, buf):
        """Quick open lists by the prefix typed in the prompt: '>' commands, '#' tabs, ':' line, else files."""
        pool = {">": COMMANDS, "#": [b.path for b in self.bufs], ":": []}.get(buf[:1])
        q = buf if pool is None else buf[1:]
        pool = sorted(self.disk) if pool is None else pool

        def hit(item):
            it = iter(item.lower())
            return all(ch in it for ch in q.lower())
        # fresh ranks by fuzzy score; basename prefix first is the part drills rely on
        return sorted((p for p in pool if hit(p)), key=lambda p: not p.split("/")[-1].lower().startswith(q.lower()))

    def open_palette(self, seq):
        self.quick_open(">")

    def open_files(self, seq):
        self.quick_open("")

    def open_buffers(self, seq):
        self.quick_open("#")

    def quick_open(self, prefix):
        self.qo = {"sel": 0}

        def done(buf):
            c = self.candidates(buf)
            sel = min(self.qo["sel"], len(c) - 1)
            self.qo = None
            if not c:
                return
            if buf[:1] == ">":
                self.msg = "Commands are not part of this drill"
                return
            self.open_file(c[sel])
            self.msg = f"Opened {c[sel]}"
        self.ask("", buf=prefix, on_submit=done, on_cancel=lambda: setattr(self, "qo", None),
                 on_change=lambda _b: self.qo.update(sel=0))

    # ---- file and line operations ----
    def save(self, seq):
        b = self.buf
        self.disk[b.path] = b.text
        self.msg = "Saved"

    def close_tab(self, seq):
        b = self.buf

        def close():
            self.bufs.remove(b)
            self.active = len(self.bufs) - 1 if self.bufs else None
        if b.dirty(self.disk):
            self.confirm(f"'{b.path}' modified. Save and close", lambda: (self.save(seq), close()))
            return
        close()

    def comment(self, seq):
        b = self.buf
        if not b.path.endswith((".yaml", ".py")):
            self.msg = "No comment syntax for this file type"
            return
        self.snap()
        self.group, self.edited = None, True
        lines = set()
        for h, a in b.cur:
            s, e = min(h, a), max(h, a)
            (l1, _), (l2, c2) = lc(b.text, s), lc(b.text, e)
            lines |= set(range(l1, l2 + (0 if c2 == 0 and l2 > l1 else 1)))
        rows = b.text.split("\n")
        undo = all(rows[l].lstrip().startswith("#") for l in lines if rows[l].strip())
        starts = [0]
        for r in rows:
            starts.append(starts[-1] + len(r) + 1)
        edits = []  # (offset, +n inserted | -n removed)
        for l in sorted(lines):
            if not rows[l].strip():
                continue
            if not undo:
                edits.append((starts[l], 2))
                rows[l] = "# " + rows[l]
                continue
            i = len(rows[l]) - len(rows[l].lstrip())
            n = 2 if rows[l][i:i + 2] == "# " else 1
            edits.append((starts[l] + i, -n))
            rows[l] = rows[l][:i] + rows[l][i + n:]
        b.text = "\n".join(rows)

        def shift(p):
            for ep, n in edits:
                if n > 0 and p >= ep:
                    p += n
                elif n < 0 and p >= ep - n:
                    p += n
                elif n < 0 and p > ep:
                    p = ep
            return p
        b.cur = [[shift(h), shift(a)] for h, a in b.cur]
        self.msg = f"{'Uncommented' if undo else 'Commented'} {len(edits)} line(s)"

    def line_up(self, seq):
        self.shift_block(-1)

    def line_down(self, seq):
        self.shift_block(1)

    def shift_block(self, step):
        b = self.buf
        rows = b.text.split("\n")
        h, a = b.cur[-1]
        (l1, _), (l2, c2) = lc(b.text, min(h, a)), lc(b.text, max(h, a))
        l2 -= 1 if c2 == 0 and l2 > l1 else 0
        other = l1 - 1 if step < 0 else l2 + 1
        if other < 0 or other >= len(rows) - (1 if rows[-1] == "" else 0):
            return
        self.snap()
        self.group, self.edited = None, True
        block = rows[l1:l2 + 1]
        if step < 0:
            rows[other:l2 + 1] = block + [rows[other]]
        else:
            rows[l1:other + 1] = [rows[other]] + block
        n = len(block)

        def relocate(p):
            l, c = lc(b.text, p)
            if l1 <= l <= l2:
                l += step
            elif l == other:
                l = other + (n if step < 0 else -n)
            return l, c
        spots = [(relocate(h), relocate(a)) for h, a in b.cur]
        b.text = "\n".join(rows)
        b.cur = [[at(b.text, *x), at(b.text, *y)] for x, y in spots]

    def undo(self, seq):
        b = self.buf
        if not b.undo:
            return
        b.redo.append((b.text, [list(c) for c in b.cur]))
        b.text, b.cur = b.undo.pop()
        self.edited = False

    def redo(self, seq):
        b = self.buf
        if not b.redo:
            return
        b.undo.append((b.text, [list(c) for c in b.cur]))
        b.text, b.cur = b.redo.pop()

    # ---- facts ----
    def modal_rows(self, cols):
        m = self.modal
        if m is None or m.get("confirm"):
            return super().modal_rows(cols)
        lead = f"{m['title']}: " if m["title"] else ""
        buf, cur = m["buf"], m["cur"]
        return [[(lead, "accent"), (buf[:cur], "fg"), (buf[cur:cur + 1] or " ", "cursor"), (buf[cur + 1:], "fg")]]

    def facts(self):
        b = self.buf
        f = {"active": b.path if b else None, "tabs": [x.path for x in self.bufs],
             "dirty": bool(b and b.dirty(self.disk)), "cursors": len(b.cur) if b else 0}
        if b:
            h, a = b.cur[-1]
            f["line"], f["col"] = lc(b.text, h)[0] + 1, lc(b.text, h)[1] + 1
            f["selection"] = b.text[min(h, a):max(h, a)]
            f["search"] = b.query
        for path, text in self.disk.items():
            for n, row in enumerate(text.split("\n"), 1):
                f[f"disk:{path}:{n}"] = row
            for w in self.count_words:
                f[f"disk_count:{path}:{w}"] = text.count(w)
        return f

    # ---- render ----
    def line_segs(self, b, off, text):
        sel = [(min(c), max(c)) for c in b.cur if c[0] != c[1]]
        heads = {c[0] for c in b.cur}
        segs = []
        for j, ch in enumerate(text + " "):
            p = off + j
            st = "cursor" if p in heads else "sel" if any(s <= p < e for s, e in sel) else "fg"
            if j == len(text) and st == "fg":
                break
            if segs and segs[-1][1] == st:
                segs[-1] = (segs[-1][0] + ch, st)
            else:
                segs.append((ch, st))
        return segs

    def render(self, cols, rows):
        out = [[(" File   Edit   View   Selection   Go   LSP   Help", "dim")]]
        tabs = []
        for i, b in enumerate(self.bufs):
            name = b.path.split("/")[-1] + ("*" if b.dirty(self.disk) else "")
            tabs.append((f" {name} × ", "sel" if i == self.active else "dim"))
        out.append(tabs + [("   +", "dim")])
        m = self.modal
        prompt = [] if m is None else [self.modal_rows(cols)[0]]
        if m is not None and not self.qo and m["title"] == "Search":
            prompt.insert(0, [("  [ ] Case Sensitive (Alt+C)   [ ] Whole Word (Alt+W)   [ ] Regex (Alt+R)", "dim")])
        h = rows - 3 - (len(prompt) if self.qo is None else 0)
        b = self.buf
        body = []
        if b is None:
            body = [[("~", "dim")] for _ in range(h)]
        else:
            ln = lc(b.text, b.cur[-1][0])[0]
            self.top = min(self.top, ln)
            self.top = max(self.top, ln - h + 1)
            lines = b.text.split("\n")
            curlines = {lc(b.text, c[0])[0] for c in b.cur}
            off = sum(len(x) + 1 for x in lines[:self.top])
            for i in range(self.top, self.top + h):
                if i >= len(lines):
                    body.append([("~", "dim")])
                    continue
                gut = ("│" if i in curlines else " ") + f"{i + 1:>2}" + " │ "
                body.append([(gut, "accent" if i in curlines else "dim")] + self.line_segs(b, off, lines[i]))
                off += len(lines[i]) + 1
        if self.qo is not None:
            c = self.candidates(m["buf"])[:POPUP_ROWS]
            items = [[(f"  {p}", "sel" if i == self.qo["sel"] else "fg")] for i, p in enumerate(c)]
            pop = base.box("", items, cols, len(items) + 2)
            pop.append([("  file  |  >command  |  :line  |  #buffer", "dim")])
            body[h - len(pop):] = pop
        out += body
        if self.qo is not None:
            out += prompt
            return [base.pad(r, cols) for r in out[:rows]]
        lang = LANGS.get(b.path.rsplit(".", 1)[-1], "Text") if b else ""
        pos = f"Ln {lc(b.text, b.cur[-1][0])[0] + 1}, Col {lc(b.text, b.cur[-1][0])[1] + 1}" if b else ""
        note = self.msg or (f"{len(b.cur)} cursors" if b and len(b.cur) > 1 else "")
        left_t = f" Trusted  Local  {pos}    {note}"
        right = f"LF  ASCII  {lang}   LSP (off)   Palette: {keys.pretty(self.km.keys('global.quick_open')[0])}"
        out.append([(left_t + " " * max(1, cols - len(left_t) - len(right)) + right, "dim")])
        out += prompt
        return [base.pad(r, cols) for r in out[:rows]]


SIM = FreshSim
