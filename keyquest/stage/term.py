"""Character-grid stage: draws a sim's render() rows in a monospace font, coloured from the rice palette.

Every tool draws here, desktop mocks included, so one widget covers all eleven tools.
"""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from pathlib import Path  # noqa: E402

from gi.repository import Gtk, Pango, PangoCairo  # noqa: E402

FONT = "JetBrains Mono 13"
COLS, ROWS = 100, 30
PALETTE_FILE = Path.home() / ".config/rice/palette"

# Matrix palette, used when the rice palette file is missing (another machine, no rice module).
FALLBACK = {"bg": "#050a05", "card": "#0a1a0b", "surface": "#0f2a12", "select": "#14451a", "fg": "#b6ffb6",
            "fg2": "#8fdc8f", "dim2": "#4caf50", "bright_black": "#1f5c25", "accent": "#00ff41",
            "red": "#ff3b3b", "green": "#00e639", "yellow": "#c6ff00"}


def palette():
    """Roles from ~/.config/rice/palette ('role  #hex' lines), so a theme switch recolours the game."""
    roles = dict(FALLBACK)
    if not PALETTE_FILE.exists():
        return roles | TEXT
    for line in PALETTE_FILE.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].startswith("#") and not line.startswith("#"):
            roles[parts[0]] = parts[1]
    return roles | TEXT


def rgb(hexstr):
    h = hexstr.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


# Text stays white to grey whatever the palette: coloured text (green, pink, light red) is hard to read.
# Each clears 4.5:1 on bg, card and surface; text3 is never drawn on the select tone.
TEXT = {"text": "#e8eaed", "text2": "#b9bfc7", "text3": "#8e959e"}


def styles(p):
    """Sim style name -> (foreground, background or None, bold). Colour only for accent and state."""
    return {
        "fg": (TEXT["text"], None, False), "dim": (TEXT["text3"], None, False), "accent": (p["accent"], None, True),
        "sel": (TEXT["text"], p["select"], True), "hl": (p["yellow"], None, True), "ok": (p["green"], None, False),
        "err": (p["red"], None, False), "cursor": (p["bg"], TEXT["text"], False),
    }


# Box-drawing glyphs leave gaps when the line height exceeds the glyph, so draw them as lines.
# Each maps to the cell edges it connects: up, down, left, right.
BOX = {"─": "lr", "│": "ud", "╭": "dr", "╮": "dl", "╰": "ur", "╯": "ul", "┌": "dr", "┐": "dl", "└": "ur", "┘": "ul",
       "├": "udr", "┤": "udl", "┬": "dlr", "┴": "ulr", "┼": "udlr", "═": "lr", "║": "ud", "╔": "dr", "╗": "dl",
       "╚": "ur", "╝": "ul", "━": "lr", "┃": "ud"}


def draw_box_char(cr, ch, x, y, cw, chh):
    cx, cy = x + cw / 2, y + chh / 2
    ends = {"u": (cx, y), "d": (cx, y + chh), "l": (x, cy), "r": (x + cw, cy)}
    for d in BOX[ch]:
        cr.move_to(cx, cy)
        cr.line_to(*ends[d])
    cr.stroke()


class TermStage(Gtk.DrawingArea):
    """Character grid sized from the widget: more space gives more rows and columns, not bigger text.

    source(cols, rows) returns the rows to draw (a sim's render). mini=True: a fixed 100x30 thumbnail
    for the map, scaled down, never focused.
    """

    MIN_COLS, MAX_COLS, MIN_ROWS, MAX_ROWS = 90, 140, 28, 62

    def __init__(self, mini=False):
        super().__init__()
        self.source = None
        self.mini = mini
        self.pal = palette()
        self.grid = (COLS, ROWS)
        self.set_draw_func(self._draw)
        self.set_hexpand(True)
        if mini:
            self.set_content_width(300)
            self.set_content_height(230)
            return
        self.set_vexpand(True)
        self.set_focusable(True)
        self.set_content_width(480)
        self.set_content_height(240)

    def show(self, source):
        self.source = source
        self.queue_draw()

    def _size(self, width, height, cw, ch):
        """Grid that fills the widget, clamped to the sizes every sim is tested at.
        Past MAX_COLS the text zooms instead, so a wide window doesn't leave empty sides."""
        if self.mini:
            rows = round(COLS * cw * height / (width * ch))
            return COLS, max(self.MIN_ROWS, min(self.MAX_ROWS, rows))
        zoom = max(1.0, width / (self.MAX_COLS * cw), height / (self.MAX_ROWS * ch))
        cols = max(self.MIN_COLS, min(self.MAX_COLS, int(width / (cw * zoom))))
        rows = max(self.MIN_ROWS, min(self.MAX_ROWS, int(height / (ch * zoom))))
        return cols, rows

    def _draw(self, _area, cr, width, height):
        pal, st = self.pal, styles(self.pal)
        cr.set_source_rgb(*rgb(pal["bg"]))
        cr.paint()
        if self.source is None:
            return

        layout = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription.from_string(FONT)
        layout.set_font_description(desc)
        layout.set_text("M", -1)
        cw, ch = (v / Pango.SCALE for v in layout.get_size())

        cols, rows = self.grid = self._size(width, height, cw, ch)
        scale = min(width / (cols * cw), height / (rows * ch))
        cr.translate((width - cols * cw * scale) / 2, (height - rows * ch * scale) / 2)
        cr.scale(scale, scale)
        cr.set_line_width(1.2)

        for y, row in enumerate(self.source(cols, rows)[:rows]):
            x = 0
            for text, style in row:
                fg, bg, bold = st.get(style, st["fg"])
                n = len(text)
                if bg:
                    cr.set_source_rgb(*rgb(bg))
                    cr.rectangle(x * cw, y * ch, n * cw, ch)
                    cr.fill()
                cr.set_source_rgb(*rgb(fg))
                for i, glyph in enumerate(text):
                    if glyph in BOX:
                        draw_box_char(cr, glyph, (x + i) * cw, y * ch, cw, ch)
                plain = "".join(" " if g in BOX else g for g in text)
                if plain.strip():
                    desc.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
                    layout.set_font_description(desc)
                    layout.set_text(plain, -1)
                    cr.move_to(x * cw, y * ch)
                    PangoCairo.show_layout(cr, layout)
                x += n

        if not self.mini and not self.has_focus():
            self._click_to_play(cr, layout, desc, cols * cw, rows * ch)

    def _click_to_play(self, cr, layout, desc, w_px, h_px):
        """Unfocused: keys go elsewhere, so say so on the screen itself."""
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.rectangle(0, 0, w_px, h_px)
        cr.fill()
        desc.set_weight(Pango.Weight.BOLD)
        layout.set_font_description(desc)
        layout.set_markup("Click to play\n<span weight='normal' size='small'>Desktop shortcuts pause while you play</span>", -1)
        layout.set_alignment(Pango.Alignment.CENTER)
        w, h = (v / Pango.SCALE for v in layout.get_size())
        cr.set_source_rgb(*rgb(self.pal["text"]))
        cr.move_to((w_px - w) / 2, (h_px - h) / 2)
        PangoCairo.show_layout(cr, layout)
