"""Owned-local and GC-root helper lowering for Layer-1 codegen."""

from __future__ import annotations

import os
from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.codegen.errors import CPythonValueRequired, L1CodegenError
from pcc.frontends.python.py_ast import (
    RawPointerType,
    Attr,
    BinOp,
    BoolLit,
    BoolType,
    BytesLit,
    Call,
    ClassType,
    ComplexType,
    DictExpr,
    DictType,
    DynType,
    Expr,
    FloatType,
    FuncDef,
    IfExpr,
    IntType,
    ListExpr,
    ListType,
    Name,
    NoneLit,
    NoneType,
    SetType,
    StrLit,
    StrType,
    Subscript,
    TupleExpr,
    TupleType,
    Type,
    UnaryOp,
)

_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


def prepare_rebound_object_parameters(host, fd, boxed_param_names) -> None:
    """Give assigned object parameters a normal owned local from entry.

    Incoming ABI arguments are borrowed. A parameter which can be rebound
    needs an independent owner and a flag before any branch/error exit is
    emitted, including paths which return before the first assignment.
    Reuse the existing binding promotion used for borrowed for-targets;
    it preserves the incoming value in a fresh traced slot and balances
    both slots on every exit. Unassigned and raw-ABI parameters stay borrowed.
    """
    from pcc.frontends.python.codegen.cpy_call_lowering import _name_is_stored_in, _owned_stored_parameter_names
    from pcc.frontends.python.codegen.for_loop_lowering import _for_prepare_owned_object_target

    if getattr(host, "_freestanding_module", False) or (
        getattr(host, "_module_has_c_abi_export", False)
        and getattr(host, "_module_uses_raw_int_scaffold", False)
    ):
        return
    parameter_names = sorted(host._current_param_names)
    scanned = False
    stored_names = None
    for name in parameter_names:
        if name in boxed_param_names:
            continue
        slot = host.env.get(name)
        if slot is None:
            continue
        _alloca, ir_ty, bind_ty = slot
        if not isinstance(ir_ty, ir.PointerType) or not host._is_object(bind_ty):
            continue
        if not scanned:
            scanned = True
            if len(parameter_names) > 1:
                # The private worker owns an ordinary fresh generator and
                # frozen inferred input. Public/custom adapters must retain
                # the original scan after each eligibility/promotion callback.
                # Check the concrete owner before reading its private field:
                # arbitrary hosts can observe otherwise-missing attributes.
                from pcc.frontends.python.codegen.layer1 import L1CodeGen
                if (type(host) is L1CodeGen
                        and host._owned_frozen_scope_input
                        and host.current_func_def is fd
                        and type(fd) is FuncDef
                        and type(fd.body) is tuple):
                    stored_names = _owned_stored_parameter_names(fd.body, parameter_names)
        if stored_names is None:
            if not _name_is_stored_in(fd.body, name):
                continue
        elif name not in stored_names:
            continue
        _for_prepare_owned_object_target(host, name, bind_ty, always=True)
        # This binding now follows ordinary local assignment/return rules.
        # Lexical parameter shadowing was recorded separately before here.
        host._current_param_names.discard(name)


def bind_captured_parameter(host, name: str, initial, initial_is_new: bool, owned: bool) -> None:
    """Bind a parameter an inner function captures to its cell, a list.

    The cell is this activation's own object: it is an ordinary owned local,
    released on every exit, and each closure holds its own reference to it.
    ``initial_is_new`` releases a scalar argument boxed for the cell.
    """
    from pcc.frontends.python.codegen.for_loop_lowering import (
        _for_prepare_owned_object_target,
        _for_store_owned_target,
    )

    cell = host.builder.call(
        host.runtime["py_list_new"], [ir.Constant(_I64, 0)], name=host._fresh(f"{name}.cell"),
    )
    host.builder.call(host.runtime["py_list_append"], [cell, initial])
    if initial_is_new:
        host._gc_release(initial)
    cell_ty = ListType(name="list", elem=DynType(name="dyn"))
    host.env.pop(name, None)
    if owned:
        slot = _for_prepare_owned_object_target(host, name, cell_ty)
        _for_store_owned_target(host, name, slot, cell)
        return
    slot = host._alloca_in_entry(_CSTR, name=f"{name}.addr")
    host.builder.store(cell, slot)
    host.env[name] = (slot, _CSTR, cell_ty)


_UNSAFE_RAW_POINTER_RETURNS = frozenset(
    {
        "malloc",
        "cstr",
        "global_addr",
        "function_addr",
        "global_load_ptr",
        "calloc",
        "realloc",
        "ptr_add",
        "stack_alloc",
        "int_to_ptr",
        "null",
        "frame_address",
        "capture_gc_registers",
        "load_ptr",
        "memset",
        "memcpy",
        "memmove",
        "getenv",
        "target_sys_platform",
        "target_platform_machine",
        "call_ptr1",
        "call_ptr0",
        "call_ptr2",
        "call_ptr4",
        "call_ptr3",
        "dynamic_library_open",
        "dynamic_library_open_global",
        "darwin_library_open_first",
        "dynamic_library_symbol",
        "darwin_libsystem_symbol",
        "darwin_errno_location",
        "page_alloc",
        "call_ptr_ptr_i64",
        "call_ptr_ptr_ptr_i32",
        "call_ptr_ptr_ptr_i64_ptr",
        "call_ptr_i64_i64",
        "getcwd",
        "initial_environ",
        "uname_field",
        "va_start",
        "va_arg_ptr",
        "va_cursor",
        "directory_open",
        "directory_next",
        "windows_full_path",
        "windows_real_path",
    }
)


# In place of a flag: the cell of a name is empty or owns what it holds.
ALWAYS_OWNED = ir.Constant(_I1, 1)


def reject_unowned_store(foreign: bool, name: str) -> None:
    """The value for the cell ``name`` has no owner, and the cell owns what it
    holds. A CPython value (``foreign``) is not counted here at all: the body
    that holds one becomes the stub."""
    if foreign:
        raise CPythonValueRequired("a CPython value goes to a cell that owns its value: " + name)
    raise L1CodegenError("a value that nothing owns goes to a cell that owns its value: " + name)


def note_owned_cell(host, flag, owned=None) -> None:
    """Note in ``flag`` that the cell of a name owns its value now, or what
    the bit ``owned`` says."""
    if flag is not ALWAYS_OWNED:
        host.builder.store(ir.Constant(_I1, 1) if owned is None else owned, flag)


def move_owner_to_name(host, name: str, cell, source, label: str):
    """Give the owner in the operand cell ``source`` to the cell of a name,
    which lets go of what it has before; a status."""
    host._emit_release_owned_local_if_flagged(name, cell)
    owns = host._owned_local_flag_for(name, cell) is ALWAYS_OWNED
    if not owns:
        # A borrowed value is not the cell's to let go of.
        host.builder.store(ir.Constant(_CSTR, None), cell)
    return host._emit_root_slot_move(cell, source, label=label, private_destination=owns)


def operand_just_emptied(host, slot) -> bool:
    """Whether the last instruction moved the owner out of the operand cell
    ``slot``, so nothing is left to let go of."""
    last = host._emptied_operand
    return (last is not None and last[0] is slot and last[1] is host.builder._block
            and last[2] == len(last[1]._instrs))


def cell_is_empty(host, name: str, cell) -> bool:
    """Whether no store has reached the cell of a local before the one that
    comes now: the function stores the name once and in no loop."""
    return host._owned_local_flag_allocas.get(".stored.once." + name) is cell


def cell_is_owned(host, flag, name: str):
    """The bit that says whether the cell of a name owns its value."""
    return flag if flag is ALWAYS_OWNED else host.builder.load(flag, name=host._fresh(name))


class OwnershipLoweringMixin:
    def _gc_retain(self, obj: ir.Value, name: str = "", known_object: bool = False) -> ir.Value:
        helper = "pcc_gc_retain"
        if self._known_object_refcounts and (known_object or self._value_is_owned_object(obj)):
            helper = "pcc_gc_retain_known"
        return self.builder.call(
            self.runtime[helper],
            [obj],
            name=name or self._fresh("gc.retain"),
        )

    def _release_context_label(self, kind: str) -> str:
        fn_name = "<module>"
        if self.current_func_def is not None:
            fn_name = self.current_func_def.name
        cls_name = getattr(self.current_class, "name", "")
        if cls_name:
            return f"{kind}:{cls_name}.{fn_name}"
        return f"{kind}:{fn_name}"

    def _release_expr_label(self, kind: str, expr: Expr) -> str:
        label = f"{self._release_context_label(kind)}:{type(expr).__name__}"
        span = getattr(expr, "span", None)
        if span is not None:
            label += f":{span.file}:{span.line}:{span.col}"
        return label

    def _debug_check_release(self, obj: ir.Value, label: str) -> None:
        if not self._debug_release_checks:
            return
        if "pcc_debug_check_release" not in self.runtime:
            return
        name_gv = self._cstr_global(
            label,
            self._fresh(".release.name"),
        )
        self.builder.call(
            self.runtime["pcc_debug_check_release"],
            [self._ptr_to_cstr(name_gv), obj],
        )

    def _note_never_gc_object(self, value: ir.Value) -> None:
        """Record a value that provably cannot be a GC-managed object.

        Two kinds qualify:

        * materialized tagged small ints -- `(v << 1) | 1` reinterpreted as a
          pointer, an immediate rather than a heap object;
        * the immortal singletons `py_None` / `py_True` / `py_False`, which
          carry `PY_FLAG_IMMORTAL` and are never collected.

        Both make `pcc_gc_release` a no-op at run time (it starts by testing
        for a tagged immediate or an immortal flag and returning), so
        emitting the call buys nothing and still costs the GC
        managed-pointer probe that profiles as a top leaf of a stage2 build.
        Measured over 60 real modules, singleton-sourced barriers are ~3800 of
        79766 barrier arguments.
        Membership is tracked by identity rather than inspected from the IR
        so the test stays exact — a wrong answer here would drop a real
        barrier.
        """
        if not hasattr(self, "_never_gc_object_values"):
            self._never_gc_object_values = set()
        self._never_gc_object_values.add(value)

    def _value_is_never_gc_object(self, value: ir.Value) -> bool:
        return value in getattr(self, "_never_gc_object_values", ())

    def _emit_bit_as_bool_object(self, bit: ir.Value, label: str) -> ir.Value:
        """The immortal ``True`` or ``False`` for a runtime's i32 answer."""
        value = self.builder.call(
            self.runtime["py_bool_from_bit"], [bit], name=self._fresh(label),
        )
        self._note_never_gc_object(value)
        return value

    def _note_scalar_box(self, scalar: ir.Value, value: ir.Value) -> ir.Value:
        """Record ``value``, made from ``scalar``, as an owner if it is a box.

        Boxing a machine float or integer makes a new object, so whoever
        boxed it holds its one reference.
        """
        if (
            isinstance(value.type, ir.PointerType)
            and not isinstance(scalar.type, ir.PointerType)
            and value not in self._cpy_values
            and not self._value_is_never_gc_object(value)
        ):
            self._note_owned_object_value(value)
        return value

    def _owned_operands(self, operands) -> tuple[ir.Value, ...]:
        """The operands of one statement that it has to release.

        ``operands`` holds ``(value, expression)`` pairs; a None expression
        marks a runtime result, which is always a NEW reference.
        """
        return tuple([
            value for value, expr in operands
            if isinstance(value.type, ir.PointerType)
            and value not in self._cpy_values
            and not self._value_is_never_gc_object(value)
            and (expr is None or self._owned_release_needed(value, expr))
        ])

    def _release_operands(self, values: tuple[ir.Value, ...]) -> None:
        for value in values:
            self._gc_release(value, self._release_context_label("operand"))

    def _call_releasing_operands(self, runtime_name, args, operands, span, name=None):
        """Call a runtime function that borrows ``args``, then release them.

        ``operands`` are the ``(value, expression)`` pairs this statement
        evaluated for the call. They are released whether the call returns or
        raises; a pending exception leaves through the active error handler.
        """
        callee = self.runtime[runtime_name]
        if name is None:
            result = self.builder.call(callee, args)
        else:
            result = self.builder.call(callee, args, name=self._fresh(name))
        owned = self._owned_operands(operands)
        self._emit_post_call_err_check(span, release_on_error=owned)
        self._release_operands(owned)
        return result

    def _note_global_backed_value(self, value: ir.Value, source) -> None:
        """Record that ``value`` was loaded from module-level ``source``.

        The entry keeps a reference to ``value`` itself so the ``id`` key can
        never be reused by a freed object (the recorded id-keyed cache hazard).
        """
        table = getattr(self, "_global_backed_values", None)
        if table is None:
            table = {}
            self._global_backed_values = table
        table[id(value)] = (source, value)

    def _value_available_at_insertion_point(self, value: ir.Value) -> ir.Value:
        """Return ``value``, re-deriving it here when it may not dominate.

        A cleanup site can be reached from a resume block that the defining
        block does not dominate (may_park state machines split a function at
        every park).  For a value loaded from a module-level global -- a class
        object receiver, for instance -- the load is pure and the global is
        stable for the image lifetime, so re-emitting it here is exact.
        """
        table = getattr(self, "_global_backed_values", None)
        if not table:
            return value
        entry = table.get(id(value))
        if entry is None or entry[1] is not value:
            return value
        return self.builder.load(entry[0], name=self._fresh("gc.reload"))

    def _gc_release(self, obj: ir.Value, label: Optional[str] = None, known_object: bool = False) -> None:
        if getattr(self, "_freestanding_module", False):
            # A freestanding module has no allocator, no GC service and no
            # managed object, so a release here is not merely unnecessary: the
            # emitted-IR verification rejects any managed-runtime reference in
            # such a module, which is how this surfaced. `bzero` discards the
            # `c_ptr` that `memset` returns; the discarded pointer was
            # classified as an owned object, and the release it emitted made
            # `freestanding_mem_str.py` -- and therefore every from-scratch
            # runtime rebuild -- fail to compile. Not emitting the call makes
            # that error impossible by construction rather than diagnosed
            # after the fact.
            return
        if self._value_is_never_gc_object(obj):
            # pcc_gc_release starts with `ptr_is_null(o) or is_tagged_int(o)`
            # and returns, so this call is a no-op for a tagged immediate.
            return
        self._debug_check_release(
            obj,
            label or self._release_context_label("release"),
        )
        helper = "pcc_gc_release"
        if self._known_object_refcounts and (known_object or self._value_is_owned_object(obj)):
            helper = "pcc_gc_release_known"
        unboxed = self.builder._block.function.last_int_unbox
        if (unboxed is not None and unboxed[0] is obj and unboxed[2] is self.builder._block
                and len(unboxed[2]._instrs) == 1 and self.builder._pos == self.builder._END):
            # Right after the unboxing of ``obj``, with nothing but its result
            # in the block: only the way of an object has something to release.
            self.builder.position_before(unboxed[1]._instrs[-1])
            self.builder.call(self.runtime[helper], [obj])
            self.builder.position_at_end(unboxed[2])
            return
        self.builder.call(self.runtime[helper], [obj])

    def _note_owned_object_value(self, value: ir.Value) -> None:
        """Record an emitted pcc object value that carries one owner.

        Expression shape is insufficient at representation joins: an IfExpr
        can select a retained borrowed local on one edge and a fresh call
        result on the other.  The emitting Module normalizes those edges and
        records the resulting SSA value here so assignment and borrowing
        consumers transfer/release the actual owner instead of guessing from
        the outer AST node.
        """
        self._owned_dynamic_call_values.add(value)

    def _keeps_raw_pointers(self) -> bool:
        """Whether the module is a part of the runtime, which counts references by hand."""
        return getattr(self, "_runtime_port_module", False) or getattr(self, "_freestanding_module", False)

    def _value_is_owned_object(self, value: ir.Value) -> bool:
        if getattr(self, "_freestanding_module", False):
            return False
        return value in self._owned_dynamic_call_values

    def _note_owned_dynamic_call_value(self, value: ir.Value) -> None:
        """Record that *value* came from ``py_obj_call`` on the dynamic path.

        The expression-shape classifier below cannot decide this: an
        ``obj.method()`` on a DynType receiver may be intercepted by any of a
        dozen native emitters that return borrowed values, or fall through to
        generic dispatch.  Only the emitter knows which happened, and
        ``py_obj_call`` unconditionally returns a NEW reference, so the emitter
        records the value here instead of the classifier guessing from the AST.
        Mirrors the existing ``_cpy_values`` / ``_owned_cpy_values`` split.
        """
        self._note_owned_object_value(value)

    def _value_is_owned_dynamic_call(self, value: ir.Value) -> bool:
        return self._value_is_owned_object(value)

    def _owned_release_needed(self, obj: ir.Value, source_expr: Expr) -> bool:
        """True when ``_gc_release_if_owned(obj, source_expr)`` emits a release.

        Callers that root a fresh result only so a following release cannot
        pull it from under a relocating collector ask this first: when no
        release follows, the root frame is pure protocol.
        """
        if obj is None or not isinstance(obj.type, ir.PointerType):
            return False
        if obj in self._cpy_values:
            return False
        if self._value_is_owned_object(obj):
            return True
        if not self._raw_scaffold_object_rhs_is_owned(source_expr):
            return False
        return self._expr_returns_owned_object(source_expr)

    def _gc_release_if_owned(self, obj: ir.Value, source_expr: Expr) -> None:
        if not self._owned_release_needed(obj, source_expr):
            return
        # An emitter-recorded owner is unconditionally owned and not inferable
        # from the AST shape.  Discarding this reference is what leaked the
        # whole result object of every dynamic method call used as a statement.
        label = "owned.emitted" if self._value_is_owned_object(obj) else "owned"
        self._gc_release(obj, self._release_expr_label(label, source_expr))

    def _valueclass_binding_is_boxed(self, expr: Expr) -> bool:
        """Whether a value class name is stored as its box, not its fields.

        A binding annotated ``Any`` holds the box, even where inference or an
        isinstance() test gives the name its class.
        """
        if not isinstance(expr, Name):
            return False
        entry = self.env.get(expr.ident)
        if entry is not None:
            return isinstance(entry[1], ir.PointerType)
        global_entry = self._module_globals.get(expr.ident)
        return (global_entry is not None
                and isinstance(global_entry[0].value_type, ir.PointerType))

    def _expr_returns_owned_object(self, expr: Expr) -> bool:
        if getattr(self, "_freestanding_module", False):
            # Every pointer in a freestanding module is raw: the module
            # contract gives it no allocator, no GC service and no managed
            # object, and the emitted-IR verification rejects any
            # managed-runtime reference in one. Answering "owned" here is what
            # made `found = pcc_strchrnul(...)` in `strchr` look like an owner
            # and drove the whole owned-assignment sequence -- root frame,
            # slot load, release -- into a module that cannot link any of it.
            # `_UNSAFE_RAW_POINTER_RETURNS` below only names unsafe
            # intrinsics, so it can never cover a module's own c_abi_exports;
            # this is the one place that decides for all of them.
            return False
        if self._expr_returns_unsafe_raw_pointer(expr):
            return False
        expr_ty = getattr(expr, "ty", None)
        if expr_ty is not None and self._is_valueclass_payload_type(expr_ty):
            # A payload is boxed for this use; a box is lent by its binding.
            return not self._valueclass_binding_is_boxed(expr)
        if isinstance(expr, Call):
            native_call = self._native_builtin_value_kind_for_expr(expr.func)
            if native_call in ("os.fdopen", "os.open", "os.close"):
                return True
            if (
                native_call == "os._pcc_sha256_file_hex"
                or native_call == "os._pcc_sha256_file_hex_bounded"
            ):
                return True
            if (
                native_call == "pcc.virtual_thread.spawn"
                or native_call == "pcc.virtual_thread.continuation"
                or native_call == "pcc.virtual_thread.completed"
                or native_call == "pcc.virtual_thread.call"
                or native_call == "pcc.virtual_thread.join"
                or native_call == "pcc.virtual_thread.current"
                or native_call == "pcc.virtual_thread.result"
                or native_call == "pcc.virtual_thread.exception"
                or native_call == "pcc.virtual_thread.mpsc"
                or native_call == "pcc.virtual_thread.oneshot"
                or native_call == "pcc.virtual_thread.sender_clone"
                or native_call == "pcc.virtual_thread.recv"
                or native_call == "pcc.virtual_thread.select2"
                or native_call == "pcc.virtual_thread.tcp_recv"
            ):
                # These intrinsics return a new/retained object reference even
                # though their public Any result is represented as DynType.
                # Keep scalar/None vthread operations out of this list: cancel,
                # send, close, outcome, state, sleep and block_on_fd do not
                # transfer an object owner to their caller.  Join, channel
                # constructors/clone and receive/select result tuples do.
                return True
            if self._weakref_constructor_kind_for_expr(expr) is not None:
                return True
            if self._weakref_call_expr_returns_owned_object(expr):
                return True
            if (isinstance(expr.func, Name)
                    and expr.func.ident in ("__await__", "__async_iter__", "__async_next__")):
                return True
            if isinstance(expr_ty, (NoneType, BoolType, IntType, FloatType)):
                return False
            if expr_ty is not None and not isinstance(expr_ty, DynType):
                return self._is_object(expr_ty)
            if isinstance(expr.func, Name) and expr.func.ident == "_dataclass_field_value":
                return False
            if isinstance(expr.func, Attr):
                if self._builtin_container_method_returns_owned_object(expr):
                    return True
                method_ret_ty = self._method_call_return_type(expr)
                if method_ret_ty is not None:
                    return self._user_return_type_is_owned_object(method_ret_ty)
            if isinstance(expr.func, Name):
                callee = expr.func.ident
                if (
                    hasattr(self, "class_lowering")
                    and callee in self.class_lowering.classes
                ):
                    return True
                if callee in getattr(self, "functions", {}):
                    try:
                        ast_func_def = self._find_user_funcdef(callee)
                    except Exception:
                        ast_func_def = None
                    if ast_func_def is not None:
                        if (
                            callee in self._generator_func_names
                            or self._funcdef_has_yield_sentinel(ast_func_def)
                        ):
                            return True
                        return self._user_return_type_is_owned_object(
                            ast_func_def.return_ty
                        )
                    return False
                env_entry = self.env.get(callee)
                if env_entry is not None and len(env_entry) >= 3:
                    callable_ty = env_entry[2]
                    if self._is_object(callable_ty):
                        return True
                if callee in {
                    "bytes",
                    "dict",
                    "frozenset",
                    "list",
                    "set",
                    "str",
                    "tuple",
                }:
                    return True
                if callee in ("next", "anext") and len(expr.args) == 1:
                    return True
            func_ty = getattr(expr.func, "ty", None)
            if isinstance(func_ty, ClassType):
                return True
            return False
        if isinstance(expr, Name) and self._name_returns_owned_function_value(
            expr.ident
        ):
            return True
        if isinstance(
            expr,
            (
                ListExpr,
                DictExpr,
                TupleExpr,
                StrLit,
                BytesLit,
                Subscript,
            ),
        ):
            return True
        if isinstance(expr, BinOp) and isinstance(
            expr.ty,
            (StrType, ListType, TupleType, DynType),
        ):
            return True
        if isinstance(expr, UnaryOp) and self._unary_is_dynamic(expr):
            # py_obj_neg / py_obj_pos / py_obj_invert return a new reference.
            return True
        if isinstance(expr, Attr):
            return self._attr_expr_returns_owned_object(expr)
        return False

    def _builtin_container_method_returns_owned_object(
        self, expr: Call
    ) -> bool:
        """True for builtin list/dict/set methods whose native lowering returns
        a NEW owned reference of DynType.

        The shape classifier answers "not owned" for a DynType method-call
        result, so these were never released: `x = box.pop()` / `d.get(k)` /
        `s.pop()` leaked their whole result object (delayed or missed
        finalization). Every method listed here returns a uniformly owned ref
        on ALL edges -- verified against the runtime and the native lowerings:
        py_list_pop transfers owned; py_dict_get_default increfs its default
        (so dict.get is owned on hit AND miss); dict.setdefault increfs the
        default on its miss edge; py_dict_pop/py_dict_popitem/py_set_pop
        transfer owned. `dict.pop(k, default)` is DELIBERATELY EXCLUDED: its
        two-arg lowering returns the BORROWED default on the miss edge, so
        classifying it owned would over-release the caller's default. The gates
        (receiver type + name + arg count) mirror the native emitters' own
        applicability so this never claims owned for a path that fell through
        to generic borrowed dispatch.
        """
        func = expr.func
        if not isinstance(func, Attr):
            return False
        if getattr(expr, "kwargs", None):
            return False
        recv_ty = getattr(func.obj, "ty", None)
        name = func.name
        nargs = len(expr.args)
        if isinstance(recv_ty, ListType):
            return name == "pop" and nargs in (0, 1)
        if isinstance(recv_ty, DictType):
            if name == "get" and nargs in (1, 2):
                return True
            if name == "setdefault" and nargs in (1, 2):
                return True
            if name == "pop" and nargs == 1:
                return True
            if name == "popitem" and nargs == 0:
                return True
            return False
        if isinstance(recv_ty, SetType):
            return name == "pop" and nargs == 0
        return False

    def _return_type_is_owned_object(self, ty: Optional[Type]) -> bool:
        if ty is None:
            return False
        if isinstance(ty, (NoneType, BoolType, IntType, FloatType, DynType)):
            return False
        return self._is_object(ty)

    def _user_return_type_is_owned_object(self, ty: Optional[Type]) -> bool:
        if ty is None or isinstance(ty, DynType):
            return True
        return self._return_type_is_owned_object(ty)

    def _method_call_return_type(self, expr: Call) -> Optional[Type]:
        func = expr.func
        if not isinstance(func, Attr):
            return None
        receiver_hint = self._class_hint_for_expr(func.obj)
        if receiver_hint is None:
            receiver_ty = getattr(func.obj, "ty", None)
            if isinstance(receiver_ty, ClassType):
                receiver_hint = self._ensure_class_type_registered(receiver_ty)
                if receiver_hint is None:
                    receiver_hint = receiver_ty.name
        if receiver_hint is None:
            return None
        owner_info = self._resolve_method_mro(receiver_hint, func.name)
        if owner_info is None:
            owner_info = self.class_lowering.classes.get(receiver_hint)
        if owner_info is None:
            return None
        fd = self.class_lowering._find_method_def(owner_info.name, func.name)
        if fd is None:
            return None
        return fd.return_ty

    def _attr_expr_returns_owned_object(self, expr: Attr) -> bool:
        """Return true for attribute loads known to produce a new ref."""
        obj_ty = getattr(expr.obj, "ty", None)
        if self._is_valueclass_payload_type(obj_ty):
            return False
        if isinstance(expr.obj, Name):
            slot = self.env.get(expr.obj.ident)
            if slot is not None:
                _alloca, _ir_ty, declared_ty = slot
                if self._is_valueclass_payload_type(declared_ty):
                    return False
            if hasattr(self, "class_lowering") and expr.name is not None:
                hinted = self.env_class_hint.get(expr.obj.ident)
                if hinted is not None:
                    info = self.class_lowering.classes.get(hinted)
                    if (
                        info is not None
                        and info.valueclass
                        and expr.name in info.field_names
                    ):
                        return True
                else:
                    for info in self.class_lowering.classes.values():
                        if (
                            info.valueclass
                            and expr.name in info.field_names
                        ):
                            return True
            hint = self._class_hint_for_expr(expr.obj)
            if hint is not None:
                property_owner = self._resolve_property_mro(hint, expr.name)
                if property_owner is not None:
                    # A live descriptor read takes a new object from the
                    # result slot even if the original getter returned a scalar.
                    if isinstance(expr.ty, DynType):
                        receiver = self.class_lowering.classes.get(hint)
                        if receiver is not None and self.class_lowering.uses_live_class_attribute(
                            receiver, expr.name, expr.ty,
                        ):
                            return True
                    getter_def = self.class_lowering._find_method_def(
                        property_owner.name,
                        expr.name,
                    )
                    if getter_def is None:
                        return True
                    return self._user_return_type_is_owned_object(
                        getter_def.return_ty
                    )

        current_class = self.current_class
        if (
            current_class is not None
            and isinstance(expr.obj, Name)
            and expr.obj.ident == "self"
        ):
            field_idx = self.class_lowering.declared_field_index(current_class, expr.name)
            if field_idx is not None:
                field_ty = getattr(current_class, "field_types", {}).get(
                    self.class_lowering.private_field_key(expr.name)
                )
                if field_ty is None or isinstance(field_ty, DynType):
                    return False
                return self._is_object(field_ty)
            if (
                self.class_lowering.lookup_class_attr(current_class, expr.name)
                is not None
            ):
                return False

        if isinstance(expr.obj, Name):
            hint = self._class_hint_for_expr(expr.obj)
            if hint is not None:
                class_info = self.class_lowering.classes.get(hint)
                if (
                    class_info is not None
                    and self.class_lowering.declared_field_index(class_info, expr.name)
                    is not None
                ):
                    field_ty = getattr(class_info, "field_types", {}).get(
                        self.class_lowering.private_field_key(expr.name)
                    )
                    if field_ty is None or isinstance(field_ty, DynType):
                        return False
                    return self._is_object(field_ty)
        if isinstance(expr.obj, (Attr, Call, Subscript)):
            return True
        return False

    def _name_returns_owned_function_value(self, ident: str) -> bool:
        if ident in self.env:
            return False
        if ident in getattr(self, "_module_globals", {}):
            return False
        if ident in self.functions:
            return True
        direct_hoist = f"__nested_{ident}"
        if direct_hoist in self.functions:
            return True
        matches = [
            name for name in self.functions if name.startswith(f"{direct_hoist}_")
        ]
        return len(matches) == 1

    def _is_c_string_literal(self, expr: Expr) -> bool:
        return (isinstance(expr, Call) and isinstance(expr.func, Name)
                and self._unsafe_intrinsic_for_name(expr.func.ident) == "cstr")

    def _expr_returns_unsafe_raw_pointer(self, expr: Expr) -> bool:
        if isinstance(getattr(expr, "ty", None), RawPointerType):
            return True
        if getattr(self, "_freestanding_module", False):
            # Freestanding modules cannot contain managed pointers. This is
            # the same policy used by _value_is_pcc_object, including joins
            # between raw intrinsic results and c_ptr parameters/locals.
            return True
        if isinstance(expr, Call) and expr.is_set_literal:
            # A set display's synthetic callee is not an unsafe alias lookup.
            return False
        if isinstance(expr, IfExpr):
            # The result is a raw pointer only if both possible values are.
            # In particular, `cstr(a) if flag else cstr(b)` must not cross
            # the managed ternary retain path in a freestanding function.
            if (self._expr_returns_unsafe_raw_pointer(expr.then_e)
                    and self._expr_returns_unsafe_raw_pointer(expr.else_e)):
                return True
            # A C string is never an object, so the other value, which may
            # come from an ordinary extern declaration, is not one either.
            return self._is_c_string_literal(expr.then_e) or self._is_c_string_literal(expr.else_e)
        if not isinstance(expr, Call):
            return False
        if not isinstance(expr.func, Name):
            return False
        intrinsic = self._unsafe_intrinsic_for_name(expr.func.ident)
        if intrinsic == "tag_int":
            return self._keeps_raw_pointers()
        return intrinsic in _UNSAFE_RAW_POINTER_RETURNS

    def _container_store_temp_needs_release(
        self,
        expr: Expr,
        value_ty: Type,
        is_cpy: bool,
        value: Optional[ir.Value] = None,
    ) -> bool:
        if is_cpy:
            return True
        if isinstance(expr, (BoolLit, NoneLit, StrLit)):
            # Literal strings are internal immortal globals; bool and None
            # box/load the runtime's immortal singleton globals.  A container
            # borrows those stable addresses, so there is no fresh temporary
            # owner to consume.
            return False
        # The emitter proves the ownership of fresh expression results,
        # including representation joins whose semantic type stays concrete.
        # Preserve the borrowed concrete-Name rules below: this ledger records
        # SSA provenance and can outlive a transfer into a cached/rooted name.
        # Letting it override those Name rules previously consumed a module's
        # own reference while registering `{"source": <self>}`. Dynamic Names
        # retain their existing emitted-ownership treatment.
        if (
            value is not None
            and (isinstance(value_ty, DynType) or not isinstance(expr, Name))
            and self._value_is_owned_object(value)
        ):
            # A container insertion retains its operand; consume the distinct
            # expression owner for normalized joins, lambdas and other NEW
            # results, without re-deriving it from the outer AST type.
            return True
        if self._expr_returns_owned_object(expr):
            return True
        if (
            isinstance(value_ty, (IntType, FloatType, BoolType, NoneType))
            and isinstance(expr, Name)
        ):
            if isinstance(value_ty, IntType) and self._int_expr_needs_exact_object_boundary(expr):
                # Exact-int locals are pointer-form borrowed loads.  Container
                # stores retain them just like every other borrowed object;
                # only the freshly boxed/raw scalar and fresh exact-expression
                # lanes below need a balancing release.
                return False
            # A name in an object slot is borrowed: marshal_to_object passes
            # its pointer through, even when the semantic type is scalar.
            # This includes a nullable local whose last inferred arm is None
            # but whose live value is a heap object. Releasing that load after
            # a container store consumes the local's reference; rebinding the
            # local then frees an object the container still holds.
            slot = self.env.get(expr.ident)
            if slot is not None:
                return not isinstance(slot[1], ir.PointerType)
            module_global = self._module_globals.get(expr.ident)
            if module_global is not None:
                return not isinstance(module_global[0].value_type, ir.PointerType)
        return isinstance(value_ty, (IntType, FloatType, BoolType, NoneType))

    def _pcc_pointer_source_needs_pin(self, expr: Expr) -> bool:
        """Whether a native pointer result can move during later evaluation.

        String literals are emitted as internal PY_FLAG_IMMORTAL globals;
        bool and None literals resolve to the runtime's immortal singleton
        globals.  Their addresses are fixed for the image lifetime, so
        pinning each occurrence only duplicates cleanup IR.  Every other
        pointer source remains conservative: dynamic strings and all heap
        objects still pin across allocation/safepoint-capable operations.
        """
        return not isinstance(expr, (BoolLit, NoneLit, StrLit))

    def _unary_is_dynamic(self, expr: UnaryOp) -> bool:
        """Whether ``_emit_unary`` dispatches ``expr`` through py_obj_neg & co.

        Mirrors the lowering: a unary ``-``/``+``/``~`` whose operand is not
        statically an int, bool, float, complex or class instance.
        """
        return expr.op in ("-", "+", "~") and not isinstance(
            getattr(expr.operand, "ty", None),
            (IntType, BoolType, FloatType, ComplexType, ClassType),
        )

    def _pcc_pointer_source_is_owned(self, expr: Expr) -> bool:
        """Whether a pointer-form expression result carries a fresh pcc ref.

        Most semantic ``int`` expressions use the raw i64 lane, so the generic
        object-ownership classifier intentionally returns false for them.
        Exact-int boundaries are different: literals/operations/calls produce
        fresh bignum objects, while an exact-int ``Name`` loads a borrowed ref
        from its rooted local slot.
        """
        if not self._raw_scaffold_object_rhs_is_owned(expr):
            return False
        if self._expr_returns_owned_object(expr):
            return True
        if isinstance(expr.ty, (IntType, BoolType)) and not isinstance(
            expr,
            Name,
        ):
            # This predicate is used only after codegen has observed an actual
            # pointer value.  In that representation, a non-Name int/bool
            # expression is a fresh boxed object even when its value would fit
            # the raw scalar lane.  Exact-int Names remain borrowed local loads.
            return True
        return False

    def _call_instantiates_module_class(self, expr: Call) -> bool:
        """Whether ``expr`` calls a class this module defines."""
        if isinstance(getattr(expr.func, "ty", None), ClassType):
            return True
        return (
            isinstance(expr.func, Name)
            and hasattr(self, "class_lowering")
            and self._names_class(expr.func.ident)
        )

    def _raw_scaffold_object_rhs_is_owned(self, expr: Expr) -> bool:
        if not self._module_uses_raw_int_scaffold:
            return True
        if isinstance(expr.ty, (IntType, BoolType)) and (
            isinstance(expr, BinOp)
            or (isinstance(expr, UnaryOp) and expr.op in ("-", "~", "+"))
        ):
            # These operations can promote to fresh boxed integers even in
            # a module whose usual integer lane is raw i64. Pointer-aware
            # callers must consume that owner; the raw-lane callers still
            # reject non-pointer values before considering object cleanup.
            return True
        if isinstance(expr, UnaryOp) and self._unary_is_dynamic(expr):
            # A dynamic unary operator calls py_obj_neg / py_obj_pos /
            # py_obj_invert, each of which returns a new reference.
            return True
        if isinstance(expr, Call):
            native_call = self._native_builtin_value_kind_for_expr(expr.func)
            if (
                native_call == "os._pcc_sha256_file_hex"
                or native_call == "os._pcc_sha256_file_hex_bounded"
            ):
                return True
            if (
                native_call == "pcc.virtual_thread.spawn"
                or native_call == "pcc.virtual_thread.continuation"
                or native_call == "pcc.virtual_thread.completed"
                or native_call == "pcc.virtual_thread.call"
                or native_call == "pcc.virtual_thread.join"
                or native_call == "pcc.virtual_thread.current"
                or native_call == "pcc.virtual_thread.result"
                or native_call == "pcc.virtual_thread.exception"
                or native_call == "pcc.virtual_thread.mpsc"
                or native_call == "pcc.virtual_thread.oneshot"
                or native_call == "pcc.virtual_thread.sender_clone"
                or native_call == "pcc.virtual_thread.recv"
                or native_call == "pcc.virtual_thread.select2"
            ):
                # Mirror _expr_returns_owned_object even in C-ABI-exporting
                # raw-scaffold modules.  These native calls still return an
                # ordinary owned PyObject pointer whose local owner must be
                # consumed on rebind/exit.
                return True
        # Runtime ports / bootstrap modules that export C ABI symbols
        # usually manage object refs by hand. For ordinary user scripts
        # that import pcc.extern just to reach native APIs, track only
        # object-producing expressions we can identify with reasonable
        # confidence.
        if isinstance(expr, Subscript):
            receiver_ty = getattr(expr.obj, "ty", None)
            if isinstance(receiver_ty, (ListType, TupleType, DictType)):
                # Exact-container public getitem helpers return a NEW ref even
                # when a C-ABI/raw-scaffold module otherwise applies its
                # conservative result-type filter.  The exact receiver shape
                # is the ownership proof for Dyn and object projections alike.
                return True
        if self._module_has_c_abi_export:
            if (
                not getattr(self, "_runtime_port_module", False)
                and isinstance(expr, Call)
                and self._call_instantiates_module_class(expr)
            ):
                # Instantiation allocates a fresh instance whatever reference
                # discipline the module's raw ABI helpers follow; treating it
                # as borrowed leaked every temporary and never ran __del__.
                return True
            return isinstance(expr, (ListExpr, DictExpr, TupleExpr, StrLit, BytesLit))
        if isinstance(expr, (ListExpr, DictExpr, TupleExpr, StrLit, BytesLit)):
            return True
        if isinstance(expr, Subscript):
            return self._return_type_is_owned_object(getattr(expr, "ty", None))
        if self._expr_returns_unsafe_raw_pointer(expr):
            return False
        if not isinstance(expr, Call):
            return self._expr_returns_owned_object(expr)
        if self._weakref_constructor_kind_for_expr(
            expr
        ) is not None or self._weakref_call_expr_returns_owned_object(expr):
            return True
        if isinstance(expr.func, Attr):
            expr_ty = getattr(expr, "ty", None)
            return self._return_type_is_owned_object(expr_ty)

        if isinstance(expr.func, Name):
            callee = expr.func.ident
            if callee in ("next", "anext") and len(expr.args) == 1:
                return True
            if (
                hasattr(self, "class_lowering")
                and callee in self.class_lowering.classes
            ):
                return True
            if callee in getattr(self, "functions", {}):
                return self._expr_returns_owned_object(expr)

        func_ty = getattr(expr.func, "ty", None)
        if isinstance(func_ty, ClassType):
            # Class constructors always produce Python objects.
            return True

        if isinstance(expr.func, Name) and expr.func.ident in {
            "list",
            "dict",
            "tuple",
            "set",
            "frozenset",
            "str",
            "bytes",
        }:
            # Keep this in sync with the builtin-constructor set in
            # _expr_returns_owned_object: omitting one (str was missing
            # until 2026-06-12) makes raw-scaffold modules skip
            # release-on-rebind for that constructor's results and leak
            # one object per call.
            return True

        return False

    def _valueclass_payload_expr_fields_are_owned(self, expr: Expr) -> bool:
        expr_ty = getattr(expr, "ty", None)
        if expr_ty is None or not self._is_valueclass_payload_type(expr_ty):
            return False
        if not isinstance(expr, Call) or not isinstance(expr.func, Name):
            return False
        if not hasattr(self, "class_lowering"):
            return False
        if self._local_hides_class(expr.func.ident):
            return False
        class_name = self._resolve_class_alias(expr.func.ident)
        info = self.class_lowering.classes.get(class_name)
        return info is not None and bool(getattr(info, "valueclass", False))

    def _mark_owned_local_if_object(
        self,
        name: str,
        ir_ty: ir.Type,
        expr: Optional[Expr] = None,
    ) -> None:
        if self.current_func_def is None:
            return
        if expr is not None and not self._raw_scaffold_object_rhs_is_owned(expr):
            return
        if name in getattr(self, "_current_global_names", set()):
            return
        if name in getattr(self, "_current_param_names", set()):
            return
        if not isinstance(ir_ty, ir.PointerType):
            return
        if not self._ir_type_matches(ir_ty, _CSTR):
            return
        if expr is not None and not self._expr_returns_owned_object(expr):
            return
        self._owned_local_names.add(name)
        slot = self.env.get(name)
        if slot is not None:
            alloca, _slot_ir_ty, _decl_ty = slot
            self._ensure_owned_local_gc_root(name, alloca, ir_ty)

    def _as_gc_ptr(
        self,
        value: ir.Value,
        *,
        name: str = "",
    ) -> ir.Value:
        if value.type == _CSTR:
            return value
        cast_name = name
        if cast_name == "":
            cast_name = self._fresh("gc.ptr")
        result = self.builder.bitcast(
            value,
            _CSTR,
            name=cast_name,
        )
        from pcc.frontends.python.codegen.private_frame_scopes import record_root_pointer_alias
        record_root_pointer_alias(self, result, value)
        return result

    def _gc_frames_unregistered(self) -> bool:
        """Whether this function's frame entries would publish nothing.

        The one collector registers no frame, so a direct record answers a
        frame entry or leave with nothing (runtime_abi._DIRECT_ANSWERS).
        Asking here also skips the slot and map proofs behind each call. IR
        text keeps the calls: the precise stack maps are planned from them.
        """
        return self.builder._direct_indexed_no_text

    def _emit_entry_gc_frame_enter(
        self,
        frame_map: ir.Value,
        slots: ir.Value,
    ) -> None:
        if self._gc_frames_unregistered():
            return
        # Reuse self.builder rather than constructing a local
        # ``tmp_builder = ir.IRBuilder(entry)``: under pcc-py self-host
        # the local-variable IRBuilder alias didn't reliably register in
        # ``_ir_builder_env_flags``, causing ``tmp_builder.bitcast(...)``
        # to fall through scaffold dispatch and pick ``Value.bitcast``
        # (1 positional arg) instead of the 3-arg IRBuilder.bitcast,
        # producing "Value.bitcast: too many positional args" during the
        # pcc1→pcc2 stage. Save/restore the builder's insertion point
        # around the entry-block emission.
        saved_block = self.builder._block
        self._position_at_entry_hoist_point()
        frame_map_ptr = frame_map
        if frame_map_ptr.type != _CSTR:
            frame_map_ptr = self.builder.bitcast(
                frame_map,
                _CSTR,
                name=self._fresh("gc.frame.map.ptr"),
            )
        slots_ptr = slots
        if slots_ptr.type != _CSTR:
            slots_ptr = self.builder.bitcast(
                slots,
                _CSTR,
                name=self._fresh("gc.frame.slots.ptr"),
            )
        self.builder.call(
            self.runtime[self._gc_frame_entry("pcc_gc_frame_enter", slots, frame_map)],
            [frame_map_ptr, slots_ptr],
        )
        self.builder.position_at_end(saved_block)

    def _gc_frame_entry(self, name: str, slots: ir.Value, frame_map=None) -> str:
        """The runtime frame entry for ``slots``: ``name`` or its ``_mapped`` form.

        Code that carries precise stack-map tables registers a stack frame
        through the mapped entry, which the runtime skips while the stack
        walk roots that frame. Persistent module and generator heap storage
        keeps its explicit owner. Proven activation-private stack groups may
        be mapped even when emitted inside a generator/async resume body.
        """
        from pcc.frontends.python.codegen.private_frame_scopes import (
            private_frame_scope, paired_private_frame_symbol,
        )
        original = name
        local = private_frame_scope(self, name, slots, frame_map)
        if local:
            name = name + "_local"
        mapped = self._precise_stack_frames_mapped
        if mapped is None:
            from pcc.backend.precise_stackmap import precise_stackmap_tables_enabled

            mapped = bool(
                not getattr(self, "_freestanding_module", False)
                and precise_stackmap_tables_enabled(getattr(self, "_target_triple", "") or None)
            )
            self._precise_stack_frames_mapped = mapped
        if not mapped:
            return paired_private_frame_symbol(self, original, slots, name)
        if isinstance(slots, ir.GlobalVariable):
            return paired_private_frame_symbol(self, original, slots, name)
        generator_contexts = getattr(self, "_generator_ctx_stack", ())
        if not local and generator_contexts and (
            generator_contexts[-1].get("resume_function") is self.current_function
        ):
            return paired_private_frame_symbol(self, original, slots, name)
        self._mark_walked_frames()
        return paired_private_frame_symbol(self, original, slots, name + "_mapped")

    def _mark_walked_frames(self) -> None:
        """Let the self backend drop this module's mapped frame entries.

        Program code linked by the owned link runs under the stack-map table
        its main publishes, the only root source of mapped frames; such an
        executable cannot link with ``PCC_SELF_LINK=cc`` (main references the
        table). Library and runtime modules can be linked without a table (a
        C host, the cc reference route), so their entries keep asking the
        runtime, which registers them only while no table is published.
        """
        if getattr(self, "_python_library", False) or getattr(
            self, "_runtime_port_module", False
        ):
            return
        from pcc.backend.self_backend_aarch64_gc_calls import GC_WALKED_FRAMES_MARKER

        if self.module.globals.get(GC_WALKED_FRAMES_MARKER) is not None:
            return
        from pcc.backend.precise_stackmap import precise_stackmap_target_publishes_tables

        if not precise_stackmap_target_publishes_tables(
            getattr(self, "_target_triple", "") or None
        ) or os.environ.get("PCC_SELF_LINK", "").strip().lower() == "cc":
            return
        marker = ir.GlobalVariable(self.module, _I8, name=GC_WALKED_FRAMES_MARKER)
        marker.linkage = "internal"
        marker.global_constant = True
        marker.initializer = ir.Constant(_I8, 1)

    def _emit_current_gc_frame_enter(
        self,
        frame_map: ir.Value,
        slots: ir.Value,
    ) -> None:
        if self._gc_frames_unregistered():
            return
        frame_map_ptr = frame_map
        if frame_map_ptr.type != _CSTR:
            frame_map_ptr = self.builder.bitcast(
                frame_map,
                _CSTR,
                name=self._fresh("gc.frame.map.ptr"),
            )
        slots_ptr = slots
        if slots_ptr.type != _CSTR:
            slots_ptr = self.builder.bitcast(
                slots,
                _CSTR,
                name=self._fresh("gc.frame.slots.ptr"),
            )
        self.builder.call(
            self.runtime[self._gc_frame_entry("pcc_gc_frame_enter", slots, frame_map)],
            [frame_map_ptr, slots_ptr],
        )

    def _emit_current_gc_frame_enter_lifo(
        self,
        frame_map: ir.Value,
        slots: ir.Value,
    ) -> None:
        if self._gc_frames_unregistered():
            return
        frame_map_ptr = frame_map
        if frame_map_ptr.type != _CSTR:
            frame_map_ptr = self.builder.bitcast(
                frame_map,
                _CSTR,
                name=self._fresh("gc.frame.lifo.map.ptr"),
            )
        slots_ptr = slots
        if slots_ptr.type != _CSTR:
            slots_ptr = self.builder.bitcast(
                slots,
                _CSTR,
                name=self._fresh("gc.frame.lifo.slots.ptr"),
            )
        self.builder.call(
            self.runtime[self._gc_frame_entry("pcc_gc_frame_enter_lifo", slots, frame_map)],
            [frame_map_ptr, slots_ptr],
        )

    def _gc_one_slot_frame_map(self) -> ir.GlobalVariable:
        name = ".pcc.gc.frame.map.1"
        existing = self.module.globals.get(name)
        if existing is not None:
            return existing
        gv = ir.GlobalVariable(self.module, _I32, name=name)
        gv.linkage = "internal"
        gv.global_constant = True
        gv.initializer = ir.Constant(_I32, 1)
        return gv

    def _gc_one_slot_borrowed_frame_map(self) -> ir.GlobalVariable:
        name = ".pcc.gc.frame.map.borrowed.1"
        existing = self.module.globals.get(name)
        if existing is not None:
            return existing
        gv = ir.GlobalVariable(self.module, _I32, name=name)
        gv.linkage = "internal"
        gv.global_constant = True
        gv.initializer = ir.Constant(_I32, -1)
        return gv

    def _ensure_owned_local_gc_root(
        self,
        name: str,
        alloca: ir.Value,
        ir_ty: ir.Type,
    ) -> None:
        if self.current_func_def is None:
            return
        if name in getattr(self, "_current_global_names", set()):
            return
        if (
            name in getattr(self, "_current_param_names", set())
            and not self._exact_int_env_flags.get(name, False)
            and name not in getattr(self, "_for_target_owned_names", set())
        ):
            return
        self._ensure_local_gc_frame_root(
            name,
            alloca,
            ir_ty,
            self._gc_one_slot_frame_map(),
        )

    def _ensure_borrowed_local_gc_root(
        self,
        name: str,
        alloca: ir.Value,
        ir_ty: ir.Type,
    ) -> None:
        self._ensure_local_gc_frame_root(
            name,
            alloca,
            ir_ty,
            self._gc_one_slot_borrowed_frame_map(),
        )
        if name in getattr(self, "_gc_rooted_local_names", set()):
            self._borrowed_gc_rooted_local_names.add(name)

    def _ensure_local_gc_frame_root(
        self,
        name: str,
        alloca: ir.Value,
        ir_ty: ir.Type,
        frame_map: ir.Value | None = None,
        *,
        allow_module: bool = False,
    ) -> None:
        if getattr(self, "_freestanding_module", False):
            # Freestanding modules have no GC service, so there is nothing for
            # a root frame to report to and every pointer in them is raw. The
            # emitted-IR verification rejects any managed-runtime reference in
            # such a module, and this is where that came from: a `c_ptr`
            # returned by a sibling export and bound to a local (`found =
            # pcc_strchrnul(...)` in `strchr`) looked like a managed object, so
            # `pcc_gc_frame_enter` was emitted and `freestanding_mem_str.py`
            # stopped compiling. `_UNSAFE_RAW_POINTER_RETURNS` only names
            # unsafe intrinsics, so it cannot cover a module's own exports.
            return
        if self.current_func_def is None and not allow_module:
            return
        if name in getattr(self, "_current_global_names", set()):
            return
        if not isinstance(ir_ty, ir.PointerType):
            return
        if not self._ir_type_matches(ir_ty, _CSTR):
            return
        fn = self.current_function
        if fn is None:
            return
        # Registration is ALLOCA-keyed per function, not name-keyed. A local
        # name can be re-bound to a fresh alloca inside one function (scope
        # pop -> new slot); the old name-keyed dedup skipped frame_enter for
        # the new alloca while owned-flag management kept releasing through
        # it. Moving backends (#3/#4) then never healed that slot during
        # relocation remap, and the flag-guarded release decref'd a stale
        # pre-relocation pointer once the source memory was reused
        # (pproxy pcc1 worker BAD_INCREF, gc3/gc4).
        #
        # Dedup by OBJECT IDENTITY, never by value-name strings: alloca
        # name uniquification timing differs between the host compiler and
        # the self-hosted stages, and a name-string key made pcc1 emit a
        # different enter/leave count than pcc0/pcc2 (pcc2/pcc3 byte drift).
        if not hasattr(self, "_fn_gc_root_slot_registry"):
            self._fn_gc_root_slot_registry = {}
        registry = self._fn_gc_root_slot_registry.setdefault(fn.name, [])
        for entry in registry:
            if entry[1] is alloca:
                if name not in getattr(self, "_gc_rooted_local_names", set()):
                    self._gc_rooted_local_names.add(name)
                return
        if frame_map is None:
            frame_map = self._gc_one_slot_frame_map()
        from pcc.frontends.python.codegen.frame_root_groups import (
            frame_root_group,
        )
        group = frame_root_group(self, alloca)
        registration_slot = alloca
        new_registration = True
        if group is not None:
            expected_map = (self._gc_one_slot_borrowed_frame_map()
                            if group.get("borrowed", False) else self._gc_one_slot_frame_map())
            if frame_map is not expected_map:
                role = "borrowed" if group.get("borrowed", False) else "owning"
                raise L1CodegenError("root group requires an " + role + " frame map")
            registration_slot = group["base"]
            frame_map = group["map"]
            new_registration = not group["registered"]
        if new_registration:
            self._emit_entry_gc_frame_enter(frame_map, registration_slot)
            if group is not None:
                group["registered"] = True
        registry.append((name, alloca))
        self._gc_rooted_local_names.add(name)
        if not hasattr(self, "_gc_rooted_local_order"):
            self._gc_rooted_local_order = []
        self._gc_rooted_local_order.append(name)
        self._patch_fn_err_exit_gc_root_leave(name, alloca)
        # Entry enters always run, so every exit must leave every slot:
        # retro-patch this slot's leave into exit sites whose cleanup was
        # emitted before this slot existed (e.g. an early `return` lowered
        # before a later re-binding created this alloca).
        if new_registration and hasattr(self, "_fn_gc_root_exit_sites"):
            if fn.name in self._fn_gc_root_exit_sites:
                for site in self._fn_gc_root_exit_sites[fn.name]:
                    self._insert_gc_frame_leave_before_terminator(site, registration_slot)

    def _emit_gc_frame_leave_for_slot(self, alloca: ir.Value) -> None:
        if self._gc_frames_unregistered():
            return
        self.builder.call(
            self.runtime[self._gc_frame_entry("pcc_gc_frame_leave", alloca)],
            [
                self._as_gc_ptr(
                    alloca,
                    name=self._fresh("gc.frame.leave.ptr"),
                )
            ],
        )

    def _emit_gc_frame_leave_lifo_for_slot(self, alloca: ir.Value) -> None:
        if self._gc_frames_unregistered():
            return
        self.builder.call(
            self.runtime[self._gc_frame_entry("pcc_gc_frame_leave_lifo", alloca)],
            [
                self._as_gc_ptr(
                    alloca,
                    name=self._fresh("gc.frame.lifo.leave.ptr"),
                )
            ],
        )

    def _insert_gc_frame_leave_before_terminator(
        self,
        block: ir.Block,
        alloca: ir.Value,
    ) -> bool:
        if self._gc_frames_unregistered():
            return True
        terminator = None
        for instr in reversed(block._instrs):
            if self._instruction_is_terminator(instr):
                terminator = instr
                break
        if terminator is None:
            return False
        save_block = self.builder._block
        anchor = terminator
        for owner, return_block, handoff in self._return_handoff_sites:
            if owner is self.current_function and return_block is block:
                anchor = handoff
                break
        self.builder.position_before(anchor)
        self._emit_gc_frame_leave_for_slot(alloca)
        self.builder.position_at_end(save_block)
        return True

    def _patch_fn_err_exit_gc_root_leave(
        self,
        name: str,
        alloca: ir.Value,
    ) -> None:
        fn = self.current_function
        if fn is None:
            return
        err_bb = self._fn_release_blocks.get(fn.name)
        if err_bb is None:
            return
        # An owned local can be discovered after err.exit already exists.
        # Patch its release into the entry block, whose branch precedes the
        # finish block containing every root leave. Where the flag is false, a
        # borrowed or unbound value is untouched. The one exit of a function
        # lets go of the last name first, as CPython does with a frame.
        at = 0 if self._has_one_exit() else -1
        owned = self._fn_err_exit_owned_slots.get(fn.name, [])
        index = 0
        while index < len(owned):
            entry = owned[index]
            if entry[1] is alloca and not entry[3]:
                flag = entry[2]
                saved_block = self.builder._block
                self.builder.position_before(err_bb._instrs[at])
                if flag is ALWAYS_OWNED:
                    self._emit_release_owned_slot_if_flagged(name, alloca, flag)
                    owned[index] = (entry[0], entry[1], flag, True)
                    self.builder.position_at_end(saved_block)
                    index += 1
                    continue
                is_owned = self.builder.load(flag, name=self._fresh(name + ".err.owned"))
                slot_ptr = self._as_gc_ptr(alloca, name=self._fresh(name + ".err.slot"))
                # The call consumes exactly the slot's owned reference. It
                # clears the traced slot before any terminal callback, and
                # no copied managed pointer crosses a collection here.
                self.builder.call(
                    self.runtime["pcc_gc_clear_owned_root"],
                    [slot_ptr, self.builder.zext(is_owned, _I64, name=self._fresh(name + ".err.release"))],
                )
                owned[index] = (entry[0], entry[1], flag, True)
                self.builder.position_at_end(saved_block)
            index += 1

        registered = False
        for entry in self._fn_gc_root_slot_registry.get(fn.name, ()):
            if entry[1] is alloca:
                registered = True
                break
        if not registered:
            return
        # Root leaves retain their separate physical-slot ledger. An owned
        # flag registered after the leave must still get its release above.
        if not hasattr(self, "_fn_err_exit_gc_root_slots"):
            self._fn_err_exit_gc_root_slots = {}
        patched = self._fn_err_exit_gc_root_slots.setdefault(fn.name, [])
        from pcc.frontends.python.codegen.frame_root_groups import (
            frame_root_group,
        )
        group = frame_root_group(self, alloca)
        registration_slot = alloca if group is None else group["base"]
        for done in patched:
            if done is registration_slot:
                return
        finish_bb = self._fn_err_exit_finish_blocks[fn.name]
        if not self._insert_gc_frame_leave_before_terminator(finish_bb, registration_slot):
            return
        patched.append(registration_slot)

    def _discard_owned_local_gc_root(self, name: str, alloca: ir.Value) -> None:
        # Compile-time bookkeeping only — do NOT emit a mid-function
        # frame_leave. The slot is an entry-block alloca (valid for the
        # whole call, always object-or-null), so staying registered is safe;
        # the per-slot registry emits the balancing leave at every function
        # exit. A mid-function leave here unregistered slots that re-entered
        # owned management on a later path/iteration, leaving them invisible
        # to the moving-GC relocation remap (gc3/gc4 stale-release UAF).
        if name not in getattr(self, "_gc_rooted_local_names", set()):
            return
        self._gc_rooted_local_names.discard(name)
        self._borrowed_gc_rooted_local_names.discard(name)

    def _ensure_owned_local_flag(
        self,
        name: str,
        alloca: Optional[ir.Value] = None,
        *,
        allow_module: bool = False,
        always: bool = False,
    ) -> ir.Value:
        """The flag that says whether the cell of a name owns its value.

        ``always``: this cell is empty or owns its value wherever the function
        stands, so there is nothing to note (ALWAYS_OWNED). The text form has
        a flag for each name all the same."""
        flag = self._owned_local_flag_slots.get(name)
        flag_alloca = self._owned_local_flag_allocas.get(name)
        if flag is not None and (alloca is None or flag_alloca is alloca):
            return flag
        if always and self.builder._direct_indexed_no_text:
            flag = ALWAYS_OWNED
        else:
            flag = self._alloca_in_entry(_I1, name=f"{name}.owned")
            self._store_entry_initializer(flag, ir.Constant(_I1, 0))
        self._owned_local_flag_slots[name] = flag
        if alloca is not None:
            self._owned_local_flag_allocas[name] = alloca
        else:
            self._owned_local_flag_allocas.pop(name, None)
        if alloca is not None and (self.current_func_def is not None or allow_module):
            fn = self.current_function
            if fn is not None and name not in self._current_global_names:
                entries = self._fn_err_exit_owned_slots.setdefault(fn.name, [])
                entries.append((name, alloca, flag, False))
                self._patch_fn_err_exit_gc_root_leave(name, alloca)
        return flag

    def _owned_local_flag_for(
        self,
        name: str,
        alloca: Optional[ir.Value] = None,
    ) -> Optional[ir.Value]:
        flag = self._owned_local_flag_slots.get(name)
        if flag is None or alloca is None:
            return flag
        flag_alloca = self._owned_local_flag_allocas.get(name)
        if flag_alloca is alloca:
            return flag
        return None

    def _emit_release_owned_local_if_flagged(
        self,
        name: str,
        alloca: ir.Value,
        incoming: Optional[ir.Value] = None,
    ) -> Optional[ir.Value]:
        """Release the slot's owned value before a store.

        With ``incoming`` (a borrowed value about to be stored), the slot keeps
        its reference when it already holds that object: ``x = x or y`` selects
        the old value without a new reference, so releasing it first would
        free the object the store then binds. The i1 result says whether the
        slot still owns its (identical) value.
        """
        flag = self._ensure_owned_local_flag(name, alloca)
        if cell_is_empty(self, name, alloca):
            if incoming is not None:
                self._gc_retain(incoming, name=self._fresh(name + ".incoming"))
                return flag
            return None
        if incoming is None:
            self._emit_release_owned_slot_if_flagged(name, alloca, flag)
            return None
        if flag is ALWAYS_OWNED:
            # The cell gets a reference of its own to the borrowed value.
            self._gc_retain(incoming, name=self._fresh(name + ".incoming"))
            self._emit_release_owned_slot_if_flagged(name, alloca, flag)
            return flag
        is_owned = self.builder.load(
            flag,
            name=self._fresh(f"{name}.owned.load"),
        )
        fn = self.current_function
        entry_bb = self.builder.block
        release_bb = fn.append_basic_block(name=self._fresh(f"{name}.owned.release"))
        cont_bb = fn.append_basic_block(name=self._fresh(f"{name}.owned.cont"))
        alias_bb = fn.append_basic_block(name=self._fresh(f"{name}.owned.alias"))
        keep_bb = fn.append_basic_block(name=self._fresh(f"{name}.owned.keep"))
        self.builder.cbranch(is_owned, alias_bb, cont_bb)
        self.builder.position_at_end(alias_bb)
        current = self.builder.load(alloca, name=self._fresh(name + ".alias.current"))
        same = self.builder.icmp_unsigned(
            "==",
            self._as_gc_ptr(current, name=self._fresh(name + ".alias.current.gc")),
            self._as_gc_ptr(incoming, name=self._fresh(name + ".alias.incoming")),
            name=self._fresh(name + ".alias.same"),
        )
        self.builder.cbranch(same, keep_bb, release_bb)
        self.builder.position_at_end(keep_bb)
        self.builder.branch(cont_bb)
        self.builder.position_at_end(release_bb)
        # Each owned local slot contains exactly one reference. Clear the
        # flag and slot before a terminal release can call back or collect;
        # the root-store primitive performs the one matching decref.
        self.builder.store(ir.Constant(_I1, 0), flag)
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [self._as_gc_ptr(alloca, name=self._fresh(name + ".release.gc.slot")),
             ir.Constant(_CSTR, None)],
        )
        self.builder.branch(cont_bb)
        self.builder.position_at_end(cont_bb)
        kept = self.builder.phi(_I1, name=self._fresh(name + ".owned.kept"))
        kept.add_incoming(ir.Constant(_I1, 0), entry_bb)
        kept.add_incoming(ir.Constant(_I1, 1), keep_bb)
        kept.add_incoming(ir.Constant(_I1, 0), release_bb)
        return kept

    def _emit_release_owned_slot_if_flagged(
        self,
        name: str,
        alloca: ir.Value,
        flag: ir.Value,
    ) -> None:
        """Release ``alloca``'s owned value when ``flag`` says it holds one."""
        if flag is ALWAYS_OWNED:
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [self._as_gc_ptr(alloca, name=self._fresh(name + ".release.gc.slot")), ir.Constant(_CSTR, None)],
            )
            return
        is_owned = self.builder.load(
            flag,
            name=self._fresh(f"{name}.owned.load"),
        )
        fn = self.current_function
        release_bb = fn.append_basic_block(name=self._fresh(f"{name}.owned.release"))
        cont_bb = fn.append_basic_block(name=self._fresh(f"{name}.owned.cont"))
        self.builder.cbranch(is_owned, release_bb, cont_bb)
        self.builder.position_at_end(release_bb)
        # Each owned local slot contains exactly one reference. Clear the
        # flag and slot before a terminal release can call back or collect;
        # the root-store primitive performs the one matching decref.
        self.builder.store(ir.Constant(_I1, 0), flag)
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [self._as_gc_ptr(alloca, name=self._fresh(name + ".release.gc.slot")),
             ir.Constant(_CSTR, None)],
        )
        self.builder.branch(cont_bb)
        self.builder.position_at_end(cont_bb)

    def _unpack_target_value_is_owned(self, value_ty: Type) -> bool:
        # Dynamic unpack sites can carry either a real PyObject* or a native
        # pointer-shaped value (for example dataclass / AST string fields in
        # the bootstrap compiler). Without stronger element ownership metadata,
        # treating DynType unpack results as owned PyObject*s is unsafe.
        return not isinstance(value_ty, DynType)

    def _mark_owned_local_for_unpack_target(
        self,
        target: Name,
        value_ty: Type,
        value_is_owned: Optional[bool] = None,
    ) -> None:
        """Mark a tuple-unpack ``Name`` target as owning the
        assignment source value.

        Unpacked elements come from APIs returning new refs (tuple/list
        getitem), so local-name bindings should be released on scope
        exit just like regular assignments.
        """
        if value_is_owned is None:
            value_is_owned = self._unpack_target_value_is_owned(value_ty)
        if not value_is_owned:
            return
        if self.current_func_def is None:
            return
        if target.ident in getattr(self, "_current_global_names", set()):
            return
        if target.ident in getattr(self, "_current_param_names", set()):
            return
        slot = self.env.get(target.ident)
        if slot is None:
            return
        _alloca, ir_ty, _decl_ty = slot
        if not isinstance(ir_ty, ir.PointerType):
            return
        if not self._ir_type_matches(ir_ty, _CSTR):
            return
        self._owned_local_names.add(target.ident)
        self._ensure_owned_local_gc_root(target.ident, _alloca, ir_ty)

    def _release_existing_owned_local(self, name: str) -> None:
        if name not in getattr(self, "_owned_local_names", set()):
            return
        slot = self.env.get(name)
        if slot is None:
            return
        alloca, ir_ty, _decl_ty = slot
        if not isinstance(ir_ty, ir.PointerType):
            return
        if not self._ir_type_matches(ir_ty, _CSTR):
            return
        if name in self._owned_local_has_value:
            self._emit_release_owned_local_if_flagged(name, alloca)
        self._discard_owned_local_gc_root(name, alloca)
        self._owned_local_names.discard(name)
        self._owned_local_has_value.discard(name)

    def _maybe_emit_discard_assignment(self, target: Name, value_expr: Expr) -> bool:
        if target.ident != "_" or self.current_func_def is None:
            return False
        if not self._raw_scaffold_object_rhs_is_owned(value_expr):
            return False
        if not self._expr_returns_owned_object(value_expr):
            return False
        self._release_existing_owned_local(target.ident)
        value = self._emit_expr(value_expr)
        self._gc_release_if_owned(value, value_expr)
        self.env.pop(target.ident, None)
        self.env_class_hint.pop(target.ident, None)
        self.env_list_elem_class_hint.pop(target.ident, None)
        self._cpy_env_flags.pop(target.ident, None)
        return True

    def _emit_owned_local_cleanup(
        self, skip_name: Optional[str] = None, skip_payload=None, shared_exit_leaves: bool = False,
        shared_pinned_target=None,
    ):
        """Release this exit's locals; leave every root frame unless
        ``shared_exit_leaves`` (the caller branches to the shared return
        exit, which leaves them once for every return). A shared return may
        supply ``shared_pinned_target`` to receive its exact pinned-cleanup
        chain head instead of emitting that suffix at this insertion point.
        """
        self._emit_owned_valueclass_cleanup(skip_payload)
        if self.current_func_def is None:
            for record in reversed(self._fn_gc_root_slot_registry.get(self.current_function.name, ())):
                self._emit_gc_frame_leave_for_slot(record[1])
            return
        collect_shared_pinned = shared_exit_leaves and shared_pinned_target is not None
        plan = self._owned_local_cleanup_plan(skip_name, collect_shared_pinned)
        owned_releases = plan[0]
        root_clears = plan[1]
        for owned_entry in owned_releases:
            self._emit_release_owned_slot_if_flagged(
                owned_entry[0], owned_entry[1], owned_entry[2],
            )
        shared_pinned_slots = []
        for root_entry in root_clears:
            if root_entry[2] == "shared":
                shared_pinned_slots.append(root_entry[1])
                continue
            self._emit_cleanup_root_clear(root_entry[1], root_entry[2])
        if shared_exit_leaves:
            # Not an exit site: retro-patched leaves belong on the shared exit.
            if shared_pinned_target is not None:
                return self._shared_return_pinned_cleanup(
                    shared_pinned_slots, shared_pinned_target,
                )
            return
        self._emit_exit_frame_leaves(skip_payload)

    def _owned_local_cleanup_plan(
        self, skip_name: Optional[str] = None, collect_shared_pinned: bool = False,
    ):
        """The releases one activation exit performs, chosen before emission.

        Returns ``(owned, rooted)``: ``owned`` lists ``(name, slot, flag)``,
        each released when its owned flag is set; ``rooted`` lists the pinned
        root slots ``(name, slot, kind)`` to clear, ``kind`` "fresh" (a
        fresh container's temporary root), "shared" (left to a shared
        return's pinned suffix, with ``collect_shared_pinned``) or "clear".
        A generator's parks and returns merge the plans of all their exits
        into one shared exit (``generator_lowering``).
        """
        owned: list = []
        # In raw-int-scaffold mode, object-local ownership handling is
        # conservative for C-ABI-exporting/runtime modules, but user
        # scripts can still accumulate tracked locals from object-producing
        # assignments.
        # The last name first, as CPython lets go of a frame.
        owned_names = getattr(self, "_owned_local_names", set())
        for name in reversed([name for name in self.env if name in owned_names]):
            if name in getattr(self, "_current_global_names", set()):
                continue
            if (
                name in getattr(self, "_current_param_names", set())
                and not self._exact_int_env_flags.get(name, False)
                and name not in getattr(self, "_for_target_owned_names", set())
            ):
                continue
            slot = self.env.get(name)
            if slot is None:
                continue
            alloca, ir_ty, _declared_ty = slot
            if not isinstance(ir_ty, ir.PointerType):
                continue
            if not self._ir_type_matches(ir_ty, _CSTR):
                continue
            if name in self._owned_local_has_value and name != skip_name:
                flag = self._ensure_owned_local_flag(name, alloca)
                owned.append((name, alloca, flag))
        rooted: list = []
        rooted_names = getattr(self, "_gc_rooted_local_names", set())
        root_order = list(getattr(self, "_gc_rooted_local_order", []))
        for name in sorted(rooted_names.difference(set(root_order))):
            root_order.append(name)
        emitted_root_unpins: set[str] = set()
        for name in reversed(root_order):
            if name in emitted_root_unpins:
                continue
            if name not in rooted_names:
                continue
            emitted_root_unpins.add(name)
            if name in getattr(self, "_owned_local_names", set()):
                continue
            if name in getattr(self, "_current_global_names", set()):
                continue
            slot = self.env.get(name)
            if slot is None:
                continue
            alloca, ir_ty, _declared_ty = slot
            if not isinstance(ir_ty, ir.PointerType):
                continue
            if not self._ir_type_matches(ir_ty, _CSTR):
                continue
            # Only a pinned root owns its slot's reference; an exit leaves
            # every other rooted local's slot as it is.
            if name not in getattr(self, "_pinned_gc_rooted_local_names", set()):
                continue
            kind = "clear"
            if collect_shared_pinned:
                # Preserve this return's exact sequence, including physical
                # slot aliases. Only the emitted suffix is shared; selection
                # still uses this return's names, environment and ownership.
                kind = "shared"
            elif id(alloca) in self._fresh_container_root_slots:
                # A literal's fresh-container root clears as it was set.
                kind = "fresh"
            rooted.append((name, alloca, kind))
        return owned, rooted

    def _emit_cleanup_root_clear(self, alloca: ir.Value, kind: str) -> None:
        """Clear one rooted local at an exit, as ``_owned_local_cleanup_plan`` chose."""
        root_ptr = self._as_gc_ptr(alloca, name=self._fresh("gc.root.cleanup.ptr"))
        if kind == "fresh":
            self.builder.call(self.runtime["pcc_gc_temp_root_leave_fresh"], [root_ptr])
            return
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [root_ptr, ir.Constant(_CSTR, None)],
        )

    def _emit_exit_frame_leaves(self, skip_payload=None) -> None:
        """Leave every root frame at an exit and record the exit for patching.

        Leave every slot this function ever frame-registered, newest
        first, exactly once per slot. Leaves are driven by the per-slot
        registry (not by name-keyed sets resolved through env) so a name
        re-bound to a fresh alloca leaves BOTH slots and the enter/leave
        ledger stays balanced on every exit path.
        """
        fn = self.current_function
        contexts = getattr(self, "_generator_ctx_stack", ())
        if contexts and contexts[-1].get("resume_function") is fn:
            from pcc.frontends.python.codegen.generator_lowering import emit_generator_context_leaves

            emit_generator_context_leaves(self, contexts[-1])
        registry: list = []
        if fn is not None and hasattr(self, "_fn_gc_root_slot_registry"):
            if fn.name in self._fn_gc_root_slot_registry:
                registry = self._fn_gc_root_slot_registry[fn.name]
        # Keep the owners alive: an id must not outlive its exact slot.
        emitted_slot_leaves: dict = {}
        payload_handoff_roots = self._valueclass_payload_owned_roots(skip_payload) if skip_payload is not None else ()
        from pcc.frontends.python.codegen.frame_root_groups import (
            frame_root_group,
        )
        for entry in reversed(registry):
            entry_alloca = entry[1]
            if any(root is entry_alloca for root in payload_handoff_roots):
                continue
            group = frame_root_group(self, entry_alloca)
            if group is not None:
                entry_alloca = group["base"]
            slot_id = id(entry_alloca)
            if slot_id in emitted_slot_leaves:
                continue
            emitted_slot_leaves[slot_id] = entry_alloca
            self._emit_gc_frame_leave_for_slot(entry_alloca)
        # Record this exit so slots registered AFTER this cleanup was
        # emitted retro-patch their leave into it (their entry enter always
        # runs, so this exit must leave them too).
        if fn is not None:
            if not hasattr(self, "_fn_gc_root_exit_sites"):
                self._fn_gc_root_exit_sites = {}
            sites = self._fn_gc_root_exit_sites.setdefault(fn.name, [])
            block = self.builder._block
            recorded = False
            for site in sites:
                if site is block:
                    recorded = True
            if not recorded:
                sites.append(block)

    def _store_entry_initializer(self, ptr: ir.Value, value: ir.Value) -> None:
        # Use self.builder rather than ``tmp_builder = ir.IRBuilder(entry)``:
        # the local-variable IRBuilder alias doesn't reliably register in
        # _ir_builder_env_flags under pcc-py self-host, so method calls on
        # it fall through scaffold dispatch into CPython fallback (see
        # _emit_entry_gc_frame_enter for the same pattern).
        saved_block = self.builder._block
        self._position_at_entry_hoist_point()
        self.builder.store(value, ptr)
        self.builder.position_at_end(saved_block)

    def _position_at_entry_hoist_point(self) -> None:
        """Position the builder where entry-hoisted protocol code belongs.

        The text oracle splits the entry block at the first raise-capable
        call, so "before the entry terminator" lands ahead of every
        exceptional path.  A direct/no-text function keeps executing in the
        same logical block past its inline error edges; there the same point
        is immediately before the first edge's trigger, otherwise before the
        terminator, otherwise the end of the block.
        """
        fn = self.current_function
        entry = fn.blocks[0]
        anchor = None
        if self._entry_inline_edge_anchor_function is fn:
            anchor = self._entry_inline_edge_anchor_record
        if anchor is not None:
            self.builder.position_before(anchor)
            return
        # The owned compact emitter installs every terminator through the
        # builder's terminating APIs and never appends raw text without
        # marking the function. Avoid re-reading its growing entry prefix.
        # A text/custom/mixed owner retains the reverse textual oracle.
        if (type(fn) is ir.Function and type(fn.module) is ir.Module
                and type(entry) is ir.Block and entry.parent is fn
                and type(self.builder) is ir.IRBuilder
                and self.builder._direct_indexed_no_text
                and fn._direct_indexed_builder is not None
                and not fn.module._direct_indexed_retain_text):
            if not entry._terminated and not fn._has_raw_text_records:
                self.builder.position_at_end(entry)
                return
            # Even if another block used raw text, a verified final record
            # is exactly where the reverse scan would stop. Avoid the
            # second forward identity scan inside position_before.
            if entry._terminated and entry._instrs:
                index = len(entry._instrs) - 1
                last = entry._instrs[index]
                if (type(last) is ir.InstructionRecord and last.block is entry
                        and self._instruction_is_terminator(last)):
                    self.builder._block = entry
                    self.builder._fn = fn
                    self.builder._pos = index
                    return
        terminator = None
        for instr in reversed(entry._instrs):
            if self._instruction_is_terminator(instr):
                terminator = instr
                break
        if terminator is not None:
            self.builder.position_before(terminator)
        else:
            self.builder.position_at_end(entry)
