// Shared helpers for traveller and HR views
const api = async (method, url, body, isForm) => {
  const opt = { method, headers: {} };
  if (body !== undefined) {
    if (isForm) opt.body = body;
    else { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  }
  const r = await fetch(url, opt);
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (r.status === 401 && !url.endsWith("/api/login")) { location.href = "login.html"; throw new Error("login required"); }
  if (!r.ok) {
    const d = data && data.detail;
    const msg = typeof d === "string" ? d : d && d.message ? d.message + ": " + (d.issues || []).join("; ") : JSON.stringify(d || data);
    toast(msg); throw new Error(msg);
  }
  return data;
};
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const eur = (x) => (x ?? 0).toLocaleString("de-DE", { style: "currency", currency: "EUR" });
const dDE = (iso) => iso ? new Date(iso.length === 10 ? iso + "T00:00" : iso).toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" }) : "–";
const dtDE = (iso) => iso ? new Date(iso).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "–";
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => (t.style.display = "none"), 4000); }
const CAT = { transport: "Train / flight", accommodation: "Hotel", meal: "Meal", registration: "Registration fee", local_transport: "Local transport", other: "Other" };
const confBadge = (ev) => {
  if (!ev) return "";
  if (ev.source === "user") return '<span class="badge b-ok">you</span>';
  if (ev.confidence >= 0.9) return '<span class="badge b-ok">checked</span>';
  if (ev.confidence >= 0.6) return '<span class="badge">ok</span>';
  return '<span class="badge b-warn">check</span>';
};

// guideline citations (knowledge base)
const cites = (list) => (list || []).map((c) => `<span class="src cite" onclick="showSection('${esc(c.id)}')">§ ${esc(c.title.split(" > ").pop())}</span>`).join(" ");
async function showSection(id) {
  const s = await api("GET", "/api/kb/section/" + encodeURIComponent(id).replace(/%23/g, "%23"));
  $("#sec-title").textContent = s.title; $("#sec-doc").textContent = s.doc; $("#sec-text").textContent = s.text;
  $("#sec-dlg").showModal();
}

async function whoami(expectRole) {
  const me = await api("GET", "/api/me");
  if (expectRole && me.role !== expectRole && me.role !== "admin") { location.href = me.role === "hr" ? "hr.html" : "index.html"; }
  const el = document.getElementById("user");
  if (el) el.innerHTML = `${esc(me.display_name)} <a href="#" onclick="api('POST','/api/logout').then(()=>location.href='login.html');return false">sign out</a>`;
  return me;
}
