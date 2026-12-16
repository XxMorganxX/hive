"""A stand-in for the OpenAI API, so gateway tests never touch the network.

`FakeOpenAIUpstream` is a local HTTP server on 127.0.0.1 that records every request it
receives (method, path, headers, body), so a test can check which key and which token
reached the provider, and replies with canned OpenAI-shaped responses:

- chat completions, non-streaming and streaming (the `include_usage` final chunk, with empty
  `choices`, is sent only when the request asked for it, as the real API does);
- responses, non-streaming and streaming (response.created, output_text deltas,
  response.completed carrying the usage).

A scenario changes the reply. It is set for the whole server (`upstream.scenario = "quota"`)
or for one request, by putting `scenario=NAME` anywhere in the request body (e.g. in the
prompt), which lets concurrent requests and real SDK clients pick their own:

    ok            the normal reply for the path and the "stream" flag
    other_model   as ok, but reports OTHER_MODEL instead of the requested model
    quota         429 insufficient_quota
    rate_limit    429 rate_limit_exceeded
    server_error  500 with an OpenAI error body whose code is null
    slow_stream   as ok, with SLOW_DELAY_S between streamed events
    hang          sleeps `hang_s` before replying (to trip the gateway's upstream timeout)
    echo_auth     401 whose message repeats the Authorization header it received
    no_usage      as ok, but the provider reports no usage at all
    incomplete    responses stream that ends in response.incomplete (still carrying usage)

Canned usage: CHAT_USAGE and RESPONSES_USAGE, so tests can compute the expected ledger.

Scripted replies drive a real agent through a run without a model: `upstream.script(...)`
queues `ScriptedReply`s (text, tool calls, or both), and each successful reply takes the
first queued one whose `when` text appears in the request body (or that has no `when`), in
the shape of the path and stream flag. With nothing left that matches, the reply is the
default REPLY_TEXT. Error scenarios consume nothing.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

SNAPSHOT_SUFFIX = "-2025-08-07"
OTHER_MODEL = "gpt-4o-2024-08-06"
REPLY_TEXT = "Hello world"
SLOW_DELAY_S = 0.25

CHAT_USAGE = {
    "prompt_tokens": 1000,
    "completion_tokens": 300,
    "total_tokens": 1300,
    "prompt_tokens_details": {"cached_tokens": 200, "audio_tokens": 0},
    "completion_tokens_details": {"reasoning_tokens": 100, "audio_tokens": 0},
}
RESPONSES_USAGE = {
    "input_tokens": 1200,
    "input_tokens_details": {"cached_tokens": 400},
    "output_tokens": 500,
    "output_tokens_details": {"reasoning_tokens": 200},
    "total_tokens": 1700,
}

_SCENARIO_MARKER = re.compile(rb"scenario=([a-z_]+)")


@dataclass
class ReceivedRequest:
    method: str
    path: str
    headers: dict[str, str]  # lower-cased names
    body: bytes
    json: Any = None
    finished: threading.Event = field(default_factory=threading.Event)  # set once the reply was fully written


@dataclass(frozen=True)
class ScriptedReply:
    """One model reply: optional assistant text, then tool calls as (name, arguments)."""

    text: str | None = None
    tool_calls: tuple[tuple[str, dict[str, Any]], ...] = ()
    when: str | None = None  # served only to a request whose body contains this text


DEFAULT_REPLY = ScriptedReply(text=REPLY_TEXT)


class FakeOpenAIUpstream:
    def __init__(self, *, scenario: str = "ok", hang_s: float = 3.0) -> None:
        self.scenario = scenario
        self.hang_s = hang_s
        self.requests: list[ReceivedRequest] = []
        self._script: list[ScriptedReply] = []
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        assert self._server is not None, "use FakeOpenAIUpstream as a context manager"
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> FakeOpenAIUpstream:
        upstream = self

        class Handler(_FakeHandler):
            fake = upstream

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        assert self._server is not None and self._thread is not None
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    def script(self, *replies: ScriptedReply) -> None:
        self._script.extend(replies)

    @property
    def scripted_left(self) -> int:
        return len(self._script)

    def record(self, request: ReceivedRequest) -> None:
        with self._lock:
            self.requests.append(request)

    def next_reply(self, body: bytes) -> ScriptedReply:
        with self._lock:
            for index, reply in enumerate(self._script):
                if reply.when is None or reply.when.encode() in body:
                    return self._script.pop(index)
        return DEFAULT_REPLY


class _FakeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    fake: FakeOpenAIUpstream

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass

    def do_GET(self) -> None:
        self._handle()

    def do_POST(self) -> None:
        self._handle()

    # --- dispatch --------------------------------------------------------------------------

    def _handle(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        try:
            parsed = json.loads(body) if body else None
        except ValueError:
            parsed = None
        request = ReceivedRequest(
            method=self.command,
            path=self.path,
            headers={name.lower(): value for name, value in self.headers.items()},
            body=body,
            json=parsed,
        )
        self.fake.record(request)
        try:
            self._reply(request, parsed if isinstance(parsed, dict) else {})
        except (BrokenPipeError, ConnectionResetError):
            return
        request.finished.set()

    def _reply(self, request: ReceivedRequest, body: dict[str, Any]) -> None:
        marker = _SCENARIO_MARKER.search(request.body)
        scenario = marker.group(1).decode() if marker else self.fake.scenario
        requested = str(body.get("model", ""))
        model = OTHER_MODEL if scenario == "other_model" else requested + SNAPSHOT_SUFFIX
        stream = body.get("stream") is True
        delay = SLOW_DELAY_S if scenario == "slow_stream" else 0.0

        if scenario == "hang":
            time.sleep(self.fake.hang_s)
        if scenario == "quota":
            return self._json(429, _error("You exceeded your current quota.", "insufficient_quota", "insufficient_quota"))
        if scenario == "rate_limit":
            return self._json(429, _error("Rate limit reached.", "requests", "rate_limit_exceeded"))
        if scenario == "server_error":
            return self._json(500, _error("The server had an error.", "server_error", None))
        if scenario == "echo_auth":
            message = f"Incorrect API key provided: {self.headers.get('Authorization')}"
            return self._json(401, _error(message, "invalid_request_error", "invalid_api_key"))

        usage_wanted = scenario != "no_usage"
        if request.path == "/v1/chat/completions":
            reply = self.fake.next_reply(request.body)
            if not stream:
                return self._json(200, _chat_completion(model, usage_wanted, reply))
            options = body.get("stream_options")
            include_usage = usage_wanted and isinstance(options, dict) and options.get("include_usage") is True
            chunks = _chat_chunks(model, include_usage, reply)
            return self._sse([(None, chunk) for chunk in chunks] + [(None, "[DONE]")], delay)
        if request.path == "/v1/responses":
            reply = self.fake.next_reply(request.body)
            if not stream:
                return self._json(200, _response(model, "completed", usage_wanted, reply))
            terminal = "incomplete" if scenario == "incomplete" else "completed"
            return self._sse(_response_events(model, terminal, usage_wanted, reply), delay)
        return self._json(404, _error(f"Unknown path {request.path}", "invalid_request_error", "unknown_url"))

    # --- writing -----------------------------------------------------------------------------

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("x-request-id", "req_fake123")
        if status == 429:
            self.send_header("retry-after", "0")
        self.end_headers()
        self.wfile.write(data)
        self.wfile.flush()

    def _sse(self, events: list[tuple[str | None, Any]], delay: float) -> None:
        """Stream server-sent events with chunked transfer encoding, as the real API does."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("x-request-id", "req_fake123")
        self.end_headers()
        for index, (name, data) in enumerate(events):
            if index and delay:
                time.sleep(delay)
            text = data if isinstance(data, str) else json.dumps(data)
            frame = (f"event: {name}\n" if name else "") + f"data: {text}\n\n"
            payload = frame.encode()
            self.wfile.write(f"{len(payload):x}\r\n".encode() + payload + b"\r\n")
            self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


# --- canned payloads ---------------------------------------------------------------------------


def _error(message: str, type_: str, code: str | None) -> dict[str, Any]:
    return {"error": {"message": message, "type": type_, "param": None, "code": code}}


def _text_pieces(text: str) -> list[str]:
    """How a text is streamed: its first word, then the rest."""
    first, _, rest = text.partition(" ")
    return [first] + ([" " + rest] if rest else [])


def _call_id(index: int) -> str:
    return f"call_fake{index}"


def _chat_completion(model: str, with_usage: bool, reply: ScriptedReply = DEFAULT_REPLY) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": reply.text, "refusal": None, "annotations": []}
    if reply.tool_calls:
        message["tool_calls"] = [
            {"id": _call_id(i), "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
            for i, (name, arguments) in enumerate(reply.tool_calls)
        ]
    completion: dict[str, Any] = {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "created": 1760000000,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": message,
                "logprobs": None,
                "finish_reason": "tool_calls" if reply.tool_calls else "stop",
            }
        ],
        "service_tier": "default",
        "system_fingerprint": None,
    }
    if with_usage:
        completion["usage"] = CHAT_USAGE
    return completion


def _chat_chunks(model: str, include_usage: bool, reply: ScriptedReply = DEFAULT_REPLY) -> list[dict[str, Any]]:
    def chunk(choices: list[dict[str, Any]], usage: Any = None) -> dict[str, Any]:
        out: dict[str, Any] = {"id": "chatcmpl-fake", "object": "chat.completion.chunk", "created": 1760000000,
                               "model": model, "service_tier": "default", "system_fingerprint": None,
                               "choices": choices}  # fmt: skip
        if include_usage:
            out["usage"] = usage
        return out

    def delta(content: dict[str, Any], finish: str | None = None) -> list[dict[str, Any]]:
        return [{"index": 0, "delta": content, "logprobs": None, "finish_reason": finish}]

    chunks = [chunk(delta({"role": "assistant", "content": "", "refusal": None}))]
    chunks += [chunk(delta({"content": piece})) for piece in _text_pieces(reply.text or "") if piece]
    for i, (name, arguments) in enumerate(reply.tool_calls):
        opening = {"index": i, "id": _call_id(i), "type": "function", "function": {"name": name, "arguments": ""}}
        chunks.append(chunk(delta({"tool_calls": [opening]})))
        chunks.append(chunk(delta({"tool_calls": [{"index": i, "function": {"arguments": json.dumps(arguments)}}]})))
    chunks.append(chunk(delta({}, "tool_calls" if reply.tool_calls else "stop")))
    if include_usage:
        chunks.append(chunk([], CHAT_USAGE))
    return chunks


def _message_item(status: str, text: str = REPLY_TEXT) -> dict[str, Any]:
    content = [{"type": "output_text", "text": text, "annotations": [], "logprobs": []}] if status == "completed" else []
    return {"id": "msg_fake", "type": "message", "status": status, "role": "assistant", "content": content}


def _function_call_item(index: int, name: str, arguments: dict[str, Any], status: str) -> dict[str, Any]:
    return {"id": f"fc_fake{index}", "type": "function_call", "status": status, "call_id": _call_id(index),
            "name": name, "arguments": json.dumps(arguments) if status == "completed" else ""}  # fmt: skip


def _output_items(reply: ScriptedReply, status: str) -> list[dict[str, Any]]:
    items = [_message_item(status, reply.text)] if reply.text is not None else []
    items += [_function_call_item(i, name, arguments, status) for i, (name, arguments) in enumerate(reply.tool_calls)]
    return items


def _response(model: str, status: str, with_usage: bool, reply: ScriptedReply = DEFAULT_REPLY, *,
              finished: bool = True) -> dict[str, Any]:  # fmt: skip
    return {
        "id": "resp_fake",
        "object": "response",
        "created_at": 1760000000,
        "status": status,
        "background": False,
        "error": None,
        "incomplete_details": {"reason": "max_output_tokens"} if status == "incomplete" else None,
        "instructions": None,
        "max_output_tokens": None,
        "model": model,
        "output": _output_items(reply, "completed") if finished else [],
        "parallel_tool_calls": True,
        "previous_response_id": None,
        "reasoning": {"effort": "low", "summary": None},
        "service_tier": "default",
        "store": False,
        "temperature": 1.0,
        "text": {"format": {"type": "text"}},
        "tool_choice": "auto",
        "tools": [],
        "top_p": 1.0,
        "truncation": "disabled",
        "usage": RESPONSES_USAGE if (with_usage and finished) else None,
        "metadata": {},
    }


def _response_events(model: str, terminal: str, with_usage: bool,
                     reply: ScriptedReply = DEFAULT_REPLY) -> list[tuple[str | None, Any]]:  # fmt: skip
    events: list[dict[str, Any]] = [
        {"type": "response.created", "response": _response(model, "in_progress", False, reply, finished=False)}
    ]
    for index, (started, done) in enumerate(zip(_output_items(reply, "in_progress"), _output_items(reply, "completed"))):
        events.append({"type": "response.output_item.added", "output_index": index, "item": started})
        if done["type"] == "message":
            text = done["content"][0]["text"]
            where = {"item_id": done["id"], "output_index": index, "content_index": 0}
            events += [{"type": "response.output_text.delta", **where, "delta": piece, "logprobs": []}
                       for piece in _text_pieces(text) if piece]  # fmt: skip
            events.append({"type": "response.output_text.done", **where, "text": text, "logprobs": []})
        else:
            where = {"item_id": done["id"], "output_index": index}
            events.append({"type": "response.function_call_arguments.delta", **where, "delta": done["arguments"]})
            events.append({"type": "response.function_call_arguments.done", **where, "arguments": done["arguments"]})
        events.append({"type": "response.output_item.done", "output_index": index, "item": done})
    events.append({"type": f"response.{terminal}", "response": _response(model, terminal, with_usage, reply)})
    for number, event in enumerate(events):
        event["sequence_number"] = number
    return [(event["type"], event) for event in events]
