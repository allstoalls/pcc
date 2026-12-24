"""The kernel of large integers gives CPython's results, in the room it promises."""
import functools
import os
from pathlib import Path
import random
import struct
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.platform_output import PlatformOutput
from pcc.frontends.python import owned_runtime_build
from pcc.ir.compat import ir
from pcc.ir.optimization.driver import optimize_ir
from tests.functional.execution import link
from tests.java import object_execution
from tests.java.object_execution import DARWIN, HOST, LINUX, UNAVAILABLE

RUNTIME = Path(__file__).parents[2] / "pcc/runtime"
KERNEL, DRIVER = RUNTIME / "py/freestanding_natural.py", Path(__file__).with_name("natural_driver.c")
TARGETS = (DARWIN, LINUX, "aarch64-unknown-linux-gnu", "x86_64-pc-windows-msvc")
WORD, TOP = 1 << 64, 1 << 63
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def kernel_object(target, directory):
    text = Path(directory) / "natural.ll"
    owned_runtime_build._compile_runtime_module(KERNEL.stem, str(KERNEL), str(text), target, runtime_dir=str(RUNTIME))
    passes = owned_runtime_build.runtime_ir_passes(str(RUNTIME))
    return emit_owned_object(optimize_ir(text.read_text(encoding="utf-8"), passes), target)


def program(directory):
    """The kernel under the driver, as an executable of HOST."""
    module = ir.Module(name="natural_read")
    module.triple = object_execution.HOST
    signature = ir.FunctionType(ir.IntType(64), [ir.IntType(8).as_pointer(), ir.IntType(64)])
    read = ir.Function(module, signature, "natural_read")
    builder = ir.IRBuilder(read.append_basic_block("entry"))
    builder.ret(PlatformOutput(module, "natural", 1).read(builder, ir.Constant(ir.IntType(32), 0), *read.args))
    driver = object_execution.c_object(DRIVER.name, DRIVER, DRIVER.read_text(encoding="utf-8"))
    path = Path(directory) / "natural"
    path.write_bytes(link(module, objects=[driver, kernel_object(object_execution.HOST, directory)]))
    os.chmod(path, 0o755)
    return path


def words(number, count):
    return [number >> 64 * i & WORD - 1 for i in range(count)]


def number_of(digits):
    return sum(digit << 64 * i for i, digit in enumerate(digits))


class Cases:
    """Records for the driver, each with what it must answer."""

    def __init__(self, seed):
        self.random = random.Random(seed)
        self.records, self.expected = [], []

    def digit(self):
        """Mostly the digits where carries and corrections happen."""
        pick = self.random.randrange(8)
        if pick < 4:
            return self.random.choice((0, 1, 2, TOP - 1, TOP, TOP + 1, WORD - 2, WORD - 1, (1 << 32) - 1, 1 << 32))
        return self.random.getrandbits(64) if pick < 7 else self.random.getrandbits(self.random.randrange(1, 65))

    def number(self, count, *, exact=False):
        """`count` digits. The highest is not 0 if the count is to be exact."""
        digits = [self.digit() for _ in range(count)]
        if exact and digits and not digits[-1]:
            digits[-1] = self.random.choice((1, TOP, WORD - 1))
        return number_of(digits)

    def size(self, least=0):
        return self.random.randrange(least, self.random.choice((3, 6, 12, 40)) + least)

    def add(self, operation, a, n, b, m, returned, result, count, x=0, y=0, alias=0):
        self.records.append(struct.pack("<9Q", operation, n, m, x & WORD - 1, y, count, alias, 0, 0)
                            + struct.pack(f"<{n + m}Q", *words(a, n), *words(b, m)))
        self.expected.append((operation, (a, n, b, m, x, y, alias), returned, result, count))

    def check(self, path):
        got = subprocess.run([str(path), "0", "1", "0"], input=b"".join(self.records), capture_output=True, timeout=60)
        assert got.returncode == 0, got.stderr
        at = 0
        for operation, operands, returned, result, count in self.expected:
            answer, intact, *digits = struct.unpack_from(f"<{count + 2}q", got.stdout, at)
            digits = [digit & WORD - 1 for digit in digits]
            at += (count + 2) * 8
            where = (operation, [hex(operand) for operand in operands])
            assert intact, ("wrote outside of the result", where)
            assert (answer & WORD - 1) == (returned & WORD - 1), (where, answer, returned)
            if isinstance(result, bytes):
                assert struct.pack(f"<{count}Q", *digits).endswith(result), where
            elif result is not None:
                if operation == 17:
                    digits = digits[:answer]  # The rest of the room is not written.
                assert number_of(digits) == result, (where, hex(number_of(digits)), hex(result))
        assert at == len(got.stdout)


@functools.lru_cache(maxsize=None)
def built():
    import tempfile
    directory = tempfile.TemporaryDirectory(prefix="pcc_natural_")
    return directory, program(directory.name)


def arithmetic(cases, rounds):
    pick = cases.random
    for _ in range(rounds):
        m = cases.size()
        n = m + cases.size()
        a, b, x, y = cases.number(n), cases.number(m), cases.digit(), cases.digit()
        limit = 1 << 64 * n
        if pick.randrange(4) == 0:
            a = b  # Equal numbers of different counts.
        cases.add(0, a, n, 0, 0, (a.bit_length() + 63) // 64, None, 0)
        cases.add(1, a, n, 0, 0, a.bit_length(), None, 0)
        cases.add(2, a, n, b, m, (a > b) - (a < b), None, 0)
        cases.add(2, b, m, a, n, (b > a) - (b < a), None, 0)
        for alias in range(3):
            cases.add(3, a, n, b, m, (a + b) // limit, (a + b) % limit, n, alias=alias)
            cases.add(4, a, n, b, m, a < b, (a - b) % limit, n, alias=alias)
            if alias < 2:
                cases.add(5, a, n, 0, 0, (a * x + y) // limit, (a * x + y) % limit, n, x, y, alias)
        c = cases.number(n)
        cases.add(6, a, n, c, n, (c + a * x) // limit, (c + a * x) % limit, n, x)
        cases.add(7, a, n, c, n, -((c - a * x) // limit), (c - a * x) % limit, n, x)
        cases.add(8, a, n, b, m, 0, a * b, n + m)
        cases.add(8, b, m, a, n, 0, a * b, n + m)
        cases.add(9, a, n, 0, 0, 0, a * a, 2 * n)


def shifts_and_bits(cases, rounds):
    pick = cases.random
    for _ in range(rounds):
        n, m = cases.size(), cases.size()
        a, b = cases.number(n), cases.number(m)
        distance = pick.choice((0, 1, 63, 64, 65, 127, 128, pick.randrange(700)))
        for alias in range(2):
            cases.add(10, a, n, 0, 0, 0, a << distance, n + distance // 64 + 1, distance, alias=alias)
            count = max(n - distance // 64, 0)
            cases.add(11, a, n, 0, 0, a & (1 << distance) - 1 != 0, a >> distance if count == n or not alias else None,
                      count if not alias else n, distance, alias=alias)
        for operation, apply in enumerate((int.__and__, int.__or__, int.__xor__)):
            for signs in range(4):
                left, right = -a if signs & 1 else a, -b if signs & 2 else b
                value = apply(left, right)
                # A zero may carry the flag of a negative number: -0 is 0.
                if (left == 0 and signs & 1) or (right == 0 and signs & 2):
                    continue
                cases.add(16, a, n, b, m, value < 0, abs(value), max(n, m) + 1, signs, operation, pick.randrange(3))


def divisions(cases, rounds):
    pick = cases.random
    for _ in range(rounds):
        x = cases.digit() or 1
        n = cases.size()
        a = cases.number(n)
        cases.add(12, a, n, 0, 0, a % x, a // x, n, x, alias=pick.randrange(2))
        cases.add(13, a, n, 0, 0, a % x, None, 0, x)
        d = cases.digit() | TOP
        cases.add(19, 0, 0, 0, 0, (WORD * WORD - 1) // d - WORD, None, 0, d)
        m = cases.size(1)
        n = m + cases.size()
        b = cases.number(m, exact=True)
        a = cases.number(n)
        if pick.randrange(2):
            # Quotient digits near their largest value need the rare corrections.
            a = min(b * cases.number(n - m + 1) + pick.choice((0, 1, b - 1, -1)), (1 << 64 * n) - 1)
            a = max(a, 0)
        q, r = divmod(a, b)
        cases.add(14, a, n, b, m, 1, q | r << 64 * (n - m + 1), n + 1)
        cases.add(15, a, n, b, m, 1, a >> 64 * m << 64 * m | r, n, alias=1)
        cases.add(15, a, n, b, m, 1, r, m, alias=2)


def written(number, base):
    text = ""
    while number:
        number, digit = divmod(number, base)
        text = DIGITS[digit] + text
    return text or "0"


def texts(cases, rounds):
    pick = cases.random
    for _ in range(rounds):
        base = pick.choice((2, 8, 10, 10, 10, 16, 36, pick.randrange(2, 37)))
        step = next(step for step in range(64, 0, -1) if base ** step <= WORD - 1)
        n = pick.randrange(12)
        a = cases.number(n)
        text = written(a, base)
        room = n * (step + 1) + step
        cases.add(18, a, n, 0, 0, len(text), text.encode(), (room + 7) // 8, base)
        text = "0" * pick.randrange(3) + (text.upper() if pick.randrange(2) else text)
        if pick.randrange(6) == 0:
            wrong = pick.choice("/:@[`{ \x80\xff_" + DIGITS[base:])
            place = pick.randrange(len(text) + 1)
            text, a = text[:place] + wrong + text[place:], -1
        data = text.encode("latin-1")
        packed = data + bytes(-len(data) % 8)
        size, number = (-1, None) if a < 0 else ((a.bit_length() + 63) // 64, a)
        cases.add(17, int.from_bytes(packed, "little"), len(packed) // 8, 0, 0, size, number,
                  len(data) // step + 1, len(data), base)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("group", [arithmetic, shifts_and_bits, divisions, texts])
def test_the_results_are_those_of_python(group):
    cases = Cases(group.__name__)
    group(cases, 1500)
    cases.check(built()[1])


@pytest.mark.parametrize("target", TARGETS)
def test_every_target_compiles_the_kernel(target, tmp_path):
    assert kernel_object(target, tmp_path)
