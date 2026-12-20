"""The retained-artifact oracle must distinguish build drift and shared errors."""

import hashlib
import json

import pytest

from scripts.research.compare_bootstrap_artifacts import compare_modules, compare_programs, main


def capture(path):
    (path / "objects").mkdir(parents=True)
    (path / "fe/ast").mkdir(parents=True)
    (path / "fe/ast/module_0.json").write_bytes(b"{}")
    (path / "objects/module_0.ll").write_bytes(b"")
    (path / "objects/module_0.direct.pco").write_bytes(b"object")
    return path


def test_first_phase_only_and_no_empty_ir_credit(tmp_path):
    host = capture(tmp_path / "host")
    native = capture(tmp_path / "native")
    assert compare_modules(host, native, 1)["matching"] == {"ast": 1, "object": 1}
    (native / "objects/module_0.direct.pco").write_bytes(b"object2")
    result = compare_modules(host, native, 1)
    assert result["first_differences"][0]["offset"] == 6
    (native / "fe/ast/module_0.json").write_bytes(b'{"code":1}')
    first, = compare_modules(host, native, 1)["first_differences"]
    assert (first["phase"], first["offset"], first["kind"]) == ("ast", 1, "native-difference")


def test_host_control_precedes_native_attribution(tmp_path):
    host, native, control = [capture(tmp_path / name) for name in ("host", "native", "control")]
    for base, suffix in ((host, b"1"), (native, b"2"), (control, b"3")):
        (base / "objects/module_0.pidx").write_bytes(bytes(65536) + suffix)
    first, = compare_modules(host, native, 1, control)["first_differences"]
    assert (first["phase"], first["kind"], first["offset"]) == ("indexed-ir", "control-difference", 65536)
    assert main(["--host", str(host), "--native", str(native), "--modules", "1"]) == 1


def test_missing_stage_and_bad_counts_are_not_matches(tmp_path):
    host = capture(tmp_path / "host")
    native = capture(tmp_path / "native")
    (host / "objects/module_0.ll").write_bytes(b"ret")
    first, missing = compare_modules(host, native, 2)["first_differences"]
    assert first["phase"] == "ir" and first["kind"] == "missing-or-empty"
    assert missing["phase"] == "ast" and missing["module"] == 1
    with pytest.raises(ValueError, match="distinct"):
        compare_modules(host, native, 1, host)
    (native / "objects/module_1.direct.pco").write_bytes(b"extra")
    with pytest.raises(ValueError, match="unexpected module"):
        compare_modules(host, native, 1)


@pytest.mark.parametrize("bad", [(), ("pcc1",), ("pcc0", "pcc1")])
def test_identical_products_do_not_hide_an_execution_error(tmp_path, bad):
    case = tmp_path / "0-header"
    case.mkdir()
    row = {"case": "header", "status": 0}
    for arm, file in (("source", "program.py"), ("pcc0", "pcc0.out"), ("pcc1", "pcc1.out")):
        data = b"print(1)" if arm == "source" else b"binary"
        (case / file).write_bytes(data)
        row[arm] = hashlib.sha256(data).hexdigest()
    (tmp_path / "observations.jsonl").write_text(json.dumps(row))
    for run in ("cpython", "pcc0", "pcc1", "pcc0-exec", "pcc1-exec"):
        target = case / run
        target.mkdir()
        (target / "result.json").write_text(json.dumps({"status": "COMPLETE", "returncode": 0}))
        (target / "stdout").write_bytes(b"0" if run.endswith("-exec") and run[:4] in bad else b"1")
        (target / "stderr").write_bytes(b"")
    differences = compare_programs(tmp_path)["first_differences"]
    if bad:
        assert differences == [{"case": "header", "phase": "execution", "product": None,
                                "differs_from_cpython": list(bad)}]
    else:
        assert not differences
    (tmp_path / "1-missing").mkdir()
    with pytest.raises(ValueError, match="without observations"):
        compare_programs(tmp_path)
    (case / "pcc0-exec/result.json").write_text('{"status":"TIMEOUT","returncode":0}')
    with pytest.raises(ValueError, match="incomplete"):
        compare_programs(tmp_path)
