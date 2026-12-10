# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Also follow `AGENTS.md`: the owner wants to understand the reasoning and data flow behind
development changes well enough to explain the project in a technical interview.

## What this is

Rally: a club league app for racket sports (squash, badminton, table tennis), built first for
SC FIDOR's squash league and multi-venue so other clubs can be added. Players sign up for each
round, the app draws them an opponent, they arrange the match themselves and log the result.
FastAPI backend (`app.py`) with a Next.js/React frontend (`web/`). SQLite storage uses stdlib
`sqlite3` — no ORM.

## Commands

```bash
# setup (venv already exists at .venv/, Python 3.9)
pip install -r requirements.txt

# run the API at http://localhost:8000
uvicorn app:app --reload

# in another terminal, run the Next.js frontend at http://localhost:3000
cd web && npm install && npm run dev

# reset the DB and populate it with one club, 20 fake players and 5 league rounds in varied states/formats
python seed.py

# backend self-check (round flow + all three formats), and the frontend API-client test
python test_league.py
cd web && npm test
```

There is no linter or type-checker configured in this repo.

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

Everything is scoped to a venue: `users.venue_id`, `matches.venue_id`, `rounds.venue_id`. Venues each enable a subset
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

### League rounds and the draw

The league is a series of rounds per venue + sport (tables `rounds`, `round_signups`, `pairings`;
state machines are drawn in the `app.py` module docstring):

- **Round**: `signup → playing → finished` (a knockout round also steps through stages while `playing`). An admin opens a round (`POST /league/rounds`) with a
  signup deadline and a play deadline. Players opt in per round (`round_signups`). Only one round
  per sport can be in `signup` at a time, but it may overlap a round still being played.
- **Format** (`rounds.format`, picked by the admin per round) decides how `draw_round()` turns
  signups into pairings once signup closes. Players are first sorted by rating (ties shuffled):
  - `draw` → `pair_players()`: each player gets the closest-rated player they haven't met in the
    last `REMATCH_AVOID_ROUNDS` rounds. With an odd count the last player to sign up gets a bye.
  - `groups` → `split_into_groups()`: rating-ordered groups of at most `rounds.group_size`, then a
    pairing for every pair inside a group (round robin, `pairings.group_no`). Group tables are
    derived from the pairings in `group_tables()`, not stored.
  - `knockout` → `bracket_order()` + `create_knockout_stage()`: a bracket seeded by rating, padded
    to a power of two with byes for the top seeds (`pairings.stage`/`slot`, a bye is a pairing with
    no `player_b_id` and status `bye`). `advance_knockout()` builds the next stage once the current
    one is settled (all played, or `rounds.stage_deadline` passed) and finishes the round after the
    final. An unplayed match eliminates both players. Stage deadlines split the time left until
    `play_deadline` evenly, so the admin still sets just two dates.
  A new format should plug in the same way: produce pairings, reuse everything else.
- **Pairing**: `open → reported → played`. Either drawn player reports the result
  (`POST /matches` with `pairing_id`); the other confirms or disputes. A dispute reopens the
  pairing. An `open` pairing in a `finished` round went unplayed — no penalty, no rating change.
  Only the two paired players see each other's email/phone (`PairingOut.opponent_contact`).
- **Standings** (`GET /league/standings`): players ranked by rating with their win/loss record.

Deadlines are applied by `advance_rounds()`, which — like match auto-confirmation below — runs
both lazily (league endpoints call it before reading) and from the background sweep.

### Match confirmation and rating engine

Every match belongs to a pairing. Match state machine: `pending → confirmed | auto_confirmed |
voided`. After a result is reported the opponent has `CONFIRM_WINDOW_HOURS` (24h) to `confirm` or
`dispute` it. If neither happens, it auto-confirms. Only `confirmed`/`auto_confirmed` matches
affect ratings; `voided` (disputed) ones don't.

Auto-confirmation happens two ways, and both must keep working:
1. **Lazily**, via `resolve_if_expired()`, called whenever a match is read (`GET /matches`,
   `GET /matches/{id}`, confirm/dispute handlers) — so state is always correct even under sweep
   latency.
2. **Proactively**, via the `auto_confirm_loop()` background `asyncio.Task` started on app startup,
   which runs `sweep_expired()` every `SWEEP_INTERVAL_SECONDS` (default 60s) so matches resolve
   and rounds advance even if nobody hits the API.

All rating changes flow through `resolve_match()` → `apply_elo()` → `match_rating_delta()`. The
rating formula is not plain Elo: it scales a fixed point pool (`MAX_MATCH_POINTS`) by match format
(best-of-N via `FORMAT_WEIGHT_BY_SETS_PLAYED`), by how lopsided the result was (set share + point
share margin), and then by classic Elo expectation — so a dominant win against a weak opponent
barely moves ratings. Read the formula comments above `MAX_MATCH_POINTS` before touching it.

### Auth

Session tokens (`secrets.token_urlsafe(32)`), not JWTs — stored server-side in the `sessions`
table with a 30-day TTL (`SESSION_TTL_DAYS`), sent as `Authorization: Bearer <token>`. The table
holds only `token_hash()` of a token, like `email_tokens`. Passwords
hashed with stdlib PBKDF2-HMAC-SHA256 (`hash_password`/`verify_password`), no third-party auth
dependency; `login()` re-hashes a password stored with fewer rounds than `PBKDF2_ITERATIONS`. `auth_provider`/`provider_user_id` columns exist for future OAuth but aren't wired up
to anything yet.

### Joining a club and what the admin can do

There is no public list of clubs. A player joins with the club's invite code
(`venues.invite_code`, shown to the admin in Settings together with a link that fills it in;
`POST /venue/invite-code` replaces it). `RALLY_VENUE_SIGNUP=closed` stops new clubs from being
registered at all.

The admin's tools exist to fix what real life breaks, and each is one endpoint:
`POST /users/{id}/temporary-password` (the app has no "forgot password" e-mail; the player then
changes it via `POST /users/me/password`), `DELETE /users/{id}` (erases the player, see "Personal data" below),
`PATCH /league/rounds/{id}` (move deadlines), `DELETE /league/rounds/{id}/signups/{user_id}` and
`POST /matches/{id}/void` (undoes a confirmed result's rating change and reopens the pairing).

### Security

There is no CORS setup on purpose: the browser only ever talks to the Next.js address, which
proxies `/api/*`, and the session is a bearer token in a header rather than a cookie, so another
site can neither read answers nor make a signed-in request (no CSRF). Keep it that way: don't
move the token into a cookie without adding CSRF protection, and don't give the API a public
address of its own when deploying.

- Logging in is refused after `LOGIN_MAX_FAILURES` wrong passwords per e-mail within
  `LOGIN_WINDOW_MINUTES`, and an unknown e-mail takes as long to refuse as a wrong password.
- `auth_limit` (a dependency of login, both registrations and the e-mail-link endpoints) allows
  one client address `AUTH_MAX_PER_ADDRESS` calls per `AUTH_WINDOW_MINUTES`. Behind a proxy set
  `RALLY_PROXY_HOPS` (1 on Railway), otherwise all visitors count as one address. Both limits
  live in memory, so they assume one server process.
- The `Hardening` middleware refuses request bodies over `MAX_BODY_BYTES` and marks every
  answer `no-store` and `nosniff`.
- `web/next.config.mjs` sends the browser-side headers: a Content-Security-Policy (production
  builds only; a new outside host the page talks to must be added to it), no framing, no
  referrer, HSTS.
- Every endpoint that takes an id must look it up together with the user's `venue_id`.

Flood protection beyond this (many addresses, plain traffic) belongs to the host or a CDN in
front, not to the app. There is no second factor: a password is reset through the mailbox, so
the mailbox is what really guards an account, and the app holds no payments.

### E-mail

Mail is on (`MAIL_ON`) only when a transport, a sender and the app's address are all set:
`RALLY_RESEND_API_KEY` (Resend's HTTPS API; Railway blocks SMTP ports below its Pro plan) or
`RALLY_SMTP_HOST` (+ `RALLY_SMTP_PORT`, `RALLY_SMTP_USER`, `RALLY_SMTP_PASSWORD`), plus
`RALLY_MAIL_FROM` and `RALLY_PUBLIC_URL`. `GET /meta` tells the sign-in page whether it is.

With mail on:
- a new account must open the link from a confirmation mail before it gets a session
  (`users.email_verified_at`; register/login answer `verify_email: true` instead of a token,
  `POST /auth/verify-email` signs in). With mail off accounts are confirmed at once.
- "forgot password" works: `POST /auth/forgot-password` mails a link,
  `POST /auth/reset-password` sets the new password and signs in. The admin's temporary
  password stays as the way that needs no mail.
- `mail_users()` tells players when a round opens, is drawn, a bracket moves on, or a result
  waits for their confirmation.

Links are one-time rows in `email_tokens` (only a hash is stored). Every text in `MAILS` exists
in Czech and English; each user gets `users.lang`, which the frontend keeps equal to the
language the user reads the app in (`PATCH /users/me`).

### Personal data (GDPR)

The app is meant to run for EU clubs, so anything new that stores or sends personal data has to
keep these working, and has to be added to the privacy text:

- **Privacy page** (`/privacy`, open without signing in): the text lives in `web/lib/privacy.js`
  in Czech and English. Who the controller is comes from the deployment: `RALLY_CONTROLLER`,
  `RALLY_PRIVACY_CONTACT`, `RALLY_PROCESSORS` (served by `GET /meta`). A public deployment must
  set them. The legal grounds are the service itself and legitimate interest, so there is no
  consent checkbox and, with only the session token in `localStorage`, no cookie banner.
- **Erasure**: `erase_user()` is the one way an account ends, for the admin's
  `DELETE /users/{id}` and the player's own `POST /users/me/delete` (asks for the password). It
  wipes name, e-mail, phone, password, sessions and links and sets `users.removed_at`; the row
  stays only so matches still have something to point at.
- **Access and portability**: `GET /users/me/export` returns everything kept about the player.
- **Correction and objection**: `PATCH /users/me` changes name and phone and sets
  `users.notify`; `mail_users()` skips league news for players who switched it off (the
  confirmation and reset links are always sent).
- **Storage limit**: `purge_unconfirmed()` (in the sweep) deletes accounts whose e-mail was not
  confirmed within `UNVERIFIED_KEEP_DAYS`; expired sessions and links are deleted there too.

The frontend puts all of the player's side into one sheet, `AccountModal` ("My account").

### Frontend

`web/app/[[...path]]/page.jsx` exposes all UI URLs; `web/app/layout.jsx` keeps the client-side
`Rally` component mounted during navigation. `web/app/rally.jsx` contains the React views and
interactions. It calls FastAPI through `/api/*`, which `web/next.config.mjs` rewrites to the
backend address (`RALLY_API_URL`, default `http://127.0.0.1:8000`). The browser keeps the
existing bearer token in `localStorage`; FastAPI still owns authorization and business rules.

i18n (English/Czech) is in `web/lib/i18n.js`; add new user-facing strings to both locales.

Fonts come from `next/font/google` in `layout.jsx`: they are downloaded at build time and served
from the app itself, so the build needs network access and visitors never contact Google.
