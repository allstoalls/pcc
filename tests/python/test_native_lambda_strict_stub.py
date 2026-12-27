"""A native lambda that needs a CPython value compiles to the fail-closed stub.

A function body that still needs a CPython value is replaced by a stub that
raises NotImplementedError when called
(_strict_stub_user_function_with_cpy_fallback). A lambda becomes its own
adapter function (_maybe_emit_native_lambda_func) and must follow the same
rule. Otherwise its py_cpy_* calls stay in the IR, the module links against
the CPython bridge, and the per-module fallback ratchet counts them.

The Java frontend's wrap_integer pattern now reads a live native binding
instead of needing CPython. Exercise that path as well as a deliberately
bridge-dependent lookup in the same lambda.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen import layer1
from pcc.frontends.python.py_lift import parse_and_lift


_MODULE = "pcc.frontends.java.lambda_stub_probe"

_SOURCE = '''\
from .integer_semantics import wrap_integer


def make_wrap(width):
    return lambda value: wrap_integer(value, width)


def make_double():
    return lambda value: value * 2
'''


def _functions(text: str) -> dict[str, str]:
    return {
        match.group(1): match.group(2)
        for match in re.finditer(
            r"^define [^\n]*@([\w.$]+)\([^\n]*\{\n(.*?)^\}", text, re.M | re.S,
        )
    }


def _c_strings(text: str) -> list[str]:
    """Decode the c"..." constants; the IR writes each byte as \\XX."""
    return [
        re.sub(r"\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), body)
        for body in re.findall(r'^@[\w.$]+ = [^\n]*c"([^"]*)"', text, re.M)
    ]


class _BridgeProbe(layer1.L1CodeGen):
    def _emit_module_attr_get(self, module_name, attr_name, *args, **kwargs):
        if attr_name == "wrap_integer" and "__native_lambda_" in self.current_function.name:
            # Inject an actual bridge call, not a mocked detection result.
            self.builder.call(self.runtime["py_cpy_ensure_init"], [])
        return super()._emit_module_attr_get(module_name, attr_name, *args, **kwargs)


def _emit(generator=layer1.L1CodeGen) -> str:
    typed = type_infer.infer_module(
        parse_and_lift(_SOURCE, "lambda_stub_probe.py", _MODULE)
    )
    codegen = generator(
        typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="off",
    )
    return str(codegen.generate(typed))


def _lambda_bodies(functions):
    # Each one-argument lambda has its own body and a tuple adapter.
    lambdas = {
        name: body for name, body in functions.items()
        if re.search(r"__native_lambda_\d+$", name)
    }
    assert len(lambdas) == 2, sorted(functions)
    adapters = {name + "_tuple" for name in lambdas}
    assert {n for n in functions if "__native_lambda_" in n} == set(lambdas) | adapters
    for name in lambdas:
        adapter = functions[name + "_tuple"]
        assert "@py_func_vector_tuple_entry(" in adapter
        assert "ptr @" + name + " to ptr" in adapter
        assert "strict.nolib.stub:" not in adapter and "@py_cpy_" not in adapter
    return lambdas


def test_lambda_needing_a_cpython_value_becomes_the_fail_closed_stub():
    text = _emit(_BridgeProbe)
    functions = _functions(text)
    lambdas = _lambda_bodies(functions)
    stubbed = [name for name, body in lambdas.items() if "strict.nolib.stub:" in body]
    assert len(stubbed) == 1, lambdas
    stub = lambdas[stubbed[0]]
    message = "no-libpython function unavailable: " + _MODULE + ".<lambda>\0"
    assert message in _c_strings(text)
    assert re.search(r"call [^\n]*@py_exc_new\(i64 11,", stub), stub
    assert re.search(r"call [^\n]*@py_raise\(", stub), stub
    assert "ret ptr null" in stub, stub
    for name, body in functions.items():
        assert not re.search(r"\bcall [^\n]*@py_cpy_", body), (name, body)


def test_native_lambda_body_stays_native():
    lambdas = _lambda_bodies(_functions(_emit()))
    for body in lambdas.values():
        assert "strict.nolib.stub:" not in body
        assert not re.search(r"\bcall [^\n]*@py_exc_new\(i64 11,", body)
        assert not re.search(r"\bcall [^\n]*@py_cpy_", body)
    wrapped, = (body for body in lambdas.values() if "wrap_integer" in body)
    assert "@py_module_attr_get_site_indexed(" in wrapped
    assert "@py_obj_call_slots(" in wrapped or "@py_obj_call_value_roots(" in wrapped
    assert sum("@py_obj_mul_slots(" in body for body in lambdas.values()) == 1


@pytest.mark.integration
def test_lambda_reads_the_live_import_binding(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "integer_semantics.py").write_text(
        "def wrap_integer(value, width):\n    return value % width\n"
    )
    source = tmp_path / "probe.py"
    source.write_text(_SOURCE.replace("from .integer_semantics", "from integer_semantics") + '''
import gc
f = make_wrap(7)
print(f(12), make_double()(4))
wrap_integer = lambda value, width: value + width
gc.collect()
print(f(12))
''')
    expected = subprocess.run([sys.executable, str(source)], text=True, capture_output=True,
                              check=True, timeout=20)
    assert expected.stdout == "5 8\n19\n"
    binary = tmp_path / "probe"
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], text=True, capture_output=True, timeout=20,
                            env=dict(os.environ, PATH=""))
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, "")
