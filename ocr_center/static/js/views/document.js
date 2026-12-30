// One document: review against the original, details and evidence, raw JSON.
import { h, L, api, getJson, saveBlob, server, serverText, fmtNum, fmtSize, fmtTime, seconds } from "../core.js";
import { button, link, codeBlock, confirmDialog, copyText, engineName, errorState, icon, languageHint, languageName, LANGUAGES, loading, notify, openDialog, readBy, select, stateOf, stateTag, warningText } from "../ui.js";
import { pageSource } from "../viewer.js";
import { reviewPane } from "./review.js";

export const LABELS = {
  OCR_DERIVED: () => L("Machine text, not checked", "ข้อความจากเครื่อง ยังไม่ตรวจ"),
  HUMAN_VERIFIED: () => L("Checked by a person", "คนตรวจแล้ว"),
  NEEDS_SOURCE_VERIFICATION: () => L("Flagged: compare with the source", "ทำเครื่องหมายไว้ ต้องเทียบต้นฉบับ"),
};

export function documentView({ args: [id, tab = "review"], params, refreshCounts }) {
  const el = h("div", { class: "document" }, loading());
  const base = `/api/documents/${id}`;
  let doc, result, pane, source, timer, gone = false;
  const view = { el, wide: true, title: L("Document", "เอกสาร"), dirty: () => !!pane?.dirty?.(), destroy() { gone = true; clearTimeout(timer); pane?.destroy?.(); source?.close(); } };

  async function load() {
    try {
      doc = await getJson(base);
      result = doc.status === "completed" ? await getJson(base + "/result") : null;
    } catch (e) {
      if (!gone) el.replaceChildren(e.status === 404 ? h("div", { class: "empty" }, h("h1", {}, L("This document does not exist", "ไม่พบเอกสารนี้")), h("p", {}, L("It may have been deleted.", "เอกสารอาจถูกลบไปแล้ว")), link(L("All documents", "เอกสารทั้งหมด"), "#/documents")) : errorState(e, load));
      return;
    }
    if (gone) return;
    document.title = `${doc.filename} | OCR_Center`;
    source?.close(); source = pageSource(doc);
    draw();
    wait();
  }

  function wait() {
    if (!["uploaded", "processing"].includes(doc.status)) return;
    timer = setTimeout(async () => {
      let next;
      try { next = await getJson(base); } catch (e) { if (e.status === 404) return load(); next = doc; }
      if (gone) return;
      if (next.status !== doc.status) { refreshCounts(); return load(); }
      wait();
    }, 2000);
  }

  function draw() {
    pane?.destroy?.(); pane = null;
    const head = h("div", { class: "doc-head" },
      h("div", { class: "doc-title" }, h("a", { class: "back", href: "#/documents", "aria-label": L("All documents", "เอกสารทั้งหมด") }, icon("left")), h("h1", {}, doc.filename), h("span", { id: "docState" }, stateTag(stateOf(doc)))),
      h("nav", { class: "tabs", "aria-label": L("Document views", "มุมมองเอกสาร") }, [["review", L("Review", "ตรวจผล"), ""], ["details", L("Details", "รายละเอียด"), "/details"], ["json", "JSON", "/json"]]
        .map(([k, text, path]) => h("a", { href: `#/doc/${id}${path}`, "aria-current": k === tab ? "page" : null }, text))),
      h("div", { class: "row tight" }, button(L("Export", "ส่งออก"), exportDialog, { icon: "download" }),
        button(L("Read again", "อ่านใหม่"), readAgain, { icon: "redo", kind: "quiet", disabled: doc.status === "processing" }), button("", remove, { icon: "trash", kind: "quiet danger", label: L("Delete document", "ลบเอกสาร") })));
    if (tab === "details") pane = details();
    else if (tab === "json") pane = { el: jsonView() };
    else pane = reviewPane({ doc, result, source, query: params.get("q"), startPage: Number(params.get("page")) || 0, base, onsaved, readAgain });
    const rereadFailed = result && doc.error && h("p", { class: "alert", role: "alert" }, L("Reading again did not work, so this is the earlier result. The reason is under Details.", "อ่านใหม่ไม่สำเร็จ จึงแสดงผลเดิม ดูสาเหตุได้ในหน้ารายละเอียด"));
    el.replaceChildren(...[head, rereadFailed, pane.el].filter(Boolean));
  }

  async function onsaved() { // corrections change where the document stands, not its OCR result
    [doc, result] = await Promise.all([getJson(base), getJson(base + "/result")]);
    document.getElementById("docState")?.replaceChildren(stateTag(stateOf(doc)));
    refreshCounts();
    return { doc, result };
  }

  // ---------------------------------------------------------------- actions
  const stem = () => doc.filename.replace(/\.[^.]+$/, "");
  const blob = async path => (await api(base + path)).blob();
  function exportDialog() {
    const demo = server.info.demo;
    const row = (name, text, run, off) => h("li", {}, h("div", {}, h("strong", {}, name), h("p", {}, text)), button(L("Download", "ดาวน์โหลด"), run, { label: L(`Download ${name}`, `ดาวน์โหลด ${name}`), disabled: off }));
    return openDialog(L("Export", "ส่งออก"), () => h("ul", { class: "exports" },
      row(L("Text", "ข้อความ"), L("With your corrections.", "รวมข้อความที่คุณแก้"), async () => saveBlob(new Blob([(await getJson(base + "/result")).final_text + "\n"], { type: "text/plain;charset=utf-8" }), stem() + ".txt"), !result),
      row("JSON", L("Every page and line with position and engine score, plus corrections.", "ทุกหน้าและบรรทัด พร้อมตำแหน่ง คะแนน และข้อความที่แก้"), async () => saveBlob(await blob("/result"), stem() + ".json"), !result),
      row("Markdown", L("OCR output only. Corrections are not included.", "เฉพาะผล OCR ไม่รวมข้อความที่แก้"), async () => saveBlob(await blob("/result.md"), stem() + ".md"), !result),
      row(L("Searchable PDF", "PDF ที่ค้นหาได้"), demo ? L("Off in the public demo.", "ปิดไว้ในเดโมสาธารณะ") : L("The original pages with the text behind them, including your corrections.", "หน้าต้นฉบับพร้อมข้อความที่ค้นหาได้ รวมข้อความที่คุณแก้"), async () => saveBlob(await blob("/searchable.pdf"), stem() + ".searchable.pdf"), !!demo || !result),
      row(L("Original file", "ไฟล์ต้นฉบับ"), L("Exactly as it was uploaded.", "เหมือนที่อัปโหลดทุกไบต์"), async () => saveBlob(await blob("/original"), doc.filename))));
  }

  async function readAgain() {
    const lang = select(LANGUAGES(), doc.language, null, { id: "again-lang" });
    const known = LANGUAGES().some(([c]) => c === doc.language);
    if (!known) { lang.prepend(h("option", { value: doc.language }, doc.language)); lang.value = doc.language; }
    const unsaved = view.dirty() ? L(" Your unsaved changes on this page will be lost.", " สิ่งที่แก้และยังไม่บันทึกในหน้านี้จะหายไป") : "";
    const yes = await confirmDialog(L("Read this document again?", "อ่านเอกสารนี้ใหม่หรือไม่"),
      (doc.status === "completed" ? L("Saved corrections stay in use. The current OCR text is kept under Details.", "ข้อความที่แก้และบันทึกไว้ยังใช้อยู่ ข้อความ OCR ปัจจุบันจะเก็บไว้ในหน้ารายละเอียด") : L("OCR runs again on the stored original.", "ระบบจะอ่านไฟล์ต้นฉบับที่เก็บไว้อีกครั้ง")) + unsaved,
      L("Read again", "อ่านใหม่"), { extra: h("div", { class: "field" }, h("label", { for: "again-lang" }, L("Language in the document", "ภาษาในเอกสาร")), lang, languageHint()) });
    if (!yes) return;
    await api(`${base}/reprocess?language=${encodeURIComponent(lang.value)}`, { method: "POST" });
    refreshCounts();
    clearTimeout(timer);
    await load();
  }

  async function remove() {
    if (!(await confirmDialog(L("Delete this document?", "ลบเอกสารนี้หรือไม่"), L(`${doc.filename}, its text and its correction history are deleted. This cannot be undone.`, `${doc.filename} พร้อมข้อความและประวัติการแก้ไขจะถูกลบ และกู้คืนไม่ได้`), L("Delete document", "ลบเอกสาร"), { kind: "danger" }))) return;
    await api(base, { method: "DELETE" });
    pane?.destroy?.(); pane = null;
    notify(L("Document deleted", "ลบเอกสารแล้ว"));
    location.hash = "#/documents";
  }

  // ---------------------------------------------------------------- details
  const facts = rows => h("dl", { class: "facts" }, rows.filter(([, v]) => v != null).map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v))));
  const copyable = text => [h("code", {}, text), button("", () => copyText(text), { icon: "copy", kind: "quiet", label: L("Copy", "คัดลอก") })];

  function details() {
    const took = seconds(doc), history = h("div", {}, loading()), earlier = h("div", {}, loading());
    getJson(base + "/corrections/history").then(ev => history.replaceChildren(historyList(ev)), e => history.replaceChildren(errorState(e)));
    if (result) getJson(base + "/result/history").then(old => earlier.replaceChildren(earlierList(old)), e => earlier.replaceChildren(errorState(e)));
    const body = h("div", { class: "details" },
      doc.error && h("p", { class: "alert", role: "alert" }, serverText(doc.error)),
      (doc.warnings || []).length > 0 && h("section", { class: "block" }, h("h2", {}, L("Warnings", "คำเตือน")), h("ul", { class: "plain" }, doc.warnings.map(w => h("li", {}, warningText(w))))),
      h("div", { class: "columns" },
        h("section", { class: "block" }, h("h2", {}, L("Source file", "ไฟล์ต้นฉบับ")), facts([
          [L("File name", "ชื่อไฟล์"), doc.filename], [L("Type", "ชนิด"), doc.mime_type], [L("Size", "ขนาด"), `${fmtSize(doc.size_bytes)} (${fmtNum(doc.size_bytes)} bytes)`],
          [L("Uploaded", "อัปโหลดเมื่อ"), fmtTime(doc.created_at)], ["SHA-256", copyable(doc.sha256)], [L("Document ID", "รหัสเอกสาร"), copyable(doc.id)]])),
        h("section", { class: "block" }, h("h2", {}, L("Reading", "การอ่าน")), facts([
          [L("Engine", "ตัวอ่าน"), result ? readBy(result.result) : "–"], [L("Language setting", "ภาษาที่ตั้งไว้"), languageName(doc.language)],
          [L("Pages", "จำนวนหน้า"), doc.page_count ?? "–"], [L("Finished", "อ่านเสร็จเมื่อ"), fmtTime(doc.completed_at)], [L("Time taken", "ใช้เวลา"), took == null ? "–" : L(`${took.toFixed(1)} seconds`, `${took.toFixed(1)} วินาที`)], [L("Attempts", "จำนวนครั้งที่ลอง"), doc.attempts]]))),
      result && h("section", { class: "block" }, h("h2", {}, L("Pages", "หน้า")), pagesTable()),
      h("section", { class: "block" }, h("h2", {}, L("Correction history", "ประวัติการแก้ไข")), h("p", { class: "muted small" }, L("The history records when and what. It does not record who, because an API key belongs to a team.", "ประวัติบอกว่าแก้เมื่อไรและแก้อะไร แต่ไม่บอกว่าใครแก้ เพราะคีย์ API เป็นของทีม")), history),
      result && h("section", { class: "block" }, h("h2", {}, L("Earlier readings", "ผลการอ่านครั้งก่อน")), h("p", { class: "muted small" }, L("When a document is read again, the OCR text it had is kept here.", "เมื่ออ่านเอกสารใหม่ ข้อความ OCR เดิมจะเก็บไว้ที่นี่")), earlier),
      result && h("section", { class: "block" }, h("div", { class: "block-head" }, h("h2", {}, L("Full text, with corrections", "ข้อความทั้งหมด รวมที่แก้แล้ว")), button(L("Copy", "คัดลอก"), () => copyText(result.final_text), { icon: "copy" })),
        h("div", { class: "fulltext doc-text", tabindex: "0", role: "region", "aria-label": L("Full text", "ข้อความทั้งหมด") }, result.final_text || L("No text.", "ไม่มีข้อความ"))));
    return { el: body };
  }

  function pagesTable() {
    const th = text => h("th", { scope: "col" }, text);
    return h("div", { class: "table-scroll", tabindex: "0", role: "region", "aria-label": L("Pages", "หน้า") }, h("table", {}, h("thead", {}, h("tr", {}, th(L("Page", "หน้า")), th(L("Text came from", "ที่มาของข้อความ")), th(L("Language used", "ภาษาที่ใช้")), th(L("Image steps", "การปรับภาพ")), th(L("Mean engine score", "คะแนนเฉลี่ย")), th(L("Checked", "การตรวจ")))),
      h("tbody", {}, result.result.pages.map((p, i) => h("tr", {}, h("th", { scope: "row" }, h("a", { href: `#/doc/${id}?page=${p.page}` }, p.page)),
        h("td", {}, p.source === "ocr" ? engineName(p.engine || result.result.engine.name) : L("PDF text layer", "ข้อความที่ฝังใน PDF")), h("td", { title: p.language_rationale }, p.source === "ocr" ? languageName(p.language) : "–"),
        h("td", {}, p.preprocessing.join(", ") || "–"), h("td", {}, p.mean_confidence ?? "–"), h("td", {}, LABELS[result.pages[i].label]()))))));
  }

  function historyList(events) {
    if (!events.length) return h("p", { class: "muted" }, L("No corrections yet.", "ยังไม่มีการแก้ไข"));
    return h("ol", { class: "history" }, events.toReversed().map(e => h("li", {},
      h("p", {}, h("strong", {}, L(`Page ${e.page}: `, `หน้า ${e.page}: `), e.action === "removed" ? L("correction removed", "ลบข้อความที่แก้") : LABELS[e.status]()), h("time", { datetime: e.created_at }, fmtTime(e.created_at))),
      h("details", {}, h("summary", {}, L("Compare the text", "เทียบข้อความ")), h("div", { class: "compare" },
        h("div", {}, h("h3", {}, L("OCR read", "OCR อ่านได้")), h("div", { class: "doc-text" }, e.machine_text ?? "–")),
        e.action === "saved" && h("div", {}, h("h3", {}, L("Saved", "ที่บันทึก")), h("div", { class: "doc-text" }, e.text)))))));
  }

  function earlierList(old) {
    if (!old.length) return h("p", { class: "muted" }, L("This document has been read once.", "เอกสารนี้อ่านครั้งเดียว"));
    const same = (p, i) => p.text === result.result.pages[i]?.text;
    return h("ol", { class: "history" }, old.toReversed().map(v => {
      const changed = v.result.pages.filter((p, i) => !same(p, i));
      return h("li", {},
        h("p", {}, h("strong", {}, L(`Reading ${v.version}: `, `ครั้งที่ ${v.version}: `), `${readBy(v.result)}, ${languageName(v.language)}`), h("time", { datetime: v.created_at }, fmtTime(v.created_at))),
        !changed.length && h("p", { class: "muted small" }, L("Same text as now.", "ข้อความเหมือนปัจจุบัน")),
        changed.map(p => h("details", {}, h("summary", {}, L(`Page ${p.page}: compare the text`, `หน้า ${p.page}: เทียบข้อความ`)), h("div", { class: "compare" },
          h("div", {}, h("h3", {}, L("Earlier", "ครั้งก่อน")), h("div", { class: "doc-text" }, p.text || "–")),
          h("div", {}, h("h3", {}, L("Now", "ปัจจุบัน")), h("div", { class: "doc-text" }, result.result.pages[p.page - 1]?.text || "–"))))));
    }));
  }

  function jsonView() {
    if (!result) return h("div", { class: "empty" }, h("p", {}, L("There is no result yet.", "ยังไม่มีผลลัพธ์")));
    return h("div", { class: "details" }, h("p", { class: "muted" }, L("This is the stored OCR result: pages, blocks and lines with positions and scores. Tables come out as lines of text, not as cells. Corrections are kept separately and never change it.", "นี่คือผล OCR ที่เก็บไว้ แบ่งเป็นหน้า บล็อก และบรรทัด พร้อมตำแหน่งและคะแนน ตารางจะออกมาเป็นบรรทัดข้อความ ไม่ใช่ช่องตาราง ข้อความที่แก้เก็บแยกไว้และไม่เปลี่ยนผลนี้")), codeBlock(JSON.stringify(result.result, null, 2)));
  }

  load();
  return view;
}
