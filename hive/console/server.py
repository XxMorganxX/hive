"""The console's HTTP server: two pages, their static assets and a read-only JSON API.

    GET /                                     the run list (static/runs.html)
    GET /runs/<experiment>/<run id>           the climb (static/run.html)
    GET /static/<file>                        console.css, common.js, runs.js, run.js
    GET /api/runs                             {"runs": [...]}, hive/console/runs.py
    GET /api/runs/<experiment>/<run id>       the climb view, hive/console/climb.py;
        ?null=<run id>                        with that null-control run as the partner

Only GET exists. When bound to loopback, a request whose Host header names anything but a
loopback address is refused, so a web page elsewhere can't read runs through DNS rebinding.
"""

from __future__ import annotations

import json
import logging
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from hive.console.climb import build_climb
from hive.console.runs import list_runs
from hive.console.settings import POLL_INTERVAL_S
from hive.console.store import ConsoleError, NotFound, check_name

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"console.css": "text/css", "common.js": "text/javascript", "runs.js": "text/javascript", "run.js": "text/javascript"}
PAGES = {"runs": "runs.html", "run": "run.html"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
LOGGER = logging.getLogger("hive.console")


class ConsoleServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], experience: Path) -> None:
        self.experience = experience
        self.loopback_only = address[0] in LOOPBACK_HOSTS
        super().__init__(address, ConsoleHandler)


def make_server(experience: Path, host: str, port: int) -> ConsoleServer:
    if not experience.is_dir():
        raise ConsoleError(f"experience directory {experience} does not exist; pass --experience DIR")
    try:
        return ConsoleServer((host, port), experience.resolve())
    except OSError as error:
        raise ConsoleError(f"could not listen on {host}:{port}: {error.strerror or error}") from error


class ConsoleHandler(BaseHTTPRequestHandler):
    server: ConsoleServer
    server_version = "hive-console"

    def do_GET(self) -> None:  # noqa: N802 (the http.server naming)
        if not self._host_allowed():
            self._send_text(HTTPStatus.FORBIDDEN, "this console only answers requests addressed to localhost")
            return
        url = urlsplit(self.path)
        parts = [unquote(part) for part in url.path.split("/")[1:]]
        try:
            self._route(parts, parse_qs(url.query))
        except NotFound as error:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(error)})
        except ConsoleError as error:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except Exception:  # a bug: logged with its traceback, never sent to the page
            LOGGER.exception("console: error answering %s", self.path)
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error; see the console's terminal"})

    def _route(self, parts: list[str], query: dict[str, list[str]]) -> None:
        experience = self.server.experience
        if parts == [""]:
            self._send_file(STATIC_DIR / PAGES["runs"], "text/html")
        elif len(parts) == 3 and parts[0] == "runs":
            check_name(parts[1], "experiment")
            check_name(parts[2], "run id")
            self._send_file(STATIC_DIR / PAGES["run"], "text/html")
        elif len(parts) == 2 and parts[0] == "static" and parts[1] in STATIC_FILES:
            self._send_file(STATIC_DIR / parts[1], STATIC_FILES[parts[1]])
        elif parts == ["api", "runs"]:
            self._send_json(HTTPStatus.OK, {"runs": list_runs(experience), "poll_interval_s": POLL_INTERVAL_S})
        elif len(parts) == 4 and parts[:2] == ["api", "runs"]:
            null = (query.get("null") or [None])[0] or None
            self._send_json(HTTPStatus.OK, build_climb(experience, parts[2], parts[3], null=null))
        else:
            raise NotFound(f"nothing at {self.path}")

    def _host_allowed(self) -> bool:
        if not self.server.loopback_only:
            return True
        host = self.headers.get("Host")
        if host is None:
            return True  # HTTP/1.0 sends none; only a browser's request can be rebound
        name = host.rsplit(":", 1)[0] if not host.endswith("]") else host
        return name.strip("[]") in LOOPBACK_HOSTS

    def _send_file(self, path: Path, content_type: str) -> None:
        self._send(HTTPStatus.OK, path.read_bytes(), f"{content_type}; charset=utf-8")

    def _send_json(self, status: HTTPStatus, data: Any) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _send_text(self, status: HTTPStatus, text: str) -> None:
        self._send(status, text.encode(), "text/plain; charset=utf-8")

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (the http.server signature)
        if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            sys.stderr.write(f"console: {self.command} {self.path} -> {args[1]}\n")
