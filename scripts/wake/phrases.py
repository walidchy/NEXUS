"""What the voices say: the wake phrases in many accents, and sentences that must not wake NEXUS.

A French, Spanish or Turkish voice reads “Jarvis” with the sounds of its own language, so the phrases are
also spelled the way a speaker of that language would say them. In French the last letter of “Jarvis” is always
doubled: read as a French word it would lose its last sound, and nobody calls “Jarvi”, which is close to “j'arrive”.
In Arabic “wake up” carries the marks that say where no vowel follows.
"""

HEY_JARVIS, WAKE_UP_JARVIS, HEY_NEXUS = "hey_jarvis", "wake_up_jarvis", "hey_nexus"
FI9_JARVIS = "fi9_jarvis"  # “wake up” in Darija
# Each detector is a file of its own in `backend/nexus/voice/models`, so a phrase is added without touching the ones that
# are already measured.
DETECTORS = {"wake": (HEY_JARVIS, WAKE_UP_JARVIS, HEY_NEXUS), "fi9": (FI9_JARVIS,)}
# What is said over the voice of NEXUS, to stop it. No detector knows the short words: speech that is not its own stops
# it, and the hearing reads what was said after that.
OVER = (HEY_JARVIS, WAKE_UP_JARVIS, FI9_JARVIS, "stop", "7bess", "safi", "wait")
SHORT: dict[str, dict[str, list[str]]] = {
    "en": {
        "stop": ["Stop.", "Stop!"],
        "7bess": ["H'bess.", "Habess!"],
        "safi": ["Safi.", "Saffi!"],
        "wait": ["Wait.", "Wait a second."],
    },
    "fr": {
        "stop": ["Stop.", "Arrête.", "Arrête !"],
        "7bess": ["Habès !", "Hbess."],
        "safi": ["Safi.", "Saffi !"],
        "wait": ["Attends.", "Attends !", "Attends une seconde."],
    },
    "ar": {
        "stop": ["ستوب", "سطوب!"],
        "7bess": ["حبس", "حبس!", "حْبَسْ"],
        "safi": ["صافي", "صافي!", "صَافِي"],
        "wait": ["تسنى", "بلاتي", "باركا"],
    },
}

CALLS: dict[str, dict[str, list[str]]] = {
    "en": {
        HEY_JARVIS: ["Hey Jarvis.", "Hey, Jarvis!", "Hey Jarvis?"],
        WAKE_UP_JARVIS: ["Wake up Jarvis.", "Wake up, Jarvis!", "Wake up Jarvis!"],
        HEY_NEXUS: ["Hey Nexus.", "Hey, Nexus!", "Hey Nexus?"],
        FI9_JARVIS: ["Feek Jarvis.", "Feek a Jarvis!", "Feek ah Jarvis.", "Feeka Jarvis!", "Feek, Jarvis!"],
    },
    "fr": {
        HEY_JARVIS: ["Hey Jarvisse !", "Hé Jarvisse.", "Hey Djarvisse !", "Eh Djarvisse.", "Hé, Jarvisse !"],
        WAKE_UP_JARVIS: ["Wake up Jarvisse !", "Ouéïk eup Djarvisse.", "Ouéke eup Jarvisse !", "Wek ap Jarvisse."],
        HEY_NEXUS: ["Hey Nexusse !", "Hé Nexusse.", "Hé, Nexusse !", "Eh Nexusse."],
        FI9_JARVIS: ["Fik Jarvisse !", "Fik a Jarvisse.", "Fique a Djarvisse !", "Fik, Jarvisse !", "Fîk a Jarvisse !"],
    },
    "ar": {
        HEY_JARVIS: ["هاي جارفيس", "هاي جارفيس!", "هَيْ جارفيس", "هاي دجارفيس"],
        WAKE_UP_JARVIS: ["ويكْ أَبْ جارفيس", "وايكْ أَبْ جارفيس!", "وَيْكْ أَبْ دجارفيس", "وِيكَبْ جارفيس"],
        HEY_NEXUS: ["هاي نيكسوس", "هاي نكسس!", "هي نيكسس"],
        FI9_JARVIS: ["فيق جارفيس", "فيق آ جارفيس", "فيقْ أَ جارفيس", "فيقا جارفيس!", "فيق أجارفيس", "فِيق جَارْفِيس!"],
    },
    "es": {
        HEY_JARVIS: ["Jei Yarvis.", "Jei, Yarvis!", "Ey Yarvis."],
        WAKE_UP_JARVIS: ["Güeik ap Yarvis.", "Ueik ap, Yarvis!"],
        HEY_NEXUS: ["Jei Nexus.", "Ey, Nexus!"],
        FI9_JARVIS: ["Fic Yarvis.", "Fic a Yarvis!"],
    },
    "it": {
        HEY_JARVIS: ["Ehi Giarvis.", "Hei Giarvis!"],
        WAKE_UP_JARVIS: ["Ueik ap Giarvis.", "Ueich ap, Giarvis!"],
        HEY_NEXUS: ["Ehi Nexus.", "Hei Nexus!"],
        FI9_JARVIS: ["Fik Giarvis.", "Fik a Giarvis!"],
    },
    "pt": {
        HEY_JARVIS: ["Rei Djárvis.", "Ei Djárvis!"],
        WAKE_UP_JARVIS: ["Ueiqui áp Djárvis.", "Ueique ap, Djárvis!"],
        HEY_NEXUS: ["Rei Néxus.", "Ei Nécsus!"],
        FI9_JARVIS: ["Fic Djárvis.", "Fic a Djárvis!"],
    },
    "tr": {
        HEY_JARVIS: ["Hey Carvis.", "Hey, Carvis!"],
        WAKE_UP_JARVIS: ["Veyk ap Carvis.", "Veyk ap, Carvis!"],
        HEY_NEXUS: ["Hey Neksus.", "Hey, Neksıs!"],
        FI9_JARVIS: ["Fik Carvis.", "Fik a Carvis!"],
    },
    "ro": {
        HEY_JARVIS: ["Hei Giarvis.", "Hei, Giarvis!"],
        WAKE_UP_JARVIS: ["Ueic ap Giarvis.", "Ueic ap, Giarvis!"],
        HEY_NEXUS: ["Hei Nexus.", "Hei, Nexus!"],
        FI9_JARVIS: ["Fic Giarvis.", "Fic a Giarvis!"],
    },
    "ca": {
        HEY_JARVIS: ["Hei Jarvis.", "Ei Djarvis!"],
        WAKE_UP_JARVIS: ["Ueic ap Djarvis.", "Ueic ap, Jarvis!"],
        HEY_NEXUS: ["Hei Nexus.", "Ei, Nexus!"],
        FI9_JARVIS: ["Fic Djarvis.", "Fic a Djarvis!"],
    },
    "de": {
        HEY_JARVIS: ["Hey Dschawis.", "Hey, Dscharwis!"],
        WAKE_UP_JARVIS: ["Wäik ap Dscharwis.", "Weik ap, Dschawis!"],
        HEY_NEXUS: ["Hey Nexus.", "Hey, Nexus!"],
        FI9_JARVIS: ["Fiek Dscharwis.", "Fiek a Dschawis!"],
    },
    "hi": {
        HEY_JARVIS: ["हे जार्विस", "हे, जार्विस!"],
        WAKE_UP_JARVIS: ["वेक अप जार्विस", "वेक अप, जार्विस!"],
        HEY_NEXUS: ["हे नेक्सस", "हे, नेक्सस!"],
        FI9_JARVIS: ["फीक जार्विस", "फीक अ जार्विस!"],
    },
    "fa": {
        HEY_JARVIS: ["هی جارویس", "هی، جارویس!"],
        WAKE_UP_JARVIS: ["ویک آپ جارویس", "ویک آپ، جارویس!"],
        HEY_NEXUS: ["هی نکسوس", "هی، نکسوس!"],
        FI9_JARVIS: ["فیق جارویس", "فیق آ جارویس!"],
    },
}

# There are a thousand English voices and a handful of French and Arabic ones, so the English ones also say the phrases
# the way a French or an Arabic speaker would, as far as the letters of English allow it.
ACCENTS: dict[str, dict[str, list[str]]] = {
    "fr": {
        HEY_JARVIS: ["Hey Zharveess.", "Eh Zharveess!", "Eh Jarveess.", "Ay Djarveess!", "Hey Zhar-vis."],
        WAKE_UP_JARVIS: ["Weck up Zharveess.", "Wek ap Jarveess!", "Wake up Zharveess!", "Wayk erp Zharveess."],
        HEY_NEXUS: ["Eh Nexooss.", "Hey Neksewss!", "Ay Nexuss."],
        FI9_JARVIS: ["Feek Zharveess.", "Feek a Zharveess!", "Feeka Zharveess."],
    },
    "ar": {
        HEY_JARVIS: ["Hay Jarvees.", "Hi Jarfees!", "High Zharvees.", "Hey Zharfees!", "Hay Jar-fees."],
        WAKE_UP_JARVIS: ["Wayk ap Jarvees.", "Weck ab Jarfees!", "Wake ab Zharvees.", "Wayk ab Jarfees!"],
        HEY_NEXUS: ["Hi Neksoos.", "Hay Niksoos!", "High Neksas."],
        FI9_JARVIS: ["Feek Jarfees.", "Feek ah Zharvees!", "Fee ka Jarvees.", "Feeq a Jarfees!"],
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

# Closer still to one detector only: its first word with another name, and the name after another word.
NEAR: dict[str, dict[str, list[str]]] = {
    "fi9": {
        "en": """Jarvis.|Thank you Jarvis.|Stop, Jarvis.|Good morning Jarvis.|Okay Jarvis.|Listen, Jarvis.|Hey Jarvis.|Wake up Jarvis.
Speak to Jarvis.|I like Jarvis.|Ask Jarvis.|Fake service.|A week of service.|Pick a jar.|Big jars of ice.|Quick, a jar!|Fix a jar.
Week after week.|Seek a job.|Take a jar of this.|He speaks a lot.|Public service.|Thick ice.|A freak accident.|Peak hours.""".replace(
            "\n", "|"
        ).split("|"),
        "fr": """Jarvis.|Merci Jarvis.|Bonjour Jarvis.|Arrête, Jarvis.|Hé Jarvis.|Avec Jarvis.|C'est Jarvis.|Pacifique.|C'est magnifique.
Une fabrique à jouets.|L'Afrique a gagné.|Fixe la porte.|Magnifique, j'arrive.|Une fiche de service.|La musique a changé.
C'est unique, j'avoue.|Quel service !|Un trafic arrivé hier.|Une clinique à Fès.|Il critique à tort.|Le public arrive.""".replace(
            "\n", "|"
        ).split("|"),
        "ar": """جارفيس|شكرا جارفيس|صافي جارفيس|سكت آ جارفيس|سير تنعس آ جارفيس|السلام جارفيس|هاي جارفيس|أجي آ جارفيس|فين آ جارفيس
فيق آ خويا|فيق آ محمد|فيق آ الكسول|فيق راه الوقت فات|فيق دابا عندك الخدمة|فيق جا فارس|ما بغيتش نفيق|راه فاق بكري
فيقي ليا الدراري|رفيق جا فالليل|طريق الجرف|الفريق جا فالصباح|فايق ولا ناعس|صديقي جا من فاس|فيك الجهد|عتيق آ جاري
كنفيق بكري كل نهار|فيقتيني من النعاس|الدقيق غالي|شكون فيقك|فيق راه جات الطوموبيل""".replace(
            "\n", "|"
        ).split("|"),
    }
}

# What is read aloud once, so that NEXUS knows a voice (`nexus.voice.owner`). The Arabic voices need Arabic letters.
READ = {
    "read_1": {
        "en": ["Hey Jarvis, what is the weather like today?"],
        "fr": ["Hey Jarvisse, quel temps fait-il aujourd'hui ?"],
        "ar": ["هاي جارفيس، كيداير الجو اليوم؟"],
    },
    "read_2": {
        "en": ["Wake up Jarvis, open my downloads folder."],
        "fr": ["Wake up Jarvisse, ouvre mon dossier de téléchargements."],
        "ar": ["فيق جارفيس، حل ليا الدوسي ديال التيليشارجمون."],
    },
    "read_3": {
        "en": ["Hey Jarvis, remind me to call my brother tonight."],
        "fr": ["Hey Jarvisse, rappelle-moi d'appeler mon frère ce soir."],
        "ar": ["هاي جارفيس، فكرني نعيط لخويا هاد الليل."],
    },
}

# What NEXUS says while somebody speaks over it: answers as a model writes them, in the three languages of its voice.
ANSWERS: dict[str, list[str]] = {
    "en": """Your computer is using eleven gigabytes of memory out of sixteen. Chrome takes the largest part, with four gigabytes, and Visual Studio Code comes second. Nothing looks unusual.
I found three invoices in your downloads folder. They add up to one thousand three hundred and eighty-five dirhams. I have written the total into a file called total, next to them.
An API is a way for one program to ask another program for something. Think of a waiter in a restaurant: you give the order, the kitchen does the work, and the waiter brings back the result.
The backend of the shop project is running on port three thousand. The database answered in two milliseconds, and the last test run finished without an error.
Tomorrow will be mostly sunny in Rabat, with a high of nineteen degrees. There may be a little rain in the evening, so take a jacket if you go out late.
I moved twelve pictures into a new folder called Holiday. Two of them had the same name, so I kept both and added a number to the second one.
Here is the short version. The meeting was moved to Thursday at ten, the report is due on Friday, and somebody still has to book the room.
I could not reach that website. The address may be wrong, or the server may be down for a moment. Shall I try again in a few minutes?
Python was made by Guido van Rossum and first released in nineteen ninety-one. It is known for being easy to read, and it is used for the web, for data and for small scripts.
Your disk is almost full. The largest folder is Videos, with ninety gigabytes. After that come your downloads, with thirty. Do you want me to show you the largest files?
The capital of Morocco is Rabat. The largest city is Casablanca, and Marrakech is the one that most visitors know.
I have set a reminder for six o'clock. I will say it aloud, and the small window will come up as well.
That test failed because the server was not running. I started it, ran the test again, and now all twenty-four pass.
Machine learning means that a program finds the rules by itself, from many examples, instead of being told every rule by a person.""".splitlines(),
    "fr": """Ton ordinateur utilise onze gigas de mémoire sur seize. Chrome en prend la plus grande partie, avec quatre gigas, et Visual Studio Code vient en deuxième. Rien d'anormal.
J'ai trouvé trois factures dans tes téléchargements. Elles font mille trois cent quatre-vingt-cinq dirhams en tout. J'ai écrit le total dans un fichier à côté.
Une API, c'est une façon pour un programme de demander quelque chose à un autre. Pense à un serveur dans un restaurant : tu passes la commande, la cuisine travaille, et le serveur te ramène le résultat.
Demain il fera plutôt beau à Rabat, avec dix-neuf degrés au maximum. Il peut pleuvoir un peu le soir, alors prends une veste si tu sors tard.
J'ai déplacé douze photos dans un nouveau dossier. Deux d'entre elles avaient le même nom, donc j'ai gardé les deux et ajouté un numéro à la deuxième.
Voici la version courte. La réunion est déplacée à jeudi à dix heures, le rapport est à rendre vendredi, et quelqu'un doit encore réserver la salle.
Je n'ai pas pu ouvrir ce site. L'adresse est peut-être fausse, ou le serveur ne répond pas pour le moment. Veux-tu que je réessaie dans quelques minutes ?
Ton disque est presque plein. Le plus gros dossier est Vidéos, avec quatre-vingt-dix gigas. Ensuite viennent tes téléchargements, avec trente.
Le test a échoué parce que le serveur n'était pas lancé. Je l'ai démarré, j'ai relancé les tests, et maintenant les vingt-quatre passent.
L'apprentissage automatique, c'est quand un programme trouve les règles tout seul, à partir de beaucoup d'exemples.""".splitlines(),
    "ary": """الحاسوب ديالك كيستعمل حداش جيغا من الذاكرة من أصل ستاش. كروم هو اللي واخد الحصة الكبيرة، ومن بعدو فيجوال ستوديو. ما كاين والو غريب.
لقيت تلاتة ديال الفاتورات فالتيليشارجمون ديالك. المجموع ديالهم ألف وتلتمية وخمسة وتمانين درهم، وكتبتو ليك فواحد الملف حداهم.
غدا غادي تكون الشمس فالرباط، والحرارة غادي توصل لتسعطاش درجة. يمكن تطيح شوية ديال الشتا فالعشية، دير معاك شي جاكيطة.
درت ليك تذكير مع الستة ديال العشية. غادي نقولو ليك بالصوت، وغادي تبان ليك النافذة الصغيرة حتى هي.
ما قدرتش نحل داك الموقع. يمكن العنوان غالط، ولا السيرفور طايح دابا. بغيتي نعاود من بعد شي دقايق؟
نقلت طناش تصويرة لواحد الدوسي جديد. جوج فيهم كان عندهم نفس السمية، خليت بجوج وزدت نمرة للتانية.
الديسك ديالك قرب يعمر. أكبر دوسي هو ديال الفيديوات، فيه تسعين جيغا، ومن بعدو التيليشارجمون فيه تلاتين.
العاصمة ديال المغرب هي الرباط، وأكبر مدينة هي الدار البيضاء، ومراكش هي اللي كيعرفوها السياح كتر.""".splitlines(),
}
