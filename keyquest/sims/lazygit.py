"""lazygit 0.57 simulator: five side panels, staging view, commit/amend/squash/branch/push.

Layout (sidePanelWidth 0.3, no bottom line, as in a typical lazygit.yml):

  [1] Status     | main view (diff, log or stash)
  [2] Files      |
  [3] Branches   +-----------------
  [4] Commits    | Command log
  [5] Stash      |

Not modelled: remotes/tags tabs, worktrees, commit-files view, force push on diverged
branches, sha changes of commits above a reworded one, the staged-side Tab toggle.
"""
import copy
import hashlib
import textwrap

from . import base

PANELS = ("status", "files", "branches", "commits", "stash")
TITLES = {"status": "Status", "files": "Files - Worktrees - Submodules",
          "branches": "Local branches - Remotes - Tags", "commits": "Commits - Reflog", "stash": "Stash"}
LOG_ROWS = 5
HUNK_MODE, LINE_MODE = "hunk", "line"

MPPI = [{"start": 38, "lines": [
    (" ", "      batch_size: 2000"), (" ", "      time_steps: 56"),
    ("-", "      vx_max: 0.50"), ("+", "      vx_max: 0.35"),
    (" ", "      vx_min: -0.35"), (" ", "      wz_max: 1.9")]}]
LAUNCH = [
    {"start": 12, "lines": [
        (" ", "    nav2_params = os.path.join(pkg, 'config', 'nav2_params.yaml')"),
        ("-", "    mppi_params = os.path.join(pkg, 'config', 'mppi.yaml')"),
        ("+", "    mppi_params = os.path.join(pkg, 'config', 'mppi_dock.yaml')"),
        (" ", ""), (" ", "    return LaunchDescription([")]},
    {"start": 41, "lines": [
        (" ", "        Node("), (" ", "            package='nav2_controller',"),
        ("-", "            parameters=[nav2_params],"),
        ("+", "            parameters=[nav2_params, mppi_params],"),
        ("+", "            arguments=['--ros-args', '--log-level', 'info'],"),
        (" ", "        ),")]}]
DEBUG_LOG = [{"start": 1, "lines": [("+", "[controller_server] Failed to make progress"),
                                      ("+", "[bt_navigator] Goal aborted"), ("+", "[amcl] Particle cloud collapsed")]}]

COMMITS = [("WIP", ["nav2_params.yaml"], False),
           ("Add dock approach behavior tree", ["nav_bringup.launch.py", "dock_approach_bt.xml"], False),
           ("Bump nav2 to 1.3.4", ["package.xml"], True),
           ("Add diff-drive kinematics to bringup", ["diff_drive_controller.yaml", "nav_bringup.launch.py"], True),
           ("Initial colcon workspace layout", ["README.md", "colcon.meta"], True)]
FILES = [("debug.log", "?", DEBUG_LOG), ("mppi.yaml", "M", MPPI), ("nav_bringup.launch.py", "M", LAUNCH)]


def sha(seed):
    return hashlib.sha1(seed.encode()).hexdigest()[:7]


def changes(f):
    return [(h, i) for h, hunk in enumerate(f["hunks"]) for i, (k, _) in enumerate(hunk["lines"]) if k != " "]


def commit_rows(c, head_of=""):
    deco = f" ({head_of})" if head_of else ""
    rows = [[(f"commit {c['sha']}{deco}", "hl")], [("Author: Dev <dev@example.com>", "fg")],
            [("Date:   Mon Dec 14 11:02:41 2026 +0530", "fg")], [("", "fg")], [(f"    {c['subject']}", "fg")], [("", "fg")]]
    return rows + [[(f" {p} | 2 +-", "fg")] for p in c["files"]]


class LazygitSim(base.Sim):
    tool = "lazygit"
    HANDLERS = {
        "universal.jumpToBlock": "jump", "universal.nextBlock": "next_block", "universal.prevBlock": "prev_block",
        "universal.nextItem": "next_item", "universal.prevItem": "prev_item", "universal.select": "select",
        "universal.goInto": "go_into", "universal.return": "back", "universal.new": "new_branch",
        "universal.pushFiles": "push", "universal.pullFiles": "pull", "universal.undo": "undo",
        "universal.remove": "discard_menu", "files.confirmDiscard": "discard_hint",
        "files.commitChanges": "commit", "files.amendLastCommit": "amend", "files.toggleStagedAll": "toggle_all",
        "files.stashAllChanges": "stash", "main.toggleSelectHunk": "toggle_hunk",
        "commits.squashDown": "squash", "commits.markCommitAsFixup": "fixup", "commits.renameCommit": "reword",
    }

    def setup(self, start):
        self.focus = start.get("focus", "files")
        keep = start.get("files")
        self.files = [{"path": p, "status": s, "hunks": copy.deepcopy(h), "staged": set()}
                      for p, s, h in FILES if keep is None or p in keep]
        for f in self.files:
            if f["path"] in start.get("staged", []):
                f["staged"] = set(changes(f))
        commits = COMMITS[1:] if start.get("no_wip") else COMMITS
        dev = [{"sha": sha(s), "subject": s, "files": list(fs), "pushed": p} for s, fs, p in commits]
        tail = [c for c in dev if c["pushed"]]
        self.history = {"dev": dev, "main": copy.deepcopy(tail), "feat/mppi-tuning": copy.deepcopy(tail)}
        self.branches = [{"name": "dev", "up": "origin/dev", "age": ""},
                         {"name": "main", "up": "origin/main", "age": "3d"},
                         {"name": "feat/mppi-tuning", "up": None, "age": "2d"}]
        self.current = "dev"
        self.stashes = ["WIP on dev: 51c0e8a Bump nav2 to 1.3.4"]
        self.idx = dict.fromkeys(PANELS, 0)
        self.collapsed = False
        self.staging = None
        self.menu = False
        self.undo_stack = []
        self.log = []

    # ---- state helpers ----
    @property
    def commits(self):
        return self.history[self.current]

    def branch(self):
        return next(b for b in self.branches if b["name"] == self.current)

    def ahead(self):
        return sum(not c["pushed"] for c in self.commits)

    def file_rows(self):
        if len(self.files) < 2:  # lazygit hides the "/" root row for a single file
            return list(self.files)
        return [None] + ([] if self.collapsed else self.files)

    def sel_file(self):
        rows = self.file_rows()
        return rows[self.idx["files"]] if rows else None

    def staged_state(self, f):
        n = len(f["staged"])
        return "unstaged" if n == 0 else "staged" if n == len(changes(f)) else "partial"

    def clamp(self):
        sizes = {"status": 1, "files": len(self.file_rows()), "branches": len(self.branches),
                 "commits": len(self.commits), "stash": len(self.stashes)}
        for p, n in sizes.items():
            self.idx[p] = max(0, min(self.idx[p], n - 1))

    def snapshot(self, label):
        keys = ("files", "history", "branches", "current", "stashes")
        self.undo_stack.append((label, copy.deepcopy({k: getattr(self, k) for k in keys})))

    def run(self, cmd):
        self.log.append(cmd)

    def contexts(self):
        return ("main" if self.staging else self.focus, "universal")

    def press(self, c):
        if not self.menu:
            return super().press(c)
        self.toast = ""
        if c in self.km.keys("universal.return"):
            self.menu = False
            return ("action", "universal.return")
        if c in self.km.keys("files.confirmDiscard") or c in self.km.keys("universal.confirmMenu"):
            self.menu = False
            self.discard("")
            return ("action", "files.confirmDiscard")
        self.toast = "Not part of this drill"
        return ("unbound", c)

    # ---- focus and movement ----
    def jump(self, seq):
        self.staging = None
        self.focus = PANELS[self.km.keys("universal.jumpToBlock").index(seq)]

    def next_block(self, seq):
        self.staging = None
        self.focus = PANELS[(PANELS.index(self.focus) + 1) % len(PANELS)]

    def prev_block(self, seq):
        self.staging = None
        self.focus = PANELS[(PANELS.index(self.focus) - 1) % len(PANELS)]

    def next_item(self, seq):
        self.move(1)

    def prev_item(self, seq):
        self.move(-1)

    def move(self, d):
        if self.staging:
            return self.move_line(d)
        self.idx[self.focus] += d
        self.clamp()

    # ---- staging view ----
    def stage_lines(self):
        """Visible diff rows: (hunk, line, kind, text, old, new); the staged or unstaged side."""
        s = self.staging
        f = next(x for x in self.files if x["path"] == s["path"])
        out = []
        for h, hunk in enumerate(f["hunks"]):
            shown = [(i, k, t) for i, (k, t) in enumerate(hunk["lines"]) if k == " " or ((h, i) in f["staged"]) == s["side"]]
            if not any(k != " " for _, k, _ in shown):
                continue
            old = new = hunk["start"]
            for i, k, t in shown:
                out.append((h, i, k, t, old if k != "+" else None, new if k != "-" else None))
                old += k != "+"
                new += k != "-"
        return out

    def enter_staging(self, f):
        side = len(f["staged"]) == len(changes(f))
        self.staging = {"path": f["path"], "side": side, "cur": 0, "mode": HUNK_MODE}
        rows = self.stage_lines()
        self.staging["cur"] = next(i for i, r in enumerate(rows) if r[2] != " ")

    def move_line(self, d):
        s, rows = self.staging, self.stage_lines()
        if s["mode"] == LINE_MODE:
            s["cur"] = max(0, min(len(rows) - 1, s["cur"] + d))
            return
        hunks = sorted({r[0] for r in rows})
        here = hunks.index(rows[s["cur"]][0])
        target = hunks[max(0, min(len(hunks) - 1, here + d))]
        s["cur"] = next(i for i, r in enumerate(rows) if r[0] == target and r[2] != " ")

    def toggle_hunk(self, seq):
        s = self.staging
        s["mode"] = LINE_MODE if s["mode"] == HUNK_MODE else HUNK_MODE

    def stage_selection(self):
        s, rows = self.staging, self.stage_lines()
        f = next(x for x in self.files if x["path"] == s["path"])
        h = rows[s["cur"]][0]
        picked = {(r[0], r[1]) for r in rows if r[2] != " " and (r[0] == h or s["mode"] == LINE_MODE and r is rows[s["cur"]])}
        f["staged"] = f["staged"] - picked if s["side"] else f["staged"] | picked
        self.run(f"git apply --cached{' --reverse' if s['side'] else ''} .git/lazygit.diff")
        rows = self.stage_lines()
        if not rows:
            self.staging = None
            return
        s["cur"] = min(s["cur"], len(rows) - 1)

    # ---- actions ----
    def select(self, seq):
        if self.staging:
            return self.stage_selection()
        if self.focus == "files":
            return self.toggle_file()
        if self.focus == "branches":
            return self.checkout()
        self.toast = "Not part of this drill"

    def toggle_file(self):
        f = self.sel_file()
        targets = self.files if f is None else [f]
        stage = any(self.staged_state(t) != "staged" for t in targets)
        for t in targets:
            t["staged"] = set(changes(t)) if stage else set()
            self.run(f"git {'add' if stage else 'reset HEAD --'} -- {t['path']}")

    def toggle_all(self, seq):
        stage = any(self.staged_state(f) != "staged" for f in self.files)
        for f in self.files:
            f["staged"] = set(changes(f)) if stage else set()
        self.run("git add -A" if stage else "git reset")

    def go_into(self, seq):
        if self.focus != "files" or self.staging:
            return
        f = self.sel_file()
        if f is None:
            self.collapsed = not self.collapsed
            self.clamp()
            return
        self.enter_staging(f)

    def back(self, seq):
        self.staging = None

    def checkout(self):
        name = self.branches[self.idx["branches"]]["name"]
        if name == self.current:
            self.toast = f"Already on '{name}'"
            return
        self.snapshot(f"checkout: moving from {self.current} to {name}")
        self.run(f"git checkout {name}")
        self.current = name

    def new_branch(self, seq):
        if self.focus != "branches":
            return
        self.ask(f"New branch name (branch is off of '{self.current}')", on_submit=self.make_branch)

    def make_branch(self, name):
        name = name.strip().replace(" ", "-")
        if not name:
            return
        if name in self.history:
            self.toast = f"A branch named '{name}' already exists"
            return
        self.snapshot(f"checkout: moving from {self.current} to {name}")
        self.history[name] = copy.deepcopy(self.commits)
        self.branches.insert(0, {"name": name, "up": None, "age": ""})
        self.branches[1]["age"] = "2h"
        self.run(f"git checkout -b {name} refs/heads/{self.current} --no-track")
        self.current = name
        self.idx["branches"] = 0

    def commit(self, seq):
        if not any(f["staged"] for f in self.files):
            return self.confirm("No files staged", self.stage_all_and_ask,
                                "You have not staged any files. Commit all files?")
        self.ask_commit()

    def stage_all_and_ask(self):
        for f in self.files:
            f["staged"] = set(changes(f))
        self.run("git add -A")
        self.ask_commit()

    def ask_commit(self):
        self.ask("Commit summary", on_submit=self.do_commit)

    def take_staged(self):
        """Move staged changes out of the working tree; returns the paths they touched."""
        paths = []
        for f in list(self.files):
            if not f["staged"]:
                continue
            paths.append(f["path"])
            for h, hunk in enumerate(f["hunks"]):
                # a committed addition becomes context, a committed removal disappears
                hunk["lines"] = [(" " if (h, i) in f["staged"] else k, t) for i, (k, t) in enumerate(hunk["lines"])
                                 if (h, i) not in f["staged"] or k == "+"]
            f["hunks"] = [h for h in f["hunks"] if any(k != " " for k, _ in h["lines"])]
            f["staged"] = set()
            f["status"] = "M"
            if not f["hunks"]:
                self.files.remove(f)
        self.clamp()
        return paths

    def do_commit(self, msg):
        if not msg:
            self.toast = "You cannot commit without a commit message"
            return
        self.snapshot(f"commit: {msg}")
        paths = self.take_staged()
        self.commits.insert(0, {"sha": sha(msg + str(len(self.commits))), "subject": msg, "files": sorted(paths), "pushed": False})
        self.run(f'git commit -m "{msg}"')

    def amend(self, seq):
        self.confirm("Amend last commit", self.do_amend,
                     "Are you sure you want to amend last commit? Afterwards, you can change the commit message from the commits panel.")

    def do_amend(self):
        self.snapshot("commit (amend)")
        head = self.commits[0]
        head["files"] = sorted(set(head["files"]) | set(self.take_staged()))
        head["sha"], head["pushed"] = sha(head["sha"] + "amend"), False
        self.run("git commit --amend --no-edit --allow-empty")

    def discard_menu(self, seq):
        if self.focus != "files" or self.sel_file() is None:
            return
        self.menu = True

    def discard_hint(self, seq):
        self.toast = f"{self.km.keys('files.confirmDiscard')[0]} only works in the discard menu, press {self.km.keys('universal.remove')[0]} first"

    def discard(self, seq):
        f = self.sel_file()
        if f is None:
            return
        self.files.remove(f)
        self.clamp()
        self.run(f"git checkout -- {f['path']}" if f["status"] == "M" else f"rm -f -- {f['path']}")

    def stash(self, seq):
        self.ask("Stash changes", on_submit=self.do_stash)

    def do_stash(self, msg):
        tracked = [f for f in self.files if f["status"] == "M"]
        if not tracked:
            self.toast = "No tracked files to stash"
            return
        self.snapshot("stash")
        self.files = [f for f in self.files if f["status"] != "M"]
        head = self.commits[0]
        self.stashes.insert(0, f"On {self.current}: {msg}" if msg else f"WIP on {self.current}: {head['sha']} {head['subject']}")
        self.run(f'git stash push -m "{msg}"')
        self.clamp()

    def squash(self, seq):
        i = self.idx["commits"]
        if i >= len(self.commits) - 1:
            self.toast = "Cannot squash the bottom commit"
            return
        self.confirm("Squash", self.do_squash, "Are you sure you want to squash the selected commit(s) into the commit below?")

    def fixup(self, seq):
        if self.idx["commits"] >= len(self.commits) - 1:
            self.toast = "Cannot fixup the bottom commit"
            return
        self.confirm("Fixup", self.do_squash, "Are you sure you want to 'fixup' the selected commit(s) into the commit below?")

    def do_squash(self):
        i = self.idx["commits"]
        upper, lower = self.commits[i], self.commits[i + 1]
        self.snapshot(f"rebase (squash): {upper['subject']}")
        lower["files"] = sorted(set(lower["files"]) | set(upper["files"]))
        lower["pushed"] = lower["pushed"] and upper["pushed"]
        lower["sha"] = sha(lower["sha"] + upper["sha"])
        del self.commits[i]
        self.run("git rebase --interactive --autostash --keep-empty --no-autosquash --rebase-merges")

    def reword(self, seq):
        i = self.idx["commits"]
        self.ask("Reword commit", buf=self.commits[i]["subject"], on_submit=self.do_reword)

    def do_reword(self, msg):
        if not msg:
            self.toast = "You cannot commit without a commit message"
            return
        c = self.commits[self.idx["commits"]]
        self.snapshot(f"rebase (reword): {c['subject']}")
        c["subject"], c["sha"] = msg, sha(c["sha"] + msg)
        self.run("git rebase --interactive --autostash --keep-empty --no-autosquash --rebase-merges")

    def push(self, seq):
        b = self.branch()
        if b["up"]:
            self.run("git push")
            return self.finish_push(b["up"])
        self.ask("Enter upstream as '<remote> <branchname>'", buf=f"origin {b['name']}", on_submit=self.push_new)

    def push_new(self, buf):
        parts = buf.split()
        if len(parts) != 2:
            self.toast = "Enter upstream as '<remote> <branchname>'"
            return
        self.run(f"git push --set-upstream {parts[0]} {self.current}:{parts[1]}")
        self.finish_push(f"{parts[0]}/{parts[1]}")

    def finish_push(self, upstream):
        self.branch()["up"] = upstream
        for c in self.commits:
            c["pushed"] = True

    def pull(self, seq):
        if not self.branch()["up"]:
            self.toast = "Current branch has no upstream"
            return
        self.run("git pull --no-edit")

    def undo(self, seq):
        if not self.undo_stack:
            self.toast = "Nothing to undo"
            return
        label = self.undo_stack[-1][0]
        self.confirm("Undo", self.do_undo, f"Are you sure you want to undo '{label}'?")

    def do_undo(self):
        _, state = self.undo_stack.pop()
        for k, v in state.items():
            setattr(self, k, v)
        self.staging = None
        self.clamp()

    def confirm(self, title, on_yes, text=None):
        super().confirm(title, on_yes)
        self.modal["text"] = text or title

    # ---- observable state ----
    def facts(self):
        head = self.commits[0]
        out = {"focus": self.focus, "branch": self.current, "upstream": self.branch()["up"], "ahead": self.ahead(),
               "commits": len(self.commits), "head_subject": head["subject"], "head_files": ",".join(sorted(head["files"])),
               "has_wip": any(c["subject"] == "WIP" for c in self.commits), "stashes": len(self.stashes), "top_stash": self.stashes[0],
               "files": ",".join(sorted(f["path"] for f in self.files)),
               "staged_files": ",".join(sorted(f["path"] for f in self.files if f["staged"])),
               "in_staging": self.staging is not None}
        for f in self.files:
            whole = [h + 1 for h, hunk in enumerate(f["hunks"])
                     if any(k != " " for k, _ in hunk["lines"])
                     and all((h, i) in f["staged"] for i, (k, _) in enumerate(hunk["lines"]) if k != " ")]
            out[f"staged_hunks_{f['path']}"] = ",".join(map(str, whole))
        return out

    # ---- rendering ----
    def render(self, cols, rows):
        left_w = max(26, cols * 3 // 10)
        right_w = cols - left_w
        left = self.left_column(left_w, rows)
        main_h = rows - LOG_ROWS
        right = base.box(*self.main_view(right_w - 2, main_h - 2), right_w, main_h, active=self.staging is not None)
        logs = [[(f" {c}", "dim")] for c in self.log[-(LOG_ROWS - 2):]]
        right += base.box("Command log", logs, right_w, LOG_ROWS)
        screen = base.hstack(left, right)
        popup = self.popup(cols)
        if popup:
            top = max(0, (rows - len(popup)) // 2)
            width = sum(len(t) for t, _ in popup[0])
            x = (cols - width) // 2
            base.overlay(screen, popup, top, x)
        return screen

    def left_column(self, w, rows):
        avail = rows - 3
        weight = {p: 2 if p == self.focus else 1 for p in PANELS[1:]}
        weight["stash"] = weight["stash"] if self.focus == "stash" else 0.3
        total = sum(weight.values())
        heights = {p: max(3, int(avail * wt / total)) for p, wt in weight.items()}
        heights[self.focus if self.focus in heights else "files"] += avail - sum(heights.values())
        out = base.box("[1] Status", [[(f" ✓ rover-nav → {self.current}", "fg")]], w, 3, self.focus == "status")
        for n, p in enumerate(PANELS[1:], 2):
            body = self.panel_rows(p)
            idx, h = self.idx[p], heights[p] - 2
            first = max(0, min(idx - h + 1, len(body) - h)) if idx >= h else 0
            body = [self.mark(r, p, i == idx) for i, r in enumerate(body)][first:first + h]
            out += base.box(f"[{n}] {TITLES[p]}", body, w, heights[p], self.focus == p and not self.staging)
        return out

    def mark(self, row, panel, selected):
        if not selected or self.focus != panel:
            return row
        return [("".join(t for t, _ in row), "sel")]

    def panel_rows(self, p):
        if p == "files":
            return [self.file_row(f) for f in self.file_rows()]
        if p == "branches":
            return [self.branch_row(b) for b in self.branches]
        if p == "commits":
            return [[(f"{c['sha']} ", "hl" if c["pushed"] else "err"), ("PR ", "dim"), (c["subject"], "fg")] for c in self.commits]
        return [[(f"{n}  {s}", "fg")] for n, s in enumerate(self.stashes)]

    def file_row(self, f):
        if f is None:
            return [("▶  /" if self.collapsed else "▼  /", "fg")]
        state = self.staged_state(f)
        x = {"unstaged": " ", "staged": "A" if f["status"] == "?" else "M", "partial": "A" if f["status"] == "?" else "M"}[state]
        y = {"unstaged": "?" if f["status"] == "?" else "M", "staged": " ", "partial": "M"}[state]
        if f["status"] == "?" and state == "unstaged":
            x = "?"
        return [("  ", "fg"), (x, "ok"), (y, "err"), (f"  {f['path']}", "fg")]

    def branch_row(self, b):
        cur = b["name"] == self.current
        ahead = sum(not c["pushed"] for c in self.history[b["name"]])
        mark = "" if not b["up"] else f" ↑{ahead}" if ahead else " ✓"
        return [(f"{b['age']:<3}", "dim"), ("* " if cur else "  ", "ok"), (b["name"] + mark, "fg")]

    def main_view(self, w, h):
        if self.staging:
            return ("Staged changes" if self.staging["side"] else "Unstaged changes"), self.staging_rows(w, h)
        if self.focus == "files":
            f = self.sel_file()
            if f is None:
                return "Unstaged changes", []
            self.staging = {"path": f["path"], "side": len(f["staged"]) == len(changes(f)), "cur": -1, "mode": LINE_MODE}
            rows = self.staging_rows(w, h, delta=True)
            title = "Staged changes" if self.staging["side"] else "Unstaged changes"
            self.staging = None
            return title, rows
        if self.focus == "branches":
            b = self.branches[self.idx["branches"]]["name"]
            rows = []
            for c in self.history[b][:3]:
                rows += commit_rows(c) + [[("", "fg")]]
            return "Log", rows
        if self.focus == "commits":
            return "Patch", commit_rows(self.commits[self.idx["commits"]])
        if self.focus == "stash":
            return "Stash", [[(" mppi.yaml | 2 +-", "fg")], [(" nav2_params.yaml | 4 ++--", "fg")]]
        return "Status", [[("Thanks for using lazygit!", "fg")], [("", "fg")], [(f"repo: rover-nav ({self.current})", "dim")]]

    def staging_rows(self, w, h, delta=False):
        s = self.staging
        lines = self.stage_lines()
        out = []
        if delta:
            out = [[(f"Δ {s['path']}", "accent")], [("─" * w, "dim")]]
        else:
            out = [[(f"diff --git a/{s['path']} b/{s['path']}", "dim")]]
        marks = []
        for n, (hh, i, k, text, old, new) in enumerate(lines):
            if n == 0 or lines[n - 1][0] != hh:
                span = [x for x in lines if x[0] == hh]
                head = f"@@ -{span[0][4] or span[0][5]},{sum(x[2] != '+' for x in span)} +{span[0][5] or span[0][4]},{sum(x[2] != '-' for x in span)} @@"
                out.append([(f"• {s['path']}:{old or new}:" if delta else head, "dim")])
            style = {"+": "ok", "-": "err"}.get(k, "fg")
            if delta:
                num = f"{old or '':>3} ⋮ {new or '':>3} │"
                out.append([(num, "dim"), (text, style)])
            else:
                out.append([(f"{k}{text}", style)])
            marks.append((len(out) - 1, hh))
        cur = s["cur"]
        if 0 <= cur < len(lines):
            for r, hh in marks:
                inside = hh == lines[cur][0] if s["mode"] == HUNK_MODE else r == marks[cur][0]
                if inside:
                    out[r] = [("".join(t for t, _ in out[r]), "sel")]
            top = max(0, marks[cur][0] - h + 1)
            out = out[top:]
        return out

    def popup(self, cols):
        m = self.modal
        w = min(cols - 4, 80)
        if self.menu:
            body = [[(f"{self.km.keys('files.confirmDiscard')[0]} Discard all changes", "fg")],
                    [("u Discard unstaged changes", "fg")], [("  Cancel", "dim")]]
            return base.box("Discard changes", body, w, 5, True)
        if m is None:
            return []
        if m.get("confirm"):
            body = [[(t, "fg")] for t in textwrap.wrap(m["text"], w - 2)]
            return base.box(m["title"], body, w, len(body) + 2, True)
        row = [(m["buf"][:m["cur"]], "fg"), (m["buf"][m["cur"]:m["cur"] + 1] or " ", "cursor"), (m["buf"][m["cur"] + 1:], "fg")]
        return base.box(m["title"], [row], w, 3, True)


SIM = LazygitSim
