import json
import sqlite3
from datetime import datetime

class SelfLearningQuantEngine:
    def __init__(self, db_path="sent_matches.db"):
        self.db_path = db_path
        self._init_history_table()

    def _init_history_table(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS historical_picks (
                id TEXT PRIMARY KEY,
                match_date TEXT,
                home TEXT,
                away TEXT,
                league TEXT,
                market_category TEXT,
                market_ar TEXT,
                market_en TEXT,
                bayesian_prob REAL,
                min_odds REAL,
                outcome TEXT DEFAULT 'PENDING',
                created_at TEXT
            )
        """)
        conn.commit()
        conn.close()

    def record_selection(self, match_id, home, away, league, market_ar, market_en, prob, odds):
        m_low = market_en.lower()
        if "corner" in m_low:
            cat = "CORNERS"
        elif "card" in m_low:
            cat = "CARDS"
        elif "2nd half" in m_low:
            cat = "GOALS_2H"
        else:
            cat = "GOALS_FT"

        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT OR IGNORE INTO historical_picks
            (id, match_date, home, away, league, market_category, market_ar, market_en, bayesian_prob, min_odds, outcome, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
        """, (
            f"{match_id}_{cat}",
            datetime.now().strftime("%Y-%m-%d"),
            home, away, league, cat, market_ar, market_en,
            float(prob), float(odds),
            datetime.now().strftime("%Y-%m-%d %H:%M")
        ))
        conn.commit()
        conn.close()

    def sync_outcomes_and_learn(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            UPDATE historical_picks
            SET outcome = (
                SELECT status FROM audit_log
                WHERE (
                    historical_picks.id LIKE audit_log.rec_id || '_%'
                    OR (LOWER(historical_picks.home) = LOWER(audit_log.home) AND LOWER(historical_picks.away) = LOWER(audit_log.away))
                )
                AND audit_log.status IN ('WON', 'LOST', 'VOID')
                LIMIT 1
            )
            WHERE outcome IN ('PENDING', 'VOID')
            AND EXISTS (
                SELECT 1 FROM audit_log
                WHERE (
                    historical_picks.id LIKE audit_log.rec_id || '_%'
                    OR (LOWER(historical_picks.home) = LOWER(audit_log.home) AND LOWER(historical_picks.away) = LOWER(audit_log.away))
                )
                AND audit_log.status IN ('WON', 'LOST', 'VOID')
            )
        """)
        conn.commit()
        
        rows = conn.execute(
            "SELECT market_category, outcome FROM historical_picks WHERE outcome IN ('WON', 'LOST')"
        ).fetchall()
        conn.close()

        stats = {}
        for cat, out in rows:
            stats.setdefault(cat, {"won": 0, "lost": 0})
            if out == "WON":
                stats[cat]["won"] += 1
            else:
                stats[cat]["lost"] += 1

        learned_weights = {}
        for cat, s in stats.items():
            total = s["won"] + s["lost"]
            win_rate = round((s["won"] / total) * 100, 1) if total > 0 else 0.0
            # تعديل معامل الثقة تلقائياً بناءً على الأداء الفعلي
            if total >= 5 and win_rate < 55.0:
                multiplier = 0.88  # تشديد الفلتر عند انخفاض الدقة
                advice = "تشديد الصرامة تلقائياً"
            elif total >= 5 and win_rate >= 70.0:
                multiplier = 1.05  # تعزيز الأولوية عند التفوق
                advice = "سوق عالي الكفاءة"
            else:
                multiplier = 1.00
                advice = "قيد المعايرة المستمرة"

            learned_weights[cat] = {
                "won": s["won"],
                "lost": s["lost"],
                "total": total,
                "win_rate": win_rate,
                "multiplier": multiplier,
                "status_note": advice
            }

        with open("ai_learned_weights.json", "w", encoding="utf-8") as f:
            json.dump({
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M UTC"),
                "categories": learned_weights
            }, f, ensure_ascii=False, indent=2)

        return learned_weights
