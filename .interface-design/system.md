# OCR_Center interface system

Read this before changing anything the user sees. It describes the interface for version 0.2.0 and the changes after it (December 2026).

- **Source of truth for values:** [`ocr_center/static/app.css`](../ocr_center/static/app.css). If this file and the CSS disagree, the CSS is right and this file needs a fix.
- **Proposed** marks something that does not exist in the code yet. Everything else was read from the code.

## 1. Product and direction

OCR_Center is a document intelligence tool, not a marketing site. The person using it has a stack of Thai and English documents and must end up with text they can trust.

Upload → OCR → structured results → human correction → storage → retrieval → export

| Principle | What it means here |
|---|---|
| The original is the evidence | Machine text is always shown next to, or one tap from, the page it came from |
| One accent, one alarm | Royal blue is identity and action. Red means a person has to look at this, or an action destroys something |
| Flat and square | No shadows, no rounded corners, no gradients as decoration. Structure comes from lines, tint and space |
| Bold headline, quiet tool | Large Archivo headings on page level; the review workspace stays small and dense |
| Honest wording | Say what the engine did and did not do. Never imply accuracy that was not measured |

The signature of the product is the line link: a line of text, its box on the original, and the strip of the original it was read from. Protect it in every change.

The palette comes from the owner's Portfolio site, which uses the same `--royal`, `--royal-deep`, `--ink`, `--mist` and `--sky` values. Take colour and tone from there, not page layouts. Portfolio's red is `#d92d1a`; the app keeps its own `#c8230f`.

## 2. Stack and conventions

- Plain JavaScript modules and one style sheet, served by FastAPI from `ocr_center/static/`. No framework, no build step, no Tailwind, no npm packages, no component library.
- `js/core.js`: DOM helper `h()`, language, API client, formatting. `js/ui.js`: shared components. `js/views/`: one file per screen. `js/app.js`: shell and hash routes. `js/viewer.js`: the original page.
- Build elements with `h()`. It sets text as text, never as HTML.
- Every visible string is `L("English", "ไทย")`, both languages side by side.
- Fonts are self-hosted. The page policy blocks foreign scripts and `eval`; do not add CDN assets.
- There is a light theme only. Dark mode is not implemented.

Routes: `#/` overview, `#/upload`, `#/documents`, `#/doc/{id}` (review), `/details`, `/json`, `#/developers`, `#/accuracy`.

## 3. Colour

| Token | Value | Use |
|---|---|---|
| `--royal` | `#1f3fe0` | Primary action, links, focus ring, verified state, hero |
| `--royal-deep` | `#1730b4` | Primary hover, verified text |
| `--ink` | `#0a1230` | Body text, navigation rail, code, notices |
| `--mist` | `#e8edfb` | Viewer background, active line, quiet hover, banner |
| `--lavender` | `#f5f7fe` | Drop area, row hover, full-text and compare blocks |
| `--sky` | `#c6d3ff` | Search mark, text on the rail |
| `--white` | `#fff` | Page and control background |
| `--red` | `#c8230f` | Needs a person, failure, destructive action |
| `--red-wash` | `#fdeeeb` | Alert background |
| `--muted` | `#4b5678` | Secondary text |
| `--line` | `#cfd8f1` | Decorative dividers only |
| `--control` | `#7583ad` | Borders of inputs and buttons, neutral state marks |

Contrast, calculated from these values with the WCAG formula:

| Pair | Ratio | Pair | Ratio |
|---|---|---|---|
| ink on white | 18.39 | red on white | 5.67 |
| muted on white | 7.24 | red on mist | 4.84 |
| muted on mist | 6.18 | alert text on red-wash | 8.11 |
| royal on white | 7.38 | sky on ink | 12.40 |
| white on royal | 7.38 | control border on white | 3.75 |

`--line` on white is 1.42, so it must never be the only edge of a control. Use `--control` for that.

**Literals outside the tokens today:** `#17214a` (rail hover), `#202d63` (rail current), `#7f9bff` (underscore in the brand), `#8f1709` (alert text), and `rgb()` tints of royal, red and ink in the viewer, drop overlay and dialog backdrop. Reuse them only for the same purpose. *Proposed:* name the first four `--rail-hover`, `--rail-current`, `--brand-mark` and `--red-deep` the next time those rules are edited.

### Document states

Defined once in `STATES` and `stateOf()` in `ui.js`, drawn by `.state[data-state]`. Always a shape plus words, never colour alone.

| State | English / Thai | Mark |
|---|---|---|
| `needs_review` | To check / ต้องตรวจ | Solid red square, red text |
| `failed` | Failed / อ่านไม่สำเร็จ | Red outline with a diagonal, red text |
| `uploaded` | Waiting / รอคิว | Dashed outline |
| `processing` | Reading / กำลังอ่าน | Half-filled royal |
| `unverified` | Read, not checked / อ่านแล้ว ยังไม่ตรวจ | Neutral outline |
| `verified` | Checked / ตรวจแล้ว | Solid royal, royal-deep text |

Page labels come from the server and are worded in `LABELS` in `views/document.js`: `OCR_DERIVED`, `HUMAN_VERIFIED`, `NEEDS_SOURCE_VERIFICATION`.

## 4. Typography

| Token | Fonts | Use |
|---|---|---|
| `--ui` | Anuphan, then Noto Sans Thai, Leelawadee UI, system | All interface text |
| `--display` | Archivo for Latin, Anuphan for Thai | `h1`, brand, drop overlay |
| `--doc` | IBM Plex Sans Thai Looped | Document text (`.doc-text`). Looped letters keep ด/ค and ถ/ภ apart when checking OCR |

| Token | Size | Use |
|---|---|---|
| `--t-small` | 0.875rem | Labels, metadata, states |
| `--t-body` | 1rem, line height 1.55 | Body, `h3` |
| `--t-h2` | 1.25rem | Section headings |
| `--t-h1` | clamp(1.75rem … 2.5rem) | Page title |
| `--t-hero` | clamp(2.25rem … 4.25rem) | Overview headline only |

- Weights in use: 400 body, 500 quiet, 600 controls and names, 650 headings, 700 to 750 display.
- Sizes outside the scale: 1.0625rem (editable lines, hero text), 1.1875rem (`.lead`), 1.125rem (file name in the review header), 0.9375rem (snippets, tight buttons), 0.8125rem and 0.75rem (narrow rail and phone navigation). Do not add more.
- Thai headings need more line height and no negative letter spacing. The `:lang(th)` rules do this; keep them.
- `.doc-text` uses line height 1.75, so Thai vowels and tone marks do not collide.
- Numbers that change or line up use `font-variant-numeric: tabular-nums` (scores, zoom, tables).
- Reading pages stop at `76ch`, hero text at `60ch`.

## 5. Spacing, shape, layers

- Scale: `--s1` 4, `--s2` 8, `--s3` 12, `--s4` 16, `--s5` 24, `--s6` 32, `--s7` 48 px. New spacing uses these. Existing 2, 5, 6 and 10 px values are optical fixes inside one component, not extra steps.
- Radius is 0 everywhere, reset on form controls. There is no `box-shadow` in the app.
- Borders: 1px `--line` between rows, 1.5px `--control` on controls, 1.5px `--ink` above a list or under a table head, 3px royal for the current tab, 4px on the left of a flagged or changed line, 6px royal on top of a dialog.
- Layers: 4 sticky footer, 5 pane switch, 10 phone navigation, 20 notice, 30 skip link, 40 drop overlay. Dialogs use the browser's top layer.

## 6. Layout and breakpoints

| Width | Layout |
|---|---|
| 1600 px and up | Upload and the reading pages move to the middle of the space beside the rail |
| 1280 px and up | 232 px rail (`--rail`). The page fills the window; content stops at 1600 px (`--content`) and is centred. The overview hero always runs edge to edge, with its text on the content edges |
| 700 to 1279 px | 104 px rail, icon above word |
| 1000 px and up | Review fills the window; original and text scroll separately (1.05 : 1) |
| Up to 999 px | One pane at a time with a Text / Original switch; the active line still shows its strip of the original |
| Up to 699 px | Top bar plus five-item bottom navigation, 64 px high |
| Up to 359 px | Upload and header buttons become icons only, with their names kept for screen readers |

Tested widths are 320, 375, 768, 1024, 1440, 1920 and 2560. No screen may scroll sideways at any of them. Use `.columns`, `.row`, `.stack` and `.block` before writing a new layout rule, and `dvh` with a `vh` fallback for full-height areas.

## 7. Components

Look here first. Extend one of these instead of making a second version.

| Component | Where | Rules |
|---|---|---|
| Button | `button()`, `link()` in `ui.js`, `.btn` | 44 px high, 8/16 px padding, weight 600. Kinds: default, `primary`, `quiet`, `danger`, `on-royal`. Icon only: pass `label`, it becomes `.square`. The button marks itself `aria-busy` while its action runs and reports errors in a notice |
| Field | `.field`, `select()` | Label above, always visible. 44 px high, 1.5px `--control`. Error text next to the field in `.field-error` |
| Document row | `docRow()`, `docList()` | The whole row is one link: name, snippet or reason, state, metadata |
| State tag | `stateTag()` | See section 3 |
| Tabs | `.tabs` | Links with `aria-current`, because each tab has its own address |
| Dialog | `openDialog()`, `confirmDialog()` | Native `<dialog>`, at most 560 px. Closes by button, Escape or backdrop |
| Notice | `notify()` | Bottom right, one at a time. Goes away after 6 s; errors stay until closed |
| Empty, error, loading | `emptyState()`, `errorState()`, `loading()` | Empty offers a next action where there is one. Error says what happened and offers a retry |
| Table | `.table-scroll` | Scrolls inside its own focusable region |
| Facts | `.facts` | Label and value pairs in a `dl` |
| Code | `codeBlock()` | Copy button included |
| Icon | `icon()` | One 24-unit path in `PATHS`, 2 px stroke, hidden from screen readers |
| Formula | `math()`, `formulasIn()` in `js/math.js`, `.formulas` | Drawn under the editable line as MathML, by the browser, at 1.25rem. The line keeps the LaTeX, and the drawing follows it while a person types. LaTeX the file does not know gets a sentence instead of a wrong drawing |
| Viewer | `createViewer()` | Zoom 25% to 500%, drag to move, boxes only when positions fit the page |

There are no cards, drawers, tooltips or dropdown menus. Lists use lines, choices use native `<select>`, and hints use visible text or `title`. *Proposed*, only if a real need appears: a drawer should be a `<dialog>` with the same border and backdrop.

One primary button per view region. Destructive actions always ask first through `confirmDialog(…, { kind: "danger" })` and name what will be lost.

### Interaction states

| State | Treatment |
|---|---|
| Focus | 3px royal outline, 2px offset; white on the rail, hero and notices. Editable lines use a royal border instead |
| Hover | Border and text turn royal; primary turns royal-deep; quiet gets a mist fill; rows get lavender and an underlined name |
| Active / current | `aria-current` or `aria-pressed` plus a border or fill. There is no separate pressed style |
| Disabled | 45% opacity, no pointer events |
| Busy | `aria-busy`, 65% opacity, progress cursor |
| Loading | Words in a `role="status"` element; `<progress>` only for real upload progress |
| Error | Red text or notice with a way to recover |
| Success | Notice in ink, and the state tag changes |

## 8. Document workflow rules

- **Progress:** OCR has no percentage. Show Waiting, Reading or the result. Only file upload has a real progress value.
- **Confidence:** the engine score is 0 to 100 per line. Under 60 is low, the same threshold as the server. Always call it a score of how sure the engine is, never accuracy. Lines typed by a person and text taken from a PDF's own layer have no score; show none.
- **Server messages:** the server words errors in English. Pass `error` through `serverText()` in `core.js`, and add the Thai there when a new error can reach a person. API errors already go through it.
- **Engine:** name what read the page, from the page itself (`readBy()` and `engineName()` in `ui.js`), never the engine that is selected. Text from a PDF's own layer names no engine. A page that went to the fallback keeps its warning. A page where the second engine filled gaps lists what was added, so a person can check it. Where a language can be chosen, `languageHint()` says when the engine ignores it. The selected engine appears only where the text is about the server: rail, accuracy screen, demo banner.
- **Positions:** draw a box only when the server sent one and the page shape matches. A line without a position gets no box. Never estimate one.
- **Correction:** OCR text and corrected text are different things. Show what OCR read beside a changed line, with a way back.
- **Reading again:** corrections stay in use and the replaced OCR text is kept under Details, "Earlier readings". If reading again fails, the earlier result is shown with an alert that says so.
- **Identity:** history shows when and what, not who, because an API key belongs to a team.
- **Export:** each format says whether it includes corrections. Update that sentence whenever the export changes.
- **Formulas and charts:** a formula is LaTeX between `$` signs, only where the server reads formulas (`+formulas` in the engine version). Say that a symbol can be wrong. A chart gives its printed words and axis numbers, never values; do not draw or suggest them.
- **Not available today:** named fields such as invoice number or total, and table cells. Do not design screens that suggest them.
- **Measured numbers** on the accuracy screen come from `docs/benchmark.md` and always say next to them who compared the reference text with the images, and how. Do not call them checked by a person until a person has compared every line. A quick look does not count.

Keyboard in review: Enter or arrow keys move between lines, Alt + ↓ goes to the next low score, Ctrl + S saves as checked, + and − zoom the original.

## 9. Accessibility

Target: WCAG 2.2 AA. `scripts/check_ui.py --axe` runs the axe rules on nine screens in both languages at 375 and 1440 px, checks sideways scrolling at seven widths, that content is centred at 1920 and 2560, and fails any control under 32 px.

- Aim for 44 px controls. 32 px is the limit the check enforces, not the goal.
- Every icon-only control has a label. Every action works from the keyboard.
- Set `lang` on text in the other language, so Thai and English are read and shaped correctly.
- Refreshing data must not move focus: views compare the data and skip redrawing when nothing changed.
- Forced-colours mode keeps state marks visible; new state marks need the same treatment.

## 10. Motion

Motion shows a change of state. It never decorates, and it never delays reading OCR text.

- Today: a 0.12s colour transition on buttons and navigation, only under `prefers-reduced-motion: no-preference`, and a smooth scroll to the selected box that turns off with reduced motion. Nothing else moves.
- No animation on line-to-line movement, typing, saving by keyboard or page switching. These happen hundreds of times a day.
- Write new motion inside the `no-preference` query, on `transform` and `opacity`, under 200 ms. CSS only, no library.
- *Proposed*, if dialogs or notices get motion: `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)`, 150 to 200 ms in, faster out, opacity plus at most 8 px of movement.

## 11. Using the installed UI skills

This file outranks every skill. A skill may suggest a change to a token; it may not make one without a reason recorded here.

| Skill | Role | Ignore from it |
|---|---|---|
| `interface-design` | Keeps this file up to date | Shadows for elevation, radius scales, headless primitive libraries |
| `better-interface` | Ranked audit before a round of UI work. It uses the seven skills below | Any finding that only asks for a value this file already sets differently |
| `better-accessibility`, `better-layout`, `better-writing`, `better-typography` | One domain each, alone or through `better-interface` | Tailwind forms |
| `better-colors`, `better-ui`, `better-motion` | One domain each, alone or through `better-interface` | New colour ramps, OKLCH conversion, shadows, radius, image outlines, press scaling, blur, staggered lists, `motion/react` |
| `baseline-ui` | Small fixes to spacing, hierarchy and type | Tailwind, `cn`, `motion/react`, `tw-animate-css`, Base UI or Radix |
| `transitions-dev` (local only, [why](../docs/ui-engineering-skills-setup.md#licenses)) | Reference for one transition at a time | `_root.css` as a whole, blur, bounce, shake, shimmer and tilt effects |
| `improve-animations` | Motion audit and written plans | Press scaling and staggered lists, unless a real problem calls for them |

## 12. Extending the system

1. Look for an existing token, helper and component. Most needs are covered.
2. If something new is needed, put the token in `:root`, the component in `ui.js`, and its style under the matching heading in `app.css`.
3. Write both languages, and check the Thai text at 320 px.
4. Cover empty, loading, error, long text and keyboard use.
5. Run `scripts/check_ui.py` with `--axe` and look at the screenshots from `--shots`.
6. Update this file in the same change.

## 13. Known gaps

None recorded. Lines cut off in Review were fixed in 0.2.0: `views/review.js` measures the lines again when a font finishes loading, and `scripts/check_ui.py` fails if a line is taller than its box. Keep both when editing that screen.
