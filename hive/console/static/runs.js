// The run list at `/`: a plain picker into the climb. Re-reads while any run is live.
"use strict";

const LIVE = new Set(["running", "stalled"]);
let lastBody = "";

async function refresh() {
  const main = document.getElementById("main");
  let data;
  try {
    data = await getJSON("/api/runs");
  } catch (error) {
    main.replaceChildren(h("div", { class: "error-box", role: "alert" }, `Could not read the runs: ${error.message}`));
    setTimeout(refresh, 10000);
    return;
  }
  const body = JSON.stringify(data.runs);
  if (body !== lastBody) {
    lastBody = body;
    main.replaceChildren(...render(data.runs));
  }
  if (data.runs.some((run) => LIVE.has(run.state.kind))) setTimeout(refresh, data.poll_interval_s * 1000);
}

function render(runs) {
  const heading = h("header", { class: "head" },
    h("div", { class: "head-left" },
      h("h1", {}, "Runs"),
      h("div", { class: "facts" }, `${runs.length} run${runs.length === 1 ? "" : "s"} in the experience directory, newest first`)));
  if (!runs.length) {
    return [heading, h("div", { class: "panel" }, h("p", {}, "No runs yet. Start one with ", h("code", { class: "m" }, "hive run experiments/<name>.toml"), "."))];
  }
  const rows = runs.map((run) =>
    h("tr", {},
      h("td", {}, h("a", { href: `/runs/${encodeURIComponent(run.experiment)}/${encodeURIComponent(run.run_id)}` }, run.experiment)),
      h("td", { class: "m" }, run.run_id),
      h("td", {}, run.overseer === "null" ? "Null control" : `Overseer: ${run.overseer}`),
      h("td", {}, run.suite),
      h("td", { class: "m small" }, run.model),
      h("td", {}, stateBadge(run.state)),
      h("td", { class: "n" }, fmtWhen(run.started_at)),
      h("td", { class: "n" }, `${run.generations_done} of ${run.generations}`),
      h("td", { class: "n" }, `${fmtScore(run.seed_score)} → ${run.final_score === null ? "…" : fmtScore(run.final_score)}`)));
  return [heading,
    h("section", { class: "panel table-panel", "aria-label": "Runs" },
      h("div", { class: "scroll" },
        h("table", { class: "runs-table" },
          h("thead", {}, h("tr", {}, ...["Experiment", "Run", "Arm", "Suite", "Model", "State", "Started", "Generations", "Search score, seed → final"].map((t) => h("th", { scope: "col" }, t)))),
          h("tbody", {}, rows))))];
}

refresh();
