#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبارات الأداة. شغّلها كده:

    python3 test_hookscore.py
"""

import json
import subprocess
import sys
import unittest

from hookscore import score_hook, normalize, words_of


def prop(result, key):
    """نرجّع خاصية معينة من النتيجة."""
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


class TestScore(unittest.TestCase):
    def test_strong_hook_scores_high(self):
        hook = "تلات حاجات لو كتبتهم في الشات، بتبقى معلوماتك مكشوفة — أولهم حاجة بتعملها كل يوم. ايه هي؟"
        result = score_hook(hook)
        self.assertGreaterEqual(result["score"], 85)

    def test_arabic_indic_digits(self):
        result = score_hook("جوجل بتمنحك ٣ فيديوهات في الشهر ببلاش")
        self.assertEqual(prop(result, "number")["score"], 20)

    def test_western_digits(self):
        result = score_hook("اكتب جملة واحدة واستنى فيديو 15 ثانية")
        self.assertEqual(prop(result, "number")["score"], 20)

    def test_no_number(self):
        result = score_hook("المشكلة مش إن الشات بيسرق منك، المشكلة إنك بتديله بنفسك")
        self.assertEqual(prop(result, "number")["score"], 0)

    def test_second_person_suffix(self):
        result = score_hook("أي صورة على موبايلك جواها حاجة انت مش شايفها")
        self.assertEqual(prop(result, "second_person")["score"], 20)

    def test_question(self):
        result = score_hook("إيه اللي بيحصل لما تدّي كود التحقق لحد تاني؟")
        self.assertEqual(prop(result, "question")["score"], 20)

    def test_loss_words(self):
        result = score_hook("خسارة كبيرة لو سبت الإعداد ده مفتوح")
        self.assertEqual(prop(result, "stakes")["score"], 20)

    def test_long_hook_is_penalised(self):
        hook = ("واحد اتنين تلاتة اربعة خمسة ستة سبعة تمانية تسعة عشرة "
                "واحد اتنين تلاتة اربعة خمسة ستة سبعة تمانية تسعة عشرة "
                "واحد اتنين تلاتة اربعة خمسة ستة")
        result = score_hook(hook)
        self.assertLessEqual(prop(result, "length")["score"], 7)

    def test_empty_hook(self):
        result = score_hook("   ")
        self.assertEqual(result["score"], 0)
        self.assertEqual(result["word_count"], 0)

    def test_score_between_0_and_100(self):
        for hook in ["", "هوك", "جوجل بتمنحك ٣ فيديوهات في الشهر… ببلاش، ومحدش قالك."]:
            result = score_hook(hook)
            self.assertGreaterEqual(result["score"], 0)
            self.assertLessEqual(result["score"], 100)


class TestCommandLine(unittest.TestCase):
    def test_cli_prints_score(self):
        output = subprocess.run(
            [sys.executable, "hookscore.py", "جوجل بتمنحك ٣ فيديوهات في الشهر… ببلاش، ومحدش قالك."],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(output.returncode, 0)
        self.assertIn("السكور", output.stdout)

    def test_cli_json(self):
        output = subprocess.run(
            [sys.executable, "hookscore.py", "--json", "هوك تجربة"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(output.returncode, 0)
        data = json.loads(output.stdout)
        self.assertIn("score", data)
        self.assertEqual(len(data["properties"]), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
