/* Shared behaviour for every page. */
(function () {
  "use strict";
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /** Build an element. Text is always set as text, never as HTML. */
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key === "data") Object.assign(node.dataset, value);
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key in node && typeof value !== "string") node[key] = value;
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat(Infinity)) if (child !== null && child !== undefined && child !== false) node.append(child);
    return node;
  }
  const icon = (name, style = "solid") => el("i", { class: `fa-${style} fa-${name}`, "aria-hidden": "true" });

  /** Send JSON or a form, and always resolve to {ok, status, data}. */
  async function send(url, body, options = {}) {
    const headers = { "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content, "X-Requested-With": "fetch" };
    const isForm = body instanceof FormData;
    if (!isForm) headers["Content-Type"] = "application/json";
    let response;
    try {
      response = await fetch(url, { method: "POST", headers, body: isForm ? body : JSON.stringify(body), ...options });
    } catch (error) {
      return { ok: false, status: 0, data: { error: "The portal could not be reached. Check your connection." } };
    }
    if (response.redirected && /\/(login|password)\//.test(response.url)) {
      return { ok: false, status: 401, data: { error: "You are signed out. Sign in again in another tab, then come back and save." } };
    }
    let data = {};
    try { data = await response.json(); } catch (error) {
      data = { error: response.status === 403 ? "Your session has changed. Reload the page and try again." : "The portal could not finish this. Try again." };
    }
    return { ok: response.ok, status: response.status, data };
  }
  const readJson = (id) => JSON.parse(document.getElementById(id).textContent);
  window.Portal = { $$, el, icon, send, readJson };

  // Mark the menu item of the present page
  const links = $$("[data-nav] a");
  // A submitted form belongs to the page its back link leads to.
  const place = /\/submissions\//.test(location.pathname) ? document.querySelector(".back")?.pathname || "" : location.pathname;
  const here = links.filter((a) => ("exact" in a.dataset ? place === a.pathname : place.startsWith(a.pathname))).sort((a, b) => b.pathname.length - a.pathname.length)[0];
  if (here) { here.classList.add("on"); here.setAttribute("aria-current", "page"); here.scrollIntoView({ block: "nearest" }); }

  document.addEventListener("click", (event) => {
    const dismiss = event.target.closest("[data-dismiss-notice]");
    if (dismiss) dismiss.closest(".notice").remove();
    const toggle = event.target.closest("[data-toggle-target]");
    if (toggle) {
      const target = document.querySelector(toggle.dataset.toggleTarget);
      target.hidden = !target.hidden;
      if (!target.hidden) target.querySelector("input,select,textarea")?.focus();
    }
  });

  // Ask before important actions
  const dialog = document.getElementById("confirm");
  if (dialog) {
    const modal = new bootstrap.Modal(dialog);
    const yes = document.getElementById("confirm-yes");
    let waiting = null;
    document.addEventListener("submit", (event) => {
      const form = event.target;
      if (!form.dataset.confirm || form.dataset.agreed) return;
      event.preventDefault();
      waiting = { form, button: event.submitter };
      document.getElementById("confirm-title").textContent = form.dataset.confirm;
      document.getElementById("confirm-text").textContent = form.dataset.text || "";
      yes.textContent = form.dataset.yes || "Continue";
      yes.className = "btn " + ("danger" in form.dataset ? "btn-danger" : "btn-primary");
      modal.show();
    });
    yes.addEventListener("click", () => {
      waiting.form.dataset.agreed = "1";
      modal.hide();
      waiting.form.requestSubmit(waiting.button || undefined);
    });
  }

  // "All institutes" ticks every box of the group
  $$("[data-all-of]").forEach((group) => {
    const all = group.querySelector("[data-all]"), boxes = [...group.querySelectorAll(`input[name="${group.dataset.allOf}"]`)];
    if (!all) return;
    const update = () => { const n = boxes.filter((b) => b.checked).length; all.checked = n === boxes.length; all.indeterminate = n > 0 && n < boxes.length; };
    all.addEventListener("change", () => { boxes.forEach((b) => { b.checked = all.checked; }); update(); });
    boxes.forEach((b) => b.addEventListener("change", update));
    update();
  });
  // A list that depends on another one, such as the departments of the chosen institute
  $$("select[data-depends]").forEach((select) => {
    const parent = document.querySelector(select.dataset.depends);
    if (!parent) return;
    const all = [...select.options], blank = all.find((o) => !o.value), label = blank?.textContent;
    const update = () => {
      const kept = select.value, shown = all.filter((o) => !o.value || (parent.value ? o.dataset.parent === parent.value : !select.dataset.dependsFirst));
      select.replaceChildren(...shown);
      select.disabled = !parent.value && !!select.dataset.dependsFirst;
      if (blank) blank.textContent = select.disabled ? select.dataset.dependsFirst : label;
      select.value = shown.some((o) => o.value === kept) ? kept : "";
    };
    parent.addEventListener("change", update);
    update();
  });
  $$("form[data-auto-submit] select").forEach((select) => select.addEventListener("change", () => select.form.submit()));

  // Tick boxes in a list, with one box that ticks all
  $$("[data-tick-all]").forEach((all) => {
    const boxes = $$(all.dataset.tickAll);
    const bar = document.querySelector(all.dataset.tickBar);
    const count = bar.querySelector("[data-tick-count]");
    const update = () => {
      const n = boxes.filter((b) => b.checked).length;
      bar.hidden = !n;
      count.textContent = `${n} ticked`;
      all.checked = n > 0 && n === boxes.length;
      all.indeterminate = n > 0 && n < boxes.length;
    };
    all.addEventListener("change", () => { boxes.forEach((b) => { b.checked = all.checked; }); update(); });
    boxes.forEach((b) => b.addEventListener("change", update));
    update();
  });
  $$("[data-copy]").forEach((button) => button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.querySelector(button.dataset.copy).textContent.trim());
    button.lastChild.textContent = "Copied";
  }));

  // Show a chosen logo before it is uploaded
  const logo = document.getElementById("id_logo");
  const preview = document.getElementById("logo-preview");
  if (logo && preview) logo.addEventListener("change", () => {
    const [file] = logo.files;
    preview.hidden = !file;
    if (file) preview.src = URL.createObjectURL(file);
  });

  // Filter a table already on the page
  $$("[data-filter-for]").forEach((bar) => {
    const target = bar.dataset.filterFor;
    const rows = $$(`${target} tbody tr`);
    const inputs = $$("[data-filter]", bar);
    const empty = document.querySelector(`[data-filter-empty="${target}"]`);
    const count = document.querySelector(`[data-filter-count="${target}"]`);
    const wanted = new URLSearchParams(location.search);
    inputs.forEach((input) => { if (wanted.get(input.dataset.filter)) input.value = wanted.get(input.dataset.filter); });
    const apply = () => {
      let shown = 0;
      rows.forEach((row) => {
        const match = inputs.every((input) => {
          const value = input.value.trim();
          if (!value) return true;
          return input.dataset.filter === "text" ? row.dataset.text.includes(value.toLowerCase()) : row.dataset[input.dataset.filter] === value;
        });
        row.hidden = !match;
        shown += match;
      });
      if (empty) empty.hidden = shown > 0;
      if (count) count.textContent = shown === rows.length ? `${shown} people` : `${shown} of ${rows.length} people`;
    };
    inputs.forEach((input) => input.addEventListener("input", apply));
    apply();
  });
})();
