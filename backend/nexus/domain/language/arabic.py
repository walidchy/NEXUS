"""Darija written in Arabic letters, turned into the Latin spelling that the other rules know.

The hearing model writes Darija this way, and so do many people. Common words are looked up. Every other word is
spelled letter by letter, which is enough: verbs and names are compared by their consonants.
"""

import re

_LETTER = re.compile("[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")
# What is written above and below the letters: the doubling of `قلّب`, the short vowels, the ending of `شكراً`.
MARKS = "\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed"
_MARKS = re.compile(f"[{MARKS}\u0640\u200c-\u200f]")
_LETTERS = {
    **dict(
        zip(
            "ابتثجحخدذرزسشصضطظعغفقكلمنه",
            [
                "a",
                "b",
                "t",
                "t",
                "j",
                "7",
                "kh",
                "d",
                "d",
                "r",
                "z",
                "s",
                "ch",
                "s",
                "d",
                "t",
                "d",
                "3",
                "gh",
                "f",
                "9",
                "k",
                "l",
                "m",
                "n",
                "h",
            ],
            strict=True,
        )
    ),
    **{"أ": "a", "إ": "i", "آ": "a", "ٱ": "a", "ى": "a", "ة": "a", "ء": "", "ئ": "", "ؤ": "o"},
    **{"گ": "g", "ڭ": "g", "ݣ": "g", "ڨ": "g", "پ": "p", "ڤ": "v", "چ": "ch", "ژ": "j", "ک": "k", "ی": "i"},
    **{str(digit): str(digit) for digit in range(10)},
    **{chr(0x660 + digit): str(digit) for digit in range(10)},
}
# Words that steer a sentence, with the spelling used in the word lists.
_WORDS = {
    word: latin
    for latin, spellings in {
        # Questions
        "wach": "واش وش",
        "chno": "شنو شنوا اشنو أشنو شنوة",
        "ach": "اش أش",
        "3lach": "علاش",
        "kifach": "كيفاش كفاش",
        "chkoun": "شكون",
        "fin": "فين",
        "ch7al": "شحال",
        "fo9ach": "فوقاش وقتاش",
        "chmen": "شمن",
        # People and politeness
        "ana": "انا أنا",
        "nta": "نتا انت أنت نت",
        "nti": "نتي",
        "khoya": "خويا خوي اخويا أخويا اخي أخي",
        "sahbi": "صاحبي صحبي",
        "3afak": "عافاك عفاك",
        "chokran": "شكرا",
        "yallah": "يالله يلاه يلا",
        "aji": "اجي أجي",
        "salam": "سلام السلام",
        # Wanting, saying, being able
        "bghit": "بغيت باغي بغينا",
        "bghitek": "بغيتك بغيتاك",
        "khassni": "خاصني خصني خاصنا",
        "khassek": "خاصك خصك",
        "t9der": "تقدر تقد",
        "n9der": "نقدر",
        "glt": "قلت گلت كلت",
        "goul": "قول گول",
        "lik": "ليك لك",
        "liya": "ليا ليّا",
        "li": "لي",
        "bach": "باش",
        "belli": "بلي باللي بأن",
        "ila": "الا إلا ايلا إيلا",
        "7it": "حيت",
        # Small words
        "w": "و",
        "f": "ف في فـ",
        "b": "ب",
        "l": "ل ال",
        "3la": "على عل ع",
        "mn": "من",
        "m3a": "مع",
        "dyal": "ديال",
        "dyali": "ديالي",
        "dyalek": "ديالك",
        "dyalo": "ديالو ديالها",
        "had": "هاد هذا هد هذه",
        "hadi": "هادي هدي",
        "hada": "هادا هدا",
        "hadak": "هاداك هداك داك",
        "hadik": "هاديك هديك ديك",
        "hadchi": "هادشي هدشي هادالشي",
        "dakchi": "داكشي دكشي",
        "chi": "شي",
        "daba": "دابا دبا الان الآن",
        "ghir": "غير غي",
        "tani": "تاني ثاني عاوتاني",
        "mazal": "مازال مزال",
        "safi": "صافي",
        "walo": "والو",
        "temma": "تما تمة لهيه",
        "hna": "هنا هنايا",
        "ma": "ما",
        "machi": "ماشي",
        "la": "لا",
        "lla": "لالا",
        "iyeh": "ايه إيه ايوا اييه",
        "ah": "اه آه أه",
        "wakha": "واخا وخا واخة",
        "chwiya": "شوية شويا",
        "bezzaf": "بزاف بزّاف",
        "kolchi": "كلشي كولشي",
        # What is asked for most
        "fte7": "افتح إفتح أفتح",
        "serchi": "سيرشي سرشي سورشي سيرتشي",
        "search": "سيرش السيرش سرش السرش سورش السورش سيرتش السيرتش",
        "recherche": "البحث روشيرش الروشيرش لاروشيرش ريشيرش لاريشيرش",
        "b7et": "بحث ابحث إبحث أبحث",
        "tapi": "تايبي تايپي تيبي طابي تابي طيبي",
        "onglet": "اونغلي أونغلي لونغلي لونجلي اونكلي لونكلي لونگلي",
        "tab": "طاب الطاب تاب التاب",
        "page": "صفحة الصفحة باج الباج لاباج",
        # The computer
        "pc": "بيسي البيسي بسي حاسوب الحاسوب كمبيوتر الكمبيوتر اورديناتور الاورديناتور",
        "ram": "رام الرام",
        "cpu": "بروسيسور البروسيسور المعالج",
        "batterie": "بطارية البطارية باتري الباتري لاباتري",
        "disque": "ديسك الديسك",
        "t9il": "تقيل ثقيل تقيلة ثقيلة",
        "sout": "صوت الصوت",
        "volume": "فوليم الفوليم فوليوم الفوليوم",
        "sa3a": "ساعة الساعة",
        "nhar": "نهار النهار",
        "microphone": "ميكروفون الميكروفون",
        "micro": "ميكرو الميكرو",
        "projet": "مشروع المشروع بروجي البروجي بروجيه البروجيه",
        "projets": "مشاريع المشاريع",
        "site": "موقع الموقع سيت السيت",
        "app": "تطبيق التطبيق ابليكاسيون لابليكاسيون برنامج البرنامج لوجيسيال",
        "dossier": "دوسي الدوسي ضوسي الضوسي مجلد المجلد فولدر الفولدر",
        "fichier": "ملف الملف فيشي الفيشي",
        "fichiers": "ملفات الملفات فيشيات الفيشيات",
        "downloads": "تحميلات التحميلات تنزيلات التنزيلات دانلود الدانلود داونلود الداونلود تيليشارجمون"
        " تيليشارجمونت التيليشارجمونت تيليشارجمو تيليشارجمان",
        "documents": "وثائق الوثائق مستندات المستندات دوكيمون",
        "desktop": "بيرو البيرو ديسكتوب الديسكتوب",
        "photos": "صور الصور تصاور التصاور",
        "videos": "فيديوهات الفيديوهات",
        "navigateur": "متصفح المتصفح نافيكاتور النافيكاتور لنافيكاتور",
        "workspace": "وركسبيس الوركسبيس",
        "environnement": "انفيرونمون",
        "error": "خطأ الخطأ",
        "erreur": "ايرور الايرور ايغور",
        "ecran": "شاشة الشاشة ايكران الايكران ليكران",
        "dow": "ضو الضو ضوء الضوء",
        "dark": "دارك الدارك",
        "mode": "مود المود",
        "wifi": "ويفي الويفي وايفاي الوايفاي",
        "bluetooth": "بلوتوث البلوتوث بلوتوت البلوتوت بلوتوس البلوتوس",
        "corbeille": "كوربي لاكوربي كوربيل لاكوربيل كوربيي لاكوربيي",
        "luminosite": "لومينوزيتي لالومينوزيتي ليمينوزيتي لاليمينوزيتي",
        "musique": "موسيقى الموسيقى موسيقا الموسيقا موزيكا الموزيكا ميوزيك الميوزيك موزيك الموزيك",
        "chanson": "اغنية أغنية الاغنية الأغنية اغاني أغاني الاغاني الأغاني غنية الغنية",
        "song": "سونغ السونغ سونڭ السونڭ سونك السونك سونج السونج صونغ الصونغ",
        "play": "بلاي پلاي",
        "video": "فيديو الفيديو",
        "film": "فيلم الفيلم",
        "internet": "انترنت الانترنت انترنيت الانترنيت لانترنيت",
        "google": "كوكل كوكول قوقل غوغل جوجل گوگل",
        "calculator": "حاسبة الحاسبة كالكولاتريس لاكالكولاتريس الالة الآلة",
        "settings": "اعدادات الاعدادات الإعدادات إعدادات سيتينغ باراميتر الباراميتر",
        "model": "موديل الموديل",
        "kayakol": "كياكل كاياكل كياكول",
        "kaystahlek": "كيستهلك كتستهلك كايستهلك",
        "wakel": "واكل واكلة",
        "kaykhdem": "كيخدم كتخدم",
        "khddam": "خدام خداما",
        "libre": "خاوي خاوية فاضي فاضية",
        "3amer": "عامر عامرة معمر",
        "me7loul": "محلول محلولة مفتوح مفتوحة",
        # Days and durations
        "kol": "كل كول",
        "lyoum": "اليوم ليوم",
        "d9i9a": "دقيقة دقيقه",
        "d9ay9": "دقايق دقائق دقايقة",
        "swaye3": "سوايع ساعات",
        "tanya": "ثانية تانية",
        "twani": "ثواني تواني ثوان",
        "tnin": "تنين اثنين إثنين",
        "tlat": "تلات ثلاثاء تلاتاء ثلاثا",
        "larb3": "اربعاء أربعاء اربع لاربع لاربعا",
        "khmis": "خميس",
        "jem3a": "جمعة جمعه",
        "sebt": "سبت",
        "7ed": "حد احد أحد",
        # What is said to NEXUS itself
        "gelti": "قلتي گلتي ڭلتي كلتي",
        "baraka": "بركة باراكا براكا بركا",
        "te2enni": "تأني تاني التأني",
        "t2ekked": "تأكد تاكد تأكّد",
        "darija": "دارجة داريجة",
        "l3arbiya": "العربية لعربية عربية",
        "lfransawiya": "الفرنسية لفرنسية فرنسية الفرنساوية فرنساوية الفرنسوية",
        "lingliziya": "الانجليزية الإنجليزية الانكليزية النكليزية النگليزية انجليزية نكليزية لنكليزية",
        "lkhir": "الخير لخير",
        "llah": "الله",
        "tali": "تالي تالية جاي جاية",
        "annuli": "انيلي أنيلي انولي أنولي",
        "end": "اند إند أند",
        "zerba": "زربة",
        "jehd": "جهد",
        "nexus": "نيكسوس نكسوس نيكسس نكسس",
        "jarvis": "جارفيس جارڤيس دجارفيس جارفس",
        "stop": "ستوب سطوب",
        "ok": "اوكي أوكي اوك أوك اوكاي",
        "merci": "ميرسي مرسي",
        "port": "بور بورت بورط",
        "wa7ed": "واحد وحد",
        "ness": "نص نصف",
        "mya": "مية مائة مئة",
        "khamsa": "خمسة خمسه",
        "9ell": "قل",
        "fenetra": "فنيترة فينيترة فنيطرة نافذة",
    }.items()
    for word in spellings.split()
}
_ARTICLE = re.compile("^(?:وال|فال|بال|لل|ال)(?=..)")


def is_arabic(text: str) -> bool:
    return bool(_LETTER.search(text))


def spelled(word: str) -> str:
    """`يوتوب` → `yotob`, `كروم` → `krom`: near enough to compare by sound."""
    letters = _MARKS.sub("", word)
    out: list[str] = []
    for index, letter in enumerate(letters):
        after = letters[index + 1 : index + 2]
        if letter == "و":
            out.append("w" if index == 0 or after in {"ا", "ي", "ى"} else "o")
        elif letter in {"ي", "ی"}:
            out.append("y" if index == 0 or after == "ا" else "i")
        else:
            # `الbackend`: the article in Arabic letters, tied to a word that was never taken out of Latin ones.
            out.append(_LETTERS.get(letter, letter.casefold() if letter.isascii() and letter.isalnum() else ""))
    return "".join(out)


def listed(word: str) -> str | None:
    """The spelling of the lists for a word that is in them, with its article or without."""
    bare = _MARKS.sub("", word)
    if found := _WORDS.get(bare):
        return found
    short = _ARTICLE.sub("", bare)
    if short != bare:
        return _WORDS.get(short)
    # Darija says the article with one letter, and many write it that way: `لبروجي`, `لميكرو`.
    return _WORDS.get(bare[1:]) if bare.startswith("ل") and len(bare) >= 4 else None


def latin(word: str) -> str:
    """The word as the lists spell it, or letter by letter without its article."""
    return listed(word) or spelled(_ARTICLE.sub("", _MARKS.sub("", word)))


def tied(word: str) -> int:
    """How many letters at the start are a word of their own: `فاليوتوب` is `ف` and `اليوتوب`."""
    bare = _MARKS.sub("", word)
    if bare in _WORDS or len(bare) < 5:
        return 0
    return 1 if re.match("^(?:[وفبكل]ال|لل)", bare) else 0


def may_be_tied(word: str) -> bool:
    """`وقلب` can be `و` and `قلب`, or one word. Only the lists of verbs and names can tell."""
    bare = _MARKS.sub("", word)
    return bare not in _WORDS and len(bare) >= 3 and bare[0] in "وفبل"
