"""``ast`` trees that pcc's evaluator makes and compiles, beside CPython's, on the host.

``compile_tree_cases.txt`` holds a source a line, escaped, after what it is
for: type comments, the mode "func_type", syntax newer than a
``feature_version``, and sources whose trees are broken field by field.
"""
from __future__ import annotations

import ast
import warnings
from pathlib import Path

import pytest

from tests.python import host_evaluator

TYPE_COMMENTS = ast.PyCF_ONLY_AST | ast.PyCF_TYPE_COMMENTS
PLACE = {"lineno": 1, "col_offset": 0, "end_lineno": 1, "end_col_offset": 9}


def _sources():
    kinds = {}
    for line in (Path(__file__).parent / "compile_tree_cases.txt").read_text(encoding="ascii").splitlines():
        kind, _, source = line.partition(" ")
        kinds.setdefault(kind, []).append(source.encode("ascii").decode("unicode_escape"))
    return kinds


SOURCES = _sources()


def _ours(*args, **kwargs):
    return host_evaluator.run_compile(args, kwargs, 0)


def _outcome(call, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            result = call(*args, **kwargs)
        except SyntaxError as error:
            return type(error), error.args
        except Exception as error:
            return type(error), str(error)
    if isinstance(result, ast.AST):
        return ast.dump(result, include_attributes=True)
    return result.co_name, result.co_flags, result.co_firstlineno


def _same(*args, **kwargs):
    kwargs.setdefault("dont_inherit", True)
    assert _outcome(_ours, *args, **kwargs) == _outcome(compile, *args, **kwargs), (args, kwargs)


def test_type_comments():
    for source in SOURCES["comments"]:
        for text in (source, source + "\n"):
            for mode in ("exec", "single", "eval"):
                _same(text, "<s>", mode, TYPE_COMMENTS)
            _same(text, "<s>", "exec", ast.PyCF_ONLY_AST)


def test_function_types():
    for source in SOURCES["func_type"]:
        for flags in (0, ast.PyCF_ONLY_AST, TYPE_COMMENTS):
            _same(source, "<s>", "func_type", flags)


@pytest.mark.parametrize("version", range(4, 16))
def test_older_versions(version):
    for source in SOURCES["versions"]:
        for text in (source, source + "\n"):
            _same(text, "<s>", "exec", ast.PyCF_ONLY_AST, _feature_version=version)


def _name(context, name="y"):
    return ast.Name(name, context, **PLACE)


def _wrong_values():
    one = ast.Constant(1, **PLACE)
    return [
        None, 5, "x", "None", [], ast.Pass(**PLACE), one, ast.Constant([1], **PLACE), _name(ast.Store()),
        _name(ast.Load()), ast.Load(), ast.Add(), [_name(ast.Load())], [_name(ast.Store())], [one],
        ast.MatchStar("r", **PLACE), [ast.MatchStar("r", **PLACE)], [ast.MatchAs(None, "q", **PLACE)],
        [ast.Pass(**PLACE)], ast.arguments(), (1, (2.5, frozenset(["a"]))), (1, [2]), 2 ** 40,
        ast.Starred(_name(ast.Load()), ast.Load(), **PLACE),
    ]


@pytest.mark.parametrize("flags", [0, ast.PyCF_ONLY_AST, ast.PyCF_OPTIMIZED_AST])
@pytest.mark.parametrize("number", range(len(SOURCES["broken"])))
def test_broken_trees(number, flags):
    """compile() checks a tree as CPython does: each field in turn is missing or wrong."""
    tree = ast.parse(SOURCES["broken"][number])
    _same(tree, "<s>", "exec", flags)
    singletons = (ast.expr_context, ast.operator, ast.unaryop, ast.cmpop, ast.boolop)
    for node in list(ast.walk(tree)):
        if isinstance(node, singletons):
            continue
        for name in node._fields + node._attributes:
            kept = getattr(node, name)
            delattr(node, name)
            # CPython's own compiler fails when a bare handler is not the last one.
            if not (type(node) is ast.ExceptHandler and name == "type" and flags == 0):
                _same(tree, "<s>", "exec", flags)
            for value in _wrong_values():
                setattr(node, name, value)
                if not (type(node) is ast.ExceptHandler and value is None and flags == 0):
                    _same(tree, "<s>", "exec", flags)
            setattr(node, name, kept)


@pytest.mark.parametrize("optimize", [-1, 0, 1, 2])
def test_optimized_trees(optimize):
    sources = SOURCES["broken"] + [
        "'''doc'''\nx = 1 + 2 * 3, -(-1), not True, not a in b, 'a' 'b', (1, (2, 3)), 'a' * 3, 'a' * 5000\n",
        "def f():\n    'doc'\n    return __debug__\nclass A:\n    '''doc'''\n",
        "'%s %r %a %% %5s' % (a, b, c, d); '%d' % (a,); '%s' % a; 2 ** 1000; 2 ** 10000; 1 << 5; (1, 2)[0]\n",
        "for a in [1, 2]: pass\nfor a in {1, 2}: pass\nb in [1, x]; b in {1, 2}; [a for a in [1, 2]]; 1 / 0; -'a'\n",
    ]
    for source in sources:
        _same(source, "<s>", "exec", ast.PyCF_OPTIMIZED_AST, optimize=optimize)
        _same(ast.parse(source), "<s>", "exec", ast.PyCF_OPTIMIZED_AST, optimize=optimize)


def test_trees_run():
    tree = ast.parse("def f(a, *b):\n    return [a + i for i in b]\nfound = f(1, 2, 3)")
    names = {}
    host_evaluator.run_exec((_ours(tree, "<s>", "exec"), names), {})
    assert names["found"] == [3, 4]
