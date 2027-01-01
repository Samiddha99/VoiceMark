/* Adding and removing courses in the settings of a teaching feedback form. */
(function () {
  "use strict";
  const list = document.getElementById("course-rows");
  if (!list) return;
  const total = document.querySelector('[name="courses-TOTAL_FORMS"]');
  const template = document.getElementById("course-template").innerHTML;
  function add(focus) {
    const holder = document.createElement("div");
    holder.innerHTML = template.replaceAll("__prefix__", total.value);
    total.value = Number(total.value) + 1;
    const row = holder.firstElementChild;
    list.append(row);
    if (focus) row.querySelector("input").focus();
  }
  document.getElementById("add-course").addEventListener("click", () => add(true));
  list.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove-course]");
    if (!button) return;
    const row = button.closest(".course-row");
    row.querySelector('[name$="-DELETE"]').checked = true;
    row.hidden = true;
  });
  if (!list.children.length) add(false);
})();
