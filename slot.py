"""Decide if a scheduled run should post now. Stdlib only, so it runs before installing deps.

Each day gets a random-looking but stable hour in Israel time. Fridays end early (Shabbat).
Prints should_post=true/false and appends it to $GITHUB_OUTPUT when present.
"""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Jerusalem")
WINDOW = (8, 20)          # Sun-Thu, inclusive hours
FRIDAY_WINDOW = (8, 12)   # Friday, before Shabbat
LAST_HOUR = 21            # no drafts or listening from 21:00 (Friday: from 14:00)
HISTORY = Path(__file__).parent / "history.json"
STATE = Path(__file__).parent / "state.json"


def todays_slot(day: dt.date) -> int:
    lo, hi = FRIDAY_WINDOW if day.weekday() == 4 else WINDOW
    h = int(hashlib.sha256(day.isoformat().encode()).hexdigest(), 16)
    return lo + h % (hi - lo + 1)


def day_end(now: dt.datetime) -> dt.datetime:
    """When listening for the owner's answer stops for the day."""
    end_hour = 14 if now.weekday() == 4 else LAST_HOUR
    return now.replace(hour=end_hour, minute=0, second=0, microsecond=0)


def should_post(now: dt.datetime | None = None) -> tuple[bool, str]:
    now = now or dt.datetime.now(TZ)
    if now.weekday() == 5:
        return False, "Saturday, no posts"
    if now.weekday() == 4 and now.hour >= 14:
        return False, "Friday afternoon, Shabbat soon"
    if now.hour >= LAST_HOUR or now.hour < WINDOW[0]:
        return False, f"Outside posting hours, now {now:%H:%M}"
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if state.get("date") == now.date().isoformat():
        if state.get("status") in ("pending", "awaiting_feedback"):
            return True, "Draft waiting for review"
        return False, f"Today is already {state.get('status')}"
    history = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    if any(h.get("date") == now.date().isoformat() for h in history):
        return False, "Already posted today"
    slot = todays_slot(now.date())
    if now.hour < slot:
        return False, f"Not yet: today's slot is {slot:02d}:00, now {now:%H:%M}"
    return True, f"Posting: slot {slot:02d}:00, now {now:%H:%M}"


if __name__ == "__main__":
    ok, why = should_post()
    print(why)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"should_post={'true' if ok else 'false'}\n")
