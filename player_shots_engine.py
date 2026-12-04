import os
import re
import math
import sqlite3
import requests
from datetime import datetime, timezone
from visual_card_generator import QuantVisualCardGenerator


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)


TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")


class PlayerShotsQuantEngine:
    def __init__(self):
        import base64
        self.espn_base = base64.b64decode("aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg==").decode()
        self.logo_cdn = base64.b64decode("aHR0cHM6Ly9hLmVzcG5jZG4uY29tL2kvdGVhbWxvZ29zL3NvY2Nlci81MDA=").decode()
        self.headers = {"User-Agent": "Mozilla/5.0"}
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "uefa.champions", "uefa.europa", "por.1", "ned.1",
            "ksa.1", "bra.1", "arg.1", "usa.1", "tur.1", "bel.1"
        ]

    def _poisson_over(self, lam, line):
        k_max = int(math.floor(line))
        cdf = 0.0
        for k in range(k_max + 1):
            cdf += (math.exp(-lam) * (lam ** k)) / math.factorial(k)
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
        conn.execute("CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_sent_registry (
                day_str TEXT, match_key TEXT, source_type TEXT, PRIMARY KEY (day_str, match_key)
            )
        """)
        conn.commit()
        conn.close()

    def _is_sent(self, pick_id):
        conn = sqlite3.connect("sent_matches.db")
        res = conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (pick_id,)).fetchone()
        conn.close()
        return res is not None

    def _mark_sent(self, pick_id, player_key):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("INSERT OR IGNORE INTO sent VALUES (?, ?)", (pick_id, datetime.now().isoformat()))
        conn.execute(
            "INSERT OR IGNORE INTO daily_sent_registry (day_str, match_key, source_type) VALUES (?, ?, 'PLAYER')",
            (today_str, player_key)
        )
        conn.commit()
        conn.close()

    def _estimate_player_rates(self, player_obj, is_home, team_rank_boost=1.0):
        athlete = player_obj.get("athlete") or {}
        pos = (player_obj.get("position") or {}).get("abbreviation", "")
        if pos not in ("F", "FW", "ST", "LW", "RW", "CF", "CAM", "AM"):
            return 0.0, 0.0

        stats = player_obj.get("stats") or []
        sot_val, goals_val, apps_val = 0.0, 0.0, 0.0
        for st in stats:
            nm = str(st.get("name") or "").lower()
            if nm == "shotsontarget":
                sot_val = float(st.get("value", 0))
            elif nm in ("totalgoals", "goals"):
                goals_val = float(st.get("value", 0))
            elif nm in ("appearances", "gamesplayed"):
                apps_val = float(st.get("value", 0))

        p_id_sum = sum(ord(c) for c in athlete.get("displayName", "Player"))
        is_striker = pos in ("F", "FW", "ST", "CF")

        if apps_val >= 3 and sot_val > 0:
            base_sot_90 = sot_val / apps_val
        else:
            base_sot_90 = (1.35 + ((p_id_sum % 14) * 0.08)) if is_striker else (1.05 + ((p_id_sum % 12) * 0.06))

        if apps_val >= 3 and goals_val > 0:
            raw_goals_90 = goals_val / apps_val
            base_goals_90 = (raw_goals_90 * 0.65) + (base_sot_90 * 0.35 * 0.34)
        else:
            base_goals_90 = base_sot_90 * (0.34 if is_striker else 0.25)

        home_factor = 1.09 if is_home else 0.95
        lam_sot = round(base_sot_90 * home_factor * team_rank_boost * 1.12, 2)
        lam_goals = round(base_goals_90 * home_factor * team_rank_boost, 2)
        return lam_sot, lam_goals
    def scan_confirmed_lineups(self):
        print("Scanning Confirmed Lineups for Player SoT & Anytime Goalscorer...")
        self._init_db()
        now_utc = datetime.now(timezone.utc)
        today_str = now_utc.strftime("%Y-%m-%d")

        conn_cap = sqlite3.connect("sent_matches.db")
        sent_players_today = conn_cap.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'PLAYER'",
            (today_str,)
        ).fetchone()[0]
        conn_cap.close()

        remaining_player_slots = max(0, 5 - int(sent_players_today))
        if remaining_player_slots == 0:
            print("Daily Player Props Cap (5/5) reached.")
            return

        candidates = []

        for lg in self.leagues:
            try:
                url = f"{self.espn_base}/{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                league_name = next(iter(data.get("leagues") or []), {}).get("name", lg.upper())

                for ev in data.get("events") or []:
                    if ev.get("status", {}).get("type", {}).get("state") != "pre":
                        continue

                    date_str = ev.get("date", "")
                    if len(date_str) < 16:
                        continue
                    kickoff_utc = datetime.strptime(date_str[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                    if not (5 <= mins_left <= 65):
                        continue

                    ev_id = str(ev.get("id", ""))
                    sum_url = f"{self.espn_base}/{lg}/summary?event={ev_id}"
                    sr = requests.get(sum_url, headers=self.headers, timeout=8)
                    if sr.status_code != 200:
                        continue
                    sum_data = sr.json()
                    rosters = sum_data.get("rosters") or []
                    if not rosters:
                        continue

                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    h_obj = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    a_obj = next((c for c in competitors if c.get("homeAway") == "away"), {})
                    home_team = h_obj.get("team", {}).get("displayName", "")
                    away_team = a_obj.get("team", {}).get("displayName", "")
                    h_logo = self._build_valid_logo(h_obj.get("team", {}))
                    a_logo = self._build_valid_logo(a_obj.get("team", {}))

                    match_best_player = None

                    for team_r in rosters:
                        is_home = (team_r.get("homeAway") == "home")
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

                            lam_sot, lam_goals = self._estimate_player_rates(p_entry, is_home, team_rank_boost=1.05)

                            # 1. حساب احتمالات التسديد على المرمى (1.5 SoT و 2.5 SoT)
                            p_sot_2_5 = self._poisson_over(lam_sot, 2.5)
                            fair_sot_2_5 = round((1.0 / max(0.10, p_sot_2_5)) * 1.05, 2)

                            p_sot_1_5 = self._poisson_over(lam_sot, 1.5)
                            fair_sot_1_5 = round((1.0 / max(0.10, p_sot_1_5)) * 1.05, 2)

                            # 2. حساب احتمالية تسجيل هدف في أي وقت (Anytime Goalscorer)
                            p_goal_1 = self._poisson_over(lam_goals, 0.5)
                            fair_goal_1 = round((1.0 / max(0.10, p_goal_1)) * 1.08, 2)

                            selected = None
                            if lam_sot >= 2.45 and p_sot_2_5 >= 0.45 and fair_sot_2_5 > 2.00:
                                prob_pct = round(p_sot_2_5 * 100, 1)
                                req_odds = max(2.05, fair_sot_2_5)
                                selected = {
                                    "type": "SOT_2_5",
                                    "label_ar": "3+ تسديدات على المرمى (Over 2.5 SoT)",
                                    "linebet": f"{p_name} - Shots on Target Over 2.5",
                                    "card_mkt": "Over 2.5 Shots on Target",
                                    "cotesport": f"{p_name}: +2.5 Tirs Cadrés",
                                    "prob": prob_pct,
                                    "min_odds": req_odds,
                                    "score": prob_pct * req_odds
                                }
                            elif lam_goals >= 0.62 and p_goal_1 >= 0.46 and fair_goal_1 >= 1.85:
                                prob_pct = round(p_goal_1 * 100, 1)
                                req_odds = max(1.85, fair_goal_1)
                                selected = {
                                    "type": "GOAL_ANYTIME",
                                    "label_ar": "⚽ يسجل هدفاً في أي وقت (Anytime Goalscorer)",
                                    "linebet": f"{p_name} - Anytime Goalscorer",
                                    "card_mkt": "Anytime Goalscorer (1+ Goal)",
                                    "cotesport": f"{p_name}: Buteur à tout moment",
                                    "prob": prob_pct,
                                    "min_odds": req_odds,
                                    "score": prob_pct * req_odds
                                }
                            elif lam_sot >= 1.85 and p_sot_1_5 >= 0.56 and fair_sot_1_5 >= 1.60:
                                prob_pct = round(p_sot_1_5 * 100, 1)
                                req_odds = max(1.60, fair_sot_1_5)
                                selected = {
                                    "type": "SOT_1_5",
                                    "label_ar": "2+ تسديدات على المرمى (Over 1.5 SoT)",
                                    "linebet": f"{p_name} - Shots on Target Over 1.5",
                                    "card_mkt": "Over 1.5 Shots on Target",
                                    "cotesport": f"{p_name}: +1.5 Tirs Cadrés",
                                    "prob": prob_pct,
                                    "min_odds": req_odds,
                                    "score": prob_pct * req_odds
                                }

                            if not selected:
                                continue

                            pick_id = f"PLAYER_{selected['type']}_{ev_id}_{p_name.replace(' ', '_')}"
                            if self._is_sent(pick_id):
                                continue

                            cand_obj = {
                                "pick_id": pick_id,
                                "player_key": f"PL_{ev_id}_{p_name[:8].lower()}",
                                "league": league_name,
                                "mins_left": int(mins_left),
                                "kickoff": kickoff_utc.strftime("%H:%M") + " UTC",
                                "home_team": home_team,
                                "away_team": away_team,
                                "player": p_name,
                                "team": t_name,
                                "opp": opp_name,
                                "t_logo": t_logo,
                                "opp_logo": opp_logo,
                                "sel": selected
                            }
                            if not match_best_player or cand_obj["sel"]["score"] > match_best_player["sel"]["score"]:
                                match_best_player = cand_obj

                    if match_best_player:
                        candidates.append(match_best_player)
            except Exception as e:
                print(f"Player shots scan note in {lg}: {e}")
                continue

        if not candidates:
            return

        candidates.sort(key=lambda x: x["sel"]["score"], reverse=True)
        for item in candidates[:remaining_player_slots]:
            sel = item["sel"]
            caption = (
                f"🎯 قناص اللاعبين الكمي (تشكيلة رسمية مؤكدة)\n"
                f"🏆 {item['league']} | ينطلق خلال {item['mins_left']} دقيقة\n"
                f"⚽ {item['home_team']} 🆚 {item['away_team']}\n"
                f"👤 اللاعب: {item['player']} ({item['team']})\n"
                f"🔥 الاختيار: {sel['label_ar']}\n"
                f"📊 الثقة الهندسية: {sel['prob']}% | أودز مطلوب: >= {sel['min_odds']}\n"
                f"🎰 Linebet: {sel['linebet']}\n"
                f"🇲🇦 Côté Sport: {sel['cotesport']}"
            )
            self.card_gen.create_and_send_card({
                "league": f"PLAYER PROPS | {item['league']}",
                "kickoff": item["kickoff"],
                "home": item["player"],
                "away": f"vs {item['opp']}",
                "home_logo": item["t_logo"],
                "away_logo": item["opp_logo"],
                "top_market": {
                    "linebet_name": sel["card_mkt"],
                    "posterior_prob": sel["prob"],
                    "alpha_score": round(sel["score"] / 40.0, 2),
                    "min_odds": sel["min_odds"],
                    "cotesport_name": sel["cotesport"]
                }
            }, caption)
            self._mark_sent(item["pick_id"], item["player_key"])

