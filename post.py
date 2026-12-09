"""Daily AI post to a Telegram channel, as an image card.

Default mode "news": pick one fresh AI headline from free RSS feeds and explain
it for beginners. Falls back to a "learn" card when no fresh news is found.
Uses Claude Haiku to keep the cost to a fraction of a cent per post.
"""
import datetime as dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
import requests

from card import render_card
from news import fetch_article, fetch_headlines
from slot import should_post

HISTORY_FILE = Path(__file__).parent / "history.json"
MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
MODE = os.environ.get("POST_MODE", "news")  # news | learn
RECENT = 120
CAPTION_LIMIT = 1024
DRY_RUN = os.environ.get("DRY_RUN") == "1"
TZ = ZoneInfo("Asia/Jerusalem")

STYLE = """Write in simple, friendly Hebrew for readers with zero technical background.
No emojis inside the card fields. Keep product and company names in English (ChatGPT, Google)."""

FIELDS = """Return ONLY valid JSON, no code fences, with these fields:
- "topic": short topic name in English (for de-duplication)
- "title": Hebrew headline, max 7 words
- "subtitle": one Hebrew sentence, max 18 words
- "points": exactly 3 Hebrew points, each max 9 words
- "tip": one Hebrew sentence, max 25 words
- "term": one technical term from the post that a beginner may not know, as
  {"name": "<the term in English>", "explain": "<simple Hebrew explanation, max 18 words>"}
- "caption": the text posted under the image, 3-5 short Hebrew lines separated by newlines:
  what happened (with the real names), why it matters, and one interesting concrete detail.
  Up to 2 emojis, no hashtags, no links"""

PICK_PROMPT = """You run a Hebrew Telegram channel that explains AI news to absolute beginners.
Below are recent AI headlines from independent news sites (index, source, title, summary).
Pick the ONE item that is the most important TECHNICAL AI news: new models and what they can do,
research breakthroughs, open-source releases, how a technology works, new techniques, chips and
hardware, benchmarks, security flaws in AI systems.
Avoid marketing and business news: pricing, funding rounds, stock news, lawsuits, politics,
and press-release style announcements. Skip non-AI items.
Return ONLY valid JSON: {{"pick": <index>}}

Headlines:
{items}"""

NEWS_PROMPT = """You run a Hebrew Telegram channel that explains AI news to absolute beginners.
{style}

Write today's post about this article. Use the full article text below.
Be concrete: name the company, the product or model, and real numbers or results from the article.
Say what is new compared to before and why it matters to ordinary people.
Explain the technical idea simply so a beginner understands it, but keep it accurate.
Use only facts stated in the article. Do not invent numbers, dates or quotes.

Card meaning:
- "title": what happened, as a catchy headline with the real name of the product or company
- "subtitle": explain the news in one simple sentence
- "points": 3 short points: what it is, what is new, and one concrete number or result
- "tip": what it means for the reader, or something they can try
{fields}

Source: {source}
Title: {title}
Article:
{article}"""

LEARN_PROMPT = """You write a daily image post for a Hebrew Telegram channel about AI for absolute beginners.
{style}

Pick ONE beginner topic that is not in this list of previous topics:
{past}

Card meaning:
- "subtitle": explains the idea simply
- "points": 3 short points
- "tip": one practical thing the reader can try today
{fields}"""


def load_history() -> list[dict]:
    if HISTORY_FILE.exists():
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    return []


def save_history(history: list[dict]) -> None:
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ask_json(prompt: str) -> dict:
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=MODEL, max_tokens=4000, messages=[{"role": "user", "content": prompt}]
    )
    print(f"Tokens: in={msg.usage.input_tokens} out={msg.usage.output_tokens}")
    raw = "".join(b.text for b in msg.content if b.type == "text").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    return json.loads(raw)


def ask_claude(prompt: str) -> dict:
    data = ask_json(prompt)
    raw = json.dumps(data, ensure_ascii=False)
    required = ("topic", "title", "subtitle", "points", "tip", "caption")
    if any(not data.get(k) for k in required) or len(data["points"]) < 3:
        raise ValueError(f"Bad model output: {raw[:300]}")
    return data


IMPROVE_PROMPT = """You edit a Hebrew image post for a Telegram channel that explains AI news to beginners.
{style}

Here is the current post as JSON:
{current}

The channel owner asked for these changes (in Hebrew):
{feedback}

Apply the changes. Keep the same facts unless the owner asks otherwise; do not invent facts.
{fields}"""


def improve(data: dict, feedback: str) -> dict:
    keep = {k: data[k] for k in ("topic", "title", "subtitle", "points", "tip", "term", "caption") if k in data}
    if data.get("url"):
        keep["caption"] = keep["caption"].split("\n\nהמקור:")[0]
    new = ask_claude(IMPROVE_PROMPT.format(
        style=STYLE, fields=FIELDS, feedback=feedback,
        current=json.dumps(keep, ensure_ascii=False, indent=2)))
    for k in ("label", "tip_label", "url", "source"):
        if k in data:
            new[k] = data[k]
    if data.get("url"):
        new["caption"] = f"{new['caption']}\n\nהמקור: {data['url']}"
    return new


def make_news(history: list[dict], exclude: set[str] | None = None) -> dict | None:
    seen = {h["url"] for h in history if h.get("url")} | (exclude or set())
    items = fetch_headlines(seen)
    print(f"Fresh headlines: {len(items)}")
    if not items:
        return None
    listing = "\n".join(
        f"[{i}] ({it['source']}) {it['title']} — {it['summary']}" for i, it in enumerate(items)
    )
    pick = ask_json(PICK_PROMPT.format(items=listing))
    item = items[int(pick.get("pick", 0)) % len(items)]
    article = fetch_article(item["url"]) or f"{item['title']}\n{item['summary']}"
    print(f"Picked: {item['title']} ({len(article)} chars of article text)")
    data = ask_claude(NEWS_PROMPT.format(style=STYLE, fields=FIELDS, source=item["source"],
                                         title=item["title"], article=article))
    data.update(label="חדשות AI", tip_label="מה זה אומר בשבילכם", url=item["url"], source=item["source"])
    data["caption"] = f"{data['caption']}\n\nהמקור: {item['url']}"
    return data


def make_learn(history: list[dict]) -> dict:
    past = "\n".join(f"- {h['topic']}" for h in history[-RECENT:]) or "- (none yet)"
    data = ask_claude(LEARN_PROMPT.format(style=STYLE, fields=FIELDS, past=past))
    data.update(label="AI למתחילים", tip_label="הטיפ להיום")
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
    now = dt.datetime.now(TZ)
    today = now.date().isoformat()
    if os.environ.get("RANDOM_SLOT") == "1":
        ok, why = should_post(now)
        print(why)
        if not ok:
            return
    data = make_news(history) if MODE == "news" else None
    if data is None:
        print("Using learn mode")
        data = make_learn(history)

    out_dir = Path(os.environ.get("CARD_DIR", tempfile.gettempdir()))
    out_dir.mkdir(parents=True, exist_ok=True)
    image = render_card(data, str(out_dir / "card.png"), day=now.date())
    render_card(data, str(out_dir / "status.png"), status=True, day=now.date())

    if DRY_RUN:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        print(f"Image: {image}")
        return

    send_photo(image, data["caption"])
    entry = {"date": today, "topic": data["topic"]}
    if data.get("url"):
        entry["url"] = data["url"]
    history.append(entry)
    save_history(history)
    print(f"Posted: {data['topic']}")


if __name__ == "__main__":
    main()
