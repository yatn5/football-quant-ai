import unittest
from daily_auditor import DailyQuantAuditor
from live_quant_engine import AdaptiveLiveQuantEngine
from tail_hunter_swarm import TailHunterSwarmEngine
from ai_agents import MultiAgentQuantCouncil
from player_shots_engine import PlayerShotsQuantEngine
from pipeline_bridge import dispatch_raw_signal_to_advisor, flush_advisor_queue



class TestFootballQuantSystem(unittest.TestCase):
    def setUp(self):
        self.auditor = DailyQuantAuditor()
        self.live_engine = AdaptiveLiveQuantEngine()
        self.swarm_engine = TailHunterSwarmEngine()
        self.player_engine = PlayerShotsQuantEngine()

    def test_asian_over_2_0_settlement(self):
        res_2 = {"state": "post", "goals": 2}
        res_3 = {"state": "post", "goals": 3}
        res_1 = {"state": "post", "goals": 1}
        self.assertEqual(self.auditor._evaluate("Asian Total Over 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Total Over 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Asian Total Over 2.0", res_3), "WON")
        self.assertEqual(self.auditor._evaluate("Asian Total Over 2.0", res_1), "LOST")

    def test_asian_under_2_0_settlement(self):
        res_2 = {"state": "post", "goals": 2}
        res_1 = {"state": "post", "goals": 1}
        res_3 = {"state": "post", "goals": 3}
        self.assertEqual(self.auditor._evaluate("Asian Total Under 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Total Under 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Asian Total Under 2.0", res_1), "WON")
        self.assertEqual(self.auditor._evaluate("Asian Total Under 2.0", res_3), "LOST")

    def test_player_markets_settlement(self):
        res_match = {
            "state": "post",
            "goals": 4,
            "players": {
                "mbappe": {"goals": 1, "sot": 3, "cards": 0, "last": "mbappe"},
                "haaland": {"goals": 2, "sot": 2, "cards": 1, "last": "haaland"},
            },
        }
        self.assertEqual(
            self.auditor._evaluate("Player Goal: Mbappe", res_match, "Mbappe"), "WON"
        )
        self.assertEqual(
            self.auditor._evaluate("Player 2+ Goals: Mbappe", res_match, "Mbappe"),
            "LOST",
        )
        self.assertEqual(
            self.auditor._evaluate("Player 2+ Goals: Haaland", res_match, "Haaland"),
            "WON",
        )
        self.assertEqual(
            self.auditor._evaluate("Player 2+ Shots: Mbappe", res_match, "Mbappe"),
            "WON",
        )

    def test_player_card_duo_settlement(self):
        res_won = {
            "state": "post",
            "goals": 1,
            "players": {
                "vasquez": {"goals": 0, "sot": 0, "cards": 1, "last": "vasquez"},
                "frendrup": {"goals": 0, "sot": 0, "cards": 0, "last": "frendrup"},
            },
        }
        res_lost = {
            "state": "post",
            "goals": 1,
            "players": {
                "vasquez": {"goals": 0, "sot": 0, "cards": 0, "last": "vasquez"},
                "frendrup": {"goals": 0, "sot": 0, "cards": 0, "last": "frendrup"},
            },
        }
        self.assertEqual(
            self.auditor._evaluate(
                "Player Card Duo: Vasquez & Frendrup", res_won, "Vasquez & Frendrup"
            ),
            "WON",
        )
        self.assertEqual(
            self.auditor._evaluate(
                "Player Card Duo: Vasquez & Frendrup", res_lost, "Vasquez & Frendrup"
            ),
            "LOST",
        )

    def test_diverse_tickets_builder(self):
        pool = [
            {"pick_id": "1", "team": "Arsenal", "prob": 85.0},
            {"pick_id": "2", "team": "Arsenal", "prob": 84.0},
            {"pick_id": "3", "team": "Chelsea", "prob": 82.0},
            {"pick_id": "4", "team": "Liverpool", "prob": 80.0},
        ]
        tickets = self.player_engine._build_diverse_tickets(
            pool, max_per_ticket=3, max_tickets=1
        )
        self.assertEqual(len(tickets), 1)
        self.assertEqual(len(tickets[0]), 3)
        teams = [x["team"] for x in tickets[0]]
        self.assertEqual(len(set(teams)), 3)

    def test_live_radar_no_fake_odds(self):
        stats = {
            "h_shots": 12,
            "a_shots": 8,
            "h_sot": 6,
            "a_sot": 4,
            "h_corners": 6,
            "a_corners": 4,
            "h_fouls": 8,
            "a_fouls": 7,
            "h_yellow": 1,
            "a_yellow": 1,
        }
        res = self.live_engine.compute_dynamic_live_probabilities(
            55, 1, 1, stats, hawkes_mult=1.25
        )
        if res.get("best_mkt_ar"):
            self.assertEqual(res.get("min_odds"), 0.0)
            self.assertIn("UNAVAILABLE", res.get("odds_status", ""))

    def test_swarm_no_hardcoded_ev(self):
        ok, stat_str = self.swarm_engine._pass_veto("Team A", "Team B", 0.25, 0.14)
        self.assertTrue(ok)
        self.assertEqual(stat_str, 25.0)

    def test_ai_council_fail_closed(self):
        council = MultiAgentQuantCouncil()
        council.client = None
        verdict = council.evaluate_match_council(
            {"home": "A", "away": "B", "league": "L"}, [{"market_ar": "Over 2.0"}]
        )
        self.assertFalse(verdict["approved"])
        self.assertEqual(verdict["status"], "UNVERIFIED")

    def test_pipeline_bridge_queue_safety(self):
        dispatch_raw_signal_to_advisor("", "UNIT_TEST")
        flush_advisor_queue()
        self.assertTrue(True)

    def test_live_attack_symmetry_boost(self):
        balanced_stats = {
            "h_shots": 10, "a_shots": 9,
            "h_sot": 5, "a_sot": 4,
            "h_corners": 5, "a_corners": 4,
            "h_fouls": 7, "a_fouls": 8,
            "h_yellow": 1, "a_yellow": 1,
        }
        res = self.live_engine.compute_dynamic_live_probabilities(
            52, 1, 1, balanced_stats, hawkes_mult=1.25
        )
        self.assertTrue(res.get("best_prob", 0) >= 70.0)


if __name__ == "__main__":
    unittest.main()

