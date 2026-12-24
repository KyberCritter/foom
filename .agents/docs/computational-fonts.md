# How Shellvetica, Geist Mono Highlight, and Geist Proof compute with fonts

Shellvetica interprets a shell-like command transcript and draws the output under it. Geist Mono Highlight classifies source code and paints the letters according to their predicted roles. Geist Proof annotates prose with spelling and grammar diagnostics. All three use the same mechanism as ordinary OpenType ligatures. The text shaper applies ordered rules to a buffer of glyph IDs, so one rule can produce intermediate glyphs that carry information into later rules. Shellvetica uses those intermediates for command and session state. Geist Mono Highlight uses them to evaluate a compact learned model. Geist Proof uses them to tag words and match grammar patterns. [Shellvetica demo](https://eieio.games/shellvetica/) · [Geist Mono Highlight demo](https://geist-mono-highlight.vercel.app/) · [Geist Proof demo](https://geist-proof.sam.ink/) · [OpenType GSUB specification](https://learn.microsoft.com/en-us/typography/opentype/spec/gsub)

## What actually executes

1. The application supplies a **shaping run**, a segment of text the layout engine can shape together. Font fallback, style changes, script or direction changes, and line processing can put boundaries between runs.
2. The shaper maps Unicode characters to initial glyph IDs with `cmap`. It then applies the selected **GSUB** lookups in order. A lookup can replace one glyph with another, expand one glyph into several, collapse several into one, or match surrounding glyphs to decide what to replace. A type 8 lookup scans in reverse, so later characters can influence earlier ones.
3. **GPOS** adjusts advances and positions. For example, a glyph can have zero horizontal advance while its ink is drawn below and to the right of the current line.
4. **COLR** tells the renderer which outlines and palette slots to paint. **CPAL** supplies the colors. The app still owns the original characters, including the text returned by a textarea's value or ordinary text copy.

A font can give a glyph no outline and zero advance, then use its ID to represent a token, a number, or a mode. Expanding a character into the original glyph plus several of these helpers creates temporary storage. Later lookups recognize the helpers and rewrite them. The shaping engine executes its usual lookup machinery on font data. The logic lives in the sequence of rewrites. [OpenType GSUB](https://learn.microsoft.com/en-us/typography/opentype/spec/gsub) · [OpenType GPOS](https://learn.microsoft.com/en-us/typography/opentype/spec/gpos) · [OpenType COLR](https://learn.microsoft.com/en-us/typography/opentype/spec/colr)

## Shellvetica

### From transcript to screen

The demo is a native textarea with a CSS font face. Its HTML contains no script. Start with `$ ` and use a space followed by a literal backslash to end each command. That delimiter stays inside the run as ordinary characters and gives the font a chance to interpret it and draw the next prompt. In the tested font, type the second command after the delimiter without typing another dollar sign. [Demo HTML](https://eieio.games/shellvetica/) · [Demo CSS](https://eieio.games/shellvetica/style.css?v=245fe87c) · [Released TTF](https://eieio.games/shellvetica/Shellvetica.ttf?v=0d81a304)

Enter this as one line:

```text
$ echo hi > a \ cat a \
```

The second command renders `hi`. In a fresh run, `$ cat a \` renders `cat: a: No such file or directory`. The file `a` is simulated state built from the transcript during shaping. Reshaping the same transcript reconstructs the state. A separate run starts fresh, which is why a real Enter can break the session. The host application's filesystem and shell are outside this computation. An unfinished `$ echo hi` already produces output glyphs in HarfBuzz because layout reevaluates the current text as you type. [Demo entry instructions](https://eieio.games/shellvetica/)

### What the binary and trace show

- The released font has **43,950 glyphs** and **11,217 GSUB lookups**, of which **9,633** are listed under `calt` (contextual alternates). After unwrapping extension lookups, the table contains 8,500 chained contextual lookups, 824 reverse-chained lookups, 1,300 one-to-many lookups, 446 single substitutions, and 147 ligature lookups. The TTF has zero per-glyph TrueType instructions and no `fpgm`, `prep`, or HarfBuzz Wasm table.
- In the example above, the first `calt` pass grows the 23 input characters to 122 glyphs. Its output begins with helper names such as `ORG`, `N.0` and, later in the buffer, `CWD.5`. Subsequent snapshots contain token-like glyphs such as `T.c` and `T.a`. The buffer peaks at 436 glyphs. Late substitutions change `S.h S.i` into the visible output glyphs `Sw.h Sw.i`, and the trace ends with 72 glyphs. Setting `calt=0` leaves 23 and removes the shell output. The trace shows the execution path and gives clues about the helper glyphs, such as a likely current working directory field in `CWD.5`. [Released TTF](https://eieio.games/shellvetica/Shellvetica.ttf?v=0d81a304)
- In the final result, `Sw.h` and `Sw.i` have zero horizontal advance, a vertical offset of −1,070 font units, and horizontal offsets one 150-unit cell apart. That gives the display an output row even though the textarea still contains one line. The demo also has an Apple-specific CSS branch with its own layout and `ss01` setting. [Released TTF](https://eieio.games/shellvetica/Shellvetica.ttf?v=0d81a304) · [Demo CSS](https://eieio.games/shellvetica/style.css?v=245fe87c)

This is a bounded interpreter built out of glyph rewrites. It can recognize variable-length patterns and carry state forward, but its work depends on the supplied text, the font's finite set of passes, and the shaper's buffer and work limits. The demo documents problems with long sessions and Safari. The approach fits a small transcript-driven display, such as a toy command language whose state can be reconstructed from its input. An ordinary shell, editor, or workflow tool should keep its real state and side effects in the application and use the font for display. [Shellvetica demo](https://eieio.games/shellvetica/)

## Geist Mono Highlight

### How the font evaluates the model

The upstream gpu-lexer splits source into word runs, whitespace, newlines, and individual symbols. It embeds features about each part, uses context from both directions, then assigns a visual class per part. The public gpu-lexer package runs its model on WebGPU and returns source spans. Shu Ding's font uses a compressed adaptation that the CPU shaper evaluates through OpenType lookups. One model serves every language in the demo. Its labels are approximate, especially when the input is ambiguous or a run breaks the available context. [Project explanation](https://geist-mono-highlight.vercel.app/#engines) · [Upstream architecture](https://github.com/vercel-labs/gpu-lexer/blob/main/architecture.md) · [Upstream model card](https://github.com/vercel-labs/gpu-lexer/blob/main/MODEL_CARD.md)

The font trace for ten input characters, `return "x"`, grows to **152 glyphs** before shrinking back to ten. The standard WOFF2's `rlig` (required ligatures) feature lists **222** top-level lookups. The **3,603** total GSUB lookups include lookups invoked by contextual rules. In the normal Vercel theme, the final glyphs for `return` use palette slot 3, and the quotes and `x` use slot 1. With `rlig=0` in HarfBuzz, the same source returns ordinary glyphs with no color layers. [Standard WOFF2](https://geist-mono-highlight.vercel.app/GeistMonoHighlight.woff2) · [OpenType GSUB](https://learn.microsoft.com/en-us/typography/opentype/spec/gsub)

An independent trace identifies phases consistent with feature extraction, embedding, repeated forward/reverse scans, classification, and cleanup. The upstream recurrence illustrates why that representation works. For one channel, write it as `h_next = a * h_prev + b`, where `a` and `b` depend on the input part. With finite quantized states and input values, a build script can precompute the equivalent transition table `(input, previous_state) → next_state`. GSUB can implement the table by matching the input glyph and a neighboring state glyph, then substituting a new state glyph. A reverse lookup can perform a pass in the opposite direction. This explains how numeric operations can be compiled into rewrites. The exact compressed weights, classifier construction, and correspondence to the current WebGPU architecture are implementation details that the trace alone cannot establish. [Independent binary and shaping trace](https://ai.satyajit.si/articles/geist-mono-highlight) · [Upstream recurrence and classifier](https://github.com/vercel-labs/gpu-lexer/blob/main/architecture.md)

### How it paints and lays out text

- **Color.** GSUB produces role-specific glyphs. COLR paints their outlines with CPAL slots. The `THME` variation axis selects theme glyphs through GSUB FeatureVariations. Its values are 0 for color off, then 1–6 for Vercel, Dracula, One Dark, Monokai, Tokyo Night, and Mono. CPAL has two 48-slot palettes for light and dark. The standard WOFF2 is COLRv0 and chooses the nearest theme. The blending WOFF2 is COLRv1 and supports fractional themes in compatible renderers.
- **Weight.** The current downloads also have a `DPTH` axis (0–100) and actual outline deltas in `gvar`. Depth changes role-specific letter weight with fixed cell advances. The default is 0, and the demo presets the control to 100. The linked TTF also has COLRv1 even though the standard WOFF2 has COLRv0.
- **Line context.** In normal editing, shaping can restart at a visible line boundary. For its read-only cross-line preview, the demo script generally replaces line feeds with U+240A (`␊`) in a display copy and enables the font's positioning behavior. It uses U+2420 for a wrap at a space so inference still sees a space while positioning sees a row break. There is a separate layout path for WebKit. The font uses `ss01` and GPOS lookups under `kern` to place the apparent rows. In the trace, the row step is 1,600 units at 1,000 units/em, matching the preview's 1.6 line height. The demo applies its own preview bounds of 8,192 characters, 160 visible rows and 252 columns. The script preserves the real textarea value and switches back to native editing when appropriate. [Demo usage and limits](https://geist-mono-highlight.vercel.app/#usage) · [Preview script](https://geist-mono-highlight.vercel.app/demo.js) · [Preview stylesheet](https://geist-mono-highlight.vercel.app/preview.css) · [COLR specification](https://learn.microsoft.com/en-us/typography/opentype/spec/colr)

To use the font directly, save the standard WOFF2 beside your stylesheet. Scope the font to code or to a native textarea. An optional dark theme can set `font-palette: dark`.

```css
@font-face {
  font-family: "Geist Mono Highlight";
  src: url("./GeistMonoHighlight.woff2") format("woff2");
}

.code-snippet,
textarea.code-input {
  font-family: "Geist Mono Highlight", monospace;
  font-kerning: none;
  font-variation-settings: "THME" 1, "DPTH" 0;
  font-palette: light;
}
```

Use the visual labels for presentation. When your program needs actual token spans, validation, or reliable multiline state, run a lexer or parser in the application and use its output for styling and other features. [Geist usage](https://geist-mono-highlight.vercel.app/#usage) · [gpu-lexer API](https://github.com/vercel-labs/gpu-lexer)

## Geist Proof

Geist Proof is an independent adaptation of Geist that draws red squiggles for spelling and green squiggles for grammar. The Notes variant also draws a suggested correction or an error label below the word. These are extra glyphs attached to the original text. The demo disables the textarea's native spellcheck. Its JavaScript handles the UI and copies text into a measurement element, while OpenType shaping flags the errors. [Demo](https://geist-proof.sam.ink/) · [Source and build instructions](https://github.com/samschooler/geist-proof) · [Demo script](https://geist-proof.sam.ink/script.js?v=3)

### How it reads a sentence

1. **Tag words.** The build compiles about 104,000 dictionary entries into lookups. During shaping, letter variants are temporarily classified as marks in GDEF. A word gets a hidden glyph in front of it that represents its lexical class and candidate parts of speech. Lookups with `IgnoreMarks` can walk the word tags without stepping through every letter.
2. **Resolve ambiguity.** Some phrase rules run before the tags lose their lexical detail. A trained decision tree of roughly 4,000 leaves then picks parts of speech using up to three words on either side. The build compiles each leaf into a chained contextual rule. The training and dictionary preparation happen before the font is distributed.
3. **Check and simplify.** Handwritten and learned patterns match the tags. In successive passes the font makes intervening modifiers or phrases skippable for later rules. For `The keys to the old cabinet is on teh table.`, this lets a rule see the plural subject `keys` and the singular verb `is` across the intervening prepositional phrase.
4. **Paint the diagnostics.** Cleanup restores the ordinary letters. Each flagged letter also gets a zero-advance squiggle glyph colored through COLRv0 and CPAL. The Notes variant emits smaller, pre-positioned caption glyphs at the start of the flagged word. Their transformed outlines sit below the baseline. The generator increases the font's descent to make room. [Pipeline and training notes](https://github.com/samschooler/geist-proof#passes) · [OpenType generator](https://github.com/samschooler/geist-proof/blob/main/build_proof.py) · [Handwritten syntax rules](https://github.com/samschooler/geist-proof/blob/main/sources/proof/syntax.py)

The released regular WOFF2 has **13,249 glyphs** and **325 total GSUB lookups**, with **45** directly listed under `calt`. Notes has **36,638 glyphs**, **678 total GSUB lookups**, and **50** under `calt`. In HarfBuzz, the diagnostic sentence above produces green layers at clusters 28–29 (`is`) and red layers at 34–36 (`teh`). The regular and Notes variants preserve the same total advance as the plain text for that sample. Disabling `calt` removes all colored layers. [Regular WOFF2](https://geist-proof.sam.ink/GeistProof-Regular.woff2) · [Notes WOFF2](https://geist-proof.sam.ink/GeistProofNotes-Regular.woff2?v=3)

### How the font returns counts through width

Notes has a second output mode. With `ss01` enabled, the last substitution maps ordinary glyphs and visible annotations to blank, zero-advance glyphs. Each spelling marker becomes a blank glyph with **125 units** of advance, and each grammar marker becomes one with **4,000 units**. At 64px and 1,000 units/em, that is **8px** for spelling and **256px** for grammar. The demo copies the text to a separate element, normalizes whitespace to U+202F narrow no-break spaces, and measures the result with CSS container units. CSS divides the width in 8px units by 32 for the grammar count and uses the remainder for spelling. This packed encoding can distinguish 0–31 spelling marks before they carry into the grammar count. The diagnostic sentence measured **4,125 font units** in HarfBuzz, or 264px at the demo's size, encoding one of each. [Width lookup generator](https://github.com/samschooler/geist-proof/blob/main/build_proof.py) · [Demo text preparation](https://geist-proof.sam.ink/script.js?v=3) · [CSS decoder](https://geist-proof.sam.ink/style.css?v=5)

### Use the same approach in your program

Apply the regular web font to a draft textarea or prose element with `font-feature-settings: "calt" 1` and `font-palette: light` or `dark`. Use the Notes web font with more line spacing to show suggestions. Reserve `ss01` for a separate measurement copy. For an app that needs individual issue spans, shape the text explicitly and map the colored glyph IDs back to source clusters. The repository's `proof_marks.py` shows how to do that with the regular font. [Installation and CSS](https://geist-proof.sam.ink/#install) · [HarfBuzz span extractor](https://github.com/samschooler/geist-proof/blob/main/proof_marks.py)

For your own domain, the published generator gives you a starting point for a dictionary, phrase rules, and custom annotation glyphs. The three demos use the same shaping machinery for different outputs. Shellvetica replays commands, Geist Mono Highlight predicts code roles, and Geist Proof compiles a dictionary, a learned tagger, and grammar patterns into diagnostics. Proof's built-in vocabulary can flag unfamiliar terms and lowercase names, and wrapping can separate words that a grammar rule needs to see together. The project's evaluation on the W&I+LOCNESS development set reports 92% recall for spelling edits and 6% for grammar and wording edits. [Project limits and evaluation](https://geist-proof.sam.ink/#misses)

## Build your own computational font

This prototype exercises both techniques. It takes `1+1=` and paints `1+1=2`, with the generated result in red. It recognizes all four pairs of binary digits. The input has four characters. The first pass substitutes an internal glyph at the equals sign to represent the answer. The second pass expands that internal glyph into a normal equals sign and a colored answer glyph. Both emitted glyphs belong to the same source cluster. [fontTools feature compiler](https://fonttools.readthedocs.io/en/latest/feaLib/index.html) · [fontTools color table builder](https://fonttools.readthedocs.io/en/latest/colorLib/index.html)

Install `fonttools` with `python -m pip install fonttools` in a Python environment, save the following as `build.py`, and run `python build.py`. It produces `GlyphMath.ttf` with its own simple grid-drawn glyphs.

```python
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen


patterns = {
    "zero":  ("111", "101", "101", "101", "111"),
    "one":   ("010", "110", "010", "010", "111"),
    "two":   ("111", "001", "111", "100", "111"),
    "plus":  ("000", "010", "111", "010", "000"),
    "equal": ("000", "111", "000", "111", "000"),
}


def draw(pattern):
    pen = TTGlyphPen(None)
    for row, pixels in enumerate(pattern):
        for col, pixel in enumerate(pixels):
            if pixel == "1":
                x, y = 90 + 150 * col, 100 + 150 * (4 - row)
                pen.moveTo((x, y))
                pen.lineTo((x, y + 135))
                pen.lineTo((x + 135, y + 135))
                pen.lineTo((x + 135, y))
                pen.closePath()
    return pen.glyph()


glyphs = {".notdef": draw(())}
glyphs.update({name: draw(pattern) for name, pattern in patterns.items()})
for name in ("zero", "one", "two"):
    glyphs[f"equal.{name}"] = draw(patterns["equal"])
    glyphs[f"answer.{name}"] = draw(patterns[name])

builder = FontBuilder(1000, isTTF=True)
builder.setupGlyphOrder(list(glyphs))
builder.setupCharacterMap({ord(c): n for c, n in zip("012+=", patterns)})
builder.setupGlyf(glyphs)
builder.setupHorizontalMetrics({n: (600, getattr(g, "xMin", 0))
                                for n, g in glyphs.items()})
builder.setupHorizontalHeader(ascent=900, descent=-100)
builder.setupNameTable({"familyName": "Glyph Math", "styleName": "Regular"})
builder.setupOS2(sTypoAscender=900, sTypoDescender=-100,
                 usWinAscent=900, usWinDescent=100)
builder.setupPost()

addOpenTypeFeaturesFromString(builder.font, """
languagesystem DFLT dflt;
languagesystem latn dflt;

feature calt {
    lookup Classify {
        sub zero plus zero equal' by equal.zero;
        sub zero plus one equal' by equal.one;
        sub one plus zero equal' by equal.one;
        sub one plus one equal' by equal.two;
    } Classify;
    lookup Emit {
        sub equal.zero by equal answer.zero;
        sub equal.one by equal answer.one;
        sub equal.two by equal answer.two;
    } Emit;
} calt;
""")
builder.font["CPAL"] = buildCPAL([[(0.9, 0.15, 0.15, 1.0)]])
builder.font["COLR"] = buildCOLR({f"answer.{n}": [(n, 0)]
                                 for n in ("zero", "one", "two")})
builder.save("GlyphMath.ttf")
```

With HarfBuzz's CLI installed, compare the normal output with contextual alternates disabled:

```sh
hb-shape --features=calt=1 GlyphMath.ttf '1+1='
hb-shape --features=calt=0 GlyphMath.ttf '1+1='
```

The first run ends in `equal=3` and `answer.two=3`, where 3 is the source index of the equals sign. The second ends at `equal=3`. To see the color in a browser, apply this font to a native input or a code element containing `1+1=`:

```html
<style>
@font-face {
  font-family: "Glyph Math";
  src: url("./GlyphMath.ttf") format("truetype");
}
.glyph-math {
  font-family: "Glyph Math", monospace;
  font-feature-settings: "calt" 1;
}
</style>
<input class="glyph-math" aria-label="Binary-digit addition" value="1+1=">
```

The browser paints the additional digit. The input value remains `1+1=`. If the application needs the answer as data, compute it in the application or shape explicitly and decode the returned glyph IDs using a mapping that the application owns.

### Extend the prototype

| Your goal | How to build it |
| --- | --- |
| Color a few patterns in plain text | Generate contextual lookups for keywords, delimiters, or symbol patterns. Match word boundaries explicitly. Give each role-specific glyph the same outline and advance as its base glyph and map it to a COLR palette slot. |
| Annotate text in place | Emit zero-advance glyphs to underline terms or draw notes below them. Use source clusters to get issue spans in a program. When you only need a small tally, emit blank glyphs with known advances in a separate stylistic set. |
| Carry a small lexer state through one run | Start with an ordinary finite-state lexer as the reference. Add a helper glyph to each input cell, then let a contextual rule set the current helper using the preceding cell's state and the current symbol class. Use a reverse lookup for information that flows from the right. Select glyph variants from the states and finish by removing or hiding helpers. |
| Draw the output of a toy command language | Define a small command alphabet, a run-safe delimiter, and a capped transcript size. Keep the input and working state in distinct glyph families. Generate parser and evaluation lookups from a reference interpreter and emit separate output glyphs. Use GPOS for rows and preserve a clear mapping between what the app stores and what the font displays. |
| Run a small learned classifier within a font | First implement and test a quantized reference model with a small alphabet and state space. Enumerate lookup entries offline, group inputs that lead to the same state, and compare shaped glyph IDs against the reference. Measure the size of the compiled lookups and the latency of reshaping on edits before increasing the number of states. |
| Use custom shaping code in a program you control | HarfBuzz has an optional experimental Wasm shaper with a font-embedded module and a shaping API. Consider it when you control the HarfBuzz build and need programmable glyph selection or positioning. This route requires an explicitly supporting host. The demos above use standard OpenType tables. [HarfBuzz Wasm shaper](https://github.com/harfbuzz/harfbuzz/blob/main/docs/wasm-shaper.md) |

Test helper glyph advances, caret movement, wrapping, fallback characters, styling changes, copy and paste, and the specific engines you ship on. Keep the original source text in the app for accessibility, clipboard, and storage. If you start with an existing font, retain its required licensing and naming information and merge its existing layout features deliberately. The convenience `feaLib` builder can replace existing features when it writes tables. [fontTools feature compiler behavior](https://fonttools.readthedocs.io/en/latest/feaLib/index.html) · [Shellvetica font license](https://eieio.games/shellvetica/OFL.txt?v=ef144262) · [Geist font license](https://geist-mono-highlight.vercel.app/OFL.txt) · [Geist model license](https://geist-mono-highlight.vercel.app/LICENSE-gpu-lexer.txt)

## Reproduce the inspection

Download the linked fonts and run `ttx -l FONTFILE` to list their tables. Use `ttx -t GSUB -t GPOS FONTFILE` when you need the complete lookup data. The XML for these files is large, so use a trace to find the lookups that affect a short sample first.

```sh
hb-shape --trace Shellvetica.ttf '$ echo hi > a \ cat a \'
hb-shape --features=calt=0 Shellvetica.ttf '$ echo hi > a \ cat a \'
hb-shape --trace --features=kern=0 GeistMonoHighlight.ttf 'return "x"'
hb-shape --features=rlig=0,kern=0 GeistMonoHighlight.ttf 'return "x"'
hb-shape --features=calt=1 GeistProof-Regular.ttf 'The keys to the old cabinet is on teh table.'
hb-shape --features=calt=1,ss01=1 GeistProofNotes-Regular.ttf 'The keys to the old cabinet is on teh table.'
```

The binary measurements and glyph outputs above come from inspecting the public downloads with fontTools and tracing HarfBuzz 15.0.0. The build example was checked against the four supported inputs, an unsupported input, and `calt=0`. The traces verify shaping and glyph selection. Compatibility and interactive layout in a specific browser or app require a rendering test there.
