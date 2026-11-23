import os
import re
import requests
from datetime import datetime, timezone, timedelta

class SportmonksDataFetcher:
    def __init__(self, api_token=None):
        raw_odds_key = os.environ.get("ODDS_API_KEY") or ""
        self.odds_key = re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', raw_odds_key)

    def get_upcoming_fixtures(self, min_minutes=5, max_minutes=1440):
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)

        if not self.odds_key:
            print("ODDS_API_KEY is missing!")
            return []

        # 1. جلب قائمة بطولات كرة القدم النشطة حالياً عبر مفتاحك الرسمي
        sports_url = f"https://the-odds-api.com{self.odds_key}"
        active_soccer_keys = []
        try:
            s_res = requests.get(sports_url, timeout=10)
            if s_res.status_code == 200:
                for sp in s_res.json():
                    if sp.get("key", "").startswith("soccer_") and sp.get("active"):
                        active_soccer_keys.append(sp["key"])
            else:
                print("Sports list error:", s_res.status_code, s_res.text)
        except Exception as e:
            print("Sports fetch exception:", e)

        # 2. سحب المباريات والأسعار الحية من البطولات النشطة (أهم 8 بطولات لتوفير رصيدك)
        for s_key in active_soccer_keys[:8]:
            try:
                o_url = f"https://the-odds-api.com{s_key}/odds"
                params = {
                    "apiKey": self.odds_key,
                    "regions": "eu",
                    "markets": "h2h",
                    "oddsFormat": "decimal"
                }
                o_res = requests.get(o_url, params=params, timeout=10)
                if o_res.status_code != 200:
                    continue

                for ev in o_res.json():
                    commence = ev.get("commence_time", "")
                    if len(commence) < 19:
                        continue

                    kickoff_utc = datetime.strptime(commence[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                    if not (min_minutes <= mins_left <= max_minutes):
                        continue

                    h_name = ev.get("home_team", "")
                    a_name = ev.get("away_team", "")
                    if not h_name or not a_name:
                        continue

                    # استخراج احتمالات السوق الحقيقية للفريقين
                    h_prob, a_prob = 0.42, 0.35
                    first_bookie = next(iter(ev.get("bookmakers") or []), {})
                    first_mkt = next(iter(first_bookie.get("markets") or []), {})
                    for out in first_mkt.get("outcomes") or []:
                        price = float(out.get("price", 0))
                        if price > 1.0:
                            if out.get("name") == h_name:
                                h_prob = round(1.0 / price, 3)
                            elif out.get("name") == a_name:
                                a_prob = round(1.0 / price, 3)

                    local_time = (kickoff_utc + timedelta(hours=1)).strftime("%d/%m %H:%M") + " (المغرب)"
                    ready_fixtures.append({
                        "id": f"odds_{ev['id']}",
                        "kickoff": local_time,
                        "league": ev.get("sport_title", s_key),
                        "home_id": h_name,
                        "home_name": h_name,
                        "away_id": a_name,
                        "away_name": a_name,
                        "home_prob": h_prob,
                        "away_prob": a_prob
                    })
            except Exception as e:
                print(f"Error in {s_key}: {e}")

        print(f"Total Official Matches Found: {len(ready_fixtures)}")
        return ready_fixtures[:15]

    def get_team_metrics(self, team_id, prob_hint=0.40):
        xg = round(0.95 + (prob_hint * 1.65), 2)
        corners = round(4.3 + (prob_hint * 3.4), 2)
        cards = round(2.5 - (prob_hint * 0.5), 2)
        return {
            "xg": max(0.80, xg),
            "corners": corners,
            "cards": max(1.6, cards),
            "hours_rest": 72.0 if prob_hint > 0.45 else 96.0
        }
