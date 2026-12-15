"""VS Code simulator: explorer, tabs, split groups, quick input, multi-cursor, panel, status bar."""
import re

from keyquest import keys
from keyquest.sims import base
from keyquest.sims.base import merge, overlay, rank, word_at

SIDEBAR_W = 32
PALETTE_ROWS = 8

FILES = {
    "README.md": """# rover-nav

Rover stack: bringup, Nav2 (MPPI), dock alignment.

## Build
    colcon build --packages-select rover_nav rover_bringup
    source install/setup.bash""",
    "src/rover_bringup/config/mppi.yaml": """controller_server:
  ros__parameters:
    FollowPath:
      plugin: "nav2_mppi_controller::MPPIController"
      motion_model: "Omni"
      time_steps: 56
      model_dt: 0.05
      batch_size: 2000
      vx_max: 0.5
      vy_max: 0.5
      wz_max: 1.0
      temperature: 0.3""",
    "src/rover_bringup/config/nav2_params.yaml": """bt_navigator:
  ros__parameters:
    global_frame: map
    robot_base_frame: base_link
    odom_topic: /odom

controller_server:
  ros__parameters:
    controller_frequency: 20.0
    controller_plugins: ["FollowPath"]
    goal_checker_plugins: ["general_goal_checker"]
    general_goal_checker:
      plugin: "nav2_controller::SimpleGoalChecker"
      xy_goal_tolerance: 0.05

planner_server:
  ros__parameters:
    planner_plugins: ["GridBased"]
    GridBased:
      plugin: "nav2_navfn_planner::NavfnPlanner"
      tolerance: 0.5
      use_astar: true
      allow_unknown: true""",
    "src/rover_bringup/launch/bringup.launch.py": """from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    use_sim_time = LaunchConfiguration("use_sim_time")
    params = PathJoinSubstitution(
        [FindPackageShare("rover_bringup"), "config", "nav2_params.yaml"]
    )
    return LaunchDescription([
        DeclareLaunchArgument("use_sim_time", default_value="false"),
        Node(
            package="rover_nav",
            executable="dock_aligner",
            parameters=[params, {"use_sim_time": use_sim_time}],
        ),
    ])""",
    "src/rover_nav/include/rover_nav/dock_aligner.hpp": """#pragma once

#include <geometry_msgs/msg/twist.hpp>
#include <rclcpp/rclcpp.hpp>

namespace rover_nav
{

class DockAligner : public rclcpp::Node
{
public:
  explicit DockAligner(const rclcpp::NodeOptions & options);

  double compute_offset(double lat_err);
  void publish_cmd(double offset);

private:
  double max_speed_{0.25};
  double tolerance_{0.01};
  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr cmd_pub_;
};

}  // namespace rover_nav""",
    "src/rover_nav/package.xml": """<?xml version="1.0"?>
<package format="3">
  <name>rover_nav</name>
  <version>0.4.0</version>
  <description>Dock alignment for the rover</description>
  <buildtool_depend>ament_cmake</buildtool_depend>
  <depend>rclcpp</depend>
  <depend>geometry_msgs</depend>
</package>""",
    "src/rover_nav/src/dock_aligner.cpp": """#include "rover_nav/dock_aligner.hpp"

#include <algorithm>
#include <cmath>

namespace rover_nav
{

DockAligner::DockAligner(const rclcpp::NodeOptions & options)
: rclcpp::Node("dock_aligner", options)
{
  max_speed_ = declare_parameter("max_speed", 0.25);
  tolerance_ = declare_parameter("tolerance", 0.01);
  cmd_pub_ = create_publisher<geometry_msgs::msg::Twist>("cmd_vel", 10);
}

double DockAligner::compute_offset(double lat_err)
{
  if (std::abs(lat_err) < tolerance_) {
    return 0.0;
  }
  return std::clamp(lat_err, -max_speed_, max_speed_);
}

void DockAligner::publish_cmd(double offset)
{
  geometry_msgs::msg::Twist cmd;
  cmd.linear.y = offset;
  cmd_pub_->publish(cmd);
}

}  // namespace rover_nav""",
}

# (name, kind, needle that locates the declaration line)
SYMBOLS = {
    "src/rover_nav/src/dock_aligner.cpp": [
        ("DockAligner::DockAligner", "constructor", "DockAligner::DockAligner("),
        ("DockAligner::compute_offset", "method", "DockAligner::compute_offset("),
        ("DockAligner::publish_cmd", "method", "DockAligner::publish_cmd(")],
    "src/rover_nav/include/rover_nav/dock_aligner.hpp": [
        ("DockAligner", "class", "class DockAligner"),
        ("compute_offset", "method", "compute_offset("),
        ("publish_cmd", "method", "publish_cmd(")],
    "src/rover_bringup/launch/bringup.launch.py": [
        ("generate_launch_description", "function", "def generate_launch_description")],
    "src/rover_bringup/config/nav2_params.yaml": [
        ("bt_navigator", "key", "bt_navigator:"), ("controller_server", "key", "controller_server:"),
        ("planner_server", "key", "planner_server:")],
    "src/rover_bringup/config/mppi.yaml": [("controller_server", "key", "controller_server:")],
}

COMMENT = {".py": "#", ".yaml": "#", ".cpp": "//", ".hpp": "//"}
LANG = {".py": "Python", ".yaml": "YAML", ".cpp": "C++", ".hpp": "C++", ".md": "Markdown", ".xml": "XML"}
INDENT = {".py": 4}

COMMANDS = [
    ("File: Save", "workbench.action.files.save"),
    ("Go to File...", "workbench.action.quickOpen"),
    ("Go to Line/Column...", "workbench.action.gotoLine"),
    ("Go to Symbol in Editor...", "workbench.action.gotoSymbol"),
    ("Go to Symbol in Workspace...", "workbench.action.showAllSymbols"),
    ("View: Split Editor", "workbench.action.splitEditor"),
    ("View: Close Editor", "workbench.action.closeActiveEditor"),
    ("View: Toggle Terminal", "workbench.action.terminal.toggleTerminal"),
    ("View: Toggle Panel Visibility", "workbench.action.togglePanel"),
    ("View: Toggle Primary Side Bar Visibility", "workbench.action.toggleSidebarVisibility"),
    ("View: Show Explorer", "workbench.view.explorer"),
    ("View: Show Search", "workbench.view.search"),
    ("View: Show Source Control", "workbench.view.scm"),
    ("Format Document", "editor.action.formatDocument"),
    ("Rename Symbol", "editor.action.rename"),
    ("Quick Fix...", "editor.action.quickFix"),
    ("Toggle Line Comment", "editor.action.commentLine"),
    ("Move Line Up", "editor.action.moveLinesUpAction"),
    ("Move Line Down", "editor.action.moveLinesDownAction"),
    ("Copy Line Down", "editor.action.copyLinesDownAction"),
    ("Add Selection To Next Find Match", "editor.action.addSelectionToNextFindMatch"),
    ("Select All Occurrences of Find Match", "editor.action.selectHighlights"),
    ("Preferences: Open Keyboard Shortcuts", "workbench.action.openGlobalKeybindings"),
    ("Developer: Reload Window", None),
]

TERMINAL = [
    "dev@robot1:~/workspaces/rover-nav$ colcon build --packages-select rover_nav",
    "Starting >>> rover_nav",
    "Finished <<< rover_nav [14.2s]",
    "",
    "Summary: 1 package finished [14.6s]",
]
PROMPT = "dev@robot1:~/workspaces/rover-nav$ "
PANEL_TABS = ("problems", "output", "debug console", "terminal", "ports")


def ext(path):
    return path[path.rfind("."):] if "." in path else ""


def name_of(path):
    return path.rsplit("/", 1)[-1]








class VscodeSim(base.Sim):
    tool = "vscode"
    HANDLERS = {
        "workbench.action.quickOpen": "quick_open",
        "workbench.action.showCommands": "commands",
        "workbench.action.gotoSymbol": "go_symbol",
        "workbench.action.showAllSymbols": "all_symbols",
        "workbench.action.gotoLine": "go_line",
        "workbench.action.splitEditor": "split",
        "workbench.action.closeActiveEditor": "close_tab",
        "workbench.action.files.save": "save",
        "workbench.action.terminal.toggleTerminal": "toggle_terminal",
        "workbench.action.togglePanel": "toggle_panel",
        "workbench.action.toggleSidebarVisibility": "toggle_sidebar",
        "workbench.view.explorer": "view_explorer",
        "workbench.view.search": "view_search",
        "workbench.view.scm": "view_scm",
        "editor.action.commentLine": "comment",
        "editor.action.moveLinesUpAction": "move_up",
        "editor.action.moveLinesDownAction": "move_down",
        "editor.action.copyLinesDownAction": "copy_down",
        "editor.action.addSelectionToNextFindMatch": "add_next",
        "editor.action.selectHighlights": "select_all",
        "editor.action.rename": "rename",
    }

    def setup(self, start):
        self.text = {p: t.split("\n") for p, t in FILES.items()}
        self.dirty, self.modified, self.carets = set(), set(), {}
        self.sidebar, self.view, self.search_q = True, "explorer", ""
        self.panel = start.get("panel")
        self.last_panel = self.panel or "problems"
        self.kind, self.psel = "", 0
        self.watch = start.get("watch", [])
        opened = [self._path(n) for n in start.get("open", [])]
        self.groups = [{"tabs": opened, "active": opened[-1] if opened else None}]
        self.focus = 0
        self.mru = opened[::-1]
        path = self._active()
        if path and "cursor" in start:
            line, col = start["cursor"]
            self.carets[path] = [(line - 1, col, col)]
        if path and "at" in start:
            line = next(i for i, t in enumerate(self.text[path]) if start["at"] in t)
            col = self.text[path][line].index(start["at"]) + 1
            self.carets[path] = [(line, col, col)]

    # ---- state helpers ----
    def _path(self, name):
        return next(p for p in self.text if p.endswith(name))

    def _active(self):
        return self.groups[self.focus]["active"]

    def _carets(self, path):
        return self.carets.setdefault(path, [(0, 0, 0)])

    def _open(self, path):
        group = self.groups[self.focus]
        if path not in group["tabs"]:
            group["tabs"].append(path)
        group["active"] = path
        self.mru = [path] + [p for p in self.mru if p != path]

    def _jump(self, path, line, col):
        self._open(path)
        self.carets[path] = [(line, col, col)]

    def _key(self, action):
        ks = self.km.keys(action) if action in self.km.table else []
        return keys.pretty(ks[0]) if ks else ""

    def _replace(self, ch, back=False):
        """Type ch (or backspace) at every caret, left to right, like multi-cursor editing."""
        path = self._active()
        lines, out, shift, last = self.text[path], [], 0, -1
        for line, c0, c1 in sorted(self._carets(path)):
            if line != last:
                shift, last = 0, line
            a, b = c0 + shift, c1 + shift
            if back and a == b:
                if a == 0:
                    out.append((line, 0, 0))
                    continue
                a -= 1
            lines[line] = lines[line][:a] + ch + lines[line][b:]
            shift += len(ch) - (b - a)
            out.append((line, a + len(ch), a + len(ch)))
        self.carets[path] = out
        self.dirty.add(path)

    def fallback(self, c):
        path = self._active()
        if path is None:
            return False
        carets, lines = self._carets(path), self.text[path]
        if c == "Escape" and len(carets) > 1:
            self.carets[path] = [carets[-1]]
            return True
        if c in ("Left", "Right", "Up", "Down", "Home", "End"):
            out = []
            for line, c0, c1 in carets:
                col = {"Left": c0 - 1 if c0 == c1 else c0, "Right": c1 + 1 if c0 == c1 else c1,
                       "Home": 0, "End": len(lines[line])}.get(c, c1)
                line = min(len(lines) - 1, max(0, line + {"Up": -1, "Down": 1}.get(c, 0)))
                col = min(len(lines[line]), max(0, col))
                out.append((line, col, col))
            self.carets[path] = out
            return True
        if c == "BackSpace":
            self._replace("", back=True)
            return True
        if base.char_of(c) is None:
            return False
        self._replace(base.char_of(c))
        return True

    # ---- quick input ----
    def _prompt(self, prefix):
        self.kind, self.psel = "palette", 0
        self.ask("", prefix, on_submit=self._accept, on_change=lambda _b: setattr(self, "psel", 0))

    def quick_open(self, seq):
        self._prompt("")

    def commands(self, seq):
        self._prompt(">")

    def go_symbol(self, seq):
        self._prompt("@")

    def all_symbols(self, seq):
        self._prompt("#")

    def go_line(self, seq):
        self._prompt(":")

    def _accept(self, buf):
        items = self._items(buf)
        if items and items[min(self.psel, len(items) - 1)][2]:
            items[min(self.psel, len(items) - 1)][2]()

    def press(self, c):
        if self.modal is not None and self.kind == "palette" and c in ("Up", "Down"):
            n = len(self._items(self.modal["buf"]))
            self.psel = max(0, min(n - 1, self.psel + (1 if c == "Down" else -1)))
            return ("typed", c)
        if self.modal is not None and self.kind == "search" and c not in ("Return", "Escape", "BackSpace", "Left", "Right") \
                and base.char_of(c) is None:
            self.modal = None  # global shortcuts keep working while the search box has focus
        return super().press(c)

    def _items(self, buf):
        """[(label, detail, run | None)] for the quick input, switched by its first character."""
        q = buf[1:].strip()
        if buf.startswith(">"):
            return self._command_items(q)
        if buf.startswith("@"):
            return self._symbol_items([self._active()] if self._active() else [], q, False)
        if buf.startswith("#"):
            return self._symbol_items([p for p in self.text if not p.endswith((".yaml", ".md", ".xml"))], q, True)
        if buf.startswith(":"):
            return self._line_items(q)
        return self._file_items(buf.strip())

    def _file_items(self, q):
        paths = self.mru if not q else list(self.text)
        ranked = [(rank(q, name_of(p), p), p) for p in paths]
        ranked = sorted((r, p) for r, p in ranked if r is not None) if q else ranked
        return [(name_of(p), p.rsplit("/", 1)[0] if "/" in p else "", lambda p=p: self._open(p))
                for _, p in ranked]

    def _command_items(self, q):
        ranked = sorted((rank(q, label, label), label, aid) for label, aid in COMMANDS if rank(q, label, label) is not None)
        return [(label, self._key(aid) if aid else "", lambda a=aid: self._run(a)) for _, label, aid in ranked]

    def _run(self, action):
        name = self.HANDLERS.get(action)
        if name:
            getattr(self, name)("")
            return
        self.toast = "not part of this drill"

    def _symbol_items(self, paths, q, show_file):
        found = []
        for path in paths:
            lines = self.text[path]
            for name, kind, needle in SYMBOLS.get(path, []):
                line = next((i for i, t in enumerate(lines) if needle in t), None)
                r = rank(q, name, name)
                if line is None or r is None:
                    continue
                col = lines[line].index(needle) + needle.rindex(name.split("::")[-1])
                found.append((r, name, name_of(path) if show_file else kind, path, line, col))
        found.sort(key=lambda f: f[0])
        return [(n, d, lambda p=p, l=l, c=c: self._jump(p, l, c)) for _, n, d, p, l, c in found]

    def _line_items(self, q):
        path = self._active()
        if path is None:
            return []
        total = len(self.text[path])
        if not q.isdigit():
            line, _, col = self._carets(path)[-1]
            return [(f"Current Line: {line + 1}, Character: {col + 1}. Type a line number between 1 and {total} to navigate to.", "", None)]
        n = min(total, max(1, int(q)))
        return [(f"Press 'Enter' to go to line {n} at column 1.", "", lambda: self._jump(path, n - 1, 0))]

    # ---- layout actions ----
    def split(self, seq):
        path = self._active()
        if path is None:
            return
        self.groups.insert(self.focus + 1, {"tabs": [path], "active": path})
        self.focus += 1

    def close_tab(self, seq):
        path = self._active()
        if path is None:
            return
        if path in self.dirty:
            self.kind = "confirm"
            self.confirm(f"Do you want to save the changes you made to {name_of(path)}?",
                         lambda: (self.save(""), self._close(path)))
            return
        self._close(path)

    def _close(self, path):
        group = self.groups[self.focus]
        group["tabs"].remove(path)
        group["active"] = group["tabs"][-1] if group["tabs"] else None
        if group["tabs"] or len(self.groups) == 1:
            return
        self.groups.pop(self.focus)
        self.focus = max(0, self.focus - 1)

    def save(self, seq):
        path = self._active()
        if path in self.dirty:
            self.dirty.discard(path)
            self.modified.add(path)

    def toggle_terminal(self, seq):
        self.panel = None if self.panel == "terminal" else "terminal"
        self.last_panel = "terminal"

    def toggle_panel(self, seq):
        if self.panel:
            self.last_panel, self.panel = self.panel, None
            return
        self.panel = self.last_panel

    def toggle_sidebar(self, seq):
        self.sidebar = not self.sidebar

    def view_explorer(self, seq):
        self.sidebar, self.view = True, "explorer"

    def view_scm(self, seq):
        self.sidebar, self.view = True, "scm"

    def view_search(self, seq):
        self.sidebar, self.view, self.kind = True, "search", "search"
        self.ask("Search", self.search_q, on_change=lambda b: setattr(self, "search_q", b))

    # ---- editing actions ----
    def comment(self, seq):
        path = self._active()
        tok = COMMENT.get(ext(path or ""))
        if not tok:
            self.toast = "No line comment token for this language"
            return
        lines = self.text[path]
        targets = sorted({l for l, _, _ in self._carets(path) if lines[l].strip()})
        if not targets:
            return
        uncomment = all(lines[l].lstrip().startswith(tok) for l in targets)
        indent = min(len(lines[l]) - len(lines[l].lstrip()) for l in targets)
        delta = {}
        for l in targets:
            s = lines[l]
            i = len(s) - len(s.lstrip())
            if uncomment:
                rest = s[i + len(tok):]
                rest = rest[1:] if rest.startswith(" ") else rest
                lines[l] = s[:i] + rest
                delta[l] = len(lines[l]) - len(s)
                continue
            lines[l] = s[:indent] + tok + " " + s[indent:]
            delta[l] = len(tok) + 1
        self.carets[path] = [(l, max(0, c0 + delta.get(l, 0)), max(0, c1 + delta.get(l, 0)))
                             for l, c0, c1 in self._carets(path)]
        self.dirty.add(path)

    def _block(self):
        path = self._active()
        ls = [l for l, _, _ in self._carets(path)]
        return path, min(ls), max(ls)

    def move_up(self, seq):
        path, a, b = self._block()
        if path is None or a == 0:
            return
        lines = self.text[path]
        lines.insert(b, lines.pop(a - 1))
        self.carets[path] = [(l - 1, c0, c1) for l, c0, c1 in self.carets[path]]
        self.dirty.add(path)

    def move_down(self, seq):
        path, a, b = self._block()
        if path is None or b >= len(self.text[path]) - 1:
            return
        lines = self.text[path]
        lines.insert(a, lines.pop(b + 1))
        self.carets[path] = [(l + 1, c0, c1) for l, c0, c1 in self.carets[path]]
        self.dirty.add(path)

    def copy_down(self, seq):
        path, a, b = self._block()
        if path is None:
            return
        lines = self.text[path]
        lines[b + 1:b + 1] = lines[a:b + 1]
        self.carets[path] = [(l + b - a + 1, c0, c1) for l, c0, c1 in self.carets[path]]
        self.dirty.add(path)

    def _find(self, path, term, whole):
        pat = rf"\b{re.escape(term)}\b" if whole else re.escape(term)
        return [(i, m.start(), m.end()) for i, t in enumerate(self.text[path]) for m in re.finditer(pat, t)]

    def _term(self):
        """(path, term, whole-word) from the last caret: its selection, else the word under it."""
        path = self._active()
        if path is None:
            return None, None, False
        line, c0, c1 = self._carets(path)[-1]
        if c0 != c1:
            return path, self.text[path][line][c0:c1], False
        span = word_at(self.text[path][line], c0)
        if span is None:
            return path, None, True
        return path, self.text[path][line][span[0]:span[1]], True

    def add_next(self, seq):
        path, term, whole = self._term()
        if not term:
            return
        line, c0, c1 = self._carets(path)[-1]
        if c0 == c1:
            span = word_at(self.text[path][line], c0)
            self.carets[path][-1] = (line, span[0], span[1])
            return
        taken = {(l, a) for l, a, _ in self.carets[path]}
        hits = [h for h in self._find(path, term, False) if (h[0], h[1]) not in taken]
        if not hits:
            return
        after = [h for h in hits if (h[0], h[1]) > (line, c0)]
        self.carets[path].append((after or hits)[0])

    def select_all(self, seq):
        path, term, whole = self._term()
        if not term:
            return
        self.carets[path] = self._find(path, term, whole)

    def rename(self, seq):
        path, term, _ = self._term()
        if not term or ext(path) not in (".cpp", ".hpp", ".py"):
            self.toast = "No rename provider for this file"
            return
        self.kind, self.rename_old = "rename", term
        # The old name is pre-selected, so the first typed character replaces it.
        self.ask("Rename", "", on_submit=lambda new: self._rename(term, new))

    def _rename(self, old, new):
        if not new or new == old:
            return
        for path, lines in self.text.items():
            hits = [i for i, t in enumerate(lines) if re.search(rf"\b{re.escape(old)}\b", t)]
            for i in hits:
                lines[i] = re.sub(rf"\b{re.escape(old)}\b", new, lines[i])
            if hits:
                self.dirty.add(path)
        path = self._active()
        line, c0, _ = self._carets(path)[-1]
        col = min(c0, len(self.text[path][line]))
        self.carets[path] = [(line, col, col)]

    # ---- facts ----
    def facts(self):
        path = self._active()
        left, right = (g["active"] for g in (self.groups[0], self.groups[-1]))
        f = {"file": name_of(path) if path else "", "groups": len(self.groups),
             "left_file": name_of(left) if left else "", "right_file": name_of(right) if len(self.groups) > 1 and right else "",
             "panel": self.panel or "closed", "sidebar": self.sidebar, "view": self.view,
             "dirty": path in self.dirty, "saved": sorted(name_of(p) for p in self.modified)}
        if path:
            line, c0, c1 = self._carets(path)[-1]
            f.update({"line": line + 1, "col": c1 + 1, "line_text": self.text[path][line],
                      "selections": len(self.carets[path])})
            for w in self.watch:
                f[f"n:{w}"] = len(re.findall(rf"\b{w}\b", "\n".join(self.text[path])))
        return f

    # ---- render ----
    def render(self, cols, rows):
        sw = SIDEBAR_W if self.sidebar and cols >= 70 else 0
        ew, bh = cols - 3 - sw, rows - 2
        ph = min(9, max(4, bh // 3)) if self.panel else 0
        center = self._editors(ew, bh - ph) + (self._panel(ew, ph) if ph else [])
        side = self._side(sw, bh) if sw else [[] for _ in range(bh)]
        act = self._activity(bh)
        out = [self._titlebar()] + [act[i] + side[i] + center[i] for i in range(bh)] + [self._status(cols)]
        out = [base.pad(r, cols) for r in out]
        if self.modal is not None and self.kind == "palette":
            self._draw_palette(out, cols)
        elif self.modal is not None and self.kind != "search":
            w = min(64, cols - 6)
            row = self.modal_rows(w)
            if self.kind == "rename" and self.modal.get("buf") == "":
                row = [[(" Rename: ", "accent"), (self.rename_old, "hl")]]
            overlay(out, base.box("", row, w, 3, True), 2, (cols - w) // 2)
        return [base.pad(r, cols) for r in out[:rows]]

    def _titlebar(self):
        path = self._active()
        title = f"{'● ' if path in self.dirty else ''}{name_of(path)} - " if path else ""
        return [(f"  {title}rover-nav - Visual Studio Code", "dim")]

    def _activity(self, h):
        items = [("E", "explorer"), ("S", "search"), ("G", "scm"), ("R", ""), ("X", "")]
        rows = []
        for i in range(h):
            if i >= len(items):
                rows.append([("   ", "fg")])
                continue
            letter, view = items[i]
            on = self.sidebar and view == self.view
            rows.append([("▎" if on else " ", "accent"), (letter, "accent" if on else "dim"), (" ", "fg")])
        return rows

    def _tree(self):
        """Explorer rows [(depth, name, path | None)]: folders first, all expanded, lone subfolders joined."""
        def walk(prefix, depth):
            names = sorted({p[len(prefix):].split("/")[0] for p in self.text if p.startswith(prefix)})
            dirs = [n for n in names if any(p.startswith(prefix + n + "/") for p in self.text)]
            for n in dirs:
                where = prefix + n + "/"
                while True:
                    kids = {p[len(where):].split("/")[0] for p in self.text if p.startswith(where)}
                    only = next(iter(kids))
                    if len(kids) != 1 or not any(p.startswith(where + only + "/") for p in self.text):
                        break
                    n, where = f"{n}/{only}", where + only + "/"
                yield depth, n, None
                yield from walk(where, depth + 1)
            for n in names:
                if n not in dirs:
                    yield depth, n, prefix + n
        yield from walk("", 1)

    def _side(self, w, h):
        body = []
        if self.view == "explorer":
            body = [[(" EXPLORER", "dim")], [(" ▾ ROVER-NAV", "fg")]]
            for depth, name, path in self._tree():
                if path is None:
                    body.append([(f"{'  ' * depth}▾ {name}", "fg")])
                    continue
                style = "sel" if path == self._active() else "fg"
                mark = "M" if path in self.modified else ""
                label = f"{'  ' * depth}  {name}"
                body.append([(label.ljust(w - 3)[:w - 3], style), (f" {mark} ", "ok" if style == "fg" else style)])
        elif self.view == "search":
            body = self._search_rows(w)
        else:
            changed = sorted(self.modified)
            body = [[(" SOURCE CONTROL", "dim")], [(f" ▾ CHANGES  {len(changed)}", "fg")]]
            body += [[(f"   {name_of(p)}".ljust(w - 3), "fg"), (" M ", "ok")] for p in changed]
            body += [] if changed else [[("   No changes", "dim")]]
        return [base.pad(body[i], w) if i < len(body) else base.pad([], w) for i in range(h)]

    def _search_rows(self, w):
        editing = self.modal is not None and self.kind == "search"
        q = self.modal["buf"] if editing else self.search_q
        field = [(" " + q, "fg")] if q else [(" Search", "dim")]
        if editing:
            field = [(" " + q, "fg"), (" ", "cursor")]
        rows = [[(" SEARCH", "dim")], field]
        if not q:
            return rows
        hits = {}
        for path, lines in self.text.items():
            for i, t in enumerate(lines):
                if q.lower() in t.lower():
                    hits.setdefault(path, []).append(t)
        total = sum(len(v) for v in hits.values())
        rows.append([(f" {total} results in {len(hits)} files", "dim")])
        for path, texts in hits.items():
            rows.append([(f" ▾ {name_of(path)}", "fg"), (f"  {len(texts)}", "dim")])
            for t in texts:
                s = t.strip()
                i = max(0, s.lower().find(q.lower()))
                rows.append([("    " + s[:i], "fg"), (s[i:i + len(q)], "hl"), (s[i + len(q):], "fg")])
        return rows

    def _editors(self, w, h):
        n = len(self.groups)
        widths = [w // n] * n
        widths[-1] += w - sum(widths)
        blocks = [self._group(g, i, widths[i], h) for i, g in enumerate(self.groups)]
        return base.hstack(*blocks)

    def _group(self, g, gi, w, h):
        left = [("│", "dim")] if gi else []
        w -= len(left)
        rows = [[(f" {name_of(p)} {'●' if p in self.dirty else '×'} ", "sel" if p == g["active"] else "dim")
                 for p in g["tabs"]]]
        if g["active"] is None:
            hints = [("Show All Commands", "workbench.action.showCommands"), ("Go to File", "workbench.action.quickOpen"),
                     ("Toggle Terminal", "workbench.action.terminal.toggleTerminal")]
            rows += [[]] * 3 + [[("  " + f"{label:<22}{self._key(a)}", "dim")] for label, a in hints]
        else:
            rows += [[(" " + g["active"].replace("/", " > "), "dim")]] + self._lines(g, gi == self.focus, w, h - 2)
        rows = [base.pad(r, w) for r in (rows + [[]] * h)[:h]]
        return [left + r for r in rows]

    def _lines(self, g, focused, w, h):
        path = g["active"]
        lines, carets = self.text[path], self._carets(path)
        cur = carets[-1][0]
        top = 0 if cur < h else cur - h + 1
        comment = COMMENT.get(ext(path), "\0")
        out = []
        for i in range(top, min(len(lines), top + h)):
            text = lines[i]
            style = "dim" if text.strip().startswith(comment) else "fg"
            cells = [(ch, style) for ch in text] + [(" ", "fg")]
            for l, c0, c1 in carets:
                if l != i:
                    continue
                for j in range(c0, c1):
                    cells[j] = (cells[j][0], "hl")
                if c0 == c1 and focused:
                    cells[c0] = (cells[c0][0], "cursor")
            num = f"{i + 1:>4} "
            out.append([(num, "fg" if i == cur else "dim")] + merge(cells[:w - len(num)]))
        return out

    def _panel(self, w, h):
        head = [(f" {t.upper()} ", "accent" if t == self.panel else "dim") for t in PANEL_TABS]
        if self.panel == "terminal":
            body = [[(" " + t, "fg")] for t in TERMINAL] + [[(" " + PROMPT, "fg"), (" ", "cursor")]]
        elif self.panel == "problems":
            body = [[(" No problems have been detected in the workspace.", "dim")]]
        else:
            body = []
        rows = [[("─" * w, "dim")], head] + body
        return [base.pad(r, w) for r in (rows + [[]] * h)[:h]]

    def _status(self, cols):
        path = self._active()
        if self.pending:
            left = f" ({keys.pretty(self.pending)}) was pressed. Waiting for second key of chord..."
        else:
            left = f" fix/odom-drift{'*' if self.modified else ''}   0 errors  0 warnings"
        if not path:
            return [(left, "accent")]
        line, _, c1 = self._carets(path)[-1]
        n = len(self.carets[path])
        chosen = sum(b - a for _, a, b in self.carets[path])
        sel = f" ({chosen} selected)" if chosen else ""
        pos = f"{n} selections{sel}" if n > 1 else f"Ln {line + 1}, Col {c1 + 1}{sel}"
        right = f"{pos}   Spaces: {INDENT.get(ext(path), 2)}   UTF-8   LF   {LANG.get(ext(path), 'Plain Text')} "
        return [(left.ljust(cols - len(right)), "accent"), (right, "accent")]

    def _draw_palette(self, out, cols):
        w = min(64, cols - 6)
        buf, cur = self.modal["buf"], self.modal["cur"]
        items = self._items(buf)
        sel = min(self.psel, max(0, len(items) - 1))
        top = max(0, sel - PALETTE_ROWS + 1)
        shown = items[top:top + PALETTE_ROWS]
        inner = w - 2
        body = [[(" " + buf[:cur], "fg"), (buf[cur:cur + 1] or " ", "cursor"), (buf[cur + 1:], "fg")]]
        for i, (label, detail, _) in enumerate(shown):
            row = f" {label}".ljust(max(0, inner - len(detail) - 1))[:max(0, inner - len(detail) - 1)] + detail + " "
            body.append([(row, "sel" if top + i == sel else "fg")])
        if not shown:
            body.append([(" No matching results", "dim")])
        overlay(out, base.box("", body, w, len(body) + 2, True), 1, (cols - w) // 2)


SIM = VscodeSim
