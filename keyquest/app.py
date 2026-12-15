"""keyquest window. Two screens in a stack:

    map:   tools as worlds (live thumbnail of the mock, level path 1-2-3-4-5-6, stars), plus a typing test
    play:  goal bar . par meter . Hint (F7) / Restart (Shift+F7) / map (Ctrl+F7)
           mock screen, sized to the window; a popup lists the next keys while a sequence is half typed
           keycaps of what you pressed . hints
           result card over the screen when the goal is met (Enter = next level)
"""
import json
import os
import re
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from keyquest import fingers, keys, sims  # noqa: E402
from keyquest.sims import base  # noqa: E402
from keyquest.stage.term import TermStage, palette  # noqa: E402
from keyquest.typing_test import TypingTest  # noqa: E402

APP_ID = "io.github.keyquest"
STATE_FILE = Path(GLib.get_user_state_dir()) / "keyquest.json"
TYPING_LEVELS = Path(__file__).parent / "typing_levels.json"

GROUPS = [("Terminal", [("yazi", "yazi"), ("lazygit", "lazygit"), ("fresh", "Fresh"), ("tmux", "tmux"),
                        ("shell", "Shell")]),
          ("Desktop", [("terminator", "Terminator"), ("popshell", "Pop Shell"), ("gnome", "GNOME"), ("rofi", "rofi")]),
          ("Editors", [("vscode", "VS Code"), ("obsidian", "Obsidian")]),
          ("Typing", [("typing", "Typing speed")])]
LABELS = {t: label for _g, tools in GROUPS for t, label in tools}
MODIFIER_KEYS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L", "Super_R",
                 "Meta_L", "Meta_R", "ISO_Level3_Shift", "Caps_Lock", "Num_Lock"}
MAX_BOX = 5        # Leitner boxes: 1 = review soon, 5 = known
MAX_STARS = 3
FEED = 14          # keycaps kept in the pressed-keys feed
NEXT_KEYS = 24     # rows in the "next keys" popup
RESULT_GUARD = 0.35  # seconds the result card ignores keys, so a held key can't skip it
# F7 is the only function key no tool here binds, so the game's own keys live on it.
GAME_KEYS = {(Gdk.KEY_F7, 0): "hint", (Gdk.KEY_F7, Gdk.ModifierType.SHIFT_MASK): "restart",
             (Gdk.KEY_F7, Gdk.ModifierType.CONTROL_MASK): "map"}
# Typing stars: wpm and accuracy both needed.
TYPING_STARS = [(60, 95, 3), (40, 90, 2)]


def load_state():
    """Progress; anything malformed is dropped rather than crashing the game."""
    try:
        data = json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    state = {}
    for k in ("best", "box", "stars", "wpm"):
        part = data.get(k)
        part = part if isinstance(part, dict) else {}
        state[k] = {key: v for key, v in part.items() if isinstance(v, int) and not isinstance(v, bool)}
    state["guide"] = data["guide"] if isinstance(data.get("guide"), bool) else True
    return state


def save_state(state):
    """Atomic write: a crash mid-save keeps the old file. Returns False when the state dir is unwritable."""
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1))
        os.replace(tmp, STATE_FILE)
    except OSError:
        return False
    return True


def stars_for(n, par, hints):
    """3 = at par without hints, 2 = within 1.5x par (or one hint), 1 = done."""
    if n <= par and hints == 0:
        return 3
    if n <= par * 1.5 and hints <= 1:
        return 2
    return 1


def typing_stars(wpm, accuracy):
    for min_wpm, min_acc, stars in TYPING_STARS:
        if wpm >= min_wpm and accuracy >= min_acc:
            return stars
    return 1


def event_chord(ctrl, keyval, keycode, state, caps=False):
    """GDK key event -> canonical chord (keys.chord rules), or None for a bare modifier.
    caps=False ignores Caps Lock, as GNOME and app shortcuts do; the typing test passes True."""
    name = Gdk.keyval_name(keyval) or ""
    if name in MODIFIER_KEYS:
        return None
    mods = {m for mask, m in ((Gdk.ModifierType.CONTROL_MASK, "Ctrl"), (Gdk.ModifierType.ALT_MASK, "Alt"),
                              (Gdk.ModifierType.SHIFT_MASK, "Shift"), (Gdk.ModifierType.SUPER_MASK, "Super"))
            if state & mask}

    # With Ctrl/Alt/Super, configs name the unshifted key (Ctrl+Shift+Super+1, not ...+exclam).
    if mods & keys.STRONG:
        ok, base_kv, *_ = ctrl.get_widget().get_display().translate_key(keycode, 0, ctrl.get_group())
        if ok:
            keyval, name = base_kv, Gdk.keyval_name(base_kv) or name
    if name == "ISO_Left_Tab":
        return keys.chord(mods | {"Shift"}, "Tab")

    uni = Gdk.keyval_to_unicode(keyval)
    key = chr(uni) if uni > 32 and uni != 127 else name
    if not caps and len(key) == 1 and key.isalpha():
        key = key.upper() if "Shift" in mods else key.lower()
    return keys.chord(mods, key)


def css():
    """Opaque surfaces from the rice palette: the theme's translucent window shows the desktop through.
    Secondary text uses fg2, not opacity, so its contrast is known."""
    p = palette()
    return f"""
    window.keyquest {{ color: {p['text']}; font-size: 1.15em; }}
    window.keyquest, window.keyquest .main {{ background-color: {p['bg']}; }}
    window.keyquest headerbar {{ background-color: {p['card']}; }}
    window.keyquest .dim-label {{ opacity: 1; color: {p['text2']}; }}
    .world {{ padding: 14px; border-radius: 10px; background-color: {p['card']}; }}
    .world:hover, .world:focus-visible {{ background-color: {p['surface']}; }}
    .world-name {{ font-weight: 800; font-size: 1.25em; }}
    .level {{ min-width: 34px; min-height: 34px; padding: 0; border-radius: 17px; font-weight: 700;
              border: 2px solid {p['text3']}; background: none; color: {p['text']}; }}
    .level.stars-1, .level.stars-2, .level.stars-3 {{ border-color: {p['accent']}; }}
    .level.stars-1 {{ background-image: linear-gradient(to top, {p['accent']} 33%, transparent 33%); }}
    .level.stars-2 {{ background-image: linear-gradient(to top, {p['accent']} 67%, transparent 67%); color: {p['bg']}; }}
    .level.stars-3 {{ background-image: none; background-color: {p['accent']}; color: {p['bg']}; }}
    .level.next {{ border-width: 3px; border-color: {p['text']}; }}
    .level.locked {{ opacity: 0.4; }}
    .path {{ color: {p['text3']}; }}
    .star {{ color: {p['accent']}; }}
    .star.empty {{ color: {p['text3']}; }}
    .total {{ font-weight: 800; font-size: 1.25em; }}
    .goal {{ font-weight: 800; font-size: 1.35em; }}
    .keycap {{ font-family: "JetBrains Mono"; padding: 2px 8px; border-radius: 6px; background-color: {p['card']};
               border: 1px solid {p['text3']}; border-bottom-width: 3px; color: {p['text']}; }}
    .keycap.fresh {{ border-color: {p['accent']}; }}
    .keycap.dead {{ border-color: {p['red']}; }}
    .keysep {{ color: {p['text2']}; }}
    .finger {{ color: {p['text2']}; }}
    .meter-label {{ font-weight: 700; font-size: 1.1em; }}
    .next {{ padding: 8px 12px; border-radius: 8px; background-color: {p['card']}; }}
    .which {{ padding: 10px 14px; border-radius: 8px; background-color: {p['card']}; border: 1px solid {p['text3']}; }}
    .result {{ padding: 28px 36px; border-radius: 14px; background-color: {p['card']}; border: 1px solid {p['text3']}; }}
    .result-title {{ font-weight: 800; font-size: 2em; }}
    button.suggested-action {{ background-color: {p['accent']}; color: {p['bg']}; }}
    levelbar block.filled {{ background-color: {p['accent']}; }}
    levelbar.over block.filled {{ background-color: {p['yellow']}; }}
    """


def keycaps(chord, extra=(), hands=False):
    """'Ctrl+Shift+o g' -> [Ctrl]+[Shift]+[O] then [G]. hands: the finger for each key under its cap."""
    box = Gtk.Box(spacing=3, valign=Gtk.Align.CENTER)
    for i, (step, canon) in enumerate(zip(keys.pretty(chord).split(" "), chord.split(" "))):
        if i:
            box.append(Gtk.Label(label="then", css_classes=["keysep", "caption"],
                                 valign=Gtk.Align.START if hands else Gtk.Align.FILL,
                                 margin_top=6 if hands else 0))  # level with the cap, not its caption
        captions = fingers.step_fingers(canon)
        for j, part in enumerate(re.split(r"\+(?=.)", step)):  # a trailing '+' is the plus key itself
            if j:
                box.append(Gtk.Label(label="+", css_classes=["keysep"], valign=Gtk.Align.START if hands else Gtk.Align.FILL))
            cap = Gtk.Label(label=part, css_classes=["keycap", *extra])
            if not hands:
                box.append(cap)
                continue
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            cap.set_halign(Gtk.Align.CENTER)
            col.append(cap)
            col.append(Gtk.Label(label=captions[j], css_classes=["finger", "caption"]))
            box.append(col)
    return box


def star_row(n, pixel_size=None):
    box = Gtk.Box(spacing=2)
    for i in range(MAX_STARS):
        icon = "starred-symbolic" if i < n else "non-starred-symbolic"
        img = Gtk.Image(icon_name=icon, css_classes=["star"] + ([] if i < n else ["empty"]))
        if pixel_size:
            img.set_pixel_size(pixel_size)
        box.append(img)
    return box


def clear(box):
    while (child := box.get_first_child()) is not None:
        box.remove(child)


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="keyquest", css_classes=["keyquest"])
        self.set_default_size(1280, 860)
        provider = Gtk.CssProvider()
        provider.load_from_data(css(), -1)
        Gtk.StyleContext.add_provider_for_display(self.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.dotfiles = keys.find_dotfiles()
        self.table = keys.build(self.dotfiles)
        self.mode = "mine" if self.dotfiles else "stock"
        self.state = load_state()
        self.tool = self.mission = self.sim = self.km = None
        self.index, self.par, self.used = 0, [], set()
        self.pressed, self.hints, self.done, self.done_at = [], 0, False, 0.0

        self.set_titlebar(self._header())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, css_classes=["main"])
        self.stack.add_named(self._map_page(), "map")
        self.stack.add_named(self._play_page(), "play")
        self.set_child(self.stack)

        keyctl = Gtk.EventControllerKey()
        keyctl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keyctl.connect("key-pressed", self._on_key)
        self.add_controller(keyctl)

        # Desktop shortcuts (Super chords) reach the game only while the mock screen has focus.
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_: self._inhibit(True))
        focus.connect("leave", lambda *_: self._inhibit(False))
        self.stage.add_controller(focus)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda *_: self.stage.grab_focus())
        self.stage.add_controller(click)

        GLib.timeout_add(100, self._tick)
        self._show_map()

    def _missions(self, tool):
        if tool == "typing":
            return json.loads(TYPING_LEVELS.read_text())
        return sims.missions(tool, self.table)

    def _tools(self):
        return [t for _g, tools in GROUPS for t, _l in tools
                if t == "typing" or (sims.MISSIONS / f"{t}.json").exists()]

    # ---- header ----
    def _header(self):
        bar = Gtk.HeaderBar()
        self.back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="All tools (Ctrl+F7)", visible=False)
        self.back.connect("clicked", lambda *_: self._show_map())
        bar.pack_start(self.back)

        self.mode_mine = Gtk.ToggleButton(label="My dotfiles")
        self.mode_stock = Gtk.ToggleButton(label="Stock keys", group=self.mode_mine)
        (self.mode_mine if self.mode == "mine" else self.mode_stock).set_active(True)
        self.mode_mine.set_sensitive(self.dotfiles is not None)
        self.mode_mine.connect("toggled", self._on_mode)
        modes = Gtk.Box(css_classes=["linked"])
        modes.append(self.mode_mine)
        modes.append(self.mode_stock)
        bar.pack_start(modes)

        self.title = Gtk.Label(label="keyquest", css_classes=["title"], ellipsize=3, width_chars=12, max_width_chars=90)
        bar.set_title_widget(self.title)

        self.total = Gtk.Label(css_classes=["total"], margin_start=16)
        total_star = Gtk.Image(icon_name="starred-symbolic", css_classes=["star"], pixel_size=20)
        weak = Gtk.Button(label="Practise weakest")
        weak.set_tooltip_text("Play the level whose keys you know least")
        weak.connect("clicked", lambda *_: self._practise_weakest())
        bar.pack_end(weak)
        bar.pack_end(self.total)
        bar.pack_end(total_star)
        return bar

    # ---- map ----
    def _map_page(self):
        self.map_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22, margin_top=22, margin_bottom=28,
                               margin_start=28, margin_end=28)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(self.map_box)
        return scroll

    def _fill_map(self):
        clear(self.map_box)
        if self.dotfiles is None:
            self.map_box.append(Gtk.Label(
                xalign=0, wrap=True, css_classes=["dim-label"],
                label="No dotfiles found, so every level uses stock keys. Set DOTFILES to a dotfiles repo "
                      "with a modules/ folder to practise your own bindings."))
        for group, tools in GROUPS:
            present = [(t, label) for t, label in tools if t in self._tools()]
            if not present:
                continue
            self.map_box.append(Gtk.Label(label=group, xalign=0, css_classes=["title-4", "dim-label"]))
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1,
                               max_children_per_line=3, row_spacing=14, column_spacing=14)
            for tool, label in present:
                flow.append(self._world(tool, label))
            self.map_box.append(flow)
        self._update_total()

    def _world(self, tool, label):
        """One tool: live thumbnail of its first level (a button: Enter plays), name, stars, level path."""
        missions = self._missions(tool)
        thumb = TermStage(mini=True)
        if tool == "typing":
            thumb.show(TypingTest(missions[0], seed=0).render)
        else:
            km = keys.Keymap(tool, self.table[tool], self.mode)
            thumb.show(sims.sim_class(tool)(km, missions[0].get("start")).render)
        play = Gtk.Button(child=thumb, css_classes=["flat"], tooltip_text=f"Play the next {label} level")
        play.connect("clicked", lambda *_: self._start(tool, self._next_unfinished(tool)))

        earned = sum(self._stars(m) for m in missions)
        head = Gtk.Box(spacing=6)
        head.append(Gtk.Label(label=label, xalign=0, hexpand=True, css_classes=["world-name"]))
        head.append(Gtk.Label(label=f"{earned} / {len(missions) * MAX_STARS}", css_classes=["dim-label", "numeric"]))
        head.append(Gtk.Image(icon_name="starred-symbolic", css_classes=["star"]))

        nxt = self._next_unfinished(tool)
        path = Gtk.Box(halign=Gtk.Align.START)
        for i, m in enumerate(missions):
            if i:
                path.append(Gtk.Label(label="──", css_classes=["path"]))
            path.append(self._level_button(tool, i, m, i == nxt))

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["world"])
        for w in (play, head, path):
            box.append(w)
        return box

    def _level_button(self, tool, i, m, is_next):
        playable = self._playable(tool, m)
        stars = self._stars(m)
        classes = ["level"] + ([f"stars-{stars}"] if stars else [])  # fills a third per star
        classes += ["next"] if is_next and stars < MAX_STARS else []
        classes += [] if playable else ["locked"]
        btn = Gtk.Button(label=str(i + 1), css_classes=classes, sensitive=playable)
        state = f"{stars} of {MAX_STARS} stars" if stars else "not played"
        btn.set_tooltip_text(f"{m['title']}: {state}" + ("" if playable else " (needs your dotfiles keys)"))
        btn.connect("clicked", lambda *_: self._start(tool, i))
        return btn

    def _stars(self, m):
        return self.state["stars"].get(f"{m['id']}:{self.mode}", 0)

    def _playable(self, tool, m):
        if tool == "typing":
            return True
        sol = base.solution_for(m, self.mode)
        return sol is not None and base.chords_for(keys.Keymap(tool, self.table[tool], self.mode), sol) is not None

    def _next_unfinished(self, tool):
        for i, m in enumerate(self._missions(tool)):
            if self._stars(m) < MAX_STARS and self._playable(tool, m):
                return i
        return 0

    def _update_total(self):
        got = total = 0
        for tool in self._tools():
            ms = self._missions(tool)
            got += sum(self._stars(m) for m in ms)
            total += len(ms) * MAX_STARS
        self.total.set_label(f"{got} / {total}")

    def _show_map(self):
        self.sim = None
        self._inhibit(False)
        self._fill_map()
        self.back.set_visible(False)
        self.title.set_label("keyquest")
        self.stack.set_visible_child_name("map")

    # ---- play ----
    def _play_page(self):
        self.goal = Gtk.Label(xalign=0, wrap=True, css_classes=["goal"])
        self.why = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        text.append(self.goal)
        text.append(self.why)
        self.next_row = Gtk.Box(spacing=10, margin_top=8, css_classes=["next"])
        text.append(self.next_row)

        self.meter = Gtk.LevelBar(min_value=0, max_value=1, width_request=160)
        for name in ("low", "high", "full"):  # theme offsets colour the bar yellow below par
            self.meter.remove_offset_value(name)
        self.meter_label = Gtk.Label(css_classes=["numeric", "meter-label"])
        self.meter_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        self.meter_box.append(self.meter)
        self.meter_box.append(self.meter_label)
        self.live_stars = Gtk.Box(valign=Gtk.Align.CENTER, tooltip_text="Stars still possible on this level")
        self.guide = Gtk.ToggleButton(label="Guide", valign=Gtk.Align.CENTER, active=self.state["guide"],
                                      tooltip_text="Show the next key and finger as you play. Caps the level at 2 stars")
        self.guide.connect("toggled", self._on_guide)
        self.hint_btn = Gtk.Button(label="Hint (F7)", valign=Gtk.Align.CENTER)
        self.hint_btn.connect("clicked", lambda *_: self._hint())
        restart = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Restart level (Shift+F7)",
                             valign=Gtk.Align.CENTER)
        restart.connect("clicked", lambda *_: self._start(self.tool, self.index))
        hud = Gtk.Box(spacing=16)
        for w in (text, self.live_stars, self.meter_box, self.guide, self.hint_btn, restart):
            hud.append(w)

        self.stage = TermStage()
        self.result = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER,
                              valign=Gtk.Align.CENTER, css_classes=["result"], visible=False)
        self.which = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, column_spacing=24,
                                 row_spacing=4, halign=Gtk.Align.START, valign=Gtk.Align.END, margin_start=12,
                                 margin_bottom=12, css_classes=["which"], visible=False)
        overlay = Gtk.Overlay(child=self.stage)
        overlay.add_overlay(self.which)
        overlay.add_overlay(self.result)

        self.feed = Gtk.Box(spacing=8, hexpand=True)
        self.feedback = Gtk.Label(xalign=1, ellipsize=3, css_classes=["dim-label"])
        under = Gtk.Box(spacing=12)
        under.append(self.feed)
        under.append(self.feedback)

        self.cheat = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, column_spacing=24,
                                 row_spacing=6, visible=False)
        self.keys_note = Gtk.Label(xalign=0, css_classes=["dim-label"],
                                   label="F7 hint  ·  Shift+F7 restart  ·  Ctrl+F7 all tools")

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12, margin_bottom=12,
                      margin_start=16, margin_end=16)
        for w in (hud, overlay, under, self.cheat, self.keys_note):
            col.append(w)
        return col

    def _start(self, tool, index):
        m = self._missions(tool)[index]
        if not self._playable(tool, m):
            return
        self.tool, self.index, self.mission = tool, index, m
        typing = tool == "typing"
        if typing:
            self.km, self.sim, self.par = None, TypingTest(m), []
        else:
            self.km = keys.Keymap(tool, self.table[tool], self.mode)
            self.sim = sims.sim_class(tool)(self.km, m.get("start"))
            self.par = base.chords_for(self.km, base.solution_for(m, self.mode))
        self.pressed, self.hints, self.done, self.used, self.guided = [], 0, False, set(), False

        count = len(self._missions(tool))
        self.title.set_label(f"{LABELS[tool]}  ·  level {index + 1} of {count}  ·  {m['title']}")
        self.back.set_visible(True)
        self.goal.set_label(m["goal"])
        self.why.set_label(m.get("why", ""))
        for w in (self.meter_box, self.hint_btn, self.feed, self.live_stars, self.guide, self.next_row):
            w.set_visible(not typing)
        self.keys_note.set_label("Esc restarts  ·  Ctrl+F7 all tools" if typing else
                                 "F7 hint  ·  Shift+F7 restart  ·  Ctrl+F7 all tools")
        self.result.set_visible(False)
        self.which.set_visible(False)
        self.cheat.set_visible(False)
        self.cheat.remove_all()
        self.hint_btn.set_label("Hint (F7)")
        self.hint_btn.set_sensitive(True)
        self.feedback.set_label("")
        self.stage.show(self.sim.render)
        self._refresh()
        self.stack.set_visible_child_name("play")
        self.stage.grab_focus()
        self._inhibit(True)  # grab_focus on an already focused stage emits no focus-enter

    def _on_key(self, ctrl, keyval, keycode, state):
        if self.stack.get_visible_child_name() != "play" or self.sim is None:
            return False
        mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK |
                        Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK)
        game = GAME_KEYS.get((keyval, int(mods)))
        if game:
            {"hint": self._hint, "restart": lambda: self._start(self.tool, self.index), "map": self._show_map}[game]()
            return True
        if self.done:
            return self._result_key(keyval, mods)
        if not self.stage.has_focus():
            return False
        typing = self.tool == "typing"
        if typing and keyval == Gdk.KEY_Escape:
            self._start(self.tool, self.index)
            return True
        c = event_chord(ctrl, keyval, keycode, state, caps=typing)
        if c is None:
            return False

        kind, detail = self.sim.press(c)
        self.pressed.append((c, kind))
        if kind == "action":
            self.used.add(detail)
        msg = self.sim.toast
        if kind == "action" and not msg:
            msg = self.km.table[detail]["desc"]
        self.feedback.set_label(msg or "")
        self._show_which(detail if kind == "pending" else None)
        self._refresh()
        if base.check(self.sim, self.mission.get("check", {"finished": True})):
            self._finish()
        return True

    def _tick(self):
        """Typing clock: redraw the countdown and end timed levels."""
        if self.tool == "typing" and self.sim is not None and not self.done:
            self.sim.tick()
            self.stage.queue_draw()
            if self.sim.facts()["finished"]:
                self._finish()
        return GLib.SOURCE_CONTINUE

    def _result_key(self, keyval, mods):
        """On the result card: Enter goes on, R retries, Escape returns to the map. Plain keys only."""
        if mods or time.monotonic() - self.done_at < RESULT_GUARD:
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._next()
        elif keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self._start(self.tool, self.index)
        elif keyval == Gdk.KEY_Escape:
            self._show_map()
        return True

    def _show_which(self, seq):
        """While a key sequence is half typed (yazi g, tmux prefix), list what can follow, like the real tools."""
        self.which.remove_all()
        if seq is None:
            self.which.set_visible(False)
            return
        prefix_armed = getattr(self.sim, "armed", False)  # tmux: the prefix itself is not a keymap sequence
        ctxs = ("prefix",) if prefix_armed else self.sim.contexts()
        rows = {}
        for a, v in self.km.table.items():
            if keys.scope(self.tool, a) not in ctxs:
                continue
            for k in v[self.mode]:
                if prefix_armed and " " not in k:
                    rows.setdefault(k, v["desc"])
                elif not prefix_armed and k.startswith(seq + " "):
                    rows.setdefault(k[len(seq) + 1:], v["desc"])
        for k, desc in sorted(rows.items())[:NEXT_KEYS]:
            row = Gtk.Box(spacing=8)
            row.append(keycaps(k))
            row.append(Gtk.Label(label=desc, xalign=0, css_classes=["dim-label"], ellipsize=3, max_width_chars=28))
            self.which.append(row)
        self.which.set_visible(bool(rows))

    def _refresh(self):
        self.stage.queue_draw()
        if self.tool == "typing":
            return
        n, par = len(self.pressed), len(self.par)
        self.meter.set_max_value(max(par, n, 1))
        self.meter.set_value(n)
        if n > par:
            self.meter.add_css_class("over")
        else:
            self.meter.remove_css_class("over")
        self.meter_label.set_label(f"{n} of {par} keys" + ("  ·  over par" if n > par else ""))
        self._refresh_next()
        clear(self.live_stars)
        self.live_stars.append(star_row(stars_for(max(n, par), par, self._hints_used()), 30))

        clear(self.feed)
        recent = self.pressed[-FEED:]
        for i, (c, kind) in enumerate(recent):
            extra = ["dead"] if kind == "unbound" else ["fresh"] if i == len(recent) - 1 else []
            self.feed.append(keycaps(c, extra))

    def _hints_used(self):
        """F7 presses, with a guided run counting as one."""
        return max(self.hints, 1) if self.guided else self.hints

    def _refresh_next(self):
        """Guide: the next par key and its fingers, while the presses so far follow par."""
        clear(self.next_row)
        if not self.guide.get_active() or self.done:
            self.next_row.set_visible(False)
            return
        self.next_row.set_visible(True)
        n = len(self.pressed)
        self.next_row.append(Gtk.Label(label="Next", css_classes=["heading"], valign=Gtk.Align.START, margin_top=4))
        if [c for c, _ in self.pressed] != self.par[:n]:
            self.next_row.append(Gtk.Label(label="Off the par route. Shift+F7 restarts the level.",
                                           css_classes=["dim-label"], valign=Gtk.Align.START, margin_top=4))
            return
        if n < len(self.par):
            self.guided = True
            self.next_row.append(keycaps(self.par[n], hands=True))
            desc = self._par_desc(n)
            if desc:
                self.next_row.append(Gtk.Label(label=desc, css_classes=["dim-label"], valign=Gtk.Align.START,
                                               margin_top=4))

    def _par_desc(self, n):
        """What the next par key does, when one taught action owns it."""
        for a in self.mission.get("teaches", []):
            if a in self.km.table and self.par[n] in self.km.keys(a):
                return self.km.table[a]["desc"]
        return ""

    def _on_guide(self, button):
        self.state["guide"] = button.get_active()
        save_state(self.state)
        if self.stack.get_visible_child_name() == "play" and self.sim is not None and self.tool != "typing":
            self._refresh()
        self.stage.grab_focus()

    def _finish(self):
        m = self.mission
        self.done, self.done_at = True, time.monotonic()
        self.which.set_visible(False)
        key = f"{m['id']}:{self.mode}"
        if self.tool == "typing":
            wpm, acc = self.sim.wpm(), self.sim.accuracy()
            stars = typing_stars(wpm, acc)
            best = max(wpm, self.state["wpm"].get(m["id"], 0))
            self.state["wpm"][m["id"]] = best
        else:
            n, par = len(self.pressed), len(self.par)
            stars = stars_for(n, par, self._hints_used())
            self.state["best"][key] = min(n, self.state["best"].get(key, n))
            # Leitner: only actions this run used, and that have a key in this mode, earn credit or lose it.
            clean = self._hints_used() == 0 and n <= par * 1.5
            for a in m.get("teaches", []):
                if a not in self.used or a not in self.km.table or not self.km.keys(a):
                    continue
                k = f"{self.tool}:{a}"
                self.state["box"][k] = min(MAX_BOX, self.state["box"].get(k, 0) + 1) if clean else 1
        self.state["stars"][key] = max(stars, self.state["stars"].get(key, 0))
        saved = save_state(self.state)
        self._update_total()
        self._inhibit(False)
        if self.tool == "typing":
            self._show_typing_result(stars, best)
        else:
            self._show_result(len(self.pressed), len(self.par), stars)
        if not saved:
            self.feedback.set_label(f"Progress could not be saved to {STATE_FILE}")

    def _card(self, title, stars, lines):
        clear(self.result)
        self.result.append(Gtk.Label(label=title, css_classes=["result-title"]))
        row = star_row(stars, 40)
        row.set_halign(Gtk.Align.CENTER)
        self.result.append(row)
        for line in lines:
            self.result.append(Gtk.Label(label=line, css_classes=["dim-label"]))

    def _card_buttons(self):
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=8)
        retry = Gtk.Button(label="Retry (R)")
        retry.connect("clicked", lambda *_: self._start(self.tool, self.index))
        nxt = Gtk.Button(label="Next level (Enter)", css_classes=["suggested-action"])
        nxt.connect("clicked", lambda *_: self._next())
        buttons.append(retry)
        buttons.append(nxt)
        self.result.append(buttons)
        self.result.set_visible(True)

    def _show_result(self, n, par, stars):
        title = {3: "Perfect", 2: "Done", 1: "Done, the long way"}[stars]
        over = n - par
        self._card(title, stars, [f"{n} keys, par {par}" + (f", {over} over" if over > 0 else "")])
        if stars < MAX_STARS:
            self.result.append(Gtk.Label(label="Par was", css_classes=["dim-label"], margin_top=6))
            seq = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=10, column_spacing=6,
                              row_spacing=6, halign=Gtk.Align.CENTER)
            for c in self.par:
                seq.append(keycaps(c))
            self.result.append(seq)
        self._card_buttons()

    def _show_typing_result(self, stars, best):
        s = self.sim
        self._card(f"{s.wpm()} wpm", stars, [f"{s.accuracy()}% accuracy  ·  raw {s.raw()} wpm  ·  best {best} wpm",
                                             "3 stars: 60 wpm at 95% accuracy  ·  2 stars: 40 wpm at 90%"])
        self._card_buttons()

    def _next(self):
        """Next playable level of this tool, then the next tool's first, then the map."""
        order = self._tools()
        tool, i = self.tool, self.index + 1
        while tool is not None:
            missions = self._missions(tool)
            for j in range(i, len(missions)):
                if self._playable(tool, missions[j]):
                    self._start(tool, j)
                    return
            k = order.index(tool) + 1
            tool, i = (order[k], 0) if k < len(order) else (None, 0)
        self._show_map()

    def _hint(self):
        """First press: the keys this level teaches. Second: the whole par sequence."""
        if self.mission is None or self.done or self.tool == "typing":
            return
        self.hints += 1
        if self.hints == 1:
            for a in self.mission.get("teaches", []):
                if a not in self.km.table:
                    continue
                row = Gtk.Box(spacing=10)
                ks = self.sim.hint_keys(a)
                row.append(keycaps(ks[0], hands=True) if ks else
                           Gtk.Label(label="not bound in stock keys", css_classes=["dim-label"]))
                desc = self.km.table[a]["desc"]
                if self.mode == "mine" and self.km.changed(a):
                    desc += "  (your binding)"
                row.append(Gtk.Label(label=desc, xalign=0, css_classes=["dim-label"]))
                self.cheat.append(row)
            self.hint_btn.set_label("Show par (F7)")
        else:
            row = Gtk.Box(spacing=6)
            row.append(Gtk.Label(label="Par", css_classes=["heading"]))
            for c in self.par:
                row.append(keycaps(c, hands=True))
            self.cheat.append(row)
            self.hint_btn.set_sensitive(False)
        self.cheat.set_visible(True)
        self.stage.grab_focus()

    def _practise_weakest(self):
        """Level whose taught actions sit in the lowest Leitner boxes; unplayed counts as 0."""
        best, best_score = None, None
        for tool in self._tools():
            if tool == "typing":
                continue
            for i, m in enumerate(self._missions(tool)):
                if not self._playable(tool, m):
                    continue
                boxes = [self.state["box"].get(f"{tool}:{a}", 0) for a in m.get("teaches", [])] or [0]
                score = sum(boxes) / len(boxes)
                if best_score is None or score < best_score:
                    best, best_score = (tool, i), score
        if best:
            self._start(*best)

    def _on_mode(self, button):
        self.mode = "mine" if button.get_active() else "stock"
        if self.stack.get_visible_child_name() == "play" and self.mission and self._playable(self.tool, self.mission):
            self._start(self.tool, self.index)
            return
        self._show_map()

    def _inhibit(self, on):
        surface = self.get_surface()
        if surface is None:
            return
        if on and not self.done and self.stage.has_focus():
            surface.inhibit_system_shortcuts(None)
        else:
            surface.restore_system_shortcuts()
        self.stage.queue_draw()  # the stage dims with a "Click to play" note while unfocused


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        win = self.get_active_window() or Window(self)
        win.present()


def main():
    return App().run(None)
