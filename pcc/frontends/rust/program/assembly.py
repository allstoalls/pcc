"""`asm!` on AArch64 (Reference: inline assembly).

The operands become those of an asm statement of C, whose template pcc's assembler encodes as a small function of the
module (c_asm_blocks.py). That function loads its inputs from memory, runs the template and stores the outputs. It may
change every register that a call may change, so a clobbered one needs no more, and it may read and write memory
whatever the options promise.

Not implemented: the operands `const`, `sym` and `label`, `global_asm!`, and other machines.
"""
from __future__ import annotations

import hashlib
import re

from .machine import Place
from .syntax import Assembly, AssemblyOperand, Underscore
from .tokens import END, GROUP, IDENT, PUNCT, RustError, Unsupported

_DIRECTIONS = ("in", "out", "lateout", "inout", "inlateout", "const", "sym", "label")
_OPTIONS = ("pure", "nomem", "readonly", "preserves_flags", "noreturn", "nostack", "att_syntax", "raw", "may_unwind")
_CLASSES = {"reg": "general", "vreg": "vector", "vreg_low16": "vector"}
_MODIFIERS = {"general": ("", "w", "x"), "vector": ("", "b", "h", "s", "d", "q", "v")}
_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def expand(name, parser, site):
    """The tree of a call, whose arguments the parser reads."""
    templates, operands, options = [], [], []
    while parser.tok.kind is not END:
        start = parser.tok
        label = None
        if start.kind is IDENT and parser.peek().kind is PUNCT and parser.peek().text == "=":
            label = parser.advance().text
            parser.advance()
        word = parser.tok
        called = word.kind is IDENT and parser.peek().kind is GROUP and parser.peek().delimiter == "("
        if called and word.text == "options":
            parser.advance()
            parser.enter(parser.tok)
            while parser.tok.kind is not END:
                option = parser.advance()
                if option.text not in _OPTIONS:
                    raise RustError("unknown option `" + option.text + "`", option.pos)
                options.append(option.text)
                if not parser.accept(","):
                    break
            parser.leave()
        elif called and word.text == "clobber_abi":
            parser.advance()
            parser.advance()  # A call changes what these functions may change.
        elif word.kind is IDENT and word.text in _DIRECTIONS and (called or word.text in ("const", "sym", "label")):
            operands.append(_operand(parser, label, start.pos))
        else:
            value = parser.expression()
            if operands or options or value.__class__.__name__ != "Literal" or value.kind != "string":
                raise RustError("the template of assembly must be a string literal", value.pos)
            templates.append(value.value)
        if not parser.accept(","):
            break
    if parser.tok.kind is not END:
        parser.unexpected("`,`")
    if not templates:
        raise RustError("requires at least a template string argument", site)
    return Assembly(site, name, templates, operands, tuple(options))


def _operand(parser, label, pos):
    direction = parser.advance().text
    if direction in ("const", "sym", "label"):
        raise Unsupported("the operand `" + direction + "` of `asm!`", pos)
    parser.enter(parser.tok)
    token = parser.advance()
    explicit = token.kind is not IDENT
    register = token.value[1] if explicit else token.text
    if explicit and (token.value[0] != "string" or label):
        raise RustError("expected a register class or an explicit register without a name", token.pos)
    if not explicit and register not in _CLASSES:
        raise RustError("invalid register class `" + register + "`", token.pos)
    parser.leave()
    direction = direction.replace("late", "")
    value = parser.expression()
    target = value if direction in ("out", "inout") else None
    if direction == "inout" and parser.accept_whole("=>"):
        target = parser.expression()
    if direction == "out":
        value = None
    if target.__class__ is Underscore:
        target = None
    if value.__class__ is Underscore:
        raise RustError("`_` cannot be used for an input operand", pos)
    return AssemblyOperand(pos, direction, label, register, explicit, value, target)


def specification(node):
    """What the code generator needs of the tree beside the values: the templates, for each operand its name, its
    register and the numbers of its input and output, and the options."""
    rows, inputs, outputs = [], 0, 0
    for operand in node.operands:
        rows.append((operand.name, operand.register, operand.explicit, inputs if operand.value is not None else None,
                     outputs if operand.target is not None else None))
        inputs += operand.value is not None
        outputs += operand.target is not None
    return "\n".join(node.templates), tuple(rows), node.options


def _translated(template, rows, raw, pos):
    """The template as C writes it: `{0:w}` becomes `%w0`."""
    if "%" in template:
        raise Unsupported("a template with `%`", pos)
    if raw:
        return template
    names = {row[0]: number for number, row in enumerate(rows) if row[0] is not None}
    following, found, at = 0, [], 0
    while at < len(template):
        letter = template[at]
        if letter in "{}" and template[at + 1:at + 2] == letter:
            found.append(letter)
            at += 2
            continue
        at += 1
        if letter == "}":
            raise RustError("invalid asm template string: unmatched `}` found", pos)
        if letter != "{":
            found.append(letter)
            continue
        end = template.find("}", at)
        if end < 0:
            raise RustError("invalid asm template string: expected `}`", pos)
        name, _, modifier = template[at:end].partition(":")
        at = end + 1
        if not name:
            number, following = following, following + 1
        else:
            number = int(name) if name.isdigit() else names.get(name, len(rows))
        if number >= len(rows) or rows[number][2]:
            raise RustError("there is no argument `" + name + "` for the template", pos)
        kind = _CLASSES[rows[number][1]]
        if modifier not in _MODIFIERS[kind]:
            raise RustError("invalid asm template modifier `" + modifier + "` for this register class", pos)
        found.append("%" + modifier.replace("v", "") + str(number))
    return "".join(found)


def emit(emitter, out, spec, values):
    """Write the statement. `out` is the tuple of the outputs."""
    from pcc.frontends.c.codegen.c_asm_blocks import Operand, UnsupportedBlock, assemble
    template, rows, options = spec
    pos = emitter.pos
    text = _translated(template, rows, "raw" in options, pos)
    if not _COMMENT.sub("", text).strip():
        for _, _, _, given, result in rows:  # No instruction: an operand keeps its value.
            if given is not None and result is not None:
                place = emitter.field(out, result)
                if emitter.layout(place.type).size != emitter.layout(values[given].type).size:
                    raise Unsupported("an operand of `asm!` with two types", pos)
                source = emitter.in_memory(values[given]) if place.type is not values[given].type else None
                emitter.store(place, values[given] if source is None else emitter.load(
                    Place(place.type, source.address, None, source.align)))
        return
    if not emitter.triple.startswith(("arm64", "aarch64")):
        raise Unsupported("`asm!` on " + emitter.triple.partition("-")[0], pos)
    found, clobbers, numbers = [], [], {}
    for number, (_, register, explicit, given, result) in enumerate(rows):
        if explicit:
            if given is not None or result is not None:
                raise Unsupported("a value in the explicit register `" + register + "`", pos)
            clobbers.append(register)
            continue
        types = [] if given is None else [values[given].type]
        types += [] if result is None else [emitter.field(out, result).type]
        operand = Operand(_CLASSES[register], given is not None, result is not None)
        size = max([emitter.layout(t).size for t in types], default=8)
        if size > (16 if operand.kind == "vector" else 8) or size & size - 1:
            raise RustError("this type cannot be used with the register class `" + register + "`", pos)
        operand.size = max(size, 4) if operand.kind == "vector" else 8
        numbers[number] = len(found)
        found.append((operand, given, result))
    area = emitter.new_memory(16 * max(len(found), 1), 16)
    for index, (_, given, _) in enumerate(found):
        if given is not None:
            value = values[given]
            emitter.store(Place(value.type, emitter.add(area, 16 * index), None, 16), value)
    try:
        words, alignment = assemble(text, [f[0] for f in found], numbers, clobbers, "linux" not in emitter.triple)
    except UnsupportedBlock as error:
        raise Unsupported("this `asm!`: " + str(error), pos)
    name = "@" + emitter.prefix + "asm." + hashlib.sha256(repr((words, alignment)).encode()).hexdigest()[:24]
    if name not in emitter.unit.kept:
        from pcc.backend.macho_spec import ASM_BLOCK_SECTION
        emitter.unit.kept[name] = name, None
        emitter.unit.objects.append('%s = internal constant [%d x i32] [%s], section "%s", align %d' % (
            name, len(words), ", ".join("i32 " + str(word) for word in words), ",".join(ASM_BLOCK_SECTION),
            1 << alignment))
    emitter.emit("call void " + name + "(ptr " + area[1] + ")")
    for index, (_, _, result) in enumerate(found):
        if result is not None:
            place = emitter.field(out, result)
            emitter.store(place, emitter.load(Place(place.type, emitter.add(area, 16 * index), None, 16)))
