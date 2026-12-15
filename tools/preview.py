#!/usr/bin/env python3
"""Print a mission's screen as plain text, before and after replaying its solution.
    python3 tools/preview.py yazi yazi-copy-params [mine|stock]
Styles are shown as markers: [accent] {sel} <hl> +ok+ -err- _cursor_ ."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from keyquest import keys, sims  # noqa: E402
from keyquest.sims import base  # noqa: E402

MARK = {"accent": "[]", "sel": "{}", "hl": "<>", "ok": "++", "err": "--", "cursor": "__"}


def show(sim):
    for row in sim.render(100, 30):
        print("".join(f"{MARK[s][0]}{t}{MARK[s][1]}" if s in MARK and t.strip() else t for t, s in row))
    if sim.toast:
        print("toast:", sim.toast)


tool, mid = sys.argv[1], sys.argv[2]
mode = sys.argv[3] if len(sys.argv) > 3 else "mine"
table = keys.build(os.environ.get("DOTFILES", str(Path.home() / "Documents/repositories/public-dotfiles")))
km = keys.Keymap(tool, table[tool], mode)
m = next(x for x in sims.missions(tool) if x["id"] == mid)
sim = sims.sim_class(tool)(km, m.get("start"))
print("== start"); show(sim)
chords = base.chords_for(km, base.solution_for(m, mode) or [])
for c in chords or []:
    print(f"-- press {keys.pretty(c)} -> {sim.press(c)}")
print("== end"); show(sim)
print("goal met:", base.check(sim, m["check"]), "facts:", sim.facts())
