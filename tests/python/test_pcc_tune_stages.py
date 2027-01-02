"""The self-build survey of PCC Tune reads a finished pair. No compiler runs here."""
import pytest

from scripts import pcc_tune
from scripts.tune_stages import survey


def _rows(**phases):
    """Two modules. Each keyword gives (host, native) milliseconds of the first one."""
    host, native = {}, {}
    for number, name in enumerate(("pkg.big", "pkg.small")):
        scale = 1 if number == 0 else 0.25
        host[name] = dict(module=name, index=number, instructions=100)
        native[name] = dict(module=name, index=number, instructions=100)
        for phase, (a, b) in phases.items():
            if a is not None:
                host[name][phase + "_ms"] = a * scale
            native[name][phase + "_ms"] = b * scale
    return host, native


def test_a_phase_that_native_code_loses_comes_before_a_larger_one_that_it_wins():
    host, native = _rows(frontend_generate=(800, 600), function_emit_inclusive=(400, 200),
                         object_encode=(20, 50), export_view=(40, 60), decode=(None, 64))
    table = {row["phase"]: row for row in survey.phases(host, native)}
    assert table["object_encode"]["ratio"] == 2.5 and table["object_encode"]["excess_ms"] == 37.5
    # Work that only the native route does is lost in full.
    assert table["decode"]["host_ms"] is None and table["decode"]["excess_ms"] == 80
    assert sum(row["native_share_pct"] for row in table.values()) == pytest.approx(100)
    best, queue = survey.rank(list(table.values()), {})
    assert best == 0.5
    assert [row["phase"] for row in queue] == ["decode", "object_encode", "export_view", "frontend_generate"]
    assert [row["behind"] for row in queue] == [True, True, True, False]
    # The best phase of the build has nothing left to reach and leaves the queue.
    assert queue[-1]["short_of_best_ms"] == 750 - 0.5 * 1000
    assert all(row["action"] == "profile" for row in queue)


def test_a_measured_idea_halves_the_weight_and_an_open_one_is_resumed():
    host, native = _rows(object_encode=(20, 50), export_view=(40, 64), parse=(10, 30))
    table = survey.phases(host, native)
    ledger = {"object_encode": [dict(idea="a", status="rejected", tried=True)],
              "parse": [dict(idea="b", status="open", tried=False)]}
    _, queue = survey.rank(table, ledger)
    assert [(row["phase"], row["action"]) for row in queue] == [
        ("export_view", "profile"), ("parse", "resume"), ("object_encode", "profile")]
    assert queue[-1]["weight"] == 37.5 / 2


def test_the_ledger_joins_ideas_by_the_phase_they_name():
    records = {
        "faster-join": dict(status="adopted", attempts=[dict(workload="stage2.object_encode of 16 modules")]),
        "lazy-view": dict(status="open", next="Sample stage2.export_view first.", attempts=[]),
        "other": dict(status="rejected", reason="r", reopen_when="w",
                      attempts=[dict(workload="core.builtin.exec, n=1024")]),
    }
    index = survey.memory(records)
    assert set(index) == {"object_encode", "export_view"}
    assert index["object_encode"][0]["tried"] and not index["export_view"][0]["tried"]


def test_modules_are_listed_by_what_the_native_compiler_loses_on_them():
    host, native = _rows(object_encode=(20, 50), decode=(None, 64))
    native["pkg.small"]["object_encode_ms"] = 90
    rows = survey.modules(host, native, "object_encode", 8)
    assert [(row["module"], row["excess_ms"]) for row in rows] == [("pkg.small", 85), ("pkg.big", 30)]
    assert survey.modules(host, native, "decode", 1) == [
        dict(module="pkg.big", index=0, host_ms=None, native_ms=64, excess_ms=64, instructions=100)]


def test_unmatched_inputs_are_refused():
    host, native = _rows(parse=(10, 30))
    with pytest.raises(ValueError, match="different modules"):
        survey.phases(host, {"pkg.big": native["pkg.big"]})
    del native["pkg.small"]["parse_ms"]
    with pytest.raises(ValueError, match="no phase"):
        survey.phases(host, native)
    host, native = _rows(decode=(5, 6))
    with pytest.raises(ValueError, match="host timer"):
        survey.phases(host, native)


def test_the_survey_is_a_tune_command(capsys):
    with pytest.raises(SystemExit):
        pcc_tune.main(["--help"])
    assert "native Stage2" in capsys.readouterr().out
