import numpy as np
from scipy.stats import poisson

class AdvancedMarketsEngine:
    def __init__(self, safety_margin=1.05, min_target_odds=1.50):
        self.safety_margin = safety_margin
        self.min_target_odds = min_target_odds

    def _evaluate_over_lines(self, expected_val, candidate_lines, market_labels):
        for line, (ar_label, lb_name, cs_name) in zip(candidate_lines, market_labels):
            target_floor = int(np.floor(line))
            prob_over = max(0.001, 1.0 - poisson.cdf(target_floor, expected_val))
            fair_odds = round(1.0 / prob_over, 2)
            min_odds = round(fair_odds * self.safety_margin, 2)

            if min_odds >= self.min_target_odds and (prob_over * 100) >= 50.5:
                return {
                    "market_ar": ar_label,
                    "linebet_name": lb_name,
                    "cotesport_name": cs_name,
                    "prob": round(prob_over * 100, 1),
                    "fair_odds": fair_odds,
                    "min_odds": min_odds
                }
        return None

    def _evaluate_under_lines(self, expected_val, candidate_lines, market_labels):
        for line, (ar_label, lb_name, cs_name) in zip(candidate_lines, market_labels):
            target_floor = int(np.floor(line))
            prob_under = max(0.001, poisson.cdf(target_floor, expected_val))
            fair_odds = round(1.0 / prob_under, 2)
            min_odds = round(fair_odds * self.safety_margin, 2)

            if min_odds >= self.min_target_odds and (prob_under * 100) >= 50.5:
                return {
                    "market_ar": ar_label,
                    "linebet_name": lb_name,
                    "cotesport_name": cs_name,
                    "prob": round(prob_under * 100, 1),
                    "fair_odds": fair_odds,
                    "min_odds": min_odds
                }
        return None

    def analyze_all_markets(self, stats):
        results = []
        exp_goals = stats["home_xg"] + stats["away_xg"]
        exp_1h = (exp_goals * 0.44) * stats.get("boost_1h", 1.0)
        exp_2h = (exp_goals * 0.56) * stats.get("boost_2h", 1.0)
        exp_cards = ((stats["home_cards"] + stats["away_cards"]) * 0.60) + (stats["ref_cards"] * 0.40)
        exp_corners = stats["home_corners"] + stats["away_corners"]

        # --- 1. الأهداف الكاملة (Over أو Under) ---
        if exp_goals >= 2.6:
            pick = self._evaluate_over_lines(exp_goals, [2.5, 3.0, 3.5], [
                ("⚽ المباراة: أكثر من 2.5 هدف", "Total Over 2.5", "Plus de 2.5 Buts"),
                ("⚽ المباراة: أكثر من 3.0 أهداف (آسيوي)", "Total Over 3.0", "Plus de 2.5 Buts"),
                ("⚽ المباراة: أكثر من 3.5 هدف", "Total Over 3.5", "Plus de 3.5 Buts")
            ])
        else:
            pick = self._evaluate_under_lines(exp_goals, [3.5, 3.0, 2.5], [
                ("🛡️ المباراة: أقل من 3.5 هدف", "Total Under 3.5", "Moins de 3.5 Buts"),
                ("🛡️ المباراة: أقل من 3.0 أهداف (آسيوي)", "Total Under 3.0", "Moins de 2.5 Buts"),
                ("🛡️ المباراة: أقل من 2.5 هدف", "Total Under 2.5", "Moins de 2.5 Buts")
            ])
        if pick: results.append(pick)

        # --- 2. الشوط الأول (Over أو Under) ---
        if exp_1h >= 1.15:
            pick_1h = self._evaluate_over_lines(exp_1h, [0.5, 1.0, 1.5], [
                ("⏱️ الشوط الأول: أكثر من 0.5 هدف", "1st Half - Total Over 0.5", "1ère Mi-temps +0.5 But"),
                ("⏱️ الشوط الأول: أكثر من 1.0 هدف (آسيوي)", "1st Half - Total Over 1.0", "1ère Mi-temps +1.5 Buts"),
                ("⏱️ الشوط الأول: أكثر من 1.5 هدف", "1st Half - Total Over 1.5", "1ère Mi-temps +1.5 Buts")
            ])
        else:
            pick_1h = self._evaluate_under_lines(exp_1h, [1.5, 1.0], [
                ("🛡️ الشوط الأول: أقل من 1.5 هدف", "1st Half - Total Under 1.5", "1ère Mi-temps -1.5 Buts"),
                ("🛡️ الشوط الأول: أقل من 1.0 هدف (آسيوي)", "1st Half - Total Under 1.0", "1ère Mi-temps -1.5 Buts")
            ])
        if pick_1h: results.append(pick_1h)

        # --- 3. الشوط الثاني (Over أو Under) ---
        if exp_2h >= 1.55:
            pick_2h = self._evaluate_over_lines(exp_2h, [1.5, 2.0], [
                ("🔥 الشوط الثاني: أكثر من 1.5 هدف", "2nd Half - Total Over 1.5", "2ème Mi-temps +1.5 Buts"),
                ("🔥 الشوط الثاني: أكثر من 2.0 هدف (آسيوي)", "2nd Half - Total Over 2.0", "2ème Mi-temps +1.5 Buts")
            ])
        else:
            pick_2h = self._evaluate_under_lines(exp_2h, [1.5, 2.0], [
                ("🛡️ الشوط الثاني: أقل من 1.5 هدف", "2nd Half - Total Under 1.5", "2ème Mi-temps -1.5 Buts"),
                ("🛡️ الشوط الثاني: أقل من 2.0 هدف (آسيوي)", "2nd Half - Total Under 2.0", "2ème Mi-temps -1.5 Buts")
            ])
        if pick_2h: results.append(pick_2h)

        # --- 4. البطاقات (تشمل 2.5 و 3.5 و 4.5 و 5.5 في Over و Under) ---
        if exp_cards >= 3.6:
            pick_cards = self._evaluate_over_lines(exp_cards, [2.5, 3.5, 4.5, 5.5], [
                ("🟨 البطاقات: أكثر من 2.5 بطاقة", "Yellow Cards - Total Over 2.5", "Total Cartons +2.5"),
                ("🟨 البطاقات: أكثر من 3.5 بطاقة", "Yellow Cards - Total Over 3.5", "Total Cartons +3.5"),
                ("🟨 البطاقات: أكثر من 4.5 بطاقة", "Yellow Cards - Total Over 4.5", "Total Cartons +4.5"),
                ("🟨 البطاقات: أكثر من 5.5 بطاقة", "Yellow Cards - Total Over 5.5", "Total Cartons +5.5")
            ])
        else:
            pick_cards = self._evaluate_under_lines(exp_cards, [4.5, 3.5], [
                ("🛡️ البطاقات: أقل من 4.5 بطاقة", "Yellow Cards - Total Under 4.5", "Total Cartons -4.5"),
                ("🛡️ البطاقات: أقل من 3.5 بطاقة", "Yellow Cards - Total Under 3.5", "Total Cartons -3.5")
            ])
        if pick_cards: results.append(pick_cards)
        exp_corners = round(exp_corners * 0.90, 2)
        # --- 5. الركنيات (تشمل 7.5 و 8.5 و 9.5 و 10.5 و 11.5 في Over و Under) ---
        if exp_corners >= 8.6:
            pick_corn = self._evaluate_over_lines(exp_corners, [7.5, 8.5, 9.5, 10.5, 11.5], [
                ("🚩 الركنيات: أكثر من 7.5 ركنية", "Corners - Total Over 7.5", "Total Corners +7.5"),
                ("🚩 الركنيات: أكثر من 8.5 ركنية", "Corners - Total Over 8.5", "Total Corners +8.5"),
                ("🚩 الركنيات: أكثر من 9.5 ركنية", "Corners - Total Over 9.5", "Total Corners +9.5"),
                ("🚩 الركنيات: أكثر من 10.5 ركنية", "Corners - Total Over 10.5", "Total Corners +10.5"),
                ("🚩 الركنيات: أكثر من 11.5 ركنية", "Corners - Total Over 11.5", "Total Corners +11.5")
            ])
        else:
            pick_corn = self._evaluate_under_lines(exp_corners, [9.5, 8.5], [
                ("🛡️ الركنيات: أقل من 9.5 ركنية", "Corners - Total Under 9.5", "Total Corners -9.5"),
                ("🛡️ الركنيات: أقل من 8.5 ركنية", "Corners - Total Under 8.5", "Total Corners -8.5")
            ])
        if pick_corn: results.append(pick_corn)

        return results
