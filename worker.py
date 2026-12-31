import logging
import signal
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from apscheduler.schedulers.blocking import BlockingScheduler

from app import DB_PATH, api_client, app, engine, init_db
from scheduler import COMPETITIONS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("predicting_app.worker")
WORKER_ID = os.getenv("WORKER_ID", "worker-1")
_last_run_utc: str | None = None
_last_synced_count: int = 0
_last_error: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_heartbeat(status: str = "running", error: str | None = None) -> None:
    now_iso = _utc_now_iso()
    with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
        conn.execute("PRAGMA busy_timeout = 30000;")
        conn.execute(
            """
            INSERT INTO scheduler_state (
                worker_id, status, pid, last_heartbeat_utc,
                last_run_utc, last_synced_count, last_error
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(worker_id) DO UPDATE SET
                status = excluded.status,
                pid = excluded.pid,
                last_heartbeat_utc = excluded.last_heartbeat_utc,
                last_run_utc = COALESCE(excluded.last_run_utc, scheduler_state.last_run_utc),
                last_synced_count = excluded.last_synced_count,
                last_error = excluded.last_error
            """,
            (
                WORKER_ID,
                status,
                os.getpid(),
                now_iso,
                _last_run_utc,
                _last_synced_count,
                error,
            ),
        )


def heartbeat_job() -> None:
    try:
      record_heartbeat(status="running", error=_last_error)
    except Exception as exc:
      logger.warning("Failed to write heartbeat: %s", exc)


def refresh_fixtures_job() -> None:
  global _last_error
  errors = []
  for comp in COMPETITIONS:
        try:
            fixtures = api_client.get_upcoming_fixtures(comp)
            logger.info("Refreshed %d upcoming fixtures for %s", len(fixtures), comp)
        except Exception as exc:
            logger.warning("Fixture refresh failed for %s: %s", comp, exc)
            errors.append(f"Fixtures ({comp}): {exc}")
        time.sleep(1.5)

  if errors:
        _last_error = "; ".join(errors)
  record_heartbeat(status="running", error=_last_error)



def sync_results_job() -> None:
  global _last_run_utc, _last_synced_count, _last_error

  synced_total = 0
  errors = []
  with app.app_context():
        for comp in COMPETITIONS:
            try:
                finished = api_client.get_finished_matches(comp)
            except Exception as exc:
                logger.warning("Result fetch failed for %s: %s", comp, exc)
                errors.append(f"{comp}: {exc}")
                time.sleep(1.5)
                continue

            with sqlite3.connect(DB_PATH, timeout=30.0) as conn:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA busy_timeout = 30000;")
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
                        engine.update_ratings(
                            game["home_team"], game["away_team"], game["outcome"]
                        )
                        conn.execute(
                            "UPDATE predictions SET actual_outcome = ? WHERE id = ?",
                            (game["outcome"], row["id"]),
                        )
                        synced_total += 1
            time.sleep(1.5)

  _last_run_utc = _utc_now_iso()
  _last_synced_count = synced_total
  _last_error = "; ".join(errors) if errors else None
  record_heartbeat(status="running", error=_last_error)
  logger.info("Finished results sync complete: %d prediction(s) updated", synced_total)
    


def main() -> None:
    init_db()
    record_heartbeat(status="running", error=None)

    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        heartbeat_job,
        "interval",
        seconds=60,
        id="worker_heartbeat",
        replace_existing=True,
    )
    scheduler.add_job(
        refresh_fixtures_job,
        "interval",
        minutes=30,
        id="refresh_fixtures",
        replace_existing=True,
    )
    scheduler.add_job(
        sync_results_job,
        "interval",
        minutes=15,
        id="sync_results",
        replace_existing=True,
    )

    def _shutdown(signum, _frame):
        logger.info("Received signal %s, shutting down worker...", signum)
        try:
            record_heartbeat(status="stopped", error=_last_error)
        except Exception:
            pass
        if scheduler.running:
            scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    refresh_fixtures_job()
    sync_results_job()

    logger.info("Starting Predicting App worker (%s)...", WORKER_ID)
    scheduler.start()


if __name__ == "__main__":
    main()