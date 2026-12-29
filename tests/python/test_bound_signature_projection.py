"""Immutable prepared method signatures preserve the existing binder contract."""
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
from pcc.frontends.python import pipeline

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = 'class Box:\n    def f(self, x, /, y=7, *, z=11):\n        return x + y + z\n    def g(self, x=2, *args, **kwargs):\n        return (x, len(args), len(kwargs))\n    def noargs(self):\n        return 42\n\nb = Box()\nbound = b.f\nprint(bound(1), bound(2, z=20), b.f(3, y=9, z=4))\nprint(b.g(), b.g(5, 6, 7, k=8), b.noargs())\ntry:\n    bound()\nexcept TypeError:\n    print("missing")\ntry:\n    bound(x=1)\nexcept TypeError:\n    print("positional only")\nclass Sub(Box):\n    def f(self, x, /, y=1, *, z=2):\n        return x + y + z + 100\ns = Sub()\nprint(s.f(3), bound(3))\n\ncalls = []\ndef make_default():\n    calls.append(1)\n    return 9\nclass Extra:\n    @staticmethod\n    def static(x=3):\n        return x\n    @classmethod\n    def cls(cls, x=4):\n        return x\n    def dynamic(self, x=make_default()):\n        return x\ne = Extra()\nd = e.dynamic\nprint(Extra.static(), e.static(5), Extra.cls(), e.cls(6), d(), d(), len(calls))\n'


def test_static_method_descriptor_has_receiver_elided_projection(tmp_path):
    source = tmp_path / "method.py"
    ir = tmp_path / "method.ll"
    source.write_text(PROGRAM)
    pipeline.compile_python(str(source), str(ir), backend="self", emit_llvm_only=True)
    descriptors = re.findall(
        r"(?m)^@[^\n]*\.pcc\.static\.agg\.func\.sig[^\n]* = internal constant \[(\d+) x ptr\]", ir.read_text()
    )
    # Four parameters: 27 source words plus 23 projection words.
    assert "50" in descriptors
    # A receiver-only method has an empty projected signature.
    assert "26" in descriptors


@pytest.mark.integration
def test_native_prepared_projection_reuses_five_tuples_and_rejects_mismatch(tmp_path, threaded_pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    source = ROOT / "tests/fixtures/native/bound_signature_projection.c"
    output = tmp_path / "bound-projection"
    compile_owned_c_with_runtime(source, output, runtime_archive=threaded_pcc_runtime_archive)
    for debug in (None, "1"):
        env = dict(os.environ, PATH="/nonexistent", PCC_GC_REFCOUNT_PROVENANCE_PROBE="2")
        env.pop("PCC_DEBUG_RUNTIME", None)
        if debug is not None:
            env["PCC_DEBUG_RUNTIME"] = debug
        result = subprocess.run([str(output)], env=env, capture_output=True, text=True, timeout=60)
        assert (result.returncode, result.stdout, result.stderr) == (
            0, "legacy=8000 prepared=3000 malformed=8000 compared=010\n", ""
        ), result


@pytest.mark.integration
def test_generated_bound_methods_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "bound-program.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0
    output = tmp_path / "bound-program"
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(output)], capture_output=True, text=True, timeout=60)
    assert (actual.returncode, actual.stdout, actual.stderr) == (expected.returncode, expected.stdout, expected.stderr)
