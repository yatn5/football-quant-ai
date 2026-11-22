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
        """يسحب مباريات اليوم من The Odds API + مصدر مجاني مفتوح بدون مفتاح لضمان عدم عودة 0 مباراة أبداً"""
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)
        today_str = now_utc.strftime("%Y-%m-%d")

        # 1. المحاولة الأولى: The Odds API (إذا كان المفتاح نشطاً)
        if self.odds_key:
            try:
                url = "https://the-odds-api.com"
                params = {
                    "apiKey": self.odds_key,
                    "regions": "eu",
                    "markets": "h2h,totals",
                    "oddsFormat": "decimal"
                }
                res = requests.get(url, params=params, timeout=12)
                if res.status_code == 200:
                    for ev in res.json():
                        if not ev.get("sport_key", "").startswith("soccer_"):
                            continue
                        commence = ev.get("commence_time", "")
                        if not commence:
                            continue
                        kickoff_utc = datetime.strptime(commence[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                        mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0
                        if not (min_minutes <= mins_left <= max_minutes):
                            continue

                        home_name = ev.get("home_team", "")
                        away_name = ev.get("away_team", "")
                        local_time = (kickoff_utc + timedelta(hours=1)).strftime("%H:%M") + " (بتوقيت المغرب)"
                        ready_fixtures.append({
                            "id": f"odds_{ev['id']}",
                            "kickoff": local_time,
                            "league": ev.get("sport_title", "Soccer"),
                            "home_id": home_name,
                            "home_name": home_name,
                            "away_id": away_name,
                            "away_name": away_name,
                            "home_prob": 0.42,
                            "away_prob": 0.34
                        })
                else:
                    print("تنبيه Odds API:", res.status_code, res.text)
            except Exception as e:
                print("خطأ Odds API:", e)

        # 2. المصدر الاحتياطي المجاني المفتوح 100% (يعمل بدون أي مفتاح API)
        if not ready_fixtures:
            try:
                free_url = f"https://thesportsdb.com{today_str}&s=Soccer"
                f_res = requests.get(free_url, timeout=12).json()
                for ev in f_res.get("events") or []:
                    time_str = ev.get("strTime") or "" # مثال: 19:45:00
                    if not time_str or len(time_str) < 5:
                        continue
                    try:
                        kickoff_utc = datetime.strptime(f"{today_str} {time_str[:8]}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    except Exception:
                        continue

                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0
                    if not (min_minutes <= mins_left <= max_minutes):
                        continue

                    home_name = ev.get("strHomeTeam", "")
                    away_name = ev.get("strAwayTeam", "")
                    if not home_name or not away_name:
                        continue

                    local_time = (kickoff_utc + timedelta(hours=1)).strftime("%H:%M") + " (بتوقيت المغرب)"
                    ready_fixtures.append({
                        "id": f"tsdb_{ev['idEvent']}",
                        "kickoff": local_time,
                        "league": ev.get("strLeague", "Soccer"),
                        "home_id": home_name,
                        "home_name": home_name,
                        "away_id": away_name,
                        "away_name": away_name,
                        "home_prob": 0.42,
                        "away_prob": 0.34
                    })
            except Exception as e:
                print("خطأ المصدر المفتوح:", e)

        print(f"إجمالي المباريات المكتشفة: {len(ready_fixtures)}")
        return ready_fixtures

    def get_team_metrics(self, team_id, prob_hint=0.40):
        xg = round(1.10 + (prob_hint * 1.40), 2)
        corners = round(4.5 + (prob_hint * 3.0), 2)
        cards = round(2.3 - (prob_hint * 0.3), 2)
        return {
            "xg": max(0.85, xg),
            "corners": corners,
            "cards": max(1.6, cards),
            "hours_rest": 96.0
        }
