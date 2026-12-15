"""Plain English typing speed test, drawn on the same character grid as the mock tools.

Scoring follows the usual typing-test convention:
    wpm      = characters of correctly typed words, plus the spaces after them, / 5 / minutes
    raw      = every character typed / 5 / minutes
    accuracy = correct keystrokes / all character keystrokes
The clock starts on the first key. Time levels end when the clock runs out; word levels end on the last word.
"""
import random
import time

from keyquest import fingers
from keyquest.sims import base

WORDS = """the be of and a to in he have it that for they with as not on she at by this we you do but from or which one
would all will there say who make when can more if no man out other so what time up go about than into could state only new
year some take come these know see use get like then first any work now may such give over think most even find day also
after way many must look before great back through long where much should well people down own just because good each those
feel seem how high too place little world very still nation hand old life tell write become here show house both between need
mean call develop under last right move thing general school never same another begin while number part turn real leave might
want point form off child few small since against ask late home interest large person end open public follow during present
without again hold govern around possible head consider word program problem however lead system set order eye plan run keep
face fact group play stand increase early course change help line city put close case force meet once water upon war build
hear light unite live every country bring center let side try provide continue name certain power pay result question study
woman member until far night always service away report something company week toward start social room figure nature
though young less enough almost read include president nothing yet better big boy cost business value second why clear expect
family complete act sense mind experience art next near direct car law industry important girl several matter usual rather
per often kind among white reason action return foot care simple within love human along appear doctor believe speak active
student month drive concern best door hope example inform body ever least probable understand reach effect different idea whole
control condition field pass fall note special talk particular today measure walk teach low hour type carry rate remain full
street easy although record sit determine level local sure receive thus moment spirit train college perhaps music grow
free cause serve age book board recent sound office cut step class true history position above strong friend necessary add
court deal tax support party whether either land material happen education death agree arm mother across quite anything town
past view society manage answer break organize half fire lose money stop actual already effort wait department able political
learn voice air together shall cover common subject draw short wife treat limit road letter color behind produce send term
total university rise century success minute remember purpose test fight watch situation south ago difference stage father
table rest bear entire market prepare explain offer plant charge ground west picture hard front lie modern dark surface rule
regard dance peace observe future wall farm claim firm operation further pressure property morning amount top outside piece
sometimes beauty trade fear demand wonder list accept judge paint mile soon responsible allow secretary heart union slow island
enter drink story experiment stay paper space apply decide share desire spend sign therefore various visit supply officer doubt
private immediate wish contain feed raise describe ready horse son exist north suggest station effective food deep wide alone
character english happy critic unit product respect drop nor fill cold represent sudden basic kill fine trouble mark single
press heavy attempt origin standard everything committee moral black red bad earth accord else mere die remark basis except""".split()

SENTENCES = [
    "The quick brown fox jumps over the lazy dog.",
    "Small steps, taken every day, add up to a long walk.",
    "She packed a map, a lamp and two apples before dawn.",
    "If the bridge is closed, take the road along the river.",
    "Good tools are quiet; you notice them only when they fail.",
    "The test passed on Monday, failed on Tuesday, and nobody knew why.",
    "Write it down first, then decide whether it is worth building.",
    "A clear plan beats a clever one when the deadline is close.",
    "The garden needs water, sunlight and a little patience.",
    "Measure twice, cut once, and keep the spare parts labelled.",
    "He read the manual twice before he touched a single screw.",
    "Rain is expected tonight, so bring the chairs inside.",
    "The best way to learn a shortcut is to use it ten times today.",
    "When in doubt, make the smallest change that could work.",
    "Our train leaves at nine, so breakfast will be quick.",
    "Every map is wrong somewhere; the trick is knowing where.",
    "Keep your hands on the home row and let your eyes lead.",
    "The library opens at ten and closes when the last reader leaves.",
]


class TypingTest:
    """Same surface the window uses for a sim: press(), render(), facts(), toast."""

    def __init__(self, level, clock=time.monotonic, seed=None):
        self.level, self.clock = level, clock
        rng = random.Random(seed)
        if level.get("text") == "sentences":
            pool = rng.sample(SENTENCES, len(SENTENCES))
            self.words = " ".join(pool * 3).split()
        else:
            self.words = [rng.choice(WORDS) for _ in range(level.get("words", 400))]
        self.typed = [""]
        self.started = self.ended = None
        self.keystrokes = self.correct_keys = 0
        self.toast = ""

    # ---- input ----
    def press(self, c):
        if self.ended is not None:
            return ("unbound", c)
        if c == "BackSpace":
            self.typed[-1] = self.typed[-1][:-1]
            return ("typed", c)
        if c in ("Ctrl+BackSpace", "Ctrl+w"):  # delete the whole word, as most editors do
            self.typed[-1] = ""
            return ("typed", c)
        ch = base.char_of(c)
        if ch is None:
            return ("unbound", c)
        if self.started is None:
            self.started = self.clock()
        if ch == " ":
            return self._space(c)

        i = len(self.typed) - 1
        word, pos = self.words[i], len(self.typed[-1])
        self.keystrokes += 1
        self.correct_keys += pos < len(word) and word[pos] == ch
        self.typed[-1] += ch
        if self.level.get("words") and i == len(self.words) - 1 and self.typed[-1] == word:
            self.ended = self.clock()  # last word of a word-count level needs no space
        return ("typed", c)

    def _space(self, c):
        if not self.typed[-1]:
            return ("typed", c)  # a space before any letter is ignored, not a skipped word
        self.keystrokes += 1
        self.correct_keys += self.typed[-1] == self.words[len(self.typed) - 1]
        if len(self.typed) == len(self.words):
            self.ended = self.clock()
            return ("typed", c)
        self.typed.append("")
        return ("typed", c)

    def tick(self):
        """Called on a timer by the window: ends a timed level when its clock runs out."""
        if not self.level.get("seconds"):
            return  # word levels end on their last word, not on the clock
        if self.ended is None and self.started is not None and self.left() <= 0:
            self.ended = self.started + self.level["seconds"]

    # ---- scores ----
    def elapsed(self):
        if self.started is None:
            return 0.0
        return (self.ended if self.ended is not None else self.clock()) - self.started

    def left(self):
        return self.level["seconds"] - self.elapsed() if self.level.get("seconds") else None

    def wpm(self):
        mins = self.elapsed() / 60
        if mins <= 0:
            return 0
        done = [t for t, w in zip(self.typed, self.words) if t == w]
        last = len(self.typed) - 1
        # The word in progress counts once it is complete; spaces count after finished words.
        chars = sum(len(w) + 1 for w in done) - (1 if done and self.typed[last] == self.words[last] else 0)
        return round(max(chars, 0) / 5 / mins)

    def raw(self):
        mins = self.elapsed() / 60
        return round(self.keystrokes / 5 / mins) if mins > 0 else 0

    def accuracy(self):
        return round(100 * self.correct_keys / self.keystrokes) if self.keystrokes else 100

    def facts(self):
        return {"finished": self.ended is not None}

    def exists(self, _path):
        return False

    # ---- drawing ----
    def render(self, cols, rows):
        width = min(cols - 8, 78)
        left = (cols - width) // 2
        lines = self._lines(width)
        cur = next(i for i, ln in enumerate(lines) if any(w == len(self.typed) - 1 for w, _ in ln))
        shown = lines[max(0, cur - 1):max(0, cur - 1) + 3]

        out = [[] for _ in range(rows)]
        top = max(2, rows // 2 - 4)
        status = self._status()
        out[top - 2] = [(" " * left, "fg"), (status, "accent" if self.started else "dim")]
        for n, line in enumerate(shown):
            out[top + n * 2] = [(" " * left, "fg")] + self._draw_line(line)
        if self.ended is None:
            key, finger = self._next_key()
            out[top + 6] = [(" " * left, "fg"), ("Next  ", "dim"), (key, "accent"), ("  ·  ", "dim"), (finger, "fg")]
        hint = "Esc restarts the test." if self.started else "The clock starts with your first key."
        out[top + 8] = [(" " * left, "fg"), (hint, "dim")]
        return [base.pad(r, cols) for r in out]

    def _next_key(self):
        """The key to type next and the finger for it, e.g. ('w', 'L ring')."""
        word, typed = self.words[len(self.typed) - 1], self.typed[-1]
        if len(typed) >= len(word):
            return "Space", fingers.step_fingers("space")[0]
        ch = word[len(typed)]
        return ch, fingers.step_fingers(ch)[0] or "?"

    def _status(self):
        if self.started is None:
            kind = f"{self.level['seconds']} seconds" if self.level.get("seconds") else f"{len(self.words)} words"
            return f"{kind}  ·  start typing"
        clock = f"{max(0, round(self.left()))} s left" if self.level.get("seconds") else \
            f"{len(self.typed) - 1} / {len(self.words)} words"
        return f"{clock}   {self.wpm()} wpm   {self.accuracy()}% accuracy"

    def _lines(self, width):
        """Words wrapped to width; each line is a list of (word index, word)."""
        lines, line, used = [], [], 0
        for i, w in enumerate(self.words[:len(self.typed) + 60]):
            if line and used + 1 + len(w) > width:
                lines.append(line)
                line, used = [], 0
            used += len(w) + (1 if line else 0)
            line.append((i, w))
        return lines + [line] if line else lines

    def _draw_line(self, line):
        segs, cursor_next = [], False
        for n, (i, word) in enumerate(line):
            if n:
                segs.append((" ", "cursor" if cursor_next else "fg"))  # the cursor waits on the space
            cursor_next = False
            if i >= len(self.typed):
                segs.append((word, "dim"))
                continue
            typed, current = self.typed[i], i == len(self.typed) - 1
            for pos, ch in enumerate(word):
                if pos < len(typed):
                    segs.append((ch, "fg" if typed[pos] == ch else "err"))
                elif current and pos == len(typed):
                    segs.append((ch, "cursor"))
                else:
                    segs.append((ch, "err" if not current else "dim"))  # letters skipped with space
            extra = typed[len(word):]
            if extra:
                segs.append((extra, "err"))
            cursor_next = current and len(typed) >= len(word)
        if cursor_next:
            segs.append((" ", "cursor"))
        return segs
