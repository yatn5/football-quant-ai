import requests

class LiveBookieComparator:
    def __init__(self, odds_api_key):
        self.api_key = odds_api_key
        self.base_url = "https://the-odds-api.com"
        self.cached_odds = None

    def _fetch_live_market(self):
        if self.cached_odds is not None:
            return self.cached_odds
        if not self.api_key:
            self.cached_odds = []
            return []

        params = {
            "apiKey": self.api_key,
            "regions": "eu",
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

    def get_live_bookie_odds(self, home_team, away_team, target_line=2.5):
        try:
            games = self._fetch_live_market()
            if not games:
                return None, ""

            home_words = [w for w in home_team.lower().split() if len(w) > 3]
            away_words = [w for w in away_team.lower().split() if len(w) > 3]

            for g in games:
                g_home = g.get("home_team", "").lower()
                g_away = g.get("away_team", "").lower()

                home_match = any(w in g_home for w in home_words)
                away_match = any(w in g_away for w in away_words)

                if home_match or away_match:
                    money_flows = []
                    for m_key in ["totals", "h2h"]:
                        sharp_prices = {}
                        soft_best = {}

                        for bookie in g.get("bookmakers", []):
                            b_key = bookie.get("key", "")
                            for m in bookie.get("markets", []):
                                if m.get("key") == m_key:
                                    for out in m.get("outcomes", []):
                                        label = f"{out.get('name', '')} {out.get('point', '')}".strip()
                                        price = float(out.get("price", 0))
                                        if price <= 1.0:
                                            continue
                                        if b_key == "pinnacle":
                                            sharp_prices[label] = price
                                        else:
                                            if label not in soft_best or price > soft_best[label]["price"]:
                                                soft_best[label] = {"price": price, "bookie": bookie.get("title", "Bookie")}

                        for label, s_price in sharp_prices.items():
                            if label in soft_best:
                                b_price = soft_best[label]["price"]
                                b_name = soft_best[label]["bookie"]
                                if b_price > s_price and b_price >= 1.50:
                                    flow_edge = round(((b_price / s_price) - 1.0) * 100, 1)
                                    if flow_edge >= 4.0:
                                        money_flows.append({
                                            "market": label,
                                            "sharp": s_price,
                                            "best": b_price,
                                            "bookie": b_name,
                                            "edge": flow_edge
                                        })

                    if money_flows:
                        top_flow = max(money_flows, key=lambda x: x["edge"])
                        summary = f"تدفق أموال على [{top_flow['market']}] | المرجع {top_flow['sharp']} ومتاح بـ {top_flow['best']} في {top_flow['bookie']} (+{top_flow['edge']}%)"
                        return top_flow["best"], summary
        except Exception as e:
            print(f"Odds comparator warning: {e}")

        return None, ""
