"""Write functions of the runtime's own source as checked definitions.

``python -m pcc.proof.extract`` reads the collector's source and prints
``pcc/proof/collector_source.py``, and with the argument ``disposal`` it prints
``pcc/proof/collector_disposal_source.py``, with ``groups``
``pcc/proof/collector_groups_source.py`` and with ``transfers``
``pcc/proof/transfer_source.py``. A test repeats this, so the source cannot
change without its proofs being checked against the new text.

This translator is trusted, so it is small and refuses what it does not know.
Each function becomes one expression over ``pcc.proof.memory``:

* a load, a store or a call is a ``bind``, in the order of the source;
* a loop becomes a function of its own that recurses on a bound, ``fuel``;
* a function that calls itself recurses on ``fuel`` as well;
* a local array is a block that ends when the function returns;
* a call to a function outside the translated set is a ``Fault``, so nothing
  can be proved about a run that reaches one.

The disposal of a batch is part of one long function that also stops the world
and calls the program's finalizers. Its loops are translated one by one. The
generated file shows what is left of that function, with a call in the place of
each loop, so a change between the loops is seen as well.
"""
from __future__ import annotations

import ast
import os
import re
import sys

from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS

FLAG_BITS = 7
RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")

#: (file, functions to translate, functions that stay outside), callees first
SOURCES = (
    ("freestanding_gc_cycle_slots.py", (
        "_in_collection", "pcc_gc_cycle_subtract_slot", "pcc_gc_cycle_visit_subtract",
        "pcc_gc_cycle_mark_slot", "pcc_gc_cycle_mark_reachable",
    )),
    ("freestanding_gc_cycle_collector.py", (
        "_subset_node", "_mapped_root_count", "_mark_root_slot", "_mark_root_slots", "_visit_mapped_root_slots",
        "_visit_scheduler_root_slots",
    )),
    ("freestanding_gc_mapped_roots.py", (
        "pcc_gc_visit_mapped_root_slots", "pcc_gc_visit_one_native_root_frame", "pcc_gc_visit_native_root_frames",
    )),
    ("freestanding_gc_cycle_collector.py", (
        "_mark_runtime_roots", "_recheck_batch", "_recompute_subset", "_recompute_reachability",
    )),
)
#: Functions that stay outside, with their result types. The verdict reaches none of
#: them: ``mark_slot`` starts a pass of its own only for a null context.
OUTSIDE = {
    "pcc_gc_cycle_mark_reachable": "Unit", "pcc_gc_cycle_full_mark": "Unit",
    "pcc_stop_the_world": "Int", "pcc_resume_world": "Int", "pcc_platform_abort": "Unit",
}

#: The functions that the disposal loops call.
DISPOSAL = (
    ("freestanding_gc_cycle_slots.py", ("pcc_gc_cycle_is_unreachable",)),
    ("freestanding_gc_sweep_slots.py", ("pcc_gc_cycle_clear_slot", "pcc_gc_cycle_clear_referents")),
)
#: (header, the text of the first statement, the number of statements, the result), in the order of the source
LOOPS_OF = ("freestanding_gc_cycle_collector.py", "_collect", (
    ("collect_select(tracked: i64, unreachable) -> i64", "count: i64 = 0", 2, "count"),
    ("collect_flag(count: i64, unreachable) -> None", "i: i64 = 0", 2, None),
    ("collect_hold(count: i64, unreachable) -> i64", "user_code: i64 = 0", 4, "user_code"),
    ("collect_rearm(count: i64, unreachable) -> None", "i = 0", 2, None),
    ("collect_clear(count: i64, unreachable) -> None", "i: i64 = 0", 2, None),
    ("collect_free(i: i64, count: i64, unreachable, collected: i64, survivors) -> pair", "survivor_count: i64 = 0", 2,
     "(collected, survivor_count)"),
    ("collect_drain(collected: i64, unreachable) -> None", "i = 0", 2, None),
    ("collect_release(survivor_count: i64, survivors) -> None", "i = 0", 2, None),
))
#: The header decision is checked separately in collector_instance.py.
INSTANCE_GATE = (
    "finalized == 0 and weak_callbacks == 0 and (tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START "
    "and tag < PY_TYPE_CEXT_TAG_BASE and (tag != PY_TYPE_VALUEBOX))) "
    "and (flags == 0 or flags == atomic_load_i32(global_addr('pcc_gc_tracking_young_bit'), 0, 'acquire')) "
    "and (load_i32(global_addr('pcc_class_del_defined_count'), 0) == 0)"
)
#: Statements of these loops that the translation leaves out: the tracking and
#: deallocation bits in the object's own header, which no loop reads, and a poll
#: for a stop after the world runs again.
TERMINAL_HEADER = (
    "flags: i64 = load_i32(obj, 12) & ~PY_FLAG_GC_TRACKED",
    "tag: i64 = load_i32(obj, 8)",
    "if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or (tag == PY_TYPE_SET) or (tag == PY_TYPE_DESCRIBED_LAYOUT):"
    "\n    flags = flags | PY_FLAG_GC_DEALLOCATING"
    f"\nelif {INSTANCE_GATE}:\n    flags = flags | PY_FLAG_GC_DEALLOCATING",
    "store_i32(obj, 12, flags)",
)
CEXT_MARKER = (
    "if load_i32(node, 16) & _SUBSET_REACHABLE == 0:\n"
    "    extension_obj = load_ptr(node, 0)\n"
    "    extension_tag: i64 = load_i32(extension_obj, 8)\n"
    "    if extension_tag == abi_constant('object.type.thread') or (extension_tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(extension_tag) != 0):\n"
    "        _mark_cext_survivor(cext_pending, count + 1, survivor_count)"
)
LEFT_OUT = (
    *TERMINAL_HEADER, CEXT_MARKER,
    # Pure scalar roster hint, separately bound by managed_buffer_retirement.
    "managed_buffers: i64 = 0",
    "if load_i32(obj, 8) == abi_constant('object.type.managed_buffer'):\n    managed_buffers = 1",
    "if i & _RETIRED_NODE_POLL_INTERVAL - 1 == 0:\n    pcc_thread_safepoint()",
)
#: Calls that change no word of the model: weak references, the lengths and hash
#: words that a container keeps beside its reference slots, and the list and the
#: index of nodes, which these loops no longer read.
SILENT = (
    "py_weakref_invalidate", "pcc_gc_clear_container_metadata", "pcc_gc_default_unlink_tracked_node", "py_gc_index_remove",
    "pcc_gc_note_object_freeing",
)
COUNTED = {"py_incref": "retain", "py_decref": "release"}
PENDING = {"py_user_del_pending": 0, "pcc_capi_cext_finalize_pending": 1}

#: How the full collection joins the garbage that references connect.
GROUPS = ("freestanding_gc_cycle_incremental.py", ("_group_root", "_group_join"))

#: How a program's own operations move a reference without counting it.
TRANSFERS = (
    ("py_set.py", ("_set_call_bump_version", "_set_take_entry_locked")),
    ("py_obj_ops_compare.py", ("_sorted_key_moved",)),
)
#: Where the runtime's sources take the offsets of object fields from.
OFFSETS = "py_abi_constants"

PAIR = "And[Int, Int]"
LOADS = {"load_i64": "Int", "load_i32": "Flags", "load_ptr": "Ptr"}
CELLS = {"store_i64": ("Count", "Int"), "store_i32": ("State", "Flags"), "store_ptr": ("Link", "Ptr")}
ANNOTATIONS = {"i64": "Int", "int": "Int", "c_ptr": "Ptr", "pair": PAIR}
COMPARE = {ast.Eq: "==", ast.Lt: "<", ast.LtE: "<="}
RESERVED = re.compile(r"m|w|fuel|slot|_|t\d+")  # names that the translation binds itself
TAKEN = {"item"}  # a name that the generated module imports
VISITOR = "slot"  # bound around a visitor's call, and also the name of its parameter
FLAG_OPERATIONS = {ast.BitAnd: "flags_and", ast.BitOr: "flags_or"}


class Unsupported(Exception):
    def __init__(self, node, what):
        super().__init__(f"line {getattr(node, 'lineno', 0)}: {what}")


def flags(value):
    bits = [bool(value >> i & 1) for i in range(FLAG_BITS)]
    if value != sum(bit << i for i, bit in enumerate(bits)):
        raise ValueError(f"{value} has a flag that the model does not have")
    return "Bits(" + ", ".join(map(str, bits)) + ")"


def named(node):
    """The function that ``node`` may name, by itself or for ``function_addr``."""
    if isinstance(node, ast.Name):
        return node.id
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def always_returns(body):
    last = body[-1] if body else None
    return isinstance(last, ast.Return) or (
        isinstance(last, ast.If) and always_returns(last.body) and always_returns(last.orelse)
    )


def returns(body):
    return any(isinstance(node, ast.Return) for item in body for node in ast.walk(item))


def assigned(body):
    """Names that ``body`` binds, in order."""
    names = []
    for item in body:
        for node in ast.walk(item):
            target = None
            if isinstance(node, ast.Assign):
                (target,) = node.targets
            elif isinstance(node, ast.AnnAssign):
                target = node.target
            if target is not None and target.id not in names:
                names.append(target.id)
    return names


def reads(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def live(body):
    """Names whose value before ``body`` it may read."""
    needed = set()
    for item in reversed(body):
        if isinstance(item, (ast.Assign, ast.AnnAssign)):
            needed = needed - set(assigned([item])) | reads(item.value)
        elif isinstance(item, ast.If):
            needed = reads(item.test) | (live(item.body) | needed) | (live(item.orelse) | needed)
        elif isinstance(item, ast.While):
            needed = needed | reads(item.test) | live(item.body)
        else:
            needed = needed | reads(item)
    return needed


def numbers(tree):
    """The names that a module sets to a whole number."""
    return {
        target.id: item.value.value
        for item in tree.body if isinstance(item, (ast.Assign, ast.AnnAssign))
        for target in (item.targets if isinstance(item, ast.Assign) else [item.target])
        if isinstance(target, ast.Name) and isinstance(item.value, ast.Constant) and type(item.value.value) is int
    }


def offsets(names):
    with open(os.path.join(RUNTIME, f"{OFFSETS}.py"), encoding="utf-8") as handle:
        known = numbers(ast.parse(handle.read(), OFFSETS))
    return [(one.asname or one.name, known[one.name]) for one in names if one.name in known]


def slot_mode_functions(found):
    """Project the explicit mode-zero path, not the value-only discovery pass.

    Value helpers are inlined from the actual source; the dispatcher is
    restricted to its exact mode-zero branch. The separate C extension
    clear-scope extractor binds the mode transitions and callback boundary.
    """
    dispatch = found["_readonly_edges"]
    expected = ast.parse("def f(o, slot_visitor, value_visitor, context):\n"
                         "    if load_i32(global_addr('pcc_gc0_cext_edge_mode'), 0) != 0:\n"
                         "        handled: i64 = pcc_gc_visit_object_readonly_edges(o, slot_visitor, value_visitor, context)\n"
                         "        if handled == 2:\n"
                         "            store_i32(global_addr('pcc_gc0_cext_edge_seen'), 0, 1)\n"
                         "    else:\n"
                         "        pcc_gc_visit_object_slots(o, slot_visitor, context)").body[0]
    if ast.dump(ast.Module(body=dispatch.body, type_ignores=[])) != ast.dump(ast.Module(body=expected.body, type_ignores=[])):
        raise Unsupported(dispatch, "changed read-only edge dispatcher")
    for action in ("subtract", "mark"):
        wrapper = found[f"pcc_gc_cycle_{action}_slot"]
        helper = found[f"_{action}_value"]
        call = wrapper.body[-1]
        if ast.unparse(call) != f"_{action}_value(pcc_gc_load_ptr(null(), slot), context)":
            raise Unsupported(call, "changed slot-to-value adapter")
        if [a.arg for a in helper.args.args] != ["child", "context"]:
            raise Unsupported(helper, "changed value helper signature")
        wrapper.body[-1:] = [ast.parse("child = pcc_gc_load_ptr(null(), slot)").body[0], *helper.body]
    class SlotsOnly(ast.NodeTransformer):
        def visit_Call(self, node):
            if named(node.func) == "_readonly_edges":
                if len(node.args) != 4:
                    raise Unsupported(node, "changed readonly call arity")
                for action in ("subtract", "mark"):
                    slot = f"pcc_gc_cycle_{action}_slot"
                    value = f"pcc_gc_cycle_{action}_value"
                    if ast.unparse(node.args[1]) == f"function_addr({slot!r})" and ast.unparse(node.args[2]) == f"function_addr({value!r})":
                        return ast.copy_location(ast.Call(ast.Name("pcc_gc_visit_object_slots", ast.Load()),
                            [node.args[0], ast.Name(slot, ast.Load()), node.args[3]], []), node)
                raise Unsupported(node, "changed readonly visitor")
            return self.generic_visit(node)
    for name in ("pcc_gc_cycle_subtract_slot", "pcc_gc_cycle_visit_subtract",
                 "pcc_gc_cycle_mark_slot", "pcc_gc_cycle_mark_reachable"):
        SlotsOnly().visit(found[name])
    return found


class Module:
    """The constants of one source file and the functions written so far."""

    def __init__(self, retired=()):
        self.globals = {}  # symbol -> its number
        self.retired = retired  # numbers that name nothing: the proofs keep the others
        self.functions = {}  # name -> (parameter types, result type, needs fuel)
        self.exported = {}  # the name other files call -> the name here
        self.lines = []
        self.constants = {}

    def parse(self, path):
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), path)
        self.constants = {
            name: value for item in tree.body
            if isinstance(item, ast.ImportFrom) and item.module == f"pcc.runtime.py.{OFFSETS}"
            for name, value in offsets(item.names)
        }
        self.constants.update(numbers(tree))
        found = {item.name: item for item in tree.body if isinstance(item, ast.FunctionDef)}
        if os.path.basename(path) == "freestanding_gc_cycle_slots.py":
            return slot_mode_functions(found)
        return found

    def read(self, path, names):
        found = self.parse(path)
        for name in names:
            Function(self, found[name]).write()

    def symbol(self, name):
        if name not in self.globals and len(self.globals) in self.retired:
            self.globals["unused_word"] = len(self.globals)
        return f"Global({self.globals.setdefault(name, len(self.globals))})"


def blocks(body):
    """The statement lists within ``body``, outer ones first and in order."""
    yield body
    for item in body:
        if isinstance(item, ast.If):
            yield from blocks(item.body)
            yield from blocks(item.orelse)


class Omit(ast.NodeTransformer):
    """Drop the statements of ``LEFT_OUT``, and remember which were seen."""

    def __init__(self):
        self.seen = set()

    def generic_visit(self, node):
        # The actual release always decrefs the original counted hold. The
        # private marker and terminal completion count are separate source-
        # bound effects; they do not change the reference-count projection.
        if isinstance(node, ast.Assign) and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                                                and c.func.id == "_release_survivor" for c in ast.walk(node)):
            if ast.unparse(node) != "collected = collected + _release_survivor(load_ptr(survivors, i * 8), cext_marks, i)":
                raise Unsupported(node, "changed deferred release")
            return ast.copy_location(ast.parse("py_decref(load_ptr(survivors, i * 8))").body[0], node)
        if isinstance(node, ast.stmt) and (text := ast.unparse(node)) in LEFT_OUT:
            if text in self.seen:
                raise Unsupported(node, "repeated omitted statement")
            self.seen.add(text)
            return None
        return super().generic_visit(node)


def check_header(loop):
    """The header belongs to the object just unlinked, before its first free note."""
    prefix = (
        "obj = load_ptr(node, 0)", "pcc_gc_default_unlink_tracked_node(node)", "py_gc_index_remove(obj)",
        *TERMINAL_HEADER, "store_i64(obj, 0, 0)",
    )
    if not isinstance(loop, ast.While) or len(loop.body) < 2:
        raise Unsupported(loop, "missing disposal loop")
    decision = loop.body[1]
    if not isinstance(decision, ast.If) or tuple(map(ast.unparse, decision.body[:len(prefix)])) != prefix:
        raise Unsupported(loop, "misplaced terminal header")


def cut(function, loops):
    """Take the listed runs of statements out of ``function``, each as a function of its own.

    A call takes the place of each run. A run may read only its parameters.
    """
    omit = Omit()
    places = sorted(
        ((item.lineno, body, item) for body in blocks(function.body) for item in body), key=lambda place: place[0]
    )
    names = {argument.arg for argument in function.args.args} | set(assigned(function.body))
    cuts, start = [], 0
    for header, first, count, result in loops:
        line, body, item = next(place for place in places if place[0] > start and ast.unparse(place[2]) == first)
        index = body.index(item)
        taken = body[index:index + count]
        start = taken[-1].end_lineno
        (one,) = ast.parse(f"def {header}: pass").body
        parameters = [argument.arg for argument in one.args.args]
        if one.name == "collect_free":
            check_header(taken[-1])
        kept = [part for statement in taken if (part := omit.visit(statement)) is not None]
        if live(kept) & names != set(parameters):
            raise Unsupported(item, f"{one.name} reads {sorted(live(kept) & names)}")
        one.body = kept + ([ast.parse(f"return {result}").body[0]] if result else [])
        call = f"{one.name}({', '.join(parameters)})"
        cuts.append((one, body, taken, ast.parse(f"{result} = {call}" if result else call).body))
    for _, body, taken, call in cuts:
        index = body.index(taken[0])
        body[index:index + len(taken)] = call
    if omit.seen != set(LEFT_OUT):
        raise Unsupported(function, "a statement to leave out is not there")
    return [one for one, *_ in cuts]


class Function:
    given = "w"  # what a translated function takes before the memory, and its declaration
    declared = "w: World"

    def __init__(self, module, node):
        self.module = module
        self.node = node
        self.name = node.name.lstrip("_")
        taken = TAKEN | ({VISITOR} & set(assigned(node.body)))
        for one in ast.walk(node):
            if isinstance(one, ast.Name) and one.id in taken:
                one.id += "_"
        self.recursive = any(isinstance(n, ast.Name) and n.id == node.name for n in ast.walk(node))
        self.fuel = self.recursive or any(isinstance(n, ast.While) for n in ast.walk(node)) or any(
            name and self.callee(name) and self.callee(name)[1][2]
            for name in map(named, ast.walk(node))
        )
        self.masked = {  # names whose bits the function looks at
            name.id for n in ast.walk(node) if isinstance(n, ast.BinOp) and type(n.op) in FLAG_OPERATIONS
            for name in (n.left, n.right) if isinstance(name, ast.Name)
        }
        self.loops = 0
        self.fresh = 0

    def callee(self, name):
        name = self.module.exported.get(name, name)
        entry = self.module.functions.get(name)
        return (name, entry) if entry else None

    def write(self):
        node = self.node
        env = {}
        for argument in node.args.args:
            env[argument.arg] = self.parameter(argument)
        returned = node.returns
        if isinstance(returned, ast.Constant) and returned.value is None:
            result = "Unit"
        elif isinstance(returned, ast.Name):
            result = ANNOTATIONS[returned.id]
        else:
            result = "Ptr"
        self.result = result
        body = [s for s in node.body if not (
            isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str)
        )]
        # The visitor binds ``slot`` and ``role`` around a call that passes none of its caller's.
        for name in [*assigned(body), *(v for v in env if v != "slot")]:
            if RESERVED.fullmatch(name):
                raise Unsupported(node, f"{name} is reserved")
        signature = (tuple(env.values()), result, self.fuel)
        if self.recursive:
            self.module.functions[self.name] = signature
            self.module.exported[node.name] = self.name
        text = self.block(body, dict(env), None)
        self.define(self.name, env, result, self.stepped(text) if self.recursive else f"    return {text}")
        self.module.functions[self.name] = signature
        self.module.exported[node.name] = self.name
        for decorator in node.decorator_list:
            self.module.exported[decorator.args[0].value] = self.name

    def parameter(self, argument):
        return ANNOTATIONS[argument.annotation.id] if argument.annotation is not None else "Ptr"

    def define(self, name, env, result, body):
        fuel = "fuel: Nat, " if self.fuel else ""
        parameters = "".join(f", {v}: {t}" for v, t in env.items())
        self.module.lines.append(f"def {name}({fuel}{self.declared}, m: Memory{parameters}) -> Out[{result}]:\n{body}\n")

    def stepped(self, text):
        return (
            f"    match fuel:\n        case 0:\n            return Unfinished()\n"
            f"        case _:\n            return {text}"
        )

    def fuel_for(self, target, needed):
        return "" if not needed else "fuel - 1, " if target == self.name else "fuel, "

    def temporary(self):
        self.fresh += 1
        return f"t{self.fresh}"

    # -- statements ----------------------------------------------------------

    def block(self, body, env, end):
        """``body`` as an ``Out``. ``end`` gives the text for falling off its end."""
        if not body:
            return end(env) if end else "Done(m, Tt())"
        first, rest = body[0], body[1:]
        if isinstance(first, ast.Return):
            if first.value is None:
                return "Done(m, Tt())"
            if isinstance(first.value, ast.Tuple):
                raise Unsupported(first, "two results that do not come from one loop")
            return self.value(first.value, env, self.result, lambda text: f"Done(m, {text})")
        if isinstance(first, ast.Assign) and isinstance(first.value, ast.Call) and first.value.func.id == "stack_alloc":
            return self.local_array(first, rest, env, end)
        if isinstance(first, (ast.Assign, ast.AnnAssign)):
            (name,) = assigned([first])
            kind = env.get(name) or (
                ANNOTATIONS[first.annotation.id] if isinstance(first, ast.AnnAssign) else None
            )
            if isinstance(first, ast.AnnAssign) and self.kind(first.value, env) == "Flags" and (
                name in self.masked or not self.number(first.value)
            ):
                kind = "Flags"
            kind = self.word_kind(name, first.value) or kind or self.kind(first.value, env) or (
                "Int" if self.literal(first.value) is not None else None)
            after = dict(env)
            after[name] = kind
            return self.value(first.value, env, kind, lambda text: (
                f"bind(Done(m, {text}), lambda m: lambda {name}: {self.block(rest, after, end)})"
            ))
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Call):
            return self.call(first.value, env, lambda _: self.block(rest, env, end))
        if isinstance(first, ast.If):
            return self.conditional(first, rest, env, end)
        if isinstance(first, ast.While):
            return self.loop(first, rest, env, end)
        raise Unsupported(first, type(first).__name__)

    def word_kind(self, name, value):
        """A kind that comes from how the function uses ``name``, or None."""
        return None

    def local_array(self, node, rest, env, end):
        """The rest of the function runs with the block, which then ends."""
        (name,) = assigned([node])
        if end is not None or name in env:
            raise Unsupported(node, "a local array below the top of a function")
        after = {**env, name: "Ptr"}
        t = self.temporary()
        return self.value(node.value.args[0], env, "Int", lambda size: (
            f"bind(carve(m, {size}), lambda m: lambda {name}: bind({self.block(rest, after, None)}, "
            f"lambda m: lambda {t}: bind(free(m, {name}), lambda m: lambda _: Done(m, {t}))))"
        ))

    def conditional(self, node, rest, env, end):
        def branches(test):
            if always_returns(node.body):
                return f"({self.block(node.body, env, None)} if {test} else {self.block(node.orelse + rest, env, end)})"
            if returns(node.body) or returns(node.orelse):
                return (
                    f"({self.block(node.body + rest, env, end)} if {test}"
                    f" else {self.block(node.orelse + rest, env, end)})"
                )
            changed = [v for v in assigned(node.body + node.orelse) if v in env and v in self.wanted(rest, end)]
            if len(changed) > 1:
                return (
                    f"({self.block(node.body + rest, env, end)} if {test}"
                    f" else {self.block(node.orelse + rest, env, end)})"
                )
            name = changed[0] if changed else "_"

            def leave(_):
                return f"Done(m, {name if changed else 'Tt()'})"

            leave.needs = set(changed)
            yes, no = self.block(node.body, env, leave), self.block(node.orelse, env, leave)
            if yes == no == "Fault()":
                return yes
            joined = f"({yes} if {test} else {no})"
            return f"bind({joined}, lambda m: lambda {name}: {self.block(rest, env, end)})"

        return self.value(node.test, env, "Bool", branches)

    def wanted(self, rest, end):
        return live(rest) | (end.needs if hasattr(end, "needs") else set())

    def loop(self, node, rest, env, end):
        if returns(node.body) or node.orelse:
            raise Unsupported(node, "a loop with a return or an else")
        self.loops += 1
        name = f"{self.name}_loop{self.loops}"
        used = live([node])
        state = {v: t for v, t in env.items() if v in used}
        changed = [v for v in assigned(node.body) if v in env and v in self.wanted(rest, end)]
        both = f"({', '.join(sorted(changed))})"
        if len(changed) == 2 and env[changed[0]] == env[changed[1]] == "Int" and [ast.unparse(s) for s in rest] == [f"return {both}"]:
            kind, left = PAIR, f"Both({', '.join(sorted(changed))})"
        elif len(changed) == 2 and env[changed[0]] == env[changed[1]] == "Int":
            kind, left = "both", f"Both({', '.join(sorted(changed))})"
        elif len(changed) > 1:
            raise Unsupported(node, "a loop that leaves several names")
        else:
            kind, left = env[changed[0]] if changed else "Unit", changed[0] if changed else "Tt()"
        arguments = "".join(f", {v}" for v in state)

        def again(_):
            return f"{name}(fuel - 1, {self.given}, m{arguments})"

        again.needs = set(state)
        text = self.value(node.test, state, "Bool", lambda test: (
            f"({self.block(node.body, state, again)} if {test}"
            f" else Done(m, {left}))"
        ))
        self.define(name, state, PAIR if kind == "both" else kind, self.stepped(text))
        if kind == PAIR:
            t = self.temporary()
            return f"bind({name}(fuel, {self.given}, m{arguments}), lambda m: lambda {t}: Done(m, {t}))"
        if kind == "both":
            t, (a, b) = self.temporary(), sorted(changed)
            return (
                f"bind({name}(fuel, {self.given}, m{arguments}), lambda m: lambda {t}: bind(Done(m, {t}.left), lambda m: "
                f"lambda {a}: bind(Done(m, {t}.right), lambda m: lambda {b}: {self.block(rest, env, end)})))"
            )
        return (
            f"bind({name}(fuel, {self.given}, m{arguments}), lambda m: lambda {changed[0] if changed else '_'}: "
            f"{self.block(rest, env, end)})"
        )

    # -- expressions ---------------------------------------------------------

    def kind(self, node, env):
        """The type that an expression has by itself, or None for a literal."""
        if isinstance(node, ast.Name):
            return env.get(node.id)
        if isinstance(node, ast.BinOp):
            return self.kind(node.left, env) or self.kind(node.right, env)
        if isinstance(node, ast.UnaryOp):
            return "Bool" if isinstance(node.op, ast.Not) else self.kind(node.operand, env)
        if isinstance(node, (ast.Compare, ast.BoolOp)):
            return "Bool"
        if isinstance(node, ast.IfExp):
            return self.kind(node.body, env) or self.kind(node.orelse, env)
        if isinstance(node, ast.Call):
            name = node.func.id
            if name == "atomic_load_i32" and len(node.args) == 3 and ast.literal_eval(node.args[2]) == "acquire":
                return LOADS["load_i32"]
            if name in LOADS:
                return LOADS[name]
            if name in ("ptr_is_null", "ptr_eq", "is_tagged_int", "pcc_gc_cycle_direct_dispose_tag"):
                return "Bool"
            if self.callee(name):
                return self.callee(name)[1][1]
            if name in ("pcc_thread_owns_stopped_world", "pcc_gc_visit_object_slots") or name in PENDING:
                return "Int"
            return OUTSIDE.get(name, "Ptr")
        return None

    def flags(self, value):
        return flags(value)

    def number(self, node):
        """Whether ``node`` loads a 32-bit word by itself, which may then be a number.

        An atomic load of another order than ``call`` takes is left to it, so that it is refused there.
        """
        if not isinstance(node, ast.Call):
            return False
        return node.func.id == "load_i32" or (
            node.func.id == "atomic_load_i32" and len(node.args) == 3 and ast.literal_eval(node.args[2]) == "acquire")

    def literal(self, node):
        """The value of a constant expression, or None."""
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node, ast.Name):
            return self.module.constants.get(node.id)
        if isinstance(node, ast.Call) and node.func.id == "abi_constant":
            return ABI_CONSTANTS[node.args[0].value]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitOr, ast.Mult)):
            left, right = self.literal(node.left), self.literal(node.right)
            if left is None or right is None:
                return None
            return left | right if isinstance(node.op, ast.BitOr) else left * right
        return None

    def value(self, node, env, kind, then):
        """The text that computes ``node`` as a ``kind`` and goes on with ``then``."""
        number = self.literal(node) if not (isinstance(node, ast.Name) and node.id in env) else None
        if number is not None:
            if kind == "Int":
                return then(f"nonneg({number})")
            if kind == "Flags":
                return then(self.flags(number))
            raise Unsupported(node, f"a number as {kind}")
        if isinstance(node, ast.Name):
            if env.get(node.id) != kind:
                raise Unsupported(node, f"{node.id} is not {kind}")
            return then(node.id)
        if isinstance(node, ast.BinOp):
            return self.binary(node, env, kind, then)
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not) and kind == "Bool":
                return self.value(node.operand, env, "Bool", lambda a: then(f"(not {a})"))
            if isinstance(node.op, ast.USub) and kind == "Int" and self.literal(node.operand) is not None:
                return then(f"(nonneg(0) - nonneg({self.literal(node.operand)}))")
            if isinstance(node.op, ast.Invert) and kind == "Flags":
                return self.value(node.operand, env, "Flags", lambda a: then(f"flags_not({a})"))
        if isinstance(node, ast.Compare) and kind == "Bool":
            return self.compare(node, env, then)
        if isinstance(node, ast.BoolOp) and kind == "Bool":
            return self.logic(node.op, node.values, env, then)
        if isinstance(node, ast.IfExp):
            return self.value(node.test, env, "Bool", lambda test: self.pure(
                node.body, env, kind, lambda a: self.pure(
                    node.orelse, env, kind, lambda b: then(f"({a} if {test} else {b})"))))
        if isinstance(node, ast.Call):
            if kind == "Int" and self.number(node):
                t = self.temporary()
                return self.place(node.args[0], node.args[1], env, lambda p, o: (
                    f"bind(load_number(m, {p}, {o}), lambda m: lambda {t}: {then(t)})"))
            if self.kind(node, env) != kind:
                raise Unsupported(node, f"{node.func.id} is not {kind}")
            return self.call(node, env, then)
        raise Unsupported(node, f"{type(node).__name__} as {kind}")

    def pure(self, node, env, kind, then):
        """Like ``value``, for a place where nothing may run early."""
        if any(isinstance(n, ast.Call) for n in ast.walk(node)):
            raise Unsupported(node, "a call in a branch of an expression")
        return self.value(node, env, kind, then)

    def binary(self, node, env, kind, then):
        if kind == "Int" and type(node.op) in (ast.Add, ast.Sub, ast.Mult):
            sign = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}[type(node.op)]
            return self.value(node.left, env, kind, lambda a: self.value(
                node.right, env, kind, lambda b: then(f"({a} {sign} {b})")))
        if kind == "Flags" and type(node.op) in FLAG_OPERATIONS:
            name = FLAG_OPERATIONS[type(node.op)]
            return self.value(node.left, env, kind, lambda a: self.value(
                node.right, env, kind, lambda b: then(f"{name}({a}, {b})")))
        raise Unsupported(node, f"{type(node.op).__name__} on {kind}")

    def compare(self, node, env, then):
        if len(node.ops) != 1:
            raise Unsupported(node, "a chained comparison")
        operator, left, right = node.ops[0], node.left, node.comparators[0]
        kind = self.kind(left, env)
        zero = self.literal(right) == 0
        if self.number(left) and not zero and self.literal(right) is not None:
            kind = "Int"
        if kind in ("Bool", "Flags"):
            if not zero or not isinstance(operator, (ast.Eq, ast.NotEq)):
                raise Unsupported(node, f"this comparison of {kind}")
            is_zero = isinstance(operator, ast.Eq)
            if kind == "Bool":
                return self.value(left, env, kind, lambda a: then(f"(not {a})" if is_zero else a))
            return self.value(left, env, kind, lambda a: then(
                f"flags_zero({a})" if is_zero else f"(not flags_zero({a}))"))
        if kind != "Int":
            raise Unsupported(node, f"a comparison of {kind}")

        def text(a, b):
            if isinstance(operator, ast.Gt):
                return f"({b} < {a})"
            if isinstance(operator, ast.GtE):
                return f"({b} <= {a})"
            if isinstance(operator, ast.NotEq):
                return f"(not ({a} == {b}))"
            if type(operator) not in COMPARE:
                raise Unsupported(node, type(operator).__name__)
            return f"({a} {COMPARE[type(operator)]} {b})"

        return self.value(left, env, "Int", lambda a: self.value(
            right, env, "Int", lambda b: then(text(a, b))))

    def logic(self, operator, values, env, then):
        """Python evaluates the right operand only when the left one decides nothing."""
        first, rest = values[0], values[1:]
        if not rest:
            return self.value(first, env, "Bool", then)
        name = "or" if isinstance(operator, ast.Or) else "and"

        def joined(a):
            if not any(isinstance(n, ast.Call) and n.func.id not in ("ptr_is_null", "is_tagged_int")
                       for value in rest for n in ast.walk(value)):
                return self.logic(operator, rest, env, lambda b: then(f"({a} {name} {b})"))
            right = self.logic(operator, rest, env, lambda b: f"Done(m, {b})")
            pair = f"Done(m, True) if {a} else {right}" if name == "or" else f"{right} if {a} else Done(m, False)"
            t = self.temporary()
            return f"bind(({pair}), lambda m: lambda {t}: {then(t)})"

        return self.value(first, env, "Bool", joined)

    # -- calls ---------------------------------------------------------------

    def place(self, base, offset, env, then):
        """A pointer and an offset within what it points to."""
        number = self.literal(offset)
        if number is not None:
            return self.value(base, env, "Ptr", lambda p: then(p, str(number)))
        return self.value(base, env, "Ptr", lambda p: self.value(
            offset, env, "Int", lambda o: then(f"item({p}, {o})", "0")))

    def call(self, node, env, then):
        name, args = node.func.id, node.args
        # In an exclusive snapshot, an acquire load has the same word
        # projection; the source admission proof establishes synchronization.
        if name == "atomic_load_i32" and len(args) == 3 and ast.literal_eval(args[2]) == "acquire":
            name, args = "load_i32", args[:2]
        if name in LOADS:
            t = self.temporary()
            return self.place(args[0], args[1], env, lambda p, o: (
                f"bind({name}(m, {p}, {o}), lambda m: lambda {t}: {then(t)})"))
        if name in ("atomic_store_i64", "atomic_store_ptr") and ast.literal_eval(args[3]) == "release":
            # Another thread reads it later. The words are those of a plain store.
            name, args = name.removeprefix("atomic_"), args[:3]
        if name in CELLS:
            cell, kind = CELLS[name]
            if name == "store_i32" and self.kind(args[2], env) == "Int":
                cell, kind = CELLS["store_i64"]
            return self.place(args[0], args[1], env, lambda p, o: self.value(
                args[2], env, kind, lambda v: f"bind(store(m, {p}, {o}, {cell}({v})), lambda m: lambda _: {then('')})"))
        if name == "pcc_gc_load_ptr":
            # The owner names the object for a barrier; the load does not read it.
            t = self.temporary()
            return self.value(args[1], env, "Ptr", lambda p: (
                f"bind(load_ptr(m, {p}, 0), lambda m: lambda {t}: {then(t)})"))
        if name == "null":
            return then("Null()")
        if name in ("ptr_is_null", "is_tagged_int"):
            test = {"ptr_is_null": "is_null", "is_tagged_int": "is_tagged"}[name]
            return self.value(args[0], env, "Ptr", lambda p: then(f"{test}({p})"))
        if name == "pcc_gc_cycle_direct_dispose_tag":
            return self.value(args[0], env, "Int", lambda tag: then(f"(not deferred_kind({tag}))"))
        if name == "ptr_eq":
            return self.value(args[0], env, "Ptr", lambda p: self.value(
                args[1], env, "Ptr", lambda q: then(f"same_ptr({p}, {q})")))
        if name == "global_addr":
            return then(self.module.symbol(args[0].value))
        if name == "global_load_ptr":
            t = self.temporary()
            return f"bind(load_ptr(m, {self.module.symbol(args[0].value)}, 0), lambda m: lambda {t}: {then(t)})"
        if name == "ptr_add":
            return self.value(args[0], env, "Ptr", lambda p: self.value(
                args[1], env, "Int", lambda o: then(f"item({p}, {o})")))
        if name == "pcc_thread_owns_stopped_world":
            return then("(nonneg(1) if w.stopped else nonneg(0))")
        if name == "pcc_thread_visit_native_root_frames":
            target, (_, _, needs_fuel) = self.callee(args[0].args[0].value)
            fuel = self.fuel_for(target, needs_fuel)
            return self.value(args[1], env, "Ptr", lambda context: (
                f"bind(visit_frames(lambda m: lambda frame: {target}({fuel}w, m, frame, {context}), m, w.frames), "
                f"lambda m: lambda _: {then('')})"))
        if name == "py_gc_index_find":
            return self.value(args[0], env, "Ptr", lambda p: then(f"w.node_of({p})"))
        if name == "pcc_gc_visit_object_slots":
            target, (_, _, needs_fuel) = self.callee(args[1].id)
            fuel = self.fuel_for(target, needs_fuel)
            return self.value(args[0], env, "Ptr", lambda p: self.value(args[2], env, "Ptr", lambda context: (
                f"bind(visit_slots(lambda m: lambda slot: lambda role: {target}({fuel}w, m, slot, role, {context}), "
                f"m, w.slots_of({p})), lambda m: lambda _: {then('nonneg(1)')})")))
        if name in SILENT:
            return then("Tt()")
        if name == "_dealloc_unreachable":
            return self.value(args[0], env, "Ptr", lambda p: f"bind(dispose(w, m, {p}), lambda m: lambda _: {then('')})")
        if name in COUNTED:
            return self.value(args[0], env, "Ptr", lambda p: (
                f"bind({COUNTED[name]}(m, {p}), lambda m: lambda _: {then('')})"))
        if name in PENDING:
            return self.value(args[0], env, "Ptr", lambda p: then(
                f"(nonneg(1) if w.pending({PENDING[name]})({p}) else nonneg(0))"))
        if name == "malloc":
            t = self.temporary()
            return self.value(args[0], env, "Int", lambda size: (
                f"bind(malloc(w, m, {size}), lambda m: lambda {t}: {then(t)})"))
        if name == "free":
            return self.value(args[0], env, "Ptr", lambda p: f"bind(free(m, {p}), lambda m: lambda _: {then('')})")
        if name == "memmove":
            size = args[2]
            if not (isinstance(size, ast.BinOp) and isinstance(size.op, ast.Mult) and self.literal(size.right) == 8):
                raise Unsupported(node, "a copy that is not of whole words")
            return self.value(args[0], env, "Ptr", lambda p: self.value(args[1], env, "Ptr", lambda q: self.value(
                size.left, env, "Int", lambda n: (
                    f"bind(copy_words(m, {p}, {q}, {n}), lambda m: lambda _: {then('')})"))))
        if self.callee(name):
            target, (kinds, result, needs_fuel) = self.callee(name)
            return self.arguments(args, kinds, env, [], lambda texts: self.called(
                target, needs_fuel, result, texts, then))
        if name in OUTSIDE:
            return "Fault()"
        raise Unsupported(node, f"a call to {name}")

    def arguments(self, args, kinds, env, done, then):
        if not args:
            return then(done)
        return self.value(args[0], env, kinds[0], lambda a: self.arguments(
            args[1:], kinds[1:], env, [*done, a], then))

    def called(self, target, needs_fuel, result, texts, then):
        fuel = self.fuel_for(target, needs_fuel)
        name = self.temporary() if result != "Unit" else "_"
        arguments = "".join(f", {text}" for text in texts)
        return f"bind({target}({fuel}{self.given}, m{arguments}), lambda m: lambda {name}: {then(name)})"


HEADER = '''"""The collector's verdict, translated from the runtime's source.

Written by ``python -m pcc.proof.extract``. Do not edit: change
{files} and write it again.
{symbols}"""
from __future__ import annotations

from pcc.proof.integer import int_add, int_eq, int_lt, int_mul, int_sub
from pcc.proof.memory import (
    Bits, Count, Done, Fault, Flags, Global, Link, Memory, Null, Out, Ptr, State, Unfinished,
    World, bind, carve, copy_words, flags_and, flags_not, flags_or, flags_zero, free, is_null, is_tagged, item,
    load_i32, load_i64, load_number, load_ptr, malloc, same_ptr, store, visit_frames, visit_slots,
)
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


'''


def collector_module():
    """The module whose globals the collector's proofs name by number. Number 4 is free."""
    return Module(retired=(4,))


def translate(root=RUNTIME):
    module = collector_module()
    for name, functions in SOURCES:
        module.read(os.path.join(root, name), functions)
    symbols = "".join(f"\n``Global({number})`` is ``{name}``." for name, number in module.globals.items())
    header = HEADER.format(files=" or\n".join(f"``{name}``" for name in dict.fromkeys(name for name, _ in SOURCES)), symbols=symbols + "\n")
    return header + "\n\n".join(module.lines)


DISPOSAL_HEADER = '''"""How a batch is chosen, held, cleared and freed, translated from the runtime's source.

Written by ``python -m pcc.proof.extract disposal``. Do not edit: change
{files} and write it again. The names of globals are in ``collector_source.py``.

These functions are the counted-reference and direct-disposal projection
of the loops of ``{function}``. Classes and C-extension tags are deferred
counted owners. The private extension marker and the actual terminal
completion count are separately checked in ``cext_terminal``. A projected
release is a logical debit; the actual collector may transfer a last
counted owner into the private deferred-drop FIFO (proved separately in
``deferred_drop_scope``), leaving the physical count positive until resume.
This is the
rest of it:

{rest}

The loops are translated without these statements:

{omitted}
"""
from __future__ import annotations

from pcc.proof.collector_source import {uses}
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.integer import int_add, int_eq, int_lt, int_mul, int_sub
from pcc.proof.memory import (
    Bits, Count, Done, Global, Link, Memory, Null, Out, Ptr, State, Unfinished, World, bind, dispose, flags_and, flags_not,
    flags_or, flags_zero, free, is_null, is_tagged, item, load_i32, load_i64, load_number, load_ptr, release, retain, store, visit_slots,
)
from pcc.proof.prelude import And, Both, Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


'''


def translate_disposal(root=RUNTIME):
    # The tag projection must match the actual shared helper exactly.
    with open(os.path.join(root, "freestanding_gc_sweep_slots.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    kind = next(n for n in tree.body if isinstance(n,ast.FunctionDef)
                and n.name == "pcc_gc_cycle_direct_dispose_tag")
    expected = ["if tag == abi_constant('object.type.class') or tag == abi_constant('object.type.thread') or tag >= PY_TYPE_CEXT_TAG_BASE:\n    return 0", "return 1"]
    if [ast.unparse(n) for n in kind.body] != expected:
        raise Unsupported(kind, "changed deferred-disposal kind")
    module = collector_module()
    for name, functions in SOURCES:
        module.read(os.path.join(root, name), functions)
    verdict, module.lines, numbered = set(module.functions), [], len(module.globals)
    for name, functions in DISPOSAL:
        module.read(os.path.join(root, name), functions)
    name, function, loops = LOOPS_OF
    whole = module.parse(os.path.join(root, name))[function]
    for one in cut(whole, loops):
        Function(module, one).write()
    if len(module.globals) != numbered:
        raise Unsupported(whole, "a global that the verdict does not have")
    text = "\n\n".join(module.lines)
    files = " or\n".join(f"``{name}``" for name in dict.fromkeys([*(name for name, _ in DISPOSAL), name]))
    uses = ", ".join(sorted(name for name in verdict if re.search(rf"\b{name}\(", text)))
    rest = "\n".join(f"    {line}".rstrip() for line in ast.unparse(whole).splitlines())
    omitted = "\n".join(f"    {line}" for text in LEFT_OUT for line in text.splitlines())
    return DISPOSAL_HEADER.format(files=files, function=function, rest=rest, uses=uses, omitted=omitted) + text


GROUPS_HEADER = '''"""How unreached objects become groups, translated from the runtime's source.

Written by ``python -m pcc.proof.extract groups``. Do not edit: change
``{file}`` and write it again.
"""
from __future__ import annotations

from pcc.proof.memory import Done, Link, Memory, Out, Ptr, Unfinished, World, bind, load_ptr, same_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Nat


'''


def translate_groups(root=RUNTIME):
    module = Module()
    name, functions = GROUPS
    module.read(os.path.join(root, name), functions)
    return GROUPS_HEADER.format(file=name) + "\n\n".join(module.lines)


TRANSFER_HEADER = '''"""The runtime's moves of a reference between a container and its user, translated from the source.

Written by ``python -m pcc.proof.extract transfers``. Do not edit: change
{files} and write it again.
{symbols}"""
from __future__ import annotations

from pcc.proof.integer import int_add, int_eq, int_le, int_mul, int_sub
from pcc.proof.memory import Count, Done, Global, Link, Memory, Null, Out, Ptr, World, bind, is_null, item, load_i64, load_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, nonneg


'''


def translate_transfers(root=RUNTIME):
    module = Module()
    for name, functions in TRANSFERS:
        module.read(os.path.join(root, name), functions)
    symbols = "".join(f"\n``Global({number})`` is ``{name}``." for name, number in module.globals.items())
    files = " or\n".join(f"``{name}``" for name, _ in TRANSFERS)
    return TRANSFER_HEADER.format(files=files, symbols=symbols + "\n") + "\n\n".join(module.lines)


TRANSLATIONS = {"": translate, "disposal": translate_disposal, "groups": translate_groups, "transfers": translate_transfers}


if __name__ == "__main__":
    sys.stdout.write(TRANSLATIONS["".join(sys.argv[1:])]())
