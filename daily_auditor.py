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

class DailyQuantAuditor:
    def __init__(self):
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.headers = {"User-Agent": "Mozilla/5.0"}
        self.leagues = [
            "eng.1", "eng.2", "eng.3", "eng.4", "eng.fa", "eng.league_cup", "eng.trophy",
            "esp.1", "esp.2", "ita.1", "ita.2", "ger.1", "ger.2", "fra.1", "fra.2",
            "ned.1", "por.1", "bel.1", "tur.1", "den.1", "swe.1", "nor.1", "sco.1",
            "uefa.champions", "uefa.europa", "uefa.europa.conf",
            "mex.1", "bra.1", "bra.2", "arg.1", "usa.1",
            "afc.champions", "afc.cup", "caf.champions", "caf.confed",
            "ksa.1", "egy.1", "alg.1", "mar.1", "fifa.world.u17"
        ]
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

    def _fetch_finished_results(self):
        finished = {}
        dates = [datetime.now().strftime("%Y%m%d"), (datetime.now() - timedelta(days=1)).strftime("%Y%m%d")]
        for d in dates:
            for lg in self.leagues:
                try:
                    url = f"https://espn.com{lg}/scoreboard?dates={d}"
                    r = requests.get(url, headers=self.headers, timeout=6)
                    if r.status_code != 200:
                        continue
                    for ev in (r.json().get("events") or []):
                        if ev.get("status", {}).get("type", {}).get("state") != "post":
                            continue
                        comp = next(iter(ev.get("competitions") or []), {})
                        comps = comp.get("competitors") or []
                        h = next((c for c in comps if c.get("homeAway") == "home"), {})
                        a = next((c for c in comps if c.get("homeAway") == "away"), {})
                        h_name = h.get("team", {}).get("displayName", "").lower()
                        a_name = a.get("team", {}).get("displayName", "").lower()
                        goals = int(h.get("score", 0)) + int(a.get("score", 0))
                        corners, cards = 0.0, 0.0
                        for side in (h, a):
                            for st in (side.get("statistics") or []):
                                if st.get("name") == "wonCorners":
                                    corners += float(st.get("displayValue", 0))
                                elif st.get("name") == "yellowCards":
                                    cards += float(st.get("displayValue", 0))
                        finished[f"{h_name}|{a_name}"] = {"goals": goals, "corners": corners, "cards": cards}
                except Exception:
                    continue
        return finished

    def _evaluate_market(self, mkt_en, res):
        m = mkt_en.lower()
        num_match = re.search(r'(\d+\.?\d*)', m)
        line = float(num_match.group(1)) if num_match else 2.5
        if "corner" in m:
            if res["corners"] == 0:
                return "VOID"
            return "WON" if ("over" in m and res["corners"] > line) or ("under" in m and res["corners"] < line) else "LOST"
        if "card" in m:
            if res["cards"] == 0:
                return "VOID"
            return "WON" if ("over" in m and res["cards"] > line) or ("under" in m and res["cards"] < line) else "LOST"
        if "over" in m:
            return "WON" if res["goals"] > line else "LOST"
        if "under" in m:
            return "WON" if res["goals"] < line else "LOST"
        return "VOID"

    def run_audit_and_report(self):
        conn = sqlite3.connect("sent_matches.db")
        pending = conn.execute("SELECT rec_id, home, away, market_en FROM audit_log WHERE status = 'PENDING'").fetchall()
        if pending:
            results = self._fetch_finished_results()
            for rec_id, home, away, mkt_en in pending:
                h_key = home.lower().split()[0][:5]
                a_key = away.lower().split()[0][:5]
                matched = next((v for k, v in results.items() if h_key in k and a_key in k), None)
                if matched:
                    outcome = self._evaluate_market(mkt_en, matched)
                    conn.execute("UPDATE audit_log SET status = ? WHERE rec_id = ?", (outcome, rec_id))
            conn.commit()

        days = conn.execute("SELECT DISTINCT day_str FROM audit_log").fetchall()
        for (day_str,) in days:
            if conn.execute("SELECT 1 FROM daily_reports WHERE day_str = ?", (day_str,)).fetchone():
                continue
            rem = conn.execute("SELECT COUNT(*) FROM audit_log WHERE day_str = ? AND status = 'PENDING'", (day_str,)).fetchone()[0]
            rows = conn.execute("SELECT home, away, market_ar, status FROM audit_log WHERE day_str = ? AND status != 'VOID'", (day_str,)).fetchall()
            if rem == 0 and len(rows) > 0:
                won = sum(1 for r in rows if r[3] == "WON")
                lost = sum(1 for r in rows if r[3] == "LOST")
                total = won + lost
                if total == 0:
                    continue
                rate = round((won / total) * 100, 1)
                verdict = "اقتنصنا الأغلبية بنجاح ممتاز 🎯" if rate >= 65 else ("أداء إيجابي متوازن 📈" if rate >= 50 else "يوم تقلبات عالية، تم ضبط المخاطر 🛡️")

                msg = f"📋 خلاصة الجرد اليومي | {day_str}\n"
                msg += f"🫡 يا مديري، انتهت جميع مباريات اليوم وهذا تقييم الأداء:\n"
                msg += "━━━━━━━━━━━━━━━━━━━━\n"
                msg += f"📊 إجمالي الفرص المقترحة: {total}\n"
                msg += f"✅ صفقات ناجحة (WON): {won}\n"
                msg += f"❌ صفقات خاسرة (LOST): {lost}\n"
                msg += f"🏆 نسبة الدقة اليومية: {rate}%\n"
                msg += f"💡 التقييم العام: {verdict}\n"
                msg += "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n"
                for h, a, m_ar, st in rows:
                    icon = "✅" if st == "WON" else "❌"
                    msg += f"{icon} {h} 🆚 {a} | {m_ar}\n"

                base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
                requests.post(base + TG_TOKEN + "/sendMessage", json={"chat_id": TG_CHAT_ID, "text": msg}, timeout=15)

                try:
                    self.card_gen.create_and_send_card({
                        "league": f"DAILY AUDIT | {day_str}",
                        "kickoff": f"WIN RATE {rate}%",
                        "home": f"WON: {won} PICKS",
                        "away": f"LOST: {lost} PICKS",
                        "top_market": {
                            "linebet_name": f"Daily Accuracy: {rate}% ({won}/{total})",
                            "posterior_prob": rate,
                            "alpha_score": round(rate / 30.0, 2),
                            "min_odds": 1.50,
                            "cotesport_name": "END OF DAY SUMMARY"
                        }
                    }, f"🫡 خلاصة اليوم ({day_str}): اقتنصنا {won} من أصل {total} بنسبة نجاح {rate}%!")
                except Exception:
                    pass

                conn.execute("INSERT INTO daily_reports VALUES (?)", (day_str,))
                conn.commit()
        conn.close()
