/* The guided tour. It starts by itself on every page until the person finishes it or chooses "Don't show again".
   The steps come from core/tour.py. */
(function () {
  "use strict";
  const set = document.getElementById("tour")?.dataset;
  if (!set) return;
  const { el, icon, send } = window.Portal;
  const side = document.getElementById("side"), nav = document.querySelector("[data-nav]");
  const narrow = () => window.matchMedia("(max-width: 991.98px)").matches;
  const place = {  // the step one is at, kept while moving from page to page
    get() { try { return Number(sessionStorage.getItem("tour-step")) || 0; } catch (error) { return 0; } },
    set(value) { try { value ? sessionStorage.setItem("tour-step", value) : sessionStorage.removeItem("tour-step"); } catch (error) { /* private window */ } },
  };
  let steps = [], at = 0, parts = null, drawer = null, before = null;

  const link = (url) => [...nav.querySelectorAll("a")].find((a) => a.getAttribute("href") === url);
  const isLast = () => at === steps.length - 1;

  /** What the step points at. A menu section includes its heading. */
  function targets(step) {
    if (step.target) return [...document.querySelectorAll(step.target)];
    if (step.numbered) return [];
    const links = step.points.map((p) => link(p.url)).filter(Boolean);
    const heading = links[0]?.previousElementSibling;
    return heading?.tagName === "H2" ? [heading, ...links] : links;
  }

  function build() {
    const title = el("h2", { id: "tour-title", tabindex: -1 }), body = el("div", { class: "tour-body" });
    const count = el("span", { class: "tour-count num" }), bar = el("i");
    const back = el("button", { type: "button", class: "btn btn-line", onclick: () => go(at - 1), text: "Back" });
    const next = el("button", { type: "button", class: "btn btn-primary", onclick: () => isLast() ? finish() : go(at + 1) });
    const never = el("button", { type: "button", class: "btn btn-link tour-never", onclick: finish, text: "Don't show again" });
    const card = el("div", { class: "tour-card", role: "dialog", "aria-modal": "true", "aria-labelledby": "tour-title" },
      el("div", { class: "tour-bar" }, bar),
      el("div", { class: "tour-head" }, title, el("button", { type: "button", class: "btn-close", "aria-label": "Close for now, and show the tour again later", title: "Close for now", onclick: close })),
      body, el("div", { class: "tour-foot" }, never, count, el("div", { class: "tour-go" }, back, next)));
    const light = el("div", { class: "tour-light" }), cover = el("div", { class: "tour-cover" });
    document.body.append(cover, light, card);
    parts = { title, body, count, bar, back, next, never, card, light, cover };
  }

  function write(step) {
    const { title, body, count, bar, back, next, never } = parts;
    title.textContent = step.title;
    const row = (p) => el("li", {}, step.numbered ? el("a", { href: p.url, text: p.name, onclick: () => { finish(); } }) : el("strong", { text: p.name }),
      p.text ? (step.numbered ? ` ${p.text}` : `: ${p.text}.`) : "");
    const shown = step.numbered ? step.points : step.points.filter((p) => link(p.url));
    body.replaceChildren(el("p", { text: step.text }), ...(shown.length ? [el(step.numbered ? "ol" : "ul", {}, shown.map(row))] : []));
    body.scrollTop = 0;
    count.textContent = `${at + 1} of ${steps.length}`;
    bar.style.width = `${(100 * (at + 1)) / steps.length}%`;
    back.hidden = at === 0;
    never.hidden = isLast();
    next.textContent = isLast() ? "Finish" : at === 0 ? "Start the tour" : "Next";
  }

  /** Put the light on the target and the card beside it. */
  function arrange() {
    if (!parts) return;
    const { card, light, cover } = parts;
    const boxes = targets(steps[at]).map((t) => t.getBoundingClientRect()).filter((r) => r.width);
    light.hidden = !boxes.length;
    cover.classList.toggle("tour-dark", !boxes.length);
    const wide = window.innerWidth, high = window.innerHeight, gap = 14;
    card.classList.toggle("tour-sheet", narrow() && boxes.length > 0);
    card.style.left = card.style.top = "";
    const size = card.getBoundingClientRect();
    if (!boxes.length) { card.style.left = `${(wide - size.width) / 2}px`; card.style.top = `${Math.max(12, (high - size.height) / 2)}px`; return; }
    const box = { left: Math.min(...boxes.map((b) => b.left)) - 5, top: Math.max(4, Math.min(...boxes.map((b) => b.top)) - 5),
      right: Math.max(...boxes.map((b) => b.right)) + 5, bottom: Math.min(high - 4, Math.max(...boxes.map((b) => b.bottom)) + 5) };
    Object.assign(light.style, { left: `${box.left}px`, top: `${box.top}px`, width: `${box.right - box.left}px`, height: `${Math.max(0, box.bottom - box.top)}px` });
    if (narrow()) return;  // the card is a sheet at the bottom
    const beside = box.right + gap + size.width < wide;
    const left = beside ? box.right + gap : Math.min(wide - size.width - 12, Math.max(12, box.right - size.width));
    const top = beside ? box.top : box.bottom + gap;
    card.style.left = `${left}px`;
    card.style.top = `${Math.max(12, Math.min(high - size.height - 12, top))}px`;
  }

  /** On a phone the menu is a drawer. It is opened for the steps about the menu. */
  async function openDrawer(wanted) {
    if (!narrow()) { closeDrawer(); return; }
    if (wanted === Boolean(drawer)) return;
    if (!wanted) { closeDrawer(); return; }
    bootstrap.Offcanvas.getInstance(side)?.dispose();
    drawer = new bootstrap.Offcanvas(side, { backdrop: false, scroll: true, keyboard: false });  // without a backdrop it leaves the focus to the tour
    const open = new Promise((done) => { side.addEventListener("shown.bs.offcanvas", done, { once: true }); setTimeout(done, 700); });
    side.classList.add("touring");  // room below the menu, so that its last sections can move above the card
    drawer.show();
    await open;
  }
  function closeDrawer() {
    if (!drawer) return;
    const old = drawer;
    drawer = null;
    side.classList.remove("touring");
    if (side.classList.contains("show")) { side.addEventListener("hidden.bs.offcanvas", () => old.dispose(), { once: true }); old.hide(); } else old.dispose();
  }

  async function go(index) {
    at = Math.max(0, Math.min(steps.length - 1, index));
    place.set(at);
    const step = steps[at];
    write(step);
    const aims = targets(step);
    await openDrawer(aims.length > 0 && nav.contains(aims[0]));
    if (!parts) return;
    if (aims.length) {
      aims[aims.length - 1].scrollIntoView({ block: "nearest" });
      aims[0].scrollIntoView({ block: narrow() ? "start" : "nearest" });
    }
    arrange();
    parts.next.focus({ preventScroll: true });
  }

  function keys(event) {
    if (event.key === "Escape") close();
    else if (event.key === "ArrowRight" && !isLast()) go(at + 1);
    else if (event.key === "ArrowLeft") go(at - 1);
    else if (event.key === "Tab") {
      const all = [...parts.card.querySelectorAll("a, button")].filter((b) => !b.hidden);
      const first = all[0], last = all[all.length - 1];
      if (!parts.card.contains(document.activeElement) || (event.shiftKey && document.activeElement === first)) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    } else return;
    if (event.key !== "Tab") event.preventDefault();
  }

  function remove() {
    if (!parts) return;
    for (const part of [parts.card, parts.light, parts.cover]) part.remove();
    parts = null;
    document.removeEventListener("keydown", keys, true);
    window.removeEventListener("resize", arrange);
    window.removeEventListener("scroll", arrange, true);
    closeDrawer();
    before?.focus?.({ preventScroll: true });
  }
  /** Closed for now: it starts from the beginning when the next page opens. */
  function close() { remove(); place.set(0); }
  function finish() { remove(); place.set(0); send(set.done, {}, { keepalive: true }); }

  async function start(from) {
    if (parts) return;
    try {
      const reply = await fetch(set.steps, { headers: { "X-Requested-With": "fetch" } });
      if (!reply.ok || reply.redirected) return;
      steps = (await reply.json()).steps.filter((s) => s.target || s.numbered || !s.points.length || s.points.some((p) => link(p.url)));
    } catch (error) { return; }
    if (parts || document.querySelector(".modal.show")) return;
    before = document.activeElement;
    build();
    document.addEventListener("keydown", keys, true);
    window.addEventListener("resize", arrange);
    window.addEventListener("scroll", arrange, true);
    await go(from);
    document.fonts?.ready.then(arrange);
  }

  document.addEventListener("click", (event) => { if (event.target.closest("[data-tour-start]")) start(0); });
  // Not in the middle of filling in a form
  if (set.auto === "1" && !document.querySelector("[data-no-tour]")) start(place.get());
})();
