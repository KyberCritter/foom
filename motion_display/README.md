# Visible bounded motion diagnostic

This directory is a **source-only diagnostic view** for the committed four-tick
`motion_font/` experiment. It makes that font's computed state visible in an
ordinary editor: each state glyph draws a five-row readout of the signed
position and momentum values already selected by the GSUB transitions.

It is deliberately small in scope. It is **not DOOM, not a game, and not a
frame sequence**. It adds no gameplay, map drawing, collision, enemies, doors,
pickups, or extra ticks. `f` remains a no-movement tick, not combat. The only
state change is the existing `motion_font` transition for one of up to four
typed commands after `^`. No font is checked in; build and test outputs go to a
temporary directory only.

Original code here is MIT licensed, copyright 2026 Scott Ratchford
([LICENSE](LICENSE)). `motion_font/` is used read-only and retains its own MIT
license and notes about DOOM source (GPLv2) and WAD terms; generated fonts must
not be redistributed without resolving those terms.

## What appears on screen

`motion_font/build.py` emits 121 state glyphs over ticks 0–4 and a JSON sidecar
of raw signed 16.16 values `(x, y, momx, momy)` in a **temporary** directory.
`build_display.py` converts exactly those values to a 5x7 vector readout. The
font itself still computes the state only through GSUB; the sidecar is read by
the builder, never by the editor. For `^w..`, for example, the shaped glyph is
`state3_18`, whose sidecar values are `(69205959, -236838529, -17, 38106)`, so
its outline reads:

```text
T3/4 DIAGNOSTIC
X +1055.9991
Y -3613.8692
MX -0.00026
MY +0.58145
```

- `Tt/4` is the number of ticks consumed, from 0 to 4.
- `X` and `Y` are absolute map coordinates: raw signed 16.16 integer ÷ 65536,
  printed with four decimals and an explicit sign.
- `MX` and `MY` are momentum in map units per tick: raw signed 16.16 integer ÷
  65536, printed with five decimals and an explicit sign. Five decimals keep
  small non-zero values such as raw `-17` visible instead of rounding to
  `-0.0000`.
- A zero value prints with `+`; negative zero is never printed.
- The header says `DIAGNOSTIC` so the display cannot be mistaken for gameplay.

All 121 state glyphs have this complete outline, advance width 8400 units, and
hhea/OS/2 metrics tall enough for all five rows (ascent 4250, descent −150,
line gap 100). The 5x7 pixels are welded into a few clockwise outer contours
and anticlockwise holes per glyph; the rows are short so older FreeType raster
pools do not overflow. `^` maps in the base font to `state0_0`; after typing
`w`, `.`, `.`, the same single glyph slot is replaced by `state1_2`,
`state2_6`, and `state3_18`. Nothing else on the line is animated.

Unconsumed characters stay visible as normal 5x7 glyphs:

| Typed text | Shaped glyphs | What is visible |
| --- | --- | --- |
| `^` | `state0_0` | Tick 0 readout |
| `^w..` | `state3_18` | Tick 3 readout shown above |
| `^wwww` | `state4_80` | Tick 4 readout |
| `^wwwww` | `state4_80`, `cmd_119` | Tick 4 readout followed by a visible `w`; the fifth command is not consumed |
| `w..` | `cmd_119`, `cmd_46`, `cmd_46` | Visible `w..`, no diagnostic |
| `^z` | `state0_0`, `.notdef` | Tick 0 readout followed by a visible `?` |

`w`, `s`, `.`, and `f` are the command glyphs. `cmd_46`, `cmd_102`, `cmd_115`,
and `cmd_119` draw those literal characters whenever no state glyph is to
their left to consume them. `.notdef` draws `?`.

### Colour and fallback

The default build adds a small **COLRv0** table with one three-colour CPAL
palette plus five zero-advance layer glyphs per state (teal `Tt/4 DIAGNOSTIC`,
blue `X`/`Y`, red `MX`/`MY`). The palette is mid-tone so each colour has about
4.08:1 contrast both on white and on the dark editor page (`#1e1e1e`) used by
TextEdit here:

| Row(s) | RGB | Hex |
| --- | --- | --- |
| `Tt/4 DIAGNOSTIC` | 12, 141, 129 | `#0C8D81` |
| `X`, `Y` | 54, 121, 240 | `#3679F0` |
| `MX`, `MY` | 234, 57, 57 | `#EA3939` |

The base state glyph always contains the **entire five-row monochrome
outline**. COLR-aware software paints the five coloured layers instead; software
that ignores COLR/CPAL draws the base outline in the editor's normal text
colour. The layer glyphs are helper glyphs, are not mapped in `cmap`, and are
appended after every base glyph so existing glyph IDs do not move. Pass
`--plain` to omit COLR/CPAL altogether; the base outlines and advances are the
same readable monochrome result.

## Build

Prerequisites: Python 3.10+, `fonttools`, and `uharfbuzz`; `pillow` enables the
raster tests. The committed `motion_font/build.py` also needs the repository's
`DOOM1.WAD` and `DOOM/linuxdoom-1.10/tables.c`. From the repository root:

```sh
WORK=$(mktemp -d)
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/pip" install fonttools uharfbuzz pillow

# Colour outlines with readable fallback (default), and optional plain build.
"$WORK/venv/bin/python" motion_display/build_display.py "$WORK/display.ttf"
"$WORK/venv/bin/python" motion_display/build_display.py "$WORK/display-plain.ttf" --plain
```

`build_display.py` runs `motion_font/build.py` in a child process into a private
temporary directory, reads the emitted values, fills the existing glyphs, and
publishes the result atomically. It refuses any output path inside the
repository, never writes into `motion_font/`, and writes no sidecar beside the
output font. Before publishing, it reloads the candidate and refuses to
continue unless:

- the raw `GSUB` table bytes equal the base font's `GSUB` bytes,
- every original glyph ID and the `cmap` are unchanged, and
- the COLR/CPAL layout is exactly the expected v0 table with three palette entries.

A colour build is about 770 KB and a plain build about 376 KB in this version.
Generated fonts are intentionally not version-controlled.

## Automated checks and results actually observed

Run the suite with the same interpreter:

```sh
PYTHONDONTWRITEBYTECODE=1 "$WORK/venv/bin/python" motion_display/test_display.py
```

The suite builds everything under `tempfile.TemporaryDirectory` and covers:

- **Preservation:** byte-identical GSUB for both builds, the original 126-glyph
  order as a prefix, unchanged cmap, appended colour helpers only in the colour
  build, and no sidecar beside either output.
- **All 341 transcripts of length 0–4:** HarfBuzz-shaped glyph names match the
  base font exactly; each is one state glyph with advance 8400; all 121 states
  appear and produce 121 distinct readouts; tick counts are 1, 3, 9, 27, 81.
- **Input dependence:** `^`, `^w`, `^w..`, `^s..`, `^wwww` select different
  state glyphs; the displayed digits are checked against the raw sidecar
  values. For `^w..` the raw state is `(69205959, -236838529, -17, 38106)` and
  the five rows are the example above.
- **Overflow and fallback:** `^wwwww` shapes to `state4_80` plus `cmd_119` with
  advances 8400 and 640; `^.`/`^f` style idle ticks merge within a tick; unseeded
  commands and an unknown character after `^` remain visible.
- **Determinism and output location:** rebuilding either mode produces
  byte-identical fonts, and an attempt to write inside the repository is
  rejected without creating a file.
- **FreeType raster:** Pillow 13.0.0 / FreeType 2.14.3 rasterizes every one of
  the 121 state glyphs at 100 px/em, and the test decodes the actual mask back
  to its exact five-row text by sampling all 5x7 cell centres. Pillow does not
  run GSUB, so this test makes a temporary test-only copy with private-use cmap
  entries pointing at the state glyphs; the published font is untouched. As a
  separate sanity check, the state-0 glyph also rasterized without error at 10,
  12, 18, 24, 36, 48, 72, 100, and 200 px in both modes.
- **CoreText raster on macOS:** `coretext_raster.swift` shapes real text with
  CoreText at 100 px/em, writes PNGs, and the test decodes the PNGs at the cell
  centres. For the colour font, every filled cell must equal the exact palette
  colour for its row and every empty cell must be white; for the plain font,
  the same readout must decode with zero chromatic pixels. It also checks that
  CoreText's glyph IDs match HarfBuzz and that widths are 840 px (`^`,
  `^w..`, `^wwww`), 904 px (`^wwwww`, with the trailing `w`), and 840 px for
  plain `^w..`.

Observed on **2026-12-23** in a private temporary directory: Python 3.15.3,
fontTools 4.69.1, uharfbuzz 0.57.0, Pillow 13.0.0 (FreeType 2.14.3), Swift
6.4.4, macOS 27.3 (build 26C62). Result: **10 tests ran, 10 passed** (4.8 s).
The five CoreText PNG evidence hashes were:

| Case | Shaped glyphs | Bitmap | PNG SHA-256 |
| --- | --- | --- | --- |
| colour `^` | `state0_0` | 888×498 | `b6d9327419d457fe4610f493cc4bbbe144b7803170944849e287e0c4979e196c` |
| colour `^w..` | `state3_18` | 888×498 | `c03d7539f9e37e653abe33147cfb2541a1576f7e98319ecfcc13a77c787e3a79` |
| colour `^wwww` | `state4_80` | 888×498 | `f546894e1085fc75f1487244cf1cb01ac8db660018de95cfb5cc291e7446e1e9` |
| colour `^wwwww` | `state4_80`, `cmd_119` | 952×498 | `5850620e0cee2f6bb3ff1239e259a0233253a82bd458674989dcb4ec5e340128` |
| plain `^w..` | `state3_18` | 888×498 | `068b4ade7785885aa51528699307cbf1723d750aa7234d8706a209cb6fa5df25` |

These are shaper/rasterizer tests, not editor tests. They establish that the
outlines, digits, and palette meet the expected state; they do not establish
full-game, cross-editor, or long-run compatibility.

## Manual verification in unmodified TextEdit

This is the standalone editor check. Use a fresh temporary directory, and
remove the test font and test documents when finished. Do not install two
different builds under the same family name at once.

1. Build both fonts as in **Build** above. Quit TextEdit if it is already open.
2. Make the colour font available to TextEdit. For a manual check, double-click
   `"$WORK/display.ttf"` and install it temporarily in Font Book (or copy it to
   `~/Library/Fonts/` and relaunch TextEdit; if the family does not appear in
   TextEdit's font panel, use Font Book). The font's family is **Motion Display
   Diagnostic**, style **Regular**, PostScript name `MotionDisplayDiagnostic`.
   For the fallback check later, remove the colour font first and make
   `display-plain.ttf` available the same way.
3. Open a new TextEdit document. Choose **Format ▸ Font ▸ Show Fonts** (⌘T),
   select **Motion Display Diagnostic / Regular**, and set a size around
   28–36 pt so the pixel lettering is comfortable. Close the Fonts panel.
4. Type exactly `^` and pause. The caret should be followed by a five-row
   `T0/4 DIAGNOSTIC` readout (`X +1056.0000`, `Y -3616.0000`,
   `MX +0.00000`, `MY +0.00000`). The single glyph is much wider and taller
   than an ordinary character; that is expected.
5. In the same document, type `w`, then `.`, then `.`, pausing after each key.
   The readout should be replaced in place at every keystroke:

   | After typing | Header | `X` | `Y` | `MX` | `MY` |
   | --- | --- | --- | --- | --- | --- |
   | `^` | `T0/4 DIAGNOSTIC` | `+1056.0000` | `-3616.0000` | `+0.00000` | `+0.00000` |
   | `^w` | `T1/4 DIAGNOSTIC` | `+1055.9997` | `-3615.2188` | `-0.00029` | `+0.70799` |
   | `^w.` | `T2/4 DIAGNOSTIC` | `+1055.9994` | `-3614.5108` | `-0.00027` | `+0.64162` |
   | `^w..` | `T3/4 DIAGNOSTIC` | `+1055.9991` | `-3613.8692` | `-0.00026` | `+0.58145` |
   | `^s..` | `T3/4 DIAGNOSTIC` | `+1056.0008` | `-3618.1309` | `+0.00020` | `-0.58148` |
   | `^wwww` | `T4/4 DIAGNOSTIC` | `+1055.9972` | `-3608.8864` | `-0.00099` | `+2.45802` |

   So `^` → `^w..` must change the tick from 0 to 3, `Y` by about 2.13 units,
   and `MY` from zero to a positive `+0.58145`; this is the visible change.
6. Press Backspace once after `^w..`: the text is `^w.`, so the readout should
   return to the `T2/4` row above. This checks that editing re-runs shaping
   rather than leaving a painted bitmap behind.
7. In a fresh document, type `^wwwww`. After the fourth `w` the readout is the
   `T4/4` row; the fifth `w` cannot transition and stays to its right as a
   small literal `w`. In another fresh document type `^z`: the readout is
   followed by a literal `?`. Type `w..` with no caret: you should see three
   small command glyphs `w..`, not a diagnostic. Type `^....`: the readout is
   `T4/4` with the original position and zero momentum, showing that idle ticks
   still advance the tick count.
8. To check readable fallback, remove the colour font from `~/Library/Fonts/`
   or Font Book, quit and reopen TextEdit, make `display-plain.ttf` available,
   and repeat step 5 in a fresh document. The same five rows must appear in the
   document's normal text colour. If TextEdit has "Show invisible characters"
   on, turn it off so ligature/control marks do not clutter the check.
9. Clean up: close the test documents without saving, remove the test font(s)
   from Font Book or `~/Library/Fonts/`, relaunch TextEdit (or confirm the
   family no longer appears), and delete `"$WORK"`.

### What was actually done in TextEdit, and what was not

An RTF-based GUI check **was** performed on 2026-12-23 with the unmodified
system `/System/Applications/TextEdit.app` (version 1.21, macOS 27.3 build
26C62). No Accessibility or Automation permission was used, granted, or
prompted, no global editor preference was changed, and the clipboard was not
read or written.

Method: a fresh temporary copy of each built font was placed at
`~/Library/Fonts/MotionDisplayDiagnostic.ttf` (the directory did not exist and
was created only for this test) and registered for the session with CoreText's
`CTFontManagerRegisterFontsForURL(.session)` from a temporary Swift helper. A
269-byte temporary RTF whose font table named `MotionDisplayDiagnostic` at
32 pt contained two paragraphs, `^` and `^w..`. It was opened with
`open -n -a TextEdit`; after three seconds the TextEdit window
(`sample.rtf`, 586×488 points) was captured with `screencapture -x -l`.

Observed result in both builds: the window showed two complete readouts, first
`T0/4 DIAGNOSTIC` with `X +1056.0000`, `Y -3616.0000`, `MX +0.00000`,
`MY +0.00000`, then `T3/4 DIAGNOSTIC` with `X +1055.9991`, `Y -3613.8692`,
`MX -0.00026`, `MY +0.58145`. This confirms that unmodified TextEdit applied
the GSUB ligatures and drew the visible state change in its own dark-mode
document window.

- Colour build screenshot: 1264×1068 PNG, SHA-256
  `b8c99516694e40138ac064ac3e71bac83aa1dbd2f0ac13abee75e74a0d03a6e8`;
  the document area contained 60,901 non-background pixels, with 13,549
  teal-ish, 23,030 blue-ish, and 22,192 red-ish pixels by simple channel tests.
  The header, position rows, and momentum rows were visibly teal, blue, and red
  on the dark page.
- Plain build screenshot: 1264×1068 PNG, SHA-256
  `ae7b74e8b498f55eea3e5c772a74eb3310f724a276462e744869705933cba574`;
  69,229 non-background pixels and zero teal-ish, blue-ish, or red-ish pixels in
  the same document-area test. All five rows were light monochrome text.
- Cleanup after each run: the session helper reported `UNREGISTERED true`; the
  temporary font file and the then-empty `~/Library/Fonts` directory were
  removed; the newly launched TextEdit process was terminated and `pgrep -x
  TextEdit` returned no remaining process; a fresh CoreText lookup of
  `MotionDisplayDiagnostic` returned `Helvetica`. No test font remains.

**Not actually done:** key-by-key typing, Backspace, or font-panel selection in
TextEdit was not automated. On this machine `AXIsProcessTrusted()` was `false`,
and after TextEdit was running `AEDeterminePermissionToAutomateTarget(...,
askUserIfNeeded: false)` returned `-1744` (`errAEEventWouldRequireUserConsent`)
for the preflight event. I did not send synthetic key events, did not invoke
AppleScript/System Events, and did not ask for consent. The GUI evidence above
therefore proves rendering of pre-typed `^` and `^w..` in normal TextEdit
through a temporary RTF and test font, but live typing and editing behavior
remain to be checked manually with the steps above. One practical note from
the attempt: session-registering a font directly from the temporary work
directory did not render in TextEdit (it showed missing-glyph boxes), whereas
placing the temporary font in `~/Library/Fonts` before session registration
did; use the normal user Fonts location or Font Book for manual testing.

## Limitations

- Only the committed four-tick, ground-level, fixed-facing, unobstructed
  movement region is shown. There is no collision, gravity, turning, combat,
  enemies, doors, pickups, drawing, or long-run state.
- The readout is produced when the font is built from the state sidecar; the
  editor only performs the existing GSUB state choice and draws static glyphs.
  It is not an in-editor arithmetic or gameplay engine.
- Coordinates are decimal renderings of signed 16.16 values. Values are rounded
  for display (four position decimals, five momentum decimals); the sidecar and
  GSUB state remain the raw integers.
- Passing tests here do not establish general editor, platform, or full-game
  compatibility.
