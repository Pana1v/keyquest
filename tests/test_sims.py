"""Every mission: the perfect key sequence reaches the goal, and no shorter play does.
Run for both key modes against the live dotfiles (DOTFILES or the superproject) and stock.
Without dotfiles only stock runs: "mine" would be stock under another name."""
import copy
import json
import os
import unittest
from pathlib import Path

from keyquest import keys, sims
from keyquest.sims import base, tmux, yazi

DOTFILES = os.environ.get("DOTFILES", str(Path.home() / "Documents/repositories/public-dotfiles"))
HAVE_DOTFILES = (Path(DOTFILES) / "modules").is_dir()
TABLE = keys.build(DOTFILES if HAVE_DOTFILES else None)
# KQ_TOOLS=yazi,tmux limits the run to those tools (parallel builders test only their own).
# The stage sizes the grid to the window: from a small laptop pane to a tall tiled monitor.
SIZES = [(90, 28), (100, 30), (120, 45), (140, 62)]
TOOLS = os.environ["KQ_TOOLS"].split(",") if os.environ.get("KQ_TOOLS") else sorted(
    p.stem for p in sims.MISSIONS.glob("*.json"))

# Bounds that keep the shorter-play search small: it stores state hashes and key tuples, never sims.
MAX_STATES = 3000
MOVES = ["Up", "Down", "Left", "Right", "Return", "Escape", "Tab", "j", "k"]
TOOL_MOVES = {"yazi": ["h", "l", "G"]}


def cases():
    """(tool, mission, mode, keymap, chords) for every mission the game offers in that mode."""
    for tool in TOOLS:
        for m in sims.missions(tool):
            for mode in ("mine", "stock"):
                km = keys.Keymap(tool, TABLE[tool], mode)
                sol = base.solution_for(m, mode)
                if sol is None:
                    continue
                chords = base.chords_for(km, sol)
                if chords is None and not HAVE_DOTFILES:
                    continue
                yield tool, m, mode, km, chords


def play(tool, m, km, chords):
    sim = sims.sim_class(tool)(km, m.get("start"))
    for c in chords:
        sim.press(c)
    return sim


def state_key(sim):
    modal = (sim.modal.get("title"), sim.modal.get("buf")) if sim.modal else None
    return hash((repr(sorted(sim.facts().items())), sim.pending, modal))


def shorter_play(tool, m, km, chords):
    """A key tuple shorter than the par that meets the goal, or None. Breadth first, at most MAX_STATES states,
    pressing only the par's own keys plus common movement keys."""
    alphabet = sorted(set(chords) | set(MOVES) | set(TOOL_MOVES.get(tool, [])))
    seen, level, states = set(), [()], 0
    for _ in range(len(chords) - 1):
        nxt = []
        for seq in level:
            for c in alphabet:
                states += 1
                if states > MAX_STATES:
                    return None
                sim = play(tool, m, km, seq + (c,))
                if base.check(sim, m["check"]):
                    return seq + (c,)
                h = state_key(sim)
                if h not in seen:
                    seen.add(h)
                    nxt.append(seq + (c,))
        level = nxt
    return None


class MissionsTest(unittest.TestCase):
    def test_missions(self):
        for tool, m, mode, km, chords in cases():
            with self.subTest(tool=tool, mission=m["id"], mode=mode):
                self.assertIsNotNone(chords, "solution uses an action with no key in this mode")
                sim = sims.sim_class(tool)(km, m.get("start"))
                self.assertFalse(base.check(sim, m["check"]), "goal already met at start")
                for c in chords[:-1]:
                    sim.press(c)
                self.assertFalse(base.check(sim, m["check"]), "goal met one key early")
                sim.press(chords[-1])
                self.assertTrue(base.check(sim, m["check"]), f"goal not met; facts={sim.facts()}")
                for cols, rows in SIZES:
                    grid = sim.render(cols, rows)
                    self.assertEqual(len(grid), rows, f"rows at {cols}x{rows}")
                    widths = {sum(len(t) for t, _ in row) for row in grid}
                    self.assertEqual(widths, {cols}, f"row widths at {cols}x{rows}")

    def test_par_has_no_padding(self):
        """Dropping any one key of the par must break the goal, or the par is padded."""
        for tool, m, mode, km, chords in cases():
            for i in range(len(chords)):
                with self.subTest(tool=tool, mission=m["id"], mode=mode, dropped=i):
                    sim = play(tool, m, km, chords[:i] + chords[i + 1:])
                    self.assertFalse(base.check(sim, m["check"]), f"par still passes without {chords[i]!r}")

    def test_nothing_beats_par(self):
        for tool, m, mode, km, chords in cases():
            with self.subTest(tool=tool, mission=m["id"], mode=mode):
                found = shorter_play(tool, m, km, tuple(chords))
                self.assertIsNone(found, f"{found} beats par {len(chords)}")

    def test_teaches_are_actions(self):
        for tool in TOOLS:
            for m in sims.missions(tool):
                for a in m.get("teaches", []):
                    with self.subTest(tool=tool, mission=m["id"], action=a):
                        self.assertIsInstance(a, str)
                        if HAVE_DOTFILES:  # some actions exist only in the user's own keymap
                            self.assertIn(a, TABLE[tool])


# Wrong plays that once passed: each must fail the real check, and pass once the check is weakened.
FORWARD_SEARCH = [{"keys": "Ctrl+b"}, "prefix.copy-mode", tmux.TmuxSim.COPY_SEARCH_DOWN, {"type": "ERROR"},
                  {"keys": "Return"}]
RUN_IN_DRUN = [{"type": "colcon build"}, {"keys": "Return"}]
SORTLESS_BAG = ["mgr.arrow next"] * 4
DECOYS = [
    ("tmux", "tmux-find-error", FORWARD_SEARCH, ("search_back",)),
    ("rofi", "rofi-run-colcon", RUN_IN_DRUN, ("mode",)),
    ("yazi", "yazi-newest-bag", SORTLESS_BAG, ("sort_by",)),
]


class DecoyTest(unittest.TestCase):
    def test_decoys_fail_and_weakened_checks_pass(self):
        for tool, mid, steps, needed in DECOYS:
            with self.subTest(mission=mid):
                m = next(x for x in sims.missions(tool) if x["id"] == mid)
                km = keys.Keymap(tool, TABLE[tool], "stock")
                chords = base.chords_for(km, steps)
                self.assertFalse(base.check(play(tool, m, km, chords), m["check"]), "decoy meets the goal")
                weak = {k: v for k, v in m["check"].items() if k not in needed}
                self.assertTrue(base.check(play(tool, m, km, chords), weak), "weakened check would not notice")


# Custom yazi gotos come from the user's keymap.toml, so they are injected here rather than read from dotfiles.
class CustomGotoTest(unittest.TestCase):
    DEEP = "mgr.cd ~/ws/rover/nav"
    SHALLOW = "mgr.cd ~/ws"

    def table(self, *gotos):
        t = copy.deepcopy(TABLE["yazi"])
        for a, key in gotos:
            t[a] = {"stock": [], "mine": [key], "desc": a}
        t.setdefault("mgr.plugin smart-enter", {"stock": [], "desc": "smart enter"})["mine"] = ["l", "Return"]
        return t

    def test_deepest_goto_is_the_project(self):
        t = self.table((self.SHALLOW, "g w"), (self.DEEP, "g n"))
        self.assertEqual(yazi.project_goto(t), self.DEEP)
        self.assertEqual(yazi.project_root(t, "mine"), "ws/rover/nav")
        self.assertEqual(yazi.project_root(t, "stock"), yazi.DEFAULT_PROJECT)

    def test_shallow_goto_is_not_the_project(self):
        t = self.table((self.SHALLOW, "g w"))
        self.assertIsNone(yazi.project_goto(t))
        self.assertEqual(yazi.project_root(t, "mine"), yazi.DEFAULT_PROJECT)

    def test_missions_use_the_goto(self):
        t = self.table((self.DEEP, "g n"))
        found = yazi.resolve_solutions(json.loads((sims.MISSIONS / "yazi.json").read_text()), t)
        km = keys.Keymap("yazi", t, "mine")
        for m in found:
            self.assertNotIn(None, m.get("teaches", []))
            if self.DEEP not in str(m["solution"]):
                continue
            with self.subTest(mission=m["id"]):
                chords = base.chords_for(km, base.solution_for(m, "mine"))
                self.assertIn("n", chords)
                sim = play("yazi", m, km, chords)
                self.assertTrue(base.check(sim, m["check"]), f"facts={sim.facts()}")
                self.assertTrue(sim.root.endswith("ws/rover/nav"))


if __name__ == "__main__":
    unittest.main()
