// Upload. The queue lives outside the view, so it keeps going while you look at another page.
import { h, L, api, getJson, parseError, authHeaders, server, serverText, sha256, fmtSize, fmtAgo } from "../core.js";
import { button, languageHint, link, select, stateTag, stateOf, LANGUAGES, icon } from "../ui.js";

const items = []; // {file, name, phase, progress, error, doc, same}
let language = "auto", running = false, redraw = () => {};
const ACCEPT = ".pdf,.png,.jpg,.jpeg,.tif,.tiff,.webp,.bmp";
const looksWrong = f => f.type && f.type !== "application/pdf" && !/^image\/(png|jpeg|tiff|webp|bmp|x-ms-bmp)$/.test(f.type);

export function addFiles(files) {
  for (const file of files) {
    const item = { file, name: file.name, size: file.size, language, phase: "queued", progress: 0 };
    const max = server.info.max_upload_mb;
    if (looksWrong(file)) fail(item, L("This file type is not supported. Use a PDF, PNG, JPEG, TIFF, WEBP or BMP file.", "ไม่รองรับไฟล์ชนิดนี้ ใช้ PDF, PNG, JPEG, TIFF, WEBP หรือ BMP"));
    else if (!file.size) fail(item, L("This file is empty.", "ไฟล์นี้ว่างเปล่า"));
    else if (file.size > max * 1048576) fail(item, L(`This file is ${fmtSize(file.size)}. The limit is ${max} MB.`, `ไฟล์นี้ขนาด ${fmtSize(file.size)} เกินกำหนด ${max} MB`));
    items.unshift(item);
  }
  redraw(); run();
}
function fail(item, message) { item.phase = "error"; item.error = message; }

async function run() {
  if (running) return;
  running = true;
  for (let item; (item = items.findLast(i => i.phase === "queued"));) {
    try {
      if (!item.force) {
        item.phase = "checking"; redraw();
        const hash = await sha256(item.file);
        const same = hash ? await getJson("/api/documents?limit=1&sha256=" + hash) : [];
        if (same.length) { item.phase = "duplicate"; item.same = same[0]; redraw(); continue; }
      }
      item.phase = "sending"; redraw();
      item.doc = await send(item);
      item.phase = "stored"; item.file = null;
    } catch (e) { fail(item, e.message); }
    redraw();
  }
  running = false;
  watch();
}

function send(item) { // XMLHttpRequest, because fetch does not report upload progress
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest(), body = new FormData();
    body.append("file", item.file, item.name); body.append("language", item.language);
    xhr.open("POST", "/api/documents");
    for (const [k, v] of Object.entries(authHeaders())) xhr.setRequestHeader(k, v);
    xhr.upload.onprogress = e => { if (e.lengthComputable) { item.progress = e.loaded / e.total; if (item.bar) item.bar.value = item.progress; } };
    xhr.onload = () => (xhr.status < 300 ? resolve(JSON.parse(xhr.responseText)) : reject(parseError(xhr.status, xhr.responseText)));
    xhr.onerror = () => reject(new Error(L("The upload was interrupted. Try again.", "การอัปโหลดขาดช่วง ลองอีกครั้ง")));
    xhr.send(body);
  });
}

let watching = false;
async function watch() {
  if (watching) return;
  watching = true;
  const busy = () => items.filter(i => i.phase === "stored" && ["uploaded", "processing"].includes(i.doc.status));
  while (busy().length) {
    await new Promise(r => setTimeout(r, 2000));
    if (document.hidden) continue;
    for (const i of busy().slice(-5)) { // oldest first: the server reads them in order
      try { i.doc = await getJson("/api/documents/" + i.doc.id); }
      catch (e) { if (e.status === 404) fail(i, L("This document was deleted.", "เอกสารนี้ถูกลบแล้ว")); }
    }
    redraw();
  }
  watching = false;
}

/** Synthetic samples, only offered by the public demo. */
export function sampleButtons() {
  const samples = server.info.demo?.samples;
  if (!samples) return null;
  return h("div", { class: "samples" }, h("h2", {}, L("Or try a sample document", "หรือลองกับเอกสารตัวอย่าง")), h("div", { class: "row" }, samples.map(s => button(s.label.split(" / ")[L(1, 0)] || s.label, async () => {
    const doc = await (await api("/api/samples/" + s.name, { method: "POST" })).json();
    location.hash = "#/doc/" + doc.id;
  }))));
}

function itemRow(i) {
  const status = {
    queued: () => L("Waiting", "รอคิว"), checking: () => L("Checking if it is already stored…", "กำลังดูว่ามีเอกสารนี้แล้วหรือไม่…"),
    sending: () => (i.bar = h("progress", { max: 1, value: i.progress, "aria-label": L(`Uploading ${i.name}`, `กำลังอัปโหลด ${i.name}`) })),
    error: () => h("span", { class: "field-error" }, i.error),
    duplicate: () => L(`The same file is already stored as ${i.same.filename}, uploaded ${fmtAgo(i.same.created_at)}.`, `มีไฟล์เดียวกันนี้แล้วในชื่อ ${i.same.filename} อัปโหลด${fmtAgo(i.same.created_at)}`),
    stored: () => (i.doc.error ? h("span", { class: "field-error" }, serverText(i.doc.error)) : stateTag(stateOf(i.doc))),
  }[i.phase]();
  const actions = {
    duplicate: () => [link(L("Open it", "เปิดดู"), "#/doc/" + i.same.id, { kind: "primary" }), button(L("Upload again", "อัปโหลดซ้ำ"), () => { i.force = true; i.phase = "queued"; redraw(); run(); })],
    stored: () => i.doc.status === "completed" ? link(L("Review", "ตรวจผล"), "#/doc/" + i.doc.id, { kind: "primary" }) : link(L("Open", "เปิด"), "#/doc/" + i.doc.id),
    error: () => i.file && !looksWrong(i.file) && i.size > 0 && i.size <= server.info.max_upload_mb * 1048576 && button(L("Try again", "ลองอีกครั้ง"), () => { i.phase = "queued"; redraw(); run(); }),
  }[i.phase]?.();
  return h("li", { class: "queue-item" }, h("div", {}, h("span", { class: "doc-name" }, i.name), h("span", { class: "doc-meta" }, fmtSize(i.size))), h("div", { class: "queue-status" }, status), h("div", { class: "row" }, actions));
}

export function uploadView() {
  const input = h("input", { type: "file", id: "file", multiple: true, accept: ACCEPT, class: "visually-hidden", onchange: () => { addFiles([...input.files]); input.value = ""; } });
  const list = h("ul", { class: "queue", "aria-label": L("Uploads", "รายการอัปโหลด") });
  const live = h("p", { class: "visually-hidden", role: "status" });
  let said = "";
  redraw = () => {
    list.replaceChildren(...items.map(itemRow));
    const done = items.filter(i => i.phase === "stored" && i.doc.status === "completed").length, bad = items.filter(i => i.phase === "error" || i.doc?.status === "failed").length;
    const say = items.length ? L(`${done} of ${items.length} read, ${bad} failed`, `อ่านแล้ว ${done} จาก ${items.length} ไม่สำเร็จ ${bad}`) : "";
    if (say !== said) live.textContent = said = say;
  };
  const max = server.info.max_upload_mb;
  const el = h("div", { class: "upload" }, h("h1", {}, L("Upload documents", "อัปโหลดเอกสาร")),
    input,
    h("label", { class: "drop", for: "file" }, icon("upload"), h("strong", {}, L("Drop files here, or choose them", "ลากไฟล์มาวาง หรือกดเพื่อเลือกไฟล์")),
      h("span", {}, L(`PDF, PNG, JPEG, TIFF, WEBP or BMP. Up to ${max} MB each.`, `PDF, PNG, JPEG, TIFF, WEBP หรือ BMP ไฟล์ละไม่เกิน ${max} MB`))),
    h("div", { class: "field" }, h("label", { for: "lang" }, L("Language in the document", "ภาษาในเอกสาร")), select(LANGUAGES(), language, v => { language = v; }, { id: "lang" }),
      h("p", { class: "muted small" }, L("Applies to the files you add next.", "ใช้กับไฟล์ที่จะเพิ่มต่อจากนี้")), languageHint()),
    sampleButtons(), live, list,
    h("p", { class: "muted" }, L("The original file is stored unchanged. Text the engine reads can be wrong, so compare names, dates, ID numbers and amounts with the original.", "ระบบเก็บไฟล์ต้นฉบับไว้ตามเดิม ข้อความที่เครื่องอ่านอาจผิดได้ จึงควรเทียบชื่อ วันที่ เลขประจำตัว และจำนวนเงินกับต้นฉบับ")));
  redraw();
  return { el, title: L("Upload", "อัปโหลด"), destroy() { redraw = () => {}; } };
}
