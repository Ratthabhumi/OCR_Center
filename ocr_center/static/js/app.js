// Shell: navigation, routes, sign-in with an API key, and drop-anywhere upload.
import { $, h, L, lang, setLang, getKey, setKey, getJson, loadServer, server, fmtNum } from "./core.js";
import { icon, button, link, openDialog, confirmDialog, engineName, errorState, loading, notify } from "./ui.js";
import { overview } from "./views/overview.js";
import { uploadView, addFiles } from "./views/upload.js";
import { documents } from "./views/documents.js";
import { documentView } from "./views/document.js";
import { developers, accuracy } from "./views/reference.js";

const ROUTES = [
  [/^\/$/, overview, "overview"],
  [/^\/upload$/, uploadView, "upload"],
  [/^\/documents$/, documents, "documents"],
  [/^\/doc\/([0-9a-f-]+)(?:\/(details|json))?$/, documentView, "documents"],
  [/^\/developers$/, developers, "developers"],
  [/^\/accuracy$/, accuracy, "accuracy"],
];

let current = null; // {view, hash}; view: {el, title, dirty?(), destroy?()}
let shownHash = null;

function route() {
  const [path, query = ""] = (location.hash.slice(1) || "/").split("?");
  for (const [pattern, view, name] of ROUTES) {
    const m = pattern.exec(path);
    if (m) return { view, name, args: m.slice(1), params: new URLSearchParams(query) };
  }
  return { view: overview, name: "overview", args: [], params: new URLSearchParams() };
}

async function render() {
  if (location.hash === shownHash && current) return;
  if (current?.dirty?.() && !(await confirmLeave())) { history.replaceState(null, "", shownHash || "#/"); return; }
  shownHash = location.hash;
  draw();
}
const confirmLeave = () => confirmDialog(L("Leave without saving?", "ออกโดยไม่บันทึกหรือไม่"),
  L("Your changes on this page have not been saved.", "สิ่งที่คุณแก้ในหน้านี้ยังไม่ได้บันทึก"), L("Leave without saving", "ออกโดยไม่บันทึก"), { kind: "danger" });

function draw() {
  current?.destroy?.();
  const r = route();
  const toCheck = r.params.get("status") === "needs_review";
  document.querySelectorAll("[data-nav]").forEach(a => {
    const on = a.dataset.nav === (toCheck && r.name === "documents" ? "to-check" : r.name);
    on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  });
  current = r.view({ args: r.args, params: r.params, refreshCounts });
  const main = $("#main");
  main.replaceChildren(current.el);
  main.className = current.wide ? "wide" : "";
  document.title = `${current.title} | OCR_Center`;
  window.scrollTo(0, 0);
  refreshCounts();
}

/** The number next to "To check". Shown in red because it asks for a person. */
export async function refreshCounts() {
  try {
    const { states } = await getJson("/api/documents/summary");
    document.querySelectorAll(".nav-count").forEach(el => {
      el.textContent = states.needs_review ? fmtNum(states.needs_review) : "";
      el.hidden = !states.needs_review;
    });
  } catch { /* the page itself reports the problem */ }
}

function shell() {
  const nav = (name, href, ic, text, count) => h("a", { href, "data-nav": name }, icon(ic), h("span", {}, text), count && h("span", { class: "nav-count", hidden: true }));
  const info = server.info, demo = info.demo;
  const needsKey = info.auth === "api-key";
  const tools = () => [
    h("button", { type: "button", class: "rail-btn", lang: lang === "th" ? "en" : "th", onclick: switchLang }, lang === "th" ? "English" : "ภาษาไทย"),
    needsKey && h("button", { type: "button", class: "rail-btn", onclick: () => askKey() }, L("API key", "คีย์ API")),
  ];
  $("#app").replaceChildren(
    h("a", { class: "skip", href: "#main", onclick: e => { e.preventDefault(); $("#main").focus(); } }, L("Skip to content", "ข้ามไปที่เนื้อหา")),
    h("header", { class: "rail" },
      h("a", { class: "brand", href: "#/" }, "OCR", h("i", {}, "_"), "Center"),
      link(L("Upload", "อัปโหลด"), "#/upload", { kind: "primary rail-upload", icon: "upload" }),
      h("nav", { "aria-label": L("Main", "เมนูหลัก") },
        nav("overview", "#/", "overview", L("Overview", "ภาพรวม")),
        nav("to-check", "#/documents?status=needs_review", "flag", L("To check", "ต้องตรวจ"), true),
        nav("documents", "#/documents", "documents", L("Documents", "เอกสาร")),
        nav("accuracy", "#/accuracy", "gauge", L("Accuracy", "ความแม่นยำ")),
        nav("developers", "#/developers", "code", L("API and MCP", "API และ MCP"))),
      h("div", { class: "rail-foot" }, h("div", { class: "rail-tools" }, tools()),
        h("p", {}, `${engineName(info.engine.name)} ${info.engine.version}`))),
    h("div", { class: "page" },
      demo && h("div", { class: "banner" }, h("strong", {}, L("Public demo.", "เดโมสาธารณะ")), " ",
        L(`Files and results are deleted after ${demo.ttl_min} minutes. Do not upload private documents. Limit ${info.max_upload_mb} MB and ${demo.max_pages} pages. Text is read by ${engineName(info.engine.name)}.`,
          `ไฟล์และผลลัพธ์ถูกลบใน ${demo.ttl_min} นาที อย่าอัปโหลดเอกสารส่วนตัว จำกัด ${info.max_upload_mb} MB และ ${demo.max_pages} หน้า อ่านข้อความด้วย ${engineName(info.engine.name)}`), " ",
        h("a", { href: "https://github.com/Ratthabhumi/OCR_Center", target: "_blank", rel: "noopener" }, L("Source code", "ซอร์สโค้ด"))),
      h("main", { id: "main", tabindex: "-1" })),
    h("div", { id: "notice", role: "status", "aria-live": "polite" }),
    h("div", { id: "dropzone", "aria-hidden": "true" }, h("strong", {}, L("Drop to upload", "วางไฟล์เพื่ออัปโหลด"))));
}

async function switchLang() {
  if (current?.dirty?.() && !(await confirmLeave())) return;
  setLang(lang === "th" ? "en" : "th");
  shell(); draw();
}

/** With API keys on, nothing loads without one. */
async function askKey(message) {
  const saved = await openDialog(L("Enter your API key", "ใส่คีย์ API"), close => {
    const input = h("input", { id: "apiKey", type: "password", autocomplete: "off", required: true, autofocus: true });
    input.value = getKey();
    return h("form", { class: "stack", onsubmit: e => { e.preventDefault(); setKey(input.value); close(true); } },
      message && h("p", { class: "field-error", role: "alert" }, message),
      h("label", { for: "apiKey" }, L("API key from whoever runs this server. It is kept in this browser.", "คีย์จากผู้ดูแลเซิร์ฟเวอร์ คีย์จะถูกเก็บไว้ในเบราว์เซอร์นี้")), input,
      h("div", { class: "row end" }, h("button", { class: "btn primary" }, L("Continue", "ดำเนินการต่อ"))));
  });
  if (!saved) return;
  try { await getJson("/api/documents/summary"); draw(); } catch (e) { if (e.status === 401) askKey(L("The server did not accept this key.", "เซิร์ฟเวอร์ไม่รับคีย์นี้")); else notify(e.message, "error"); }
}

function dropAnywhere() {
  let depth = 0;
  const hasFiles = e => e.dataTransfer?.types.includes("Files");
  const show = on => document.body.classList.toggle("dropping", on);
  addEventListener("dragenter", e => { if (hasFiles(e)) { depth++; show(true); } });
  addEventListener("dragleave", e => { if (hasFiles(e) && --depth <= 0) { depth = 0; show(false); } });
  addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
  addEventListener("drop", e => {
    if (!hasFiles(e)) return;
    e.preventDefault(); depth = 0; show(false);
    const files = [...e.dataTransfer.files];
    location.hash = "#/upload";
    addFiles(files);
  });
}

async function start() {
  $("#app").replaceChildren(loading());
  try { await loadServer(); } catch (e) { $("#app").replaceChildren(errorState(e, start)); return; }
  shell();
  render();
  if (server.info.auth === "api-key") {
    try { await getJson("/api/documents/summary"); } catch (e) { if (e.status === 401) askKey(); }
  }
}

addEventListener("hashchange", render);
addEventListener("beforeunload", e => { if (current?.dirty?.()) e.preventDefault(); });
dropAnywhere();
start();
