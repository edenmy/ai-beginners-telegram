"""Daily AI-for-beginners post to a Telegram channel, as an image card.

Claude writes structured content, card.py renders it to a PNG, and the bot
sends it with a short caption. Topics are kept in history.json to avoid repeats.
"""
import datetime as dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import anthropic
import requests

from card import render_card

HISTORY_FILE = Path(__file__).parent / "history.json"
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
RECENT_TOPICS = 120
CAPTION_LIMIT = 1024
DRY_RUN = os.environ.get("DRY_RUN") == "1"

PROMPT = """You write a daily image post for a Hebrew Telegram channel about AI for absolute beginners.
The reader has zero technical background. Use simple, friendly Hebrew. No emojis inside the card fields.

Pick ONE topic that is not in this list of previous topics:
{past_topics}

Return ONLY valid JSON, no code fences, with these fields:
- "topic": short topic name in English (for de-duplication)
- "title": Hebrew headline, max 7 words, may end with a question mark
- "subtitle": one Hebrew sentence that explains the idea simply, max 18 words
- "points": exactly 3 Hebrew points, each one short line, max 9 words each
- "tip": one practical thing the reader can try today, max 25 words
- "caption": 1-2 short Hebrew sentences to post under the image, up to 1 emoji, no hashtags, no links"""


def load_history() -> list[dict]:
    if HISTORY_FILE.exists():
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    return []


def save_history(history: list[dict]) -> None:
    HISTORY_FILE.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def generate_post(past_topics: list[str]) -> dict:
    client = anthropic.Anthropic()
    topics_text = "\n".join(f"- {t}" for t in past_topics) or "- (none yet)"
    msg = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        messages=[{"role": "user", "content": PROMPT.format(past_topics=topics_text)}],
    )
    raw = "".join(b.text for b in msg.content if b.type == "text").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    data = json.loads(raw)
    required = ("topic", "title", "subtitle", "points", "tip", "caption")
    if any(not data.get(k) for k in required) or len(data["points"]) < 3:
        raise ValueError(f"Bad model output: {raw[:300]}")
    return data


def send_photo(image_path: str, caption: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    channel = os.environ["TELEGRAM_CHANNEL"]
    with open(image_path, "rb") as f:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendPhoto",
            data={"chat_id": channel, "caption": caption[:CAPTION_LIMIT]},
            files={"photo": ("card.png", f, "image/png")},
            timeout=60,
        )
    if not resp.ok:
        sys.exit(f"Telegram error {resp.status_code}: {resp.text}")


def main() -> None:
    history = load_history()
    past = [h["topic"] for h in history[-RECENT_TOPICS:]]
    data = generate_post(past)

    out_dir = Path(os.environ.get("CARD_DIR", tempfile.gettempdir()))
    out_dir.mkdir(parents=True, exist_ok=True)
    image = render_card(data, str(out_dir / "card.png"))

    if DRY_RUN:
        print(f"[DRY RUN] topic: {data['topic']}\n")
        print(json.dumps(data, ensure_ascii=False, indent=2))
        print(f"\nImage: {image}")
        return

    send_photo(image, data["caption"])
    history.append({"date": dt.date.today().isoformat(), "topic": data["topic"]})
    save_history(history)
    print(f"Posted: {data['topic']}")


if __name__ == "__main__":
    main()
