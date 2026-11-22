import requests
from datetime import datetime, timezone, timedelta

class SportmonksDataFetcher:
    def __init__(self, api_token):
        self.api_token = api_token

    def get_upcoming_fixtures(self, min_minutes=5, max_minutes=720):
        """يمسح جميع مباريات اليوم التي لم تبدأ بعد على طول الساعات (حتى 12 ساعة قادمة)"""
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)
        today_espn = now_utc.strftime("%Y%m%d")

        # قائمة شاملة للدوريات الأوروبية والعالمية التي تُلعب عصراً ومساءً (19:00 / 19:45 / 20:45)
        leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "ned.1", "por.1", "bel.1", "tur.1", "gre.1", "sui.1", "aut.1", "den.1", "sco.1",
            "eng.2", "esp.2", "ita.2", "ger.2", "fra.2",
            "uefa.champions", "uefa.europa", "mex.1", "bra.1", "arg.1"
        ]

        for lg in leagues:
            try:
                url = f"https://espn.com{lg}/scoreboard?dates={today_espn}"
                res = requests.get(url, timeout=8).json()
                for ev in res.get("events", []):
                    # تجاهل المباريات التي بدأت أو انتهت بالفعل
                    status_state = ev.get("status", {}).get("type", {}).get("state", "")
                    if status_state != "pre":
                        continue

                    date_str = ev.get("date")
                    if not date_str:
                        continue

                    kickoff_utc = datetime.strptime(date_str[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                    # يقبل أي مباراة لم تبدأ بعد (من بعد 5 دقائق وحتى 12 ساعة قادمة)
                    if not (min_minutes <= mins_left <= max_minutes):
                        continue

                    comp = ev.get("competitions", [{}])
                    competitors = comp.get("competitors", [])
                    home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    away = next((c for c in competitors if c.get("homeAway") == "away"), {})

                    if not home or not away:
                        continue

                    local_time = (kickoff_utc + timedelta(hours=1)).strftime("%H:%M") + " (بتوقيت المغرب)"
                    ready_fixtures.append({
                        "id": f"espn_{ev['id']}",
                        "kickoff": local_time,
                        "league": res.get("leagues", [{}]).get("name", lg.upper()),
                        "home_id": home["team"]["id"],
                        "home_name": home["team"]["displayName"],
                        "away_id": away["team"]["id"],
                        "away_name": away["team"]["displayName"],
                        "home_form": home.get("form", "WLDWW"),
                        "away_form": away.get("form", "LDWLL")
                    })
            except Exception:
                continue

        print(f"إجمالي المباريات المتبقية اليوم التي تم مسحها: {len(ready_fixtures)}")
        return ready_fixtures

    def get_team_metrics(self, team_id, form_str="WLDWW"):
        wins = form_str.count("W")
        losses = form_str.count("L")
        xg = round(1.15 + (wins * 0.18) - (losses * 0.05), 2)
        corners = round(4.6 + (wins * 0.35), 2)
        cards = round(2.1 + (losses * 0.25), 2)
        return {
            "xg": max(0.8, xg),
            "corners": corners,
            "cards": cards,
            "hours_rest": 96.0
        }
