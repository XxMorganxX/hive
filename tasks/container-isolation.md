# Container isolation for trials, with egress limited to the model gateway

Idea 4 of [harness2-adoptions.md](harness2-adoptions.md) §4. That file's Decisions hold the settled defaults; this is the working log for building it.

## Goal

With `[execution] backend = "docker"`:

- every trial's agent process runs in its own container. It sees only the trial workdir and trace dir (read-write) and the files the adapter already passes explicitly (read-only). No repo, no suite data, no hidden tests, no user home. It runs as non-root, is removed after the run, and a timeout kills the container itself;
- the container's only network path is the controller's model gateway. External DNS and every other destination fail. The provider key never enters a container;
- denied egress is recorded on the trial, flagged and counted, not errored;
- `python_functions` runs agent-written code against its hidden cases in a separate `--network none` container that only it sees;
- images are built from Dockerfiles in the repo at pinned versions; the adapter checks the image matches its pin, and `run_meta.json` records image ids.

With `backend = "host"` (the default), behavior is byte-for-byte today's, plus a warning and a recorded label when a non-scripted agent runs unisolated.

## Approach

### Shape

- **One entry point.** `hive.sandbox.open_backend(config, gateway)` is the only place that reads `[execution] backend`. Host yields `None`; docker yields a `DockerBackend`. The loop and `hive eval` both call it and pass the result to `evaluate(..., sandbox=...)`.
- **The backend knows nothing framework-specific.** It runs a `ContainerRun`: image, argv, cwd, env, mounts, stdin, timeout. Adapters keep their native knowledge: which argv, which files to mount, which image. Each adapter's host code path is untouched; the docker path is a separate branch taken only when it was given a sandbox.
- **Same-path mounts.** Every mount appears inside the container at its host absolute path. Argv, run specs, Pi's flags and session files then read the same in both backends, and no adapter has to translate paths. The cost: the container learns the *names* of those paths (e.g. the run directory's location), never the content around them.
- **Mirrors the gateway's grant pattern.** `evaluate` opens a per-trial sandbox next to the gateway grant, passes it to `agent.run(..., sandbox=...)`, and always closes it. Closing returns the trial's egress record, through the controller, never through a file the agent could write.

### Network

Per trial:

1. `docker network create --internal hive-<trial>`: no route out, and Docker's embedded DNS answers only names on the network.
2. An **egress sidecar** (`hive/sandbox/egress.py`, stdlib, in the pinned Python base image) on the default bridge network, then connected to the trial network under the alias `hive-egress`. It serves two ports:
   - a **relay**: a TCP pipe whose only destination is the gateway at `host.docker.internal:<gateway port>`;
   - a **deny-and-log proxy**: every HTTP request or CONNECT gets 403, and its target is printed as one JSON line.
3. The agent container joins only the trial network. Its endpoint's `base_url` is rewritten to `http://hive-egress:<relay port>/v1`, `NO_PROXY` names the sidecar, and `HTTP(S)_PROXY`/`ALL_PROXY` point at the proxy.
4. On close: kill the agent container, read the sidecar's log, remove the sidecar and the network.

Why per trial rather than one per run: concurrent trials can't reach each other, and every denied line belongs to one trial without attributing by source IP.

### Verifier

`python_functions` gains an optional `use_sandbox(sandbox)`. `evaluate` calls it when it's given a sandbox and the suite has the method. The suite then runs its hidden-case runner with `docker run --network none`, mounting only the solution copy (rw), the runner and that task's `cases.json` (ro). The `Suite` contract doesn't change; a suite that runs no agent code (exact_answer) ignores the backend.

### Images

`hive/sandbox/images.py` is the single source of truth for every image: tag, base image digest, Dockerfile, build-context files, framework version. `scripts/build-images.sh` (→ `python -m hive.sandbox.build`) stages exactly those files and labels the image with a hash of them. At build time an adapter asks the backend to check the image (the label hash must match the repo's files) and runs its own version check inside the image. The backend records every image id it checked, and `run_meta.json` gets them.

## Decisions

- 2026-10-20: **Our own small Docker backend, not Harbor's `BaseEnvironment`.** Harbor's environments have `network_mode = public | allowlist | no-network` and a `separate` verifier mode, which is the policy we want. But they come with Harbor's dependency tree into a controller that is stdlib-only, they copy files in and out rather than mounting the trial's own directories, and our notes found no record of denied attempts. We borrow the vocabulary instead: the agent gets an allowlist of one (the gateway), and the verifier gets `separate` plus `no-network`. A Harbor *suite* can still come later behind the `Suite` contract (P5).
- 2026-10-20: **Relay sidecar, not a reachable gateway bind.** An `--internal` network can't reach the host at all, so something must sit on both networks. Observed on Docker Desktop 29.7.2 (macOS, arm64): a container on the default bridge reaches a host server bound to `127.0.0.1` via `host.docker.internal`, and the connection arrives from `127.0.0.1`. So the gateway keeps its loopback bind and is never exposed on the LAN. On a Linux engine, `host.docker.internal` needs `--add-host host.docker.internal:host-gateway` and a gateway bound on the bridge address; that's an open question, not done.
- 2026-10-20: **Observed on an `--internal` network:** `getaddrinfo("example.com")` and `getaddrinfo("host.docker.internal")` both fail ("Temporary failure in name resolution"), and `connect(1.1.1.1:80)` fails with "Network is unreachable". So DNS needs no extra blocking.
- 2026-10-20: **The token stays a per-trial gateway token.** The sidecar gets only the gateway's port. The key stays in the controller process, as before.
- 2026-10-20: **Denied egress is recorded, not errored** (settled in harness2-adoptions.md). `TrialOutcome.egress` holds the attempt count and distinct targets; `trial_dir/egress.json` has the lines; the report and `summary.json` count trials with denied egress.
- 2026-10-20: **Detection limit.** Only clients that honor the proxy variables are logged (curl, wget, Python's urllib/requests/httpx, Node with `NODE_USE_ENV_PROXY=1`). A raw socket, or a client that ignores the variables, is blocked by the network but leaves no line.
- 2026-10-20: **Sandbox setup failure raises, not a trial outcome.** If Docker can't create the network or start the sidecar, `SandboxError` aborts the evaluation, like an adapter that can't build. Counting it as an errored trial would score infrastructure as candidate failure in selection (P8).
- 2026-10-20: **Timeouts get a fixed start allowance** (`CONTAINER_START_ALLOWANCE_S`), so a slow container start isn't charged to the agent or the solution.
- 2026-10-20: **Container hardening:** `--user <host uid>:<host gid>` (never 0), `--cap-drop ALL`, `--security-opt no-new-privileges`, read-only root filesystem with a tmpfs `/tmp`, `--pids-limit` and a memory cap, and `--init` so PID 1 reaps and forwards signals.
- 2026-10-20: **Adapters get the backend at build and a trial sandbox at run, as keywords passed only when set** (the pattern `endpoint` already uses). The alternatives were a thread-local "current trial" (implicit) or an adapter-owned per-trial setup (then the egress record would come back through a file the agent can write). Both rejected.
- 2026-10-20: **Every path a container is given is resolved.** Found while probing: `tempfile.mkdtemp` returns `/var/folders/...`, but the mount lands at `/private/var/folders/...` (macOS symlink), so Pi saw no agent dir and reported "No API key found". Adapters resolve the workdir, trace dir, agent dir and runner paths on the container path only; the host path is untouched.
- 2026-10-20: **Streams the verdict depends on live outside every mount.** Pi's stdout and the verifier's result line go to temp files the container can't see, then into the trace, so code in the container can't rewrite them after the fact. The Python runners keep their result.json in the trace dir, as on the host, since the runner shares a process with candidate code anyway.
- 2026-10-20: **The Python runners pass the proxy variables to shell commands.** Their shells got only PATH/HOME/LANG, so a `curl` from the agent's shell would be blocked but never logged. On the host the adapter's environment holds no proxy variables, so nothing changes there.
- 2026-10-20: **Mount floor in the backend.** `/`, the home dir, the repo (or anything containing them), any directory of the `hive` package, and, outside verifiers, any suite file are refused. It's a floor under each adapter's own mount choice, so an adapter bug can't expose hidden tests.
- 2026-10-20: **Docker tests are deselected by default** (`addopts = "-m 'not docker'"`), so `uv run pytest -q` stays fast and Docker-free even on a machine that has Docker. `uv run pytest -m docker` runs them; each also skips cleanly when Docker or an image is missing.
- 2026-10-20: **The Pi image pins every npm package** with a committed `package-lock.json`, generated in the pinned Node base image. Pi's own dependencies use caret ranges, so a bare `npm install -g` could drift. apt packages (ripgrep, fd-find, python3, git, curl) are not version-pinned; the base image digest bounds them.

## Progress log

- 2026-10-20: Read §4, the principles, the research notes and the run paths. Probed Docker Desktop's networking (Decisions above). Wrote this spec.
- 2026-10-20: Baseline in this worktree: 1255 passed, 1 failed with `-x` (stopped there). The failure is `tests/test_pi_reference.py`: the vendored Pi reference's `types/*/dist/` files are gitignored by the repo-wide `dist/` rule, so the snapshot commit this worktree came from doesn't have them. Not caused by this work; flagged for the main tree, where anyone cloning would hit it too.
- 2026-10-20: Built `hive/sandbox/` (images, docker backend, egress sidecar, build script) test-first; `tests/test_sandbox.py` covers argv, mounts, network wiring, log parsing and image checks without Docker. Generated `docker/pi/package-lock.json` in the pinned Node base. Built `hive-pi:0.75.3` (805 MB), `hive-deepagents:0.7.28` (597 MB), `hive-strands:1.61.1` (535 MB).
- 2026-10-20: Wired `[execution] backend` through config, `evaluate`, the loop and `hive eval`. Host runs write exactly the outcome and report files they wrote before (no `egress` keys); run_meta.json and summary.json gain an `execution` record.
- 2026-10-20: Pi in a container, end to end through the real gateway and a fake upstream: 1.2 s per trial including network and sidecar setup. Then the verifier container for `python_functions`, then Deep Agents and Strands (their scripted providers run the real framework in the image at $0).
- 2026-10-20: The real-run experiments set `backend = "docker"`; the dry runs set `"host"` explicitly. Docs updated: principles P7, §5.2, §8, §9 (two items checked: both are guarded by `tests/test_sandbox_docker.py` and the mount floor), README, CLAUDE.md's planned-work row removed.
- 2026-10-20: Verified (observed). Default suite: 1829 passed, 7 failed, 19 deselected; all 7 failures are the missing vendored `dist/` reference files (`test_pi_reference.py`, `test_pi_surface.py`), and the same 7 fail on an untouched export of the snapshot commit. `uv run pytest -m docker`: 19 passed, no containers or networks left behind. Both dry runs complete on the host backend, labelled `{"backend": "host", "isolated": false}`. Manual adversarial run in a trial container: curl via proxy → 403, logged as `CONNECT example.com:443`; curl with `--noproxy` → "Could not resolve host"; urllib → 403, logged; `getent hosts example.com` and `host.docker.internal` → rc 2; TCP to 1.1.1.1 → "Network is unreachable"; gateway through the relay → 401 with a wrong token, 200 with the trial's; the repo root shows only the mounted `experience/` path, and the hidden cases don't exist; root filesystem read-only; a 3 s timeout stopped the container (13 s including the start allowance) and left no container behind.
- 2026-10-20: The orchestrator copied the missing vendored `dist/` files into this worktree. Full default suite re-run: 1836 passed, 19 deselected (the docker tests).
- 2026-10-20: No `OPENAI_API_KEY` in the environment, so no real containerized Pi trial was run. The first real run should be `uv run hive eval experiments/pi-exact-answer.toml --trials 1` on a small slice.

## Open questions

- Linux engines: gateway bind and `host-gateway` (see Decisions).
- Raw-socket attempts aren't logged. A packet log on the sidecar would need `NET_ADMIN`; not worth it yet.
- A container learns the absolute paths of its mounts (the run directory's location). Mounting at neutral paths (`/trial/workdir`) would hide them, but every adapter would then have to translate paths in argv, run specs and traces. Same-path mounts were chosen to keep adapters unchanged; revisit if path names ever matter.
- The `python_functions` runner still isn't a sandbox *inside* its container: a solution could find the result stream in memory and write a forged line. The container stops it reaching anything else (no network, only its own grading copy writable), but not lying about its own score. Same as before; a fix would run the cases in a child process the solution can't reach.
- Container start adds about a second per trial; at `concurrency = 4` Docker Desktop handled 12 simultaneous internal networks in a probe. Larger concurrency may need a dedicated address pool.

## Out of scope

- A Harbor suite and Harbor execution backend.
- Running the overseer in a container. It already runs with tool limits and no Bash (§5.4).
- Image registries and remote builders: images are built locally.
