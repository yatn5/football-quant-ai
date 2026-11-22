import numpy as np

class QuantumEdgeEngine:
    def __init__(self, kelly_fraction=0.25):
        self.kelly_fraction = kelly_fraction

    def calculate_market_entropy(self, all_bookie_prices):
        """
        يحسب إنتروبيا شانون (Shannon Entropy) لقياس مدى إجماع أو تشتت الشركات العالمية.
        انخفاض الإنتروبيا مع وجود سعر مرتفع في شركة واحدة = خطأ تسعير مؤكد.
        """
        if not all_bookie_prices or len(all_bookie_prices) < 2:
            return 0.5, 0.0

        prices = np.array(all_bookie_prices, dtype=float)
        implied_probs = 1.0 / prices
        norm_probs = implied_probs / np.sum(implied_probs)

        entropy = -np.sum(norm_probs * np.log2(norm_probs + 1e-12))
        max_entropy = np.log2(len(prices))
        normalized_entropy = round(entropy / max_entropy, 3) if max_entropy > 0 else 0.5

        price_spread = round(float(np.max(prices) - np.median(prices)), 3)
        return normalized_entropy, price_spread

    def bayesian_posterior_probability(self, model_prob, sharp_bookie_price, weight_model=0.60):
        """
        التحديث البايزي (Bayesian Inference):
        يدمج توقع نموذجك الرياضي مع الاحتمال الضمني للسوق المرجعي (Pinnacle)
        لإنتاج احتمال حقيقي منقّح يتفوق على التقدير الفردي.
        """
        if not sharp_bookie_price or sharp_bookie_price <= 1.0:
            return round(model_prob, 2)

        market_prob = (1.0 / sharp_bookie_price) * 100.0
        # إزالة هامش ربح الشركة التقريبي (Vig Removal)
        clean_market_prob = min(95.0, market_prob * 0.965)

        posterior = (model_prob * weight_model) + (clean_market_prob * (1.0 - weight_model))
        return round(posterior, 2)

    def compute_alpha_score(self, posterior_prob, offered_odds, entropy, spread):
        """
        يحسب درجة التفوق الكمي (Alpha Score) لترتيب الفرص حسب القيمة الحقيقية
        وليس مجرد الاحتمال الظاهري.
        """
        if not offered_odds or offered_odds < 1.50:
            return 0.0

        p = posterior_prob / 100.0
        q = 1.0 - p
        b = offered_odds - 1.0

        # معادلة كيلي الحدية (Edge / Odds)
        kelly_edge = ((b * p) - q) / b
        if kelly_edge <= 0:
            return 0.0

        # مكافأة الفرص التي تجمع بين إجماع السوق (إنتروبيا مستقرة) وفجوة سعرية واضحة
        stability_bonus = 1.0 + (spread * 0.5) - (entropy * 0.15)
        alpha_score = round(kelly_edge * self.kelly_fraction * stability_bonus * 100, 2)
        return max(0.0, alpha_score)
