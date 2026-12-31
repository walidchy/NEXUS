"""Operating the application in front. Off until the user turns it on in Settings."""

import asyncio
import re
import threading
from collections.abc import Callable
from typing import Any, ClassVar, Literal

from nexus.application.say import say
from nexus.domain.language.control import SHORTCUTS
from nexus.domain.language.text import fold
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hands import Control, HandsError, Window
from nexus.infrastructure.hands.base import CLICKABLE, UNWANTED, WRITABLE, find_control
from nexus.security.policy import Scope
from nexus.security.redaction import holds_secret
from nexus.tools.apps import program_named
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

# A click on one of these sends, spends, deletes or installs. It is confirmed every single time.
FINAL = re.compile(
    r"\b(send|submit|post|publish|share|pay|buy|purchase|order|checkout|donate|transfer|delete|remove|erase|discard|format|uninstall|"
    r"install|allow|accept|agree|confirm|sign|unsubscribe|envoyer|publier|partager|payer|acheter|commander|valider|virement|supprimer|"
    r"effacer|desinstaller|installer|autoriser|accepter|confirmer|signer)\b|ارسال|نشر|حذف|مسح|تثبيت|تاكيد"
)
# What keeps passwords, and the windows in which Windows itself asks for one. Closed with every choice.
KEEPS_SECRETS = frozenset(
    [
        "keepass",
        "keepassxc",
        "1password",
        "bitwarden",
        "lastpass",
        "dashlane",
        "consent",
        "credentialuibroker",
        "lockapp",
        # Of a Mac: its own places for passwords, and the windows in which macOS asks for one.
        *("keychain access", "passwords", "strongbox", "securityagent", "coreauthuiagent", "loginwindow"),
    ]
)
# Applications that hold passwords or decide about security are operated only with full access, and the first not at all.
GUARDED = frozenset(
    [
        *KEEPS_SECRETS,
        "securityhealthhost",
        "regedit",
        "taskmgr",
        "mmc",
        "cmd",
        "powershell",
        "pwsh",
        "windowsterminal",
        "wt",
        "conhost",
        "bash",
        *("terminal", "iterm2", "ghostty", "activity monitor", "disk utility", "directory utility"),
    ]
)


async def do[T](box: Toolbox, work: Callable[[], T]) -> T:
    """Run in one worker thread, and let go as soon as the user takes the mouse, presses Escape or stops NEXUS."""
    unwanted = threading.Event()
    UNWANTED.set(unwanted)
    before = box.hands.pointer()
    await asyncio.sleep(0.35 * box.hands.pace)  # time to see the marked control and to object
    after = box.hands.pointer()
    if abs(after[0] - before[0]) + abs(after[1] - before[1]) > 24 or box.hands.interrupted():
        raise ToolError("You took over, so NEXUS let go.")
    try:
        return await asyncio.to_thread(work)
    except HandsError as error:
        raise ToolError(str(error)) from error
    except asyncio.CancelledError:
        # The thread goes on by itself. It looks at this between two letters.
        unwanted.set()
        raise


def mark(box: Toolbox, control: Control) -> None:
    """The pointer of NEXUS goes to what is about to be used, and a ring comes around it."""
    if box.shell:
        box.shell.point(control.left, control.top, control.width, control.height, box.hands.animates())


class WindowParams(Params):
    window: int
    app: str
    title: str = ""


class _DesktopTool[P: WindowParams](Tool[P]):
    risk = Risk.SENSITIVE
    limit: ClassVar[float] = 30.0

    def scope(self, params: P, box: Toolbox) -> Scope:
        forbidden = None
        if not box.settings.current.desktop_control:
            forbidden = "Operating other applications is off. Turn it on in Settings"
        elif params.app.casefold() in KEEPS_SECRETS:
            forbidden = "NEXUS does not open what keeps passwords"
        elif params.app.casefold() in GUARDED and box.settings.current.trust != "full":
            forbidden = "NEXUS does not operate terminals, password managers or security windows"
        return Scope(
            key=f"app:{params.app.casefold()}",
            label=f"{program_named(params.app, box)} · {params.title}"[:160],
            forbidden=forbidden,
        )

    async def _find(self, box: Toolbox, params: WindowParams, name: str, roles: frozenset[str]) -> Control:
        try:
            controls = await asyncio.to_thread(box.hands.controls, params.window)
            control = find_control(controls, name, roles)
        except HandsError as error:
            raise ToolError(str(error)) from error
        mark(box, control)
        return control


class ClickParams(WindowParams):
    name: str


class DesktopClick(_DesktopTool[ClickParams]):
    name = "desktop.click"
    summary = "Press a button, link or menu entry by its visible name."
    params = ClickParams

    def title(self, params: ClickParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=params.name, app=program_named(params.app, box))

    def risk_of(self, params: ClickParams) -> Risk:
        return Risk.DESTRUCTIVE if FINAL.search(fold(params.name)) else Risk.SENSITIVE

    async def run(self, params: ClickParams, box: Toolbox) -> Outcome:
        control = await self._find(box, params, params.name, CLICKABLE)
        # The name on the screen decides, not the one that was said: "OK" may turn out to be "OK, delete".
        if FINAL.search(fold(control.name)) and self.risk_of(params) is not Risk.DESTRUCTIVE:
            raise ToolError(f"This is “{control.name}”. Ask for it by its full name, so you can confirm it.")

        def press() -> None:
            fresh = find_control(box.hands.controls(params.window), params.name, CLICKABLE)
            box.hands.press(params.window, fresh)

        await do(box, press)
        return Outcome(
            summary=f"Pressed “{control.name}”",
            facts=[Fact(key="fact.clicked", values={"name": control.name})],
            data={"control": control.name},
        )


class TypeParams(WindowParams):
    text: str
    field: str = ""


class DesktopType(_DesktopTool[TypeParams]):
    name = "desktop.type"
    summary = "Type text into the active field, or into a field by its name."
    params = TypeParams

    def title(self, params: TypeParams, box: Toolbox, language: Language) -> str:
        shown = params.text if len(params.text) < 60 else params.text[:57] + "…"
        return say(self.name, language, text=shown, app=program_named(params.app, box))

    async def run(self, params: TypeParams, box: Toolbox) -> Outcome:
        if holds_secret(params.text):
            raise ToolError("This looks like a password or a key. Type it yourself.")
        control = await self._find(box, params, params.field, WRITABLE) if params.field else None

        def write() -> None:
            controls = box.hands.controls(params.window)
            field = find_control(controls, params.field, WRITABLE) if params.field else None
            if (field and field.password) or (field is None and any(item.password for item in controls)):
                raise HandsError("There is a password field here. NEXUS does not type on this page.")
            box.hands.write(params.window, params.text, field)

        await do(box, write)
        return Outcome(
            summary=f"Typed {len(params.text)} characters",
            facts=[Fact(key="fact.typed")],
            data={"field": control.name if control else ""},
        )


class PressParams(WindowParams):
    keys: str


class DesktopPress(_DesktopTool[PressParams]):
    name = "desktop.press"
    summary = "Send one key or shortcut from a fixed list."
    params = PressParams

    def title(self, params: PressParams, box: Toolbox, language: Language) -> str:
        return say(
            self.name, language, keys=params.keys.replace("+", " + ").title(), app=program_named(params.app, box)
        )

    async def run(self, params: PressParams, box: Toolbox) -> Outcome:
        if params.keys not in SHORTCUTS:
            raise ToolError("This shortcut is not on the list of allowed ones.")
        await do(box, lambda: box.hands.keys(params.window, params.keys))
        return Outcome(summary=f"Pressed {params.keys}", facts=[Fact(key="fact.typed")])


class ScrollParams(WindowParams):
    amount: int


class DesktopScroll(_DesktopTool[ScrollParams]):
    name = "desktop.scroll"
    risk = Risk.LOW
    summary = "Scroll the window in front."
    params = ScrollParams

    def title(self, params: ScrollParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, app=program_named(params.app, box))

    async def run(self, params: ScrollParams, box: Toolbox) -> Outcome:
        await do(box, lambda: box.hands.scroll(params.window, max(-10, min(10, params.amount))))
        return Outcome(summary="Scrolled")


class MotionParams(WindowParams):
    motion: Literal["focus", "minimise", "maximise"]


class DesktopWindow(_DesktopTool[MotionParams]):
    name = "desktop.window"
    risk = Risk.LOW
    summary = "Bring a window to the front, minimise it or maximise it."
    params = MotionParams

    def title(self, params: MotionParams, box: Toolbox, language: Language) -> str:
        return say(f"desktop.{params.motion}", language, app=program_named(params.app, box))

    async def run(self, params: MotionParams, box: Toolbox) -> Outcome:
        await do(box, lambda: box.hands.show(params.window, params.motion))
        return Outcome(
            summary=f"{params.app}: {params.motion}",
            facts=[Fact(key="fact.opened", values={"name": params.app})] if params.motion == "focus" else [],
        )


class CloseWindowParams(WindowParams):
    tab: bool = False


class DesktopClose(_DesktopTool[CloseWindowParams]):
    name = "desktop.close"
    summary = (
        "Close a window the way its own button does, or only the tab in front. The application may still ask to save."
    )
    params = CloseWindowParams

    def title(self, params: CloseWindowParams, box: Toolbox, language: Language) -> str:
        return say("desktop.close_tab" if params.tab else self.name, language, app=program_named(params.app, box))

    async def run(self, params: CloseWindowParams, box: Toolbox) -> Outcome:
        if params.tab:
            await do(box, lambda: box.hands.keys(params.window, "ctrl+w"))
            return Outcome(summary=f"Closed the tab in front in {params.app}")
        await do(box, lambda: box.hands.close(params.window))
        return Outcome(summary=f"Asked {params.app} to close")

    async def verify(self, params: CloseWindowParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        await asyncio.sleep(0.6)
        left: list[Window] = await asyncio.to_thread(box.hands.windows)
        # Another tab gives the window another title.
        gone = all(window.id != params.window or (params.tab and window.title != params.title) for window in left)
        what = "The tab" if params.tab else "The window"
        return [
            Evidence(ok=True, label=f"{what} is closed" if gone else "The application is asking you something first")
        ]


class DesktopRead(_DesktopTool[WindowParams]):
    name = "desktop.read"
    risk = Risk.READ_ONLY
    summary = "List the buttons, fields and text of the window in front."
    params = WindowParams

    def title(self, params: WindowParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, app=program_named(params.app, box))

    async def run(self, params: WindowParams, box: Toolbox) -> Outcome:
        try:
            controls = await asyncio.to_thread(box.hands.controls, params.window)
        except HandsError as error:
            raise ToolError(str(error)) from error
        named = [control for control in controls if control.name.strip() and not control.password]
        usable = [control.name for control in named if control.role in CLICKABLE][:40]
        text = [control.name for control in named if control.role == "text"][:60]
        fact = Fact(
            key="fact.screen",
            values={"app": params.app, "count": len(usable), "names": ", ".join(usable[:5])},
        )
        return Outcome(
            summary=f"{len(named)} named controls",
            facts=[fact],
            data={"title": params.title, "usable": usable, "text": text},
        )


TOOLS: tuple[Tool[Any], ...] = (
    DesktopRead(),
    DesktopClick(),
    DesktopType(),
    DesktopPress(),
    DesktopScroll(),
    DesktopWindow(),
    DesktopClose(),
)
