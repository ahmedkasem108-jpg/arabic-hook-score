#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبارات الأداة. شغّلها كده:

    python3 test_hookscore.py
"""

import json
import subprocess
import sys
import unittest

from hookscore import (score_hook, score_title, score_thumbnail, suggest_hooks,
                       compare_to_library, normalize, words_of)

STRONG = "انت بتدفع ٣ مرات على نفس الاشتراك، وبياناتك مكشوفة — ليه؟"
WEAK = "في الفيديو ده هنتكلم عن الذكاء الاصطناعي"


def prop(result, key):
    for item in result["properties"]:
        if item["key"] == key:
            return item
    raise KeyError(key)


class TestNormalize(unittest.TestCase):
    def test_diacritics_and_letters(self):
        self.assertEqual(normalize("هتوفّر"), "هتوفر")
        self.assertEqual(normalize("إيه"), "ايه")
        self.assertEqual(normalize("غلطة"), "غلطه")

    def test_words(self):
        self.assertEqual(words_of("٥ أوامر في ويندوز"), ["٥", "أوامر", "في", "ويندوز"])


class TestScoring(unittest.TestCase):
    def test_strong_hook_reaches_high(self):
        result = score_hook(STRONG)
        self.assertGreaterEqual(result["score"], 85)
        self.assertIn("قوي", result["verdict"])

    def test_generic_opener_is_capped(self):
        result = score_hook(WEAK)
        self.assertLessEqual(result["score"], 50)
        self.assertTrue(any(cap["cap"] == 50 for cap in result["caps"]))
        self.assertTrue(any("مقدمة عامة" in reason for reason in result["reasons"]))

    def test_high_scores_are_rare(self):
        middling = [
            "جوجل بتمنحك ٣ فيديوهات في الشهر… ببلاش، ومحدش قالك.",
            "٥ أوامر في ويندوز هتوفّر عليك وقت كبير",
            "اكتب جملة واحدة… واستنى فيديو ١٥ ثانية يطلع لوحده.",
            "المشكلة مش إن الشات بيسرق منك. المشكلة إنك بتديله بنفسك.",
        ]
        for hook in middling:
            self.assertLess(score_hook(hook)["score"], 85, hook)

    def test_high_score_gate_blocks_incomplete_hook(self):
        hook = "انت بتدفع ٣ مرات على نفس الاشتراك — ليه؟"
        result = score_hook(hook)
        self.assertLessEqual(result["score"], 88)
        self.assertTrue(any(cap["cap"] == 88 for cap in result["caps"]))

    def test_score_always_in_range(self):
        for hook in ["", "هوك", STRONG, WEAK, "ا"]:
            score = score_hook(hook)["score"]
            self.assertGreaterEqual(score, 0)
            self.assertLessEqual(score, 100)

    def test_every_property_has_reason(self):
        for item in score_hook(STRONG)["properties"]:
            self.assertTrue(item["why"])
            self.assertLessEqual(item["score"], item["max"])


class TestProperties(unittest.TestCase):
    def test_number_with_unit_is_full(self):
        result = score_hook("جوجل بتمنحك ٣ فيديوهات في الشهر")
        self.assertEqual(prop(result, "number")["score"], 15)

    def test_number_without_unit_is_partial(self):
        result = score_hook("خد ٣ وامشي")
        self.assertLess(prop(result, "number")["score"], 15)

    def test_western_digits(self):
        self.assertEqual(prop(score_hook("استنى فيديو 15 ثانية"), "number")["score"], 15)

    def test_number_word_with_unit(self):
        score = prop(score_hook("تلات حاجات في الشات"), "number")["score"]
        self.assertGreater(score, 0)
        self.assertLess(score, 15)

    def test_no_number(self):
        self.assertEqual(prop(score_hook("المشكلة مش إن الشات بيسرق منك"), "number")["score"], 0)

    def test_second_person_early_is_full(self):
        result = score_hook("انت عندك إعداد في موبايلك بيسرب صورك")
        self.assertEqual(prop(result, "second_person")["score"], 20)

    def test_possessive_ka_is_full_address(self):
        result = score_hook("جوجل بتمنحك ٣ فيديوهات في الشهر")
        self.assertEqual(prop(result, "second_person")["score"], 20)
        self.assertFalse(any("تخمين" in item for item in prop(result, "second_person")["found"]))

    def test_ba_prefix_guess_is_partial(self):
        result = score_hook("بتدفع مرتين على نفس الاشتراك")
        self.assertEqual(prop(result, "second_person")["score"], 10)
        self.assertTrue(any("تخمين" in item for item in prop(result, "second_person")["found"]))

    def test_past_verb_is_not_second_person(self):
        result = score_hook("تحت أرض القرية دي كانت عاصمة مصر")
        self.assertEqual(prop(result, "second_person")["score"], 0)

    def test_question_full(self):
        self.assertEqual(prop(score_hook("إيه اللي بيحصل لما تدّي الكود لحد تاني؟"), "hook")["score"], 20)

    def test_question_word_without_mark_is_full(self):
        self.assertEqual(prop(score_hook("ليه بتدفع مرتين على نفس الاشتراك"), "hook")["score"], 20)

    def test_question_cliche_is_weak(self):
        self.assertLess(prop(score_hook("هل تعلم إن الشات بيسرق منك؟"), "hook")["score"], 20)

    def test_contrast_past_present(self):
        result = score_hook("المعبد ده كان مفتوح، والفلاحين بيحرثوا مكانه دلوقتي")
        self.assertGreater(prop(result, "hook")["score"], 0)

    def test_phrase_needs_word_boundaries(self):
        result = score_hook("النهارده الجو حر، وانت مش واخد بالك.")
        self.assertNotIn("خد بالك", prop(result, "stakes")["found"])
        self.assertEqual(prop(result, "stakes")["score"], 0)

    def test_verb_forms_share_a_stem(self):
        result = score_hook("صورك بتتسرب من موبايلك")
        self.assertEqual(prop(result, "stakes")["score"], 20)
        self.assertIn("صورك", prop(result, "stakes")["found"])

    def test_stakes_need_both(self):
        both = prop(score_hook("بياناتك مكشوفة لأي حد"), "stakes")["score"]
        danger_only = prop(score_hook("خسارة كبيرة عليك"), "stakes")["score"]
        self.assertEqual(both, 20)
        self.assertLess(danger_only, both)

    def test_prefix_does_not_hide_the_word(self):
        result = score_hook("الحساب ده قديم، وبياناتك مكشوفة")
        self.assertIn("بياناتك", prop(result, "stakes")["found"])

    def test_specific_needs_two(self):
        one = prop(score_hook("فيه مشكلة في الفاتورة"), "specific")["score"]
        two = prop(score_hook("فيه مشكلة في الفاتورة على الموبايل"), "specific")["score"]
        self.assertGreater(two, one)

    def test_long_hook_is_penalised(self):
        hook = " ".join(["كلمة"] * 40)
        self.assertLessEqual(prop(score_hook(hook), "length")["score"], 2)

    def test_empty_hook(self):
        result = score_hook("   ")
        self.assertEqual(result["score"], 0)
        self.assertEqual(result["word_count"], 0)


class TestTitle(unittest.TestCase):
    def test_short_specific_title_scores(self):
        result = score_title("٣ إعدادات في موبايلك بتسرب صورك", "هوك مختلف خالص")
        self.assertGreaterEqual(result["score"], 60)

    def test_long_title_loses_length_points(self):
        result = score_title("ك" * 120)
        self.assertEqual(result["checks"][0]["score"], 0)

    def test_hype_title_is_capped(self):
        result = score_title("صدمة! أقوى فيديو هيغير حياتك", "هوك")
        self.assertLessEqual(result["score"], 45)

    def test_repeated_title_is_flagged(self):
        hook = "٣ إعدادات في موبايلك بتسرب صورك"
        result = score_title(hook, hook)
        clean = [check for check in result["checks"] if check["name"] == "نضافة"][0]
        self.assertLess(clean["score"], 25)


class TestThumbnail(unittest.TestCase):
    def test_short_thumb_with_number(self):
        result = score_thumbnail("٣ إعدادات", "انت عندك ٣ إعدادات في موبايلك")
        self.assertGreaterEqual(result["score"], 60)

    def test_long_thumb_loses_points(self):
        result = score_thumbnail("كلمة " * 12, "")
        self.assertEqual(result["checks"][0]["score"], 0)

    def test_duplicated_thumb_is_flagged(self):
        hook = "٣ إعدادات في موبايلك بتسرب صورك"
        result = score_thumbnail(hook, hook)
        duplicate = [check for check in result["checks"] if check["name"] == "مش مكرر"][0]
        self.assertEqual(duplicate["score"], 0)


class TestAlternatives(unittest.TestCase):
    def test_three_ready_alternatives(self):
        result = suggest_hooks("جوجل بتمنحك ٣ فيديوهات في الشهر ببلاش")
        self.assertEqual(len(result["items"]), 3)

    def test_best_alternative_beats_the_hook(self):
        result = suggest_hooks("جوجل بتمنحك ٣ فيديوهات في الشهر ببلاش")
        self.assertGreater(result["items"][0]["score"], result["hook_score"])

    def test_alternatives_are_sorted(self):
        items = suggest_hooks("٥ أوامر في ويندوز")["items"]
        self.assertEqual([item["score"] for item in items],
                         sorted([item["score"] for item in items], reverse=True))

    def test_alternative_uses_the_anchor(self):
        result = suggest_hooks("جوجل بتمنحك ٣ فيديوهات ببلاش")
        self.assertEqual(result["anchor"], "جوجل")
        self.assertTrue(all("جوجل" in item["text"] for item in result["items"]))


class TestCompare(unittest.TestCase):
    def test_comparison_shape(self):
        result = compare_to_library("جوجل بتمنحك ٣ فيديوهات ببلاش", "tech")
        self.assertGreater(result["count"], 0)
        self.assertGreater(result["field_average"], 0)
        self.assertGreaterEqual(result["best_score"], result["my_score"] - 100)

    def test_gaps_sorted_by_size(self):
        gaps = compare_to_library("هوك", "history")["gaps"]
        self.assertEqual([gap["gap"] for gap in gaps],
                         sorted([gap["gap"] for gap in gaps], reverse=True))

    def test_unknown_field_falls_back(self):
        self.assertEqual(compare_to_library("هوك", "مش موجود")["field"], "tech")


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        return subprocess.run([sys.executable, "hookscore.py"] + list(args),
                              capture_output=True, text=True, encoding="utf-8", input=stdin)

    def test_cli_prints_score(self):
        output = self.run_cli(STRONG)
        self.assertEqual(output.returncode, 0)
        self.assertIn("السكور", output.stdout)

    def test_cli_json_has_six_properties(self):
        output = self.run_cli("--json", "هوك تجربة")
        self.assertEqual(output.returncode, 0)
        data = json.loads(output.stdout)
        self.assertEqual(len(data["properties"]), 6)
        self.assertIn("reasons", data)

    def test_cli_json_full(self):
        output = self.run_cli("--json", "--full", "--title", "عنوان", "--thumb", "٣ حاجات", STRONG)
        self.assertEqual(output.returncode, 0)
        data = json.loads(output.stdout)
        for key in ["title_result", "thumbnail_result", "alternatives", "comparison"]:
            self.assertIn(key, data)

    def test_cli_file(self):
        output = self.run_cli("--file", "examples/hooks.txt")
        self.assertEqual(output.returncode, 0)
        self.assertIn("السكور", output.stdout)

    def test_cli_stdin(self):
        output = self.run_cli(stdin=STRONG + "\n")
        self.assertEqual(output.returncode, 0)
        self.assertIn("السكور", output.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
