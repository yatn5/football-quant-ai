import math
import json
import os


class ElitePhysicsAndStealthEngine:
    def __init__(self, bankroll_mad=1000.0):
        self.bankroll_mad = float(bankroll_mad)
        self.drawdown_shield = self._load_drawdown_shield()

    def _load_drawdown_shield(self):
        if os.path.exists("ai_learned_weights.json"):
            try:
                with open("ai_learned_weights.json", "r", encoding="utf-8") as f:
                    return float(json.load(f).get("drawdown_shield", 1.0))
            except Exception:
                return 1.0
        return 1.0

    def calculate_fatigue_and_markov_boost(self, home_rest_hours, away_rest_hours):
        """
        معادلة الإجهاد البدني وسلاسل ماركوف:
        تحسب تأثير قلة الراحة (< 75 ساعة) على ارتفاع البطاقات والأخطاء التكتيكية.
        """
        h_rest = max(24.0, float(home_rest_hours or 96.0))
        a_rest = max(24.0, float(away_rest_hours or 96.0))
        min_rest = min(h_rest, a_rest)

        cards_boost = 1.0
        late_goals_boost = 1.0
        notes = []

        if h_rest < 75.0:
            cards_boost += 0.08
            late_goals_boost += 0.06
            notes.append(f"إرهاق المضيف ({int(h_rest)}س)")

        if a_rest < 75.0:
            cards_boost += 0.09
            late_goals_boost += 0.07
            notes.append(f"إرهاق الضيف ({int(a_rest)}س)")

        if abs(h_rest - a_rest) >= 48.0:
            notes.append("فارق راحة بدني حاد")

        physics_note = (
            " | ".join(notes)
            if notes
            else f"جاهزية بدنية متوازنة ({int(min_rest)}س راحة)"
        )
        return {
            "cards_boost": round(min(1.25, cards_boost), 3),
            "late_goals_boost": round(min(1.20, late_goals_boost), 3),
            "physics_note": physics_note,
        }

    def calculate_stealth_mad_stake(self, posterior_prob, min_odds, is_sniper=False):
        """
        حساب الحصة المالية بالدرهم المغربي (MAD) وفق معيار كيلي الجزئي (Quarter Kelly)
        مع درع الحماية ضد التراجع.
        """
        p = max(0.05, min(0.95, float(posterior_prob) / 100.0))
        odds = max(1.15, float(min_odds))
        b = odds - 1.0
        q = 1.0 - p

        kelly_f = ((p * b) - q) / b
        if kelly_f <= 0:
            return 25.0, "حد أدنى آمن"

        frac = 0.15 if is_sniper else 0.25
        raw_stake = self.bankroll_mad * kelly_f * frac * self.drawdown_shield

        # تقريب الحصة لأقرب 5 دراهم للتمويه الطبيعي بين 25 و 120 درهم
        capped_stake = max(25.0, min(120.0, raw_stake))
        stealth_mad = float(round(capped_stake / 5.0) * 5)

        return stealth_mad, f"حصة كيلي الآمنة ({stealth_mad} MAD)"
