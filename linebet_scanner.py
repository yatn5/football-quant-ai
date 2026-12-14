import base64
import re
import sqlite3
import requests
from datetime import datetime, timezone


class LinebetDirectScanner:
    def __init__(self):
        self.lb_feed = base64.b64decode(
            "aHR0cHM6Ly9saW5lYmV0LmNvbS9MaW5lRmVlZC9HZXQxXzJfeHBvcnQ="
        ).decode()
        self.lb_game = base64.b64decode(
            "aHR0cHM6Ly9saW5lYmV0LmNvbS9MaW5lRmVlZC9HZXRHYW1lWmlw"
        ).decode()
        self.headers = {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15",
            "Accept": "application/json",
        }
        self.cache = {}
        self.cache_ts = {}

    def _is_fresh(self, key, max_age_sec=240):
        ts = self.cache_ts.get(key, 0)
        if ts <= 0:
            return False
        return (int(datetime.now(timezone.utc).timestamp()) - ts) <= max_age_sec

    def fetch_all_daily_events(self):
        """يمسح واجهة Linebet ويسحب قائمة مباريات كرة القدم الحقيقية مع الطابع الزمني"""
        if "events" in self.cache and self._is_fresh("events", 300):
            return self.cache["events"]

        params = {
            "sports": "1",
            "count": "400",
            "lng": "en",
            "tf": "2200000",
            "tz": "0",
            "mode": "4",
        }
        events = []
        now_ts = int(datetime.now(timezone.utc).timestamp())
        try:
            r = requests.get(
                self.lb_feed, params=params, headers=self.headers, timeout=12
            )
            if r.status_code == 200:
                val = r.json().get("Value") or []
                for item in val:
                    gid = item.get("I")
                    home = str(item.get("O1") or "").strip()
                    away = str(item.get("O2") or "").strip()
                    league = str(item.get("L") or "").strip()
                    start_ts = int(item.get("S") or 0)
                    if (
                        gid
                        and home
                        and away
                        and "esports" not in league.lower()
                        and "fifa" not in league.lower()
                    ):
                        events.append(
                            {
                                "lb_id": gid,
                                "home": home,
                                "away": away,
                                "league": league,
                                "start_ts": start_ts,
                                "fetched_ts": now_ts,
                            }
                        )
        except Exception as e:
            print(f"Linebet feed note: {e}")

        self.cache["events"] = events
        self.cache_ts["events"] = now_ts
        return events
    def _find_match_id(self, home_name, away_name):
        events = self.fetch_all_daily_events()
        if not events:
            return None
        h_tok = home_name.lower()[:5]
        a_tok = away_name.lower()[:5]
        for ev in events:
            if h_tok in ev["home"].lower() and a_tok in ev["away"].lower():
                return ev["lb_id"]
        return None

    def get_player_cards_markets(self, home_name, away_name):
        target_id = self._find_match_id(home_name, away_name)
        if not target_id:
            return {"first_card_hazards": {}, "duo_cards": []}

        cache_k = f"pcards_{target_id}"
        if cache_k in self.cache and self._is_fresh(cache_k, 180):
            return self.cache[cache_k]

        result = {"first_card_hazards": {}, "duo_cards": []}
        try:
            params = {
                "id": target_id,
                "lng": "en",
                "cfview": "0",
                "isSubGames": "true",
                "GroupEvents": "true",
            }
            r = requests.get(
                self.lb_game, params=params, headers=self.headers, timeout=10
            )
            if r.status_code == 200:
                val = r.json().get("Value") or {}
                for sg in val.get("SG") or []:
                    tg = str(sg.get("TG") or "").lower()
                    if "player" not in tg and "card" not in tg and "booking" not in tg:
                        continue
                    for grp in sg.get("GE") or []:
                        gn = str(grp.get("GN") or tg).lower()
                        for sub in grp.get("E") or []:
                            for out in sub:
                                coef = float(out.get("C") or 0)
                                pl_raw = str(out.get("PL") or out.get("N") or "").strip()
                                if coef <= 1.05 or not pl_raw:
                                    continue
                                pl_low = pl_raw.lower()
                                if "first" in gn or "1st" in gn:
                                    if 5.0 <= coef <= 25.0:
                                        clean_p = re.sub(r"\(.*?\)", "", pl_low).strip()
                                        result["first_card_hazards"][clean_p] = round(1.0 / coef, 4)
                                elif ("at least one" in pl_low or " and " in pl_low or " & " in pl_low) and ("card" in gn or "booking" in gn or "yellow" in gn):
                                    if 1.95 <= coef <= 3.60:
                                        pair_txt = re.split(r"\s*-\s*at least|\s*\(at least", pl_raw, flags=re.IGNORECASE)[0].strip()
                                        players = re.split(r"\s+and\s+|\s*&\s*|\s*,\s*", pair_txt, flags=re.IGNORECASE)
                                        if len(players) == 2:
                                            p1, p2 = players[0].strip(), players[1].strip()
                                            if len(p1) >= 3 and len(p2) >= 3:
                                                result["duo_cards"].append({"p1": p1, "p2": p2, "odds": coef, "raw_label": pl_raw})
        except Exception as e:
            print(f"Player cards parse note: {e}")

        self.cache[cache_k] = result
        self.cache_ts[cache_k] = int(datetime.now(timezone.utc).timestamp())
        return result
        
    def get_real_market_odds_for_match(self, home_name, away_name):
        """يسحب الأسعار الحقيقية من صفحة المباراة في Linebet للأهداف والركنيات والبطاقات"""
        events = self.fetch_all_daily_events()
        if not events:
            return {}

        h_tok = home_name.lower()[:5]
        a_tok = away_name.lower()[:5]
        target_id = None
        for ev in events:
            if h_tok in ev["home"].lower() and a_tok in ev["away"].lower():
                target_id = ev["lb_id"]
                break

        if not target_id:
            return {}
        if target_id in self.cache and self._is_fresh(target_id, 180):
            return self.cache[target_id]

        now_ts = int(datetime.now(timezone.utc).timestamp())
        odds_map = {"totals": [], "corners": [], "cards": [], "fetched_ts": now_ts}
        try:
            params = {
                "id": target_id,
                "lng": "en",
                "cfview": "0",
                "isSubGames": "true",
                "GroupEvents": "true",
            }
            r = requests.get(
                self.lb_game, params=params, headers=self.headers, timeout=10
            )
            if r.status_code == 200:
                val = r.json().get("Value") or {}
                for grp in val.get("GE") or []:
                    if grp.get("G") == 17:
                        for sub in grp.get("E") or []:
                            for outcome in sub:
                                t_code = outcome.get("T")
                                coef = float(outcome.get("C") or 0)
                                pt = float(outcome.get("P") or 0)
                                if 1.50 < coef <= 2.60 and pt > 0:
                                    side = (
                                        "Over"
                                        if t_code == 9
                                        else ("Under" if t_code == 10 else "")
                                    )
                                    if side:
                                        odds_map["totals"].append(
                                            {"side": side, "line": pt, "odds": coef}
                                        )

                for sg in val.get("SG") or []:
                    tg = str(sg.get("TG") or "").lower()
                    cat = (
                        "corners"
                        if "corner" in tg
                        else ("cards" if ("card" in tg or "booking" in tg) else None)
                    )
                    if cat:
                        for grp in sg.get("GE") or []:
                            for sub in grp.get("E") or []:
                                for outcome in sub:
                                    coef = float(outcome.get("C") or 0)
                                    pt = float(outcome.get("P") or 0)
                                    t_code = outcome.get("T")
                                    if 1.50 < coef <= 2.60 and pt > 0:
                                        side = (
                                            "Over"
                                            if t_code == 9
                                            else ("Under" if t_code == 10 else "")
                                        )
                                        if side:
                                            odds_map[cat].append(
                                                {"side": side, "line": pt, "odds": coef}
                                            )
        except Exception as e:
            print(f"Linebet match parse note: {e}")

        self.cache[target_id] = odds_map
        self.cache_ts[target_id] = now_ts
        return odds_map

    def scan_linebet_vs_sharp_gaps(self, odds_comparator):
        """يقارن أسعار Linebet المباشرة مع البورصة الحادة مع التحقق الزمني من التأخر الحقيقي"""
        sharp_games = odds_comparator._fetch_live_market()
        if not sharp_games:
            return []

        now_ts = int(datetime.now(timezone.utc).timestamp())
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS lb_lag_tracker (
                gap_key TEXT PRIMARY KEY,
                first_sharp REAL,
                first_lb REAL,
                first_ts INTEGER,
                last_ts INTEGER
            )
        """)

        gaps = []
        for g in sharp_games[:35]:
            home = g.get("home_team", "")
            away = g.get("away_team", "")
            league = g.get("sport_title", "")
            kickoff = g.get("commence_time", "")[:16].replace("T", " ")

            sharp_totals = {}
            sharp_sources = {}
            for bk in g.get("bookmakers", []):
                b_key = bk.get("key", "")
                if b_key in ("pinnacle", "betfair_ex_eu", "matchbook"):
                    for m in bk.get("markets", []):
                        if m.get("key") == "totals":
                            for out in m.get("outcomes", []):
                                pt = out.get("point")
                                pr = float(out.get("price") or 0)
                                if pt is not None and pr > 1.25:
                                    k = (out.get("name", ""), float(pt))
                                    sharp_totals[k] = pr
                                    sharp_sources[k] = b_key

            if not sharp_totals:
                continue

            lb_odds = self.get_real_market_odds_for_match(home, away)
            fetched_ts = int(lb_odds.get("fetched_ts", 0))
            if not lb_odds or (now_ts - fetched_ts) > 240:
                continue

            for item in lb_odds.get("totals", []):
                key = (item["side"], float(item["line"]))
                if key in sharp_totals:
                    s_price = sharp_totals[key]
                    lb_price = item["odds"]
                    ev_pct = round(((lb_price / s_price) - 1.0) * 100, 1)
                    if 6.0 <= ev_pct <= 25.0 and lb_price > 1.50:
                        g_key = f"{home[:6].lower()}_{away[:6].lower()}_{item['side']}_{item['line']}"
                        row = conn.execute(
                            "SELECT first_sharp, first_lb, first_ts FROM lb_lag_tracker WHERE gap_key = ?",
                            (g_key,),
                        ).fetchone()

                        if not row:
                            conn.execute(
                                "INSERT INTO lb_lag_tracker VALUES (?, ?, ?, ?, ?)",
                                (g_key, s_price, lb_price, now_ts, now_ts),
                            )
                            lag_status = "POTENTIAL_NEW_GAP"
                            lag_mins = 0
                        else:
                            f_sharp, f_lb, f_ts = row
                            conn.execute(
                                "UPDATE lb_lag_tracker SET last_ts = ? WHERE gap_key = ?",
                                (now_ts, g_key),
                            )
                            lag_mins = max(0, int((now_ts - int(f_ts)) / 60))
                            # تأخر مؤكد: البورصة انخفضت أو بقيت منخفضة بينما Linebet لم يعدل سعره القديم
                            if lag_mins >= 5 and lb_price >= float(f_lb):
                                lag_status = "CONFIRMED_LAG"
                            else:
                                lag_status = "POTENTIAL_GAP"

                        gaps.append(
                            {
                                "alert_id": f"EXOTIC_LBGAP_{home}_{away}_{item['side']}_{item['line']}",
                                "lag_status": lag_status,
                                "home": home,
                                "away": away,
                                "league": league,
                                "kickoff": kickoff,
                                "mkt_en": f"Total {item['side']} {item['line']}",
                                "mkt_cs": f"{'Plus de' if item['side'] == 'Over' else 'Moins de'} {item['line']} Buts",
                                "sharp_odds": round(s_price, 2),
                                "lb_odds": lb_price,
                                "ev_pct": ev_pct,
                                "lag_mins": lag_mins,
                                "ref_bookie": sharp_sources.get(key, "Pinnacle"),
                                "data_quality": f"{lag_status} ({lag_mins}m)",
                                "detected_ts": now_ts,
                            }
                        )
        conn.commit()
        conn.close()
        gaps.sort(
            key=lambda x: (1 if x["lag_status"] == "CONFIRMED_LAG" else 0, x["ev_pct"]),
            reverse=True,
        )
        return gaps[:4]
