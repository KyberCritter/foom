# Bounded E1M1 Line-151 Collision Predicate in GSUB

This is a **source-only experiment**, not a playable font or a general DOOM
collision port. It compiles an exact fixed-point, single-door candidate move
predicate into stock OpenType GSUB `liga` lookups.

## Fixture and encoding

`model.py` reads the local `DOOM1.WAD` (E1M1 linedef 151, a nonblocking
two-sided vertical normal door line between sector 3 and sector 4) and player
and door constants from `DOOM/linuxdoom-1.10/info.c` and `p_doors.c` at build
time:

- Fixed-point `x` range: `[97517568, 100663295]` (`line_x - 3*radius` to
  `line_x - 1`, where `line_x = 100663296` and `radius = 1048576` =
  `16*FRACUNIT`)
- Contact boundary: `x = 99614720` (`line_x - radius`)
- Fixed Y midpoint: `-163577856` (stays away from both ends of line 151)
- Integer door sector-4 ceiling height range: `[0, 68]` (`floor = 0`,
  `player_height = 56`, `max_ceiling = 68`)

Inputs encode the raw 32-bit unsigned `x` word and 7-bit integer ceiling height
as MSB-first bit characters:

```text
^ + 32 chars in {'a': 0, 'b': 1} + 7 chars in {'c': 0, 'd': 1}
```

With `liga` enabled, shaping reduces the 40-character run to one decision
glyph:

- `accept`: in range, and either `x <= contact_boundary` or `height - floor >= player_height`
- `reject`: in range, `x > contact_boundary`, and `height - floor < player_height`
- `unsupported`: `x` or `height` outside the fixture bounds

`build.py` emits 1,115 glyphs (33,808 bytes with the local WAD). Lookups
`X0`–`X31` track three-way `<`/`=`/`>` comparison states against `min_x`,
`contact_boundary`, and `max_x`; `XClass` collapses those into a position
class; `H0`–`H6` track comparisons against `floor + player_height` and
`max_ceiling`; `Result` emits `accept`, `reject`, or `unsupported`.

## Build and test

Use Python with `fontTools` and `uharfbuzz` installed (for example
`editor_linux/.venv/bin/python`). Build only to a temporary path; generated
fonts embed local WAD-derived thresholds and must not be committed.

```sh
PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python collision_font/build.py /tmp/collision.ttf
PYTHONDONTWRITEBYTECODE=1 CLANG_MODULE_CACHE_PATH=/tmp/swift-cache editor_linux/.venv/bin/python collision_font/test.py
```

`test.py` builds the font twice in a temporary directory to verify
reproducibility, compiles `native.c` against unmodified local DOOM object files
built by `oracle/build`, checks HarfBuzz against `model.decide` across
boundary, interior, door-height, and out-of-range cases (and checks `liga=0`
stays unreduced), checks every in-range case against native `P_TryMove`, and on
macOS checks that CoreText produces identical glyph IDs to HarfBuzz.

Observed run on macOS arm64:

```text
PASS: reproducible font (33808 bytes, 1115 glyphs); fixture x=[97517568, 100663295] contact=99614720 height=[0, 68] player_height=56
PASS: HarfBuzz matches model on 284 cases (accept=158, reject=76, unsupported=50); liga=0 stays unreduced
PASS: native DOOM P_TryMove matches model and HarfBuzz on 234 in-range cases
PASS: CoreText matches HarfBuzz glyph IDs on all 284 cases
```

## Limits

- Covers one vertical, axis-aligned, two-sided normal door linedef (E1M1 line
  151) at its midpoint only. No other lines, Y motion, angles, endpoints,
  one-sided walls, steps, dropoffs, blocking actors, or dynamic movement.
- `native.c` is a controlled test harness that places the player at a fixture
  origin and directly overrides `sectors[4].ceilingheight` to test `P_TryMove`.
  It is not a gameplay run or a claim about legal teleportation.
- Door height is encoded as a 7-bit integer (`0..127`), not fractional 16.16
  fixed-point height.
- Tested via HarfBuzz and CoreText shaping APIs only, not in an ordinary text
  editor. Disabling `liga`, splitting runs, or supplying malformed inputs is
  unsupported.
- No WAD-derived `.ttf` binary is checked in or assumed redistributable.

## Provenance and licensing

Independent code and docs here are Copyright (c) 2026 Scott Ratchford under
`LICENSE` (MIT). `native.c` links at test time against local id Software DOOM
1.10 sources under `DOOM/` (GPLv2; see `DOOM/LICENSE.TXT`). Local `DOOM1.WAD`
SHA-256: `1d7d43be501e67d927e415e0b8f3e29c3bf33075e859721816f652a526cac771`.
