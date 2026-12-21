"""Dead code elimination (DCE).

Upstream reference:

- ``/tmp/llvm-src/llvm-20.1.8.src/lib/Transforms/Scalar/DCE.cpp``
  implements :cpp:class:`llvm::DCEPass`. The algorithm is straight:
  iterate over every instruction, and remove any that has no uses
  and has no side effects. Iterate to a fixed point.

Within each function, count uses once and release each deleted instruction's
operands. A definition enters the worklist only when its last use disappears.
Keep cycles with no zero-use member for a separate liveness analysis.

Instruction enumeration and def-use collection operate on pcc-owned text.
Input is already-lowered IR; external reference verification belongs to the
legacy adapter, not this transformation kernel.
"""

from __future__ import annotations

import re


# Prove that the only observable effect is the result. For example, va_arg
# advances its va_list even when its result has no users.
_RESULT_ONLY_OPCODES = {
    "add", "sub", "mul", "udiv", "sdiv", "urem", "srem",
    "fadd", "fsub", "fmul", "fdiv", "frem", "fneg",
    "shl", "lshr", "ashr", "and", "or", "xor",
    "trunc", "zext", "sext", "fptrunc", "fpext", "fptoui", "fptosi",
    "uitofp", "sitofp", "ptrtoint", "inttoptr", "bitcast", "addrspacecast",
    "extractelement", "insertelement", "shufflevector", "extractvalue",
    "insertvalue", "alloca", "getelementptr", "icmp", "fcmp", "phi",
    "select", "freeze",
}

_ATTR_GROUP_RE = re.compile(
    r"^\s*attributes\s+(?P<group>#\d+)\s*=\s*\{(?P<body>[^}]*)\}\s*$"
)
_FUNC_ATTR_RE = re.compile(
    r"""
    ^\s*
    (?:declare|define)\s+
    .*?@(?P<name>[\w.$-]+)\([^)]*\)
    (?P<tail>.*?)
    (?:\s*\{)?\s*$
    """,
    re.VERBOSE,
)
_ASSIGN_RE = re.compile(r"^\s*%([\w.$-]+)\s*=\s*(\w+)")
_CALL_ASSIGN_RE = re.compile(
    r"""
    ^\s*
    %(?P<result>[\w.$-]+)\s*=\s*
    (?:(?:tail|notail)\s+)?
    call\b[^@"]*@(?P<callee>[\w.$-]+)\(
    """,
    re.VERBOSE,
)


def _code(line: str) -> str:
    """Ignore apparent SSA uses and call attributes in strings and comments."""
    if '"' in line:
        line = re.sub(r'"[^"]*"', '""', line)
    if ";" in line:
        line = line.split(";", 1)[0]
    return line


def dce_module_text(
    ir_text: str, function_attrs: dict[str, set[str]] | None = None,
) -> tuple[str, bool]:
    """Remove dead instructions from the IR; return (new_ir, changed)."""
    if function_attrs is None:
        function_attrs = _collect_function_attrs(ir_text)
    lines = ir_text.splitlines(keepends=True)
    changed = False
    start = -1
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("define "):
            start = index + 1 if _code(line).rstrip().endswith("{") else -1
        elif start >= 0 and stripped.startswith("}") and _code(stripped).strip() == "}":
            if _remove_dead_definitions(lines, start, index, function_attrs):
                changed = True
            start = -1
    if not changed:
        return ir_text, False
    return "".join(lines), True


def _collect_function_attrs(ir_text: str) -> dict[str, set[str]]:
    """Return direct-function attribute keywords keyed by function name."""
    attr_groups: dict[str, set[str]] = {}
    for line in ir_text.splitlines():
        if not line.lstrip().startswith("attributes"):
            continue
        match = _ATTR_GROUP_RE.match(_code(line))
        if match is None:
            continue
        body = match.group("body").replace("{", " ").replace("}", " ")
        attr_groups[match.group("group")] = {
            tok
            for tok in body.split()
            if tok and tok != ","
        }

    attrs_by_func: dict[str, set[str]] = {}
    for line in ir_text.splitlines():
        if not line.lstrip().startswith(("define", "declare")):
            continue
        match = _FUNC_ATTR_RE.match(_code(line))
        if match is None:
            continue
        tail = match.group("tail")
        attrs: set[str] = set()
        for tok in tail.replace(",", " ").split():
            if not tok or tok == "{":
                continue
            if tok.startswith("#") and tok in attr_groups:
                attrs.update(attr_groups[tok])
                continue
            attrs.add(tok)
        attrs_by_func[match.group("name")] = attrs
    return attrs_by_func


def _can_discard(opcode: str, line: str, attrs_by_func: dict[str, set[str]]) -> bool:
    if opcode == "load":
        return re.search(r"\b(?:volatile|atomic)\b", line) is None
    if opcode not in ("call", "tail", "notail"):
        return opcode in _RESULT_ONLY_OPCODES
    # A callee's attributes do not describe operand bundle effects.
    if '"' in line:
        return False
    match = _CALL_ASSIGN_RE.match(line)
    if match is None:
        return False
    attrs = attrs_by_func.get(match.group("callee"), set())
    return (
        (
            "readnone" in attrs
            or "readonly" in attrs
            or "memory(none)" in attrs
            or "memory(read)" in attrs
        )
        and "willreturn" in attrs
        and "nounwind" in attrs
    )


def _remove_dead_definitions(
    lines: list[str], start: int, end: int, function_attrs: dict[str, set[str]],
) -> bool:
    """Blank dead lines in one function, keeping use counts local to its SSA names."""
    uses: dict[str, int] = {}
    candidates: dict[str, tuple[int, list[str]]] = {}
    for index in range(start, end):
        line = _code(lines[index])
        if '%"' in line:
            # A quoted local may refer to an unquoted definition.
            return False
        assignment = _ASSIGN_RE.match(line)
        operands = re.findall(r"%([\w.$-]+)", line)
        if assignment is not None:
            # Exclude only the definition. Count repeated operands separately.
            operands = operands[1:]
            if _can_discard(assignment.group(2), line, function_attrs):
                candidates[assignment.group(1)] = (index, operands)
        for operand in operands:
            uses[operand] = uses.get(operand, 0) + 1

    pending = [name for name in candidates if name not in uses]
    changed = bool(pending)
    while pending:
        name = pending.pop()
        index, operands = candidates[name]
        lines[index] = ""
        for operand in operands:
            uses[operand] -= 1
            if uses[operand] == 0 and operand in candidates:
                pending.append(operand)
    return changed
