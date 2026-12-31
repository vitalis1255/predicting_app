import os
import time
import requests

BASE_URL = "https://api.football-data.org/v4"


class FootballDataClient:
    def __init__(self, api_key: str | None = None, cache_ttl: int = 300):
        self.api_key = api_key or os.getenv("FOOTBALL_DATA_API_KEY", "")
        self.cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, dict]] = {}

    def _get(self, path: str, params: dict | None = None) -> dict:
        if not self.api_key:
            raise RuntimeError("FOOTBALL_DATA_API_KEY is not set.")

        cache_key = f"{path}?{sorted((params or {}).items())}"
        now = time.time()
        cached = self._cache.get(cache_key)
        if cached and (now - cached[0]) < self.cache_ttl:
            return cached[1]

        headers = {"X-Auth-Token": self.api_key}
        resp = requests.get(f"{BASE_URL}{path}", headers=headers, params=params, timeout=15)
        if resp.status_code == 429:
            raise RuntimeError("API rate limit reached (HTTP 429). Wait a minute and retry.")
        resp.raise_for_status()

        payload = resp.json()
        self._cache[cache_key] = (now, payload)
        return payload

    def get_upcoming_fixtures(self, competition: str = "PL") -> list[dict]:
        data = self._get(
            f"/competitions/{competition}/matches",
            params={"status": "SCHEDULED,TIMED"},
        )
        fixtures = []
        for m in data.get("matches", []):
            fixtures.append(
                {
                    "api_match_id": m["id"],
                    "utc_date": m.get("utcDate"),
                    "home_team": m["homeTeam"]["name"],
                    "away_team": m["awayTeam"]["name"],
                }
            )
        return fixtures[:15]

    def get_finished_matches(self, competition: str = "PL") -> list[dict]:
        data = self._get(
            f"/competitions/{competition}/matches",
            params={"status": "FINISHED"},
        )
        results = []
        for m in data.get("matches", []):
            ft = (m.get("score") or {}).get("fullTime") or {}
            home_goals = ft.get("home")
            away_goals = ft.get("away")
            if home_goals is None or away_goals is None:
                continue

            if home_goals > away_goals:
                outcome = "home"
            elif away_goals > home_goals:
                outcome = "away"
            else:
                outcome = "draw"

            results.append(
                {
                    "home_team": m["homeTeam"]["name"],
                    "away_team": m["awayTeam"]["name"],
                    "outcome": outcome,
                    "score": f"{home_goals}-{away_goals}",
                }
            )
        return results[-30:]