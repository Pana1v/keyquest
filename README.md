# keyquest

Practise keyboard shortcuts by playing short missions in mock versions of the tools you use.
A GTK4 app: real keypresses drive the mock, so your fingers learn the same chords they use for real.

| Group | Tools |
|---|---|
| Terminal | yazi, lazygit, Fresh, tmux, shell (readline, atuin, fzf, zoxide) |
| Desktop | Terminator, Pop Shell tiling, GNOME, rofi |
| Editors | VS Code, Obsidian |

## Keys: yours or stock

- **My dotfiles**: stock bindings plus the overrides read from `modules/` of your dotfiles repo.
- **Stock keys**: vendor defaults only. Missions that need a custom binding are locked in this mode.

Dotfiles are found from `$DOTFILES`, else the repo keyquest is a submodule of. With neither, only stock keys are available.

## Run

```bash
python3 -m keyquest          # from this folder
keyquest                     # after the dotfiles keyquest module links it
```

Needs `python3-gi`, `gir1.2-gtk-4.0`, `python3-yaml`.

Super chords (Pop Shell, GNOME) reach the game while it has focus: it asks GNOME to pause desktop shortcuts.
Click outside the game and they come back.

## How it works

```
installed tools --tools/snapshot_defaults.py--> keyquest/defaults.json   (stock, committed)
public-dotfiles modules/ ----------------------> keys.build()            (stock + overrides, at start)
                                                     |
missions/<tool>.json -- sims/<tool>.py (state machine) -- stage/term.py (character grid)
```

- Every binding is a canonical chord string (`Ctrl+Shift+o`, `g w`, `Super+h`), so every tool compares keys the same way.
- A mission's par is its optimal key sequence. Hints and long detours send its actions back to Leitner box 1.
- Progress: `~/.local/state/keyquest.json`.

## Develop

```bash
python3 -m unittest                                # keys + every mission, both modes
python3 tools/preview.py yazi <mission-id> mine    # screen before and after the par sequence, as text
python3 tools/snapshot_defaults.py                 # after upgrading any tool
```

VS Code and Obsidian have no key dump: their stock lists in `tools/snapshot_defaults.py` are written by hand.
Check them against the apps' shortcut pages after editing.
