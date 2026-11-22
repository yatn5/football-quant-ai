import numpy as np
from datetime import datetime, timezone

class ElitePhysicsAndStealthEngine:
    def __init__(self):
        pass

    def calculate_fatigue_and_markov_boost(self, hours_since_last_match, late_goals_ratio=0.60):
        """
        معادلة الاضمحلال البدني (الفيزياء الإحصائية) + سلاسل ماركوف:
        تحسب معامل تضخم الأهداف والبطاقات في الشوط الثاني عند الإرهاق
        """
        fatigue_multiplier_2h = 1.0
        fatigue_multiplier_cards = 1.0
        notes = []

        # 1. فحص الإرهاق الزمني (أقل من 72 ساعة أو 96 ساعة)
        if hours_since_last_match <= 72:
            fatigue_multiplier_2h += 0.15   # زيادة 15% في أهداف الشوط الثاني
            fatigue_multiplier_cards += 0.14 # زيادة 14% في البطاقات بسبب تأخر التدخلات
            notes.append("⚠️ إرهاق بدني حاد (لعب قبل < 72 ساعة)")
        elif hours_since_last_match <= 96:
            fatigue_multiplier_2h += 0.07
            fatigue_multiplier_cards += 0.06
            notes.append("⚡ إجهاد متوسط (جدول مزدحم)")

        # 2. معامل ماركوف للانهيار في آخر 30 دقيقة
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
        تحول المبالغ الكسرية الدقيقة (مثل 83.4 درهم) إلى أرقام طبيعية (80 أو 85 درهم)
        حتى لا تكشف أنظمة حماية Linebet أنك تتداول بخوارزمية كمية
        """
        if raw_mad_amount < 25:
            return 20
        # تقريب لأقرب مضاعف للرقم 5 أو 10 ليبدو كرهان بشري طبيعي
        return int(round(raw_mad_amount / 5.0) * 5)
