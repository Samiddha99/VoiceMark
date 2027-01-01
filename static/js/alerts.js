/* Alerts for new notifications. Three ways, so that a person always gets them:
   - a push alert from the browser, also while the portal is closed, when the person turned alerts on;
   - a browser alert made by an open page, when the push service cannot be reached;
   - a message on the page itself, when alerts are off. */
(function () {
  "use strict";
  const bell = document.getElementById("bell");
  if (!bell) return;
  const { el, icon, send } = window.Portal;
  const set = bell.dataset, EVERY = 60000;
  const store = {
    get(key) { try { return localStorage.getItem(key); } catch (error) { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch (error) { /* private window */ } },
  };
  const mine = `alerts:${set.user}`;  // "on" or "off" for this person in this browser
  const able = window.isSecureContext && "Notification" in window && "serviceWorker" in navigator;
  const on = () => able && store.get(mine) === "on" && Notification.permission === "granted";
  let last = Number(set.latest) || 0, closed = false;  // closed: alerts also come while the portal is closed

  // ---- turning alerts on and off

  const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const same = (buffer, key) => buffer && String(new Uint8Array(buffer)) === String(key);
  const worker = async () => { await navigator.serviceWorker.register("/sw.js"); return navigator.serviceWorker.ready; };

  async function subscribe() {
    closed = false;
    const ready = await worker();
    if (!set.key || !ready.pushManager) return;
    try {
      const key = bytes(set.key);
      let found = await ready.pushManager.getSubscription();
      if (found && !same(found.options.applicationServerKey, key)) { await found.unsubscribe(); found = null; }
      const known = found && set.known === "1";
      found = found || await ready.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
      if (!known && !(await send(set.subscribe, found.toJSON())).ok) return;
      set.known = "1";
      closed = true;
    } catch (error) { /* no push service here: open pages still show alerts */ }
  }

  async function release() {
    // Also when someone else used this browser before and did not sign out
    const ready = await navigator.serviceWorker.getRegistration("/");
    const found = await ready?.pushManager?.getSubscription();
    if (!found) return;
    await send(set.unsubscribe, { endpoint: found.endpoint });
    await found.unsubscribe();
  }

  async function turnOn() {
    if (await Notification.requestPermission() !== "granted") return draw();
    store.set(mine, "on");
    await subscribe();
    draw();
    await test();
  }
  async function turnOff() { store.set(mine, "off"); closed = false; await release(); set.known = ""; draw(); }

  async function test() {
    const sent = closed && (await send(set.test, {})).data.sent;
    if (!sent) await system({ id: "test", title: "Alerts are working", body: "New notifications will appear like this.", url: "/notifications/" });
    if (closed && !sent) { closed = false; draw(); }
  }

  // ---- the box on the Notifications page, and the question on other pages

  const box = document.getElementById("alerts-box"), ask = document.getElementById("alerts-ask");
  function draw() {
    if (ask) ask.hidden = Boolean(box) || !able || Notification.permission === "denied" || store.get(mine) !== null;
    if (!box) return;
    const state = !window.isSecureContext ? "insecure" : !able ? "none" : Notification.permission === "denied" ? "blocked" : on() ? (closed ? "on" : "open") : "off";
    box.hidden = false;
    box.querySelectorAll("[data-state]").forEach((part) => { part.hidden = !part.dataset.state.split(" ").includes(state); });
  }
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-alerts]");
    if (!button) return;
    const act = { on: turnOn, off: turnOff, test, later: () => { store.set(mine, "off"); draw(); } }[button.dataset.alerts];
    button.disabled = true;
    try { await act(); } finally { button.disabled = false; }
  });

  // ---- showing what is new

  async function system(notice) {
    const ready = await worker();
    await ready.showNotification(notice.title, { body: notice.body, icon: "/static/img/alert-icon.png", badge: "/static/img/alert-badge.png",
      tag: `notice-${notice.id}`, data: { url: notice.url } });
  }

  function onPage(notice) {
    let list = document.getElementById("alerts-list");
    if (!list) { list = el("div", { id: "alerts-list", class: "alerts-list", role: "status", "aria-live": "polite" }); document.body.append(list); }
    const card = el("div", { class: "alert-card" }, icon("bell"),
      el("div", {}, el("a", { href: notice.url, text: notice.title }), notice.body ? el("p", { text: notice.body }) : null),
      el("button", { type: "button", class: "btn-close", "aria-label": "Close", onclick: () => card.remove() }));
    list.append(card);
    setTimeout(() => card.remove(), 15000);
  }

  function count(unread) {
    let badge = bell.querySelector("span");
    if (!unread) badge?.remove();
    else {
      if (!badge) { badge = el("span"); bell.append(badge); }
      badge.textContent = unread > 99 ? "99+" : unread;
    }
    bell.setAttribute("aria-label", unread ? `Notifications, ${unread} unread` : "Notifications");
  }

  const tabs = "BroadcastChannel" in window ? new BroadcastChannel(mine) : null;
  function take(data, first) {
    const fresh = data.items.filter((n) => n.id > last);
    last = Math.max(last, ...fresh.map((n) => n.id));
    count(data.unread);
    if (on() && !first) return;  // the tab that asked shows the browser alert
    const show = on() ? system : onPage;
    if (fresh.length > 3) show({ id: fresh[0].id, title: `${fresh.length} new notifications`, body: fresh[0].title, url: "/notifications/" });
    else fresh.reverse().forEach(show);
  }
  if (tabs) tabs.onmessage = (event) => take(event.data, false);

  async function look(now) {
    // With several tabs open, one of them asks for all
    const turn = `${mine}:asked`;
    if (!now && tabs && Date.now() - Number(store.get(turn)) < EVERY - 5000) return;
    store.set(turn, Date.now());
    let data;
    try {
      const reply = await fetch(`${set.new}?after=${last}`, { headers: { "X-Requested-With": "fetch" } });
      if (reply.redirected || !reply.ok) return reply.redirected && clearInterval(timer);  // signed out
      data = await reply.json();
    } catch (error) { return; }
    tabs?.postMessage(data);
    take(data, true);
  }
  const timer = setInterval(look, EVERY);

  if (able) {
    navigator.serviceWorker.addEventListener("message", (event) => {
      if (typeof event.data?.shown === "number") last = Math.max(last, event.data.shown);
      if (event.data?.shown) look(true);
    });
    (on() ? subscribe() : release()).catch(() => {}).finally(draw);
  }
  draw();
})();
