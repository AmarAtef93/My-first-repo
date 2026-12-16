/* SGH Home Care — clinician phone app. Works offline: visits are kept on the phone, reports wait in an outbox
   and are sent as soon as there is a connection. Everything is cleared when the clinician signs out. */
"use strict";

const AR = {
  "Storage full or blocked. Report not saved.": "التخزين ممتلئ أو محظور. لم يتم حفظ التقرير.",
  "Sign in as the previous clinician to recover unsent reports.": "سجل الدخول بحساب الطبيب السابق لاستعادة التقارير غير المرسلة.",
  "Rejected reports": "تقارير مرفوضة",
  "Retry": "إعادة المحاولة",
  "Home Care": "الرعاية المنزلية", "Sign in": "تسجيل الدخول", "Staff ID": "رقم الموظف", "PIN": "الرقم السري",
  "Sign out": "تسجيل الخروج", "Today": "اليوم", "Upcoming": "القادمة", "Earlier": "السابقة", "Refresh": "تحديث",
  "No visits assigned to you.": "لا توجد زيارات مسندة إليك.", "To report": "للإبلاغ", "Reported": "تم الإبلاغ",
  "Waiting to send": "بانتظار الإرسال", "Not done": "لم تتم", "Done": "تمت", "Back": "رجوع", "Save report": "حفظ التقرير",
  "Visit": "الزيارة", "Patient": "المريض", "Mobile": "الموبايل", "District": "المنطقة", "Service": "الخدمة",
  "Visit #": "رقم الزيارة", "Notes from the coordinator": "ملاحظات المنسق", "Result": "النتيجة",
  "Arrived": "وقت الوصول", "Finished": "وقت الانتهاء", "Now": "الآن", "Procedures done": "الإجراءات المنفذة",
  "Vital signs (optional)": "العلامات الحيوية (اختياري)", "Blood pressure": "ضغط الدم", "Pulse": "النبض",
  "Temp °C": "الحرارة °م", "SpO2 %": "الأكسجين %", "Sugar": "السكر", "Payment": "الدفع", "Method": "الطريقة",
  "Amount collected (EGP)": "المبلغ المحصل (ج.م)", "Receipt number": "رقم الإيصال", "Reason": "السبب",
  "Notes": "ملاحظات", "Online": "متصل", "Offline: reports are kept on this phone": "غير متصل: التقارير محفوظة على الهاتف",
  "waiting to send": "بانتظار الإرسال", "Updated": "آخر تحديث", "Saved. It will be sent automatically.": "تم الحفظ وسيُرسل تلقائياً.",
  "Sent.": "تم الإرسال.", "Choose Done or Not done.": "اختر تمت أو لم تتم.", "Choose a reason.": "اختر سبباً.",
  "Enter the receipt number.": "أدخل رقم الإيصال.", "Cash": "نقداً", "Visa": "فيزا", "Insurance": "تأمين",
  "Company": "شركة", "Transfer": "تحويل", "Already reported from this phone.": "تم الإبلاغ عنها من هذا الهاتف.",
  "Patient not at home": "المريض غير موجود", "Patient refused service": "رفض المريض الخدمة",
  "Family postponed": "الأسرة أجّلت", "Patient admitted to hospital": "دخل المريض المستشفى",
  "Patient condition changed (needs ER)": "تغيرت حالة المريض (يحتاج طوارئ)", "Price not accepted": "السعر غير مقبول",
  "Weather or traffic delay": "تأخير بسبب الطقس أو المرور", "Other (note required)": "أخرى (مع ملاحظة)",
  "Please sign in again.": "يرجى تسجيل الدخول مرة أخرى.", "Staff ID or PIN is not correct.": "رقم الموظف أو الرقم السري غير صحيح.",
  "Too many wrong PINs. Try again in 15 minutes.": "محاولات خاطئة كثيرة. حاول بعد 15 دقيقة.",
  "Enter your staff ID and PIN.": "أدخل رقم الموظف والرقم السري.", "No connection. Try again when online.": "لا يوجد اتصال. حاول عند الاتصال.",
  "Your visits and reports stay on this phone until you sign out.": "تبقى زياراتك وتقاريرك على هذا الهاتف حتى تسجيل الخروج.",
  "Unsent reports will be lost. Sign out anyway?": "ستُفقد التقارير غير المرسلة. هل تريد الخروج؟",
};
const REASONS = ["Patient not at home", "Patient refused service", "Family postponed", "Patient admitted to hospital",
  "Patient condition changed (needs ER)", "Price not accepted", "Weather or traffic delay", "Other (note required)"];
const METHODS = ["Cash", "Visa", "Insurance", "Company", "Transfer"];
const SERVICE_COLORS = { physio: "#28a848", nursing: "#10a0d8", extended: "#0d9488", doctor: "#6366f1",
  lab: "#0c87b8", radiology: "#8b5cf6", emergency: "#dc2626" };

const S = {
  get(k, d) { try { const v = localStorage.getItem("hc_" + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("hc_" + k, JSON.stringify(v)); return true; } catch (e) { return false; } },
  clear() { Object.keys(localStorage).filter(k => k.startsWith("hc_") && k !== "hc_lang").forEach(k => localStorage.removeItem(k)); },
};
let lang = S.get("lang", "en");
const t = (s) => (lang === "ar" && AR[s]) ? AR[s] : s;
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const $ = (sel) => document.querySelector(sel);
const view = () => $("#view");
const today = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};
const nowHM = () => new Date().toTimeString().slice(0, 5);
const svc = (v) => (lang === "ar" && v.service_ar) ? v.service_ar : (v.service || "");
const uid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));

async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json" };
  const session = S.get("session", null);
  if (session) headers.Authorization = "Bearer " + session.token;
  let resp;
  try {
    resp = await fetch(path, { method: opts.method || "GET", headers, body: opts.body ? JSON.stringify(opts.body) : undefined, cache: "no-store" });
  } catch (e) { throw { offline: true, message: t("No connection. Try again when online.") }; }
  const data = await resp.json().catch(() => ({}));
  if (path !== "/api/login" && session?.token !== S.get("session", null)?.token) throw new Error("Session changed");
  if (resp.status === 401 && path !== "/api/login") { S.set("session", null); render(); throw { message: t("Please sign in again.") }; }
  if (!resp.ok) throw { message: t(data.error || ("Error " + resp.status)) };
  return data;
}

function applyLang() {
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  $("#lang").textContent = lang === "ar" ? "English" : "العربية";
  document.querySelectorAll("[data-t]").forEach(el => { el.textContent = t(el.dataset.t); });
}

function netBar() {
  const out = S.get("session", null) ? S.get("outbox", []).filter(r => !r.rejected) : [];
  const online = navigator.onLine;
  const el = $("#net");
  const upd = S.get("updated", "");
  el.className = "net" + (online ? "" : " off");
  el.textContent = (online ? t("Online") : t("Offline: reports are kept on this phone")) +
    (out.length ? `  ·  ${out.length} ${t("waiting to send")}` : "") + (upd ? `  ·  ${t("Updated")} ${upd}` : "");
  const s = S.get("session", null);
  $("#who").textContent = s ? `${s.name} · ${s.staff_id}` : "";
}

// ---- screens ---------------------------------------------------------------------------------------------------
function startSession(s) {
  const previous = S.get("last_sid", null);
  if (previous !== s.staff_id) {
    if (S.get("outbox", []).length || Object.keys(localStorage).some(k => k.startsWith("hc_draft_"))) {
      throw new Error(t("Sign in as the previous clinician to recover unsent reports."));
    }
    S.clear();
  }
  if (!S.set("last_sid", s.staff_id) || !S.set("session", s)) throw new Error(t("Storage full or blocked. Report not saved."));
}

function renderLogin(message) {
  view().oninput = null;
  view().innerHTML = `
    <div class="card login">
      <label for="sid">${t("Staff ID")}</label><input id="sid" inputmode="numeric" autocomplete="username" value="${esc(S.get("last_sid", ""))}">
      <label for="pin">${t("PIN")}</label><input id="pin" type="password" inputmode="numeric" autocomplete="current-password" maxlength="12">
      ${message ? `<div class="msg err">${esc(message)}</div>` : ""}
      <div class="actions"><button class="primary" id="go">${t("Sign in")}</button></div>
      <p class="small">${t("Your visits and reports stay on this phone until you sign out.")}</p>
    </div>`;
  $("#go").onclick = async () => {
    const sid = $("#sid").value.trim(), pin = $("#pin").value.trim();
    try {
      const s = await api("/api/login", { method: "POST", body: { staff_id: sid, pin } });
      startSession(s);
      await refresh(); render();
    } catch (e) { renderLogin(e.message); }
  };
}

function statusOf(v) {
  const out = S.get("outbox", []);
  if (out.some(r => r.rejected && r.request_id === v.request_id)) return ["nd", t("Rejected reports")];
  if (out.some(r => r.request_id === v.request_id)) return ["wait", t("Waiting to send")];
  const sent = S.get("sent", {});
  if (sent[v.request_id] || v.reported) return [sent[v.request_id] === "not_done" ? "nd" : "done", t("Reported")];
  return ["todo", t("To report")];
}

function renderList() {
  view().oninput = null;
  if (!S.get("session", null)) return renderLogin();
  const rejected = S.get("outbox", []).filter(r => r.rejected);
  const visits = S.get("visits", []);
  const d = today();
  const groups = [["Today", visits.filter(v => v.date === d)], ["Upcoming", visits.filter(v => v.date > d)],
                  ["Earlier", visits.filter(v => !v.date || v.date < d)]];
  let html = `<div class="actions" style="margin-top:0"><button id="ref">${t("Refresh")}</button><button id="out" class="danger">${t("Sign out")}</button></div>`;
  if (rejected.length) html += `<div class="msg err">${t("Rejected reports")}: ${rejected.map(r => esc(r.request_id)).join(", ")} <button id="retry">${t("Retry")}</button></div>`;
  if (!visits.length) html += `<div class="empty">${t("No visits assigned to you.")}</div>`;
  for (const [title, list] of groups) {
    if (!list.length) continue;
    html += `<h2>${t(title)} (${list.length})</h2>`;
    list.forEach((v) => {
      const [cls, label] = statusOf(v);
      html += `<button class="card visit" data-id="${esc(v.request_id)}">
        <div class="top"><span class="name">${esc(lang === "ar" && v.patient_name_ar ? v.patient_name_ar : v.patient_name)}</span>
          <span class="chip ${cls}">${esc(label)}</span></div>
        <div class="sub">${esc(v.date || "")} ${esc(v.time || "")} · ${esc(v.district || "")}</div>
        <div class="sub"><span class="dot" style="background:${SERVICE_COLORS[v.service_type] || "#999"}"></span>${esc(svc(v))}${v.schedule ? " · " + esc(v.schedule) : ""}</div>
      </button>`;
    });
  }
  view().innerHTML = html;
  view().querySelectorAll(".visit").forEach(b => b.onclick = () => renderVisit(b.dataset.id));
  if (rejected.length) $("#retry").onclick = async () => {
    await flush(true);
    renderList();
  };
  $("#ref").onclick = async () => { await refresh().catch(() => {}); renderList(); };
  $("#out").onclick = () => {
    if (S.get("outbox", []).length && !confirm(t("Unsent reports will be lost. Sign out anyway?"))) return;
    api("/api/logout", { method: "POST" }).catch(() => {});
    S.clear(); render();
  };
}

function renderVisit(id, message) {
  const v = S.get("visits", []).find(x => x.request_id === id);
  if (!v) { renderList(); return; }
  const rejected = S.get("outbox", []).find(r => r.rejected && r.request_id === id);
  const draft = S.get("draft_" + id, rejected || {});
  const already = !rejected && ["done", "nd"].includes(statusOf(v)[0]);
  const items = (v.items || []).map((it, i) => `<label class="check"><input type="checkbox" data-code="${esc(it.code)}" ${(!draft.procedures_done || draft.procedures_done.includes(it.code)) ? "checked" : ""}>
     <span>${esc(lang === "ar" && it.name_ar ? it.name_ar : it.name)}${it.qty > 1 ? " × " + esc(it.qty) : ""}</span></label>`).join("");
  const opt = (list, cur) => list.map(x => `<option value="${esc(x)}" ${x === cur ? "selected" : ""}>${esc(t(x))}</option>`).join("");
  const vit = draft.vitals || {};
  view().innerHTML = `
    <div class="actions" style="margin-top:0"><button id="back">${t("Back")}</button></div>
    <div class="card"><div class="facts">
      <span>${t("Patient")}</span><b>${esc(v.patient_name)}${v.patient_name_ar ? "<br>" + esc(v.patient_name_ar) : ""}</b>
      <span>${t("Mobile")}</span><span>${v.phone ? `<a class="call" href="tel:${esc(v.phone.split(/[\/, ]/)[0])}">${esc(v.phone)}</a>` : "—"}</span>
      <span>${t("District")}</span><span>${esc(v.district || "—")}</span>
      <span>${t("Visit")}</span><span>${esc(v.date || "")} ${esc(v.time || "")}</span>
      <span>${t("Service")}</span><span>${esc(svc(v))}</span>
      ${v.schedule ? `<span>${t("Visit #")}</span><span>${esc(v.schedule)}</span>` : ""}
      ${v.notes ? `<span>${t("Notes from the coordinator")}</span><span>${esc(v.notes)}</span>` : ""}
    </div></div>
    ${already ? `<div class="msg ok">${t("Already reported from this phone.")}</div>` : ""}
    <div class="card">
      <label>${t("Result")}</label>
      <div class="seg"><button id="st_done" type="button">${t("Done")}</button><button id="st_nd" type="button">${t("Not done")}</button></div>
      <div id="done_part">
        <div class="row"><div><label>${t("Arrived")}</label><input id="arr" type="time" value="${esc(draft.arrived_at || "")}"></div>
          <div><label>${t("Finished")}</label><input id="fin" type="time" value="${esc(draft.finished_at || "")}"></div></div>
        <div class="row" style="margin-top:6px"><button type="button" id="arr_now">${t("Arrived")}: ${t("Now")}</button><button type="button" id="fin_now">${t("Finished")}: ${t("Now")}</button></div>
        ${items ? `<label>${t("Procedures done")}</label>${items}` : ""}
        <label>${t("Vital signs (optional)")}</label>
        <div class="row"><input id="v_bp" placeholder="${t("Blood pressure")}" value="${esc(vit.bp || "")}"><input id="v_pulse" inputmode="numeric" placeholder="${t("Pulse")}" value="${esc(vit.pulse || "")}"></div>
        <div class="row" style="margin-top:8px"><input id="v_temp" inputmode="decimal" placeholder="${t("Temp °C")}" value="${esc(vit.temp || "")}">
          <input id="v_spo2" inputmode="numeric" placeholder="${t("SpO2 %")}" value="${esc(vit.spo2 || "")}"><input id="v_sugar" inputmode="numeric" placeholder="${t("Sugar")}" value="${esc(vit.sugar || "")}"></div>
        <label>${t("Payment")}</label>
        <div class="row"><select id="pm">${opt(METHODS, draft.payment_method || v.payment_method || "Cash")}</select>
          <input id="amt" inputmode="decimal" placeholder="${t("Amount collected (EGP)")}" value="${esc(draft.amount_collected ?? (v.amount || ""))}"></div>
        <label>${t("Receipt number")}</label><input id="rcpt" value="${esc(draft.receipt_number || v.receipt_number || "")}">
      </div>
      <div id="nd_part"><label>${t("Reason")}</label><select id="reason"><option value=""></option>${opt(REASONS, draft.not_done_reason)}</select></div>
      <label>${t("Notes")}</label><textarea id="notes">${esc(draft.notes || "")}</textarea>
      ${message ? `<div class="msg err">${esc(message)}</div>` : ""}
      <div class="actions"><button class="primary" id="save">${t("Save report")}</button></div>
    </div>`;
  let status = draft.status || "";
  const sync = () => {
    $("#st_done").className = status === "done" ? "on" : ""; $("#st_nd").className = status === "not_done" ? "on bad" : "";
    $("#done_part").style.display = status === "not_done" ? "none" : "";
    $("#nd_part").style.display = status === "not_done" ? "" : "none";
  };
  const collect = () => ({
    status, arrived_at: $("#arr").value, finished_at: $("#fin").value,
    procedures_done: [...view().querySelectorAll("input[data-code]")].filter(c => c.checked).map(c => c.dataset.code),
    vitals: { bp: $("#v_bp").value.trim(), pulse: $("#v_pulse").value.trim(), temp: $("#v_temp").value.trim(),
              spo2: $("#v_spo2").value.trim(), sugar: $("#v_sugar").value.trim() },
    payment_method: $("#pm").value, amount_collected: $("#amt").value.trim(), receipt_number: $("#rcpt").value.trim(),
    not_done_reason: $("#reason").value, notes: $("#notes").value.trim(),
  });
  const keepDraft = () => S.set("draft_" + id, collect());
  view().oninput = keepDraft;
  $("#st_done").onclick = () => { status = "done"; sync(); keepDraft(); };
  $("#st_nd").onclick = () => { status = "not_done"; sync(); keepDraft(); };
  $("#arr_now").onclick = () => { $("#arr").value = nowHM(); keepDraft(); };
  $("#fin_now").onclick = () => { $("#fin").value = nowHM(); keepDraft(); };
  $("#back").onclick = renderList;
  $("#save").onclick = () => {
    const r = collect();
    if (!r.status) return renderVisit(id, t("Choose Done or Not done."));
    if (r.status === "not_done" && !r.not_done_reason) return renderVisit(id, t("Choose a reason."));
    if (r.status === "done" && !r.receipt_number) return renderVisit(id, t("Enter the receipt number."));
    const out = S.get("outbox", []);
    const index = rejected ? out.findIndex(x => x.report_id === rejected.report_id) : -1;
    if (index >= 0) out.splice(index, 1);
    out.push({ ...r, report_id: uid(), request_id: id, written_at: new Date().toISOString() });
    if (!S.set("outbox", out)) return alert(t("Storage full or blocked. Report not saved."));
    $("#save").disabled = true;
    localStorage.removeItem("hc_draft_" + id);
    flush().finally(() => { renderList(); netBar(); });
  };
  sync();
}

// ---- sync ------------------------------------------------------------------------------------------------------
async function refresh() {
  const data = await api("/api/visits");
  S.set("visits", data.visits || []);
  S.set("updated", new Date().toTimeString().slice(0, 5));
  netBar();
}

let flushing = false;
async function flush(retry = false) {
  const out = S.get("outbox", []).filter(r => retry ? r.rejected : !r.rejected).slice(0, 100);
  if (!out.length || flushing || !S.get("session", null)) return;
  flushing = true;
  try {
    const res = await api("/api/reports", { method: "POST", body: { reports: out } });
    const done = new Set(res.accepted || []);
    const refused = new Set(res.refused || []);
    const sent = S.get("sent", {});
    out.filter(r => (res.accepted || []).includes(r.report_id)).forEach(r => { sent[r.request_id] = r.status; });
    S.set("sent", sent);
    S.set("outbox", S.get("outbox", []).filter(r => !done.has(r.report_id))
      .map(r => refused.has(r.report_id) ? { ...r, rejected: true } : r));
    if ($("#ref")) renderList();
  } catch (e) { /* offline: try again later */ }
  finally { flushing = false; netBar(); }
}

function render() {
  applyLang(); netBar();
  if (!S.get("session", null) || S.get("session", {}).expires_at * 1000 < Date.now()) { renderLogin(); return; }
  renderList();
}

$("#lang").onclick = () => { lang = lang === "ar" ? "en" : "ar"; S.set("lang", lang); render(); };
window.addEventListener("online", () => { flush(); refresh().then(() => { if (!document.querySelector("#save")) renderList(); }).catch(() => {}); netBar(); });
window.addEventListener("offline", netBar);
setInterval(() => { if (navigator.onLine) flush(); }, 60000);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
render();
if (S.get("session", null) && navigator.onLine) { flush(); refresh().then(() => { if (!document.querySelector("#save")) renderList(); }).catch(() => {}); }
