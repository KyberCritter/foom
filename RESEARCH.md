# FOOM feasibility log

The acceptance criteria are in [PLAN.md](PLAN.md). A shaping-engine test shows
what happened to a string passed to the engine. An editor test must also show
that the app preserves the command history while typing, editing, and wrapping.
Neither kind of test alone establishes a playable E1M1 run.

## Candidate execution paths

| Path | What it can test | Known constraint |
| --- | --- | --- |
| OpenType GSUB | Replay typed commands from a shaping run, with helper glyphs carrying intermediate values | A new shaping run cannot see the previous run's state. Measure usable run length and replay cost in each target editor. |
| TrueType glyph programs | Compute the outline of one glyph | [OpenType permits glyph caching and storage resets](https://learn.microsoft.com/en-us/typography/opentype/spec/ttch01#glyph-programs-and-persistence). State written by one glyph is unsuitable for replay across editors. |
| Apple AAT `morx` | Scan glyphs with an [extended state table](https://developer.apple.com/fonts/TrueType-Reference-Manual/RM06/Chap6morx.html) | Evaluate as an Apple layout path; a second path is still needed for editors that do not support AAT. |
| Graphite | Evaluate [arithmetic in shaping rules](https://github.com/silnrsi/graphite/blob/master/src/inc/opcodes.h) | Requires a Graphite-enabled host. An arithmetic test would not establish compatibility with default OpenType editors. |

## E1M1 subsectors

The [finite BSP experiment](bsp/README.md) shaped 3,016 sampled E1M1 coordinates
in HarfBuzz. The result matched the original DOOM routine at every sample, and
the samples reached all 237 subsectors. Another 2,360 comparisons checked
individual partition decisions near boundaries. Each font input represents a
whole sampled coordinate pair, so the result establishes a baseline for BSP
tests; the font does not traverse the tree or accept positions between samples.
Editor behavior was not measured in this experiment.

## Release evidence

The supplied [id Software engine source](https://github.com/id-Software/DOOM)
has a GPLv2 license. The WAD is separate game data, not covered by that engine
license.

Debian's [shareware WAD copyright file](https://sources.debian.org/src/doom-wad-shareware/1.9.fixed-4/debian/copyright/)
quotes John Carmack's clarification that the shareware WAD is freely
distributable. The same file says Debian made no changes other than
decompressing it and reproduces the license's restriction on modifications,
translations, and derivative works. The [Debian source tarball](https://deb.debian.org/debian/pool/non-free/d/doom-wad-shareware/doom-wad-shareware_1.9.fixed-4.debian.tar.xz)
contains the same notice at `debian/copyright`. This supports redistribution of
the unmodified data; it does not establish permission for E1M1 compiled into
font glyphs and rules. Permission covering that release format is still needed.
