import json
import math
import os

class AdvancedQuantMarketEngine:
    def __init__(self):
        self.learned = self._load_learned_weights()

    def _load_learned_weights(self):
        if os.path.exists("ai_learned_weights.json"):
            try:
                with open("ai_learned_weights.json", "r", encoding="utf-8") as f:
                    return json.load(f).get("categories", {})
            except Exception:
                return {}
        return {}

    def _poisson_over_prob(self, lam, line):
        k_max = int(math.floor(line))
        cdf = 0.0
        for k in range(k_max + 1):
            cdf += (math.exp(-lam) * (lam ** k)) / math.factorial(k)
        return max(0.01, min(0.95, 1.0 - cdf))

    def _evaluate_over_lines(self, lam, lines, cat_key, label_prefix, linebet_tpl, cotesport_tpl, min_prob=0.63):
        mult = (self.learned.get(cat_key) or {}).get("multiplier", 1.0)
        adj_lam = lam * mult
        candidates = []
        for ln in lines:
            p = self._poisson_over_prob(adj_lam, ln)
            if p < min_prob:
                continue
            fair_odds = round((1.0 / p) * 1.04, 2)
            if fair_odds >= 1.50:
                alpha = round((p * fair_odds - 1.0) * 18.0 + (p - 0.5) * 8.0, 2)
                candidates.append({
                    "category": cat_key,
                    "market_ar": label_prefix.format(ln=ln),
                    "linebet_name": linebet_tpl.format(ln=ln),
                    "cotesport_name": cotesport_tpl.format(ln=ln),
                    "posterior_prob": round(p * 100, 1),
                    "min_odds": fair_odds,
                    "alpha_score": alpha
                })
        return candidates

    def analyze_fixture_markets(self, home_xg, away_xg, exp_corners, exp_cards, is_derby=False):
        all_picks = []

        # 1. نمط عدم التوازن الهجومي والدفاع المفتوح (Asymmetric xG Boost)
        asym_boost = 1.08 if (max(home_xg, away_xg) >= 1.75 and min(home_xg, away_xg) >= 1.15) else 1.0
        exp_goals = round((home_xg + away_xg) * asym_boost, 2)

        # 2. أهداف المباراة الكاملة
        all_picks.extend(self._evaluate_over_lines(
            exp_goals, [2.5, 3.5], "GOALS_FT",
            "⚽ المباراة: أكثر من {ln} هدف",
            "Total Over {ln}", "Plus de {ln} Buts", min_prob=0.61
        ))

        # 3. نمط انهيار الشوط الثاني (57% من الأهداف المتوقعة تتركز في الشوط الثاني)
        exp_2h_goals = round(exp_goals * 0.57, 2)
        all_picks.extend(self._evaluate_over_lines(
            exp_2h_goals, [1.5], "GOALS_2H",
            "🔥 الشوط الثاني: أكثر من {ln} هدف",
            "2nd Half - Total Over {ln}", "2ème Mi-temps +{ln} Buts", min_prob=0.61
        ))

        # 4. الركنيات (بعد المعايرة الدقيقة × 0.90)
        adj_corners = round(exp_corners * 0.90, 2)
        if adj_corners >= 8.6:
            all_picks.extend(self._evaluate_over_lines(
                adj_corners, [8.5, 9.5, 10.5], "CORNERS",
                "🚩 الركنيات: أكثر من {ln} ركنية",
                "Corners - Total Over {ln}", "Total Corners +{ln}", min_prob=0.64
            ))

        # 5. نمط تشديد البطاقات (Strictness Filter: يُمنع إلا باحتمال >= 71.5% أو ديربي)
        card_min_prob = 0.68 if is_derby else 0.715
        all_picks.extend(self._evaluate_over_lines(
            exp_cards, [3.5, 4.5], "CARDS",
            "🟨 البطاقات: أكثر من {ln} بطاقة",
            "Yellow Cards - Total Over {ln}", "Total Cartons +{ln}", min_prob=card_min_prob
        ))

        all_picks.sort(key=lambda x: x["alpha_score"], reverse=True)
        return all_picks[:4]
