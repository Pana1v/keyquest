"""GNOME desktop: 4 workspaces, window state, app launch keys, popups."""
from . import base

WORKSPACES = 9  # keys exist for 1-9, real count is dynamic
CLOCK = "Mon 14 Dec  14:32"
# favorites in dock order, so Super+1..9 launch or focus them
DOCK = ["brave", "files", "edge", "spotify", "chrome", "foxglove", "terminator", "code", "obsidian"]
# command typed in Alt+F2 -> app
RUN_COMMANDS = {"brave-browser": "brave", "nautilus": "files", "terminator": "terminator"}
TITLES = {"terminator": "dev@robot1: ~/rover_ws", "brave": "New Tab - Brave", "files": "Home",
          "edge": "New tab - Microsoft Edge", "chrome": "New Tab - Google Chrome", "obsidian": "Obsidian",
          "spotify": "Spotify", "foxglove": "Foxglove"}
BODY = {"terminator": ["$ colcon build --symlink-install", "Starting >>> nav2_mppi_controller"],
        "brave": ["docs.nav2.org", "Configuration Guide"], "files": ["Documents  Downloads  rover_ws"],
        "code": ["nav2_params.yaml", "  controller_server:"], "rviz2": ["Displays", "Map  Costmap  Path"],
        "edge": ["Search the web"]}
CLIPBOARD = ["ros2 bag play rosbag2_2026_12_11.mcap", "colcon build --packages-select nav2_mppi_controller",
             "fix/odom-drift", "mppi.yaml"]


class GnomeSim(base.Sim):
    tool = "gnome"
    HANDLERS = {
        "wm.switch-to-workspace-left": "ws_left", "wm.switch-to-workspace-right": "ws_right",
        "wm.switch-to-workspace-last": "ws_last",
        "wm.move-to-workspace-left": "mv_left", "wm.move-to-workspace-right": "mv_right",
        "wm.move-to-workspace-last": "mv_last",
        "wm.close": "close", "wm.show-desktop": "show_desktop", "wm.minimize": "minimize",
        "wm.toggle-maximized": "toggle_max", "wm.unmaximize": "unmax",
        "mutter.toggle-tiled-left": "tile_left", "mutter.toggle-tiled-right": "tile_right",
        "wm.switch-windows": "alt_tab", "wm.panel-run-dialog": "run_dialog",
        "media.terminal": "open_terminal", "media.www": "open_browser", "media.home": "open_files",
        "media.email": "open_mail", "custom.Rofi launcher": "open_rofi",
        "custom.Clipboard history (clip-deck)": "open_clip", "shell.toggle-message-tray": "open_tray",
        **{f"shell.switch-to-application-{n}": f"app{n}" for n in range(1, 10)},
        "shell.show-screenshot-ui": "open_shot",
    }

    def setup(self, start):
        self.ws = start.get("ws", 1)
        self.wins = [dict(w, min=w.get("min", False), max=w.get("max", False), tile="") for w in start.get("windows", [])]
        self.mru = [w["id"] for w in self.wins]  # most recently focused first
        self.hidden = set()  # stock: workspaces in mutter's show-desktop state
        self.saved = {}      # mine: workspace -> window ids the show-desktop extension minimized
        self.popup = ""      # "clipboard", "rofi", "tray", "shot"
        self.clip_sel = 0
        self.pasted = ""
        self.shot = ""
        self.launched = 0

    # ---- state helpers ----
    def on_ws(self, n):
        return [w for w in self.wins if w["ws"] == n]

    def focused(self):
        if self.ws in self.hidden:
            return None
        for wid in self.mru:
            w = self.win(wid)
            if w["ws"] == self.ws and not w["min"]:
                return w
        return None

    def win(self, wid):
        return next(w for w in self.wins if w["id"] == wid)

    def focus(self, w):
        self.mru.remove(w["id"])
        self.mru.insert(0, w["id"])

    def need_focus(self):
        w = self.focused()
        if w is None:
            self.toast = "No focused window"
        return w

    # ---- workspaces ----
    def count(self):
        """Dynamic workspaces: every occupied one plus one empty at the end."""
        return max(max((w["ws"] for w in self.wins), default=0) + 1, self.ws)

    def go(self, n):
        if n <= self.count():  # a workspace that does not exist is a no-op
            self.ws = n

    def ws_left(self, seq):
        self.go(max(1, self.ws - 1))

    def ws_right(self, seq):
        self.go(self.ws + 1)

    def ws_last(self, seq):
        self.go(self.count())

    def send(self, n):
        w = self.need_focus()
        if w is None:
            return
        if n > self.count():
            return
        w["ws"] = n  # you stay on the current workspace, the window leaves
        self.focus(w)

    def mv_left(self, seq):
        self.send(max(1, self.ws - 1))

    def mv_right(self, seq):
        self.send(self.ws + 1)

    def mv_last(self, seq):
        self.send(self.count())

    # ---- window state ----
    def close(self, seq):
        w = self.need_focus()
        if w is None:
            return
        self.wins.remove(w)
        self.mru.remove(w["id"])

    def show_desktop(self, seq):
        if self.km.mode == "stock":
            self.hidden ^= {self.ws}
            return
        # the show-desktop extension minimizes everything, a second press restores it
        shown = [w for w in self.on_ws(self.ws) if not w["min"]]
        if shown:
            for w in shown:
                w["min"] = True
            self.saved[self.ws] = sorted((w["id"] for w in shown), key=self.mru.index)
            return
        ids = [i for i in self.saved.pop(self.ws, []) if any(w["id"] == i and w["min"] for w in self.wins)]
        for i in ids:
            self.win(i)["min"] = False
        if ids:
            self.focus(self.win(ids[0]))

    def minimize(self, seq):
        w = self.need_focus()
        if w is not None:
            w["min"] = True

    def toggle_max(self, seq):
        w = self.need_focus()
        if w is None:
            return
        w["max"], w["tile"] = not w["max"], ""

    def unmax(self, seq):
        w = self.need_focus()
        if w is not None:
            w["max"] = False

    def tile(self, side):
        w = self.need_focus()
        if w is None:
            return
        w["tile"] = "" if w["tile"] == side else side
        w["max"] = False

    def tile_left(self, seq):
        self.tile("left")

    def tile_right(self, seq):
        self.tile("right")

    def alt_tab(self, seq):
        shown = [self.win(i) for i in self.mru if self.win(i)["ws"] == self.ws and not self.win(i)["min"]]
        if len(shown) < 2 or self.ws in self.hidden:
            return
        self.focus(shown[1])

    # ---- launching ----
    def launch(self, app):
        self.launched += 1
        self.hidden.discard(self.ws)  # a new window ends show-desktop
        w = {"id": f"{app}-{self.launched}", "app": app, "title": TITLES.get(app, app), "ws": self.ws,
             "min": False, "max": False, "tile": ""}
        self.wins.append(w)
        self.mru.insert(0, w["id"])

    def open_terminal(self, seq):
        self.launch("terminator")

    def open_browser(self, seq):
        self.launch("edge")  # xdg default http handler

    def open_files(self, seq):
        self.launch("files")

    def open_mail(self, seq):
        self.launch("edge")  # xdg default mailto handler

    def open_app(self, n):
        """Super+N: focus the Nth favorite (this workspace first), or start it."""
        app = DOCK[n - 1]
        mine = sorted((w for w in self.wins if w["app"] == app), key=lambda w: (w["ws"] != self.ws, self.mru.index(w["id"])))
        if not mine:
            self.launch(app)
            return
        w = mine[0]
        self.ws, w["min"] = w["ws"], False
        self.hidden.discard(self.ws)
        self.focus(w)

    def run_dialog(self, seq):
        def submit(cmd):
            app = RUN_COMMANDS.get(cmd.strip())
            if app:
                self.launch(app)
            else:
                self.toast = f"Execution of '{cmd}' failed"
        self.ask("Run a Command", on_submit=submit)

    # ---- popups ----
    def open_rofi(self, seq):
        self.popup = "rofi"

    def open_clip(self, seq):
        self.popup, self.clip_sel = "clipboard", 0

    def open_tray(self, seq):
        self.popup = "tray"

    def open_shot(self, seq):
        self.popup = "shot"

    def press(self, c):
        # an open popup grabs the keyboard: window manager chords do not fire
        if self.popup and self.modal is None:
            self.toast, self.pending = "", ""
            if self.fallback(c):
                return ("typed", c)
            self.toast = f"{c} does nothing here"
            return ("unbound", c)
        return super().press(c)

    def fallback(self, c):
        if not self.popup:
            return False
        if c == "Escape":
            self.popup = ""
            return True
        if self.popup == "clipboard" and c in ("Down", "Up"):
            step = 1 if c == "Down" else -1
            self.clip_sel = (self.clip_sel + step) % len(CLIPBOARD)  # the list wraps
            return True
        if self.popup == "clipboard" and c[:4] == "Alt+" and c[4:].isdigit() and 1 <= int(c[4:]) <= len(CLIPBOARD):
            self.pasted = CLIPBOARD[int(c[4:]) - 1]
            self.popup = ""
            return True
        if self.popup == "clipboard" and c == "Return":
            self.pasted = CLIPBOARD[self.clip_sel]
            self.popup = ""
            return True
        if self.popup == "shot" and c == "Return":
            self.shot, self.popup = "area", ""
            return True
        return False

    # ---- observable state ----
    def facts(self):
        f = {"ws": self.ws, "focused": (self.focused() or {}).get("id", ""),
             "visible": len([w for w in self.on_ws(self.ws) if not w["min"]]) * (self.ws not in self.hidden),
             "apps": sorted(w["app"] for w in self.on_ws(self.ws)),
             "terminal": any(w["app"] == "terminator" for w in self.on_ws(self.ws)),
             "browser": any(w["app"] in ("brave", "edge", "chrome") for w in self.on_ws(self.ws)),
             "popup": self.popup, "pasted": self.pasted, "screenshot": self.shot}
        f["desktop_shown"] = f["visible"] == 0 and (self.ws in self.hidden or self.ws in self.saved)
        for n in range(1, WORKSPACES + 1):
            f[f"ws{n}"] = sorted(w["id"] for w in self.on_ws(n))
        for w in self.wins:
            f[f"{w['id']}_max"], f[f"{w['id']}_min"], f[f"{w['id']}_tile"] = w["max"], w["min"], w["tile"]
        return f

    # ---- drawing ----
    def rect(self, w, k, W, H):
        if w["max"]:
            return 0, 0, W, H
        if w["tile"]:
            half = W // 2
            return (0, 0, half, H) if w["tile"] == "left" else (half, 0, W - half, H)
        return 3 + 5 * k, 1 + k, max(24, W * 6 // 10), max(7, H * 6 // 10)

    def render(self, cols, rows):
        H = rows - 2  # bar on top, modal/status line at the bottom
        grid = [[(" ", "fg")] * cols for _ in range(H)]

        def put(x, y, text, style):
            for i, ch in enumerate(text):
                if 0 <= y < H and 0 <= x + i < cols:
                    grid[y][x + i] = (ch, style)

        def window(x, y, w, h, title, lines, style, fill=True):
            if w < 4 or h < 3:
                return
            for yy in range(h):
                put(x, y + yy, " " * w, "fg")
            put(x, y, "╭" + f" {title} "[:w - 2].ljust(w - 2, "─") + "╮", style)
            for yy in range(1, h - 1):
                put(x, y + yy, "│", style)
                put(x + w - 1, y + yy, "│", style)
            for i, line in enumerate(lines[:h - 2]):
                put(x + 2, y + 1 + i, line[:w - 4], "dim")
            put(x, y + h - 1, "╰" + "─" * (w - 2) + "╯", style)

        focus = self.focused()
        shown = [w for w in self.on_ws(self.ws) if not w["min"]] if self.ws not in self.hidden else []
        index = {w["id"]: k for k, w in enumerate(self.on_ws(self.ws))}
        for wid in reversed(self.mru):  # back to front
            w = next((s for s in shown if s["id"] == wid), None)
            if w is None:
                continue
            x, y, ww, wh = self.rect(w, index[w["id"]], cols, H - 1)
            mark = {"max": " (maximized)", "left": " (tiled left)", "right": " (tiled right)"}
            tag = mark["max"] if w["max"] else mark.get(w["tile"], "")
            window(x, y, ww, wh, w["title"] + tag, BODY.get(w["app"], []), "accent" if w is focus else "dim")
        if self.ws in self.hidden:
            put(max(0, cols // 2 - 10), H // 2, "Desktop (windows hidden)", "dim")

        running = {w["app"] for w in self.wins}
        dock = "  ".join(("● " if a in running else "  ") + a for a in DOCK)
        put(max(0, (cols - len(dock)) // 2), H - 1, dock, "dim")

        self.draw_popup(window, put, cols, H)
        bar = [(" Activities ", "fg"), (" ", "fg")]
        for n in range(1, self.count() + 1):
            busy = "•" if self.on_ws(n) and n != self.ws else " "
            bar.append((f" {n}{busy}", "sel" if n == self.ws else "dim"))
        bar.append(("   ", "fg"))
        bar.append((CLOCK, "fg"))
        bar.append(("     en  wifi  vol  bat 87%", "dim"))
        out = [base.pad(bar, cols)]
        for row in grid:
            segs = []
            for ch, st in row:
                if segs and segs[-1][1] == st:
                    segs[-1] = (segs[-1][0] + ch, st)
                else:
                    segs.append((ch, st))
            out.append(segs)
        status = self.modal_rows(cols) or [[(f" {self.pending}", "dim")] if self.pending else []]
        out.append(base.pad(status[0], cols))
        return out

    def draw_popup(self, window, put, cols, H):
        if self.popup == "clipboard":
            w = min(cols - 4, 64)
            x = (cols - w) // 2
            hint = "ENTER paste   ALT+1..9 paste nth"
            window(x, 2, w, len(CLIPBOARD) + 6, f"CLIPBOARD  {len(CLIPBOARD)} CLIPS", ["> search"], "accent")
            for i, item in enumerate(CLIPBOARD):
                put(x + 2, 5 + i, f"{i + 1:02d}  {item}".ljust(w - 4)[:w - 4], "sel" if i == self.clip_sel else "fg")
            put(x + 2, 5 + len(CLIPBOARD), hint[:w - 4], "dim")
        elif self.popup == "rofi":
            w = min(cols - 4, 50)
            window((cols - w) // 2, 2, w, 7, "rofi", ["> ", "Brave", "Files", "Terminator", "Visual Studio Code"], "accent")
        elif self.popup == "tray":
            w = min(cols - 4, 40)
            window(cols - w - 2, 1, w, 6, "Notifications", ["colcon: build finished", "No other notifications"], "accent")
        elif self.popup == "shot":
            w = min(cols - 4, 44)
            window((cols - w) // 2, H - 6, w, 3, "Screenshot", ["area  screen  window    Enter: capture"], "accent")


SIM = GnomeSim


def _on_ws(n):
    return lambda self, seq: self.go(n)


def _move(n):
    return lambda self, seq: self.send(n)


for _n in range(1, 10):
    setattr(GnomeSim, f"app{_n}", lambda self, seq, n=_n: self.open_app(n))

for _n in range(1, WORKSPACES + 1):
    setattr(GnomeSim, f"sw{_n}", _on_ws(_n))
    setattr(GnomeSim, f"mv{_n}", _move(_n))
    GnomeSim.HANDLERS[f"wm.switch-to-workspace-{_n}"] = f"sw{_n}"
    GnomeSim.HANDLERS[f"wm.move-to-workspace-{_n}"] = f"mv{_n}"
