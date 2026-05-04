/* State */
let participants = [];
let deleteTarget = null;

/* Bootstrap */
(async function boot() {
  await loadParticipants();
  bindEvents();
})();

function bindEvents() {
  document.getElementById("addParticipantBtn").addEventListener("click", addParticipant);
  document.getElementById("participantName").addEventListener("keydown", (e) => {
    if (e.key === "Enter") addParticipant();
  });
  document.getElementById("refreshBtn").addEventListener("click", loadParticipants);
  document.getElementById("mergeBtn").addEventListener("click", mergeFiles);
  document.getElementById("confirmCancel").addEventListener("click", hideConfirm);
  document.getElementById("confirmOk").addEventListener("click", confirmDelete);
  document.getElementById("confirmOverlay").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) hideConfirm();
  });
}

/* Load Participants */
async function loadParticipants() {
  try {
    const res = await fetch("/api/study/participants");
    participants = await res.json();
  } catch {
    participants = [];
  }
  renderParticipants();
  renderMergeChecklist();
}

/* Add Participant */
async function addParticipant() {
  const input = document.getElementById("participantName");
  const name = input.value.trim();
  if (!name) return;

  const fb = document.getElementById("addFeedback");
  try {
    const res = await fetch("/api/study/participants", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    const data = await res.json();
    if (!res.ok) {
      showFeedback(fb, data.error || "Failed to create", "danger");
      return;
    }
    const link = buildStudyLink(data.name);
    showFeedback(fb, `Created <strong>${data.name}</strong> — <a href="${link}" target="_blank">${link}</a>`, "success");
    input.value = "";
    await loadParticipants();
  } catch (err) {
    showFeedback(fb, "Network error: " + err.message, "danger");
  }
}

/* Render Participants */
function renderParticipants() {
  const container = document.getElementById("participantTable");
  const empty = document.getElementById("emptyParticipants");
  const count = document.getElementById("participantCount");

  count.textContent = `${participants.length} participant${participants.length !== 1 ? "s" : ""}`;

  if (!participants.length) {
    container.style.display = "none";
    empty.style.display = "";
    return;
  }

  container.style.display = "";
  empty.style.display = "none";

  let html = `<div class="table-wrap" style="margin-top:12px">
    <table>
      <thead><tr>
        <th>Name</th>
        <th>Games</th>
        <th>Feedback</th>
        <th>Last Updated</th>
        <th>Study Link</th>
        <th>Actions</th>
      </tr></thead>
      <tbody>`;

  for (const p of participants) {
    const link = buildStudyLink(p.name);
    const updated = p.last_updated
      ? new Date(p.last_updated).toLocaleDateString() + " " + new Date(p.last_updated).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : "—";
    const statusBadge = p.game_count > 0
      ? `<span class="badge badge-win">${p.feedback_count}/${p.game_count}</span>`
      : `<span class="badge badge-draw">Pending</span>`;

    html += `<tr>
      <td><strong>${p.name}</strong></td>
      <td>${p.game_count}</td>
      <td>${statusBadge}</td>
      <td style="color:var(--muted)">${updated}</td>
      <td>
        <div class="study-link-cell">
          <code class="study-link-code">${link}</code>
          <button class="btn-copy" onclick="copyLink('${link}', this)" title="Copy link">📋</button>
        </div>
      </td>
      <td>
        <button class="game-remove" onclick="showDeleteConfirm('${p.name}')" title="Delete participant">×</button>
      </td>
    </tr>`;
  }

  html += `</tbody></table></div>`;
  container.innerHTML = html;
}

/* Merge Checklist */
function renderMergeChecklist() {
  const container = document.getElementById("mergeChecklist");
  const empty = document.getElementById("emptyMerge");
  const mergeBtn = document.getElementById("mergeBtn");

  if (participants.length < 2) {
    container.style.display = "none";
    empty.style.display = "";
    mergeBtn.disabled = true;
    return;
  }

  container.style.display = "";
  empty.style.display = "none";

  let html = "";
  for (const p of participants) {
    html += `<label class="merge-check-item">
      <input type="checkbox" class="merge-cb" value="${p.filename}" data-games="${p.game_count}">
      <span class="merge-check-label">
        <strong>${p.name}</strong>
        <span class="merge-check-detail">${p.filename} — ${p.game_count} games</span>
      </span>
    </label>`;
  }
  container.innerHTML = html;

  container.querySelectorAll(".merge-cb").forEach((cb) => {
    cb.addEventListener("change", updateMergeBtn);
  });
  updateMergeBtn();
}

function updateMergeBtn() {
  const checked = document.querySelectorAll(".merge-cb:checked");
  const btn = document.getElementById("mergeBtn");
  btn.disabled = checked.length < 2;
  const total = [...checked].reduce((s, cb) => s + parseInt(cb.dataset.games || 0), 0);
  btn.textContent = checked.length >= 2
    ? `🔀 Merge ${checked.length} Files (${total} games)`
    : "🔀 Merge Selected";
}

async function mergeFiles() {
  const checked = [...document.querySelectorAll(".merge-cb:checked")].map((cb) => cb.value);
  const output = document.getElementById("mergeOutput").value.trim();
  const fb = document.getElementById("mergeFeedback");

  if (checked.length < 2) {
    showFeedback(fb, "Select at least 2 files", "danger");
    return;
  }
  if (!output) {
    showFeedback(fb, "Enter an output filename", "danger");
    return;
  }

  const btn = document.getElementById("mergeBtn");
  btn.disabled = true;
  btn.textContent = "Merging…";

  try {
    const res = await fetch("/api/merge-files", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ files: checked, output }),
    });
    const data = await res.json();
    if (!res.ok) {
      showFeedback(fb, data.error || "Merge failed", "danger");
    } else {
      showFeedback(fb, `Merged ${data.game_count} games from ${data.participant_count} participants into <strong>${data.filename}</strong>`, "success");
      document.getElementById("mergeOutput").value = "";
    }
  } catch (err) {
    showFeedback(fb, "Network error: " + err.message, "danger");
  }

  updateMergeBtn();
}

/* Delete Participant */
function showDeleteConfirm(name) {
  deleteTarget = name;
  document.getElementById("confirmFileName").textContent = `human_${name}.json`;
  document.getElementById("confirmOverlay").style.display = "flex";
}

function hideConfirm() {
  document.getElementById("confirmOverlay").style.display = "none";
  deleteTarget = null;
}

async function confirmDelete() {
  if (!deleteTarget) return;
  const name = deleteTarget;
  hideConfirm();

  try {
    const res = await fetch("/api/study/participants", {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    await res.json();
    await loadParticipants();
  } catch {
    /* silent */
  }
}

/* Helpers */
function buildStudyLink(name) {
  return `${location.origin}/play?study=true&participant=${encodeURIComponent(name)}`;
}

function copyLink(link, btn) {
  navigator.clipboard.writeText(link).then(() => {
    const orig = btn.textContent;
    btn.textContent = "✅";
    setTimeout(() => (btn.textContent = orig), 1500);
  });
}

function showFeedback(el, html, type) {
  el.style.display = "";
  el.className = `study-feedback study-feedback-${type}`;
  el.innerHTML = html;
  setTimeout(() => (el.style.display = "none"), 6000);
}
