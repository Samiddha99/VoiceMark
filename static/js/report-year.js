/* The year report: everything follows the two filters at the top. */
(function () {
  "use strict";
  const { el, icon, readJson } = Portal;
  const { draw, show, view, SERIES } = Charts;
  const $ = (id) => document.getElementById(id);
  const data = readJson("report-data");
  const STATUS = [["completed", "Completed", "#00856a"], ["submitted", "Submitted", "#2e86c1"], ["returned", "Returned", "#c77700"], ["draft", "In progress", "#6a3fa0"], ["none", "Not started", "#b9c4be"]];
  const received = (p) => p.status === "completed" || p.status === "submitted";
  const unique = (key) => [...new Set(data.people.map((p) => p[key]).filter(Boolean))].sort();
  const cache = {};
  let chosen = null, group = "people";

  data.institutes.forEach((i) => $("f-institute").append(el("option", { value: i, text: i })));
  $("f-institute").hidden = !data.institutes.length;
  unique("department").forEach((d) => $("f-department").append(el("option", { value: d, text: d })));
  unique("designation").forEach((d) => $("f-designation").append(el("option", { value: d, text: d })));
  const people = () => data.people.filter((p) => (!$("f-institute").value || p.institute === $("f-institute").value) && (!$("f-department").value || p.department === $("f-department").value) && (!$("f-designation").value || p.designation === $("f-designation").value));
  const day = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

  function facts(list) {
    const done = list.filter(received).length, late = list.filter((p) => p.late).length;
    const items = [["Faculty", list.length], ["Forms received", `${done} (${list.length ? Math.round((100 * done) / list.length) : 0}%)`], ["Still pending", list.length - done], ["Reviews completed", list.filter((p) => p.status === "completed").length], ["Late forms", late]];
    $("facts").replaceChildren(...items.map(([label, value]) => el("div", {}, el("b", { class: "num", text: value }), el("span", { text: label }))));
  }
  function departments(list) {
    const names = [...new Set(list.map((p) => p.department))].sort();
    if (!names.length) return $("departments").replaceChildren(el("p", { class: "soft mb-0", text: "Nobody matches these filters." }));
    draw($("departments"), { name: "Forms by department", head: "Department", labels: names, flat: true, stacked: true, series: STATUS.map(([key, label, color]) => ({ label, color, values: names.map((n) => list.filter((p) => p.department === n && p.status === key).length) })),
      onPick: (i) => { $("f-department").value = names[i]; paint(); } }, view("departments"));
  }
  function timeline(list) {
    const days = {};
    list.forEach((p) => { if (p.submitted) days[p.submitted] = (days[p.submitted] || 0) + 1; });
    const dates = Object.keys(days).sort();
    if (!dates.length) return $("timeline").replaceChildren(el("p", { class: "soft mb-0", text: "No form has been received yet." }));
    // Every day between the first and the last form, so quiet days show as flat steps.
    const all = [];
    const [first, last] = [dates[0], dates[dates.length - 1]].map((d) => new Date(`${d}T00:00:00Z`));
    for (const d = new Date(first); d <= last && all.length < 400; d.setUTCDate(d.getUTCDate() + 1)) all.push(d.toISOString().slice(0, 10));
    let sum = 0;
    const totals = all.map((d) => (sum += days[d] || 0));
    draw($("timeline"), { name: "Forms received over time", labels: all.map(day), line: true, stepped: true, height: 270, series: [{ label: "Forms received so far", values: totals }] });
  }

  const average = (numbers) => numbers.reduce((a, b) => a + b, 0) / numbers.length;
  function middle(numbers) { const s = [...numbers].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }
  const buttons = data.metrics.map((metric) => el("button", { type: "button", class: "pick", "aria-pressed": "false", onclick: () => { chosen = metric; compare(people()); } }, el("span", {}, metric.label, el("small", { text: metric.section }))));
  if (buttons.length) $("metric-list").replaceChildren(...buttons);
  else $("metric-list").replaceChildren(el("p", { class: "p-3 soft mb-0", text: "This form has no number, rating or table questions to compare." }));

  function compare(list) {
    if (!chosen) return;
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(data.metrics[i] === chosen)));
    $("metric-title").textContent = chosen.label;
    const rows = list.filter((p) => p.metrics[chosen.key] !== undefined && p.metrics[chosen.key] !== null).map((p) => ({ ...p, value: p.metrics[chosen.key] })).sort((a, b) => b.value - a.value || a.name.localeCompare(b.name));
    if (!rows.length) { $("metric-note").textContent = ""; $("metric-chart").chart?.destroy(); $("metric-chart").chart = null; return $("metric-chart").replaceChildren(el("p", { class: "soft mb-0", text: "Nobody has answered this yet." })); }
    const numbers = rows.map((r) => r.value);
    let note = `${rows.length} ${rows.length === 1 ? "answer" : "answers"}, average ${show(average(numbers))}, middle value ${show(middle(numbers))}`;
    if (chosen.kind !== "rating") note += `, total ${show(numbers.reduce((a, b) => a + b, 0))}`;
    const max = chosen.kind === "rating" ? chosen.max : undefined;
    if (group === "departments") {
      const names = [...new Set(rows.map((r) => r.department))].sort();
      draw($("metric-chart"), { name: chosen.label, head: "Department", labels: names, flat: true, max, series: [{ label: "Average for each person", values: names.map((n) => Math.round(100 * average(rows.filter((r) => r.department === n).map((r) => r.value))) / 100) }] }, view("metric"));
    } else {
      const table = view("metric") === "table", some = table ? rows : rows.slice(0, 20);
      if (some.length < rows.length) note += `. The chart shows the highest 20, the table has all`;
      draw($("metric-chart"), { name: chosen.label, head: "Name", labels: some.map((r) => r.name), links: some.map((r) => r.url), flat: true, max, series: [{ label: chosen.label, values: some.map((r) => r.value) }], onPick: (i) => { location.href = some[i].url; } }, view("metric"));
    }
    $("metric-note").textContent = note + ".";
  }
  document.querySelectorAll("[data-group]").forEach((button) => button.addEventListener("click", () => {
    group = button.dataset.group;
    document.querySelectorAll("[data-group]").forEach((b) => b.classList.toggle("active", b === button));
    compare(people());
  }));

  function choices(list) {
    $("choices").replaceChildren(...data.choices.map((choice) => {
      const have = list.filter((p) => p.picks[choice.id]);
      return el("section", { class: "sheet" }, el("div", { class: "sheet-head" }, el("h2", { class: "measure", text: choice.label }), el("span", { class: "soft num", text: `${have.length} answered` })),
        el("div", {}, choice.options.map((option) => {
          const who = have.filter((p) => p.picks[choice.id] === option), share = have.length ? Math.round((100 * who.length) / have.length) : 0;
          return el("details", { class: "quote" }, el("summary", {}, el("span", { class: "fw-semibold", text: option }), el("span", { class: "soft num", text: `  ${who.length} (${share}%)` }), el("div", { class: "meter mt-1" }, el("i", { class: "m-completed", style: `width:${share}%` }))),
            el("div", { class: "mt-2" }, who.length ? who.map((p, i) => [i ? ", " : "", el("a", { href: p.url, text: p.name })]) : "Nobody"));
        })));
    }));
  }

  data.questions.forEach((q) => {
    let part = [...$("question").children].find((o) => o.label === q.section);
    if (!part) { part = el("optgroup", { label: q.section }); $("question").append(part); }
    part.append(el("option", { value: q.id, text: q.label.length > 110 ? `${q.label.slice(0, 109)}…` : q.label }));
  });
  async function answers(list) {
    const id = $("question").value;
    if (!id) return;
    if (!cache[id]) {
      $("answers").replaceChildren(el("p", { class: "blank mb-0 soft", text: "Loading…" }));
      try { cache[id] = (await (await fetch(`${data.answersUrl}?question=${encodeURIComponent(id)}`)).json()).answers; }
      catch (error) { return $("answers").replaceChildren(el("p", { class: "blank mb-0", text: "The answers could not be loaded. Choose the question again." })); }
      if ($("question").value !== id) return;
    }
    const word = $("answer-search").value.trim().toLowerCase();
    const found = list.filter((p) => cache[id][p.id] && (!word || cache[id][p.id].toLowerCase().includes(word) || p.name.toLowerCase().includes(word)));
    $("answers").replaceChildren(...(found.length ? found.map((p) => el("div", { class: "quote" }, el("a", { class: "fw-semibold", href: p.url, text: p.name }), el("span", { class: "soft", text: `  ${p.department}` }), el("div", { class: "pre measure mt-1", text: cache[id][p.id] }))) : [el("p", { class: "blank mb-0 soft", text: word ? "No answer has these words." : "Nobody has answered this yet." })]));
  }
  $("question").addEventListener("change", () => answers(people()));
  $("answer-search").addEventListener("input", () => answers(people()));

  function paint() {
    const list = people();
    $("f-clear").hidden = !$("f-institute").value && !$("f-department").value && !$("f-designation").value;
    facts(list); departments(list); timeline(list); compare(list); choices(list); answers(list);
  }
  ["f-institute", "f-department", "f-designation"].forEach((id) => $(id).addEventListener("change", paint));
  $("f-clear").addEventListener("click", () => { $("f-institute").value = ""; $("f-department").value = ""; $("f-designation").value = ""; paint(); });
  document.addEventListener("viewchange", (event) => (event.detail === "departments" ? departments(people()) : compare(people())));
  chosen = data.metrics.find((m) => m.kind !== "count" && data.people.some((p) => p.metrics[m.key])) || data.metrics[0] || null;
  paint();
})();
