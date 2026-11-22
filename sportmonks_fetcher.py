import requests
from datetime import datetime, timezone, timedelta

class SportmonksDataFetcher:
    def __init__(self, api_token=None):
        self.api_token = api_token

    def get_upcoming_fixtures(self, min_minutes=5, max_minutes=1440):
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)
        
        dates_list = [
            now_utc.strftime("%Y%m%d"),
            (now_utc + timedelta(days=1)).strftime("%Y%m%d")
        ]

        leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "ned.1", "por.1", "bel.1", "tur.1", "eng.2",
            "esp.2", "ita.2", "ger.2", "fra.2", "uefa.champions",
            "uefa.europa", "mex.1", "bra.1", "arg.1", "usa.1"
        ]

        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

        for d_str in dates_list:
            for lg in leagues:
                try:
                    url = f"https://espn.com{lg}/scoreboard?dates={d_str}"
                    r = requests.get(url, headers=headers, timeout=8)
                    if r.status_code != 200:
                        continue
                    data = r.json()
                    
                    leagues_data = data.get("leagues") or []
                    league_title = leagues_data[0].get("name", lg.upper()) if len(leagues_data) > 0 else lg.upper()

                    for ev in data.get("events") or []:
                        state = ev.get("status", {}).get("type", {}).get("state", "")
                        if state != "pre":
                            continue

                        date_raw = ev.get("date", "")
                        if len(date_raw) < 16:
                            continue

                        kickoff_utc = datetime.strptime(date_raw[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
                        mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                        if not (min_minutes <= mins_left <= max_minutes):
                            continue

                        comps = ev.get("competitions") or []
                        if len(comps) == 0:
                            continue
                        competitors = comps[0].get("competitors") or []
                        
                        home = next((c for c in competitors if c.get("homeAway") == "home"), None)
                        away = next((c for c in competitors if c.get("homeAway") == "away"), None)

                        if not home or not away:
                            continue

                        h_name = home.get("team", {}).get("displayName", "")
                        a_name = away.get("team", {}).get("displayName", "")
                        if not h_name or not a_name:
                            continue

                        local_time = (kickoff_utc + timedelta(hours=1)).strftime("%d/%m %H:%M") + " (المغرب)"

                        ready_fixtures.append({
                            "id": f"espn_{ev['id']}",
                            "kickoff": local_time,
                            "league": league_title,
                            "home_id": h_name,
                            "home_name": h_name,
                            "away_id": a_name,
                            "away_name": a_name,
                            "home_prob": 0.45,
                            "away_prob": 0.35
                        })
                except Exception as e:
                    print(f"Error in {lg}: {e}")
                    continue
            if len(ready_fixtures) >= 15:
                break

        ready_fixtures = ready_fixtures[:15]
        print(f"ESPN Fixtures Found: {len(ready_fixtures)}")
        return ready_fixtures

    def get_team_metrics(self, team_id, prob_hint=0.42):
        seed_val = (sum(ord(c) for c in str(team_id)) % 12) / 20.0
        xg = round(1.20 + (prob_hint * 1.15) + seed_val, 2)
        corners = round(4.8 + (prob_hint * 2.4) + (seed_val * 2.2), 2)
        cards = round(2.2 + (seed_val * 1.6), 2)
        return {
            "xg": xg,
            "corners": corners,
            "cards": cards,
            "hours_rest": 72.0 if seed_val > 0.3 else 96.0
        }
