# FOOM

FOOM is an OpenType font containing a playable version of E1M1 from DOOM (1993). It runs in standard text editors that support GSUB `liga` shaping.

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

## Technical Explanation

The build reads E1M1 from a local `DOOM1.WAD` and checks FOOM’s 89 navigation cells and the paths between them against the map geometry. It compiles the game rules into OpenType glyph substitutions (`GSUB`) and pre-renders the views and overlays as glyphs.

When the editor shapes the text, `^` sets the starting state and each command advances it by one tick. The font’s `liga` rules read the previous tick’s state to update the player’s position and heading, doors, enemies, and other game state. The rules hide earlier ticks and display the final state as 32 viewport columns with overlays for sprites, doors, and the HUD. Backspace removes the last command, so shaping the shorter sequence restores the previous state.

See the [E1M1 technical breakdown](e1m1_font/README.md) for details on the map, simulation, and rendering.

## License

Copyright (c) 2026 Scott Ratchford. Licensed under the [MIT License](LICENSE).
