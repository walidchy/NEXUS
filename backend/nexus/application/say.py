"""Everything NEXUS says, in the language it was asked in.

Titles describe a step before it runs, so they are written as orders. Replies describe what was
verified, so they are written in the past or the present.
"""

from datetime import date, datetime

from nexus.domain.clock import now
from nexus.domain.language.known import HERE
from nexus.domain.language.types import Language

EN, FR, ARY = Language.ENGLISH, Language.FRENCH, Language.DARIJA

PHRASES: dict[str, tuple[str, str, str]] = {
    # Steps
    "service.check": ("Check that {name} answers", "Vérifier que {name} répond", "Nchouf wach {name} khddam"),
    "service.start": ("Start {name}", "Démarrer {name}", "Ndemarri {name}"),
    "service.stop": ("Stop {name}", "Arrêter {name}", "N7bes {name}"),
    "task.start": ("Start the {role} of {name}", "Démarrer le {role} de {name}", "Ndemarri l-{role} dyal {name}"),
    "task.check": ("Check the {role} of {name}", "Vérifier le {role} de {name}", "Nchouf l-{role} dyal {name}"),
    "task.stop": ("Stop the {role} of {name}", "Arrêter le {role} de {name}", "N7bes l-{role} dyal {name}"),
    "task.test": ("Run the tests of {name}", "Lancer les tests de {name}", "Nlanci les tests dyal {name}"),
    "task.stop_all": (
        "Stop everything NEXUS started",
        "Arrêter tout ce que NEXUS a démarré",
        "N7bes kolchi li demarra NEXUS",
    ),
    "project.open": ("Open {name} in {app}", "Ouvrir {name} dans {app}", "N7ell {name} f {app}"),
    "project.status": ("Read the state of {name}", "Lire l'état de {name}", "Nchouf l-7ala dyal {name}"),
    "app.open": ("Open {name}", "Ouvrir {name}", "N7ell {name}"),
    "web.open": ("Open {name} in the browser", "Ouvrir {name} dans le navigateur", "N7ell {name} f navigateur"),
    "media.play": ("Play “{name}” on {where}", "Mettre « {name} » sur {where}", "Ntle9 “{name}” f {where}"),
    "folder.open": ("Open the folder {name}", "Ouvrir le dossier {name}", "N7ell dossier {name}"),
    "process.check": ("Check whether {name} is running", "Vérifier si {name} tourne", "Nchouf wach {name} khddam"),
    "app.close": ("Close {name}", "Fermer {name}", "Nsedd {name}"),
    "browser.tab": ("Look after the open tabs", "S'occuper des onglets ouverts", "Nchouf les onglets"),
    "tab.list": ("Look at the open tabs", "Regarder les onglets ouverts", "Nchouf les onglets li me7loulin"),
    "tab.show": ("Go to the tab “{name}”", "Aller à l'onglet « {name} »", "N7ell onglet “{name}”"),
    "tab.close": ("Close the tab “{name}”", "Fermer l'onglet « {name} »", "Nsedd onglet “{name}”"),
    "tab.front": ("in front", "affiché", "li 9eddamek"),
    "app.end": (
        "End {name} at once. Unsaved work in it is lost",
        "Forcer l'arrêt de {name}. Le travail non enregistré est perdu",
        "N9tel {name} daba. Dakchi li ma tsejjelch ghadi ydi3",
    ),
    "files.open": ("Open {name}", "Ouvrir {name}", "N7ell {name}"),
    "mail.look": ("Look into your mailbox", "Regarder ta boîte mail", "Nchouf les mails dyalek"),
    "mail.read": ("Read the e-mail", "Lire le mail", "N9ra l-mail"),
    "mail.send": ("Send an e-mail to {to}", "Envoyer un mail à {to}", "Nsifet mail l {to}"),
    "calendar.look": ("Look at your calendar", "Regarder ton agenda", "Nchouf l-agenda dyalek"),
    "calendar.add": ("Plan “{title}”", "Prévoir « {title} »", "N9eyyed “{title}”"),
    "weather.look": ("Look up the weather", "Regarder la météo", "Nchouf l-météo"),
    "machine.report": ("Read the machine", "Lire l'état de la machine", "Nchouf l-PC"),
    "system.volume": ("Change the volume", "Changer le volume", "Nbeddel sout"),
    "system.media": ("Control what is playing", "Contrôler la lecture", "Nt7ekkem f li khddam"),
    "computer.do": ("Change the computer", "Régler l'ordinateur", "Nbeddel f l-PC"),
    "computer.dark_mode": ("Turn on dark mode", "Activer le mode sombre", "Nch3el dark mode"),
    "computer.light_mode": ("Turn on light mode", "Activer le mode clair", "Nch3el light mode"),
    "computer.wallpaper": (
        "Change the wallpaper to {value}",
        "Mettre {value} en fond d'écran",
        "Ndir {value} fond d'écran",
    ),
    "computer.brightness": (
        "Set the brightness to {value}",
        "Régler la luminosité à {value}",
        "Ndir luminosité f {value}",
    ),
    "computer.wifi_on": ("Turn on Wi-Fi", "Activer le Wi-Fi", "Nch3el l-wifi"),
    "computer.wifi_off": ("Turn off Wi-Fi", "Couper le Wi-Fi", "Ntfi l-wifi"),
    "computer.bluetooth_on": ("Turn on Bluetooth", "Activer le Bluetooth", "Nch3el bluetooth"),
    "computer.bluetooth_off": ("Turn off Bluetooth", "Couper le Bluetooth", "Ntfi bluetooth"),
    "computer.lock": ("Lock the computer", "Verrouiller l'ordinateur", "N9fel l-PC"),
    "computer.sleep": ("Put the computer to sleep", "Mettre l'ordinateur en veille", "Nn3es l-PC"),
    "computer.shut_down": (
        "Shut down the computer {value}",
        "Éteindre l'ordinateur {value}",
        "Ntfi l-PC {value}",
    ),
    "computer.restart": (
        "Restart the computer {value}",
        "Redémarrer l'ordinateur {value}",
        "N3awed nch3el l-PC {value}",
    ),
    "when.soon": ("in {seconds} seconds", "dans {seconds} secondes", "mn b3d {seconds} tanya"),
    "when.at": ("at {time}", "à {time}", "m3a {time}"),
    "computer.cancel_shut_down": ("Keep the computer on", "Laisser l'ordinateur allumé", "Nkhelli l-PC cha3el"),
    "computer.empty_recycle_bin": ("Empty the recycle bin", "Vider la corbeille", "Nkhwi la corbeille"),
    "computer.screenshot": ("Take a screenshot", "Faire une capture d'écran", "Nsewwer l-ecran"),
    "mail.draft": ("Write an e-mail to {to}", "Écrire un e-mail à {to}", "Nkteb email l {to}"),
    "system.volume_up": ("Turn the volume up", "Monter le volume", "Nzid f sout"),
    "system.volume_down": ("Turn the volume down", "Baisser le volume", "Nne99es sout"),
    "system.volume_to": ("Set the volume to {value}%", "Mettre le volume à {value} %", "N7ot sout f {value}%"),
    "system.mute": ("Mute the sound", "Couper le son", "N7bes sout"),
    "system.unmute": ("Turn the sound back on", "Rétablir le son", "Nrejje3 sout"),
    "media.pause": ("Pause what is playing", "Mettre en pause", "N7bes li khddam"),
    "media.resume": ("Resume", "Reprendre", "Nkemmel"),
    "media.next": ("Skip to the next one", "Passer au suivant", "Ndoz l li jay"),
    "media.previous": ("Go back to the previous one", "Revenir au précédent", "Nrje3 l li 9bel"),
    "search.web": ("Search the web for “{text}”", "Chercher « {text} » sur le web", "N9elleb 3la “{text}” f l-web"),
    "search.site": ("Search {name} for “{text}”", "Chercher « {text} » sur {name}", "N9elleb 3la “{text}” f {name}"),
    "play.on": ("Play “{text}” on {name}", "Jouer « {text} » sur {name}", "Ntle9 “{text}” f {name}"),
    "files.find": (
        "Search your files for “{text}”",
        "Chercher « {text} » dans tes fichiers",
        "N9elleb 3la “{text}” f les fichiers",
    ),
    "files.answer": (
        "Look for the answer in your files",
        "Chercher la réponse dans tes fichiers",
        "N9elleb 3la l-jawab f les fichiers",
    ),
    "files.folder": ("Create the folder {name}", "Créer le dossier {name}", "Nsayeb dossier {name}"),
    "files.note": ("Write a note", "Écrire une note", "Nkteb note"),
    "files.list": ("Look into {name}", "Regarder dans {name}", "Nchouf f {name}"),
    "files.read": ("Read {name}", "Lire {name}", "N9ra {name}"),
    "files.write": ("Write {name}", "Écrire {name}", "Nkteb {name}"),
    "files.write.replace": ("Rewrite {name}", "Réécrire {name}", "N3awed nkteb {name}"),
    "files.write.append": ("Add to {name}", "Ajouter à {name}", "Nzid f {name}"),
    "files.edit": ("Change {name}", "Modifier {name}", "Nbeddel f {name}"),
    "files.copy": ("Copy {name} to {place}", "Copier {name} vers {place}", "Ghadi ncopi {name} l {place}"),
    "shell.run": ("Run: {command}", "Exécuter : {command}", "Ghadi nkhdem: {command}"),
    "code.run": (
        "Run a Python script of {lines} lines",
        "Exécuter un script Python de {lines} lignes",
        "Ghadi nkhdem script Python fih {lines} stoura",
    ),
    "web.search": ("Search the web for “{query}”", "Chercher « {query} » sur le web", "N9elleb f l-web 3la “{query}”"),
    "web.fetch": ("Read a page of {name}", "Lire une page de {name}", "N9ra page mn {name}"),
    "time.now": ("Look at the clock", "Regarder l'heure", "Nchouf sa3a"),
    "clipboard.read": ("Read the clipboard", "Lire le presse-papiers", "N9ra l-presse-papiers"),
    "clipboard.write": ("Copy to the clipboard", "Copier dans le presse-papiers", "Ghadi ncopi l l-presse-papiers"),
    "screen.read": ("Read the screen", "Lire l'écran", "N9ra l-écran"),
    "files.move": ("Move {name} to {place}", "Déplacer {name} vers {place}", "N7ewwel {name} l {place}"),
    "files.trash": ("Move {name} to the recycle bin", "Mettre {name} à la corbeille", "Nsifet {name} l corbeille"),
    "files.organise": (
        "Sort {count} files in {name}",
        "Ranger {count} fichiers dans {name}",
        "Nretteb {count} fichiers f {name}",
    ),
    "nexus.rest": ("End the conversation", "Terminer la conversation", "N7bes l-hedra"),
    "memory.remember": ("Remember this", "Retenir ceci", "N3qel 3la hadchi"),
    "memory.forget": ("Forget this", "Oublier ceci", "Nnsa hadchi"),
    "remind.due": ("Reminder: {text}", "Rappel : {text}", "Ma tnsach: {text}"),
    "reminder.set": ("Set a reminder in {delay}", "Créer un rappel dans {delay}", "Nfekkrek mn b3d {delay}"),
    "reminder.at": ("Set a reminder for {when}", "Créer un rappel pour {when}", "Nfekkrek {when}"),
    "reminder.before": (
        "Set a reminder before “{thing}”",
        "Créer un rappel avant « {thing} »",
        "Nfekkrek 9bel “{thing}”",
    ),
    "reminder.some_time": ("Set a reminder", "Créer un rappel", "Nfekkrek"),
    "reminder.list": ("Look at your reminders", "Regarder tes rappels", "Nchouf tadkirat dyalek"),
    "reminder.remove": ("Take back a reminder", "Retirer un rappel", "N7eyyed tadkir"),
    "machine.port": (
        "Find who uses port {port}",
        "Trouver qui utilise le port {port}",
        "Nchouf chkoun khddam f port {port}",
    ),
    "error.explain": ("Read and explain the error", "Lire et expliquer l'erreur", "N9ra l-erreur w nchre7ha"),
    "desktop.click": ("Press “{name}” in {app}", "Appuyer sur « {name} » dans {app}", "Nbrek 3la “{name}” f {app}"),
    "desktop.type": ("Type “{text}” in {app}", "Écrire « {text} » dans {app}", "Nkteb “{text}” f {app}"),
    "desktop.press": ("Press {keys} in {app}", "Appuyer sur {keys} dans {app}", "Nbrek {keys} f {app}"),
    "desktop.scroll": ("Scroll {app}", "Faire défiler {app}", "Nscrolli {app}"),
    "desktop.focus": ("Bring {app} to the front", "Mettre {app} au premier plan", "Njib {app} l l-9ddam"),
    "desktop.minimise": ("Minimise {app}", "Réduire {app}", "Nsgher {app}"),
    "desktop.maximise": ("Maximise {app}", "Agrandir {app}", "Nkebber {app}"),
    "desktop.close": ("Close the window of {app}", "Fermer la fenêtre de {app}", "Nsedd l-fenetre dyal {app}"),
    "desktop.close_tab": ("Close the tab in {app}", "Fermer l’onglet dans {app}", "Nsedd l-onglet f {app}"),
    "desktop.read": ("Read the window of {app}", "Lire la fenêtre de {app}", "N9ra l-fenetre dyal {app}"),
    "window.read": ("Read the window of {app}", "Lire la fenêtre de {app}", "N9ra l-fenetre dyal {app}"),
    "window.see": ("Look at the window of {app}", "Regarder la fenêtre de {app}", "Nchouf l-fenetre dyal {app}"),
    "window.mouse": ("Click “{name}” in {app}", "Cliquer sur « {name} » dans {app}", "Nbrek 3la “{name}” f {app}"),
    "window.mouse.double": (
        "Double-click “{name}” in {app}",
        "Double-cliquer sur « {name} » dans {app}",
        "Nbrek jouj merrat 3la “{name}” f {app}",
    ),
    "window.mouse.right": (
        "Right-click “{name}” in {app}",
        "Faire un clic droit sur « {name} » dans {app}",
        "Nbrek b l-limen 3la “{name}” f {app}",
    ),
    "window.mouse.drag": (
        "Drag “{name}” in {app}",
        "Faire glisser « {name} » dans {app}",
        "Njib “{name}” l blassa khra f {app}",
    ),
    "window.mouse.up": ("Scroll up in {app}", "Remonter dans {app}", "Nscrolli l l-foq f {app}"),
    "window.mouse.down": ("Scroll down in {app}", "Descendre dans {app}", "Nscrolli l l-te7t f {app}"),
    "window.type": ("Type “{text}” in {app}", "Écrire « {text} » dans {app}", "Nkteb “{text}” f {app}"),
    "window.press": ("Press “{name}” in {app}", "Appuyer sur « {name} » dans {app}", "Nbrek 3la “{name}” f {app}"),
    "window.write": (
        "Write “{text}” into “{field}” of {app}",
        "Écrire « {text} » dans « {field} » de {app}",
        "Nkteb “{text}” f “{field}” dyal {app}",
    ),
    "window.write_new": (
        "Write “{text}” on a new page of {app}",
        "Écrire « {text} » sur une nouvelle page de {app}",
        "Nkteb “{text}” f werqa jdida dyal {app}",
    ),
    "window.save": (
        "Save what is open in {app}",
        "Enregistrer ce qui est ouvert dans {app}",
        "N7fed li me7loul f {app}",
    ),
    "window.save_as": (
        "Save it from {app} as {name} in {folder}",
        "L'enregistrer depuis {app} sous {name} dans {folder}",
        "N7fed li f {app} b smiyt {name} f {folder}",
    ),
    "window.front": ("the program in front", "l'application au premier plan", "l-programme li l-9ddam"),
    "window.field": ("a field without a name", "un champ sans nom", "khana bla smiya"),
    # Replies
    "done": ("Done. {facts}", "C'est fait. {facts}", "Safi. {facts}"),
    "done_plain": ("Done.", "C'est fait.", "Safi."),
    "already": (
        "Everything was already in place. {facts}",
        "Tout était déjà en place. {facts}",
        "Kolchi kan deja wajed. {facts}",
    ),
    "partly": (
        "{ok} of {all} steps finished. {problem}",
        "{ok} étapes sur {all} sont terminées. {problem}",
        "{ok} mn {all} dyal les étapes salaw. {problem}",
    ),
    "failed": (
        "I could not finish this. {problem}",
        "Je n'ai pas pu terminer. {problem}",
        "Ma 9dertch nkemmel. {problem}",
    ),
    "refused": ("Nothing was done.", "Rien n'a été fait.", "Ma dert walo."),
    "cancelled": ("Cancelled. {done}", "Annulé. {done}", "Tannula. {done}"),
    "cancelled_steps": (
        "The {count} finished steps stay as they are.",
        "Les {count} étapes terminées restent en place.",
        "{count} étapes li salaw b9aw kima homa.",
    ),
    "needs_you": (
        "I need your permission first.",
        "Il me faut d'abord ton autorisation.",
        "Khassni l-idn dyalek lwel.",
    ),
    # From a phone
    "phone.yes": ("Yes", "Oui", "Iyeh"),
    "phone.no": ("No", "Non", "La"),
    "phone.at_desk": (
        "This one needs a yes at the computer.",
        "Pour ça, il faut un oui sur l'ordinateur.",
        "Hadi khassha iyeh mn l-PC.",
    ),
    "phone.touch": (
        "A word is not enough for this one. Touch yes on the phone.",
        "Un mot ne suffit pas pour ça. Touche oui sur le téléphone.",
        "Hadi ma kafiahach lklma, khassek twerrek 3la iyeh f tilifoun.",
    ),
    "phone.screen": (
        "Reading the screen is turned off, and it is turned on at the computer only.",
        "La lecture de l'écran est désactivée, et ne s'active que sur l'ordinateur.",
        "9rayt l-ecran metfiya, w katch3el ghir mn l-PC.",
    ),
    "phone.file": (
        "{name} is here, in {folder}.",
        "{name} est là, dans {folder}.",
        "{name} wsel, f {folder}.",
    ),
    "phone.files": (
        "{count} files are here, in {folder}.",
        "{count} fichiers sont là, dans {folder}.",
        "{count} fichiers weslo, f {folder}.",
    ),
    "phone.send": (
        "Give {name} to the phone",
        "Donner {name} au téléphone",
        "N3ti {name} l tilifoun",
    ),
    "fact.for_phone": (
        "{name} lies ready on {phone}. Save it there within half an hour.",
        "{name} est prêt sur {phone}. Enregistre-le là-bas dans la demi-heure.",
        "{name} wajed f {phone}. 3ndek ness sa3a bach takhdou.",
    ),
    "phone.automation": (
        "It changes something each time, so it is turned on at the computer. It is there in this conversation.",
        "Elle change quelque chose à chaque fois, donc elle s'active sur l'ordinateur. Elle t'y attend dans cette "
        "conversation.",
        "Hadi katbeddel chi 7aja kol merra, donc katch3el mn l-PC. Ghadi tel9aha f had l-conversation.",
    ),
    # Called by voice
    "wake.yes": ("Yes{name}?", "Oui{name} ?", "N3am{name}?"),
    "wake.here": ("I'm here{name}.", "Je suis là{name}.", "Ana hna{name}."),
    "wake.listening": ("I'm listening{name}.", "Je t'écoute{name}.", "Kansme3{name}."),
    "wake.ask": (
        "I need your permission: {steps}. Shall I?",
        "Il me faut ton autorisation : {steps}. J'y vais ?",
        "Khassni l-idn dyalek: {steps}. Ndirha?",
    ),
    # One yes for the whole task: every file, or every command, in that place.
    "wake.ask_files": (
        "I need your permission to change files in {place}. Shall I?",
        "Il me faut ton autorisation pour modifier des fichiers dans {place}. J'y vais ?",
        "Khassni l-idn dyalek bach nbeddel l-fichiers f {place}. Ndirha?",
    ),
    "wake.ask_commands": (
        "I need your permission to run commands in {place}. Shall I?",
        "Il me faut ton autorisation pour lancer des commandes dans {place}. J'y vais ?",
        "Khassni l-idn dyalek bach nkheddem commandat f {place}. Ndirha?",
    ),
    # Whoever does not look at the screen hears what they say yes to.
    "wake.ask_mail": (
        "To {to}: “{text}” Shall I send it?",
        "À {to} : « {text} » Je l'envoie ?",
        "Nsifet l {to} hadchi: “{text}” Wakha?",
    ),
    "wake.on_screen": (
        "This one needs a click on the screen: {step}.",
        "Celle-ci demande un clic sur l'écran : {step}.",
        "Hadi khassha click f l-écran: {step}.",
    ),
    "wake.no_ears": (
        "I can't understand speech yet. Download Hearing in Settings, under Voice.",
        "Je ne comprends pas encore la parole. Télécharge Hearing dans Settings, sous Voice.",
        "Mazal ma kanfhemch l-hadra. Telecharger Hearing f Settings, f Voice.",
    ),
    "wake.muted": (
        "The microphone is off now. Turn it on again from the icon near the clock, or in the window.",
        "Le micro est coupé. Tu peux le rallumer depuis l'icône près de l'horloge, ou dans la fenêtre.",
        "L-micro tsedd. T9der t3awed tch3lou mn l-icône 7da sa3a, wla f l-window.",
    ),
    # Aloud, and only when a task takes long without a word.
    "still.moment": ("One moment.", "Un instant.", "Wa7ed d9i9a."),
    "still.on_it": ("Still working on it.", "J'y travaille encore.", "Mazal khddam 3liha."),
    "still.longer": (
        "This one takes a little longer.",
        "Celle-ci prend un peu plus de temps.",
        "Hadi katakhod chwiya dyal lwa9t.",
    ),
    # What NEXUS says itself at the end of a task a model carried out. A model's words never stand in for these.
    "agent.model_failed": (
        "The language model did not answer. {problem}",
        "Le modèle de langage n'a pas répondu. {problem}",
        "Ma jawbch l-modèle. {problem}",
    ),
    # The chosen service could not answer: why, and who answers in its place, or that nobody does.
    "service.credit": ("{name} has no credit left.", "{name} n'a plus de crédit.", "L-credit dyal {name} sala."),
    "service.key": ("{name} does not accept the key.", "{name} n'accepte pas la clé.", "{name} ma 9belch l-key."),
    "service.locked": (
        "macOS asks for the password of this Mac before I may use the key of {name}. Type it there and choose Allow.",
        "macOS demande le mot de passe de ce Mac avant que je puisse utiliser la clé de {name}. Tape-le et choisis Autoriser.",
        "Had l-PC kaysewel 3la l-mot de passe dyalo 9bel ma nkhdem b l-key dyal {name}. Kteb l-mot de passe temma w khtar Allow.",
    ),
    "service.busy": (
        "{name} is too busy right now.",
        "{name} est surchargé en ce moment.",
        "{name} 3amer bzaf daba.",
    ),
    "service.offline": (
        "I cannot reach {name} right now.",
        "Je n'arrive pas à joindre {name} pour le moment.",
        "Ma 9dertch nwsel l {name} daba.",
    ),
    "service.request": ("{name} did not answer.", "{name} n'a pas répondu.", "{name} ma jawebch."),
    "service.other": ("{name} did not answer.", "{name} n'a pas répondu.", "{name} ma jawebch."),
    "service.spare": (
        "The model on this computer answers now, and it will be a little slower.",
        "C'est le modèle de cet ordinateur qui répond maintenant, un peu plus lentement.",
        "Daba kanjawbek b l-model li f l-PC, w ghadi ykoun t9il chwiya.",
    ),
    "service.nobody": (
        "Plain orders still work, and it is asked again with your next request.",
        "Les ordres simples marchent toujours, et je lui redemande à ta prochaine demande.",
        "Les ordres s-sahlin khddamin, w ghadi n3awd nsewlo f talab jjay.",
    ),
    "agent.declined": (
        "{name} would not answer this one. Say it another way if you meant something else.",
        "{name} n'a pas voulu répondre à cette demande. Dis-le autrement si tu voulais autre chose.",
        "{name} ma bghach yjaweb 3la hadi. Goulha b tari9a okhra ila kenti baghi chi 7aja okhra.",
    ),
    "agent.not_done_one": (
        "One step did not work: {step}. {problem}",
        "Une étape n'a pas marché : {step}. {problem}",
        "Wa7ed l-étape ma khdmatch: {step}. {problem}",
    ),
    "agent.not_done": (
        "{count} steps did not work, the first one: {step}. {problem}",
        "{count} étapes n'ont pas marché, la première : {step}. {problem}",
        "{count} dyal les étapes ma khdmouch, l-lowla: {step}. {problem}",
    ),
    "agent.you_said_no": ("You said no to it.", "Vous avez dit non.", "Ma bghitihach."),
    "agent.was_done": ("What was done: {steps}.", "Ce qui a été fait : {steps}.", "Li tdar: {steps}."),
    "agent.stopped_steps": (
        "I stopped after {count} rounds of work, and it is not finished. Say “go on”, and I continue.",
        "Je me suis arrêté après {count} tours de travail, et ce n'est pas terminé. Dis « continue », et je reprends.",
        "7best mn b3d {count} dyal l-marrat, w mazal ma salat. Gol “kemmel”, w nkemmel.",
    ),
    "agent.stopped_time": (
        "I stopped because it was taking too long, and it is not finished. Say “go on”, and I continue.",
        "Je me suis arrêté car c'était trop long, et ce n'est pas terminé. Dis « continue », et je reprends.",
        "7best 7it tawlat bezzaf, w mazal ma salat. Gol “kemmel”, w nkemmel.",
    ),
    "agent.cut": (
        "Your text was longer than this model can read at once, so I left out a part in the middle.",
        "Votre texte était plus long que ce que ce modèle peut lire d'un coup, j'ai donc laissé de côté une partie du milieu.",
        "Ma 9ritch kolchi: lktaba li sifti twila 3la had l-modèle, donc khellit chi 7aja mn lwest.",
    ),
    "agent.nothing_done": (
        "Nothing was done yet. Say it once more, in other words.",
        "Rien n'a encore été fait. Redites-le avec d'autres mots.",
        "Mazal ma derna walo. 3awed goulha b tari9a okhra.",
    ),
    "agent.silent_done": ("Done.", "C'est fait.", "Safi."),
    "agent.silent": ("I have no answer for that.", "Je n'ai pas de réponse à cela.", "Ma 3ndich jwab 3la hadchi."),
    # What is said to NEXUS itself, in a conversation
    "voice.staying": (
        "I'll stay with you. Say my name, then what you want.",
        "Je reste avec toi. Dis mon nom, puis ce que tu veux.",
        "Ghadi nb9a m3ak. Goul smiyti, w mn b3d chno bghiti.",
    ),
    "voice.unclear": ("I did not get that.", "Je n'ai pas compris.", "Ma fhemtch."),
    "voice.nothing_said": (
        "I haven't said anything yet.",
        "Je n'ai encore rien dit.",
        "Mazal ma gelt walo.",
    ),
    "voice.louder": ("I'll speak louder.", "Je parle plus fort.", "Ghadi nhder b jehd."),
    "voice.loudest": (
        "This is as loud as I get. The volume of the computer can do the rest.",
        "Je ne peux pas parler plus fort. Le volume de l'ordinateur peut faire le reste.",
        "Ma n9derch nhder kter mn hakka. Zid f sout dyal l-PC.",
    ),
    "voice.softer": ("I'll speak more quietly.", "Je parle moins fort.", "Ghadi nhder b chwiya."),
    "voice.softest": (
        "This is as quiet as I get.",
        "Je ne peux pas parler moins fort.",
        "Ma n9derch nhder b sout 9ell mn hada.",
    ),
    "voice.slower": ("I'll speak more slowly.", "Je parle plus lentement.", "Ghadi nhder b te2enni."),
    "voice.slowest": ("This is as slow as I get.", "Je ne peux pas parler plus lentement.", "Ma n9derch nt9el kter."),
    "voice.faster": ("I'll speak faster.", "Je parle plus vite.", "Ghadi nhder b zerba."),
    "voice.fastest": ("This is as fast as I get.", "Je ne peux pas parler plus vite.", "Ma n9derch nzreb kter."),
    "voice.speaks": (
        "All right, I'll answer in English.",
        "D'accord, je réponds en français.",
        "Wakha, ghadi njaweb b darija.",
    ),
    "voice.speaks_same": (
        "All right, I'll answer in the language you speak to me.",
        "D'accord, je réponds dans la langue que tu me parles.",
        "Wakha, ghadi njaweb b lougha li katkellem biha.",
    ),
    "voice.halted": (
        "Everything is stopped. Plans cancelled: {plans}. Programs stopped: {programs}.",
        "Tout est arrêté. Plans annulés : {plans}. Programmes arrêtés : {programs}.",
        "Kolchi t7bes. L-plans li tannulaw: {plans}. L-programmes li t7bsou: {programs}.",
    ),
    "voice.halted_nothing": (
        "Nothing was running.",
        "Rien n'était en cours.",
        "Ma kan khddam walo.",
    ),
    "doing.nothing": (
        "Nothing at the moment. I'm listening.",
        "Rien pour l'instant. Je t'écoute.",
        "Ma kandir walo daba. Kansme3 lik.",
    ),
    "doing.plan": ("I'm working on “{request}”.", "Je travaille sur « {request} ».", "Khddam 3la “{request}”."),
    "doing.step": (
        "I'm working on “{request}”: step {at} of {total}, {step}.",
        "Je travaille sur « {request} » : étape {at} sur {total}, {step}.",
        "Khddam 3la “{request}”: l-étape {at} mn {total}, {step}.",
    ),
    "doing.waiting": (
        "I'm waiting for your answer before I go on with “{request}”: {step}.",
        "J'attends ta réponse pour continuer « {request} » : {step}.",
        "Mazal kantsenna jwabek bach nkemmel “{request}”: {step}.",
    ),
    # What could not be read
    "chat.did_you_mean": (
        "Did you mean “{order}”?",
        "Tu veux dire « {order} » ?",
        "Bghiti tgoul “{order}”?",
    ),
    "unclear.no_action": (
        "I don't know what to do with “{source}”.",
        "Je ne sais pas quoi faire de « {source} ».",
        "Ma 3reftch chno ndir b “{source}”.",
    ),
    "unclear.no_target": (
        "“{source}” is missing a detail.",
        "Il manque une précision dans « {source} ».",
        "Na9sa chi 7aja f “{source}”.",
    ),
    "unclear.unknown_target": (
        "I don't know what “{source}” refers to, so I left it alone.",
        "Je ne sais pas à quoi correspond « {source} », je n'y ai pas touché.",
        "Ma 3reftch chno hiya “{source}”, khellitha.",
    ),
    "unclear.ambiguous": (
        "“{source}” could be several things.",
        "« {source} » peut désigner plusieurs choses.",
        "“{source}” t9der tkon kter mn 7aja.",
    ),
    "unclear.no_project": ("Which project?", "Quel projet ?", "Chmen projet?"),
    "unclear.impossible": ("{detail}", "{detail}", "{detail}"),
    "unclear.bare": (
        "What should I do with {source}? Say “open {source}”, for example.",
        "Qu'est-ce que je fais de {source} ? Dis par exemple « ouvre {source} ».",
        "Chno ndir b {source}? Goul matalan “7ell {source}”.",
    ),
    "unclear.unsure": (
        "I am not sure I heard “{source}” right. Can you say it again?",
        "Je ne suis pas sûr d'avoir bien entendu « {source} ». Tu peux répéter ?",
        "Ma sme3tch mzyan “{source}”. 3awedha 3afak.",
    ),
    "unclear.undefined": (
        "I don't know what your {detail} is yet. Tell me once, like “my {detail} is example.com”, and I will remember it.",
        "Je ne sais pas encore ce qu'est ton {detail}. Dis-le-moi une fois, par exemple « mon {detail} est example.com », et je le retiendrai.",
        "Mazal ma 3reftch chno huwa {detail} dyalek. Goul liya merra we7da, matalan “{detail} dyali huwa example.com”, w ghadi n3qel 3liha.",
    ),
    "unclear.nowhere": (
        "Where? No place has come up yet.",
        "Où ça ? Aucun endroit n'a encore été mentionné.",
        "Fin? Mazal ma dkerti 7ta blassa.",
    ),
    "unclear.missing": (
        "{detail} is not installed on this computer.",
        "{detail} n'est pas installé sur cet ordinateur.",
        "{detail} ma mnstallich f had l-PC.",
    ),
    "unclear.no_song": (
        "Which song or artist should I play?",
        "Quelle chanson ou quel artiste je mets ?",
        "Chmen oughniya wla fennan n7ett?",
    ),
    # Facts, joined into a reply
    "fact.service": (
        "{name} answers on port {port}.",
        "{name} répond sur le port {port}.",
        "{name} khddam 3la port {port}.",
    ),
    "fact.task": (
        "The {role} of {name} answers on port {port}.",
        "Le {role} de {name} répond sur le port {port}.",
        "L-{role} dyal {name} khddam 3la port {port}.",
    ),
    "fact.task_alive": (
        "The {role} of {name} is running.",
        "Le {role} de {name} tourne.",
        "L-{role} dyal {name} khddam.",
    ),
    "fact.opened": ("{name} is open.", "{name} est ouvert.", "{name} me7loul."),
    "fact.opened_in": ("{name} is open in {app}.", "{name} est ouvert dans {app}.", "{name} me7loul f {app}."),
    "fact.plays": ("Here is “{name}”, on {where}.", "Voici « {name} », sur {where}.", "Ha “{name}”, f {where}."),
    "fact.found_there": (
        "{where} shows what it has for “{name}”. Press play there.",
        "{where} montre ce qu'il a pour « {name} ». Appuie sur lecture.",
        "{where} kayban fih dakchi li 3endou 3la “{name}”. Daba khassek twerrek 3la play.",
    ),
    "fact.searched": (
        "I opened a search for “{text}”.",
        "J'ai lancé une recherche pour « {text} ».",
        "7ellit recherche 3la “{text}”.",
    ),
    "fact.volume": ("The volume is at {value}%.", "Le volume est à {value} %.", "Sout f {value}%."),
    "fact.volume_muted": ("The sound is muted.", "Le son est coupé.", "Sout me7bous."),
    "fact.media_pause": ("Paused.", "En pause.", "T7bes."),
    "fact.media_resume": ("Playing again.", "Ça reprend.", "Rje3 khddam."),
    "fact.media_next": ("Skipped to the next one.", "Passé au suivant.", "Dezt l li jay."),
    "fact.media_previous": ("Back to the previous one.", "Revenu au précédent.", "Rje3t l li 9bel."),
    "fact.program_on": (
        "{name} is running and uses {used} MB of memory.",
        "{name} tourne et utilise {used} Mo de mémoire.",
        "{name} khddam w kayakol {used} MB d la RAM.",
    ),
    "fact.program_off": ("{name} is not running.", "{name} ne tourne pas.", "{name} ma khddamch."),
    "fact.stopped": ("{name} has stopped.", "{name} est arrêté.", "{name} tte7bes."),
    "fact.tab_shown": ("“{name}” is in front.", "« {name} » est affiché.", "“{name}” 9eddamek daba."),
    "fact.closed": ("{name} is closed.", "{name} est fermé.", "{name} tsedd."),
    "fact.still_open": (
        "{name} is still open. It may be asking you whether to save.",
        "{name} est encore ouvert. Il te demande peut-être s'il faut enregistrer.",
        "{name} mazal me7loul. Wa9ila kayswlek wach tsejjel.",
    ),
    "fact.shut_down": (
        "The computer shuts down {when}. Say “cancel” to keep it on.",
        "L'ordinateur s'éteint {when}. Dis « annule » pour le laisser allumé.",
        "L-PC ghadi ytfa {when}. Goul “annuli” bach yb9a cha3el.",
    ),
    "fact.restart": (
        "The computer restarts {when}. Say “cancel” to keep it on.",
        "L'ordinateur redémarre {when}. Dis « annule » pour le laisser allumé.",
        "L-PC ghadi y3awed ych3el {when}. Goul “annuli” bach yb9a cha3el.",
    ),
    "fact.stays_on": ("The computer stays on.", "L'ordinateur reste allumé.", "L-PC ghadi yb9a cha3el."),
    "fact.locked": ("The computer is locked.", "L'ordinateur est verrouillé.", "L-PC me9foul."),
    "fact.dark_mode": ("Dark mode is on.", "Le mode sombre est activé.", "Ch3elt dark mode."),
    "fact.light_mode": ("Light mode is on.", "Le mode clair est activé.", "Ch3elt light mode."),
    "fact.wifi_on": ("Wi-Fi is on.", "Le Wi-Fi est activé.", "Ch3elt l-wifi."),
    "fact.wifi_off": ("Wi-Fi is off.", "Le Wi-Fi est coupé.", "9te3t l-wifi."),
    "fact.bluetooth_on": ("Bluetooth is on.", "Le Bluetooth est activé.", "Ch3elt l-bluetooth."),
    "fact.bluetooth_off": ("Bluetooth is off.", "Le Bluetooth est coupé.", "9te3t l-bluetooth."),
    "fact.brightness": (
        "The brightness is {value}%.",
        "La luminosité est à {value} %.",
        "Daba dow d l'écran f {value}%.",
    ),
    "fact.wallpaper": (
        "{name} is the wallpaper now.",
        "{name} est maintenant le fond d'écran.",
        "{name} wella howa l-fond d'écran.",
    ),
    "fact.bin_empty": ("The recycle bin is empty.", "La corbeille est vide.", "7iyedt li kan f la corbeille."),
    "fact.screenshot": (
        "The screenshot is in {folder}.",
        "La capture d'écran est dans {folder}.",
        "7ettit la capture f {folder}.",
    ),
    "fact.reminder": ("I will remind you at {time}.", "Je te le rappelle à {time}.", "Ghadi nfekkrek m3a {time}."),
    "fact.reminder_on": ("I will remind you {when}.", "Je te le rappelle {when}.", "Ghadi nfekkrek {when}."),
    "fact.reminder_before": (
        "I will remind you {when}, before “{title}”.",
        "Je te le rappelle {when}, avant « {title} ».",
        "Ghadi nfekkrek {when}, 9bel “{title}”.",
    ),
    "fact.reminder.no_event": (
        "I found nothing called “{thing}” in your calendar. At what time shall I remind you?",
        "Je n'ai rien trouvé qui s'appelle « {thing} » dans ton agenda. Je te le rappelle à quelle heure ?",
        "Ma l9it walo smito “{thing}” f l-agenda dyalek. M3a chmen sa3a nfekkrek?",
    ),
    "fact.reminders": ("{list}.", "{list}.", "{list}."),
    "fact.reminders.none": ("You have no reminders.", "Tu n'as aucun rappel.", "Ma 3ndek 7ta tadkir."),
    "fact.reminder.which": ("Which one? {list}.", "Lequel ? {list}.", "Chmen wa7ed? {list}."),
    "fact.reminder.removed": ("I took back “{text}”.", "J'ai retiré « {text} ».", "7eyyedt “{text}”."),
    "fact.reminder.removed_all": (
        "I took back all {count} reminders.",
        "J'ai retiré les {count} rappels.",
        "7eyyedt {count} d tadkirat kamlin.",
    ),
    "fact.remembered": ("I will remember that.", "C'est noté.", "3qelt 3liha."),
    "fact.forgotten.one": ("I forgot one thing.", "J'ai oublié un élément.", "Nsit 7aja we7da."),
    "fact.forgotten.many": ("I forgot {count} things.", "J'ai oublié {count} éléments.", "Nsit {count} dyal l7wayj."),
    "fact.forgotten.none": ("I had nothing about that.", "Je n'avais rien à ce sujet.", "Ma kan 3ndi walo 3la hadchi."),
    "fact.plain": ("{text}", "{text}", "{text}"),
    "fact.clicked": ("I pressed “{name}”.", "J'ai appuyé sur « {name} ».", "Brekt 3la “{name}”."),
    "fact.typed": ("It is typed.", "C'est écrit.", "Tketbat."),
    "fact.screen": (
        "I can use {count} controls in {app}: {names}…",
        "Je peux utiliser {count} éléments dans {app} : {names}…",
        "N9der nkhdem b {count} dyal les boutons f {app}: {names}…",
    ),
    "fact.on_screen": (
        "In front of you is {window}. It says: {text}",
        "Devant toi, il y a {window}. On y lit : {text}",
        "9eddamek {window}. Mektoub fih: {text}",
    ),
    "fact.no_text": (
        "In front of you is {window}, and I see no text in it.",
        "Devant toi, il y a {window}, et je n'y vois aucun texte.",
        "9eddamek {window}, w ma cheft 7ta ktaba fih.",
    ),
    "fact.project": (
        "{name} is on {branch} with {changes} uncommitted files, and {running} parts are running.",
        "{name} est sur {branch} avec {changes} fichiers non validés, et {running} parties tournent.",
        "{name} f {branch}, fih {changes} fichiers bla commit, w {running} parties khddamin.",
    ),
    "fact.time": ("It is {time}.", "Il est {time}.", "Daba {time}."),
    "fact.date": ("Today is {day}.", "Nous sommes le {day}.", "Had nhar {day}."),
    "fact.found_files": (
        "I found {count} by name: {names}.",
        "J'en ai trouvé {count} par leur nom : {names}.",
        "L9it {count} b smiythom: {names}.",
    ),
    "fact.found": (
        "I found it in {count} places, in {names}. The first one says: “{text}”",
        "Je l'ai trouvé à {count} endroits, dans {names}. Le premier dit : « {text} »",
        "L9itha f {count} d lblays, f {names}. Lowel kaygoul: “{text}”",
    ),
    "fact.looked_inside": (
        "I looked inside the newest {count} files. {left} more are too many for one look.",
        "J'ai regardé dans les {count} fichiers les plus récents. Il en reste {left}, trop pour une seule fois.",
        "9ellebt f {count} fichiers, li jdad. B9aw {left}, bezzaf 3la merra we7da.",
    ),
    "fact.found_one": (
        "I found it in {names}: “{text}”",
        "Je l'ai trouvé dans {names} : « {text} »",
        "L9itha f {names}: “{text}”",
    ),
    "fact.organised": (
        "I sorted {count} files in {name}.",
        "J'ai rangé {count} fichiers dans {name}.",
        "Rettebt {count} fichiers f {name}.",
    ),
    "fact.port": (
        "{name} uses port {port} (process {pid}).",
        "{name} utilise le port {port} (processus {pid}).",
        "{name} khddam f port {port} (processus {pid}).",
    ),
    "fact.port_free": (
        "Nothing uses port {port}.",
        "Rien n'utilise le port {port}.",
        "7ta 7aja ma khddama f port {port}.",
    ),
    "fact.cpu": (
        "The processor is at {value}%. {name} uses the most, {share}%.",
        "Le processeur est à {value} %. {name} en utilise le plus, {share} %.",
        "Processeur f {value}%. {name} howa li kayakol kter, {share}%.",
    ),
    "fact.memory": (
        "Memory is {value}% full, {free} GB of {total} GB are free. {name} uses the most, {used} GB.",
        "La mémoire est pleine à {value} %, {free} Go sur {total} sont libres. {name} en utilise le plus, {used} Go.",
        "RAM 3amra b {value}%, ba9i {free} GB mn {total} GB. {name} howa li kayakol kter, {used} GB.",
    ),
    "fact.disk": (
        "The disk is {value}% full, {free} GB are free.",
        "Le disque est plein à {value} %, {free} Go sont libres.",
        "Disque 3amer b {value}%, ba9i {free} GB.",
    ),
    "fact.network": (
        "The network receives {down} KB/s and sends {up} KB/s. The address of this computer on it is {address}.",
        "Le réseau reçoit {down} Ko/s et envoie {up} Ko/s. L'adresse de cet ordinateur y est {address}.",
        "Réseau kaydkhel {down} KB/s w kaykhrej {up} KB/s. Had l-PC 3ndo fih l'adresse {address}.",
    ),
    "fact.system": (
        "This computer runs {system} on {processor}, with {memory} GB of memory. Graphics: {graphics}.",
        "Cet ordinateur tourne sous {system} avec {processor} et {memory} Go de mémoire. Carte graphique : {graphics}.",
        "Had l-PC khddam b {system}, {processor}, {memory} GB dyal RAM. Kayna carte graphique {graphics}.",
    ),
    "fact.uptime": (
        "The computer has been on for {hours} h {minutes} min.",
        "L'ordinateur est allumé depuis {hours} h {minutes} min.",
        "L-PC cha3el hadi {hours} h {minutes} min.",
    ),
    "fact.battery": ("The battery is at {value}%.", "La batterie est à {value} %.", "Batterie f {value}%."),
    "fact.battery_charging": (
        "The battery is at {value}% and charging.",
        "La batterie est à {value} % et se recharge.",
        "Batterie f {value}% w katcharja.",
    ),
    "fact.no_battery": (
        "This computer has no battery.",
        "Cet ordinateur n'a pas de batterie.",
        "Had l-PC ma fihch batterie.",
    ),
    "fact.processes": (
        "{count} programs are running. The busiest are {names}.",
        "{count} programmes tournent. Les plus actifs sont {names}.",
        "{count} programmes khddamin. Li khddamin kter homa {names}.",
    ),
    "fact.not_slow": (
        "Nothing unusual slows this computer down: processor {cpu}%, memory {memory}%.",
        "Rien d'anormal ne ralentit cet ordinateur : processeur {cpu} %, mémoire {memory} %.",
        "Ma kayn walo ghrib li kayt99el l-PC: processeur {cpu}%, RAM {memory}%.",
    ),
    # Why NEXUS itself was slow to answer: the line, the computer, the service, or its own work.
    "speed.line": (
        "It is your connection. It takes {journey} milliseconds to reach {service} and come back, and {lost} answers were "
        "lost in the last hour.",
        "C'est votre connexion. Il faut {journey} millisecondes pour joindre {service} et revenir, et {lost} réponses se "
        "sont perdues dans la dernière heure.",
        "Had chi mn la connexion dyalek. {journey} milliseconde bach twsel l {service} w terje3, w {lost} dyal jawabat "
        "da3o f had sa3a.",
    ),
    "speed.computer": (
        "It is this computer. Its processor was {busy}% busy, and I take {own}% of it. {most} takes the most: {share}%.",
        "C'est cet ordinateur. Son processeur était occupé à {busy} %, et j'en prends {own} %. {most} en prend le plus : "
        "{share} %.",
        "Had chi mn l-PC. Processeur kan khddam b {busy}%, w ana kanakhod {own}% mnno. {most} howa li kayakhod kter: "
        "{share}%.",
    ),
    "speed.service": (
        "Most of the time is {service} thinking: {thinking} of {total} seconds. Your connection and this computer are fine.",
        "Le plus long, c'est {service} qui réfléchit : {thinking} secondes sur {total}. Votre connexion et cet ordinateur "
        "vont bien.",
        "Had chi mn tefkir dyal {service}: {thinking} mn {total} tanya. La connexion w l-PC mezyanin.",
    ),
    "speed.itself": (
        "Most of the time is my own work on this computer: hearing you and making my voice take {here} of {total} seconds.",
        "Le plus long, c'est mon propre travail sur cet ordinateur : vous entendre et faire ma voix prend {here} secondes "
        "sur {total}.",
        "Had chi mn lkhdma dyali f had l-PC: nsem3ek w nhder kaykhdo {here} mn {total} tanya.",
    ),
    "speed.fine": (
        "I answer {total} seconds after your last word. Neither your connection nor this computer slows me down.",
        "Je réponds {total} secondes après votre dernier mot. Ni votre connexion ni cet ordinateur ne me ralentissent.",
        "Mn b3d {total} tanya kanjawbek. La la connexion la l-PC ma kayt9lo 3liya.",
    ),
    "speed.unknown": (
        "I do not know yet. Talk with me a few times, then ask again: I measure every answer.",
        "Je ne le sais pas encore. Parlez-moi quelques fois, puis redemandez : je mesure chaque réponse.",
        "Mazal ma 3reftch. Ila hderti m3aya chi merrat w 3awedti sewweltini, n9der ngoulha lik.",
    ),
    "cause.cpu": (
        "The processor is at {value}%, mostly because of {name}.",
        "Le processeur est à {value} %, surtout à cause de {name}.",
        "Processeur f {value}%, kter chi b sbab {name}.",
    ),
    "fact.mail.none": ("No new e-mails.", "Pas de nouveau mail.", "Ma kayn 7ta mail jdid."),
    "fact.mail.none_from": ("Nothing from {who}.", "Rien de {who}.", "Walo men 3nd {who}."),
    "fact.mail.new_one": (
        "One new e-mail, from {who}, {when}: “{subject}”. {text}",
        "Un nouveau mail, de {who}, {when} : « {subject} ». {text}",
        "Jak mail jdid men 3nd {who}, {when}: “{subject}”. “{text}”",
    ),
    "fact.mail.last": (
        "The last one is from {who}, {when}: “{subject}”. {text}",
        "Le dernier est de {who}, {when} : « {subject} ». {text}",
        "Akher mail men 3nd {who}, {when}: “{subject}”. “{text}”",
    ),
    "fact.mail.new": (
        "{count} new e-mails. {list}.{more}",
        "{count} nouveaux mails. {list}.{more}",
        "{count} mails jdad. {list}.{more}",
    ),
    "fact.mail.today": (
        "{count} e-mails. {list}.{more}",
        "{count} mails. {list}.{more}",
        "{count} mails. {list}.{more}",
    ),
    "fact.mail.read": ("{who} writes: {text}", "{who} écrit : {text}", "Kteb lik {who}: “{text}”"),
    "fact.mail.which": (
        "That one is not among the e-mails I named.",
        "Ce mail n'est pas parmi ceux que j'ai cités.",
        "Had l-mail ma kaynch f li gelt lik.",
    ),
    "fact.mail.connect": (
        "Your mailbox is not connected yet. It takes a minute, in Settings, under Your day.",
        "Ta boîte mail n'est pas encore connectée. Ça prend une minute, dans Settings, sous Your day.",
        "L-mail dyalek mazal ma mrbout. Ghir d9i9a f Settings, te7t “Your day”.",
    ),
    "fact.day.connect": (
        "Your calendar is not connected yet. It takes a minute, in Settings, under Your day.",
        "Ton agenda n'est pas encore connecté. Ça prend une minute, dans Settings, sous Your day.",
        "L-agenda dyalek mazal ma mrbout. Ghir d9i9a f Settings, te7t “Your day”.",
    ),
    "fact.day.gone": (
        "The address of the calendar “{name}” is gone. Connect it again in Settings.",
        "L'adresse de l'agenda « {name} » n'est plus là. Reconnecte-le dans Settings.",
        "L-adresse dyal l-agenda “{name}” ma b9atch. 3awed rbto f Settings.",
    ),
    "fact.day.locked": (
        "macOS asks for the password of this Mac before I may use that key. Type it there, choose Allow, and ask me again.",
        "macOS demande le mot de passe de ce Mac avant que je puisse utiliser cette clé. Tape-le, choisis Autoriser et redemande-moi.",
        "Had l-PC kaysewel 3la l-mot de passe dyalo 9bel ma nkhdem b had l-key. Kteb l-mot de passe temma, khtar Allow, w 3awed gouliya.",
    ),
    # It ends with the question: what is said next is taken for the answer.
    "fact.weather.which_city": (
        "I do not know your city yet. Which one is it?",
        "Je ne connais pas encore ta ville. C'est laquelle ?",
        "Mazal ma 3reftch lmdina dyalek. Fin sakn?",
    ),
    "fact.mail.sent": ("The e-mail to {to} is sent.", "Le mail à {to} est envoyé.", "L-mail l {to} tsifet."),
    "fact.day.nothing": ("Nothing is planned {day}.", "Rien de prévu {day}.", "Ma kayn walo {day}."),
    "fact.day.over": ("Nothing more {day}.", "Plus rien {day}.", "Ma b9a walo {day}."),
    "fact.day.some": ("{day}: {list}.{more}", "{day} : {list}.{more}", "{day}: {list}.{more}"),
    "fact.day.next": (
        "Next is “{title}”, {when}{place}.",
        "Ensuite, « {title} », {when}{place}.",
        "Li jay: “{title}”, {when}{place}.",
    ),
    "fact.day.no_next": (
        "Nothing is planned in the next two weeks.",
        "Rien de prévu dans les deux semaines qui viennent.",
        "Ma kayn walo f had jouj d simanat.",
    ),
    "calendar.stays": (
        "I can read your calendar and fill in something new. What is in it already is moved or deleted in the calendar "
        "itself.",
        "Je peux lire ton agenda et préparer un nouvel événement. Ce qui y est déjà se déplace ou se supprime dans l'agenda "
        "lui-même.",
        "N9der n9ra l-agenda dyalek w nwejjed chi 7aja jdida. Li kayn fih deja, kaytbeddel wla kaytmse7 f l-agenda nefso.",
    ),
    "fact.day.added": (
        "The page of your calendar is open with everything filled in. Press Save there.",
        "La page de ton agenda est ouverte et remplie. Il reste à enregistrer.",
        "L-page dyal l-agenda m7loula w 3amra. B9a ghir tsejjelha.",
    ),
    "fact.weather.now": (
        "{degrees} degrees in {place}, {sky}. Between {low} and {high} today.{rain}",
        "{degrees} degrés à {place}, {sky}. Entre {low} et {high} aujourd'hui.{rain}",
        "{degrees} daraja f {place}, {sky}. Bin {low} w {high} lyoum.{rain}",
    ),
    "fact.weather.day": (
        "{place} {day}: {sky}, between {low} and {high} degrees.{rain}",
        "{place} {day} : {sky}, entre {low} et {high} degrés.{rain}",
        "{place} {day}: {sky}, bin {low} w {high} daraja.{rain}",
    ),
    "fact.weather.days": ("{place}: {list}.", "{place} : {list}.", "{place}: {list}."),
    "fact.weather.too_far": (
        "The forecast reaches six days ahead, and no further.",
        "Les prévisions vont jusqu'à six jours, pas plus loin.",
        "N9der ngol lik ljaw ghir dyal setta d liyam jayin.",
    ),
    "cause.core": (
        "One processor core is full because of {name}.",
        "Un cœur du processeur est saturé par {name}.",
        "Wa7d l-core 3amer b sbab {name}.",
    ),
    "cause.memory": (
        "Memory is {value}% full, and {name} uses the most.",
        "La mémoire est pleine à {value} %, et {name} en utilise le plus.",
        "RAM 3amra b {value}%, w {name} kayakol kter.",
    ),
    "cause.swap": (
        "The system is moving memory to the disk, which is slow.",
        "Le système déplace la mémoire vers le disque, ce qui est lent.",
        "Système kay7et l-mémoire f disque, w hadchi kayt99el.",
    ),
    "cause.disk": (
        "Only {free} GB are left on the disk.",
        "Il ne reste que {free} Go sur le disque.",
        "Ba9i ghir {free} GB f disque.",
    ),
    "cause.battery": (
        "The battery is low, so the system saves power.",
        "La batterie est faible, donc le système économise l'énergie.",
        "Batterie 9lila, dakchi 3lach système kay9tased.",
    ),
    # Conversation
    "greet.morning": ("Good morning{name}. {fact}", "Bonjour{name}. {fact}", "Sba7 lkhir{name}. {fact}"),
    "greet.day": ("Hello{name}. {fact}", "Bonjour{name}. {fact}", "Salam{name}. {fact}"),
    "greet.evening": ("Good evening{name}. {fact}", "Bonsoir{name}. {fact}", "Msa lkhir{name}. {fact}"),
    "greet.ready": ("What do you need?", "De quoi as-tu besoin ?", "Chno khassek?"),
    "greet.thanks": ("You're welcome.", "Avec plaisir.", "Bla jmil."),
    # The switch for reading the screen, offered when it is what a question needs. `turn_on` is the order that says yes.
    "screen.off": (
        "I cannot see your screen, because reading it is turned off. Shall I turn it on? I look only when you ask, "
        "and I keep no picture.",
        "Je ne vois pas ton écran, parce que sa lecture est désactivée. Je l'active ? Je ne regarde que quand tu le "
        "demandes, et je ne garde aucune image.",
        "Ma kanchoufch l-ecran dyalek, 7it 9rayt l-ecran metfiya. Nch3elha? Kanchouf ghir mli tgoul liya, w ma "
        "kan7tafed b 7ta tswira.",
    ),
    "screen.goes": (
        "What I read on it goes to {name} with your question.",
        "Ce que j'y lis part chez {name} avec ta question.",
        "Dakchi li kan9ra fih kaymchi l {name} m3a sou2al dyalek.",
    ),
    "screen.shown": (
        "A picture of the window goes to {name} with your question.",
        "Une image de la fenêtre part chez {name} avec ta question.",
        "Ghadi nsift tswira dyal l-fenetre l {name} m3a sou2al dyalek.",
    ),
    "screen.on": (
        "I can read your screen now. Ask me what is on it.",
        "Je peux lire ton écran maintenant. Demande-moi ce qu'il y a dessus.",
        "Daba n9der n9ra l-ecran dyalek. Sewwelni chno fih.",
    ),
    "screen.turn_on": ("turn on screen reading", "active la lecture de l'écran", "ch3el 9rayt l-ecran"),
    "brief.today": ("It is {day}.", "On est {day}.", "Lyoum {day}."),
    "brief.mail_one": ("One new e-mail: {list}.", "Un nouveau mail : {list}.", "Jak mail wa7ed jdid: {list}."),
    "brief.silent": (
        "I could not reach {names}.",
        "Je n'ai pas pu joindre {names}.",
        "Ma 9dertch nwsel l {names}.",
    ),
    "brief.of_weather": ("the weather", "la météo", "l-météo"),
    "brief.of_calendar": ("your calendar", "ton agenda", "l-agenda dyalek"),
    "brief.of_mail": ("your mailbox", "ta boîte mail", "les mails dyalek"),
    "brief.connect": (
        "Connect your e-mail and your calendar in Settings, under Your day, and they are part of this.",
        "Connecte ta boîte mail et ton agenda dans Settings, sous Your day, et ils en feront partie.",
        "Rbet l-mail w l-agenda dyalek f Settings, te7t “Your day”, w ghadi ydekhlo f hadchi.",
    ),
    "brief.projects": (
        "{count} projects have uncommitted work: {names}.",
        "{count} projets ont du travail non validé : {names}.",
        "{count} projats fihom khedma bla commit: {names}.",
    ),
    "brief.clean": (
        "All your projects are committed.",
        "Tous tes projets sont à jour.",
        "Ga3 projats dyalek mcommityin.",
    ),
    "brief.running": ("Running now: {names}.", "En cours : {names}.", "Khddamin daba: {names}."),
    "brief.reminders": (
        "Next reminder at {time}: {text}",
        "Prochain rappel à {time} : {text}",
        "Rappel jay m3a {time}: {text}",
    ),
    "brief.failed": (
        "{count} plans did not finish since yesterday.",
        "{count} plans n'ont pas abouti depuis hier.",
        "{count} plans ma kemlouch men lbar7.",
    ),
    "list.projects": (
        "You have {count} projects: {names}.",
        "Tu as {count} projets : {names}.",
        "3ndek {count} projats: {names}.",
    ),
    "list.no_projects": (
        "I don't know any project yet. Add a folder under Projects.",
        "Je ne connais encore aucun projet. Ajoute un dossier dans Projects.",
        "Mazal ma 3reft 7ta projet. Zid dossier f Projects.",
    ),
    "list.runs": ("Running now: {names}.", "En cours : {names}.", "Khddamin daba: {names}."),
    "list.no_runs": ("NEXUS has not started anything.", "NEXUS n'a rien démarré.", "NEXUS ma demarra walo."),
    "about.automations": (
        "These run by themselves: {names}. You turn one off, run it now or delete it in Settings, under Automations.",
        "Celles-ci tournent toutes seules : {names}. Dans Settings, sous Automations, tu peux en couper une, la lancer "
        "ou la supprimer.",
        "Hado kaykhdmo b wa7edhom: {names}. T9der ttfi we7da, tlanciha wla tmse7ha f Settings, f Automations.",
    ),
    "about.no_automations": (
        "Nothing runs by itself. Say when and what, like “every day at 18:00 remind me to drink water”, and say yes.",
        "Rien ne tourne tout seul. Dis quand et quoi, comme « tous les jours à 18h rappelle-moi de boire », puis oui.",
        "7ta 7aja ma katkhdem b wa7edha. Goul imta w chno, b7al “kol nhar f 18:00 fekkerni nchreb lma”, w goul ah.",
    ),
    # What starts an automation, and the offer to keep one
    "when.every_day": ("Every day at {at}", "Tous les jours à {at}", "Kol nhar f {at}"),
    "when.weekdays": ("Every weekday at {at}", "Du lundi au vendredi à {at}", "Mn tnin l jem3a f {at}"),
    "when.days": ("Every {days} at {at}", "Chaque {days} à {at}", "Kol {days} f {at}"),
    "when.minutes": ("Every {count} minutes", "Toutes les {count} minutes", "Kol {count} d9i9a"),
    "when.hour": ("Every hour", "Toutes les heures", "Kol sa3a"),
    "when.hours": ("Every {count} h", "Toutes les {count} h", "Kol {count} d sway3"),
    "when.cpu": ("the processor", "le processeur", "l-processeur"),
    "when.memory": ("the memory", "la mémoire", "la mémoire"),
    "when.disk": ("the disk", "le disque", "disque"),
    "when.battery": ("the battery", "la batterie", "la batterie"),
    "when.above": (
        "When {reading} stays above {value}% for {hold} s",
        "Quand {reading} reste au-dessus de {value} % pendant {hold} s",
        "Ila b9at {reading} foug {value}% moddat {hold} s",
    ),
    "when.below": (
        "When {reading} stays below {value}% for {hold} s",
        "Quand {reading} reste sous {value} % pendant {hold} s",
        "Ila b9at {reading} te7t {value}% moddat {hold} s",
    ),
    "when.file_change": (
        "When {pattern} changes in {folder}",
        "Quand {pattern} change dans {folder}",
        "Mli kaytbeddel {pattern} f {folder}",
    ),
    "when.program_stopped": (
        "When a program stops with an error",
        "Quand un programme s'arrête avec une erreur",
        "Mli kay7bes chi programme b erreur",
    ),
    "when.plan_failed": ("When a plan fails", "Quand un plan échoue", "Mli ma kaykmelch chi plan"),
    "when.nexus_started": ("When NEXUS starts", "Quand NEXUS démarre", "Mli kaybda NEXUS"),
    "when.manual": ("When you start it", "Quand tu la lances", "Mli katlanciha nta"),
    "automation.offer": (
        "{when}: {what}. Shall I turn it on?",
        "{when} : {what}. Je l'active ?",
        "{when}: {what}. Nch3elha?",
    ),
    "automation.on": (
        "It is on. You will find it in Settings, under Automations.",
        "C'est activé. Tu la retrouves dans Settings, sous Automations.",
        "Safi, ch3eltha. Ghadi tl9aha f Settings, f Automations.",
    ),
    # For one time, and at once: “open Spotify tomorrow at 8”.
    "automation.later": ("All right. {when}: {what}.", "D'accord. {when} : {what}.", "Wakha. {when}: {what}."),
    "automation.paused": (
        "It is kept, but all automations are paused. Turn them on again in Settings.",
        "Je la garde, mais toutes les automatisations sont en pause. Réactive-les dans Settings.",
        "Safi, 7tafedt biha, walakin ga3 l-automations m7bousin. 3awed ch3elhom f Settings.",
    ),
    "automation.no": ("All right, I leave it.", "D'accord, je laisse.", "Wakha, khellitha."),
    "automation.cannot": (
        "I cannot do that by myself at a set time. {why}",
        "Je ne peux pas le faire seul à une heure fixe. {why}",
        "Ma n9derch ndirha b wa7di f wa9t m7edded. {why}",
    ),
    "automation.no_step": (
        "“{order}” is something to answer, and not something to do.",
        "« {order} » appelle une réponse, pas une action.",
        "“{order}” fiha ghir jawab, machi chi 7aja ndirha.",
    ),
    "automation.undo": (
        "“{step}” cannot be undone, so it always needs you.",
        "« {step} » est irréversible, donc il me faut toujours ton accord.",
        "“{step}” ma katrje3ch lour, donc dima khassni nsewlek.",
    ),
    "automation.denied": (
        "“{step}” is not allowed: {reason}.",
        "« {step} » n'est pas autorisé : {reason}.",
        "“{step}” mamnou3a: {reason}.",
    ),
    "list.none": ("There is nothing to list yet.", "Il n'y a encore rien à lister.", "Mazal ma kayn walo."),
    "recall.some": ("{items}", "{items}", "{items}"),
    "recall.none": (
        "I don't remember anything about that.",
        "Je n'ai aucun souvenir à ce sujet.",
        "Ma 3a9elch 3la 7ta 7aja 3la hadchi.",
    ),
    "review.some": ("Since yesterday: {items}", "Depuis hier : {items}", "Men lbar7: {items}"),
    "review.none": (
        "I have not done anything since yesterday.",
        "Je n'ai rien fait depuis hier.",
        "Ma dert walo men lbar7.",
    ),
    "chat.no_model": (
        "I need a language model for that. Choose one in Settings, under Who thinks. Plain orders work without one.",
        "Il me faut un modèle de langue pour ça. Choisis-en un dans Settings, sous Who thinks. Les ordres simples "
        "marchent sans.",
        "Khassni modèle bach njawbek 3la hadi. Khtar wa7ed f Settings, f Who thinks. L-orders sahlin khddamin blah.",
    ),
    "rest": ("All right, going quiet.", "D'accord, je me mets en veille.", "Wakha, ghadi nn3ess."),
    "about.model_on": (
        "Yes — {name} is running on this computer, so I can read unusual sentences and answer questions.",
        "Oui — {name} tourne sur cet ordinateur, je peux donc lire les phrases inhabituelles et répondre aux questions.",
        "Ah — {name} khddam f had l PC, dakchi 3lach n9der nfhem jomal s3iba w njaweb 3la les questions.",
    ),
    "about.model_online": (
        "Yes, {name} thinks for me, over the internet.",
        "Oui, c'est {name} qui réfléchit pour moi, par internet.",
        "Ah, {name} howa li kayfekker liya, mn l-internet.",
    ),
    "about.model_off": (
        "{name} is downloaded but not in use. Choose This computer in Settings, under Who thinks.",
        "{name} est téléchargé mais pas utilisé. Choisis This computer dans Settings, sous Who thinks.",
        "{name} metnezzel walakin ma khddamch. Khtar This computer f Settings, f Who thinks.",
    ),
    "about.model_none": (
        "No, I follow plain orders without one. To ask me anything else, choose a model in Settings, under Who thinks.",
        "Non, je suis les ordres simples sans modèle. Pour tout le reste, choisis-en un dans Settings, sous Who thinks.",
        "Lla, kandir l-orders sahlin bla modèle. Bach tsewwelni 3la lba9i, khtar wa7ed f Settings, f Who thinks.",
    ),
    "about.mic_on": (
        "The microphone is on, so I'm listening.",
        "Le micro est activé, je t'écoute.",
        "Ah, l micro khddam w ana kansme3.",
    ),
    "about.mic_off": (
        "The microphone is off. Turn it on under Voice in Settings.",
        "Le micro est coupé. Active-le dans Réglages, sous Voix.",
        "Ah, l micro tfi. Ch3lo f Settings, f Voice.",
    ),
    "about.identity": (
        "I'm NEXUS. I run on your own computer, understand what you ask and do it, step by step.",
        "Je suis NEXUS. Je tourne sur ton ordinateur, je comprends ce que tu demandes et je le fais, étape par étape.",
        "Ana NEXUS. Kankhdem f l PC dyalek, kanfhem li katgoul w kandiro, khetwa b khetwa.",
    ),
    "about.version": (
        "This is NEXUS {version}.",
        "Ceci est NEXUS {version}.",
        "Hadi NEXUS {version}.",
    ),
    "about.privacy": (
        "Everything runs on this computer. Nothing you say or do leaves it unless you pick an online model yourself.",
        "Tout se passe sur cet ordinateur. Rien de ce que tu dis ou fais n'en sort, sauf si tu choisis toi-même un modèle en ligne.",
        "Kolchi kaywe9e3 f had l PC. 7ta haja ma katkhrej, illa ila khtariti nta chi modèle online.",
    ),
    "about.privacy_online": (
        "What you ask, what you had me remember and what I read to carry it out go to {name}. The sound of your voice "
        "stays on this computer.",
        "Ce que tu demandes, ce que tu m'as fait retenir et ce que je lis pour le faire vont à {name}. Le son de ta voix "
        "reste sur cet ordinateur.",
        "Dakchi li katgoul, dakchi li gelti liya n3e9el 3lih, w dakchi li kan9ra bach ndirou, kaymchiw l {name}. Sout "
        "dyalek kayb9a f l-PC.",
    ),
    # What it can do, from its real state: what it always does, what a model adds, and what it may do by itself.
    "help.orders": (
        "I open and close programs, sites and folders, play music, set the volume, keep reminders and start your projects.",
        "J'ouvre et je ferme les programmes, les sites et les dossiers, je mets de la musique, je règle le volume, je garde "
        "tes rappels et je lance tes projets.",
        "Kan7ell w kansedd les programmes, les sites w les dossiers, kandir l-mousi9a, kanbeddel sout, kanfekkrek, w "
        "kandemarri les projets dyalek.",
    ),
    "help.model": (
        "I also answer questions, write, work with your files, run commands and look things up on the web.",
        "Je réponds aussi aux questions, j'écris, je travaille avec tes fichiers, je lance des commandes et je cherche sur "
        "le web.",
        "Kanjaweb 7ta 3la les questions, kankteb, kankhdem f les fichiers dyalek, kanlanci les commandes w kan9elleb f l-web.",
    ),
    "help.no_model": (
        "To ask me anything else, choose a model in Settings, under Who thinks.",
        "Pour me demander autre chose, choisis un modèle dans Settings, sous Who thinks.",
        "Bach tsewwelni 3la 7aja okhra, khtar modèle f Settings, f Who thinks.",
    ),
    "help.full": (
        "I do it at once, and ask only before what cannot be undone.",
        "Je le fais tout de suite, et je ne demande qu'avant ce qui ne peut pas être annulé.",
        "Kandirha f l-blassa, w kansewwel ghir 9bel chi 7aja li ma katrje3ch.",
    ),
    "help.ask": (
        "Before each change I show you the step and wait for your yes.",
        "Avant chaque changement, je te montre l'étape et j'attends ton oui.",
        "9bel ay tbdil kanwerrik l-étape w kantsenna l-ah dyalek.",
    ),
    "help.read": (
        "For now I may only look: you have not allowed me to change anything.",
        "Pour l'instant je peux seulement regarder : tu ne m'as pas permis de changer quoi que ce soit.",
        "Daba n9der ghir nchouf: ma khellitinich nbeddel 7ta 7aja.",
    ),
    "nothing_to_repeat": (
        "There is nothing to repeat yet.",
        "Il n'y a encore rien à refaire.",
        "Mazal ma kayn walo n3awdo.",
    ),
    "nothing_to_undo": (
        "There is nothing I can undo.",
        "Il n'y a rien que je puisse annuler.",
        "Ma kayn walo li n9der nrejje3.",
    ),
    "undone": ("Undone. {facts}", "Annulé. {facts}", "Rejje3tha. {facts}"),
    "undo.trash": (
        "It is in the recycle bin. Open the bin, choose it there and restore it.",
        "C'est dans la corbeille. Ouvre-la, choisis-le et restaure-le.",
        "Rah f la corbeille. 7ellha, khtarha w dir restaurer.",
    ),
    "undo.cannot": (
        "This cannot be undone: {what}.",
        "On ne peut pas annuler ça : {what}.",
        "Hadi ma tatrejje3ch: {what}.",
    ),
    # What was worked out
    "reckon.sum": ("{asked} is {result}.", "{asked}, ça fait {result}.", "{asked} hiya {result}."),
    "reckon.sum.about": (
        "{asked} is about {result}.",
        "{asked}, ça fait environ {result}.",
        "{asked} hiya t9riban {result}.",
    ),
    "reckon.day": ("1 day", "1 jour", "nhar wa7ed"),
    "reckon.days": ("{count} days", "{count} jours", "{count} nhar"),
    "reckon.weeks": ("{weeks} weeks", "{weeks} semaines", "{weeks} d simanat"),
    "reckon.weeks.and": (
        "{weeks} weeks and {days} days",
        "{weeks} semaines et {days} jours",
        "{weeks} d simanat w {days} d liyam",
    ),
    "reckon.years": ("{count} years.", "{count} ans.", "{count} 3am."),
    "reckon.until": ("{long}. It is on {date}.", "{long}. C'est le {date}.", "{long}. Ghadi tkoun nhar {date}."),
    "reckon.today": ("It is today.", "C'est aujourd'hui.", "Lyoum hada."),
    "reckon.since": ("{long} since {date}.", "{long} depuis le {date}.", "{long} men nhar {date}."),
    "reckon.between": (
        "{long} between {first} and {second}.",
        "{long} entre le {first} et le {second}.",
        "{long} bin nhar {first} w nhar {second}.",
    ),
    "reckon.weekday": ("It is {date}.", "C'est le {date}.", "Hada nhar {date}."),
    "automation.saved": ("Saved. {when}", "Enregistré. {when}", "Tsejjel. {when}"),
}

_INDEX = {EN: 0, FR: 1, ARY: 2}

_ROLES = {
    "backend": ("backend", "backend", "backend"),
    "frontend": ("frontend", "frontend", "frontend"),
    "worker": ("worker", "worker", "worker"),
    "tests": ("tests", "tests", "tests"),
}


_ON_A_MAC = HERE == "darwin"


def say(key: str, language: Language, **values: object) -> str:
    """A value that is written differently in each language comes as one text per language."""
    told = {
        name: value[language.value] if isinstance(value, dict) and language.value in value else value
        for name, value in values.items()
    }
    said = PHRASES[key][_INDEX[language]].format(**told).strip()
    return said.replace("recycle bin", "trash") if _ON_A_MAC else said


def role(name: str, language: Language) -> str:
    return _ROLES.get(name, (name, name, name))[_INDEX[language]]


def delay(minutes: float, language: Language) -> str:
    """`90` → "1 h 30 min", readable in all three languages."""
    total = max(1, round(minutes * 60))
    hours, rest = divmod(total, 3600)
    whole_minutes, seconds = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(f"{hours} h")
    if whole_minutes:
        parts.append(f"{whole_minutes} min")
    if seconds and not hours:
        parts.append(f"{seconds} s")
    return " ".join(parts)


_DAYS = {
    EN: ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    FR: ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    ARY: ("l-tnin", "t-tlat", "l-arb3", "l-khmis", "j-jem3a", "s-sebt", "l-7edd"),
}
_MONTHS = {
    EN: (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ),
    FR: (
        "janvier", "février", "mars", "avril", "mai", "juin",
        "juillet", "août", "septembre", "octobre", "novembre", "décembre",
    ),
}  # fmt: skip


def dates(moment: date, year: bool = True) -> dict[str, str]:
    """One day, written in each language. In Darija the months keep their French names."""
    day, month, end = moment.day, moment.month - 1, f" {moment.year}" if year else ""
    return {
        "en": f"{_DAYS[EN][moment.weekday()]} {day} {_MONTHS[EN][month]}{end}",
        "fr": f"{_DAYS[FR][moment.weekday()]} {day} {_MONTHS[FR][month]}{end}",
        "ary": f"{_DAYS[ARY][moment.weekday()]} {day} {_MONTHS[FR][month]}{end}",
    }


# How many days away, and what people call that day.
_NEAR = {
    -1: ("yesterday", "hier", "lbar7"),
    0: ("today", "aujourd'hui", "lyoum"),
    1: ("tomorrow", "demain", "ghedda"),
}
_CODES = ("en", "fr", "ary")


def spans(first: date, last: date, today: date) -> dict[str, str]:
    """A day or a few of them, the way people call them: “today”, “on Friday”, “this weekend”."""
    if first != last:
        days = (last - first).days + 1
        if first.weekday() == 5 and days == 2:
            return dict(zip(_CODES, ("this weekend", "ce week-end", "had weekend"), strict=True))
        told = f"in the next {days} days", f"dans les {days} prochains jours", f"f had {days} iyam"
        if first > today and first.weekday() == 0 and days == 7:
            told = "next week", "la semaine prochaine", "simana jaya"
        elif first > today and first.day == 1 and first.month == last.month:
            month = first.month - 1
            told = f"in {_MONTHS[EN][month]}", f"en {_MONTHS[FR][month]}", f"f {_MONTHS[FR][month]}"
        return dict(zip(_CODES, told, strict=True))
    away = (first - today).days
    if away in _NEAR:
        return dict(zip(_CODES, _NEAR[away], strict=True))
    names = {code: _DAYS[Language(code)][first.weekday()] for code in _CODES}
    if not -7 < away < 7:
        # Without its date, a day of another week would be taken for the one of this week.
        year = f" {first.year}" if first.year != today.year and abs(away) > 60 else ""
        month = first.month - 1
        names["en"] += f" {first.day} {_MONTHS[EN][month]}{year}"
        names["fr"] += f" {first.day} {_MONTHS[FR][month]}{year}"
        names["ary"] += f" {first.day} {_MONTHS[FR][month]}{year}"
    return {"en": f"on {names['en']}", "fr": names["fr"], "ary": f"nhar {names['ary']}"}


def moments(at: datetime | None) -> dict[str, str]:
    """A time and its day, seen from now: “today at 10:12”, « lundi à 9:00 », “lbar7 m3a 18:20”."""
    if at is None:
        return {"en": "at an unknown time", "fr": "à une heure inconnue", "ary": "ma ma3roufch weqtach"}
    local = at.astimezone()
    day, clock = spans(local.date(), local.date(), now().astimezone().date()), f"{local:%H:%M}"
    return {"en": f"{day['en']} at {clock}", "fr": f"{day['fr']} à {clock}", "ary": f"{day['ary']} m3a {clock}"}


def join(facts: list[str]) -> str:
    return " ".join(dict.fromkeys(fact for fact in facts if fact))


def closed(text: str) -> str:
    """A reason as a sentence of its own: it ends once, whether it was written with a full stop or without."""
    text = text.strip()
    return text if not text or text[-1] in ".!?…" else f"{text}."
