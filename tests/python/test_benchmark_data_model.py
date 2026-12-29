"""Independent CPython checks for the data model feature group."""
from pathlib import Path
import runpy

import pytest


PROGRAM = Path(__file__).resolve().parents[2] / "benchmarks/python/features/data_model.py"

# Per-round contributions, including the short periods for branch and lookup cases.
ROUND = {
    "descriptor": lambda i: 2 * i + 1,
    "property-access": lambda i: 3 * i + 2,
    "dynamic-attributes": lambda i: i + 4,
    "missing-attribute": lambda i: i + 5,
    "slots": lambda i: i + 3,
    "super-method": lambda i: 2 * i + 3,
    "super-explicit": lambda i: 2 * i,
    "super-proxy": lambda i: 2 * i,
    "super-bound": lambda i: 2 * i,
    "context-exit": lambda i: 2 * i + 5,
    "context-suppress": lambda i: 2 * i + 7,
    "iterator": lambda i: i + 1,
    "generator-send": lambda i: i + 2,
    "delegated-send": lambda i: i + 2,
    "equal-key-lookup": lambda i: (2, 5)[i % 2],
    "rich-compare": lambda i: i + (1, 1, 4, 4)[i % 4],
    "index-key": lambda i: (4, 9)[i % 2],
    "truth-test": lambda i: i + (1, 3)[i % 2],
    "callable-instance": lambda i: 4 * i + 1,
    "reflected-add": lambda i: i + 5,
    "inplace-add": lambda i: 2 * (i + 1),
    "item-access": lambda i: 2 * (i + 1),
    "membership": lambda i: i + (1, 1, 4)[i % 3],
    "self-slice": lambda i: 7 * i + 10,
    "extended-slice": lambda i: 3 * i + 5,
    "dictionary-defaults": lambda i: 2 * (i + 1),
    "dictionary-union": lambda i: 2 * i + 6,
    "set-intersection": lambda i: (1, 2, 2, 1)[i % 4],
}


@pytest.fixture
def workload():
    return runpy.run_path(str(PROGRAM))


def test_data_model_results(workload, capsys):
    cases = workload["CASES"]
    assert set(cases) == {"core.data-model." + name for name in ROUND}
    assert len({operation for operation, _ in cases.values()}) == len(cases)
    for name, contribution in ROUND.items():
        operation, expected = cases["core.data-model." + name]
        assert type(expected) is int
        assert expected == sum(contribution(i) for i in range(64)), name
        for count in (0, 1, 7, 28, 112, 64):
            result = operation(count)
            assert type(result) is int
            assert result == sum(contribution(i) for i in range(count)), (name, count)
    assert capsys.readouterr() == ("", "")


def test_dict_probes_compare_distinct_keys(workload, monkeypatch):
    key = workload["Key"]
    equal = key.__eq__
    pairs = []

    def compare(left, right):
        pairs.append((left.value, right.value, left is right))
        return equal(left, right)

    monkeypatch.setattr(key, "__eq__", compare)
    workload["equal_key_lookup"](4)
    assert pairs == [(0, 0, False), (1, 1, False)] * 2


def test_context_exit_receives_the_body_exception(workload, monkeypatch):
    scope = workload["Scope"]
    leave = scope.__exit__
    exits = []

    def record(self, kind, error, traceback):
        exits.append((kind, error.args if error else None, traceback is None))
        return leave(self, kind, error, traceback)

    monkeypatch.setattr(scope, "__exit__", record)
    workload["context_exit"](1)
    workload["context_suppress"](2)
    assert exits == [(None, None, True), (ValueError, (0,), False), (ValueError, (1,), False)]


def test_delegated_send_and_close_reach_the_inner_generator(workload):
    stream = workload["delegate"]()
    assert next(stream) == 0
    inner = stream.gi_yieldfrom
    assert inner is not None
    assert stream.send(41) == 43
    assert stream.send(-7) == -5
    stream.close()
    assert inner.gi_frame is None
