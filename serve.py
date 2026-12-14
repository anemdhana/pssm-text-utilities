#!/usr/bin/env python3
"""Local page for PSSM text utilities.

  python serve.py

UI: http://127.0.0.1:8767/
"""

from __future__ import annotations

import json
import mimetypes
import re
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scripts.jobs import (
    OUT,
    load_env,
    run_beautify,
    run_captions,
    run_clip,
    run_kindle,
    run_kindle_book,
    run_kindle_book_from_transcripts,
    run_kindle_from_transcript,
    run_qlu_month,
    run_series,
    run_translate,
)

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
HOST = "127.0.0.1"
PORT = 8767
MAX_UPLOAD = 2_000_000


def _json_body(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length") or 0)
    raw = handler.rfile.read(length) if length else b"{}"
    if length > MAX_UPLOAD:
        raise ValueError("That upload is too large.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("JSON body must be an object.")
    return data


def _parse_multipart(handler: BaseHTTPRequestHandler) -> tuple[dict[str, str], list[tuple[str, str, bytes]]]:
    ctype = handler.headers.get("Content-Type") or ""
    match = re.search(r"boundary=([^;]+)", ctype, flags=re.I)
    if not match:
        raise ValueError("Expected a form upload.")
    boundary = match.group(1).strip().strip('"').encode("ascii", "ignore")
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        raise ValueError("The upload is empty.")
    if length > MAX_UPLOAD:
        raise ValueError("That upload is too large.")
    body = handler.rfile.read(length)
    fields: dict[str, str] = {}
    files: list[tuple[str, str, bytes]] = []
    for part in body.split(b"--" + boundary):
        if not part or part in (b"--\r\n", b"--", b"--\n"):
            continue
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        if part == b"--":
            continue
        header_blob, sep, content = part.partition(b"\r\n\r\n")
        if not sep:
            header_blob, sep, content = part.partition(b"\n\n")
        if content.endswith(b"\r\n"):
            content = content[:-2]
        elif content.endswith(b"\n"):
            content = content[:-1]
        headers = header_blob.decode("utf-8", "replace")
        name_m = re.search(r'name="([^"]+)"', headers)
        if not name_m:
            continue
        name = name_m.group(1)
        file_m = re.search(r'filename="([^"]*)"', headers)
        if file_m is not None:
            if file_m.group(1):
                files.append((name, file_m.group(1), content))
        else:
            fields[name] = content.decode("utf-8", "replace")
    return fields, files


def _clip_windows(raw: str) -> list[dict] | None:
    if not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("The times could not be read.") from exc
    if not isinstance(data, list) or not data:
        raise ValueError("The times could not be read.")
    parsed: list[dict] = []
    for window in data:
        if not isinstance(window, dict):
            raise ValueError("The times could not be read.")
        parsed.append(
            {
                "start": str(window.get("start") or "").strip(),
                "end": str(window.get("end") or "").strip(),
            }
        )
    return parsed


def _series_ranges(raw: str, count: int) -> list[list[dict]]:
    if not raw.strip():
        return [[{"start": "", "end": ""}] for _ in range(count)]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("The times for each file could not be read.") from exc
    if not isinstance(data, list):
        raise ValueError("The times for each file could not be read.")
    ready: list[list[dict]] = []
    for index in range(count):
        windows = data[index] if index < len(data) else []
        if not isinstance(windows, list) or not windows:
            ready.append([{"start": "", "end": ""}])
            continue
        parsed = []
        for window in windows:
            if not isinstance(window, dict):
                raise ValueError("The times for each file could not be read.")
            parsed.append(
                {
                    "start": str(window.get("start") or "").strip(),
                    "end": str(window.get("end") or "").strip(),
                }
            )
        ready.append(parsed)
    return ready


def _text_files(files: list[tuple[str, str, bytes]]) -> list[tuple[str, str]]:
    if not files:
        raise ValueError("Choose a file.")
    ready = []
    for _field, name, raw in files:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{name} must be a UTF-8 text file.") from exc
        if not text.strip():
            raise ValueError(f"{name} is empty.")
        ready.append((name, text))
    return ready


def _content_disposition(name: str) -> str:
    """HTTP headers are Latin-1. Keep an ASCII fallback and the real name in filename*."""
    fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in name).strip(" ._")
    fallback = fallback or "download"
    encoded = urllib.parse.quote(name, safe="")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _send_json(self, code: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_bytes(self, code: int, data: bytes, content_type: str, download_name: str = "") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            self.send_header("Content-Disposition", _content_disposition(download_name))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path in ("", "/"):
            path = "/index.html"
        if path.startswith("/download/"):
            name = Path(urllib.parse.unquote(path[len("/download/") :])).name
            file_path = OUT / name
            if not file_path.is_file():
                self._send_json(404, {"ok": False, "error": "That file is not ready."})
                return
            ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
            size = file_path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", _content_disposition(name))
            self.end_headers()
            with file_path.open("rb") as handle:
                while True:
                    chunk = handle.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            return
        target = (STATIC / path.lstrip("/")).resolve()
        if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
            self._send_json(404, {"ok": False, "error": "Not found."})
            return
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix.lower() in {".html", ".css", ".js"}:
            ctype = f"{ctype}; charset=utf-8"
        self._send_bytes(200, data, ctype)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/api/captions":
                self._send_json(200, run_captions(_json_body(self)))
                return
            if path == "/api/qlu-month":
                body = _json_body(self)
                self._send_json(200, run_qlu_month(str(body.get("since") or "")))
                return
            fields, uploads = _parse_multipart(self)
            texts = _text_files(uploads)
            start = fields.get("start") or ""
            end = fields.get("end") or ""
            lang = (fields.get("lang") or "").strip()
            title = (fields.get("title") or "").strip()
            if path == "/api/clip":
                name, text = texts[0]
                self._send_json(200, run_clip(name, text, start, end, ranges=_clip_windows(fields.get("ranges") or "")))
                return
            if path == "/api/beautify":
                name, text = texts[0]
                self._send_json(
                    200,
                    run_beautify(
                        name,
                        text,
                        mode=fields.get("mode") or "beautify",
                        lang=lang or "original",
                        speaker=fields.get("speaker") or "",
                        start=start,
                        end=end,
                    ),
                )
                return
            if path == "/api/series":
                self._send_json(
                    200,
                    run_series(
                        texts,
                        title=title,
                        lang=lang or "original",
                        kind="series",
                        start=start,
                        end=end,
                        ranges=_series_ranges(fields.get("ranges") or "", len(texts)),
                    ),
                )
                return
            if path == "/api/qlu":
                self._send_json(
                    200,
                    run_series(
                        texts,
                        title=title,
                        lang=lang or "original",
                        kind="qlu",
                        start=start,
                        end=end,
                        ranges=_series_ranges(fields.get("ranges") or "", len(texts)),
                    ),
                )
                return
            if path == "/api/kindle":
                name, text = texts[0]
                self._send_json(200, run_kindle(name, text, title=title, lang=lang or "original", start=start, end=end))
                return
            if path == "/api/kindle-book":
                name, text = texts[0]
                self._send_json(200, run_kindle_book(name, text, title=title, lang=lang or "original", start=start, end=end))
                return
            if path == "/api/kindle-book-from":
                self._send_json(
                    200,
                    run_kindle_book_from_transcripts(
                        texts,
                        title=title,
                        lang=lang or "original",
                        mode=fields.get("mode") or "beautify",
                        speaker=fields.get("speaker") or "",
                        start=start,
                        end=end,
                        ranges=_series_ranges(fields.get("ranges") or "", len(texts)),
                    ),
                )
                return
            if path == "/api/kindle-from":
                name, text = texts[0]
                self._send_json(
                    200,
                    run_kindle_from_transcript(
                        name,
                        text,
                        title=title,
                        lang=lang or "original",
                        mode=fields.get("mode") or "beautify",
                        speaker=fields.get("speaker") or "",
                        start=start,
                        end=end,
                        ranges=_clip_windows(fields.get("ranges") or ""),
                    ),
                )
                return
            if path == "/api/translate":
                name, text = texts[0]
                self._send_json(200, run_translate(name, text, title=title, lang=lang or "en", start=start, end=end))
                return
            self._send_json(404, {"ok": False, "error": "Not found."})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": str(exc) or "The tool could not finish."})


def main() -> None:
    import argparse

    load_env()
    parser = argparse.ArgumentParser(description="PSSM text utilities")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"PSSM text utilities at {url}")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
