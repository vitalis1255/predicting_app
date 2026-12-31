import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from apscheduler.schedulers.background import BackgroundScheduler

COMPETITIONS = ["PL", "PD", "BL1", "SA", "CL"]


class SyncScheduler:
    def __init__(self, app, api_client, engine, db_path: str):
        self.app = app
        self.api_client = api_client
        self.engine = engine
        self.db_path = db_path
        self._lock = threading.Lock()
        self.scheduler = BackgroundScheduler(timezone="UTC")
        self.status = {
            "running": False,
            "last_run_utc": None,
            "last_synced_count": 0,
            "last_error": None,
        }

    def refresh_fixtures_job(self) -> None:
        for comp in COMPETITIONS:
            try:
                self.api_client.get_upcoming_fixtures(comp)
            except Exception as exc:
                self.status["last_error"] = f"Fixtures ({comp}): {exc}"
            time.sleep(1.5)

    def sync_results_job(self) -> None:
        if not self._lock.acquire(blocking=False):
            return

        synced_total = 0
        errors = []
        try:
            for comp in COMPETITIONS:
                try:
                    finished = self.api_client.get_finished_matches(comp)
                except Exception as exc:
                    errors.append(f"{comp}: {exc}")
                    time.sleep(1.5)
                    continue

                with sqlite3.connect(self.db_path) as conn:
                    conn.row_factory = sqlite3.Row
                    for game in finished:
                        row = conn.execute(
                            """
                            SELECT id FROM predictions
                            WHERE home_team = ? AND away_team = ? AND actual_outcome IS NULL
                            ORDER BY id DESC LIMIT 1
                            """,
                            (game["home_team"], game["away_team"]),
                        ).fetchone()
                        if row:
                            self.engine.update_ratings(
                                game["home_team"], game["away_team"], game["outcome"]
                            )
                            conn.execute(
                                "UPDATE predictions SET actual_outcome = ? WHERE id = ?",
                                (game["outcome"], row["id"]),
                            )
                            synced_total += 1
                time.sleep(1.5)

            self.status["last_run_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.status["last_synced_count"] = synced_total
            self.status["last_error"] = "; ".join(errors) if errors else None
        finally:
            self._lock.release()

    def start(self, fixture_minutes: int = 30, result_minutes: int = 15) -> None:
        if self.scheduler.running:
            return

        self.scheduler.add_job(
            self.refresh_fixtures_job,
            "interval",
            minutes=fixture_minutes,
            id="refresh_fixtures",
            replace_existing=True,
        )
        self.scheduler.add_job(
            self.sync_results_job,
            "interval",
            minutes=result_minutes,
            id="sync_results",
            replace_existing=True,
        )
        self.scheduler.start()
        self.status["running"] = True

    def stop(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            self.status["running"] = False


def should_start_scheduler(app) -> bool:
    if app.debug:
      return os.environ.get("WERKZEUG_RUN_MAIN") == "true"
    return True