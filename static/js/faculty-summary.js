/* Average of each faculty member, best first. */
(function () {
  "use strict";
  const rows = Portal.readJson("summary-data");
  Charts.draw(document.getElementById("summary-chart"), { name: "Average of each faculty member", labels: rows.map((r) => r.label), flat: true, max: 5, series: [{ label: "Average out of 5", values: rows.map((r) => r.average) }] });
})();
