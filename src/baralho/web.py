"""Espectador local: lista as partidas e acompanha `events.jsonl` (ao vivo ou replay)."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PAGE = Path(__file__).parent / "static" / "index.html"


def matches(root: Path) -> list[dict]:
    found = []
    for meta_file in sorted(root.rglob("meta.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        folder = meta_file.parent
        result = folder / "result.json"
        try:
            found.append({"path": folder.relative_to(root).as_posix(),
                          "meta": json.loads(meta_file.read_text()),
                          "result": json.loads(result.read_text()) if result.is_file() else None})
        except ValueError:
            continue  # arquivo ainda sendo escrito
    return found


def events(root: Path, path: str) -> list[dict] | None:
    file = (root / path / "events.jsonl").resolve()
    if not file.is_relative_to(root.resolve()) or not file.is_file():
        return None
    out = []
    for line in file.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            break
    return out


def handler(root: Path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # Só atende o próprio localhost (contra DNS rebinding).
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                return self.reply(403, b"", "text/plain")
            url = urlparse(self.path)
            if url.path == "/":
                return self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/matches":
                return self.json(matches(root))
            if url.path == "/api/events":
                found = events(root, parse_qs(url.query).get("path", [""])[0])
                if found is not None:
                    return self.json(found)
            self.reply(404, b"", "text/plain")

        def json(self, data):
            self.reply(200, json.dumps(data, ensure_ascii=False).encode(), "application/json")

        def reply(self, code: int, body: bytes, kind: str):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def serve(root: Path, port: int) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), handler(root))
    print(f"Assista em http://127.0.0.1:{port}  (Ctrl+C para sair)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
