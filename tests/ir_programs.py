"""Seeded integer functions for comparing IR transformations.

``program`` writes one definition with branches, switches, PHIs and bounded
loops. ``through_slots`` spells the same function through stack slots, and
``matches`` turns expected results into a native check.
"""

import re

WIDTHS = (1, 8, 16, 32, 64)
_FLAGS = {
    "add": ("nuw", "nsw"), "sub": ("nuw", "nsw"), "mul": ("nuw", "nsw"),
    "shl": ("nuw", "nsw"), "lshr": ("exact",), "ashr": ("exact",),
    "udiv": ("exact",), "sdiv": ("exact",), "or": ("disjoint",),
    "and": (), "xor": (), "urem": (), "srem": (),
}
_DIVISIONS = ("udiv", "sdiv", "urem", "srem")
_SHIFTS = ("shl", "lshr", "ashr")
_PREDICATES = ("eq", "ne", "ult", "ule", "ugt", "uge", "slt", "sle", "sgt", "sge")
_CASTS = ("zext", "sext", "trunc")
_DEFINITION = re.compile(r"  %(\S+) = (\w+)(?: (?:nuw|nsw|exact|disjoint))* (\w+)")
_INCOMING = re.compile(r"\[ ([^,]+), %([\w.$-]+) \]")


def _edge_values(width):
    """Values at the boundaries of the type, in signed and unsigned spelling."""
    top = 1 << width
    return sorted({
        0, 1, -1, 2 % top, 7 % top, width % top,
        top // 2 - 1, -(top // 2), top - 1,
    })


def _literal(value, width):
    return ("true" if value % 2 else "false") if width == 1 else str(value)


class _Writer:
    """Write one function. An environment lists the (name, width) in scope."""

    def __init__(self, rng, width):
        self.rng, self.width = rng, width
        self.lines, self.roots, self.count = [], [], 0

    def name(self, root):
        # Frontends print names that extend each other: end, end.4, end.4.7.
        self.count += 1
        if self.roots and self.rng.random() < 0.3:
            return f"{self.rng.choice(self.roots)}.{self.count}"
        self.roots.append(f"{root}{self.count}")
        return self.roots[-1]

    def value(self, scope, width, literals=0.35):
        names = [name for name, item in scope if item == width]
        if names and self.rng.random() >= literals:
            return "%" + self.rng.choice(names[-6:])
        return _literal(self.rng.choice(_edge_values(width)), width)

    def operation(self, scope):
        rng, name = self.rng, self.name("v")
        width = rng.choice((self.width,) * 3 + (rng.choice(WIDTHS),))
        left, right = self.value(scope, width), self.value(scope, width)
        kind = rng.random()
        if kind < 0.55:
            opcode = rng.choice(tuple(_FLAGS))
            if opcode in _SHIFTS and rng.random() < 0.7:
                right = _literal(rng.randrange(width), width)
            if opcode in _DIVISIONS and rng.random() < 0.6:
                nonzero = [item for item in _edge_values(width) if item % (1 << width)]
                right = _literal(rng.choice(nonzero), width)
            flags = "".join(f" {flag}" for flag in _FLAGS[opcode] if rng.random() < 0.2)
            text = f"{opcode}{flags} i{width} {left}, {right}"
        elif kind < 0.75:
            text = f"icmp {rng.choice(_PREDICATES)} i{width} {left}, {right}"
            width = 1
        elif kind < 0.87:
            text = f"select i1 {self.value(scope, 1, 0.1)}, i{width} {left}, i{width} {right}"
        elif kind < 0.9:
            text = f"freeze i{width} {left}"
        else:
            narrow, wide = sorted(rng.sample(WIDTHS, 2))
            opcode = rng.choice(_CASTS)
            source, width = (wide, narrow) if opcode == "trunc" else (narrow, wide)
            text = f"{opcode} i{source} {self.value(scope, source)} to i{width}"
        self.lines.append(f"  %{name} = {text}")
        return [*scope, (name, width)]

    def operations(self, scope, count):
        for _ in range(count):
            scope = self.operation(scope)
        return scope

    def merge(self, scope, edges):
        """Add PHIs for edges given as (scope, label) and return the new scope."""
        result = list(scope)
        for width in sorted({self.width, self.rng.choice(WIDTHS)}):
            name = self.name("p")
            incoming = ", ".join(
                f"[ {self.value(inner, width, 0.15)}, %{label} ]" for inner, label in edges
            )
            self.lines.append(f"  %{name} = phi i{width} {incoming}")
            result.append((name, width))
        return result

    def arm(self, scope, label, depth, exit_label):
        self.lines.append(f"{label}:")
        edge = self.region(scope, label, depth)
        self.lines.append(f"  br label %{exit_label}")
        return edge

    def region(self, scope, label, depth):
        """Continue open block ``label``; return the final scope and open block."""
        scope = self.operations(scope, self.rng.randint(0, 3))
        shape = self.rng.random()
        if depth == 0 or shape < 0.15:
            return scope, label
        if shape < 0.65:
            return self.diamond(scope, label, depth - 1)
        if shape < 0.8:
            return self.switch(scope, label)
        return self.loop(scope, label, depth - 1)

    def diamond(self, scope, label, depth):
        left, right, exit_label = self.name("t"), self.name("e"), self.name("m")
        one_arm = self.rng.random() < 0.4
        self.lines.append(
            f"  br i1 {self.value(scope, 1, 0.1)}, label %{left}, "
            f"label %{exit_label if one_arm else right}"
        )
        edges = [self.arm(scope, left, depth, exit_label)]
        edges.append((scope, label) if one_arm else self.arm(scope, right, depth, exit_label))
        self.lines.append(f"{exit_label}:")
        return self.merge(scope, edges), exit_label

    def switch(self, scope, label):
        width, exit_label, cases = self.width, self.name("m"), {}
        for value in self.rng.sample(_edge_values(width), self.rng.randint(1, 3)):
            cases.setdefault(value % (1 << width), (value, self.name("s")))
        table = " ".join(f"i{width} {value}, label %{arm}" for value, arm in cases.values())
        self.lines.append(
            f"  switch i{width} {self.value(scope, width, 0.1)}, label %{exit_label} [ {table} ]"
        )
        edges = [(scope, label)]
        edges += [self.arm(scope, arm, 0, exit_label) for _, arm in cases.values()]
        self.lines.append(f"{exit_label}:")
        return self.merge(scope, edges), exit_label

    def loop(self, scope, label, depth):
        """Run one to four times. The carried PHIs can read each other."""
        head, exit_label = self.name("h"), self.name("x")
        index, following, again = self.name("i"), self.name("i"), self.name("c")
        carried = [(self.name("p"), width) for width in (self.width, self.width, 1)]
        self.lines += [f"  br label %{head}", f"{head}:"]
        start = len(self.lines)
        inner, latch = self.region([*scope, *carried], head, depth)
        self.lines[start:start] = [
            f"  %{index} = phi i32 [ 0, %{label} ], [ %{following}, %{latch} ]",
            *(f"  %{name} = phi i{width} [ {self.value(scope, width)}, %{label} ], "
              f"[ {self.value(inner, width, 0.1)}, %{latch} ]" for name, width in carried),
        ]
        self.lines += [
            f"  %{following} = add i32 %{index}, 1",
            f"  %{again} = icmp ult i32 %{following}, {self.rng.randint(1, 4)}",
            f"  br i1 %{again}, label %{head}, label %{exit_label}",
            f"{exit_label}:",
        ]
        return inner, exit_label


def program(rng, name="f"):
    """Return (width, text) of ``iN name(iN x, iN y, i1 n)``."""
    width = rng.choice((8, 8, 16, 32, 64))
    writer = _Writer(rng, width)
    scope, _label = writer.region([("x", width), ("y", width), ("n", 1)], "entry", rng.randint(0, 3))
    result = writer.value(scope, width, 0.02)
    return width, "\n".join([
        f"define i{width} @{name}(i{width} %x, i{width} %y, i1 %n) {{", "entry:",
        *writer.lines, f"  ret i{width} {result}", "}", "",
    ])


def inputs(rng, width, count):
    values = _edge_values(width)
    for _ in range(count):
        x, y = (rng.choice([*values, rng.getrandbits(width)]) for _ in "xy")
        yield x, y, rng.randrange(2)


def through_slots(rng, text):
    """Spell PHIs and most values of ``program`` text through stack slots.

    Promoting the slots must restore a function with the same results. A PHI
    has its own edge slot, because a predecessor also stores on the edge that
    it does not take.
    """
    header, *body = text.splitlines()[:-1]
    blocks = []
    for line in body:
        if line.endswith(":"):
            blocks.append((line[:-1], [], []))
        else:
            blocks[-1][1 if " = phi " in line else 2].append(line)
    types, edges, arriving = {}, {}, {label: [] for label, _, _ in blocks}
    for _label, phis, operations in blocks:
        for line in phis + operations[:-1]:
            name, opcode, dtype = _DEFINITION.match(line).groups()
            if opcode in _CASTS:
                dtype = line.rsplit(" to ", 1)[1]
            elif opcode == "select":
                dtype = re.search(r", (i\d+) ", line)[1]
            types[name] = "i1" if opcode == "icmp" else dtype
        for line in phis:
            name = _DEFINITION.match(line)[1]
            edges[name] = f"edge{len(edges)}"
            for value, label in _INCOMING.findall(line):
                arriving[label].append((name, value))
    slots = {name: f"slot{index}" for index, name in enumerate(types) if rng.random() < 0.6}
    output, loads = [header], 0

    def load(match):
        nonlocal loads
        name = match[1]
        if name not in slots or match.string[:match.start()].endswith("label "):
            return match[0]
        loads += 1
        output.append(f"  %load.{loads} = load {types[name]}, ptr %{slots[name]}")
        return f"%load.{loads}"

    def emit(line):
        target, equals, operands = line.partition(" = ")
        if not equals:
            target, operands = "", line
        operands = re.sub(r"%([\w.$-]+)", load, operands)
        output.append(target + equals + operands)

    def keep(name):
        if name in slots:
            output.append(f"  store {types[name]} %{name}, ptr %{slots[name]}")

    for index, (label, phis, operations) in enumerate(blocks):
        output.append(f"{label}:")
        if index == 0:
            for places in (slots, edges):
                output += [f"  %{slot} = alloca {types[name]}" for name, slot in places.items()]
        names = [_DEFINITION.match(line)[1] for line in phis]
        output += [f"  %{name} = load {types[name]}, ptr %{edges[name]}" for name in names]
        for name in names:
            keep(name)
        for line in operations[:-1]:
            emit(line)
            keep(_DEFINITION.match(line)[1])
        for name, value in arriving[label]:
            emit(f"  store {types[name]} {value}, ptr %{edges[name]}")
        emit(operations[-1])
    return "\n".join([*output, "}", ""])


def matches(checks, entry):
    """Define ``i64 entry()``, the number of calls that return their expected bits.

    A check is (function name, width, arguments, expected).
    """
    lines, total = [], "0"
    for index, (name, width, (x, y, n), expected) in enumerate(checks):
        lines += [
            f"  %r{index} = call i{width} @{name}(i{width} {x}, i{width} {y}, i1 {_literal(n, 1)})",
            f"  %c{index} = icmp eq i{width} %r{index}, {expected}",
            f"  %z{index} = zext i1 %c{index} to i64",
            f"  %s{index} = add i64 {total}, %z{index}",
        ]
        total = f"%s{index}"
    return "\n".join([f"define i64 @{entry}() {{", "entry:", *lines, f"  ret i64 {total}", "}", ""])
