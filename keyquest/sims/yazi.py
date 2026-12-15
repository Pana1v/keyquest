"""yazi: three-column file manager over a small fake home directory."""
import posixpath

from keyquest.sims import base

HOME = "/home/dev"
DEFAULT_PROJECT = "workspaces/rover_ws/src/rover_nav"
PROJECT_MARK = "@project"
MAX_TABS = 9
MIN_GOTO_DEPTH = 3  # shallower custom gotos (~/workspaces) are too broad to be "the project"

# path relative to HOME -> size in bytes (None = directory)
FILES = {
    ".bashrc": 3_800,
    ".config/yazi/keymap.toml": 1_900, ".config/yazi/yazi.toml": 1_400, ".config/yazi/theme.toml": 2_600,
    "Downloads/notes.md": 640, "Downloads/params.yaml": 910,
    "Downloads/rosbag_2026_12_09.mcap": 48_300_000, "Downloads/rosbag_2026_12_11.mcap": 112_000_000,
    "Documents/repositories/dotfiles/README.md": 4_200,
    "Documents/repositories/dotfiles/install.sh": 2_100,
    "Documents/repositories/keyquest/README.md": 1_700,
    "Documents/repositories/keyquest/keyquest/app.py": 9_800,
    "bags/aisle_scan.mcap": 31_000_000, "bags/calib_run.mcap": 12_400_000, "bags/charging_test.mcap": 22_800_000,
    "bags/corridor_loop.mcap": 64_000_000, "bags/slam_map.mcap": 91_000_000, "bags/warehouse_a.mcap": 55_500_000,
    "bags/wheel_odom.mcap": 8_100_000, "bags/zigzag.mcap": 17_300_000,
    "workspaces/rover_ws/build/COLCON_IGNORE": 0, "workspaces/rover_ws/install/setup.bash": 1_200,
    "workspaces/rover_ws/log/latest_build": 0,
    "workspaces/rover_wt/jazzy-port/README.md": 980,
    "workspaces/rover_wt/jazzy-port/package.xml": 1_100,
}

# The project folder lives wherever the deepest custom goto points (see project_root), so its files are relative to it.
PROJECT_FILES = {
    ".git/HEAD": 21,
    ".gitignore": 74,
    "README.md": 2_300,
    "package.xml": 1_100,
    "launch/bringup.launch.py": 3_400,
    "launch/nav2.launch.py": 2_800,
    "launch/teleop.launch.py": 1_900,
    "config/mppi.yaml": 1_600,
    "config/nav2_params.yaml": 7_400,
    "config/nav2_params.yaml.bak": 7_100,
    "config/slam.yaml": 820,
}

# modified time as "MM-DD HH:MM" so strings sort by age; anything not listed is old
MTIMES = {
    "bags/aisle_scan.mcap": "12-02 16:40", "bags/calib_run.mcap": "12-03 09:15", "bags/charging_test.mcap": "12-05 11:05",
    "bags/corridor_loop.mcap": "12-08 14:30", "bags/slam_map.mcap": "12-12 10:20", "bags/warehouse_a.mcap": "12-06 17:45",
    "bags/wheel_odom.mcap": "12-04 08:50", "bags/zigzag.mcap": "12-09 13:10",
}
OLD_MTIME = "11-20 08:00"
SEARCH = "search"  # key in self.cur for the hovered search result
TAB_STATE = ("cwd", "cur", "sel", "flt", "flts", "find", "vis", "hide", "sort", "linemode", "hist", "hi", "low", "sres")


TEXT = {
    "Downloads/notes.md": ["# Site notes", "", "- corridor 4 clears at 0.12 m", "- retest mppi after tuning"],
    "Downloads/params.yaml": ["controller_server:", "  ros__parameters:", "    FollowPath:", "      plugin: nav2_mppi_controller::MPPIController"],
    ".bashrc": ["export ROS_DOMAIN_ID=7", "source /opt/ros/jazzy/setup.bash", "alias cb='colcon build --symlink-install'"],
}

PROJECT_TEXT = {
    "README.md": ["# rover_nav", "", "Rover navigation stack: bringup, Nav2, SLAM."],
    "config/mppi.yaml": ["controller_server:", "  ros__parameters:", "    FollowPath:", "      motion_model: Omni", "      batch_size: 2000"],
    "config/nav2_params.yaml": ["bt_navigator:", "  ros__parameters:", "    global_frame: map", "    robot_base_frame: base_link"],
    "launch/bringup.launch.py": ["from launch import LaunchDescription", "", "def generate_launch_description():"],
}

BASE_DIRS = {"/".join(rel.split("/")[:i]) for rel in FILES for i in range(1, len(rel.split("/")))}


def custom_gotos(table):
    """mgr.cd actions bound only by the user's own keymap, never by yazi's defaults."""
    return [a for a, v in table.items() if a.startswith("mgr.cd ~/") and not v["stock"] and v["mine"]]


def project_goto(table):
    """The custom goto that lands in the project: the deepest unused folder, or None.
    The project is placed there so a custom goto and stepping down from home reach the same files."""
    best = None
    for action in custom_gotos(table):
        rel = action[len("mgr.cd ~/"):].rstrip("/")
        depth = rel.count("/") + 1
        if depth < MIN_GOTO_DEPTH or rel in BASE_DIRS:
            continue
        if best is None or (depth, rel) > best[0]:
            best = ((depth, rel), action)
    return best[1] if best else None


def project_root(table, mode):
    """Folder (relative to home) holding the sim's project. Stock mode never uses custom gotos."""
    action = project_goto(table) if mode == "mine" else None
    return action[len("mgr.cd ~/"):].rstrip("/") if action else DEFAULT_PROJECT


def resolve_solutions(missions, table):
    """Swap the "mgr.cd @project" placeholder in mine solutions for the user's real goto action.
    With no such goto, mine uses its "mine_stepwise" solution (stepping down from home)."""
    action = project_goto(table)

    def fill(steps):
        return [action if s == f"mgr.cd {PROJECT_MARK}" else s for s in steps]

    for m in missions:
        sol = m["solution"]
        if isinstance(sol, dict) and any(s == f"mgr.cd {PROJECT_MARK}" for s in sol.get("mine", [])):
            sol["mine"] = fill(sol["mine"]) if action else sol["mine_stepwise"]
        if isinstance(sol, dict):
            sol.pop("mine_stepwise", None)
        if "teaches" in m:
            m["teaches"] = [s for s in fill(m["teaches"]) if s and s != f"mgr.cd {PROJECT_MARK}"]
    return missions


def human(n):
    if n < 1000:
        return f"{n}B"
    for unit in "KMG":
        n /= 1000
        if n < 1000:
            return f"{n:.1f}{unit}" if n < 10 else f"{n:.0f}{unit}"
    return f"{n:.0f}G"


def short(path):
    return "~" + path[len(HOME):] if path == HOME or path.startswith(HOME + "/") else path


def expand(path):
    return HOME + path[1:] if path.startswith("~") else path


class YaziSim(base.Sim):
    tool = "yazi"
    HANDLERS = {
        "mgr.arrow next": "next", "mgr.arrow prev": "prev", "mgr.arrow top": "top", "mgr.arrow bot": "bot",
        "mgr.arrow 50%": "half_down", "mgr.arrow -50%": "half_up",
        "mgr.enter": "enter", "mgr.leave": "leave", "mgr.open": "open", "mgr.plugin smart-enter": "smart_enter",
        "mgr.plugin toggle-pane max-preview": "max_preview",
        "mgr.cd --interactive": "cd_ask",
        "mgr.visual_mode": "visual", "mgr.visual_mode --unset": "visual_unset",
        "mgr.toggle; arrow 1": "toggle", "mgr.toggle_all": "invert", "mgr.toggle_all --state=on": "select_all",
        "mgr.yank": "yank", "mgr.yank --cut": "cut", "mgr.unyank": "unyank",
        "mgr.paste": "paste", "mgr.paste --force": "paste_force",
        "mgr.remove": "remove", "mgr.remove --permanently": "remove_hard",
        "mgr.rename --cursor=before_ext": "rename", "mgr.create": "create",
        "mgr.find --smart": "find_next_dir", "mgr.find --previous --smart": "find_prev_dir",
        "mgr.find_arrow": "find_next", "mgr.find_arrow --previous": "find_prev",
        "mgr.filter --smart": "filter", "mgr.escape": "escape", "mgr.hidden toggle": "hidden",
        "mgr.copy path": "copy_path", "mgr.copy dirpath": "copy_dir", "mgr.copy filename": "copy_name",
        "mgr.copy name_without_ext": "copy_stem", "mgr.quit": "quit", "mgr.quit --no-cwd-file": "quit",
        "mgr.back": "back", "mgr.forward": "forward", "mgr.tab_create --current": "tab_create",
        "mgr.search --via=fd": "search_fd", "mgr.escape --search": "escape_search",
        "mgr.sort mtime --reverse=no; linemode mtime": "sort_mtime",
        "mgr.sort mtime --reverse=yes; linemode mtime": "sort_mtime_rev",
        "mgr.sort alphabetical --reverse=no": "sort_name", "mgr.sort alphabetical --reverse=yes": "sort_name_rev",
    }

    def contexts(self):
        return ("mgr",)

    def setup(self, start):
        root = project_root(self.km.table, self.km.mode)
        self.root = f"{HOME}/{root}"
        self.fs = {HOME: None}
        files = dict(FILES)
        files.update({f"{root}/{rel}": size for rel, size in PROJECT_FILES.items()})
        for rel, size in files.items():
            parts = rel.split("/")
            for i in range(1, len(parts)):
                self.fs[f"{HOME}/{'/'.join(parts[:i])}"] = None
            self.fs[f"{HOME}/{rel}"] = size
        self.fs[f"{HOME}/Documents/repositories"] = None
        if self.km.mode == "mine":
            for action in custom_gotos(self.km.table):
                self.fs.setdefault(expand(action[len("mgr.cd "):]).rstrip("/"), None)
        self.text = {f"{HOME}/{k}": v for k, v in TEXT.items()}
        self.text.update({f"{self.root}/{k}": v for k, v in PROJECT_TEXT.items()})
        self.HANDLERS = dict(self.HANDLERS)
        for a in self.km.table:
            if a.startswith("mgr.cd ") and "--interactive" not in a:
                self.HANDLERS[a] = "cd"
            if a.startswith("mgr.tab_switch "):
                self.HANDLERS[a] = "tab_switch"
        self.cwd = self.abs(start.get("cwd", "~"))
        self.hide = not start.get("show_hidden", self.km.mode == "mine")
        self.linemode = "size" if self.km.mode == "mine" else "none"
        self.sort = ("alphabetical", False)
        self.hist = [self.abs(p) for p in start.get("history", [])] + [self.cwd]
        self.hi = self.low = len(self.hist) - 1
        self.sres = None  # fd search: (query, result paths) listed in place of the folder
        self.tabs, self.tab = [None], 0
        self.cur = {}
        self.sel = set()
        self.yanked, self.yank_cut = [], False
        self.trashed, self.clip, self.opened = [], "", ""
        self.flt, self.find, self.maxed, self.quit_ = "", "", False, False
        self.flts = {}  # filter per folder, like yazi; self.flt is the current folder's
        self.vis = None  # visual mode: (anchor, selection before, unset)

    def _modal_key(self, c):
        """yazi inputs start in insert mode: the first Esc leaves it, the second closes the prompt."""
        m = self.modal
        if m.get("confirm"):
            return super()._modal_key(c)
        if c == "Escape" and not m.get("normal"):
            m["normal"] = True
            return ("typed", c)
        if m.get("normal") and c not in ("Escape", "Return"):
            m["normal"] = c not in ("i", "a")
            return ("typed", c)
        return super()._modal_key(c)

    # ---- fs helpers ----
    def kids(self, d):
        return [p for p in self.fs if p != d and posixpath.dirname(p) == d]

    def has(self, s, pat):
        return pat in s if pat != pat.lower() else pat in s.lower()

    def mtime(self, p):
        return MTIMES.get(p[len(HOME) + 1:], OLD_MTIME)

    def ordered(self, paths, name):
        """Folders first, then files; each group by the tab's sort."""
        key, rev = self.sort
        sort_key = (lambda p: (self.mtime(p), name(p))) if key == "mtime" else name
        groups = ([p for p in paths if self.fs[p] is None], [p for p in paths if self.fs[p] is not None])
        return [p for g in groups for p in sorted(g, key=sort_key, reverse=rev)]

    def entries(self, d=None):
        d = d or self.cwd
        if self.sres and d == self.cwd:
            return self.ordered([p for p in self.sres[1] if p in self.fs], lambda p: self.label(p).lower())
        flt = self.flt if d == self.cwd else self.flts.get(d, "")
        out = []
        for p in self.kids(d):
            name = posixpath.basename(p)
            if self.hide and name.startswith("."):
                continue
            if flt and not self.has(name, flt):
                continue
            out.append(p)
        return self.ordered(out, lambda p: posixpath.basename(p).lower())

    def label(self, p):
        """Name shown in a listing: search results show their path below the searched folder."""
        if self.sres and p.startswith(self.cwd + "/"):
            return p[len(self.cwd) + 1:]
        return posixpath.basename(p)

    def hovered(self):
        es = self.entries()
        if not es:
            return None
        if self.sres:
            return next((p for p in es if p == self.cur.get(SEARCH)), es[0])
        want = self.cur.get(self.cwd)
        return next((p for p in es if posixpath.basename(p) == want), es[0])

    def hover(self, path):
        if self.sres:
            self.cur[SEARCH] = path
            return
        self.cur[self.cwd] = posixpath.basename(path)

    def move(self, step):
        es = self.entries()
        h = self.hovered()
        if h is None:
            return
        self.hover(es[max(0, min(len(es) - 1, es.index(h) + step))])
        self.sync_vis()

    def sync_vis(self):
        if not self.vis:
            return
        anchor, base, unset = self.vis
        es, h = self.entries(), self.hovered()
        if anchor not in es or h is None:
            self.vis = None
            return
        a, b = sorted((es.index(anchor), es.index(h)))
        span = set(es[a:b + 1])
        self.sel = base - span if unset else base | span

    def start_vis(self, unset):
        h = self.hovered()
        if h is None:
            return
        self.vis = (h, set(self.sel), unset)
        self.sync_vis()

    def visual(self, seq):
        self.start_vis(False)

    def visual_unset(self, seq):
        self.start_vis(True)

    def abs(self, path):
        """Mission paths: ~ is home, "@project/x" is inside the project folder."""
        return self.root + path[len(PROJECT_MARK):] if path.startswith(PROJECT_MARK) else expand(path)

    def in_project(self, path):
        """Path relative to the project folder ("" for the folder itself), None outside it."""
        if path == self.root:
            return ""
        return path[len(self.root) + 1:] if path.startswith(self.root + "/") else None

    def exists(self, path):
        return self.abs(path) in self.fs

    def free_name(self, d, name, is_dir):
        if posixpath.join(d, name) not in self.fs:
            return posixpath.join(d, name)
        stem, ext = (name, "") if is_dir else posixpath.splitext(name)
        n = 1
        while posixpath.join(d, f"{stem}_{n}{ext}") in self.fs:
            n += 1
        return posixpath.join(d, f"{stem}_{n}{ext}")

    def tree(self, p):
        return [q for q in self.fs if q == p or q.startswith(p + "/")]

    def drop(self, p):
        for q in self.tree(p):
            del self.fs[q]
            self.text.pop(q, None)
            self.sel.discard(q)

    def clone(self, src, dst, move):
        moved = {q: dst + q[len(src):] for q in self.tree(src)}
        for q, n in moved.items():
            self.fs[n] = self.fs[q]
            if q in self.text:
                self.text[n] = self.text[q]
        if move:
            self.drop(src)

    def targets(self):
        """Selected files, or the hovered one when nothing is selected."""
        sel = [p for p in self.fs if p in self.sel]
        h = self.hovered()
        return sorted(sel) or ([h] if h else [])

    def goto(self, path, push=True):
        if self.fs.get(path, 0) is not None:
            self.toast = f"{short(path)}: no such directory"
            return
        if push and path != self.cwd:
            del self.hist[self.hi + 1:]
            self.hist.append(path)
            self.hi += 1
        if path != "/":
            self.cur[posixpath.dirname(path)] = posixpath.basename(path)
        if self.cwd.startswith(path.rstrip("/") + "/"):
            self.cur[path] = self.cwd[len(path.rstrip("/")) + 1:].split("/")[0]
        self.flts[self.cwd] = self.flt
        self.cwd, self.flt, self.vis, self.sres = path, self.flts.get(path, ""), None, None

    # ---- navigation ----
    def next(self, seq):
        self.move(1)

    def prev(self, seq):
        self.move(-1)

    def top(self, seq):
        self.move(-10**6)

    def bot(self, seq):
        self.move(10**6)

    def half_down(self, seq):
        self.move(5)

    def half_up(self, seq):
        self.move(-5)

    def enter(self, seq):
        h = self.hovered()
        if h and self.fs[h] is None:
            self.goto(h)

    def leave(self, seq):
        if self.cwd != "/":
            self.goto(posixpath.dirname(self.cwd))

    def open(self, seq):
        h = self.hovered()
        if h is None:
            return
        if self.fs[h] is None:
            self.goto(h)
            return
        self.opened = posixpath.basename(h)
        self.toast = f"Opened {self.opened}"

    def smart_enter(self, seq):
        self.open(seq)

    def max_preview(self, seq):
        self.maxed = not self.maxed

    def cd(self, seq):
        action = next(a for a in self.km.actions_for(seq, ("mgr",)) if a.startswith("mgr.cd "))
        self.goto(expand(action[len("mgr.cd "):]))

    def cd_ask(self, seq):
        self.ask("Change directory", "", lambda b: self.goto(posixpath.normpath(posixpath.join(self.cwd, expand(b)))))

    def hidden(self, seq):
        self.hide = not self.hide

    def shift(self, step):
        i = self.hi + step
        if not 0 <= i < len(self.hist):
            return
        self.hi, self.low = i, min(self.low, i)
        self.goto(self.hist[i], push=False)

    def back(self, seq):
        self.shift(-1)

    def forward(self, seq):
        self.shift(1)

    # ---- tabs ----
    def snap(self):
        return {k: getattr(self, k) for k in TAB_STATE}

    def load(self, tab):
        for k, v in tab.items():
            setattr(self, k, v)

    def tab_create(self, seq):
        if len(self.tabs) >= MAX_TABS:
            return
        here = self.snap()
        self.tabs[self.tab] = here
        fresh = {k: here[k] for k in ("cwd", "hide", "sort", "linemode")}
        fresh.update(cur=dict(here["cur"]), sel=set(), flt="", flts={}, find="", vis=None, hist=[here["cwd"]],
                     hi=0, low=0, sres=None)
        self.tabs.append(fresh)
        self.tab = len(self.tabs) - 1
        self.load(fresh)

    def tab_switch(self, seq):
        action = next(a for a in self.km.actions_for(seq, ("mgr",)) if a.startswith("mgr.tab_switch "))
        n, *flags = action[len("mgr.tab_switch "):].split()
        n = int(n) + (self.tab if flags else 0)
        if flags:
            n %= len(self.tabs)
        if not 0 <= n < len(self.tabs) or n == self.tab:
            return
        self.tabs[self.tab] = self.snap()
        self.tab = n
        self.load(self.tabs[n])

    # ---- sort ----
    def sort_by(self, key, rev, linemode):
        self.sort = (key, rev)
        self.linemode = linemode or self.linemode

    def sort_mtime(self, seq):
        self.sort_by("mtime", False, "mtime")

    def sort_mtime_rev(self, seq):
        self.sort_by("mtime", True, "mtime")

    def sort_name(self, seq):
        self.sort_by("alphabetical", False, None)

    def sort_name_rev(self, seq):
        self.sort_by("alphabetical", True, None)

    def quit(self, seq):
        self.quit_ = True
        self.toast = "Quit"

    def escape(self, seq):
        # one layer per press, in yazi's order
        if self.vis:
            self.vis = None
        elif self.find:
            self.find = ""
        elif self.flt:
            self.flt = ""
        elif self.sres:
            self.sres = None
        else:
            self.sel = set()

    # ---- selection and clipboard ----
    def toggle(self, seq):
        h = self.hovered()
        if h is None:
            return
        self.sel ^= {h}
        self.move(1)

    def select_all(self, seq):
        self.sel |= set(self.entries())

    def invert(self, seq):
        self.sel ^= set(self.entries())

    def yank(self, seq):
        self.yanked, self.yank_cut = self.targets(), False
        self.sel, self.vis = set(), None

    def cut(self, seq):
        self.yanked, self.yank_cut = self.targets(), True
        self.sel, self.vis = set(), None

    def unyank(self, seq):
        self.yanked = []

    def do_paste(self, force):
        last = None
        for src in self.yanked:
            if src not in self.fs:
                continue
            is_dir = self.fs[src] is None
            dst = posixpath.join(self.cwd, posixpath.basename(src))
            if dst == src or dst.startswith(src + "/"):
                continue
            if force and dst in self.fs:
                self.drop(dst)
            dst = self.free_name(self.cwd, posixpath.basename(src), is_dir)
            self.clone(src, dst, self.yank_cut)
            last = dst
        if self.yank_cut:
            self.yanked = []
        if last:
            self.hover(last)

    def paste(self, seq):
        self.do_paste(False)

    def paste_force(self, seq):
        self.do_paste(True)

    def copy_path(self, seq):
        h = self.hovered()
        self.clip = h or ""

    def copy_dir(self, seq):
        self.clip = self.cwd

    def copy_name(self, seq):
        h = self.hovered()
        self.clip = posixpath.basename(h) if h else ""

    def copy_stem(self, seq):
        h = self.hovered()
        self.clip = posixpath.splitext(posixpath.basename(h))[0] if h else ""

    # ---- file operations ----
    def ask_remove(self, verb, hard):
        ts = self.targets()
        if not ts:
            return
        n = len(ts)
        word = f"{n} selected file{'s' if n > 1 else ''}"

        def go():
            es = self.entries()
            i = es.index(self.hovered())
            for p in ts:
                if not hard:
                    self.trashed.append(posixpath.basename(p))
                self.drop(p)
            self.vis = None
            es = self.entries()
            if es:
                self.hover(es[min(i, len(es) - 1)])
        self.confirm(f"{verb} {word}{' permanently' if hard else ''}?", go)
        self.modal["lines"] = ts

    def remove(self, seq):
        self.ask_remove("Trash", False)

    def remove_hard(self, seq):
        self.ask_remove("Delete", True)

    def rename(self, seq):
        h = self.hovered()
        if h is None:
            return
        name = posixpath.basename(h)
        dot = name.rfind(".")
        cursor = dot if dot > 0 and self.fs[h] is not None else len(name)

        def go(new):
            dst = posixpath.join(self.cwd, new)
            if not new or dst == h:
                return

            def apply():
                self.drop(dst)
                self.clone(h, dst, True)
                self.hover(dst)
            if dst in self.fs:
                self.confirm("Overwrite file?", apply)
                self.modal["lines"] = ["Will overwrite the following file:", dst]
                return
            apply()
        self.ask("Rename", name, go, cursor=cursor)

    def create(self, seq):
        def go(new):
            if not new:
                return
            is_dir = new.endswith("/")
            path = posixpath.join(self.cwd, new.rstrip("/"))
            if path in self.fs:
                self.toast = f"{new} already exists"
                return
            parent = posixpath.dirname(path)
            up = parent
            while up != self.cwd:
                self.fs.setdefault(up, None)
                up = posixpath.dirname(up)
            self.fs[path] = None if is_dir else 0
            if parent != self.cwd:
                self.goto(parent)
            self.hover(path)
        self.ask("Create", "", go)

    # ---- find and filter ----
    def matches(self):
        return [p for p in self.entries() if self.find and self.has(posixpath.basename(p), self.find)]

    def jump(self, step):
        es, ms = self.entries(), self.matches()
        h = self.hovered()
        if not ms or h is None:
            return
        i = es.index(h)
        order = es[i + 1:] + es[:i + 1] if step > 0 else (es[:i][::-1] + es[i:][::-1])
        self.hover(next(p for p in order if p in ms))

    def ask_find(self, step):
        def change(buf):
            self.find = buf
            h = self.hovered()
            if h in self.matches():
                return
            self.jump(step)
        self.ask("Find next" if step > 0 else "Find previous", "", None, on_change=change)

    def find_next_dir(self, seq):
        self.ask_find(1)

    def find_prev_dir(self, seq):
        self.ask_find(-1)

    def find_next(self, seq):
        self.jump(1)

    def find_prev(self, seq):
        self.jump(-1)

    def escape_search(self, seq):
        self.sres = None

    def search_fd(self, seq):
        def go(query):
            if not query:
                return
            found = [p for p in self.fs if p.startswith(self.cwd.rstrip("/") + "/") and self.has(posixpath.basename(p), query)
                     and not (self.hide and any(c.startswith(".") for c in p[len(self.cwd):].split("/")))]
            self.sres, self.sel, self.vis = (query, found), set(), None
        self.ask("Search via fd", "", go)

    def filter(self, seq):
        def change(buf):
            self.flt = buf
            h = self.hovered()
            if h:
                self.hover(h)
        self.ask("Filter", "", None, on_change=change)

    # ---- state for missions ----
    def facts(self):
        h = self.hovered()
        return {
            "cwd": short(self.cwd), "hovered": posixpath.basename(h) if h else "",
            "selected": sorted(posixpath.basename(p) for p in self.sel),
            "yanked": sorted(posixpath.basename(p) for p in self.yanked), "yank_cut": self.yank_cut,
            "clipboard": self.clip, "project_cwd": self.in_project(self.cwd),
            "project_clipboard": self.in_project(self.clip), "filter": self.flt, "find": self.find, "typing": self.modal is not None,
            "trashed": sorted(self.trashed), "opened": self.opened, "max_preview": self.maxed,
            "hidden_shown": not self.hide, "quit": self.quit_, "tabs": len(self.tabs), "tab": self.tab + 1,
            "sort_by": self.sort[0], "searching": self.sres is not None, "oldest_back": short(self.hist[self.low]),
        }

    # ---- drawing ----
    def row_style(self, p, cursor):
        if cursor:
            return "sel"
        if p in self.sel or (self.find and self.has(posixpath.basename(p), self.find) and posixpath.dirname(p) == self.cwd):
            return "hl"
        if p in self.yanked:
            return "err" if self.yank_cut else "ok"
        return "accent" if self.fs[p] is None else "fg"

    def line(self, p, width, cursor, info, label):
        name = label(p)
        mark = "▌" if p in self.sel else " "
        size = ""
        if info == "size":
            size = f"{len(self.kids(p))}" if self.fs[p] is None else human(self.fs[p])
        elif info == "mtime":
            size = self.mtime(p)
        room = width - len(mark) - len(size) - 2
        name = name if len(name) <= room else name[:max(0, room - 1)] + "…"
        gap = max(1, width - len(mark) - len(name) - len(size) - 1)
        style = self.row_style(p, cursor)
        text = mark + name + (" " * gap + size if size else "") + " "
        return [(text, style)]

    def listing(self, es, hov, width, height, info="", name=posixpath.basename):
        i = es.index(hov) if hov in es else 0
        off = max(0, min(i - height // 2, len(es) - height))
        return [self.line(p, width, p == hov, info, name) for p in es[off:off + height]]

    def preview(self, h, width, height):
        if h is None:
            return []
        if self.fs[h] is None:
            es = self.entries(h)
            if not es:
                return [[("No items".center(width), "dim")]]
            return self.listing(es, None, width, height)
        lines = self.text.get(h)
        if lines is None:
            return [[("No preview", "dim")]]
        return [[(f" {ln}", "fg")] for ln in lines[:height]]

    def render(self, cols, rows):
        h = self.hovered()
        head = f"search://{self.sres[0]}/{self.cwd}" if self.sres else short(self.cwd)
        extra = [f"filter: {self.flt}" if self.flt else "", f"find: {self.find}" if self.find else ""]
        extra = ", ".join(e for e in extra if e)
        count = len(self.sel) or len(self.yanked)
        left = [(" " + head, "accent"), (f" ({extra})" if extra else "", "dim")]
        used = sum(len(t) for t, _ in left)
        out = [left + [(" " * max(1, cols - used - 2), "fg"), (f"{count} " if count else "", "dim")]]
        if len(self.tabs) > 1:
            out.append(self.tab_bar())
        height = rows - len(out) - 2
        inner = height - 2
        if self.maxed:
            out += base.box("", self.preview(h, cols - 2, inner), cols, height)
        else:
            w1 = cols // 8
            w2 = cols * (3 if self.km.mode == "mine" else 4) // 8  # custom ratio [1,3,4], stock [1,4,3]
            w3 = cols - w1 - w2
            parent = posixpath.dirname(self.cwd)
            pes = self.entries(parent) if self.cwd != "/" else []
            cur_dir = self.cwd if self.cwd in pes else None
            left = self.listing(pes, cur_dir, w1 - 2, inner)
            mid = self.listing(self.entries(), h, w2 - 2, inner, self.linemode, self.label)
            if not self.entries():
                mid = [[("No items".center(w2 - 2), "dim")]]
            out += base.hstack(base.box("", left, w1, height), base.box("", mid, w2, height, True),
                               base.box("", self.preview(h, w3 - 2, inner), w3, height))
        out.append(self.status(h, cols))
        out.append([(" " + self.toast, "dim")])
        out = [base.pad(r, cols) for r in out]
        return self.popup(out, cols) if self.modal else out

    def tab_bar(self):
        row = []
        for i, tab in enumerate(self.tabs):
            cwd = self.cwd if i == self.tab else tab["cwd"]
            row.append((f" {i + 1} {posixpath.basename(cwd) or '/'} ", "accent" if i == self.tab else "dim"))
        return row

    def popup(self, rows, cols):
        """Floating box like yazi's: a 3-row input over the file list, a bigger one for confirmations."""
        m = self.modal
        x = cols // 8
        if m.get("confirm"):
            lines = [""] + [str(ln) for ln in m.get("lines", [])][:8] + ["", "[Y]es" + " " * 12 + "(N)o"]
            body = [[(" " + ln.ljust(cols * 3 // 4 - 3) if ln else "", "fg")] for ln in lines[:-1]]
            body.append([(lines[-1].center(cols * 3 // 4 - 2), "accent")])
            box = base.box(m["title"], body, cols * 3 // 4, len(body) + 2, True)
        else:
            buf, cur = m["buf"], m["cur"]
            row = [(buf[:cur], "fg"), (buf[cur:cur + 1] or " ", "cursor"), (buf[cur + 1:], "fg")]
            box = base.box(m["title"] + ":", [row], cols // 2, 3, True)
        for i, line in enumerate(box):
            y = 3 + i
            if y >= len(rows) - 1:
                break
            width = sum(len(t) for t, _ in line)
            rows[y] = base.pad(base.cut(rows[y], 0, x) + line + base.cut(rows[y], x + width, cols), cols)
        return rows

    def status(self, h, cols):
        es = self.entries()
        mode = "UNS" if self.vis and self.vis[2] else "SEL" if self.vis else "NOR"
        if h is None:
            return [(f" {mode} ", "accent")]
        i = es.index(h)
        pos = "Top" if i == 0 else "Bot" if i == len(es) - 1 else f"{100 * i // (len(es) - 1)}%"
        perms = "drwxrwxr-x" if self.fs[h] is None else "-rw-rw-r--"
        size = human(self.fs[h]) if self.fs[h] is not None else str(len(self.kids(h)))
        left = [(f" {mode} ", "accent"), (f" {size}  {posixpath.basename(h)}", "fg")]
        right = f"{perms}  {pos}  {i + 1}/{len(es)} "
        used = 5 + len(f" {size}  {posixpath.basename(h)}")
        return left + [(" " * max(1, cols - used - len(right)), "fg"), (right, "dim")]


SIM = YaziSim
