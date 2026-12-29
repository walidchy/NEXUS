"""First names that are common in Morocco, for a model that would take one for a word.

« لسارة » is “to Sara”, and without its vowels it is written like “left”. A name that is also a word of every day, such
as نور (light), أمل (hope) or حياة (life), is not in the list.
"""

from nexus.domain.language import arabic
from nexus.domain.language.text import fold

_NAMES = """
Ahmed أحمد, Mohamed محمد, Youssef يوسف, Omar عمر, Ali علي, Hamza حمزة, Karim كريم, Said سعيد, Rachid رشيد, Hassan حسن,
Hicham هشام, Othmane عثمان, Anas أنس, Ayoub أيوب, Soufiane سفيان, Reda رضا, Mehdi مهدي المهدي, Nabil نبيل, Driss إدريس دريس,
Abdellah عبدالله, Mustapha مصطفى, Khalid خالد, Jamal جمال, Adil عادل, Brahim إبراهيم براهيم, Ismail إسماعيل, Ilyas إلياس,
Yassine ياسين, Zakaria زكرياء زكريا, Bilal بلال, Walid وليد, Marouane مروان, Abderrahim عبدالرحيم, Abdelaziz عبدالعزيز,
Abderrahmane عبدالرحمان عبدالرحمن, Abdelilah عبدالإله, Aziz عزيز, Fouad فؤاد, Mounir منير, Samir سمير, Achraf أشرف,
Oussama أسامة, Taha طه, Younes يونس, Zouhair زهير, Mourad مراد, Jawad جواد, Kamal كمال, Larbi العربي, Hafid حفيظ,
Lahcen لحسن, Houssine الحسين حسين, Nizar نزار, Rayan ريان, Saad سعد, Imad عماد, Issam عصام, Hatim حاتم, Haitham هيثم,
Faycal فيصل, Redouane رضوان, Noureddine نورالدين, Azzedine عزالدين, Hakim حكيم, Hamid حميد, Mouad معاذ, Mohcine محسن,
Tawfik توفيق, Yahya يحيى,
Sara سارة سارا, Fatima فاطمة, Khadija خديجة, Salma سلمى, Meryem مريم, Zineb زينب, Nadia نادية, Samira سميرة, Houda هدى,
Hind هند, Hajar هاجر, Ghita غيثة, Kenza كنزة, Chaimae شيماء, Asmae أسماء, Souad سعاد, Latifa لطيفة, Malika مليكة,
Naima نعيمة, Fatiha فتيحة, Aicha عائشة عيشة, Amina أمينة, Siham سهام, Sanae سناء, Loubna لبنى, Safae صفاء, Wafae وفاء,
Manal منال, Yousra يسرى, Hanane حنان, Karima كريمة, Rajae رجاء, Ikram إكرام, Najat نجاة, Hasna حسناء, Hafsa حفصة,
Oumaima أميمة, Soukaina سكينة, Nouhaila نهيلة, Fadwa فدوى, Ibtissam ابتسام, Ilham إلهام, Majda ماجدة, Rachida رشيدة,
Saida سعيدة, Zahra زهرة, Zoubida زبيدة, Halima حليمة, Jamila جميلة, Bouchra بشرى, Nisrine نسرين, Widad وداد, Jihane جيهان,
Nora نورة, Yasmine ياسمين, Kawtar كوثر, Assia آسية, Samia سامية, Lamia لمياء, Marwa مروة, Rania رانية رانيا,
Malak ملاك, Inas إيناس, Wissal وصال
"""


def _read(names: str) -> dict[str, str]:
    """Each way a name is written, by the key that a word of a sentence has."""
    known: dict[str, str] = {}
    for entry in names.replace("\n", " ").split(","):
        name, *written = entry.split()
        known |= {fold(name): name} | {arabic.latin(word): name for word in written}
    return known


_KNOWN = _read(_NAMES)


def person(word: str) -> str:
    """The name that this is, the way it is written in Latin letters: `a7md` and `ahmed` are Ahmed. Empty when none."""
    return _KNOWN.get(word, "")
