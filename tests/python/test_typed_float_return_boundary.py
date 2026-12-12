"""A ``-> float`` return of an object whose type is not proven.

pcc reads a float annotation as the function's double return ABI (the
annotation-driven typing of python-tutorial.md section 2). An object reaching
that boundary at run time, such as a call result through a module global, is
converted as PyFloat_AsDouble converts (Python/C API, Floating-Point
Objects): an int, float or bool, or a subclass of int or float, gives its
value; any other object raises ``TypeError: must be real number, not str``
where pcc used to return 0.0 silently. The converted object's owner is
released at the return, where every call used to leak it.

CPython ignores the annotation and returns the object itself; that remaining
difference of the typed ABI is not claimed here.
"""

from __future__ import annotations

import os
import re
import subprocess

import pytest

from tests.python.test_owned_import_binding_roots import body, emit


SOURCE = '''def ident(v):
    return v


IDENT = ident


def as_float(v) -> float:
    return IDENT(v)


def show(label, value):
    try:
        print(label, repr(as_float(value)))
    except TypeError as exc:
        print(label, "TypeError", exc)


def main() -> None:
    show("float", 2.5)
    show("int", 3)
    show("bool", True)
    show("str", "s")
    show("list", [1])
    total = 0.0
    i = 0
    while i < 100000:
        total += as_float(i * 0.5)
        i += 1
    print("total", total)


main()
'''

EXPECTED = '''float 2.5
int 3.0
bool 1.0
str TypeError must be real number, not str
list TypeError must be real number, not list
total 2499975000.0
'''


def test_float_return_checks_and_releases_the_object(tmp_path, monkeypatch):
    text = emit(tmp_path, monkeypatch, "def as_float(v) -> float:\n    return LATE(v)\n")
    function = body(text, "user_consumer_as_float")
    checked = re.search(r"(%[^ ]+) = call double [^\n]*@py_float_to_f64_checked\(ptr ([^)]+)\)", function)
    assert checked, function
    assert "@py_float_to_f64(" not in function
    after = function[checked.end():]
    release = re.search(r"call [^\n]*@pcc_gc_release(?:_known)?\(ptr " + re.escape(checked.group(2)) + r"\)", after)
    check = re.search(r"call [^\n]*@py_err_occurred\(", after)
    assert release and check and release.start() < check.start(), function


@pytest.mark.integration
def test_float_return_boundary_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "float_boundary.py"
    binary = tmp_path / "float_boundary"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ, PATH="/nonexistent")
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
