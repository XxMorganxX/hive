#!/usr/bin/env node
// A stand-in for a helper `pi` process that HIVE's team runtime (hive-team.ts) starts, so the
// runtime's tests never call a model (tasks/pi-team-topologies.md step 6).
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
//   stderr        text written to stderr at start
//   load_fail     write Pi's "Failed to load extension" line for the runtime to stderr
//   delegate      [{to, task}]: load the runtime named by `-e` into a minimal extension host
//                 (as Pi would), call its `delegate` tool, and answer with the tool's text
//
// Like Pi 0.75.3 in `--mode json`: a session header line, then one JSON line per session event
// (agent_start, turn_start, message_end, agent_end), a session file in --session-dir, and exit
// 143 on SIGTERM. It also records how it was started in <session dir>/fake-record.json (argv,
// the HIVE_* environment, pid, start and end times), which is what the tests inspect.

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
const directive = marker >= 0 ? JSON.parse(task.slice(marker + "FAKE:".length)) : {};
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
async function delegateThroughRuntime(tasks) {
	if (!runtimePath) return "fake child: asked to delegate but was given no -e runtime";
	const module = await import(runtimePath);
	const tools = new Map();
	const host = {
		registerTool: (tool) => tools.set(tool.name, tool),
		on: () => {},
		appendEntry: (customType, data) => appendSession({ type: "custom", customType, data }),
	};
	module.default(host);
	const delegate = tools.get("delegate");
	if (!delegate) return "fake child: the runtime registered no delegate tool";
	try {
		const result = await delegate.execute("fake-call", { tasks }, undefined, undefined, { cwd: process.cwd() });
		return result.content.map((part) => part.text).join("");
	} catch (error) {
		return `delegate failed: ${error.message}`;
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
			const text = directive.delegate ? await delegateThroughRuntime(directive.delegate) : (directive.answer ?? "done");
			const stopReason = directive.stop_reason ?? "stop";
			const extra = stopReason === "error" ? { errorMessage: "fake upstream error" } : {};
			message = assistant([{ type: "text", text }], stopReason, extra);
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
