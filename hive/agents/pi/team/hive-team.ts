// HIVE's team runtime for Pi (tasks/pi-team-topologies.md §3 Runtime).
//
// HIVE's own code, not a candidate's: the adapter passes it with `-e` to every agent of a team
// that has team tools, and mounts it read-only as a single file in a container (D5). It imports
// only `node:*`, because the trial has no node_modules of its own.
//
// It reads the plan the adapter compiled (HIVE_TEAM, JSON), its own label (HIVE_AGENT: "main",
// or "<role>-<n>" for a helper) and its depth below main (HIVE_TEAM_DEPTH), and registers only
// the team tools its edges allow. At max_depth it registers no `delegate`.
//
// STUB (step 5): the tools are registered with their schemas so the plan, the argv and the
// load path can be tested end to end, but calling one returns an error result. Spawning
// helpers is step 6; mailboxes and standing peers are step 8.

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

const ENTRY_AGENT = "main";
const BROADCAST_ADDRESS = "all";

function readPlan(): TeamPlan {
	const raw = process.env.HIVE_TEAM;
	if (!raw) throw new Error("hive-team: HIVE_TEAM is not set; HIVE's team runtime runs only in a HIVE team trial");
	const plan = JSON.parse(raw) as TeamPlan;
	if (plan.schema !== 1) throw new Error(`hive-team: unsupported plan schema ${plan.schema}`);
	return plan;
}

// "main" is main; a helper's label is "<role>-<n>" and role names never hold "-".
function roleOf(label: string): string {
	return label === ENTRY_AGENT ? ENTRY_AGENT : label.split("-")[0];
}

function notYet(tool: string): never {
	throw new Error(`hive-team: '${tool}' is not available in this build of HIVE's team runtime`);
}

export default function (pi: any) {
	const plan = readPlan();
	const label = process.env.HIVE_AGENT ?? "";
	const role = roleOf(label);
	const self = plan.agents[role];
	if (!self) throw new Error(`hive-team: agent '${label}' has no role '${role}' in the team plan`);
	const depth = Number(process.env.HIVE_TEAM_DEPTH ?? "0");
	const maxDepth = plan.limits.max_depth;

	if (self.delegates.length > 0 && depth < maxDepth) {
		const targets = self.delegates
			.map((name) => `- ${name}: ${plan.agents[name]?.description ?? ""}`)
			.join("\n");
		pi.registerTool({
			name: "delegate",
			label: "Delegate",
			description:
				"Hand tasks to helper agents. Each task starts a fresh helper of the named role; its final answer " +
				`comes back as this tool's result. Roles:\n${targets}`,
			parameters: {
				type: "object",
				properties: {
					tasks: {
						type: "array",
						minItems: 1,
						maxItems: plan.limits.max_fanout,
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
			async execute() {
				notYet("delegate");
			},
		});
	}

	if (self.peers.length > 0) {
		pi.registerTool({
			name: "send_message",
			label: "Send message",
			description: `Send a message to a peer (${self.peers.join(", ")}) or to "${BROADCAST_ADDRESS}". Returns at once.`,
			parameters: {
				type: "object",
				properties: {
					to: { type: "string", enum: [...self.peers, BROADCAST_ADDRESS] },
					text: { type: "string", minLength: 1 },
				},
				required: ["to", "text"],
				additionalProperties: false,
			},
			async execute() {
				notYet("send_message");
			},
		});
		pi.registerTool({
			name: "read_messages",
			label: "Read messages",
			description:
				"Wait up to wait_s seconds for messages from your peers and return them; \"none\" if none arrived.",
			parameters: {
				type: "object",
				properties: {
					wait_s: { type: "integer", minimum: 0, maximum: plan.limits.read_wait_max_s },
				},
				required: ["wait_s"],
				additionalProperties: false,
			},
			async execute() {
				notYet("read_messages");
			},
		});
	}
}
