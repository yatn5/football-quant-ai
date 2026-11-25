import json
import os
import sqlite3
from datetime import datetime

ARCHIVE_PICKS = [
    {"id": "a1", "date": "2026-11-23", "home": "Brondby IF", "away": "FC Midtjylland", "league": "Denmark Superliga", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "WON", "prob": 69.5, "odds": 1.51},
    {"id": "a2", "date": "2026-11-23", "home": "Gimnasia La Plata", "away": "Newells Old Boys", "league": "Primera División", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON", "prob": 69.6, "odds": 1.51},
    {"id": "a3", "date": "2026-11-23", "home": "Brentford", "away": "Everton", "league": "EPL", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "LOST", "prob": 69.5, "odds": 1.51},
    {"id": "a4", "date": "2026-11-23", "home": "Internacional", "away": "Vitoria", "league": "Brazil Série A", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON", "prob": 69.6, "odds": 1.51},
    {"id": "a5", "date": "2026-11-24", "home": "Botafogo", "away": "Sao Paulo", "league": "Brazil Série A", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "LOST", "prob": 69.4, "odds": 1.51},
    {"id": "a6", "date": "2026-11-24", "home": "Santos", "away": "Grêmio", "league": "Brazil Série A", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON", "prob": 70.0, "odds": 1.50}
]

def export_dashboard_json():
    conn = sqlite3.connect("sent_matches.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            rec_id TEXT PRIMARY KEY, day_str TEXT, home TEXT, away TEXT,
            league TEXT, market_ar TEXT, market_en TEXT, status TEXT DEFAULT 'PENDING'
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS historical_picks (
            id TEXT PRIMARY KEY, match_date TEXT, home TEXT, away TEXT,
            league TEXT, market_category TEXT, market_ar TEXT, market_en TEXT,
            bayesian_prob REAL, min_odds REAL, outcome TEXT DEFAULT 'PENDING', created_at TEXT
        )
    """)

    today_rows = conn.execute(
        "SELECT rec_id, day_str, home, away, league, market_ar, market_en, status FROM audit_log WHERE status != 'VOID' ORDER BY rowid DESC LIMIT 60"
    ).fetchall()

    hist_rows = conn.execute(
        "SELECT id, match_date, home, away, league, market_ar, market_en, outcome, bayesian_prob, min_odds FROM historical_picks ORDER BY rowid DESC LIMIT 200"
    ).fetchall()
    conn.close()

    today_picks = [{
        "id": str(rec_id), "date": str(day_str), "home": str(home), "away": str(away),
        "league": str(league), "market_ar": str(mkt_ar), "market_en": str(mkt_en), "status": str(status)
    } for rec_id, day_str, home, away, league, mkt_ar, mkt_en, status in today_rows]

    history_picks = [{
        "id": str(h_id), "date": str(m_date), "home": str(home), "away": str(away),
        "league": str(league), "market_ar": str(mkt_ar), "market_en": str(mkt_en),
        "status": str(out), "prob": prob or 0, "odds": odds or 1.5
    } for h_id, m_date, home, away, league, mkt_ar, mkt_en, out, prob, odds in hist_rows] + ARCHIVE_PICKS
    learned = {}
    if os.path.exists("ai_learned_weights.json"):
        try:
            with open("ai_learned_weights.json", "r", encoding="utf-8") as f:
                learned = json.load(f).get("categories", {})
        except Exception:
            learned = {}

    won = sum(1 for p in history_picks if p["status"] == "WON")
    lost = sum(1 for p in history_picks if p["status"] == "LOST")
    pending = sum(1 for p in today_picks if p["status"] == "PENDING")
    settled = won + lost
    win_rate = round((won / settled) * 100, 1) if settled > 0 else 0.0

    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M UTC"),
        "kpis": {"total": len(history_picks), "won": won, "lost": lost, "pending": pending, "win_rate": win_rate},
        "today_picks": today_picks,
        "history_picks": history_picks,
        "learned": learned
    }

    with open("dashboard_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    export_dashboard_json()
