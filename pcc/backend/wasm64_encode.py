"""Binary encoding shared by the owned wasm64 emitter and linker.

The numbers follow the WebAssembly core specification, section 5 (binary
format, memory64 included), and the tool-conventions object format
("Linking.md") for relocations and symbol flags.
"""

from __future__ import annotations

from . import BackendUnavailable

MAGIC = b"\x00asm\x01\x00\x00\x00"

I32 = 0x7F
I64 = 0x7E
F32 = 0x7D
F64 = 0x7C
FUNCREF = 0x70
VOID_BLOCK = 0x40

SECTION_CUSTOM = 0
SECTION_TYPE = 1
SECTION_IMPORT = 2
SECTION_FUNCTION = 3
SECTION_TABLE = 4
SECTION_MEMORY = 5
SECTION_GLOBAL = 6
SECTION_EXPORT = 7
SECTION_START = 8
SECTION_ELEMENT = 9
SECTION_CODE = 10
SECTION_DATA = 11
SECTION_DATA_COUNT = 12
SECTION_TAG = 13

EXTERNAL_FUNCTION = 0
EXTERNAL_TABLE = 1
EXTERNAL_MEMORY = 2
EXTERNAL_GLOBAL = 3

# Limits flags of a 64-bit memory or table, without and with a maximum.
LIMITS_I64 = 0x04
LIMITS_I64_MAX = 0x05

R_FUNCTION_INDEX_LEB = 0
R_TYPE_INDEX_LEB = 6
R_GLOBAL_INDEX_LEB = 7
R_MEMORY_ADDR_LEB64 = 14
R_MEMORY_ADDR_SLEB64 = 15
R_MEMORY_ADDR_I64 = 16
R_TABLE_INDEX_SLEB64 = 18
R_TABLE_INDEX_I64 = 19
R_TABLE_NUMBER_LEB = 20

RELOCATIONS_WITH_ADDEND = (R_MEMORY_ADDR_LEB64, R_MEMORY_ADDR_SLEB64, R_MEMORY_ADDR_I64)

LINKING_VERSION = 2
LINKING_SEGMENT_INFO = 5
LINKING_INIT_FUNCS = 6
LINKING_SYMBOL_TABLE = 8

SYMBOL_FUNCTION = 0
SYMBOL_DATA = 1
SYMBOL_GLOBAL = 2
SYMBOL_SECTION = 3
SYMBOL_TABLE = 5

FLAG_WEAK = 0x01
FLAG_LOCAL = 0x02
FLAG_HIDDEN = 0x04
FLAG_UNDEFINED = 0x10
FLAG_EXPORTED = 0x20
FLAG_EXPLICIT_NAME = 0x40
FLAG_NO_STRIP = 0x80

STACK_POINTER = "__stack_pointer"
FUNCTION_TABLE = "__indirect_function_table"

OP_UNREACHABLE = 0x00
OP_BLOCK = 0x02
OP_LOOP = 0x03
OP_IF = 0x04
OP_ELSE = 0x05
OP_END = 0x0B
OP_BR = 0x0C
OP_BR_IF = 0x0D
OP_BR_TABLE = 0x0E
OP_THROW = 0x08
OP_TRY_TABLE = 0x1F
# The one exception tag of a program, whose value is the exception's address.
EXCEPTION_TAG = 0
# What a language does with an exception that nothing catches, given its address.
UNWIND_ENDED = "__pcc_unwind_ended"
EXCEPTION_SIGNATURE = ((I64,), ())
OP_RETURN = 0x0F
OP_CALL = 0x10
OP_CALL_INDIRECT = 0x11
OP_RETURN_CALL = 0x12
OP_RETURN_CALL_INDIRECT = 0x13
OP_DROP = 0x1A
OP_SELECT = 0x1B
OP_LOCAL_GET = 0x20
OP_LOCAL_SET = 0x21
OP_LOCAL_TEE = 0x22
OP_GLOBAL_GET = 0x23
OP_GLOBAL_SET = 0x24
OP_I32_CONST = 0x41
OP_I64_CONST = 0x42
OP_F32_CONST = 0x43
OP_F64_CONST = 0x44

I32_EQZ = 0x45
I64_EQZ = 0x50
I32_CLZ = 0x67
I32_CTZ = 0x68
I32_POPCNT = 0x69
I64_CLZ = 0x79
I64_CTZ = 0x7A
I64_POPCNT = 0x7B
I32_ROTL = 0x77
I32_ROTR = 0x78
I64_ROTL = 0x89
I64_ROTR = 0x8A
I32_WRAP_I64 = 0xA7
I64_EXTEND_I32_S = 0xAC
I64_EXTEND_I32_U = 0xAD
I32_EXTEND8_S = 0xC0
I32_EXTEND16_S = 0xC1
I64_EXTEND8_S = 0xC2
I64_EXTEND16_S = 0xC3
I64_EXTEND32_S = 0xC4

I32_BINARY = {
    "add": 0x6A, "sub": 0x6B, "mul": 0x6C, "sdiv": 0x6D, "udiv": 0x6E,
    "srem": 0x6F, "urem": 0x70, "and": 0x71, "or": 0x72, "xor": 0x73,
    "shl": 0x74, "ashr": 0x75, "lshr": 0x76,
}
I64_BINARY = {
    "add": 0x7C, "sub": 0x7D, "mul": 0x7E, "sdiv": 0x7F, "udiv": 0x80,
    "srem": 0x81, "urem": 0x82, "and": 0x83, "or": 0x84, "xor": 0x85,
    "shl": 0x86, "ashr": 0x87, "lshr": 0x88,
}
I32_COMPARE = {
    "eq": 0x46, "ne": 0x47, "slt": 0x48, "ult": 0x49, "sgt": 0x4A,
    "ugt": 0x4B, "sle": 0x4C, "ule": 0x4D, "sge": 0x4E, "uge": 0x4F,
}
I64_COMPARE = {
    "eq": 0x51, "ne": 0x52, "slt": 0x53, "ult": 0x54, "sgt": 0x55,
    "ugt": 0x56, "sle": 0x57, "ule": 0x58, "sge": 0x59, "uge": 0x5A,
}
F32_COMPARE = {"eq": 0x5B, "ne": 0x5C, "lt": 0x5D, "gt": 0x5E, "le": 0x5F, "ge": 0x60}
F64_COMPARE = {"eq": 0x61, "ne": 0x62, "lt": 0x63, "gt": 0x64, "le": 0x65, "ge": 0x66}
F32_UNARY = {
    "abs": 0x8B, "neg": 0x8C, "ceil": 0x8D, "floor": 0x8E, "trunc": 0x8F,
    "nearest": 0x90, "sqrt": 0x91,
}
F64_UNARY = {
    "abs": 0x99, "neg": 0x9A, "ceil": 0x9B, "floor": 0x9C, "trunc": 0x9D,
    "nearest": 0x9E, "sqrt": 0x9F,
}
F32_BINARY = {
    "fadd": 0x92, "fsub": 0x93, "fmul": 0x94, "fdiv": 0x95,
    "min": 0x96, "max": 0x97, "copysign": 0x98,
}
F64_BINARY = {
    "fadd": 0xA0, "fsub": 0xA1, "fmul": 0xA2, "fdiv": 0xA3,
    "min": 0xA4, "max": 0xA5, "copysign": 0xA6,
}


def uleb(value: int) -> bytes:
    if value < 0:
        raise BackendUnavailable("wasm unsigned LEB128 cannot encode " + str(value))
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def sleb(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if (value == 0 and not byte & 0x40) or (value == -1 and byte & 0x40):
            out.append(byte)
            return bytes(out)
        out.append(byte | 0x80)


def padded_uleb(value: int, width: int) -> bytes:
    """A fixed-width field that a relocation can overwrite in place."""
    out = bytearray()
    for index in range(width):
        byte = value & 0x7F
        value >>= 7
        out.append(byte | 0x80 if index + 1 < width else byte)
    if value:
        raise BackendUnavailable("wasm relocation field is too narrow")
    return bytes(out)


def padded_sleb(value: int, width: int) -> bytes:
    out = bytearray()
    for index in range(width):
        byte = value & 0x7F
        value >>= 7
        out.append(byte | 0x80 if index + 1 < width else byte)
    if value not in (0, -1):
        raise BackendUnavailable("wasm relocation field is too narrow")
    return bytes(out)


def signed_value(value: int, width: int) -> int:
    value &= (1 << width) - 1
    if value >> (width - 1):
        value -= 1 << width
    return value


def text(value: str) -> bytes:
    data = value.encode("utf-8")
    return uleb(len(data)) + data


def vector(items: list[bytes]) -> bytes:
    return uleb(len(items)) + b"".join(items)


def section(section_id: int, payload: bytes) -> bytes:
    return bytes([section_id]) + uleb(len(payload)) + payload


def custom_section(name: str, payload: bytes) -> bytes:
    return section(SECTION_CUSTOM, text(name) + payload)


def function_type(params: tuple[int, ...], results: tuple[int, ...]) -> bytes:
    return b"\x60" + uleb(len(params)) + bytes(params) + uleb(len(results)) + bytes(results)


def local_declarations(types: list[int]) -> bytes:
    """Run-length encode a function's locals in index order."""
    runs: list[bytes] = []
    index = 0
    while index < len(types):
        end = index + 1
        while end < len(types) and types[end] == types[index]:
            end += 1
        runs.append(uleb(end - index) + bytes([types[index]]))
        index = end
    return vector(runs)


class Reader:
    """A bounds-checked cursor over one wasm byte range."""

    def __init__(self, data: bytes, position: int = 0, end: int = -1) -> None:
        self.data = data
        self.position = position
        self.end = len(data) if end < 0 else end

    def done(self) -> bool:
        return self.position >= self.end

    def byte(self) -> int:
        if self.position >= self.end:
            raise BackendUnavailable("truncated wasm input")
        value = self.data[self.position]
        self.position += 1
        return value

    def take(self, size: int) -> bytes:
        if size < 0 or self.position + size > self.end:
            raise BackendUnavailable("truncated wasm input")
        value = self.data[self.position:self.position + size]
        self.position += size
        return value

    def uleb(self) -> int:
        value = 0
        shift = 0
        while True:
            byte = self.byte()
            value |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                return value
            if shift > 70:
                raise BackendUnavailable("oversized wasm LEB128 value")

    def sleb(self) -> int:
        value = 0
        shift = 0
        while True:
            byte = self.byte()
            value |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                if byte & 0x40:
                    value -= 1 << shift
                return value
            if shift > 70:
                raise BackendUnavailable("oversized wasm LEB128 value")

    def text(self) -> str:
        return self.take(self.uleb()).decode("utf-8")
