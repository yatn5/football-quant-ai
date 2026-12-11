import numpy as np


class WallStreetSportsQuant:
    def __init__(self, simulations=10000):
        self.simulations = simulations

    def monte_carlo_correlated_match(self, home_xg, away_xg, correlation_factor=0.15):
        shared_pace = np.random.poisson(
            correlation_factor * min(home_xg, away_xg), self.simulations
        )
        home_events = (
            np.random.poisson(max(0.1, home_xg - shared_pace.mean()), self.simulations)
            + shared_pace
        )
        away_events = (
            np.random.poisson(max(0.1, away_xg - shared_pace.mean()), self.simulations)
            + shared_pace
        )

        total_events = home_events + away_events

        return {
            "prob_over_2_5": round(np.mean(total_events > 2.5) * 100, 1),
            "prob_over_3_0": round(np.mean(total_events > 3.0) * 100, 1),
            "prob_btts": round(np.mean((home_events > 0) & (away_events > 0)) * 100, 1),
        }

    def optimize_batch_portfolio(self, opportunities, total_session_budget=200):
        if not opportunities:
            return []

        scores = []
        for opp in opportunities:
            prob = opp["prob"] / 100.0
            odds = opp["min_odds"]
            ev = (prob * odds) - 1.0
            variance = prob * (1.0 - prob) * (odds**2)
            sharpe_like_score = max(0.01, ev / np.sqrt(variance))
            scores.append(sharpe_like_score)

        total_score = sum(scores)
        for opp, score in zip(opportunities, scores):
            weight = score / total_score
            opp["allocated_mad"] = round(total_session_budget * weight, 1)

        return opportunities
