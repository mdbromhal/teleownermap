"""The dashboard server must only hand out allowlisted files."""

from __future__ import annotations

import http.client
import importlib.util
import json
import threading
from pathlib import Path

import pytest

SERVE_PY = Path(__file__).resolve().parents[1] / "dashboard" / "serve.py"
spec = importlib.util.spec_from_file_location("dashboard_serve", SERVE_PY)
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "dashboard").mkdir()
    (tmp_path / "dashboard" / "index.html").write_text("<p>hi</p>")
    (tmp_path / "dashboard" / "serve.py").write_text("secret = 1")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "plan.md").write_text("- [x] done")
    (tmp_path / "docs" / "nested").mkdir()
    (tmp_path / "docs" / "nested" / "x.md").write_text("nested")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "teleownermap.duckdb").write_text("db")
    (tmp_path / "pyproject.toml").write_text("toml")
    (tmp_path / "results" / "figures").mkdir(parents=True)
    (tmp_path / "results" / "figures" / "schema.svg").write_text("<svg/>")
    (tmp_path / "docs" / "link.md").symlink_to(tmp_path / "data" / "teleownermap.duckdb")
    return tmp_path


@pytest.mark.parametrize(
    "url, allowed",
    [
        ("/", True),
        ("/docs/plan.md", True),
        ("/docs/plan.md?t=1", True),
        ("/results/figures/schema.svg", True),
        ("/data/teleownermap.duckdb", False),
        ("/pyproject.toml", False),
        ("/dashboard/serve.py", False),
        ("/docs/nested/x.md", False),
        ("/docs/../pyproject.toml", False),
        ("/docs/%2e%2e/pyproject.toml", False),
        ("/docs/..%2fpyproject.toml", False),
        ("//etc/passwd", False),
        ("/docs/missing.md", False),
    ],
)
def test_resolve(repo: Path, url: str, allowed: bool) -> None:
    assert (serve.resolve(url, repo) is not None) is allowed


def test_symlinks_must_land_on_allowed_files(repo: Path) -> None:
    # docs/link.md -> data/teleownermap.duckdb: allowed name, forbidden target.
    assert serve.resolve("/docs/link.md", repo) is None
    outside = repo.parent / "outside.md"
    outside.write_text("x")
    (repo / "docs" / "out.md").symlink_to(outside)
    assert serve.resolve("/docs/out.md", repo) is None


def test_server_end_to_end(repo: Path) -> None:
    handler = type("H", (serve.Handler,), {"root": repo})
    server = serve.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]

        def get(path: str, method: str = "GET") -> tuple[int, bytes]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request(method, path)
            resp = conn.getresponse()
            return resp.status, resp.read()

        assert get("/docs/plan.md") == (200, b"- [x] done")
        assert get("/data/teleownermap.duckdb")[0] == 404
        assert get("/docs/plan.md", "POST")[0] == 501
        status, body = get("/api/meta")
        assert status == 200
        assert [f["name"] for f in json.loads(body)["figures"]] == ["schema"]
    finally:
        server.shutdown()
        server.server_close()
