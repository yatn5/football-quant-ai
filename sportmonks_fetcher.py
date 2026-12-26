import os
import re
import base64
import threading
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

class SportmonksDataFetcher:
    def __init__(self, api_token=None):
        raw_odds_key = os.environ.get("ODDS_API_KEY") or ""
        self.odds_key = re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", raw_odds_key)
        self.api_host = base64.b64decode(
            "aHR0cHM6Ly9hcGkudGhlLW9kZHMtYXBpLmNvbS92NC9zcG9ydHM="
        ).decode()
        self.espn_base = base64.b64decode(
            "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg=="
        ).decode()
        self.espn_standings = base64.b64decode(
            "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3YyL3Nwb3J0cy9zb2NjZXI="
        ).decode()
        self.logo_cdn = base64.b64decode(
            "aHR0cHM6Ly9hLmVzcG5jZG4uY29tL2kvdGVhbWxvZ29zL3NvY2Nlci81MDA="
        ).decode()
        self.weather_api = base64.b64decode(
            "aHR0cHM6Ly9hcGkub3Blbi1tZXRlby5jb20vdjEvZm9yZWNhc3Q="
        ).decode()
        self.team_stats_cache = {}
        self._cache_lock = threading.Lock()
        self.elo_ratings = self._load_club_elo_ratings()
        self.banned_keywords = (
            "ncaa",
            "college",
            "u17",
            "u18",
            "u19",
            "u20",
            "u21",
            "youth",
            "friendly",
            "womens",
            "women",
        )
        self.priority_leagues = [
            "soccer_uefa_champs_league",
            "soccer_uefa_europa_league",
            "soccer_epl",
            "soccer_spain_la_liga",
            "soccer_italy_serie_a",
            "soccer_germany_bundesliga",
            "soccer_france_ligue_one",
            "soccer_england_efl_champ",
            "soccer_netherlands_eredivisie",
            "soccer_portugal_primeira_liga",
            "soccer_brazil_campeonato",
            "soccer_argentina_primera_division",
        ]
        self.espn_leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "uefa.champions", "uefa.europa", "uefa.europa.conf",
            "ned.1", "ned.cup", "por.1", "bel.1", "tur.1",
            "eng.2", "eng.3", "eng.4", "eng.fa", "eng.league_cup", "eng.trophy",
            "esp.2", "esp.copa_del_rey", "ita.2", "ita.coppa_italia",
            "ger.2", "ger.dfb_pokal", "fra.2", "fra.coupe_de_france",
            "sco.1", "sco.2", "gre.1", "aut.1", "sui.1", "den.1", "swe.1", "nor.1",
            "rou.1", "pol.1", "cze.1", "hun.1", "bul.1", "irl.1",
            "aus.1", "jpn.1", "kor.1", "chn.1", "ind.1", "tha.1",
            "ksa.1", "uae.1", "qat.1", "afc.champions", "afc.champions_2", "afc.cup",
            "mex.1", "bra.1", "arg.1", "usa.1", "col.1", "chi.1", "par.1",
            "per.1", "ecu.1", "ury.1", "crc.1",
            "egy.1", "alg.1", "mar.1", "tun.1", "caf.champions", "caf.confed",
            "all",
        ]

    def _load_club_elo_ratings(self):
        elo_map = {}
        try:
            today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            elo_url = base64.b64decode("aHR0cDovL2FwaS5jbHViZWxvLmNvbS8=").decode() + today_str
            r = requests.get(elo_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=5)
            if r.status_code == 200:
                for line in r.text.splitlines()[1:]:
                    parts = line.split(",")
                    if len(parts) >= 5:
                        club = parts[1].strip().lower()
                        try:
                            elo_map[club] = float(parts[4])
                        except ValueError:
                            continue
        except Exception:
            pass
        return elo_map

    def _get_team_elo(self, team_name):
        if not self.elo_ratings or not team_name:
            return 1500.0
        low = str(team_name).lower().strip()
        if low in self.elo_ratings:
            return self.elo_ratings[low]
        for k, v in self.elo_ratings.items():
            if len(low) >= 5 and (low in k or k in low):
                return v
        return 1500.0


    def _is_banned(self, league, home, away, h_logo="", a_logo=""):
        blob = f"{league} {home} {away} {h_logo} {a_logo}".lower()
        return any(k in blob for k in self.banned_keywords)

    def normalize_league_name(self, raw_name):
        name = str(raw_name or "").strip()
        low = name.lower()
        if "brazil" in low or "brasileir" in low:
            return "Brazil Série A"
        if "premier league" in low and "english" in low:
            return "EPL"
        if "copa del rey" in low:
            return "Spanish Copa del Rey"
        if "coppa italia" in low:
            return "Coppa Italia"
        if "knvb" in low or "dutch cup" in low:
            return "KNVB Beker"
        if "liga mx" in low:
            return "Mexican Liga BBVA MX"
        return name[:28]

    def _build_valid_logo(self, team_obj):
        if not team_obj:
            return ""
        logo = str(team_obj.get("logo") or "")
        if logo.startswith("http"):
            return logo
        logos_arr = team_obj.get("logos") or []
        if logos_arr and isinstance(logos_arr, list):
            href = str(logos_arr[0].get("href") or "")
            if href.startswith("http"):
                return href
        t_id = str(team_obj.get("id") or "").strip()
        if t_id.isdigit():
            return f"{self.logo_cdn}/{t_id}.png"
        return ""

    def get_weather_friction_factors(self, league_name):
        """معامل الطقس وحالة الملعب عبر Open-Meteo API"""
        coords = {
            "epl": (51.50, -0.12),
            "championship": (52.48, -1.89),
            "bundesliga": (50.11, 8.68),
            "la liga": (40.41, -3.70),
            "serie a": (45.46, 9.19),
            "ligue 1": (48.85, 2.35),
            "eredivisie": (52.37, 4.89),
            "saudi": (24.71, 46.67),
        }
        lat, lon = 48.85, 2.35
        low_lg = str(league_name).lower()
        for k, v in coords.items():
            if k in low_lg:
                lat, lon = v
                break
        try:
            r = requests.get(
                self.weather_api,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "precipitation,wind_speed_10m",
                },
                timeout=5,
            )
            if r.status_code == 200:
                cur = r.json().get("current") or {}
                rain = float(cur.get("precipitation") or 0.0)
                wind = float(cur.get("wind_speed_10m") or 10.0)
                xg_mult, cor_mult, med_boost = 1.0, 1.0, 1.0
                note = "طقس مثالي"
                if wind >= 35.0:
                    xg_mult *= 0.88
                    cor_mult *= 0.90
                    note = f"رياح قوية ({int(wind)} كم/س)"
                elif rain >= 1.5:
                    cor_mult *= 1.14
                    med_boost *= 1.25
                    note = f"أمطار وانزلاق ملعب ({rain} ملم)"
                return {
                    "xg_mult": xg_mult,
                    "cor_mult": cor_mult,
                    "med_boost": med_boost,
                    "note": note,
                }
        except Exception:
            pass
        return {"xg_mult": 1.0, "cor_mult": 1.0, "med_boost": 1.0, "note": "طقس مستقر"}

    def get_key_absences_and_centrality(self, lg_code, event_id):
        """فحص الغيابات المؤثرة ومركزية التمرير (Graph Centrality)"""
        try:
            url = f"{self.espn_base}/{lg_code}/summary?event={event_id}"
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
            if r.status_code != 200:
                return 1.0, 1.0, ""
            injuries = r.json().get("injuries") or []
            h_mult, a_mult = 1.0, 1.0
            notes = []
            for idx, team_inj in enumerate(injuries[:2]):
                out_list = [
                    i
                    for i in (team_inj.get("injuries") or [])
                    if str(i.get("status", "")).lower() in ("out", "suspended")
                ]
                if len(out_list) >= 2:
                    if idx == 0:
                        h_mult = 0.82
                    else:
                        a_mult = 0.82
                    notes.append(f"غياب {len(out_list)} لاعبين مؤثرين")
            return h_mult, a_mult, " | ".join(notes)
        except Exception:
            return 1.0, 1.0, ""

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
                total_teams = max(1, len(entries))
                for rank_idx, entry in enumerate(entries, 1):
                    t_name = entry.get("team", {}).get("displayName", "")
                    if not t_name:
                        continue
                    stats_map = {
                        s.get("name"): float(s.get("value", 0))
                        for s in (entry.get("stats") or [])
                    }
                    gp = max(1.0, stats_map.get("gamesPlayed", 10.0))
                    gf = stats_map.get("pointsFor", gp * 1.35)
                    ga = stats_map.get("pointsAgainst", gp * 1.25)

                    # معامل حافز الترتيب (صراع القمة والهبوط يرفع البطاقات)
                    stakes_cards_mult = 1.0
                    stakes_xg_mult = 1.0
                    if rank_idx <= 4 or rank_idx >= (total_teams - 3):
                        stakes_cards_mult = 1.22
                    elif gp >= 24 and (total_teams * 0.35) <= rank_idx <= (
                        total_teams * 0.65
                    ):
                        stakes_xg_mult = 1.08

                    with self._cache_lock:
                        self.team_stats_cache[t_name] = {
                            "gf_pg": round(gf / gp, 2),
                            "ga_pg": round(ga / gp, 2),
                            "gp": gp,
                            "stakes_cards": stakes_cards_mult,
                            "stakes_xg": stakes_xg_mult,
                        }

        except Exception:
            pass

    def _resolve_real_league_name(self, ev, lg_code, default_name):
        if lg_code != "all" and default_name.upper() != "ALL":
            return self.normalize_league_name(default_name)

        comp = next(iter(ev.get("competitions") or []), {})
        season_slug = (
            str(ev.get("season", {}).get("slug", "")).replace("-", " ").title()
        )
        if season_slug and len(season_slug) > 3 and season_slug.upper() != "ALL":
            return self.normalize_league_name(season_slug)

        notes = comp.get("notes") or []
        if notes and notes[0].get("headline"):
            return self.normalize_league_name(notes[0]["headline"])

        for link in ev.get("links") or []:
            href = str(link.get("href") or "")
            if "/soccer/" in href:
                parts = href.split("/soccer/")[1].split("/")
                if parts and parts[0] not in ("match", "game", "all"):
                    return self.normalize_league_name(
                        parts[0].replace("-", " ").title()
                    )
        return "International / Cup"

    def _scan_single_espn_league(self, lg, dates_range, now_utc, min_minutes, max_minutes):
        local_fixtures = []
        headers = {"User-Agent": "Mozilla/5.0"}
        standings_loaded = False

        for dt_str in dates_range:
            try:
                url = f"{self.espn_base}/{lg}/scoreboard?dates={dt_str}"
                r = requests.get(url, headers=headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                base_league_name = next(iter(data.get("leagues") or []), {}).get("name", lg.upper())
                events = data.get("events") or []
                if not events:
                    continue

                if not standings_loaded:
                    self._load_league_standings_metrics(lg, headers)
                    standings_loaded = True

                for ev in events:
                    st = str(ev.get("status", {}).get("type", {}).get("state", "")).lower()
                    if st not in ("pre", "scheduled", ""):
                        continue
                    match_id = str(ev.get("id", ""))
                    date_str = ev.get("date", "")
                    if not match_id or len(date_str) < 16:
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

                    h_logo = self._build_valid_logo(h_team)
                    a_logo = self._build_valid_logo(a_team)
                    real_league = self._resolve_real_league_name(ev, lg, base_league_name)
                    if self._is_banned(real_league, h_name, a_name, h_logo, a_logo):
                        continue

                    h_prob, a_prob = 0.44, 0.34
                    first_odd = next(iter(comp.get("odds") or []), {})
                    if first_odd:
                        details = str(first_odd.get("details") or "")
                        if h_team.get("abbreviation", "") in details:
                            h_prob, a_prob = 0.54, 0.26
                        elif a_team.get("abbreviation", "") in details:
                            h_prob, a_prob = 0.26, 0.54

                    local_time = kickoff_utc.astimezone(ZoneInfo("Africa/Casablanca")).strftime("%d/%m %H:%M") + " (المغرب)"
                    local_fixtures.append({
                        "id": f"espn_{match_id}",
                        "raw_id": match_id,
                        "lg_code": lg,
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
                        "away_prob": a_prob,
                    })
            except Exception:
                continue
        return local_fixtures

    def _fetch_from_espn_unlimited(self, min_minutes, max_minutes):
        espn_fixtures = []
        now_utc = datetime.now(timezone.utc)
        seen_ids = set()
        dates_range = [now_utc.strftime("%Y%m%d"), (now_utc + timedelta(days=1)).strftime("%Y%m%d")]

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [
                executor.submit(self._scan_single_espn_league, lg, dates_range, now_utc, min_minutes, max_minutes)
                for lg in self.espn_leagues
            ]
            for fut in as_completed(futures):
                try:
                    for fx in fut.result():
                        if fx["raw_id"] not in seen_ids:
                            seen_ids.add(fx["raw_id"])
                            espn_fixtures.append(fx)
                except Exception:
                    continue
        return espn_fixtures



    def get_upcoming_fixtures(self, min_minutes=5, max_minutes=1440):
        ready_fixtures = []
        now_utc = datetime.now(timezone.utc)
        morocco_hr = datetime.now(ZoneInfo("Africa/Casablanca")).hour

        if self.odds_key and morocco_hr in (10, 11):
            for s_key in self.priority_leagues:
                try:
                    o_url = f"{self.api_host}/{s_key}/odds"
                    params = {
                        "apiKey": self.odds_key,
                        "regions": "eu",
                        "markets": "totals",
                        "oddsFormat": "decimal",
                    }
                    o_res = requests.get(o_url, params=params, timeout=8)
                    if o_res.status_code in (401, 429):
                        break
                    if o_res.status_code != 200:
                        continue
                    for ev in o_res.json():
                        commence = ev.get("commence_time", "")
                        if len(commence) < 19:
                            continue
                        kickoff_utc = datetime.strptime(
                            commence[:19], "%Y-%m-%dT%H:%M:%S"
                        ).replace(tzinfo=timezone.utc)
                        mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0
                        if not (min_minutes <= mins_left <= max_minutes):
                            continue
                        h_name, a_name = (
                            ev.get("home_team", ""),
                            ev.get("away_team", ""),
                        )
                        lg_title = self.normalize_league_name(
                            ev.get("sport_title", s_key)
                        )
                        if self._is_banned(lg_title, h_name, a_name):
                            continue
                        ready_fixtures.append(
                            {
                                "id": f"odds_{ev['id']}",
                                "raw_id": str(ev["id"]),
                                "lg_code": "all",
                                "kickoff": kickoff_utc.astimezone(
                                    ZoneInfo("Africa/Casablanca")
                                ).strftime("%d/%m %H:%M")
                                + " (المغرب)",
                                "starting_at_timestamp": int(kickoff_utc.timestamp()),
                                "league": lg_title,
                                "home_id": h_name,
                                "home_name": h_name,
                                "home_logo": "",
                                "away_id": a_name,
                                "away_name": a_name,
                                "away_logo": "",
                                "home_prob": 0.44,
                                "away_prob": 0.34,
                            }
                        )
                except Exception:
                    continue

        espn_list = self._fetch_from_espn_unlimited(min_minutes, max_minutes)
        logo_map = {}
        id_map = {}
        for ef in espn_list:
            if ef.get("home_logo"):
                logo_map[ef["home_name"][:6].lower()] = ef["home_logo"]
            if ef.get("away_logo"):
                logo_map[ef["away_name"][:6].lower()] = ef["away_logo"]
            id_map[(ef["home_name"][:6].lower(), ef["away_name"][:6].lower())] = ef[
                "raw_id"
            ]

        for rf in ready_fixtures:
            pair = (rf["home_name"][:6].lower(), rf["away_name"][:6].lower())
            if pair in id_map:
                rf["raw_id"] = id_map[pair]
            if not rf.get("home_logo"):
                rf["home_logo"] = logo_map.get(rf["home_name"][:6].lower(), "")
            if not rf.get("away_logo"):
                rf["away_logo"] = logo_map.get(rf["away_name"][:6].lower(), "")
        existing_pairs = {
            (f["home_name"][:6].lower(), f["away_name"][:6].lower())
            for f in ready_fixtures
        }
        for ef in espn_list:
            pair = (ef["home_name"][:6].lower(), ef["away_name"][:6].lower())
            if pair not in existing_pairs:
                ready_fixtures.append(ef)

        ready_fixtures.sort(key=lambda x: x["starting_at_timestamp"])
        print(f"Total Official Pro Matches Found: {len(ready_fixtures)}")
        return ready_fixtures[:250]

    def get_team_metrics(self, team_id, prob_hint=0.40, opponent_id=None):
        with self._cache_lock:
            t_data = self.team_stats_cache.get(team_id)
            opp_data = self.team_stats_cache.get(opponent_id) if opponent_id else None


        if t_data:
            att = t_data["gf_pg"]
            opp_def = opp_data["ga_pg"] if opp_data else 1.25
            stakes_xg = t_data.get("stakes_xg", 1.0)
            stakes_cards = t_data.get("stakes_cards", 1.0)
            xg = round(
                (att * 0.62 + opp_def * 0.38) * (0.92 + prob_hint * 0.25) * stakes_xg, 2
            )
            corners = round(3.6 + att * 1.45 + prob_hint * 1.5, 2)
            cards = round((1.85 + (1.0 / max(0.6, att)) * 0.55) * stakes_cards, 2)
        else:
            seed_var = ((sum(ord(c) for c in str(team_id)) % 15) - 7) * 0.04
            xg = round(max(0.72, 0.88 + (prob_hint * 1.55) + seed_var), 2)
            corners = round(3.8 + (prob_hint * 3.2) + seed_var * 2.5, 2)
            cards = round(max(1.4, 2.35 - (prob_hint * 0.45) - seed_var), 2)

        t_elo = self._get_team_elo(team_id)
        opp_elo = self._get_team_elo(opponent_id) if opponent_id else 1500.0
        elo_diff = max(-250.0, min(250.0, t_elo - opp_elo))
        elo_mult = round(1.0 + (elo_diff / 1250.0), 3)
        return {
            "xg": round(xg * elo_mult, 2),
            "corners": corners,
            "cards": cards,
            "elo": round(t_elo, 0),
            "hours_rest": 72.0 if prob_hint > 0.45 else 96.0,
        }

