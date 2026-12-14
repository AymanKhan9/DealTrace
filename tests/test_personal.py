"""The Ship adapter is exercised against a fake account, including HTTP and retry paths."""

import hashlib
import http.client
import json
import threading

import pytest

from scripts import personal

CHECK = {"action": "check", "key": "fake-key-from-user", "database": "personal-db"}
SAVE = {
    **CHECK,
    "action": "store",
    "links": [[2, "EXCEPTION", 0], [1, "REFERENCES", 0]],
}


class Account:
    def __init__(self):
        self.calls = []
        self.collections = []
        self.links = []

    def __call__(self, key, path, body=None):
        assert key == CHECK["key"]
        self.calls.append((path, body))
        if path == "/databases/status?database=personal-db":
            return {"infra": {"ready_for_ingestion": True}}
        if path == "/byog/collections?database=personal-db":
            return {"collections": list(self.collections)}
        assert path == "/byog/query" and body["database"] == "personal-db"
        assert set(body) == {"collection", "database", "query", "params"}
        assert body["collection"].startswith("dealtrace_nda_v1_")
        if body["query"] == personal.NODES:
            self.collections.append(body["collection"])
            assert body["params"]["rows"] == [{"id": 1}, {"id": 2}, {"id": 3}]
        elif body["query"] == personal.LINKS:
            self.links = body["params"]["rows"]
            assert self.links == [
                {"src": 2, "dst": 1, "kind": "REFERENCES", "id": 1},
                {"src": 3, "dst": 1, "kind": "EXCEPTION", "id": 2},
            ]
        else:
            assert body["query"] == personal.READ
            return self.links
        return []


def test_no_saved_or_environment_key_and_no_text(monkeypatch):
    monkeypatch.setenv("HYDRADB_API_KEY", "never-use-me")
    fake = Account()
    for change in (
        {"key": ""},
        {"key": None},
        {"database": "../abc"},
        {"links": [[0, "WORDS", 2]]},
        {"links": []},
        {"filename": "private.txt"},
        {"links": [[0, "SIBLING", True]]},
    ):
        with pytest.raises(personal.Problem):
            personal.operate({**SAVE, **change}, fake)
    assert not fake.calls
    assert "ready" in personal.operate(CHECK, fake)["message"]
    assert len(fake.calls) == 2 and all(body is None for _, body in fake.calls)


def test_write_once_and_verify_every_time():
    fake = Account()
    assert "Verified 2 links" in personal.operate(SAVE, fake)["message"]
    assert len(fake.calls) == 5
    personal.operate(SAVE, fake)
    assert len(fake.calls) == 8 and len(fake.collections) == 1
    fake.links.pop()
    with pytest.raises(personal.Problem, match="Verification failed"):
        personal.operate(SAVE, fake)
    assert len(fake.collections) == 1


def test_loopback_bridge():
    page = b"<head>connect-src 'none'</head>"
    fingerprint = hashlib.sha256(page).hexdigest()
    fake = Account()
    with pytest.raises(personal.Problem):
        personal.server(page + b"x", fingerprint, fake)
    with personal.server(page, fingerprint, fake) as local:
        assert local.server_address[0] == "127.0.0.1"
        thread = threading.Thread(target=local.serve_forever, daemon=True)
        thread.start()

        def query(body=None, **headers):
            with_connection = http.client.HTTPConnection(local.host, timeout=5)
            try:
                if body is None:
                    with_connection.request("GET", "/")
                else:
                    opts = {
                        "Content-Type": "application/json",
                        "X-Local-Session": local.token,
                        "Origin": "http://" + local.host,
                        **headers,
                    }
                    with_connection.request("POST", "/personal", json.dumps(body), opts)
                response = with_connection.getresponse()
                assert response.getheader("Cache-Control") == "no-store"
                result = response.read()
                assert CHECK["key"].encode() not in result
                return response.status, result
            finally:
                with_connection.close()

        try:
            status, data = query()
            assert (
                status == 200
                and local.token.encode() in data
                and b"connect-src 'self'" in data
            )
            assert query(SAVE, Origin="https://example.org")[0] == 403
            assert query(SAVE, **{"X-Local-Session": "bad"})[0] == 403
            assert query(SAVE, Host="example.org")[0] == 403
            assert not fake.calls
            assert query(CHECK)[0] == 200
            assert b"Verified 2" in query(SAVE)[1]

            def broken(*_):
                raise OSError(CHECK["key"])

            local.call = broken
            assert query(CHECK)[0] == 502
        finally:
            local.shutdown()
            thread.join(2)


def sealed():
    import base64
    import secrets

    return {
        k: base64.b64encode(secrets.token_bytes(n)).decode()
        for k, n in [("salt", 16), ("iv", 12), ("ciphertext", 110)]
    }


def test_local_key_record_survives_port_change_and_forget_is_guarded(tmp_path):
    import os

    path = tmp_path / "profile" / "saved.json"
    first = sealed()

    def run(req):
        return personal.dispatch(req, None, path, None)

    assert run({"action": "load"}) == {"record": None}
    with pytest.raises(personal.Problem):
        run({"action": "save", "record": {**first, "key": "forbidden"}})
    assert not path.exists()
    assert run({"action": "save", "record": first})["saved"]
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0
    with pytest.raises(personal.Problem):
        run({"action": "save", "record": sealed()})
    with pytest.raises(personal.Problem):
        run({"action": "forget", "record": sealed()})
    assert personal.profile({"action": "load"}, path)["record"] == first
    assert run({"action": "forget", "record": first})["forgotten"]
    assert not path.exists()


def test_full_requests_require_permission_and_verified_readback(tmp_path):
    import base64

    fake = Account()
    raw = b"Sensitive document wording"
    req = {
        **CHECK,
        "action": "full",
        "source": base64.b64encode(raw).decode(),
        "format": "txt",
        "confirm": True,
    }

    def engine(data, kind, transfer):
        assert data == raw and kind == "txt"
        links, name = transfer(SAVE["links"])
        assert links == [(1, "REFERENCES", 0), (2, "EXCEPTION", 0)]
        return name

    for packet in (
        {**req, "confirm": False},
        {**req, "key": ""},
        {**req, "format": "pdf"},
        {**req, "extra": "unexpected"},
    ):
        with pytest.raises(personal.Problem):
            personal.dispatch(packet, fake, tmp_path / "profile", engine)
    with pytest.raises(personal.Problem):
        personal.dispatch(req, fake, tmp_path / "profile", None)
    assert fake.calls == []
    assert personal.dispatch(req, fake, tmp_path / "profile", engine).startswith(
        "dealtrace_nda"
    )
    assert raw.decode() not in str(fake.calls) and req["source"] not in str(fake.calls)
    fake.links.pop()
    with pytest.raises(personal.Problem, match="Verification failed"):
        personal.dispatch(req, fake, tmp_path / "profile", engine)


def test_workspace_local_key_api(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from dealtrace.nda import personal_api

    path = tmp_path / "sealed.json"
    monkeypatch.setattr(personal, "vault_path", lambda: path)
    fake = Account()
    monkeypatch.setattr(personal, "ship", fake)
    monkeypatch.setattr(personal_api, "ROOT", tmp_path)
    page = tmp_path / "web/dist/browser/index.html"
    page.parent.mkdir(parents=True)
    page.write_text("<head>connect-src 'none'</head>")
    app = FastAPI()
    app.include_router(personal_api.router)
    app.state.graph_receipt = {"store": "local"}
    origin = "http://127.0.0.1:8731"
    local = TestClient(app, base_url=origin, client=("127.0.0.1", 123))
    outside = TestClient(app, base_url=origin, client=("203.0.113.10", 123))
    assert "local-session" not in outside.get("/browser/").text
    assert 'data-full="yes"' in local.get("/browser/").text
    h = {"X-Local-Session": personal_api.TOKEN, "Origin": origin}
    for c, headers in [
        (outside, h),
        (local, {**h, "Origin": "https://example.org"}),
        (local, {"Origin": origin}),
    ]:
        assert c.post("/personal", json=CHECK, headers=headers).status_code == 403
    assert not fake.calls
    value = sealed()
    for action in ("save", "load", "forget"):
        packet = {"action": action}
        if action != "load":
            packet["record"] = value
        result = local.post("/personal", json=packet, headers=h)
        assert result.status_code == 200
        if action == "load":
            assert result.json()["record"] == value
    assert not fake.calls and not path.exists()
    assert local.post("/personal", json=CHECK, headers=h).status_code == 200
    assert len(fake.calls) == 2
    app.state.graph_receipt = {"store": "ship"}
    assert "local-session" not in local.get("/browser/").text
    assert local.post("/personal", json=CHECK, headers=h).status_code == 403
