"""Whether a sentence is said to an assistant, by its form alone: a question, or a request to do something.

After an answer NEXUS listens on for some seconds, and what it hears then may be for somebody else in the room. Its own
orders it knows by the grammar. A language model answers nearly anything, so there the form has to decide: "and what
about tomorrow?" and "make it shorter" are for whoever has just answered, "I told her we would come on Sunday" is not.

This is for what was heard, in the languages the hearing knows. It decides nothing about what is typed.
"""

import re

from nexus.domain.language.arabic import is_arabic
from nexus.domain.language.text import fold, keys
from nexus.domain.language.tokens import tokens_of
from nexus.domain.language.tongue import speaks_darija
from nexus.domain.language.types import Verb
from nexus.domain.language.verbs import alike, in_darija

# What a sentence may begin with before it says anything: “OK, and now make it shorter”.
_BEGINS = re.compile(
    r"^(?:(?:ok|okay|so|and|then|now|well|also|but|please|hey|no|yes|yeah|right|great|thanks|thank you|alors|et|donc|puis"
    r"|maintenant|bon|bien|non|oui|d'accord|merci|mais|s'il te plait|s'il vous plait)\b[\s,.!]*)+"
)
_ASKS = re.compile(
    r"(?:what|who|whom|whose|which|when|where|why|how|is|are|was|were|do|does|did|can|could|will|would|should|has|have)\b"
    r"|(?:que|quoi|qui|quel|quelle|quels|quelles|quand|pourquoi|comment|combien|est-ce|peux-tu|pouvez-vous|peut-on|as-tu"
    r"|sais-tu|connais-tu|tu peux|tu sais|tu connais|vous pouvez|c'est (?:quoi|qui|ou|combien))\b|qu'"
)
# Requests that are made to an assistant. “Look”, “put”, “come” and “wait” are said to people.
_WANTS = re.compile(
    r"(?:tell|show|give|explain|translate|write|rewrite|read|make|create|find|search|open|close|start|stop|pause|play|send"
    r"|save|move|copy|rename|delete|remove|add|turn|switch|set|check|compare|summari[sz]e|convert|calculate|count|list"
    r"|describe|repeat|remind|remember|forget|download|install|build|fix|change|edit|continue|go on|keep going|carry on"
    r"|draw|define|spell|print|zip"
    r"|organi[sz]e|sort|clean|undo|redo|suggest|recommend|choose|update|run|test|shorten|correct|improve|finish|generate"
    r"|prepare|plan|schedule|cancel|i(?: want| need|'d like| would like) (?:you to|to (?:know|see|learn|understand)))\b"
    r"|(?:dis|dites|montre|donne|explique|traduis|ecris|reecris|lis|fais|cree|trouve|cherche|recherche|ouvre|ferme|lance"
    r"|demarre|arrete|joue|envoie|enregistre|deplace|copie|renomme|supprime|efface|ajoute|regle|allume|eteins|verifie"
    r"|compare|resume|convertis|calcule|compte|liste|decris|repete|rappelle|souviens|oublie|telecharge|installe"
    r"|construis|corrige|change|modifie|continue|dessine|definis|imprime|organise|range|nettoie|annule|raconte|propose"
    r"|conseille|choisis|recommence|raccourcis|ameliore|prepare|planifie|je (?:veux|voudrais) (?:que tu|savoir)"
    r"|j'aimerais (?:que tu|savoir))(?:z|ez)?\b"
    # The same answer another way: “in French”, “en deux mots”.
    r"|in (?:english|french|arabic|spanish|german|italian|short|(?:more )?detail|other words|(?:one|two|a few) \w+)\b"
    r"|en (?:anglais|francais|arabe|espagnol|allemand|italien|resume|bref|detail|une? \w+|deux \w+|quelques \w+)\b"
)
# What is asked of whoever works in a window for the user. Where one of these words is said to people as well, what follows
# it tells: “pick up the phone”, “use your hands”, “go to your room”, « retourne à la maison ».
_SHOWN = (
    r"(?:next|previous|first|second|third|last|other|top|bottom|start|beginning|end|page|site|website|list|menu|search"
    r"|results?|home ?page|settings|profile|account|channel|inbox|cart|tab)\b"
)
_IN_A_WINDOW = re.compile(
    r"(?:press|click|tap|type|scroll|swipe|select|fill (?:in|out|it|the)|log (?:me )?(?:in|out)|sign (?:me )?(?:in|out|up)"
    r"|skip|refresh|reload|zoom|tick|untick|uncheck|accept|decline|drag|paste|upload|reply|subscribe|unsubscribe"
    r"|pick(?! up)|use (?:the|this|that|it)|try (?:again|it again|another|the)"
    r"|go (?:back(?! to (?:your|bed|work|school)\b)|forward))\b"
    rf"|go to (?:the |my |that )?(?:very )?{_SHOWN}"
    r"|(?:clique|appuie|tape|defile|selectionne|remplis|connecte|deconnecte|actualise|recharge|zoome|dezoome|coche|decoche"
    r"|accepte|refuse|colle|utilise|reessaie|reessaye|reponds|abonne)(?:z|ez)?\b"
    r"|passe (?:la|cette) (?:pub|publicite|video|suivante)\b"
    r"|(?:reviens|retourne|va|descends|remonte) (?:en arriere|en haut|en bas|(?:a la|au|dans la) (?:page|premiere?|deuxieme"
    r"|second|seconde|derniere?|precedente?|suivante?|debut|fin|liste|menu|site|recherche|resultats?|panier|profil))\b"
)


# The same in Darija, in one spelling: in Arabic letters it is written by its consonants. What may stand first,
_BEGINS_IN_DARIJA = frozenset(
    keys("w wa ou iwa aywa iyeh ah la lla safi daba tani yallah 3afak ok okay merci chokran bon ghir mzyan zwin")
)
# what asks,
_ASKS_IN_DARIJA = frozenset(
    keys("wach chno chnou achno 3lach kifach fin fayn ch7al chkoun imta fo9ach ach chmen ina bchhal")
)
# and what is asked for. “Chouf”, “sir”, “aji”, “jib” and “tsenna” are said to people.
_WANTS_IN_DARIJA = frozenset(
    keys(
        "kteb zid kemmel beddel 7eyyed mse7 sawb sob sayeb 9elleb l9a 7ell sedd khdem chghel tle9 7bes tfi ch3el 3awed terjem "
        "lkhes chre7 goul werrini 9ra 7seb sifet nsekh 7ewwel sme3ni fekkerni jme3 9ad resem 3tini 3tani khtaser fsser "
        "kopi copyi modifi corrigi testi commiti pushi installi telechargi supprimi ajouti generi analysi resumi enregistri "
        "verifi programmi deployi demari lansi creyi continui organisi traduisi expliqui "
        # In a window: press, choose, fill in, and the French ones as they are said.
        "wrek brek kliki khtar 3emmer skippi scrolli selectionni validi accepti refusi zoomi actualisi rafrechi konekti"
    )
)
# “Bghitek tkteb…”, “t9der t3tini…”, “khassek tbeddel…”: a wish, said to whoever listens.
_WISHES_IN_DARIJA = frozenset(keys("bghitek bghitk t9der te9der khassek khasek momkin"))


# Without a digit in them, only these words are Darija for certain.
_FOR_CERTAIN = frozenset({"kemmel", "kmel", "kml", "zid", "zidi", "khtar", "wrek", "kliki", "skippi", "scrolli"})
_ENDS = ("liya", "hom", "ha", "ho", "li", "h", "")


def _said_in_darija(sentence: str) -> bool:
    words = tokens_of(sentence, lambda _: False).words
    said = [word.key for word in words if not word.is_break]
    while said and any(alike(said[0], word) for word in _BEGINS_IN_DARIJA):
        said.pop(0)
    if not said or not (is_arabic(sentence) or speaks_darija(words) or said[0] in _FOR_CERTAIN):
        return False
    first, *rest = said
    # “Dir liya…”, “7ot liya…”: said to people as well, and then there is more behind it than a word.
    if any(alike(first, word) for word in ("dir", "7ot")):
        return bool(rest)
    if any(alike(first, word) for word in _ASKS_IN_DARIJA | _WISHES_IN_DARIJA):
        return True
    # `وزيد` is “and add”, `ترجمها` is “translate it”: one word each, as they are written.
    forms = {form.removesuffix(end) for form in (first, first.removeprefix("w")) for end in _ENDS}
    return any(alike(form, word) for form in forms if len(form) >= 2 for word in _WANTS_IN_DARIJA)


def said_to_an_assistant(sentence: str) -> bool:
    if _said_in_darija(sentence):
        return True
    text = _BEGINS.sub("", fold(sentence).strip())
    if not text:
        return False
    # The hearing writes a question mark where the voice went up. “Où” without its accent is another word.
    asked = text.endswith("?") or sentence.strip().casefold().startswith("où ")
    return asked or bool(_ASKS.match(text) or _WANTS.match(text) or _IN_A_WINDOW.match(text))


# A question about what is or was, and nothing to do. “Can you make a folder?” asks for a folder.
_ONLY_ASKS = re.compile(
    r"(?:what|who|whom|whose|which|when|where|why|how|is|are|was|were|do|does|did|has|have)\b"
    r"|(?:que|quoi|qui|quel|quelle|quels|quelles|quand|pourquoi|comment|combien|est-ce|as-tu|avez-vous|ou est|ou sont"
    r"|c'est (?:quoi|qui|ou|combien))\b|qu'"
    r"|(?:wach|chno|chnou|achno|ach|fin|3lach|kifach|chkoun|chkon|ch7al|imta|fo9ach)\b"
    r"|(?:واش|شنو|اشنو|اش|فين|علاش|كيفاش|شكون|شحال|امتى|فوقاش)(?!\w)"
)
_POLITE_ORDER = re.compile(
    r"\b(?:can|could|would|will) you\b|\b(?:tu peux|peux-tu|tu pourrais|vous pouvez|pouvez-vous|t9der|te9der)\b|تقدر"
)


def only_asks(sentence: str) -> bool:
    """Whether somebody wants to know something, and wants nothing done. This one is for what is typed as well."""
    text = _BEGINS.sub("", fold(sentence).strip())
    return bool(_ONLY_ASKS.match(text)) and not _POLITE_ORDER.search(text)


# -- what the user asked for in so many words --------------------------------------------------------
#
# A task that has read a page asks before it changes anything: the page may have asked for it. These two tell what the
# user asked for himself.

_WRITES = frozenset(
    keys(
        "write save put make create store export copy list note écris écrire écris-moi enregistre enregistrer mets crée "
        "créer fais sauvegarde exporte liste copie dir 7ot 7et enregistri sjel sejjel jme3"
    )
)
_DOCUMENTS = frozenset(
    keys(
        "file document doc docx word excel xlsx csv spreadsheet table note notes memo report txt text folder letter "
        "fichier fichiers tableau rapport lettre dossier texte bloc-notes lfichier ldossier lword lexcel wer9a"
    )
)


# “Save it as ideas.txt”: a name that ends like a document is one. A script is not: what runs is asked about.
_NAMED_DOCUMENT = re.compile(r"\b[\w-]+\.(?:txt|md|docx|csv|xlsx|pdf)\b", re.IGNORECASE)


def wants_a_document(request: str) -> bool:
    """“Look it up and write it in a Word file”, « cherche et mets-le dans un tableau », “9elleb w ktebha f fichier”."""
    said = {word.key for word in tokens_of(request, lambda _: False).words}
    said |= {key.removeprefix("l-") for key in said} | {key[1:] for key in said if key.startswith("w")}
    writes = said & _WRITES
    creates = writes or any(verb is Verb.CREATE for key in said for _, verb in in_darija(key))
    # “Note it down” names no document, and “write it in a note” does: the word that writes is not the one written in.
    documents = (said & _DOCUMENTS) - (writes if len(writes) == 1 else set())
    return bool(creates and (documents or _NAMED_DOCUMENT.search(request)))


_PUSHES = re.compile(
    r"\b(?:push|pushe|pushes|pushi|pushih|pushiha|pouche|pousse|pousser|boch|pouch)\b"
    r"(?![\s-]*(?:up|button|bouton|notif\w*|message|the button))|(?<!\w)و?(?:بوش|پوش|بوشي|بوشيه|بوشيها)(?!\w)"
)


def wants_a_push(request: str) -> bool:
    """“Commit and push”: the user wants the work of a project to go to its server, and says so."""
    return bool(_PUSHES.search(fold(request)))
