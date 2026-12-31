const form = document.getElementById("predict-form");
const resultCard = document.getElementById("result-card");
const historyList = document.getElementById("history-list");
const STALE_THRESHOLD_SECONDS = 120;

async function loadHistory() {
  const res = await fetch("/api/history");
  const items = await res.json();
  if (!items.length) {
    historyList.innerHTML = "<p>No predictions yet.</p>";
    return;
  }

  historyList.innerHTML = items
    .map(
      (item) => `
      <div class="history-item">
        <div>
          <strong>${item.home_team} vs ${item.away_team}</strong><br />
          Pick: <strong>${item.predicted_winner}</strong> (${item.confidence}% confidence)
          ${item.actual_outcome ? `· Actual: <strong>${item.actual_outcome}</strong>` : ""}
        </div>
        <div class="actions">
          <button onclick="setOutcome(${item.id}, 'home')">Home Won</button>
          <button onclick="setOutcome(${item.id}, 'draw')">Draw</button>
          <button onclick="setOutcome(${item.id}, 'away')">Away Won</button>
        </div>
      </div>
    `
    )
    .join("");
}

async function setOutcome(id, outcome) {
  await fetch(`/api/predictions/${id}/outcome`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ outcome }),
  });
  loadHistory();
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const home_team = document.getElementById("home_team").value;
  const away_team = document.getElementById("away_team").value;

  const res = await fetch("/api/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ home_team, away_team }),
  });
  const data = await res.json();

  if (!res.ok) {
    resultCard.classList.remove("hidden");
    resultCard.innerHTML = `<p>${data.error}</p>`;
    return;
  }

  resultCard.classList.remove("hidden");
  resultCard.innerHTML = `
    <h3>Predicted Winner: ${data.predicted_winner} (${data.confidence}%)</h3>
    <p>
      ${data.home_team} Win: ${data.probabilities.home_win}% ·
      Draw: ${data.probabilities.draw}% ·
      ${data.away_team} Win: ${data.probabilities.away_win}%
    </p>
  `;
  loadHistory();
});

loadHistory();


const competitionSelect = document.getElementById("competition");
const fixturesList = document.getElementById("fixtures-list");
const syncBtn = document.getElementById("sync-btn");

async function loadFixtures() {
  const comp = competitionSelect.value;
  const res = await fetch(`/api/fixtures?competition=${encodeURIComponent(comp)}`);
  const data = await res.json();

  if (!res.ok) {
    fixturesList.innerHTML = `<p>${data.error}</p>`;
    return;
  }
  if (!data.length) {
    fixturesList.innerHTML = "<p>No upcoming fixtures found for this competition.</p>";
    return;
  }

  fixturesList.innerHTML = data
    .map(
      (m) => `
      <div class="history-item">
        <div>
          <strong>${m.home_team} vs ${m.away_team}</strong><br />
          Pick: <strong>${m.predicted_winner}</strong> (${m.confidence}%)
        </div>
        <button type="button" onclick="saveFixturePrediction('${m.home_team.replace(/'/g, "\\'")}', '${m.away_team.replace(/'/g, "\\'")}')">
          Save Pick
        </button>
      </div>
    `
    )
    .join("");
}

async function saveFixturePrediction(home_team, away_team) {
  await fetch("/api/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ home_team, away_team }),
  });
  loadHistory();
}

syncBtn.addEventListener("click", async () => {
  syncBtn.disabled = true;
  await fetch("/api/sync-results", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ competition: competitionSelect.value }),
  });
  syncBtn.disabled = false;
  loadHistory();
});

competitionSelect.addEventListener("change", loadFixtures);
loadFixtures();


function formatAge(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) {
    return "unknown";
  }
  if (seconds < 60) return `${seconds}s ago`;
  const mins = Math.floor(seconds / 60);
  const rem = seconds % 60;
  return rem ? `${mins}m ${rem}s ago` : `${mins}m ago`;
}

async function loadSchedulerStatus() {
  const el = document.getElementById("scheduler-status");
  if (!el) return;

  try {
    const res = await fetch("/api/scheduler/status?worker_id=worker-1");
    const s = await res.json();

    if (!res.ok) {
      el.className = "subtitle status-banner status-stale";
      el.textContent = `Worker status error: ${s.error || res.statusText}`;
      return;
    }

    const pidText = s.pid ? `PID ${s.pid}` : "PID n/a";
    const age = s.heartbeat_age_seconds;
    const isStale =
      s.status === "running" &&
      (age === null || age === undefined || age > STALE_THRESHOLD_SECONDS || !s.running);

    let stateLabel = "stopped";
    let stateClass = "status-stopped";
    if (s.running && !isStale) {
      stateLabel = "healthy";
      stateClass = "status-healthy";
    } else if (isStale) {
      stateLabel = "stale heartbeat";
      stateClass = "status-stale";
    }

    const lastRun = s.last_run_utc
      ? new Date(s.last_run_utc).toLocaleTimeString()
      : "not yet";
    const err = s.last_error ? ` · Warning: ${s.last_error}` : "";

    el.className = `subtitle status-banner ${stateClass}`;
    el.innerHTML = `
      <span class="status-dot" aria-hidden="true"></span>
      <strong>Worker (${s.worker_id || "worker-1"}, ${pidText}):</strong>
      ${stateLabel}
      · Heartbeat: ${formatAge(age)}
      · Last sync: ${lastRun}
      · Updated: ${s.last_synced_count ?? 0}${err}
    `;
  } catch (err) {
    el.className = "subtitle status-banner status-stale";
    el.textContent = `Worker status unreachable: ${err.message}`;
  }
}

loadSchedulerStatus();
setInterval(loadSchedulerStatus, 30000);