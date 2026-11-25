import json
import sqlite3
from datetime import datetime

ARCHIVE_PICKS = [
    {"id": "a1", "date": "2026-11-23", "home": "Brondby IF", "away": "FC Midtjylland", "league": "Denmark Superliga", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "WON"},
    {"id": "a2", "date": "2026-11-23", "home": "Gimnasia La Plata", "away": "Newells Old Boys", "league": "Primera División", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON"},
    {"id": "a3", "date": "2026-11-23", "home": "Brentford", "away": "Everton", "league": "EPL", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "LOST"},
    {"id": "a4", "date": "2026-11-23", "home": "Internacional", "away": "Vitoria", "league": "Brazil Série A", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON"},
    {"id": "a5", "date": "2026-11-24", "home": "Botafogo", "away": "Sao Paulo", "league": "Brazil Série A", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "LOST"},
    {"id": "a6", "date": "2026-11-24", "home": "Santos", "away": "Grêmio", "league": "Brazil Série A", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON"}
]

def export_dashboard_json():
    conn = sqlite3.connect("sent_matches.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            rec_id TEXT PRIMARY KEY, day_str TEXT, home TEXT, away TEXT,
            league TEXT, market_ar TEXT, market_en TEXT, status TEXT DEFAULT 'PENDING'
        )
    """)
    rows = conn.execute(
        "SELECT rec_id, day_str, home, away, league, market_ar, market_en, status FROM audit_log WHERE status != 'VOID' ORDER BY rowid DESC LIMIT 100"
    ).fetchall()


    db_picks = []
    for r in rows:
        db_picks.append({
            "id": str(r[0] or ""),
            "date": str(r[1] or ""),
            "home": str(r[2] or "Team A"),
            "away": str(r[3] or "Team B"),
            "league": str(r[4] or "League"),
            "market_ar": str(r[5] or "سوق كمي"),
            "market_en": str(r[6] or "Quant Market"),
            "status": str(r[7] or "PENDING")
        })


    all_picks = db_picks + ARCHIVE_PICKS
    won = sum(1 for p in all_picks if p["status"] == "WON")
    lost = sum(1 for p in all_picks if p["status"] == "LOST")
    pending = sum(1 for p in all_picks if p["status"] == "PENDING")
    settled = won + lost
    win_rate = round((won / settled) * 100, 1) if settled > 0 else 0.0

    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M UTC"),
        "kpis": {"total": len(all_picks), "won": won, "lost": lost, "pending": pending, "win_rate": win_rate},
        "picks": all_picks
    }

    with open("dashboard_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    export_dashboard_json()
