"""Questions about this computer, and closing a program."""

import asyncio
import contextlib

import psutil

from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

# Ending these takes the session or the whole system down with them.
PROTECTED = frozenset(
    [
        "system",
        "registry",
        "smss",
        "csrss",
        "wininit",
        "winlogon",
        "services",
        "lsass",
        "svchost",
        "dwm",
        "explorer",
        "fontdrvhost",
        "sihost",
        "init",
        "systemd",
        "kthreadd",
        "launchd",
        "kernel_task",
        "windowserver",
        "loginwindow",
        "gnome-shell",
        "xorg",
        "xwayland",
        "dbus-daemon",
        "nexus",
        "nexus-core",
        "msmpeng",
    ]
)


class ReportParams(Params):
    topic: str = "machine"


class MachineReport(Tool[ReportParams]):
    name = "machine.report"
    risk = Risk.READ_ONLY
    summary = (
        "Read what this computer is and how it does. `topic` is machine, cpu, memory, disk, battery, network, uptime, "
        "slow to find why it is slow, or system for its version of Windows, processor and graphics card."
    )
    params = ReportParams
    offered = True

    def title(self, params: ReportParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: ReportParams, box: Toolbox) -> Scope:
        return Scope(key="machine", label="This computer")

    async def run(self, params: ReportParams, box: Toolbox) -> Outcome:
        reading = await box.monitor.diagnose(params.topic)
        return Outcome(
            summary=reading["summary"],
            facts=[Fact(**fact) for fact in reading["facts"]],
            data=reading,
        )


class PortParams(Params):
    port: int


class PortOwner(Tool[PortParams]):
    name = "machine.port"
    risk = Risk.READ_ONLY
    summary = "Find the program that listens on a port."
    params = PortParams

    def title(self, params: PortParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, port=params.port)

    def scope(self, params: PortParams, box: Toolbox) -> Scope:
        return Scope(key=f"port:{params.port}", label=f"Port {params.port}")

    async def run(self, params: PortParams, box: Toolbox) -> Outcome:
        ports = await asyncio.to_thread(box.monitor.machine.ports)
        owner = next((row for row in ports if row.port == params.port), None)
        if owner is None:
            return Outcome(
                summary=f"Nothing listens on port {params.port}",
                facts=[Fact(key="fact.port_free", values={"port": params.port})],
            )
        run = next(
            (run for run in box.supervisor.runs if run.alive and params.port in run.listening()),
            None,
        )
        name = run.label if run else owner.process or "another user's program"
        fact = Fact(key="fact.port", values={"port": params.port, "name": name, "pid": owner.pid or "?"})
        return Outcome(summary=f"{name} listens on port {params.port}", facts=[fact], data=owner.model_dump())


class ProcessParams(Params):
    name: str
    pid: int | None = None
    # A process id can be reused. Together with the start time it names one program for good.
    started_at: float | None = None


class ProcessCheck(Tool[ProcessParams]):
    name = "process.check"
    risk = Risk.READ_ONLY
    summary = "Say whether a program is running, and how much memory it uses."
    params = ProcessParams
    limit = 10.0

    def title(self, params: ProcessParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=params.name)

    def scope(self, params: ProcessParams, box: Toolbox) -> Scope:
        return Scope(key="machine", label="This computer")

    async def run(self, params: ProcessParams, box: Toolbox) -> Outcome:
        found = await asyncio.to_thread(box.monitor.machine.find, params.name)
        if not found:
            return Outcome(
                summary=f"{params.name} is not running",
                facts=[Fact(key="fact.program_off", values={"name": params.name})],
            )
        used = 0
        for process in found:
            with contextlib.suppress(psutil.Error):
                used += process.memory_info().rss
        values: dict[str, str | int | float] = {"name": params.name, "used": round(used / 1e6)}
        return Outcome(
            summary=f"{params.name} is running, {values['used']} MB",
            facts=[Fact(key="fact.program_on", values=values)],
            data={"pids": [process.pid for process in found]},
        )


class ProcessStop(Tool[ProcessParams]):
    name = "process.stop"
    risk = Risk.DESTRUCTIVE
    summary = "Close a running program by its name, like notepad or chrome. Unsaved work in it may be lost."
    params = ProcessParams
    limit = 20.0
    offered = True

    def title(self, params: ProcessParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=params.name)

    def scope(self, params: ProcessParams, box: Toolbox) -> Scope:
        blocked = params.name.casefold().removesuffix(".exe") in PROTECTED
        label = f"{params.name} (process {params.pid})" if params.pid else f"Every {params.name} process of yours"
        return Scope(
            key=f"process:{params.name}:{params.pid or '*'}",
            label=label,
            forbidden="The system needs this program" if blocked else None,
        )

    def _targets(self, params: ProcessParams, box: Toolbox) -> list[psutil.Process]:
        if params.pid is None:
            return box.monitor.machine.find(params.name)
        with contextlib.suppress(psutil.Error):
            process = psutil.Process(params.pid)
            if params.started_at is None or abs(process.create_time() - params.started_at) < 1:
                return [process]
        return []

    async def run(self, params: ProcessParams, box: Toolbox) -> Outcome:
        found = await asyncio.to_thread(self._targets, params, box)
        if not found:
            raise ToolError(f"{params.name} is not running.")
        if any((process.name() or "").casefold().removesuffix(".exe") in PROTECTED for process in found):
            raise ToolError("The system needs this program.")
        refused = 0
        for process in found:
            try:
                process.terminate()
            except psutil.AccessDenied:
                refused += 1
            except psutil.NoSuchProcess:
                continue
        if refused == len(found):
            raise ToolError(f"The system does not let you close {params.name}.")
        _, left = await asyncio.to_thread(psutil.wait_procs, found, 8)
        for process in left:
            with contextlib.suppress(psutil.Error):
                process.kill()
        return Outcome(
            summary=f"Closed {params.name}",
            facts=[Fact(key="fact.stopped", values={"name": params.name})],
            data={"pids": [process.pid for process in found]},
        )

    async def verify(self, params: ProcessParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        await asyncio.sleep(0.3)
        left = [pid for pid in outcome.data["pids"] if psutil.pid_exists(pid) and _living(pid)]
        return [
            Evidence(
                ok=not left,
                label=f"{params.name} has ended" if not left else f"{len(left)} processes are still there",
            )
        ]


def _living(pid: int) -> bool:
    try:
        return bool(psutil.Process(pid).status() != psutil.STATUS_ZOMBIE)
    except psutil.Error:
        return False
