import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from server_status.collect import Disk, Snapshot, Usage

TOKEN = "123456:" + "a" * 35


class FakeTelegram:
    """A Bot API server. `answers` are given first, in order, then everything works."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.answers: list[tuple[int, Any]] = []
        self.next_id = 100
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                code, answer = fake.answer(self.path, json.loads(body))
                raw = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def answer(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        method = path.rsplit("/", 1)[1]
        self.calls.append((method, body))
        if not path.startswith(f"/bot{TOKEN}/"):
            return 401, {"ok": False, "error_code": 401, "description": "Unauthorized"}
        if self.answers:
            return self.answers.pop(0)
        self.next_id += 1
        results = {
            "getMe": {"username": "status_bot"},
            "getChat": {"type": "channel", "title": "Servers", "username": "servers"},
        }
        return 200, {"ok": True, "result": results.get(method, {"message_id": self.next_id})}

    def sent(self) -> list[tuple[str, str]]:
        return [(method, body["text"]) for method, body in self.calls if "text" in body]


@pytest.fixture
def telegram() -> Iterator[FakeTelegram]:
    fake = FakeTelegram()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def snapshot() -> Callable[..., Snapshot]:
    def make(**changes: Any) -> Snapshot:
        values: dict[str, Any] = {
            "name": "web-1",
            "time": 1767225600.0,
            "boot_id": "first",
            "uptime": 90061.0,
            "load": (0.5, 0.25, 0.125),
            "cpus": 4,
            "cpu": 12.4,
            "memory": Usage(2**30, 4 * 2**30),
            "swap": Usage(0, 0),
            "temperature": 41.0,
            "disks": (Disk("/", Usage(50, 100), 10.0),),
            "failed_units": (),
            "restart_needed": False,
            "addresses": (),
        }
        return Snapshot(**values | changes)

    return make
