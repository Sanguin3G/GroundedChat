// Recapture the README screenshots in docs/images/ (Windows, headless Edge).
//
// Run against a freshly seeded offline server with no chats yet:
//   GROUNDEDCHAT_FAKE_PROVIDER=true, seed_demo_knowledge --provider=fake,
//   build_knowledge_graph --kb sam-di-vietnam --provider=fake, runserver
//   node scripts/readme_screenshots.mjs http://127.0.0.1:8000 docs/images
//
// It drives Edge over the DevTools protocol with Node's built-in WebSocket, so
// it needs no npm packages. It creates three chats in the running app.
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const EDGE = process.env.EDGE_PATH || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const PORT = 9333;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function launch(profileDir) {
  const proc = spawn(EDGE, [
    "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profileDir}`,
    "--no-first-run", "--hide-scrollbars", "--force-color-profile=srgb", "about:blank",
  ], { stdio: "ignore" });
  let targets;
  for (let i = 0; i < 50; i++) {
    try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json(); break; }
    catch { await sleep(200); }
  }
  const page = targets.find((t) => t.type === "page");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));
  let id = 0;
  const pending = new Map();
  const listeners = [];
  ws.addEventListener("message", (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
    } else if (msg.method) listeners.forEach((fn) => fn(msg));
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const n = ++id; pending.set(n, { resolve, reject });
    ws.send(JSON.stringify({ id: n, method, params }));
  });
  await send("Page.enable");
  await send("Runtime.enable");

  const browser = {
    send,
    async viewport(width, height, scale = 2, mobile = false) {
      await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: scale, mobile });
      if (mobile) await send("Emulation.setTouchEmulationEnabled", { enabled: true });
    },
    async goto(url) {
      const loaded = new Promise((r) => {
        const fn = (m) => { if (m.method === "Page.loadEventFired") { listeners.splice(listeners.indexOf(fn), 1); r(); } };
        listeners.push(fn);
      });
      await send("Page.navigate", { url });
      await loaded; await sleep(600);
    },
    async eval(expression) {
      const res = await send("Runtime.evaluate", { expression: `(async () => { ${expression} })()`, awaitPromise: true, returnByValue: true });
      if (res.exceptionDetails) throw new Error(res.exceptionDetails.exception?.description || res.exceptionDetails.text);
      return res.result.value;
    },
    async shot(path, clip) {
      const params = path.endsWith(".webp") ? { format: "webp", quality: 92 } : { format: "png" };
      if (clip) params.clip = { ...clip, scale: 1 };
      const { data } = await send("Page.captureScreenshot", params);
      writeFileSync(path, Buffer.from(data, "base64"));
      console.log("wrote", path);
    },
    async close() { try { await send("Browser.close"); } catch {} ws.close(); proc.kill(); },
  };
  return browser;
}

const BASE = process.argv[2] || "http://127.0.0.1:8000";
const outDir = process.argv[3] || "docs/images";
const b = await launch(mkdtempSync(join(tmpdir(), "groundedchat-shots-")));
const fail = async (e) => { console.error(e); await b.close(); process.exit(1); };
process.on("uncaughtException", fail);
process.on("unhandledRejection", fail);

const helpers = `
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const byText = (sel, text) => [...document.querySelectorAll(sel)].find((e) => e.textContent.includes(text));
  const saveStatus = () => document.querySelector("#settings-save-status, [data-settings-status]")?.textContent.trim();
  async function freshChat() {
    if (!document.querySelector("#message-scroll article")) return;  // already an empty chat
    const from = location.href;
    byText("button", "New Chat").click();
    for (let i = 0; i < 60 && location.href === from; i++) await wait(100);
    await wait(1000);
  }
  async function setSelect(sel, value) {
    let el;
    for (let i = 0; i < 60 && !(el = document.querySelector(sel)); i++) await wait(100);
    if (el.value === value) return;
    el.value = value; el.dispatchEvent(new Event("change", { bubbles: true }));
    await wait(400);
    for (let i = 0; i < 80 && saveStatus() !== "Saved"; i++) await wait(100);
    await wait(400);
  }
  async function setSource(name) {
    const option = [...document.querySelectorAll("#knowledge-source option")].find((o) => o.text.includes(name));
    await setSelect("#knowledge-source", option.value);
  }
  async function ask(question) {
    const before = document.querySelectorAll("article").length;
    const prompt = document.querySelector("#prompt");
    prompt.value = question; prompt.dispatchEvent(new Event("input", { bubbles: true }));
    prompt.form.requestSubmit();
    for (let i = 0; i < 150 && document.querySelectorAll("article").length < before + 2; i++) await wait(100);
    await wait(800);
  }
  const lastAnswer = () => [...document.querySelectorAll("article")].at(-1);
`;
const run = (body) => b.eval(helpers + body);
const desktop = () => b.viewport(1440, 900, 1.5);
async function open(path) { await b.goto(BASE + path); await b.eval(`sessionStorage.clear()`); await b.goto(BASE + path); }

// 1. Phone: VinaQuick flood answer.
await desktop();
await open("/");
await run(`
  await freshChat();
  await setSource("VinaQuick");
  await ask("What should I do if my car has driven through flood water?");
`);
const phoneUrl = await run(`return location.pathname`);
await b.viewport(390, 844, 3, true);
await open(phoneUrl);
await run(`
  const scroller = document.getElementById("message-scroll");
  const question = [...document.querySelectorAll("article")].at(-2);
  scroller.scrollTop = question.offsetTop - 16; await wait(400);
`);
await b.shot(`${outDir}/phone.webp`);

// 2. Scope guard: a Sắm Đi question while MacroSoft is selected.
await desktop();
await open("/");
await run(`
  await freshChat();
  await setSource("MacroSoft");
  await ask("What is the Sắm Đi return window for electronics?");
`);
await b.shot(`${outDir}/scope-guard.webp`);

// 3. Hero: the December rule only exists in a recorded seller webinar.
await open("/");
await run(`
  await freshChat();
  await setSource("Sắm Đi");
  await ask("What handling time applies to sellers during the December peak season?");
`);
await b.shot(`${outDir}/workbench.webp`);

// 4. Evidence: open Process and show the timestamped audio evidence.
const region = await run(`
  const panel = [...document.querySelectorAll("details.process-panel")].at(-1);
  panel.open = true; await wait(400);
  const audio = panel.querySelector(".audio-play-button")?.closest("article") || panel;
  document.getElementById("message-scroll").scrollTop += audio.getBoundingClientRect().top - 220;
  await wait(400);
  document.querySelectorAll("[aria-label='Jump to latest message']").forEach((e) => (e.style.visibility = "hidden"));
  const r = document.getElementById("conversation-region").getBoundingClientRect();
  return { x: r.x, y: r.y, width: r.width, height: r.height };
`);
await b.shot(`${outDir}/evidence.webp`, region);

// 5. RAG Lab: vector evidence beside the evidence graph.
await open("/lab/");
await run(`
  const form = document.querySelector(".lab-controls");
  form.querySelector("select").value = [...form.querySelectorAll("option")].find((o) => o.text.includes("Sắm")).value;
  form.querySelector("[name=query]").value = "Which policies decide when a seller gets paid?";
  form.requestSubmit();
  for (let i = 0; i < 60 && !document.querySelector(".graph-svg circle, .graph-svg g"); i++) await wait(100);
  await wait(1200);
`);
await b.shot(`${outDir}/lab.webp`);

await b.close();
await sleep(300);
