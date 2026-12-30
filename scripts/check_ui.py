"""Check the web UI in a real browser against a running install: check_ui.py http://localhost:8000

Upload, OCR, correction, save, search and reload, then layout at seven widths, up to a wide desktop screen. It uses the
synthetic samples and deletes what it uploaded. Needs `pip install -e '.[ui]'` and
`playwright install chromium`, or --chromium <path>. With --axe <axe.min.js> it also runs
the axe accessibility rules on every screen.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdfium2 import PdfDocument

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
WIDTHS = [(320, 640), (375, 812), (768, 1024), (1024, 768), (1440, 900), (1920, 1080), (2560, 1300)]
failed: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    if not ok:
        failed.append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)



def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--key", help="API key, when the install uses them")
    ap.add_argument("--chromium", help="browser to use instead of Playwright's own")
    ap.add_argument("--axe", type=Path, help="axe.min.js from the axe-core package")
    ap.add_argument("--shots", type=Path, help="folder for screenshots")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    started = time.monotonic()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-GB", accept_downloads=True)
        ctx.set_default_timeout(20_000)
        if args.key:
            ctx.add_init_script(f"if (location.origin !== 'null') localStorage.setItem('ocrKey', {args.key!r})")
        page = ctx.new_page()
        problems: list[str] = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        # Goes through the page, so it carries the same key or session cookie.
        call = lambda path, method="GET": page.evaluate(
            """async ([p, method]) => { const c = await import('/static/js/core.js'); const r = await c.api(p, {method}); return r.status === 204 ? null : r.json(); }""", [path, method])
        go = lambda hash_: (page.goto(f"{base}/{hash_}"), page.wait_for_selector("main h1, main .reader, main .details"))
        made: list[str] = []

        # ---- upload and read
        go("#/")
        go("#/upload")
        page.set_input_files("#file", [SAMPLES / "invoice_scan.jpg", SAMPLES / "invoice_scanned_2p.pdf"])
        page.wait_for_timeout(1500)
        again = page.get_by_role("button", name="Upload again")
        while again.count():  # the install already has these samples
            again.first.click()
            page.wait_for_timeout(300)
        rows = page.locator(".queue-item")
        expect(rows.get_by_role("link", name="Review")).to_have_count(2, timeout=240_000)
        made += [a.get_attribute("href").split("/")[-1] for a in rows.get_by_role("link", name="Review").all()]
        check("Upload shows both files read", len(made) == 2)
        page.set_input_files("#file", SAMPLES / "invoice_scan.jpg")
        expect(rows.first).to_contain_text("already stored")
        check("The same file is recognised before it is uploaded", True)
        page.set_input_files("#file", {"name": "notes.docx", "mimeType": "application/msword", "buffer": b"PK"})
        expect(rows.first).to_contain_text("not supported")
        check("An unsupported file gets a clear message", True)

        # ---- review: the text line and its place in the original belong together
        image = next(i for i in made if call(f"/api/documents/{i}")["mime_type"] == "image/jpeg")
        pdf = next(i for i in made if i != image)
        machine = call(f"/api/documents/{image}/result")["text"]
        go(f"#/doc/{image}")
        lines = page.locator(".line textarea")
        lines.first.wait_for()
        total = lines.count()
        index = next(i for i in range(total) if "55,640.00" in lines.nth(i).input_value())
        page.wait_for_selector(".box")
        lines.nth(index).click()
        page.wait_for_selector(".line.active .crop")
        # ---- a wrapped line must show all its rows, also when the font arrives after the text
        cut = []
        for w, h in WIDTHS:
            fresh = browser.new_context(viewport={"width": w, "height": h}, storage_state=ctx.storage_state(), locale="en-GB")  # empty font cache
            view = fresh.new_page()
            view.route("**/*.woff2", lambda route: (time.sleep(0.3), route.continue_()))
            view.goto(f"{base}/#/doc/{image}")
            view.wait_for_selector(".line textarea")
            view.evaluate("document.fonts.ready.then(() => 0)")
            view.wait_for_timeout(1500)
            n = view.evaluate("[...document.querySelectorAll('.line textarea')].filter(t => t.scrollHeight > t.clientHeight + 2).length")
            if n:
                cut.append(f"{n}@{w}")
            fresh.close()
        check("No line of text is cut off", not cut, ", ".join(cut))
        fit = page.evaluate("""([doc, needle]) => import('/static/js/core.js').then(c => c.getJson(`/api/documents/${doc}/result`)).then(r => {
            const p = r.result.pages[0], line = p.blocks.flatMap(b => b.lines).find(l => l.text.includes(needle));
            const s = document.querySelector('.sheet').getBoundingClientRect(), b = document.querySelector('.box.on').getBoundingClientRect();
            return Math.max(Math.abs((b.left - s.left) / s.width - line.bbox[0] / p.width), Math.abs((b.top - s.top) / s.height - line.bbox[1] / p.height)); })""", [image, "55,640.00"])
        check("The highlighted box is the stored position of that line", fit < 0.01, f"off by {fit:.4f} of the page")
        page.locator(".box").nth(2).click(force=True)
        check("Clicking the original selects its line", page.evaluate("document.activeElement.matches('.line.active textarea')"))
        if args.shots:
            args.shots.mkdir(exist_ok=True)
            lines.nth(index).click()
            page.wait_for_timeout(500)
            page.screenshot(path=args.shots / "review.png")

        # ---- correct, save, reload
        word = f"CHECKED{int(time.time())}"
        old = lines.nth(index).input_value()
        lines.nth(index).fill(old + " " + word)
        expect(page.locator(".line.active .was")).to_contain_text("OCR read")
        expect(page.locator(".reader-foot")).to_contain_text("Not saved yet")
        page.get_by_role("link", name="Details").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("have not been saved")
        dialog.get_by_role("button", name="Cancel").click()
        check("Leaving with unsaved changes asks first", lines.nth(index).input_value().endswith(word))
        page.keyboard.press("Control+s")
        expect(page.locator("#docState")).to_have_text("Checked")
        page.reload()
        expect(page.locator(".line.changed textarea")).to_have_value(old + " " + word)
        stored = call(f"/api/documents/{image}/result")
        check("The correction is there after a reload", word in stored["final_text"] and stored["pages"][0]["label"] == "HUMAN_VERIFIED")
        check("The OCR text did not change", stored["text"] == machine and word not in stored["text"])

        # ---- find it again by the corrected word, in the original's context
        go(f"#/documents?q={word}")
        hit = page.locator(".doc-row")
        expect(hit).to_have_count(1)
        check("Search finds the corrected word and shows it", word in hit.locator("mark").inner_text())
        hit.click()
        page.wait_for_selector(".line.active")
        check("The result opens at the matching line", word in page.locator(".line.active textarea").input_value())
        go(f"#/doc/{image}/details")
        page.locator(".history summary").first.click()
        sha = call(f"/api/documents/{image}")["sha256"]
        same = page.evaluate("""async id => { const c = await import('/static/js/core.js'); return c.sha256(await (await c.api(`/api/documents/${id}/original`)).blob()); }""", image)
        check("Details show the history and the file hash", page.locator(".history summary").count() == 1 and page.get_by_text(sha).is_visible())
        check("The stored original still has that hash", same in (sha, None), "" if same else "not checked: needs https or localhost")
        page.get_by_role("button", name="Export").click()
        with page.expect_download() as dl:
            page.get_by_role("button", name="Download Text").click()
        check("Text export has the correction", word in Path(dl.value.path()).read_text(encoding="utf-8"))
        with page.expect_download() as dl:
            page.get_by_role("button", name="Download JSON").click()
        exported = json.loads(Path(dl.value.path()).read_text(encoding="utf-8"))
        check("JSON export has the OCR result and the correction", exported["text"] == machine and word in exported["corrections"][0]["text"])
        button = page.get_by_role("button", name="Download Searchable PDF")
        if button.is_enabled():  # off in the demo
            with page.expect_download() as dl:
                button.click()
            text = PdfDocument(dl.value.path())[0].get_textpage().get_text_range()
            check("Searchable PDF has the correction", word in text and "กรุงเทพมหานคร" in text)
        page.keyboard.press("Escape")

        # ---- read it again in another language: nothing is lost
        page.get_by_role("button", name="Read again").click()
        page.get_by_label("Language in the document").select_option("eng")
        page.get_by_role("dialog").get_by_role("button", name="Read again").click()
        page.get_by_text("Reading 1:").wait_for(timeout=120_000)
        again = call(f"/api/documents/{image}/result")
        reads_both = "fallback_engine" in call("/health")  # OpenThai ignores the language, so its text can stay the same
        if again["text"] == machine:
            check("The page says that the text is the same", page.get_by_text("Same text as now.").is_visible())
        else:
            page.get_by_text("Page 1: compare the text").click()
            expect(page.locator(".compare").last).to_contain_text("55,640.00")
        old = call(f"/api/documents/{image}/result/history")
        check("Reading again keeps the old text and the correction", old[0]["result"] == stored["result"]
              and (reads_both or again["text"] != machine) and again["final_text"] == stored["final_text"])

        # ---- PDF pages, flag, revert
        go(f"#/doc/{pdf}")
        page.get_by_role("button", name=re.compile("^Page 2,")).click()
        expect(page.locator(".sheet img")).to_have_attribute("alt", "Original, page 2")
        page.wait_for_selector(".box")
        check("PDF pages show in the browser with line positions", page.locator(".box").count() > 5)
        page.get_by_role("button", name="Flag page").click()
        expect(page.locator("#docState")).to_have_text("To check")
        go("#/documents?status=needs_review")
        expect(page.locator(f'.doc-row[href="#/doc/{pdf}"]')).to_have_count(1)
        expect(page.locator(".nav-count")).not_to_be_empty()
        check("A flagged page puts the document under To check", True)
        go(f"#/doc/{pdf}?page=2")
        page.get_by_role("button", name="Go back to OCR text").click()
        page.get_by_role("dialog").get_by_role("button", name="Go back to OCR text").click()
        expect(page.locator("#docState")).to_have_text(
            "To check" if call(f"/api/documents/{pdf}")["warnings"] else "Read, not checked")  # a second read leaves a warning of its own
        check("Going back to the OCR text clears the flag", True)

        # ---- line matching must never invent a position
        links = page.evaluate("""async () => { const { matchLines } = await import('/static/js/lines.js');
            return [matchLines(['a','b','c'], ['a','B','c']), matchLines(['a','b','c'], ['a','c']), matchLines(['a','b','c'], ['a','x','y','c']), matchLines(['a','b','c','d'], ['a','X','c','new','D2']), matchLines([], ['a'])]; }""")
        check("Edited lines keep their position, added lines get none", links == [[0, 1, 2], [0, 2], [0, None, None, 2], [0, 1, 2, None, None], [None]], str(links))

        # ---- every screen at every width
        screens = {"overview": "#/", "upload": "#/upload", "documents": "#/documents", "review": f"#/doc/{image}", "review-pdf": f"#/doc/{pdf}",
                   "details": f"#/doc/{image}/details", "json": f"#/doc/{image}/json", "developers": "#/developers", "accuracy": "#/accuracy"}
        for lang in ("en", "th"):
            page.evaluate("l => localStorage.setItem('ocrLang', l)", lang)
            page.goto("about:blank")
            wide, small, axe, covered, bare = [], [], [], [], []
            for name, hash_ in screens.items():
                page.set_viewport_size({"width": 1440, "height": 900})
                go(hash_)
                expect(page.locator("main .loading")).to_have_count(0)  # wait_for_function needs eval, which the page's policy blocks
                if name.startswith("review"):
                    page.wait_for_selector(".sheet:not([hidden])")
                    lines.first.click()
                for w, h in WIDTHS:
                    page.set_viewport_size({"width": w, "height": h})
                    page.wait_for_timeout(60)
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth || document.querySelector('main').scrollWidth > document.querySelector('main').clientWidth"):
                        wide.append(f"{name}@{w}")
                    # A big window must not leave everything on one side: the hero fills it, other content is in the middle.
                    if w >= 1600:
                        off = page.evaluate("""() => { const m = document.querySelector('main').getBoundingClientRect(), hero = document.querySelector('.hero');
                            const b = (hero || document.querySelector('.details') || document.querySelector('main > *')).getBoundingClientRect();
                            return hero ? m.width - b.width : Math.abs((b.left - m.left) - (m.right - b.right)); }""")
                        if off > 20:
                            bare.append(f"{name}@{w} {off:.0f} px")
                    small += page.evaluate("""at => [...document.querySelectorAll('button, .btn, select, nav a, input:not([type=file])')].filter(e => e.checkVisibility()).map(e => [e, e.getBoundingClientRect()])
                        .filter(([, r]) => r.width && (r.height < 32 || r.width < 32)).map(([e, r]) => `${at} ${e.textContent.slice(0, 20) || e.className} ${Math.round(r.width)}x${Math.round(r.height)}`)""", f"{name}@{w}")
                    if name.startswith("review") and w == 375:
                        covered += page.evaluate("""async at => { const out = [];
                            for (const t of document.querySelectorAll('.line textarea')) {
                                t.focus(); await new Promise(r => setTimeout(r, 150));
                                const b = t.getBoundingClientRect();
                                if (![.1, .5, .9].every(f => document.elementFromPoint(b.left + b.width / 2, b.top + b.height * f) === t)) out.push(at + ' ' + t.ariaLabel);
                            } return out; }""", name)
                        page.locator(".line textarea").first.focus()
                    if args.shots and lang == "en" or args.shots and name == "overview":
                        page.screenshot(path=args.shots / f"{name}-{lang}-{w}.png")
                    if args.axe and w in (375, 1440):
                        # Through the debugger, because the page's own policy blocks foreign scripts.
                        # A text line half under the sticky footer is only a matter of scrolling: "covered" below checks the lines.
                        page.evaluate(args.axe.read_text(encoding="utf-8") + ";0")
                        found = page.evaluate("axe.run(document, {runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']}).then(r => r.violations.map(v => ({...v, nodes: v.nodes.filter(n => !(v.id === 'target-size' && /textarea/.test(n.target) && /obscured/.test(n.any[0]?.message)))})).filter(v => v.nodes.length).map(v => v.id + ' ' + v.nodes.slice(0, 3).map(n => n.target + ' ' + (n.any[0]?.message || '')).join(' | ')))")
                        axe += [f"{name}@{w} {v}" for v in found]
            check(f"No sideways scrolling, {len(screens)} screens at {len(WIDTHS)} widths ({lang})", not wide, ", ".join(wide))
            check(f"Content uses the middle of a wide window ({lang})", not bare, ", ".join(bare))
            check(f"Controls are at least 32 px ({lang})", not small, "; ".join(small[:8]))
            check(f"On a phone the footer never covers the line being edited ({lang})", not covered, ", ".join(covered))
            if args.axe:
                check(f"axe WCAG 2.2 AA rules ({lang})", not axe, "\n      ".join(axe[:12]))

        # ---- keyboard only
        page.evaluate("localStorage.setItem('ocrLang', 'en')")
        page.goto("about:blank")
        page.set_viewport_size({"width": 1440, "height": 900})
        go(f"#/doc/{image}")
        lines.first.focus()
        page.keyboard.press("Enter")
        second = page.evaluate("document.activeElement === document.querySelectorAll('.line textarea')[1]")
        ring = page.evaluate("(() => { const b = document.querySelector('.reader-foot .btn, .tabs a'); b.focus(); return true; })()")
        page.keyboard.press("Tab")
        outline = page.evaluate("getComputedStyle(document.activeElement).outlineStyle !== 'none'")
        check("Enter moves to the next line and focus is visible", second and ring and outline)

        # ---- delete
        for i in made:
            go(f"#/doc/{i}")
            page.get_by_role("button", name="Delete document").click()
            page.get_by_role("dialog").get_by_role("button", name="Delete document").click()
            page.wait_for_url(re.compile("#/documents$"))
        left = {d["id"] for d in call("/api/documents?limit=200")}
        check("Delete removes the documents", not left & set(made))
        check("No browser errors", not problems, "; ".join(problems[:5]))
        browser.close()

    print(f"{'all checks passed' if not failed else f'{len(failed)} check(s) failed'} in {time.monotonic() - started:.0f} s")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
