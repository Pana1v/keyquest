#!/usr/bin/env python3
"""Render the real keyquest window to a PNG.
    python3 tools/shot.py map out.png                         the map screen
    python3 tools/shot.py yazi <mission-id> out.png [n] [mode] a level after the first n par keys
n = all plays the whole par sequence, so the result card shows. KQ_HINTS=1|2 presses Hint first.
The window shows on screen for about a second while it renders."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from keyquest import app as kq, sims  # noqa: E402
from keyquest.sims import base  # noqa: E402

args = sys.argv[1:]
if args[0] == "map":
    tool, out, rest = None, args[1], []
else:
    tool, mid, out, rest = args[0], args[1], args[2], args[3:]
n = rest[0] if rest else "0"
mode = rest[1] if len(rest) > 1 else "mine"


def capture(win):
    w, h = win.get_width(), win.get_height()
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(snap, w, h)
    win.get_renderer().render_texture(snap.to_node(), None).save_to_png(out)
    print("wrote", out, w, h)
    win.get_application().quit()


def on_activate(application):
    win = kq.Window(application)
    if win.mode != mode:
        (win.mode_mine if mode == "mine" else win.mode_stock).set_active(True)
    if tool:
        index = next(i for i, m in enumerate(win._missions(tool)) if m["id"] == mid)
        win._start(tool, index)
        for _ in range(int(os.environ.get("KQ_HINTS", "0"))):
            win._hint()
        chords = win.par if n == "all" else win.par[:int(n)]
        for c in chords:
            win.pressed.append((c, win.sim.press(c)[0]))
        win._refresh()
        if base.check(win.sim, win.mission.get("check", {"finished": True})):
            win._finish()
    win.present()
    GLib.timeout_add(1200, lambda: capture(win))


application = Gtk.Application(application_id="io.github.keyquest.shot")
application.connect("activate", on_activate)
application.run(None)
