// The original page, with the lines OCR found drawn over it.
import { h, L, api } from "./core.js";
import { button } from "./ui.js";

const LOW = 60; // same threshold as the server's low-confidence warning
export const isLow = line => line.confidence != null && line.confidence < LOW;
const BROWSER_SHOWS = ["image/png", "image/jpeg", "image/webp", "image/bmp"];

/** Loads page images once per document and keeps them until close(). */
export function pageSource(doc) {
  const urls = new Map();
  const whole = BROWSER_SHOWS.includes(doc.mime_type) && (doc.page_count ?? 1) === 1;
  return {
    get(page) {
      if (!urls.has(page)) {
        const url = api(`/api/documents/${doc.id}/${whole ? "original" : `pages/${page}/image`}`).then(r => r.blob()).then(b => URL.createObjectURL(b));
        url.catch(() => urls.delete(page)); // a failed page can be asked for again
        urls.set(page, url);
      }
      return urls.get(page);
    },
    close() { // a little later, because an image may still be loading from its address
      const old = [...urls.values()]; urls.clear();
      setTimeout(() => old.forEach(u => u.then(url => URL.revokeObjectURL(url), () => {})), 5000);
    },
  };
}

export function createViewer({ source, onpick }) {
  let zoom = 1, page = 0, boxes = [], sheetRatio = 1;
  const img = h("img", { alt: "" });
  const sheet = h("div", { class: "sheet", hidden: true }, img);
  const message = h("p", { class: "viewer-message", role: "status" });
  const port = h("div", { class: "viewer-port", tabindex: "0", role: "region", "aria-label": L("Original page. Use + and − to zoom, arrow keys to move.", "หน้าต้นฉบับ กด + และ − เพื่อซูม ปุ่มลูกศรเพื่อเลื่อน") }, sheet, message);
  const zoomText = h("output", { "aria-label": L("Zoom", "ซูม") });

  const setZoom = z => {
    const cx = (port.scrollLeft + port.clientWidth / 2) / port.scrollWidth, cy = (port.scrollTop + port.clientHeight / 2) / port.scrollHeight;
    zoom = Math.min(5, Math.max(0.25, z));
    sheet.style.width = zoom * 100 + "%";
    zoomText.textContent = Math.round(zoom * 100) + "%";
    port.scrollTo(cx * port.scrollWidth - port.clientWidth / 2, cy * port.scrollHeight - port.clientHeight / 2);
  };
  const fitPage = () => setZoom(Math.min(1, (port.clientHeight - 32) / ((port.clientWidth - 32) * sheetRatio)));
  port.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const act = { "+": () => setZoom(zoom * 1.25), "=": () => setZoom(zoom * 1.25), "-": () => setZoom(zoom / 1.25), 0: () => setZoom(1) }[e.key];
    if (act) { e.preventDefault(); act(); }
  });
  let drag = null; // hold the mouse button to move the page; touch scrolls by itself
  port.addEventListener("pointerdown", e => { if (e.pointerType === "mouse" && e.button === 0) drag = { x: e.clientX, y: e.clientY, left: port.scrollLeft, top: port.scrollTop, moved: false }; });
  port.addEventListener("pointermove", e => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 5) return;
    if (!drag.moved) { drag.moved = true; port.setPointerCapture(e.pointerId); }
    port.scrollTo(drag.left - dx, drag.top - dy);
  });
  const release = () => { drag = null; };
  port.addEventListener("pointerup", release); port.addEventListener("pointercancel", release);
  img.addEventListener("dragstart", e => e.preventDefault());

  const el = h("section", { class: "viewer", "aria-label": L("Original", "ต้นฉบับ") },
    h("div", { class: "viewer-bar" }, h("h2", {}, L("Original", "ต้นฉบับ")), h("div", { class: "row tight" },
      button("", () => setZoom(zoom / 1.25), { icon: "minus", kind: "quiet", label: L("Zoom out", "ซูมออก") }), zoomText,
      button("", () => setZoom(zoom * 1.25), { icon: "plus", kind: "quiet", label: L("Zoom in", "ซูมเข้า") }),
      button(L("Fit width", "พอดีความกว้าง"), () => setZoom(1), { kind: "quiet" }), button(L("Fit page", "พอดีหน้า"), fitPage, { kind: "quiet" }))), port);

  /** lines: [{bbox, confidence}] in page pixels, or null when this page has no positions. */
  async function show(n, lines, size) {
    page = n; boxes = [];
    sheet.hidden = true; sheet.replaceChildren(img); message.hidden = false;
    message.textContent = L("Loading the page…", "กำลังโหลดหน้า…");
    img.alt = L(`Original, page ${n}`, `ต้นฉบับ หน้า ${n}`);
    let url;
    try { url = await source.get(n); img.src = url; await img.decode(); }
    catch (e) {
      if (page === n) message.textContent = L("This page cannot be shown here. ", "แสดงหน้านี้ไม่ได้ ") + (e.status ? e.message : "");
      return null;
    }
    if (page !== n) return null;
    message.hidden = true; sheet.hidden = false;
    sheetRatio = img.naturalHeight / img.naturalWidth;
    setZoom(zoom); port.scrollTo(0, 0);
    // Only draw boxes when they were measured on a page of this shape.
    if (!lines || !size?.width || Math.abs(size.height / size.width / sheetRatio - 1) > 0.02) return null;
    boxes = lines.map((ln, i) => {
      if (!ln.bbox) return null;
      const [x0, y0, x1, y1] = ln.bbox, pc = (v, of) => (100 * v) / of + "%";
      const box = h("i", { class: "box" + (isLow(ln) ? " low" : ""), onclick: () => { if (!drag?.moved) onpick(i); } });
      Object.assign(box.style, { left: pc(x0, size.width), top: pc(y0, size.height), width: pc(x1 - x0, size.width), height: pc(y1 - y0, size.height) });
      return box;
    });
    sheet.append(...boxes.filter(Boolean));
    return url;
  }

  function mark(i) {
    boxes.forEach((b, j) => b?.classList.toggle("on", i === j));
    const b = boxes[i];
    if (!b || !port.clientHeight) return;
    const top = b.offsetTop + sheet.offsetTop, left = b.offsetLeft + sheet.offsetLeft;
    const visible = top > port.scrollTop + 20 && top + b.offsetHeight < port.scrollTop + port.clientHeight - 20 && left >= port.scrollLeft && left < port.scrollLeft + port.clientWidth;
    if (!visible) port.scrollTo({ top: top - port.clientHeight / 2, left: Math.max(0, left - 24), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }
  setZoom(1);
  return { el, show, mark };
}

/** The strip of the original that one line was read from. */
export function lineCrop(url, line, size, maxWidth) {
  const [x0, y0, x1, y1] = line.bbox, pad = (y1 - y0) * 0.25;
  const x = Math.max(0, x0 - pad), y = Math.max(0, y0 - pad), w = Math.min(size.width, x1 + pad) - x, ht = Math.min(size.height, y1 + pad) - y;
  const scale = Math.min(maxWidth / w, 56 / ht);
  const img = h("img", { src: url, alt: "", draggable: "false" });
  Object.assign(img.style, { width: size.width * scale + "px", height: size.height * scale + "px", left: -x * scale + "px", top: -y * scale + "px" });
  const el = h("div", { class: "crop", role: "img", "aria-label": L("This line in the original", "บรรทัดนี้ในต้นฉบับ") }, img);
  Object.assign(el.style, { width: w * scale + "px", height: ht * scale + "px" });
  return el;
}
