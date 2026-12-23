// Which line of a (possibly corrected) text came from which OCR line. Pure functions.

/** For each line in `now`, the index of its line in `ocr`, or null when that is not certain.
 *  Equal lines anchor the match. Between anchors, lines pair up only if both sides have the
 *  same number of them; otherwise a box could point at the wrong place, so there is none. */
export function matchLines(ocr, now) {
  const links = new Array(now.length).fill(null);
  let start = 0;
  while (start < Math.min(ocr.length, now.length) && ocr[start] === now[start]) { links[start] = start; start++; }
  let a = ocr.length, b = now.length;
  while (a > start && b > start && ocr[a - 1] === now[b - 1]) links[--b] = --a;
  const n = a - start, m = b - start;
  const pair = (i0, i1, j0, j1) => { if (i1 - i0 === j1 - j0) for (let k = 0; k < i1 - i0; k++) links[j0 + k] = i0 + k; };
  if (n === 0 || m === 0) return links;
  if (n * m > 1_000_000) { pair(start, a, start, b); return links; }
  // Longest common subsequence of what is left.
  const t = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
    t[i][j] = ocr[start + i] === now[start + j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
  let i = 0, j = 0, gi = 0, gj = 0;
  while (i < n && j < m) {
    if (ocr[start + i] === now[start + j]) {
      pair(start + gi, start + i, start + gj, start + j);
      links[start + j] = start + i; i++; j++; gi = i; gj = j;
    } else if (t[i + 1][j] >= t[i][j + 1]) i++; else j++;
  }
  pair(start + gi, a, start + gj, b);
  return links;
}

/** Splits text into rows: {text, ocr: index | null}, or {blank: true} between paragraphs. */
export function toRows(text, ocrLines) {
  const parts = text.split("\n");
  const links = matchLines(ocrLines.map(l => l.text), parts.filter(p => p.trim()));
  let k = 0;
  return parts.map(p => (p.trim() ? { text: p, ocr: links[k++] } : { blank: true }));
}
/** The reverse. A line that was emptied is left out. */
export const fromRows = rows => rows.filter(r => r.blank || r.text.trim()).map(r => (r.blank ? "" : r.text)).join("\n");
