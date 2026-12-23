// Shared basics: DOM helper, language, API client, formatting. No framework and no build step.

export const $ = (selector, root = document) => root.querySelector(selector);

/** h("a", {class, href, onclick, ...}, ...children). Text is always set as text, never as HTML. */
export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter(x => x != null && x !== false));
  return el;
}

// ---------------------------------------------------------------- language
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private window */ } },
};
export let lang = store.get("ocrLang") || ((navigator.language || "").startsWith("th") ? "th" : "en");
export function setLang(v) { lang = v; store.set("ocrLang", v); document.documentElement.lang = v; }
setLang(lang);
/** The text in the current language. Both versions sit next to each other in the code. */
export const L = (en, th) => (lang === "th" ? th : en);

// ---------------------------------------------------------------- API
let key = store.get("ocrKey") || "";
export const getKey = () => key;
export function setKey(v) { key = v.trim(); store.set("ocrKey", key); }
export const authHeaders = () => (key ? { Authorization: "Bearer " + key } : {});

export class ApiError extends Error {
  constructor(status, code, message) { super(message); this.status = status; this.code = code; }
}
export const parseError = (status, text) => {
  try { const { error } = JSON.parse(text); return new ApiError(status, error.code, error.message); }
  catch { return new ApiError(status, "http_error", `HTTP ${status}`); }
};
export async function api(path, opts = {}) {
  let r;
  try {
    r = await fetch(path, { ...opts, headers: { ...authHeaders(), ...opts.headers } });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError(0, "offline", L("Cannot reach the server. Check that it is running, then try again.", "ติดต่อเซิร์ฟเวอร์ไม่ได้ ตรวจว่าเซิร์ฟเวอร์เปิดอยู่แล้วลองอีกครั้ง"));
  }
  if (!r.ok) throw parseError(r.status, await r.text());
  return r;
}
export const getJson = async (path, opts) => (await api(path, opts)).json();
export const sendJson = (method, path, body) =>
  api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// ---------------------------------------------------------------- server facts (/health), loaded once
export const server = { info: null };
export async function loadServer() { server.info = await getJson("/health"); }

// ---------------------------------------------------------------- formatting
const locale = () => (lang === "th" ? "th-TH" : "en-GB");
export const fmtNum = n => Number(n).toLocaleString(locale());
export const fmtSize = n => (n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(0) + " KB" : (n / 1048576).toFixed(1) + " MB");
export const fmtTime = s => (s ? new Date(s).toLocaleString(locale(), { dateStyle: "medium", timeStyle: "medium" }) : "–");
export function fmtAgo(s) {
  const min = Math.round((Date.now() - new Date(s)) / 60000);
  const rtf = new Intl.RelativeTimeFormat(lang, { numeric: "auto" });
  if (min < 1) return L("just now", "เมื่อสักครู่");
  if (min < 60) return rtf.format(-min, "minute");
  if (min < 1440) return rtf.format(-Math.round(min / 60), "hour");
  if (min < 14400) return rtf.format(-Math.round(min / 1440), "day");
  return new Date(s).toLocaleDateString(locale(), { dateStyle: "medium" });
}
export const seconds = d => (d.started_at && d.completed_at ? (new Date(d.completed_at) - new Date(d.started_at)) / 1000 : null);
export const pagesText = n => (n == null ? "" : L(`${fmtNum(n)} page${n === 1 ? "" : "s"}`, `${fmtNum(n)} หน้า`));
export const docsText = n => L(`${fmtNum(n)} document${n === 1 ? "" : "s"}`, `${fmtNum(n)} เอกสาร`);

/** Pattern that finds `query` the way the server does: ignoring case and spacing. */
export function looseRegExp(query) {
  const chars = [...query.replace(/\s+/g, "")].map(c => c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return chars.length ? new RegExp(chars.join("\\s*"), "i") : null;
}

export async function sha256(file) {
  if (!globalThis.crypto?.subtle) return null; // only offered on https and localhost
  const hash = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, "0")).join("");
}

export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = h("a", { href: url, download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
