import os
import re
import math
import base64
import sqlite3
import requests
from datetime import datetime, timezone
from visual_card_generator import QuantVisualCardGenerator
from daily_auditor import DailyQuantAuditor


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")


class PlayerShotsQuantEngine:
    def __init__(self):
        self.espn_base = base64.b64decode(
            "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg=="
        ).decode()
        self.logo_cdn = base64.b64decode(
            "aHR0cHM6Ly9hLmVzcG5jZG4uY29tL2kvdGVhbWxvZ29zL3NvY2Nlci81MDA="
        ).decode()
        self.headers = {"User-Agent": "Mozilla/5.0"}
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.banned_keywords = (
            "ncaa",
            "college",
            "u17",
            "u18",
            "u19",
            "u20",
            "u21",
            "youth",
            "friendly",
            "womens",
            "women",
            "cup",
            "copa",
            "pokal",
            "trophy",
        )
        self.leagues = [
            "eng.1",
            "esp.1",
            "ita.1",
            "ger.1",
            "fra.1",
            "uefa.champions",
            "uefa.europa",
        ]

    def _poisson_over(self, lam, line):
        k_max = int(math.floor(line))
        cdf = 0.0
        for k in range(k_max + 1):
            cdf += (math.exp(-lam) * (lam**k)) / math.factorial(k)
        return max(0.01, min(0.94, 1.0 - cdf))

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
    def _init_db(self):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)"
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_sent_registry (
                day_str TEXT, match_key TEXT, source_type TEXT, PRIMARY KEY (day_str, match_key)
            )
        """)
        conn.commit()
        conn.close()

    def _is_sent_or_match_used(self, pick_id, ev_id, source_prefix):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        conn = sqlite3.connect("sent_matches.db")
        r1 = conn.execute(
            "SELECT 1 FROM sent WHERE match_id = ?", (pick_id,)
        ).fetchone()
        r2 = conn.execute(
            "SELECT 1 FROM daily_sent_registry WHERE day_str = ? AND match_key = ? AND source_type = ?",
            (today_str, f"EV_{ev_id}", source_prefix),
        ).fetchone()
        conn.close()
        return (r1 is not None) or (r2 is not None)

    def _mark_sent(self, pick_id, ev_id, source_prefix):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            "INSERT OR IGNORE INTO sent VALUES (?, ?)",
            (pick_id, datetime.now().isoformat()),
        )
        conn.execute(
            "INSERT OR IGNORE INTO daily_sent_registry VALUES (?, ?, ?)",
            (today_str, f"EV_{ev_id}", source_prefix),
        )
        conn.commit()
        conn.close()

    def _estimate_player_rates(self, player_obj, is_home, team_rank_boost=1.0):
        pos = (player_obj.get("position") or {}).get("abbreviation", "")
        allowed_pos = ("F", "FW", "ST", "LW", "RW", "CF", "CAM", "AM")
        if pos not in allowed_pos:
            return 0.0, 0.0, 0.0

        stats = player_obj.get("stats") or []
        sot_val, shots_val, goals_val, apps_val = 0.0, 0.0, 0.0, 0.0
        for st in stats:
            nm = str(st.get("name") or "").lower()
            if nm == "shotsontarget":
                sot_val = float(st.get("value", 0))
            elif nm in ("totalshots", "shots"):
                shots_val = float(st.get("value", 0))
            elif nm in ("totalgoals", "goals"):
                goals_val = float(st.get("value", 0))
            elif nm in ("appearances", "gamesplayed"):
                apps_val = float(st.get("value", 0))

        if apps_val < 4 or (sot_val <= 0 and shots_val <= 0 and goals_val <= 0):
            return 0.0, 0.0, 0.0

        is_striker = pos in ("F", "FW", "ST", "CF")
        if sot_val > 0:
            base_sot_90 = sot_val / apps_val
        else:
            base_sot_90 = (goals_val / apps_val) * 2.10

        if shots_val > 0:
            base_shots_90 = shots_val / apps_val
        else:
            base_shots_90 = base_sot_90 * 2.35

        if goals_val > 0:
            raw_goals_90 = goals_val / apps_val
            base_goals_90 = (raw_goals_90 * 0.72) + (base_sot_90 * 0.28 * 0.34)
        else:
            conv = 0.35 if is_striker else 0.26
            base_goals_90 = base_sot_90 * conv

        home_factor = 1.08 if is_home else 0.94
        lam_sot = round(base_sot_90 * home_factor * team_rank_boost, 2)
        lam_goals = round(base_goals_90 * home_factor * team_rank_boost, 2)
        lam_shots = round(base_shots_90 * home_factor * team_rank_boost, 2)
        return lam_sot, lam_goals, lam_shots
    def scan_confirmed_lineups(self):
        print(
            "Scanning Elite Lineups for Verified Goalscorers & Multi-Tier SoT Combos..."
        )
        self._init_db()
        now_utc = datetime.now(timezone.utc)
        today_str = now_utc.strftime("%Y-%m-%d")

        conn_cap = sqlite3.connect("sent_matches.db")
        sent_scorers = conn_cap.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'PLAYER_GOAL'",
            (today_str,),
        ).fetchone()[0]
        sent_combos = conn_cap.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'PLAYER_COMBO'",
            (today_str,),
        ).fetchone()[0]
        conn_cap.close()

        scorer_slots = max(0, 4 - int(sent_scorers))
        combo_slots = max(0, 3 - int(sent_combos))
        if scorer_slots == 0 and combo_slots == 0:
            return

        goal_candidates = []
        sot_combo_pool = []
        for lg in self.leagues:
            try:
                url = f"{self.espn_base}/{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                league_name = next(iter(data.get("leagues") or []), {}).get(
                    "name", lg.upper()
                )

                for ev in data.get("events") or []:
                    if ev.get("status", {}).get("type", {}).get("state") != "pre":
                        continue

                    date_str = ev.get("date", "")
                    if len(date_str) < 16:
                        continue
                    kickoff_utc = datetime.strptime(
                        date_str[:16], "%Y-%m-%dT%H:%M"
                    ).replace(tzinfo=timezone.utc)
                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                    if not (1 <= mins_left <= 75):
                        continue

                    ev_id = str(ev.get("id", ""))
                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    h_obj = next(
                        (c for c in competitors if c.get("homeAway") == "home"), {}
                    )
                    a_obj = next(
                        (c for c in competitors if c.get("homeAway") == "away"), {}
                    )
                    home_team = h_obj.get("team", {}).get("displayName", "")
                    away_team = a_obj.get("team", {}).get("displayName", "")
                    if any(
                        bk in f"{league_name} {home_team} {away_team}".lower()
                        for bk in self.banned_keywords
                    ):
                        continue

                    sum_url = f"{self.espn_base}/{lg}/summary?event={ev_id}"
                    sr = requests.get(sum_url, headers=self.headers, timeout=8)
                    if sr.status_code != 200:
                        continue
                    rosters = sr.json().get("rosters") or []
                    if not rosters:
                        continue

                    h_logo = self._build_valid_logo(h_obj.get("team", {}))
                    a_logo = self._build_valid_logo(a_obj.get("team", {}))

                    best_match_scorer = None
                    best_match_sot = None

                    for team_r in rosters:
                        is_home = team_r.get("homeAway") == "home"
                        t_name = team_r.get("team", {}).get("displayName", "")
                        t_logo = h_logo if is_home else a_logo
                        opp_logo = a_logo if is_home else h_logo
                        opp_name = away_team if is_home else home_team

                        for p_entry in team_r.get("roster") or []:
                            if not p_entry.get("starter", False):
                                continue

                            athlete = p_entry.get("athlete") or {}
                            p_name = athlete.get("displayName", "")
                            if not p_name:
                                continue

                            lam_sot, lam_goals, lam_shots = self._estimate_player_rates(
                                p_entry, is_home, team_rank_boost=1.05
                            )
                            if lam_sot <= 0 and lam_goals <= 0 and lam_shots <= 0:
                                continue

                            p_goal_1 = self._poisson_over(lam_goals, 0.5)
                            if lam_goals >= 0.55 and p_goal_1 >= 0.43:
                                g_pick_id = (
                                    f"PLAYER_GOAL_{ev_id}_{p_name.replace(' ', '_')}"
                                )
                                if not self._is_sent_or_match_used(
                                    g_pick_id, ev_id, "PLAYER_GOAL"
                                ):
                                    prob_pct = round(p_goal_1 * 100, 1)
                                    g_obj = {
                                        "pick_id": g_pick_id,
                                        "ev_id": ev_id,
                                        "league": league_name,
                                        "mins_left": int(mins_left),
                                        "kickoff": kickoff_utc.strftime("%H:%M")
                                        + " UTC",
                                        "home_team": home_team,
                                        "away_team": away_team,
                                        "player": p_name,
                                        "team": t_name,
                                        "opp": opp_name,
                                        "t_logo": t_logo,
                                        "opp_logo": opp_logo,
                                        "prob": prob_pct,
                                        "min_odds": 0.0,
                                    }
                                    if (
                                        not best_match_scorer
                                        or g_obj["prob"] > best_match_scorer["prob"]
                                    ):
                                        best_match_scorer = g_obj
                            p_sot_2_5 = self._poisson_over(lam_sot, 2.5)
                            p_sot_1_5 = self._poisson_over(lam_sot, 1.5)
                            p_sot_0_5 = self._poisson_over(lam_sot, 0.5)

                            sot_sel = None
                            if lam_sot >= 2.85 and p_sot_2_5 >= 0.62:
                                sot_sel = {
                                    "line_val": 2.5,
                                    "line_label": "3+ تسديدات على المرمى (Over 2.5 SoT)",
                                    "en_label": f"{p_name} - Over 2.5 Shots on Target",
                                    "cs_label": f"{p_name}: +2.5 Tirs Cadrés",
                                    "prob": round(p_sot_2_5 * 100, 1),
                                    "min_odds": 0.0,
                                }
                            elif lam_sot >= 2.05 and p_sot_1_5 >= 0.68:
                                sot_sel = {
                                    "line_val": 1.5,
                                    "line_label": "2+ تسديدة على المرمى (Over 1.5 SoT)",
                                    "en_label": f"{p_name} - Over 1.5 Shots on Target",
                                    "cs_label": f"{p_name}: +1.5 Tirs Cadrés",
                                    "prob": round(p_sot_1_5 * 100, 1),
                                    "min_odds": 0.0,
                                }
                            elif lam_sot >= 1.35 and p_sot_0_5 >= 0.74:
                                sot_sel = {
                                    "line_val": 0.5,
                                    "line_label": "1+ تسديدة على المرمى (Over 0.5 SoT)",
                                    "en_label": f"{p_name} - Over 0.5 Shots on Target",
                                    "cs_label": f"{p_name}: +0.5 Tirs Cadrés",
                                    "prob": round(p_sot_0_5 * 100, 1),
                                    "min_odds": 0.0,
                                }

                            if sot_sel:
                                s_pick_id = (
                                    f"PLAYER_SOT_{ev_id}_{p_name.replace(' ', '_')}"
                                )
                                if not self._is_sent_or_match_used(
                                    s_pick_id, ev_id, "PLAYER_COMBO"
                                ):
                                    s_obj = {
                                        "pick_id": s_pick_id,
                                        "ev_id": ev_id,
                                        "league": league_name,
                                        "home_team": home_team,
                                        "away_team": away_team,
                                        "player": p_name,
                                        "team": t_name,
                                        "opp": opp_name,
                                        "t_logo": t_logo,
                                        "opp_logo": opp_logo,
                                        "sel": sot_sel,
                                    }
                                    if (
                                        not best_match_sot
                                        or s_obj["sel"]["prob"]
                                        > best_match_sot["sel"]["prob"]
                                    ):
                                        best_match_sot = s_obj

                    if best_match_scorer:
                        goal_candidates.append(best_match_scorer)
                    if best_match_sot:
                        sot_combo_pool.append(best_match_sot)
            except Exception as e:
                print(f"Player scan note in {lg}: {e}")
                continue

        if goal_candidates and scorer_slots > 0:
            goal_candidates.sort(key=lambda x: x["prob"], reverse=True)
            for item in goal_candidates[:scorer_slots]:
                caption = (
                    f"⚽ قناص الهدافين الكمي (تشكيلة رسمية مؤكدة)\n"
                    f"🏆 {item['league']} | ينطلق خلال {item['mins_left']} دقيقة\n"
                    f"⚔️ {item['home_team']} 🆚 {item['away_team']}\n"
                    f"👤 اللاعب: {item['player']} ({item['team']})\n"
                    f"🎯 الاختيار: يسجل هدفاً في أي وقت (Anytime Goalscorer)\n"
                    f"📊 الثقة الإحصائية: {item['prob']}% | ⚠️ السعر: تحقق من Linebet\n"
                    f"🎰 Linebet: {item['player']} - Anytime Goalscorer\n"
                    f"🇲🇦 Côté Sport: {item['player']}: Buteur à tout moment"
                )
                self.card_gen.create_and_send_card(
                    {
                        "league": f"GOALSCORER | {item['league']}",
                        "kickoff": item["kickoff"],
                        "home": item["player"],
                        "away": f"vs {item['opp']}",
                        "home_logo": item["t_logo"],
                        "away_logo": item["opp_logo"],
                        "top_market": {
                            "linebet_name": "Anytime Goalscorer (1+ Goal)",
                            "posterior_prob": item["prob"],
                            "alpha_score": round((item["prob"] * 1.85) / 40.0, 2),
                            "min_odds": 0.0,
                            "cotesport_name": f"{item['player']}: Buteur",
                        },
                    },
                    caption,
                )
                self._mark_sent(item["pick_id"], item["ev_id"], "PLAYER_GOAL")
                DailyQuantAuditor().log_pick(
                    item["pick_id"],
                    item["player"],
                    f"{item['home_team']} vs {item['away_team']}",
                    item["league"],
                    f"⚽ هداف في أي وقت: {item['player']}",
                    f"Player Goal: {item['player']} ({item['ev_id']})",
                    item["t_logo"],
                    item["opp_logo"],
                    prob=item["prob"],
                    odds=0.0,
                )

        if sot_combo_pool and combo_slots > 0:
            sot_combo_pool.sort(key=lambda x: x["sel"]["prob"], reverse=True)
            chunks = [
                sot_combo_pool[i : i + 3] for i in range(0, len(sot_combo_pool), 3)
            ][:combo_slots]

            for ticket_idx, group in enumerate(chunks, 1):
                g_len = len(group)
                avg_prob = round(
                    sum(item["sel"]["prob"] for item in group) / g_len, 1
                )

                lines = [
                    f"🎯 تذكرة التسديدات المؤطرة #{ticket_idx} ({g_len} {'لاعبين' if g_len >= 2 else 'لاعب فقط'})",
                    f"📊 متوسط الثقة الإحصائية: {avg_prob}% | ⚠️ السعر: تحقق من Linebet\n",
                ]
                batch_cards = []
                for idx, p_item in enumerate(group, 1):
                    s = p_item["sel"]
                    ln_v = s.get("line_val", 0.5)
                    lines.append(
                        f"{idx}. 👤 {p_item['player']} ({p_item['team']} vs {p_item['opp']})\n"
                        f"   🔥 {s['line_label']} | ثقة إحصائية {s['prob']}%\n"
                        f"   🎰 {s['en_label']}"
                    )
                    batch_cards.append(
                        {
                            "league": f"SOT COMBO #{ticket_idx} | {p_item['league']}",
                            "kickoff": f"SoT ({g_len}P)",
                            "home": p_item["player"],
                            "away": p_item["opp"],
                            "home_logo": p_item["t_logo"],
                            "away_logo": p_item["opp_logo"],
                            "top_market": {
                                "linebet_name": s["en_label"],
                                "posterior_prob": s["prob"],
                                "alpha_score": 1.65,
                                "min_odds": 0.0,
                                "cotesport_name": s["cs_label"],
                            },
                        }
                    )
                    self._mark_sent(p_item["pick_id"], p_item["ev_id"], "PLAYER_COMBO")
                    DailyQuantAuditor().log_pick(
                        p_item["pick_id"],
                        p_item["player"],
                        f"{p_item['home_team']} vs {p_item['away_team']}",
                        p_item["league"],
                        f"🎯 تسديدات ({ln_v}+): {s['line_label']}",
                        f"Player SoT {ln_v}: {p_item['player']} ({p_item['ev_id']})",
                        p_item["t_logo"],
                        p_item["opp_logo"],
                        prob=s["prob"],
                        odds=0.0,
                    )

                self.card_gen.create_and_send_batch_board(batch_cards, "\n".join(lines))
