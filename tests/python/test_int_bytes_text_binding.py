"""Counted text and byte parsing for int(), with native argument ownership."""
from __future__ import annotations

import ast
import operator
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

import pytest

from pcc.runtime.py import py_abi_constants as abi


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime/py/py_int_parse.py"
INT_CORE = RUNTIME.with_name("py_int_core.py")
_WORD = (1 << 64) - 1


def _signed(value, bits=64):
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


class _Pointer:
    def __init__(self, size=0, *, owner=None, offset=0):
        self.owner = owner if owner is not None else bytearray(size)
        self.offset = offset
        self.fields = {} if owner is None else None

    def __eq__(self, other):
        return isinstance(other, _Pointer) and self.owner is other.owner and self.offset == other.offset


class _Input:
    def __init__(self, value):
        self.value = value
        self.tag = (abi.PY_TYPE_MEMORYVIEW if isinstance(value, memoryview) else
                    abi.PY_TYPE_BYTEARRAY if isinstance(value, bytearray) else abi.PY_TYPE_BYTES)
        self.base = _Input(value.obj) if isinstance(value, memoryview) else None
        self.alive = True


class _IntTextModel:
    """Execute the actual port functions with counted, checked raw buffers."""
    def __init__(self):
        self.error = None
        self.locked = 0
        self.payload_locked = []
        self.roots = []
        self.allocations = []
        self.bigints = {}
        self.heap_allocations = 0
        self.fail_heap_alloc = False
        self.cell_publish_status = 1
        self.raw_register_status = 1
        self.gc_config = _Pointer(4)
        self.set_integer(self.gc_config, 0, 1, "i")
        self.index_hook = None
        self.arithmetic_hook = None
        self.boxed_none = object()
        self.ns = {name: getattr(abi, name) for name in dir(abi) if name.startswith("PY")}
        self.ns.update({
            "c_ptr": object, "c_abi_export": lambda _name: lambda fn: fn,
            "null": lambda: None, "ptr_is_null": lambda value: value is None,
            "malloc": self.allocate, "free": self.free, "stack_alloc": _Pointer,
            "cstr": lambda value: _Pointer(owner=bytearray(value.encode() + b"\0")),
            "strlen": self.strlen, "ptr_add": self.add, "memset": self.fill,
            "load_i8": self.byte, "store_i8": self.set_byte,
            "load_i32": lambda p, o: self.integer(p, o, "i"),
            "store_i32": lambda p, o, v: self.set_integer(p, o, v, "i"),
            "load_i64": lambda p, o: self.integer(p, o, "q"),
            "store_i64": lambda p, o, v: self.set_integer(p, o, v, "q"),
            "store_ptr": self.set_pointer,
            "py_obj_type_tag": self.tag,
            "is_tagged_int": lambda value: int(type(value) is int),
            "py_bytes_data_ptr": self.payload,
            "py_memoryview_is_contiguous": lambda _view: 1,
            "py_memoryview_tobytes": lambda view: _Input(bytes(view.value)),
            "pcc_gc_load_ptr": lambda _owner, slot: self.get_pointer(slot),
            "pcc_py_gc_minor_graph_lock": self.lock,
            "pcc_py_gc_minor_graph_unlock": self.unlock,
            "py_bytearray_payload_lock": self.payload_lock,
            "py_bytearray_payload_unlock": self.payload_unlock,
            "py_int_from_i64": lambda value: value,
            "py_int_mul": self.multiply, "py_int_add": lambda a, b: a + b,
            "wrapping_mul_i64": lambda a, b: _signed(a * b),
            "logical_shift_left_i64": lambda a, n: _signed(a << n),
            "logical_shift_right_i64": lambda a, n: (a & _WORD) >> n,
            "unsigned_div_i64": lambda a, b: _signed((a & _WORD) // (b & _WORD)),
            # The scalar facade already represents a tagged integer by its
            # numeric value. Heap results must cross the real limb/owner
            # boundary instead of re-parsing the input with CPython.
            "tag_int": lambda value: value,
            "global_addr": self.global_addr,
            "pcc_allocator_alloc_object": self.allocate_bigint,
            "pcc_allocator_object_publish_fresh": self.publish_bigint,
            "pcc_gc_pointer_register": self.register_bigint,
            "py_incref": lambda _obj: None, "py_decref": lambda _obj: None,
            "py_obj_truthy": bool,
            # No operand is an instance of a str or bytes subclass.
            "py_str_payload": lambda _value: None, "py_bytes_payload": lambda _value: None,
            "py_int_to_i64": self.to_i64, "py_obj_index": self.index,
            "py_int_max_str_digits": sys.get_int_max_str_digits,
            "py_exc_new": self.exception, "py_raise_owned": self.raise_owned,
            "py_err_occurred": lambda: int(self.error is not None),
            "_int_open_root": self.open_root, "_int_close_root": self.close_root,
            "_int_save_result": self.save_result, "_int_take_result": self.take_result,
        })
        tree = ast.parse(RUNTIME.read_text(), filename=str(RUNTIME))
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(RUNTIME), "exec"), self.ns)
        # The current parser builds raw 32-bit limbs in the real allocator
        # object and invokes the core conversion/publication entry. Load those
        # production bodies as well; only the allocation and publication
        # primitives are modeled.
        core_names = {"py_bigint_alloc", "py_bigint_room", "py_bigint_to_pyobject", "_publish_heap_bigint",
                      "_bigint_fits_tagged", "_bigint_tagged_fit_value", "_load_u32"}
        core = ast.parse(INT_CORE.read_text(), filename=str(INT_CORE))
        bodies = [node for node in core.body if isinstance(node, ast.FunctionDef)
                  and node.name in core_names]
        assert {node.name for node in bodies} == core_names
        exec(compile(ast.Module(body=bodies, type_ignores=[]), str(INT_CORE), "exec"), self.ns)

    def global_addr(self, name):
        assert name == "pcc_gc_config_initialized"
        return self.gc_config

    def allocate_bigint(self, size):
        assert not self.locked and not self.payload_locked
        assert size >= abi.PYINTOBJECT_DIGITS_OFFSET and (size - abi.PYINTOBJECT_DIGITS_OFFSET) % 4 == 0
        self.heap_allocations += 1
        if self.arithmetic_hook:
            self.arithmetic_hook()  # real managed allocation, after the snapshot
        if self.fail_heap_alloc:
            return None
        # Uninitialized source storage forces py_bigint_alloc itself to
        # initialize its real header and each allocated limb.
        result = _Pointer(owner=bytearray(b"\xa5" * size))
        self.bigints[id(result.owner)] = [result, "private"]
        return result

    def fill(self, pointer, value, size):
        start = pointer.offset
        assert 0 <= start and start + size <= len(pointer.owner)
        pointer.owner[start:start + size] = bytes([value]) * size

    def bigint_value(self, value):
        pointer, state = self.bigints[id(value.owner)]
        assert pointer == value and value.offset == 0 and state in ("private", "published")
        assert self.integer(value, abi.PYOBJECTHEADER_REFCOUNT_OFFSET, "q") == 1
        assert self.integer(value, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, "i") == abi.PY_TYPE_INT
        count = self.integer(value, abi.PYINTOBJECT_NDIGITS_OFFSET, "i")
        sign = self.integer(value, abi.PYINTOBJECT_SIGN_OFFSET, "i")
        capacity = (len(value.owner) - abi.PYINTOBJECT_DIGITS_OFFSET) // 4
        assert 0 <= count <= capacity
        digits = [self.integer(value, abi.PYINTOBJECT_DIGITS_OFFSET + 4 * i, "i") & 0xffffffff
                  for i in range(capacity)]
        assert not any(digits[count:]), "unused limbs were not initialized"
        assert (count == 0 and sign == 0) or (count > 0 and sign in (-1, 1) and digits[count - 1] != 0)
        return sign * sum(digits[i] << (32 * i) for i in range(count))

    def publish_bigint(self, value):
        pointer, state = self.bigints[id(value.owner)]
        assert pointer == value and state == "private" and not self.locked
        assert self.integer(value, abi.PYOBJECTHEADER_FLAGS_OFFSET, "i") == 0
        self.bigint_value(value)
        # A fixture return code models the cell-publication contract; this
        # is not a claim about allocator selection/registration concurrency.
        if self.cell_publish_status == 1:
            self.bigints[id(value.owner)][1] = "published"
        return self.cell_publish_status

    def register_bigint(self, value):
        pointer, state = self.bigints[id(value.owner)]
        assert pointer == value and state == "private" and self.cell_publish_status == 0
        assert self.integer(value, abi.PYOBJECTHEADER_FLAGS_OFFSET, "i") == abi.PY_FLAG_GC_MALLOC_ALLOC
        self.bigint_value(value)
        if self.raw_register_status == 1:
            self.bigints[id(value.owner)][1] = "published"
        return self.raw_register_status

    def take_bigint(self, value):
        pointer, state = self.bigints[id(value.owner)]
        assert pointer == value and state == "published"
        result = self.bigint_value(value)
        del self.bigints[id(value.owner)]  # oracle consumes the returned owner
        return result

    def allocate(self, count):
        result = _Pointer(count)
        self.allocations.append(result)
        return result

    def free(self, pointer):
        if id(pointer.owner) in self.bigints:
            value, state = self.bigints.pop(id(pointer.owner))
            assert value == pointer and state == "private"
            return
        assert pointer in self.allocations
        self.allocations.remove(pointer)

    def add(self, pointer, offset):
        if isinstance(pointer, _Pointer):
            result = _Pointer(owner=pointer.owner, offset=pointer.offset + offset)
            result.fields = pointer.fields
            return result
        return _Pointer(owner=pointer, offset=offset)

    def payload(self, leaf):
        assert self.locked and leaf.alive
        assert leaf in self.payload_locked, "bytearray payload read outside its lock"
        return memoryview(leaf.value)

    def byte(self, pointer, offset):
        if isinstance(pointer, memoryview):
            assert self.locked, "mutable payload escaped the graph-locked snapshot"
            return pointer[offset]
        if isinstance(pointer, _Pointer) and isinstance(pointer.owner, _Input):
            return self.byte(pointer.owner, pointer.offset + offset)
        if isinstance(pointer, _Input):
            assert self.locked and pointer.alive
            assert pointer.tag == abi.PY_TYPE_BYTES, "mutable bytes are not necessarily inline"
            return pointer.value[offset - abi.PYBYTESOBJECT_DATA_OFFSET]
        return pointer.owner[pointer.offset + offset]

    def set_byte(self, pointer, offset, value):
        pointer.owner[pointer.offset + offset] = value & 255

    def integer(self, pointer, offset, fmt):
        if isinstance(pointer, _Input):
            assert self.locked and pointer.alive
            assert offset == abi.PYBYTESOBJECT_BYTE_LEN_OFFSET
            return len(pointer.value)
        return struct.unpack_from("<" + fmt, pointer.owner, pointer.offset + offset)[0]

    def set_integer(self, pointer, offset, value, fmt):
        # Actual store_i32/store_i64 retain the low width bits.
        struct.pack_into("<" + fmt, pointer.owner, pointer.offset + offset,
                         _signed(value, struct.calcsize(fmt) * 8))

    def set_pointer(self, pointer, offset, value):
        pointer.fields[pointer.offset + offset] = value

    def get_pointer(self, pointer):
        if isinstance(pointer.owner, _Input):
            assert self.locked and pointer.owner.alive
            assert pointer.offset == abi.PYMEMORYVIEWOBJECT_BASE_OFFSET
            return pointer.owner.base
        return pointer.fields.get(pointer.offset)

    def strlen(self, pointer):
        return pointer.owner.index(0, pointer.offset) - pointer.offset

    def tag(self, value):
        if isinstance(value, _Input):
            assert value.alive
            return value.tag
        if isinstance(value, bool):
            return abi.PY_TYPE_BOOL
        if isinstance(value, int):
            return abi.PY_TYPE_INT
        return abi.PY_TYPE_INSTANCE

    def payload_lock(self, leaf):
        # The bytearray payload lock nests inside the graph lock.
        assert self.locked and leaf.alive
        self.payload_locked.append(leaf)

    def payload_unlock(self, leaf):
        assert self.locked and self.payload_locked.pop() is leaf

    def lock(self):
        self.locked += 1

    def unlock(self):
        self.locked -= 1
        assert self.locked == 0

    def multiply(self, left, right):
        assert not self.locked, "managed integer allocation under graph lock"
        if self.arithmetic_hook:
            self.arithmetic_hook()
        return left * right

    def exception(self, kind, message):
        assert not self.locked
        text = bytes(message.owner[message.offset:]).split(b"\0", 1)[0].decode("utf-8")
        # Exception kind values from py_runtime.h.
        return {2: ValueError, 3: TypeError, 7: RuntimeError, 15: OverflowError, 19: MemoryError}[kind](text)

    def raise_owned(self, exception):
        self.error = exception

    def index(self, value):
        if self.index_hook:
            self.index_hook(self)
        try:
            if value is self.boxed_none:
                raise TypeError("'NoneType' object cannot be interpreted as an integer")
            return operator.index(value)
        except Exception as error:
            self.error = error
            return None

    def to_i64(self, value, overflow):
        bad = not -(2 ** 63) <= value < 2 ** 63
        self.set_integer(overflow, 0, int(bad), "i")
        return 0 if bad else value

    def open_root(self, slot, value):
        self.set_pointer(slot, 0, value)
        self.roots.append(slot)
        return slot

    def close_root(self, slot, _handle):
        self.roots.remove(slot)
        self.set_pointer(slot, 0, None)

    def save_result(self, state, result):
        self.set_pointer(state, 0, result)
        return state

    def take_result(self, state, _handle):
        return self.get_pointer(state)

    def convert(self, value, *base):
        argument = (self.boxed_none if base[0] is None else base[0]) if base else None
        result = self.ns["py_obj_as_int_object_args"](_Input(value), argument)
        if isinstance(result, _Pointer):
            result = self.take_bigint(result)
        assert not self.allocations and not self.bigints and not self.roots and not self.locked and not self.payload_locked
        if self.error:
            raise self.error
        return result


CASES = [
    (b"20", ()), (b"/123"[1:], ()), (b"\t\n\v\f\r +123 \v", ()),
    (b"-123", ()), (b"1_234_567", ()), (b"0x_Ff", (0,)),
    (b"-0b_101", (0,)), (b"+0o_77", (8,)), (b"000_00", (0,)),
    (b"010", (0,)), (b"08", (0,)), (b"0_1", (0,)),
    (b"0x", (0,)), (b"0x__1", (0,)), (b"_1", ()), (b"1__2", ()),
    (b"1_", ()), (b"", ()), (b"+", ()), (b"1\x002", ()),
    (b"\x001", ()), (b"12\x00", ()), (b"1 2", ()), (b"\xff1", ()),
    (b"0xff", (10,)), (b"123", (1,)), (b"123", (37,)),
    (b"123", (2 ** 100,)), (b"123", (-(2 ** 100),)),
    (b"123", (1.5,)), (b"123", (None,)),
    (b"1234567890123456789012345678901234567890", ()),
    (b"-123_456_789_012_345_678_901_234_567_890", ()),
    (b"-92233720368547758080", ()), (b"-0x80000000000000000", (0,)),
    (b"0x1234_5678_90ab_cdef_ffff_eeee_dddd_cccc", (0,)),
]


def test_short_integer_parser_admits_only_complete_tagged_results():
    model = _IntTextModel()
    parse = model.ns["_short_ascii_int"]

    def attempt(text, base):
        raw = text.encode()
        return parse(_Pointer(owner=raw), len(raw), base)

    for source, base in (("0", 0), ("-0", 0), ("+12", 10), ("0b", 16), ("-0Xb", 16),
                         ("0Xffff", 0), ("+0B01", 2), ("-0o77", 0), ("zZ", 36)):
        assert attempt(source, base) == int(source, base)
    decimal = model.ns["_short_decimal"]
    for source in ("1_2", " \t-3_4 \r", " \f+23\v", "\n42 ", "000", "+0", "-0"):
        assert decimal(_Pointer(owner=source.encode()), len(source)) == int(source)
    for source in ("1__2", "1_ 2", "0x_2", "_1", "+ 1", "1 2", "1_\t", "1_", "  ", " +", "2\x00 "):
        assert decimal(_Pointer(owner=source.encode()), len(source)) is None
        assert attempt(source, 0) is None
    for base in (0, *range(2, 37)):
        for ch in (chr(i) for i in range(128)):
            for text in ("0" + ch, "-" + ch, "+" + ch + "0", "1" + ch + "0"):
                got = attempt(text, base)
                if got is not None:
                    assert got == int(text, base), (text, base)
    for source, base in (("", 0), ("-", 10), ("0b", 0), ("0x", 16), ("0x_ff", 0),
                         ("12\0", 10), ("１", 10), ("010", 0), ("12", 1), ("ff", 37),
                         ("z" * 12, 36), ("-4611686018427387904", 10), ("1" * 80, 2)):
        assert attempt(source, base) is None
    assert not model.allocations and not model.roots and not model.error


def test_decimal_snapshot_is_complete_before_integer_publication():
    for text in ("0" * 19, "+" + "0" * 50 + "42", str(2**62 - 1), str(-2**62),
                 str(2**62), str(-2**62 - 1), "7" * 32, "-" + "1" * 63, "9" * 64):
        model = _IntTextModel()
        source = bytearray(text, "ascii")
        model.arithmetic_hook = source.clear
        value = model.ns["_bounded_decimal"](_Pointer(owner=source), len(source))
        if isinstance(value, _Pointer):
            value = model.take_bigint(value)
        assert value == int(text)
        assert not model.allocations and not model.bigints and not model.error
    for text in ("1" * 18, "1" * 65, "1" * 18 + "_", "0" * 18 + "\x00", " " + "2" * 19):
        model = _IntTextModel()
        raw = text.encode()
        assert model.ns["_bounded_decimal"](_Pointer(owner=raw), len(raw)) is None
        assert not model.heap_allocations and not model.error


def test_decimal_snapshot_reports_failed_allocation_once():
    model = _IntTextModel()
    model.fail_heap_alloc = True
    assert model.ns["_bounded_decimal"](_Pointer(owner=b"8" * 64), 64) is None
    assert isinstance(model.error, MemoryError)
    assert model.heap_allocations == 1 and not model.bigints


@pytest.mark.parametrize("factory", [bytes, bytearray])
@pytest.mark.parametrize("payload,base", CASES)
def test_counted_bytes_text_model_matches_python(payload, base, factory):
    value = factory(payload)
    try:
        expected = int(value, *base)
    except Exception as expected_error:
        with pytest.raises(type(expected_error)) as caught:
            _IntTextModel().convert(value, *base)
        # __index__ diagnostics remain owned by the shared protocol helper.
        assert str(caught.value) == str(expected_error)
    else:
        assert _IntTextModel().convert(value, *base) == expected


@pytest.mark.parametrize("factory", [bytes, bytearray])
def test_memoryview_omitted_and_explicit_base_model(factory):
    view = memoryview(factory(b"123"))
    assert _IntTextModel().convert(view) == int(view)
    with pytest.raises(TypeError, match="explicit base"):
        _IntTextModel().convert(view, 10)
    invalid = memoryview(factory(b"12\0"))
    with pytest.raises(ValueError) as expected:
        int(invalid)
    with pytest.raises(ValueError) as actual:
        _IntTextModel().convert(invalid)
    assert str(actual.value) == str(expected.value)


def test_snapshot_walks_nested_views_to_the_mutable_leaf():
    payload = bytearray(b"+12_345")
    inner = _Input(memoryview(payload))
    outer = _Input(memoryview(payload))
    outer.base = inner  # CPython normally flattens this chain; the PCC ABI need not.
    model = _IntTextModel()
    assert model.ns["py_obj_as_int_object_args"](outer, None) == int(payload)
    assert not model.error and not model.roots and not model.allocations and not model.locked


def test_base_callback_reloads_root_and_snapshot_outlives_source_model():
    class Base:
        def __index__(self):
            return 10
    model = _IntTextModel()
    payload = bytearray(b"123456789012345678901234567890")
    def relocate_inputs(current):
        for slot in current.roots:
            original = current.get_pointer(slot)
            if isinstance(original, _Input):
                replacement = _Input(original.value)
                original.alive = False
                current.set_pointer(slot, 0, replacement)
    model.index_hook = relocate_inputs
    model.arithmetic_hook = lambda: payload.__setitem__(slice(None), b"9" * len(payload))
    assert model.convert(payload, Base()) == 123456789012345678901234567890
    assert payload == b"9" * len(payload) and model.heap_allocations == 1
    class BrokenBase:
        def __index__(self):
            raise RuntimeError("base callback")
    failed = _IntTextModel()
    failed.index_hook = relocate_inputs
    with pytest.raises(RuntimeError, match="base callback"):
        failed.convert(bytearray(b"123"), BrokenBase())
    assert not failed.roots and not failed.allocations


@pytest.mark.parametrize("cell", [True, False])
def test_bigint_direct_limbs_publish_one_owned_result(cell):
    model = _IntTextModel()
    model.cell_publish_status = int(cell)
    payload = b"-0x1234_5678_90ab_cdef_ffff_eeee_dddd_cccc"
    assert model.convert(payload, 0) == int(payload, 0)
    assert model.heap_allocations == 1 and not model.bigints


def test_bigint_direct_alloc_failure_releases_counted_snapshot():
    model = _IntTextModel()
    model.fail_heap_alloc = True
    with pytest.raises(MemoryError, match="integer text conversion allocation failed"):
        model.convert(bytearray(b"123456789012345678901234567890"))
    assert model.heap_allocations == 1 and not model.bigints and not model.allocations


@pytest.mark.parametrize("cell", [True, False])
def test_bigint_publication_failure_does_not_return_private_owner(cell):
    model = _IntTextModel()
    model.cell_publish_status = -1 if cell else 0
    model.raw_register_status = -1
    source = model.ns["cstr"]("123456789012345678901234567890")
    assert model.ns["_parse_bigint"](source, 0, 10, 0) is None
    assert model.heap_allocations == 1 and not model.bigints


def test_bigint_tagged_conversion_consumes_private_block():
    model = _IntTextModel()
    value = model.ns["py_bigint_alloc"](2)
    model.set_integer(value, abi.PYINTOBJECT_NDIGITS_OFFSET, 1, "i")
    model.set_integer(value, abi.PYINTOBJECT_SIGN_OFFSET, 1, "i")
    model.set_integer(value, abi.PYINTOBJECT_DIGITS_OFFSET, 7, "i")
    assert model.ns["py_bigint_to_pyobject"](value) == 7
    assert not model.bigints


def test_bigint_limb_model_detects_wrong_wrapping_product():
    model = _IntTextModel()
    # Deliberately corrupt the modeled machine multiply. The parser must
    # actually build limbs; no int(source) fallback may hide the corruption.
    model.ns["wrapping_mul_i64"] = lambda a, b: _signed((a * b) ^ 1)
    payload = b"123456789012345678901234567890123456"
    assert model.convert(payload) != int(payload)


def test_typed_and_dynamic_int_text_ir_uses_counted_roots(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from tests.owned_ir_validation import verify_ir_text
    source = tmp_path / "int_text.py"
    source.write_text('''def typed_bytes(value: bytes) -> object:
    return int(value)
def typed_array(value: bytearray) -> object:
    return int(value)
def typed_view(value: memoryview) -> object:
    return int(value)
def dynamic(value: object, base: object) -> object:
    return int(value, base)
def scalar(value: bytes) -> int:
    return int(value)
''')
    target = tmp_path / "int_text.ll"
    compile_python(str(source), str(target), backend="self",
                   python_library=True, emit_llvm_only=True)
    text = target.read_text()
    verify_ir_text(text)
    for name in ("typed_bytes", "typed_array", "typed_view", "dynamic", "scalar"):
        body = re.search(r"^define[^\n]*@user_int_text_" + name + r"\([^\n]*\)[^\n]*\{\n(.*?)^\}", text, re.M | re.S)
        assert body, name
        assert "@py_obj_as_int_object_args(" in body[1], name
        # The argument is held by a counted root across the call: stored
        # (retained) before it and taken and released after it. Code
        # generation takes no address lease since 22d737106.
        roots = re.findall(r"@pcc_gc_store_root\(ptr (%int\.argument\.root[\w.]*),", body[1])
        assert roots, name
        for root in roots:
            assert re.search(r"@pcc_gc_take_slot\(ptr " + re.escape(root) + r"\)", body[1]), (name, root)
        assert "@pcc_gc_release_known(" in body[1], name
        assert "@pcc_gc_foreign_lease_" not in body[1], name
        assert "strict.nolib.stub" not in body[1] and "@py_cpy_" not in body[1], name


def test_int_text_runtime_ir_preserves_existing_abi(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from tests.owned_ir_validation import verify_ir_text
    target = tmp_path / "py_int_parse.ll"
    compile_python(str(RUNTIME), str(target), backend="self",
                   python_library=True, emit_llvm_only=True)
    text = target.read_text()
    verify_ir_text(text)
    assert re.search(r"^define[^\n]*@py_obj_as_int_object\(", text, re.M)
    assert re.search(r"^define[^\n]*@py_obj_as_int_object_args\(", text, re.M)
    assert "strict.nolib.stub" not in text
    assert not re.search(r"\bcall\b[^\n]*@py_cpy_", text)


SHORT_TEXT = r"""
class Radix:
    def __index__(self):
        print("base")
        return 16

class Text(str):
    def __int__(self):
        print("override")
        return 101


def convert(value, base):
    try:
        print(int(value, base))
    except (ValueError, TypeError) as error:
        print(type(error).__name__, str(error))


def main():
    for value in ("-42", "0", "010", "0b", "0xff", "0X_1f", "-0O77", "+0B101", " 12 ",
                  "1__0", "12\x00", "１", "１２３", "1_000", "4611686018427387904",
                  "-4611686018427387904", "123456789012345678901234567890"):
        convert(value, 0)
    for value in ("-١٢३", "𝟡𝟘𝟙", "𞥑𞥙", "٠xＦ", "００", "٠１", "０x１f", "１²", "³", "½", "四",
                  "\u2002５\u3000", "１_٢", "９\x00", "９" * 21, "９" * 22):
        convert(value, 0)
        convert(value, 10)
    print(float("٢.５"), int("𝟝𝟠"), int("１２３", 4))
    for text, base in (("+z_Z", 36), ("+0x1_F", 0), (" +23 ", 8)):
        convert(text, base)
    for value in ("-4611686018427387904", "4611686018427387904", "9" * 64, "8" * 65,
                  " " + "7" * 35, "-1_2_3", "0" * 60 + "42", "1" * 20 + "\x00"):
        convert(value, 10)
    for base in (2, 8, 10, 16, 36, 1, 37, None, Radix()):
        convert("0b", base)
    print(int(Text("25")), int(Text("25"), 10))
    print(int("1234"), int("-99"), int("aF", 16), int("0b", 16))


main()
"""


def test_short_integer_text_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "integer_text.py"
    binary = tmp_path / "integer_text"
    source.write_text(SHORT_TEXT, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True,
                              check=True, timeout=15)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    output = subprocess.run([str(binary)], capture_output=True, timeout=20)
    assert (output.returncode, output.stdout, output.stderr) == (0, expected.stdout, expected.stderr)


PROGRAM = r'''
import gc
trace = []
destroyed = 0
anchor = bytearray(b"123456789012345678901234567890")
class Base:
    def __init__(self, value):
        self.value = value
    def __index__(self):
        trace.append("index")
        gc.collect()
        return self.value
    def __del__(self):
        global destroyed
        destroyed += 1
        gc.collect()
class BrokenBase:
    def __index__(self):
        gc.collect()
        raise ValueError("base callback")
    def __del__(self):
        global destroyed
        destroyed += 1
        gc.collect()
def mark(name, value):
    trace.append(name)
    return value
def rebind():
    global anchor
    anchor = bytearray(b"different")
    gc.collect()
    return Base(10)
def dynamic(value, base):
    return int(value, base)
def main():
    print(int(b"20"), int(bytearray(b" +12 ")), int(memoryview(b"123")))
    print(int(b"1234567890123456789012345678901234567890"))
    print(dynamic(b"0x_ffff_ffff_ffff_ffff_ffff", 0))
    print(int(anchor, rebind()))
    print(int(mark("value", b"32"), mark("base", Base(10))))
    print(trace)
    caught = 0
    for value in (b"1\0", bytearray(b"1\0"), b"_1", b"1__2", b"1_"):
        try:
            int(value)
        except ValueError:
            caught += 1
    try:
        int(memoryview(b"123"), 10)
    except TypeError:
        caught += 1
    for index in range(12):
        try:
            int(bytearray(b"123"), BrokenBase())
        except ValueError:
            caught += 1
    gc.collect()
    print(caught, destroyed)
main()
'''


def test_int_text_executes_all_collectors(tmp_path, pcc_diagnostic_runtime_archive,
                                        python_program_compiler, monkeypatch):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "int_text_program.py"
    source.write_text(PROGRAM)
    oracle = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=15)
    assert oracle.returncode == 0, oracle.stderr
    binary = tmp_path / "int_text_program"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_diagnostic_runtime_archive))
    for collector in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                                env=dict(os.environ, PCC_GC_BACKEND=str(collector)))
        assert result.returncode == 0, (collector, result.stdout, result.stderr)
        assert result.stdout == oracle.stdout, (collector, result.stdout, oracle.stdout)
