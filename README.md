# أدوات الفيديو العربي: تقييم الهوك + توقيت الكابشن

ريبو فيه أداتين صغيرتين، مفتوحتين، وبدون أي مكتبات خارجية:

1. **`hookscore.py`** — بتقيّم هوك الفيديو (أول جملة) والعنوان والغلاف، وتطلعلك بدائل جاهزة.
2. **`autocap.py`** — بتاخد نص التعليق والصوت، وتطلّع توقيت الكابشن من الصوت نفسه + ملف SRT + أمر ffmpeg جاهز يحرق الكابشن.

كل حاجة بالعربي المصري، وبتشتغل على ويندوز ولينكس وماك، ومحتاجة Python 3 بس (و`ffmpeg` للحرق).

## ليه عملناها

جرّبنا أداة تقييم هوك إنجليزية معروفة على تلات هوكات عربية من فيديوهاتنا. التلاتة مختلفين خالص، وواحد منهم كان الأقوى فعلاً، والأداة أدتهم نفس السكور بالحرف: ٢٥ / ١٠٠. السبب إن كل قوائم كلماتها إنجليزي، فالعربي عندها كله زي بعضه.

الأداة دي بتقرا العربي: أرقام عربي (٣) وإنجليزي (3)، مخاطبة المشاهد (انت، حسابك، اكتب)، صيغ السؤال (إيه، ليه، إزاي)، التضاد (كانت… وبقت)، وكلمات الخسارة والرهان.

## التقييم متشدد عن قصد

السكور العالي مش بيجي بالساهل، وده مقصود: أداة بتدي ٨٥ لهوك ضعيف بتضر صاحبها أكتر ما بتنفعه. عشان كده:

- **كل خاصية بتتدرّج**، مش صفر أو علامة كاملة. «٣» لوحدها مش زي «٣ فيديوهات». و«حسابك» (تخمين) مش زي «انت» (مخاطبة صريحة).
- **الخسارة لوحدها مش كفاية.** لازم تقول إيه اللي بيضيع: «بياناتك مكشوفة» بتاخد ٢٠، و«خسارة» لوحدها ١٥.
- **سقوف بتقص السكور** لما فيه عيب جوهري: مقدمة عامة («في الفيديو ده هنتكلم…») سقفها ٥٠، والمبالغة سقفها ٧٠، والكلام اللي مفيش فيه حاجة محددة سقفه ٦٠.
- **فوق ٨٨ محتاج الهوك يبقى كامل الأركان**: خسارة مربوطة بحاجة بتضيع + رقم أو سؤال + مخاطبة صريحة + طول مظبوط. ناقص ركن؟ السكور بيقف عند ٨٨ وبيقولك ناقص إيه.
- **كل درجة معاها سبب**. مفيش رقم من غير جملة تقول جاله منين.

## الست خصائص

| # | الخاصية | الدرجة | بتدور على إيه |
|---|---------|--------|----------------|
| ١ | رقم محدد | ١٥ | رقم مع وحدة («٣ فيديوهات»، «١٥ ثانية») أعلى من رقم سايب |
| ٢ | مخاطبة المشاهد | ٢٠ | انت، حسابك، بتاعك، فعل أمر. في أول ٥ كلمات أعلى، والتخمين نص درجة |
| ٣ | خطّاف | ٢٠ | سؤال حقيقي (كلمة سؤال في أول الجملة، والعلامة مش شرط) أو تضاد («كانت… وبقت») |
| ٤ | خسارة ورهان | ٢٠ | خسارة + الحاجة اللي بتضيع. الخسارة لوحدها ١٥، والحاجة لوحدها ٩ |
| ٥ | حاجة محددة | ١٥ | حاجة بالاسم: تمثال، فاتورة، جوجل، برنيس. مش «حاجة» و«موضوع» |
| ٦ | الطول بالثواني | ١٠ | عدد الكلمات ÷ سرعة الكلام، والمثالي من ١.٥ لـ ٤.٥ ثانية |

المجموع من ١٠٠:

- ٨٥ وأكتر: قوي — جاهز للتصوير (نادر)
- ٦٥ لـ ٨٤: كويس — محتاج تظبيط بسيط
- ٤٨ لـ ٦٤: متوسط — فيه حاجة مهمة ناقصة
- ٣٠ لـ ٤٧: قليل المقومات — بيقف على حاجة واحدة
- أقل من ٣٠: مش هوك — ده عنوان أو كلام عام

الدرجة بتقيس **عدد المقومات اللي في الجملة**، مش جودة الفيديو. هوك شغال بمقوم واحد ممكن ياخد ٤٠ وهو شغال عند جمهوره؛ الدرجة العالية معناها إن فيه أكتر من مقوم بيشتغل مع بعض.

## التشغيل

```bash
git clone https://github.com/ahmedkasem108-jpg/arabic-hook-score.git
cd arabic-hook-score

python3 hookscore.py "٥ أوامر في ويندوز هتوفّر عليك وقت كبير"
python3 hookscore.py --full --title "٣ إعدادات في موبايلك بتسرب صورك" --thumb "٣ إعدادات" "هوكك هنا"
python3 hookscore.py --file examples/hooks.txt
python3 hookscore.py --json "هوكك هنا"
```

## العنوان والغلاف والبدائل والمقارنة

- `--title "العنوان"` — بيقيّم العنوان على ٤ حاجات: الطول (بيبان كامل على الموبايل؟)، فيه حاجة محددة، فيه خطّاف، ونضيف من المبالغة. ولو العنوان مكرر الهوك بيقولك.
- `--thumb "نص الغلاف"` — نص الغلاف لازم يبقى قصير (٤ كلمات أو أقل)، فيه رقم أو خسارة، ومش مكرر الهوك.
- `--alts` — تلات بدائل جاهزة (رقم، خسارة، سؤال)، وكل بديل متقيّم بنفس القواعد، فبتشوف أنهي واحد أحسن من هوكك بقد إيه.
- `--compare --field tech` — بيقارن هوكك بمكتبة هوكس شغالة في نفس المجال (tech، history، general)، ويقولك الفرق في أنهي خاصية بالظبط، مش كلام عام.

مثال حقيقي من الشغل: هوك «جوجل بتمنحك ٣ فيديوهات في الشهر… ببلاش، ومحدش قالك» بياخد ٦٧، والبدائل بتاعته ٧٣ و٧٤ و٨٣، والفرق إن البدائل فيها خسارة وسؤال.

## توقيت الكابشن من الصوت (`autocap.py`)

بياخد نص التعليق + الصوت، وبيطلّع:

1. توقيت بداية ونهاية كل سطر من الصوت نفسه (onset detection على طاقة الصوت).
2. ملف SRT جاهز + ملف JSON بالتوقيتات وأجزاء الكلام.
3. أمر ffmpeg جاهز يحرق الكابشن ويحط التعليق مكان صوت الفيديو.

```bash
# من WAVات التعليق (كل مقطع في ملف = أظبط توقيت)
python3 autocap.py --script script.txt --audio seg1.wav seg2.wav seg3.wav --out caps.srt

# من الفيديو نفسه (بيستخرج الصوت بـ ffmpeg)
python3 autocap.py --script script.txt --video reel.mp4 --out caps.srt --burn out.mp4
```

إزاي بيشتغل:

- بيقيس طاقة الصوت كل ١٠ مللي ثانية، وبيحدد أجزاء الكلام والسكتات بينها.
- لو عدد ملفات الصوت = عدد مقاطع النص، كل مقطع بياخد زمن ملفه بالظبط.
- لو الصوت ملف واحد، بيقطّع المقاطع على **أطول سكتات** في التسجيل (لأن المتكلم بيقف خالص بين المقاطع)، وبعدين بيوزّع سطور الكابشن على أجزاء الكلام نفسها مش على الوقت كله.
- الكابشن بيقف عند آخر كلام في المقطع، مش بيفضل واقف على صورة ساكتة.

### الحرق (ffmpeg)

الأداة بتبني الأمر وبتنفّذه لوحدها مع `--burn out.mp4`:

```
ffmpeg -y -i reel.mp4 -map 0:v:0 -map 0:a:0? -c:a copy -vf "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,subtitles=caps.srt:force_style='FontName=Noto Naskh Arabic,FontSize=10,Outline=2,Alignment=2,MarginV=40'" -c:v libx264 -preset medium -crf 20 -shortest -movflags +faststart out.mp4
```

- `--font-size` بالبكسل (الافتراضي ٦٤ بكسل على ارتفاع ١٩٢٠)، والأداة بتحوّله لوحدات الكابشن لوحدها.
- **الخط مهم:** العربي محتاج خط فيه حروف عربية (زي Noto Naskh Arabic أو Cairo). لو الخط مش متسطّب، الأداة بتقولك قبل ما تحرق. على لينكس: `sudo apt install fonts-noto-naskh-arabic`.
- العربي بيتكتب من اليمين للشمال صح والحروف متصلة، لأن الحرق بـ libass.
- **مهم:** لو الفيديو أصلاً فيه كابشن محروق، حرقه تاني بيطلع كابشنين فوق بعض. اشتغل على الماستر النضيف.

## اللي الأدوات مش بتعمله (اقراه قبل ما تعتمد عليها)

- **التقييم بيقيس الكلام، مش المشاهدات.** مفيش أداة بتتوقع الفيو.
- **حط الكلمات المفتاحية كلها ورا بعضها بتاخد سكور عالي.** الأداة بتقيس وجود المقومات، مش إن الجملة متماسكة.
- **قواعد وقوائم كلمات، مش فهم حقيقي للغة.** السخرية واللهجة الغريبة ممكن تغلّطها.
- **مخاطبة المشاهد:** «ـك» في آخر الكلمة بتتحسب مخاطبة كاملة («موبايلك»، «حسابك»)، وفعل بيبدأ بـ«بتـ» بيتحسب نص درجة لأنه مش مضمون. أسماء زي «اشتراك» و«شريك» مستثناة، لكن ممكن يبقى فيه اسم تاني بيخلص بـ«ك» لسه مش في القايمة.
- **الطول تقدير** على سرعة كلام ثابتة. عدّلها بـ `--wps`.
- **توقيت الكابشن تقريب مش تفريغ صوتي.** بيلقط الكلام والسكتات ويوزّع النص عليهم؛ لو النص مش مطابق للصوت، التوقيت هيبقى غلط.
- **الحرق بيعيد ترميز الفيديو** (أبطأ من النسخ، بس بيضمن الكابشن).

## الاختبارات

```bash
python3 test_hookscore.py
python3 test_autocap.py
```

## الرخصة

MIT — استخدمها وعدّلها ووزّعها براحتك.

---

## English

Two small, dependency-free tools for Arabic video work.

**`hookscore.py`** scores a video hook (and its title and thumbnail text) out of 100, explains every point, and prints three ready alternatives. Scoring is deliberately strict: each property is graded rather than all-or-nothing, and caps stop a weak hook from collecting a flattering score (a generic "in this video we'll talk about..." opener caps at 50, hype caps at 70, anything above 88 needs a concrete stake plus a number or question plus direct address plus the right length). Six properties: specific number (15), direct address (20), hook question or contrast (20), loss and stakes (20), concrete detail (15), spoken length (10).

**`autocap.py`** turns a narration script plus its audio into caption timings: speech onset detection on audio energy, block boundaries snapped to the longest pauses, captions distributed over speech rather than over silence, an SRT file, a JSON timing report, and a ready ffmpeg command that burns the captions and puts the narration on the picture.

```bash
python3 hookscore.py --full --title "..." --thumb "..." "your hook"
python3 autocap.py --script script.txt --audio a.wav b.wav --out caps.srt
python3 autocap.py --script script.txt --video reel.mp4 --out caps.srt --burn out.mp4
```

Python 3 only. ffmpeg needed for burning. Tests: `python3 test_hookscore.py` and `python3 test_autocap.py`. MIT licensed.

**Limits:** the scorer reads keywords and rules, not language. It scores the words, it does not predict views. Caption timing is an alignment estimate, not speech recognition: if the script does not match the recording, the timings will be wrong.
