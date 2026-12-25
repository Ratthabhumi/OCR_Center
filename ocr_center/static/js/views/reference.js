// Two reading pages: how accurate the text is, and how to connect other software.
import { h, L, server } from "../core.js";
import { codeBlock, engineName, link } from "../ui.js";

const REPORT = "https://github.com/Ratthabhumi/OCR_Center/blob/main/docs/benchmark.md";
const table = (caption, head, rows) => h("div", { class: "table-scroll", tabindex: "0", role: "region", "aria-label": caption }, h("table", {}, h("caption", {}, caption),
  h("thead", {}, h("tr", {}, head.map(x => h("th", { scope: "col" }, x)))), h("tbody", {}, rows.map(([first, ...rest]) => h("tr", {}, h("th", { scope: "row" }, first), rest.map(x => h("td", {}, x)))))));

/** Numbers are copied from docs/benchmark.md (December 2026). Change them there first. */
export function accuracy() {
  const { engine, fallback_engine: fallback, demo } = server.info, using = engine.name;
  const label = e => `${engineName(e.name)} ${e.version}`;
  const mark = name => (using === name.toLowerCase() ? L(`${name} (in use here)`, `${name} (ใช้อยู่ที่นี่)`) : name);
  const el = h("article", { class: "reading" }, h("h1", {}, L("How far to trust the text", "เชื่อข้อความที่อ่านได้แค่ไหน")),
    h("p", { class: "lead" }, L("OCR makes mistakes, and some of them look perfectly normal. Compare names, dates, ID numbers and amounts with the original before you use them.", "OCR อ่านผิดได้ และบางครั้งที่ผิดก็ดูปกติ ควรเทียบชื่อ วันที่ เลขประจำตัว และจำนวนเงินกับต้นฉบับก่อนนำไปใช้")),
    h("p", {}, L(`This server reads with ${label(engine)}.`, `เซิร์ฟเวอร์นี้อ่านด้วย ${label(engine)}`), " ",
      fallback && L(`A page it cannot read goes to ${label(fallback)}, and that page gets a warning.`, `หน้าที่อ่านไม่ได้จะส่งให้ ${label(fallback)} อ่านแทน และหน้านั้นจะมีคำเตือน`),
      server.info.second_read && [" ", L(`${engineName(fallback.name)} also reads every other page and adds numbers and English words that were left out, with a warning. It cannot catch everything.`, `${engineName(fallback.name)} อ่านหน้าอื่นซ้ำด้วย แล้วเติมตัวเลขและคำอังกฤษที่ตกหล่นพร้อมคำเตือน แต่จับได้ไม่ครบทุกจุด`)],
      demo && using === "tesseract" && L("A local install can use OpenThai, which did better in the test below.", "ถ้าติดตั้งเอง เลือกใช้ OpenThai ได้ ซึ่งทำได้ดีกว่าในการทดสอบด้านล่าง")),
    h("h2", {}, L("What each word means here", "คำที่ใช้ในระบบนี้หมายถึงอะไร")),
    h("dl", { class: "terms" }, [
      [L("Engine score", "คะแนนจากตัวอ่าน"), L("How sure the engine was about a line, from 0 to 100. It is not accuracy: a line can score 95 and hold a wrong digit.", "ตัวอ่านมั่นใจในบรรทัดนั้นแค่ไหน ตั้งแต่ 0 ถึง 100 ไม่ใช่ความแม่นยำ บรรทัดที่ได้ 95 ก็อาจมีตัวเลขผิด")],
      [L("Error rate", "อัตราผิดพลาด"), L("Wrong characters divided by the characters that should be there (CER). It needs a correct reference text, so it only exists for the test below, never for your documents.", "จำนวนตัวอักษรที่ผิด หารด้วยจำนวนตัวอักษรที่ควรมี (CER) ต้องมีข้อความอ้างอิงที่ถูกต้อง จึงมีเฉพาะในการทดสอบด้านล่าง ไม่มีสำหรับเอกสารของคุณ")],
      [L("Checked", "ตรวจแล้ว"), L("A person compared the page with the original and saved it. The OCR text is kept beside it.", "มีคนเทียบหน้านั้นกับต้นฉบับแล้วบันทึก ข้อความ OCR เดิมยังเก็บไว้คู่กัน")],
    ].map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)))),
    h("h2", {}, L("Measured error rate, December 2026", "อัตราผิดพลาดที่วัดได้ ธันวาคม 2026")),
    table(L("Error rate per line, lower is better", "อัตราผิดพลาดต่อบรรทัด ยิ่งน้อยยิ่งดี"), [L("Test set", "ชุดทดสอบ"), mark("Tesseract"), mark("OpenThai")], [
      [L("Screenshots, 30 pages", "ภาพหน้าจอ 30 หน้า"), "13.7%", "9.4%"], [L("Thai lines in them", "เฉพาะบรรทัดภาษาไทย"), "16.4%", "8.0%"], [L("Photos of slides, 30 pages", "ภาพถ่ายสไลด์ 30 หน้า"), "50.1%", "4.7%"]]),
    h("p", {}, L("An AI assistant wrote the reference text and compared it with the images line by line. A person looked through all 60 pages, but quickly. Formulas, numbers on charts and extra text the engine invents are not counted. The numbers are for these 60 pages. Other kinds of documents can give a different result. ", "ผู้ช่วย AI เป็นผู้เขียนข้อความอ้างอิงและเทียบกับภาพทีละบรรทัด มีคนดูครบ 60 หน้าแล้ว แต่ดูแบบเร็ว ไม่ได้นับสูตร ตัวเลขบนกราฟ และข้อความที่ตัวอ่านเพิ่มขึ้นมาเอง ตัวเลขนี้เป็นผลของ 60 หน้านี้ เอกสารประเภทอื่นอาจได้ผลต่างออกไป "),
      h("a", { href: REPORT, target: "_blank", rel: "noopener" }, L("Read the full benchmark", "อ่านผลทดสอบฉบับเต็ม"))),
    h("h2", {}, L("What it does not do well", "สิ่งที่ยังทำได้ไม่ดี")),
    h("ul", { class: "plain" }, [
      L("Real invoices, forms and paper scans have not been measured.", "ยังไม่เคยวัดกับใบแจ้งหนี้ แบบฟอร์ม และเอกสารสแกนจริง"),
      ...(engine.version.includes("formulas") ? [
        L("Formulas come out as LaTeX. Most were right in a small test on slide photos, but a symbol can be wrong, and single symbols inside a sentence are often missed. Compare them with the original.", "สูตรออกมาเป็น LaTeX ในการทดสอบเล็กกับภาพถ่ายสไลด์ ส่วนใหญ่อ่านถูก แต่บางสัญลักษณ์อาจผิด และสัญลักษณ์เดี่ยวในประโยคมักอ่านไม่เจอ ควรเทียบกับต้นฉบับ"),
        L("From a chart you get the printed words and axis numbers, not the values of its lines or bars.", "กราฟได้เฉพาะคำและตัวเลขแกนที่พิมพ์ไว้ ไม่ได้ค่าของเส้นหรือแท่งกราฟ"),
      ] : [L("Formulas, equations and charts are not read reliably here. Symbols, small raised or lowered characters and numbers on an axis come out wrong or go missing. A local install can turn on formula reading.", "ที่นี่ยังอ่านสูตร สมการ และกราฟได้ไม่ดี สัญลักษณ์ ตัวยก ตัวห้อย และตัวเลขบนแกนกราฟอาจผิดหรือหายไป ถ้าติดตั้งเอง เปิดการอ่านสูตรได้")]),
      L("Tables come out as lines of text, without rows and columns.", "ตารางออกมาเป็นบรรทัดข้อความ ไม่มีแถวและคอลัมน์"),
      L("There are no named fields such as invoice number or total. You get text, lines and positions.", "ยังไม่ดึงข้อมูลเป็นช่อง เช่น เลขที่ใบแจ้งหนี้หรือยอดรวม ได้เป็นข้อความ บรรทัด และตำแหน่ง"),
      L("With Tesseract, a photo of a slide can look finished and still miss about half of its text.", "เมื่อใช้ Tesseract ภาพถ่ายสไลด์อาจดูเหมือนอ่านครบ แต่ขาดไปราวครึ่งหนึ่ง"),
      L("Image cleanup is basic: enlarging small images and removing speckle noise. Crooked or curved photos are not straightened.", "การปรับภาพมีแค่พื้นฐาน คือขยายภาพเล็กและลดจุดรบกวน ไม่ได้ดัดภาพที่เอียงหรือโค้งให้ตรง"),
    ].map(x => h("li", {}, x))));
  return { el, title: L("Accuracy", "ความแม่นยำ") };
}

const ENDPOINTS = () => [
  ["POST", "/api/documents", L("Upload a file", "อัปโหลดไฟล์")], ["GET", "/api/documents", L("List documents, with filters", "รายการเอกสาร พร้อมตัวกรอง")], ["GET", "/api/documents/search?q=", L("Search text, corrections and file names", "ค้นข้อความ ข้อความที่แก้ และชื่อไฟล์")],
  ["GET", "/api/documents/{id}/status", L("Where a document stands", "สถานะของเอกสาร")], ["GET", "/api/documents/{id}/result", L("Text, lines, positions, scores and corrections", "ข้อความ บรรทัด ตำแหน่ง คะแนน และข้อความที่แก้")],
  ["PUT", "/api/documents/{id}/pages/{page}/correction", L("Save the correct text of a page", "บันทึกข้อความที่ถูกของหนึ่งหน้า")], ["GET", "/api/documents/{id}/original", L("The original file", "ไฟล์ต้นฉบับ")]];
const TOOLS = ["document_upload", "document_status", "document_get", "document_ocr", "document_search", "document_list", "document_delete"];

export function developers() {
  const origin = location.origin, auth = server.info.auth === "api-key", demo = server.info.demo;
  const header = auth ? ' \\\n  -H "Authorization: Bearer $OCR_KEY"' : "";
  const el = h("article", { class: "reading" }, h("h1", {}, L("API and MCP", "API และ MCP")),
    h("p", { class: "lead" }, L("Other software and AI assistants can use the same documents you see here.", "ซอฟต์แวร์อื่นและผู้ช่วย AI ใช้เอกสารชุดเดียวกับที่คุณเห็นที่นี่ได้")),
    h("h2", {}, "REST API"),
    h("p", {}, demo ? L("In this demo the API only works inside your browser session. Install OCR_Center to call it from other software.", "ในเดโมนี้ API ใช้ได้เฉพาะในเบราว์เซอร์ของคุณ ติดตั้ง OCR_Center เองเพื่อเรียกจากซอฟต์แวร์อื่น")
      : auth ? L("Send your API key with every request. A key only sees the documents of its own team.", "ส่งคีย์ API ไปกับทุกคำขอ คีย์หนึ่งเห็นเฉพาะเอกสารของทีมตัวเอง")
      : L("This server runs without API keys, so it only answers on this computer. Set OCR_API_KEYS before you open it to a network.", "เซิร์ฟเวอร์นี้ไม่ได้ตั้งคีย์ API จึงตอบเฉพาะในเครื่องนี้ ตั้ง OCR_API_KEYS ก่อนเปิดให้เครือข่ายใช้")),
    codeBlock(`curl -F file=@invoice.pdf${header} \\\n  ${origin}/api/documents`),
    table(L("Main calls", "คำสั่งหลัก"), [L("Method", "เมธอด"), L("Path", "พาธ"), L("What it does", "ทำอะไร")], ENDPOINTS().map(([m, p, t]) => [m, h("code", {}, p), t])),
    h("div", { class: "row" }, link(L("Try every call", "ลองทุกคำสั่ง"), "/docs", { target: "_blank", rel: "noopener" }), link("OpenAPI JSON", "/openapi.json", { target: "_blank", rel: "noopener" })),
    h("h2", {}, "MCP"),
    demo ? h("p", {}, L("MCP is off in the public demo. It works in your own install.", "MCP ปิดไว้ในเดโมสาธารณะ ใช้ได้เมื่อติดตั้งเอง")) : [
      h("p", {}, L("MCP lets an AI assistant upload, search and read documents. For Claude Code, run this once:", "MCP ให้ผู้ช่วย AI อัปโหลด ค้นหา และอ่านเอกสารได้ สำหรับ Claude Code ให้รันคำสั่งนี้ครั้งเดียว")),
      codeBlock(`claude mcp add --transport http ocr-center ${origin}/mcp${auth ? ' \\\n  --header "Authorization: Bearer $OCR_KEY"' : ""}`),
      h("p", {}, L("Other clients: add a remote MCP server with the address ", "โปรแกรมอื่น: เพิ่ม MCP server แบบ remote ที่ "), h("code", {}, origin + "/mcp"), "."),
      h("p", {}, L("Tools: ", "เครื่องมือ: "), TOOLS.map((t, i) => [i ? ", " : "", h("code", {}, t)])),
      h("p", {}, L("An assistant should read final_text, which has your corrections applied.", "ผู้ช่วยควรอ่าน final_text ซึ่งรวมข้อความที่คุณแก้แล้ว"))]);
  return { el, title: L("API and MCP", "API และ MCP") };
}
