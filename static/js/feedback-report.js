/* Results of a feedback form. The server works out the figures, this page draws them. */
(function () {
  "use strict";
  const { el, readJson } = Portal;
  const { draw, show, view } = Charts;
  const $ = (id) => document.getElementById(id);
  const data = readJson("report-data");
  // Five steps from best to lowest: two greens, grey, two warm tones. Every segment also has its number in the table.
  const STEPS = { 2: ["#00856a", "#c2553a"], 3: ["#00856a", "#b9c4be", "#c2553a"], 4: ["#00856a", "#74bfa9", "#e6a48f", "#c2553a"], 5: ["#00856a", "#74bfa9", "#c5cfca", "#e6a48f", "#c2553a"] };
  const cut = (text, n) => (text.length > n ? `${text.slice(0, n - 1)}…` : text);

  function averages() {
    const rows = data.ratings.filter((r) => r.average !== null);
    if (!$("averages")) return;
    const tops = new Set(rows.map((r) => r.max));
    draw($("averages"), { name: "Average of each question", head: "Question", labels: rows.map((r) => (view("averages") === "table" ? `${r.code}. ${r.label}` : `${r.code}. ${cut(r.label, 46)}`)), flat: true,
      max: tops.size === 1 ? [...tops][0] : undefined, series: [{ label: tops.size === 1 ? `Average out of ${[...tops][0]}` : "Average", values: rows.map((r) => r.average) }], onPick: (i) => { choose(rows[i]); $("spread").scrollIntoView({ block: "center" }); } }, view("averages"));
  }
  if ($("sections") && data.sections.length > 1) draw($("sections"), { name: "Average of each section", head: "Section", labels: data.sections.map((s) => s.label), flat: true, max: 5, series: [{ label: "Average out of 5", values: data.sections.map((s) => s.average) }] });
  if ($("comparison") && data.comparison.length) draw($("comparison"), { name: "Average of each course", head: "Course", labels: data.comparison.map((c) => `${c.label}, ${c.detail}`), flat: true, max: 5, series: [{ label: "Average out of 5", values: data.comparison.map((c) => c.average) }] });

  // How the answers to one question are spread
  const picks = data.ratings.map((rating) => el("button", { type: "button", class: "pick", "aria-pressed": "false", onclick: () => choose(rating) }, el("span", {}, `${rating.code ? `${rating.code}. ` : ""}${rating.label}`), el("b", { class: "num", text: rating.average === null ? "–" : show(rating.average) })));
  let chosen = null;
  function choose(rating) {
    chosen = rating;
    picks.forEach((b, i) => b.setAttribute("aria-pressed", String(data.ratings[i] === rating)));
    $("spread-title").textContent = rating.label;
    $("spread-note").textContent = `${rating.answers} ${rating.answers === 1 ? "answer" : "answers"}${rating.na_count ? `, ${rating.na_count} said not applicable` : ""}${rating.average === null ? "" : `, average ${show(rating.average)} out of ${rating.max}`}`;
    const colors = STEPS[rating.max];
    const labels = rating.labels.map((l, i) => (l === String(rating.max - i) ? l : `${l} (${rating.max - i})`));
    $("spread-bars").replaceChildren(...labels.map((label, i) => {
      const share = rating.answers ? Math.round((100 * rating.counts[i]) / rating.answers) : 0;
      return el("div", { class: "mb-2" }, el("div", { class: "d-flex justify-content-between" }, el("span", { text: label }), el("span", { class: "num soft", text: `${rating.counts[i]} (${share}%)` })),
        el("div", { class: "meter", style: "height:14px" }, el("i", { style: `width:${share}%;background:${colors ? colors[i] : "#00856a"}` })));
    }));
  }
  if ($("spread-list") && picks.length) { $("spread-list").replaceChildren(...picks); choose(data.ratings[0]); }
  document.addEventListener("viewchange", averages);
  averages();

  const search = $("comment-search");
  if (search) search.addEventListener("input", () => document.querySelectorAll("[data-comment]").forEach((c) => { c.hidden = !c.textContent.toLowerCase().includes(search.value.trim().toLowerCase()); }));
})();
