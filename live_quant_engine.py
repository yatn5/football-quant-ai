import os
import re
import sqlite3
import requests
from datetime import datetime
from scipy.stats import poisson
from google import genai
from visual_card_generator import QuantVisualCardGenerator
from daily_auditor import DailyQuantAuditor

def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

GEMINI_KEY = clean_secret("GEMINI_KEY")
TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")

class AdaptiveLiveQuantEngine:
    def __init__(self):
        self.client = genai.Client(api_key=GEMINI_KEY)
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.auditor = DailyQuantAuditor()
        self.headers = {"User-Agent": "Mozilla/5.0"}
        self.leagues = [
            "uefa.champions", "uefa.europa", "uefa.europa.conf",
            "eng.1", "eng.2", "esp.1", "ita.1", "ger.1", "fra.1",
            "ned.1", "por.1", "bel.1", "tur.1", "den.1", "sco.1",
            "bra.1", "arg.1", "mex.1", "usa.1",
            "afc.champions", "caf.champions", "ksa.1", "egy.1", "mar.1"
        ]

    def _already_sent(self, live_id):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)")
        row = conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (live_id,)).fetchone()
        conn.close()
        return row is not None

    def _mark_sent(self, live_id):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("INSERT OR IGNORE INTO sent VALUES (?, ?)", (live_id, datetime.now().isoformat()))
        conn.commit()
        conn.close()

    def _extract_stat(self, stats_list, stat_name):
        for s in stats_list:
            if s.get("name") == stat_name:
                try:
                    return float(s.get("displayValue", 0))
                except Exception:
                    return 0.0
        return 0.0

    def compute_live_signal(self, minute, h_score, a_score, stats, h_fav):
        mins_left = max(1.0, 94.0 - minute)
        time_fraction = mins_left / 90.0

        tot_goals = h_score + a_score
        tot_shots = stats["h_shots"] + stats["a_shots"]
        sot = stats["h_sot"] + stats["a_sot"]
        tot_corners = stats["h_corners"] + stats["a_corners"]

        live_xg_so_far = (sot * 0.28) + ((tot_shots - sot) * 0.06) + (tot_corners * 0.03)
        live_xg_per_min = live_xg_so_far / max(1.0, float(minute))

        # النمط 1: انقلاب المرشح المتأخر في الشوط الثاني (Comeback Surge - سيناريو ريال مدريد)
        if 45 <= minute <= 74 and ((h_fav and h_score < a_score) or (not h_fav and a_score < h_score and stats["a_shots"] >= 7)):
            rem_xg = max(1.35, (live_xg_per_min * 90.0) * time_fraction * 1.35)
            prob_2_more = round((1.0 - poisson.cdf(1, rem_xg)) * 100, 1)
            if prob_2_more >= 52.0:
                target_line = tot_goals + 1.5
                return {
                    "pattern": "🔥 انقلاب الشوط الثاني (Comeback Surge)",
                    "market_ar": f"⚽ أهداف حية: أكثر من {target_line} هدف",
                    "linebet_name": f"Live Total Over {target_line}",
                    "cotesport_name": f"Live Plus de {target_line} Buts",
                    "posterior_prob": max(66.0, prob_2_more),
                    "alpha_score": 2.35,
                    "min_odds": 1.55
                }

        # النمط 2: شوط أول ضاغط ومغلق (0-0 / 1-0 High-Tempo 2H Explosion)
        if 45 <= minute <= 66 and tot_goals <= 1 and tot_shots >= 11 and tot_corners >= 5:
            rem_xg = max(1.40, (live_xg_per_min * 90.0) * time_fraction * 1.28)
            prob_2_more = round((1.0 - poisson.cdf(1, rem_xg)) * 100, 1)
            if prob_2_more >= 50.0:
                target_line = tot_goals + 1.5
                return {
                    "pattern": "⚡ شوط أول ضاغط (High-Tempo 2H Explosion)",
                    "market_ar": f"⚽ أهداف حية: أكثر من {target_line} هدف",
                    "linebet_name": f"Live Total Over {target_line}",
                    "cotesport_name": f"Live Plus de {target_line} Buts",
                    "posterior_prob": max(65.0, prob_2_more),
                    "alpha_score": 2.25,
                    "min_odds": 1.55
                }

        # النمط 3: حصار الركنيات المتأخر (Trailing Corner Siege)
        if 60 <= minute <= 81 and abs(h_score - a_score) == 1 and tot_corners >= 7 and tot_shots >= 14:
            target_c = tot_corners + 2.5
            return {
                "pattern": "🚩 حصار الركنيات المتأخر (Corner Siege)",
                "market_ar": f"🚩 ركنيات حية: أكثر من {target_c} ركنية",
                "linebet_name": f"Live Corners Over {target_c}",
                "cotesport_name": f"Live Corners +{target_c}",
                "posterior_prob": 68.5,
                "alpha_score": 2.20,
                "min_odds": 1.52
            }

        return None

    def run_live_scan(self):
        print("Running Live Tactical Radar...")
        for lg in self.leagues:
            try:
                base_espn = "".join(["https://", "site.api.", "espn.", "com/apis/site/v2/sports/soccer/"])
                url = f"{base_espn}{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                league_name = next(iter(data.get("leagues") or []), {}).get("name", lg.upper())

                for ev in data.get("events") or []:
                    status = ev.get("status") or {}
                    if (status.get("type") or {}).get("state") != "in":
                        continue

                    clock = str(status.get("displayClock") or "0'")
                    minute_digits = re.sub(r'\D', '', clock.split("+")[0])
                    minute = int(minute_digits) if minute_digits else 0
                    if minute < 45 or minute > 82:
                        continue

                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                    if not home or not away:
                        continue

                    h_name = (home.get("team") or {}).get("displayName", "Home")
                    a_name = (away.get("team") or {}).get("displayName", "Away")
                    h_score = int(home.get("score") or 0)
                    a_score = int(away.get("score") or 0)

                    h_stats = home.get("statistics") or []
                    a_stats = away.get("statistics") or []
                    stats = {
                        "h_shots": self._extract_stat(h_stats, "totalShots"),
                        "a_shots": self._extract_stat(a_stats, "totalShots"),
                        "h_sot": self._extract_stat(h_stats, "shotsOnTarget"),
                        "a_sot": self._extract_stat(a_stats, "shotsOnTarget"),
                        "h_corners": self._extract_stat(h_stats, "wonCorners"),
                        "a_corners": self._extract_stat(a_stats, "wonCorners"),
                    }

                    odds_list = comp.get("odds") or []
                    first_odds = odds_list if odds_list else {}
                    h_fav = True if not first_odds else ("-" in str((first_odds.get("homeTeamOdds") or {}).get("moneyLine", "")))

                    signal = self.compute_live_signal(minute, h_score, a_score, stats, h_fav)
                    if not signal:
                        continue

                    live_id = f"LIVE_{ev.get('id')}_{signal['linebet_name'][:10]}"
                    if self._already_sent(live_id):
                        continue

                    self._mark_sent(live_id)
                    self.auditor.log_pick(live_id, h_name, a_name, f"LIVE {league_name}", signal["market_ar"], signal["linebet_name"])

                    caption = (
                        f"🚨 رادار البث المباشر | {league_name} (د {minute}')\n"
                        f"⚽ {h_name} ({h_score}) 🆚 ({a_score}) {a_name}\n"
                        f"🧠 {signal['pattern']}\n"
                        f"🎯 {signal['market_ar']} | السعر >= {signal['min_odds']}"
                    )

                    self.card_gen.create_and_send_card({
                        "league": f"LIVE • {league_name}",
                        "kickoff": f"{minute}' ({h_score}-{a_score})",
                        "home": h_name,
                        "away": a_name,
                        "top_market": signal
                    }, caption)
            except Exception as e:
                print(f"Live scan error in {lg}: {e}")
