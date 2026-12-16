import os
import re
import json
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
from zoneinfo import ZoneInfo


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


SPORTMONKS_KEY = clean_secret("SPORTMONKS_KEY")
ODDS_API_KEY = clean_secret("ODDS_API_KEY")
GEMINI_KEY = clean_secret("GEMINI_KEY")
TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")

ELITE_PRE_CARDS_CORNERS = (
    "premier league",
    "epl",
    "championship",
    "bundesliga",
    "eredivisie",
    "la liga",
    "laliga",
    "superliga",
    "brazil",
    "serie a",
)

TRAP_UNDER_LEAGUES = (
    "scottish",
    "premiership",
    "serie b",
    "south african",
    "sampdoria",
)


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
        conn.execute(
            "CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)"
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_sent_registry (
                day_str TEXT,
                match_key TEXT,
                source_type TEXT,
                PRIMARY KEY (day_str, match_key)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS engine_diagnostics (
                day_str TEXT PRIMARY KEY,
                payload_json TEXT
            )
        """)
        conn.commit()
        conn.close()

    def is_sent(self, match_id, home="", away=""):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pair_key = f"{home[:6].lower()}_{away[:6].lower()}"
        conn = sqlite3.connect("sent_matches.db")
        res1 = conn.execute(
            "SELECT 1 FROM sent WHERE match_id = ?", (str(match_id),)
        ).fetchone()
        res2 = conn.execute(
            "SELECT 1 FROM daily_sent_registry WHERE day_str = ? AND match_key = ?",
            (today_str, pair_key),
        ).fetchone()
        conn.close()
        return (res1 is not None) or (res2 is not None)

    def mark_sent(self, match_id, home="", away="", source_type="PRE"):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pair_key = f"{home[:6].lower()}_{away[:6].lower()}"
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            "INSERT OR IGNORE INTO sent VALUES (?, ?)",
            (str(match_id), datetime.now().isoformat()),
        )
        if home and away:
            conn.execute(
                "INSERT OR IGNORE INTO daily_sent_registry (day_str, match_key, source_type) VALUES (?, ?, ?)",
                (today_str, pair_key, source_type),
            )
        conn.commit()
        conn.close()
    def send_telegram_text(self, text):
        if not TG_TOKEN or not TG_CHAT_ID:
            return
        url = (
            base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3JnL2JvdA==").decode()
            + f"{TG_TOKEN}/sendMessage"
        )
        try:
            requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text}, timeout=15)
        except Exception as e:
            print("Telegram text warning:", e)

    def _save_diagnostics(self, today_str, diag):
        try:
            conn = sqlite3.connect("sent_matches.db")
            conn.execute(
                "INSERT OR REPLACE INTO engine_diagnostics VALUES (?, ?)",
                (today_str, json.dumps(diag, ensure_ascii=False)),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    def run(self):
        print(
            "Starting Elite Pre-Match Quant Scan (Same-Day Sharp Liquidity Lock | Max 15 Quality Picks)..."
        )
        t_start = time.time()
        now_morocco = datetime.now(ZoneInfo("Africa/Casablanca"))
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        conn_cap = sqlite3.connect("sent_matches.db")
        sent_pre_count = conn_cap.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'PRE'",
            (today_str,),
        ).fetchone()[0]
        conn_cap.close()

        remaining_slots = max(0, 15 - int(sent_pre_count))
        if remaining_slots == 0:
            print("Daily Pre-Match Cap (15/15) already reached.")
            return

        # نافذة 20 دقيقة إلى 6 ساعات فقط لضمان استقرار السيولة وعدم سحب مباريات الغد
        fixtures = self.scraper.get_upcoming_fixtures(min_minutes=20, max_minutes=360)
        diag = {
            "scanned_fixtures": len(fixtures),
            "detected_opportunities": 0,
            "accepted_opportunities": 0,
            "rejected_opportunities": 0,
            "rejection_reasons": {},
            "odds_feed_freshness_sec": self.odds_comp.get_feed_freshness_seconds(),
            "scan_latency_sec": 0.0,
        }

        def _reject(reason):
            diag["rejected_opportunities"] += 1
            diag["rejection_reasons"][reason] = (
                diag["rejection_reasons"].get(reason, 0) + 1
            )

        print(
            f"Pro Fixtures fetched: {len(fixtures)} | Remaining Pre-Match Slots: {remaining_slots}"
        )
        qualified_opps = []
        swarm_pool = []

        for f in fixtures:
            try:
                if self.is_sent(f["id"], f["home_name"], f["away_name"]):
                    _reject("already_sent_today")
                    continue

                # قفل تاريخ اليوم بتوقيت المغرب (منع مباريات الغد نهائياً)
                ko_ts = int(f.get("starting_at_timestamp") or 0)
                if ko_ts > 0:
                    ko_morocco_date = datetime.fromtimestamp(
                        ko_ts, ZoneInfo("Africa/Casablanca")
                    ).date()
                    if ko_morocco_date != now_morocco.date():
                        _reject("not_today_morocco_date")
                        continue

                lg_low = str(f.get("league", "")).lower().strip()
                if lg_low in ("", "all", "regular season") or any(
                    k in lg_low
                    for k in (
                        "cup",
                        "copa",
                        "pokal",
                        "trophy",
                        "final stage",
                        "playoff",
                        "knockout",
                    )
                ):
                    _reject("cup_or_unclassified_league")
                    continue

                home_stats = self.scraper.get_team_metrics(
                    f["home_id"], f.get("home_prob", 0.42), f["away_id"]
                )
                away_stats = self.scraper.get_team_metrics(
                    f["away_id"], f.get("away_prob", 0.36), f["home_id"]
                )

                weather = self.scraper.get_weather_friction_factors(f["league"])
                h_inj_m, a_inj_m, inj_note = (
                    self.scraper.get_key_absences_and_centrality(
                        f.get("lg_code", "all"), f["raw_id"]
                    )
                )

                adj_h_xg = round(home_stats["xg"] * weather["xg_mult"] * h_inj_m, 2)
                adj_a_xg = round(away_stats["xg"] * weather["xg_mult"] * a_inj_m, 2)

                phys = self.physics.calculate_fatigue_and_markov_boost(
                    home_stats["hours_rest"], away_stats["hours_rest"]
                )
                is_fatigued = (
                    home_stats["hours_rest"] < 75 or away_stats["hours_rest"] < 75
                )

                hurst_val = self.quantum.compute_hurst_exponent(
                    [adj_h_xg, adj_a_xg, home_stats["xg"], away_stats["xg"]]
                )
                if hurst_val == 0.50:
                    _reject("hurst_random_walk_0.50")
                    continue

                fft_peak, fft_mult = self.quantum.compute_fft_peak_window(
                    adj_h_xg, adj_a_xg, is_fatigued
                )
                mc_sim = self.ws_quant.monte_carlo_correlated_match(
                    adj_h_xg, adj_a_xg, correlation_factor=0.15
                )
                h_p = f.get("home_prob", 0.40)
                a_p = f.get("away_prob", 0.35)
                d_p = max(0.15, round(1.0 - h_p - a_p, 2))
                if self.quantum.compute_shannon_entropy(h_p, d_p, a_p) > 1.52:
                    _reject("high_shannon_entropy")
                    continue

                exp_corners = round(
                    (home_stats.get("corners", 5.0) + away_stats.get("corners", 4.5))
                    * weather["cor_mult"],
                    2,
                )
                exp_cards = (
                    home_stats.get("cards", 2.0) + away_stats.get("cards", 2.0)
                ) * phys.get("cards_boost", 1.0)
                ref_info = self.ref_engine.get_match_referee_profile(f["id"])
                adj_exp_cards = round(exp_cards * ref_info["multiplier"], 2)

                swarm_pool.append(
                    {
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
                        "is_derby": (ref_info["multiplier"] >= 1.18),
                    }
                )

                self.exotic_engine.evaluate_exotic_opportunity(
                    f,
                    adj_h_xg + adj_a_xg,
                    adj_exp_cards,
                    ref_info["multiplier"],
                    is_fatigued,
                    weather,
                )

                strong_markets = self.markets_engine.analyze_fixture_markets(
                    adj_h_xg, adj_a_xg, exp_corners, adj_exp_cards
                )
                if not strong_markets:
                    _reject("no_market_above_prob_threshold")
                    continue

                live_odds, bookie_info = self.odds_comp.get_live_bookie_odds(
                    f["home_name"], f["away_name"], 2.5
                )

                # بوابة استقرار البورصة: لا إرسال قبل البث بدون سعر حقيقي مستقر >= 1.52
                if not live_odds or float(live_odds) < 1.52:
                    _reject("unverified_or_low_sharp_odds")
                    continue

                is_elite_lg = any(k in lg_low for k in ELITE_PRE_CARDS_CORNERS)
                is_trap_lg = any(
                    k in f"{lg_low} {f['home_name'].lower()} {f['away_name'].lower()}"
                    for k in TRAP_UNDER_LEAGUES
                )
                qualified_list = []

                for mkt in strong_markets:
                    if mkt.get("is_sniper", False):
                        continue

                    low_lb = mkt["linebet_name"].lower()
                    mkt_ar_final = mkt["market_ar"]
                    mkt_en_final = mkt["linebet_name"]
                    mkt_cs_final = mkt["cotesport_name"]

                    if "corner" in low_lb:
                        if not is_elite_lg:
                            continue
                        m_cat = "CORNERS"
                    elif "card" in low_lb:
                        if not is_elite_lg or ref_info["multiplier"] < 1.16:
                            continue
                        m_cat = "CARDS"
                    else:
                        m_cat = "GOALS"
                        # الهندسة العكسية للدوريات الفخاخ: قلب Over 2.0 إلى Under 2.5
                        if is_trap_lg and "over" in low_lb:
                            mkt_ar_final = "🛡️ انعكاس هندسي (دوري مغلق): أقل من 2.5 هدف (Total Under 2.5)"
                            mkt_en_final = "Total Under 2.5"
                            mkt_cs_final = "Moins de 2.5 Buts"

                    if not self.quantum.check_exposure_guard(
                        f["home_name"], f["away_name"], m_cat
                    ):
                        continue

                    eval_odds = float(live_odds)
                    posterior_prob = self.quantum.bayesian_posterior_probability(
                        mkt["posterior_prob"], eval_odds if m_cat == "GOALS" else None
                    )
                    min_req_prob = 70.0 if m_cat == "GOALS" else 68.0
                    if posterior_prob < min_req_prob:
                        continue

                    alpha_score = self.quantum.compute_alpha_score(
                        posterior_prob, eval_odds, 0.45, 0.08
                    )
                    kl_val = self.quantum.compute_kl_divergence(
                        posterior_prob, eval_odds
                    )
                    alpha_score = round(
                        alpha_score * (1.0 + min(0.25, kl_val * 2.0)) * fft_mult, 2
                    )

                    if alpha_score < 1.15:
                        continue

                    qualified_list.append(
                        {
                            "cat": m_cat,
                            "market_ar": mkt_ar_final,
                            "linebet_name": mkt_en_final,
                            "cotesport_name": mkt_cs_final,
                            "posterior_prob": posterior_prob,
                            "alpha_score": alpha_score,
                            "min_odds": round(eval_odds, 2),
                            "is_sniper": False,
                        }
                    )

                if not qualified_list:
                    _reject("failed_odds_or_alpha_filter")
                    continue

                diag["detected_opportunities"] += 1
                qualified_list.sort(
                    key=lambda x: (
                        1 if x["linebet_name"] == "Asian Total Over 2" else 0,
                        x["posterior_prob"],
                        x["alpha_score"],
                    ),
                    reverse=True,
                )
                top_mkt = qualified_list[0]

                extra_context = (
                    f"{weather['note']} | {inj_note} | ذروة {fft_peak}".strip(" |")
                )
                council_res = self.council.evaluate_match_council(
                    {
                        "home": f["home_name"],
                        "away": f["away_name"],
                        "league": f["league"],
                    },
                    qualified_list,
                    bookie_note=bookie_info,
                    physics_note=f"{phys.get('physics_note', '')} ({extra_context})",
                    weather_note=f"مونت كارلو +2.5: {mc_sim.get('prob_over_2_5', 55)}%",
                )

                if not council_res.get("approved", True):
                    _reject("multi_agent_council_veto")
                    self.mark_sent(f["id"], f["home_name"], f["away_name"], "VETO")
                    continue

                qualified_opps.append(
                    {
                        "id": f["id"],
                        "kickoff": f["kickoff"],
                        "league": f["league"],
                        "home": f["home_name"],
                        "away": f["away_name"],
                        "home_logo": f.get("home_logo", ""),
                        "away_logo": f.get("away_logo", ""),
                        "top_market": top_mkt,
                        "second_market": qualified_list[1]
                        if len(qualified_list) > 1
                        else None,
                        "council_verdict": council_res.get("council_verdict", ""),
                        "cotesport_alert": council_res.get("cotesport_alert", ""),
                        "starting_at_timestamp": f.get("starting_at_timestamp", 0),
                    }
                )

            except Exception as match_err:
                _reject("processing_exception")
                print(f"Error processing match {f.get('home_name')}: {match_err}")
        if swarm_pool:
            TailHunterSwarmEngine().scan_prematch_swarm(swarm_pool, self.card_gen)

        if qualified_opps:
            qualified_opps.sort(
                key=lambda x: (
                    1 if x["top_market"]["linebet_name"] == "Asian Total Over 2" else 0,
                    x["top_market"]["posterior_prob"],
                    x["top_market"]["alpha_score"],
                ),
                reverse=True,
            )
            cat_caps = {"GOALS": 11, "CORNERS": 2, "CARDS": 2}
            cat_used = {"GOALS": 0, "CORNERS": 0, "CARDS": 0}
            top_batch = []
            for opp in qualified_opps:
                if len(top_batch) >= remaining_slots:
                    break
                c_type = opp["top_market"]["cat"]
                if cat_used.get(c_type, 0) < cat_caps.get(c_type, 2):
                    top_batch.append(opp)
                    cat_used[c_type] = cat_used.get(c_type, 0) + 1

            diag["accepted_opportunities"] = len(top_batch)
            lines = [f"🏛️ النخبة الكمي | أقوى {len(top_batch)} صفقات اليوم (أولوية Over 2.0):"]
            combo_items = []
            combo_odds = 1.0

            for idx, opp in enumerate(top_batch, 1):
                m = opp["top_market"]
                _, barbell_mult = self.quantum.classify_barbell_tier(
                    m["posterior_prob"], m["min_odds"]
                )
                stake_mad, _ = self.physics.calculate_stealth_mad_stake(
                    m["posterior_prob"], m["min_odds"], is_sniper=False
                )
                stake_mad = max(25.0, round(stake_mad * barbell_mult, 0))
                opp["stake_mad"] = stake_mad

                self.quantum.register_exposure(opp["home"], opp["away"], m["cat"])
                DailyQuantAuditor().log_pick(
                    opp["id"],
                    opp["home"],
                    opp["away"],
                    opp["league"],
                    m["market_ar"],
                    m["linebet_name"],
                    opp["home_logo"],
                    opp["away_logo"],
                    prob=m["posterior_prob"],
                    odds=m["min_odds"],
                )
                SelfLearningQuantEngine().record_selection(
                    opp["id"],
                    opp["home"],
                    opp["away"],
                    opp["league"],
                    m["market_ar"],
                    m["linebet_name"],
                    m["posterior_prob"],
                    m["min_odds"],
                )
                ClosingLineValueTracker().register_opening_odds(
                    opp["id"],
                    f"{opp['home']} vs {opp['away']}",
                    m["linebet_name"],
                    m["min_odds"],
                    opp["starting_at_timestamp"],
                )

                lines.append(
                    f"{idx}. {opp['home']} 🆚 {opp['away']} ({opp['kickoff'].replace('(المغرب)', '').strip()})\n"
                    f"   🎯 {m['market_ar']} | تحليل: {m['posterior_prob']}% | سعر مؤكد: {m['min_odds']} | 🛡️ {stake_mad} MAD"
                )
                if len(combo_items) < 3:
                    combo_items.append(
                        f"{opp['home']} vs {opp['away']} ({m['cotesport_name']})"
                    )
                    combo_odds *= m["min_odds"]

                self.mark_sent(opp["id"], opp["home"], opp["away"], "PRE")

            if len(combo_items) >= 2:
                lines.append(
                    f"\n🇲🇦 تذكرة Côté Sport الذكية (~{round(combo_odds, 2)}): "
                    + " + ".join(combo_items)
                )

            self.card_gen.create_and_send_batch_board(top_batch, "\n".join(lines))
        else:
            print("Smart Silence: No same-day pre-match games met the sharp liquidity criteria.")

        diag["scan_latency_sec"] = round(time.time() - t_start, 2)
        diag["odds_feed_freshness_sec"] = self.odds_comp.get_feed_freshness_seconds()
        self._save_diagnostics(today_str, diag)


def run_cycle(run_pre_match=True):
    bot = UltimateWallStreetFootballAI()
    if run_pre_match:
        bot.run()

    PlayerShotsQuantEngine().scan_confirmed_lineups()

    live_bot = AdaptiveLiveQuantEngine()
    live_bot.run_live_scan()

    lag_alerts = bot.odds_comp.scan_price_lag_alerts(min_ev_pct=6.5, max_ev_pct=25.0)
    if lag_alerts:
        conn_lag = sqlite3.connect("sent_matches.db")
        for al in lag_alerts:
            ex_lag_id = f"EXOTIC_{al['alert_id']}"
            if not conn_lag.execute(
                "SELECT 1 FROM sent WHERE match_id = ?", (ex_lag_id,)
            ).fetchone():
                est_p = round(min(82.0, (1.0 / al["sharp_odds"]) * 100), 1)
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
                conn_lag.execute(
                    "INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))",
                    (ex_lag_id,),
                )
                DailyQuantAuditor().log_pick(
                    ex_lag_id,
                    al["home"],
                    al["away"],
                    al["league"],
                    f"🚨 فجوة بورصة (+{al['ev_pct']}% EV): {al['mkt_en']}",
                    al["mkt_en"],
                    "",
                    "",
                    prob=est_p,
                    odds=al["soft_odds"],
                )
        conn_lag.commit()
        conn_lag.close()

    rlm_alerts = bot.odds_comp.scan_reverse_line_movement(min_drop_pct=6.5)
    if rlm_alerts:
        conn_rlm = sqlite3.connect("sent_matches.db")
        for rlm in rlm_alerts:
            if not conn_rlm.execute(
                "SELECT 1 FROM sent WHERE match_id = ?", (rlm["alert_id"],)
            ).fetchone():
                est_prob = rlm.get("confidence_score", 72.0)
                cap = (
                    f"🐋 إنذار تدفق الأموال الذكية [{rlm.get('rlm_status', 'POTENTIAL')}] (هبوط {rlm['drop_pct']}% | ثقة {est_prob}%)\n"
                    f"🏆 {rlm['league']} | ⏰ {rlm['kickoff']} UTC\n"
                    f"⚽ {rlm['home']} 🆚 {rlm['away']}\n"
                    f"📉 تحرك السعر في البورصة: من {rlm['open_odds']} ⬅️ إلى {rlm['cur_odds']} ({rlm.get('data_source', '')})\n"
                    f"🎰 Linebet: {rlm['mkt_en']} | 🇲🇦 Côté Sport: {rlm['mkt_cs']}\n"
                    f"⚡ ادخل فوراً قبل انغلاق الفجوة!"
                )
                bot.card_gen.create_and_send_card(
                    {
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
                            "cotesport_name": rlm["mkt_cs"],
                        },
                    },
                    cap,
                )
                conn_rlm.execute(
                    "INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))",
                    (rlm["alert_id"],),
                )
                DailyQuantAuditor().log_pick(
                    rlm["alert_id"],
                    rlm["home"],
                    rlm["away"],
                    rlm["league"],
                    f"🐋 أموال ذكية (-{rlm['drop_pct']}%): {rlm['mkt_en']}",
                    rlm["mkt_en"],
                    "",
                    "",
                    prob=est_prob,
                    odds=rlm["cur_odds"],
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
                if not conn_lb.execute(
                    "SELECT 1 FROM sent WHERE match_id = ?", (ex_lb_id,)
                ).fetchone():
                    est_p = round(min(82.0, (1.0 / gp["sharp_odds"]) * 100), 1)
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
                    conn_lb.execute(
                        "INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))",
                        (ex_lb_id,),
                    )
                    DailyQuantAuditor().log_pick(
                        ex_lb_id,
                        gp["home"],
                        gp["away"],
                        gp["league"],
                        f"🎯 فجوة Linebet (+{gp['ev_pct']}% EV): {gp['mkt_en']}",
                        gp["mkt_en"],
                        "",
                        "",
                        prob=est_p,
                        odds=gp["lb_odds"],
                    )
            conn_lb.commit()
            conn_lb.close()
        CorrelationAndLineupShockEngine().scan_correlation_and_lineup_shocks(
            bot.odds_comp, lb_scanner
        )
    except Exception as lb_err:
        print("Linebet direct scan note:", lb_err)

    DailyQuantAuditor().run_audit_and_report()
    SelfLearningQuantEngine().sync_outcomes_and_learn()
    ClosingLineValueTracker().update_closing_lines()
    export_dashboard_json()


def is_in_active_wave(morocco_hr):
    return (10 <= morocco_hr <= 23) or (0 <= morocco_hr <= 4)


if __name__ == "__main__":
    git_cmd = "python vault_sync.py push"
    for cycle in range(1, 4):
        now_morocco = datetime.now(ZoneInfo("Africa/Casablanca"))
        morocco_hr = now_morocco.hour
        print(
            f"Starting Smart Wave Cycle {cycle}/3 (Morocco Time: {now_morocco.strftime('%H:%M')})..."
        )

        if not is_in_active_wave(morocco_hr):
            print("Quiet hours (04:00 - 10:00 Morocco). Sleeping.")
            break

        try:
            allow_pre = (11 <= morocco_hr <= 22)
            run_cycle(run_pre_match=allow_pre)
            subprocess.run(git_cmd, shell=True)
        except Exception as e:
            print(f"Cycle error: {e}")

        if cycle < 3:
            print("Sleeping 14 minutes until next radar scan...")
            time.sleep(600)
