#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مقياس هوك الفيديوهات بالعربي — Arabic hook scorer.

الاستخدام السريع:
    python3 hookscore.py "٥ أوامر في ويندوز هتوفّر عليك وقت كبير"

مع العنوان والغلاف والبدائل:
    python3 hookscore.py --title "العنوان" --thumb "نص الغلاف" --alts "الهوك"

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

# التشكيل والتطويل بنشيلهم عشان الكلمات تتقارن ببعضها صح:
# "هتوفّر" و"هتوفر" يبقوا نفس الكلمة.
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


# حروف بتيجي ملزوقة في أول الكلمة ومش بتغيّر معناها: وبياناتك = بياناتك
PREFIXES = ("وال", "بال", "فال", "لل", "ال", "و", "ف", "ب", "ل")


def word_variants(word):
    """الكلمة وكل أشكالها من غير حرف زيادة في الأول."""
    forms = {word}
    for prefix in PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= 3:
            forms.add(word[len(prefix):])
    return forms


def in_any(word, wordset):
    """الكلمة دي في القائمة، بأي شكل من أشكالها؟"""
    return any(form in wordset for form in word_variants(word))


# --- المطابقة بأشكال الكلمة -------------------------------------------------
# القوايم كانت حرفية، فـ«بتتسرب» مكانتش تلاقي «سرب»، و«وانت مش واخد بالك»
# كانت بتتلقط كأن فيها «خد بالك». بنشيل من كلمة النص السوابق واللواحق
# الشائعة في العامية (بـ، بتـ، هـ، هتـ، ـك، ـها…)، وبعدها بنقارن
# الأشكال. المطابقة دي بتتطبق على قوايم المعنى بس (خسارة، رهان، حاجات
# محسوسة، مخاطبة، أرقام ووحدات)، مش على أدوات الربط زي «كان» و«بس».

VERB_PREFIXES = (
    "وال", "بال", "فال", "كال", "لل", "ال", "است", "مست", "هت", "هن",
    "بت", "بي", "بن", "ات", "من", "ان", "ه", "ب", "ت", "ن", "ي",
    "ا", "و", "ف", "ل", "م", "س",
)

# اللواحق دي ملكية/مفعول (بياناتك ← بيانات، موبايلك ← موبايل). الجمع
# (ات، ون، ين) مش هنا عن قصد: «حسابات» مش «حساب»، و«تطبيقات» مش «تطبيق».
POSSESSIVE_SUFFIXES = ("ها", "هم", "هن", "كم", "كن", "نا", "ك", "ه")

# ملاحظة: جربنا كمان مطابقة بالجذر (شيل حروف العلة)، بس «تطبيقات»
# و«طبقات» طلعوا نفس الجذر، والغلط ده أغلى من اللي بيكسبه. فالمطابقة
# بالاشكال بس: سوابق على النص، ولواحق على النص، وسوابق تعريف على القايمة.


def _strip_prefixes(word):
    """كل أشكال الكلمة بعد شيل سابقة أو أكتر: بتتسرب ← تسرب ← سرب."""
    forms = {word}
    frontier = [word]
    while frontier:
        current = frontier.pop()
        for prefix in VERB_PREFIXES:
            if current.startswith(prefix) and len(current) - len(prefix) >= 3:
                shorter = current[len(prefix):]
                if shorter not in forms:
                    forms.add(shorter)
                    frontier.append(shorter)
    return forms


def stems(word):
    """أشكال الكلمة اللي في النص: بتتسرب ← تتسرب ← تسرب ← سرب، وموبايلك ← موبايل."""
    forms = _strip_prefixes(word)
    with_suffixes = set()
    for form in forms:
        for suffix in POSSESSIVE_SUFFIXES:
            if form.endswith(suffix) and len(form) - len(suffix) >= 3:
                with_suffixes.add(form[:-len(suffix)])
    return forms | with_suffixes


_ITEM_CACHE = {}


# سوابق بتتشاف على عناصر القوايم بس (أداة تعريف وحروف جر). بنشيل سوابق
# الفعل من ناحية النص، مش من ناحية القايمة، عشان «موبايلك» مايتقشّرش لـ«يلك».
ITEM_PREFIXES = ("وال", "بال", "فال", "كال", "لل", "ال", "و", "ف", "ب", "ل")


def item_keys(item):
    """مفاتيح عنصر من قايمة: شكله وشكل من غير أداة التعريف أو حرف جر."""
    if item in _ITEM_CACHE:
        return _ITEM_CACHE[item]
    forms = {item}
    for prefix in ITEM_PREFIXES:
        # ٤ حروف على الأقل بعد شيل السابقة: «ورقه» ← «رقه» كانت بتلقط «سرقه».
        if item.startswith(prefix) and len(item) - len(prefix) >= 4:
            forms.add(item[len(prefix):])
    _ITEM_CACHE[item] = forms
    return forms


def stem_set(items):
    """مفاتيح قايمة كلمات كاملة."""
    bag = set()
    for item in items:
        if " " not in item:
            bag |= item_keys(item)
    return bag


_STEM_CACHE = {}


def stems_of(list_name, items):
    if list_name not in _STEM_CACHE:
        _STEM_CACHE[list_name] = stem_set(items)
    return _STEM_CACHE[list_name]


def in_stems(word, list_name, items):
    """الكلمة دي بتطابق أي شكل من أشكال القايمة؟"""
    return bool(stems(word) & stems_of(list_name, items))


def phrase_in(text, phrase):
    """العبارة موجودة ككلمات كاملة، مش جوه كلمة أكبر: «خد بالك» ≠ «واخد بالك».
    أول كلمة بتقبل أداة تعريف أو حرف جر ملزوق، زي «الشات جي بي تي»."""
    parts = phrase.split()
    first = r"(?:وال|بال|فال|كال|لل|ال|و|ف|ب|ل)?" + re.escape(parts[0])
    pattern = r"(?<!\w)" + r"\s+".join([first] + [re.escape(part) for part in parts[1:]]) + r"(?!\w)"
    return re.search(pattern, text) is not None


def word_matches(text, words, item):
    """عنصر من قايمة: عبارة ككلمات كاملة، أو كلمة بأشكالها."""
    if " " in item:
        return phrase_in(text, item)
    return any(item in stems(word) for word in words)


# ---------------------------------------------------------------------------
# 2) الكلمات اللي بندور عليها
# ---------------------------------------------------------------------------

ARABIC_INDIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"

NUMBER_WORDS = _norm_list([
    "واحد", "واحده", "اتنين", "تنين", "تلات", "تلاته", "ثلاث", "ثلاثه",
    "اربعه", "اربع", "خمسه", "خمس", "سته", "ست", "سبعه", "سبع",
    "تمانيه", "تمان", "تسعه", "تسع", "عشره", "عشر", "عشرين",
    "ميه", "مية", "مائه", "الف", "مليون", "مليار", "نص", "ربع", "تلت",
])

# الوحدة اللي بعد الرقم هي اللي بتخليه رقم حقيقي: "٣ فيديوهات" مش "٣".
UNIT_WORDS = _norm_list([
    "ثانيه", "ثواني", "دقيقه", "دقايق", "ساعه", "ساعات", "يوم", "ايام",
    "اسبوع", "اسابيع", "شهر", "شهور", "سنه", "سنين", "كلمه", "كلمات",
    "خطوه", "خطوات", "فيديو", "فيديوهات", "حاجه", "حاجات", "امر", "اوامر",
    "مره", "مرات", "جنيه", "دولار", "جيجا", "ميجا", "كيلو", "متر", "بالميه",
    "فيالميه", "طلب", "طلبات", "اداه", "ادوات", "طريقه", "طرق", "سطر",
    "سطور", "مقطع", "مقاطع", "حلقه", "حلقات", "درس", "دروس",
    "اعداد", "اعدادات", "بند", "بنود", "ورقه", "اوراق", "طبقه", "طبقات",
])

SECOND_PERSON_WORDS = _norm_list([
    "انت", "انتي", "انتم", "انتو", "انتوا",
    "عليك", "معاك", "عندك", "ليك", "لك", "فيك", "بيك", "منك", "عنك",
    "بتاعك", "بتاعتك", "نفسك", "لوحدك", "بنفسك", "لوحدكم", "بتاعكم",
])

IMPERATIVE_WORDS = _norm_list([
    "اكتب", "بص", "شوف", "حط", "افتح", "جرب", "خد", "سيب", "قول", "اعمل",
    "اختار", "شيل", "اقفل", "ركز", "افتكر", "تعالى", "ادخل", "اقرا", "اسمع",
    "سجل", "فكر", "قرر", "انسى", "خليك", "استنى", "اسال", "دوس", "قفل",
    "مسح", "ابدأ", "ابدء", "جربها", "خلي", "اعرف", "تخيل", "خمن",
])

# كلمات بتخلص بحرف الكاف ومش مخاطبة، عشان منغلطش فيها
NOT_SECOND_PERSON = _norm_list([
    "كذلك", "هناك", "هنالك", "كداب", "شريك", "سمك", "ملاك", "ادراك",
    "امتلاك", "تحريك", "تشكيك", "شباك", "بتبقي", "كده", "كدا", "كمان",
    "اشتراك", "مبارك", "تبارك",
])

NOT_SECOND_PERSON_SET = set(NOT_SECOND_PERSON)

QUESTION_WORDS = _norm_list([
    "ايه", "ليه", "ليش", "ازاي", "كيف", "هل", "مين", "امتي", "فين",
    "كام", "انهي", "انهى", "ايش", "علاش",
])

QUESTION_MARKS = ("؟", "?")

# افتتاحيات مستهلكة: مش سؤال حقيقي، وأغلب الناس بتعديها
QUESTION_CLICHES = _norm_list(["هل تعلم", "هل كنت تعلم", "هل سمعت", "تخيل معايا", "خمن معايا"])

STRONG_CONTRAST = _norm_list([
    "وانت فاكر", "وانت مفتكر", "لكن", "بدل ما", "بالعكس", "عكس اللي",
    "الحقيقه ان", "المشكله مش", "ده مش", "مش بس", "محدش قالك", "محدش بيقولك",
    "اللي محدش", "غير ان", "وبقي", "وبقى", "والنهارده", "وانت مش واخد بالك",
    "وانت مش واخد", "بس الحقيقه", "الفرق ان", "طيب لو",
])

WEAK_CONTRAST = _norm_list(["بس", "لسه", "كان", "كانت", "بقى", "بقي", "دلوقتي"])

# الماضي والحاضر مع بعض = تضاد: "كانت عاصمة… والفلاحين بيحرثوا فوقها"
PAST_MARKERS = _norm_list(["كان", "كانت", "كانوا", "زمان", "قديما", "سابقا", "اصلا", "الاصل"])
PRESENT_MARKERS = _norm_list(["النهارده", "دلوقتي", "حاليا", "بقى", "بقت", "لسه", "دلوقت"])

# حاجات محسوسة: مكان، أداة، ورقة، جهاز. الهوك اللي فيه حاجة بالاسم بيتمسك.
CONCRETE_WORDS = _norm_list([
    "قريه", "معبد", "تمثال", "حجر", "حجاره", "ارض", "مدينه", "فلاحين",
    "طين", "شات", "موبايل", "تليفون", "جهاز", "صوره", "كاميرا", "فيديو",
    "حساب", "ايميل", "باسورد", "رابط", "موقع", "تطبيق", "ابليكيشن",
    "اعداد", "اعدادات", "فاتوره", "ورقه", "كارت", "بنك", "فلوس", "شغل",
    "موديل", "كود", "ملف", "سيرفر", "شبكه", "واي فاي", "شاحن", "بطاريه",
    "شاشه", "ساعه", "سياره", "بيت", "مطبخ", "اوضه", "سفر", "مطار",
    "تذكره", "مستشفي", "دكتور", "دوا", "درس", "كتاب", "قناه", "صفحه",
    "بوست", "تعليق", "اشتراك", "سعر", "خصم", "عقد", "شركه", "مكتب",
    "اجتماع", "قسيمه", "سجل", "كاميرا", "مقطع", "صوت", "لغه", "برنامج",
])

# أسماء بتتعرف على طول: بلد، شركة، شخصية، مكان
NAMES = _norm_list([
    "مصر", "القاهره", "الاسكندريه", "الجيزه", "اسوان", "الاقصر",
    "جوجل", "ويندوز", "يوتيوب", "تيك توك", "فيسبوك", "انستجرام", "واتساب",
    "تليجرام", "امازون", "مايكروسوفت", "ابل", "اندرويد", "ايفون", "لينكس",
    "شات جي بي تي", "جيميناي", "كلود", "نيتفليكس", "اوبن ايه اي",
    "برنيس", "صا الحجر", "هيرودوت", "هيراكليون", "بوذا", "سيرابيس",
    "البحر الاحمر", "البحر المتوسط", "روما", "اليونان", "الهند",
])

DANGER_WORDS = _norm_list([
    "خساره", "خسر", "تخسر", "خسرت", "ضاع", "تضيع", "ضيعت", "ضايع",
    "فقد", "تفقد", "فقدت", "اتسرق", "سرق", "بيسرق", "هاك", "هاكر",
    "اختراق", "مخترق", "خطر", "خطرك", "تحذير", "احذر", "غلط", "غلطه",
    "غلطتك", "مشكله", "مشاكل", "مصيبه", "فشل", "هتندم", "تندم",
    "احتيال", "نصب", "فخ", "مكشوف", "مكشوفه", "مسروق", "مسروقه",
    "ممنوع", "ممنوعه", "بتدفع", "بتخسر", "بيسرب", "سرب", "مسربه",
])

STAKES_WORDS = _norm_list([
    "فلوس", "فلوسك", "حسابك", "حساب", "بياناتك", "بيانات", "معلوماتك",
    "معلومات", "باسورد", "شاتك", "ايميلك", "صورك", "شغلك", "سمعتك",
    "موبايلك", "جهازك", "ملفاتك", "عمرك", "وقتك", "صحتك", "حياتك",
    "خصوصيتك", "كلمهالسر", "كودالتحقق", "كارتك", "بطاقتك", "رقمك",
    "اسرارك", "شاشتك", "كاميرتك", "صوتك", "وشك", "بيتك",
])

BENEFIT_WORDS = _norm_list([
    "توفر", "وفر", "هتوفر", "توفير", "اسرع", "احسن", "افضل", "ببلاش",
    "مجانا", "سر", "اسرار", "حصري", "بسهوله", "محدشقالك", "مجاني",
])

DANGER_PHRASES = _norm_list([
    "خد بالك", "مش امن", "مش مضمون", "بياخد منك", "بتدي لحد", "بيسحب منك",
])

# افتتاحيات عامة: أقوى سبب في الدنيا إن الهوك يبقى ضعيف
GENERIC_OPENERS = _norm_list([
    "في الفيديو ده", "في الفيديو دا", "في الحلقه دي", "في الحلقه ده",
    "النهارده هنتكلم", "هنتكلم عن", "هنشرح", "موضوع مهم", "حاجه مهمه",
    "حاجات كتير", "ناس كتير", "كلنا عارفين", "من غير مقدمات", "خلينا نتكلم",
    "في المقطع ده", "عايز اتكلم", "النهارده هنشوف", "تعالوا نتكلم",
])

# كلام بيضعّف الجملة: بيسيب لنفسه باب يهرب منه
HEDGE_WORDS = _norm_list([
    "ممكن", "يمكن", "تقريبا", "غالبا", "نوعا", "شويه", "برضه", "يعني",
])

# مبالغة: بتجيب كليك مرة وتخسّر ثقة على المدى الطويل
HYPE_WORDS = _norm_list([
    "صدمه", "كارثه", "مفاجأه", "مفاجاه", "هيغير حياتك", "لازم تشوف",
    "اقوي", "اسوا", "مرعب", "مذهل", "لا يصدق", "خطير جدا", "محدش يعرف",
    "هتنبهر", "انفجار", "نهايه العالم",
])

STOPWORDS = set(_norm_list([
    "في", "من", "على", "عن", "الى", "اللي", "التي", "الذي", "ان", "انه",
    "انك", "هو", "هي", "ده", "دي", "دا", "مع", "كل", "بس", "او", "و",
    "ثم", "لو", "لما", "بعد", "قبل", "بين", "عشان", "علشان", "زي", "كده",
    "مش", "ما", "لا", "ولا", "انت", "انا", "احنا", "هنا", "فيه", "فيها",
    "بقي", "بقى", "كان", "كانت", "يكون", "هتكون", "مفيش", "عند", "عندك",
    "حاجه", "حاجات", "شي", "شويه", "كتير", "جدا", "اكتر", "اقل", "او",
    "محدش", "ناس", "انت", "انتا", "النهارده", "امبارح", "بكره",
]))


# ---------------------------------------------------------------------------
# 3) الخمس خصائص — كل واحدة بتتدرّج، مش علامة كاملة أو صفر
# ---------------------------------------------------------------------------
# كل خاصية بترجع قاموس فيه:
#   name   : اسم الخاصية بالعربي
#   score  : الدرجة اللي خدتها
#   max    : أقصى درجة (كل خاصية من 20)
#   found  : اللي لقيته في الهوك (فاضي لو ملقاش حاجة)
#   fix    : اللي المفروض تعمله (فاضي لو الدرجة كاملة)
#   why    : سبب الدرجة في سطر واحد


def _digit_words(words):
    """فهرست الكلمات اللي فيها أرقام (عربي أو إنجليزي)."""
    hits = []
    for index, word in enumerate(words):
        if any(char in ARABIC_INDIC_DIGITS for char in word) or word.isdigit():
            hits.append((index, word))
    return hits


def _has_unit_after(words, index):
    """بعد الرقم فيه وحدة؟ "٣ فيديوهات" أيوه، "٣" لوحدها لأ."""
    for following in words[index + 1:index + 3]:
        if in_stems(following, "unit", UNIT_WORDS):
            return True
    return False


def check_number(text, words):
    """خاصية 1: رقم محدد (٢٠ درجة).

    رقم لوحده درجة نص، رقم مع وحدة درجة كاملة، وعدد بالكلام أقل من الاتنين.
    """
    digits = _digit_words(words)
    with_unit = [(index, word) for index, word in digits if _has_unit_after(words, index)]
    number_words = [(index, word) for index, word in enumerate(words)
                    if in_stems(word, "number", NUMBER_WORDS)]
    number_words_with_unit = [
        (index, word) for index, word in number_words if _has_unit_after(words, index)
    ]

    if with_unit:
        score = 15
        found = ["رقم مع وحدة: %s %s" % (word, words[index + 1]) for index, word in with_unit[:2]]
        why = "رقم محدد ومربوط بحاجة — ده أقوى شكل للرقم."
    elif digits:
        score = 11
        found = ["رقم من غير وحدة: " + word for _, word in digits[:2]]
        why = "فيه رقم، بس من غير وحدة (ثانية، حاجة، خطوة) فمش بيقول حاجة."
    elif number_words_with_unit:
        score = 9
        found = ["عدد بالكلام مع وحدة: %s %s" % (word, words[index + 1])
                 for index, word in number_words_with_unit[:2]]
        why = "العدد مكتوب بالكلام مش بالرقم — أضعف شوية من الرقم."
    elif number_words:
        score = 5
        found = ["عدد بالكلام: " + word for _, word in number_words[:2]]
        why = "عدد بالكلام من غير وحدة — المشاهد مش بيمسك حاجة."
    else:
        score = 0
        found = []
        why = "مفيش أي رقم."

    fix = ""
    if score == 0:
        fix = "حط رقم أو عدد مكان الكلام العام: «٣ حاجات» بدل «حاجات كتير»، أو «١٥ ثانية» بدل «شوية ثواني»."
    elif score < 15:
        fix = "قرّب الرقم من حاجة محسوسة: «٣ فيديوهات»، «١٥ ثانية»، «٧ كيلو» — مش رقم سايب في الهوا."

    return {
        "key": "number",
        "name": "رقم محدد",
        "score": score,
        "max": 15,
        "found": found,
        "fix": fix,
        "why": why,
    }


def _second_person_hits(words):
    """(قوي، تخمين) — «ـك» في آخر الكلمة مخاطبة كاملة، و«بتـ» لسه تخمين."""
    strong = []
    guessed = []
    for index, word in enumerate(words):
        if (in_stems(word, "second", SECOND_PERSON_WORDS)
                or in_stems(word, "imperative", IMPERATIVE_WORDS)):
            strong.append((index, word))
        elif (word.endswith("ك") and len(word) >= 4
              and not any(form in NOT_SECOND_PERSON_SET
                          for form in _strip_prefixes(word))):
            # «موبايلك»، «حسابك»، «صورك»: دي مخاطبة صريحة في العامية، مش تخمين.
            # أسماء زي «اشتراك» و«شريك» مستثناة، عشان مايتحسبوش مخاطبة.
            strong.append((index, word))
        elif word.startswith("بت") and len(word) >= 4:
            guessed.append((index, word))
    return strong, guessed


def check_second_person(text, words):
    """خاصية 2: مخاطبة المشاهد (٢٠ درجة).

    المخاطبة الصريحة في أول كام كلمة هي اللي بتفرق. التخمين على آخر الكلمة
    (حسابك، بتكتب) بيدّي درجة نص، لأنه مش مضمون.
    """
    strong, guessed = _second_person_hits(words)
    early = [item for item in strong if item[0] < 5]

    if early or len(strong) >= 2:
        score = 20
        found = [word for _, word in strong[:3]]
        why = "المشاهد متكلم معاه على طول، من أول الجملة."
    elif strong:
        score = 14
        found = [word for _, word in strong[:3]]
        why = "فيه مخاطبة، بس جاية متأخرة — المشاهد بيسمع عن نفسه في آخر الجملة."
    elif guessed:
        score = 10
        found = ["%s (تخمين)" % word for _, word in guessed[:3]]
        why = "فيه فعل بيبدأ بـ«بت» — غالبًا مخاطبة، بس مش مضمون."
    else:
        score = 0
        found = []
        why = "مفيش مخاطبة للمشاهد خالص."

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
        "why": why,
    }


def _question_part(text, words):
    """(درجة، اللي لقيته، السبب) لبروز السؤال في الهوك."""
    word_index = None
    found_word = ""
    for index, word in enumerate(words):
        if in_any(word, QUESTION_WORDS):
            word_index = index
            found_word = word
            break
    has_mark = any(mark in text for mark in QUESTION_MARKS)
    cliche = next((item for item in QUESTION_CLICHES if phrase_in(text, item)), "")

    found = []
    if found_word:
        found.append("كلمة سؤال: " + found_word)
    if has_mark:
        found.append("علامة سؤال")

    if cliche:
        score = 8 if has_mark else 6
        why = "السؤال من النوع المستهلك («%s») — عدّاه الناس." % cliche
    elif found_word and word_index <= 8:
        score = 20
        why = "سؤال حقيقي في أول الجملة — المشاهد لازم يسمع الجواب."
    elif found_word:
        score = 15
        why = "فيه سؤال، بس متأخر — الجمهور ممكن يكون سبق."
    elif has_mark:
        score = 12
        why = "علامة استفهام من غير كلمة سؤال — إشارة سؤال، بس مش صريحة."
    else:
        score = 0
        why = "مفيش سؤال."
    return score, found, why


def _contrast_part(text, words):
    """(درجة، اللي لقيته، السبب) للتضاد أو القلب: «كانت… وبقت»، «وانت فاكر»."""
    strong = next((item for item in STRONG_CONTRAST if phrase_in(text, item)), "")
    weak = [word for word in words if in_any(word, WEAK_CONTRAST)]
    past = next((word for word in words if in_any(word, PAST_MARKERS)), "")
    present = next((word for word in words if in_any(word, PRESENT_MARKERS)), "")
    if not present:
        # فعل حاضر: بيحرثوا، بيعملوا، بيتحفظ. «بياناتك» مش فعل، رغم إنها بتبدأ بـ«بي».
        present = next((word for word in words
                        if word.startswith("بي") and len(word) >= 5
                        and not word.endswith("ك")), "")
    if not strong and past and present:
        return 16, ["تضاد: %s ← %s" % (past, present)], \
            "فيه زمانين في جملة واحدة («%s» وبعدها «%s») — ده قلب بيخلّي المشاهد يستنى." % (past, present)
    if strong:
        return 16, ["تضاد: " + strong], "فيه قلب واضح في الجملة («%s») — ده اللي بيخلي المشاهد يكمل." % strong
    if len(weak) >= 2:
        return 10, ["إشارات تضاد: " + "، ".join(dict.fromkeys(weak[:3]))], \
            "فيه إشارات تضاد، بس مش قوية زي «كانت… وبقت»."
    return 0, [], ""


def check_hook(text, words):
    """خاصية 3: خطّاف (٢٠ درجة) — سؤال حقيقي أو تضاد بيقلب التوقع."""
    question_score, question_found, question_why = _question_part(text, words)
    contrast_score, contrast_found, contrast_why = _contrast_part(text, words)

    if question_score >= contrast_score:
        score, found, why = question_score, question_found, question_why
        kind = "سؤال"
    else:
        score, found, why = contrast_score, contrast_found, contrast_why
        kind = "تضاد"

    fix = ""
    if score == 0:
        fix = ("افتح بسؤال حقيقي («إيه اللي بيحصل لما…؟») أو بتضاد («اللي بيعمله ده مش X، ده Y»). "
               "أي حاجة تخلّي المشاهد مستني الجواب.")
    elif score < 20:
        fix = ("كمّل الخطّاف: كلمة سؤال (إيه، ليه، إزاي) + علامة استفهام (؟) في أول ٦ كلمات، "
               "أو قلب واضح: «كانت كذا… وبقت كذا».")

    return {
        "key": "hook",
        "name": "خطّاف (سؤال أو تضاد)",
        "score": score,
        "max": 20,
        "found": found[:3],
        "fix": fix,
        "why": why,
        "kind": kind,
    }


def _find_hits(text, words, items):
    """بندور على كل عنصر: عبارة ككلمات كاملة، وكل كلمة بتاخد أقرب عنصر ليها
    (مش كل جذر ليها)، عشان اللي بيتلقى يبقى كلمة واحدة مفهومة لكل كلمة."""
    word_stems = {word: stems(word) for word in words}
    hits = []
    for item in items:
        if " " in item and phrase_in(text, item):
            hits.append(item)
    for word in words:
        best = ""
        for item in items:
            if " " in item:
                continue
            if item_keys(item) & word_stems[word] and len(item) > len(best):
                best = item
        if best and best not in hits:
            hits.append(best)
    return hits


def check_stakes(text, words):
    """خاصية 4: خسارة ورهان (٢٠ درجة).

    الدرجة الكاملة محتاجة الخسارة والحاجة اللي بتضيع مع بعض: «بياناتك مكشوفة».
    الخسارة لوحدها مش كفاية.
    """
    danger = _find_hits(text, words, DANGER_WORDS + DANGER_PHRASES)
    stakes = _find_hits(text, words, STAKES_WORDS)
    benefit = _find_hits(text, words, BENEFIT_WORDS)

    if danger and stakes:
        score = 20
        found = danger[:2] + stakes[:2]
        why = "فيه خسارة صريحة + الحاجة اللي بتضيع — ده اللي بيخلّي المشاهد يقف."
    elif danger:
        score = 15
        found = danger[:3]
        why = "فيه كلمة خسارة، بس مش واضح إيه اللي بيضيع بالظبط."
    elif stakes:
        score = 9
        found = stakes[:3]
        why = "فيه الحاجة اللي ممكن تضيع، بس مفيش خسارة حصلت ولا هتحصل."
    elif benefit:
        score = 6
        found = benefit[:3]
        why = "مفيش خسارة، فيه مكسب بس — والمكسب أضعف من الخسارة."
    else:
        score = 0
        found = []
        why = "مفيش لا خسارة ولا رهان."

    fix = ""
    if score == 0:
        fix = "قول المشاهد هيخسر إيه: «معلوماتك مكشوفة»، «بتدفع وانت مش واخد بالك»."
    elif score < 20:
        fix = "وصّل الخسارة بالحاجة اللي بتضيع: مش بس «حسابك» — «حسابك هيتقفل» أو «بياناتك مكشوفة»."

    return {
        "key": "stakes",
        "name": "خسارة ورهان",
        "score": score,
        "max": 20,
        "found": found[:3],
        "fix": fix,
        "why": why,
    }


def check_specific(text, words):
    """خاصية 5: حاجة محددة ومحسوسة (١٥ درجة).

    «حاجة»، «موضوع»، «ناس» مش حاجة محددة. «تمثال»، «فاتورة»، «جوجل» أيوه.
    """
    hits = []
    word_stems = {word: stems(word) for word in words}
    for name in NAMES:
        if " " in name:
            if phrase_in(text, name):
                hits.append(name)
        elif any(item_keys(name) & forms for forms in word_stems.values()):
            hits.append(name)
    concrete = stems_of("concrete", CONCRETE_WORDS)
    for word in words:
        if word in hits:
            continue
        if word_stems[word] & concrete:
            hits.append(word)

    hits = list(dict.fromkeys(hits))
    if len(hits) >= 2:
        score = 15
        why = "فيه أكتر من حاجة محددة بالاسم — المشاهد شايفها في دماغه."
    elif hits:
        score = 10
        why = "فيه حاجة محددة واحدة، بس ناقصة تفصيلة تانية."
    else:
        score = 0
        why = "الكلام كله عام: حاجة، موضوع، ناس — مفيش حاجة تشد."

    fix = ""
    if score == 0:
        fix = "بدّل الكلام العام بحاجة بالاسم: مش «حاجة في موبايلك» — «إعداد الشاشة»، «صورة في الاستوديو»."
    elif score < 15:
        fix = "زوّد حاجة محددة تانية: المكان، أو الأداة، أو الرقم اللي جنبها."

    return {
        "key": "specific",
        "name": "حاجة محددة",
        "score": score,
        "max": 15,
        "found": hits[:3],
        "fix": fix,
        "why": why,
    }


def check_length(words, words_per_second):
    """خاصية 5: الطول بالثواني (٢٠ درجة)."""
    count = len(words)
    seconds = round(count / words_per_second, 1) if words_per_second > 0 else 0.0

    if 1.5 <= seconds <= 4.5:
        score = 10
        why = "الطول مظبوط: المشاهد بيمسك الجملة قبل ما يزهق."
    elif 4.5 < seconds <= 6.0:
        score = 7
        why = "أطول من اللازم شوية."
    elif 6.0 < seconds <= 8.0:
        score = 4
        why = "طويل — ده بقى مقدمة مش هوك."
    elif 0.8 <= seconds < 1.5:
        score = 5
        why = "قصير أوي — لسه مقلش حاجة."
    elif 8.0 < seconds <= 12.0:
        score = 2
        why = "طويل جدًا."
    elif seconds > 12.0:
        score = 0
        why = "ده مش هوك، ده فقرة."
    else:
        score = 0
        why = "الهوك فاضي."

    max_words = int(4.5 * words_per_second)
    min_words = max(1, int(1.5 * words_per_second))

    fix = ""
    if score == 0:
        fix = "الهوك فاضي. اكتب جملة واحدة تتنطق في ثانية ونص لأربع ثواني ونص."
    elif seconds > 4.5:
        extra = max(0, count - max_words)
        fix = ("اقصر الهوك: احذف حوالي %d كلمة عشان يوصل لـ %d كلمة (≈ 4.5 ثانية). "
               "القاعدة: %d لـ %d كلمة." % (extra, max_words, min_words, max_words))
    elif seconds < 1.5 and count > 0:
        fix = "الهوك قصير أوي، مش هيفهم حد حاجة. زوّد كلمتين تلاتة لحد %d كلمة." % min_words

    return {
        "key": "length",
        "name": "الطول بالثواني",
        "score": score,
        "max": 10,
        "found": ["%d كلمة ≈ %.1f ثانية" % (count, seconds)] if count else [],
        "fix": fix,
        "why": why,
        "seconds": seconds,
    }


# ---------------------------------------------------------------------------
# 4) السقوف: الحاجة اللي بتخلي الدرجة العالية نادرة
# ---------------------------------------------------------------------------
# المجموع الخام مش كفاية. لو الهوك فيه عيب جوهري، بنحط سقف على السكور
# وبنقول السبب. ده اللي بيمنع إن هوك ضعيف ياخد ٨٠ ويضحك على صاحبه.

GENERIC_CAP = 50
NO_ANCHOR_CAP = 60
HEDGE_CAP = 80
HYPE_CAP = 70
HIGH_SCORE_CAP = 88
HIGH_SCORE_GATE = 90


def _cap_for_generic(text, words):
    hit = next((item for item in GENERIC_OPENERS if word_matches(text, words, item)), "")
    if not hit:
        return None
    return {
        "cap": GENERIC_CAP,
        "reason": "الهوك بيبدأ بمقدمة عامة («%s») — دي أضعف افتتاحية ممكنة." % hit,
    }


def _cap_for_no_anchor(props):
    number = _prop(props, "number")["score"]
    stakes = _prop(props, "stakes")["score"]
    question = _prop(props, "hook")["score"]
    if number or stakes > 9 or question:
        return None
    return {
        "cap": NO_ANCHOR_CAP,
        "reason": "مفيش حاجة محددة المشاهد يمسكها: لا رقم، لا خسارة، لا سؤال.",
    }


def _cap_for_hedges(words):
    hits = [word for word in words if in_any(word, HEDGE_WORDS)]
    if len(hits) < 2:
        return None
    return {
        "cap": HEDGE_CAP,
        "reason": "كلام متردد كتير (%s) — بيضعّف الجملة." % "، ".join(dict.fromkeys(hits)),
    }


def _cap_for_hype(text, words):
    hit = next((item for item in HYPE_WORDS if word_matches(text, words, item)), "")
    if not hit:
        return None
    return {
        "cap": HYPE_CAP,
        "reason": "فيه مبالغة («%s») — بتجيب ضغطة واحدة وتخسّر ثقة." % hit,
    }


def _cap_for_high_score(props):
    """عشان السكور يعدّي ٨٨، الهوك لازم يبقى كامل الأركان — مش شبه كامل."""
    missing = []
    if _prop(props, "stakes")["score"] < 20:
        missing.append("خسارة مربوطة بحاجة بتضيع")
    if _prop(props, "number")["score"] < 9 and _prop(props, "hook")["score"] < 20:
        missing.append("رقم محدد أو سؤال حقيقي")
    if _prop(props, "second_person")["score"] < 14:
        missing.append("مخاطبة صريحة للمشاهد")
    if _prop(props, "length")["score"] < 7:
        missing.append("طول مظبوط")
    if not missing:
        return None
    return {
        "cap": HIGH_SCORE_CAP,
        "reason": "وقفنا عند %d لأن الهوك مش كامل الأركان: ناقصه %s." % (
            HIGH_SCORE_CAP, "، ".join(missing)),
    }


def _prop(props, key):
    for item in props:
        if item["key"] == key:
            return item
    raise KeyError(key)


def apply_caps(text, words, props, raw):
    """بترجع (المجموع النهائي، السقوف اللي اشتغلت)."""
    caps = []
    for cap in (
        _cap_for_generic(text, words),
        _cap_for_no_anchor(props),
        _cap_for_hype(text, words),
        _cap_for_hedges(words),
        _cap_for_high_score(props),
    ):
        if cap:
            cap["applied"] = cap["cap"] < raw
            caps.append(cap)

    total = raw
    for cap in caps:
        if cap["applied"]:
            total = min(total, cap["cap"])
    return total, caps


# ---------------------------------------------------------------------------
# 5) السكور النهائي
# ---------------------------------------------------------------------------

DEFAULT_WPS = 2.6  # سرعة الكلام في الفيديو القصير: حوالي ٢.٦ كلمة في الثانية


def verdict_for(total):
    """حكم سريع على المجموع. الدرجات العالية نادرة عن قصد."""
    if total >= 85:
        return "قوي — جاهز للتصوير"
    if total >= 65:
        return "كويس — محتاج تظبيط بسيط"
    if total >= 48:
        return "متوسط — فيه حاجة مهمة ناقصة"
    if total >= 30:
        return "قليل المقومات — بيقف على حاجة واحدة"
    return "مش هوك — ده عنوان أو كلام عام"


def _confidence(props):
    """السكور ده واثق في نفسه قد إيه؟ التخمين بيقلل الثقة."""
    if _prop(props, "second_person")["score"] == 10:
        return "متوسط — المخاطبة فيها تخمين"
    guessed = any("تخمين" in item for item in _prop(props, "second_person")["found"])
    if guessed:
        return "متوسط"
    return "قوي"


def score_hook(hook, words_per_second=DEFAULT_WPS):
    """دي الدالة اللي بتستخدمها من كود تاني. بترجع قاموس بالنتيجة كلها."""
    text = normalize(hook)
    words = words_of(text)

    properties = [
        check_number(text, words),
        check_second_person(text, words),
        check_hook(text, words),
        check_stakes(text, words),
        check_specific(text, words),
        check_length(words, words_per_second),
    ]

    raw = sum(item["score"] for item in properties)
    total, caps = apply_caps(text, words, properties, raw)
    length = _prop(properties, "length")

    # أهم حاجة يصلحها = الخاصية اللي خسرت أكتر درجات
    weakest = min(properties, key=lambda item: item["score"] - item["max"])
    top_fix = None
    if weakest["fix"]:
        top_fix = {"name": weakest["name"], "fix": weakest["fix"]}

    reasons = ["%s: %d/%d — %s" % (item["name"], item["score"], item["max"], item["why"])
               for item in properties]
    reasons += [("سقف: " if cap["applied"] else "ملاحظة: ") + cap["reason"] for cap in caps]

    return {
        "hook": hook.strip(),
        "score": total,
        "raw_score": raw,
        "max_score": 100,
        "verdict": verdict_for(total),
        "word_count": len(words),
        "seconds": length["seconds"],
        "properties": properties,
        "top_fix": top_fix,
        "caps": caps,
        "reasons": reasons,
        "confidence": _confidence(properties),
    }


# ---------------------------------------------------------------------------
# 6) العنوان والغلاف
# ---------------------------------------------------------------------------

def _overlap(a_text, b_text):
    """نسبة كلمات النص الأول اللي موجودة في التاني (٠ لـ ١)."""
    a_words = set(words_of(normalize(a_text)))
    b_words = set(words_of(normalize(b_text)))
    if not a_words:
        return 0.0
    return len(a_words & b_words) / float(len(a_words))


def _title_verdict(total):
    if total >= 80:
        return "عنوان قوي"
    if total >= 60:
        return "عنوان كويس — محتاج تظبيط"
    if total >= 40:
        return "عنوان متوسط"
    return "عنوان ضعيف — محدش هيدوس عليه"


def score_title(title, hook=""):
    """تقييم العنوان (١٠٠ درجة): الطول، الحاجة المحددة، الخطّاف، والنضافة."""
    text = normalize(title)
    words = words_of(text)
    checks = []

    length = len(title.strip())
    if length <= 60:
        checks.append({"name": "الطول", "score": 25, "max": 25,
                       "note": "%d حرف — بيبان كامل على الموبايل." % length})
    elif length <= 80:
        checks.append({"name": "الطول", "score": 12, "max": 25,
                       "note": "%d حرف — بيتقطع في آخر سطر على الموبايل." % length})
    else:
        checks.append({"name": "الطول", "score": 0, "max": 25,
                       "note": "%d حرف — طويل، الناس بتقرا أول ٦٠ حرف بس." % length})

    specific = check_specific(text, words)
    if specific["score"] >= 10:
        checks.append({"name": "حاجة محددة", "score": 25, "max": 25,
                       "note": "فيه حاجة محددة: " + "، ".join(specific["found"][:2])})
    else:
        checks.append({"name": "حاجة محددة", "score": 0, "max": 25,
                       "note": "العنوان كله كلام عام — مفيش حاجة بالاسم ولا رقم."})

    hook_prop = check_hook(text, words)
    if hook_prop["score"] >= 16:
        checks.append({"name": "خطّاف", "score": 25, "max": 25, "note": hook_prop["why"]})
    elif hook_prop["score"] >= 9:
        checks.append({"name": "خطّاف", "score": 14, "max": 25, "note": hook_prop["why"]})
    else:
        checks.append({"name": "خطّاف", "score": 0, "max": 25,
                       "note": "مفيش سؤال ولا تضاد — العنوان بيقول الموضوع وخلاص."})

    hype = next((item for item in HYPE_WORDS if item in text), "")
    repeats = bool(hook) and _overlap(title, hook) >= 0.6
    clean_note = "نضيف."
    clean = 25
    if hype:
        clean = 0
        clean_note = "فيه مبالغة («%s») — بتجيب ضغطة وتخسّر ثقة." % hype
    elif repeats:
        clean = 8
        clean_note = "العنوان شبه الهوك بالحرف — خسرت فرصة تقول حاجة تانية."
    checks.append({"name": "نضافة", "score": clean, "max": 25, "note": clean_note})

    total = sum(item["score"] for item in checks)
    if hype:
        total = min(total, 45)
    return {
        "title": title.strip(),
        "score": total,
        "max_score": 100,
        "verdict": _title_verdict(total),
        "checks": checks,
    }


def score_thumbnail(thumb_text, hook=""):
    """تقييم نص الغلاف (١٠٠ درجة): قصير، فيه حاجة قوية، ومش مكرر الهوك."""
    text = normalize(thumb_text)
    words = words_of(text)
    checks = []

    count = len(words)
    if count == 0:
        checks.append({"name": "الطول", "score": 0, "max": 34, "note": "الغلاف فاضي."})
    elif count <= 4:
        checks.append({"name": "الطول", "score": 34, "max": 34,
                       "note": "%d كلمة — قليل، بيتقري في نص ثانية." % count})
    elif count <= 6:
        checks.append({"name": "الطول", "score": 20, "max": 34,
                       "note": "%d كلمة — أطول من اللازم لغلاف." % count})
    else:
        checks.append({"name": "الطول", "score": 0, "max": 34,
                       "note": "%d كلمة — محدش بيقراها على الموبايل." % count})

    strength = check_number(text, words)["score"] + check_stakes(text, words)["score"]
    if strength >= 15:
        checks.append({"name": "حاجة قوية", "score": 33, "max": 33,
                       "note": "فيه رقم أو خسارة — دي اللي بتوقف السكROLL."})
    elif strength > 0:
        checks.append({"name": "حاجة قوية", "score": 15, "max": 33,
                       "note": "فيه حاجة، بس ضعيفة."})
    else:
        checks.append({"name": "حاجة قوية", "score": 0, "max": 33,
                       "note": "مفيش رقم ولا خسارة على الغلاف."})

    overlap = _overlap(thumb_text, hook) if hook else 0.0
    if hook and overlap >= 0.5:
        checks.append({"name": "مش مكرر", "score": 0, "max": 33,
                       "note": "نص الغلاف مكرر الهوك — الغلاف والهوك بيكملوا بعض مش بيتكرروا."})
    else:
        checks.append({"name": "مش مكرر", "score": 33, "max": 33,
                       "note": "الغلاف بيقول حاجة زيادة عن الهوك." if hook else "مفيش هوك للمقارنة."})

    total = sum(item["score"] for item in checks)
    return {
        "thumbnail": thumb_text.strip(),
        "score": total,
        "max_score": 100,
        "verdict": _title_verdict(total),
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# 7) بدائل جاهزة للهوك
# ---------------------------------------------------------------------------

def _anchor(hook):
    """أقوى كلمة في الهوك نعتمد عليها في البدائل: حاجة محددة أو اسم."""
    originals = words_of(hook)
    normalized = [normalize(word) for word in originals]
    fallback = ""
    fallback_norm = ""
    for original, word in zip(originals, normalized):
        if len(word) < 4 or word in STOPWORDS:
            continue
        if in_any(word, NUMBER_WORDS) or in_any(word, UNIT_WORDS):
            continue
        if in_any(word, CONCRETE_WORDS) or in_any(word, NAMES):
            return original, word
        if len(word) > len(fallback_norm):
            fallback, fallback_norm = original, word
    return fallback, fallback_norm


def _stake_word(hook):
    """الحاجة اللي بتضيع في الهوك، أو «بياناتك» لو مفيش."""
    normalized = [normalize(word) for word in words_of(hook)]
    for word in normalized:
        if in_any(word, STAKES_WORDS):
            return word
    return "بياناتك"


ALTERNATIVE_FRAMES = [
    ("رقم", "٣ حاجات في %(anchor)s محدش بيقولها لك… وأولهم بتعمله كل يوم وانت مش واخد بالك."),
    ("خسارة", "%(anchor)s… وانت فاكر إنه في أمان. %(stake)s مكشوفة، واللي واخدها مش بيسألك."),
    ("سؤال", "%(anchor)s… إيه اللي بيحصل لما تسيبه ١٥ ثانية؟ %(stake)s على المحك."),
]


def suggest_hooks(hook):
    """٣ بدائل جاهزة، وكل واحدة متقيّمة بنفس القواعد عشان تعرف أحسن واحدة فيهم."""
    anchor, anchor_norm = _anchor(hook)
    if not anchor:
        return {"anchor": "", "items": [],
                "note": "مفيش كلمة محددة في الهوك أعتمد عليها — اكتب الجملة الأساسية الأول."}

    stake = _stake_word(hook)
    base = score_hook(hook)
    items = []
    for style, frame in ALTERNATIVE_FRAMES:
        text = frame % {"anchor": anchor, "stake": stake}
        result = score_hook(text)
        items.append({
            "style": style,
            "text": text,
            "score": result["score"],
            "verdict": result["verdict"],
            "beats_hook": result["score"] > base["score"],
        })
    items.sort(key=lambda item: item["score"], reverse=True)
    return {"anchor": anchor, "stake": stake, "items": items, "hook_score": base["score"]}


# ---------------------------------------------------------------------------
# 8) المقارنة بمكتبة المجال
# ---------------------------------------------------------------------------

def compare_to_library(hook, field=None):
    """هوكك جنب هوكس شغالة في نفس المجال: المتوسط، الأقوى، والفرق في كل خاصية."""
    import hook_library

    field = field if field in hook_library.FIELDS else hook_library.DEFAULT_FIELD
    results = [score_hook(item) for item in hook_library.hooks_for(field)]
    mine = score_hook(hook)

    field_avg = round(sum(item["score"] for item in results) / float(len(results)), 1)
    best = max(results, key=lambda item: item["score"])

    gaps = []
    for prop in mine["properties"]:
        field_prop = sum(
            _prop(result["properties"], prop["key"])["score"] for result in results
        ) / float(len(results))
        gaps.append({
            "key": prop["key"],
            "name": prop["name"],
            "mine": prop["score"],
            "max": prop["max"],
            "field": round(field_prop, 1),
            "gap": round(field_prop - prop["score"], 1),
        })
    gaps.sort(key=lambda item: item["gap"], reverse=True)

    return {
        "field": field,
        "field_name": hook_library.FIELDS[field]["name"],
        "count": len(results),
        "field_average": field_avg,
        "my_score": mine["score"],
        "best_hook": best["hook"],
        "best_score": best["score"],
        "gaps": gaps,
    }


# ---------------------------------------------------------------------------
# 9) الشكل اللي بيتطبع في التيرمنال
# ---------------------------------------------------------------------------

LINE = "-" * 46
RLM = chr(0x200F)


def _rtl_safe(line):
    """علامة اتجاه مخفية في آخر السطر العربي، عشان علامات الترقيم تبان في مكانها."""
    if any(chr(0x600) <= char <= chr(0x6FF) for char in line):
        return line + RLM
    return line


def format_result(result):
    """تحويل نتيجة الهوك لكلام مقروء، مع سبب لكل درجة."""
    lines = [LINE, "الهوك: %s" % result["hook"], LINE]
    lines.append("السكور: %d / %d — %s" % (result["score"], result["max_score"], result["verdict"]))
    lines.append("الطول: %d كلمة ≈ %.1f ثانية" % (result["word_count"], result["seconds"]))
    lines.append("الثقة في التقييم: " + result["confidence"])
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
        lines.append("   السبب: " + prop["why"])
        if prop["fix"]:
            lines.append("   تصلحها: " + prop["fix"])
        lines.append("")

    applied = [cap for cap in result["caps"] if cap.get("applied")]
    if applied:
        lines.append("سقوف اشتغلت (عشان كده السكور اتقص):")
        for cap in applied:
            lines.append("  - " + cap["reason"])
        lines.append("")

    if result["top_fix"]:
        lines.append("أهم حاجة تصلحها: %s — %s" % (result["top_fix"]["name"], result["top_fix"]["fix"]))
        lines.append("")

    if result["score"] >= 65:
        strong = [prop for prop in result["properties"] if prop["score"] == prop["max"]]
        if strong:
            lines.append("ليه السكور عالي: " + "، ".join(prop["name"] for prop in strong))
            lines.append("")
    return "\n".join(_rtl_safe(line) for line in lines)


def format_title(title_result):
    lines = [LINE, "العنوان: %s" % title_result["title"], LINE,
             "سكور العنوان: %d / %d — %s" % (title_result["score"], title_result["max_score"],
                                            title_result["verdict"])]
    for check in title_result["checks"]:
        lines.append("  %s — %d/%d" % (check["name"], check["score"], check["max"]))
        lines.append("     " + check["note"])
    lines.append("")
    return "\n".join(_rtl_safe(line) for line in lines)


def format_thumbnail(thumb_result):
    lines = [LINE, "نص الغلاف: %s" % thumb_result["thumbnail"], LINE,
             "سكور الغلاف: %d / %d — %s" % (thumb_result["score"], thumb_result["max_score"],
                                           thumb_result["verdict"])]
    for check in thumb_result["checks"]:
        lines.append("  %s — %d/%d" % (check["name"], check["score"], check["max"]))
        lines.append("     " + check["note"])
    lines.append("")
    return "\n".join(_rtl_safe(line) for line in lines)


def format_alternatives(suggestions):
    lines = [LINE, "بدائل جاهزة (كل واحدة متقيّمة بنفس القواعد):", LINE]
    if not suggestions["items"]:
        lines.append(suggestions.get("note", "مفيش بدائل."))
        lines.append("")
        return "\n".join(_rtl_safe(line) for line in lines)
    for item in suggestions["items"]:
        lines.append("[%s] %d/100 — %s" % (item["style"], item["score"], item["verdict"]))
        lines.append(item["text"])
        if not item["beats_hook"]:
            lines.append("(أقل من هوكك — عدّلها أو سيب هوكك)")
        lines.append("")
    return "\n".join(_rtl_safe(line) for line in lines)


def format_comparison(comparison):
    lines = [LINE, "المقارنة بمجال: %s (%d هوك)" % (comparison["field_name"], comparison["count"]), LINE,
             "متوسط الهوكس الشغالة في المجال: %.1f / 100" % comparison["field_average"],
             "أقوى هوك في المجال: %d / 100" % comparison["best_score"],
             "  «%s»" % comparison["best_hook"],
             "هوكك: %d / 100" % comparison["my_score"],
             ""]
    gaps = [gap for gap in comparison["gaps"] if gap["gap"] > 0]
    if gaps:
        lines.append("الفرق بالظبط (المجال ← انت):")
        for gap in gaps[:3]:
            lines.append("  %s: %.1f ← %d (فرق %.1f)" % (gap["name"], gap["field"], gap["mine"], gap["gap"]))
    else:
        lines.append("مفيش خاصية انت أقل من متوسط المجال فيها.")
    lines.append("")
    return "\n".join(_rtl_safe(line) for line in lines)


# ---------------------------------------------------------------------------
# 10) سطر الأوامر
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


def build_report(result, title=None, thumb=None, alts=False, compare=False, field=None):
    """كل حاجة في قاموس واحد، عشان --json يبقى مفيد في الكود التاني."""
    data = dict(result)
    if title:
        data["title_result"] = score_title(title, result["hook"])
    if thumb:
        data["thumbnail_result"] = score_thumbnail(thumb, result["hook"])
    if alts:
        data["alternatives"] = suggest_hooks(result["hook"])
    if compare:
        data["comparison"] = compare_to_library(result["hook"], field)
    return data


def main(argv=None):
    import hook_library

    parser = argparse.ArgumentParser(
        description="مقياس هوك الفيديوهات بالعربي: ست خصائص وسكور من ١٠٠.",
        epilog="مثال: python3 hookscore.py --title \"العنوان\" --alts \"الهوك\"",
    )
    parser.add_argument("hook", nargs="*", help="الهوك نفسه، بين علامتين تنصيص")
    parser.add_argument("--file", help="ملف فيه هوك في كل سطر")
    parser.add_argument("--json", action="store_true", help="اطبع النتيجة JSON")
    parser.add_argument("--wps", type=float, default=DEFAULT_WPS, help="سرعة الكلام: كلمة في الثانية")
    parser.add_argument("--title", help="العنوان اللي هيتحط على الفيديو")
    parser.add_argument("--thumb", help="نص الغلاف (اللي مكتوب على الصورة)")
    parser.add_argument("--alts", action="store_true", help="٣ بدائل جاهزة للهوك")
    parser.add_argument("--compare", action="store_true", help="قارن بمكتبة هوكس المجال")
    parser.add_argument("--field", default=hook_library.DEFAULT_FIELD,
                        help="المجال: " + "، ".join(hook_library.field_names()))
    parser.add_argument("--full", action="store_true", help="كل حاجة: بدائل ومقارنة")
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

    if args.full:
        args.alts = True
        args.compare = True

    reports = [build_report(score_hook(hook, words_per_second=args.wps),
                            title=args.title, thumb=args.thumb,
                            alts=args.alts, compare=args.compare, field=args.field)
               for hook in hooks]

    if args.json:
        data = reports[0] if len(reports) == 1 else reports
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    for report in reports:
        print(format_result(report))
        if "title_result" in report:
            print(format_title(report["title_result"]))
        if "thumbnail_result" in report:
            print(format_thumbnail(report["thumbnail_result"]))
        if "alternatives" in report:
            print(format_alternatives(report["alternatives"]))
        if "comparison" in report:
            print(format_comparison(report["comparison"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
