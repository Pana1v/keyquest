"""Each sims/<tool>.py exports SIM, a base.Sim subclass. Missions live in missions/<tool>.json."""
import functools
import importlib
import json
from pathlib import Path

from keyquest import keys

MISSIONS = Path(__file__).parent.parent / "missions"


def sim_class(tool):
    return importlib.import_module(f"keyquest.sims.{tool}").SIM


@functools.cache
def _table():
    return keys.build(keys.find_dotfiles())


def missions(tool, table=None):
    """table: the keymap the caller built; defaults to the one find_dotfiles gives."""
    found = json.loads((MISSIONS / f"{tool}.json").read_text())
    resolve = getattr(importlib.import_module(f"keyquest.sims.{tool}"), "resolve_solutions", None)
    return resolve(found, (table or _table())[tool]) if resolve else found
