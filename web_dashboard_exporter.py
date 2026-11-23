import json
import sqlite3
from datetime import datetime

def export_dashboard_json():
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
    rows = conn.execute(
        "SELECT rec_id, day_str, home, away, league, market_ar, market_en, status FROM audit_log ORDER BY rowid DESC LIMIT 100"
    ).fetchall()
    conn.close()

    won = sum(1 for r in rows if r == "WON")
    lost = sum(1 for r in rows if r == "LOST")
    pending = sum(1 for r in rows if r == "PENDING")
    settled = won + lost
    win_rate = round((won / settled) * 100, 1) if settled > 0 else 0.0

    picks = []
    for r in rows:
        picks.append({
            "id": r,
            "date": r,
            "home": r,
            "away": r,
            "league": r,
            "market_ar": r,
            "market_en": r,
            "status": r
        })

    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M UTC"),
        "kpis": {
            "total": len(rows),
            "won": won,
            "lost": lost,
            "pending": pending,
            "win_rate": win_rate
        },
        "picks": picks
    }

    with open("dashboard_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("Dashboard JSON exported successfully.")

if __name__ == "__main__":
    export_dashboard_json()
