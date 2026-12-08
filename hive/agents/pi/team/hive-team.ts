// HIVE's team runtime for Pi (tasks/pi-team-topologies.md §3 Runtime).
//
// HIVE's own code, not a candidate's: the adapter passes it with `-e` to every agent of a team
// that has team tools, and mounts it read-only as a single file in a container (D5). It imports
// only `node:*`, because the trial has no node_modules of its own, and uses only TypeScript
// Node can strip (no enums, namespaces or parameter properties), so `node --test` runs it as
// is (tests/node/hive_team.test.ts).
//
// It reads the plan the adapter compiled (HIVE_TEAM, JSON), its own label (HIVE_AGENT: "main",
// or "<role>-<n>" for a helper), its depth below main (HIVE_TEAM_DEPTH), the trial's wall-clock
// deadline (HIVE_TEAM_DEADLINE_MS) and the trace's children dir (PI_CODING_AGENT_SESSION_DIR,
// which the adapter points at <trace>/children), and registers only the team tools its edges
// allow.
//
// `delegate` (step 6) starts each task's helper as a separate `pi` process (D6): the same node
// and cli as this process, the role's argv tail from the plan, its own session dir
// <trace>/children/<id>/ and the task text last. Its final assistant text is the tool result.
// The limits enforced here are advisory (D13): the slot files live in the writable trace, and
// the controller re-counts agents from the gateway ledger after the run.
//
// Standing peers (step 8, D7): main's runtime starts every role with message edges as a `pi`
// process when main's prompt arrives (`before_agent_start`, the first event that carries the
// prompt; `session_start` does not), with main's task and a note naming its peers. Peers run at
// the same time as main and talk through file mailboxes, <trace>/team/mailbox/<to>/<seq>-<from>.json,
// each written to a temp file and then linked into place. `read_messages` waits inside the tool,
// polling the filesystem, so a wait costs one model turn per delivery or timeout, not per poll.
// When main ends (`agent_end`) its runtime writes <trace>/team/STOP; a peer's next
// `read_messages` says `terminate: true`. On main's `session_shutdown` (which Pi awaits) the
// runtime gives peers a grace period to finish, then stops the rest, recorded as
// `terminated_by_entry_end`.

import { spawn } from "node:child_process";
import type { ChildProcess } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";

type AgentPlan = {
	tools: string[];
	delegates: string[];
	peers: string[];
	description?: string;
	argv?: string[];
	leaf_argv?: string[];
};

type TeamPlan = {
	schema: number;
	shape: string;
	runtime: string;
	limits: Record<string, number>;
	agents: Record<string, AgentPlan>;
};

type Env = Record<string, string | undefined>;

export type RuntimeOptions = {
	// What the runtime reads its plan, label, depth, deadline and trace from. A helper inherits
	// all of it, with its own label, parent, depth and tool call on top.
	env: Env;
	// The program and leading arguments that start a `pi`. In a real run that is
	// [process.execPath, process.argv[1]], so a helper runs on the very binary its parent does.
	command: string[];
	// SIGTERM to SIGKILL, for a helper being stopped.
	killGraceMs?: number;
	// How often a delegate waiting for a running slot, or read_messages, looks again.
	pollMs?: number;
	// How long main's shutdown waits for peers to finish after STOP before stopping them.
	peerGraceMs?: number;
};

type Usage = { input: number; output: number; cacheRead: number; cacheWrite: number; cost: number };

type ChildStatus =
	| "completed" | "error" | "crashed" | "timeout" | "turn_limit" | "aborted" | "load_failed"
	| "terminated_by_entry_end";

type SpawnMode = "delegate" | "peer";

type Message = { from: string; from_id: string; to: string; text: string; time: string };

type TaskOutcome = {
	to: string;
	id: string | null;
	status: ChildStatus | "refused";
	text: string;
	turns: number;
	wall_ms: number;
	truncated: boolean;
};

const ENTRY_AGENT = "main";
const BROADCAST_ADDRESS = "all";
const LOG_ENTRY_TYPE = "hive_team";
const KILL_GRACE_MS = 5_000;
const POLL_MS = 200;
// After main ends, how long peers get to hear STOP and finish before they are stopped.
const PEER_GRACE_MS = 15_000;
// Delivered message files: <15-digit ms>-<6-digit sequence>-<sender's address>.json.
const MESSAGE_FILE = /^\d{15}-\d{6}-[a-z][a-z0-9_]*\.json$/;
// Written into a peer's mailbox by main's runtime when that peer's process has ended.
const CLOSED_MARKER = "CLOSED";
const TERMINATE_TEXT =
	"terminate: true. main has finished and the team is done: stop now and give your final answer.";
// A helper must be gone this long before the trial's deadline (itself 20 s before the trial
// timeout), so the agent that delegated can still answer after its helpers die.
const DEADLINE_RESERVE_MS = 10_000;
// After a helper's process exits, how long to wait for its pipes to close (a stray process it
// started can hold them open) before reading its verdict anyway.
const PIPE_DRAIN_MS = 2_000;
const STDERR_TAIL_CHARS = 2_000;
const STDERR_KEPT_CHARS = 64 * 1024;
// Pi's own diagnostic for an extension that failed to load (the adapter's LOAD_ERROR_LINE).
const LOAD_ERROR_LINE = /Failed to load extension "([^"]+)": ?(.*)$/m;

// Every helper this process started and is still running. Pi's SIGTERM handler exits the
// process and its own sweep only covers bash tool processes, so helpers are killed on exit.
const liveChildren = new Set<ChildProcess>();
let exitHookInstalled = false;

function killLiveChildren(): void {
	for (const child of liveChildren) killGroup(child.pid, "SIGKILL");
}

function readPlan(env: Env): TeamPlan {
	const raw = env.HIVE_TEAM;
	if (!raw) throw new Error("hive-team: HIVE_TEAM is not set; HIVE's team runtime runs only in a HIVE team trial");
	const plan = JSON.parse(raw) as TeamPlan;
	if (plan.schema !== 1) throw new Error(`hive-team: unsupported plan schema ${plan.schema}`);
	return plan;
}

// "main" is main; a helper's label is "<role>-<n>" and role names never hold "-".
function roleOf(label: string): string {
	return label === ENTRY_AGENT ? ENTRY_AGENT : label.split("-")[0];
}

// What a standing peer is told before main's task text.
function peerIntro(id: string, role: string, peers: string[]): string {
	return `You are ${id}, a standing peer on a team (role ${role}). Your peers are: ${peers.join(", ")}. ` +
		"They work on the same task at the same time, in the same working directory. Message them with " +
		"send_message and wait for their messages with read_messages. When read_messages returns " +
		"\"terminate: true\", main has finished and the team is done: stop and give your final answer.";
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
// A wait that never keeps the process alive by itself (a bound on another promise).
const sleepUnref = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms).unref());

// Monotonic milliseconds shared by every process on the machine (hrtime is the system's
// monotonic clock), so lines from different agents' logs can be ordered.
function monotonicMs(): number {
	return Number(process.hrtime.bigint() / 1_000_000n);
}

function messageText(message: any): string {
	if (!Array.isArray(message?.content)) return "";
	return message.content
		.filter((part: any) => part?.type === "text" && typeof part.text === "string")
		.map((part: any) => part.text)
		.join("");
}

// A truncated or non-JSON line is not one: it is kept.
function isMessageUpdate(line: string): boolean {
	try {
		return JSON.parse(line)?.type === "message_update";
	} catch {
		return false;
	}
}

// Claims the lowest free slot file below `limit` in `dir` (O_EXCL), writing `owner` into it.
function claimSlot(dir: string, limit: number, owner: string): number | null {
	fs.mkdirSync(dir, { recursive: true });
	for (let index = 0; index < limit; index++) {
		try {
			fs.writeFileSync(path.join(dir, String(index)), owner, { flag: "wx" });
			return index;
		} catch (error: any) {
			if (error?.code !== "EEXIST") throw error;
		}
	}
	return null;
}

// Removes every slot file in `dir` that `owner` holds.
function releaseSlots(dir: string, owner: string): void {
	let names: string[];
	try {
		names = fs.readdirSync(dir);
	} catch {
		return;
	}
	for (const name of names) {
		const file = path.join(dir, name);
		try {
			if (fs.readFileSync(file, "utf8") === owner) fs.unlinkSync(file);
		} catch {
			// Gone already: nothing to release.
		}
	}
}

function killGroup(pid: number | undefined, signal: "SIGTERM" | "SIGKILL"): void {
	if (pid === undefined) return;
	try {
		process.kill(-pid, signal);
	} catch {
		// Already gone.
	}
}

export function createTeamRuntime(options: RuntimeOptions) {
	// A copy, taken now: a candidate extension runs in the same process and loads after this
	// runtime (the adapter passes HIVE's -e first), so whatever it later writes to process.env
	// never reaches this agent's plan or a helper's argv, limits or environment.
	const env: Env = { ...options.env };
	const command = [...options.command];
	const killGraceMs = options.killGraceMs ?? KILL_GRACE_MS;
	const pollMs = options.pollMs ?? POLL_MS;
	const peerGraceMs = options.peerGraceMs ?? PEER_GRACE_MS;

	return function (pi: any) {
		const plan = readPlan(env);
		const label = env.HIVE_AGENT ?? "";
		const role = roleOf(label);
		const self = plan.agents[role];
		if (!self) throw new Error(`hive-team: agent '${label}' has no role '${role}' in the team plan`);
		const depth = Number(env.HIVE_TEAM_DEPTH ?? "0");
		const limits = plan.limits;
		const maxDepth = limits.max_depth;
		const trialDeadlineMs = env.HIVE_TEAM_DEADLINE_MS ? Number(env.HIVE_TEAM_DEADLINE_MS) : Number.POSITIVE_INFINITY;
		const childrenDir = env.PI_CODING_AGENT_SESSION_DIR;
		if (!childrenDir) {
			throw new Error("hive-team: PI_CODING_AGENT_SESSION_DIR is not set; it names the trace's children dir");
		}
		const teamDir = path.join(path.dirname(childrenDir), "team");
		const slotsDir = path.join(teamDir, "slots");
		const runningDir = path.join(teamDir, "running");
		const logFile = path.join(teamDir, `log-${label}.jsonl`);
		const mailboxDir = path.join(teamDir, "mailbox");
		const stopFile = path.join(teamDir, "STOP");
		// This agent's address: its role (each peer role has one standing process).
		const address = role;
		// Helpers this agent started that are still running, so its own shutdown stops only them.
		const ownChildren = new Set<ChildProcess>();

		if (!exitHookInstalled) {
			exitHookInstalled = true;
			process.once("exit", killLiveChildren);
		}
		const killOwnChildren = () => {
			for (const child of ownChildren) killGroup(child.pid, "SIGKILL");
		};

		// One log file per process, so lines never interleave. The same record goes into this
		// agent's own session, which links each helper to the call that started it.
		function record(event: string, fields: Record<string, unknown>): void {
			const line = { time: new Date().toISOString(), mono_ms: monotonicMs(), event, ...fields };
			fs.mkdirSync(teamDir, { recursive: true });
			fs.appendFileSync(logFile, `${JSON.stringify(line)}\n`);
			try {
				pi.appendEntry?.(LOG_ENTRY_TYPE, { event, ...fields });
			} catch {
				// The session may be closing; the log file is the record.
			}
		}

		function refuse(reason: string, to = ""): TaskOutcome {
			record("refused", to ? { reason, to } : { reason });
			return { to, id: null, status: "refused", text: reason, turns: 0, wall_ms: 0, truncated: false };
		}

		async function waitForRunningSlot(owner: string, deadlineMs: number, signal?: AbortSignal): Promise<boolean> {
			while (claimSlot(runningDir, limits.max_concurrent, owner) === null) {
				if (signal?.aborted || Date.now() + pollMs >= deadlineMs) return false;
				await sleep(pollMs);
			}
			return true;
		}

		async function runChild(to: string, task: string, toolCallId: string, cwd: string,
			signal?: AbortSignal): Promise<TaskOutcome> {
			const deadlineMs = Math.min(trialDeadlineMs - DEADLINE_RESERVE_MS, Date.now() + limits.child_timeout_s * 1000);
			if (deadlineMs <= Date.now()) return refuse("the trial deadline is too close to start a helper", to);
			if (signal?.aborted) return refuse("the delegate call was aborted before the helper started", to);
			const slot = claimSlot(slotsDir, limits.max_agents_total, to);
			if (slot === null) return refuse(`agent limit reached (max_agents_total = ${limits.max_agents_total})`, to);
			// The slot index is the n in "<role>-<n>", so ids are unique across processes.
			const id = `${to}-${slot}`;
			const slotFile = path.join(slotsDir, String(slot));
			fs.writeFileSync(slotFile, id);
			if (!(await waitForRunningSlot(id, deadlineMs, signal))) {
				fs.rmSync(slotFile, { force: true }); // it never started, so its id is free again
				const why = signal?.aborted ? "the delegate call was aborted" : "the deadline arrived";
				return refuse(`${why} before a running slot freed (max_concurrent = ${limits.max_concurrent})`, to);
			}
			try {
				return await spawnChild({ to, id, deadlineMs, task, toolCallId, cwd, signal, mode: "delegate" });
			} finally {
				releaseSlots(runningDir, id);
				releaseDescendantSlots(id);
			}
		}

		// A helper that is stopped never runs its own release for the helpers it started (they die
		// with it), so their running slots are released here, found through its spawn records.
		function releaseDescendantSlots(id: string, seen = new Set<string>()): void {
			if (seen.has(id)) return;
			seen.add(id);
			let lines: string[];
			try {
				lines = fs.readFileSync(path.join(teamDir, `log-${id}.jsonl`), "utf8").split("\n");
			} catch {
				return;
			}
			for (const line of lines) {
				let entry: any;
				try {
					entry = JSON.parse(line);
				} catch {
					continue;
				}
				if (entry?.event !== "spawn" || typeof entry.id !== "string") continue;
				releaseSlots(runningDir, entry.id);
				releaseDescendantSlots(entry.id, seen);
			}
		}

		type SpawnRequest = {
			to: string;
			id: string;
			deadlineMs: number;
			task: string;
			toolCallId: string | null; // null for a standing peer, which no tool call started
			cwd: string;
			signal?: AbortSignal;
			mode: SpawnMode;
			// Receives the function that stops this helper with a given status.
			onStart?: (stop: (status: ChildStatus) => void) => void;
		};

		function spawnChild(request: SpawnRequest): Promise<TaskOutcome> {
			const { to, id, deadlineMs, task, toolCallId, cwd, signal, mode } = request;
			const childDepth = depth + 1;
			const rolePlan = plan.agents[to];
			// At max_depth a helper gets its role's leaf form: no delegate and, unless it has
			// message tools, no runtime at all.
			const tail = (childDepth >= maxDepth ? rolePlan.leaf_argv : rolePlan.argv) ?? [];
			const sessionDir = path.join(childrenDir as string, id);
			// "Task from ..." also keeps the prompt from starting with "-" or "@".
			const args = [...command.slice(1), ...tail, "--session-dir", sessionDir, `Task from ${label}:\n${task}`];
			const childEnv: Env = {
				...env,
				HIVE_AGENT: id,
				HIVE_AGENT_PARENT: label,
				HIVE_TEAM_DEPTH: String(childDepth),
				// The helper's own deadline is the one its helpers must end before, so it can still
				// answer after they stop (otherwise it always hits its deadline first).
				HIVE_TEAM_DEADLINE_MS: String(deadlineMs),
				HIVE_TEAM_TOOLCALL: toolCallId ?? undefined, // a peer was started by no tool call
			};
			if (toolCallId === null) delete childEnv.HIVE_TEAM_TOOLCALL;
			fs.mkdirSync(sessionDir, { recursive: true });
			record("spawn", {
				id, role: to, parent: label, parent_tool_call_id: toolCallId, depth: childDepth, mode,
				argv_sha256: createHash("sha256").update(JSON.stringify([command[0], ...args])).digest("hex"),
			});
			const started = Date.now();
			// Not *.jsonl: the adapter reads every .jsonl under children/ as a session file.
			const eventsFd = fs.openSync(path.join(sessionDir, "events.ndjson"), "a");
			const stderrFd = fs.openSync(path.join(sessionDir, "stderr.txt"), "a");

			return new Promise<TaskOutcome>((resolve) => {
				// stdin closed (an open stdin makes Pi wait); its own process group, so a stop
				// reaches every process it started.
				const child = spawn(command[0], args, {
					cwd, env: childEnv as NodeJS.ProcessEnv, stdio: ["ignore", "pipe", "pipe"], detached: true,
				});
				liveChildren.add(child);
				ownChildren.add(child);
				let stopped: ChildStatus | null = null;
				let killTimer: ReturnType<typeof setTimeout> | undefined;
				let turns = 0;
				let sawEnd = false;
				let lastAssistant: any = null;
				let lastText = "";
				let stdoutPending = Buffer.alloc(0); // the trailing partial line, held until its "\n" arrives
				let stderrText = "";
				let loadFailure: string | null = null;
				const usage: Usage = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, cost: 0 };
				let exitCode: number | null = null;
				let exitSignal: string | null = null;
				let finished = false;

				const stop = (status: ChildStatus) => {
					if (stopped || finished) return;
					stopped = status;
					killGroup(child.pid, "SIGTERM");
					killTimer = setTimeout(() => killGroup(child.pid, "SIGKILL"), killGraceMs);
				};
				const deadlineTimer = setTimeout(() => stop("timeout"), Math.max(0, deadlineMs - Date.now()));
				request.onStart?.(stop);
				const onAbort = () => stop("aborted");
				signal?.addEventListener("abort", onAbort, { once: true });
				if (signal?.aborted) onAbort();

				const onEvent = (line: string) => {
					if (!line.trim()) return;
					let event: any;
					try {
						event = JSON.parse(line);
					} catch {
						return;
					}
					if (event.type === "turn_start") {
						turns += 1;
						if (turns > limits.max_turns_per_child) stop("turn_limit");
					} else if (event.type === "message_end" && event.message?.role === "assistant") {
						lastAssistant = event.message;
						const text = messageText(event.message);
						if (text) lastText = text;
						const used = event.message.usage ?? {};
						usage.input += used.input ?? 0;
						usage.output += used.output ?? 0;
						usage.cacheRead += used.cacheRead ?? 0;
						usage.cacheWrite += used.cacheWrite ?? 0;
						usage.cost += used.cost?.total ?? 0;
					} else if (event.type === "agent_end") {
						sawEnd = true;
					}
				};

				// Whole lines only, so message_update can be dropped: each repeats the whole partial
				// message, so they grow quadratically; final messages are in message_end and the session file.
				const onLine = (line: Buffer) => {
					const text = line.toString("utf8");
					if (text.includes('"message_update"') && isMessageUpdate(text)) return;
					fs.writeSync(eventsFd, line);
					onEvent(text);
				};
				child.stdout?.on("data", (chunk: Buffer) => {
					if (finished) return;
					let pending = Buffer.concat([stdoutPending, chunk]);
					for (let end = pending.indexOf(0x0a); end >= 0; end = pending.indexOf(0x0a)) {
						onLine(pending.subarray(0, end + 1));
						pending = pending.subarray(end + 1);
					}
					stdoutPending = Buffer.from(pending);
				});
				child.stderr?.on("data", (chunk: Buffer) => {
					fs.writeSync(stderrFd, chunk);
					stderrText = (stderrText + chunk.toString("utf8")).slice(-STDERR_KEPT_CHARS);
					const match = loadFailure === null ? LOAD_ERROR_LINE.exec(stderrText) : null;
					if (match) loadFailure = match[0];
				});

				const finish = () => {
					if (finished) return;
					finished = true;
					if (stdoutPending.length > 0) onLine(stdoutPending);
					clearTimeout(deadlineTimer);
					if (killTimer) clearTimeout(killTimer);
					if (stopped) killGroup(child.pid, "SIGKILL"); // anything left in its group
					signal?.removeEventListener("abort", onAbort);
					liveChildren.delete(child);
					ownChildren.delete(child);
					fs.closeSync(eventsFd);
					fs.closeSync(stderrFd);

					// The verdict comes from the helper's own events, never its exit code (P8).
					const stopReason: string | null = lastAssistant?.stopReason ?? null;
					let status: ChildStatus;
					let text: string;
					if (stopped === "timeout") {
						status = "timeout";
						text = `stopped at its deadline (child_timeout_s = ${limits.child_timeout_s}, or ` +
							`${DEADLINE_RESERVE_MS / 1000} s before the trial's)`;
					} else if (stopped === "turn_limit") {
						status = "turn_limit";
						text = `stopped after ${limits.max_turns_per_child} turns (max_turns_per_child)`;
					} else if (stopped === "aborted") {
						status = "aborted";
						text = "stopped: the delegate call was aborted";
					} else if (stopped === "terminated_by_entry_end") {
						status = "terminated_by_entry_end";
						text = `stopped: main had finished and the ${peerGraceMs / 1000} s grace period ran out`;
					} else if (loadFailure !== null) {
						status = "load_failed";
						text = `the helper could not load an extension: ${loadFailure}`;
					} else if (!sawEnd) {
						status = "crashed";
						const tail = stderrText.slice(-STDERR_TAIL_CHARS).trim();
						text = `the helper exited with code ${exitCode ?? exitSignal} before finishing` +
							(tail ? `; stderr:\n${tail}` : "");
					} else if (stopReason === "error" || stopReason === "aborted") {
						status = "error";
						text = `the helper's model call failed (${stopReason}): ${lastAssistant?.errorMessage ?? "no message"}`;
					} else {
						status = "completed";
						text = lastText;
					}
					const resultChars = text.length;
					const truncated = resultChars > limits.max_result_chars;
					if (truncated) {
						text = `${text.slice(0, limits.max_result_chars)}\n[truncated by HIVE: ${limits.max_result_chars} of ` +
							`${resultChars} chars shown (max_result_chars)]`;
					}
					const wallMs = Date.now() - started;
					record("end", {
						id, status, stop_reason: stopReason, turns, wall_ms: wallMs, result_chars: resultChars, truncated,
						usage, exit_code: exitCode, signal: exitSignal,
					});
					resolve({ to, id, status, text, turns, wall_ms: wallMs, truncated });
				};

				child.on("error", (error: Error) => {
					stderrText += `\n${error.message}`;
					finish();
				});
				child.on("exit", (code: number | null, sig: string | null) => {
					exitCode = code;
					exitSignal = sig;
					setTimeout(finish, PIPE_DRAIN_MS).unref();
				});
				child.on("close", finish);
			});
		}

		// While a helper waits for its own helpers it calls no model, so it gives back its
		// running slot and takes one again afterwards; otherwise a chain deeper than
		// max_concurrent would wait on itself until the deadline.
		// Pi runs one message's tool calls at once, so several delegate calls can overlap: the slot
		// is given back by the first and taken again only after the last. Taking it again stops
		// as soon as another call lends it once more.
		let lends = 0;
		async function withRunningSlotLent<T>(work: () => Promise<T>, signal?: AbortSignal): Promise<T> {
			if (label === ENTRY_AGENT) return work();
			lends += 1;
			if (lends === 1) releaseSlots(runningDir, label);
			try {
				return await work();
			} finally {
				lends -= 1;
				while (lends === 0 && claimSlot(runningDir, limits.max_concurrent, label) === null) {
					if (signal?.aborted || Date.now() + pollMs >= trialDeadlineMs) break;
					await sleep(pollMs);
				}
			}
		}

		if (self.delegates.length > 0 && depth >= maxDepth) {
			record("refused", { reason: `depth ${depth} is at max_depth ${maxDepth}: delegate is not registered` });
		}

		if (self.delegates.length > 0 && depth < maxDepth) {
			const targets = self.delegates
				.map((name) => `- ${name}: ${plan.agents[name]?.description ?? ""}`)
				.join("\n");
			pi.registerTool({
				name: "delegate",
				label: "Delegate",
				description:
					"Hand tasks to helper agents. Each task starts a fresh helper of the named role in the same working " +
					"directory; the tasks of one call run at the same time. Each helper's final answer comes back as a " +
					`block headed "## <role> (<id>) [<status>]". Roles:\n${targets}`,
				parameters: {
					type: "object",
					properties: {
						tasks: {
							type: "array",
							minItems: 1,
							maxItems: limits.max_fanout,
							items: {
								type: "object",
								properties: {
									to: { type: "string", enum: self.delegates },
									task: { type: "string", minLength: 1 },
								},
								required: ["to", "task"],
								additionalProperties: false,
							},
						},
					},
					required: ["tasks"],
					additionalProperties: false,
				},
				async execute(toolCallId: string, params: any, signal: AbortSignal | undefined, _onUpdate: unknown, ctx: any) {
					const tasks: { to: string; task: string }[] = Array.isArray(params?.tasks) ? params.tasks : [];
					// The schema says all of this already; a model can still send something else.
					if (tasks.length < 1 || tasks.length > limits.max_fanout) {
						throw new Error(refuse(`${tasks.length} tasks in one call; max_fanout = ${limits.max_fanout}`).text);
					}
					for (const item of tasks) {
						if (!self.delegates.includes(item?.to)) {
							const known = self.delegates.join(", ");
							throw new Error(refuse(`'${item?.to}' is not a role this agent delegates to (${known})`).text);
						}
						if (typeof item.task !== "string" || item.task.length === 0) {
							throw new Error(refuse("every task needs non-empty text", item.to).text);
						}
					}
					const cwd: string = ctx?.cwd ?? process.cwd();
					const outcomes = await withRunningSlotLent(
						() => Promise.all(tasks.map((item) => runChild(item.to, item.task, toolCallId, cwd, signal))),
						signal,
					);
					const text = outcomes.map((o) => `## ${o.to} (${o.id ?? "-"}) [${o.status}]\n${o.text}`).join("\n\n");
					// A helper's failure is a result the caller can act on (D11); the call itself is an
					// error result only when no helper finished.
					if (outcomes.every((o) => o.status !== "completed")) throw new Error(text);
					const agents = outcomes.map(({ id, to, status, turns, wall_ms, truncated }) => ({
						id, role: to, status, turns, wall_ms, truncated,
					}));
					return { content: [{ type: "text", text }], details: { agents } };
				},
			});
		}

		// ---- Mailboxes (step 8) ----

		const boxOf = (to: string) => path.join(mailboxDir, to);
		let sentCount = 0;

		// Why a message to `to` can't be delivered, or null if it can.
		function undeliverable(to: string): string | null {
			if (fs.existsSync(stopFile)) return "the team has stopped";
			if (fs.existsSync(path.join(boxOf(to), CLOSED_MARKER))) return "it has finished";
			return null;
		}

		// Writes one message into `to`'s mailbox: a temp file, then a hard link to its final name,
		// which never replaces another message and is never seen half-written.
		function deliver(to: string, text: string): void {
			const box = boxOf(to);
			fs.mkdirSync(box, { recursive: true });
			const message: Message = { from: address, from_id: label, to, text, time: new Date().toISOString() };
			const temp = path.join(box, `.tmp-${process.pid}-${label}-${sentCount}`);
			fs.writeFileSync(temp, JSON.stringify(message));
			try {
				for (;;) {
					sentCount += 1;
					const seq = `${String(Date.now()).padStart(15, "0")}-${String(sentCount % 1_000_000).padStart(6, "0")}`;
					try {
						fs.linkSync(temp, path.join(box, `${seq}-${address}.json`));
						return;
					} catch (error: any) {
						if (error?.code !== "EEXIST") throw error;
					}
				}
			} finally {
				fs.rmSync(temp, { force: true });
			}
		}

		// Takes every message waiting for this agent, oldest first, and moves it to read/, so the
		// trace keeps every message.
		function takeMessages(): Message[] {
			const box = boxOf(address);
			let names: string[];
			try {
				names = fs.readdirSync(box).filter((name) => MESSAGE_FILE.test(name)).sort();
			} catch {
				return [];
			}
			const taken: Message[] = [];
			const readDir = path.join(box, "read");
			for (const name of names) {
				const file = path.join(box, name);
				try {
					const message = JSON.parse(fs.readFileSync(file, "utf8")) as Message;
					fs.mkdirSync(readDir, { recursive: true });
					fs.renameSync(file, path.join(readDir, name));
					taken.push(message);
				} catch {
					// Unreadable or taken already: skip it.
				}
			}
			return taken;
		}

		const formatMessage = (message: Message) => `## from ${message.from} (${message.from_id})\n${message.text}`;

		if (self.peers.length > 0) {
			pi.registerTool({
				name: "send_message",
				label: "Send message",
				description: `Send a message to a peer (${self.peers.join(", ")}) or to "${BROADCAST_ADDRESS}" (every peer). ` +
					"Returns at once; the peer sees it the next time it calls read_messages.",
				parameters: {
					type: "object",
					properties: {
						to: { type: "string", enum: [...self.peers, BROADCAST_ADDRESS] },
						text: { type: "string", minLength: 1 },
					},
					required: ["to", "text"],
					additionalProperties: false,
				},
				async execute(_toolCallId: string, params: any) {
					const to = params?.to;
					const text = params?.text;
					if (to !== BROADCAST_ADDRESS && !self.peers.includes(to)) {
						const known = [...self.peers, BROADCAST_ADDRESS].join(", ");
						throw new Error(refuse(`'${to}' is not a peer of this agent (${known})`).text);
					}
					if (typeof text !== "string" || text.length === 0) throw new Error(refuse("a message needs non-empty text").text);
					const targets = to === BROADCAST_ADDRESS ? self.peers : [to];
					const queued: string[] = [];
					const dropped: { to: string; why: string }[] = [];
					for (const target of targets) {
						const why = undeliverable(target);
						if (why === null) {
							deliver(target, text);
							record("message", { from: label, to: target, chars: text.length });
							queued.push(target);
						} else {
							record("message_dropped", { from: label, to: target });
							dropped.push({ to: target, why });
						}
					}
					const parts = [
						...(queued.length ? [`queued for ${queued.join(", ")}`] : []),
						...dropped.map(({ to: target, why }) => `dropped for ${target}: ${why}`),
					];
					return { content: [{ type: "text", text: parts.join("; ") }], details: { queued, dropped: dropped.map((d) => d.to) } };
				},
			});
			pi.registerTool({
				name: "read_messages",
				label: "Read messages",
				description:
					`Wait up to wait_s seconds (at most ${limits.read_wait_max_s}) for messages from your peers and return ` +
					"them, oldest first; \"none\" if none arrived. Waiting costs nothing. \"terminate: true\" means main " +
					"has finished and the team is done.",
				parameters: {
					type: "object",
					properties: {
						wait_s: { type: "integer", minimum: 0, maximum: limits.read_wait_max_s },
					},
					required: ["wait_s"],
					additionalProperties: false,
				},
				async execute(_toolCallId: string, params: any, signal: AbortSignal | undefined) {
					const asked = Number(params?.wait_s);
					const waitS = Number.isFinite(asked) ? Math.min(Math.max(asked, 0), limits.read_wait_max_s) : 0;
					const until = Date.now() + waitS * 1000;
					// The wait happens here, polling the filesystem, not in the model.
					for (;;) {
						const messages = takeMessages();
						const terminate = fs.existsSync(stopFile);
						if (messages.length > 0 || terminate || Date.now() >= until || signal?.aborted) {
							const blocks = messages.map(formatMessage);
							if (terminate) blocks.push(TERMINATE_TEXT);
							const text = blocks.length ? blocks.join("\n\n") : "none";
							return { content: [{ type: "text", text }], details: { messages: messages.length, terminate } };
						}
						await sleep(Math.min(pollMs, Math.max(0, until - Date.now())));
					}
				},
			});
		}

		// ---- Standing peers, started and stopped by main (step 8) ----

		if (label === ENTRY_AGENT && self.peers.length > 0) {
			// Every role with a message edge is a standing peer, whether or not it talks to main.
			const standing = Object.keys(plan.agents)
				.filter((name) => name !== ENTRY_AGENT && (plan.agents[name].peers ?? []).length > 0)
				.sort();
			const peerRuns: Promise<TaskOutcome>[] = [];
			const peerStops = new Map<string, (status: ChildStatus) => void>();
			let peersStarted = false;

			async function startPeer(peerRole: string, prompt: string, cwd: string): Promise<TaskOutcome> {
				const deadlineMs = Math.min(trialDeadlineMs - DEADLINE_RESERVE_MS, Date.now() + limits.child_timeout_s * 1000);
				if (deadlineMs <= Date.now()) return refuse("the trial deadline is too close to start a peer", peerRole);
				const slot = claimSlot(slotsDir, limits.max_agents_total, peerRole);
				if (slot === null) return refuse(`agent limit reached (max_agents_total = ${limits.max_agents_total})`, peerRole);
				const id = `${peerRole}-${slot}`;
				fs.writeFileSync(path.join(slotsDir, String(slot)), id);
				if (!(await waitForRunningSlot(id, deadlineMs))) {
					fs.rmSync(path.join(slotsDir, String(slot)), { force: true });
					return refuse(`the deadline arrived before a running slot freed (max_concurrent = ${limits.max_concurrent})`, peerRole);
				}
				const task = `${peerIntro(id, peerRole, plan.agents[peerRole].peers)}\n\n${prompt}`;
				try {
					return await spawnChild({
						to: peerRole, id, deadlineMs, task, toolCallId: null, cwd, mode: "peer",
						onStart: (stop) => peerStops.set(id, stop),
					});
				} finally {
					releaseSlots(runningDir, id);
					releaseDescendantSlots(id);
					peerStops.delete(id);
					// Nobody reads this peer's mailbox any more.
					fs.mkdirSync(boxOf(peerRole), { recursive: true });
					fs.writeFileSync(path.join(boxOf(peerRole), CLOSED_MARKER), id);
				}
			}

			function writeStop(reason: string): void {
				fs.mkdirSync(teamDir, { recursive: true });
				try {
					fs.writeFileSync(stopFile, JSON.stringify({ by: label, reason, time: new Date().toISOString() }), { flag: "wx" });
				} catch (error: any) {
					if (error?.code === "EEXIST") return;
					throw error;
				}
				record("stop", { reason });
			}

			pi.on?.("before_agent_start", (event: any, ctx: any) => {
				if (peersStarted) return;
				peersStarted = true;
				const prompt = typeof event?.prompt === "string" ? event.prompt : "";
				const cwd: string = ctx?.cwd ?? process.cwd();
				for (const peerRole of standing) peerRuns.push(startPeer(peerRole, prompt, cwd));
			});

			pi.on?.("agent_end", (event: any) => {
				// Pi retries a run whose last message failed with a retryable error, so that
				// agent_end is not the end; session_shutdown writes STOP in any case.
				const messages: any[] = Array.isArray(event?.messages) ? event.messages : [];
				const last = [...messages].reverse().find((message) => message?.role === "assistant");
				if (last?.stopReason === "error") return;
				writeStop("agent_end");
			});

			pi.on?.("session_shutdown", async () => {
				const started = Date.now();
				writeStop("session_shutdown");
				const allDone = Promise.all(peerRuns);
				await Promise.race([allDone, sleepUnref(peerGraceMs)]);
				for (const stop of peerStops.values()) stop("terminated_by_entry_end");
				await Promise.race([allDone, sleepUnref(killGraceMs + PIPE_DRAIN_MS + 1_000)]);
				killOwnChildren();
				// Main had answered before this wait, which still counts in the trial's wall clock:
				// recorded so latency can be read with and without it.
				record("shutdown", { waited_ms: Date.now() - started });
			});
		} else {
			pi.on?.("session_shutdown", killOwnChildren);
		}
	};
}

// What Pi loads: the real environment, and this process's own node and cli as the binary.
export default function (pi: any) {
	createTeamRuntime({ env: process.env, command: [process.execPath, process.argv[1]] })(pi);
}
