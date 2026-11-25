import os
import re
import sqlite3
import requests
from datetime import datetime
from sportmonks_fetcher import SportmonksDataFetcher
from advanced_markets import AdvancedQuantMarketEngine
from wallstreet_quant import WallStreetSportsQuant
from odds_comparator import LiveBookieComparator
from elite_physics_quant import ElitePhysicsAndStealthEngine
from quantum_edge_engine import QuantumEdgeEngine
from visual_card_generator import QuantVisualCardGenerator
from ai_agents import AIAgentPipeline
from live_quant_engine import AdaptiveLiveQuantEngine
from daily_auditor import DailyQuantAuditor
from web_dashboard_exporter import export_dashboard_json
from self_learning_engine import SelfLearningQuantEngine
from clv_tracker import ClosingLineValueTracker

def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

SPORTMONKS_KEY = clean_secret("SPORTMONKS_KEY")
ODDS_API_KEY = clean_secret("ODDS_API_KEY")
GEMINI_KEY = clean_secret("GEMINI_KEY")
TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")

class UltimateWallStreetFootballAI:
    def __init__(self):
        self.scraper = SportmonksDataFetcher(SPORTMONKS_KEY)
        self.odds_comp = LiveBookieComparator(ODDS_API_KEY)
        self.markets_engine = AdvancedQuantMarketEngine()
        self.ws_quant = WallStreetSportsQuant(simulations=10000)
        self.physics = ElitePhysicsAndStealthEngine()
        self.quantum = QuantumEdgeEngine(kelly_fraction=0.25)
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.ai = AIAgentPipeline(GEMINI_KEY)
        self.init_db()

    def init_db(self):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)")
        conn.commit()
        conn.close()

    def is_sent(self, match_id):
        conn = sqlite3.connect("sent_matches.db")
        res = conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (match_id,)).fetchone()
        conn.close()
        return res is not None

    def mark_sent(self, match_id):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("INSERT OR IGNORE INTO sent VALUES (?, ?)", (match_id, datetime.now().isoformat()))
        conn.commit()
        conn.close()

    def send_concise_visual_card(self, kickoff_time, opp):
        top_m = opp["top_market"]
        sec_m = opp.get("second_market")
        backup_line = f"\n🥈 البديل: {sec_m['market_ar']} (احتمال {sec_m['posterior_prob']}%)" if sec_m else ""

        short_caption = (
            f"🏛️ النخبة الكمي | 🏆 {opp['league']} ({kickoff_time})\n"
            f"⚽ {opp['home']} 🆚 {opp['away']}\n"
            f"🎯 الأقوى: {top_m['market_ar']} | ثقة: {top_m['posterior_prob']}% | أودز >= {top_m['min_odds']}"
            f"{backup_line}"
        )

        self.card_gen.create_and_send_card({
            "league": opp["league"],
            "kickoff": kickoff_time,
            "home": opp["home"],
            "away": opp["away"],
            "top_market": top_m
        }, short_caption)

    def run(self):
        print("Starting Quant Scan...")
        fixtures = self.scraper.get_upcoming_fixtures(min_minutes=5, max_minutes=1440)
        print(f"Fixtures fetched: {len(fixtures)}")

        qualified_opps = []

        for f in fixtures:
            try:
                if self.is_sent(f["id"]):
                    continue

                home_stats = self.scraper.get_team_metrics(f["home_id"], f.get("home_prob", 0.42))
                away_stats = self.scraper.get_team_metrics(f["away_id"], f.get("away_prob", 0.36))

                phys = self.physics.calculate_fatigue_and_markov_boost(
                    home_stats["hours_rest"], away_stats["hours_rest"]
                )

                mc_sim = self.ws_quant.monte_carlo_correlated_match(
                    home_stats["xg"], away_stats["xg"], correlation_factor=0.15
                )

                exp_corners = home_stats.get("corners", 5.0) + away_stats.get("corners", 4.5)
                exp_cards = (home_stats.get("cards", 2.0) + away_stats.get("cards", 2.0)) * phys.get("cards_boost", 1.0)

                strong_markets = self.markets_engine.analyze_fixture_markets(
                    home_stats.get("xg", 1.35),
                    away_stats.get("xg", 1.15),
                    exp_corners,
                    exp_cards
                )

                if not strong_markets:
                    self.mark_sent(f["id"])
                    continue

                live_odds, bookie_info = self.odds_comp.get_live_bookie_odds(f["home_name"], f["away_name"], 2.5)
                qualified_list = []

                for mkt in strong_markets:
                    eval_odds = live_odds if (live_odds and live_odds >= 1.50) else mkt["min_odds"]
                    posterior_prob = self.quantum.bayesian_posterior_probability(mkt["posterior_prob"] / 100.0, live_odds)
                    alpha_score = self.quantum.compute_alpha_score(posterior_prob, eval_odds, 0.45, 0.08)

                    qualified_list.append({
                        "market_ar": mkt["market_ar"],
                        "linebet_name": mkt["linebet_name"],
                        "cotesport_name": mkt["cotesport_name"],
                        "posterior_prob": posterior_prob,
                        "alpha_score": alpha_score,
                        "min_odds": mkt["min_odds"]
                    })

                qualified_list.sort(key=lambda x: (x["alpha_score"], x["posterior_prob"]), reverse=True)
                top_mkt = next(iter(qualified_list))

                if top_mkt["posterior_prob"] < 62.5 or top_mkt["alpha_score"] < 1.85:
                    self.mark_sent(f["id"])
                    continue

                news = self.ai.search_match_news(f["home_name"], f["away_name"], f["league"])
                payload = {
                    "home": f["home_name"],
                    "away": f["away_name"],
                    "league": f["league"],
                    "market": top_mkt["market_ar"],
                    "odds": top_mkt["min_odds"],
                    "ev": f"الاحتمال: {top_mkt['posterior_prob']}% | Alpha: {top_mkt['alpha_score']} | مونت كارلو: {mc_sim['prob_over_2_5']}%",
                    "stats_summary": f"أهداف: {home_stats['xg']+away_stats['xg']:.2f} | ركنيات: {exp_corners:.1f} | {phys['physics_note']}"
                }

                verdict = self.ai.analyze_and_verify(payload, news)
                if verdict.startswith("REJECTED"):
                    self.mark_sent(f["id"])
                    continue

                opp_entry = {
                    "id": f["id"],
                    "kickoff": f["kickoff"],
                    "league": f["league"],
                    "home": f["home_name"],
                    "away": f["away_name"],
                    "top_market": top_mkt,
                    "second_market": qualified_list if len(qualified_list) > 1 else None
                }
                qualified_opps.append(opp_entry)

                DailyQuantAuditor().log_pick(f["id"], f["home_name"], f["away_name"], f["league"], top_mkt["market_ar"], top_mkt["linebet_name"])
                SelfLearningQuantEngine().record_selection(
                    f["id"], f["home_name"], f["away_name"], f["league"],
                    top_mkt["market_ar"], top_mkt["linebet_name"],
                    top_mkt["posterior_prob"], top_mkt["min_odds"]
                )
                ClosingLineValueTracker().register_opening_odds(
                    f["id"], f"{f['home_name']} vs {f['away_name']}",
                    top_mkt["linebet_name"], top_mkt["min_odds"], f.get("starting_at_timestamp", 0)
                )

            except Exception as match_err:
                print(f"Error processing match {f.get('home_name')}: {match_err}")

        if qualified_opps:
            qualified_opps.sort(key=lambda x: x["top_market"]["alpha_score"], reverse=True)
            for opp in qualified_opps[:5]:
                self.send_concise_visual_card(opp["kickoff"], opp)
                self.mark_sent(opp["id"])
        else:
            print("No high-confidence opportunities in this cycle.")

if __name__ == "__main__":
    bot = UltimateWallStreetFootballAI()
    bot.run()
    live_bot = AdaptiveLiveQuantEngine()
    live_bot.run_live_scan()
    DailyQuantAuditor().run_audit_and_report()
    SelfLearningQuantEngine().sync_outcomes_and_learn()
    ClosingLineValueTracker().update_closing_lines()
    export_dashboard_json()
