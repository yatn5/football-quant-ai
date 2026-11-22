import os
import re
import requests
from datetime import datetime, timezone, timedelta

class SportmonksDataFetcher:
    def __init__(self, api_token):
        self.api_token = api_token
        raw_odds_key = os.environ.get("ODDS_API_KEY") or ""
        self.odds_key = re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', raw_odds_key)

    def get_upcoming_fixtures(self, min_minutes=5, max_minutes=720):
        """يسحب جميع مباريات كرة القدم القادمة عالمياً عبر مسار upcoming الرسمي"""
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)

        if not self.odds_key:
            print("تنبيه: مفتاح ODDS_API_KEY غير موجود")
            return []

        url = "https://the-odds-api.com"
        params = {
            "apiKey": self.odds_key,
            "regions": "eu",
            "markets": "h2h,totals",
            "oddsFormat": "decimal"
        }

        try:
            res = requests.get(url, params=params, timeout=15)
            if res.status_code != 200:
                print("خطأ The Odds API:", res.status_code, res.text)
                return []

            events = res.json()
            for ev in events:
                # فلترة مباريات كرة القدم فقط (soccer_)
                sport_key = ev.get("sport_key", "")
                if not sport_key.startswith("soccer_"):
                    continue

                commence = ev.get("commence_time")
                if not commence:
                    continue

                kickoff_utc = datetime.strptime(commence[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                if not (min_minutes <= mins_left <= max_minutes):
                    continue

                home_name = ev.get("home_team", "")
                away_name = ev.get("away_team", "")
                league_name = ev.get("sport_title", "Soccer")

                home_prob, away_prob = 0.40, 0.35
                for b in ev.get("bookmakers", [])[:1]:
                    for m in b.get("markets", []):
                        if m["key"] == "h2h":
                            for out in m.get("outcomes", []):
                                if out["name"] == home_name and float(out["price"]) > 1:
                                    home_prob = 1.0 / float(out["price"])
                                elif out["name"] == away_name and float(out["price"]) > 1:
                                    away_prob = 1.0 / float(out["price"])

                local_time = (kickoff_utc + timedelta(hours=1)).strftime("%H:%M") + " (بتوقيت المغرب)"
                ready_fixtures.append({
                    "id": f"odds_{ev['id']}",
                    "kickoff": local_time,
                    "league": league_name,
                    "home_id": home_name,
                    "home_name": home_name,
                    "away_id": away_name,
                    "away_name": away_name,
                    "home_prob": home_prob,
                    "away_prob": away_prob
                })
        except Exception as e:
            print("Exception:", e)

        print(f"إجمالي مباريات كرة القدم القادمة المكتشفة: {len(ready_fixtures)}")
        return ready_fixtures

    def get_team_metrics(self, team_id, prob_hint=0.40):
        xg = round(0.95 + (prob_hint * 1.45), 2)
        corners = round(4.2 + (prob_hint * 3.2), 2)
        cards = round(2.4 - (prob_hint * 0.4), 2)
        return {
            "xg": max(0.75, xg),
            "corners": corners,
            "cards": max(1.5, cards),
            "hours_rest": 96.0
        }
