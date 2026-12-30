// All documents: search, filters and pages. Everything is in the address, so a result can be shared or gone back to.
import { h, L, getJson, fmtNum } from "../core.js";
import { button, docRow, docList, emptyState, errorState, loading, link, select, STATES } from "../ui.js";

const PAGE = 50, SEARCH_LIMIT = 100;

export function documents({ params }) {
  const q = params.get("q") || "", status = params.get("status") || "", kind = params.get("kind") || "";
  const page = Math.max(1, Number(params.get("page")) || 1);
  let gone = false, timer, shown = "";

  const go = change => {
    const next = new URLSearchParams();
    for (const [k, v] of Object.entries({ q, status, kind, ...change })) if (v) next.set(k, v);
    location.hash = "#/documents" + (next.size ? "?" + next : "");
  };
  const input = h("input", { type: "search", id: "q", name: "q", maxlength: 500, placeholder: L("Words in the text, or a file name", "คำในข้อความ หรือชื่อไฟล์"), value: q });
  const results = h("div", {}, loading());
  const statuses = [["", L("Any state", "ทุกสถานะ")], ...Object.entries(STATES).map(([k, text]) => [k, text()])];
  const kinds = [["", L("Any type", "ทุกชนิด")], ["pdf", "PDF"], ["image", L("Images", "รูปภาพ")]];
  const title = status === "needs_review" && !q ? L("To check", "ต้องตรวจ") : L("Documents", "เอกสาร");

  const el = h("div", { class: "documents" }, h("h1", {}, title),
    h("form", { class: "search", role: "search", onsubmit: e => { e.preventDefault(); go({ q: input.value.trim() }); } },
      h("div", { class: "field grow" }, h("label", { for: "q" }, L("Search", "ค้นหา")), h("div", { class: "search-box" }, input, h("button", { class: "btn primary" }, L("Search", "ค้นหา")))),
      h("div", { class: "field" }, h("label", { for: "f-status" }, L("State", "สถานะ")), select(statuses, status, v => go({ q: input.value.trim(), status: v }), { id: "f-status" })),
      h("div", { class: "field" }, h("label", { for: "f-kind" }, L("Type", "ชนิด")), select(kinds, kind, v => go({ q: input.value.trim(), kind: v }), { id: "f-kind" }))),
    h("p", { class: "muted small" }, L("Search covers the text OCR read, your corrections and file names. Spaces are ignored, which matters in Thai.", "ค้นจากข้อความที่ OCR อ่าน ข้อความที่คุณแก้ และชื่อไฟล์ โดยไม่สนใจช่องว่าง")),
    results);

  async function load() {
    const filters = new URLSearchParams();
    if (status) filters.set("status", status);
    if (kind) filters.set("kind", kind);
    let rows, more = false, count;
    try {
      if (q) {
        const hits = await getJson(`/api/documents/search?q=${encodeURIComponent(q)}&limit=${SEARCH_LIMIT}&${filters}`);
        rows = hits.map(x => ({ doc: x.document, snippet: x.snippet }));
        count = rows.length === SEARCH_LIMIT ? L(`The ${SEARCH_LIMIT} newest matches`, `${SEARCH_LIMIT} รายการล่าสุดที่ตรงกัน`) : L(`${fmtNum(rows.length)} found`, `พบ ${fmtNum(rows.length)} รายการ`);
      } else {
        const docs = await getJson(`/api/documents?limit=${PAGE + 1}&offset=${(page - 1) * PAGE}&${filters}`);
        more = docs.length > PAGE;
        rows = docs.slice(0, PAGE).map(doc => ({ doc }));
      }
    } catch (e) { if (!gone) results.replaceChildren(errorState(e, load)); return; }
    if (gone) return;
    if (rows.some(r => ["uploaded", "processing"].includes(r.doc.status))) timer = setTimeout(load, 3000);
    const now = JSON.stringify(rows);
    if (now === shown) return; // redrawing would move the keyboard focus
    shown = now;
    if (!rows.length) { results.replaceChildren(nothing()); return; }
    results.replaceChildren(...[
      count && h("p", { class: "result-count", role: "status" }, count),
      docList(rows.map(({ doc, snippet }) => docRow(doc, { query: q, snippet, reason: status === "needs_review" || status === "failed" })), title),
      (page > 1 || more) && h("nav", { class: "row pager", "aria-label": L("Pages of results", "หน้าผลลัพธ์") },
        button(L("Newer", "ใหม่กว่า"), () => go({ page: page - 1 }), { icon: "left", disabled: page === 1 }), h("span", {}, L(`Page ${page}`, `หน้า ${page}`)),
        button(L("Older", "เก่ากว่า"), () => go({ page: page + 1 }), { disabled: !more })),
    ].filter(Boolean));
  }

  function nothing() {
    const clear = button(L("Clear search and filters", "ล้างการค้นหาและตัวกรอง"), () => { location.hash = "#/documents"; });
    if (q) return emptyState(L(`Nothing contains “${q}”`, `ไม่พบ “${q}”`), L("OCR may have read the word differently. Try a shorter part of it.", "OCR อาจอ่านคำนี้ต่างไป ลองค้นเพียงบางส่วนของคำ"), clear);
    if (status === "needs_review") return emptyState(L("Nothing to check", "ไม่มีเอกสารที่ต้องตรวจ"), L("Pages the engine was unsure about, and pages you flag, are listed here.", "หน้าที่ตัวอ่านไม่มั่นใจ และหน้าที่คุณทำเครื่องหมาย จะอยู่ที่นี่"), link(L("All documents", "เอกสารทั้งหมด"), "#/documents"));
    if (status || kind) return emptyState(L("No document matches these filters", "ไม่มีเอกสารที่ตรงกับตัวกรอง"), null, clear);
    return emptyState(L("No documents yet", "ยังไม่มีเอกสาร"), null, link(L("Upload documents", "อัปโหลดเอกสาร"), "#/upload", { kind: "primary", icon: "upload" }));
  }

  load();
  return { el, title, destroy() { gone = true; clearTimeout(timer); } };
}
