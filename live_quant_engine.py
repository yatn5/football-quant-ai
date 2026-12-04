import os
import sqlite3
import re
import math
import requests
from datetime import datetime, timezone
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
        import base64
        self.espn_base = base64.b64decode("aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg==").decode()
        self.logo_cdn = base64.b64decode("aHR0cHM6Ly9hLmVzcG5jZG4uY29tL2kvdGVhbWxvZ29zL3NvY2Nlci81MDA=").decode()
        self.tg_base = base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3JnL2JvdA==").decode() + TG_TOKEN
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        # الدوريات المحددة أولاً لالتقاط الاسم الرسمي ومنع ALL
        self.leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "uefa.champions", "uefa.europa", "uefa.europa.conf",
            "ned.1", "ned.cup", "por.1", "bel.1", "tur.1",
            "eng.2", "eng.3", "eng.4", "eng.fa", "eng.league_cup", "eng.trophy",
            "esp.2", "esp.copa_del_rey", "ita.2", "ita.coppa_italia",
            "ger.2", "ger.dfb_pokal", "fra.2", "fra.coupe_de_france", "sco.1",
            "gre.1", "aut.1", "sui.1", "den.1", "swe.1", "nor.1",
            "aus.1", "jpn.1", "kor.1", "chn.1", "ind.1", "tha.1",
            "ksa.1", "uae.1", "qat.1", "afc.champions", "afc.cup",
            "usa.1", "mex.1", "bra.1", "arg.1", "col.1", "chi.1", "par.1",
            "egy.1", "alg.1", "mar.1", "tun.1", "caf.champions", "caf.confed",
            "all"
        ]

    def _build_valid_logo(self, team_obj):
        if not team_obj:
            return ""
        logo = str(team_obj.get("logo") or "")
        if logo.startswith("http"):
            return logo
        t_id = str(team_obj.get("id") or "").strip()
        if t_id.isdigit():
            return f"{self.logo_cdn}/{t_id}.png"
        return ""

    def _resolve_real_league_name(self, ev, lg_code, default_name):
        name = str(default_name or "").strip()
        if lg_code != "all" and name.upper() != "ALL":
            if "brazil" in name.lower():
                return "Brazil Série A"
            return name[:28]

        season_slug = str(ev.get("season", {}).get("slug", "")).replace("-", " ").title()
        if season_slug and len(season_slug) > 3 and season_slug.upper() != "ALL":
            return season_slug[:28]

        comp = next(iter(ev.get("competitions") or []), {})
        notes = comp.get("notes") or []
        if notes and notes[0].get("headline"):
            return str(notes[0]["headline"])[:28]

        for link in (ev.get("links") or []):
            href = str(link.get("href") or "")
            if "/soccer/" in href:
                parts = href.split("/soccer/")[1].split("/")
                if parts and parts[0] not in ("match", "game", "all"):
                    return parts[0].replace("-", " ").title()[:28]
        return "International / Cup"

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
            d_shots, d_sot, d_corners = 0, 0, 0

            if row:
                prev_min, prev_shots, prev_sot, prev_corners = row
                elapsed = minute - prev_min
                if 5 <= elapsed <= 20:
                    d_shots = max(0, total_shots - prev_shots)
                    d_sot = max(0, sot - prev_sot)
                    d_corners = max(0, corners - prev_corners)
                    if d_shots >= 4 or (d_sot >= 2 and d_corners >= 2) or d_corners >= 3:
                        momentum_boost = 1.28
                        momentum_note = f"⚡ انفجار زخم (+{int(d_shots)} تسديدات، +{int(d_corners)} ركنيات في {elapsed}د)"
                    elif d_shots == 0 and d_corners == 0 and elapsed >= 10:
                        momentum_boost = 0.72
                        momentum_note = "🧊 هدوء تكتيكي وانخفاض في الإيقاع"

            last_recorded_min = row[0] if row else 0
            if not row or (minute - last_recorded_min) >= 8:
                conn.execute(
                    "INSERT OR REPLACE INTO live_snapshots VALUES (?, ?, ?, ?, ?)",
                    (str(event_id), int(minute), int(total_shots), int(sot), int(corners))
                )
                conn.commit()
            conn.close()
            return momentum_boost, momentum_note, {"d_shots": d_shots, "d_sot": d_sot, "d_corners": d_corners}
        except Exception:
            return 1.0, "", {"d_shots": 0, "d_sot": 0, "d_corners": 0}

    def _fetch_match_lineups_and_events(self, league_code, event_id):
        try:
            url = f"{self.espn_base}/{league_code}/summary?event={event_id}"
            r = requests.get(url, headers=self.headers, timeout=6)
            if r.status_code != 200:
                return "تكتيك متوازن", 0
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
            form_str = " vs ".join(formations) if formations else "تكتيك متوازن"
            return form_str, red_cards
        except Exception:
            return "تكتيك متوازن", 0
    def compute_dynamic_live_probabilities(self, minute, h_score, a_score, stats, red_cards=0, momentum_boost=1.0, delta=None):
        # الإغلاق التام قبل الدقيقة 30 وبعد الدقيقة 85
        if minute < 30 or minute > 85:
            return {"best_mkt_ar": "", "best_prob": 0.0, "alpha_live": 0.0}

        delta = delta or {"d_shots": 0, "d_sot": 0, "d_corners": 0}
        mins_left = max(5.0, 93.0 - minute)
        time_fraction = mins_left / 90.0

        total_shots = stats["h_shots"] + stats["a_shots"]
        sot = stats["h_sot"] + stats["a_sot"]
        corners = stats["h_corners"] + stats["a_corners"]
        fouls = stats["h_fouls"] + stats["a_fouls"]
        yellows = stats["h_yellow"] + stats["a_yellow"]

        live_xg_so_far = (sot * 0.32) + ((total_shots - sot) * 0.06) + (corners * 0.035)
        live_xg_per_min = live_xg_so_far / max(1.0, float(minute))

        goal_diff = abs(h_score - a_score)
        cur_goals = h_score + a_score
        state_boost = 1.0 * momentum_boost

        if red_cards > 0:
            state_boost *= 1.30
        if minute >= 65 and goal_diff <= 1 and live_xg_per_min >= 0.022:
            state_boost *= 1.25
        elif minute >= 60 and goal_diff >= 2 and momentum_boost <= 0.85:
            state_boost *= 0.65

        rem_xg = max(0.05, (live_xg_per_min * 90.0) * time_fraction * state_boost)
        prob_0_more = round(poisson.pmf(0, rem_xg) * 100, 1)
        prob_1_plus_more = round((1.0 - poisson.pmf(0, rem_xg)) * 100, 1)
        prob_2_plus_more = round((1.0 - poisson.cdf(1, rem_xg)) * 100, 1)

        candidates = []
        is_late_sniper_window = (75 <= minute <= 85)

        # ---------------------------------------------------------
        # المرحلة 1: النطاق الذهبي القياسي (الدقيقة 30' إلى 74')
        # ---------------------------------------------------------
        if 30 <= minute <= 74:
            # 1. الأهداف الحية (Over / Asian Over / Under)
            next_line = cur_goals + 0.5
            asian_line = cur_goals + 1.0
            est_odds_1 = round((100.0 / max(12.0, min(64.0, prob_1_plus_more * (mins_left / 48.0)))) * 0.94, 2)

            if prob_1_plus_more >= 70.0 and est_odds_1 >= 1.50 and (sot >= 4 or total_shots >= 11):
                candidates.append({
                    "cat": "GOALS",
                    "mkt_ar": f"🔥 هدف حي (د{minute}' | أودز ~{est_odds_1}): أكثر من {next_line} هدف",
                    "linebet": f"Total Over {next_line}",
                    "cotesport": f"Plus de {next_line} Buts",
                    "prob": min(85.0, prob_1_plus_more),
                    "est_odds": est_odds_1
                })

            if 30 <= minute <= 65 and prob_2_plus_more >= 70.0 and sot >= 5:
                candidates.append({
                    "cat": "GOALS",
                    "mkt_ar": f"🛡️ خط آسيوي حي (د{minute}'): أكثر من {asian_line} هدف",
                    "linebet": f"Asian Total Over {asian_line}",
                    "cotesport": f"Plus de {asian_line} Buts (Asiatique)",
                    "prob": min(84.0, prob_2_plus_more),
                    "est_odds": 1.55
                })

            if 55 <= minute <= 74 and prob_0_more >= 72.0 and total_shots <= 8 and sot <= 2 and momentum_boost <= 0.90:
                candidates.append({
                    "cat": "GOALS",
                    "mkt_ar": f"🔒 إغلاق أهداف (د{minute}'): أقل من {next_line} هدف",
                    "linebet": f"Total Under {next_line}",
                    "cotesport": f"Moins de {next_line} Buts",
                    "prob": min(84.0, prob_0_more),
                    "est_odds": 1.52
                })

            # 2. الركنيات الحية (سقف أقصى 12.5 لمنع الخطوط التعجيزية)
            rem_corners = round((corners / float(minute)) * mins_left * (1.22 if goal_diff <= 1 else 0.88) * momentum_boost, 1)
            if 35 <= minute <= 74 and corners >= 4 and rem_corners >= 3.0 and goal_diff <= 1:
                raw_target_c = int(corners + rem_corners - 0.5) + 0.5
                if raw_target_c <= 12.5:
                    prob_c = min(82.0, round(70.0 + (rem_corners - 3.0) * 3.0, 1))
                    candidates.append({
                        "cat": "CORNERS",
                        "mkt_ar": f"🚩 ركنيات حية (د{minute}'): أكثر من {raw_target_c} ركنية",
                        "linebet": f"Corners - Total Over {raw_target_c}",
                        "cotesport": f"Total Corners +{raw_target_c}",
                        "prob": prob_c,
                        "est_odds": 1.55
                    })
            elif 60 <= minute <= 74 and corners <= 5 and rem_corners <= 1.5 and delta["d_corners"] <= 1:
                under_c = int(corners + 2.5) + 0.5
                candidates.append({
                    "cat": "CORNERS",
                    "mkt_ar": f"🛡️ ركنيات حية (د{minute}'): أقل من {under_c} ركنية",
                    "linebet": f"Corners - Total Under {under_c}",
                    "cotesport": f"Total Corners -{under_c}",
                    "prob": 73.5,
                    "est_odds": 1.52
                })

            # 3. البطاقات الحية (بعد الدقيقة 45' وسقف أقصى 4.5)
            rem_cards = round((fouls / float(minute)) * mins_left * 0.19 * (1.35 if goal_diff <= 1 else 0.80), 1)
            if 45 <= minute <= 74 and fouls >= 12 and rem_cards >= 1.6 and goal_diff <= 1:
                target_y = max(2.5, min(4.5, int(yellows + rem_cards) + 0.5))
                if target_y > yellows:
                    prob_y = min(82.0, round(70.0 + (rem_cards - 1.5) * 4.0, 1))
                    candidates.append({
                        "cat": "CARDS",
                        "mkt_ar": f"🟨 بطاقات حية (د{minute}'): أكثر من {target_y} بطاقة",
                        "linebet": f"Yellow Cards - Total Over {target_y}",
                        "cotesport": f"Total Cartons +{target_y}",
                        "prob": prob_y,
                        "est_odds": 1.55
                    })
            elif 55 <= minute <= 72 and yellows <= 1 and fouls <= 13 and goal_diff >= 2:
                under_y = int(yellows + 1.5) + 0.5
                candidates.append({
                    "cat": "CARDS",
                    "mkt_ar": f"🕊️ بطاقات حية (د{minute}'): أقل من {under_y} بطاقة",
                    "linebet": f"Yellow Cards - Total Under {under_y}",
                    "cotesport": f"Total Cartons -{under_y}",
                    "prob": 73.0,
                    "est_odds": 1.52
                })

        # ---------------------------------------------------------
        # المرحلة 2: وضع القنص المتأخر (الدقيقة 75' إلى 85') — يقين عالٍ >= 72%
        # ---------------------------------------------------------
        elif is_late_sniper_window:
            next_line = cur_goals + 0.5
            sniper_odds = round(1.75 + ((minute - 75) * 0.06), 2)

            # أ) قنص هدف قاتل ذو قيمة عالية
            if goal_diff <= 1 and sot >= 5 and (momentum_boost >= 1.15 or delta["d_sot"] >= 2):
                sniper_prob = min(81.0, round(72.0 + (sot - 5) * 1.5 + (momentum_boost - 1.0) * 15.0, 1))
                candidates.append({
                    "cat": "GOALS",
                    "mkt_ar": f"⚡ قناص متأخر (د{minute}' | أودز ~{sniper_odds}): أكثر من {next_line} هدف",
                    "linebet": f"Total Over {next_line}",
                    "cotesport": f"Plus de {next_line} Buts",
                    "prob": sniper_prob,
                    "est_odds": sniper_odds
                })
            # ب) قنص إغلاق أهداف تام بعد الدقيقة 75'
            elif (goal_diff >= 3 or (cur_goals == 0 and sot == 0)) and delta["d_shots"] == 0:
                candidates.append({
                    "cat": "GOALS",
                    "mkt_ar": f"🔒 قناص إغلاق (د{minute}'): أقل من {next_line} هدف",
                    "linebet": f"Total Under {next_line}",
                    "cotesport": f"Moins de {next_line} Buts",
                    "prob": 76.0,
                    "est_odds": 1.50
                })

            # ج) قنص ركنية إضافية واحدة (+0.5) عند الحصار المتأخر
            if goal_diff <= 1 and delta["d_corners"] >= 2 and (corners + 0.5) <= 12.5:
                c_line = corners + 0.5
                candidates.append({
                    "cat": "CORNERS",
                    "mkt_ar": f"⚡ قناص ركنيات (د{minute}'): أكثر من {c_line} ركنية",
                    "linebet": f"Corners - Total Over {c_line}",
                    "cotesport": f"Total Corners +{c_line}",
                    "prob": 73.5,
                    "est_odds": 1.75
                })
            elif delta["d_corners"] == 0 and goal_diff >= 2:
                c_under = corners + 1.5
                candidates.append({
                    "cat": "CORNERS",
                    "mkt_ar": f"🛡️ قناص إغلاق ركنيات (د{minute}'): أقل من {c_under} ركنية",
                    "linebet": f"Corners - Total Under {c_under}",
                    "cotesport": f"Total Corners -{c_under}",
                    "prob": 74.0,
                    "est_odds": 1.52
                })

            # د) قنص بطاقة متأخرة (+0.5) عند التوتر الشديد
            if goal_diff <= 1 and fouls >= 22 and yellows >= 3 and (yellows + 0.5) <= 5.5:
                y_line = yellows + 0.5
                candidates.append({
                    "cat": "CARDS",
                    "mkt_ar": f"⚡ قناص بطاقات (د{minute}'): أكثر من {y_line} بطاقة",
                    "linebet": f"Yellow Cards - Total Over {y_line}",
                    "cotesport": f"Total Cartons +{y_line}",
                    "prob": 73.0,
                    "est_odds": 1.75
                })

        if not candidates:
            return {"best_mkt_ar": "", "best_prob": 0.0, "alpha_live": 0.0}

        candidates.sort(key=lambda x: (x["prob"], x["est_odds"]), reverse=True)
        top = candidates[0]
        if top["prob"] < 70.0 or top["est_odds"] < 1.50:
            return {"best_mkt_ar": "", "best_prob": 0.0, "alpha_live": 0.0}

        alpha_live = round((top["prob"] / 100.0) * top["est_odds"] * 2.1, 2)
        return {
            "cat": top["cat"],
            "best_mkt_ar": top["mkt_ar"],
            "best_mkt_en": top["linebet"],
            "best_mkt_cs": top["cotesport"],
            "best_prob": top["prob"],
            "min_odds": top["est_odds"],
            "alpha_live": alpha_live
        }

    def get_ai_tactical_verdict(self, match_info, quant):
        if not self.client:
            return f"تحليل هندسي مباشر: ثقة {quant['best_prob']}% عند الدقيقة {match_info['minute']}'."
        prompt = (
            f"أنت محلل كمي مباشر. المباراة {match_info['home']} ({match_info['h_score']}-{match_info['a_score']}) "
            f"{match_info['away']} د{match_info['minute']}. السوق: {quant['best_mkt_ar']} ({quant['best_prob']}%). "
            f"اكتب سطراً واحداً مركزاً بالعربية يوضح سبب القيمة الهندسية."
        )
        try:
            res = self.client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            return res.text.strip()
        except Exception:
            return f"إيقاع الملعب يدعم خيار {quant['best_mkt_ar']} باحتمال {quant['best_prob']}%."

    def run_live_scan(self):
        print("Starting Elite Live Radar Scan (Cap: 10 Diverse Games >= 70% Prob)...")
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_sent_registry (
                day_str TEXT, match_key TEXT, source_type TEXT, PRIMARY KEY (day_str, match_key)
            )
        """)

        live_rows = conn.execute(
            "SELECT source_type FROM daily_sent_registry WHERE day_str = ? AND source_type LIKE 'LIVE_%'",
            (today_str,)
        ).fetchall()
        total_live_today = len(live_rows)
        if total_live_today >= 10:
            print("Daily Live Radar Cap (10/10) already reached. Stopping live scan.")
            conn.close()
            return

        cat_counts = {"GOALS": 0, "CORNERS": 0, "CARDS": 0}
        for (st,) in live_rows:
            c_name = st.replace("LIVE_", "")
            if c_name in cat_counts:
                cat_counts[c_name] += 1
        cat_limits = {"GOALS": 4, "CORNERS": 3, "CARDS": 3}

        seen_events = set()
        analyzed_matches = []

        for lg in self.leagues:
            try:
                url = f"{self.espn_base}/{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                base_league = next(iter(data.get("leagues") or []), {}).get("name", lg.upper())

                for ev in data.get("events") or []:
                    if ev.get("status", {}).get("type", {}).get("state") != "in":
                        continue
                    ev_id = str(ev.get("id", ""))
                    if not ev_id or ev_id in seen_events:
                        continue
                    seen_events.add(ev_id)

                    clock = str(ev.get("status", {}).get("displayClock", "0'"))
                    base_clock = clock.split("+")[0]
                    minute_digits = re.sub(r'\D', '', base_clock)
                    minute = int(minute_digits) if minute_digits else 0
                    if "+" in clock:
                        minute = 90 + int(re.sub(r'\D', '', clock.split("+")[-1]) or 1)

                    if minute < 30 or minute > 85:
                        continue

                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                    if not home or not away:
                        continue

                    h_team = home.get("team", {})
                    a_team = away.get("team", {})
                    h_name = h_team.get("displayName", "")
                    a_name = a_team.get("displayName", "")
                    if not h_name or not a_name:
                        continue

                    pair_key = f"{h_name[:6].lower()}_{a_name[:6].lower()}"
                    if conn.execute(
                        "SELECT 1 FROM daily_sent_registry WHERE day_str = ? AND match_key = ?",
                        (today_str, pair_key)
                    ).fetchone():
                        continue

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

                    mom_boost, mom_note, delta = self._measure_10min_momentum(ev_id, minute, tot_sh, tot_sot, tot_cor)
                    formations, red_cards = self._fetch_match_lineups_and_events(lg, ev_id)
                    quant = self.compute_dynamic_live_probabilities(minute, h_score, a_score, stats, red_cards, mom_boost, delta)

                    if not quant.get("best_mkt_ar") or quant.get("best_prob", 0) < 70.0:
                        continue

                    real_league = self._resolve_real_league_name(ev, lg, base_league)
                    match_info = {
                        "ev_id": ev_id, "pair_key": pair_key, "league": real_league,
                        "home": h_name, "away": a_name,
                        "home_logo": self._build_valid_logo(h_team),
                        "away_logo": self._build_valid_logo(a_team),
                        "h_score": h_score, "a_score": a_score, "minute": minute,
                        "momentum_note": mom_note
                    }
                    ai_analysis = self.get_ai_tactical_verdict(match_info, quant)
                    analyzed_matches.append({"info": match_info, "quant": quant, "ai": ai_analysis})
            except Exception as e:
                print(f"Live scan warning in {lg}: {e}")
                continue

        if not analyzed_matches:
            print("Smart Silence: No live matches met the >= 70% engineering criteria.")
            conn.close()
            return

        analyzed_matches.sort(key=lambda x: (x["quant"]["best_prob"], x["quant"]["alpha_live"]), reverse=True)

        for item in analyzed_matches:
            if total_live_today >= 10:
                break
            t_inf, t_q = item["info"], item["quant"]
            cat = t_q["cat"]
            if cat_counts.get(cat, 0) >= cat_limits.get(cat, 3):
                continue

            live_key = f"LIVE_{t_inf['ev_id']}"
            mom_line = f"{t_inf['momentum_note']}\n" if t_inf["momentum_note"] else ""
            live_summary = (
                f"⚡ رادار البث المباشر (الدقيقة {t_inf['minute']}')\n"
                f"🏆 {t_inf['league']}\n"
                f"⚽ {t_inf['home']} ({t_inf['h_score']}) 🆚 ({t_inf['a_score']}) {t_inf['away']}\n"
                f"{mom_line}"
                f"🎯 السوق: {t_q['best_mkt_ar']} | ثقة: {t_q['best_prob']}%\n"
                f"🎰 Linebet: {t_q['best_mkt_en']} | 🇲🇦 Côté Sport: {t_q['best_mkt_cs']}\n"
                f"🧠 {item['ai']}\n"
                f"⚠️ شرط الدخول: العبها عند أودز >= {t_q['min_odds']}"
            )
            try:
                self.card_gen.create_and_send_card({
                    "league": f"LIVE {t_inf['minute']}' | {t_inf['league']}",
                    "kickoff": f"SCORE {t_inf['h_score']}-{t_inf['a_score']}",
                    "home": t_inf["home"],
                    "away": t_inf["away"],
                    "home_logo": t_inf["home_logo"],
                    "away_logo": t_inf["away_logo"],
                    "top_market": {
                        "linebet_name": t_q["best_mkt_en"],
                        "posterior_prob": t_q["best_prob"],
                        "alpha_score": t_q["alpha_live"],
                        "min_odds": t_q["min_odds"],
                        "cotesport_name": t_q["best_mkt_cs"]
                    }
                }, live_summary)

                conn.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (live_key,))
                conn.execute(
                    "INSERT OR IGNORE INTO daily_sent_registry (day_str, match_key, source_type) VALUES (?, ?, ?)",
                    (today_str, t_inf["pair_key"], f"LIVE_{cat}")
                )
                conn.commit()

                DailyQuantAuditor().log_pick(
                    live_key, t_inf["home"], t_inf["away"], t_inf["league"],
                    t_q["best_mkt_ar"], t_q["best_mkt_en"], t_inf["home_logo"], t_inf["away_logo"]
                )
                cat_counts[cat] += 1
                total_live_today += 1
            except Exception as card_err:
                print("Live card warning:", card_err)

        conn.close()

