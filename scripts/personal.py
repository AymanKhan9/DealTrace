"""Optional loopback bridge for a user's own Ship account. Python 3.10+, no packages."""

import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE_HASH = "__PAGE_HASH__"
KINDS = {"EXCEPTION", "GOVERNED_BY", "HEADING", "SIBLING", "REFERENCES"}
NODES = "UNWIND $rows AS row MERGE (n {id: row.id}) SET n:DTProvision"
LINKS = (
    "UNWIND $rows AS row MATCH (a:DTProvision {id: row.src}), (b:DTProvision {id: row.dst}) "
    "MERGE (a)-[r:DT_LINK {id: row.id}]->(b) SET r.kind = row.kind"
)
READ = (
    "MATCH (a:DTProvision)-[r:DT_LINK]->(b:DTProvision) "
    "RETURN a.id AS src, b.id AS dst, r.kind AS kind LIMIT 501"
)


class Problem(Exception):
    pass


def ship(key, endpoint, payload=None):
    conn = http.client.HTTPSConnection("api.hydradb.com", timeout=20)
    headers = {"Authorization": "Bearer " + key, "API-Version": "2"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload)
    try:
        conn.request("POST" if data else "GET", endpoint, body=data, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise Problem(
                f"Ship returned HTTP {response.status}. Check the key and account permissions."
            )
        packet = json.loads(response.read(1024 * 1024))
        if not isinstance(packet, dict) or packet.get("success") is not True:
            raise Problem("Ship did not confirm this request.")
        return packet["data"]
    finally:
        conn.close()


def validate(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
        raise Problem("Choose a graph with 1 to 500 links.")
    for row in rows:
        if (
            not isinstance(row, list)
            or len(row) != 3
            or any(type(i) is not int or not 0 <= i < 600 for i in (row[0], row[2]))
            or type(row[1]) is not str
            or row[1] not in KINDS
            or row[0] == row[2]
        ):
            raise Problem("Invalid provision link.")
    result = sorted({tuple(row) for row in rows})
    if len(result) != len(rows):
        raise Problem("Repeated link.")
    return result


def operate(request, call=ship, *, return_links=False):
    if not isinstance(request, dict):
        raise Problem("Invalid operation.")
    key = request.get("key")
    db = request.get("database")
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,2048}", key):
        raise Problem("Enter your own HydraDB key.")
    if not isinstance(db, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", db):
        raise Problem("Check the database name.")
    check = request.get("action") == "check"
    fields = {"action", "key", "database"}
    if check and set(request) == fields:
        rows = []
    elif request.get("action") == "store" and set(request) == fields | {"links"}:
        rows = validate(request["links"])
    else:
        raise Problem("Invalid operation.")
    status = call(key, "/databases/status?database=" + db)
    if status.get("infra", {}).get("ready_for_ingestion") is not True:
        raise Problem("Your Ship database is not ready.")
    collections = call(key, "/byog/collections?database=" + db)["collections"]
    if not isinstance(collections, list) or not all(
        isinstance(c, str) for c in collections
    ):
        raise Problem("Ship collection access could not be checked.")
    if check:
        return {"message": "Your database is ready. No graph was sent."}
    collection = (
        "dealtrace_nda_v1_" + hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:24]
    )

    def query(statement, **params):
        return call(
            key,
            "/byog/query",
            {
                "database": db,
                "collection": collection,
                "query": statement,
                "params": params,
            },
        )

    if collection not in collections:
        ids = sorted({i + 1 for a, _, b in rows for i in (a, b)})
        query(NODES, rows=[{"id": i} for i in ids])
        query(
            LINKS,
            rows=[
                {"id": i, "src": a + 1, "dst": b + 1, "kind": kind}
                for i, (a, kind, b) in enumerate(rows, 1)
            ],
        )
    back = query(READ)
    expected = [(a + 1, k, b + 1) for a, k, b in rows]
    if (
        not isinstance(back, list)
        or sorted((r["src"], r["kind"], r["dst"]) for r in back) != expected
    ):
        raise Problem(
            "Verification failed. Your collection may be incomplete. Existing links were not replaced."
        )
    if return_links:
        return sorted((r["src"] - 1, r["kind"], r["dst"] - 1) for r in back), collection
    return {"message": f"Verified {len(rows)} links in {collection}."}


def vault_path():
    return Path.home() / ".config" / "dealtrace" / "personal" / "ship-v1.json"


def envelope(data):
    if not isinstance(data, dict) or set(data) != {"salt", "iv", "ciphertext"}:
        raise Problem("Invalid encrypted profile.")
    for name, low, high in (("salt", 16, 16), ("iv", 12, 12), ("ciphertext", 18, 2560)):
        v = data[name]
        if (
            not isinstance(v, str)
            or len(v) > 3500
            or not low <= len(base64.b64decode(v, validate=True)) <= high
        ):
            raise Problem("Invalid encrypted profile.")
    return data


def profile(packet, path):
    action = packet["action"]
    if action == "load" and set(packet) == {"action"}:
        try:
            return {"record": envelope(json.loads(path.read_bytes()))}
        except FileNotFoundError:
            return {"record": None}
    if action == "save" and set(packet) == {"action", "record"}:
        data = json.dumps(envelope(packet["record"])).encode()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            except OSError:
                out.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.link(tmp, path)
        except FileExistsError:
            raise Problem(
                "A key is already saved. Reload before replacing it."
            ) from None
        finally:
            tmp.unlink(missing_ok=True)
        return {"saved": True}
    if action == "forget" and set(packet) == {"action", "record"}:
        if not path.exists():
            return {"forgotten": True}
        if json.loads(path.read_bytes()) != envelope(packet["record"]):
            raise Problem("Saved account changed. Reload before removing it.")
        path.unlink()
        return {"forgotten": True}
    raise Problem("Invalid profile operation.")


def dispatch(packet, call, profile_file, engine):
    if not isinstance(packet, dict):
        raise Problem("Invalid request.")
    if packet.get("action") in ("load", "save", "forget"):
        return profile(packet, profile_file)
    if packet.get("action") == "full":
        if (
            engine is None
            or set(packet)
            != {"action", "key", "database", "source", "format", "confirm"}
            or packet["confirm"] is not True
        ):
            raise Problem("Choose full mode and authorize this document.")
        if packet["format"] not in ("txt", "html") or not isinstance(
            packet["source"], str
        ):
            raise Problem("Invalid document.")
        raw = base64.b64decode(packet["source"], validate=True)
        if not 0 < len(raw) <= 5242880:
            raise Problem("Choose a nonempty file up to 5 MiB.")

        def transfer(edges):
            return operate(
                {
                    "action": "store",
                    "key": packet["key"],
                    "database": packet["database"],
                    "links": edges,
                },
                call,
                return_links=True,
            )

        if (
            not isinstance(packet["key"], str)
            or not re.fullmatch(r"[!-~]{1,2048}", packet["key"])
            or not isinstance(packet["database"], str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", packet["database"])
        ):
            raise Problem("Enter your own key and database.")
        return engine(raw, packet["format"], transfer)
    return operate(packet, call)


def local_page(page, token, full):
    tag = (
        '<meta name="local-session" data-full="'
        + ("yes" if full else "no")
        + '" content="'
        + token
        + '">'
    )
    return page.replace(b"connect-src 'none'", b"connect-src 'self'", 1).replace(
        b"<head>", b"<head>" + tag.encode(), 1
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, status, data, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path != "/" or self.headers.get("Host") != self.server.host:
            return self.send(404, b"{}")
        self.send(200, self.server.page, "text/html; charset=utf-8")

    def do_POST(self):
        if (
            self.path != "/personal"
            or self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or not hmac.compare_digest(
                self.headers.get("X-Local-Session", "").encode(),
                self.server.token.encode(),
            )
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send(403, b"{}")
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 7000000 or self.headers.get("Transfer-Encoding"):
                return self.send(413, b"{}")
            self.connection.settimeout(8)
            packet = json.loads(self.rfile.read(size))
            with self.server.lock:
                result = dispatch(
                    packet,
                    self.server.call,
                    self.server.profile_file,
                    self.server.engine,
                )
            status = 200
        except Problem as exc:
            status, result = 422, {"message": str(exc)}
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OSError,
            http.client.HTTPException,
            RuntimeError,
        ):
            status, result = (
                502,
                {
                    "message": "Could not verify the Ship response. Check connectivity. A write may have partially completed."
                },
            )
        self.send(status, json.dumps(result).encode())


def server(page, expected_hash=PAGE_HASH, call=ship, *, profile_file=None, engine=None):
    if hashlib.sha256(page).hexdigest() != expected_hash:
        raise Problem("Use the matching index.html from the same DealTrace package.")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.host = f"127.0.0.1:{srv.server_port}"
    srv.token = secrets.token_hex(32)
    srv.call = call
    srv.lock = threading.Lock()
    srv.engine = engine
    srv.profile_file = profile_file or vault_path()
    srv.page = local_page(page, srv.token, engine is not None)
    return srv


if __name__ == "__main__":
    try:
        os.chdir(Path(__file__).resolve().parent)
        engine = None
        if "--full" in sys.argv:
            os.environ.update(
                OPENBLAS_NUM_THREADS="1",
                OMP_NUM_THREADS="2",
                MKL_NUM_THREADS="1",
                TOKENIZERS_PARALLELISM="false",
            )
            try:
                from dealtrace.nda.ship_reader import packaged_engine
            except ImportError:
                raise Problem(
                    "Use uv run --frozen --no-dev --python 3.12 connect.py --full to install the full reader."
                ) from None
            print(
                "Preparing full V6 models locally. The first start downloads two pinned encoders."
            )
            engine = packaged_engine()
        with server(Path("index.html").read_bytes(), engine=engine) as local:
            url = "http://" + local.host + "/"
            print(
                "DealTrace is running only on this computer at",
                url,
                "Press Ctrl+C to stop.",
            )
            webbrowser.open(url)
            local.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, Problem, ValueError) as exc:
        raise SystemExit(str(exc)) from None
