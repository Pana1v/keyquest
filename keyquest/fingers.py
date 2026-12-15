"""Touch-typing hand and finger for each key of a chord, US QWERTY.

    step_fingers("Ctrl+Shift+o") -> ["L pinky", "L pinky", "R ring"]
    step_fingers("G")            -> ["L index, R Shift"]     (Shift is implied by the capital)

Modifiers go to the hand opposite the main key, so one hand never stretches for both.
"""
from . import keys

COLUMNS = {
    ("L", "pinky"): "`1qaz", ("L", "ring"): "2wsx", ("L", "middle"): "3edc", ("L", "index"): "45rtfgvb",
    ("R", "index"): "67yuhjnm", ("R", "middle"): "8ik,", ("R", "ring"): "9ol.", ("R", "pinky"): "0-=p[]\\;'/",
}
NAMED = {
    "Escape": ("L", "pinky"), "Tab": ("L", "pinky"),
    "BackSpace": ("R", "pinky"), "Return": ("R", "pinky"), "KP_Enter": ("R", "pinky"),
    "space": ("", "thumb"),
    "Left": ("R", "index"), "Up": ("R", "middle"), "Down": ("R", "middle"), "Right": ("R", "ring"),
    "Insert": ("R", "index"), "Delete": ("R", "index"), "Home": ("R", "middle"), "End": ("R", "middle"),
    "Page_Up": ("R", "ring"), "Page_Down": ("R", "ring"),
    # F-row over the number row: F1 sits above 2, so F1-F5 left, F6-F12 right.
    "F1": ("L", "pinky"), "F2": ("L", "ring"), "F3": ("L", "middle"), "F4": ("L", "index"), "F5": ("L", "index"),
    "F6": ("R", "index"), "F7": ("R", "index"), "F8": ("R", "middle"), "F9": ("R", "ring"),
    "F10": ("R", "pinky"), "F11": ("R", "pinky"), "F12": ("R", "pinky"),
}
FINGER = {ch: hf for hf, chars in COLUMNS.items() for ch in chars}
OTHER = {"L": "R", "R": "L", "": "L"}  # a thumb key leaves the left hand free for modifiers


def key_finger(key):
    """(hand, finger, shifted) for a canonical key name; hand '' is either thumb, None if unknown."""
    if key in NAMED:
        return (*NAMED[key], False)
    if len(key) != 1:
        return None
    shifted = key.isupper() or key in keys.SHIFTED
    base = keys.SHIFTED.get(key, key.lower())
    if base not in FINGER:
        return None
    return (*FINGER[base], shifted)


def step_fingers(step):
    """One keypress -> a caption per part, in keycap order: modifiers, then the key."""
    *mods, key = step.rsplit("+", 1) if step != "+" else ["+"]
    mods = mods[0].split("+") if mods else []
    found = key_finger(key)
    if found is None:
        return [""] * (len(mods) + 1)

    hand, finger, shifted = found
    free = OTHER[hand]
    mod_finger = {"Ctrl": "pinky", "Shift": "pinky", "Alt": "thumb", "Super": "thumb"}
    out = [f"{free} {mod_finger[m]}" for m in mods]
    main = f"{hand} {finger}".strip()
    out.append(f"{main}, {free} Shift" if shifted else main)
    return out

