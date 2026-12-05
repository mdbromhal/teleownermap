"""Teleownermap web app: search a licensee or person, see who owns and controls it, and trace
every link back to its source record.

    pip install -e ".[web]"
    python webapp/app.py              # prints http://127.0.0.1:8770/?token=...

Choices (docs/decisions.md, 2026-12-04):
- Flask, on top of `teleownermap.api`. The database is opened read-only.
- Every request needs the random token printed at start (query `?token=` once; the page then
  keeps it in a same-site, HTTP-only cookie), because other users of a shared server can reach
  localhost ports.
- One page: search, entity card, owner probabilities at a chosen date in three views
  (documented / + unverified matches / + named upstream), and a Cytoscape.js graph whose
  edges open their source records. Graphs are trimmed to nodes that can carry at least 1% of
  ownership; what's hidden is counted on the page.
- Cytoscape.js is vendored in static/vendor (no CDN).
- Reviews (2026-12-05): with `--reviews` the database is opened read-write and each "possibly
  same" candidate gets confirm / reject / unsure buttons (`teleownermap.review`, append-only).
  Off by default, so the app stays read-only unless asked.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hmac
import secrets
import sys
import threading
from collections import OrderedDict
from pathlib import Path

from flask import Flask, abort, g, jsonify, make_response, request, send_from_directory

from teleownermap import api, review

STATIC = Path(__file__).resolve().parent / "static"
DEFAULT_SNAPSHOT = "2026-10-25"  # the FCC ownership snapshot the paper reports
COOKIE = "teleownermap_token"
CACHE_SIZE = 32
MAX_REL_IDS = 200


def _jsonable(obj):
    if dataclasses.is_dataclass(obj):
        return {f.name: _jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)
                if f.name != "raw"}  # fmt: skip
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (dt.date, dt.datetime)):
        return obj.isoformat()
    return obj


def _number(value, kind, name: str):
    """A query parameter as `kind` (int or float); a 400 error instead of a 500 if it isn't."""
    try:
        return kind(value)
    except (TypeError, ValueError):
        abort(400, f"{name} must be a number.")


def create_app(db_path: str | Path = api.DEFAULT_DB, token: str | None = None,
               con=None, reviews: bool = False) -> Flask:  # fmt: skip
    """`con` lets tests pass an in-memory database; otherwise `db_path` is opened read-only,
    or read-write when `reviews` is on (recording match decisions)."""
    app = Flask(__name__, static_folder=None)
    app.config["TOKEN"] = token or secrets.token_urlsafe(24)
    app.config["REVIEWS"] = reviews
    base = con if con is not None else api.open_db(db_path, read_only=not reviews)
    lock = threading.Lock()
    cache: OrderedDict[tuple[str, str], api.Ownership] = OrderedDict()

    def db():
        if "con" not in g:
            with lock:
                g.con = base.cursor()  # one cursor per request; DuckDB cursors are thread-safe
        return g.con

    @app.teardown_appcontext
    def _close(_exc):
        c = g.pop("con", None)
        if c is not None:
            c.close()

    @app.before_request
    def _check_token():
        expected = app.config["TOKEN"]
        given = request.args.get("token") or request.cookies.get(COOKIE) or ""
        if not hmac.compare_digest(given.encode(), expected.encode()):
            abort(403, "Missing or wrong token. Use the link printed when the app started.")
        g.token_in_url = bool(request.args.get("token"))

    @app.after_request
    def _headers(resp):
        if g.get("token_in_url"):  # only after the token checked out
            resp.set_cookie(COOKIE, app.config["TOKEN"], httponly=True, samesite="Strict")
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'"
        )
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(400)
    def _err(e):
        return make_response(jsonify(error=e.description), e.code)

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    @app.get("/static/<path:name>")
    def static_file(name):
        return send_from_directory(STATIC, name)

    @app.get("/api/search")
    def search():
        q = request.args.get("q", "").strip()
        if not q:
            return jsonify(hits=[])
        limit = max(1, min(_number(request.args.get("limit", 25), int, "limit"), 100))
        fn = api.find_person if request.args.get("kind") == "person" else api.find_entity
        return jsonify(hits=_jsonable(fn(db(), q, limit=limit)))

    @app.get("/api/entity/<path:entity_id>")
    def entity(entity_id):
        try:
            d = api.describe(db(), entity_id)
        except KeyError:
            abort(404, f"No entity {entity_id!r}.")
        return jsonify(_jsonable(d))

    @app.get("/api/ownership/<path:entity_id>")
    def ownership(entity_id):
        date = request.args.get("date", DEFAULT_SNAPSHOT)
        try:
            dt.date.fromisoformat(date)
        except ValueError:
            abort(400, "Date must be YYYY-MM-DD.")
        min_share = max(0.0, _number(request.args.get("min_share", 0.01), float, "min_share"))
        key = (entity_id, date)
        with lock:
            own = cache.get(key)
        if own is None:
            try:
                own = api.ownership(db(), entity_id, date)
            except KeyError:
                abort(404, f"No entity {entity_id!r}.")
            with lock:
                cache[key] = own
                while len(cache) > CACHE_SIZE:
                    cache.popitem(last=False)
        out = _jsonable(own)
        for name, v in own.views.items():
            out["views"][name]["graph"] = api.view_graph(db(), v, min_share=min_share)
        return jsonify(out)

    @app.get("/api/evidence")
    def evidence():
        rels = request.args.getlist("rel")[:MAX_REL_IDS]
        return jsonify(statements=api.evidence(db(), rels) if rels else [])

    @app.post("/api/review")
    def post_review():
        if not app.config["REVIEWS"]:
            abort(403, "Reviews are off. Start the app with --reviews to record decisions.")
        body = request.get_json(silent=True)  # JSON only: a cross-site form can't send it
        if not isinstance(body, dict):
            abort(400, "Send JSON: {match_id, status, note}.")
        match_id, status = body.get("match_id"), body.get("status")
        note = body.get("note")
        if not isinstance(match_id, str) or status not in review.REVIEW_STATUSES:
            abort(400, f"status must be one of {', '.join(review.REVIEW_STATUSES)}.")
        if note is not None and (not isinstance(note, str) or len(note) > 500):
            abort(400, "note must be text, at most 500 characters.")
        cur = db()  # takes the lock itself, so get it before locking
        try:
            with lock:
                rid = review.record(cur, match_id, status, note)
                cache.clear()  # owner results may change for any entity
        except KeyError:
            abort(404, f"No stored match {match_id!r}.")
        return jsonify(review_id=rid, match_id=match_id, status=status)

    @app.get("/api/info")
    def info():
        return jsonify(default_snapshot=DEFAULT_SNAPSHOT, view_labels=api.VIEW_LABELS,
                       reviews=app.config["REVIEWS"])  # fmt: skip

    return app


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Teleownermap web app (read-only by default).")
    ap.add_argument("--db", default=str(api.DEFAULT_DB), help="database path")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on (use 0.0.0.0 only inside a container)")  # fmt: skip
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--reviews", action="store_true",
                    help="open the DB read-write to confirm/reject matches")  # fmt: skip
    args = ap.parse_args(argv)
    if not Path(args.db).is_file():
        raise SystemExit(
            f"No database at {args.db}. Load the data first (SETUP.md step 5; "
            "with Docker: docker compose run --rm setup)."
        )
    app = create_app(args.db, reviews=args.reviews)
    if args.reviews:
        print("Reviews on: the database is open read-write; decisions change the documented "
              "view.", file=sys.stderr)  # fmt: skip
    shown = "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host
    print(f"Open http://{shown}:{args.port}/?token={app.config['TOKEN']}", file=sys.stderr)
    print("Keep this link private: anyone with it can use the app.", file=sys.stderr)
    app.run(host=args.host, port=args.port, threaded=True, debug=False)


if __name__ == "__main__":
    main()
