"""A pretend miner on 127.0.0.1 for the tests, and for trying the reader without hardware.

    python tests/fake_miner.py            serves three synthetic machines on ports 4028, 4029 and 4030
"""
from __future__ import annotations

import json
import socketserver
import threading
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures"
NAMES = ("antminer_style", "whatsminer_style", "avalon_style")


class _Handler(socketserver.BaseRequestHandler):
    server: "FakeMiner"

    def handle(self) -> None:
        request = json.loads(self.request.recv(4096))
        self.server.requests.append(request)
        command = request.get(self.server.request_key)
        reply = self.server.replies.get(command)
        if reply is None:
            reply = '{"STATUS":[{"STATUS":"E","Code":14,"Msg":"invalid cmd"}]}'
        data = reply.encode("utf-8")
        half = len(data) // 2  # in two pieces, as real replies often arrive
        self.request.sendall(data[:half])
        self.request.sendall(data[half:] + b"\x00")


class FakeMiner(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, fixture: str, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        data = json.loads((FIXTURES / f"{fixture}.json").read_text(encoding="utf-8"))
        self.replies: dict[str, str] = data["replies"]
        self.request_key: str = data.get("request_key", "command")
        self.requests: list[dict[str, Any]] = []
        self.port: int = self.server_address[1]

    def __enter__(self) -> "FakeMiner":
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.shutdown()
        self.server_close()


if __name__ == "__main__":
    for port, name in enumerate(NAMES, start=4028):
        FakeMiner(name, port).__enter__()
        print(f"{name}: python -m mining_maths read 127.0.0.1 --port {port}")
    print("Ctrl+C stops all three.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
