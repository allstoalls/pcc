"""``eval`` and ``exec`` of source strings against CPython's.

Python Library Reference, ``eval`` and ``exec``: source run with a globals
dict, and optionally a separate locals mapping, gives the value, the names and
the exceptions that CPython gives. A pcc program carries
``pcc/stdlib/_pcc_eval.py`` with a parser and a code generator, so no CPython is
needed when it runs.

The first tests run the interpreter under the host CPython beside the real
builtins; the last one compiles the same cases with pcc's self backend and
compares the program's output with CPython's.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from tests.python import eval_exec_cases as cases
from tests.python import host_evaluator

_ROOT = Path(__file__).resolve().parents[2]
_INTERPRETER = host_evaluator.evaluator


@pytest.mark.parametrize(("args", "kwargs"), [
    ((), {}), (("x",), {}), (("x", "f"), {}),
    (("pass", "f", "exec"), {"source": "pass"}),
    (("pass", "f", "exec"), {"bad": True}),
    (("pass", "f", "exec", 0, 1, 0, None), {}),
    (("pass", "f", "exec", 0, 1, 0, None, None, None), {}),
    ((1, "f", "exec"), {}), (("a", 1, "exec"), {}),
    (("a", "f", 1), {}), (("a", "f", None), {}),
    (("a", "f", "bad"), {}), (("a", "f", "func_type"), {}),
    (("a", "f", "eval", 1), {}), (("a", "f", "eval", -1), {}),
    (("a", "f", "eval"), {"module": 1}),
    (("a", "f", "eval"), {"optimize": 3}),
    (("a", "f", "eval"), {"_feature_version": None}),
    (("a", "f", "eval"), {"flags": 1 << 43}),
    (("a\0", "f", "eval"), {}), (("a", "f\0", "eval"), {}),
    (("a", "f", "eval\0"), {}),
])
def test_compile_argument_errors_match_cpython(args, kwargs):
    with pytest.raises(Exception) as reference:
        compile(*args, **kwargs)
    with pytest.raises(type(reference.value)) as actual:
        _INTERPRETER.run_compile(args, kwargs)
    assert str(actual.value) == str(reference.value)


@pytest.mark.parametrize("source", [
    "x + 'hé'", b"# coding: latin1\nx + 'h\xe9'", b"\xef\xbb\xbfx + 'h\xc3\xa9'",
    bytearray("x + 'hé'", "utf8"), memoryview("x + 'hé'".encode()),
])
def test_compile_source_uses_fresh_namespaces_and_file_encoding(source):
    api = _INTERPRETER
    args = dict(source=source, filename=Path("here.py"), mode="eval", dont_inherit=True)
    code = api.run_compile((), args)
    expected = compile(**args)
    assert code.co_filename == expected.co_filename
    for prefix in ("1", "2"):
        assert api.run_eval((code, {"x": prefix}), {}) == eval(expected, {"x": prefix})
    assert api.run_eval(("eval(compile('x + 1', 'f', 'eval'))", {"x": 5}), {}) == 6


@pytest.mark.parametrize("text", [
    "1 + 5 * 4", "not False", "(None, True, 1j + 3)", "{'x': [3, 4]}['x'][1]",
    "+b'abc'", "-'abc'", "~2j", "~2.5", "1 // 0", "1 +", b"0xff << 2",
])
def test_indirect_eval_without_namespace_matches_closed_expression(text):
    def observe(call):
        try:
            return "value", call(text)
        except Exception as exc:
            return "error", type(exc)

    assert observe(_INTERPRETER._eval) == observe(eval)


@pytest.mark.parametrize("text", [
    "0 and missing", "globals()", "(lambda: 12)", "(answer := 42)",
    "[x for x in ()]", "(1).real", "1 // 0 + callback()",
])
def test_indirect_eval_does_not_make_up_a_missing_frame(text):
    with pytest.raises(NotImplementedError, match="globals dictionary"):
        _INTERPRETER._eval(text)


def test_compiled_code_replacement_has_private_marks_and_round_trips():
    import _pcc_compile as compiler

    api = _INTERPRETER
    original = api.compile_string("(lambda n: n + 1)(x)", "private.py", 258)
    clone = original.replace(co_filename="copied.py", co_firstlineno=11)
    restored = compiler.restored(compiler.stored(original))
    assert clone._ops is not original._ops and restored._ops is not original._ops
    assert set(vars(compiler.Code())) == set(vars(original)) == set(vars(clone)) == set(vars(restored))
    assert original._ops[0] > 0
    clone._ops[0] *= -1
    clone._watch = object()
    clean = clone.replace()
    assert original._ops == restored._ops == clean._ops
    assert clean._shift == 10 and clean._watch is None and clean._version == clean._definition == 0
    for obj in original, restored, clean:
        assert api.eval_code(obj, {"x": 5}, None) == 6
    with pytest.raises(SyntaxError, match="no binding"):
        api.compile_string("def f():\n    nonlocal not_here\n", "private.py", 257)


def test_compiled_code_is_not_read_again_and_uses_fresh_namespaces(monkeypatch):
    api = _INTERPRETER
    expr = api.compile_string("x + len(names)", "test_expr.py", 258)
    assign = api.compile_string("answer = x + 2", "test_file.py", 257)
    monkeypatch.setattr(host_evaluator.parser, "parse_source", lambda *args: pytest.fail("parsed a second time"))
    global_names = {"x": 10, "names": (1, 2)}
    local_names = {"x": 20}
    assert api.eval_code(expr, global_names, local_names) == 22
    assert api.eval_code(expr, global_names, None) == 12
    assert api.eval_code(assign, global_names, local_names) is None
    assert local_names == {"x": 20, "answer": 22}
    assert global_names == {"x": 10, "names": (1, 2)}
    with pytest.raises(NameError):
        api.eval_code(expr, {"__builtins__": {}, "x": 2}, {})
    assert api.run_eval((expr, global_names), {}) == 12
    assert api.run_exec((assign, global_names), {}) is None
    assert global_names["answer"] == 12


def test_eval_reuses_arguments_but_never_the_namespace_or_execution_frame():
    api = _INTERPRETER
    code = api.compile_string("probe()", "frame.py", 258)
    scope = {"probe": api.getframe}
    args = (code, scope)
    assert api._bound_arguments("eval", args, {}, ("globals", "locals")) is args
    first = api.run_eval(args, {})
    other = {"probe": api.getframe}
    second = api.run_eval((code,), {"globals": other})
    assert first is not second
    assert first.f_locals is first.f_globals is scope
    assert second.f_locals is second.f_globals is other
    assert first.f_code is second.f_code is code
    empty = {}
    with pytest.raises(TypeError, match="locals"):
        api.run_eval((code, empty, 42), {})
    assert "__builtins__" not in empty
    with pytest.raises(TypeError, match="globals"):
        api.run_exec((code, 42, 42), {})


def test_two_argument_entry_gets_live_builtins_and_retains_the_real_frame():
    api = _INTERPRETER
    expression = api.compile_string("lookup()", "live.py", 258)
    assign = api.compile_string("x = lookup()", "live.py", 257)
    scope = {"__builtins__": {"lookup": api.getframe}}
    old = api.run_eval((expression, scope), {})
    replacement = {"lookup": lambda: 23}
    scope["__builtins__"] = replacement
    assert api.run_exec((assign, scope), {}) is None
    assert scope["x"] == 23 and old.f_locals is scope
    assert old.f_builtins is not replacement
    scope["__builtins__"] = {}
    with pytest.raises(NameError):
        api.run_eval((expression, scope), {})
    assert api.run_eval((expression, scope, {"lookup": lambda: 17}), {}) == 17


def test_native_live_module_entry(tmp_path):
    expected, actual = _compile_and_run(tmp_path, "live_entry", """
import builtins
import sys

code = compile('probe()', 'shared.py', 'eval')
assign = compile('total += probe()', 'shared.py', 'exec')
scope = {'__builtins__': {'probe': sys._getframe}}
first = eval(code, scope)
second = eval(code, scope)
print(first is second, first.f_globals is scope, second.f_locals is scope)
scope['__builtins__'] = {'probe': lambda: 7}
scope['total'] = 5
print(exec(assign, scope), scope['total'], eval(code, scope))
print(exec(code, scope), eval(assign, scope), scope['total'])
scope['__builtins__'] = builtins
print(eval(compile('len([1])', 'live.py', 'eval'), scope))
try:
    eval(code, scope)
except NameError as error:
    print(type(error).__name__)
print(eval(code, scope, {'probe': lambda: 8}))
events = []
def get_code():
    events.append('code')
    return compile("a + 1", "order.py", "eval")
def get_scope():
    events.append('scope')
    return {'a': 3}
print(eval(get_code(), get_scope()), events)
print(exec(get_code(), get_scope()), events)
for bad in ([], 4):
    try:
        eval(code, bad)
    except TypeError as error:
        print(str(error))
try:
    exec("x = 1", [])
except TypeError as error:
    print(str(error))
""")
    assert actual == expected


def test_eval_frame_tracks_the_actual_callable_and_replaced_location():
    api = _INTERPRETER
    expr = api.compile_string("\nprobe()", "initial.py", 258)
    changed = expr.replace(co_name="load", co_filename="module.pyx", co_firstlineno=301)
    assert (expr.co_name, expr.co_firstlineno, expr.co_filename) == ("<module>", 1, "initial.py")
    assert (changed.co_name, changed.co_qualname, changed.co_filename) == ("load", "<module>", "module.pyx")
    assert api.eval_code(changed, {}, {"probe": lambda: 7}) == 7
    global_names = {"probe": api.getframe}
    local_names = {}
    frame = api.eval_code(changed, global_names, local_names)
    assert frame.f_code is changed and frame.f_lineno == 302
    assert frame.f_locals is local_names and frame.f_globals is global_names
    with pytest.raises(AttributeError):
        changed.co_name = "immutable"
    with pytest.raises(TypeError):
        expr.replace(co_name=None)
    with pytest.raises(ValueError):
        expr.replace(co_firstlineno=-1)
    with pytest.raises(OverflowError):
        expr.replace(co_firstlineno=1 << 32)
    with pytest.raises(TypeError):
        expr.replace(not_a_field=1)


@pytest.mark.parametrize("source, start", (("(", 258), ("return 1", 257), ("1 +", 258), ("'", 258)))
def test_compile_diagnostic_keeps_source_filename(source, start):
    with pytest.raises(SyntaxError) as failure:
        _INTERPRETER.compile_string(source, "bad:name.py", start)
    assert failure.value.filename == "bad:name.py"
    with pytest.raises(SyntaxError) as other:
        _INTERPRETER._evaluate("1 +", {}, {})
    assert other.value.filename == "<string>"


_PROGRAM_TAIL = '''

import functools
import math
import operator
import os.path

for kind, call, sources in (("eval", eval, EVAL), ("exec", exec, EXEC)):
    for index in range(len(sources)):
        for separate in (False, True):
            line = outcome(call, sources[index], locals_for(separate))
            print(kind, index, separate, line.replace("\\n", " "), flush=True)
'''


@pytest.mark.parametrize("separate", [False, True])
@pytest.mark.parametrize("kind", ["eval", "exec"])
def test_interpreter_on_the_host_gives_cpython_results(kind, separate):
    real = eval if kind == "eval" else exec
    ours = _INTERPRETER._eval if kind == "eval" else _INTERPRETER._exec
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for source in cases.EVAL if kind == "eval" else cases.EXEC:
            if source == "r = open":
                continue
            expected = cases.outcome(real, source, cases.locals_for(separate))
            assert cases.outcome(ours, source, cases.locals_for(separate)) == expected, source


def _compile_and_run(tmp_path, name, program):
    """The output lines of ``program`` under CPython and compiled by pcc."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)], capture_output=True, text=True,
        timeout=60, stdin=subprocess.DEVNULL,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def _without_implementation(line):
    """``line`` without what depends on where a library function is written:
    the file of its module, and whether it is a builtin or a Python function."""
    line = re.sub(r"(from '[\w.]+') \([^)]*\)", r"\1", line)
    return line.replace("<builtin_function_or_method ", "<function ")


def test_native_program_gives_cpython_results(tmp_path):
    text = (_ROOT / "tests" / "python" / "eval_exec_cases.py").read_text(encoding="utf-8")
    expected, native = _compile_and_run(tmp_path, "eval_exec", text + _PROGRAM_TAIL)
    # Two of the sources print.
    assert [line for line in native if line == "1-2-3"] == ["1-2-3"] * 2
    expected = [line for line in expected if line != "1-2-3"]
    native = [line for line in native if line != "1-2-3"]
    sources = [source for source in cases.EVAL + cases.EXEC for _separate in range(2)]
    assert len(expected) == len(native) == len(sources)
    for source, real, ours in zip(sources, expected, native):
        kind, index, separate, real = real.split(" ", 3)
        assert ours.startswith(" ".join((kind, index, separate)) + " "), ours
        assert _without_implementation(ours.split(" ", 3)[3]) == _without_implementation(real), source


def test_native_short_expression_inputs(tmp_path):
    expected, native = _compile_and_run(tmp_path, "short_expression", r"""
import ast

for op in ("+", "-", "*", "**", "/", "//", "%", "@", "|", "^", "&", "<<", ">>"):
    source = "left0\t" + op + "  12 "
    tree = compile(source, "expr.py", "eval", ast.PyCF_ONLY_AST)
    print(ast.dump(tree, include_attributes=True))
    tree.body.left.id = "changed"
    print(compile(source, "e", "eval", ast.PyCF_ONLY_AST).body.left.id)
for source in ("7301 + 4", "x_1 - 1", "8 >> 1", "1 + 2 * 3", "01", "1+-2", "x +", "  2",
               "123456789012345678901", "3\r\n", "2e-3", "False", "1_00", b"3 ** 4"):
    try:
        code = compile(source, "expr.py", "eval")
        print(code.co_filename, eval(code, {"x_1": 5}))
    except SyntaxError as error:
        print(error.msg, error.filename, error.lineno, error.offset)
""")
    assert native == expected


def test_native_code_replacement_and_scope_resolution(tmp_path):
    expected, native = _compile_and_run(
        tmp_path, "compiled_code", """
import marshal

program = compile("(lambda a: a + x)(3)", "source.py", "eval")
other = program.replace(co_filename="changed.py", co_firstlineno=5)
restored = marshal.loads(marshal.dumps(program))
print(program is other, restored is program)
for current in (program, other, restored):
    print(current.co_filename, current.co_firstlineno, eval(current, {"x": 7}))

def check():
    body = "def outer(n):\\n    def inner():\\n        nonlocal n\\n        n += 1\\n        return n\\n    return inner"
    space = {}
    exec(compile(body, "closure.py", "exec"), space)
    increment = space["outer"](5)
    print(increment(), increment())

check()
""")
    assert native == expected


def test_native_module_body_calls_exec_as_a_value(tmp_path):
    """Without namespaces exec and eval use those of the calling module body."""
    expected, native = _compile_and_run(
        tmp_path, "exec_as_a_value", '''
import builtins

run = getattr(builtins, "exec")
value = getattr(builtins, "eval")
base = 10
run("""def added(x):
    return base + x
""")
print(added(2), "added" in globals(), added.__globals__ is globals())
base = 20
print(value("added(3)"), value("base + 1"), added(4))
print(run(compile("other = base * 2", "other.py", "exec")), other)
for name in ("first", "second"):
    run(name + " = name + '!'")
print(first, second)
''')
    assert native == expected


def test_native_wrappers_take_cpython_arguments(tmp_path):
    expected, native = _compile_and_run(
        tmp_path,
        "eval_arguments",
        '''
def show(call):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, error)


class Names:
    """A mapping that is no dict: only locals may be one."""

    def __init__(self):
        self.data = {"k": 4}

    def __getitem__(self, name):
        return self.data[name]

    def __setitem__(self, name, value):
        self.data[name] = value

    def keys(self):
        return self.data.keys()


show(lambda: eval("k + 1", {}, Names()))
show(lambda: eval(b"1 + 1", {}))
show(lambda: eval(5, {}))
show(lambda: eval("1", 5))
show(lambda: eval("1", {}, 5))
show(lambda: eval())
show(lambda: exec())
show(lambda: exec("1", {}, Names()))
show(lambda: exec(None, {}))
run = exec
space = {}
run("def f(n):\\n    return n * 2\\nvalue = f(4)", space)
print(space["value"], space["f"](5), sorted(space)[1:], "__builtins__" in space)
places = Names()
exec("k = k + 1\\nm = k", {}, places)
print(places.data)
evaluate = eval
print([evaluate(text, {"q": 3}) for text in ("q", "q * q", "-q")])

code = compile("k + 1", "scope.py", "eval")
update = compile("k += 2", "scope.py", "exec")
scope = {"k": 7}
print(evaluate(code, scope), evaluate(code, scope, Names()))
run(update, scope)
print(evaluate(code, globals=scope), evaluate(code, scope, locals={"k": 17}))
print(evaluate(code, {"__builtins__": {"k": 5}}))
print(evaluate("eval('k + 1')", scope, {"k": 20}))
print(evaluate("eval('k + 1', None, {'k': 40})", scope))
show(lambda: evaluate(code, scope, globals={}))
show(lambda: run(update, scope, None, None))
show(lambda: run(update, scope, closure=()))
''',
    )
    assert native == expected
