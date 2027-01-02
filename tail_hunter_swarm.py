import json
import math
import os
import sqlite3
from datetime import datetime, timezone
from daily_auditor import DailyQuantAuditor


class TailHunterSwarmEngine:
    def __init__(self, db_path="sent_matches.db"):
        self.db_path = db_path
        self.daily_cap = 5
        self.weights = self._load_ai_weights()
        self._init_lifecycle_db()

    def _init_lifecycle_db(self):
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS swarm_lifecycle (
                    swarm_id TEXT PRIMARY KEY,
                    first_seen_ts INTEGER,
                    last_seen_ts INTEGER,
                    status TEXT DEFAULT 'ACTIVE'
                )
            """)
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _track_opportunity_window(self, swarm_id):
        now_ts = int(datetime.now(timezone.utc).timestamp())
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute(
                """
                INSERT INTO swarm_lifecycle (swarm_id, first_seen_ts, last_seen_ts, status)
                VALUES (?, ?, ?, 'ACTIVE')
                ON CONFLICT(swarm_id) DO UPDATE SET last_seen_ts = excluded.last_seen_ts
            """,
                (swarm_id, now_ts, now_ts),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _load_ai_weights(self):
        if os.path.exists("ai_learned_weights.json"):
            try:
                with open("ai_learned_weights.json", "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _is_valid_teams(self, home, away):
        h = str(home or "").strip()
        a = str(away or "").strip()
        if len(h) < 2 or len(a) < 2:
            return False
        if h.isdigit() or a.isdigit():
            return False
        if a.lower() in ("exotic", "unknown", "tbd", "none"):
            return False
        return True

    def _poisson_pmf(self, lam, k):
        if lam <= 0:
            return 1.0 if k == 0 else 0.0
        return (math.exp(-lam) * (lam**k)) / math.factorial(k)

    def _prob_exact_draw(self, h_xg, a_xg):
        p_draw = 0.0
        for g in range(7):
            p_draw += self._poisson_pmf(h_xg, g) * self._poisson_pmf(a_xg, g)
        return p_draw

    def _dixon_coles_zero_prob(self, h_xg, a_xg, rho=-0.13):
        p00_base = self._poisson_pmf(h_xg, 0) * self._poisson_pmf(a_xg, 0)
        tau_00 = max(0.5, 1.0 - (h_xg * a_xg * rho))
        return round(min(0.45, p00_base * tau_00) * 100.0, 1)


    def _prob_both_score_2_plus(self, h_xg, a_xg):
        p_h_under2 = self._poisson_pmf(h_xg, 0) + self._poisson_pmf(h_xg, 1)
        p_a_under2 = self._poisson_pmf(a_xg, 0) + self._poisson_pmf(a_xg, 1)
        return (1.0 - p_h_under2) * (1.0 - p_a_under2)

    def _prob_over_line(self, lam, line):
        k_max = int(math.floor(line))
        cdf = sum(self._poisson_pmf(lam, k) for k in range(k_max + 1))
        return max(0.01, min(0.95, 1.0 - cdf))

    def _get_today_count(self):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        conn = sqlite3.connect(self.db_path)
        cnt = conn.execute(
            "SELECT COUNT(*) FROM sent WHERE match_id LIKE 'EXOTIC_SWARM_%' AND substr(sent_at, 1, 10) = ?",
            (today_str,),
        ).fetchone()[0]
        conn.close()
        return int(cnt)

    def _is_already_sent(self, swarm_id, home="", away=""):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        h_s, a_s = str(home)[:6].lower(), str(away)[:6].lower()
        pair_key = f"SWARM_{h_s}_{a_s}"
        exotic_key = f"EXOTIC_{h_s}_{a_s}"
        conn = sqlite3.connect(self.db_path)
        exists = conn.execute(
            "SELECT 1 FROM sent WHERE match_id = ?", (swarm_id,)
        ).fetchone()
        pair_used = False
        if home and away:
            pair_used = bool(
                conn.execute(
                    "SELECT 1 FROM daily_sent_registry WHERE day_str = ? AND match_key IN (?, ?)",
                    (today_str, pair_key, exotic_key),
                ).fetchone()
            )
        conn.close()
        return bool(exists) or pair_used

    def _mark_sent(self, swarm_id, home="", away=""):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pair_key = f"SWARM_{str(home)[:6].lower()}_{str(away)[:6].lower()}"
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (swarm_id,)
        )
        conn.execute(
            "UPDATE swarm_lifecycle SET status = 'EXECUTED' WHERE swarm_id = ?",
            (swarm_id,),
        )
        if home and away:
            conn.execute(
                "INSERT OR IGNORE INTO daily_sent_registry (day_str, match_key, source_type) VALUES (?, ?, 'SWARM')",
                (today_str, pair_key),
            )
        conn.commit()
        conn.close()

    def _pass_veto(self, home, away, true_prob, min_stat_prob=0.14):
        traps = set(self.weights.get("trap_teams", []))
        if home.lower() in traps or away.lower() in traps:
            return False, 0.0
        if true_prob < min_stat_prob:
            return False, 0.0
        return True, round(true_prob * 100.0, 1)

    def scan_prematch_swarm(self, fixtures_data, card_gen):
        sent_now = 0
        current_count = self._get_today_count()
        if current_count >= self.daily_cap:
            return 0

        goldmines = self.weights.get("goldmine_edges", {})
        candidates = []

        for fx in fixtures_data:
            home = fx.get("home_name", "")
            away = fx.get("away_name", "")
            if not self._is_valid_teams(home, away):
                continue

            h_xg = float(fx.get("home_xg", 0))
            a_xg = float(fx.get("away_xg", 0))
            exp_goals = h_xg + a_xg
            exp_corners = float(fx.get("exp_corners", 0))
            exp_cards = float(fx.get("exp_cards", 0))
            is_derby = bool(fx.get("is_derby", False))
            ev_id = fx.get("ev_id", f"{home[:5]}_{away[:5]}")

            if exp_goals <= 0.5:
                continue

            p_draw = self._prob_exact_draw(h_xg, a_xg)
            p_cards_35 = self._prob_over_line(exp_cards, 3.5)
            joint_draw_cards = p_draw * p_cards_35 * (1.12 if is_derby else 1.0)
            ok1, ev1 = self._pass_veto(home, away, joint_draw_cards, 0.13)
            if ok1 and abs(h_xg - a_xg) <= 0.25 and exp_cards >= 4.4:
                candidates.append(
                    {
                        "id": f"EXOTIC_SWARM_DC_{ev_id}",
                        "ev": ev1,
                        "mkt_ar": "🦈 سرب الأودز المرتفع: تعادل المباراة + أكثر من 3.5 بطاقة",
                        "mkt_en": "Draw And Total Yellow Cards: X And Over 3.5 - Yes",
                        "mkt_cs": "Match Nul + Plus de 3.5 Cartons",
                        "prob": round(joint_draw_cards * 100, 1),
                        "est_odds": 0.0,
                        "reason": f"تكافؤ هجومي ({h_xg} vs {a_xg}) + حكم صارم ({exp_cards} بطاقة) | فجوة قيمة +{ev1}%",
                        "fx": fx,
                    }
                )

            p_both2 = self._prob_both_score_2_plus(h_xg, a_xg)
            ok2, ev2 = self._pass_veto(home, away, p_both2, 0.21)
            if ok2 and h_xg >= 1.80 and a_xg >= 1.70:
                candidates.append(
                    {
                        "id": f"EXOTIC_SWARM_B2_{ev_id}",
                        "ev": ev2,
                        "mkt_ar": "🦈 سرب الأودز المرتفع: كل فريق يسجل هدفين أو أكثر (2-2+)",
                        "mkt_en": "Each Team To Score 2 Or More - Yes",
                        "mkt_cs": "Chaque Équipe Marque 2+ Buts - Oui",
                        "prob": round(p_both2 * 100, 1),
                        "est_odds": 0.0,
                        "reason": f"مهرجان أهداف متبادل ({h_xg} vs {a_xg} xG) | فجوة قيمة +{ev2}%",
                        "fx": fx,
                    }
                )

            p_1h_00 = math.exp(-(exp_goals * 0.43))
            p_2h_goal = 1.0 - math.exp(-(exp_goals * 0.57))
            p_first_46plus = p_1h_00 * p_2h_goal
            ok4, ev4 = self._pass_veto(home, away, p_first_46plus, 0.22)
            if ok4 and 1.75 <= exp_goals <= 2.35:
                candidates.append(
                    {
                        "id": f"EXOTIC_SWARM_46M_{ev_id}",
                        "ev": ev4,
                        "mkt_ar": "🦈 سرب الأودز المرتفع: الهدف الأول في المباراة من الدقيقة 46 فما بعد",
                        "mkt_en": "First Goal Time: 46th Min Or After",
                        "mkt_cs": "1er But: 46e Minute ou Après",
                        "prob": round(p_first_46plus * 100, 1),
                        "est_odds": 0.0,
                        "reason": f"تحفظ تكتيكي في الشوط الأول وانفجار في الثاني | فجوة قيمة +{ev4}%",
                        "fx": fx,
                    }
                )
            p_away_strong = 1.0 - self._prob_over_line(h_xg, 1.5)
            p_away_cor = self._prob_over_line(exp_corners * 0.52, 4.5)
            joint_w2c = p_away_strong * p_away_cor
            ok5, ev5 = self._pass_veto(home, away, joint_w2c, 0.16)
            if ok5 and a_xg >= 1.55 and a_xg > (h_xg + 0.25) and exp_corners >= 9.2:
                candidates.append(
                    {
                        "id": f"EXOTIC_SWARM_W2C_{ev_id}",
                        "ev": ev5,
                        "mkt_ar": "🦈 سرب الأودز المرتفع: فوز الضيف + الضيف يحصل على +4.5 ركنية",
                        "mkt_en": "Team 2 To Win And To Take Corners: 4.5 Over - Yes",
                        "mkt_cs": "Victoire 2 + Plus de 4.5 Corners Équipe 2",
                        "prob": round(joint_w2c * 100, 1),
                        "est_odds": 0.0,
                        "reason": f"ضغط هجومي للضيف خارج أرضه ({a_xg} xG) وكثافة ركنيات ({exp_corners}) | قيمة +{ev5}%",
                        "fx": fx,
                    }
                )

        for c in candidates:
            self._track_opportunity_window(c["id"])
            lg_key = f"{c['fx'].get('league', '').strip()}|GOALS_FT"
            if lg_key in goldmines:
                c["ev"] = round(c["ev"] * 1.15, 1)

        candidates.sort(key=lambda x: -x["ev"])
        for c in candidates:
            if current_count + sent_now >= self.daily_cap:
                break
            fx = c["fx"]
            if self._is_already_sent(
                c["id"], fx.get("home_name", ""), fx.get("away_name", "")
            ):
                continue

            dc_zero = self._dixon_coles_zero_prob(
                float(fx.get("home_xg", 0)), float(fx.get("away_xg", 0))
            )
            cap = (
                f"{c['mkt_ar']} | مؤشر DC 0-0: {dc_zero}%\n"
                f"🏆 {fx.get('league', '')} | ⏰ {fx.get('kickoff', '')}\n"
                f"⚽ {fx.get('home_name', '')} 🆚 {fx.get('away_name', '')}\n"
                f"📈 أودز Linebet: ~{c['est_odds']} | الاحتمال الرياضي: {c['prob']}%\n"
                f"🧠 التحليل: {c['reason']}\n"
                f"🎰 Linebet: {c['mkt_en']}"
            )
            card_gen.create_and_send_card(
                {
                    "league": f"TAIL SWARM 5.0+ | {fx.get('league', '')}",
                    "kickoff": fx.get("kickoff", ""),
                    "home": fx.get("home_name", ""),
                    "away": fx.get("away_name", ""),
                    "home_logo": fx.get("home_logo", ""),
                    "away_logo": fx.get("away_logo", ""),
                    "top_market": {
                        "linebet_name": c["mkt_en"],
                        "posterior_prob": c["prob"],
                        "alpha_score": 2.45,
                        "min_odds": c["est_odds"],
                        "cotesport_name": c["mkt_cs"],
                    },
                },
                cap,
            )
            self._mark_sent(c["id"], fx.get("home_name", ""), fx.get("away_name", ""))
            DailyQuantAuditor().log_pick(
                c["id"],
                fx.get("home_name", ""),
                fx.get("away_name", ""),
                fx.get("league", ""),
                c["mkt_ar"],
                c["mkt_en"],
                fx.get("home_logo", ""),
                fx.get("away_logo", ""),
                prob=c["prob"],
                odds=c["est_odds"],
            )
            sent_now += 1
        return sent_now

    def evaluate_live_swarm(
        self,
        ev_id,
        home,
        away,
        league,
        minute,
        h_score,
        a_score,
        sot,
        total_shots,
        corners,
        card_gen,
        h_logo="",
        a_logo="",
    ):
        if (
            not self._is_valid_teams(home, away)
            or self._get_today_count() >= self.daily_cap
        ):
            return False

        pick = None
        if (
            25 <= minute <= 45
            and h_score == 0
            and a_score == 1
            and sot >= 5
            and corners >= 5
            and total_shots >= 11
        ):
            pick = {
                "id": f"EXOTIC_SWARM_REM_{ev_id}",
                "mkt_ar": f"🦈 سرب المباشر (د{minute}'): ريمونتادا وفوز المضيف (W1 Live)",
                "mkt_en": "1X2 Live: W1 (Comeback)",
                "mkt_cs": "Victoire 1 (Live)",
                "prob": 25.0,
                "est_odds": 6.50,
                "reason": f"المضيف متأخر 0-1 عكس سير اللعب ({sot} تسديدات مؤطرة و {corners} ركنيات)",
            }

        if not pick or self._is_already_sent(pick["id"]):
            return False

        self._track_opportunity_window(pick["id"])
        cap = (
            f"{pick['mkt_ar']}\n"
            f"🏆 {league} | ⏱️ الدقيقة {minute}' ({h_score}-{a_score})\n"
            f"⚽ {home} 🆚 {away}\n"
            f"📈 الأودز المستهدف: ~{pick['est_odds']} | الاحتمال: {pick['prob']}%\n"
            f"🧠 التحليل: {pick['reason']}\n"
            f"🎰 Linebet: {pick['mkt_en']}"
        )
        card_gen.create_and_send_card(
            {
                "league": f"LIVE TAIL SWARM | {league}",
                "kickoff": f"LIVE {minute}'",
                "home": home,
                "away": away,
                "home_logo": h_logo,
                "away_logo": a_logo,
                "top_market": {
                    "linebet_name": pick["mkt_en"],
                    "posterior_prob": pick["prob"],
                    "alpha_score": 2.50,
                    "min_odds": pick["est_odds"],
                    "cotesport_name": pick["mkt_cs"],
                },
            },
            cap,
        )
        self._mark_sent(pick["id"])
        DailyQuantAuditor().log_pick(
            pick["id"],
            home,
            away,
            league,
            pick["mkt_ar"],
            pick["mkt_en"],
            h_logo,
            a_logo,
            prob=pick["prob"],
            odds=pick["est_odds"],
        )
        return True
