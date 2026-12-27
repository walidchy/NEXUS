"""The tools a model works with: files, a command line, a script, the clock, the clipboard."""

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

from nexus.application.say import say
from nexus.bootstrap import Nexus
from nexus.domain.clock import new_id, stamp
from nexus.domain.language.types import Language
from nexus.domain.plan import Origin, Plan, Step, StepState
from nexus.infrastructure import clipboard
from nexus.security.places import Forbidden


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
    assert (await use(free, "files.list", path="documents", pattern="*.xyz")).told.endswith("(no match)")


async def test_a_folder_that_is_not_there_says_where_one_with_that_name_is(free: Nexus, home: Path) -> None:
    (home / "Documents" / "invoices").mkdir()
    step = await use(free, "files.list", path="invoices")
    assert step.state is StepState.FAILED
    assert step.error == f"{home / 'invoices'} does not exist. Did you mean {home / 'Documents' / 'invoices'}?"


async def test_a_long_file_is_read_in_parts(free: Nexus, home: Path) -> None:
    (home / "Documents" / "long.txt").write_text("\n".join(f"line {number} " + "x" * 90 for number in range(1, 201)))
    first = await use(free, "files.read", path="Documents/long.txt")
    assert first.told.startswith(f"{home / 'Documents' / 'long.txt'} (lines 1-")
    stopped = int(first.told.rsplit("start=", 1)[1].rstrip(".]"))
    assert f"[{200 - stopped + 1} more lines. Read on with start={stopped}.]" in first.told
    second = await use(free, "files.read", path="Documents/long.txt", start=stopped)
    assert second.told.splitlines()[1].startswith(f"line {stopped} ")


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


async def test_outside_the_users_folder_a_change_is_shown_first_even_with_full_access(
    free: Nexus, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    plan = Plan(id="p", conversation="c", request="r", language=Language.ENGLISH, origin=Origin(), created_at=stamp())
    step = free.planner.step(plan, "s1", "files.write", {"path": str(elsewhere / "a.txt"), "text": "a"}, [])
    assert (step.decision, step.reason) == ("ask", "Outside your own folders")
    looked = free.planner.step(plan, "s2", "files.list", {"path": str(elsewhere)}, [])
    assert looked.decision == "allow", "looking changes nothing"
    free.settings.update({"file_roots": [str(elsewhere)]})
    added = free.planner.step(plan, "s3", "files.write", {"path": str(elsewhere / "a.txt"), "text": "a"}, [])
    assert added.decision == "allow", "a folder the user added is their own"


@pytest.mark.skipif(sys.platform == "win32", reason="the folders of the system are named differently there")
async def test_the_folders_of_the_system_are_read_and_never_written(free: Nexus) -> None:
    assert free.box.places.locate("/etc/hostname").as_posix() == "/etc/hostname"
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


async def test_a_script_with_a_mistake_says_which(free: Nexus) -> None:
    step = await use(free, "code.run", code="print(1/0)")
    assert step.state is StepState.FAILED and "ZeroDivisionError" in step.told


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
