# FOOM

FOOM is an OpenType font that lets you play E1M1 from DOOM (1993). It runs in standard text editors that support GSUB `liga` shaping.

![FOOM E1M1 gameplay](docs/FOOM-E1M1-walkthrough.gif)

## Quickstart

- With uv installed and a local `DOOM1.WAD`, run `uv run --locked build_release.py` from the repository root. See the [developer guide](DEVELOPERS.md) for build prerequisites.
- Install the font for your operating system.
  - **macOS:** Double-click `dist/FOOM-E1M1.ttf` and click **Install Font** in Font Book (or copy to `~/Library/Fonts/`).
  - **Linux:** Copy `dist/FOOM-E1M1.ttf` to `~/.local/share/fonts/` and run `fc-cache -f`.
- Open the starter document for your editor.
  - **macOS TextEdit:** Open `dist/play_e1m1.rtf`. Place the cursor after `^` and type commands.
  - **LibreOffice Writer:** Open `dist/play_e1m1.fodt`. Place the cursor after `^` and type commands.

### Controls

| Key | Action |
| --- | --- |
| `^` | Start / seed (Hangar spawn, facing North) |
| `w` | Move forward |
| `s` | Move backward |
| `a` | Strafe left |
| `d` | Strafe right |
| `q` | Turn left 45° |
| `e` | Turn right 45° |
| `u` | Use (doors and switches) |
| `f` | Fire gun |
| `.` | Wait / idle tick (advances doors, weapon cooldown, and enemy timers) |
| `Backspace` | Undo |

### Full E1M1 walkthrough (77 ticks)

Paste this string after installing the font to open all 3 progression doors,
collect the Health Bonus and Shells, kill all 5 enemies, and activate the exit
switch.

```text
^ewewqqwwwwwwweweu.f..fwwwwewqwwwweewqqwef..fwwewwwwwwwwufafwfwfwfwwwufwfwfeeu
```

Copyright (c) 2026 Scott Ratchford. Licensed under the [MIT License](LICENSE).
