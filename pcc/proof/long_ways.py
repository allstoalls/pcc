"""Functions of the runtime that first ask whether the process has one thread, as they are where the answer is no.

The proofs about any number of threads are about that way, and so are the
digests by which a translator knows the function that it was written for. The
way of the only thread is in the proofs whose names begin with ``lone_``, which
say that it leaves what this one leaves.
"""
from __future__ import annotations

import ast
import copy

from pcc.proof.ways import Unsupported, ended_with

ALONE = ("pcc_gc_counts_alone() != 0", "load_i32(global_addr('pcc_counts_alone'), 0) != 0")
#: The functions, and the one that the way of several threads goes on in.
GOES_ON = {"pcc_gc_alloc": None, "py_gc_track": "_track_shared", "py_gc_untrack": "_untrack_shared"}


def answered_no(function):
    """The function without what its body does for the only thread."""
    def alone(node):
        if not isinstance(node, ast.If) or node.orelse:
            return False
        test = node.test.values[0] if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.And) else node.test
        return ast.unparse(test) in ALONE

    left = copy.deepcopy(function)
    left.body = [node for node in left.body if not alone(node)]
    return left


def long_way(functions, name):
    """One of ``functions``, without the way of the only thread if it is known to have one."""
    if name not in GOES_ON:
        return functions[name]
    function, rest = functions[name], GOES_ON[name]
    left = answered_no(function)
    if len(left.body) == len(function.body):
        raise Unsupported(f"{name}: no way for the only thread")
    return left if rest is None else ended_with(left, answered_no(functions[rest]))
