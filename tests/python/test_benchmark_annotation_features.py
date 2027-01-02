"""CPython oracles for the typing benchmark operations."""
import json
from pathlib import Path
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "benchmarks" / "python" / "features" / "annotations.py"

# Each round i contributes slope * i + offset.
CONTRIBUTIONS = {
    "python.typing.static-declarations": (3, 2),
    "python.typing.annotation-scopes": (0, 3),
    "python.typing.lazy-aliases": (0, 2),
    "python.typing.protocol-annotations": (3, 5),
    "python.types.generic-alias-and-union": (1, 6),
    "python.typing.abc-alias-bases": (1, 3),
    "python.typing.cast-operands": (1, 2),
    "python.typing.generic-runtime": (1, 2),
    "python.typing.namedtuple-fields": (3, 5),
    "python.typing.bare-container-aliases": (1, 9),
    "python.typing.structural-imports": (3, 1),
    "python.typing.class-values-and-container-aliases": (1, 11),
    "python.typing.private-names": (1, 4),
    "python.typing.decorators": (1, 3),
    "python.typing.type-checking-in-class-code": (1, 3),
    "python.typing.names-in-modules": (1, 3),
}


@pytest.fixture
def workload():
    return runpy.run_path(str(PROGRAM))


def test_annotation_cases_match_the_supported_inventory(workload, capsys, monkeypatch):
    inventory = json.loads((ROOT / "specs/features/python.json").read_text())
    supported = {
        row["id"] for row in inventory["features"]
        if row.get("implementation", {}).get("status", row.get("status")) == "supported"
        and (row["id"].startswith("python.typing.") or row["id"] == "python.types.generic-alias-and-union")
    }
    monkeypatch.syspath_prepend(str(PROGRAM.parent))
    cases = dict(workload["CASES"])
    for group in ("declarations", "class_namespaces"):
        others = runpy.run_path(str(PROGRAM.with_name(group + ".py")))["CASES"]
        assert cases.keys().isdisjoint(others)
        cases.update((key, value) for key, value in others.items() if key.startswith("python.typing."))
    assert set(cases) == set(CONTRIBUTIONS) == supported
    assert len({op for op, expected in cases.values()}) == len(cases)
    for feature, (operation, expected) in cases.items():
        slope, offset = CONTRIBUTIONS[feature]
        for count in (0, 1, 9, 64):
            actual = operation(count)
            assert type(actual) is int
            assert actual == slope * count * (count - 1) // 2 + offset * count, (feature, count)
            if count == 64:
                assert actual == expected
    assert capsys.readouterr() == ("", "")


def test_runtime_bindings_and_structural_dispatch(workload, monkeypatch):
    assert "Payload" not in workload
    monkeypatch.setattr(workload["Reader"], "factor", 5)
    assert workload["static_declarations"](3) == 21
    assert workload["Measure"] not in workload["Structural"].__mro__
    assert workload["read_score"](workload["Structural"](7)) == 15
    assert workload["read_score"](workload["Inherited"](7)) == 11


def test_cast_releases_each_hint_after_evaluating_the_value(workload, monkeypatch):
    releases = []
    hint = workload["Hint"]
    original = hint.__del__

    def observe(self):
        releases.append(tuple(self.events))
        original(self)

    monkeypatch.setattr(hint, "__del__", observe)
    assert workload["cast_operands"](2) == 5
    assert releases == [(1, 2)] * 4
