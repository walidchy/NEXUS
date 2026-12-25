"""The words around an order: politeness, "I told you that I want you to", names people call each other.

An order is rarely said alone. Instead of listing sentences, this module knows the small words of each language
by what they do. A run of such words is the frame, and what follows it is the content. The frame still matters:
"don't" takes the order back, "no" corrects the last one, "I want" makes an order of a bare name.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Who speaks and who is spoken to.
_PEOPLE = _set(
    "i you u ya we us me my someone somebody anybody"
    " je j tu t vous nous on moi toi te m ta ton mon"
    " ana nta ntina nti ntouma 7na 7nna"
)
# Being able, being about to, having to.
_ABLE = _set(
    "can could would will should shall may might must cannot cant couldnt wouldnt wont gonna wanna gotta able going"
    " supposed am are be been was were have has had having do does t m re ll d ve got mind possible"
    " peux pouvez peut pourrais pourriez pourrait veux voulez veut voudrais voudrait vas allez allons sais savez dois doit"
    " devrais faut faudrait suis es est ai as avez aurais serait possible"
    " t9der te9der ta9der tqder t9dar tkder ti9der n9der ne9der y9der momkin mumkin ymken ymkn imken imkn mimken"
    " wach wash wax wesh wech ghadi radi rani rak raki ra rah raha"
)
_WANT = _set(
    "want wants wanted wanting need needs needed like love wish prefer trying try"
    " aimerais aimerait besoin envie souhaite souhaiterais"
    " bghit bghitek bghitk bghitak bghitkom bghina baghi baghia kanbghi bgha rit brit britk britek britak"
    " khassni khasni khess khassna khsni khesni m7taj me7taj"
)
_SAID = _set(
    "told said say saying asked asking ask meant mean telling repeat already"
    " dit disais demande demandais demander repete redis"
    " glt golt gelt goult gltlik goltlik gltlek 9olt 9lt 9oltlik qolt tlebt tlebtek gltha"
)
_LINK = _set(
    "that to if so and but because cause cuz well then"
    " que qu de d a si bien pour et mais car alors donc"
    " bach bax bech belli bli billi ila w o ou wa walakin 7it lik lek lk li liya lia lya lina"
)
# Nothing changes without them.
SOFT = _set(
    "please pls plz just now again really actually maybe kindly quickly quick real simply finally right away asap"
    " immediately directly once hey hi yo ok okay alright all oh um uh uhm hmm er ah hm yeah man bro bruh brother dude mate buddy"
    " pal boss sir friend dear sis chief listen look come nexus jarvis assistant thanks thank kind still too also instead rather"
    " for here fast soon today only even ever damn seriously literally honestly basically"
    " svp stp s il te plait merci gentiment juste maintenant encore vite rapidement simplement aussi bon ben bah voila"
    " vraiment toujours immediatement directement tout suite salut bonjour coucou eh he hein euh mec frere frerot poto gars chef"
    " patron ecoute allez stplait plutot enfin"
    " 3afak 3fak 3afakom afak chokran choukran daba dghya deghya dghia ghir ghi tani 3awtani mazal deja zaama zaema za3ma"
    " safi 3ad khoya khouya khuya xoya sahbi sa7bi sahby sa7by yalla yallah ewa iwa aji awdi 3chiri lkhawa sidi lalla lah llah"
    " ykhalik ykhlik ykhellik y7efdek hya aw azine zine a al"
)
# Words that never name anything. Whatever else is left in an order was not understood.
SMALL = (
    SOFT
    | _PEOPLE
    | _ABLE
    | _WANT
    | _SAID
    | _LINK
    | _set("the an is it there hadchi dakchi ca cela y en au aux du des le la les l un une")
)
_NOT = _set("not never dont don ne n jamais pas machi mashi")
_NO = _set("no nope nah non nan lla")
# "May I ask you to", "go ahead and": pieces that contain a word that means something else on its own.
_PIECES: tuple[tuple[str, ...], ...] = tuple(
    tuple(piece.split())
    for piece in (
        "go ahead and",
        "go ahead",
        "come on",
        "help me to",
        "help me",
        "let me",
        "let s",
        "make sure to",
        "make sure you",
        "be able to",
        "would you mind",
        "do you mind",
        "how about",
        "what about",
        "why don t you",
        "why can t you",
        "why not",
        "i d like you to",
        "the thing is",
        "my friend",
        "right now",
        "est ce que",
        "est-ce que",
        "il faut que",
        "s il te plait",
        "s il vous plait",
        "s'il te plait",
        "aide moi a",
        "aide-moi a",
        "tout de suite",
        "3la khater",
        "3la wjeh lah",
        "f sabil lah",
    )
)
# After "can't", "won't" and the like, the word "you" makes it a request, not a refusal.
_ADDRESSED = _set("you u ya tu vous nta ntina nti")
# At the end of an order these say nothing about what is wanted.
_TAILS: tuple[tuple[str, ...], ...] = tuple(
    tuple(piece.split())
    for piece in (
        "for me",
        "for us",
        "if you can",
        "if you could",
        "if possible",
        "if you want",
        "if you don t mind",
        "real quick",
        "right now",
        "right away",
        "as soon as possible",
        "as i said",
        "as i told you",
        "like i said",
        "like i told you",
        "thank you",
        "pour moi",
        "si possible",
        "si tu peux",
        "si tu veux",
        "s il te plait",
        "s il vous plait",
        "s'il te plait",
        "tout de suite",
        "comme je t ai dit",
        "ila momkin",
        "ila mumkin",
        "ila t9der",
        "lah ykhalik",
        "lah ykhlik",
        "f had l we9t",
    )
)
_TAIL_WORDS = SOFT - _set("all for real kind right only") | _set("liya lia lya lik li")
# In a sentence the user dictates, only what is said to NEXUS itself is left out.
_POLITE_WORDS = _set(
    "please pls plz thanks bro bruh brother dude mate nexus jarvis stp svp merci 3afak 3fak afak chokran khoya khouya sahbi"
    " sa7bi khuya mec frere frerot stplait"
)


@dataclass(frozen=True, slots=True)
class Frame:
    """What stands before the content, and where the content begins."""

    end: int = 0
    wants: bool = False
    told: bool = False
    refuses: bool = False
    corrects: bool = False
    # Whether the sentence spoke to NEXUS at all: "can you", "I told you", "bghitek".
    addressed: bool = False


def frame(plain: Sequence[str], start: int, begins: Callable[[int], bool]) -> Frame:
    """Reads the frame from `start`. `begins` says whether an order opens at a position: that is where it ends."""
    index, refuses_at = start, -1
    wants = told = corrects = addressed = False
    while index < len(plain):
        piece = next((p for p in _PIECES if tuple(plain[index : index + len(p)]) == p), None)
        if piece and not (begins(index) and not _framed(plain, index + len(piece), begins)):
            index += len(piece)
            addressed = True
            continue
        word = plain[index]
        if begins(index):
            break
        if word in _NO and index + 1 < len(plain):
            corrects = True
        elif word in _NOT or _is_darija_no(plain, index):
            refuses_at = index
        elif word in _WANT:
            wants = True
        elif word in _SAID:
            told = True
        elif word in _PEOPLE or word in _ABLE or word in _LINK:
            pass
        elif word not in SOFT and word not in {",", ".", ":", ";", "!", "?", "-"}:
            break
        addressed = addressed or word in _ADDRESSED or word in _WANT or word in _ABLE
        index += 1
    return Frame(index, wants, told, _refuses(plain, refuses_at, index), corrects, addressed)


def _is_darija_no(plain: Sequence[str], index: int) -> bool:
    """`ma t7ellch`: the word before the verb and the end of the verb say no together. Alone, `ma` is French."""
    return plain[index] == "ma" and index + 1 < len(plain) and plain[index + 1].endswith(("ch", "sh", "x", "chi"))


def _framed(plain: Sequence[str], index: int, begins: Callable[[int], bool]) -> bool:
    """`help me open Chrome` is an order with a frame. `help me` alone is a call for help."""
    while index < len(plain) and not begins(index):
        if plain[index] not in SOFT | _PEOPLE | _LINK | _ABLE:
            return True
        index += 1
    return index < len(plain)


def _refuses(plain: Sequence[str], at: int, end: int) -> bool:
    """`don't open it`, and not `why don't you open it` or `can't you open it`."""
    if at < 0:
        return False
    after = at + 1
    while after < end and plain[after] == "t":
        after += 1
    return not (after < end and plain[after] in _ADDRESSED)


def without_tail(plain: Sequence[str], dictated: bool = False) -> int:
    """How many words are left once "for me", "please" and "quickly" are gone from the end."""
    end, words = len(plain), _POLITE_WORDS if dictated else _TAIL_WORDS
    moved = True
    while moved and end > 0:
        moved = False
        for piece in _TAILS:
            if len(piece) < end and tuple(plain[end - len(piece) : end]) == piece:
                end -= len(piece)
                moved = True
        if end > 1 and (plain[end - 1] in words or plain[end - 1] in {",", ".", "!", ";", ":"}):
            end -= 1
            moved = True
    return end
