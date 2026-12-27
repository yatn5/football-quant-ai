import os
import re
import base64
import sqlite3
import unicodedata
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from visual_card_generator import QuantVisualCardGenerator



def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")
SM_KEY = clean_secret("SPORTMONKS_KEY")

GENERIC_WORDS = {
    "fc",
    "afc",
    "cf",
    "sc",
    "ac",
    "as",
    "cd",
    "ud",
    "rc",
    "real",
    "club",
    "inter",
    "sporting",
    "athletic",
    "atletico",
    "united",
    "city",
    "town",
    "rovers",
    "wanderers",
    "albion",
    "olympique",
    "dynamo",
    "lokomotiv",
    "spartak",
    "cska",
    "deportivo",
    "municipal",
    "nacional",
    "union",
    "racing",
}


def normalize_text(txt):
    if not txt:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(txt))
    ascii_txt = "".join([c for c in nfkd if not unicodedata.combining(c)]).lower()
    ascii_txt = re.sub(r"[^a-z0-9\s]", " ", ascii_txt)
    tokens = [w for w in ascii_txt.split() if w not in GENERIC_WORDS and len(w) >= 2]
    return (
        " ".join(tokens).strip()
        if tokens
        else re.sub(r"[^a-z0-9\s]", "", ascii_txt).strip()
    )


class DailyQuantAuditor:
    def __init__(self):
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.espn_base = base64.b64decode(
            "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg=="
        ).decode()
        self.sm_base = base64.b64decode(
            "aHR0cHM6Ly9hcGkuc3BvcnRtb25rcy5jb20vdjMvZm9vdGJhbGwvZml4dHVyZXM="
        ).decode()
        self.tg_base = (
            base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3JnL2JvdA==").decode()
            + TG_TOKEN
        )
        self.espn_leagues = [
            "uefa.champions",
            "uefa.europa",
            "uefa.europa.conf",
            "eng.1",
            "eng.2",
            "eng.3",
            "eng.4",
            "eng.trophy",
            "eng.fa",
            "eng.league_cup",
            "esp.1",
            "esp.2",
            "esp.copa_del_rey",
            "ita.1",
            "ita.2",
            "ita.coppa_italia",
            "ger.1",
            "ger.2",
            "ger.dfb_pokal",
            "fra.1",
            "fra.2",
            "fra.coupe_de_france",
            "ned.1",
            "ned.2",
            "ned.cup",
            "por.1",
            "bel.1",
            "tur.1",
            "ind.1",
            "aus.1",
            "jpn.1",
            "kor.1",
            "chn.1",
            "tha.1",
            "ksa.1",
            "uae.1",
            "qat.1",
            "afc.champions",
            "afc.champions_2",
            "afc.cup",
            "mex.1",
            "bra.1",
            "arg.1",
            "chi.1",
            "col.1",
            "bol.1",
            "per.1",
            "ecu.1",
            "ury.1",
            "crc.1",
            "usa.1",
            "mar.1",
            "egy.1",
            "alg.1",
            "tun.1",
            "caf.champions",
            "caf.confed",
            "sco.1",
            "sco.2",
            "gre.1",
            "den.1",
            "sui.1",
            "aut.1",
            "swe.1",
            "nor.1",
            "rou.1",
            "pol.1",
            "cze.1",
            "hun.1",
            "bul.1",
            "irl.1",
            "rus.1",
            "all",
        ]

        self._init_tables()
        self._purge_corrupted_records()

    def _init_tables(self):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                rec_id TEXT PRIMARY KEY,
                day_str TEXT,
                home TEXT,
                away TEXT,
                league TEXT,
                market_ar TEXT,
                market_en TEXT,
                status TEXT DEFAULT 'PENDING',
                home_logo TEXT DEFAULT '',
                away_logo TEXT DEFAULT '',
                prob REAL DEFAULT 70.0,
                odds REAL DEFAULT 1.60
            )
        """)
        for col, col_def in [
            ("home_logo", "TEXT DEFAULT ''"),
            ("away_logo", "TEXT DEFAULT ''"),
            ("prob", "REAL DEFAULT 70.0"),
            ("odds", "REAL DEFAULT 1.60"),
        ]:
            try:
                conn.execute(f"ALTER TABLE audit_log ADD COLUMN {col} {col_def}")
            except Exception:
                pass
        conn.execute(
            "CREATE TABLE IF NOT EXISTS daily_reports (day_str TEXT PRIMARY KEY)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS weekly_reports (week_key TEXT PRIMARY KEY)"
        )
        conn.commit()
        conn.close()

    def _purge_corrupted_records(self):
        try:
            conn = sqlite3.connect("sent_matches.db")
            conn.execute("""
                DELETE FROM audit_log 
                WHERE home IS NULL OR away IS NULL 
                   OR TRIM(home) = '' OR TRIM(away) = ''
                   OR home GLOB '[0-9]*' OR away GLOB '[0-9]*'
                   OR LOWER(TRIM(away)) IN ('exotic', 'unknown', 'tbd')
            """)
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _send_instant_alert(self, text):
        if not TG_TOKEN or not TG_CHAT_ID:
            return
        try:
            requests.post(
                f"{self.tg_base}/sendMessage",
                json={"chat_id": TG_CHAT_ID, "text": text},
                timeout=12,
            )
        except Exception:
            pass

    def log_pick(
        self,
        rec_id,
        home,
        away,
        league,
        market_ar,
        market_en,
        home_logo="",
        away_logo="",
        prob=70.0,
        odds=1.60,
    ):
        h_str = str(home or "").strip()
        a_str = str(away or "").strip()
        if not h_str or not a_str or h_str.isdigit() or a_str.isdigit():
            return
        if a_str.lower() in ("exotic", "unknown", "tbd"):
            return
        day_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        clean_lg = "Brazil Série A" if "brazil" in str(league).lower() else str(league)
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            """INSERT OR IGNORE INTO audit_log
               (rec_id, day_str, home, away, league, market_ar, market_en, status, home_logo, away_logo, prob, odds)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?)""",
            (
                str(rec_id),
                day_str,
                h_str,
                a_str,
                clean_lg,
                market_ar,
                market_en,
                str(home_logo or ""),
                str(away_logo or ""),
                float(prob or 70.0),
                float(odds or 1.60),
            ),
        )
        conn.commit()
        conn.close()

    def _fetch_espn_matches_state(self):
        matches_by_id = {}
        matches_by_name = []
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})
        now_utc = datetime.now(timezone.utc)
        dates_to_check = [
            (now_utc - timedelta(days=d)).strftime("%Y%m%d") for d in range(0, 3)
        ]

        for lg in self.espn_leagues:
            for dt_str in dates_to_check:
                try:
                    url = f"{self.espn_base}/{lg}/scoreboard?dates={dt_str}"
                    r = session.get(url, timeout=5)
                    if r.status_code != 200:
                        continue
                    for ev in r.json().get("events") or []:
                        try:
                            state = (
                                ev.get("status", {}).get("type", {}).get("state", "")
                            )
                            if state not in ("post", "in"):
                                continue

                            ev_id = str(ev.get("id", ""))
                            if ev_id and ev_id in matches_by_id and lg == "all":
                                continue

                            ev_date = str(ev.get("date", ""))[:10]
                            comp = next(iter(ev.get("competitions") or []), {})
                            competitors = comp.get("competitors") or []
                            home = next(
                                (c for c in competitors if c.get("homeAway") == "home"),
                                {},
                            )
                            away = next(
                                (c for c in competitors if c.get("homeAway") == "away"),
                                {},
                            )
                            if not home or not away:
                                continue

                            h_name = normalize_text(
                                home.get("team", {}).get("displayName", "")
                            )
                            a_name = normalize_text(
                                away.get("team", {}).get("displayName", "")
                            )
                            h_ft = int(home.get("score") or 0)
                            a_ft = int(away.get("score") or 0)
                            ft_goals = h_ft + a_ft

                            h_ls = home.get("linescores") or []
                            a_ls = away.get("linescores") or []
                            has_ht_data = bool(h_ls and a_ls)
                            if has_ht_data:
                                ht_goals = int(float(h_ls[0].get("value") or 0)) + int(
                                    float(a_ls[0].get("value") or 0)
                                )
                                sh_goals = max(0, ft_goals - ht_goals)
                            else:
                                ht_goals = None
                                sh_goals = None

                            corners, away_corners, cards = 0.0, 0.0, 0.0
                            player_stats = {}
                            has_penalty = False
                            has_var = False
                            early_30_goal = False

                            if ev_id:
                                try:
                                    sum_url = (
                                        f"{self.espn_base}/{lg}/summary?event={ev_id}"
                                    )
                                    sr = session.get(sum_url, timeout=4)
                                    if sr.status_code == 200:
                                        s_json = sr.json()
                                        all_events = (
                                            (s_json.get("keyEvents") or [])
                                            + (s_json.get("scoringPlays") or [])
                                            + (s_json.get("plays") or [])
                                            + (comp.get("details") or [])
                                        )
                                        for ev_item in all_events:
                                            if not isinstance(ev_item, dict):
                                                continue
                                            ev_type = str(
                                                ev_item.get("type", {}).get("text", "")
                                            ).lower()
                                            ev_desc = str(
                                                ev_item.get("text", "")
                                            ).lower()
                                            ev_txt = f"{ev_type} {ev_desc}"

                                            is_shootout = "shootout" in ev_txt or int(ev_item.get("period", {}).get("number") or 1) >= 5
                                            if not is_shootout and (
                                                ev_item.get("penaltyKick") is True
                                                or ev_type
                                                in (
                                                    "penalty",
                                                    "penalty - scored",
                                                    "penalty - missed",
                                                    "penalty - saved",
                                                    "penalty kick",
                                                )
                                                or any(
                                                    pk in ev_txt
                                                    for pk in [
                                                        "penalty - scored",
                                                        "penalty - missed",
                                                        "penalty - saved",
                                                        "penalty kick",
                                                        "converts the penalty",
                                                        "penalty goal",
                                                        "awards a penalty",
                                                    ]
                                                )
                                            ):
                                                has_penalty = True

                                            if any(
                                                vk in ev_txt
                                                for vk in [
                                                    "var overturned",
                                                    "goal disallowed",
                                                    "disallowed by var",
                                                    "after var review",
                                                    "video review",
                                                    "overturned",
                                                ]
                                            ) and "no review" not in ev_txt and "no penalty" not in ev_txt:
                                                has_var = True
 

                                            clk_val = str(
                                                ev_item.get("clock", {}).get(
                                                    "displayValue", ""
                                                )
                                            )
                                            m_dig = re.sub(
                                                r"\D", "", clk_val.split("+")[0]
                                            )
                                            if (
                                                m_dig
                                                and int(m_dig) <= 30
                                                and (
                                                    "goal" in ev_txt
                                                    or "scored" in ev_txt
                                                )
                                            ):
                                                early_30_goal = True
                                        for t_idx, team_box in enumerate(
                                            s_json.get("boxscore", {}).get("teams")
                                            or []
                                        ):
                                            is_away_box = (
                                                team_box.get("homeAway") == "away"
                                            ) or (t_idx == 1)
                                            for st in team_box.get("statistics") or []:
                                                nm = str(st.get("name") or "").lower()
                                                val_str = str(
                                                    st.get("displayValue") or "0"
                                                ).strip()
                                                val = (
                                                    float(val_str)
                                                    if re.match(
                                                        r"^\d+(\.\d+)?$", val_str
                                                    )
                                                    else 0.0
                                                )
                                                if nm in (
                                                    "woncorners",
                                                    "corners",
                                                    "cornerkicks",
                                                ):
                                                    corners += val
                                                    if is_away_box:
                                                        away_corners = val
                                                elif nm in (
                                                    "yellowcards",
                                                    "redcards",
                                                    "yellow_cards",
                                                    "red_cards",
                                                ):
                                                    cards += val

                                        for roster_grp in s_json.get("rosters") or []:
                                            for pl in roster_grp.get("roster") or []:
                                                ath = pl.get("athlete") or {}
                                                p_nm = normalize_text(
                                                    ath.get("displayName") or ""
                                                )
                                                p_last = normalize_text(
                                                    ath.get("lastName") or ""
                                                )
                                                if not p_nm:
                                                    continue
                                                p_goals, p_sot, p_cards = 0.0, 0.0, 0.0
                                                for pst in pl.get("stats") or []:
                                                    sn = str(
                                                        pst.get("name") or ""
                                                    ).lower()
                                                    if sn in ("totalgoals", "goals"):
                                                        p_goals = float(
                                                            pst.get("value") or 0
                                                        )
                                                    elif sn == "shotsontarget":
                                                        p_sot = float(
                                                            pst.get("value") or 0
                                                        )
                                                    elif sn in ("yellowcards", "redcards", "yellow_cards", "red_cards"):
                                                        p_cards += float(
                                                            pst.get("value") or 0
                                                        )
                                                stat_entry = {
                                                    "goals": p_goals,
                                                    "sot": p_sot,
                                                    "cards": p_cards,
                                                    "last": p_last,
                                                }
                                                player_stats[p_nm] = stat_entry
                                                if p_last and len(p_last) >= 4:
                                                    player_stats[p_last] = stat_entry
                                except Exception:
                                    pass

                            prev = matches_by_id.get(ev_id)
                            if prev:
                                corners = max(corners, prev["corners"])
                                away_corners = max(away_corners, prev["away_corners"])
                                cards = max(cards, prev["cards"])
                                has_penalty = has_penalty or bool(prev["penalties"])
                                has_var = has_var or bool(prev["var_used"])
                                early_30_goal = early_30_goal or prev["early_30"]
                                if not player_stats:
                                    player_stats = prev["players"]

                            res_obj = {
                                "state": state,
                                "date": ev_date,
                                "goals": ft_goals,
                                "ht_goals": ht_goals,
                                "sh_goals": sh_goals,
                                "h_ft": h_ft,
                                "a_ft": a_ft,
                                "corners": corners,
                                "away_corners": away_corners,
                                "cards": cards,
                                "penalties": 1 if has_penalty else 0,
                                "var_used": 1 if has_var else 0,
                                "early_30": early_30_goal,
                                "home": h_name,
                                "away": a_name,
                                "players": player_stats,
                            }
                            if ev_id:
                                for prefix in (
                                    "espn_",
                                    "LIVE_",
                                    "EXOTIC_",
                                    "EXOTIC_LIVE_",
                                    "EXOTIC_SHOCK_",
                                    "",
                                ):
                                    matches_by_id[f"{prefix}{ev_id}"] = res_obj
                            matches_by_name.append(res_obj)
                        except Exception:
                            continue
                except Exception:
                    continue
        return matches_by_id, matches_by_name

    def _evaluate(self, mkt_en, res, home_name=""):
        m = mkt_en.lower()
        is_finished = res.get("state") == "post"

        if "var review" in m:
            if not is_finished:
                return "PENDING"
            return "WON" if res.get("var_used", 0) >= 1 else "VOID"

        if "penalty" in m:
            if res.get("penalties", 0) >= 1:
                return "WON"
            return "LOST" if is_finished else "PENDING"

        if "1 to 30 min" in m or "avant 30 min" in m:
            if res.get("early_30"):
                return "WON"
            if res.get("ht_goals") == 0 and res.get("ht_goals") is not None:
                return "LOST"
            return "LOST" if is_finished else "PENDING"

        if "1st half" in m:
            ht_g = res.get("ht_goals")
            if ht_g is None:
                return "VOID" if is_finished else "PENDING"
            num_1h = re.search(r"(?:over|under)\s*(\d+\.?\d*)", m)
            ln_1h = float(num_1h.group(1)) if num_1h else 0.5
            if "over" in m:
                if ht_g > ln_1h:
                    return "WON"
                return "LOST" if is_finished else "PENDING"
            if "under" in m:
                if ht_g > ln_1h:
                    return "LOST"
                return "WON" if is_finished else "PENDING"

        if "team 2 to win and to take corners" in m:
            if not is_finished:
                return "PENDING"
            if res.get("away_corners", 0) <= 0:
                return "VOID"
            return (
                "WON"
                if (
                    res.get("a_ft") > res.get("h_ft")
                    and res.get("away_corners", 0) > 4.5
                )
                else "LOST"
            )

        if "draw and total yellow cards" in m:
            if not is_finished:
                return "PENDING"
            if res.get("cards", 0) <= 0:
                return "VOID"
            return (
                "WON"
                if (res.get("h_ft") == res.get("a_ft") and res.get("cards", 0) > 3.5)
                else "LOST"
            )

        if "each team to score 2 or more" in m:
            if res.get("h_ft", 0) >= 2 and res.get("a_ft", 0) >= 2:
                return "WON"
            return "LOST" if is_finished else "PENDING"

        if "46th min or after" in m:
            if not is_finished:
                return "PENDING"
            if res.get("ht_goals") is None:
                return "VOID"
            return (
                "WON"
                if (res.get("ht_goals", 0) == 0 and res.get("goals", 0) >= 1)
                else "LOST"
            )

        if "1x2 live: w1" in m:
            if not is_finished:
                return "PENDING"
            return "WON" if res.get("h_ft", 0) > res.get("a_ft", 0) else "LOST"

        if "last to happen: goal" in m:
            if not is_finished:
                return "PENDING"
            return "WON" if res.get("goals", 0) >= 1 else "LOST"

        if "header" in m:
            if not is_finished:
                return "PENDING"
            return "VOID"

        if "1x2:" in m:
            if not is_finished:
                return "PENDING"
            if "1 (home)" in m:
                return "WON" if res.get("h_ft", 0) > res.get("a_ft", 0) else "LOST"
            if "2 (away)" in m:
                return "WON" if res.get("a_ft", 0) > res.get("h_ft", 0) else "LOST"
            if "x (draw)" in m:
                return "WON" if res.get("h_ft", 0) == res.get("a_ft", 0) else "LOST"
                
        if m.startswith("player card duo:"):
            players_map = res.get("players") or {}
            if not players_map:
                return "PENDING" if (not is_finished) else "VOID"

            duo_names = re.split(r"\s*&\s*|\s+and\s+|\s+و\s+", home_name)
            matched_any = False
            for raw_p in duo_names:
                p_full = normalize_text(raw_p)
                p_last = p_full.split()[-1] if p_full else ""
                p_data = players_map.get(p_full) or (players_map.get(p_last) if len(p_last) >= 4 else None)
                if not p_data:
                    for k, v in players_map.items():
                        if (p_full and p_full in k) or (p_last and len(p_last) >= 4 and p_last in k):
                            p_data = v
                            break
                if p_data:
                    matched_any = True
                    if float(p_data.get("cards", 0)) >= 1.0:
                        return "WON"

            if not matched_any:
                return "PENDING" if (not is_finished) else "VOID"
            return "LOST" if is_finished else "PENDING"
            
        if (
            m.startswith("player goal:")
            or m.startswith("player 2+")
            or m.startswith("player sot")
        ):
            p_full = normalize_text(home_name)
            p_last = p_full.split()[-1] if p_full else ""
            p_data = None
            players_map = res.get("players") or {}
            if p_full in players_map:
                p_data = players_map[p_full]
            elif p_last and len(p_last) >= 4 and p_last in players_map:
                p_data = players_map[p_last]
            else:
                for k, v in players_map.items():
                    if (p_full and p_full in k) or (
                        p_last and len(p_last) >= 4 and p_last in k
                    ):
                        p_data = v
                        break

            if not p_data:
                return "PENDING" if (not is_finished) else "VOID"

            if m.startswith("player goal:"):
                if p_data["goals"] >= 1:
                    return "WON"
                return "LOST" if is_finished else "PENDING"
            if m.startswith("player 2+"):
                if "shot" in m or "sot" in m:
                    if p_data["sot"] >= 2:
                        return "WON"
                    return "LOST" if is_finished else "PENDING"
                if p_data["goals"] >= 2:
                    return "WON"
                return "LOST" if is_finished else "PENDING"
            if m.startswith("player sot"):
                req_sot = 3 if "2.5" in m else (1 if "0.5" in m else 2)
                if p_data["sot"] >= req_sot:
                    return "WON"
                return "LOST" if is_finished else "PENDING"

        num = re.search(r"(?:over|under)\s*(\d+\.?\d*)", m) or re.search(
            r"(\d+\.?\d*)", m
        )
        line = float(num.group(1)) if num else 2.5
        is_under = "under" in m
        is_asian_whole = (
            (line == int(line))
            and ("corner" not in m)
            and ("card" not in m)
            and ("2nd half" not in m)
            and ("1st half" not in m)
        )

        if not is_finished:
            if is_under:
                return "PENDING"
            if "corner" in m and res["corners"] > line:
                return "WON"
            if "card" in m and res["cards"] > line:
                return "WON"
            if (
                ("over" in m or "goal" in m)
                and "corner" not in m
                and "card" not in m
                and "2nd half" not in m
                and res["goals"] > line
            ):
                return "WON"
            return "PENDING"

        if "corner" in m:
            if res["corners"] <= 0:
                return "VOID"
            return (
                ("WON" if res["corners"] < line else "LOST")
                if is_under
                else ("WON" if res["corners"] > line else "LOST")
            )
        if "card" in m:
            if res["cards"] <= 0:
                return "VOID"
            return (
                ("WON" if res["cards"] < line else "LOST")
                if is_under
                else ("WON" if res["cards"] > line else "LOST")
            )
        if "2nd half" in m:
            if res.get("sh_goals") is None:
                return "VOID"
            return (
                ("WON" if res["sh_goals"] < line else "LOST")
                if is_under
                else ("WON" if res["sh_goals"] > line else "LOST")
            )
        if is_asian_whole and not is_under:
            if res["goals"] > line:
                return "WON"
            elif res["goals"] == line:
                return "PUSH"
            return "LOST"
        if is_asian_whole and is_under:
            if res["goals"] < line:
                return "WON"
            elif res["goals"] == line:
                return "PUSH"
            return "LOST"
        if "under" in m:
            return "WON" if res["goals"] < line else "LOST"
        if "over" in m or "goal" in m:
            return "WON" if res["goals"] > line else "LOST"
        return "VOID"

    def _extract_numeric_id(self, raw_id):
        m = re.search(r"(\d{5,})", str(raw_id))
        return m.group(1) if m else None

    def _teams_strictly_match(self, target_clean, item_clean):
        if not target_clean or not item_clean:
            return False
        if target_clean == item_clean:
            return True
        t_words = set(target_clean.split())
        i_words = set(item_clean.split())
        overlap = t_words.intersection(i_words)
        if any(len(w) >= 4 for w in overlap):
            return True
        if (
            len(target_clean) >= 6
            and len(item_clean) >= 6
            and (target_clean in item_clean or item_clean in target_clean)
        ):
            return True
        return False

    def _match_from_espn(
        self, rec_id, home, away, by_id, by_name, mkt_en="", day_str=""
    ):
        clean_id = self._extract_numeric_id(rec_id) or self._extract_numeric_id(mkt_en)
        if str(rec_id) in by_id:
            return by_id[str(rec_id)]
        if clean_id and clean_id in by_id:
            return by_id[clean_id]

        target_h = home
        target_a = away
        if " vs " in str(away).lower():
            parts = re.split(r"\s+vs\s+", str(away), flags=re.IGNORECASE)
            if len(parts) >= 2:
                target_h, target_a = parts[0], parts[1]

        h_clean = normalize_text(target_h)
        a_clean = normalize_text(target_a)
        if not h_clean or not a_clean:
            return None

        for item in by_name:
            if self._teams_strictly_match(
                h_clean, item["home"]
            ) and self._teams_strictly_match(a_clean, item["away"]):
                return item
        return None

    def _send_weekly_roi_report(self, conn):
        now_utc = datetime.now(timezone.utc)
        if now_utc.weekday() != 6 or now_utc.hour < 21:
            return
        week_key = now_utc.strftime("%Y-W%W")
        if conn.execute(
            "SELECT 1 FROM weekly_reports WHERE week_key = ?", (week_key,)
        ).fetchone():
            return

        week_ago = (now_utc - timedelta(days=7)).strftime("%Y-%m-%d")
        rows = conn.execute(
            "SELECT league, market_ar, status FROM audit_log WHERE day_str >= ? AND status IN ('WON', 'LOST')",
            (week_ago,),
        ).fetchall()
        if len(rows) < 5:
            return

        lg_stats = {}
        for lg, mkt, st in rows:
            lg_stats.setdefault(lg, {"w": 0, "l": 0})
            if st == "WON":
                lg_stats[lg]["w"] += 1
            else:
                lg_stats[lg]["l"] += 1

        ranked = sorted(
            lg_stats.items(), key=lambda x: x[1]["w"] - x[1]["l"], reverse=True
        )
        top_lines = []
        for lg_name, s in ranked[:3]:
            tot = s["w"] + s["l"]
            roi = round(((s["w"] * 0.58 - s["l"]) / max(1, tot)) * 100, 1)
            top_lines.append(f"• {lg_name}: {s['w']}✅ / {s['l']}❌ (ROI: {roi:+.1f}%)")

        total_w = sum(1 for r in rows if r[2] == "WON")
        total_l = sum(1 for r in rows if r[2] == "LOST")
        win_rate = round((total_w / max(1, total_w + total_l)) * 100, 1)

        msg = (
            f"📊 التقرير الأسبوعي الموثّق للأداء ({week_key})\n"
            f"🏆 إجمالي الأسبوع: {total_w} ناجحة ✅ | {total_l} خاسرة ❌ (دقة {win_rate}%)\n\n"
            f"🥇 أقوى 3 دوريات ربحاً هذا الأسبوع:\n" + "\n".join(top_lines)
        )
        self._send_instant_alert(msg)
        conn.execute("INSERT INTO weekly_reports VALUES (?)", (week_key,))
        conn.commit()

    def run_audit_and_report(self):
        conn = sqlite3.connect("sent_matches.db")
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        three_days_ago = (datetime.now(timezone.utc) - timedelta(days=3)).strftime(
            "%Y-%m-%d"
        )
        espn_by_id, espn_by_name = self._fetch_espn_matches_state()
        pending = conn.execute(
            "SELECT rec_id, day_str, home, away, market_ar, market_en FROM audit_log WHERE status = 'PENDING' AND day_str >= ?",
            (three_days_ago,),
        ).fetchall()

        for rec_id, day_str, home, away, mkt_ar, mkt_en in pending:
            if str(rec_id).startswith("PRE_AUTO_") and (
                "yellow card" in str(mkt_en).lower() or day_str < today_str
            ):
                conn.execute(
                    "UPDATE audit_log SET status = 'VOID' WHERE rec_id = ?",
                    (rec_id,),
                )
                conn.commit()
                continue

            if conn.execute(
                "SELECT 1 FROM sent WHERE match_id = ?", (f"AUDIT_{rec_id}",)
            ).fetchone():
                conn.execute(
                    "UPDATE audit_log SET status = 'VOID' WHERE rec_id = ? AND status = 'PENDING'",
                    (rec_id,),
                )
                conn.commit()
                continue
            res = self._match_from_espn(
                rec_id, home, away, espn_by_id, espn_by_name, mkt_en, day_str
            )
            if res:
                outcome = self._evaluate(mkt_en, res, home)
                if outcome in ("WON", "LOST", "VOID", "PUSH"):
                    conn.execute(
                        "UPDATE audit_log SET status = ? WHERE rec_id = ?",
                        (outcome, rec_id),
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))",
                        (rec_id,),
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))",
                        (f"AUDIT_{rec_id}",),
                    )
                    conn.commit()
                    if outcome == "WON" and res.get("state") == "in":
                        self._send_instant_alert(
                            f"⚡ مبروك يا مديري! حسم مبكر قبل النهاية (WON ✅)\n"
                            f"⚽ {home} 🆚 {away}\n"
                            f"🎯 {mkt_ar}"
                        )
                    elif res.get("state") == "post":
                        if outcome == "VOID":
                            self._send_instant_alert(
                                f"⚖️ صافرة النهاية | النتيجة: تعادل / استرداد (VOID 🤝)\n"
                                f"⚽ {home} 🆚 {away}\n"
                                f"🎯 {mkt_ar}"
                            )
                        else:
                            icon = "ناجحة ✅" if outcome == "WON" else "خاسرة ❌"
                            self._send_instant_alert(
                                f"🏁 صافرة النهاية | النتيجة: {icon}\n"
                                f"⚽ {home} 🆚 {away}\n"
                                f"🎯 {mkt_ar}"
                            )
            elif day_str < today_str and (
                "حية" in str(mkt_ar)
                or str(rec_id).lower().startswith(("live_", "espn_"))
            ):
                conn.execute(
                    "UPDATE audit_log SET status = 'VOID' WHERE rec_id = ?", (rec_id,)
                )
            elif day_str < (datetime.now(timezone.utc) - timedelta(days=2)).strftime(
                "%Y-%m-%d"
            ):
                conn.execute(
                    "UPDATE audit_log SET status = 'VOID' WHERE rec_id = ?", (rec_id,)
                )

        try:
            hist_pending = conn.execute(
                "SELECT id, home, away, market_en, match_date FROM historical_picks WHERE outcome = 'PENDING'"
            ).fetchall()
            for hid, home, away, mkt_en, m_date in hist_pending:
                res = self._match_from_espn(
                    hid, home, away, espn_by_id, espn_by_name, mkt_en
                )
                if res:
                    outcome = self._evaluate(mkt_en, res, home)
                    if outcome in ("WON", "LOST", "VOID"):
                        conn.execute(
                            "UPDATE historical_picks SET outcome = ? WHERE id = ?",
                            (outcome, hid),
                        )
                elif m_date and str(m_date)[:10] < (
                    datetime.now(timezone.utc) - timedelta(days=2)
                ).strftime("%Y-%m-%d"):
                    conn.execute(
                        "UPDATE historical_picks SET outcome = 'VOID' WHERE id = ?",
                        (hid,),
                    )
        except Exception as e:
            print("Historical sync note:", e)

        conn.commit()
        self._send_weekly_roi_report(conn)

        three_days_limit = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
        days = conn.execute("SELECT DISTINCT day_str FROM audit_log").fetchall()
        for (day_str,) in days:
            if day_str >= today_str or day_str < three_days_limit:
                continue
            if conn.execute(
                "SELECT 1 FROM daily_reports WHERE day_str = ?", (day_str,)
            ).fetchone() or conn.execute(
                "SELECT 1 FROM sent WHERE match_id = ?", (f"DAILY_REP_{day_str}",)
            ).fetchone():
                continue
            rem = conn.execute(
                "SELECT COUNT(*) FROM audit_log WHERE day_str = ? AND status = 'PENDING'",
                (day_str,),
            ).fetchone()[0]
            rows = conn.execute(
                "SELECT home, away, market_ar, status FROM audit_log WHERE day_str = ? AND status IN ('WON','LOST')",
                (day_str,),
            ).fetchall()
            if rem == 0 and len(rows) > 0:
                won = sum(1 for r in rows if r[3] == "WON")
                lost = sum(1 for r in rows if r[3] == "LOST")
                total = won + lost
                rate = round((won / total) * 100, 1)
                msg = f"📋 خلاصة الجرد اليومي | {day_str}\n🫡 يا مديري، انتهت مباريات اليوم:\n✅ ناجحة: {won} | ❌ خاسرة: {lost} | 🏆 الدقة: {rate}%"
                self._send_instant_alert(msg)
                conn.execute("INSERT OR IGNORE INTO daily_reports VALUES (?)", (day_str,))
                conn.execute("INSERT OR IGNORE INTO sent VALUES (?, datetime('now'))", (f"DAILY_REP_{day_str}",))
                conn.commit()
        conn.close()

