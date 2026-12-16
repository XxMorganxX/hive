#!/usr/bin/env node
// A stand-in for a helper `pi` process that HIVE's team runtime (hive-team.ts) starts, so the
// runtime's tests never call a model (tasks/pi-team-topologies.md steps 6 and 8).
//
// The runtime runs `<node> <cli> <argv tail> --session-dir <dir> "Task from <caller>:\n<task>"`.
// In the tests <cli> is this file. What it does comes from a directive in the task text,
// `FAKE:{...json...}` (everything after the marker), with these keys, all optional:
//
//   answer        final assistant text (default "done")
//   turns         turns to take; every turn but the last ends in a tool call (default 1)
//   turn_ms       sleep at the start of each turn, in ms (default 0)
//   stop_reason   the final message's stopReason (default "stop"); "error" adds errorMessage
//   crash         exit 1 after the first turn_start, with no agent_end
//   stream_updates  n: before each assistant message_end, n message_update events (as Pi prints
//                 per streamed token), the last written in two halves a moment apart
//   stderr        text written to stderr at start
//   load_fail     write Pi's "Failed to load extension" line for the runtime to stderr
//   delegate      [{to, task}]: load the runtime named by `-e` into a minimal extension host
//                 (as Pi would), call its `delegate` tool, and answer with the tool's text
//   peers         {<role>: {...}}: for a standing peer, the directive is the entry for its own
//                 role (from HIVE_AGENT), or {} if there is none; every peer gets the same task
//   send          [{to, text}]: in the last turn, call the runtime's `send_message` for each
//   read          wait_s: in the last turn, call `read_messages` once; answer with its text
//   read_until_stop  wait_s: in the last turn, call `read_messages` until it says terminate;
//                 answer with every text it returned
//
// The peer actions all happen inside one turn, as tool calls inside a real Pi turn would.
// Like Pi 0.75.3 in `--mode json`: a session header line, then one JSON line per session event
// (agent_start, turn_start, message_end, agent_end), a session file in --session-dir, and exit
// 143 on SIGTERM. It also records how it was started in <session dir>/fake-record.json (argv,
// the HIVE_* environment, pid, start and end times, its answer), which is what the tests inspect.

import fs from "node:fs";
import path from "node:path";
import process from "node:process";

const argv = process.argv.slice(2);

function flagValue(flag) {
	const index = argv.indexOf(flag);
	return index >= 0 && index + 1 < argv.length ? argv[index + 1] : undefined;
}

const sessionDir = flagValue("--session-dir");
const task = argv[argv.length - 1] ?? "";
const marker = task.indexOf("FAKE:");
const fullDirective = marker >= 0 ? JSON.parse(task.slice(marker + "FAKE:".length)) : {};
const ownRole = (process.env.HIVE_AGENT ?? "").split("-")[0];
const directive = fullDirective.peers ? (fullDirective.peers[ownRole] ?? {}) : fullDirective;
const runtimePath = flagValue("-e");

const recordPath = sessionDir ? path.join(sessionDir, "fake-record.json") : undefined;
const record = {
	argv,
	pid: process.pid,
	cwd: process.cwd(),
	env: Object.fromEntries(Object.entries(process.env).filter(([name]) => name.startsWith("HIVE_"))),
	started_ms: Date.now(),
	ended_ms: null,
	signal: null,
	answer: null,
};

function saveRecord() {
	if (recordPath) fs.writeFileSync(recordPath, JSON.stringify(record, null, 2));
}

if (sessionDir) fs.mkdirSync(sessionDir, { recursive: true });
saveRecord();

const sessionFile = sessionDir ? path.join(sessionDir, `2026-01-01T00-00-00_${process.pid}.jsonl`) : undefined;
function appendSession(entry) {
	if (sessionFile) fs.appendFileSync(sessionFile, `${JSON.stringify(entry)}\n`);
}

function emit(event) {
	process.stdout.write(`${JSON.stringify(event)}\n`);
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

process.on("SIGTERM", () => {
	record.ended_ms = Date.now();
	record.signal = "SIGTERM";
	saveRecord();
	process.exit(143);
});

function usage(input, output) {
	return { input, output, cacheRead: 1, cacheWrite: 0, totalTokens: input + output + 1, cost: { total: 0.001 } };
}

function assistant(content, stopReason, extra = {}) {
	return {
		role: "assistant",
		content,
		api: "openai-responses",
		provider: "openai",
		model: "gpt-5-nano",
		stopReason,
		usage: usage(100, 10),
		...extra,
	};
}

// The smallest extension host the runtime needs: registerTool, on, appendEntry.
let runtimeTools;
async function loadRuntime() {
	if (runtimeTools) return runtimeTools;
	if (!runtimePath) throw new Error("fake child: asked to use the team runtime but was given no -e runtime");
	const module = await import(runtimePath);
	runtimeTools = new Map();
	const host = {
		registerTool: (tool) => runtimeTools.set(tool.name, tool),
		on: () => {},
		appendEntry: (customType, data) => appendSession({ type: "custom", customType, data }),
	};
	module.default(host);
	return runtimeTools;
}

async function callRuntimeTool(name, params) {
	const tool = (await loadRuntime()).get(name);
	if (!tool) throw new Error(`fake child: the runtime registered no ${name} tool`);
	return tool.execute(`fake-${name}`, params, undefined, undefined, { cwd: process.cwd() });
}

const resultText = (result) => result.content.map((part) => part.text).join("");

async function delegateThroughRuntime(tasks) {
	try {
		return resultText(await callRuntimeTool("delegate", { tasks }));
	} catch (error) {
		return `delegate failed: ${error.message}`;
	}
}

// What a peer does in its last turn: send, then read once or until the team stops.
async function actAsPeer() {
	for (const message of directive.send ?? []) await callRuntimeTool("send_message", message);
	if (directive.read !== undefined) return resultText(await callRuntimeTool("read_messages", { wait_s: directive.read }));
	if (directive.read_until_stop === undefined) return "";
	const heard = [];
	for (;;) {
		const result = await callRuntimeTool("read_messages", { wait_s: directive.read_until_stop });
		heard.push(resultText(result));
		if (result.details?.terminate) return heard.join("\n");
	}
}

async function main() {
	if (directive.stderr) process.stderr.write(directive.stderr);
	if (directive.load_fail) {
		process.stderr.write(`Failed to load extension "${runtimePath ?? "hive-team.ts"}": fake load failure\n`);
	}
	const header = { type: "session", version: 3, id: `fake-${process.pid}`, cwd: process.cwd() };
	emit(header);
	appendSession(header);
	appendSession({ type: "model_change", id: "e1", provider: "openai", modelId: "gpt-5-nano" });
	emit({ type: "agent_start" });
	emit({ type: "message_end", message: { role: "user", content: [{ type: "text", text: task }] } });

	const turns = directive.turns ?? 1;
	for (let index = 0; index < turns; index++) {
		emit({ type: "turn_start", turnIndex: index, timestamp: Date.now() });
		if (directive.turn_ms) await sleep(directive.turn_ms);
		if (directive.crash) {
			process.stderr.write("fake child: crashing\n");
			process.exit(1);
		}
		let message;
		if (index < turns - 1) {
			message = assistant(
				[
					{ type: "text", text: `working on step ${index}` },
					{ type: "toolCall", id: `t${index}`, name: "bash", arguments: {} },
				],
				"toolUse",
			);
		} else {
			let text;
			if (directive.delegate) text = await delegateThroughRuntime(directive.delegate);
			else if (directive.read !== undefined || directive.read_until_stop !== undefined) text = await actAsPeer();
			else {
				if (directive.send) await actAsPeer();
				text = directive.answer ?? "done";
			}
			record.answer = text;
			const stopReason = directive.stop_reason ?? "stop";
			const extra = stopReason === "error" ? { errorMessage: "fake upstream error" } : {};
			message = assistant([{ type: "text", text }], stopReason, extra);
		}
		for (let update = 0; update < (directive.stream_updates ?? 0); update++) {
			const line = `${JSON.stringify({ type: "message_update", message: { ...message, content: [] } })}\n`;
			if (update < directive.stream_updates - 1) process.stdout.write(line);
			else {
				const half = Math.floor(line.length / 2);
				process.stdout.write(line.slice(0, half));
				await sleep(30);
				process.stdout.write(line.slice(half));
			}
		}
		emit({ type: "message_end", message });
		appendSession({ type: "message", message });
	}
	emit({ type: "agent_end", messages: [] });
	record.ended_ms = Date.now();
	saveRecord();
}

main().then(
	() => process.exit(0),
	(error) => {
		process.stderr.write(`fake child failed: ${error?.stack ?? error}\n`);
		process.exit(1);
	},
);
