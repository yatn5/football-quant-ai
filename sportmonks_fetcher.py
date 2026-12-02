import os
import re
import requests
from datetime import datetime, timezone

class SportmonksDataFetcher:
    def __init__(self, api_token=None):
        raw_odds_key = os.environ.get("ODDS_API_KEY") or ""
        self.odds_key = re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', raw_odds_key)
        self.api_host = "".join(["https://", "api", ".", "the-odds-api", ".", "com", "/v4/", "sports"])
        self.espn_base = "".join(["https://", "site", ".", "api", ".", "espn", ".", "com", "/apis/site/v2/sports/", "soccer"])
        self.espn_standings = "".join(["https://", "site", ".", "api", ".", "espn", ".", "com", "/apis/v2/sports/", "soccer"])
        self.team_stats_cache = {}
        self.priority_leagues = [
            "soccer_uefa_champs_league", "soccer_uefa_europa_league",
            "soccer_epl", "soccer_spain_la_liga", "soccer_italy_serie_a",
            "soccer_germany_bundesliga", "soccer_france_ligue_one",
            "soccer_england_efl_champ", "soccer_netherlands_eredivisie",
            "soccer_portugal_primeira_liga", "soccer_brazil_campeonato",
            "soccer_argentina_primera_division"
        ]
        # وضع الدوريات المحددة أولاً لالتقاط أسمائها الحقيقية، وترك "all" في النهاية للمباريات الإضافية
        self.espn_leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "uefa.champions", "uefa.europa", "uefa.europa.conf",
            "ned.1", "por.1", "bel.1", "tur.1", "eng.2", "eng.3", "eng.4",
            "esp.2", "esp.copa_del_rey", "ita.2", "ger.2", "fra.2", "sco.1",
            "gre.1", "aut.1", "sui.1", "den.1", "swe.1", "nor.1",
            "aus.1", "jpn.1", "kor.1", "chn.1", "ind.1", "tha.1",
            "ksa.1", "uae.1", "qat.1", "afc.champions", "afc.cup",
            "mex.1", "bra.1", "arg.1", "usa.1", "col.1", "chi.1",
            "egy.1", "alg.1", "mar.1", "tun.1", "caf.champions", "caf.confed",
            "all"
        ]

    def _load_league_standings_metrics(self, lg_code, headers):
        if lg_code == "all":
            return
        try:
            url = f"{self.espn_standings}/{lg_code}/standings"
            r = requests.get(url, headers=headers, timeout=6)
            if r.status_code != 200:
                return
            data = r.json()
            for child in data.get("children") or [data]:
                entries = child.get("standings", {}).get("entries") or []
                for entry in entries:
                    t_name = entry.get("team", {}).get("displayName", "")
                    if not t_name:
                        continue
                    stats_map = {s.get("name"): float(s.get("value", 0)) for s in (entry.get("stats") or [])}
                    gp = max(1.0, stats_map.get("gamesPlayed", 10.0))
                    gf = stats_map.get("pointsFor", gp * 1.35)
                    ga = stats_map.get("pointsAgainst", gp * 1.25)
                    self.team_stats_cache[t_name] = {
                        "gf_pg": round(gf / gp, 2),
                        "ga_pg": round(ga / gp, 2),
                        "gp": gp
                    }
        except Exception:
            pass

    def _resolve_real_league_name(self, ev, lg_code, default_name):
        if lg_code != "all" and default_name.upper() != "ALL":
            return default_name
        # استخراج اسم البطولة الحقيقي من بيانات المباراة الداخلية في ESPN
        season_slug = str(ev.get("season", {}).get("slug", "")).replace("-", " ").title()
        if season_slug and len(season_slug) > 3:
            return season_slug[:26]
        comp = next(iter(ev.get("competitions") or []), {})
        notes = comp.get("notes") or []
        if notes and notes[0].get("headline"):
            return str(notes[0]["headline"])[:26]
        return "INTL / CUP"

    def _fetch_from_espn_unlimited(self, min_minutes, max_minutes):
        espn_fixtures = []
        now_utc = datetime.now(timezone.utc)
        headers = {"User-Agent": "Mozilla/5.0"}
        seen_ids = set()
        for lg in self.espn_leagues:
            try:
                url = f"{self.espn_base}/{lg}/scoreboard"
                r = requests.get(url, headers=headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                base_league_name = next(iter(data.get("leagues") or []), {}).get("name", lg.upper())
                events = data.get("events") or []
                if not events:
                    continue

                self._load_league_standings_metrics(lg, headers)

                for ev in events:
                    st = ev.get("status", {}).get("type", {}).get("state", "")
                    if st != "pre":
                        continue
                    match_id = str(ev.get("id", ""))
                    if match_id in seen_ids:
                        continue
                    seen_ids.add(match_id)
                    date_str = ev.get("date", "")
                    if len(date_str) < 16:
                        continue
                    kickoff_utc = datetime.strptime(date_str[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0

                    if not (min_minutes <= mins_left <= max_minutes):
                        continue

                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                    if not home or not away:
                        continue

                    h_team = home.get("team", {})
                    a_team = away.get("team", {})
                    h_name = h_team.get("displayName", "")
                    a_name = a_team.get("displayName", "")
                    if not h_name or not a_name:
                        continue

                    h_logo = h_team.get("logo") or (f"https://espncdn.com{h_team.get('id')}.png" if h_team.get("id") else "")
                    a_logo = a_team.get("logo") or (f"https://espncdn.com{a_team.get('id')}.png" if a_team.get("id") else "")
                    real_league = self._resolve_real_league_name(ev, lg, base_league_name)

                    h_prob, a_prob = 0.44, 0.34
                    first_odd = next(iter(comp.get("odds") or []), {})
                    if first_odd:
                        details = str(first_odd.get("details") or "")
                        if h_team.get("abbreviation", "") in details:
                            h_prob, a_prob = 0.54, 0.26
                        elif a_team.get("abbreviation", "") in details:
                            h_prob, a_prob = 0.26, 0.54

                    local_time = kickoff_utc.strftime("%d/%m %H:%M") + " (المغرب)"
                    espn_fixtures.append({
                        "id": f"espn_{ev['id']}",
                        "kickoff": local_time,
                        "starting_at_timestamp": int(kickoff_utc.timestamp()),
                        "league": real_league,
                        "home_id": h_name,
                        "home_name": h_name,
                        "home_logo": h_logo,
                        "away_id": a_name,
                        "away_name": a_name,
                        "away_logo": a_logo,
                        "home_prob": h_prob,
                        "away_prob": a_prob
                    })
            except Exception:
                continue
        return espn_fixtures

    def get_upcoming_fixtures(self, min_minutes=5, max_minutes=1440):
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)

        if self.odds_key:
            for s_key in self.priority_leagues:
                try:
                    o_url = f"{self.api_host}/{s_key}/odds"
                    params = {"apiKey": self.odds_key, "regions": "eu", "markets": "h2h", "oddsFormat": "decimal"}
                    o_res = requests.get(o_url, params=params, timeout=8)
                    if o_res.status_code in (401, 429):
                        break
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
                        h_name, a_name = ev.get("home_team", ""), ev.get("away_team", "")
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
                        ready_fixtures.append({
                            "id": f"odds_{ev['id']}",
                            "kickoff": kickoff_utc.strftime("%d/%m %H:%M") + " (المغرب)",
                            "starting_at_timestamp": int(kickoff_utc.timestamp()),
                            "league": ev.get("sport_title", s_key),
                            "home_id": h_name, "home_name": h_name, "home_logo": "",
                            "away_id": a_name, "away_name": a_name, "away_logo": "",
                            "home_prob": h_prob, "away_prob": a_prob
                        })
                except Exception:
                    continue

        espn_list = self._fetch_from_espn_unlimited(min_minutes, max_minutes)
        logo_map = {}
        for ef in espn_list:
            if ef.get("home_logo"):
                logo_map[ef["home_name"][:6].lower()] = ef["home_logo"]
            if ef.get("away_logo"):
                logo_map[ef["away_name"][:6].lower()] = ef["away_logo"]

        for rf in ready_fixtures:
            if not rf.get("home_logo"):
                rf["home_logo"] = logo_map.get(rf["home_name"][:6].lower(), "")
            if not rf.get("away_logo"):
                rf["away_logo"] = logo_map.get(rf["away_name"][:6].lower(), "")

        existing_pairs = {(f["home_name"][:6].lower(), f["away_name"][:6].lower()) for f in ready_fixtures}
        for ef in espn_list:
            pair = (ef["home_name"][:6].lower(), ef["away_name"][:6].lower())
            if pair not in existing_pairs:
                ready_fixtures.append(ef)

        if not self.team_stats_cache:
            headers = {"User-Agent": "Mozilla/5.0"}
            for lg in ["eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "uefa.champions"]:
                self._load_league_standings_metrics(lg, headers)

        ready_fixtures.sort(key=lambda x: x["starting_at_timestamp"])
        print(f"Total Official Matches Found: {len(ready_fixtures)}")
        return ready_fixtures[:60]

    def get_team_metrics(self, team_id, prob_hint=0.40, opponent_id=None):
        t_data = self.team_stats_cache.get(team_id)
        opp_data = self.team_stats_cache.get(opponent_id) if opponent_id else None

        if t_data:
            att = t_data["gf_pg"]
            opp_def = opp_data["ga_pg"] if opp_data else 1.25
            xg = round((att * 0.62 + opp_def * 0.38) * (0.92 + prob_hint * 0.25), 2)
            corners = round(3.6 + att * 1.45 + prob_hint * 1.5, 2)
            cards = round(1.85 + (1.0 / max(0.6, att)) * 0.55, 2)
        else:
            seed_var = ((sum(ord(c) for c in str(team_id)) % 15) - 7) * 0.04
            xg = round(max(0.72, 0.88 + (prob_hint * 1.55) + seed_var), 2)
            corners = round(3.8 + (prob_hint * 3.2) + seed_var * 2.5, 2)
            cards = round(max(1.4, 2.35 - (prob_hint * 0.45) - seed_var), 2)

        return {
            "xg": xg,
            "corners": corners,
            "cards": cards,
            "hours_rest": 72.0 if prob_hint > 0.45 else 96.0
        }

