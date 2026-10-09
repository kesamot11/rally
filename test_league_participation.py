import json
import os
import tempfile
import unittest
from datetime import timedelta

import app as rally


class LeagueParticipationTest(unittest.TestCase):
    def test_season_uses_opted_in_players_even_without_matches(self):
        with tempfile.TemporaryDirectory() as directory:
            previous_path = rally.DB_PATH
            rally.DB_PATH = os.path.join(directory, "rally.db")
            try:
                rally.init_db()
                with rally.db_session() as conn:
                    venue_id = conn.execute(
                        "INSERT INTO venues (name, slug, enabled_sports, created_at) VALUES (?, ?, ?, ?)",
                        ("Test", "test", json.dumps(list(rally.SPORTS)), rally.iso(rally.now_utc())),
                    ).lastrowid
                    users = []
                    for i in range(3):
                        user_id = conn.execute(
                            "INSERT INTO users (name, email, venue_id, created_at) VALUES (?, ?, ?, ?)",
                            (f"Player {i}", f"player{i}@example.com", venue_id, rally.iso(rally.now_utc())),
                        ).lastrowid
                        rally.ensure_ratings_rows(conn, user_id)
                        users.append(user_id)
                    conn.execute(
                        "UPDATE ratings SET matches_played = 1 WHERE user_id = ? AND sport = 'squash'",
                        (users[2],),
                    )
                    for user_id in users[:2]:
                        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                        rally.join_league("squash", user, conn)
                    conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (users[0],))
                    admin = conn.execute("SELECT * FROM users WHERE id = ?", (users[0],)).fetchone()
                    self.assertEqual([r["user_id"] for r in rally.eligible_league_players(conn, venue_id, "squash")], users[:2])
                    self.assertEqual(rally.eligible_league_players(conn, venue_id, "badminton"), [])
                    season = rally.create_league_season(
                        rally.LeagueSeasonCreateRequest(
                            sport="squash", ends_at=rally.iso(rally.now_utc() + timedelta(days=2))
                        ), admin, conn,
                    )
                    members = conn.execute(
                        "SELECT user_id FROM league_group_members JOIN league_groups "
                        "ON league_groups.id = league_group_members.group_id WHERE league_groups.season_id = ? "
                        "ORDER BY user_id",
                        (season.id,),
                    ).fetchall()
                    self.assertEqual([row["user_id"] for row in members], users[:2])
                    self.assertEqual(conn.execute(
                        "SELECT matches_played FROM ratings WHERE user_id = ? AND sport = 'squash'",
                        (users[1],),
                    ).fetchone()["matches_played"], 0)
                    self.assertEqual(rally.get_rating(conn, users[1], "squash", scope="league"), rally.DEFAULT_RATING)
                    rally.leave_league("squash", admin, conn)
                    self.assertEqual([r["user_id"] for r in rally.eligible_league_players(conn, venue_id, "squash")], [users[1]])
                    self.assertEqual(conn.execute(
                        "SELECT COUNT(*) FROM league_group_members JOIN league_groups "
                        "ON league_groups.id = league_group_members.group_id WHERE league_groups.season_id = ?",
                        (season.id,),
                    ).fetchone()[0], 2)
            finally:
                rally.DB_PATH = previous_path


if __name__ == "__main__":
    unittest.main()
