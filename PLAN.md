Play actual DOOM with the supplied demo episode by selecting a font in an ordinary text editor. A dedicated viewer, plug-in or custom shaper would fail this requirement.

# In scope

- A player must be able to finish E1M1 from the start through the exit, with working enemies, combat, doors and pickups. Later maps are beyond the minimum.

- The same font must support a complete run in unmodified editors across operating systems and multiple text shaping engines.

- Use basic keyboard controls, a small color palette and no sound. Controls can be hard-coded. Saves and settings are optional.

- Typed commands advance the simulation. An idle command lets time pass without new player input. For example, `w..` could mean one forward tick and two idle ticks.

- Distribute a ready-to-install font with the supplied DOOM1.WAD demo included. Players need no separate download or build step.

- Keep the project GPL-compatible. Credit Scott Ratchford and use MIT for original work where possible. Preserve upstream licenses and credits.

# Research strategy

If a technique fails, investigate other ways to compute inside a font that work in ordinary editors. Record the limit, test inputs and affected editors. Keep the same gameplay and compatibility requirements throughout.

# Feasibility

The examples in computational-fonts.md compute from a run of text. Typing supplies a clock, but the font still needs to reconstruct the world and draw a frame within the editor’s limits. [TrueType permits glyph caching and storage resets](https://learn.microsoft.com/en-us/typography/opentype/spec/ttch01#glyph-programs-and-persistence). No reliable way to run the full engine in an ordinary editor has been established.

**Proposed first test.** Compare the font’s position and momentum after `w..` and other input sequences with the supplied engine on E1M1. Retype or paste the same commands into a fresh document and check for identical results. This tests one part of the simulation. A scripted sequence of frames cannot establish playability.

## Ideas from Geist Proof

**Keep a tag for every tick.** The Geist Proof section of computational-fonts.md describes how hidden word tags let rules skip letters. Test a hidden command tag for each character, with separate helper glyphs for state. Use `IgnoreMarks` to skip helpers while scanning commands. In `w..f`, all four ticks must survive because enemies can move during both idle ticks.

**Compile static map data.** Test whether E1M1’s existing spatial partition tree can be translated into lookup rules that identify the player’s subsector. Compare results with the engine near boundaries. Moving doors and actors still require live state.

**Check intermediate results.** Geist Proof encodes counts in glyph widths. A test harness could measure the tick count to catch dropped commands across editors. Width alone cannot feed state back into the next edit. Keep measurement code outside gameplay.

**Other candidates.** Compare [Graphite arithmetic](https://github.com/silnrsi/graphite/blob/master/src/inc/opcodes.h) and [Apple state tables](https://developer.apple.com/fonts/TrueType-Reference-Manual/RM06/Chap6morx.html) if OpenType lookups fall short. A result limited to one shaping engine would still need a second compatible path in the same font.

# Distribution

**Release condition.** Confirm permission for the exact bundled format before public distribution. Include the corresponding source, build scripts and license notices with the release. A source-only package would leave the requested deliverable incomplete.

The [DOOM engine license](https://github.com/id-Software/DOOM/blob/master/LICENSE.TXT) is GPLv2. Use MIT for independent original work credited to Scott Ratchford where possible. The [shareware terms](https://sources.debian.org/src/doom-wad-shareware/1.9.fixed-4/debian/copyright/) restrict changes to game data. Permission to distribute E1M1 converted into font rules and glyphs remains unconfirmed.
