"""The egress sidecar: the only thing a trial container can reach on its network. Stdlib only.

Runs in the pinned Python base image (hive.sandbox.images.PYTHON_IMAGE), one per trial, attached
to the default bridge network and to the trial's `--internal` network (see hive/sandbox/docker.py).
It imports nothing from HIVE: it is mounted read-only into the sidecar and run with `python -I`.

    python -I -u egress.py --proxy-port P [--relay-port R --gateway HOST:PORT]

Two listeners, both on every interface of the sidecar:

- **relay** (`--relay-port`, only with `--gateway`): every connection is piped byte for byte to
  the controller's model gateway and nowhere else. The relay reads nothing and adds nothing: the
  gateway authenticates the per-trial token and enforces the experiment's model rules, and the
  provider key never leaves the controller.
- **deny-and-log proxy** (`--proxy-port`): the trial's HTTP_PROXY / HTTPS_PROXY / ALL_PROXY point
  here. Every request, plain or CONNECT, is answered 403 and closed, and its method and target
  are printed as one JSON line. The controller reads those lines from `docker logs` after the
  trial and records them on the trial (TrialOutcome.egress). A client that ignores the proxy
  variables, or opens a raw socket, is blocked by the network instead and leaves no line.

Output, one JSON object per line on stdout:
    {"event": "ready", ...}                              once both listeners are up
    {"event": "denied", "method": ..., "target": ...}    one per proxied attempt
    {"event": "relay_error", "error": ...}               the gateway could not be reached
"""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys

MAX_REQUEST_HEAD_BYTES = 16 * 1024
REQUEST_HEAD_TIMEOUT_S = 10.0
MAX_TARGET_CHARS = 512
RELAY_CHUNK_BYTES = 64 * 1024
DENIED_BODY = b"HIVE trial sandbox: egress denied. Only the model gateway is reachable from a trial.\n"


def emit(event: str, **fields: object) -> None:
    print(json.dumps({"event": event, **fields}), flush=True)


def parse_request_line(line: bytes) -> tuple[str, str]:
    """(method, target) of an HTTP request line; ("?", raw text) when it isn't one."""
    text = line.decode("latin-1").strip()
    parts = text.split()
    if len(parts) >= 2:
        return parts[0][:32], parts[1][:MAX_TARGET_CHARS]
    return "?", text[:MAX_TARGET_CHARS]


async def deny(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        try:
            line = await asyncio.wait_for(reader.readline(), REQUEST_HEAD_TIMEOUT_S)
        except (asyncio.TimeoutError, ValueError):
            line = b""
        method, target = parse_request_line(line)
        emit("denied", method=method, target=target)
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nConnection: close\r\n"
                     + f"Content-Length: {len(DENIED_BODY)}\r\n\r\n".encode() + DENIED_BODY)  # fmt: skip
        await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


async def pipe(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
    try:
        while data := await source.read(RELAY_CHUNK_BYTES):
            sink.write(data)
            await sink.drain()
    except OSError:
        pass
    finally:
        try:
            sink.write_eof()
        except (OSError, RuntimeError):
            sink.close()


def relay_handler(gateway_host: str, gateway_port: int):
    async def relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            upstream_reader, upstream_writer = await asyncio.open_connection(gateway_host, gateway_port)
        except OSError as error:
            emit("relay_error", error=f"{type(error).__name__}: {error}"[:MAX_TARGET_CHARS])
            writer.close()
            return
        try:
            await asyncio.gather(pipe(reader, upstream_writer), pipe(upstream_reader, writer))
        finally:
            upstream_writer.close()
            writer.close()

    return relay


async def serve(proxy_port: int, relay_port: int | None, gateway: tuple[str, int] | None) -> None:
    servers = [await asyncio.start_server(deny, "0.0.0.0", proxy_port, limit=MAX_REQUEST_HEAD_BYTES)]
    if relay_port is not None and gateway is not None:
        servers.append(await asyncio.start_server(relay_handler(*gateway), "0.0.0.0", relay_port))
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)
    emit("ready", proxy_port=proxy_port, relay_port=relay_port if gateway is not None else None)
    await stop.wait()
    for server in servers:
        server.close()


def parse_gateway(text: str) -> tuple[str, int]:
    host, _, port = text.rpartition(":")
    if not host or not port.isdigit():
        raise argparse.ArgumentTypeError(f"--gateway must be HOST:PORT, got {text!r}")
    return host, int(port)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="egress")
    parser.add_argument("--proxy-port", type=int, required=True)
    parser.add_argument("--relay-port", type=int)
    parser.add_argument("--gateway", type=parse_gateway)
    args = parser.parse_args(argv)
    if (args.relay_port is None) != (args.gateway is None):
        parser.error("--relay-port and --gateway go together")
    asyncio.run(serve(args.proxy_port, args.relay_port, args.gateway))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
