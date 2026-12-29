"""Search an admitted structured expression and validate before publication."""

from dataclasses import dataclass

from pcc.ir.structured.model import Function, Operation, WIDTHS, verify

from .arithmetic import propose
from .certificate import Certificate, admitted, certificate, check
from .cost import arithmetic_cost, cost
from .graph import EGraph, Node


@dataclass(frozen=True)
class Result:
    function: Function
    proof: Certificate | None
    stop: str


def _import(graph, fn):
    refs = []
    for index, op in enumerate(fn.operations):
        if op.opcode == "arg":
            node = Node("arg", op.dtype, (), index)
        elif op.opcode == "const":
            bits = op.value & ((1 << WIDTHS[op.dtype]) - 1)
            node = Node("const", op.dtype, (), bits)
        else:
            node = Node(op.opcode, op.dtype, tuple(refs[i] for i in op.operands))
        refs.append(graph.add(node))
    return refs[fn.result]


def _export(fn, plan):
    # Restore all parameters in ABI order, even unused ones. Extracted leaf
    # order and use count are independent of the caller's argument order.
    ops = [op for op in fn.operations if op.opcode == "arg"]
    arity = len(ops)
    refs = []
    for node in plan:
        if node.opcode == "arg":
            if type(node.value) is not int or not 0 <= node.value < arity:
                raise ValueError("unknown extracted argument")
            refs.append(node.value)
        else:
            operands = tuple(refs[i] for i in node.operands)
            refs.append(len(ops))
            ops.append(Operation(node.opcode, node.dtype, operands, node.value))
    result = Function(tuple(ops), refs[-1])
    verify(result)
    return result


def optimize(fn: Function, target: str = "") -> Result:
    """A failed equivalence check leaves the original immutable function intact."""
    if not admitted(fn):
        return Result(fn, None, "outside domain")
    graph = EGraph()
    root = _import(graph, fn)
    stop = graph.saturate(propose)
    plan = graph.extract(root, arithmetic_cost)
    # Compare the extracted DAG to the actual input, including shared uses.
    # Keep the original on ties, even if the new IR has fewer operations.
    if sum(arithmetic_cost(op) for op in plan) >= sum(arithmetic_cost(op) for op in fn.operations):
        return Result(fn, None, stop)
    candidate = _export(fn, plan)
    if cost(candidate, target) >= cost(fn, target):
        return Result(fn, None, "target tie or loss")
    witness = certificate(fn)
    if not check(fn, candidate, witness):
        return Result(fn, None, "rejected")
    return Result(candidate, witness, stop)
