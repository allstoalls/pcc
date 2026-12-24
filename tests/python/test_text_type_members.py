"""str, bytes and bytearray methods are members of their type objects.

Python finds a method on the receiver's type (Language Reference 6.3.1,
attribute references; Library Reference "Text Sequence Type -- str" and
"Bytes and Bytearray Operations"). pcc's compiler serves many str and bytes
calls directly when it knows the receiver, but a receiver of unknown static
type, ``getattr(v, name)``, ``type(v).name(v)``, ``bytes.name(v)`` and a str
subclass all ask the type itself. The str type answered only for count,
startswith, endswith, find and ``__len__``, and the bytes and bytearray
types for find alone, so ``v.upper()`` on a dyn bytes value, ``s.index(x)``
on a dyn str and ``Sub("a").title()`` raised AttributeError.

The runtime now installs every method of these types in the type's
namespace as a native function carrying the method's CPython signature
(py_str_accessors, py_bytes_members). Each program below calls every name
through one access kind on a str, a bytes and a bytearray value and must
print what CPython prints: a value, or the exception type for a name the
type does not have and for invalid arguments.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.unary_call_lowering import (
    NATIVE_BYTEARRAY_BOUND_MEMBERS,
    NATIVE_BYTEARRAY_SPECIAL_MEMBERS,
    NATIVE_BYTEARRAY_TYPE_MEMBERS,
    NATIVE_BYTES_SPECIAL_MEMBERS,
    NATIVE_BYTES_TYPE_MEMBERS,
    NATIVE_BYTES_UNBOUND_MEMBERS,
    NATIVE_STR_TYPE_MEMBERS,
)
from py_class_sources import joined_source_path


REPO_ROOT = Path(__file__).resolve().parents[2]

NAMES = tuple(sorted(
    name for name in NATIVE_STR_TYPE_MEMBERS | NATIVE_BYTES_TYPE_MEMBERS
    if not name.startswith("__")
))

# Call shapes per name: defaults, keywords, ranges and invalid arguments.
_TEXT_SHAPES = {
    "center": ("(13, '-')", "(13)"),
    "count": ("('b')", "('b', 1, 4)"),
    "encode": ("()", "('utf-8', 'strict')", "(errors='strict')"),
    "endswith": ("('d')", "('c', 0, 4)", "(('x', 'd'))"),
    "expandtabs": ("()", "(4)", "(tabsize=2)"),
    "find": ("('b')", "('b', 2)"),
    "format": ("()", "(1, k=2)"),
    "format_map": ("({})", "()", "({}, 1)", "(m={})"),
    "index": ("('b')", "('b', 2)", "('q')"),
    "join": ("(['p', 'q'])", "(('p', 'q'))", "(1)"),
    "ljust": ("(12)", "(12, '*')", "(12, 'xy')"),
    "lstrip": ("()", "('A')", "(1)"),
    "partition": ("(',')", "('')"),
    "removeprefix": ("('A')", "(b'A')"),
    "removesuffix": ("('d')",),
    "replace": ("('b', 'z')", "('b', 'z', 1)", "('b', 'z', count=1)"),
    "rfind": ("('b')", "('b', 1)"),
    "rindex": ("('b')", "('q')"),
    "rjust": ("(12, '*')",),
    "rpartition": ("(',')",),
    "rsplit": ("()", "(',', 1)"),
    "rstrip": ("()", "('d')"),
    "split": ("()", "(',')", "(',', 1)", "(maxsplit=1)", "('')"),
    "splitlines": ("()", "(True)", "(keepends=True)"),
    "startswith": ("('A')", "('b', 1)", "(('x', 'A'))", "(65)"),
    "strip": ("()", "('Ad')"),
    "translate": ("({98: 'X'})",),
    "zfill": ("(12)",),
}
_BINARY_SHAPES = {
    "center": ("(9, b'-')", "(9, b'xy')", "(9, '-')"),
    "count": ("(b'b')", "(98)", "(b'b', 2)", "(300)", "('b')"),
    "decode": ("()", "('ascii')", "('utf-8', 'strict')", "(errors='strict')", "(1)"),
    "endswith": ("(b'b')", "(b'c', 0, 4)", "((b'x', b'b'))", "('b')"),
    "expandtabs": ("()", "(4)"),
    "hex": ("()", "(':')", "(b'-', 2)", "(':', -2)", "(None)", "('::')"),
    "index": ("(b'b')", "(b'q')"),
    "join": ("([b'p', b'q'])", "((b'p', bytearray(b'q')))", "(['p'])"),
    "ljust": ("(9)", "(9, b'*')", "(9, '*')"),
    "lstrip": ("(b'A')", "('A')"),
    "partition": ("(b',')", "(b'')", "(',')"),
    "removeprefix": ("(b'A')", "(b'x')"),
    "removesuffix": ("(b'b')",),
    "replace": ("(b'b', b'z')", "(b'b', b'z', 1)", "(b'', b'-')", "(b'', b'-', 2)", "('b', b'z')"),
    "rfind": ("(b'b')", "(b'b', 0, 3)"),
    "rindex": ("(b'b')", "(b'q')"),
    "rjust": ("(9, b'*')",),
    "rpartition": ("(b',')",),
    "rsplit": ("()", "(b',', 1)"),
    "rstrip": ("(b'b')",),
    "split": ("()", "(b',')", "(b',', 1)", "(sep=b',', maxsplit=1)", "(b'')"),
    "splitlines": ("()", "(True)"),
    "startswith": ("(b'A')", "(b'b', 1)", "((b'x', b'A'))", "('A')", "(65)"),
    "strip": ("()", "(b'Ad')"),
    "translate": ("(None, b'b')", "(None, delete=b'b')", "(bytes(range(256)).swapcase())", "(b'x')"),
    "zfill": ("(8)",),
}

_HEAD = '''\
def t(label, call):
    try:
        print(label, repr(call()))
    except Exception as error:
        print(label, type(error).__name__)


class Sub(str):
    pass


'''

_VALUES = "['Ab,c\\tb\\nd', b'Ab,c\\tb\\r\\nd', bytearray(b'Ab,cb'), Sub('Ab,c\\tb\\nd')]"

KINDS = ("dyn", "getattr", "typeattr", "typename", "subclass")


def _type_has(slot, name):
    return name in (NATIVE_STR_TYPE_MEMBERS if slot == 0 else NATIVE_BYTES_TYPE_MEMBERS)


def program(kind):
    lines = [_HEAD, "def run(v):"]
    for name in NAMES:
        for slot, table in ((0, _TEXT_SHAPES), (1, _BINARY_SHAPES), (2, _BINARY_SHAPES)):
            if kind == "subclass" and slot != 0:
                continue
            if kind == "typename" and not _type_has(slot, name):
                # bytes.casefold names no attribute; the compiler reports
                # that at compile time instead of building a CPython call.
                continue
            for shape in table.get(name, ("()",)):
                label = f"{('s', 'b', 'ba')[slot]} {name}{shape}"
                arguments = shape[1:-1]
                if kind == "dyn":
                    expr = f"v[{slot}].{name}{shape}"
                elif kind == "getattr":
                    expr = f"getattr(v[{slot}], {name!r}){shape}"
                elif kind == "typeattr":
                    expr = f"type(v[{slot}]).{name}(v[{slot}]{', ' + arguments if arguments else ''})"
                elif kind == "typename":
                    owner = ("str", "bytes", "bytearray")[slot]
                    expr = f"{owner}.{name}(v[{slot}]{', ' + arguments if arguments else ''})"
                else:
                    expr = f"v[3].{name}{shape}"
                lines.append(f"    t({label!r}, lambda: {expr})")
    lines += [
        "",
        "",
        "def descriptors(v):",
        # A method of one type rejects a receiver of another.
        "    t('bytes.upper(str)', lambda: bytes.upper(v[0]))",
        "    t('bytearray.upper(bytes)', lambda: bytearray.upper(v[1]))",
        "    t('str.upper(bytes)', lambda: str.upper(v[1]))",
        "    t('bound', lambda: getattr(v[1], 'split')(b','))",
        "    t('key', lambda: sorted(['b', 'A', 'c'], key=str.lower))",
        "",
        "",
        f"run({_VALUES})",
        f"descriptors({_VALUES})",
        "",
    ]
    return "\n".join(lines)


def _run_cpython(path):
    run = subprocess.run(
        [sys.executable, str(path)], capture_output=True, text=True,
        timeout=120, cwd=str(path.parent),
    )
    assert run.returncode == 0, run.stderr
    return run.stdout


def _run_pcc(source, tmp_path):
    binary = tmp_path / (source.stem + ".exe")
    build = subprocess.run(
        [
            sys.executable, "-m", "pcc",
            "--ir-scaffold=on", "--backend", "self",
            str(source), "-o", str(binary),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=1800,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        cwd=str(tmp_path),
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


def _write(tmp_path, kind):
    source = tmp_path / f"text_members_{kind}.py"
    source.write_text(program(kind), encoding="utf-8")
    return source


def _runtime_table(path, function):
    source = joined_source_path(REPO_ROOT / path).read_text(encoding="utf-8")
    body = source.split(f"def {function}():", 1)[1].split("\ndef ", 1)[0]
    (table,) = re.findall(r"cstr\('([^']*)'\)", body)
    return set(table.split())


def test_codegen_member_tables_match_the_runtime_namespaces():
    """``str.upper(s)`` compiles to the native type object only for members
    its namespace holds; the two tables must not drift apart."""
    # str.maketrans is a static method: it has no receiver to pass on.
    assert _runtime_table("pcc/runtime/py/py_class.py", "_str_type_member_names") == (
        NATIVE_STR_TYPE_MEMBERS | {"maketrans"}
    )
    # One table for both types and one for each, plus the allocator.
    shared = _runtime_table("pcc/runtime/py/py_class.py", "_bytes_type_member_names")
    only_bytes = _runtime_table("pcc/runtime/py/py_class.py", "_bytes_type_special_names")
    only_bytearray = _runtime_table("pcc/runtime/py/py_class.py", "_bytearray_type_member_names")
    assert shared | only_bytes == (
        NATIVE_BYTES_TYPE_MEMBERS | NATIVE_BYTES_SPECIAL_MEMBERS | {"__new__"}
    )
    assert shared | only_bytearray == (
        NATIVE_BYTEARRAY_TYPE_MEMBERS | NATIVE_BYTEARRAY_SPECIAL_MEMBERS | {"__new__"}
    )
    members = (REPO_ROOT / "pcc/runtime/py/py_bytes_members.py").read_text(encoding="utf-8")
    body = members.split("def py_bytes_member_name(operation: int):", 1)[1].split("\ndef ", 1)[0]
    # The runtime's member operations are bytearray's (bytes' and
    # take_bytes), then find and the special methods a bytes subclass
    # reaches through its MRO.
    assert set(re.findall(r'cstr\("(\w+)"\)', body)) == NATIVE_BYTEARRAY_TYPE_MEMBERS | {"find"}
    special = members.split("def _special_member_name(operation: int):", 1)[1].split("\ndef ", 1)[0]
    # ... and one table of the members numbered after them.
    later = set(re.findall(r"(\w+?)\\x00", body))
    assert set(re.findall(r'cstr\("(\w+)"\)', special)) | later == (
        NATIVE_BYTES_SPECIAL_MEMBERS | NATIVE_BYTEARRAY_SPECIAL_MEMBERS | NATIVE_BYTEARRAY_BOUND_MEMBERS
    )
    # An exact bytes's find keeps its separate bound-method operation.
    assert not NATIVE_BYTES_TYPE_MEMBERS & NATIVE_BYTES_UNBOUND_MEMBERS


def test_every_bytes_method_has_a_member():
    """CPython's text-processing methods of bytes, minus the classmethods."""
    expected = {
        name for name in dir(bytes)
        if not name.startswith("_") and name not in ("fromhex", "maketrans")
    }
    assert NATIVE_BYTES_TYPE_MEMBERS | NATIVE_BYTES_UNBOUND_MEMBERS == expected


@pytest.mark.parametrize("kind", KINDS)
def test_text_members_cpython_reference(tmp_path, kind):
    output = _run_cpython(_write(tmp_path, kind))
    assert "AttributeError" not in output or kind != "typename"
    assert "b upper() b'AB,C\\tB\\r\\nD'" in output or kind == "subclass"
    assert "bytearray.upper(bytes) TypeError" in output


@pytest.mark.pcc_gate(probe="self_backend")
@pytest.mark.parametrize("kind", KINDS)
def test_text_members_match_cpython(tmp_path, kind):
    source = _write(tmp_path, kind)
    assert _run_pcc(source, tmp_path) == _run_cpython(source)


# Arguments CPython rejects, called on a receiver whose static type the
# compiler knows (an annotated local) and on one it does not. The compiler's
# per-name routes trust their operands (text_method_contract.py); a call
# whose operands are not proven binds the member above. Each case prints the
# value, or the exception type and message.
_TEXT_ARGUMENT_CASES = (
    "startswith(65)", "startswith(b'A')", "startswith(('x', 1))", "endswith(65)",
    "endswith(b'b')", "join(1)", "join([1])", "join(['a', b'b'])",
    "ljust(9, 'ab')", "rjust(9, b'x')", "center(9, 5)", "ljust('9')", "zfill('3')",
    "center(9, '')", "partition('')", "rpartition('')", "split('')", "rsplit('')",
    "partition(5)", "split(5)", "rsplit(5)", "removeprefix(b'x')", "removesuffix(5)",
    "replace(5, 'x')", "replace('b', 5)", "replace('b', 'z', '1')",
    "find(5)", "rfind(5)", "count(5)", "index(5)", "rindex(5)", "index('q')",
    "rindex('q')", "find('b', 'x')", "count('b', 1.5)", "strip(5)", "lstrip(b'x')",
    "rstrip(5)", "expandtabs('4')", "splitlines('x')", "encode(5)", "encode('nope')",
    # Valid shapes keep their native results.
    "startswith(('x', 'A'))", "split(',', 1)", "partition(',')", "ljust(9, '*')",
    "find('b', 2)", "replace('b', 'z', 1)",
    # The split helpers check the separator themselves.
    "split(None, 1)", "rsplit(None, 1)", "rsplit(5, 1)", "split('', 1)", "rsplit('', 1)",
    # Operands only known at run time.
    "split(['', 0][0])", "rsplit([None, 0][0], 1)", "startswith([65, 0][0])",
    "ljust(9, ['ab', 0][0])", "join([1, 0][0])", "replace(['b', 0][0], [5, 0][0])",
    "translate(5)", "translate(None)", "translate([None] * 98)",
)
_BINARY_ARGUMENT_CASES = (
    "startswith(65)", "startswith('A')", "endswith('A')", "startswith((b'x', 'A'))",
    "endswith(65)", "ljust(9, 'x')", "ljust(9, b'xy')", "center(9, 'x')", "rjust(9, 5)",
    "ljust('9')", "zfill('3')", "join(1)", "join(['a'])", "join([1])",
    "split(b'')", "split(',')", "rsplit(b'')", "partition(b'')", "partition(',')",
    "rpartition(b'')", "replace('b', b'z')", "replace(b'b', 'z')", "removeprefix('A')",
    "removesuffix('b')", "find('b')", "count('b')", "index('b')", "rindex('b')",
    "rfind(1000)", "index(b'q')", "find(b'b', 'x')", "strip('A')", "lstrip(5)",
    "rstrip('b')", "decode(1)", "decode('nope')", "hex(1)", "expandtabs('4')",
    "splitlines('x')", "translate(b'x')", "translate(None, 'b')",
    "startswith((b'x', b'A'))", "split(b',', 1)", "partition(b',')", "ljust(9, b'*')",
    "find(98)", "replace(b'b', b'z', 1)", "translate(bytes(range(256)), b'b')",
    "split(None, 1)", "rsplit(None, 1)", "startswith(['A', 0][0])",
    "ljust(9, ['x', 0][0])", "split([b'', 0][0])",
)
_ARGUMENT_RECEIVERS = (
    ("str", "'Ab, cb'", _TEXT_ARGUMENT_CASES),
    ("bytes", "b'Ab, cb'", _BINARY_ARGUMENT_CASES),
    ("bytearray", "bytearray(b'Ab, cb')", _BINARY_ARGUMENT_CASES),
)


def argument_program(binding):
    """One function per receiver type; ``static`` annotates the receiver."""
    lines = []
    for owner, value, cases in _ARGUMENT_RECEIVERS:
        lines.append(f"def {owner}_arguments():")
        if binding == "static":
            lines.append(f"    v: {owner} = {value}")
        else:
            lines.append(f"    v = [{value}, 0][0]")
        for case in cases:
            label = f"{owner} {case}"
            lines += [
                "    try:",
                f"        print({label!r}, repr(v.{case}))",
                "    except Exception as error:",
                f"        print({label!r}, type(error).__name__, error)",
            ]
        lines += ["", ""]
    lines += [f"{owner}_arguments()" for owner, _value, _cases in _ARGUMENT_RECEIVERS]
    return "\n".join(lines) + "\n"


def _write_arguments(tmp_path, binding):
    source = tmp_path / f"text_arguments_{binding}.py"
    source.write_text(argument_program(binding), encoding="utf-8")
    return source


@pytest.mark.parametrize("binding", ("static", "dyn"))
def test_text_method_arguments_cpython_reference(tmp_path, binding):
    output = _run_cpython(_write_arguments(tmp_path, binding))
    assert "str startswith(65) TypeError startswith first arg must be str" in output
    assert "bytes partition(b'') ValueError empty separator" in output


@pytest.mark.pcc_gate(probe="self_backend")
@pytest.mark.parametrize("binding", ("static", "dyn"))
def test_text_method_arguments_match_cpython(tmp_path, binding):
    """Before the operand contracts these printed True for
    ``b.startswith('A')``, padded with a two-character fill, returned no
    ValueError for an empty separator and crashed on ``s.startswith(65)``."""
    source = _write_arguments(tmp_path, binding)
    assert _run_pcc(source, tmp_path) == _run_cpython(source)
