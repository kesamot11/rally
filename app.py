"""
Rally — backend for a racket-sports club league (squash, badminton, table tennis).

A league is a series of rounds. Players sign up for each round separately; when signup
closes the app pairs the signed-up players according to the round's format, which the club
admin picks when opening the round:

    draw      every player gets one opponent of similar rating (Swiss-style)
    groups    players are split into groups by rating and play everyone in their group
    knockout  a seeded bracket played in stages; winners advance, the last one left wins

Either way the result is a set of pairings. The two players of a pairing arrange the match
themselves and report the result before the play deadline.

Round state machine (advanced lazily on read and by the background sweep):

    POST /league/rounds (admin)
         |
         v
      signup ----signup deadline / admin "draw now"----> playing ----play deadline----> finished

Pairing state machine (one drawn pair of players inside a round):

      open ----POST /matches----> reported ----confirm / 24h auto-confirm----> played (Elo applied)
        ^                            |
        \---------dispute-----------/          (match voided, no rating change)

The club's admin can take any result back (POST /matches/{id}/void): the rating change is
undone and the pairing is `open` again.

A pairing still `open` when its round is `finished` simply went unplayed: no rating change.
A knockout round additionally steps through stages while `playing` (see advance_knockout): a
pairing left `open` when its stage ends went unplayed and both players are out; a player
without an opponent gets a `bye` pairing and advances.

Run:
    pip install -r requirements.txt
    uvicorn app:app --reload
"""

import asyncio
import hashlib
import hmac
import json
import math
import os
import random
import re
import secrets
import smtplib
import sqlite3
import ssl
import threading
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from itertools import combinations
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

DB_PATH = os.environ.get("RALLY_DB_PATH", os.path.join(os.path.dirname(__file__), "rally.db"))

SPORTS = ("squash", "badminton", "table_tennis")
SportLiteral = Literal["squash", "badminton", "table_tennis"]

DEFAULT_RATING = 1500.0

# Rating formula: a match is worth up to MAX_MATCH_POINTS, scaled down for a shorter
# match (fewer sets played) and for how lopsided the result was (sets + points margin).
# That scaled amount is then weighted by classic Elo expectation, so beating a much
# lower-rated player barely moves the needle even on a dominant scoreline.
MAX_MATCH_POINTS = 100.0
FORMAT_WEIGHT_BY_SETS_PLAYED = {1: 0.4, 2: 0.55, 3: 0.7, 4: 0.85, 5: 1.0}
SET_SHARE_WEIGHT = 0.5
POINT_SHARE_WEIGHT = 0.5
SESSION_TTL_DAYS = 30
CONFIRM_WINDOW_HOURS = 24
SWEEP_INTERVAL_SECONDS = int(os.environ.get("RALLY_SWEEP_INTERVAL_SECONDS", "60"))

# Deployment settings, all optional.
# "closed" stops strangers from registering new clubs once yours exists.
VENUE_SIGNUP_OPEN = os.environ.get("RALLY_VENUE_SIGNUP", "open") != "closed"
# Where the frontend lives, e.g. https://liga.example.cz; goes into the e-mails as a link.
PUBLIC_URL = os.environ.get("RALLY_PUBLIC_URL", "").rstrip("/")
# Outgoing mail, one of two ways: Resend's HTTPS API (RALLY_RESEND_API_KEY; hosts such as
# Railway block SMTP ports on their cheaper plans) or any SMTP server with STARTTLS.
RESEND_API_KEY = os.environ.get("RALLY_RESEND_API_KEY")
SMTP_HOST = os.environ.get("RALLY_SMTP_HOST")
SMTP_PORT = int(os.environ.get("RALLY_SMTP_PORT", "587"))
SMTP_USER = os.environ.get("RALLY_SMTP_USER")
SMTP_PASSWORD = os.environ.get("RALLY_SMTP_PASSWORD")
MAIL_FROM = os.environ.get("RALLY_MAIL_FROM", SMTP_USER or "")
# Mail is on only when it can be sent and a link in it would work. While it is off, nothing
# is sent, new accounts need no e-mail confirmation and "forgot password" is not offered.
MAIL_ON = bool((RESEND_API_KEY or SMTP_HOST) and MAIL_FROM and PUBLIC_URL)
VERIFY_LINK_HOURS = 48
RESET_LINK_MINUTES = 60
# An account whose e-mail was never confirmed is deleted after this many days.
UNVERIFIED_KEEP_DAYS = 7

# Who answers for the players' personal data. The app's privacy page shows these (GET /meta),
# so a public deployment has to set them.
CONTROLLER = os.environ.get("RALLY_CONTROLLER")            # name and address of the club or person running this
PRIVACY_CONTACT = os.environ.get("RALLY_PRIVACY_CONTACT")  # an e-mail address players can write to
PROCESSORS = os.environ.get("RALLY_PROCESSORS")            # e.g. "Railway (hosting, USA), Resend (e-mail, USA)"

# Logging in to one e-mail is refused after this many wrong passwords within the window.
LOGIN_MAX_FAILURES = 8
LOGIN_WINDOW_MINUTES = 15
# One client address gets this many calls to the sign-in endpoints (login, both registrations,
# the e-mail links) within the window. Each of them hashes a password or sends a mail, so
# without a cap they are the cheap way to keep the server busy or to mail strangers.
AUTH_MAX_PER_ADDRESS = 30
AUTH_WINDOW_MINUTES = 5
# How many proxies in front of this server add the caller to X-Forwarded-For; the client's
# address is then read from that header. 0 = nobody: use the address of the connection itself.
# Behind Railway's edge (the Next.js rewrite passes the header on untouched) this is 1.
# Left at 0 behind a proxy, every visitor shares one address and so one allowance.
PROXY_HOPS = int(os.environ.get("RALLY_PROXY_HOPS", "0"))
# A request body larger than this is refused; the biggest real one is a few hundred bytes.
MAX_BODY_BYTES = 64 * 1024

PBKDF2_ITERATIONS = 600_000   # OWASP's figure for PBKDF2-HMAC-SHA256; login() re-hashes older ones
# A name goes into e-mail subjects, so it may not contain line breaks or other control characters.
NO_CONTROL_CHARS = r"^[^\x00-\x1f\x7f]*$"

# The draw avoids pairing two players who already met in this many previous rounds.
REMATCH_AVOID_ROUNDS = 3
# How a round turns its signups into pairings once signup closes (see draw_round).
RoundFormat = Literal["draw", "groups", "knockout"]
DEFAULT_GROUP_SIZE = 4
DEFAULT_LEAGUE_FORMAT_SETS = 5


# --------------------------------------------------------------------------
# time / id helpers
# --------------------------------------------------------------------------

def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def parse_iso(s: str) -> datetime:
    # Python 3.9's fromisoformat() can't parse a trailing "Z" (that lands in 3.11) —
    # and JS's Date.prototype.toISOString() always emits one — so normalize it first.
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# --------------------------------------------------------------------------
# password hashing (stdlib pbkdf2, no extra dependency)
# --------------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, hex_digest = stored.split("$")
        iterations = int(iterations)
    except (ValueError, AttributeError):
        return False
    if algo != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterations)
    return hmac.compare_digest(digest.hex(), hex_digest)


# What login() checks the password against when no account has the e-mail, so that an unknown
# address takes as long to refuse as a wrong password and the timing gives nothing away.
_NO_ACCOUNT_HASH = hash_password(secrets.token_hex(16))


def token_hash(token: str) -> str:
    """Session tokens and e-mail links are stored only as this, so a copy of the database
    (a backup, a leak) holds nothing anybody could sign in with."""
    return hashlib.sha256(token.encode()).hexdigest()


# --------------------------------------------------------------------------
# database
# --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS venues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    slug TEXT NOT NULL UNIQUE,
    enabled_sports TEXT NOT NULL,     -- JSON array, subset of the platform's supported sports
    address TEXT,
    latitude REAL,
    longitude REAL,
    created_at TEXT NOT NULL,
    invite_code TEXT                  -- players can only join the club with this (see register)
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    password_hash TEXT,               -- NULL for future OAuth-only accounts
    auth_provider TEXT NOT NULL DEFAULT 'password',   -- 'password' | 'google' | 'apple' (future)
    provider_user_id TEXT,            -- external subject id (future)
    created_at TEXT NOT NULL,
    phone TEXT,
    venue_id INTEGER REFERENCES venues(id),
    role TEXT NOT NULL DEFAULT 'player',
    removed_at TEXT,                  -- set by erase_user(): the row stays for matches to point at, the person is gone from it
    notify INTEGER NOT NULL DEFAULT 1, -- 0 = the player switched off the league's notification e-mails
    lang TEXT NOT NULL DEFAULT 'cs',  -- language of the e-mails sent to this user: 'cs' | 'en'
    email_verified_at TEXT,           -- NULL until the link in the confirmation e-mail is opened
    UNIQUE(email, venue_id)           -- same email may register at different venues
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    token TEXT NOT NULL UNIQUE,       -- token_hash() of the token the browser holds
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

-- One-time links sent by e-mail. Only a hash of the token is stored, so a copy of the
-- database is not a pile of working links.
CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,               -- verify | reset
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    sport TEXT NOT NULL,
    rating REAL NOT NULL DEFAULT 1500,
    matches_played INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, sport)
);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sport TEXT NOT NULL,
    reporter_id INTEGER NOT NULL REFERENCES users(id),
    opponent_id INTEGER NOT NULL REFERENCES users(id),
    winner_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | confirmed | auto_confirmed | voided
    void_reason TEXT,                          -- 'disputed' (by the opponent) | 'admin'
    created_at TEXT NOT NULL,
    confirm_deadline TEXT NOT NULL,
    resolved_at TEXT,
    rating_winner_before REAL,
    rating_winner_after REAL,
    rating_loser_before REAL,
    rating_loser_after REAL,
    venue_id INTEGER REFERENCES venues(id)
);

CREATE TABLE IF NOT EXISTS confirmations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL UNIQUE REFERENCES matches(id),
    responder_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL DEFAULT 'pending',    -- pending | confirmed | disputed | auto_confirmed
    responded_at TEXT
);

CREATE TABLE IF NOT EXISTS rounds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    sport TEXT NOT NULL,
    number INTEGER NOT NULL,                  -- 1, 2, 3... per venue + sport
    status TEXT NOT NULL DEFAULT 'signup',    -- signup | playing | finished
    signup_deadline TEXT NOT NULL,            -- the draw happens once this passes
    play_deadline TEXT NOT NULL,              -- results must be reported by then
    format_sets INTEGER NOT NULL,             -- best of N
    format TEXT NOT NULL DEFAULT 'draw',      -- draw | groups | knockout (see RoundFormat)
    group_size INTEGER,                       -- groups format only: max players per group
    stage INTEGER,                            -- knockout only: the bracket stage being played (1 = first)
    stage_deadline TEXT,                      -- knockout only: when that stage ends
    created_at TEXT NOT NULL,
    UNIQUE(venue_id, sport, number)
);

CREATE TABLE IF NOT EXISTS round_signups (
    round_id INTEGER NOT NULL REFERENCES rounds(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY (round_id, user_id)
);

CREATE TABLE IF NOT EXISTS pairings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id INTEGER NOT NULL REFERENCES rounds(id),
    player_a_id INTEGER NOT NULL REFERENCES users(id),
    player_b_id INTEGER REFERENCES users(id), -- NULL only for a knockout bye
    group_no INTEGER,                         -- groups format only: 0 = strongest group
    stage INTEGER,                            -- knockout only: bracket stage of this pairing
    slot INTEGER,                             -- knockout only: position within the stage, top to bottom
    status TEXT NOT NULL DEFAULT 'open',      -- open | reported | played | bye
    match_id INTEGER REFERENCES matches(id)   -- the reported/played match, if any
);
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl_type_and_default: str) -> bool:
    """Adds the column if the table doesn't have it yet; True if it was added just now."""
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type_and_default}")
    return column not in existing


def _migrate_to_multi_venue(conn: sqlite3.Connection) -> None:
    """One-time migration: pre-multi-venue databases have no venue_id/role on users and
    no venue_id on matches. If found, backfill everything into a single 'Default Venue'
    (promoting the earliest-registered user to admin) so existing data isn't orphaned.
    Each table's columns are checked independently so a fresh DB (which already has these
    columns baked into SCHEMA) is a no-op, regardless of which table's schema changed last."""
    users_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    matches_cols = {row["name"] for row in conn.execute("PRAGMA table_info(matches)").fetchall()}
    needs_backfill = "venue_id" not in users_cols

    if "venue_id" not in users_cols:
        conn.execute("ALTER TABLE users ADD COLUMN venue_id INTEGER")
    if "role" not in users_cols:
        conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'player'")
    if "venue_id" not in matches_cols:
        conn.execute("ALTER TABLE matches ADD COLUMN venue_id INTEGER")

    if not needs_backfill:
        return

    existing_user = conn.execute("SELECT id FROM users LIMIT 1").fetchone()
    if not existing_user:
        return

    cur = conn.execute(
        "INSERT INTO venues (name, slug, enabled_sports, created_at) VALUES (?, ?, ?, ?)",
        ("Default Venue", "default-venue", json.dumps(list(SPORTS)), iso(now_utc())),
    )
    default_venue_id = cur.lastrowid
    conn.execute("UPDATE users SET venue_id = ?", (default_venue_id,))
    conn.execute(
        "UPDATE matches SET venue_id = (SELECT venue_id FROM users WHERE users.id = matches.reporter_id)"
    )
    first_user = conn.execute("SELECT id FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
    conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (first_user["id"],))


def _migrate_email_uniqueness(conn: sqlite3.Connection) -> None:
    """Older databases have a global UNIQUE constraint on users.email, baked into the
    column definition. SQLite can't ALTER a column constraint, so if that's still there,
    rebuild the table with UNIQUE(email, venue_id) instead, preserving all data and ids."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'").fetchone()
    if row is None or "email TEXT NOT NULL UNIQUE" not in row["sql"]:
        return

    # Other tables have FK references to users(id); SQLite refuses to DROP a referenced table
    # with enforcement on, and this pragma can only change outside an active transaction.
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DROP TABLE IF EXISTS users_new")
    conn.execute(
        """
        CREATE TABLE users_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            password_hash TEXT,
            auth_provider TEXT NOT NULL DEFAULT 'password',
            provider_user_id TEXT,
            created_at TEXT NOT NULL,
            phone TEXT,
            venue_id INTEGER REFERENCES venues(id),
            role TEXT NOT NULL DEFAULT 'player',
            UNIQUE(email, venue_id)
        )
        """
    )
    conn.execute(
        "INSERT INTO users_new (id, name, email, password_hash, auth_provider, provider_user_id, "
        "created_at, phone, venue_id, role) "
        "SELECT id, name, email, password_hash, auth_provider, provider_user_id, "
        "created_at, phone, venue_id, role FROM users"
    )
    conn.execute("DROP TABLE users")
    conn.execute("ALTER TABLE users_new RENAME TO users")
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(SCHEMA)
        _ensure_column(conn, "matches", "sets_json", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "users", "phone", "TEXT")
        _ensure_column(conn, "venues", "address", "TEXT")
        _ensure_column(conn, "venues", "latitude", "REAL")
        _ensure_column(conn, "venues", "longitude", "REAL")
        _ensure_column(conn, "matches", "pairing_id", "INTEGER")
        _migrate_to_multi_venue(conn)
        _migrate_email_uniqueness(conn)
        # After the rebuild above, which only copies the columns it knows.
        _ensure_column(conn, "users", "removed_at", "TEXT")
        _ensure_column(conn, "users", "lang", "TEXT NOT NULL DEFAULT 'cs'")
        _ensure_column(conn, "users", "notify", "INTEGER NOT NULL DEFAULT 1")
        if _ensure_column(conn, "users", "email_verified_at", "TEXT"):
            # Accounts from before confirmation existed are not asked to confirm.
            conn.execute("UPDATE users SET email_verified_at = created_at")
        # Sessions from before tokens were stored hashed (a raw token is 43 characters long).
        for row in conn.execute("SELECT id, token FROM sessions WHERE length(token) != 64").fetchall():
            conn.execute("UPDATE sessions SET token = ? WHERE id = ?", (token_hash(row["token"]), row["id"]))
        _ensure_column(conn, "venues", "invite_code", "TEXT")
        for row in conn.execute("SELECT id FROM venues WHERE invite_code IS NULL").fetchall():
            conn.execute("UPDATE venues SET invite_code = ? WHERE id = ?", (new_invite_code(conn), row["id"]))
        conn.commit()
    finally:
        conn.close()


@contextmanager
def db_session():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def db_dep():
    with db_session() as conn:
        yield conn


# --------------------------------------------------------------------------
# e-mail (stdlib only; does nothing unless MAIL_ON)
# --------------------------------------------------------------------------

SPORT_NAMES = {
    "cs": {"squash": "squash", "badminton": "badminton", "table_tennis": "stolní tenis"},
    "en": {"squash": "squash", "badminton": "badminton", "table_tennis": "table tennis"},
}

# key -> language -> (subject, body). Each user gets their own language (users.lang, which
# follows the language they use the app in). A Czech date already ends with a full stop.
MAILS = {
    "round_open": {
        "cs": ("Rally: kolo {n} nabírá hráče",
               "Kolo {n} ({sport}) nabírá hráče. Přihlas se do {signup_day}, hraje se do {play_day}\n\n{url}"),
        "en": ("Rally: round {n} is open",
               "Round {n} ({sport}) is open for signups. Sign up by {signup_day}; matches are played until {play_day}.\n\n{url}"),
    },
    "round_drawn": {
        "cs": ("Rally: kolo {n} je nalosované",
               "Kolo {n} ({sport}) je nalosované. Soupeře a kontakt na něj najdeš v aplikaci. Hraje se do {play_day}\n\n{url}"),
        "en": ("Rally: round {n} has been drawn",
               "Round {n} ({sport}) has been drawn. Your opponent and how to reach them are in the app. "
               "Matches are played until {play_day}.\n\n{url}"),
    },
    "bracket_next": {
        "cs": ("Rally: pavouk kola {n} pokračuje",
               "Postupuješ do další fáze pavouka. Nového soupeře a kontakt na něj najdeš v aplikaci.\n\n{url}"),
        "en": ("Rally: the round {n} bracket moves on",
               "You are through to the next stage of the bracket. Your new opponent and how to reach them are in the app.\n\n{url}"),
    },
    "result_reported": {
        "cs": ("Rally: {name} zapsal(a) výsledek",
               "{name} zapsal(a) výsledek vašeho zápasu:\n{name} {score} {opponent}\n\n"
               "Do {hours} hodin ho v aplikaci potvrď nebo rozporuj, jinak se potvrdí sám.\n\n{url}"),
        "en": ("Rally: {name} entered a result",
               "{name} entered the result of your match:\n{name} {score} {opponent}\n\n"
               "Confirm or dispute it in the app within {hours} hours, otherwise it confirms itself.\n\n{url}"),
    },
    "verify": {
        "cs": ("Rally: potvrď svůj e-mail",
               "Ahoj {name},\npotvrď prosím svůj e-mail pro ligu klubu {club}. Odkaz platí {hours} hodin:\n\n{link}\n\n"
               "Pokud ses do Rally neregistroval(a), tuhle zprávu ignoruj."),
        "en": ("Rally: confirm your e-mail",
               "Hi {name},\nplease confirm your e-mail for the {club} league. The link works for {hours} hours:\n\n{link}\n\n"
               "If you didn't sign up for Rally, ignore this message."),
    },
    "reset": {
        "cs": ("Rally: nové heslo",
               "Ahoj {name},\ntímhle odkazem si nastavíš nové heslo do ligy klubu {club}. Platí {minutes} minut:\n\n{link}\n\n"
               "Pokud jsi o nové heslo nežádal(a), tuhle zprávu ignoruj. Heslo zůstává stejné."),
        "en": ("Rally: new password",
               "Hi {name},\nuse this link to set a new password for the {club} league. It works for {minutes} minutes:\n\n{link}\n\n"
               "If you didn't ask for a new password, ignore this message. Your password stays the same."),
    },
}


def _deliver(messages: list) -> None:
    try:
        if RESEND_API_KEY:
            for recipient, subject, body in messages:
                request = urllib.request.Request(
                    "https://api.resend.com/emails",
                    data=json.dumps({"from": MAIL_FROM, "to": [recipient], "subject": subject, "text": body}).encode(),
                    # Resend turns away requests without a User-Agent of their own.
                    headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json",
                             "User-Agent": "rally-league/1.0"},
                )
                urllib.request.urlopen(request, timeout=20).close()
            return
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if SMTP_USER:
                smtp.login(SMTP_USER, SMTP_PASSWORD or "")
            for recipient, subject, body in messages:
                message = EmailMessage()
                message["From"], message["To"], message["Subject"] = MAIL_FROM, recipient, subject
                message.set_content(body)
                smtp.send_message(message)
    except Exception as exc:  # a mail service being down must never break the league
        print(f"[mail] sending {len(messages)} message(s) failed: {exc}")


def send_mail(messages: list) -> None:
    """Sends (recipient, subject, body) plain-text messages on a thread, so the request that
    caused them doesn't wait for the mail service."""
    # ponytail: the thread starts before the request's transaction commits, so a request that
    # then fails has still sent its mail. Queue in a table and send from the sweep if that bites.
    if MAIL_ON and messages:
        threading.Thread(target=_deliver, args=(messages,), daemon=True).start()


def day_in(lang: str, iso_string: str) -> str:
    """'9. 12.' / '9 Dec'. Deadlines are stored as the end of a day, so the UTC date is the
    day meant."""
    day = parse_iso(iso_string)
    return f"{day.day}. {day.month}." if lang == "cs" else f"{day.day} {day.strftime('%b')}"


def mail_users(conn: sqlite3.Connection, user_ids, key: str, **values) -> None:
    """Sends the MAILS[key] message to each of the users in their own language. A value named
    *_day is a stored deadline and `sport` a sport's key; both are put into that language.
    News about the league skips players who switched it off (users.notify); the links for
    confirming an address and resetting a password are always sent."""
    ids = [user_id for user_id in user_ids if user_id]
    if not ids:
        return
    wanted = "" if key in ("verify", "reset") else "AND notify = 1 "
    rows = conn.execute(
        f"SELECT email, lang FROM users WHERE removed_at IS NULL {wanted}AND id IN ({','.join('?' * len(ids))})", ids
    ).fetchall()
    messages = []
    for row in rows:
        lang = row["lang"] if row["lang"] in SPORT_NAMES else "cs"
        shown = {
            name: day_in(lang, value) if name.endswith("_day") else SPORT_NAMES[lang][value] if name == "sport" else value
            for name, value in values.items()
        }
        subject, body = MAILS[key][lang]
        messages.append((row["email"], subject.format(**shown), body.format(url=PUBLIC_URL, **shown)))
    send_mail(messages)


def new_email_token(conn: sqlite3.Connection, user_id: int, kind: str, lifetime: timedelta) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO email_tokens (token_hash, user_id, kind, expires_at) VALUES (?, ?, ?, ?)",
        (token_hash(token), user_id, kind, iso(now_utc() + lifetime)),
    )
    return token


def use_email_token(conn: sqlite3.Connection, token: str, kind: str) -> sqlite3.Row:
    """The user a link from an e-mail belongs to. A link works once: using it also throws
    away the user's other links of that kind."""
    row = conn.execute(
        "SELECT users.*, email_tokens.expires_at AS link_expires_at FROM email_tokens "
        "JOIN users ON users.id = email_tokens.user_id "
        "WHERE token_hash = ? AND kind = ? AND users.removed_at IS NULL",
        (token_hash(token), kind),
    ).fetchone()
    if row is None or parse_iso(row["link_expires_at"]) <= now_utc():
        raise HTTPException(400, "This link is no longer valid")
    conn.execute("DELETE FROM email_tokens WHERE user_id = ? AND kind = ?", (row["id"], kind))
    return row


def send_link(conn: sqlite3.Connection, user: sqlite3.Row, kind: str) -> None:
    """Mails the user a one-time link: 'verify' confirms their address, 'reset' lets them set
    a new password. Both open a page of the frontend (/auth/verify, /auth/reset)."""
    lifetime = timedelta(hours=VERIFY_LINK_HOURS) if kind == "verify" else timedelta(minutes=RESET_LINK_MINUTES)
    token = new_email_token(conn, user["id"], kind, lifetime)
    club = conn.execute("SELECT name FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()["name"]
    mail_users(
        conn, [user["id"]], kind, name=user["name"].split()[0], club=club, link=f"{PUBLIC_URL}/auth/{kind}?token={token}",
        hours=VERIFY_LINK_HOURS, minutes=RESET_LINK_MINUTES,
    )


# --------------------------------------------------------------------------
# rating helpers
# --------------------------------------------------------------------------

def ensure_ratings_rows(conn: sqlite3.Connection, user_id: int) -> None:
    ts = iso(now_utc())
    for sport in SPORTS:
        conn.execute(
            "INSERT OR IGNORE INTO ratings (user_id, sport, rating, matches_played, updated_at) "
            "VALUES (?, ?, ?, 0, ?)",
            (user_id, sport, DEFAULT_RATING, ts),
        )


def get_rating(conn: sqlite3.Connection, user_id: int, sport: str) -> float:
    row = conn.execute(
        "SELECT rating FROM ratings WHERE user_id = ? AND sport = ?", (user_id, sport)
    ).fetchone()
    return row["rating"] if row else DEFAULT_RATING


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "venue"


def unique_venue_slug(conn: sqlite3.Connection, name: str) -> str:
    base = slugify(name)
    slug = base
    n = 2
    while conn.execute("SELECT 1 FROM venues WHERE slug = ?", (slug,)).fetchone():
        slug = f"{base}-{n}"
        n += 1
    return slug


def new_invite_code(conn: sqlite3.Connection) -> str:
    """Eight characters a player types (or gets in a link) to join a club. No 0/O or 1/I, so
    it survives being read out loud."""
    while True:
        code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        if not conn.execute("SELECT 1 FROM venues WHERE invite_code = ?", (code,)).fetchone():
            return code


def require_sport_enabled(conn: sqlite3.Connection, venue_id: int, sport: str) -> None:
    venue = conn.execute("SELECT enabled_sports FROM venues WHERE id = ?", (venue_id,)).fetchone()
    if not venue or sport not in json.loads(venue["enabled_sports"]):
        raise HTTPException(404, "Sport not offered at this venue")


def required_set_wins(format_sets: int) -> int:
    """Best-of-N sets are won by whoever reaches this many set wins first."""
    return (format_sets + 1) // 2


def analyze_sets(sets: list[dict], reporter_is_winner: bool) -> tuple[int, int, int, int]:
    """Returns (sets_won_winner, sets_won_loser, points_won_winner, points_won_loser)."""
    sets_won_reporter = sum(1 for s in sets if s["reporter_points"] > s["opponent_points"])
    sets_won_opponent = len(sets) - sets_won_reporter
    points_reporter = sum(s["reporter_points"] for s in sets)
    points_opponent = sum(s["opponent_points"] for s in sets)
    if reporter_is_winner:
        return sets_won_reporter, sets_won_opponent, points_reporter, points_opponent
    return sets_won_opponent, sets_won_reporter, points_opponent, points_reporter


def match_rating_delta(
    winner_rating: float,
    loser_rating: float,
    sets_won_winner: int,
    sets_won_loser: int,
    points_won_winner: int,
    points_won_loser: int,
) -> float:
    total_sets = sets_won_winner + sets_won_loser
    total_points = points_won_winner + points_won_loser
    performance_share_winner = SET_SHARE_WEIGHT * (sets_won_winner / total_sets) + POINT_SHARE_WEIGHT * (
        points_won_winner / total_points
    )
    margin_factor = max(0.0, 2 * (performance_share_winner - 0.5))
    format_weight = FORMAT_WEIGHT_BY_SETS_PLAYED.get(total_sets, 1.0)
    pool = MAX_MATCH_POINTS * format_weight
    expected_winner = 1 / (1 + 10 ** ((loser_rating - winner_rating) / 400))
    return pool * margin_factor * (1 - expected_winner)


def apply_elo(
    conn: sqlite3.Connection,
    winner_id: int,
    loser_id: int,
    sport: str,
    sets_won_winner: int,
    sets_won_loser: int,
    points_won_winner: int,
    points_won_loser: int,
) -> tuple[float, float, float, float]:
    """Updates both players' ratings, returns (winner_before, winner_after, loser_before, loser_after)."""
    winner_before = get_rating(conn, winner_id, sport)
    loser_before = get_rating(conn, loser_id, sport)
    delta = match_rating_delta(
        winner_before, loser_before, sets_won_winner, sets_won_loser, points_won_winner, points_won_loser
    )
    winner_after = winner_before + delta
    loser_after = loser_before - delta
    ts = iso(now_utc())
    conn.execute(
        "UPDATE ratings SET rating = ?, matches_played = matches_played + 1, updated_at = ? "
        "WHERE user_id = ? AND sport = ?",
        (winner_after, ts, winner_id, sport),
    )
    conn.execute(
        "UPDATE ratings SET rating = ?, matches_played = matches_played + 1, updated_at = ? "
        "WHERE user_id = ? AND sport = ?",
        (loser_after, ts, loser_id, sport),
    )
    return winner_before, winner_after, loser_before, loser_after


# --------------------------------------------------------------------------
# match resolution
# --------------------------------------------------------------------------

def resolve_match(conn: sqlite3.Connection, match: sqlite3.Row, outcome: Literal["confirmed", "auto_confirmed", "disputed"]) -> None:
    """Applies a terminal transition to a pending match. Caller must have verified it's still pending."""
    now = iso(now_utc())

    if outcome == "disputed":
        conn.execute(
            "UPDATE matches SET status = 'voided', void_reason = 'disputed', resolved_at = ? WHERE id = ?",
            (now, match["id"]),
        )
        conn.execute(
            "UPDATE confirmations SET action = 'disputed', responded_at = ? WHERE match_id = ?",
            (now, match["id"]),
        )
        # A disputed match still needs to be played (or re-reported), so reopen the pairing.
        conn.execute(
            "UPDATE pairings SET status = 'open', match_id = NULL WHERE id = ?", (match["pairing_id"],)
        )
        return

    reporter_is_winner = match["winner_id"] == match["reporter_id"]
    loser_id = match["opponent_id"] if reporter_is_winner else match["reporter_id"]
    sets = json.loads(match["sets_json"])
    sets_won_winner, sets_won_loser, points_won_winner, points_won_loser = analyze_sets(sets, reporter_is_winner)
    winner_before, winner_after, loser_before, loser_after = apply_elo(
        conn, match["winner_id"], loser_id, match["sport"],
        sets_won_winner, sets_won_loser, points_won_winner, points_won_loser,
    )
    conn.execute(
        "UPDATE matches SET status = ?, resolved_at = ?, "
        "rating_winner_before = ?, rating_winner_after = ?, "
        "rating_loser_before = ?, rating_loser_after = ? WHERE id = ?",
        (outcome, now, winner_before, winner_after, loser_before, loser_after, match["id"]),
    )
    conn.execute(
        "UPDATE confirmations SET action = ?, responded_at = ? WHERE match_id = ?",
        (outcome, now, match["id"]),
    )
    conn.execute("UPDATE pairings SET status = 'played' WHERE id = ?", (match["pairing_id"],))


def resolve_if_expired(conn: sqlite3.Connection, match: sqlite3.Row) -> sqlite3.Row:
    """Lazily auto-confirms a pending match whose 24h window has passed. Returns a fresh row."""
    if match["status"] == "pending" and parse_iso(match["confirm_deadline"]) <= now_utc():
        resolve_match(conn, match, "auto_confirmed")
        match = conn.execute("SELECT * FROM matches WHERE id = ?", (match["id"],)).fetchone()
    return match


def sweep_expired(conn: sqlite3.Connection) -> int:
    rows = conn.execute(
        "SELECT * FROM matches WHERE status = 'pending' AND confirm_deadline <= ?",
        (iso(now_utc()),),
    ).fetchall()
    for row in rows:
        resolve_match(conn, row, "auto_confirmed")
    advance_rounds(conn)
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (iso(now_utc()),))
    conn.execute("DELETE FROM email_tokens WHERE expires_at <= ?", (iso(now_utc()),))
    purge_unconfirmed(conn)
    return len(rows)


def purge_unconfirmed(conn: sqlite3.Connection) -> None:
    """Deletes accounts whose e-mail was never confirmed, e.g. somebody typed an address that
    isn't theirs. Such an account never got a session, so nothing in the league points at it.
    A club whose founder never confirmed goes with them."""
    if not MAIL_ON:
        return
    stale = conn.execute(
        "SELECT id, venue_id FROM users WHERE email_verified_at IS NULL AND removed_at IS NULL AND created_at <= ?",
        (iso(now_utc() - timedelta(days=UNVERIFIED_KEEP_DAYS)),),
    ).fetchall()
    for row in stale:
        for table in ("ratings", "email_tokens", "sessions"):
            conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (row["id"],))
        conn.execute("DELETE FROM users WHERE id = ?", (row["id"],))
        if not conn.execute("SELECT 1 FROM users WHERE venue_id = ?", (row["venue_id"],)).fetchone():
            conn.execute("DELETE FROM venues WHERE id = ?", (row["venue_id"],))


# --------------------------------------------------------------------------
# league
# --------------------------------------------------------------------------

def create_round(
    conn: sqlite3.Connection,
    venue_id: int,
    sport: str,
    signup_deadline: datetime,
    play_deadline: datetime,
    format_sets: int = DEFAULT_LEAGUE_FORMAT_SETS,
    format: str = "draw",
    group_size: Optional[int] = None,
) -> sqlite3.Row:
    """Opens signup for the next numbered round of a venue's league in one sport."""
    number = conn.execute(
        "SELECT COALESCE(MAX(number), 0) + 1 FROM rounds WHERE venue_id = ? AND sport = ?", (venue_id, sport)
    ).fetchone()[0]
    cur = conn.execute(
        "INSERT INTO rounds (venue_id, sport, number, status, signup_deadline, play_deadline, format_sets, "
        "format, group_size, created_at) VALUES (?, ?, ?, 'signup', ?, ?, ?, ?, ?, ?)",
        (venue_id, sport, number, iso(signup_deadline), iso(play_deadline), format_sets,
         format, group_size if format == "groups" else None, iso(now_utc())),
    )
    return conn.execute("SELECT * FROM rounds WHERE id = ?", (cur.lastrowid,)).fetchone()


def split_into_groups(players: list, max_size: int) -> list:
    """Splits a strongest-first player list into contiguous groups (strongest group first) of
    at most max_size, with sizes balanced so no group has more than one extra player than
    another (9 players, max 4 -> 3/3/3, not 4/4/1)."""
    if not players:
        return []
    group_count = math.ceil(len(players) / max_size)
    base, extra = divmod(len(players), group_count)
    groups = []
    start = 0
    for i in range(group_count):
        size = base + (1 if i < extra else 0)
        groups.append(players[start:start + size])
        start += size
    return groups


def pair_players(player_ids: list, recent_opponents: dict) -> list:
    """Pairs up a strongest-first list of players. Each player in turn gets the closest-ranked
    remaining player they haven't met recently, or simply the closest-ranked one if they have
    recently met everybody left. Pure function (no DB), so the draw logic is testable on its own."""
    # ponytail: greedy, so the last pairs drawn can be rematches a smarter search would avoid.
    # Upgrade to backtracking / max-weight matching if players complain about repeats.
    pool = list(player_ids)
    pairs = []
    while len(pool) >= 2:
        player = pool.pop(0)
        avoid = recent_opponents.get(player, set())
        index = next((i for i, other in enumerate(pool) if other not in avoid), 0)
        pairs.append((player, pool.pop(index)))
    return pairs


def bracket_order(size: int) -> list:
    """Seed numbers in bracket slot order for a power-of-two field, built so the top seeds can
    only meet late: 8 -> [1, 8, 4, 5, 2, 7, 3, 6] (1 plays 8, 4 plays 5, ...; 1 and 2 are in
    opposite halves)."""
    order = [1]
    while len(order) < size:
        field = len(order) * 2
        order = [seed for top in order for seed in (top, field + 1 - top)]
    return order


def stage_deadline(play_deadline: datetime, entrants: int) -> datetime:
    """When a knockout stage with this many entrants ends: the time left until the round's
    play deadline is split evenly over the stages still to come (8 entrants -> 3 stages
    including this one), so the admin only ever sets one date."""
    # ponytail: a stage that ends late (waiting on a confirmation) eats into the next one's time.
    # Give stages a minimum length if that turns out to squeeze real matches.
    now = now_utc()
    return now + (play_deadline - now) / (entrants.bit_length() - 1)


def create_knockout_stage(conn: sqlite3.Connection, round_row: sqlite3.Row, stage: int, entrants: list) -> None:
    """Creates one bracket stage from its entrants in slot order (None = nobody arrived in
    that position). Neighbours play each other; a player whose neighbour is missing gets a bye;
    an empty pair of positions leaves a hole."""
    for slot in range(len(entrants) // 2):
        player_a, player_b = entrants[2 * slot], entrants[2 * slot + 1]
        if player_a and player_b:
            conn.execute(
                "INSERT INTO pairings (round_id, player_a_id, player_b_id, stage, slot) VALUES (?, ?, ?, ?, ?)",
                (round_row["id"], player_a, player_b, stage, slot),
            )
        elif player_a or player_b:
            conn.execute(
                "INSERT INTO pairings (round_id, player_a_id, stage, slot, status) VALUES (?, ?, ?, ?, 'bye')",
                (round_row["id"], player_a or player_b, stage, slot),
            )
    deadline = stage_deadline(parse_iso(round_row["play_deadline"]), len(entrants))
    conn.execute(
        "UPDATE rounds SET stage = ?, stage_deadline = ? WHERE id = ?", (stage, iso(deadline), round_row["id"])
    )


def advance_knockout(conn: sqlite3.Connection, round_row: sqlite3.Row) -> None:
    """Moves a knockout round on to its next stage (or finishes it after the final) once the
    current stage is settled: every match played, or the stage deadline passed. A result that
    is reported but not yet confirmed holds the stage open until it resolves (at most
    CONFIRM_WINDOW_HOURS). Loops because a new stage can consist of byes only."""
    while round_row["status"] == "playing":
        stage = round_row["stage"]
        rows = conn.execute(
            "SELECT pairings.*, matches.winner_id FROM pairings "
            "LEFT JOIN matches ON matches.id = pairings.match_id "
            "WHERE pairings.round_id = ? AND pairings.stage = ? ORDER BY pairings.slot",
            (round_row["id"], stage),
        ).fetchall()
        statuses = {r["status"] for r in rows}
        if "reported" in statuses:
            return
        if "open" in statuses and parse_iso(round_row["stage_deadline"]) > now_utc():
            return

        # The first stage always has a row (match or bye) in every slot, so its row count is
        # the bracket's width; each later stage has half the slots of the one before.
        first_stage_slots = conn.execute(
            "SELECT COUNT(*) FROM pairings WHERE round_id = ? AND stage = 1", (round_row["id"],)
        ).fetchone()[0]
        slots = first_stage_slots >> (stage - 1)
        if slots <= 1:
            conn.execute("UPDATE rounds SET status = 'finished' WHERE id = ?", (round_row["id"],))
            return

        # Compare-and-swap on the stage number so a lazy read and the background sweep can't
        # both build the next stage.
        claimed = conn.execute(
            "UPDATE rounds SET stage = ? WHERE id = ? AND stage = ? AND status = 'playing'",
            (stage + 1, round_row["id"], stage),
        )
        if claimed.rowcount == 0:
            return
        advancing = {}
        for r in rows:
            if r["status"] == "played":
                advancing[r["slot"]] = r["winner_id"]
            elif r["status"] == "bye":
                advancing[r["slot"]] = r["player_a_id"]
            # else: still open at the deadline = unplayed, and both players are out.
        create_knockout_stage(conn, round_row, stage + 1, [advancing.get(slot) for slot in range(slots)])
        mail_users(conn, advancing.values(), "bracket_next", n=round_row["number"])
        round_row = conn.execute("SELECT * FROM rounds WHERE id = ?", (round_row["id"],)).fetchone()


def draw_round(conn: sqlite3.Connection, round_row: sqlite3.Row) -> None:
    """Closes signup and creates the round's pairings according to its format: signup ->
    playing. With fewer than two players there is nothing to play and the round goes straight
    to finished.

    draw:   one opponent each, via pair_players. With an odd number of signups whoever signed
            up last sits the round out (a bye).
    groups: rating-ordered groups via split_into_groups, then every pair within a group
            (round robin). Nobody sits out; a group may just have an odd number of players.
    knockout: the first stage of a bracket seeded by rating; the field is padded to a power of
            two with byes, which bracket_order hands to the top seeds."""
    # Claim the round first: if a lazy read and the background sweep race to draw the same
    # round, only one UPDATE matches a row and the other caller backs off.
    claimed = conn.execute(
        "UPDATE rounds SET status = 'playing' WHERE id = ? AND status = 'signup'", (round_row["id"],)
    )
    if claimed.rowcount == 0:
        return

    players = [
        r["user_id"]
        for r in conn.execute(
            "SELECT user_id FROM round_signups WHERE round_id = ? ORDER BY created_at, user_id", (round_row["id"],)
        ).fetchall()
    ]
    round_format = round_row["format"]
    if round_format == "draw" and len(players) % 2 == 1:
        players.pop()
    if len(players) < 2:
        conn.execute("UPDATE rounds SET status = 'finished' WHERE id = ?", (round_row["id"],))
        return

    # Shuffle before the (stable) rating sort so equally rated players — everybody, in a
    # brand-new league — are drawn at random rather than in signup order.
    random.shuffle(players)
    players.sort(key=lambda user_id: get_rating(conn, user_id, round_row["sport"]), reverse=True)
    mail_users(
        conn, players, "round_drawn", n=round_row["number"], sport=round_row["sport"], play_day=round_row["play_deadline"]
    )

    if round_format == "knockout":
        size = 1 << (len(players) - 1).bit_length()     # next power of two >= player count
        entrants = [players[seed - 1] if seed <= len(players) else None for seed in bracket_order(size)]
        create_knockout_stage(conn, round_row, 1, entrants)
        return

    if round_format == "groups":
        for group_no, group in enumerate(split_into_groups(players, round_row["group_size"])):
            for player_a, player_b in combinations(group, 2):
                conn.execute(
                    "INSERT INTO pairings (round_id, player_a_id, player_b_id, group_no) VALUES (?, ?, ?, ?)",
                    (round_row["id"], player_a, player_b, group_no),
                )
        return

    recent_opponents: dict = {}
    for row in conn.execute(
        "SELECT pairings.player_a_id, pairings.player_b_id FROM pairings "
        "JOIN rounds ON rounds.id = pairings.round_id "
        "WHERE rounds.venue_id = ? AND rounds.sport = ? AND rounds.number >= ? "
        "AND pairings.player_b_id IS NOT NULL",
        (round_row["venue_id"], round_row["sport"], round_row["number"] - REMATCH_AVOID_ROUNDS),
    ).fetchall():
        recent_opponents.setdefault(row["player_a_id"], set()).add(row["player_b_id"])
        recent_opponents.setdefault(row["player_b_id"], set()).add(row["player_a_id"])

    for player_a, player_b in pair_players(players, recent_opponents):
        conn.execute(
            "INSERT INTO pairings (round_id, player_a_id, player_b_id) VALUES (?, ?, ?)",
            (round_row["id"], player_a, player_b),
        )


def advance_rounds(conn: sqlite3.Connection) -> None:
    """Moves every round whose deadline has passed on to its next state. Like match
    auto-confirmation this runs both lazily (league endpoints call it before reading) and from
    the background sweep, so rounds advance even when nobody is using the app."""
    now = iso(now_utc())
    for row in conn.execute(
        "SELECT * FROM rounds WHERE status = 'signup' AND signup_deadline <= ?", (now,)
    ).fetchall():
        draw_round(conn, row)
    conn.execute(
        "UPDATE rounds SET status = 'finished' WHERE status = 'playing' AND format != 'knockout' "
        "AND play_deadline <= ?",
        (now,),
    )
    # A knockout round finishes itself after its final instead of at a fixed time.
    for row in conn.execute("SELECT * FROM rounds WHERE status = 'playing' AND format = 'knockout'").fetchall():
        advance_knockout(conn, row)


def get_pairing(conn: sqlite3.Connection, pairing_id: int) -> Optional[sqlite3.Row]:
    """A pairing plus the fields of its round needed to validate and store its match."""
    return conn.execute(
        "SELECT pairings.*, rounds.venue_id, rounds.sport, rounds.format_sets, rounds.status AS round_status, "
        "rounds.stage AS round_stage "
        "FROM pairings JOIN rounds ON rounds.id = pairings.round_id WHERE pairings.id = ?",
        (pairing_id,),
    ).fetchone()


def report_match(
    conn: sqlite3.Connection, pairing: sqlite3.Row, reporter_id: int, sets: list[dict], created: datetime
) -> sqlite3.Row:
    """Stores a pending match for a pairing (a row from get_pairing) and marks the pairing
    `reported`. The other player becomes the responder who confirms or disputes it. The caller
    is responsible for validating the scoreline."""
    opponent_id = pairing["player_b_id"] if reporter_id == pairing["player_a_id"] else pairing["player_a_id"]
    sets_won_reporter = sum(1 for s in sets if s["reporter_points"] > s["opponent_points"])
    winner_id = reporter_id if sets_won_reporter > len(sets) - sets_won_reporter else opponent_id
    cur = conn.execute(
        "INSERT INTO matches (sport, reporter_id, opponent_id, winner_id, status, created_at, confirm_deadline, "
        "sets_json, venue_id, pairing_id) VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
        (pairing["sport"], reporter_id, opponent_id, winner_id, iso(created),
         iso(created + timedelta(hours=CONFIRM_WINDOW_HOURS)), json.dumps(sets), pairing["venue_id"], pairing["id"]),
    )
    match_id = cur.lastrowid
    conn.execute(
        "INSERT INTO confirmations (match_id, responder_id, action) VALUES (?, ?, 'pending')", (match_id, opponent_id)
    )
    conn.execute("UPDATE pairings SET status = 'reported', match_id = ? WHERE id = ?", (match_id, pairing["id"]))
    return conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()




# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------

def create_session(conn: sqlite3.Connection, user_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    created = now_utc()
    expires = created + timedelta(days=SESSION_TTL_DAYS)
    conn.execute(
        "INSERT INTO sessions (user_id, token, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (user_id, token_hash(token), iso(created), iso(expires)),
    )
    return token, iso(expires)


def bearer_token(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing or malformed Authorization header")
    return authorization.removeprefix("Bearer ").strip()


def current_user(
    authorization: Optional[str] = Header(default=None),
    conn: sqlite3.Connection = Depends(db_dep),
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT sessions.*, users.id as uid, users.name, users.email "
        "FROM sessions JOIN users ON users.id = sessions.user_id "
        "WHERE token = ? AND users.removed_at IS NULL",
        (token_hash(bearer_token(authorization)),),
    ).fetchone()
    if row is None:
        raise HTTPException(401, "Invalid token")
    if parse_iso(row["expires_at"]) <= now_utc():
        raise HTTPException(401, "Token expired")
    return conn.execute("SELECT * FROM users WHERE id = ?", (row["uid"],)).fetchone()


def require_admin(user: sqlite3.Row) -> None:
    if user["role"] != "admin":
        raise HTTPException(403, "Only a venue admin can change this")


def other_member(conn: sqlite3.Connection, admin: sqlite3.Row, user_id: int) -> sqlite3.Row:
    """Another player of the admin's club, for the things an admin may do to an account."""
    require_admin(admin)
    row = conn.execute(
        "SELECT * FROM users WHERE id = ? AND venue_id = ? AND removed_at IS NULL", (user_id, admin["venue_id"])
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Player not found")
    if row["id"] == admin["id"]:
        raise HTTPException(400, "You can't do this to your own account")
    return row


# e-mail -> times of its recent wrong passwords
# ponytail: kept in memory (one process, forgotten on restart) and counted per e-mail, so
# somebody can lock a player out for a quarter of an hour by guessing.
_login_failures: dict = {}
# client address -> times of its recent calls to the sign-in endpoints (see auth_limit)
_auth_calls: dict = {}


def client_address(request: Request) -> str:
    """Who is calling. Behind proxies the connection comes from the proxy, so the address is
    taken from X-Forwarded-For, counted from the end: only the entries our own proxies added
    can be trusted, anything before them is whatever the caller typed."""
    forwarded = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if PROXY_HOPS and len(forwarded) >= PROXY_HOPS:
        return forwarded[-PROXY_HOPS]
    return request.client.host if request.client else "unknown"


def auth_limit(request: Request) -> None:
    """A dependency of the sign-in endpoints: refuses an address that calls them too often."""
    # ponytail: in memory like _login_failures, so one process only. Put a rate limit in the
    # reverse proxy or CDN in front (which also stops plain floods) if this isn't enough.
    address = client_address(request)
    since = now_utc() - timedelta(minutes=AUTH_WINDOW_MINUTES)
    calls = [at for at in _auth_calls.get(address, []) if at > since]
    if len(calls) >= AUTH_MAX_PER_ADDRESS:
        raise HTTPException(429, "Too many attempts, try again in a few minutes")
    if len(_auth_calls) > 10_000:
        _auth_calls.clear()
    _auth_calls[address] = calls + [now_utc()]


limited = [Depends(auth_limit)]
# e-mail -> when a reset link was last mailed to it, so the form can't be used to flood an inbox
_reset_mails: dict = {}


# --------------------------------------------------------------------------
# schemas (request/response)
# --------------------------------------------------------------------------

Lang = Literal["cs", "en"]


class VenueRegisterRequest(BaseModel):
    venue_name: str = Field(min_length=1, max_length=100, pattern=NO_CONTROL_CHARS)
    name: str = Field(min_length=1, max_length=100, pattern=NO_CONTROL_CHARS)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=200)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    lang: Lang = "cs"                # the language the form was filled in; e-mails follow it


class RegisterRequest(BaseModel):
    invite_code: str = Field(min_length=1, max_length=20)   # the club's code, from its admin
    name: str = Field(min_length=1, max_length=100, pattern=NO_CONTROL_CHARS)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=30)
    lang: Lang = "cs"


class EmailRequest(BaseModel):
    email: EmailStr


class TokenRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class PasswordResetRequest(TokenRequest):
    new_password: str = Field(min_length=8, max_length=200)


class ProfileUpdateRequest(BaseModel):
    """Only the fields that are sent change."""
    lang: Optional[Lang] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=100, pattern=NO_CONTROL_CHARS)
    phone: Optional[str] = Field(default=None, max_length=30)   # "" removes the number
    notify: Optional[bool] = None


class PasswordRequest(BaseModel):
    current_password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    venue_id: Optional[int] = None   # disambiguates when the same email exists at multiple venues


class PasswordChangeRequest(PasswordRequest):
    new_password: str = Field(min_length=8, max_length=200)


class AdminPlayerOut(BaseModel):
    """What the club's admin sees of a member."""
    id: int
    name: str
    email: EmailStr
    phone: Optional[str]
    role: str
    created_at: str


class PlayerOut(BaseModel):
    """What other players at the venue may see of a user: no contact details."""
    id: int
    name: str


class UserOut(BaseModel):
    id: int
    name: str
    email: EmailStr
    role: str
    venue_id: int
    created_at: str
    lang: str
    email_verified: bool
    phone: Optional[str]
    notify: bool


class VenueOut(BaseModel):
    id: int
    name: str
    slug: str
    enabled_sports: list[str]
    address: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    invite_code: Optional[str] = None   # only sent to the club's admin


class VenueSummaryOut(BaseModel):
    id: int
    name: str
    address: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]


class VenueSportsUpdateRequest(BaseModel):
    enabled_sports: list[SportLiteral] = Field(min_length=1)


class RatingOut(BaseModel):
    sport: str
    rating: float
    matches_played: int


class UserProfileOut(UserOut):
    ratings: list[RatingOut]


class LoginResponse(BaseModel):
    choose_venue: bool = False
    verify_email: bool = False       # the account exists but its e-mail isn't confirmed yet: no token
    token: Optional[str] = None
    expires_at: Optional[str] = None
    user: Optional[UserOut] = None
    venues: Optional[list[VenueSummaryOut]] = None


class SetScore(BaseModel):
    reporter_points: int = Field(ge=0)
    opponent_points: int = Field(ge=0)


class MatchCreateRequest(BaseModel):
    pairing_id: int
    sets: list[SetScore] = Field(min_length=1, max_length=5)


class MatchOut(BaseModel):
    id: int
    sport: str
    reporter_id: int
    opponent_id: int
    winner_id: int
    status: str
    void_reason: Optional[str]
    created_at: str
    confirm_deadline: str
    resolved_at: Optional[str]
    sets: list[SetScore]
    rating_winner_before: Optional[float]
    rating_winner_after: Optional[float]
    rating_loser_before: Optional[float]
    rating_loser_after: Optional[float]
    pairing_id: Optional[int]


class StandingOut(BaseModel):
    user_id: int
    name: str
    rating: float
    played: int
    won: int
    lost: int
    rank: int


class RoundCreateRequest(BaseModel):
    sport: SportLiteral
    signup_deadline: str
    play_deadline: str
    format_sets: Literal[1, 3, 5] = DEFAULT_LEAGUE_FORMAT_SETS
    format: RoundFormat = "draw"
    # Groups format only. At least 3 so balancing can never leave a player alone in a group.
    group_size: int = Field(default=DEFAULT_GROUP_SIZE, ge=3, le=8)


class RoundUpdateRequest(BaseModel):
    signup_deadline: Optional[str] = None
    play_deadline: Optional[str] = None


class OpponentContactOut(BaseModel):
    email: EmailStr
    phone: Optional[str]


class PairingOut(BaseModel):
    id: int
    player_a_id: int
    player_a_name: str
    player_b_id: Optional[int]       # None for a knockout bye
    player_b_name: Optional[str]
    group: Optional[str]             # 'A', 'B', ... in a groups round, else None
    stage: Optional[int]             # knockout only
    slot: Optional[int]              # knockout only
    # open | reported | played | bye, plus `unplayed`: derived (never stored) for a pairing
    # still open after its round or knockout stage ended.
    status: str
    match_id: Optional[int]
    winner_id: Optional[int]         # set once the match is confirmed
    # Only on the requesting user's own pairings: how to reach the opponent.
    opponent_contact: Optional[OpponentContactOut] = None


class GroupStandingOut(BaseModel):
    user_id: int
    name: str
    played: int
    won: int
    lost: int


class GroupOut(BaseModel):
    name: str
    standings: list[GroupStandingOut]


class RoundOut(BaseModel):
    id: int
    sport: str
    number: int
    status: str                      # signup | playing | finished
    format: str                      # draw | groups | knockout
    group_size: Optional[int]
    stage: Optional[int]             # knockout only: stage being played
    stage_deadline: Optional[str]
    signup_deadline: str
    play_deadline: str
    format_sets: int
    signup_count: int
    signed_up: bool                  # is the requesting user signed up?
    signups: list[PlayerOut]         # who is in so far; only while signup is open
    pairings: list[PairingOut]
    groups: list[GroupOut]           # group tables, strongest group first; empty in a draw round


# --------------------------------------------------------------------------
# app
# --------------------------------------------------------------------------

app = FastAPI(title="Rally", description="Racket-sports club league backend")


class Hardening:
    """Two things every request gets. Its body stops being read once it passes MAX_BODY_BYTES,
    so nobody can make the server hold megabytes in memory (counted as it arrives: a
    Content-Length can lie and a chunked body has none). And every answer says that it must
    not be cached, since most of them hold somebody's data, nor guessed to be another type."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > MAX_BODY_BYTES:
                raise HTTPException(413, "Request body too large")
            return message

        async def marked(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []),
                                      (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff")]
            await send(message)

        await self.inner(scope, counted, marked)


app.add_middleware(Hardening)

_sweep_task: Optional[asyncio.Task] = None


def _sweep_once() -> int:
    with db_session() as conn:
        return sweep_expired(conn)


async def auto_confirm_loop():
    """Background loop: periodically resolves pending matches past their 24h deadline and
    advances league rounds past theirs (draw, finish), so neither depends on someone
    happening to hit the API."""
    while True:
        try:
            resolved = await asyncio.to_thread(_sweep_once)
            if resolved:
                print(f"[auto-confirm] resolved {resolved} expired match(es)")
        except Exception as exc:  # keep the loop alive across transient DB errors
            print(f"[auto-confirm] sweep failed: {exc}")
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)


@app.on_event("startup")
async def _startup():
    init_db()
    global _sweep_task
    _sweep_task = asyncio.create_task(auto_confirm_loop())


@app.on_event("shutdown")
async def _shutdown():
    if _sweep_task is not None:
        _sweep_task.cancel()
        try:
            await _sweep_task
        except asyncio.CancelledError:
            pass


def row_to_user_out(row: sqlite3.Row) -> UserOut:
    return UserOut(
        id=row["id"], name=row["name"], email=row["email"],
        role=row["role"], venue_id=row["venue_id"], created_at=row["created_at"],
        lang=row["lang"], email_verified=bool(row["email_verified_at"]),
        phone=row["phone"], notify=bool(row["notify"]),
    )


def row_to_venue_out(row: sqlite3.Row, user: sqlite3.Row) -> VenueOut:
    return VenueOut(
        id=row["id"], name=row["name"], slug=row["slug"], enabled_sports=json.loads(row["enabled_sports"]),
        address=row["address"], latitude=row["latitude"], longitude=row["longitude"],
        invite_code=row["invite_code"] if user["role"] == "admin" else None,
    )


def row_to_match_out(row: sqlite3.Row) -> MatchOut:
    fields = {k: row[k] for k in MatchOut.model_fields.keys() if k != "sets"}
    fields["sets"] = json.loads(row["sets_json"])
    return MatchOut(**fields)


def start_account(conn: sqlite3.Connection, user_id: int) -> LoginResponse:
    """The end of both registrations. With mail on, the new user first has to open the link
    we send them (verify_email, no token); otherwise they are signed in straight away."""
    ensure_ratings_rows(conn, user_id)
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row["email_verified_at"]:
        send_link(conn, row, "verify")
        return LoginResponse(verify_email=True)
    token, expires_at = create_session(conn, user_id)
    return LoginResponse(token=token, expires_at=expires_at, user=row_to_user_out(row))


@app.get("/meta")
def meta():
    """What the sign-in page needs to know before anybody is signed in."""
    return {"mail": MAIL_ON, "venue_signup": VENUE_SIGNUP_OPEN,
            "controller": CONTROLLER, "privacy_contact": PRIVACY_CONTACT, "processors": PROCESSORS}


# ---- venues ----

@app.post("/venues/register", response_model=LoginResponse, status_code=201, dependencies=limited)
def register_venue(body: VenueRegisterRequest, conn: sqlite3.Connection = Depends(db_dep)):
    if not VENUE_SIGNUP_OPEN:
        raise HTTPException(403, "Registering new clubs is switched off")
    existing_venue = conn.execute(
        "SELECT id FROM venues WHERE name = ? COLLATE NOCASE", (body.venue_name,)
    ).fetchone()
    if existing_venue:
        raise HTTPException(409, "A venue with this name already exists")
    slug = unique_venue_slug(conn, body.venue_name)
    cur = conn.execute(
        "INSERT INTO venues (name, slug, enabled_sports, address, latitude, longitude, created_at, invite_code) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (body.venue_name, slug, json.dumps(list(SPORTS)), body.address or None, body.latitude, body.longitude,
         iso(now_utc()), new_invite_code(conn)),
    )
    venue_id = cur.lastrowid
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash, phone, venue_id, role, auth_provider, created_at, lang, "
        "email_verified_at) VALUES (?, ?, ?, ?, ?, 'admin', 'password', ?, ?, ?)",
        (body.name, body.email, hash_password(body.password), body.phone or None, venue_id, iso(now_utc()),
         body.lang, None if MAIL_ON else iso(now_utc())),
    )
    return start_account(conn, cur.lastrowid)


@app.get("/venue", response_model=VenueOut)
def get_my_venue(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    if row is None:
        raise HTTPException(404, "Venue not found")
    return row_to_venue_out(row, user)


@app.patch("/venue/sports", response_model=VenueOut)
def update_venue_sports(
    body: VenueSportsUpdateRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    if user["role"] != "admin":
        raise HTTPException(403, "Only a venue admin can change this")
    conn.execute(
        "UPDATE venues SET enabled_sports = ? WHERE id = ?",
        (json.dumps(body.enabled_sports), user["venue_id"]),
    )
    row = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    return row_to_venue_out(row, user)


@app.post("/venue/invite-code", response_model=VenueOut)
def renew_invite_code(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """Replaces the club's invite code, for when the old one got to somebody it shouldn't have."""
    require_admin(user)
    conn.execute("UPDATE venues SET invite_code = ? WHERE id = ?", (new_invite_code(conn), user["venue_id"]))
    row = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    return row_to_venue_out(row, user)


# ---- auth ----

@app.post("/auth/register", response_model=LoginResponse, status_code=201, dependencies=limited)
def register(body: RegisterRequest, conn: sqlite3.Connection = Depends(db_dep)):
    """Joins a club. There is no public list of clubs: the invite code both finds the club and
    proves the admin let this person in."""
    venue = conn.execute(
        "SELECT id FROM venues WHERE invite_code = ?", (body.invite_code.strip().upper(),)
    ).fetchone()
    if venue is None:
        raise HTTPException(404, "No club has this invite code")
    existing = conn.execute(
        "SELECT id FROM users WHERE email = ? AND venue_id = ?", (body.email, venue["id"])
    ).fetchone()
    if existing:
        raise HTTPException(409, "You've already registered at this venue")
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash, phone, venue_id, role, auth_provider, created_at, lang, "
        "email_verified_at) VALUES (?, ?, ?, ?, ?, 'player', 'password', ?, ?, ?)",
        (body.name, body.email, hash_password(body.password), body.phone or None, venue["id"], iso(now_utc()),
         body.lang, None if MAIL_ON else iso(now_utc())),
    )
    return start_account(conn, cur.lastrowid)


@app.post("/auth/login", response_model=LoginResponse, dependencies=limited)
def login(body: LoginRequest, conn: sqlite3.Connection = Depends(db_dep)):
    key = body.email.lower()
    since = now_utc() - timedelta(minutes=LOGIN_WINDOW_MINUTES)
    failures = [at for at in _login_failures.get(key, []) if at > since]
    if len(failures) >= LOGIN_MAX_FAILURES:
        raise HTTPException(429, "Too many wrong passwords, try again in a few minutes")
    rows = conn.execute("SELECT * FROM users WHERE email = ? AND removed_at IS NULL", (body.email,)).fetchall()
    matches = [r for r in rows if r["password_hash"] and verify_password(body.password, r["password_hash"])]
    if not rows:
        verify_password(body.password, _NO_ACCOUNT_HASH)
    if not matches:
        if len(_login_failures) > 10_000:   # somebody is spraying addresses; don't let the dict grow
            _login_failures.clear()
        _login_failures[key] = failures + [now_utc()]
        raise HTTPException(401, "Invalid email or password")
    _login_failures.pop(key, None)

    if body.venue_id is not None:
        matches = [m for m in matches if m["venue_id"] == body.venue_id]
        if not matches:
            raise HTTPException(401, "Invalid email or password")

    if len(matches) > 1:
        venues = []
        for m in matches:
            v = conn.execute("SELECT * FROM venues WHERE id = ?", (m["venue_id"],)).fetchone()
            venues.append(
                VenueSummaryOut(id=v["id"], name=v["name"], address=v["address"], latitude=v["latitude"], longitude=v["longitude"])
            )
        return LoginResponse(choose_venue=True, venues=venues)

    row = matches[0]
    if not row["email_verified_at"]:
        if MAIL_ON:
            # Not an error response: an exception would roll the new link back out of the database.
            send_link(conn, row, "verify")
            return LoginResponse(verify_email=True)
        # Mail was switched off since they registered: nothing left to confirm with, so they
        # count as confirmed (and purge_unconfirmed() must not take a playing account).
        conn.execute("UPDATE users SET email_verified_at = ? WHERE id = ?", (iso(now_utc()), row["id"]))
    if not row["password_hash"].startswith(f"pbkdf2_sha256${PBKDF2_ITERATIONS}$"):
        # Hashed with fewer rounds than we use now; this is the one moment we hold the password.
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(body.password), row["id"]))
    token, expires_at = create_session(conn, row["id"])
    return LoginResponse(token=token, expires_at=expires_at, user=row_to_user_out(row))


@app.post("/auth/verify-email", response_model=LoginResponse, dependencies=limited)
def verify_email(body: TokenRequest, conn: sqlite3.Connection = Depends(db_dep)):
    """Opened from the confirmation e-mail: confirms the address and signs the user in."""
    user = use_email_token(conn, body.token, "verify")
    conn.execute("UPDATE users SET email_verified_at = ? WHERE id = ?", (iso(now_utc()), user["id"]))
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    token, expires_at = create_session(conn, row["id"])
    return LoginResponse(token=token, expires_at=expires_at, user=row_to_user_out(row))


@app.post("/auth/forgot-password", status_code=204, dependencies=limited)
def forgot_password(body: EmailRequest, conn: sqlite3.Connection = Depends(db_dep)):
    """Mails a reset link to every account with this address (one per club). Always answers
    the same, so nobody can use it to find out who is registered."""
    if not MAIL_ON:
        raise HTTPException(503, "This server can't send e-mail")
    key = body.email.lower()
    if key in _reset_mails and _reset_mails[key] > now_utc() - timedelta(minutes=5):
        return
    if len(_reset_mails) > 10_000:
        _reset_mails.clear()
    _reset_mails[key] = now_utc()
    for user in conn.execute(
        "SELECT * FROM users WHERE email = ? AND removed_at IS NULL AND password_hash IS NOT NULL", (body.email,)
    ).fetchall():
        send_link(conn, user, "reset")


@app.post("/auth/reset-password", response_model=LoginResponse, dependencies=limited)
def reset_password(body: PasswordResetRequest, conn: sqlite3.Connection = Depends(db_dep)):
    """Opened from the reset e-mail: sets the new password, signs every device out and this
    one in. Getting the mail also proves the address, so it counts as confirmed."""
    user = use_email_token(conn, body.token, "reset")
    conn.execute(
        "UPDATE users SET password_hash = ?, email_verified_at = COALESCE(email_verified_at, ?) WHERE id = ?",
        (hash_password(body.new_password), iso(now_utc()), user["id"]),
    )
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
    _login_failures.pop(user["email"].lower(), None)
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    token, expires_at = create_session(conn, row["id"])
    return LoginResponse(token=token, expires_at=expires_at, user=row_to_user_out(row))


@app.post("/auth/logout", status_code=204)
def logout(authorization: Optional[str] = Header(default=None), conn: sqlite3.Connection = Depends(db_dep)):
    conn.execute("DELETE FROM sessions WHERE token = ?", (token_hash(bearer_token(authorization)),))


# ---- users ----

@app.get("/users/me", response_model=UserProfileOut)
def get_me(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    return _profile(conn, user)


@app.get("/users", response_model=list[PlayerOut])
def list_users(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    rows = conn.execute("SELECT id, name FROM users WHERE venue_id = ? ORDER BY name", (user["venue_id"],)).fetchall()
    return [PlayerOut(id=r["id"], name=r["name"]) for r in rows]


@app.patch("/users/me", status_code=204)
def update_profile(body: ProfileUpdateRequest, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """The player corrects their own name and phone and switches the league's e-mails on or
    off. The app also sends the language the user reads it in; e-mails then use it."""
    # ponytail: the e-mail address can't be changed here, since a new one would have to be
    # confirmed before it replaces the old. Until then the operator changes it in the database.
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "phone" in changes:
        changes["phone"] = changes["phone"].strip() or None
    for column, value in changes.items():   # column names come from the model, not from the request
        conn.execute(f"UPDATE users SET {column} = ? WHERE id = ?", (value, user["id"]))


@app.get("/users/me/export")
def export_my_data(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """Everything the app keeps about the signed-in player, as JSON they can take elsewhere
    (GDPR: right of access and to data portability)."""
    me = user["id"]
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM users WHERE venue_id = ?", (user["venue_id"],))}
    matches = conn.execute("SELECT * FROM matches WHERE reporter_id = ? OR opponent_id = ? ORDER BY id", (me, me)).fetchall()
    return {
        "account": {
            **{k: user[k] for k in ("name", "email", "phone", "lang", "role", "created_at", "email_verified_at")},
            "notify": bool(user["notify"]),
        },
        "club": conn.execute("SELECT name FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()["name"],
        "ratings": [dict(r) for r in conn.execute(
            "SELECT sport, rating, matches_played, updated_at FROM ratings WHERE user_id = ? ORDER BY sport", (me,))],
        "round_signups": [dict(r) for r in conn.execute(
            "SELECT rounds.sport, rounds.number AS round, round_signups.created_at FROM round_signups "
            "JOIN rounds ON rounds.id = round_signups.round_id WHERE round_signups.user_id = ? ORDER BY round_signups.created_at",
            (me,))],
        "matches": [{
            "sport": m["sport"], "entered_at": m["created_at"], "status": m["status"],
            "opponent": names.get(m["opponent_id"] if m["reporter_id"] == me else m["reporter_id"]),
            "entered_by_me": m["reporter_id"] == me, "won": m["winner_id"] == me,
            # points of each set, the player who entered the result first
            "sets": [[s["reporter_points"], s["opponent_points"]] for s in json.loads(m["sets_json"])],
            "rating_before": m["rating_winner_before" if m["winner_id"] == me else "rating_loser_before"],
            "rating_after": m["rating_winner_after" if m["winner_id"] == me else "rating_loser_after"],
        } for m in matches],
    }


@app.post("/users/me/delete", status_code=204)
def delete_my_account(body: PasswordRequest, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """The player deletes their own account (GDPR: right to erasure). Asks for the password
    again, because it can't be undone."""
    if not user["password_hash"] or not verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(403, "The current password is wrong")
    if user["role"] == "admin":
        # ponytail: a club has one admin and no way to hand the role over, so the admin's
        # account is deleted by the operator. Add "make admin" and allow it here when needed.
        raise HTTPException(409, "The club's admin can't delete their account in the app. Write to the address on the privacy page.")
    erase_user(conn, user)


@app.post("/users/me/password", status_code=204)
def change_password(
    body: PasswordChangeRequest,
    authorization: Optional[str] = Header(default=None),
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    if not user["password_hash"] or not verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(403, "The current password is wrong")
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(body.new_password), user["id"]))
    # Whoever else was signed in with the old password is signed out; this device stays in.
    conn.execute(
        "DELETE FROM sessions WHERE user_id = ? AND token != ?", (user["id"], token_hash(bearer_token(authorization)))
    )


@app.get("/admin/players", response_model=list[AdminPlayerOut])
def list_members(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_admin(user)
    rows = conn.execute(
        "SELECT * FROM users WHERE venue_id = ? AND removed_at IS NULL ORDER BY name", (user["venue_id"],)
    ).fetchall()
    return [AdminPlayerOut(**{k: r[k] for k in AdminPlayerOut.model_fields}) for r in rows]


@app.post("/users/{user_id}/temporary-password")
def set_temporary_password(user_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """For a player who forgot theirs: the admin gets a new random password to pass on, and the
    player is signed out everywhere. The way back in that needs no e-mail."""
    member = other_member(conn, user, user_id)
    password = secrets.token_urlsafe(9)
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), member["id"]))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (member["id"],))
    return {"password": password}


@app.delete("/users/{user_id}", status_code=204)
def remove_member(user_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """The admin takes a player out of the club; same as the player deleting their account."""
    erase_user(conn, other_member(conn, user, user_id))


ERASED_NAME = {"cs": "Bývalý hráč", "en": "Former player"}


def erase_user(conn: sqlite3.Connection, user: sqlite3.Row) -> None:
    """Deletes everything that says who the player was: name, e-mail, phone, password,
    sessions and links. The row itself stays, because matches point at it: other players keep
    their results and ratings, only against a "former player". They leave the table and any
    signup that is still open; matches they were still due to play go unplayed. The e-mail
    address is free to register again."""
    # ponytail: in a knockout an unplayed match puts both players out, so removing somebody
    # mid-bracket costs their opponent the round. Void that pairing into a bye if it happens.
    # ponytail: the placeholder name is stored in the leaving player's language and shown to
    # everybody as it is. Send a flag and let the frontend translate if clubs mix languages.
    conn.execute(
        "UPDATE users SET name = ?, email = ?, phone = NULL, password_hash = NULL, provider_user_id = NULL, "
        "removed_at = ? WHERE id = ?",
        (ERASED_NAME.get(user["lang"], ERASED_NAME["en"]), f"erased-{user['id']}@erased.invalid", iso(now_utc()), user["id"]),
    )
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
    conn.execute("DELETE FROM email_tokens WHERE user_id = ?", (user["id"],))
    conn.execute(
        "DELETE FROM round_signups WHERE user_id = ? AND round_id IN (SELECT id FROM rounds WHERE status = 'signup')",
        (user["id"],),
    )
    for memory in (_login_failures, _reset_mails):
        memory.pop(user["email"].lower(), None)


def _profile(conn: sqlite3.Connection, user_row: sqlite3.Row) -> UserProfileOut:
    ratings = conn.execute(
        "SELECT sport, rating, matches_played FROM ratings WHERE user_id = ? ORDER BY sport",
        (user_row["id"],),
    ).fetchall()
    return UserProfileOut(
        **row_to_user_out(user_row).model_dump(),
        ratings=[RatingOut(sport=r["sport"], rating=r["rating"], matches_played=r["matches_played"]) for r in ratings],
    )


# ---- matches ----

@app.post("/matches", response_model=MatchOut, status_code=201)
def create_match(
    body: MatchCreateRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    """Reports the result of a drawn pairing. Either of the two players may report; the other
    one then has CONFIRM_WINDOW_HOURS to confirm or dispute before it auto-confirms."""
    advance_rounds(conn)
    pairing = get_pairing(conn, body.pairing_id)
    if pairing is None or pairing["venue_id"] != user["venue_id"]:
        raise HTTPException(404, "Pairing not found")
    if user["id"] not in (pairing["player_a_id"], pairing["player_b_id"]):
        raise HTTPException(403, "Only the two drawn players can report this match")
    # stage/round_stage are both NULL outside a knockout, so this only bites on a bracket
    # pairing left over from an earlier stage.
    if pairing["round_status"] != "playing" or pairing["stage"] != pairing["round_stage"]:
        raise HTTPException(409, "This round is no longer being played")
    if pairing["status"] != "open":
        raise HTTPException(409, "A result has already been reported for this pairing")

    sets = [s.model_dump() for s in body.sets]
    if any(s["reporter_points"] == s["opponent_points"] for s in sets):
        raise HTTPException(400, "A set cannot end in a tie")
    sets_won_reporter = sum(1 for s in sets if s["reporter_points"] > s["opponent_points"])
    sets_won_opponent = len(sets) - sets_won_reporter
    needed = required_set_wins(pairing["format_sets"])
    if max(sets_won_reporter, sets_won_opponent) != needed or min(sets_won_reporter, sets_won_opponent) >= needed:
        raise HTTPException(
            400,
            f"This round is best of {pairing['format_sets']}: report sets until one side reaches "
            f"{needed} set wins",
        )

    match = report_match(conn, pairing, user["id"], sets, now_utc())
    opponent = conn.execute("SELECT name FROM users WHERE id = ?", (match["opponent_id"],)).fetchone()
    mail_users(
        conn, [match["opponent_id"]], "result_reported", name=user["name"], opponent=opponent["name"],
        score=f"{sets_won_reporter}:{sets_won_opponent}", hours=CONFIRM_WINDOW_HOURS,
    )
    return row_to_match_out(match)


@app.get("/matches", response_model=list[MatchOut])
def list_matches(
    sport: Optional[SportLiteral] = None,
    status: Optional[Literal["pending", "confirmed", "auto_confirmed", "voided"]] = None,
    user_id: Optional[int] = None,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    rows = conn.execute(
        "SELECT * FROM matches WHERE venue_id = ? ORDER BY created_at DESC", (user["venue_id"],)
    ).fetchall()
    resolved = [resolve_if_expired(conn, r) for r in rows]

    def keep(r: sqlite3.Row) -> bool:
        if sport and r["sport"] != sport:
            return False
        if status and r["status"] != status:
            return False
        if user_id and user_id not in (r["reporter_id"], r["opponent_id"]):
            return False
        return True

    return [row_to_match_out(r) for r in resolved if keep(r)]


@app.get("/matches/{match_id}", response_model=MatchOut)
def get_match(match_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = conn.execute(
        "SELECT * FROM matches WHERE id = ? AND venue_id = ?", (match_id, user["venue_id"])
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Match not found")
    row = resolve_if_expired(conn, row)
    return row_to_match_out(row)


def _load_pending_match_for_response(conn: sqlite3.Connection, match_id: int, user: sqlite3.Row) -> sqlite3.Row:
    # Within the user's own club only: another club's match must look like no match at all.
    row = conn.execute("SELECT * FROM matches WHERE id = ? AND venue_id = ?", (match_id, user["venue_id"])).fetchone()
    if row is None:
        raise HTTPException(404, "Match not found")
    row = resolve_if_expired(conn, row)
    if row["status"] != "pending":
        raise HTTPException(409, f"Match is already {row['status']}, no longer awaiting response")
    if row["opponent_id"] != user["id"]:
        raise HTTPException(403, "Only the opponent can respond to this match")
    return row


@app.post("/matches/{match_id}/confirm", response_model=MatchOut)
def confirm_match(match_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = _load_pending_match_for_response(conn, match_id, user)
    resolve_match(conn, row, "confirmed")
    row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    return row_to_match_out(row)


@app.post("/matches/{match_id}/dispute", response_model=MatchOut)
def dispute_match(match_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = _load_pending_match_for_response(conn, match_id, user)
    resolve_match(conn, row, "disputed")
    row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    return row_to_match_out(row)


@app.post("/matches/{match_id}/void", response_model=MatchOut)
def void_match(match_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """Lets the admin take back a wrong result, even one that is already confirmed: the rating
    change is undone and the pairing reopens, so the players can report it again while their
    round is still being played."""
    require_admin(user)
    advance_rounds(conn)
    row = conn.execute("SELECT * FROM matches WHERE id = ? AND venue_id = ?", (match_id, user["venue_id"])).fetchone()
    if row is None:
        raise HTTPException(404, "Match not found")
    row = resolve_if_expired(conn, row)
    if row["status"] == "voided":
        raise HTTPException(409, "Match is already voided")
    pairing = get_pairing(conn, row["pairing_id"])
    if pairing is None:
        raise HTTPException(409, "This match has no pairing to reopen")
    # A bracket builds each stage from the winners of the one before, so only a result of the
    # stage being played can still change.
    if pairing["stage"] is not None and (pairing["round_status"] != "playing" or pairing["stage"] != pairing["round_stage"]):
        raise HTTPException(409, "The bracket has already moved on from this match")
    if row["rating_winner_after"] is not None:
        # ponytail: gives back exactly the points this match moved. Matches played since were
        # rated from the ratings as they stood and are not recalculated; replay the whole
        # history if clubs need that.
        delta = row["rating_winner_after"] - row["rating_winner_before"]
        loser_id = row["opponent_id"] if row["winner_id"] == row["reporter_id"] else row["reporter_id"]
        for player_id, change in ((row["winner_id"], -delta), (loser_id, delta)):
            conn.execute(
                "UPDATE ratings SET rating = rating + ?, matches_played = matches_played - 1, updated_at = ? "
                "WHERE user_id = ? AND sport = ?",
                (change, iso(now_utc()), player_id, row["sport"]),
            )
    conn.execute(
        "UPDATE matches SET status = 'voided', void_reason = 'admin', resolved_at = ?, rating_winner_before = NULL, "
        "rating_winner_after = NULL, rating_loser_before = NULL, rating_loser_after = NULL WHERE id = ?",
        (iso(now_utc()), match_id),
    )
    conn.execute("UPDATE pairings SET status = 'open', match_id = NULL WHERE id = ?", (pairing["id"],))
    return row_to_match_out(conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone())


# ---- league ----

def group_name(group_no: int) -> str:
    return chr(ord("A") + group_no) if group_no < 26 else str(group_no + 1)


def group_tables(pairing_rows: list) -> list[GroupOut]:
    """Builds each group's table from a groups round's pairings (every member of a group
    appears in at least one of them). Only confirmed matches count."""
    # ponytail: ties on wins fall back to fewer losses, then name. Add head-to-head / set
    # difference once a club needs a real tie-break (e.g. to decide promotion).
    tables: dict = {}
    for p in pairing_rows:
        if p["group_no"] is None:
            continue
        table = tables.setdefault(p["group_no"], {})
        players = ((p["player_a_id"], p["a_name"]), (p["player_b_id"], p["b_name"]))
        for user_id, name in players:
            table.setdefault(user_id, {"user_id": user_id, "name": name, "played": 0, "won": 0, "lost": 0})
            if p["status"] == "played":
                table[user_id]["played"] += 1
                table[user_id]["won" if user_id == p["winner_id"] else "lost"] += 1
    return [
        GroupOut(
            name=group_name(group_no),
            standings=sorted(table.values(), key=lambda row: (-row["won"], row["lost"], row["name"])),
        )
        for group_no, table in sorted(tables.items())
    ]


def round_out(conn: sqlite3.Connection, row: sqlite3.Row, user: sqlite3.Row) -> RoundOut:
    """A round as the requesting user sees it: all pairings (and group tables) are public
    within the venue, but contact details are only included on the user's own pairings."""
    pairing_rows = conn.execute(
        "SELECT pairings.*, a.name AS a_name, a.email AS a_email, a.phone AS a_phone, "
        "b.name AS b_name, b.email AS b_email, b.phone AS b_phone, matches.winner_id "
        "FROM pairings "
        "JOIN users a ON a.id = pairings.player_a_id "
        "LEFT JOIN users b ON b.id = pairings.player_b_id "
        "LEFT JOIN matches ON matches.id = pairings.match_id "
        "WHERE pairings.round_id = ? ORDER BY pairings.id",
        (row["id"],),
    ).fetchall()
    signups = conn.execute(
        "SELECT users.id, users.name FROM round_signups JOIN users ON users.id = round_signups.user_id "
        "WHERE round_signups.round_id = ? ORDER BY round_signups.created_at, users.id",
        (row["id"],),
    ).fetchall()
    signed_up_ids = {r["id"] for r in signups}

    def contact(p: sqlite3.Row) -> Optional[OpponentContactOut]:
        if p["player_b_id"] is None:
            return None
        if user["id"] == p["player_a_id"]:
            return OpponentContactOut(email=p["b_email"], phone=p["b_phone"])
        if user["id"] == p["player_b_id"]:
            return OpponentContactOut(email=p["a_email"], phone=p["a_phone"])
        return None

    def status(p: sqlite3.Row) -> str:
        stage_over = p["stage"] is not None and p["stage"] < row["stage"]
        if p["status"] == "open" and (row["status"] == "finished" or stage_over):
            return "unplayed"
        return p["status"]

    return RoundOut(
        id=row["id"], sport=row["sport"], number=row["number"], status=row["status"],
        format=row["format"], group_size=row["group_size"],
        stage=row["stage"], stage_deadline=row["stage_deadline"],
        signup_deadline=row["signup_deadline"], play_deadline=row["play_deadline"], format_sets=row["format_sets"],
        signup_count=len(signed_up_ids), signed_up=user["id"] in signed_up_ids,
        signups=[PlayerOut(id=r["id"], name=r["name"]) for r in signups] if row["status"] == "signup" else [],
        pairings=[
            PairingOut(
                id=p["id"], player_a_id=p["player_a_id"], player_a_name=p["a_name"],
                player_b_id=p["player_b_id"], player_b_name=p["b_name"],
                group=group_name(p["group_no"]) if p["group_no"] is not None else None,
                stage=p["stage"], slot=p["slot"], status=status(p), match_id=p["match_id"],
                winner_id=p["winner_id"] if p["status"] == "played" else None,
                opponent_contact=contact(p),
            )
            for p in pairing_rows
        ],
        groups=group_tables(pairing_rows),
    )


def _load_round(conn: sqlite3.Connection, round_id: int, user: sqlite3.Row) -> sqlite3.Row:
    advance_rounds(conn)
    row = conn.execute(
        "SELECT * FROM rounds WHERE id = ? AND venue_id = ?", (round_id, user["venue_id"])
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Round not found")
    return row


@app.get("/league/rounds", response_model=list[RoundOut])
def list_rounds(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """The venue's most recent rounds in one sport, newest first."""
    require_sport_enabled(conn, user["venue_id"], sport)
    advance_rounds(conn)
    rows = conn.execute(
        "SELECT * FROM rounds WHERE venue_id = ? AND sport = ? ORDER BY number DESC LIMIT 10",
        (user["venue_id"], sport),
    ).fetchall()
    return [round_out(conn, r, user) for r in rows]


@app.post("/league/rounds", response_model=RoundOut, status_code=201)
def open_round(
    body: RoundCreateRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_admin(user)
    require_sport_enabled(conn, user["venue_id"], body.sport)
    advance_rounds(conn)
    # One signup at a time per sport, but it may overlap a round that is still being played,
    # so players can sign up for the next round while finishing the current one.
    open_signup = conn.execute(
        "SELECT 1 FROM rounds WHERE venue_id = ? AND sport = ? AND status = 'signup'",
        (user["venue_id"], body.sport),
    ).fetchone()
    if open_signup:
        raise HTTPException(409, "Signup for another round is already open for this sport")
    try:
        signup_deadline = parse_iso(body.signup_deadline)
        play_deadline = parse_iso(body.play_deadline)
    except ValueError:
        raise HTTPException(400, "Invalid deadline")
    if signup_deadline <= now_utc():
        raise HTTPException(400, "Signup deadline must be in the future")
    if play_deadline <= signup_deadline:
        raise HTTPException(400, "Play deadline must be after the signup deadline")
    row = create_round(
        conn, user["venue_id"], body.sport, signup_deadline, play_deadline, body.format_sets,
        body.format, body.group_size,
    )
    members = conn.execute(
        "SELECT id FROM users WHERE venue_id = ? AND removed_at IS NULL", (user["venue_id"],)
    ).fetchall()
    mail_users(
        conn, [m["id"] for m in members], "round_open", n=row["number"], sport=row["sport"],
        signup_day=row["signup_deadline"], play_day=row["play_deadline"],
    )
    return round_out(conn, row, user)


@app.patch("/league/rounds/{round_id}", response_model=RoundOut)
def move_round_deadlines(
    round_id: int,
    body: RoundUpdateRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    """Lets the admin move a round's deadlines: both while signup is open, the play deadline
    while the round is being played. A finished round stays finished."""
    require_admin(user)
    row = _load_round(conn, round_id, user)
    if row["status"] == "finished":
        raise HTTPException(409, "This round is already finished")
    if body.signup_deadline is not None and row["status"] != "signup":
        raise HTTPException(409, "Signup for this round is closed")
    try:
        signup_deadline = parse_iso(body.signup_deadline or row["signup_deadline"])
        play_deadline = parse_iso(body.play_deadline or row["play_deadline"])
    except ValueError:
        raise HTTPException(400, "Invalid deadline")
    if row["status"] == "signup" and signup_deadline <= now_utc():
        raise HTTPException(400, "Signup deadline must be in the future")
    if play_deadline <= max(signup_deadline, now_utc()):
        raise HTTPException(400, "Play deadline must be after the signup deadline")
    conn.execute(
        "UPDATE rounds SET signup_deadline = ?, play_deadline = ? WHERE id = ?",
        (iso(signup_deadline), iso(play_deadline), round_id),
    )
    if row["stage"] is not None:
        # The bracket's current stage gets its share of the new time left.
        first_stage_slots = conn.execute(
            "SELECT COUNT(*) FROM pairings WHERE round_id = ? AND stage = 1", (round_id,)
        ).fetchone()[0]
        entrants = (first_stage_slots >> (row["stage"] - 1)) * 2
        conn.execute(
            "UPDATE rounds SET stage_deadline = ? WHERE id = ?", (iso(stage_deadline(play_deadline, entrants)), round_id)
        )
    row = conn.execute("SELECT * FROM rounds WHERE id = ?", (round_id,)).fetchone()
    return round_out(conn, row, user)


@app.post("/league/rounds/{round_id}/signup", status_code=204)
def sign_up_for_round(round_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = _load_round(conn, round_id, user)
    if row["status"] != "signup":
        raise HTTPException(409, "Signup for this round is closed")
    conn.execute(
        "INSERT OR IGNORE INTO round_signups (round_id, user_id, created_at) VALUES (?, ?, ?)",
        (round_id, user["id"], iso(now_utc())),
    )


@app.delete("/league/rounds/{round_id}/signup", status_code=204)
def withdraw_from_round(round_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = _load_round(conn, round_id, user)
    if row["status"] != "signup":
        raise HTTPException(409, "Signup for this round is closed")
    conn.execute("DELETE FROM round_signups WHERE round_id = ? AND user_id = ?", (round_id, user["id"]))


@app.delete("/league/rounds/{round_id}/signups/{user_id}", status_code=204)
def remove_signup(round_id: int, user_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """Lets the admin take a player off a round before it is drawn."""
    require_admin(user)
    row = _load_round(conn, round_id, user)
    if row["status"] != "signup":
        raise HTTPException(409, "Signup for this round is closed")
    conn.execute("DELETE FROM round_signups WHERE round_id = ? AND user_id = ?", (round_id, user_id))


@app.post("/league/rounds/{round_id}/draw", response_model=RoundOut)
def draw_round_now(round_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """Lets the admin close signup and draw early instead of waiting for the deadline."""
    require_admin(user)
    row = _load_round(conn, round_id, user)
    if row["status"] != "signup":
        raise HTTPException(409, "Signup for this round is closed")
    draw_round(conn, row)
    row = conn.execute("SELECT * FROM rounds WHERE id = ?", (round_id,)).fetchone()
    return round_out(conn, row, user)


@app.get("/league/standings", response_model=list[StandingOut])
def get_standings(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    """The league table: every player at the venue ranked by rating, with their record."""
    require_sport_enabled(conn, user["venue_id"], sport)
    rows = conn.execute(
        "SELECT ratings.user_id, users.name, ratings.rating, ratings.matches_played, "
        "(SELECT COUNT(*) FROM matches WHERE matches.winner_id = ratings.user_id AND matches.sport = ratings.sport "
        " AND matches.status IN ('confirmed', 'auto_confirmed')) AS won "
        "FROM ratings JOIN users ON users.id = ratings.user_id "
        "WHERE ratings.sport = ? AND users.venue_id = ? AND users.removed_at IS NULL "
        "ORDER BY ratings.rating DESC, users.name",
        (sport, user["venue_id"]),
    ).fetchall()
    return [
        StandingOut(
            user_id=r["user_id"], name=r["name"], rating=r["rating"], played=r["matches_played"],
            won=r["won"], lost=r["matches_played"] - r["won"], rank=i + 1,
        )
        for i, r in enumerate(rows)
    ]

