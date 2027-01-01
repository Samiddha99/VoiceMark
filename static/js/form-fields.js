/* Draws a form from its data. Used by the pages people fill in and by the editor's preview. */
(function () {
  "use strict";
  const { el, icon } = Portal;

  function answered(field, value) {
    if (field.type === "yesno") return Boolean(value && value.value);
    if (field.type === "list") return Array.isArray(value) && value.some((v) => v && v.trim());
    if (field.type === "table") return Array.isArray(value) && value.some((row) => Object.values(row).some((v) => v !== null && v !== undefined && String(v).trim() !== ""));
    if (field.type === "grid") return field.rows.every((row) => value && value[row.id] !== undefined);
    if (Array.isArray(value)) return value.length > 0;
    return value !== undefined && value !== null && String(value).trim() !== "";
  }
  // A half-typed number reads as empty in the browser. Send a mark instead, so the person is told about it.
  const read = (input) => (input.validity.badInput ? "?" : input.value);

  function draw(root, schema, answers, options = {}) {
    const changed = (field) => options.onChange && options.onChange(field);
    const set = (field, value) => { answers[field.id] = value; clear(field.id); changed(field); };
    const boxes = {};

    function clear(id) {
      const box = boxes[id];
      if (!box || !box.classList.contains("has-error")) return;
      box.classList.remove("has-error");
      box.querySelector(":scope > .wrong")?.remove();
    }

    const makers = {
      text: (f, id) => el("input", { class: "form-control", type: "text", id, maxlength: 500, value: answers[f.id] || "", oninput: (e) => set(f, e.target.value) }),
      number: (f, id) => el("input", { class: "form-control num", type: "number", id, min: 0, step: "any", inputmode: "decimal", style: "max-width:12rem", value: String(answers[f.id] ?? ""), oninput: (e) => set(f, read(e.target)) }),
      date: (f, id) => el("input", { class: "form-control", type: "date", id, style: "max-width:14rem", value: answers[f.id] || "", oninput: (e) => set(f, e.target.value) }),
      longtext(f, id) {
        const area = el("textarea", { class: "form-control", id, maxlength: 10000, oninput: (e) => { set(f, e.target.value); grow(area); } });
        area.value = answers[f.id] || "";
        requestAnimationFrame(() => grow(area));
        return area;
      },
      choice(f, id) {
        const select = el("select", { class: "form-select", id, style: "max-width:26rem", onchange: (e) => set(f, e.target.value) }, el("option", { value: "", text: "Choose" }), f.options.map((o) => el("option", { value: o, text: o })));
        select.value = f.options.includes(answers[f.id]) ? answers[f.id] : "";
        return select;
      },
      multi(f, id) {
        const picked = new Set(answers[f.id] || []);
        return el("div", {}, f.options.map((o, i) => el("div", { class: "form-check" },
          el("input", { class: "form-check-input", type: "checkbox", id: `${id}-${i}`, checked: picked.has(o), onchange: (e) => { e.target.checked ? picked.add(o) : picked.delete(o); set(f, f.options.filter((x) => picked.has(x))); } }),
          el("label", { class: "form-check-label", for: `${id}-${i}`, text: o }))));
      },
      yesno(f, id) {
        const value = { value: "", details: "", ...(answers[f.id] || {}) };
        const details = el("textarea", { class: "form-control mt-2", rows: 3, maxlength: 10000, "aria-label": "Details", placeholder: "Details", oninput: (e) => { value.details = e.target.value; set(f, { ...value }); grow(details); } });
        details.value = value.details;
        const pick = (v, text) => [
          el("input", { class: "btn-check", type: "radio", name: id, id: `${id}-${v}`, checked: value.value === v, onchange: () => { value.value = v; set(f, { ...value }); } }),
          el("label", { class: "btn btn-line", for: `${id}-${v}`, text }),
        ];
        return el("div", {}, el("div", { class: "rating" }, pick("yes", "Yes"), pick("no", "No")), details);
      },
      scale(f, id) {
        const steps = f.labels.map((label, i) => [f.labels.length - i, label]);
        if (f.na) steps.push(["na", "Not applicable"]);
        return el("div", { class: "choices" }, steps.map(([score, label]) => el("div", {},
          el("input", { class: "btn-check", type: "radio", name: id, id: `${id}-${score}`, checked: answers[f.id] === score, onchange: () => set(f, score) }),
          el("label", { class: "btn btn-line w-100", for: `${id}-${score}`, text: label }))),
          f.required ? null : el("div", {}, el("button", { type: "button", class: "btn btn-link w-100", text: "Clear", onclick: (e) => { e.target.closest(".choices").querySelectorAll("input").forEach((i) => { i.checked = false; }); set(f, null); } })));
      },
      grid(f, id) {
        const picked = { ...(answers[f.id] || {}) };
        const steps = f.labels.map((label, i) => [f.labels.length - i, label]);
        if (f.na) steps.push(["na", "Not applicable"]);
        const short = (score) => (score === "na" ? "N/A" : score);
        return el("table", { class: "rate" },
          el("thead", {}, el("tr", {}, el("th", { scope: "col", text: f.code_heading }), el("th", { scope: "col", text: f.heading }),
            steps.map(([score, label]) => el("th", { scope: "col", class: "text-center num" }, String(short(score)), label === String(score) || score === "na" ? null : el("div", { class: "fw-normal small", text: label }))))),
          el("tbody", {}, f.rows.map((row, i) => el("tr", { id: `row-${f.id}-${row.id}` }, el("td", { class: "code num", text: row.code || i + 1 }), el("td", { class: "statement", text: row.label }),
            steps.map(([score, label]) => el("td", { class: "pick-cell" }, el("label", { title: label },
              el("input", { type: "radio", name: `${id}-${row.id}`, checked: picked[row.id] === score, "aria-label": `${row.label} ${label}`,
                onchange: (e) => { picked[row.id] = score; e.target.closest("tr").classList.remove("missing"); set(f, { ...picked }); } }),
              el("span", { text: short(score) }))))))));
      },
      rating(f, id) {
        return el("div", { class: "rating" }, Array.from({ length: f.max }, (_, i) => i + 1).map((n) => [
          el("input", { class: "btn-check", type: "radio", name: id, id: `${id}-${n}`, checked: answers[f.id] === n, onchange: () => set(f, n) }),
          el("label", { class: "btn btn-line num", for: `${id}-${n}`, text: n }),
        ]), el("span", { class: "soft align-self-center ms-1", text: `1 is lowest, ${f.max} is highest` }));
      },
      list(f) {
        const values = Array.from({ length: f.count }, (_, i) => (answers[f.id] || [])[i] || "");
        return el("div", {}, values.map((value, i) => el("div", { class: "input-group mb-2" }, el("span", { class: "input-group-text num", text: i + 1 }),
          el("input", { class: "form-control", type: "text", maxlength: 500, value, "aria-label": `${f.label}, point ${i + 1}`, oninput: (e) => { values[i] = e.target.value; set(f, [...values]); } }))));
      },
      table(f) {
        const rows = (answers[f.id] || []).map((row) => ({ ...row }));
        if (!rows.length) rows.push({});
        const body = el("tbody");
        const push = () => set(f, rows.map((row) => ({ ...row })));
        const cell = (column, row, n) => {
          const label = `${column.label}, row ${n}`, value = row[column.id];
          if (column.type === "choice") {
            const select = el("select", { class: "form-select", "aria-label": label, onchange: (e) => { row[column.id] = e.target.value; push(); } }, el("option", { value: "", text: "Choose" }), column.options.map((o) => el("option", { value: o, text: o })));
            select.value = column.options.includes(value) ? value : "";
            return select;
          }
          const number = column.type === "number";
          return el("input", { class: "form-control" + (number ? " num" : ""), type: column.type === "text" ? "text" : column.type, maxlength: column.type === "text" ? 500 : undefined, min: number ? 0 : undefined, step: number ? "any" : undefined, value: String(value ?? ""), "aria-label": label, oninput: (e) => { row[column.id] = read(e.target); push(); } });
        };
        const paint = () => body.replaceChildren(...rows.map((row, i) => el("tr", {}, el("td", { class: "sno num", text: i + 1 }),
          f.columns.map((c) => el("td", { "data-label": c.label, class: c.type === "number" ? "number" : "" }, cell(c, row, i + 1))),
          el("td", { class: "out" }, el("button", { type: "button", class: "btn btn-line icon-only", "aria-label": `Remove row ${i + 1}`, title: "Remove row", onclick: () => { rows.splice(i, 1); if (!rows.length) rows.push({}); paint(); push(); } }, icon("xmark"))))));
        paint();
        return el("div", {}, el("table", { class: "rows" }, el("thead", {}, el("tr", {}, el("th", { class: "sno", text: "" }), f.columns.map((c) => el("th", { scope: "col", text: c.label })), el("th", { class: "out" }))), body),
          el("button", { type: "button", class: "btn btn-line btn-sm mt-2", onclick: () => { if (rows.length >= 60) return; rows.push({}); paint(); body.lastElementChild.querySelector("input,select").focus(); } }, icon("plus"), "Add row"));
      },
    };
    const grow = (area) => { area.style.height = "auto"; if (area.scrollHeight) area.style.height = `${Math.min(area.scrollHeight + 2, 620)}px`; };
    /** The choices of one question as boxes to tick, side by side: Very well (5), Well (4), ... */
    function ticks(f, name, label, picked, pick) {
      const steps = f.labels.map((text, i) => [f.labels.length - i, text === String(f.labels.length - i) ? text : `${text} (${f.labels.length - i})`]);
      if (f.na) steps.push(["na", "Not applicable"]);
      const box = el("div", { class: "paper-options", role: "radiogroup", "aria-label": label }, steps.map(([score, text]) => el("label", { class: "opt" },
        el("input", { type: "radio", name, checked: picked === score, onchange: () => pick(score) }), el("span", { text }))));
      if (!f.required) box.append(el("button", { type: "button", class: "btn btn-link paper-clear", text: "Clear", onclick: () => { box.querySelectorAll("input").forEach((i) => { i.checked = false; }); pick(null); } }));
      return box;
    }

    /** The layout of the institute's printed form: all rated sections in one ruled table, then the rest as C, D, ... */
    function paper() {
      const rated = schema.sections.filter((s) => s.fields.some((f) => f.type === "scale" || f.type === "grid"));
      const rest = schema.sections.filter((s) => !rated.includes(s));
      let n = 0;
      const line = (f, label, answer, props = {}) => el("div", { class: "paper-question", ...props }, el("div", { class: "paper-no", text: `${f.required ? "*" : ""}${(n += 1)}` }),
        el("div", {}, el("div", { class: "paper-ask", text: label }), answer));
      const question = (f) => {
        const id = `q-${f.id}`;
        if (f.type === "grid") {
          const picked = { ...(answers[f.id] || {}) };
          boxes[f.id] = el("div", { class: "question", id: `box-${f.id}` }, f.rows.map((row) => line(f, row.label,
            ticks(f, `${id}-${row.id}`, row.label, picked[row.id], (score) => { if (score === null) delete picked[row.id]; else picked[row.id] = score; document.getElementById(`row-${f.id}-${row.id}`).classList.remove("missing"); set(f, { ...picked }); }),
            { id: `row-${f.id}-${row.id}` })));
        } else {
          boxes[f.id] = el("div", { class: "question", id: `box-${f.id}` }, line(f, f.label, [f.help ? el("div", { class: "form-text", text: f.help }) : null,
            f.type === "scale" ? ticks(f, id, f.label, answers[f.id], (score) => set(f, score)) : makers[f.type](f, id)]));
        }
        return boxes[f.id];
      };
      const parts = [];
      if (rated.length) {
        parts.push(el("section", { class: "paper-part" }, el("h3", { text: `B. ${options.partB}` }), el("p", { class: "paper-note", text: options.paperNote }),
          el("div", { class: "paper-table" }, rated.map((s, i) => [el("div", { class: "paper-section" }, `${i + 1}. ${s.title}`, s.note ? el("div", { class: "fw-normal pre", text: s.note }) : null), s.fields.map(question)]))));
      }
      rest.forEach((s, i) => {
        const twice = s.fields.length === 1 && s.fields[0].label.trim().toLowerCase() === s.title.trim().toLowerCase();
        parts.push(el("section", { class: "paper-part" }, el("h3", { text: `${String.fromCharCode(67 + i)}. ${s.title}` }), s.note ? el("p", { class: "pre", text: s.note }) : null, s.fields.map((f) => {
          const id = `q-${f.id}`;
          boxes[f.id] = el("div", { class: "question", id: `box-${f.id}` }, el("label", { class: twice ? "visually-hidden" : "paper-ask", for: id, text: `${f.required ? "* " : ""}${f.label}` }),
            f.help ? el("div", { class: "form-text", text: f.help }) : null, makers[f.type](f, id));
          return boxes[f.id];
        })));
      });
      return parts;
    }

    const grouped = new Set(["multi", "yesno", "rating", "scale", "grid", "list", "table"]);
    let number = 0;

    root.replaceChildren(...(options.partB ? paper() : schema.sections.map((section, i) => {
      const box = el("section", { class: "doc-section", id: `s-${section.id}`, "aria-labelledby": `t-${section.id}` }, el("h3", { id: `t-${section.id}` }, el("span", { class: "n", text: `${i + 1}.` }), section.title));
      if (section.note) box.append(el("p", { class: "soft pre", text: section.note }));
      for (const field of section.fields) {
        const id = `q-${field.id}`, group = grouped.has(field.type);
        const star = field.required ? el("span", { class: "req", text: " *", title: "Must be answered" }) : null;
        // A single question worded like its section title is not shown twice.
        const twice = section.fields.length === 1 && field.label.trim().toLowerCase() === section.title.trim().toLowerCase();
        const label = field.type === "scale" ? `${(number += 1)}. ${field.label}` : field.label;
        const head = twice ? el(group ? "legend" : "label", { class: "visually-hidden", for: group ? undefined : id, text: field.label }) : group ? el("legend", {}, label, star) : el("label", { class: "form-label", for: id }, label, star);
        const question = el(group ? "fieldset" : "div", { class: "question", id: `box-${field.id}` }, head, field.help ? el("div", { class: "form-text", text: field.help }) : null, makers[field.type](field, id));
        boxes[field.id] = question;
        box.append(question);
      }
      if (section.attachments) box.append(options.files ? options.files(section) : el("div", { class: "drop soft" }, icon("paperclip"), "Faculty can add extra sheets here (PDF, Word, Excel or picture)"));
      return box;
    })));

    return {
      showErrors(errors) {
        Object.keys(boxes).forEach(clear);
        for (const [id, text] of Object.entries(errors)) {
          if (!boxes[id]) continue;
          boxes[id].classList.add("has-error");
          boxes[id].append(el("div", { class: "wrong", role: "alert" }, icon("circle-exclamation"), ` ${text}`));
          const field = schema.sections.flatMap((s) => s.fields).find((f) => f.id === id);
          if (field.type === "grid") field.rows.forEach((row) => document.getElementById(`row-${id}-${row.id}`).classList.toggle("missing", !(answers[id] && answers[id][row.id] !== undefined)));
        }
        const first = Object.keys(boxes).find((id) => errors[id]);
        return first ? boxes[first] : null;
      },
    };
  }
  window.FormFields = { draw, answered };
})();
