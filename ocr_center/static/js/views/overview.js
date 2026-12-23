// Overview: what needs a person, where everything stands, what just happened.
import { h, L, getJson, fmtNum, seconds, docsText, pagesText } from "../core.js";
import { docRow, docList, errorState, loading, link, STATES } from "../ui.js";
import { sampleButtons } from "./upload.js";

const ORDER = ["needs_review", "failed", "uploaded", "processing", "unverified", "verified"];

function headline({ states: s, total }) {
  const pending = s.uploaded + s.processing;
  if (!total) return [L("Start with a document.", "เริ่มจากเอกสารสักฉบับ"), L("Upload a PDF or a photo. You get the text, line by line, next to the original.", "อัปโหลด PDF หรือรูปถ่าย แล้วดูข้อความทีละบรรทัดเทียบกับต้นฉบับ")];
  if (s.needs_review) return [L(`${docsText(s.needs_review)} to check.`, `มี ${docsText(s.needs_review)}ต้องตรวจ`), L("The engine was unsure about a page, or someone flagged it. Compare it with the original.", "ตัวอ่านไม่มั่นใจในบางหน้า หรือมีคนทำเครื่องหมายไว้ เทียบกับต้นฉบับก่อนใช้")];
  if (pending) return [L(`Reading ${docsText(pending)}.`, `กำลังอ่าน ${docsText(pending)}`), L("Results appear here when they are ready.", "ผลจะขึ้นที่นี่เมื่ออ่านเสร็จ")];
  if (s.unverified) return [L("Nothing is flagged.", "ไม่มีเอกสารที่ถูกทำเครื่องหมาย"), L(`${docsText(s.unverified)} still have machine text that nobody has checked. A clean result can still hold wrong numbers.`, `${docsText(s.unverified)}ยังเป็นข้อความจากเครื่องที่ไม่มีคนตรวจ ผลที่ดูเรียบร้อยก็ยังมีตัวเลขผิดได้`)];
  return [L("Every page is checked.", "ตรวจครบทุกหน้าแล้ว"), L("Upload another document when you need to.", "อัปโหลดเอกสารเพิ่มได้เมื่อต้องการ")];
}

export function overview({ refreshCounts }) {
  const el = h("div", { class: "overview" }, loading());
  let timer, gone = false, shown = "";

  async function load() {
    let sum, recent, check;
    try {
      [sum, recent, check] = await Promise.all([getJson("/api/documents/summary"), getJson("/api/documents?limit=8"), getJson("/api/documents?status=needs_review&limit=5")]);
    } catch (e) { if (!gone) el.replaceChildren(errorState(e, load)); return; }
    if (gone) return;
    const s = sum.states;
    clearTimeout(timer);
    if (s.uploaded + s.processing) timer = setTimeout(() => { load(); refreshCounts(); }, 3000);
    const now = JSON.stringify([sum, recent, check]);
    if (now === shown) return; // redrawing would move the keyboard focus
    shown = now;
    const [title, text] = headline(sum);
    const action = s.needs_review ? link(L("Start checking", "เริ่มตรวจ"), `#/doc/${check[0]?.id}`, { kind: "on-royal" }) : link(L("Upload documents", "อัปโหลดเอกสาร"), "#/upload", { kind: "on-royal", icon: "upload" });
    el.replaceChildren(...[
      h("section", { class: "hero" }, h("div", {}, h("h1", {}, title), h("p", {}, text)), action),
      sum.total ? standing(sum) : h("section", { class: "block" }, sampleButtons() || h("p", { class: "muted" }, L("PDF, PNG, JPEG, TIFF, WEBP and BMP files work.", "รองรับไฟล์ PDF, PNG, JPEG, TIFF, WEBP และ BMP"))),
      sum.total > 0 && h("div", { class: "columns" },
        h("section", { class: "block" }, h("div", { class: "block-head" }, h("h2", {}, L("To check", "ต้องตรวจ")), s.needs_review > 5 && h("a", { href: "#/documents?status=needs_review" }, L(`See all ${fmtNum(s.needs_review)}`, `ดูทั้งหมด ${fmtNum(s.needs_review)}`))),
          check.length ? docList(check.map(d => docRow(d, { reason: true })), L("Documents to check", "เอกสารที่ต้องตรวจ"))
            : h("p", { class: "muted" }, L("No page has a warning or a flag right now.", "ตอนนี้ไม่มีหน้าที่มีคำเตือนหรือถูกทำเครื่องหมาย"))),
        h("section", { class: "block" }, h("div", { class: "block-head" }, h("h2", {}, L("Recent", "ล่าสุด")), h("a", { href: "#/documents" }, L("All documents", "เอกสารทั้งหมด"))),
          docList(recent.map(d => docRow(d)), L("Recent documents", "เอกสารล่าสุด")), speed(recent)))].filter(Boolean));
  }

  function standing({ states, total, pages }) {
    const shown = ORDER.filter(k => states[k]);
    const bar = h("div", { class: "bar", "aria-hidden": "true" }, shown.map(k => { const i = h("i", { "data-state": k }); i.style.flexGrow = states[k]; return i; }));
    return h("section", { class: "block standing" },
      h("h2", {}, L(`${docsText(total)}, ${pagesText(pages)} read`, `${docsText(total)} อ่านแล้ว ${pagesText(pages)}`)), bar,
      h("ul", {}, shown.map(k => h("li", {}, h("a", { href: `#/documents?status=${k}` }, h("span", { class: "state", "data-state": k }, STATES[k]()), h("b", {}, fmtNum(states[k])))))));
  }

  /** Measured from the timestamps of the documents listed above it. */
  function speed(docs) {
    const done = docs.filter(d => d.status === "completed" && d.page_count && seconds(d) != null);
    if (!done.length) return null;
    const perPage = done.reduce((a, d) => a + seconds(d), 0) / done.reduce((a, d) => a + d.page_count, 0);
    return h("p", { class: "muted small" }, L(`These took ${perPage.toFixed(1)} seconds per page on average.`, `เอกสารชุดนี้ใช้เวลาอ่านเฉลี่ย ${perPage.toFixed(1)} วินาทีต่อหน้า`));
  }

  load();
  return { el, title: L("Overview", "ภาพรวม"), destroy() { gone = true; clearTimeout(timer); } };
}
