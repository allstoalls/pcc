"""The aggregate table must retain failures and reject mixed measurements."""

import copy
from pathlib import Path

import pytest

from benchmarks.python import feature_costs as costs
from benchmarks.python import feature_report as report

CASES = {"measured": ["core.simple"], "broken": ["core.error"], "pending": ["core.next"]}


def receipt():
    samples = [
        {engine: {("core.simple", n): (n * 2, n * ns) for n in (64, 256, 1024)}
         for engine, ns in (("cpython", 32), ("pcc0", 64), ("pcc1", 16))}
        for _ in range(3)
    ]
    drivers = {"pcc0": "a" * 64, "pcc1": "b" * 64}
    inputs = dict(drivers=drivers, cpython=drivers["pcc0"], runtime="c" * 64,
                  machine="arm64", suite="d" * 64, source="e" * 64)
    builds = {d: dict(command=[f"/private/{d}", "--backend=self", "--no-cache"],
                      elapsed_ns=1250000000, libraries=["libSystem"]) for d in drivers}
    digests = {f"/private/{key}": value for key, value in drivers.items()}
    digests["/private/runtime"] = inputs["runtime"]
    group = dict(inputs=digests, compile=builds, results=costs.summarize(samples, 2))
    return dict(schema="pcc.python-feature-costs.v1", python="3.15.3", platform="darwin",
                inputs=inputs, settings=dict(repeats=2, size=64, batches=2),
                groups={"measured": group}, failure=dict(group="broken", error="/private/log"))


def test_counts_under_both_drivers_and_excludes_paths():
    text = report.render([receipt()], CASES)
    assert "1 of 3 cases" in text and "16.00 | 2.000 / 2.000 / 2.000 | 0.500" in text
    assert "pcc0 had a lower median at all three sizes in 0 of 1" in text
    assert "pcc1 had a lower median at all three sizes in 1 of 1" in text
    assert "group failed" in text and "unmeasured" in text and "/private" not in text
    assert "measured | 1.250 | 1.250" in text


def test_native_ranking_keeps_small_only_misses_and_excludes_pcc0_and_ties():
    sizes = (64, 256, 1024)
    values = {
        "b": (4, 5, 21), "a": (31, 20, 21), "peak": (6, 7, 22),
        "small": (13, 7, 9), "mid": (8, 14, 10), "tie": (10, 10, 10), "fast": (7, 7, 7),
    }
    rows = {(name, n): {"pcc1": time, "pcc0": 900, "cpython": 10}
            for name, series in values.items() for n, time in zip(sizes, series)}
    large, small = report.native_slowdowns(rows, sizes)
    assert [name for name, _ in large] == ["peak", "a", "b"]
    assert [name for name, _ in small] == ["mid", "small"]
    table = list(report._native_ranking(rows, sizes))
    assert "1 | `peak` | 2.2000 | 0.7000 | 0.6000 | 22.00 | 10.00 | +12.00" in table
    assert "2 | `small` | 0.9000 | 0.7000 | 1.3000 | 9.00 | 10.00 | -1.00" in table
    data = receipt()
    assert "Slower at 1024 (0)" in report.render([data], CASES)
    del data["inputs"]["drivers"]["pcc1"]
    del data["groups"]["measured"]["compile"]["pcc1"]
    for result in data["groups"]["measured"]["results"]:
        for field in ("checksums", "samples_ns", "ns_per_iteration", "relative_time"):
            del result[field]["pcc1"]
    assert "Slower pcc1" not in report.render([data], CASES)


def test_joins_disjoint_groups_only():
    data = receipt()
    other = copy.deepcopy(data)
    del other["failure"]
    other["groups"] = {}
    with pytest.raises(ValueError, match="duplicate|failed group"):
        report.collect([data, data], CASES)
    for key in ("source", "runtime", "suite", "cpython", "drivers"):
        mixed = copy.deepcopy(other)
        mixed["inputs"][key] = None
        with pytest.raises(ValueError, match="different"):
            report.collect([data, mixed], CASES)


def test_no_partial_or_corrupt_measurement_can_win():
    data = receipt()
    rows = data["groups"]["measured"]["results"]
    item = rows.pop()
    with pytest.raises(ValueError, match="missing"):
        report.collect([data], CASES)
    rows.append(item)
    item["checksums"]["pcc1"][0] += 1
    with pytest.raises(ValueError, match="checksum"):
        report.collect([data], CASES)
    item["checksums"]["pcc1"][0] -= 1
    item["relative_time"]["pcc0"] = 0.1
    with pytest.raises(ValueError, match="summary"):
        report.collect([data], CASES)


def test_source_identity_is_relative_but_checks_the_compiler(tmp_path):
    def identity(root, text):
        main = root / "pcc" / "__main__.py"
        main.parent.mkdir(parents=True, exist_ok=True)
        main.write_text(text)
        return costs.measurement_inputs(root, Path(__file__), {"pcc1": [__file__]})

    first = identity(tmp_path / "first", "pass")
    assert first == identity(tmp_path / "second", "pass")
    assert first != identity(tmp_path / "first", "print(1)")
