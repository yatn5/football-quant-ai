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

    # استيراد المباريات القديمة التي أُرسلت اليوم قبل تفعيل سجل الجرد
    try:
        old_sent = conn.execute("SELECT match_id, sent_at FROM sent").fetchall()
        for m_id, s_at in old_sent:
            day_part = str(s_at)[:10] if s_at else datetime.now().strftime("%Y-%m-%d")
            if str(m_id).startswith("LIVE_"):
                parts = str(m_id).split("_")
                h_name = parts[1] if len(parts) > 1 else "Live Match"
                a_name = parts[2] if len(parts) > 2 else "In-Play"
                mkt = parts[3] if len(parts) > 3 else "Live Opportunity"
                conn.execute(
                    "INSERT OR IGNORE INTO audit_log VALUES (?, ?, ?, ?, 'LIVE RADAR', ?, ?, 'PENDING')",
                    (str(m_id), day_part, h_name, a_name, mkt, mkt)
                )
    except Exception:
        pass
    conn.commit()

    rows = conn.execute(
        "SELECT rec_id, day_str, home, away, league, market_ar, market_en, status FROM audit_log ORDER BY rowid DESC LIMIT 100"
    ).fetchall()
    conn.close()

    won = sum(1 for r in rows if r[7] == "WON")
    lost = sum(1 for r in rows if r[7] == "LOST")
    pending = sum(1 for r in rows if r[7] == "PENDING")
    settled = won + lost
    win_rate = round((won / settled) * 100, 1) if settled > 0 else 0.0

    picks = []
    for r in rows:
        picks.append({
            "id": r[0],
            "date": r[1],
            "home": r[2],
            "away": r[3],
            "league": r[4],
            "market_ar": r[5],
            "market_en": r[6],
            "status": r[7]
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
    print(f"Dashboard JSON exported: {len(picks)} picks.")

if __name__ == "__main__":
    export_dashboard_json()
