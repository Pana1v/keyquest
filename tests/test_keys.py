"""Keymap parsing and merge, against a fixture dotfiles tree with one small file per format."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from keyquest import keys

LIVE = Path(os.environ["DOTFILES"]) if os.environ.get("DOTFILES") else None

FILES = {
    "terminator/files/config": "[global_config]\n[keybindings]\n  go_left = <Alt>h\n  layout_launcher = \n[profiles]\n",
    "cli-tools/files/yazi/keymap.toml": '''
[[mgr.prepend_keymap]]
on   = "l"
run  = "plugin smart-enter"
desc = "Enter the folder, or open the file"

[[mgr.prepend_keymap]]
on   = [ "g", "p" ]
run  = "plugin toggle-pane max-preview"
desc = "Maximize or restore the preview"

[[mgr.prepend_keymap]]
on   = "<C-->"
run  = "plugin zoom out"
''',
    "cli-tools/files/lazygit.yml": "keybinding:\n  universal:\n    quit: q\n    quit-alt1: <c-c>\n",
    "gnome/dconf/wm.ini": "[keybindings]\nclose=['<Super>q', '<Alt>F4']\nmaximize=@as []\n",
    "gnome/dconf/media-keys.ini": (
        "[/]\ncustom-keybindings=['/x/custom-keybindings/rofi/']\nemail=['<Super>e']\n\n"
        "[custom-keybindings/rofi]\nbinding='<Control><Alt>space'\ncommand='rofi'\nname='Rofi launcher'\n"),
    "gnome/dconf/shell.ini": ("[extensions/pop-shell]\ntile-enter=['<Super>Return']\n\n"
                              "[extensions/clip-deck]\ntoggle=['<Super>v']\n"),
    "rice/files/rofi/config.rasi": 'configuration {\n    kb-mode-next: "Tab,Control+Tab,Alt+l";\n}\n',
    "shell/files/inputrc": '"\\C-a": beginning-of-line\n"\\eb": backward-word\n"\\e!": my-fn\n',
    "shell/files/bashrc": 'eval "$(fzf --bash)"\n',
    "cli-tools/files/cli-tools.bash": 'eval "$(atuin init bash)"\n',
    "tmux/files/tmux.conf": ("bind -n M-Left select-pane -L\nbind -T copy-mode-vi v send -X begin-selection\n"
                             "bind -r H resize-pane -L 5\nbind C-a send-prefix\n"),
    "tmux/files/session-restore.conf": "set -g @plugin 'tmux-plugins/tmux-resurrect'\n",
    "obsidian/files/obsidian/hotkeys.json": json.dumps({
        "editor:focus-left": [{"modifiers": ["Mod"], "key": "ArrowLeft"}],
        "app:open-vault": [{"modifiers": ["Meta"], "key": "Enter"}]}),
    "cli-tools/files/fresh/config.json": json.dumps({"keybindings": [
        {"when": "normal", "action": "split", "modifiers": ["alt"], "key": "|"}]}),
}


def write_tree(root, files=FILES):
    for rel, text in files.items():
        p = Path(root, "modules", rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def asserts_terminator(test, ovr):
    test.assertEqual(ovr["terminator"]["go_left"], ["Alt+h"])


class ChordTest(unittest.TestCase):
    def test_notations_agree(self):
        self.assertEqual(keys.gtk("<Shift><Control>o"), "Ctrl+Shift+o")
        self.assertEqual(keys.gtk("<Primary><Shift><Super>1"), "Ctrl+Shift+Super+1")
        self.assertEqual(keys.angle("<C-a>"), "Ctrl+a")
        self.assertEqual(keys.angle("A"), "A")
        self.assertEqual(keys.angle("<S-Tab>"), "Shift+Tab")
        self.assertEqual(keys.angle("<Space>"), "space")
        self.assertEqual(keys.plus("Control+V"), "Ctrl+Shift+v")
        self.assertEqual(keys.plus("ctrl+k ctrl+s"), "Ctrl+k Ctrl+s")
        self.assertEqual(keys.tmux_key("C-b"), "Ctrl+b")
        self.assertEqual(keys.readline_seq("\\eb"), "Alt+b")
        self.assertEqual(keys.readline_seq("\\C-x\\C-e"), "Ctrl+x Ctrl+e")
        self.assertEqual(keys.readline_seq("\\e[A"), "Up")
        # Esc followed by another escape (Alt+arrow, Alt+Esc, Alt+\) is terminal-specific: skip, never garbage.
        self.assertIsNone(keys.readline_seq("\\e\\e[D"))
        self.assertIsNone(keys.readline_seq("\\e\\e"))
        self.assertIsNone(keys.readline_seq("\\e\\\\"))
        # Terminals send Tab, Enter and Backspace as these control codes.
        self.assertEqual(keys.readline_seq("\\C-i"), "Tab")
        self.assertEqual(keys.readline_seq("\\C-m"), "Return")
        self.assertEqual(keys.readline_seq("\\C-?"), "BackSpace")
        self.assertEqual(keys.chord({"Shift"}, "?"), "?")
        self.assertEqual(keys.pretty("Ctrl+Shift+o"), "Ctrl+Shift+O")

    def test_shifted_symbol_with_strong_modifier(self):
        # The app sends the unshifted key plus Shift, so config chords must match that form.
        self.assertEqual(keys.chord({"Alt"}, "|"), "Alt+Shift+\\")
        self.assertEqual(keys.chord({"Ctrl"}, "+"), "Ctrl+Shift+=")
        self.assertEqual(keys.chord({"Alt"}, "?"), "Alt+Shift+/")
        self.assertEqual(keys.readline_seq("\\e!"), "Alt+Shift+1")
        self.assertEqual(keys.readline_seq("\\C-_"), "Ctrl+Shift+-")
        self.assertEqual(keys.angle("<C-->"), "Ctrl+-")
        self.assertEqual(keys.chord(set(), "?"), "?")

    def test_tmux_quoted_keys(self):
        self.assertEqual(keys.tmux_key('"M-}"'), "Alt+Shift+]")
        self.assertEqual(keys.tmux_key('"%"'), "%")
        self.assertEqual(keys.tmux_key("'\"'"), '"')
        self.assertEqual(keys.tmux_key('"'), '"')

    def test_web_key_names(self):
        self.assertEqual(keys.chord({"Ctrl"}, "ArrowLeft"), "Ctrl+Left")
        self.assertEqual(keys.chord({"Ctrl"}, "Enter"), "Ctrl+Return")

    def test_stock_chords_are_pressable(self):
        stock = json.loads((keys.HERE / "defaults.json").read_text())
        for tool, actions in stock.items():
            for action, v in actions.items():
                for c in v["keys"]:
                    for step in c.split(" "):
                        with self.subTest(tool=tool, action=action, chord=step):
                            self.assertFalse(len(step) > 1 and step[0] in "'\"" and step[-1] == step[0], "literal quote")
                            *mods, key = step.rsplit("+", 1) if len(step) > 1 else [step]
                            strong = set(mods[0].split("+")) & keys.STRONG if mods else set()
                            self.assertFalse(strong and key in keys.SHIFTED, "shifted symbol with strong modifier")


class FixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        write_tree(cls.tmp.name)
        cls.ovr, cls.descs = keys.overrides(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_terminator(self):
        asserts_terminator(self, self.ovr)
        self.assertEqual(self.ovr["terminator"]["layout_launcher"], [])

    def test_yazi(self):
        y = self.ovr["yazi"]
        self.assertEqual(y["mgr.plugin smart-enter"], ["l"])
        self.assertEqual(y["mgr.plugin toggle-pane max-preview"], ["g p"])
        self.assertEqual(y["mgr.plugin zoom out"], ["Ctrl+-"])
        self.assertEqual(self.descs["yazi"]["mgr.plugin smart-enter"], "Enter the folder, or open the file")

    def test_lazygit(self):
        self.assertEqual(self.ovr["lazygit"]["universal.quit"], ["q", "Ctrl+c"])

    def test_gnome(self):
        g = self.ovr["gnome"]
        self.assertEqual(g["wm.close"], ["Super+q", "Alt+F4"])
        self.assertEqual(g["wm.maximize"], [])
        self.assertEqual(g["media.email"], ["Super+e"])
        self.assertEqual(g["custom.Rofi launcher"], ["Ctrl+Alt+space"])
        self.assertEqual(g["custom.Clipboard history (clip-deck)"], ["Super+v"])
        self.assertEqual(self.ovr["popshell"]["tile-enter"], ["Super+Return"])

    def test_rofi(self):
        self.assertEqual(self.ovr["rofi"]["kb-mode-next"], ["Tab", "Ctrl+Tab", "Alt+l"])

    def test_shell(self):
        s = self.ovr["shell"]
        self.assertEqual(s["readline.beginning-of-line"], ["Ctrl+a"])
        self.assertEqual(s["readline.backward-word"], ["Alt+b"])
        self.assertEqual(s["readline.my-fn"], ["Alt+Shift+1"])
        self.assertEqual(s["fzf.cd into a subfolder"], ["Alt+c"])
        self.assertEqual(s["atuin.search history"], ["Ctrl+r"])

    def test_tmux(self):
        t = self.ovr["tmux"]
        self.assertEqual(t["root.select-pane -L"], ["Alt+Left"])
        self.assertEqual(t["copy-mode-vi.send -X begin-selection"], ["v"])
        self.assertEqual(t["prefix.resize-pane -L 5"], ["H"])
        self.assertEqual(t["prefix.send-prefix"], ["Ctrl+a"])
        self.assertEqual(t["prefix.resurrect save"], ["Ctrl+s"])
        self.assertIn("resurrect", self.descs["tmux"]["prefix.resurrect save"])

    def test_obsidian(self):
        o = self.ovr["obsidian"]
        self.assertEqual(o["editor:focus-left"], ["Ctrl+Left"])
        self.assertEqual(o["app:open-vault"], ["Super+Return"])

    def test_fresh(self):
        self.assertEqual(self.ovr["fresh"]["normal.split"], ["Alt+Shift+\\"])

    def test_dotfile_only_desc(self):
        defaults = {"gnome": {}, "yazi": {}}
        t = keys.build(self.tmp.name, defaults)
        self.assertEqual(t["gnome"]["custom.Rofi launcher"]["desc"], "Rofi launcher")
        self.assertEqual(t["yazi"]["mgr.plugin smart-enter"]["desc"], "Enter the folder, or open the file")

    def test_merge_follows_one_key_change(self):
        defaults = {"terminator": {"go_left": {"keys": ["Alt+Left"], "desc": "Go left"},
                                   "go_right": {"keys": ["Alt+Right"], "desc": "Go right"}}}
        t = keys.build(self.tmp.name, defaults)
        self.assertEqual(t["terminator"]["go_left"]["mine"], ["Alt+h"])
        self.assertEqual(t["terminator"]["go_left"]["stock"], ["Alt+Left"])
        self.assertEqual(t["terminator"]["go_right"]["mine"], ["Alt+Right"])

    def test_taken_key_leaves_other_action(self):
        defaults = {"terminator": {"other": {"keys": ["Alt+h"], "desc": "Other"}}}
        t = keys.build(self.tmp.name, defaults)
        self.assertEqual(t["terminator"]["other"]["mine"], [])

    def test_mutation_is_caught(self):
        # A broken loader must fail the terminator check, or that check proves nothing.
        with mock.patch.dict(keys.LOADERS, {"terminator": lambda m: {}}):
            ovr, _ = keys.overrides(self.tmp.name)
        with self.assertRaises((AssertionError, KeyError)):
            asserts_terminator(self, ovr)


class MissingTest(unittest.TestCase):
    def test_partial_tree(self):
        with tempfile.TemporaryDirectory() as d:
            write_tree(d, {"terminator/files/config": FILES["terminator/files/config"]})
            ovr, _ = keys.overrides(d)
            self.assertEqual(ovr["terminator"]["go_left"], ["Alt+h"])
            self.assertEqual(ovr["yazi"], {})
            self.assertEqual(ovr["gnome"], {})
            self.assertEqual(ovr["shell"], {})
            self.assertEqual(ovr["tmux"], {})
            self.assertEqual(ovr["obsidian"], {})
            keys.build(d)

    def test_no_dotfiles_is_stock(self):
        stock = keys.build(None)
        self.assertEqual(keys.build("/nonexistent"), stock)
        self.assertEqual(stock["terminator"]["go_left"]["mine"], stock["terminator"]["go_left"]["stock"])

    def test_find_dotfiles_validates_env(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {"DOTFILES": d}):
                self.assertIsNone(keys.find_dotfiles())
            write_tree(d, {"terminator/files/config": ""})
            with mock.patch.dict(os.environ, {"DOTFILES": d}):
                self.assertEqual(keys.find_dotfiles(), Path(d))
        with mock.patch.dict(os.environ, {"DOTFILES": "/nonexistent"}):
            self.assertIsNone(keys.find_dotfiles())
            keys.build(keys.find_dotfiles())

    def test_git_timeout_is_stock(self):
        import subprocess
        with mock.patch.dict(os.environ, clear=False) as env:
            env.pop("DOTFILES", None)
            with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("git", 5)):
                self.assertIsNone(keys.find_dotfiles())


@unittest.skipUnless(LIVE and (LIVE / "modules").is_dir(), "set DOTFILES to a dotfiles repo")
class LiveDotfilesTest(unittest.TestCase):
    """Structure only: bindings differ per user."""

    def test_structure(self):
        stock, live = keys.build(None), keys.build(LIVE)
        self.assertEqual(live.keys(), stock.keys())
        for tool, actions in live.items():
            for action, v in actions.items():
                self.assertEqual(set(v), {"stock", "mine", "desc"}, (tool, action))
                self.assertTrue(all(isinstance(k, str) and k for k in v["mine"] + v["stock"]), (tool, action))
                self.assertTrue(v["desc"], (tool, action))


if __name__ == "__main__":
    unittest.main()
