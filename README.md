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
| Integrations | GitHub REST API (link existing repos, render READMEs) |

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
- **Real-time topics:** `channel:<id>`, `community:<id>`, `user:<id>`. Clients subscribe
  over one socket, and the server checks membership before every subscription.
- **Activity feed:** repo linked, issue opened/closed, member joined. Stored, and pushed live.

## Roadmap

| Phase | Scope |
|---|---|
| **1: Foundation** ✅ | Accounts, profiles, follow, skill discovery, communities, channels, roles, real-time chat, typing, repos (GitHub-linked + native), issues with discussion threads, activity feed |
| 2: Collaboration | Pull requests with review threads, GitHub OAuth + webhooks (commits/PRs into the feed), DMs, invites for private communities, notifications, file/image uploads (S3), unread state |
| 3: AI assistant | Repo summaries, "explain this code", discussion summaries, doc generation (LLM + RAG over code and threads, pgvector) |
| 4: Voice & presence | LiveKit voice rooms, screen share for pair programming, online presence |
| 5: Scale & business | Native git hosting, rate limiting, full-text search, org/team plans, billing, admin & moderation tools |
