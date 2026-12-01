import math
import numpy as np

class QuantumEdgeEngine:
    def __init__(self, kelly_fraction=0.25):
        self.kelly_fraction = kelly_fraction

    def calculate_overround(self, outcome_prices):
        """
        يحسب هامش الربح الخفي للشركة (Vig / Overround).
        إذا تجاوز 6.5% فالسوق مسعّر بهامش مجحف ويُستبعد لحماية القيمة.
        """
        if not outcome_prices or len(outcome_prices) < 2:
            return 4.5
        valid = [float(p) for p in outcome_prices if float(p) > 1.0]
        if len(valid) < 2:
            return 4.5
        overround = (sum(1.0 / p for p in valid) - 1.0) * 100.0
        return round(overround, 2)

    def calculate_market_entropy(self, all_bookie_prices):
        """
        يحسب إنتروبيا شانون (Shannon Entropy) لقياس مدى إجماع أو تشتت الشركات العالمية.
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
        التحديث البايزي (Bayesian Inference) مع إزالة هامش ربح الشركة.
        """
        if not sharp_bookie_price or sharp_bookie_price <= 1.0:
            return round(model_prob, 2)

        market_prob = (1.0 / sharp_bookie_price) * 100.0
        clean_market_prob = min(95.0, market_prob * 0.965)

        posterior = (model_prob * weight_model) + (clean_market_prob * (1.0 - weight_model))
        return round(posterior, 2)

    def compute_alpha_score(self, posterior_prob, offered_odds, entropy, spread, overround=4.5):
        """
        يحسب درجة التفوق الكمي (Alpha Score) مع تطبيق فلتر Overround (<= 6.5%).
        """
        if not offered_odds or offered_odds < 1.50 or overround > 6.5:
            return 0.0

        p = posterior_prob / 100.0
        q = 1.0 - p
        b = offered_odds - 1.0

        kelly_edge = ((b * p) - q) / b
        if kelly_edge <= 0:
            return 0.0

        stability_bonus = 1.0 + (spread * 0.5) - (entropy * 0.15)
        alpha_score = round(kelly_edge * self.kelly_fraction * stability_bonus * 100, 2)
        return max(0.0, alpha_score)
    def compute_shannon_entropy(self, p_home, p_draw, p_away):
        probs = [max(0.01, float(p)) for p in (p_home, p_draw, p_away)]
        total = sum(probs)
        norm_p = [p / total for p in probs]
        entropy = -sum(p * math.log2(p) for p in norm_p)
        return round(entropy, 3)

    def compute_kl_divergence(self, model_prob_pct, market_odds):
        if not market_odds or market_odds <= 1.01:
            return 0.05
        p = max(0.01, min(0.99, float(model_prob_pct) / 100.0))
        q = max(0.01, min(0.99, 1.0 / float(market_odds)))
        kl = (p * math.log(p / q)) + ((1.0 - p) * math.log((1.0 - p) / (1.0 - q)))
        return round(max(0.0, kl), 4)


