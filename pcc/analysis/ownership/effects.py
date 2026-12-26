"""Whether one lowered IR instruction may be erased, duplicated or moved.

These are facts about the instruction alone. The caller still proves that an
erased result has no users and that a moved or copied instruction is dominated
by its operands. Anything not proved here is refused, so releases, unknown
calls, stores, atomics and fences keep their place and count.

``erase``
    The result is the only observable effect. A plain load qualifies. A direct
    call qualifies when its callee is declared to return without unwinding or
    writing.
``duplicate``
    A second execution next to the first gives an interchangeable result. A
    load is refused because the copy may be separated from the memory state
    it read. ``alloca``, ``phi`` and ``freeze`` are refused because each
    instance is a distinct slot, edge choice or arbitrary value.
``move``
    The instruction may cross any other instruction and run on paths that did
    not run it. It must therefore be speculatable, and it must not involve a
    pointer: carrying an address across a release or a safepoint can outlive
    the reference that keeps it valid. Aggregates are refused because a named
    type does not show whether it holds pointers.
"""

from __future__ import annotations

import re


# Prove that the only observable effect is the result. For example, va_arg
# advances its va_list even when its result has no users.
_RESULT_ONLY_OPCODES = {
    "add", "sub", "mul", "umulh", "udiv", "sdiv", "urem", "srem",
    "fadd", "fsub", "fmul", "fdiv", "frem", "fneg",
    "shl", "lshr", "ashr", "and", "or", "xor",
    "trunc", "zext", "sext", "fptrunc", "fpext", "fptoui", "fptosi",
    "uitofp", "sitofp", "ptrtoint", "inttoptr", "bitcast", "addrspacecast",
    "extractelement", "insertelement", "shufflevector", "extractvalue",
    "insertvalue", "alloca", "getelementptr", "icmp", "fcmp", "phi",
    "select", "freeze",
}
_SINGLE_INSTANCE_OPCODES = {"alloca", "phi", "freeze"}
_DIVISION_OPCODES = {"udiv", "sdiv", "urem", "srem"}
_MAYBE_AGGREGATE_OPCODES = {"select", "extractvalue", "insertvalue"}

_OPCODE_RE = re.compile(r'^\s*(?:%(?:""|[\w.$-]+)\s*=\s*)?([a-z_]\w*)\s')
_POINTER_RE = re.compile(r"\bptr\b|\*")
_FUNCTION_START = re.compile(r"^\s*(?:declare|define)\s+[^@]*@([\w.$-]+)\s*\(")
_ATTRIBUTE_GROUP = re.compile(r"^\s*attributes\s+(#\d+)\s*=\s*\{([^}]*)\}\s*$")
_NO_WRITES = ("readnone", "readonly", "memory(none)", "memory(read)")
_CONSTANT_DIVISOR_RE = re.compile(
    r"\b[us](?:div|rem)\s+(?:exact\s+)?i(\d+)\s+[^,]+,\s*(-?\d+)\s*(?:,\s*!.*)?$"
)
_CALL_ASSIGN_RE = re.compile(
    r"""
    ^\s*
    %(?P<result>[\w.$-]+)\s*=\s*
    (?:(?:tail|notail)\s+)?
    call\b[^@"]*@(?P<callee>[\w.$-]+)\(
    """,
    re.VERBOSE,
)


def instruction_code(line: str) -> str:
    """Ignore apparent SSA uses and call attributes in strings and comments."""
    if '"' in line:
        line = re.sub(r'"[^"]*"', '""', line)
    if ";" in line:
        line = line.split(";", 1)[0]
    return line


def _attribute_proofs(text: str, groups: dict[str, set[str]]) -> set[str]:
    """Read only complete, top-level function attributes."""
    proofs: set[str] = set()
    depth = 0
    for token in text.split():
        if depth == 0:
            if token.startswith("{"):
                break
            if token in _NO_WRITES or token in ("willreturn", "nounwind"):
                proofs.add(token)
            elif token in groups:
                proofs.update(groups[token])
        depth += token.count("(") - token.count(")")
        if depth < 0:
            return set()
    return proofs if depth == 0 else set()


def function_effects(ir_text: str) -> dict[str, set[str]]:
    """Collect direct-call proofs once, separately from parameter attributes.

    A parameter like ``ptr dereferenceable(4)`` contains its own closing
    parenthesis. A subsequent ``ptr readonly`` says nothing about writes
    through other arguments. Incomplete headers provide no proof.
    """
    groups: dict[str, set[str]] = {}
    headers: list[str] = []
    for line in ir_text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("define", "declare")):
            headers.append(instruction_code(stripped))
        elif stripped.startswith("attributes"):
            group = _ATTRIBUTE_GROUP.match(instruction_code(stripped))
            if group is not None:
                groups[group.group(1)] = _attribute_proofs(group.group(2), {})
    functions: dict[str, set[str]] = {}
    for header in headers:
        start = _FUNCTION_START.match(header)
        if start is None:
            continue
        depth = 1
        for index in range(start.end(), len(header)):
            if header[index] == "(":
                depth += 1
            elif header[index] == ")":
                depth -= 1
                if depth == 0:
                    functions[start.group(1)] = _attribute_proofs(header[index + 1:], groups)
                    break
    return functions


def erasable(opcode: str, code: str, function_attrs: dict[str, set[str]]) -> bool:
    """Whether an unused result makes ``code`` removable.

    ``code`` comes from ``instruction_code``. ``function_attrs`` maps a direct
    callee to the attribute keywords of its declaration.
    """
    if opcode == "load":
        return re.search(r"\b(?:volatile|atomic)\b", code) is None
    if opcode not in ("call", "tail", "notail"):
        return opcode in _RESULT_ONLY_OPCODES
    # A callee's attributes do not describe operand bundle effects.
    if '"' in code:
        return False
    match = _CALL_ASSIGN_RE.match(code)
    if match is None:
        return False
    attrs = function_attrs.get(match.group("callee"), set())
    if "willreturn" in attrs and "nounwind" in attrs:
        for proof in _NO_WRITES:
            if proof in attrs:
                return True
    return False


def speculatable(opcode: str, code: str) -> bool:
    """Whether ``code`` may run on a path that did not run it.

    Integer division is undefined for a zero divisor, and signed division also
    for the minimum value divided by -1. Only a literal divisor rules both out.
    Overflow flags and oversized shifts give poison, which is harmless until
    it is used.
    """
    if opcode in _DIVISION_OPCODES:
        match = _CONSTANT_DIVISOR_RE.search(code.rstrip())
        if match is None:
            return False
        end = 1 << int(match.group(1))
        divisor = int(match.group(2)) % end
        return divisor != 0 and (opcode[0] == "u" or divisor != end - 1)
    return opcode in _RESULT_ONLY_OPCODES and opcode not in _SINGLE_INSTANCE_OPCODES


def permits(
    action: str, instruction: str, function_attrs: dict[str, set[str]] | None = None,
) -> bool:
    """Whether ``action`` preserves the effects of one textual instruction."""
    if action not in ("erase", "duplicate", "move"):
        raise ValueError(f"unknown transformation {action!r}")
    if "\n" in instruction.strip():
        return False
    code = instruction_code(instruction)
    match = _OPCODE_RE.match(code)
    if match is None:
        return False
    opcode = match.group(1)
    if action == "erase":
        return erasable(opcode, code, function_attrs or {})
    if action == "duplicate":
        return opcode in _RESULT_ONLY_OPCODES and opcode not in _SINGLE_INSTANCE_OPCODES
    return (
        speculatable(opcode, code)
        and opcode not in _MAYBE_AGGREGATE_OPCODES
        and _POINTER_RE.search(code) is None
    )
