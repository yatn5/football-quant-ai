import os
import re
import sqlite3
import requests
from datetime import datetime
from sportmonks_fetcher import SportmonksDataFetcher
from advanced_markets import AdvancedMarketsEngine
from wallstreet_quant import WallStreetSportsQuant
from odds_comparator import LiveBookieComparator
from ai_agents import AIAgentPipeline

def clean_secret(key_name):
    """ينظف المفتاح من أي حروف خفية (\u200f) أو أسطر جديدة تسللت من الكيبورد"""
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

SPORTMONKS_KEY = clean_secret("SPORTMONKS_KEY")
ODDS_API_KEY = clean_secret("ODDS_API_KEY")
GEMINI_KEY = clean_secret("GEMINI_KEY")
TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")

SESSION_BUDGET_MAD = 200.0

class UltimateWallStreetFootballAI:
    def __init__(self):
        self.scraper = SportmonksDataFetcher(SPORTMONKS_KEY)
        self.odds_comp = LiveBookieComparator(ODDS_API_KEY)
        self.markets_engine = AdvancedMarketsEngine(safety_margin=1.05, min_target_odds=1.50)
        self.ws_quant = WallStreetSportsQuant(simulations=10000)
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
        conn.execute("INSERT INTO sent VALUES (?, ?)", (match_id, datetime.now().isoformat()))
        conn.commit()
        conn.close()

        def send_telegram_msg(self, text):
        url = f"https://telegram.org{TG_TOKEN}/sendMessage"
        r = requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text, "parse_mode": "Markdown"})
        print("Telegram Status:", r.status_code)


    def send_portfolio_batch_to_telegram(self, kickoff_time, batch_opportunities):
        if not batch_opportunities:
            return

        optimized_opps = self.ws_quant.optimize_batch_portfolio(
            batch_opportunities, total_session_budget=SESSION_BUDGET_MAD
        )
        optimized_opps.sort(key=lambda x: x["allocated_mad"], reverse=True)

        msg = f"🏦 **تقرير المحفظة الكمية | دفعة {kickoff_time}**\n"
        msg += f"💼 **ميزانية الدفعة الموزعة:** `{SESSION_BUDGET_MAD} MAD` على `{len(optimized_opps)}` فرص\n"
        msg += "━━━━━━━━━━━━━━━━━━━━\n\n"

        for idx, opp in enumerate(optimized_opps, 1):
            msg += f"**{idx}️⃣ [{opp['league']}]**\n"
            msg += f"⚽ **{opp['home']} 🆚 {opp['away']}**\n"
            msg += f"🎯 **السوق:** {opp['market_ar']}\n"
            msg += f"📊 **الاحتمال:** `{opp['prob']}%` | **العبها إذا السعر ≥ `{opp['min_odds']}`**\n"
            if opp.get("live_odds_info"):
                msg += f"💹 **السوق الحي:** {opp['live_odds_info']}\n"
            msg += f"💵 **المبلغ المقترح (ماركويتز):** **`{opp['allocated_mad']} درهم`**\n"
            msg += f"📱 **Linebet:** `{opp['linebet_name']}` | 🇲🇦 **Côté Sport:** `{opp['cotesport_name']}`\n"
            msg += f"🧠 **التحقق:** {opp['ai_note']}\n\n"

        self.send_telegram_msg(msg)

    def run(self):
        print(f"[{datetime.now().strftime('%H:%M')}] بدء المسح الكمي ومقارنة الأسعار الحية...")
        fixtures = self.scraper.get_upcoming_fixtures(min_minutes=45, max_minutes=95)
        batches_by_kickoff = {}

        for f in fixtures:
            if self.is_sent(f["id"]):
                continue

            home_stats = self.scraper.get_team_metrics(f["home_id"])
            away_stats = self.scraper.get_team_metrics(f["away_id"])

            mc_sim = self.ws_quant.monte_carlo_correlated_match(
                home_stats["xg"], away_stats["xg"], correlation_factor=0.15
            )

            combined_stats = {
                "home_xg": home_stats["xg"],
                "away_xg": away_stats["xg"],
                "home_corners": home_stats["corners"],
                "away_corners": away_stats["corners"],
                "home_cards": home_stats["cards"],
                "away_cards": away_stats["cards"],
                "ref_cards": 4.5
            }

            strong_markets = self.markets_engine.analyze_all_markets(combined_stats)
            if not strong_markets:
                self.mark_sent(f["id"])
                continue

            best_market = max(strong_markets, key=lambda x: x["prob"])

            live_odds, bookie_name = self.odds_comp.get_live_bookie_odds(f["home_name"], f["away_name"], 2.5)
            live_info = ""
            if live_odds:
                ev_pct = round(((best_market["prob"] / 100.0) * live_odds - 1.0) * 100, 1)
                live_info = f"`{live_odds}` في {bookie_name} (قيمة متوقعة: `+{ev_pct}%`)" if ev_pct > 0 else f"`{live_odds}` في {bookie_name}"

            news = self.ai.search_match_news(f["home_name"], f["away_name"], f["league"])
            payload = {
                "home": f["home_name"],
                "away": f["away_name"],
                "league": f["league"],
                "market": best_market["market_ar"],
                "odds": best_market["min_odds"],
                "ev": f"مونت كارلو Over 2.5: {mc_sim['prob_over_2_5']}%",
                "stats_summary": f"ركنيات: {home_stats['corners']+away_stats['corners']:.1f} | بطاقات: {home_stats['cards']+away_stats['cards']:.1f}"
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
                "prob": best_market["prob"],
                "min_odds": best_market["min_odds"],
                "live_odds_info": live_info,
                "ai_note": verdict
            }
            batches_by_kickoff.setdefault(f["kickoff"], []).append(opportunity_entry)

        for kickoff, opps in batches_by_kickoff.items():
            self.send_portfolio_batch_to_telegram(kickoff, opps)
            for o in opps:
                self.mark_sent(o["id"])
            print(f"✅ تم إرسال محفظة الساعة {kickoff} ({len(opps)} فرص) بنجاح.")

if __name__ == "__main__":
    bot = UltimateWallStreetFootballAI()
    bot.run()
    bot.send_telegram_msg(f"✅ النظام يعمل ومتصل بنجاح! ({datetime.now().strftime('%H:%M')} UTC)")
