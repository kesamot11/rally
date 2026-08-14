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
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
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
AVAILABILITY_WINDOW_HOURS = 24

PBKDF2_ITERATIONS = 300_000


# --------------------------------------------------------------------------
# time / id helpers
# --------------------------------------------------------------------------

def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def parse_iso(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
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
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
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


def get_rating(conn: sqlite3.Connection, user_id: int, sport: str) -> float:
    row = conn.execute(
        "SELECT rating FROM ratings WHERE user_id = ? AND sport = ?", (user_id, sport)
    ).fetchone()
    return row["rating"] if row else DEFAULT_RATING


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
    """Updates ratings table, returns (winner_before, winner_after, loser_before, loser_after)."""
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
    return len(rows)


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
    address: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]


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


def row_to_venue_out(row: sqlite3.Row) -> VenueOut:
    return VenueOut(
        id=row["id"], name=row["name"], slug=row["slug"], enabled_sports=json.loads(row["enabled_sports"]),
        address=row["address"], latitude=row["latitude"], longitude=row["longitude"],
    )


def row_to_match_out(row: sqlite3.Row) -> MatchOut:
    fields = {k: row[k] for k in MatchOut.model_fields.keys() if k != "sets"}
    fields["sets"] = json.loads(row["sets_json"])
    return MatchOut(**fields)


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
    return row_to_venue_out(row)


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
    return row_to_venue_out(row)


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

    created = now_utc()
    deadline = created + timedelta(hours=CONFIRM_WINDOW_HOURS)
    sets_json = json.dumps([{"reporter_points": s.reporter_points, "opponent_points": s.opponent_points} for s in body.sets])
    cur = conn.execute(
        "INSERT INTO matches (sport, reporter_id, opponent_id, winner_id, status, created_at, confirm_deadline, sets_json, venue_id) "
        "VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
        (body.sport, user["id"], body.opponent_id, winner_id, iso(created), iso(deadline), sets_json, user["venue_id"]),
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


# ---- matchmaking ----

@app.post("/availability", response_model=AvailabilityOut)
def set_availability(body: AvailabilityRequest, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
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
    clear_availability(conn, user["id"], sport)
    return {"ok": True}


@app.get("/availability/me", response_model=list[AvailabilityOut])
def my_availability(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
    rows = conn.execute(
        "SELECT * FROM availability WHERE user_id = ? AND expires_at > ?",
        (user["id"], iso(now_utc())),
    ).fetchall()
    return [AvailabilityOut(sport=r["sport"], expires_at=r["expires_at"]) for r in rows]


@app.get("/matchmaking/{sport}/candidates", response_model=list[MatchmakingCandidateOut])
def get_candidates(sport: SportLiteral, user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(db_dep)):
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
