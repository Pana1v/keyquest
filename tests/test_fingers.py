"""Finger captions line up with keycaps and send modifiers to the free hand."""
import re
import unittest

from keyquest import keys
from keyquest.fingers import step_fingers


class TestFingers(unittest.TestCase):
    def test_modifiers_go_to_other_hand(self):
        self.assertEqual(step_fingers("Ctrl+Shift+o"), ["L pinky", "L pinky", "R ring"])
        self.assertEqual(step_fingers("Ctrl+a"), ["R pinky", "L pinky"])
        self.assertEqual(step_fingers("Super+h"), ["L thumb", "R index"])
        self.assertEqual(step_fingers("Alt+Left"), ["L thumb", "R index"])

    def test_implied_shift(self):
        self.assertEqual(step_fingers("G"), ["L index, R Shift"])
        self.assertEqual(step_fingers("?"), ["R pinky, L Shift"])
        self.assertEqual(step_fingers("+"), ["R pinky, L Shift"])

    def test_named_and_thumb(self):
        self.assertEqual(step_fingers("Return"), ["R pinky"])
        self.assertEqual(step_fingers("Ctrl+space"), ["L pinky", "thumb"])
        self.assertEqual(step_fingers("F7"), ["R index"])

    def test_unknown_key_has_blank_caption(self):
        self.assertEqual(step_fingers("Ctrl+Print"), ["", ""])

    def test_one_caption_per_keycap(self):
        for c in ("Ctrl+Shift+o", "g", "Super+Shift+Return", "Alt+F4", "+", "Ctrl+Shift+="):
            pretty = keys.pretty(c)
            parts = re.split(r"\+(?=.)", pretty)
            self.assertEqual(len(step_fingers(c)), len(parts), c)


if __name__ == "__main__":
    unittest.main()
