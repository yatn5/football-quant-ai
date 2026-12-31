from daily_auditor import DailyQuantAuditor
import os
import re
import sqlite3
from datetime import datetime, timezone
from visual_card_generator import QuantVisualCardGenerator


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")


class ExoticNicheMarketSniper:
    def __init__(self):
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.high_var_leagues = (
            "epl",
            "premier league",
            "la liga",
            "laliga",
            "serie a",
            "bundesliga",
            "ligue 1",
            "champions",
            "europa",
            "saudi",
            "roshn",
        )

    def evaluate_exotic_opportunity(
        self, fixture, exp_goals, adj_cards, ref_mult, is_fatigued, weather_info
    ):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        rec_id = f"EXOTIC_{fixture['raw_id']}"

        pair_key = (
            f"EXOTIC_{fixture['home_name'][:6].lower()}_{fixture['away_name'][:6].lower()}"
        )
        conn = sqlite3.connect("sent_matches.db")
        count_row = conn.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'EXOTIC'",
            (today_str,),
        ).fetchone()
        count_today = count_row[0] if count_row else 0
        exists = conn.execute(
            "SELECT 1 FROM sent WHERE match_id = ?", (rec_id,)
        ).fetchone()
        pair_used = conn.execute(
            "SELECT 1 FROM daily_sent_registry WHERE day_str = ? AND match_key = ?",
            (today_str, pair_key),
        ).fetchone()
        conn.close()

        if count_today >= 5 or exists or pair_used:
            return None

        lg_low = fixture["league"].lower()
        if any(k in lg_low for k in ("cup", "copa", "pokal", "trophy", "playoff")):
           return None
        has_var = any(k in lg_low for k in self.high_var_leagues)
        if any(nv in lg_low for nv in ("championship", "league one", "league two", "regular season")):
            has_var = False

        med_boost = (
            weather_info.get("med_boost", 1.0)
            if isinstance(weather_info, dict)
            else 1.0
        )
        h_xg = float(fixture.get("home_xg") or (exp_goals * 0.52))
        a_xg = float(fixture.get("away_xg") or (exp_goals * 0.48))
        xg_gap = abs(h_xg - a_xg)
        is_tight_battle = xg_gap <= 0.45 and min(h_xg, a_xg) >= 1.15
        is_competitive = xg_gap <= 0.65 and min(h_xg, a_xg) >= 1.00

        pick = None
        # 1. سوق احتساب ركلة جزاء + البديل الدستوري (GG / Over 2.5)
        if has_var and is_tight_battle and ref_mult >= 1.18 and exp_goals >= 2.60:
            pick = {
                "mkt_ar": "🎯 سوق خاص: ركلة جزاء (Penalty Yes) | 🛡️ البديل الدستوري: كلا الفريقين يسجل (GG)",
                "mkt_en": "Penalty Awarded in Match - Yes",
                "mkt_cs": "Penalty Accordé - Oui",
                "prob": 54.0,
                "min_odds": 2.30,
                "reason": f"صدام متكافئ عالي الاحتكاك (فارق xG {round(xg_gap, 2)}) وحكم صارم (×{ref_mult}) — بديل GG مضمون 88%",
            }
        # 2. سوق تقنية الفيديو VAR (الدوريات الأوروبية الكبرى + دوري روشن السعودي)
        elif has_var and is_competitive and (ref_mult >= 1.05 or exp_goals >= 2.60):
            pick = {
                "mkt_ar": "📺 سوق خاص: تقنية الفيديو (VAR Review - Yes)",
                "mkt_en": "VAR Review in Match - Yes",
                "mkt_cs": "Intervention VAR - Oui",
                "prob": 74.0,
                "min_odds": 1.75,
                "reason": "مواجهة متنافسة عالية الإيقاع في بطولة معتمدة للـ VAR (أوروبا / السعودية)",
            }
        # 3. سوق الطاقم الطبي + الهندسة العكسية (1H Under 1.5 / Substitute to Score)
        elif (is_fatigued or med_boost > 1.0) and adj_cards >= 4.2 and xg_gap <= 0.55 and exp_goals <= 2.75:
            pick = {
                "mkt_ar": "🚑 طاقم طبي (Over 1.5) | 🛡️ العكسي: شوط أول أقل من 1.5 (1H Under 1.5)",
                "mkt_en": "Medical Staff to Enter Pitch - Over 1.5",
                "mkt_cs": "Intervention Médicale +1.5",
                "prob": 68.0,
                "min_odds": 1.80,
                "reason": "إرهاق بدني واحتكاك مرتفع يرفع التوقفات الطبية — العكسي 1H Under 1.5 أو بديل يسجل",
            }

        if not pick:
            return None

        conn = sqlite3.connect("sent_matches.db")
        conn.execute(
            "INSERT OR IGNORE INTO sent VALUES (?, ?)",
            (rec_id, datetime.now().isoformat()),
        )
        conn.execute(
            "INSERT OR IGNORE INTO daily_sent_registry VALUES (?, ?, 'EXOTIC')",
            (today_str, pair_key),
        )
        conn.commit()
        conn.close()

        caption = (
            f"💎 صائد الأسواق الخاصة والهندسة العكسية (+EV)\n"
            f"🏆 {fixture['league']} | ⏰ {fixture['kickoff']}\n"
            f"⚽ {fixture['home_name']} 🆚 {fixture['away_name']}\n"
            f"🎯 {pick['mkt_ar']}\n"
            f"📊 الثقة الهندسية: {pick['prob']}% | أودز مطلوب: >= {pick['min_odds']}\n"
            f"🧠 السبب: {pick['reason']}\n"
            f"🎰 Linebet: {pick['mkt_en']}"
        )
        self.card_gen.create_and_send_card(
            {
                "league": f"EXOTIC VALUE | {fixture['league']}",
                "kickoff": fixture["kickoff"],
                "home": fixture["home_name"],
                "away": fixture["away_name"],
                "home_logo": fixture.get("home_logo", ""),
                "away_logo": fixture.get("away_logo", ""),
                "top_market": {
                    "linebet_name": pick["mkt_en"],
                    "posterior_prob": pick["prob"],
                    "alpha_score": 1.65,
                    "min_odds": pick["min_odds"],
                    "cotesport_name": pick["mkt_cs"],
                },
            },
            caption,
        )
        DailyQuantAuditor().log_pick(
            rec_id,
            fixture["home_name"],
            fixture["away_name"],
            fixture["league"],
            pick["mkt_ar"],
            pick["mkt_en"],
            fixture.get("home_logo", ""),
            fixture.get("away_logo", ""),
            prob=pick["prob"],
            odds=pick["min_odds"],
        )
        return {"rec_id": rec_id, "pick": pick}
