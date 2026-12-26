import os
import re
import base64
import sqlite3
import requests
from datetime import datetime, timezone
from visual_card_generator import QuantVisualCardGenerator
from daily_auditor import DailyQuantAuditor


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")


class CorrelationAndLineupShockEngine:
    def __init__(self):
        self.espn_base = base64.b64decode(
            "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlcg=="
        ).decode()
        self.logo_cdn = base64.b64decode(
            "aHR0cHM6Ly9hLmVzcG5jZG4uY29tL2kvdGVhbWxvZ29zL3NvY2Nlci81MDA="
        ).decode()
        self.headers = {"User-Agent": "Mozilla/5.0"}
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.leagues = [
            "eng.1",
            "esp.1",
            "ita.1",
            "ger.1",
            "fra.1",
            "uefa.champions",
            "uefa.europa",
            "por.1",
            "ned.1",
            "tur.1",
            "eng.2",
            "esp.2",
            "ita.2",
            "ger.2",
            "fra.2",
            "ksa.1",
        ]

    def _init_db(self):
        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS sent (match_id TEXT PRIMARY KEY, sent_at TEXT)"
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_sent_registry (
                day_str TEXT, match_key TEXT, source_type TEXT, PRIMARY KEY (day_str, match_key)
            )
        """)
        conn.commit()
        conn.close()

    def scan_correlation_and_lineup_shocks(self, odds_comp, lb_scanner):
        """يصطاد التناقض السعري بين الأسواق المترابطة + صدمة التشكيلة الهجومية قبل المباراة بـ 45 دقيقة"""
        self._init_db()
        now_utc = datetime.now(timezone.utc)
        today_str = now_utc.strftime("%Y-%m-%d")

        conn = sqlite3.connect("sent_matches.db")
        used_today = conn.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'SHOCK'",
            (today_str,),
        ).fetchone()[0]
        conn.close()

        if used_today >= 3:
            return

        # 1. فحص التناقض السعري بين البورصة (الأهداف) و Linebet (الركنيات/البطاقات)
        sharp_games = odds_comp._fetch_live_market()
        for g in sharp_games[:30]:
            if used_today >= 3:
                break
            home = g.get("home_team", "")
            away = g.get("away_team", "")
            league = g.get("sport_title", "")
            kickoff = g.get("commence_time", "")[:16].replace("T", " ")

            sharp_over_25 = None
            for bk in g.get("bookmakers", []):
                if bk.get("key") in ("pinnacle", "betfair_ex_eu"):
                    for m in bk.get("markets", []):
                        if m.get("key") == "totals":
                            for out in m.get("outcomes", []):
                                if (
                                    out.get("name") == "Over"
                                    and float(out.get("point") or 0) == 2.5
                                ):
                                    sharp_over_25 = float(out.get("price") or 0)

            # إذا كانت البورصة تتوقع طوفاناً هجومياً (Over 2.5 <= 1.56)
            if sharp_over_25 and 1.15 <= sharp_over_25 <= 1.56:
                lb_data = lb_scanner.get_real_market_odds_for_match(home, away)
                for c_item in lb_data.get("corners", []):
                    if (
                        c_item["side"] == "Over"
                        and c_item["line"] <= 9.5
                        and c_item["odds"] >= 1.72
                    ):
                        rec_id = f"EXOTIC_CORR_{home[:5]}_{away[:5]}"
                        if self._send_shock_alert(
                            rec_id,
                            home,
                            away,
                            league,
                            kickoff,
                            "",
                            "",
                            f"🔗 تناقض أسواق: البورصة تتوقع طوفان أهداف ({sharp_over_25}) و Linebet يرفع ركنيات +{c_item['line']} إلى {c_item['odds']}",
                            f"Corners - Total Over {c_item['line']}",
                            f"Total Corners +{c_item['line']}",
                            72.5,
                            c_item["odds"],
                            today_str,
                        ):
                            used_today += 1
                            break

        # 2. فحص صدمة التشكيلة الهجومية المؤكدة قبل المباراة بـ 45 دقيقة
        for lg in self.leagues:
            if used_today >= 3:
                break
            try:
                url = f"{self.espn_base}/{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                lg_name = next(iter(data.get("leagues") or []), {}).get(
                    "name", lg.upper()
                )

                for ev in data.get("events") or []:
                    if used_today >= 3:
                        break
                    if ev.get("status", {}).get("type", {}).get("state") != "pre":
                        continue
                    date_str = ev.get("date", "")
                    if len(date_str) < 16:
                        continue
                    kickoff_utc = datetime.strptime(
                        date_str[:16], "%Y-%m-%dT%H:%M"
                    ).replace(tzinfo=timezone.utc)
                    mins_left = (kickoff_utc - now_utc).total_seconds() / 60.0
                    if not (5 <= mins_left <= 60):
                        continue

                    ev_id = str(ev.get("id", ""))
                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    h_obj = next(
                        (c for c in competitors if c.get("homeAway") == "home"), {}
                    )
                    a_obj = next(
                        (c for c in competitors if c.get("homeAway") == "away"), {}
                    )
                    home = h_obj.get("team", {}).get("displayName", "")
                    away = a_obj.get("team", {}).get("displayName", "")

                    sr = requests.get(
                        f"{self.espn_base}/{lg}/summary?event={ev_id}",
                        headers=self.headers,
                        timeout=8,
                    )
                    if sr.status_code != 200:
                        continue
                    rosters = sr.json().get("rosters") or []
                    if not rosters:
                        continue

                    attackers_count = 0
                    for tr in rosters:
                        for pl in tr.get("roster") or []:
                            if pl.get("starter"):
                                pos = (pl.get("position") or {}).get("abbreviation", "")
                                if pos in ("F", "FW", "ST", "CF", "LW", "RW"):
                                    attackers_count += 1

                    # إذا نزل الفريقان بـ 5 مهاجمين صريحين أو أكثر في التشكيلة الأساسية
                    if attackers_count >= 5:
                        lb_data = lb_scanner.get_real_market_odds_for_match(home, away)
                        for t_item in lb_data.get("totals", []):
                            if (
                                t_item["side"] == "Over"
                                and t_item["line"] == 2.5
                                and t_item["odds"] >= 1.72
                            ):
                                rec_id = f"EXOTIC_SHOCK_{ev_id}"
                                h_logo = f"{self.logo_cdn}/{h_obj.get('team', {}).get('id', '')}.png"
                                a_logo = f"{self.logo_cdn}/{a_obj.get('team', {}).get('id', '')}.png"
                                if self._send_shock_alert(
                                    rec_id,
                                    home,
                                    away,
                                    lg_name,
                                    f"ينطلق خلال {int(mins_left)}د",
                                    h_logo,
                                    a_logo,
                                    f"⚡ صدمة تشكيلة هجومية ({attackers_count} مهاجمين أساسيين!) وسعر Over 2.5 متأخر عند {t_item['odds']}",
                                    "Total Over 2.5",
                                    "Plus de 2.5 Buts",
                                    71.0,
                                    t_item["odds"],
                                    today_str,
                                ):
                                    used_today += 1
                                    break
                    elif attackers_count <= 2:
                        lb_data = lb_scanner.get_real_market_odds_for_match(home, away)
                        for t_item in lb_data.get("totals", []):
                            if (
                                t_item["side"] == "Under"
                                and t_item["line"] == 2.5
                                and t_item["odds"] >= 1.65
                            ):
                                rec_id = f"EXOTIC_ROTATION_{ev_id}"
                                h_logo = f"{self.logo_cdn}/{h_obj.get('team', {}).get('id', '')}.png"
                                a_logo = f"{self.logo_cdn}/{a_obj.get('team', {}).get('id', '')}.png"
                                if self._send_shock_alert(
                                    rec_id,
                                    home,
                                    away,
                                    lg_name,
                                    f"ينطلق خلال {int(mins_left)}د",
                                    h_logo,
                                    a_logo,
                                    f"⚠️ صدمة تدوير دفاعي ({attackers_count} مهاجمين فقط!) | منجم 0-0 / 1-0",
                                    "Total Under 2.5",
                                    "Moins de 2.5 Buts",
                                    72.0,
                                    t_item["odds"],
                                    today_str,
                                ):
                                    used_today += 1
                                    break

            except Exception:
                continue

    def _send_shock_alert(
        self,
        rec_id,
        home,
        away,
        league,
        kickoff,
        h_logo,
        a_logo,
        mkt_ar,
        mkt_en,
        mkt_cs,
        prob,
        odds,
        today_str,
    ):
        conn = sqlite3.connect("sent_matches.db")
        if conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (rec_id,)).fetchone():
            conn.close()
            return False
        pair_key = f"{home[:6].lower()}_{away[:6].lower()}_shock"
        conn.execute(
            "INSERT OR IGNORE INTO sent VALUES (?, ?)",
            (rec_id, datetime.now().isoformat()),
        )
        conn.execute(
            "INSERT OR IGNORE INTO daily_sent_registry VALUES (?, ?, 'SHOCK')",
            (today_str, pair_key),
        )
        conn.commit()
        conn.close()

        caption = (
            f"⚡ إنذار صدمة التشكيلة والتناقض السعري (+EV)\n"
            f"🏆 {league} | ⏰ {kickoff}\n"
            f"⚽ {home} 🆚 {away}\n"
            f"🎯 {mkt_ar}\n"
            f"📊 الثقة الهندسية: {prob}% | 💰 السعر المتاح: {odds}\n"
            f"🎰 Linebet: {mkt_en} | 🇲🇦 Côté Sport: {mkt_cs}"
        )
        self.card_gen.create_and_send_card(
            {
                "league": f"CORRELATION SHOCK | {league}",
                "kickoff": kickoff,
                "home": home,
                "away": away,
                "home_logo": h_logo,
                "away_logo": a_logo,
                "top_market": {
                    "linebet_name": mkt_en,
                    "posterior_prob": prob,
                    "alpha_score": 1.80,
                    "min_odds": odds,
                    "cotesport_name": mkt_cs,
                },
            },
            caption,
        )
        DailyQuantAuditor().log_pick(
            rec_id, home, away, league, mkt_ar, mkt_en, h_logo, a_logo
        )
        return True
