"""From goals to a graph of steps. The planner knows what depends on what; it runs nothing."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nexus.domain.clock import new_id, stamp
from nexus.domain.language import control
from nexus.domain.language.known import ROLES, SITES, Site, program_of, site
from nexus.domain.language.request import wants_a_document
from nexus.domain.language.types import Goal, Kind, Language, Target, Unclear, Verb
from nexus.domain.plan import SATISFIED, Origin, Plan, Risk, Step, order
from nexus.infrastructure.detect import Project
from nexus.infrastructure.hands import HandsError
from nexus.infrastructure.hands.base import CLICKABLE, WRITABLE, Window, find_control
from nexus.security.commands import Rating, rate_file
from nexus.security.places import Forbidden
from nexus.security.policy import Policy, Scope, fingerprint
from nexus.tools.apps import to_look_at
from nexus.tools.base import Params, Registry, Tool, Toolbox, ToolError
from nexus.tools.pages import is_browser, site_of
from nexus.tools.playing import found_on

# Why a step that would otherwise just run is shown first. Both are said to the user as they are.
AFTER_OUTSIDE = "NEXUS read text from outside in this task, so it shows every change first"
AFTER_EARLIER = "This conversation quotes text from outside, so NEXUS shows a command before it runs it"
AFTER_BOTH = "NEXUS has read your own data and text from outside in this task, so it asks before anything leaves"
AFTER_ELSEWHERE = "NEXUS has read your own data elsewhere in this task, so it asks before it puts something in a window"


@dataclass
class _Draft:
    tool: str
    params: dict[str, Any]
    needs: list["_Draft"] = field(default_factory=list)


class Planner:
    def __init__(self, registry: Registry, policy: Policy, box: Toolbox) -> None:
        self._registry, self._policy, self._box = registry, policy, box
        self.disabled: set[str] = set()

    def plan(
        self,
        request: str,
        conversation: str,
        language: Language,
        goals: list[Goal],
        unclear: list[Unclear],
        origin: Origin,
        approved: frozenset[str] = frozenset(),
    ) -> Plan:
        drafts: list[_Draft] = []
        problems = list(unclear)
        for goal in goals:
            try:
                drafts += self._expand(goal)
            except ToolError as error:
                problems.append(Unclear(source=goal.source or str(error), reason="impossible", detail=str(error)))
        plan = Plan(
            id=new_id("plan"),
            conversation=conversation,
            request=request,
            language=language,
            origin=origin,
            unclear=problems,
            created_at=stamp(),
        )
        merged = self._merge(drafts)
        names = {id(draft): f"s{number}" for number, draft in enumerate(merged, start=1)}
        for draft in merged:
            step = self.step(
                plan,
                names[id(draft)],
                draft.tool,
                draft.params,
                [names[id(need)] for need in draft.needs],
                approved,
            )
            plan.steps.append(step)
        plan.steps = order(plan.steps)
        return plan

    def step(
        self,
        plan: Plan,
        id: str,
        tool: str,
        params: dict[str, Any],
        needs: list[str],
        approved: frozenset[str] = frozenset(),
        read: frozenset[str] = frozenset(),
    ) -> Step:
        """A step with its scope, its risk and the decision that applies to it.

        `read` is what the task has taken in so far: "outside" for text written by strangers, "private"
        for the user's own data, "earlier" for an answer given before in this conversation that quotes
        text from outside, "elsewhere" for the user's own data from another place than the window the task
        works in. It never widens what a step may do. It only makes some steps wait.
        """
        found = self._registry.get(tool)
        valid = self._registry.validate(tool, params)
        clean = valid.model_dump(mode="json")
        scope = found.scope(valid, self._box)
        risk = found.risk_of(valid)
        if found.free and (script := self._written_here(plan, valid)):
            # `python clean.py` says nothing of what clean.py does, and this task wrote it a moment ago.
            if script.risk is Risk.PROHIBITED:
                never = f"NEXUS never runs this: {script.why}"
                scope = scope.model_copy(update={"forbidden": scope.forbidden or never})
            elif script.risk is Risk.DESTRUCTIVE and risk is not Risk.DESTRUCTIVE:
                risk = script.risk
                scope = scope.model_copy(update={"label": f"{scope.label} — {script.why}"})
        caution = None
        changes = found.free or found.lasting or risk in {Risk.SENSITIVE, Risk.DESTRUCTIVE}
        if found.window:
            # The hands in a window have read the window, and with it whatever anybody wrote there. Asking before each
            # field and each button for that reason made full access ask as often as no access. What they may not do
            # without a yes is carry the user's files, mail or another program's text into it: a window may be a page.
            if "elsewhere" in read and changes and found.carries(valid):
                caution = AFTER_ELSEWHERE
        elif "outside" in read and changes and not self._wanted(plan, found, valid, scope):
            # A page can ask for a file to be written as easily as for a command to be run, or for something to
            # be remembered, which every later task would then be told.
            caution = AFTER_OUTSIDE
        elif "earlier" in read and (found.free or found.lasting):
            caution = AFTER_EARLIER
        elif {"outside", "private"} <= read and found.sends:
            caution = AFTER_BOTH
        decision = self._policy.decide(
            tool,
            risk,
            scope,
            plan.origin,
            enabled=tool not in self.disabled,
            approved_ahead=fingerprint(tool, clean, scope.key) in approved,
            # After a page was read, what a model wants to open may be what the page wants to be opened.
            instant=found.instant and not (plan.origin.by == "model" and "outside" in read),
            asked_for=plan.origin.channel in {"typed", "voice"} and found.asked_for(valid, plan.request),
            caution=caution,
        )
        # A model takes a task apart into many steps. One yes can be for all of its changes in one place.
        spreads = bool(
            decision.kind == "ask"
            and plan.origin.by == "model"
            and risk is not Risk.DESTRUCTIVE
            and scope.within
            and not scope.outside
        )
        return Step(
            id=id,
            tool=tool,
            params=clean,
            title=found.title(valid, self._box, plan.language),
            needs=needs,
            risk=risk,
            scope=scope.key,
            scope_label=scope.label,
            fingerprint=fingerprint(tool, clean, scope.key, plan.id, id),
            decision=decision.kind,
            reason=decision.reason,
            rememberable=decision.rememberable,
            careful=caution is not None,
            spreads=found.spreads if spreads else "",
            within=scope.within if spreads and found.spreads else "",
        )

    def _wanted(self, plan: Plan, tool: Tool[Any], params: Params, scope: Scope) -> bool:
        """“Look it up and write it in a Word file”: the user asked for a new document, and this is one. No page has to
        have asked for it."""
        if scope.forbidden or scope.outside or not wants_a_document(plan.request):
            return False
        return tool.adds(params, self._box)

    @staticmethod
    def _written_here(plan: Plan, params: Params) -> Rating | None:
        """The most that a script this task wrote can cost, when the line about to run names it."""
        line = " ".join(value for value in params.model_dump().values() if isinstance(value, str))
        written = {
            Path(step.data["path"])
            for step in plan.steps
            if step.tool == "files.write" and step.state in SATISFIED and step.data.get("path")
        }
        costs = [found for path in written if path.name in line and (found := rate_file(path))]
        return max(costs, key=lambda cost: list(Risk).index(cost.risk), default=None)

    def brings(self, step: Step) -> frozenset[str]:
        """Whose words a step read: the user's own ("private"), those of strangers ("outside"), or both."""
        return self._registry.get(step.tool).brings | ({"outside"} if step.data.get("foreign") else frozenset())

    def quotes_strangers(self, plan: Plan) -> bool:
        """Whether what was found holds words that others wrote, so that the answer may repeat them."""
        return any(step.state in SATISFIED and "outside" in self._registry.get(step.tool).brings for step in plan.steps)

    @staticmethod
    def _merge(drafts: list[_Draft]) -> list[_Draft]:
        """The same step asked twice runs once. Starting a service already includes checking it."""
        kept: dict[tuple[str, str], _Draft] = {}
        replaced: dict[int, _Draft] = {}
        for draft in drafts:
            key = (draft.tool, repr(sorted(draft.params.items())))
            same = kept.get(key)
            if same:
                same.needs += [need for need in draft.needs if need not in same.needs]
                replaced[id(draft)] = same
            else:
                kept[key] = draft
        started = {draft.params["service"]: draft for draft in kept.values() if draft.tool == "service.start"}
        for key, draft in list(kept.items()):
            if draft.tool == "service.check" and draft.params["service"] in started:
                replaced[id(draft)] = started[draft.params["service"]]
                del kept[key]
        result = list(kept.values())
        for draft in result:
            needs = [replaced.get(id(need), need) for need in draft.needs]
            draft.needs = [need for index, need in enumerate(needs) if need is not draft and need not in needs[:index]]
        return result

    # -- goals --------------------------------------------------------------------------------

    def _expand(self, goal: Goal) -> list[_Draft]:
        target = goal.target
        match goal.verb:
            case Verb.PREPARE if target:
                return self._prepare(self._project(target.id), editor=True)
            case Verb.CHECK | Verb.START | Verb.STOP | Verb.RESTART if target:
                return self._lifecycle(goal.verb, target.kind, target.id, goal)
            case Verb.OPEN if target:
                return self._open(target.kind, target.id, target.label, goal.using)
            case Verb.REPORT if target:
                if target.kind is Kind.PORT:
                    return [_Draft("machine.port", {"port": int(target.id)})]
                if target.id in {"time", "date"}:
                    return [_Draft("time.now", {"about": target.id})]
                return [_Draft("machine.report", {"topic": target.id})]
            case Verb.FIND if target and target.kind is Kind.PROJECT:
                return (
                    [_Draft("project.open", {"project": target.id})]
                    if target.id
                    else [_Draft("files.find", {"text": goal.text or target.label})]
                )
            case Verb.FIND if goal.text:
                return [_Draft("files.find", {"text": goal.text})]
            case Verb.SEARCH:
                return self._search(goal)
            case Verb.PLAY:
                return self._play(goal)
            case Verb.VOLUME if goal.text:
                return [_Draft("system.volume", {"action": goal.text, "amount": goal.minutes or 0})]
            case Verb.MEDIA if goal.text:
                return [_Draft("system.media", {"action": goal.text})]
            case Verb.POWER if goal.text:
                wait = f"{goal.minutes:.0f}" if goal.minutes else ""
                return [_Draft("computer.do", {"action": goal.text, "value": wait})]
            case Verb.SWITCH if goal.text:
                return [_Draft("computer.do", {"action": goal.text, "value": goal.destination or ""})]
            case Verb.REMEMBER if goal.text:
                return [_Draft("memory.remember", {"text": goal.text})]
            case Verb.FORGET if goal.text:
                return [_Draft("memory.forget", {"text": goal.text})]
            case Verb.REMIND if goal.before:
                ahead = {"before": goal.before, "minutes": goal.minutes, "day": goal.destination or ""}
                return [_Draft("reminder.set", {**ahead, "message": goal.text or goal.before})]
            case Verb.REMIND if goal.destination:
                day, _, at = goal.destination.partition("T")
                return [_Draft("reminder.set", {"day": day, "at": at, "message": goal.text or goal.source})]
            case Verb.REMIND if goal.minutes:
                return [_Draft("reminder.set", {"minutes": goal.minutes, "message": goal.text or goal.source})]
            case Verb.CREATE if goal.text:
                if target:
                    return [_Draft("files.folder", {"name": goal.text, "place": target.id})]
                return [_Draft("files.note", {"text": goal.text})]
            case Verb.MOVE if target and goal.destination:
                return [_Draft("files.move", {"path": target.id, "destination": goal.destination})]
            case Verb.DELETE if target:
                return [_Draft("files.trash", {"path": target.id})]
            case Verb.SEND if target:
                return [_Draft("phone.send", {"path": target.id})]
            case Verb.ORGANISE if target:
                return [_Draft("files.organise", {"path": target.id})]
            case Verb.EXPLAIN:
                source = "screen" if goal.text == "screen" else "logs"
                return [_Draft("error.explain", {"source": source, "project": goal.project})]
            case Verb.LOOK:
                return [_Draft("screen.read", {})]
            case Verb.MAIL if goal.text == "read":
                return [
                    _Draft("mail.read", {"number": number}) for number in self._box.day.numbers_of(goal.destination)
                ]
            case Verb.MAIL:
                return [_Draft("mail.look", {"what": goal.text or "new", "who": goal.destination or ""})]
            case Verb.UNREMIND:
                return [_Draft("reminder.remove", {"which": goal.text or ""})]
            case Verb.AGENDA if goal.text == "reminders":
                return [_Draft("reminder.list", {})]
            case Verb.AGENDA:
                return [_Draft("calendar.look", {"day": goal.text or "today"})]
            case Verb.WEATHER:
                return [_Draft("weather.look", {"place": goal.text or "", "day": goal.destination or "today"})]
            case Verb.CONTROL if goal.text:
                return self._control(goal)
            case Verb.OPEN if goal.text and not target:
                raise ToolError(f"I could not find “{goal.text}”.")
        raise ToolError(f"I cannot do that yet: “{goal.source}”.")

    def _search(self, goal: Goal) -> list[_Draft]:
        """On one website if it has a search box, otherwise on the web."""
        where = site(goal.target.id) if goal.target and goal.target.kind is Kind.SITE else None
        words, using = (goal.text or "").strip(), self._browser(goal.using)
        if goal.destination == "here":
            where, in_it, field = self._search_in_front(words)
            if field:
                return field
            using = using or in_it
        if not words:
            address, label = (where.address, where.name) if where else ("https://www.google.com/", "Google")
        else:
            address, label = found_on(where, words, self._box), f"{where.name}: {words}" if where else words
        return [_Draft("web.open", {"address": address, "label": label[:80], **using})]

    def _in_front(self, role: str) -> str:
        """“Close the browser”: the first one the user would find, by its name."""
        try:
            windows = self._box.hands.windows()
        except HandsError:
            windows = []
        known = (program_of(f"{window.app}.exe".casefold(), "", window.app) for window in windows)
        if found := next((one for one in known if one and one.role == role), None):
            return found.name
        raise ToolError(f"No {role} is open.")

    def _search_in_front(self, words: str) -> tuple[Site | None, dict[str, str], list[_Draft]]:
        """Whose search is meant by “the search bar”: that of the website or the program that the user is looking at, and in
        that browser. Where nothing is known of it, the words are typed into the field, if NEXUS may use other programs."""
        try:
            window = self._box.hands.target()
        except HandsError:
            return None, {}, []
        known = program_of(f"{window.app}.exe".casefold(), "", window.app)
        if is_browser(window):
            here = (app for app in self._box.applications if program_of(app.file, app.package, app.name) == known)
            app = next(here, None)
            return site_of(window.title), {"browser": app.id} if app else {}, []
        if where := next((one for one in SITES if known and known.search and one.name == known.name), None):
            return where, {}, []
        if not self._box.settings.current.desktop_control:
            return None, {}, []
        params = {"window": window.id, "app": window.app, "title": window.title, "text": words, "field": "search"}
        return None, {}, [_Draft("desktop.type", params)]

    def _play(self, goal: Goal) -> list[_Draft]:
        """Music or a video, on the site named or on YouTube by default."""
        where = site(goal.target.id) if goal.target and goal.target.kind is Kind.SITE else site("youtube")
        assert where is not None
        words, using = (goal.text or "").strip(), self._browser(goal.using)
        if not words:
            return [_Draft("web.open", {"address": where.address, "label": where.name, **using})]
        return [_Draft("media.play", {"what": words, "on": where.id, **using})]

    def _browser(self, wanted: Target | None) -> dict[str, str]:
        """The browser a page is to be opened in, when one was named."""
        app = next((app for app in self._box.applications if wanted and app.id == wanted.id), None)
        known = program_of(app.file, app.package, app.name) if app else None
        return {"browser": app.id} if app and known and known.role == "browser" else {}

    def _project(self, id: str) -> Project:
        project = self._box.projects.get(id)
        if project is None:
            raise ToolError("This project is not registered any more.")
        return project

    def _prepare(self, project: Project, editor: bool) -> list[_Draft]:
        """Services first, then the backend, then the frontend, its page and the editor."""
        services = [_Draft("service.start", {"service": need.service, "project": project.id}) for need in project.needs]
        drafts: list[_Draft] = list(services)
        backend = frontend = None
        if project.task("backend"):
            backend = _Draft("task.start", {"project": project.id, "role": "backend"}, list(services))
            drafts.append(backend)
        if project.task("frontend"):
            frontend = _Draft(
                "task.start",
                {"project": project.id, "role": "frontend"},
                [backend] if backend else list(services),
            )
            drafts.append(frontend)
            drafts.append(self._page(project, frontend))
        if editor:
            drafts.append(_Draft("project.open", {"project": project.id}))
        return drafts

    @staticmethod
    def _page(project: Project, after: _Draft | None) -> _Draft:
        task = project.task("frontend") or project.task("backend")
        port = task.port if task else None
        if port is None:
            raise ToolError(f"NEXUS does not know the address of {project.name}.")
        return _Draft(
            "web.open",
            {"address": f"http://localhost:{port}/", "label": project.name},
            [after] if after else [],
        )

    def _lifecycle(self, verb: Verb, kind: Kind, id: str, goal: Goal) -> list[_Draft]:
        names = {Verb.CHECK: "check", Verb.START: "start", Verb.STOP: "stop"}
        if kind is Kind.EVERYTHING:
            return [_Draft("task.stop_all", {})]
        if kind is Kind.SERVICE:
            params = {"service": id, "project": goal.project}
            if verb is Verb.RESTART:
                stop = _Draft("service.stop", params)
                return [stop, _Draft("service.start", params, [stop])]
            return [_Draft(f"service.{names[verb]}", params)]
        if kind is Kind.TASK:
            project_id, role = id.split(":", 1)
            return self._part(verb, self._project(project_id), role)
        if kind is Kind.PROJECT:
            project = self._project(id)
            if verb is Verb.CHECK:
                return [_Draft("project.status", {"project": id})]
            if verb is Verb.START:
                return self._prepare(project, editor=False)
            roles = [task.role for task in project.tasks if task.role in {"frontend", "backend", "worker"}]
            stops = [_Draft("task.stop", {"project": id, "role": role}) for role in reversed(roles)]
            if verb is Verb.STOP:
                return stops
            starts = [draft for draft in self._prepare(project, editor=False) if draft.tool != "web.open"]
            for draft in starts:
                draft.needs += stops
            return [*stops, *starts]
        if kind is Kind.PROCESS:
            if verb is Verb.CHECK:
                return [_Draft("process.check", {"name": id})]
            if id in ROLES:
                id = self._in_front(id)
            # Where NEXUS reaches no windows, a program can only be ended, and that is asked first.
            by_force = goal.text == "force" or not self._box.hands.reach
            return [_Draft("app.close", {"app": id, "force": by_force})]
        if kind is Kind.SITE and verb is Verb.STOP and goal.target:
            return [_Draft("app.close", {"app": goal.target.label, "force": False})]
        raise ToolError(f"I cannot do that yet: “{goal.source}”.")

    def _part(self, verb: Verb, project: Project, role: str) -> list[_Draft]:
        if role == "database":
            databases = [need for need in project.needs if need.service in {"postgresql", "mysql", "mongodb"}]
            if not databases:
                raise ToolError(f"{project.name} does not say which database it uses.")
            tool = {Verb.CHECK: "check", Verb.START: "start", Verb.STOP: "stop"}.get(verb, "start")
            return [_Draft(f"service.{tool}", {"service": need.service, "project": project.id}) for need in databases]
        if project.task(role) is None:
            raise ToolError(f"{project.name} has no {role} that NEXUS knows how to start.")
        params = {"project": project.id, "role": role}
        if verb is Verb.CHECK:
            return [_Draft("task.check", params)]
        if role == "tests":
            return [_Draft("task.test", params)]
        if verb is Verb.STOP:
            return [_Draft("task.stop", params)]
        services = (
            [_Draft("service.start", {"service": need.service, "project": project.id}) for need in project.needs]
            if role != "frontend"
            else []
        )
        start = _Draft("task.start", params, list(services))
        if verb is Verb.RESTART:
            stop = _Draft("task.stop", params)
            start.needs.append(stop)
            return [stop, *services, start]
        return [*services, start]

    def _open(self, kind: Kind, id: str, label: str, using: Target | None = None) -> list[_Draft]:
        match kind:
            case Kind.PROJECT:
                editor = self._editor(using)
                return [_Draft("project.open", {"project": id, "editor": editor} if editor else {"project": id})]
            case Kind.APP:
                return [_Draft("app.open", {"app": id})]
            case Kind.ADDRESS:
                return [_Draft("web.open", {"address": id, "label": label, **self._browser(using)})]
            case Kind.PATH:
                return [_Draft("files.open" if self._to_look_at(id) else "folder.open", {"path": id})]
            case Kind.SITE:
                where = site(id)
                address, name = (where.address, where.name) if where else (f"https://{id}", label)
                return [_Draft("web.open", {"address": address, "label": name, **self._browser(using)})]
            case Kind.TASK:
                project_id, role = id.split(":", 1)
                project = self._project(project_id)
                start = self._part(Verb.START, project, role)
                return [*start, self._page(project, start[-1])]
        raise ToolError(f"I cannot open {label}.")

    def _to_look_at(self, said: str) -> bool:
        """Whether this is a file that opens in its own program. Of any other file the folder is shown."""
        try:
            return to_look_at(self._box.places.locate(said))
        except Forbidden:
            return False

    def _editor(self, wanted: Target | None) -> str:
        """The editor a project is to be opened in, by the name its own command has. Empty for the usual one."""
        app = next((app for app in self._box.applications if wanted and app.id == wanted.id), None)
        known = program_of(app.file, app.package, app.name) if app else None
        return known.id if known and known.role == "editor" else ""

    def has_to_be_looked_for(self, goals: list[Goal]) -> bool:
        """Whether something is to be pressed or written in that the window in front does not call by this name.

        “Press Save” is done at once. “Press the green card” and “click the second video” are said by somebody who sees
        them. The rules said that there was no such thing, or took the one whose name came nearest.
        """
        # What the second of several is about may only come up after the first.
        first = next((goal for goal in goals if goal.verb is Verb.CONTROL or goal.destination == "here"), None)
        if first is None:
            return False
        order = control.read(first.text or "")
        try:
            draft = (self._control(first) if first.verb is Verb.CONTROL else self._search(first))[0]
        except ToolError:
            # “Go back to the first one”: no window has that name.
            return order is not None and order.motion == "focus"
        window = draft.params.get("window", 0)
        match draft.tool:
            case "desktop.click":
                return not self._is_there(window, draft.params["name"], CLICKABLE)
            case "desktop.type" if order and order.or_into:
                return not draft.params["field"]
            case "desktop.type" if draft.params["field"]:
                return not self._is_there(window, draft.params["field"], WRITABLE)
        return False

    def _is_there(self, window: int, name: str, roles: frozenset[str]) -> bool:
        try:
            find_control(self._box.hands.controls(window), name, roles)
        except HandsError:
            return False
        return True

    def _window_of(self, said: str) -> Window:
        """The window of a program, whatever people call it."""
        meant = control.program(said)
        for window in self._box.hands.windows():
            if meant and program_of(f"{window.app}.exe".casefold(), "", window.app) == meant:
                return window
        return self._box.hands.target(said)

    def _control(self, goal: Goal) -> list[_Draft]:
        order = control.read(goal.text or "")
        if order is None:
            raise ToolError(f"I cannot do that yet: “{goal.source}”.")
        name = order.text
        try:
            window = (
                self._window_of(order.app)
                if order.app
                else self._box.hands.target(name if order.motion == "focus" else "")
            )
            # “Press 7 in Calculator” is about that program, unless a button in front is called so.
            named = control.in_a_program(name) if order.motion == "click" else None
            if named and not self._is_there(window.id, name, CLICKABLE):
                name, window = named[0], self._window_of(named[1])
        except HandsError as error:
            raise ToolError(str(error)) from error
        params: dict[str, Any] = {"window": window.id, "app": window.app, "title": window.title}
        match order.motion:
            case "click":
                return [_Draft("desktop.click", {**params, "name": name})]
            case "type":
                text, field = order.text, order.field
                if order.or_into and self._is_there(window.id, order.or_into[1], WRITABLE):
                    text, field = order.or_into
                return [_Draft("desktop.type", {**params, "text": text, "field": field})]
            case "press":
                return [_Draft("desktop.press", {**params, "keys": order.text})]
            case "scroll":
                return [_Draft("desktop.scroll", {**params, "amount": order.amount})]
            case "read":
                return [_Draft("desktop.read", params)]
            case "close":
                # “Close this” over a browser is about the page that is seen, and not about all the others behind it.
                tab = order.text == "tab" or (order.text == "this" and is_browser(window))
                return [_Draft("desktop.close", {**params, "tab": True} if tab else params)]
            case _:
                return [_Draft("desktop.window", {**params, "motion": order.motion})]
