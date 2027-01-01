/* The form editor: sections, questions and answer types, and the review stages of the self-appraisal. */
(function () {
  "use strict";
  const { el, icon, send, readJson } = Portal;
  const $ = (id) => document.getElementById(id);
  const data = readJson("editor-data");
  const feedback = Boolean(data.feedback); // feedback forms have no review stages and no extra sheets
  let schema = data.schema, stages = data.stages || [], dirty = false, leaving = false;
  const open = new Set();
  const newId = (prefix) => `${prefix}_${Array.from(crypto.getRandomValues(new Uint8Array(4)), (b) => b.toString(16).padStart(2, "0")).join("")}`;
  const copy = (value) => JSON.parse(JSON.stringify(value));

  function touch() { dirty = true; $("save-state").textContent = "Changes not saved"; $("save-state").classList.add("bad"); }
  window.addEventListener("beforeunload", (e) => { if (dirty && !leaving) e.preventDefault(); });

  function prepare(field) {
    if (["choice", "multi"].includes(field.type) && !field.options) field.options = ["First choice", "Second choice"];
    if (field.type === "rating" && !field.max) field.max = 5;
    if (field.type === "list" && !field.count) field.count = 3;
    if (["scale", "grid"].includes(field.type) && !field.labels) field.labels = ["Excellent", "Very Good", "Good", "Fair", "Poor"];
    if (field.type === "grid" && !field.rows) Object.assign(field, { heading: "Feedback Parameters", code_heading: "Sl. No.", rows: [1, 2, 3].map((n) => ({ id: newId("r"), code: String(n), label: "" })) });
    if (field.type === "table" && !field.columns) field.columns = [{ id: newId("c"), label: "Details", type: "text" }, { id: newId("c"), label: "Number", type: "number" }];
    return field;
  }
  const newField = () => prepare({ id: newId("f"), type: feedback ? "scale" : "longtext", label: "", help: "", required: false });

  const tool = (label, name, action) => el("button", { type: "button", class: "btn icon-only", title: label, "aria-label": label, onclick: action }, icon(name));
  function move(list, from, to) { if (to < 0 || to >= list.length) return; list.splice(to, 0, list.splice(from, 1)[0]); touch(); paint(); }
  const optionsBox = (target, label) => {
    const area = el("textarea", { class: "form-control", rows: Math.max(3, (target.options || []).length), oninput: (e) => { target.options = e.target.value.split("\n"); touch(); } });
    area.value = (target.options || []).join("\n");
    return el("label", { class: "d-block" }, el("span", { class: "form-label d-block", text: label }), area);
  };
  const smallNumber = (field, key, label, min, max) => el("label", { class: "d-flex align-items-center gap-2" }, el("span", { class: "fw-semibold", text: label }), el("input", { class: "form-control num", style: "width:6rem", type: "number", min, max, value: String(field[key]), oninput: (e) => { field[key] = Number(e.target.value); touch(); } }));

  /** Names of the steps, best first, and whether "Not applicable" may be picked. */
  function scaleBox(field) {
    const area = el("textarea", { class: "form-control", rows: 5, oninput: (e) => { field.labels = e.target.value.split("\n").map((v) => v.trim()).filter(Boolean); touch(); hint(); } });
    area.value = field.labels.join("\n");
    const note = el("p", { class: "form-text m-0" });
    const hint = () => { note.textContent = field.labels.length ? `“${field.labels[0]}” scores ${field.labels.length}, “${field.labels[field.labels.length - 1]}” scores 1.` : ""; };
    hint();
    return el("div", { class: "d-grid gap-2" }, el("label", { class: "d-block" }, el("span", { class: "form-label d-block", text: "Choices, best first, one on each line" }), area), note,
      el("div", { class: "form-check m-0" }, el("input", { class: "form-check-input", type: "checkbox", id: `na-${field.id}`, checked: field.na, onchange: (e) => { field.na = e.target.checked; touch(); } }), el("label", { class: "form-check-label", for: `na-${field.id}`, text: "Offer “Not applicable”, which is left out of the average" })));
  }
  /** The statements of a rating table. Pasting several lines adds one row for each. */
  function rowsBox(field) {
    const list = el("div", {});
    const paintRows = (focus) => {
      list.replaceChildren(...field.rows.map((row, i) => el("div", { class: "ed-col" },
        el("input", { class: "form-control", style: "max-width:5.5rem", value: row.code, maxlength: 12, "aria-label": `Number of row ${i + 1}`, oninput: (e) => { row.code = e.target.value; touch(); } }),
        el("input", { class: "form-control", value: row.label, maxlength: 400, placeholder: "Write the statement", "aria-label": `Statement of row ${i + 1}`, oninput: (e) => { row.label = e.target.value; touch(); },
          onpaste: (e) => {
            const lines = e.clipboardData.getData("text").split(/\r?\n/).map((v) => v.trim()).filter(Boolean);
            if (lines.length < 2) return;
            e.preventDefault();
            const prefix = (field.rows[0].code.match(/^\D*/) || [""])[0];
            const clean = lines.map((v) => v.replace(/^\s*(?:CO|PO|PSO)?\s*\d+\s*[:.)-]\s*/i, ""));
            row.label = clean[0];
            field.rows.splice(i + 1, 0, ...clean.slice(1).map((label, n) => ({ id: newId("r"), code: `${prefix}${i + n + 2}`, label })));
            // Pasted lines take the place of empty or sample rows below them.
            field.rows = field.rows.filter((r, n) => n < i + clean.length || (r.label && !r.label.startsWith("[Insert")));
            touch(); paintRows(i + clean.length - 1);
          } }),
        tool("Move row up", "arrow-up", () => { if (i) { field.rows.splice(i - 1, 0, field.rows.splice(i, 1)[0]); touch(); paintRows(); } }),
        tool("Remove row", "xmark", () => { if (field.rows.length > 1) { field.rows.splice(i, 1); touch(); paintRows(); } }))));
      if (focus !== undefined) list.children[focus].querySelectorAll("input")[1].focus();
    };
    paintRows();
    const add = () => {
      const last = field.rows[field.rows.length - 1].code.match(/^(\D*)(\d+)$/);
      field.rows.push({ id: newId("r"), code: last ? `${last[1]}${Number(last[2]) + 1}` : "", label: "" });
      touch(); paintRows(field.rows.length - 1);
    };
    const small = (key, label, max) => el("label", { class: "flex-grow-1" }, el("span", { class: "form-label d-block", text: label }), el("input", { class: "form-control", value: field[key], maxlength: max, oninput: (e) => { field[key] = e.target.value; touch(); } }));
    return el("div", { class: "d-grid gap-3" }, el("div", { class: "d-flex flex-wrap gap-3" }, small("code_heading", "Heading of the first column", 20), small("heading", "Heading of the statements", 120)),
      el("div", {}, el("span", { class: "form-label d-block", text: "Rows" }), list, el("button", { type: "button", class: "btn btn-line btn-sm", onclick: add }, icon("plus"), "Add row"),
        el("p", { class: "form-text m-0 mt-1", text: "You can paste a whole list. Each line becomes a row." })));
  }

  function settings(field) {
    const box = el("div", { class: "ed-more d-grid gap-3" });
    box.append(el("label", { class: "d-block" }, el("span", { class: "form-label d-block", text: "Hint shown under the question" }), el("input", { class: "form-control", maxlength: 400, value: field.help || "", oninput: (e) => { field.help = e.target.value; touch(); } })));
    if (["choice", "multi"].includes(field.type)) box.append(optionsBox(field, "Choices, one on each line"));
    if (field.type === "rating") box.append(smallNumber(field, "max", "Highest rating", 3, 10));
    if (field.type === "list") box.append(smallNumber(field, "count", "Number of points", 1, 10));
    if (["scale", "grid"].includes(field.type)) box.append(scaleBox(field));
    if (field.type === "grid") box.append(rowsBox(field));
    if (field.type === "table") {
      const list = el("div", {}, field.columns.map((column, i) => el("div", {}, el("div", { class: "ed-col" },
        el("input", { class: "form-control", value: column.label, maxlength: 80, "aria-label": `Heading of column ${i + 1}`, oninput: (e) => { column.label = e.target.value; touch(); } }),
        el("select", { class: "form-select", style: "max-width:11rem", "aria-label": `Type of column ${i + 1}`, onchange: (e) => { column.type = e.target.value; if (column.type === "choice" && !column.options) column.options = ["First choice", "Second choice"]; touch(); paint(); } }, Object.entries(data.columnTypes).map(([key, text]) => el("option", { value: key, text, selected: key === column.type }))),
        tool("Move column left", "arrow-up", () => move(field.columns, i, i - 1)), tool("Remove column", "xmark", () => { if (field.columns.length > 1) { field.columns.splice(i, 1); touch(); paint(); } })),
        column.type === "choice" ? el("div", { class: "mb-3" }, optionsBox(column, `Choices for “${column.label}”, one on each line`)) : null)));
      box.append(el("div", {}, el("span", { class: "form-label d-block", text: "Columns" }), list, field.columns.length < 8 ? el("button", { type: "button", class: "btn btn-line btn-sm", onclick: () => { field.columns.push({ id: newId("c"), label: "", type: "text" }); touch(); paint(); } }, icon("plus"), "Add column") : null),
        el("p", { class: "form-text m-0", text: "Number columns are added up in the reports." }));
    }
    return box;
  }

  function fieldRow(section, field, i) {
    const label = el("input", { class: "form-control", value: field.label, maxlength: 400, placeholder: "Write the question", "aria-label": "Question", oninput: (e) => { field.label = e.target.value; touch(); } });
    const type = el("select", { class: "form-select", "aria-label": "Answer type", onchange: (e) => { field.type = e.target.value; prepare(field); if (["choice", "multi", "rating", "scale", "grid", "list", "table"].includes(field.type)) open.add(field.id); touch(); paint(); } }, Object.entries(data.types).map(([key, text]) => el("option", { value: key, text, selected: key === field.type })));
    const must = el("div", { class: "form-check m-0 text-nowrap" }, el("input", { class: "form-check-input", type: "checkbox", id: `must-${field.id}`, checked: field.required, onchange: (e) => { field.required = e.target.checked; touch(); } }), el("label", { class: "form-check-label", for: `must-${field.id}`, text: "Must answer" }));
    const shown = open.has(field.id);
    const more = tool("Question settings", "gear", () => { shown ? open.delete(field.id) : open.add(field.id); paint(); });
    more.setAttribute("aria-expanded", String(shown));
    return el("div", { class: "ed-field", id: `ed-${field.id}`, data: { id: field.id } }, el("div", { class: "ed-field-row" }, el("span", { class: "grip", title: "Drag to move" }, icon("grip-vertical")), label,
      el("div", { class: "ed-tools" }, more, tool("Move up", "arrow-up", () => move(section.fields, i, i - 1)), tool("Move down", "arrow-down", () => move(section.fields, i, i + 1)),
        tool("Copy question", "copy", () => { const twin = { ...copy(field), id: newId("f") }; section.fields.splice(i + 1, 0, twin); touch(); paint(); }),
        tool("Delete question", "trash", () => { section.fields.splice(i, 1); touch(); paint(); }))), el("div", { class: "ed-field-row" }, type, must), shown ? settings(field) : null);
  }

  function sectionBox(section, i) {
    const list = el("div", { class: "ed-fields", data: { section: section.id }, style: "min-height:12px" }, section.fields.map((f, n) => fieldRow(section, f, n)));
    return el("div", { class: "ed-section", id: `ed-${section.id}`, data: { id: section.id } }, el("div", { class: "ed-section-head" }, el("span", { class: "grip", title: "Drag to move" }, icon("grip-vertical")), el("strong", { class: "num", text: `${i + 1}.` }),
      el("input", { class: "form-control", value: section.title, maxlength: 160, "aria-label": "Section title", oninput: (e) => { section.title = e.target.value; touch(); names(); } }),
      el("div", { class: "ed-tools" }, tool("Move section up", "arrow-up", () => move(schema.sections, i, i - 1)), tool("Move section down", "arrow-down", () => move(schema.sections, i, i + 1)), tool("Delete section", "trash", (e) => removeSection(section, e.currentTarget)))),
      list, el("div", { class: "ed-foot" }, el("button", { type: "button", class: "btn btn-line btn-sm", onclick: () => { const field = newField(); section.fields.push(field); open.add(field.id); touch(); paint(); $(`ed-${field.id}`).querySelector("input").focus(); } }, icon("plus"), "Add question"),
        feedback ? null : el("div", { class: "form-check m-0" }, el("input", { class: "form-check-input", type: "checkbox", id: `sheet-${section.id}`, checked: section.attachments, onchange: (e) => { section.attachments = e.target.checked; touch(); } }), el("label", { class: "form-check-label", for: `sheet-${section.id}`, text: "Allow extra sheets" })),
        el("input", { class: "form-control form-control-sm flex-grow-1 w-auto", value: section.note || "", maxlength: 600, placeholder: "Note under the section title (optional)", "aria-label": "Section note", oninput: (e) => { section.note = e.target.value; touch(); } })));
  }
  function removeSection(section, button) {
    // The first press asks, the second press removes.
    if (section.fields.length && !button.dataset.sure) {
      button.dataset.sure = "1";
      button.className = "btn btn-danger btn-sm text-white text-nowrap";
      button.textContent = "Delete section?";
      button.addEventListener("blur", paint, { once: true });
      return;
    }
    schema.sections = schema.sections.filter((s) => s !== section);
    touch(); paint();
  }

  function names() { $("section-links").replaceChildren(...schema.sections.map((s, i) => el("a", { href: `#ed-${s.id}`, text: `${i + 1}. ${s.title || "Untitled section"}` }))); }
  let sorters = [];
  function paint() {
    const y = window.scrollY;
    sorters.forEach((s) => s.destroy());
    $("sections").replaceChildren(...schema.sections.map(sectionBox));
    names();
    const lookup = Object.fromEntries(schema.sections.flatMap((s) => s.fields).map((f) => [f.id, f]));
    const settle = () => {
      schema.sections = [...$("sections").children].map((box) => {
        const section = schema.sections.find((s) => s.id === box.dataset.id);
        section.fields = [...box.querySelectorAll(".ed-field")].map((row) => lookup[row.dataset.id]);
        return section;
      });
      touch();
      setTimeout(paint);
    };
    const common = { handle: ".grip", animation: 120, onEnd: settle };
    sorters = [new Sortable($("sections"), { ...common, draggable: ".ed-section" }), ...[...document.querySelectorAll(".ed-fields")].map((list) => new Sortable(list, { ...common, group: "fields", draggable: ".ed-field" }))];
    window.scrollTo(0, y);
  }
  function paintStages() {
    if (feedback) return;
    $("stages").replaceChildren(...stages.map((stage) => el("div", { class: "row g-2 mb-3 align-items-end" },
      el("label", { class: "col-md-7" }, el("span", { class: "form-label d-block", text: "Heading on the form" }), el("input", { class: "form-control", value: stage.label, maxlength: 160, oninput: (e) => { stage.label = e.target.value; touch(); } })),
      el("label", { class: "col-md-3" }, el("span", { class: "form-label d-block", text: "Short name" }), el("input", { class: "form-control", value: stage.short, maxlength: 40, oninput: (e) => { stage.short = e.target.value; touch(); } })),
      el("div", { class: "col-md-2 pb-2" }, el("div", { class: "form-check form-switch" }, el("input", { class: "form-check-input", type: "checkbox", role: "switch", id: `stage-${stage.key}`, checked: stage.enabled, onchange: (e) => { stage.enabled = e.target.checked; touch(); } }), el("label", { class: "form-check-label", for: `stage-${stage.key}`, text: "In use" }))))));
  }

  $("add-section").addEventListener("click", () => {
    const section = { id: newId("s"), title: "", note: "", attachments: !feedback, fields: [newField()] };
    schema.sections.push(section);
    touch(); paint();
    $(`ed-${section.id}`).querySelector("input").focus();
  });
  const standard = $("standard");
  standard.dataset.label = standard.textContent;
  standard.addEventListener("click", () => {
    if (!standard.dataset.sure) { standard.dataset.sure = "1"; standard.textContent = "Replace all questions? Press again to confirm"; standard.classList.add("text-danger"); return; }
    delete standard.dataset.sure;
    standard.textContent = standard.dataset.label;
    standard.classList.remove("text-danger");
    schema = copy(data.standard);
    touch(); paint();
  });

  $("save").addEventListener("click", async () => {
    const button = $("save");
    button.disabled = true;
    const { ok, data: reply } = await send(data.saveUrl, { schema, stages });
    button.disabled = false;
    $("problems").hidden = ok;
    if (!ok) {
      $("problems").querySelector("ul").replaceChildren(...(reply.errors || [reply.error]).map((text) => el("li", { text })));
      $("problems").scrollIntoView({ block: "center" });
      return;
    }
    schema = reply.schema; stages = reply.stages || []; dirty = false;
    $("save-state").textContent = "All changes saved";
    $("save-state").classList.remove("bad");
    button.lastChild.textContent = "Saved";
    setTimeout(() => { button.lastChild.textContent = "Save form"; }, 1800);
    paint(); paintStages();
  });

  function show(preview) {
    $("edit-view").hidden = preview;
    $("preview-view").hidden = !preview;
    $("tab-edit").classList.toggle("active", !preview);
    $("tab-preview").classList.toggle("active", preview);
    if (preview) {
      const clean = copy(schema);
      clean.sections.forEach((s) => s.fields.forEach((f) => { if (f.options) f.options = f.options.filter((o) => o.trim()); (f.columns || []).forEach((c) => { if (c.options) c.options = c.options.filter((o) => o.trim()); }); }));
      FormFields.draw($("preview"), clean, {}, { partB: data.partB, paperNote: data.paperNote });
    }
  }
  $("tab-edit").addEventListener("click", () => show(false));
  $("tab-preview").addEventListener("click", () => show(true));
  $("preview").addEventListener("submit", (e) => e.preventDefault());
  paint(); paintStages();
})();
