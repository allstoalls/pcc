"""For-loop lowering helpers for L1CodeGen."""

from __future__ import annotations

from pcc.frontends.python.codegen.cpy_import_state import retire_live_import_staging

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Assign, Attr, BoolLit, BoolType, Break, Call, DictType, DynType, Expr, For, FuncDef, If, IntType, Lambda, ListExpr, ListType, Name, SetType, StrType, Try, TupleExpr, TupleType, Type, While
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.builtin_exceptions import BUILTIN_EXC_TAG as _BUILTIN_EXC_TAG, builtin_call_is_rebound
from pcc.frontends.python.codegen.comprehension_stop import emit_loop_step
from pcc.frontends.python.codegen.control_flow_lowering import _tag_loop_breaks
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.hoist_boxing import (
    COMPREHENSION_CELL_PREFIX,
    _comprehension_parts,
    _target_names,
)
from pcc.frontends.python.codegen.local_bound_lowering import (
    is_preplanned_owned_local,
    mark_bound_target,
)

# AST-bearing fields walked by the cpy-for cross-yield read scan
# (audited against the full py_ast dataclass field inventory).
_CPY_SCAN_FIELDS = (
    "args",
    "bases",
    "body",
    "cause",
    "cond",
    "decorators",
    "default",
    "elems",
    "else_body",
    "else_e",
    "exc",
    "expr",
    "fields",
    "finally_body",
    "func",
    "handlers",
    "hi",
    "idx",
    "items",
    "iter",
    "key",
    "keywords",
    "kwargs",
    "left",
    "lhs",
    "lo",
    "obj",
    "operand",
    "pairs",
    "params",
    "right",
    "rhs",
    "step",
    "target",
    "targets",
    "then_e",
    "value",
)


_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


def _for_target_binds_ident(target, ident: str) -> bool:
    """True when a for-loop target binds ``ident`` as a bare name."""
    if isinstance(target, Name):
        return target.ident == ident
    if isinstance(target, TupleExpr):
        i = 0
        while i < len(target.elems):
            if _for_target_binds_ident(target.elems[i], ident):
                return True
            i += 1
    return False


def _for_target_scan_reads(node, ident: str, in_binding_body: bool, state) -> None:
    """Count reads of ``ident`` that could observe a pre-loop binding.

    ``for x in it:`` stores the target at the top of every iteration, so a
    read of ``x`` inside the body of a loop that binds ``x`` always sees that
    loop's own element.  A read that cannot execute after the loop cannot
    observe its zero-iteration edge either.  What is left -- a read after the
    loop, in a sibling ``while`` body, or inside a nested function that
    captures the name -- is what forces the pre-loop value to be preserved.

    ``state["outside"]`` counts those reads.  Counting starts at
    ``state["target"]`` (the ``For`` being lowered) and runs to the end of the
    function; before the marker is reached nothing is counted, and with no
    marker the whole body counts, which is the conservative answer for a
    normalised loop that is no longer the node the function body holds.

    ``state["nested"]`` records a binding loop lexically inside another
    binding loop's body: reads in the outer body are then attributable to
    either loop, so no read is exempt and the answer is unusable.  A nested
    ``FuncDef``/``Lambda`` is exempt from the position rule entirely -- it can
    be called after the loop no matter where it is written.
    ``state["depth"]`` tracks enclosing loops -- a back edge can re-reach a
    read that precedes the target loop, so a target inside any loop also
    falls back to counting everything.

    Store positions are not reads.  Only ``Assign`` and ``For`` introduce a
    bare-``Name`` store, so only those two are special-cased; anything else
    holding a ``Name`` is counted, which keeps an unrecognized shape on the
    conservative side.  A comprehension is its own scope (Language Reference
    6.2.4): when one of its clauses binds ``ident``, every ``ident`` in it
    names the comprehension's variable, and only its outermost iterable is
    evaluated here.  Written in the bootstrap-safe dialect (no generators,
    no genexprs, no reflection).
    """
    if node is None:
        return
    if isinstance(node, str):
        return
    if isinstance(node, list) or isinstance(node, tuple):
        i = 0
        while i < len(node):
            _for_target_scan_reads(node[i], ident, in_binding_body, state)
            i += 1
        return
    if isinstance(node, Name):
        if (
            node.ident == ident
            and not in_binding_body
            and state["counting"] != 0
        ):
            state["outside"] = state["outside"] + 1
        return
    comprehension = _comprehension_parts(node)
    if comprehension is not None:
        clauses = comprehension[1]
        bound: list = []
        i = 0
        while i < len(clauses):
            _target_names(clauses[i][0], bound)
            i += 1
        if ident in bound:
            # The comprehension's own variable shadows ``ident`` everywhere
            # inside it.  The outermost iterable runs in this scope; leading
            # comprehension-cell clauses iterate a constant before it.
            i = 0
            while i < len(clauses):
                _for_target_scan_reads(clauses[i][1], ident, in_binding_body, state)
                target = clauses[i][0]
                i += 1
                if not (
                    isinstance(target, Name)
                    and target.ident.startswith(COMPREHENSION_CELL_PREFIX)
                ):
                    break
            return
    if isinstance(node, FuncDef) or isinstance(node, Lambda):
        # A nested function's reads are not ordered by where it is written:
        # it may be called after the loop and still capture the name.  Count
        # them wherever they appear.
        saved_counting = state["counting"]
        state["counting"] = 1
        i = 0
        while i < len(_CPY_SCAN_FIELDS):
            child = getattr(node, _CPY_SCAN_FIELDS[i], None)
            if child is not None:
                _for_target_scan_reads(child, ident, in_binding_body, state)
            i += 1
        state["counting"] = saved_counting
        return
    if isinstance(node, While):
        state["depth"] = state["depth"] + 1
        _for_target_scan_reads(node.cond, ident, in_binding_body, state)
        _for_target_scan_reads(node.body, ident, in_binding_body, state)
        _for_target_scan_reads(node.else_body, ident, in_binding_body, state)
        state["depth"] = state["depth"] - 1
        return
    if isinstance(node, For):
        binds = _for_target_binds_ident(node.target, ident)
        if binds and in_binding_body:
            state["nested"] = 1
        is_target = node is state["target"]
        if is_target:
            state["found"] = 1
            if state["depth"] != 0:
                # An enclosing loop's back edge re-reaches the reads written
                # before this one, so its position carries no information.
                state["in_loop"] = 1
        # The iterable is evaluated before the target is bound, so a read
        # there observes the pre-loop value even in a binding loop.
        _for_target_scan_reads(node.iter, ident, in_binding_body, state)
        body_exempt = in_binding_body
        if binds:
            body_exempt = True
        state["depth"] = state["depth"] + 1
        _for_target_scan_reads(node.body, ident, body_exempt, state)
        state["depth"] = state["depth"] - 1
        if is_target:
            state["counting"] = 1
        # ``else`` runs after the loop; the target may be unbound there.
        _for_target_scan_reads(node.else_body, ident, in_binding_body, state)
        return
    if isinstance(node, Assign):
        _for_target_scan_reads(node.value, ident, in_binding_body, state)
        i = 0
        while i < len(node.targets):
            tgt = node.targets[i]
            i += 1
            if isinstance(tgt, Name):
                continue
            if isinstance(tgt, TupleExpr):
                j = 0
                while j < len(tgt.elems):
                    el = tgt.elems[j]
                    j += 1
                    if isinstance(el, Name):
                        continue
                    _for_target_scan_reads(el, ident, in_binding_body, state)
                continue
            _for_target_scan_reads(tgt, ident, in_binding_body, state)
        return
    i = 0
    while i < len(_CPY_SCAN_FIELDS):
        child = getattr(node, _CPY_SCAN_FIELDS[i], None)
        if child is not None:
            _for_target_scan_reads(child, ident, in_binding_body, state)
        i += 1


def _for_loop_has_attr(obj, name: str) -> bool:
    return hasattr(obj, name)


def _for_loop_type_name(obj) -> str:
    try:
        return str(obj.ty.name)
    except AttributeError:
        return ""


def _for_loop_is_name(obj) -> bool:
    return isinstance(obj, Name) or _for_loop_has_attr(obj, "ident")


def _for_loop_is_tuple_expr(obj) -> bool:
    if isinstance(obj, TupleExpr):
        return True
    ty_name = _for_loop_type_name(obj)
    return _for_loop_has_attr(obj, "elems") and (
        ty_name == "tuple" or ty_name == "tuple_variadic"
    )


def _for_loop_is_call(obj) -> bool:
    return isinstance(obj, Call) or (
        _for_loop_has_attr(obj, "func")
        and _for_loop_has_attr(obj, "args")
        and _for_loop_has_attr(obj, "kwargs")
    )


def _for_loop_is_call_name(obj, names: tuple[str, ...]) -> bool:
    if not _for_loop_is_call(obj):
        return False
    try:
        return _for_loop_is_name(obj.func) and obj.func.ident in names
    except AttributeError:
        return False


def _for_loop_dict_items_target_names(target) -> Optional[tuple[str, str]]:
    if not _for_loop_is_tuple_expr(target):
        return None
    elems = getattr(target, "elems", ())
    if len(elems) != 2:
        return None
    left = elems[0]
    right = elems[1]
    if _for_loop_is_name(left) and _for_loop_is_name(right):
        return (left.ident, right.ident)
    return None


def _for_loop_dict_items_object(iter_expr):
    if not _for_loop_is_call(iter_expr):
        return None
    if getattr(iter_expr, "args", ()) or getattr(iter_expr, "kwargs", ()):
        return None
    func = getattr(iter_expr, "func", None)
    if not isinstance(func, Attr):
        return None
    if func.name != "items":
        return None
    return func.obj


def _for_target_error_cleanup(host, target_ident: str, alloca: ir.Value) -> None:
    """Use the same late owned-slot error cleanup as ordinary locals."""
    if not hasattr(host, "_for_target_owned_names"):
        host._for_target_owned_names = set()
    host._for_target_owned_names.add(target_ident)
    if host.current_function is None:
        return
    host._ensure_owned_local_flag(target_ident, alloca)
    host._ensure_fn_err_exit()
    host._patch_fn_err_exit_gc_root_leave(target_ident, alloca)


def _for_prepare_owned_object_target(host, target_ident: str, target_ty: Type):
    """Return one owned, updateable object slot for all loop-entry edges.

    If the name already denotes a scalar, box that value before the loop so a
    zero-iteration edge preserves it.  Borrowed object bindings are promoted
    into a fresh owned slot.  An already-owned object slot is reused.  The
    resulting runtime flag distinguishes an actually bound value from an
    unexecuted loop whose target had no pre-loop binding.
    """
    global_entry = host._module_globals.get(target_ident)
    if (host.current_func_def is None and global_entry is not None
            and getattr(host, "_class_namespace_context", None) is None):
        alloca, declared_ty = global_entry
        if not isinstance(alloca.value_type, ir.PointerType):
            raise L1CodegenError("module loop binding requires object storage: " + target_ident)
        if (host._cpy_env_flags.get(target_ident, False)
                or getattr(host, "_cpy_module_flags", {}).get(target_ident, False)):
            raise L1CodegenError("cannot join a CPython module loop target with a native object binding")
        host.env[target_ident] = (alloca, _CSTR, target_ty)
        if isinstance(target_ty, IntType):
            host._exact_int_env_flags[target_ident] = True
        else:
            host._exact_int_env_flags.pop(target_ident, None)
        host._clear_cpy_for_target_binding(target_ident)
        return host.env[target_ident]

    existing = host.env.get(target_ident)
    if (
        existing is not None
        and isinstance(existing[1], ir.PointerType)
        and (
            target_ident in getattr(host, "_owned_local_names", set())
            # The entry-planned slot of a local not yet assigned is already
            # an owning frame-map slot (null while unbound); copying it into
            # a second slot only split one variable over two.
            or (target_ident not in host._cpy_env_flags
                and is_preplanned_owned_local(host, target_ident, existing[0]))
        )
        # A rebound parameter keeps its lexical borrowed marker after its entry
        # promotion. The matching owned flag outranks it: a second slot made
        # inside a branch would stay null on the path around that branch.
        and (
            target_ident not in host._borrowed_gc_rooted_local_names
            or host._owned_local_flag_for(target_ident, existing[0]) is not None
        )
    ):
        alloca = existing[0]
        host.env[target_ident] = (alloca, _CSTR, target_ty)
        host._owned_local_names.add(target_ident)
        host._owned_local_has_value.add(target_ident)
        if not hasattr(host, "_for_target_owned_names"):
            host._for_target_owned_names = set()
        host._for_target_owned_names.add(target_ident)
        host._ensure_owned_local_gc_root(target_ident, alloca, _CSTR)
        host._ensure_owned_local_flag(target_ident, alloca)
        _for_target_error_cleanup(host, target_ident, alloca)
        if isinstance(target_ty, IntType):
            host._exact_int_env_flags[target_ident] = True
        else:
            host._exact_int_env_flags.pop(target_ident, None)
        host._clear_cpy_for_target_binding(target_ident)
        return host.env[target_ident]

    initial_obj = None
    # A flag, not ``existing = None``: rebinding the name to ``None`` makes
    # pcc1 infer it as NoneType and reject the tuple-unpack below.
    dropped_cpy_binding = False
    if existing is not None and target_ident in host._cpy_env_flags:
        # A raw CPython pointer cannot be preserved into a GC-rooted pcc
        # object slot, and one name carries one compile-time domain flag.
        # When nothing can observe the pre-loop value the loop simply drops
        # the CPython binding and rebinds in its own domain.
        if not host._for_target_pre_value_is_dead(target_ident):
            raise L1CodegenError(
                "cannot join a CPython-backed for-target with a native "
                f"object binding for {target_ident!r}"
            )
        host._for_drop_dead_target_binding(target_ident)
        dropped_cpy_binding = True
    if existing is not None and not dropped_cpy_binding:
        old_alloca, old_ir_ty, old_decl_ty = existing
        if isinstance(old_ir_ty, ir.PointerType):
            old_value = host.builder.call(
                host.runtime["pcc_gc_load_ptr"],
                [
                    ir.Constant(_CSTR, None),
                    host._as_gc_ptr(
                        old_alloca,
                        name=host._fresh(target_ident + ".for.pre.gc.slot"),
                    ),
                ],
                name=host._fresh(target_ident + ".for.pre.object"),
            )
            initial_obj = host._gc_retain(
                old_value,
                name=host._fresh(target_ident + ".for.pre.retain"),
            )
        else:
            old_value = host.builder.load(
                old_alloca,
                name=host._fresh(target_ident + ".for.pre.scalar"),
            )
            initial_obj = marshal.marshal_to_object(
                host.builder,
                host.module,
                host.runtime,
                old_value,
                old_decl_ty,
            )

    alloca = host._alloca_in_entry(
        _CSTR,
        name=f"{target_ident}.for.obj.addr",
        init_null=True,
    )
    host.env[target_ident] = (alloca, _CSTR, target_ty)
    host._owned_local_names.add(target_ident)
    host._owned_local_has_value.add(target_ident)
    if not hasattr(host, "_for_target_owned_names"):
        host._for_target_owned_names = set()
    host._for_target_owned_names.add(target_ident)
    host._ensure_owned_local_gc_root(target_ident, alloca, _CSTR)
    if host.current_func_def is None and host.current_function is not None:
        # No ``def`` in scope (module init, class body, native lambda), yet
        # the slot is this function's owned local: a comprehension target
        # here must be a registered root for the collectors and for
        # slot-call operands, as it is inside a function.
        host._ensure_local_gc_frame_root(
            target_ident, alloca, _CSTR, host._gc_one_slot_frame_map(), allow_module=True,
        )
    owned_flag = host._ensure_owned_local_flag(target_ident, alloca)
    if initial_obj is not None:
        # The retained pre-loop object (or the boxed scalar) is an owned
        # temporary: its reference moves into the loop slot, which releases
        # the slot's previous owner, in one ownership-transferring root
        # store -- the same single operation as _for_store_owned_target,
        # instead of a pin / store_root / unpin / release quartet on the
        # loop's entry path.
        host.builder.call(
            host.runtime["pcc_gc_store_root_take"],
            [host._as_gc_ptr(alloca), initial_obj],
        )
        host.builder.store(ir.Constant(_I1, 1), owned_flag)
    _for_target_error_cleanup(host, target_ident, alloca)
    if isinstance(target_ty, IntType):
        host._exact_int_env_flags[target_ident] = True
    else:
        host._exact_int_env_flags.pop(target_ident, None)
    host._threading_env_flags.pop(target_ident, None)
    host._threading_list_elem_flags.pop(target_ident, None)
    host._clear_cpy_for_target_binding(target_ident)
    return host.env[target_ident]


def _for_begin_dict_watch(host, owned_dict: ir.Value):
    """Root an owned dict a loop walks a snapshot of, with its item count.

    Returns (owner name, owner slot, count slot) for _for_check_dict_watch
    and the loop's exits, which release the owner.
    """
    name = host._fresh("for.dict.watch")
    slot = _for_prepare_owned_object_target(host, name, DynType(name="dyn"))
    _for_store_owned_target(host, name, slot, owned_dict)
    count_slot = host._alloca_in_entry(_I64, name=host._fresh("for.dict.watch.size"))
    current = host.builder.call(
        host.runtime["pcc_gc_load_ptr"],
        [ir.Constant(_CSTR, None), host._as_gc_ptr(slot[0])],
        name=host._fresh("for.dict.watch.current"),
    )
    host.builder.store(
        host.builder.call(host.runtime["py_dict_len"], [current], name=host._fresh("for.dict.watch.len")),
        count_slot,
    )
    return name, slot, count_slot


def _for_check_dict_watch(host, watch, span) -> None:
    """One step's check: CPython's RuntimeError once the dict's size changed."""
    _name, slot, count_slot = watch
    current = host.builder.call(
        host.runtime["pcc_gc_load_ptr"],
        [ir.Constant(_CSTR, None), host._as_gc_ptr(slot[0])],
        name=host._fresh("for.dict.watch.current"),
    )
    host.builder.call(
        host.runtime["py_dict_watch_check"],
        [current, host.builder.load(count_slot, name=host._fresh("for.dict.watch.expected"))],
        name=host._fresh("for.dict.watch.ok"),
    )
    host._emit_post_call_err_check(span)


def _for_store_owned_target(host, target_ident: str, slot, value: ir.Value) -> None:
    """Transfer one owned runtime object into a replaceable loop target."""
    alloca = slot[0]
    # The target slot is either null or owns its current value.  The
    # ownership-transferring root store is the single replacement operation:
    # the getter/iterator result arrived owned, its reference moves into the
    # slot, and the prior slot owner is released (relocation-aware on the
    # moving backends).  This replaces the pin / store_root / unpin / release
    # quartet -- four runtime calls per loop iteration, two of them refcount
    # round trips on the same object (per-op row ``for_over_list``).
    host.builder.call(
        host.runtime["pcc_gc_store_root_take"],
        [host._as_gc_ptr(alloca), value],
    )
    global_entry = host._module_globals.get(target_ident)
    if (host.current_func_def is None and global_entry is not None
            and global_entry[0] is alloca
            and getattr(host, "_class_namespace_context", None) is None):
        host._mark_module_global_initialized(alloca)
        # Read the current owner under a counted lease: replacing the old
        # value can run a finalizer that rebinds this same module name.
        module_name = host._pooled_cstr_ptr(host.ast_module.name or "__main__", ".pcc.for.binding.module")
        host._slot_call_runtime_call(
            "py_module_attr_set", (alloca,),
            suffix_args=(module_name, host._attr_name_ptr(target_ident)),
            argument_order=(1, 2, 0),
        )
        retire_live_import_staging(host, target_ident)
        return
    owned_flag = host._ensure_owned_local_flag(target_ident, alloca)
    host.builder.store(ir.Constant(_I1, 1), owned_flag)


class ForLoopLoweringMixin:
    def _clear_cpy_for_target_binding(self, target_ident: str) -> None:
        """Native for-target rebinding must overwrite CPython local state."""
        self._cpy_env_flags.pop(target_ident, None)

    def _for_target_pre_value_is_dead(self, target_ident: str) -> bool:
        """True when no read can observe what ``target_ident`` held before a
        loop that binds it.

        A CPython pointer and a native pcc object are both ``i8*`` but live in
        different ownership domains, and a name carries one compile-time
        domain flag.  The zero-iteration edge is the only reason a for-target
        needs its pre-loop value at all, so when that value is dead the two
        representations never have to join: the loop may drop the old binding
        and rebind in its own domain.  Proving it dead is what keeps that from
        being a silent mis-tag.
        """
        fd = self.current_func_def
        if fd is None:
            # Module scope: the name may be a module global read by any
            # function in the closure.
            return False
        if target_ident in getattr(self, "_current_global_names", set()):
            return False
        if target_ident in getattr(self, "_module_globals", {}):
            return False
        target_stmt = None
        if len(self._for_join_stmt_stack) > 0:
            target_stmt = self._for_join_stmt_stack[-1]
        state = {
            "outside": 0,
            "nested": 0,
            "depth": 0,
            "counting": 0,
            "found": 0,
            "in_loop": 0,
            "target": target_stmt,
        }
        if target_stmt is None:
            state["counting"] = 1
        _for_target_scan_reads(fd.body, target_ident, False, state)
        if state["nested"] != 0:
            return False
        if target_stmt is not None and (
            state["found"] == 0 or state["in_loop"] != 0
        ):
            # Either the loop was normalised (enumerate/zip/tuple
            # target/for-else) and is no longer the node the function body
            # holds, or it sits inside another loop whose back edge re-reaches
            # the reads written before it.  Both make the position unusable:
            # count every read in the function instead.
            state["outside"] = 0
            state["counting"] = 1
            state["depth"] = 0
            state["target"] = None
            _for_target_scan_reads(fd.body, target_ident, False, state)
            if state["nested"] != 0:
                return False
        return state["outside"] == 0

    def _for_drop_dead_target_binding(self, target_ident: str) -> None:
        """Unbind a for-target whose pre-loop value is dead.

        The GC root is the part that matters: a slot registered as holding a
        pcc object must not be left rooted when the loop is about to store a
        raw CPython pointer into a fresh slot, and vice versa.  Releasing the
        owned pcc value follows the same recipe as ``del``.  A CPython-backed
        local carries no slot-level reference to release -- the non-generator
        CPython loop stores each item without releasing the previous one, and
        the iterator owns them -- so only compiler state is dropped there.
        """
        slot_info = self.env.get(target_ident)
        if (
            slot_info is not None
            and target_ident in getattr(self, "_owned_local_names", set())
            and target_ident not in self._cpy_env_flags
        ):
            # Indexed, not unpacked: ``env.get`` is Optional, so pcc1 infers
            # the binding as NoneType and rejects a tuple-unpack of it.
            alloca = slot_info[0]
            ir_ty = slot_info[1]
            if isinstance(ir_ty, ir.PointerType) and self._ir_type_matches(
                ir_ty, _CSTR
            ):
                if target_ident in self._owned_local_has_value:
                    old = self.builder.load(
                        alloca,
                        name=self._fresh("for.join.drop." + target_ident),
                    )
                    self._gc_release(
                        old,
                        self._release_context_label(
                            "for-target-join:" + target_ident
                        ),
                    )
                    self.builder.store(ir.Constant(_CSTR, None), alloca)
                self._discard_owned_local_gc_root(target_ident, alloca)
        self._owned_local_names.discard(target_ident)
        self._owned_local_has_value.discard(target_ident)
        if hasattr(self, "_for_target_owned_names"):
            self._for_target_owned_names.discard(target_ident)
        self.env.pop(target_ident, None)
        if hasattr(self, "env_class_hint"):
            self.env_class_hint.pop(target_ident, None)
        if hasattr(self, "env_class_object_hint"):
            self.env_class_object_hint.pop(target_ident, None)
        self._exact_int_env_flags.pop(target_ident, None)
        self._clear_cpy_for_target_binding(target_ident)

    def _cpy_for_scan_node(self, node, events: list) -> bool:
        """Append ordered events for the cross-yield read check to
        ``events`` ("Y" for a yield sentinel, "R:<ident>" for a Name)
        and return True when the subtree contains a yield. Pre-order
        with two adjustments: a yield sentinel's argument reads precede
        its "Y" (``yield line`` reads ``line`` while still running),
        and a loop subtree that contains a yield emits "Y" FIRST — the
        back-edge makes every read inside happen after a suspension at
        runtime. Written in the bootstrap-safe dialect (no generators,
        no genexprs, no reflection)."""
        if node is None:
            return False
        if isinstance(node, list) or isinstance(node, tuple):
            has_y = False
            i = 0
            while i < len(node):
                if self._cpy_for_scan_node(node[i], events):
                    has_y = True
                i += 1
            return has_y
        if isinstance(node, str):
            return False
        if isinstance(node, Name):
            events.append("R:" + node.ident)
            return False
        if isinstance(node, For) or isinstance(node, While):
            sub: list = []
            has_y = self._cpy_for_scan_fields(node, sub)
            if has_y:
                events.append("Y")
            i = 0
            while i < len(sub):
                events.append(sub[i])
                i += 1
            return has_y
        if isinstance(node, Call):
            sentinel = None
            try:
                sentinel = self._yield_sentinel_call(node)
            except AttributeError:
                sentinel = None
            if sentinel is not None:
                self._cpy_for_scan_node(node.args, events)
                events.append("Y")
                return True
        return self._cpy_for_scan_fields(node, events)

    def _cpy_for_scan_fields(self, node, events: list) -> bool:
        # Explicit AST-bearing field table (audited against the full
        # py_ast dataclass field set on 2026-06-10); metadata fields
        # (span/ty/ident/name/line/...) are deliberately absent. A new
        # structural field added to py_ast must be added here or the
        # cross-yield check under-approximates reads.
        has_y = False
        i = 0
        while i < len(_CPY_SCAN_FIELDS):
            child = getattr(node, _CPY_SCAN_FIELDS[i], None)
            if child is not None:
                if self._cpy_for_scan_node(child, events):
                    has_y = True
            i += 1
        return has_y

    def _cpy_for_target_read_crosses_yield(self, stmt: For, target: str) -> bool:
        """True when the loop target may be read after a yield
        suspension inside the loop body (the unsupported-by-J1 shape).
        The target is re-stored at the top of every iteration, so the
        loop's own back-edge is safe; only reads AFTER a yield (in
        source order, with yielding nested loops treated as
        yield-before-everything) are crossings."""
        events: list = []
        body_stmts = []
        i = 0
        while i < len(stmt.body):
            body_stmts.append(stmt.body[i])
            i += 1
        self._cpy_for_scan_node(body_stmts, events)
        saw_yield = False
        marker = "R:" + target
        i = 0
        while i < len(events):
            ev = events[i]
            i += 1
            if ev == "Y":
                saw_yield = True
                continue
            if saw_yield and ev == marker:
                return True
        return False

    def _emit_for_cpython_iter(
        self,
        stmt: For,
        iter_src_val: ir.Value,
    ) -> None:
        """Lower ``for <name> in <cpython_iterable>:`` via PyObject_GetIter
        + PyIter_Next. Each iteration binds the target name to the
        returned CPython PyObject* (tagged as cpy).

        Inside a generator (J2', see
        docs/investigations/generator-cpython-iteration-dominance.md):
        the iterator AND the single-name loop target are boxed into
        CpyHandle pcc objects (raw libpython pointers must never enter
        the frame py_list — store barriers and frame dealloc
        dereference pcc headers; the handle's dealloc releases the
        foreign ref, so dropping a suspended generator releases its
        live iterator/item). The central name-load helper unboxes
        names registered in ``cpy_boxed_names``, so the target may be
        read across yield suspensions like CPython. TUPLE-UNPACK
        targets still use the J1 skip-save + precise cross-yield guard
        (full unpack support is the tracked second stage)."""
        gen_ctx = None
        target_name = stmt.target.ident
        # ``for (a, b) in cpy:`` was normalised into a synthetic single
        # target plus a leading unpack assignment; the unpack targets
        # receive cpy element pointers, so they are cpy locals too.
        # FLAT single-level all-Name unpacks are handled natively in a
        # generator (J2' stage 2: the loop emits the element extraction
        # itself and consumes body[0]); nested tuple targets keep the
        # J1 skip-save + precise guard.
        flat_unpack_names: list = []
        nested_unpack_names: list = []
        has_unpack = False
        if stmt.body:
            first = stmt.body[0]
            if (
                isinstance(first, Assign)
                and isinstance(first.value, Name)
                and first.value.ident == target_name
                and len(first.targets) == 1
                and isinstance(first.targets[0], TupleExpr)
            ):
                has_unpack = True
                flat_ok = True
                for el in first.targets[0].elems:
                    if isinstance(el, Name):
                        flat_unpack_names.append(el.ident)
                    else:
                        flat_ok = False
                if not flat_ok:
                    flat_unpack_names = []
                    work = [first.targets[0]]
                    while work:
                        cur = work.pop()
                        if isinstance(cur, TupleExpr):
                            work.extend(cur.elems)
                        elif isinstance(cur, Name):
                            nested_unpack_names.append(cur.ident)
        if len(getattr(self, "_generator_ctx_stack", ())) > 0:
            gen_ctx = self._generator_ctx_stack[-1]
            for nm in nested_unpack_names:
                if self._cpy_for_target_read_crosses_yield(stmt, nm):
                    raise NotImplementedError(
                        "Layer 1 does not support reading the "
                        f"CPython-backed loop variable {nm!r} after a "
                        "yield suspension yet"
                    )
        pre_target = self.env.get(target_name)
        if pre_target is not None:
            pre_is_cpy = target_name in self._cpy_env_flags
            if (
                not isinstance(pre_target[1], ir.PointerType)
                or (gen_ctx is None and not pre_is_cpy)
            ):
                # Raw CPython pointers and native pcc objects/scalars cannot
                # share one slot or one compile-time domain flag.  The join is
                # only needed to carry the pre-loop value across a
                # zero-iteration edge, so when no read can observe that value
                # the native binding is dropped and the loop rebinds in the
                # CPython domain.  Otherwise refuse, rather than store a
                # pointer into a scalar slot or mis-tag a preserved value.
                if not self._for_target_pre_value_is_dead(target_name):
                    raise L1CodegenError(
                        "CPython for-target representation join requires an "
                        f"already-CPython binding for {target_name!r}"
                    )
                self._for_drop_dead_target_binding(target_name)
        fn = self.current_function
        iter_obj = self.builder.call(
            self.runtime["py_cpy_iter"],
            [iter_src_val],
            name=self._fresh("cpy.iter"),
        )
        # Spill the iterator to a slot so the def dominates the
        # header/after uses. In a generator the slot must live in the
        # persisted frame (a plain entry alloca is rebuilt per resume
        # call), and the frame only holds pcc objects — so the handle
        # is boxed as a pcc int and unboxed at each use.
        iter_slot = None
        frame_iter_slot = None
        if gen_ctx is not None:
            hidden = self._generator_for_iter_name(stmt)
            frame_entry = gen_ctx["frame_slots"].get(hidden)
            if frame_entry is None:
                raise L1CodegenError("generator for-loop missing iterator frame slot")
            frame_iter_slot = frame_entry[1]
            # CpyHandle takes ownership of the py_cpy_iter ref; its
            # dealloc (frame drop / save overwrite) releases it.
            boxed = self.builder.call(
                self.runtime["py_cpy_handle_new"],
                [iter_obj],
                name=self._fresh("cpy.iter.box"),
            )
            self.builder.store(boxed, frame_iter_slot)
            if nested_unpack_names:
                skip = gen_ctx.setdefault("cpy_skip_save_names", set())
                skip.update(nested_unpack_names)
            # Pre-clear the target slot (and the flat-unpack slots):
            # the per-iteration store decrefs the previous box, and the
            # first iteration must not decref alloca garbage
            # (py_decref(NULL) is a no-op). Prior same-named local
            # values are discarded like any for-target rebind.
            for pre_ident in [stmt.target.ident] + flat_unpack_names:
                pre_slot = self.env.get(pre_ident)
                if pre_slot is None:
                    pre_alloca = self._alloca_in_entry(_CSTR, name=f"{pre_ident}.addr")
                    self.env[pre_ident] = (
                        pre_alloca,
                        _CSTR,
                        DynType(name="dyn"),
                    )
                    pre_slot = self.env[pre_ident]
                self.builder.store(ir.Constant(_CSTR, None), pre_slot[0])
        else:
            iter_slot = self._alloca_in_entry(
                iter_obj.type,
                name=self._fresh("cpy.iter.slot"),
            )
            self.builder.store(iter_obj, iter_slot)

        header_bb = fn.append_basic_block(name=self._fresh("for.cpy.header"))
        body_bb = fn.append_basic_block(name=self._fresh("for.cpy.body"))
        latch_bb = fn.append_basic_block(name=self._fresh("for.cpy.latch"))
        after_bb = fn.append_basic_block(name=self._fresh("for.cpy.after"))

        self.builder.branch(header_bb)
        self.builder.position_at_end(header_bb)
        if frame_iter_slot is not None:
            iter_cur = self._cpy_iter_unbox_from_frame(frame_iter_slot)
        else:
            iter_cur = self.builder.load(
                iter_slot,
                name=self._fresh("cpy.iter.cur"),
            )
        item = self.builder.call(
            self.runtime["py_cpy_iter_next"],
            [iter_cur],
            name=self._fresh("cpy.next"),
        )
        is_null = self.builder.icmp_signed(
            "==",
            item,
            ir.Constant(_CSTR, None),
            name=self._fresh("cpy.next.isnull"),
        )
        self.builder.cbranch(is_null, after_bb, body_bb)

        self.builder.position_at_end(body_bb)
        # Bind the target name: alloca if new, then store.
        target_ident = stmt.target.ident
        slot = self.env.get(target_ident)
        if slot is None:
            alloca = self._alloca_in_entry(_CSTR, name=f"{target_ident}.addr")
            self.env[target_ident] = (alloca, _CSTR, DynType(name="dyn"))
            slot = self.env[target_ident]
        if gen_ctx is not None:
            # J2': the target slot holds a CpyHandle box (frame-safe;
            # the central name-load helper unboxes). The handle takes
            # ownership of the PyIter_Next ref; the PREVIOUS
            # iteration's box loses its local reference here (the
            # frame may still hold one from the last save).
            old_box = self.builder.load(slot[0], name=self._fresh("cpy.item.old"))
            item_box = self.builder.call(
                self.runtime["py_cpy_handle_new"],
                [item],
                name=self._fresh("cpy.item.box"),
            )
            self.builder.store(item_box, slot[0])
            self.builder.call(self.runtime["py_decref"], [old_box])
            boxed_names = gen_ctx.setdefault("cpy_boxed_names", set())
            boxed_names.add(target_ident)
        else:
            self.builder.store(item, slot[0])
        # Mark target as CPython-backed.
        self._cpy_env_flags[target_ident] = True

        body_stmts = stmt.body
        if gen_ctx is not None and has_unpack and flat_unpack_names:
            # J2' stage 2: emit the flat tuple unpack OURSELVES from the
            # raw cpy item (cpy-bridge element extraction, each element
            # boxed like the target) and consume body[0] — the generic
            # assignment path neither tracks element cpy-ness nor boxes.
            #
            # Arity check first (CPython raises ValueError on
            # mismatch); py_cpy_len returns -1 for unsized items, in
            # which case the check is skipped (conservative).
            expected_n = len(flat_unpack_names)
            item_len = self.builder.call(
                self.runtime["py_cpy_len"],
                [item],
                name=self._fresh("cpy.unpack.len"),
            )
            unsized = self.builder.icmp_signed(
                "<",
                item_len,
                ir.Constant(_I64, 0),
                name=self._fresh("cpy.unpack.unsized"),
            )
            len_match = self.builder.icmp_signed(
                "==",
                item_len,
                ir.Constant(_I64, expected_n),
                name=self._fresh("cpy.unpack.match"),
            )
            arity_ok = self.builder.or_(
                unsized, len_match, name=self._fresh("cpy.unpack.ok")
            )
            arity_ok_bb = fn.append_basic_block(name=self._fresh("for.cpy.unpack.ok"))
            arity_bad_bb = fn.append_basic_block(name=self._fresh("for.cpy.unpack.bad"))
            self.builder.cbranch(arity_ok, arity_ok_bb, arity_bad_bb)
            self.builder.position_at_end(arity_bad_bb)
            arity_msg = self._ptr_to_cstr(
                self._cstr_global(
                    "cannot unpack CPython sequence: arity mismatch "
                    f"(expected {expected_n})",
                    ".cpy.unpack.arity",
                )
            )
            arity_exc = self.builder.call(
                self.runtime["py_exc_new"],
                [ir.Constant(_I64, 2), arity_msg],
                name=self._fresh("cpy.unpack.exc"),
            )
            self.builder.call(self.runtime["py_raise"], [arity_exc])
            arity_err_target = (
                getattr(self, "_try_err_block", None) or self._ensure_fn_err_exit()
            )
            self.builder.branch(arity_err_target)
            self.builder.position_at_end(arity_ok_bb)
            boxed_names = gen_ctx.setdefault("cpy_boxed_names", set())
            for uj, unm in enumerate(flat_unpack_names):
                idx_cpy = self.builder.call(
                    self.runtime["py_cpy_from_i64"],
                    [ir.Constant(_I64, uj)],
                    name=self._fresh(f"cpy.unpack.idx.{uj}"),
                )
                elem = self.builder.call(
                    self.runtime["py_cpy_getitem"],
                    [item, idx_cpy],
                    name=self._fresh(f"cpy.unpack.{uj}"),
                )
                self.builder.call(self.runtime["py_cpy_decref"], [idx_cpy])
                un_slot = self.env.get(unm)
                if un_slot is None:
                    un_alloca = self._alloca_in_entry(_CSTR, name=f"{unm}.addr")
                    self.env[unm] = (un_alloca, _CSTR, DynType(name="dyn"))
                    un_slot = self.env[unm]
                old_elem_box = self.builder.load(
                    un_slot[0], name=self._fresh(f"cpy.unpack.old.{uj}")
                )
                elem_box = self.builder.call(
                    self.runtime["py_cpy_handle_new"],
                    [elem],
                    name=self._fresh(f"cpy.unpack.box.{uj}"),
                )
                self.builder.store(elem_box, un_slot[0])
                self.builder.call(self.runtime["py_decref"], [old_elem_box])
                self._cpy_env_flags[unm] = True
                boxed_names.add(unm)
            body_stmts = stmt.body[1:]

        # Loop control stack: continue -> header, break -> after.
        self.loop_stack.append((latch_bb, after_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(body_stmts)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            # Release item (we took ownership from PyIter_Next).
            # Note: storing into the slot didn't bump ref; we hold
            # exactly one.
            self.builder.branch(latch_bb)

        self.builder.position_at_end(latch_bb)
        self._emit_thread_safepoint()
        self.builder.branch(header_bb)

        self.builder.position_at_end(after_bb)
        if frame_iter_slot is not None:
            # J2': the iterator's foreign ref belongs to its CpyHandle
            # box (released on frame drop / save overwrite) — no manual
            # py_cpy_decref. The target slot keeps the LAST item's box
            # so reads after the loop see the final item like CPython
            # (the generator frame's save/dealloc balances its ref).
            # Drop the iterator box's local reference now and clear the
            # frame slot so the iterator is released at loop exit, not
            # at generator drop.
            iter_box_done = self.builder.load(
                frame_iter_slot, name=self._fresh("cpy.iter.box.done")
            )
            self.builder.store(ir.Constant(_CSTR, None), frame_iter_slot)
            self.builder.call(self.runtime["py_decref"], [iter_box_done])
            if nested_unpack_names:
                # J1 behavior for NESTED unpack names: clear raw cpy
                # pointers before frame saves resume, then re-arm
                # normal saves. (Flat unpack names hold CpyHandle boxes
                # and stay readable after the loop like the target.)
                none_obj = self._emit_none_literal()
                for nm in nested_unpack_names:
                    nm_slot = self.env.get(nm)
                    if nm_slot is not None and nm_slot[1] == _CSTR:
                        self.builder.store(none_obj, nm_slot[0])
                    gen_ctx["cpy_skip_save_names"].discard(nm)
        else:
            iter_done = self.builder.load(
                iter_slot,
                name=self._fresh("cpy.iter.done"),
            )
            self.builder.call(self.runtime["py_cpy_decref"], [iter_done])

    def _cpy_iter_unbox_from_frame(self, frame_iter_slot) -> ir.Value:
        boxed = self.builder.load(
            frame_iter_slot,
            name=self._fresh("cpy.iter.boxed"),
        )
        return self.builder.call(
            self.runtime["py_cpy_handle_get"],
            [boxed],
            name=self._fresh("cpy.iter.ptr"),
        )

    def _valueclass_indexed_element_type(self, ty):
        element = None
        if isinstance(ty, ListType):
            element = ty.elem
        elif isinstance(ty, DictType):
            element = ty.key
        elif isinstance(ty, TupleType) and ty.elems:
            first = ty.elems[0]
            if ty.name == "tuple_variadic" or self._tuple_elems_are_uniform(ty.elems, first):
                element = first
        return element if self._is_valueclass_payload_type(element) else None

    def _emit_rooted_valueclass_indexed_loop(self, iterable, target, statement=None, comprehension=None):
        """Keep typed collection projection in slots from iterator to target."""
        from pcc.frontends.python.codegen.method_call_lowering import _method_abi_type_matches

        iterable_type = iterable.ty
        element_type = self._valueclass_indexed_element_type(iterable_type)
        if element_type is None:
            raise L1CodegenError("valueclass indexed loop requires a proven element type")
        previous_error = self._current_try_err_block()
        target_error = previous_error if previous_error is not None else self._ensure_fn_err_exit()
        previous_cleanup = self._cpy_operand_cleanup_block
        source_name = self._fresh("value.loop.source")
        source_entry = _for_prepare_owned_object_target(self, source_name, iterable_type)
        source = source_entry[0]
        source_flag = self._ensure_owned_local_flag(source_name, source)
        self._slot_call_root_records.append((source, source_flag, False))
        incoming = self._emit_slot_call_operand(iterable, "value.loop.input")
        input_roots = [incoming]
        self._try_err_block = self._slot_call_cleanup_block(tuple(input_roots), target_error)
        self._cpy_operand_cleanup_block = self._try_err_block
        if isinstance(iterable_type, DictType):
            keys = self._new_slot_call_root("value.loop.keys")
            input_roots.append(keys)
            self._try_err_block = self._slot_call_cleanup_block(tuple(input_roots), target_error)
            self._cpy_operand_cleanup_block = self._try_err_block
            watched = self._new_slot_call_root("value.loop.dict")
            input_roots.append(watched)
            self._try_err_block = self._slot_call_cleanup_block(tuple(input_roots), target_error)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call("py_dict_loop_source", (incoming,), result_slot=watched)
            self._slot_call_runtime_call("py_dict_loop_keys", (watched,), result_slot=keys)
            incoming = keys
        elif isinstance(iterable_type, ListType) and not isinstance(iterable, ListExpr):
            items = self._new_slot_call_root("value.loop.items")
            input_roots.append(items)
            self._try_err_block = self._slot_call_cleanup_block(tuple(input_roots), target_error)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call("py_list_loop_source", (incoming,), result_slot=items)
            incoming = items
        status = self._emit_root_slot_move(
            source,
            incoming,
        )
        self._slot_call_check_status(status, "valueclass iterable move", iterable.span)
        self._slot_call_note_published(source)
        self._release_slot_call_roots(tuple(input_roots))

        element_ir_type = self._storage_ir_type(element_type)
        target_entry = self.env.get(target.ident)
        if target_entry is not None and isinstance(target_entry[1], ir.PointerType):
            target_entry = _for_prepare_owned_object_target(self, target.ident, element_type)
        elif target_entry is None:
            target_slot = self._alloca_in_entry(element_ir_type, name=self._fresh(target.ident + ".payload"))
            target_entry = (target_slot, element_ir_type, element_type)
            self.env[target.ident] = target_entry
        elif not _method_abi_type_matches(self, target_entry[1], element_ir_type):
            raise L1CodegenError("valueclass loop target has an incompatible physical payload layout")
        target_slot = target_entry[0]
        object_target = isinstance(target_entry[1], ir.PointerType)
        if not object_target:
            self._ensure_valueclass_payload_gc_roots(target.ident, target_slot, element_type, borrowed=False)
        hidden_target_roots = self._valueclass_payload_owned_roots(target_slot) if comprehension is not None and not object_target else ()
        cleanup_roots = (source,) + hidden_target_roots
        cleanup = self._slot_call_cleanup_block(cleanup_roots, target_error)
        self._try_err_block = cleanup
        self._cpy_operand_cleanup_block = cleanup
        index_slot = self._alloca_in_entry(_I64, name=self._fresh("value.loop.index"))
        self.builder.store(ir.Constant(_I64, 0), index_slot)
        function = self.current_function
        condition = function.append_basic_block(self._fresh("value.loop.condition"))
        body = function.append_basic_block(self._fresh("value.loop.body"))
        step = function.append_basic_block(self._fresh("value.loop.step"))
        done = function.append_basic_block(self._fresh("value.loop.done"))
        self.builder.branch(condition)
        self.builder.position_at_end(condition)
        index = self.builder.load(index_slot, name=self._fresh("value.loop.current.index"))
        tuple_source = isinstance(iterable_type, TupleType)
        if tuple_source:
            length = self._slot_call_runtime_call("py_tuple_len", (source,), span=iterable.span)
            more = self.builder.icmp_signed("<", index, length)
            self.builder.cbranch(more, body, done)
            self.builder.position_at_end(body)
        element = self._new_slot_call_root("value.loop.element")
        element_cleanup = self._slot_call_cleanup_block((element,), cleanup)
        self._try_err_block = element_cleanup
        self._cpy_operand_cleanup_block = element_cleanup
        if not tuple_source:
            # One live bounds check and read, NULL at the end. The element
            # root is open on both ways out, so each closes it.
            self._slot_call_runtime_call("py_list_loop_item", (source,), result_slot=element,
                                         suffix_args=(index,), span=iterable.span)
            exhausted = function.append_basic_block(self._fresh("value.loop.exhausted"))
            more = self.builder.icmp_unsigned(
                "!=", self.builder.load(element), ir.Constant(_CSTR, None))
            self.builder.cbranch(more, body, exhausted)
            self.builder.position_at_end(exhausted)
            self._release_slot_call_roots((element,))
            self.builder.branch(done)
            self.builder.position_at_end(body)
        if tuple_source:
            self._slot_call_runtime_call("py_tuple_get", (source,), result_slot=element,
                                         suffix_args=(index,), span=iterable.span)
        if object_target:
            self._emit_release_owned_local_if_flagged(target.ident, target_slot)
            status = self._emit_root_slot_move(
                target_slot,
                element,
            )
            self._slot_call_check_status(status, "valueclass object loop target move", iterable.span)
            flag = self._ensure_owned_local_flag(target.ident, target_slot)
            self.builder.store(ir.Constant(_I1, 1), flag)
        else:
            payload = self._emit_valueclass_payload_from_root(element, element_type)
            self._copy_valueclass_payload(target_slot, payload, element_type)
            self._clear_owned_valueclass_payload(self._valueclass_payload_source(payload)[1])
        self._release_slot_call_roots((element,))
        self._try_err_block = cleanup
        self._cpy_operand_cleanup_block = cleanup
        mark_bound_target(self, target)
        if statement is not None:
            self.loop_stack.append((step, done, self._loop_finally_base()))
            self._emit_stmts(statement.body)
            self.loop_stack.pop()
        else:
            kind, container, generators, tuple_unpacks, level, element_expr, key_expr, value_expr = comprehension
            self._emit_comprehension_after_bind(kind, container, generators, tuple_unpacks, level,
                                                element_expr, key_expr, value_expr)
            emit_loop_step(self, step, done)
        if not self._builder_block_is_terminated():
            self.builder.branch(step)
        self.builder.position_at_end(step)
        current = self.builder.load(index_slot)
        self.builder.store(self.builder.add(current, ir.Constant(_I64, 1)), index_slot)
        self._emit_application_safepoint()
        self.builder.branch(condition)
        self.builder.position_at_end(done)
        self._release_slot_call_roots(cleanup_roots)
        if comprehension is not None and object_target:
            self._emit_release_owned_local_if_flagged(target.ident, target_slot)
        self._try_err_block = previous_error
        self._cpy_operand_cleanup_block = previous_cleanup

    def _emit_loop_source(self, runtime_name: str, value, owned: bool, span):
        """The owned source that the indexed loop over ``value`` reads.

        ``value`` may be an instance of a subclass of its static type: the
        runtime answers the exact container the instance holds, or for a list
        or dict whose class has its own __iter__ an iterator.
        """
        source = self.builder.call(
            self.runtime[runtime_name], [value], name=self._fresh("loop.source"),
        )
        if owned:
            self._gc_release(value)
        self._emit_post_call_err_check(span)
        return source

    def _loop_element_type(self, iter_ty: Type) -> Type:
        """The static type of the items an indexed list or tuple loop reads."""
        if isinstance(iter_ty, ListType):
            return iter_ty.elem
        if isinstance(iter_ty, TupleType) and iter_ty.elems:
            first = iter_ty.elems[0]
            if iter_ty.name == "tuple_variadic" or self._tuple_elems_are_uniform(
                iter_ty.elems, first
            ):
                return first
        return DynType(name="dyn")

    def _emit_drop_loop_owner(self, owner) -> None:
        """Release what a compiler-made (name, slot) of a loop owns."""
        name, slot = owner
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [self._as_gc_ptr(slot[0]), ir.Constant(_CSTR, None)],
        )
        self.builder.store(ir.Constant(_I1, 0), self._ensure_owned_local_flag(name, slot[0]))

    def _emit_for_zip(self, stmt: For) -> None:
        """``for <target> in zip(xs, ys, ...)`` over lists and tuples.

        Each source is evaluated once. A step takes an item of every source
        into a compiler-made name and binds the target only when all have one.
        """
        sources = stmt.iter.args
        names = []
        for source in sources:
            elem_ty = self._loop_element_type(source.ty)
            names.append(Name(span=stmt.span, ty=elem_ty, ident=self._fresh("zip_item")))
        pair = TupleExpr(
            span=stmt.span,
            ty=TupleType(name="tuple", elems=tuple([name.ty for name in names])),
            elems=tuple(names),
        )
        unpack = Assign(span=stmt.span, targets=(stmt.target,), value=pair, annotation=None)
        walk = For(
            span=stmt.span, target=names[0], iter=sources[0], body=stmt.body,
            else_body=(), is_async=False,
        )
        self._emit_for_list_index(
            walk, self._emit_expr(sources[0]), sources[0].ty,
            zipped=tuple([(names[i], sources[i]) for i in range(1, len(names))]),
            zip_unpack=unpack,
        )

    def _emit_zip_source(self, source: Expr):
        """Evaluate one further zip() source: its owner's (name, slot)."""
        value = self._emit_expr(source)
        owned = self._owned_release_needed(value, source)
        if isinstance(source, (ListExpr, TupleExpr)):
            if not owned:
                value = self._gc_retain(value, name=self._fresh("zip.source.retain"))
        else:
            helper = "py_list_loop_source" if isinstance(source.ty, ListType) else "py_tuple_loop_source"
            value = self._emit_loop_source(helper, value, owned, source.span)
        name = self._fresh("zip.source")
        slot = _for_prepare_owned_object_target(self, name, source.ty)
        _for_store_owned_target(self, name, slot, value)
        return name, slot

    def _emit_zip_item(self, name: Name, source_ty: Type, source_slot, index, end_bb, span) -> None:
        """Bind ``name`` to the source's item at ``index``, or leave for ``end_bb``."""
        elem_ty = name.ty
        elem_ir_ty = self._storage_ir_type(elem_ty)
        source = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), self._as_gc_ptr(source_slot[0])],
            name=self._fresh("zip.current"),
        )
        found_bb = self.current_function.append_basic_block(name=self._fresh("zip.found"))
        if isinstance(elem_ir_ty, ir.PointerType):
            slot = _for_prepare_owned_object_target(self, name.ident, elem_ty)
        else:
            slot = (self._alloca_in_entry(elem_ir_ty, name=name.ident + ".addr"), elem_ir_ty, elem_ty)
            self.env[name.ident] = slot
        if (isinstance(source_ty, ListType) and isinstance(elem_ty, IntType)
                and not isinstance(elem_ir_ty, ir.PointerType)):
            present = self.builder.call(
                self.runtime["py_list_loop_i64"], [source, index, slot[0]],
                name=self._fresh("zip.present"),
            )
            self._emit_post_call_err_check(span)
            self.builder.cbranch(
                self.builder.icmp_signed("!=", present, ir.Constant(_I64, 0)), found_bb, end_bb,
            )
            self.builder.position_at_end(found_bb)
            return
        item = self.builder.call(
            self.runtime["py_list_loop_item" if isinstance(source_ty, ListType) else "py_tuple_get"],
            [source, index], name=self._fresh("zip.item"),
        )
        self._emit_post_call_err_check(span)
        self.builder.cbranch(
            self.builder.icmp_unsigned("!=", item, ir.Constant(_CSTR, None)), found_bb, end_bb,
        )
        self.builder.position_at_end(found_bb)
        if isinstance(elem_ir_ty, ir.PointerType):
            _for_store_owned_target(self, name.ident, slot, item)
            return
        native = marshal.marshal_from_object(
            self.builder, self.module, self.runtime, item, elem_ty,
        )
        self.builder.store(native, slot[0])
        self._gc_release(item, self._release_context_label("for-list-element"))

    def _emit_for_list_index(
        self,
        stmt: For,
        iter_val: ir.Value,
        iter_ty: Type,
        source_owned: Optional[bool] = None,
        watched_dict: Optional[ir.Value] = None,
        zipped: tuple = (),
        zip_unpack: Optional[Assign] = None,
    ) -> None:
        """Lower ``for <name> in <list|tuple>:`` via index + length.

        Covers ``ListType`` / ``TupleType`` iters where the runtime
        value is a PyObject* tuple/list. Element type flows from
        ``iter_ty.elem`` (list) or ``DynType`` (tuple — element types
        differ per slot, so we fall back to Dyn here).

        ``watched_dict`` is an owned dict whose key snapshot the list is:
        the loop owns it and fails each step once its size has changed.

        ``zipped`` has a (Name, source expression) for each further source of
        a zip(): every step takes an item of each, in order, ends the loop at
        the first exhausted one and runs ``zip_unpack`` before the body.
        """
        fn = self.current_function
        iter_obj = marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            iter_val,
            iter_ty,
        )
        if source_owned is None:
            source_owned = self._owned_release_needed(iter_val, stmt.iter)
        if isinstance(iter_ty, TupleType) and not isinstance(stmt.iter, TupleExpr):
            iter_obj = self._emit_loop_source("py_tuple_loop_source", iter_obj, source_owned, stmt.iter.span)
        elif isinstance(iter_ty, ListType) and watched_dict is None and not isinstance(stmt.iter, ListExpr):
            iter_obj = self._emit_loop_source("py_list_loop_source", iter_obj, source_owned, stmt.iter.span)
        elif not source_owned:
            iter_obj = self._gc_retain(iter_obj, name=self._fresh("for.lst.retain"))
        # The indexed loop needs the same independent, updateable owner as
        # an iterator. Field reads arrive owned; local reads need a retain so
        # rebinding the source in the body cannot destroy the active list.
        source_name = self._fresh("for.lst.source")
        source_slot = _for_prepare_owned_object_target(self, source_name, iter_ty)
        _for_store_owned_target(self, source_name, source_slot, iter_obj)
        watch = None
        if watched_dict is not None:
            watch = _for_begin_dict_watch(self, watched_dict)
        outer_err = getattr(self, "_try_err_block", None)
        source_err = fn.append_basic_block(name=self._fresh("for.lst.error"))
        self._try_err_block = source_err
        if watch is not None:
            # py_dict_keys may have failed: the dict's owner is set up first.
            self._emit_post_call_err_check(stmt.iter.span)
        zip_sources = [
            (name, source_expr.ty, self._emit_zip_source(source_expr))
            for name, source_expr in zipped
        ]
        get_helper = "py_list_loop_item" if isinstance(iter_ty, ListType) else "py_tuple_get"
        elem_ty = self._loop_element_type(iter_ty)
        n_val = None
        if isinstance(iter_ty, TupleType):
            # Tuple length is immutable; lists must observe each live step.
            n_val = self.builder.call(
                self.runtime["py_tuple_len"],
                [iter_obj],
                name=self._fresh("for.len"),
            )

        idx_slot = self._alloca_in_entry(_I64, name="for.idx.addr")
        self.builder.store(ir.Constant(_I64, 0), idx_slot)

        target_ident = stmt.target.ident
        target_ty = stmt.target.ty
        target_ir_ty = self._storage_ir_type(target_ty)
        existing = self.env.get(target_ident)
        target_is_object = isinstance(target_ir_ty, ir.PointerType) or (
            existing is not None and isinstance(existing[1], ir.PointerType)
        )
        if target_is_object:
            slot = _for_prepare_owned_object_target(
                self,
                target_ident,
                target_ty,
            )
        else:
            slot = existing
            if slot is None:
                alloca = self._alloca_in_entry(
                    target_ir_ty,
                    name=f"{target_ident}.addr",
                )
                self.env[target_ident] = (alloca, target_ir_ty, target_ty)
                slot = self.env[target_ident]
            elif not self._ir_type_matches(slot[1], target_ir_ty):
                raise L1CodegenError(
                    "for-target representation join was not boxed for "
                    f"{target_ident!r}"
                )
        threading_target_kind = self._threading_kind_for_type(elem_ty)
        if threading_target_kind is None and isinstance(stmt.iter, Name):
            threading_target_kind = self._threading_list_elem_flags.get(stmt.iter.ident)
        if threading_target_kind is not None:
            self._threading_env_flags[target_ident] = threading_target_kind
        else:
            self._threading_env_flags.pop(target_ident, None)
        threading_list_elem_kind = self._threading_list_elem_kind_for_type(elem_ty)
        if threading_list_elem_kind is not None:
            self._threading_list_elem_flags[target_ident] = threading_list_elem_kind
        else:
            self._threading_list_elem_flags.pop(target_ident, None)
        self._clear_cpy_for_target_binding(target_ident)

        cond_bb = fn.append_basic_block(name=self._fresh("for.lst.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("for.lst.body"))
        step_bb = fn.append_basic_block(name=self._fresh("for.lst.step"))
        end_bb = fn.append_basic_block(name=self._fresh("for.lst.end"))
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        if watch is not None:
            _for_check_dict_watch(self, watch, stmt.iter.span)
        cur = self.builder.load(idx_slot, name=self._fresh("for.idx"))
        if isinstance(iter_ty, ListType):
            iter_obj = self.builder.call(
                self.runtime["pcc_gc_load_ptr"],
                [ir.Constant(_CSTR, None), self._as_gc_ptr(source_slot[0])],
                name=self._fresh("for.lst.current"),
            )
        target_alloca, target_ir_ty, _ = slot
        native_integer_step = (
            isinstance(iter_ty, ListType)
            and isinstance(elem_ty, IntType)
            and not isinstance(target_ir_ty, ir.PointerType)
        )
        elem_obj = None
        native_slot = None
        if isinstance(iter_ty, ListType) and not native_integer_step:
            # The non-raising getter performs one live bounds/read operation.
            # NULL means exhaustion; Python None remains a non-NULL object.
            # Do not cache the initial size: callbacks can append or shrink.
            elem_obj = self.builder.call(
                self.runtime[get_helper],
                [iter_obj, cur],
                name=self._fresh("for.elem"),
            )
            self._emit_post_call_err_check(stmt.span)
            cond = self.builder.icmp_unsigned(
                "!=", elem_obj, ir.Constant(_CSTR, None),
                name=self._fresh("for.cond"),
            )
        else:
            if native_integer_step:
                # One call checks the live bound and reads the integer.
                native_slot = self._alloca_in_entry(_I64, name="for.elem.i64.addr")
                present = self.builder.call(
                    self.runtime["py_list_loop_i64"],
                    [iter_obj, cur, native_slot],
                    name=self._fresh("for.elem.present"),
                )
                self._emit_post_call_err_check(stmt.span)
                cond = self.builder.icmp_signed(
                    "!=", present, ir.Constant(_I64, 0), name=self._fresh("for.cond"),
                )
            else:
                cond = self.builder.icmp_signed(
                    "<", cur, n_val, name=self._fresh("for.cond"),
                )
        self.builder.cbranch(cond, body_bb, end_bb)

        self.builder.position_at_end(body_bb)
        if elem_obj is None and not native_integer_step:
            iter_obj = self.builder.call(
                self.runtime["pcc_gc_load_ptr"],
                [ir.Constant(_CSTR, None), self._as_gc_ptr(source_slot[0])],
                name=self._fresh("for.lst.current"),
            )
        if native_integer_step:
            # Native-i64 fast path: valid only when the loop-variable slot is
            # itself native i64. Under int-boxing (_int_exprs_are_boxed),
            # _storage_ir_type(IntType) is a PyObject* (boxed PyInt), so the
            # slot is a pointer; storing a raw i64 into it is an "i64 but
            # expected ptr" type error (silently a zero-iteration loop under
            # the self backend). When the slot is boxed, fall through to the
            # boxed path below, which stores the PyObject* element.
            native_val = self.builder.load(native_slot, name=self._fresh("for.elem.i64"))
            self.builder.store(native_val, target_alloca)
        else:
            if elem_obj is None:
                elem_obj = self.builder.call(
                    self.runtime[get_helper],
                    [iter_obj, cur],
                    name=self._fresh("for.elem"),
                )
                self._emit_post_call_err_check(stmt.span)
            if isinstance(target_ir_ty, ir.PointerType):
                _for_store_owned_target(
                    self,
                    target_ident,
                    slot,
                    elem_obj,
                )
            elif self._is_valueclass_payload_type(elem_ty):
                native_val = self._emit_object_to_valueclass_payload(
                    elem_obj,
                    elem_ty,
                )
                if native_val is None:
                    native_val = marshal.marshal_from_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        elem_obj,
                        elem_ty,
                    )
                self.builder.store(native_val, target_alloca)
                self._gc_release(
                    elem_obj,
                    self._release_context_label("for-list-element"),
                )
            else:
                native_val = marshal.marshal_from_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    elem_obj,
                    elem_ty,
                )
                self.builder.store(native_val, target_alloca)
                self._gc_release(
                    elem_obj,
                    self._release_context_label("for-list-element"),
                )
        if self._is_valueclass_payload_type(slot[2]):
            self._ensure_valueclass_payload_gc_roots(
                target_ident,
                target_alloca,
                slot[2],
            )

        zip_owners = []
        if zip_unpack is not None:
            for name, source_ty, source_entry in zip_sources:
                self._emit_zip_item(name, source_ty, source_entry[1], cur, end_bb, stmt.span)
                zip_owners.append(source_entry)
            for name in [stmt.target] + [entry[0] for entry in zip_sources]:
                if isinstance(self.env[name.ident][1], ir.PointerType):
                    zip_owners.append((name.ident, self.env[name.ident]))
            self._emit_stmts((zip_unpack,))
            for owner in zip_owners[len(zip_sources):]:
                self._emit_drop_loop_owner(owner)

        self.loop_stack.append((step_bb, end_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            self.builder.branch(step_bb)

        self.builder.position_at_end(step_bb)
        cur2 = self.builder.load(idx_slot, name=self._fresh("for.idx2"))
        nxt = self.builder.add(
            cur2,
            ir.Constant(_I64, 1),
            name=self._fresh("for.idx.next"),
        )
        self.builder.store(nxt, idx_slot)
        self._emit_application_safepoint()
        self.builder.branch(cond_bb)

        self._try_err_block = outer_err
        self.builder.position_at_end(source_err)
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [self._as_gc_ptr(source_slot[0]), ir.Constant(_CSTR, None)],
        )
        source_flag = self._ensure_owned_local_flag(source_name, source_slot[0])
        self.builder.store(ir.Constant(_I1, 0), source_flag)
        if watch is not None:
            self._emit_release_owned_local_if_flagged(watch[0], watch[1][0])
        for owner in zip_owners:
            self._emit_drop_loop_owner(owner)
        self.builder.branch(outer_err if outer_err is not None else self._ensure_fn_err_exit())

        self.builder.position_at_end(end_bb)
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [self._as_gc_ptr(source_slot[0]), ir.Constant(_CSTR, None)],
        )
        self.builder.store(ir.Constant(_I1, 0), source_flag)
        if watch is not None:
            self._emit_release_owned_local_if_flagged(watch[0], watch[1][0])
        for owner in zip_owners:
            self._emit_drop_loop_owner(owner)

    def _ensure_object_for_target(self, target_ident: str):
        return _for_prepare_owned_object_target(
            self,
            target_ident,
            DynType(name="dyn"),
        )

    def _emit_for_dict_items_direct(self, stmt: For, dict_expr: Expr) -> None:
        target_names = _for_loop_dict_items_target_names(stmt.target)
        if target_names is None:
            raise L1CodegenError("dict.items fast path requires two-name target")
        key_name, value_name = target_names
        dict_val = self._emit_expr(dict_expr)
        source_owned = self._owned_release_needed(dict_val, dict_expr)
        if not isinstance(dict_val.type, ir.PointerType):
            dict_val = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                dict_val,
                dict_expr.ty,
            )
            source_owned = True
        if not source_owned:
            dict_val = self._gc_retain(dict_val, name=self._fresh("for.dict.items.retain"))
        # The dictionary expression can be temporary or rebound in the body.
        # Keep the same independent owner as indexed list iteration, rather
        # than making a live SSA address depend on the source name's slot.
        # Its static type proves no exact dict: a dict subclass may override
        # items(), which the dynamic call below must reach.
        dyn = DynType(name="dyn")
        source_name = self._fresh("for.dict.items.source")
        source_slot = _for_prepare_owned_object_target(self, source_name, dyn)
        _for_store_owned_target(self, source_name, source_slot, dict_val)
        outer_err = getattr(self, "_try_err_block", None)
        source_err = self.current_function.append_basic_block(name=self._fresh("for.dict.items.error"))
        self._try_err_block = source_err
        # Owners of the walked dict, of the items() iterator and of its item.
        entries_name = self._fresh("for.dict.items.entries")
        entries_slot = _for_prepare_owned_object_target(self, entries_name, dyn)
        iter_name = self._fresh("for.dict.items.iter")
        iter_slot = _for_prepare_owned_object_target(self, iter_name, dyn)
        item_name = self._fresh("for.dict.items.item")
        item_slot = _for_prepare_owned_object_target(self, item_name, dyn)
        self._for_unpack_temporary_names.add(item_name)
        idx_slot = self._alloca_in_entry(_I64, name="for.dict.items.idx.addr")
        # The iterator path reaches the shared step edge too, so the entry
        # count lives in a slot rather than an SSA value of the walk block.
        used_slot = self._alloca_in_entry(_I64, name="for.dict.items.used.addr")
        # Its item count at the start: each step fails once that changes.
        size_slot = self._alloca_in_entry(_I64, name="for.dict.items.size.addr")

        key_slot = self._ensure_object_for_target(key_name)
        value_slot = self._ensure_object_for_target(value_name)

        fn = self.current_function
        entries_bb = fn.append_basic_block(name=self._fresh("for.dict.items.walk"))
        call_bb = fn.append_basic_block(name=self._fresh("for.dict.items.call"))
        next_bb = fn.append_basic_block(name=self._fresh("for.dict.items.next"))
        unpack_bb = fn.append_basic_block(name=self._fresh("for.dict.items.unpack"))
        exhausted_bb = fn.append_basic_block(name=self._fresh("for.dict.items.exhausted"))
        match_bb = fn.append_basic_block(name=self._fresh("for.dict.items.match"))
        clear_bb = fn.append_basic_block(name=self._fresh("for.dict.items.clear"))
        cond_bb = fn.append_basic_block(name=self._fresh("for.dict.items.cond"))
        load_bb = fn.append_basic_block(name=self._fresh("for.dict.items.load"))
        bind_bb = fn.append_basic_block(name=self._fresh("for.dict.items.bind"))
        body_bb = fn.append_basic_block(name=self._fresh("for.dict.items.body"))
        step_bb = fn.append_basic_block(name=self._fresh("for.dict.items.step"))
        advance_bb = fn.append_basic_block(name=self._fresh("for.dict.items.advance"))
        end_bb = fn.append_basic_block(name=self._fresh("for.dict.items.end"))

        # The dict whose entries the loop walks: an exact dict itself, or a
        # dict subclass instance's item storage while items() is dict's own.
        # NULL without an exception: call items() and iterate the result,
        # unpacking each item as the ordinary ``k, v = item`` assignment does.
        entries = self.builder.call(
            self.runtime["py_dict_items_loop_source"],
            [dict_val],
            name=self._fresh("for.dict.items.walked"),
        )
        by_entries = self.builder.icmp_unsigned(
            "!=",
            entries,
            ir.Constant(_CSTR, None),
            name=self._fresh("for.dict.items.by_entries"),
        )
        self.builder.cbranch(by_entries, entries_bb, call_bb)

        self.builder.position_at_end(call_bb)
        self._emit_post_call_err_check(stmt.span)
        items_call = Call(
            span=stmt.span,
            ty=dyn,
            func=Attr(span=stmt.span, ty=dyn, obj=Name(span=stmt.span, ty=dyn, ident=source_name), name="items"),
            args=(),
        )
        items_val = self._emit_expr(items_call)
        iterator = self.builder.call(
            self.runtime["py_obj_iter"],
            [items_val],
            name=self._fresh("for.dict.items.iterator"),
        )
        self._gc_release_if_owned(items_val, items_call)
        self._emit_post_call_err_check(stmt.span)
        _for_store_owned_target(self, iter_name, iter_slot, iterator)
        self.builder.branch(next_bb)

        self.builder.position_at_end(next_bb)
        iterator_current = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), self._as_gc_ptr(iter_slot[0])],
            name=self._fresh("for.dict.items.iterator.current"),
        )
        item = self.builder.call(
            self.runtime["py_obj_iter_next"],
            [iterator_current],
            name=self._fresh("for.dict.items.item"),
        )
        item_is_null = self.builder.icmp_unsigned(
            "==",
            item,
            ir.Constant(_CSTR, None),
            name=self._fresh("for.dict.items.item.null"),
        )
        self.builder.cbranch(item_is_null, exhausted_bb, unpack_bb)

        # Exhaustion: no exception, or a StopIteration that ends the loop.
        self.builder.position_at_end(exhausted_bb)
        current_exc = self.builder.call(
            self.runtime["py_current_exception"],
            [],
            name=self._fresh("for.dict.items.exc"),
        )
        self.builder.cbranch(
            self.builder.icmp_unsigned("==", current_exc, ir.Constant(_CSTR, None)),
            end_bb,
            match_bb,
        )
        self.builder.position_at_end(match_bb)
        stop_cls = self.builder.call(
            self.runtime["py_exc_builtin_class"],
            [ir.Constant(_I64, _BUILTIN_EXC_TAG["StopIteration"])],
            name=self._fresh("for.dict.items.stop_cls"),
        )
        stop_match = self.builder.call(
            self.runtime["py_exc_matches"],
            [current_exc, stop_cls],
            name=self._fresh("for.dict.items.stop_match"),
        )
        is_stop = self.builder.icmp_signed(
            "!=",
            stop_match,
            ir.Constant(_I64, 0),
            name=self._fresh("for.dict.items.stop"),
        )
        self.builder.cbranch(is_stop, clear_bb, source_err)
        self.builder.position_at_end(clear_bb)
        self.builder.call(self.runtime["py_clear_exception"], [])
        self.builder.branch(end_bb)

        self.builder.position_at_end(unpack_bb)
        _for_store_owned_target(self, item_name, item_slot, item)
        self._emit_stmts((Assign(
            span=stmt.target.span,
            targets=(stmt.target,),
            value=Name(span=stmt.target.span, ty=dyn, ident=item_name),
            annotation=None,
        ),))
        if not self._builder_block_is_terminated():
            self.builder.branch(body_bb)

        self.builder.position_at_end(entries_bb)
        _for_store_owned_target(self, entries_name, entries_slot, entries)
        n_val = self.builder.call(
            self.runtime["py_dict_entries_used"],
            [entries],
            name=self._fresh("for.dict.items.used"),
        )
        self.builder.store(n_val, used_slot)
        size_val = self.builder.call(
            self.runtime["py_dict_len"],
            [entries],
            name=self._fresh("for.dict.items.size"),
        )
        self.builder.store(size_val, size_slot)
        self.builder.store(ir.Constant(_I64, 0), idx_slot)
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        self.builder.call(
            self.runtime["py_dict_watch_check"],
            [
                self.builder.call(
                    self.runtime["pcc_gc_load_ptr"],
                    [ir.Constant(_CSTR, None), self._as_gc_ptr(entries_slot[0])],
                    name=self._fresh("for.dict.items.watched"),
                ),
                self.builder.load(size_slot, name=self._fresh("for.dict.items.size.cur")),
            ],
            name=self._fresh("for.dict.items.size.ok"),
        )
        self._emit_post_call_err_check(stmt.iter.span)
        cur = self.builder.load(idx_slot, name=self._fresh("for.dict.items.idx"))
        n_val = self.builder.load(used_slot, name=self._fresh("for.dict.items.used.cur"))
        cond = self.builder.icmp_signed(
            "<",
            cur,
            n_val,
            name=self._fresh("for.dict.items.cond.i1"),
        )
        self.builder.cbranch(cond, load_bb, end_bb)

        self.builder.position_at_end(load_bb)
        dict_current = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), self._as_gc_ptr(entries_slot[0])],
            name=self._fresh("for.dict.items.source.current"),
        )
        key_obj = self.builder.call(
            self.runtime["py_dict_entry_key_at"],
            [dict_current, cur],
            name=self._fresh("for.dict.items.key"),
        )
        key_is_null = self.builder.icmp_unsigned(
            "==",
            key_obj,
            ir.Constant(_CSTR, None),
            name=self._fresh("for.dict.items.key.null"),
        )
        self.builder.cbranch(key_is_null, step_bb, bind_bb)

        self.builder.position_at_end(bind_bb)
        _for_store_owned_target(self, key_name, key_slot, key_obj)
        # Replacing the previous key can run a finalizer and relocate source.
        dict_current = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), self._as_gc_ptr(entries_slot[0])],
            name=self._fresh("for.dict.items.source.current"),
        )
        value_obj = self.builder.call(
            self.runtime["py_dict_entry_value_at"],
            [dict_current, cur],
            name=self._fresh("for.dict.items.value"),
        )
        self._emit_post_call_err_check(stmt.span)
        _for_store_owned_target(self, value_name, value_slot, value_obj)
        self.builder.branch(body_bb)

        self.builder.position_at_end(body_bb)
        self.loop_stack.append((step_bb, end_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            self.builder.branch(step_bb)

        self.builder.position_at_end(step_bb)
        self._emit_application_safepoint()
        self.builder.cbranch(by_entries, advance_bb, next_bb)

        self.builder.position_at_end(advance_bb)
        cur2 = self.builder.load(idx_slot, name=self._fresh("for.dict.items.idx2"))
        nxt = self.builder.add(
            cur2,
            ir.Constant(_I64, 1),
            name=self._fresh("for.dict.items.next"),
        )
        self.builder.store(nxt, idx_slot)
        self.builder.branch(cond_bb)

        self._try_err_block = outer_err
        self.builder.position_at_end(source_err)
        self._emit_release_owned_local_if_flagged(item_name, item_slot[0])
        self._emit_release_owned_local_if_flagged(iter_name, iter_slot[0])
        self._emit_release_owned_local_if_flagged(entries_name, entries_slot[0])
        self._emit_release_owned_local_if_flagged(source_name, source_slot[0])
        self.builder.branch(outer_err if outer_err is not None else self._ensure_fn_err_exit())

        self.builder.position_at_end(end_bb)
        self._emit_release_owned_local_if_flagged(item_name, item_slot[0])
        self._emit_release_owned_local_if_flagged(iter_name, iter_slot[0])
        self._emit_release_owned_local_if_flagged(entries_name, entries_slot[0])
        self._emit_release_owned_local_if_flagged(source_name, source_slot[0])

    def _emit_for_obj_index(self, stmt: For, iter_val: ir.Value) -> None:
        """DynType for-loop: iterate by index using ``py_obj_len`` +
        ``py_obj_getitem``. Each iteration binds the target to a
        PyObject*; downstream callers see it as DynType."""
        fn = self.current_function
        source_owned = self._owned_release_needed(iter_val, stmt.iter)
        # If inference pegged the iter as DynType but the IR value is
        # a native scalar (i1 from a short-circuit ``or`` branch,
        # i64 from an unboxed DynType int, etc.), box before calling
        # py_obj_len — the helper expects a pointer operand.
        if not isinstance(iter_val.type, ir.PointerType):
            iter_val = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                iter_val,
                stmt.iter.ty,
            )
            source_owned = True
        if not source_owned:
            iter_val = self._gc_retain(iter_val, name=self._fresh("for.obj.source.retain"))
        source_name = self._fresh("for.obj.source")
        source_slot = _for_prepare_owned_object_target(self, source_name, stmt.iter.ty)
        _for_store_owned_target(self, source_name, source_slot, iter_val)
        outer_err = getattr(self, "_try_err_block", None)
        source_err = fn.append_basic_block(name=self._fresh("for.obj.source.error"))
        self._try_err_block = source_err
        n_val = self.builder.call(
            self.runtime["py_obj_len"],
            [iter_val],
            name=self._fresh("for.obj.len"),
        )
        idx_slot = self._alloca_in_entry(_I64, name="for.obj.idx.addr")
        self.builder.store(ir.Constant(_I64, 0), idx_slot)

        target_ident = stmt.target.ident
        slot = _for_prepare_owned_object_target(
            self,
            target_ident,
            stmt.target.ty,
        )

        cond_bb = fn.append_basic_block(name=self._fresh("for.obj.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("for.obj.body"))
        step_bb = fn.append_basic_block(name=self._fresh("for.obj.step"))
        end_bb = fn.append_basic_block(name=self._fresh("for.obj.end"))
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        cur = self.builder.load(idx_slot, name=self._fresh("for.obj.idx"))
        cond = self.builder.icmp_signed(
            "<",
            cur,
            n_val,
            name=self._fresh("for.obj.cond.i1"),
        )
        self.builder.cbranch(cond, body_bb, end_bb)

        self.builder.position_at_end(body_bb)
        # Box the index as a PyObject* int for py_obj_getitem.
        idx_box = self.builder.call(
            self.runtime["py_int_from_i64"],
            [cur],
            name=self._fresh("for.obj.idx.box"),
        )
        elem = self.builder.call(
            self.runtime["py_obj_getitem"],
            [self.builder.load(source_slot[0], name=self._fresh("for.obj.source.current")), idx_box],
            name=self._fresh("for.obj.elem"),
        )
        self._gc_release(
            idx_box,
            self._release_context_label("for-index-box"),
        )
        self._emit_post_call_err_check(stmt.span)
        _for_store_owned_target(self, target_ident, slot, elem)
        self.loop_stack.append((step_bb, end_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            self.builder.branch(step_bb)

        self.builder.position_at_end(step_bb)
        cur2 = self.builder.load(idx_slot, name=self._fresh("for.obj.idx2"))
        nxt = self.builder.add(
            cur2,
            ir.Constant(_I64, 1),
            name=self._fresh("for.obj.next"),
        )
        self.builder.store(nxt, idx_slot)
        self._emit_application_safepoint()
        self.builder.branch(cond_bb)

        self._try_err_block = outer_err
        self.builder.position_at_end(source_err)
        self._emit_release_owned_local_if_flagged(source_name, source_slot[0])
        self.builder.branch(outer_err if outer_err is not None else self._ensure_fn_err_exit())
        self.builder.position_at_end(end_bb)
        self._emit_release_owned_local_if_flagged(source_name, source_slot[0])

    def _emit_for_obj_iterator(self, stmt: For, iter_val: ir.Value) -> None:
        """DynType for-loop through the native iterator protocol."""
        fn = self.current_function
        source_owned = self._owned_release_needed(iter_val, stmt.iter)
        if not isinstance(iter_val.type, ir.PointerType):
            iter_val = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                iter_val,
                stmt.iter.ty,
            )
            source_owned = True
        source_root = None
        if source_owned:
            source_root = self._enter_container_temp_root(
                iter_val, self._fresh("for.obj.source")
            )
        private_cursor = None
        if len(self._generator_ctx_stack) == 0:
            # This activation-local scalar can never escape or cross a
            # generator resume. The existing iterator owner becomes the
            # independently retained exact-list root or ordinary iterator.
            private_cursor = self._alloca_in_entry(
                _I64, name=self._fresh("for.obj.private.cursor"))
            iterator = self.builder.call(
                self.runtime["py_obj_private_for_begin"],
                [iter_val, self._as_gc_ptr(private_cursor)],
                name=self._fresh("for.obj.iter"),
            )
        else:
            iterator = self.builder.call(
                self.runtime["py_obj_iter"],
                [iter_val],
                name=self._fresh("for.obj.iter"),
            )
        iter_slot = None
        owned_iter_name = None
        generator_iter_slot = None
        if len(self._generator_ctx_stack) > 0:
            hidden = self._generator_for_iter_name(stmt)
            frame_entry = self._generator_ctx_stack[-1]["frame_slots"].get(hidden)
            if frame_entry is None:
                raise L1CodegenError("generator for-loop missing iterator frame slot")
            iter_slot = frame_entry[1]
            generator_iter_slot = iter_slot
            self._bind_generator_for_iterator(iter_slot, iterator)
        else:
            # py_obj_iter returns an owned GC object.  A plain function used
            # to keep it only in an SSA value, so a tracing step during a
            # long loop could not prove the iterator live and the loop also
            # leaked the owned reference at exhaustion.  Give it the same
            # updateable rooted-local contract as an ordinary object binding.
            owned_iter_name = self._fresh("for.obj.iter.owner")
            iter_slot = self._alloca_in_entry(
                _CSTR,
                name=self._fresh("for.obj.iter.root"),
            )
            self._store_entry_initializer(iter_slot, ir.Constant(_CSTR, None))
            self.env[owned_iter_name] = (
                iter_slot,
                _CSTR,
                DynType(name="dyn"),
            )
            # A module-level loop still needs this private iterator rooted;
            # its target may be global, but this slot never is.
            self._ensure_local_gc_frame_root(
                owned_iter_name,
                iter_slot,
                _CSTR,
                allow_module=True,
            )
            self.builder.call(
                self.runtime["pcc_gc_store_root_take"],
                [iter_slot, iterator],
            )
            self._owned_local_names.add(owned_iter_name)
            self._owned_local_has_value.add(owned_iter_name)
            owned_flag = self._ensure_owned_local_flag(
                owned_iter_name,
                iter_slot,
            )
            self.builder.store(ir.Constant(_I1, 1), owned_flag)

        # The iterator now owns its source and has a rooted lifetime. Consume
        # the iterable expression's separate owner on success and failure;
        # otherwise a field getter retains the entire completed task tree.
        if source_root is not None:
            self._leave_container_temp_root(source_root)
            self._gc_release(iter_val, self._release_context_label("for.source"))
        self._emit_post_call_err_check(stmt.span)

        # An error in the loop leaves it before an enclosing handler runs, so
        # the hidden iterator is released on the way to that handler.
        outer_err = getattr(self, "_try_err_block", None)
        iterator_err = fn.append_basic_block(name=self._fresh("for.obj.iter.error"))
        self._try_err_block = iterator_err

        target_ident = stmt.target.ident
        slot = _for_prepare_owned_object_target(
            self,
            target_ident,
            stmt.target.ty,
        )

        header_bb = fn.append_basic_block(name=self._fresh("for.obj.next"))
        body_bb = fn.append_basic_block(name=self._fresh("for.obj.body"))
        latch_bb = fn.append_basic_block(name=self._fresh("for.obj.latch"))
        maybe_end_bb = fn.append_basic_block(name=self._fresh("for.obj.maybe_end"))
        clear_bb = fn.append_basic_block(name=self._fresh("for.obj.clear"))
        propagate_bb = fn.append_basic_block(name=self._fresh("for.obj.propagate"))
        end_bb = fn.append_basic_block(name=self._fresh("for.obj.end"))

        self.builder.branch(header_bb)
        self.builder.position_at_end(header_bb)
        if private_cursor is not None:
            item = self.builder.call(
                self.runtime["py_obj_private_for_next"],
                [self._as_gc_ptr(iter_slot), self._as_gc_ptr(private_cursor)],
                name=self._fresh("for.obj.item"),
            )
        else:
            iterator_cur = iterator
            if iter_slot is not None:
                iterator_cur = self.builder.call(
                    self.runtime["pcc_gc_load_ptr"],
                    [ir.Constant(_CSTR, None), iter_slot],
                    name=self._fresh("for.obj.iter.cur"),
                )
            item = self.builder.call(
                self.runtime["py_obj_iter_next"],
                [iterator_cur],
                name=self._fresh("for.obj.item"),
            )
        is_null = self.builder.icmp_unsigned(
            "==",
            item,
            ir.Constant(_CSTR, None),
            name=self._fresh("for.obj.null"),
        )
        self.builder.cbranch(is_null, maybe_end_bb, body_bb)

        self.builder.position_at_end(body_bb)
        _for_store_owned_target(self, target_ident, slot, item)
        self.loop_stack.append((latch_bb, end_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            self.builder.branch(latch_bb)

        self.builder.position_at_end(latch_bb)
        self._emit_application_safepoint()
        self.builder.branch(header_bb)

        self.builder.position_at_end(maybe_end_bb)
        current_exc = self.builder.call(
            self.runtime["py_current_exception"],
            [],
            name=self._fresh("for.obj.cur_exc"),
        )
        match_error_bb = fn.append_basic_block(self._fresh("for.obj.match_error"))
        self.builder.cbranch(
            self.builder.icmp_unsigned("==", current_exc, ir.Constant(_CSTR, None)),
            end_bb, match_error_bb,
        )
        self.builder.position_at_end(match_error_bb)
        stop_cls = self.builder.call(
            self.runtime["py_exc_builtin_class"],
            [ir.Constant(_I64, _BUILTIN_EXC_TAG["StopIteration"])],
            name=self._fresh("for.obj.stop_cls"),
        )
        match_i64 = self.builder.call(
            self.runtime["py_exc_matches"],
            [current_exc, stop_cls],
            name=self._fresh("for.obj.stop_match"),
        )
        is_stop = self.builder.icmp_signed(
            "!=",
            match_i64,
            ir.Constant(_I64, 0),
            name=self._fresh("for.obj.stop_i1"),
        )
        self.builder.cbranch(is_stop, clear_bb, propagate_bb)

        self.builder.position_at_end(clear_bb)
        self.builder.call(self.runtime["py_clear_exception"], [])
        self.builder.branch(end_bb)

        self.builder.position_at_end(propagate_bb)
        # The iterator's error passes through this frame at the iterable,
        # where CPython's FOR_ITER is.
        self._emit_exception_frame(
            self.builder.call(self.runtime["py_current_exception"], [], name=self._fresh("for.frame.exc")),
            getattr(stmt.iter, "span", None) or getattr(stmt, "span", None),
        )
        self.builder.branch(iterator_err)

        self._try_err_block = outer_err
        self.builder.position_at_end(iterator_err)
        if owned_iter_name is not None:
            self._emit_release_owned_local_if_flagged(
                owned_iter_name,
                iter_slot,
            )
        if generator_iter_slot is not None:
            self._clear_generator_for_iterator(generator_iter_slot)
        self.builder.branch(outer_err if outer_err is not None else self._ensure_fn_err_exit())

        self.builder.position_at_end(end_bb)
        if owned_iter_name is not None:
            self._emit_release_owned_local_if_flagged(
                owned_iter_name,
                iter_slot,
            )
        if generator_iter_slot is not None:
            self._clear_generator_for_iterator(generator_iter_slot)

    def _emit_for_str_chars(self, stmt: For, iter_val: ir.Value) -> None:
        """StrType for-loop over codepoints with a byte cursor.

        ``py_str_loop_source`` gives the walk's source: an exact str, whose
        loop index is the byte offset of the next character, or, for a str
        subclass instance (a str annotation admits one, and its class may
        define ``__iter__``), the iterator ``iter(s)`` returns. Each step is
        one ``py_str_loop_next``.  Slicing by codepoint index rescanned a
        non-ASCII string from its first byte on every iteration.
        """
        fn = self.current_function
        source_owned = self._owned_release_needed(iter_val, stmt.iter)
        source = self.builder.call(
            self.runtime["py_str_loop_source"], [iter_val],
            name=self._fresh("for.str.source.walk"),
        )
        self._emit_post_call_err_check(
            getattr(stmt.iter, "span", None) or stmt.span,
            pinned_release_on_error=((iter_val, True),) if source_owned else (),
        )
        if source_owned:
            self._gc_release(iter_val)
        iter_val = source
        source_name = self._fresh("for.str.source")
        source_slot = _for_prepare_owned_object_target(self, source_name, stmt.iter.ty)
        _for_store_owned_target(self, source_name, source_slot, iter_val)
        outer_err = getattr(self, "_try_err_block", None)
        source_err = fn.append_basic_block(name=self._fresh("for.str.source.error"))
        self._try_err_block = source_err
        idx_slot = self._alloca_in_entry(_I64, name="for.str.idx.addr")
        self.builder.store(ir.Constant(_I64, 0), idx_slot)

        target_ident = stmt.target.ident
        slot = _for_prepare_owned_object_target(
            self,
            target_ident,
            stmt.target.ty,
        )

        cond_bb = fn.append_basic_block(name=self._fresh("for.str.cond"))
        exhausted_bb = fn.append_basic_block(name=self._fresh("for.str.exhausted"))
        body_bb = fn.append_basic_block(name=self._fresh("for.str.body"))
        step_bb = fn.append_basic_block(name=self._fresh("for.str.step_bb"))
        end_bb = fn.append_basic_block(name=self._fresh("for.str.end"))
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        ch = self.builder.call(
            self.runtime["py_str_loop_next"],
            [
                self.builder.load(source_slot[0], name=self._fresh("for.str.source.current")),
                self.builder.bitcast(idx_slot, _CSTR, name=self._fresh("for.str.cursor")),
            ],
            name=self._fresh("for.str.ch"),
        )
        done = self.builder.icmp_unsigned(
            "==", ch, ir.Constant(ch.type, None), name=self._fresh("for.str.done"),
        )
        self.builder.cbranch(done, exhausted_bb, body_bb)

        self.builder.position_at_end(exhausted_bb)
        self._emit_post_call_err_check(stmt.span)
        self.builder.branch(end_bb)

        self.builder.position_at_end(body_bb)
        _for_store_owned_target(self, target_ident, slot, ch)
        self.loop_stack.append((step_bb, end_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            self.builder.branch(step_bb)

        self.builder.position_at_end(step_bb)
        self._emit_application_safepoint()
        self.builder.branch(cond_bb)

        self._try_err_block = outer_err
        self.builder.position_at_end(source_err)
        self._emit_release_owned_local_if_flagged(source_name, source_slot[0])
        self.builder.branch(outer_err if outer_err is not None else self._ensure_fn_err_exit())
        self.builder.position_at_end(end_bb)
        self._emit_release_owned_local_if_flagged(source_name, source_slot[0])

    def _emit_for_native_iterator(
        self,
        stmt: For,
        iter_val: ir.Value,
        class_hint: str,
    ) -> None:
        iter_info = self._resolve_method_mro(class_hint, "__iter__")
        if iter_info is None:
            return self._emit_for_obj_index(stmt, iter_val)
        iter_fn = iter_info.methods["__iter__"]
        source_owned = self._owned_release_needed(iter_val, stmt.iter)
        source_root = None
        if source_owned:
            source_root = self._enter_container_temp_root(iter_val, self._fresh("for.iter.source"))
        source_outer_err = self._current_try_err_block()
        source_err = None
        if source_root is not None:
            # Direct method calls perform their own post-call check before
            # control returns here. An owned iterable's temporary root must
            # unwind on that edge, including inside another active loop.
            source_err = self.current_function.append_basic_block(
                name=self._fresh("for.iter.source.error")
            )
            self._try_err_block = source_err
        iterator = self._emit_direct_method_call(
            iter_fn,
            iter_val,
            iter_info,
            "__iter__",
            (),
        )
        self._try_err_block = source_outer_err
        if source_err is not None:
            source_success = self.builder._block
            self.builder.position_at_end(source_err)
            self._leave_container_temp_root(source_root)
            self._gc_release(iter_val, self._release_context_label("for.iter.source.error"))
            self.builder.branch(
                source_outer_err if source_outer_err is not None else self._ensure_fn_err_exit()
            )
            self.builder.position_at_end(source_success)
        iter_fd = self.class_lowering._find_method_def(
            iter_info.name,
            "__iter__",
        )
        iterator_hint = class_hint
        if iter_fd is not None:
            ann_hint = self._class_hint_from_annotation(iter_fd.return_ty)
            if ann_hint is not None:
                iterator_hint = ann_hint
        next_info = self._resolve_method_mro(iterator_hint, "__next__")
        if next_info is None:
            if source_root is not None:
                self._leave_container_temp_root(source_root)
                self._gc_release(iter_val, self._release_context_label("for.iter.source"))
            return self._emit_for_obj_index(stmt, iterator)
        next_fn = next_info.methods["__next__"]
        # Inside a generator the iterator must live in the persisted
        # frame slot (same idiom as _emit_for_obj_iterator): the raw SSA
        # value does not dominate the loop header once the generator
        # transform splits the body at yields, and the suspended frame
        # must keep the iterator GC-visible across resumes.
        iter_slot = None
        owned_iter_name = None
        generator_iter_slot = None
        if len(self._generator_ctx_stack) > 0:
            hidden = self._generator_for_iter_name(stmt)
            frame_entry = self._generator_ctx_stack[-1]["frame_slots"].get(hidden)
            if frame_entry is None:
                raise L1CodegenError("generator for-loop missing iterator frame slot")
            iter_slot = frame_entry[1]
            generator_iter_slot = iter_slot
            self._bind_generator_for_iterator(iter_slot, iterator)
        else:
            owned_iter_name = self._fresh("for.iter.owner")
            iterator_slot = _for_prepare_owned_object_target(
                self, owned_iter_name, DynType(name="dyn")
            )
            _for_store_owned_target(self, owned_iter_name, iterator_slot, iterator)
            iter_slot = iterator_slot[0]
        if source_root is not None:
            self._leave_container_temp_root(source_root)
            self._gc_release(iter_val, self._release_context_label("for.iter.source"))
        self._emit_post_call_err_check(stmt.span)

        outer_err = getattr(self, "_try_err_block", None)
        iterator_err = None
        if owned_iter_name is not None:
            iterator_err = self.current_function.append_basic_block(name=self._fresh("for.iter.owner.error"))
            # Errors from the loop body also unwind the hidden iterator owner,
            # including an exception caught by an enclosing handler.
            self._try_err_block = iterator_err
        next_fd = self.class_lowering._find_method_def(
            next_info.name,
            "__next__",
        )
        next_target_ty: Type = DynType(name="dyn")
        if next_fd is not None and isinstance(next_fd.return_ty, Type):
            next_target_ty = next_fd.return_ty
        target_ty: Type = stmt.target.ty
        if isinstance(target_ty, DynType) and self.env.get(stmt.target.ident) is None:
            target_ty = next_target_ty
        target_ir_ty = (
            _CSTR
            if isinstance(target_ty, IntType) and self._int_exprs_are_boxed()
            else self._storage_ir_type(target_ty)
        )

        target_ident = stmt.target.ident
        existing = self.env.get(target_ident)
        if isinstance(target_ir_ty, ir.PointerType) or (
            existing is not None and isinstance(existing[1], ir.PointerType)
        ):
            slot = _for_prepare_owned_object_target(
                self,
                target_ident,
                target_ty,
            )
            target_ir_ty = _CSTR
        else:
            slot = existing
            if slot is None:
                alloca = self._alloca_in_entry(
                    target_ir_ty,
                    name=f"{target_ident}.addr",
                )
                self.env[target_ident] = (alloca, target_ir_ty, target_ty)
                slot = self.env[target_ident]
            elif not self._ir_type_matches(slot[1], target_ir_ty):
                raise L1CodegenError(
                    "native iterator target requires an object representation "
                    f"join for {target_ident!r}"
                )
            self._clear_cpy_for_target_binding(target_ident)

        fn = self.current_function
        header_bb = fn.append_basic_block(name=self._fresh("for.iter.header"))
        body_bb = fn.append_basic_block(name=self._fresh("for.iter.body"))
        latch_bb = fn.append_basic_block(name=self._fresh("for.iter.latch"))
        err_bb = fn.append_basic_block(name=self._fresh("for.iter.err"))
        after_bb = fn.append_basic_block(name=self._fresh("for.iter.after"))

        self.builder.branch(header_bb)
        self.builder.position_at_end(header_bb)
        iterator_cur = iterator
        if iter_slot is not None:
            iterator_cur = self.builder.call(
                self.runtime["pcc_gc_load_ptr"],
                [ir.Constant(_CSTR, None), self._as_gc_ptr(iter_slot)],
                name=self._fresh("for.iter.cur"),
            )
        prev_err_block = getattr(self, "_try_err_block", None)
        self._try_err_block = err_bb
        item = self._emit_direct_method_call(
            next_fn,
            iterator_cur,
            next_info,
            "__next__",
            (),
        )
        self._try_err_block = prev_err_block
        if isinstance(target_ir_ty, ir.PointerType):
            if not isinstance(item.type, ir.PointerType):
                item = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    item,
                    next_target_ty,
                )
            _for_store_owned_target(self, target_ident, slot, item)
        else:
            if item.type != target_ir_ty:
                item = self._coerce(item, next_target_ty, target_ty)
            self.builder.store(item, slot[0])
        self.builder.branch(body_bb)

        self.builder.position_at_end(body_bb)
        self.loop_stack.append((latch_bb, after_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            self.builder.branch(latch_bb)

        self.builder.position_at_end(latch_bb)
        self._emit_application_safepoint()
        self.builder.branch(header_bb)

        self.builder.position_at_end(err_bb)
        current_exc = self.builder.call(
            self.runtime["py_current_exception"],
            [],
            name=self._fresh("for.iter.cur_exc"),
        )
        stop_cls = self.builder.call(
            self.runtime["py_exc_builtin_class"],
            [ir.Constant(_I64, _BUILTIN_EXC_TAG["StopIteration"])],
            name=self._fresh("for.iter.stop_cls"),
        )
        match_i64 = self.builder.call(
            self.runtime["py_exc_matches"],
            [current_exc, stop_cls],
            name=self._fresh("for.iter.stop_match"),
        )
        is_stop = self.builder.icmp_signed(
            "!=",
            match_i64,
            ir.Constant(_I64, 0),
            name=self._fresh("for.iter.stop_i1"),
        )
        clear_bb = fn.append_basic_block(name=self._fresh("for.iter.clear"))
        propagate_bb = fn.append_basic_block(name=self._fresh("for.iter.propagate"))
        self.builder.cbranch(is_stop, clear_bb, propagate_bb)
        self.builder.position_at_end(clear_bb)
        self.builder.call(self.runtime["py_clear_exception"], [])
        self.builder.branch(after_bb)
        self.builder.position_at_end(propagate_bb)
        outer = prev_err_block or self._ensure_fn_err_exit()
        self.builder.branch(outer)

        self._try_err_block = outer_err
        if iterator_err is not None:
            self.builder.position_at_end(iterator_err)
            self._emit_release_owned_local_if_flagged(owned_iter_name, iter_slot)
            self.builder.branch(outer_err if outer_err is not None else self._ensure_fn_err_exit())

        self.builder.position_at_end(after_bb)
        if owned_iter_name is not None:
            self._emit_release_owned_local_if_flagged(owned_iter_name, iter_slot)
        if generator_iter_slot is not None:
            self._clear_generator_for_iterator(generator_iter_slot)

    def _bind_generator_for_iterator(self, iter_slot, iterator) -> None:
        """Move a new owned iterator into a generator's hidden loop slot.

        The slot is a rooted local saved with the frame. Each entry of the
        loop statement creates a new iterator, and the slot can still hold
        the previous one (a loop left by an exception the generator caught),
        so the store releases the old owner instead of overwriting it.
        """
        self.builder.call(
            self.runtime["pcc_gc_store_root_take"],
            [iter_slot, iterator],
        )

    def _clear_generator_for_iterator(self, iter_slot) -> None:
        """Release a generator loop's iterator when the loop exits.

        CPython drops the iterator at exhaustion, ``break`` or an error from
        ``next``; the suspended frame must not keep it (and its source)
        alive until the generator finishes.
        """
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [iter_slot, ir.Constant(_CSTR, None)],
        )

    def _emit_async_for(self, stmt: For) -> None:
        if isinstance(stmt.target, TupleExpr):
            stmt = self._normalise_for_tuple_target(stmt)
        if not isinstance(stmt.target, Name):
            raise NotImplementedError(
                "Layer 1 async for target must be a plain Name or TupleExpr"
            )
        class_hint = self._class_hint_for_expr(stmt.iter)
        if class_hint is None:
            raise NotImplementedError(
                "Layer 1 async for needs a pcc-native async iterator"
            )
        aiter_info = self._resolve_method_mro(class_hint, "__aiter__")
        if aiter_info is None:
            raise NotImplementedError("async iterator needs __aiter__")
        aiter_fn = aiter_info.methods.get("__aiter__")
        if aiter_fn is None:
            raise NotImplementedError("async iterator needs __aiter__")

        # As for a synchronous loop, the class only names the methods a
        # low-level ABI calls directly; the live objects select any others.
        direct = self._method_keeps_low_level_abi(aiter_info, "__aiter__")
        src_obj = self._emit_expr(stmt.iter)
        if direct:
            iterator = self._emit_direct_method_call(
                aiter_fn,
                src_obj,
                aiter_info,
                "__aiter__",
                (),
            )
        else:
            iterator = self.builder.call(
                self.runtime["py_obj_async_iter"], [src_obj],
                name=self._fresh("async.for.iterator"),
            )
        owner_name = None
        generator_iter_slot = None
        if self._generator_ctx_stack:
            hidden = self._generator_for_iter_name(stmt)
            frame_entry = self._generator_ctx_stack[-1]["frame_slots"].get(hidden)
            if frame_entry is None:
                raise L1CodegenError("generator async for-loop missing iterator frame slot")
            iterator_slot = frame_entry[1]
            generator_iter_slot = iterator_slot
            self._bind_generator_for_iterator(iterator_slot, iterator)
        else:
            owner_name = self._fresh("async.for.iterator.owner")
            owner_slot = _for_prepare_owned_object_target(self, owner_name, DynType(name="dyn"))
            _for_store_owned_target(self, owner_name, owner_slot, iterator)
            iterator_slot = owner_slot[0]
        self._gc_release_if_owned(src_obj, stmt.iter)
        outer_err = getattr(self, "_try_err_block", None)
        owner_err = self.current_function.append_basic_block(name=self._fresh("async.for.owner.error"))
        self._try_err_block = owner_err
        if direct:
            iterator_hint = class_hint
            aiter_fd = self.class_lowering._find_method_def(
                aiter_info.name,
                "__aiter__",
            )
            if aiter_fd is not None:
                ann_hint = self._class_hint_from_annotation(aiter_fd.return_ty)
                if ann_hint is not None:
                    iterator_hint = ann_hint
            anext_info = self._resolve_method_mro(iterator_hint, "__anext__")
            if anext_info is None:
                raise NotImplementedError("async iterator needs __anext__")
            anext_fn = anext_info.methods.get("__anext__")
            if anext_fn is None:
                raise NotImplementedError("async iterator needs __anext__")
        else:
            self._emit_post_call_err_check(stmt.span)

        target_ident = stmt.target.ident
        slot = _for_prepare_owned_object_target(
            self,
            target_ident,
            stmt.target.ty,
        )

        fn = self.current_function
        header_bb = fn.append_basic_block(name=self._fresh("async.for.next"))
        body_bb = fn.append_basic_block(name=self._fresh("async.for.body"))
        latch_bb = fn.append_basic_block(name=self._fresh("async.for.latch"))
        err_bb = fn.append_basic_block(name=self._fresh("async.for.err"))
        clear_bb = fn.append_basic_block(name=self._fresh("async.for.clear"))
        propagate_bb = fn.append_basic_block(name=self._fresh("async.for.propagate"))
        end_bb = fn.append_basic_block(name=self._fresh("async.for.end"))

        self.builder.branch(header_bb)
        self.builder.position_at_end(header_bb)
        prev_err_block = getattr(self, "_try_err_block", None)
        self._try_err_block = err_bb
        current = self.builder.load(iterator_slot, name=self._fresh("async.for.iterator.current"))
        if direct:
            next_coro = self._emit_direct_method_call(
                anext_fn, current, anext_info, "__anext__", (),
            )
        else:
            next_coro = self.builder.call(
                self.runtime["py_obj_async_next"], [current], name=self._fresh("async.for.awaitable"),
            )
            self._emit_post_call_err_check(stmt.span)
        item = self.builder.call(
            self.runtime["py_await"],
            [next_coro],
            name=self._fresh("async.for.item"),
        )
        self._emit_post_call_err_check(stmt.span)
        self._try_err_block = prev_err_block
        self.builder.branch(body_bb)

        self.builder.position_at_end(body_bb)
        _for_store_owned_target(self, target_ident, slot, item)
        self.loop_stack.append((latch_bb, end_bb, self._loop_finally_base()))
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        self.loop_stack.pop()
        if not self._builder_block_is_terminated():
            self.builder.branch(latch_bb)

        self.builder.position_at_end(latch_bb)
        self._emit_application_safepoint()
        self.builder.branch(header_bb)

        self.builder.position_at_end(err_bb)
        current_exc = self.builder.call(
            self.runtime["py_current_exception"],
            [],
            name=self._fresh("async.for.cur_exc"),
        )
        stop_cls = self.builder.call(
            self.runtime["py_exc_builtin_class"],
            [ir.Constant(_I64, _BUILTIN_EXC_TAG["StopAsyncIteration"])],
            name=self._fresh("async.for.stop_cls"),
        )
        match_i64 = self.builder.call(
            self.runtime["py_exc_matches"],
            [current_exc, stop_cls],
            name=self._fresh("async.for.stop_match"),
        )
        is_stop = self.builder.icmp_signed(
            "!=",
            match_i64,
            ir.Constant(_I64, 0),
            name=self._fresh("async.for.stop_i1"),
        )
        self.builder.cbranch(is_stop, clear_bb, propagate_bb)

        self.builder.position_at_end(clear_bb)
        self.builder.call(self.runtime["py_clear_exception"], [])
        self.builder.branch(end_bb)

        self.builder.position_at_end(propagate_bb)
        outer = prev_err_block or self._ensure_fn_err_exit()
        self.builder.branch(outer)

        self.builder.position_at_end(end_bb)
        self._try_err_block = outer_err
        if owner_name is not None:
            self._emit_release_owned_local_if_flagged(owner_name, iterator_slot)
        if generator_iter_slot is not None:
            self._clear_generator_for_iterator(generator_iter_slot)
        owner_cont = self.builder.block
        self.builder.position_at_end(owner_err)
        if owner_name is not None:
            self._emit_release_owned_local_if_flagged(owner_name, iterator_slot)
        if generator_iter_slot is not None:
            self._clear_generator_for_iterator(generator_iter_slot)
        self.builder.branch(outer_err if outer_err is not None else self._ensure_fn_err_exit())
        self.builder.position_at_end(owner_cont)

    def _emit_for(self, stmt: For) -> None:
        """Push the loop under lowering so the for-target join analysis can
        locate its position in the enclosing function body, then lower it."""
        if (self.current_func_def is None
                and getattr(self, "_class_namespace_context", None) is None):
            targets = [stmt.target]
            while targets:
                target = targets.pop()
                if isinstance(target, (TupleExpr, ListExpr)):
                    targets.extend(target.elems)
                elif isinstance(target, Name):
                    entry = self._module_globals.get(target.ident)
                    if entry is not None:
                        self.env[target.ident] = (entry[0], entry[0].value_type, entry[1])
        self._for_join_stmt_stack.append(stmt)
        # Getting the iterator and each item fails at the iterable, where
        # CPython locates GET_ITER and FOR_ITER; the target's stores and
        # the body's statements carry their own spans.
        previous_span = self._error_expr_span
        iter_span = getattr(stmt.iter, "span", None)
        if iter_span is not None:
            self._error_expr_span = iter_span
        try:
            self._emit_for_body(stmt)
        finally:
            self._error_expr_span = previous_span
            self._for_join_stmt_stack.pop()

    def _emit_for_body(self, stmt: For) -> None:
        if stmt.else_body:
            # Desugar for-else into a flag-guarded post-loop if:
            #
            #   for <t> in <iter>:
            #       <body>
            #   else:
            #       <else_body>
            #
            # becomes
            #
            #   __forelse_broke__<k> = False
            #   for <t> in <iter>:
            #       <body>  # any ``break`` in body also sets broke=True
            #   if not __forelse_broke__<k>:
            #       <else_body>
            #
            # Every ``break`` that leaves this loop is rewritten to
            # ``<broke> = True; break`` by ``_tag_loop_breaks``, the one
            # walk shared with ``while``/``else``.
            from dataclasses import replace as _replace

            broke_name = self._fresh("forelse_broke")
            span = stmt.span
            broke_lit_false = BoolLit(span=span, ty=BoolType(name="bool"), value=False)
            broke_lit_true = BoolLit(span=span, ty=BoolType(name="bool"), value=True)
            broke_ref = Name(
                span=span,
                ty=BoolType(name="bool"),
                ident=broke_name,
            )
            set_broke_true = Assign(
                span=span,
                targets=(broke_ref,),
                value=broke_lit_true,
                annotation=BoolType(name="bool"),
            )

            # Initialise the broke flag in the enclosing scope.
            ir_ty = self._map_type(BoolType(name="bool"))
            alloca = self._alloca_in_entry(
                ir_ty,
                name=f"{broke_name}.addr",
            )
            self.builder.store(ir.Constant(ir_ty, 0), alloca)
            self.env[broke_name] = (alloca, ir_ty, BoolType(name="bool"))

            new_stmt = _replace(
                stmt,
                body=_tag_loop_breaks(stmt.body, set_broke_true),
                else_body=(),
            )
            self._emit_for(new_stmt)
            # Emit the post-loop ``if not broke:`` guard directly on
            # the native i1 flag. Routing this through a synthesized
            # Python-level bool comparison would box the values and can
            # accidentally use object comparison helpers.
            broke_val = self.builder.load(
                alloca,
                name=self._fresh("forelse.broke"),
            )
            should_else = self.builder.icmp_unsigned(
                "==",
                broke_val,
                ir.Constant(ir_ty, 0),
                name=self._fresh("forelse.should_else"),
            )
            else_bb = self.current_function.append_basic_block(
                name=self._fresh("forelse.else"),
            )
            end_bb = self.current_function.append_basic_block(
                name=self._fresh("forelse.end"),
            )
            self.builder.cbranch(should_else, else_bb, end_bb)
            self.builder.position_at_end(else_bb)
            self._emit_stmts(stmt.else_body)
            if not self._builder_block_is_terminated():
                self.builder.branch(end_bb)
            self.builder.position_at_end(end_bb)
            return
        if getattr(stmt, "is_async", False):
            self._emit_async_for(stmt)
            return
        # ``for (i, x) in enumerate(xs):`` — desugar to an indexed
        # iteration so the rest of this function never sees
        # ``enumerate`` as a special iter form.
        if self._for_iter_is_enumerate(stmt):
            stmt = self._normalise_for_enumerate(stmt)
        # ``for (a, b, ...) in zip(xs, ys, ...):`` — desugar to indexed
        # iteration that stops with the first exhausted source.
        if self._for_iter_is_zip(stmt):
            return self._emit_for_zip(stmt)
        # ``for k, v in d.items():`` can walk pcc-native dict entries
        # directly. The normal pcc-native ``.items()`` path materialises a
        # list of 2-tuples via py_dict_items(); this avoids that allocation
        # while keeping target names typed as DynType PyObject* values.
        dict_items_obj = _for_loop_dict_items_object(stmt.iter)
        if (
            dict_items_obj is not None
            and _for_loop_dict_items_target_names(stmt.target) is not None
            and len(self._generator_ctx_stack) == 0
        ):
            return self._emit_for_dict_items_direct(stmt, dict_items_obj)
        # ``for (a, b) in items:`` — normalise by introducing a fresh
        # scalar target and prepending an unpack assign to the loop body.
        if _for_loop_is_tuple_expr(stmt.target):
            stmt = self._normalise_for_tuple_target(stmt)
        if not _for_loop_is_name(stmt.target):
            raise NotImplementedError(
                "Layer 1 for-loop target must be a plain Name or a "
                "TupleExpr of Names"
            )
        # ``for <name> in range(...)`` stays on the L1 fast path.
        is_range_call = (
            _for_loop_is_call_name(stmt.iter, ("range", "xrange"))
            and not builtin_call_is_rebound(self, stmt.iter)
            and self._range_call_is_native(stmt.iter)
        )
        # Inside a generator, range(...) must NOT use the inline induction
        # fast path: that path keeps its loop counter in a raw entry-block
        # alloca which is not part of the persisted generator frame, so after
        # a ``yield`` the resume re-enters with a fresh (reset) counter and the
        # loop terminates after the first item. Make the lazy range object
        # and drive it through the resumable object-iterator path, whose
        # iterator pointer IS stored in the per-loop frame slot and reloaded on
        # each resume (the same mechanism that makes list/tuple iteration work
        # inside generators). Regression:
        # tests/python/test_python_generator_parity.py
        # ::test_generator_range_loop_resumes.
        if is_range_call and len(self._generator_ctx_stack) > 0:
            range_obj = self._emit_range_object_call(stmt.iter)
            return self._emit_for_obj_iterator(stmt, range_obj)
        if not is_range_call:
            if (not self._generator_ctx_stack and isinstance(stmt.target, Name)
                    and self._valueclass_indexed_element_type(stmt.iter.ty) is not None
                    and not self._expr_looks_cpython(stmt.iter)):
                return self._emit_rooted_valueclass_indexed_loop(stmt.iter, stmt.target, statement=stmt)
            # CPython iterable? Use PyObject_GetIter + PyIter_Next.
            iter_val = self._emit_expr(stmt.iter)
            if iter_val in self._cpy_values:
                return self._emit_for_cpython_iter(stmt, iter_val)
            if len(self._generator_ctx_stack) > 0 and isinstance(
                stmt.iter.ty,
                (ListType, TupleType, DictType, SetType, StrType, DynType),
            ):
                return self._emit_for_obj_iterator(stmt, iter_val)
            # ListType / TupleType iteration via index: length from
            # ``py_{list,tuple}_len``, element via ``py_{list,tuple}_get``.
            iter_ty = stmt.iter.ty
            if isinstance(iter_ty, (ListType, TupleType)):
                return self._emit_for_list_index(
                    stmt,
                    iter_val,
                    iter_ty,
                )
            # DictType: ``for k in d:`` iterates keys. Materialise
            # ``py_dict_keys(d)`` (returns a list) and reuse the
            # list-index loop with the key type.
            if isinstance(iter_ty, DictType):
                # The loop keeps the dict too: as CPython's iterator does,
                # each step checks that its size has not changed.
                watched = self._emit_loop_source(
                    "py_dict_loop_source", iter_val,
                    self._owned_release_needed(iter_val, stmt.iter), stmt.iter.span,
                )
                keys_val = self.builder.call(
                    self.runtime["py_dict_loop_keys"],
                    [watched],
                    name=self._fresh("for.dict.keys"),
                )
                synthetic_ty = ListType(name="list", elem=iter_ty.key)
                return self._emit_for_list_index(
                    stmt,
                    keys_val,
                    synthetic_ty,
                    source_owned=True,
                    watched_dict=watched,
                )
            # StrType: ``for ch in s:`` iterates codepoints. Slice each
            # index into a 1-char str — keeps the whole loop libpython-
            # free. The bound target is typed str.
            if isinstance(iter_ty, StrType):
                return self._emit_for_str_chars(stmt, iter_val)
            # Only an iterator with a low-level ABI is stepped by a direct call.
            # The class of any other is a hint, and what its __iter__ returns
            # is one too: the live objects' protocol decides below.
            class_hint = self._class_hint_for_expr(stmt.iter)
            next_info = (None if class_hint is None
                         else self._resolve_method_mro(class_hint, "__next__"))
            if next_info is not None and self._method_keeps_low_level_abi(next_info, "__next__"):
                return self._emit_for_native_iterator(
                    stmt,
                    iter_val,
                    class_hint,
                )
            # DynType: fall back to ``py_obj_len`` + ``py_obj_getitem``
            # — works for any pcc-native sequence (list, tuple, dict
            # keys, etc.) and stays libpython-free. The bound target is
            # tagged DynType, so subsequent uses see a PyObject*.
            if isinstance(iter_ty, DynType):
                return self._emit_for_obj_iterator(stmt, iter_val)
            if isinstance(iter_val.type, ir.PointerType):
                return self._emit_for_obj_iterator(stmt, iter_val)
            raise NotImplementedError(
                "Layer 1 only handles 'for <name> in range(...)', a "
                "CPython-backed iterable, a list/tuple/dict/dyn "
                "container; other iterables need L3"
            )
        call = stmt.iter
        if call.kwargs:
            raise NotImplementedError("Layer 1 range() has no keyword args")
        if len(call.args) == 1:
            start_val: ir.Value = ir.Constant(_I64, 0)
            stop_val = self._emit_range_bound_i64(call.args[0])
            step_val: ir.Value = ir.Constant(_I64, 1)
        elif len(call.args) == 2:
            start_val = self._emit_range_bound_i64(call.args[0])
            stop_val = self._emit_range_bound_i64(call.args[1])
            step_val = ir.Constant(_I64, 1)
        elif len(call.args) == 3:
            start_val = self._emit_range_bound_i64(call.args[0])
            stop_val = self._emit_range_bound_i64(call.args[1])
            step_val = self._emit_range_step_i64(call.args[2])
        else:
            raise L1CodegenError(f"range() takes 1–3 args; got {len(call.args)}")

        # The range induction counter is compiler state, not the Python-visible
        # loop target.  Keep them separate on every path.  Reusing a fresh
        # target's alloca for the counter made assignments in the loop body
        # change iteration itself (``for i in range(3): i = 100``), and a
        # nested same-name loop overwrote the outer counter.  It also published
        # ``start`` on a zero-iteration edge even though the target had never
        # been bound by the loop.
        target_name = stmt.target.ident
        target_ty = stmt.target.ty
        existing = self.env.get(target_name)
        target_storage_ty = self._storage_ir_type(target_ty)
        boxed_range_target = (
            self._int_exprs_are_boxed()
            or isinstance(target_storage_ty, ir.PointerType)
            or (existing is not None and isinstance(existing[1], ir.PointerType))
        )
        counter_alloca = self._alloca_in_entry(
            _I64,
            name=f"{target_name}.range.addr",
        )
        if boxed_range_target:
            target_slot = _for_prepare_owned_object_target(
                self,
                target_name,
                target_ty,
            )
            target_alloca = target_slot[0]
        else:
            if existing is None:
                target_alloca = self._alloca_in_entry(
                    _I64,
                    name=f"{target_name}.addr",
                )
                self.env[target_name] = (
                    target_alloca,
                    _I64,
                    IntType(name="int"),
                )
            else:
                target_alloca, ir_ty, _decl = existing
                if not self._ir_type_matches(ir_ty, _I64):
                    raise L1CodegenError(
                        "range for-target representation join was not boxed "
                        f"for {target_name!r}"
                    )
        self._clear_cpy_for_target_binding(target_name)
        self.builder.store(start_val, counter_alloca)

        fn = self.current_function
        cond_bb = fn.append_basic_block(name=self._fresh("for.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("for.body"))
        step_bb = fn.append_basic_block(name=self._fresh("for.step"))
        end_bb = fn.append_basic_block(name=self._fresh("for.end"))

        # Hoist step as a stable SSA value — we already have it in
        # ``step_val`` so no further work.
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        cur = self.builder.load(counter_alloca, name=self._fresh(target_name))
        # Condition depends on step sign: positive step -> i<stop,
        # negative step -> i>stop. We emit both and select.
        zero64 = ir.Constant(_I64, 0)
        step_pos = self.builder.icmp_signed(
            ">", step_val, zero64, name=self._fresh("step_pos")
        )
        cond_pos = self.builder.icmp_signed(
            "<", cur, stop_val, name=self._fresh("fwd_cmp")
        )
        cond_neg = self.builder.icmp_signed(
            ">", cur, stop_val, name=self._fresh("bwd_cmp")
        )
        cond_i1 = self.builder.select(
            step_pos, cond_pos, cond_neg, name=self._fresh("for_cond")
        )
        self.builder.cbranch(cond_i1, body_bb, end_bb)

        self.loop_stack.append((step_bb, end_bb, self._loop_finally_base()))
        self.builder.position_at_end(body_bb)
        if boxed_range_target:
            cur_body = self.builder.load(
                counter_alloca,
                name=self._fresh(f"{target_name}.body"),
            )
            cur_obj = self.builder.call(
                self.runtime["py_int_from_i64"],
                [cur_body],
                name=self._fresh("range.int.obj"),
            )
            _for_store_owned_target(
                self,
                target_name,
                target_slot,
                cur_obj,
            )
        else:
            cur_body = self.builder.load(
                counter_alloca,
                name=self._fresh(f"{target_name}.body"),
            )
            self.builder.store(cur_body, target_alloca)
        mark_bound_target(self, stmt.target)
        self._emit_stmts(stmt.body)
        if not self._builder_block_is_terminated():
            self.builder.branch(step_bb)
        self.loop_stack.pop()

        self.builder.position_at_end(step_bb)
        cur2 = self.builder.load(counter_alloca, name=self._fresh(target_name))
        next_val = self.builder.add(cur2, step_val, name=self._fresh("next"))
        self.builder.store(next_val, counter_alloca)
        self._emit_application_safepoint()
        self.builder.branch(cond_bb)

        self.builder.position_at_end(end_bb)

    def _emit_range_loop(
        self,
        target: Name,
        call: Call,
        kind: str,
        container: ir.Value,
        generators: list,
        tuple_unpacks: list,
        idx: int,
        elt_expr,
        key_expr,
        val_expr,
    ) -> None:
        if call.kwargs:
            raise NotImplementedError(
                "range() with keyword args not supported in comprehension"
            )
        if len(call.args) == 1:
            start_val: ir.Value = ir.Constant(_I64, 0)
            stop_val = self._emit_range_bound_i64(call.args[0])
            step_val: ir.Value = ir.Constant(_I64, 1)
        elif len(call.args) == 2:
            start_val = self._emit_range_bound_i64(call.args[0])
            stop_val = self._emit_range_bound_i64(call.args[1])
            step_val = ir.Constant(_I64, 1)
        elif len(call.args) == 3:
            start_val = self._emit_range_bound_i64(call.args[0])
            stop_val = self._emit_range_bound_i64(call.args[1])
            step_val = self._emit_range_step_i64(call.args[2])
        else:
            raise L1CodegenError(f"range() takes 1–3 args; got {len(call.args)}")
        target_name = target.ident
        existing = self.env.get(target_name)
        if existing is None:
            alloca = self._alloca_in_entry(_I64, name=f"{target_name}.addr")
            self.env[target_name] = (alloca, _I64, IntType(name="int"))
        else:
            alloca, ir_ty, _decl = existing
            if ir_ty is not _I64:
                # Python comprehension targets rebind like normal locals. A
                # previous object-typed binding should not poison a later
                # range fast path.
                alloca = self._alloca_in_entry(_I64, name=f"{target_name}.addr")
                self.env[target_name] = (alloca, _I64, IntType(name="int"))
        self.builder.store(start_val, alloca)
        fn = self.current_function
        cond_bb = fn.append_basic_block(name=self._fresh("comp.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("comp.body"))
        step_bb = fn.append_basic_block(name=self._fresh("comp.step"))
        end_bb = fn.append_basic_block(name=self._fresh("comp.end"))
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        cur = self.builder.load(alloca, name=self._fresh(target_name))
        zero64 = ir.Constant(_I64, 0)
        step_pos = self.builder.icmp_signed(
            ">",
            step_val,
            zero64,
            name=self._fresh("step_pos"),
        )
        cond_pos = self.builder.icmp_signed(
            "<",
            cur,
            stop_val,
            name=self._fresh("fwd_cmp"),
        )
        cond_neg = self.builder.icmp_signed(
            ">",
            cur,
            stop_val,
            name=self._fresh("bwd_cmp"),
        )
        cond_i1 = self.builder.select(
            step_pos,
            cond_pos,
            cond_neg,
            name=self._fresh("comp_cond"),
        )
        self.builder.cbranch(cond_i1, body_bb, end_bb)

        self.builder.position_at_end(body_bb)
        self._emit_comprehension_after_bind(
            kind,
            container,
            generators,
            tuple_unpacks,
            idx,
            elt_expr,
            key_expr,
            val_expr,
        )
        emit_loop_step(self, step_bb, end_bb)

        self.builder.position_at_end(step_bb)
        cur2 = self.builder.load(alloca, name=self._fresh(target_name))
        next_val = self.builder.add(cur2, step_val, name=self._fresh("next"))
        self.builder.store(next_val, alloca)
        self._emit_application_safepoint()
        self.builder.branch(cond_bb)

        self.builder.position_at_end(end_bb)

    def _emit_cpy_iter_loop(
        self,
        target: Name,
        iter_src: ir.Value,
        kind: str,
        container: ir.Value,
        generators: list,
        tuple_unpacks: list,
        idx: int,
        elt_expr,
        key_expr,
        val_expr,
    ) -> None:
        """Shared CPython-iteration loop for comprehensions."""
        target_name = target.ident
        fn = self.current_function
        iter_obj = self.builder.call(
            self.runtime["py_cpy_iter"],
            [iter_src],
            name=self._fresh("comp.iter"),
        )
        cond_bb = fn.append_basic_block(name=self._fresh("comp.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("comp.body"))
        latch_bb = fn.append_basic_block(name=self._fresh("comp.latch"))
        end_bb = fn.append_basic_block(name=self._fresh("comp.end"))
        self.builder.branch(cond_bb)
        self.builder.position_at_end(cond_bb)
        nxt = self.builder.call(
            self.runtime["py_cpy_iter_next"],
            [iter_obj],
            name=self._fresh("comp.next"),
        )
        null_p = ir.Constant(nxt.type, None)
        is_done = self.builder.icmp_unsigned(
            "==",
            nxt,
            null_p,
            name=self._fresh("comp.done"),
        )
        self.builder.cbranch(is_done, end_bb, body_bb)
        self.builder.position_at_end(body_bb)
        existing = self.env.get(target_name)
        if existing is None:
            alloca = self._alloca_in_entry(
                nxt.type,
                name=f"{target_name}.addr",
            )
            self.env[target_name] = (alloca, nxt.type, DynType(name="dyn"))
            self._cpy_env_flags[target_name] = True
        else:
            alloca, _, _ = existing
        self.builder.store(nxt, alloca)
        self._emit_comprehension_after_bind(
            kind,
            container,
            generators,
            tuple_unpacks,
            idx,
            elt_expr,
            key_expr,
            val_expr,
        )
        emit_loop_step(self, latch_bb, end_bb)
        self.builder.position_at_end(latch_bb)
        self._emit_thread_safepoint()
        self.builder.branch(cond_bb)
        self.builder.position_at_end(end_bb)
