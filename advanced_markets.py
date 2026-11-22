import numpy as np
from scipy.stats import poisson

class AdvancedMarketsEngine:
    def __init__(self, safety_margin=1.05, min_target_odds=1.50):
        self.safety_margin = safety_margin
        self.min_target_odds = min_target_odds

    def _evaluate_stepped_lines(self, expected_val, candidate_lines, market_labels):
        for line, (ar_label, lb_name, cs_name) in zip(candidate_lines, market_labels):
            target_floor = int(np.floor(line))
            prob_under = poisson.cdf(target_floor, expected_val)
            prob_over = max(0.001, 1.0 - prob_under)
            
            fair_odds = round(1.0 / prob_over, 2)
            min_acceptable_odds = round(fair_odds * self.safety_margin, 2)

            if min_acceptable_odds >= self.min_target_odds and (prob_over * 100) >= 52.0:
                return {
                    "market_ar": ar_label,
                    "linebet_name": lb_name,
                    "cotesport_name": cs_name,
                    "prob": round(prob_over * 100, 1),
                    "fair_odds": fair_odds,
                    "min_odds": min_acceptable_odds
                }
        return None

    def analyze_all_markets(self, stats):
        results = []
        exp_goals = stats["home_xg"] + stats["away_xg"]

        ft_pick = self._evaluate_stepped_lines(
            exp_goals,
            [2.5, 3.0, 3.5],
            [
                ("⚽ المباراة: أكثر من 2.5 هدف", "Total Over 2.5", "Plus de 2.5 Buts"),
                ("⚽ المباراة: أكثر من 3.0 أهداف (آسيوي)", "Total Over 3.0", "Plus de 2.5 Buts (أو 3.5)"),
                ("⚽ المباراة: أكثر من 3.5 هدف", "Total Over 3.5", "Plus de 3.5 Buts")
            ]
        )
        if ft_pick:
            results.append(ft_pick)

        exp_1h = exp_goals * 0.44
        fh_pick = self._evaluate_stepped_lines(
            exp_1h,
            [0.5, 1.0, 1.5],
            [
                ("⏱️ الشوط الأول: أكثر من 0.5 هدف", "1st Half - Total Over 0.5", "1ère Mi-temps +0.5 But"),
                ("⏱️ الشوط الأول: أكثر من 1.0 هدف (آسيوي)", "1st Half - Total Over 1.0", "1ère Mi-temps +1.5 Buts"),
                ("⏱️ الشوط الأول: أكثر من 1.5 هدف", "1st Half - Total Over 1.5", "1ère Mi-temps +1.5 Buts")
            ]
        )
        if fh_pick:
            results.append(fh_pick)

        exp_2h = exp_goals * 0.56
        sh_pick = self._evaluate_stepped_lines(
            exp_2h,
            [1.5, 2.0],
            [
                ("🔥 الشوط الثاني: أكثر من 1.5 هدف", "2nd Half - Total Over 1.5", "2ème Mi-temps +1.5 Buts"),
                ("🔥 الشوط الثاني: أكثر من 2.0 هدف (آسيوي)", "2nd Half - Total Over 2.0", "2ème Mi-temps +1.5 Buts")
            ]
        )
        if sh_pick:
            results.append(sh_pick)

        exp_cards = ((stats["home_cards"] + stats["away_cards"]) * 0.60) + (stats["ref_cards"] * 0.40)
        cards_pick = self._evaluate_stepped_lines(
            exp_cards,
            [4.5, 5.5],
            [
                ("🟨 البطاقات: أكثر من 4.5 بطاقة", "Yellow Cards - Total Over 4.5", "Total Cartons +4.5"),
                ("🟨 البطاقات: أكثر من 5.5 بطاقة", "Yellow Cards - Total Over 5.5", "Total Cartons +5.5")
            ]
        )
        if cards_pick:
            results.append(cards_pick)

        exp_corners = stats["home_corners"] + stats["away_corners"]
        corners_pick = self._evaluate_stepped_lines(
            exp_corners,
            [9.5, 10.5, 11.5],
            [
                ("🚩 الركنيات: أكثر من 9.5 ركنية", "Corners - Total Over 9.5", "Total Corners +9.5"),
                ("🚩 الركنيات: أكثر من 10.5 ركنية", "Corners - Total Over 10.5", "Total Corners +10.5"),
                ("🚩 الركنيات: أكثر من 11.5 ركنية", "Corners - Total Over 11.5", "Total Corners +11.5")
            ]
        )
        if corners_pick:
            results.append(corners_pick)

        return results
