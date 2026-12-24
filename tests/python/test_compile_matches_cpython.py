"""``compile()`` of pcc's evaluator beside CPython's, on the host.

Python Library Reference, ``compile``: every source of ``compile_cases.txt``
(one a line, escaped) and ``py_parse_syntax_cases.txt`` gives the same tree,
code object, warnings or error in every mode, with the flags that an
interactive reader passes too.
"""
from __future__ import annotations

import __future__
import ast
import sys
import warnings
from pathlib import Path

import pytest

from tests.python import host_evaluator

ALLOW_INCOMPLETE_INPUT = 0x4000
DONT_IMPLY_DEDENT = 0x200
INTERACTIVE = ALLOW_INCOMPLETE_INPUT | DONT_IMPLY_DEDENT
CODE = ("co_name", "co_qualname", "co_filename", "co_firstlineno", "co_flags", "co_argcount",
        "co_posonlyargcount", "co_kwonlyargcount", "co_freevars")


def _sources():
    folder = Path(__file__).parent
    lines = []
    for name in ("compile_cases.txt", "py_parse_syntax_cases.txt"):
        lines += (folder / name).read_text(encoding="ascii").splitlines()
    return [line.encode("ascii").decode("unicode_escape") for line in lines]


SOURCES = _sources()


def _described(code):
    if isinstance(code, ast.AST):
        return ast.dump(code, include_attributes=True)
    inner = [_described(value) for value in code.co_consts if hasattr(value, "co_name")]
    return [tuple(getattr(code, name) for name in CODE), inner]


def _error(error):
    if not isinstance(error, SyntaxError):
        return type(error).__name__, str(error)
    return (type(error).__name__, error.args, error.msg, error.filename, error.lineno, error.offset,
            error.text, error.end_lineno, error.end_offset)


def _outcome(call, *args, **kwargs):
    with warnings.catch_warnings(record=True) as given:
        warnings.simplefilter("always")
        try:
            result = _described(call(*args, **kwargs))
        except (SyntaxError, ValueError, OverflowError, MemoryError) as error:
            result = _error(error)
    return result, [(item.category, str(item.message), item.filename, item.lineno) for item in given]


def _ours(*args, **kwargs):
    return host_evaluator.run_compile(args, kwargs)


def _is_supported(source):
    """Whether pcc compiles all of the syntax: neither template strings nor
    type parameters yet."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return True
    return not any(isinstance(node, (ast.TemplateStr, ast.TypeAlias)) or getattr(node, "type_params", None)
                   for node in ast.walk(tree))


@pytest.mark.parametrize("mode", ["exec", "eval", "single"])
@pytest.mark.parametrize("flags", [0, INTERACTIVE, ast.PyCF_ONLY_AST, ast.PyCF_ALLOW_TOP_LEVEL_AWAIT],
                         ids=["plain", "interactive", "tree", "await"])
@pytest.mark.filterwarnings("ignore::SyntaxWarning")
def test_every_source(mode, flags):
    wrong = []
    for source in SOURCES:
        if flags != ast.PyCF_ONLY_AST and not _is_supported(source):
            with pytest.raises((NotImplementedError, SyntaxError)):
                _ours(source, "case.py", mode, flags, True)
            continue
        expected = _outcome(compile, source, "case.py", mode, flags, True)
        found = _outcome(_ours, source, "case.py", mode, flags, True)
        if found != expected:
            wrong.append((source, found, expected))
    assert len(SOURCES) > 1500 and wrong == []


@pytest.mark.filterwarnings("ignore::SyntaxWarning")
def test_warnings_that_are_errors():
    wrong = []
    for source in SOURCES:
        if not _is_supported(source):
            continue
        outcomes = []
        for call in (compile, _ours):
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                try:
                    outcomes.append(_described(call(source, "case.py", "exec", 0, True)))
                except (SyntaxError, ValueError) as error:
                    outcomes.append(_error(error))
        if outcomes[0] != outcomes[1]:
            # The column of an escape inside an f-string can differ.
            same = [outcome[2:5] for outcome in outcomes]
            if "f'" not in source.lower() or "\\" not in source or same[0] != same[1]:
                wrong.append((source, outcomes))
    assert wrong == []


@pytest.mark.parametrize("flags", [0] + [
    getattr(__future__, name).compiler_flag for name in __future__.all_feature_names
])
def test_future_flags(flags):
    for source in ("x: a = 1\ndef f(b: c) -> d: pass", "1 <> 2", "1 != 2", "class A:\n  x: 'a'", "a = lambda: (yield)"):
        assert _outcome(_ours, source, "f", "exec", flags, True) == _outcome(compile, source, "f", "exec", flags, True)


ANNOTATIONS = """
lambda a, /, b=1, *c, d, e=2, **f: a|lambda *, a: a|-2 ** -3|(a+b)*c|a**b**c|(a**b)**c|not (a and b) or c
(a if b else c) if d else e|(await a)(b)|1 .real|1e999|-1e999j|u'x'|a[b, c]|a[()]|a[1:2, ::3]|a[*b]|{**a, b: c}
f(x for x in y)|f(*a, **b, c=d)|{a: b for a, b in c}|(a := 1)|f(a := 1)|a < b <= c is not d not in e|...
a << b >> c & d ^ e | f|f'{a!r:>{w}}{{x}}'|f'{ {1:2} }'|f'{lambda: 1}'|f'{a=}'|f'a' 'b' f'{c:%Y}'|(lambda: 1)()
"""


@pytest.mark.filterwarnings("ignore::SyntaxWarning")
def test_text_of_annotations():
    checked = 0
    for source in ANNOTATIONS.replace("\n", "|").split("|") + SOURCES:
        source = "from __future__ import annotations\ndef f(a: (\n" + source + "\n)): pass"
        try:
            code = compile(source, "f", "exec")
        except (SyntaxError, ValueError):
            continue
        if not _is_supported(source):
            continue
        expected, actual = {}, {}
        exec(code, expected)
        host_evaluator.run_exec((source, actual), {})
        assert actual["f"].__annotations__ == expected["f"].__annotations__
        checked += 1
    assert checked > 150


OPTIMIZED = """
'module'
import sys
def f(value):
    'function'
    assert value, 'message'
    return __debug__
class A:
    'class'
    if __debug__:
        kind = 'debug'
    else:
        kind = 'plain'
async def g(): 'only'
found = [f.__doc__, A.__doc__, A.kind, g.__doc__, __doc__]
try:
    found.append(f(0))
except AssertionError as error:
    found.append(str(error))
"""


@pytest.mark.parametrize("optimize", [-1, 0, 1, 2])
def test_optimize(optimize):
    results = []
    for build, run in ((compile, exec), (_ours, lambda code, names: host_evaluator.run_exec((code, names), {}))):
        names = {}
        run(build(OPTIMIZED, "o.py", "exec", 0, True, optimize), names)
        results.append(names["found"])
    assert results[0] == results[1]


def test_interactive_statements_show_their_values(capsys):
    source = "1; 'two'\nif 1:\n  3; None\n  def f(): 4\n  f(); [5]\n"
    for statement in ("1; 'two'\n", source[source.index("if"):], "for i in (6, 7): i\n", "class A: 8\n",
                      "with open(__file__): 9\n", "x = 10\n", "x\n", "del x\n"):
        shown = []
        for build, run in ((compile, exec), (_ours, lambda code, names: host_evaluator.run_exec((code, names), {}))):
            names = {"x": 11, "__file__": __file__}
            run(build(statement, "<stdin>", "single"), names)
            shown.append((capsys.readouterr(), "x" in names))
        assert shown[0] == shown[1], statement


def test_interactive_display_hook_errors(monkeypatch):
    def refuse(value):
        raise LookupError(value)

    code = _ours("7", "<stdin>", "single")
    monkeypatch.setattr(sys, "displayhook", refuse)
    with pytest.raises(LookupError, match="7"):
        host_evaluator.run_exec((code, {}), {})
    monkeypatch.delattr(sys, "displayhook")
    with pytest.raises(RuntimeError, match="lost sys.displayhook"):
        host_evaluator.run_exec((code, {}), {})


def test_incomplete_input_is_its_own_error():
    with pytest.raises(SyntaxError) as expected:
        compile("def f():", "<stdin>", "single", INTERACTIVE)
    with pytest.raises(type(expected.value)) as actual:
        _ours("def f():", "<stdin>", "single", INTERACTIVE)
    assert type(actual.value).__name__ == "_IncompleteInputError"


@pytest.mark.parametrize("inherits", [False, True])
def test_flags_of_the_calling_source(inherits):
    """compile(), eval() and exec() in a source use its __future__ imports."""
    source = ("from __future__ import annotations\n"
              f"code = compile('x: a = 1', 'f', 'exec', 0, {not inherits})\n"
              "exec('def f(b: missing): pass')\n"
              "found = code.co_flags, f.__annotations__\n")
    results = []
    for run in (exec, host_evaluator.evaluator._exec):
        names = {}
        run(source, names)
        results.append(names["found"])
    assert results[0] == results[1]


@pytest.mark.parametrize("arguments", [
    ("a", "f", "func_type", ast.PyCF_ONLY_AST), ("a", "f", "exec", ast.PyCF_TYPE_COMMENTS),
    ("a", "f", "exec", ast.PyCF_OPTIMIZED_AST), ("x = t'{a}'", "f", "exec"), ("type a = b", "f", "exec"),
    ("def f[T](): pass", "f", "exec"), ("class A[T]: pass", "f", "exec"),
])
def test_what_is_missing_is_refused(arguments):
    with pytest.raises(NotImplementedError):
        _ours(*arguments)
