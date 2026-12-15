"""Typing test scoring with a fake clock."""
import unittest

from keyquest.typing_test import TypingTest


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def type_text(test, text):
    for ch in text:
        test.press("space" if ch == " " else ch)


class TypingTest_(unittest.TestCase):
    def test_perfect_words(self):
        clock = Clock()
        t = TypingTest({"words": 3}, clock=clock, seed=1)
        t.words = ["red", "fox", "ran"]
        type_text(t, "red fox ra")
        self.assertIsNone(t.ended)
        clock.t += 6
        type_text(t, "n")
        self.assertTrue(t.facts()["finished"])
        # 11 characters (3 words + 2 spaces) in 6 s = 22 wpm, all keystrokes correct.
        self.assertEqual(t.wpm(), 22)
        self.assertEqual(t.accuracy(), 100)

    def test_mistakes_cost_the_word(self):
        clock = Clock()
        t = TypingTest({"words": 2}, clock=clock, seed=1)
        t.words = ["red", "fox"]
        type_text(t, "rxd ")
        clock.t += 6
        type_text(t, "fox")
        self.assertEqual(t.wpm(), 6)  # only "fox" counts: 3 chars in 6 s
        self.assertEqual(t.accuracy(), 71)  # 5 of 7: x is wrong, and so is the space after a wrong word

    def test_backspace_fixes_before_space(self):
        clock = Clock()
        t = TypingTest({"words": 1}, clock=clock, seed=1)
        t.words = ["fox"]
        type_text(t, "fx")
        t.press("BackSpace")
        clock.t += 3
        type_text(t, "ox")
        self.assertTrue(t.facts()["finished"])
        self.assertEqual(t.wpm(), 12)

    def test_timed_level_ends_on_tick(self):
        clock = Clock()
        t = TypingTest({"seconds": 15}, clock=clock, seed=1)
        t.press("a")
        clock.t += 14
        t.tick()
        self.assertFalse(t.facts()["finished"])
        clock.t += 2
        t.tick()
        self.assertTrue(t.facts()["finished"])
        self.assertEqual(t.elapsed(), 15)
        self.assertEqual(t.press("b"), ("unbound", "b"))

    def test_tick_on_word_level(self):
        # Word levels have no clock; a tick must not crash (it used to, killing the window's timer).
        clock = Clock()
        t = TypingTest({"words": 25}, clock=clock, seed=1)
        t.press("a")
        clock.t += 600
        t.tick()
        self.assertFalse(t.facts()["finished"])

    def test_render_size(self):
        t = TypingTest({"seconds": 30, "text": "sentences"}, seed=2)
        type_text(t, "The qu")
        for cols, rows in [(90, 28), (140, 62)]:
            grid = t.render(cols, rows)
            self.assertEqual(len(grid), rows)
            self.assertEqual({sum(len(x) for x, _ in r) for r in grid}, {cols})


if __name__ == "__main__":
    unittest.main()
