import os
import sqlite3
import re
import math
import requests
from daily_auditor import DailyQuantAuditor
from scipy.stats import poisson
from google import genai
from visual_card_generator import QuantVisualCardGenerator

def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

GEMINI_KEY = clean_secret("GEMINI_KEY")
TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")

class AdaptiveLiveQuantEngine:
    def __init__(self):
        self.client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.espn_base = "".join(["https://", "site.api.", "espn.com", "/apis/site/v2/sports/soccer/"])
        self.tg_base = "".join(["https://", "api.", "telegram.org", "/bot"])
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        self.leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "ned.1", "por.1", "bel.1", "tur.1", "eng.2",
            "esp.2", "ita.2", "ger.2", "fra.2", "uefa.champions",
            "uefa.europa", "uefa.europa.conf", "mex.1", "bra.1", "arg.1", "usa.1",
            "afc.champions", "afc.cup", "caf.champions", "caf.confed",
            "ksa.1", "egy.1", "alg.1", "mar.1", "fifa.world.u17"
        ]

    def send_telegram_msg(self, text):
        if not TG_TOKEN or not TG_CHAT_ID:
            return
        url = f"{self.tg_base}{TG_TOKEN}/sendMessage"
        for i in range(0, len(text), 3800):
            requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text[i:i + 3800]}, timeout=15)

    def _extract_stat(self, stats_list, stat_name):
        for s in stats_list:
            if s.get("name") == stat_name:
                try:
                    return float(s.get("displayValue", 0))
                except Exception:
                    return 0.0
        return 0.0

    def _measure_10min_momentum(self, event_id, minute, total_shots, sot, corners):
        try:
            conn = sqlite3.connect("sent_matches.db")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS live_snapshots (
                    event_id TEXT PRIMARY KEY,
                    last_min INTEGER,
                    shots INTEGER,
                    sot INTEGER,
                    corners INTEGER
                )
            """)
            row = conn.execute(
                "SELECT last_min, shots, sot, corners FROM live_snapshots WHERE event_id = ?",
                (str(event_id),)
            ).fetchone()

            momentum_boost = 1.0
            momentum_note = ""

            if row:
                prev_min, prev_shots, prev_sot, prev_corners = row
                elapsed = minute - prev_min
                if 5 <= elapsed <= 20:
                    d_shots = total_shots - prev_shots
                    d_sot = sot - prev_sot
                    d_corners = corners - prev_corners
                    if d_shots >= 4 or (d_sot >= 2 and d_corners >= 2) or d_corners >= 3:
                        momentum_boost = 1.28
                        momentum_note = f"⚡ انفجار زخم لحظي (+{int(d_shots)} تسديدات، +{int(d_corners)} ركنيات في {elapsed}د)"
                    elif d_shots == 0 and d_corners == 0 and elapsed >= 12:
                        momentum_boost = 0.78

            if not row or (minute - row[0]) >= 8:
                conn.execute(
                    "INSERT OR REPLACE INTO live_snapshots VALUES (?, ?, ?, ?, ?)",
                    (str(event_id), int(minute), int(total_shots), int(sot), int(corners))
                )
                conn.commit()
            conn.close()
            return momentum_boost, momentum_note
        except Exception:
            return 1.0, ""

    def _fetch_match_lineups_and_events(self, league_code, event_id):
        try:
            url = f"{self.espn_base}{league_code}/summary?event={event_id}"
            r = requests.get(url, headers=self.headers, timeout=6)
            if r.status_code != 200:
                return "التشكيلة القياسية نشطة", 0
            data = r.json()
            rosters = data.get("rosters") or []
            formations = []
            red_cards = 0
            for team_r in rosters:
                t_name = team_r.get("team", {}).get("abbreviation", "")
                form = team_r.get("formation", "")
                if form:
                    formations.append(f"{t_name} ({form})")
                for player in team_r.get("roster") or []:
                    if player.get("redCards", 0) or any(c.get("redCard") for c in (player.get("plays") or [])):
                        red_cards += 1
            form_str = " vs ".join(formations) if formations else "تكتيك متوازن في الملعب"
            return form_str, red_cards
        except Exception:
            return "تكتيك متوازن في الملعب", 0

    def _estimate_optimal_entry_minute(self, current_min, best_prob, current_score_sum):
        implied_fair_odds = round(100.0 / max(1.0, best_prob), 2)
        if implied_fair_odds >= 1.48 or current_min >= 66 or (18 <= current_min <= 34):
            return "✅ السعر جاهز للدخول الفوري الآن (>= 1.50)"
        mins_to_wait = int(min(20, max(5, round(((1.52 - implied_fair_odds) / 0.09) * 5))))
        target_min = min(78, current_min + mins_to_wait)
        return f"⏱️ الدقيقة الذهبية للسعر: انتظر حتى الدقيقة {target_min}' ليصل السعر إلى >= 1.50"

    def compute_dynamic_live_probabilities(self, minute, h_score, a_score, stats, red_cards=0, momentum_boost=1.0):
        mins_left = max(1.0, 94.0 - minute)
        time_fraction = mins_left / 90.0

        total_shots = stats["h_shots"] + stats["a_shots"]
        sot = stats["h_sot"] + stats["a_sot"]
        corners = stats["h_corners"] + stats["a_corners"]
        fouls = stats["h_fouls"] + stats["a_fouls"]
        yellows = stats["h_yellow"] + stats["a_yellow"]

        live_xg_so_far = (sot * 0.30) + ((total_shots - sot) * 0.06) + (corners * 0.035)
        live_xg_per_min = live_xg_so_far / max(1.0, float(minute))

        goal_diff = abs(h_score - a_score)
        state_boost = 1.0 * momentum_boost
        if red_cards > 0:
            state_boost *= 1.32
        if minute >= 65 and goal_diff == 1:
            state_boost *= 1.25
        elif minute >= 70 and goal_diff == 0 and live_xg_per_min >= 0.024:
            state_boost *= 1.18
        elif minute >= 65 and goal_diff == 0 and live_xg_per_min < 0.012:
            state_boost *= 0.70
        if 78 <= minute <= 86 and goal_diff == 1:
            state_boost *= 1.30

        rem_xg = max(0.05, (live_xg_per_min * 90.0) * time_fraction * state_boost)
        if h_score == 0 and a_score == 0 and minute >= 45:
            rem_xg *= 0.86

        prob_0_more = round(poisson.pmf(0, rem_xg) * 100, 1)
        prob_next_goal = round(100.0 - prob_0_more, 1)

        rem_corners = round((corners / max(1.0, float(minute))) * mins_left * (1.20 if goal_diff == 1 else 1.0) * momentum_boost, 1)
        rem_cards = round((fouls / max(1.0, float(minute))) * mins_left * 0.17 * (1.30 if minute >= 60 else 1.0), 1)

        cur_goals = h_score + a_score
        best_mkt_ar = ""
        best_mkt_en = ""
        best_prob = 0.0

        # 1. قناص الشوط الأول الحي (هدف مبكر 1-0 أو 0-1 مع ضغط هجومي قبل الدقيقة 33)
        if 12 <= minute <= 33 and cur_goals == 1 and (total_shots >= 4 or sot >= 2):
            ht_mins_left = max(4.0, 47.0 - minute)
            ht_rem_xg = max(0.35, live_xg_per_min * ht_mins_left * 1.25 * momentum_boost)
            p_1h_goal = round((1.0 - poisson.pmf(0, ht_rem_xg)) * 100, 1)
            if p_1h_goal >= 64.0:
                best_mkt_ar = "⚡ الشوط الأول: أكثر من 1.5 هدف (1H Over 1.5)"
                best_mkt_en = "1st Half - Total Over 1.5"
                best_prob = min(82.0, p_1h_goal)

        # 2. أهداف المباراة الكاملة (Over / Under)
        if not best_mkt_ar:
            if prob_next_goal >= 66.0 and 50 <= minute <= 82:
                best_mkt_ar = f"⚽ هدف قادم في المباراة (Over {cur_goals + 0.5})"
                best_mkt_en = f"Live Over {cur_goals + 0.5} Goals"
                best_prob = min(84.0, prob_next_goal)
            elif prob_0_more >= 66.0 and 64 <= minute <= 84 and total_shots <= 10:
                best_mkt_ar = f"🔒 إغلاق المباراة: أقل من {cur_goals + 0.5} هدف (Under {cur_goals + 0.5})"
                best_mkt_en = f"Live Under {cur_goals + 0.5} Goals"
                best_prob = min(82.0, prob_0_more)

        # 3. الركنيات الديناميكية (Over في الضغط العالي / Under في المباريات المغلقة)
        if not best_mkt_ar and minute >= 42:
            if rem_corners >= 3.4:
                capped_total = min(13.5, corners + rem_corners)
                target_c = int(capped_total - 0.5) + 0.5
                best_mkt_ar = f"🚩 ركنيات حية: أكثر من {target_c} ركنية"
                best_mkt_en = f"Live Corners Over {target_c}"
                best_prob = min(76.0, round(62.0 + rem_corners * 2.0, 1))
            elif corners <= 4 and minute >= 58 and rem_corners <= 1.8:
                under_c = int(corners + 2.5) + 0.5
                best_mkt_ar = f"🛡️ ركنيات حية: أقل من {under_c} ركنية"
                best_mkt_en = f"Live Corners Under {under_c}"
                best_prob = 71.5

        # 4. البطاقات الديناميكية (Over في التوتر العالي / Under في المباريات النظيفة)
        if not best_mkt_ar and minute >= 45:
            if fouls >= 15 and rem_cards >= 1.8:
                target_y = max(2.5, min(6.5, int(yellows + rem_cards - 0.2) + 0.5))
                best_mkt_ar = f"🟨 بطاقات حية: أكثر من {target_y} بطاقة"
                best_mkt_en = f"Live Cards Over {target_y}"
                best_prob = min(77.0, round(61.0 + rem_cards * 3.2, 1))
            elif yellows <= 1 and fouls <= 11 and minute >= 62:
                under_y = int(yellows + 2.5) + 0.5
                                best_mkt_ar = f"🕊️ بطاقات حية: أقل من {under_y} بطاقة"
                best_mkt_en = f"Live Cards Under {under_y}"
                best_prob = 70.0

        alpha_live = round((best_prob / 100.0) * 1.65 * 2.1, 2)

        return {
            "rem_xg": round(rem_xg, 2),
            "prob_0_more": prob_0_more,
            "prob_next_goal": prob_next_goal,
            "exp_final_corners": round(corners + rem_corners, 1),
            "exp_final_cards": round(yellows + rem_cards, 1),
            "best_mkt_ar": best_mkt_ar,
            "best_mkt_en": best_mkt_en,
            "best_prob": best_prob,
            "alpha_live": alpha_live
        }

    def get_ai_tactical_verdict(self, match_info, quant):
        if not self.client:
            return f"احتمال هدف قادم: {quant['prob_next_goal']}% | إغلاق النتيجة: {quant['prob_0_more']}%."
        prompt = f"""
        أنت محلل كمي محترف للمباريات الحية (Live In-Play Quant).
        - المباراة: {match_info['home']} ({match_info['h_score']}) ضد ({match_info['a_score']}) {match_info['away']} ({match_info['league']})
        - الدقيقة: {match_info['minute']}' | الخطط: {match_info['formations']} | طرد: {match_info['red_cards']}
        - الزخم اللحظي: {match_info['momentum_note'] or 'إيقاع طبيعي'}
        - الإحصائيات: تسديدات ({match_info['shots']})، على المرمى ({match_info['sot']})، ركنيات ({match_info['corners']})، أخطاء ({match_info['fouls']})، بطاقات ({match_info['yellows']}).
        - السوق المرشح: {quant['best_mkt_ar']} (احتمال {quant['best_prob']}%)
        اكتب تحليلاً تكتيكياً دقيقاً في سطرين بالعربية يوضح سيناريو الدقائق المتبقية ولماذا تم اختيار هذا السوق بشرط سعر >= 1.50.
        """
        try:
            res = self.client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            return res.text.strip()
        except Exception:
            return f"إيقاع الملعب يدعم خيار {quant['best_mkt_ar']} باحتمال {quant['best_prob']}%."
                def run_live_scan(self):
        print("⚡ Starting Live In-Play Quant Scan...")
        analyzed_matches = []
        for lg in self.leagues:
            try:
                url = f"{self.espn_base}{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                league_name = next(iter(data.get("leagues") or []), {}).get("name", lg.upper())

                for ev in data.get("events") or []:
                    status = ev.get("status", {})
                    if status.get("type", {}).get("state") != "in":
                        continue

                    clock = status.get("displayClock", "0'")
                    minute_digits = re.sub(r'\D', '', clock.split("+"))
                    minute = int(minute_digits) if minute_digits else 0
                    if minute < 12 or minute > 86:
                        continue

                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                    if not home or not away:
                        continue

                    h_name = home.get("team", {}).get("displayName", "")
                    a_name = away.get("team", {}).get("displayName", "")
                    h_score = int(home.get("score", 0))
                    a_score = int(away.get("score", 0))

                    h_stats = home.get("statistics") or []
                    a_stats = away.get("statistics") or []
                    stats = {
                        "h_shots": self._extract_stat(h_stats, "totalShots"),
                        "a_shots": self._extract_stat(a_stats, "totalShots"),
                        "h_sot": self._extract_stat(h_stats, "shotsOnTarget"),
                        "a_sot": self._extract_stat(a_stats, "shotsOnTarget"),
                        "h_corners": self._extract_stat(h_stats, "wonCorners"),
                        "a_corners": self._extract_stat(a_stats, "wonCorners"),
                        "h_fouls": self._extract_stat(h_stats, "foulsCommitted"),
                        "a_fouls": self._extract_stat(a_stats, "foulsCommitted"),
                        "h_yellow": self._extract_stat(h_stats, "yellowCards"),
                        "a_yellow": self._extract_stat(a_stats, "yellowCards"),
                    }

                    tot_sh = stats["h_shots"] + stats["a_shots"]
                    tot_sot = stats["h_sot"] + stats["a_sot"]
                    tot_cor = stats["h_corners"] + stats["a_corners"]
                    mom_boost, mom_note = self._measure_10min_momentum(ev.get("id"), minute, tot_sh, tot_sot, tot_cor)

                    formations, red_cards = self._fetch_match_lineups_and_events(lg, ev.get("id"))
                    quant = self.compute_dynamic_live_probabilities(minute, h_score, a_score, stats, red_cards, mom_boost)

                    if not quant["best_mkt_ar"] or quant["best_prob"] < 64.0:
                        continue

                    match_info = {
                        "league": league_name,
                        "home": h_name,
                        "away": a_name,
                        "h_score": h_score,
                        "a_score": a_score,
                        "minute": minute,
                        "formations": formations,
                        "red_cards": red_cards,
                        "momentum_note": mom_note,
                        "shots": int(tot_sh),
                        "sot": int(tot_sot),
                        "corners": int(tot_cor),
                        "fouls": int(stats["h_fouls"] + stats["a_fouls"]),
                        "yellows": int(stats["h_yellow"] + stats["a_yellow"])
                    }
                    ai_analysis = self.get_ai_tactical_verdict(match_info, quant)
                    analyzed_matches.append({"info": match_info, "quant": quant, "ai": ai_analysis})
            except Exception as e:
                print(f"Live scan warning in {lg}: {e}")
                continue

        if not analyzed_matches:
            print("No live high-edge matches currently.")
            return

        analyzed_matches.sort(key=lambda x: x["quant"]["alpha_live"], reverse=True)

        conn = sqlite3.connect("sent_matches.db")
        conn.execute("CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)")

        for item in analyzed_matches:
            t_inf, t_q = item["info"], item["quant"]
            live_key = f"LIVE_{t_inf['home']}_{t_inf['away']}_{t_q['best_mkt_en']}"
            if conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (live_key,)).fetchone():
                continue

            mom_line = f"{t_inf['momentum_note']}\n" if t_inf["momentum_note"] else ""
            entry_timing = self._estimate_optimal_entry_minute(t_inf["minute"], t_q["best_prob"], t_inf["h_score"] + t_inf["a_score"])
            live_summary = (
                f"⚡ اقتناص ثغرة مباشرة (الدقيقة {t_inf['minute']}')\n"
                f"🏆 {t_inf['league']}\n"
                f"⚽ {t_inf['home']} ({t_inf['h_score']}) 🆚 ({t_inf['a_score']}) {t_inf['away']}\n"
                f"{mom_line}"
                f"{entry_timing}\n"
                f"🎯 السوق: {t_q['best_mkt_ar']} (احتمال {t_q['best_prob']}%)\n"
                f"🧠 {item['ai']}\n"
                f"⚠️ شرط الدخول: العبها إذا السعر المباشر >= 1.50"
            )
            try:
                self.card_gen.create_and_send_card({
                    "league": f"LIVE {t_inf['minute']}' | {t_inf['league']}",
                    "kickoff": f"SCORE {t_inf['h_score']}-{t_inf['a_score']}",
                    "home": t_inf["home"],
                    "away": t_inf["away"],
                    "top_market": {
                        "linebet_name": t_q["best_mkt_en"],
                        "posterior_prob": t_q["best_prob"],
                        "alpha_score": t_q["alpha_live"],
                        "min_odds": 1.50,
                        "cotesport_name": "LIVE IN-PLAY"
                    }
                }, live_summary)
                conn.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (live_key,))
                conn.commit()
                DailyQuantAuditor().log_pick(live_key, t_inf["home"], t_inf["away"], t_inf["league"], t_q["best_mkt_ar"], t_q["best_mkt_en"])
            except Exception as card_err:
                print("Live card warning:", card_err)
        conn.close()


