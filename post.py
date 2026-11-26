"""Daily AI-for-beginners post to a Telegram channel.

Generates a Hebrew post with Claude, avoids repeating past topics,
publishes via the Telegram Bot API, and records the topic in history.json.
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import anthropic
import requests

HISTORY_FILE = Path(__file__).parent / "history.json"
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
RECENT_TOPICS = 120          # how many past topics to send as "do not repeat"
TELEGRAM_LIMIT = 4096        # Telegram sendMessage max length
DRY_RUN = os.environ.get("DRY_RUN") == "1"

PROMPT = """You write a daily post for a Hebrew Telegram channel about AI for absolute beginners.

Rules:
- Write in simple, friendly Hebrew. Assume the reader has zero technical background.
- One topic only. Explain it simply, with one everyday example and one practical tip the reader can try today.
- Up to 150 words. A short catchy first line. Up to 2 emojis. No hashtags. No links.
- Do not repeat any of these previous topics:
{past_topics}

Return ONLY valid JSON, no code fences:
{{"topic": "<short topic name in English>", "post": "<the full Hebrew post>"}}"""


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
        max_tokens=1200,
        messages=[{"role": "user", "content": PROMPT.format(past_topics=topics_text)}],
    )
    raw = "".join(b.text for b in msg.content if b.type == "text").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)  # strip fences if the model adds them
    data = json.loads(raw)
    if not data.get("topic") or not data.get("post"):
        raise ValueError(f"Bad model output: {raw[:200]}")
    return data


def send_to_telegram(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    channel = os.environ["TELEGRAM_CHANNEL"]
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": channel, "text": text[:TELEGRAM_LIMIT]},
        timeout=30,
    )
    if not resp.ok:
        sys.exit(f"Telegram error {resp.status_code}: {resp.text}")


def main() -> None:
    history = load_history()
    past = [h["topic"] for h in history[-RECENT_TOPICS:]]
    data = generate_post(past)

    if DRY_RUN:
        print(f"[DRY RUN] topic: {data['topic']}\n\n{data['post']}")
        return

    send_to_telegram(data["post"])
    history.append({"date": dt.date.today().isoformat(), "topic": data["topic"]})
    save_history(history)
    print(f"Posted: {data['topic']}")


if __name__ == "__main__":
    main()
