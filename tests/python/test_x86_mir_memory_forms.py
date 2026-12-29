"""Addresses with a scale and a displacement, words changed in place and shared widened reads of the typed x86-64 route.

Random functions over a block of memory are compiled and run, and compared with
the same steps done in Python. The steps are drawn so that values are read
again after they were part of an address, places overlap, and calls stand between.
"""

from __future__ import annotations

import random
import re

import pytest

from pcc.backend import self_backend_x86_64_linux as x64

from test_x86_mir_selection import BOTH, WINDOWS, _body

TRIPLE = 'target triple = "x86_64-unknown-linux-gnu"\n'
WORD = 1 << 64
SIZE, MIDDLE = 2048, 1024
NATIVE = pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))


def signed(value, bits):
    value %= 1 << bits
    return value - (1 << bits) if value >> (bits - 1) else value


class Function:
    """Steps on 64-bit values, as IR and as Python."""

    def __init__(self, rng, name):
        self.rng, self.name = rng, name
        self.lines, self.steps, self.values, self.count = [], [], ["%a", "%b"], 0

    def fresh(self, text):
        self.count += 1
        name = f"%v{self.count}"
        self.lines.append(f"  {name} = {text}")
        return name

    def step(self, run):
        self.steps.append(run)

    def compute(self, op, left, right):
        """A binary operation on 64 bits, with a number or a value on its right."""
        name = self.fresh(f"{op} i64 {left}, {right}")
        does = {"add": int.__add__, "sub": int.__sub__, "mul": int.__mul__, "and": int.__and__, "or": int.__or__, "xor": int.__xor__,
                "shl": int.__lshift__}[op]
        self.step(lambda known, memory: known.__setitem__(name, does(known[left], known.get(right, right) if isinstance(right, str) else right) % WORD))
        return name

    def address(self, bits):
        """A place that starts inside the block, as a pointer value and a rule for its offset."""
        rng = self.rng
        index = self.compute("and", rng.choice(self.values), rng.choice((3, 7, 15)))
        scale, reach = rng.choice((1, 2, 4, 8)), 1
        for _ in range(rng.randrange(4)):
            if rng.random() < 0.5:
                index = self.compute(rng.choice(("add", "sub")), index, rng.choice((1, 3, 8, 24)))
            elif reach < 8:
                shift = rng.choice((1, 2, 3)) if reach == 1 else 1
                reach <<= shift
                index = self.compute("shl", index, shift) if rng.random() < 0.7 else self.compute("mul", index, 1 << shift)
        # Whatever the steps gave, the place is inside.
        if rng.random() < 0.3:
            self.values.append(index)
        element = {1: "i8", 2: "i16", 4: "i32", 8: "i64"}[scale]
        cut = self.compute("and", index, 31) if scale * reach > 8 or rng.random() < 0.3 else index
        base = "%p" if rng.random() < 0.8 else "@block"
        origin = MIDDLE if base == "%p" else 0
        if base == "@block" and cut == index:
            cut = self.compute("and", cut, 31)
        name = self.fresh(f"getelementptr {element}, ptr {base}, i64 {cut}")
        self.step(lambda known, memory: known.__setitem__(name, origin + scale * signed(known[cut], 64)))
        return name

    def load(self, pointer, bits):
        narrow = self.fresh(f"load i{bits}, ptr {pointer}, align 1")
        size = bits // 8

        def read(known, memory):
            assert 0 <= known[pointer] <= SIZE - size
            known[narrow] = int.from_bytes(memory[known[pointer]:known[pointer] + size], "little")

        self.step(read)
        if bits == 64:
            return narrow
        kind = self.rng.choice(("sext", "zext"))
        wide = self.fresh(f"{kind} i{bits} {narrow} to i64")
        self.step(lambda known, memory: known.__setitem__(wide, signed(known[narrow], bits) % WORD if kind == "sext" else known[narrow]))
        if self.rng.random() < 0.5:
            # The narrow value has another reader.
            number = self.rng.choice((1, 5, 100))
            less = self.fresh(f"icmp slt i{bits} {narrow}, {number}")
            bit = self.fresh(f"zext i1 {less} to i64")
            self.step(lambda known, memory: known.__setitem__(bit, int(signed(known[narrow], bits) < number)))
            self.values.append(bit)
        return wide

    def store(self, pointer, value, bits):
        size = bits // 8
        narrow = value
        if bits != 64:
            narrow = self.fresh(f"trunc i64 {value} to i{bits}")
            self.step(lambda known, memory: known.__setitem__(narrow, known[value] % (1 << bits)))
        self.lines.append(f"  store i{bits} {narrow}, ptr {pointer}, align 1")

        def write(known, memory):
            assert 0 <= known[pointer] <= SIZE - size
            memory[known[pointer]:known[pointer] + size] = known[narrow].to_bytes(size, "little")

        self.step(write)

    def update(self):
        """A word that is read, changed and written back, with something between at times."""
        rng = self.rng
        bits = rng.choice((8, 16, 32, 64))
        pointer = self.address(bits)
        source_place = pointer
        old = self.fresh(f"load i{bits}, ptr {pointer}, align 1")
        size = bits // 8
        self.step(lambda known, memory: known.__setitem__(old, int.from_bytes(memory[known[source_place]:known[source_place] + size], "little")))
        between = rng.random()
        if between < 0.2:
            self.store(self.address(64), rng.choice(self.values), 64)
        elif between < 0.3:
            self.lines.append("  call void @nothing()")
        elif between < 0.4:
            self.values.append(self.load(self.address(32), 32))
        op = rng.choice(("add", "sub", "and", "or", "xor"))
        if rng.random() < 0.5:
            number = rng.choice((1, 7, 100))
            other, value_of = str(number), lambda known: number
        else:
            source = rng.choice(self.values)
            other = self.fresh(f"trunc i64 {source} to i{bits}") if bits != 64 else source
            value_of = lambda known: known[source]
        swapped = op != "sub" and not other.isdigit() and rng.random() < 0.3
        new = self.fresh(f"{op} i{bits} {other if swapped else old}, {old if swapped else other}")
        does = {"add": int.__add__, "sub": int.__sub__, "and": int.__and__, "or": int.__or__, "xor": int.__xor__}[op]
        self.step(lambda known, memory: known.__setitem__(new, does(known[old], value_of(known)) % (1 << bits)))
        if rng.random() < 0.2:
            # Read at one place and written to another.
            pointer = self.address(bits)
        self.lines.append(f"  store i{bits} {new}, ptr {pointer}, align 1")

        def write(known, memory):
            memory[known[pointer]:known[pointer] + size] = known[new].to_bytes(size, "little")

        self.step(write)

    def flags(self):
        """A branch-free answer to whether some bits of a word are set, which has no other reader."""
        rng = self.rng
        bits = rng.choice((8, 16, 32, 64))
        size = bits // 8
        pointer = self.address(bits)
        loaded = self.fresh(f"load i{bits}, ptr {pointer}, align 1")
        self.step(lambda known, memory: known.__setitem__(loaded, int.from_bytes(memory[known[pointer]:known[pointer] + size], "little")))
        kind = rng.choice(("sext", "zext", "")) if bits != 64 else ""
        wide = self.fresh(f"{kind} i{bits} {loaded} to i64") if kind else loaded
        width = 64 if kind else bits
        mask = rng.choice((1, 2, 64, 128, 255, 256, 32768, 40000, 1 << 20, (1 << 31) - 1, 1 << 31, 1 << 40)) % (1 << width) or 1
        if rng.random() < 0.3:
            self.store(self.address(8), rng.choice(self.values), 8)
        cut = self.fresh(f"and i{width} {wide}, {mask}")
        ones = mask & (mask - 1) == 0 and rng.random() < 0.3
        predicate = rng.choice(("eq", "ne"))
        zero = self.fresh(f"icmp {predicate} i{width} {cut}, {mask if ones else 0}")
        answer = self.fresh(f"zext i1 {zero} to i64")

        def ask(known, memory):
            number = signed(known[loaded], bits) if kind == "sext" else known[loaded]
            same = number % (1 << width) & mask == (mask if ones else 0)
            known[answer] = int(same == (predicate == "eq"))

        self.step(ask)
        self.values.append(answer)

    def build(self, length):
        rng = self.rng
        for _ in range(length):
            kind = rng.random()
            if kind < 0.25:
                self.values.append(self.compute(rng.choice(("add", "sub", "mul", "xor")), rng.choice(self.values), rng.choice(
                    (*self.values, 1, 3, 24, 1000, 5000000000))))
            elif kind < 0.5:
                self.values.append(self.load(self.address(64), rng.choice((8, 16, 32, 32, 64))))
            elif kind < 0.6:
                self.flags()
            elif kind < 0.7:
                self.store(self.address(64), rng.choice(self.values), rng.choice((8, 16, 32, 64)))
            else:
                self.update()
        total = self.values[-1]
        for value in self.values[-6:-1]:
            total = self.compute("xor", self.compute("mul", total, 31), value)
        self.result = total
        body = "\n".join(self.lines)
        return f"define i64 @{self.name}(ptr %p, i64 %a, i64 %b) {{\nentry:\n{body}\n  ret i64 {total}\n}}\n"

    def run(self, memory, a, b):
        known = {"%a": a % WORD, "%b": b % WORD}
        for step in self.steps:
            step(known, memory)
        return known[self.result]


def _program(seed, functions=40):
    rng = random.Random(seed)
    memory = bytearray(rng.randrange(256) for _ in range(SIZE))
    initial = "".join(f"\\{byte:02X}" for byte in memory)
    text, checks = [], []
    for number in range(functions):
        function = Function(rng, f"f{number}")
        text.append(function.build(rng.randrange(3, 14)))
        for call in range(3):
            a, b = rng.randrange(-WORD // 2, WORD // 2), rng.choice((0, 1, -1, 77, 1 << 40))
            want = signed(function.run(memory, a, b), 64)
            name = f"{number}.{call}"
            checks.append(f"  %r{name} = call i64 @f{number}(ptr %middle, i64 {a}, i64 {b})\n  %same{name} = icmp eq i64 %r{name}, {want}\n"
                          f"  br i1 %same{name}, label %next{name}, label %bad\nnext{name}:\n")
    for place in range(0, SIZE, 8):
        want = int.from_bytes(memory[place:place + 8], "little", signed=True)
        checks.append(f"  %at{place} = getelementptr i8, ptr @block, i64 {place}\n  %w{place} = load i64, ptr %at{place}, align 1\n"
                      f"  %is{place} = icmp eq i64 %w{place}, {want}\n  br i1 %is{place}, label %ok{place}, label %bad\nok{place}:\n")
    return (TRIPLE + f'@block = global [{SIZE} x i8] c"{initial}", align 16\n' + "define void @nothing() noinline {\nentry:\n  ret void\n}\n"
            + "".join(text) + f"define i32 @main() {{\nentry:\n  %middle = getelementptr i8, ptr @block, i64 {MIDDLE}\n" + "".join(checks)
            + "  ret i32 0\nbad:\n  ret i32 1\n}\n")


@pytest.mark.parametrize("seed", range(8))
def test_random_memory_steps_emit_the_requested_forms(monkeypatch, seed):
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    program = _program(seed)
    assembly = x64.emit_x86_64_linux_asm(program)
    # The program has all of the forms that are tested.
    assert re.search(r"\[r\w+ \+ r\w+\*[248] [+-] \d+\]", assembly)
    assert re.search(r"\n  (add|sub|and|or|xor) (BYTE|WORD|DWORD|QWORD) PTR \[", assembly)
    assert re.search(r"\n  test (BYTE|WORD|DWORD) PTR \[", assembly)


@NATIVE
@pytest.mark.parametrize("seed", range(8))
def test_random_memory_steps_do_what_python_does(monkeypatch, tmp_path, seed):
    from tests.c.test_self_backend_x86_64_aggregate_stores import _run_owned_program

    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    _run_owned_program(_program(seed), tmp_path)


def test_a_global_takes_a_scaled_index_from_the_stack():
    # Two scratch registers would be needed for the usual sum.
    from pcc.backend import self_backend_x86_mir_emit as emit

    place = emit.Lowerer.indexed_address
    Place = emit.Location
    writer = object.__new__(emit.Lowerer)
    for scale in (1, 2, 4, 8):
        lines = []
        address = place(writer, Place("global", "@block", 8), Place("slot", 24, 8), scale, 16, lines)
        assert address == "[r11 + 16]"
        assert lines == x64._materialize_global_address("@block", "r11") + ["  add r11, QWORD PTR [rbp - 24]"] * scale
