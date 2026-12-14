import json
import subprocess
import sys


def test_passes_explain_json():
    result = subprocess.run(
        [sys.executable, "scripts/pcc_passes_explain.py", "--format=json"],
        text=True,
        capture_output=True,
        check=True,
    )
    data = json.loads(result.stdout)
    assert data["schema"] == "pcc.diagnostics.pass_explain.v1"
    assert data["status"] == "UNKNOWN"
    assert data["ran"] == []


def test_passes_explain_preserves_observed_status_and_order(tmp_path):
    records = [
        {"event": "start", "module": "demo"},
        {"event": "pass", "module": "demo", "pass": "mem2reg", "status": "run", "elapsed_ms": 2},
        {"event": "pass", "module": "demo", "pass": "sroa", "status": "cache_hit"},
        {"event": "pass", "module": "demo", "pass": "adce", "status": "skip_budget"},
    ]
    path = tmp_path / "passes.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in records))
    ran = subprocess.run([sys.executable, "scripts/pcc_passes_explain.py", "--format=json",
                          "--telemetry", str(path)], capture_output=True, text=True, timeout=10, check=True)
    data = json.loads(ran.stdout)
    assert data["passes"] == records[1:]
    assert data["ran"] == ["mem2reg"]
    assert data["skipped"] == ["adce"]


def test_explain_observed_mem2reg_decisions(tmp_path, monkeypatch):
    from pcc.frontends.python.ir_pass_pipeline import run_python_ir_pass_pipeline

    source = """define i32 @choose(i32 %x) {
entry:
  %slot = alloca i32
  store i32 %x, ptr %slot
  %answer = load i32, ptr %slot
  ret i32 %answer
}
"""
    path = tmp_path / "trace.jsonl"
    monkeypatch.setenv("PCC_PYTHON_IR_PASS_TELEMETRY_PATH", str(path))
    for module, names in (("first", ("mem2reg",)), ("second", ("default",))):
        result = run_python_ir_pass_pipeline(source, pass_names=names, module_name=module)
        assert "alloca" not in result

    def explain(*args):
        return subprocess.run(
            [sys.executable, "scripts/pcc_passes_explain.py", "--telemetry", str(path), *args],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout

    data = json.loads(explain("--format=json"))
    assert data["ran"] == ["mem2reg"]
    assert data["pipelines"][0]["passes"] == ["mem2reg", "sroa"]
    assert [row["module"] for row in data["decisions"]] == ["first", "second"]
    text = explain()
    assert "unknown ms" not in text and "mem2reg+sroa" in text
    assert "second @choose %slot mem2reg/cfg promoted" in text
    selected = json.loads(explain("--format=json", "--module", "second",
                                  "--function", "choose", "--candidate", "slot"))
    assert selected["decisions"] == [data["decisions"][1]]
    assert selected["status"] == "OBSERVED"
    assert json.loads(explain("--format=json", "--candidate", "missing"))["status"] == "UNKNOWN"


def test_explain_refuses_unknown_decision_schema(tmp_path):
    path = tmp_path / "trace.jsonl"
    path.write_text(json.dumps({"event": "decision", "schema": "unrecognized"}))
    result = subprocess.run(
        [sys.executable, "scripts/pcc_passes_explain.py", "--telemetry", str(path)],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 2
    assert "trace.jsonl:1: unsupported decision schema" in result.stderr
