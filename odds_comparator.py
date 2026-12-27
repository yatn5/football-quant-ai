import sqlite3
import requests
import statistics
import base64
from datetime import datetime, timezone


class LiveBookieComparator:
    def __init__(self, odds_api_key):
        self.api_key = odds_api_key
        self.base_url = base64.b64decode(
            "aHR0cHM6Ly9hcGkudGhlLW9kZHMtYXBpLmNvbS92NC9zcG9ydHMvdXBjb21pbmcvb2Rkcw=="
        ).decode()
        self.cached_odds = None
        self.last_fetch_ts = 0
        self.stop_words = {
            "club",
            "city",
            "united",
            "real",
            "athletic",
            "sporting",
            "inter",
            "fc",
            "sc",
            "cf",
        }
        self._init_price_db()

    def _init_price_db(self):
        try:
            conn = sqlite3.connect("sent_matches.db")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS morning_opening_lines (
                    day_str TEXT,
                    line_key TEXT,
                    open_odds REAL,
                    open_ts INTEGER DEFAULT 0,
                    last_odds REAL DEFAULT 0,
                    last_ts INTEGER DEFAULT 0,
                    line_point REAL DEFAULT 0.0,
                    PRIMARY KEY (day_str, line_key)
                )
            """)
            for col, col_def in [
                ("open_ts", "INTEGER DEFAULT 0"),
                ("last_odds", "REAL DEFAULT 0"),
                ("last_ts", "INTEGER DEFAULT 0"),
                ("line_point", "REAL DEFAULT 0.0"),
            ]:
                try:
                    conn.execute(
                        f"ALTER TABLE morning_opening_lines ADD COLUMN {col} {col_def}"
                    )
                except Exception:
                    pass
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _fetch_live_market(self):
        now_ts = int(datetime.now(timezone.utc).timestamp())
        if self.cached_odds is not None and (now_ts - self.last_fetch_ts) <= 300:
            return self.cached_odds
        if not self.api_key:
            self.cached_odds = []
            return []

        params = {
            "apiKey": self.api_key,
            "regions": "eu,uk",
            "markets": "h2h,totals",
            "oddsFormat": "decimal",
        }
        try:
            res = requests.get(self.base_url, params=params, timeout=10)
            if res.status_code == 200:
                self.cached_odds = res.json()
                self.last_fetch_ts = now_ts
                return self.cached_odds
        except Exception:
            pass
        self.cached_odds = []
        return []

    def get_feed_freshness_seconds(self):
        if self.last_fetch_ts <= 0:
            return -1
        return max(0, int(datetime.now(timezone.utc).timestamp()) - self.last_fetch_ts)

    def _minutes_to_kickoff(self, commence_iso):
        if not commence_iso:
            return -999
        try:
            dt = datetime.fromisoformat(commence_iso.replace("Z", "+00:00"))
            now = datetime.now(timezone.utc)
            return (dt - now).total_seconds() / 60.0
        except Exception:
            return -999

    def _clean_team_tokens(self, name):
        tokens = [
            w
            for w in str(name).lower().split()
            if len(w) > 3 and w not in self.stop_words
        ]
        return tokens if tokens else [str(name).lower()[:5]]

    def _record_odds_movement(self, conn, today_str, l_key, cur_price, pt_val, now_ts):
        row = conn.execute(
            "SELECT open_odds, open_ts, last_odds, last_ts FROM morning_opening_lines WHERE day_str = ? AND line_key = ?",
            (today_str, l_key),
        ).fetchone()
        if not row:
            conn.execute(
                """INSERT OR IGNORE INTO morning_opening_lines
                   (day_str, line_key, open_odds, open_ts, last_odds, last_ts, line_point)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (today_str, l_key, cur_price, now_ts, cur_price, now_ts, pt_val),
            )
            return cur_price, now_ts, cur_price, now_ts
        open_odds, open_ts, prev_odds, prev_ts = row
        if not open_ts:
            open_ts = now_ts
        conn.execute(
            """UPDATE morning_opening_lines
               SET last_odds = ?, last_ts = ?, open_ts = ?, line_point = ?
               WHERE day_str = ? AND line_key = ?""",
            (cur_price, now_ts, open_ts, pt_val, today_str, l_key),
        )
        return (
            float(open_odds),
            int(open_ts),
            float(prev_odds or open_odds),
            int(prev_ts or open_ts),
        )

    def get_live_bookie_odds(self, home_team, away_team, target_line=2.5):
        try:
            games = self._fetch_live_market()
            if not games:
                return None, ""

            home_words = self._clean_team_tokens(home_team)
            away_words = self._clean_team_tokens(away_team)

            for g in games:
                if not str(g.get("sport_key", "")).startswith("soccer_"):
                    continue
                if self._minutes_to_kickoff(g.get("commence_time", "")) < 5:
                    continue

                g_home = g.get("home_team", "").lower()
                g_away = g.get("away_team", "").lower()

                if any(w in g_home for w in home_words) and any(
                    w in g_away for w in away_words
                ):
                    money_flows = []
                    for m_key in ["totals", "h2h"]:
                        sharp_prices = {}
                        all_market_prices = {}
                        soft_best = {}

                        for bookie in g.get("bookmakers", []):
                            b_key = bookie.get("key", "")
                            b_title = bookie.get("title", "Bookie")
                            for m in bookie.get("markets", []):
                                if m.get("key") == m_key:
                                    for out in m.get("outcomes", []):
                                        label = f"{out.get('name', '')} {out.get('point', '')}".strip()
                                        price = float(out.get("price", 0))
                                        if price <= 1.05 or price >= 15.0:
                                            continue
                                        all_market_prices.setdefault(label, []).append(
                                            price
                                        )
                                        if b_key in (
                                            "pinnacle",
                                            "betfair_ex_eu",
                                            "matchbook",
                                        ):
                                            sharp_prices[label] = price
                                        else:
                                            if (
                                                label not in soft_best
                                                or price > soft_best[label]["price"]
                                            ):
                                                soft_best[label] = {
                                                    "price": price,
                                                    "bookie": b_title,
                                                }

                        for label, prices_list in all_market_prices.items():
                            if label not in soft_best or len(prices_list) < 4:
                                continue
                            med_price = statistics.median(prices_list)
                            ref_price = sharp_prices.get(label) or med_price
                            b_price = soft_best[label]["price"]
                            b_name = soft_best[label]["bookie"]

                            if b_price > med_price * 1.35:
                                continue

                            if b_price > ref_price and b_price >= 1.50:
                                flow_edge = round(
                                    ((b_price / ref_price) - 1.0) * 100, 1
                                )
                                data_quality = (
                                    "HIGH_SHARP"
                                    if label in sharp_prices
                                    else "MED_CONSENSUS"
                                )
                                is_outlier = (
                                    b_price >= 3.00
                                    and flow_edge >= 18.0
                                    and label in sharp_prices
                                )
                                if is_outlier or (
                                    flow_edge >= 4.5 and len(prices_list) >= 4
                                ):
                                    tag = (
                                        "💎 خطأ تسعير شاذ (OUTLIER)"
                                        if is_outlier
                                        else "تدفق أموال ذكية"
                                    )
                                    money_flows.append(
                                        {
                                            "market": label,
                                            "sharp": round(ref_price, 2),
                                            "best": b_price,
                                            "bookie": b_name,
                                            "edge": flow_edge,
                                            "is_outlier": is_outlier,
                                            "data_quality": data_quality,
                                            "tag": tag,
                                        }
                                    )

                    if money_flows:
                        top_flow = max(money_flows, key=lambda x: x["edge"])
                        fair_prob = round((1.0 / max(1.05, top_flow["sharp"])) * 96.5, 1)
                        summary = (
                            f"{top_flow['tag']} [{top_flow['data_quality']}] على [{top_flow['market']}] | "
                            f"السعر العادل {top_flow['sharp']} (احتمال صافي {fair_prob}%) ومتاح بـ {top_flow['best']} في {top_flow['bookie']} (+{top_flow['edge']}%)"
                        )
                        return top_flow["best"], summary

        except Exception as e:
            print(f"Odds comparator warning: {e}")

        return None, ""

    def scan_price_lag_alerts(self, min_ev_pct=6.5, max_ev_pct=25.0):
        games = self._fetch_live_market()
        now_ts = int(datetime.now(timezone.utc).timestamp())
        alerts = []
        for g in games:
            if not str(g.get("sport_key", "")).startswith("soccer_"):
                continue

            mins_left = self._minutes_to_kickoff(g.get("commence_time", ""))
            if mins_left < 10 or mins_left > 360:
                continue

            home = g.get("home_team", "")
            away = g.get("away_team", "")
            league = g.get("sport_title", "")
            commence = g.get("commence_time", "")[:16].replace("T", " ")

            sharp_map = {}
            all_prices_map = {}
            soft_map = {}

            for bk in g.get("bookmakers", []):
                b_key = bk.get("key", "")
                b_title = bk.get("title", "")
                for m in bk.get("markets", []):
                    m_key = m.get("key", "")
                    if m_key not in ("totals", "h2h"):
                        continue
                    for out in m.get("outcomes", []):
                        side = out.get("name", "")
                        pt = out.get("point")
                        price = float(out.get("price", 0))
                        if price < 1.50 or price > 3.40:
                            continue

                        if m_key == "totals":
                            if pt is None or not (1.5 <= float(pt) <= 4.5):
                                continue
                            key = ("totals", side, float(pt))
                        else:
                            key = ("h2h", side, 0.0)

                        all_prices_map.setdefault(key, []).append(price)
                        if b_key in ("pinnacle", "betfair_ex_eu", "matchbook"):
                            sharp_map.setdefault(key, []).append(price)
                        elif "1xbet" in b_key or "melbet" in b_key or price >= 1.55:
                            if key not in soft_map or price > soft_map[key]["price"]:
                                soft_map[key] = {"price": price, "bookie": b_title}

            for key, s_prices in sharp_map.items():
                if key not in soft_map or len(all_prices_map.get(key, [])) < 4:
                    continue
                avg_sharp = round(statistics.mean(s_prices), 2)
                med_all = round(statistics.median(all_prices_map[key]), 2)
                soft_price = soft_map[key]["price"]
                soft_bookie = soft_map[key]["bookie"]

                if avg_sharp > med_all * 1.03:
                    continue

                ev_pct = round(((soft_price / avg_sharp) - 1.0) * 100, 1)
                if min_ev_pct <= ev_pct <= max_ev_pct and soft_price >= 1.50:
                    m_type, side, pt = key
                    if m_type == "totals":
                        mkt_en = f"Total {side} {pt}"
                        mkt_cs = (
                            f"{'Plus de' if side == 'Over' else 'Moins de'} {pt} Buts"
                        )
                    else:
                        win_lbl = (
                            "1 (Home)"
                            if side == home
                            else ("2 (Away)" if side == away else "X (Draw)")
                        )
                        mkt_en = f"1X2: {side} ({win_lbl})"
                        mkt_cs = f"1X2: {win_lbl}"

                    alerts.append(
                        {
                            "alert_id": f"LAG_{home}_{away}_{m_type}_{side}_{pt}",
                            "home": home,
                            "away": away,
                            "league": league,
                            "kickoff": commence,
                            "mkt_en": mkt_en,
                            "mkt_cs": mkt_cs,
                            "sharp_odds": avg_sharp,
                            "soft_odds": soft_price,
                            "bookie": soft_bookie,
                            "ev_pct": ev_pct,
                            "data_quality": f"VERIFIED_{len(all_prices_map[key])}BK",
                            "detected_ts": now_ts,
                        }
                    )

        alerts.sort(key=lambda x: x["ev_pct"], reverse=True)
        return alerts[:5]

    def scan_reverse_line_movement(self, min_drop_pct=6.5):
        games = self._fetch_live_market()
        if not games:
            return []

        now_utc = datetime.now(timezone.utc)
        now_ts = int(now_utc.timestamp())
        today_str = now_utc.strftime("%Y-%m-%d")
        conn = sqlite3.connect("sent_matches.db")
        self._init_price_db()

        rlm_alerts = []
        for g in games:
            if not str(g.get("sport_key", "")).startswith("soccer_"):
                continue
            mins_left = self._minutes_to_kickoff(g.get("commence_time", ""))
            if mins_left < 10 or mins_left > 720:
                continue

            home = g.get("home_team", "")
            away = g.get("away_team", "")
            league = g.get("sport_title", "")
            commence = g.get("commence_time", "")[:16].replace("T", " ")

            line_bookie_prices = {}
            for bk in g.get("bookmakers", []):
                b_key = bk.get("key", "")
                for m in bk.get("markets", []):
                    if m.get("key") != "totals":
                        continue
                    for out in m.get("outcomes", []):
                        side = out.get("name", "")
                        pt = out.get("point")
                        cur_price = float(out.get("price") or 0)
                        if pt is None or cur_price < 1.50 or cur_price > 3.20:
                            continue
                        pt_val = float(pt)
                        line_bookie_prices.setdefault((side, pt_val), {})[b_key] = (
                            cur_price
                        )

            for (side, pt_val), bk_map in line_bookie_prices.items():
                sharp_sources = [
                    k for k in ("pinnacle", "betfair_ex_eu", "matchbook") if k in bk_map
                ]
                sharp_vals = [bk_map[k] for k in sharp_sources]
                if not sharp_vals:
                    continue

                sharp_cur = round(statistics.mean(sharp_vals), 2)
                all_vals = list(bk_map.values())
                market_median = round(statistics.median(all_vals), 2)

                l_key = f"{home[:6].lower()}_{away[:6].lower()}_totals_{side}_{pt_val}"
                first_seen_price, first_seen_ts, prev_price, prev_ts = (
                    self._record_odds_movement(
                        conn, today_str, l_key, sharp_cur, pt_val, now_ts
                    )
                )

                elapsed_mins = max(0, int((now_ts - first_seen_ts) / 60))
                if (
                    10 <= mins_left <= 360
                    and elapsed_mins >= 15
                    and first_seen_price > 1.0
                    and len(all_vals) >= 3
                ):

                    drop_pct = round(
                        ((first_seen_price - sharp_cur) / first_seen_price) * 100, 1
                    )
                    is_sharp_leading = sharp_cur <= market_median * 0.975
                    multi_sharp_confirmed = len(sharp_vals) >= 2

                    # تصنيف صارم: CONFIRMED يتطلب شركتين حادتين + هبوط >= 6.5% + قيادة السوق
                    if (
                        drop_pct >= min_drop_pct
                        and is_sharp_leading
                        and multi_sharp_confirmed
                    ):
                        rlm_status = "CONFIRMED"
                    elif drop_pct >= (min_drop_pct - 1.5) and is_sharp_leading:
                        rlm_status = "POTENTIAL"
                    else:
                        rlm_status = "UNVERIFIED"

                    # عدم إطلاق تنبيه للحالات غير المؤكدة (UNVERIFIED)
                    if rlm_status == "UNVERIFIED":
                        continue

                    steam_vel = round(
                        (first_seen_price - sharp_cur) / max(1, elapsed_mins), 4
                    )
                    steam_tag = " [🔥 STEAM_FAST]" if steam_vel >= 0.004 else ""
                    conf_score = round(
                        min(
                            92.0,
                            62.0
                            + (drop_pct * 1.4)
                            + (6.0 if multi_sharp_confirmed else 0.0),
                        ),
                        1,
                    )

                    mkt_en = f"Total {side} {pt_val}"
                    mkt_cs = (
                        f"{'Plus de' if side == 'Over' else 'Moins de'} {pt_val} Buts"
                    )
                    sources_lbl = ", ".join(sharp_sources)
                    rlm_alerts.append(
                        {
                            "alert_id": f"EXOTIC_RLM_{l_key}",
                            "rlm_status": rlm_status,
                            "home": home,
                            "away": away,
                            "league": league,
                            "kickoff": commence,
                            "mkt_en": mkt_en,
                            "mkt_cs": mkt_cs,
                            "open_odds": round(first_seen_price, 2),
                            "cur_odds": sharp_cur,
                            "drop_pct": drop_pct,
                            "confidence_score": conf_score,
                            "elapsed_mins": elapsed_mins,
                            "confirmed_sharps": len(sharp_vals),
                            "data_source": f"First-Seen Tracked ({sources_lbl})",
                            "signal_reason": f"[{rlm_status}]{steam_tag} هبوط {drop_pct}% خلال {elapsed_mins}د (سرعة {steam_vel}/د) في {sources_lbl}",

                        }
                    )

        conn.commit()
        conn.close()
        rlm_alerts.sort(
            key=lambda x: (
                1 if x["rlm_status"] == "CONFIRMED" else 0,
                x["confidence_score"],
                x["drop_pct"],
            ),
            reverse=True,
        )
        return rlm_alerts[:3]
