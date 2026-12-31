"""A question or a request, told by its form from what people say to each other."""

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.language.request import said_to_an_assistant, wants_a_document


@pytest.mark.parametrize(
    "sentence",
    [
        "And what about tomorrow?",
        "Make it shorter.",
        "OK, now translate it into French.",
        "why?",
        "No, make it blue.",
        "And now in French, please.",
        "En deux mots.",
        "Tell me more about that.",
        "Can you do that again",
        "I want you to write it in a file.",
        "Et en français ?",
        "Explique-moi ça plus simplement.",
        "Traduisez cette phrase.",
        "Où est-ce que je peux le trouver",
        "Je voudrais savoir combien ça coûte.",
        "Peux-tu l'envoyer",
        "Merci. Et maintenant, dis-moi une blague.",
        "Go on.",
        "OK, keep going.",
        # In Darija, as the hearing writes it and as people type it.
        "وزيد ليا صفحة ديال اللوكين",
        "كمّل",
        "شرح ليا هادشي",
        "بدل اللون للزرق",
        "قول ليا شحال فالساعة",
        "واش كاين شي جديد",
        "دير هادشي كامل",
        "علاش ما خدمتش",
        "شنو كاين فهاد الملف",
        "ترجمها للفرنسية",
        "عاود",
        "بغيتك تكتب ليا كود",
        "تقدر تعاون معايا فهاد البروجي",
        "سيفط ليا هاد الفيشي",
        "kemmel",
        "zid liya page dyal login",
        "chre7 liya hadchi",
        "w 3lach ma khdemch",
        "3tini chi idée 3la l-projet",
        # To whoever works in a window for the user. “Go back to the first one” was passed over on a real Windows.
        "Go back to the first one.",
        "Pick the cheapest.",
        "Try the other one.",
        "Use the first one.",
        "Fill in the form.",
        "Log in.",
        "Go to the next page.",
        "Go to my profile.",
        "Skip the ad.",
        "Accept the cookies.",
        "Reply that I will be late.",
        "Reviens au premier.",
        "Va à la page suivante.",
        "Remplis le formulaire.",
        "Connecte-toi.",
        "Réessaie.",
        "Passe la pub.",
        "wrek 3la lkherda",
        "khtar tanya",
        "3emmer lformulaire",
        "skippi lpub",
        "ورك على الزر الأزرق",
        "ختار الثانية",
    ],
)
def test_said_to_an_assistant(sentence: str) -> None:
    assert said_to_an_assistant(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "",
        "Yeah.",
        "Thank you.",
        "Oh my god.",
        "Look at that.",
        "Put it on the table.",
        "Come here.",
        "I told her we would come on Sunday.",
        "The project was updated.",
        "We are leaving at five.",
        "Merci.",
        "Non, pas maintenant.",
        "Il fait beau aujourd'hui.",
        "On va manger.",
        "Bonne nuit maman.",
        "شوف آ خويا راه جا",
        "سير جيب الخبز",
        "جيب ليا الما",
        "قلت ليها غادي نجي غدا",
        "اجي لهنا",
        "تسنى شوية",
        "الجو زوين اليوم",
        "مشيت للسوق البارح",
        "كنت كنهضر معاه",
        "كلينا الكسكس",
        "الله يهنيك",
        "safi baraka",
        "aji hna",
        "chouf hada",
        "ana ghadi nmchi daba",
        "Go to your room.",
        "Go back to bed.",
        "Go wash your hands.",
        "Pick up the phone.",
        "Use your hands.",
        "Try some.",
        "Va dans ta chambre.",
        "Reviens ici.",
        "Retourne à la maison.",
        "Descends à table.",
        "Passe-moi le sel.",
        "rje3 l dar",
        "dkhel l dar",
        "رجع للدار",
    ],
)
def test_said_to_somebody_else(sentence: str) -> None:
    assert not said_to_an_assistant(sentence)


# Said in a room, about things whose names NEXUS knows. Twenty of the 71 it was tried with were taken for orders.
IN_THE_ROOM = [
    "The one with my photos, I told her.",
    "I put the photos in my documents yesterday.",
    "You should stop smoking.",
    "Close the door please.",
    "The battery of my phone is dead.",
    "The internet is slow at my place.",
    "It's hot today.",
    "And now the weather for tomorrow.",
    "I have a meeting tomorrow with the professor.",
    "I have a meeting tomorrow.",
    "Remember when we went to Paris.",
    "Il fait chaud aujourd'hui.",
    "Ferme la porte s'il te plaît.",
    "Arrête de crier.",
    "Éteins la lumière.",
    "Mets le volume plus bas à la télé.",
    "J'ai une réunion demain matin.",
    "Sedd lbab 3afak.",
    "Jaw skhoun lyoum.",
    "Khdem mezyan bach tnje7.",
    "Tfi do.",
]


@pytest.mark.parametrize("said", IN_THE_ROOM)
async def test_what_people_say_about_doors_and_photos_is_no_order(nexus: Nexus, said: str) -> None:
    assert nexus.operator.meant(said) == ""


@pytest.mark.parametrize(
    "said",
    [
        *("open Chrome", "close Chrome", "open my documents", "what time is it?", "any new mail?"),
        *("remind me in ten minutes to call Sara", "will it rain tomorrow?", "remember that my exam is on Monday"),
        *("ferme Chrome", "7ell liya Chrome", "sedd Chrome", "mets le volume à 30", "wach kayn chi mail jdid?"),
    ],
)
async def test_an_order_needs_no_name_while_it_listens_on(nexus: Nexus, said: str) -> None:
    assert nexus.operator.meant(said)


@pytest.mark.parametrize(
    "said",
    [
        "write the same thing in a note on my desktop",
        "make a note with it",
        "save it as ideas.txt",
        "put it in a text file on my desktop",
        "9elleb w ktebha f fichier",
    ],
)
def test_a_new_document_was_asked_for(said: str) -> None:
    assert wants_a_document(said)


@pytest.mark.parametrize(
    "said",
    [
        "note it down",  # the word that writes is not a document to write in
        "note that",
        "save it as run.bat",  # what runs is asked about
        "send a note to Sara",
        "read my notes",
        "delete the note",
    ],
)
def test_no_new_document_was_asked_for(said: str) -> None:
    assert not wants_a_document(said)
