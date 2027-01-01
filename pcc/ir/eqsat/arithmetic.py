"""Proposals over homogeneous, wrapping integers. No Python object operators."""

from pcc.ir.optimization.integer_fold_contract import FOLD_CONSTANT, fold_llvm_integer_binary
from pcc.ir.structured.model import WIDTHS

from .graph import Node


def _factor(graph, owner, node, left, right):
    # a*x +/- a*y = a*(x +/- y). Match either order of each product
    # without adding a second permutation of every commutative node.
    for i in (0, 1):
        for j in (0, 1):
            if left[i] == right[j]:
                inside = graph.add(Node(node.opcode, node.dtype, (left[1 - i], right[1 - j])))
                graph.merge(owner, graph.add(Node("mul", node.dtype, (left[i], inside))))
                return


def _distribute(graph, owner, dtype, factor, pair):
    # This can expose a cancellation in a later round. Keep the unexpanded
    # product available too.
    x, y = pair.operands
    a = graph.add(Node("mul", dtype, (factor, x)))
    b = graph.add(Node("mul", dtype, (factor, y)))
    graph.merge(owner, graph.add(Node(pair.opcode, dtype, (a, b))))


def _cancel_addends(graph, owner, dtype, left, right):
    # (base + x) - (base + y) = x - y. The enclosing subtraction keeps
    # its order even if either addition has its shared term on the right.
    # A later round can then factor a common multiplier out of x and y.
    for i in (0, 1):
        for j in (0, 1):
            if left[i] == right[j]:
                reduced = Node("sub", dtype, (left[1 - i], right[1 - j]))
                graph.merge(owner, graph.add(reduced))
                return


def propose(graph, owner, node):
    op = node.opcode
    if op not in ("add", "sub", "mul"):
        return
    left, right = node.operands
    dtype = node.dtype
    if op == "sub" and left == right:
        graph.merge(owner, graph.add(Node("const", dtype, (), 0)))
        return
    for a in graph.classes[left]:
        for b in graph.classes[right]:
            graph.charge()
            if a.opcode == b.opcode == "const":
                status, bits = fold_llvm_integer_binary(op, WIDTHS[dtype], a.value, b.value)
                if status == FOLD_CONSTANT:
                    graph.merge(owner, graph.add(Node("const", dtype, (), bits)))
                continue
            if b.opcode == "const" and b.value == (1 if op == "mul" else 0):
                graph.merge(owner, left)
            if op != "sub" and a.opcode == "const" and a.value == (1 if op == "mul" else 0):
                graph.merge(owner, right)
            if op == "mul":
                if a.opcode == "const" and a.value == 0:
                    graph.merge(owner, left)
                if b.opcode == "const" and b.value == 0:
                    graph.merge(owner, right)
                if a.opcode in ("add", "sub"):
                    _distribute(graph, owner, dtype, right, a)
                if b.opcode in ("add", "sub"):
                    _distribute(graph, owner, dtype, left, b)
            elif a.opcode == b.opcode == "mul":
                _factor(graph, owner, node, a.operands, b.operands)
            if op == "sub" and a.opcode == "add":
                if b.opcode == "add":
                    _cancel_addends(graph, owner, dtype, a.operands, b.operands)
                x, y = a.operands
                if right == x or right == y:
                    graph.merge(owner, y if right == x else x)
