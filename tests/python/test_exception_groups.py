"""Exception groups and ``except*`` (PEP 654).

pcc writes the two classes in Python and expands ``except*`` into ordinary
statements. Here the port is loaded beside CPython's own, and pcc's exec,
which reads the same syntax tree as the compiler, runs the expansion; the
compiled program adds generators.
"""
from __future__ import annotations

import contextlib
import ctypes
import io
import subprocess
import sys
import types
from pathlib import Path

import pytest

from pcc.frontends.python.py_lift import parse_and_lift
from pcc.stdlib._pcc_eval import run_exec

_ROOT = Path(__file__).resolve().parents[2]
_PROGRAM = _ROOT / "tests" / "fixtures" / "native" / "exception_groups.py"


@pytest.fixture
def port(monkeypatch):
    """pcc's module, with CPython's setter for the handled exception."""
    set_handled = ctypes.pythonapi.PyErr_SetHandledException
    set_handled.argtypes, set_handled.restype = [ctypes.py_object], None
    extern = types.ModuleType("pcc.extern")
    extern.c_obj = extern.c_void = None
    registered = []

    def bind(name, arguments, result):
        if name == "py_handled_context_set":
            return set_handled
        if name == "py_register_type_alias_constructors":
            # Record the actual owned constructors; the host has no PCC registry.
            return lambda *constructors: registered.append(constructors)
        raise AssertionError("unexpected owned extern: " + name)

    extern.extern = bind
    monkeypatch.setitem(sys.modules, "pcc.extern", extern)

    def load_owned(name):
        path = _ROOT / "pcc" / "stdlib" / (name + ".py")
        module = types.ModuleType(name)
        monkeypatch.setitem(sys.modules, name, module)
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)
        return module

    aliases = load_owned("_pcc_type_alias")
    assert registered == [(aliases.GenericAlias, aliases._union, aliases.Union)]
    return load_owned("_pcc_exception_groups")


def _output(run, source, names):
    shown = io.StringIO()
    with contextlib.redirect_stdout(shown):
        run(source, dict(names, __name__="__main__"))
    return shown.getvalue()


def test_groups_and_except_star_match_cpython(port):
    source = _PROGRAM.read_text(encoding="utf-8").split("# Generators")[0]
    expected = _output(exec, source, {})
    names = {"ExceptionGroup": port.ExceptionGroup, "BaseExceptionGroup": port.BaseExceptionGroup}
    assert _output(lambda text, scope: run_exec((text, scope), {}), source, names) == expected


def test_split_keeps_metadata(port):
    cause = LookupError("cause")
    group = port.ExceptionGroup("g", [ValueError(1), port.ExceptionGroup("n", [TypeError(2)])])
    group.add_note("note")
    try:
        try:
            raise KeyError("context")
        except KeyError:
            raise group from cause
    except port.ExceptionGroup as caught:
        for part in caught.split(ValueError):
            assert part.__traceback__ is caught.__traceback__
            assert (part.__cause__, part.__context__) == (cause, caught.__context__)
            assert part.__notes__ == ["note"] and part.__notes__ is not caught.__notes__


@pytest.mark.parametrize("name", ["BaseExceptionGroup", "ExceptionGroup"])
def test_group_generic_alias_uses_owned_dependency(port, name):
    import builtins

    cls = getattr(port, name)
    alias = cls[ValueError]
    expected = getattr(builtins, name)[ValueError]
    assert type(alias) is sys.modules["_pcc_type_alias"].GenericAlias
    assert alias.__origin__ is cls
    assert alias.__args__ == expected.__args__
    assert alias.__parameters__ == expected.__parameters__
    assert repr(alias) == repr(expected)


@pytest.mark.parametrize("source, message", [
    ("try: f()\nexcept* A: pass\nexcept B: pass\n", "cannot have both 'except' and 'except*' on the same 'try'"),
    ("try: f()\nexcept A: pass\nexcept* B: pass\n", "cannot have both 'except' and 'except*' on the same 'try'"),
    ("try: f()\nexcept*: pass\n", "expected one or more exception types"),
    ("def g():\n  try: f()\n  except* A:\n    with a: return 1\n", "cannot appear in an except* block"),
    ("for x in y:\n  try: f()\n  except* A:\n    if x: continue\n", "cannot appear in an except* block"),
])
def test_invalid_statements_are_refused(source, message):
    with pytest.raises(SyntaxError):
        compile(source, "m.py", "exec")
    with pytest.raises(Exception, match=message.replace("*", r"\*")):
        parse_and_lift(source, "m.py", "m")


def test_a_loop_or_function_inside_a_handler_can_leave():
    parse_and_lift("try: f()\nexcept* A:\n  for x in y: break\n  def g(): return 1\n", "m.py", "m")

@pytest.mark.integration
def test_compiled_groups_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    expected = subprocess.run([sys.executable, str(_PROGRAM)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "exception_groups"
    python_program_compiler(str(_PROGRAM), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout) == (0, expected.stdout), ran.stderr
