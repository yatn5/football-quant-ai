import os
import re
import sqlite3
import statistics
import requests
from datetime import datetime, timezone


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


ODDS_KEY = clean_secret("ODDS_API_KEY")


class ClosingLineValueTracker:
    def __init__(self, db_path="sent_matches.db"):
        self.db_path = db_path
        import base64

        self.odds_url = base64.b64decode(
            "aHR0cHM6Ly9hcGkudGhlLW9kZHMtYXBpLmNvbS92NC9zcG9ydHMvdXBjb21pbmcvb2Rkcw=="
        ).decode()
        self.stop_words = {
            "club",
            "city",
            "united",
            "real",
            "athletic",
            "sporting",
            "inter",
            "fc",
            "sc",
            "cf",
        }
        self._init_clv_table()

    def _init_clv_table(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clv_records (
                fixture_id TEXT PRIMARY KEY,
                match_name TEXT,
                market_en TEXT,
                detected_odds REAL,
                closing_odds REAL,
                clv_pct REAL,
                kickoff_ts INTEGER,
                status TEXT DEFAULT 'OPEN'
            )
        """)
        conn.commit()
        conn.close()

    def register_opening_odds(
        self, fixture_id, match_name, market_en, detected_odds, kickoff_ts=0
    ):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT OR IGNORE INTO clv_records
            (fixture_id, match_name, market_en, detected_odds, closing_odds, clv_pct, kickoff_ts, status)
            VALUES (?, ?, ?, ?, 0.0, 0.0, ?, 'OPEN')
        """,
            (
                str(fixture_id),
                match_name,
                market_en,
                float(detected_odds),
                int(kickoff_ts),
            ),
        )
        conn.commit()
        conn.close()

    def _fetch_all_upcoming_sharp_odds(self):
        if not ODDS_KEY:
            return []
        try:
            params = {
                "apiKey": ODDS_KEY,
                "regions": "eu,uk",
                "markets": "totals",
                "oddsFormat": "decimal",
            }
            r = requests.get(self.odds_url, params=params, timeout=10)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return []

    def _clean_tokens(self, name):
        tokens = [
            w
            for w in str(name).lower().split()
            if len(w) > 3 and w not in self.stop_words
        ]
        return tokens if tokens else [str(name).lower()[:5]]

    def _find_closing_price(self, games, match_name, market_en):
        parts = match_name.lower().split(" vs ")
        if len(parts) < 2:
            return None
        h_words = self._clean_tokens(parts[0])
        a_words = self._clean_tokens(parts[-1])

        side = (
            "Over"
            if "over" in market_en.lower()
            else ("Under" if "under" in market_en.lower() else "")
        )
        point = None
        for tok in market_en.replace("+", " ").replace("-", " ").split():
            try:
                point = float(tok)
                break
            except ValueError:
                continue
        if not side or point is None:
            return None

        for g in games:
            gh = g.get("home_team", "").lower()
            ga = g.get("away_team", "").lower()
            if any(w in gh for w in h_words) and any(w in ga for w in a_words):
                prices = []
                for bk in g.get("bookmakers", []):
                    for m in bk.get("markets", []):
                        if m.get("key") == "totals":
                            for out in m.get("outcomes", []):
                                if (
                                    out.get("name") == side
                                    and out.get("point") == point
                                ):
                                    p = float(out.get("price", 0))
                                    if p > 1.01:
                                        prices.append(p)
                if prices:
                    return round(statistics.median(prices), 2)
        return None

    def update_closing_lines(self):
        conn = sqlite3.connect(self.db_path)
        now_ts = int(datetime.now(timezone.utc).timestamp())
        open_rows = conn.execute(
            "SELECT fixture_id, match_name, market_en, detected_odds, kickoff_ts FROM clv_records WHERE status = 'OPEN'"
        ).fetchall()

        if not open_rows:
            conn.close()
            return

        games_cache = None
        for fid, m_name, mkt_en, det_odds, ko_ts in open_rows:
            # نافذة 45 دقيقة قبل انطلاق المباراة لضمان التقاط سعر الإغلاق
            if ko_ts > 0 and (ko_ts - 2700) <= now_ts <= (ko_ts + 300):
                if games_cache is None:
                    games_cache = self._fetch_all_upcoming_sharp_odds()
                close_odds = self._find_closing_price(games_cache, m_name, mkt_en)
                if close_odds and close_odds > 1.0 and det_odds > 1.0:
                    clv_pct = round(((det_odds - close_odds) / close_odds) * 100, 2)
                    conn.execute(
                        "UPDATE clv_records SET closing_odds = ?, clv_pct = ?, status = 'CLOSED' WHERE fixture_id = ?",
                        (close_odds, clv_pct, fid),
                    )
            elif ko_ts > 0 and now_ts > (ko_ts + 600):
                conn.execute(
                    "UPDATE clv_records SET status = 'EXPIRED' WHERE fixture_id = ?",
                    (fid,),
                )

        conn.commit()
        conn.close()

    def get_clv_summary(self):
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT clv_pct FROM clv_records WHERE status = 'CLOSED'"
        ).fetchall()
        conn.close()
        if not rows:
            return {"avg_clv": 0.0, "beat_rate": 0.0, "count": 0}
        vals = [float(next(iter(r), 0.0)) for r in rows]
        avg_clv = round(sum(vals) / len(vals), 2)
        beat_rate = round((sum(1 for v in vals if v > 0) / len(vals)) * 100, 1)
        return {"avg_clv": avg_clv, "beat_rate": beat_rate, "count": len(vals)}
