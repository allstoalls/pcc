"""``a if c else b`` in a runtime module selects a value and counts nothing.

Runtime modules (``__pcc_runtime_port__ = True``) hold references by hand and
pass raw addresses that have no type of their own. The compiler used to
retain the selected value whenever the conditional's type was unknown or
mixed. A result that went straight to a caller or into an argument kept that
extra reference for ever (``os.path.join`` lost one string per call), and a
C buffer selected this way had its first word changed as if it were an
object's reference count.
"""

import re
from pathlib import Path

import pytest

from pcc.frontends.python.owned_runtime_build import _compile_runtime_module
from pcc.frontends.python.pipeline import compile_python

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime"

_BODY = '''
from pcc.extern import c_abi_export, c_int64, c_ptr, extern
from pcc.unsafe import load_ptr, malloc, null, ptr_is_null

py_borrow = extern("py_borrow", (c_ptr,), c_ptr)
py_consume = extern("py_consume", (c_ptr, c_int64), c_ptr)


@c_abi_export("probe_returned")
def probe_returned(first, second, flag: int):
    return first if flag != 0 else second


@c_abi_export("probe_mixed")
def probe_mixed(first, flag: int):
    return first if flag != 0 else null()


@c_abi_export("probe_loaded")
def probe_loaded(first, flag: int):
    return load_ptr(first, 8) if flag != 0 else first


@c_abi_export("probe_nested")
def probe_nested(first, second, flag: int):
    return first if flag == 1 else second if flag == 2 else null()


@c_abi_export("probe_argument")
def probe_argument(first, second, flag: int):
    return py_consume(first if flag != 0 else py_borrow(second), 1)


@c_abi_export("probe_assigned")
def probe_assigned(first, second, flag: int):
    chosen = first if flag != 0 else second
    if ptr_is_null(chosen):
        chosen = py_borrow(second) if flag > 1 else first
    # ``return chosen`` would count: a parameter's alias is returned owned.
    return py_consume(chosen, 2)


@c_abi_export("probe_static")
def probe_static(first, second):
    return first if True else second


@c_abi_export("probe_buffer")
def probe_buffer(size: int):
    buffer = malloc(size)
    return buffer if not ptr_is_null(buffer) else null()
'''
_PROBES = tuple(re.findall(r'c_abi_export\("(probe_\w+)"\)', _BODY))
# Every spelling of taking or giving up a reference.
_COUNTING = re.compile(r"\bcall[^\n]*@(?:pcc_gc_|py_)(?:retain|release|incref|decref)\w*")


def _function(text, name):
    match = re.search(
        r"^define[^\n]*@\"?" + re.escape(name) + r"\"?\([^\n]*\).*?^}", text, re.M | re.S)
    assert match, name
    return match.group(0)


def _emit(tmp_path, source):
    path = tmp_path / "probe.py"
    path.write_text(source, encoding="utf-8")
    output = tmp_path / "probe.ll"
    compile_python(str(path), str(output), emit_llvm_only=True, python_library=True, backend="self")
    return output.read_text(encoding="utf-8")


def test_runtime_conditionals_take_no_reference(tmp_path):
    text = _emit(tmp_path, "__pcc_runtime_port__ = True\n" + _BODY)
    for name in _PROBES:
        body = _function(text, name)
        assert not _COUNTING.findall(body), name + "\n" + body


def test_an_ordinary_conditional_still_owns_its_result(tmp_path):
    """Outside the runtime the caller releases what a function returns."""
    text = _emit(tmp_path, "def choose(first, second, flag):\n    return first if flag else second\n")
    assert _COUNTING.search(text), text


@pytest.mark.parametrize("module,name,target", [
    # The joined string goes straight to the caller.
    ("py_os_path", "py_os_path_join", "arm64-apple-darwin"),
    # The selected address is a C buffer the function frees.
    ("py_os_path", "user_py_os_path__path_abspath_build", "x86_64-pc-windows-msvc"),
])
def test_runtime_modules_do_not_retain_a_selected_value(tmp_path, monkeypatch, module, name, target):
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    monkeypatch.setenv("PCC_REFCOUNT_KIND", "atomic")
    output = tmp_path / (module + ".ll")
    _compile_runtime_module(module, str(RUNTIME / "py" / (module + ".py")), str(output), target)
    text = output.read_text(encoding="utf-8")
    _function(text, name)
    retained = [line for line in text.splitlines() if "retain" in line and "ternary" in line]
    assert retained == []
