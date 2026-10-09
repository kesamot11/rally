"""
Seed script for Rally — creates 20 fake players and 100 matches spread
across pending / confirmed / auto_confirmed / voided states so the
ladder and match history have something to inspect.

Usage:
    python seed.py
"""

import json
import os
import random
from datetime import timedelta

import app as rally

FIRST_NAMES = [
    "Alex", "Jordan", "Sam", "Taylor", "Morgan", "Casey", "Riley", "Jamie",
    "Avery", "Quinn", "Drew", "Reese", "Skyler", "Cameron", "Rowan", "Finley",
    "Blake", "Hayden", "Emerson", "Dakota",
]
LAST_NAMES = [
    "Novak", "Kral", "Svoboda", "Dvorak", "Cerny", "Prochazka", "Kucera",
    "Vesely", "Horak", "Nemec", "Marek", "Pokorny", "Pospisil", "Hajek",
    "Sykora", "Fiala", "Sedlak", "Benes", "Blaha", "Vanek",
]

SEED_PASSWORD = "password123"
SEED_VENUE_NAME = "Riverside Sports Club"


def reset_db():
    if os.path.exists(rally.DB_PATH):
        os.remove(rally.DB_PATH)
    rally.init_db()


def create_venue(conn) -> int:
    slug = rally.unique_venue_slug(conn, SEED_VENUE_NAME)
    cur = conn.execute(
        "INSERT INTO venues (name, slug, enabled_sports, created_at) VALUES (?, ?, ?, ?)",
        (SEED_VENUE_NAME, slug, json.dumps(list(rally.SPORTS)), rally.iso(rally.now_utc())),
    )
    return cur.lastrowid


def create_players(conn, venue_id: int) -> list[int]:
    ids = []
    for i in range(20):
        name = f"{FIRST_NAMES[i]} {LAST_NAMES[i]}"
        email = f"{FIRST_NAMES[i].lower()}.{LAST_NAMES[i].lower()}{i}@example.com"
        role = "admin" if i == 0 else "player"
        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash, venue_id, role, auth_provider, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'password', ?)",
            (name, email, rally.hash_password(SEED_PASSWORD), venue_id, role, rally.iso(rally.now_utc())),
        )
        user_id = cur.lastrowid
        rally.ensure_ratings_rows(conn, user_id)
        if i < 12:
            for sport in rally.SPORTS:
                conn.execute(
                    "INSERT INTO league_participation (user_id, sport) VALUES (?, ?)",
                    (user_id, sport),
                )
        ids.append(user_id)
    return ids


def generate_sets(reporter_wins: bool) -> list[dict]:
    """Random plausible scoreline: 1, 3 or 5 sets played to 11, winner takes the majority."""
    total_sets = random.choice([1, 1, 3, 3, 3, 3, 5, 5])
    sets_needed = total_sets // 2 + 1
    slots = [True] * sets_needed + [False] * (total_sets - sets_needed)
    random.shuffle(slots)
    sets = []
    for overall_winner_took_this_set in slots:
        this_set_reporter_wins = overall_winner_took_this_set == reporter_wins
        loser_points = random.choices([0, 2, 4, 5, 6, 7, 8, 9], weights=[1, 1, 2, 3, 3, 3, 2, 1])[0]
        if this_set_reporter_wins:
            sets.append({"reporter_points": 11, "opponent_points": loser_points})
        else:
            sets.append({"reporter_points": loser_points, "opponent_points": 11})
    return sets


def insert_match(conn, sport, reporter_id, opponent_id, sets, created_at, venue_id):
    sets_won_reporter = sum(1 for s in sets if s["reporter_points"] > s["opponent_points"])
    winner_id = reporter_id if sets_won_reporter > len(sets) - sets_won_reporter else opponent_id
    deadline = created_at + timedelta(hours=rally.CONFIRM_WINDOW_HOURS)
    cur = conn.execute(
        "INSERT INTO matches (sport, reporter_id, opponent_id, winner_id, status, created_at, confirm_deadline, sets_json, venue_id) "
        "VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
        (sport, reporter_id, opponent_id, winner_id, rally.iso(created_at), rally.iso(deadline), json.dumps(sets), venue_id),
    )
    match_id = cur.lastrowid
    conn.execute(
        "INSERT INTO confirmations (match_id, responder_id, action) VALUES (?, ?, 'pending')",
        (match_id, opponent_id),
    )
    return conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()


def create_matches(conn, player_ids: list[int], venue_id: int) -> None:
    now = rally.now_utc()
    # 60 resolved-confirmed, 15 resolved-via-auto-confirm, 10 disputed/voided, 15 still pending
    outcomes = (
        ["confirmed"] * 60
        + ["auto_confirmed"] * 15
        + ["disputed"] * 10
        + ["pending"] * 15
    )
    random.shuffle(outcomes)

    for outcome in outcomes:
        reporter_id, opponent_id = random.sample(player_ids, 2)
        sport = random.choice(rally.SPORTS)
        sets = generate_sets(reporter_wins=random.choice([True, False]))

        if outcome == "pending":
            created_at = now - timedelta(hours=random.uniform(0, 20))
        elif outcome == "auto_confirmed":
            created_at = now - timedelta(hours=random.uniform(25, 24 * 30))
        else:
            created_at = now - timedelta(hours=random.uniform(1, 24 * 30))

        row = insert_match(conn, sport, reporter_id, opponent_id, sets, created_at, venue_id)

        if outcome != "pending":
            rally.resolve_match(conn, row, outcome)


def main():
    reset_db()
    conn = rally.get_conn()
    try:
        venue_id = create_venue(conn)
        player_ids = create_players(conn, venue_id)
        create_matches(conn, player_ids, venue_id)
        conn.commit()
    finally:
        conn.close()

    print(f"Seeded venue '{SEED_VENUE_NAME}', 20 players (login password: '{SEED_PASSWORD}'), and 100 matches -> {rally.DB_PATH}")
    print(f"Admin login: {FIRST_NAMES[0].lower()}.{LAST_NAMES[0].lower()}0@example.com")


if __name__ == "__main__":
    main()
