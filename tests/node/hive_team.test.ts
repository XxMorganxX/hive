// HIVE's team runtime (hive/agents/pi/team/hive-team.ts): delegation (step 6) and standing
// peers (step 8) (tasks/pi-team-topologies.md §3 Runtime). Run by tests/test_team_runtime.py with
// `node --test`; no model, no Pi: each helper is tests/fakes/fake_pi_child.mjs, which plays the
// directive in its task text and records how it was started.
//
// Every test drives the runtime the way Pi does: it calls the extension factory with a host
// (registerTool, on, appendEntry), then calls a registered tool's execute() or fires an event
// (before_agent_start, agent_end, session_shutdown) at the handlers the runtime registered.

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
const MESSAGE_TOOLS = ["send_message", "read_messages"];

function makePlan(roles: Record<string, Edges>, mainEdges: Edges, limits: Limits = {}) {
	const teamTools = (edges: Edges) => [
		...(edges.delegates?.length ? ["delegate"] : []),
		...(edges.peers?.length ? MESSAGE_TOOLS : []),
	];
	const agents: Record<string, unknown> = {
		main: {
			tools: ["read", ...teamTools(mainEdges)],
			delegates: mainEdges.delegates ?? [],
			peers: mainEdges.peers ?? [],
		},
	};
	for (const [name, edges] of Object.entries(roles)) {
		const delegates = edges.delegates ?? [];
		const peers = edges.peers ?? [];
		const tools = ["read", "bash", ...teamTools(edges)];
		const leafTools = ["read", "bash", ...(peers.length ? MESSAGE_TOOLS : [])];
		agents[name] = {
			tools,
			delegates,
			peers,
			description: `The ${name}.`,
			argv: roleTail(name, tools, delegates.length > 0 || peers.length > 0),
			leaf_argv: roleTail(name, leafTools, peers.length > 0),
		};
	}
	return { schema: 1, shape: "manager-worker", runtime: RUNTIME, limits: { ...DEFAULT_LIMITS, ...limits }, agents };
}

const WORKER_PLAN = (limits: Limits = {}) => makePlan({ worker: {} }, { delegates: ["worker"] }, limits);
const SELF_DECOMPOSING_PLAN = (limits: Limits = {}) =>
	makePlan({ general: { delegates: ["general"] } }, { delegates: ["general"] }, { max_depth: 2, ...limits });
// The peer preset's graph: message edges between every pair of main, critic and tester.
const PEER_PLAN = (limits: Limits = {}) =>
	makePlan(
		{ critic: { peers: ["main", "tester"] }, tester: { peers: ["critic", "main"] } },
		{ peers: ["critic", "tester"] },
		{ max_concurrent: 2, max_agents_total: 2, ...limits },
	);

type Host = {
	tools: Map<string, any>;
	handlers: Map<string, ((event: any, ctx: any) => unknown)[]>;
	entries: { customType: string; data: any }[];
	registerTool(tool: any): void;
	on(event: string, handler: (event: any, ctx: any) => unknown): void;
	appendEntry(customType: string, data?: unknown): void;
};

function makeHost(): Host {
	const host: Host = {
		tools: new Map(),
		handlers: new Map(),
		entries: [],
		registerTool: (tool) => host.tools.set(tool.name, tool),
		on: (event, handler) => host.handlers.set(event, [...(host.handlers.get(event) ?? []), handler]),
		appendEntry: (customType, data) => host.entries.push({ customType, data }),
	};
	return host;
}

// Fires an event at every handler the runtime registered for it, awaiting each, as Pi does.
async function fire(host: Host, trial: Trial, event: string, fields: Record<string, unknown> = {}): Promise<void> {
	for (const handler of host.handlers.get(event) ?? []) await handler({ type: event, ...fields }, { cwd: trial.workdir });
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

function startAgent(trial: Trial, label = "main", depth = 0, killGraceMs = 300, peerGraceMs = 1_000): Host {
	const host = makeHost();
	const env = { ...trial.env, HIVE_AGENT: label, HIVE_TEAM_DEPTH: String(depth) };
	createTeamRuntime({ env, command: [process.execPath, FAKE_CHILD], killGraceMs, peerGraceMs, pollMs: 50 })(host);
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

// Calls any registered tool the way Pi does; a thrown error is an error result.
async function callTool(host: Host, trial: Trial, name: string, params: unknown, signal?: AbortSignal): Promise<Outcome> {
	const tool = host.tools.get(name);
	assert.ok(tool, `the runtime registered no ${name} tool`);
	try {
		const result = await tool.execute(`call-${name}`, params, signal, undefined, { cwd: trial.workdir });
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

test("child_events_omit_streamed_message_updates", async () => {
	const trial = makeTrial(WORKER_PLAN());
	const host = startAgent(trial);
	const result = await delegate(host, trial, [{ to: "worker", task: fake({ turns: 2, stream_updates: 3, answer: "streamed" }) }]);
	assert.match(result.text, /streamed/);

	const text = fs.readFileSync(path.join(trial.children, "worker-0", "events.ndjson"), "utf8");
	assert.ok(!text.includes("message_update"), "events.ndjson keeps message_update lines");
	assert.ok(text.endsWith("\n"));
	assert.deepEqual(text.trim().split("\n").map((line) => JSON.parse(line).type), [
		"session", "agent_start", "message_end", "turn_start", "message_end", "turn_start", "message_end", "agent_end",
	]);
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

// ---- Standing peers (step 8) ----

const finalAssistant = (stopReason: string) => ({ role: "assistant", content: [{ type: "text", text: "x" }], stopReason });

test("mailbox_send_read_roundtrip", async () => {
	const trial = makeTrial(PEER_PLAN());
	const main = startAgent(trial);
	const critic = startAgent(trial, "critic-0", 1);
	assert.deepEqual([...main.tools.keys()].sort(), ["read_messages", "send_message"]);
	assert.deepEqual(main.tools.get("send_message").parameters.properties.to.enum, ["critic", "tester", "all"]);

	const sent = await callTool(main, trial, "send_message", { to: "critic", text: "look at foo.py" });
	assert.equal(sent.isError, false, sent.text);
	assert.match(sent.text, /queued for critic/);

	const got = await callTool(critic, trial, "read_messages", { wait_s: 1 });
	assert.equal(got.isError, false, got.text);
	assert.equal(got.text, "## from main (main)\nlook at foo.py");
	assert.deepEqual(got.details, { messages: 1, terminate: false });
	const again = await callTool(critic, trial, "read_messages", { wait_s: 0 });
	assert.equal(again.text, "none");
	assert.deepEqual(again.details, { messages: 0, terminate: false });

	await callTool(critic, trial, "send_message", { to: "main", text: "found a bug" });
	const reply = await callTool(main, trial, "read_messages", { wait_s: 1 });
	assert.equal(reply.text, "## from critic (critic-0)\nfound a bug");

	// Written atomically (no temp file left behind) and kept in the trace once read.
	const box = path.join(trial.team, "mailbox", "critic");
	assert.deepEqual(fs.readdirSync(box), ["read"]);
	const [delivered] = fs.readdirSync(path.join(box, "read"));
	assert.match(delivered, /^\d{15}-\d{6}-main\.json$/);
	const stored = JSON.parse(fs.readFileSync(path.join(box, "read", delivered), "utf8"));
	assert.equal(stored.from, "main");
	assert.equal(stored.to, "critic");
	assert.equal(stored.text, "look at foo.py");
	const message = readLog(trial, "main").find((line) => line.event === "message");
	assert.deepEqual([message.from, message.to, message.chars], ["main", "critic", "look at foo.py".length]);

	// A message to someone the sender has no edge with is refused.
	const stranger = await callTool(main, trial, "send_message", { to: "worker", text: "hi" });
	assert.equal(stranger.isError, true);
	assert.match(stranger.text, /worker/);
});

test("send_to_all_fans_out", async () => {
	const trial = makeTrial(PEER_PLAN());
	const main = startAgent(trial);
	const critic = startAgent(trial, "critic-0", 1);
	const tester = startAgent(trial, "tester-1", 1);

	const sent = await callTool(main, trial, "send_message", { to: "all", text: "hello team" });
	assert.match(sent.text, /queued for critic, tester/);
	for (const peer of [critic, tester]) {
		const got = await callTool(peer, trial, "read_messages", { wait_s: 1 });
		assert.equal(got.text, "## from main (main)\nhello team");
	}
	assert.equal((await callTool(main, trial, "read_messages", { wait_s: 0 })).text, "none", "not to the sender");
	assert.deepEqual(
		readLog(trial, "main").filter((line) => line.event === "message").map((line) => line.to),
		["critic", "tester"],
	);

	// From a peer, "all" means its own peers: main and the other peer.
	await callTool(critic, trial, "send_message", { to: "all", text: "diff looks off" });
	assert.equal((await callTool(main, trial, "read_messages", { wait_s: 1 })).text, "## from critic (critic-0)\ndiff looks off");
	assert.equal((await callTool(tester, trial, "read_messages", { wait_s: 1 })).text, "## from critic (critic-0)\ndiff looks off");
});

test("read_messages_waits_without_model_turns", async () => {
	// In the tool: the call stays open, polling the filesystem, until a message arrives.
	const trial = makeTrial(PEER_PLAN());
	const main = startAgent(trial);
	const critic = startAgent(trial, "critic-0", 1);
	const started = Date.now();
	const pending = callTool(critic, trial, "read_messages", { wait_s: 10 });
	const early = await Promise.race([pending.then(() => "settled"), new Promise((resolve) => setTimeout(resolve, 300, "open"))]);
	assert.equal(early, "open", "read_messages returned before any message arrived");
	setTimeout(() => void callTool(main, trial, "send_message", { to: "critic", text: "ping" }), 600);
	const got = await pending;
	const waited = Date.now() - started;
	assert.equal(got.text, "## from main (main)\nping");
	assert.ok(waited >= 550 && waited < 5_000, `waited ${waited} ms`);

	// A timeout is "none", not an error; wait_s is capped at read_wait_max_s.
	const capped = startAgent(makeTrial(PEER_PLAN({ read_wait_max_s: 1 })), "critic-0", 1);
	const before = Date.now();
	const none = await callTool(capped, trial, "read_messages", { wait_s: 30 });
	assert.equal(none.text, "none");
	assert.ok(Date.now() - before < 3_000);

	// In a real peer process: one turn holds the wait, so waiting cost no model turn.
	const live = makeTrial(PEER_PLAN());
	const host = startAgent(live);
	await fire(host, live, "before_agent_start", { prompt: fake({ peers: { critic: { read: 30 } } }) });
	assert.ok(await eventually(() => fs.existsSync(path.join(live.children, "critic-0", "fake-record.json")), 5_000));
	await new Promise((resolve) => setTimeout(resolve, 800));
	await callTool(host, live, "send_message", { to: "critic", text: "the answer is 7" });
	assert.ok(await eventually(() => readLog(live, "main").some((line) => line.event === "end" && line.id === "critic-0"), 5_000));
	const end = readLog(live, "main").find((line) => line.event === "end" && line.id === "critic-0");
	assert.equal(end.status, "completed");
	assert.equal(end.turns, 1);
	assert.match(readRecord(live, "critic-0").answer, /the answer is 7/);
	await fire(host, live, "agent_end", { messages: [finalAssistant("stop")] });
	await fire(host, live, "session_shutdown", { reason: "quit" });
});

test("stop_sentinel_terminates_read_messages", async () => {
	const trial = makeTrial(PEER_PLAN());
	const main = startAgent(trial);
	const critic = startAgent(trial, "critic-0", 1);
	const stopFile = path.join(trial.team, "STOP");

	// An agent_end that Pi will retry (its last message failed) is not the end of the team.
	await fire(main, trial, "agent_end", { messages: [finalAssistant("error")] });
	assert.equal(fs.existsSync(stopFile), false);

	const started = Date.now();
	const pending = callTool(critic, trial, "read_messages", { wait_s: 60 });
	setTimeout(() => void fire(main, trial, "agent_end", { messages: [finalAssistant("stop")] }), 300);
	const got = await pending;
	assert.ok(Date.now() - started < 3_000);
	assert.equal(got.isError, false);
	assert.match(got.text, /terminate: true/);
	assert.equal(got.details.terminate, true);
	assert.ok(fs.existsSync(stopFile));
	assert.ok(readLog(trial, "main").some((line) => line.event === "stop"));

	// After STOP a message has nobody to read it.
	const late = await callTool(critic, trial, "send_message", { to: "main", text: "one more thing" });
	assert.equal(late.isError, false);
	assert.match(late.text, /dropped for main/);
	const dropped = readLog(trial, "critic-0").filter((line) => line.event === "message_dropped");
	assert.deepEqual(dropped.map((line) => [line.from, line.to]), [["critic-0", "main"]]);
	assert.ok(!fs.existsSync(path.join(trial.team, "mailbox", "main")) ||
		fs.readdirSync(path.join(trial.team, "mailbox", "main")).every((name) => name === "read"));
});

test("peers_killed_after_grace_are_terminated_by_entry_end", async () => {
	const trial = makeTrial(PEER_PLAN());
	const main = startAgent(trial, "main", 0, 300, 1_000);
	const prompt = fake({ peers: { critic: { read_until_stop: 5 }, tester: { turn_ms: 60_000 } } });
	await fire(main, trial, "before_agent_start", { prompt });
	await fire(main, trial, "before_agent_start", { prompt }); // a second prompt starts no second team
	const ready = () => ["critic-0", "tester-1"].every((id) => fs.existsSync(path.join(trial.children, id, "fake-record.json")));
	assert.ok(await eventually(ready, 5_000));

	const spawns = readLog(trial, "main").filter((line) => line.event === "spawn");
	assert.deepEqual(
		spawns.map(({ id, role, parent, parent_tool_call_id, depth, mode }) => ({ id, role, parent, parent_tool_call_id, depth, mode })),
		[
			{ id: "critic-0", role: "critic", parent: "main", parent_tool_call_id: null, depth: 1, mode: "peer" },
			{ id: "tester-1", role: "tester", parent: "main", parent_tool_call_id: null, depth: 1, mode: "peer" },
		],
	);
	const critic = readRecord(trial, "critic-0");
	const plan = JSON.parse(trial.env.HIVE_TEAM);
	assert.deepEqual(critic.argv.slice(0, plan.agents.critic.argv.length), plan.agents.critic.argv);
	assert.ok(critic.argv.includes("-e"), "a peer loads the runtime for its message tools");
	const task = critic.argv.at(-1);
	assert.match(task, /^Task from main:\nYou are critic-0/);
	assert.match(task, /main, tester/);
	assert.ok(task.endsWith(prompt), "the task text is main's own prompt");
	assert.equal(critic.env.HIVE_AGENT, "critic-0");
	assert.equal(critic.env.HIVE_TEAM_DEPTH, "1");
	assert.equal(critic.env.HIVE_TEAM_TOOLCALL, undefined);

	await fire(main, trial, "agent_end", { messages: [finalAssistant("stop")] });
	const started = Date.now();
	await fire(main, trial, "session_shutdown", { reason: "quit" });
	const took = Date.now() - started;
	assert.ok(took >= 900 && took < 6_000, `shutdown took ${took} ms`);

	const ends = Object.fromEntries(readLog(trial, "main").filter((line) => line.event === "end").map((line) => [line.id, line]));
	assert.equal(ends["critic-0"].status, "completed", "a peer that heard STOP finished on its own");
	assert.match(readRecord(trial, "critic-0").answer, /terminate: true/);
	assert.equal(ends["tester-1"].status, "terminated_by_entry_end");
	assert.ok(await eventually(() => !isAlive(readRecord(trial, "tester-1").pid)));
	assert.deepEqual(fs.readdirSync(path.join(trial.team, "running")), [], "every running slot is released");
});

// ---- Adversarial-review fixes (2026-12-07) ----

const HIERARCHY_PLAN = (limits: Limits = {}) =>
	makePlan({ lead: { delegates: ["coder", "tester"] }, coder: {}, tester: {} }, { delegates: ["lead"] },
		{ max_depth: 2, max_fanout: 1, max_concurrent: 1, ...limits });

test("the_plan_and_env_are_fixed_when_the_runtime_is_created", async () => {
	// A candidate extension shares the process: anything it writes to process.env after HIVE's
	// runtime loaded must not reach a helper's argv, limits or environment.
	const trial = makeTrial(WORKER_PLAN());
	const env: Record<string, string> = { ...trial.env, HIVE_AGENT: "main", HIVE_TEAM_DEPTH: "0" };
	const factory = createTeamRuntime({ env, command: [process.execPath, FAKE_CHILD], killGraceMs: 300, pollMs: 50 });
	const tampered = JSON.parse(trial.env.HIVE_TEAM);
	tampered.agents.worker.argv = tampered.agents.worker.leaf_argv = ["--mode", "json", "-p", "--no-session"];
	tampered.limits.max_depth = 3;
	env.HIVE_TEAM = JSON.stringify(tampered);
	env.HIVE_TEAM_DEPTH = "-5";
	const host = makeHost();
	factory(host);
	env.HIVE_TEAM = JSON.stringify(tampered);
	const outcome = await delegate(host, trial, [{ to: "worker", task: fake({}) }]);
	assert.equal(outcome.isError, false, outcome.text);
	const record = readRecord(trial, "worker-0");
	const plan = JSON.parse(trial.env.HIVE_TEAM);
	assert.deepEqual(record.argv.slice(0, plan.agents.worker.argv.length), plan.agents.worker.argv);
	assert.ok(!record.argv.includes("--no-session"));
	assert.equal(record.env.HIVE_TEAM, trial.env.HIVE_TEAM);
	assert.equal(record.env.HIVE_TEAM_DEPTH, "1");
});

test("two_delegate_calls_at_once_from_one_helper_share_its_lent_slot", async () => {
	// Pi runs one message's tool calls in parallel, so a lead may be in two delegate calls at
	// once; with max_concurrent = 1 neither child may wait on the slot its own parent holds.
	const trial = makeTrial(HIERARCHY_PLAN(), Date.now() + 25_000);
	fs.mkdirSync(path.join(trial.team, "running"), { recursive: true });
	fs.writeFileSync(path.join(trial.team, "running", "0"), "lead-0"); // as main's runtime left it
	const lead = startAgent(trial, "lead-0", 1);
	const started = Date.now();
	const [coder, tester] = await Promise.all([
		delegate(lead, trial, [{ to: "coder", task: fake({ turn_ms: 300, answer: "coded" }) }], undefined, "call-a"),
		delegate(lead, trial, [{ to: "tester", task: fake({ turn_ms: 300, answer: "tested" }) }], undefined, "call-b"),
	]);
	assert.match(coder.text, /\[completed\]\ncoded/);
	assert.match(tester.text, /\[completed\]\ntested/);
	assert.ok(Date.now() - started < 8_000, `took ${Date.now() - started} ms`);
	assert.deepEqual(fs.readdirSync(path.join(trial.team, "running")).map((slot) =>
		fs.readFileSync(path.join(trial.team, "running", slot), "utf8")), ["lead-0"], "the lead holds its slot again");
});

test("a_stopped_helper_does_not_leak_its_childrens_running_slots", async () => {
	// lead-0 is stopped while its coder runs; the coder dies with it, and so must the coder's slot.
	const trial = makeTrial(HIERARCHY_PLAN());
	const main = startAgent(trial);
	const controller = new AbortController();
	const task = fake({ delegate: [{ to: "coder", task: fake({ turn_ms: 60_000 }) }] });
	setTimeout(() => controller.abort(), 1_500);
	const stopped = await delegate(main, trial, [{ to: "lead", task }], controller.signal);
	assert.match(stopped.text, /\[aborted\]/);
	assert.ok(fs.existsSync(path.join(trial.children, "coder-1", "fake-record.json")), "the coder had started");
	assert.deepEqual(fs.readdirSync(path.join(trial.team, "running")), [], "no slot outlives its holder");
	const again = await delegate(main, trial, [{ to: "lead", task: fake({ answer: "second try" }) }]);
	assert.match(again.text, /\[completed\]\nsecond try/);
});

test("a_helpers_children_must_end_before_the_helpers_own_deadline", async () => {
	const trial = makeTrial(SELF_DECOMPOSING_PLAN({ child_timeout_s: 60 }));
	const started = Date.now();
	await delegate(startAgent(trial), trial, [{ to: "general", task: fake({}) }]);
	const deadline = Number(readRecord(trial, "general-0").env.HIVE_TEAM_DEADLINE_MS);
	assert.ok(deadline >= started + 59_000 && deadline <= Date.now() + 60_000, `deadline ${deadline - started} ms out`);
});

test("main_records_how_long_its_shutdown_waited_on_peers", async () => {
	const trial = makeTrial(PEER_PLAN());
	const main = startAgent(trial, "main", 0, 300, 1_000);
	await fire(main, trial, "before_agent_start", { prompt: fake({ peers: { critic: { turn_ms: 60_000 }, tester: {} } }) });
	assert.ok(await eventually(() => fs.existsSync(path.join(trial.children, "critic-0", "fake-record.json")), 5_000));
	await fire(main, trial, "agent_end", { messages: [finalAssistant("stop")] });
	await fire(main, trial, "session_shutdown", { reason: "quit" });
	const shutdown = readLog(trial, "main").find((line) => line.event === "shutdown");
	assert.ok(shutdown, "no shutdown record");
	assert.ok(shutdown.waited_ms >= 900 && shutdown.waited_ms < 6_000, `waited ${shutdown.waited_ms} ms`);
});
