/* CertIFIED dashboard front-end — polls the local API, no frameworks. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

/* ----------------------------- utilities ---------------------------- */
async function api(path, options) {
  const res = await fetch(path, Object.assign(
    { headers: { "Content-Type": "application/json" } }, options || {}));
  if (!res.ok) {
    let detail = `${path} -> ${res.status}`;
    try {
      const body = await res.json();
      if (body.message) detail = body.message;
    } catch {}
    throw new Error(detail);
  }
  const ct = res.headers.get("Content-Type") || "";
  return ct.includes("json") ? res.json() : res.text();
}

function notify(message, kind = "ok") {
  const el = $("#notice");
  el.textContent = message;
  el.className = `notice ${kind}`;
  clearTimeout(notify._t);
  notify._t = setTimeout(() => el.classList.add("hidden"), 6000);
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

/* ------------------------------- status ----------------------------- */
let statusRequest = 0;
let controlPending = false;
let stopRequest = null;
async function refreshStatus() {
  const requestId = ++statusRequest;
  let s;
  try { s = await api("/api/status"); } catch { return; }
  if (requestId !== statusRequest) return;

  $("#st-total").textContent = s.total_sessions;
  const outcomes = {
    ok: s.successful_sessions, pending: s.pending_sessions + s.paused_sessions,
    running: s.running_sessions, fail: s.failed_sessions,
  };
  for (const [key, count] of Object.entries(outcomes)) {
    const share = s.total_sessions ? count / s.total_sessions : 0;
    $("#bar-" + key).style.width = Math.min(100, share * 100) + "%";
  }
  $("#chart-ok").textContent = outcomes.ok;
  $("#chart-running").textContent = outcomes.running;
  $("#batch-pct").textContent = (s.batch_progress_pct || 0) + "%";
  $("#st-ok").textContent = s.successful_sessions;
  $("#st-fail").textContent = s.failed_sessions;
  $("#st-pending").textContent = s.pending_sessions + s.paused_sessions;
  $("#st-certs").textContent = s.certificates_captured;
  $("#st-speed").textContent = s.speed_sessions_per_hour;
  $("#st-batch-name").textContent = s.current_batch || "—";
  $("#st-progress").style.width = (s.batch_progress_pct || 0) + "%";
  $("#st-batch-detail").textContent =
    `${s.batch_completed || 0} / ${s.batch_total || 0} sessions`;

  const pill = $("#engine-pill");
  pill.textContent = s.engine_state;
  pill.className = `pill pill-${s.engine_state === "running" ? "running"
    : s.engine_state === "paused" ? "paused"
    : s.engine_state === "stopped" ? "stopped" : "idle"}`;

  const pw = $("#pw-pill");
  pw.textContent = s.playwright && s.playwright.available
    ? "playwright ✓" : "playwright ✗";
  pw.className = `pill ${s.playwright && s.playwright.available
    ? "pill-ok" : "pill-bad"}`;
  pw.title = (s.playwright || {}).detail || "";

  const running = s.engine_state === "running";
  const paused = s.engine_state === "paused";
  $("#btn-start").disabled = controlPending || (!stopRequest && (running || paused));
  $("#btn-pause").disabled = !running;
  $("#btn-resume").disabled = !paused;
  $("#btn-stop").disabled = controlPending || !!stopRequest || !(running || paused);

  if (running || paused) await refreshSessions();
  if (running) await refreshLogs();
}

/* ------------------------------ sessions --------------------------- */
let sessionFilter = "all";

async function refreshSessions() {
  let rows;
  try { rows = await api("/api/sessions?limit=500"); } catch { return; }
  if (sessionFilter === "completed")
    rows = rows.filter((r) => r.status === "completed");
  else if (sessionFilter === "active")
    rows = rows.filter((r) => ["running", "pending", "paused"]
      .includes(r.status));
  else if (sessionFilter === "failed")
    rows = rows.filter((r) => r.status === "failed");
  const tbody = $("#sessions-table tbody");
  if (!rows.length) {
    tbody.innerHTML =
      '<tr><td colspan="10" class="empty-note">No sessions in this view — press Start.</td></tr>';
    return;
  }
  tbody.innerHTML = rows.map((r) => `
    <tr>
      <td title="${esc(r.session_id)}">${esc(shortId(r.session_id))}</td>
      <td>${esc(r.batch_id)}</td>
      <td>${esc(r.participant_name || "—")}<br/>
          <span class="muted">${esc(r.email || "")}</span></td>
      <td><span class="status-badge status-${esc(r.status)}">${esc(r.status)}</span></td>
      <td>${esc(r.current_stage || "—")}</td>
      <td>${r.duration_seconds ?? "—"}</td>
      <td>${r.retry_count ?? 0}</td>
      <td>${r.certificate_path
        ? `<a href="/api/cert-link?url=${encodeURIComponent(r.certificate_path)}"
             class="cert-link" data-path="${esc(r.certificate_path)}">view</a>`
        : "—"}</td>
      <td class="muted" title="${esc(r.last_error || "")}">${esc(
        (r.last_error || "").slice(0, 60)) || "—"}</td>
      <td>${r.resumable
        ? `<button class="btn-mini resume-btn" data-session="${esc(r.session_id)}"
             title="Open the course sign-in page; the participant signs in manually and the verified certificate is attached to this session">Resume session</button>`
        : ""}<button class="btn-mini diag-btn" data-session="${esc(r.session_id)}"
             title="Session diagnostics: where it got to, what happened, history, next check">Diagnose</button></td>
    </tr>`).join("");
  $$(".cert-link").forEach((a) => a.addEventListener("click", (ev) => {
    ev.preventDefault();
    openCertByPath(a.dataset.path);
  }));
  $$(".resume-btn").forEach((btn) => btn.addEventListener("click", () =>
    resumeSession(btn.dataset.session, btn)));
  $$(".diag-btn").forEach((btn) => btn.addEventListener("click", () =>
    showDiagnosis(btn.dataset.session)));
}

/* ----------------------------- diagnosis ---------------------------- */
async function showDiagnosis(sessionId) {
  if (!sessionId) return;
  const box = $("#diag-body");
  box.innerHTML = '<div class="empty-note">Loading diagnosis…</div>';
  $("#diag-title").textContent = "Diagnosis — " + shortId(sessionId);
  $("#diag-modal").classList.remove("hidden");
  try {
    const d = await api(`/api/sessions/${encodeURIComponent(sessionId)}/diagnosis`);
    renderDiagnosis(d);
    $("#diag-explain").onclick = async () => {
      $("#diag-explain").disabled = true;
      try {
        const r = await api(`/api/sessions/${encodeURIComponent(sessionId)}/diagnosis/explain`,
          { method: "POST", body: "{}" });
        renderDiagnosis({ ...d, cached_explanation: r.report,
          explanation_provider: r.provider,
          provider_status: r.provider_status, cached: r.cached });
        if (r.provider_status) notify(r.provider_status, "warn");
      } catch (e) { notify(e.message, "bad"); }
      finally { $("#diag-explain").disabled = false; }
    };
  } catch (e) {
    box.innerHTML = `<div class="empty-note">${esc(e.message)}</div>`;
  }
}

function renderDiagnosis(d) {
  const ev = d.evidence || {};
  const rep = d.cached_explanation || d.local || {};
  const stats = d.stats || {};
  const m = stats.matching || {};
  const catRows = Object.entries(stats.by_category || {})
    .map(([k, v]) => `<span class="diag-chip">${esc(k)}: ${v.attempts} attempts, ${v.recovered} recovered</span>`)
    .join("");
  $("#diag-body").innerHTML = `
    <div class="diag-grid">
      <div><b>Last confirmed stage</b><br/>${esc(ev.last_confirmed_stage ?? "unknown")}</div>
      <div><b>Outcome</b><br/>${esc(ev.status ?? "?")} · ${esc(ev.end_state ?? "?")}</div>
      <div><b>First unresolved failure</b><br/>${esc(ev.first_unresolved_failure ?? "none")}
        <span class="muted">(${esc(ev.failure_category ?? "none")})</span></div>
      <div><b>Elapsed</b><br/>${ev.elapsed_seconds ?? "—"}s
        ${ev.retry_recovered ? "· retry recovered" : ""}</div>
    </div>
    <div class="diag-report">
      <div class="diag-provider">provider: <b>${esc(d.explanation_provider || "local")}</b>
        ${d.cached ? '<span class="muted">(cached)</span>' : ""}
        ${d.provider_status ? `<span class="muted">— ${esc(d.provider_status)}</span>` : ""}</div>
      <p><b>Summary:</b> ${esc(rep.summary || "")}</p>
      <p><b>Possible cause:</b> ${esc(rep.possible_cause || "")}</p>
      <p><b>Next check:</b> ${esc(rep.next_check || "")}</p>
      <p class="muted">uncertainty: ${esc(rep.uncertainty || "?")} ·
        evidence: ${(rep.evidence_refs || []).map(esc).join(", ") || "—"}</p>
    </div>
    <div class="diag-evidence">
      <b>Evidence</b>
      ${(ev.evidence || []).map((e) =>
        `<div class="log-line"><span class="log-level">${esc(e.ref)}</span>
         <span class="muted">${esc(e.category)} @ ${esc(e.stage)}</span>
         <span>${esc(e.detail)}</span></div>`).join("") ||
        '<div class="empty-note">No evidence recorded.</div>'}
    </div>
    <div class="diag-stats">
      <b>History (${esc(stats.mode || "automatic")} mode, ${stats.total_attempts ?? 0} finished attempts)</b><br/>
      ${m.attempts !== undefined
        ? `<span class="diag-chip">matching: ${m.attempts} attempts, ${m.recovered} recovered</span>` : ""}
      ${catRows}
    </div>
    <button id="diag-explain" class="btn-mini">Explain with NVIDIA (optional)</button>`;
}

$("#diag-close").addEventListener("click",
  () => $("#diag-modal").classList.add("hidden"));
$("#diag-modal").addEventListener("click", (ev) => {
  if (ev.target.id === "diag-modal") $("#diag-modal").classList.add("hidden");
});

async function resumeSession(sessionId, btn) {
  if (!sessionId) return;
  if (btn) { btn.disabled = true; btn.textContent = "Resuming…"; }
  try {
    const res = await api("/api/resume-session", {
      method: "POST", body: JSON.stringify({ session_id: sessionId }),
    });
    notify(res.already_running
      ? "A resume attempt is already active for this session."
      : (res.message || "Resume started."), res.ok ? "ok" : "bad");
  } catch (err) {
    notify(err.message || "Resume failed", "bad");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Resume session"; }
    refreshStatus(); refreshSessions();
  }
}

function shortId(id) {
  if (!id) return "—";
  const parts = id.split("-");
  return parts.length > 2 ? parts.slice(-2).join("-") : id;
}

/* -------------------------------- logs ----------------------------- */
async function refreshLogs() {
  let rows;
  try { rows = await api("/api/logs?limit=120"); } catch { return; }
  $("#log-feed").innerHTML = rows.length
    ? rows.map((l) => `
      <div class="log-line">
        <span class="log-time">${esc((l.created_at || "").replace("T", " ").slice(0, 19))}</span>
        <span class="log-level log-level-${esc(l.level)}">${esc(l.level)}</span>
        <span>${esc(l.message)}${l.session_id
          ? ` <span class="muted">[${esc(shortId(l.session_id))}]</span>` : ""}</span>
      </div>`).join("")
    : '<div class="empty-note">No activity yet.</div>';
}

/* ------------------------------- errors ----------------------------- */
async function refreshErrors() {
  let rows;
  try { rows = await api("/api/errors?limit=50"); } catch { return; }
  const tbody = $("#errors-table tbody");
  tbody.innerHTML = rows.length
    ? rows.map((r) => `
      <tr>
        <td class="muted">${esc((r.created_at || "").replace("T", " "))}</td>
        <td>${esc(shortId(r.session_id))}</td>
        <td>${esc(r.stage || "—")}</td>
        <td>${esc(r.message)}</td>
        <td>${r.screenshot
          ? `<a href="#" class="shot-link" data-path="${esc(r.screenshot)}">screenshot</a>`
          : "—"}</td>
      </tr>`).join("")
    : '<tr><td colspan="5" class="empty-note">No errors recorded. 🎉</td></tr>';
  $$(".shot-link").forEach((a) => a.addEventListener("click", (ev) => {
    ev.preventDefault();
    showModal(a.dataset.path, { note: "Diagnostic screenshot" });
  }));
}

/* ---------------------------- certificates -------------------------- */
async function refreshCertificates() {
  let certs;
  try { certs = await api("/api/certificates"); } catch { return; }
  $("#cert-count").textContent = `${certs.length} captured`;
  const gal = $("#gallery");
  gal.innerHTML = certs.length
    ? certs.map((c) => `
      <div class="cert-card" data-url="${esc(c.url || "")}"
           data-path="${esc(c.image_path)}">
        ${isPdf(c.url)
          ? '<div class="cert-pdf-icon">PDF</div>'
          : `<img src="${esc(c.url || "")}" alt="certificate" loading="lazy" />`}
        <div class="cert-info">
          <b>${esc(c.participant_name || c.session_id)}</b>
          <span>${esc(c.batch_id || "")} · ${esc(c.week || "")} ${esc(c.year || "")}</span>
          <span>${esc((c.captured_at || "").replace("T", " "))}</span>
        </div>
      </div>`).join("")
    : '<div class="empty-note">No certificates captured yet.</div>';
  $$(".cert-card").forEach((card) =>
    card.addEventListener("click", () =>
      showModal(card.dataset.url || card.dataset.path,
        { meta: card.querySelector(".cert-info").textContent.trim() })));
}

/* ---------------------------- credentials --------------------------- */
async function refreshCredentials() {
  let rows;
  try { rows = await api("/api/credentials"); } catch { return; }
  const tbody = $("#credentials-table tbody");
  const count = $("#cred-count");
  if (count) {
    const captured = rows.filter((r) => r.captured).length;
    count.textContent =
      `${rows.length} credentials · ${captured} captured · ${rows.length - captured} never captured`;
  }
  if (!tbody) return;
  if (!rows.length) {
    tbody.innerHTML =
      '<tr><td colspan="7" class="empty-note">No credentials yet.</td></tr>';
    return;
  }
  tbody.innerHTML = rows.map((r) => `
    <tr>
      <td>${esc(r.full_name || "—")}</td>
      <td class="muted">${esc(r.email || "")}</td>
      <td><span class="status-badge status-${r.captured ? "completed" : "pending"}">${esc(r.label)}</span></td>
      <td>${r.sessions}</td>
      <td>${r.certificates}</td>
      <td>${r.reuse ? "yes" : "no"}</td>
      <td>${r.ml_success === null || r.ml_success === undefined
        ? "—"
        : (r.ml_success ? "yes" : "no") +
          (r.ml_confidence === null || r.ml_confidence === undefined
            ? "" : ` (${r.ml_confidence})`)}</td>
    </tr>`).join("");
}

async function openCertByPath(absPath) {
  // Build a served URL for a certificate stored under certificates/
  const marker = "certificates";
  const idx = absPath.replace(/\\/g, "/").indexOf(`/${marker}/`);
  const url = idx >= 0
    ? "/certificates/" + absPath.replace(/\\/g, "/").slice(idx + marker.length + 2)
    : absPath;
  showModal(url, {});
}

function isPdf(url) {
  return (url || "").toLowerCase().split("?")[0].endsWith(".pdf");
}

function showModal(url, opts = {}) {
  const media = $("#modal-media");
  if (isPdf(url)) {
    media.innerHTML = `<iframe src="${esc(url)}" title="certificate pdf"
      style="width:100%;height:60vh;border:0;border-radius:8px;background:#fff"></iframe>`;
  } else {
    media.innerHTML = `<img id="modal-img" src="${esc(url)}" alt="certificate" />`;
  }
  $("#modal-meta").innerHTML = opts.meta
    ? `<b>${esc(opts.meta)}</b>`
    : (opts.note ? esc(opts.note) : "");
  $("#modal-open").onclick = async () => {
    await api("/api/certificate/open", {
      method: "POST", body: JSON.stringify({ path: url }),
    });
  };
  $("#modal").classList.remove("hidden");
}

$("#modal-close").addEventListener("click",
  () => $("#modal").classList.add("hidden"));
$("#modal").addEventListener("click", (ev) => {
  if (ev.target.id === "modal") $("#modal").classList.add("hidden");
});

/* ------------------------------ controls --------------------------- */
$("#btn-start").addEventListener("click", async () => {
  if (controlPending) return;
  controlPending = true;
  const startButton = $("#btn-start");
  const originalLabel = startButton.textContent;
  startButton.disabled = true;
  startButton.textContent = "Starting…";
  startButton.setAttribute("aria-busy", "true");
  notify("Sending start request…");
  const body = {
    sessions: Number($("#cfg-sessions").value) || 5,
    interval_seconds: Number($("#cfg-interval").value) || 0,
    parallel: Math.min(10, Math.max(1, Number($("#cfg-parallel").value) || 1)),
    scenario: $("#cfg-scenario").value,
  };
  try {
    if (stopRequest || $("#engine-pill").textContent === "stopping") {
      startButton.textContent = "Restart queued…";
      notify("Start queued until the previous batch stops.");
      if (stopRequest) {
        const stopped = await stopRequest;
        if (!stopped.ok) throw new Error(stopped.message || "Stop failed");
      }
      while ((await api("/api/status")).engine_state === "stopping") {
        await new Promise(resolve => setTimeout(resolve, 300));
      }
      startButton.textContent = "Starting…";
    }
    const res = await api("/api/start", { method: "POST",
      body: JSON.stringify(body) });
    if (res.ok) {
      ++statusRequest;
      $("#engine-pill").textContent = "running";
      $("#engine-pill").className = "pill pill-running";
      $("#btn-stop").disabled = false;
    } else {
      startButton.disabled = false;
    }
    notify(res.ok
      ? `Batch ${res.batch_id} started with ${res.sessions} session(s).`
      : res.message || "Start failed", res.ok ? "ok" : "bad");
  } catch (err) {
    startButton.disabled = false;
    notify(err.message || "Could not start batch", "bad");
  } finally {
    controlPending = false;
    startButton.textContent = originalLabel;
    startButton.removeAttribute("aria-busy");
    await refreshStatus();
  }
});
$("#btn-pause").addEventListener("click", async () => {
  const res = await api("/api/pause", { method: "POST" });
  notify(res.ok ? "Paused." : res.message, res.ok ? "ok" : "bad");
  refreshStatus();
});
$("#btn-resume").addEventListener("click", async () => {
  const res = await api("/api/resume", { method: "POST" });
  notify(res.ok ? "Resumed." : res.message, res.ok ? "ok" : "bad");
  refreshStatus();
});
$("#btn-stop").addEventListener("click", async () => {
  if (controlPending || stopRequest) return;
  $("#btn-stop").disabled = true;
  $("#btn-start").disabled = false;
  stopRequest = api("/api/stop", { method: "POST" });
  try {
    const res = await stopRequest;
    if (res.ok) $("#engine-pill").textContent = "stopping";
    if (!controlPending) notify(res.ok ? "Stop requested." : res.message, res.ok ? "ok" : "bad");
  } catch (err) {
    notify(err.message || "Could not stop batch", "bad");
  } finally {
    stopRequest = null;
    await refreshStatus();
  }
});
$("#btn-retry").addEventListener("click", async () => {
  const res = await api("/api/retry", { method: "POST", body: "{}" });
  notify(`Requeued ${res.requeued} failed session(s).`, "ok");
  refreshStatus(); refreshSessions();
});
$("#btn-cleanup").addEventListener("click", async () => {
  try {
    const res = await api("/api/cleanup", { method: "POST", body: "{}" });
    notify("Cleanup done: failed loops requeued, errors cleared.", "ok");
  } catch (e) { notify(e.message, "bad"); }
  refreshStatus(); refreshSessions(); refreshErrors();
});
$$("#session-filter .chip").forEach((chip) =>
  chip.addEventListener("click", () => {
    $$("#session-filter .chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    sessionFilter = chip.dataset.filter;
    refreshSessions();
  }));

/* -------------------------------- tabs ----------------------------- */
$$(".tab").forEach((tab) => tab.addEventListener("click", () => {
  $$(".tab").forEach((t) => t.classList.remove("active"));
  $$(".tab-panel").forEach((p) => p.classList.remove("active"));
  tab.classList.add("active");
  $$(".tab").forEach((button) => button.removeAttribute("aria-current"));
  tab.setAttribute("aria-current", "page");
  const label = tab.lastChild.textContent.trim();
  $("#crumb").textContent = label;
  $("#page-title").textContent = tab.dataset.tab === "overview" ? "Session overview" : label;
  $(`#tab-${tab.dataset.tab}`).classList.add("active");
  if (tab.dataset.tab === "logs") refreshLogs();
  if (tab.dataset.tab === "errors") refreshErrors();
  if (tab.dataset.tab === "certificates") refreshCertificates();
  if (tab.dataset.tab === "credentials") refreshCredentials();
  if (tab.dataset.tab === "baseline") loadBaseline();
  if (tab.dataset.tab === "config") loadConfigForm();
}));

/* ------------------------------ exports ---------------------------- */
$$("[data-export]").forEach((btn) =>
  btn.addEventListener("click", async () => {
    const url = btn.dataset.export;
    const text = await api(url);
    const blob = new Blob([text],
      { type: url.endsWith(".csv") ? "text/csv" : "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = url.split("/").pop();
    a.click();
    URL.revokeObjectURL(a.href);
    notify(`Exported ${a.download}`, "ok");
  }));

/* ----------------------------- config form -------------------------- */
function setByPath(obj, path, value) {
  const parts = path.split(".");
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i += 1) {
    cur[parts[i]] = cur[parts[i]] || {};
    cur = cur[parts[i]];
  }
  cur[parts.at(-1)] = value;
}

async function loadConfigForm() {
  let cfg;
  try { cfg = await api("/api/config"); } catch { return; }
  $$("[data-cfg]").forEach((input) => {
    const parts = input.dataset.cfg.split(".");
    let v = cfg;
    for (const p of parts) v = (v || {})[p];
    if (input.type === "checkbox") input.checked = Boolean(v);
    else if (v !== undefined) input.value = v;
  });
}

$("#btn-save-config").addEventListener("click", async () => {
  const patch = {};
  $$("[data-cfg]").forEach((input) => {
    const value = input.type === "checkbox" ? input.checked : input.value;
    setByPath(patch, input.dataset.cfg,
      input.type === "number" ? Number(value) : value);
  });
  await api("/api/config", { method: "PUT", body: JSON.stringify(patch) });
  $("#cfg-sessions").value = patch.batch.sessions_per_batch;
  $("#cfg-interval").value = patch.batch.interval_seconds;
  if ($("#cfg-parallel")) $("#cfg-parallel").value = patch.batch.parallel || 1;
  $("#config-saved").textContent = "Saved ✓";
  setTimeout(() => { $("#config-saved").textContent = ""; }, 3000);
});

/* ------------------------------ baseline ---------------------------- */
async function loadBaseline() {
  try {
    const b = await api("/api/baseline");
    $("#baseline-view").textContent = b && b.stages && b.stages.length
      ? JSON.stringify(b, null, 2)
      : "No baseline saved yet — complete one successful session to create it.";
  } catch {
    $("#baseline-view").textContent = "Baseline unavailable.";
  }
}

/* ------------------------------- boot ------------------------------- */
async function boot() {
  try {
    const health = await api("/api/health");
    $("#health-line").textContent = `db: ${health.database}`;
  } catch { /* server still starting */ }
  await refreshStatus();
  await refreshSessions();
  await refreshLogs();
  await refreshErrors();
  await refreshCertificates();
  await refreshCredentials();
  setInterval(refreshStatus, 3000);
}
boot();
