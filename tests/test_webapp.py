"""Web app server side: token, read-only JSON endpoints, graph and evidence, on the small
in-memory database from test_api."""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("flask")

from test_api import build  # noqa: E402

from teleownermap import api  # noqa: E402
from teleownermap.metrics.ownership import Stake  # noqa: E402
from teleownermap.schema import connect  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "webapp" / "app.py"
spec = importlib.util.spec_from_file_location("teleownermap_webapp", APP)
webapp = importlib.util.module_from_spec(spec)
sys.modules["teleownermap_webapp"] = webapp
spec.loader.exec_module(webapp)

TOKEN = "test-token"


@pytest.fixture
def client():
    app = webapp.create_app(token=TOKEN, con=build(connect()))
    return app.test_client()


def test_requests_without_the_token_are_refused(client):
    for path in ("/", "/api/search?q=northstar", "/static/app.js", "/api/info"):
        assert client.get(path).status_code == 403
    assert client.get("/api/info?token=wrong").status_code == 403
    r = client.get("/api/info?token=wrong")
    assert "teleownermap_token" not in r.headers.get("Set-Cookie", "")


def test_token_in_url_sets_cookie_for_later_requests(client):
    r = client.get(f"/?token={TOKEN}")
    assert r.status_code == 200 and b"cytoscape.min.js" in r.data
    assert "HttpOnly" in r.headers["Set-Cookie"] and "SameSite=Strict" in r.headers["Set-Cookie"]
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert client.get("/api/info").status_code == 200  # cookie now carries the token
    assert client.get("/static/vendor/cytoscape.min.js").status_code == 200


def test_search_entity_and_person(client):
    client.get(f"/?token={TOKEN}")
    hits = client.get("/api/search?q=northstar wireless").get_json()["hits"]
    assert hits and hits[0]["name"].startswith("Northstar Wireless")
    people = client.get("/api/search?kind=person&q=muleta").get_json()["hits"]
    assert people[0]["entity_ids"] == ["frn:0000000003"]
    assert b"HASH" not in client.get("/api/search?kind=person&q=muleta").data


def test_entity_and_ownership_with_graph_and_evidence(client):
    client.get(f"/?token={TOKEN}")
    d = client.get("/api/entity/frn:0000000001").get_json()
    assert d["names"] == ["Northstar Wireless, L.L.C."]
    assert client.get("/api/entity/frn:9").status_code == 404
    o = client.get("/api/ownership/frn:0000000001?date=2026-10-25").get_json()
    assert set(o["views"]) == {"documented", "unverified", "named_upstream"}
    v = o["views"]["documented"]
    assert "raw" not in v
    g = v["graph"]
    ids = {n["id"] for n in g["nodes"]}
    assert {"frn:0000000001", "frn:0000000003", "unknown:frn:0000000001"} <= ids
    eq = [e for e in g["edges"] if e["kind"] == "equity"]
    assert eq and eq[0]["share"] == [0.15, 0.15]
    rels = "&".join(f"rel={r}" for e in g["edges"] for r in e["rel_ids"])
    st = client.get(f"/api/evidence?{rels}").get_json()["statements"]
    assert {s["rel_id"] for s in st} == {"own", "dir"}
    assert all(s["holder"] == "Muleta, John" for s in st)
    assert client.get("/api/ownership/frn:0000000001?date=nope").status_code == 400


def test_flow_upper_bounds_and_trimming():
    stakes = [
        Stake("A", "L", 0.6, 0.6),
        Stake("B", "L", 0.005, 0.005),
        Stake("C", "A", 0.5, 0.5),
        Stake("A", "C", 1.0, 1.0),
    ]  # loop A <-> C
    f = api.flow_upper_bounds(stakes, "L")
    assert f["L"] == 1.0 and f["A"] == pytest.approx(1.0) and f["B"] == pytest.approx(0.005)
    assert 0.29 <= f["C"] <= 0.5  # bounded, and the loop terminates


def _node(i, role="controller"):
    return {
        "id": i,
        "name": i.upper(),
        "type": "person",
        "role": role,
        "flow_ub": None,
        "end_share": None,
        "control_hops": 1,
        "without_equity": True,
    }


def _edge(src, dst, kind="control"):
    return {
        "source": src,
        "target": dst,
        "kind": kind,
        "share": [0, 0],
        "rel_ids": [f"r{src}"],
        "notes": [],
        "proposed": False,
    }


def test_more_than_five_control_only_parties_become_one_node():
    officers = [f"p{i}" for i in range(6)]
    nodes = [_node("L", "start"), _node("Owner", "owner")] + [_node(p) for p in officers]
    edges = [_edge("Owner", "L", "equity")] + [_edge(p, "L") for p in officers]
    n2, e2 = api._group_control_only(nodes, edges)
    ids = {n["id"] for n in n2}
    assert "group:L" in ids and not ids & set(officers) and "Owner" in ids
    group = next(n for n in n2 if n["id"] == "group:L")
    assert [m["id"] for m in group["members"]] == officers
    assert group["members"][0]["rel_ids"] == ["rp0"]
    assert any(e["source"] == "group:L" and e["members"] == 6 for e in e2)
    # five or fewer stay individual
    n3, _ = api._group_control_only(nodes[:-1], edges[:-1])
    assert {n["id"] for n in n3} == {n["id"] for n in nodes[:-1]}


def test_main_refuses_a_missing_database(tmp_path):
    with pytest.raises(SystemExit, match="docker compose run --rm setup"):
        webapp.main(["--db", str(tmp_path / "none.duckdb")])


def test_bad_numeric_parameters_get_a_json_400(client):
    # Regression (2026-12-04): a non-numeric limit/min_share gave Flask's HTML 500 page.
    client.get(f"/?token={TOKEN}")
    for url in ("/api/search?q=northstar&limit=abc", "/api/ownership/frn:1?min_share=x"):
        r = client.get(url)
        assert r.status_code == 400 and "must be a number" in r.get_json()["error"]
    assert client.get("/api/search?q=northstar&limit=-5").status_code == 200  # clamped to 1


def test_reviews_off_by_default(client):
    client.get(f"/?token={TOKEN}")
    assert client.get("/api/info").get_json()["reviews"] is False
    r = client.post("/api/review", json={"match_id": "m1", "status": "confirmed"})
    assert r.status_code == 403


def test_reviews_on_records_and_updates_labels():
    c = webapp.create_app(token=TOKEN, con=build(connect()), reviews=True).test_client()
    assert c.post("/api/review", json={"match_id": "m1", "status": "confirmed"}).status_code == 403
    c.get(f"/?token={TOKEN}")
    assert c.get("/api/info").get_json()["reviews"] is True
    d = c.get("/api/entity/frn:0000000001").get_json()
    assert d["candidates"][0]["match_id"] == "m1"
    assert c.post("/api/review", data="match_id=m1&status=confirmed").status_code == 400
    assert c.post("/api/review", json={"match_id": "m1", "status": "maybe"}).status_code == 400
    assert c.post("/api/review", json={"match_id": "nope", "status": "rejected"}).status_code == 404
    r = c.post("/api/review", json={"match_id": "m1", "status": "rejected", "note": "different"})
    assert r.status_code == 200 and r.get_json()["status"] == "rejected"
    d = c.get("/api/entity/frn:0000000001").get_json()
    assert d["candidates"][0]["label"] == "rejected by user"
