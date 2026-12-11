"""Server-side validation of client-supplied panel fields and URL settings."""
from __future__ import annotations

import json

import pytest

from app import client
from app import panel as panel_mod
from app.panel import PanelValidationError, validate_panel

from .test_http import _get, _post, server  # noqa: F401  (fixture re-export)


# ---------------------------------------------------------------------------
# validate_panel unit tests
# ---------------------------------------------------------------------------

def _bk(**kw):
    base = {"pos": 1, "amperage": 20, "ctId": None, "tiedToNext": False, "gfci": False,
            "wireLabel": "", "houseLabel": "", "notes": ""}
    base.update(kw)
    return base


def test_default_panel_is_valid() -> None:
    p = panel_mod.default_panel()
    assert validate_panel(p) == panel_mod.default_panel()


def test_existing_slug_style_ids_are_accepted() -> None:
    # Live data uses descriptive ids, not just ctN.
    p = {"cts": [{"id": "hot_water_heater", "port": 11, "label": "HWH", "is240": False},
                 {"id": "ct-13", "port": None}],
         "left": [_bk(pos=3, ctId="hot_water_heater", amperage=30)], "right": []}
    out = validate_panel(p)
    assert out["cts"][0]["id"] == "hot_water_heater"
    assert out["left"][0]["ctId"] == "hot_water_heater"


@pytest.mark.parametrize("value, expected", [(20, 20), ("30", 30), (" 15 ", 15), (50.0, 50)])
def test_amperage_is_coerced_to_int(value, expected) -> None:
    out = validate_panel({"left": [_bk(amperage=value)]})
    assert out["left"][0]["amperage"] == expected
    assert type(out["left"][0]["amperage"]) is int


@pytest.mark.parametrize("value", [0, -5, 401, 10_000, 20.5, True, None, "20A",
                                   "<img src=x onerror=alert(1)>", [20], {"a": 1}])
def test_bad_amperage_rejected(value) -> None:
    with pytest.raises(PanelValidationError, match="amperage"):
        validate_panel({"left": [_bk(amperage=value)]})


@pytest.mark.parametrize("value", [0, 101, "x", None, False, 1.5])
def test_bad_pos_rejected(value) -> None:
    with pytest.raises(PanelValidationError, match="pos"):
        validate_panel({"right": [_bk(pos=value)]})


def test_missing_pos_rejected() -> None:
    bk = _bk()
    del bk["pos"]
    with pytest.raises(PanelValidationError, match="pos"):
        validate_panel({"left": [bk]})


def test_port_coerced_and_blank_means_unplugged() -> None:
    out = validate_panel({"cts": [{"id": "a", "port": "7"}, {"id": "b", "port": ""}, {"id": "c", "port": None}]})
    assert [c["port"] for c in out["cts"]] == [7, None, None]


@pytest.mark.parametrize("value", [0, 13, -1, "1; DROP", True, 3.3])
def test_bad_port_rejected(value) -> None:
    with pytest.raises(PanelValidationError, match="port"):
        validate_panel({"cts": [{"id": "a", "port": value}]})


@pytest.mark.parametrize("value", ['x" onclick="alert(1)', "", "a" * 65, 7, None, "<b>"])
def test_bad_ct_id_rejected(value) -> None:
    with pytest.raises(PanelValidationError, match="id"):
        validate_panel({"cts": [{"id": value, "port": 1}]})


def test_bad_breaker_ct_id_rejected() -> None:
    with pytest.raises(PanelValidationError, match="ctId"):
        validate_panel({"left": [_bk(ctId='"><script>')]})


@pytest.mark.parametrize("payload", [
    [], "x", {"cts": "nope"}, {"left": {"pos": 1}}, {"left": ["x"]}, {"cts": [1]},
    {"left": [_bk(gfci="yes")]}, {"cts": [{"id": "a", "is240": 1}]},
    {"left": [_bk(wireLabel=5)]}, {"cts": [{"id": "a", "label": ["x"]}]},
    {"left": [_bk(notes="x" * 5000)]},
    {"left": [_bk(pos=i % 100 + 1) for i in range(101)]},
])
def test_malformed_shapes_rejected(payload) -> None:
    with pytest.raises(PanelValidationError):
        validate_panel(payload)


# ---------------------------------------------------------------------------
# HTTP: POST /api/panel
# ---------------------------------------------------------------------------

def test_post_panel_rejects_bad_amperage_with_400(server: str) -> None:  # noqa: F811
    code, data = _post(server, "/api/panel", {"left": [_bk(amperage="<svg onload=alert(1)>")]})
    assert code == 400
    assert "amperage" in data["error"]
    # Nothing was stored: the default panel still comes back.
    _, _, body = _get(server, "/api/panel")
    assert json.loads(body)["left"][0]["amperage"] == 20


def test_post_panel_rejects_bad_port_and_id(server: str) -> None:  # noqa: F811
    code, _ = _post(server, "/api/panel", {"cts": [{"id": "a", "port": 99}]})
    assert code == 400
    code, _ = _post(server, "/api/panel", {"cts": [{"id": "a b", "port": 1}]})
    assert code == 400


def test_post_panel_stores_coerced_ints(server: str) -> None:  # noqa: F811
    code, _ = _post(server, "/api/panel", {
        "cts": [{"id": "fridge", "port": "3", "label": "Fridge"}],
        "left": [_bk(pos="2", amperage="15", ctId="fridge")],
        "right": [],
    })
    assert code == 200
    _, _, body = _get(server, "/api/panel")
    p = json.loads(body)
    assert p["cts"][0]["port"] == 3
    assert p["left"][0]["pos"] == 2 and p["left"][0]["amperage"] == 15


def test_full_default_panel_round_trips(server: str) -> None:  # noqa: F811
    _, _, body = _get(server, "/api/panel")
    original = json.loads(body)
    code, _ = _post(server, "/api/panel", original)
    assert code == 200
    _, _, body = _get(server, "/api/panel")
    assert json.loads(body) == original


# ---------------------------------------------------------------------------
# URL scheme allowlist
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["http://meter.local", "https://ha.example:8123/", "HTTP://192.168.1.50"])
def test_is_http_url_accepts(url) -> None:
    assert client.is_http_url(url)


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "JavaScript:alert(1)", " javascript:alert(1)", "data:text/html,<b>x</b>",
    "file:///etc/passwd", "ftp://host/", "//meter.local", "meter.local", "http://", "vbscript:x",
])
def test_is_http_url_rejects(url) -> None:
    assert not client.is_http_url(url)


@pytest.mark.parametrize("key", ["esphome_url", "ha_url"])
@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "file:///etc/passwd"])
def test_settings_reject_non_http_urls(server: str, key: str, url: str) -> None:  # noqa: F811
    code, data = _post(server, "/api/settings", {key: url, "voltage_default": "121"})
    assert code == 400
    assert key in data["error"]
    # The whole request was refused — the other key wasn't stored either.
    _, _, body = _get(server, "/api/settings")
    s = json.loads(body)
    assert s[key] == "" and s["voltage_default"] == ""


def test_settings_reject_non_string_url(server: str) -> None:  # noqa: F811
    code, _ = _post(server, "/api/settings", {"esphome_url": ["http://x"]})
    assert code == 400


def test_settings_allow_clearing_url(server: str) -> None:  # noqa: F811
    assert _post(server, "/api/settings", {"ha_url": "http://ha.local:8123"})[0] == 200
    assert _post(server, "/api/settings", {"ha_url": ""})[0] == 200
    _, _, body = _get(server, "/api/settings")
    assert json.loads(body)["ha_url"] == ""


def test_client_refuses_stored_non_http_url() -> None:
    # A bad value stored before validation existed must never be opened.
    from app import db
    db.set_setting("esphome_url", "file:///etc/passwd")
    with pytest.raises(client.DeviceError, match="http"):
        client.fetch_state(panel_mod.default_panel())
    with pytest.raises(client.DeviceError, match="http"):
        client.set_ref_current(panel_mod.default_panel()["cts"][2]["slug"], 15)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "data:,x", "ftp://h/x"])
def test_low_level_http_refuses_non_http(url: str) -> None:
    with pytest.raises(client.DeviceError):
        client._http("GET", url)
