"""Builtin bases keep their own values alongside Python instance state.

Python Language Reference 8.8 and the Data Model on classes and the buffer
protocol. A class shadowing bytearray keeps its own behavior.
"""
from __future__ import annotations

import subprocess
import sys

import pytest


def _generate(source):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "container_bases.py", "container_bases"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    return str(codegen.generate(module))


def test_bytearray_base_keeps_the_builtin_in_the_class_layout():
    from pcc.runtime.py.py_abi_constants import PY_TYPE_BYTEARRAY

    text = _generate("class Derived(bytearray):\n    pass\n\n\nvalue = Derived()\n")
    assert f"@py_builtin_type_for_tag(i64 {PY_TYPE_BYTEARRAY})" in text
    assert "strict.nolib.stub" not in text


def test_user_class_named_like_a_container_and_dict_bases_still_lower():
    text = _generate("class bytearray:\n    pass\n\n\nclass Derived(bytearray):\n    pass\n\n\n"
                     "class Mapping(dict):\n    pass\n\n\nclass Items(list):\n    pass\n\n\n"
                     "values = Derived(), Mapping(), Items()\n")
    from pcc.runtime.py.py_abi_constants import PY_TYPE_BYTEARRAY

    assert f"@py_builtin_type_for_tag(i64 {PY_TYPE_BYTEARRAY})" not in text


def test_complex_base_keeps_the_builtin_unless_shadowed():
    from pcc.runtime.py.py_abi_constants import PY_TYPE_COMPLEX

    call = f"@py_builtin_type_for_tag(i64 {PY_TYPE_COMPLEX})"
    source = "class Scalar:\n    pass\nclass Derived(Scalar, complex):\n    pass\n"
    assert call in _generate(source)
    assert call not in _generate("class complex:\n    pass\n" + source)


def test_complex_allocator_keeps_its_class_argument():
    text = _generate(
        "class Sample(complex):\n"
        "    def __new__(cls, value):\n"
        "        return complex.__new__(cls, value)\n"
        "allocate = complex.__new__\n"
    )
    assert "complex.__new__.invoke" in text
    assert "__pcc_builtin_type_complex_dunder_new" not in text


@pytest.mark.parametrize("name", ["enumerate", "filter", "map", "reversed", "super", "zip"])
def test_other_missing_builtin_layouts_keep_an_explicit_diagnostic(name):
    from pcc.frontends.python.codegen.class_gen import ClassLoweringError

    with pytest.raises(ClassLoweringError, match="PCC-PY-BUILTIN-BASE-UNIMPLEMENTED") as error:
        _generate("class Child(" + name + "):\n    pass\n")
    assert repr(name) in str(error.value)


PROGRAM = """
import copy
import gc

class Data(bytearray):
    pass

class Hashed(Data):
    def __hash__(self):
        return 37

class Packet(Data):
    def __init__(self, values):
        print("empty", len(self))
        super().__init__(values)
        self.kind = "packet"

    def append(self, item):
        super().append(item + 1)


def check_views(item):
    current = memoryview(item)
    other = memoryview(current)
    print(current.obj is item, other.obj is item, current.readonly, current.tobytes())
    current[0] = 120
    current.release()
    gc.collect()
    try:
        item.append(4)
    except BufferError as error:
        print(type(error).__name__)
    other.release()
    item.append(4)
    print(bytes(item))


def main():
    item = Data(b"ab")
    before = item
    print(type(item) is Data, isinstance(item, bytearray), issubclass(Data, bytearray))
    print(str(item), repr(item), len(item), list(item), item[0], type(item[:]) is bytearray)
    item += b"d"
    item *= 2
    print(item is before, item)
    item[0] = 67
    del item[2]
    item[1:3] = b"ef"
    bytearray.append(item, 88)
    item.extend(b"y")
    print(bytes(item), item.hex(), item.pop(), item.upper(), type(item.copy()) is bytearray)
    print(type(Data.fromhex("41 42")) is Data, Data.fromhex("41 42"))
    try:
        hash(item)
    except TypeError as error:
        print(type(error).__name__, str(error))
    print(Data.__hash__ is None, hash(Hashed(b"abc")))
    check_views(item)
    item.note = ["tag"]
    independent = copy.copy(item)
    independent[0] = 42
    print(type(independent) is Data, independent.note is item.note, independent[0], item[0])
    child = Packet(b"az")
    child.append(47)
    print(child.kind, repr(child), child.find(b"z"), child == b"az0")
    check_views(child)
    dynamic = type("Runtime", (bytearray,), {})
    print(dynamic(b"xy"))
    try:
        type("Conflict", (bytearray, list), {})
    except TypeError as error:
        print(type(error).__name__, str(error))


def constructor_hooks():
    class Child(Data):
        pass

    original = b"hello"
    first = Child(original)
    second = Child(original)
    first[0] = 33
    print(first is second, bytes(first), bytes(second), original)
    print(bytes(Child(b"")), bytes(Child([1, 2])), bytes(Child("x", "ascii")))

    def changed(self, source):
        print("changed", len(self))
        bytearray.__init__(self, b"override")

    Data.__init__ = changed
    print(bytes(Child(original)))
    del Data.__init__
    print(bytes(Child(original)), bytes(Child(b"fresh")))

    def maker(cls, source):
        print("new", source)
        return original

    Child.__new__ = staticmethod(maker)
    print(Child(b"other") is original)


if __name__ == "__main__":
    main()
    constructor_hooks()
"""


def test_bytearray_subclasses_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "bytearray_base.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = source.with_suffix("")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, check=True, timeout=15)
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, timeout=30)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, expected.stderr)
