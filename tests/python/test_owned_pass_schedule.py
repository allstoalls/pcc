"""The owned dispatcher runs a whole schedule and reports what each step did.

docs/design/pcc-ir-optimization.md, case ``schedule``. The runtime archive's
driver used to check one name at a time, so an unknown last name was found
only after every earlier pass had run. The dispatcher discarded each pass's
result, and a change made by the implicit fused-protocol pass was counted
for whichever pass came first.
"""

import json
import subprocess
import sys

import pytest

from pcc.frontends.python import compiled_owned_passes as dispatch
from pcc.frontends.python.compiled_owned_passes import run_module_passes, run_owned_passes
from pcc.ir.optimization.driver import optimize_ir

_MODULE = """declare void @pcc_gc_pin(ptr)
define i64 @f(i64 %x, ptr %p) {
entry:
  %slot = alloca i64
  store i64 %x, ptr %slot
  PIN
  %value = load i64, ptr %slot
  %same = add i64 %value, 0
  %dead = sub i64 %same, 2
  ret i64 %same
}
"""
_PLAIN = _MODULE.replace("  PIN\n", "")
_PINNED = _MODULE.replace("PIN", "call void (ptr) @pcc_gc_pin(ptr %p)")


def _observed(text, names):
    events = []
    result = run_owned_passes(text, names, observe=events.append)
    assert all(event["seconds"] >= 0 for event in events)
    return result, [(event["pass"], event["changed"]) for event in events]


def test_steps_report_order_repetition_and_real_changes():
    names = ["mem2reg", "sroa", "instsimplify", "dce", "dce", "mem2reg"]
    result, events = _observed(_PLAIN, names)
    assert events == [
        ("mem2reg,sroa", True), ("instsimplify", True),
        ("dce", True), ("dce", False), ("mem2reg", False),
    ]
    assert result == run_owned_passes(_PLAIN, names)
    # Running one step at a time shows the same changes.
    text = _PLAIN
    for step, changed in events:
        updated = run_owned_passes(text, step.split(","))
        assert (updated != text) is changed, step
        text = updated
    assert text == result


def test_an_implicit_change_is_not_credited_to_a_requested_pass():
    result, events = _observed(_PINNED, ["simplifycfg", "simplifycfg"])
    assert "call void (ptr) @pcc_gc_pin" not in result
    assert events == [("fused-protocol", True), ("simplifycfg", False), ("simplifycfg", False)]
    assert _observed(_PLAIN, ["simplifycfg"])[1] == [("simplifycfg", False)]


def test_a_report_follows_the_text_not_the_flag_of_a_pass(monkeypatch):
    monkeypatch.setattr(dispatch, "simplify_cfg_text", lambda text: (text, True))
    monkeypatch.setattr(dispatch, "dce_module_text", lambda text: (text + "\n", False))
    assert _observed(_PLAIN, ["simplifycfg", "dce"])[1] == [("simplifycfg", False), ("dce", True)]


@pytest.mark.parametrize("names,message", [
    (["dce", "instsimplify", "missing-pass"], "unsupported owned IR pass: missing-pass"),
    (["dce", ""], "unsupported owned IR pass: $"), ([], "empty owned IR pass list"),
])
def test_an_invalid_schedule_starts_no_pass(monkeypatch, names, message):
    def started(text):
        raise AssertionError("a pass ran before the list was checked")

    monkeypatch.setattr(dispatch, "dce_module_text", started)
    monkeypatch.setattr(dispatch, "_has_py_cpy_call", started)
    with pytest.raises(ValueError, match=message):
        run_owned_passes(_PLAIN, names)
    if names:
        with pytest.raises(ValueError, match=message):
            optimize_ir(_PLAIN, ",".join(names))


def test_a_module_with_a_fallback_call_runs_no_step():
    source = _PLAIN.replace("  %dead", "  call void @py_cpy_probe()\n  %dead")
    assert _observed(source, ["dce", "instsimplify"]) == (source, [])
    with pytest.raises(ValueError, match="missing-pass"):
        run_owned_passes(source, ["missing-pass"])


def test_driver_prepares_once_and_prints_every_step(monkeypatch, capsys):
    prepared = []
    original = dispatch._has_py_cpy_call
    monkeypatch.setattr(dispatch, "_has_py_cpy_call",
                        lambda text: prepared.append(text) or original(text))
    names = "mem2reg,sroa,instsimplify,dce,dce"
    result = optimize_ir(_PINNED, names)
    assert prepared == [_PINNED]
    assert [line.rsplit(" ", 1)[0] for line in capsys.readouterr().err.splitlines()] == [
        "fused-protocol changed=True", "mem2reg,sroa changed=True",
        "instsimplify changed=True", "dce changed=True", "dce changed=False",
    ]
    assert result == run_owned_passes(_PINNED, names.split(","))


def _telemetry(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_pipeline_telemetry_names_the_steps_that_changed(tmp_path, monkeypatch):
    path = tmp_path / "passes.jsonl"
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_TELEMETRY_PATH", str(path))
    run_module_passes(_PINNED, ["mem2reg", "sroa", "jump-thread"], "demo")
    record = next(row for row in _telemetry(path) if row["event"] == "pipeline")
    assert [(step["pass"], step["changed"]) for step in record["steps"]] == [
        ("fused-protocol", True), ("mem2reg,sroa", True), ("jump-thread", False),
    ]
    shown = subprocess.run(
        [sys.executable, "scripts/pcc_passes_explain.py", "--telemetry", str(path)],
        capture_output=True, text=True, timeout=10, check=True,
    ).stdout
    assert "(fused-protocol changed; mem2reg,sroa changed; jump-thread unchanged)" in shown


def test_failed_step_keeps_the_report_of_finished_steps(tmp_path, monkeypatch):
    def fail(text):
        raise RuntimeError("broken pass")

    path = tmp_path / "passes.jsonl"
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_TELEMETRY_PATH", str(path))
    monkeypatch.setattr(dispatch, "dce_module_text", fail)
    monkeypatch.setattr(dispatch, "_write_owned_pass_exc", lambda *details: None)
    with pytest.raises(RuntimeError, match="broken pass"):
        run_module_passes(_PLAIN, ["mem2reg", "dce", "instsimplify"], "demo")
    error = _telemetry(path)[-1]
    assert error["event"] == "error"
    assert [step["pass"] for step in error["steps"]] == ["mem2reg"]
