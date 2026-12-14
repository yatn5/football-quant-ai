import os
import re
import math
import base64
import sqlite3
import requests
from datetime import datetime, timezone
from visual_card_generator import QuantVisualCardGenerator
from daily_auditor import DailyQuantAuditor
import unicodedata
from referee_engine import RefereeStrictnessEngine
from linebet_scanner import LinebetDirectScanner


def _norm_player(name):
    nfkd = unicodedata.normalize("NFKD", str(name or ""))
    return "".join([c for c in nfkd if not unicodedata.combining(c)]).lower().strip()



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
        self.ref_engine = RefereeStrictnessEngine()
        self.lb_scanner = LinebetDirectScanner()
        self.banned_keywords = (
            "ncaa", "college", "u17", "u18", "u19", "u20", "u21",
            "youth", "friendly", "womens", "women", "cup", "copa", "pokal", "trophy"
        )
        self.leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "uefa.champions", "uefa.europa", "por.1", "ned.1", "ksa.1"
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

    def _estimate_player_rates(self, player_obj, is_home, team_rank_boost=1.0, jersey_num=0):
        pos = (player_obj.get("position") or {}).get("abbreviation", "").upper()
        allowed_pos = ("F", "FW", "ST", "LW", "RW", "CF", "CAM", "AM")
        if pos not in allowed_pos:
            return 0.0, 0.0, 0.0

        is_striker = pos in ("F", "FW", "ST", "CF")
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

        # في حال توفر إحصائيات الموسم من ESPN (البطولات الأوروبية)
        if apps_val >= 3 and (sot_val > 0 or shots_val > 0 or goals_val > 0):
            base_sot_90 = (sot_val / apps_val) if sot_val > 0 else ((goals_val / apps_val) * 2.10)
            base_shots_90 = (shots_val / apps_val) if shots_val > 0 else (base_sot_90 * 2.35)
            if goals_val > 0:
                raw_goals_90 = goals_val / apps_val
                base_goals_90 = (raw_goals_90 * 0.72) + (base_sot_90 * 0.28 * 0.34)
            else:
                base_goals_90 = base_sot_90 * (0.35 if is_striker else 0.26)
        else:
            # محرك التقدير البديل للدوريات المحلية عندما لا ترسل ESPN إحصائيات الموسم
            # يعتمد على المركز الأساسي (راس حربة صريح أو جناح) ورقم القميص الهجومي (7, 9, 10, 11)
            elite_num = jersey_num in (7, 9, 10, 11, 19, 20)
            if is_striker:
                base_sot_90 = 2.15 if elite_num else 1.55
                base_goals_90 = 0.62 if elite_num else 0.45
            else:
                base_sot_90 = 1.65 if elite_num else 1.25
                base_goals_90 = 0.46 if elite_num else 0.34
            base_shots_90 = base_sot_90 * 2.30

        home_factor = 1.10 if is_home else 0.94
        lam_sot = round(base_sot_90 * home_factor * team_rank_boost, 2)
        lam_goals = round(base_goals_90 * home_factor * team_rank_boost, 2)
        lam_shots = round(base_shots_90 * home_factor * team_rank_boost, 2)
        return lam_sot, lam_goals, lam_shots
    def _build_diverse_sot_tickets(self, pool, max_tickets=3):
        """
        ينشئ تذاكر كومبو ذكية (حتى 3 تذاكر × 3 لاعبين = 9 لاعبين):
        ينوّع المستويات داخل التذكرة (لاعب 3+، لاعب 2+، لاعب 1+) حسب احتمالات كل لاعب.
        وإذا لم يجد 3 لاعبين يرسل تذكرة من 2 لاعبين، وإذا وجد 1 فقط يرسله وحده.
        """
        if not pool:
            return []

        remaining = list(pool)
        tickets = []

        for _ in range(max_tickets):
            if not remaining:
                break
            ticket = []
            used_players = set()

            # محاولة اختيار لاعب لكل مستوى (2.5 ثم 1.5 ثم 0.5) داخل نفس التذكرة
            for target_tier in (2.5, 1.5, 0.5):
                best_idx = None
                best_prob = -1.0
                for idx, item in enumerate(remaining):
                    if item["pick_id"] in used_players:
                        continue
                    opt = item["tiers"].get(target_tier)
                    if opt and opt["prob"] > best_prob:
                        best_prob = opt["prob"]
                        best_idx = idx
                if best_idx is not None:
                    chosen = remaining.pop(best_idx)
                    used_players.add(chosen["pick_id"])
                    ticket.append({**chosen, "sel": chosen["tiers"][target_tier]})

            # إكمال التذكرة إلى 3 لاعبين بأفضل الاحتمالات المتاحة في أي مستوى
            while len(ticket) < 3 and remaining:
                best_idx = None
                best_prob = -1.0
                best_opt = None
                for idx, item in enumerate(remaining):
                    if item["pick_id"] in used_players:
                        continue
                    for tier_val in (0.5, 1.5, 2.5):
                        opt = item["tiers"].get(tier_val)
                        if opt and opt["prob"] > best_prob:
                            best_prob = opt["prob"]
                            best_idx = idx
                            best_opt = opt
                if best_idx is not None and best_opt:
                    chosen = remaining.pop(best_idx)
                    used_players.add(chosen["pick_id"])
                    ticket.append({**chosen, "sel": best_opt})
                else:
                    break

            if ticket:
                tickets.append(ticket)

        return tickets
        
    def _compute_player_card_hazard(self, p_entry, is_home, ref_mult, opp_fouls_drawn_90, hazard_oracle_map):
        pos = str((p_entry.get("position") or {}).get("abbreviation", "")).upper()
        athlete = p_entry.get("athlete") or {}
        p_name = athlete.get("displayName", "")
        p_norm = _norm_player(p_name)

        is_core_defender = False
        if pos in ("CB", "D", "DF", "SW"):
            w_pos, is_core_defender = 1.15, True
        elif pos in ("CDM", "DM", "CM", "M", "MF"):
            w_pos, is_core_defender = 1.05, True
        elif pos in ("LB", "RB", "LWB", "RWB"):
            w_pos = 0.88
        else:
            w_pos = 0.85

        stats = p_entry.get("stats") or []
        apps, yellows, fouls = 0.0, 0.0, 0.0
        for st in stats:
            nm = str(st.get("name") or "").lower()
            if nm in ("appearances", "gamesplayed"):
                apps = float(st.get("value", 0))
            elif nm in ("yellowcards", "yellow_cards"):
                yellows = float(st.get("value", 0))
            elif nm in ("foulscommitted", "fouls"):
                fouls = float(st.get("value", 0))

        base_yc_rate = (yellows / apps) if apps >= 4 else 0.24
        fouls_90 = (fouls / apps) if apps >= 4 else 1.25

        phi_friction = fouls_90 * max(1.0, opp_fouls_drawn_90) * ref_mult
        friction_boost = 1.12 if phi_friction >= 1.85 else 1.0

        oracle_lambda = 0.0
        for k_name, lam_val in hazard_oracle_map.items():
            if p_norm in k_name or k_name in p_norm or (len(p_norm.split()[-1]) >= 4 and p_norm.split()[-1] in k_name):
                oracle_lambda = lam_val
                break

        oracle_boost = 1.18 if oracle_lambda >= 0.095 else (1.08 if oracle_lambda > 0 else 1.0)
        home_adj = 0.96 if is_home else 1.06

        p_raw = min(0.46, max(0.16, base_yc_rate * ref_mult * home_adj))
        p_adj = min(0.52, p_raw * w_pos * friction_boost * oracle_boost)
        return p_adj, is_core_defender

    def _evaluate_card_duos_for_match(self, ev_id, lg_code, league_name, kickoff_utc, mins_left, home_team, away_team, h_logo, a_logo, rosters, card_duo_slots):
        if card_duo_slots <= 0:
            return None

        ref_info = self.ref_engine.get_match_referee_profile(ev_id, lg_code)
        ref_mult = float(ref_info.get("multiplier", 1.0))
        if ref_mult < 1.15:
            return None

        lb_pcards = self.lb_scanner.get_player_cards_markets(home_team, away_team)
        duo_markets = lb_pcards.get("duo_cards") or []
        hazard_map = lb_pcards.get("first_card_hazards") or {}

        starters_map = {}
        for team_r in rosters:
            is_home = team_r.get("homeAway") == "home"
            side_key = "home" if is_home else "away"
            for p_entry in team_r.get("roster") or []:
                if not p_entry.get("starter", False):
                    continue
                athlete = p_entry.get("athlete") or {}
                p_name = athlete.get("displayName", "")
                if not p_name:
                    continue
                p_adj, is_core = self._compute_player_card_hazard(p_entry, is_home, ref_mult, 1.35, hazard_map)
                info_obj = {
                    "name": p_name,
                    "norm": _norm_player(p_name),
                    "last": _norm_player(p_name).split()[-1],
                    "side": side_key,
                    "p_adj": p_adj,
                    "is_core": is_core,
                }
                starters_map[info_obj["norm"]] = info_obj

        if len(starters_map) < 10:
            return None

        def _match_starter(lb_player_name):
            n_lb = _norm_player(lb_player_name)
            if n_lb in starters_map:
                return starters_map[n_lb]
            parts = [w for w in n_lb.split() if len(w) >= 4]
            for st_obj in starters_map.values():
                if any(w in st_obj["norm"] for w in parts):
                    return st_obj
            return None

        if duo_markets:
            best_duo = None
            for duo in duo_markets:
                s1 = _match_starter(duo["p1"])
                s2 = _match_starter(duo["p2"])
                if not s1 or not s2 or s1["norm"] == s2["norm"]:
                    continue

                pa, pb = s1["p_adj"], s2["p_adj"]
                rho = 0.18 if s1["side"] == s2["side"] else 0.06
                p_union = min(0.84, max(0.05, 1.0 - ((1.0 - pa) * (1.0 - pb)) + (rho * math.sqrt(pa * (1.0 - pa) * pb * (1.0 - pb)))))
                lb_odds = float(duo["odds"])
                ev_val = (p_union * lb_odds) - 1.0

                if p_union >= 0.58 and ev_val >= 0.15:
                    pick_id = f"PLAYER_CARD_DUO_{ev_id}_{s1['last']}_{s2['last']}"
                    if self._is_sent_or_match_used(pick_id, ev_id, "PLAYER_CARD_DUO"):
                        continue
                    cand = {
                        "pick_id": pick_id, "ev_id": ev_id, "league": league_name,
                        "mins_left": int(mins_left), "kickoff": kickoff_utc.strftime("%H:%M") + " UTC",
                        "home_team": home_team, "away_team": away_team, "h_logo": h_logo, "a_logo": a_logo,
                        "p1": s1["name"], "p2": s2["name"], "prob": round(p_union * 100, 1),
                        "odds_verified": True, "display_odds": lb_odds, "db_odds": lb_odds,
                        "ev_pct": round(ev_val * 100, 1), "ref_label": ref_info.get("label", f"حكم صارم ×{ref_mult}"),
                        "raw_label": duo["raw_label"],
                    }
                    if not best_duo or cand["ev_pct"] > best_duo["ev_pct"]:
                        best_duo = cand
            if best_duo:
                return best_duo

        if ref_mult < 1.18:
            return None

        core_starters = [s for s in starters_map.values() if s["is_core"]]
        core_starters.sort(key=lambda x: x["p_adj"], reverse=True)
        if len(core_starters) >= 2:
            s1, s2 = core_starters[0], core_starters[1]
            pa, pb = s1["p_adj"], s2["p_adj"]
            rho = 0.18 if s1["side"] == s2["side"] else 0.06
            p_union = min(0.84, max(0.05, 1.0 - ((1.0 - pa) * (1.0 - pb)) + (rho * math.sqrt(pa * (1.0 - pa) * pb * (1.0 - pb)))))
            if p_union >= 0.58:
                pick_id = f"PLAYER_CARD_DUO_{ev_id}_{s1['last']}_{s2['last']}"
                if not self._is_sent_or_match_used(pick_id, ev_id, "PLAYER_CARD_DUO"):
                    req_min_odds = round(1.15 / p_union, 2)
                    return {
                        "pick_id": pick_id, "ev_id": ev_id, "league": league_name,
                        "mins_left": int(mins_left), "kickoff": kickoff_utc.strftime("%H:%M") + " UTC",
                        "home_team": home_team, "away_team": away_team, "h_logo": h_logo, "a_logo": a_logo,
                        "p1": s1["name"], "p2": s2["name"], "prob": round(p_union * 100, 1),
                        "odds_verified": False, "display_odds": req_min_odds, "db_odds": 0.0,
                        "ev_pct": 15.0, "ref_label": ref_info.get("label", f"حكم صارم ×{ref_mult}"),
                        "raw_label": f"{s1['name']} & {s2['name']} - At least one yellow card",
                    }
        return None

    def scan_confirmed_lineups(self):
        print("Scanning Elite Lineups for Flexible Goalscorer & Diverse Multi-Tier SoT Combos...")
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

        conn_c2 = sqlite3.connect("sent_matches.db")
        sent_card_duos = conn_c2.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'PLAYER_CARD_DUO'",
            (today_str,),
        ).fetchone()[0]
        conn_c2.close()

        scorer_slots = max(0, 6 - int(sent_scorers))
        combo_slots = max(0, 9 - int(sent_combos))
        combo_player_slots = max(0, 9 - int(sent_combos))
        card_duo_slots = max(0, 3 - int(sent_card_duos))
        if scorer_slots == 0 and combo_slots == 0 and card_duo_slots == 0:
            return

        goal_candidates = []
        sot_combo_pool = []
        card_duo_candidates = []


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
                    kickoff_utc = datetime.strptime(
                        date_str[:16], "%Y-%m-%dT%H:%M"
                    ).replace(tzinfo=timezone.utc)
                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                    if not (1 <= mins_left <= 85):
                        continue

                    ev_id = str(ev.get("id", ""))
                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    h_obj = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    a_obj = next((c for c in competitors if c.get("homeAway") == "away"), {})
                    home_team = h_obj.get("team", {}).get("displayName", "")
                    away_team = a_obj.get("team", {}).get("displayName", "")
                    if any(bk in f"{league_name} {home_team} {away_team}".lower() for bk in self.banned_keywords):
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
                    duo_pick = self._evaluate_card_duos_for_match(
                        ev_id, lg, league_name, kickoff_utc, mins_left,
                        home_team, away_team, h_logo, a_logo, rosters, card_duo_slots
                    )
                    if duo_pick:
                        card_duo_candidates.append(duo_pick)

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

                            j_str = re.sub(r"\D", "", str(p_entry.get("jersey") or athlete.get("jersey") or "0"))
                            j_num = int(j_str) if j_str else 0

                            lam_sot, lam_goals, _ = self._estimate_player_rates(
                                p_entry, is_home, team_rank_boost=1.05, jersey_num=j_num
                            )
                            if lam_sot <= 0 and lam_goals <= 0:
                                continue

                            # 1. تقييم سوق الهدافين (Anytime Goalscorer)
                            p_goal_1 = self._poisson_over(lam_goals, 0.5)
                            if lam_goals >= 0.48 and p_goal_1 >= 0.39:
                                g_pick_id = f"PLAYER_GOAL_{ev_id}_{p_name.replace(' ', '_')}"
                                if not self._is_sent_or_match_used(g_pick_id, ev_id, "PLAYER_GOAL"):
                                    prob_pct = round(p_goal_1 * 100, 1)
                                    g_obj = {
                                        "pick_id": g_pick_id,
                                        "ev_id": ev_id,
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
                                        "prob": prob_pct,
                                    }
                                    if not best_match_scorer or g_obj["prob"] > best_match_scorer["prob"]:
                                        best_match_scorer = g_obj

                            # 2. تقييم مستويات التسديدات على المرمى (0.5 / 1.5 / 2.5 SoT)
                            p_sot_2_5 = self._poisson_over(lam_sot, 2.5)
                            p_sot_1_5 = self._poisson_over(lam_sot, 1.5)
                            p_sot_0_5 = self._poisson_over(lam_sot, 0.5)

                            tiers = {}
                            if lam_sot >= 2.25 and p_sot_2_5 >= 0.42:
                                tiers[2.5] = {
                                    "line_val": 2.5,
                                    "line_label": "3+ تسديدات على المرمى (Over 2.5 SoT)",
                                    "en_label": f"{p_name} - Over 2.5 Shots on Target",
                                    "cs_label": f"{p_name}: +2.5 Tirs Cadrés",
                                    "prob": round(p_sot_2_5 * 100, 1),
                                }
                            if lam_sot >= 1.75 and p_sot_1_5 >= 0.56:
                                tiers[1.5] = {
                                    "line_val": 1.5,
                                    "line_label": "2+ تسديدة على المرمى (Over 1.5 SoT)",
                                    "en_label": f"{p_name} - Over 1.5 Shots on Target",
                                    "cs_label": f"{p_name}: +1.5 Tirs Cadrés",
                                    "prob": round(p_sot_1_5 * 100, 1),
                                }
                            if lam_sot >= 1.25 and p_sot_0_5 >= 0.71:
                                tiers[0.5] = {
                                    "line_val": 0.5,
                                    "line_label": "1+ تسديدة على المرمى (Over 0.5 SoT)",
                                    "en_label": f"{p_name} - Over 0.5 Shots on Target",
                                    "cs_label": f"{p_name}: +0.5 Tirs Cadrés",
                                    "prob": round(p_sot_0_5 * 100, 1),
                                }

                            if tiers:
                                s_pick_id = f"PLAYER_SOT_{ev_id}_{p_name.replace(' ', '_')}"
                                if not self._is_sent_or_match_used(s_pick_id, ev_id, "PLAYER_COMBO"):
                                    max_p = max(v["prob"] for v in tiers.values())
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
                                        "tiers": tiers,
                                        "max_prob": max_p,
                                    }
                                    if not best_match_sot or s_obj["max_prob"] > best_match_sot["max_prob"]:
                                        best_match_sot = s_obj

                    if best_match_scorer:
                        goal_candidates.append(best_match_scorer)
                    if best_match_sot:
                        sot_combo_pool.append(best_match_sot)
            except Exception as e:
                print(f"Player scan note in {lg}: {e}")
                continue
        if card_duo_candidates and card_duo_slots > 0:
            card_duo_candidates.sort(key=lambda x: (1 if x["odds_verified"] else 0, x["ev_pct"], x["prob"]), reverse=True)
            for item in card_duo_candidates[:card_duo_slots]:
                duo_title = f"{item['p1']} & {item['p2']}"
                odds_txt = (
                    f"💰 أودز Linebet المؤكد: {item['display_odds']} (+{item['ev_pct']}% EV)"
                    if item["odds_verified"]
                    else f"⚠️ الأودز الحي غير متاح | ادخل فقط إذا وجدته >= {item['display_odds']}"
                )
                caption = (
                    f"🟨 قناص بطاقات اللاعبين الثنائية (تشكيلة أساسية مؤكدة)\n"
                    f"🏆 {item['league']} | ينطلق خلال {item['mins_left']} دقيقة\n"
                    f"⚔️ {item['home_team']} 🆚 {item['away_team']}\n"
                    f"👥 الثنائي: {item['p1']} أو {item['p2']}\n"
                    f"🎯 السوق: واحد على الأقل سيحصل على بطاقة صفراء\n"
                    f"📊 الاحتمال الاتحادي: {item['prob']}%\n"
                    f"{odds_txt}\n"
                    f"⚖️ {item['ref_label']}\n"
                    f"🎰 Linebet: {item['raw_label']}"
                )
                self.card_gen.create_and_send_card(
                    {
                        "league": f"CARD DUO SNIPER | {item['league']}",
                        "kickoff": item["kickoff"],
                        "home": item["p1"],
                        "away": item["p2"],
                        "home_logo": item["h_logo"],
                        "away_logo": item["a_logo"],
                        "top_market": {
                            "linebet_name": f"{duo_title} - At Least One Yellow Card",
                            "posterior_prob": item["prob"],
                            "alpha_score": round(item["ev_pct"] / 10.0, 2),
                            "min_odds": item["display_odds"],
                            "cotesport_name": f"Carton: {item['p1']} ou {item['p2']}",
                        },
                    },
                    caption,
                )
                self._mark_sent(item["pick_id"], item["ev_id"], "PLAYER_CARD_DUO")
                DailyQuantAuditor().log_pick(
                    item["pick_id"], duo_title, f"{item['home_team']} vs {item['away_team']}",
                    item["league"], f"🟨 بطاقة ثنائية: {duo_title}",
                    f"Player Card Duo: {duo_title} ({item['ev_id']})",
                    item["h_logo"], item["a_logo"], prob=item["prob"], odds=item["db_odds"]
                )
                
        # إرسال الهدافين (كومبو 3 أو 2 أو هداف واحد حسب المتوفر)
        if goal_candidates and scorer_slots > 0:
            goal_candidates.sort(key=lambda x: x["prob"], reverse=True)
            selected_scorers = goal_candidates[:scorer_slots]
            g_chunks = [selected_scorers[i : i + 3] for i in range(0, len(selected_scorers), 3)]

            for g_idx, g_group in enumerate(g_chunks, 1):
                g_len = len(g_group)
                if g_len == 1:
                    item = g_group[0]
                    caption = (
                        f"⚽ قناص الهدافين الفردي (تشكيلة رسمية مؤكدة)\n"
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
                else:
                    avg_gp = round(sum(x["prob"] for x in g_group) / g_len, 1)
                    g_lines = [
                        f"⚽ كومبو الهدافين #{g_idx} ({g_len} {'هدافين' if g_len == 2 else 'هدافين'})",
                        f"📊 متوسط الثقة الإحصائية: {avg_gp}% | ⚠️ السعر: تحقق من Linebet\n",
                    ]
                    g_cards = []
                    for idx, item in enumerate(g_group, 1):
                        g_lines.append(
                            f"{idx}. 👤 {item['player']} ({item['team']} vs {item['opp']})\n"
                            f"   🔥 يسجل هدفاً في أي وقت (Anytime Goalscorer) | ثقة {item['prob']}%\n"
                            f"   🎰 {item['player']} - Anytime Goalscorer"
                        )
                        g_cards.append(
                            {
                                "league": f"GOAL COMBO #{g_idx} | {item['league']}",
                                "kickoff": item["kickoff"],
                                "home": item["player"],
                                "away": item["opp"],
                                "home_logo": item["t_logo"],
                                "away_logo": item["opp_logo"],
                                "top_market": {
                                    "linebet_name": f"{item['player']} - Anytime Goalscorer",
                                    "posterior_prob": item["prob"],
                                    "alpha_score": 1.80,
                                    "min_odds": 0.0,
                                    "cotesport_name": f"{item['player']}: Buteur",
                                },
                            }
                        )
                        self._mark_sent(item["pick_id"], item["ev_id"], "PLAYER_GOAL")
                        DailyQuantAuditor().log_pick(
                            item["pick_id"],
                            item["player"],
                            f"{item['home_team']} vs {item['away_team']}",
                            item["league"],
                            f"⚽ كومبو هدافين: {item['player']}",
                            f"Player Goal: {item['player']} ({item['ev_id']})",
                            item["t_logo"],
                            item["opp_logo"],
                            prob=item["prob"],
                            odds=0.0,
                        )
                    self.card_gen.create_and_send_batch_board(g_cards, "\n".join(g_lines))

        # إرسال كومبو التسديدات المتنوع (حتى 3 تذاكر × 3 لاعبين = 9 لاعبين، أو 2 أو 1 حسب المتوفر)
        if sot_combo_pool and combo_player_slots > 0:
            sot_combo_pool.sort(key=lambda x: x["max_prob"], reverse=True)
            max_t = max(1, combo_player_slots // 3)
            tickets = self._build_diverse_sot_tickets(
                sot_combo_pool[:combo_player_slots], max_tickets=max_t
            )

            for ticket_idx, group in enumerate(tickets, 1):
                g_len = len(group)
                avg_prob = round(sum(item["sel"]["prob"] for item in group) / g_len, 1)
                count_lbl = (
                    "3 لاعبين"
                    if g_len == 3
                    else ("لاعبين اثنين" if g_len == 2 else "لاعب واحد فقط")
                )

                lines = [
                    f"🎯 تذكرة التسديدات المؤطرة المتنوعة #{ticket_idx} ({count_lbl})",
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


