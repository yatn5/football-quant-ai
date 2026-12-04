import requests
import statistics
from datetime import datetime, timezone


class LiveBookieComparator:
    def __init__(self, odds_api_key):
        self.api_key = odds_api_key
        import base64
        self.base_url = base64.b64decode("aHR0cHM6Ly9hcGkudGhlLW9kZHMtYXBpLmNvbS92NC9zcG9ydHMvdXBjb21pbmcvb2Rkcw==").decode()
        self.cached_odds = None
        self.stop_words = {"club", "city", "united", "real", "athletic", "sporting", "inter", "fc", "sc", "cf"}

    def _fetch_live_market(self):
        if self.cached_odds is not None:
            return self.cached_odds
        if not self.api_key:
            self.cached_odds = []
            return []

        params = {
            "apiKey": self.api_key,
            "regions": "eu,uk",
            "markets": "h2h,totals",
            "oddsFormat": "decimal"
        }
        try:
            res = requests.get(self.base_url, params=params, timeout=10)
            if res.status_code == 200:
                self.cached_odds = res.json()
                return self.cached_odds
        except Exception:
            pass
        self.cached_odds = []
        return []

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
        tokens = [w for w in str(name).lower().split() if len(w) > 3 and w not in self.stop_words]
        return tokens if tokens else [str(name).lower()[:5]]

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

                # اشتراط تطابق الفريقين معاً (and) لمنع خلط المباريات
                if any(w in g_home for w in home_words) and any(w in g_away for w in away_words):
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
                                        if price <= 1.01:
                                            continue
                                        all_market_prices.setdefault(label, []).append(price)
                                        if b_key in ("pinnacle", "betfair_ex_eu", "matchbook"):
                                            sharp_prices[label] = price
                                        else:
                                            if label not in soft_best or price > soft_best[label]["price"]:
                                                soft_best[label] = {"price": price, "bookie": b_title}

                        for label, prices_list in all_market_prices.items():
                            if label not in soft_best or len(prices_list) < 3:
                                continue
                            ref_price = sharp_prices.get(label) or statistics.median(prices_list)
                            b_price = soft_best[label]["price"]
                            b_name = soft_best[label]["bookie"]

                            if b_price > ref_price and b_price >= 1.50:
                                flow_edge = round(((b_price / ref_price) - 1.0) * 100, 1)
                                is_outlier = (b_price >= 3.00 and flow_edge >= 18.0)
                                if is_outlier or flow_edge >= 4.0:
                                    tag = "💎 خطأ تسعير شاذ (OUTLIER)" if is_outlier else "تدفق أموال ذكية"
                                    money_flows.append({
                                        "market": label,
                                        "sharp": round(ref_price, 2),
                                        "best": b_price,
                                        "bookie": b_name,
                                        "edge": flow_edge,
                                        "is_outlier": is_outlier,
                                        "tag": tag
                                    })

                    if money_flows:
                        top_flow = max(money_flows, key=lambda x: x["edge"])
                        summary = (
                            f"{top_flow['tag']} على [{top_flow['market']}] | "
                            f"السعر العادل {top_flow['sharp']} ومتاح بـ {top_flow['best']} في {top_flow['bookie']} (+{top_flow['edge']}%)"
                        )
                        return top_flow["best"], summary
        except Exception as e:
            print(f"Odds comparator warning: {e}")

        return None, ""

    def scan_price_lag_alerts(self, min_ev_pct=18.0):
        games = self._fetch_live_market()
        alerts = []
        for g in games:
            if not str(g.get("sport_key", "")).startswith("soccer_"):
                continue

            mins_left = self._minutes_to_kickoff(g.get("commence_time", ""))
            if mins_left < 10 or mins_left > 1440:
                continue

            home = g.get("home_team", "")
            away = g.get("away_team", "")
            league = g.get("sport_title", "")
            commence = g.get("commence_time", "")[:16].replace("T", " ")

            sharp_map = {}
            soft_map = {}

            for bk in g.get("bookmakers", []):
                b_key = bk.get("key", "")
                b_title = bk.get("title", "")
                for m in bk.get("markets", []):
                    if m.get("key") != "totals":
                        continue
                    for out in m.get("outcomes", []):
                        side = out.get("name", "")
                        pt = out.get("point")
                        price = float(out.get("price", 0))
                        if pt is None or not (0.5 <= float(pt) <= 5.5) or price < 1.50:
                            continue
                        key = (side, float(pt))
                        if b_key in ("pinnacle", "betfair_ex_eu", "matchbook"):
                            sharp_map.setdefault(key, []).append(price)
                        elif "1xbet" in b_key or "melbet" in b_key or price >= 1.55:
                            if key not in soft_map or price > soft_map.get(key).get("price", 0):
                                soft_map[key] = {"price": price, "bookie": b_title}

            for key, s_prices in sharp_map.items():
                if key not in soft_map:
                    continue
                avg_sharp = round(statistics.mean(s_prices), 2)
                soft_price = soft_map.get(key).get("price", 0)
                soft_bookie = soft_map.get(key).get("bookie", "")
                ev_pct = round(((soft_price / avg_sharp) - 1.0) * 100, 1)

                if ev_pct >= min_ev_pct and soft_price >= 1.50:
                    side, pt = key
                    mkt_en = f"Total {side} {pt}"
                    mkt_cs = f"{'Plus de' if side == 'Over' else 'Moins de'} {pt} Buts"
                    alerts.append({
                        "alert_id": f"LAG_{home}_{away}_{side}_{pt}",
                        "home": home, "away": away, "league": league, "kickoff": commence,
                        "mkt_en": mkt_en, "mkt_cs": mkt_cs,
                        "sharp_odds": avg_sharp, "soft_odds": soft_price,
                        "bookie": soft_bookie, "ev_pct": ev_pct
                    })
        return alerts
