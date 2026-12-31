"""AArch64 extended asm: a template whose operands are registers and memory.

GCC manual, "Extended Asm" and "AArch64 family constraints". pcc's own
assembler encodes the template here. Its code becomes a small function of the
module that nothing else names,

    save the base of the operand area and x30, and what the clobbers name of x19-x29 and d8-d15
    load the registers of the inputs from the area
    <the template>
    store the registers of the outputs into the area; restore; return

and the statement stores its inputs, calls that function and reads its
outputs. A call may read and write memory and changes the flags and every
register that is not callee-saved, so nothing outside the template can depend
on what it changes. Each operand has its own register, which is what an
early-clobber output asks for.

Explicit gaps: immediate operands, alternatives of constraints, a template
that names a symbol, and register variables.
"""
import re

_GENERAL = [*range(1, 18)]  # x0 holds the operand area at the start and the end.
_VECTOR = [*range(0, 8), *range(16, 32)]
_ALIGNMENT = 4
_OPERAND = re.compile(r"%(?:%|=|([a-zA-Z]?)(?:([0-9]+)|\[([A-Za-z_]\w*)\]))")
_REGISTER = re.compile(r"([xwvqdshb])([0-9]+)")
_LABEL = re.compile(r"\s*([0-9]+):")
_LABEL_USE = re.compile(r"(?<![\w#.])([0-9]+)([bf])(?!\w)")


class UnsupportedBlock(Exception):
    """The template or an operand is outside what this module models."""


class Operand:
    """One operand: its kind ("general", "vector" or "memory") and whether the template reads and writes it."""

    def __init__(self, kind, read, written):
        self.kind, self.read, self.written = kind, read, written
        self.register, self.size = None, 8


def operands(outputs, inputs):
    """The operands of the constraints, and for each input the operand that it initializes."""
    found, names = [], {}
    for index, (text, name) in enumerate(outputs):
        if text[:1] not in ("=", "+"):
            raise UnsupportedBlock("an output operand needs '=' or '+'")
        kind = _kind(text[1:])
        found.append(Operand(kind, text[0] == "+" or kind == "memory", True))
        if name:
            names[name] = index
    sources = []
    for text, _name in inputs:
        body = text.lstrip("%&")
        tied = int(body) if body.isdigit() else names.get(body[1:-1]) if body[:1] == "[" else None
        if tied is not None:
            if tied >= len(outputs) or found[tied].kind == "memory":
                raise UnsupportedBlock("this matching constraint is not implemented")
            found[tied].read = True
            sources.append(tied)
            continue
        found.append(Operand(_kind(text), True, False))
        sources.append(len(found) - 1)
    return found, sources


def _kind(text):
    letters = text.replace("&", "").replace("%", "")
    if "," in letters or not letters:
        raise UnsupportedBlock("alternatives of a constraint are not implemented")
    if any(letter in "rg" for letter in letters):
        return "general"
    if letters == "w":
        return "vector"
    if letters in ("Q", "m", "o"):
        return "memory"
    raise UnsupportedBlock("the operand constraint " + repr(text) + " is not implemented")


def _saved_registers(clobbers, darwin):
    """The registers that the clobbers take from the operands, and the callee-saved ones among them."""
    taken = set()
    for text in clobbers:
        name = {"lr": "x30", "fp": "x29"}.get(text.lower(), text.lower())
        if name in ("cc", "memory"):
            continue
        found = _REGISTER.fullmatch(name)
        if found is None or int(found[2]) > (30 if found[1] in "xw" else 31) or darwin and name in ("x18", "w18"):
            raise UnsupportedBlock("the clobber " + repr(text) + " is not implemented")
        taken.add(("x" if found[1] in "xw" else "v", int(found[2])))
    general = sorted(number for kind, number in taken if kind == "x" and 19 <= number <= 29)
    vector = sorted(number for kind, number in taken if kind == "v" and 8 <= number <= 15)
    return taken, [f"x{number}" for number in general] + [f"d{number}" for number in vector]


def _assign(found, taken):
    pools = {"x": [n for n in _GENERAL if ("x", n) not in taken], "v": [n for n in _VECTOR if ("v", n) not in taken]}
    for operand in found:
        pool = pools["v" if operand.kind == "vector" else "x"]
        if not pool:
            raise UnsupportedBlock("the operands need more registers than there are")
        operand.register = pool.pop(0)


def _spelled(operand, modifier):
    number = str(operand.register)
    if operand.kind == "memory" and not modifier:
        return "[x" + number + "]"
    if operand.kind == "general" and modifier in ("", "x", "w"):
        return (modifier or "x") + number
    if operand.kind == "vector" and modifier in ("", "b", "h", "s", "d", "q"):
        return (modifier or "v") + number
    raise UnsupportedBlock("the operand modifier " + repr(modifier) + " is not implemented here")


def _instructions(template, found, names, darwin):
    """The lines of the template: operands replaced, one instruction or directive each.

    `names` maps a name, and the number as the template counts the operands, to the operand.
    """
    def replaced(match):
        if match[0] in ("%%", "%="):
            return "%" if match[0] == "%%" else "0"
        index = names.get(int(match[2]) if match[2] else match[3])
        if index is None:
            raise UnsupportedBlock("the template names no operand with " + repr(match[0]))
        return _spelled(found[index], match[1])

    text = re.sub(r"/\*.*?\*/", " ", template, flags=re.S)
    if darwin:  # Apple's assembler separates with `%%` and takes `;` for a comment.
        text = re.sub(r"(?://|;)[^\n]*", "", text).replace("%%", "\n")
    else:
        text = re.sub(r"//[^\n]*", "", text).replace(";", "\n")
    return [line.strip() for line in _OPERAND.sub(replaced, text).split("\n") if line.strip()]


def _local_labels(lines):
    """`1:` and its uses `1b` and `1f` as labels with names of their own."""
    placed, split, counts = [], [], {}
    for line in lines:
        while (label := _LABEL.match(line)) is not None:
            split.append((label[1], None))
            line = line[label.end():].strip()
        if line:
            split.append((None, line))
    for number, line in split:
        if number is not None:
            counts[number] = counts.get(number, 0) + 1
            placed.append(f"Lpcc_asm_{number}_{counts[number]}:")
            continue
        fields = line.split(None, 1)
        if len(fields) == 2:
            fields[1] = _LABEL_USE.sub(
                lambda use: f"Lpcc_asm_{use[1]}_{counts.get(use[1], 0) + (use[2] == 'f')}", fields[1])
        placed.append(" ".join(fields))
    return placed


def _aligned(lines):
    """Alignment directives as `nop` instructions, counted from the start of the function."""
    placed, count, strictest = [], 0, _ALIGNMENT
    for line in lines:
        fields = line.replace(",", " ").split()
        if fields[0] in (".p2align", ".align", ".balign"):
            value = int(fields[1], 0) if len(fields) > 1 and fields[1][:1].isdigit() else -1
            value = value.bit_length() - 1 if fields[0] == ".balign" and value > 0 and not value & (value - 1) else (
                -1 if fields[0] == ".balign" else value)
            if not 0 <= value <= 12:
                raise UnsupportedBlock("bad alignment directive " + repr(line))
            strictest = max(strictest, value)
            while count * 4 % (1 << value):
                placed.append("nop")
                count += 1
            continue
        placed.append(line)
        count += not line.endswith(":")
    return placed, strictest


def assemble(template, found, names, clobbers, darwin):
    """The code of the function, as 32-bit words, and the logarithm of its alignment."""
    from pcc.backend.arm64_asm_forms import exact
    from pcc.backend.arm64_encode import EncodeError, assemble_text
    taken, saved = _saved_registers(clobbers, darwin)
    _assign(found, taken)
    enter, leave = ["stp x0, x30, [sp, #-16]!"], ["ldr x0, [sp, #%d]" % (16 * len(saved))]
    for register in saved:
        enter += ["sub sp, sp, #16", f"str {register}, [sp]"]
    for index, operand in enumerate(found):
        letter = {4: "s", 8: "d", 16: "q"}[operand.size] if operand.kind == "vector" else "x"
        place = f"{letter}{operand.register}, [x0, #{16 * index}]"
        if operand.read or operand.kind == "memory":
            enter.append("ldr " + place)
        if operand.written and operand.kind != "memory":
            leave.append("str " + place)
    for register in reversed(saved):
        leave += [f"ldr {register}, [sp]", "add sp, sp, #16"]
    leave.append("ldp x0, x30, [sp], #16")
    try:
        body = [line if line.endswith(":") or line.startswith(".") else exact(line)
                for line in _local_labels(_instructions(template, found, names, darwin))]
        lines, alignment = _aligned([*enter, *body, *leave, "ret"])
        assembled = assemble_text("\n".join(lines))
    except EncodeError as error:
        raise UnsupportedBlock(str(error))
    if assembled.relocations or assembled.undefined or assembled.data_in_code:
        raise UnsupportedBlock("a template that names a symbol is not implemented")
    code = assembled.code
    return [int.from_bytes(code[at:at + 4], "little", signed=True) for at in range(0, len(code), 4)], alignment
