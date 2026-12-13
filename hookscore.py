#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مقياس هوك الفيديوهات بالعربي — Arabic hook scorer.

الاستخدام السريع:
    python3 hookscore.py "٥ أوامر في ويندوز هتوفّر عليك وقت كبير"

من ملف (هوك في كل سطر):
    python3 hookscore.py --file examples/hooks.txt

من داخل كود تاني:
    from hookscore import score_hook
    نتيجة = score_hook("هوك الفيديو")
    print(نتيجة["score"])

مفيش أي مكتبات خارجية، ومفيش أي اتصال بالإنترنت.
"""

import argparse
import json
import re
import sys

# ---------------------------------------------------------------------------
# 1) تنضيف النص
# ---------------------------------------------------------------------------

# التشكيل والتطويل (الكسرة والفتحة والشدة والمدّة...) بنشيلهم عشان الكلمات
# تتقارن ببعضها صح: "هتوفّر" و"هتوفر" يبقوا نفس الكلمة.
DIACRITICS = re.compile("[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")

# حروف بتتكتب بأكتر من شكل، بنوحّدها: أ إ آ → ا، ى → ي، ة → ه
LETTER_MAP = (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"), ("ى", "ي"), ("ة", "ه"))


def normalize(text):
    """توحيد شكل الحروف وشيل التشكيل، عشان المقارنة تبقى عادلة."""
    text = DIACRITICS.sub("", text)
    for before, after in LETTER_MAP:
        text = text.replace(before, after)
    return text


def words_of(text):
    """كلمات النص: عربي وإنجليزي وأرقام (علامات الترقيم مش كلمات)."""
    return re.findall(r"\w+", text, flags=re.UNICODE)


def _norm_list(items):
    """بنمرر كل قوائم الكلمات على نفس التنضيف، عشان المطابقة تشتغل."""
    return [normalize(item) for item in items]


# ---------------------------------------------------------------------------
# 2) الكلمات اللي بندور عليها
# ---------------------------------------------------------------------------

# أرقام عربية (١٢٣) وأرقام إنجليزي (123) بنشوفهم حرف بحرف، فمحتاجين قائمة.
ARABIC_INDIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"

# أعداد مكتوبة بالكلام، بالمصري والفصحى
NUMBER_WORDS = _norm_list([
    "واحد", "واحده", "اتنين", "تنين", "تلات", "تلاته", "ثلاث", "ثلاثه",
    "اربعه", "اربع", "خمسه", "خمس", "سته", "ست", "سبعه", "سبع",
    "تمانيه", "تمان", "تسعه", "تسع", "عشره", "عشر", "عشرين",
    "ميه", "مية", "مائه", "الف", "مليون", "مليار", "نص", "ربع", "تلت",
])

# ضمائر وأشكال مخاطبة المشاهد
SECOND_PERSON_WORDS = _norm_list([
    "انت", "انتي", "انتم", "انتو", "انتوا",
    "عليك", "معاك", "عندك", "ليك", "لك", "فيك", "بيك", "منك", "عنك",
    "بتاعك", "بتاعتك", "بتاعك", "نفسك", "لوحدك", "بنفسك", "لوحدكم",
])

# فعل أمر بيخاطب المشاهد على طول: اكتب، بص، حط...
IMPERATIVE_WORDS = _norm_list([
    "اكتب", "بص", "شوف", "حط", "افتح", "جرب", "خد", "سيب", "قول", "اعمل",
    "اختار", "شيل", "اقفل", "ركز", "افتكر", "تعالى", "ادخل", "اقرا", "اسمع",
    "سجل", "فكر", "قرر", "انسى", "خليك", "استنى", "اسال", "دوس", "قفل",
])

# كلمات بتخلص بحرف الكاف ومش مخاطبة، عشان منغلطش فيها
NOT_SECOND_PERSON = _norm_list(["كذلك", "هناك", "هنالك", "كداب", "شريك", "سمك"])

# كلمات السؤال
QUESTION_WORDS = _norm_list([
    "ايه", "ليه", "ليش", "ازاي", "كيف", "هل", "مين", "امتي", "فين",
    "كام", "انهي", "انهى", "ايش", "علاش",
])

QUESTION_MARKS = ("؟", "?")

# خسارة وخطر: أقوى حاجة في الهوك
DANGER_WORDS = _norm_list([
    "خساره", "خسر", "تخسر", "خسرت", "ضاع", "تضيع", "ضيعت", "ضايع",
    "فقد", "تفقد", "فقدت", "اتسرق", "سرق", "بيسرق", "هاك", "هاكر",
    "اختراق", "مخترق", "خطر", "خطرك", "تحذير", "احذر", "غلط", "غلطه",
    "غلطتك", "مشكله", "مشاكل", "مصيبه", "فشل", "هتندم", "تندم",
    "احتيال", "نصب", "فخ", "مكشوف", "مكشوفه", "مسروق", "مسروقه",
    "ممنوع", "ممنوعه", "بتدفع", "بتخسر",
])

# حاجات المشاهد ممكن يخسرها (رهان)
STAKES_WORDS = _norm_list([
    "فلوس", "فلوسك", "حسابك", "حساب", "بياناتك", "بيانات", "معلوماتك",
    "معلومات", "باسورد", "شاتك", "ايميلك", "صورك", "شغلك", "سمعتك",
    "موبايلك", "جهازك", "ملفاتك", "عمرك", "وقتك", "صحتك", "حياتك",
    "خصوصيتك", "كلمه السر", "كود التحقق", "كارتك", "بطاقتك", "رقمك",
])

# مكسب: أضعف من الخسارة، بس بيساهم
BENEFIT_WORDS = _norm_list([
    "توفر", "وفر", "هتوفر", "توفير", "اسرع", "احسن", "افضل", "ببلاش",
    "مجانا", "سر", "اسرار", "حصري", "بسهوله", "محدش قالك", "مجاني",
])

# عبارات (أكتر من كلمة) بنشوفها في النص كله مش في كلمة واحدة
DANGER_PHRASES = _norm_list([
    "خد بالك", "مش امن", "مش مضمون", "بياخد منك", "بتدي لحد",
])


# ---------------------------------------------------------------------------
# 3) الخمس خصائص
# ---------------------------------------------------------------------------
# كل خاصية بترجع قاموس فيه:
#   name   : اسم الخاصية بالعربي
#   score  : الدرجة اللي خدتها
#   max    : أقصى درجة (كل خاصية من 20)
#   found  : اللي لقيته في الهوك (فاضي لو ملقاش حاجة)
#   fix    : اللي المفروض تعمله (فاضي لو الدرجة كاملة)


def check_number(text, words):
    """خاصية 1: رقم محدد (٢٠ درجة)."""
    found = []
    for char in text:
        if char in ARABIC_INDIC_DIGITS:
            found.append("رقم عربي: " + char)
    for number in re.findall(r"[0-9]+", text):
        found.append("رقم: " + number)
    for word in words:
        if word in NUMBER_WORDS:
            found.append("عدد بالكلام: " + word)

    # بنشيل التكرار ونحافظ على الترتيب
    found = list(dict.fromkeys(found))
    score = 20 if found else 0
    fix = ""
    if not found:
        fix = "حط رقم أو عدد مكان الكلام العام: «٣ حاجات» بدل «حاجات كتير»، أو «١٥ ثانية» بدل «شوية ثواني»."
    return {
        "key": "number",
        "name": "رقم محدد",
        "score": score,
        "max": 20,
        "found": found,
        "fix": fix,
    }


def _is_second_person(word):
    """الكلمة دي بتخاطب المشاهد؟ (انت، حسابك، بتاعك، اكتب...)"""
    if word in SECOND_PERSON_WORDS or word in IMPERATIVE_WORDS:
        return True
    # أي كلمة بتنتهي بحرف الكاف وطويلة شوية: حسابك، جهازك، بيتك
    if word.endswith("ك") and len(word) >= 4 and word not in NOT_SECOND_PERSON:
        return True
    # الفعل اللي بيبدأ بـ "بت": بتكتب، بتديله، بتعمل
    if word.startswith("بت") and len(word) >= 4:
        return True
    return False


def check_second_person(text, words):
    """خاصية 2: مخاطبة المشاهد (٢٠ درجة)."""
    found = [word for word in words if _is_second_person(word)]
    early = any(_is_second_person(word) for word in words[:4])

    if not found:
        score = 0
    elif early or len(found) >= 2:
        score = 20
    else:
        score = 13

    fix = ""
    if score == 0:
        fix = "خاطب المشاهد على طول: «حسابك»، «موبايلك»، «انت». الهوك اللي بيتكلم عن الناس عمومًا بيعدّي."
    elif score < 20:
        fix = "خلّي المخاطبة في أول ٤ كلمات، عشان تبان من أول لحظة."
    return {
        "key": "second_person",
        "name": "مخاطبة المشاهد",
        "score": score,
        "max": 20,
        "found": found[:4],
        "fix": fix,
    }


def check_question(text, words):
    """خاصية 3: سؤال (٢٠ درجة)."""
    found = []
    has_word = False
    for word in words:
        if word in QUESTION_WORDS:
            found.append("كلمة سؤال: " + word)
            has_word = True
    has_mark = any(mark in text for mark in QUESTION_MARKS)
    if has_mark:
        found.append("علامة سؤال")

    if has_word and has_mark:
        score = 20
    elif has_word or has_mark:
        score = 16
    else:
        score = 0

    fix = ""
    if score == 0:
        fix = "افتح بسؤال حقيقي: «إيه اللي بيحصل لما…؟» أو «ليه بتدفع وانت مش واخد بالك؟»."
    elif score < 20:
        fix = "كمّل السؤال: كلمة سؤال + علامة استفهام (؟) في الآخر."
    return {
        "key": "question",
        "name": "سؤال",
        "score": score,
        "max": 20,
        "found": found[:3],
        "fix": fix,
    }


def _find_hits(text, words, items):
    """بندور على كل عنصر: عبارة → في النص كله، كلمة → في الكلمات."""
    hits = []
    for item in items:
        if " " in item:
            if item in text:
                hits.append(item)
        elif item in words:
            hits.append(item)
    return hits


def check_stakes(text, words):
    """خاصية 4: خسارة ورهان (٢٠ درجة)."""
    danger = _find_hits(text, words, DANGER_WORDS + DANGER_PHRASES)
    stakes = _find_hits(text, words, STAKES_WORDS)
    benefit = _find_hits(text, words, BENEFIT_WORDS)

    if danger:
        score = 20
        found = danger[:3]
    elif stakes:
        score = 14
        found = stakes[:3]
    elif benefit:
        score = 6
        found = benefit[:3]
    else:
        score = 0
        found = []

    fix = ""
    if score == 0:
        fix = "قول المشاهد هيخسر إيه: «معلوماتك مكشوفة»، «بتدفع وانت مش واخد بالك»."
    elif score < 20:
        fix = "زوّد الخسارة نفسها: مش بس «حسابك» — «حسابك هيتقفل» أو «بياناتك مكشوفة»."
    return {
        "key": "stakes",
        "name": "خسارة ورهان",
        "score": score,
        "max": 20,
        "found": found,
        "fix": fix,
    }


def check_length(words, words_per_second):
    """خاصية 5: الطول بالثواني (٢٠ درجة)."""
    count = len(words)
    seconds = round(count / words_per_second, 1) if words_per_second > 0 else 0.0

    if 1.5 <= seconds <= 5.0:
        score = 20
    elif 5.0 < seconds <= 8.0:
        score = 13
    elif 0.8 <= seconds < 1.5:
        score = 12
    elif 8.0 < seconds <= 12.0:
        score = 7
    elif seconds > 12.0:
        score = 3
    else:
        score = 0

    max_words = int(5.0 * words_per_second)
    min_words = max(1, int(1.5 * words_per_second))

    fix = ""
    if score == 0:
        fix = "الهوك فاضي. اكتب جملة واحدة تتنطق في ثانية ونص لخمس ثواني."
    elif seconds > 5.0:
        extra = count - max_words
        fix = ("اقصر الهوك: احذف حوالي %d كلمة عشان يوصل لـ %d كلمة (≈ 5 ثواني). "
               "القاعدة: %d لـ %d كلمة." % (extra, max_words, min_words, max_words))
    elif seconds < 1.5 and count > 0:
        fix = "الهوك قصير أوي، مش هيفهم حد حاجة. زوّد كلمتين تلاتة لحد %d كلمة." % min_words

    return {
        "key": "length",
        "name": "الطول بالثواني",
        "score": score,
        "max": 20,
        "found": ["%d كلمة ≈ %.1f ثانية" % (count, seconds)] if count else [],
        "fix": fix,
        "seconds": seconds,
    }


# ---------------------------------------------------------------------------
# 4) السكور النهائي
# ---------------------------------------------------------------------------

DEFAULT_WPS = 2.6  # سرعة الكلام في الفيديو القصير: حوالي ٢.٦ كلمة في الثانية


def verdict_for(total):
    """حكم سريع على المجموع."""
    if total >= 85:
        return "قوي — جاهز للتصوير"
    if total >= 65:
        return "كويس — محتاج تظبيط"
    if total >= 40:
        return "متوسط — فيه حاجة مهمة ناقصة"
    return "ضعيف — أحسن تعيد كتابته"


def score_hook(hook, words_per_second=DEFAULT_WPS):
    """دي الدالة اللي بتستخدمها من كود تاني. بترجع قاموس بالنتيجة كلها."""
    text = normalize(hook)
    words = words_of(text)

    properties = [
        check_number(text, words),
        check_second_person(text, words),
        check_question(text, words),
        check_stakes(text, words),
        check_length(words, words_per_second),
    ]

    total = sum(item["score"] for item in properties)
    length = properties[-1]

    # أهم حاجة يصلحها = الخاصية اللي خسرت أكتر درجات
    weakest = min(properties, key=lambda item: item["score"] - item["max"])
    top_fix = None
    if weakest["fix"]:
        top_fix = {"name": weakest["name"], "fix": weakest["fix"]}

    return {
        "hook": hook.strip(),
        "score": total,
        "max_score": 100,
        "verdict": verdict_for(total),
        "word_count": len(words),
        "seconds": length["seconds"],
        "properties": properties,
        "top_fix": top_fix,
    }


# ---------------------------------------------------------------------------
# 5) الشكل اللي بيتطبع في التيرمنال
# ---------------------------------------------------------------------------

LINE = "-" * 46


def _rtl_safe(line):
    """بنحط في آخر السطر العربي علامة اتجاه مخفية (RLM).

    من غيرها، في أي مكان بيقرأ من الشمال لليمين (زي التيرمنال أو جيت هب)،
    النقطة وعلامات التنصيص اللي في آخر السطر بتقفز لأوله وتبان مقلوبة.
    العلامة دي مش بتتشاف ومش بتأثر على الكلام.
    """
    if any("\u0600" <= char <= "\u06FF" for char in line):
        return line + "\u200f"
    return line


def format_result(result):
    """تحويل النتيجة لكلام مقروء."""
    lines = []
    lines.append(LINE)
    lines.append("الهوك: %s" % result["hook"])
    lines.append(LINE)
    lines.append("السكور: %d / %d — %s" % (result["score"], result["max_score"], result["verdict"]))
    lines.append("الطول: %d كلمة ≈ %.1f ثانية" % (result["word_count"], result["seconds"]))
    lines.append("")

    for index, prop in enumerate(result["properties"], start=1):
        if prop["score"] == prop["max"]:
            mark = "✅"
        elif prop["score"] > 0:
            mark = "➖"
        else:
            mark = "❌"
        lines.append("%d) %s — %d/%d %s" % (index, prop["name"], prop["score"], prop["max"], mark))
        if prop["found"]:
            lines.append("   اللي لقيته: " + "، ".join(prop["found"]))
        if prop["fix"]:
            lines.append("   تصلحها: " + prop["fix"])
        lines.append("")

    if result["top_fix"]:
        lines.append("أهم حاجة تصلحها: %s — %s" % (result["top_fix"]["name"], result["top_fix"]["fix"]))
        lines.append("")
    return "\n".join(_rtl_safe(line) for line in lines)


# ---------------------------------------------------------------------------
# 6) سطر الأوامر
# ---------------------------------------------------------------------------


def read_hooks_from_file(path):
    """ملف فيه هوك في كل سطر. السطور اللي بتبدأ بـ # بتتخطى."""
    hooks = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line and not line.startswith("#"):
                hooks.append(line)
    return hooks


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="مقياس هوك الفيديوهات بالعربي: خمس خصائص وسكور من ١٠٠.",
        epilog="مثال: python3 hookscore.py \"جوجل بتمنحك ٣ فيديوهات في الشهر… ببلاش، ومحدش قالك.\"",
    )
    parser.add_argument("hook", nargs="*", help="الهوك نفسه، بين علامتين تنصيص")
    parser.add_argument("--file", help="ملف فيه هوك في كل سطر")
    parser.add_argument("--json", action="store_true", help="اطبع النتيجة JSON عشان تستخدمها في كود تاني")
    parser.add_argument("--wps", type=float, default=DEFAULT_WPS,
                        help="سرعة الكلام: كلمة في الثانية (الافتراضي 2.6)")
    args = parser.parse_args(argv)

    hooks = []
    if args.file:
        hooks = read_hooks_from_file(args.file)
    elif args.hook:
        hooks = [" ".join(args.hook)]
    elif not sys.stdin.isatty():
        hooks = [line.strip() for line in sys.stdin if line.strip()]
    else:
        parser.error("اكتب الهوك: python3 hookscore.py \"الهوك هنا\" أو استخدم --file")

    if not hooks:
        print("مفيش هوك أقراه.", file=sys.stderr)
        return 1

    results = [score_hook(hook, words_per_second=args.wps) for hook in hooks]

    if args.json:
        data = results[0] if len(results) == 1 else results
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    for result in results:
        print(format_result(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
