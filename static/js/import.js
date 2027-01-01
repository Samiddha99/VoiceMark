/* Excel upload: check the file, show every row, then add the good ones. */
(function () {
  "use strict";
  const { el, icon, send } = Portal;
  const $ = (id) => document.getElementById(id);
  const url = $("upload").dataset.url;
  const RESULT = {
    new: ["status-completed", "circle-plus", "Will be added"], update: ["status-submitted", "pen", "Will be updated"],
    exists: ["", "circle-minus", "Already on record, skipped"], error: ["status-returned", "circle-exclamation", "Needs correction"],
  };
  let file = null;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;

  function problem(text) {
    $("problem").hidden = !text;
    $("problem").lastElementChild.textContent = text || "";
  }
  function body(save) {
    const form = new FormData();
    form.append("file", file);
    form.append("update", $("update").checked ? "1" : "0");
    if ($("password")) form.append("password", $("password").value);
    if (save) form.append("save", "1");
    return form;
  }
  async function check() {
    if (!file) return;
    problem("");
    $("result").hidden = true;
    $("file-name").textContent = `Checking ${file.name}…`;
    const { ok, data } = await send(url, body(false));
    $("file-name").replaceChildren(el("strong", { text: file.name }), " Choose another file to replace it");
    if (!ok) return problem(data.error);
    show(data);
  }
  function show(data) {
    const { counts, rows } = data;
    const ready = counts.new + counts.update;
    const parts = [];
    if (counts.new) parts.push(`${plural(counts.new, "person", "people")} will be added`);
    if (counts.update) parts.push(`${plural(counts.update, "person", "people")} will be updated`);
    if (counts.exists) parts.push(`${plural(counts.exists, "person is", "people are")} already on record`);
    if (counts.error) parts.push(`${plural(counts.error, "row needs", "rows need")} correction and will be left out`);
    const summary = [el("p", { class: "mb-0 fw-semibold", text: parts.join(", ") + "." })];
    if (counts.error) summary.push(el("p", { class: "soft mb-0 mt-1", text: "Correct the marked rows in Excel and choose the file again, or add the rest now and upload the corrected rows later." }));
    if (data.new_departments.length) summary.push(el("p", { class: "mb-0 mt-1" }, "New departments: ", el("strong", { text: data.new_departments.join(", ") }), ". Check the spelling before you continue."));
    $("summary").replaceChildren(...summary);
    // Rows with problems come first, so they are not missed in a long file.
    const ordered = [...rows].sort((a, b) => (b.status === "error") - (a.status === "error"));
    $("rows").replaceChildren(...ordered.map((row) => {
      const [css, mark, text] = RESULT[row.status];
      return el("tr", {}, el("td", { class: "num", text: row.row }), el("td", { text: row.name }), el("td", { text: row.email }), el("td", { text: row.code }), row.institute === undefined ? null : el("td", { text: row.institute }), el("td", { text: row.department }),
        el("td", {}, el("span", { class: `status ${css}` }, icon(mark), text), row.errors.map((e) => el("div", { class: "small", text: e }))));
    }));
    $("save").hidden = !ready;
    $("save").textContent = counts.new ? `Add ${plural(counts.new, "person", "people")}${counts.update ? ` and update ${counts.update}` : ""}` : `Update ${plural(counts.update, "person", "people")}`;
    $("result").hidden = false;
    $("result").scrollIntoView({ block: "start" });
  }
  $("file").addEventListener("change", (event) => { if (event.target.files[0]) { file = event.target.files[0]; event.target.value = ""; check(); } });
  $("update").addEventListener("change", check);
  $("password")?.addEventListener("change", check);
  const drop = $("drop");
  ["dragenter", "dragover"].forEach((name) => drop.addEventListener(name, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((name) => drop.addEventListener(name, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => { if (e.dataTransfer.files[0]) { file = e.dataTransfer.files[0]; check(); } });
  $("save").addEventListener("click", async () => {
    const button = $("save"), label = button.textContent;
    button.disabled = true;
    button.textContent = "Adding…";
    const { ok, data } = await send(url, body(true));
    if (ok) { location.href = data.next; return; }
    button.disabled = false;
    button.textContent = label;
    problem(data.error);
    $("problem").scrollIntoView({ block: "center" });
  });
})();
