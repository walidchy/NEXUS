"""What stands in the next twenty-four hours, for the dial around the core: reminders, orders at an hour and appointments.

Nothing is asked of the internet for it. A calendar is in it only when it was read a moment ago for somebody who asked about
the day.
"""

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel

from nexus.domain.clock import now, stamp

if TYPE_CHECKING:
    from nexus.application.automations import Automations
    from nexus.application.day import Day
    from nexus.application.reminders import Reminders

# A dial has one place for every minute of a day, so it shows one day and no more.
_ONE_DAY, _MOST = timedelta(hours=24), 24


class Mark(BaseModel):
    at: str
    title: str
    kind: Literal["reminder", "order", "event"]


def ahead(reminders: "Reminders", automations: "Automations", day: "Day", moment: datetime | None = None) -> list[Mark]:
    """The next ones first."""
    moment = moment or now()
    begin, end = stamp(moment), stamp(moment + _ONE_DAY)
    found = [Mark(at=row["due_at"], title=row["title"], kind="reminder") for row in reminders.upcoming()]
    found += [Mark(at=row["next_run"], title=_named(row), kind="order") for row in automations.all() if row["next_run"]]
    here = moment.astimezone()
    found += [
        Mark(at=stamp(event.begins), title=event.title, kind="event")
        for event in day.already_read(here.date(), (here + _ONE_DAY).date())
        if not event.whole_day
    ]
    return sorted((mark for mark in found if begin < mark.at <= end), key=lambda mark: mark.at)[:_MOST]


def _named(automation: dict[str, Any]) -> str:
    """An order that only says something is called by what it says: “Stretch”, and not “Remind me to stretch”."""
    does = [node for node in automation["nodes"] if node["kind"] != "trigger"]
    said = str(does[0]["config"].get("text", "")) if len(does) == 1 and does[0]["kind"] == "notify" else ""
    return said or str(automation["name"])
