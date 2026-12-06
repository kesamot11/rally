"""
Seed script for Rally — resets the DB and creates one squash club with 20 fake players
and five league rounds in different states and formats, so every screen has something to show:

    round 1, 2   finished (played, a few unplayed, one disputed)
    round 3      being played in groups (some results in, one awaiting confirmation, rest open)
    round 4      knockout bracket of 8: quarterfinals played, semifinals under way
    round 5      signup open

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
SEED_VENUE_NAME = "SC FIDOR"
SPORT = "squash"


def reset_db():
    if os.path.exists(rally.DB_PATH):
        os.remove(rally.DB_PATH)
    rally.init_db()


def create_venue(conn) -> int:
    slug = rally.unique_venue_slug(conn, SEED_VENUE_NAME)
    cur = conn.execute(
        "INSERT INTO venues (name, slug, enabled_sports, created_at, invite_code) VALUES (?, ?, ?, ?, ?)",
        (SEED_VENUE_NAME, slug, json.dumps([SPORT]), rally.iso(rally.now_utc()), rally.new_invite_code(conn)),
    )
    return cur.lastrowid


def create_players(conn, venue_id: int) -> list[int]:
    ids = []
    for i in range(20):
        name = f"{FIRST_NAMES[i]} {LAST_NAMES[i]}"
        email = f"{FIRST_NAMES[i].lower()}.{LAST_NAMES[i].lower()}{i}@example.com"
        phone = f"+420 600 000 {i:03d}" if i % 2 == 0 else None
        role = "admin" if i == 0 else "player"
        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash, phone, venue_id, role, auth_provider, created_at, "
            "email_verified_at) VALUES (?, ?, ?, ?, ?, ?, 'password', ?, ?)",
            (name, email, rally.hash_password(SEED_PASSWORD), phone, venue_id, role, rally.iso(rally.now_utc()),
             rally.iso(rally.now_utc())),
        )
        rally.ensure_ratings_rows(conn, cur.lastrowid)
        ids.append(cur.lastrowid)
    return ids


def generate_sets(reporter_wins: bool) -> list[dict]:
    """Random plausible best-of-5 scoreline to 11: the winner takes 3 sets, the loser 0-2,
    and the winner always takes the last set played."""
    sets_winner_took = [True, True] + [False] * random.choice([0, 0, 1, 1, 2])
    random.shuffle(sets_winner_took)
    sets = []
    for winner_took_set in sets_winner_took + [True]:
        loser_points = random.choices([0, 2, 4, 5, 6, 7, 8, 9], weights=[1, 1, 2, 3, 3, 3, 2, 1])[0]
        if winner_took_set == reporter_wins:
            sets.append({"reporter_points": 11, "opponent_points": loser_points})
        else:
            sets.append({"reporter_points": loser_points, "opponent_points": 11})
    return sets


def open_and_draw(conn, venue_id, signup_deadline, play_deadline, players, **round_fields) -> list:
    """Creates a round, signs the given players up (in order) and draws it. Returns the
    round's pairing rows."""
    round_row = rally.create_round(conn, venue_id, SPORT, signup_deadline, play_deadline, **round_fields)
    for i, user_id in enumerate(players):
        conn.execute(
            "INSERT INTO round_signups (round_id, user_id, created_at) VALUES (?, ?, ?)",
            (round_row["id"], user_id, rally.iso(signup_deadline - timedelta(days=3) + timedelta(minutes=i))),
        )
    rally.draw_round(conn, round_row)
    return conn.execute("SELECT * FROM pairings WHERE round_id = ? ORDER BY id", (round_row["id"],)).fetchall()


def report(conn, pairing_row, created, outcome=None, winner_id=None):
    """Reports a result for a pairing (random unless a winner is given); resolves it when an
    outcome is given."""
    pairing = rally.get_pairing(conn, pairing_row["id"])
    reporter_id = winner_id or random.choice([pairing["player_a_id"], pairing["player_b_id"]])
    sets = generate_sets(reporter_wins=bool(winner_id) or random.choice([True, False]))
    match = rally.report_match(conn, pairing, reporter_id, sets, created)
    if outcome:
        rally.resolve_match(conn, match, outcome)


def create_rounds(conn, player_ids: list[int], venue_id: int) -> None:
    now = rally.now_utc()
    admin_id, others = player_ids[0], player_ids[1:]

    # Two finished rounds, two weeks each.
    for start_days_ago, signup_count in ((42, 15), (28, 17)):
        signup_deadline = now - timedelta(days=start_days_ago)
        play_deadline = signup_deadline + timedelta(days=14)
        pairings = open_and_draw(
            conn, venue_id, signup_deadline, play_deadline, [admin_id] + random.sample(others, signup_count)
        )
        for i, pairing in enumerate(pairings):
            played_at = signup_deadline + timedelta(days=random.uniform(1, 13))
            if i == 2:
                continue                                  # never played
            elif i == 5:
                report(conn, pairing, played_at, "disputed")   # disputed, then never replayed
            else:
                report(conn, pairing, played_at, random.choice(["confirmed", "confirmed", "auto_confirmed"]))

    # The round currently being played, in groups of up to 4. The admin's own group matches
    # stay open to try reporting a result.
    pairings = open_and_draw(
        conn, venue_id, now - timedelta(days=9), now + timedelta(days=5),
        [admin_id] + random.sample(others, 16), format="groups", group_size=4,
    )
    reported = 0
    for pairing in pairings:
        if admin_id in (pairing["player_a_id"], pairing["player_b_id"]):
            continue
        reported += 1
        if reported <= 10:
            report(conn, pairing, now - timedelta(days=random.uniform(1, 8)), "confirmed")
        elif reported == 11:
            report(conn, pairing, now - timedelta(hours=3))     # awaiting the opponent's confirmation

    # A knockout bracket of 8. The quarterfinals are played (the admin wins theirs), which lets
    # advance_rounds build the semifinals; one semifinal is played, the admin's is still open.
    quarterfinals = open_and_draw(
        conn, venue_id, now - timedelta(days=4), now + timedelta(days=10),
        [admin_id] + random.sample(others, 7), format="knockout",
    )
    for pairing in quarterfinals:
        admin_plays = admin_id in (pairing["player_a_id"], pairing["player_b_id"])
        report(conn, pairing, now - timedelta(days=2), "confirmed", winner_id=admin_id if admin_plays else None)
    rally.advance_rounds(conn)
    semifinals = conn.execute(
        "SELECT * FROM pairings WHERE round_id = ? AND stage = 2", (quarterfinals[0]["round_id"],)
    ).fetchall()
    for pairing in semifinals:
        if admin_id not in (pairing["player_a_id"], pairing["player_b_id"]):
            report(conn, pairing, now - timedelta(hours=20), "confirmed")

    # Signup for the next round is open; the admin hasn't signed up yet.
    next_round = rally.create_round(conn, venue_id, SPORT, now + timedelta(days=5), now + timedelta(days=19))
    for i, user_id in enumerate(random.sample(others, 7)):
        conn.execute(
            "INSERT INTO round_signups (round_id, user_id, created_at) VALUES (?, ?, ?)",
            (next_round["id"], user_id, rally.iso(now - timedelta(hours=30 - i))),
        )

    rally.advance_rounds(conn)   # marks the two past rounds finished


def main():
    reset_db()
    conn = rally.get_conn()
    try:
        venue_id = create_venue(conn)
        player_ids = create_players(conn, venue_id)
        create_rounds(conn, player_ids, venue_id)
        conn.commit()
    finally:
        conn.close()

    print(f"Seeded venue '{SEED_VENUE_NAME}', 20 players (login password: '{SEED_PASSWORD}'), 5 league rounds -> {rally.DB_PATH}")
    print(f"Admin login: {FIRST_NAMES[0].lower()}.{LAST_NAMES[0].lower()}0@example.com")


if __name__ == "__main__":
    main()
