# AI for Beginners — daily Telegram post

GitHub Actions runs `post.py` every day (Sun–Fri, 09:00 Israel winter time).
It asks Claude for a short Hebrew post on one beginner AI topic, posts it to the
Telegram channel, and records the topic in `history.json` so topics don't repeat.

## Setup

1. Create a bot: open `@BotFather` in Telegram → `/newbot` → copy the token.
2. Add the bot to your channel as an **admin** with "Post messages" permission.
3. Create a private GitHub repo and push these files.
4. Repo → Settings → Secrets and variables → Actions → add:

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | from console.anthropic.com |
| `TELEGRAM_BOT_TOKEN` | from BotFather |
| `TELEGRAM_CHANNEL` | `@your_channel` (public) or `-100...` id (private) |

5. Actions → "Daily AI post" → Run workflow → tick **dry_run** to test, then run without it.

## Local test

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=... TELEGRAM_BOT_TOKEN=... TELEGRAM_CHANNEL=@your_channel
DRY_RUN=1 python post.py   # prints only
python post.py             # posts
```

## Notes

- GitHub cron is UTC and can run a few minutes late.
- Change the time: edit `cron` in `.github/workflows/daily-post.yml`.
- Change the style/length: edit `PROMPT` in `post.py`.
- Change the model: set `CLAUDE_MODEL` env var.
