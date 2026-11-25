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
        self.markets_engine = AdvancedMarketsEngine(safety_margin=1.05, min_target_odds=1.50)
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

    def send_telegram_msg(self, text):
        if not TG_TOKEN or not TG_CHAT_ID:
            print("Missing TG_TOKEN or TG_CHAT_ID")
            return
        base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
        url = base + TG_TOKEN + "/sendMessage"
        max_len = 3800
        for i in range(0, len(text), max_len):
            chunk = text[i:i + max_len]
            try:
                r = requests.post(url, json={"chat_id": TG_CHAT_ID, "text": chunk}, timeout=15)
                print(f"Telegram Status: {r.status_code}")
                if r.status_code != 200:
                    print(f"Telegram Error: {r.text}")
            except Exception as e:
                print(f"Telegram Connection Error: {e}")

    def _recommend_platform(self, market_obj, has_live_edge):
        lb = market_obj.get("linebet_name", "")
        if any(k in lb for k in ["Corners", "Cards", "1.0", "2.0", "3.0"]) or has_live_edge:
            return "Linebet (أسعار أعلى وتغطية شاملة للخطوط الآسيوية والركنيات والبطاقات)"
        return "Linebet أو Côté Sport (متوفر في كلا المنصتين بنفس الخط القياسي)"

    def send_portfolio_batch_to_telegram(self, kickoff_time, batch_opportunities):
        if not batch_opportunities:
            return

        batch_opportunities.sort(key=lambda x: (x["top_alpha"], x["top_prob"]), reverse=True)

        msg = f"🏛️ تقرير النخبة الكمي | دفعة {kickoff_time}\n"
        msg += f"📊 إجمالي المباريات المؤهلة: {len(batch_opportunities)}\n"
        msg += "━━━━━━━━━━━━━━━━━━━━\n\n"

        for idx, opp in enumerate(batch_opportunities, 1):
            msg += f"🔹 الفرصة #{idx} | 🏆 {opp['league']}\n"
            msg += f"⚽ {opp['home']}  🆚  {opp['away']}\n"
            msg += f"⏰ التوقيت: {kickoff_time}\n"
            msg += "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n"

            for m_idx, m in enumerate(opp["qualified_markets"], 1):
                msg += f"🎯 السوق ({m_idx}): {m['market_ar']}\n"
                msg += f"📈 الاحتمال البايزي: {m['posterior_prob']}%  |  ⚡ درجة Alpha: {m['alpha_score']}\n"
                msg += f"💰 السعر المطلوب: العبها إذا السعر >= {m['min_odds']}\n"
                msg += f"📱 Linebet: {m['linebet_name']}\n"
                msg += f"🇲🇦 Côté Sport: {m['cotesport_name']}\n\n"

            if opp.get("live_odds_info"):
                msg += f"💹 حركة البورصة: {opp['live_odds_info']}\n"

            msg += "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n"
            msg += f"🧠 التحليل العميق:\n{opp['ai_note']}\n"
            msg += "━━━━━━━━━━━━━━━━━━━━\n\n"

        top_opp = next(iter(batch_opportunities))
        top_m = next(iter(top_opp["qualified_markets"]))
        best_platform = self._recommend_platform(top_m, bool(top_opp.get("live_odds_info")))

        exec_summary = (
            f"📌 الخلاصة التنفيذية للدفعة:\n"
            f"⭐ أقوى فرصة: {top_opp['home']} 🆚 {top_opp['away']}\n"
            f"🎯 السوق الأقوى: {top_m['market_ar']} (احتمال {top_m['posterior_prob']}%)\n"
            f"🏦 المنصة المفضلة للتنفيذ: {best_platform}\n"
            f"⚠️ قاعدة الدخول: رهان فردي (Single) فقط إذا كان السعر >= {top_m['min_odds']}"
        )
        msg += exec_summary

        self.send_telegram_msg(msg)

        try:
            self.card_gen.create_and_send_card({
                "league": top_opp["league"],
                "kickoff": kickoff_time,
                "home": top_opp["home"],
                "away": top_opp["away"],
                "top_market": top_m
            }, exec_summary)
        except Exception as img_err:
            print("Card generation warning:", img_err)
    def run(self):
        print("Starting scan...")
        fixtures = self.scraper.get_upcoming_fixtures(min_minutes=5, max_minutes=1440)
        print(f"Fixtures fetched: {len(fixtures)}")

        batches_by_kickoff = {}
        total_qualified = 0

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
                    "home_xg": home_stats.get("xg", 1.35),
                    "away_xg": away_stats.get("xg", 1.15),
                    "boost_1h": phys.get("1h_boost", phys.get("first_half_boost", 1.0)),
                    "boost_2h": phys.get("2h_boost", phys.get("second_half_boost", 1.0)),
                    "home_corners": home_stats.get("corners", 5.0),
                    "away_corners": away_stats.get("corners", 4.5),
                    "home_cards": home_stats.get("cards", 2.0) * phys.get("cards_boost", 1.0),
                    "away_cards": away_stats.get("cards", 2.0) * phys.get("cards_boost", 1.0),
                    "ref_cards": 4.5
                }
                strong_markets = self.markets_engine.analyze_all_markets(combined_stats)
                if not strong_markets:
                    self.mark_sent(f["id"])
                    continue

                live_odds, bookie_info = self.odds_comp.get_live_bookie_odds(f["home_name"], f["away_name"], 2.5)
                qualified_list = []

                for mkt in strong_markets:
                    eval_odds = live_odds if (live_odds and live_odds >= 1.50) else mkt["min_odds"]
                    posterior_prob = self.quantum.bayesian_posterior_probability(mkt["prob"], live_odds)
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

                news = self.ai.search_match_news(f["home_name"], f["away_name"], f["league"])
                markets_summary = " + ".join([m["market_ar"] for m in qualified_list])
                payload = {
                    "home": f["home_name"],
                    "away": f["away_name"],
                    "league": f["league"],
                    "market": markets_summary,
                    "odds": top_mkt["min_odds"],
                    "ev": f"الاحتمال البايزي: {top_mkt['posterior_prob']}% | درجة Alpha: {top_mkt['alpha_score']} | مونت كارلو Over 2.5: {mc_sim['prob_over_2_5']}%",
                    "stats_summary": (
                        f"أهداف متوقعة: {home_stats['xg']+away_stats['xg']:.2f} | "
                        f"ركنيات: {home_stats['corners']+away_stats['corners']:.1f} | "
                        f"بطاقات: {home_stats['cards']+away_stats['cards']:.1f} | "
                        f"اللياقة: {phys['physics_note']}"
                    )
                }

                verdict = self.ai.analyze_and_verify(payload, news)
                if verdict.startswith("REJECTED"):
                    print(f"Rejected by AI: {f['home_name']} vs {f['away_name']}")
                    self.mark_sent(f["id"])
                    continue

                opportunity_entry = {
                    "id": f["id"],
                    "league": f["league"],
                    "home": f["home_name"],
                    "away": f["away_name"],
                    "qualified_markets": qualified_list,
                    "top_alpha": top_mkt["alpha_score"],
                    "top_prob": top_mkt["posterior_prob"],
                    "live_odds_info": bookie_info if bookie_info else (f"{live_odds}" if live_odds else ""),
                    "ai_note": verdict
                }
                batches_by_kickoff.setdefault(f["kickoff"], []).append(opportunity_entry)
                total_qualified += 1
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

        if batches_by_kickoff:
            print(f"Found {total_qualified} qualified matches. Sending to Telegram...")
            for kickoff_time, batch_opps in sorted(batches_by_kickoff.items()):
                self.send_portfolio_batch_to_telegram(kickoff_time, batch_opps)
                for opp in batch_opps:
                    self.mark_sent(opp["id"])
        else:
            print("No qualified matches found. Sending visual status card...")
            status_summary = (
                f"📌 تقرير مراقبة البورصة الرياضية\n"
                f"🔍 تم فحص {len(fixtures)} مباريات قادمة\n"
                f"📊 الفرص المؤهلة (أودز >= 1.50): 0\n"
                f"🛡️ التوصية: السوق لا يوفر قيمة رياضية حالياً، الانتظار هو القرار الأربح."
            )
            self.send_telegram_msg(status_summary)
            try:
                sample_match = fixtures[0] if len(fixtures) > 0 else {"league": "MARKET SCAN", "kickoff": datetime.now().strftime('%H:%M'), "home_name": "QUANT AI", "away_name": "FOOTBALL MARKET"}
                self.card_gen.create_and_send_card({
                    "league": sample_match.get("league", "مراقبة السوق"),
                    "kickoff": sample_match.get("kickoff", datetime.now().strftime('%H:%M')),
                    "home": sample_match.get("home_name", "النظام الكمي"),
                    "away": sample_match.get("away_name", "سوق المباريات"),
                    "top_market": {
                        "market_ar": "مراقبة السوق (لا توجد فرصة >= 1.50)",
                        "posterior_prob": 0,
                        "alpha_score": 0,
                        "min_odds": 1.50,
                        "linebet_name": "No Value Edge",
                        "cotesport_name": "Standby"
                    }
                }, status_summary)
            except Exception as img_err:
                print("Status card warning:", img_err)
if __name__ == "__main__":
        bot = UltimateWallStreetFootballAI()
        bot.run()
        live_bot = AdaptiveLiveQuantEngine()
        live_bot.run_live_scan()
        DailyQuantAuditor().run_audit_and_report()
        SelfLearningQuantEngine().sync_outcomes_and_learn()
        ClosingLineValueTracker().update_closing_lines()
        export_dashboard_json()




            
    
