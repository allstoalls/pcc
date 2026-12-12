"""A runtime library source's unrooted names feed slot calls as borrowed sources.

Runtime library sources (``pcc/runtime/py`` and ``py_runtime*/py``) compile
with ``_suppress_implicit_gc_roots``: no name gets an implicit root, so a name's
own slot is its only home. A slot call such as ``abs(b[0])`` on a dynamic
parameter used to stop with "slot-call name has no authoritative registered
root", and the readable complex-power oracle ``py_complex_pow.py`` did not
compile alone. The name's slot is now copied as a borrowed source into the
operand's own root (``pcc_gc_root_copy_borrowed``): the operand gains one owner
and the name keeps its own.
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_targets import host_target_triple


ORACLE = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py" / "py_complex_pow.py"


def _function(text, symbol):
    body = re.search(r"^define [^\n]*@" + symbol + r"\([^\n]*\).*?^}", text, re.M | re.S)
    assert body is not None, symbol
    return body.group(0)


def test_complex_pow_oracle_compiles_alone_with_borrowed_operand_copies(tmp_path):
    output = tmp_path / "py_complex_pow.ll"
    compile_python(str(ORACLE), str(output), emit_llvm_only=True, python_library=True,
                   backend="self")
    quot = _function(output.read_text(), "user_py_complex_pow__c_quot")
    # abs(b[0]) and abs(b[1]): each subscript receiver copies the unrooted
    # parameter slot as a borrowed source, never as an owning root.
    assert quot.count("@pcc_gc_root_copy_borrowed(") == 2
    assert "@pcc_gc_root_copy(" not in quot


_CASES = (
    ("quot", ((1.0, 2.0), (3.0, 4.0))),
    ("quot", ((1.0, 0.0), (0.0, 2.0))),
    ("quot", ((5.0, -1.0), (0.0, 0.0))),
    ("quot", ((-7.5, 0.25), (-2.0, 1e-3))),
    ("powi", ((1.5, -0.5), 5)),
    ("powi", ((1.5, -0.5), -3)),
)


def _reference_output():
    spec = importlib.util.spec_from_file_location("complex_oracle_reference", ORACLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    functions = {"quot": module._c_quot, "powi": module._c_powi}
    lines = [repr(functions[name](*args)) for name, args in _CASES]
    total = 0.0
    for index in range(200):
        value = module._c_quot((float(index), 1.0), (2.0, float(index) + 0.5))
        total += value[0] - value[1]
    lines.append(repr(total))
    return "\n".join(lines) + "\n"


def test_runtime_library_slot_call_operands_run_against_cpython(tmp_path, pcc_runtime_archive):
    library = tmp_path / "py_runtime" / "py" / "complex_oracle.py"
    library.parent.mkdir(parents=True)
    library.write_text(ORACLE.read_text())
    library_ir = tmp_path / "complex_oracle.ll"
    compile_python(str(library), str(library_ir), emit_llvm_only=True, python_library=True,
                   backend="self")
    library_object = tmp_path / "complex_oracle.o"
    library_object.write_bytes(emit_owned_object(library_ir.read_text(), host_target_triple()))

    calls = "\n".join(
        "    print(" + name + "(" + ", ".join(repr(arg) for arg in args) + "))"
        for name, args in _CASES
    )
    script = tmp_path / "caller.py"
    script.write_text(
        "import gc\n"
        "from pcc.extern import extern, c_obj\n"
        "quot = extern('user_complex_oracle__c_quot', (c_obj, c_obj), c_obj)\n"
        "powi = extern('user_complex_oracle__c_powi', (c_obj, c_obj), c_obj)\n"
        "def main():\n"
        + calls + "\n"
        "    total = 0.0\n"
        "    for index in range(200):\n"
        "        value = quot((float(index), 1.0), (2.0, float(index) + 0.5))\n"
        "        total += value[0] - value[1]\n"
        "        if index % 50 == 0:\n"
        "            gc.collect()\n"
        "    print(total)\n"
        "main()\n"
    )
    program = tmp_path / "caller"
    env = dict(os.environ, PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
               PCC_SELF_LINK="pcc", CC="/nonexistent/pcc-test-cc", PCC_NO_AUTO_PCC1="1")
    env.pop("LC_ALL", None)
    compiled = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self",
         "--link-arg", str(library_object), str(script), "-o", str(program)],
        capture_output=True, text=True, timeout=420, env=env,
    )
    assert compiled.returncode == 0, compiled.stderr
    ran = subprocess.run([str(program)], capture_output=True, text=True, timeout=30,
                         env=dict(env, PATH="/nonexistent"))
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout == _reference_output()
