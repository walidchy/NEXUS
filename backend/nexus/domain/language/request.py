"""Whether a sentence is said to an assistant, by its form alone: a question, or a request to do something.

After an answer NEXUS listens on for some seconds, and what it hears then may be for somebody else in the room. Its own
orders it knows by the grammar. A language model answers nearly anything, so there the form has to decide: "and what
about tomorrow?" and "make it shorter" are for whoever has just answered, "I told her we would come on Sunday" is not.

This is for what was heard, in the languages the hearing knows. It decides nothing about what is typed.
"""

import re

from nexus.domain.language.text import fold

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
    r"|describe|repeat|remind|remember|forget|download|install|build|fix|change|edit|continue|draw|define|spell|print|zip"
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


def said_to_an_assistant(sentence: str) -> bool:
    text = _BEGINS.sub("", fold(sentence).strip())
    if not text:
        return False
    # The hearing writes a question mark where the voice went up. “Où” without its accent is another word.
    asked = text.endswith("?") or sentence.strip().casefold().startswith("où ")
    return asked or bool(_ASKS.match(text) or _WANTS.match(text))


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
