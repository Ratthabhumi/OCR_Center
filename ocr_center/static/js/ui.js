// Reusable pieces: icons, buttons, states, dialogs, notices.
import { h, L, fmtAgo, fmtSize, pagesText, looseRegExp, server, serverText } from "./core.js";

const PATHS = {
  overview: "M3 3h8v10H3zM13 3h8v6h-8zM13 11h8v10h-8zM3 15h8v6H3z",
  documents: "M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h8",
  check: "M4 12.5l5.5 5.5L20 6.5",
  flag: "M5 21V4h13l-3 4.5L18 13H5",
  code: "M8 6l-6 6 6 6M16 6l6 6-6 6",
  gauge: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  upload: "M12 16V4M7 9l5-5 5 5M4 15v5h16v-5",
  download: "M12 4v12M7 11l5 5 5-5M4 15v5h16v-5",
  search: "M10.5 4a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM15.5 15.5L21 21",
  plus: "M12 5v14M5 12h14", minus: "M5 12h14", close: "M5 5l14 14M19 5L5 19",
  left: "M15 5l-7 7 7 7", right: "M9 5l7 7-7 7", down: "M5 9l7 7 7-7",
  undo: "M8 5L4 9l4 4M4 9h10a6 6 0 010 12h-3",
  redo: "M20 5v6h-6M20 11a8 8 0 10-2 6",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14",
  copy: "M8 8h12v12H8zM16 8V4H4v12h4",
  key: "M8 11a4 4 0 100 8 4 4 0 000-8zM11 12l9-9M16 7l3 3",
};
export function icon(name) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  const path = document.createElementNS(NS, "path");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("class", "icon"); svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", PATHS[name]); svg.append(path);
  return svg;
}

/** button("Save", fn, {kind: "primary"|"quiet"|"danger", icon, label}). Turns itself off while fn runs. */
export function button(text, onclick, { kind = "", icon: ic, label, ...attrs } = {}) {
  const b = h("button", { type: "button", class: `btn ${kind} ${text ? "" : "square"}`, "aria-label": label, title: text ? null : label, ...attrs }, ic && icon(ic), text && h("span", {}, text));
  b.addEventListener("click", async ev => {
    if (b.getAttribute("aria-busy")) return;
    b.setAttribute("aria-busy", "true");
    try { await onclick?.(ev); } catch (e) { notify(e.message, "error"); } finally { b.removeAttribute("aria-busy"); }
  });
  return b;
}
export const link = (text, href, { kind = "", icon: ic, ...attrs } = {}) => h("a", { class: `btn ${kind}`, href, ...attrs }, ic && icon(ic), h("span", {}, text));

// ---------------------------------------------------------------- document state
/** One word for where a document stands. Red is only for what needs a person. */
export function stateOf(d) {
  return d.status === "completed" ? d.review || "unverified" : d.status;
}
export const STATES = {
  needs_review: () => L("To check", "ต้องตรวจ"),
  failed: () => L("Failed", "อ่านไม่สำเร็จ"),
  uploaded: () => L("Waiting", "รอคิว"),
  processing: () => L("Reading", "กำลังอ่าน"),
  unverified: () => L("Read, not checked", "อ่านแล้ว ยังไม่ตรวจ"),
  verified: () => L("Checked", "ตรวจแล้ว"),
};
export const stateTag = state => h("span", { class: "state", "data-state": state }, STATES[state]());

export const LANGUAGES = () => [
  ["auto", L("Choose for me", "เลือกให้อัตโนมัติ")], ["tha+eng", L("Thai and English", "ไทยและอังกฤษ")],
  ["tha", L("Thai", "ไทย")], ["eng", L("English", "อังกฤษ")]];
export const languageName = code => LANGUAGES().find(([c]) => c === code)?.[1] || code;

/** OpenThai reads both languages at once, so there the choice only reaches a page that falls back. */
export const languageHint = () => server.info.fallback_engine && h("p", { class: "muted small" },
  L(`${engineName(server.info.engine.name)} always reads Thai and English together. This choice is only used for a page that goes to ${engineName(server.info.fallback_engine.name)}.`,
    `${engineName(server.info.engine.name)} อ่านไทยและอังกฤษพร้อมกันเสมอ ตัวเลือกนี้มีผลเฉพาะหน้าที่ส่งต่อให้ ${engineName(server.info.fallback_engine.name)}`));

export function select(options, value, onchange, attrs = {}) {
  const el = h("select", { ...attrs, onchange: () => onchange?.(el.value) }, options.map(([v, text]) => h("option", { value: v }, text)));
  el.value = value;
  return el;
}

/** Text with the searched words marked. */
export function marked(text, query) {
  const m = query && looseRegExp(query)?.exec(text);
  return m ? [text.slice(0, m.index), h("mark", {}, m[0]), text.slice(m.index + m[0].length)] : [text];
}

export const engineName = name => ({ tesseract: "Tesseract", openthai: "OpenThai" })[name] || name;
/** What read the pages of one stored result. Taken from its pages, because older results name only the selected engine. */
export function readBy({ engine, pages }) {
  return [...new Set(pages.map(p => {
    if (p.source !== "ocr") return L("PDF text layer", "ข้อความที่ฝังใน PDF");
    const name = p.engine || engine.name;
    return [engineName(name), p.engine_version || (name === engine.name && engine.version)].filter(Boolean).join(" ");
  }))].join(", ");
}

/** OCR warnings come from the server in English. */
export function pageWarning(what) {
  const fell = /^(\w+) (failed|found no text); used (\w+)$/.exec(what);
  if (fell) {
    const [first, second] = [engineName(fell[1]), engineName(fell[3])];
    return fell[2] === "failed" ? L(`${first} failed on this page, so ${second} read it`, `${first} อ่านหน้านี้ไม่สำเร็จ จึงใช้ ${second} อ่านแทน`)
      : L(`${first} found no text on this page, so ${second} read it`, `${first} ไม่พบข้อความในหน้านี้ จึงใช้ ${second} อ่านแทน`);
  }
  const added = /^(\w+) left out (\d+); added from (\w+): (.*)$/.exec(what);
  if (added) {
    const [first, second] = [engineName(added[1]), engineName(added[3])];
    return L(`${first} left out ${added[2]}, added from ${second}. Check: ${added[4]}`, `${first} อ่านตกไป ${added[2]} จุด จึงเติมจาก ${second} ควรตรวจ: ${added[4]}`);
  }
  const missed = /^second read by (\w+) failed$/.exec(what);
  if (missed) return L(`${engineName(missed[1])} could not check this page for missing text`, `${engineName(missed[1])} ตรวจหาข้อความที่ตกหล่นในหน้านี้ไม่สำเร็จ`);
  const thai = what.startsWith("low OCR confidence") ? `ตัวอ่านไม่มั่นใจ ${what.replace("low OCR confidence", "")}`
    : what === "no text found" ? "ไม่พบข้อความ"
    : what.startsWith("text layer looks corrupted") ? "ข้อความที่ฝังใน PDF เสีย จึงอ่านจากภาพแทน"
    : what.startsWith("first pass") ? "อ่านรอบแรกได้น้อย จึงขยายภาพแล้วอ่านใหม่" : what;
  return L(what, thai);
}
export function warningText(w) { // "page 2: no text found"
  const m = /^page (\d+): (.*)$/.exec(w);
  return m ? L(`Page ${m[1]}: `, `หน้า ${m[1]}: `) + pageWarning(m[2]) : w;
}

export function docRow(d, { query, snippet, reason } = {}) {
  const href = `#/doc/${d.id}` + (query ? `?q=${encodeURIComponent(query)}` : "");
  const why = serverText(d.error) || (d.warnings || []).map(warningText)[0];
  return h("li", {}, h("a", { class: "doc-row", href },
    h("span", { class: "doc-main" },
      h("span", { class: "doc-name" }, marked(d.filename, query)),
      snippet && h("span", { class: "doc-snippet doc-text" }, marked(snippet, query)),
      reason && why && h("span", { class: "doc-snippet" }, why)),
    stateTag(stateOf(d)),
    h("span", { class: "doc-meta" }, [d.page_count && pagesText(d.page_count), fmtSize(d.size_bytes)].filter(Boolean).join(", ")),
    h("time", { class: "doc-meta", datetime: d.created_at }, fmtAgo(d.created_at))));
}
export const docList = (rows, label) => h("ul", { class: "doc-list", "aria-label": label }, rows);

// ---------------------------------------------------------------- empty, loading and error states
export const emptyState = (title, text, ...actions) =>
  h("div", { class: "empty" }, h("h2", {}, title), text && h("p", {}, text), actions.length > 0 && h("div", { class: "row" }, actions));
export const errorState = (e, retry) =>
  h("div", { class: "empty is-error", role: "alert" }, h("h2", {}, L("This did not load", "โหลดไม่สำเร็จ")), h("p", {}, e.message),
    retry && button(L("Try again", "ลองอีกครั้ง"), retry));
export const loading = () => h("p", { class: "loading", role: "status" }, L("Loading…", "กำลังโหลด…"));

// ---------------------------------------------------------------- notices and dialogs
let noticeTimer;
export function notify(message, kind = "ok") {
  const box = document.getElementById("notice");
  clearTimeout(noticeTimer);
  box.replaceChildren(h("div", { class: "notice", "data-kind": kind }, h("span", {}, message),
    h("button", { type: "button", "aria-label": L("Close", "ปิด"), onclick: () => box.replaceChildren() }, icon("close"))));
  if (kind !== "error") noticeTimer = setTimeout(() => box.replaceChildren(), 6000);
}

/** Opens a modal. `fill(close)` returns its content. Resolves with the value given to close(). */
export function openDialog(title, fill) {
  return new Promise(resolve => {
    let result;
    const close = v => { result = v; dialog.close(); };
    const dialog = h("dialog", { "aria-label": title, onclose: () => { dialog.remove(); resolve(result); } },
      h("div", { class: "dialog-head" }, h("h2", {}, title), button("", () => close(), { icon: "close", kind: "quiet", label: L("Close", "ปิด") })));
    dialog.append(h("div", { class: "dialog-body" }, fill(close)));
    dialog.addEventListener("click", e => { if (e.target === dialog) close(); });
    document.body.append(dialog);
    dialog.showModal();
  });
}
export const confirmDialog = (title, text, action, { kind = "primary", extra } = {}) =>
  openDialog(title, close => [h("p", {}, text), extra, h("div", { class: "row end" },
    button(L("Cancel", "ยกเลิก"), () => close(false)), button(action, () => close(true), { kind }))]);

export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); notify(L("Copied", "คัดลอกแล้ว")); }
  catch { notify(L("The browser did not allow copying. Select the text and copy it yourself.", "เบราว์เซอร์ไม่อนุญาตให้คัดลอก เลือกข้อความแล้วคัดลอกเอง"), "error"); }
}
export const codeBlock = text => h("div", { class: "code" }, h("pre", { tabindex: "0" }, text),
  button("", () => copyText(text), { icon: "copy", label: L("Copy", "คัดลอก") }));
