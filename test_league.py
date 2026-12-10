"""Self-check for the league round flow. Run: python test_league.py"""

import json
import os
import tempfile
import unittest
from datetime import timedelta

from fastapi import HTTPException

import app as rally


def won_3_0():
    return [rally.SetScore(reporter_points=11, opponent_points=5) for _ in range(3)]


class PairPlayersTest(unittest.TestCase):
    def test_pairs_neighbours_by_rank(self):
        self.assertEqual(rally.pair_players([1, 2, 3, 4, 5, 6], {}), [(1, 2), (3, 4), (5, 6)])

    def test_skips_a_recent_opponent(self):
        self.assertEqual(rally.pair_players([1, 2, 3, 4], {1: {2}, 2: {1}}), [(1, 3), (2, 4)])

    def test_falls_back_to_a_rematch_when_everyone_was_met(self):
        self.assertEqual(rally.pair_players([1, 2], {1: {2}, 2: {1}}), [(1, 2)])


class SplitIntoGroupsTest(unittest.TestCase):
    def test_balances_group_sizes(self):
        sizes = lambda n, max_size: [len(g) for g in rally.split_into_groups(list(range(n)), max_size)]
        self.assertEqual(sizes(9, 4), [3, 3, 3])
        self.assertEqual(sizes(5, 4), [3, 2])
        self.assertEqual(sizes(4, 4), [4])
        # Strongest players stay together in the first group.
        self.assertEqual(rally.split_into_groups([1, 2, 3, 4, 5], 4)[0], [1, 2, 3])


class BracketOrderTest(unittest.TestCase):
    def test_top_seeds_meet_as_late_as_possible(self):
        self.assertEqual(rally.bracket_order(2), [1, 2])
        self.assertEqual(rally.bracket_order(8), [1, 8, 4, 5, 2, 7, 3, 6])


class RoundFlowTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.previous_path = rally.DB_PATH
        rally.DB_PATH = os.path.join(self.directory.name, "rally.db")
        rally.init_db()
        self.conn = rally.get_conn()
        venue_id = self.conn.execute(
            "INSERT INTO venues (name, slug, enabled_sports, created_at) VALUES (?, ?, ?, ?)",
            ("Test", "test", json.dumps(["squash"]), rally.iso(rally.now_utc())),
        ).lastrowid
        self.users = []
        for i in range(5):
            user_id = self.conn.execute(
                "INSERT INTO users (name, email, venue_id, role, created_at) VALUES (?, ?, ?, ?, ?)",
                (f"Player {i}", f"player{i}@example.com", venue_id, "admin" if i == 0 else "player",
                 rally.iso(rally.now_utc())),
            ).lastrowid
            rally.ensure_ratings_rows(self.conn, user_id)
            self.users.append(self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
        self.admin = self.users[0]

    def tearDown(self):
        self.conn.close()
        rally.DB_PATH = self.previous_path
        self.directory.cleanup()

    def open_round(self, **fields):
        now = rally.now_utc()
        return rally.open_round(
            rally.RoundCreateRequest(
                sport="squash",
                signup_deadline=rally.iso(now + timedelta(days=1)),
                play_deadline=rally.iso(now + timedelta(days=8)),
                **fields,
            ),
            self.admin, self.conn,
        )

    def catch_mail(self):
        """Turns mail on for this test and collects what would be sent: a list of batches, each a
        list of (recipient, subject, body)."""
        sent = []
        for name, value in (("send_mail", sent.append), ("MAIL_ON", True), ("PUBLIC_URL", "https://rally.test")):
            self.addCleanup(setattr, rally, name, getattr(rally, name))
            setattr(rally, name, value)
        return sent

    def get_round(self, round_id, user=None):
        rounds = rally.list_rounds("squash", user or self.admin, self.conn)
        return next(r for r in rounds if r.id == round_id)

    def test_signup_draw_report_dispute_confirm(self):
        round_id = self.open_round().id
        with self.assertRaises(HTTPException) as second_signup_round:
            self.open_round()
        self.assertEqual(second_signup_round.exception.status_code, 409)

        for i, user in enumerate(self.users):
            rally.sign_up_for_round(round_id, user, self.conn)
            # Distinct timestamps so "last to sign up" is unambiguous.
            self.conn.execute(
                "UPDATE round_signups SET created_at = ? WHERE round_id = ? AND user_id = ?",
                (rally.iso(rally.now_utc() + timedelta(seconds=i)), round_id, user["id"]),
            )
        rally.draw_round_now(round_id, self.admin, self.conn)

        drawn = self.get_round(round_id)
        self.assertEqual(drawn.status, "playing")
        self.assertEqual(len(drawn.pairings), 2)
        paired = {p.player_a_id for p in drawn.pairings} | {p.player_b_id for p in drawn.pairings}
        # Five signups: the last one to sign up gets the bye.
        self.assertEqual(paired, {u["id"] for u in self.users[:4]})
        self.assertFalse(any(p.opponent_contact for p in self.get_round(round_id, self.users[4]).pairings))

        pairing = drawn.pairings[0]
        by_id = {u["id"]: u for u in self.users}
        reporter, responder = by_id[pairing.player_a_id], by_id[pairing.player_b_id]
        # Only the drawn opponent's contact is revealed, and only on your own pairing.
        own, other = self.get_round(round_id, reporter).pairings
        self.assertEqual(own.opponent_contact.email, responder["email"])
        self.assertIsNone(other.opponent_contact)

        outsider = next(u for u in self.users if u["id"] not in (reporter["id"], responder["id"]))
        with self.assertRaises(HTTPException) as not_your_match:
            rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), outsider, self.conn)
        self.assertEqual(not_your_match.exception.status_code, 403)
        with self.assertRaises(HTTPException) as wrong_format:
            rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()[:2]), reporter, self.conn)
        self.assertEqual(wrong_format.exception.status_code, 400)

        match = rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), reporter, self.conn)
        with self.assertRaises(HTTPException) as double_report:
            rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), responder, self.conn)
        self.assertEqual(double_report.exception.status_code, 409)

        # A dispute voids the match and reopens the pairing without touching ratings.
        rally.dispute_match(match.id, responder, self.conn)
        self.assertEqual(self.get_round(round_id).pairings[0].status, "open")
        self.assertEqual(rally.get_rating(self.conn, reporter["id"], "squash"), rally.DEFAULT_RATING)

        match = rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), reporter, self.conn)
        rally.confirm_match(match.id, responder, self.conn)
        played = self.get_round(round_id).pairings[0]
        self.assertEqual((played.status, played.winner_id), ("played", reporter["id"]))
        self.assertGreater(rally.get_rating(self.conn, reporter["id"], "squash"), rally.DEFAULT_RATING)

        standings = rally.get_standings("squash", self.admin, self.conn)
        self.assertEqual(standings[0].user_id, reporter["id"])
        self.assertEqual((standings[0].played, standings[0].won, standings[0].lost), (1, 1, 0))
        self.assertEqual((standings[-1].user_id, standings[-1].lost), (responder["id"], 1))

    def test_deadlines_advance_rounds_and_draw_avoids_rematches(self):
        first = self.open_round().id
        for user in self.users[:4]:
            rally.sign_up_for_round(first, user, self.conn)
        past = rally.iso(rally.now_utc() - timedelta(minutes=1))
        # Signup deadline passed: the next read draws the round without any admin action.
        self.conn.execute("UPDATE rounds SET signup_deadline = ? WHERE id = ?", (past, first))
        first_round = self.get_round(first)
        self.assertEqual(first_round.status, "playing")
        with self.assertRaises(HTTPException) as late_signup:
            rally.sign_up_for_round(first, self.users[4], self.conn)
        self.assertEqual(late_signup.exception.status_code, 409)
        first_pairs = {frozenset((p.player_a_id, p.player_b_id)) for p in first_round.pairings}

        # Same four players in the next round: nobody is drawn against the same opponent.
        second = self.open_round().id
        for user in self.users[:4]:
            rally.sign_up_for_round(second, user, self.conn)
        rally.draw_round_now(second, self.admin, self.conn)
        second_pairs = {frozenset((p.player_a_id, p.player_b_id)) for p in self.get_round(second).pairings}
        self.assertEqual(len(second_pairs), 2)
        self.assertFalse(first_pairs & second_pairs)

        # Play deadline passed: the round finishes and unplayed pairings can't be reported.
        self.conn.execute("UPDATE rounds SET play_deadline = ? WHERE id = ?", (past, first))
        finished = self.get_round(first)
        self.assertEqual(finished.status, "finished")
        pairing = finished.pairings[0]
        reporter = next(u for u in self.users if u["id"] == pairing.player_a_id)
        with self.assertRaises(HTTPException) as too_late:
            rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), reporter, self.conn)
        self.assertEqual(too_late.exception.status_code, 409)

    def test_groups_round_is_a_round_robin_per_group(self):
        round_id = self.open_round(format="groups", group_size=4).id
        for user in self.users:
            rally.sign_up_for_round(round_id, user, self.conn)
        # Give two players a clear rating lead so the group split is deterministic.
        top = self.users[:2]
        self.conn.execute(
            "UPDATE ratings SET rating = 1700 WHERE sport = 'squash' AND user_id IN (?, ?)",
            (top[0]["id"], top[1]["id"]),
        )
        rally.draw_round_now(round_id, self.admin, self.conn)

        drawn = self.get_round(round_id, top[0])
        self.assertEqual((drawn.status, drawn.format), ("playing", "groups"))
        # Five players, max four per group -> groups of 3 and 2 -> 3 + 1 pairings, nobody sits out.
        self.assertEqual([len(g.standings) for g in drawn.groups], [3, 2])
        self.assertEqual([p.group for p in drawn.pairings], ["A", "A", "A", "B"])
        group_a = {s.user_id for s in drawn.groups[0].standings}
        self.assertTrue({top[0]["id"], top[1]["id"]} <= group_a)

        # A player in a group of three has two opponents, each with their own contact.
        mine = [p for p in drawn.pairings if p.opponent_contact]
        self.assertEqual(len(mine), 2)

        by_id = {u["id"]: u for u in self.users}
        for pairing in mine:
            opponent_id = pairing.player_b_id if pairing.player_a_id == top[0]["id"] else pairing.player_a_id
            match = rally.create_match(
                rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), top[0], self.conn
            )
            rally.confirm_match(match.id, by_id[opponent_id], self.conn)

        leader = self.get_round(round_id).groups[0].standings[0]
        self.assertEqual((leader.user_id, leader.played, leader.won, leader.lost), (top[0]["id"], 2, 2, 0))

    def test_knockout_byes_advancing_and_unplayed_matches(self):
        round_id = self.open_round(format="knockout").id
        # Distinct ratings make the seeding deterministic: seeds[0] is the top seed.
        seeds = self.users
        for i, user in enumerate(seeds):
            rally.sign_up_for_round(round_id, user, self.conn)
            self.conn.execute(
                "UPDATE ratings SET rating = ? WHERE sport = 'squash' AND user_id = ?", (1800 - 50 * i, user["id"])
            )
        rally.draw_round_now(round_id, self.admin, self.conn)

        def play(pairing, winner, loser):
            match = rally.create_match(
                rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), winner, self.conn
            )
            rally.confirm_match(match.id, loser, self.conn)

        def stage(round_out, number):
            return [(p.player_a_id, p.player_b_id, p.status) for p in round_out.pairings if p.stage == number]

        ids = [u["id"] for u in seeds]
        # Five players in a bracket of eight: seeds 1-3 get byes, seed 4 plays seed 5.
        drawn = self.get_round(round_id)
        self.assertEqual((drawn.status, drawn.stage), ("playing", 1))
        self.assertEqual(stage(drawn, 1), [
            (ids[0], None, "bye"), (ids[3], ids[4], "open"), (ids[1], None, "bye"), (ids[2], None, "bye"),
        ])

        # Once the only real match is played the stage is settled and the semifinals appear.
        play(drawn.pairings[1], seeds[3], seeds[4])
        semis = self.get_round(round_id)
        self.assertEqual(semis.stage, 2)
        self.assertEqual(stage(semis, 2), [(ids[0], ids[3], "open"), (ids[1], ids[2], "open")])

        # One semifinal is played, the other never is: at the stage deadline both of its
        # players are out, so the lone finalist gets a bye in the final and the round finishes.
        unplayed_semi, played_semi = [p for p in semis.pairings if p.stage == 2]
        play(played_semi, seeds[1], seeds[2])
        self.assertEqual(self.get_round(round_id).stage, 2)     # still waiting on the other semifinal
        self.conn.execute(
            "UPDATE rounds SET stage_deadline = ? WHERE id = ?",
            (rally.iso(rally.now_utc() - timedelta(minutes=1)), round_id),
        )
        finished = self.get_round(round_id)
        self.assertEqual(finished.status, "finished")
        self.assertEqual(stage(finished, 3), [(ids[1], None, "bye")])
        self.assertEqual(stage(finished, 2)[0], (ids[0], ids[3], "unplayed"))
        with self.assertRaises(HTTPException) as too_late:
            rally.create_match(
                rally.MatchCreateRequest(pairing_id=unplayed_semi.id, sets=won_3_0()), seeds[0], self.conn
            )
        self.assertEqual(too_late.exception.status_code, 409)

    def test_joining_by_invite_code_and_the_admin_handling_accounts(self):
        code = rally.renew_invite_code(self.admin, self.conn).invite_code
        self.assertIsNone(rally.get_my_venue(self.users[1], self.conn).invite_code)   # players never see it
        join = lambda invite: rally.register(
            rally.RegisterRequest(invite_code=invite, name="New", email="new@example.com", password="first-password"),
            self.conn,
        )
        with self.assertRaises(HTTPException) as wrong_code:
            join("NOPE")
        self.assertEqual(wrong_code.exception.status_code, 404)
        new = join(f" {code.lower()} ").user      # mail is off in tests: signed in at once, nothing to confirm
        self.assertEqual(new.venue_id, self.admin["venue_id"])
        login = lambda password: rally.login(rally.LoginRequest(email="new@example.com", password=password), self.conn)
        token = login("first-password").token

        # The admin hands out a new password; the old one and the old session stop working.
        with self.assertRaises(HTTPException) as players_cannot:
            rally.set_temporary_password(new.id, self.users[1], self.conn)
        self.assertEqual(players_cannot.exception.status_code, 403)
        temporary = rally.set_temporary_password(new.id, self.admin, self.conn)["password"]
        with self.assertRaises(HTTPException):
            rally.current_user(f"Bearer {token}", self.conn)
        with self.assertRaises(HTTPException):
            login("first-password")
        token = login(temporary).token
        member = rally.current_user(f"Bearer {token}", self.conn)
        rally.change_password(
            rally.PasswordChangeRequest(current_password=temporary, new_password="my-own-password"),
            f"Bearer {token}", member, self.conn,
        )
        self.assertTrue(login("my-own-password").token)

        # Removed: out of the table and the open signup, and no way back in.
        round_id = self.open_round().id
        rally.sign_up_for_round(round_id, member, self.conn)
        self.assertEqual([p.name for p in self.get_round(round_id).signups], ["New"])
        rally.remove_member(new.id, self.admin, self.conn)
        self.assertEqual(self.get_round(round_id).signup_count, 0)
        self.assertNotIn(new.id, [row.user_id for row in rally.get_standings("squash", self.admin, self.conn)])
        with self.assertRaises(HTTPException) as removed:
            login("my-own-password")
        self.assertEqual(removed.exception.status_code, 401)

        # Too many wrong passwords lock that e-mail for a while, even for the right one.
        rally._login_failures.clear()
        for _ in range(rally.LOGIN_MAX_FAILURES):
            with self.assertRaises(HTTPException):
                rally.login(rally.LoginRequest(email="player1@example.com", password="guess"), self.conn)
        with self.assertRaises(HTTPException) as locked:
            rally.login(rally.LoginRequest(email="player1@example.com", password="guess"), self.conn)
        self.assertEqual(locked.exception.status_code, 429)
        rally._login_failures.clear()

    def test_a_player_corrects_exports_and_deletes_their_own_data(self):
        code = rally.renew_invite_code(self.admin, self.conn).invite_code
        join = lambda: rally.register(
            rally.RegisterRequest(invite_code=code, name="Nwe Player", email="new@example.com", password="first-password", phone="123"),
            self.conn,
        )
        me = lambda: self.conn.execute("SELECT * FROM users WHERE id = ?", (new_id,)).fetchone()
        new_id = join().user.id

        # Correcting: only what is sent changes, and an empty phone removes the number.
        rally.update_profile(rally.ProfileUpdateRequest(name="New Player", phone=" "), me(), self.conn)
        self.assertEqual((me()["name"], me()["phone"], me()["lang"]), ("New Player", None, "cs"))

        # Switching the league's e-mails off stops the news, not the password link.
        sent = self.catch_mail()
        rally.update_profile(rally.ProfileUpdateRequest(notify=False), me(), self.conn)
        rally.mail_users(self.conn, [new_id, self.users[1]["id"]], "round_open", n=1, sport="squash",
                         signup_day=rally.iso(rally.now_utc()), play_day=rally.iso(rally.now_utc()))
        self.assertEqual([to for to, _, _ in sent.pop()], ["player1@example.com"])
        rally.send_link(self.conn, me(), "reset")
        self.assertEqual([to for to, _, _ in sent.pop()], ["new@example.com"])

        # The export holds the account and the matches, with the opponent's name only.
        round_id = self.open_round().id
        for user in (me(), self.users[1]):
            rally.sign_up_for_round(round_id, user, self.conn)
        pairing = rally.draw_round_now(round_id, self.admin, self.conn).pairings[0]
        match = rally.create_match(
            rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), me(), self.conn)
        rally.confirm_match(match.id, self.users[1], self.conn)
        export = rally.export_my_data(me(), self.conn)
        self.assertEqual(export["account"]["email"], "new@example.com")
        self.assertEqual([(m["opponent"], m["won"], m["sets"][0]) for m in export["matches"]], [("Player 1", True, [11, 5])])
        self.assertNotIn("player1@example.com", json.dumps(export))
        self.assertNotIn("password", json.dumps(export))

        # Deleting needs the password; the club's admin can't do it in the app.
        delete = lambda user, password: rally.delete_my_account(rally.PasswordRequest(current_password=password), user, self.conn)
        with self.assertRaises(HTTPException) as wrong:
            delete(me(), "guess")
        self.assertEqual(wrong.exception.status_code, 403)
        self.conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (rally.hash_password("admin-password"), self.admin["id"]))
        admin = self.conn.execute("SELECT * FROM users WHERE id = ?", (self.admin["id"],)).fetchone()
        with self.assertRaises(HTTPException) as admins_cannot:
            delete(admin, "admin-password")
        self.assertEqual(admins_cannot.exception.status_code, 409)

        # Deleted: nothing identifying is left, the opponent keeps the result, the address is free again.
        token = rally.login(rally.LoginRequest(email="new@example.com", password="first-password"), self.conn).token
        delete(me(), "first-password")
        gone = dict(me())
        self.assertEqual((gone["name"], gone["phone"], gone["password_hash"]), ("Bývalý hráč", None, None))
        self.assertNotIn("new@example.com", json.dumps(gone))
        with self.assertRaises(HTTPException):
            rally.current_user(f"Bearer {token}", self.conn)
        theirs = rally.export_my_data(self.users[1], self.conn)["matches"]
        self.assertEqual([(m["opponent"], m["won"]) for m in theirs], [("Bývalý hráč", False)])
        self.assertTrue(join().verify_email)      # mail is on by now: a new account, waiting to be confirmed

        # An account whose e-mail is never confirmed is thrown away after a week.
        unconfirmed = self.conn.execute(
            "INSERT INTO users (name, email, venue_id, created_at) VALUES ('Typo', 'typo@example.com', ?, ?)",
            (self.admin["venue_id"], rally.iso(rally.now_utc() - timedelta(days=rally.UNVERIFIED_KEEP_DAYS + 1))),
        ).lastrowid
        rally.ensure_ratings_rows(self.conn, unconfirmed)
        rally.sweep_expired(self.conn)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM users WHERE id = ?", (unconfirmed,)).fetchone())
        self.assertTrue(self.conn.execute("SELECT 1 FROM users WHERE email = 'new@example.com'").fetchone())   # still has time

    def test_what_protects_accounts_and_the_server(self):
        self.conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                          (rally.hash_password("the-password"), self.users[1]["id"]))
        login = lambda: rally.login(rally.LoginRequest(email="player1@example.com", password="the-password"), self.conn)

        # The database never holds a token somebody could sign in with, only its hash.
        token = login().token
        stored = [r["token"] for r in self.conn.execute("SELECT token FROM sessions")]
        self.assertEqual(stored, [rally.token_hash(token)])
        self.assertEqual(rally.current_user(f"Bearer {token}", self.conn)["id"], self.users[1]["id"])
        with self.assertRaises(HTTPException):          # the stored value itself is not a way in
            rally.current_user(f"Bearer {stored[0]}", self.conn)
        # A session from before hashing keeps working after the migration.
        self.conn.execute("INSERT INTO sessions (user_id, token, created_at, expires_at) VALUES (?, ?, ?, ?)",
                          (self.users[2]["id"], "x" * 43, rally.iso(rally.now_utc()), rally.iso(rally.now_utc() + timedelta(days=1))))
        self.conn.commit()
        rally.init_db()
        self.assertEqual(rally.current_user("Bearer " + "x" * 43, self.conn)["id"], self.users[2]["id"])
        rally.logout(f"Bearer {token}", self.conn)
        with self.assertRaises(HTTPException):
            rally.current_user(f"Bearer {token}", self.conn)

        # A password hashed with fewer rounds is re-hashed the next time its owner signs in.
        old = "pbkdf2_sha256$1000$00$" + rally.hashlib.pbkdf2_hmac("sha256", b"the-password", b"\x00", 1000).hex()
        self.conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (old, self.users[1]["id"]))
        self.assertTrue(login().token)
        new = self.conn.execute("SELECT password_hash FROM users WHERE id = ?", (self.users[1]["id"],)).fetchone()[0]
        self.assertTrue(new.startswith(f"pbkdf2_sha256${rally.PBKDF2_ITERATIONS}$"))
        self.assertTrue(login().token)

        # One address gets a limited number of calls to the sign-in endpoints.
        from types import SimpleNamespace
        caller = lambda forwarded="": SimpleNamespace(headers={"x-forwarded-for": forwarded}, client=SimpleNamespace(host="10.0.0.9"))
        rally._auth_calls.clear()
        for _ in range(rally.AUTH_MAX_PER_ADDRESS):
            rally.auth_limit(caller())
        with self.assertRaises(HTTPException) as too_many:
            rally.auth_limit(caller())
        self.assertEqual(too_many.exception.status_code, 429)
        rally._auth_calls.clear()
        # Behind a proxy the address is the entry our proxy added, not what the caller typed first.
        self.assertEqual(rally.client_address(caller("1.1.1.1, 203.0.113.7")), "10.0.0.9")
        self.addCleanup(setattr, rally, "PROXY_HOPS", rally.PROXY_HOPS)
        rally.PROXY_HOPS = 1
        self.assertEqual(rally.client_address(caller("1.1.1.1, 203.0.113.7")), "203.0.113.7")
        self.assertEqual(rally.client_address(caller()), "10.0.0.9")

        # A name can't smuggle a line break into an e-mail subject.
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            rally.ProfileUpdateRequest(name="Eve\nBcc: everyone@example.com")

        # Another club's match looks like no match at all.
        round_id = self.open_round().id
        for user in self.users[1:3]:
            rally.sign_up_for_round(round_id, user, self.conn)
        pairing = rally.draw_round_now(round_id, self.admin, self.conn).pairings[0]
        match = rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), self.users[1], self.conn)
        elsewhere = self.conn.execute("INSERT INTO venues (name, slug, enabled_sports, created_at) VALUES ('Other', 'other', '[]', ?)",
                                      (rally.iso(rally.now_utc()),)).lastrowid
        stranger = self.conn.execute("INSERT INTO users (name, email, venue_id, created_at) VALUES ('S', 's@example.com', ?, ?)",
                                     (elsewhere, rally.iso(rally.now_utc()))).lastrowid
        stranger = self.conn.execute("SELECT * FROM users WHERE id = ?", (stranger,)).fetchone()
        with self.assertRaises(HTTPException) as hidden:
            rally.confirm_match(match.id, stranger, self.conn)
        self.assertEqual(hidden.exception.status_code, 404)

    def test_admin_moves_deadlines_voids_a_result_and_players_get_mail(self):
        sent = self.catch_mail()

        round_id = self.open_round().id
        self.assertEqual(len(sent[-1]), 5)                          # everybody hears a round has opened
        for user in self.users[:3]:
            rally.sign_up_for_round(round_id, user, self.conn)
        rally.remove_signup(round_id, self.users[2]["id"], self.admin, self.conn)
        later = rally.iso(rally.now_utc() + timedelta(days=20))
        with self.assertRaises(HTTPException) as before_signup_closes:
            rally.move_round_deadlines(
                round_id, rally.RoundUpdateRequest(play_deadline=rally.iso(rally.now_utc() + timedelta(hours=1))),
                self.admin, self.conn,
            )
        self.assertEqual(before_signup_closes.exception.status_code, 400)
        moved = rally.move_round_deadlines(round_id, rally.RoundUpdateRequest(play_deadline=later), self.admin, self.conn)
        self.assertEqual(moved.play_deadline, later)

        rally.draw_round_now(round_id, self.admin, self.conn)
        self.assertEqual(sorted(to for to, _, _ in sent[-1]), ["player0@example.com", "player1@example.com"])   # only the two drawn
        pairing = self.get_round(round_id).pairings[0]
        by_id = {u["id"]: u for u in self.users}
        reporter, responder = by_id[pairing.player_a_id], by_id[pairing.player_b_id]
        match = rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), reporter, self.conn)
        self.assertEqual([to for to, _, _ in sent[-1]], [responder["email"]])
        rally.confirm_match(match.id, responder, self.conn)
        self.assertNotEqual(rally.get_rating(self.conn, reporter["id"], "squash"), rally.DEFAULT_RATING)

        # The admin takes the confirmed result back: ratings as before, the pairing open again.
        voided = rally.void_match(match.id, self.admin, self.conn)
        self.assertEqual((voided.status, voided.void_reason), ("voided", "admin"))
        for player in (reporter, responder):
            self.assertEqual(rally.get_rating(self.conn, player["id"], "squash"), rally.DEFAULT_RATING)
        self.assertEqual(rally.get_standings("squash", self.admin, self.conn)[0].played, 0)
        self.assertEqual(self.get_round(round_id).pairings[0].status, "open")
        rally.create_match(rally.MatchCreateRequest(pairing_id=pairing.id, sets=won_3_0()), responder, self.conn)

    def test_confirming_an_email_and_resetting_a_password_by_mail(self):
        sent = self.catch_mail()
        link_token = lambda: sent[-1][0][2].split("token=")[1].split()[0]
        code = rally.renew_invite_code(self.admin, self.conn).invite_code
        login = lambda password: rally.login(rally.LoginRequest(email="new@example.com", password=password), self.conn)

        # With mail on, a new account gets no session until the link from the e-mail is opened.
        joined = rally.register(
            rally.RegisterRequest(invite_code=code, name="New Player", email="new@example.com", password="first-password", lang="en"),
            self.conn,
        )
        self.assertEqual((joined.verify_email, joined.token), (True, None))
        recipient, subject, body = sent[-1][0]
        self.assertEqual((recipient, subject), ("new@example.com", "Rally: confirm your e-mail"))   # in their language
        self.assertIn("https://rally.test/auth/verify?token=", body)
        first_link = link_token()
        self.assertTrue(login("first-password").verify_email)       # right password, still no session; the link goes out again
        verified = rally.verify_email(rally.TokenRequest(token=first_link), self.conn)
        self.assertTrue(verified.token and verified.user.email_verified)
        with self.assertRaises(HTTPException) as spent:              # confirming used up the second link too
            rally.verify_email(rally.TokenRequest(token=link_token()), self.conn)
        self.assertEqual(spent.exception.status_code, 400)
        self.assertTrue(login("first-password").token)

        # Forgot password: the link sets a new one once, and every old session is gone.
        rally.forgot_password(rally.EmailRequest(email="new@example.com"), self.conn)
        self.assertEqual(sent[-1][0][1], "Rally: new password")
        mails = len(sent)
        rally.forgot_password(rally.EmailRequest(email="new@example.com"), self.conn)      # asked again too soon
        rally.forgot_password(rally.EmailRequest(email="nobody@example.com"), self.conn)   # unknown: same silence
        self.assertEqual(len(sent), mails)
        token = link_token()
        reset = rally.reset_password(rally.PasswordResetRequest(token=token, new_password="second-password"), self.conn)
        self.assertTrue(reset.token)
        with self.assertRaises(HTTPException):
            rally.current_user(f"Bearer {verified.token}", self.conn)
        with self.assertRaises(HTTPException) as used:
            rally.reset_password(rally.PasswordResetRequest(token=token, new_password="third-password"), self.conn)
        self.assertEqual(used.exception.status_code, 400)
        self.assertTrue(login("second-password").token)

        # The language of the mails follows the language the player uses the app in.
        member = rally.current_user(f"Bearer {reset.token}", self.conn)
        rally.update_profile(rally.ProfileUpdateRequest(lang="cs"), member, self.conn)
        self.open_round()
        subjects = {to: subject for to, subject, _ in sent[-1]}
        self.assertEqual(subjects["new@example.com"], "Rally: kolo 1 nabírá hráče")


if __name__ == "__main__":
    unittest.main()
