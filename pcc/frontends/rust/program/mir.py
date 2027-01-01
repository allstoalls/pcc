"""Function bodies as control flow, with every move and destruction explicit (Reference: destructors).

A body is generic: its types can name the parameters of the function. A place is `(local, steps)`, with the steps

    ("deref",)                  what a reference, a pointer or a `Box` refers to
    ("field", number)           a field of a struct, a union, a tuple, a closure or of the variant before it
    ("variant", number)         an enum as one of its variants
    ("index", local)            an element of an array or a slice
    ("at", number, from_end)    the same at a known position
    ("slice", first, last)      without the first and the last elements

An operand is ("copy", place), ("move", place) or ("constant", what, type), where `what` is

    ("scalar", value)           an integer, a `bool`, a `char`, or the text of a floating-point number
    ("bytes", value)            a reference to static bytes: `str`, an array of `u8`, or a `CStr`
    ("nothing",)                the only value of a type without size, such as that of a function
    ("const", item, args)       the value of a constant
    ("static", item)            a pointer to a static
    ("parameter", type)         a constant parameter
    ("inline", constant)        the value of a `const { }` block
    ("promoted", constant)      a reference to a value that is built when the program is compiled

A value is

    ("use", operand)
    ("ref", place, mutable) and ("raw", place, mutable)
    ("binary", operator, a, b) and ("unary", operator, a)
    ("cast", kind, operand, type)   kind: "number", "pointer", "unsize", "function"
    ("tuple", operands), ("array", operands), ("closure", type, operands)
    ("adt", item, type, operands)   a struct or a variant; None is a field that is not set
    ("repeat", operand, count)
    ("variant", place), ("discriminant", place), ("length", place)

A statement is ("set", place, value, position). A block ends with

    ("goto", block), ("return",), ("unreachable",)
    ("switch", operand, ((value, block), ...), otherwise)
    ("call", function, operands, place, block, position)    the block is None if the function does not return
    ("drop", place, block)
    ("resume",)                 the panic goes on to the caller

where the function is an operand or ("closure", type). `unwind` is the block to which a panic in the call or in the
destructor leads. It is None if the panic goes on to the caller, and TERMINATE if it ends the program.
"""
from __future__ import annotations

from .types import describe

TERMINATE = -1


class Variable:
    """A local of a body: the result is number 0, then come the parameters."""
    __slots__ = ("type", "name")

    def __init__(self, type, name=None):
        self.type, self.name = type, name


class Block:
    __slots__ = ("statements", "end", "unwind")

    def __init__(self):
        self.statements, self.end, self.unwind = [], None, None


class InlineConstant:
    """An expression of a body that is evaluated when the program is compiled."""
    __slots__ = ("tables", "node", "type", "item", "module", "closure", "mir")

    def __init__(self, tables, node, type, item, module, closure):
        self.tables, self.node, self.type, self.item, self.module = tables, node, type, item, module
        self.closure, self.mir = closure, None

    def path(self):
        return (self.item.path() if self.item is not None else "") + "::{constant}"


class Mir:
    """`homes` has for a local the first and the last number of the scopes in which it can have a value. Scopes are
    numbered in the order of the text, each one before those inside it, so two locals whose ranges have nothing in
    common never have a value at the same time. A local without a home can always have one."""
    __slots__ = ("owner", "locals", "blocks", "parameters", "pos", "homes", "facts")

    def __init__(self, owner, pos):
        self.owner, self.locals, self.blocks, self.parameters, self.pos = owner, [], [], 0, pos
        self.homes = {}
        self.facts = {}  # What later phases find out about it.

    def __str__(self):
        lines = ["fn " + self.owner.path()]
        for number, local in enumerate(self.locals):
            role = "result" if not number else "parameter" if number <= self.parameters else "local"
            lines.append("  %s _%d: %s%s" % (role, number, describe(local.type), "  " + local.name if local.name else ""))
        for number, block in enumerate(self.blocks):
            lines.append("  %d:" % number)
            for _, place, value, _ in block.statements:
                lines.append("    " + place_text(place) + " = " + value_text(value))
            lines.append("    " + end_text(block.end) + ("" if block.unwind is None else ", panic: " + str(block.unwind)))
        return "\n".join(lines)


def place_text(place):
    local, steps = place
    text = "_" + str(local)
    for step in steps:
        kind = step[0]
        if kind == "deref":
            text = "(*" + text + ")"
        elif kind == "field":
            text += "." + str(step[1])
        elif kind == "variant":
            text += "#" + str(step[1])
        elif kind == "index":
            text += "[_" + str(step[1]) + "]"
        elif kind == "at":
            text += "[" + ("-" if step[2] else "") + str(step[1]) + "]"
        else:
            text += "[%d..-%d]" % step[1:]
    return text


def operand_text(operand):
    if operand[0] == "closure":
        return describe(operand[1])
    if operand[0] == "instance":
        return repr(operand[1])
    if operand[0] != "constant":
        return ("move " if operand[0] == "move" else "") + place_text(operand[1])
    what = operand[1]
    if what[0] in ("scalar", "bytes"):
        return repr(what[1])
    if what[0] in ("const", "static"):
        return what[1].path()
    return "const " + describe(operand[2])


def value_text(value):
    kind = value[0]
    if kind in ("ref", "raw"):
        return ("&" if kind == "ref" else "&raw ") + ("mut " if value[2] else "") + place_text(value[1])
    if kind == "use":
        return operand_text(value[1])
    if kind == "binary":
        return operand_text(value[2]) + " " + value[1] + " " + operand_text(value[3])
    if kind == "unary":
        return value[1] + operand_text(value[2])
    if kind == "cast":
        return operand_text(value[2]) + " as " + describe(value[3]) + " (" + value[1] + ")"
    if kind in ("variant", "discriminant", "length"):
        return kind + " " + place_text(value[1])
    if kind == "repeat":
        return "[" + operand_text(value[1]) + "; " + describe(value[2]) + "]"
    return kind + " (" + ", ".join("-" if o is None else operand_text(o) for o in value[-1]) + ")"


def end_text(end):
    kind = end[0]
    if kind == "goto":
        return "goto " + str(end[1])
    if kind == "switch":
        return "switch " + operand_text(end[1]) + " " + ", ".join("%s: %d" % c for c in end[2]) + ", else " + str(end[3])
    if kind == "call":
        return place_text(end[3]) + " = " + operand_text(end[1]) + "(" + ", ".join(map(operand_text, end[2])) + (
            ") -> " + str(end[4]))
    if kind == "drop":
        return "drop " + place_text(end[1]) + " -> " + str(end[2])
    return kind


def successors(end):
    kind = end[0]
    if kind == "goto":
        return end[1],
    if kind == "switch":
        return *[b for _, b in end[2]], end[3]
    if kind == "call":
        return () if end[4] is None else (end[4],)
    if kind == "drop":
        return end[2],
    return ()


def leads(block):
    """All blocks after this one, that of a panic included."""
    found = successors(block.end)
    return found if block.unwind is None or block.unwind == TERMINATE else (*found, block.unwind)


def retargeted(end, table):
    """The end of a block with other numbers of blocks."""
    kind = end[0]
    if kind == "goto":
        return "goto", table[end[1]]
    if kind == "switch":
        return "switch", end[1], tuple([(v, table[b]) for v, b in end[2]]), table[end[3]]
    if kind == "call":
        return (*end[:4], None if end[4] is None else table[end[4]], end[5])
    if kind == "drop":
        return "drop", end[1], table[end[2]]
    return end


def simplify(mir):
    """Remove the blocks that nothing reaches and those that only go on to another one."""
    blocks = mir.blocks

    def final(number):
        seen = set()
        while number not in seen:
            seen.add(number)
            block = blocks[number]
            if block.statements or block.end[0] != "goto":
                break
            number = block.end[1]
        return number

    # A switch without cases, or with the same target for all, is a jump.
    entries, work, order = {0: 0}, [0], []
    first = final(0)
    if first != 0:
        entry = blocks[0] = Block()
        entry.statements, entry.end, entry.unwind = blocks[first].statements, blocks[first].end, blocks[first].unwind
    while work:
        number = work.pop()
        order.append(number)
        block = blocks[number]
        end = block.end
        targets = {t: final(t) for t in successors(end) if t is not None}
        end = block.end = retargeted(end, targets) if targets else end
        if block.unwind is not None and block.unwind != TERMINATE:
            block.unwind = final(block.unwind)
        if end[0] == "switch" and all(b == end[3] for _, b in end[2]):
            end = block.end = "goto", end[3]
        for target in leads(block):
            if target not in entries:
                entries[target] = len(entries)
                work.append(target)
    # A block with one way in continues the one before it.
    counts = {}
    for number in order:
        for target in leads(blocks[number]):
            counts[target] = counts.get(target, 0) + 1
    gone = set()
    for number in order:
        if number in gone:
            continue
        block = blocks[number]
        while block.end[0] == "goto" and counts.get(block.end[1]) == 1 and block.end[1] not in (0, number):
            target = block.end[1]
            gone.add(target)
            following = blocks[target]
            block.statements = block.statements + following.statements
            block.end, block.unwind = following.end, following.unwind
    kept = sorted((n for n in order if n not in gone), key=lambda n: entries[n])
    table = {n: i for i, n in enumerate(kept)}
    mir.blocks = [blocks[n] for n in kept]
    for block in mir.blocks:
        block.end = retargeted(block.end, table)
        if block.unwind is not None and block.unwind != TERMINATE:
            block.unwind = table[block.unwind]
    return mir


class Paths:
    """Destructions that go on after a panic. Each step comes twice: on the normal way, and on that of a panic.

    What follows a step is a pair of blocks, one for each way, and so is the result of adding a step before it. If a
    destructor on the normal way panics, the other way continues; if one does so there, the program ends. A way that
    is None is not written.
    """

    def __init__(self, mir):
        self.mir, self.last = mir, None

    def new(self, end, statements=(), unwind=None):
        block = Block()
        block.statements, block.end, block.unwind = list(statements), end, unwind
        self.mir.blocks.append(block)
        return len(self.mir.blocks) - 1

    def resume(self):
        """The block that gives the panic to the caller."""
        if self.last is None:
            self.last = self.new(("resume",))
        return self.last

    def step(self, end, following, statements=()):
        """A block for each way that ends with `end`, which a block finishes."""
        after, cleanup = following
        return (None if after is None else self.new(end(after), statements, None if cleanup == self.last else cleanup),
                self.new(end(cleanup), statements, TERMINATE))

    def drop(self, place, following):
        return self.step(lambda after: ("drop", place, after), following)

    def call(self, function, operands, place, following, statements=()):
        return self.step(lambda after: ("call", function, operands, place, after, 0), following, statements)

    def choose(self, operand, cases, following, statements=()):
        """`cases` are pairs of a value and what follows it, `following` what comes after any other value."""
        return tuple([None if other is None else self.new(
            ("switch", operand, tuple([(value, blocks[way]) for value, blocks in cases]), other), statements)
                      for way, other in enumerate(following)])
