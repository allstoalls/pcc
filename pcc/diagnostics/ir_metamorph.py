"""Seeded semantics-preserving IR mutations for optimizer and backend tests.

Metamorphic code generators (Phrack #73, "Mystique") vary every output with a
seed while keeping its meaning: they unfold constants, substitute equivalent
instructions, insert dead code, reorder blocks and stack slots and rename
temporaries. pcc uses the same transformations the other way round, as test
inputs whose expected behavior is already known:

* execution: an optimized and emitted program prints the same result for
  every seed. A difference is an optimizer or backend bug that depended on
  spelling, order or constant shape instead of meaning.
* recovery: an optimizer is expected to fold the collapsible mutations back,
  so ``optimize(mutate(x))`` normalizes to ``optimize(x)``. Each mutation it
  leaves behind is a concrete canonicalization gap (LLVM's instcombine folds
  all of the substitutions below).
* idempotence: running a pipeline on its own output changes nothing when the
  pipeline reached its own fixed point.

Every mutation is exact over LLVM IR semantics, including wrapping integer
arithmetic: substitution only rewrites instructions without poison flags,
and unfolding replaces a literal by an expression with the same bit pattern.
The input is the textual IR read by :mod:`pcc.ir.optimization.ir_mutator`;
functions with quoted local names are left unchanged.
"""

from __future__ import annotations

import itertools
import math
import random
import re
from dataclasses import dataclass, field

from pcc.ir.optimization.ir_mutator import (
    BasicBlock,
    Function,
    Instruction,
    MutableModule,
)
from pcc.ir.optimization.text_tokens import replace_local_names


MUTATIONS = (
    "unfold-constants",
    "substitute",
    "dead-code",
    "reorder-allocas",
    "reorder-blocks",
    "rename-locals",
)
# Computation-level mutations an optimizer is expected to fold back. Block
# and stack slot order are layout: recovery comparisons do not normalize them.
RECOVERABLE_MUTATIONS = (
    "unfold-constants",
    "substitute",
    "dead-code",
    "rename-locals",
)

_INT_BITS = {"i8": 8, "i16": 16, "i32": 32, "i64": 64}
_INT_TYPE = r"(?P<ty>i8|i16|i32|i64)"
_OPERAND = r"(?:%[\w.$-]+|-?\d+)"
_METADATA_TAIL = r"(?P<rest>(?:, !.*)?)"
_BINARY_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+) = "
    r"(?P<op>add|sub|mul|and|or|xor|shl|lshr|ashr|udiv|sdiv|urem|srem)"
    r"(?P<flags>(?: (?:nuw|nsw|exact|disjoint))*) " + _INT_TYPE
    + r" (?P<a>" + _OPERAND + r"), (?P<b>" + _OPERAND + r")" + _METADATA_TAIL + r"$"
)
_ICMP_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+) = icmp "
    r"(?P<pred>eq|ne|ugt|uge|ult|ule|sgt|sge|slt|sle) " + _INT_TYPE
    + r" (?P<a>" + _OPERAND + r"), (?P<b>" + _OPERAND + r")" + _METADATA_TAIL + r"$"
)
_STORE_RE = re.compile(
    r"^(?P<indent>\s*)store " + _INT_TYPE + r" (?P<a>-?\d+), (?P<rest>ptr .*)$"
)
_RET_RE = re.compile(
    r"^(?P<indent>\s*)ret " + _INT_TYPE + r" (?P<a>-?\d+)" + _METADATA_TAIL + r"$"
)
_LITERAL_RE = re.compile(r"^-?\d+$")
_TYPE_DEFINITION_RE = re.compile(r"^\s*%([\w.$-]+)\s*=\s*type\b")
_LOCAL_NAME_RE = re.compile(r"%([\w.$-]+)")
_LABEL_RE = re.compile(r"^\s*([\w.$-]+):")

# Exact rewrites of flagless integer operators. Each entry lists the helper
# instructions as (opcode, left, right) over the operands "a" and "b" and the
# earlier helpers "t0", "t1", then the final instruction in the same form.
#   a + b == a - (0 - b)          a - b == a + (0 - b)
#   a ^ b == (a | b) - (a & b)    a | b == (a ^ b) + (a & b)  (disjoint bits)
#   a & b == (a | b) - (a ^ b)
_SUBSTITUTIONS = {
    "add": ((("sub", "0", "b"),), ("sub", "a", "t0")),
    "sub": ((("sub", "0", "b"),), ("add", "a", "t0")),
    "xor": ((("or", "a", "b"), ("and", "a", "b")), ("sub", "t0", "t1")),
    "or": ((("xor", "a", "b"), ("and", "a", "b")), ("add", "t0", "t1")),
    "and": ((("or", "a", "b"), ("xor", "a", "b")), ("sub", "t0", "t1")),
}


def _signed(value: int, bits: int) -> int:
    value &= (1 << bits) - 1
    if value >> (bits - 1):
        value -= 1 << bits
    return value


@dataclass
class MutationResult:
    """Mutated IR text and the number of sites each mutation rewrote."""

    ir: str
    seed: int
    applied: dict[str, int] = field(default_factory=dict)


class _Mutator:
    def __init__(self, module: MutableModule, seed: int, mutations, rate: float):
        unknown = [name for name in mutations if name not in MUTATIONS]
        if unknown:
            raise ValueError("unknown IR mutation: " + ", ".join(unknown))
        if not 0.0 <= rate <= 1.0:
            raise ValueError("mutation rate must be within [0, 1]")
        self.module = module
        self.rng = random.Random(seed)
        self.enabled = frozenset(mutations)
        self.rate = rate
        self.applied = {name: 0 for name in MUTATIONS if name in self.enabled}
        self.type_names = set()
        for line in module.header_lines:
            match = _TYPE_DEFINITION_RE.match(line)
            if match:
                self.type_names.add(match.group(1))
        self.counter = 0

    def chance(self, name: str) -> bool:
        return name in self.enabled and self.rng.random() < self.rate

    def fresh(self, taken: set[str]) -> str:
        while True:
            name = "pcc.meta." + str(self.counter)
            self.counter += 1
            if name not in taken:
                taken.add(name)
                return name

    def run(self) -> None:
        for function in self.module.functions:
            if not function.blocks or self._has_quoted_locals(function):
                continue
            taken = self._function_names(function)
            if "reorder-allocas" in self.enabled:
                self._reorder_allocas(function)
            for block in function.blocks:
                block.instructions = self._mutate_instructions(block, taken)
            if "reorder-blocks" in self.enabled and len(function.blocks) > 2:
                rest = function.blocks[1:]
                before = [block.name for block in rest]
                self.rng.shuffle(rest)
                if [block.name for block in rest] != before:
                    function.blocks = function.blocks[:1] + rest
                    self.applied["reorder-blocks"] += 1
            if "rename-locals" in self.enabled:
                self._rename_locals(function)

    @staticmethod
    def _has_quoted_locals(function: Function) -> bool:
        for block in function.blocks:
            for inst in block.instructions:
                if '%"' in inst.text:
                    return True
        return False

    @staticmethod
    def _function_names(function: Function) -> set[str]:
        names = set(function.defined_names())
        for block in function.blocks:
            names.add(block.name)
            for inst in block.instructions:
                names.update(_LOCAL_NAME_RE.findall(inst.text))
        return names

    def _reorder_allocas(self, function: Function) -> None:
        # Allocas whose operands are all literals depend on nothing, so they
        # may move to the top of the entry block in any order. This changes
        # stack slot assignment, the "reorder locals" of a metamorphic engine.
        entry = function.blocks[0]
        locals_ = function.defined_names()
        movable = []
        for inst in entry.instructions:
            if inst.opcode != "alloca" or not inst.result_name:
                continue
            operands = _LOCAL_NAME_RE.findall(inst.text.split(" alloca ", 1)[-1])
            # Identified types (%pair) are spelled like locals but are not values.
            if not any(name in locals_ for name in operands):
                movable.append(inst)
        if len(movable) < 2:
            return
        order = list(movable)
        self.rng.shuffle(order)
        if order == movable:
            order = order[1:] + order[:1]
        moved = {id(inst) for inst in movable}
        kept = [inst for inst in entry.instructions if id(inst) not in moved]
        entry.instructions = order + kept
        self.applied["reorder-allocas"] += 1

    def _mutate_instructions(self, block: BasicBlock, taken: set[str]) -> list[Instruction]:
        out: list[Instruction] = []
        for inst in block.instructions:
            line = inst.text.rstrip("\n")
            tail = inst.text[len(line):]
            if "\n" in line:
                out.append(inst)
                continue
            emitted = self._mutate_line(line, taken)
            if emitted is None:
                out.append(inst)
                continue
            for index, text in enumerate(emitted):
                suffix = tail if index == len(emitted) - 1 else "\n"
                out.append(Instruction.from_text(text + suffix))
        return out

    def _unfold(self, literal: str, ty: str, indent: str, taken: set[str], prefix: list[str]) -> str:
        bits = _INT_BITS[ty]
        mask = (1 << bits) - 1
        key = self.rng.getrandbits(bits)
        other = (int(literal) ^ key) & mask
        name = self.fresh(taken)
        prefix.append(f"{indent}%{name} = xor {ty} {_signed(key, bits)}, {_signed(other, bits)}")
        self.applied["unfold-constants"] += 1
        return "%" + name

    def _mutate_line(self, line: str, taken: set[str]) -> list[str] | None:
        prefix: list[str] = []
        match = _BINARY_RE.match(line)
        if match:
            indent, ty = match.group("indent"), match.group("ty")
            a, b = match.group("a"), match.group("b")
            op, flags = match.group("op"), match.group("flags")
            if self.chance("dead-code"):
                source = a if a.startswith("%") else b
                if source.startswith("%"):
                    bits = _INT_BITS[ty]
                    factor = _signed(self.rng.getrandbits(bits) | 1, bits)
                    prefix.append(f"{indent}%{self.fresh(taken)} = mul {ty} {source}, {factor}")
                    self.applied["dead-code"] += 1
            if _LITERAL_RE.match(a) and self.chance("unfold-constants"):
                a = self._unfold(a, ty, indent, taken, prefix)
            if _LITERAL_RE.match(b) and self.chance("unfold-constants"):
                b = self._unfold(b, ty, indent, taken, prefix)
            result = match.group("result")
            if not flags and op in _SUBSTITUTIONS and self.chance("substitute"):
                helpers, final = _SUBSTITUTIONS[op]
                bound = {"a": a, "b": b}
                for index, (helper_op, left, right) in enumerate(helpers):
                    name = self.fresh(taken)
                    prefix.append(f"{indent}%{name} = {helper_op} {ty} "
                                  f"{bound.get(left, left)}, {bound.get(right, right)}")
                    bound["t" + str(index)] = "%" + name
                final_op, left, right = final
                self.applied["substitute"] += 1
                return prefix + [f"{indent}%{result} = {final_op} {ty} "
                                 f"{bound[left]}, {bound[right]}{match.group('rest')}"]
            if not prefix:
                return None
            return prefix + [f"{indent}%{result} = {op}{flags} {ty} {a}, {b}{match.group('rest')}"]
        match = _ICMP_RE.match(line)
        if match:
            ty = match.group("ty")
            a, b = match.group("a"), match.group("b")
            indent = match.group("indent")
            if _LITERAL_RE.match(a) and self.chance("unfold-constants"):
                a = self._unfold(a, ty, indent, taken, prefix)
            if _LITERAL_RE.match(b) and self.chance("unfold-constants"):
                b = self._unfold(b, ty, indent, taken, prefix)
            if not prefix:
                return None
            return prefix + [f"{indent}%{match.group('result')} = icmp {match.group('pred')} "
                             f"{ty} {a}, {b}{match.group('rest')}"]
        match = _STORE_RE.match(line)
        if match and self.chance("unfold-constants"):
            indent, ty = match.group("indent"), match.group("ty")
            value = self._unfold(match.group("a"), ty, indent, taken, prefix)
            return prefix + [f"{indent}store {ty} {value}, {match.group('rest')}"]
        match = _RET_RE.match(line)
        if match and self.chance("unfold-constants"):
            indent, ty = match.group("indent"), match.group("ty")
            value = self._unfold(match.group("a"), ty, indent, taken, prefix)
            return prefix + [f"{indent}ret {ty} {value}{match.group('rest')}"]
        return None

    def _rename_locals(self, function: Function) -> None:
        names: list[str] = []
        for arg in function.args:
            if arg.name:
                names.append(arg.name)
        for block in function.blocks:
            names.append(block.name)
            for inst in block.instructions:
                if inst.result_name:
                    names.append(inst.result_name)
        if not names or self.type_names.intersection(names):
            return
        order = list(range(len(names)))
        self.rng.shuffle(order)
        # Fresh spellings in shuffled order, so a name carries no position.
        mapping = {old: "pcc.mr." + str(order[index]) for index, old in enumerate(names)}
        replacements = {old: "%" + new for old, new in mapping.items()}
        for arg in function.args:
            if arg.name:
                arg.name = mapping[arg.name]
        for block in function.blocks:
            block.name = mapping[block.name]
            block.label_line = block.name + ":\n"
            for inst in block.instructions:
                inst.text = replace_local_names(inst.text, replacements)
                if inst.result_name:
                    inst.result_name = mapping[inst.result_name]
        self.applied["rename-locals"] += 1


def mutate_ir(
    ir_text: str,
    *,
    seed: int,
    mutations=MUTATIONS,
    rate: float = 0.5,
) -> MutationResult:
    """Return ``ir_text`` rewritten by the selected mutations under ``seed``.

    The same text, seed, mutation list and rate always give the same output.
    ``rate`` is the probability each candidate site is rewritten.
    """
    module = MutableModule.parse(ir_text)
    mutator = _Mutator(module, seed, tuple(mutations), rate)
    mutator.run()
    return MutationResult(module.serialize(), seed, dict(mutator.applied))


def normalize_functions(ir_text: str) -> dict[str, str]:
    """Each defined function's body with locals renamed by first appearance.

    Comments, blank lines and label decorations are dropped, so two texts that
    differ only in local spelling normalize to the same string. Block order is
    kept: it is part of what a layout-sensitive comparison checks.
    """
    module = MutableModule.parse(ir_text)
    out: dict[str, str] = {}
    for function in module.functions:
        defined = function.defined_names()
        label_index = {block.name: index for index, block in enumerate(function.blocks)}
        ties = []
        for block in function.blocks:
            ties.extend(_sort_phis(block, label_index, defined))
        out[function.name] = _render_tied(function, defined, ties)
    return out


# Phis with equal keys (two counters of one loop) still differ in spelling
# order. The rendering is the smallest over every order of the tied runs when
# there are at most this many combinations; above it, run by run.
_MAX_TIE_ORDERS = 5040


def _render_tied(function: Function, defined: set[str], ties: list) -> str:
    best = _render(function, defined)
    if not ties:
        return best
    runs = [(block, start, block.instructions[start:end]) for block, start, end in ties]
    combinations = 1
    for _block, _start, phis in runs:
        combinations *= math.factorial(min(len(phis), 8))
    if combinations <= _MAX_TIE_ORDERS:
        for orders in itertools.product(*(itertools.permutations(phis) for _b, _s, phis in runs)):
            for (block, start, _phis), order in zip(runs, orders):
                block.instructions[start:start + len(order)] = list(order)
            text = _render(function, defined)
            if text < best:
                best = text
        return best
    for block, start, phis in runs:
        if len(phis) > 5:
            continue
        chosen = list(phis)
        for order in itertools.permutations(phis):
            block.instructions[start:start + len(order)] = list(order)
            text = _render(function, defined)
            if text < best:
                best, chosen = text, list(order)
        block.instructions[start:start + len(chosen)] = chosen
    return best


def _render(function: Function, defined: set[str]) -> str:
    mapping: dict[str, str] = {}
    for arg in function.args:
        if arg.name and arg.name not in mapping:
            mapping[arg.name] = "%a" + str(len(mapping))
    labels = {block.name for block in function.blocks}
    for block in function.blocks:
        if block.name not in mapping:
            mapping[block.name] = "%L" + str(len(mapping))
        for inst in block.instructions:
            if inst.result_name and inst.result_name not in mapping:
                mapping[inst.result_name] = "%v" + str(len(mapping))
            for name in _LOCAL_NAME_RE.findall(inst.text):
                if (name in defined or name in labels) and name not in mapping:
                    mapping[name] = "%v" + str(len(mapping))
    replacements = {old: new for old, new in mapping.items()}
    lines = []
    for arg in function.args:
        lines.append("arg " + arg.ty + " " + (mapping.get(arg.name, "") if arg.name else ""))
    for block in function.blocks:
        lines.append(mapping[block.name] + ":")
        for inst in block.instructions:
            text = inst.text.split(";", 1)[0] if '"' not in inst.text else inst.text
            text = replace_local_names(text, replacements).strip()
            if text:
                lines.append("  " + _canonical_literals(" ".join(text.split())))
    return "\n".join(lines)


_TYPED_LITERAL_RE = re.compile(r"\b(i8|i16|i32|i64) (-?\d+)\b")
_PHI_LITERAL_RE = re.compile(r"(\[ ?)(-?\d+)(, )")


def _canonical_literals(line: str) -> str:
    """Spell every integer literal of a known width in signed form.

    ``i32 2654435769`` and ``i32 -1640531527`` are the same constant; the C
    frontend prints the first and pcc's folds print the second.
    """
    def typed(match):
        return match.group(1) + " " + str(_signed(int(match.group(2)), _INT_BITS[match.group(1)]))

    line = _TYPED_LITERAL_RE.sub(typed, line)
    match = _BINARY_RE.match(line) or _ICMP_RE.match(line)
    if match and _LITERAL_RE.match(match.group("b")):
        bits = _INT_BITS[match.group("ty")]
        start, end = match.span("b")
        line = line[:start] + str(_signed(int(match.group("b")), bits)) + line[end:]
    phi = re.match(r"^%[\w.$-]+ = phi (i8|i16|i32|i64) ", line)
    if phi:
        bits = _INT_BITS[phi.group(1)]
        line = _PHI_LITERAL_RE.sub(
            lambda item: item.group(1) + str(_signed(int(item.group(2)), bits)) + item.group(3),
            line,
        )
    return line


_PHI_RE = re.compile(r"^\s*%[\w.$-]+ = phi (?P<ty>[^\[]+?) (?P<incoming>\[.*)$")
_INCOMING_RE = re.compile(r"\[\s*([^,\]]+?)\s*,\s*%([\w.$-]+)\s*\]")


def _sort_phis(block: BasicBlock, label_index: dict[str, int], defined: set[str]) -> list:
    """Order a block's leading phis by a key that does not read local names.

    The phis at the top of a block execute simultaneously, so their order is
    not semantic. pcc's mem2reg emits them in alloca-name order
    (pcc/ir/optimization/mem2reg.py, ``sorted(uses.keys())``), which would make
    a pure rename look like a computation difference. The key is the type and,
    per incoming edge, the predecessor's position and either the literal value
    or the fact that a local is used. Returns the ``(block, start, end)`` runs
    of phis whose keys tie.
    """
    count = 0
    while count < len(block.instructions) and block.instructions[count].opcode == "phi":
        count += 1
    if count < 2:
        return []

    def key(inst: Instruction):
        match = _PHI_RE.match(inst.text.rstrip("\n"))
        if not match:
            return ("",)
        ty = match.group("ty").strip()
        edges = []
        for value, pred in _INCOMING_RE.findall(match.group("incoming")):
            if value.startswith("%") and value[1:] in defined:
                value = "%"
            elif ty in _INT_BITS and _LITERAL_RE.match(value):
                value = str(_signed(int(value), _INT_BITS[ty]))
            edges.append((label_index.get(pred, -1), value))
        return (ty, tuple(sorted(edges)))

    keys = [key(inst) for inst in block.instructions[:count]]
    order = sorted(range(count), key=lambda index: keys[index])
    block.instructions[:count] = [block.instructions[index] for index in order]
    keys = [keys[index] for index in order]
    ties = []
    start = 0
    for index in range(1, count + 1):
        if index == count or keys[index] != keys[start]:
            if index - start > 1:
                ties.append((block, start, index))
            start = index
    return ties


@dataclass(frozen=True)
class RecoveryGap:
    """A function the optimizer did not fold back after one mutation."""

    function: str
    mutation: str
    seed: int
    expected: str
    actual: str


def recovery_gaps(ir_text: str, optimize, *, seeds, mutations=RECOVERABLE_MUTATIONS,
                  rate: float = 1.0) -> list[RecoveryGap]:
    """Compare ``optimize(mutate(ir))`` with ``optimize(ir)`` per mutation.

    ``optimize`` maps IR text to IR text. Each mutation runs alone so a gap
    names the rewrite the optimizer left behind.
    """
    expected = normalize_functions(optimize(ir_text))
    gaps: list[RecoveryGap] = []
    for mutation in mutations:
        if mutation not in RECOVERABLE_MUTATIONS:
            raise ValueError("mutation is layout, not recoverable: " + mutation)
        for seed in seeds:
            mutated = mutate_ir(ir_text, seed=seed, mutations=(mutation,), rate=rate)
            if not any(mutated.applied.values()):
                continue
            actual = normalize_functions(optimize(mutated.ir))
            for name, body in expected.items():
                if actual.get(name) != body:
                    gaps.append(RecoveryGap(name, mutation, seed, body, actual.get(name, "")))
    return gaps


def second_run_changes(ir_text: str, optimize) -> dict[str, tuple[str, str]]:
    """Functions a pipeline still changes when it runs on its own output."""
    once = optimize(ir_text)
    twice = optimize(once)
    first = normalize_functions(once)
    second = normalize_functions(twice)
    return {
        name: (body, second.get(name, ""))
        for name, body in first.items()
        if second.get(name) != body
    }
