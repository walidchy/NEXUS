"""What the voices say: the wake phrases in many accents, and sentences that must not wake NEXUS.

A French, Spanish or Turkish voice reads “Jarvis” with the sounds of its own language, so the phrases are
also spelled the way a speaker of that language would say them.
"""

HEY_JARVIS, WAKE_UP_JARVIS, HEY_NEXUS = "hey_jarvis", "wake_up_jarvis", "hey_nexus"
NAMES = (HEY_JARVIS, WAKE_UP_JARVIS, HEY_NEXUS)

CALLS: dict[str, dict[str, list[str]]] = {
    "en": {
        HEY_JARVIS: ["Hey Jarvis.", "Hey, Jarvis!", "Hey Jarvis?"],
        WAKE_UP_JARVIS: ["Wake up Jarvis.", "Wake up, Jarvis!", "Wake up Jarvis!"],
        HEY_NEXUS: ["Hey Nexus.", "Hey, Nexus!", "Hey Nexus?"],
    },
    "fr": {
        HEY_JARVIS: ["Hey Jarvis !", "Hé Jarvis.", "Hey Djarvis !", "Eh Djarvisse.", "Hé Jarvisse !"],
        WAKE_UP_JARVIS: ["Wake up Jarvis !", "Ouéïk eup Djarvisse.", "Ouéke eup Jarvis !", "Wek ap Jarvisse."],
        HEY_NEXUS: ["Hey Nexus !", "Hé Nexus.", "Hé Nexusse !", "Eh Nexusse."],
    },
    "ar": {
        HEY_JARVIS: ["هاي جارفيس", "هاي جارفيس!", "هي جارفيس", "هاي دجارفيس"],
        WAKE_UP_JARVIS: ["ويك أب جارفيس", "وايك أب جارفيس!", "ويك اب دجارفيس"],
        HEY_NEXUS: ["هاي نيكسوس", "هاي نكسس!", "هي نيكسس"],
    },
    "es": {
        HEY_JARVIS: ["Jei Yarvis.", "Jei, Yarvis!", "Ey Yarvis."],
        WAKE_UP_JARVIS: ["Güeik ap Yarvis.", "Ueik ap, Yarvis!"],
        HEY_NEXUS: ["Jei Nexus.", "Ey, Nexus!"],
    },
    "it": {
        HEY_JARVIS: ["Ehi Giarvis.", "Hei Giarvis!"],
        WAKE_UP_JARVIS: ["Ueik ap Giarvis.", "Ueich ap, Giarvis!"],
        HEY_NEXUS: ["Ehi Nexus.", "Hei Nexus!"],
    },
    "pt": {
        HEY_JARVIS: ["Rei Djárvis.", "Ei Djárvis!"],
        WAKE_UP_JARVIS: ["Ueiqui áp Djárvis.", "Ueique ap, Djárvis!"],
        HEY_NEXUS: ["Rei Néxus.", "Ei Nécsus!"],
    },
    "tr": {
        HEY_JARVIS: ["Hey Carvis.", "Hey, Carvis!"],
        WAKE_UP_JARVIS: ["Veyk ap Carvis.", "Veyk ap, Carvis!"],
        HEY_NEXUS: ["Hey Neksus.", "Hey, Neksıs!"],
    },
    "ro": {
        HEY_JARVIS: ["Hei Giarvis.", "Hei, Giarvis!"],
        WAKE_UP_JARVIS: ["Ueic ap Giarvis.", "Ueic ap, Giarvis!"],
        HEY_NEXUS: ["Hei Nexus.", "Hei, Nexus!"],
    },
    "ca": {
        HEY_JARVIS: ["Hei Jarvis.", "Ei Djarvis!"],
        WAKE_UP_JARVIS: ["Ueic ap Djarvis.", "Ueic ap, Jarvis!"],
        HEY_NEXUS: ["Hei Nexus.", "Ei, Nexus!"],
    },
    "de": {
        HEY_JARVIS: ["Hey Dschawis.", "Hey, Dscharwis!"],
        WAKE_UP_JARVIS: ["Wäik ap Dscharwis.", "Weik ap, Dschawis!"],
        HEY_NEXUS: ["Hey Nexus.", "Hey, Nexus!"],
    },
    "hi": {
        HEY_JARVIS: ["हे जार्विस", "हे, जार्विस!"],
        WAKE_UP_JARVIS: ["वेक अप जार्विस", "वेक अप, जार्विस!"],
        HEY_NEXUS: ["हे नेक्सस", "हे, नेक्सस!"],
    },
    "fa": {
        HEY_JARVIS: ["هی جارویس", "هی، جارویس!"],
        WAKE_UP_JARVIS: ["ویک آپ جارویس", "ویک آپ، جارویس!"],
        HEY_NEXUS: ["هی نکسوس", "هی، نکسوس!"],
    },
}

# Close to a wake phrase, or a part of one. The orders of NEXUS are here too: they come after the phrase, not before.
OTHERS: dict[str, list[str]] = {
    "en": """Hey.|Hey you.|Hey there.|Hey Travis.|Hey Marvin.|Hey Jason, come here.|Hey Charles.|Hey Garfield.|Hey Harvey.
Hey Siri.|Hey Google.|Okay Google.|Alexa, stop.|Hey Cortana.|Hey Jennifer, how are you?|Hey Chavez.|Hey, starve us.
Harvest.|He harvests wheat.|Harvard is a university.|A jar of jam.|The service is down.|She carves it.|Nervous.|He was nervous.
Jarvis is a character in a film.|I watched Jarvis yesterday.|My friend is called Jarvis.|Jars of ice.|Charge this.|Target.
Wake up.|Wake up now.|Wake up early.|Wake up Charles.|Wake up, it is late.|Wake up Travis.|Make up.|Break up with him.|Wait up.
Take a harvest.|We cup the service.|Walk up the hill.|Next.|Next, please.|Next is us.|Next to us.|Hey, next.|Hey, next is yours.
Texas.|Hey Texas.|Lexus.|A new Lexus.|Hey Alexis.|Hey Lexus.|Reflexes.|It connects us.|The nexus of the two roads.|Nexus is running.
I opened the Nexus folder.|The annexes are long.|Hey, that is mine.|Hey, what is this?|Hey, just this.|Hey, neck and shoulders.
Prepare Sentinel AI.|Is PostgreSQL running?|Why is my computer slow?|Open my downloads folder.|Start the backend and the frontend.
Remind me in twenty minutes to check the build.|Stop everything you started.|What did you do yesterday?|Run the tests.|Undo that.
Play some music.|Turn the volume down.|What time is it?|I will call you later.|Let us go.|Thank you very much.|Good morning.|Good night.
Could you close the door?|The meeting starts at nine.|I just want to sleep.|He is always late.|This is the best one.|Where is my phone?""".replace(
        "\n", "|"
    ).split("|"),
    "fr": """Hé.|Hé toi.|Eh bien.|J'arrive.|Et j'arrive.|J'avais raison.|Je rêvais.|Service.|Le service est arrêté.|Nerveux.|Il est nerveux.
Hé Travis.|Hé Marvin.|Hé Charles.|Hé, j'arrive.|Hé, regarde ça.|Des jarres vides.|Jarvis est un personnage.|J'ai vu Jarvis hier.
Réveille-toi.|Le week-end.|Ouais, je vais.|Ouais, d'accord.|Une annexe.|L'annexe est fermée.|Les annexes.|Des réflexes.|C'est complexe.
L'index est prêt.|Nexus est ouvert.|J'ai ouvert le dossier Nexus.|Hé, l'annexe.|Le Texas.|Une Lexus.|Hé Alexis.|Prochain.
Démarre le backend.|Pourquoi mon ordinateur est lent ?|Ouvre mes téléchargements.|Arrête tout.|Fais le point.|Vérifie PostgreSQL.
Bonjour, comment ça va ?|Je t'appelle ce soir.|On se voit demain matin.|Il fait très chaud aujourd'hui.|Tu as mangé ?|Où est mon téléphone ?
Je ne sais pas encore.|Merci beaucoup.|À tout à l'heure.|C'est une bonne idée.|Attends une minute.|Ferme la porte.|Mets de la musique.""".replace(
        "\n", "|"
    ).split("|"),
    "ar": """هاي|هادي|هاديك|هاي كيداير|جاي دابا|راه جاي|جارنا خارج|جابها ليا|جاري فيس|النكسة|نقصو منها|فيق|فيق دابا|فيقني بكري
واخا|واخا دابا|ويلي ويلي|حل ليا المشروع|شوف واش خدام|علاش البيسي تقيل|سد كولشي|شنو درتي لبارح|فكرني من بعد عشرين دقيقة
السلام عليكم|لاباس عليك|فين غادي|أنا جاي دابا|تهلا فراسك|شكرا بزاف|غدا إن شاء الله|بغيت ناكل|سد الباب عافاك|فين تيليفون ديالي
هاد الشي مزيان|ما عرفتش|عيط ليا من بعد|يلاه نمشيو|شحال فالساعة|كنتفرج فالتلفازة|الجو سخون اليوم|عندي امتحان غدا""".replace(
        "\n", "|"
    ).split("|"),
}
