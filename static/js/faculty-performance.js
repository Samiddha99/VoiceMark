/* Charts on the page of a faculty member. The server works out the figures. */
(function () {
  "use strict";
  const data = Portal.readJson("performance-data");
  const bars = (id, rows, name, head) => {
    const box = document.getElementById(id);
    if (box && rows.length) Charts.draw(box, { name, head, labels: rows.map((r) => r.name), flat: true, max: 5, series: [{ label: "Average out of 5", values: rows.map((r) => r.average) }] });
  };
  bars("by-course", data.courses, "Average of each course", "Course");
  bars("by-section", data.sections, "Average of each section", "Section");
  bars("by-year", data.years, "Average of each academic year", "Year");
})();
