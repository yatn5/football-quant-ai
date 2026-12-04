import os
import re
import sqlite3
import requests
from datetime import datetime, timedelta, timezone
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
        import base64
        self.espn_base = base64.b64decode("aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg==").decode()
        self.sm_base = base64.b64decode("aHR0cHM6Ly9hcGkuc3BvcnRtb25rcy5jb20vdjMvZm9vdGJhbGwvZml4dHVyZXM=").decode()
        self.tg_base = base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3JnL2JvdA==").decode() + TG_TOKEN
        self.espn_leagues = [
            "all", "uefa.champions", "uefa.europa", "uefa.europa.conf",
            "eng.1", "eng.2", "eng.3", "eng.4", "eng.trophy", "eng.fa",
            "esp.1", "esp.2", "esp.copa_del_rey", "ita.1", "ita.coppa_italia",
            "ger.1", "fra.1", "ned.1", "ned.cup", "por.1", "bel.1", "tur.1",
            "mex.1", "bra.1", "arg.1", "usa.1", "ksa.1", "mar.1",
            "egy.1", "sco.1", "gre.1", "den.1", "sui.1", "aut.1"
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
                status TEXT DEFAULT 'PENDING',
                home_logo TEXT DEFAULT '',
                away_logo TEXT DEFAULT ''
            )
        """)
        # إضافة أعمدة الشعارات تلقائياً إذا كان الجدول قديماً
        for col in ("home_logo", "away_logo"):
            try:
                conn.execute(f"ALTER TABLE audit_log ADD COLUMN {col} TEXT DEFAULT ''")
            except Exception:
                pass
        conn.execute("CREATE TABLE IF NOT EXISTS daily_reports (day_str TEXT PRIMARY KEY)")
        conn.commit()
        conn.close()

    def log_pick(self, rec_id, home, away, league, market_ar, market_en, home_logo="", away_logo=""):
        day_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        clean_lg = "Brazil Série A" if "brazil" in str(league).lower() else str(league)
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            """INSERT OR IGNORE INTO audit_log
               (rec_id, day_str, home, away, league, market_ar, market_en, status, home_logo, away_logo)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)""",
            (str(rec_id), day_str, home, away, clean_lg, market_ar, market_en, str(home_logo or ""), str(away_logo or ""))
        )
        conn.commit()
        conn.close()

    def _fetch_espn_finished_matches(self):
        finished_by_id = {}
        finished_by_name = []
        headers = {"User-Agent": "Mozilla/5.0"}
        now_utc = datetime.now(timezone.utc)
        dates_to_check = [(now_utc - timedelta(days=d)).strftime("%Y%m%d") for d in range(0, 4)]

        for lg in self.espn_leagues:
            for dt_str in dates_to_check:
                try:
                    url = f"{self.espn_base}/{lg}/scoreboard?dates={dt_str}"
                    r = requests.get(url, headers=headers, timeout=8)
                    if r.status_code != 200:
                        continue
                    data = r.json()
                    for ev in data.get("events") or []:
                        state = ev.get("status", {}).get("type", {}).get("state", "")
                        if state != "post":
                            continue

                        ev_id = str(ev.get("id", ""))
                        comp = next(iter(ev.get("competitions") or []), {})
                        competitors = comp.get("competitors") or []
                        home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                        away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                        if not home or not away:
                            continue

                        h_name = home.get("team", {}).get("displayName", "").lower()
                        a_name = away.get("team", {}).get("displayName", "").lower()
                        ft_goals = int(home.get("score") or 0) + int(away.get("score") or 0)

                        corners, cards = 0.0, 0.0
                        if ev_id:
                            try:
                                sum_url = f"{self.espn_base}/{lg}/summary?event={ev_id}"
                                sr = requests.get(sum_url, headers=headers, timeout=6)
                                if sr.status_code == 200:
                                    for team_box in (sr.json().get("boxscore", {}).get("teams") or []):
                                        for st in (team_box.get("statistics") or []):
                                            nm = str(st.get("name") or "").lower()
                                            val = float(st.get("displayValue") or 0)
                                            if "corner" in nm:
                                                corners += val
                                            elif "yellow" in nm or "red" in nm:
                                                cards += val
                            except Exception:
                                pass

                        res_obj = {
                            "goals": ft_goals, "sh_goals": ft_goals,
                            "corners": corners, "cards": cards,
                            "home": h_name, "away": a_name
                        }
                        if ev_id:
                            finished_by_id[f"espn_{ev_id}"] = res_obj
                            finished_by_id[f"LIVE_{ev_id}"] = res_obj
                            finished_by_id[ev_id] = res_obj
                        finished_by_name.append(res_obj)
                except Exception:
                    continue
        return finished_by_id, finished_by_name
    def _extract_numeric_id(self, raw_id):
        m = re.search(r'(\d{5,})', str(raw_id))
        return m.group(1) if m else None

    def _check_fixture_sm(self, fixture_id):
        clean_id = self._extract_numeric_id(fixture_id)
        if not SM_KEY or not clean_id:
            return None
        try:
            url = f"{self.sm_base}/{clean_id}?api_token={SM_KEY}&include=scores;statistics.type"
            r = requests.get(url, timeout=10)
            if r.status_code != 200:
                return None
            data = r.json().get("data") or {}
            if data.get("state_id") not in (5, 7, 8):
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
        is_under = "under" in m

        if "corner" in m:
            if res["corners"] <= 0:
                return "VOID"
            return ("WON" if res["corners"] < line else "LOST") if is_under else ("WON" if res["corners"] > line else "LOST")
        if "card" in m:
            if res["cards"] <= 0:
                return "VOID"
            return ("WON" if res["cards"] < line else "LOST") if is_under else ("WON" if res["cards"] > line else "LOST")
        if "2nd half" in m:
            return "WON" if res["sh_goals"] > line else "LOST"
        if "under" in m:
            return "WON" if res["goals"] < line else "LOST"
        if "over" in m or "goal" in m:
            return "WON" if res["goals"] > line else "LOST"
        return "VOID"

    def _match_from_espn(self, rec_id, home, away, by_id, by_name):
        clean_id = self._extract_numeric_id(rec_id)
        if str(rec_id) in by_id:
            return by_id[str(rec_id)]
        if clean_id and clean_id in by_id:
            return by_id[clean_id]
        h_clean = (home or "").lower().strip()
        a_clean = (away or "").lower().strip()
        if not h_clean or not a_clean:
            return None
        for item in by_name:
            if (h_clean[:5] in item["home"] or item["home"][:5] in h_clean) and (a_clean[:5] in item["away"] or item["away"][:5] in a_clean):
                return item
        return None

    def run_audit_and_report(self):
        conn = sqlite3.connect("sent_matches.db")
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yesterday_str = (datetime.now(timezone.utc) - timedelta(days=4)).strftime("%Y-%m-%d")

        espn_by_id, espn_by_name = self._fetch_espn_finished_matches()
        pending = conn.execute(
            "SELECT rec_id, day_str, home, away, market_en FROM audit_log WHERE status IN ('PENDING', 'VOID') AND day_str >= ?",
            (yesterday_str,)
        ).fetchall()

        for rec_id, day_str, home, away, mkt_en in pending:
            res = self._match_from_espn(rec_id, home, away, espn_by_id, espn_by_name)
            if not res:
                res = self._check_fixture_sm(rec_id)
            if res:
                outcome = self._evaluate(mkt_en, res)
                conn.execute("UPDATE audit_log SET status = ? WHERE rec_id = ?", (outcome, rec_id))
            elif day_str < (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d"):
                conn.execute("UPDATE audit_log SET status = 'VOID' WHERE rec_id = ?", (rec_id,))

        try:
            hist_pending = conn.execute("SELECT id, home, away, market_en, match_date FROM historical_picks WHERE outcome IN ('PENDING', 'VOID')").fetchall()
            for hid, home, away, mkt_en, m_date in hist_pending:
                res = self._match_from_espn(hid, home, away, espn_by_id, espn_by_name)
                if not res:
                    res = self._check_fixture_sm(hid)
                if res:
                    outcome = self._evaluate(mkt_en, res)
                    conn.execute("UPDATE historical_picks SET outcome = ? WHERE id = ?", (outcome, hid))
                elif m_date and str(m_date)[:10] < (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d"):
                    conn.execute("UPDATE historical_picks SET outcome = 'VOID' WHERE id = ?", (hid,))
        except Exception as e:
            print("Historical sync note:", e)

        conn.commit()

        days = conn.execute("SELECT DISTINCT day_str FROM audit_log").fetchall()
        for (day_str,) in days:
            if day_str >= today_str:
                continue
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
                requests.post(f"{self.tg_base}/sendMessage", json={"chat_id": TG_CHAT_ID, "text": msg}, timeout=15)
                conn.execute("INSERT INTO daily_reports VALUES (?)", (day_str,))
                conn.commit()
        conn.close()
