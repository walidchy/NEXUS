"""Reads a project folder and works out how it runs. Manifests are read, never executed."""

import json
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel

from nexus.domain.language.text import fold

SKIP = {
    "node_modules",
    "vendor",
    "dist",
    "build",
    "target",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".git",
    ".next",
    "coverage",
    ".idea",
    ".vscode",
    "bin",
    "obj",
    "out",
    ".gradle",
    "storage",
    "public",
    "static",
    "docs",
}
MANIFESTS = (
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "composer.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Cargo.toml",
    "go.mod",
    "manage.py",
)

Role = Literal["backend", "frontend", "worker", "tests"]


class Task(BaseModel):
    """One way to run a part of a project, taken from its own manifest."""

    role: Role
    title: str
    argv: tuple[str, ...]
    folder: str
    port: int | None = None
    source: str


class Need(BaseModel):
    """A service the project connects to."""

    service: str
    port: int | None = None
    source: str
    # The name of the entry in the project's compose file, when that is where it runs.
    compose_service: str | None = None


class Project(BaseModel):
    id: str
    name: str
    path: str
    summary: str = ""
    stack: tuple[str, ...] = ()
    tasks: tuple[Task, ...] = ()
    needs: tuple[Need, ...] = ()
    compose: str | None = None
    branch: str | None = None

    def task(self, role: str) -> Task | None:
        return next((task for task in self.tasks if task.role == role), None)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(name)).strip("-") or "project"


def find_projects(root: Path, depth: int = 3) -> Iterator[Path]:
    """Folders under `root` that hold a repository or a manifest. A project is not searched inside."""
    if not root.is_dir():
        return
    try:
        names = {entry.name for entry in root.iterdir()}
    except OSError:
        return
    if ".git" in names or any(manifest in names for manifest in MANIFESTS):
        yield root
        return
    if depth == 0:
        return
    for child in sorted(root.iterdir()):
        if child.is_dir() and not child.is_symlink() and child.name not in SKIP and not child.name.startswith("."):
            yield from find_projects(child, depth - 1)


def read_project(path: Path) -> Project:
    tasks: list[Task] = []
    stack: list[str] = []
    needs: dict[str, Need] = {}
    for folder in _parts(path):
        for reader in (_node, _python, _php, _java, _rust, _go):
            try:
                found = reader(folder)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue  # an unreadable manifest hides one part, not the whole project
            tasks += found[0]
            stack += found[1]
        for need in _needs(folder):
            needs.setdefault(need.service, need)
    compose = next(
        (
            path / name
            for name in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")
            if (path / name).is_file()
        ),
        None,
    )
    for need in _compose_needs(compose) if compose else ():
        needs[need.service] = need
    unique: dict[str, Task] = {}
    for task in tasks:
        unique.setdefault(task.role, task)
    name, summary = _title(path)
    return Project(
        id=slug(path.name),
        name=name,
        path=str(path),
        summary=summary,
        stack=tuple(dict.fromkeys(stack))[:8],
        tasks=tuple(unique.values()),
        needs=tuple(needs.values()),
        compose=str(compose) if compose else None,
        branch=_branch(path),
    )


def _parts(path: Path) -> list[Path]:
    """The project itself, then its parts: `backend`, `frontend`, `apps/web`."""
    first = ("backend", "api", "server", "core", "frontend", "web", "client", "app")
    children = [
        child
        for child in path.iterdir()
        if child.is_dir() and child.name not in SKIP and not child.name.startswith(".")
    ]
    children.sort(
        key=lambda child: (
            first.index(child.name) if child.name in first else len(first),
            child.name,
        )
    )
    nested = [
        grand
        for child in children
        if child.name in {"apps", "packages", "services"}
        for grand in sorted(child.iterdir())
        if grand.is_dir()
    ]
    return [path, *children, *nested][:24]


# -- one reader per ecosystem -----------------------------------------------------------------

_NODE_FRAMEWORKS: tuple[tuple[str, str, Role, int], ...] = (
    ("next", "Next.js", "frontend", 3000),
    ("nuxt", "Nuxt", "frontend", 3000),
    ("@angular/core", "Angular", "frontend", 4200),
    ("@nestjs/core", "NestJS", "backend", 3000),
    ("fastify", "Fastify", "backend", 3000),
    ("express", "Express", "backend", 3000),
    ("svelte", "Svelte", "frontend", 5173),
    ("vue", "Vue", "frontend", 5173),
    ("react-native", "React Native", "frontend", 8081),
    ("react", "React", "frontend", 5173),
    ("vite", "Vite", "frontend", 5173),
)


def _node(folder: Path) -> tuple[list[Task], list[str]]:
    manifest = folder / "package.json"
    if not manifest.is_file():
        return [], []
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    packages: dict[str, Any] = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
    scripts: dict[str, str] = data.get("scripts", {})
    found = [entry for entry in _NODE_FRAMEWORKS if entry[0] in packages]
    stack = [label for _, label, _, _ in found if label != "Vite"]
    if "typescript" in packages:
        stack.append("TypeScript")
    manager = _node_manager(folder)
    tasks: list[Task] = []
    if found:
        _, label, role, port = found[0]
        script = next((name for name in ("dev", "start:dev", "serve", "start") if name in scripts), None)
        if script:
            stated = re.search(r"(?:--port[= ]|-p )(\d{2,5})", scripts[script])
            tasks.append(
                Task(
                    role=role,
                    title=f"{label} · {manager} run {script}",
                    argv=(*_node_command(manager), "run", script),
                    folder=str(folder),
                    port=int(stated.group(1)) if stated else port,
                    source=f"{manifest.name}: {scripts[script]}",
                )
            )
    if "test" in scripts and "no test specified" not in scripts["test"]:
        tasks.append(
            Task(
                role="tests",
                title=f"{manager} test",
                argv=(*_node_command(manager), "test"),
                folder=str(folder),
                source=f"{manifest.name}: {scripts['test']}",
            )
        )
    return tasks, stack


def _node_manager(folder: Path) -> str:
    for place in (folder, folder.parent):
        for lock, manager in (
            ("pnpm-lock.yaml", "pnpm"),
            ("yarn.lock", "yarn"),
            ("bun.lock", "bun"),
            ("bun.lockb", "bun"),
        ):
            if (place / lock).is_file():
                return manager
    return "npm"


def _node_command(manager: str) -> tuple[str, ...]:
    # npm is a batch file on Windows, and only a full path starts one without a shell.
    return (shutil.which(manager) or manager,)


_PYTHON_FRAMEWORKS = (("fastapi", "FastAPI"), ("django", "Django"), ("flask", "Flask"))


def _python(folder: Path) -> tuple[list[Task], list[str]]:
    text = ""
    pyproject = folder / "pyproject.toml"
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        project = data.get("project", {})
        listed = [
            *project.get("dependencies", []),
            *(item for group in project.get("optional-dependencies", {}).values() for item in group),
        ]
        poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
        text = "\n".join([*listed, *poetry]).lower()
    for name in ("requirements.txt", "requirements-dev.txt"):
        if (folder / name).is_file():
            text += "\n" + (folder / name).read_text(encoding="utf-8", errors="replace").lower()
    manage = folder / "manage.py"
    if not text and not manage.is_file():
        return [], []
    stack = ["Python"] + [label for package, label in _PYTHON_FRAMEWORKS if re.search(rf"(?m)^{package}\b", text)]
    if re.search(r"(?m)^(scikit-learn|torch|tensorflow)\b", text):
        stack.append("Machine learning")
    python = _interpreter(folder)
    tasks: list[Task] = []

    def add(role: Role, title: str, arguments: tuple[str, ...], source: str, port: int | None = None) -> None:
        tasks.append(
            Task(
                role=role,
                title=title,
                argv=(python, *arguments),
                folder=str(folder),
                port=port,
                source=source,
            )
        )

    if manage.is_file():
        add("backend", "Django · runserver", ("manage.py", "runserver", "8000"), "manage.py", 8000)
    elif "FastAPI" in stack and (target := _asgi_target(folder)):
        module, source = target
        add(
            "backend",
            f"FastAPI · {module}",
            ("-m", "uvicorn", module, "--reload", "--port", "8000"),
            source,
            8000,
        )
    elif "Flask" in stack:
        entry = next(
            (name for name in ("app", "main", "wsgi", "run") if (folder / f"{name}.py").is_file()),
            None,
        )
        if entry:
            add(
                "backend",
                f"Flask · {entry}.py",
                ("-m", "flask", "--app", entry, "run", "--port", "5000"),
                f"{entry}.py",
                5000,
            )
    if re.search(r"(?m)^celery\b", text):
        stack.append("Celery")
    if (folder / "tests").is_dir() or re.search(r"(?m)^pytest\b", text):
        add("tests", "pytest", ("-m", "pytest", "-q"), "tests/")
    return tasks, stack


def _interpreter(folder: Path) -> str:
    """The project's own virtual environment, so its packages are found."""
    for place in (folder, folder.parent):
        for name in (".venv", "venv", "env"):
            for candidate in (
                place / name / "Scripts" / "python.exe",
                place / name / "bin" / "python",
            ):
                if candidate.is_file():
                    return str(candidate)
    return shutil.which("python3") or shutil.which("python") or sys.executable


def _asgi_target(folder: Path) -> tuple[str, str] | None:
    """`app.main:app` for the file that creates the FastAPI application."""
    candidates = [path for path in sorted(folder.rglob("*.py")) if not set(path.relative_to(folder).parts[:-1]) & SKIP][
        :400
    ]
    candidates.sort(
        key=lambda path: (
            path.name not in {"main.py", "app.py", "api.py", "server.py"},
            len(path.parts),
        )
    )
    for path in candidates:
        if "test" in path.name:
            continue
        match = re.search(
            r"(?m)^(\w+)\s*(?::\s*FastAPI\s*)?=\s*(?:FastAPI|create_app|build_app|make_app)\(",
            path.read_text(encoding="utf-8", errors="replace"),
        )
        if match:
            relative = path.relative_to(folder)
            parts = relative.with_suffix("").parts
            if parts[0] == "src":
                parts = parts[1:]
            return ".".join(parts) + ":" + match.group(1), relative.as_posix()
    return None


def _php(folder: Path) -> tuple[list[Task], list[str]]:
    manifest = folder / "composer.json"
    if not manifest.is_file():
        return [], []
    packages = json.loads(manifest.read_text(encoding="utf-8-sig")).get("require", {})
    stack = ["PHP"]
    tasks: list[Task] = []
    php = shutil.which("php") or "php"
    if "laravel/framework" in packages and (folder / "artisan").is_file():
        stack = ["Laravel", "PHP"]
        tasks = [
            Task(
                role="backend",
                title="Laravel · artisan serve",
                argv=(php, "artisan", "serve", "--port=8000"),
                folder=str(folder),
                port=8000,
                source="artisan",
            ),
            Task(
                role="tests", title="artisan test", argv=(php, "artisan", "test"), folder=str(folder), source="artisan"
            ),
            Task(
                role="worker",
                title="artisan queue:work",
                argv=(php, "artisan", "queue:work"),
                folder=str(folder),
                source="artisan",
            ),
        ]
    return tasks, stack


def _java(folder: Path) -> tuple[list[Task], list[str]]:
    pom, gradle = (
        folder / "pom.xml",
        next(
            (folder / name for name in ("build.gradle", "build.gradle.kts") if (folder / name).is_file()),
            None,
        ),
    )
    windows = sys.platform == "win32"
    if pom.is_file():
        text = pom.read_text(encoding="utf-8", errors="replace")
        wrapper = folder / ("mvnw.cmd" if windows else "mvnw")
        tool = str(wrapper) if wrapper.is_file() else shutil.which("mvn") or "mvn"
        run, test, source = ("spring-boot:run",), ("test",), "pom.xml"
    elif gradle:
        text = gradle.read_text(encoding="utf-8", errors="replace")
        wrapper = folder / ("gradlew.bat" if windows else "gradlew")
        tool = str(wrapper) if wrapper.is_file() else shutil.which("gradle") or "gradle"
        run, test, source = ("bootRun",), ("test",), gradle.name
    else:
        return [], []
    tasks = [
        Task(
            role="tests",
            title=f"{Path(tool).stem} test",
            argv=(tool, *test),
            folder=str(folder),
            source=source,
        )
    ]
    if "spring-boot" not in text and "springframework.boot" not in text:
        return tasks, ["Java"]
    properties = folder / "src/main/resources/application.properties"
    stated = (
        re.search(
            r"(?m)^server\.port\s*=\s*(\d+)",
            properties.read_text(encoding="utf-8", errors="replace"),
        )
        if properties.is_file()
        else None
    )
    backend = Task(
        role="backend",
        title=f"Spring Boot · {run[0]}",
        argv=(tool, *run),
        folder=str(folder),
        port=int(stated.group(1)) if stated else 8080,
        source=source,
    )
    return [backend, *tasks], ["Spring Boot", "Java"]


def _rust(folder: Path) -> tuple[list[Task], list[str]]:
    if not (folder / "Cargo.toml").is_file():
        return [], []
    cargo = shutil.which("cargo") or "cargo"
    return [
        Task(
            role="tests",
            title="cargo test",
            argv=(cargo, "test"),
            folder=str(folder),
            source="Cargo.toml",
        )
    ], ["Rust"]


def _go(folder: Path) -> tuple[list[Task], list[str]]:
    if not (folder / "go.mod").is_file():
        return [], []
    go = shutil.which("go") or "go"
    tasks = [
        Task(
            role="tests",
            title="go test",
            argv=(go, "test", "./..."),
            folder=str(folder),
            source="go.mod",
        )
    ]
    if (folder / "main.go").is_file():
        tasks.insert(
            0,
            Task(
                role="backend",
                title="go run",
                argv=(go, "run", "."),
                folder=str(folder),
                source="main.go",
            ),
        )
    return tasks, ["Go"]


# -- services a project needs -----------------------------------------------------------------

_SCHEMES = {
    "postgresql": r"(?:postgres(?:ql)?(?:\+\w+)?|pgsql)",
    "mysql": r"(?:mysql(?:\+\w+)?|mariadb)",
    "redis": r"rediss?",
    "mongodb": r"mongodb(?:\+srv)?",
}
_SETTINGS_FILES = (
    ".env",
    ".env.example",
    ".env.local",
    "src/main/resources/application.properties",
    "src/main/resources/application.yml",
)


def _needs(folder: Path) -> Iterator[Need]:
    """Only the kind of service and its port are kept. Hosts, users and passwords are not."""
    for name in _SETTINGS_FILES:
        path = folder / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for service, scheme in _SCHEMES.items():
            # DATABASE_URL=postgresql://user:secret@localhost:5432/app
            link = re.search(rf"(?im)\b{scheme}://(?:[^@\s/]*@)?(?:localhost|127\.0\.0\.1)(?::(\d+))?", text)
            # DB_CONNECTION=pgsql with DB_HOST and DB_PORT beside it
            split = re.search(rf"(?im)^DB_CONNECTION\s*=\s*[\"']?{scheme}\b", text)
            if link:
                yield Need(service=service, port=int(link.group(1)) if link.group(1) else None, source=name)
            elif split and re.search(r"(?im)^DB_HOST\s*=\s*[\"']?(localhost|127\.0\.0\.1)?[\"']?\s*$", text):
                stated = re.search(r"(?im)^DB_PORT\s*=\s*[\"']?(\d+)", text)
                yield Need(service=service, port=int(stated.group(1)) if stated else None, source=name)
        if re.search(r"(?im)^(OLLAMA_\w+|SPRING_AI_OLLAMA\w*)\s*=|ollama\.base-url", text):
            yield Need(service="ollama", source=name)


def _compose_needs(path: Path) -> Iterator[Need]:
    try:
        services = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("services", {})
    except (yaml.YAMLError, OSError, AttributeError):
        return
    images = {
        "postgresql": ("postgres", "postgis", "pgvector"),
        "mysql": ("mysql", "mariadb"),
        "redis": ("redis", "valkey"),
        "mongodb": ("mongo",),
        "ollama": ("ollama",),
    }
    for name, definition in services.items() if isinstance(services, dict) else ():
        image = str((definition or {}).get("image", "")).lower()
        for service, spoken in images.items():
            if any(word in image for word in spoken):
                yield Need(
                    service=service,
                    port=_published(definition),
                    source=path.name,
                    compose_service=str(name),
                )


def _published(definition: dict[str, Any]) -> int | None:
    for entry in definition.get("ports", []):
        if isinstance(entry, dict):
            published = str(entry.get("published", ""))
        else:
            parts = str(entry).split(":")
            published = parts[-2] if len(parts) > 1 else ""
        # `${DB_PORT:-5433}` states its own default.
        found = re.search(r"(\d{2,5})\}?$", published)
        if found:
            return int(found.group(1))
    return None


# -- identity ---------------------------------------------------------------------------------


def _title(path: Path) -> tuple[str, str]:
    """The first heading of the README and the first sentence under it."""
    readme = next(
        (path / name for name in ("README.md", "readme.md", "Readme.md") if (path / name).is_file()),
        None,
    )
    text = readme.read_text(encoding="utf-8", errors="replace")[:6000] if readme else ""
    # A line that starts with # inside a code block is a shell comment, not a heading.
    text = re.sub(r"(?ms)^```.*?(?:^```|\Z)", "", text)
    heading = re.search(r"(?m)^#\s+(.+)$", text)
    name = re.sub(r"[*_`]|<[^>]+>|!?\[([^\]]*)\]\([^)]*\)", r"\1", heading.group(1)).strip() if heading else ""
    # A long heading is a slogan. The folder name is what people say.
    name = re.split(r"\s+[—–|:-]\s+", name)[0].strip()
    if (
        not name
        or len(name) > 32
        or name.casefold() in {"backend", "frontend", "api", "server", "readme", "getting started"}
    ):
        name = path.name
    after = text[heading.end() :] if heading else text
    for block in re.split(r"\n\s*\n", after):
        line = re.sub(r"\s+", " ", re.sub(r"[*_`]|<[^>]+>", "", block)).strip()
        if line and not line.startswith(("#", "!", "[", ">", "|", "-", "```")):
            sentence = re.split(r"(?<=[.!?])\s", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line))[0]
            return name, sentence[:200]
    return name, ""


def _branch(path: Path) -> str | None:
    head = path / ".git" / "HEAD"
    if not head.is_file():
        return None
    text = head.read_text(encoding="utf-8", errors="replace").strip()
    return text.removeprefix("ref: refs/heads/") if text.startswith("ref: ") else text[:7]


def git_state(path: Path) -> dict[str, Any]:
    """Branch, uncommitted files and the last commit, read by git itself."""

    def git(*arguments: str) -> str:
        try:
            done = subprocess.run(
                ["git", "-C", str(path), "--no-optional-locks", *arguments],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    changes = git("status", "--porcelain").splitlines()
    last = git("log", "-1", "--format=%s%x09%cI").split("\t")
    return {
        "branch": _branch(path),
        "changes": len(changes),
        "last_commit": last[0] if last[0] else None,
        "last_commit_at": last[1] if len(last) > 1 else None,
    }
