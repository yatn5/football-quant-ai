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

    def _frank_copula_corner_boost(self, home_xg, away_xg, is_derby=False):
        """معادلة الترابط الثنائي (Bivariate Frank Copula): تربط ضغط الأهداف المتبادل بتوليد الركنيات"""
        tot_xg = home_xg + away_xg
        if tot_xg < 2.60:
            return 1.0
        balance = min(home_xg, away_xg) / max(0.35, max(home_xg, away_xg))
        theta = 2.4 if is_derby else 1.75
        u = min(0.95, tot_xg / 4.2)
        v = min(0.95, balance)
        num = (math.exp(-theta * u) - 1.0) * (math.exp(-theta * v) - 1.0)
        den = math.exp(-theta) - 1.0
        copula_joint = (-1.0 / theta) * math.log(max(1e-6, 1.0 + (num / den)))
        return round(min(1.09, 1.0 + (copula_joint * 0.11)), 3)

    def _dixon_coles_over_prob(self, lam_h, lam_a, line):
        max_goals = 12
        under_prob = 0.0
        for x in range(max_goals):
            px = (math.exp(-lam_h) * (lam_h**x)) / math.factorial(x)
            for y in range(max_goals):
                if (x + y) <= line:
                    py = (math.exp(-lam_a) * (lam_a**y)) / math.factorial(y)
                    tau = self._dixon_coles_tau(x, y, lam_h, lam_a)
                    under_prob += px * py * tau
        return max(0.01, min(0.95, 1.0 - under_prob))

    def _asian_over_2_0_prob(self, lam_h, lam_a):
        p_over_2_5 = self._dixon_coles_over_prob(lam_h, lam_a, 2.5)
        p_exact_2 = 0.0
        for x in range(3):
            y = 2 - x
            px = (math.exp(-lam_h) * (lam_h**x)) / math.factorial(x)
            py = (math.exp(-lam_a) * (lam_a**y)) / math.factorial(y)
            tau = self._dixon_coles_tau(x, y, lam_h, lam_a)
            p_exact_2 += px * py * tau
        eff_win_rate = p_over_2_5 / max(0.10, (1.0 - p_exact_2))
        return round(eff_win_rate, 3), round(p_over_2_5, 3)

    def _poisson_over_prob(self, lam, line):
        k_max = int(math.floor(line))
        cdf = 0.0
        for k in range(k_max + 1):
            cdf += (math.exp(-lam) * (lam**k)) / math.factorial(k)
        return max(0.01, min(0.95, 1.0 - cdf))

    def _evaluate_over_lines(
        self,
        lam,
        lines,
        cat_key,
        label_prefix,
        linebet_tpl,
        cotesport_tpl,
        min_prob=0.675,
        dc_split=None,
    ):
        mult = (self.learned.get(cat_key) or {}).get("multiplier", 1.0)
        adj_lam = lam * mult
        candidates = []
        for ln in lines:
            if dc_split and cat_key == "GOALS_FT":
                p = self._dixon_coles_over_prob(
                    dc_split.get("h") * mult, dc_split.get("a") * mult, ln
                )
            else:
                p = self._poisson_over_prob(adj_lam, ln)

            fair_odds = round((1.0 / p) * 1.05, 2)

            if p >= min_prob and fair_odds > 1.50:
                alpha = round((p * fair_odds - 1.0) * 20.0 + (p - 0.5) * 10.0, 2)
                candidates.append(
                    {
                        "category": cat_key,
                        "market_ar": label_prefix.format(ln=ln),
                        "linebet_name": linebet_tpl.format(ln=ln),
                        "cotesport_name": cotesport_tpl.format(ln=ln),
                        "posterior_prob": round(p * 100, 1),
                        "min_odds": fair_odds,
                        "alpha_score": alpha,
                        "is_sniper": False,
                    }
                )
        return candidates

    def _evaluate_under_lines(
        self,
        lam,
        lines,
        cat_key,
        label_prefix,
        linebet_tpl,
        cotesport_tpl,
        min_prob=0.68,
        dc_split=None,
    ):
        candidates = []
        for ln in lines:
            if dc_split and cat_key == "GOALS_FT":
                p_under = round(
                    1.0
                    - self._dixon_coles_over_prob(
                        dc_split.get("h"), dc_split.get("a"), ln
                    ),
                    3,
                )
            else:
                p_under = round(1.0 - self._poisson_over_prob(lam, ln), 3)

            fair_odds = round((1.0 / max(0.05, p_under)) * 1.05, 2)
            if p_under >= min_prob and fair_odds > 1.50:
                alpha = round(
                    (p_under * fair_odds - 1.0) * 20.0 + (p_under - 0.5) * 10.0, 2
                )
                candidates.append(
                    {
                        "category": cat_key,
                        "market_ar": label_prefix.format(ln=ln),
                        "linebet_name": linebet_tpl.format(ln=ln),
                        "cotesport_name": cotesport_tpl.format(ln=ln),
                        "posterior_prob": round(p_under * 100, 1),
                        "min_odds": fair_odds,
                        "alpha_score": alpha,
                        "is_sniper": False,
                    }
                )
        return candidates

    def analyze_fixture_markets(
        self,
        home_xg,
        away_xg,
        exp_corners,
        exp_cards,
        is_derby=False,
        league="",
        home="",
        away="",
    ):
        all_picks = []
        openness_index = math.sqrt(max(0.1, home_xg * away_xg))
        if openness_index >= 1.38:
            home_xg = round(home_xg * 1.05, 2)
            away_xg = round(away_xg * 1.05, 2)

        exp_goals = round(home_xg + away_xg, 2)
        dc_map = {"h": home_xg, "a": away_xg}
        copula_boost = self._frank_copula_corner_boost(home_xg, away_xg, is_derby)
        adj_corners = round(exp_corners * copula_boost, 2)

        # 1. الأولوية القصوى للنظام: خط آسيوي آمن Over 2.0
        eff_asian_2, raw_over_2_5 = self._asian_over_2_0_prob(home_xg, away_xg)
        if eff_asian_2 >= 0.69 and 0.51 <= raw_over_2_5 <= 0.66:
            asian_odds = round((1.0 / raw_over_2_5) * 0.89, 2)
            if asian_odds > 1.50:
                all_picks.append(
                    {
                        "category": "GOALS_FT",
                        "market_ar": "🛡️ خط آسيوي آمن: أكثر من 2.0 هدف (Asian Over 2.0)",
                        "linebet_name": "Asian Total Over 2",
                        "cotesport_name": "Plus de 2.0 Buts (Asiatique)",
                        "posterior_prob": round(eff_asian_2 * 100, 1),
                        "min_odds": asian_odds,
                        "alpha_score": round(
                            (eff_asian_2 * asian_odds - 1.0) * 21.0 + 0.45, 2
                        ),
                        "is_sniper": False,
                    }
                )

        # 2. أهداف المباراة الكاملة
        all_picks.extend(
            self._evaluate_over_lines(
                exp_goals,
                [1.5, 2.5],
                "GOALS_FT",
                "⚽ المباراة: أكثر من {ln} هدف",
                "Total Over {ln}",
                "Plus de {ln} Buts",
                min_prob=0.68,
                dc_split=dc_map,
            )
        )
        all_picks.extend(
            self._evaluate_under_lines(
                exp_goals,
                [2.5, 3.5],
                "GOALS_FT",
                "🔒 المباراة: أقل من {ln} هدف",
                "Total Under {ln}",
                "Moins de {ln} Buts",
                min_prob=0.69,
                dc_split=dc_map,
            )
        )
        if exp_goals >= 3.45:
            all_picks.extend(
                self._evaluate_over_lines(
                    exp_goals,
                    [3.5],
                    "GOALS_FT",
                    "💥 انفجار أهداف: أكثر من {ln} هدف (4+ أهداف)",
                    "Total Over {ln}",
                    "Plus de {ln} Buts",
                    min_prob=0.58,
                    dc_split=dc_map,
                )
            )

        # 3. الشوط الأول
        exp_1h_goals = round(exp_goals * 0.45, 2)
        p_1h_early_30 = round(1.0 - math.exp(-(exp_goals * 0.31)), 3)
        if p_1h_early_30 >= 0.73:
            early_odds = round((1.0 / p_1h_early_30) * 1.06, 2)
            if early_odds > 1.50:
                all_picks.append(
                    {
                        "category": "GOALS_1H",
                        "market_ar": "⏱️ الشوط الأول: هدف مبكر قبل الدقيقة 30",
                        "linebet_name": "1st Goal Time - 1 to 30 Min",
                        "cotesport_name": "1er But avant 30 min",
                        "posterior_prob": round(p_1h_early_30 * 100, 1),
                        "min_odds": early_odds,
                        "alpha_score": round(
                            (p_1h_early_30 * early_odds - 1.0) * 21.0, 2
                        ),
                        "is_sniper": False,
                    }
                )

        all_picks.extend(
            self._evaluate_over_lines(
                exp_1h_goals,
                [1.5],
                "GOALS_1H",
                "⚡ الشوط الأول: أكثر من {ln} هدف (2+ أهداف)",
                "1st Half - Total Over {ln}",
                "1ère Mi-temps +{ln} Buts",
                min_prob=0.73,
            )
        )
        all_picks.extend(
            self._evaluate_under_lines(
                exp_1h_goals,
                [0.5, 1.5],
                "GOALS_1H",
                "🛡️ الشوط الأول: أقل من {ln} هدف",
                "1st Half - Total Under {ln}",
                "1ère Mi-temps -{ln} Buts",
                min_prob=0.73,
            )
        )

        # 4. الشوط الثاني
        exp_2h_goals = round(exp_goals * 0.56, 2)
        all_picks.extend(
            self._evaluate_over_lines(
                exp_2h_goals,
                [1.5],
                "GOALS_2H",
                "🔥 الشوط الثاني: أكثر من {ln} هدف",
                "2nd Half - Total Over {ln}",
                "2ème Mi-temps +{ln} Buts",
                min_prob=0.69,
            )
        )
        all_picks.extend(
            self._evaluate_under_lines(
                exp_2h_goals,
                [1.5],
                "GOALS_2H",
                "🔒 الشوط الثاني: أقل من {ln} هدف",
                "2nd Half - Total Under {ln}",
                "2ème Mi-temps -{ln} Buts",
                min_prob=0.70,
            )
        )

        # 5. البطاقات
        card_min_prob = 0.67 if is_derby else 0.685
        all_picks.extend(
            self._evaluate_over_lines(
                exp_cards,
                [3.5, 4.5, 5.5],
                "CARDS",
                "🟨 البطاقات: أكثر من {ln} بطاقة",
                "Yellow Cards - Total Over {ln}",
                "Total Cartons +{ln}",
                min_prob=card_min_prob,
            )
        )
        all_picks.extend(
            self._evaluate_under_lines(
                exp_cards,
                [3.5, 4.5],
                "CARDS",
                "🕊️ البطاقات: أقل من {ln} بطاقة",
                "Yellow Cards - Total Under {ln}",
                "Total Cartons -{ln}",
                min_prob=0.69,
            )
        )

        # 6. الركنيات
        corner_min = 0.68 if copula_boost >= 1.03 else 0.69
        all_picks.extend(
            self._evaluate_over_lines(
                adj_corners,
                [8.5, 9.5, 10.5],
                "CORNERS",
                "🚩 الركنيات: أكثر من {ln} ركنية",
                "Corners - Total Over {ln}",
                "Total Corners +{ln}",
                min_prob=corner_min,
            )
        )
        all_picks.extend(
            self._evaluate_under_lines(
                exp_corners,
                [8.5, 9.5, 10.5],
                "CORNERS",
                "🛡️ الركنيات: أقل من {ln} ركنية",
                "Corners - Total Under {ln}",
                "Total Corners -{ln}",
                min_prob=0.69,
            )
        )

        try:
            with open("ai_learned_weights.json", "r", encoding="utf-8") as f_w:
                w_data = json.load(f_w)
            goldmines = w_data.get("goldmine_edges", {})
            lg_clean = str(league or "").strip()

            for pk in all_picks:
                cat = pk["category"]
                if pk["linebet_name"] == "Asian Total Over 2":
                    pk["alpha_score"] = round(pk["alpha_score"] * 1.18, 2)
                elif cat == "CARDS":
                    pk["alpha_score"] = round(pk["alpha_score"] * 1.06, 2)

                lm_key = f"{lg_clean}|{cat}"
                if lm_key in goldmines:
                    pk["alpha_score"] = round(pk["alpha_score"] * 1.06, 2)
        except Exception:
            pass

        all_picks.sort(
            key=lambda x: (
                1 if x["linebet_name"] == "Asian Total Over 2" else 0,
                x["alpha_score"],
            ),
            reverse=True,
        )
        return all_picks[:2]
