"""List the memory orders of the runtime's locks and reference counts.

``python -m pcc.proof.extract_orders`` reads every file of the runtime and
prints ``pcc/proof/order_source.py``. A test repeats this.

This translator is trusted. It takes for a lock every word that an atomic
operation changes from 0 to 1, and refuses an atomic operation on a reference
count that it cannot name.
"""
from __future__ import annotations

import ast
import os
import re
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
ORDERS = {"relaxed": "Relaxed", "acquire": "Acquire", "release": "Release", "acq_rel": "AcqRel"}
SWAPS = ("atomic_cas_i32", "atomic_cas_i64")
STORES = ("atomic_store_i32", "atomic_store_i64")
CHANGES = (*SWAPS, *STORES, "atomic_rmw_i32", "atomic_rmw_i64")
LOCK_WORD = re.compile(r"word|lock|LOCK|spin")
COUNT = "PYOBJECTHEADER_REFCOUNT_OFFSET"
#: Operations on a lock word that neither take nor give the lock.
NEITHER = {
    ("freestanding_linux_threads.py", "mutex_init"): "the word is not shared yet",
    ("py_capi_type_runtime.py", "PyMutex_Unlock", "atomic_test_and_set"): "it tests that the caller holds the lock",
}
#: The function that takes an increment of its own back. The caller has a reference all the while.
UNDONE = "pcc_gc_root_copy_lease"
#: The functions through which the count of one reference reaches zero.
LAST = "pcc_refcount_decref"

LISTS = {
    "takes": "a lock is taken",
    "gives": "a lock is given up",
    "counts_first": "a reference count above one is decremented",
    "counts_last": "a reference count is decremented, to zero as well",
    "counts_undone": "an increment is taken back by the thread that made it, which has another reference",
}


class Unsupported(Exception):
    pass


def order(node):
    return ORDERS[ast.literal_eval(node)]


def kind(name, function, call):
    """The list that an atomic operation belongs to and its order, or None."""
    operation = call.func.id
    texts = [ast.unparse(argument) for argument in call.args]
    if (name, function) in NEITHER or (name, function, operation) in NEITHER:
        return None
    if operation in CHANGES and COUNT in texts:
        if operation in SWAPS:
            old, new, succeeds = texts[2], texts[3], call.args[4]
            if new == f"{old} + 1":
                return None
            if new == f"{old} - 1":
                return "counts_first", order(succeeds)
        elif operation == "atomic_rmw_i64" and texts[0] == "'add'":
            if texts[3] == "1":
                return None
            if texts[3] == "-1" and function == UNDONE:
                return "counts_undone", order(call.args[4])
        raise Unsupported(f"{name}: {function} line {call.lineno}: {ast.unparse(call)}")
    if function == LAST and operation == "atomic_rmw_i64":
        if texts[0] != "'sub'" or texts[3] != "1":
            raise Unsupported(f"{name}: {function}: {ast.unparse(call)}")
        return "counts_last", order(call.args[4])
    if operation in SWAPS and texts[2:4] == ["0", "1"]:
        return "takes", order(call.args[4])
    if operation == "atomic_test_and_set":
        return "takes", order(call.args[2])
    if operation == "atomic_clear" or operation in STORES and texts[2] == "0" and LOCK_WORD.search(texts[0] + texts[1]):
        return "gives", order(call.args[-1])
    return None


def translate(root=RUNTIME):
    found = {title: [] for title in LISTS}
    for name in sorted(os.listdir(root)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(root, name), encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), name)
        for function in tree.body:
            if not isinstance(function, ast.FunctionDef):
                continue
            for node in ast.walk(function):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.startswith("atomic_"):
                    entry = kind(name, function.name, node)
                    if entry:
                        found[entry[0]].append((name, function.name, entry[1]))
    parts = [HEADER]
    for title, text in LISTS.items():
        sites = sorted(set(found[title]))
        if not sites:
            raise Unsupported(f"no place where {text}")
        value = "".join(f"        Cons({how}(),  # {name}: {function}\n" for name, function, how in sites)
        parts.append(
            f'\n\ndef {title}() -> List[Order]:\n    """Where {text}."""\n    return (\n{value}        Nil(){")" * len(sites)}\n    )\n'
        )
    return "".join(parts)


HEADER = '''"""The memory orders of the runtime's locks and reference counts.

Written by ``python -m pcc.proof.extract_orders``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.order_words import AcqRel, Acquire, Order, Relaxed, Release
from pcc.proof.prelude import Cons, List, Nil
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
