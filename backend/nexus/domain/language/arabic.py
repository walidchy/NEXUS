"""Darija written in Arabic letters, turned into the Latin spelling that the other rules know.

The hearing model writes Darija this way, and so do many people. Common words are looked up. Every other word is
spelled letter by letter, which is enough: verbs and names are compared by their consonants.
"""

import re

_LETTER = re.compile("[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")
_MARKS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u0640\u06d6-\u06ed\u200c-\u200f]")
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
        "khoya": "خويا خوي",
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
        "wakha": "واخا",
        "chwiya": "شوية شويا",
        "bezzaf": "بزاف بزّاف",
        "kolchi": "كلشي كولشي",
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
        "downloads": "تحميلات التحميلات تنزيلات التنزيلات دانلود الدانلود داونلود الداونلود تيليشارجمون",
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
        "musique": "موسيقى الموسيقى موسيقا الموسيقا موزيكا الموزيكا ميوزيك الميوزيك موزيك الموزيك",
        "chanson": "اغنية أغنية الاغنية الأغنية اغاني أغاني الاغاني الأغاني غنية الغنية",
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
            out.append(_LETTERS.get(letter, ""))
    return "".join(out)


def latin(word: str) -> str:
    """The word as the lists spell it, or letter by letter without its article."""
    bare = _MARKS.sub("", word)
    if known := _WORDS.get(bare):
        return known
    short = _ARTICLE.sub("", bare)
    if short != bare:
        return _WORDS.get(short) or spelled(short)
    return spelled(bare)


def tied(word: str) -> int:
    """How many letters at the start are a word of their own: `فاليوتوب` is `ف` and `اليوتوب`."""
    if word in _WORDS or len(word) < 5:
        return 0
    return 1 if re.match("^(?:[وفبكل]ال|لل)", word) else 0


def may_be_tied(word: str) -> bool:
    """`وقلب` can be `و` and `قلب`, or one word. Only the lists of verbs and names can tell."""
    return word not in _WORDS and len(word) >= 3 and word[0] in "وفبل"
