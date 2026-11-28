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

    def _dixon_coles_tau(self, x, y, lam_h, lam_a, rho=-0.11):
        if x == 0 and y == 0:
            return 1.0 - (lam_h * lam_a * rho)
        elif x == 0 and y == 1:
            return 1.0 + (lam_h * rho)
        elif x == 1 and y == 0:
            return 1.0 + (lam_a * rho)
        elif x == 1 and y == 1:
            return 1.0 - rho
        return 1.0

    def _dixon_coles_over_prob(self, lam_h, lam_a, line):
        max_goals = 12
        under_prob = 0.0
        for x in range(max_goals):
            px = (math.exp(-lam_h) * (lam_h ** x)) / math.factorial(x)
            for y in range(max_goals):
                if (x + y) <= line:
                    py = (math.exp(-lam_a) * (lam_a ** y)) / math.factorial(y)
                    tau = self._dixon_coles_tau(x, y, lam_h, lam_a)
                    under_prob += px * py * tau
        return max(0.01, min(0.95, 1.0 - under_prob))

    def _poisson_over_prob(self, lam, line):
        k_max = int(math.floor(line))
        cdf = 0.0
        for k in range(k_max + 1):
            cdf += (math.exp(-lam) * (lam ** k)) / math.factorial(k)
        return max(0.01, min(0.95, 1.0 - cdf))

    def _evaluate_over_lines(self, lam, lines, cat_key, label_prefix, linebet_tpl, cotesport_tpl, min_prob=0.61, dc_split=None):
        mult = (self.learned.get(cat_key) or {}).get("multiplier", 1.0)
        adj_lam = lam * mult
        candidates = []
        for ln in lines:
            if dc_split and cat_key == "GOALS_FT":
                p = self._dixon_coles_over_prob(dc_split.get("h") * mult, dc_split.get("a") * mult, ln)
            else:
                p = self._poisson_over_prob(adj_lam, ln)

            fair_odds = round((1.0 / p) * 1.04, 2)

            if p >= min_prob and fair_odds >= 1.50:
                alpha = round((p * fair_odds - 1.0) * 18.0 + (p - 0.5) * 8.0, 2)
                candidates.append({
                    "category": cat_key,
                    "market_ar": label_prefix.format(ln=ln),
                    "linebet_name": linebet_tpl.format(ln=ln),
                    "cotesport_name": cotesport_tpl.format(ln=ln),
                    "posterior_prob": round(p * 100, 1),
                    "min_odds": fair_odds,
                    "alpha_score": alpha,
                    "is_sniper": False
                })
            elif 0.38 <= p < min_prob and fair_odds >= 3.00 and cat_key in ("GOALS_FT", "GOALS_1H", "GOALS_2H"):
                sniper_min_odds = round((1.0 / p) * 1.18, 2)
                alpha = round((p * sniper_min_odds - 1.0) * 22.0, 2)
                candidates.append({
                    "category": cat_key,
                    "market_ar": "💎 [قناص أودز مرتفع] " + label_prefix.format(ln=ln),
                    "linebet_name": linebet_tpl.format(ln=ln),
                    "cotesport_name": cotesport_tpl.format(ln=ln),
                    "posterior_prob": round(p * 100, 1),
                    "min_odds": sniper_min_odds,
                    "alpha_score": alpha,
                    "is_sniper": True
                })
        return candidates

    def _evaluate_under_lines(self, lam, lines, cat_key, label_prefix, linebet_tpl, cotesport_tpl, min_prob=0.63, dc_split=None):
        candidates = []
        for ln in lines:
            if dc_split and cat_key == "GOALS_FT":
                p_under = round(1.0 - self._dixon_coles_over_prob(dc_split.get("h"), dc_split.get("a"), ln), 3)
            else:
                p_under = round(1.0 - self._poisson_over_prob(lam, ln), 3)

            fair_odds = round((1.0 / max(0.05, p_under)) * 1.04, 2)
            if p_under >= min_prob and fair_odds >= 1.50:
                alpha = round((p_under * fair_odds - 1.0) * 18.0 + (p_under - 0.5) * 8.0, 2)
                candidates.append({
                    "category": cat_key,
                    "market_ar": label_prefix.format(ln=ln),
                    "linebet_name": linebet_tpl.format(ln=ln),
                    "cotesport_name": cotesport_tpl.format(ln=ln),
                    "posterior_prob": round(p_under * 100, 1),
                    "min_odds": fair_odds,
                    "alpha_score": alpha,
                    "is_sniper": False
                })
        return candidates

    def analyze_fixture_markets(self, home_xg, away_xg, exp_corners, exp_cards, is_derby=False):
        all_picks = []

        asym_boost = 1.08 if (max(home_xg, away_xg) >= 1.75 and min(home_xg, away_xg) >= 1.15) else 1.0
        adj_h_xg = round(home_xg * asym_boost, 2)
        adj_a_xg = round(away_xg * asym_boost, 2)
        exp_goals = round(adj_h_xg + adj_a_xg, 2)
        dc_map = {"h": adj_h_xg, "a": adj_a_xg}

        # 1. الشوط الأول (أكثر من / أقل من)
        exp_1h_goals = round(exp_goals * 0.45, 2)
        all_picks.extend(self._evaluate_over_lines(
            exp_1h_goals, [0.5, 1.5], "GOALS_1H",
            "⚡ الشوط الأول: أكثر من {ln} هدف",
            "1st Half - Total Over {ln}", "1ère Mi-temps +{ln} Buts", min_prob=0.61
        ))
        all_picks.extend(self._evaluate_under_lines(
            exp_1h_goals, [1.5], "GOALS_1H",
            "🛡️ الشوط الأول: أقل من {ln} هدف",
            "1st Half - Total Under {ln}", "1ère Mi-temps -{ln} Buts", min_prob=0.66
        ))

        # 2. الشوط الثاني (أكثر من / أقل من - مع رصد انفجار الشوط الثاني)
        exp_2h_goals = round(exp_goals * 0.57, 2)
        all_picks.extend(self._evaluate_over_lines(
            exp_2h_goals, [1.5, 2.5], "GOALS_2H",
            "🔥 الشوط الثاني: أكثر من {ln} هدف",
            "2nd Half - Total Over {ln}", "2ème Mi-temps +{ln} Buts", min_prob=0.61
        ))
        all_picks.extend(self._evaluate_under_lines(
            exp_2h_goals, [1.5, 2.5], "GOALS_2H",
            "🔒 الشوط الثاني: أقل من {ln} هدف",
            "2nd Half - Total Under {ln}", "2ème Mi-temps -{ln} Buts", min_prob=0.65
        ))

        # 3. أهداف المباراة الكاملة (Over / Under من 1.5 إلى 4.5)
        all_picks.extend(self._evaluate_over_lines(
            exp_goals, [1.5, 2.5, 3.5, 4.5], "GOALS_FT",
            "⚽ المباراة: أكثر من {ln} هدف",
            "Total Over {ln}", "Plus de {ln} Buts", min_prob=0.61, dc_split=dc_map
        ))
        all_picks.extend(self._evaluate_under_lines(
            exp_goals, [2.5, 3.5], "GOALS_FT",
            "🔒 المباراة: أقل من {ln} هدف",
            "Total Under {ln}", "Moins de {ln} Buts", min_prob=0.63, dc_split=dc_map
        ))

        # 4. البطاقات (أكثر من / أقل من)
        card_min_prob = 0.66 if is_derby else 0.69
        all_picks.extend(self._evaluate_over_lines(
            exp_cards, [3.5, 4.5, 5.5], "CARDS",
            "🟨 البطاقات: أكثر من {ln} بطاقة",
            "Yellow Cards - Total Over {ln}", "Total Cartons +{ln}", min_prob=card_min_prob
        ))
        all_picks.extend(self._evaluate_under_lines(
            exp_cards, [3.5, 4.5], "CARDS",
            "🕊️ البطاقات: أقل من {ln} بطاقة",
            "Yellow Cards - Total Under {ln}", "Total Cartons -{ln}", min_prob=0.67
        ))

        # 5. الركنيات (أكثر من / أقل من)
        all_picks.extend(self._evaluate_over_lines(
            exp_corners, [8.5, 9.5, 10.5], "CORNERS",
            "🚩 الركنيات: أكثر من {ln} ركنية",
            "Corners - Total Over {ln}", "Total Corners +{ln}", min_prob=0.71
        ))
        all_picks.extend(self._evaluate_under_lines(
            exp_corners, [8.5, 9.5, 10.5], "CORNERS",
            "🛡️ الركنيات: أقل من {ln} ركنية",
            "Corners - Total Under {ln}", "Total Corners -{ln}", min_prob=0.68
        ))

        all_picks.sort(key=lambda x: (x.get("is_sniper", False), -x["alpha_score"]))
        return all_picks[:4]
