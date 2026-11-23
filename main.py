import os
import re
import sqlite3
import requests
from datetime import datetime
from sportmonks_fetcher import SportmonksDataFetcher
from advanced_markets import AdvancedMarketsEngine
from wallstreet_quant import WallStreetSportsQuant
from odds_comparator import LiveBookieComparator
from elite_physics_quant import ElitePhysicsAndStealthEngine
from quantum_edge_engine import QuantumEdgeEngine
from ai_agents import AIAgentPipeline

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
        self.markets_engine = AdvancedMarketsEngine(safety_margin=1.05, min_target_odds=1.50)
        self.ws_quant = WallStreetSportsQuant(simulations=10000)
        self.physics = ElitePhysicsAndStealthEngine()
        self.quantum = QuantumEdgeEngine(kelly_fraction=0.25)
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

    def send_telegram_msg(self, text):
        base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
        url = base + TG_TOKEN + "/sendMessage"
        max_len = 3800
        for i in range(0, len(text), max_len):
            chunk = text[i:i + max_len]
            r = requests.post(url, json={"chat_id": TG_CHAT_ID, "text": chunk})
            print("Telegram Status:", r.status_code)

    def send_portfolio_batch_to_telegram(self, kickoff_time, batch_opportunities):
        if not batch_opportunities:
            return

        batch_opportunities.sort(key=lambda x: (x["alpha_score"], x["prob"]), reverse=True)

        msg = f"تقرير النخبة الكمي | دفعة {kickoff_time}\n"
        msg += f"عدد الفرص المؤهلة: {len(batch_opportunities)} (مرتبة حسب درجة التفوق Alpha)\n"
        msg += "==============================\n\n"

        for idx, opp in enumerate(batch_opportunities, 1):
            msg += f"{idx}. [{opp['league']}]\n"
            msg += f"{opp['home']} vs {opp['away']}\n"
            msg += f"السوق: {opp['market_ar']}\n"
            msg += f"درجة التفوق (Alpha Score): {opp['alpha_score']} | الاحتمال البايزي: {opp['prob']}%\n"
            msg += f"العبها إذا السعر >= {opp['min_odds']}\n"
            if opp.get("live_odds_info"):
                msg += f"السوق الحي: {opp['live_odds_info']}\n"
            msg += f"Linebet: {opp['linebet_name']} | Cote Sport: {opp['cotesport_name']}\n"
            msg += f"التحليل العميق:\n{opp['ai_note']}\n"
            msg += "------------------------------\n\n"

        self.send_telegram_msg(msg)

    def run(self):
        fixtures = self.scraper.get_upcoming_fixtures(min_minutes=5, max_minutes=1440)
        batches_by_kickoff = {}
        total_sent = 0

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

                combined_stats = {
                    "home_xg": home_stats["xg"],
                    "away_xg": away_stats["xg"],
                    "boost_1h": phys["1h_boost"],
                    "boost_2h": phys["2h_boost"],
                    "home_corners": home_stats["corners"],
                    "away_corners": away_stats["corners"],
                    "home_cards": home_stats["cards"] * phys["cards_boost"],
                    "away_cards": away_stats["cards"] * phys["cards_boost"],
                    "ref_cards": 4.5
                }

                strong_markets = self.markets_engine.analyze_all_markets(combined_stats)
                if not strong_markets:
                    self.mark_sent(f["id"])
                    continue

                best_candidate = None
                for mkt in strong_markets:
                    live_odds, bookie_info = self.odds_comp.get_live_bookie_odds(f["home_name"], f["away_name"], 2.5)
                    eval_odds = live_odds if (live_odds and live_odds >= 1.50) else mkt["min_odds"]
                    
                    posterior_prob = self.quantum.bayesian_posterior_probability(mkt["prob"], live_odds)
                    alpha_score = self.quantum.compute_alpha_score(posterior_prob, eval_odds, 0.45, 0.08)

                    if best_candidate is None or (alpha_score, posterior_prob) > (best_candidate["alpha_score"], best_candidate["posterior_prob"]):
                        best_candidate = {
                            "market": mkt,
                            "posterior_prob": posterior_prob,
                            "alpha_score": alpha_score,
                            "live_odds": live_odds,
                            "bookie_info": bookie_info
                        }

                best_market = best_candidate["market"]
                posterior_prob = best_candidate["posterior_prob"]
                alpha_score = best_candidate["alpha_score"]
                live_odds = best_candidate["live_odds"]
                bookie_info = best_candidate["bookie_info"]

                news = self.ai.search_match_news(f["home_name"], f["away_name"], f["league"])
                payload = {
                    "home": f["home_name"],
                    "away": f["away_name"],
                    "league": f["league"],
                    "market": best_market["market_ar"],
                    "odds": best_market["min_odds"],
                    "ev": f"الاحتمال البايزي: {posterior_prob}% | درجة Alpha: {alpha_score} | مونت كارلو Over 2.5: {mc_sim['prob_over_2_5']}%",
                    "stats_summary": (
                        f"أهداف متوقعة: {home_stats['xg']+away_stats['xg']:.2f} | "
                        f"ركنيات: {home_stats['corners']+away_stats['corners']:.1f} | "
                        f"بطاقات: {home_stats['cards']+away_stats['cards']:.1f}"
                    )
                }

                verdict = self.ai.analyze_and_verify(payload, news)
                if verdict.startswith("REJECTED"):
                    self.mark_sent(f["id"])
                    continue

                opportunity_entry = {
                    "id": f["id"],
                    "league": f["league"],
                    "home": f["home_name"],
                    "away": f["away_name"],
                    "market_ar": best_market["market_ar"],
                    "linebet_name": best_market["linebet_name"],
                    "cotesport_name": best_market["cotesport_name"],
                    "prob": posterior_prob,
                    "alpha_score": alpha_score,
                    "min_odds": best_market["min_odds"],
                    "live_odds_info": bookie_info if bookie_info else (f"{live_odds}" if live_odds else ""),
                    "ai_note": verdict
                }
                batches_by_kickoff.setdefault(f["kickoff"], []).append(opportunity_entry)
                total_sent += 1
            except Exception as match_err:
                print(f"Error processing match {f.get('home_name')}: {match_err}")
                continue

        for kickoff, opps in batches_by_kickoff.items():
            self.send_portfolio_batch_to_telegram(kickoff, opps)
            for o in opps:
                self.mark_sent(o["id"])

        if total_sent == 0:
            import requests as req
            r1 = req.get(f"https://the-odds-api.com{ODDS_API_KEY}", timeout=8)
            r2 = req.get(f"https://sportmonks.com{SPORTMONKS_KEY}", timeout=8)
            debug_msg = (
                f"تشخيص السحابة:\n"
                f"1. عدد المباريات: {len(fixtures)}\n"
                f"2. حالة Odds API: {r1.status_code} | {r1.text[:120]}\n"
                f"3. حالة Sportmonks: {r2.status_code} | {r2.text[:120]}"
            )
            self.send_telegram_msg(debug_msg)


if __name__ == "__main__":
    bot = UltimateWallStreetFootballAI()
    bot.run()
