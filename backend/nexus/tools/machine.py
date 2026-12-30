"""Questions about this computer."""

import asyncio
import contextlib

import psutil

from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.domain.plan import Risk
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox


class ReportParams(Params):
    topic: str = "machine"


class MachineReport(Tool[ReportParams]):
    name = "machine.report"
    risk = Risk.READ_ONLY
    summary = (
        "Read what this computer is and how it does. `topic` is machine, cpu, memory, disk, battery, network, uptime, "
        "slow to find why it is slow, nexus to find why you yourself are slow to answer and whether that is the user's "
        "connection or computer, or system for its version of Windows, processor and graphics card."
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
