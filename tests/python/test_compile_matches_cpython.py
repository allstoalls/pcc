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
    """Whether pcc compiles all of the syntax: no template strings yet."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return True
    return not any(isinstance(node, ast.TemplateStr) for node in ast.walk(tree))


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
    ("a", "f", "exec", ast.PyCF_OPTIMIZED_AST), ("x = t'{a}'", "f", "exec"),
])
def test_what_is_missing_is_refused(arguments):
    with pytest.raises(NotImplementedError):
        _ours(*arguments)


def _calls(tree):
    """What each function of a module may call: its own and its class's functions."""
    owners = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                owners.setdefault(child.name, []).append((child, isinstance(node, ast.ClassDef)))
    tables = {statement.targets[0].id: statement.value for statement in tree.body
              if isinstance(statement, ast.Assign) and isinstance(statement.value, (ast.List, ast.Tuple))}
    calls = {}
    for name, definitions in owners.items():
        found = calls[name] = set()
        for definition, _ in definitions:
            inside = []
            waiting = list(ast.iter_child_nodes(definition))
            while waiting:
                node = waiting.pop()
                inside.append(node)
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    waiting += ast.iter_child_nodes(node)
            bound = {node.arg for node in inside if isinstance(node, ast.arg)}
            bound |= {node.id for node in inside if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
            for node in list(inside):
                if isinstance(node, ast.Name) and node.id in tables:
                    inside += ast.walk(tables[node.id])
            for node in inside:
                if isinstance(node, ast.Name):
                    if node.id not in bound and not all(method for _, method in owners.get(node.id, ())):
                        found.add(node.id)
                elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
                    found.add(node.attr)
        found.intersection_update(owners)
    return calls


def test_type_parameters(capsys):
    from tests.fixtures.native import evaluated_type_parameters as programs

    for source in programs.SOURCES:
        programs.run(source)
        expected = capsys.readouterr().out
        programs.run(source, lambda text, names: host_evaluator.run_exec((text, names), {}))
        assert capsys.readouterr().out == expected, source


def _entries(error):
    """What the traceback of ``error`` and of those it is chained to must say."""
    chain = []
    while error is not None and error not in chain:
        chain.append(error)
        error = error.__cause__ or error.__context__
    return chain


def test_tracebacks_are_cpythons():
    """The frames of the source that an error passes, for every source of the
    fixture. The evaluator tells the runtime of them; here it fills a list,
    which cannot follow the group that ``except*`` makes of what is left."""
    from tests.fixtures.native.evaluated_tracebacks import SOURCES, entries

    frames = host_evaluator.frames
    for source in SOURCES:
        if "except*" in source:
            continue
        with pytest.raises(BaseException) as expected:
            exec(compile(source, "<s>", "exec"), {})
        frames.recorded[0] = told = []
        try:
            with pytest.raises(BaseException) as found:
                host_evaluator.run_exec((_ours(source, "<s>", "exec"), {}), {})
        finally:
            frames.recorded[0] = None
        assert [(type(error), [entry[1:4:2] for entry in reversed(told) if entry[0] is error])
                for error in _entries(found.value)] == [
                    (type(error), entries(error)) for error in _entries(expected.value)], source


@pytest.mark.parametrize("name", ["_ast_parser", "_pcc_symbols", "_pcc_compile", "_pcc_eval", "_pcc_annotation_text",
                                  "_pcc_frames", "_symtable"])
def test_every_cycle_of_calls_has_a_function_that_counts(name):
    """Without one, a deep source would overflow the native stack."""
    tree = ast.parse((host_evaluator.STDLIB / (name + ".py")).read_text(encoding="utf-8"))
    counted, = (ast.literal_eval(statement.value) for statement in tree.body
                if isinstance(statement, ast.Assign)
                and ast.unparse(statement.targets[0]) == "__pcc_recursion_counts__")
    calls = _calls(tree)
    assert set(counted) <= set(calls)
    # A binary operator's right side binds more tightly: six levels at most.
    left = {function: found - set(counted) - ({"binary"} if name == "_ast_parser" else set())
            for function, found in calls.items() if function not in counted}
    while left:
        done = [function for function, found in left.items() if not found & set(left)]
        assert done, sorted(left)
        for function in done:
            del left[function]


@pytest.mark.parametrize("source", [
    "x" + " + x" * 3000, "-" * 3000 + "x", "not " * 3000 + "x", "x if x else " * 1000 + "x", "2 ** -" * 500 + "x",
    "(" * 200 + "x" + ")" * 200, "[" * 199 + "x" + "]" * 199, "f(" * 100 + "x" + ")" * 100,
    "lambda: " * 60 + "x", "if x: x\n" + "elif x: x\n" * 1500 + "else: x",
], ids=lambda source: source[:9])
def test_long_sources(source):
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(20000)        # on the host every function counts
    try:
        code = _ours(source, "f", "exec")
    finally:
        sys.setrecursionlimit(limit)
    assert _described(code) == _described(compile(source, "f", "exec", 0, True))
