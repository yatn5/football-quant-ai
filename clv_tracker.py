import os
import re
import sqlite3
import requests
from datetime import datetime, timezone

def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

SM_KEY = clean_secret("SPORTMONKS_KEY")

class ClosingLineValueTracker:
    def __init__(self, db_path="sent_matches.db"):
        self.db_path = db_path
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

    def register_opening_odds(self, fixture_id, match_name, market_en, detected_odds, kickoff_ts=0):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT OR IGNORE INTO clv_records
            (fixture_id, match_name, market_en, detected_odds, closing_odds, clv_pct, kickoff_ts, status)
            VALUES (?, ?, ?, ?, 0.0, 0.0, ?, 'OPEN')
        """, (str(fixture_id), match_name, market_en, float(detected_odds), int(kickoff_ts)))
        conn.commit()
        conn.close()

    def _fetch_closing_odds_sm(self, fixture_id):
        if not SM_KEY or not str(fixture_id).isdigit():
            return None
        try:
            url = f"https://api.sportmonks.com/v3/football/odds/pre-match/fixtures/{fixture_id}?api_token={SM_KEY}"
            r = requests.get(url, timeout=10)
            if r.status_code != 200:
                return None
            odds_list = r.json().get("data") or []
            for o in odds_list:
                label = str(o.get("label") or "").lower()
                val = float(o.get("value") or 0)
                if "over" in label and val >= 1.25:
                    return val
            return None
        except Exception:
            return None

    def update_closing_lines(self):
        conn = sqlite3.connect(self.db_path)
        now_ts = int(datetime.now(timezone.utc).timestamp())
        open_rows = conn.execute(
            "SELECT fixture_id, detected_odds, kickoff_ts FROM clv_records WHERE status = 'OPEN'"
        ).fetchall()

        for fid, det_odds, ko_ts in open_rows:
            if ko_ts > 0 and now_ts < (ko_ts - 600):
                continue
            close_odds = self._fetch_closing_odds_sm(fid)
            if close_odds and close_odds > 1.0 and det_odds > 1.0:
                clv_pct = round(((det_odds - close_odds) / close_odds) * 100, 2)
                conn.execute(
                    "UPDATE clv_records SET closing_odds = ?, clv_pct = ?, status = 'CLOSED' WHERE fixture_id = ?",
                    (close_odds, clv_pct, fid)
                )
            elif ko_ts > 0 and now_ts > (ko_ts + 7200):
                conn.execute("UPDATE clv_records SET status = 'EXPIRED' WHERE fixture_id = ?", (fid,))

        conn.commit()
        conn.close()

    def get_clv_summary(self):
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute("SELECT clv_pct FROM clv_records WHERE status = 'CLOSED'").fetchall()
        conn.close()
        if not rows:
            return {"avg_clv": 0.0, "beat_rate": 0.0, "count": 0}
        vals = [r for r in rows]
        avg_clv = round(sum(vals) / len(vals), 2)
        beat_rate = round((sum(1 for v in vals if v > 0) / len(vals)) * 100, 1)
        return {"avg_clv": avg_clv, "beat_rate": beat_rate, "count": len(vals)}
