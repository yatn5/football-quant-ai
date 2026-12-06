import os
import re
import sqlite3
from datetime import datetime, timezone
from visual_card_generator import QuantVisualCardGenerator

def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")

class ExoticNicheMarketSniper:
    def __init__(self):
        self.card_gen = QuantVisualCardGenerator(TG_TOKEN, TG_CHAT_ID)
        self.high_var_leagues = ("epl", "la liga", "serie a", "bundesliga", "ligue 1", "champions", "europa", "saudi")

    def evaluate_exotic_opportunity(self, fixture, exp_goals, adj_cards, ref_mult, is_fatigued, weather_info):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        rec_id = f"EXOTIC_{fixture['raw_id']}"

        conn = sqlite3.connect("sent_matches.db")
        count_row = conn.execute(
            "SELECT COUNT(*) FROM daily_sent_registry WHERE day_str = ? AND source_type = 'EXOTIC'",
            (today_str,)
        ).fetchone()
        count_today = count_row[0] if count_row else 0
        exists = conn.execute("SELECT 1 FROM sent WHERE match_id = ?", (rec_id,)).fetchone()
        conn.close()

        if count_today >= 3 or exists:
            return None

        lg_low = fixture["league"].lower()
        has_var = any(k in lg_low for k in self.high_var_leagues)
        med_boost = weather_info.get("med_boost", 1.0)

        pick = None
         # 1. سوق احتساب ركلة جزاء (ضغط هجومي عالٍ داخل المنطقة أو حكم صارم)
        if (ref_mult >= 1.12 and exp_goals >= 2.75) or (has_var and exp_goals >= 3.15):
            pick = {
                "mkt_ar": "🎯 سوق خاص مهمل: احتساب ركلة جزاء في المباراة (Penalty Awarded - Yes)",
                "mkt_en": "Penalty Awarded in Match - Yes",
                "mkt_cs": "Penalty Accordé - Oui",
                "prob": 49.0,
                "min_odds": 2.35,
                "reason": "ضغط هجومي كثيف داخل منطقة الجزاء مع معدل أهداف مرتفع"
            }
        # 2. سوق دخول الطاقم الطبي (احتكاك بدني عالٍ أو إرهاق + أمطار)
        elif (is_fatigued and adj_cards >= 4.2) or (adj_cards >= 4.6 and med_boost >= 1.10):
            pick = {
                "mkt_ar": "🚑 سوق خاص مهمل: دخول الطاقم الطبي للملعب (أكثر من 1.5 مرة)",
                "mkt_en": "Medical Staff to Enter Pitch - Over 1.5",
                "mkt_cs": "Intervention Médicale +1.5",
                "prob": 71.5,
                "min_odds": 1.80,
                "reason": f"احتكاك بدني مرتفع + {weather_info.get('note', 'ضغط بدني قوي')}"
            }
        # 3. سوق تقنية الفيديو VAR (دوري معتمد للـ VAR + مباراة سريعة أو حكم صارم)
        elif has_var and ((ref_mult >= 1.08 and exp_goals >= 2.65) or exp_goals >= 2.95):
            pick = {
                "mkt_ar": "📺 سوق خاص مهمل: اللجوء لتقنية الفيديو (VAR Review - Yes)",
                "mkt_en": "VAR Review in Match - Yes",
                "mkt_cs": "Intervention VAR - Oui",
                "prob": 68.5,
                "min_odds": 1.85,
                "reason": "مباراة عالية السرعة وكثيفة الهجمات في دوري معتمد للـ VAR"
            }


        if not pick:
            return None

        pair_key = f"{fixture['home_name'][:6].lower()}_{fixture['away_name'][:6].lower()}"
        conn = sqlite3.connect("sent_matches.db")
        conn.execute("INSERT OR IGNORE INTO sent VALUES (?, ?)", (rec_id, datetime.now().isoformat()))
        conn.execute("INSERT OR IGNORE INTO daily_sent_registry VALUES (?, ?, 'EXOTIC')", (today_str, pair_key))
        conn.commit()
        conn.close()

        caption = (
            f"💎 صائد الأسواق الخاصة المهملة (قيمة مخفية)\n"
            f"🏆 {fixture['league']} | ⏰ {fixture['kickoff']}\n"
            f"⚽ {fixture['home_name']} 🆚 {fixture['away_name']}\n"
            f"🎯 {pick['mkt_ar']}\n"
            f"📊 الثقة الهندسية: {pick['prob']}% | أودز مطلوب: >= {pick['min_odds']}\n"
            f"🧠 السبب: {pick['reason']}\n"
            f"🎰 Linebet: {pick['mkt_en']}"
        )
        self.card_gen.create_and_send_card({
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
                "cotesport_name": pick["mkt_cs"]
            }
        }, caption)
        DailyQuantAuditor().log_pick(
    rec_id, fixture["home_name"], fixture["away_name"], fixture["league"],
    pick["mkt_ar"], pick["mkt_en"], fixture.get("home_logo", ""), fixture.get("away_logo", "")
)
        return {"rec_id": rec_id, "pick": pick}
