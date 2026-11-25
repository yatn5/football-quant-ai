import os
import re
import requests
from datetime import datetime, timezone, timedelta

class SportmonksDataFetcher:
    def __init__(self, api_token=None):
        raw_odds_key = os.environ.get("ODDS_API_KEY") or ""
        self.odds_key = re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', raw_odds_key)
        self.api_host = "".join(["https://", "api.", "the-odds-api.", "com/v4/sports"])
        self.priority_leagues = [
            "soccer_uefa_champs_league",
            "soccer_uefa_europa_league",
            "soccer_uefa_europa_conference_league",
            "soccer_epl",
            "soccer_england_efl_champ",
            "soccer_england_league1",
            "soccer_spain_la_liga",
            "soccer_italy_serie_a",
            "soccer_germany_bundesliga",
            "soccer_france_ligue_one",
            "soccer_netherlands_eredivisie",
            "soccer_portugal_primeira_liga",
            "soccer_brazil_campeonato",
            "soccer_argentina_primera_division"
        ]

    def get_upcoming_fixtures(self, min_minutes=5, max_minutes=1440):
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)

        if not self.odds_key:
            print("ODDS_API_KEY is missing!")
            return []

        sports_url = self.api_host + "/?apiKey=" + self.odds_key
        active_set = set()
        try:
            s_res = requests.get(sports_url, timeout=10)
            if s_res.status_code == 200:
                for sp in s_res.json():
                    k = sp.get("key", "")
                    if k.startswith("soccer_") and sp.get("active"):
                        active_set.add(k)
        except Exception as e:
            print("Sports fetch exception:", e)

        ordered_keys = [k for k in self.priority_leagues if k in active_set]
        for k in sorted(active_set):
            if k not in ordered_keys:
                ordered_keys.append(k)

        for s_key in ordered_keys[:20]:
            try:
                o_url = self.api_host + "/" + s_key + "/odds"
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

                    local_time = kickoff_utc.strftime("%d/%m %H:%M") + " (المغرب)"
                    ready_fixtures.append({
                        "id": f"odds_{ev['id']}",
                        "kickoff": local_time,
                        "starting_at_timestamp": int(kickoff_utc.timestamp()),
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
        return ready_fixtures[:20]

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
        
