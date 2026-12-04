"""Serve the project dashboard on localhost, exposing only an allowlist of files.

Run `python dashboard/serve.py` on the server, then on your own machine
`ssh -L 8765:localhost:8765 <server>` and open http://localhost:8765.

Why not `python -m http.server`: other users on a shared machine can reach 127.0.0.1 too,
and http.server would hand them the whole repo (the DuckDB file, ground_truth/sources/).
This server answers GET/HEAD only, for the paths in ALLOWED, plus /api/meta (file times).
"""

from __future__ import annotations

import argparse
import errno
import fnmatch
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]

# (directory, filename pattern). Patterns never match across directories.
ALLOWED: tuple[tuple[str, str], ...] = (
    ("dashboard", "*.html"),
    ("dashboard", "*.svg"),
    ("docs", "*.md"),
    ("docs", "*.pdf"),
    ("results/figures", "*.svg"),
    ("results/figures", "*.png"),
    ("results", "dev_cases.md"),
    ("ground_truth", "cases.md"),
    ("ground_truth/graphs", "cases.csv"),
)

# Files whose modification times the page uses to flag stale figures.
WATCHED = (
    "src/teleownermap/schema.py",
    "docs/architecture.md",
    "scripts/make_figures.py",
    "scripts/make_result_figures.py",
    "results/dev_cases.md",
    "results/negative_control_scores.md",
    "results/rmd_coverage.md",
    "results/planted.md",
    "results/match_eval.md",
)

FIGURE_DIR = "results/figures"


def _allowed(parts: tuple[str, ...]) -> bool:
    if not parts or any(p in ("", ".", "..") or "\\" in p or "\0" in p for p in parts):
        return False
    directory, name = "/".join(parts[:-1]), parts[-1]
    return any(directory == d and fnmatch.fnmatchcase(name, pat) for d, pat in ALLOWED)


def resolve(url_path: str, root: Path = ROOT) -> Path | None:
    """Map a URL path to an allowed file under root, or None."""
    rel = unquote(urlsplit(url_path).path).lstrip("/")
    if rel == "":
        rel = "dashboard/index.html"
    if not _allowed(PurePosixPath(rel).parts):
        return None
    # Check the symlink-resolved target too, so an allowed name can't point elsewhere.
    root = root.resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    if not _allowed(path.relative_to(root).parts):
        return None
    return path


def meta(root: Path = ROOT) -> dict:
    """Modification times (Unix seconds) for figures and watched source files."""
    fig_dir = root / FIGURE_DIR
    figures = []
    if fig_dir.is_dir():
        for p in sorted(fig_dir.iterdir()):
            if p.suffix in (".svg", ".png") and p.is_file():
                figures.append(
                    {"path": f"{FIGURE_DIR}/{p.name}", "name": p.stem, "mtime": p.stat().st_mtime}
                )
    watched = {w: (root / w).stat().st_mtime for w in WATCHED if (root / w).is_file()}
    return {"figures": figures, "watched": watched}


class Handler(BaseHTTPRequestHandler):
    root: Path = ROOT
    server_version = "teleownermap-dashboard"

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 (http.server naming)
        if urlsplit(self.path).path == "/api/meta":
            self._send(HTTPStatus.OK, json.dumps(meta(self.root)).encode(), "application/json")
            return
        path = resolve(self.path, self.root)
        if path is None:
            self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain; charset=utf-8")
            return
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix in (".md", ".csv"):
            ctype = "text/plain"
        if ctype.startswith("text/") or ctype == "image/svg+xml":
            ctype += "; charset=utf-8"
        self._send(HTTPStatus.OK, path.read_bytes(), ctype)

    do_HEAD = do_GET

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass  # the page polls every 30 s; keep the terminal quiet


def bind(port: int, tries: int = 20) -> ThreadingHTTPServer:
    """Bind to 127.0.0.1:port, moving up to the next free port if it's taken (shared server)."""
    for p in range(port, port + tries):
        try:
            return ThreadingHTTPServer(("127.0.0.1", p), Handler)
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
            print(f"Port {p} is in use, trying {p + 1}")
    raise SystemExit(f"No free port in {port}–{port + tries - 1}; pass --port N.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = bind(args.port)
    port = server.server_address[1]
    print(f"Dashboard on http://localhost:{port}  (Ctrl+C to stop)")
    print(f"From your laptop: ssh -L {port}:localhost:{port} <this server>")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
