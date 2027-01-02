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


def _receipt(phase, module, ns, parent="prepare", event="complete", clock=1):
    line = f"pcc coarse phase scope=backend_finalize phase={phase} parent={parent} event={event} clock_ok={clock}"
    line += f" module={module}" if module else ""
    return line + (f" duration_ns={ns}\n" if event == "complete" and clock else "\n")


def test_the_parts_inside_a_phase_are_compared_over_the_modules_both_stages_timed():
    host = (
        "noise\n" + _receipt("typed_publish", "a", 4_000_000) + _receipt("typed_publish", "b", 6_000_000)
        + _receipt("typed_publish", "a", 0, event="begin") + _receipt("typed_publish", "c", 9, clock=0)
        + _receipt("typed_validate", "a", 2_000_000) + _receipt("layout", "only.host", 1_000_000)).splitlines()
    native = (
        _receipt("typed_publish", "a", 2_000_000) + _receipt("typed_publish", "a", 1_000_000)
        + _receipt("typed_publish", "extra", 50_000_000) + _receipt("typed_validate", "a", 5_000_000)
        + _receipt("artifact_link", "", 7_000_000, parent="none")).splitlines()
    rows = {row["phase"]: row for row in survey.passes(survey.coarse(host), survey.coarse(native))}
    # Module b is missing natively and extra under CPython: neither is compared.
    assert rows["typed_publish"] == dict(scope="backend_finalize", parent="prepare", phase="typed_publish", modules=1,
                                         host_ms=4.0, native_ms=3.0, ratio=0.75, excess_ms=-1.0)
    assert rows["typed_validate"]["ratio"] == 2.5 and rows["typed_validate"]["excess_ms"] == 3.0
    # A part that one stage alone reports keeps its time and has no ratio.
    assert rows["layout"]["native_ms"] is None and rows["layout"]["host_ms"] == 1.0 and rows["layout"]["ratio"] is None
    assert rows["artifact_link"]["host_ms"] is None and rows["artifact_link"]["native_ms"] == 7.0
    assert [row["phase"] for row in survey.passes(survey.coarse(host), survey.coarse(native))][:2] == [
        "artifact_link", "typed_validate"]


def test_what_the_workers_spend_outside_the_timed_phases():
    host, _ = _rows(frontend_generate=(800, 600), object_encode=(20, 50))
    window = dict(span_ms=900, worker_elapsed_sum_ms=1500, attempts=dict(retire=2, cancel=1))
    row = survey.outside(window, host)
    # 820 ms and a quarter of it were timed; the two processes ran 1,500 ms.
    assert row == dict(tasks=2, stopped=1, elapsed_ms=1500, timed_ms=1025.0, outside_ms=475.0,
                       outside_per_task_ms=237.5, span_ms=900, floor_ms=None, floor_total_ms=None)
    # One process for each module: the tenth percentile of their spare time is the floor of all.
    ran = {name: 300 + sum(value for key, value in fields.items() if key.endswith("_ms") and key[:-3] in survey.PHASES)
           for name, fields in host.items()}
    ran[next(iter(ran))] += 40
    timed = survey.outside(window, host, ran)
    # The process that spent 340 ms outside the phases paid 40 ms above the floor.
    assert timed["floor_ms"] == pytest.approx(300) and timed["floor_total_ms"] == pytest.approx(600)
    # Two processes for a module, as in Stage2, have no floor of one process.
    assert survey.outside(dict(window, attempts=dict(retire=4)), host, ran)["floor_ms"] is None
    assert survey.outside({}, host) is None
    with pytest.raises(ValueError, match="no worker finished"):
        survey.outside(dict(window, attempts={}), host)


def _admission(event, module, pid, stamp):
    return (f"pcc frontend admission event={event} task=7 pid={pid} phase='codegen' indices=[3] "
            f"modules=['{module}'] module_count=1 mapping_offset=0 monotonic_s={stamp}")


def test_what_a_stopped_worker_reported_is_left_out():
    first = _receipt("typed_publish", "math", 9_000_000).strip()
    lines = [
        _admission("start", "math", 10, 1.0), "pcc direct indexed capture module=math elapsed_ms=5", first,
        _receipt("typed_publish", "other", 1_000_000).strip(),
        _admission("cancel", "math", 10, 2.0), _admission("start", "math", 11, 2.5),
        "pcc direct indexed capture module=math elapsed_ms=4", _receipt("typed_publish", "math", 3_000_000).strip(),
        _admission("retire", "math", 11, 4.0),
    ]
    kept = survey.settled(lines)
    # The first attempt of math goes, its admission events and the other module stay.
    assert kept == lines[:1] + lines[3:]
    assert survey.coarse(kept)[("backend_finalize", "prepare", "typed_publish")] == {"other": 1_000_000, "math": 3_000_000}
    untouched = lines[5:]
    assert survey.settled(untouched) is untouched
    # The process that retired ran 1.5 s; the stopped one is no process of the module.
    assert survey.processes(lines) == {"math": pytest.approx(1500)}
