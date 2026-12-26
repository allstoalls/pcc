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

from pcc.analysis.ownership.effects import erasable, function_effects, instruction_code


_ASSIGN_RE = re.compile(r"^\s*%([\w.$-]+)\s*=\s*(\w+)")


def dce_module_text(
    ir_text: str, function_attrs: dict[str, set[str]] | None = None,
) -> tuple[str, bool]:
    """Remove dead instructions from the IR; return (new_ir, changed)."""
    if function_attrs is None:
        function_attrs = function_effects(ir_text)
    lines = ir_text.splitlines(keepends=True)
    changed = False
    start = -1
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("define "):
            start = index + 1 if instruction_code(line).rstrip().endswith("{") else -1
        elif start >= 0 and stripped.startswith("}") and instruction_code(stripped).strip() == "}":
            if _remove_dead_definitions(lines, start, index, function_attrs):
                changed = True
            start = -1
    if not changed:
        return ir_text, False
    return "".join(lines), True


def _remove_dead_definitions(
    lines: list[str], start: int, end: int, function_attrs: dict[str, set[str]],
) -> bool:
    """Blank dead lines in one function, keeping use counts local to its SSA names."""
    uses: dict[str, int] = {}
    candidates: dict[str, tuple[int, list[str]]] = {}
    for index in range(start, end):
        line = instruction_code(lines[index])
        if '%"' in line:
            # A quoted local may refer to an unquoted definition.
            return False
        assignment = _ASSIGN_RE.match(line)
        operands = re.findall(r"%([\w.$-]+)", line)
        if assignment is not None:
            # Exclude only the definition. Count repeated operands separately.
            operands = operands[1:]
            if erasable(assignment.group(2), line, function_attrs):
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
