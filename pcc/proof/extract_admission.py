"""Write what a thread's exit does to its ID and its young log as checked definitions.

``python -m pcc.proof.extract_admission`` reads ``pcc_thread_unregister_current``
and the start of ``py_gc_track`` and ``py_gc_untrack``, and prints
``pcc/proof/admission_source.py``. A test repeats this, so the source cannot
change without its proofs being checked against the new text.

This translator is trusted, so it is small and refuses what it does not know.
It asks the runtime's call graph whether a call can log an object. A function
whose address is taken counts as called, and a call through a pointer counts as
one that can log. Only the function of ``LOG`` and the exit may write the log,
and only admission and the exit may write the ID.
"""
from __future__ import annotations

import ast
import glob
import os
import sys

from pcc.proof.long_ways import long_way

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
LOG, IDENTITY = "pcc_tls_young_log_chunk", "pcc_tls_thread_id_py"
NOTE, EXIT = "pcc_gc_young_log_note", "pcc_thread_unregister_current"
#: Calls of the exit that are read in place.
INLINE = {"pcc_gc_thread_unregister_buffers", "pcc_gc_young_log_thread_exit"}
CLEAR_LOG = f"global_store_ptr('{LOG}', null())"
CLEAR_IDENTITY = f"_tls_store_i64(global_addr('{IDENTITY}'), 0)"
READS_LOG = {f"global_load_ptr('{LOG}')"}
READS_IDENTITY = {f"_tls_i64(global_addr('{IDENTITY}'))", f"load_ptr(global_addr('{IDENTITY}'), 0)"}
GUARD = f"ptr_is_null(global_load_ptr('{LOG}')) != 0 and pcc_current_thread_id() == 0"


class Runtime:
    """The functions of the runtime and what each can call."""

    def __init__(self, root):
        self.bodies, self.exported, self.externs = {}, {}, {}
        for path in sorted(glob.glob(os.path.join(root, "*.py"))):
            name = os.path.basename(path)
            with open(path, encoding="utf-8") as handle:
                module = ast.parse(handle.read(), name)
            for item in module.body:
                if isinstance(item, ast.FunctionDef):
                    self.bodies[name, item.name] = item
                    for call in item.decorator_list:
                        if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "c_abi_export":
                            self.exported.setdefault(call.args[0].value, []).append((name, item.name))
                elif isinstance(item, ast.Assign) and isinstance(item.value, ast.Call) and (
                    getattr(item.value.func, "id", "") == "extern"
                ):
                    self.externs[name, item.targets[0].id] = item.value.args[0].value

    def named(self, module, name):
        if (module, name) in self.bodies:
            return [(module, name)]
        return self.exported.get(self.externs.get((module, name), name), [])

    def calls(self, module, node):
        """The functions that ``node`` names in a call or takes the address of, and whether it calls a pointer."""
        found, pointer = [], False
        for call in ast.walk(node):
            if not isinstance(call, ast.Call):
                continue
            if not isinstance(call.func, ast.Name):
                pointer = True
                continue
            pointer = pointer or call.func.id.startswith("call_ptr")
            found += self.named(module, call.func.id)
            if call.func.id == "function_addr":
                target = call.args[0]
                found += self.named(module, target.value if isinstance(target, ast.Constant) else target.id)
        return found, pointer

    def can_log(self, module, node):
        seen, (waiting, pointer) = set(), self.calls(module, node)
        while waiting and not pointer:
            key = waiting.pop()
            if key in self.exported[NOTE]:
                return True
            if key not in seen:
                seen.add(key)
                found, pointer = self.calls(key[0], self.bodies[key])
                waiting += found
        return pointer


def writers(runtime, name, reads):
    """The functions that use the thread-local ``name`` in another way than one of ``reads``."""
    found = set()
    for key, body in runtime.bodies.items():
        uses = {node for node in ast.walk(body) if isinstance(node, ast.Constant) and node.value == name}
        if uses:
            for node in ast.walk(body):
                if isinstance(node, ast.Call) and ast.unparse(node) in reads:
                    uses.difference_update(ast.walk(node))
        if uses:
            found.add(key[1])
    return found


def events(runtime, key, optional=False):
    """What the statements of one function do, in order."""
    module, _ = key
    out = []

    def expression(node, optional):
        text = ast.unparse(node)
        if text == CLEAR_LOG:
            out.append(("DropLog", optional))
        elif text == CLEAR_IDENTITY:
            out.append(("DropIdentity", optional))
        elif isinstance(node, ast.Call) and getattr(node.func, "id", "") in INLINE:
            target, = runtime.named(module, node.func.id)
            out.extend(events(runtime, target, optional))
        elif runtime.can_log(module, node):
            out.append(("MayLog", True))

    def statements(body, optional):
        for item in body:
            if isinstance(item, (ast.If, ast.While)):
                expression(item.test, optional)
                statements(item.body, True)
                statements(item.orelse, True)
            elif isinstance(item, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
                if item.value is not None:
                    expression(item.value, optional)
            else:
                raise ValueError(f"line {item.lineno}: a statement: {ast.unparse(item)}")

    statements(runtime.bodies[key].body, optional)
    return out


HEADER = '''"""What a thread's exit does to its ID and its young log, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_admission``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class MayLog(Event):
    """A call that can track objects, or not."""


@dataclass(frozen=True)
class DropLog(Event):
    """The thread gives its young log up."""


@dataclass(frozen=True)
class DropIdentity(Event):
    """The thread's ID becomes zero, if the branch around it is taken."""


def refused(log: Bool, identity: Bool) -> Bool:
    """The guard of ``py_gc_track`` and ``py_gc_untrack``."""
    return (not log) and (not identity)


def thread_exit() -> List[Event]:
    return {exit}
'''


def translate(root=RUNTIME):
    runtime = Runtime(root)
    for name in ("py_gc_track", "py_gc_untrack"):
        key, = runtime.exported[name]
        # The quick way finds the log of its thread, which has one only after it was admitted: lone_tracking.py.
        whole = long_way({name: body for (module, name), body in runtime.bodies.items() if module == key[0]}, name)
        guards = [item for item in whole.body if isinstance(item, ast.If) and "pcc_current_thread_id" in ast.unparse(item.test)]
        if [ast.unparse(item.test) for item in guards] != [GUARD] or ast.unparse(guards[0].body[0]) != "pcc_platform_abort()":
            raise ValueError(f"{name} admits a thread in another way")
    noting = {key for key, body in runtime.bodies.items() if any(
        isinstance(call, ast.Call) and runtime.exported[NOTE][0] in runtime.named(key[0], getattr(call.func, "id", ""))
        for call in ast.walk(body)
    )} - {runtime.exported[NOTE][0]}  # it may call itself: that is the same thread
    if {name for _, name in noting} != {"_track_shared"}:
        raise ValueError(f"objects are logged by {sorted(noting)}")
    for name, reads, known in (
        (LOG, READS_LOG, {runtime.exported[NOTE][0][1], runtime.exported["pcc_gc_young_log_thread_exit"][0][1]}),
        (IDENTITY, READS_IDENTITY, {"pcc_current_thread_id", EXIT}),
    ):
        if writers(runtime, name, reads) != known:
            raise ValueError(f"{name} is written by {sorted(writers(runtime, name, reads))}")
    found = events(runtime, runtime.exported[EXIT][0])
    if ("DropLog", False) not in found:
        raise ValueError("the exit can keep the young log")
    term = "Nil()"
    for name, _ in reversed(found):
        term = f"Cons({name}(), {term})"
    return HEADER.format(exit=term)


if __name__ == "__main__":
    sys.stdout.write(translate())
