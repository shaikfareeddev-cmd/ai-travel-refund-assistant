// Traveller workflow: create case -> upload -> check -> answer -> review timeline -> submit
let C = null; // current case
const caseId = () => location.hash.slice(1);
const editable = () => C && (C.status === "draft" || C.status === "returned");

async function init() {
  await whoami("traveller");
  if (!caseId()) {
    const mine = await api("GET", "/api/cases");
    if (mine.length) $("#my-claims").innerHTML = '<p class="muted">Your claims:</p>' + mine.map((c) =>
      `<div><a href="#${c.id}" onclick="setTimeout(()=>location.reload())">${esc(c.destination)} · ${dDE(c.start)}</a> <span class="badge">${c.status}</span> ${eur(c.total)}</div>`).join("") + "<hr>";
  }
  api("GET", "/api/health").then((h) => {
    $("#mode").textContent = `${h.extraction_mode}${h.ollama ? " · LLM " + h.llm_model : " · LLM offline"}`;
    $("#mode").className = "badge " + (h.ollama ? "b-ok" : "b-warn");
  });
  if (caseId()) { try { C = await api("GET", "/api/cases/" + caseId()); render(); } catch { location.hash = ""; } }
}

$("#b-create").onclick = async () => {
  const app = { traveller: $("#t-traveller").value, destination: $("#t-destination").value, purpose: $("#t-purpose").value,
    planned_start: $("#t-start").value, planned_end: $("#t-end").value, private_extension_declared: $("#t-private").value === "true" };
  if (!app.traveller || !app.planned_start || !app.planned_end) return toast("Please fill in name and approved dates.");
  set(await api("POST", "/api/cases", app));
};
$("#b-demo").onclick = async () => { $("#b-demo").disabled = true; toast("Reading demo receipts…"); set(await api("POST", "/api/demo")); };

function set(c) { C = c; location.hash = c.id; render(); }
const ev = (name, detail = {}) => C && api("POST", `/api/cases/${C.id}/events`, { event: name, detail }).catch(() => {});

// ---------- upload ----------
const drop = $("#drop");
drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files); };
$("#file").onchange = (e) => upload(e.target.files);
async function upload(files) {
  if (!files.length || !editable()) return;
  const fd = new FormData(); [...files].forEach((f) => fd.append("files", f));
  $("#uploading").hidden = false;
  try { set(await api("POST", `/api/cases/${C.id}/receipts`, fd, true)); } finally { $("#uploading").hidden = true; $("#file").value = ""; }
}

// ---------- render ----------
function render() {
  const a = C.application;
  $("#trip-form").hidden = true; $("#my-claims").hidden = true; $("#trip-view").hidden = false; $("#work").hidden = false;
  $("#trip-view").innerHTML = `<b>${esc(a.traveller)}</b>${a.traveller.startsWith("P-") ? ' <span class="badge" title="Your name is stored separately">pseudonymised</span>' : ""} · ${esc(a.destination)} · ${esc(a.purpose)}<br>
    <span class="muted">Approved ${dDE(a.planned_start)} – ${dDE(a.planned_end)}</span>
    <span class="sp"></span> <a href="#" onclick="location.hash='';location.reload()">new claim</a>`;
  const st = { draft: ["Draft", ""], submitted: ["Submitted to HR", "b-info"], returned: ["Returned by HR", "b-warn"], reviewed: ["Checked by HR", "b-ok"] }[C.status];
  $("#status").innerHTML = `<span class="badge ${st[1]}">${st[0]}</span>`;
  renderReceipts(); renderQuestions(); renderTimeline(); renderClaim();
  document.querySelectorAll("#work input,#work select,#work button").forEach((el) => { if (!editable() && !el.dataset.always) el.disabled = true; });
}

const FIELDS = [
  ["category", "Type", "select"], ["vendor", "Issuer", "text"], ["amount", "Amount €", "number"],
  ["doc_date", "Date", "date"], ["start", "Start / check-in", "datetime-local"], ["end", "End / check-out", "datetime-local"],
  ["from_location", "From", "text"], ["to_location", "To", "text"], ["nights", "Nights", "number"],
];
const showFor = { transport: ["from_location", "to_location", "start", "end"], accommodation: ["start", "end", "nights"],
  local_transport: [], registration: [], meal: [], other: ["start", "end"] };

function renderReceipts() {
  const list = C.receipts;
  $("#rc-count").textContent = list.length ? `(${list.filter((r) => r.verified_by_traveller).length}/${list.length} confirmed)` : "";
  if (!list.length) { $("#receipts").innerHTML = '<p class="muted">No receipts yet.</p>'; return; }
  $("#receipts").innerHTML = list.map((r) => {
    const low = Object.entries(r.evidence).some(([k, e]) => !k.startsWith("_") && e.confidence < 0.6);
    const fields = FIELDS.filter(([k]) => ["category", "vendor", "amount", "doc_date"].includes(k) || (showFor[r.category] || []).includes(k));
    return `<div class="rcpt ${low && !r.verified_by_traveller ? "lowconf" : ""} " id="${r.id}">
      <div class="head"><b>${esc(r.filename)}</b>
        ${r.excluded ? '<span class="badge b-bad">excluded</span>' : ""}
        ${r.verified_by_traveller ? '<span class="badge b-ok">confirmed</span>' : `<button onclick="verify('${r.id}')">Looks right ✓</button>`}
        <button onclick="toggleText('${r.id}')" data-always="1">Show document text</button>
        <button onclick="removeR('${r.id}')">Remove</button></div>
      <div class="grid">${fields.map(([k, label, type]) => fieldInput(r, k, label, type)).join("")}
        ${r.category === "accommodation" ? `<label class="f">Breakfast included
          <select onchange="editR('${r.id}','meals_included',this.value)" disabled title="answer in the questions below">
          <option>${r.meals_included.breakfast === null ? "unknown" : r.meals_included.breakfast ? "yes" : "no"}</option></select></label>` : ""}
      </div>
      ${r.evidence._plausibility ? `<div class="issue warning">${esc(r.evidence._plausibility.note)}</div>` : ""}
      ${Object.keys(r.pii_masked || {}).length ? `<div class="muted">🔒 Personal data masked: ${Object.entries(r.pii_masked).map(([k, v]) => `${k.toLowerCase()} ×${v}`).join(", ")}</div>` : ""}
      <pre hidden id="txt-${r.id}">${esc(r.raw_text)}</pre>
      <div class="muted" style="margin-top:4px">read by: ${esc(r.extractor)}</div></div>`;
  }).join("");
}

function fieldInput(r, k, label, type) {
  const e = r.evidence[k]; let v = r[k];
  if (type === "datetime-local" && v) v = v.slice(0, 16);
  const low = e && e.confidence < 0.6 && !r.verified_by_traveller;
  const tip = e ? [e.snippet ? "found: " + e.snippet : "", e.note || ""].filter(Boolean).join(" · ") : "not found";
  let input;
  if (type === "select") input = `<select onchange="editR('${r.id}','${k}',this.value)">${Object.entries(CAT).map(([c, l]) => `<option value="${c}" ${c === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  else input = `<input type="${type}" ${type === "number" ? 'step="0.01"' : ""} value="${esc(v ?? "")}" onchange="editR('${r.id}','${k}',this.value)">`;
  return `<label class="f ${low ? "low" : ""}">${label} ${confBadge(e)}${input}<span class="ev" title="${esc(tip)}">${esc(tip)}</span></label>`;
}

async function editR(rid, field, value) { set(await api("PATCH", `/api/cases/${C.id}/receipts/${rid}`, { field, value: value === "" ? null : value })); }
async function verify(rid) { set(await api("POST", `/api/cases/${C.id}/receipts/${rid}/verify`)); }
async function removeR(rid) { if (confirm("Remove this receipt?")) set(await api("DELETE", `/api/cases/${C.id}/receipts/${rid}`)); }
function toggleText(rid) { const p = $("#txt-" + rid); p.hidden = !p.hidden; if (!p.hidden) ev("view_source", { receipt: rid }); }

// ---------- questions ----------
const editingQ = new Set();
function renderQuestions() {
  const qs = C.questions;
  const open = qs.filter((q) => q.answer === null).length;
  $("#q-count").textContent = qs.length ? `(${open} open)` : "";
  if (!qs.length) { $("#questions").innerHTML = '<p class="muted">Nothing to ask right now.</p>'; return; }
  $("#questions").innerHTML = qs.map((q) => {
    const done = q.answer !== null && !editingQ.has(q.id);
    return `<div class="q ${done ? "done" : ""}" id="${q.id}"><div><b>${esc(q.text)}</b></div>
      <div class="why">Why we ask: ${esc(q.reason)}</div>
      <div style="margin-top:6px">${done ? `Your answer: <b>${esc(fmtAnswer(q))}</b> <button onclick="editQ('${q.id}')">Change</button>` : qInput(q)}</div></div>`;
  }).join("");
}
function fmtAnswer(q) {
  const a = q.answer;
  if (q.kind === "meals") { const n = Object.entries(a || {}).flatMap(([d, m]) => Object.entries(m).filter(([, v]) => v).map(([k]) => `${k} ${d.slice(5)}`)); return n.length ? n.join(", ") : "no free meals"; }
  if (Array.isArray(a)) return a.length ? a.join(", ") : "none";
  if (a === true) return "Yes"; if (a === false) return "No";
  return String(a);
}
function editQ(id) { editingQ.add(id); renderQuestions(); }
function qInput(q) {
  const send = (expr) => `answer('${q.id}', ${expr})`;
  switch (q.kind) {
    case "choice": return q.options.map((o) => `<button onclick="${send(JSON.stringify(o).replace(/"/g, "&quot;"))}">${esc(o)}</button>`).join(" ");
    case "boolean": return `<button onclick="${send("true")}">Yes</button> <button onclick="${send("false")}">No</button>`;
    case "multi": return q.options.map((o) => o.match(/^\d/) ? `<label><input type="checkbox" value="${o}"> ${dDE(o)}</label>` : "").join(" ") +
      ` <button class="primary" onclick="answerMulti('${q.id}')">Save</button> <button onclick="${send("[]")}">${esc(q.options[q.options.length - 1])}</button>`;
    case "meals": return `<table class="meals"><tr><th></th><th>Breakfast</th><th>Lunch</th><th>Dinner</th></tr>${q.options.map((d) =>
      `<tr><td>${dDE(d)}</td>${["breakfast", "lunch", "dinner"].map((m) => `<td><input type="checkbox" data-d="${d}" data-m="${m}"
       ${q.answer && q.answer[d] && q.answer[d][m] ? "checked" : ""}></td>`).join("")}</tr>`).join("")}</table>
      <div class="muted">Hotel breakfast is handled separately – only tick meals you got for free elsewhere.</div>
      <button class="primary" onclick="answerMeals('${q.id}')">Save</button> <button onclick="${send("{}")}">No free meals</button>`;
    case "datetime": return `<input type="datetime-local" id="in-${q.id}"> <button class="primary" onclick="answerInput('${q.id}')">Save</button>`;
    default: return `<input type="${q.kind === "number" ? "number" : q.kind === "date" ? "date" : "text"}" step="0.01" id="in-${q.id}" value="${esc(q.options[0] || "")}">
      <button class="primary" onclick="answerInput('${q.id}')">Save</button>`;
  }
}
async function answer(id, value) { editingQ.delete(id); set(await api("POST", `/api/cases/${C.id}/answers`, { question_id: id, answer: value })); }
function answerInput(id) { const v = $("#in-" + id).value; if (!v) return toast("Please enter a value."); answer(id, v); }
function answerMulti(id) { answer(id, [...document.querySelectorAll(`#${id} input:checked`)].map((i) => i.value)); }
function answerMeals(id) {
  const out = {};
  document.querySelectorAll(`#${id} input[type=checkbox]`).forEach((i) => { if (i.checked) (out[i.dataset.d] ||= {})[i.dataset.m] = true; });
  answer(id, out);
}

// ---------- timeline ----------
function renderTimeline() {
  const f = C.facts;
  $("#f-dep").value = f.departure_time ? f.departure_time.slice(0, 16) : "";
  $("#f-ret").value = f.return_time ? f.return_time.slice(0, 16) : "";
  const days = [];
  if (f.departure_time && f.return_time) {
    for (let d = new Date(f.departure_time.slice(0, 10) + "T12:00"); d <= new Date(f.return_time.slice(0, 10) + "T12:00"); d.setDate(d.getDate() + 1))
      days.push(d.toISOString().slice(0, 10));
  }
  $("#days").innerHTML = days.length ? '<span class="muted">Days of the trip – tick private days:</span> ' + days.map((d) =>
    `<label class="badge"><input type="checkbox" class="day" value="${d}" ${f.private_days.includes(d) ? "checked" : ""} onchange="saveDays()"> ${dDE(d)}</label>`).join(" ") : "";
  const name = (id) => (C.receipts.find((r) => r.id === id) || {}).filename || id;
  $("#timeline").innerHTML = C.timeline.map((e) => `<li class="${e.kind}"><b>${dtDE(e.start)}${e.end && e.kind !== "business" ? " → " + dtDE(e.end) : ""}</b>
    ${esc(e.description)} ${e.origin === "user" ? '<span class="badge b-ok">you</span>' : ""}
    ${e.sources.map((s) => `<span class="src" onclick="document.getElementById('${s}').scrollIntoView({behavior:'smooth'})">${esc(name(s))}</span>`).join(" ")}</li>`).join("");
}
async function saveDays() {
  set(await api("PATCH", `/api/cases/${C.id}/days`, { private_days: [...document.querySelectorAll(".day:checked")].map((i) => i.value) }));
}
$("#b-times").onclick = async () => {
  set(await api("PATCH", `/api/cases/${C.id}/facts`, { departure_time: $("#f-dep").value || null, return_time: $("#f-ret").value || null }));
  toast("Times saved");
};

// ---------- claim ----------
function renderClaim() {
  const c = C.claim;
  const name = (id) => (C.receipts.find((r) => r.id === id) || {}).filename || id;
  $("#issues").innerHTML = c.issues.map((i) => `<div class="issue ${i.severity}"><b>${i.severity === "blocking" ? "To do" : i.severity === "warning" ? "Note" : "Info"}:</b> ${esc(i.message)}</div>`).join("");
  $("#lines").innerHTML = c.lines.map((l) => `<tr><td>${l.day ? dDE(l.day) : "–"}</td><td>${esc(l.description)}<div class="muted">${esc(l.category)}</div></td>
    <td>${esc(l.explanation)}<div class="muted">${cites(l.citations)} <code>${esc(l.rule_id)}</code> ${l.sources.map((s) => `<span class="src" onclick="document.getElementById('${s}').scrollIntoView({behavior:'smooth'})">${esc(name(s))}</span>`).join(" ")}</div></td>
    <td class="num">${eur(l.amount)}</td></tr>`).join("");
  $("#total").textContent = eur(c.total);
  $("#rules-version").textContent = "Rules: " + c.rules_version;
  $("#hrnotes").innerHTML = C.hr_notes.length ? `<div class="issue warning"><b>HR notes:</b> ${C.hr_notes.map(esc).join("<br>")}</div>` : "";
  const blocking = c.issues.some((i) => i.severity === "blocking");
  const unverified = C.receipts.some((r) => !r.verified_by_traveller && !r.excluded);
  $("#b-submit").disabled = !editable() || blocking || !C.receipts.length;
  $("#b-submit").title = blocking ? "Resolve the 'To do' items first" : "";
  $("#b-submit").textContent = unverified ? "Submit (some receipts not confirmed)" : "Submit to HR";
}
$("#b-submit").onclick = async () => { set(await api("POST", `/api/cases/${C.id}/submit`)); toast("Submitted. HR will check your claim."); };

$("#b-export").onclick = async () => {
  const data = await api("GET", `/api/cases/${C.id}/export`);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  a.download = `my-travel-claim-${C.id}.json`; a.click();
};
$("#b-delete").onclick = async () => {
  if (!confirm("Delete this claim and all stored data about it? This cannot be undone.")) return;
  await api("DELETE", `/api/cases/${C.id}`); location.hash = ""; location.reload();
};

async function kbAsk() {
  const q = $("#kb-q").value.trim(); if (!q) return;
  $("#kb-a").innerHTML = '<span class="muted">Searching the guidelines…</span>';
  const a = await api("POST", "/api/kb/ask", { question: q });
  ev("kb_ask", { mode: a.mode, n_sources: a.sources.length });
  const label = { generated: ["Answer from the guidelines", "b-ok"], extractive: ["Relevant guideline sections", "b-info"], abstain: ["Not covered", "b-warn"] }[a.mode];
  const body = esc(a.answer).replace(/\[(\d+)\]/g, (m, n) => { const s = a.sources.find((x) => x.n == n); return s ? `<sup class="src" onclick="showSection('${esc(s.id)}')">[${n}]</sup>` : ""; });
  $("#kb-a").innerHTML = `<span class="badge ${label[1]}">${label[0]}</span><p>${body}</p>` +
    (a.sources.length ? `<div class="muted">${a.mode === "abstain" ? "Possibly related:" : "Sources:"}</div>` + a.sources.map((s) =>
      `<div class="q done" style="opacity:1"><b><span class="src" onclick="showSection('${esc(s.id)}')">[${s.n}] ${esc(s.title)}</span></b><div class="why">${esc(s.doc)}</div><div style="font-size:13px">${esc(s.text.slice(0, 280))}${s.text.length > 280 ? "…" : ""}</div></div>`).join("") : "");
}
$("#kb-ask").onclick = kbAsk;
$("#kb-q").onkeydown = (e) => { if (e.key === "Enter") kbAsk(); };

init().catch(() => {});
