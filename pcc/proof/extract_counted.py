"""Write what the runtime does with counted objects as checked definitions.

``python -m pcc.proof.extract_counted`` reads the slot walker, the allocator of
these objects and the switch of the collector thread, and prints
``pcc/proof/collector_counted_source.py``. A test repeats this, so the source
cannot change without its proofs being checked against the new text.

It is ``pcc.proof.extract`` with the operations of
``pcc.proof.collector_counted_memory``, and is trusted like it:

* a name whose two lowest bits the source tests is a ``Word``, not a number;
* a visitor is a function that already has its context;
* a factor that is read from memory in the product itself may be an address, as
  zero times it is zero;
* 32-bit globals and type tags hold numbers, and the flags of an object's
  header are the bits that ``HEADER_FLAGS`` says;
* a function that has cases for other objects ends in a ``Fault`` where these
  begin, so nothing can be proved about a run that goes there.
"""
from __future__ import annotations

import ast
import os
import re
import sys

from pcc.proof.extract import FLAG_BITS, FLAG_OPERATIONS, RUNTIME, SOURCES, Function, Unsupported, collector_module

#: (file, ((function, the test of the last statement that is translated or None), ...)), callees first
COUNTED = (
    ("freestanding_gc_described_layout.py", (
        ("_visit_counted_slots", None),
        ("pcc_gc_described_visit_slots_slice", "load_i64(descriptor, 0) == _COUNTED_VERSION"),
    )),
    ("freestanding_gc_object_slots.py", (
        ("pcc_gc_visit_object_slots_slice", "tag == abi_constant('object.type.described_layout')"),
        ("pcc_gc_visit_object_slots", None),
    )),
    ("freestanding_gc_cycle_incremental.py", (
        ("pcc_gc_cycle_full_worker_main", None), ("pcc_gc_cycle_full_set_concurrent", None),
        ("pcc_gc_cycle_full_end_concurrent", None),
    )),
    ("py_counted_objects.py", (("_prepare", None), ("pcc_rt_object_alloc", None), ("pcc_rt_object_free", None))),
)
CONSTANTS = "py_abi_constants.py"
#: Each header flag that these functions use, and its bit here.
HEADER_FLAGS = {"PY_FLAG_IMMORTAL": 0, "PY_FLAG_GC_TRACKED": 1, "PY_FLAG_GC_DEALLOCATING": 2}
#: Calls that change no word of the model: the statistics that pace collections, the choice of the collector, and a pause.
SILENT = ("pcc_gc_note_alloc", "pcc_gc_fix_backend", "pcc_platform_sleep_ns")
GATES = ("pcc_thread_safepoint", "pcc_thread_wait_poll", "pcc_gc_safepoint", "pcc_thread_safepoint_gate", "_join_barred_worker")
ANSWERS = {"pcc_allocator_object_publish_fresh": "publish", "pcc_gc_pointer_register": "register"}
EFFECTS = {"py_gc_track": "track", "py_gc_untrack": "untrack", "pcc_gc_free_object_memory": "free"}
VISITOR = "Fn[Memory, Ptr, Int, Out[Unit]]"
OTHER = "other_objects"  # the call that stands for the cases that are left out
LOADS_32 = ("load_i32", "atomic_load_i32")


class Counted(Function):
    given = "w, h"
    declared = "w: World, h: Host"

    def parameter(self, argument):
        if argument.arg == "visitor":
            return VISITOR
        return super().parameter(argument)

    def word_kind(self, name, value):
        if isinstance(value, ast.Call) and value.func.id == "load_i64" and name in self.masked:
            return "Word"
        return None

    def is_global(self, node):
        return isinstance(node, ast.Call) and node.func.id == "global_addr" or (
            isinstance(node, ast.Name) and node.id in self.symbols)

    def write(self):
        self.symbols = {  # names that are bound to the address of a global
            item.targets[0].id for item in self.node.body
            if isinstance(item, ast.Assign) and isinstance(item.value, ast.Call) and item.value.func.id == "global_addr"
        }
        super().write()

    def flags(self, value):
        bits = [False] * FLAG_BITS
        for name, bit in HEADER_FLAGS.items():
            flag = self.module.header[name]
            bits[bit], value = value & flag != 0, value & ~flag
        if value:
            raise Unsupported(self.node, f"the header flags {value}")
        return "Bits(" + ", ".join(map(str, bits)) + ")"

    def kind(self, node, env):
        if isinstance(node, ast.Call):
            name = node.func.id
            if name in LOADS_32:
                return "Int" if self.is_global(node.args[0]) else "Flags"
            if name in ("atomic_cas_i32", "_concurrent_batch", OTHER) or name in ANSWERS or name == "pcc_capi_visit_cext_object_slots_i64":
                return "Int"
        return super().kind(node, env)

    def number(self, node):
        return isinstance(node, ast.Call) and node.func.id in LOADS_32

    def value(self, node, env, kind, then):
        if kind == "Word" and isinstance(node, ast.Call) and node.func.id == "load_i64":
            t = self.temporary()
            return self.place(node.args[0], node.args[1], env, lambda p, o: (
                f"bind(load_word(m, {p}, {o}), lambda m: lambda {t}: {then(t)})"))
        return super().value(node, env, kind, then)

    def binary(self, node, env, kind, then):
        factor = node.right
        if kind == "Int" and isinstance(node.op, ast.Mult) and isinstance(factor, ast.Call) and factor.func.id == "load_i64":
            t = self.temporary()
            return self.value(node.left, env, kind, lambda n: self.place(factor.args[0], factor.args[1], env, lambda p, o: (
                f"bind(load_times(m, {n}, {p}, {o}), lambda m: lambda {t}: {then(t)})")))
        return super().binary(node, env, kind, then)

    def compare(self, node, env, then):
        left, operator, right = node.left, node.ops[0], self.literal(node.comparators[0])
        test = None
        if isinstance(left, ast.Name) and env.get(left.id) == "Word":
            test, name = "word_zero", left.id
        elif isinstance(left, ast.BinOp) and isinstance(left.op, ast.BitAnd) and isinstance(left.left, ast.Name) and (
            env.get(left.left.id) == "Word" and self.literal(left.right) == 3
        ):
            test, name = "word_plain", left.left.id
        if test:
            if right != 0 or type(operator) not in (ast.Eq, ast.NotEq):
                raise Unsupported(node, "this comparison of a word")
            return then(f"{test}({name})" if isinstance(operator, ast.Eq) else f"(not {test}({name}))")
        return super().compare(node, env, then)

    def call(self, node, env, then):
        name, args = node.func.id, node.args

        def pointer(action):
            return self.value(args[0], env, "Ptr", action)

        def at(action):
            return self.place(args[0], args[1], env, action)

        if name == "ptr_is_null" and isinstance(args[0], ast.Name) and env.get(args[0].id) == VISITOR:
            return then("False")
        if name == "call_void_ptr_i64_ptr":
            return self.value(args[1], env, "Ptr", lambda p: self.value(args[2], env, "Int", lambda role: (
                f"bind({args[0].id}(m)({p})({role}), lambda m: lambda _: {then('')})")))
        if name == "atomic_load_i32":
            t = self.temporary()
            return at(lambda p, o: f"bind(load_i32(m, {p}, {o}), lambda m: lambda {t}: {then(t)})")
        if name in ("store_i32", "atomic_store_i32") and (
            self.is_global(args[0]) or self.literal(args[1]) == self.module.constants.get("PYOBJECTHEADER_TYPE_TAG_OFFSET", 8)
        ):
            return at(lambda p, o: self.value(args[2], env, "Int", lambda v: (
                f"bind(store(m, {p}, {o}, Count({v})), lambda m: lambda _: {then('')})")))
        if name == "atomic_cas_i32":
            t = self.temporary()
            return at(lambda p, o: self.value(args[2], env, "Int", lambda old: self.value(args[3], env, "Int", lambda new: (
                f"bind(swap(m, {p}, {o}, {old}, {new}), lambda m: lambda {t}: {then(t)})"))))
        if name == "atomic_rmw_i32" and args[0].value == "or":
            return self.place(args[1], args[2], env, lambda p, o: self.value(args[3], env, "Flags", lambda more: (
                f"bind(set_flags(m, {p}, {o}, {more}), lambda m: lambda _: {then('')})")))
        if name in GATES:
            return f"bind(gate(h, m), lambda m: lambda _: {then('')})"
        if name in SILENT:
            return then("Tt()")
        if name == "_concurrent_batch":
            t = self.temporary()
            return f"bind(h.batch(m), lambda m: lambda {t}: {then(t)})"
        if name == "_stop":
            return f"bind(h.stop(m), lambda m: lambda _: {then('')})"
        if name == "pcc_allocator_alloc_object":
            t = self.temporary()
            return self.value(args[0], env, "Int", lambda size: f"bind(malloc(w, m, {size}), lambda m: lambda {t}: {then(t)})")
        if name == "memset" and self.literal(args[1]) == 0:
            return pointer(lambda p: self.value(args[2], env, "Int", lambda size: (
                f"bind(zero(m, {p}, {size}), lambda m: lambda _: {then('')})")))
        if name in ANSWERS:
            return pointer(lambda p: then(f"h.{ANSWERS[name]}({p})"))
        if name in EFFECTS:
            return pointer(lambda p: f"bind({EFFECTS[name]}(m, {p}), lambda m: lambda _: {then('')})")
        if name in (OTHER, "pcc_capi_visit_cext_object_slots_i64"):
            return "Fault()"
        return super().call(node, env, then)


def upto(function, test):
    """Leave out what follows the ``if`` with this test."""
    for index, item in enumerate(function.body):
        if isinstance(item, ast.If) and ast.unparse(item.test) == test:
            function.body[index + 1:] = ast.parse(f"return {OTHER}()").body
            return
    raise Unsupported(function, f"no test {test}")


HEADER = '''"""What the runtime does with counted objects, translated from its source.

Written by ``python -m pcc.proof.extract_counted``. Do not edit: change
{files} and write it again.

The names of the first globals are in ``collector_source.py``.
{symbols}

The bits of an object's header: {bits}.

These calls are taken to change nothing here: {silent}.
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import (
    Host, gate, load_times, load_word, set_flags, swap, track, untrack, word_plain, word_zero, zero,
)
from pcc.proof.integer import int_add, int_eq, int_le, int_lt, int_mul, int_sub
from pcc.proof.memory import (
    Bits, Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, Unfinished, World, bind, carve, flags_and, flags_zero, free, is_null,
    is_tagged, item, load_i32, load_i64, load_number, load_ptr, malloc, store,
)
from pcc.proof.prelude import And, Both, Tt, Unit
from pcc.proof.runtime import Fn, Int, Nat, nonneg


'''


def translate(root=RUNTIME):
    module = collector_module()
    for name, functions in SOURCES:
        module.read(os.path.join(RUNTIME, name), functions)
    module.functions, module.exported, module.lines, numbered = {}, {}, [], len(module.globals)
    module.parse(os.path.join(RUNTIME, CONSTANTS))
    shared = module.constants
    module.header = {name: shared[name] for name in HEADER_FLAGS}
    for name, functions in COUNTED:
        found = module.parse(os.path.join(root, name))
        module.constants = {**shared, **module.constants}
        for function, test in functions:
            if test:
                upto(found[function], test)
            Counted(module, found[function]).write()
    symbols = "\n".join(f"``Global({number})`` is ``{name}``." for name, number in module.globals.items() if number >= numbered)
    return HEADER.format(
        files=" or\n".join(f"``{name}``" for name, _ in COUNTED), symbols=symbols,
        bits=", ".join(f"b{bit} is ``{name}``" for name, bit in HEADER_FLAGS.items()),
        silent=", ".join(f"``{name}``" for name in SILENT),
    ) + "\n\n".join(module.lines)


if __name__ == "__main__":
    sys.stdout.write(translate())
