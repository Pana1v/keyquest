"""Keymaps: stock defaults (defaults.json) plus overrides read from public-dotfiles.

Every binding is stored as a canonical chord string so all tools compare alike:
    "Ctrl+Shift+o", "Super+h", "A" (shifted letter), "?" , "g w" (sequence), "Ctrl+b %".
Rules:
    - Modifier order Ctrl, Alt, Shift, Super.
    - With Ctrl/Alt/Super held, Shift is explicit and the key is unshifted (Ctrl+Shift+Super+1).
    - A shifted symbol under them is its base key plus Shift (Alt+Shift+\\ , not Alt+|), US layout.
    - Without them, a printable key is the character it types ('A', '?', '%'), no Shift.
    - Named keys use GDK names (Return, Escape, Tab, Left, Page_Down, F1, space).
"""
import ast
import configparser
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

import yaml

HERE = Path(__file__).parent
ORDER = ("Ctrl", "Alt", "Shift", "Super")
STRONG = {"Ctrl", "Alt", "Super"}

# Every spelling of a modifier across the 11 tools' config formats.
MOD_NAMES = {
    "ctrl": "Ctrl", "control": "Ctrl", "primary": "Ctrl", "c": "Ctrl", "mod": "Ctrl",
    "alt": "Alt", "mod1": "Alt", "a": "Alt", "m": "Alt", "meta": "Alt",
    "shift": "Shift", "s": "Shift",
    "super": "Super", "d": "Super", "win": "Super", "cmd": "Super",
}

# Key spellings -> GDK name, or the character for printable symbols.
KEY_NAMES = {
    "enter": "Return", "return": "Return", "cr": "Return", "esc": "Escape", "escape": "Escape",
    "tab": "Tab", "backtab": "Shift+Tab", "iso_left_tab": "Shift+Tab", "space": "space", " ": "space",
    "backspace": "BackSpace", "bspace": "BackSpace", "delete": "Delete", "del": "Delete", "dc": "Delete",
    "insert": "Insert", "ic": "Insert", "home": "Home", "end": "End",
    "pageup": "Page_Up", "page_up": "Page_Up", "pgup": "Page_Up", "ppage": "Page_Up", "prior": "Page_Up",
    "pagedown": "Page_Down", "page_down": "Page_Down", "pgdn": "Page_Down", "pgdown": "Page_Down", "npage": "Page_Down",
    "next": "Page_Down", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "slash": "/", "backslash": "\\", "comma": ",", "period": ".", "plus": "+", "minus": "-",
    "equal": "=", "question": "?", "grave": "`", "bracketleft": "[", "bracketright": "]",
    "semicolon": ";", "apostrophe": "'", "lt": "<", "gt": ">", "less": "<", "greater": ">",
    "exclam": "!", "at": "@", "numbersign": "#", "dollar": "$", "percent": "%",
    "asciicircum": "^", "ampersand": "&", "asterisk": "*", "parenleft": "(", "parenright": ")",
    "underscore": "_", "colon": ":", "quotedbl": '"', "bar": "|", "asciitilde": "~",
    "arrowleft": "Left", "arrowright": "Right", "arrowup": "Up", "arrowdown": "Down",
    "braceleft": "{", "braceright": "}", "print": "Print", "kp_enter": "KP_Enter",
}

# US layout: shifted symbol -> the key that types it unshifted.
SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
           "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'", "<": ",", ">": ".", "?": "/", "~": "`"}


def chord(mods, key):
    """Canonical string for one keypress."""
    mods = set(mods)
    named = KEY_NAMES.get(key.lower(), key) if len(key) > 1 or key == " " else key
    if "+" in named and len(named) > 1:  # backtab style aliases carry a modifier
        extra, named = named.rsplit("+", 1)
        mods |= set(extra.split("+"))
    key = named
    if re.fullmatch(r"F\d+|f\d+", key):
        key = key.upper()
    if len(key) == 1 and key.isalpha():
        if key.isupper():
            mods.add("Shift")
        key = key.lower()
    if mods & STRONG and key in SHIFTED:
        key = SHIFTED[key]
        mods.add("Shift")
    if not mods & STRONG and len(key) == 1:
        if key.isalpha() and "Shift" in mods:
            key = key.upper()
        mods.discard("Shift")
    return "+".join([m for m in ORDER if m in mods] + [key])


def pretty(c):
    """Display form: 'Ctrl+Shift+o' -> 'Ctrl+Shift+O', 'space' -> 'Space'."""
    out = []
    for step in c.split(" "):
        *mods, key = step.rsplit("+", 1) if step != "+" else ["+"]
        if mods and len(key) == 1:
            key = key.upper()
        key = {"space": "Space", "Return": "Enter", "Escape": "Esc"}.get(key, key)
        out.append("+".join(mods + [key]))
    return " ".join(out)


# ---- Notation parsers. Each returns a list of canonical chords (alternatives). ----

def gtk(accel):
    """'<Shift><Control>o' (GTK, dconf, Terminator)."""
    if not accel:
        return None
    mods = {MOD_NAMES[m.lower()] for m in re.findall(r"<(\w+)>", accel)}
    return chord(mods, re.sub(r"<\w+>", "", accel))


def angle(step):
    """yazi / lazygit / Vim-ish: '<C-a>', '<s-down>', 'A', '<Enter>'."""
    if len(step) > 2 and step[0] == "<" and step[-1] == ">":
        parts = step[1:-1].split("-")
        if len(parts) > 1 and parts[-1] == "":  # '<C-->' is Ctrl+minus
            parts = parts[:-2] + ["-"]
        return chord({MOD_NAMES[p.lower()] for p in parts[:-1]}, parts[-1])
    return chord(set(), step)


def plus(spec):
    """rofi / VS Code / fresh: 'Control+V', 'ctrl+shift+o', 'ctrl+k ctrl+s'."""
    steps = []
    for step in spec.split(" "):
        *mods, key = step.split("+") if not step.endswith("++") else step[:-2].split("+") + ["+"]
        steps.append(chord({MOD_NAMES[m.lower()] for m in mods if m}, key))
    return " ".join(steps)


def tmux_key(k):
    """'C-b', 'M-Up', 'S-Left', '\\;', '"'."""
    if len(k) > 2 and k[0] == k[-1] and k[0] in "'\"":
        k = k[1:-1]
    k = k.replace("\\", "") if k.startswith("\\") else k
    mods = set()
    while len(k) > 2 and k[1] == "-" and k[0] in "CMS":
        mods.add(MOD_NAMES[k[0].lower()])
        k = k[2:]
    return chord(mods, k)


# Terminal escape sequences readline configs bind directly.
TERM_SEQS = {"\\e[A": "Up", "\\e[B": "Down", "\\e[C": "Right", "\\e[D": "Left", "\\eOA": "Up", "\\eOB": "Down",
             "\\eOC": "Right", "\\eOD": "Left", "\\e[H": "Home", "\\e[F": "End", "\\eOH": "Home", "\\eOF": "End",
             "\\e[Z": "Shift+Tab", "\\e[3~": "Delete"}


# Control codes a terminal sends for these keys: Tab is C-i, Enter C-m, Backspace C-? (DEL).
CTRL_CODES = {"i": "Tab", "m": "Return", "?": "BackSpace", "[": "Escape"}


def readline_seq(seq):
    """'\\C-a' -> Ctrl+a, '\\eb' -> Alt+b, '\\C-x\\C-e' -> sequence. None for other terminal escapes."""
    if seq in TERM_SEQS:
        return TERM_SEQS[seq]
    steps, i = [], 0
    while i < len(seq):
        if seq.startswith("\\C-", i):
            steps.append(CTRL_CODES.get(seq[i + 3]) or chord({"Ctrl"}, seq[i + 3]))
            i += 4
        elif seq.startswith("\\e", i):
            nxt = seq[i + 2:i + 3]
            if nxt in ("[", "O", "\\") or nxt == "":
                return None  # arrow / function key sequences
            if seq.startswith("\\C-", i + 2):
                steps.append(chord({"Ctrl", "Alt"}, seq[i + 5]))
                i += 6
            else:
                steps.append(chord({"Alt"}, nxt))
                i += 3
        else:
            esc = seq[i] == "\\" and i + 1 < len(seq)
            steps.append(chord(set(), seq[i + 1] if esc else seq[i]))
            i += 2 if esc else 1
    return " ".join(steps)


def gvariant_list(text):
    """dconf "['<Super>q', '<Alt>F4']" or "@as []"."""
    return ast.literal_eval(text.replace("@as ", "").strip())


# ---- Dotfile override loaders: return {tool: {action: [chords]}} ----

def find_dotfiles():
    """$DOTFILES, else the superproject keyquest is a submodule of; None (stock only) unless it has modules/."""
    path = os.environ.get("DOTFILES")
    if not path:
        try:
            path = subprocess.run(["git", "rev-parse", "--show-superproject-working-tree"],
                                  cwd=HERE, capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return None
    found = Path(path).expanduser() if path else None
    return found if found and (found / "modules").is_dir() else None


def _read(path, empty=""):
    """A dotfiles repo may carry only some modules: a missing file means no overrides."""
    return path.read_text() if path.is_file() else empty


def _ini(path):
    """dconf dump file -> {section: {key: raw}}; dconf values are not configparser-safe, so parse by hand."""
    sections, cur = {}, None
    for line in _read(path).splitlines():
        if line.startswith("[") and line.endswith("]"):
            cur = sections.setdefault(line[1:-1], {})
        elif "=" in line and cur is not None:
            k, v = line.split("=", 1)
            cur[k] = v
    return sections


def _gnome(m):
    out = {}
    wm = _ini(m / "gnome/dconf/wm.ini").get("keybindings", {})
    out.update({f"wm.{k}": [gtk(a) for a in gvariant_list(v)] for k, v in wm.items()})
    mutter = _ini(m / "gnome/dconf/mutter.ini").get("keybindings", {})
    out.update({f"mutter.{k}": [gtk(a) for a in gvariant_list(v)] for k, v in mutter.items()})
    media = _ini(m / "gnome/dconf/media-keys.ini")
    for k, v in media.get("/", {}).items():
        if k != "custom-keybindings":
            out[f"media.{k}"] = [gtk(a) for a in gvariant_list(v)]
    for sec, kv in media.items():
        if sec.startswith("custom-keybindings/") and "binding" in kv:
            name = ast.literal_eval(kv.get("name", repr(sec)))
            out[f"custom.{name}"] = [gtk(ast.literal_eval(kv["binding"]))]
    clip = _ini(m / "gnome/dconf/shell.ini").get("extensions/clip-deck", {})
    if "toggle" in clip:
        out["custom.Clipboard history (clip-deck)"] = [gtk(a) for a in gvariant_list(clip["toggle"])]
    return out


def _popshell(m):
    sec = _ini(m / "gnome/dconf/shell.ini").get("extensions/pop-shell", {})
    return {k: [gtk(a) for a in gvariant_list(v)] for k, v in sec.items() if v.lstrip("@as ").startswith("[")}


def _terminator(m):
    text = _read(m / "terminator/files/config")
    block = re.search(r"^\[keybindings\]\n(.*?)^\[", text, re.S | re.M)
    out = {}
    for line in block.group(1).splitlines() if block else []:
        if "=" in line:
            k, v = (s.strip() for s in line.split("=", 1))
            out[k] = [gtk(v.strip('"'))] if v.strip('"') else []
    return out


def _yazi(m):
    data = tomllib.loads(_read(m / "cli-tools/files/yazi/keymap.toml"))
    out, descs = {}, {}
    for b in data.get("mgr", {}).get("prepend_keymap", []):
        on = b["on"] if isinstance(b["on"], list) else [b["on"]]
        run = b["run"] if isinstance(b["run"], str) else "; ".join(b["run"])
        out.setdefault(f"mgr.{run}", []).append(" ".join(angle(s) for s in on))
        descs[f"mgr.{run}"] = b.get("desc", run)
    return out, descs


def _lazygit(m):
    cfg = yaml.load(_read(m / "cli-tools/files/lazygit.yml"), Loader=yaml.BaseLoader) or {}
    return _lazygit_flat(cfg.get("keybinding", {}))


def _lazygit_flat(kb):
    out = {}
    for ctx, binds in kb.items():
        for name, keys in binds.items():
            base = re.sub(r"-alt\d*$", "", name)
            keys = keys if isinstance(keys, list) else [keys]
            out.setdefault(f"{ctx}.{base}", []).extend(angle(k) for k in keys if k and k != "<disabled>")
    return out


def _rofi(m):
    text = _read(m / "rice/files/rofi/config.rasi")
    return {k: [plus(s) for s in v.split(",") if s] for k, v in re.findall(r"^\s*(kb-[\w-]+):\s*\"([^\"]*)\"", text, re.M)}


def _shell(m):
    out = {}
    for rc in (m / "shell/files/inputrc", m / "rice/files/readline/rice.inputrc"):
        for seq, fn in re.findall(r'^"([^"]+)":\s*([\w-]+)', _read(rc), re.M):
            c = readline_seq(seq)
            if c:
                out.setdefault(f"readline.{fn}", []).append(c)
    if "fzf --bash" in _read(m / "shell/files/bashrc"):
        out["fzf.insert a file path"] = ["Ctrl+t"]
        out["fzf.cd into a subfolder"] = ["Alt+c"]
    if "atuin init bash" in _read(m / "cli-tools/files/cli-tools.bash"):
        out["atuin.search history"] = ["Ctrl+r"]  # atuin init binds C-r; --disable-up-arrow keeps Up
    return out


def _tmux(m):
    out, descs = {}, {}
    for f in (m / "tmux/files/tmux.conf", m / "tmux/files/session-restore.conf"):
        for flags, key, cmd in re.findall(r"^\s*bind(?:-key)?((?:\s+(?:-[nr]+|-T\s+\S+))*)\s+(\S+)\s+(.+)$", _read(f), re.M):
            tbl = re.search(r"-T\s+(\S+)", flags)
            table = tbl.group(1) if tbl else "root" if "-n" in flags else "prefix"
            out.setdefault(f"{table}.{cmd.strip()}", []).append(tmux_key(key))
    if "tmux-resurrect" in _read(m / "tmux/files/session-restore.conf"):
        out["prefix.resurrect save"] = ["Ctrl+s"]
        out["prefix.resurrect restore"] = ["Ctrl+r"]
        descs = {"prefix.resurrect save": "Save the session (resurrect)",
                 "prefix.resurrect restore": "Restore the saved session (resurrect)"}
    return out, descs


def _obsidian(m):
    data = json.loads(_read(m / "obsidian/files/obsidian/hotkeys.json", "{}"))
    # Obsidian's Meta is the Super key, unlike GTK's <Meta>.
    names = {**MOD_NAMES, "meta": "Super"}
    return {cmd: [chord({names[x.lower()] for x in h["modifiers"]}, h["key"]) for h in hs]
            for cmd, hs in data.items()}


def _fresh(m):
    out = {}
    for b in json.loads(_read(m / "cli-tools/files/fresh/config.json", "{}")).get("keybindings", []):
        out.setdefault(f"{b.get('when', 'global')}.{b['action']}", []).append(
            chord({MOD_NAMES[x] for x in b.get("modifiers", [])}, b["key"]))
    return out


LOADERS = {"gnome": _gnome, "popshell": _popshell, "terminator": _terminator, "yazi": _yazi,
           "lazygit": _lazygit, "rofi": _rofi, "shell": _shell, "tmux": _tmux,
           "obsidian": _obsidian, "fresh": _fresh, "vscode": lambda m: {}}

def overrides(dotfiles):
    """({tool: {action: [chords]}}, {tool: {action: desc}}); empty when no dotfiles."""
    ovr, descs = {}, {}
    if not dotfiles or not (Path(dotfiles) / "modules").is_dir():
        return ovr, descs
    m = Path(dotfiles) / "modules"
    for tool, load in LOADERS.items():
        got = load(m)
        ovr[tool], descs[tool] = got if isinstance(got, tuple) else (got, {})
    return ovr, descs


# ---- Merge ----

# Tools whose action ids start with a key context ("mgr.", "files."). The rest share one scope.
SCOPED = {"yazi", "lazygit", "tmux", "fresh"}


def scope(tool, action):
    return action.split(".", 1)[0] if tool in SCOPED else ""

def build(dotfiles=None, defaults=None):
    """{tool: {action: {"stock": [..], "mine": [..], "desc": str}}}.

    An override replaces that action's keys. A key an override takes is removed from every
    other action of the same tool and context in "mine", like yazi prepend or Terminator rebinding.
    """
    defaults = defaults or json.loads((HERE / "defaults.json").read_text())
    ovr, descs = overrides(dotfiles)
    out = {}
    for tool, actions in defaults.items():
        t = {a: {"stock": list(v["keys"]), "mine": list(v["keys"]), "desc": v["desc"]} for a, v in actions.items()}
        for action, keys in ovr.get(tool, {}).items():
            keys = [k for k in keys if k]
            ctx = scope(tool, action)
            for other, v in t.items():
                if other != action and scope(tool, other) == ctx:
                    v["mine"] = [k for k in v["mine"] if k not in keys]
            entry = t.setdefault(action, {"stock": [], "mine": [], "desc": descs[tool].get(action, action.split(".", 1)[-1])})
            entry["mine"] = keys
        out[tool] = t
    return out


class Keymap:
    """Lookup for one tool in one mode ('mine' or 'stock')."""

    def __init__(self, tool, table, mode):
        self.tool, self.table, self.mode = tool, table, mode

    def keys(self, action):
        return self.table[action][self.mode]

    def actions_for(self, seq, ctxs=("",)):
        """Actions bound to seq, the first listed ctx first (lazygit binds Return to several)."""
        return [a for ctx in ctxs for a, v in self.table.items()
                if scope(self.tool, a) == ctx and seq in v[self.mode]]

    def is_prefix(self, seq, ctxs=("",)):
        """True when seq starts a longer bound sequence (yazi 'g', tmux prefix)."""
        return any(k.startswith(seq + " ") for a, v in self.table.items()
                   if scope(self.tool, a) in ctxs for k in v[self.mode])

    def changed(self, action):
        v = self.table[action]
        return v["stock"] != v["mine"]
