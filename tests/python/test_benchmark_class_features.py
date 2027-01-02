"""Host oracles for the Python class feature workloads."""
import json
from pathlib import Path
import runpy

import pytest

from benchmarks.python import feature_costs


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
    "python.dataclasses.field-hash-expression": lambda i: i + 2,
    "python.classes.annotated-default-objects": lambda i: 2 * i + 2,
    "python.classes.metaclass-preparation": lambda i: (i + 2) + i,
    "python.classes.abstract-base-classes": lambda i: i + 5,
    "python.abc.abcmeta-values": lambda i: i + 2,
    "python.abc.decorator-values": lambda i: i + 2,
    "python.classes.subscripted-bases": lambda i: i + 2,
    "python.classes.subscripted-bases-unlowered": lambda i: i + 1,
    "python.classes.init-subclass-and-class-getitem": lambda i: (i + 5) + (i + 6),
    "python.classes.namespace-special-methods": lambda i: (i + 1 + i % 2) + (i + 3) + (i + 4),
    "python.classes.int-float-subclasses": lambda i: (i + 6) + (2 * i + 1),
    "python.classes.bytes-subclasses": lambda i: i + 2 + (3 + i % 2),
    "python.classes.complex-subclasses": lambda i: 2 * i + 3 + 2 + 5,
    "python.super.unpack": lambda i: (i + 6) + (i + 8) + 2,
    "python.calls.keyword-only-methods": lambda i: i + 2 + 2 * i + 3 * i,
    "python.calls.new-owner": lambda i: i + 1,
    # class_members
    "python.classes.nested-names": lambda i: (i + 1) + (i + 2) + (i + 3) + 1,
    "python.super.inherited-initializers": lambda i: i + i + 2,
    "python.classes.definitions-in-blocks": lambda i: i + 3 + 2 * 2 + 4 + 1,
    "python.classes.dataclass-run-time-options": lambda i: i + 1 + 1 + 1,
    "python.dataclasses.runtime-bases": lambda i: i + 5 + 1 + 3 + 2 + 1,
    "python.classes.exception-reduction": lambda i: i + len("late") + 1 + 3 + len("module"),
    "python.classes.super-captured-receiver": lambda i: (i + 1 + 2) + (i + 1 + 2),
    "python.classes.builtin-generic-members": lambda i: i + 3,
    "python.classes.class-getitem-bases": lambda i: i + 1 + 2 + 1,
    # class_namespaces
    "python.classes.typing-bases-at-run-time": lambda i: (i + 2) + 1 + 1 + 1 + 1,
    "python.classes.implicit-static-methods": lambda i: i + (i + 3) + 1 + 1,
    "python.classes.body-names": lambda i: i + 2 + 1 + 1,
    "python.classes.postponed-annotations": lambda i: i + len("Maybe[str]") + 1 + 1,
}
# The groups that own the class features. Two of them need programs of their own.
GROUPS = ("classes", "class_members", "class_namespaces")


@pytest.fixture
def workload(monkeypatch):
    monkeypatch.syspath_prepend(str(FEATURES))
    return runpy.run_path(str(FEATURES / "classes.py"))


def test_class_case_inventory_and_results(monkeypatch, capsys):
    inventory = json.loads((ROOT / "specs/features/python.json").read_text())
    prefixes = ("python.classes.", "python.abc.", "python.dataclasses.", "python.super.")
    supported = {
        row["id"] for row in inventory["features"]
        if row.get("implementation", {}).get("status", row.get("status")) == "supported"
        and (row["id"].startswith(prefixes) or row["id"] in {
            "python.calls.new-owner", "python.calls.keyword-only-methods",
        })
    }
    monkeypatch.syspath_prepend(str(FEATURES))
    cases = {}
    for group in GROUPS:
        owned = runpy.run_path(str(FEATURES / (group + ".py")))["CASES"]
        assert list(owned) == feature_costs.groups()[group]
        cases.update((name, case) for name, case in owned.items() if not name.startswith("python.typing."))
    # The bytearray subclass benchmark is deliberately owned by mutable_binary
    # so it can be compared directly with plain bytearray and writable views.
    bytearray_feature = "python.classes.builtin-container-bases"
    assert bytearray_feature in feature_costs.groups()["mutable_binary"]
    assert set(cases) == set(ROUND)
    assert supported == set(cases) | {bytearray_feature}
    assert bytearray_feature not in cases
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



def test_bytearray_class_case_in_its_mutable_binary_group():
    cases = runpy.run_path(str(FEATURES / "mutable_binary.py"))["CASES"]
    assert set(cases) == {"core.bytearray.append", "python.classes.builtin-container-bases",
                          "core.bytearray.subclass-view"}
    for name, (operation, recorded) in cases.items():
        extra = 1 if name == "core.bytearray.subclass-view" else 0
        assert recorded == sum(97 + (i & 255) for i in range(64)) + extra
        for count in (0, 1, 2, 7, 64, 257):
            result = operation(count)
            assert type(result) is int
            assert result == sum(97 + (i & 255) for i in range(count)) + extra
