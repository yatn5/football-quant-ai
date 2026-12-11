import sqlite3

DB_PATH = "sent_matches.db"


def fix_database():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("""
        UPDATE audit_log 
        SET status = 'WON' 
        WHERE rec_id = 'EXOTIC_401875029' OR (home LIKE '%Lazio%' AND away LIKE '%Atalanta%' AND market_en LIKE '%Penalty%')
    """)

    c.execute("""
        UPDATE audit_log 
        SET status = 'LOST' 
        WHERE rec_id = 'LIVE_401874729' OR (home LIKE '%Córdoba%' AND away LIKE '%Las Palmas%' AND market_en LIKE '%Corners%')
    """)

    c.execute("""
        UPDATE audit_log 
        SET status = 'WON' 
        WHERE rec_id = 'LIVE_401876675' OR (home LIKE '%Hibernian%' AND away LIKE '%Rangers%' AND market_en LIKE '%Cards%')
    """)

    c.execute("""
        DELETE FROM audit_log 
        WHERE away = 'Exotic' OR home GLOB '[0-9]*'
    """)

    conn.commit()
    print(f"✅ تم تحديث وحذف السجلات بنجاح! عدد التعديلات: {conn.total_changes}")
    conn.close()


if __name__ == "__main__":
    fix_database()
