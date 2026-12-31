"""What a model never does in the windows of other programs, whatever the user answers.

A yes is given to one press at a time, and one press looks like another. Paying, signing in, changing what protects the
computer, running a command, and reading or answering what people write to each other are for the user's own hands.

With full access the user has said that NEXUS may do what they do themselves. Then these windows are worked in like any
other, and what cannot be taken back is asked every time: what sends a message, pays, signs in, changes a protection or
runs a line in a terminal. Two things stay closed with every choice, because they would hand secrets to a model: the
programs that keep passwords, and the fields for a password or the number of a card. Those the user types.

The names on a screen are in its language, so each of these is known by what it is called in English, French and Arabic.
"""

import re
from collections.abc import Iterable

from nexus.domain.language.text import fold
from nexus.infrastructure.hands import Control, HandsError, Window
from nexus.infrastructure.hands.base import WRITABLE
from nexus.tools.base import Toolbox
from nexus.tools.desktop import GUARDED, KEEPS_SECRETS

COMMANDS = "NEXUS does not work in programs that run commands or operate another computer"
MESSAGES = "NEXUS reads and answers what people write to each other only with full access, which is chosen in Settings"
PROTECTION = "NEXUS does not change what protects this computer and its accounts"
MONEY = "NEXUS does not pay, buy or send money"
ACCOUNTS = "NEXUS does not sign in for anybody, and writes on no page that asks for a password"
SECRETS = (
    "NEXUS does not open what keeps passwords, and types no password and no number of a card. That is for the user"
)

# Where a line that is typed is run at once.
_CONSOLES = frozenset(
    [
        *("cmd", "powershell", "pwsh", "windowsterminal", "wt", "conhost", "bash", "powershell_ise", "mintty"),
        *("git-bash", "wsl", "wslhost", "ubuntu", "debian", "putty", "kitty", "alacritty", "wezterm-gui", "hyper"),
        *("tabby", "warp", "python", "pythonw", "py", "node", "regedit"),
        *("terminal", "iterm2", "ghostty", "script editor", "automator"),
    ]
)
_PASSWORDS_TITLE = re.compile(r"\b(passwords?|mots? de passe)\b|كلمات? المرور")

# Where what is typed is run, on this computer or another. The Explorer is one of them: its address line starts programs.
_RUN = frozenset(
    [
        *("explorer", "searchhost", "searchapp", "startmenuexperiencehost", "shellexperiencehost", "taskschd"),
        *("msconfig", "powershell_ise", "mintty", "git-bash", "wsl", "wslhost", "ubuntu", "debian", "putty"),
        *("kitty", "alacritty", "wezterm-gui", "hyper", "tabby", "warp", "python", "pythonw", "py", "node"),
        *("rstudio", "rgui", "spyder", "matlab", "code", "code - insiders", "vscodium", "cursor", "windsurf"),
        *("zed", "devenv", "idea64", "pycharm64", "webstorm64", "phpstorm64", "rider64", "clion64", "goland64"),
        *("rubymine64", "datagrip64", "studio64", "eclipse", "netbeans64", "mstsc", "msrdc", "teamviewer"),
        *("anydesk", "rustdesk", "vncviewer", "vmware", "vmplayer", "vmconnect", "virtualbox", "virtualboxvm"),
        *("dbeaver", "ssms", "pgadmin4", "mysqlworkbench"),
        *(
            "finder",
            "spotlight",
            "launchpad",
            "shortcuts",
            "script editor",
            "automator",
            "terminal",
            "iterm2",
            "ghostty",
        ),
        *(
            "xcode",
            "intellij idea",
            "pycharm",
            "webstorm",
            "phpstorm",
            "android studio",
            "sublime text",
            "disk utility",
        ),
        *("screen sharing", "windows app", "microsoft remote desktop", "vmware fusion", "prl_client_app", "utm"),
        *("tableplus", "sequel ace", "pgadmin 4"),
    ]
)
_TALK = frozenset(
    [
        *("whatsapp", "whatsapp.root", "telegram", "signal", "discord", "slack", "ms-teams", "teams"),
        *("msteams", "skype", "viber", "messenger", "zoom", "outlook", "olk", "hxoutlook", "hxtsr"),
        *("thunderbird", "mailspring", "mailclient", "betterbird", "wechat", "weixin", "line", "element"),
        *("beeper", "phoneexperiencehost", "yourphone", "instagram"),
        *("messages", "mail", "facetime", "microsoft teams", "microsoft outlook", "zoom.us", "spark", "airmail"),
        *("mimestream", "canary mail", "superhuman"),
    ]
)
_PROTECT = frozenset(
    [
        *("sechealthui", "securityhealthsystray", "useraccountcontrolsettings", "wf", "secpol", "gpedit"),
        *("certmgr", "mrt", "avastui", "avgui", "avgnt", "mbam", "avp", "avpui", "seccenter", "bdagent"),
        *("nortonui", "norton", "mcuicnt", "egui", "netlimiter", "glasswire", "veracrypt"),
        *("little snitch", "lulu", "malwarebytes"),
    ]
)
# Their windows say in the title whose page or program is shown. Of other programs the title is mostly the name of a file.
_SHOW_OTHERS = frozenset(
    [
        *("chrome", "msedge", "firefox", "brave", "opera", "opera_gx", "vivaldi", "arc", "iexplore"),
        *("librewolf", "zen", "chromium", "applicationframehost", "msedgewebview2", "electron"),
        *(
            "safari",
            "google chrome",
            "microsoft edge",
            "brave browser",
            "orion",
            "system settings",
            "system preferences",
        ),
    ]
)
_TALK_TITLE = re.compile(
    r"\b(whatsapp|messenger|telegram|gmail|hotmail|yahoo mail|proton ?mail|inbox|boite de reception|messages?|messaging|"
    r"messagerie|discord|slack|microsoft teams|instagram|google chat|skype|viber)\b|(?:^|- )(?:mail|courrier|outlook)\b|"
    r"البريد|الرسايل"
)
_PROTECT_TITLE = re.compile(
    r"\b(windows security|securite windows|(?:account|security) settings|(?:google|microsoft) account|compte (?:google|microsoft)|"
    r"privacy (?:&|and) security|confidentialite et securite|touch id|filevault|full disk access|acces complet au disque|"
    r"passwords?|mots? de passe)\b|كلمات? المرور"
)

_PROTECTS = re.compile(
    r"\b(firewall|pare-feu|anti-?virus|virus|malware|ransomware|windows security|securite windows|smartscreen|tamper protection|"
    r"real-time protection|protection en temps reel|user account control|controle de compte|bitlocker|device encryption|"
    r"chiffrement|sign-in options|options de connexion|passwords?|passwort|mots? de passe|passkeys?|two-factor|2fa|"
    r"privacy (?:&|and) security|confidentialite et securite|macro security|filevault|gatekeeper|lockdown mode|"
    r"mode isolement|full disk access|acces complet au disque)\b|جدار الحماية|كلمات? المرور|الحماية من الفيروسات"
)
_PAYS = re.compile(
    r"\b(pay|buy|purchase|check ?out|proceed to checkout|place (?:your |the |my )?order|order now|donate|send money|"
    r"transfer (?:money|funds)|withdraw|top up|payer|acheter|commander|passer (?:la |votre )?commande|regler (?:la |ma )?(?:facture|commande)|virement|"
    r"faire un don|envoyer de l'argent)\b|ادفع|الدفع|شراء|اشتر|تحويل الاموال|خلص"
)
_CARD = re.compile(
    r"\b(card ?(?:number|holder|details)|numero de (?:la )?carte|titulaire de la carte|cvv2?|cvc2?|cryptogramme|"
    r"security code|code de securite|iban|expir(?:y|ation)(?: date)?|date d'expiration|mm ?/ ?(?:yy|aa|jj))\b|رقم البطاقة"
)
_SIGNS_IN = re.compile(
    r"\b(sign[ -]?in|log[ -]?in|sign[ -]?up|log ?on|create (?:an |your |my |a new )?account|se connecter|connectez-vous|"
    r"connexion|s'identifier|identifiez-vous|s'inscrire|creer (?:un |mon |votre )?compte|"
    r"(?:continue|continuer) (?:with|avec) (?:google|apple|microsoft|facebook|github|e-?mail))\b|تسجيل الدخول|انشاء حساب"
)


# A file that is a program. A press on it in the Explorer starts it, and so does one where a browser lists what it fetched.
_A_PROGRAM = re.compile(
    r"\.(?:exe|msi|msix|msixbundle|appx|appxbundle|bat|cmd|com|scr|hta|vbs|vbe|wsf|reg|jar|dmg|pkg|mpkg|command|scpt|"
    r"applescript|workflow)\b"
)
# The same in the Explorer or the Finder alone. On a page and in an editor, a name like this is a text to read.
_A_SCRIPT = re.compile(r"\.(?:js|jse|ps1|py|pyw|lnk|url|app|tool|terminal|sh)\b")


def full(box: Toolbox) -> bool:
    """Whether the user gave full access, which opens the programs people write to each other in."""
    return box.settings.current.trust == "full"


def talks(window: Window) -> bool:
    """Whether people write to each other in this window."""
    program = window.app.casefold()
    return program in _TALK or (program in _SHOW_OTHERS and bool(_TALK_TITLE.search(fold(window.title))))


def protects(window: Window) -> bool:
    """Whether this window decides about what protects the computer and its accounts."""
    program = window.app.casefold()
    return program in _PROTECT or (program in _SHOW_OTHERS and bool(_PROTECT_TITLE.search(fold(window.title))))


def weighs(window: Window) -> bool:
    """Whether a change in this window is one that cannot be taken back: a line that runs, or a protection."""
    return window.app.casefold() in _CONSOLES or protects(window)


def of_window(window: Window, full: bool = False) -> str | None:
    """Why this window is not even read, or `None`. `full` is whether the user chose full access."""
    program, title = window.app.casefold(), fold(window.title)
    if program in KEEPS_SECRETS or (program in _SHOW_OTHERS and _PASSWORDS_TITLE.search(title)):
        return SECRETS
    if full:
        return None
    if program in GUARDED or program in _RUN:
        return (
            COMMANDS if program in _RUN else "NEXUS does not operate terminals, password managers or security windows"
        )
    if talks(window):
        return MESSAGES
    return PROTECTION if protects(window) else None


def of_the_front(box: Toolbox) -> str | None:
    """Why the screen is not looked at now: what keeps passwords is in front."""
    if not box.hands.reach:
        return None
    try:
        front = next(iter(box.hands.windows()), None)
    except HandsError:
        return None
    return of_window(front, full=True) if front else None


def of_page(controls: Iterable[Control], full: bool = False) -> str | None:
    """Why nothing is written or pressed in this window as it stands: it asks for a password or for a card."""
    if full:
        return None
    fields = [control for control in controls if control.role in WRITABLE]
    if any(control.password for control in fields):
        return ACCOUNTS
    return MONEY if any(_CARD.search(fold(control.name)) for control in fields) else None


def of_field(control: Control) -> str | None:
    """Why nothing is typed into this field, with any choice: it takes a password or the number of a card."""
    return SECRETS if control.password or _CARD.search(fold(control.name)) else None


def of_control(name: str, full: bool = False) -> str | None:
    """Why this is not pressed, by the name on it."""
    return None if full else final(name)


def final(name: str) -> str | None:
    """What a press on this would do that cannot be taken back, by the name on it."""
    said = fold(name)
    for reason, words in ((MONEY, _PAYS), (ACCOUNTS, _SIGNS_IN), (PROTECTION, _PROTECTS)):
        if words.search(said):
            return reason
    return None


def starts(window: Window, name: str) -> bool:
    """Whether a press on this starts a program from a file, by its name. Where it came from, nobody has looked at."""
    program, said = window.app.casefold(), fold(name)
    if program in {"explorer", "finder"}:
        return bool(_A_PROGRAM.search(said) or _A_SCRIPT.search(said))
    return program in _SHOW_OTHERS and bool(_A_PROGRAM.search(said))


def asks(controls: Iterable[Control]) -> bool:
    """Whether this window asks for a password or a card, or has a button that pays, signs in or changes a protection."""
    seen = list(controls)
    fields = [one for one in seen if one.role in WRITABLE]
    buttons = [one.label for one in seen if one.role in {"button", "splitbutton", "link"}]
    return any(of_field(one) for one in fields) or any(final(name) for name in buttons)
