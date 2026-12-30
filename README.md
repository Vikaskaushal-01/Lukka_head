# DevNex

**Where developers connect, collaborate and build together.**

DevNex brings code, people and conversation into one place. Every community has
Discord-style channels, and every repository inside it has issues. **Every issue
gets its own live discussion thread.** No more pasting GitHub links into chat.

## Stack

| Layer | Tech |
|---|---|
| API | Python 3.11, FastAPI, async SQLAlchemy 2, Pydantic v2 |
| Database | PostgreSQL 16 (JSONB, GIN indexes), Alembic migrations |
| Real-time | WebSockets + Redis pub/sub (horizontally scalable) |
| Auth | Argon2 password hashing, short-lived JWT access tokens, rotating httpOnly refresh cookie |
| Web | React 19, TypeScript, Vite, Tailwind v4, TanStack Query, Zustand |
| Integrations | GitHub and Discord accounts linked per user (OAuth), Discord bot for chat, GitHub REST API |

## Run it locally

```bash
# 1. Postgres + Redis
docker compose up -d db redis

# 2. API  (http://localhost:8000/docs)
cd backend
python -m venv .venv && .venv/Scripts/activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # set DEVNEX_JWT_SECRET
alembic upgrade head
uvicorn app.main:app --reload

# 3. Web  (http://localhost:5173)
cd frontend
npm install
npm run dev
```

No Docker? Set `DEVNEX_DATABASE_URL=sqlite+aiosqlite:///./dev.db` and `DEVNEX_REDIS_URL=`
in `backend/.env`. The API then runs on SQLite with in-process real-time.

Tests: `cd backend && pytest` · Lint: `ruff check app tests` · Types: `cd frontend && npm run typecheck`

## Connect GitHub and Discord

Each user links their own GitHub and Discord accounts from their dashboard. The server
needs app credentials for that, set in `backend/.env`:

1. **GitHub:** create an OAuth App at <https://github.com/settings/developers>.
   Callback URL: `http://localhost:5173/api/connections/github/callback`.
   Set `DEVNEX_GITHUB_CLIENT_ID` and `DEVNEX_GITHUB_CLIENT_SECRET`.
2. **Discord:** create an application at <https://discord.com/developers/applications>.
   Under OAuth2, add the redirect `http://localhost:5173/api/connections/discord/callback`.
   Set `DEVNEX_DISCORD_CLIENT_ID` and `DEVNEX_DISCORD_CLIENT_SECRET`.
3. **Discord bot:** in the same application open Bot, copy the token to
   `DEVNEX_DISCORD_BOT_TOKEN`, and turn on **Message Content Intent** (without it, messages
   arrive empty). Server managers add the bot from their dashboard.

In production use your own domain in both callback URLs and set `DEVNEX_PUBLIC_URL`
(Render provides it automatically).

- Discord only lets bots read and send channel messages, so messages sent from DevNex are
  posted by the bot with the user's Discord name in front. Users only get the channels
  their own Discord permissions allow.
- Private repositories need `DEVNEX_GITHUB_SCOPES="read:user repo"`. The default covers public ones.
- Tokens are encrypted with `DEVNEX_TOKEN_ENCRYPTION_KEY`, or a key derived from the JWT secret.
  Changing the key means users have to reconnect.

## Email, files and voice

- **Email:** set `DEVNEX_SMTP_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD` and `DEVNEX_EMAIL_FROM`.
  Some hosts block the usual mail ports, so check yours; many email providers also offer
  another port, such as 2587 or 2525. In development, emails are printed in the API log.
- **Files:** up to 8 MB each, 5 per message and 200 MB per user, stored in PostgreSQL so they
  survive on hosts without a lasting disk. Keep an eye on the size of the database.
- **Voice:** browsers connect directly to each other, which needs HTTPS (or localhost). Some
  office and mobile networks block that; add a TURN server to `DEVNEX_ICE_SERVERS` to cover them.

## Architecture

```
browser ──HTTP /api──►  FastAPI  ──► PostgreSQL
   │                       │
   └──WebSocket /ws──►  Hub ◄──► Redis pub/sub ◄──► other API instances
```

- **Communities → channels → messages.** Roles: owner > admin > moderator > member.
  Announcement channels are moderator-only, and members can only manage people below them.
- **Repositories → issues → thread channel.** An issue's discussion is a hidden
  `thread` channel, so it reuses all of the chat machinery (real-time, edits, moderation).
- **Real-time topics:** `channel:<id>`, `community:<id>`, `user:<id>`, `voice:<id>`. Clients subscribe
  over one socket, and the server checks membership before every subscription.
- **Activity feed:** repo linked, issue opened/closed, member joined. Stored, and pushed live.

- **Live Discord:** the API keeps one bot connection to Discord's gateway. An event only tells
  browsers that a channel changed; they refetch it through the API, which checks the user's
  own Discord permissions. Without the connection, dashboards poll every 15 seconds.

## What's in it

| Area | Features |
|---|---|
| GitHub | Review requests, assigned issues, your PRs; any public repository with its issues, PRs, discussions, Actions runs and releases; code diffs with line comments; read, comment, close, review and merge |
| Discord | Live channels, threads and forum posts; replies, files, polls, events, reactions, images, history; edit and delete your own messages |
| Together | Share GitHub items to Discord, turn a Discord message into a GitHub issue |
| Communities | Public and private, invite links, roles, ownership transfer, channels, repositories, issues with discussions |
| Messages | Direct messages, replies, file uploads, mentions, notifications, unread markers, blocking |
| Voice | Voice channels for up to 8 people, with screen sharing |
| Accounts | Email confirmation, password reset and change, sign out everywhere, account deletion, encrypted tokens, rate limits |

Not possible for any app under Discord's rules: voting in polls, reacting or posting as the user.

## Roadmap

- GitHub webhooks (need admin rights on each repository) and Projects (needs an extra permission)
- AI summaries, billing
- A media server for voice rooms above 8 people
- Discord bot sharding (required above 2,500 servers)
