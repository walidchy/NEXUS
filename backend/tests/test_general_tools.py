"""The tools a model works with: files, a command line, a script, the clock, the clipboard."""

import asyncio
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from evals.task import PYTHON
from nexus.application.agent import result_of
from nexus.application.say import say
from nexus.bootstrap import Nexus
from nexus.domain.clock import new_id, stamp
from nexus.domain.language.types import Language
from nexus.domain.plan import Origin, Plan, Step, StepState
from nexus.infrastructure import clipboard, office
from nexus.security.places import Forbidden
from nexus.tools import shell
from tests.test_files import make_pdf, old


async def use(nexus: Nexus, tool: str, **params: Any) -> Step:
    """One tool, taken the whole road: validated, decided, run, checked."""
    plan = Plan(
        id=new_id("plan"),
        conversation=nexus.conversations.open(None, title="a test"),
        request="a test",
        language=Language.ENGLISH,
        origin=Origin(by="model"),
        created_at=stamp(),
    )
    async with nexus.runner.working(plan):
        step = nexus.planner.step(plan, "s1", tool, params, [])
        await nexus.runner.perform(plan, step)
    return step


@pytest.fixture
def free(nexus: Nexus) -> Nexus:
    nexus.settings.update({"trust": "full", "trust_chosen": True})
    return nexus


# -- looking ----------------------------------------------------------------------------------


async def test_a_folder_is_listed_with_sizes_and_what_holds_keys_is_left_out(free: Nexus, home: Path) -> None:
    (home / "Documents" / "report.pdf").write_bytes(b"x" * 2048)
    (home / "Documents" / "notes.txt").write_text("hello")
    (home / "Documents" / "work").mkdir()
    (home / "Documents" / "work" / "plan.md").write_text("plan")
    (home / "Documents" / ".env").write_text("KEY=1")
    step = await use(free, "files.list", path="documents")
    lines = step.told.splitlines()
    assert lines[0] == str(home / "Documents")
    assert (
        lines[1] == "work/" and lines[2].startswith("notes.txt  5 B  ") and lines[3].startswith("report.pdf  2.0 KB  ")
    )
    assert ".env" not in step.told
    assert "plan.md" in (await use(free, "files.list", path="documents", deep=True)).told
    only = await use(free, "files.list", path="documents", pattern="*.pdf")
    assert only.told.splitlines()[1:] == [lines[3]]
    assert (await use(free, "files.list", path="documents", pattern="*.xyz")).told.endswith(
        "What is here: work, notes.txt, report.pdf."
    )


async def test_a_folder_that_is_not_there_says_where_one_with_that_name_is(free: Nexus, home: Path) -> None:
    (home / "Documents" / "invoices").mkdir()
    step = await use(free, "files.list", path="invoices")
    assert step.state is StepState.FAILED
    assert step.error == f"{home / 'invoices'} does not exist. Did you mean {home / 'Documents' / 'invoices'}?"


async def test_a_long_file_is_read_in_parts(free: Nexus, home: Path) -> None:
    (home / "Documents" / "long.txt").write_text("\n".join(f"line {number} " + "x" * 90 for number in range(1, 201)))
    first = await use(free, "files.read", path="Documents/long.txt")
    assert first.told.startswith("line 1 ")
    stopped = int(first.told.rsplit("start=", 1)[1].rstrip(".]"))
    assert f"[{200 - stopped + 1} more lines. Read on with start={stopped}.]" in first.told
    second = await use(free, "files.read", path="Documents/long.txt", start=stopped)
    assert second.told.startswith(f"line {stopped} ")


@pytest.mark.parametrize(
    ("name", "content", "problem"),
    [
        ("photo.png", b"\x89PNG\0\0\0", "photo.png is not a text file."),
        ("folder", None, "is a folder. Use files.list."),
    ],
)
async def test_what_is_not_text_is_not_read(
    free: Nexus, home: Path, name: str, content: bytes | None, problem: str
) -> None:
    target = home / "Documents" / name
    target.mkdir() if content is None else target.write_bytes(content)
    step = await use(free, "files.read", path=f"Documents/{name}")
    assert step.state is StepState.FAILED and step.error is not None and step.error.endswith(problem)


# -- writing ----------------------------------------------------------------------------------


async def test_a_new_file_never_takes_the_place_of_an_old_one(free: Nexus, home: Path) -> None:
    target = home / "Desktop" / "todo.txt"
    made = await use(free, "files.write", path="Desktop/todo.txt", text="milk\n")
    assert (made.state, made.summary, target.read_text()) == (StepState.DONE, "Created todo.txt (1 lines)", "milk\n")
    again = await use(free, "files.write", path="Desktop/todo.txt", text="bread\n")
    assert again.state is StepState.FAILED and "already exists" in (again.error or "")
    assert target.read_text() == "milk\n"
    same = await use(free, "files.write", path="Desktop/todo.txt", text="milk\n")
    assert (same.state, same.summary) == (StepState.ALREADY, "todo.txt already says this")


async def test_a_rewrite_and_an_addition_can_both_be_taken_back(free: Nexus, home: Path) -> None:
    target = home / "Desktop" / "todo.txt"
    target.write_text("milk\n")
    added = await use(free, "files.write", path="Desktop/todo.txt", text="bread\n", mode="append")
    assert target.read_text() == "milk\nbread\n" and added.summary == "Added to todo.txt (2 lines)"
    rewritten = await use(free, "files.write", path="Desktop/todo.txt", text="eggs\n", mode="replace")
    assert target.read_text() == "eggs\n" and rewritten.undoable
    tool = free.registry.get("files.write")
    assert (await tool.undo(rewritten.data["undo"], free.box)).summary == "todo.txt is as it was"
    assert target.read_text() == "milk\nbread\n"
    target.write_text("changed by hand\n")
    with pytest.raises(Exception, match="was changed since"):
        await tool.undo(added.data["undo"], free.box)


async def test_taking_back_a_new_file_removes_it(free: Nexus, home: Path) -> None:
    made = await use(free, "files.write", path="Documents/deep/er/new.md", text="# New\n")
    assert (home / "Documents" / "deep" / "er" / "new.md").read_text() == "# New\n"
    await free.registry.get("files.write").undo(made.data["undo"], free.box)
    assert not (home / "Documents" / "deep" / "er" / "new.md").exists()


async def test_a_folder_is_not_made_with_the_name_of_a_file(free: Nexus, home: Path) -> None:
    """A small model made a folder called todo.txt in three tasks out of five, and then could not write the file."""
    step = await use(free, "files.folder", name="todo.txt", place="desktop")
    assert step.state is StepState.FAILED and "files.write" in (step.error or "")
    assert not (home / "Desktop" / "todo.txt").exists()
    assert (await use(free, "files.folder", name="v1.2", place="desktop")).state is StepState.DONE


async def test_a_file_is_found_by_a_part_of_its_name_wherever_it_lies(free: Nexus, home: Path) -> None:
    """Until 0.7 only the folders that were added to NEXUS were searched, and almost nobody had added one."""
    shop = home / "Documents" / "school" / "2026" / "shop"
    shop.mkdir(parents=True)
    (shop / "check.py").write_text("print(1)")
    (home / "Downloads" / "Mon CV final.pdf").write_text("x")
    (home / "Documents" / "node_modules" / "deep").mkdir(parents=True)
    (home / "Documents" / "node_modules" / "deep" / "check.py").write_text("x")

    step = await use(free, "files.find", text="check.py")
    assert step.state is StepState.DONE and str(shop / "check.py") in step.told
    assert "node_modules" not in step.told, "what a program brought along is not what somebody looks for"
    for said in ("cv", "CV final", "*.pdf", "mon cv final"):
        assert "Mon CV final.pdf" in (await use(free, "files.find", text=said)).told, said
    assert "shop  (folder" in (await use(free, "files.find", text="shop")).told

    missing = await use(free, "files.find", text="no such thing")
    assert missing.state is StepState.FAILED and "Nothing matches" in (missing.error or "")


async def test_a_file_is_found_by_what_is_written_in_it_with_nothing_to_add_first(free: Nexus, home: Path) -> None:
    deep = home / "Documents" / "house" / "2026"
    deep.mkdir(parents=True)
    (deep / "scan-0412.md").write_text(
        "# Lease\n\nThe rent is 4200 dirhams, due on the fifth.\n\npassword: hunter2hunter2\n"
    )
    (home / "Documents" / "current.txt").write_text("The current plan holds no such word.")
    (home / "Documents" / "shop.py").write_text("def rent(car):\n    return car.price\n")
    assert free.settings.current.file_roots == []

    step = await use(free, "files.find", text="when is the rent due")
    assert step.state is StepState.DONE
    best = step.data["passages"][0]
    assert Path(best["path"]).name == "scan-0412.md"
    assert (best["title"], best["heading"], best["first_line"]) == ("Lease", "Lease", 2)
    assert "The rent is 4200 dirhams, due on the fifth." in best["excerpt"]["text"]
    assert "scan-0412.md: The rent is 4200 dirhams" in step.told, "a model is given the words, and where they are"
    assert "hunter2" not in str(step.data)
    assert free.knowledge.empty(), "nothing of it is kept"

    step = await use(free, "files.find", text="rent")
    found = [Path(row["path"]).name for row in step.data["passages"]]
    assert found == ["scan-0412.md", "shop.py"], "what only has the letters is not it, and code comes after prose"


async def test_a_word_or_excel_file_and_a_pdf_are_looked_into_as_well(free: Nexus, home: Path) -> None:
    folder = home / "Downloads"
    folder.joinpath("contract.docx").write_bytes(office.write(Path("contract.docx"), "The caution is two months."))
    make_pdf(folder / "thesis.pdf", "Introduction to foraging", "Neural controllers evolve")
    step = await use(free, "files.find", text="caution months")
    assert [Path(row["path"]).name for row in step.data["passages"]] == ["contract.docx"]
    step = await use(free, "files.find", text="neural controllers")
    assert [(Path(row["path"]).name, row["page"]) for row in step.data["passages"]] == [("thesis.pdf", 2)]


async def test_a_file_that_lies_in_a_cloud_is_not_fetched_for_a_look(free: Nexus, home: Path) -> None:
    path = home / "Documents" / "far.md"
    path.write_text("The rent is far away.")
    here = path.stat()
    away = SimpleNamespace(st_mtime=here.st_mtime, st_size=here.st_size, st_file_attributes=0x400000)
    assert free.knowledge.look_inside([(path, here)], "rent", 5).looked == 1
    assert free.knowledge.look_inside([(path, away)], "rent", 5) == ([], 0, 0)  # type: ignore[list-item]


async def test_a_look_that_ran_out_of_time_says_what_is_left(free: Nexus, home: Path, monkeypatch) -> None:
    for number in range(3):
        old(home / "Documents" / f"note{number}.md", "Nothing about it.")
    monkeypatch.setattr("nexus.tools.files._LOOKING_INSIDE", 0.0)
    step = await use(free, "files.find", text="rent apartment")
    assert step.state is StepState.FAILED
    assert "I looked inside the newest 0 files. 3 more are too many for one look." in (step.error or "")


async def test_what_is_a_name_is_not_looked_for_inside_the_files(free: Nexus, home: Path) -> None:
    (home / "Documents" / "readme.md").write_text("Run check.py first. My cv is ready.")
    assert (await use(free, "files.find", text="check.py")).state is StepState.FAILED
    (home / "Documents" / "CV.pdf").write_text("x")
    step = await use(free, "files.find", text="cv")
    assert ([Path(path).name for path in step.data["paths"]], step.data["passages"]) == (["CV.pdf"], [])


async def test_what_has_the_name_is_the_answer_and_a_model_hears_of_the_rest(free: Nexus, home: Path) -> None:
    (home / "Documents" / "rent 2026.txt").write_text("x")
    (home / "Documents" / "lease.md").write_text("The rent is due on the fifth.")
    step = await use(free, "files.find", text="rent")
    assert [fact["key"] for fact in step.data["facts"]] == ["fact.found_files"]
    assert "lease.md: The rent is due on the fifth." in step.told
    assert step.summary == "1 by name, one place in one file"


async def test_what_holds_keys_is_not_found(free: Nexus, home: Path) -> None:
    (home / "Documents" / ".env").write_text("KEY=1")
    (home / ".ssh").mkdir(exist_ok=True)
    (home / ".ssh" / "id_rsa").write_text("x")
    for said in (".env", "id_rsa"):
        assert (await use(free, "files.find", text=said)).state is StepState.FAILED


async def test_one_place_in_a_file_is_changed_and_the_rest_stays(free: Nexus, home: Path) -> None:
    target = home / "Documents" / "calc.py"
    target.write_text("def total(prices):\n    return sum(prices[1:])\n\n\nprint(total([1, 2]))\n")
    step = await use(free, "files.edit", path="Documents/calc.py", old="sum(prices[1:])", new="sum(prices)")
    assert (step.state, step.summary) == (StepState.DONE, "Changed calc.py at line 2")
    assert target.read_text() == "def total(prices):\n    return sum(prices)\n\n\nprint(total([1, 2]))\n"
    again = await use(free, "files.edit", path="Documents/calc.py", old="sum(prices[1:])", new="sum(prices)")
    assert again.state is StepState.ALREADY
    assert step.undoable
    await free.registry.get("files.edit").undo(step.data["undo"], free.box)
    assert "prices[1:]" in target.read_text()


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("    return sum(price[1:])", "x", "The nearest lines are 2 to 2, exactly:\n    return sum(prices[1:])"),
        ("nothing like this is in there at all", "x", "Read the file and copy the lines exactly."),
        ("prices", "amounts", "3 times"),
        ("import os", "import os", "nothing would change"),
    ],
)
async def test_a_change_that_does_not_fit_one_place_changes_nothing(
    free: Nexus, home: Path, old: str, new: str, problem: str
) -> None:
    target = home / "Documents" / "calc.py"
    before = "import os\n    return sum(prices[1:])\nprices = [1]\nprint(prices)\n"
    target.write_text(before)
    step = await use(free, "files.edit", path="Documents/calc.py", old=old, new=new)
    assert step.state is StepState.FAILED and problem in (step.error or "")
    assert target.read_text() == before


async def test_a_change_keeps_the_ends_of_lines_the_file_had(free: Nexus, home: Path) -> None:
    """A file made on Windows ends its lines in two letters. A model never sends them."""
    target = home / "Documents" / "run.bat"
    target.write_bytes(b"@echo off\r\necho one\r\n")
    edited = await use(free, "files.edit", path="Documents/run.bat", old="echo one\n", new="echo two\necho three\n")
    assert target.read_bytes() == b"@echo off\r\necho two\r\necho three\r\n"
    await use(free, "files.write", path="Documents/run.bat", text="@echo off\necho four\n", mode="replace")
    assert target.read_bytes() == b"@echo off\r\necho four\r\n"
    with pytest.raises(Exception, match="was changed since"):
        await free.registry.get("files.edit").undo(edited.data["undo"], free.box)


async def test_a_key_the_model_was_not_shown_is_not_written_over(free: Nexus, home: Path) -> None:
    """Keys are hidden from what is read. A model that writes the file back would put “[hidden]” in their place."""
    target = home / "Documents" / "settings.ini"
    before = "color = blue\napi_key = sk-live-4f9aa1b2c3d4e5f60718293a4b5c6d7e\n"
    target.write_text(before)
    seen = await use(free, "files.read", path="Documents/settings.ini")
    assert "sk-live" not in (seen.told or "") and "[hidden]" in (seen.told or "")
    text = "color = red\napi_key = [hidden]\n"
    whole = await use(free, "files.write", path="Documents/settings.ini", text=text, mode="replace")
    assert whole.state is StepState.FAILED and "files.edit" in (whole.error or "")
    assert target.read_text() == before
    edited = await use(free, "files.edit", path="Documents/settings.ini", old="color = blue", new="color = red")
    assert edited.state is StepState.DONE
    assert target.read_text() == before.replace("blue", "red")


async def test_a_copy_never_replaces_and_leaves_the_original(free: Nexus, home: Path) -> None:
    (home / "Documents" / "cv.pdf").write_text("one")
    (home / "Desktop" / "cv.pdf").write_text("another")
    step = await use(free, "files.copy", path="Documents/cv.pdf", destination="desktop")
    assert step.state is StepState.DONE and step.data["to"] == str(home / "Desktop" / "cv (2).pdf")
    assert (home / "Desktop" / "cv.pdf").read_text() == "another"
    assert (home / "Documents" / "cv.pdf").read_text() == "one"


# -- where ------------------------------------------------------------------------------------


async def test_outside_the_users_folder_a_change_is_shown_first_unless_the_user_gave_full_access(
    free: Nexus, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    plan = Plan(id="p", conversation="c", request="r", language=Language.ENGLISH, origin=Origin(), created_at=stamp())
    step = free.planner.step(plan, "s1", "files.write", {"path": str(elsewhere / "a.txt"), "text": "a"}, [])
    assert step.decision == "allow", "full access is for the whole computer"
    page = free.planner.step(
        plan, "s4", "files.write", {"path": str(elsewhere / "a.txt"), "text": "a"}, [], read=frozenset({"outside"})
    )
    assert page.decision == "ask", "and not for what a page may have asked for"
    free.settings.update({"trust": "ask"})
    step = free.planner.step(plan, "s1", "files.write", {"path": str(elsewhere / "a.txt"), "text": "a"}, [])
    assert (step.decision, step.reason) == ("ask", "Outside your own folders")
    free.settings.update({"trust": "full"})
    looked = free.planner.step(plan, "s2", "files.list", {"path": str(elsewhere)}, [])
    assert looked.decision == "allow", "looking changes nothing"
    free.settings.update({"file_roots": [str(elsewhere)]})
    added = free.planner.step(plan, "s3", "files.write", {"path": str(elsewhere / "a.txt"), "text": "a"}, [])
    assert added.decision == "allow", "a folder the user added is their own"


@pytest.mark.skipif(sys.platform == "win32", reason="the folders of the system are named differently there")
async def test_the_folders_of_the_system_are_read_and_never_written(free: Nexus) -> None:
    # On a Mac this folder is a link to another one of the system.
    assert free.box.places.locate("/etc/hostname") == Path("/etc/hostname").resolve()
    with pytest.raises(Forbidden, match="This is a folder of the system"):
        free.box.places.locate("/etc/hostname", change=True)
    step = await use(free, "files.write", path="/usr/local/bin/tool", text="x")
    assert (step.state, step.error) == (StepState.REFUSED, "This is a folder of the system.")


@pytest.mark.parametrize(
    "said",
    ["~/.ssh/config", ".aws/credentials", "Documents/project/.git/config", "Documents/server.pem", ".config/app/x"],
)
def test_what_can_hold_keys_is_closed_wherever_it_lies(nexus: Nexus, said: str) -> None:
    with pytest.raises(Forbidden, match="keys or private data"):
        nexus.box.places.locate(said)


def test_a_private_name_deeper_down_is_an_ordinary_folder(nexus: Nexus, home: Path) -> None:
    """`Library` at the top of the user's folder is program data. A folder of books in Documents is not."""
    assert nexus.box.places.locate("Documents/Library/book.txt") == home / "Documents" / "Library" / "book.txt"
    with pytest.raises(Forbidden):
        nexus.box.places.locate("Library/Keychains/login.keychain")


def test_nexus_does_not_touch_its_own_records(nexus: Nexus) -> None:
    with pytest.raises(Forbidden, match="its own records"):
        nexus.box.places.locate(str(nexus.paths.data / "nexus.db"))


# -- a command line ---------------------------------------------------------------------------


async def test_a_command_runs_where_it_is_told_and_its_output_comes_back(free: Nexus, home: Path) -> None:
    step = await use(free, "shell.run", command="echo 'hello from nexus'", folder="documents")
    assert step.state is StepState.DONE
    assert step.told.startswith("exit code 0\n") and "hello from nexus" in step.told
    assert step.evidence[0].label == "The command ended without an error"
    assert step.scope == f"shell:{home / 'Documents'}"


async def test_a_command_that_fails_is_a_step_that_failed_with_its_output(free: Nexus) -> None:
    step = await use(free, "shell.run", command="echo before; exit 3")
    assert step.state is StepState.FAILED
    assert (step.error or "").startswith("The command ended with error 3")
    assert "exit code 3" in step.told and "before" in step.told


async def test_a_command_that_takes_too_long_is_stopped_with_its_children(free: Nexus) -> None:
    step = await use(free, "shell.run", command="sleep 30", timeout=1)
    assert step.state is StepState.FAILED
    assert (step.error or "").startswith("The command was stopped after 1 seconds.")
    assert [run for run in free.supervisor.runs if run.alive] == []


async def test_a_program_that_keeps_running_is_started_and_left_running(free: Nexus) -> None:
    step = await use(free, "shell.run", command="sleep 30", background=True)
    assert (step.state, step.evidence[0].label) == (StepState.DONE, "It is still running")
    assert len([run for run in free.supervisor.runs if run.alive]) == 1
    await free.supervisor.stop_all()


async def test_a_command_about_nexus_own_records_does_not_run(free: Nexus) -> None:
    step = await use(free, "shell.run", command=f"cat {free.paths.data / 'nexus.db'}")
    assert (step.state, step.error) == (StepState.REFUSED, "NEXUS does not edit its own records")


async def test_a_command_that_only_looks_runs_where_every_change_is_asked(nexus: Nexus) -> None:
    plan = Plan(
        id="p", conversation="c", request="r", language=Language.ENGLISH, origin=Origin(by="model"), created_at=stamp()
    )
    looks = nexus.planner.step(plan, "s1", "shell.run", {"command": "git status"}, [])
    changes = nexus.planner.step(plan, "s2", "shell.run", {"command": "git commit -m x"}, [])
    assert (looks.decision, changes.decision) == ("allow", "ask")


# -- a script ---------------------------------------------------------------------------------


async def test_a_script_prints_its_answer_and_leaves_nothing_behind(free: Nexus, home: Path) -> None:
    step = await use(free, "code.run", code="print(round(2340 * 0.17, 2))")
    assert step.state is StepState.DONE and step.told == "exit code 0\n397.8"
    assert list((home / "Documents" / "NEXUS" / "scratch").iterdir()) == []


@pytest.mark.parametrize("tool", ["files.move", "files.copy"])
async def test_a_new_name_alone_stays_in_the_folder_the_file_is_in(free: Nexus, home: Path, tool: str) -> None:
    """Two real models renamed a file of the desktop to `final.txt`, and it was moved to the user's folder."""
    (home / "Desktop" / "old-draft.txt").write_text("x")
    step = await use(free, tool, path="Desktop/old-draft.txt", destination="final.txt")
    assert step.state is StepState.DONE and (home / "Desktop" / "final.txt").is_file()
    assert not (home / "final.txt").exists()
    # A folder of the user's is still that folder, whatever it is called.
    (home / "Holidays").mkdir()
    for place in ("Holidays", "documents"):
        step = await use(free, tool, path="Desktop/final.txt", destination=place)
        assert step.state is StepState.DONE
        (home / "Desktop" / "final.txt").write_text("x")
    assert (home / "Holidays" / "final.txt").is_file() and (home / "Documents" / "final.txt").is_file()


async def test_a_file_that_is_there_already_is_not_moved_and_called_something_else(free: Nexus, home: Path) -> None:
    """A real model renamed two photos by moving them to the folder they were in, and one became `photo (2).jpg`."""
    (home / "Downloads" / "photo.jpg").write_bytes(b"x")
    step = await use(free, "files.move", path="Downloads/photo.jpg", destination="Downloads")
    assert step.state is StepState.FAILED and "give its new name as `name`" in str(step.error)
    assert [path.name for path in (home / "Downloads").iterdir()] == ["photo.jpg"]
    for name in ("holiday-photo.jpg", "sea"):
        step = await use(free, "files.move", path=str(next((home / "Downloads").iterdir())), name=name)
        assert step.state is StepState.DONE
    assert [path.name for path in (home / "Downloads").iterdir()] == ["sea.jpg"], "a new name keeps the ending"
    step = await use(free, "files.move", path="Downloads/sea.jpg", destination="Desktop", name="sea-2.jpg")
    assert (home / "Desktop" / "sea-2.jpg").is_file()


async def test_many_files_are_moved_in_one_step_and_come_back(free: Nexus, home: Path) -> None:
    downloads, pictures = home / "Downloads", home / "Pictures"
    for name in ("a.jpg", "b.PNG", "invoice.pdf", "setup.exe"):
        (downloads / name).write_bytes(b"x")
    step = await use(free, "files.move", path="Downloads", destination="Pictures", only="images")
    assert step.state is StepState.DONE and "a.jpg, b.PNG" in step.told
    assert sorted(path.name for path in downloads.iterdir()) == ["invoice.pdf", "setup.exe"]
    assert sorted(path.name for path in pictures.iterdir()) == ["a.jpg", "b.PNG"]
    await free.registry.get("files.move").undo(step.data["undo"], free.box)
    assert len(list(downloads.iterdir())) == 4
    copied = await use(free, "files.copy", path="Downloads", destination="Documents/bills", only="*.pdf, exe")
    assert copied.state is StepState.DONE and len(list((home / "Documents" / "bills").iterdir())) == 2
    await free.registry.get("files.copy").undo(copied.data["undo"], free.box)
    assert list((home / "Documents" / "bills").iterdir()) == [] and len(list(downloads.iterdir())) == 4
    none = await use(free, "files.move", path="Downloads", destination="Music", only="music")
    assert none.state is StepState.FAILED and "There is no such file" in str(none.error)


async def test_many_files_are_renamed_in_one_step(free: Nexus, home: Path) -> None:
    for name in ("b.jpg", "a.jpg", "c.png", "notes.txt"):
        (home / "Pictures").mkdir(exist_ok=True)
        (home / "Pictures" / name).write_bytes(b"x")

    def there() -> list[str]:
        return sorted(path.name for path in (home / "Pictures").iterdir())

    step = await use(free, "files.move", path="Pictures", destination="Pictures", only="images")
    assert step.state is StepState.FAILED and "with a star for the old name" in str(step.error)
    step = await use(free, "files.move", path="Pictures", only="images", name="holiday-*")
    assert step.state is StepState.DONE
    assert there() == ["holiday-a.jpg", "holiday-b.jpg", "holiday-c.png", "notes.txt"]
    await use(free, "files.move", path="Pictures", only="*.jpg", name="trip.jpg", destination="Pictures")
    assert there() == ["holiday-c.png", "notes.txt", "trip-1.jpg", "trip-2.jpg"]
    await use(free, "files.move", path="Pictures", only="trip-1.jpg", name="best.jpg")
    assert there() == ["best.jpg", "holiday-c.png", "notes.txt", "trip-2.jpg"]
    step = await use(free, "files.move", path="Pictures", only="*.jpg", name="../x-*")
    assert step.state is StepState.FAILED and len(there()) == 4


@pytest.mark.parametrize(
    ("name", "names"),
    [
        ("trip-1.jpg", ["trip-1.jpg", "trip-2.jpg"]),
        ("photo 01", ["photo 01.jpg", "photo 02.jpg"]),
        ("trip 2026", ["trip 2026-1.jpg", "trip 2026-2.jpg"]),
        ("trip-11", ["trip-11-1.jpg", "trip-11-2.jpg"]),
    ],
)
async def test_the_name_of_the_first_counts_on(free: Nexus, home: Path, name: str, names: list[str]) -> None:
    folder = home / "Pictures"
    folder.mkdir(exist_ok=True)
    for picture in ("b.jpg", "a.jpg"):
        (folder / picture).write_text(picture)
    assert (await use(free, "files.move", path="Pictures", only="*.jpg", name=name)).state is StepState.DONE
    assert [(folder / new).read_text() for new in names] == ["a.jpg", "b.jpg"]


async def test_a_folder_is_packed_into_a_zip(free: Nexus, home: Path) -> None:
    (home / "Documents" / "shop" / "src").mkdir(parents=True)
    (home / "Documents" / "shop" / "src" / "app.py").write_text("print(1)")
    (home / "Documents" / "shop" / ".env").write_text("KEY=1")
    step = await use(free, "files.copy", path="Documents", destination="Desktop/documents.zip")
    assert step.state is StepState.DONE and "Packed 1 files" in step.told
    with zipfile.ZipFile(home / "Desktop" / "documents.zip") as held:
        # What holds keys is in no zip that somebody may send on.
        assert held.namelist() == ["Documents/shop/src/app.py"]
    await free.registry.get("files.copy").undo(step.data["undo"], free.box)
    assert list((home / "Desktop").iterdir()) == [] and (home / "Documents" / "shop" / ".env").is_file()
    step = await use(free, "files.copy", path="Documents/shop/src", destination="Desktop", zip=True)
    assert step.state is StepState.DONE and zipfile.is_zipfile(home / "Desktop" / "src.zip")
    (home / "Documents" / "empty").mkdir()
    step = await use(free, "files.copy", path="Documents/empty", destination="Desktop/empty.zip")
    assert step.state is StepState.FAILED and not (home / "Desktop" / "empty.zip").exists()


async def test_a_whole_personal_folder_stays_where_it_is(free: Nexus, home: Path) -> None:
    """Asked for the photos in Downloads, a real model moved Downloads into Pictures, and all that was in it."""
    (home / "Downloads" / "a.jpg").write_bytes(b"x")
    for folder in ("Downloads", str(home)):
        step = await use(free, "files.move", path=folder, destination="Pictures")
        assert step.state is StepState.FAILED and "stays where it is" in str(step.error)
    assert (home / "Downloads" / "a.jpg").is_file()


async def test_a_folder_where_nothing_matches_says_what_it_holds(free: Nexus, home: Path) -> None:
    for name in ("march.txt", "april.txt"):
        (home / "Documents" / name).write_text("12")
    step = await use(free, "files.list", path="Documents", pattern="*.pdf")
    assert "Nothing here matches *.pdf. What is here: april.txt, march.txt." in step.told


async def test_a_list_can_begin_with_the_biggest_or_the_newest(free: Nexus, home: Path) -> None:
    (home / "Documents" / "deep" / "er").mkdir(parents=True)
    for name, size, age in (("a.txt", 10, 0), ("deep/b.bin", 9000, 500), ("deep/er/c.zip", 400, 50)):
        path = home / "Documents" / name
        path.write_bytes(b"x" * size)
        os.utime(path, (time.time() - age, time.time() - age))
    for sort, first in (("size", ["b.bin", "c.zip", "a.txt"]), ("date", ["a.txt", "c.zip", "b.bin"])):
        step = await use(free, "files.list", path="Documents", deep=True, sort=sort)
        assert [Path(line.split("  ")[0]).name for line in step.told.splitlines()[1:]] == first


async def test_a_file_does_not_lose_its_ending_to_a_folder_that_is_not_there(free: Nexus, home: Path) -> None:
    (home / "Pictures").mkdir(exist_ok=True)
    (home / "Pictures" / "sea.jpg").write_bytes(b"x")
    step = await use(free, "files.move", path="Pictures/sea.jpg", destination="Pictures/Holidays")
    assert step.state is StepState.FAILED and "Make it first with files.folder" in str(step.error)
    assert (home / "Pictures" / "sea.jpg").is_file()
    step = await use(free, "files.move", path="Pictures/sea.jpg", destination="Pictures/README")
    assert step.state is StepState.DONE


async def test_a_command_that_misses_a_file_says_where_it_ran(free: Nexus, home: Path) -> None:
    """Two real models ran `python Documents/words.py notes.txt`, read “not found” and gave up."""
    (home / "Documents" / "notes.txt").write_text("a b c")
    script = "import sys\ntry:\n    open('notes.txt')\nexcept OSError:\n    print('notes.txt introuvable')"
    for step in (
        await use(free, "shell.run", command=f"{PYTHON} -c \"open('notes.txt')\""),
        await use(free, "code.run", code="open('notes.txt')"),
        await use(free, "code.run", code=script),
    ):
        assert f"It ran in {home}" in step.told and str(home / "Documents" / "notes.txt") in step.told
        # It is said to whoever wrote the command. The user reads what the program said.
        assert "It ran in" not in f"{step.error} {step.data['output']}"
    beside = await use(free, "shell.run", command=f"{PYTHON} -c \"open('Documents/notes.txt')\"", folder="Documents")
    assert "and notes.txt is right there: name it without a folder" in beside.told
    assert "It ran in" not in (await use(free, "shell.run", command="echo hello")).told


async def test_a_script_that_misses_a_module_is_told_whose_it_is(free: Nexus, home: Path) -> None:
    shop = home / "Documents" / "shop"
    shop.mkdir(parents=True)
    (shop / "calc.py").write_text("total = sum")
    code = "from calc import total\nprint(total([1, 2]))"
    step = await use(free, "code.run", code=code)
    assert step.state is StepState.FAILED and f"calc.py is in {shop}. Call shell_run now" in step.told
    assert "calc.py is in" not in str(step.error)
    step = await use(free, "code.run", code="import no_such_library_at_all")
    assert "import only what Python has" in step.told


async def test_a_script_begins_where_every_other_tool_does(free: Nexus, home: Path) -> None:
    """Two real models wrote `open('Documents/budget.csv')`, as they do for every other tool, and it was not there."""
    (home / "Documents" / "budget.csv").write_text("rent,3200\nfood,2049\n")
    code = "print(sum(int(line.split(',')[1]) for line in open('Documents/budget.csv')))"
    assert (await use(free, "code.run", code=code)).told == "exit code 0\n5249"


async def test_a_script_with_a_mistake_says_which(free: Nexus) -> None:
    step = await use(free, "code.run", code="print(1/0)")
    assert step.state is StepState.FAILED and "ZeroDivisionError" in step.told


async def test_a_script_runs_on_a_computer_that_has_no_python(free: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    """The installed NEXUS brings one along. Only a script that needs more than the standard library asks for yours."""
    asked: list[list[str]] = []

    async def call(argv: list[str], limit: float = 30) -> tuple[int, str]:
        asked.append(argv)
        # What a new Windows says for `python`, which is a door to the Store.
        return (9009, "Python was not found; run without arguments to install from the Microsoft Store")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(Path("/service/nexus-service.exe")))
    monkeypatch.setattr(free.box.host, "call", call, raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    ours = str(Path("/service/nexus-python.exe"))
    assert await shell._python("import csv, json\nfrom statistics import mean\nprint(mean([1, 2]))", free.box) == ours
    assert asked == []
    assert await shell._python("import pandas as pd", free.box) == ours
    assert [argv[0] for argv in asked] == ["/bin/python", "/bin/python3", "/bin/py"]

    async def real(argv: list[str], limit: float = 30) -> tuple[int, str]:
        return (0, "Python 3.12.4") if argv[0] == "/bin/py" else (9009, "Python was not found")

    monkeypatch.setattr(free.box.host, "call", real, raising=False)
    assert await shell._python("from pandas.core import frame", free.box) == "/bin/py"


def test_the_python_that_comes_with_nexus_runs_a_script_like_any_other(tmp_path: Path) -> None:
    beside = Path(__file__).parents[1] / "packaging" / "script.py"

    def run(code: str) -> subprocess.CompletedProcess[str]:
        script = tmp_path / "run.py"
        script.write_text(code, encoding="utf-8")
        return subprocess.run([sys.executable, str(beside), str(script)], capture_output=True, text=True, check=False)

    fine = run("import sys\nif __name__ == '__main__':\n    print(len(sys.argv), 6 * 7)\n    exit(3)")
    assert (fine.returncode, fine.stdout) == (3, "1 42\n")
    wrong = run("def half(n):\n    return n / 0\nhalf(4)")
    assert wrong.returncode == 1 and wrong.stderr.strip().endswith("ZeroDivisionError: division by zero")
    # Whoever wrote the script reads where it went wrong, and nothing about how it was started.
    assert "line 2, in half" in wrong.stderr and "script.py" not in wrong.stderr and "runpy" not in wrong.stderr
    assert "SyntaxError" in run("print('a'").stderr


async def test_a_script_that_deletes_is_asked_about_like_a_command(nexus: Nexus) -> None:
    nexus.settings.update({"trust": "full"})
    plan = Plan(
        id="p", conversation="c", request="r", language=Language.ENGLISH, origin=Origin(by="model"), created_at=stamp()
    )
    step = nexus.planner.step(plan, "s1", "code.run", {"code": "import shutil\nshutil.rmtree('build')"}, [])
    assert (step.decision, step.reason) == ("ask", "Cannot be undone")
    assert "It deletes something for good" in step.scope_label


# -- the clock and the clipboard ------------------------------------------------------------------


async def test_the_time_in_another_city(free: Nexus) -> None:
    here = await use(free, "time.now")
    there = await use(free, "time.now", place="Tokyo")
    assert here.data["zone"] == "here" and there.data["zone"] == "Asia/Tokyo"
    assert there.data["iso"].endswith("+09:00")
    nowhere = await use(free, "time.now", place="Atlantis")
    assert nowhere.state is StepState.FAILED and "does not know the time zone of Atlantis" in (nowhere.error or "")


async def test_the_date_is_said_in_the_language_of_the_question(free: Nexus) -> None:
    step = await use(free, "time.now", about="date")
    fact = step.data["facts"][0]
    english, french, darija = (say(fact["key"], language, **fact["values"]) for language in Language)
    assert english.startswith("Today is ") and french.startswith("Nous sommes le ") and darija.startswith("Had nhar ")
    assert english.split()[-1] == french.split()[-1] == darija.split()[-1], "the same year"


async def test_the_clipboard_is_read_written_and_checked(free: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    held = ["copied before"]

    async def read() -> str:
        return held[0]

    async def write(text: str) -> None:
        held[0] = text

    monkeypatch.setattr(clipboard, "read", read)
    monkeypatch.setattr(clipboard, "write", write)
    assert (await use(free, "clipboard.read")).told == "copied before"
    put = await use(free, "clipboard.write", text="for later")
    assert (put.state, held[0], put.evidence[0].label) == (StepState.DONE, "for later", "The clipboard holds the text")
    held[0] = "password: hunter2hunter2"
    secret = await use(free, "clipboard.read")
    assert secret.state is StepState.FAILED and "hunter2" not in secret.told
    assert (secret.error or "").startswith("What was copied looks like a password")


async def test_the_screen_is_not_read_unless_that_was_turned_on(free: Nexus) -> None:
    step = await use(free, "screen.read")
    assert (step.state, step.error) == (StepState.REFUSED, "Screen reading is off. Turn it on in Settings")


async def test_a_task_that_is_cancelled_takes_its_command_with_it(free: Nexus) -> None:
    work = asyncio.create_task(use(free, "shell.run", command="sleep 30"))
    for _ in range(300):
        if any(run.alive for run in free.supervisor.runs):
            break
        await asyncio.sleep(0.01)
    plan = free.runner.active[0]
    await free.runner.cancel(plan.id)
    step = await work
    assert step.state is StepState.CANCELLED
    assert [run for run in free.supervisor.runs if run.alive] == []


_GUESSES = (
    [r"C:\Users\Someone\Desktop\todo.txt", r"C:\Users\Desktop\todo.txt", r"C:\Users\someone\desktop\todo.txt"]
    if sys.platform == "win32"
    else [
        "/home/Desktop/todo.txt",
        "/home/user/Desktop/todo.txt",
        "/Users/someone/Desktop/todo.txt",
        "/home/user/desktop/todo.txt",
    ]
)


@pytest.mark.parametrize("guessed", _GUESSES)
def test_a_guess_at_the_users_folder_lands_in_the_real_one(nexus: Nexus, home: Path, guessed: str) -> None:
    """A model does not always remember where the user's folder is. It still means the user's Desktop."""
    assert nexus.box.places.locate(guessed) == home / "Desktop" / "todo.txt"


def test_a_real_place_outside_the_users_folder_stays_what_it_is(nexus: Nexus, tmp_path: Path) -> None:
    (tmp_path / "Desktop").mkdir()
    assert nexus.box.places.locate(str(tmp_path / "Desktop" / "a.txt")) == tmp_path / "Desktop" / "a.txt"
    elsewhere = Path("D:/data/Documents/a.txt" if sys.platform == "win32" else "/srv/data/Documents/a.txt")
    assert nexus.box.places.locate(str(elsewhere)) == elsewhere


@pytest.mark.parametrize(
    ("code", "printed"),
    [
        ("2340 * 0.17", "397.8"),
        ("total = 0\nfor n in (3200, 1400, 350, 299):\n    total += n\ntotal", "5249"),
        ("print('once')", "once"),
        ("x = 5", "(it printed nothing)"),
        ("[n * n\n for n in range(4)]", "[0, 1, 4, 9]"),
    ],
)
async def test_a_script_that_ends_on_a_value_shows_it(free: Nexus, code: str, printed: str) -> None:
    """A model writes `2340 * 0.17` as it would at a prompt. Shown nothing, it would make the number up."""
    step = await use(free, "code.run", code=code)
    assert step.state is StepState.DONE and step.told == f"exit code 0\n{printed}"


# -- the computer itself ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("topic", "said"),
    [
        ("memory", r"Memory is \d+% full, [\d.]+ GB of [\d.]+ GB are free"),
        ("network", r"The address of this computer on it is (?:\d+\.\d+\.\d+\.\d+|–)\."),
        ("uptime", r"has been on for \d+ h \d+ min"),
        ("system", r"This computer runs \w+.* on .+, with [\d.]+ GB of memory"),
    ],
)
async def test_the_computer_says_what_it_is_and_how_it_does(free: Nexus, topic: str, said: str) -> None:
    """Asked how much memory there is, NEXUS said how much was free. Asked for its address, how fast the network was."""
    step = await use(free, "machine.report", topic=topic)
    assert re.search(said, result_of(step))
