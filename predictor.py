import math


class EloPredictor:
    def __init__(self, k_factor: float = 24.0, home_advantage: float = 65.0):
        self.k_factor = k_factor
        self.home_advantage = home_advantage
        # Seed ratings; expand or load from DB/CSV as you collect results
        self.ratings = {
            "Arsenal": 1860,
            "Manchester City": 1890,
            "Liverpool": 1875,
            "Real Madrid": 1910,
            "Barcelona": 1885,
            "Bayern Munich": 1895,
            "Inter Milan": 1845,
            "PSG": 1835,
        }

    def get_rating(self, club: str) -> float:
        key = club.strip()
        if key not in self.ratings:
            self.ratings[key] = 1500.0
        return self.ratings[key]

    def predict_match(self, home_team: str, away_team: str) -> dict:
        home_elo = self.get_rating(home_team) + self.home_advantage
        away_elo = self.get_rating(away_team)

        # Expected home score (0 to 1)
        exp_home = 1.0 / (1.0 + 10.0 ** ((away_elo - home_elo) / 400.0))
        exp_away = 1.0 - exp_home

        # Approximate draw probability (peaks when teams are evenly matched)
        closeness = math.exp(-((exp_home - 0.5) ** 2) / 0.045)
        draw_prob = 0.28 * closeness

        home_prob = max(0.02, exp_home * (1.0 - draw_prob))
        away_prob = max(0.02, exp_away * (1.0 - draw_prob))

        total = home_prob + draw_prob + away_prob
        probs = {
            "home_win": round((home_prob / total) * 100, 1),
            "draw": round((draw_prob / total) * 100, 1),
            "away_win": round((away_prob / total) * 100, 1),
        }

        if probs["home_win"] >= probs["away_win"] and probs["home_win"] >= probs["draw"]:
            predicted_winner = home_team.strip()
            confidence = probs["home_win"]
        elif probs["away_win"] >= probs["home_win"] and probs["away_win"] >= probs["draw"]:
            predicted_winner = away_team.strip()
            confidence = probs["away_win"]
        else:
            predicted_winner = "Draw"
            confidence = probs["draw"]

        return {
            "home_team": home_team.strip(),
            "away_team": away_team.strip(),
            "probabilities": probs,
            "predicted_winner": predicted_winner,
            "confidence": confidence,
        }

    def update_ratings(self, home_team: str, away_team: str, outcome: str) -> None:
        """outcome: 'home', 'draw', or 'away'"""
        home_key = home_team.strip()
        away_key = away_team.strip()

        r_home = self.get_rating(home_key)
        r_away = self.get_rating(away_key)

        exp_home = 1.0 / (1.0 + 10.0 ** ((r_away - (r_home + self.home_advantage)) / 400.0))
        exp_away = 1.0 - exp_home

        if outcome == "home":
            s_home, s_away = 1.0, 0.0
        elif outcome == "away":
            s_home, s_away = 0.0, 1.0
        else:
            s_home, s_away = 0.5, 0.5

        self.ratings[home_key] = r_home + self.k_factor * (s_home - exp_home)
        self.ratings[away_key] = r_away + self.k_factor * (s_away - exp_away)