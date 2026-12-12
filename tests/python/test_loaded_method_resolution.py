"""Cold and dynamic-dictionary immediate method loads preserve lookup semantics."""
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
from pcc.frontends.python import pipeline

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = "class Base:\n    def f(self, x, /, y=7, *, z=11):\n        return x+y+z\n    @classmethod\n    def cls(cls, x):\n        return x+30\n    @staticmethod\n    def static(x):\n        return x+40\n\nclass Hook(Base):\n    def __getattribute__(self, name):\n        if name == 'f':\n            return replacement\n        return object.__getattribute__(self,name)\n\nclass Property(Base):\n    @property\n    def f(self):\n        return replacement\n\nclass Fallback(Base):\n    def __getattr__(self,name):\n        return replacement\n\ndef replacement(x, y=0, *, z=0):\n    return x+y+z+100\n\ndef call(obj, x):\n    return obj.f(x)\n\ndef kw(obj, x):\n    return obj.f(x, z=20)\n\ndef call_missing(obj, x):\n    return obj.missing(x)\n\ndef other(obj):\n    return obj.cls(1),obj.static(2)\n\nb=Base()\nb.extra=1\nprint(call(b,1),kw(b,2),other(b))\nprint(call(Hook(),3),call(Property(),4),call_missing(Fallback(),5))\nold=b.f\nb.f=replacement\nprint(call(b,6),old(6))\ndel b.f\nprint(call(b,7))\ntry:\n    call_missing(b,1)\nexcept AttributeError as e:\n    print(str(e))\ntry:\n    b.f()\nexcept TypeError:\n    print('missing argument')\n"


def test_actual_immediate_method_load_route(tmp_path):
    source = tmp_path / "loaded_method.py"
    ir = tmp_path / "loaded_method.ll"
    source.write_text(PROGRAM)
    pipeline.compile_python(str(source), str(ir), backend="self", emit_llvm_only=True, ir_scaffold_mode="on")
    assert len(re.findall(r"\bcall\b[^\n]*@py_obj_load_method\(", ir.read_text())) >= 4


@pytest.mark.integration
def test_loaded_method_cold_and_dynamic_dict_allocation(tmp_path, threaded_pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    source = ROOT / "tests/fixtures/native/loaded_method_resolution.c"
    output = tmp_path / "loaded-method"
    compile_owned_c_with_runtime(source, output, runtime_archive=threaded_pcc_runtime_archive)
    for debug in (None, "1"):
        env = dict(os.environ, PATH="/nonexistent", PCC_GC_REFCOUNT_PROVENANCE_PROBE="2")
        env.pop("PCC_DEBUG_RUNTIME", None)
        if debug is not None:
            env["PCC_DEBUG_RUNTIME"] = debug
        result = subprocess.run([str(output)], env=env, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0 and not result.stderr, result
        rows = result.stdout.splitlines()
        assert len(rows) == 2
        for dynamic, bound in ((0, 2002), (1, 3002)):
            match = re.fullmatch(fr"dyn={dynamic} direct=1000 allocations=(\d+)", rows[dynamic])
            assert match and int(match[1]) <= bound, result


@pytest.mark.integration
def test_loaded_method_native_semantic_parity(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "loaded_method.py"
    source.write_text(PROGRAM)
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, timeout=30, check=True)
    output = tmp_path / "loaded_method"
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    actual = subprocess.run([str(output)], capture_output=True, timeout=30)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, b"")
