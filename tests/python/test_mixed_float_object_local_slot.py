"""A local written as both a float and an object gets the object slot.

The slot took the shape of the name's first binding and every later store was
*coerced* into it.  For a name bound to a ``float`` on one branch and to a
class instance on another, that emitted ``py_float_to_f64`` on the instance --
a silently wrong double -- and a later attribute read passed that double to
``py_instance_get_field``.  Nothing rejected it until the self backend's IR
verifier saw the operand type:

    self IR verifier [operand-type] in
    'user_pcc_frontends_c_codegen_c_codegen_CCodeGenerator__eval_const_expr':
    'call.cont.145681'/call expects void* for 'lhs.145688.3290', got double

``pcc/frontends/c/codegen/c_codegen.py::_eval_const_expr`` is that function: it writes
``lhs = float(...)`` on the floating branch and ``lhs = integer_promotion(...)``
(a ``ConstIntValue``) on the integer one, then reads ``lhs.width``.

``int`` already had this planner (a raw i64 and a PyInt cannot share a slot);
``float``/``bool`` did not.  The plan is function-level because the slot is
allocated in the entry block, before either branch is seen.
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest


_SOURCE = '''
class Boxed:
    def __init__(self, value: int) -> None:
        self.value = value


def evaluate(node_op: str, left, right):
    def numeric(value):
        if isinstance(value, Boxed):
            return value.value
        return value

    def divide(lhs, rhs):
        if rhs == 0.0:
            return 0.0
        return lhs / rhs

    use_float = isinstance(left, float) or isinstance(right, float)
    if use_float:
        lhs = float(numeric(left))
        rhs = float(numeric(right))
        if node_op == "/":
            return divide(lhs, rhs)
        return lhs + rhs
    lhs = Boxed(numeric(left))
    rhs = Boxed(numeric(right))
    return lhs.value + rhs.value


def main() -> None:
    print(evaluate("/", 3.0, 2.0))
    print(evaluate("+", 3.0, 2.0))
    print(evaluate("+", 3, 4))
    print(evaluate("/", 1.0, 0.0))


main()
'''


def test_mixed_float_object_local_runs_and_matches_cpython(tmp_path):
    """backend="self" so the self IR verifier runs over the emitted function."""
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "mixed_local.py"
    exe = tmp_path / "mixed_local.out"
    src.write_text(_SOURCE, encoding="utf-8")
    compile_python(str(src), str(exe), backend="self")
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=180, check=True
    )
    reference = subprocess.run(
        [sys.executable, str(src)], text=True, capture_output=True, timeout=180, check=True
    )
    assert run.stdout == reference.stdout
    assert run.stdout.splitlines() == ["1.5", "5.0", "7", "0.0"]


def test_the_mixed_local_never_unboxes_an_instance_as_a_float(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "mixed_local.py"
    out = tmp_path / "mixed_local.ll"
    src.write_text(_SOURCE, encoding="utf-8")
    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    body = re.search(
        r"(?ms)^define [^\n]*@user_mixed_local_evaluate\(.*?\n\}",
        out.read_text(encoding="utf-8"),
    )
    assert body is not None
    text = body.group(0)
    # The instance must reach the slot as a pointer, never through a float
    # unbox, and the slot itself is the object one.
    assert re.search(r"%lhs\.addr[^ ]* = alloca ptr", text), text[:1500]
    assert not re.search(
        r"@py_float_to_f64\(ptr %inst\.Boxed", text
    ), text[:2500]


_BOOL_MIXED = '''
class Holder:
    def __init__(self, flag: int) -> None:
        self.flag = flag


def probe(as_object: int) -> str:
    value = 1 > 0
    if as_object:
        value = Holder(1)
        return "holder:" + str(value.flag)
    return "bool:" + str(value)


def main() -> None:
    print(probe(1))
    print(probe(0))


main()
'''


def test_mixed_bool_object_local_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "bool_mixed.py"
    exe = tmp_path / "bool_mixed.out"
    src.write_text(_BOOL_MIXED, encoding="utf-8")
    compile_python(str(src), str(exe), backend="self")
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=180, check=True
    )
    assert run.stdout.splitlines() == ["holder:1", "bool:True"]


@pytest.mark.parametrize(
    "source,expected",
    [
        # float and object, reading the object's attribute after the join
        (
            '''
class Cell:
    def __init__(self, width: int) -> None:
        self.width = width


def probe(as_cell: int) -> str:
    item = 2.5
    if as_cell:
        item = Cell(64)
        return "cell:" + str(item.width)
    return "float:" + str(item + 0.5)


def main() -> None:
    print(probe(1))
    print(probe(0))


main()
''',
            ["cell:64", "float:3.0"],
        ),
    ],
)
def test_other_mixed_scalar_object_locals_match_cpython(tmp_path, source, expected):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "shape.py"
    exe = tmp_path / "shape.out"
    src.write_text(source, encoding="utf-8")
    compile_python(str(src), str(exe), backend="self")
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=180, check=True
    )
    reference = subprocess.run(
        [sys.executable, str(src)], text=True, capture_output=True, timeout=180, check=True
    )
    assert run.stdout == reference.stdout
    assert run.stdout.splitlines() == expected


from tests.python.test_slot_call_lexical_roots import _emit
from pcc.backend.self_backend_prepare import prepare_module_for_target
from pcc.backend.self_backend_precise_stackmaps import build_stack_map_plans
from pcc.backend.self_backend_x86_64_linux import _aggregate_returned_indirect

SOURCES = {
    'bool-then-list': 'def probe():\n    value = True\n    value = []\n    value.append(3)\n    return value\n',
    'loop-bool-then-list': 'def probe(count):\n    while count:\n        value = count > 0\n        if value:\n            count = 0\n    value = []\n    value.append(3)\n    return value\n',
    'method-bool-then-list': 'class Builder:\n    def probe(self):\n        value = True\n        value = []\n        value.append(3)\n        return value\n',
    'list-then-bool': 'def probe():\n    value = []\n    value = True\n    return value\n',
    'unpack-bool': 'def probe():\n    value = True\n    value = []\n    value, extra = (False, 5)\n    return [value, extra]\n',
    'boxed-bool-unpack': 'def probe():\n    other = []\n    other = False\n    value = True\n    value = []\n    value, extra = other, 5\n    return [value, extra]\n',
    'branch-false': 'def probe(take_branch):\n    value = False\n    if take_branch:\n        value = []\n        value.append(3)\n    return value\n',
    'zero-iteration': 'def probe(count):\n    value = False\n    while count:\n        value = []\n        value.append(3)\n        count = 0\n    return value\n',
    'owned-name-copy': 'def probe():\n    value = True\n    value = []\n    other = False\n    value = other\n    return value\n',
}

@pytest.mark.parametrize('source', SOURCES.values(), ids=SOURCES.keys())
def test_mixed_boolean_local_uses_object_storage(source):
    _codegen,text=_emit(source,'mixed_bool_storage')
    assert re.search(r'%value\.addr[^ ]* = alloca ptr',text)
    assert not re.search(r'call [^\n]*@py_obj_truthy\(ptr %list\.new',text)
    prepared=prepare_module_for_target(text,aggregate_returned_indirect=_aggregate_returned_indirect)
    plans=build_stack_map_plans(prepared.functions,prepared.globals_,target='x86_64-linux')
    assert len(plans)==len(prepared.functions)


_BOOL_REPLACEMENT = '''
import gc
released = []
class Canary:
    def __init__(self, name):
        self.name = name
    def __del__(self):
        released.append(self.name)
def fail():
    raise ValueError("rhs")
def replace():
    value = Canary("first")
    value = False
    gc.collect()
    assert released == ["first"]
    assert value is False
    value = []
    value.append(7)
    assert value == [7]
    other = []
    other = False
    value, extra = other, 5
    assert value is False and extra == 5
def preserve_on_error():
    value = Canary("second")
    try:
        value = fail()
    except ValueError:
        assert value.name == "second"
        assert released == ["first"]
    value = True
    gc.collect()
    assert value is True
def main():
    replace()
    preserve_on_error()
    gc.collect()
    assert released == ["first", "second"]
    print("BOOL_OBJECT_REPLACEMENT_OK")
main()
'''


def test_mixed_bool_object_replacement_releases_once_and_preserves_error_owner(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / 'bool_replacement.py'
    binary = tmp_path / 'bool_replacement'
    source.write_text(_BOOL_REPLACEMENT, encoding='utf-8')
    compile_python(str(source), str(binary), backend='self', ir_scaffold_mode='on')
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, 'BOOL_OBJECT_REPLACEMENT_OK\n', '')


_FLOAT_ALIASES = """
def observe(text):
    original = float(text)
    through = original
    alias = through
    saved = [original]
    same = id(alias) == id(original)
    again = float(text)
    alias = again
    print(same, through is original, saved[0] is through,
          original is not again, alias is again)

def arithmetic(text):
    number = float(text)
    return number * number

observe("-0.0")
observe("1.25")
print(arithmetic("3.5"))
"""


def test_float_identity_follows_aliases_without_boxing_numeric_only_locals(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "float_alias.py"
    source.write_text(_FLOAT_ALIASES)
    path = tmp_path / "float_alias.ll"
    compile_python(str(source), str(path), emit_llvm_only=True, ir_scaffold_mode="on")
    text = path.read_text()
    for name in ("original", "through", "alias", "again"):
        assert re.search(r"%" + name + r"\.addr[^ ]* = alloca ptr", text)
    assert not re.search(r"%number\.addr[^ ]* = alloca ptr", text)


@pytest.mark.integration
def test_float_local_aliases_match_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "float_alias.py"
    source.write_text(_FLOAT_ALIASES)
    binary = tmp_path / "float_alias"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    reference = subprocess.run([sys.executable, "-B", str(source)], text=True, capture_output=True,
                               timeout=30, check=True)
    run = subprocess.run([str(binary)], text=True, capture_output=True, timeout=30, check=True)
    assert (run.stdout, run.stderr) == (reference.stdout, "")
