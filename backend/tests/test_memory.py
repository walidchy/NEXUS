import json
from datetime import UTC, datetime, timedelta

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.recall import freshness, may_expire, score
from nexus.tools.base import ToolError

NOW = datetime(2026, 12, 24, tzinfo=UTC)


def test_relevance_leads_and_the_rest_decides_ties() -> None:
    today, year = NOW, NOW - timedelta(days=365)
    assert score(1.0, 0.1, year, 0, NOW) > score(0.3, 1.0, today, 50, NOW)
    assert score(0.5, 0.9, today, 0, NOW) > score(0.5, 0.2, today, 0, NOW)
    assert score(0.5, 0.5, today, 0, NOW) > score(0.5, 0.5, year, 0, NOW)
    assert score(0.5, 0.5, today, 10, NOW) > score(0.5, 0.5, today, 0, NOW)
    assert 0 < freshness(year, NOW) < 0.01


def test_only_what_nexus_noted_itself_expires() -> None:
    long_ago = NOW - timedelta(days=1000)
    assert may_expire("episode", 0.3, False, long_ago, NOW, 180)
    assert not may_expire("episode", 0.3, True, long_ago, NOW, 180)
    assert not may_expire("fact", 0.3, False, long_ago, NOW, 180)
    assert not may_expire("episode", 0.3, False, long_ago, NOW, 0)


@pytest.mark.parametrize(
    ("say", "type", "subject", "value"),
    [
        ("postgres runs on port 5433", "preference", "service.postgresql.port", "5433"),
        ("redis est sur le port 6380", "preference", "service.redis.port", "6380"),
        ("when I say the store I mean Shop", "alias", "store", "shop"),
        ("quand je dis la boutique c'est Shop", "alias", "boutique", "shop"),
        ("I prefer tea in the morning", "fact", None, None),
    ],
)
async def test_what_kind_of_memory(
    nexus: Nexus, shop: str, say: str, type: str, subject: str | None, value: str | None
) -> None:
    saved = nexus.memory.learn(say, source="you")
    assert (saved["type"], saved["subject"], saved["value"]) == (type, subject, value)


async def test_another_name_works_in_the_next_order(nexus: Nexus, drive, shop: str) -> None:
    await drive("remember that when I say the store I mean Shop")
    plan = nexus.operator.preview("open the store")
    assert plan.steps[0].params["project"] == "shop"


async def test_a_new_value_replaces_the_old_one(nexus: Nexus) -> None:
    nexus.memory.learn("postgres runs on port 5433", source="you")
    nexus.memory.learn("postgres is on port 5434 now", source="you")
    assert nexus.memory.preference("service.postgresql.port") == "5434"
    assert len(nexus.memory.recall(type="preference")) == 1


async def test_recall_finds_the_right_one(nexus: Nexus, shop: str) -> None:
    for fact in ("The bank closes at four", "Shop is deployed on Fridays", "My sister lives in Rabat"):
        nexus.memory.learn(fact, source="you")
    assert nexus.memory.recall("when do we deploy shop?")[0]["content"] == "Shop is deployed on Fridays"
    reply = await nexus.operator.submit("what do you know about the bank?")
    assert reply.message["text"] == "The bank closes at four"


async def test_credentials_are_refused(nexus: Nexus, drive) -> None:
    with pytest.raises(ValueError, match="not stored"):
        nexus.memory.learn("my password is hunter2", source="you")
    plan = await drive("remember that my password is hunter2")
    assert "does not store those" in plan.steps[0].error
    assert "hunter2" not in plan.model_dump_json()
    assert nexus.memory.recall() == []


async def test_forgetting_shows_what_will_go(nexus: Nexus, drive) -> None:
    nexus.memory.learn("The bank closes at four", source="you")
    nexus.memory.learn("Tea is in the cupboard", source="you")
    assert nexus.operator.preview("forget about the bank").steps[0].scope_label == "The bank closes at four"
    plan = await drive("forget about the bank")
    assert plan.reply == "Done. I forgot one thing."
    assert [row["content"] for row in nexus.memory.recall() if row["type"] == "fact"] == ["Tea is in the cupboard"]


async def test_care(nexus: Nexus) -> None:
    saved = nexus.memory.learn("Tea is in the cupboard", source="you")
    edited = nexus.memory.edit(saved["id"], content="Tea is on the shelf", importance=0.9, pinned=True)
    assert (edited["content"], edited["importance"], edited["pinned"]) == ("Tea is on the shelf", 0.9, True)
    assert nexus.memory.recall("shelf")
    assert json.loads(nexus.memory.export())[0]["content"] == "Tea is on the shelf"
    with pytest.raises(ValueError, match=r"(?i)secret|password|key"):
        nexus.memory.edit(saved["id"], content="token=abcdef123456")
    assert nexus.memory.remove(saved["id"])
    assert nexus.memory.recall("shelf") == []


async def test_what_was_done_is_in_the_history_and_not_in_the_memory(nexus: Nexus, drive) -> None:
    """The memory holds what the user asked NEXUS to remember. What NEXUS did is a plan, and History shows it."""
    await drive("open Spotify")
    assert nexus.memory.recall() == []
    assert [plan.request for plan in nexus.plans.recent(1)] == ["open Spotify"]


async def test_reminders(nexus: Nexus, drive) -> None:
    import asyncio

    plan = await drive("remind me in 20 minutes to check the build")
    assert plan.steps[0].title == "Set a reminder in 20 min"
    assert [row["title"] for row in nexus.reminders.upcoming()] == ["check the build"]
    assert nexus.notifications.recent() == []
    watcher = asyncio.create_task(nexus.reminders.watch())
    async with nexus.bus.subscribe() as queue:
        await drive("remind me in 1 second to stretch")
        async with asyncio.timeout(5):
            while (event := await queue.get()).type != "notification":
                continue
    watcher.cancel()
    assert event.data["title"] == "stretch"


async def test_a_reminder_too_far_away(nexus: Nexus, drive) -> None:
    # A day that somebody names, such as the 5th of June, may be months ahead.
    plan = await drive("remind me in 9000 hours to sleep")
    assert "up to a year ahead" in plan.steps[0].error
    assert ToolError("x").hint is None
