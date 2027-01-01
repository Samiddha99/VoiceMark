/* Submitting a grievance, and checking files before they are sent. */
(function () {
  "use strict";
  const { $$, el, icon } = Portal;
  const $ = (id) => document.getElementById(id);
  const LIMIT = { document: 10, image: 10, audio: 25, video: 50 };
  const KINDS = { image: ["jpg", "jpeg", "png", "webp"], audio: ["mp3", "wav", "m4a", "aac", "ogg", "opus", "amr"], video: ["mp4", "mov", "m4v", "webm", "3gp", "mkv"] };
  const ending = (name) => name.split(".").pop().toLowerCase();
  const kindOf = (name) => Object.keys(KINDS).find((kind) => KINDS[kind].includes(ending(name))) || "document";
  const size = (bytes) => (bytes < 1048576 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1048576).toFixed(1)} MB`);

  /** Say at once when a file is too large or of a wrong type, instead of after a long upload. */
  function problems(input) {
    const accepted = input.accept.split(",").map((a) => a.slice(1)), found = [];
    if (input.files.length > Number(input.dataset.files)) found.push(`Choose at most ${input.dataset.files} files.`);
    for (const file of input.files) {
      const limit = LIMIT[kindOf(file.name)];
      if (!accepted.includes(ending(file.name))) found.push(`${file.name}: this type of file is not accepted.`);
      else if (file.size > limit * 1048576) found.push(`${file.name}: larger than ${limit} MB.`);
    }
    return found;
  }
  $$("input[type=file][data-files]").forEach((input) => input.addEventListener("change", () => {
    input.setCustomValidity(problems(input).join(" "));
    input.reportValidity();
    if (input.form.id === "grievance") $("picked").replaceChildren(...Array.from(input.files, (f) => el("li", {}, icon({ image: "file-image", audio: "file-audio", video: "file-video" }[kindOf(f.name)] || "file-lines"), `${f.name} `, el("span", { class: "soft", text: size(f.size) }))));
  }));

  const form = $("grievance");
  if (!form) return;
  const picked = (name) => form.querySelector(`[name=${name}]:checked`)?.value || "";

  // The categories of the chosen level, and the phone numbers for urgent ones
  const category = $("id_category"), all = [...category.options];
  function update() {
    const level = picked("level"), kept = category.value, shown = all.filter((o) => !o.value || (level && o.dataset.levels.split(" ").includes(level)));
    category.replaceChildren(...shown);
    category.disabled = !level;
    all[0].textContent = level ? "Choose the category" : "Choose Departmental or Institutional first";
    category.value = shown.some((o) => o.value === kept) ? kept : "";
    $("helplines").hidden = !category.selectedOptions[0]?.hasAttribute("data-urgent");
    const hidden = picked("identity") === "anonymous";
    $("anonymous-note").hidden = !hidden;
    $("contact-row").hidden = picked("identity") !== "named";
  }
  form.addEventListener("change", update);
  form.addEventListener("input", ({ target }) => {  // a corrected field loses its message
    const box = form.querySelector(`[data-error="${target.name}"]`);
    if (box) box.textContent = "";
    target.classList.remove("is-invalid");
    target.closest("div")?.querySelectorAll(":scope > .js-error").forEach((e) => e.remove());
  });
  update();

  // Faculty concerned: search, and stop at five
  const boxes = $$("#faculty-pick input"), most = 5;
  $("faculty-search").addEventListener("input", (event) => {
    const text = event.target.value.trim().toLowerCase();
    boxes.forEach((b) => { b.parentElement.hidden = !!text && !b.checked && !b.parentElement.dataset.text.includes(text); });
  });
  $("faculty-search").addEventListener("keydown", (event) => { if (event.key === "Enter") event.preventDefault(); });
  const count = () => { const full = boxes.filter((b) => b.checked).length >= most; boxes.forEach((b) => { b.disabled = full && !b.checked; }); };
  boxes.forEach((b) => b.addEventListener("change", count));
  count();

  function show(errors) {
    $$("[data-error]", form).forEach((box) => { box.textContent = ""; });
    $$(".js-error", form).forEach((box) => box.remove());
    $$(".is-invalid", form).forEach((input) => input.classList.remove("is-invalid"));
    let first = null;
    for (const [name, texts] of Object.entries(errors)) {
      const input = form.querySelector(`[name=${name}]`), box = form.querySelector(`[data-error=${name}]`);
      if (box) box.textContent = texts.join(" ");
      else if (input) input.closest("div").append(el("div", { class: "invalid-feedback d-block js-error", text: texts.join(" ") }));
      if (input && !["radio", "checkbox"].includes(input.type)) input.classList.add("is-invalid");
      if (input && (!first || input.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING)) first = input;
    }
    first?.focus();
    (first?.closest(".sheet") || form).scrollIntoView({ block: "start" });
  }
  function fail(text) {
    $("send-error").hidden = !text;
    $("send-error").lastElementChild.textContent = text || "";
    $("send").disabled = false;
    $("upload").hidden = true;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const files = problems($("id_files"));
    if (files.length) { show({ files }); return; }
    fail("");
    $("send").disabled = true;
    const request = new XMLHttpRequest(), data = new FormData(form);
    request.open("POST", location.pathname);
    request.setRequestHeader("X-Requested-With", "fetch");
    request.responseType = "json";
    if ($("id_files").files.length) {
      $("upload").hidden = false;
      request.upload.addEventListener("progress", (e) => {
        const share = Math.round((100 * e.loaded) / e.total);
        $("upload").querySelector("i").style.width = `${share}%`;
        $("upload-text").textContent = share < 100 ? `Sending the files: ${share}%` : "Checking the files";
      });
    }
    request.onload = () => {
      const reply = request.response || {};
      if (request.status === 200 && reply.next) { location.href = reply.next; return; }
      if (request.status === 200 && reply.code) { receipt(reply); return; }
      if (reply.errors) show(reply.errors);
      fail(reply.error || (request.responseURL.includes("/login/") ? "You are signed out. Sign in again in another tab, then submit." : request.status === 413 ? "The files are too large together. Send fewer or smaller ones." : "The portal could not finish this. Try again."));
    };
    request.onerror = () => fail("The portal could not be reached. Check your connection.");
    request.send(data);
  });

  /** The code of an anonymous grievance is shown here once and is not kept anywhere. */
  function receipt({ reference, code }) {
    form.reset();
    $("receipt-reference").textContent = reference;
    $("receipt-code").textContent = code;
    const text = `Grievance reference ID: ${reference}\nSecret code: ${code}\nFollow it at: ${location.origin}/grievance/track/\n`;
    $("receipt-copy").onclick = async () => { await navigator.clipboard.writeText(text); $("receipt-copy").lastElementChild.textContent = "Copied"; };
    $("receipt-save").onclick = () => {
      const link = el("a", { href: URL.createObjectURL(new Blob([text], { type: "text/plain" })), download: `${reference}.txt` });
      link.click();
      URL.revokeObjectURL(link.href);
    };
    new bootstrap.Modal($("receipt")).show();
  }
})();
