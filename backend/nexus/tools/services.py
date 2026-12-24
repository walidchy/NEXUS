"""Databases and engines that projects rely on."""

import shutil
from pathlib import Path
from typing import Literal

from nexus.application.say import say
from nexus.domain.language.lexicon import SERVICE_LABELS
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hosts import HostError
from nexus.infrastructure.probes import PORTS, probe_service, wait_for
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

ServiceName = Literal["postgresql", "mysql", "redis", "mongodb", "docker", "ollama"]


class ServiceParams(Params):
    service: ServiceName
    project: str | None = None


class _ServiceTool(Tool[ServiceParams]):
    params = ServiceParams

    def scope(self, params: ServiceParams, box: Toolbox) -> Scope:
        return Scope(key=f"service:{params.service}", label=SERVICE_LABELS[params.service])

    def title(self, params: ServiceParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=SERVICE_LABELS[params.service])

    @staticmethod
    def port(params: ServiceParams, box: Toolbox) -> int:
        """What the user said wins, then the project's own files, then the usual port."""
        stated = box.memory.preference(f"service.{params.service}.port")
        if stated and stated.isdigit():
            return int(stated)
        project = box.projects.get(params.project) if params.project else None
        need = next((need for need in project.needs if need.service == params.service), None) if project else None
        return (need.port if need else None) or PORTS[params.service]

    async def probe(self, params: ServiceParams, box: Toolbox) -> Evidence:
        return await probe_service(params.service, SERVICE_LABELS[params.service], self.port(params, box))

    def running(self, params: ServiceParams, box: Toolbox, seen: Evidence) -> Outcome:
        label, port = SERVICE_LABELS[params.service], self.port(params, box)
        fact = (
            Fact(key="fact.service", values={"name": label, "port": port})
            if port
            else Fact(key="fact.opened", values={"name": label})
        )
        return Outcome(summary=seen.label, facts=[fact], data={"port": port, "detail": seen.detail})


class ServiceCheck(_ServiceTool):
    name = "service.check"
    risk = Risk.READ_ONLY
    summary = "Ask a database or engine to identify itself."

    async def run(self, params: ServiceParams, box: Toolbox) -> Outcome:
        seen = await self.probe(params, box)
        if not seen.ok:
            raise ToolError(f"{seen.label}. {seen.detail}.", hint=f"start:{params.service}")
        return self.running(params, box, seen)

    async def verify(self, params: ServiceParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        return [await self.probe(params, box)]


class ServiceStart(_ServiceTool):
    name = "service.start"
    risk = Risk.LOW
    summary = "Start a database or engine and wait until it answers."
    limit = 90.0

    async def satisfied(self, params: ServiceParams, box: Toolbox) -> Outcome | None:
        seen = await self.probe(params, box)
        return self.running(params, box, seen) if seen.ok else None

    async def run(self, params: ServiceParams, box: Toolbox) -> Outcome:
        label = SERVICE_LABELS[params.service]
        project = box.projects.get(params.project) if params.project else None
        need = next((need for need in project.needs if need.service == params.service), None) if project else None
        if project and project.compose and need and need.compose_service and shutil.which("docker"):
            code, output = await box.host.call(
                [
                    "docker",
                    "compose",
                    "-f",
                    project.compose,
                    "up",
                    "-d",
                    "--no-build",
                    need.compose_service,
                ],
                limit=80,
            )
            if code == 0:
                return Outcome(
                    summary=f"Started {label} with {Path(project.compose).name}",
                    facts=self._fact(params, box),
                )
            if not project.needs or "daemon" not in output:
                raise ToolError(f"Docker could not start {label}: {output.splitlines()[-1] if output else code}")
        try:
            name = await box.host.start_service(params.service)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(summary=f"Started {name}", facts=self._fact(params, box))

    def _fact(self, params: ServiceParams, box: Toolbox) -> list[Fact]:
        return [
            Fact(
                key="fact.service",
                values={"name": SERVICE_LABELS[params.service], "port": self.port(params, box)},
            )
        ]

    async def verify(self, params: ServiceParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        return [await wait_for(lambda: self.probe(params, box), limit=60 if params.service == "docker" else 25)]


class ServiceStop(_ServiceTool):
    name = "service.stop"
    risk = Risk.SENSITIVE
    summary = "Stop a database or engine through the system's service manager."
    limit = 60.0

    async def satisfied(self, params: ServiceParams, box: Toolbox) -> Outcome | None:
        seen = await self.probe(params, box)
        if seen.ok:
            return None
        return Outcome(
            summary=seen.label,
            facts=[Fact(key="fact.stopped", values={"name": SERVICE_LABELS[params.service]})],
        )

    async def run(self, params: ServiceParams, box: Toolbox) -> Outcome:
        try:
            name = await box.host.stop_service(params.service)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary=f"Stopped {name}",
            facts=[Fact(key="fact.stopped", values={"name": SERVICE_LABELS[params.service]})],
        )

    async def verify(self, params: ServiceParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        async def silent() -> Evidence:
            seen = await self.probe(params, box)
            return seen.model_copy(update={"ok": not seen.ok})

        return [await wait_for(silent, limit=15)]
