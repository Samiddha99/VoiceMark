/* The page where a faculty member fills in the form: autosave, extra sheets and submitting. */
(function () {
  "use strict";
  const { $$, el, icon, send, readJson } = Portal;
  const $ = (id) => document.getElementById(id);
  const data = readJson("form-data");
  const { schema, answers } = data;
  const fields = schema.sections.flatMap((s) => s.fields);
  const files = data.files;
  let changes = 0, savedChanges = 0, running = null, timer = null, leaving = false;

  // ---- saving
  function state(text, bad) { $("save-state").textContent = text; $("save-state").classList.toggle("bad", Boolean(bad)); }
  function touched() {
    changes += 1;
    state("Saving…");
    clearTimeout(timer);
    timer = setTimeout(save, 1200);
    progress();
  }
  function save() {
    clearTimeout(timer);
    if (running) return running.then(() => (changes > savedChanges ? save() : true));
    const upTo = changes;
    running = send(data.saveUrl, { answers }).then(({ ok, data: reply }) => {
      running = null;
      if (!ok) {
        state(`Not saved. ${reply.error || ""}`, true);
        timer = setTimeout(save, 15000);
        return false;
      }
      savedChanges = upTo;
      const wrong = Object.keys(reply.errors || {});
      if (wrong.length) { form.showErrors(reply.errors); state("Saved, except the marked answers", true); }
      else if (changes === upTo) state(`Saved at ${reply.savedAt}`);
      return true;
    });
    return running;
  }
  window.addEventListener("beforeunload", (event) => { if (!leaving && changes > savedChanges) event.preventDefault(); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden" && changes > savedChanges) save(); });

  // ---- extra sheets
  function sheets(section) {
    const list = el("div", { class: "files ms-0 mt-2" });
    const wrong = el("div", { class: "wrong text-danger fw-semibold mt-1", role: "alert" });
    const input = el("input", { type: "file", class: "visually-hidden", multiple: true, accept: data.extensions.map((e) => `.${e}`).join(","), onchange: (e) => { add([...e.target.files]); e.target.value = ""; } });
    const drop = el("label", { class: "drop" }, icon("paperclip"), el("strong", { text: "Add extra sheet" }), el("span", { class: "soft", text: `PDF, Word, Excel or picture, up to ${data.maxMb} MB each` }), input);
    const paint = () => list.replaceChildren(...files.filter((f) => f.section === section.id).map((f) => el("span", { class: "file" }, icon("paperclip"),
      el("a", { href: f.url, target: "_blank", rel: "noopener" }, el("span", { text: f.name })),
      el("button", { type: "button", "aria-label": `Remove ${f.name}`, title: "Remove", onclick: () => remove(f) }, icon("xmark")))));
    async function add(chosen) {
      wrong.textContent = "";
      for (const file of chosen) {
        const extension = file.name.split(".").pop().toLowerCase();
        if (!data.extensions.includes(extension)) { wrong.textContent = `${file.name}: this kind of file is not accepted.`; continue; }
        if (file.size > data.maxMb * 1048576) { wrong.textContent = `${file.name} is larger than ${data.maxMb} MB.`; continue; }
        const body = new FormData();
        body.append("section", section.id);
        body.append("file", file);
        state(`Uploading ${file.name}…`);
        const { ok, data: reply } = await send(data.uploadUrl, body);
        if (ok) { files.push(reply); state(`${file.name} added`); } else { wrong.textContent = `${file.name}: ${reply.error}`; state("File not added", true); }
        paint();
      }
    }
    async function remove(file) {
      const { ok, data: reply } = await send(data.deleteUrl.replace("/0/", `/${file.id}/`), {});
      if (ok) { files.splice(files.indexOf(file), 1); state(`${file.name} removed`); paint(); } else wrong.textContent = reply.error;
    }
    ["dragenter", "dragover"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => add([...e.dataTransfer.files]));
    paint();
    return el("div", { class: "mt-3" }, drop, list, wrong);
  }

  const form = FormFields.draw($("form"), schema, answers, { onChange: touched, files: sheets });
  $("form").addEventListener("submit", (event) => event.preventDefault());

  // ---- progress and section list
  const links = schema.sections.map((section, i) => el("a", { href: `#s-${section.id}` }, icon("circle", "regular"), `${i + 1}. ${section.title}`));
  $("section-links").replaceChildren(...links);
  function missing() {
    const found = {};
    for (const field of fields) {
      if (!field.required) continue;
      if (!FormFields.answered(field, answers[field.id])) found[field.id] = "This question must be answered.";
      else if (field.type === "list" && answers[field.id].some((v) => !v.trim())) found[field.id] = `Give all ${field.count} points.`;
    }
    return found;
  }
  function progress() {
    const done = fields.filter((f) => FormFields.answered(f, answers[f.id])).length;
    const percent = fields.length ? Math.round((100 * done) / fields.length) : 0;
    $("percent").textContent = `${percent}% answered`;
    $("percent-bar").style.width = `${percent}%`;
    schema.sections.forEach((section, i) => {
      const count = section.fields.filter((f) => FormFields.answered(f, answers[f.id])).length;
      const full = count === section.fields.length, bad = section.fields.some((f) => document.getElementById(`box-${f.id}`).classList.contains("has-error"));
      links[i].classList.toggle("full", full);
      links[i].classList.toggle("bad", bad);
      links[i].firstChild.className = bad ? "fa-solid fa-circle-exclamation" : full ? "fa-solid fa-circle-check" : count ? "fa-solid fa-circle-half-stroke" : "fa-regular fa-circle";
    });
    return done;
  }
  progress();
  const seen = new IntersectionObserver((entries) => entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    links.forEach((a) => a.classList.toggle("on", a.hash === `#${entry.target.id}`));
  }), { rootMargin: "-10% 0px -75% 0px" });
  $$(".doc-section", $("form")).forEach((s) => seen.observe(s));

  // ---- submitting
  const modal = new bootstrap.Modal($("submit"));
  const problem = (text) => { $("submit-problem").hidden = !text; $("submit-problem").lastElementChild.textContent = text || ""; };
  function point(errors) {
    const first = form.showErrors(errors);
    progress();
    const n = Object.keys(errors).length;
    state(`${n} ${n === 1 ? "answer needs" : "answers need"} attention before you can submit`, true);
    first?.scrollIntoView({ block: "center" });
    first?.querySelector("input,textarea,select")?.focus({ preventScroll: true });
  }
  $("save-now").addEventListener("click", () => { state("Saving…"); save(); });
  $("review").addEventListener("click", async () => {
    const gaps = missing();
    if (Object.keys(gaps).length) return point(gaps);
    if (changes > savedChanges && !(await save())) return;
    const done = progress();
    $("submit-summary").textContent = done === fields.length ? "All questions are answered. After you submit, the form goes to the reviewers." : `${done} of ${fields.length} questions are answered. The rest are optional and stay blank. After you submit, the form goes to the reviewers.`;
    problem("");
    modal.show();
  });
  $("declaration").addEventListener("change", (e) => { $("submit-now").disabled = !e.target.checked; });
  $("submit-now").addEventListener("click", async () => {
    const button = $("submit-now");
    button.disabled = true;
    clearTimeout(timer);
    if (running) await running;
    const { ok, data: reply } = await send(data.submitUrl, { answers, declaration: $("declaration").checked });
    if (ok) { leaving = true; location.href = reply.next; return; }
    button.disabled = false;
    if (reply.errors) { modal.hide(); point(reply.errors); } else problem(reply.error);
  });
})();
