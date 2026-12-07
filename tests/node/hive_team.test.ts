// HIVE's team runtime (hive/agents/pi/team/hive-team.ts), delegation half
// (tasks/pi-team-topologies.md §3 Runtime, step 6). Run by tests/test_team_runtime.py with
// `node --test`; no model, no Pi: each helper is tests/fakes/fake_pi_child.mjs, which plays the
// directive in its task text and records how it was started.
//
// Every test drives the runtime the way Pi does: it calls the extension factory with a host
// (registerTool, on, appendEntry), then calls a registered tool's execute().

import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import process from "node:process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { createTeamRuntime } from "../../hive/agents/pi/team/hive-team.ts";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const RUNTIME = path.resolve(HERE, "../../hive/agents/pi/team/hive-team.ts");
const FAKE_CHILD = path.resolve(HERE, "../fakes/fake_pi_child.mjs");
const HEAD = [
	"--mode", "json", "-p", "--no-extensions", "--no-skills", "--no-prompt-templates", "--no-context-files",
	"--offline", "--thinking", "low",
];

type Limits = Record<string, number>;
type Edges = { delegates?: string[]; peers?: string[] };

const DEFAULT_LIMITS: Limits = {
	max_depth: 1,
	max_fanout: 3,
	max_concurrent: 3,
	max_agents_total: 8,
	max_turns_per_child: 30,
	child_timeout_s: 240,
	max_result_chars: 20000,
	read_wait_max_s: 120,
};

function roleTail(name: string, tools: string[], withRuntime: boolean): string[] {
	return [
		...HEAD,
		"--tools", tools.join(","),
		"--system-prompt", "",
		"--append-system-prompt", `/candidate/agents/${name}.md`,
		...(withRuntime ? ["-e", RUNTIME] : []),
	];
}

// A plan shaped like team.py's compile_team output (TeamPlan.to_json).
function makePlan(roles: Record<string, Edges>, mainEdges: Edges, limits: Limits = {}) {
	const agents: Record<string, unknown> = {
		main: {
			tools: ["read", ...(mainEdges.delegates?.length ? ["delegate"] : [])],
			delegates: mainEdges.delegates ?? [],
			peers: mainEdges.peers ?? [],
		},
	};
	for (const [name, edges] of Object.entries(roles)) {
		const delegates = edges.delegates ?? [];
		const tools = ["read", "bash", ...(delegates.length ? ["delegate"] : [])];
		agents[name] = {
			tools,
			delegates,
			peers: edges.peers ?? [],
			description: `The ${name}.`,
			argv: roleTail(name, tools, delegates.length > 0),
			leaf_argv: roleTail(name, ["read", "bash"], false),
		};
	}
	return { schema: 1, shape: "manager-worker", runtime: RUNTIME, limits: { ...DEFAULT_LIMITS, ...limits }, agents };
}

const WORKER_PLAN = (limits: Limits = {}) => makePlan({ worker: {} }, { delegates: ["worker"] }, limits);
const SELF_DECOMPOSING_PLAN = (limits: Limits = {}) =>
	makePlan({ general: { delegates: ["general"] } }, { delegates: ["general"] }, { max_depth: 2, ...limits });

type Host = {
	tools: Map<string, any>;
	entries: { customType: string; data: any }[];
	registerTool(tool: any): void;
	on(event: string, handler: unknown): void;
	appendEntry(customType: string, data?: unknown): void;
};

function makeHost(): Host {
	const host: Host = {
		tools: new Map(),
		entries: [],
		registerTool: (tool) => host.tools.set(tool.name, tool),
		on: () => {},
		appendEntry: (customType, data) => host.entries.push({ customType, data }),
	};
	return host;
}

type Trial = { trace: string; children: string; team: string; workdir: string; env: Record<string, string> };

function makeTrial(plan: unknown, deadlineMs = Date.now() + 600_000): Trial {
	const trace = fs.mkdtempSync(path.join(os.tmpdir(), "hive-team-test-"));
	const workdir = path.join(trace, "work");
	fs.mkdirSync(workdir);
	const children = path.join(trace, "children");
	const env: Record<string, string> = {
		...(process.env as Record<string, string>),
		HIVE_TEAM: JSON.stringify(plan),
		HIVE_TEAM_DEADLINE_MS: String(deadlineMs),
		PI_CODING_AGENT_SESSION_DIR: children,
	};
	return { trace, children, team: path.join(trace, "team"), workdir, env };
}

function startAgent(trial: Trial, label = "main", depth = 0, killGraceMs = 300): Host {
	const host = makeHost();
	const env = { ...trial.env, HIVE_AGENT: label, HIVE_TEAM_DEPTH: String(depth) };
	createTeamRuntime({ env, command: [process.execPath, FAKE_CHILD], killGraceMs })(host);
	return host;
}

type Outcome = { text: string; isError: boolean; details: any };

async function delegate(host: Host, trial: Trial, tasks: { to: string; task: string }[], signal?: AbortSignal,
	toolCallId = "call-1"): Promise<Outcome> {
	const tool = host.tools.get("delegate");
	assert.ok(tool, "the runtime registered no delegate tool");
	try {
		const result = await tool.execute(toolCallId, { tasks }, signal, undefined, { cwd: trial.workdir });
		return { text: result.content.map((part: any) => part.text).join(""), isError: false, details: result.details };
	} catch (error: any) {
		return { text: error.message, isError: true, details: undefined };
	}
}

const fake = (directive: Record<string, unknown>) => `FAKE:${JSON.stringify(directive)}`;

function readRecord(trial: Trial, id: string) {
	return JSON.parse(fs.readFileSync(path.join(trial.children, id, "fake-record.json"), "utf8"));
}

function readLog(trial: Trial, label: string): any[] {
	const file = path.join(trial.team, `log-${label}.jsonl`);
	return fs.readFileSync(file, "utf8").trim().split("\n").map((line) => JSON.parse(line));
}

function isAlive(pid: number): boolean {
	try {
		process.kill(pid, 0);
		return true;
	} catch {
		return false;
	}
}

async function eventually(check: () => boolean, timeoutMs = 3000): Promise<boolean> {
	const end = Date.now() + timeoutMs;
	while (Date.now() < end) {
		if (check()) return true;
		await new Promise((resolve) => setTimeout(resolve, 50));
	}
	return check();
}

test("delegate_single_returns_last_assistant_text", async () => {
	const trial = makeTrial(WORKER_PLAN());
	const host = startAgent(trial);
	const outcome = await delegate(host, trial, [{ to: "worker", task: fake({ turns: 2, answer: "final answer: 42" }) }]);

	assert.equal(outcome.isError, false, outcome.text);
	assert.match(outcome.text, /^## worker \(worker-0\) \[completed\]\n/);
	assert.match(outcome.text, /final answer: 42/);
	assert.doesNotMatch(outcome.text, /working on step 0/); // only the last assistant text comes back

	const record = readRecord(trial, "worker-0");
	const plan = JSON.parse(trial.env.HIVE_TEAM);
	const sessionDir = path.join(trial.children, "worker-0");
	// The plan's argv tail, then the session dir, then the task: never a model, never --no-session.
	assert.deepEqual(record.argv, [...plan.agents.worker.argv, "--session-dir", sessionDir, `Task from main:\n${fake({ turns: 2, answer: "final answer: 42" })}`]);
	assert.ok(!record.argv.includes("--model") && !record.argv.includes("--no-session"));
	assert.equal(record.cwd, fs.realpathSync(trial.workdir));
	assert.equal(record.env.HIVE_AGENT, "worker-0");
	assert.equal(record.env.HIVE_AGENT_PARENT, "main");
	assert.equal(record.env.HIVE_TEAM_DEPTH, "1");
	assert.equal(record.env.HIVE_TEAM_TOOLCALL, "call-1");
	assert.equal(record.env.HIVE_TEAM, trial.env.HIVE_TEAM); // the plan passes through unchanged
	assert.ok(fs.readdirSync(sessionDir).some((name) => name.endsWith(".jsonl")), "the child's session is kept");
	assert.deepEqual(outcome.details.agents.map((agent: any) => [agent.id, agent.status]), [["worker-0", "completed"]]);
});

test("parallel_respects_max_concurrent", async () => {
	const trial = makeTrial(WORKER_PLAN({ max_fanout: 4, max_concurrent: 2 }));
	const host = startAgent(trial);
	const tasks = [0, 1, 2, 3].map((n) => ({ to: "worker", task: fake({ turn_ms: 500, answer: `part ${n}` }) }));
	const outcome = await delegate(host, trial, tasks);

	assert.equal(outcome.isError, false, outcome.text);
	// One block per task, in task order.
	const answers = [...outcome.text.matchAll(/part (\d)/g)].map((match) => match[1]);
	assert.deepEqual(answers, ["0", "1", "2", "3"]);
	const spans = fs.readdirSync(trial.children).map((id) => readRecord(trial, id)).map((r) => [r.started_ms, r.ended_ms]);
	assert.equal(spans.length, 4);
	let peak = 0;
	for (const [start] of spans) {
		peak = Math.max(peak, spans.filter(([s, e]) => s <= start && start < e).length);
	}
	assert.equal(peak, 2, `helpers running at once: ${peak}`);
	assert.deepEqual(fs.readdirSync(path.join(trial.team, "running")), [], "every running slot is released");
});

test("refuses_fanout_over_limit", async () => {
	const trial = makeTrial(WORKER_PLAN({ max_fanout: 2 }));
	const host = startAgent(trial);
	const schema = host.tools.get("delegate").parameters;
	assert.equal(schema.properties.tasks.maxItems, 2);

	const tasks = [0, 1, 2].map(() => ({ to: "worker", task: fake({}) }));
	const outcome = await delegate(host, trial, tasks);
	assert.equal(outcome.isError, true);
	assert.match(outcome.text, /3 tasks.*max_fanout = 2/);
	assert.ok(!fs.existsSync(trial.children), "no helper started");

	const unknown = await delegate(host, trial, [{ to: "checker", task: "x" }]);
	assert.equal(unknown.isError, true);
	assert.match(unknown.text, /checker/);
	assert.deepEqual(readLog(trial, "main").map((line) => line.event), ["refused", "refused"]);
});

test("refuses_beyond_depth", async () => {
	// A helper at max_depth gets the leaf form of its role: no `delegate`, no runtime.
	const trial = makeTrial(SELF_DECOMPOSING_PLAN({ max_depth: 1 }));
	const host = startAgent(trial);
	const outcome = await delegate(host, trial, [{ to: "general", task: fake({}) }]);
	assert.equal(outcome.isError, false, outcome.text);
	const plan = JSON.parse(trial.env.HIVE_TEAM);
	const record = readRecord(trial, "general-0");
	assert.deepEqual(record.argv.slice(0, plan.agents.general.leaf_argv.length), plan.agents.general.leaf_argv);
	assert.ok(!record.argv.includes("-e"));

	// Below max_depth it gets the full form.
	const deeper = makeTrial(SELF_DECOMPOSING_PLAN({ max_depth: 2 }));
	await delegate(startAgent(deeper), deeper, [{ to: "general", task: fake({}) }]);
	assert.ok(readRecord(deeper, "general-0").argv.includes("-e"));

	// And a runtime loaded at max_depth registers no delegate, and says so in its log.
	const loaded = startAgent(deeper, "general-5", 2);
	assert.equal(loaded.tools.has("delegate"), false);
	assert.deepEqual(readLog(deeper, "general-5").map((line) => [line.event, line.reason]), [
		["refused", "depth 2 is at max_depth 2: delegate is not registered"],
	]);
});

test("slot_files_cap_agents_across_processes", async () => {
	// general-0 is another process; it loads the runtime itself and starts two helpers, which
	// take the trial's last two agent slots, so main's next delegate is refused.
	const trial = makeTrial(SELF_DECOMPOSING_PLAN({ max_agents_total: 3 }));
	const host = startAgent(trial);
	const nested = [{ to: "general", task: fake({ answer: "a" }) }, { to: "general", task: fake({ answer: "b" }) }];
	const first = await delegate(host, trial, [{ to: "general", task: fake({ delegate: nested }) }]);
	assert.equal(first.isError, false, first.text);
	assert.match(first.text, /## general \(general-1\) \[completed\]/);
	assert.match(first.text, /## general \(general-2\) \[completed\]/);

	const second = await delegate(host, trial, [{ to: "general", task: fake({}) }]);
	assert.equal(second.isError, true);
	assert.match(second.text, /agent limit reached \(max_agents_total = 3\)/);

	const slots = fs.readdirSync(path.join(trial.team, "slots")).sort();
	assert.deepEqual(slots, ["0", "1", "2"]);
	const ids = slots.map((slot) => fs.readFileSync(path.join(trial.team, "slots", slot), "utf8"));
	assert.deepEqual(ids, ["general-0", "general-1", "general-2"]);
	// The nested helpers ran under their parent, one level deeper, and the binary was the
	// parent's own node and cli (here the fake), taken from process.execPath and argv[1].
	const grandchild = readRecord(trial, "general-1");
	assert.equal(grandchild.env.HIVE_AGENT_PARENT, "general-0");
	assert.equal(grandchild.env.HIVE_TEAM_DEPTH, "2");
	assert.ok(!grandchild.argv.includes("-e"), "depth 2 is max_depth: the leaf form");
});

test("a_parent_waiting_on_its_children_frees_its_running_slot", async () => {
	// With max_concurrent = 1 a two-level chain would deadlock if a helper waiting in
	// `delegate` kept its running slot.
	const trial = makeTrial(SELF_DECOMPOSING_PLAN({ max_concurrent: 1 }));
	const host = startAgent(trial);
	const started = Date.now();
	const outcome = await delegate(host, trial, [
		{ to: "general", task: fake({ delegate: [{ to: "general", task: fake({ answer: "leaf done" }) }] }) },
	]);
	assert.equal(outcome.isError, false, outcome.text);
	assert.match(outcome.text, /leaf done/);
	assert.ok(Date.now() - started < 10_000);
	assert.deepEqual(fs.readdirSync(path.join(trial.team, "running")), []);
});

test("child_turn_limit_kills", async () => {
	const trial = makeTrial(WORKER_PLAN({ max_turns_per_child: 2 }));
	const host = startAgent(trial);
	const outcome = await delegate(host, trial, [{ to: "worker", task: fake({ turns: 20, turn_ms: 100 }) }]);

	assert.equal(outcome.isError, true);
	assert.match(outcome.text, /## worker \(worker-0\) \[turn_limit\]/);
	const record = readRecord(trial, "worker-0");
	assert.equal(record.signal, "SIGTERM");
	assert.ok(await eventually(() => !isAlive(record.pid)));
	const end = readLog(trial, "main").find((line) => line.event === "end");
	assert.equal(end.status, "turn_limit");
	assert.equal(end.turns, 3);
});

test("child_deadline_kills_before_trial_deadline", async () => {
	// The trial ends in 11.5 s; a child must be gone 10 s before that, whatever child_timeout_s says.
	const trialDeadline = Date.now() + 11_500;
	const trial = makeTrial(WORKER_PLAN({ child_timeout_s: 240 }), trialDeadline);
	const host = startAgent(trial);
	const outcome = await delegate(host, trial, [{ to: "worker", task: fake({ turn_ms: 60_000 }) }]);

	assert.equal(outcome.isError, true);
	assert.match(outcome.text, /\[timeout\]/);
	assert.ok(Date.now() < trialDeadline - 8_000, "stopped well before the trial deadline");
	const record = readRecord(trial, "worker-0");
	assert.ok(await eventually(() => !isAlive(record.pid)));

	// child_timeout_s binds when it is the nearer deadline.
	const short = makeTrial(WORKER_PLAN({ child_timeout_s: 1 }));
	const started = Date.now();
	const timed = await delegate(startAgent(short), short, [{ to: "worker", task: fake({ turn_ms: 60_000 }) }]);
	assert.match(timed.text, /\[timeout\]/);
	assert.ok(Date.now() - started < 5_000);
});

test("refuses_to_start_a_child_after_the_trial_deadline", async () => {
	const trial = makeTrial(WORKER_PLAN(), Date.now() + 5_000); // inside the 10 s reserve
	const outcome = await delegate(startAgent(trial), trial, [{ to: "worker", task: fake({}) }]);
	assert.equal(outcome.isError, true);
	assert.match(outcome.text, /trial deadline/);
	assert.ok(!fs.existsSync(trial.children));
});

test("abort_kills_children", async () => {
	const trial = makeTrial(WORKER_PLAN());
	const host = startAgent(trial);
	const controller = new AbortController();
	setTimeout(() => controller.abort(), 500);
	const started = Date.now();
	const outcome = await delegate(host, trial, [{ to: "worker", task: fake({ turn_ms: 60_000 }) }], controller.signal);
	assert.match(outcome.text, /\[aborted\]/);
	assert.ok(Date.now() - started < 5_000);
	assert.ok(await eventually(() => !isAlive(readRecord(trial, "worker-0").pid)));
});

test("truncates_result_with_marker", async () => {
	const trial = makeTrial(WORKER_PLAN({ max_result_chars: 50 }));
	const outcome = await delegate(startAgent(trial), trial, [{ to: "worker", task: fake({ answer: "x".repeat(200) }) }]);
	assert.equal(outcome.isError, false);
	const body = outcome.text.split("\n").slice(1).join("\n");
	assert.equal(body, `${"x".repeat(50)}\n[truncated by HIVE: 50 of 200 chars shown (max_result_chars)]`);
	const end = readLog(trial, "main").find((line) => line.event === "end");
	assert.equal(end.result_chars, 200);
	assert.equal(end.truncated, true);
});

test("writes_spawn_and_end_records_with_parent_links", async () => {
	const trial = makeTrial(WORKER_PLAN());
	const host = startAgent(trial);
	await delegate(host, trial, [{ to: "worker", task: fake({ turns: 2, stderr: "a warning\n" }) }], undefined, "call-7");

	const [spawn, end] = readLog(trial, "main");
	for (const line of [spawn, end]) {
		assert.ok(!Number.isNaN(Date.parse(line.time)));
		assert.equal(typeof line.mono_ms, "number");
	}
	assert.deepEqual(
		{ ...spawn, time: undefined, mono_ms: undefined, argv_sha256: undefined },
		{ event: "spawn", id: "worker-0", role: "worker", parent: "main", parent_tool_call_id: "call-7", depth: 1,
			mode: "delegate", time: undefined, mono_ms: undefined, argv_sha256: undefined },
	);
	assert.match(spawn.argv_sha256, /^[0-9a-f]{64}$/);
	assert.equal(end.event, "end");
	assert.equal(end.id, "worker-0");
	assert.equal(end.status, "completed");
	assert.equal(end.stop_reason, "stop");
	assert.equal(end.turns, 2);
	assert.equal(end.truncated, false);
	assert.equal(end.result_chars, "done".length);
	assert.ok(end.wall_ms >= 0);
	assert.deepEqual(end.usage, { input: 200, output: 20, cacheRead: 2, cacheWrite: 0, cost: 0.002 });

	// The same links in main's own session, and the child's streams tee'd next to its session.
	assert.deepEqual(host.entries.map((entry) => [entry.customType, entry.data.event]), [
		["hive_team", "spawn"], ["hive_team", "end"],
	]);
	const childDir = path.join(trial.children, "worker-0");
	const events = fs.readFileSync(path.join(childDir, "events.ndjson"), "utf8").trim().split("\n").map((l) => JSON.parse(l));
	assert.equal(events[0].type, "session");
	assert.equal(events.at(-1).type, "agent_end");
	assert.equal(fs.readFileSync(path.join(childDir, "stderr.txt"), "utf8"), "a warning\n");
});

test("child_load_failure_is_recorded", async () => {
	const trial = makeTrial(WORKER_PLAN());
	const outcome = await delegate(startAgent(trial), trial, [{ to: "worker", task: fake({ load_fail: true }) }]);
	assert.equal(outcome.isError, true);
	assert.match(outcome.text, /\[load_failed\]/);
	assert.match(outcome.text, /Failed to load extension/);
	const end = readLog(trial, "main").find((line) => line.event === "end");
	assert.equal(end.status, "load_failed");
});

test("child_failures_come_back_as_statuses", async () => {
	const trial = makeTrial(WORKER_PLAN());
	const host = startAgent(trial);
	const outcome = await delegate(host, trial, [
		{ to: "worker", task: fake({ crash: true }) },
		{ to: "worker", task: fake({ stop_reason: "error" }) },
		{ to: "worker", task: fake({ answer: "fine" }) },
	]);
	// One helper succeeded, so the call is not an error; each failure is in its own block.
	assert.equal(outcome.isError, false, outcome.text);
	assert.match(outcome.text, /## worker \(worker-\d\) \[crashed\]\n[^#]*exited with code 1/);
	assert.match(outcome.text, /## worker \(worker-\d\) \[error\]\n[^#]*fake upstream error/);
	assert.match(outcome.text, /## worker \(worker-\d\) \[completed\]\nfine/);
});
