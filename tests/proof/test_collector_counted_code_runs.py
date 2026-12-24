"""The IR that counts objects beside its translation: both run on the same random heaps and must agree on every word."""

from __future__ import annotations

import random
import re

from pcc.proof import collector_counted_code as translated
from pcc.proof import extract_compiled
from pcc.proof.collector_counted_memory import Address, Number, Parts
from pcc.proof.memory import At, Bits, Count, Done, Gone, Link, Mem, State, Tables
from pcc.proof.prelude import Nil, Tt

POOLED = 16
MASK = (1 << 64) - 1
EMPTY, POOLS, FIRST_TYPE = 0, 1, 2
TYPES = [(0, 1, 0), (0, 2, 0), (1, 2, 0), (2, 0, 0), (0, 0, 1), (1, 1, 1), (0, 17, 0)]  # Raw words, slots, slots of an element.
FIRST_OBJECT = FIRST_TYPE + len(TYPES)


def place(block, offset=0):
    return (block + 1 << 20) + offset


class Machine:
    """Runs the text of the generated functions on 64-bit words."""

    def __init__(self, functions, words):
        self.functions = {f"x_{name}": function for name, function in functions.items()}
        self.words = words
        self.symbols = {"@x_type_0": place(EMPTY), "@x_pools": place(POOLS), "null": 0}

    def call(self, name, *arguments):
        if name == "pcc_rt_object_free":
            block = (arguments[0] >> 20) - 1
            for address in [address for address in self.words if (address >> 20) - 1 == block]:
                del self.words[address]
            return None
        function = self.functions[name]
        values = {str(argument): value for argument, value in zip(function.args, arguments, strict=True)}
        blocks = {block.name: [item.text for item in block.instructions] for block in function.blocks}
        before, current = None, next(iter(blocks))
        while True:
            phis = [text for text in blocks[current] if " = phi " in text]
            values.update({text.split(" = ")[0]: self.value(values, re.search(rf"\[(\S+), %{before}\]", text)[1]) for text in phis})
            for text in blocks[current][len(phis):]:
                name, _, operation = text.rpartition(" = ") if text.startswith("%") else ("", "", text)
                word, *rest = operation.replace(",", "").split()
                if word == "br":
                    targets = [item[1:] for item in rest if item.startswith("%")]
                    if rest[0] == "i1":
                        targets = targets[1:] if self.value(values, rest[1]) else targets[2:]
                    before, current = current, targets[0]
                    break
                if word == "ret":
                    return None if rest == ["void"] else self.value(values, rest[1])
                values[name] = self.step(values, word, rest, operation)

    def value(self, values, name):
        return int(name) if name.isdigit() else self.symbols[name] if name in self.symbols else values[name]

    def step(self, values, word, rest, operation):
        if word in ("musttail", "call"):
            callee, given = re.search(r"@(\w+)\((.*)\)$", operation).groups()
            return self.call(callee, *(self.value(values, item.split()[-1]) for item in given.split(", ") if item))
        if word in ("inttoptr", "ptrtoint", "bitcast"):
            return self.value(values, rest[1])
        if word == "load":
            return self.words[self.value(values, rest[2])]
        if word == "store":
            address = self.value(values, rest[3])
            assert address in self.words, hex(address)
            self.words[address] = self.value(values, rest[1])
            return None
        if word == "getelementptr":
            return self.value(values, rest[2]) + self.value(values, rest[4]) * {"i8": 1, "i64": 8}[rest[0]] & MASK
        if word == "icmp":
            left, right = self.value(values, rest[2]), self.value(values, rest[3])
            return {"eq": left == right, "ne": left != right, "ult": left < right, "ule": left <= right}[rest[0]]
        left, right = self.value(values, rest[1]), self.value(values, rest[2])
        return {
            "add": left + right, "sub": left - right, "and": left & right, "or": left | right, "shl": left << right, "lshr": left >> right,
        }[word] & MASK


def as_word(cell):
    match cell:
        case Count(n):
            return n
        case Link(At(block, offset)):
            return place(block, offset)


def tables():
    cells = {}
    for kind, (raw, fixed, each) in enumerate([(0, 0, 0), *TYPES]):
        block = EMPTY if kind == 0 else FIRST_TYPE + kind - 1
        words = (2, 32 + 8 * (raw + fixed), 8 * each, 32 + 8 * raw, fixed, each)
        cells.update({(block, 8 * index): Count(word) for index, word in enumerate(words)})
    return cells


def an_object(cells, block, kind, elements, value):
    raw, fixed, each = TYPES[kind]
    cells.update({
        (block, 0): Count(1), (block, 12): State(Bits(False, True, False, False, False, False, False)),
        (block, 16): Link(At(FIRST_TYPE + kind, 0)), (block, 24): Count(elements),
    })
    for index in range(raw + fixed + each * elements):
        cells[block, 32 + 8 * index] = Count(4 * index) if index < raw else value()  # A raw word may look like a reference.


def a_heap(rng):
    """Cells of a random heap, and how many counts the program owns of each object."""
    cells, size = tables(), rng.randrange(2, 9)
    objects = range(FIRST_OBJECT, FIRST_OBJECT + size)
    for block in objects:
        an_object(cells, block, rng.randrange(len(TYPES)), rng.randrange(4), lambda: (
            Link(At(rng.choice(objects), 0)) if rng.random() < 0.6 else Count(rng.choice((1, 2, 3, 5, 4 * rng.randrange(9) + 1)))
        ))
    named = [cell.target.block for (block, offset), cell in cells.items() if block >= FIRST_OBJECT and offset >= 32 and isinstance(cell, Link)]
    owners = {block: int(block not in named or rng.random() < 0.6) for block in objects}
    for block in objects:
        cells[block, 0] = Count(owners[block] + named.count(block))
    following = objects[-1] + 1
    for words in range(POOLED + 1):
        first = Count(0)
        for _ in range(rng.randrange(3)):
            cells.update({
                (following, 0): Count(1), (following, 12): State(Bits(False, True, False, False, False, False, False)),
                (following, 16): Link(At(EMPTY, 0)), (following, 24): first,
                **{(following, 32 + 8 * index): Count(1) for index in range(words)},
            })
            first, following = Link(At(following, 0)), following + 1
        cells[POOLS, 16 * words], cells[POOLS, 16 * words + 8] = first, Count(rng.randrange(3))
    return cells, owners, following


WORLD = Tables(lambda p: p, lambda p: Nil(), lambda b: True, Nil(), False, lambda n: lambda p: False)
HOST = Parts(lambda m: m, lambda p: 1, lambda p: 0, lambda m: Done(m, 0), lambda m: Done(m, Tt()))


def check(machine, out, blocks):
    """Compare the words of both memories."""
    assert isinstance(out, Done), out
    memory = out.memory
    for block in range(blocks):
        for offset in range(0, 32 + 8 * 40, 8):
            cell = memory.heap(block)(offset)
            assert (None if isinstance(cell, Gone) else as_word(cell)) == machine.words.get(place(block, offset)), (block, offset, cell)
    return memory


def test_the_code_does_what_its_translation_does():
    functions = extract_compiled.generated()
    rng = random.Random("counted code")
    ended = reused = 0
    for _ in range(150):
        cells, owners, blocks = a_heap(rng)
        machine = Machine(functions, {place(*key): as_word(cell) for key, cell in cells.items() if not isinstance(cell, State)})
        memory = Mem(lambda b, cells=cells: lambda o: cells.get((b, o), Gone()), lambda _: Gone(), blocks)
        given = (WORLD, HOST)
        for block in rng.sample(list(owners), len(owners)):
            if owners[block] and rng.random() < 0.5:
                machine.call("x_retain", place(block))
                memory = check(machine, translated.retain(*given, memory, EMPTY, POOLS, Address(At(block, 0))), blocks)
                owners[block] += 1
            while owners[block]:
                owners[block] -= 1
                ended += machine.words[place(block)] == 1
                machine.call("x_release", place(block))
                memory = check(machine, translated.release(200, *given, memory, EMPTY, POOLS, Address(At(block, 0))), blocks)
            words = rng.randrange(POOLED + 1)
            if machine.words[place(POOLS, 16 * words)]:
                kind = FIRST_TYPE + rng.randrange(len(TYPES))
                found = machine.call(f"x_fixed_{words}", place(kind))
                out = translated.fixed(0, *given, memory, EMPTY, POOLS, words, Address(At(kind, 0)))
                assert as_word(Link(out.value.target)) == found
                memory, reused = check(machine, out, blocks), reused + 1
        for constant in (1, 2, 3, 7):
            machine.call("x_release", constant)
            memory = check(machine, translated.release(0, *given, memory, EMPTY, POOLS, Number(constant)), blocks)
    assert ended > 150 and reused > 150, (ended, reused)
