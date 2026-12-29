"""Translate the actual nonterminal V1 root-clear/decref call chain.

The generic extractor's abstract release is not used. The root-store gate,
actual store, checked decref tail, probe getter and pthread refcount subtract
are translated. Non-selected CAS/retry, debug/slow, terminal and unmanaged
paths are Fault when reached. The modeled acq_rel subtract is one old/new
word operation under stable bounded count/no competing mutation premises;
this does not prove memory order, terminal disposal, or a Go caller ABI.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract, extract_lone_death, extract_lone_store
from pcc.proof.extract_described_copy import CopyFunction, CONSTANTS, ABI, KERNEL, OBJECTS, functions
from pcc.proof.extract_root_transfer import expression, normalized, validate_bindings
from pcc.proof.ways import ended_with, without


OUTSIDE = {
    "py_incref": "Unit",
    "_pcc_gc_store_root_slow": "Unit",
    "_ptr_can_have_header": "Bool",
    "_note_unmanaged_refcount_op": "Unit",
    "_untracked_task_object_is_known": "Int",
    "pcc_capi_is_cext_type_tag": "Int",
    "pcc_diagnostics_runtime_log_event_code": "Unit",
    "_py_decref_prepare": "Unit",
    "_py_decref_finish": "Unit",
    "_py_decref_finish_values": "Unit",
    "atomic_cas_i64": "Int",
    "atomic_rmw_i32": "Int",
    "_unmodeled_decref_retry": "Unit",
    "_defer_collector_last_owner": "Int",
}


class DropFunction(CopyFunction):
    def kind(self, node, env):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name == "i64":
                return "Int"
            if name in OUTSIDE:
                return OUTSIDE[name]
        return super().kind(node, env)

    def value(self, node, env, kind, then):
        # The actual int gate returns a Python boolean. Its only caller tests
        # != 0; retain the real short-circuit evaluation and numeric result.
        if kind == "Int" and isinstance(node, (ast.BoolOp, ast.Compare)):
            return super().value(node, env, "Bool", lambda v: then(
                f"(nonneg(1) if {v} else nonneg(0))"))
        return super().value(node, env, kind, then)

    def block(self, body, env, end):
        # The checked tail's non-positive/terminal branch allocates a prepare
        # record. It is not a modeled nonterminal execution.
        if body and isinstance(body[0], ast.Assign) and isinstance(body[0].value, ast.Call):
            if isinstance(body[0].value.func, ast.Name) and body[0].value.func.id == "stack_alloc":
                return "Fault()"
        return super().block(body, env, end)

    def call(self, node, env, then):
        name, args = node.func.id, node.args
        if name in OUTSIDE:
            return "Fault()"
        if name == "i64":
            if len(args) != 1:
                raise extract.Unsupported(node, "unsupported signed word cast")
            return self.value(args[0], env, "Int", then)
        if name == "py_decref":
            # Do not let the generic COUNTED dispatch replace this actual
            # checked refcount implementation by an abstract release.
            target, (kinds, result, needs_fuel) = self.callee(name)
            return self.arguments(args, kinds, env, [], lambda texts:
                self.called(target, needs_fuel, result, texts, then))
        if name == "atomic_rmw_i64":
            if self.node.name != "pcc_refcount_decref":
                # The root-store's new-value retain path is unreachable when
                # its argument is null. It has no success in this projection.
                return "Fault()"
            if (len(args) != 5 or ast.literal_eval(args[0]) != "sub"
                    or self.literal(args[2]) != 0 or self.literal(args[3]) != 1
                    or ast.literal_eval(args[4]) != "acq_rel"):
                raise extract.Unsupported(node, "unsupported refcount subtract operation/order")
            t = self.temporary()
            return self.value(args[1], env, "Ptr", lambda p:
                f"bind(acq_rel_sub_one_old(m, {p}), lambda m: lambda {t}: {then(t)})")
        return super().call(node, env, then)


def typed(node, exported, result, argc):
    if len(node.args.args) != argc or any((node.args.posonlyargs, node.args.kwonlyargs,
            node.args.vararg, node.args.kwarg, node.args.defaults)):
        raise ValueError("unsupported described drop helper signature: " + node.name)
    if [normalized(d) for d in node.decorator_list] != (
            [expression(f"c_abi_export({node.name!r})")] if exported else []):
        raise ValueError("unsupported described drop helper export: " + node.name)
    if node.returns is None or normalized(node.returns) != expression(result):
        raise ValueError("unsupported described drop helper result: " + node.name)
    if any(a.annotation is not None for a in node.args.args):
        raise ValueError("unsupported described drop parameter annotation: " + node.name)
    if result == "int":
        node.returns = ast.Name(id="i64", ctx=ast.Load())
    for statement in ast.walk(node):
        if isinstance(statement, ast.AnnAssign) and isinstance(statement.annotation, ast.Name):
            if statement.annotation.id == "int":
                statement.annotation = ast.Name(id="i64", ctx=ast.Load())
    if ast.get_docstring(node) is not None:
        node.body = node.body[1:]
    return node


def root_order(node):
    """Structural source positions, not a post-memory inference of ordering.

    The actual fast branch has one direct unconditional slot store and one
    checked old-value decref in its direct old-value guard. Null new value
    and tag35 make those the selected operations in the memory theorem.
    Reordering their source statements changes this independent projection.
    """
    expected_gate = expression("_gc0_owner_fast_path() != 0")
    gates = [s for s in node.body if isinstance(s, ast.If)
             and normalized(s.test) == expected_gate]
    if len(gates) != 1 or gates[0].orelse:
        raise ValueError("unsupported described drop fast gate structure")
    fast = gates[0].body
    clear_node = normalized(ast.parse("store_ptr(slot, 0, value)").body[0])
    release_node = normalized(ast.parse("py_decref(fast_old)").body[0])
    clears = [i for i, s in enumerate(fast) if normalized(s) == clear_node]
    releases = [i for i, s in enumerate(fast) if isinstance(s, ast.If)
                and normalized(s.test) == expression(
                    "is_tagged_int(fast_old) == 0 and ptr_is_null(fast_old) == 0")
                and sum(normalized(t) == release_node for t in s.body) == 1]
    if len(clears) != 1 or len(releases) != 1 or sum(
            normalized(t) == clear_node for t in ast.walk(gates[0])) != 1 or sum(
            normalized(t) == release_node for t in ast.walk(gates[0])) != 1:
        raise ValueError("unsupported described drop clear/release source shape")
    # The selected body is a load, equal-value refusal, non-null new-value
    # branch (untaken for this theorem), the two ordered operations, return.
    # Reject additional statements/alias stores instead of relying only on
    # a mutually cancelling final-memory result. Only the relative order of
    # clear and release is left to the independently checked theorem.
    normalized_stmt = lambda text: normalized(ast.parse(text).body[0])
    old = fast[releases[0]]
    if (len(fast) != 6 or set((clears[0], releases[0])) != {3, 4}
            or normalized(fast[0]) != normalized_stmt("fast_old = load_ptr(slot, 0)")
            or normalized(fast[1]) != normalized_stmt("if ptr_eq(fast_old, value) != 0: return")
            or not isinstance(fast[2], ast.If) or fast[2].orelse
            or normalized(fast[2].test) != expression(
                "is_tagged_int(value) == 0 and ptr_is_null(value) == 0")
            or normalized(fast[-1]) != normalized_stmt("return")
            or old.orelse or len(old.body) != 3
            or normalized(old.body[0]) != normalized_stmt(
                "old_tag: int = load_i32(fast_old, PYOBJECTHEADER_TYPE_TAG_OFFSET)")
            or not isinstance(old.body[1], ast.If)
            or normalized(old.body[2]) != release_node):
        raise ValueError("unsupported described drop selected statement structure")
    return clears[0], releases[0]


def project_retry(node):
    """The inline ordinary-tag CAS loop is explicitly out of scope."""
    loops = [n for n in ast.walk(node) if isinstance(n, ast.While)]
    if len(loops) != 1:
        raise ValueError("unsupported described drop retry projection")
    class OutsideRetry(ast.NodeTransformer):
        def visit_While(self, loop):
            return ast.copy_location(ast.Expr(ast.Call(
                ast.Name("_unmodeled_decref_retry", ast.Load()), [], [])), loop)
    return OutsideRetry().visit(node)


def translate(objects=OBJECTS, kernel=KERNEL, abi=ABI):
    obj = ast.parse(Path(objects).read_text())
    ker = ast.parse(Path(kernel).read_text())
    constants = ast.parse(Path(abi).read_text())
    selected = (
        "_refcount_provenance_probe_enabled", "_py_decref_checked_tail",
        "py_decref", "_gc0_owner_fast_path", "pcc_gc_store_root", "_pcc_gc_store_root_counted",
    )
    primitives = (
        "atomic_rmw_i64", "atomic_load_i64", "atomic_cas_i64",
        "atomic_rmw_i32", "load_i64", "load_i32", "load_ptr",
        "store_ptr", "store_i64", "global_addr", "is_tagged_int",
        "ptr_eq", "ptr_is_null", "null", "stack_alloc",
    )
    expected = {name: ("pcc.unsafe", name) for name in primitives}
    expected.update({name: ("pcc.runtime.py.py_abi_constants", name) for name in CONSTANTS})
    expected.update({name: ("function", name) for name in selected})
    expected["pcc_refcount_decref"] = ("other", "pcc_refcount_decref")
    expected["i64"] = ("pcc", "i64")
    expected.update({name: ("pcc.extern", name)
                     for name in ("extern", "c_ptr", "c_int64", "c_abi_export")})
    validate_bindings(obj, expected)
    binding = ast.parse(
        'pcc_refcount_decref = extern("pcc_refcount_decref", (c_ptr,), c_int64)'
    ).body[0]
    if sum(normalized(n) == normalized(binding) for n in obj.body) != 1:
        raise ValueError("unsupported described drop refcount extern")
    validate_bindings(ker, {
        "ptr_is_null": ("pcc.unsafe", "ptr_is_null"),
        "atomic_rmw_i64": ("pcc.unsafe", "atomic_rmw_i64"),
        "c_abi_export": ("pcc.extern", "c_abi_export"),
        "pcc_refcount_decref": ("function", "pcc_refcount_decref"),
    })
    validate_bindings(constants, {name: ("other", name) for name in CONSTANTS})
    values = {}
    for name in CONSTANTS:
        matches = [n.value for n in constants.body if isinstance(n, ast.Assign)
                   and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                   and n.targets[0].id == name]
        if len(matches) != 1 or not isinstance(matches[0], ast.Constant) or type(matches[0].value) is not int:
            raise ValueError("unsupported described drop ABI constant: " + name)
        values[name] = matches[0].value
    objs, kernels = functions(obj), functions(ker)
    originals = [kernels["pcc_refcount_decref"]] + [objs[name] for name in selected]
    fingerprints = [f"{n.name}: {hashlib.sha256(normalized(n).encode()).hexdigest()}"
                    for n in originals]
    # The short way of the only thread is not for the tag of a described object.
    objs["_py_decref_checked_tail"] = without(objs["_py_decref_checked_tail"], extract_lone_death.LAST)
    # Those of a drop and of a store do what follows them: lone_store.py.
    objs["py_decref"] = without(objs["py_decref"], extract_lone_store.SHORT_DROP)
    objs["pcc_gc_store_root"] = ended_with(
        without(objs["pcc_gc_store_root"], extract_lone_store.SHORT_ROOT), objs["_pcc_gc_store_root_counted"],
    )
    clear_position, release_position = root_order(objs["pcc_gc_store_root"])
    nodes = [
        typed(kernels["pcc_refcount_decref"], True, "int", 1),
        typed(objs["_refcount_provenance_probe_enabled"], False, "int", 0),
        typed(objs["_py_decref_checked_tail"], False, "None", 1),
        project_retry(typed(objs["py_decref"], True, "None", 1)),
        typed(objs["_gc0_owner_fast_path"], False, "int", 0),
        typed(objs["pcc_gc_store_root"], True, "None", 2),
    ]
    module = extract.Module()
    module.constants = values
    for node in nodes:
        DropFunction(module, node).write()
    globals_text = "".join(f"\nGlobal({number}) is {name}." for name, number in module.globals.items())
    header = '''"""Actual described private-root nonterminal drop, generated by extract_described_drop.

Selected complete source AST fingerprints (before projection), ABI words and
global identities. Unknown helper/loop paths are Fault, including terminal
disposal. Stable nonnegative signed64 word semantics only, not atomicity/order
proof. The clear and release positions are independently from actual source.
''' + "\n".join(fingerprints) + "\n" + "\n".join(
        f"{name} = {value}" for name, value in values.items()) + globals_text + '''
"""
from __future__ import annotations

from pcc.proof.memory import (Bits, Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, World, bind, flags_and, flags_zero, is_null, is_tagged, load_i32, load_i64, load_number, load_ptr, same_ptr, store)
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


def acq_rel_sub_one_old(m: Memory, p: Ptr) -> Out[Int]:
    return bind(load_i64(m, p, 0), lambda m: lambda old: (
        bind(store(m, p, 0, Count(old - nonneg(1))), lambda m: lambda _: Done(m, old))
        if nonneg(1) <= old and old <= nonneg(9223372036854775807) else Fault()))


''' + f'def clear_position() -> Nat:\n    return {clear_position}\n\n\ndef release_position() -> Nat:\n    return {release_position}\n\n\n'
    return header + "\n\n".join(module.lines)


if __name__ == "__main__":
    sys.stdout.write(translate())
