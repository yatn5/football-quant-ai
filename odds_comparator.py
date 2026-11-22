import requests

class LiveBookieComparator:
    def __init__(self, odds_api_key):
        self.api_key = odds_api_key
        self.base_url = "https://the-odds-api.com"
        self.cached_odds = None

    def _fetch_live_market(self):
        """يسحب الأسعار الحية للمباريات القادمة دفعة واحدة لتوفير رصيد الطلبات"""
        if self.cached_odds is not None:
            return self.cached_odds

        if not self.api_key:
            return []

        params = {
            "apiKey": self.api_key,
            "regions": "eu",
            "markets": "totals",
            "oddsFormat": "decimal"
        }
        try:
            res = requests.get(self.base_url, params=params, timeout=12)
            if res.status_code == 200:
                self.cached_odds = res.json()
                return self.cached_odds
        except Exception:
            pass
        return []

    def get_live_bookie_odds(self, home_team, away_team, target_line=2.5):
        """
        يبحث عن سعر المباراة الحي في الشركات العالمية ويقارنه بخط النظام
        """
        games = self._fetch_live_market()
        home_key = home_team.lower().split()[0]
        away_key = away_team.lower().split()[0]

        best_odds = None
        best_bookie = "السوق العالمي"

        for g in games:
            g_home = g.get("home_team", "").lower()
            g_away = g.get("away_team", "").lower()

            if home_key in g_home or away_key in g_away:
                for bookie in g.get("bookmakers", []):
                    for m in bookie.get("markets", []):
                        if m["key"] == "totals":
                            for out in m.get("outcomes", []):
                                if out["name"] == "Over" and out.get("point") == target_line:
                                    price = float(out["price"])
                                    if best_odds is None or price > best_odds:
                                        best_odds = price
                                        best_bookie = bookie["title"]
        return best_odds, best_bookie
