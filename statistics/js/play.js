// Client-side script for the Play vs AI page.

const urlParams = new URLSearchParams(window.location.search);
const STUDY_MODE = urlParams.get("study") === "true";
const PARTICIPANT_ID = urlParams.get("participant") || "";

const game = {
  sessionId: null,
  board: null,
  humanPlayer: 1,
  aiPlayer: 2,
  agentName: "",
  currentPlayer: 1,
  validMoves: [],
  ended: false,
  boardSize: 8,
  moveCount: 0,
  moveStartTime: null,
  thinking: false,
  studyGameNum: 0,
  pendingEndData: null,
};

/* Bootstrap */
document.addEventListener("DOMContentLoaded", async () => {
  if (STUDY_MODE) {
    const valid = await validateParticipant();
    if (!valid) return;
    setupStudyUI();
  } else {
    await loadAgents();
  }
  bindEvents();
});

async function validateParticipant() {
  if (!PARTICIPANT_ID) {
    showParticipantError("No participant ID provided. Please use a valid study link.");
    return false;
  }
  try {
    const res = await fetch("/api/study/participants");
    const participants = await res.json();
    const exists = participants.some((p) => p.name === PARTICIPANT_ID);
    if (!exists) {
      showParticipantError(
        `Participant "${PARTICIPANT_ID}" is not registered. Please contact the study administrator.`
      );
      return false;
    }
    return true;
  } catch {
    return true;
  }
}

function showParticipantError(msg) {
  const setup = document.getElementById("setupPanel");
  setup.innerHTML = `
    <div class="chart-box" style="text-align:center;padding:60px 20px">
      <div style="font-size:3rem;margin-bottom:16px">🚫</div>
      <h2 style="margin-bottom:12px">Access Denied</h2>
      <p style="color:var(--sub);font-size:0.95rem;max-width:480px;margin:0 auto 24px;line-height:1.6">${msg}</p>
      <a href="/study" class="btn btn-primary" style="text-decoration:none;display:inline-block">Go to Study Management</a>
    </div>`;
}

/* Load agents */
async function loadAgents() {
  let agents;
  try {
    const res = await fetch("/api/agents");
    agents = await res.json();
  } catch {
    agents = ["genetic_agent", "rhea_agent", "random_agent", "minimax_agent"];
  }
  const sel = document.getElementById("agentSelect");
  sel.innerHTML = "";
  agents.forEach((a) => sel.add(new Option(formatAgent(a), a)));
}

/* Study mode UI */
function setupStudyUI() {
  const title = document.querySelector(".header h1");
  title.textContent = "Othello AI — Study Mode";
  const sub = document.querySelector(".header-sub");
  sub.textContent = `Participant: ${PARTICIPANT_ID || "(anonymous)"}`;

  const agentGroup = document.getElementById("agentSelect").closest(".agent-select-group");
  agentGroup.style.display = "none";

  buildLikertScale("q-difficulty", 7);
  buildLikertScale("q-aggressiveness", 7);
  buildLikertScale("q-predictability", 7);
  buildLikertScale("q-intelligence", 7);
  buildLikertScale("q-enjoyment", 7);

  buildChoiceGroup("eos-preference", [
    { value: "game1", label: "Game 1 opponent" },
    { value: "game2", label: "Game 2 opponent" },
    { value: "no_preference", label: "No preference" },
  ]);
  buildChoiceGroup("eos-challenge", [
    { value: "game1", label: "Game 1 opponent" },
    { value: "game2", label: "Game 2 opponent" },
    { value: "about_same", label: "About the same" },
  ]);
}

function buildLikertScale(containerId, points) {
  const container = document.getElementById(containerId);
  container.innerHTML = "";
  for (let i = 1; i <= points; i++) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = i;
    btn.className = "btn btn-secondary";
    btn.style.cssText = "min-width:40px;padding:8px 0;flex:1;font-size:15px;font-weight:600";
    btn.dataset.value = i;
    btn.addEventListener("click", () => {
      container.querySelectorAll("button").forEach((b) => {
        b.style.background = "";
        b.style.color = "";
      });
      btn.style.background = "#3b82f6";
      btn.style.color = "#fff";
      container.dataset.selected = i;
    });
    container.appendChild(btn);
  }
}

function getLikertValue(containerId) {
  return parseInt(document.getElementById(containerId).dataset.selected || "0", 10);
}

function buildChoiceGroup(containerId, options) {
  const container = document.getElementById(containerId);
  container.innerHTML = "";
  options.forEach(({ value, label }) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = label;
    btn.className = "btn btn-secondary";
    btn.style.cssText = "padding:8px 16px;flex:1;font-size:14px;font-weight:500";
    btn.dataset.value = value;
    btn.addEventListener("click", () => {
      container.querySelectorAll("button").forEach((b) => {
        b.style.background = "";
        b.style.color = "";
      });
      btn.style.background = "#3b82f6";
      btn.style.color = "#fff";
      container.dataset.selected = value;
    });
    container.appendChild(btn);
  });
}

function getChoiceValue(containerId) {
  return document.getElementById(containerId).dataset.selected || "";
}

/* Events */
function bindEvents() {
  document.getElementById("startBtn").addEventListener("click", startGame);
  document.getElementById("newGameBtn").addEventListener("click", resetToSetup);
  document.getElementById("modalNewGame").addEventListener("click", () => {
    if (STUDY_MODE) {
      closeGameOver();
      showStudyQuestionnaire();
    } else {
      resetToSetup();
    }
  });
  document.getElementById("modalDashboard").addEventListener("click", () => {
    window.location.href = "/";
  });
  document.getElementById("gameOverOverlay").addEventListener("click", (e) => {
    if (STUDY_MODE) return;
    if (e.target === e.currentTarget) closeGameOver();
  });

  const feedbackBtn = document.getElementById("submitFeedbackBtn");
  if (feedbackBtn) feedbackBtn.addEventListener("click", submitStudyFeedback);

  const endOfStudyBtn = document.getElementById("submitEndOfStudyBtn");
  if (endOfStudyBtn) endOfStudyBtn.addEventListener("click", submitEndOfStudySurvey);
}

/* Start game */
async function startGame() {
  const agent = STUDY_MODE ? null : document.getElementById("agentSelect").value;
  const side = parseInt(document.getElementById("sideSelect").value, 10);

  const btn = document.getElementById("startBtn");
  btn.disabled = true;
  btn.textContent = "Starting…";

  try {
    const body = { human_player: side };
    if (STUDY_MODE) {
      body.study = true;
      body.participant_id = PARTICIPANT_ID;
      game.studyGameNum++;
    } else {
      body.agent = agent;
    }

    const res = await fetch("/api/play/new", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    game.sessionId = data.session_id;
    game.board = data.board;
    game.humanPlayer = data.human_player;
    game.aiPlayer = data.ai_player;
    game.agentName = data.agent_name;
    game.currentPlayer = data.current_player;
    game.validMoves = data.valid_moves || [];
    game.ended = data.ended;
    game.boardSize = data.board_size;
    game.moveCount = 0;
    game.thinking = false;

    document.getElementById("setupPanel").style.display = "none";
    document.getElementById("gameArea").style.display = "block";
    document.getElementById("newGameBtn").style.display = "none";

    setupPlayerInfo();
    renderBoard();
    updateScores(data.score);
    updateTurnBadge();
    clearMoveLog();

    if (data.ai_move) {
      logMove(game.aiPlayer, data.ai_move, "ai");
    }

    if (!game.ended && game.validMoves.length === 0) {
      setTimeout(() => autoPass(), 600);
    } else {
      game.moveStartTime = performance.now();
    }
  } catch (err) {
    alert("Failed to start game: " + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "▶ Start Game";
  }
}

/* Setup player labels */
function setupPlayerInfo() {
  const p1Name = document.getElementById("p1Name");
  const p2Name = document.getElementById("p2Name");
  const aiLabel = STUDY_MODE ? "AI Opponent" : formatAgent(game.agentName);

  if (game.humanPlayer === 1) {
    p1Name.textContent = "You (Black)";
    p2Name.textContent = aiLabel + " (White)";
  } else {
    p1Name.textContent = aiLabel + " (Black)";
    p2Name.textContent = "You (White)";
  }
}

/* Render board */
function renderBoard() {
  const container = document.getElementById("board");
  container.innerHTML = "";
  container.style.gridTemplateColumns = `repeat(${game.boardSize}, 1fr)`;

  for (let r = 0; r < game.boardSize; r++) {
    for (let c = 0; c < game.boardSize; c++) {
      const cell = document.createElement("div");
      cell.className = "play-cell";
      cell.dataset.row = r;
      cell.dataset.col = c;

      const val = game.board[r][c];
      if (val === 1) {
        cell.innerHTML = '<div class="play-piece play-piece-black"></div>';
      } else if (val === 2) {
        cell.innerHTML = '<div class="play-piece play-piece-white"></div>';
      }

      const isValid = game.validMoves.some((m) => m[0] === r && m[1] === c);
      if (isValid && !game.ended && !game.thinking) {
        cell.classList.add("play-cell-valid");
        cell.addEventListener("click", () => makeMove(r, c));
      }

      container.appendChild(cell);
    }
  }
}

/* Make human move */
async function makeMove(row, col) {
  if (game.ended || game.thinking) return;

  const timeTaken = (performance.now() - (game.moveStartTime || performance.now())) / 1000;

  // Apply the move locally so the board updates without waiting for the
  // server round-trip; the server's response will overwrite this in a moment.
  applyMoveLocal(game.board, row, col, game.humanPlayer);
  game.moveCount++;
  game.validMoves = [];
  game.thinking = true;
  logMove(game.humanPlayer, [row, col], "human");
  renderBoard();
  updateLocalScores();
  updateTurnBadge();

  try {
    const res = await fetch("/api/play/move", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: game.sessionId,
        row,
        col,
        time_taken: Math.round(timeTaken * 1000000) / 1000000,
      }),
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    if (data.ai_passed) {
      logEvent("AI passed (no valid moves)");
    }

    if (data.ai_move) {
      game.moveCount++;
      logMove(game.aiPlayer, data.ai_move, "ai");
    }

    if (data.human_must_pass) {
      logEvent("You must pass (no valid moves)");
    }

    // Replace the local guesses with whatever the server actually has.
    game.board = data.board;
    game.currentPlayer = data.current_player;
    game.validMoves = data.valid_moves || [];
    game.ended = data.ended;

    renderBoard();
    updateScores(data.score);
    updateTurnBadge();

    if (game.ended) {
      endGame(data);
    } else if (game.validMoves.length === 0 && !game.ended) {
      // Human still has no valid moves – auto-pass
      setTimeout(() => autoPass(), 600);
    } else {
      game.moveStartTime = performance.now();
    }
  } catch (err) {
    logEvent("Error: " + err.message);
  } finally {
    game.thinking = false;
    if (!game.ended) {
      renderBoard();
      updateTurnBadge();
    }
  }
}

/* Auto-pass when human has no valid moves */
async function autoPass() {
  if (game.ended || game.thinking) return;
  game.thinking = true;
  logEvent("You must pass (no valid moves) – passing automatically…");
  updateTurnBadge();
  renderBoard();

  try {
    const res = await fetch("/api/play/pass", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: game.sessionId }),
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    if (data.ai_move) {
      game.moveCount++;
      logMove(game.aiPlayer, data.ai_move, "ai");
    }

    game.board = data.board;
    game.currentPlayer = data.current_player;
    game.validMoves = data.valid_moves || [];
    game.ended = data.ended;

    renderBoard();
    updateScores(data.score);
    updateTurnBadge();

    if (game.ended) {
      endGame(data);
    } else if (game.validMoves.length === 0 && !game.ended) {
      setTimeout(() => autoPass(), 600);
    } else {
      game.moveStartTime = performance.now();
    }
  } catch (err) {
    logEvent("Error: " + err.message);
  } finally {
    game.thinking = false;
    if (!game.ended) {
      renderBoard();
      updateTurnBadge();
    }
  }
}

/* Client-side move execution for instant feedback */
const DIRECTIONS = [[-1,0],[1,0],[0,-1],[0,1],[-1,-1],[-1,1],[1,-1],[1,1]];

function applyMoveLocal(board, r, c, player) {
  const opponent = player === 1 ? 2 : 1;
  const size = board.length;
  board[r][c] = player;

  for (const [dr, dc] of DIRECTIONS) {
    let nr = r + dr, nc = c + dc;
    const toFlip = [];
    while (nr >= 0 && nr < size && nc >= 0 && nc < size && board[nr][nc] === opponent) {
      toFlip.push([nr, nc]);
      nr += dr;
      nc += dc;
    }
    if (toFlip.length > 0 && nr >= 0 && nr < size && nc >= 0 && nc < size && board[nr][nc] === player) {
      for (const [fr, fc] of toFlip) {
        board[fr][fc] = player;
      }
    }
  }
}

function updateLocalScores() {
  let p1 = 0, p2 = 0;
  for (const row of game.board) {
    for (const v of row) {
      if (v === 1) p1++;
      else if (v === 2) p2++;
    }
  }
  document.getElementById("p1Score").textContent = p1;
  document.getElementById("p2Score").textContent = p2;
}

/* Update scores */
function updateScores(score) {
  if (!score) return;
  document.getElementById("p1Score").textContent = score.player_1;
  document.getElementById("p2Score").textContent = score.player_2;
}

/* Update turn badge */
function updateTurnBadge() {
  const badge = document.getElementById("turnBadge");
  if (game.ended) {
    badge.textContent = "Game Over";
    badge.className = "play-turn-badge play-turn-ended";
  } else if (game.thinking) {
    badge.textContent = "🤔 AI Thinking…";
    badge.className = "play-turn-badge play-turn-ai";
  } else if (game.currentPlayer === game.humanPlayer) {
    badge.textContent = "Your Turn";
    badge.className = "play-turn-badge play-turn-human";
  } else {
    badge.textContent = "🤔 AI Thinking…";
    badge.className = "play-turn-badge play-turn-ai";
  }
}

/* Move log */
function clearMoveLog() {
  const log = document.getElementById("moveLog");
  log.innerHTML = '<div class="console-placeholder" style="padding:30px 0">Moves will appear here…</div>';
}

function logMove(player, pos, who) {
  const log = document.getElementById("moveLog");
  const ph = log.querySelector(".console-placeholder");
  if (ph) ph.remove();

  const line = document.createElement("div");
  line.className = "play-log-line";

  const disc = player === 1 ? "⚫" : "⚪";
  const label = who === "human" ? "You" : (STUDY_MODE ? "AI" : formatAgent(game.agentName));
  const coord = pos ? `(${pos[0]}, ${pos[1]})` : "pass";

  line.innerHTML = `<span class="play-log-num">#${game.moveCount}</span> ${disc} <strong>${label}</strong> → ${coord}`;
  log.appendChild(line);
  log.scrollTop = log.scrollHeight;
}

function logEvent(text) {
  const log = document.getElementById("moveLog");
  const ph = log.querySelector(".console-placeholder");
  if (ph) ph.remove();

  const line = document.createElement("div");
  line.className = "play-log-line play-log-event";
  line.textContent = text;
  log.appendChild(line);
  log.scrollTop = log.scrollHeight;
}

/* End game */
function endGame(data) {
  document.getElementById("newGameBtn").style.display = "block";
  game.pendingEndData = data;
  showGameOverModal(data);
}

function showStudyQuestionnaire() {
  ["q-difficulty", "q-aggressiveness", "q-predictability", "q-intelligence", "q-enjoyment"].forEach((id) => {
    const el = document.getElementById(id);
    delete el.dataset.selected;
    el.querySelectorAll("button").forEach((b) => {
      b.style.background = "";
      b.style.color = "";
    });
  });
  document.getElementById("q-style").value = "";
  document.getElementById("studyQuestionnaireOverlay").style.display = "flex";
}

async function submitStudyFeedback() {
  const difficulty = getLikertValue("q-difficulty");
  const aggressiveness = getLikertValue("q-aggressiveness");
  const predictability = getLikertValue("q-predictability");
  const intelligence = getLikertValue("q-intelligence");
  const enjoyment = getLikertValue("q-enjoyment");
  const styleDesc = document.getElementById("q-style").value.trim();

  if (!difficulty || !aggressiveness || !predictability || !intelligence || !enjoyment) {
    alert("Please answer all rating questions before submitting.");
    return;
  }
  if (!styleDesc) {
    alert("Please describe the AI's playing style before submitting.");
    return;
  }

  try {
    await fetch("/api/play/study/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: game.sessionId,
        difficulty,
        aggressiveness,
        predictability,
        intelligence,
        enjoyment,
        style_description: styleDesc,
      }),
    });
  } catch (err) {
    console.error("Failed to save feedback:", err);
  }

  document.getElementById("studyQuestionnaireOverlay").style.display = "none";

  if (game.studyGameNum >= 2) {
    showEndOfStudySurvey();
  } else {
    resetToSetup();
  }
}

/* End-of-study survey */

function showEndOfStudySurvey() {
  document.getElementById("eos-experience").value = "";
  ["eos-preference", "eos-challenge"].forEach((id) => {
    const el = document.getElementById(id);
    delete el.dataset.selected;
    el.querySelectorAll("button").forEach((b) => {
      b.style.background = "";
      b.style.color = "";
    });
  });
  document.getElementById("eos-differences").value = "";
  document.getElementById("eos-comments").value = "";
  document.getElementById("endOfStudyOverlay").style.display = "flex";
}

async function submitEndOfStudySurvey() {
  const experience = document.getElementById("eos-experience").value;
  const preference = getChoiceValue("eos-preference");
  const challenge = getChoiceValue("eos-challenge");
  const differences = document.getElementById("eos-differences").value.trim();
  const comments = document.getElementById("eos-comments").value.trim();

  if (!experience) {
    alert("Please select your Othello experience level.");
    return;
  }
  if (!preference) {
    alert("Please select which opponent you preferred.");
    return;
  }
  if (!challenge) {
    alert("Please select which opponent felt more challenging.");
    return;
  }
  if (!differences) {
    alert("Please describe any differences you noticed between the two opponents.");
    return;
  }

  try {
    await fetch("/api/play/study/end-survey", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        participant_id: PARTICIPANT_ID,
        experience,
        preference,
        challenge,
        differences,
        comments,
      }),
    });
  } catch (err) {
    console.error("Failed to save end-of-study survey:", err);
  }

  document.getElementById("endOfStudyOverlay").style.display = "none";
  document.getElementById("studyCompleteOverlay").style.display = "flex";
}

function showGameOverModal(data) {
  const fs = data.final_scores || data.score;
  const s1 = fs.player_1 ?? (fs ? fs[0] : 0);
  const s2 = fs.player_2 ?? (fs ? fs[1] : 0);

  const humanScore = game.humanPlayer === 1 ? s1 : s2;
  const aiScore = game.humanPlayer === 1 ? s2 : s1;

  const overlay = document.getElementById("gameOverOverlay");
  const icon = document.getElementById("gameOverIcon");
  const title = document.getElementById("gameOverTitle");
  const msg = document.getElementById("gameOverMsg");
  const scores = document.getElementById("gameOverScores");
  const aiLabel = STUDY_MODE ? "AI Opponent" : formatAgent(game.agentName);

  if (humanScore > aiScore) {
    icon.textContent = "🏆";
    title.textContent = "You Win!";
    msg.innerHTML = `Congratulations! You defeated <strong>${aiLabel}</strong>.`;
  } else if (humanScore < aiScore) {
    icon.textContent = "😔";
    title.textContent = "AI Wins";
    msg.innerHTML = `<strong>${aiLabel}</strong> won this round. Better luck next time!`;
  } else {
    icon.textContent = "🤝";
    title.textContent = "Draw!";
    msg.innerHTML = `You and <strong>${aiLabel}</strong> tied.`;
  }

  scores.innerHTML = `
    <div class="play-final-row">
      <div class="play-final-side">
        <span class="play-disc play-disc-black" style="width:20px;height:20px"></span>
        <span>Black</span>
        <strong>${s1}</strong>
      </div>
      <span class="play-final-dash">—</span>
      <div class="play-final-side">
        <strong>${s2}</strong>
        <span>White</span>
        <span class="play-disc play-disc-white" style="width:20px;height:20px"></span>
      </div>
    </div>
  `;

  if (STUDY_MODE) {
    document.getElementById("modalDashboard").style.display = "none";
    document.getElementById("modalNewGame").textContent = "📝 Continue to Survey";
  }

  const saveTarget = STUDY_MODE ? "rq4_study.json" : "game_data.json";
  logEvent(`Game over! Black ${s1} – ${s2} White. Data saved to ${saveTarget}.`);
  overlay.style.display = "flex";
}

function closeGameOver() {
  document.getElementById("gameOverOverlay").style.display = "none";
}

/* Reset to setup */
function resetToSetup() {
  document.getElementById("gameOverOverlay").style.display = "none";
  document.getElementById("gameArea").style.display = "none";
  document.getElementById("setupPanel").style.display = "block";
  game.sessionId = null;
  game.ended = false;
  game.thinking = false;
}

/* Helpers */
function formatAgent(name) {
  return name
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
