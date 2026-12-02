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
from ai_agents import MultiAgentQuantCouncil
from live_quant_engine import AdaptiveLiveQuantEngine
from daily_auditor import DailyQuantAuditor
from web_dashboard_exporter import export_dashboard_json
from self_learning_engine import SelfLearningQuantEngine
from clv_tracker import ClosingLineValueTracker
from player_shots_engine import PlayerShotsQuantEngine
from referee_engine import RefereeStrictnessEngine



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
        self.physics = ElitePhysicsAndStealthEngine(bankroll_mad=1000.0)
        self.quantum = QuantumEdgeEngine(kelly_fraction=0.25)
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.council = MultiAgentQuantCouncil()
        self.ref_engine = RefereeStrictnessEngine()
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

    def send_telegram_text(self, text):
        if not TG_TOKEN or not TG_CHAT_ID:
            return
        url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
        try:
            requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text}, timeout=15)
        except Exception as e:
            print("Telegram text warning:", e)

    def send_concise_visual_card(self, kickoff_time, opp):
        top_m = opp["top_market"]
        sec_m = opp.get("second_market")
        is_sniper = top_m.get("is_sniper", False)

        stake_mad, stake_pct = self.physics.calculate_stealth_mad_stake(
            top_m["posterior_prob"], top_m["min_odds"], is_sniper=is_sniper
        )

        header_tag = "💎 قناص أخطاء التسعير (3.00+)" if is_sniper else "🏛️ النخبة الكمي"
        backup_line = f"\n🥈 البديل: {sec_m['market_ar']} (احتمال {sec_m['posterior_prob']}%)" if sec_m else ""
        cote_line = f"\n🇲🇦 Côté Sport: {top_m['cotesport_name']}"
        if opp.get("cotesport_alert"):
            cote_line += f" ({opp['cotesport_alert']})"
        council_line = f"\n🧠 المجلس: {opp['council_verdict']}" if opp.get("council_verdict") else ""

        short_caption = (
            f"{header_tag} | 🏆 {opp['league']} ({kickoff_time})\n"
            f"⚽ {opp['home']} 🆚 {opp['away']}\n"
            f"🎯 الأقوى: {top_m['market_ar']} | ثقة: {top_m['posterior_prob']}% | أودز >= {top_m['min_odds']}\n"
            f"🛡️ التمويه البشري: {stake_mad} MAD ({stake_pct}%)"
            f"{cote_line}"
            f"{backup_line}"
            f"{council_line}"
        )

        self.card_gen.create_and_send_card({
            "league": opp["league"],
            "kickoff": kickoff_time,
            "home": opp["home"],
            "away": opp["away"],
            "top_market": top_m
        }, short_caption)

    def send_cotesport_combo_digest(self, opps):
        """يرسل تذكرة Côté Sport المجمعة لأقوى 3 اختيارات متوافقة في الدفعة"""
        standard_opps = [o for o in opps if not o["top_market"].get("is_sniper", False)]
        if len(standard_opps) < 2:
            return
        top3 = standard_opps[:3]
        lines = ["🇲🇦 تذكرة Côté Sport & Linebet الذكية (أعلى الاحتمالات المتوافقة):"]
        combined_odds = 1.0
        for idx, item in enumerate(top3, 1):
            m = item["top_market"]
            combined_odds *= m["min_odds"]
            lines.append(
                f"{idx}. {item['home']} vs {item['away']}\n"
                f"   • Côté Sport: {m['cotesport_name']} | Linebet: {m['linebet_name']} (ثقة {m['posterior_prob']}%)"
            )
        lines.append(f"📊 الأودز التجميعي التقديري: ~{round(combined_odds, 2)}")
        self.send_telegram_text("\n".join(lines))

    def run(self):
        print("Starting Quant Scan...")
        fixtures = self.scraper.get_upcoming_fixtures(min_minutes=5, max_minutes=1440)
        print(f"Fixtures fetched: {len(fixtures)}")

        qualified_opps = []

        for f in fixtures:
            try:
                if self.is_sent(f["id"]):
                    continue


                home_stats = self.scraper.get_team_metrics(f["home_id"], f.get("home_prob", 0.42), f["away_id"])
                away_stats = self.scraper.get_team_metrics(f["away_id"], f.get("away_prob", 0.36), f["home_id"])
                phys = self.physics.calculate_fatigue_and_markov_boost(
                    home_stats["hours_rest"], away_stats["hours_rest"]
                )

                mc_sim = self.ws_quant.monte_carlo_correlated_match(
                    home_stats["xg"], away_stats["xg"], correlation_factor=0.15
                )
                h_p = f.get("home_prob", 0.40)
                a_p = f.get("away_prob", 0.35)
                d_p = max(0.15, round(1.0 - h_p - a_p, 2))
                entropy_val = self.quantum.compute_shannon_entropy(h_p, d_p, a_p)
                if entropy_val > 1.54:
                    print(f"Entropy Veto ({entropy_val}) on {f['home_name']} vs {f['away_name']}")
                    continue


                exp_corners = home_stats.get("corners", 5.0) + away_stats.get("corners", 4.5)
                exp_cards = (home_stats.get("cards", 2.0) + away_stats.get("cards", 2.0)) * phys.get("cards_boost", 1.0)
                ref_info = self.ref_engine.get_match_referee_profile(f["id"])
                adj_exp_cards = round(exp_cards * ref_info["multiplier"], 2)


                strong_markets = self.markets_engine.analyze_fixture_markets(
                    home_stats.get("xg", 1.35),
                    away_stats.get("xg", 1.15),
                    exp_corners,
                    adj_exp_cards,
                )

                if not strong_markets:
                    continue

                live_odds, bookie_info = self.odds_comp.get_live_bookie_odds(f["home_name"], f["away_name"], 2.5)
                qualified_list = []

                for mkt in strong_markets:
                    is_sniper = mkt.get("is_sniper", False)
                    eval_odds = live_odds if (live_odds and live_odds >= mkt["min_odds"]) else mkt["min_odds"]
                    # تصحيح تمرير الاحتمال البايزي (0-100) مع سعر السوق المرجعي
                    posterior_prob = self.quantum.bayesian_posterior_probability(mkt["posterior_prob"], live_odds)
                    alpha_score = self.quantum.compute_alpha_score(posterior_prob, eval_odds, 0.45, 0.08)
                    kl_val = self.quantum.compute_kl_divergence(posterior_prob, eval_odds)
                    alpha_score = round(alpha_score * (1.0 + min(0.25, kl_val * 2.0)), 2)
                    if  eval_odds <= 1.50:
                         continue


                    qualified_list.append({
                        "market_ar": mkt["market_ar"],
                        "linebet_name": mkt["linebet_name"],
                        "cotesport_name": mkt["cotesport_name"],
                        "posterior_prob": posterior_prob,
                        "alpha_score": alpha_score,
                        "min_odds": eval_odds if (live_odds and live_odds > mkt["min_odds"]) else mkt["min_odds"],
                        "is_sniper": is_sniper
                    })

                qualified_list.sort(key=lambda x: (x["is_sniper"], -x["alpha_score"], -x["posterior_prob"]))
                top_mkt = next(iter(qualified_list))

                # فلترة الصفقات العادية مقابل صفقات القناص (3.00+)
                if not top_mkt.get("is_sniper", False):
                    if top_mkt["posterior_prob"] < 62.5 or top_mkt["alpha_score"] < 1.20:
                        continue
                else:
                    if top_mkt["posterior_prob"] < 38.0 or top_mkt["min_odds"] < 3.00:
                        continue

                # استشارة مجلس العملاء الثلاثة (الاستخبارات + السيولة و Côté Sport + المخاطر)
                council_res = self.council.evaluate_match_council(
                    {"home": f["home_name"], "away": f["away_name"], "league": f["league"]},
                    qualified_list,
                    bookie_note=bookie_info,
                    physics_note=phys.get("physics_note", ""),
                    weather_note=f"مونت كارلو +2.5: {mc_sim.get('prob_over_2_5', 55)}%"
                )

                if not council_res.get("approved", True):
                    print(f"Council Veto on {f['home_name']} vs {f['away_name']}: {council_res.get('veto_reason')}")
                    self.mark_sent(f["id"])
                    continue

                opp_entry = {
                    "id": f["id"],
                    "kickoff": f["kickoff"],
                    "league": f["league"],
                    "home": f["home_name"],
                    "away": f["away_name"],
                    "home_logo": f.get("home_logo", ""),
                    "away_logo": f.get("away_logo", ""),
                    "top_market": top_mkt,
                    "second_market": qualified_list[1] if len(qualified_list) > 1 else None,
                    "council_verdict": council_res.get("council_verdict", ""),
                    "cotesport_alert": council_res.get("cotesport_alert", "")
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
            conn_cap = sqlite3.connect("sent_matches.db")
            today_str = datetime.now().strftime("%Y-%m-%d")
            sent_today_row = conn_cap.execute(
              "SELECT COUNT(*) FROM historical_picks WHERE match_date = ?", (today_str,)
                           ).fetchone()
            already_sent = int(next(iter(sent_today_row), 0))
            remaining_slots = max(0, 10 - already_sent)
            conn_cap.close()
            if remaining_slots == 0:
                return
            top_batch = qualified_opps[:remaining_slots]

            lines = ["🏛️ النخبة الكمي | ملخص الدفعة الموحد (ما قبل البث):"]
            combo_items = []
            combo_odds = 1.0

            for idx, opp in enumerate(top_batch, 1):
                m = opp["top_market"]
                stake_mad, _ = self.physics.calculate_stealth_mad_stake(
                    m["posterior_prob"], m["min_odds"], is_sniper=m.get("is_sniper", False)
                )
                opp["stake_mad"] = stake_mad
                lines.append(
                    f"{idx}. {opp['home']} 🆚 {opp['away']} ({opp['kickoff'].replace('(المغرب)', '').strip()})\n"
                    f"   🎯 {m['market_ar']} | ثقة {m['posterior_prob']}% | أودز >={m['min_odds']} | 🛡️ {stake_mad} MAD"
                )
                if not m.get("is_sniper", False) and len(combo_items) < 3:
                    combo_items.append(f"{opp['home']} vs {opp['away']} ({m['cotesport_name']})")
                    combo_odds *= m["min_odds"]
                self.mark_sent(opp["id"])

            if len(combo_items) >= 2:
                lines.append(f"\n🇲🇦 تذكرة Côté Sport الذكية (~{round(combo_odds, 2)}): " + " + ".join(combo_items))

            unified_caption = "\n".join(lines)
            self.card_gen.create_and_send_batch_board(top_batch, unified_caption)
        else:
            print("No high-confidence opportunities in this cycle.")

import time
import traceback

def run_cycle():
    bot = UltimateWallStreetFootballAI()
    bot.run()
    live_bot = AdaptiveLiveQuantEngine()
    live_bot.run_live_scan()
    PlayerShotsQuantEngine().scan_confirmed_lineups()
    lag_alerts = bot.odds_comp.scan_price_lag_alerts(min_ev_pct=18.0)
    if lag_alerts:
        conn_lag = sqlite3.connect("sent_matches.db")
        for al in lag_alerts:
            if not conn_lag.execute("SELECT 1 FROM sent WHERE match_id = ?", (al["alert_id"],)).fetchone():
                msg = (
                    f"🚨 إنذار هبوط بورصة وتأخر أسعار (+{al['ev_pct']}% EV)\n"
                    f"🏆 {al['league']} | ⏰ {al['kickoff']} UTC\n"
                    f"⚽ {al['home']} 🆚 {al['away']}\n"
                    f"📉 سعر البورصة الحادة (Pinnacle/Betfair): {al['sharp_odds']}\n"
                    f"💰 السعر المتأخر المتاح ({al['bookie']}): {al['soft_odds']}\n"
                    f"🎰 Linebet: {al['mkt_en']} | 🇲🇦 Côté Sport: {al['mkt_cs']}\n"
                    f"⚡ ادخل فوراً قبل تعديل السعر!"
                )
                bot.send_telegram_text(msg)
                conn_lag.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (al["alert_id"],))
        conn_lag.commit()
        conn_lag.close()
    DailyQuantAuditor().run_audit_and_report()
    SelfLearningQuantEngine().sync_outcomes_and_learn()
    ClosingLineValueTracker().update_closing_lines()
    export_dashboard_json()
    bot.send_telegram_text("🟢 نبض النظام الكمي: السيرفر نشط والمسح الدوري للدوريات الكبرى والبث المباشر يعمل بنجاح.")
import time
import subprocess

if __name__ == "__main__":
    for cycle in range(1, 13):
        print(f"🔄 Starting Cycle {cycle}/12...")
        try:
            run_cycle()
            subprocess.run('git config user.name "QuantBot" && git config user.email "bot@github.com" && git add sent_matches.db dashboard_data.json && git commit -m "Auto update" && git push', shell=True)
        except Exception as e:
            print(f"Cycle error: {e}")
        
        # يتوقف فوراً لتوفير الدقائق إذا لم تكن هناك مباريات بين 12:00 و 23:30 UTC
        from datetime import datetime, timezone
        hr = datetime.now(timezone.utc).hour
        if hr < 12 or hr >= 23:
            print("💤 Outside peak match hours. Stopping early to save free minutes.")
            break
            
        if cycle < 12:
            print("⏳ Sleeping 15 minutes until next scan...")
            time.sleep(900)





