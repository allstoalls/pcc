"""Host oracles for the Python class feature workloads."""
import json
from pathlib import Path
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]
FEATURES = ROOT / "benchmarks" / "python" / "features"

# Independent contributions of round i, including the alternating bases,
# lookup indices and bytes payloads.
ROUND = {
    "python.classes.list-set-bases": lambda i: i + 6,
    "python.classes.cpython-import-super-init": lambda i: i + (i + 3),
    "python.classes.module-runtime-bases": lambda i: (i + 2) + (i + 1 + i % 2),
    "python.classes.qualified-base-factories": lambda i: i + 4,
    "python.classes.imported-runtime-attributes": lambda i: i + 1,
    "python.dataclasses.eq-repr-hash-options": lambda i: i + 1 + 6,
    "python.classes.abstract-base-classes": lambda i: i + 5,
    "python.abc.abcmeta-values": lambda i: i + 2,
    "python.abc.decorator-values": lambda i: i + 2,
    "python.classes.subscripted-bases": lambda i: i + 2,
    "python.classes.subscripted-bases-unlowered": lambda i: i + 1,
    "python.classes.init-subclass-and-class-getitem": lambda i: (i + 5) + (i + 6),
    "python.classes.namespace-special-methods": lambda i: (i + 1 + i % 2) + (i + 3) + (i + 4),
    "python.classes.int-float-subclasses": lambda i: (i + 6) + (2 * i + 1),
    "python.classes.bytes-subclasses": lambda i: i + 2 + (3 + i % 2),
    "python.super.unpack": lambda i: (i + 6) + (i + 8) + 2,
    "python.calls.keyword-only-methods": lambda i: i + 2 + 2 * i + 3 * i,
    "python.calls.new-owner": lambda i: i + 1,
}


@pytest.fixture
def workload(monkeypatch):
    monkeypatch.syspath_prepend(str(FEATURES))
    return runpy.run_path(str(FEATURES / "classes.py"))


def test_class_case_inventory_and_results(workload, capsys):
    inventory = json.loads((ROOT / "specs/features/python.json").read_text())
    prefixes = ("python.classes.", "python.abc.", "python.dataclasses.", "python.super.")
    supported = {
        row["id"] for row in inventory["features"]
        if row.get("implementation", {}).get("status", row.get("status")) == "supported"
        and (row["id"].startswith(prefixes) or row["id"] in {
            "python.calls.new-owner", "python.calls.keyword-only-methods",
        })
    }
    cases = workload["CASES"]
    assert set(cases) == set(ROUND) == supported
    for feature, (operation, expected) in cases.items():
        assert expected == sum(ROUND[feature](i) for i in range(64)), feature
        for count in (0, 1, 2, 7, 64):
            result = operation(count)
            assert type(result) is int
            assert result == sum(ROUND[feature](i) for i in range(count)), (feature, count)
    assert capsys.readouterr() == ("", "")


def test_class_cases_use_live_sibling_bindings(workload, monkeypatch):
    sibling = workload["class_support"]
    child = workload["make_child"](3)
    assert isinstance(child, sibling.Origin) and not isinstance(child, workload["Origin"])
    monkeypatch.delattr(sibling, "Published")
    with pytest.raises(AttributeError):
        workload["published_bases"](1)


def test_each_class_creation_runs_the_descriptor_hooks(workload, monkeypatch):
    score = workload["Score"]
    names = []
    original = score.__set_name__

    def record(self, owner, name):
        names.append((owner, name))
        original(self, owner, name)

    monkeypatch.setattr(score, "__set_name__", record)
    assert workload["class_hooks"](3) == 39
    assert [name for owner, name in names] == ["score"] * 3
    assert len({owner for owner, name in names}) == 3
