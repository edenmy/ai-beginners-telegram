# AI for Beginners — Telegram news channel automation

A scheduled LLM pipeline that runs on GitHub Actions and publishes one beginner-friendly
AI news post a day (in Hebrew) to the Telegram channel [t.me/ai_ivrit](https://t.me/ai_ivrit),
**only after the owner approves it**.

## How it works

1. **Schedule** — the workflow `.github/workflows/daily-post.yml` runs several times a day, Sun–Fri (UTC cron).
   `slot.py` picks a stable "random" hour per day in Israel time, and blocks posting late in the
   evening, on Friday afternoon and on Saturday.
2. **Collect news** — `news.py` reads recent AI headlines (last 48 hours) from free RSS feeds and skips
   stories that were already posted.
3. **Write the post** — `post.py` asks Claude (Haiku by default, via the Anthropic API) to pick one story
   and explain it for beginners as structured JSON. If no fresh news is found, it falls back to a
   "learn" post on a basic AI topic.
4. **Render a card** — `card.py` renders the post as a Hebrew RTL image card with Playwright
   (a feed card and a status-size card, with a different color theme each day).
5. **Human review** — `review.py` sends the draft to the owner in a private Telegram chat with buttons:
   publish, replace with another story, improve (the owner writes what to change), or skip today.
   It keeps listening for an answer, and the workflow restarts itself while a draft is still waiting.
6. **Publish and save state** — on approval the card is posted to the channel. `state.json`,
   `history.json` and `status/latest.png` are committed back to the repo, so topics don't repeat.

## Setup

1. Create a bot: open `@BotFather` in Telegram → `/newbot` → copy the token.
2. Add the bot to your channel as an **admin** with "Post messages" permission.
3. Send the bot a message from your own account and get your chat ID (for the review chat).
4. Repo → Settings → Secrets and variables → Actions → add:

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | from console.anthropic.com |
| `TELEGRAM_BOT_TOKEN` | from BotFather |
| `TELEGRAM_CHANNEL` | `@your_channel` (public) or `-100...` id (private) |
| `OWNER_CHAT_ID` | your Telegram chat ID, where drafts are sent for review |

5. Actions → "Daily AI post" → Run workflow to send a draft for review right away.

## Local test

```bash
pip install -r requirements.txt
python -m playwright install chromium
export ANTHROPIC_API_KEY=... TELEGRAM_BOT_TOKEN=... TELEGRAM_CHANNEL=@your_channel
DRY_RUN=1 python post.py   # builds a post and its card, prints it, sends nothing
python card.py             # renders a sample card to sample_card.png
```

## Settings

| Variable | Default | What it does |
|---|---|---|
| `CLAUDE_MODEL` | `claude-haiku-5-5` | Model used to write and improve posts |
| `POST_MODE` | `news` | `news` or `learn` |
| `LISTEN_MINUTES` | `330` | How long one run waits for the owner's answer |

## Notes

- GitHub scheduled runs are in UTC and are often delayed or dropped, which is why there are several cron entries.
- Posting hours and the Friday/Saturday rules are in `slot.py`.
- The writing style and post format are in the prompts in `post.py`.
