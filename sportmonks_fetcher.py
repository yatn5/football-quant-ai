import requests
from datetime import datetime, timezone, timedelta

class SportmonksDataFetcher:
    def __init__(self, api_token):
        self.api_token = api_token
        self.base_url = "https://sportmonks.com"

    def get_upcoming_fixtures(self, min_minutes=45, max_minutes=95):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        url = f"{self.base_url}/fixtures/date/{today_str}"
        params = {
            "api_token": self.api_token,
            "include": "participants;league"
        }

        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)

        try:
            response = requests.get(url, params=params, timeout=15)
            if response.status_code != 200 or not response.text.strip():
                print(f"تنبيه Sportmonks: رمز الحالة {response.status_code}")
                return []

            res = response.json()
            for item in res.get("data", []):
                starting_at = item.get("starting_at")
                if not starting_at:
                    continue

                kickoff_utc = datetime.strptime(starting_at, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                if not (min_minutes <= mins_left <= max_minutes):
                    continue

                league_info = item.get("league", {})
                league_name = league_info.get("name", "Unknown League")
                if any(w in league_name.lower() for w in ["friendly", "u19", "u20", "u21", "women", "youth"]):
                    continue

                participants = item.get("participants", [])
                home_team = next((p for p in participants if p.get("meta", {}).get("location") == "home"), {})
                away_team = next((p for p in participants if p.get("meta", {}).get("location") == "away"), {})

                if not home_team or not away_team:
                    continue

                local_time = (kickoff_utc + timedelta(hours=1)).strftime("%H:%M") + " (بتوقيت المغرب)"
                ready_fixtures.append({
                    "id": str(item["id"]),
                    "kickoff": local_time,
                    "league": league_name,
                    "country": "دولي/أوروبي",
                    "home_id": home_team["id"],
                    "home_name": home_team["name"],
                    "away_id": away_team["id"],
                    "away_name": away_team["name"]
                })
        except Exception as e:
            print(f"خطأ في جلب المباريات من Sportmonks: {e}")

        return ready_fixtures

    def get_team_metrics(self, team_id):
        url = f"{self.base_url}/teams/{team_id}"
        params = {
            "api_token": self.api_token,
            "include": "latest.statistics"
        }
        goals, corners, cards = [], [], []
        hours_rest = 120.0

        try:
            response = requests.get(url, params=params, timeout=15)
            if response.status_code == 200 and response.text.strip():
                res = response.json()
                latest_matches = res.get("data", {}).get("latest", [])[:8]

                if latest_matches and latest_matches[0].get("starting_at"):
                    last_dt = datetime.strptime(latest_matches[0]["starting_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    hours_rest = round((datetime.now(timezone.utc) - last_dt).total_seconds() / 3600.0, 1)

                for m in latest_matches:
                    for stat in m.get("statistics", []):
                        if stat.get("participant_id") == team_id:
                            type_id = stat.get("type_id")
                            val = stat.get("data", {}).get("value", 0) or 0
                            if type_id == 52:
                                goals.append(float(val))
                            elif type_id == 34:
                                corners.append(float(val))
                            elif type_id == 84:
                                cards.append(float(val))
        except Exception:
            pass

        return {
            "xg": round(sum(goals) / len(goals), 2) if goals else 1.40,
            "corners": round(sum(corners) / len(corners), 2) if corners else 5.2,
            "cards": round(sum(cards) / len(cards), 2) if cards else 2.2,
            "hours_rest": hours_rest
        }
