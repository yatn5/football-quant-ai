import os
import base64
import sqlite3
import re
import math
import requests
from datetime import datetime, timezone
from daily_auditor import DailyQuantAuditor
from scipy.stats import poisson
from google import genai
from visual_card_generator import QuantVisualCardGenerator
from tail_hunter_swarm import TailHunterSwarmEngine
from zoneinfo import ZoneInfo


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


GEMINI_KEY = clean_secret("GEMINI_KEY")
TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")


class AdaptiveLiveQuantEngine:
    def __init__(self):
        self.client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.espn_base = base64.b64decode(
            "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg=="
        ).decode()
        self.logo_cdn = base64.b64decode(
            "aHR0cHM6Ly9hLmVzcG5jZG4uY29tL2kvdGVhbWxvZ29zL3NvY2Nlci81MDA="
        ).decode()
        self.tg_base = (
            base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3JnL2JvdA==").decode()
            + TG_TOKEN
        )
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        self.banned_keywords = (
            "ncaa",
            "college",
            "division i",
            "division ii",
            "u17",
            "u18",
            "u19",
            "u20",
            "u21",
            "youth",
            "friendly",
            "womens",
            "women",
        )
        self.leagues = [
            "eng.1",
            "esp.1",
            "ita.1",
            "ger.1",
            "fra.1",
            "uefa.champions",
            "uefa.europa",
            "uefa.europa.conf",
            "ned.1",
            "ned.cup",
            "por.1",
            "bel.1",
            "tur.1",
            "eng.2",
            "eng.3",
            "eng.4",
            "eng.fa",
            "eng.league_cup",
            "eng.trophy",
            "esp.2",
            "esp.copa_del_rey",
            "ita.2",
            "ita.coppa_italia",
            "ger.2",
            "ger.dfb_pokal",
            "fra.2",
            "fra.coupe_de_france",
            "sco.1",
            "sco.2",
            "gre.1",
            "aut.1",
            "sui.1",
            "den.1",
            "swe.1",
            "nor.1",
            "rou.1",
            "pol.1",
            "cze.1",
            "hun.1",
            "bul.1",
            "irl.1",
            "aus.1",
            "jpn.1",
            "kor.1",
            "chn.1",
            "ind.1",
            "tha.1",
            "ksa.1",
            "uae.1",
            "qat.1",
            "afc.champions",
            "afc.champions_2",
            "afc.cup",
            "usa.1",
            "mex.1",
            "bra.1",
            "arg.1",
            "col.1",
            "chi.1",
            "par.1",
            "per.1",
            "ecu.1",
            "ury.1",
            "crc.1",
            "egy.1",
            "alg.1",
            "mar.1",
            "tun.1",
            "caf.champions",
            "caf.confed",
            "all",
        ]

    def _is_banned_competition(self, league_name, home, away, h_logo="", a_logo=""):
        blob = f"{league_name} {home} {away} {h_logo} {a_logo}".lower()
        return any(bk in blob for bk in self.banned_keywords)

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

        season_slug = (
            str(ev.get("season", {}).get("slug", "")).replace("-", " ").title()
        )
        if season_slug and len(season_slug) > 3 and season_slug.upper() != "ALL":
            return season_slug[:28]

        comp = next(iter(ev.get("competitions") or []), {})
        notes = comp.get("notes") or []
        if notes and notes[0].get("headline"):
            return str(notes[0]["headline"])[:28]

        for link in ev.get("links") or []:
            href = str(link.get("href") or "")
            if "/soccer/" in href:
                parts = href.split("/soccer/")[1].split("/")
                if parts and parts[0] not in ("match", "game", "all"):
                    return parts[0].replace("-", " ").title()[:28]
        return "International / Cup"
        
    def _count_live_big_chances(self, lg_code, ev_id):
        try:
            url = f"{self.espn_base}/{lg_code}/summary?event={ev_id}"
            r = requests.get(url, headers=self.headers, timeout=4)
            if r.status_code != 200:
                return 0
            s_json = r.json()
            events = (s_json.get("keyEvents") or []) + (s_json.get("plays") or [])
            hits = 0
            for item in events:
                if not isinstance(item, dict):
                    continue
                txt = f"{item.get('type', {}).get('text', '')} {item.get('text', '')}".lower()
                if any(k in txt for k in ("woodwork", "crossbar", "post", "close range", "six yard", "penalty")):
                    hits += 1
            return hits
        except Exception:
            return 0


    def _extract_stat(self, stats_list, stat_name):
        for s in stats_list:
            if s.get("name") == stat_name:
                try:
                    return float(s.get("displayValue", 0))
                except Exception:
                    return 0.0
        return 0.0

    def _compute_hawkes_excitation(self, ev_id, minute, tot_sh, tot_sot, tot_cor):
        """
        معادلة إثارة هوكس اللحظية (Hawkes Process):
        تقيس تسارع الهجمات والضغط المتبادل مقارنة بآخر فحص مخزن للمباراة.
        """
        delta = {"d_shots": 0.0, "d_sot": 0.0, "d_corners": 0.0}
        try:
            conn = sqlite3.connect("sent_matches.db")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS live_momentum_state (
                    ev_id TEXT PRIMARY KEY,
                    last_min INTEGER,
                    shots REAL,
                    sot REAL,
                    corners REAL,
                    updated_at TEXT
                )
            """)
            conn.execute(
                "DELETE FROM live_momentum_state WHERE updated_at < datetime('now', '-6 hours')"
            )

            row = conn.execute(
                "SELECT last_min, shots, sot, corners FROM live_momentum_state WHERE ev_id = ?",
                (str(ev_id),),
            ).fetchone()

            if row:
                prev_min, prev_sh, prev_sot, prev_cor = row
                if minute >= int(prev_min):
                    delta["d_shots"] = max(0.0, float(tot_sh) - float(prev_sh))
                    delta["d_sot"] = max(0.0, float(tot_sot) - float(prev_sot))
                    delta["d_corners"] = max(0.0, float(tot_cor) - float(prev_cor))

            conn.execute(
                """INSERT OR REPLACE INTO live_momentum_state
                   (ev_id, last_min, shots, sot, corners, updated_at)
                   VALUES (?, ?, ?, ?, ?, datetime('now'))""",
                (
                    str(ev_id),
                    int(minute),
                    float(tot_sh),
                    float(tot_sot),
                    float(tot_cor),
                ),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

        safe_min = max(1.0, float(minute))
        base_intensity = (
            (tot_sot * 1.6) + (tot_sh * 0.45) + (tot_cor * 0.55)
        ) / safe_min
        burst_impulse = (
            (delta["d_sot"] * 0.14)
            + (delta["d_shots"] * 0.04)
            + (delta["d_corners"] * 0.05)
        )

        raw_mult = 0.85 + (base_intensity * 0.42) + burst_impulse
        hawkes_mult = round(max(0.80, min(1.45, raw_mult)), 2)

        mom_note = ""
        if hawkes_mult >= 1.25 or delta["d_sot"] >= 2:
            mom_note = f"🔥 موجة ضغط هوكس نشطة (×{hawkes_mult}) | تسارع هجومي (+{int(delta['d_shots'])} تسديدات)"
        elif hawkes_mult >= 1.12:
            mom_note = f"⚡ إيقاع هجومي مرتفع (×{hawkes_mult})"

        return hawkes_mult, mom_note, delta

    def compute_dynamic_live_probabilities(
        self, minute, h_score, a_score, stats, hawkes_mult=1.0, delta=None
    ):
        if minute < 18 or minute > 85:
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
        nash_boost = 1.0 * hawkes_mult

        if minute >= 70 and goal_diff == 0 and live_xg_per_min >= 0.020:
            nash_boost *= 1.28
        elif minute >= 65 and goal_diff >= 2 and hawkes_mult <= 0.85:
            nash_boost *= 0.62

        danger_ratio = sot / max(1.0, float(total_shots))
        is_sterile_possession = total_shots >= 8 and sot <= 1 and danger_ratio < 0.15
        sot_symmetry = 1.0 - (abs(stats["h_sot"] - stats["a_sot"]) / max(1.0, float(sot)))
        symmetry_goal_boost = 1.08 if (sot >= 4 and sot_symmetry >= 0.50) else 1.0

        rem_xg = max(0.05, (live_xg_per_min * 90.0) * time_fraction * nash_boost * symmetry_goal_boost)
        cor_dispersion = 1.0 if corners >= 6 else 0.94
        prob_1_plus_more = round((1.0 - poisson.pmf(0, rem_xg)) * 100, 1)
        prob_2_plus_more = round((1.0 - poisson.cdf(1, rem_xg)) * 100, 1)

        candidates = []

        if 18 <= minute <= 36 and not is_sterile_possession:
            ht_mins_left = max(4.0, 46.0 - minute)
            early_impulse = (
                1.30 if (cur_goals >= 1 and minute <= 24 and sot >= 3) else 1.0
            )
            ht_xg = (live_xg_per_min * ht_mins_left) * nash_boost * early_impulse
            p_ht_goal = round((1.0 - poisson.pmf(0, ht_xg)) * 100, 1)
            ht_line = cur_goals + 0.5

            if p_ht_goal >= 71.0 and sot >= 3 and total_shots >= 7:
                candidates.append(
                    {
                        "cat": "GOALS",
                        "mkt_ar": f"⚡ هدف الشوط الأول (د{minute}'): أكثر من {ht_line} هدف",
                        "linebet": f"1st Half - Total Over {ht_line}",
                        "cotesport": f"1ère Mi-Temps: Plus de {ht_line} Buts",
                        "prob": min(83.0, p_ht_goal),
                        "est_odds": 1.60,
                    }
                )

        if 30 <= minute <= 74:
            next_line = cur_goals + 0.5
            asian_line = cur_goals + 1.0
            est_odds_1 = round(
                (100.0 / max(12.0, min(64.0, prob_1_plus_more * (mins_left / 48.0))))
                * 0.94,
                2,
            )

            if (
                48 <= minute <= 62
                and prob_1_plus_more >= 75.5
                and sot >= 6
                and hawkes_mult >= 1.15
            ):
                candidates.append(
                    {
                        "cat": "GOALS",
                        "mkt_ar": f"🔥 هدف حي (د{minute}' | أودز ~{est_odds_1}): أكثر من {next_line} هدف",
                        "linebet": f"Total Over {next_line}",
                        "cotesport": f"Plus de {next_line} Buts",
                        "prob": min(85.0, prob_1_plus_more),
                        "est_odds": est_odds_1,
                    }
                )

            if 30 <= minute <= 65 and prob_2_plus_more >= 70.0 and sot >= 5:
                candidates.append(
                    {
                        "cat": "GOALS",
                        "mkt_ar": f"🛡️ خط آسيوي حي (د{minute}'): أكثر من {asian_line} هدف",
                        "linebet": f"Asian Total Over {asian_line}",
                        "cotesport": f"Plus de {asian_line} Buts (Asiatique)",
                        "prob": min(84.0, prob_2_plus_more),
                        "est_odds": 1.55,
                    }
                )

            is_ht_drift_trap = (
                44 <= minute <= 54 and cur_goals == 0 and sot >= 5 and total_shots >= 11
            )
            if (
                48 <= minute <= 72
                and prob_2_plus_more >= 71.0
                and sot >= 6
                and hawkes_mult >= 1.15
            ) or is_ht_drift_trap:
                drift_prob = 74.5 if is_ht_drift_trap else min(82.0, prob_2_plus_more)
                drift_odds = 1.95 if is_ht_drift_trap else 1.65
                candidates.append(
                    {
                        "cat": "GOALS",
                        "mkt_ar": f"💥 الشوط الثاني (د{minute}'): أكثر من 1.5 هدف إضافي",
                        "linebet": "2nd Half - Total Over 1.5",
                        "cotesport": "2ème Mi-Temps: Plus de 1.5 Buts",
                        "prob": drift_prob,
                        "est_odds": drift_odds,
                    }
                )

            if (
                72 <= minute <= 85
                and abs(h_score - a_score) <= 1
                and sot >= 7
                and corners >= 8
            ):
                theta_prob = round(min(78.5, prob_1_plus_more * 1.18), 1)
                if theta_prob >= 71.0:
                    candidates.append(
                        {
                            "cat": "GOALS",
                            "mkt_ar": f"⏱️ انفجار الدقائق القاتلة (د{minute}'): أكثر من {next_line} هدف",
                            "linebet": f"Total Over {next_line}",
                            "cotesport": f"Plus de {next_line} Buts",
                            "prob": theta_prob,
                            "est_odds": 1.95,
                        }
                    )

            fp_drift = (sot * 0.45) + (corners * 0.25)
            fp_diffusion = max(1.0, (90.0 - minute) * 0.08)
            if (
                55 <= minute <= 80
                and (fp_drift / fp_diffusion) >= 2.85
                and abs(h_score - a_score) <= 1
            ):
                fp_prob = round(min(79.0, 66.0 + (fp_drift / fp_diffusion) * 2.5), 1)
                candidates.append(
                    {
                        "cat": "GOALS",
                        "mkt_ar": f"🌊 انهيار دفاعي (فوكر-بلانك د{minute}'): أكثر من {next_line} هدف",
                        "linebet": f"Total Over {next_line}",
                        "cotesport": f"Plus de {next_line} Buts",
                        "prob": fp_prob,
                        "est_odds": 1.85,
                    }
                )

            if (
                30 <= minute <= 75
                and abs(h_score - a_score) <= 1
                and sot >= 6
                and corners >= 7
                and total_shots >= 14
            ):
                candidates.append(
                    {
                        "cat": "EXOTIC_PEN",
                        "mkt_ar": f"🎯 إنذار ركلة جزاء حية (د{minute}'): احتساب ضربة جزاء",
                        "linebet": "Penalty Awarded in Match - Yes",
                        "cotesport": "Penalty Accordé - Oui",
                        "prob": 48.5,
                        "est_odds": 2.75,
                    }
                )

            # فلتر موت التوتر (Tension Decay Filter): يمنع بطاقات المباريات الاستعراضية
        rem_corners = round((corners / float(minute)) * mins_left * hawkes_mult, 1)
        if 35 <= minute <= 75 and corners >= 4 and rem_corners >= 3.2:
            raw_target_c = int(corners + rem_corners - 0.5) + 0.5
            if raw_target_c <= 9.5:
                prob_c = min(82.0, round(70.0 + (rem_corners - 2.8) * 3.0, 1))
                candidates.append(
                    {
                        "cat": "CORNERS",
                        "mkt_ar": f"🚩 ركنيات حية (د{minute}'): أكثر من {raw_target_c} ركنية",
                        "linebet": f"Corners - Total Over {raw_target_c}",
                        "cotesport": f"Total Corners +{raw_target_c}",
                        "prob": prob_c,
                        "est_odds": 1.55,
                    }
                )

        # فلتر موت التوتر (Tension Decay Filter): يمنع بطاقات المباريات الاستعراضية
        foul_rate = fouls / max(1.0, float(minute))
        rem_cards = round(
            foul_rate * mins_left * 0.19 * (1.35 if goal_diff <= 1 else 0.65), 1
        )
        if (
            48 <= minute <= 74
            and fouls >= 16
            and foul_rate >= 0.30
            and rem_cards >= 1.7
            and goal_diff <= 1
        ):
            target_y = max(2.5, min(4.5, int(yellows + rem_cards) + 0.5))
            if target_y > yellows:
                prob_y = min(82.0, round(70.0 + (rem_cards - 1.5) * 6.5, 1))
                candidates.append(
                    {
                        "cat": "CARDS",
                        "mkt_ar": f"🟨 بطاقات حية (د{minute}'): أكثر من {target_y} بطاقة",
                        "linebet": f"Yellow Cards - Total Over {target_y}",
                        "cotesport": f"Total Cartons +{target_y}",
                        "prob": prob_y,
                        "est_odds": 1.55,
                    }
                )

        elif 75 <= minute <= 85:
            next_line = cur_goals + 0.5
            sniper_odds = round(1.75 + ((minute - 75) * 0.06), 2)

            if (
                goal_diff <= 1
                and sot >= 5
                and (hawkes_mult >= 1.15 or delta["d_sot"] >= 2)
            ):
                sniper_prob = min(
                    81.0, round(72.0 + (sot - 5) * 1.5 + (hawkes_mult - 1.0) * 15.0, 1)
                )
                candidates.append(
                    {
                        "cat": "GOALS",
                        "mkt_ar": f"⚡ قناص متأخر (د{minute}' | أودز ~{sniper_odds}): أكثر من {next_line} هدف",
                        "linebet": f"Total Over {next_line}",
                        "cotesport": f"Plus de {next_line} Buts",
                        "prob": sniper_prob,
                        "est_odds": sniper_odds,
                    }
                )

            if goal_diff <= 1 and delta["d_corners"] >= 2 and (corners + 0.5) <= 9.5:
                c_line = corners + 0.5
                candidates.append(
                    {
                        "cat": "CORNERS",
                        "mkt_ar": f"⚡ قناص ركنيات (د{minute}'): أكثر من {c_line} ركنية",
                        "linebet": f"Corners - Total Over {c_line}",
                        "cotesport": f"Total Corners +{c_line}",
                        "prob": 73.5,
                        "est_odds": 1.75,
                    }
                )

            if (
                goal_diff <= 1
                and fouls >= 22
                and yellows >= 3
                and (yellows + 0.5) <= 5.5
            ):
                y_line = yellows + 0.5
                candidates.append(
                    {
                        "cat": "CARDS",
                        "mkt_ar": f"⚡ قناص بطاقات (د{minute}'): أكثر من {y_line} بطاقة",
                        "linebet": f"Yellow Cards - Total Over {y_line}",
                        "cotesport": f"Total Cartons +{y_line}",
                        "prob": 73.0,
                        "est_odds": 1.75,
                    }
                )

        candidates = [c for c in candidates if "under" not in c["linebet"].lower()]

        if not candidates:
            return {"best_mkt_ar": "", "best_prob": 0.0, "alpha_live": 0.0}

        candidates.sort(key=lambda x: (x["prob"], x["est_odds"]), reverse=True)
        top = candidates[0]
        min_req = 48.0 if top["cat"] == "EXOTIC_PEN" else 68.5
        if top["cat"] == "CORNERS":
            line_num = re.search(r"(\d+\.5)", top["linebet"])
            u_line = (float(line_num.group(1)) + 1.5) if line_num else 11.0
            top["mkt_ar"] += f" | 🛡️ العكسي: Asian Corners Under {u_line}"
        elif top["cat"] == "CARDS":
            top["mkt_ar"] += " | 🛡️ العكسي: Under 5.5 (أو Over 2.5 إذا البطاقات 2)"
        if top["prob"] < min_req:
            return {"best_mkt_ar": "", "best_prob": 0.0, "alpha_live": 0.0}

        stat_edge = round((top["prob"] / 100.0) * 2.1, 2)
        return {
            "cat": top["cat"],
            "best_mkt_ar": top["mkt_ar"],
            "best_mkt_en": top["linebet"],
            "best_mkt_cs": top["cotesport"],
            "best_prob": top["prob"],
            "min_odds": 0.0,
            "odds_status": "UNAVAILABLE (Stat Signal Only)",
            "alpha_live": stat_edge,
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
            res = self.client.models.generate_content(
                model="gemini-2.5-flash", contents=prompt
            )
            return res.text.strip()
        except Exception:
            return f"إيقاع الملعب يدعم خيار {quant['best_mkt_ar']} باحتمال {quant['best_prob']}%."

    def run_live_scan(self):
        now_utc = datetime.now(timezone.utc)
        morocco_hr = datetime.now(ZoneInfo("Africa/Casablanca")).hour
        if not (10 <= morocco_hr <= 23 or 0 <= morocco_hr <= 4):
            print(
                f"Live Radar Standby: Active during Peak & Late Night (10:00-04:00 Morocco). Current: {morocco_hr}:00"
            )
            return


        print(
            "Starting Evening Peak Live Radar Scan (Cap: 10 Diverse Games >= 70% Prob)..."
        )
        today_str = now_utc.strftime("%Y-%m-%d")
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)"
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_sent_registry (
                day_str TEXT, match_key TEXT, source_type TEXT, PRIMARY KEY (day_str, match_key)
            )
        """)

        live_rows = conn.execute(
            "SELECT source_type FROM daily_sent_registry WHERE day_str = ? AND source_type LIKE 'LIVE_%'",
            (today_str,),
        ).fetchall()
        total_live_today = len(live_rows)
        if total_live_today >= 25:
            print("Daily Live Radar Cap (25/25) reached.")
            conn.close()
            return

        cat_counts = {"GOALS": 0, "CORNERS": 0, "CARDS": 0, "EXOTIC_PEN": 0}
        for (st,) in live_rows:
            c_name = st.replace("LIVE_", "")
            if c_name in cat_counts:
                cat_counts[c_name] += 1
        cat_limits = {"GOALS": 10, "CORNERS": 8, "CARDS": 7, "EXOTIC_PEN": 6}

        seen_events = set()
        analyzed_matches = []

        for lg in self.leagues:
            try:
                url = f"{self.espn_base}/{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                base_league = next(iter(data.get("leagues") or []), {}).get(
                    "name", lg.upper()
                )

                for ev in data.get("events") or []:
                    if ev.get("status", {}).get("type", {}).get("state") != "in":
                        continue
                    ev_id = str(ev.get("id", ""))
                    if not ev_id or ev_id in seen_events:
                        continue
                    seen_events.add(ev_id)

                    clock = str(ev.get("status", {}).get("displayClock", "0'"))
                    base_clock = clock.split("+")[0]
                    minute_digits = re.sub(r"\D", "", base_clock)
                    minute = int(minute_digits) if minute_digits else 0
                    if "+" in clock:
                        minute = 90 + int(re.sub(r"\D", "", clock.split("+")[-1]) or 1)

                    if minute < 18 or minute > 85:
                        continue

                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    home = next(
                        (c for c in competitors if c.get("homeAway") == "home"), {}
                    )
                    away = next(
                        (c for c in competitors if c.get("homeAway") == "away"), {}
                    )
                    if not home or not away:
                        continue

                    h_team = home.get("team", {})
                    a_team = away.get("team", {})
                    h_name = h_team.get("displayName", "")
                    a_name = a_team.get("displayName", "")
                    if not h_name or not a_name:
                        continue

                    h_logo = self._build_valid_logo(h_team)
                    a_logo = self._build_valid_logo(a_team)
                    real_league = self._resolve_real_league_name(ev, lg, base_league)

                    if self._is_banned_competition(
                        real_league, h_name, a_name, h_logo, a_logo
                    ):
                        continue

                    pair_key = f"{h_name[:6].lower()}_{a_name[:6].lower()}"
                    if conn.execute(
                        "SELECT 1 FROM daily_sent_registry WHERE day_str = ? AND match_key = ?",
                        (today_str, pair_key),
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
                    big_chances_cnt = self._count_live_big_chances(lg, ev_id) if tot_sot >= 4 else 0

                    hawkes_m, mom_note, delta = self._compute_hawkes_excitation(
                        ev_id, minute, tot_sh, tot_sot, tot_cor
                    )
                    if big_chances_cnt >= 2:
                        hawkes_m = round(min(1.45, hawkes_m + 0.08), 2)
                        mom_note = f"{mom_note} | 🎯 فرص محققة: {big_chances_cnt}".strip(" |")

                    quant = self.compute_dynamic_live_probabilities(
                        minute, h_score, a_score, stats, hawkes_m, delta
                    )

                    TailHunterSwarmEngine().evaluate_live_swarm(
                        ev_id,
                        h_name,
                        a_name,
                        real_league,
                        minute,
                        h_score,
                        a_score,
                        tot_sot,
                        tot_sh,
                        tot_cor,
                        self.card_gen,
                        h_logo,
                        a_logo,
                    )

                    if not quant.get("best_mkt_ar") or quant.get("best_prob", 0) < 48.0:
                        continue

                    live_stats_line = (
                        f"📊 إحصائيات حية: تسديدات على المرمى ({int(stats['h_sot'])}-{int(stats['a_sot'])}) | "
                        f"إجمالي التسديدات ({int(stats['h_shots'])}-{int(stats['a_shots'])}) | "
                        f"ركنيات ({int(stats['h_corners'])}-{int(stats['a_corners'])}) | "
                        f"بطاقات ({int(stats['h_yellow'])}-{int(stats['a_yellow'])})"
                    )
                    match_info = {
                        "ev_id": ev_id,
                        "pair_key": pair_key,
                        "league": real_league,
                        "home": h_name,
                        "away": a_name,
                        "home_logo": h_logo,
                        "away_logo": a_logo,
                        "h_score": h_score,
                        "a_score": a_score,
                        "minute": minute,
                        "momentum_note": mom_note,
                        "live_stats_line": live_stats_line,
                    }

                    ai_analysis = self.get_ai_tactical_verdict(match_info, quant)
                    analyzed_matches.append(
                        {"info": match_info, "quant": quant, "ai": ai_analysis}
                    )
            except Exception as e:
                print(f"Live scan warning in {lg}: {e}")
                continue

        if not analyzed_matches:
            print(
                "Smart Silence: No evening live matches met the engineering criteria."
            )
            conn.close()
            return

        analyzed_matches.sort(
            key=lambda x: (x["quant"]["best_prob"], x["quant"]["alpha_live"]),
            reverse=True,
        )
        for item in analyzed_matches:
            if total_live_today >= 25:
                break
            t_inf, t_q = item["info"], item["quant"]
            cat = t_q["cat"]
            if cat_counts.get(cat, 0) >= cat_limits.get(cat, 3):
                continue

            cur_ev_id = t_inf["ev_id"]
            live_key = (
                f"EXOTIC_LIVE_{cur_ev_id}"
                if cat == "EXOTIC_PEN"
                else f"LIVE_{cur_ev_id}"
            )
            if conn.execute(
                "SELECT 1 FROM sent WHERE match_id = ?", (live_key,)
            ).fetchone():
                continue


            mom_line = f"{t_inf['momentum_note']}\n" if t_inf["momentum_note"] else ""
            stats_line = f"{t_inf['live_stats_line']}\n" if t_inf.get("live_stats_line") else ""
            live_summary = (
                f"⚡ رادار ذروة المساء (الدقيقة {t_inf['minute']}')\n"
                f"🏆 {t_inf['league']}\n"
                f"⚽ {t_inf['home']} ({t_inf['h_score']}) 🆚 ({t_inf['a_score']}) {t_inf['away']}\n"
                f"{stats_line}"
                f"{mom_line}"
                f"🎯 السوق: {t_q['best_mkt_ar']} | ثقة: {t_q['best_prob']}%\n"
                f"🎰 Linebet: {t_q['best_mkt_en']} | 🇲🇦 Côté Sport: {t_q['best_mkt_cs']}\n"
                f"🧠 {item['ai']}\n"
                f"⚠️ حالة السعر: {t_q.get('odds_status', 'تحقق من السعر المباشر >= 1.50')}"
            )

            try:
                self.card_gen.create_and_send_card(
                    {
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
                            "cotesport_name": t_q["best_mkt_cs"],
                        },
                    },
                    live_summary,
                )

                conn.execute(
                    "INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))",
                    (live_key,),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO daily_sent_registry (day_str, match_key, source_type) VALUES (?, ?, ?)",
                    (today_str, t_inf["pair_key"], f"LIVE_{cat}"),
                )
                conn.commit()

                DailyQuantAuditor().log_pick(
                    live_key,
                    t_inf["home"],
                    t_inf["away"],
                    t_inf["league"],
                    t_q["best_mkt_ar"],
                    t_q["best_mkt_en"],
                    t_inf["home_logo"],
                    t_inf["away_logo"],
                )
                cat_counts[cat] += 1
                if cat != "EXOTIC_PEN":
                    total_live_today += 1
            except Exception as card_err:
                print("Live card warning:", card_err)

        conn.close()
