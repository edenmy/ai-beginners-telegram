"""Draft -> owner review in a private Telegram chat -> publish.

Each scheduled run (or a manual run) does one of:
- No draft today and today's random slot reached: create a draft and DM it to the owner.
- A draft is waiting: listen for the owner's buttons/replies for up to LISTEN_MINUTES.

Buttons: publish, replace with another story, improve (owner writes what to change), skip today.
State lives in state.json, committed back to the repo by the workflow.
"""
import datetime as dt
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

import requests

from card import render_card
from post import TZ, improve, load_history, make_learn, make_news, save_history
from slot import day_end, should_post

ROOT = Path(__file__).parent
STATE_FILE = ROOT / "state.json"
STATUS_DIR = ROOT / "status"
LISTEN_MINUTES = int(os.environ.get("LISTEN_MINUTES", "330"))
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = os.environ["TELEGRAM_CHANNEL"]
OWNER = int(os.environ["OWNER_CHAT_ID"])
API = f"https://api.telegram.org/bot{TOKEN}"
CAPTION_LIMIT = 1024

KEYBOARD = {"inline_keyboard": [
    [{"text": "✅ לפרסם", "callback_data": "publish"}],
    [{"text": "🔄 ידיעה אחרת", "callback_data": "replace"},
     {"text": "✏️ לשפר", "callback_data": "improve"}],
    [{"text": "⏭️ לדלג היום", "callback_data": "skip"}],
]}


# ---------- Telegram ----------
def tg(method: str, **params) -> dict:
    """Call the Bot API, retrying network errors (Telegram resets idle connections)."""
    files = params.pop("files", None)
    for attempt in range(5):
        try:
            if files:
                for _, f in files.values():
                    f.seek(0)
                resp = requests.post(f"{API}/{method}", data=params, files=files, timeout=90)
            else:
                resp = requests.post(f"{API}/{method}", json=params, timeout=90)
            body = resp.json()
            break
        except (requests.RequestException, ValueError) as exc:
            print(f"Telegram {method} network error ({exc}), retry {attempt + 1}")
            time.sleep(3 * (attempt + 1))
    else:
        raise RuntimeError(f"Telegram {method} failed after retries")
    if not body.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {body}")
    return body["result"]


def send_photo(chat, image: Path, caption: str, keyboard: dict | None = None) -> dict:
    data = {"chat_id": chat, "caption": caption[:CAPTION_LIMIT]}
    if keyboard:
        data["reply_markup"] = json.dumps(keyboard)
    with open(image, "rb") as f:
        return tg("sendPhoto", files={"photo": ("card.png", f)}, **data)


def say(text: str, **extra) -> dict:
    return tg("sendMessage", chat_id=OWNER, text=text, **extra)


def drop_buttons(state: dict) -> None:
    if state.get("draft_msg_id"):
        try:
            tg("editMessageReplyMarkup", chat_id=OWNER, message_id=state["draft_msg_id"],
               reply_markup={"inline_keyboard": []})
        except RuntimeError:
            pass


# ---------- state ----------
def load_state() -> dict:
    return json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------- drafts ----------
def render(data: dict, day: dt.date) -> tuple[Path, Path]:
    out = Path(os.environ.get("CARD_DIR", tempfile.gettempdir()))
    out.mkdir(parents=True, exist_ok=True)
    card = Path(render_card(data, str(out / "card.png"), day=day))
    status = Path(render_card(data, str(out / "status.png"), status=True, day=day))
    return card, status


def new_draft(state: dict, history: list[dict]) -> None:
    exclude = set(state.get("excluded_urls", []))
    data = make_news(history, exclude) or make_learn(history)
    show_draft(state, data, "טיוטה להיום")


def show_draft(state: dict, data: dict, header: str) -> None:
    drop_buttons(state)
    day = dt.date.fromisoformat(state["date"])
    card, _ = render(data, day)
    caption = f"📝 {header}\n\n{data['caption']}"
    msg = send_photo(OWNER, card, caption, KEYBOARD)
    state.update(status="pending", data=data, draft_msg_id=msg["message_id"])
    save_state(state)
    print(f"Draft sent: {data['topic']}")


def publish(state: dict, history: list[dict]) -> None:
    data = state["data"]
    day = dt.date.fromisoformat(state["date"])
    card, status = render(data, day)
    send_photo(CHANNEL, card, data["caption"])
    STATUS_DIR.mkdir(exist_ok=True)
    shutil.copy(status, STATUS_DIR / "latest.png")
    entry = {"date": state["date"], "topic": data["topic"]}
    if data.get("url"):
        entry["url"] = data["url"]
    history.append(entry)
    save_history(history)
    drop_buttons(state)
    state["status"] = "published"
    save_state(state)
    say("✅ פורסם בערוץ")
    print(f"Published: {data['topic']}")


# ---------- handling owner input ----------
def handle(update: dict, state: dict, history: list[dict]) -> bool:
    """Return True when today's flow is finished."""
    cq = update.get("callback_query")
    if cq:
        if cq["from"]["id"] != OWNER:
            return False
        tg("answerCallbackQuery", callback_query_id=cq["id"])
        if state.get("status") not in ("pending", "awaiting_feedback"):
            return False
        action = cq.get("data")
        if action == "publish":
            publish(state, history)
            return True
        if action == "replace":
            if state["data"].get("url"):
                state.setdefault("excluded_urls", []).append(state["data"]["url"])
            say("🔄 מחפש ידיעה אחרת...")
            new_draft(state, history)
        elif action == "improve":
            state["status"] = "awaiting_feedback"
            save_state(state)
            say("✏️ כתוב לי מה לשנות, למשל כותרת קצרה יותר או הסבר פשוט יותר",
                reply_markup={"force_reply": True})
        elif action == "skip":
            drop_buttons(state)
            state["status"] = "skipped"
            save_state(state)
            say("⏭️ דילגתי, היום לא יתפרסם כלום")
            return True
        return False

    msg = update.get("message")
    if msg and msg.get("chat", {}).get("id") == OWNER and msg.get("text"):
        if state.get("status") == "awaiting_feedback":
            say("✏️ משפר...")
            show_draft(state, improve(state["data"], msg["text"]), "טיוטה משופרת")
        elif state.get("status") == "pending":
            say("כדי לשנות את הטיוטה, לחץ קודם על ✏️ לשפר")
    return False


def listen(state: dict, history: list[dict]) -> None:
    deadline = min(time.time() + LISTEN_MINUTES * 60, day_end(dt.datetime.now(TZ)).timestamp())
    while time.time() < deadline:
        updates = tg("getUpdates", offset=state.get("offset", 0), timeout=50,
                     allowed_updates=["message", "callback_query"])
        for u in updates:
            state["offset"] = u["update_id"] + 1
            save_state(state)
            try:
                if handle(u, state, history):
                    return
            except Exception as exc:  # noqa: BLE001 - keep listening, tell the owner
                print(f"Error handling update: {exc}")
                try:
                    say("⚠️ משהו השתבש, נסה שוב")
                except RuntimeError:
                    pass
    print("Listening window ended, will continue on the next run")


def main() -> None:
    now = dt.datetime.now(TZ)
    today = now.date().isoformat()
    force = os.environ.get("FORCE_DRAFT") == "1"
    state, history = load_state(), load_history()

    if state.get("date") != today:
        if state.get("status") in ("pending", "awaiting_feedback"):
            drop_buttons(state)
            say("⌛ הטיוטה הקודמת פגה ולא פורסמה")
            state["status"] = "expired"
            save_state(state)
        if not force:
            ok, why = should_post(now)
            print(why)
            if not ok:
                return
        state = {"date": today, "offset": state.get("offset", 0)}
        new_draft(state, history)
    elif state.get("status") in ("published", "skipped"):
        if not force:
            print(f"Today is already {state['status']}")
            return
        state = {"date": today, "offset": state.get("offset", 0)}
        new_draft(state, history)
    elif force and state.get("status") not in ("pending", "awaiting_feedback"):
        new_draft(state, history)

    listen(state, history)


if __name__ == "__main__":
    main()
