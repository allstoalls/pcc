"""Conservative operation estimates for straight-line wrapping integer SSA.

In particular a reduction in IR size need not beat AArch64's existing
single-use MADD/MSUB combines. This is a selection heuristic, independent of
legality. Actual fusion depends on optimization level and register allocation.
"""

from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple, is_aarch64_linux_triple
from pcc.ir.structured.uses import uses


def arithmetic_cost(op):
    return int(op.opcode not in ("arg", "const"))


def cost(function, target):
    operations = function.operations
    total = sum(arithmetic_cost(op) for op in operations)
    if (operations[function.result].dtype != "i64" or
            not (is_aarch64_darwin_triple(target) or is_aarch64_linux_triple(target))):
        return total
    # Mirror plan_aarch64_madd_fusions for the barrier-free subset. Only
    # one product per consumer can disappear. A return is also a use.
    sites = uses(function)
    for op in operations:
        if op.opcode not in ("add", "sub"):
            continue
        left, right = op.operands
        if operations[right].opcode == "mul" and len(sites[right]) == 1:
            total -= 1
        elif op.opcode == "add" and operations[left].opcode == "mul" and len(sites[left]) == 1:
            total -= 1
    return total
