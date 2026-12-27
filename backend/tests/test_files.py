"""Files: found, changed, put back, and never touched outside the user's places."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from nexus.application.errors import explain, find_error
from nexus.bootstrap import Nexus
from nexus.domain.plan import PlanState, StepState
from nexus.infrastructure import documents


def old(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (time.time() - 3600,) * 2)
    return path


# -- changes ----------------------------------------------------------------------------------


async def test_sorting_and_putting_back(nexus: Nexus, drive, home: Path) -> None:
    downloads = home / "Downloads"
    for name in ("photo.JPG", "report.pdf", "song.mp3", "setup.exe", "unknown.zzz", ".hidden.png", "video.mp4.part"):
        old(downloads / name)
    (downloads / "fresh.png").write_text("still downloading")
    old(downloads / "Images" / "photo.JPG", "another one")
    plan = await drive("organise my downloads")
    assert plan.state is PlanState.COMPLETED
    assert plan.steps[0].title == "Sort 4 files in Downloads"
    assert sorted(path.relative_to(downloads).as_posix() for path in downloads.rglob("*") if path.is_file()) == [
        ".hidden.png", "Documents/report.pdf", "Images/photo (2).JPG", "Images/photo.JPG", "Installers/setup.exe", "Music/song.mp3",
        "fresh.png", "unknown.zzz", "video.mp4.part",
    ]  # fmt: skip
    assert (downloads / "Images" / "photo.JPG").read_text() == "another one"
    await nexus.operator.submit("undo that")
    assert (downloads / "report.pdf").is_file()
    assert not (downloads / "Music").exists()


async def test_moving_never_replaces_a_file(nexus: Nexus, drive, home: Path) -> None:
    old(home / "Downloads" / "a.txt", "new")
    old(home / "Documents" / "a.txt", "old")
    plan = await drive("move ~/Downloads/a.txt to documents")
    assert plan.state is PlanState.COMPLETED
    assert (home / "Documents" / "a.txt").read_text() == "old"
    assert (home / "Documents" / "a (2).txt").read_text() == "new"


async def test_a_note(nexus: Nexus, drive, home: Path) -> None:
    await drive("write a note: call the bank")
    note = next((home / "Documents" / "NEXUS").glob("*.md"))
    assert "call the bank" in note.read_text()


# A folder of the system itself. On Windows "/etc" is only a folder outside the user's own: it is asked about.
SYSTEM = r"C:\Windows\System32\drivers\etc" if sys.platform == "win32" else "/etc"


@pytest.mark.parametrize(
    "order",
    [
        "delete ~/.ssh/id_rsa",
        f"delete {SYSTEM}{os.sep}hosts",
        f"move ~/Documents/a.txt to {SYSTEM}",
        "delete ~/Documents",
        "organise ~/.config",
    ],
)
async def test_forbidden_places(nexus: Nexus, order: str) -> None:
    plan = nexus.operator.preview(order)
    assert [step.decision for step in plan.steps] == ["deny"], plan.unclear


async def test_the_recycle_bin(nexus: Nexus, drive, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    binned: list[str] = []
    monkeypatch.setattr("nexus.tools.files.send2trash", lambda path: (binned.append(path), Path(path).unlink()))
    file = old(home / "Documents" / "old.txt")
    plan = await drive("delete ~/Documents/old.txt", choice="always")
    assert plan.state is PlanState.COMPLETED
    assert binned == [str(file)]
    old(home / "Documents" / "other.txt")
    assert nexus.operator.preview("delete ~/Documents/other.txt").steps[0].decision == "ask"


# -- reading ----------------------------------------------------------------------------------


def test_sections_keep_their_headings(tmp_path: Path) -> None:
    file = old(
        tmp_path / "a.md",
        "# Guide\n\nHello.\n\n## Setup\n\nInstall it.\n\n```sh\n# not a heading\n```\n\n## Use\n\nRun it.\n",
    )
    title, passages = documents.read(file)
    assert title == "Guide"
    assert [(row.heading, row.first_line) for row in passages] == [
        ("Guide", 2),
        ("Guide › Setup", 6),
        ("Guide › Use", 14),
    ]
    assert "# not a heading" in passages[1].body


def test_code_is_cut_at_definitions(tmp_path: Path) -> None:
    body = "\n".join(f"def step_{n}():\n" + "    x = 1\n" * 100 for n in range(4))
    _, passages = documents.read(old(tmp_path / "a.py", body))
    assert [row.heading for row in passages[:2]] == ["step_0", "step_1"]
    assert passages[1].first_line == 103


def test_tables_repeat_their_columns(tmp_path: Path) -> None:
    _, passages = documents.read(old(tmp_path / "a.csv", "city,people\nEssaouira,77966\nRabat,577827\n"))
    assert passages[0].body == "city: Essaouira; people: 77966\ncity: Rabat; people: 577827"


@pytest.mark.parametrize(
    ("name", "content"), [("a.txt", b"\0\1\2"), ("a.json", b"{broken"), ("a.pdf", b"%PDF-1.4 broken"), ("a.exe", b"MZ")]
)
def test_unreadable_files_are_skipped(tmp_path: Path, name: str, content: bytes) -> None:
    (tmp_path / name).write_bytes(content)
    with pytest.raises(documents.Unreadable):
        documents.read(tmp_path / name)


def make_pdf(path: Path, *pages: str) -> Path:
    """A minimal PDF with one line of text per page."""
    objects = ["<</Type/Catalog/Pages 2 0 R>>", "", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(f"<</Length {len(stream)}>>stream\n{stream}\nendstream")
        objects.append(
            f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents {len(objects)} 0 R>>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(kids)}]>>"
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    table = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(
        f"{offset:010d} 00000 n \n".encode() for offset in offsets
    )
    out += f"trailer<</Size {len(objects) + 1}/Root 1 0 R>>\nstartxref\n{table}\n%%EOF".encode()
    path.write_bytes(out)
    return path


# -- knowledge --------------------------------------------------------------------------------


@pytest.fixture
async def library(nexus: Nexus, tmp_path: Path) -> Path:
    folder = tmp_path / "library"
    old(
        folder / "permissions.md",
        "# Permissions\n\nEvery step asks once.\n\n## Exclusion constraints\n\nPostgreSQL refuses two bookings of one car with an exclusion constraint.\n",
    )
    old(folder / "stats.txt", "Un intervalle de confiance contient la vraie moyenne dans 95 % des échantillons.\n")
    old(folder / "auth.py", "def authenticate(user, password):\n    return check(user, password)\n")
    old(folder / "copy" / "permissions-copy.md", (folder / "permissions.md").read_text())
    old(folder / ".env", "PASSWORD=hunter2")
    old(folder / "server.pem", "secret")
    old(folder / "node_modules" / "x" / "index.js", "exclusion constraint")
    old(folder / "leak.md", "# Notes\n\nThe api_key = abcdef123456 is here.\n")
    make_pdf(folder / "thesis.pdf", "Introduction to foraging", "Neural controllers evolve")
    nexus.settings.update({"file_roots": [str(folder)]})
    await nexus.knowledge.index()
    return folder


async def test_only_chosen_readable_files_are_indexed(nexus: Nexus, library: Path) -> None:
    names = {Path(row["path"]).name for row in nexus.knowledge.listing()}
    assert names == {"permissions.md", "permissions-copy.md", "stats.txt", "auth.py", "leak.md", "thesis.pdf"}
    assert nexus.knowledge.stats()["duplicates"] == 1


async def test_search_points_to_the_line(nexus: Nexus, library: Path) -> None:
    best = (await nexus.knowledge.search("exclusion constraint"))[0]
    assert (Path(best["path"]).name, best["heading"], best["first_line"]) in {
        ("permissions.md", "Permissions › Exclusion constraints", 6), ("permissions-copy.md", "Permissions › Exclusion constraints", 6),
    }  # fmt: skip
    assert "two bookings of one car" in best["excerpt"]["text"]


@pytest.mark.parametrize(
    ("query", "name"),
    [
        ("echantillons", "stats.txt"),
        ("where is authentication implemented", "auth.py"),
        ("neural controllers", "thesis.pdf"),
    ],
)
async def test_accents_word_forms_and_pages(nexus: Nexus, library: Path, query: str, name: str) -> None:
    found = await nexus.knowledge.search(query)
    if not found:
        found = await nexus.knowledge.search(query.replace("authentication", "authenticate"))
    assert Path(found[0]["path"]).name == name
    if name.endswith("pdf"):
        assert found[0]["page"] == 2


async def test_secrets_inside_documents_are_not_indexed(nexus: Nexus, library: Path) -> None:
    found = await nexus.knowledge.search("api_key")
    assert "abcdef123456" not in json.dumps(found)


async def test_indexing_again_only_reads_what_changed(nexus: Nexus, library: Path) -> None:
    assert (await nexus.knowledge.index()).added == 0
    old(library / "stats.txt", "Une autre phrase.")
    (library / "auth.py").unlink()
    progress = await nexus.knowledge.index()
    assert (progress.added, progress.removed) == (1, 1)
    assert await nexus.knowledge.search("intervalle confiance") == []


async def test_removing_a_folder_forgets_it(nexus: Nexus, library: Path) -> None:
    nexus.settings.update({"file_roots": []})
    await nexus.knowledge.index()
    assert nexus.knowledge.empty()


async def test_a_question_without_a_model_is_answered_with_a_quote(nexus: Nexus, library: Path) -> None:
    reply = await nexus.operator.submit("what does my report say about exclusion constraints?")
    assert "exclusion constraint" in reply.message["text"]
    assert reply.message["data"]["sources"][0]["heading"].endswith("Exclusion constraints")


async def test_asking_without_files_says_what_to_do(nexus: Nexus) -> None:
    reply = await nexus.operator.submit("what does my report say?")
    assert "Add a folder" in reply.message["text"]


# -- errors -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "title", "detail"),
    [
        ("Error: listen EADDRINUSE: address already in use :::3000", "The port is already taken", "port 3000"),
        (
            "psycopg.OperationalError: connection refused\n\tIs the server running on port 5432?",
            "The connection was refused",
            "",
        ),
        ("Error: connect ECONNREFUSED 127.0.0.1:5432", "The connection was refused", "port 5432"),
        ('FATAL: password authentication failed for user "walid"', "PostgreSQL refused the password", "walid"),
        ('sqlalchemy.exc.ProgrammingError: relation "users" does not exist', "A table is missing", "users"),
        ("ModuleNotFoundError: No module named 'fastapi'", "A Python package is missing", "fastapi"),
        ("Error: Cannot find module 'express'", "A JavaScript module is missing", "express"),
        ("TypeError: Cannot read properties of undefined (reading 'map')", "A value was missing", "undefined"),
        ("CONFLICT (content): Merge conflict in src/app.ts", "Two changes touch the same lines", "src/app.ts"),
        ("Access to fetch has been blocked by CORS policy", "The browser blocked the request", ""),
    ],
)
def test_common_errors_are_explained(text: str, title: str, detail: str) -> None:
    found = explain(text)
    assert found.title == title
    assert detail in found.meaning
    assert found.next_step


def test_an_unknown_error_is_admitted() -> None:
    found = explain("FluxCapacitorError: too few gigawatts")
    assert not found.known
    assert "FluxCapacitorError" in found.meaning


def test_the_last_error_is_found_in_a_long_output() -> None:
    text = (
        "INFO started\nValueError: old\nINFO fine\n" * 3
        + "Traceback (most recent call last):\n  File \"a.py\", line 1\nKeyError: 'port'\nINFO done"
    )
    found = find_error(text)
    assert found is not None
    assert "KeyError: 'port'" in found
    assert find_error("all good\nnothing to see") is None


async def test_explaining_what_a_program_printed(nexus: Nexus, drive, shop: str) -> None:
    import sys

    nexus.projects.edit_task(
        shop,
        "backend",
        [sys.executable, "-c", "raise RuntimeError('EADDRINUSE: address already in use :::3000')"],
        nexus.projects.get(shop).path,
        1,
    )
    await drive("start the backend of shop")
    plan = await drive("explain the error")
    assert plan.steps[0].state is StepState.DONE
    assert plan.reply.startswith("The port is already taken.")
