"""Real reader checks for the export-byte model. These tests have no timing threshold."""
import json

import pytest

from pcc.frontends.python import pipeline_exports as wire
from scripts.research import plan_export_inputs as planner


def original(path, n):
    """A v3 input with one missing default and one explicit None per module."""
    names = [f"module{j}" for j in range(n)]
    deps = {name: [names[(i + 1) % n]] if n > 1 else [] for i, name in enumerate(names)}
    data = bytearray((wire._NATIVE_EXPORT_INDEXED_SCHEMA + "\n").encode())
    metadata, modules = {}, {}

    def add(index, name, label, body):
        line = (label + "\t" + json.dumps(body) + "\n").encode()
        index[name] = [len(data), len(line)]
        data.extend(line)

    for tag, value in dict(D={}, F=[], P=deps, C=[], H={}).items():
        add(metadata, tag, tag, value)
    arg = dict(name="a", kind="pos", annotation=None, has_default=False,
               default={wire._EXPORT_DEFAULT_WIRE_KEY: "absent"})
    literal = dict(arg, name="b", has_default=True, default={wire._EXPORT_DEFAULT_WIRE_KEY: "none"})
    for name in names:
        add(modules, name, "M\t" + name, {"f": {"call_sig": [arg, literal]}})
    end = wire._indexed_export_end(len(data))
    data.extend(("I\t" + json.dumps([metadata, modules]) + "\n").encode())
    data.extend(end)
    path.write_bytes(data)
    return data, modules


@pytest.mark.parametrize("n", [1, 4, 16])
def test_exact_view_weights_round_trip_and_reject_stale_evidence(tmp_path, n):
    path = tmp_path / "exports"
    data, modules = original(path, n)
    report = planner.plan(path, "example")
    shared = len(data) - len(wire._NATIVE_EXPORT_INDEXED_SCHEMA) - 1 - len(b"H\t{}\n")
    raw = sum(value[1] for value in modules.values())
    assert report["trials"][0]["cost"] == (shared - raw) * n + raw * min(n, 2)
    assert report["counts"]["absent_args"] == n * min(n, 2)
    assert list(report["counts"]) == [
        "absent_args", "surface", "dependency_row", "additional_index", "dependency_reads",
    ]
    assert planner.plan(path, "example", report) == report
    if n == 16:
        assert set(report["trials"][report["selected"]]["policy"]) == {
            "project_dependencies", "omit_absent_marker",
        }
    with pytest.raises(ValueError, match="mismatch"):
        planner.plan(path, "other", report)
    report["history"][0]["selected"] = 0
    with pytest.raises(ValueError, match="mismatch"):
        planner.plan(path, "example", report)


def test_reject_unindexed_or_changed_graph(tmp_path):
    path = tmp_path / "exports"
    data, _ = original(path, 4)
    path.write_bytes(data[:data.index(b"\nI\t") + 1])
    with pytest.raises(ValueError, match="missing v3"):
        planner.plan(path, "example")
    path.write_bytes(data.replace(b'"module0": [', b'"moduleA": [', 1))
    with pytest.raises(ValueError, match="order"):
        planner.plan(path, "example")
