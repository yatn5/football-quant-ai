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

    def _load_ai_weights(self):
        if os.path.exists("ai_learned_weights.json"):
            try:
                with open("ai_learned_weights.json", "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _poisson_pmf(self, lam, k):
        if lam <= 0:
            return 1.0 if k == 0 else 0.0
        return (math.exp(-lam) * (lam ** k)) / math.factorial(k)

    def _prob_exact_draw(self, h_xg, a_xg):
        p_draw = 0.0
        for g in range(7):
            p_draw += self._poisson_pmf(h_xg, g) * self._poisson_pmf(a_xg, g)
        return p_draw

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
            (today_str,)
        ).fetchone()[0]
        conn.close()
        return int(cnt)

    def _is_already_sent(self, swarm_id):
        conn = sqlite3.connect(self.db_path)
        exists = conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (swarm_id,)).fetchone()
        conn.close()
        return bool(exists)

    def _mark_sent(self, swarm_id):
        conn = sqlite3.connect(self.db_path)
        conn.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (swarm_id,))
        conn.commit()
        conn.close()

    def _pass_veto(self, home, away, true_prob, linebet_odds):
        traps = set(self.weights.get("trap_teams", []))
        if home.lower() in traps or away.lower() in traps:
            return False, 0.0
        implied_prob = 1.0 / max(1.1, linebet_odds)
        ev_pct = ((true_prob * linebet_odds) - 1.0) * 100.0
        if true_prob <= (implied_prob * 1.18) or ev_pct < 18.0:
            return False, ev_pct
        return True, round(ev_pct, 1)

    def scan_prematch_swarm(self, fixtures_data, card_gen):
        sent_now = 0
        current_count = self._get_today_count()
        if current_count >= self.daily_cap:
            return 0

        goldmines = self.weights.get("goldmine_edges", {})
        candidates = []

        for fx in fixtures_data:
            h_xg = float(fx.get("home_xg", 0))
            a_xg = float(fx.get("away_xg", 0))
            exp_goals = h_xg + a_xg
            exp_corners = float(fx.get("exp_corners", 0))
            exp_cards = float(fx.get("exp_cards", 0))
            is_derby = bool(fx.get("is_derby", False))
            home = fx.get("home_name", "")
            away = fx.get("away_name", "")
            league = fx.get("league", "")
            ev_id = fx.get("ev_id", f"{home[:5]}_{away[:5]}")

            if exp_goals <= 0.5:
                continue

            # وكيل 1: التعادل + أكثر من 3.5 بطاقة (Draw And Total Yellow Cards: X And Over 3.5 @ 10.0)
            p_draw = self._prob_exact_draw(h_xg, a_xg)
            p_cards_35 = self._prob_over_line(exp_cards, 3.5)
            joint_draw_cards = p_draw * p_cards_35 * (1.12 if is_derby else 1.0)
            ok1, ev1 = self._pass_veto(home, away, joint_draw_cards, 10.0)
            if ok1 and abs(h_xg - a_xg) <= 0.25 and exp_cards >= 4.4:
                candidates.append({
                    "id": f"EXOTIC_SWARM_DC_{ev_id}",
                    "ev": ev1,
                    "mkt_ar": "🦈 سرب الأودز المرتفع: تعادل المباراة + أكثر من 3.5 بطاقة",
                    "mkt_en": "Draw And Total Yellow Cards: X And Over 3.5 - Yes",
                    "mkt_cs": "Match Nul + Plus de 3.5 Cartons",
                    "prob": round(joint_draw_cards * 100, 1),
                    "est_odds": 10.0,
                    "reason": f"تكافؤ هجومي ({h_xg} vs {a_xg}) + حكم صارم ({exp_cards} بطاقة) | فجوة قيمة +{ev1}%",
                    "fx": fx
                })

            # وكيل 2: كل فريق يسجل هدفين أو أكثر (Each Team To Score 2 Or More - Yes @ 5.80)
            p_both2 = self._prob_both_score_2_plus(h_xg, a_xg)
            ok2, ev2 = self._pass_veto(home, away, p_both2, 5.80)
            if ok2 and h_xg >= 1.75 and a_xg >= 1.65:
                candidates.append({
                    "id": f"EXOTIC_SWARM_B2_{ev_id}",
                    "ev": ev2,
                    "mkt_ar": "🦈 سرب الأودز المرتفع: كل فريق يسجل هدفين أو أكثر (2-2+)",
                    "mkt_en": "Each Team To Score 2 Or More - Yes",
                    "mkt_cs": "Chaque Équipe Marque 2+ Buts - Oui",
                    "prob": round(p_both2 * 100, 1),
                    "est_odds": 5.80,
                    "reason": f"مهرجان أهداف متبادل ({h_xg} vs {a_xg} xG) | فجوة قيمة +{ev2}%",
                    "fx": fx
                })

            # وكيل 3: فوز الضيف + الضيف يحصل على +4.5 ركنية (Team 2 Win & Corners 4.5 Over @ 6.50)
            p_w2 = max(0.05, min(0.75, (a_xg / max(0.5, exp_goals)) * 0.85))
            p_a_cor45 = self._prob_over_line(exp_corners * (a_xg / max(0.5, exp_goals)), 4.5)
            joint_w2_cor = p_w2 * p_a_cor45
            ok3, ev3 = self._pass_veto(home, away, joint_w2_cor, 6.50)
            if ok3 and a_xg >= 1.60 and (a_xg - h_xg) >= 0.40:
                candidates.append({
                    "id": f"EXOTIC_SWARM_W2C_{ev_id}",
                    "ev": ev3,
                    "mkt_ar": "🦈 سرب الأودز المرتفع: فوز الضيف + الضيف يحصل على +4.5 ركنية",
                    "mkt_en": "Team 2 To Win And To Take Corners: 4.5 Over - Yes",
                    "mkt_cs": "Victoire 2 + Corners Équipe 2 (+4.5)",
                    "prob": round(joint_w2_cor * 100, 1),
                    "est_odds": 6.50,
                    "reason": f"سيطرة هجومية خارج الديار للضيف ({a_xg} xG) | فجوة قيمة +{ev3}%",
                    "fx": fx
                })

            # وكيل 4: الشوط الأول ينتهي 0-0 والهدف الأول من الدقيقة 46 فما بعد (@ 5.50)
            p_1h_00 = math.exp(-(exp_goals * 0.43))
            p_2h_goal = 1.0 - math.exp(-(exp_goals * 0.57))
            p_first_46plus = p_1h_00 * p_2h_goal
            ok4, ev4 = self._pass_veto(home, away, p_first_46plus, 5.50)
            if ok4 and 1.75 <= exp_goals <= 2.35:
                candidates.append({
                    "id": f"EXOTIC_SWARM_46M_{ev_id}",
                    "ev": ev4,
                    "mkt_ar": "🦈 سرب الأودز المرتفع: الهدف الأول في المباراة من الدقيقة 46 فما بعد",
                    "mkt_en": "First Goal Time: 46th Min Or After",
                    "mkt_cs": "1er But: 46e Minute ou Après",
                    "prob": round(p_first_46plus * 100, 1),
                    "est_odds": 5.50,
                    "reason": f"تحفظ تكتيكي في الشوط الأول وانفجار في الثاني | فجوة قيمة +{ev4}%",
                    "fx": fx
                })

            # وكيل 5: الهدف الأول بالرأس (Goal Number 1 - Header @ 5.00)
            p_header = min(0.32, (exp_corners / 46.0))
            ok5, ev5 = self._pass_veto(home, away, p_header, 5.00)
            if ok5 and exp_corners >= 11.2 and exp_goals >= 2.65:
                candidates.append({
                    "id": f"EXOTIC_SWARM_HD_{ev_id}",
                    "ev": ev5,
                    "mkt_ar": "🦈 سرب الأودز المرتفع: الهدف الأول في المباراة بالرأس",
                    "mkt_en": "Goal Number 1 - Header",
                    "mkt_cs": "1er But de la Tête",
                    "prob": round(p_header * 100, 1),
                    "est_odds": 5.00,
                    "reason": f"كثافة عرضيات وركنيات عالية ({exp_corners} ركنية) | فجوة قيمة +{ev5}%",
                    "fx": fx
                })

        for c in candidates:
            lg_key = f"{c['fx'].get('league', '').strip()}|GOALS_FT"
            if lg_key in goldmines:
                c["ev"] = round(c["ev"] * 1.15, 1)

        candidates.sort(key=lambda x: -x["ev"])
        for c in candidates:
            if current_count + sent_now >= self.daily_cap:
                break
            if self._is_already_sent(c["id"]):
                continue

            fx = c["fx"]
            cap = (
                f"{c['mkt_ar']}\n"
                f"🏆 {fx.get('league', '')} | ⏰ {fx.get('kickoff', '')}\n"
                f"⚽ {fx.get('home_name', '')} 🆚 {fx.get('away_name', '')}\n"
                f"📈 أودز Linebet: ~{c['est_odds']} | الاحتمال الرياضي: {c['prob']}%\n"
                f"🧠 التحليل: {c['reason']}\n"
                f"🎰 Linebet: {c['mkt_en']}"
            )
            card_gen.create_and_send_card({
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
                    "cotesport_name": c["mkt_cs"]
                }
            }, cap)
            self._mark_sent(c["id"])
                        DailyQuantAuditor().log_pick(
                c["id"], fx.get("home_name", ""), fx.get("away_name", ""), fx.get("league", ""),
                c["mkt_ar"], c["mkt_en"], fx.get("home_logo", ""), fx.get("away_logo", "")
            )
            sent_now += 1
        return sent_now

    def evaluate_live_swarm(self, ev_id, home, away, league, minute, h_score, a_score, sot, total_shots, corners, card_gen, h_logo="", a_logo=""):
        if self._get_today_count() >= self.daily_cap:
            return False

        pick = None
        if 25 <= minute <= 45 and h_score == 0 and a_score == 1 and sot >= 5 and corners >= 5 and total_shots >= 11:
            pick = {
                "id": f"EXOTIC_SWARM_REM_{ev_id}",
                "mkt_ar": f"🦈 سرب المباشر (د{minute}'): ريمونتادا وفوز المضيف (W1 Live)",
                "mkt_en": "1X2 Live: W1 (Comeback)",
                "mkt_cs": "Victoire 1 (Live)",
                "prob": 25.0,
                "est_odds": 6.50,
                "reason": f"المضيف متأخر 0-1 عكس سير اللعب ({sot} تسديدات مؤطرة و {corners} ركنيات)"
            }
        elif 78 <= minute <= 86 and abs(h_score - a_score) <= 1 and sot >= 9 and corners >= 10:
            pick = {
                "id": f"EXOTIC_SWARM_LASTG_{ev_id}",
                "mkt_ar": f"🦈 سرب المباشر (د{minute}'): آخر حدث في المباراة هو هدف (Last To Happen: Goal)",
                "mkt_en": "Last To Happen: Goal",
                "mkt_cs": "Dernier Événement: But",
                "prob": 18.5,
                "est_odds": 11.00,
                "reason": f"انفجار ضغط في الدقائق القاتلة ({sot} تسديدات مؤطرة و {corners} ركنيات)"
            }

        if not pick or self._is_already_sent(pick["id"]):
            return False

        cap = (
            f"{pick['mkt_ar']}\n"
            f"🏆 {league} | ⏱️ الدقيقة {minute}' ({h_score}-{a_score})\n"
            f"⚽ {home} 🆚 {away}\n"
            f"📈 الأودز المستهدف: ~{pick['est_odds']} | الاحتمال: {pick['prob']}%\n"
            f"🧠 التحليل: {pick['reason']}\n"
            f"🎰 Linebet: {pick['mkt_en']}"
        )
        card_gen.create_and_send_card({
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
                "cotesport_name": pick["mkt_cs"]
            }
        }, cap)
        self._mark_sent(pick["id"])
        DailyQuantAuditor().log_pick(
            c["id"], fx.get("home_name", ""), fx.get("away_name", ""), fx.get("league", ""),
            c["mkt_ar"], c["mkt_en"], fx.get("home_logo", ""), fx.get("away_logo", "")
            )
            sent_now += 1
        return sent_now

    def evaluate_live_swarm(self, ev_id, home, away, league, minute, h_score, a_score, sot, total_shots, corners, card_gen, h_logo="", a_logo=""):
        if self._get_today_count() >= self.daily_cap:
            return False

        pick = None
        if 25 <= minute <= 45 and h_score == 0 and a_score == 1 and sot >= 5 and corners >= 5 and total_shots >= 11:
            pick = {
                "id": f"EXOTIC_SWARM_REM_{ev_id}",
                "mkt_ar": f"🦈 سرب المباشر (د{minute}'): ريمونتادا وفوز المضيف (W1 Live)",
                "mkt_en": "1X2 Live: W1 (Comeback)",
                "mkt_cs": "Victoire 1 (Live)",
                "prob": 25.0,
                "est_odds": 6.50,
                "reason": f"المضيف متأخر 0-1 عكس سير اللعب ({sot} تسديدات مؤطرة و {corners} ركنيات)"
            }
        elif 78 <= minute <= 86 and abs(h_score - a_score) <= 1 and sot >= 9 and corners >= 10:
            pick = {
                "id": f"EXOTIC_SWARM_LASTG_{ev_id}",
                "mkt_ar": f"🦈 سرب المباشر (د{minute}'): آخر حدث في المباراة هو هدف (Last To Happen: Goal)",
                "mkt_en": "Last To Happen: Goal",
                "mkt_cs": "Dernier Événement: But",
                "prob": 18.5,
                "est_odds": 11.00,
                "reason": f"انفجار ضغط في الدقائق القاتلة ({sot} تسديدات مؤطرة و {corners} ركنيات)"
            }

        if not pick or self._is_already_sent(pick["id"]):
            return False

        cap = (
            f"{pick['mkt_ar']}\n"
            f"🏆 {league} | ⏱️ الدقيقة {minute}' ({h_score}-{a_score})\n"
            f"⚽ {home} 🆚 {away}\n"
            f"📈 الأودز المستهدف: ~{pick['est_odds']} | الاحتمال: {pick['prob']}%\n"
            f"🧠 التحليل: {pick['reason']}\n"
            f"🎰 Linebet: {pick['mkt_en']}"
        )
        card_gen.create_and_send_card({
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
                "cotesport_name": pick["mkt_cs"]
            }
        }, cap)
        self._mark_sent(pick["id"])
        DailyQuantAuditor().log_pick(
            pick["id"], home, away, league,
            pick["mkt_ar"], pick["mkt_en"], h_logo, a_logo
        )
        return True


