/* One person's report: pick a figure to see it over the years and against the averages. */
(function () {
  "use strict";
  const { el, readJson } = Portal;
  const { draw, show, view, SERIES } = Charts;
  const $ = (id) => document.getElementById(id);
  const data = readJson("report-data");
  if (!data.metrics.length) return;
  $("report").hidden = false;
  $("figures-note").textContent = data.own ? "Choose a figure to see it year by year" : "Choose a figure to compare it";

  const now = data.years.indexOf(data.year);
  let chosen = data.metrics.find((m) => m.value && m.kind !== "count") || data.metrics.find((m) => m.value) || data.metrics[0];
  const extra = [];

  function change(metric) {
    if (metric.previous === null || metric.previous === undefined || metric.value === null || metric.value === undefined) return "";
    const by = Math.round((metric.value - metric.previous) * 100) / 100;
    return by === 0 ? `Same as ${data.previousYear}` : `${show(Math.abs(by))} ${by > 0 ? "more" : "less"} than ${data.previousYear}`;
  }
  const buttons = data.metrics.map((metric) => {
    const notes = [change(metric)];
    if (!data.own && metric.department[now] !== null && data.departmentForms > 1) notes.push(`Department average ${show(metric.department[now])}`);
    return el("button", { type: "button", class: "pick", "aria-pressed": "false", onclick: () => { chosen = metric; paint(); } },
      el("span", {}, metric.label, notes.filter(Boolean).map((text) => el("small", { text }))),
      el("b", { class: "num", text: metric.value === null || metric.value === undefined ? "–" : show(metric.value) + (metric.kind === "rating" ? `/${metric.max}` : "") }));
  });
  $("metric-list").replaceChildren(...buttons);

  function paint() {
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(data.metrics[i] === chosen)));
    $("metric-title").textContent = chosen.label;
    const series = [{ label: data.name, values: chosen.history, color: SERIES[0] }];
    // An average over one form is only the same figure again.
    if (data.departmentForms > 1 || (!data.own && data.years.length > 1)) series.push({ label: "Department average", values: chosen.department, color: SERIES[1] });
    if (data.instituteForms > 1 || (!data.own && data.years.length > 1)) series.push({ label: "Institute average", values: chosen.institute, color: SERIES[2] });
    draw($("metric-chart"), { name: chosen.label, head: "Academic year", labels: data.years, series, max: chosen.kind === "rating" ? chosen.max : undefined }, view("metric"));
    if (data.own && data.years.length === 1) $("metric-chart").append(el("p", { class: "soft mt-2 mb-0", text: "This is your first form here. Later years appear beside it." }));
  }
  document.addEventListener("viewchange", paint);

  function card(title, spec, wide) {
    const box = el("div", { class: "sheet-body" });
    $("more-charts").append(el("div", { class: wide ? "col-12" : "col-xl-6" }, el("section", { class: "sheet h-100 mb-0" }, el("div", { class: "sheet-head" }, el("h2", { text: title })), box)));
    extra.push(() => draw(box, spec));
  }
  data.tables.forEach((t) => card(t.label, { name: t.label, labels: t.rows, series: t.series, flat: true }));
  if (data.counts.some((c) => c.value)) card("Entries recorded this year", { name: "Entries recorded", labels: data.counts.map((c) => c.label), series: [{ label: "Entries", values: data.counts.map((c) => c.value) }], flat: true });
  if (data.ratings.length > 1 && data.ratings.every((r) => r.max === data.ratings[0].max)) card("Self-ratings", { name: "Self-ratings", labels: data.ratings.map((r) => r.label), series: [{ label: `Rating out of ${data.ratings[0].max}`, values: data.ratings.map((r) => r.value) }], flat: true, max: data.ratings[0].max });
  if (extra.length) { $("more-charts").hidden = false; extra.forEach((f) => f()); }
  paint();
})();
