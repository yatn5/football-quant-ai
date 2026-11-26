import numpy as np
from datetime import datetime, timezone

class ElitePhysicsAndStealthEngine:
    def __init__(self, bankroll_mad=1000.0):
        self.bankroll_mad = bankroll_mad

    def calculate_fatigue_and_markov_boost(self, hours_since_last_match, late_goals_ratio=0.60):
        """
        معادلة الاضمحلال البدني (الفيزياء الإحصائية) + سلاسل ماركوف:
        تحسب معامل تضخم الأهداف والبطاقات في الشوط الثاني عند الإرهاق
        """
        fatigue_multiplier_2h = 1.0
        fatigue_multiplier_cards = 1.0
        notes = []

        if hours_since_last_match <= 72:
            fatigue_multiplier_2h += 0.15
            fatigue_multiplier_cards += 0.14
            notes.append("⚠️ إرهاق بدني حاد (لعب قبل < 72 ساعة)")
        elif hours_since_last_match <= 96:
            fatigue_multiplier_2h += 0.07
            fatigue_multiplier_cards += 0.06
            notes.append("⚡ إجهاد متوسط (جدول مزدحم)")

        if late_goals_ratio >= 0.65:
            fatigue_multiplier_2h += 0.08
            notes.append("📉 نمط ماركوف: انهيار دفاعي متكرر في الشوط الثاني")

        return {
            "2h_boost": round(fatigue_multiplier_2h, 2),
            "cards_boost": round(fatigue_multiplier_cards, 2),
            "physics_note": " | ".join(notes) if notes else "لياقة بدنية مستقرة"
        }

    def humanize_stake_anti_ban(self, raw_mad_amount):
        """
        خوارزمية التمويه البشري (Anti-Detection):
        تحول المبالغ الكسرية الدقيقة إلى أرقام طبيعية (مضاعفات 5 درهم)
        حتى لا تكشف أنظمة حماية الشركات أنك تتداول بخوارزمية كمية
        """
        if raw_mad_amount < 25:
            return 20
        return int(round(raw_mad_amount / 5.0) * 5)

    def calculate_stealth_mad_stake(self, posterior_prob, offered_odds, is_sniper=False):
        """
        يحسب حجم الرهان الأمثل بمعادلة Quarter-Kelly بالدرهم المغربي (MAD)
        مع تطبيق سقف الأمان (5% كحد أقصى) والتمويه البشري.
        """
        if not offered_odds or offered_odds <= 1.05:
            return 20, 2.0

        p = posterior_prob / 100.0
        q = 1.0 - p
        b = offered_odds - 1.0

        full_kelly = ((b * p) - q) / b
        if full_kelly <= 0:
            return 20, 2.0

        # ربع كيلي للفرص العادية، وثُمن كيلي لقناص الأودز المرتفع (3.00+) لحماية رأس المال
        fraction = 0.125 if is_sniper else 0.25
        safe_pct = min(0.05, max(0.015, full_kelly * fraction))
        raw_mad = self.bankroll_mad * safe_pct
        stealth_mad = self.humanize_stake_anti_ban(raw_mad)

        return stealth_mad, round(safe_pct * 100, 1)
