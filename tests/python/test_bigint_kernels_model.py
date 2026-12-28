"""The heap int kernels, run on real memory by CPython against its own ints.

Division was shift and subtract with several allocations per quotient bit,
int(str) ran one boxed multiply and one boxed add per digit, a limb product
took eight small multiplies, and every operator copied its operands first:
divmod of 2060 by 1123 bits took 766 us where CPython takes 2.9, and int()
of 620 digits 976 us against 3.2. Here the kernels run on ctypes memory,
which reaches the carry, borrow and estimate edges cheaply; the compiled
operators are checked in test_native_bigint_arithmetic.py.
"""

from __future__ import annotations

import ast
import ctypes
from pathlib import Path
import random
import types

import pytest

from pcc.runtime.py import py_abi_constants as abi

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime/py"
MODULES = (
    "py_int_core", "py_int", "py_int_mul", "py_int_addsub", "py_int_bitwise",
    "py_int_shift", "py_int_bigint_pow", "py_int_decimal", "py_int_parse",
    "py_int_bigint_convert",
)
WORD = (1 << 64) - 1


def _signed(value, bits=64):
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


class Memory:
    """malloc'd blocks, each checked at its edges when an access is made."""

    def __init__(self):
        self.blocks = {}
        self.stack = []
        self.globals = {}

    def define_global_i64(self, name, value):
        self.globals[name] = ctypes.c_int64(value)

    def global_addr(self, name):
        return ctypes.addressof(self.globals[name]) if name in self.globals else 0

    def malloc(self, size):
        buffer = ctypes.create_string_buffer(b"\xa5" * (size + 32), size + 32)
        address = ctypes.addressof(buffer) + 16
        self.blocks[address] = (buffer, size)
        return address

    def free(self, address):
        if address:
            buffer, size = self.blocks.pop(address)
            assert buffer.raw[:16] == b"\xa5" * 16, "write before the block"
            assert buffer.raw[size + 16:] == b"\xa5" * 16, "write past the block"

    def stack_alloc(self, size):
        address = self.malloc(size)
        self.stack.append(address)
        return address

    def finish(self):
        for address in self.stack:
            self.free(address)
        self.stack.clear()
        assert not self.blocks, "leaked blocks"

    def operations(self):
        def load(kind):
            return lambda p, offset: kind.from_address(p + offset).value

        def store(kind):
            def put(p, offset, value):
                kind.from_address(p + offset).value = value
            return put

        return {
            "malloc": self.malloc,
            "free": self.free,
            "stack_alloc": self.stack_alloc,
            "memcpy": lambda d, s, n: ctypes.memmove(d, s, n),
            "memmove": lambda d, s, n: ctypes.memmove(d, s, n),
            "memset": lambda d, v, n: ctypes.memset(d, v, n),
            "load_i8": load(ctypes.c_int8), "store_i8": store(ctypes.c_int8),
            "load_i32": load(ctypes.c_int32), "store_i32": store(ctypes.c_int32),
            "load_i64": load(ctypes.c_int64), "store_i64": store(ctypes.c_int64),
            "load_ptr": load(ctypes.c_int64), "store_ptr": store(ctypes.c_int64),
            "ptr_add": lambda p, offset: p + offset,
            "ptr_eq": lambda a, b: int(a == b),
            "ptr_is_null": lambda p: int(p == 0),
            "null": lambda: 0,
            "cstr": lambda text: text,
            "is_tagged_int": lambda o: bool(o & 1),
            "tag_int": lambda v: _signed(v << 1 | 1),
            "untag_int": lambda o: o >> 1,
            "define_global_i64": self.define_global_i64,
            "global_addr": self.global_addr,
            "global_load_ptr": lambda name: 0,
            "wrapping_mul_i64": lambda a, b: _signed(a * b),
            "logical_shift_left_i64": lambda a, n: _signed(a << n),
            "logical_shift_right_i64": lambda a, n: (a & WORD) >> n,
            "unsigned_div_i64": lambda a, b: _signed((a & WORD) // (b & WORD)),
            "unsigned_rem_i64": lambda a, b: _signed((a & WORD) % (b & WORD)),
            "unsigned_greater_i64": lambda a, b: (a & WORD) > (b & WORD),
        }


@pytest.fixture(scope="module")
def runtime():
    memory = Memory()
    space = types.SimpleNamespace(memory=memory)
    exported = {}

    def extern(name, *_):
        if name in ("py_raise_owned", "py_exc_new"):
            return lambda *a: None
        if name == "pcc_allocator_alloc_object":
            return memory.malloc
        return lambda *a: exported[name](*a)

    for module in MODULES:
        tree = ast.parse((RUNTIME / f"{module}.py").read_text())
        tree.body = [
            node for node in tree.body
            if not (isinstance(node, ast.ImportFrom) and node.module != "__future__")
        ]
        names = {
            "extern": extern,
            "c_abi_export": lambda name: lambda f: exported.setdefault(name, f),
            "c_ptr": int, "c_int64": int, "c_int32": int, "c_void": None, "c_double": float,
            **{key: getattr(abi, key) for key in dir(abi) if key.isupper()},
            **memory.operations(),
        }
        exec(compile(tree, module, "exec"), names)
        setattr(space, module, types.SimpleNamespace(**names))
    # Managed publication: the model keeps the raw block.
    exported["py_bigint_to_pyobject"] = lambda b: b
    space.call = types.SimpleNamespace(**exported)
    return space


def _put(runtime, value):
    limbs = []
    rest = abs(value)
    while rest:
        limbs.append(rest & 0xFFFFFFFF)
        rest >>= 32
    b = runtime.call.py_bigint_alloc(len(limbs))
    for index, limb in enumerate(limbs):
        ctypes.c_uint32.from_address(b + abi.PYINTOBJECT_DIGITS_OFFSET + index * 4).value = limb
    ctypes.c_int32.from_address(b + abi.PYINTOBJECT_SIGN_OFFSET).value = (value > 0) - (value < 0)
    return b


def _read(b):
    assert b, "no memory"
    count = ctypes.c_int32.from_address(b + abi.PYINTOBJECT_NDIGITS_OFFSET).value
    sign = ctypes.c_int32.from_address(b + abi.PYINTOBJECT_SIGN_OFFSET).value
    limbs = [ctypes.c_uint32.from_address(b + abi.PYINTOBJECT_DIGITS_OFFSET + i * 4).value for i in range(count)]
    assert not limbs or limbs[-1], "a leading zero limb"
    assert sign == 0 if not limbs else sign in (1, -1)
    return sign * sum(limb << (32 * i) for i, limb in enumerate(limbs))


def _take(runtime, b):
    value = _read(b)
    runtime.memory.free(b)
    return value


def _binary(runtime, name, x, y):
    a, b = _put(runtime, x), _put(runtime, y)
    result = _take(runtime, getattr(runtime.call, name)(a, b))
    assert (_read(a), _read(b)) == (x, y), "an operand changed"
    runtime.memory.free(a)
    runtime.memory.free(b)
    runtime.memory.finish()
    return result


def _edges(rng):
    """Magnitudes whose limbs are mostly 0, 1, 2**31 and 2**32 - 1."""
    limbs = [0, 1, 2, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFFE, 0xFFFFFFFF]
    size = rng.choice((0, 1, 1, 2, 2, 3, 3, 4, 5, 7, 9))
    value = 0
    for _ in range(size):
        value = value << 32 | (rng.choice(limbs) if rng.random() < 0.8 else rng.getrandbits(32))
    return -value if rng.random() < 0.4 else value


def _pairs(seed, count):
    rng = random.Random(seed)
    return [(_edges(rng), _edges(rng)) for _ in range(count)]


@pytest.mark.parametrize("name,operation", [
    ("py_bigint_add", lambda x, y: x + y),
    ("py_bigint_sub", lambda x, y: x - y),
    ("py_bigint_mul", lambda x, y: x * y),
    ("py_bigint_and", lambda x, y: x & y),
    ("py_bigint_or", lambda x, y: x | y),
    ("py_bigint_xor", lambda x, y: x ^ y),
])
def test_binary_kernels(runtime, name, operation):
    for x, y in _pairs(name, 1500):
        assert _binary(runtime, name, x, y) == operation(x, y), (x, y)


def test_length_and_set_bits(runtime):
    tagged = [value for bit in range(62) for value in (1 << bit, (1 << bit) - 1, -(1 << bit))]
    for x in tagged + [random.Random(8).getrandbits(61) >> shift for shift in range(60)]:
        o = _signed(x << 1 | 1)
        assert runtime.call.py_int_bit_length(o) == x.bit_length(), x
        assert runtime.call.py_int_bit_count(o) == x.bit_count(), x
    for x, y in _pairs("bits", 600):
        for value in (x, y):
            a = _put(runtime, value)
            assert runtime.call.py_int_bit_length(a) == value.bit_length(), value
            assert runtime.call.py_int_bit_count(a) == value.bit_count(), value
            runtime.memory.free(a)


def test_a_square_of_one_operand(runtime):
    for x, _ in _pairs("square", 600):
        a = _put(runtime, x)
        assert _take(runtime, runtime.call.py_bigint_mul(a, a)) == x * x
        runtime.memory.free(a)
        runtime.memory.finish()


@pytest.mark.parametrize("sizes", [
    (48, 48), (49, 49), (50, 48), (95, 48), (96, 48), (97, 49), (130, 48), (151, 50), (97, 97), (200, 101), (160, 47),
])
def test_karatsuba_sizes(runtime, sizes):
    rng = random.Random(str(sizes))
    na, nb = sizes
    full = lambda n: (1 << 32 * n) - 1
    holes = lambda n: (1 << 32 * n - 1) + 1
    cases = [
        (full(na), full(nb)), (holes(na), full(nb)), (holes(na), holes(nb)),
        (rng.getrandbits(32 * na - 1) | 1 << 32 * na - 1, rng.getrandbits(32 * nb - 1) | 1 << 32 * nb - 1),
        # Low halves below and above the high ones: both signs of the middle.
        (full(na) << 0 & ~full(na // 2) | 1 << 32 * na - 1, full(nb) & ~full(nb // 2) | 5),
        (full(na // 2) | 1 << 32 * na - 32, full(nb) & ~full(nb // 2)),
    ]
    for x, y in cases:
        assert _binary(runtime, "py_bigint_mul", x, y) == x * y
        assert _binary(runtime, "py_bigint_mul", -y, x) == -x * y
        a = _put(runtime, x)
        assert _take(runtime, runtime.call.py_bigint_mul(a, a)) == x * x
        runtime.memory.free(a)
        runtime.memory.finish()


def _divide(runtime, x, y, want_q=True, want_r=True):
    a, b = _put(runtime, x), _put(runtime, y)
    slots = runtime.memory.malloc(16)
    status = runtime.call.py_bigint_divmod(a, b, slots if want_q else 0, slots + 8 if want_r else 0)
    out = [status]
    for offset, wanted in ((0, want_q), (8, want_r)):
        if wanted and status == 0:
            out.append(_take(runtime, ctypes.c_int64.from_address(slots + offset).value))
    for block in (slots, a, b):
        runtime.memory.free(block)
    runtime.memory.finish()
    return tuple(out)


def test_floor_division(runtime):
    pairs = _pairs("divide", 4000)
    # x = q * y + r near the ends of r's range, where an estimate is off.
    rng = random.Random("near")
    for q, y in _pairs("products", 2000):
        if y:
            pairs.append((q * y + rng.choice((0, 1, -1, abs(y) - 1)), y))
    for x, y in pairs:
        if y == 0:
            assert _divide(runtime, x, y) == (-1,)
            continue
        q, r = divmod(x, y)
        assert _divide(runtime, x, y) == (0, q, r), (x, y)
    x, y = pairs[-1]
    assert _divide(runtime, x, y, want_r=False) == (0, x // y)
    assert _divide(runtime, x, y, want_q=False) == (0, x % y)



def test_true_division_scaled_quotient(runtime):
    # Exact float bits, including a carry out of the rounding bits, very large
    # scaled quotients, and subnormal/zero boundaries. The real conversion
    # function also checks that its optional overflow pointer was supplied.
    cases = [(2**100, 2**50), (2**50, 2**100),
             (2**53 - 1, 1), (2**53 + 1, 1), (2**54 - 1, 1),
             (2**100 + 7, 2**90 + 1), (2**200 + 1, 3),
             (2**1023, 1), (1, 2**1074), (1, 2**1075), (3, 2**1075),
             (0, 2**100)]
    for positive_a, positive_b in cases:
        for sign_a, sign_b in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            left, right = positive_a * sign_a, positive_b * sign_b
            a, b = _put(runtime, left), _put(runtime, right)
            actual = runtime.call.py_bigint_true_divide(a, b)
            assert actual.hex() == (left / right).hex(), (left, right)
            assert (_read(a), _read(b)) == (left, right), "an operand changed"
            runtime.memory.free(a)
            runtime.memory.free(b)
            runtime.memory.finish()

def test_an_estimate_that_is_one_too_large_is_added_back(runtime):
    # Knuth's add-back step, which random limbs reach once in 2**31 times.
    calls = []
    space = runtime.py_int.py_bigint_divmod.__globals__
    add_back = space["_limbs_add_back"]
    space["_limbs_add_back"] = lambda *a: calls.append(1) or add_back(*a)
    try:
        cases = [
            (0x7FFFFFFF_80000000_00000000_00000000, 0x80000000_00000000_00000001),
            (0x80000000_00000000_00000003_00000000, 0x80000000_00000000_00000001 | 1 << 62),
            (0x80000000_00000000_00000000, 0x80000000_00000001),
            (0xFFFFFFFF_FFFFFFFE_00000000_00000000, 0xFFFFFFFF_FFFFFFFF_00000001),
        ]
        for x, y in cases:
            assert _divide(runtime, x, y) == (0, *divmod(x, y))
    finally:
        space["_limbs_add_back"] = add_back
    assert calls


@pytest.mark.parametrize("bits", [0, 1, 31, 32, 33, 63, 64, 95, 300])
def test_shifts(runtime, bits):
    for x, _ in _pairs(f"shift{bits}", 300):
        a = _put(runtime, x)
        assert _take(runtime, runtime.call.py_bigint_shl(a, bits)) == x << bits
        assert _take(runtime, runtime.call.py_bigint_shr(a, bits)) == x >> bits, (x, bits)
        runtime.memory.free(a)
        runtime.memory.finish()


def test_powers(runtime):
    cases = [(b, e) for b in (0, 1, -1, 2, -2, 3, -7, 1 << 31, -(1 << 31), 1 << 32, 0xFFFFFFFF, 10**20)
             for e in (0, 1, 2, 3, 31, 32, 33, 64, 65)]
    for x, y in cases + [(2, 5000), (-2, 4097), (3, 2000)]:
        assert _binary(runtime, "py_bigint_pow", x, y) == x**y, (x, y)


def test_modular_powers(runtime):
    rng = random.Random("modular")
    for index in range(400):
        modulus = abs(_edges(rng)) + 2
        if index % 9 == 0:
            modulus = rng.getrandbits(32 * 50) | 1 << 1599
        base = abs(_edges(rng)) % modulus
        exponent = abs(_edges(rng)) + 1
        if index % 9 == 0:
            exponent = rng.getrandbits(40) + 1
        a, e, m = (_put(runtime, v) for v in (base, exponent, modulus))
        assert _take(runtime, runtime.call.py_bigint_pow_mod(a, e, m)) == pow(base, exponent, modulus), (
            base, exponent, modulus)
        for block in (a, e, m):
            runtime.memory.free(block)
        runtime.memory.finish()


def _text(runtime, block):
    value = ctypes.string_at(block).decode()
    runtime.memory.free(block)
    return value


def test_text(runtime):
    values = [x for x, _ in _pairs("text", 600) if x] + [10**k + d for k in range(1, 60) for d in (-1, 0, 1)]
    for x in values:
        b = _put(runtime, x)
        assert _text(runtime, runtime.call.py_bigint_to_cstr(b)) == str(x)
        for base, prefix, function in ((2, "b", bin), (8, "o", oct), (16, "x", hex)):
            assert _text(runtime, runtime.call.py_bigint_to_base_cstr(b, base, ord(prefix))) == function(x)
        runtime.memory.free(b)
        runtime.memory.finish()


def _spell(value, base):
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while value:
        out = digits[value % base] + out
        value //= base
    return out


@pytest.mark.parametrize("base", [2, 3, 4, 7, 8, 10, 16, 32, 35, 36])
def test_parsing(runtime, base):
    parse = runtime.py_int_parse._parse_bigint
    parse.__globals__["py_int_from_i64"] = lambda v: _put(runtime, v)
    # A tail that is not a digit, and a value of zeros only, are answered too.
    values = [abs(x) for x, _ in _pairs(f"parse{base}", 200) if x]
    values += [base**k + d for k in range(1, 70) for d in (-1, 0, 1) if base**k + d]
    for value in values:
        for text, expected in (
            ("-" + _spell(value, base), -value),
            ("-000" + _spell(value, base).upper() + " \n", -value),
            ("+" + _spell(value, base), value),
            ("+0000000000000000000000000000000000000000", 0),
        ):
            source = ctypes.create_string_buffer(text.encode())
            result = parse(ctypes.addressof(source), 1, base, int(text[0] == "-"))
            assert _take(runtime, result) == expected, (text, base)
            runtime.memory.finish()
    for text in ("+1" * 30 + "!", "+" + "1" * 40 + "_", "+" + "1" * 40 + " 1"):
        source = ctypes.create_string_buffer(text.encode())
        assert parse(ctypes.addressof(source), 1, base, 0) == 0
        runtime.memory.finish()
