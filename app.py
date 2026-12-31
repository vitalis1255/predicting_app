import sqlite3
import atexit
from scheduler import SyncScheduler, should_start_scheduler
from flask import Flask, jsonify, render_template, request
from predictor import EloPredictor
from football_api import FootballDataClient

app = Flask(__name__)
DB_PATH = "predictions.db"
engine = EloPredictor()
api_client = FootballDataClient()
bg_sync = SyncScheduler(app=app, api_client=api_client, engine=engine, db_path=DB_PATH)


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                predicted_winner TEXT NOT NULL,
                confidence REAL NOT NULL,
                home_prob REAL NOT NULL,
                draw_prob REAL NOT NULL,
                away_prob REAL NOT NULL,
                actual_outcome TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


@app.route("/")
def index():
  return render_template("index.html")


@app.post("/api/predict")
def predict():
  data = request.get_json(silent=True) or {}
  home_team = (data.get("home_team") or "").strip()
  away_team = (data.get("away_team") or "").strip()

  if not home_team or not away_team:
    return jsonify({"error": "Both home_team and away_team are required."}), 400
  if home_team.lower() == away_team.lower():
    return jsonify({"error": "Home and away clubs must be different."}), 400

  result = engine.predict_match(home_team, away_team)
  probs = result["probabilities"]

  with sqlite3.connect(DB_PATH) as conn:
    cur = conn.execute(
      """
      INSERT INTO predictions (
      home_team, away_team, predicted_winner, confidence,
      home_prob, draw_prob, away_prob
      ) VALUES (?, ?, ?, ?, ?, ?, ?)
      """,
      (
        result["home_team"],
        result["away_team"],
        result["predicted_winner"],
        result["confidence"],
        probs["home_win"],
        probs["draw"],
        probs["away_win"],
      ),
     )
    result["id"] = cur.lastrowid

    return jsonify(result)


@app.get("/api/history")
def history():
    with sqlite3.connect(DB_PATH) as conn:
      conn.row_factory = sqlite3.Row
      rows = conn.execute(
        "SELECT * FROM predictions ORDER BY id DESC LIMIT 25"
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/predictions/<int:pred_id>/outcome")
def set_outcome(pred_id: int):
  data = request.get_json(silent=True) or {}
  outcome = data.get("outcome")  # 'home', 'draw', 'away'
  if outcome not in {"home", "draw", "away"}:
    return jsonify({"error": "Invalid outcome."}), 400

  with sqlite3.connect(DB_PATH) as conn:
    conn.row_factory = sqlite3.Row
    row = conn.execute(
     "SELECT * FROM predictions WHERE id = ?", (pred_id,)
    ).fetchone()
    if not row:
      return jsonify({"error": "Prediction not found."}), 404

    engine.update_ratings(row["home_team"], row["away_team"], outcome)
    conn.execute(
        "UPDATE predictions SET actual_outcome = ? WHERE id = ?",
        (outcome, pred_id),
    )

    return jsonify({"status": "updated", "id": pred_id, "actual_outcome": outcome})


@app.get("/api/fixtures")
def fixtures():
  competition = (request.args.get("competition") or "PL").upper()
  try:
    matches = api_client.get_upcoming_fixtures(competition)
  except Exception as exc:
    return jsonify({"error": str(exc)}), 502

  enriched = []
  for match in matches:
    pred = engine.predict_match(match["home_team"], match["away_team"])
    enriched.append({**match, **pred})
  return jsonify(enriched)


@app.post("/api/sync-results")
def sync_results():
  competition = ((request.get_json(silent=True) or {}).get("competition") or "PL").upper()
  try:
    finished = api_client.get_finished_matches(competition)
  except Exception as exc:
    return jsonify({"error": str(exc)}), 502

  updated = 0
  with sqlite3.connect(DB_PATH) as conn:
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
      engine.update_ratings(game["home_team"], game["away_team"], game["outcome"])
      conn.execute(
               "UPDATE predictions SET actual_outcome = ? WHERE id = ?",
                    (game["outcome"], row["id"]),
      )
    updated += 1

    return jsonify({"synced": updated, "competition": competition})



@app.get("/api/scheduler/status")
def scheduler_status():
  return jsonify(bg_sync.status)


@app.post("/api/scheduler/run-now")
def scheduler_run_now():
  bg_sync.sync_results_job()
  bg_sync.refresh_fixtures_job()
  return jsonify(bg_sync.status)


if should_start_scheduler(app):
  init_db()
  bg_sync.start(fixture_minutes=30, result_minutes=15)
  atexit.register(bg_sync.stop)
  

if __name__ == "__main__":
  init_db()
  app.run(debug=True)