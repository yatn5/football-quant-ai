import os
import re
import time
import base64
import sqlite3
import subprocess
import requests
from datetime import datetime, timezone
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
from exotic_markets_engine import ExoticNicheMarketSniper
from linebet_scanner import LinebetDirectScanner
from correlation_shock_engine import CorrelationAndLineupShockEngine
from tail_hunter_swarm import TailHunterSwarmEngine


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
        self.exotic_engine = ExoticNicheMarketSniper()
        self.init_db()

    def init_db(self):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_sent_registry (
                day_str TEXT,
                match_key TEXT,
                source_type TEXT,
                PRIMARY KEY (day_str, match_key)
            )
        """)
        conn.commit()
        conn.close()

    def is_sent(self, match_id, home="", away=""):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pair_key = f"{home[:6].lower()}_{away[:6].lower()}"
        conn = sqlite3.connect("sent_matches.db")
        res1 = conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (str(match_id),)).fetchone()
        res2 = conn.execute(
            "SELECT 1 FROM daily_sent_registry WHERE day_str = ? AND match_key = ?",
            (today_str, pair_key)
        ).fetchone()
        conn.close()
        return (res1 is not None) or (res2 is not None)

    def mark_sent(self, match_id, home="", away="", source_type="PRE"):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pair_key = f"{home[:6].lower()}_{away[:6].lower()}"
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("INSERT OR IGNORE INTO sent VALUES (?, ?)", (str(match_id), datetime.now().isoformat()))
        if home and away:
            conn.execute(
                "INSERT OR IGNORE INTO daily_sent_registry (day_str, match_key, source_type) VALUES (?, ?, ?)",
                (today_str, pair_key, source_type)
            )
        conn.commit()
        conn.close()

    def send_telegram_text(self, text):
        if not TG_TOKEN or not TG_CHAT_ID:
            return
        url = base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3JnL2JvdA==").decode() + f"{TG_TOKEN}/sendMessage"
        try:
            requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text}, timeout=15)
        except Exception as e:
            print("Telegram text warning:", e)
    def run(self):
        print("Starting Elite Pre-Match Quant Scan (Target: Top 15 Diverse Picks)...")
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        conn_cap = sqlite3.connect("sent_matches.db")
        sent_pre_count = conn_cap.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'PRE'",
            (today_str,)
        ).fetchone()[0]
        conn_cap.close()

        remaining_slots = max(0, 15 - int(sent_pre_count))
        if remaining_slots == 0:
            print("Daily Pre-Match Cap (15/15) already reached.")
            return

        fixtures = self.scraper.get_upcoming_fixtures(min_minutes=10, max_minutes=1440)
        print(f"Pro Fixtures fetched: {len(fixtures)} | Remaining Pre-Match Slots: {remaining_slots}")

        qualified_opps = []
        swarm_pool = []

        for f in fixtures:
            try:
                if self.is_sent(f["id"], f["home_name"], f["away_name"]):
                    continue
                lg_low = str(f.get("league", "")).lower().strip()
                if lg_low in ("", "all", "regular season") or any(
                    k in lg_low for k in ("cup", "copa", "pokal", "trophy", "final stage", "playoff", "knockout")
                ):
                    continue
                home_stats = self.scraper.get_team_metrics(f["home_id"], f.get("home_prob", 0.42), f["away_id"])
                away_stats = self.scraper.get_team_metrics(f["away_id"], f.get("away_prob", 0.36), f["home_id"])

                weather = self.scraper.get_weather_friction_factors(f["league"])
                h_inj_m, a_inj_m, inj_note = self.scraper.get_key_absences_and_centrality(f.get("lg_code", "all"), f["raw_id"])

                adj_h_xg = round(home_stats["xg"] * weather["xg_mult"] * h_inj_m, 2)
                adj_a_xg = round(away_stats["xg"] * weather["xg_mult"] * a_inj_m, 2)

                phys = self.physics.calculate_fatigue_and_markov_boost(
                    home_stats["hours_rest"], away_stats["hours_rest"]
                )
                is_fatigued = (home_stats["hours_rest"] < 75 or away_stats["hours_rest"] < 75)

                hurst_val = self.quantum.compute_hurst_exponent([adj_h_xg, adj_a_xg, home_stats["xg"], away_stats["xg"]])
                if hurst_val == 0.50:
                    continue

                fft_peak, fft_mult = self.quantum.compute_fft_peak_window(adj_h_xg, adj_a_xg, is_fatigued)
                mc_sim = self.ws_quant.monte_carlo_correlated_match(adj_h_xg, adj_a_xg, correlation_factor=0.15)

                h_p = f.get("home_prob", 0.40)
                a_p = f.get("away_prob", 0.35)
                d_p = max(0.15, round(1.0 - h_p - a_p, 2))
                if self.quantum.compute_shannon_entropy(h_p, d_p, a_p) > 1.52:
                    continue

                exp_corners = round((home_stats.get("corners", 5.0) + away_stats.get("corners", 4.5)) * weather["cor_mult"], 2)
                exp_cards = (home_stats.get("cards", 2.0) + away_stats.get("cards", 2.0)) * phys.get("cards_boost", 1.0)
                ref_info = self.ref_engine.get_match_referee_profile(f["id"])
                adj_exp_cards = round(exp_cards * ref_info["multiplier"], 2)

                swarm_pool.append({
                    "ev_id": f["raw_id"],
                    "league": f["league"],
                    "kickoff": f["kickoff"],
                    "home_name": f["home_name"],
                    "away_name": f["away_name"],
                    "home_logo": f.get("home_logo", ""),
                    "away_logo": f.get("away_logo", ""),
                    "home_xg": adj_h_xg,
                    "away_xg": adj_a_xg,
                    "exp_corners": exp_corners,
                    "exp_cards": adj_exp_cards,
                    "is_derby": (ref_info["multiplier"] >= 1.18)
                })

                self.exotic_engine.evaluate_exotic_opportunity(
                    f, adj_h_xg + adj_a_xg, adj_exp_cards, ref_info["multiplier"], is_fatigued, weather
                )

                strong_markets = self.markets_engine.analyze_fixture_markets(
                    adj_h_xg, adj_a_xg, exp_corners, adj_exp_cards
                )
                if not strong_markets:
                    continue

                live_odds, bookie_info = self.odds_comp.get_live_bookie_odds(f["home_name"], f["away_name"], 2.5)
                qualified_list = []

                for mkt in strong_markets:
                    if mkt.get("is_sniper", False):
                        continue

                    low_lb = mkt["linebet_name"].lower()
                    if "corner" in low_lb:
                        m_cat = "CORNERS"
                    elif "card" in low_lb:
                        m_cat = "CARDS"
                    else:
                        m_cat = "GOALS"

                    if not self.quantum.check_exposure_guard(f["home_name"], f["away_name"], m_cat):
                        continue

                    eval_odds = live_odds if (live_odds and live_odds > 1.50 and m_cat == "GOALS") else mkt["min_odds"]
                    if eval_odds <= 1.50:
                        continue

                    posterior_prob = self.quantum.bayesian_posterior_probability(mkt["posterior_prob"], live_odds if m_cat == "GOALS" else None)
                    min_req_prob = 70.0 if m_cat == "GOALS" else 67.5
                    if posterior_prob < min_req_prob:
                        continue

                    alpha_score = self.quantum.compute_alpha_score(posterior_prob, eval_odds, 0.45, 0.08)
                    kl_val = self.quantum.compute_kl_divergence(posterior_prob, eval_odds)
                    alpha_score = round(alpha_score * (1.0 + min(0.25, kl_val * 2.0)) * fft_mult, 2)

                    if alpha_score < 1.15:
                        continue

                    qualified_list.append({
                        "cat": m_cat,
                        "market_ar": mkt["market_ar"],
                        "linebet_name": mkt["linebet_name"],
                        "cotesport_name": mkt["cotesport_name"],
                        "posterior_prob": posterior_prob,
                        "alpha_score": alpha_score,
                        "min_odds": round(eval_odds, 2),
                        "is_sniper": False
                    })

                if not qualified_list:
                    continue

                qualified_list.sort(key=lambda x: (-x["posterior_prob"], -x["alpha_score"]))
                top_mkt = qualified_list[0]

                extra_context = f"{weather['note']} | {inj_note} | ذروة {fft_peak}".strip(" |")
                council_res = self.council.evaluate_match_council(
                    {"home": f["home_name"], "away": f["away_name"], "league": f["league"]},
                    qualified_list,
                    bookie_note=bookie_info,
                    physics_note=f"{phys.get('physics_note', '')} ({extra_context})",
                    weather_note=f"مونت كارلو +2.5: {mc_sim.get('prob_over_2_5', 55)}%"
                )

                if not council_res.get("approved", True):
                    self.mark_sent(f["id"], f["home_name"], f["away_name"], "VETO")
                    continue

                qualified_opps.append({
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
                    "cotesport_alert": council_res.get("cotesport_alert", ""),
                    "starting_at_timestamp": f.get("starting_at_timestamp", 0)
                })

            except Exception as match_err:
                print(f"Error processing match {f.get('home_name')}: {match_err}")

        if swarm_pool:
            TailHunterSwarmEngine().scan_prematch_swarm(swarm_pool, self.card_gen)

        if qualified_opps:
            qualified_opps.sort(key=lambda x: (x["top_market"]["posterior_prob"], x["top_market"]["alpha_score"]), reverse=True)
            cat_caps = {"GOALS": 7, "CORNERS": 4, "CARDS": 4}
            cat_used = {"GOALS": 0, "CORNERS": 0, "CARDS": 0}
            top_batch = []
            for opp in qualified_opps:
                if len(top_batch) >= remaining_slots:
                    break
                c_type = opp["top_market"]["cat"]
                if cat_used.get(c_type, 0) < cat_caps.get(c_type, 4):
                    top_batch.append(opp)
                    cat_used[c_type] = cat_used.get(c_type, 0) + 1

            lines = [f"🏛️ النخبة الكمي | أقوى {len(top_batch)} صفقات متنوعة:"]
            combo_items = []
            combo_odds = 1.0

            for idx, opp in enumerate(top_batch, 1):
                m = opp["top_market"]
                _, barbell_mult = self.quantum.classify_barbell_tier(m["posterior_prob"], m["min_odds"])
                stake_mad, _ = self.physics.calculate_stealth_mad_stake(m["posterior_prob"], m["min_odds"], is_sniper=False)
                stake_mad = max(25.0, round(stake_mad * barbell_mult, 0))
                opp["stake_mad"] = stake_mad

                self.quantum.register_exposure(opp["home"], opp["away"], m["cat"])
                DailyQuantAuditor().log_pick(
                    opp["id"], opp["home"], opp["away"], opp["league"],
                    m["market_ar"], m["linebet_name"], opp["home_logo"], opp["away_logo"]
                )
                SelfLearningQuantEngine().record_selection(
                    opp["id"], opp["home"], opp["away"], opp["league"],
                    m["market_ar"], m["linebet_name"], m["posterior_prob"], m["min_odds"]
                )
                ClosingLineValueTracker().register_opening_odds(
                    opp["id"], f"{opp['home']} vs {opp['away']}",
                    m["linebet_name"], m["min_odds"], opp["starting_at_timestamp"]
                )

                lines.append(
                    f"{idx}. {opp['home']} 🆚 {opp['away']} ({opp['kickoff'].replace('(المغرب)', '').strip()})\n"
                    f"   🎯 {m['market_ar']} | ثقة {m['posterior_prob']}% | أودز >={m['min_odds']} | 🛡️ {stake_mad} MAD"
                )
                if len(combo_items) < 3:
                    combo_items.append(f"{opp['home']} vs {opp['away']} ({m['cotesport_name']})")
                    combo_odds *= m["min_odds"]

                self.mark_sent(opp["id"], opp["home"], opp["away"], "PRE")

            if len(combo_items) >= 2:
                lines.append(f"\n🇲🇦 تذكرة Côté Sport الذكية (~{round(combo_odds, 2)}): " + " + ".join(combo_items))

            self.card_gen.create_and_send_batch_board(top_batch, "\n".join(lines))
        else:
            print("Smart Silence: No pre-match games met the engineering criteria.")

def run_cycle(run_pre_match=True):
    bot = UltimateWallStreetFootballAI()
    if run_pre_match:
        bot.run()

    PlayerShotsQuantEngine().scan_confirmed_lineups()

    live_bot = AdaptiveLiveQuantEngine()
    live_bot.run_live_scan()

    lag_alerts = bot.odds_comp.scan_price_lag_alerts(min_ev_pct=9.0, max_ev_pct=25.0)
    if lag_alerts:
        conn_lag = sqlite3.connect("sent_matches.db")
        for al in lag_alerts:
            ex_lag_id = f"EXOTIC_{al['alert_id']}"
            if not conn_lag.execute("SELECT 1 FROM sent WHERE match_id = ?", (ex_lag_id,)).fetchone():
                msg = (
                    f"🚨 إنذار هبوط بورصة وتأخر أسعار (+{al['ev_pct']}% EV)\n"
                    f"🏆 {al['league']} | ⏰ {al['kickoff']} UTC\n"
                    f"⚽ {al['home']} 🆚 {al['away']}\n"
                    f"📉 سعر البورصة الحادة (Pinnacle/Betfair): {al['sharp_odds']}\n"
                    f"💰 السعر المتأخر المتاح ({al['bookie']}): {al['soft_odds']}\n"
                    f"🎰 Linebet: {al['mkt_en']} | 🇲🇦 Côté Sport: {al['mkt_cs']}\n"
                    f"⚡ ادخل فوراً إذا بقي السعر قريباً من {al['soft_odds']}!"
                )
                bot.send_telegram_text(msg)
                conn_lag.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (ex_lag_id,))
                DailyQuantAuditor().log_pick(
                    ex_lag_id, al["home"], al["away"], al["league"],
                    f"🚨 فجوة بورصة (+{al['ev_pct']}% EV): {al['mkt_en']}", al["mkt_en"], "", ""
                )
        conn_lag.commit()
        conn_lag.close()
    rlm_alerts = bot.odds_comp.scan_reverse_line_movement(min_drop_pct=7.0)
    if rlm_alerts:
        conn_rlm = sqlite3.connect("sent_matches.db")
        for rlm in rlm_alerts:
            if not conn_rlm.execute("SELECT 1 FROM sent WHERE match_id = ?", (rlm["alert_id"],)).fetchone():
                est_prob = round(min(82.0, (1.0 / rlm["cur_odds"]) * 100 + 4.5), 1)
                cap = (
                    f"🐋 إنذار تدفق الأموال الذكية (RLM - هبوط {rlm['drop_pct']}%)\n"
                    f"🏆 {rlm['league']} | ⏰ {rlm['kickoff']} UTC\n"
                    f"⚽ {rlm['home']} 🆚 {rlm['away']}\n"
                    f"📉 تحرك السعر في البورصة: من {rlm['open_odds']} ⬅️ إلى {rlm['cur_odds']}\n"
                    f"🎰 Linebet: {rlm['mkt_en']} | 🇲🇦 Côté Sport: {rlm['mkt_cs']}\n"
                    f"⚡ ادخل فوراً قبل انغلاق الفجوة!"
                )
                bot.card_gen.create_and_send_card({
                    "league": f"SMART MONEY RLM | {rlm['league']}",
                    "kickoff": rlm["kickoff"],
                    "home": rlm["home"],
                    "away": rlm["away"],
                    "home_logo": "",
                    "away_logo": "",
                    "top_market": {
                        "linebet_name": rlm["mkt_en"],
                        "posterior_prob": est_prob,
                        "alpha_score": 1.85,
                        "min_odds": rlm["cur_odds"],
                        "cotesport_name": rlm["mkt_cs"]
                    }
                }, cap)
                conn_rlm.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (rlm["alert_id"],))
                DailyQuantAuditor().log_pick(
                    rlm["alert_id"], rlm["home"], rlm["away"], rlm["league"],
                    f"🐋 أموال ذكية (-{rlm['drop_pct']}%): {rlm['mkt_en']}", rlm["mkt_en"], "", ""
                )
        conn_rlm.commit()
        conn_rlm.close()

    try:
        lb_scanner = LinebetDirectScanner()
        lb_gaps = lb_scanner.scan_linebet_vs_sharp_gaps(bot.odds_comp)
        if lb_gaps:
            conn_lb = sqlite3.connect("sent_matches.db")
            for gp in lb_gaps:
                ex_lb_id = f"EXOTIC_{gp['alert_id']}"
                if not conn_lb.execute("SELECT 1 FROM sent WHERE match_id = ?", (ex_lb_id,)).fetchone():
                    msg = (
                        f"🎯 فجوة مباشرة في Linebet (+{gp['ev_pct']}% EV)\n"
                        f"🏆 {gp['league']} | ⏰ {gp['kickoff']} UTC\n"
                        f"⚽ {gp['home']} 🆚 {gp['away']}\n"
                        f"📉 سعر البورصة الحادة (Pinnacle): {gp['sharp_odds']}\n"
                        f"💰 السعر المتاح حالياً في Linebet: {gp['lb_odds']}\n"
                        f"🎰 Linebet: {gp['mkt_en']} | 🇲🇦 Côté Sport: {gp['mkt_cs']}\n"
                        f"⚡ ادخل فوراً قبل تعديل السعر في Linebet!"
                    )
                    bot.send_telegram_text(msg)
                    conn_lb.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (ex_lb_id,))
                    DailyQuantAuditor().log_pick(
                        ex_lb_id, gp["home"], gp["away"], gp["league"],
                        f"🎯 فجوة Linebet (+{gp['ev_pct']}% EV): {gp['mkt_en']}", gp["mkt_en"], "", ""
                    )
            conn_lb.commit()
            conn_lb.close()
        CorrelationAndLineupShockEngine().scan_correlation_and_lineup_shocks(bot.odds_comp, lb_scanner)
    except Exception as lb_err:
        print("Linebet direct scan note:", lb_err)

    DailyQuantAuditor().run_audit_and_report()
    SelfLearningQuantEngine().sync_outcomes_and_learn()
    ClosingLineValueTracker().update_closing_lines()
    export_dashboard_json()

def is_in_active_wave(hr):
    morocco_hr = (hr + 1) % 24
    if morocco_hr == 10:
        return True
    if 12 <= morocco_hr <= 13:
        return True
    if 16 <= morocco_hr <= 22:
        return True
    if morocco_hr == 23 or morocco_hr == 0:
        return True
    return False

if __name__ == "__main__":
    for cycle in range(1, 5):
        now_utc = datetime.now(timezone.utc)
        hr = now_utc.hour
        morocco_hr = (hr + 1) % 24
        print(f"Starting Smart Wave Cycle {cycle}/4 (Morocco Time: {morocco_hr}:00)...")

        try:
            allow_pre = (9 <= morocco_hr <= 16) or (morocco_hr >= 21)
            run_cycle(run_pre_match=allow_pre)
            subprocess.run(
                'git config user.name "QuantBot" && git config user.email "bot@github.com" && git add sent_matches.db dashboard_data.json ai_learned_weights.json && (git diff --staged --quiet || git commit -m "Auto update") && for i in 1 2 3; do git pull --rebase && git push && break || sleep 5; done',
                shell=True
            )
        except Exception as e:
            print(f"Cycle error: {e}")

        if 9 <= morocco_hr <= 11:
            print("Morning Scan complete. Closing session immediately to save free minutes.")
            break

        if not is_in_active_wave(hr):
            print("Wave window finished. Entering smart sleep.")
            break

        if cycle < 4:
            print("Sleeping 15 minutes until next scan...")
            time.sleep(900)



