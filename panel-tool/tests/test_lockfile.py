"""Guard: rebuilds must not drift. The image installs uv.lock with `uv sync --frozen`, so every
runtime package has to be locked there at one exact version and the lock has to match
pyproject.toml, and the Postgres driver and SQLAlchemy cap that the 2026-10-31 crash-loop
taught us about must stay in place."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = "panel-tool"


def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _specs(specs):
    out = {}
    for spec in specs:
        m = re.match(r"^\s*([A-Za-z0-9._-]+)\s*(.*)$", spec)
        assert m, f"pyproject.toml requirement is malformed: {spec!r}"
        out[_norm(m.group(1))] = m.group(2).replace(" ", "")
    return out


def _pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text())


def _pyproject_deps():
    return _specs(_pyproject()["project"]["dependencies"])


def _pyproject_constraints():
    """[tool.uv] constraint-dependencies: caps that bind every `uv lock`, where Dependabot's
    pin rewrites can't drop them."""
    return _specs(_pyproject().get("tool", {}).get("uv", {}).get("constraint-dependencies", []))


def _lock():
    return tomllib.loads((ROOT / "uv.lock").read_text())


def _lock_packages():
    return {_norm(p["name"]): p for p in _lock()["package"]}


def _lockfile():
    """Exact versions of the runtime closure: what `uv sync --frozen --no-dev` installs."""
    packages = _lock_packages()
    pins, todo = {}, [d["name"] for d in packages[PROJECT].get("dependencies", [])]
    while todo:
        name = _norm(todo.pop())
        if name in pins:
            continue
        assert name in packages, f"{name} is a runtime dependency but is missing from uv.lock"
        pins[name] = packages[name]["version"]
        todo.extend(d["name"] for d in packages[name].get("dependencies", []))
    return pins


def test_every_lockfile_entry_is_pinned():
    pins = _lockfile()
    assert pins
    for name, version in pins.items():
        assert re.fullmatch(r"[0-9][0-9A-Za-z.+!-]*", version), f"{name} is not locked to one version: {version!r}"
    # The lock must be generated from the current pyproject.toml (the old requirements.txt
    # was compiled from requirements.in), or `uv sync --frozen` installs stale pins.
    locked = {
        _norm(d["name"]): d.get("specifier", "").replace(" ", "")
        for d in _lock_packages()[PROJECT]["metadata"]["requires-dist"]
    }
    assert locked == _pyproject_deps(), "uv.lock is stale: run `uv lock` and commit it"
    lock_constraints = {
        _norm(c["name"]): c.get("specifier", "").replace(" ", "")
        for c in _lock().get("manifest", {}).get("constraints", [])
    }
    assert lock_constraints == _pyproject_constraints(), "uv.lock is stale: run `uv lock` and commit it"


def test_postgres_driver_is_locked():
    assert "psycopg2-binary" in _lockfile()


def test_sqlalchemy_stays_below_2_1():
    major, minor = (int(x) for x in _lockfile()["sqlalchemy"].split(".")[:2])
    assert (major, minor) < (2, 1)
    assert "<2.1" in _pyproject_constraints().get("sqlalchemy", ""), (
        "pyproject.toml lost the SQLAlchemy <2.1 cap ([tool.uv] constraint-dependencies)"
    )


def test_direct_dependencies_are_capped():
    for name, spec in _pyproject_deps().items():
        assert "<" in spec or "==" in spec, f"pyproject.toml dependency has no upper bound: {name}{spec}"
