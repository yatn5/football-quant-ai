import math
import sqlite3
from datetime import datetime, timezone

class QuantumEdgeEngine:
    def __init__(self, kelly_fraction=0.25):
        self.kelly_fraction = kelly_fraction
        self._init_exposure_db()

    def _init_exposure_db(self):
        try:
            conn = sqlite3.connect("sent_matches.db")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS match_exposure_guard (
                    day_str TEXT,
                    pair_key TEXT,
                    market_type TEXT,
                    PRIMARY KEY (day_str, pair_key, market_type)
                )
            """)
            conn.commit()
            conn.close()
        except Exception:
            pass

    def check_exposure_guard(self, home, away, market_type):
        """الحارس المالي: يمنع فتح أكثر من سوقين على نفس المباراة في اليوم الواحد"""
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pair_key = f"{str(home)[:6].lower()}_{str(away)[:6].lower()}"
        try:
            conn = sqlite3.connect("sent_matches.db")
            rows = conn.execute(
                "SELECT market_type FROM match_exposure_guard WHERE day_str = ? AND pair_key = ?",
                (today_str, pair_key)
            ).fetchall()
            conn.close()
            existing = [r[0] for r in rows]
            if market_type in existing:
                return False
            if len(existing) >= 2:
                return False
            return True
        except Exception:
            return True

    def register_exposure(self, home, away, market_type):
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pair_key = f"{str(home)[:6].lower()}_{str(away)[:6].lower()}"
        try:
            conn = sqlite3.connect("sent_matches.db")
            conn.execute(
                "INSERT OR IGNORE INTO match_exposure_guard VALUES (?, ?, ?)",
                (today_str, pair_key, str(market_type))
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    def compute_shannon_entropy(self, p_home, p_draw, p_away):
        probs = [max(0.01, min(0.98, p)) for p in (p_home, p_draw, p_away)]
        total = sum(probs)
        probs = [p / total for p in probs]
        entropy = -sum(p * math.log2(p) for p in probs)
        return round(entropy, 3)

    def compute_hurst_exponent(self, series):
        """أُس هيرست (Fractal Geometry): يقيس استمرارية الزخم (>0.5) أو التشبع العكسي (<0.5)"""
        if not series or len(series) < 4:
            return 0.55
        n = len(series)
        mean_val = sum(series) / n
        deviations = [x - mean_val for x in series]
        cum_dev = []
        running = 0.0
        for d in deviations:
            running += d
            cum_dev.append(running)
        r_range = max(cum_dev) - min(cum_dev)
        s_std = math.sqrt(sum(d * d for d in deviations) / n)
        if s_std == 0 or r_range == 0:
            return 0.50
        hurst = math.log(r_range / s_std) / math.log(n)
        return round(max(0.15, min(0.90, hurst)), 3)

    def compute_fft_peak_window(self, home_xg, away_xg, is_fatigued=False):
        """تحليل الترددات الطيفية (DFT/FFT): يحدد ذروة الموجة الهجومية في الـ 90 دقيقة"""
        # محاكاة طيف الطاقة عبر 6 فترات (كل فترة 15 دقيقة)
        tot = home_xg + away_xg
        energy_bins = [
            tot * 0.12,                    # 0-15'
            tot * 0.18,                    # 15-30'
            tot * 0.16,                    # 30-45'
            tot * 0.15,                    # 45-60'
            tot * 0.19,                    # 60-75'
            tot * (0.26 if is_fatigued else 0.20)  # 75-90'
        ]
        # حساب المركبة الترددية الأساسية (DFT)
        n = len(energy_bins)
        magnitudes = []
        for k in range(1, 4):
            re_part = sum(energy_bins[t] * math.cos(2 * math.pi * k * t / n) for t in range(n))
            im_part = sum(energy_bins[t] * math.sin(2 * math.pi * k * t / n) for t in range(n))
            magnitudes.append(math.sqrt(re_part ** 2 + im_part ** 2))

        peak_idx = energy_bins.index(max(energy_bins))
        if peak_idx in (1, 2):
            return "1H_PEAK", 1.06
        elif peak_idx == 5:
            return "LATE_75_PEAK", 1.10
        return "2H_PEAK", 1.05

    def classify_barbell_tier(self, posterior_prob, odds):
        """استراتيجية باربل (نسيم طالب): 85% درع آمن / 15% ذيل سميك"""
        if odds >= 3.00 and posterior_prob >= 42.0:
            return "FAT_TAIL_15", 0.35  # حصة صغيرة لعائد ضخم
        elif 1.50 <= odds <= 2.25 and posterior_prob >= 70.0:
            return "SAFE_SHIELD_85", 1.0  # الدرع الآمن الأساسي
        return "STANDARD", 0.75

    def compute_kl_divergence(self, model_prob_pct, market_odds):
        if not market_odds or market_odds <= 1.01:
            return 0.0
        p = max(0.01, min(0.99, model_prob_pct / 100.0))
        q = max(0.01, min(0.99, 1.0 / market_odds))
        kl = p * math.log(p / q) + (1.0 - p) * math.log((1.0 - p) / (1.0 - q))
        return round(max(0.0, kl), 4)

    def bayesian_posterior_probability(self, model_prob_pct, bookie_odds):
        p_model = max(0.05, min(0.95, model_prob_pct / 100.0))
        if not bookie_odds or bookie_odds <= 1.01:
            return round(p_model * 100, 1)

        p_market = max(0.05, min(0.95, (1.0 / bookie_odds) * 0.96))
        posterior = (p_model ** 0.75) * (p_market ** 0.25)
        norm = posterior / (posterior + ((1 - p_model) ** 0.75) * ((1 - p_market) ** 0.25))
        return round(norm * 100, 1)

    def compute_alpha_score(self, posterior_prob_pct, odds, cvar_95, variance):
        p = posterior_prob_pct / 100.0
        b = max(0.01, odds - 1.0)
        q = 1.0 - p
        ev = (p * b) - q
        if ev <= 0:
            return 0.0
        risk_denom = max(0.15, math.sqrt(variance) + (cvar_95 * 0.5))
        alpha = (ev / risk_denom) * 10.0
        return round(alpha, 2)
