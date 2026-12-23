"""HarfBuzz shaper tests for TickTags Prototype (uharfbuzz / hb_shape)."""

from __future__ import annotations

import random
import unittest

from fontTools.ttLib import TTFont

from tests.support import (
    FONT_PATH,
    ensure_font,
    load_cases,
    load_fresh_cases,
)
from tickfont.model import (
    ALL_STATES,
    COMMANDS,
    STATE_COUNT,
    TICK_ADVANCE,
    State,
    expected_glyph_names,
    pack_width,
    tag_glyph_name,
    unpack_width,
    walk,
)
from tickfont.shape import (
    decode_normalized,
    hb_version,
    shape_file,
)

CALT_ON = {"calt": 1}
CALT_OFF = {"calt": 0}
BASELINE_NAMES = {ch: base for ch, (_command, base) in COMMANDS.items()}


def setUpModule() -> None:
    ensure_font()


class HarfBuzzTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = load_cases()["cases"]
        cls.fresh_cases = load_fresh_cases()["cases"]
        direct_texts = {case["text"] for case in cls.cases}
        direct_texts.update(case["text"] for case in cls.fresh_cases)
        cls.direct = {
            text: shape_file(FONT_PATH, text, CALT_ON)
            for text in sorted(direct_texts)
        }

    def test_harfbuzz_is_really_loaded(self) -> None:
        self.assertRegex(hb_version(), r"^\d+\.\d+\.\d+")
        result = self.direct["w..f"]
        self.assertEqual(
            result.names,
            ("tag.w", "tag.idle", "tag.idle", "tag.f", "state.x0y1f1"),
        )

    def test_every_fixture_case_shapes_to_expected_sequence_and_width(self) -> None:
        self.assertGreaterEqual(len(self.cases), 12)
        for case in self.cases:
            with self.subTest(case=case["id"], text=case["text"]):
                text = case["text"]
                result = shape_file(FONT_PATH, text, CALT_ON)
                info = decode_normalized(result)
                self.assertEqual(list(result.names), case["normalized_glyphs"])
                self.assertEqual(info["normalized_glyphs"], case["normalized_glyphs"])
                self.assertEqual(result.width, case["width"])
                self.assertEqual(info["tick_count"], case["tick_count"])
                self.assertEqual(info["ticks"], text)
                self.assertEqual(len(result.glyphs), len(text) + 1 if text else 0)
                self.assertTrue(info["width_matches_state"])
                self.assertEqual(
                    result.names, expected_glyph_names(text), "reference model mismatch"
                )
                # Width alone decodes to the same tick count and final state.
                tick_count, width_state = unpack_width(result.width)
                self.assertEqual(tick_count, case["tick_count"])
                if not text:
                    self.assertIsNone(width_state)
                    continue
                model_state = walk(text)[-1]
                self.assertEqual(width_state, model_state)
                self.assertEqual(
                    (info["state"]["x"], info["state"]["y"], info["state"]["flag"]),
                    (model_state.x, model_state.y, model_state.flag),
                )
                self.assertEqual(
                    info["state"]["code"],
                    case["state"]["code"] if case["state"] else None,
                )

    def test_w_dot_dot_f_retains_both_idle_ticks(self) -> None:
        four = self.direct["w..f"]
        three = self.direct["w.f"]
        five = self.direct["w...f"]

        self.assertEqual(
            four.names,
            ("tag.w", "tag.idle", "tag.idle", "tag.f", "state.x0y1f1"),
        )
        # Explicitly show the two consecutive idle tags, not a collapsed run.
        self.assertEqual(four.names[1:3], ("tag.idle", "tag.idle"))
        self.assertEqual(len([n for n in four.names if n == "tag.idle"]), 2)
        self.assertEqual(four.width, 2610)
        self.assertEqual(four.width // TICK_ADVANCE, 4)
        self.assertEqual(unpack_width(four.width), (4, State(0, 1, 1)))

        # Removing idles removes 600 units each while the state stays identical.
        self.assertEqual(three.width, 2010)
        self.assertEqual(three.width // TICK_ADVANCE, 3)
        self.assertEqual(five.width, 3210)
        self.assertEqual(five.width // TICK_ADVANCE, 5)
        self.assertEqual(unpack_width(three.width)[1], unpack_width(four.width)[1])
        self.assertEqual(unpack_width(four.width)[1], unpack_width(five.width)[1])
        self.assertEqual(four.width - three.width, 600)
        self.assertEqual(five.width - four.width, 600)

    def test_calt_off_leaves_ordinary_text_and_baseline_width(self) -> None:
        for case in self.cases:
            with self.subTest(case=case["id"]):
                text = case["text"]
                result = shape_file(FONT_PATH, text, CALT_OFF)
                self.assertEqual(
                    list(result.names), [BASELINE_NAMES[ch] for ch in text]
                )
                self.assertEqual(result.width, TICK_ADVANCE * len(text))
                self.assertFalse(any(n.startswith(("tag.", "state.")) for n in result.names))
                if text:
                    with self.assertRaises(ValueError):
                        decode_normalized(result)

    def test_all_32_synthetic_states_are_reachable_and_encoded(self) -> None:
        for code in range(STATE_COUNT):
            state = State.from_code(code)
            # d then w reaches (x, y) from (0, 0) without hitting a clamp;
            # a final f sets the flag. A lone idle reaches state 0.
            text = ("d" * state.x) + ("w" * state.y) + ("f" if state.flag else "")
            if not text:
                text = "."
            with self.subTest(code=code, state=state.glyph_name, text=text):
                result = shape_file(FONT_PATH, text, CALT_ON)
                info = decode_normalized(result)
                self.assertEqual(result.names[-1], state.glyph_name)
                self.assertEqual(result.glyphs[-1].advance, state.advance)
                self.assertEqual(
                    result.width, pack_width(len(text), state)
                )
                self.assertEqual(unpack_width(result.width), (len(text), state))
                self.assertEqual(info["state"]["code"], code)
                self.assertEqual(info["state"]["glyph"], state.glyph_name)

    def test_random_command_strings_match_reference_model(self) -> None:
        rng = random.Random(20261223)
        alphabet = "".join(COMMANDS)
        for index in range(150):
            length = rng.choice([0, 1, 2, 3, 5, 8, 13, 21, 34, 55, 90])
            text = "".join(rng.choice(alphabet) for _ in range(length))
            with self.subTest(index=index, text=text):
                result = shape_file(FONT_PATH, text, CALT_ON)
                info = decode_normalized(result)
                self.assertEqual(info["ticks"], text)
                self.assertEqual(info["tick_count"], length)
                self.assertEqual(
                    result.names, expected_glyph_names(text)
                )
                if text:
                    state = walk(text)[-1]
                    self.assertEqual(result.width, pack_width(length, state))
                    self.assertEqual(unpack_width(result.width), (length, state))
                    self.assertEqual(
                        [g.cluster for g in result.glyphs],
                        list(range(length)) + [length - 1],
                    )
                else:
                    self.assertEqual(result.glyphs, ())

    def test_long_run_has_no_small_hard_coded_cap(self) -> None:
        text = ("w..f" * 200) + "a"  # 801 ticks
        result = shape_file(FONT_PATH, text, CALT_ON)
        info = decode_normalized(result)
        self.assertEqual(info["ticks"], text)
        self.assertEqual(info["tick_count"], 801)
        state = walk(text)[-1]
        self.assertEqual(result.width, pack_width(801, state))
        self.assertEqual(len(result.glyphs), 802)
        self.assertEqual(result.names[:-1], tuple(tag_glyph_name(ch) for ch in text))

    def test_fresh_text_retype_and_paste_are_identical_at_shaper_level(self) -> None:
        """Fresh buffers: shape prequel, then retype prefixes or paste target.

        This is deliberately only a shaping-engine test. A real editor may
        split runs, use an IME, reshape incrementally or fall back; see README.
        """
        validated_plan_example = False
        for case in self.fresh_cases:
            with self.subTest(case=case["id"], mode=case["mode"]):
                text = case["text"]
                prequel = shape_file(FONT_PATH, case["prequel"], CALT_ON)
                decode_normalized(prequel)
                self.assertEqual(prequel.text, case["prequel"])

                typed_result = None
                if case["mode"] == "retype":
                    prefixes = case["typing_prefixes"]
                    self.assertGreaterEqual(len(prefixes), 1)
                    self.assertEqual(prefixes[-1], text)
                    records = []
                    for prefix in prefixes:
                        # Each call creates a brand-new HarfBuzz buffer, which
                        # is the shaping equivalent of a fresh document state.
                        prefix_result = shape_file(FONT_PATH, prefix, CALT_ON)
                        prefix_info = decode_normalized(prefix_result)
                        self.assertEqual(prefix_info["ticks"], prefix)
                        self.assertEqual(prefix_info["tick_count"], len(prefix))
                        prefix_state = walk(prefix)[-1]
                        self.assertEqual(prefix_result.width, pack_width(len(prefix), prefix_state))
                        records.append((prefix, prefix_result, prefix_info))
                    typed_result = records[-1][1]

                    if text == "w..f" and prefixes == ["w", "w.", "w..", "w..f"]:
                        validated_plan_example = True
                        widths = [record[1].width for record in records]
                        self.assertEqual(widths, [650, 1250, 1850, 2610])
                        ticks = [record[2]["tick_count"] for record in records]
                        self.assertEqual(ticks, [1, 2, 3, 4])
                        # Each typed idle adds a tick and 600 units, state unchanged.
                        self.assertEqual(records[0][2]["state"]["glyph"], "state.x0y1f0")
                        self.assertEqual(records[1][2]["state"]["glyph"], "state.x0y1f0")
                        self.assertEqual(records[2][2]["state"]["glyph"], "state.x0y1f0")
                        self.assertEqual(records[3][2]["state"]["glyph"], "state.x0y1f1")
                        self.assertEqual(records[1][1].width - records[0][1].width, 600)
                        self.assertEqual(records[2][1].width - records[1][1].width, 600)

                # Paste-equivalent: same text, fresh buffer, after the prequel.
                paste_result = shape_file(FONT_PATH, text, CALT_ON)
                direct_result = self.direct[text]
                self.assertEqual(paste_result, direct_result)
                if typed_result is not None:
                    self.assertEqual(typed_result, paste_result)
                    self.assertEqual(typed_result, direct_result)
                decode_normalized(paste_result)

        self.assertTrue(
            validated_plan_example,
            "the fresh fixture for the PLAN.md w..f retype example was not exercised",
        )

    def test_feature_and_gdef_tables_use_ignoremarks_as_designed(self) -> None:
        font = TTFont(FONT_PATH)
        gsub = font["GSUB"].table
        calt_records = [
            record
            for record in gsub.FeatureList.FeatureRecord
            if record.FeatureTag == "calt"
        ]
        self.assertEqual(len(calt_records), 1)
        lookup_indices = list(calt_records[0].Feature.LookupListIndex)
        self.assertEqual(len(lookup_indices), 4, "Init, Step, Finalize, Cleanup")
        lookups = [gsub.LookupList.Lookup[i] for i in lookup_indices]
        # Init (multiple), Step (chained context), Finalize (chained context), Cleanup (ligature).
        self.assertEqual([lookup.LookupType for lookup in lookups], [2, 6, 6, 4])
        ignore_marks = 0x0008
        self.assertEqual(
            [bool(lookup.LookupFlag & ignore_marks) for lookup in lookups],
            [False, True, True, False],
        )
        # Only slot is a GDEF mark; final tags and state glyphs are bases.
        gdef = font["GDEF"].table.GlyphClassDef.classDefs
        marks = {name for name, klass in gdef.items() if klass == 3}
        self.assertEqual(marks, {"slot"})
        self.assertEqual(gdef["tag.w"], 1)
        self.assertEqual(gdef["tag.idle"], 1)
        for state in ALL_STATES:
            self.assertEqual(gdef[state.glyph_name], 1)
        # Only two lookups ignore marks, and exactly the helper slot is a mark.
        self.assertEqual(sum(1 for klass in gdef.values() if klass == 3), 1)
        # The cmap has exactly the six command characters plus space.
        cmap = font.getBestCmap()
        self.assertEqual(set(cmap), {ord(c) for c in "wasdf. "})
        # The calt lookups are the four last top-level lookups, all referenced.
        self.assertEqual(len(gsub.LookupList.Lookup) - 4, lookup_indices[0])
        self.assertEqual(gsub.ScriptList.ScriptRecord[0].ScriptTag, "DFLT")
        self.assertEqual(gsub.ScriptList.ScriptRecord[1].ScriptTag, "latn")
        # Glyph names survive in the binary, so normalized sequences are inspectable.
        self.assertIn("tag.idle", font.getGlyphOrder())
        self.assertIn("state.x0y1f1", font.getGlyphOrder())
        self.assertEqual(font["hmtx"]["tag.w"][0], TICK_ADVANCE)
        self.assertEqual(font["hmtx"]["slot"][0], 0)
        for state in ALL_STATES:
            self.assertEqual(font["hmtx"][state.glyph_name][0], state.advance)
        self.assertEqual(len([n for n in font.getGlyphOrder() if n.startswith("tick.")]), 6 * STATE_COUNT)

    def test_font_metadata_and_credit(self) -> None:
        font = TTFont(FONT_PATH)
        name = font["name"]
        family = name.getDebugName(1)
        full = name.getDebugName(4)
        copyright_text = name.getDebugName(0) or ""
        designer = name.getDebugName(9) or ""
        description = name.getDebugName(10) or ""
        license_text = name.getDebugName(13) or ""
        self.assertEqual(family, "TickTags Prototype")
        self.assertEqual(full, "TickTags Prototype Regular")
        self.assertIn("Scott Ratchford", copyright_text)
        self.assertIn("Scott Ratchford", designer)
        self.assertIn("TickTags", description)
        self.assertIn("MIT License", license_text)
        self.assertIn("Scott Ratchford", license_text)
        self.assertNotIn("OFL", license_text)


if __name__ == "__main__":
    unittest.main()
