/* Charts of the grievance performance page. The server works out the figures. */
(function () {
  "use strict";
  const { draw, view } = Charts;
  const data = Portal.readJson("performance-data");
  const $ = (id) => document.getElementById(id);
  const column = (rows, key) => rows.map((r) => r[key]);
  function main() {
    draw($("months"), { name: "Grievances received and settled each month", head: "Month", labels: column(data.months, "name"), line: data.months.length > 2,
      series: [{ label: "Received", values: column(data.months, "received"), color: "#c77700" }, { label: "Settled", values: column(data.months, "settled"), color: "#00856a" }] }, view("months"));
    draw($("categories"), { name: "Grievances of each category", head: "Category", labels: column(data.categories, "name"), flat: true, stacked: view("categories") === "chart",
      series: [{ label: "Settled or withdrawn", values: data.categories.map((c) => c.total - c.open), color: "#00856a" }, { label: "Open", values: column(data.categories, "open"), color: "#c77700" }] }, view("categories"));
  }
  const bars = (id, rows, name, head, color) => $(id) && draw($(id), { name, head, labels: column(rows, "name"), flat: true, series: [{ label: "Grievances", values: column(rows, "count"), color }] });
  document.addEventListener("viewchange", main);
  main();
  bars("states", data.status, "Grievances by status", "Status", "#2e86c1");
  bars("ages", data.ages, "How long open grievances have waited", "Waiting", "#c77700");
  bars("ratings", data.ratings, "Satisfaction out of 5", "Rating", "#00856a");
})();
