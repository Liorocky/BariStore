"use strict";
// ---------------------------------------------------------------- pages
/** Each tab keeps its own pages, as iOS's navigation does: its home and what was opened from it. A page is a plain
 *  object ({kind, …}) and keeps its own state (what it loaded). Setup has pages of its own. News is a page of
 *  Featured. Each page is a layer of its own (`.pg`) that scrolls in its own box: the page under the one shown is
 *  there, drawn, so a swipe back shows it from its first frame, and each keeps its scroll. */
const TABS = ["featured", "apps", "options"];
let tab = "featured", motion = "";
const stacks = { featured: [{ kind: "home" }], apps: [{ kind: "home" }], options: [{ kind: "home" }], setup: [{ kind: "setup" }] };
function needsSetup() { return S && (!S.setup.paired || !signers().length || !S.settings.setup_done); }
const rootName = () => needsSetup() ? "setup" : tab;
const stack = () => stacks[rootName()];
const cur = () => { const s = stack(); return s[s.length - 1]; };
/** The direction a swipe back goes: right, left in a right-to-left language. */
const sign = () => document.documentElement.dir === "rtl" ? -1 : 1;

// ---------------------------------------------------------------- layers
const layers = new WeakMap();
const views = () => $("#views");
/** The layer of page `p`, made the first time. */
function layerOf(p) {
  let el = layers.get(p);
  if (!el) {
    el = document.createElement("section");
    el.className = "pg";
    el.hidden = true;
    el.innerHTML = '<div class="sc"><div class="pc"></div></div><div class="pbar"></div><div class="shade"></div>';
    el.page = p;
    const sc = el.firstChild;
    // Where it is scrolled, kept on the page (a hidden layer's box says 0: saveNav).
    sc.addEventListener("scroll", () => {
      p.y = sc.scrollTop;
      if (!el.frame) el.frame = requestAnimationFrame(() => { el.frame = 0; lineNav(el); });
    }, { passive: true });
    layers.set(p, el);
    views().appendChild(el);
  }
  return el;
}
const scrollerOf = (p) => layerOf(p).firstChild;
const topLayer = () => layerOf(cur());
/** The layers of pages no longer in a stack go; those of the open root are in its order, the top one shown (and
 *  the one under it while a slide shows it). */
function syncLayers() {
  const live = new Set();
  for (const k of [...TABS, "setup"]) stacks[k].forEach((p, i) => { if (k === rootName() || i === 0) live.add(p); });
  for (const el of [...views().children]) if (!live.has(el.page)) el.remove();
  const s = stack();
  let prev = null;
  s.forEach((p) => {
    const el = layerOf(p);
    if (prev && prev.nextSibling !== el) prev.after(el);
    prev = el;
  });
  for (const el of views().children) {
    const shown = el.page === cur() || !!slide && (el === slide.top || el === slide.under);
    if (!shown) el.hidden = true;
    else if (el.hidden) showLayer(el);
  }
  scope = topLayer();
}
/** A layer shown, scrolled where it was kept (a hidden box takes no scroll: restoreScroll). */
function showLayer(el) {
  el.hidden = false;
  const y = el.page.restoreY;
  if (y) { delete el.page.restoreY; el.firstChild.scrollTop = y; }
}
/** Draws page `p` (at index `i` of the open stack) into its layer: the views read `cur()` and `stack()`, which are
 *  that page's while it is drawn. A layer whose field has the focus is left as it is (what is typed would jump). */
function draw(p, i = stack().length - 1) {
  const el = layerOf(p), s = stack(), cut = s.splice(i + 1);
  const was = scope;
  scope = el;
  try {
    const a = document.activeElement;
    if (!motion && a && el.contains(a) && typable(a)) return;
    const view = p.kind === "home" ? VIEWS["home_" + tab] : VIEWS[p.kind];
    barHtml = "";
    const html = view ? view(p) : "";
    const pc = el.querySelector(".pc"), bar = el.querySelector(".pbar");
    if (drawn.get(pc) !== html) { morph(pc, html); fitText(el); }
    if (drawn.get(bar) !== barHtml) { morph(bar, barHtml); fitBar(el); }
    el.classList.toggle("deep", i > 0);
    el.stale = false;
    lineNav(el);
  } finally {
    s.push(...cut);
    scope = was;
  }
}
/** The page under the top one, drawn if the state changed since (a swipe back shows it). */
function drawUnder() {
  const s = stack();
  if (s.length < 2) return null;
  const p = s[s.length - 2], el = layerOf(p);
  if (el.stale || !drawn.get(el.querySelector(".pc"))) draw(p, s.length - 2);
  return el;
}

// ---------------------------------------------------------------- opening and closing pages
/** Opens a page over the current one (`p.kind` and what it shows): it slides in over the page it came from. */
function push(p) {
  finishSlide();
  letFocusGo();
  const s = stack();
  const under = topLayer();
  s.push(p);
  OPEN[p.kind]?.(p);
  saveNav();
  const el = layerOf(p);
  render();
  scrollerOf(p).scrollTop = 0;
  if (calm.matches) return;
  // Swiped back while it slides in, it closes.
  startSlide("push", el, under, width(), 0, (gone) => { if (gone) popNow(); });
}
function goBack() { leave(1); }
/** Back to a tab's home (its tab tapped again); at the home, to its top. */
function popToHome() {
  if (stack().length < 2) { toTop(); return; }
  leave(stack().length - 1);
}
/** Closes the `k` pages on top: the last of them slides away over the page under it (`at once`: no motion). */
function leave(k, atOnce) {
  finishSlide();
  const s = stack();
  k = Math.min(k, s.length - 1);
  if (k < 1) return;
  letFocusGo();
  if (k > 1) { s.splice(s.length - k, k - 1); render(); }
  if (atOnce || calm.matches) { s.pop(); saveNav(); render(); return; }
  const top = topLayer(), under = drawUnder();
  startSlide("back", top, under, 0, width(), (done) => { if (done) popNow(); });
}
function popNow() {
  stack().pop();
  saveNav();
  render();
}
/** A field that has the focus lets go: a page is changing. */
function letFocusGo() { if (typable(document.activeElement)) document.activeElement.blur(); }
/** The page's top, from a tap on its title (its own box scrolls: the status bar's tap does not reach it). */
function toTop() { scrollerOf(cur()).scrollTo({ top: 0, behavior: calm.matches ? "auto" : "smooth" }); }
document.addEventListener("click", (e) => {
  if (e.target.closest?.(".pbar .mid, .large h1, h1.ptitle")) toTop();
});
/** What each page does as it opens (also when it comes back after a reload). */
const OPEN = {};

// ---------------------------------------------------------------- slides: one layer over another
/** A page (`top`) moving over the one under it, by transform alone: `x` is how far it is out (0: it covers the
 *  one under, `width()`: gone). A swipe moves it; let go, a spring takes it the rest of the way, and a touch catches
 *  it again wherever it is. Kinds: push and back (pages), exit (the store over the exit screen), close (the exit
 *  screen going). */
let slide = null;
const width = () => views().clientWidth || innerWidth;
function startSlide(kind, top, under, from, to, then) {
  finishSlide();
  slide = { kind, top, under, x: from, v: 0, to, then, w: kind === "exit" || kind === "close" ? innerWidth : width(), frame: 0, at: 0 };
  top.classList.add("moving");
  if (under) { if (under.hidden) showLayer(under); under.classList.add("under"); }
  document.body.classList.add("sliding");
  // Between a tab's home and a page over it, the tab bar comes and goes with the page.
  document.body.classList.toggle("tabslide", (kind === "back" || kind === "push") && stack().length === 2 && !needsSetup());
  place();
  if (to !== null) animate();
}
/** Puts the layers where `slide.x` says: the one under comes in from a third of the way, a little darker. */
function place() {
  const d = slide, k = d.x / d.w, s = sign();
  d.top.style.transform = `translate3d(${s * d.x}px,0,0)`;
  if (d.under) {
    d.under.style.transform = `translate3d(${s * (d.x - d.w) * 0.3}px,0,0)`;
    const shade = d.under.querySelector(":scope > .shade");
    if (shade) shade.style.opacity = String((1 - k) * 0.12);
  }
  // The tab bar comes back with a tab's home (it is a tab's home's only).
  if (document.body.classList.contains("tabslide")) {
    const tabs = $("#tabs");
    tabs.style.opacity = String(k);
    tabs.style.transform = `translate3d(0,${(1 - k) * 24}px,0)`;
  }
}
function animate() {
  const d = slide;
  if (!d || d.frame) return;
  d.at = performance.now();
  const step = (now) => {
    if (slide !== d) return;
    const dt = Math.min(0.032, (now - d.at) / 1000);
    d.at = now;
    // A critically damped spring (about 0.3 s), which starts at the finger's speed.
    const k = 320, c = 2 * Math.sqrt(k);
    d.v += (-k * (d.x - d.to) - c * d.v) * dt;
    d.x += d.v * dt;
    if (Math.abs(d.x - d.to) < 0.5 && Math.abs(d.v) < 30) { d.x = d.to; place(); endSlide(); return; }
    place();
    d.frame = requestAnimationFrame(step);
  };
  d.frame = requestAnimationFrame(step);
}
/** The slide stopped where it is (a touch caught it). */
function holdSlide() {
  if (slide?.frame) { cancelAnimationFrame(slide.frame); slide.frame = 0; }
}
/** A slide on its way ends at once (a new page or a tab asked meanwhile). */
function finishSlide() {
  if (!slide) return;
  holdSlide();
  if (slide.to === null) slide.to = 0;
  slide.x = slide.to;
  endSlide();
}
function endSlide() {
  const d = slide;
  slide = null;
  d.top.classList.remove("moving");
  d.top.style.transform = "";
  if (d.under) {
    d.under.classList.remove("under");
    d.under.style.transform = "";
    const shade = d.under.querySelector(":scope > .shade");
    if (shade) shade.style.opacity = "";
  }
  const tabs = $("#tabs");
  tabs.style.opacity = tabs.style.transform = "";
  document.body.classList.remove("sliding", "tabslide");
  d.then(d.to !== 0, d);
  if (d.kind === "push" || d.kind === "back") syncLayers();
}

// ---------------------------------------------------------------- swipes
/** A swipe toward the back side, anywhere on the page, goes back a page; at a tab's home it brings the exit screen;
 *  on the exit screen it quits, and one the other way goes back to the store. The direction is told in the first
 *  10 px: up or down is the page's scroll. What moves sideways itself (an open source's row, the tab bar, sliders,
 *  a field being typed in) keeps its swipe, but from the screen's edge; a row that scrolls sideways (screenshots,
 *  a shelf, chips) keeps it unless it is at its start and the swipe goes toward the back. Nothing moves while an
 *  alert, a menu, a question, a task's square, pairing or the screenshots are open (owner, S10): they close with
 *  their buttons. */
const OWN_SWIPE = "#tabs, .swipe.open, input[type=range]";
const SCROLLERS = ".carousel, .shelf, .shots, .chiprow, .sctabs, .sccards";
const EDGE = 24;
let touch = null, swallow = false;
function blocked() {
  if (document.body.classList.contains("down") || closed) return true;
  return !exitOpen && !!overlayParts();     // the exit screen is over all of them
}
document.addEventListener("touchstart", (e) => {
  touch = null;
  swallow = false;
  if (e.touches.length !== 1 || !S || !booted || blocked()) return;
  const t = e.touches[0], from = sign() > 0 ? t.clientX : innerWidth - t.clientX;
  const el = e.target.nodeType === 1 ? e.target : e.target.parentElement;
  const edge = from < EDGE;
  if (!edge && (el?.closest(OWN_SWIPE) || (typable(el) && el === document.activeElement))) return;
  touch = { x0: t.clientX, y0: t.clientY, mode: "", caught: null, samples: [], start: 0, scroller: edge ? null : el?.closest(SCROLLERS) };
  // A slide on its way out ends at once, and this swipe is the next one's (ten quick swipes go back ten pages); one
  // on its way in (a page opening, a swipe let go short) is caught where it is.
  if (slide?.frame) {
    if (slide.to === slide.w) finishSlide();
    else { holdSlide(); touch.caught = slide; swallow = true; }
  }
}, { passive: true, capture: true });
document.addEventListener("touchmove", (e) => {
  const g = touch;
  if (!g || e.touches.length !== 1) return;
  const t = e.touches[0], dx = (t.clientX - g.x0) * sign(), dy = t.clientY - g.y0;
  if (!g.mode) {
    if (g.caught) {
      // A caught slide follows the finger at once, whichever way.
      if (Math.abs(dx) < 2 && Math.abs(dy) < 2) return;
      g.mode = "follow";
      g.start = slide.x;
    } else {
      if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return;
      if (Math.abs(dy) >= Math.abs(dx) || sorting) { touch = null; return; }
      if (g.scroller && (dx < 0 || Math.abs(g.scroller.scrollLeft) >= 1)) { touch = null; return; }
      g.mode = pickSwipe(dx);
      if (!g.mode) { touch = null; return; }
    }
    letFocusGo();
    swallow = true;
  }
  e.preventDefault();
  const d = slide;
  if (!d) return;
  d.x = Math.max(0, Math.min(d.w, g.start + dx));
  g.samples.push([performance.now(), d.x]);
  if (g.samples.length > 6) g.samples.shift();
  if (!d.frame) d.frame = requestAnimationFrame(() => { d.frame = 0; if (slide === d) place(); });
}, { passive: false, capture: true });
/** What a sideways swipe moves, `dx` its way (more than 0: toward the back). */
function pickSwipe(dx) {
  if (exitOpen) {
    if (dx > 0) { startSlide("close", $("#exit"), $("#closing"), 0, null, (done) => { if (done) quitStore(); else showExit(); }); touch.start = 0; return "close"; }
    startSlide("exit", $("#app"), $("#exit"), innerWidth, null, (out) => { if (!out) hideExit(); }); touch.start = innerWidth;
    return "exit";
  }
  if (dx < 0) return "";
  if (stack().length > 1) {
    const under = drawUnder();
    startSlide("back", topLayer(), under, 0, null, (done) => { if (done) popNow(); });
    touch.start = 0;
    return "back";
  }
  drawExit();
  startSlide("exit", $("#app"), $("#exit"), 0, null, (out) => { if (out) showExit(); });
  touch.start = 0;
  return "exit";
}
function endTouch(e) {
  const g = touch;
  touch = null;
  if (!g) return;
  const d = slide;
  if (g.caught && !g.mode) { if (d) animate(); return; }     // a tap on a slide: it goes on
  if (!d || !g.mode) return;
  // A finger let go in the frame of its last move: that move's drawing is not waited for, the spring starts now
  // (animate saw a frame asked for and did not start: the page stood half way until the next touch).
  holdSlide();
  // The finger's speed over its last moves (px/s), toward the back side; a finger that stood still before it let go
  // (no move for 80 ms) has none.
  const [a, b] = [g.samples[0], g.samples[g.samples.length - 1]];
  d.v = a && b && b[0] > a[0] && performance.now() - b[0] < 80 ? (b[1] - a[1]) * 1000 / (b[0] - a[0]) : 0;
  if (e.type === "touchcancel") d.to = d.x > d.w / 2 ? d.w : 0;
  else d.to = d.v > 400 || (d.x > d.w * 0.4 && d.v > -300) ? d.w : 0;
  animate();
}
document.addEventListener("touchend", endTouch, true);
document.addEventListener("touchcancel", endTouch, true);
// The tap a swipe ends with is no tap, nor one that caught a slide.
document.addEventListener("click", (e) => { if (swallow) { e.stopPropagation(); e.preventDefault(); } }, true);

// ---------------------------------------------------------------- the exit screen
/** Swiped to from a tab's home: "Are you sure…?" (owner, S2-S4). Swiped again toward the back, or Quit: BariStore
 *  quits and a-Shell's terminal comes back (the bridge; with the web alone the page says how). The other way, or
 *  Cancel: back to the store. A task that runs is cancelled by it, and it says so. */
let exitOpen = false, closed = false;
function drawExit() {
  const task = S?.task && !S.task.done ? S.task : null;
  morph($("#exit"), `<div class="exitbox"><img src="logo.png" alt="" width="64" height="64">
      <h2>${t("Are you sure you want to quit BariStore?")}</h2>
      <p class="muted">${task ? `<b class="warn">${t("The task will be cancelled.")}</b> ` : ""}${sign() > 0 ? t("Swipe right again to quit.") : t("Swipe left again to quit.")}</p>
      <div class="acts"><button class="btn danger" onclick="confirmQuit()">${t("Quit")}</button>
      <button class="btn sec" onclick="backFromExit()">${t("Cancel")}</button></div></div>`);
  morph($("#closing"), `<div class="exitbox"><span class="glyph">${ic("terminal")}</span></div>`);
}
function showExit() {
  exitOpen = true;
  document.body.classList.add("exiting");
  saveNav();
  renderOverlay();
}
function hideExit() {
  exitOpen = false;
  document.body.classList.remove("exiting");
  saveNav();
  render();
  // With the web alone, a swipe of WebKit's own brought the exit screen's entry: forward to the store's.
  if (history.state?.bs === "exit") history.forward();
}
function backFromExit() {
  finishSlide();
  startSlide("exit", $("#app"), $("#exit"), innerWidth, 0, (out) => { if (!out) hideExit(); });
}
function confirmQuit() {
  finishSlide();
  if (calm.matches) { quitStore(); return; }
  startSlide("close", $("#exit"), $("#closing"), 0, innerWidth, (done) => { if (done) quitStore(); });
}
/** Quits BariStore: a task that runs is cancelled first. BariStore answers, then quits; with the bridge a-Shell's
 *  terminal comes back by itself (`bridge.py`). */
async function quitStore() {
  closed = true;
  stopPip();
  // Opened again later, BariStore starts at Featured.
  try { sessionStorage.removeItem("nav"); sessionStorage.removeItem("last"); } catch (e) {}
  try { await act("quit"); } catch (e) {}
  S = null;
  document.body.classList.add("bare", "closed");
  $("#ovl").innerHTML = "";
  morph($("#closing"), `<div class="exitbox"><img src="logo.png" alt="" width="64" height="64">
    <p>${t("BariStore is closed.")}</p><p class="muted">${t("Swipe from the screen's left edge to go back to the terminal.")}</p></div>`);
  // With the web alone: the exit screen's entry, which a-Shell's own swipe at the edge leaves for the terminal.
  if (history.state?.bs === "store") history.back();
}

// ---------------------------------------------------------------- the history (the web alone)
/** With the bridge, WebKit's swipes are off and the history is not used. Without it (`S.bridge.on` false), the
 *  history holds two entries of the page's, the exit screen's and the store's, and no more: WebKit's swipe from
 *  the screen's edge shows the store's own picture and brings the exit screen; nothing else is pushed, so no
 *  picture of a page long gone (or none: white) is ever shown. */
function startHistory() {
  if (S?.bridge?.on) return;
  const st = history.state?.bs;
  if (st === "exit") { if (!exitOpen) { drawExit(); showExit(); } return; }
  if (st !== "store") { history.replaceState({ bs: "exit" }, ""); history.pushState({ bs: "store" }, ""); }
}
addEventListener("popstate", (e) => {
  const st = e.state?.bs;
  if (st === "exit" && !exitOpen && !closed) {
    finishSlide();
    // WebKit's swipe from the edge on a page over a tab's home: that page closes, and the store's entry is
    // taken again (its picture then is the page under).
    if (stack().length > 1) { leave(1, true); history.forward(); return; }
    drawExit();
    showExit();
  }
  else if (st === "store" && exitOpen) { finishSlide(); exitOpen = false; document.body.classList.remove("exiting"); render(); }
});

// ---------------------------------------------------------------- kept for the session
/** The pages open are kept for the session: a-Shell loads the page again as it comes back in front, and the user
 *  is where they were, scrolled as they were. Only what names a page is kept (an IPA added, a report written, a
 *  typed password are not). */
const KEPT = { app: ["key", "v", "from"], category: ["cat"], search: ["q"], sources: ["q"], source: ["url"],
  srcimport: ["text", "sent", "invalid", "already"], addipa: ["url"], local: ["ipa"], enterprises: [], enterprise: ["p12", "p12Name", "profile", "profileName"], certificate: ["serial"],
  updates: [], appids: [], news: [], story: ["id", "src"], newssources: [],
  installed: ["id"], account: [], pairing: [], install: [], appearance: [], language: [], shortcuts: [], help: [], storage: [],
  about: [], certs: [], anisette: [], log: [], home: [], lcapps: [], lcapp: ["id"], scripts: [], loopback: [], donate: [] };
function saveNav() {
  if (closed) return;
  const keep = (s) => s.filter((p) => p.kind in KEPT).map((p) => ({
    ...Object.fromEntries(["kind", ...KEPT[p.kind]].map((k) => [k, p[k]])), y: Math.round(p.y || p.restoreY || 0) }));
  try { sessionStorage.setItem("nav", JSON.stringify({ tab, exit: exitOpen, stacks: { [tab]: keep(stacks[tab]) } })); } catch (e) {}
}
addEventListener("pagehide", saveNav);
document.addEventListener("visibilitychange", () => { if (document.hidden) saveNav(); });
/** After a-Shell's reload: the tab, its pages and where each was scrolled; a page opened anew starts at Featured. */
function restoreNav() {
  try {
    const n = JSON.parse(sessionStorage.getItem("nav") || "null");
    if (!n || !TABS.includes(n.tab)) return;
    const s = (n.stacks?.[n.tab] || []).filter((p) => p && p.kind in KEPT);
    if (s[0]?.kind !== "home") return;
    tab = n.tab;
    stacks[tab] = s;
    restored = s.map((p) => p.y || 0);
    s.forEach((p) => delete p.y);
    if (n.exit) exitOpen = true;
  } catch (e) {}
}
let restored = null;
/** The restored pages made ready as an opened page is (`OPEN`), once BariStore's state is here. */
function reopenPages() {
  for (const p of stacks[tab]) { try { OPEN[p.kind]?.(p); } catch (e) { console.warn(e); } }
}
/** Each page scrolled back to where it was, once it is drawn. */
function restoreScroll() {
  if (!restored) return;
  const s = stacks[tab], ys = restored;
  restored = null;
  s.forEach((p, i) => {
    if (!ys[i]) return;
    const el = layerOf(p);
    if (el.hidden) { p.restoreY = ys[i]; return; }       // scrolled once it is shown (showLayer)
    el.firstChild.scrollTop = ys[i];
  });
}

// ---------------------------------------------------------------- a page's bar
/** A page's bar: ‹ and the page it goes back to, `mid` once scrolled, `end` on the other side. It is drawn over the
 *  page's own box (`.pbar`), which keeps its room (`.navgap`). */
let barHtml = "";
function navBar(mid = "", end = "") {
  const s = stack(), back = s.length > 1 ? s[s.length - 2] : null;
  barHtml = `<div class="nav">${back ? `<button class="back" onclick="goBack()" aria-label="${t("Back")}">${ic("left")}<span>${esc(pageTitle(back))}</span></button>` : ""}
    <div class="mid">${mid}</div>${end ? `<div class="end">${end}</div>` : ""}</div>`;
  return '<div class="navgap"></div>';
}
/** The bar's title centred between ‹ and what is on the other side, cut before it reaches either (owner, 1.4.1: a
 *  source's long name ran over ‹ Sources). Measured without transforms: its buttons scale in once scrolled. */
function fitBar(el) {
  const nav = el.querySelector(".pbar .nav"), mid = nav?.querySelector(".mid");
  if (!mid) return;
  const w = nav.clientWidth;
  if (!w) return;
  let side = 0;
  for (const b of nav.querySelectorAll(":scope > .back, :scope > .end"))
    side = Math.max(side, Math.min(b.offsetLeft + b.offsetWidth, w - b.offsetLeft));
  mid.style.width = Math.max(0, w - 2 * (Math.max(side, 8) + 8)) + "px";
}
/** A page's name, for the ‹ of the page over it. */
function pageTitle(p) {
  if (p.kind === "home") return needsSetup() ? "BariStore" : tabName(tab);
  if (p.kind === "setup") return "BariStore";
  if (p.kind === "app") return C.apps.find((a) => a.key === p.key)?.name || t("Back");
  if (p.kind === "category") return categoryName(p.cat);
  if (p.kind === "source") return C.sources.find((x) => x.url === p.url)?.name || t("Sources");
  if (p.kind === "installed") return (S.installed || []).find((x) => x.bundle_id === p.id)?.name || t("Back");
  if (p.kind === "lcapp") return lcAppOf(p.id)?.name || t("Back");
  if (p.kind === "story") return storyOf(p)?.title || t("News");
  return TITLES[p.kind]?.(p) || t("Back");
}
const TITLES = {
  search: () => t("Search"), sources: () => t("Sources"), srcimport: () => t("Import sources"), updates: () => t("Updates"), appids: () => t("App IDs"), local: () => t("Add IPA"), addipa: () => t("Add IPA"), news: () => t("News"),
  account: () => t("Apple ID"), pairing: () => t("Pairing"), install: () => t("Install options"), appearance: () => t("Appearance"),
  language: () => t("Language"), shortcuts: () => t("Shortcuts"), help: () => t("Help"), storage: () => t("Storage"), about: () => t("About"),
  newssources: () => t("News sources"), lcapps: () => t("In LiveContainer"), scripts: () => t("JIT scripts"), enterprises: () => t("Certificates"), certs: () => t("Certificates"), anisette: () => t("Anisette server"), log: () => t("Log"), reuse: () => t("Reuse an App ID"),
  enterprise: () => t("Add a certificate"), certificate: (p) => S.setup.enterprise.find((c) => c.serial === p.serial)?.team_name || t("Certificates"), p12: () => t("Import a certificate"), switchin: () => t("Switching to {0}", APP),
  report: (p) => p.type === "bug" ? t("Report a problem") : t("Request or suggestion"),
  loopback: () => t("Loopback VPN"), donate: () => t("Support BariStore"),
};
/** The bar's line and title come once the page is scrolled; an app page's icon and Install, once its own are gone. */
function lineNav(el) {
  const nav = el.querySelector(".pbar .nav"), head = el.querySelector("#dhead");
  if (!nav) return;
  const y = el.firstChild.scrollTop;
  nav.classList.toggle("lined", head ? head.getBoundingClientRect().bottom < nav.getBoundingClientRect().bottom : y > 30);
}

// ---------------------------------------------------------------- the shell
const TAB_ICONS = { featured: "star", apps: "grid", options: "gear" };
const tabName = (k) => ({ featured: t("Featured"), apps: t("My Apps"), options: t("Options") })[k];
let booted = false, chromeMade = false, selfChecked = false;
/** Draws the page open (setup's, or the tab's top page), then the tab bar and what floats over it. A tab's home
 *  comes in rising a little as it fades in (`motion` "tab"); a page slides (above). */
/** A row dragged or swiped (Sources) is not drawn again under the finger: once let go, the page is. */
let heldRender = false;
function render() {
  if (!S || !booted || closed) return;
  if (sorting || rowSwipe?.on) { heldRender = true; renderOverlay(); return; }
  heldRender = false;
  applyTheme();
  const setup = needsSetup();
  document.body.classList.toggle("bare", setup);
  syncLayers();
  for (const el of views().children) el.stale = true;
  const top = topLayer();
  draw(cur());
  if (motion === "tab" && !calm.matches) {
    top.classList.remove("tabin"); void top.offsetWidth; top.classList.add("tabin");
    setTimeout(() => top.classList.remove("tabin"), 300);
  }
  motion = "";
  document.body.classList.toggle("deep", !setup && stack().length > 1);
  if (top.querySelector(".sccards")) scShow(cur().card || "home");
  makeChrome();
  renderOverlay();
  loadAppIds();
  checkTyping();
  checkLink();
  checkAdded();
}
/** The floating tab bar (an iPad's sidebar), made once; a redraw moves its lens and its badges only. */
function makeChrome() {
  const tabs = $("#tabs"), side = $("#side"), setup = needsSetup();
  tabs.hidden = side.hidden = setup;
  if (setup) return;
  if (!chromeMade) {
    tabs.innerHTML = '<span class="lens"></span>' + TABS.map((k) =>
      `<button data-t="${k}" onclick="switchTab(this.dataset.t)" aria-label="${tabName(k)}">${ic(TAB_ICONS[k])}<span>${tabName(k)}</span></button>`).join("");
    side.innerHTML = `<div class="brand"><img src="logo.png" alt="">BariStore</div>
      ${TABS.map((k) => `<button class="it" data-t="${k}" onclick="switchTab(this.dataset.t)">${ic(TAB_ICONS[k])}<span>${tabName(k)}</span></button>`).join("")}
      <div class="ver">BariStore ${ver(S.version)}</div>`;
    chromeMade = true;
    lensX = null;
  }
  const n = updatesCount();
  const mark = (b, cls) => {
    const want = b.dataset.t === "apps" && n ? String(n) : null;
    let m = b.querySelector("." + cls);
    if (want === null) { m?.remove(); return; }
    if (!m) { m = document.createElement("span"); m.className = cls; b.appendChild(m); }
    m.textContent = want;
  };
  tabs.querySelectorAll("button").forEach((b) => { if (!lensDrag?.moved) b.classList.toggle("on", b.dataset.t === tab); mark(b, "badge"); });
  side.querySelectorAll(".it").forEach((b) => { b.classList.toggle("on", b.dataset.t === tab); mark(b, "n"); });
  placeLens();
}
/** A tab's title, smaller until it fits on its line beside the buttons. */
function fitText(el) {
  const h = el.querySelector(".large h1");
  if (h && h.clientWidth) {
    h.style.fontSize = "";
    for (let px = 31; px >= 20 && h.scrollWidth > h.clientWidth; px--) h.style.fontSize = px + "px";
  }
  // Install to LiveContainer whole on one line, in every language and on every screen (owner, 1.4.0).
  const l = el.querySelector("#dhead .lclink .ell");
  if (l && l.clientWidth) {
    l.style.fontSize = "";
    for (let px = 13; px >= 9 && l.scrollWidth > l.clientWidth; px -= .5) l.style.fontSize = px + "px";
  }
}
/** The lens under the tab that is on: it moves by its transform alone. */
let lensX = null;
function placeLens() {
  const on = $("#tabs button.on"), lens = $("#tabs .lens");
  if (!on || !lens || !on.offsetWidth || lensDrag?.moved) return;
  const x = on.offsetLeft;
  if (x === lensX && lens.style.width === on.offsetWidth + "px") return;
  if (lensX === null) lens.style.transition = "none";
  lens.style.width = on.offsetWidth + "px";
  lens.style.transform = `translateX(${x}px)`;
  if (lensX === null) { void lens.offsetWidth; lens.style.transition = ""; }
  lensX = x;
}
addEventListener("resize", () => {
  lensX = null;
  placeLens();
  if (!S || !booted) return;
  const el = topLayer();
  fitText(el); fitBar(el);
  checkTyping();
  bridgeAgain();
});
document.fonts?.ready.then(() => { placeLens(); if (S && booted) fitText(topLayer()); });
// The lens can be held and slid to another tab; a tap still taps its button. Where the bar and its tabs are is
// measured once, when the slide starts; each frame it closes on the finger by a part of the way (by time, at any
// frame rate): touches come unevenly, and a lens that followed each one jerked.
let lensDrag = null, dragEndedAt = 0;
$("#tabs").addEventListener("pointerdown", (e) => { lensDrag = { x0: e.clientX, x: e.clientX, id: e.pointerId, moved: false }; });
$("#tabs").addEventListener("pointermove", (e) => {
  const d = lensDrag, bar = $("#tabs"), lens = bar.querySelector(".lens");
  if (!d || e.pointerId !== d.id || !lens) return;
  d.x = e.clientX;
  if (d.moved) { if (!d.frame) { d.at = performance.now(); d.frame = requestAnimationFrame(lensFrame); } return; }
  if (Math.abs(e.clientX - d.x0) < 8) return;
  const r = bar.getBoundingClientRect();
  Object.assign(d, { moved: true, left: r.left, width: r.width, w: lens.offsetWidth, pos: lensX || 0, at: performance.now(), lens, under: null,
    tabs: [...bar.querySelectorAll("button")].map((b) => { const br = b.getBoundingClientRect(); return [b, (br.left + br.right) / 2]; }) });
  bar.setPointerCapture(e.pointerId);
  bar.classList.add("dragging");
  d.frame = requestAnimationFrame(lensFrame);
});
function lensFrame(now) {
  const d = lensDrag;
  if (!d) return;
  const target = Math.max(5, Math.min(d.width - 5 - d.w, d.x - d.left - d.w / 2));
  d.pos += (target - d.pos) * (1 - Math.pow(0.6, Math.min(now - d.at, 50) / 16.7));
  d.at = now;
  d.lens.style.transform = `translateX(${d.pos.toFixed(2)}px)`;
  const under = d.tabs.reduce((best, x) => Math.abs(x[1] - d.x) < Math.abs(best[1] - d.x) ? x : best)[0];
  if (under !== d.under) {
    d.under = under;
    d.tabs.forEach(([b]) => b.classList.toggle("on", b === under));
  }
  d.frame = Math.abs(target - d.pos) > 0.3 ? requestAnimationFrame(lensFrame) : 0;
}
function endLensDrag(e) {
  const d = lensDrag;
  if (!d || e.pointerId !== d.id) return;
  lensDrag = null;
  if (d.frame) cancelAnimationFrame(d.frame);
  if (!d.moved) return;
  $("#tabs").classList.remove("dragging");
  lensX = d.pos;
  const under = d.under || d.tabs[0][0];
  dragEndedAt = Date.now();
  if (under.dataset.t !== tab) { haptic(); switchTab(under.dataset.t, true); } else { lensX = null; render(); }
}
$("#tabs").addEventListener("pointerup", endLensDrag);
$("#tabs").addEventListener("pointercancel", endLensDrag);
/** A tab tapped: its home (the other tabs' pages close); tapped again, back to its home, then its top. */
function switchTab(next, slid) {
  if (!slid && Date.now() - dragEndedAt < 300) return;   // the click a slide leaves behind
  if (next === tab) { popToHome(); return; }
  finishSlide();
  letFocusGo();
  for (const k of TABS) stacks[k].length = 1;
  tab = next;
  // A long list starts again from its first batch, at its top: drawing every row scrolled through before at each
  // return made the page slow to come in (1.3.6-alpha.1).
  const p = cur();
  if (p.shown > BATCH) { p.shown = BATCH; scrollerOf(p).scrollTop = 0; }
  motion = "tab";
  saveNav();
  render();
  if (next === "options") loadCacheSize();
  // Once per page: is a newer BariStore published?
  if (next === "apps" && !selfChecked) { selfChecked = true; act("check_self_update"); }
}

// ---------------------------------------------------------------- typing
/** While a field has the keyboard, the floating tab bar is not drawn (it rode on top of the keyboard). Told from
 *  the field that has the focus as it is, at each change: a field taken out of the page with the focus says
 *  nothing (the tab bar stayed away after setup, E1, M3). */
const typable = (el) => !!el?.matches?.("input:not([type=checkbox]):not([type=radio]):not([type=file]):not([type=range]), textarea");
function checkTyping() {
  const a = document.activeElement;
  document.body.classList.toggle("typing", typable(a) && a.isConnected);
}
document.addEventListener("focusin", checkTyping);
document.addEventListener("focusout", () => setTimeout(checkTyping, 0));
visualViewport?.addEventListener("resize", checkTyping);
