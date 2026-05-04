// Client-side script for the Game Runner page.

const state = {
  agents: [],
  games: [],
  running: false,
  runId: null,
  eventSource: null,
};

const vrunState = {
  active: false,
  completedGames: [],
  timeLimitP1: 0,
  timeLimitP2: 0,
};

/* Bootstrap */
document.addEventListener("DOMContentLoaded", async () => {
  await loadAgents();
  await loadDataFiles();
  bindEvents();
  renderQueue();
});

/* Load agents from API */
async function loadAgents() {
  try {
    const res = await fetch("/api/agents");
    state.agents = await res.json();
  } catch {
    state.agents = [
      "genetic_agent",
      "rhea_agent",
      "random_agent",
      "minimax_agent",
    ];
  }
  populateSelects();
}

function populateSelects() {
  const s1 = document.getElementById("agent1");
  const s2 = document.getElementById("agent2");
  [s1, s2].forEach((sel) => {
    sel.innerHTML = "";
    state.agents.forEach((a) => sel.add(new Option(formatAgent(a), a)));
  });
  if (state.agents.length >= 2) s2.selectedIndex = 1;
}

async function loadDataFiles() {
  try {
    const res = await fetch("/api/data-files");
    const files = await res.json();

    const sel = document.getElementById("targetFile");
    sel.innerHTML = '<option value="">New file (auto-name)</option>';
    files.forEach((f) => {
      const label = `${f.filename} (${f.game_count} games)`;
      sel.add(new Option(label, f.filename));
    });

    const clearSel = document.getElementById("clearDataFile");
    const prevVal = clearSel.value;
    clearSel.innerHTML = '<option value="">game_data.json (default)</option>';
    files.forEach((f) => {
      const label = `${f.filename} (${f.game_count} games)`;
      clearSel.add(new Option(label, f.filename));
    });
    if ([...clearSel.options].some((o) => o.value === prevVal)) {
      clearSel.value = prevVal;
    }
  } catch {
    /* non-critical — leave the default option */
  }
}

/* Event bindings */
function bindEvents() {
  document.getElementById("addGameBtn").addEventListener("click", addGame);
  document.getElementById("runBtn").addEventListener("click", runAll);
  document.getElementById("clearBtn").addEventListener("click", clearQueue);
  document.getElementById("clearDataBtn").addEventListener("click", showClearDataConfirm);
  document.getElementById("confirmCancel").addEventListener("click", hideClearDataConfirm);
  document.getElementById("confirmOk").addEventListener("click", clearDataConfirmed);
  document.getElementById("confirmOverlay").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) hideClearDataConfirm();
  });
}

/* Queue management */
function addGame() {
  if (state.running) return;
  const a1 = document.getElementById("agent1").value;
  const a2 = document.getElementById("agent2").value;
  const runsEl = document.getElementById("runsInput");
  const tlP1El = document.getElementById("timeLimitP1");
  const tlP2El = document.getElementById("timeLimitP2");
  const runs = Math.max(1, parseInt(runsEl.value, 10) || 1);

  function parseTL(el) {
    const raw = el.value.trim();
    if (raw === "") return 0;
    const val = parseFloat(raw);
    if (Number.isNaN(val) || val <= 0) {
      el.style.borderColor = "var(--danger)";
      el.style.boxShadow = "0 0 0 3px var(--danger-bg)";
      setTimeout(() => {
        el.style.borderColor = "";
        el.style.boxShadow = "";
      }, 1500);
      return null;
    }
    return val;
  }

  const timeLimitP1 = parseTL(tlP1El);
  if (timeLimitP1 === null) return;
  const timeLimitP2 = parseTL(tlP2El);
  if (timeLimitP2 === null) return;

  state.games.push({
    agent1: a1, agent2: a2, runs,
    time_limit_p1: timeLimitP1,
    time_limit_p2: timeLimitP2,
  });
  runsEl.value = 1;
  tlP1El.value = "";
  tlP2El.value = "";
  renderQueue();
}

function removeGame(idx) {
  if (state.running) return;
  state.games.splice(idx, 1);
  renderQueue();
}
/* expose to inline onclick */
window.removeGame = removeGame;

function clearQueue() {
  if (state.running) return;
  state.games = [];
  renderQueue();
}

function renderQueue() {
  const container = document.getElementById("gameQueue");
  const empty = document.getElementById("emptyQueue");
  const count = document.getElementById("queueCount");
  const runBtn = document.getElementById("runBtn");

  const entries = state.games.length;
  const totalGames = state.games.reduce((s, g) => s + g.runs, 0);
  count.textContent = entries === 0
    ? "0 games queued"
    : `${entries} matchup${entries !== 1 ? "s" : ""} — ${totalGames} total game${totalGames !== 1 ? "s" : ""}`;
  runBtn.disabled = entries === 0 || state.running;

  if (entries === 0) {
    container.style.display = "none";
    empty.style.display = "block";
    return;
  }

  container.style.display = "flex";
  empty.style.display = "none";

  container.innerHTML = state.games
    .map(
      (g, i) => `
    <div class="game-queue-item" id="game-item-${i}">
      <span class="game-num">#${i + 1}</span>
      <div class="game-matchup">
        <span class="game-agent agent-tag">${formatAgent(g.agent1)}</span>
        <span class="game-vs-sm">vs</span>
        <span class="game-agent agent-tag">${formatAgent(g.agent2)}</span>
      </div>
      <span class="runs-badge">×${g.runs}</span>
      ${g.time_limit_p1 > 0 || g.time_limit_p2 > 0
        ? `<span class="time-limit-badge">⏱ P1:${g.time_limit_p1 || "∞"}s · P2:${g.time_limit_p2 || "∞"}s</span>`
        : ""}
      <span class="game-status" id="game-status-${i}"></span>
      <button class="game-remove" onclick="removeGame(${i})" ${state.running ? "disabled" : ""} title="Remove">&times;</button>
    </div>`
    )
    .join("");
}

/* Run all games */
async function runAll() {
  if (state.games.length === 0 || state.running) return;

  state.running = true;
  lockUI(true);

  const vrun = document.getElementById("vrunToggle").checked;
  const consoleEl = document.getElementById("console");
  consoleEl.innerHTML = "";
  appendConsole("Starting run…", "info");

  /* Reset VRun state */
  vrunState.active = false;
  vrunState.completedGames = [];
  document.getElementById("vrunDisplay").style.display = "none";
  document.getElementById("vrunHistory").style.display = "none";

  /* Reset results table */
  document.getElementById("resultsSection").style.display = "none";
  document.getElementById("resultsBody").innerHTML = "";
  document.getElementById("resultsCount").textContent = "0 games completed";

  const statusEl = document.getElementById("consoleStatus");
  statusEl.textContent = "Running…";

  const indicator = document.getElementById("runIndicator");
  indicator.style.display = "flex";

  try {
    const targetFile = document.getElementById("targetFile").value || undefined;
    const res = await fetch("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ games: state.games, vrun, target_file: targetFile }),
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || "Server error");
    }

    const { run_id } = await res.json();
    state.runId = run_id;

    const es = new EventSource(`/api/stream/${run_id}`);
    state.eventSource = es;

    es.onmessage = (event) => {
      const data = JSON.parse(event.data);

      if (data.type === "game_start") {
        showVrunDisplay(data);
      } else if (data.type === "board_update") {
        updateVrunBoard(data);
      } else if (data.type === "game_end") {
        showVrunResult(data);
      } else if (data.type === "output") {
        appendConsole(data.text);
      } else if (data.type === "done") {
        es.close();
        state.eventSource = null;
        state.running = false;
        indicator.style.display = "none";

        if (data.code === 0) {
          const savedTo = data.target_file || "game_data.json";
          appendConsole("", "");
          appendConsole("✅  All games completed successfully!", "success");
          appendConsole(
            `Data saved to data/${savedTo} — select it on the Dashboard to see charts.`,
            "info"
          );
          statusEl.textContent = "Completed successfully";
          loadDataFiles();
        } else {
          appendConsole("", "");
          appendConsole(
            `❌  Process exited with code ${data.code}`,
            "error"
          );
          statusEl.textContent = "Failed";
        }
        finishVrun();
        lockUI(false);
      } else if (data.type === "error") {
        es.close();
        state.eventSource = null;
        state.running = false;
        indicator.style.display = "none";
        appendConsole(`❌  Error: ${data.text}`, "error");
        statusEl.textContent = "Error";
        finishVrun();
        lockUI(false);
      }
      /* heartbeat: do nothing */
    };

    es.onerror = () => {
      es.close();
      state.eventSource = null;
      if (state.running) {
        state.running = false;
        indicator.style.display = "none";
        appendConsole("", "");
        appendConsole("❌  Connection to server lost", "error");
        statusEl.textContent = "Connection lost";
        lockUI(false);
      }
    };
  } catch (err) {
    state.running = false;
    indicator.style.display = "none";
    appendConsole(`❌  ${err.message}`, "error");
    statusEl.textContent = "Error";
    lockUI(false);
  }
}

/* Console helpers */
function appendConsole(text, cls) {
  const consoleEl = document.getElementById("console");

  /* Remove placeholder on first real line */
  const ph = consoleEl.querySelector(".console-placeholder");
  if (ph) ph.remove();

  const line = document.createElement("div");
  line.className = "console-line";

  /* Auto-detect line type for colouring */
  if (cls) {
    line.classList.add(`cl-${cls}`);
  } else if (text.startsWith("=")) {
    line.classList.add("cl-separator");
  } else if (/Score:\s/.test(text)) {
    line.classList.add("cl-highlight");
  } else if (/✅/.test(text)) {
    line.classList.add("cl-success");
  } else if (/❌|ERROR|Traceback|Error/.test(text)) {
    line.classList.add("cl-error");
  } else if (/Matchup:/.test(text)) {
    line.classList.add("cl-matchup");
  } else if (/Game \d+\/\d+/.test(text)) {
    line.classList.add("cl-game");
  }

  line.textContent = text;
  consoleEl.appendChild(line);
  consoleEl.scrollTop = consoleEl.scrollHeight;
}

/* UI lock during a run */
function lockUI(locked) {
  document.getElementById("addGameBtn").disabled = locked;
  document.getElementById("clearBtn").disabled = locked;
  document.getElementById("runBtn").disabled = locked;
  document.getElementById("agent1").disabled = locked;
  document.getElementById("agent2").disabled = locked;
  document.getElementById("runsInput").disabled = locked;
  document.getElementById("timeLimitP1").disabled = locked;
  document.getElementById("timeLimitP2").disabled = locked;
  document.getElementById("targetFile").disabled = locked;

  /* Re-render queue to toggle remove buttons */
  if (!locked) renderQueue();
}

/* Clear Data (with confirmation) */
function showClearDataConfirm() {
  if (state.running) return;
  const file = document.getElementById("clearDataFile").value;
  const title = document.getElementById("confirmTitle");
  const fileSpan = document.getElementById("confirmFileName");
  if (file) {
    title.textContent = "Delete File?";
    fileSpan.textContent = file;
  } else {
    title.textContent = "Clear All Game Data?";
    fileSpan.textContent = "game_data.json";
  }
  document.getElementById("confirmOverlay").style.display = "flex";
}

function hideClearDataConfirm() {
  document.getElementById("confirmOverlay").style.display = "none";
}

async function clearDataConfirmed() {
  hideClearDataConfirm();
  const btn = document.getElementById("clearDataBtn");
  const file = document.getElementById("clearDataFile").value;
  btn.disabled = true;
  btn.textContent = "Clearing…";

  try {
    const body = file ? { file } : {};
    const res = await fetch("/api/clear-data", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (data.ok) {
      btn.textContent = "✅ Cleared!";
      await loadDataFiles();
      setTimeout(() => {
        btn.textContent = "🗑️ Clear Data";
        btn.disabled = false;
      }, 2000);
    } else {
      throw new Error(data.error || "Unknown error");
    }
  } catch (err) {
    btn.textContent = "❌ Failed";
    setTimeout(() => {
      btn.textContent = "🗑️ Clear Data";
      btn.disabled = false;
    }, 2000);
  }
}

/* VRun Visual Display */

function showVrunDisplay(data) {
  vrunState.active = true;

  const display = document.getElementById("vrunDisplay");
  display.style.display = "block";

  document.getElementById("vrunTitle").textContent =
    `🎮 Game ${data.game_num} / ${data.total_games}`;
  document.getElementById("vrunSubtitle").textContent =
    `${formatAgent(data.agent1)} (Black) vs ${formatAgent(data.agent2)} (White)`;

  document.getElementById("vrunP1Name").textContent = formatAgent(data.agent1);
  document.getElementById("vrunP2Name").textContent = formatAgent(data.agent2);
  document.getElementById("vrunP1Score").textContent = data.score.player_1;
  document.getElementById("vrunP2Score").textContent = data.score.player_2;

  const badge = document.getElementById("vrunTurnBadge");
  badge.textContent = "Starting…";
  badge.className = "play-turn-badge play-turn-ai";

  document.getElementById("vrunResult").style.display = "none";
  document.getElementById("vrunLive").style.display = "flex";

  /* Initialize timer display */
  const timerRow = document.getElementById("vrunTimerRow");
  const tlP1 = data.time_limit_p1 || 0;
  const tlP2 = data.time_limit_p2 || 0;
  vrunState.timeLimitP1 = tlP1;
  vrunState.timeLimitP2 = tlP2;

  if (tlP1 > 0 || tlP2 > 0) {
    timerRow.style.display = "flex";
    document.getElementById("vrunP1TimerLabel").textContent = formatAgent(data.agent1);
    document.getElementById("vrunP2TimerLabel").textContent = formatAgent(data.agent2);
    document.getElementById("vrunTimerLimitP1").textContent = tlP1 > 0 ? `${tlP1}s` : "∞";
    document.getElementById("vrunTimerLimitP2").textContent = tlP2 > 0 ? `${tlP2}s` : "∞";
    resetTimerDisplay(1);
    resetTimerDisplay(2);
  } else {
    timerRow.style.display = "none";
  }

  renderVrunBoard(data.board, null);

  display.scrollIntoView({ behavior: "smooth", block: "start" });
}

function updateVrunBoard(data) {
  renderVrunBoard(data.board, data.move);

  document.getElementById("vrunP1Score").textContent = data.score.player_1;
  document.getElementById("vrunP2Score").textContent = data.score.player_2;

  const badge = document.getElementById("vrunTurnBadge");
  badge.textContent = `Move #${data.move_count}`;
  badge.className = "play-turn-badge play-turn-ai";

  /* Update timer with last move time */
  if (data.move_time !== undefined && (vrunState.timeLimitP1 > 0 || vrunState.timeLimitP2 > 0)) {
    const limit = data.player === 1 ? vrunState.timeLimitP1 : vrunState.timeLimitP2;
    if (limit > 0) updateTimerDisplay(data.player, data.move_time, limit);
  }
}

function showVrunResult(data) {
  const p1 = data.score.player_1;
  const p2 = data.score.player_2;

  document.getElementById("vrunLive").style.display = "none";

  const badge = document.getElementById("vrunTurnBadge");
  badge.textContent = "Game Over";
  badge.className = "play-turn-badge play-turn-ended";

  const icon = document.getElementById("vrunResultIcon");
  const title = document.getElementById("vrunResultTitle");
  const scores = document.getElementById("vrunResultScores");
  const next = document.getElementById("vrunResultNext");

  if (data.winner === "draw") {
    icon.textContent = "🤝";
    title.textContent = "Draw!";
  } else {
    icon.textContent = "🏆";
    title.textContent = `${formatAgent(data.winner)} Wins!`;
  }

  scores.innerHTML = `
    <div class="play-final-row">
      <div class="play-final-side">
        <span class="play-disc play-disc-black" style="width:20px;height:20px"></span>
        <span style="color:#e2e8f0">${formatAgent(data.agent1)}</span>
        <strong style="color:#fff">${p1}</strong>
      </div>
      <span class="play-final-dash" style="color:#64748b">—</span>
      <div class="play-final-side">
        <strong style="color:#fff">${p2}</strong>
        <span style="color:#e2e8f0">${formatAgent(data.agent2)}</span>
        <span class="play-disc play-disc-white" style="width:20px;height:20px"></span>
      </div>
    </div>
  `;

  if (data.game_num < data.total_games) {
    next.textContent = "Next game starting…";
  } else {
    next.textContent = "All games completed!";
  }

  document.getElementById("vrunResult").style.display = "flex";

  vrunState.completedGames.push(data);
  renderVrunHistory();
  addResultRow(data);
}

function addResultRow(data) {
  const section = document.getElementById("resultsSection");
  section.style.display = "block";

  const tbody = document.getElementById("resultsBody");
  const p1 = data.score.player_1;
  const p2 = data.score.player_2;

  let badge, btext;
  if (data.winner === "draw") {
    badge = "badge-draw";
    btext = "Draw";
  } else {
    badge = "badge-win";
    btext = formatAgent(data.winner);
  }

  const row = document.createElement("tr");
  row.innerHTML = `
    <td><strong>#${data.game_num}</strong></td>
    <td>${formatAgent(data.agent1)}</td>
    <td>${formatAgent(data.agent2)}</td>
    <td><strong>${p1} — ${p2}</strong></td>
    <td><span class="badge ${badge}">${btext}</span></td>
    <td>${data.total_moves != null ? data.total_moves : "—"}</td>
    <td>${data.p1_avg_time != null ? (data.p1_avg_time * 1000).toFixed(0) + " ms" : "—"}</td>
    <td>${data.p2_avg_time != null ? (data.p2_avg_time * 1000).toFixed(0) + " ms" : "—"}</td>
  `;
  tbody.appendChild(row);

  const count = tbody.querySelectorAll("tr").length;
  document.getElementById("resultsCount").textContent =
    `${count} game${count !== 1 ? "s" : ""} completed`;

  section.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function finishVrun() {
  if (!vrunState.active) return;
  vrunState.active = false;

  document.getElementById("vrunLive").style.display = "none";
  const badge = document.getElementById("vrunTurnBadge");
  badge.textContent = "Finished";
  badge.className = "play-turn-badge play-turn-ended";
}

function renderVrunBoard(board, lastMove) {
  const container = document.getElementById("vrunBoard");
  const size = board.length;
  container.innerHTML = "";
  container.style.gridTemplateColumns = `repeat(${size}, 1fr)`;

  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      const cell = document.createElement("div");
      cell.className = "play-cell";

      if (lastMove && lastMove[0] === r && lastMove[1] === c) {
        cell.classList.add("vrun-last-move");
      }

      const val = board[r][c];
      if (val === 1) {
        cell.innerHTML = '<div class="play-piece play-piece-black"></div>';
      } else if (val === 2) {
        cell.innerHTML = '<div class="play-piece play-piece-white"></div>';
      }

      container.appendChild(cell);
    }
  }
}

function renderVrunHistory() {
  const container = document.getElementById("vrunHistory");
  const list = document.getElementById("vrunHistoryList");

  if (vrunState.completedGames.length === 0) {
    container.style.display = "none";
    return;
  }

  container.style.display = "block";

  list.innerHTML = vrunState.completedGames
    .map((g, i) => {
      const winBadge =
        g.winner === "draw"
          ? '<span class="badge badge-draw">Draw</span>'
          : `<span class="badge badge-win">${formatAgent(g.winner)}</span>`;

      return `
        <div class="vrun-history-item">
          <span class="vrun-history-num">#${i + 1}</span>
          <span class="vrun-history-agents">
            ${formatAgent(g.agent1)} vs ${formatAgent(g.agent2)}
          </span>
          <span class="vrun-history-score">${g.score.player_1} — ${g.score.player_2}</span>
          ${winBadge}
        </div>`;
    })
    .join("");
}

/* Timer helpers (per-move) */

function resetTimerDisplay(player) {
  const timeEl = document.getElementById(`vrunP${player}Time`);
  const clockEl = document.getElementById(`vrunP${player}Timer`);
  const barEl = document.getElementById(`vrunP${player}Bar`);

  timeEl.textContent = "—";
  barEl.style.width = "0%";

  clockEl.classList.remove("timer-active", "timer-warning", "timer-critical", "timer-expired");
  barEl.classList.remove("bar-warning", "bar-critical");
}

function updateTimerDisplay(player, moveTime, limit) {
  const timeEl = document.getElementById(`vrunP${player}Time`);
  const clockEl = document.getElementById(`vrunP${player}Timer`);
  const barEl = document.getElementById(`vrunP${player}Bar`);

  timeEl.textContent = `${moveTime.toFixed(2)}s`;

  const pct = limit > 0 ? (moveTime / limit) * 100 : 0;
  barEl.style.width = `${Math.min(100, pct)}%`;

  clockEl.classList.remove("timer-active", "timer-warning", "timer-critical", "timer-expired");
  barEl.classList.remove("bar-warning", "bar-critical");

  if (moveTime > limit) {
    clockEl.classList.add("timer-expired");
    barEl.classList.add("bar-critical");
  } else if (pct >= 90) {
    clockEl.classList.add("timer-critical");
    barEl.classList.add("bar-critical");
  } else if (pct >= 75) {
    clockEl.classList.add("timer-warning");
    barEl.classList.add("bar-warning");
  } else {
    clockEl.classList.add("timer-active");
  }
}

/* Helpers */
function formatAgent(name) {
  return name
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
