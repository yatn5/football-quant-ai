import json
import sqlite3
from datetime import datetime, timedelta, timezone
from clv_tracker import ClosingLineValueTracker

ARCHIVE_PICKS = [
    {"id": "a1", "date": "2026-11-23", "home": "Brondby IF", "away": "FC Midtjylland", "league": "Denmark Superliga", "cat": "CARDS", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "WON", "prob": 69.5, "odds": 1.51},
    {"id": "a2", "date": "2026-11-23", "home": "Gimnasia La Plata", "away": "Newells Old Boys", "league": "Primera División", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON", "prob": 69.6, "odds": 1.51},
    {"id": "a3", "date": "2026-11-23", "home": "Brentford", "away": "Everton", "league": "EPL", "cat": "CARDS", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "LOST", "prob": 69.5, "odds": 1.51},
    {"id": "a4", "date": "2026-11-23", "home": "Internacional", "away": "Vitoria", "league": "Brazil Série A", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON", "prob": 69.6, "odds": 1.51},
    {"id": "a5", "date": "2026-11-24", "home": "Botafogo", "away": "Sao Paulo", "league": "Brazil Série A", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "LOST", "prob": 69.4, "odds": 1.51},
    {"id": "a6", "date": "2026-11-24", "home": "Santos", "away": "Grêmio", "league": "Brazil Série A", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 9.5 ركنية", "market_en": "Corners - Total Over 9.5", "status": "WON", "prob": 70.0, "odds": 1.50},
    {"id": "a7", "date": "2026-11-24", "home": "Oxford Utd", "away": "Spurs U21", "league": "EFL Trophy", "cat": "GOALS_2H", "market_ar": "🔥 الشوط الثاني: أكثر من 1.5 هدف", "market_en": "2nd Half - Total Over 1.5", "status": "LOST", "prob": 66.0, "odds": 1.60},
    {"id": "a8", "date": "2026-11-24", "home": "Salford City", "away": "Sunderland U21", "league": "EFL Trophy", "cat": "GOALS_FT", "market_ar": "⚽ المباراة: أكثر من 2.5 هدف", "market_en": "Total Over 2.5", "status": "WON", "prob": 68.5, "odds": 1.55},
    {"id": "a9", "date": "2026-11-24", "home": "Middlesbrough", "away": "Swansea", "league": "Championship", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 8.5 ركنية", "market_en": "Corners - Total Over 8.5", "status": "WON", "prob": 69.0, "odds": 1.52},
    {"id": "a10", "date": "2026-11-24", "home": "Blackpool", "away": "Leicester City", "league": "Championship", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 8.5 ركنية", "market_en": "Corners - Total Over 8.5", "status": "WON", "prob": 68.8, "odds": 1.52},
    {"id": "a11", "date": "2026-11-24", "home": "Sheffield Utd", "away": "Southampton", "league": "Championship", "cat": "CARDS", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "WON", "prob": 69.2, "odds": 1.51},
    {"id": "a12", "date": "2026-11-24", "home": "Norwich City", "away": "QPR", "league": "Championship", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 8.5 ركنية", "market_en": "Corners - Total Over 8.5", "status": "LOST", "prob": 68.5, "odds": 1.52},
    {"id": "a13", "date": "2026-11-24", "home": "Bromley", "away": "Wycombe", "league": "League One", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 8.5 ركنية", "market_en": "Corners - Total Over 8.5", "status": "WON", "prob": 68.0, "odds": 1.53},
    {"id": "a14", "date": "2026-11-24", "home": "Portsmouth", "away": "West Ham", "league": "Championship", "cat": "CARDS", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "LOST", "prob": 68.9, "odds": 1.51},
    {"id": "a15", "date": "2026-11-24", "home": "Bristol City", "away": "Wrexham", "league": "Championship", "cat": "CARDS", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "WON", "prob": 69.1, "odds": 1.51},
    {"id": "a16", "date": "2026-11-24", "home": "Charlton", "away": "Lincoln City", "league": "League One", "cat": "CARDS", "market_ar": "🟨 البطاقات: أكثر من 3.5 بطاقة", "market_en": "Yellow Cards - Total Over 3.5", "status": "LOST", "prob": 68.4, "odds": 1.52},
    {"id": "a17", "date": "2026-11-24", "home": "Cardiff City", "away": "Preston", "league": "Championship", "cat": "GOALS_2H", "market_ar": "🔥 الشوط الثاني: أكثر من 1.5 هدف", "market_en": "2nd Half - Total Over 1.5", "status": "WON", "prob": 67.8, "odds": 1.58},
    {"id": "a18", "date": "2026-11-24", "home": "Bradford City", "away": "Barnsley", "league": "League One", "cat": "GOALS_2H", "market_ar": "🔥 الشوط الثاني: أكثر من 1.5 هدف", "market_en": "2nd Half - Total Over 1.5", "status": "WON", "prob": 67.5, "odds": 1.60},
    {"id": "a19", "date": "2026-11-24", "home": "Wolves", "away": "Derby County", "league": "Championship", "cat": "GOALS_2H", "market_ar": "🔥 الشوط الثاني: أكثر من 1.5 هدف", "market_en": "2nd Half - Total Over 1.5", "status": "WON", "prob": 68.2, "odds": 1.57},
    {"id": "a20", "date": "2026-11-24", "home": "Chapecoense", "away": "Palmeiras", "league": "Brazil Série A", "cat": "CORNERS", "market_ar": "🚩 الركنيات: أكثر من 8.5 ركنية", "market_en": "Corners - Total Over 8.5", "status": "WON", "prob": 69.5, "odds": 1.51}
]

def export_dashboard_json():
    conn = sqlite3.connect("sent_matches.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            rec_id TEXT PRIMARY KEY, day_str TEXT, home TEXT, away TEXT,
            league TEXT, market_ar TEXT, market_en TEXT, status TEXT DEFAULT 'PENDING',
            home_logo TEXT DEFAULT '', away_logo TEXT DEFAULT ''
        )
    """)
    for col in ("home_logo", "away_logo"):
        try:
            conn.execute(f"ALTER TABLE audit_log ADD COLUMN {col} TEXT DEFAULT ''")
        except Exception:
            pass
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    missing_exotics = conn.execute(
        "SELECT match_id FROM sent WHERE match_id LIKE 'EXOTIC_%' AND substr(sent_at, 1, 10) = ? AND match_id NOT IN (SELECT rec_id FROM audit_log)",
        (today_utc,)
    ).fetchall()
    for (m_id,) in missing_exotics:
        parts = m_id.replace("EXOTIC_", "").split("_")
        h_lbl = parts[0].title() if len(parts) > 0 else "Match"
        a_lbl = parts[1].title() if len(parts) > 1 else "Exotic"
        conn.execute(
            "INSERT OR IGNORE INTO audit_log (rec_id, day_str, home, away, league, market_ar, market_en, status) VALUES (?, ?, ?, ?, 'EXOTIC RADAR', '🎯 سوق خاص: احتساب ركلة جزاء (Penalty - Yes)', 'Penalty Awarded - Yes', 'PENDING')",
            (m_id, today_utc, h_lbl, a_lbl)
    )
    conn.commit()
    cutoff_day = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    # إغلاق فوري لأي صفقة قديمة عالقة ولأي صفقة مباشرة من الأمس
    conn.execute("UPDATE audit_log SET status = 'VOID' WHERE status = 'PENDING' AND day_str < ?", (cutoff_day,))
    conn.execute("UPDATE audit_log SET status = 'VOID' WHERE status = 'PENDING' AND day_str < ? AND (rec_id LIKE 'LIVE_%' OR market_ar LIKE '%حية%')", (today_utc,))
    try:
        conn.execute("UPDATE historical_picks SET outcome = 'VOID' WHERE outcome = 'PENDING' AND substr(match_date, 1, 10) < ?", (cutoff_day,))
    except Exception:
        pass
    conn.commit()

    all_rows = conn.execute(
        """SELECT rec_id, day_str, home, away, league, market_ar, market_en, status, home_logo, away_logo
           FROM audit_log WHERE status != 'VOID' ORDER BY rowid DESC LIMIT 220"""
    ).fetchall()

    hist_rows = []
    try:
        hist_rows = conn.execute(
            """SELECT id, match_date, home, away, league, market_category, market_ar, market_en, outcome, bayesian_prob, min_odds
               FROM historical_picks WHERE outcome != 'VOID' ORDER BY rowid DESC LIMIT 200"""
        ).fetchall()
    except Exception:
        pass
    conn.close()

    today_picks, live_picks, player_picks, exotic_picks, finished_audit = [], [], [], [], []
    seen_keys, logo_lookup = set(), {}

    for rec_id, day_str, home, away, league, mkt_ar, mkt_en, status, h_logo, a_logo in all_rows:
        rid = str(rec_id)
        if h_logo:
            logo_lookup[str(home).lower()] = h_logo
        if a_logo:
            logo_lookup[str(away).lower()] = a_logo
        dedup = f"{day_str}_{str(home)[:6].lower()}_{str(away)[:6].lower()}_{str(mkt_en)}"
        if dedup in seen_keys:
            continue
        seen_keys.add(dedup)

        item = {
            "id": rid, "date": str(day_str), "home": str(home), "away": str(away),
            "league": str(league), "market_ar": str(mkt_ar), "market_en": str(mkt_en),
            "status": str(status), "home_logo": str(h_logo or ""), "away_logo": str(a_logo or "")
        }
        if rid.startswith("PLAYER_"):
            player_picks.append(item)
        elif rid.startswith("EXOTIC_") or rid.startswith("LAG_"):
            exotic_picks.append(item)
        elif rid.startswith("LIVE_") or "حية" in str(mkt_ar):
            live_picks.append(item)
        else:
            today_picks.append(item)

        if status in ("WON", "LOST"):
            finished_audit.append({**item, "cat": "GOALS_FT", "prob": 70.0, "odds": 1.60})

    db_hist, seen_hist = [], set()
    for h_id, m_date, home, away, league, cat, mkt_ar, mkt_en, out, prob, odds in hist_rows:
        clean_lg = "Brazil Série A" if "brazil" in str(league).lower() else str(league)
        h_key = f"{str(m_date)[:10]}_{str(home)[:6].lower()}_{str(away)[:6].lower()}_{str(mkt_en)}"
        if h_key in seen_hist:
            continue
        seen_hist.add(h_key)
        db_hist.append({
            "id": str(h_id), "date": str(m_date), "home": str(home), "away": str(away),
            "league": clean_lg, "cat": str(cat), "market_ar": str(mkt_ar), "market_en": str(mkt_en),
            "status": str(out), "prob": prob or 0, "odds": odds or 1.5,
            "home_logo": logo_lookup.get(str(home).lower(), ""),
            "away_logo": logo_lookup.get(str(away).lower(), "")
        })

    for fa in finished_audit:
        f_key = f"{fa['date'][:10]}_{fa['home'][:6].lower()}_{fa['away'][:6].lower()}_{fa['market_en']}"
        if f_key not in seen_hist:
            seen_hist.add(f_key)
            db_hist.append(fa)

    history_picks = db_hist + ARCHIVE_PICKS
    won = sum(1 for p in history_picks if p["status"] == "WON")
    lost = sum(1 for p in history_picks if p["status"] == "LOST")
    pending = sum(1 for p in (today_picks + live_picks + player_picks + exotic_picks) if p["status"] == "PENDING")
    settled = won + lost
    win_rate = round((won / settled) * 100, 1) if settled > 0 else 0.0

    stats = {}
    for p in history_picks:
        if p["status"] not in ("WON", "LOST"):
            continue
        c = p.get("cat") or "GOALS_FT"
        stats.setdefault(c, {"won": 0, "lost": 0})
        if p["status"] == "WON":
            stats[c]["won"] += 1
        else:
            stats[c]["lost"] += 1

    learned = {}
    for c, s in stats.items():
        tot = s["won"] + s["lost"]
        wr = round((s["won"] / tot) * 100, 1) if tot > 0 else 0.0
        mult, note = (0.90, "تشديد الفلتر تلقائياً") if (tot >= 5 and wr < 58.0) else ((1.05, "سوق عالي الكفاءة") if (tot >= 5 and wr >= 70.0) else (1.00, "توازن مستقر"))
        learned[c] = {"won": s["won"], "lost": s["lost"], "total": tot, "win_rate": wr, "multiplier": mult, "status_note": note}

    clv_stats = ClosingLineValueTracker().get_clv_summary()
    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "kpis": {"total": len(history_picks), "won": won, "lost": lost, "pending": pending, "win_rate": win_rate},
        "today_picks": today_picks[:30], "live_picks": live_picks[:30],
        "player_picks": player_picks[:30], "exotic_picks": exotic_picks[:30],
        "history_picks": history_picks[:120], "clv": clv_stats, "learned": learned
    }
    with open("dashboard_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    import subprocess
    try:
        subprocess.run(["git", "add", "dashboard_data.json", "ai_learned_weights.json"], check=False)
        subprocess.run(["git", "commit", "-m", "Live dashboard sync"], check=False)
        subprocess.run(["git", "push"], check=False)
    except Exception:
        pass
if __name__ == "__main__":
    export_dashboard_json()


