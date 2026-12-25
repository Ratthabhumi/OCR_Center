// Shows a LaTeX formula as MathML, which browsers draw by themselves. It knows what the formula reader writes,
// not all of LaTeX. math() returns null for anything else, and the screen then shows only the source.

const NS = "http://www.w3.org/1998/Math/MathML";
const m = (tag, attrs, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};

const LETTERS = Object.fromEntries(("alpha α beta β gamma γ delta δ epsilon ϵ varepsilon ε zeta ζ eta η theta θ vartheta ϑ iota ι kappa κ lambda λ mu μ nu ν xi ξ pi π rho ρ sigma σ varsigma ς tau τ upsilon υ phi ϕ varphi φ chi χ psi ψ omega ω "
  + "Gamma Γ Delta Δ Theta Θ Lambda Λ Xi Ξ Pi Π Sigma Σ Upsilon Υ Phi Φ Psi Ψ Omega Ω infty ∞ partial ∂ nabla ∇ ell ℓ hbar ℏ emptyset ∅ Re ℜ Im ℑ").split(" ").reduce((all, x, i, a) => (i % 2 ? all : [...all, [x, a[i + 1]]]), []));
const SIGNS = Object.fromEntries(("times × cdot · div ÷ pm ± mp ∓ le ≤ leq ≤ ge ≥ geq ≥ ne ≠ neq ≠ approx ≈ sim ∼ simeq ≃ equiv ≡ propto ∝ to → rightarrow → leftarrow ← Rightarrow ⇒ Leftrightarrow ⇔ mapsto ↦ in ∈ notin ∉ subset ⊂ subseteq ⊆ cup ∪ cap ∩ forall ∀ exists ∃ "
  + "sum ∑ prod ∏ int ∫ oint ∮ ldots … cdots ⋯ dots … vdots ⋮ ddots ⋱ prime ′ star ⋆ ast ∗ circ ∘ bullet • mid | vert | Vert ‖ langle ⟨ rangle ⟩ lfloor ⌊ rfloor ⌋ lceil ⌈ rceil ⌉ lbrace { rbrace } colon : ll ≪ gg ≫ perp ⊥ wedge ∧ vee ∨ neg ¬ oplus ⊕ otimes ⊗").split(" ").reduce((all, x, i, a) => (i % 2 ? all : [...all, [x, a[i + 1]]]), []));
const BIG = new Set(["sum", "prod", "lim", "max", "min", "sup", "inf"]);
const NAMES = new Set("ln log exp sin cos tan sec csc cot arcsin arccos arctan sinh cosh tanh max min sup inf lim det dim arg Pr".split(" "));
const FONTS = { mathrm: "normal", operatorname: "normal", text: "normal", textrm: "normal", mbox: "normal", mathsf: "normal", mathbf: "bold", boldsymbol: "bold", mathit: "", mathcal: "", mathbb: "", mathscr: "", mathfrak: "", bf: "bold", rm: "normal" };
const SPACES = { ",": "0.17em", ":": "0.22em", ";": "0.28em", " ": "0.3em", "!": "0", quad: "1em", qquad: "2em" };
const ACCENTS = { hat: "^", widehat: "^", bar: "¯", overline: "¯", tilde: "~", widetilde: "~", vec: "→", dot: "˙", ddot: "¨" };
const SIZES = /^(big|Big|bigg|Bigg|large|Large|small|normalsize|displaystyle|textstyle|scriptstyle|limits|nolimits|left|right|middle)[lrm]?$/;

function parser(source) {
  const tokens = source.match(/\\[A-Za-z]+\*?|\\[^]|\d+(?:[.,]\d+)*|[^\s]/gu) || [];
  let at = 0, font = "";
  const peek = () => tokens[at];
  const fail = () => { throw new Error("unknown LaTeX"); };
  const need = t => { if (tokens[at++] !== t) fail(); };

  function group() { // one argument: {…} or a single item
    if (peek() !== "{") return atom() || m("mrow");
    at++;
    const row = m("mrow", null, ...items("}"));
    need("}");
    return row;
  }
  function items(...ends) {
    const out = [];
    while (at < tokens.length && !ends.includes(peek())) {
      let base = peek() === "^" || peek() === "_" ? m("mrow") : atom();
      let sub, sup;
      while (["^", "_", "'"].includes(peek())) {
        const t = tokens[at++];
        if (t === "_") { if (sub) fail(); sub = group(); }
        else { const part = t === "'" ? m("mo", null, "′") : group(); sup = sup ? m("mrow", null, sup, part) : part; }
      }
      if (!base) { if (sub || sup) base = m("mrow"); else continue; }
      const under = base.dataset.big !== undefined;
      out.push(sub && sup ? m(under ? "munderover" : "msubsup", null, base, sub, sup) : sub ? m(under ? "munder" : "msub", null, base, sub) : sup ? m(under ? "mover" : "msup", null, base, sup) : base);
    }
    return out;
  }
  function styled(kind) {
    const before = font;
    font = kind;
    const el = group();
    font = before;
    return el;
  }
  const letter = ch => m("mi", font === "normal" || /[\u0391-\u03a9]/.test(ch) ? { mathvariant: "normal" } : font === "bold" ? { style: "font-weight:700" } : null, ch);

  function atom() {
    const t = tokens[at++];
    if (t === undefined || t === "}" || t === "&") fail();
    if (t === "{") { at--; return group(); }
    if (t === "~") return m("mspace", { width: SPACES[" "] });
    if (/^\d/.test(t)) return m("mn", null, t);
    if (/^\p{L}$/u.test(t)) return letter(t);
    if (t[0] !== "\\") return m("mo", "()[]|/".includes(t) ? { stretchy: "false" } : null, t === "-" ? "−" : t === "*" ? "∗" : t);
    const name = t.slice(1).replace(/\*$/, "");
    if (name in SPACES) return m("mspace", { width: SPACES[name] });
    if (SIZES.test(name)) { if (peek() === ".") at++; return null; } // \left. has no sign
    if (name in LETTERS) return letter(LETTERS[name]);
    if (name in SIGNS) { const el = m("mo", null, SIGNS[name]); if (BIG.has(name)) el.dataset.big = ""; return el; }
    if (NAMES.has(name)) { const el = m("mi", { mathvariant: "normal" }, name); if (BIG.has(name)) el.dataset.big = ""; return el; }
    if (name in FONTS) {
      const el = styled(FONTS[name]);
      if (name === "operatorname" && BIG.has(el.textContent)) el.dataset.big = "";
      return el;
    }
    if (["frac", "dfrac", "tfrac"].includes(name)) return m("mfrac", null, group(), group());
    if (name === "binom") return m("mrow", null, m("mo", null, "("), m("mfrac", { linethickness: "0" }, group(), group()), m("mo", null, ")"));
    if (name === "sqrt") {
      if (peek() !== "[") return m("msqrt", null, group());
      at++;
      const degree = m("mrow", null, ...items("]"));
      need("]");
      return m("mroot", null, group(), degree);
    }
    if (name in ACCENTS) return m("mover", { accent: "true" }, group(), m("mo", null, ACCENTS[name]));
    if (name === "underline") return m("munder", null, group(), m("mo", null, "_"));
    if (name === "phantom") return m("mphantom", null, group());
    if (name === "begin") return table();
    if (["{", "}", "%", "$", "#", "&", "_"].includes(name)) return m("mo", { stretchy: "false" }, name);
    if (name === "|") return m("mo", null, "‖");
    return fail();
  }
  function word() { need("{"); let s = ""; while (at < tokens.length && peek() !== "}") s += tokens[at++]; need("}"); return s; }
  function table() {
    const name = word().replace("*", "");
    const [open, close] = { array: ["", ""], aligned: ["", ""], matrix: ["", ""], pmatrix: ["(", ")"], bmatrix: ["[", "]"], vmatrix: ["|", "|"], cases: ["{", ""] }[name] || fail();
    if (name === "array") word(); // column alignment
    const rows = [[]];
    while (peek() !== "\\end") {
      if (at >= tokens.length) fail();
      rows.at(-1).push(m("mtd", null, ...items("&", "\\\\", "\\end")));
      if (peek() === "&") at++; else if (peek() === "\\\\") { at++; if (peek() !== "\\end") rows.push([]); }
    }
    at++; word();
    return m("mrow", null, open && m("mo", null, open), m("mtable", null, ...rows.map(r => m("mtr", null, ...r))), close && m("mo", null, close));
  }
  const all = items();
  if (at < tokens.length) fail();
  return all;
}

/** A <math> element for one formula, or null when it holds something this file does not know. */
export function math(latex) {
  try { return m("math", { display: "inline" }, m("mstyle", { displaystyle: "true" }, ...parser(latex))); } catch { return null; }
}

/** The formulas in a line of text: each stands between two $ signs and holds a command, _ or ^. "$5 to $7" is not one. */
export const formulasIn = text => [...text.matchAll(/\$([^$]+)\$/g)].map(f => f[1]).filter(f => /[\\_^]/.test(f));
