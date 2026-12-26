"""HTTP-layer smoke tests — boot the server in a thread, hit it with urllib."""
from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from contextlib import closing
from http.server import HTTPServer

import pytest


def _free_port() -> int:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server():
    from app.server import Handler
    port = _free_port()
    httpd = HTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    # Tiny grace period for the listener to come up.
    time.sleep(0.05)
    yield base
    httpd.shutdown()
    httpd.server_close()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def http_error_302(self, req, fp, code, msg, headers): raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)
    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _get(base: str, path: str, *, allow_redirects: bool = False) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(f"{base}{path}")
    opener = urllib.request.build_opener(_NoRedirectHandler) if not allow_redirects else urllib.request.build_opener()
    try:
        r = opener.open(req)
        return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.status, dict(e.headers), e.read()


def _post(base: str, path: str, payload: dict) -> tuple[int, dict]:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(f"{base}{path}", data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        r = urllib.request.urlopen(req)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.status, json.loads(e.read() or b"{}")


def test_health(server: str) -> None:
    code, _, body = _get(server, "/api/health")
    assert code == 200
    assert json.loads(body) == {"ok": True}


def test_version_endpoint_matches_page_build_id(server: str) -> None:
    from app.server import BUILD_ID
    code, headers, body = _get(server, "/api/version")
    assert code == 200
    assert headers["Cache-Control"] == "no-store"
    assert json.loads(body) == {"build": BUILD_ID}
    assert len(BUILD_ID) == 12

    _, headers, page = _get(server, "/setup")
    assert headers["Cache-Control"] == "no-store"
    assert f'<meta name="build-id" content="{BUILD_ID}">'.encode() in page
    assert b'fetch("/api/version"' in page
    assert page.count(b"</head>") == 1


def test_static_serves_only_shipped_files(server: str) -> None:
    code, _, body = _get(server, "/static/version-check.js")
    assert code == 200 and b"build-id" in body
    for path in ("/static/../app/config.py", "/static/%2e%2e/app/config.py", "/static/nope.js"):
        code, _, _ = _get(server, path)
        assert code == 404


def test_build_id_changes_with_static_files(tmp_path, monkeypatch) -> None:
    from app import server as srv
    (tmp_path / "index.html").write_text("<html><head></head></html>")
    monkeypatch.setattr(srv, "STATIC_DIR", tmp_path)
    first = srv._compute_build_id()
    assert srv._compute_build_id() == first
    (tmp_path / "app.js").write_text("console.log(1)")
    assert srv._compute_build_id() != first


def test_security_headers(server: str) -> None:
    _, headers, _ = _get(server, "/setup")
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "same-origin"


def test_unconfigured_root_redirects_to_setup(server: str) -> None:
    code, headers, _ = _get(server, "/")
    assert code == 303
    assert headers.get("Location") == "/setup"


def test_setup_page_is_always_reachable(server: str) -> None:
    code, _, body = _get(server, "/setup")
    assert code == 200
    assert b"<form id=\"setup-form\"" in body


def test_settings_round_trip_with_redaction(server: str) -> None:
    code, data = _post(server, "/api/settings", {"esphome_url": "http://meter.local", "ha_token": "tok-xyz"})
    assert code == 200
    assert data["configured"] is True

    code, _, body = _get(server, "/api/settings")
    assert code == 200
    settings = json.loads(body)
    assert settings["esphome_url"] == "http://meter.local"
    # ha_token is a secret — it must NOT be returned in plaintext.
    assert settings["ha_token"] == "__set__"


def _ha_token_state(base: str) -> str:
    return json.loads(_get(base, "/api/settings")[2]).get("ha_token") or ""


def test_ha_token_is_tied_to_ha_url(server: str) -> None:
    _post(server, "/api/settings", {"ha_url": "http://ha.local:8123", "ha_token": "tok-xyz"})
    assert _ha_token_state(server) == "__set__"
    # Same URL again (as the setup form sends it), other settings: token stays.
    _post(server, "/api/settings", {"ha_url": "http://ha.local:8123/", "ha_token": "__set__"})
    _post(server, "/api/settings", {"voltage_default": "120"})
    assert _ha_token_state(server) == "__set__"
    # New URL without a token: the old token is dropped.
    code, _ = _post(server, "/api/settings", {"ha_url": "http://other.local:8123"})
    assert code == 200
    assert _ha_token_state(server) == ""
    # New URL with its token: stored.
    _post(server, "/api/settings", {"ha_url": "http://ha.local:8123", "ha_token": "tok-2"})
    assert _ha_token_state(server) == "__set__"
    from app import db
    assert db.get_setting("ha_token") == "tok-2"


def test_root_serves_index_after_configure(server: str) -> None:
    _post(server, "/api/settings", {"esphome_url": "http://meter.local"})
    code, _, body = _get(server, "/")
    assert code == 200
    assert b"<title>Energy Monitor Panel Tool</title>" in body


def test_panel_default_returned_when_db_empty(server: str) -> None:
    code, _, body = _get(server, "/api/panel")
    assert code == 200
    p = json.loads(body)
    assert len(p["cts"]) == 12 and len(p["left"]) == 15 and len(p["right"]) == 15


def test_panel_save_and_reload(server: str) -> None:
    _, original = _post(server, "/api/panel", {})  # writes default-after-normalize
    code, data = _post(server, "/api/panel", {
        "cts": [{"port": 1, "label": "L1 Mains", "model": "SCT-024"}],
        "left": [{"pos": 1, "wireLabel": "Test"}],
        "right": [{"pos": 1}],
    })
    assert code == 200 and data["ok"] is True
    code, _, body = _get(server, "/api/panel")
    p = json.loads(body)
    assert p["left"][0]["wireLabel"] == "Test"
    assert p["cts"][0]["model"] == "SCT-024"


def test_state_endpoint_says_unconfigured_with_502(server: str) -> None:
    # Without esphome_url set the device client will refuse.
    code, _, body = _get(server, "/api/state")
    assert code == 502
    assert b"not configured" in body.lower()


def _raw_post(base: str, path: str, body: bytes, headers: dict[str, str]) -> int:
    req = urllib.request.Request(f"{base}{path}", data=body, headers=headers, method="POST")
    try:
        return urllib.request.urlopen(req).status
    except urllib.error.HTTPError as e:
        return e.status


def test_post_rejects_non_json_content_type(server: str) -> None:
    # A cross-site <form enctype="text/plain"> can't set application/json.
    code = _raw_post(server, "/api/settings", b'{"ha_url": "http://evil"}', {"Content-Type": "text/plain"})
    assert code == 403


def test_post_rejects_cross_origin(server: str) -> None:
    body = json.dumps({"ha_url": "http://evil"}).encode()
    code = _raw_post(server, "/api/settings", body,
                     {"Content-Type": "application/json", "Origin": "http://evil.example"})
    assert code == 403
    code = _raw_post(server, "/api/settings", body,
                     {"Content-Type": "application/json", "Sec-Fetch-Site": "cross-site"})
    assert code == 403


def test_post_allows_same_origin(server: str) -> None:
    host = server.split("://", 1)[1]
    code = _raw_post(server, "/api/settings", json.dumps({"voltage_default": "120"}).encode(),
                     {"Content-Type": "application/json", "Origin": f"http://{host}",
                      "Sec-Fetch-Site": "same-origin"})
    assert code == 200
