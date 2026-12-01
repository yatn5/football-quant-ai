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
        self.espn_base = "".join(["https://", "site", ".", "api", ".", "espn", ".", "com", "/apis/site/v2/sports/", "soccer/"])
        self.tg_base = "".join(["https://", "api.telegram.org", "/bot"])
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        self.leagues = [
            "all",
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "ned.1", "por.1", "bel.1", "tur.1", "eng.2",
            "esp.2", "ita.2", "ger.2", "fra.2", "sco.1",
            "gre.1", "aut.1", "sui.1", "rus.1", "den.1",
            "swe.1", "nor.1", "uefa.champions", "uefa.europa", "uefa.europa.conf",
            "aus.1", "jpn.1", "kor.1", "chn.1", "ind.1", "tha.1",
            "ksa.1", "uae.1", "qat.1", "afc.champions", "afc.cup",
            "usa.1", "mex.1", "bra.1", "arg.1", "col.1", "chi.1",
            "egy.1", "alg.1", "mar.1", "tun.1", "caf.champions", "caf.confed"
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
                        momentum_boost = 1.30
                        momentum_note = f"⚡ انفجار زخم لحظي (+{int(d_shots)} تسديدات، +{int(d_corners)} ركنيات في {elapsed}د)"
                    elif d_shots == 0 and d_corners == 0 and elapsed >= 10:
                        momentum_boost = 0.72
                        momentum_note = "🧊 هدوء تكتيكي وانخفاض في الإيقاع"

                        last_recorded_min = next(iter(row), 0)
            if not row or (minute - last_recorded_min) >= 8:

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

    def _estimate_optimal_entry_minute(self, current_min, best_prob):
        implied_fair_odds = round(100.0 / max(1.0, best_prob), 2)
        if implied_fair_odds >= 1.48 or current_min >= 68 or (22 <= current_min <= 44) or current_min >= 85:
            return "✅ السعر جاهز للدخول الفوري الآن (>= 1.50)"
        mins_to_wait = int(min(15, max(4, round(((1.52 - implied_fair_odds) / 0.09) * 5))))
        target_min = min(88, current_min + mins_to_wait)
        return f"⏱️ الدقيقة الذهبية للسعر: انتظر حتى الدقيقة {target_min}' ليصل السعر إلى >= 1.50"

    def compute_dynamic_live_probabilities(self, minute, h_score, a_score, stats, red_cards=0, momentum_boost=1.0):
        mins_left = max(2.0, 95.0 - minute)
        time_fraction = mins_left / 90.0

        total_shots = stats["h_shots"] + stats["a_shots"]
        sot = stats["h_sot"] + stats["a_sot"]
        corners = stats["h_corners"] + stats["a_corners"]
        fouls = stats["h_fouls"] + stats["a_fouls"]
        yellows = stats["h_yellow"] + stats["a_yellow"]

        live_xg_so_far = (sot * 0.31) + ((total_shots - sot) * 0.06) + (corners * 0.035)
        live_xg_per_min = live_xg_so_far / max(1.0, float(minute))

        goal_diff = abs(h_score - a_score)
        cur_goals = h_score + a_score
        state_boost = 1.0 * momentum_boost

        if red_cards > 0:
            state_boost *= 1.32
        if minute >= 65 and goal_diff == 1:
            state_boost *= 1.26
        elif minute >= 70 and goal_diff == 0 and live_xg_per_min >= 0.023:
            state_boost *= 1.20
        elif minute >= 62 and goal_diff == 0 and live_xg_per_min < 0.012:
            state_boost *= 0.68
        if 80 <= minute <= 93 and goal_diff <= 1 and live_xg_per_min >= 0.022:
            state_boost *= 1.32

        rem_xg = max(0.05, (live_xg_per_min * 90.0) * time_fraction * state_boost)

        # رصد تناقض الشوطين: شوط أول شحيح مع ضغط عالٍ -> انفجار الشوط الثاني
        half_scenario_note = ""
        if 38 <= minute <= 55 and cur_goals <= 1 and (sot >= 3 or total_shots >= 9):
            rem_xg *= 1.24
            half_scenario_note = "🔥 مؤشر انفجار الشوط الثاني بعد شوط أول شحيح بالفرص"
        elif minute >= 46 and cur_goals >= 3 and goal_diff >= 2 and momentum_boost <= 0.85:
            rem_xg *= 0.65
            half_scenario_note = "🔒 مؤشر هدوء الشوط الثاني بعد مهرجان أهداف مبكر"

        prob_0_more = round(poisson.pmf(0, rem_xg) * 100, 1)
        prob_1_plus_more = round((1.0 - poisson.pmf(0, rem_xg)) * 100, 1)
        prob_2_plus_more = round((1.0 - poisson.cdf(1, rem_xg)) * 100, 1)

        candidates = []       
        # 1. الركنيات الحية طوال المباراة حتى اللحظة الأخيرة (د10 إلى د93)
        rem_corners = round((corners / max(1.0, float(minute))) * mins_left * (1.28 if goal_diff <= 1 else 0.90) * momentum_boost, 1)
        if 10 <= minute <= 93:
            if corners >= 3 and rem_corners >= 3.2 and goal_diff <= 1:
                target_c = int(min(17.5, corners + rem_corners) - 0.2) + 0.5
                candidates.append({
                    "mkt_ar": f"🚩 ركنيات حية (د{minute}'): أكثر من {target_c} ركنية (Over {target_c})",
                    "linebet": f"Corners - Total Over {target_c}",
                    "cotesport": f"Total Corners +{target_c}",
                    "prob": min(83.0, round(68.0 + rem_corners * 2.2, 1)),
                    "value_weight": 1.18
                })
            elif corners <= 5 and minute >= 58 and rem_corners <= 1.7:
                under_c = int(corners + 2.5) + 0.5
                candidates.append({
                    "mkt_ar": f"🛡️ ركنيات حية (د{minute}'): أقل من {under_c} ركنية (Under {under_c})",
                    "linebet": f"Corners - Total Under {under_c}",
                    "cotesport": f"Total Corners -{under_c}",
                    "prob": 75.0,
                    "value_weight": 1.10
                })

        # 2. البطاقات الحية طوال المباراة حتى صافرة النهاية (د12 إلى د94)
        rem_cards = round((fouls / max(1.0, float(minute))) * mins_left * 0.21 * (1.42 if goal_diff <= 1 else 0.85), 1)
        if 12 <= minute <= 94:
            if fouls >= 7 and rem_cards >= 1.8 and goal_diff <= 1:
                target_y = max(2.5, min(9.5, int(yellows + rem_cards) + 0.5))
                candidates.append({
                    "mkt_ar": f"🟨 بطاقات حية (د{minute}'): أكثر من {target_y} بطاقة (Over {target_y})",
                    "linebet": f"Yellow Cards - Total Over {target_y}",
                    "cotesport": f"Total Cartons +{target_y}",
                    "prob": min(84.0, round(68.0 + rem_cards * 3.5, 1)),
                    "value_weight": 1.20
                })
            elif yellows <= 1 and fouls <= 11 and minute >= 62:
                under_y = int(yellows + 2.5) + 0.5
                candidates.append({
                    "mkt_ar": f"🕊️ بطاقات حية (د{minute}'): أقل من {under_y} بطاقة (Under {under_y})",
                    "linebet": f"Yellow Cards - Total Under {under_y}",
                    "cotesport": f"Total Cartons -{under_y}",
                    "prob": 74.0,
                    "value_weight": 1.08
                })

        # 3. الأهداف الحية (لا تُرسل إلا إذا كانت قيمتها السعرية > 1.50)
        next_line = cur_goals + 0.5
        asian_line = cur_goals + 1.0

        est_odds_1_goal = round((100.0 / max(10.0, min(65.0, prob_1_plus_more * (mins_left / 45.0)))) * 0.94, 2)
        if 20 <= minute <= 91 and prob_1_plus_more >= 70.0 and est_odds_1_goal > 1.50 and (sot >= 4 or total_shots >= 11):
            candidates.append({
                "mkt_ar": f"🔥 هدف حي ذو قيمة (د{minute}' | أودز ~{est_odds_1_goal}): أكثر من {next_line} هدف (Over {next_line})",
                "linebet": f"Total Over {next_line}",
                "cotesport": f"Plus de {next_line} Buts",
                "prob": min(85.0, prob_1_plus_more),
                "value_weight": 1.15
            })

        # قناص الدقائق الأخيرة (فوق الدقيقة 75): السعر > 1.65 تلقائياً مع الزخم الهجومي
        if 75 <= minute <= 91 and goal_diff <= 1 and momentum_boost >= 1.15 and (sot >= 5 or total_shots >= 13):
            late_odds = round(1.55 + ((minute - 75) * 0.05), 2)
            late_prob = min(78.0, round(62.0 + (momentum_boost - 1.0) * 35.0, 1))
            candidates.append({
                "mkt_ar": f"⚡ قناص الدقائق الأخيرة (د{minute}' | أودز ~{late_odds}): أكثر من {next_line} هدف (Over {next_line})",
                "linebet": f"Total Over {next_line}",
                "cotesport": f"Plus de {next_line} Buts",
                "prob": late_prob,
                "value_weight": 1.22
            })

        if 25 <= minute <= 68 and prob_2_plus_more >= 66.0 and sot >= 5:
            candidates.append({
                "mkt_ar": f"🛡️ خط آسيوي حي (د{minute}'): أكثر من {asian_line} هدف (Asian Over {asian_line})",
                "linebet": f"Asian Total Over {asian_line}",
                "cotesport": f"Plus de {asian_line} Buts (Asiatique)",
                "prob": min(83.0, round(prob_2_plus_more + 6.0, 1)),
                "value_weight": 1.16
            })

        if 55 <= minute <= 88 and prob_0_more >= 73.0 and total_shots <= 9 and sot <= 2 and momentum_boost <= 0.95:
            candidates.append({
                "mkt_ar": f"🔒 إغلاق تكتيكي (د{minute}'): أقل من {next_line} هدف (Under {next_line})",
                "linebet": f"Total Under {next_line}",
                "cotesport": f"Moins de {next_line} Buts",
                "prob": min(84.0, prob_0_more),
                "value_weight": 1.09
            })

        if not candidates:
            return {"best_mkt_ar": "", "best_prob": 0.0, "alpha_live": 0.0}

        candidates.sort(key=lambda x: x["prob"] * x.get("value_weight", 1.0), reverse=True)
        top = next(iter(candidates))
        alpha_live = round((top["prob"] / 100.0) * 1.65 * 2.1, 2)

        return {
            "rem_xg": round(rem_xg, 2),
            "prob_0_more": prob_0_more,
            "prob_next_goal": prob_1_plus_more,
            "best_mkt_ar": top["mkt_ar"],
            "best_mkt_en": top["linebet"],
            "best_mkt_cs": top["cotesport"],
            "best_prob": top["prob"],
            "alpha_live": alpha_live,
            "half_note": half_scenario_note
        }

    def get_ai_tactical_verdict(self, match_info, quant):
        if not self.client:
            return f"احتمال هدف قادم: {quant['prob_next_goal']}% | إغلاق النتيجة: {quant['prob_0_more']}%."
        prompt = f"أنت محلل كمي مباشر. المباراة {match_info['home']} ({match_info['h_score']}-{match_info['a_score']}) {match_info['away']} د{match_info['minute']}. السوق: {quant['best_mkt_ar']} ({quant['best_prob']}%). اكتب سطرين بالعربية يوضحان السيناريو التكتيكي."
        try:
            res = self.client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            return res.text.strip()
        except Exception:
            return f"إيقاع الملعب يدعم خيار {quant['best_mkt_ar']} باحتمال {quant['best_prob']}%."

    def run_live_scan(self):
        print("⚡ Starting Live In-Play Quant Scan...")
        seen_events = set()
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
                    ev_id = str(ev.get("id", ""))
                    if ev_id in seen_events:
                        continue
                    seen_events.add(ev_id)

                    clock = str(status.get("displayClock", "0'"))
                    base_clock = clock.split("+").pop(0)
                    minute_digits = re.sub(r'\D', '', base_clock)
                    minute = int(minute_digits) if minute_digits else 0
                    if "+" in clock:
                        minute = 90 + int(re.sub(r'\D', '', clock.split("+").pop(-1)) or 1)

                    if minute < 10 or minute > 94:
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

                    if not quant.get("best_mkt_ar") or quant.get("best_prob", 0) < 64.0:
                        continue

                    match_info = {
                        "league": league_name, "home": h_name, "away": a_name,
                        "h_score": h_score, "a_score": a_score, "minute": minute,
                        "formations": formations, "red_cards": red_cards, "momentum_note": mom_note,
                        "shots": int(tot_sh), "sot": int(tot_sot), "corners": int(tot_cor),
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
            half_line = f"{t_q['half_note']}\n" if t_q.get("half_note") else ""
            entry_timing = self._estimate_optimal_entry_minute(t_inf["minute"], t_q["best_prob"])
            live_summary = (
                f"⚡ اقتناص ثغرة مباشرة (الدقيقة {t_inf['minute']}')\n"
                f"🏆 {t_inf['league']}\n"
                f"⚽ {t_inf['home']} ({t_inf['h_score']}) 🆚 ({t_inf['a_score']}) {t_inf['away']}\n"
                f"{mom_line}{half_line}{entry_timing}\n"
                f"🎯 السوق: {t_q['best_mkt_ar']} (احتمال {t_q['best_prob']}%)\n"
                f"🎰 Linebet: {t_q['best_mkt_en']} | 🇲🇦 Côté Sport: {t_q['best_mkt_cs']}\n"
                f"🧠 {item['ai']}\n"
                f"⚠️ شرط الدخول: العبها إذا السعر المباشر >= 1.50"
            )
            try:
                self.card_gen.create_and_send_card({
                    "league": f"LIVE {t_inf['minute']}' | {t_inf['league']}",
                    "kickoff": f"SCORE {t_inf['h_score']}-{t_inf['a_score']}",
                    "home": t_inf["home"], "away": t_inf["away"],
                    "top_market": {
                        "linebet_name": t_q["best_mkt_en"], "posterior_prob": t_q["best_prob"],
                        "alpha_score": t_q["alpha_live"], "min_odds": 1.50, "cotesport_name": t_q["best_mkt_cs"]
                    }
                }, live_summary)
                conn.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (live_key,))
                conn.commit()
                DailyQuantAuditor().log_pick(live_key, t_inf["home"], t_inf["away"], t_inf["league"], t_q["best_mkt_ar"], t_q["best_mkt_en"])
            except Exception as card_err:
                print("Live card warning:", card_err)
        conn.close()


