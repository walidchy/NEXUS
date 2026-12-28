"""Which projects there are. Nobody has to list them: whoever works on one opens it in a code editor."""

import logging
from datetime import UTC, datetime
from pathlib import Path

from nexus.domain.clock import stamp
from nexus.infrastructure.database.repositories import Projects
from nexus.infrastructure.detect import MANIFESTS, find_projects, read_project
from nexus.infrastructure.recent import opened_lately

log = logging.getLogger(__name__)
# A folder without a manifest is a project when it holds something that is written in an editor.
_WRITTEN = frozenset((".html", ".js", ".ts", ".tsx", ".jsx", ".py", ".php", ".java", ".c", ".cpp", ".cs", ".go", ".rs"))
_WRITTEN |= frozenset((".kt", ".dart", ".ipynb", ".vue", ".svelte", ".css", ".sql", ".rb", ".swift"))


def discover(projects: Projects) -> list[str]:
    """Register what was opened in a code editor lately, and note when. Files are read, nothing is executed.

    Returns the names of the new ones. A project the user removed does not come back.
    """
    known = {project.path: project.id for project in projects.all()}
    left_out, found = projects.left_out(), list[str]()
    for folder, at in opened_lately():
        when = stamp(datetime.fromtimestamp(at, UTC)) if at else None
        for path in _projects_in(folder):
            if str(path) in left_out:
                continue
            try:
                id = known.get(str(path)) or projects.save(read_project(path)).id
            except OSError:
                log.warning("A project could not be read", exc_info=True)
                continue
            if str(path) not in known:
                known[str(path)] = id
                found.append(id)
            if when and path == folder:
                projects.touch(id, when)
    return found


def _projects_in(folder: Path) -> list[Path]:
    """The folder itself, or the projects right under it when somebody opened the folder that holds them all."""
    home = Path.home().resolve()
    if folder == Path(folder.anchor) or folder == home or folder in home.parents:
        return []
    try:
        entries = [entry for entry in folder.iterdir() if not entry.name.startswith(".") or entry.name == ".git"]
    except OSError:
        return []
    names = {entry.name for entry in entries}
    if ".git" in names or names & set(MANIFESTS):
        return [folder]
    if below := list(find_projects(folder, depth=1)):
        # A project may have its parts in folders of their own: “backend” and “frontend”. That is one project.
        parts = {path.name.casefold() for path in below}
        return [folder] if parts <= _PARTS else below
    return [folder] if any(entry.suffix.casefold() in _WRITTEN for entry in entries) else []


_PARTS = frozenset(("backend", "frontend", "front", "back", "api", "server", "client", "web", "app", "mobile", "admin"))
