// The One run screen ("the climb"): renders /api/runs/<experiment>/<run id> and re-reads it while
// the run is live. The view's shape is documented in hive/console/climb.py.
"use strict";

const LIVE = new Set(["running", "stalled"]);
const [, experiment, runId] = location.pathname.split("/").filter(Boolean).map(decodeURIComponent);
const expanded = new Set(); // proposal rows the reader opened, kept across re-renders
let lastBody = "";
let timer = null;
let current = null;

function apiUrl() {
  const chosen = new URLSearchParams(location.search).get("null");
  const base = `/api/runs/${encodeURIComponent(experiment)}/${encodeURIComponent(runId)}`;
  return chosen ? `${base}?null=${encodeURIComponent(chosen)}` : base;
}

async function refresh() {
  clearTimeout(timer);
  const main = document.getElementById("main");
  let view;
  try {
    view = await getJSON(apiUrl());
  } catch (error) {
    const alert = h("div", { class: "error-box", role: "alert" }, `Could not read this run: ${error.message}`);
    if (current) main.prepend(alert);
    else main.replaceChildren(alert, h("p", {}, h("a", { href: "/" }, "Back to the runs")));
    timer = setTimeout(refresh, 10000);
    return;
  }
  const body = JSON.stringify(view);
  if (body !== lastBody) {
    lastBody = body;
    current = view;
    document.title = `${view.experiment} ${view.run_id} · HIVE run console`;
    main.replaceChildren(...render(view));
  }
  if (LIVE.has(view.state.kind)) timer = setTimeout(refresh, view.poll_interval_s * 1000);
}

function render(v) {
  return [
    header(v),
    v.state.error ? h("div", { class: "error-box", role: "alert" }, h("strong", {}, "The run failed: "), h("span", { class: "m" }, v.state.error)) : null,
    settingsStrip(v),
    h("div", { class: "row" },
      chartPanel(v),
      h("div", { class: "side" }, budgetPanel(v), evaluationPanel(v), noisePanel(v))),
    proposalsPanel(v),
  ].filter(Boolean); // replaceChildren would write a null as the text "null"
}

// --- header and settings -------------------------------------------------------------------------

function header(v) {
  const arm = v.arm === "null" ? "Null control" : "Overseer arm";
  const timing = v.ended_at
    ? `Started ${fmtWhen(v.started_at)}, ran ${fmtDuration((new Date(v.ended_at) - new Date(v.started_at)) / 1000)}`
    : `Started ${fmtWhen(v.started_at)}, ${fmtAgo(v.started_at)}`;
  return h("header", { class: "head" },
    h("div", { class: "head-left" },
      h("div", { class: "crumbs" }, h("a", { href: "/" }, "Runs"), h("span", { class: "muted" }, ` / ${v.settings.suite} / ${arm}`)),
      h("h1", {}, v.experiment),
      h("div", { class: "facts", role: "status" },
        stateBadge(v.state),
        h("span", {}, "Run ", h("span", { class: "m" }, v.run_id)),
        h("span", {}, timing))),
    h("div", { class: "small muted" }, "Files in ", h("span", { class: "m", title: `${v.experience_dir}/${v.run_dir}`, style: { color: "var(--ink)" } }, `${shortPath(v.experience_dir)}/${v.run_dir}`)));
}

function shortPath(path) {
  return path.split("/").filter(Boolean).slice(-1)[0] || path;
}

function settingsStrip(v) {
  const st = v.settings;
  const agentSettings = Object.entries(st.agent_settings || {}).map(([k, value]) => `${k} ${value}`).join(", ");
  const overseerModel = st.overseer_settings && st.overseer_settings.model ? `, ${st.overseer_settings.model}` : "";
  const scopes = st.scopes.length ? `; scopes ${st.scopes.join(", ")}` : "";
  const execution = st.execution || {};
  const where = execution.backend === "docker"
    ? (execution.isolated ? "Docker, network limited to the gateway" : "Docker")
    : `${execution.backend || "unknown"}, not isolated`;
  const split = st.search_tasks === null ? `${st.trials_per_task} trials per task` : `${st.search_tasks} tasks, ${st.trials_per_task} trials each`;
  const item = (term, ...value) => h("div", {}, h("dt", {}, term), h("dd", {}, ...value));
  return h("dl", { class: "settings" },
    item("Model under test, frozen", h("span", { class: "m" }, st.model || "unknown")),
    item("Agent", st.agent || "unknown", agentSettings ? h("span", { class: "muted small" }, ` (${agentSettings})`) : null),
    item("Search split", h("span", { class: "n" }, split)),
    item("Promotion margin", h("span", { class: "n" }, st.promotion_margin === null ? "none" : String(st.promotion_margin))),
    item("Overseer", `${st.overseer}${overseerModel}${scopes}`),
    item("Trials run in", where),
    item("Code", h("span", { class: "m" }, (st.git_commit || "unknown").slice(0, 7)), st.git_dirty ? ", uncommitted changes" : ""));
}

// --- the climb chart -------------------------------------------------------------------------------

const CHART = { width: 860, height: 340, left: 60, right: 720, top: 24, bottom: 296 };

function liveChild(v) {
  if (!v.live || !v.live.generation) return null;
  if (v.live.phase === "deciding" && v.live.score !== null && v.live.score !== undefined) {
    return { generation: v.live.generation, score: v.live.score, partial: false };
  }
  if (v.live.phase === "evaluating" && v.evaluation && v.evaluation.live && v.evaluation.mean_so_far !== null) {
    return { generation: v.live.generation, score: v.evaluation.mean_so_far, partial: true };
  }
  return null;
}

function niceDomain(values) {
  let lo = Math.min(...values);
  let hi = Math.max(...values);
  if (hi - lo < 0.06) {
    const mid = (hi + lo) / 2;
    lo = mid - 0.05;
    hi = mid + 0.05;
  }
  const span = hi - lo;
  const step = [0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25].find((candidate) => span / candidate <= 6) || 0.25;
  lo = Math.max(0, Math.floor((lo - span * 0.06) / step + 1e-9) * step);
  hi = Math.min(1, Math.ceil((hi + span * 0.06) / step - 1e-9) * step);
  if (hi <= lo) hi = lo + step;
  return { lo, hi, step };
}

function chartPanel(v) {
  return h("section", { class: "panel big chart-panel", "aria-labelledby": "climb" },
    h("div", { class: "panel-head" },
      h("h2", { id: "climb" }, "Search score by generation"),
      nullPicker(v)),
    h("div", { class: "lede" },
      "The incumbent moves only when a child clears the bar: the incumbent's score plus the margin. ",
      v.arm === "null"
        ? "This is a null control: it re-scores the same harness each generation, so its spread is what chance alone does."
        : "The null control re-scores the same harness each generation, so its spread is what chance alone does."),
    h("div", { class: "legend" },
      legendItem("key-line", v.arm === "null" ? "Incumbent" : "Overseer incumbent"),
      v.null.chosen ? legendItem("key-dash", "Null control, re-measured") : null,
      legendItem("key-dot", "Promoted child"),
      legendItem("key-ring", "Rejected child"),
      legendItem("key-tick", "Not scored"),
      legendItem("key-band", "Bar to clear")),
    v.seed.score === null
      ? h("p", { class: "muted" }, "The chart starts once the seed has been scored.")
      : h("div", { class: "scroll" }, climbChart(v)), // keeps its labels legible on a phone
    v.null.note ? h("p", { class: "note" }, v.null.note) : null);
}

function legendItem(keyClass, text) {
  return h("span", { class: "item" }, h("span", { class: keyClass, "aria-hidden": "true" }), text);
}

function nullPicker(v) {
  const pairing = v.null;
  if (pairing.role === "null") {
    if (!pairing.candidates.length) return null;
    return h("div", { class: "picker" }, "Its overseer arm: ",
      ...pairing.candidates.map((c, i) => [i ? ", " : "", h("a", { href: `/runs/${encodeURIComponent(c.experiment)}/${encodeURIComponent(c.run_id)}` }, c.run_id)]));
  }
  if (!pairing.candidates.length) return null;
  const select = h("select", {
    id: "null-run",
    onchange: (event) => {
      const params = new URLSearchParams(location.search);
      params.set("null", event.target.value);
      history.replaceState(null, "", `${location.pathname}?${params}`);
      lastBody = "";
      refresh();
    },
  }, ...pairing.candidates.map((c) => {
    const option = h("option", { value: c.run_id }, `${c.run_id}, started ${fmtWhen(c.started_at)}${LIVE.has(c.state.kind) ? " (running)" : ""}`);
    if (pairing.chosen && pairing.chosen.run_id === c.run_id) option.selected = true;
    return option;
  }));
  return h("div", { class: "picker" }, h("label", { for: "null-run" }, "Null control"), select);
}

function climbChart(v) {
  const { width, height, left, right, top, bottom } = CHART;
  const generations = Math.max(v.settings.generations || 0, 1);
  const margin = v.settings.promotion_margin || 0;
  const steps = v.incumbent;
  const decided = steps.length ? steps[steps.length - 1].generation : 0;
  const child = liveChild(v);
  const liveGeneration = v.live && v.live.generation ? v.live.generation : null;
  const scored = v.proposals.filter((p) => p.score !== null && p.decision.kind !== "not_scored");
  const nullArm = v.null.chosen;
  const nullPoints = nullArm ? [{ generation: 0, score: nullArm.seed_score, promoted: false }, ...nullArm.points]
    .filter((p) => p.score !== null && p.generation <= generations) : [];

  const values = [v.seed.score, ...steps.map((st) => st.score), ...scored.map((p) => p.score), ...nullPoints.map((p) => p.score)];
  const lastIncumbent = steps.length ? steps[steps.length - 1].score : v.seed.score;
  const barsShown = decided + (liveGeneration ? 1 : 0);
  if (barsShown) values.push(...steps.slice(0, barsShown).map((st) => st.score + margin), lastIncumbent + margin);
  if (child) values.push(child.score);
  const { lo, hi, step } = niceDomain(values);
  const x = (g) => left + 10 + g * ((right - left - 20) / generations);
  const y = (value) => bottom - ((value - lo) / (hi - lo)) * (bottom - top);
  const digits = step < 0.05 && Math.round(step * 1000) % 10 !== 0 ? 3 : 2;

  const grid = [];
  for (let tick = lo; tick <= hi + 1e-9; tick += step) {
    grid.push(s("path", { d: `M${left} ${y(tick)}H${right}`, stroke: "#e6eaeb", "stroke-width": 1 }));
    grid.push(s("text", { x: left - 10, y: y(tick) + 4, "text-anchor": "end" }, tick.toFixed(digits)));
  }
  const labelEvery = Math.ceil((generations + 1) / 11);
  for (let g = 0; g <= generations; g += 1) {
    if (g % labelEvery !== 0 && g !== liveGeneration) continue;
    const text = g === 0 ? "Seed" : `Gen ${g}${g === liveGeneration && LIVE.has(v.state.kind) ? ", running" : ""}`;
    grid.push(s("text", { x: x(g), y: bottom + 24, "text-anchor": "middle" }, text));
  }

  // The bar each generation had to clear: from the incumbent's score up to score + margin.
  const bands = [];
  const banded = Math.min(decided + (liveGeneration ? 1 : 0), generations);
  for (let g = 1; g <= banded; g += 1) {
    const before = steps[Math.min(g - 1, steps.length - 1)].score;
    bands.push(s("rect", { x: x(g - 1), y: y(before + margin), width: x(g) - x(g - 1), height: y(before) - y(before + margin), fill: "#d8e5f8" },
      s("title", {}, `Generation ${g}: bar ${fmtScore(before + margin)} (incumbent ${fmtScore(before)} + margin ${margin})`)));
  }

  const nullMarks = [];
  if (nullPoints.length) {
    nullMarks.push(s("path", { d: nullPoints.map((p, i) => `${i ? "L" : "M"}${x(p.generation)} ${y(p.score)}`).join(""), fill: "none", stroke: "#c2571a", "stroke-width": 2, "stroke-dasharray": "5 4" }));
    for (const p of nullPoints.slice(1)) {
      nullMarks.push(s("circle", { cx: x(p.generation), cy: y(p.score), r: 4.5, fill: p.promoted ? "#c2571a" : "#fff", stroke: "#c2571a", "stroke-width": 2 },
        s("title", {}, `Null control, generation ${p.generation}: ${fmtScore(p.score)}, ${p.promoted ? "promoted by chance" : "not promoted"}`)));
    }
  }

  let path = `M${x(0)} ${y(steps[0].score)}`;
  for (const st of steps.slice(1)) path += `H${x(st.generation)}V${y(st.score)}`;
  if (liveGeneration && liveGeneration <= generations) path += `H${x(liveGeneration)}`;
  const incumbentLine = s("path", { d: path, fill: "none", stroke: "#2a6bd4", "stroke-width": 3, "stroke-linejoin": "round" });

  const dots = [];
  const byGeneration = new Map();
  for (const p of v.proposals) {
    if (!byGeneration.has(p.generation)) byGeneration.set(p.generation, []);
    byGeneration.get(p.generation).push(p);
  }
  for (const [g, group] of byGeneration) {
    group.forEach((p, index) => {
      const cx = x(g) + (index - (group.length - 1) / 2) * 12;
      const scope = p.scope ? ` (${p.scope})` : "";
      if (p.decision.kind === "not_scored" || p.score === null) {
        dots.push(s("rect", { x: cx - 4, y: bottom - 4, width: 8, height: 8, fill: "#9fb0bc", transform: `rotate(45 ${cx} ${bottom})` },
          s("title", {}, `Generation ${g}${scope}: ${p.decision.label}`)));
        return;
      }
      const promoted = p.decision.kind === "promoted";
      dots.push(s("circle", { cx, cy: y(p.score), r: promoted ? 7 : 6, fill: promoted ? "#2a6bd4" : "#fff", stroke: promoted ? "#fff" : "#2a6bd4", "stroke-width": promoted ? 2 : 2.5 },
        s("title", {}, `Generation ${g}${scope}: child ${fmtScore(p.score)}, ${p.decision.label.toLowerCase()}. Bar was ${fmtScore(p.bar)}.`)));
      if (promoted) dots.push(s("text", { x: cx - 12, y: y(p.score) - 8, "text-anchor": "end", class: "strong" }, fmtScore(p.score, 2)));
    });
  }
  dots.push(s("circle", { cx: x(0), cy: y(v.seed.score), r: 6, fill: "#14212b", stroke: "#fff", "stroke-width": 2 }, s("title", {}, `Seed: ${fmtScore(v.seed.score)}`)));
  dots.push(s("text", { x: x(0), y: y(v.seed.score) + 22, "text-anchor": "middle", class: "strong" }, fmtScore(v.seed.score, 2)));
  if (child && child.generation <= generations) {
    const done = v.evaluation ? `, ${v.evaluation.done} of ${v.evaluation.expected} trials` : "";
    dots.push(s("circle", { cx: x(child.generation), cy: y(child.score), r: 6, fill: "#fff", stroke: "#2a6bd4", "stroke-width": 2, "stroke-dasharray": "3 3" },
      s("title", {}, `Generation ${child.generation}: ${fmtScore(child.score)}${child.partial ? " so far" + done : ", not yet decided"}`)));
  }

  // End labels, nudged apart so they never overlap.
  const labels = [{ y: y(lastIncumbent), text: `Incumbent ${fmtScore(lastIncumbent, 2)}`, strong: false }];
  if (LIVE.has(v.state.kind) && liveGeneration) labels.push({ y: y(lastIncumbent + margin), text: `Bar to clear ${fmtScore(lastIncumbent + margin, 2)}` });
  if (child) labels.push({ y: y(child.score), text: `${fmtScore(child.score, 2)}${child.partial ? " so far" : ""}`, strong: true });
  if (nullPoints.length > 1) labels.push({ y: y(nullPoints[nullPoints.length - 1].score), text: `Null control ${fmtScore(nullPoints[nullPoints.length - 1].score, 2)}` });
  labels.sort((a, b) => a.y - b.y);
  for (let i = 1; i < labels.length; i += 1) labels[i].y = Math.max(labels[i].y, labels[i - 1].y + 16);
  const endLabels = labels.map((label) => s("text", { x: right + 12, y: label.y + 4, class: label.strong ? "strong" : null }, label.text));

  const promotions = v.proposals.filter((p) => p.promoted).length;
  const nullRange = nullPoints.length > 1
    ? ` The null control re-measured between ${fmtScore(Math.min(...nullPoints.slice(1).map((p) => p.score)), 2)} and ${fmtScore(Math.max(...nullPoints.slice(1).map((p) => p.score)), 2)}.`
    : "";
  const summary = `Step chart. Seed ${fmtScore(v.seed.score, 2)}. After ${decided} of ${generations} generations and ${promotions} promotion${promotions === 1 ? "" : "s"}, the incumbent scores ${fmtScore(lastIncumbent, 2)}.${nullRange} The proposals table below lists every child.`;
  return s("svg", { class: "chart", viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": summary },
    s("g", {}, grid), s("g", {}, bands), s("g", {}, nullMarks), incumbentLine, s("g", {}, dots), s("g", {}, endLabels));
}

// --- the side column -------------------------------------------------------------------------------

function budgetPanel(v) {
  const b = v.budget;
  const cap = b.cap_usd || 0;
  const pct = (value) => (cap > 0 ? `${Math.min(100, (value / cap) * 100).toFixed(1)}%` : "0%");
  const overseerNote = b.overseer_kind === "null"
    ? "The null overseer spends nothing."
    : b.overseer_kind === "claude_code"
      ? "Overseer spend is Claude Code's own estimate, since it runs on the subscription login."
      : "Overseer spend is what the overseer reported.";
  const evalNote = b.gateway ? "Evaluation spend comes from the gateway ledger." : "No model gateway: these trials called no paid model.";
  const line = (color, label, value) => h("div", { class: "kv" },
    h("span", { style: { display: "inline-flex", gap: "6px", alignItems: "center" } }, h("span", { class: "swatch", "aria-hidden": "true", style: { background: color } }), label),
    h("span", {}, fmtUsd(value)));
  return h("section", { class: "panel", "aria-labelledby": "budget" },
    h("h2", { id: "budget" }, "Budget"),
    h("div", { class: "n" }, h("strong", { style: { fontSize: "24px" } }, fmtUsd(b.spent_usd)), h("span", { class: "muted" }, ` of ${fmtUsd(cap)}`),
      LIVE.has(v.state.kind) ? h("span", { class: "muted small" }, " so far") : null),
    h("div", { class: "meter", role: "img", "aria-label": `Overseer ${fmtUsd(b.overseer_usd)}, evaluation ${fmtUsd(b.evaluation_usd)}, of a ${fmtUsd(cap)} cap` },
      h("span", { style: { width: pct(b.overseer_usd), background: "#14212b" } }),
      h("span", { style: { width: pct(b.evaluation_usd), background: "#7b8a94" } })),
    h("div", { class: "n small", style: { display: "flex", flexDirection: "column", gap: "4px" } },
      line("#14212b", `Overseer, ${b.n_proposals} proposal${b.n_proposals === 1 ? "" : "s"}`, b.overseer_usd),
      line("#7b8a94", `Evaluation, ${b.n_trials} trial${b.n_trials === 1 ? "" : "s"}`, b.evaluation_usd)),
    h("div", { class: "note" }, `${overseerNote} ${evalNote}`));
}

function rewardClass(cell) {
  if (cell.state === "waiting") return "cell waiting";
  if (cell.state === "errored") return "cell errored";
  const r = cell.reward || 0;
  if (r >= 1 - 1e-9) return "cell r4";
  if (r <= 0) return "cell r0";
  return r < 0.35 ? "cell r1" : r < 0.65 ? "cell r2" : "cell r3";
}

function cellLabel(cell) {
  const where = `${cell.task_id}, trial ${cell.trial}`;
  if (cell.state === "waiting") return `${where}: waiting`;
  if (cell.state === "errored") return `${where}: errored (${cell.error_class || "error"})${cell.detail ? ": " + cell.detail : ""}`;
  return `${where}: reward ${fmtScore(cell.reward, 2)}${cell.detail ? ", " + cell.detail : ""}`;
}

function evaluationPanel(v) {
  const e = v.evaluation;
  const title = e && e.live ? "This evaluation" : "Latest evaluation";
  if (!e) {
    return h("section", { class: "panel", "aria-labelledby": "now" }, h("h2", { id: "now" }, title), h("p", { class: "muted" }, "No trials yet."));
  }
  const c = e.counts;
  const errored = e.cells.filter((cell) => cell.state === "errored");
  const grid = h("div", { class: "grid", role: "img", "aria-label": `${e.task_ids.length} tasks, ${e.trials_per_task} trials each, shaded by reward. ${c.full} full marks, ${c.partial} partial, ${c.zero} zero, ${c.errored} errored, ${c.waiting} waiting.` },
    e.cells.map((cell) => h("span", { class: rewardClass(cell), title: cellLabel(cell) })));
  grid.style.gridTemplateRows = `repeat(${e.trials_per_task}, 10px)`;
  return h("section", { class: "panel", "aria-labelledby": "now" },
    h("h2", { id: "now" }, title),
    h("div", { class: "n muted" }, `${e.title}, `, h("strong", { style: { color: "var(--ink)" } }, `${e.done} of ${e.expected}`), " trials done"),
    grid,
    h("div", { class: "legend" },
      h("span", { class: "item" }, h("span", { class: "ramp", "aria-hidden": "true" }, ["r0", "r1", "r2", "r3", "r4"].map((r) => h("span", { class: `cell ${r}` }))), "Reward 0 to 1"),
      h("span", { class: "item" }, h("span", { class: "cell errored", "aria-hidden": "true", style: { width: "10px", height: "10px", minHeight: "0" } }), "Errored"),
      h("span", { class: "item" }, h("span", { class: "cell waiting", "aria-hidden": "true", style: { width: "10px", height: "10px", minHeight: "0" } }), "Waiting")),
    h("div", { class: "n small" },
      e.mean_so_far === null ? "Nothing scored yet." : [`Mean reward ${e.live ? "so far " : ""}`, h("strong", {}, fmtScore(e.mean_so_far, 2)), "."],
      ` ${c.full} full marks, ${c.partial} partial, ${c.zero} zero, ${c.errored} errored.`),
    errored.length
      ? h("div", { class: "note" }, `Errored trials count as 0 for selection and are reported apart from failures. `,
          errored.slice(0, 3).map((cell, i) => [i ? "; " : "", h("span", { class: "m" }, cell.task_id), ` trial ${cell.trial}: ${cell.error_class || "error"}`]),
          errored.length > 3 ? `; and ${errored.length - 3} more.` : ".")
      : null);
}

function checkIcon(ok) {
  const path = ok ? "M2.5 7.5l3 3 6-7" : "M3 3l8 8M11 3l-8 8";
  return s("svg", { width: 14, height: 14, viewBox: "0 0 14 14", "aria-hidden": "true" }, s("path", { d: path, fill: "none", stroke: "currentColor", "stroke-width": 2 }));
}

function noisePanel(v) {
  const n = v.noise;
  const section = (...children) => h("section", { class: "panel", "aria-labelledby": "noise" }, h("h2", { id: "noise" }, "Noise floor"), ...children);
  if (!n.found) {
    const config = v.settings.config_path || "experiments/<name>.toml";
    return section(
      h("p", { class: "verdict bad" }, checkIcon(false), h("span", {}, `No matching noise record in ${n.looked_in}, so the margin of ${v.settings.promotion_margin} is unmeasured.`)),
      h("div", { class: "note" }, "Measure it with ", h("code", { class: "m" }, `hive noise ${config} --runs 5`), "."));
  }
  const kv = (label, value) => h("div", { class: "kv" }, h("span", { class: "muted" }, label), h("span", {}, value));
  const verdict = n.covered === null
    ? null
    : n.covered
      ? h("div", { class: "verdict ok" }, checkIcon(true), h("span", {}, `The margin of ${n.margin} covers it. Measured ${fmtWhen(n.measured_at)}.`))
      : h("div", { class: "verdict bad" }, checkIcon(false), h("span", {}, `The margin of ${n.margin} is below the suggested ${fmtScore(n.suggested_margin)}: a promotion by less than that can't be told from noise.`));
  return section(
    h("div", { class: "n", style: { display: "flex", flexDirection: "column", gap: "4px", fontSize: "14px" } },
      kv(`Seed scored ${n.runs} times`, `sd ${fmtScore(n.sd)}`),
      kv("Smallest detectable gain", fmtScore(n.mde)),
      kv("Suggested margin", fmtScore(n.suggested_margin)),
      kv("Tasks that flip between runs", `${n.n_flipping_tasks} of ${n.n_tasks}`)),
    verdict,
    n.notes.map((note) => h("div", { class: "note" }, note)),
    h("div", { class: "note" }, "Record: ", h("span", { class: "m" }, n.path)));
}

// --- the proposals table ---------------------------------------------------------------------------

function proposalsPanel(v) {
  const scoped = v.settings.scopes.length > 0;
  const columns = ["Gen", ...(scoped ? ["Scope"] : []), "Child", "What the overseer changed", "Score", "Bar", "Decision", "Evidence cited", "Overseer", "Evaluation", ""];
  const rows = [];
  const live = liveRow(v, scoped);
  if (live) rows.push(live);
  for (const p of [...v.proposals].reverse()) rows.push(...proposalRows(v, p, scoped, columns.length));
  rows.push(seedRow(v, scoped));
  return h("section", { class: "panel table-panel", "aria-labelledby": "ledger" },
    h("div", { class: "panel-head" },
      h("h2", { id: "ledger" }, "Proposals"),
      h("span", { class: "small muted" }, "One row per proposal, newest first. Open one for its rationale, the selection reason and its files.")),
    h("div", { class: "scroll" },
      h("table", {},
        h("thead", {}, h("tr", {}, columns.map((c) => h("th", { scope: "col" }, c)))),
        h("tbody", { class: "n" }, rows))));
}

const PHASE_WORDS = { starting: "Starting", proposing: "Proposing", proposed: "Checking the proposal", evaluating: "Evaluating", deciding: "Deciding" };

function liveRow(v, scoped) {
  if (!v.live || !v.live.generation || !LIVE.has(v.state.kind)) return null;
  const lastIncumbent = v.incumbent.length ? v.incumbent[v.incumbent.length - 1].score : null;
  const child = liveChild(v);
  const what = v.live.proposals.map((p) => p.summary).filter(Boolean).join(" / ") || (v.live.phase === "proposing" ? "The overseer is still working" : "");
  const overseer = v.live.proposals.reduce((sum, p) => sum + p.cost_usd, 0);
  return h("tr", {},
    h("td", {}, String(v.live.generation)),
    scoped ? h("td", {}, v.live.proposals.map((p) => p.scope).filter(Boolean).join(", ")) : null,
    h("td", { class: "muted" }, "pending"),
    h("td", { class: "what" }, what),
    h("td", {}, child ? `${fmtScore(child.score)}${child.partial ? " so far" : ""}` : ""),
    h("td", {}, lastIncumbent === null ? "" : fmtScore(lastIncumbent + (v.settings.promotion_margin || 0))),
    h("td", {}, h("span", { class: "decision live" }, PHASE_WORDS[v.live.phase] || v.live.phase)),
    h("td", {}, ""),
    h("td", {}, v.live.proposals.length ? fmtUsd(overseer) : ""),
    h("td", {}, v.evaluation && v.evaluation.live ? `${v.evaluation.done} of ${v.evaluation.expected} trials` : ""),
    h("td", {}, ""));
}

function proposalRows(v, p, scoped, span) {
  const key = `${p.generation}/${p.scope || ""}`;
  const open = expanded.has(key);
  const detailId = `detail-${p.generation}-${p.scope || "none"}`;
  const button = h("button", {
    class: "toggle", type: "button", "aria-expanded": open ? "true" : "false", "aria-controls": detailId,
    onclick: () => {
      if (expanded.has(key)) expanded.delete(key);
      else expanded.add(key);
      lastBody = "";
      document.getElementById("main").replaceChildren(...render(current));
    },
  }, open ? "Hide" : "Details");
  const row = h("tr", {},
    h("td", {}, String(p.generation)),
    scoped ? h("td", {}, p.scope || "") : null,
    h("td", { class: "m", title: p.child_id || "" }, p.child_id ? shortId(p.child_id) : "none"),
    h("td", { class: "what" }, p.summary || h("span", { class: "muted" }, p.error ? `Error: ${p.error}` : "no rationale")),
    h("td", {}, p.score === null ? h("span", { class: "muted" }, "not scored") : p.promoted ? h("strong", {}, fmtScore(p.score)) : fmtScore(p.score)),
    h("td", {}, fmtScore(p.bar)),
    h("td", { title: p.reason }, h("span", { class: `decision ${p.decision.kind}` }, h("span", { class: "mark", "aria-hidden": "true" }), p.decision.label)),
    h("td", {}, p.citations.length ? `${p.citations.length} cited` : h("span", { class: "muted" }, "none")),
    h("td", {}, fmtUsd(p.overseer_cost_usd)),
    h("td", {}, fmtUsd(p.eval_cost_usd)),
    h("td", {}, button));
  if (!open) return [row];
  const item = (term, ...value) => [h("dt", {}, term), h("dd", {}, ...value)];
  const runPath = (rel) => h("li", {}, h("span", { class: "m" }, `${v.run_dir}/${rel}`));
  const detail = h("tr", { class: "detail", id: detailId },
    h("td", { colspan: span },
      h("dl", { class: "detail-grid" },
        item("Child", h("span", { class: "m" }, p.child_id || "none"), ` (parent ${shortId(p.incumbent_before)}, which scored ${fmtScore(p.incumbent_score_before)})`),
        item("Rationale", p.rationale ? h("pre", { class: "prose" }, p.rationale) : h("span", { class: "muted" }, "none")),
        item("Selection", p.reason || "none"),
        p.error ? item("Error", h("span", { class: "m" }, p.error)) : null,
        item("Citations", p.citations.length ? h("ul", { class: "paths" }, p.citations.map((c) => h("li", { class: "m" }, c))) : "none",
          p.cited_task_ids.length ? h("div", { class: "small muted" }, `Tasks cited: ${p.cited_task_ids.join(", ")}`) : null),
        item("Files", h("ul", { class: "paths" }, runPath(p.record_dir), p.eval_dir ? runPath(p.eval_dir) : null)))));
  return [row, detail];
}

function seedRow(v, scoped) {
  return h("tr", {},
    h("td", {}, "Seed"),
    scoped ? h("td", {}, "") : null,
    h("td", { class: "m", title: v.seed.candidate_id || "" }, shortId(v.seed.candidate_id)),
    h("td", { class: "muted what" }, "The starting harness"),
    h("td", {}, v.seed.score === null ? h("span", { class: "muted" }, "scoring") : fmtScore(v.seed.score)),
    h("td", { class: "muted" }, "none"),
    h("td", { class: "muted" }, "Starting point"),
    h("td", { class: "muted" }, "none"),
    h("td", { class: "muted" }, "none"),
    h("td", {}, ""),
    h("td", {}, ""));
}

refresh();
