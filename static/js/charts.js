/* One way of drawing every chart, with a table behind each one. */
(function () {
  "use strict";
  const { el } = Portal;
  // Series colours were checked for colour-blind separation in this order. Keep the order.
  const SERIES = ["#00856a", "#c77700", "#6a3fa0", "#2e86c1", "#c2416b"];
  const INK = "#1b2723", SOFT = "#56645e", GRID = "#e3e9e6";
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.font.size = 13.5;
  Chart.defaults.color = SOFT;
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.animation.duration = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 250;
  Object.assign(Chart.defaults.plugins.tooltip, { backgroundColor: INK, padding: 10, cornerRadius: 4, boxPadding: 5 });
  Object.assign(Chart.defaults.plugins.legend.labels, { boxWidth: 12, boxHeight: 12, color: INK, padding: 14 });

  const show = (n) => (n === null || n === undefined ? "" : Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
  const shorten = (text, n) => (text.length > n ? `${text.slice(0, n - 1)}…` : text);

  /** Long names take two lines beside a flat bar. */
  function lines(text) {
    const room = window.innerWidth < 600 ? 16 : 24;
    if (text.length <= room) return text;
    const at = text.lastIndexOf(" ", room);
    return at < 1 ? shorten(text, room + 2) : [text.slice(0, at), shorten(text.slice(at + 1), room + 2)];
  }

  /** Write the value at the end of each bar when there is room for all of them. */
  const values = {
    id: "values",
    afterDatasetsDraw(chart, args, options) {
      if (!options.on) return;
      const { ctx } = chart, flat = chart.options.indexAxis === "y";
      ctx.save();
      ctx.font = `600 13px ${Chart.defaults.font.family}`;
      ctx.fillStyle = INK;
      chart.data.datasets.forEach((set, d) => chart.getDatasetMeta(d).data.forEach((bar, i) => {
        if (set.data[i] === null || set.data[i] === undefined) return;
        ctx.textAlign = flat ? "left" : "center";
        ctx.textBaseline = flat ? "middle" : "bottom";
        ctx.fillText(show(set.data[i]), bar.x + (flat ? 6 : 0), bar.y - (flat ? 0 : 4));
      }));
      ctx.restore();
    },
  };

  /**
   * spec: {labels, series: [{label, values, color}], flat, stacked, line, max, height, onPick, head}
   * view: "chart" or "table"
   */
  function draw(box, spec, view = "chart") {
    box.chart?.destroy();
    box.chart = null;
    if (view === "table") return box.replaceChildren(table(spec));
    const count = spec.labels.length;
    const height = spec.height || (spec.flat ? Math.max(130, 56 + count * (spec.stacked ? 40 : 14 + 22 * spec.series.length)) : 290);
    const canvas = el("canvas", { role: "img", "aria-label": spec.name || "Chart. The table view has the same figures." });
    box.replaceChildren(el("div", { class: "chart", style: `height:${height}px` }, canvas));
    const whole = spec.series.every((s) => s.values.every((v) => v === null || v === undefined || Number.isInteger(v)));
    const amount = { beginAtZero: true, max: spec.max, grace: spec.stacked || spec.max ? 0 : "8%", grid: { color: GRID }, border: { display: false }, ticks: { precision: whole ? 0 : undefined, maxTicksLimit: 7 }, stacked: spec.stacked };
    const named = { grid: { display: false }, border: { color: SOFT }, stacked: spec.stacked, ticks: { color: INK, autoSkip: !spec.flat, maxRotation: 0, callback(v) { const text = String(this.getLabelForValue(v)); return spec.flat ? lines(text) : shorten(text, 16); } } };
    box.chart = new Chart(canvas, {
      type: spec.line ? "line" : "bar", plugins: [values],
      data: { labels: spec.labels, datasets: spec.series.map((s, i) => {
        const color = s.color || SERIES[i % SERIES.length];
        return spec.line
          ? { label: s.label, data: s.values, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: count > 25 ? 0 : 4, pointHoverRadius: 6, stepped: spec.stepped, clip: 8 }
          : { label: s.label, data: s.values, backgroundColor: color, maxBarThickness: 26, borderRadius: spec.stacked ? 0 : 4, borderSkipped: "start", borderWidth: spec.stacked ? { right: 2 } : 0, borderColor: "#fff", categoryPercentage: .74, barPercentage: .9 };
      }) },
      options: {
        indexAxis: spec.flat ? "y" : "x",
        interaction: { mode: spec.line || spec.series.length > 1 ? "index" : "nearest", axis: spec.flat ? "y" : "x", intersect: false },
        layout: { padding: { right: spec.flat ? 34 : 6, top: spec.flat ? 0 : 16 } },
        scales: spec.flat ? { x: amount, y: named } : { y: amount, x: named },
        onClick: spec.onPick ? (event, hits) => { if (hits.length) spec.onPick(hits[0].index); } : undefined,
        onHover: spec.onPick ? (event, hits) => { event.native.target.style.cursor = hits.length ? "pointer" : ""; } : undefined,
        plugins: { legend: { display: spec.series.length > 1, position: "bottom", align: "start" }, values: { on: !spec.stacked && !spec.line && (spec.flat || count * spec.series.length <= 14) },
          tooltip: { callbacks: { title: (items) => spec.labels[items[0].dataIndex], label: (item) => ` ${item.dataset.label}: ${show(item.raw)}` } } },
      },
    });
  }

  function table(spec) {
    return el("div", { class: "table-responsive", style: "max-height:480px" }, el("table", { class: "table" },
      el("thead", {}, el("tr", {}, el("th", { scope: "col", text: spec.head || "" }), spec.series.map((s) => el("th", { scope: "col", class: "text-end", text: s.label })))),
      el("tbody", {}, spec.labels.map((label, i) => el("tr", {}, el("td", {}, spec.links?.[i] ? el("a", { href: spec.links[i], text: label }) : label), spec.series.map((s) => el("td", { class: "text-end num", text: show(s.values[i]) || "None" })))))));
  }

  /** Connect a Chart / Table pair of buttons. Returns the present view. */
  const views = {};
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-view][data-for]");
    if (!button) return;
    button.parentElement.querySelectorAll(".btn").forEach((b) => b.classList.toggle("active", b === button));
    views[button.dataset.for] = button.dataset.view;
    document.dispatchEvent(new CustomEvent("viewchange", { detail: button.dataset.for }));
  });
  window.Charts = { draw, show, SERIES, view: (name) => views[name] || "chart" };
})();
