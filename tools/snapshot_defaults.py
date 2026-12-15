#!/usr/bin/env python3
"""Rebuild keyquest/defaults.json: stock keybindings read from the installed tools.

Run on the desktop after upgrading any of the tools. Needs network once for yazi's preset.
    python3 tools/snapshot_defaults.py
"""
import glob
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from keyquest import keys  # noqa: E402

POPSHELL_SCHEMAS = Path.home() / ".local/share/gnome-shell/extensions/pop-shell@system76.com/schemas"


def sh(*cmd, env=None):
    return subprocess.run(cmd, capture_output=True, text=True, check=True, env=env).stdout


def human(name):
    """'switch-to-workspace-1' / 'nextItem' / 'split_horiz' -> 'Switch to workspace 1'."""
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).replace("-", " ").replace("_", " ")
    return name[:1].upper() + name[1:].lower()


def entry(keys_, desc):
    return {"keys": [k for k in keys_ if k], "desc": desc}


def gsettings(schema, prefix, schema_dir=None):
    """Stock values: the memory backend ignores the user's dconf, so only vendor defaults remain."""
    env = dict(os.environ, GSETTINGS_BACKEND="memory")
    if schema_dir:
        env["GSETTINGS_SCHEMA_DIR"] = str(schema_dir)
    out = {}
    for line in sh("gsettings", "list-recursively", schema, env=env).splitlines():
        _, key, val = line.split(" ", 2)
        if not val.lstrip("@as ").startswith("["):
            continue
        accels = keys.gvariant_list(val)
        if accels:
            out[f"{prefix}{key}"] = entry([keys.gtk(a) for a in accels], human(key))
    return out


def gnome():
    out = {}
    for schema, prefix in [("org.gnome.desktop.wm.keybindings", "wm."), ("org.gnome.mutter.keybindings", "mutter."),
                           ("org.gnome.shell.keybindings", "shell."),
                           ("org.gnome.settings-daemon.plugins.media-keys", "media.")]:
        out.update(gsettings(schema, prefix))
    return out


def popshell():
    return gsettings("org.gnome.shell.extensions.pop-shell", "", POPSHELL_SCHEMAS)


def terminator():
    sys.path.insert(0, "/usr/lib/python3/dist-packages")
    from terminatorlib.config import DEFAULTS
    return {k: entry([keys.gtk(v)], human(k)) for k, v in DEFAULTS["keybindings"].items() if v}


def yazi():
    tag = re.search(r"Version:\s*(\S+)", sh("yazi", "--version")).group(1)
    url = f"https://raw.githubusercontent.com/sxyazi/yazi/v{tag}/yazi-config/preset/keymap-default.toml"
    data = tomllib.loads(urllib.request.urlopen(url, timeout=20).read().decode())
    out = {}
    for b in data["mgr"]["keymap"]:
        on = b["on"] if isinstance(b["on"], list) else [b["on"]]
        run = b["run"] if isinstance(b["run"], str) else "; ".join(b["run"])
        e = out.setdefault(f"mgr.{run}", entry([], b.get("desc", run)))
        e["keys"].append(" ".join(keys.angle(s) for s in on))
    return out


def lazygit():
    kb = yaml.load(sh("lazygit", "--config"), Loader=yaml.BaseLoader)["keybinding"]
    flat = keys._lazygit_flat(kb)
    return {a: entry(v, human(a.split(".", 1)[1])) for a, v in flat.items()}


def tmux():
    sock = ["tmux", "-L", "keyquest-snapshot", "-f", "/dev/null"]
    try:
        notes = dict(re.findall(r"^(\S+)\s+(.+)$", sh(*sock, "start-server", ";", "list-keys", "-N", "-T", "prefix"), re.M))
        listing = sh(*sock, "list-keys")
    finally:
        subprocess.run([*sock, "kill-server"], capture_output=True)
    out = {}
    for table, key, cmd in re.findall(r"^bind-key\s+(?:-r\s+)?-T\s+(\S+)\s+(\S+)\s+(.+)$", listing, re.M):
        if table not in ("prefix", "copy-mode"):
            continue
        cmd = cmd.strip()
        # list-keys escapes some keys (\\% \\"); the -N notes list them bare.
        desc = notes.get(key.removeprefix("\\"), human(cmd.replace("send-keys -X ", "")))
        out.setdefault(f"{table}.{cmd}", entry([], desc))["keys"].append(keys.tmux_key(key))
    return out


def shell():
    out = {}
    # readline reads ~/.inputrc even with --norc; point it at the distro file.
    listing = sh("bash", "--norc", "--noprofile", "-i", "-c", "bind -p", env=dict(os.environ, INPUTRC="/etc/inputrc"))
    for seq, fn in re.findall(r'^"(.+)":\s*([\w-]+)$', listing, re.M):
        c = keys.readline_seq(seq)
        if c and fn not in ("self-insert", "do-lowercase-version"):
            out.setdefault(f"readline.{fn}", entry([], human(fn)))["keys"].append(c)
    return out


def rofi():
    dump = sh("rofi", "-no-config", "-dump-config")  # -no-config: ignore ~/.config/rofi
    return {k: entry([keys.plus(s) for s in v.split(",") if s], human(k[3:]))
            for k, v in re.findall(r"(kb-[\w-]+):\s*\"([^\"]*)\"", dump)}


def fresh():
    ver = re.search(r"(\d+\.\d+\.\d+)", sh("fresh", "--version")).group(1)
    path = glob.glob(str(Path.home() / f".cargo/registry/src/*/fresh-editor-core-{ver}/keymaps/default.json"))[0]
    out = {}
    for b in json.loads(Path(path).read_text())["bindings"]:
        c = keys.chord({keys.MOD_NAMES[m] for m in b.get("modifiers", [])}, b["key"])
        a = f"{b.get('when', 'global')}.{b['action']}"
        out.setdefault(a, entry([], b.get("comment", human(b["action"]))))["keys"].append(c)
    return out


# No machine-readable dump exists for these two. Linux defaults, written by hand:
# check each in VS Code's Keyboard Shortcuts editor / Obsidian's Hotkeys page after edits.
VSCODE = {
    "workbench.action.quickOpen": ("ctrl+p", "Go to file"),
    "workbench.action.showCommands": ("ctrl+shift+p", "Command palette"),
    "workbench.action.gotoSymbol": ("ctrl+shift+o", "Go to symbol in file"),
    "workbench.action.showAllSymbols": ("ctrl+t", "Go to symbol in workspace"),
    "workbench.action.gotoLine": ("ctrl+g", "Go to line"),
    "workbench.action.splitEditor": ("ctrl+\\", "Split editor"),
    "workbench.action.terminal.toggleTerminal": ("ctrl+`", "Toggle terminal"),
    "workbench.action.togglePanel": ("ctrl+j", "Toggle panel"),
    "workbench.action.toggleSidebarVisibility": ("ctrl+b", "Toggle sidebar"),
    "workbench.view.explorer": ("ctrl+shift+e", "Show explorer"),
    "workbench.view.search": ("ctrl+shift+f", "Search in files"),
    "workbench.view.scm": ("ctrl+shift+g", "Show source control"),
    "workbench.action.files.save": ("ctrl+s", "Save"),
    "workbench.action.closeActiveEditor": ("ctrl+w", "Close editor"),
    "workbench.action.openGlobalKeybindings": ("ctrl+k ctrl+s", "Keyboard shortcuts"),
    "actions.find": ("ctrl+f", "Find"),
    "editor.action.startFindReplaceAction": ("ctrl+h", "Replace"),
    "editor.action.addSelectionToNextFindMatch": ("ctrl+d", "Add next match to selection"),
    "editor.action.selectHighlights": ("ctrl+shift+l", "Select all matches"),
    "editor.action.commentLine": ("ctrl+/", "Toggle line comment"),
    "editor.action.moveLinesUpAction": ("alt+up", "Move line up"),
    "editor.action.moveLinesDownAction": ("alt+down", "Move line down"),
    "editor.action.copyLinesDownAction": ("ctrl+shift+alt+down", "Copy line down"),
    "editor.action.revealDefinition": ("f12", "Go to definition"),
    "editor.action.rename": ("f2", "Rename symbol"),
    "editor.action.formatDocument": ("ctrl+shift+i", "Format document"),
    "editor.action.quickFix": ("ctrl+.", "Quick fix"),
}
OBSIDIAN = {
    "switcher:open": ("ctrl+o", "Quick switcher"),
    "command-palette:open": ("ctrl+p", "Command palette"),
    "global-search:open": ("ctrl+shift+f", "Search all notes"),
    "file-explorer:new-file": ("ctrl+n", "New note"),
    "editor:toggle-bold": ("ctrl+b", "Bold"),
    "editor:toggle-italics": ("ctrl+i", "Italic"),
    "editor:insert-link": ("ctrl+k", "Insert markdown link"),
    "editor:toggle-checklist-status": ("ctrl+l", "Toggle checkbox"),
    "markdown:toggle-preview": ("ctrl+e", "Toggle reading view"),
    "app:go-back": ("ctrl+alt+left", "Navigate back"),
    "app:go-forward": ("ctrl+alt+right", "Navigate forward"),
    "graph:open": ("ctrl+g", "Open graph view"),
    "app:open-settings": ("ctrl+,", "Settings"),
    "workspace:close": ("ctrl+w", "Close tab"),
    "editor:toggle-strikethrough": ("", "Strikethrough"),
}


def curated(table):
    return {a: entry([keys.plus(k)] if k else [], d) for a, (k, d) in table.items()}


SOURCES = {"gnome": gnome, "popshell": popshell, "terminator": terminator, "yazi": yazi, "lazygit": lazygit,
           "tmux": tmux, "shell": shell, "rofi": rofi, "fresh": fresh,
           "vscode": lambda: curated(VSCODE), "obsidian": lambda: curated(OBSIDIAN)}

if __name__ == "__main__":
    data = {tool: fn() for tool, fn in SOURCES.items()}
    for actions in data.values():
        for v in actions.values():
            v["keys"] = list(dict.fromkeys(v["keys"]))  # bind -p lists \e[A and \eOA, both Up
    (ROOT / "keyquest/defaults.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    for tool, actions in data.items():
        print(f"{tool:11} {len(actions):4} actions")
