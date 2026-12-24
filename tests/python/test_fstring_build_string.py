"""f-strings join their parts the way CPython's BUILD_STRING does.

Language Reference 2.4.3 (f-strings): each replacement field is formatted
with ``format(value, spec)`` (``__format__``; Library Reference, Built-in
Functions: format), which raises TypeError unless the result is a str, and
the parts are concatenated into the result. CPython concatenates by value
(BUILD_STRING), so a str subclass returned by ``__format__`` never has its
``__add__`` consulted and a multi-part f-string is an exact str. A sole
field is the formatted value itself, so its identity (a str subclass) is
kept.

Both lifts join the parts with the ``__pcc_fstring_concat`` intrinsic, which
type inference types ``str``. Codegen evaluates all parts and joins them in one
``py_str_concat_parts`` (two in ``py_str_concat``, more than six in groups of
six), so the text is allocated once, not once per part. Inside a
class body the intrinsic keeps its name (Language Reference 6.2.1 mangles
only the program's private names, here ``self.__n`` in a field). A str
method whose operand is an f-string therefore takes the native str helper
instead of a dynamic attribute lookup and bound-method call.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest


SOURCE = '''class Loud(str):
    def upper(self):
        return "LOUD:" + str.upper(self)

    def __add__(self, other):
        return "added"

    def __radd__(self, other):
        return "radded"


class Fmt:
    def __format__(self, spec):
        return Loud("fmt" + spec)


class BadFmt:
    def __format__(self, spec):
        return 7


class Box:
    def __init__(self, n):
        self.__n = n

    def label(self, width):
        return f"box {self.__n}:{width:>3}!"


def starts(line: str, opcode: str) -> bool:
    return line.startswith(f"{opcode} ")


def prefixed(line: str, opcode: str) -> bool:
    prefix = f"  {opcode} "
    return line.startswith(prefix)


def main() -> None:
    print("starts", starts("ldr x0", "ldr"), starts("ldrb x0", "ldr"), starts("str", "str"))
    print("prefixed", prefixed("  str x1", "str"), prefixed("stp", "stp"))
    n = 0
    for i in range(1000):
        if starts(f"op{i % 7} x", "op3"):
            n += 1
    print("count", n)
    text = f"{n}-{n + 1}"
    print("methods", text.split("-"), text.find("-"), text.replace("-", "+"), len(text))
    one = f"{Fmt()}"
    print("single", type(one).__name__, one.upper())
    left = f"{Fmt()}!"
    right = f"<{Fmt():x}"
    both = f"{Fmt()}{Fmt():y}"
    print("joined", type(left).__name__, left, left.upper())
    print("joined-right", type(right).__name__, right)
    print("joined-both", type(both).__name__, both)
    print("call", type(format(Fmt(), "x")).__name__, format(Fmt(), "x").upper())
    try:
        f"{BadFmt()}"
    except TypeError as exc:
        print("bad", type(exc).__name__)
    try:
        f"x{BadFmt()}"
    except TypeError as exc:
        print("bad-joined", type(exc).__name__)
    accent = "\\u00e9"
    print("spec", f"{3.5:>6}|{42:04d}|{'ab'!r}|{'ab'!s}|{accent!a}")
    print("text", f"plain", f"", f"{'nested ' + f'{n}'}")
    a, b, c = 1, "\u00e9t\u00e9", Fmt()
    for joined in (f"{a}{b}{c}", f"{a}-{b}-", f"{a}-{b}-{c}", f"{a}-{b}-{c}.",
                   f"{a}-{b}-{c}.{a}", f"{a}-{b}-{c}.{a}{b}{c}+{a}={b}{a}!{c}"):
        print("parts", type(joined).__name__, len(joined), joined, joined[-3:], joined == "" + joined)
    long = f"{a}{a}{a}{a}{a}{a}|{a}{a}{a}{a}{a}|{a}{a}{a}{a}{a}|{a}{a}{a}{a}{a}|{a}{a}{a}{a}{a}|{a}{a}{a}{a}{a}|{b}"
    print("long", len(long), long)
    seen = []
    def note(value, fail=False):
        seen.append(value)
        if fail:
            raise ValueError(value)
        return value
    try:
        f"{note(1)}a{note(2)}b{note(3, True)}c{note(4)}"
    except ValueError as exc:
        print("order", seen, exc)
    print("method", Box(7).label(2))
    for count in (1, 3):
        print(f"{count} item{'s' if count != 1 else ''} [{count != 1!r:>5}]")


main()
'''

EXPECTED = '''starts True False False
prefixed True False
count 143
methods ['143', '144'] 3 143+144 7
single Loud LOUD:FMT
joined str fmt! FMT!
joined-right str <fmtx
joined-both str fmtfmty
call Loud LOUD:FMTX
bad TypeError
bad-joined TypeError
spec    3.5|0042|'ab'|ab|'\\xe9'
text plain  nested 143
parts str 7 1étéfmt fmt True
parts str 6 1-été- té- True
parts str 9 1-été-fmt fmt True
parts str 10 1-été-fmt. mt. True
parts str 11 1-été-fmt.1 t.1 True
parts str 28 1-été-fmt.1étéfmt+1=été1!fmt fmt True
long 40 111111|11111|11111|11111|11111|11111|été
order [1, 2, 3] 3
method box 7:  2!
1 item [False]
3 items [ True]
'''


def _concat_calls(node, found):
    from pcc.frontends.python import py_ast as pa

    if isinstance(node, pa.Call) and isinstance(node.func, pa.Name):
        if node.func.ident == "__pcc_fstring_concat":
            found.append(node)
    if isinstance(node, (tuple, list)):
        for item in node:
            _concat_calls(item, found)
        return found
    fields = getattr(node, "__dataclass_fields__", None)
    if fields is None:
        return found
    for name in fields:
        if name != "span":
            _concat_calls(getattr(node, name), found)
    return found


def _binop_adds(node, found):
    from pcc.frontends.python import py_ast as pa

    if isinstance(node, pa.BinOp) and node.op == "+":
        found.append(node)
    if isinstance(node, (tuple, list)):
        for item in node:
            _binop_adds(item, found)
        return found
    fields = getattr(node, "__dataclass_fields__", None)
    if fields is None:
        return found
    for name in fields:
        if name != "span":
            _binop_adds(getattr(node, name), found)
    return found


PROBE = '''def probe(line: str, opcode: str) -> bool:
    return line.startswith(f"{opcode} ")
'''


def _lift_probe(source, lift):
    # Keep the compiler out of idle test workers during native linking.
    if lift == "pcc":
        from pcc.frontends.python.py_lift import parse_and_lift
        return parse_and_lift(source, "probe.py", "probe")
    from pcc.frontends.python.parser import parse
    return parse(source, "probe.py")


@pytest.mark.parametrize("lift", ["pcc", "cpython_ast"])
def test_lifts_join_fstring_parts_with_build_string_intrinsic(lift):
    # Both lifts produce one builtin concat of all parts and no ``+``.
    source = 'def probe(a, b):\n    return f"<{a}|{b!r}:{b:>3}>"\n'
    module = _lift_probe(source, lift)
    concats = _concat_calls(module, [])
    assert [len(call.args) for call in concats] == [7]
    assert all(call.builtin_callee for call in concats)
    assert _binop_adds(module, []) == []


@pytest.mark.parametrize("lift", ["pcc", "cpython_ast"])
def test_fstring_join_in_class_keeps_intrinsic_name_and_mangles_fields(lift):
    # Language Reference 6.2.1: private names in the fields are mangled for
    # the class; the join intrinsic the lift wrote is not a program name.
    source = (
        "class Box:\n"
        "    def label(self, width):\n"
        "        return f'box {self.__n}:{width}!'\n"
    )
    module = _lift_probe(source, lift)
    concats = _concat_calls(module, [])
    assert [len(call.args) for call in concats] == [5]
    text = repr(module)
    assert "_Box__pcc_fstring_concat" not in text
    assert "_Box__n" in text


def test_fstring_join_is_typed_str_and_feeds_native_str_method():
    from pcc.frontends.python import py_ast as pa
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(PROBE, "probe.py", "probe"))
    concats = _concat_calls(module, [])
    assert concats and all(isinstance(call.ty, pa.StrType) for call in concats)
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    text = str(codegen.generate(module))
    body = re.search(r"^define [^\n]*@user_probe_probe\([^\n]*\).*?^}", text, re.M | re.S)
    assert body is not None
    body_text = body.group(0)
    assert re.search(r"\bcall [^\n]*@py_str_concat\(", body_text)
    assert re.search(r"\bcall [^\n]*@py_str_startswith\(", body_text)
    assert "@py_obj_getattr(" not in body_text
    assert "@py_obj_add(" not in body_text


@pytest.mark.parametrize("parts, pairs, joins", [(2, 1, 0), (3, 0, 1), (6, 0, 1), (7, 0, 2), (13, 0, 3), (40, 0, 9)])
def test_fstring_join_allocates_once_per_six_parts(parts, pairs, joins):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    source = 'def probe(a: str) -> str:\n    return f"' + "{a}" * parts + '"\n'
    module = infer_module(parse_and_lift(source, "probe.py", "probe"))
    text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    body = re.search(r"^define [^\n]*@user_probe_probe\([^\n]*\).*?^}", text, re.M | re.S).group(0)
    assert len(re.findall(r"\bcall [^\n]*@py_str_concat\(", body)) == pairs
    assert len(re.findall(r"\bcall [^\n]*@py_str_concat_parts\(", body)) == joins


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "fstring_build_string.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_fstring_build_string_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "fstring_build_string.py"
    binary = tmp_path / "fstring_build_string"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
