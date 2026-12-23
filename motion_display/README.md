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

This directory also holds reusable **prepared-RTF** probes for checking the
separate integrated E1M1 font from `view_font/` in unmodified TextEdit. That
section records exactly what was observed in the editor, what was not tested
(live typing, paste, and editing), and why. The integrated font remains owned
by `view_font/`; these probes only read it and build it into temporary output.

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
6.4.4, macOS 27.3 (build 26C62). Result: **10 tests ran, 10 passed** (about 5 s).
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

## Integrated E1M1 viewport in TextEdit (prepared RTF, not typing)

The separate committed builder `view_font/integrated.py` compiles movement and
the 32-column E1M1 viewport into one font (family **E1M1 Integrated Probe**,
Regular, PostScript `E1M1IntegratedProbe`). The scripts in this directory can
check that font in the normal system TextEdit **without editing `view_font/`**.
This check is deliberately labelled as **prepared RTF host rendering**. It is
not evidence of live typing, paste, editing, or gameplay.

### Reusable editor probes

- `motion_display/textedit_probe.py` renders one prepared RTF in a freshly
  launched TextEdit instance and captures its window. Before doing anything it
  refuses to run if any TextEdit process is open, if
  `~/Library/Fonts/<PostScriptName>.ttf` already exists, or if any target
  RTF/PNG/`evidence.json` path already exists. It claims the Fonts directory
  only when it creates it, creates the temporary font with
  `O_CREAT|O_EXCL` (plus `O_NOFOLLOW` where available), and records the
  device/inode from `fstat`. It registers that exact file with CoreText at
  session scope, then asks AppKit's `NSWorkspace.open(...,
  createsNewApplicationInstance: true)` for a **new** TextEdit instance. A
  helper process holds that returned `NSRunningApplication` object. The probe
  accepts only a layer-0 window whose `kCGWindowOwnerPID` equals the returned
  PID **and** whose title exactly equals the prepared RTF filename.
  Cleanup sends a line to the helper, which calls normal `terminate()` on that
  held instance and waits for `isTerminated`; there is no PID scanning, no
  signal, and no forced SIGKILL fallback. If termination is not confirmed the
  probe reports failure and leaves the instance alone. It then unregisters the
  font, unlinks the temporary font only if the path still has the recorded
  device/inode, and removes `~/Library/Fonts` only if it created that empty
  directory. RTF, PNG placeholder, and `evidence.json` are claimed with
  exclusive creation so existing evidence is never overwritten. It never
  sends keyboard events or AppleEvents, never uses the clipboard, and never
  changes app preferences.
- `motion_display/check_integrated_textedit.py` refuses a non-empty `--out`
  directory, builds `view_font/integrated.py` read-only in a private temporary
  directory, publishes the font into `--out` with `O_CREAT|O_EXCL`, and runs
  the probe three times (a two-paragraph 256 pt `^w` / `^w..` document and
  separate 512 pt `^w` and `^w..` documents). It reads all 32 wall intervals
  per column back out of the 512 pt screenshots and compares them with
  HarfBuzz shaping of the generated font. It aborts if any probe reports an
  unclean exit or unconfirmed cleanup.
- `motion_display/editor_host.swift` provides the small CoreText/CoreGraphics
  helpers for session font registration, font lookup, window listing, and
  no-prompt trust/AppleEvents preflights.

Run the integrated check from the repository root with the same temporary
environment as above:

```sh
PYTHONDONTWRITEBYTECODE=1 "$WORK/venv/bin/python" \
  motion_display/check_integrated_textedit.py --out "$WORK/integrated-check"
```

For a single prepared RTF:

```sh
PYTHONDONTWRITEBYTECODE=1 "$WORK/venv/bin/python" motion_display/textedit_probe.py \
  "$WORK/e1m1-integrated.ttf" --out "$WORK/textedit-one" \
  --ps-name E1M1IntegratedProbe --family "E1M1 Integrated Probe" \
  --line '^w..' --size-pt 512 --background white --name prepared-wdots-512pt
```

Both commands need macOS, Swift, screen-capture permission, `fonttools`,
`uharfbuzz`, and `pillow`; the integrated check also needs the repository's
`DOOM1.WAD`, DOOM source tables, and BSP modules used by `integrated.py`.

### Evidence actually observed (2026-12-23)

Environment: macOS 27.3 (build 26C62), unmodified system TextEdit 1.21, Swift
6.4.4, Python 3.15.3, fontTools 4.69.1, uharfbuzz 0.57.0. The probe reported
`AXIsProcessTrusted=false` and `CGPreflightScreenCaptureAccess=true`; after
TextEdit was running, `AEDeterminePermissionToAutomateTarget(...,
askUserIfNeeded: false)` returned `-1744`
(`errAEEventWouldRequireUserConsent`). No consent was requested.

The current `view_font/integrated.py` at test time printed:

```text
ticks=4 graph_states=121 coordinates=81 selectors=2592 outlines=167 bytes=74596
```

and produced a 74,596-byte font with SHA-256
`91acb162d06a2c6c707969a6e989d092b59cc2e8ecdcf29f2367875e71e2fa69`. The
`view_font/integrated.py` source used for that build has SHA-256
`0bfd1c5ffb12238ba8d07ad6d55fa24d5f13672b0bbbdd2aae64c4a9ed5328af`. (These
are the observed numbers from the sector-portal version present in
`view_font/` during this run, not the older 58-outline values quoted in the
earlier view-font README text.) Running the view-font suite read-only at the
same time also passed: `HarfBuzz prefixes=341`, `CoreText prefixes=341`,
`changed_columns=26`, `engine_oracle prefix_checks=34`, and offscreen
`CoreText bitmap ... differing_pixels=1456`.

The probe created `~/Library/Fonts/E1M1IntegratedProbe.ttf` with exclusive
open (recording device 16777231 and inodes 2384762, 2384794, and 2384832 for
the three runs), opened prepared RTFs (no text was typed or pasted) through
`NSWorkspace.open` with new-instance creation, and captured only a layer-0
window whose owner PID and title matched the helper-held
`NSRunningApplication` and the prepared RTF filename. Observed results:

| Prepared RTF | Font size | Screenshot size | PNG SHA-256 |
| --- | --- | --- | --- |
| `prepared-w-vs-wdots.rtf` (`^w`, then `^w..`) | 256 pt | 1264×1068 | `b438930c07f9ec90581f9bb99a93f90f9e7bbf7633e63de1b32fa2f1cb049c5b` |
| `prepared-w-512pt.rtf` (`^w`) | 512 pt | 1264×1068 | `a0e4cb11e91a114446f95ae43dc8802dca3d1fe1ddc2d5dc0cd36283412477da` |
| `prepared-wdots-512pt.rtf` (`^w..`) | 512 pt | 1264×1068 | `93861997fb8b09f95d9470a6fd73e1e55cc43c32a1ea37e96b9541d6fbd3ad73` |

Each captured layer-0 TextEdit window was named `prepared-*.rtf` and reported
bounds of 588×490 points; the helper returned owned PIDs 92109, 92124, and
92143 (window IDs 5945, 5949, and 5951), which exactly matched the captured
window owner PIDs. The 512 pt windows show TextEdit's vertical scroller, which
is why those screenshot hashes changed from the earlier `open -n` capture;
viewport geometry and decoded columns are unchanged.

- TextEdit showed both viewports in full colour in the combined 256 pt window
  and showed visibly different first-person columns between the top (`^w`) and
  bottom (`^w..`) viewports. Each viewport is only 1 em wide by 0.5 em tall, so
  it is tiny at normal text sizes; 256–512 pt is needed for inspection.
- The two 512 pt TextEdit screenshots differ in **4,672 pixels inside the
  1024×512-pixel viewport** (7,151 pixels across the whole captured window).
- Decoding the TextEdit screenshots at 512 pt (one pixel per font unit)
  recovered **all 32 columns with zero mismatches** against the HarfBuzz-shaped
  `wall_*` glyph contours for both inputs. Eighteen columns per input contain
  multiple wall intervals (portal openings); all intervals were decoded and
  matched, not just a single silhouette per column.
- `^w` and `^w..` differ in **26 of 32 columns**: `[1, 4, 5, 6, 7, 8, 9, 10, 11,
  12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 29]`
  (zero-based from the left). The most visible changes include column 4, whose
  wall interval changes from `(213, 288)` to `(161, 328)`, and column 27, from
  `(183, 327)` to `(161, 328)`; the remaining changed columns mostly shift
  their wall openings/tops by one font unit. At 256 pt some one-unit changes
  round to the same screenshot pixel, so the combined screenshot visibly
  differs in fewer columns than the 26-column shaping result; the 512 pt pair
  resolves them.
- Cleanup after each of the three launches reported normal termination of the
  exact held instance: `owned_app_termination: {attempted: true, pid:
  92109/92124/92143, terminateRequested: true, isTerminated: true}`. Each run
  also reported `UNREGISTERED true`, `temporary_font_removed: true` with note
  `unlinked only after device/inode matched`, `fonts_dir_removed: true`,
  `lookup_after_unregister: ["Helvetica", "Helvetica"]`, and `cleanup.ok:
  true`. No signal, SIGKILL, or PID-based fallback was sent to TextEdit, and no
  test font or TextEdit process remained.
- Boundary checks of the ownership rules: pointing the probe at an existing
  evidence sentinel (`evidence.json` containing `USER-SENTINEL`) exited 1
  without modifying it; placing a competing
  `~/Library/Fonts/E1M1IntegratedProbe.ttf` sentinel exited 1 without
  modifying or deleting it. Reusing the non-empty evidence directory with
  `check_integrated_textedit.py` exited 1 (`refusing to reuse non-empty
  evidence directory`).

Evidence files (temporary, not checked in) were written under the current
session's
`/private/var/folders/m4/t01232h92j912dnvygqlk0440000gn/T/opencode/motion_display_work/integrated/final_owned/`:
`summary.json`, `combined256/prepared-w-vs-wdots.png`,
`w512/prepared-w-512pt.png`, `wdots512/prepared-wdots-512pt.png`, and their
`evidence.json` files and RTFs. The temporary font built there has the SHA-256
above; the three RTFs are 370, 302, and 304 bytes respectively and contain only
the prepared text, font table, and paragraph controls.

### What this does and does not establish

**Actually observed:** unmodified TextEdit loaded the generated integrated
font, applied its GSUB transitions to pre-entered `^w` and `^w..`, and drew two
different, non-blank, colour COLRv0 viewports whose screenshot columns match
the shaped font outlines exactly at 512 pt. This is host rendering of those two
bounded results.

**Not tested here:** key-by-key typing, retyping a fresh window, paste, live
Backspace, cursor movement inside a ligature, or editing across a state change.
AX is untrusted and the AppleEvents preflight says consent would be required,
so the probe did not generate key events, drive System Events, or trigger a
permission dialog. The prepared RTF check therefore must not be reported as an
actual interactive editing test.
Also not established: gameplay, collision, actors, doors, firing, turning,
variable heading, more than four commands, line wrapping, or cross-platform
behaviour. The viewport is a static visual computed by GSUB for one bounded
input state; two different screenshots are not evidence that a game can be
played.

### Manual typing check for the integrated font

1. Build the font to a temporary path with `PYTHONDONTWRITEBYTECODE=1
   "$WORK/venv/bin/python" view_font/integrated.py "$WORK/e1m1-integrated.ttf"`.
   Quit TextEdit first, then make the font temporarily available using Font
   Book (or copy it to `~/Library/Fonts/` and relaunch TextEdit).
2. Open a new TextEdit document, select **E1M1 Integrated Probe / Regular**,
   and set the size to **512 pt** (preferred for one viewport; use 256–320 pt
   if comparing two lines in one window). Type exactly `^w` and pause: one
   coloured 32-column viewport should appear, 1 em wide by 0.5 em tall.
3. Type `.` and pause, then type `.` again. After the second dot the viewport
   should change to the `^w..` view; the two 256 pt rows above are the prepared
   reference, and 26 columns must differ as listed above. In particular,
   column 4 changes from the shorter wall interval `(213, 288)` to the taller
   `(161, 328)`, so the left wall block becomes taller and extends one column
   further left toward the floor.
4. Press Backspace once (text `^w.`): the viewport should update again; press
   Backspace once more (`^w`): it should match the original `^w` view. Use
   fresh documents for `^` and `^wwww` to compare other bounded states; a fifth
   command (`^wwwww`) is not simulated and should remain a small visible marker
   after the viewport.
5. Clean up: close the test document without saving, remove the test font from
   Font Book or `~/Library/Fonts/`, reopen TextEdit or confirm the family is
   gone, and delete `"$WORK"`.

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
