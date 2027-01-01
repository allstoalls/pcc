"""The runtime's functions for a struct record of ints, run by CPython over real memory."""

from __future__ import annotations

import ast
import ctypes
from pathlib import Path

from pcc.runtime.py import py_abi_constants as abi

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_int_convert.py"
FUNCTIONS = ("_reversed_word", "_int_word_fits", "_store_word", "_nothing", "py_struct_pack_ints", "py_struct_unpack_ints", "_int_of_word")
WORD = 1 << 64
NOTHING = 16


def signed(value, bits=64):
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


class Runtime:
    """An object is the address of its memory, a small int the word 2n + 1."""

    def __init__(self):
        self.blocks = {}
        self.freed = []
        self.reads = 0
        names = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
        names.update({
            "null": lambda: 0, "ptr_is_null": lambda value: int(value == 0), "ptr_add": lambda base, offset: base + offset,
            "is_tagged_int": lambda value: value & 1, "untag_int": lambda value: value >> 1,
            "load_i8": self.load(ctypes.c_int8), "load_i32": self.load(ctypes.c_int32), "load_i64": self.load(ctypes.c_int64),
            "load_ptr": self.load(ctypes.c_int64), "store_i8": self.store(ctypes.c_int8), "store_i32": self.store(ctypes.c_int32),
            "store_i64": self.store(ctypes.c_int64), "store_ptr": self.store(ctypes.c_int64), "stack_alloc": self.block,
            "memset": self.memset, "logical_shift_right_i64": lambda value, by: signed((value % WORD) >> by),
            "logical_shift_left_i64": lambda value, by: signed(value << by), "global_load_ptr": lambda name: NOTHING,
            "py_incref": lambda value: None, "py_decref": self.freed.append, "py_bytes_new": lambda data, size: self.bytes(b"\xa5" * size),
            "py_tuple_new": lambda count: self.tuple([0] * count), "py_bigint_alloc": lambda count: self.big(0, count), "py_int_from_i64": self.int,
        })
        tree = ast.parse(SOURCE.read_text("utf-8"))
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS]
        assert [node.name for node in nodes] == list(FUNCTIONS)
        for node in nodes:
            node.decorator_list = []
        exec(compile(ast.Module(nodes, type_ignores=[]), str(SOURCE), "exec"), names)
        self.names = names

    def block(self, size):
        memory = ctypes.create_string_buffer(b"\xa5" * size, size + 1)
        address = ctypes.addressof(memory)
        assert address % 8 == 0
        self.blocks[address] = memory, size
        return address

    def place(self, base, offset, kind):
        address = base + offset
        assert any(start <= address and address + ctypes.sizeof(kind) <= start + size for start, (_, size) in self.blocks.items()), "outside"
        return kind.from_address(address)

    def load(self, kind):
        def read(base, offset):
            self.reads += 1
            return self.place(base, offset, kind).value
        return read

    def store(self, kind):
        def write(base, offset, value):
            # Only the negative of the least word is no word: it wraps.
            assert -(1 << 63) <= value <= 1 << 63
            self.place(base, offset, kind).value = value
        return write

    def memset(self, base, value, size):
        for index in range(size):
            self.place(base, index, ctypes.c_int8).value = value

    def object(self, tag, size):
        made = self.block(size)
        self.place(made, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, ctypes.c_int32).value = tag
        return made

    def bytes(self, data):
        made = self.object(abi.PY_TYPE_BYTES, abi.PYBYTESOBJECT_DATA_OFFSET + len(data))
        self.place(made, abi.PYBYTESOBJECT_BYTE_LEN_OFFSET, ctypes.c_int64).value = len(data)
        ctypes.memmove(made + abi.PYBYTESOBJECT_DATA_OFFSET, bytes(data), len(data))
        return made

    def tuple(self, words):
        made = self.object(abi.PY_TYPE_TUPLE, abi.PYTUPLEOBJECT_ITEMS_OFFSET + 8 * len(words))
        for index, word in enumerate(words):
            self.place(made, abi.PYTUPLEOBJECT_ITEMS_OFFSET + 8 * index, ctypes.c_int64).value = word
        return made

    def big(self, value, count):
        made = self.object(abi.PY_TYPE_INT, abi.PYINTOBJECT_DIGITS_OFFSET + 4 * count)
        self.place(made, abi.PYINTOBJECT_SIGN_OFFSET, ctypes.c_int32).value = (value > 0) - (value < 0)
        self.place(made, abi.PYINTOBJECT_NDIGITS_OFFSET, ctypes.c_int32).value = count
        for index in range(count):
            self.place(made, abi.PYINTOBJECT_DIGITS_OFFSET + 4 * index, ctypes.c_uint32).value = abs(value) >> (32 * index) & 0xFFFFFFFF
        return made

    def int(self, value):
        if -(1 << 62) <= value < 1 << 62:
            return 2 * value + 1
        return self.big(value, (abs(value).bit_length() + 31) // 32)

    def word(self, value):
        if type(value) is int:
            return self.int(value)
        return self.object({bool: abi.PY_TYPE_BOOL, float: abi.PY_TYPE_FLOAT, str: abi.PY_TYPE_STR}[type(value)], 24)

    def value(self, word):
        if word & 1:
            return word >> 1
        assert self.place(word, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, ctypes.c_int32).value == abi.PY_TYPE_INT
        count = self.place(word, abi.PYINTOBJECT_NDIGITS_OFFSET, ctypes.c_int32).value
        size = sum(self.place(word, abi.PYINTOBJECT_DIGITS_OFFSET + 4 * index, ctypes.c_uint32).value << (32 * index) for index in range(count))
        value = size * self.place(word, abi.PYINTOBJECT_SIGN_OFFSET, ctypes.c_int32).value
        assert self.int(value) & 1 == 0, "a small int that is not tagged"
        return value

    def pack(self, codes, size, values):
        """The bytes, or None."""
        made = self.names["py_struct_pack_ints"](self.bytes(codes), size, self.tuple([self.word(value) for value in values]))
        if made == NOTHING:
            assert len(self.freed) == 1
            self.freed.clear()
            return None
        assert not self.freed
        return ctypes.string_at(made + abi.PYBYTESOBJECT_DATA_OFFSET, size)

    def unpack(self, codes, count, raw, start):
        """The tuple, or None."""
        made = self.names["py_struct_unpack_ints"](self.bytes(codes), count, self.bytes(raw), start)
        if made == NOTHING:
            return None
        return tuple(self.value(self.place(made, abi.PYTUPLEOBJECT_ITEMS_OFFSET + 8 * index, ctypes.c_int64).value) for index in range(count))
