import unittest
from daily_auditor import DailyQuantAuditor
from live_quant_engine import AdaptiveLiveQuantEngine
from tail_hunter_swarm import TailHunterSwarmEngine
from ai_agents import MultiAgentQuantCouncil


class TestFootballQuantSystem(unittest.TestCase):
    def setUp(self):
        self.auditor = DailyQuantAuditor()
        self.live_engine = AdaptiveLiveQuantEngine()
        self.swarm_engine = TailHunterSwarmEngine()

    def test_asian_over_2_0_settlement(self):
        # 2 goals = PUSH, 3 goals = WON, 1 goal = LOST
        res_2 = {"state": "post", "goals": 2}
        res_3 = {"state": "post", "goals": 3}
        res_1 = {"state": "post", "goals": 1}
        self.assertEqual(self.auditor._evaluate("Asian Total Over 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Total Over 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Asian Total Over 2.0", res_3), "WON")
        self.assertEqual(self.auditor._evaluate("Asian Total Over 2.0", res_1), "LOST")

    def test_asian_under_2_0_settlement(self):
        # 2 goals = PUSH, 1 goal = WON, 3 goals = LOST
        res_2 = {"state": "post", "goals": 2}
        res_1 = {"state": "post", "goals": 1}
        res_3 = {"state": "post", "goals": 3}
        self.assertEqual(self.auditor._evaluate("Asian Total Under 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Total Under 2.0", res_2), "PUSH")
        self.assertEqual(self.auditor._evaluate("Asian Total Under 2.0", res_1), "WON")
        self.assertEqual(self.auditor._evaluate("Asian Total Under 2.0", res_3), "LOST")

    def test_player_markets_settlement(self):
        # Player stats isolated from match total goals
        res_match = {
            "state": "post",
            "goals": 4,
            "players": {
                "mbappe": {"goals": 1, "sot": 3, "last": "mbappe"},
                "haaland": {"goals": 2, "sot": 2, "last": "haaland"},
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


if __name__ == "__main__":
    unittest.main()
