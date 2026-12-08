import sqlite3
import json

DB_PATH = "sent_matches.db"

def fix_database():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # 1. تصحيح Lazio vs Atalanta (احتُسبت ركلة جزاء وسُجّلت في د20 -> WON)
    c.execute("""
        UPDATE sent_matches 
        SET status = 'WON' 
        WHERE id = 'EXOTIC_401875029' OR (home LIKE '%Lazio%' AND away LIKE '%Atalanta%' AND market_en LIKE '%Penalty%')
    """)

    # 2. تصحيح Córdoba vs Las Palmas (انتهت بـ 6 ركنيات فقط -> LOST لخط Over 10.5)
    c.execute("""
        UPDATE sent_matches 
        SET status = 'LOST' 
        WHERE id = 'LIVE_401874729' OR (home LIKE '%Córdoba%' AND away LIKE '%Las Palmas%' AND market_en LIKE '%Corners%')
    """)

    # 3. تصحيح Hibernian vs Rangers (4 بطاقات صفراء + بطاقة حمراء ثانية = 5 بطاقات -> WON)
    c.execute("""
        UPDATE sent_matches 
        SET status = 'WON' 
        WHERE id = 'LIVE_401876675' OR (home LIKE '%Hibernian%' AND away LIKE '%Rangers%' AND market_en LIKE '%Cards%')
    """)

    # 4. حذف الصفقات المكسورة التي تحتوي على أرقام بدل أسماء فرق
    c.execute("""
        DELETE FROM sent_matches 
        WHERE away = 'Exotic' OR home GLOB '[0-9]*'
    """)

    conn.commit()
    print(f"✅ تم تحديث وحذف السجلات بنجاح! عدد التعديلات: {conn.total_changes}")
    conn.close()

if __name__ == "__main__":
    fix_database()
