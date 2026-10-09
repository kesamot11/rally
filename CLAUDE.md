# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Also follow `AGENTS.md`: the owner wants to understand the reasoning and data flow behind
development changes well enough to explain the project in a technical interview.

## What this is

Rally: a multi-venue racket-sports ladder app (squash, badminton, table tennis). FastAPI backend
(`app.py`) with a Next.js/React frontend (`web/`). SQLite storage uses stdlib `sqlite3` — no ORM.
The previous vanilla-JS frontend (`frontend/`) remains available from FastAPI for comparison.

## Commands

```bash
# setup (venv already exists at .venv/, Python 3.9)
pip install -r requirements.txt

# run the API (and previous frontend) at http://localhost:8000
uvicorn app:app --reload

# in another terminal, run the Next.js frontend at http://localhost:3000
cd web && npm install && npm run dev

# reset the DB and populate it with 20 fake players / 100 matches in varied states
python seed.py
```

There is no test suite, linter, or type-checker configured in this repo.

The DB file lives at `rally.db` (path overridable via `RALLY_DB_PATH` env var) and is gitignored.
`init_db()` runs schema creation and migrations automatically on startup — there's no separate
migration command or tool.

## Architecture

### Single-file backend

`app.py` is the entire backend: schema, migrations, business logic, and all routes, organized
top-to-bottom in that order (see the section-comment banners like `# ---- matches ----`). When
adding functionality, find the right section rather than creating new modules — the codebase
deliberately stays single-file.

### Multi-venue model

Everything is scoped to a venue: `users.venue_id`, `matches.venue_id`. Venues each enable a subset
of `SPORTS` (`enabled_sports`, JSON array); `require_sport_enabled()` gates any sport-specific
endpoint. Users authenticate by email but the same email can register at multiple venues
(`UNIQUE(email, venue_id)` on `users`) — login returns `choose_venue: true` with a venue list if an
email/password pair matches more than one venue's account, and the frontend re-submits with an
explicit `venue_id`. The first user to register a new venue becomes its `admin` (only admins can
change `enabled_sports`).

Two migration functions (`_migrate_to_multi_venue`, `_migrate_email_uniqueness`) backfill
pre-multi-venue databases into this model; they're no-ops on a fresh DB since `SCHEMA` already has
the final shape. New schema changes should follow the same pattern: add the column via
`_ensure_column()` in `init_db()`, and only write a dedicated migration function if backfilling
existing data requires more than a default value (e.g. a rebuild for a changed constraint, as
`_migrate_email_uniqueness` does since SQLite can't ALTER a column's UNIQUE constraint in place).

### Match lifecycle and rating engine

Match state machine (see the module docstring in `app.py` for the diagram):
`pending → confirmed | auto_confirmed | voided`. A reporter logs a match (`POST /matches`); the
opponent has `CONFIRM_WINDOW_HOURS` (24h) to `confirm` or `dispute` it. If neither happens, it
auto-confirms. Only `confirmed`/`auto_confirmed` matches affect ratings; `voided` (disputed) ones
don't.

Auto-confirmation happens two ways, and both must keep working:
1. **Lazily**, via `resolve_if_expired()`, called whenever a match is read (`GET /matches`,
   `GET /matches/{id}`, confirm/dispute handlers) — so state is always correct even under sweep
   latency.
2. **Proactively**, via the `auto_confirm_loop()` background `asyncio.Task` started on app startup,
   which sweeps expired pending matches every `SWEEP_INTERVAL_SECONDS` (default 60s) so matches
   resolve even if nobody hits the API.

All rating changes flow through `resolve_match()` → `apply_elo()` → `match_rating_delta()`. The
rating formula is not plain Elo: it scales a fixed point pool (`MAX_MATCH_POINTS`) by match format
(best-of-N via `FORMAT_WEIGHT_BY_SETS_PLAYED`), by how lopsided the result was (set share + point
share margin), and then by classic Elo expectation — so a dominant win against a weak opponent
barely moves ratings. Read the formula comments above `MAX_MATCH_POINTS` before touching it.

### Auth

Session tokens (`secrets.token_urlsafe(32)`), not JWTs — stored server-side in the `sessions`
table with a 30-day TTL (`SESSION_TTL_DAYS`), sent as `Authorization: Bearer <token>`. Passwords
hashed with stdlib PBKDF2-HMAC-SHA256 (`hash_password`/`verify_password`), no third-party auth
dependency. `auth_provider`/`provider_user_id` columns exist for future OAuth but aren't wired up
to anything yet.

### Matchmaking (swipe-to-match)

Independent of the match-logging/ladder flow. A user sets `availability` for a sport (expires after
`AVAILABILITY_WINDOW_HOURS`), then browses `candidates` (other available users at the same venue,
sorted by rating closeness) and `swipe`s like/pass. A mutual `like` (rows in both directions in
`swipes`) creates a `connection` — at which point each side's contact info (email/phone) becomes
visible to the other, and both users' availability is cleared.

### Frontend

`web/app/[[...path]]/page.jsx` exposes all UI URLs; `web/app/layout.jsx` keeps the client-side
`Rally` component mounted during navigation. `web/app/rally.jsx` contains the React views and
interactions. It calls FastAPI through `/api/*`, which `web/next.config.mjs` rewrites to the
backend address (`RALLY_API_URL`, default `http://127.0.0.1:8000`). The browser keeps the
existing bearer token in `localStorage`; FastAPI still owns authorization and business rules.

i18n (English/Czech) is in `web/lib/i18n.js`; add new user-facing strings to both locales.
The old static frontend still lives in `frontend/` and is served at port 8000 by the final
static mount in `app.py`. The Next.js frontend at port 3000 is the primary UI.
