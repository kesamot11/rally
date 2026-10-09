"""
Rally — backend for a single-venue racket-sports ladder (squash, badminton, table tennis).

Match state machine:

    POST /matches
         |
         v
      pending ----confirm (opponent)----> confirmed -------\
         |                                                   > Elo applied
         |----dispute (opponent)----> voided (no rating change)
         |
         |----24h elapse, no response----> auto_confirmed --/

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
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from datetime import time as dtime
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

DB_PATH = os.environ.get("RALLY_DB_PATH", os.path.join(os.path.dirname(__file__), "rally.db"))

SPORTS = ("squash", "badminton", "table_tennis")
SportLiteral = Literal["squash", "badminton", "table_tennis"]

# Optional venue-level systems, each independently toggleable by the venue admin,
# on by default. Match logging/confirm/dispute itself is core and never gated.
FEATURES = ("ladder", "matchmaking", "league")
FeatureLiteral = Literal["ladder", "matchmaking", "league"]
DEFAULT_ENABLED_FEATURES = list(FEATURES)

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
AVAILABILITY_WINDOW_HOURS = 24

PBKDF2_ITERATIONS = 300_000

# League seasons: fixed 3-set forfeit scoreline per sport, at that sport's normal
# game target (badminton games go to 21, squash/table tennis to 11).
SPORT_TARGET_POINTS = {"squash": 11, "badminton": 21, "table_tennis": 11}
# Rating scope -> backing table. Looked up (never string-interpolated) so a caller
# can't smuggle an arbitrary table name into SQL.
RATING_TABLE_BY_SCOPE = {"ladder": "ratings", "league": "league_ratings"}
MAX_GROUP_SIZE = 8
# How long after a fixture's scheduled time it stays open before it can be forfeited,
# so players have a chance to log the result they just played.
FIXTURE_GRACE_HOURS = 24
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
    created_at TEXT NOT NULL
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
    UNIQUE(email, venue_id)           -- same email may register at different venues
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    token TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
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
    void_reason TEXT,                          -- 'disputed' (only reason today)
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

CREATE TABLE IF NOT EXISTS availability (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    sport TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    UNIQUE(user_id, sport)
);

CREATE TABLE IF NOT EXISTS swipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    swiper_id INTEGER NOT NULL REFERENCES users(id),
    swipee_id INTEGER NOT NULL REFERENCES users(id),
    sport TEXT NOT NULL,
    direction TEXT NOT NULL,   -- 'like' | 'pass'
    created_at TEXT NOT NULL,
    UNIQUE(swiper_id, swipee_id, sport)
);

CREATE TABLE IF NOT EXISTS league_ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    sport TEXT NOT NULL,
    rating REAL NOT NULL DEFAULT 1500,
    matches_played INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, sport)
);

CREATE TABLE IF NOT EXISTS league_participation (
    user_id INTEGER NOT NULL REFERENCES users(id),
    sport TEXT NOT NULL,
    PRIMARY KEY (user_id, sport)
);

CREATE TABLE IF NOT EXISTS venue_sport_courts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    sport TEXT NOT NULL,
    court_count INTEGER NOT NULL DEFAULT 1,
    UNIQUE(venue_id, sport)
);

CREATE TABLE IF NOT EXISTS league_seasons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    sport TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',   -- active | finished
    format_sets INTEGER NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS league_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id INTEGER NOT NULL REFERENCES league_seasons(id),
    rank_order INTEGER NOT NULL,   -- 0 = strongest group
    name TEXT NOT NULL             -- 'A', 'B', ...
);

CREATE TABLE IF NOT EXISTS league_group_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES league_groups(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    seed_rating REAL NOT NULL,
    UNIQUE(group_id, user_id)
);

CREATE TABLE IF NOT EXISTS league_fixtures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES league_groups(id),
    player_a_id INTEGER NOT NULL REFERENCES users(id),
    player_b_id INTEGER NOT NULL REFERENCES users(id),
    scheduled_at TEXT NOT NULL,
    court INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled',  -- scheduled | played | walkover_a | walkover_b | walkover_both
    match_id INTEGER REFERENCES matches(id),
    resolved_at TEXT,
    UNIQUE(group_id, player_a_id, player_b_id)
);

CREATE TABLE IF NOT EXISTS league_reschedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fixture_id INTEGER NOT NULL REFERENCES league_fixtures(id),
    requester_id INTEGER NOT NULL REFERENCES users(id),
    proposed_slots_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',    -- pending | accepted | declined
    accepted_slot TEXT,
    created_at TEXT NOT NULL,
    responded_at TEXT
);
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl_type_and_default: str) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type_and_default}")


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
        _ensure_column(conn, "venues", "court_count", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "venues", "open_time", "TEXT NOT NULL DEFAULT '08:00'")
        _ensure_column(conn, "venues", "close_time", "TEXT NOT NULL DEFAULT '22:00'")
        _ensure_column(conn, "venues", "slot_minutes", "INTEGER NOT NULL DEFAULT 45")
        _ensure_column(conn, "venues", "enabled_features", "TEXT NOT NULL DEFAULT '[\"ladder\",\"matchmaking\",\"league\"]'")
        _ensure_column(conn, "matches", "league_fixture_id", "INTEGER")
        _ensure_column(conn, "matches", "is_walkover", "INTEGER NOT NULL DEFAULT 0")
        _migrate_to_multi_venue(conn)
        _migrate_email_uniqueness(conn)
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


def get_rating(conn: sqlite3.Connection, user_id: int, sport: str, scope: str = "ladder") -> float:
    table = RATING_TABLE_BY_SCOPE[scope]
    row = conn.execute(
        f"SELECT rating FROM {table} WHERE user_id = ? AND sport = ?", (user_id, sport)
    ).fetchone()
    return row["rating"] if row else DEFAULT_RATING


def ensure_league_rating_row(conn: sqlite3.Connection, user_id: int, sport: str) -> float:
    """Creates a player's league rating row the first time they enter a season for this
    sport, seeded from their current ladder rating. Returns the resulting league rating."""
    existing = conn.execute(
        "SELECT rating FROM league_ratings WHERE user_id = ? AND sport = ?", (user_id, sport)
    ).fetchone()
    if existing:
        return existing["rating"]
    seed = get_rating(conn, user_id, sport, scope="ladder")
    conn.execute(
        "INSERT INTO league_ratings (user_id, sport, rating, matches_played, updated_at) "
        "VALUES (?, ?, ?, 0, ?)",
        (user_id, sport, seed, iso(now_utc())),
    )
    return seed


def get_active_availability(conn: sqlite3.Connection, user_id: int, sport: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM availability WHERE user_id = ? AND sport = ? AND expires_at > ?",
        (user_id, sport, iso(now_utc())),
    ).fetchone()


def clear_availability(conn: sqlite3.Connection, user_id: int, sport: str) -> None:
    conn.execute("DELETE FROM availability WHERE user_id = ? AND sport = ?", (user_id, sport))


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


def require_sport_enabled(conn: sqlite3.Connection, venue_id: int, sport: str) -> None:
    venue = conn.execute("SELECT enabled_sports FROM venues WHERE id = ?", (venue_id,)).fetchone()
    if not venue or sport not in json.loads(venue["enabled_sports"]):
        raise HTTPException(404, "Sport not offered at this venue")


def require_feature_enabled(conn: sqlite3.Connection, venue_id: int, feature: str) -> None:
    venue = conn.execute("SELECT enabled_features FROM venues WHERE id = ?", (venue_id,)).fetchone()
    if not venue or feature not in json.loads(venue["enabled_features"]):
        raise HTTPException(404, "This feature isn't enabled at this venue")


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
    scope: str = "ladder",
) -> tuple[float, float, float, float]:
    """Updates the ratings table for the given scope (ladder or league), returns
    (winner_before, winner_after, loser_before, loser_after)."""
    table = RATING_TABLE_BY_SCOPE[scope]
    winner_before = get_rating(conn, winner_id, sport, scope=scope)
    loser_before = get_rating(conn, loser_id, sport, scope=scope)
    delta = match_rating_delta(
        winner_before, loser_before, sets_won_winner, sets_won_loser, points_won_winner, points_won_loser
    )
    winner_after = winner_before + delta
    loser_after = loser_before - delta
    ts = iso(now_utc())
    conn.execute(
        f"UPDATE {table} SET rating = ?, matches_played = matches_played + 1, updated_at = ? "
        "WHERE user_id = ? AND sport = ?",
        (winner_after, ts, winner_id, sport),
    )
    conn.execute(
        f"UPDATE {table} SET rating = ?, matches_played = matches_played + 1, updated_at = ? "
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
        if match["league_fixture_id"]:
            # A disputed league match still needs to be played, so hand the fixture back.
            conn.execute(
                "UPDATE league_fixtures SET status = 'scheduled', match_id = NULL, resolved_at = NULL "
                "WHERE id = ?",
                (match["league_fixture_id"],),
            )
        return

    reporter_is_winner = match["winner_id"] == match["reporter_id"]
    loser_id = match["opponent_id"] if reporter_is_winner else match["reporter_id"]
    sets = json.loads(match["sets_json"])
    sets_won_winner, sets_won_loser, points_won_winner, points_won_loser = analyze_sets(sets, reporter_is_winner)
    scope = "league" if match["league_fixture_id"] else "ladder"
    winner_before, winner_after, loser_before, loser_after = apply_elo(
        conn, match["winner_id"], loser_id, match["sport"],
        sets_won_winner, sets_won_loser, points_won_winner, points_won_loser,
        scope=scope,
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
    if match["league_fixture_id"]:
        conn.execute(
            "UPDATE league_fixtures SET status = 'played', match_id = ?, resolved_at = ? WHERE id = ?",
            (match["id"], now, match["league_fixture_id"]),
        )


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
    sweep_overdue_fixtures(conn)
    return len(rows)


# --------------------------------------------------------------------------
# league
# --------------------------------------------------------------------------

def eligible_league_players(conn: sqlite3.Connection, venue_id: int, sport: str) -> list:
    """Players who opted into this sport's next league season at this venue."""
    return conn.execute(
        "SELECT users.id AS user_id, users.name FROM league_participation "
        "JOIN users ON users.id = league_participation.user_id "
        "LEFT JOIN ratings ON ratings.user_id = users.id AND ratings.sport = league_participation.sport "
        "WHERE league_participation.sport = ? AND users.venue_id = ? "
        "ORDER BY COALESCE(ratings.rating, ?) DESC, users.id",
        (sport, venue_id, DEFAULT_RATING),
    ).fetchall()


def split_into_groups(players: list, max_size: int = MAX_GROUP_SIZE) -> list:
    """Splits a rating-sorted player list into contiguous groups (strongest group
    first) of at most max_size, with sizes balanced so no group has more than one
    extra player than another (21 players, max 8 -> 7/7/7, not 8/8/5)."""
    n = len(players)
    if n == 0:
        return []
    group_count = math.ceil(n / max_size)
    base, extra = divmod(n, group_count)
    groups = []
    start = 0
    for i in range(group_count):
        size = base + (1 if i < extra else 0)
        groups.append(players[start:start + size])
        start += size
    return groups


def round_robin_rounds(player_ids: list) -> list:
    """Standard circle-method round robin: a list of rounds, each a list of
    (player_a, player_b) pairs, such that every pair plays exactly once and no player
    appears twice within the same round (so a round can be scheduled conflict-free).
    Pads with a None bye if the player count is odd."""
    ids = list(player_ids)
    if len(ids) % 2 == 1:
        ids.append(None)
    n = len(ids)
    if n < 2:
        return []
    fixed = ids[0]
    rotating = ids[1:]
    rounds = []
    for _ in range(n - 1):
        ring = [fixed] + rotating
        pairs = [
            (ring[i], ring[n - 1 - i])
            for i in range(n // 2)
            if ring[i] is not None and ring[n - 1 - i] is not None
        ]
        rounds.append(pairs)
        rotating = rotating[-1:] + rotating[:-1]
    return rounds


def get_court_count(conn: sqlite3.Connection, venue_id: int, sport: str) -> int:
    """Court count is configurable per sport (a venue might have 4 squash courts but
    only 2 tables), falling back to the venue's default when a sport has no override."""
    row = conn.execute(
        "SELECT court_count FROM venue_sport_courts WHERE venue_id = ? AND sport = ?", (venue_id, sport)
    ).fetchone()
    if row:
        return row["court_count"]
    venue = conn.execute("SELECT court_count FROM venues WHERE id = ?", (venue_id,)).fetchone()
    return venue["court_count"] if venue else 1


def get_all_court_counts(conn: sqlite3.Connection, venue_id: int) -> dict:
    return {sport: get_court_count(conn, venue_id, sport) for sport in SPORTS}


def generate_slots(venue: sqlite3.Row, court_count: int, start: datetime, end: datetime) -> list:
    """Every (datetime, court) slot the venue can host a fixture in between start and
    end, derived from its opening hours, slot length, and the given court count."""
    open_h, open_m = (int(x) for x in venue["open_time"].split(":"))
    close_h, close_m = (int(x) for x in venue["close_time"].split(":"))
    slot_minutes = venue["slot_minutes"]
    slots = []
    day = start.date()
    while day <= end.date():
        day_open = datetime.combine(day, dtime(open_h, open_m), tzinfo=timezone.utc)
        day_close = datetime.combine(day, dtime(close_h, close_m), tzinfo=timezone.utc)
        t = max(day_open, start)
        while t + timedelta(minutes=slot_minutes) <= day_close and t <= end:
            for court in range(1, court_count + 1):
                slots.append((t, court))
            t += timedelta(minutes=slot_minutes)
        day += timedelta(days=1)
    return slots


def schedule_fixtures(conn: sqlite3.Connection, season: sqlite3.Row, venue: sqlite3.Row) -> int:
    """Builds the round-robin fixture list for every group in a season and assigns each
    fixture a court and time. Rounds are interleaved across groups and walked in order
    against the chronological slot list, so play spreads across the whole season window
    instead of front-loading. Raises 400 if the window/courts can't fit every fixture.
    Returns the number of fixtures created."""
    groups = conn.execute(
        "SELECT * FROM league_groups WHERE season_id = ? ORDER BY rank_order", (season["id"],)
    ).fetchall()

    rounds_by_group = []
    for group in groups:
        member_ids = [
            r["user_id"]
            for r in conn.execute(
                "SELECT user_id FROM league_group_members WHERE group_id = ? ORDER BY seed_rating DESC",
                (group["id"],),
            ).fetchall()
        ]
        rounds_by_group.append(round_robin_rounds(member_ids))

    max_rounds = max((len(r) for r in rounds_by_group), default=0)
    combined_rounds = []
    for round_index in range(max_rounds):
        combined = []
        for group, group_rounds in zip(groups, rounds_by_group):
            if round_index < len(group_rounds):
                for player_a, player_b in group_rounds[round_index]:
                    combined.append((group["id"], player_a, player_b))
        combined_rounds.append(combined)

    total_fixtures = sum(len(r) for r in combined_rounds)
    court_count = get_court_count(conn, venue["id"], season["sport"])
    slots = generate_slots(venue, court_count, parse_iso(season["starts_at"]), parse_iso(season["ends_at"]))
    if len(slots) < total_fixtures:
        raise HTTPException(
            400,
            f"Not enough court time in the season window for {total_fixtures} fixtures "
            f"({len(slots)} slots available). Widen opening hours, add courts, or extend the end date.",
        )

    slot_iter = iter(slots)
    for round_fixtures in combined_rounds:
        for group_id, player_a, player_b in round_fixtures:
            slot_time, court = next(slot_iter)
            conn.execute(
                "INSERT INTO league_fixtures (group_id, player_a_id, player_b_id, scheduled_at, court, status) "
                "VALUES (?, ?, ?, ?, ?, 'scheduled')",
                (group_id, player_a, player_b, iso(slot_time), court),
            )
    return total_fixtures


def create_walkover_match(conn: sqlite3.Connection, fixture: sqlite3.Row, loser_id: int) -> int:
    """Creates and immediately confirms a 3-0 forfeit match for a league fixture, called
    when one side is at fault for a missed fixture. Reuses resolve_match so the league
    rating, snapshot columns, and confirmation row all go through the tested path.
    Returns the new match id."""
    ctx = conn.execute(
        "SELECT league_seasons.sport, league_seasons.venue_id FROM league_groups "
        "JOIN league_seasons ON league_seasons.id = league_groups.season_id "
        "WHERE league_groups.id = ?",
        (fixture["group_id"],),
    ).fetchone()
    winner_id = fixture["player_b_id"] if loser_id == fixture["player_a_id"] else fixture["player_a_id"]
    target = SPORT_TARGET_POINTS[ctx["sport"]]
    sets_json = json.dumps([{"reporter_points": target, "opponent_points": 0} for _ in range(3)])
    now = iso(now_utc())
    cur = conn.execute(
        "INSERT INTO matches (sport, reporter_id, opponent_id, winner_id, status, created_at, "
        "confirm_deadline, sets_json, venue_id, league_fixture_id, is_walkover) "
        "VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, 1)",
        (ctx["sport"], winner_id, loser_id, winner_id, now, now, sets_json, ctx["venue_id"], fixture["id"]),
    )
    match_id = cur.lastrowid
    conn.execute(
        "INSERT INTO confirmations (match_id, responder_id, action) VALUES (?, ?, 'pending')",
        (match_id, loser_id),
    )
    row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    resolve_match(conn, row, "confirmed")
    # resolve_match marks the fixture 'played'; a forfeit needs the more specific status.
    walkover_status = "walkover_a" if loser_id == fixture["player_a_id"] else "walkover_b"
    conn.execute("UPDATE league_fixtures SET status = ? WHERE id = ?", (walkover_status, fixture["id"]))
    return match_id


def resolve_fixture_if_overdue(conn: sqlite3.Connection, fixture: sqlite3.Row, force: bool = False) -> sqlite3.Row:
    """Lazily resolves a scheduled fixture whose grace window has passed: a walkover for
    whichever side had a reschedule request declined, or a mutual walkover — a loss for
    both in the standings, no rating change either way, since Elo is zero-sum and can't
    dock both players in one match — if neither side acted. force=True skips the grace
    window (used when a season is finished early with fixtures still outstanding)."""
    if fixture["status"] != "scheduled":
        return fixture
    deadline = parse_iso(fixture["scheduled_at"]) + timedelta(hours=FIXTURE_GRACE_HOURS)
    if not force and now_utc() < deadline:
        return fixture

    declined = conn.execute(
        "SELECT DISTINCT requester_id FROM league_reschedules WHERE fixture_id = ? AND status = 'declined'",
        (fixture["id"],),
    ).fetchall()
    at_fault_ids = {r["requester_id"] for r in declined}

    if at_fault_ids == {fixture["player_a_id"]}:
        create_walkover_match(conn, fixture, fixture["player_a_id"])
    elif at_fault_ids == {fixture["player_b_id"]}:
        create_walkover_match(conn, fixture, fixture["player_b_id"])
    else:
        conn.execute(
            "UPDATE league_fixtures SET status = 'walkover_both', resolved_at = ? WHERE id = ?",
            (iso(now_utc()), fixture["id"]),
        )

    return conn.execute("SELECT * FROM league_fixtures WHERE id = ?", (fixture["id"],)).fetchone()


def sweep_overdue_fixtures(conn: sqlite3.Connection) -> int:
    cutoff = iso(now_utc() - timedelta(hours=FIXTURE_GRACE_HOURS))
    rows = conn.execute(
        "SELECT * FROM league_fixtures WHERE status = 'scheduled' AND scheduled_at <= ?", (cutoff,)
    ).fetchall()
    for row in rows:
        resolve_fixture_if_overdue(conn, row)
    return len(rows)


def league_standings(conn: sqlite3.Connection, group_id: int) -> list:
    """Per-member league table for a group: played/won/lost plus league rating, sorted
    by league rating descending (the shared source of truth) rather than by win count."""
    group = conn.execute("SELECT * FROM league_groups WHERE id = ?", (group_id,)).fetchone()
    season = conn.execute("SELECT * FROM league_seasons WHERE id = ?", (group["season_id"],)).fetchone()
    members = conn.execute(
        "SELECT league_group_members.user_id, users.name FROM league_group_members "
        "JOIN users ON users.id = league_group_members.user_id WHERE league_group_members.group_id = ?",
        (group_id,),
    ).fetchall()
    fixtures = conn.execute("SELECT * FROM league_fixtures WHERE group_id = ?", (group_id,)).fetchall()

    stats = {m["user_id"]: {"played": 0, "won": 0, "lost": 0} for m in members}

    def record(user_id, won):
        if user_id not in stats:
            return
        stats[user_id]["played"] += 1
        stats[user_id]["won" if won else "lost"] += 1

    for f in fixtures:
        a, b = f["player_a_id"], f["player_b_id"]
        if f["status"] == "walkover_both":
            record(a, False)
            record(b, False)
        elif f["status"] == "walkover_a":
            record(a, False)
            record(b, True)
        elif f["status"] == "walkover_b":
            record(a, True)
            record(b, False)
        elif f["status"] == "played" and f["match_id"]:
            match = conn.execute("SELECT winner_id FROM matches WHERE id = ?", (f["match_id"],)).fetchone()
            if match:
                record(a, match["winner_id"] == a)
                record(b, match["winner_id"] == b)

    rows = []
    for m in members:
        s = stats[m["user_id"]]
        rows.append({
            "user_id": m["user_id"],
            "name": m["name"],
            "rating": get_rating(conn, m["user_id"], season["sport"], scope="league"),
            "played": s["played"],
            "won": s["won"],
            "lost": s["lost"],
        })
    rows.sort(key=lambda r: r["rating"], reverse=True)
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    return rows


# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------

def create_session(conn: sqlite3.Connection, user_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    created = now_utc()
    expires = created + timedelta(days=SESSION_TTL_DAYS)
    conn.execute(
        "INSERT INTO sessions (user_id, token, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (user_id, token, iso(created), iso(expires)),
    )
    return token, iso(expires)


def current_user(
    authorization: Optional[str] = Header(default=None),
    conn: sqlite3.Connection = Depends(db_dep),
) -> sqlite3.Row:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing or malformed Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    row = conn.execute(
        "SELECT sessions.*, users.id as uid, users.name, users.email "
        "FROM sessions JOIN users ON users.id = sessions.user_id "
        "WHERE token = ?",
        (token,),
    ).fetchone()
    if row is None:
        raise HTTPException(401, "Invalid token")
    if parse_iso(row["expires_at"]) <= now_utc():
        raise HTTPException(401, "Token expired")
    return conn.execute("SELECT * FROM users WHERE id = ?", (row["uid"],)).fetchone()


def require_admin(user: sqlite3.Row) -> None:
    if user["role"] != "admin":
        raise HTTPException(403, "Only a venue admin can change this")


# --------------------------------------------------------------------------
# schemas (request/response)
# --------------------------------------------------------------------------

class VenueRegisterRequest(BaseModel):
    venue_name: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=200)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)


class RegisterRequest(BaseModel):
    venue_id: int
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=30)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    venue_id: Optional[int] = None   # disambiguates when the same email exists at multiple venues


class UserOut(BaseModel):
    id: int
    name: str
    email: EmailStr
    role: str
    venue_id: int
    created_at: str


class VenueOut(BaseModel):
    id: int
    name: str
    slug: str
    enabled_sports: list[str]
    enabled_features: list[str]
    address: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    court_counts: dict[str, int]
    open_time: str
    close_time: str
    slot_minutes: int


class VenueSummaryOut(BaseModel):
    id: int
    name: str
    address: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]


class VenueSportsUpdateRequest(BaseModel):
    enabled_sports: list[SportLiteral] = Field(min_length=1)


class VenueFeaturesUpdateRequest(BaseModel):
    enabled_features: list[FeatureLiteral]


class RatingOut(BaseModel):
    sport: str
    rating: float
    matches_played: int


class UserProfileOut(UserOut):
    ratings: list[RatingOut]


class LoginResponse(BaseModel):
    choose_venue: bool = False
    token: Optional[str] = None
    expires_at: Optional[str] = None
    user: Optional[UserOut] = None
    venues: Optional[list[VenueSummaryOut]] = None


class SetScore(BaseModel):
    reporter_points: int = Field(ge=0)
    opponent_points: int = Field(ge=0)


class MatchCreateRequest(BaseModel):
    sport: SportLiteral
    opponent_id: int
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
    league_fixture_id: Optional[int]
    is_walkover: bool


class LadderEntryOut(BaseModel):
    user_id: int
    name: str
    rating: float
    matches_played: int
    rank: int


class AvailabilityRequest(BaseModel):
    sport: SportLiteral


class AvailabilityOut(BaseModel):
    sport: str
    expires_at: str


class MatchmakingCandidateOut(BaseModel):
    user_id: int
    name: str
    rating: float
    matches_played: int
    rating_diff: float


class SwipeRequest(BaseModel):
    target_user_id: int
    direction: Literal["like", "pass"]


class ConnectionOut(BaseModel):
    sport: str
    user_id: int
    name: str
    email: EmailStr
    phone: Optional[str]
    rating: float


class SwipeResponse(BaseModel):
    matched: bool
    connection: Optional[ConnectionOut] = None


class VenueSchedulingUpdateRequest(BaseModel):
    court_counts: dict[SportLiteral, int]
    open_time: str
    close_time: str
    slot_minutes: int = Field(ge=5)


class VenueSchedulingOut(BaseModel):
    court_counts: dict[str, int]
    open_time: str
    close_time: str
    slot_minutes: int


class LeagueSeasonCreateRequest(BaseModel):
    sport: SportLiteral
    ends_at: str
    format_sets: int = Field(default=DEFAULT_LEAGUE_FORMAT_SETS, ge=1, le=5)


class LeagueSeasonPreviewOut(BaseModel):
    sport: str
    eligible_count: int
    group_sizes: list[int]
    fixture_count: int
    slot_count: int
    feasible: bool


class LeagueSeasonOut(BaseModel):
    id: int
    sport: str
    status: str
    format_sets: int
    starts_at: str
    ends_at: str
    created_at: str


class LeagueStandingOut(BaseModel):
    user_id: int
    name: str
    rating: float
    played: int
    won: int
    lost: int
    rank: int


class LeagueGroupSummaryOut(BaseModel):
    id: int
    name: str


class LeagueGroupOut(BaseModel):
    id: int
    name: str
    standings: list[LeagueStandingOut]


class LeagueSlotOut(BaseModel):
    starts_at: str
    court: int


class LeaguePendingRescheduleOut(BaseModel):
    id: int
    requester_id: int
    proposed_slots: list[LeagueSlotOut]


class LeagueFixtureOut(BaseModel):
    id: int
    group_id: int
    player_a_id: int
    player_a_name: str
    player_b_id: int
    player_b_name: str
    scheduled_at: str
    court: int
    status: str
    match_id: Optional[int]
    pending_reschedule: Optional[LeaguePendingRescheduleOut] = None


class LeagueCurrentOut(BaseModel):
    season: Optional[LeagueSeasonOut] = None
    group: Optional[LeagueGroupOut] = None
    other_groups: list[LeagueGroupSummaryOut] = []
    my_fixtures: list[LeagueFixtureOut] = []


class LeagueRescheduleRequest(BaseModel):
    proposed_slots: list[LeagueSlotOut] = Field(min_length=1, max_length=5)


class LeagueRescheduleRespondRequest(BaseModel):
    accept: bool
    accepted_slot: Optional[LeagueSlotOut] = None


class LeagueRescheduleOut(BaseModel):
    id: int
    fixture_id: int
    requester_id: int
    proposed_slots: list[LeagueSlotOut]
    status: str
    accepted_slot: Optional[LeagueSlotOut]


# --------------------------------------------------------------------------
# app
# --------------------------------------------------------------------------

app = FastAPI(title="Rally", description="Single-venue racket-sports ladder backend")

_sweep_task: Optional[asyncio.Task] = None


def _sweep_once() -> int:
    with db_session() as conn:
        return sweep_expired(conn)


async def auto_confirm_loop():
    """Background loop: periodically resolves pending matches past their 24h deadline,
    so auto-confirmation doesn't depend on someone happening to hit a GET /matches endpoint."""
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
    )


def row_to_venue_out(conn: sqlite3.Connection, row: sqlite3.Row) -> VenueOut:
    return VenueOut(
        id=row["id"], name=row["name"], slug=row["slug"], enabled_sports=json.loads(row["enabled_sports"]),
        enabled_features=json.loads(row["enabled_features"]),
        address=row["address"], latitude=row["latitude"], longitude=row["longitude"],
        court_counts=get_all_court_counts(conn, row["id"]), open_time=row["open_time"],
        close_time=row["close_time"], slot_minutes=row["slot_minutes"],
    )


def row_to_match_out(row: sqlite3.Row) -> MatchOut:
    fields = {k: row[k] for k in MatchOut.model_fields.keys() if k != "sets"}
    fields["sets"] = json.loads(row["sets_json"])
    return MatchOut(**fields)


def row_to_reschedule_out(row: sqlite3.Row) -> LeagueRescheduleOut:
    return LeagueRescheduleOut(
        id=row["id"], fixture_id=row["fixture_id"], requester_id=row["requester_id"],
        proposed_slots=json.loads(row["proposed_slots_json"]),
        status=row["status"],
        accepted_slot=json.loads(row["accepted_slot"]) if row["accepted_slot"] else None,
    )


# ---- venues ----

@app.post("/venues/register", response_model=LoginResponse, status_code=201)
def register_venue(body: VenueRegisterRequest, conn: sqlite3.Connection = Depends(db_dep)):
    existing_venue = conn.execute(
        "SELECT id FROM venues WHERE name = ? COLLATE NOCASE", (body.venue_name,)
    ).fetchone()
    if existing_venue:
        raise HTTPException(409, "A venue with this name already exists")
    slug = unique_venue_slug(conn, body.venue_name)
    cur = conn.execute(
        "INSERT INTO venues (name, slug, enabled_sports, address, latitude, longitude, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (body.venue_name, slug, json.dumps(list(SPORTS)), body.address or None, body.latitude, body.longitude, iso(now_utc())),
    )
    venue_id = cur.lastrowid
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash, phone, venue_id, role, auth_provider, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'admin', 'password', ?)",
        (body.name, body.email, hash_password(body.password), body.phone or None, venue_id, iso(now_utc())),
    )
    user_id = cur.lastrowid
    ensure_ratings_rows(conn, user_id)
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    token, expires_at = create_session(conn, user_id)
    return LoginResponse(token=token, expires_at=expires_at, user=row_to_user_out(row))


@app.get("/venues", response_model=list[VenueSummaryOut])
def search_venues(q: str = "", conn: sqlite3.Connection = Depends(db_dep)):
    like = f"%{q.strip()}%"
    rows = conn.execute("SELECT * FROM venues WHERE name LIKE ? ORDER BY name LIMIT 20", (like,)).fetchall()
    return [
        VenueSummaryOut(id=r["id"], name=r["name"], address=r["address"], latitude=r["latitude"], longitude=r["longitude"])
        for r in rows
    ]


@app.get("/venue", response_model=VenueOut)
def get_my_venue(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    if row is None:
        raise HTTPException(404, "Venue not found")
    return row_to_venue_out(conn, row)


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
    return row_to_venue_out(conn, row)


@app.patch("/venue/features", response_model=VenueOut)
def update_venue_features(
    body: VenueFeaturesUpdateRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_admin(user)
    conn.execute(
        "UPDATE venues SET enabled_features = ? WHERE id = ?",
        (json.dumps(body.enabled_features), user["venue_id"]),
    )
    row = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    return row_to_venue_out(conn, row)


@app.patch("/venue/scheduling", response_model=VenueSchedulingOut)
def update_venue_scheduling(
    body: VenueSchedulingUpdateRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_admin(user)
    if any(count < 1 for count in body.court_counts.values()):
        raise HTTPException(400, "Court count must be at least 1")
    conn.execute(
        "UPDATE venues SET open_time = ?, close_time = ?, slot_minutes = ? WHERE id = ?",
        (body.open_time, body.close_time, body.slot_minutes, user["venue_id"]),
    )
    for sport, count in body.court_counts.items():
        conn.execute(
            "INSERT INTO venue_sport_courts (venue_id, sport, court_count) VALUES (?, ?, ?) "
            "ON CONFLICT(venue_id, sport) DO UPDATE SET court_count = excluded.court_count",
            (user["venue_id"], sport, count),
        )
    row = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    return VenueSchedulingOut(
        court_counts=get_all_court_counts(conn, user["venue_id"]), open_time=row["open_time"],
        close_time=row["close_time"], slot_minutes=row["slot_minutes"],
    )


# ---- auth ----

@app.post("/auth/register", response_model=UserOut, status_code=201)
def register(body: RegisterRequest, conn: sqlite3.Connection = Depends(db_dep)):
    venue = conn.execute("SELECT id FROM venues WHERE id = ?", (body.venue_id,)).fetchone()
    if venue is None:
        raise HTTPException(404, "Venue not found")
    existing = conn.execute(
        "SELECT id FROM users WHERE email = ? AND venue_id = ?", (body.email, body.venue_id)
    ).fetchone()
    if existing:
        raise HTTPException(409, "You've already registered at this venue")
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash, phone, venue_id, role, auth_provider, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'player', 'password', ?)",
        (body.name, body.email, hash_password(body.password), body.phone or None, body.venue_id, iso(now_utc())),
    )
    user_id = cur.lastrowid
    ensure_ratings_rows(conn, user_id)
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return row_to_user_out(row)


@app.post("/auth/login", response_model=LoginResponse)
def login(body: LoginRequest, conn: sqlite3.Connection = Depends(db_dep)):
    rows = conn.execute("SELECT * FROM users WHERE email = ?", (body.email,)).fetchall()
    matches = [r for r in rows if r["password_hash"] and verify_password(body.password, r["password_hash"])]
    if not matches:
        raise HTTPException(401, "Invalid email or password")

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
    token, expires_at = create_session(conn, row["id"])
    return LoginResponse(token=token, expires_at=expires_at, user=row_to_user_out(row))


# ---- users ----

@app.get("/users/me", response_model=UserProfileOut)
def get_me(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    return _profile(conn, user)


@app.get("/users", response_model=list[UserOut])
def list_users(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    rows = conn.execute("SELECT * FROM users WHERE venue_id = ? ORDER BY name", (user["venue_id"],)).fetchall()
    return [row_to_user_out(r) for r in rows]


@app.get("/users/{user_id}", response_model=UserProfileOut)
def get_user(user_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    row = conn.execute(
        "SELECT * FROM users WHERE id = ? AND venue_id = ?", (user_id, user["venue_id"])
    ).fetchone()
    if row is None:
        raise HTTPException(404, "User not found")
    return _profile(conn, row)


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
    if body.opponent_id == user["id"]:
        raise HTTPException(400, "Cannot log a match against yourself")
    opponent = conn.execute(
        "SELECT * FROM users WHERE id = ? AND venue_id = ?", (body.opponent_id, user["venue_id"])
    ).fetchone()
    if opponent is None:
        raise HTTPException(404, "Opponent not found")
    require_sport_enabled(conn, user["venue_id"], body.sport)

    sets_won_reporter = 0
    sets_won_opponent = 0
    for s in body.sets:
        if s.reporter_points == s.opponent_points:
            raise HTTPException(400, "A set cannot end in a tie")
        if s.reporter_points > s.opponent_points:
            sets_won_reporter += 1
        else:
            sets_won_opponent += 1
    if sets_won_reporter == sets_won_opponent:
        raise HTTPException(400, "Sets are tied, add a deciding set")
    winner_id = user["id"] if sets_won_reporter > sets_won_opponent else body.opponent_id

    fixture = conn.execute(
        "SELECT league_fixtures.id, league_seasons.format_sets FROM league_fixtures "
        "JOIN league_groups ON league_groups.id = league_fixtures.group_id "
        "JOIN league_seasons ON league_seasons.id = league_groups.season_id "
        "WHERE league_seasons.venue_id = ? AND league_seasons.sport = ? AND league_seasons.status = 'active' "
        "AND league_fixtures.status = 'scheduled' AND ("
        "  (league_fixtures.player_a_id = ? AND league_fixtures.player_b_id = ?) "
        "  OR (league_fixtures.player_a_id = ? AND league_fixtures.player_b_id = ?))",
        (user["venue_id"], body.sport, user["id"], body.opponent_id, body.opponent_id, user["id"]),
    ).fetchone()
    league_fixture_id = fixture["id"] if fixture else None

    if fixture is not None:
        needed = required_set_wins(fixture["format_sets"])
        winner_sets = max(sets_won_reporter, sets_won_opponent)
        loser_sets = min(sets_won_reporter, sets_won_opponent)
        if winner_sets != needed or loser_sets >= needed:
            raise HTTPException(
                400,
                f"This league season is best of {fixture['format_sets']}: report sets until one side reaches "
                f"{needed} set wins",
            )

    created = now_utc()
    deadline = created + timedelta(hours=CONFIRM_WINDOW_HOURS)
    sets_json = json.dumps([{"reporter_points": s.reporter_points, "opponent_points": s.opponent_points} for s in body.sets])
    cur = conn.execute(
        "INSERT INTO matches (sport, reporter_id, opponent_id, winner_id, status, created_at, confirm_deadline, "
        "sets_json, venue_id, league_fixture_id) "
        "VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
        (body.sport, user["id"], body.opponent_id, winner_id, iso(created), iso(deadline), sets_json,
         user["venue_id"], league_fixture_id),
    )
    match_id = cur.lastrowid
    conn.execute(
        "INSERT INTO confirmations (match_id, responder_id, action) VALUES (?, ?, 'pending')",
        (match_id, body.opponent_id),
    )
    row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    return row_to_match_out(row)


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
    row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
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


# ---- ladder ----

@app.get("/ladder/{sport}", response_model=list[LadderEntryOut])
def get_ladder(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "ladder")
    require_sport_enabled(conn, user["venue_id"], sport)
    rows = conn.execute(
        "SELECT ratings.user_id, users.name, ratings.rating, ratings.matches_played "
        "FROM ratings JOIN users ON users.id = ratings.user_id "
        "WHERE ratings.sport = ? AND users.venue_id = ? "
        "ORDER BY ratings.rating DESC",
        (sport, user["venue_id"]),
    ).fetchall()
    return [
        LadderEntryOut(user_id=r["user_id"], name=r["name"], rating=r["rating"], matches_played=r["matches_played"], rank=i + 1)
        for i, r in enumerate(rows)
    ]


# ---- leagues ----

@app.get("/league/participation/me", response_model=list[SportLiteral])
def get_league_participation(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "league")
    rows = conn.execute("SELECT sport FROM league_participation WHERE user_id = ?", (user["id"],)).fetchall()
    return [row["sport"] for row in rows]


@app.post("/league/participation/{sport}", status_code=204)
def join_league(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "league")
    require_sport_enabled(conn, user["venue_id"], sport)
    conn.execute("INSERT OR IGNORE INTO league_participation (user_id, sport) VALUES (?, ?)", (user["id"], sport))


@app.delete("/league/participation/{sport}", status_code=204)
def leave_league(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "league")
    conn.execute("DELETE FROM league_participation WHERE user_id = ? AND sport = ?", (user["id"], sport))

def row_to_season_out(row: sqlite3.Row) -> LeagueSeasonOut:
    return LeagueSeasonOut(
        id=row["id"], sport=row["sport"], status=row["status"], format_sets=row["format_sets"],
        starts_at=row["starts_at"], ends_at=row["ends_at"], created_at=row["created_at"],
    )


@app.get("/league/seasons/preview", response_model=LeagueSeasonPreviewOut)
def preview_league_season(
    sport: SportLiteral,
    ends_at: str,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_admin(user)
    require_feature_enabled(conn, user["venue_id"], "league")
    require_sport_enabled(conn, user["venue_id"], sport)
    try:
        end_dt = parse_iso(ends_at)
    except ValueError:
        raise HTTPException(400, "Invalid ends_at")

    eligible = eligible_league_players(conn, user["venue_id"], sport)
    groups = split_into_groups(list(eligible), MAX_GROUP_SIZE)
    fixture_count = sum(len(g) * (len(g) - 1) // 2 for g in groups)
    venue = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    court_count = get_court_count(conn, user["venue_id"], sport)
    slots = generate_slots(venue, court_count, now_utc(), end_dt)
    return LeagueSeasonPreviewOut(
        sport=sport, eligible_count=len(eligible), group_sizes=[len(g) for g in groups],
        fixture_count=fixture_count, slot_count=len(slots), feasible=len(slots) >= fixture_count,
    )


@app.post("/league/seasons", response_model=LeagueSeasonOut, status_code=201)
def create_league_season(
    body: LeagueSeasonCreateRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_admin(user)
    require_feature_enabled(conn, user["venue_id"], "league")
    require_sport_enabled(conn, user["venue_id"], body.sport)
    existing = conn.execute(
        "SELECT id FROM league_seasons WHERE venue_id = ? AND sport = ? AND status = 'active'",
        (user["venue_id"], body.sport),
    ).fetchone()
    if existing:
        raise HTTPException(409, "A league season is already active for this sport")
    try:
        ends_at = parse_iso(body.ends_at)
    except ValueError:
        raise HTTPException(400, "Invalid ends_at")
    starts_at = now_utc()
    if ends_at <= starts_at:
        raise HTTPException(400, "ends_at must be in the future")

    eligible = eligible_league_players(conn, user["venue_id"], body.sport)
    if len(eligible) < 2:
        raise HTTPException(400, "Need at least 2 players signed up for league to start a season")

    players = []
    for row in eligible:
        rating = ensure_league_rating_row(conn, row["user_id"], body.sport)
        players.append({"user_id": row["user_id"], "rating": rating})
    players.sort(key=lambda p: p["rating"], reverse=True)

    cur = conn.execute(
        "INSERT INTO league_seasons (venue_id, sport, status, format_sets, starts_at, ends_at, created_at, created_by) "
        "VALUES (?, ?, 'active', ?, ?, ?, ?, ?)",
        (user["venue_id"], body.sport, body.format_sets, iso(starts_at), iso(ends_at), iso(starts_at), user["id"]),
    )
    season_id = cur.lastrowid

    for i, group_players in enumerate(split_into_groups(players, MAX_GROUP_SIZE)):
        name = chr(ord("A") + i) if i < 26 else str(i + 1)
        gcur = conn.execute(
            "INSERT INTO league_groups (season_id, rank_order, name) VALUES (?, ?, ?)", (season_id, i, name)
        )
        group_id = gcur.lastrowid
        for p in group_players:
            conn.execute(
                "INSERT INTO league_group_members (group_id, user_id, seed_rating) VALUES (?, ?, ?)",
                (group_id, p["user_id"], p["rating"]),
            )

    venue = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    season_row = conn.execute("SELECT * FROM league_seasons WHERE id = ?", (season_id,)).fetchone()
    # Raises 400 on insufficient capacity; db_dep wraps the whole request in one
    # transaction, so the season/groups/members inserted above roll back with it.
    schedule_fixtures(conn, season_row, venue)

    return row_to_season_out(season_row)


@app.get("/league/current", response_model=LeagueCurrentOut)
def get_current_league(
    sport: SportLiteral,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_feature_enabled(conn, user["venue_id"], "league")
    require_sport_enabled(conn, user["venue_id"], sport)
    season_row = conn.execute(
        "SELECT * FROM league_seasons WHERE venue_id = ? AND sport = ? AND status = 'active'",
        (user["venue_id"], sport),
    ).fetchone()
    if season_row is None:
        return LeagueCurrentOut()

    my_group_row = conn.execute(
        "SELECT league_groups.* FROM league_groups "
        "JOIN league_group_members ON league_group_members.group_id = league_groups.id "
        "WHERE league_groups.season_id = ? AND league_group_members.user_id = ?",
        (season_row["id"], user["id"]),
    ).fetchone()

    all_groups = conn.execute(
        "SELECT id, name FROM league_groups WHERE season_id = ? ORDER BY rank_order", (season_row["id"],)
    ).fetchall()
    other_groups = [
        LeagueGroupSummaryOut(id=g["id"], name=g["name"])
        for g in all_groups
        if not my_group_row or g["id"] != my_group_row["id"]
    ]

    group_out = None
    my_fixtures = []
    if my_group_row:
        standings = [LeagueStandingOut(**s) for s in league_standings(conn, my_group_row["id"])]
        group_out = LeagueGroupOut(id=my_group_row["id"], name=my_group_row["name"], standings=standings)

        fixture_rows = conn.execute(
            "SELECT league_fixtures.*, pa.name AS player_a_name, pb.name AS player_b_name "
            "FROM league_fixtures "
            "JOIN users pa ON pa.id = league_fixtures.player_a_id "
            "JOIN users pb ON pb.id = league_fixtures.player_b_id "
            "WHERE league_fixtures.group_id = ? "
            "AND (league_fixtures.player_a_id = ? OR league_fixtures.player_b_id = ?) "
            "ORDER BY league_fixtures.scheduled_at",
            (my_group_row["id"], user["id"], user["id"]),
        ).fetchall()
        resolved_fixtures = [resolve_fixture_if_overdue(conn, f) for f in fixture_rows]
        my_fixtures = []
        for resolved, original in zip(resolved_fixtures, fixture_rows):
            pending = conn.execute(
                "SELECT * FROM league_reschedules WHERE fixture_id = ? AND status = 'pending'", (resolved["id"],)
            ).fetchone()
            pending_out = (
                LeaguePendingRescheduleOut(
                    id=pending["id"], requester_id=pending["requester_id"],
                    proposed_slots=json.loads(pending["proposed_slots_json"]),
                )
                if pending else None
            )
            my_fixtures.append(LeagueFixtureOut(
                id=resolved["id"], group_id=resolved["group_id"], player_a_id=resolved["player_a_id"],
                player_a_name=original["player_a_name"], player_b_id=resolved["player_b_id"],
                player_b_name=original["player_b_name"], scheduled_at=resolved["scheduled_at"],
                court=resolved["court"], status=resolved["status"], match_id=resolved["match_id"],
                pending_reschedule=pending_out,
            ))

    return LeagueCurrentOut(
        season=row_to_season_out(season_row), group=group_out, other_groups=other_groups, my_fixtures=my_fixtures
    )


@app.get("/league/groups/{group_id}", response_model=LeagueGroupOut)
def get_league_group(group_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "league")
    group = conn.execute(
        "SELECT league_groups.* FROM league_groups "
        "JOIN league_seasons ON league_seasons.id = league_groups.season_id "
        "WHERE league_groups.id = ? AND league_seasons.venue_id = ?",
        (group_id, user["venue_id"]),
    ).fetchone()
    if group is None:
        raise HTTPException(404, "Group not found")
    standings = [LeagueStandingOut(**s) for s in league_standings(conn, group_id)]
    return LeagueGroupOut(id=group["id"], name=group["name"], standings=standings)


@app.get("/league/slots", response_model=list[LeagueSlotOut])
def get_league_slots(season_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "league")
    season = conn.execute(
        "SELECT * FROM league_seasons WHERE id = ? AND venue_id = ?", (season_id, user["venue_id"])
    ).fetchone()
    if season is None:
        raise HTTPException(404, "Season not found")
    venue = conn.execute("SELECT * FROM venues WHERE id = ?", (user["venue_id"],)).fetchone()
    court_count = get_court_count(conn, user["venue_id"], season["sport"])
    start = max(now_utc(), parse_iso(season["starts_at"]))
    all_slots = generate_slots(venue, court_count, start, parse_iso(season["ends_at"]))
    taken = {
        (row["scheduled_at"], row["court"])
        for row in conn.execute(
            "SELECT league_fixtures.scheduled_at, league_fixtures.court FROM league_fixtures "
            "JOIN league_groups ON league_groups.id = league_fixtures.group_id "
            "WHERE league_groups.season_id = ? AND league_fixtures.status IN ('scheduled', 'played')",
            (season_id,),
        ).fetchall()
    }
    return [LeagueSlotOut(starts_at=iso(t), court=c) for t, c in all_slots if (iso(t), c) not in taken]


@app.post("/league/fixtures/{fixture_id}/reschedule", response_model=LeagueRescheduleOut, status_code=201)
def request_reschedule(
    fixture_id: int,
    body: LeagueRescheduleRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_feature_enabled(conn, user["venue_id"], "league")
    fixture = conn.execute(
        "SELECT league_fixtures.* FROM league_fixtures "
        "JOIN league_groups ON league_groups.id = league_fixtures.group_id "
        "JOIN league_seasons ON league_seasons.id = league_groups.season_id "
        "WHERE league_fixtures.id = ? AND league_seasons.venue_id = ?",
        (fixture_id, user["venue_id"]),
    ).fetchone()
    if fixture is None:
        raise HTTPException(404, "Fixture not found")
    if user["id"] not in (fixture["player_a_id"], fixture["player_b_id"]):
        raise HTTPException(403, "Only a fixture participant can request a reschedule")
    if fixture["status"] != "scheduled":
        raise HTTPException(409, f"Fixture is already {fixture['status']}")
    existing = conn.execute(
        "SELECT id FROM league_reschedules WHERE fixture_id = ? AND status = 'pending'", (fixture_id,)
    ).fetchone()
    if existing:
        raise HTTPException(409, "A reschedule request is already pending for this fixture")

    proposed_json = json.dumps([s.model_dump() for s in body.proposed_slots])
    cur = conn.execute(
        "INSERT INTO league_reschedules (fixture_id, requester_id, proposed_slots_json, status, created_at) "
        "VALUES (?, ?, ?, 'pending', ?)",
        (fixture_id, user["id"], proposed_json, iso(now_utc())),
    )
    row = conn.execute("SELECT * FROM league_reschedules WHERE id = ?", (cur.lastrowid,)).fetchone()
    return row_to_reschedule_out(row)


@app.post("/league/reschedules/{reschedule_id}/respond", response_model=LeagueRescheduleOut)
def respond_to_reschedule(
    reschedule_id: int,
    body: LeagueRescheduleRespondRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_feature_enabled(conn, user["venue_id"], "league")
    reschedule = conn.execute(
        "SELECT league_reschedules.*, league_fixtures.player_a_id, league_fixtures.player_b_id "
        "FROM league_reschedules "
        "JOIN league_fixtures ON league_fixtures.id = league_reschedules.fixture_id "
        "JOIN league_groups ON league_groups.id = league_fixtures.group_id "
        "JOIN league_seasons ON league_seasons.id = league_groups.season_id "
        "WHERE league_reschedules.id = ? AND league_seasons.venue_id = ?",
        (reschedule_id, user["venue_id"]),
    ).fetchone()
    if reschedule is None:
        raise HTTPException(404, "Reschedule request not found")
    if reschedule["status"] != "pending":
        raise HTTPException(409, f"Reschedule request is already {reschedule['status']}")
    opponent_id = (
        reschedule["player_b_id"] if reschedule["requester_id"] == reschedule["player_a_id"] else reschedule["player_a_id"]
    )
    if user["id"] != opponent_id:
        raise HTTPException(403, "Only the other player can respond to this request")

    now = iso(now_utc())
    if body.accept:
        proposed = json.loads(reschedule["proposed_slots_json"])
        candidate = body.accepted_slot.model_dump() if body.accepted_slot else None
        if candidate not in proposed:
            raise HTTPException(400, "accepted_slot must be one of the proposed slots")
        conn.execute(
            "UPDATE league_reschedules SET status = 'accepted', accepted_slot = ?, responded_at = ? WHERE id = ?",
            (json.dumps(candidate), now, reschedule_id),
        )
        conn.execute(
            "UPDATE league_fixtures SET scheduled_at = ?, court = ? WHERE id = ?",
            (candidate["starts_at"], candidate["court"], reschedule["fixture_id"]),
        )
    else:
        conn.execute(
            "UPDATE league_reschedules SET status = 'declined', responded_at = ? WHERE id = ?",
            (now, reschedule_id),
        )

    row = conn.execute("SELECT * FROM league_reschedules WHERE id = ?", (reschedule_id,)).fetchone()
    return row_to_reschedule_out(row)


@app.post("/league/seasons/{season_id}/finish", response_model=LeagueSeasonOut)
def finish_league_season(season_id: int, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_admin(user)
    require_feature_enabled(conn, user["venue_id"], "league")
    season = conn.execute(
        "SELECT * FROM league_seasons WHERE id = ? AND venue_id = ?", (season_id, user["venue_id"])
    ).fetchone()
    if season is None:
        raise HTTPException(404, "Season not found")
    if season["status"] != "active":
        raise HTTPException(409, f"Season is already {season['status']}")

    scheduled_fixtures = conn.execute(
        "SELECT league_fixtures.* FROM league_fixtures "
        "JOIN league_groups ON league_groups.id = league_fixtures.group_id "
        "WHERE league_groups.season_id = ? AND league_fixtures.status = 'scheduled'",
        (season_id,),
    ).fetchall()
    for fixture in scheduled_fixtures:
        resolve_fixture_if_overdue(conn, fixture, force=True)

    conn.execute("UPDATE league_seasons SET status = 'finished' WHERE id = ?", (season_id,))
    row = conn.execute("SELECT * FROM league_seasons WHERE id = ?", (season_id,)).fetchone()
    return row_to_season_out(row)


# ---- matchmaking ----

@app.post("/availability", response_model=AvailabilityOut)
def set_availability(body: AvailabilityRequest, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "matchmaking")
    require_sport_enabled(conn, user["venue_id"], body.sport)
    created = now_utc()
    expires = created + timedelta(hours=AVAILABILITY_WINDOW_HOURS)
    conn.execute(
        "INSERT OR REPLACE INTO availability (user_id, sport, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (user["id"], body.sport, iso(created), iso(expires)),
    )
    return AvailabilityOut(sport=body.sport, expires_at=iso(expires))


@app.delete("/availability/{sport}")
def turn_off_availability(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "matchmaking")
    clear_availability(conn, user["id"], sport)
    return {"ok": True}


@app.get("/availability/me", response_model=list[AvailabilityOut])
def my_availability(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "matchmaking")
    rows = conn.execute(
        "SELECT * FROM availability WHERE user_id = ? AND expires_at > ?",
        (user["id"], iso(now_utc())),
    ).fetchall()
    return [AvailabilityOut(sport=r["sport"], expires_at=r["expires_at"]) for r in rows]


@app.get("/matchmaking/{sport}/candidates", response_model=list[MatchmakingCandidateOut])
def get_candidates(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "matchmaking")
    if not get_active_availability(conn, user["id"], sport):
        raise HTTPException(400, "Mark yourself as looking to play before browsing candidates")

    my_rating = get_rating(conn, user["id"], sport)
    rows = conn.execute(
        "SELECT u.id, u.name, r.rating, r.matches_played "
        "FROM availability a "
        "JOIN users u ON u.id = a.user_id "
        "JOIN ratings r ON r.user_id = u.id AND r.sport = a.sport "
        "WHERE a.sport = ? AND a.expires_at > ? AND a.user_id != ? AND u.venue_id = ? "
        "AND a.user_id NOT IN (SELECT swipee_id FROM swipes WHERE swiper_id = ? AND sport = ?)",
        (sport, iso(now_utc()), user["id"], user["venue_id"], user["id"], sport),
    ).fetchall()
    candidates = [
        MatchmakingCandidateOut(
            user_id=r["id"],
            name=r["name"],
            rating=r["rating"],
            matches_played=r["matches_played"],
            rating_diff=abs(r["rating"] - my_rating),
        )
        for r in rows
    ]
    candidates.sort(key=lambda c: c.rating_diff)
    return candidates


@app.post("/matchmaking/{sport}/swipe", response_model=SwipeResponse)
def swipe(
    sport: SportLiteral,
    body: SwipeRequest,
    user: sqlite3.Row = Depends(current_user),
    conn: sqlite3.Connection = Depends(db_dep),
):
    require_feature_enabled(conn, user["venue_id"], "matchmaking")
    if body.target_user_id == user["id"]:
        raise HTTPException(400, "Cannot swipe on yourself")
    target_user = conn.execute(
        "SELECT * FROM users WHERE id = ? AND venue_id = ?", (body.target_user_id, user["venue_id"])
    ).fetchone()
    if target_user is None:
        raise HTTPException(404, "This player is no longer looking to play")
    if not get_active_availability(conn, user["id"], sport):
        raise HTTPException(400, "Mark yourself as looking to play before swiping")
    if not get_active_availability(conn, body.target_user_id, sport):
        raise HTTPException(404, "This player is no longer looking to play")

    conn.execute(
        "INSERT OR REPLACE INTO swipes (swiper_id, swipee_id, sport, direction, created_at) VALUES (?, ?, ?, ?, ?)",
        (user["id"], body.target_user_id, sport, body.direction, iso(now_utc())),
    )

    if body.direction != "like":
        return SwipeResponse(matched=False)

    reverse = conn.execute(
        "SELECT 1 FROM swipes WHERE swiper_id = ? AND swipee_id = ? AND sport = ? AND direction = 'like'",
        (body.target_user_id, user["id"], sport),
    ).fetchone()
    if not reverse:
        return SwipeResponse(matched=False)

    clear_availability(conn, user["id"], sport)
    clear_availability(conn, body.target_user_id, sport)

    return SwipeResponse(
        matched=True,
        connection=ConnectionOut(
            sport=sport,
            user_id=target_user["id"],
            name=target_user["name"],
            email=target_user["email"],
            phone=target_user["phone"],
            rating=get_rating(conn, target_user["id"], sport),
        ),
    )


@app.get("/matchmaking/connections", response_model=list[ConnectionOut])
def my_connections(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    require_feature_enabled(conn, user["venue_id"], "matchmaking")
    rows = conn.execute(
        "SELECT s1.sport, u.id, u.name, u.email, u.phone "
        "FROM swipes s1 "
        "JOIN swipes s2 ON s2.swiper_id = s1.swipee_id AND s2.swipee_id = s1.swiper_id AND s2.sport = s1.sport "
        "JOIN users u ON u.id = s1.swipee_id "
        "WHERE s1.swiper_id = ? AND s1.direction = 'like' AND s2.direction = 'like' "
        "ORDER BY s1.created_at DESC",
        (user["id"],),
    ).fetchall()
    return [
        ConnectionOut(
            sport=r["sport"], user_id=r["id"], name=r["name"], email=r["email"], phone=r["phone"],
            rating=get_rating(conn, r["id"], r["sport"]),
        )
        for r in rows
    ]


# ---- admin ----

@app.post("/admin/run-auto-confirm")
def run_auto_confirm(conn: sqlite3.Connection = Depends(db_dep)):
    count = sweep_expired(conn)
    return {"resolved": count}


# ---- frontend static files (mounted last so API routes above take priority) ----

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "frontend")

if os.path.isdir(FRONTEND_DIR):

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def frontend_index():
        """Serves index.html with a cache-busting ?v= on styles.css/app.js derived from their
        mtimes, so browsers can't serve a stale copy after an edit without a manual hard refresh."""
        html_path = os.path.join(FRONTEND_DIR, "index.html")
        html = open(html_path, encoding="utf-8").read()
        version = int(max(
            os.path.getmtime(os.path.join(FRONTEND_DIR, "styles.css")),
            os.path.getmtime(os.path.join(FRONTEND_DIR, "app.js")),
        ))
        html = html.replace('href="styles.css"', f'href="styles.css?v={version}"')
        html = html.replace('src="app.js"', f'src="app.js?v={version}"')
        return HTMLResponse(html)

    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
