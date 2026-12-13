"use strict";

let S = null;          // last state from Api.state()
let polling = null;    // progress timer while a run is going
const $ = (id) => document.getElementById(id);
const api = () => window.pywebview.api;

function T(key, values) {
  let text = (S && S.texts[key]) || key;
  for (const [name, value] of Object.entries(values || {})) text = text.split("{" + name + "}").join(value);
  return text;
}

function noun(count) {
  if (S.lang !== "ru") return count === 1 ? "instrument" : "instruments";
  const tail = count % 100, last = count % 10;
  if (tail >= 11 && tail <= 14) return "инструментов";
  return last === 1 ? "инструмент" : last >= 2 && last <= 4 ? "инструмента" : "инструментов";
}

function applyTexts() {
  document.documentElement.lang = S.lang;
  document.title = S.texts.app_title;
  for (const el of document.querySelectorAll("[data-t]")) el.textContent = S.texts[el.dataset.t];
}

function show(screen) {
  $("loading").classList.add("hidden");
  for (const id of ["setup", "running", "paused", "finished"]) $(id).classList.toggle("hidden", id !== screen);
}

function renderSetup() {
  $("kontakt-status").classList.toggle("ok", S.kontakt.found);
  $("kontakt-label").textContent = S.kontakt.label;
  $("kontakt-label").title = S.kontakt.path || "";
  $("kontakt-change").textContent = S.kontakt.found ? T("change") : T("choose");
  $("reaper-status").classList.toggle("ok", S.reaper.found);
  $("reaper-label").textContent = S.reaper.found
    ? T("reaper") + (S.reaper.running ? " · " + T("reaper_open") : "")
    : T("reaper_missing");
  $("reaper-label").title = S.reaper.path || "";
  $("reaper-change").textContent = S.reaper.found ? T("change") : T("choose");

  const total = S.libraries.reduce((sum, lib) => sum + lib.count, 0);
  $("libraries-title").textContent = T("libraries") + (S.libraries.length ? " · " + S.libraries.length + " · " + total : "");
  const search = $("library-search");
  search.classList.toggle("hidden", S.libraries.length <= 10);
  search.placeholder = T("search");
  const needle = search.value.trim().toLowerCase();
  const list = $("libraries");
  list.replaceChildren();
  for (const lib of S.libraries.filter((item) => !needle || item.name.toLowerCase().includes(needle))) {
    const row = document.createElement("label");
    row.className = "library";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = lib.selected;
    box.addEventListener("change", async () => { S = await api().set_library(lib.name, box.checked); render(); });
    const name = document.createElement("span");
    name.className = "name";
    name.textContent = lib.name;
    const count = document.createElement("span");
    const complete = lib.ready === lib.count;
    count.className = "count" + (complete ? " ready" : "");
    count.textContent = complete ? T("library_ready") : T("library_count", { count: lib.count, instruments: noun(lib.count) });
    row.append(box, name, count);
    list.append(row);
  }

  const ready = S.kontakt.found && S.reaper.found;
  $("estimate").textContent = S.estimate || (ready && S.libraries.length ? T("nothing_to_do") : "");
  $("add").disabled = !ready || !S.estimate;
  $("autoupdate").checked = S.autoupdate;
  const error = S.error || (S.job.phase === "error" ? S.job.message : null);
  $("error").textContent = error || "";
  $("error").classList.toggle("hidden", !error);
}

function renderRunning(job) {
  $("done").textContent = job.done;
  $("total").textContent = job.total;
  $("bar-fill").style.width = (job.total ? (100 * job.done) / job.total : 0) + "%";
  let eta = "";
  if (job.done === 0 && !job.current) eta = T("starting");
  else if (job.done > 0 && job.eta_minutes !== null && job.eta_minutes <= 1) eta = T("almost");
  else if (job.eta_text) eta = job.eta_text;
  $("eta").textContent = eta;
  $("current").textContent = job.current || "";
  const box = $("library-progress");
  box.replaceChildren();
  for (const lib of job.libraries) {
    const row = document.createElement("div");
    row.className = lib.done === lib.total ? "complete" : lib.done > 0 ? "active" : "";
    const name = document.createElement("span");
    name.textContent = lib.name;
    const count = document.createElement("span");
    count.textContent = lib.done + " / " + lib.total;
    row.append(name, count);
    box.append(row);
  }
}

function renderPaused(job) {
  $("paused-done").textContent = job.done;
  $("paused-total").textContent = job.total;
  $("paused-fill").style.width = (job.total ? (100 * job.done) / job.total : 0) + "%";
}

function renderFinished(job) {
  const ready = S.libraries.filter((lib) => lib.selected).reduce((sum, lib) => sum + lib.ready, 0);
  $("summary").textContent = T("done_summary", { count: ready, instruments: noun(ready) });
  const steps = [job.reaper_running ? T("step_restart") : T("step_open"), T("step_search"), T("step_insert")];
  $("steps").replaceChildren(...steps.map((text) => Object.assign(document.createElement("li"), { textContent: text })));
  if (job.folders === "reaper-running") {
    $("steps").append(Object.assign(document.createElement("li"), { textContent: T("folders_later") }));
  }
  $("failures").classList.toggle("hidden", job.failed.length === 0);
  $("failures-title").textContent = T("failed", { count: job.failed.length });
  $("failures-list").replaceChildren(
    ...job.failed.map(([key, reason]) => Object.assign(document.createElement("li"), { textContent: key + " — " + reason }))
  );
}

function render() {
  const job = S.job;
  $("modal").classList.toggle("hidden", !job.close_requested);
  if (job.phase === "running") { show("running"); renderRunning(job); startPolling(); }
  else if (job.phase === "paused") { show("paused"); renderPaused(job); }
  else if (job.phase === "done") { show("finished"); renderFinished(job); }
  else { show("setup"); renderSetup(); }
}

async function refresh() {
  S = await api().state();
  applyTexts();
  render();
}

function startPolling() {
  if (!polling) polling = setInterval(poll, 500);
}

async function poll() {
  const job = await api().progress();
  S.job = job;
  $("modal").classList.toggle("hidden", !job.close_requested);
  if (job.phase === "running") { renderRunning(job); return; }
  clearInterval(polling);
  polling = null;
  await refresh();
}

async function start() {
  S.job = await api().start();
  render();
}

function wire() {
  $("add").addEventListener("click", start);
  $("resume").addEventListener("click", start);
  $("pause").addEventListener("click", async () => { S.job = await api().pause(); });
  $("minimize").addEventListener("click", () => api().minimize());
  $("kontakt-change").addEventListener("click", async () => { S = await api().choose_kontakt(); render(); });
  $("reaper-change").addEventListener("click", async () => { S = await api().choose_reaper(); render(); });
  $("autoupdate").addEventListener("change", async (event) => { S = await api().set_autoupdate(event.target.checked); render(); });
  $("select-all").addEventListener("click", async () => { S = await api().set_all_libraries(true); render(); });
  $("select-none").addEventListener("click", async () => { S = await api().set_all_libraries(false); render(); });
  $("library-search").addEventListener("input", () => renderSetup());
  $("stop-close").addEventListener("click", () => api().close(true));
  $("keep-going").addEventListener("click", async () => { await api().close(false); $("modal").classList.add("hidden"); });
  $("paused-close").addEventListener("click", () => api().close(true));
  $("finished-close").addEventListener("click", () => api().close(true));
}

wire();
window.addEventListener("pywebviewready", refresh);
