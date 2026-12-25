// Review: the original on the left, its text on the right, one page at a time.
import { h, L, api, getJson, sendJson, fmtNum, looseRegExp, serverText } from "../core.js";
import { button, confirmDialog, engineName, icon, link, notify, pageWarning } from "../ui.js";
import { createViewer, isLow, lineCrop } from "../viewer.js";
import { toRows, fromRows } from "../lines.js";
import { formulasIn, math } from "../math.js";
import { LABELS } from "./document.js";

export function reviewPane({ doc, result, source, query, startPage, base, onsaved, readAgain }) {
  let page = 1, rows = [], active = -1, cropUrl = null, mode = "lines", whole = null, busy = false;
  const viewer = createViewer({ source, onpick: i => focusRow(rows.findIndex(r => r.ocr === i)) });
  const text = h("section", { class: "reader", "aria-label": L("Text", "ข้อความ") });
  const strip = h("nav", { class: "page-strip", "aria-label": L("Pages of the document", "หน้าของเอกสาร") });
  const switcher = h("div", { class: "pane-switch", role: "group", "aria-label": L("Show", "แสดง") });
  const split = h("div", { class: "split", "data-show": "text" }, viewer.el, text);
  const el = h("div", { class: "review" }, strip, switcher, split);

  const showPane = which => {
    split.dataset.show = which;
    switcher.replaceChildren(...[["text", L("Text", "ข้อความ")], ["original", L("Original", "ต้นฉบับ")]].map(([k, name]) => h("button", { type: "button", "aria-pressed": String(k === which), onclick: () => showPane(k) }, name)));
    if (which === "original" && active >= 0) viewer.mark(rows[active].ocr ?? -1);
  };
  showPane("text");

  // ------------------------------------------------------------ no result to review
  if (!result) {
    strip.hidden = true;
    const failed = doc.status === "failed";
    text.append(h("div", { class: "reader-wait", role: failed ? "alert" : "status" },
      h("h2", {}, failed ? L("The engine could not read this file", "อ่านไฟล์นี้ไม่สำเร็จ") : doc.status === "processing" ? L("Reading the document…", "กำลังอ่านเอกสาร…") : L("Waiting to be read…", "รอคิวอ่าน…")),
      h("p", {}, failed ? serverText(doc.error) : L("The text appears here when it is ready. You can leave this page.", "ข้อความจะขึ้นที่นี่เมื่อพร้อม คุณออกจากหน้านี้ได้")),
      failed && h("p", {}, L("The original file is still stored. Try reading it again, or upload a new copy if the file is damaged.", "ไฟล์ต้นฉบับยังเก็บไว้ ลองอ่านใหม่ หรืออัปโหลดไฟล์ใหม่ถ้าไฟล์เสีย")),
      failed && button(L("Read again", "อ่านใหม่"), readAgain, { kind: "primary", icon: "redo" })));
    viewer.show(1, null);
    return { el };
  }

  // ------------------------------------------------------------ current page
  const total = result.result.pages.length;
  const ocrPage = n => result.result.pages[n - 1];
  const ocrLines = n => ocrPage(n).blocks.flatMap(b => b.lines);
  const saved = n => result.pages[n - 1];
  const nowText = () => (mode === "whole" ? whole.value : fromRows(rows));
  const dirty = () => nowText() !== saved(page).final_text;
  const needsCheck = n => saved(n).label === "NEEDS_SOURCE_VERIFICATION" || (saved(n).label === "OCR_DERIVED" && ocrPage(n).warnings.length > 0);

  function pageStrip() {
    if (total === 1) { strip.hidden = true; return; }
    strip.replaceChildren(...result.pages.map(({ page: n, label }) => {
      const state = needsCheck(n) ? "needs_review" : label === "HUMAN_VERIFIED" ? "verified" : "unverified";
      const word = state === "needs_review" ? L("to check", "ต้องตรวจ") : state === "verified" ? L("checked", "ตรวจแล้ว") : L("not checked", "ยังไม่ตรวจ");
      return h("button", { type: "button", "aria-current": n === page ? "page" : null, "aria-label": L(`Page ${n}, ${word}`, `หน้า ${n} ${word}`), "data-state": state, onclick: () => goTo(n) }, n);
    }));
    strip.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" });
  }

  async function goTo(n) {
    if (n === page || n < 1 || n > total) return;
    if (dirty() && !(await confirmDialog(L("Leave this page without saving?", "ออกจากหน้านี้โดยไม่บันทึกหรือไม่"), L("Your changes on this page have not been saved.", "สิ่งที่คุณแก้ในหน้านี้ยังไม่ได้บันทึก"), L("Leave without saving", "ออกโดยไม่บันทึก"), { kind: "danger" }))) return;
    openPage(n);
  }

  async function openPage(n) {
    page = n; mode = "lines"; active = -1; cropUrl = null;
    pageStrip(); draw(saved(n).final_text);
    text.scrollTop = 0;
    const p = ocrPage(n);
    const url = await viewer.show(n, p.source === "ocr" ? ocrLines(n) : null, p);
    if (page !== n || !url) return;
    cropUrl = url;
    if (active >= 0) { viewer.mark(rows[active].ocr ?? -1); drawCrop(active); }
  }

  // ------------------------------------------------------------ text pane
  let footer, list;
  function draw(content) {
    const p = ocrPage(page), lines = ocrLines(page), low = lines.filter(isLow).length;
    if (!content.trim()) mode = "whole";
    const reader = engineName(p.engine || result.result.engine.name);
    const notes = [
      ...p.warnings.map(w => h("p", { class: "alert" }, icon("flag"), h("span", {}, L("The engine reported: ", "ตัวอ่านแจ้งว่า: "), pageWarning(w)))),
      p.source !== "ocr" && h("p", { class: "muted small" }, L("This text comes from the PDF itself, not from OCR. It has no scores and no line positions.", "ข้อความนี้ฝังมากับ PDF ไม่ได้มาจาก OCR จึงไม่มีคะแนนและตำแหน่งบรรทัด")),
    ];
    footer = h("div", { class: "reader-foot" });
    const head = h("div", { class: "reader-head" },
      h("div", { class: "row spread" }, h("h2", {}, total > 1 ? L(`Text, page ${page} of ${total}`, `ข้อความ หน้า ${page} จาก ${total}`) : L("Text", "ข้อความ")),
        button(mode === "lines" ? L("Edit as one text", "แก้เป็นข้อความเดียว") : L("Edit line by line", "แก้ทีละบรรทัด"), () => { const t = nowText(); mode = mode === "lines" ? "whole" : "lines"; draw(t); }, { kind: "quiet", disabled: mode === "whole" && !content.trim() })),
      notes,
      p.source === "ocr" && lines.length > 0 && mode === "lines" && h("div", { class: "row spread score-note" },
        h("p", { class: "small" }, L(`Read by ${reader}. `, `อ่านโดย ${reader} `), low ? L(`${fmtNum(low)} of ${fmtNum(lines.length)} lines score under 60. `, `${fmtNum(low)} จาก ${fmtNum(lines.length)} บรรทัดได้คะแนนต่ำกว่า 60 `) : L("No line scores under 60. ", "ไม่มีบรรทัดที่ได้คะแนนต่ำกว่า 60 "),
          h("span", { class: "muted" }, L("The score is how sure the engine is. A high score can still be a wrong number.", "คะแนนคือความมั่นใจของตัวอ่าน คะแนนสูงก็ยังมีตัวเลขผิดได้"))),
        low > 0 && button(L("Next low score", "คะแนนต่ำถัดไป"), nextLow, { icon: "down", title: "Alt + ↓" })));

    if (mode === "whole") {
      whole = h("textarea", { class: "whole doc-text", "aria-label": L(`Text of page ${page}`, `ข้อความหน้า ${page}`), spellcheck: "false", oninput: drawFooter, placeholder: L("OCR found no text here. Type what you see in the original.", "OCR ไม่พบข้อความในหน้านี้ พิมพ์ตามที่เห็นในต้นฉบับ") });
      whole.value = content; rows = []; active = -1;
      list = whole;
    } else {
      rows = toRows(content, lines);
      list = h("ol", { class: "lines" }, rows.map((r, i) => (r.blank ? null : lineRow(r, i, lines))));
      const used = new Set(rows.map(r => r.ocr)), missing = lines.filter((l, i) => l.text.trim() && !used.has(i));
      if (missing.length) list = h("div", {}, list, h("details", { class: "missing" }, h("summary", {}, L(`${missing.length} OCR line${missing.length > 1 ? "s are" : " is"} not in this version`, `มี ${missing.length} บรรทัดจาก OCR ที่ไม่อยู่ในฉบับนี้`)), h("ul", { class: "doc-text" }, missing.map(l => h("li", {}, l.text)))));
    }
    text.replaceChildren(head, h("div", { class: "reader-body" }, list), footer);
    rows.forEach(r => r.input && grow(r.input));
    drawFooter();
  }

  const grow = t => { t.style.height = "auto"; t.style.height = t.scrollHeight + "px"; };

  function lineRow(r, i, lines) {
    const line = r.ocr == null ? null : lines[r.ocr];
    r.input = h("textarea", { class: "doc-text", rows: "1", spellcheck: "false", "aria-label": L(`Line ${i + 1}`, `บรรทัด ${i + 1}`) + (line?.confidence != null ? L(`, engine score ${line.confidence}`, ` คะแนน ${line.confidence}`) : ""),
      onfocus: () => activate(i), oninput: () => { r.text = r.input.value = r.input.value.replace(/\n/g, " "); grow(r.input); mark(); drawFooter(); },
      onkeydown: e => {
        if (e.isComposing) return;
        const step = e.key === "Enter" || (e.key === "ArrowDown" && atEdge(r.input, 1)) ? 1 : e.key === "ArrowUp" && atEdge(r.input, -1) ? -1 : 0;
        if (step && !e.altKey && !e.ctrlKey && !e.metaKey) { e.preventDefault(); let j = i + step; while (rows[j]?.blank) j += step; focusRow(j); }
      } });
    r.input.value = r.text;
    const was = h("p", { class: "was" }), drawn = h("div", { class: "formulas" }), li = h("li", { class: "line" + (line && isLow(line) ? " low" : "") + (rows[i - 1]?.blank ? " para" : "") },
      h("span", { class: "score", title: line?.confidence != null ? L("Engine score, 0 to 100", "คะแนนจากตัวอ่าน 0 ถึง 100") : line ? null : L("Typed by a person. No position in the original.", "คนพิมพ์เอง ไม่มีตำแหน่งในต้นฉบับ"), "aria-hidden": "true" }, line?.confidence != null ? Math.floor(line.confidence) : line ? "" : icon("plus")),
      h("div", { class: "line-main" }, r.input, drawn, was));
    r.li = li;
    const mark = () => {
      const changed = line && r.text !== line.text;
      li.classList.toggle("changed", !line || changed);
      const found = formulasIn(r.text).join("\n");
      if (drawn.dataset.source !== found) { // the formula as it looks, to compare with the original
        drawn.dataset.source = found;
        drawn.replaceChildren(...formulasIn(r.text).map(f => math(f) || h("span", { class: "muted small" }, L("This formula cannot be drawn here. Check its LaTeX.", "แสดงรูปสูตรนี้ไม่ได้ ตรวจจากโค้ด LaTeX"))));
      }
      was.replaceChildren(...(changed ? [h("span", {}, L("OCR read: ", "OCR อ่านได้: "), h("span", { class: "doc-text" }, line.text)), button(L("Use this", "ใช้ข้อความนี้"), () => { r.input.value = r.text = line.text; grow(r.input); mark(); drawFooter(); r.input.focus(); }, { kind: "quiet", icon: "undo" })] : []));
    };
    mark();
    return li;
  }
  const atEdge = (t, dir) => t.selectionStart === t.selectionEnd && (dir > 0 ? t.selectionEnd === t.value.length : t.selectionStart === 0);

  function activate(i) {
    if (i === active) return;
    rows[active]?.li?.classList.remove("active"); rows[active]?.li?.querySelector(".crop")?.remove();
    active = i;
    rows[i].li.classList.add("active");
    viewer.mark(rows[i].ocr ?? -1);
    drawCrop(i);
    rows[i].li.scrollIntoView({ block: "nearest" }); // the strip made the row taller
  }
  function drawCrop(i) {
    const r = rows[i], line = r.ocr == null ? null : ocrLines(page)[r.ocr];
    if (!cropUrl || !line?.bbox || r.li.querySelector(".crop")) return;
    r.li.querySelector(".line-main").prepend(lineCrop(cropUrl, line, ocrPage(page), r.input.offsetWidth));
  }
  function focusRow(i) {
    if (!rows[i]?.input) return;
    if (split.dataset.show !== "text") showPane("text");
    rows[i].input.focus({ preventScroll: true });
    rows[i].li.scrollIntoView({ block: "nearest" });
  }
  function nextLow() {
    const lines = ocrLines(page), from = active;
    const isNext = r => r.ocr != null && isLow(lines[r.ocr]);
    const i = rows.findIndex((r, k) => k > from && isNext(r));
    focusRow(i >= 0 ? i : rows.findIndex(isNext));
  }

  // ------------------------------------------------------------ saving
  let nextDoc = null;
  function drawFooter() {
    const s = saved(page), changed = dirty(), checked = s.label === "HUMAN_VERIFIED";
    const status = changed ? h("strong", { class: "unsaved" }, L("Not saved yet", "ยังไม่บันทึก")) : h("span", { class: "state", "data-state": needsCheck(page) ? "needs_review" : checked ? "verified" : "unverified" }, LABELS[s.label]());
    const next = result.pages.find(x => x.page > page && x.label !== "HUMAN_VERIFIED") || result.pages.find(x => x.label !== "HUMAN_VERIFIED" && x.page !== page);
    const key = JSON.stringify([changed, s.label, next?.page, nextDoc?.id]);
    if (footer.dataset.key === key) return; // typing should not rebuild the buttons
    footer.dataset.key = key;
    footer.replaceChildren(...[status, h("div", { class: "row" },
      s.label !== "OCR_DERIVED" && !changed && button(L("Go back to OCR text", "กลับไปใช้ข้อความ OCR"), revert, { kind: "quiet", icon: "undo" }),
      (changed || s.label !== "NEEDS_SOURCE_VERIFICATION") && button(changed ? L("Save and flag", "บันทึกและทำเครื่องหมาย") : L("Flag page", "ทำเครื่องหมาย"), () => save("NEEDS_SOURCE_VERIFICATION"), { icon: "flag", title: L("For a page that needs another look at the source", "สำหรับหน้าที่ต้องกลับไปดูต้นฉบับอีกครั้ง") }),
      (changed || !checked) && button(changed ? L("Save as checked", "บันทึกว่าตรวจแล้ว") : L("Mark as checked", "ตรวจแล้ว ถูกต้อง"), () => save("HUMAN_VERIFIED"), { kind: "primary", icon: "check", title: "Ctrl + S" }),
      !changed && checked && (next ? button(L(`Go to page ${next.page}`, `ไปหน้า ${next.page}`), () => goTo(next.page), { kind: "primary" }) : nextDoc && link(L("Next document to check", "เอกสารถัดไปที่ต้องตรวจ"), "#/doc/" + nextDoc.id, { kind: "primary" })))]);
  }

  async function save(status) {
    if (busy) return;
    busy = true;
    const at = page, sent = nowText();
    try {
      await sendJson("PUT", `${base}/pages/${at}/correction`, { text: sent, status });
      await refresh();
      notify(status === "HUMAN_VERIFIED" ? L(`Page ${at} saved as checked. The OCR text is kept.`, `บันทึกหน้า ${at} ว่าตรวจแล้ว ข้อความ OCR เดิมยังเก็บไว้`) : L(`Page ${at} saved and flagged`, `บันทึกและทำเครื่องหมายหน้า ${at} แล้ว`));
    } finally { busy = false; }
  }
  async function revert() {
    if (!(await confirmDialog(L("Go back to the OCR text?", "กลับไปใช้ข้อความ OCR หรือไม่"), L("Your saved text for this page stops being used. It stays in the correction history.", "ข้อความที่บันทึกไว้ของหน้านี้จะไม่ถูกใช้ แต่ยังอยู่ในประวัติการแก้ไข"), L("Go back to OCR text", "กลับไปใช้ข้อความ OCR")))) return;
    await api(`${base}/pages/${page}/correction`, { method: "DELETE" });
    await refresh();
    draw(saved(page).final_text); active = -1; viewer.mark(-1);
  }
  async function refresh() {
    ({ doc, result } = await onsaved());
    pageStrip(); drawFooter();
    nextDoc = (await getJson("/api/documents?status=needs_review&limit=2").catch(() => [])).find(d => d.id !== doc.id) || null;
    drawFooter();
  }

  function onKey(e) {
    if (document.querySelector("dialog[open]")) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (dirty() || saved(page).label !== "HUMAN_VERIFIED") save("HUMAN_VERIFIED").catch(err => notify(err.message, "error")); }
    else if (e.altKey && e.key === "ArrowDown" && mode === "lines") { e.preventDefault(); nextLow(); }
  }
  document.addEventListener("keydown", onKey);
  const growAll = () => rows.forEach(r => r.input && grow(r.input));
  const resize = new ResizeObserver(growAll);
  resize.observe(text);
  document.fonts.addEventListener("loadingdone", growAll); // lines wrap differently once the font is there

  // Start where the reader most likely wants to be: the asked page, the searched words, or the first page to check.
  const found = query ? looseRegExp(query) : null;
  const first = startPage || (found && result.pages.find(p => found.test(p.final_text))?.page) || result.pages.find(p => needsCheck(p.page))?.page || 1;
  openPage(Math.min(total, Math.max(1, first)));
  requestAnimationFrame(() => {
    if (!found) return;
    const i = rows.findIndex(r => !r.blank && found.test(r.text));
    if (i >= 0) focusRow(i);
  });

  return { el, dirty, destroy() { document.removeEventListener("keydown", onKey); resize.disconnect(); document.fonts.removeEventListener("loadingdone", growAll); } };
}
