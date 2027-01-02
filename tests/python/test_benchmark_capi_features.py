"""Host checks for C API benchmark inputs. No compiler or extension is invoked."""
import ast
from contextlib import nullcontext
import hashlib
import importlib
import json
import sys
from types import SimpleNamespace

import pytest

from benchmarks.python import capi_features as capi


def test_capi_feature_coverage_and_counted_calls():
    inventory = json.loads((capi.ROOT / "specs/features/python.json").read_bytes())
    rows = {row["id"]: row for row in inventory["features"] if row["id"].startswith("python.capi-")}
    cases = capi.cases()
    assert cases.keys() == rows.keys()
    assert {name: case.phase for name, case in cases.items() if case.program is None} == {
        "python.capi-visit-pointer-slot": "compile",
        "python.capi-module-state": "link",
        "python.capi-exception-exports": "link",
        "python.capi-mutex": "runtime",
        "python.capi-fork": "runtime",
        "python.capi-capsule-modules": "compile",
    }
    for feature, case in cases.items():
        assert case.source_file in {test.split("::")[0] for test in rows[feature]["tests"]}
        if case.program is None:
            assert case.reason and case.expected_64 is None

    capsule = capi.capsule_case()
    assert capsule.feature not in cases
    for case in [*cases.values(), capsule]:
        if case.module is None:
            continue
        owner = importlib.import_module(case.source_file[:-3].replace("/", "."))
        texts = {text for text in vars(owner).values() if isinstance(text, str)}
        texts.update(path.read_text() for path in (capi.ROOT / "tests/python").glob("capi_*_probe.c"))
        source, = [text for text in texts
                   if f"PyInit_{case.module}(" in text or f"PyModExport_{case.module}(" in text]
        assert case.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
        assert case.symbols and all(s.startswith("_") for s in case.symbols)
        if case.program is None:
            continue
        assert case.phase == "runtime" and case.expected_64 > 0
        tree = ast.parse(case.program)
        compile(tree, case.feature, "exec")
        operation, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "op"]
        loop, = [node for node in operation.body if isinstance(node, ast.For)]
        assert ast.unparse(loop.iter) == "range(count)"
        assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and ast.unparse(node.func.value) == case.module for node in ast.walk(loop))
    assert "_PyBuffer_Release" in cases["python.capi-buffer-slots"].symbols
    assert "_PyNumber_MatrixMultiply" in cases["python.capi-matrix-slots"].symbols
    assert "_PyFloat_AsDouble" in cases["python.capi-extension-scalars"].symbols
    assert "_PySequence_GetSlice" in cases["python.capi-object-helpers"].symbols
    assert "_PyType_GetSlot" in cases["python.capi-exception-subtypes"].symbols
    assert "_PyCapsule_GetDestructor" in capsule.symbols


def test_changed_capi_producer_and_nonempty_output_are_rejected_before_build(tmp_path, monkeypatch):
    from tests.python import test_capi_buffer_slots as owner

    case = capi.cases()["python.capi-buffer-slots"]
    previous = tmp_path / "existing.so"
    previous.write_bytes(b"keep")
    with pytest.raises(ValueError, match="empty output"):
        capi.reference(case, tmp_path)
    assert previous.read_bytes() == b"keep"
    monkeypatch.setattr(owner, "EXTENSION", owner.EXTENSION + "\n")
    with pytest.raises(ValueError, match="changed extension producer"):
        capi.prepare(case, tmp_path / "out", tmp_path / "absent.a")
    assert not (tmp_path / "out").exists()


def test_feature_timing_requires_matching_separate_extension_receipts(tmp_path, monkeypatch):
    case = capi.cases()["python.capi-matrix-slots"]
    sites = []
    for owner in ("CPython reference", "pcc0"):
        directory = tmp_path / owner
        site = directory / "site"
        site.mkdir(parents=True)
        image = site / (case.module + ".so")
        image.write_bytes(owner.encode())
        receipt = dict(extension_compiler=owner, feature=case.feature, phase=case.phase,
                       source_sha256=case.source_sha256, extension=str(image),
                       image_sha256=hashlib.sha256(image.read_bytes()).hexdigest())
        (directory / "verified.json").write_text(json.dumps(receipt))
        sites.append(directory)
    libraries = capi.measured_sources(case.feature, tmp_path, *sites)
    assert tuple(p.parent.parent for p in libraries) == tuple(sites)
    source = (tmp_path / "subject.py").read_text()
    ast.parse(source)
    assert case.program in source
    # The runner reads names of cases behind the sizes, so the path must be gone by then.
    for loaded, error in ((str(libraries[1]), None), ("another.so", "unexpected extension path")):
        monkeypatch.setitem(sys.modules, case.module, SimpleNamespace(__file__=loaded, Matrix=object))
        monkeypatch.setattr(sys, "argv", ["run.py", "64", "1", str(libraries[1])])
        with pytest.raises(RuntimeError, match=error) if error else nullcontext():
            exec(source, {})
        assert sys.argv == ["run.py", "64", "1"]
    with pytest.raises(ValueError, match="unexpected CPython"):
        capi.measured_sources(case.feature, tmp_path, *reversed(sites))
    with pytest.raises(ValueError, match="sleeps"):
        capi.measured_sources("python.capi-mutex", tmp_path, *sites)
    libraries[1].write_bytes(b"modified")
    with pytest.raises(ValueError, match="unexpected pcc0"):
        capi.measured_sources(case.feature, tmp_path, *sites)
