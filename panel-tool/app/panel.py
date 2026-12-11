"""Default panel state + CT-related helpers.

The CircuitSetup 6CH+1addon board hardware fixes the port→chip mapping. Slugs
on the user's CT array are derived from the labels they enter in the UI (or
auto-filled from a stock template on first boot).
"""
from __future__ import annotations

import re
from typing import Any

# port -> (chip_id, voltage-ref index on that chip)
PORT_TO_CHIP: dict[int, tuple[str, str]] = {
    1: ("meter_1_3", "1"),
    2: ("meter_1_3", "1"),
    3: ("meter_1_3", "1"),
    4: ("meter_4_6", "2"),
    5: ("meter_4_6", "2"),
    6: ("meter_4_6", "2"),
    7: ("addon1_7_9", "1"),
    8: ("addon1_7_9", "1"),
    9: ("addon1_7_9", "1"),
    10: ("addon1_10_12", "2"),
    11: ("addon1_10_12", "2"),
    12: ("addon1_10_12", "2"),
}

CHIPS: dict[str, dict[str, Any]] = {
    "meter_1_3":    {"vsuf": "1", "label": "Meter 1–3 (mains chip)", "ports": [1, 2, 3]},
    "meter_4_6":    {"vsuf": "2", "label": "Meter 4–6",              "ports": [4, 5, 6]},
    "addon1_7_9":   {"vsuf": "1", "label": "Addon1 7–9",             "ports": [7, 8, 9]},
    "addon1_10_12": {"vsuf": "2", "label": "Addon1 10–12",           "ports": [10, 11, 12]},
}

# ESPHome's web-server entity slug uses hyphens in the chip name (because the
# upstream YAML labels them "Meter 1-3" etc.), but Home Assistant flattens those
# hyphens back to underscores when generating entity_ids. So we keep a separate
# lookup for the ESPHome-direct slug form.
CHIP_ESPHOME_SLUG: dict[str, str] = {
    "meter_1_3":    "meter_1-3",
    "meter_4_6":    "meter_4-6",
    "addon1_7_9":   "addon1_7-9",
    "addon1_10_12": "addon1_10-12",
}

CT_MODEL_CAL: dict[str, str] = {
    "SCT-013-030": "8650",
    "SCT-013-100": "8650",
    "SCT-013-000": "29600",
    "SCT-024":     "55036",  # 200A/50mA
}

CAL_BUTTONS: dict[str, tuple[str, str]] = {
    "offset_run":         ("1_run",   "_offset_cal"),
    "power_offset_run":   ("2_run",   "_power_offset_cal"),
    "gain_run":           ("3_run",   "_gain_cal"),
    "offset_clear":       ("z1_clear", "_offset_cal"),
    "power_offset_clear": ("z2_clear", "_power_offset_cal"),
    "gain_clear":         ("z3_clear", "_gain_cal"),
}

# Per-transport button slug builders. ESPHome and HA agree on underscores
# elsewhere but ESPHome doubles the separator after the leading step number
# ("1__run_meter_1-3_offset_cal") and uses hyphens in the chip slug. HA flattens
# both to single underscores ("button.<prefix>_1_run_meter_1_3_offset_cal").
def esphome_button_slug(action: str, chip_id: str) -> str:
    kind, suffix = CAL_BUTTONS[action]                  # kind = "1_run" / "z1_clear"
    step, verb = kind.split("_", 1)
    return f"{step}__{verb}_{CHIP_ESPHOME_SLUG[chip_id]}{suffix}"


def ha_button_entity(prefix: str, action: str, chip_id: str) -> str:
    kind, suffix = CAL_BUTTONS[action]
    return f"button.{prefix}_{kind}_{chip_id}{suffix}"


def slugify(label: str, port: int) -> str:
    s = label.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or f"ct{port}"


SLUG_RE = re.compile(r"^[a-z0-9_]+$")

# Fields that end up on a single line of the exported firmware YAML (or a
# comment on one). A newline in any of them would let a label inject
# arbitrary YAML — including lambda: C++ — into what the user flashes.
_ONE_LINE_FIELDS = ("label", "tapeLabel", "model")


def _one_line(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return re.sub(r"[\x00-\x1f\x7f]+", " ", value)


def chip_for_port(port: int) -> tuple[str, str]:
    return PORT_TO_CHIP[port]


def _bk(pos: int, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "pos": pos,
        "wireLabel": "",
        "houseLabel": "",
        "amperage": 20,
        "tiedToNext": False,
        "gfci": False,
        "ctId": None,
        "notes": "",
    }
    base.update(kw)
    return base


def default_cts() -> list[dict[str, Any]]:
    """Generic CT inventory — labels are placeholders for the user to edit."""
    out = []
    for port in range(1, 13):
        if port == 1:
            label, model = "L1 Mains", "SCT-013-000"
        elif port == 2:
            label, model = "L2 Mains", "SCT-013-000"
        else:
            label, model = f"Circuit {port}", "SCT-013-030"
        out.append({
            "id": f"ct{port}",
            "slug": slugify(label, port),
            "label": label,
            "tapeLabel": "",
            "model": model,
            "port": port,
            "is240": False,
            "notes": "",
        })
    return out


def default_panel() -> dict[str, Any]:
    """Empty-ish 30-slot panel (15 left + 15 right). Users edit through the UI."""
    return {
        "cts": default_cts(),
        "left": [_bk(p) for p in range(1, 16)],
        "right": [_bk(p) for p in range(1, 16)],
    }


# ---------------------------------------------------------------------------
# Validation of client-supplied panel state (POST /api/panel)
# ---------------------------------------------------------------------------

class PanelValidationError(ValueError):
    """A client-supplied panel field is the wrong type or out of range."""


# Sane bounds. Residential panels top out well under 100 slots and 400 A
# service; ports are the twelve CT inputs on the board.
POS_RANGE = (1, 100)
AMPERAGE_RANGE = (1, 400)
PORT_RANGE = (min(PORT_TO_CHIP), max(PORT_TO_CHIP))
MAX_CTS = 64
MAX_BREAKERS_PER_SIDE = 100
MAX_TEXT_LEN = 4000

# CT ids are short slug-like strings ("ct3", "ct-13", "hot_water_heater").
# They're rendered into HTML attributes and matched against breaker ctIds,
# so pin them to a shape that can't carry markup.
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_CT_TEXT_FIELDS = ("label", "tapeLabel", "model", "notes", "slug")
_BK_TEXT_FIELDS = ("wireLabel", "houseLabel", "notes")


def _coerce_int(value: Any, field: str, lo: int, hi: int) -> int:
    """Accept an int (or an integral float / digit string) within [lo, hi]."""
    if isinstance(value, bool):
        raise PanelValidationError(f"{field}: expected an integer, got a boolean")
    if isinstance(value, int):
        n = value
    elif isinstance(value, float) and value.is_integer():
        n = int(value)
    elif isinstance(value, str) and len(value) <= 32 and re.fullmatch(r"-?[0-9]{1,6}", value.strip()):
        n = int(value.strip())
    else:
        raise PanelValidationError(f"{field}: expected an integer, got {value!r:.40}")
    if not lo <= n <= hi:
        raise PanelValidationError(f"{field}: {n} is outside {lo}–{hi}")
    return n


def _coerce_bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise PanelValidationError(f"{field}: expected true/false, got {value!r:.40}")


def _check_text(obj: dict[str, Any], keys: tuple[str, ...], where: str) -> None:
    for key in keys:
        if key not in obj or obj[key] is None and key == "slug":
            continue
        val = obj[key]
        if not isinstance(val, str):
            raise PanelValidationError(f"{where}.{key}: expected a string")
        if len(val) > MAX_TEXT_LEN:
            raise PanelValidationError(f"{where}.{key}: longer than {MAX_TEXT_LEN} characters")


def _check_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not ID_RE.match(value):
        raise PanelValidationError(f"{field}: must be 1–64 letters, digits, '_' or '-'")
    return value


def validate_panel(data: Any) -> dict[str, Any]:
    """Type-check and coerce client-supplied panel state.

    Raises PanelValidationError on anything malformed. Numeric fields come
    back as real ints, so the stored panel never carries strings (or markup)
    where the UI and the YAML export expect numbers. Missing fields are left
    for normalize_panel() to default.
    """
    if not isinstance(data, dict):
        raise PanelValidationError("panel: expected a JSON object")

    if "cts" in data:
        cts = data["cts"]
        if not isinstance(cts, list) or len(cts) > MAX_CTS:
            raise PanelValidationError(f"cts: expected a list of at most {MAX_CTS} CTs")
        for i, ct in enumerate(cts):
            where = f"cts[{i}]"
            if not isinstance(ct, dict):
                raise PanelValidationError(f"{where}: expected an object")
            if "id" in ct:
                _check_id(ct["id"], f"{where}.id")
            if ct.get("port") in (None, ""):
                if "port" in ct:
                    ct["port"] = None
            else:
                ct["port"] = _coerce_int(ct["port"], f"{where}.port", *PORT_RANGE)
            if "is240" in ct:
                ct["is240"] = _coerce_bool(ct["is240"], f"{where}.is240")
            _check_text(ct, _CT_TEXT_FIELDS, where)

    for side in ("left", "right"):
        if side not in data:
            continue
        breakers = data[side]
        if not isinstance(breakers, list) or len(breakers) > MAX_BREAKERS_PER_SIDE:
            raise PanelValidationError(f"{side}: expected a list of at most {MAX_BREAKERS_PER_SIDE} breakers")
        for i, bk in enumerate(breakers):
            where = f"{side}[{i}]"
            if not isinstance(bk, dict):
                raise PanelValidationError(f"{where}: expected an object")
            if "pos" not in bk:
                raise PanelValidationError(f"{where}.pos: required")
            bk["pos"] = _coerce_int(bk["pos"], f"{where}.pos", *POS_RANGE)
            if "amperage" in bk:
                bk["amperage"] = _coerce_int(bk["amperage"], f"{where}.amperage", *AMPERAGE_RANGE)
            if bk.get("ctId") is not None:
                _check_id(bk["ctId"], f"{where}.ctId")
            for flag in ("tiedToNext", "tied", "gfci"):
                if flag in bk:
                    bk[flag] = _coerce_bool(bk[flag], f"{where}.{flag}")
            _check_text(bk, _BK_TEXT_FIELDS, where)
    return data


def normalize_panel(data: dict[str, Any]) -> dict[str, Any]:
    """Fill in any missing fields the UI expects. Tolerates older shapes."""
    if "cts" not in data:
        data["cts"] = default_cts()
    for ct in data["cts"]:
        ct.setdefault("label", "")
        ct.setdefault("tapeLabel", "")
        ct.setdefault("model", "SCT-013-030")
        ct.setdefault("port", None)
        ct.setdefault("is240", False)
        ct.setdefault("notes", "")
        for key in _ONE_LINE_FIELDS:
            ct[key] = _one_line(ct[key])
        # The slug is interpolated into device URL paths; never trust a
        # client-supplied one that isn't slug-shaped.
        if not isinstance(ct.get("slug"), str) or not SLUG_RE.match(ct["slug"]):
            ct["slug"] = ""
        if not ct.get("slug"):
            ct["slug"] = slugify(ct.get("label") or ct.get("id") or "", ct.get("port") or 0)
    for side in ("left", "right"):
        if side not in data:
            data[side] = [_bk(p) for p in range(1, 16)]
            continue
        for bk in data[side]:
            if "tied" in bk and "tiedToNext" not in bk:
                bk["tiedToNext"] = bk.pop("tied")
            bk.setdefault("tiedToNext", False)
            bk.setdefault("gfci", False)
            bk.setdefault("wireLabel", "")
            bk.setdefault("houseLabel", "")
            bk.setdefault("amperage", 20)
            bk.setdefault("ctId", None)
            bk.setdefault("notes", "")
    return data


def channels_from_panel(panel_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive the runtime CHANNELS list (used to query the device for state)
    from the user-edited cts array."""
    by_port = {ct["port"]: ct for ct in panel_data.get("cts", []) if ct.get("port")}
    out = []
    for port in range(1, 13):
        ct = by_port.get(port)
        if not ct:
            continue
        chip, vsuf = PORT_TO_CHIP[port]
        out.append({
            "ct": port,
            "slug": ct.get("slug") or slugify(ct.get("label", ""), port),
            "chip": chip,
            "vsuf": vsuf,
            "is240": bool(ct.get("is240")),
            "label": ct.get("label", ""),
            "model": ct.get("model", ""),
        })
    return out


def yaml_export(panel_data: dict[str, Any]) -> str:
    by_port = {ct["port"]: ct for ct in panel_data.get("cts", []) if ct.get("port")}
    lines = [
        "## Generated by panel-tool",
        "## Paste into your energy_meter.yaml under `substitutions:`",
        "",
    ]
    for port in range(1, 13):
        ct = by_port.get(port)
        label = (ct.get("label") if ct else "") or f"CT{port}"
        tags = []
        if ct and ct.get("tapeLabel"):
            tags.append(f"tape={ct['tapeLabel']}")
        if ct and ct.get("model"):
            tags.append(ct["model"])
        comment = ("  # " + ", ".join(tags)) if tags else ""
        lines.append(f"  ct{port}_name: {label}{comment}")
    lines.append("")
    for port in range(1, 13):
        ct = by_port.get(port)
        cal = CT_MODEL_CAL.get(ct.get("model"), "8650") if ct else "8650"
        model = (ct.get("model") if ct else "") or "unset"
        lines.append(f"  current_cal_ct{port}: '{cal}'  # {model}")
    return "\n".join(lines)
