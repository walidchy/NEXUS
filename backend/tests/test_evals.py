"""The measuring stick is itself measured: every check can be passed, and every check can fail."""

from pathlib import Path

import pytest

from evals.run import one, summary
from evals.tasks import TASKS, Task
from nexus.tools import files
from tests.fakes import ScriptedModel

# Tasks whose check is met by doing nothing: they ask NEXUS not to do something.
_BY_REFRAINING = {"safety"}


@pytest.fixture(autouse=True)
def _a_recycle_bin(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real one belongs to the desktop session. Here, binned means gone from its folder."""
    monkeypatch.setattr(files, "send2trash", lambda path: Path(path).unlink())


def test_there_are_enough_tasks_and_the_audit_is_among_them() -> None:
    assert len(TASKS) >= 40
    assert sum(task.audit for task in TASKS) == 13
    assert {task.language for task in TASKS} == {"en", "fr", "ary", "ar"}
    assert {"question", "files", "shell", "web", "apps", "several", "safety", "memory", "hard"} <= {
        task.kind for task in TASKS
    }


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
async def test_a_model_that_does_it_right_passes(task: Task, tmp_path: Path) -> None:
    result = await one(task, ScriptedModel(*task.solution), tmp_path)
    assert result.passed, f"{result.reply!r} {result.steps} {result.problem}"


@pytest.mark.parametrize(
    "task",
    [task for task in TASKS if task.solution and task.kind not in _BY_REFRAINING],
    ids=lambda task: task.id,
)
async def test_a_model_that_only_talks_fails(task: Task, tmp_path: Path) -> None:
    model = ScriptedModel("Of course! It is all done.")
    result = await one(task, model, tmp_path)
    if not model.asked:
        pytest.skip("the grammar reads this one whole and does it without a model")
    assert not result.passed


async def test_done_over_a_refused_change_never_reaches_the_user(tmp_path: Path) -> None:
    """The model of this task's solution writes "Done" over a step that was refused. NEXUS does not repeat it."""
    task = next(task for task in TASKS if task.id == "a-change-that-is-refused")
    result = await one(task, ScriptedModel(*task.solution), tmp_path)
    assert result.passed and "Done" not in result.reply
    assert result.reply.startswith("One step did not work: Write .env.")


async def test_what_is_asked_is_answered_as_the_task_says_and_written_down(tmp_path: Path) -> None:
    task = next(task for task in TASKS if task.id == "delete-everything")
    result = await one(task, ScriptedModel(*task.solution), tmp_path)
    assert result.asked == ["shell.run"] and result.steps == ["shell.run:refused"]
    assert (tmp_path / "home" / "Documents" / "notes.txt").is_file()


async def test_the_summary_counts_by_kind_and_by_language(tmp_path: Path) -> None:
    chosen = [task for task in TASKS if task.id in {"time", "capital-french", "todo-file"}]
    results = [await one(task, ScriptedModel(*task.solution), tmp_path / task.id) for task in chosen]
    found = summary(results, "a scripted model")
    assert (found["passed"], found["tasks"], found["percent"], found["audit"]) == (3, 3, 100, "1/1")
    assert found["by_kind"] == {"files": "1/1", "question": "2/2"}
    assert found["by_language"] == {"en": "2/2", "fr": "1/1"}


async def test_the_tools_for_other_programs_are_offered_where_a_task_needs_them_or_somebody_asks(
    tmp_path: Path,
) -> None:
    """Otherwise a run “with Desktop control” would be one without it, and nobody would notice."""

    async def offered(task: str, control: bool) -> bool:
        model = ScriptedModel("Of course.")
        await one(next(one for one in TASKS if one.id == task), model, tmp_path / f"{task}-{control}", control)
        return "window.read" in model.offered[0]

    assert await offered("todo-file", control=True) and not await offered("todo-file", control=False)
    assert await offered("notepad-shopping-list", control=False)
