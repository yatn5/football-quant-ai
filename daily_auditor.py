import os
import re
import sqlite3
import requests
from datetime import datetime, timedelta
from visual_card_generator import QuantVisualCardGenerator

def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")
SM_KEY = clean_secret("SPORTMONKS_KEY")

class DailyQuantAuditor:
    def __init__(self):
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self._init_tables()

    def _init_tables(self):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                rec_id TEXT PRIMARY KEY,
                day_str TEXT,
                home TEXT,
                away TEXT,
                league TEXT,
                market_ar TEXT,
                market_en TEXT,
                status TEXT DEFAULT 'PENDING'
            )
        """)
        conn.execute("CREATE TABLE IF NOT EXISTS daily_reports (day_str TEXT PRIMARY KEY)")
        conn.commit()
        conn.close()

    def log_pick(self, rec_id, home, away, league, market_ar, market_en):
        day_str = datetime.now().strftime("%Y-%m-%d")
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            "INSERT OR IGNORE INTO audit_log (rec_id, day_str, home, away, league, market_ar, market_en, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING')",
            (str(rec_id), day_str, home, away, league, market_ar, market_en)
        )
        conn.commit()
        conn.close()

    def _check_fixture_sm(self, fixture_id):
        if not SM_KEY or not str(fixture_id).isdigit():
            return None
        try:
            url = f"https://sportmonks.com{fixture_id}?api_token={SM_KEY}&include=scores;statistics.type"
            r = requests.get(url, timeout=10)
            if r.status_code != 200:
                return None
            data = r.json().get("data") or {}
            state_id = data.get("state_id")
            if state_id not in (5, 7, 8):
                return None
            scores = data.get("scores") or []
            ft_goals, ht_goals = 0, 0
            for sc in scores:
                desc = sc.get("description", "")
                goals = sc.get("score", {}).get("goals", 0)
                if desc == "CURRENT":
                    ft_goals += goals
                elif desc == "1ST_HALF":
                    ht_goals += goals
            sh_goals = max(0, ft_goals - ht_goals)
            corners, cards = 0.0, 0.0
            for st in (data.get("statistics") or []):
                code = (st.get("type") or {}).get("code", "")
                val = float((st.get("data") or {}).get("value") or 0)
                if "corner" in code:
                    corners += val
                elif "yellowcard" in code or "redcard" in code:
                    cards += val
            return {"goals": ft_goals, "sh_goals": sh_goals, "corners": corners, "cards": cards}
        except Exception:
            return None

    def _evaluate(self, mkt_en, res):
        m = mkt_en.lower()
        num = re.search(r'(\d+\.?\d*)', m)
        line = float(num.group(1)) if num else 2.5
        if "corner" in m:
            return ("WON" if res["corners"] > line else "LOST") if res["corners"] > 0 else "VOID"
        if "card" in m:
            return ("WON" if res["cards"] > line else "LOST") if res["cards"] > 0 else "VOID"
        if "2nd half" in m:
            return "WON" if res["sh_goals"] > line else "LOST"
        if "over" in m:
            return "WON" if res["goals"] > line else "LOST"
        return "VOID"

    def run_audit_and_report(self):
        conn = sqlite3.connect("sent_matches.db")
        today_str = datetime.now().strftime("%Y-%m-%d")
        pending = conn.execute("SELECT rec_id, day_str, home, away, market_en FROM audit_log WHERE status = 'PENDING'").fetchall()

        for rec_id, day_str, home, away, mkt_en in pending:
            res = self._check_fixture_sm(rec_id)
            if res:
                outcome = self._evaluate(mkt_en, res)
                conn.execute("UPDATE audit_log SET status = ? WHERE rec_id = ?", (outcome, rec_id))
            elif day_str < today_str:
                conn.execute("UPDATE audit_log SET status = 'VOID' WHERE rec_id = ?", (rec_id,))
        conn.commit()

        days = conn.execute("SELECT DISTINCT day_str FROM audit_log").fetchall()
        for (day_str,) in days:
            if conn.execute("SELECT 1 FROM daily_reports WHERE day_str = ?", (day_str,)).fetchone():
                continue
            rem = conn.execute("SELECT COUNT(*) FROM audit_log WHERE day_str = ? AND status = 'PENDING'", (day_str,)).fetchone()[0]
            rows = conn.execute("SELECT home, away, market_ar, status FROM audit_log WHERE day_str = ? AND status IN ('WON','LOST')", (day_str,)).fetchall()
            if rem == 0 and len(rows) > 0:
                won = sum(1 for r in rows if r[3] == "WON")
                lost = sum(1 for r in rows if r[3] == "LOST")
                total = won + lost
                rate = round((won / total) * 100, 1)
                msg = f"📋 خلاصة الجرد اليومي | {day_str}\n🫡 يا مديري، انتهت مباريات اليوم:\n✅ ناجحة: {won} | ❌ خاسرة: {lost} | 🏆 الدقة: {rate}%"
                base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
                requests.post(base + TG_TOKEN + "/sendMessage", json={"chat_id": TG_CHAT_ID, "text": msg}, timeout=15)
                conn.execute("INSERT INTO daily_reports VALUES (?)", (day_str,))
                conn.commit()
        conn.close()
