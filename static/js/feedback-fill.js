/* Answering a feedback form: choose name or no name, rate, send. Nothing is saved before it is sent. */
(function () {
  "use strict";
  const { el, icon, send, readJson } = Portal;
  const $ = (id) => document.getElementById(id);
  const data = readJson("form-data");
  const { schema, answers } = data;
  const fields = schema.sections.flatMap((s) => s.fields);
  let anonymous = null, touched = false, leaving = false;

  const form = FormFields.draw($("form"), schema, answers, { onChange: () => { touched = true; progress(); }, partB: data.partB, paperNote: data.paperNote });
  $("form").addEventListener("submit", (event) => event.preventDefault());
  window.addEventListener("beforeunload", (event) => { if (touched && !leaving) event.preventDefault(); });

  function progress() {
    // Each row of a rating table counts as one question.
    let all = 0, done = 0;
    fields.forEach((f) => {
      if (f.type === "grid") { all += f.rows.length; done += f.rows.filter((r) => answers[f.id] && answers[f.id][r.id] !== undefined).length; }
      else { all += 1; done += FormFields.answered(f, answers[f.id]) ? 1 : 0; }
    });
    const percent = all ? Math.round((100 * done) / all) : 0;
    $("percent").textContent = `${done} of ${all} answered`;
    $("percent-bar").style.width = `${percent}%`;
    return [done, all];
  }
  progress();

  // ---- with name or without
  const who = $("who") && new bootstrap.Modal($("who"), { backdrop: "static", keyboard: false });
  function choose(value) {
    anonymous = value;
    $("identity").hidden = false;
    $("person").hidden = value;
    document.querySelectorAll("[data-personal]").forEach((node) => { node.hidden = value; });
    $("identity-text").replaceChildren(icon(value ? "user-secret" : "user"), el("strong", { class: "ms-2", text: value ? "You are answering anonymously" : "You are answering with your name" }),
      el("span", { class: "soft ms-2", text: value ? "Your name, roll number and contact are not stored with your answers." : "Your name is shown with your answers." }));
    $("identity-change").hidden = !data.anonymous || data.changing;
  }
  if (who) {
    document.querySelectorAll("[data-who]").forEach((button) => button.addEventListener("click", () => { choose(button.dataset.who === "anonymous"); who.hide(); }));
    $("identity-change").addEventListener("click", () => who.show());
    who.show();
  } else choose(false);

  // ---- sending
  const confirmBox = new bootstrap.Modal($("send"));
  const problem = (text) => { $("send-problem").hidden = !text; $("send-problem").lastElementChild.textContent = text || ""; };
  function missing() {
    const found = {};
    fields.forEach((f) => { if (f.required && !FormFields.answered(f, answers[f.id])) found[f.id] = f.type === "grid" ? "Rate every row. The ones left are marked." : "This question must be answered."; });
    return found;
  }
  function point(errors) {
    const first = form.showErrors(errors);
    (first?.querySelector(".missing") || first)?.scrollIntoView({ block: "center" });
    const count = Object.keys(errors).length;
    $("left").textContent = `${count} ${count === 1 ? "question needs" : "questions need"} an answer before you can submit.`;
  }
  $("review").addEventListener("click", () => {
    const gaps = missing();
    if (Object.keys(gaps).length) return point(gaps);
    $("left").textContent = "";
    const [done, all] = progress();
    $("send-text").textContent = `${done === all ? "Everything is answered." : `${done} of ${all} are answered. The rest are optional.`} ${anonymous ? "Your feedback goes without your name, and you cannot change it later." : "Your feedback goes with your name. You can change it until the last date."}`;
    problem("");
    confirmBox.show();
  });
  $("send-now").addEventListener("click", async () => {
    const button = $("send-now");
    button.disabled = true;
    const { ok, data: reply } = await send(data.submitUrl, { answers, anonymous: Boolean(anonymous) });
    button.disabled = false;
    if (!ok) {
      if (reply.errors) { confirmBox.hide(); point(reply.errors); } else problem(reply.error);
      return;
    }
    leaving = true;
    if (reply.next) { location.href = reply.next; return; }
    // An anonymous answer: the code is shown here once and is not kept anywhere.
    confirmBox.hide();
    $("receipt-code").textContent = reply.receipt;
    $("page").hidden = true;
    $("done").hidden = false;
    window.scrollTo(0, 0);
    $("done").focus();
  });
})();
