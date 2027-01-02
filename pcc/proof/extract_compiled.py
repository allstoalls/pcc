"""Write the code with which compiled programs count their objects as checked definitions.

``python -m pcc.proof.extract_compiled`` lets ``pcc/ir/objects.py`` generate its
functions for a program that uses them, reads their PCC IR and prints
``pcc/proof/collector_counted_code.py``. A test repeats this, so the generator
cannot change without its proofs being checked against the new code.

A register holds a ``Word``. The operations on registers and on memory are those
of ``pcc.proof.collector_counted_words``. The translation is trusted, as
``pcc.proof.extract`` is:

* a branch is a choice, and what both sides reach comes after it and gets the
  value of its phi node;
* a loop is a function with fuel of the values that its first block gets and of
  those from before it that it uses;
* a static table is a block, so the program's two are parameters;
* what ends the program is ``Unfinished``;
* ``x & 3 == 0`` is ``word_plain``, and ``a | b << 16 <= k`` with a ``k`` below
  ``1 << 16`` is ``low_and_none``, which says that ``a <= k`` and ``b`` is zero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import sys

from pcc.ir.compat import ir
from pcc.ir.managed import I64
from pcc.ir.objects import POOLED, CountedObjects

PREFIX = "x_"
#: The functions that are translated, callees first. ``fixed`` has one for each number of fixed words.
FUNCTIONS = ("retain", "discard", "end", "release", "obtain")
TABLES = {"@x_type_0": "empty", "@x_pools": "pools"}  # Static data and the parameter that is its block.
FATAL = "pcc_debug_fatal_py"


class Unsupported(Exception):
    pass


@dataclass(eq=False)
class Step:
    """One instruction. ``args`` are names of values, numbers or globals."""
    op: str
    name: str = ""
    args: list = field(default_factory=list)
    detail: str = ""
    blocks: list = field(default_factory=list)


@dataclass(eq=False)
class Block:
    name: str
    steps: list

    @property
    def phis(self):
        return [step for step in self.steps if step.op == "phi"]

    @property
    def targets(self):
        return self.steps[-1].blocks


FORMS = (  # The operation, the groups that are its operands, and the group that is its detail.
    (r"phi \w+ (.*)", "phi"),
    (r"(and|or|add|sub|shl|lshr) i64 (\S+), (\S+)", "binary"),
    (r"icmp (\w+) \w+ (\S+), (\S+)", "icmp"),
    (r"(inttoptr|ptrtoint|bitcast) \w+ (\S+) to \w+", "cast"),
    (r"getelementptr (i8|i64), ptr (\S+), i64 (\S+)", "address"),
    (r"load i64, ptr (\S+)", "load"),
    (r"store i64 (\S+), ptr (\S+)", "store"),
    (r"(?:musttail )?call \w+ \([^)]*\) @(\w+)\((.*)\)", "call"),
    (r"br i1 (\S+), label %(\S+), label %(\S+)", "choose"),
    (r"br label %(\S+)", "jump"),
    (r"ret void", "return"),
    (r"ret i64 (\S+)", "return"),
    (r"unreachable", "stop"),
)


def step(text):
    name, _, rest = text.rpartition(" = ") if re.match(r"%\S+ = ", text) else ("", "", text)
    for pattern, op in FORMS:
        found = re.fullmatch(pattern, rest)
        if not found:
            continue
        parts = list(found.groups())
        if op == "phi":
            pairs = re.findall(r"\[(\S+), %(\S+)\]", parts[0])
            return Step(op, name, [value for value, _ in pairs], "", [block for _, block in pairs])
        if op in ("binary", "icmp", "cast", "address"):
            return Step(op, name, parts[1:], parts[0])
        if op == "call":
            return Step(op, name, [item.split(" ")[-1] for item in parts[1].split(", ")] if parts[1] else [], parts[0])
        if op == "choose":
            return Step(op, name, parts[:1], "", parts[1:])
        if op == "jump":
            return Step(op, name, [], "", parts)
        return Step(op, name, parts)
    raise Unsupported(text)


def generated(kind=CountedObjects):
    """The functions as a program gets them from this class."""
    module = ir.Module("counted")
    objects = kind(module, PREFIX, {"allocation": b"no memory"})
    # Two values: a release of the one that was just retained writes no code (taken_back.py).
    program = ir.Function(module, ir.FunctionType(ir.VoidType(), [I64, I64]), "program")
    builder = ir.IRBuilder(program.append_basic_block("entry"))
    value, other = program.args
    objects.discard(builder, value)
    objects.retain(builder, value)
    objects.release(builder, other)
    for words in range(POOLED + 1):
        objects.fixed(builder, 1, 0, words)
    builder.ret_void()
    return {name: objects.helpers[name] for name in (*FUNCTIONS, *(f"fixed_{words}" for words in range(POOLED + 1)))}


class Code:
    """One function."""

    def __init__(self, name, function, calls):
        self.name, self.calls = name, calls
        self.blocks = {block.name: Block(block.name, [step(item.text) for item in block.instructions]) for block in function.blocks}
        self.arguments = [str(argument) for argument in function.args]
        self.result = "Unit" if isinstance(function.function_type.return_type, ir.VoidType) else "Word"
        self.words = {argument: f"a{index}" for index, argument in enumerate(self.arguments)}
        self.places = {}  # The text of a pointer that an instruction computes: a word and an offset.
        self.steps = {item.name: item for block in self.blocks.values() for item in block.steps if item.name}
        self.loops = self.find_loops()
        self.after = self.joins()
        self.lines, self.fuel = [], False

    # The graph ------------------------------------------------------------

    def joins(self):
        """For each block the first one that every path from it reaches, or None. A jump back ends a path."""
        names = set(self.blocks)
        ahead = {name: [item for item in block.targets if name not in self.loops.get(item, ())] for name, block in self.blocks.items()}
        after = {name: names if ahead[name] else {name} for name in self.blocks}
        changed = True
        while changed:
            changed = False
            for name in self.blocks:
                if ahead[name]:
                    new = set.intersection(*(set(after[item]) for item in ahead[name])) | {name}
                    if new != after[name]:
                        after[name], changed = new, True
        return {name: next((item for item in after[name] - {name} if after[item] == after[name] - {name}), None) for name in names}

    def find_loops(self):
        """The blocks of each loop, by its first block, which every path into it goes through."""
        found, order = {}, []

        def visit(name, path):
            for target in self.blocks[name].targets:
                if target in path:
                    found.setdefault(target, set()).add(name)
                elif target not in order:
                    order.append(target)
                    visit(target, (*path, target))
        entry = next(iter(self.blocks))
        visit(entry, (entry,))
        for first, body in found.items():
            work = list(body)
            body.add(first)
            while work:
                inner = work.pop()
                for name, block in self.blocks.items():
                    if inner != first and inner in block.targets and name not in body:
                        body.add(name)
                        work.append(name)
        return found

    # Values ---------------------------------------------------------------

    def word(self, value):
        if re.fullmatch(r"\d+", value):
            return f"Number(nonneg({value}))"
        if value in self.words:
            return self.words[value]
        raise Unsupported(f"{self.name}: the value {value}")

    def pointer(self, value):
        """A pointer as the text of a word and an offset."""
        if value in TABLES:
            return f"Address(At({TABLES[value]}, 0))", 0
        if value in self.places:
            return self.places[value]
        raise Unsupported(f"{self.name}: the address {value}")

    def bound(self, name):
        self.words[name] = "x" + name[2:]
        return self.words[name]

    # Blocks ---------------------------------------------------------------

    def block(self, name, stop, loop):
        """What runs from the block until ``stop``, whose phi value it gives. ``loop`` is the first block of the loop it is in."""
        block = self.blocks[name]
        return self.run([item for item in block.steps if item.op != "phi"], name, stop, loop)

    def values(self, origin, target):
        return [self.word(item.args[item.blocks.index(origin)]) for item in self.blocks[target].phis]

    def go(self, origin, target, stop, loop):
        values = self.values(origin, target)
        if target == stop:
            return f"Done(m, {self.one(values) or 'Tt()'})"
        if target == loop:
            return f"{self.loop_name(loop)}({', '.join(['fuel - 1', *GIVEN, *self.carried(loop), *values])})"
        if target in self.loops:
            return self.enter(target, values, stop, loop)
        if values:
            raise Unsupported(f"{self.name}: a jump to {target}")
        return self.block(target, stop, loop)

    def one(self, values):
        if len(values) > 1:
            raise Unsupported(f"{self.name}: {len(values)} values at once")
        return values[0] if values else ""

    def run(self, items, block, stop, loop):
        item, rest = items[0], items[1:]

        def then():
            return self.run(rest, block, stop, loop)

        def bind(text):
            name = self.bound(item.name) if item.name else "_"
            return f"bind({text}, lambda m: lambda {name}: {then()})"

        if item.op == "cast":
            source, = item.args
            if item.detail == "ptrtoint":
                self.words[item.name] = f"Address(At({TABLES[source]}, 0))" if source in TABLES else self.word(source)
            elif item.detail == "inttoptr":
                self.places[item.name] = self.word(source), 0
                self.words[item.name] = self.word(source)
            else:
                self.places[item.name] = self.pointer(source)
            return then()
        if item.op == "address":
            base, index = item.args
            word, offset = self.pointer(base)
            if index.isdigit():
                offset += int(index) * (1 if item.detail == "i8" else 8)
                table = re.fullmatch(r"Address\(At\((\w+), 0\)\)", word)
                self.places[item.name] = (f"Address(At({table[1]}, {offset}))", 0) if table else (word, offset)
                return then()
            if item.detail != "i64" or offset:
                raise Unsupported(f"{self.name}: an index in {base}")
            made = "x" + item.name[2:]
            self.places[item.name] = made, 0
            return (f"bind(times_number(m, {self.word(index)}, 8), lambda m: lambda i{made[1:]}: "
                    f"bind(plus(m, {word}, i{made[1:]}), lambda m: lambda {made}: {then()}))")
        if item.op == "load":
            word, offset = self.pointer(item.args[0])
            return bind(f"load_at(m, {word}, {offset})")
        if item.op == "store":
            word, offset = self.pointer(item.args[1])
            return bind(f"store_at(m, {word}, {offset}, {self.word(item.args[0])})")
        if item.op == "binary":
            return self.binary(item, rest, bind, then)
        if item.op == "icmp":
            return self.compare(item, bind, then)
        if item.op == "call":
            return self.call(item, bind)
        if item.op == "return":
            return f"Done(m, {self.word(item.args[0]) if item.args else 'Tt()'})"
        if item.op == "stop":
            return "Unfinished()"
        if item.op == "jump":
            return self.go(block, item.blocks[0], stop, loop)
        if item.op == "choose":
            return self.choose(item, block, stop, loop)
        raise Unsupported(f"{self.name}: {item}")

    def binary(self, item, rest, bind, then):
        left, right = item.args
        if item.detail in ("add", "sub"):
            return bind(f"{'plus' if item.detail == 'add' else 'minus'}(m, {self.word(left)}, {self.word(right)})")
        if item.detail == "shl" and right.isdigit():
            if any(other.op == "binary" and other.detail == "or" and item.name in other.args for other in rest):
                return then()  # The comparison below reads it.
            return bind(f"times_number(m, {self.word(left)}, {1 << int(right)})")
        if item.detail == "lshr" and right == "2":
            return bind(f"quarter(m, {self.word(left)})")
        if item.detail in ("and", "or") and any(other.op == "icmp" and other.args[0] == item.name for other in rest):
            return then()
        raise Unsupported(f"{self.name}: {item}")

    def compare(self, item, bind, then):
        left, right = item.args
        source = self.steps.get(left)
        if source is not None and source.op == "binary" and source.detail == "and":
            if (source.args[1], right, item.detail) != ("3", "0", "eq"):
                raise Unsupported(f"{self.name}: {item}")
            self.words[item.name] = f"word_plain({self.word(source.args[0])})"
            return then()
        if source is not None and source.op == "binary" and source.detail == "or":
            shifted = self.steps.get(source.args[1])
            if item.detail != "ule" or shifted is None or (shifted.detail, shifted.args[1]) != ("shl", "16") or int(right) >= 1 << 16:
                raise Unsupported(f"{self.name}: {item}")
            return bind(f"low_and_none(m, {self.word(source.args[0])}, {self.word(shifted.args[0])}, {right})")
        if item.detail in ("eq", "ne") and right in ("0", "1", "null"):
            made = "x" + item.name[2:]
            self.words[item.name] = made if item.detail == "eq" else f"(not {made})"
            return f"bind(is_number(m, {self.word(left)}, {0 if right == 'null' else right}), lambda m: lambda {made}: {then()})"
        if item.detail == "ult":
            return bind(f"below(m, {self.word(left)}, {self.word(right)})")
        raise Unsupported(f"{self.name}: {item}")

    def call(self, item, bind):
        name = item.detail.removeprefix(PREFIX)
        if name == FATAL:
            return "Unfinished()"
        if name == "pcc_rt_object_free":
            return bind(f"frees_word({self.word(item.args[0])}, lambda p: pcc_rt_object_free(w, h, m, p))")
        if name == "pcc_rt_object_alloc":
            self.fuel = True
            return bind(f"makes_word({self.word(item.args[0])}, {self.word(item.args[1])}, "
                        "lambda p: lambda n: pcc_rt_object_alloc(fuel, w, h, m, p, n))")
        if name in self.calls:
            fuel = ["fuel"] if self.calls[name] else []
            self.fuel = self.fuel or bool(fuel)
            return bind(f"{name}({', '.join([*fuel, *GIVEN, *map(self.word, item.args)])})")
        raise Unsupported(f"{self.name}: a call of {item.detail}")

    def choose(self, item, block, stop, loop):
        test, join = self.word(item.args[0]), self.after[block]
        if block == loop and self.exits(loop):  # The test at the head of a loop, one side of which leaves it.
            sides = [self.go(block, target, None, loop) if target in self.loops[loop] else self.left(target, loop) for target in item.blocks]
            return f"({sides[0]} if {test} else {sides[1]})"
        if join is None or join == stop or join == loop:
            sides = [self.go(block, target, stop, loop) for target in item.blocks]
            return f"({sides[0]} if {test} else {sides[1]})"
        sides = [self.go(block, target, join, loop) for target in item.blocks]
        names = [self.bound(phi.name) for phi in self.blocks[join].phis]
        return (f"bind(({sides[0]} if {test} else {sides[1]}), lambda m: lambda {self.one(names) or '_'}: "
                f"{self.block(join, stop, loop)})")

    # Loops ----------------------------------------------------------------

    def loop_name(self, first):
        return f"{self.name}_{first}"

    def carried(self, first):
        """The registers from before a loop that it uses."""
        body = [self.blocks[name] for name in self.blocks if name in self.loops[first]]
        made = {item.name for block in body for item in block.steps}
        used = dict.fromkeys(
            value for block in body for item in block.steps for index, value in enumerate(item.args)
            if value.startswith("%") and (item.op != "phi" or item.blocks[index] in self.loops[first]))
        texts = [self.words[value] for value in used if value not in made and value in self.words]
        return [text for text in dict.fromkeys(texts) if re.fullmatch(r"[ax]\d+", text)]

    def exits(self, first):
        """Where a loop goes on when its first block leaves it, or None if the function ends inside."""
        inside = self.loops[first]
        outside = [target for target in self.blocks[first].targets if target not in inside]
        return outside[0] if outside else None

    def left(self, target, first):
        """The loop ends: its result is the register that the code after it uses."""
        return f"Done(m, {self.words[self.kept(first)]})"

    def kept(self, first):
        later = [item for name, block in self.blocks.items() if name not in self.loops[first] for item in block.steps]
        used = [phi.name for phi in self.blocks[first].phis if any(phi.name in item.args for item in later)]
        again = [phi.name for phi in self.blocks[first].phis if any(
            phi.name in item.args for name, block in self.blocks.items() if name in self.loops_around(first) for item in block.steps)]
        names = list(dict.fromkeys(used + again))
        if len(names) != 1:
            raise Unsupported(f"{self.name}: a loop that leaves {names}")
        return names[0]

    def loops_around(self, first):
        """The blocks outside this loop that are in a loop around it."""
        return {name for other, body in self.loops.items() if first in body and other != first for name in body} - self.loops[first]

    def enter(self, target, values, stop, loop):
        """Run the loop, then what comes after it."""
        carried, after = self.carried(target), self.exits(target)
        self.fuel = self.fuel or loop is None
        call = f"{self.loop_name(target)}({', '.join(['fuel' if loop is None else 'fuel - 1', *GIVEN, *carried, *values])})"
        heads = [self.bound(phi.name) for phi in self.blocks[target].phis]
        body = self.block(target, None, target)
        declared = "".join(f", {name}: Word" for name in (*carried, *heads))
        result = self.result if after is None else "Word"
        self.lines.append(
            f"def {self.loop_name(target)}(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat{declared}) -> Out[{result}]:\n"
            f"    match fuel:\n        case 0:\n            return Unfinished()\n        case _:\n            return {body}\n")
        if after is None:
            return call
        return f"bind({call}, lambda m: lambda {self.words[self.kept(target)]}: {self.block(after, stop, loop)})"

    def write(self):
        body = self.block(next(iter(self.blocks)), None, None)
        fuel = "fuel: Nat, " if self.fuel else ""
        declared = "".join(f", {self.words[name]}: Word" for name in self.arguments)
        self.lines.append(
            f"def {self.name}({fuel}w: World, h: Host, m: Memory, empty: Nat, pools: Nat{declared}) -> Out[{self.result}]:\n"
            f"    return {body}\n")
        return self.lines


GIVEN = ("w", "h", "m", "empty", "pools")
HEADER = '''"""How compiled code counts its objects, translated from the code itself.

Written by ``python -m pcc.proof.extract_compiled``. Do not edit: change
``pcc/ir/objects.py`` and write it again.

``empty`` is the block of the descriptor without slots, and ``pools`` that of the
table of kept objects. The code has a function for each number ``k`` of fixed
words from 0 to 16. They differ in the places of their pools, and ``fixed`` is
all of them.
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import Address, Host, Number, Word, word_plain
from pcc.proof.collector_counted_source import pcc_rt_object_alloc, pcc_rt_object_free
from pcc.proof.collector_counted_words import (
    below, frees_word, is_number, load_at, low_and_none, makes_word, minus, plus, quarter, store_at, times_number,
)
from pcc.proof.memory import At, Done, Memory, Out, Unfinished, World, bind
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Nat, nonneg


'''


def by_size(functions, calls):
    """One definition for the functions of all sizes. Each of them must be what it says for its size."""
    written = [Code("fixed", functions[f"fixed_{words}"], calls).write() for words in range(POOLED + 1)]
    first, second = (f"Address(At(pools, {place}))" for place in ("k * 16", "k * 16 + 8"))
    text, = written[2]
    text = text.replace("Address(At(pools, 32))", first).replace("Address(At(pools, 40))", second)
    for words, (found,) in enumerate(written):
        if found != text.replace(first, f"Address(At(pools, {16 * words}))").replace(second, f"Address(At(pools, {16 * words + 8}))"):
            raise Unsupported(f"fixed_{words} differs from the functions of other sizes")
    return text.replace("pools: Nat, ", "pools: Nat, k: Nat, ", 1)


def translate(kind=CountedObjects):
    functions, calls, lines = generated(kind), {}, []
    for name in FUNCTIONS:
        code = Code(name, functions[name], calls)
        lines.extend(code.write())
        calls[name] = code.fuel
    return HEADER + "\n\n".join([*lines, by_size(functions, calls)])


if __name__ == "__main__":
    sys.stdout.write(translate())
