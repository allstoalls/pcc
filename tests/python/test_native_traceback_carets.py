"""Tracebacks print CPython's source and caret lines, no-libpython.

traceback_frame_display draws, for a span the compiler records, the source
lines and the ``~~~^^^`` line CPython's formatter draws for the same
positions. A native program records the span of the operation that failed
at each frame, CPython's: the attribute of a failed method lookup, the
target of a store or an unpack, the iterable of a for loop, the test of
an assert, the context expression of a with statement, the target of an
augmented assignment, the statement of a failed import. Its formatted
and uncaught tracebacks match CPython's line for line.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import textwrap
import traceback
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.exception_lowering import traceback_frame_display

DISPLAY_SAMPLE = textwrap.dedent(
    """
    value = compute(first, second)[index].attribute + other_value * 3
    result = (alpha
              + beta
              - gamma)
    chained = (builder.start()
               .middle(1)
               .finish())
    call = function(
        argument,
        keyword=value,
    )
    data["key"]["inner"] = items[1:2] or {"x": [1, 2, 3]}
    text = "π · " + f"{name!r:>10}" + 'é'
    lambda_value = sorted(values, key=lambda item: item.weight)[0]
    total += increment
    del table[key], other.attribute
    assert ready, message
    first, *middle, last = sequence
    """
)


def _cpython_display(path, node) -> str:
    frame = traceback.FrameSummary(
        path, node.lineno, "f", lookup_line=True,
        end_lineno=node.end_lineno, colno=node.col_offset, end_colno=node.end_col_offset,
    )
    return traceback.StackSummary().format_frame_summary(frame).split("\n", 1)[1]


def _pcc_display(lines, node) -> str:
    text, carets = traceback_frame_display(
        lines, node.lineno, node.col_offset, node.end_lineno, node.end_col_offset,
    )
    out = "".join("    " + line + "\n" for line in text.split("\n")) if text else ""
    if carets:
        out += "    " + " " * (carets & 0xFFFF) + "~" * ((carets >> 16) & 0xFFFF)
        out += "^" * ((carets >> 32) & 0xFFFF) + "~" * ((carets >> 48) & 0xFFFF) + "\n"
    return out


def _display_mismatches(path: Path):
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    skipped = (
        ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.If, ast.For,
        ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match,
    )
    total = 0
    mismatches = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.expr, ast.stmt)) or isinstance(node, skipped):
            continue
        total += 1
        want = _cpython_display(str(path), node)
        got = _pcc_display(lines, node)
        if got != want:
            mismatches.append((type(node).__name__, node.lineno, node.col_offset, want, got))
    return total, mismatches


def test_frame_display_matches_cpython_formatter_on_sample(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text(DISPLAY_SAMPLE, encoding="utf-8")
    total, mismatches = _display_mismatches(sample)
    assert total > 80
    assert mismatches == []


@pytest.mark.parametrize("size", [8, 32, 128])
def test_simple_attribute_spans_need_no_parser(monkeypatch, size):
    from pcc.frontends.python.codegen import exception_lowering as lowering

    def unexpected(*args):
        pytest.fail("plain attribute source was reparsed")

    monkeypatch.setattr(lowering, "_tb_parse_body", unexpected)
    lines = ["    answer = self.field" + str(i) for i in range(size)]
    for line, source in enumerate(lines, 1):
        text, carets = traceback_frame_display(lines, line, 13, line, len(source))
        assert text == source.strip()
        assert carets == 9 | ((len(source) - 13) << 32)


def test_a_statement_with_many_calls_is_read_once(monkeypatch):
    from pcc.frontends.python.codegen import exception_lowering as lowering

    read = []
    parse = lowering._tb_parse_body
    monkeypatch.setattr(lowering, "_tb_parse_body", lambda text: read.append(text) or parse(text))
    calls = [f"call_{i}()" for i in range(50)]
    source = "return (" + ", ".join(calls) + ")"
    for call in calls:
        column = source.index(call)
        text, carets = traceback_frame_display([source], 1, column, 1, column + len(call))
        assert text == source
        assert carets == column | ((len(call) - 2) << 16) | (2 << 32)
    assert read.count(source) == 1


@pytest.mark.parametrize("line", [
    "return f(a)", "return obj.f(a)", "name = f(a)", "name: int = f(a)",
    "return (f(a))", "return f(a) + d[a]", "return f(a) ** 2",
    "return f(a) << 1", "return f(a) @ b", "return f(a) // 2",
    "return f(a) if a else obj.field", "return obj.π + f(a)",
    "value = f(a)  # comment", "return λ(变量)", "return f(a)[1:3]",
])
def test_call_and_operator_carets_match_cpython(tmp_path, line):
    path = tmp_path / "statement.py"
    path.write_text("def example(a):\n    " + line + "\n", encoding="utf-8")
    total, mismatches = _display_mismatches(path)
    assert total > 1
    assert mismatches == []


def test_traceback_display_preserves_unpacked_long_runs():
    prefix = "result = "
    for width in (65535, 65536):
        source = prefix + "x" * width
        display = traceback_frame_display([source], 1, len(prefix), 1, len(source))
        if width == 65535:
            assert display == (source, len(prefix) | (width << 32))
        else:
            assert display == (source + "\n" + " " * len(prefix) + "^" * width, 0)


@pytest.mark.parametrize("module", ["datetime", "asyncio/base_events", "fractions"])
def test_frame_display_matches_cpython_formatter_on_stdlib_port(module):
    total, mismatches = _display_mismatches(
        Path(__file__).resolve().parents[2] / "pcc" / "stdlib" / (module + ".py")
    )
    assert total > 2000
    assert mismatches[:3] == []


PROGRAM = textwrap.dedent(
    """
    import os
    import traceback


    class Obj:
        def method(self, x):
            return 10 // x

        def chain(self):
            return self


    class Node:
        label: str
        child: "Node"

        def __init__(self, ready):
            if ready:
                self.label = "set"
                self.child = Node(False)

        def own_label(self):
            return self.label


    def gen():
        yield 1
        raise ValueError("in gen")


    def f_binop(x):
        return 1 + x


    def f_sub(d):
        return d["missing"] + 1


    def f_method(o):
        return o.method(0) * 2


    def f_chain(o):
        return (o.chain()
                 .chain()
                 .method(0))


    def f_multiline_call(o):
        value = o.method(
            0,
        )
        return value


    def f_dict_get(d):
        return d.get("x").upper()


    def f_long_binop(a, b, c):
        return (a
                + b
                + c)


    def f_augassign(x):
        total = 0
        total += x
        return total


    def f_assert(x):
        assert x > 5, "too small"


    def f_for_next():
        for x in gen():
            pass


    def f_for_nested():
        total = 0
        for a, b in [(1, 2), (3,)]:
            total += a
        return total


    def f_unpack_star():
        a, *b, c = [1]


    def f_list_unpack():
        [a, b] = (1, 2, 3)


    def f_with():
        with 5:
            pass


    def f_aug_sub(d):
        d["k"] += 1


    def f_aug_attr(o):
        o.count += 1


    def f_del(d):
        del d["x"]


    def f_from_import():
        from os import nonexistent_name_xyz


    def f_unset_own_field(node):
        return node.own_label()


    def f_unset_field(node: Node):
        return node.label


    def f_unset_nested_field(node: Node):
        return node.child.label


    CASES = [
        (f_binop, ("a",)), (f_sub, ({},)), (f_method, (Obj(),)), (f_chain, (Obj(),)),
        (f_multiline_call, (Obj(),)), (f_dict_get, ({},)), (f_long_binop, (1, 2, "c")),
        (f_augassign, ("s",)), (f_assert, (1,)), (f_for_next, ()), (f_for_nested, ()),
        (f_unpack_star, ()), (f_list_unpack, ()), (f_with, ()), (f_aug_sub, ({},)),
        (f_aug_attr, (object(),)), (f_del, ({},)), (f_from_import, ()),
        (f_unset_own_field, (Node(False),)), (f_unset_field, (Node(False),)),
        (f_unset_nested_field, (Node(True),)),
        (lambda: list(f_for_next()), ()),
    ]


    for fn, args in CASES:
        try:
            fn(*args)
        except Exception as exc:
            text = traceback.format_exc().replace(__file__, "FILE")
            path = getattr(exc, "path", None)
            print(text.replace(path, "PATH") if path else text)

    f_method(Obj())
    """
)


@pytest.mark.integration
def test_native_tracebacks_print_cpython_carets(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "carets.py"
    binary = tmp_path / "carets.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 1, expected.stderr
    assert '    return d.get("x").upper()\n           ^^^^^^^^^^^^^^^^\n' in expected.stdout
    assert "for +=: 'int' and 'str'" in expected.stdout
    assert "    return self.label\n           ^^^^^^^^^^\n" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60, env=environment,
    )
    assert native.returncode == 1
    assert native.stdout == expected.stdout
    assert native.stderr == expected.stderr
