"""Callable object materialization helpers for Layer-1 codegen."""
from __future__ import annotations

from dataclasses import replace as _replace
from typing import Optional

from pcc.ir.compat import ir
from pcc.runtime.py.py_abi_constants import PY_TYPE_TUPLE

from pcc.frontends.python.py_ast import (
    Assign,
    Attr,
    BinOp,
    BoolExpr,
    BoolLit,
    BytesLit,
    Call,
    ClassType,
    DictExpr,
    DictType,
    DynType,
    Expr,
    FloatLit,
    IfExpr,
    IntLit,
    IntType,
    ListExpr,
    Name,
    NoneLit,
    NoneType,
    RawPointerType,
    Slice,
    SourceSpan,
    StrLit,
    StrType,
    Subscript,
    TupleExpr,
    TupleType,
    Type,
    UnaryOp,
    ValueArrayType,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.call_resolution_lowering import _static_default_literal
from pcc.frontends.python.codegen.constant_tuples import constant_key, constant_tuple
from pcc.frontends.python.codegen.class_body_scope import class_frame_follows
from pcc.frontends.python.codegen.class_model_lowering import _class_type_like
from pcc.frontends.python.codegen.class_override_index import makes_plain_instances
from pcc.frontends.python.codegen.name_lowering import check_class_bound
from pcc.frontends.python.codegen.builtin_exceptions import (
    BUILTIN_EXC_TAG as _BUILTIN_EXC_TAG,
    builtin_call_is_rebound,
    builtin_name_uses_module_lookup,
)
from pcc.frontends.python.codegen.static_object_operands import (
    dict_display_evaluates_operands_first,
    emit_borrowed_runtime_operand,
    emit_nonmoving_literal_operand,
)
from pcc.frontends.python.codegen.errors import CPythonValueRequired, L1CodegenError
from pcc.frontends.python.codegen.hoist_boxing import closure_boxed_parameters
from pcc.frontends.python.codegen.local_bound_lowering import check_local_bound, is_bound_here, is_unpublished_def
from pcc.frontends.python.codegen.ownership_lowering import operand_just_emptied
from pcc.frontends.python.codegen.cpy_import_state import (
    live_import_name_slot,
)
from pcc.frontends.python.codegen.operand_cells import (
    ErrorExitCells,
    call_words_array,
    shared_place,
    check_reused_cell,
    operand_cells,
)
from pcc.frontends.python.codegen.operand_owner import PLAIN_OPERANDS
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.runtime_call_effects import NO_SAFEPOINT_RUNTIME_FUNCTIONS


_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


def _pointer_free_valueclass_layout_matches(actual, expected) -> bool:
    """Exact scalar-only aggregate layout; no pointer can cross the join."""
    if isinstance(actual, ir.LiteralStructType):
        if not isinstance(expected, ir.LiteralStructType):
            return False
        if actual.packed != expected.packed or len(actual.elements) != len(expected.elements):
            return False
        if not actual.elements:
            return False
        for index, child in enumerate(actual.elements):
            if not _pointer_free_valueclass_layout_matches(child, expected.elements[index]):
                return False
        return True
    if isinstance(actual, ir.IntType):
        return (isinstance(expected, ir.IntType)
                and actual.width == expected.width and actual.width in (1, 64))
    return isinstance(actual, ir.DoubleType) and isinstance(expected, ir.DoubleType)


def _guarded_import_payload_result(host, expr, name, fn, fd, payload_arguments=None):
    """Admit only a typed consumer and the live provider's exact valueclass result.

    No name-based stability assumption: the ordinary native-entry guard still
    selects between the evaluated function and the dynamic callable. Aggregate
    arguments require the independent lexical snapshot proof for every such
    position. Pointers inside payloads, defaults, and suspensions remain on
    the existing route.
    """
    sinks = getattr(host, "_slot_call_payload_sinks", None)
    if not sinks or sinks[-1][0] is not expr:
        return None
    if (not isinstance(expr.func, Name) or expr.func.ident != name
            or live_import_name_slot(host, name) is None
            or host._cross_module_func_defs.get(name) is not fd
            or host.functions.get(name) is not fn
            or host._slot_call_result_sink(expr) is None
            or getattr(host, "_generator_ctx_stack", ())
            or getattr(host, "_hoisted_capture_params", {}).get(name)
            or not fd.has_return_annotation
            or fd.decorators or expr.kwargs or fn.function_type.var_arg):
        return None
    target = sinks[-1][1]
    declared = fd.return_ty
    if (not isinstance(target, ClassType) or not isinstance(declared, ClassType)
            or not target.valueclass or not declared.valueclass
            or not target.module or target.module != declared.module
            or target.name != declared.name or target.fields != declared.fields):
        return None
    if len(expr.args) != len(fd.args) or len(fd.args) != len(fn.function_type.args):
        return None
    for index, arg in enumerate(fd.args):
        if (not arg.name or arg.kind not in ("pos", "pos_only")
                or arg.default is not None or arg.has_default
                or isinstance(arg.annotation, RawPointerType)):
            return None
        argument_type = fn.function_type.args[index]
        if host._is_valueclass_payload_type(arg.annotation):
            # Never trust an aggregate annotation on its own. The combined
            # route passes the exact per-position lexical snapshot proof.
            if (payload_arguments is None or index not in payload_arguments
                    or not _same_qualified_valueclass(payload_arguments[index][0], arg.annotation)
                    or not isinstance(argument_type, ir.LiteralStructType)
                    or not _pointer_free_valueclass_layout_matches(
                        argument_type, host._valueclass_payload_ir_type(arg.annotation))):
                return None
        elif not (isinstance(argument_type, (ir.PointerType, ir.DoubleType))
                  or isinstance(argument_type, ir.IntType) and argument_type.width in (1, 64)):
            return None
    expected = host._valueclass_payload_ir_type(target)
    actual = fn.function_type.return_type
    if (not isinstance(actual, ir.LiteralStructType)
            or not _pointer_free_valueclass_layout_matches(actual, expected)):
        return None
    return target


def _same_qualified_valueclass(left, right) -> bool:
    return (isinstance(left, ClassType) and isinstance(right, ClassType)
            and left.valueclass and right.valueclass
            and bool(left.module) and left.module == right.module
            and left.name == right.name and left.fields == right.fields)


def _explicit_lexical_valueclass_argument(host, expr, declared, layout):
    """Return the actual local slot only for a source-declared raw binding."""
    if (not isinstance(expr, Name)
            or not _same_qualified_valueclass(expr.ty, declared)
            or host.current_func_def is None
            or expr.ident in host._current_global_names
            or expr.ident in host._module_globals
            or live_import_name_slot(host, expr.ident) is not None
            or host._cpy_env_flags.get(expr.ident, False)):
        return None
    entry = host.env.get(expr.ident)
    if (entry is None or not _same_qualified_valueclass(entry[2], declared)
            or not isinstance(entry[1], ir.LiteralStructType)
            or not _pointer_free_valueclass_layout_matches(entry[1], layout)):
        return None
    # A typed formal or an explicit top-level local declaration admits a
    # lexical value. Inferred/intermediate object projections do not. Nested
    # declarations are deliberately not inferred from a branch.
    explicit = False
    for formal in host.current_func_def.args:
        if formal.name == expr.ident:
            if not _same_qualified_valueclass(formal.annotation, declared):
                return None
            explicit = True
    for statement in host.current_func_def.body:
        if not isinstance(statement, Assign) or statement.annotation is None:
            continue
        for target in statement.targets:
            if isinstance(target, Name) and target.ident == expr.ident:
                if not _same_qualified_valueclass(statement.annotation, declared):
                    return None
                explicit = True
    return entry[0] if explicit else None


def _guarded_import_payload_arguments(host, expr, name, fn, fd, combined=False):
    """Classify explicit pointer-free valueclass arguments of live imports.

    A combined caller must separately prove the explicit result intent and
    exact result ABI before emitting anything.
    """
    if (not isinstance(expr.func, Name) or expr.func.ident != name
            or live_import_name_slot(host, name) is None
            or host._cross_module_func_defs.get(name) is not fd
            or host.functions.get(name) is not fn
            or getattr(host, "_generator_ctx_stack", ())
            or getattr(host, "_hoisted_capture_params", {}).get(name)
            or fd.decorators or fn.function_type.var_arg):
        return None
    ret = fn.function_type.return_type
    if combined:
        # The complete combined proof still calls the result classifier.
        # Do not infer a raw result for ordinary, object, or inferred uses.
        sinks = getattr(host, "_slot_call_payload_sinks", None)
        if (not isinstance(ret, ir.LiteralStructType) or not sinks
                or sinks[-1][0] is not expr):
            return None
    elif not (isinstance(ret, (ir.PointerType, ir.DoubleType, ir.VoidType))
              or isinstance(ret, ir.IntType) and ret.width in (1, 64)):
        return None
    # A bare '*' marks the boundary but occupies no ABI position. Map
    # each operand to its formal without reordering evaluation or passing
    # omitted defaults to a replacement callable.
    formals = []
    positions = {}
    for formal in fd.args:
        if not formal.name and formal.kind == "kw_only":
            continue
        if (not formal.name or formal.kind not in ("pos", "pos_only", "kw_only")
                or formal.name in positions or isinstance(formal.annotation, RawPointerType)):
            return None
        positions[formal.name] = len(formals)
        formals.append(formal)
    if len(formals) != len(fn.function_type.args) or len(expr.args) > len(formals):
        return None
    bound = [False] * len(formals)
    order = []
    for index in range(len(expr.args)):
        if formals[index].kind == "kw_only":
            return None
        order.append(index)
        bound[index] = True
    for keyword, _value in expr.kwargs:
        index = positions.get(keyword)
        if index is None or bound[index] or formals[index].kind == "pos_only":
            return None
        order.append(index)
        bound[index] = True
    for index, formal in enumerate(formals):
        if not bound[index] and (
                not formal.has_default or not _static_default_literal(formal.default)
                or host._is_valueclass_payload_type(formal.annotation)
                or isinstance(fn.function_type.args[index], ir.LiteralStructType)):
            return None
    payloads = {}
    preceding_lexical_reads = True
    for source_index, index in enumerate(order):
        formal = formals[index]
        if source_index < len(expr.args):
            argument = expr.args[source_index]
        else:
            argument = expr.kwargs[source_index - len(expr.args)][1]
        abi = fn.function_type.args[index]
        if isinstance(abi, ir.LiteralStructType):
            # Do not retain a compile-time slot across an earlier expression
            # that can create/rebind a local (e.g. a walrus). Plain lexical
            # Names and literal values do not rewrite the function's env.
            if not preceding_lexical_reads:
                return None
            declared = formal.annotation
            if not host._is_valueclass_payload_type(declared):
                return None
            expected = host._valueclass_payload_ir_type(declared)
            if not _pointer_free_valueclass_layout_matches(abi, expected):
                return None
            slot = _explicit_lexical_valueclass_argument(host, argument, declared, abi)
            if slot is None:
                return None
            payloads[source_index] = (declared, slot, abi)
        elif not (isinstance(abi, (ir.PointerType, ir.DoubleType))
                  or isinstance(abi, ir.IntType) and abi.width in (1, 64)):
            return None
        elif host._is_valueclass_payload_type(formal.annotation):
            return None
        if not isinstance(argument, (Name, IntLit, BoolLit, FloatLit, NoneLit, StrLit)):
            preceding_lexical_reads = False
    return payloads if payloads else None


def _is_known_success(status) -> bool:
    """A constant non-negative status: its check could branch nowhere."""
    return (isinstance(status, ir.Constant) and isinstance(status.value, int)
            and status.value >= 0)


def _is_no_lease(token) -> bool:
    """The no-op lease token 0: every lease under the one collector."""
    return (isinstance(token, ir.Constant) and isinstance(token.value, int)
            and token.value == 0)


def _slot_call_rejection_detail(expr, pointer: bool, cpython: bool) -> str:
    """Bounded source coordinates and finite state, never operand values."""
    location = "unknown"
    span = getattr(expr, "span", None)
    if span is not None:
        file = getattr(span, "file", None)
        line = getattr(span, "line", None)
        col = getattr(span, "col", None)
        if (type(file) is str and type(line) is int and type(col) is int
                and 0 <= line <= 2147483647 and 0 <= col <= 2147483647):
            tail = file[-240:]
            clean = "..." if len(file) > 240 else ""
            for char in tail:
                clean += char if " " <= char <= "~" else "?"
            location = f"{clean}:{line}:{col}"
    callee = "not-call"
    if isinstance(expr, Call):
        callee = "name" if isinstance(expr.func, Name) else (
            "attribute" if isinstance(expr.func, Attr) else "other"
        )
    return (
        f" [slot source={location} callee={callee} source-owner=none"
        " result-sink=unpublished owned=0 scalar=0 permanent=0"
        + (" pointer=1" if pointer else " pointer=0")
        + (" cpython=1]" if cpython else " cpython=0]")
    )


def literal_integer_runtime_operand(host, expression, label):
    """Normalize arithmetic bool leaves without materializing a temporary root."""
    if (isinstance(expression, (IntLit, BoolLit))
            and not getattr(host, "_generator_ctx_stack", ())):
        value = expression.value
        if isinstance(expression, BoolLit):
            value = 1 if value else 0
        return host._emit_int_literal_object(value)
    return host._emit_slot_call_literal_integer(expression, label)


def _reads_names_in_their_slots(host) -> bool:
    """Whether the code being lowered keeps its locals in frame roots that an
    operation can read: not a resumable body, nor code of the runtime."""
    return bool(getattr(host, "_gc_rooted_local_names", ())
                and not getattr(host, "_generator_ctx_stack", ())
                and not getattr(host, "_runtime_port_module", False)
                and not getattr(host, "_freestanding_module", False)
                and not getattr(host, "_python_library", False))


def frame_operand_sources(host, operands):
    """Stable private input roots, checked in source evaluation order.

    A general operand can rebind an earlier local. Restrict this borrowing
    to local-name pairs and leave cells, resumable frames and raw ABI code
    on their existing capture paths. Ownership belongs to physical slots.
    """
    if not all(isinstance(operand, Name) for operand in operands) or not _reads_names_in_their_slots(host):
        return None
    definition = getattr(host, "current_func_def", None)
    if definition is not None:
        boxed = closure_boxed_parameters(host, definition)
        if any(operand.ident in boxed for operand in operands):
            return None
    roots = tuple(host._frame_root_slot_for_operand(operand) for operand in operands)
    if any(root is None for root in roots):
        return None
    if any(host._expr_returns_unsafe_raw_pointer(operand) for operand in operands):
        return None
    sources = tuple(host._slot_call_name_source(operand) for operand in operands)
    if any(source is None or source[0] is not root for source, root in zip(sources, roots)):
        raise L1CodegenError("frame operand lost its authoritative slot")
    return sources


def set_frame_operand_modes(host, sources):
    """Install input lease modes for this call without copying the registry."""
    borrowed_operands = host._slot_call_borrowed_operands
    previous = []
    for slot, borrowed in sources:
        previous.append((slot, borrowed_operands.get(id(slot))))
        if borrowed:
            borrowed_operands[id(slot)] = slot
        else:
            borrowed_operands.pop(id(slot), None)
    return previous


def restore_frame_operand_modes(host, previous):
    borrowed_operands = host._slot_call_borrowed_operands
    for slot, original in reversed(previous):
        if original is None:
            borrowed_operands.pop(id(slot), None)
        else:
            borrowed_operands[id(slot)] = original


def stable_parameter_operand_source(host, expr):
    """Reuse only the authoritative, unchanged borrowed parameter owner."""
    if (isinstance(expr, Name)
            and expr.ident in getattr(host, "_current_param_names", ())
            and not getattr(host, "_generator_ctx_stack", ())
            and getattr(host, "current_func_def", None) is not None
            and expr.ident not in closure_boxed_parameters(host, host.current_func_def)):
        # The class mapping can shadow even a parameter of the enclosing
        # method. Its binding marker is not an owning slot. LOAD_NAME will
        # retry with the outer environment on a mapping miss.
        context = getattr(host, "_class_namespace_context", None)
        if context is not None and context[0] is host.current_function:
            return None
        source = host._slot_call_name_source(expr)
        if source is not None and source[1]:
            if not hasattr(host, "_slot_call_borrowed_operands"):
                host._slot_call_borrowed_operands = {}
            host._slot_call_borrowed_operands[id(source[0])] = source[0]
            return source[0]
    return None


def borrowed_receiver_slot(host, expr, label, roots, later=()):
    """The slot a call or attribute read uses for its receiver ``expr``.

    Nothing the operation runs reaches a private local, so its own slot holds
    the object throughout, unless an assignment expression in a ``later``
    operand binds the name (pcc/proof/operand_owner.py). That slot keeps its
    owner. Any other receiver gets a root. Both are appended to ``roots``: what
    releases these passes over the slot of a name.
    """
    receiver = host._emit_slot_call_operand(expr, label, later=later)
    roots.append(receiver)
    return receiver


def _call_operands(positional, keywords):
    """The values of a call in the order of its sources."""
    return tuple(positional) + tuple(value for _, value in keywords)


def name_keeps_operand(host, expr, later) -> bool:
    """Whether ``expr`` is a private local that holds its object until the
    operation is over: no ``later`` operand binds the name."""
    if (not isinstance(expr, Name) or not _reads_names_in_their_slots(host)
            or host._frame_root_slot_for_operand(expr) is None):
        return False
    definition = getattr(host, "current_func_def", None)
    if definition is not None and expr.ident in closure_boxed_parameters(host, definition):
        return False
    from pcc.frontends.python.codegen.cpy_call_lowering import _name_is_stored_in

    for operand in later:
        if not isinstance(operand, PLAIN_OPERANDS) and _name_is_stored_in(operand, expr.ident):
            return False
    return True


def _operand_is_quiet(host, expr) -> bool:
    """Whether evaluating ``expr`` runs nothing and cannot fail: a constant or
    a local that is bound. What was evaluated before it is the same after."""
    if not isinstance(expr, PLAIN_OPERANDS):
        return False
    if not isinstance(expr, Name):
        return True
    context = getattr(host, "_class_namespace_context", None)
    return (expr.ident in host.env and is_bound_here(host, expr)
            and (context is None or context[0] is not host.current_function))


# A direct user call passes object arguments as raw pointers. The callee
# stores them in its borrowed parameter frame before its first application
# gate, and a moving collector relocates only while every mutator is parked at
# such a gate (pcc_thread_all_stopped_at_gates); runtime polls never relocate.
# Collectors mark and rewrite that frame and the caller's root slots alike.
_GATE_FREE_ARGUMENT_LITERALS = (IntLit, FloatLit, BoolLit, NoneLit, StrLit, BytesLit)
# Exception-preserving cleanup of N root slots (pcc/runtime/py/py_cleanup_runtime.py).
_ROOTS_CLEANUP_HELPERS = {
    1: "py_cleanup_one_root_preserving_exception",
    2: "py_cleanup_two_roots_preserving_exception",
    3: "py_cleanup_three_roots_preserving_exception",
    4: "py_cleanup_four_roots_preserving_exception",
    5: "py_cleanup_five_roots_preserving_exception",
}
# What the shape of a call with unpacked operands has room for.
_UNPACKED_OPERANDS = 16
# Root names of a runtime call's operands, and how many parts of an f-string
# py_str_concat_parts joins at once.
_OPERAND_LABELS = (".left", ".right", ".third", ".fourth", ".fifth", ".sixth")
_FSTRING_PARTS = 6


def direct_call_argument_reads_stable_root(host, expr, target_ty) -> bool:
    """``expr`` reads an object root of this activation the call cannot rebind.

    Such an argument needs no pin: its slot keeps the object alive, and the
    callee's frame covers it before any relocation. Only locals and
    parameters of an ordinary program function qualify; module globals,
    CPython values, every binding of a resumable body and runtime library
    code (whose callees have no application gate) keep their pins; a global,
    or a local that a later argument rebinds, is owned (own_operand). A mutable
    closure capture is a boxed list, read through a subscript.
    """
    if not isinstance(expr, Name) or not isinstance(target_ty, DynType):
        return False
    if (getattr(host, "_generator_ctx_stack", ())
            or getattr(host, "current_func_def", None) is None
            or getattr(host, "_runtime_port_module", False)
            or getattr(host, "_python_library", False)):
        return False
    if expr.ident not in getattr(host, "_gc_rooted_local_names", ()):
        return False
    if host._cpy_env_flags.get(expr.ident, False):
        return False
    entry = host.env.get(expr.ident)
    if entry is None:
        return False
    slot = entry[0]
    global_entry = host._module_globals.get(expr.ident)
    if global_entry is not None and global_entry[0] is slot:
        return False
    registry = getattr(host, "_fn_gc_root_slot_registry", {}).get(
        host.current_function.name, ()
    )
    return any(item[1] is slot for item in registry)


def direct_call_argument_is_gate_free(host, expr, target_ty) -> bool:
    """Evaluating ``expr`` as a ``target_ty`` argument reaches no gate."""
    if isinstance(expr, _GATE_FREE_ARGUMENT_LITERALS):
        return True
    return direct_call_argument_reads_stable_root(host, expr, target_ty)


def direct_call_argument_is_managed(host, expr, value, target_ty) -> bool:
    """The call site pins ``value``, lowered from ``expr``, and releases it
    after the call when the argument was a fresh temporary.

    A C-ABI-exporting module's raw helpers pass borrowed views and boxed
    addresses by hand, so there only an argument expression that itself
    allocated a pcc object -- an instance constructed for the call -- is
    managed; treated as raw, every such temporary leaked and its ``__del__``
    never ran. Runtime ports keep their hand-managed references.
    """
    if getattr(host, "_freestanding_module", False):
        return False
    if getattr(host, "_module_has_c_abi_export", False) and (
        getattr(host, "_runtime_port_module", False)
        or not getattr(host, "_last_call_arg_owned_temp", False)
        or not host._pcc_pointer_source_is_owned(expr)
    ):
        return False
    return (
        not isinstance(target_ty, RawPointerType)
        and isinstance(value.type, ir.PointerType)
        and value not in host._cpy_values
    )


def pin_rooted_direct_call_arguments(host, rooted, pinned_arg_temps) -> None:
    """Pin the rooted arguments read so far: a later one may reach a gate."""
    for value in rooted:
        pinned_arg_temps.append((value, False))
    rooted.clear()


def emit_slot_call_packs(host, positional, keywords, roots, target, label, span, callable_root):
    """Evaluate a sole star operand before keywords but iterate it after their merge.

    Multiple positional operands build a sequence as they are evaluated.
    The caller keeps both returned roots until it has published the result.
    """
    deferred = host._slot_call_deferred_star(positional)
    args = (host._emit_slot_call_operand(deferred, label + ".args") if deferred is not None
            else host._emit_slot_call_args_tuple(positional, label + ".args"))
    roots.append(args)
    host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
    host._cpy_operand_cleanup_block = host._try_err_block
    kwargs = host._emit_slot_call_kwargs_object(keywords, None, span, label + ".kwargs", callable_root)
    roots.append(kwargs)
    host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
    host._cpy_operand_cleanup_block = host._try_err_block
    if deferred is not None:
        host._finish_slot_call_deferred_star(args, span, label + ".star")
    return args, kwargs


class CallObjectLoweringMixin:
    def _slot_call_published_module_ref(self, expr):
        """Locate an already-published callable without evaluating operands."""
        if isinstance(expr, Attr):
            base = expr.obj
            while isinstance(base, Attr):
                base = base.obj
            if isinstance(base, Name):
                if base.ident in self.env or base.ident in self._module_globals:
                    return None
                if base.ident in getattr(self, "_native_extension_module_env", {}):
                    return None
                alias = getattr(self, "_native_module_aliases", {}).get(base.ident)
                if alias is not None and alias in getattr(self, "_sibling_module_inits", ()):
                    return None
            export = self._native_module_expr_export_info(expr.obj, expr.name)
            if export is not None and export[1].get("kind") in ("function", "class"):
                return export[0], expr.name
            return None
        if not isinstance(expr, Name):
            return None
        name = expr.ident
        if name in self.env or name in self._module_globals:
            return None
        fn = self.functions.get(name)
        if fn is None:
            return None
        if name in self._cross_module_func_defs:
            # Compare the authoritative provider symbol, not an ambiguous
            # bare exported name. This also handles aliased and star imports.
            for module_name, exports in (self._native_module_exports or {}).items():
                for exported_name, info in exports.items():
                    if info.get("kind") != "function":
                        continue
                    owner = info.get("owning_module", module_name)
                    target = info.get("export_name", exported_name)
                    symbol = "user_" + self._module_symbol_suffix(owner) + "_" + target
                    if fn.name == symbol:
                        return owner, target
            raise L1CodegenError("imported callable has no authoritative published owner: " + name)
        if name in getattr(self, "_hoisted_capture_params", {}) or is_unpublished_def(self, name):
            return None
        fd = self._find_user_funcdef(name)
        for statement in self.ast_module.body:
            if statement is fd:
                return self.ast_module.name or "__main__", name
        return None

    def _slot_call_default_global_ref(self, expr):
        """The owner and name of another module's variable a default names.

        ``def reduce(function, iterable, initial=_REDUCE_NO_INITIAL)`` in
        functools, made a function object in an importing module, carries
        its default as ``__pcc_native_default_global_ref__("functools",
        "_REDUCE_NO_INITIAL")``. Its value is that module's attribute.
        """
        if not (isinstance(expr, Call) and isinstance(expr.func, Name)
                and expr.func.ident == "__pcc_native_default_global_ref__"
                and len(expr.args) == 2 and not expr.kwargs
                and isinstance(expr.args[0], StrLit) and isinstance(expr.args[1], StrLit)):
            return None
        module_name = expr.args[0].value
        attr_name = expr.args[1].value
        exports = (self._native_module_exports or {}).get(module_name)
        info = exports.get(attr_name) if isinstance(exports, dict) else None
        if not isinstance(info, dict) or info.get("kind") != "module_global":
            return None
        return module_name, attr_name

    def _emit_slot_call_module_value(self, module_name, attr_name, span, label, name_expr=None):
        """Publish the lookup's new owner before null checks or cleanup.

        ``name_expr`` is a name that a def of this module binds. Reading it
        is a global name lookup, not an attribute read: until the def runs
        it raises NameError, or reads the builtin of the same name.
        """
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block((output,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            if name_expr is not None:
                self._emit_module_name_lookup_into(
                    name_expr, output,
                    builtin_fallback=builtin_name_uses_module_lookup(self, name_expr.ident),
                )
                return output
            module_ptr = self._pooled_cstr_ptr(module_name, ".call.module")
            value = self.builder.call(
                self.runtime["py_module_attr_get"],
                [module_ptr, self._attr_name_ptr(attr_name)],
                name=self._fresh(label + ".lookup"),
            )
            self._publish_slot_call_owned(output, value, label="published callable")
            current = self.builder.load(output, name=self._fresh(label + ".current"))
            self._emit_attribute_error_if_null(current, attr_name, span, module_name)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _new_slot_call_root(self, label: str, synchronous_lexical: bool = False):
        """Register an empty owning operand slot before evaluating its value.

        Operand roots have lexical LIFO lifetimes. Their caller must install
        a ``_slot_call_cleanup_block`` before any fallible operation and leave
        them through release or take on success. Enrolling each temporary in
        function-wide ownership would duplicate its cleanup at every return,
        including returns emitted before the operand exists.

        Generator resume bodies retain the physical-slot/ownership registry:
        their operands can span suspension and need the existing frame-save
        protocol. Neither route treats a borrowed raw value as a new owner.
        """
        if getattr(self, "_freestanding_module", False):
            raise L1CodegenError("slot-call roots require the managed runtime")
        flag = None
        generator_contexts = getattr(self, "_generator_ctx_stack", ())
        generator_resume = bool(generator_contexts) and (
            generator_contexts[-1].get("resume_function") is self.current_function
        )
        # Opt in only for audited fixed-emission regions with no generated
        # suspension or continuation entry between activation and retirement.
        # Runtime calls may still collect or reenter; the lexical frame stays
        # registered until the existing release/take/error protocol leaves it.
        lexical_scope = generator_resume and generator_contexts[-1].get("lexical_slot_operands", False)
        lifo = not generator_resume or synchronous_lexical or lexical_scope
        # Only the physical alloca and its ownership record survive across
        # statements. Each activation still enters a fresh frame. Both
        # take/release and every exceptional cleanup empty the slot before
        # the next statement can execute.
        cells = operand_cells(self) if lifo else None
        if cells is not None:
            slot = cells.take()
            if slot is not None:
                check_reused_cell(self, slot)
                self._emit_current_gc_frame_enter_lifo(self._gc_one_slot_frame_map(), slot)
                return slot
        name = self._fresh(label + ".operand")
        if lifo:
            slot = self._alloca_in_entry(_CSTR, name=name, init_null=True)
            self._emit_current_gc_frame_enter_lifo(self._gc_one_slot_frame_map(), slot)
        else:
            from pcc.frontends.python.codegen.generator_lowering import (
                bind_generator_operand_root, note_generator_operand, take_generator_operand,
            )
            slot = take_generator_operand(self)
            if slot is not None:
                return slot
            slot, flag = bind_generator_operand_root(self, name)
            note_generator_operand(generator_contexts[-1], slot)
        if not hasattr(self, "_slot_call_root_records"):
            self._slot_call_root_records = []
        record = (slot, flag, lifo)
        record_index = len(self._slot_call_root_records)
        self._slot_call_root_records.append(record)
        if not hasattr(self, "_slot_call_root_record_index"):
            self._slot_call_root_record_index = {}
        self._slot_call_root_record_index[id(slot)] = (record_index, record)
        if cells is not None:
            cells.add(slot)
        return slot

    def _slot_call_root_is_registered(self, slot) -> bool:
        """Whether ``slot`` is an operand root this emitter registered."""
        indexed = getattr(self, "_slot_call_root_record_index", {}).get(id(slot))
        if indexed is None:
            return False
        position, record = indexed
        records = getattr(self, "_slot_call_root_records", ())
        return position < len(records) and records[position] is record and record[0] is slot

    def _slot_call_root_record(self, slot):
        # The list remains the ownership ledger. Index its exact slot identity
        # without comparing IR values, retaining the record strongly so an id
        # cannot outlive its key. Validate the position against the ledger to
        # preserve rejection when a diagnostic replaces or edits that list.
        records = getattr(self, "_slot_call_root_records", ())
        if not hasattr(self, "_slot_call_root_record_index"):
            self._slot_call_root_record_index = {}
        indexed = self._slot_call_root_record_index.get(id(slot))
        if indexed is not None:
            position, record = indexed
            if position < len(records) and records[position] is record and record[0] is slot:
                return record
        for position, record in enumerate(records):
            if record[0] is slot:
                self._slot_call_root_record_index[id(slot)] = (position, record)
                return record
        raise L1CodegenError("slot-call root was not registered by this emitter")

    def _emit_root_slot_move(
        self,
        destination,
        source,
        *,
        label: str = "",
        name: str = "",
        private_destination: bool = False,
    ):
        """Transfer the owner of ``source`` to the empty ``destination``; a status.

        Lexical operand roots are fresh stack cells whose addresses are not
        exposed to program writers. Persistent/generator slots and arbitrary
        locals/output parameters do not gain that proof from registration.
        ``private_destination`` is reserved for the fresh, hidden return
        cleanup alloca created by _emit_owned_return_through_finally.
        """
        arguments = [self._as_gc_ptr(destination), self._as_gc_ptr(source)]
        if label:
            name = self._fresh(label)
        source_private = False
        if self._slot_call_root_is_registered(source):
            source_private = self._slot_call_root_record(source)[2]
        destination_private = private_destination
        if not destination_private and self._slot_call_root_is_registered(destination):
            destination_private = self._slot_call_root_record(destination)[2]
        runtime_move = self.runtime["pcc_gc_root_move"]
        if not source_private or not destination_private or destination is source:
            return self.builder.call(runtime_move, arguments, name=name)

        if self.builder._direct_indexed_no_text:
            # Two different stack cells of this activation, the second empty:
            # the collector neither moves an object nor reads a stack cell, so
            # the owner goes from one to the other with nothing to refuse
            # (pcc/proof/slot_owners.py).
            value = self.builder.load(source, name=self._fresh("root.move.word"))
            self.builder.store(value, destination)
            self.builder.store(ir.Constant(value.type, None), source)
            self._emptied_operand = (source, self.builder._block, len(self.builder._block._instrs))
            return ir.Constant(_I64, 0)
        # This peek never dereferences an object. A heap pointer may become
        # stale while the fallback parks: only the authoritative slot addresses
        # go to that path. NULL/tagged words cannot be rewritten by a collector.
        value = self.builder.load(source, name=self._fresh("root.move.word"))
        bits = self.builder.ptrtoint(value, _I64, name=self._fresh("root.move.bits"))
        tagged = self.builder.icmp_unsigned(
            "!=", self.builder.and_(bits, ir.Constant(_I64, 1)), ir.Constant(_I64, 0),
        )
        empty_source = self.builder.icmp_unsigned("==", value, ir.Constant(value.type, None))
        scalar = self.builder.or_(tagged, empty_source, name=self._fresh("root.move.scalar"))
        function = self.current_function
        scalar_block = function.append_basic_block(self._fresh("root.move.scalar"))
        heap_block = function.append_basic_block(self._fresh("root.move.heap"))
        publish_block = function.append_basic_block(self._fresh("root.move.publish"))
        occupied_block = function.append_basic_block(self._fresh("root.move.occupied"))
        done_block = function.append_basic_block(self._fresh("root.move.done"))
        self.builder.cbranch(scalar, scalar_block, heap_block)
        self.builder.position_at_end(scalar_block)
        prior = self.builder.load(destination, name=self._fresh("root.move.destination"))
        empty_destination = self.builder.icmp_unsigned("==", prior, ir.Constant(prior.type, None))
        self.builder.cbranch(empty_destination, publish_block, occupied_block)
        self.builder.position_at_end(publish_block)
        self.builder.store(value, destination)
        self.builder.store(ir.Constant(value.type, None), source)
        self.builder.branch(done_block)
        self.builder.position_at_end(occupied_block)
        self.builder.branch(done_block)
        self.builder.position_at_end(heap_block)
        moved = self.builder.call(runtime_move, arguments, name=name)
        self.builder.branch(done_block)
        self.builder.position_at_end(done_block)
        status = self.builder.phi(_I64, name=self._fresh("root.move.status"))
        status.add_incoming(ir.Constant(_I64, 0), publish_block)
        status.add_incoming(ir.Constant(_I64, -4), occupied_block)
        status.add_incoming(moved, heap_block)
        return status

    def _slot_call_result_sink(self, expr):
        for candidate, slot, _published in reversed(getattr(self, "_slot_call_result_sinks", ())):
            if candidate is expr:
                return slot
        return None

    def _slot_call_note_published(self, slot) -> None:
        _slot, flag, _lifo = self._slot_call_root_record(slot)
        if flag is not None:
            self.builder.store(ir.Constant(_I1, 1), flag)
        sinks = getattr(self, "_slot_call_result_sinks", ())
        for index, entry in enumerate(sinks):
            if entry[1] is slot:
                sinks[index] = (entry[0], entry[1], True)

    def _release_slot_call_roots(self, roots) -> None:
        for slot in reversed(roots):
            if self._value_is_never_gc_object(slot) or self._slot_call_only_reads(slot):
                continue
            _slot, flag, lifo = self._slot_call_root_record(slot)
            self._note_operand_end(slot)
            emptied = operand_just_emptied(self, slot)
            if flag is not None:
                self.builder.store(ir.Constant(_I1, 0), flag)
            # Slot clearing precedes terminal decref/finalizers. No raw
            # managed pointer survives this release or another root's release.
            if not emptied:
                self.builder.call(
                    self.runtime["pcc_gc_store_root"],
                    [self._as_gc_ptr(slot), ir.Constant(_CSTR, None)],
                )
            if lifo:
                self._emit_gc_frame_leave_lifo_for_slot(slot)

    def _note_operand_end(self, slot) -> None:
        """The code being written ends the owner in ``slot``."""
        cells = operand_cells(self)
        if cells is not None:
            cells.note_end(slot)

    def _slot_call_only_reads(self, slot) -> bool:
        """Whether an operand's ``slot`` keeps its object after the operation:
        an unchanged parameter's, a name's (``later``) or a constant's."""
        for operands in (self._slot_call_borrowed_operands, self._slot_call_read_operands):
            if operands.get(id(slot)) is slot:
                return True
        return False

    def _roots_cleanup_helper(self, count):
        """The runtime's exception-preserving cleanup for COUNT root slots."""
        name = _ROOTS_CLEANUP_HELPERS[count]
        if name in self.runtime:
            return self.runtime[name]
        declared = self.module.globals.get(name)
        if declared is None:
            declared = ir.Function(
                self.module, ir.FunctionType(ir.VoidType(), [_CSTR] * count), name=name,
            )
        return declared

    def _slot_call_cleanup_block(self, roots, target, leases=()):
        # A token-0 lease (every lease under the one collector) needs no
        # release on the error edge.
        lease_owners = ()
        lease_keys = ()
        if leases:
            lease_owners = tuple(lease for lease in leases if not _is_no_lease(lease[1]))
            if lease_owners:
                lease_keys = tuple((id(slot), id(token)) for slot, token in lease_owners)
        if not roots and not lease_owners:
            return target
        # Snapshot the registration once. The key, helper choice and inline
        # releases must all describe the same ordered owners, even if a
        # diagnostic later changes a mutable ledger entry.
        root_owners = []
        root_keys = []
        plain_lifo = True
        for slot in roots:
            if self._value_is_never_gc_object(slot) or self._slot_call_only_reads(slot):
                continue
            record = self._slot_call_root_record(slot)
            flag = record[1]
            lifo = bool(record[2])
            root_owners.append((slot, flag, lifo))
            root_keys.append((id(slot), id(flag), lifo))
            if flag is not None or not lifo:
                plain_lifo = False
        if not root_owners and not lease_owners:
            return target
        if plain_lifo and not lease_owners and self._fn_err_exit_empties_operands(target):
            for slot, _flag, _lifo in root_owners:
                self._fn_err_exit_empty_operand(slot)
            return target
        # Share only this function's identical cleanup program. Keep all
        # identity-key owners alive in the value: IR Values do not define a
        # suitable structural equality, and bare ids can otherwise be reused.
        if not hasattr(self, "_slot_call_cleanup_function"):
            self._slot_call_cleanup_function = None
            self._slot_call_cleanup_blocks = {}
        if self._slot_call_cleanup_function is not self.current_function:
            self._slot_call_cleanup_function = self.current_function
            self._slot_call_cleanup_blocks = {}
        entry = getattr(self, "_current_entry_block", None)
        key = (tuple(root_keys), id(target), lease_keys, id(entry))
        prior = self._slot_call_cleanup_blocks.get(key)
        if prior is not None:
            return prior[0]
        cleanup = self.current_function.append_basic_block(self._fresh("call.slot.cleanup"))
        saved = self.builder._block
        self.builder.position_at_end(cleanup)
        # Keep caller-frame retirement visible to precise stack-map analysis.
        # Only the helper's own balanced exception frame is hidden by this call.
        # One to five plain LIFO owners without a flag: one runtime helper
        # runs the whole exception-preserving program (one exception scope
        # spans every release; chaining single-root helpers would hide the
        # first callback's error from the next). It releases the last owner
        # first, as the inline program below does.
        helper_roots = not lease_owners and 1 <= len(root_owners) <= 5 and plain_lifo
        one_lease = not root_owners and len(lease_owners) == 1
        if helper_roots or one_lease:
            if helper_roots:
                self.builder.call(
                    self._roots_cleanup_helper(len(root_owners)),
                    [self._as_gc_ptr(owner[0]) for owner in root_owners],
                )
                for owner in reversed(root_owners):
                    self._emit_gc_frame_leave_lifo_for_slot(owner[0])
            else:
                slot, token = lease_owners[0]
                self.builder.call(
                    self.runtime["py_cleanup_one_lease_preserving_exception"],
                    [self._as_gc_ptr(slot), token],
                )
            self.builder.branch(target)
            self.builder.position_at_end(saved)
            self._slot_call_cleanup_blocks[key] = (
                cleanup, tuple(root_owners), target, lease_owners, entry,
            )
            return cleanup
        exception_slot = None
        swap_exception = None
        if root_owners or lease_owners:
            # Register an empty cleanup-local owner before touching TLS. The
            # swap transfers its owned reference under the graph lock; no
            # borrowed exception pointer crosses registration or disposal.
            # This error edge cannot suspend, including in a generator resume.
            exception_slot = self._alloca_in_entry(
                _CSTR, name=self._fresh("call.slot.exception"), init_null=True,
            )
            self._emit_current_gc_frame_enter_lifo(
                self._gc_one_slot_frame_map(), exception_slot,
            )
            swap_exception = self.module.globals.get("py_tls_exc_swap_slot")
            if swap_exception is None:
                swap_exception = ir.Function(
                    self.module, ir.FunctionType(ir.VoidType(), [_CSTR]),
                    name="py_tls_exc_swap_slot",
                )
            self.builder.call(swap_exception, [self._as_gc_ptr(exception_slot)])
        for slot, token in reversed(lease_owners):
            # Cleanup must preserve the exception which selected this edge.
            self.builder.call(
                self.runtime["pcc_gc_foreign_lease_release"],
                [self._as_gc_ptr(slot), token],
            )
        # The exception frame is above the operand frames. Clear their owners
        # now, but retain every frame until the exception frame has left.
        # Reentrant disposal sees only registered, authoritative slots, and a
        # generator's function-owned flag is cleared before its value drops.
        for slot, flag, _lifo in reversed(root_owners):
            if flag is not None:
                self.builder.store(ir.Constant(_I1, 0), flag)
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [self._as_gc_ptr(slot), ir.Constant(_CSTR, None)],
            )
        if exception_slot is not None:
            # Weakref callbacks can clear TLS; finalizers can replace it. Drop
            # those errors before returning the original owner to TLS. The
            # second swap leaves this slot empty, so retiring its frame cannot
            # decref the restored exception or run another finalizer.
            self.builder.call(self.runtime["py_clear_exception"], [])
            self.builder.call(swap_exception, [self._as_gc_ptr(exception_slot)])
            self._emit_gc_frame_leave_lifo_for_slot(exception_slot)
        # All operand slots are empty, so these strict reverse-order frame
        # leaves cannot invoke another finalizer or clobber restored TLS.
        for slot, _flag, lifo in reversed(root_owners):
            if lifo:
                self._emit_gc_frame_leave_lifo_for_slot(slot)
        self.builder.branch(target)
        self.builder.position_at_end(saved)
        # Publish only a completed block. A failed build cannot leave a
        # partially emitted cleanup available to a later caller.
        self._slot_call_cleanup_blocks[key] = (
            cleanup, tuple(root_owners), target, lease_owners, entry,
        )
        return cleanup

    def _fn_err_exit_empties_operands(self, target) -> bool:
        """Whether ``target`` is the error exit of a function that ends there.

        An operand cell is null from the function's entry on, except while it
        owns a value. So the exit can empty every cell that a function has,
        once, and an edge to it needs no program of its own for the cells that
        are in use where it starts. The text form has a collector frame for
        each cell, which its own edge leaves; a generator keeps its cells."""
        function = self.current_function
        return (self.builder._direct_indexed_no_text and not getattr(self, "_generator_ctx_stack", ())
                and self._fn_err_exit_blocks.get(function.name) is target)

    def _fn_err_exit_empty_operand(self, slot) -> None:
        """Let the function's error exit empty ``slot``, before the cells and
        names that were there earlier, as the edges' own programs do."""
        function = self.current_function
        emptied = self._fn_err_exit_operands.get(function.name)
        if emptied is None:
            emptied = ErrorExitCells()
            self._fn_err_exit_operands[function.name] = emptied
        if id(slot) in emptied.members:
            return
        emptied.members[id(slot)] = slot
        cells = operand_cells(self)
        place = cells.place(slot) if cells is not None else -1
        index, offset = emptied.position_for(place)
        exit_block = self._fn_err_exit_blocks[function.name]
        written = len(exit_block._instrs)
        saved_block = self.builder._block
        saved_position = self.builder._pos
        self.builder.position_before(exit_block._instrs[offset])
        self.builder.call(self._roots_cleanup_helper(1), [self._as_gc_ptr(slot)])
        emptied.order.insert(index, (place, len(exit_block._instrs) - written))
        self.builder.position_at_end(saved_block)
        self.builder._pos = saved_position

    def _slot_call_status_report_helper(self) -> ir.Function:
        return self._failure_report_helper(False)

    def _failure_report_helper(self, attribute: bool) -> ir.Function:
        # Keep this private generated function in the existing module-owned
        # declaration map. A new generation replaces that map together with
        # its IR module; no native host-layout field or runtime ABI is added.
        key = "__pcc_slot_call_status_report"
        prefix = "_pcc_slot_call_status_report"
        if attribute:
            key = "__pcc_attribute_error_report"
            prefix = "_pcc_attribute_error_report"
        existing = self.runtime.get(key)
        if existing is not None:
            if existing.module is not self.module:
                raise L1CodegenError("slot-status reporter belongs to another module")
            return existing
        tag = _BUILTIN_EXC_TAG["AttributeError" if attribute else "RuntimeError"]
        name = self._fresh(prefix)
        while name in self.module.globals:
            name = self._fresh(prefix)
        helper: ir.Function = ir.Function(
            self.module,
            ir.FunctionType(ir.VoidType(), [_CSTR, _CSTR, _CSTR, _CSTR, _I32, _I1, _I64]),
            name=name,
        )
        helper.linkage = "internal"
        # Both ordinary owned inlining modes honor this attribute. Without
        # it, later optimization could recreate the per-site cold expansion.
        helper.attributes.add("noinline")
        message: ir.Value = helper.args[0]
        function_name: ir.Value = helper.args[1]
        filename: ir.Value = helper.args[2]
        source_line: ir.Value = helper.args[3]
        line: ir.Value = helper.args[4]
        has_frame: ir.Value = helper.args[5]
        carets: ir.Value = helper.args[6]
        entry = helper.append_basic_block("entry")
        report = helper.append_basic_block("report")
        frame = helper.append_basic_block("frame")
        raised = helper.append_basic_block("raised")
        raised_frame = helper.append_basic_block("raised.frame")
        done = helper.append_basic_block("done")
        saved_builder: ir.IRBuilder = self.builder
        self.builder = ir.IRBuilder(entry)
        try:
            pending = self.builder.call(self.runtime["py_err_occurred"], [])
            self.builder.cbranch(
                self.builder.icmp_signed("!=", pending, ir.Constant(_I64, 0)),
                raised, report,
            )
            self.builder.position_at_end(report)
            exception = self.builder.call(
                self.runtime["py_exc_new"], [ir.Constant(_I64, tag), message],
            )
            # Preserve the original borrowed py_raise protocol and call order.
            # py_runtime_error_if_unset uses py_raise_owned and adds its own
            # runtime traceback frame, so it is not an equivalent substitute.
            self.builder.call(self.runtime["py_raise"], [exception])
            # TLS retained the NEW constructor result, just as in the inline
            # error path. Retire the helper's owner before reading TLS again.
            self.builder.call(self.runtime["pcc_gc_release"], [exception])
            current = self.builder.call(self.runtime["py_current_exception"], [])
            self.builder.cbranch(has_frame, frame, done)
            self.builder.position_at_end(frame)
            self.builder.call(
                self.runtime["py_exc_append_frame_carets"],
                [current, function_name, filename, source_line, line, carets],
            )
            self.builder.branch(done)
            # An exception the operation left pending (a callee's raise)
            # stays the current one and passes through this frame's line:
            # CPython's traceback holds an entry for it, as the inline
            # error path of a successful status records one.
            self.builder.position_at_end(raised)
            self.builder.cbranch(has_frame, raised_frame, done)
            self.builder.position_at_end(raised_frame)
            pending_exception = self.builder.call(self.runtime["py_current_exception"], [])
            self.builder.call(
                self.runtime["py_exc_append_frame_carets"],
                [pending_exception, function_name, filename, source_line, line, carets],
            )
            self.builder.branch(done)
            self.builder.position_at_end(done)
            self.builder.ret_void()
        finally:
            self.builder = saved_builder
        # Only publish a complete helper. Its parameters are static C strings
        # and fixed scalars. Caller roots stay registered across this call;
        # no managed owner or lease is transferred to the helper.
        self.runtime[key] = helper
        return helper

    def _slot_call_lease_acquire(self, helper: str, slot, name: str):
        """A slot call's address lease: token 0, with no runtime call.

        pcc has one collector (docs/status.md, "One collector"), which never
        moves an object; every address lease is the no-op token 0 and its
        release answers 0. The token stays a value so that its consumers keep
        their shape: a constant 0 makes _slot_call_check_status and
        _slot_call_cleanup_block emit nothing for it."""
        return ir.Constant(_I64, 0)

    def _slot_call_lease_release(self, slot, token, name: str):
        """Release a slot-call lease: the one collector answers 0."""
        return ir.Constant(_I64, 0)

    def _slot_call_check_status(self, status, operation: str, span=None) -> None:
        if _is_known_success(status):
            return
        if (span is not None and self.builder._direct_indexed_no_text and not self._stands_for_c_code()
                and not class_frame_follows(self)):
            # The operation has raised. Where one has not, the landing that
            # records the frame raises (py_exc_append_current_frame).
            self._emit_post_call_err_check(span, error_status=status)
            return
        failed = self.builder.icmp_signed("<", status, ir.Constant(_I64, 0))
        error = self.current_function.append_basic_block(self._fresh("call.slot.error"))
        ready = self.builder._block
        if not self._try_inline_error_edge(failed, error, span, -1):
            ready = self.current_function.append_basic_block(self._fresh("call.slot.ready"))
            self.builder.cbranch(failed, error, ready)
        self.builder.position_at_end(error)
        self._emit_failure_report("slot-call " + operation + " failed", span, False)
        self.builder.position_at_end(ready)

    def _emit_failure_report(self, text: str, span, attribute: bool) -> None:
        target = self._current_try_err_block()
        if target is None:
            target = self._ensure_fn_err_exit()
        helper: ir.Function = self._failure_report_helper(attribute)
        message = self._pooled_cstr_ptr(text, ".exc.msg")
        function_name = ir.Constant(_CSTR, None)
        filename = ir.Constant(_CSTR, None)
        source_line = ir.Constant(_CSTR, None)
        line = ir.Constant(_I32, 0)
        carets = ir.Constant(_I64, 0)
        if self._stands_for_c_code() or class_frame_follows(self):
            span = None
        if span is not None:
            function_name = self._pooled_cstr_ptr(self._traceback_func_name(), ".tb.func")
            filename = self._pooled_cstr_ptr(span.file or "<unknown>", ".tb.file")
            display = self._traceback_display(span)
            source_line = self._pooled_cstr_ptr(display[0], ".tb.source")
            line = ir.Constant(_I32, int(span.line))
            carets = ir.Constant(_I64, display[1])
        # Only the already-cold status failure edge calls the reporter. It
        # returns with the selected TLS exception intact; each site keeps its
        # exact cleanup successor and its existing registered root/lease state.
        self.builder.call(
            helper,
            [message, function_name, filename, source_line, line,
             ir.Constant(_I1, 1 if span is not None else 0), carets],
        )
        self.builder.branch(target)

    def _slot_call_copy_source(self, destination, source, borrowed=False, span=None) -> None:
        registry = getattr(self, "_fn_gc_root_slot_registry", {}).get(
            self.current_function.name, (),
        )
        private = True
        for slot in (source, destination):
            if not (self._slot_call_root_is_registered(slot)
                    or any(item[1] is slot for item in registry)):
                private = False
            if any(entry[0] is slot for entry in self._module_globals.values()):
                private = False
        if private and self.builder._direct_indexed_no_text:
            # The collector moves nothing: a counted reference is the copy, and
            # the destination, which is empty, refuses none (slot_owners.py).
            value = self.builder.load(source, name=self._fresh("call.slot.copy.local"))
            self.builder.call(self.runtime["py_incref"], [self._as_gc_ptr(value)])
            self.builder.store(value, destination)
            return
        if private:
            # This operation exposes only slots, never a raw object address.
            # Its later binder owns the address lease; copying a private root
            # need not acquire and immediately retire another one first.
            copied = self.builder.call(
                self.runtime["pcc_gc_root_copy_local"],
                [self._as_gc_ptr(destination), self._as_gc_ptr(source),
                 ir.Constant(_I64, 1 if borrowed else 0)],
                name=self._fresh("call.slot.copy.local"),
            )
            self._slot_call_check_status(copied, "operand copy", span)
            return
        # The binder needs an independently owned authoritative slot, not a
        # raw address between operand evaluations. The one collector's copy
        # returns a status only: no address lease is taken, so none is
        # released (item 2 (d) 4c).
        helper = "pcc_gc_root_copy_borrowed" if borrowed else "pcc_gc_root_copy"
        status = self.builder.call(
            self.runtime[helper], [self._as_gc_ptr(destination), self._as_gc_ptr(source)],
            name=self._fresh("call.slot.copy"),
        )
        self._slot_call_check_status(status, "operand copy", span)

    def _slot_call_name_source(self, expr):
        """Return an existing native object slot, never a newly rooted load."""
        check_local_bound(self, expr)
        if live_import_name_slot(self, expr.ident) is not None:
            return None
        entry = self.env.get(expr.ident)
        if entry is not None:
            slot, ir_ty, declared_ty = entry
            if self._cpy_env_flags.get(expr.ident, False):
                raise CPythonValueRequired(
                    "slot-call CPython name requires an output-slot bridge: " + expr.ident
                )
            if isinstance(declared_ty, RawPointerType):
                raise L1CodegenError("raw pointer cannot be a slot-call operand: " + expr.ident)
            if not self._ir_type_matches(ir_ty, _CSTR):
                return None
            # Globals may also be installed in env inside a global statement.
            global_entry = self._module_globals.get(expr.ident)
            if global_entry is not None and global_entry[0] is slot:
                if self._module_global_needs_bound_check(expr.ident):
                    if builtin_name_uses_module_lookup(self, expr.ident):
                        return None  # _emit_name falls back to the builtin
                    self._emit_module_global_bound_check(expr.ident, expr)
                if getattr(self, "_cpy_module_flags", {}).get(expr.ident, False):
                    raise CPythonValueRequired("slot-call CPython global requires an output-slot bridge: " + expr.ident)
                return slot, False
            registry = getattr(self, "_fn_gc_root_slot_registry", {}).get(self.current_function.name, ())
            if not any(item[1] is slot for item in registry):
                if self._slot_call_root_is_registered(slot):
                    # A name bound to an owning operand root (an inlined
                    # lambda's parameter) reads that root while it is bound.
                    return slot, False
                if getattr(self, "_suppress_implicit_gc_roots", False):
                    # A runtime library source registers no implicit roots,
                    # so the name's own slot is its only home: its binding
                    # (the caller's argument, or the local's owner) keeps the
                    # object alive for this call, and the one collector does
                    # not move it. Copying it as a borrowed source gives the
                    # operand root its own owner without releasing the name's.
                    return slot, True
                raise L1CodegenError("slot-call name has no authoritative registered root: " + expr.ident)
            # Rebinding/loop promotion can replace a parameter's slot while
            # its lexical borrowed-name marker remains. Ownership belongs to
            # this physical slot; its matching owned flag outranks that marker.
            borrowed = (
                expr.ident in self._borrowed_gc_rooted_local_names
                and self._owned_local_flag_for(expr.ident, slot) is None
            )
            return slot, borrowed
        if expr.ident == "__class__" and self.current_class is not None:
            # The class cell can still be empty; the Name lowering checks it.
            return None
        entry = self._module_globals.get(expr.ident)
        if entry is not None:
            slot, declared_ty = entry
            if getattr(self, "_cpy_module_flags", {}).get(expr.ident, False):
                raise CPythonValueRequired("slot-call CPython global requires an output-slot bridge: " + expr.ident)
            if isinstance(declared_ty, RawPointerType):
                raise L1CodegenError("raw pointer cannot be a slot-call operand: " + expr.ident)
            if self._module_global_needs_bound_check(expr.ident):
                if builtin_name_uses_module_lookup(self, expr.ident):
                    return None  # _emit_name falls back to the builtin
                self._emit_module_global_bound_check(expr.ident, expr)
            if self._module_global_needs_teardown(slot, declared_ty):
                return slot, False
            return None
        classes = getattr(getattr(self, "class_lowering", None), "classes", {})
        if expr.ident in classes:
            check_class_bound(self, expr)
            return classes[expr.ident].global_var, False
        return None

    def _publish_slot_call_owned(self, slot, value, *, label="owned result") -> None:
        """Transfer the one reference ``value`` carries into an empty root.

        The caller proves that ``value`` is owned. Its producer may already
        have checked for an exception, released its own operands or joined
        several edges: the one collector never moves an object, and the cycle
        collector keeps an object whose count exceeds the references it can
        see, so a reference held only by an SSA value stays valid until this
        store.
        """
        self._slot_call_root_record(slot)
        if not isinstance(value.type, ir.PointerType):
            raise L1CodegenError("slot-call publication requires an object: " + label)
        if value.type != _CSTR:
            value = self.builder.bitcast(value, _CSTR, name=self._fresh("call.slot.value"))
        self.builder.store(value, slot)
        # One collector: publication owes no store barrier and no lease.
        self._slot_call_note_published(slot)

    def _slot_call_builtin_power_expr(self, expr):
        """Recognize only an unshadowed two-argument builtin power call."""
        if (not isinstance(expr, Call) or not isinstance(expr.func, Name)
                or len(expr.args) != 2 or expr.kwargs
                or self._has_unpacked_operands(expr.args, expr.kwargs)):
            return None
        ident = expr.func.ident
        if (ident in self.env or ident in self._module_globals
                or ident in self.functions
                or ident in getattr(getattr(self, "class_lowering", None), "classes", {})
                or live_import_name_slot(self, ident) is not None):
            return None
        builtin = self._native_builtin_value_for_name(ident)
        if builtin != "builtins.pow":
            # Plain pow is not in the builtin *type* value-name table.
            # Accept its unbound spelling, never an imported/assigned alias.
            if (ident != "pow" or builtin is not None
                    or ident in self._native_builtin_value_aliases):
                return None
        # Reuse the exact numeric producer, with authoritative input roots and
        # immediate NEW-result publication. A negative exponent stays boxed.
        return BinOp(span=expr.span, ty=expr.ty, op="**",
                     lhs=expr.args[0], rhs=expr.args[1])

    def _emit_slot_call_operand(self, expr: Expr, label: str, borrow_stable=False, callee=False, later=None):
        """Capture an owner, or explicitly borrow an unchanged parameter input.

        An operation that only reads its operands gives ``later``, the operands
        that it evaluates after this one. It then reads a private local that
        none of them binds from the local's own slot (name_keeps_operand).

        Like _emit_expr, it makes ``expr`` the innermost expression being
        lowered, whose span a raise without one of its own records."""
        previous_span = self.module.source_span
        span = getattr(expr, "span", None)
        if span is not None:
            self.module.source_span = span
        cells = operand_cells(self)
        taken = cells.cursor if cells is not None else 0
        output = None
        try:
            if later is not None:
                kept = self._slot_call_name_operand(expr, later)
                if kept is not None:
                    return kept
                borrow_stable = True
            output = self._emit_slot_call_operand_lowered(expr, label, borrow_stable, callee)
            return output
        finally:
            if cells is not None:
                cells.give_back(taken, output)
            self.module.source_span = previous_span

    def _slot_call_name_operand(self, expr: Expr, later):
        """The slot of a local that keeps its object while ``later`` runs."""
        if not name_keeps_operand(self, expr, later):
            return None
        sources = frame_operand_sources(self, (expr,))
        # The binding of a parameter is the caller's: borrow_stable asks for it.
        # A result goes to an empty slot, and an operand root has an owner.
        if (sources is None or sources[0][1]
                or self._slot_call_root_is_registered(sources[0][0])
                or any(sink[1] is sources[0][0] for sink in self._slot_call_result_sinks)):
            return None
        self._slot_call_read_operands[id(sources[0][0])] = sources[0][0]
        return sources[0][0]

    def _emit_slot_call_read_operand(self, expr: Expr, label: str, later=()):
        """The slot of an operand of an operation that reads it there.

        A constant's own slot in the frame needs no root: the object is
        permanent. Any other is _emit_slot_call_operand's."""
        if not getattr(self, "_generator_ctx_stack", ()):
            constant = emit_nonmoving_literal_operand(self, expr)
            if constant is not None:
                # The place of one constant never has another word, so all its
                # uses in a function have that place.
                slot = shared_place(self, constant_key(self, expr), _CSTR, label + ".constant")
                self.builder.store(constant, slot)
                self._slot_call_read_operands[id(slot)] = slot
                return slot
        return self._emit_slot_call_operand(expr, label, later=later)

    def _emit_slot_call_operand_lowered(self, expr: Expr, label: str, borrow_stable=False, callee=False):
        # This opt-in is only for non-consuming input users. A parameter
        # whose binding never changes is already traced and borrowed from
        # its caller for this activation. Keep the address lease, but avoid
        # adding a second owner/frame merely to pass it to another helper.
        # Cells, generators, globals and promoted/rebound locals keep owning
        # operand roots. No escape or exact-type claim is inferred from Dyn.
        if borrow_stable:
            borrowed = stable_parameter_operand_source(self, expr)
            if borrowed is not None:
                return borrowed
        if getattr(self, "_generator_ctx_stack", ()):
            from pcc.frontends.python.codegen.generator_lowering import (
                emit_generator_operand_spills,
            )

            spilled = emit_generator_operand_spills(self, expr, label)
            if spilled is not None:
                return spilled
        if self._expr_returns_unsafe_raw_pointer(expr):
            raise L1CodegenError(
                "raw pointer cannot be a slot-call operand: " + type(expr).__name__
                + " in " + str(self.current_function.name)
                + " at " + expr.span.file + ":" + str(expr.span.line)
            )
        # Resume-body operand roots are enrolled in the owning heap frame by
        # _new_slot_call_root, including results created while evaluating a
        # suspending expression. They are restored before resume dispatch.
        if isinstance(expr, IfExpr):
            return self._emit_slot_call_conditional(expr, label)
        class_value = self._emit_class_namespace_name_root(expr, label)
        if class_value is not None:
            return class_value
        if (isinstance(expr, Name) and expr.ident == "__class__" and self.current_class is not None
                and expr.ident not in self.env):
            return self._emit_class_cell_root(expr, label)
        adapter_value = self._emit_lambda_adapter_name_root(expr, label)
        if adapter_value is not None:
            return adapter_value
        if isinstance(expr, BoolExpr):
            return self._emit_slot_call_short_circuit(expr, label)[0]
        default_global = self._slot_call_default_global_ref(expr)
        if default_global is not None:
            return self._emit_slot_call_module_value(
                default_global[0], default_global[1], expr.span, label,
            )
        published = self._slot_call_published_module_ref(expr)
        if published is not None:
            own_def = (
                isinstance(expr, Name)
                and published[0] == (self.ast_module.name or "__main__")
                and published[1] == expr.ident
            )
            return self._emit_slot_call_module_value(
                published[0], published[1], expr.span, label,
                expr if own_def else None,
            )
        payload_value = self._emit_slot_call_valueclass_name(expr, label)
        if payload_value is not None:
            return payload_value
        if isinstance(expr, (UnaryOp, BinOp)):
            if self._slot_call_literal_integer_kind(expr):
                return self._emit_slot_call_literal_integer(expr, label)
            if isinstance(expr, UnaryOp):
                runtime_unary = self._slot_call_unary_runtime(expr)
                if runtime_unary is not None:
                    return self._emit_slot_call_unary(expr, label, runtime_unary)
            if isinstance(expr, BinOp):
                runtime_binary = self._slot_call_binary_runtime(expr, object_boundary=True)
                if runtime_binary is not None:
                    return self._emit_slot_call_binary(expr, label, runtime_binary)
            machine_integer = isinstance(expr.ty, IntType) and expr.ty.name != "int"
            if (not machine_integer and (isinstance(expr.ty, IntType)
                    or isinstance(expr, UnaryOp) and expr.op in ("+", "-", "~"))):
                raise L1CodegenError(
                    "slot-call arithmetic requires a proven literal-derived integer tree; "
                    "annotations and callback results are not value-kind proof"
                )
            # An explicit machine lane retains its pre-existing lowering and
            # ownership boundary; it never enters the exact-int producer.
        constant = constant_tuple(self, expr)
        if (constant is None and isinstance(expr, TupleExpr) and 1 <= len(expr.elems) <= 8
                and not getattr(self, "_generator_ctx_stack", ())):
            # Fixed synchronous literals share the call-argument retaining
            # protocol. The helper keeps splats on the streaming list path;
            # empty/wide tuples and suspension keep their existing lowering.
            return self._emit_slot_call_args_tuple(expr.elems, label, display=True)
        if constant is None and isinstance(expr, (TupleExpr, ListExpr)):
            return self._emit_slot_call_sequence(expr.elems, label, isinstance(expr, TupleExpr))
        if isinstance(expr, DictExpr):
            return self._emit_slot_call_dict(expr.pairs, expr.span, label)
        if isinstance(expr, Slice):
            return self._emit_slot_call_slice(expr, label)
        if (isinstance(expr, Attr) and not self._compile_time_module_attr_marker(expr)
                and not self._attr_of_moduleless_builtin(expr)):
            # ``abc.ABC`` and the typing values have no module object to look
            # up on, nor has ``string.ascii_lowercase`` when only builtin
            # dispatch provides ``string``; the generic path below publishes
            # _emit_attr's value.
            return self._emit_slot_call_attribute(expr, label)
        if (isinstance(expr, Subscript)
                and not self._expr_looks_cpython(expr.obj)
                and not isinstance(expr.obj.ty, ValueArrayType)
                and not self._is_valueclass_payload_type(expr.obj.ty)
                and self._native_module_name_for_object_expr(expr) is None):
            return self._emit_slot_call_subscript(expr, label)
        if (isinstance(expr, Call) and isinstance(expr.func, Name)
                and self._native_builtin_value_for_name(expr.func.ident) == "builtins.int"
                and expr.func.ident not in self.functions
                and expr.func.ident not in getattr(getattr(self, "class_lowering", None), "classes", {})
                and len(expr.args) in (1, 2) and not expr.kwargs
                and not self._has_unpacked_operands(expr.args, expr.kwargs)
                and not (isinstance(expr.ty, IntType) and expr.ty.name != "int")):
            return self._emit_slot_call_int_constructor(expr, label)
        rounded = self._emit_slot_call_math_rounding(expr, label)
        if rounded is not None:
            return rounded
        power = self._slot_call_builtin_power_expr(expr)
        if power is not None:
            runtime_power = self._slot_call_binary_runtime(power, object_boundary=True)
            if runtime_power is not None:
                return self._emit_slot_call_binary(power, label, runtime_power)
        if isinstance(expr, Call) and expr.is_set_literal:
            return self._emit_slot_call_set(expr, label)
        if (isinstance(expr, Call) and isinstance(expr.func, Name)
                and expr.func.ident == "set" and len(expr.args) <= 1 and not expr.kwargs
                and not builtin_call_is_rebound(self, expr)
                and "set" not in self.env and "set" not in self._module_globals
                and "set" not in self.functions
                and "set" not in getattr(getattr(self, "class_lowering", None), "classes", {})
                and not self._has_unpacked_operands(expr.args, expr.kwargs)):
            return self._emit_slot_call_set(expr, label)
        slot = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block((slot,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            module_callee = (callee and isinstance(expr, Name)
                             and builtin_name_uses_module_lookup(self, expr.ident))
            if module_callee:
                check_local_bound(self, expr)
            source = (self._slot_call_name_source(expr)
                      if isinstance(expr, Name) and not module_callee else None)
            if source is not None:
                self._slot_call_copy_source(slot, source[0], source[1], expr.span)
            else:
                scalar = isinstance(expr, (BoolLit, FloatLit, IntLit, NoneLit))
                if isinstance(expr, Name):
                    entry = self.env.get(expr.ident)
                    if entry is not None:
                        scalar = not isinstance(entry[1], ir.PointerType)
                    else:
                        entry = self._module_globals.get(expr.ident)
                        if entry is not None:
                            scalar = not isinstance(entry[0].value_type, ir.PointerType)
                if not hasattr(self, "_slot_call_result_sinks"):
                    self._slot_call_result_sinks = []
                self._slot_call_result_sinks.append((expr, slot, False))
                try:
                    if module_callee:
                        value = self._emit_owned_module_name_lookup(
                            expr, _BUILTIN_EXC_TAG.get(expr.ident, -1),
                            builtin_fallback=True,
                        )
                    else:
                        value = self._emit_call_arg_object(expr)
                finally:
                    _candidate, _output, published = self._slot_call_result_sinks.pop()
                if published:
                    return slot
                owned = self._owned_release_needed(value, expr)
                if not owned:
                    # A namespace Name can be produced by the same registered
                    # static string pool as a StrLit. Prove that exact producer,
                    # then retain a separate owner before publishing it. Never
                    # infer this from a name's spelling or an arbitrary global:
                    # shadowed names took the authoritative slot-copy path.
                    for literal in (*self._str_obj_pool.values(),
                                    *self._bytes_obj_pool.values()):
                        if value is literal:
                            self.builder.call(
                                self.runtime["py_incref"], [self._as_gc_ptr(value)],
                            )
                            owned = True
                            break
                if not owned and not scalar and not self._value_is_never_gc_object(value):
                    raise L1CodegenError(
                        "slot-call operand has no authoritative source or owned result: "
                        + type(expr).__name__
                        + _slot_call_rejection_detail(
                            expr, isinstance(value.type, ir.PointerType),
                            value in self._cpy_values,
                        )
                    )
                self._publish_slot_call_owned(slot, value, label=type(expr).__name__)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return slot

    def _emit_slot_call_int_constructor(self, expr, label):
        """Convert to an integer object without passing through a scalar lane.

        Runtime conversion owns type dispatch and returns a new reference,
        including the identity case. An omitted base is NULL; an explicit
        None remains an ordinary argument and must raise in the runtime.
        """
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            arguments = []
            for index, argument in enumerate(expr.args):
                item = self._emit_slot_call_operand(
                    argument, label + ".int.argument", later=expr.args[index + 1:])
                arguments.append(item)
                roots.append(item)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            omitted_base = (ir.Constant(_CSTR, None),) if len(arguments) == 1 else ()
            self._slot_call_runtime_call(
                "py_obj_as_int_object_args", tuple(arguments), result_slot=output,
                suffix_args=omitted_base, span=expr.span,
            )
            self._release_slot_call_roots(tuple(roots[1:]))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_owned_text_conversion(self, expr, runtime_name):
        """Publish a unary text conversion through the shared NEW-result ABI."""
        return self._emit_owned_unary_runtime_call(expr, runtime_name)

    def _emit_owned_object_constructor(self, expr):
        """Allocate an instance of canonical object, publishing both NEW owners."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("object.result")
            roots.append(output)
        try:
            cls = self._new_slot_call_root("object.class")
            roots.append(cls)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                "py_builtin_type_for_tag", (), result_slot=cls,
                suffix_args=(ir.Constant(_I64, -1),), span=expr.span,
            )
            self._slot_call_runtime_call(
                "py_instance_new", (cls,), result_slot=output, span=expr.span,
            )
            self._release_slot_call_roots((cls,))
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh("object.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_owned_unary_runtime_call(self, expr, runtime_name, receiver_tags=()):
        """Keep one operand owned and publish the runtime's actual NEW result.

        ``receiver_tags`` makes a zero-argument method's runtime call depend
        on its receiver's exact type; any other receiver calls its own
        attribute."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(runtime_name + ".result")
            roots.append(output)
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            # A zero-argument method supplies its receiver as the unary ABI
            # operand. Keep the original Call for its output-slot sink.
            argument_expr = (
                expr.func.obj
                if isinstance(expr.func, Attr) and not expr.args
                else expr.args[0]
            )
            argument = self._emit_slot_call_operand(argument_expr, runtime_name + ".argument", later=())
            roots.append(argument)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            guard = None
            if receiver_tags:
                assert isinstance(expr.func, Attr) and not expr.args and not expr.kwargs
                guard = self._slot_call_receiver_guard(
                    argument, receiver_tags, runtime_name, expr.span,
                )
            self._slot_call_runtime_call(
                runtime_name, (argument,), result_slot=output, span=expr.span,
            )
            if guard is not None:
                self._slot_call_receiver_generic_arm(
                    expr, guard, argument, output, roots, target, runtime_name,
                )
                self._slot_call_note_published(output)
            self._release_slot_call_roots((argument,))
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh("unary.result.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_owned_operand_runtime_call(
        self, expr, runtime_name, arity, operand_exprs=None, suffix_args=(), *, slot_vector=False,
        argument_order=(),
    ):
        """Own ``arity`` operands left to right and publish the runtime's NEW result.

        The operands are ``expr``'s first ``arity`` arguments, or the given
        ``operand_exprs`` (a method's receiver). ``suffix_args`` are the
        constants after them. The argument order applies to the ABI after
        evaluating the operands. With slot_vector, pass the addresses of the
        live operand slots and their count instead of separate arguments.
        A protocol callback may return any operand; that result is the runtime's own new
        reference, independent of the operand owners.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(runtime_name + ".result")
            roots.append(output)
        try:
            operands = []
            sources = tuple(operand_exprs) if operand_exprs is not None else expr.args[:arity]
            for index, argument_expr in enumerate(sources):
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                if slot_vector:
                    operand = self._emit_slot_call_read_operand(
                        argument_expr, runtime_name + ".item", later=sources[index + 1:],
                    )
                else:
                    operand = self._emit_slot_call_operand(
                        argument_expr, runtime_name + _OPERAND_LABELS[index], later=sources[index + 1:],
                    )
                roots.append(operand)
                operands.append(operand)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if slot_vector:
                slots = self._source_slot_array(operands, runtime_name + ".sources")
                suffix_args = (slots, ir.Constant(_I64, len(operands))) + suffix_args
            self._slot_call_runtime_call(
                runtime_name, () if slot_vector else tuple(operands), result_slot=output,
                suffix_args=suffix_args, argument_order=argument_order, span=expr.span,
            )
            self._release_slot_call_roots(tuple(operands))
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh("binary.result.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_fstring_concat(self, expr):
        """Join f-string parts, each a str or a str subclass, into an exact str.

        Like CPython's BUILD_STRING it evaluates every part, left to right,
        and then builds the result once. The runtime takes up to
        ``_FSTRING_PARTS`` parts; more are joined in groups first.
        """
        parts = expr.args
        if len(parts) == 2:
            return self._emit_owned_operand_runtime_call(expr, "py_str_concat", 2)
        while len(parts) > _FSTRING_PARTS:
            groups = []
            start = 0
            while start < len(parts):
                group = parts[start:start + _FSTRING_PARTS]
                start += _FSTRING_PARTS
                groups.append(group[0] if len(group) == 1 else _replace(expr, args=group))
            parts = tuple(groups)
        absent = tuple(ir.Constant(_CSTR, None) for _ in range(_FSTRING_PARTS - len(parts)))
        return self._emit_owned_operand_runtime_call(
            expr, "py_str_concat_parts", len(parts), operand_exprs=parts, suffix_args=absent,
        )

    def _emit_owned_descriptor_constructor(self, expr, runtime_name, arity):
        """Retain accessors and publish the NEW descriptor before cleanup."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        saved_preference = self._prefer_native_callable_values
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(runtime_name + ".result")
            roots.append(output)
        operands = []
        try:
            self._prefer_native_callable_values = True
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            for argument_expr in expr.args:
                argument = self._emit_slot_call_operand(
                    argument_expr, runtime_name + ".accessor",
                )
                operands.append(argument)
                roots.append(argument)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            # A NULL optional property accessor means absent. Explicit None
            # remains an ordinary owned operand understood by the runtime.
            omitted = tuple(ir.Constant(_CSTR, None) for _ in range(arity - len(operands)))
            self._slot_call_runtime_call(
                runtime_name, tuple(operands), result_slot=output,
                suffix_args=omitted, span=expr.span,
            )
            self._release_slot_call_roots(tuple(operands))
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh("descriptor.current"))
        finally:
            self._prefer_native_callable_values = saved_preference
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_owned_format_call(self, expr):
        """Evaluate value then spec into owners and publish the runtime result."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("format.result")
            roots.append(output)
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            spec_expr = (expr.args[1] if len(expr.args) == 2
                         else StrLit(span=expr.span, ty=StrType(name="str"), value=""))
            operands = []
            for argument, label in ((expr.args[0], "format.value"), (spec_expr, "format.spec")):
                if self._expr_looks_cpython(argument):
                    # Preserve the selected foreign expression route. Its
                    # native projection is the bridge's NEW owner, never the
                    # raw CPython pointer or an annotation-based ownership
                    # guess. Keep earlier operands alive while this runs.
                    item = self._new_slot_call_root(label)
                    roots.append(item)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    if not hasattr(self, "_slot_call_result_sinks"):
                        self._slot_call_result_sinks = []
                    self._slot_call_result_sinks.append((argument, item, False))
                    try:
                        result = self._emit_call_arg_object(argument)
                    finally:
                        _argument, _slot, published = self._slot_call_result_sinks.pop()
                    if not published:
                        # The lookahead is advisory; a native producer may
                        # still win. Demand its existing ownership proof and
                        # immediate handoff rather than evaluating it again.
                        if (not self._owned_release_needed(result, argument)
                                and not self._value_is_never_gc_object(result)):
                            raise L1CodegenError("format operand has no authoritative owned result")
                        self._publish_slot_call_owned(item, result, label="format operand")
                else:
                    item = self._emit_slot_call_operand(argument, label)
                    roots.append(item)
                operands.append(item)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            value, spec = operands
            self._slot_call_runtime_call("py_builtin_format", (value, spec), result_slot=output, span=expr.span)
            self._release_slot_call_roots((value, spec))
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh("format.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_owned_hasattr_call(self, expr):
        """hasattr(object, name) over owned operands: an i1 result.

        The runtime validates the name type and clears only AttributeError;
        every other exception from a property or __getattr__ propagates.
        """
        return self._emit_owned_test_call(expr, "py_builtin_hasattr", 2)

    def _emit_match_call(self, expr, name):
        """A call the parser made for a match pattern (py_parse, _lower_pattern)."""
        runtime_name = "py_match_" + name[len("__pcc_match_"):-2]
        operands = 0
        constants = []
        for argument in expr.args:
            # The operands come first, then counts and a flag.
            if isinstance(argument, (IntLit, BoolLit)):
                constants.append(ir.Constant(_I64, int(argument.value)))
            else:
                operands += 1
        if name in ("__pcc_match_sequence__", "__pcc_match_mapping__", "__pcc_match_type__"):
            return self._emit_owned_test_call(expr, runtime_name, operands, tuple(constants))
        return self._emit_owned_operand_runtime_call(
            expr, runtime_name, operands, suffix_args=tuple(constants),
        )

    def _emit_owned_test_call(self, expr, runtime_name, arity, suffix_args=()):
        """A runtime test of ``expr``'s first ``arity`` arguments: an i1.

        The runtime answers 1 or 0, or raises.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = []
        try:
            for index in range(arity):
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                roots.append(self._emit_slot_call_operand(
                    expr.args[index], runtime_name + (".left", ".right")[index],
                    later=expr.args[index + 1:arity],
                ))
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            status = self._slot_call_runtime_call(
                runtime_name, tuple(roots), suffix_args=suffix_args, span=expr.span,
            )
            self._release_slot_call_roots(tuple(roots))
            return self.builder.icmp_signed(
                "==", status, ir.Constant(_I64, 1), name=self._fresh("test.result"),
            )
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_slot_call_conditional(self, expr, label):
        """Evaluate one selected branch into a shared authoritative owner.

        A pointer phi does not establish ownership and must never be rooted
        after another operand has run. Each branch instead uses the normal
        operand producer, transfers its owner into the pre-registered result,
        and retires its temporary before joining. Unselected branches have
        no runtime evaluations, registrations, or releases.
        """
        known = self._static_bool_condition(expr.cond)
        if known is not None:
            return self._emit_slot_call_operand(expr.then_e if known else expr.else_e, label)
        output = self._new_slot_call_root(label + ".conditional")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block((output,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            condition = self._emit_condition_value(expr.cond)
            yes = self.current_function.append_basic_block(self._fresh("call.slot.if.true"))
            no = self.current_function.append_basic_block(self._fresh("call.slot.if.false"))
            done = self.current_function.append_basic_block(self._fresh("call.slot.if.done"))
            self.builder.cbranch(condition, yes, no)
            for block, branch in ((yes, expr.then_e), (no, expr.else_e)):
                self.builder.position_at_end(block)
                self._try_err_block = self._slot_call_cleanup_block((output,), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                value = self._emit_slot_call_operand(branch, label + ".branch")
                self._try_err_block = self._slot_call_cleanup_block((output, value), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                moved = self._emit_root_slot_move(
                    output,
                    value,
                    label="call.slot.if.move",
                )
                self._slot_call_check_status(moved, "conditional result move", expr.span)
                self._release_slot_call_roots((value,))
                self.builder.branch(done)
            self.builder.position_at_end(done)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_slot_call_short_circuit(self, expr, label, need_truth=False):
        """Move the selected operand owner, preserving identity and order."""
        if expr.op == "chain":
            return self._emit_chain_slots(expr, need_truth)
        if expr.op not in ("and", "or"):
            raise L1CodegenError("unsupported slot-call boolean operation: " + expr.op)
        known = self._static_bool_condition(expr.left)
        if known is not None and ((expr.op == "and" and not known)
                                  or (expr.op == "or" and known)):
            # The left operand is the result. Preserve its actual owner and
            # do not lower a statically unreachable RHS, which may contain
            # an unsupported operation that Python would never evaluate.
            left = self._emit_slot_call_operand(expr.left, label + ".left")
            return left, ir.Constant(_I1, known) if need_truth else None
        output = self._new_slot_call_root(label + ".boolean")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if isinstance(expr.left, BoolExpr):
                # Reuse the branch truth which selected this inner value.
                # Re-testing it would invoke __bool__ twice in mixed chains.
                left, condition = self._emit_slot_call_short_circuit(
                    expr.left, label + ".left", True,
                )
            else:
                left = self._emit_slot_call_operand(expr.left, label + ".left")
                self._try_err_block = self._slot_call_cleanup_block((output, left), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                truth = self._slot_call_runtime_call("py_obj_truthy", (left,), span=expr.left.span)
                condition = self.builder.icmp_signed("!=", truth, ir.Constant(_I64, 0))
            self._try_err_block = self._slot_call_cleanup_block((output, left), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            short = self.current_function.append_basic_block(self._fresh("call.slot.bool.short"))
            rhs = self.current_function.append_basic_block(self._fresh("call.slot.bool.rhs"))
            done = self.current_function.append_basic_block(self._fresh("call.slot.bool.done"))
            if expr.op == "and":
                self.builder.cbranch(condition, rhs, short)
            else:
                self.builder.cbranch(condition, short, rhs)
            self.builder.position_at_end(short)
            moved = self._emit_root_slot_move(
                output,
                left,
                label="call.slot.bool.move",
            )
            self._slot_call_check_status(moved, "boolean left owner move", expr.span)
            self._release_slot_call_roots((left,))
            short_exit = self.builder.block
            self.builder.branch(done)
            self.builder.position_at_end(rhs)
            self._release_slot_call_roots((left,))
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            right_truth = None
            if isinstance(expr.right, BoolExpr) and need_truth:
                right, right_truth = self._emit_slot_call_short_circuit(
                    expr.right, label + ".right", True,
                )
            else:
                right = self._emit_slot_call_operand(expr.right, label + ".right")
            self._try_err_block = self._slot_call_cleanup_block((output, right), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if need_truth and right_truth is None:
                truth = self._slot_call_runtime_call("py_obj_truthy", (right,), span=expr.right.span)
                right_truth = self.builder.icmp_signed("!=", truth, ir.Constant(_I64, 0))
            moved = self._emit_root_slot_move(
                output,
                right,
                label="call.slot.bool.move",
            )
            self._slot_call_check_status(moved, "boolean right owner move", expr.span)
            self._release_slot_call_roots((right,))
            right_exit = self.builder.block
            self.builder.branch(done)
            self.builder.position_at_end(done)
            result_truth = None
            if need_truth:
                result_truth = self.builder.phi(_I1, name=self._fresh("call.slot.bool.truth"))
                result_truth.add_incoming(ir.Constant(_I1, expr.op == "or"), short_exit)
                result_truth.add_incoming(right_truth, right_exit)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output, result_truth

    def _slot_call_literal_integer_kind(self, expr):
        """Return 1 for a proven int tree, 2 for a bool literal, else 0.

        IntType describes an annotation or representation, not an exact
        runtime class. Only literal provenance admits the primitive kernels.
        Do not evaluate the tree on the compiler host: shifts and powers can
        describe arbitrarily large values. Bool-only bitwise trees and powers
        without a literal nonnegative exponent remain explicit boundaries.
        """
        if isinstance(expr.ty, IntType) and expr.ty.name != "int":
            return 0
        if isinstance(expr, BoolLit):
            return 2
        if isinstance(expr, IntLit):
            return 1
        if isinstance(expr, UnaryOp) and expr.op in ("+", "-", "~"):
            operand_kind = self._slot_call_literal_integer_kind(expr.operand)
            if expr.op == "~" and operand_kind == 2:
                # Python 3.15 warns for ~bool. This bounded producer has no
                # warning dispatch, so do not silently normalize that case.
                return 0
            return 1 if operand_kind else 0
        if not isinstance(expr, BinOp):
            return 0
        if expr.op not in ("+", "-", "*", "//", "%", "**", "&", "|", "^", "<<", ">>"):
            return 0
        left = self._slot_call_literal_integer_kind(expr.lhs)
        right = self._slot_call_literal_integer_kind(expr.rhs)
        if not left or not right:
            return 0
        if expr.op in ("&", "|", "^") and left == 2 and right == 2:
            # Python returns bool here; py_int_* returns int. Reject the
            # complete containing tree instead of trusting inferred IntType.
            return 0
        if expr.op == "**":
            if not isinstance(expr.rhs, (IntLit, BoolLit)) or expr.rhs.value < 0:
                # A negative exponent can produce a float even though the
                # frontend inferred IntType. Never feed it to an int kernel.
                return 0
        return 1

    def _emit_slot_call_literal_integer(self, expr, label):
        """Publish each exact integer owner before checks or operand release."""
        if not self._slot_call_literal_integer_kind(expr):
            raise L1CodegenError("slot-call integer producer requires literal provenance")
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if isinstance(expr, (IntLit, BoolLit)):
                if isinstance(expr, BoolLit):
                    # Some primitive kernels inspect integer layout or
                    # return the operand for an identity operation. Only
                    # arithmetic leaves are normalized; bare bool operands
                    # retain their ordinary singleton publication path.
                    value = self._emit_int_literal_object(1 if expr.value else 0)
                else:
                    value = self._emit_int_literal_object(expr.value)
                self._publish_slot_call_owned(output, value, label="integer literal")
            else:
                first_expr = expr.operand if isinstance(expr, UnaryOp) else expr.lhs
                first = literal_integer_runtime_operand(self, first_expr, label + ".left")
                roots.append(first)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                identity = (isinstance(expr, UnaryOp) and expr.op == "+"
                            and self._slot_call_literal_integer_kind(first_expr) == 1)
                if identity:
                    if self._value_is_never_gc_object(first):
                        self._publish_slot_call_owned(output, first, label="integer identity")
                    else:
                        self._slot_call_copy_source(output, first, span=expr.span)
                else:
                    arguments = [first]
                    if isinstance(expr, UnaryOp):
                        runtime_name = "py_int_neg"
                        if expr.op in ("+", "~"):
                            # +bool produces int; ~int uses a rooted -1,
                            # avoiding the legacy generic unary helper's
                            # result-across-decref interval.
                            second_expr = IntLit(span=expr.span, ty=IntType(name="int"),
                                                 value=0 if expr.op == "+" else -1)
                            runtime_name = "py_int_add" if expr.op == "+" else "py_int_xor"
                        else:
                            second_expr = None
                    else:
                        second_expr = expr.rhs
                        runtime_name = {
                            "+": "py_int_add", "-": "py_int_sub", "*": "py_int_mul",
                            "//": "py_int_floordiv", "%": "py_int_mod", "**": "py_int_pow",
                            "&": "py_int_and", "|": "py_int_or", "^": "py_int_xor",
                            "<<": "py_int_shl", ">>": "py_int_shr",
                        }[expr.op]
                    if second_expr is not None:
                        second = literal_integer_runtime_operand(self, second_expr, label + ".right")
                        roots.append(second)
                        arguments.append(second)
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                        self._cpy_operand_cleanup_block = self._try_err_block
                    if isinstance(expr, BinOp) and expr.op in ("<<", ">>"):
                        zero_expr = IntLit(span=expr.span, ty=IntType(name="int"), value=0)
                        zero = literal_integer_runtime_operand(self, zero_expr, label + ".zero")
                        roots.append(zero)
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                        self._cpy_operand_cleanup_block = self._try_err_block
                        sign = self._slot_call_runtime_call("py_int_cmp", (second, zero), span=expr.span)
                        sign = self.builder.sext(sign, _I64, name=self._fresh("call.slot.shift.sign"))
                        self._emit_negative_shift_count_check(sign)
                    self._slot_call_runtime_call(
                        runtime_name, tuple(arguments), result_slot=output, span=expr.span,
                    )
            # Runtime calls have already published and checked pending errors.
            # Inspect only a fresh root load here, never their earlier SSA.
            current = self.builder.load(output, name=self._fresh("call.slot.integer.result"))
            if isinstance(expr, BinOp) and expr.op in ("//", "%"):
                self._emit_zero_division_if_null(current, "division by zero")
            else:
                self._guard_cpy_value_not_null(current)
            self._release_slot_call_roots(tuple(roots[1:]))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _take_slot_call_root(self, slot, source_expr=None):
        """Finish every parking operation before returning the root's owner.

        Words and objects leave the root through the same transfer,
        pcc_gc_take_slot, which keeps the result's root provenance single for
        precise stack-map planning. The one collector moves and pins nothing,
        so the transfer reads no prior pin (item 2 (d)).
        """
        if source_expr is not None:
            sinks = self._slot_call_result_sinks
            for index in range(len(sinks) - 1, -1, -1):
                expression, consumer, _published = sinks[index]
                if expression is source_expr:
                    if consumer is None:
                        # The statement discards the result. Its existing
                        # owning root can retire it directly, including
                        # finalization/resurrection, without a raw-pointer
                        # handoff and a second ownership protocol.
                        self._release_slot_call_roots((slot,))
                        sinks[index] = (source_expr, None, True)
                        # This value is consumed only by the statement's
                        # discarded marker, never by a Python operation.
                        return ir.Constant(_CSTR, None)
                    break
        _slot, flag, lifo = self._slot_call_root_record(slot)
        self._note_operand_end(slot)
        if lifo:
            self._emit_gc_frame_leave_lifo_for_slot(slot)
        if flag is not None:
            self.builder.store(ir.Constant(_I1, 0), flag)
        value = self.builder.call(
            self.runtime["pcc_gc_take_slot"], [self._as_gc_ptr(slot)],
            name=self._fresh("call.slot.take"),
        )
        self._note_owned_object_value(value)
        return value

    def _slot_call_runtime_call(
        self, runtime_name, roots, *, result_slot=None, suffix_args=(), argument_order=(), span=None,
        exception_slot=None,
    ):
        """Call with authoritative input roots under the nonmoving collector.

        Owning roots, unchanged borrowed parameter roots and permanent values
        already keep the inputs alive. Results are published before checking
        exceptions. A single collector means no address lease exists, so do
        not construct placeholder zero tokens or per-operand cleanup edges.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        result = None
        no_safepoint = runtime_name in NO_SAFEPOINT_RUNTIME_FUNCTIONS
        try:
            self._try_err_block = target
            self._cpy_operand_cleanup_block = target
            if no_safepoint:
                # Root healing is still required. Once loaded, these raw
                # values cross only the verified bounded leaf call.
                values = [slot if self._value_is_never_gc_object(slot) else self.builder.call(
                    self.runtime["pcc_gc_load_borrowed_ptr"],
                    [ir.Constant(_CSTR, None), self._as_gc_ptr(slot)],
                    name=self._fresh("call.slot.leaf.argument"),
                ) for slot in roots]
            else:
                values = [slot if self._value_is_never_gc_object(slot) else
                          self.builder.load(slot, name=self._fresh("call.slot.argument"))
                          for slot in roots]
            arguments = values + list(suffix_args)
            if argument_order:
                arguments = [arguments[index] for index in argument_order]
            result = self.builder.call(
                self.runtime[runtime_name], arguments,
                name=self._fresh("call.slot.runtime") if result_slot is not None else "",
            )
            if result_slot is not None:
                self._publish_slot_call_owned(result_slot, result, label=runtime_name)
            if exception_slot is not None:
                # Iteration protocols inspect StopIteration themselves. Move
                # the exact TLS owner out before retiring operands can run a
                # finalizer and replace or clear that pending exception.
                swap_exception = self.module.globals.get("py_tls_exc_swap_slot")
                if swap_exception is None:
                    swap_exception = ir.Function(
                        self.module, ir.FunctionType(ir.VoidType(), [_CSTR]),
                        name="py_tls_exc_swap_slot",
                    )
                self.builder.call(swap_exception, [self._as_gc_ptr(exception_slot)])
                self._slot_call_note_published(exception_slot)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if exception_slot is None:
            # No generated instruction can run between result publication
            # (if any) and this check. Do not test TLS twice for scalar calls:
            # the retired address-lease protocol cannot raise another error.
            self._emit_post_call_err_check(span)
        return None if result_slot is not None else result

    def _emit_slot_call_star_tuple(self, source, label):
        """The argument tuple of a call whose positional part is ``*source``.

        An exact tuple is that tuple itself; anything else is iterated.
        """
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            item = self._emit_slot_call_operand(source, label + ".item", later=())
            self._try_err_block = self._slot_call_cleanup_block((output, item), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call("py_call_require_star_iterable", (item,), span=source.span)
            self._slot_call_runtime_call("py_tuple_loop_source", (item,), result_slot=output, span=source.span)
            self._release_slot_call_roots((item,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_slot_call_sequence(self, elems, label, tuple_result):
        """Build a list/tuple directly in roots, expanding each splat in place."""
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        try:
            if tuple_result:
                sequence = self._new_slot_call_root(label + ".list")
                roots.append(sequence)
            else:
                sequence = output
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            value = self.builder.call(
                self.runtime["py_list_new"], [ir.Constant(_I64, 0)],
                name=self._fresh("call.slot.list"),
            )
            self._publish_slot_call_owned(sequence, value, label="argument list")
            cells = operand_cells(self)
            taken = cells.cursor if cells is not None else 0
            for elem in elems:
                splat = (isinstance(elem, Call) and isinstance(elem.func, Name)
                         and elem.func.ident in ("*", "__starred__") and len(elem.args) == 1)
                source = elem.args[0] if splat else elem
                constant = None if splat else emit_nonmoving_literal_operand(self, source)
                if constant is not None:
                    self._slot_call_runtime_call(
                        "py_list_append", (sequence,), suffix_args=(constant,), span=source.span,
                    )
                    continue
                item = self._emit_slot_call_operand(source, label + ".item", later=())
                roots.append(item)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                if splat:
                    self._slot_call_runtime_call("py_call_require_star_iterable", (item,), span=source.span)
                self._slot_call_runtime_call(
                    # A display, or a call with more than ``*source``, asks
                    # the source for its length, as CPython's list does.
                    "py_list_extend" if splat else "py_list_append",
                    (sequence, item), span=source.span,
                )
                self._release_slot_call_roots((item,))
                if cells is not None:
                    cells.give_back(taken)
                roots.pop()
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            if tuple_result:
                self._slot_call_runtime_call("py_tuple_from_list", (sequence,), result_slot=output)
                self._release_slot_call_roots((sequence,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _can_vector_loaded_method_call(self, operands, receiver):
        return (len(operands) <= 8
                and not getattr(self, "_generator_ctx_stack", ())
                and not getattr(self, "_async_body_depth", 0)
                and not self._value_is_never_gc_object(receiver)
                and not any(self._expr_returns_unsafe_raw_pointer(arg) for arg in operands)
                and not any(isinstance(arg, Call) and isinstance(arg.func, Name)
                            and arg.func.ident in ("*", "__starred__") for arg in operands))

    def _loads_method_of_roots(self, operands, receiver) -> bool:
        """Whether a call loads its method with _emit_method_load_of_roots."""
        return (len(operands) > 0 and self.builder._direct_indexed_no_text
                and self._can_vector_loaded_method_call(operands, receiver))

    def _emit_method_load_of_roots(self, receiver, name_ptr, attr_name, method, output, span, label):
        """Load a method of ``receiver`` into the root ``method``, for a call
        with its result in the root ``output``.

        The address of the root of what comes before the arguments, or NULL.
        It is ``output`` for a classmethod: that root, empty until the call,
        owns the class while the arguments are evaluated. Who cleans up after
        the call already has it. pcc/proof/method_roots.py."""
        # The runtime writes it on every way, and it is read right after.
        first = shared_place(self, "method.first", _CSTR, label + ".first")
        self._publish_slot_call_owned(method, self.builder.call(
            self.runtime["py_load_method_roots"],
            [self._as_gc_ptr(receiver), name_ptr, self._as_gc_ptr(first), self._as_gc_ptr(output),
             ir.new_call_site(self.module)],
            name=self._fresh(label + ".loaded"),
        ), label=label)
        self._emit_post_call_err_check(span)
        self._emit_attribute_error_if_null(
            self.builder.load(method, name=self._fresh(label + ".checked.method")), attr_name, span,
        )
        return self.builder.load(first, name=self._fresh(label + ".first.root"))

    def _emit_vector_loaded_method_call(
        self, operands, roots, target, label, method, receiver, has_self, output, span,
        guarded_runtime="", first_root=None,
    ):
        """Call the loaded method with the slots of its operands, in order.

        An operand that a name keeps is read in the name's slot. ``receiver``
        comes before them if ``has_self``, or what _emit_method_load_of_roots
        gave, ``first_root``."""
        items = self._call_operand_sources(operands, roots, target, label + ".args", (output, receiver, method))
        if items is None:
            items = []
            for argument in operands:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                item = self._emit_slot_call_operand(argument, label + ".args.item")
                roots.append(item)
                items.append(item)
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        done = None
        if guarded_runtime:
            # Only a proven builtin skipped lookup. Both branches read the
            # captured operands and publish into the same empty result root.
            operation = "send" if guarded_runtime == "py_gen_send" else "find"
            direct = self.current_function.append_basic_block(self._fresh(operation + ".direct"))
            generic = self.current_function.append_basic_block(self._fresh(operation + ".method"))
            done = self.current_function.append_basic_block(self._fresh(operation + ".done"))
            empty = self.builder.icmp_unsigned("==", self.builder.load(method), ir.Constant(_CSTR, None))
            self.builder.cbranch(empty, direct, generic)
            self.builder.position_at_end(direct)
            if guarded_runtime == "py_gen_send":
                self._slot_call_runtime_call(
                    guarded_runtime, (receiver, items[0]), result_slot=output, span=span,
                )
            else:
                # All expressions have run. Convert start, then end, before
                # loading either payload. Each __index__ can mutate a
                # bytearray or raise and the argument roots stay live.
                bounds = [ir.Constant(_I64, 0), ir.Constant(_I64, 9223372036854775807)]
                for index, slot in enumerate(items[1:]):
                    bounds[index] = self._slot_call_runtime_call(
                        "py_slice_index_i64", (slot,), suffix_args=(bounds[index],), span=span,
                    )
                offset = self._slot_call_runtime_call(
                    guarded_runtime, (receiver, items[0]), suffix_args=tuple(bounds), span=span,
                )
                self._slot_call_runtime_call(
                    "py_int_from_i64", (), suffix_args=(offset,), result_slot=output, span=span,
                )
            self.builder.branch(done)
            self.builder.position_at_end(generic)
        # A call without operands has no source array.
        kind = "borrowed" if items else "owned"
        source_array = self._source_slot_array(items, label + "." + kind + ".sources")
        receiver_source = first_root
        if receiver_source is None:
            receiver_source = self.builder.select(
                self.builder.icmp_unsigned("!=", has_self, ir.Constant(_I64, 0)),
                self._as_gc_ptr(receiver), ir.Constant(_CSTR, None),
            )
        arguments = [self._as_gc_ptr(method), receiver_source, source_array,
                     ir.Constant(_I64, len(items)), self._as_gc_ptr(output)]
        entry = "py_obj_call_loaded_method_owned_roots"
        if items:
            entry = "py_obj_call_vector_borrowed_roots"
            arguments.append(ir.Constant(_I64, 1))
        status = self.builder.call(
            self.runtime[entry], arguments, name=self._fresh(label + ".invoke." + kind + ".roots"),
        )
        self._slot_call_note_published(output)
        self._slot_call_check_status(status, kind + " method call", span)
        self._emit_post_call_err_check(span)
        if done is not None:
            self.builder.branch(done)
            self.builder.position_at_end(done)

    def _emit_slot_generic_method_call(
        self, receiver, attr_name, attr_span, positional, keywords, output, roots, target, label, span,
    ):
        """``receiver.attr_name(...)`` in the generic arm of a native fast path.

        The receiver is not the container or string the fast path serves, so
        the call goes through the attribute protocol. Python resolves the
        attribute before evaluating any argument. A call whose arguments all
        stand in slots loads it with ``py_obj_load_method``: a plain class
        function comes back with the receiver as its ``self`` instead of a
        bound method allocated for one call; any other attribute comes back as
        the ordinary value and is called as it is. Keywords in another form
        keep the bound callable and its binder.
        ``roots`` are the caller's live roots; the result is published into
        ``output``. Returns the roots this call added, in creation order, for
        the caller to release."""
        method = self._new_slot_call_root(label + ".method")
        branch_roots = list(roots) + [method]
        self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        has_self = None
        # The lookup fails at the attribute, the call at the whole call, as
        # CPython locates LOAD_ATTR and CALL.
        load_span = attr_span if attr_span is not None else span
        keyword_sources = self._can_call_keyword_sources(positional, keywords)
        if (self._can_call_unpacked(positional, keywords) and self.builder._direct_indexed_no_text
                and not self._value_is_never_gc_object(receiver)):
            first = self._emit_method_load_of_roots(
                receiver, self._attr_name_ptr(attr_name), attr_name, method, output, load_span, label,
            )
            self._emit_slot_call_unpacked(
                positional, keywords, branch_roots, target, label, span, output, method, first, receiver,
            )
            return tuple(branch_roots[len(roots):])
        if ((keyword_sources or not keywords)
                and self._loads_method_of_roots(_call_operands(positional, keywords), receiver)):
            first = self._emit_method_load_of_roots(
                receiver, self._attr_name_ptr(attr_name), attr_name, method, output, load_span, label,
            )
            if keywords:
                self._emit_slot_call_keyword_sources(
                    positional, keywords, branch_roots, target, label, span, output, method, first, receiver=receiver,
                )
            else:
                self._emit_vector_loaded_method_call(
                    positional, branch_roots, target, label, method, receiver, None, output, span, first_root=first,
                )
            return tuple(branch_roots[len(roots):])
        if keywords and not keyword_sources:
            self._slot_call_runtime_call(
                "py_obj_getattr", (receiver,), result_slot=method,
                suffix_args=(self._attr_name_ptr(attr_name),), span=load_span,
            )
        else:
            # py_obj_load_method stores the receiver here when it loaded a
            # plain class function; only whether it did is kept.
            loaded_self = self._alloca_in_entry(
                _CSTR, self._fresh(label + ".self"), init_null=True,
            )
            self._slot_call_runtime_call(
                "py_obj_load_method", (receiver,), result_slot=method,
                suffix_args=(self._attr_name_ptr(attr_name), loaded_self), span=load_span,
            )
            has_self = self.builder.zext(
                self.builder.icmp_unsigned(
                    "!=",
                    self.builder.load(loaded_self, name=self._fresh(label + ".self.value")),
                    ir.Constant(_CSTR, None),
                    name=self._fresh(label + ".self.bound"),
                ),
                _I64,
                name=self._fresh(label + ".self.flag"),
            )
        current = self.builder.load(method, name=self._fresh(label + ".callable"))
        self._emit_attribute_error_if_null(current, attr_name, attr_span)
        if keyword_sources:
            loaded = self.builder.icmp_unsigned(
                "!=", has_self, ir.Constant(_I64, 0), name=self._fresh(label + ".self.loaded"),
            )
            bound_self = self.builder.select(
                loaded, self._as_gc_ptr(receiver), ir.Constant(_CSTR, None),
                name=self._fresh(label + ".self.slot"),
            )
            self._emit_slot_call_keyword_sources(
                positional, keywords, branch_roots, target, label, span, output, method, bound_self,
            )
            return tuple(branch_roots[len(roots):])
        if has_self is not None and self._can_vector_loaded_method_call(positional, receiver):
            self._emit_vector_loaded_method_call(
                positional, branch_roots, target, label, method, receiver, has_self, output, span,
            )
            return tuple(branch_roots[len(roots):])
        args = self._emit_slot_call_args_tuple(positional, label + ".args")
        branch_roots.append(args)
        self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        if has_self is not None:
            self._slot_call_runtime_call(
                "py_obj_call_loaded_method", (method, receiver, args),
                result_slot=output, suffix_args=(has_self,), span=span,
            )
            return tuple(branch_roots[len(roots):])
        kwargs = self._emit_slot_call_kwargs_object(keywords, None, span, label + ".kwargs", method)
        branch_roots.append(kwargs)
        self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        status = self.builder.call(
            self.runtime["py_obj_call_slots"],
            [self._as_gc_ptr(method), self._as_gc_ptr(args),
             self._as_gc_ptr(kwargs), self._as_gc_ptr(output)],
            name=self._fresh(label + ".invoke"),
        )
        self._slot_call_note_published(output)
        self._slot_call_check_status(status, attr_name + " method call", span)
        self._emit_post_call_err_check(span)
        return tuple(branch_roots[len(roots):])

    def _slot_call_receiver_guard(self, receiver, type_tags, label, span):
        """Branch on the run-time type of a receiver root.

        A native string or bytes route is chosen by the method name, which
        is no evidence of the receiver's type: user classes define
        ``encode``, ``join``, ``upper``. The native arm runs only for an
        exact ``type_tags`` receiver. Returns ``(generic_block, done_block)``
        with the builder in the native arm;
        ``_slot_call_receiver_generic_arm`` closes both arms."""
        tag = self._slot_call_runtime_call("py_obj_type_tag", (receiver,), span=span)
        matches = None
        for type_tag in type_tags:
            is_tag = self.builder.icmp_signed(
                "==", tag, ir.Constant(_I64, type_tag),
                name=self._fresh(label + ".receiver.is" + str(type_tag)),
            )
            matches = is_tag if matches is None else self.builder.or_(
                matches, is_tag, name=self._fresh(label + ".receiver.any"),
            )
        native_block = self.current_function.append_basic_block(self._fresh(label + ".native"))
        generic_block = self._append_unlikely_block(label + ".generic")
        done_block = self.current_function.append_basic_block(self._fresh(label + ".done"))
        self.builder.cbranch(matches, native_block, generic_block)
        self.builder.position_at_end(native_block)
        return generic_block, done_block

    def _slot_call_receiver_generic_arm(self, expr, guard, receiver, output, roots, target, label):
        """Close the native arm; any other receiver calls its own attribute.

        ``roots`` are the live roots both arms share (the output, when owned
        here, and the receiver). The native arm has released its argument
        roots. The generic arm evaluates the arguments itself, after the
        attribute lookup, and publishes into the same ``output``."""
        generic_block, done_block = guard
        self.builder.branch(done_block)
        self.builder.position_at_end(generic_block)
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        positional, keywords = self._slot_call_split_operands(expr)
        self._release_slot_call_roots(self._emit_slot_generic_method_call(
            receiver, expr.func.name, expr.func.span, positional, keywords, output,
            roots, target, label, expr.span,
        ))
        self.builder.branch(done_block)
        self.builder.position_at_end(done_block)
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block

    def _emit_slot_call_args_tuple(self, args, label="call.args", display=False):
        # Small fixed-arity calls need no mutable list and list-to-tuple copy.
        # Keep the streaming path for splats and wide calls: one cleanup
        # scope must cover every completed argument, so prefix cleanup code
        # would otherwise grow quadratically with unbounded argument counts.
        if len(args) > 8:
            return self._emit_slot_call_sequence(args, label, True)
        for argument in args:
            if (isinstance(argument, Call) and isinstance(argument.func, Name)
                    and argument.func.ident in ("*", "__starred__")
                    and len(argument.args) == 1):
                # The display ``(*source,)`` is a new tuple, a call's is not seen.
                if len(args) == 1 and not display:
                    return self._emit_slot_call_star_tuple(argument.args[0], label)
                return self._emit_slot_call_sequence(args, label, True)
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        items = []
        try:
            for argument in args:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                item = self._emit_slot_call_operand(argument, label + ".item")
                roots.append(item)
                items.append(item)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            # Finish user evaluation before making a partially filled tuple.
            # Every captured owner remains in its registered slot across
            # allocation, collection and generated suspension/continuation.
            if items and not getattr(self, "_generator_ctx_stack", ()):
                sources = call_words_array(self, len(items), label + ".sources")
                for index, item in enumerate(items):
                    address = self.builder.gep(
                        sources, [ir.Constant(_I32, 0), ir.Constant(_I32, index)],
                        name=self._fresh(label + ".source"),
                    )
                    self.builder.store(self._as_gc_ptr(item), address)
                status = self.builder.call(
                    self.runtime["py_tuple_from_owned_roots"],
                    [self._as_gc_ptr(sources), ir.Constant(_I64, len(items)), self._as_gc_ptr(output)],
                    name=self._fresh("call.slot.tuple.transfer"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "tuple construction", args[0].span)
                self._emit_post_call_err_check(args[0].span)
                # Success empties every source; retire its map/flag without
                # executing another retaining store against an empty slot.
                for item in reversed(items):
                    _slot, flag, lifo = self._slot_call_root_record(item)
                    self._note_operand_end(item)
                    if flag is not None:
                        self.builder.store(ir.Constant(_I1, 0), flag)
                    if lifo:
                        self._emit_gc_frame_leave_lifo_for_slot(item)
                return output
            value = self.builder.call(
                self.runtime["py_tuple_new"], [ir.Constant(_I64, len(items))],
                name=self._fresh("call.slot.fixed.tuple"),
            )
            self._publish_slot_call_owned(output, value, label="argument tuple")
            index = 0
            for item in items:
                self._slot_call_runtime_call(
                    "py_tuple_set_item", (output, item),
                    suffix_args=(ir.Constant(_I64, index),), argument_order=(0, 2, 1),
                    span=args[index].span,
                )
                index += 1
            self._release_slot_call_roots(tuple(items))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _slot_call_deferred_star(self, args):
        """A sole * operand is converted only after the keyword merge."""
        if len(args) != 1:
            return None
        argument = args[0]
        if (isinstance(argument, Call) and isinstance(argument.func, Name)
                and argument.func.ident in ("*", "__starred__")
                and len(argument.args) == 1 and not argument.kwargs):
            return argument.args[0]
        return None

    def _finish_slot_call_deferred_star(self, args_root, span, label):
        """Replace the sole iterable owner with its argument tuple in place.

        Keeping the original physical slot lets module LIFO frames remain
        balanced while keyword roots are above it. Clear the iterable owner
        before invocation, so its finalizer runs at Python's conversion point.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        output = self._new_slot_call_root(label + ".tuple")
        self._try_err_block = self._slot_call_cleanup_block((output,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            self._slot_call_runtime_call("py_call_require_star_iterable", (args_root,), span=span)
            self._slot_call_runtime_call("py_tuple_loop_source", (args_root,), result_slot=output, span=span)
            self.builder.call(self.runtime["pcc_gc_store_root"],
                              [self._as_gc_ptr(args_root), ir.Constant(_CSTR, None)])
            moved = self._emit_root_slot_move(
                args_root,
                output,
            )
            self._slot_call_check_status(moved, "deferred positional tuple move", span)
            self._release_slot_call_roots((output,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_slot_call_set(self, expr, label):
        """Root the set constructor/literal before element callbacks run."""
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if expr.args and not expr.is_set_literal:
                source = self._emit_slot_call_operand(expr.args[0], label + ".iterable", later=())
                roots.append(source)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_runtime_call(
                    "py_set_from_iterable", (source,), result_slot=output, span=expr.span,
                )
                self._release_slot_call_roots((source,))
            else:
                value = self.builder.call(self.runtime["py_set_new"], [], name=self._fresh("call.slot.set"))
                self._publish_slot_call_owned(output, value, label="set literal")
                # Only syntax-marked set displays insert as they evaluate
                # elements. Explicit set(list/tuple) must first finish the
                # whole sequence, even if the first member's hash will raise.
                elems = expr.args[0].elems if expr.args else ()
                for elem in elems:
                    splat = (isinstance(elem, Call) and isinstance(elem.func, Name)
                             and elem.func.ident in ("*", "__starred__") and len(elem.args) == 1)
                    source_expr = elem.args[0] if splat else elem
                    item = self._emit_slot_call_operand(source_expr, label + ".item", later=())
                    roots.append(item)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    self._slot_call_runtime_call(
                        "py_set_update" if splat else "py_set_add", (output, item), span=expr.span,
                    )
                    self._release_slot_call_roots((item,))
                    roots.pop()
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _slot_call_split_operands(self, expr):
        # Hoisting carries closure operands as synthetic direct-ABI keywords.
        # A callable already owns those captures; only its source operands
        # belong to the public signature binder. Do not filter by spelling:
        # an explicit keyword matching a capture must still bind or raise.
        capture_indices = {
            index for kind, index in expr.operand_order if kind == "capture"
        }
        source_keywords = tuple(
            pair for index, pair in enumerate(expr.kwargs)
            if index not in capture_indices
        )
        source_order = tuple(
            entry for entry in expr.operand_order if entry[0] != "capture"
        )
        unpack = self._split_starstar_kwargs_unpack(expr.args)
        if unpack is None:
            return expr.args, source_keywords
        arguments, _merged = unpack
        keywords = []
        if source_order:
            for kind, index in source_order:
                if kind == "kw":
                    keywords.append(expr.kwargs[index])
                elif kind == "arg":
                    argument = expr.args[index]
                    if (isinstance(argument, Call) and isinstance(argument.func, Name)
                            and argument.func.ident == "**"):
                        keywords.append(("**", argument.args[0]))
        else:
            if source_keywords:
                raise L1CodegenError("slot-call unpack is missing keyword operand-order metadata")
            for argument in expr.args:
                if (isinstance(argument, Call) and isinstance(argument.func, Name)
                        and argument.func.ident == "**"):
                    keywords.append(("**", argument.args[0]))
        return arguments, tuple(keywords)

    def _call_operand_sources(self, operands, roots, target, label, excluded, *, require_local=True):
        """The slots that a call reads its operands from, in their order.

        A private name and a constant are read where they are. Any other
        operand gets a root, appended to ``roots``. The normal caller takes
        temporary roots when no local is borrowed. A selected allocator
        can also borrow the temporaries from this frame. ``excluded`` lists
        slots the call uses otherwise.
        """
        if (not 1 <= len(operands) <= 8
                or self._has_unpacked_operands(operands, ())
                or any(self._expr_returns_unsafe_raw_pointer(operand) for operand in operands)):
            return None
        if require_local and not any(
            name_keeps_operand(self, operand, operands[index + 1:])
            and not any(slot is self.env[operand.ident][0] for slot in excluded)
            for index, operand in enumerate(operands)
        ):
            return None
        sources = []
        for index, operand in enumerate(operands):
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            later = operands[index + 1:]
            if isinstance(operand, Name) and operand.ident in self.env:
                if any(slot is self.env[operand.ident][0] for slot in excluded):
                    later = None
            source = self._emit_slot_call_read_operand(operand, label + ".item", later)
            roots.append(source)
            sources.append(source)
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        return tuple(sources)

    def _source_slot_array(self, sources, name):
        """The addresses of ``sources`` side by side, or NULL for none."""
        if not sources:
            return ir.Constant(_CSTR, None)
        array = call_words_array(self, len(sources), name)
        for index, source in enumerate(sources):
            address = self.builder.gep(array, [ir.Constant(_I32, 0), ir.Constant(_I32, index)])
            self.builder.store(self._as_gc_ptr(source), address)
        return self._as_gc_ptr(array)

    def _can_call_keyword_sources(self, positional, keywords):
        """Whether the call can pass the slots of its values and its keywords' names."""
        operands = _call_operands(positional, keywords)
        return (len(keywords) > 0 and len(operands) <= 8
                and not getattr(self, "_generator_ctx_stack", ())
                and not getattr(self, "_async_body_depth", 0)
                and not getattr(self, "_runtime_port_module", False)
                and not getattr(self, "_freestanding_module", False)
                and not self._has_unpacked_operands(positional, keywords)
                and all(name != "**" for name, _ in keywords)
                and not any(self._expr_returns_unsafe_raw_pointer(arg) for arg in operands))

    def _checked_keyword_sources(self, positional, keywords, *, allow_explicit=False):
        """A private **{literal: value} or a dynamic super call with named operands.

        Reject before emission. Repeated keys (including within one display),
        non-string keys and other mappings keep Python's normal evaluation,
        hashing, merge and error protocol. Never inspect an existing dict.
        """
        merged = len(keywords) == 1 and keywords[0][0] == "**"
        if merged:
            mapping = keywords[0][1]
            if not isinstance(mapping, DictExpr) or not 1 <= len(mapping.pairs) <= 8:
                return None
            pairs = []
            names = set()
            for key, value in mapping.pairs:
                if (not isinstance(key, StrLit) or key.value in names
                        or key.value == "**" or not key.value.isidentifier()):
                    return None
                names.add(key.value)
                pairs.append((key.value, value))
            keywords = tuple(pairs)
        elif not allow_explicit:
            return None
        if (not self._can_call_keyword_sources(positional, keywords)
                or any(self._expr_looks_cpython(arg) for arg in positional)
                or any(self._expr_looks_cpython(value) for _, value in keywords)):
            return None
        from pcc.ir.eqsat.calls import keyword_plan

        plan = keyword_plan(len(positional), len(keywords), merged=merged)
        if plan is None:
            return None
        return positional, keywords, plan

    def _emit_slot_call_keyword_sources(self, positional, keywords, roots, target, label, span, output,
                                        callable_root, bound_self=None, plan=None, receiver=None):
        """Call with keywords without a tuple and a mapping of its arguments.

        The runtime binds the slots of the values, which stay the caller's,
        to the formals that the names say. It makes the tuple and the mapping
        for a callable that has no vector form. ``bound_self`` is the root of
        what comes before the arguments, or what _emit_method_load_of_roots
        gave for the method of ``receiver``.
        """
        operands = _call_operands(positional, keywords)
        sources = self._call_operand_sources(
            operands, roots, target, label, (output, callable_root, bound_self, receiver),
        )
        if sources is None:
            sources = []
            for operand in operands:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                item = self._emit_slot_call_operand(operand, label + ".item")
                roots.append(item)
                sources.append(item)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
        words = [self._as_gc_ptr(source) for source in sources]
        for name, _ in keywords:
            words.append(self._emit_str_literal(name).bitcast(_CSTR))
        counts = len(positional) + 256 * len(keywords)
        if plan is not None:
            words = [words[i] for i in plan.order]
            counts = plan.counts
        array = call_words_array(self, len(words), label + ".keyword.sources")
        for index, word in enumerate(words):
            address = self.builder.gep(array, [ir.Constant(_I32, 0), ir.Constant(_I32, index)])
            self.builder.store(word, address)
        status = self.builder.call(
            self.runtime["py_obj_call_keywords_borrowed_roots"],
            [self._as_gc_ptr(callable_root),
             self._as_gc_ptr(bound_self) if bound_self is not None else ir.Constant(_CSTR, None),
             self._as_gc_ptr(array), ir.Constant(_I64, counts), self._as_gc_ptr(output)],
            name=self._fresh(label + ".invoke.keywords"),
        )
        self._slot_call_note_published(output)
        self._slot_call_check_status(status, "keyword call", span)
        self._emit_post_call_err_check(span)

    def _can_call_unpacked(self, positional, keywords):
        """Whether the runtime can unpack the operands of a call from their slots."""
        if (not self._has_unpacked_operands(positional, keywords)
                or len(positional) + len(keywords) > _UNPACKED_OPERANDS
                or getattr(self, "_generator_ctx_stack", ())
                or getattr(self, "_async_body_depth", 0)
                or getattr(self, "_runtime_port_module", False)
                or getattr(self, "_freestanding_module", False)):
            return False
        return not any(self._expr_returns_unsafe_raw_pointer(self._slot_call_deferred_star((operand,)) or operand)
                       for operand in _call_operands(positional, keywords))

    def _emit_hold_star(self, slot, span, label):
        """Make the operand of ``*x`` in ``slot`` the tuple of its items."""
        status = self.builder.call(
            self.runtime["py_call_hold_star"], [self._as_gc_ptr(slot)], name=self._fresh(label + ".star"),
        )
        self._slot_call_check_status(status, "argument unpacking", span)
        self._emit_post_call_err_check(span)

    def _emit_slot_call_unpacked(self, positional, keywords, roots, target, label, span, output,
                                 callable_root, bound_self=None, receiver=None):
        """Call with ``*`` and ``**`` operands, which the runtime unpacks from
        the slots that hold them (py_obj_call_unpacked_roots).

        Python iterates ``*x`` before it evaluates the next operand, but the
        only positional operand after the keywords, and merges ``**m`` before
        the next one. So an operand stays as it is only when those that follow
        it are quiet. Otherwise it is made a tuple, or the keywords a dict,
        where it stands. ``bound_self`` and ``receiver`` are those of
        _emit_slot_call_keyword_sources.
        """
        excluded = (output, callable_root, bound_self, receiver)
        operands = []
        for operand in positional:
            operands.append(self._slot_call_deferred_star((operand,)) or operand)
        merges = False
        for index, (name, _) in enumerate(keywords):
            if name == "**" and not all(_operand_is_quiet(self, value) for _, value in keywords[index + 1:]):
                merges = True
        for _, value in keywords:
            operands.append(value)
        words = []
        names = []
        stars = 0
        for index, operand in enumerate(operands):
            named = index >= len(positional)
            if named and merges:
                break
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            later = tuple(operands[index + 1:])
            star = not named and operand is not positional[index]
            hold = (star and len(positional) > 1 and not isinstance(operand, (StrLit, BytesLit))
                    and not all(_operand_is_quiet(self, value) for value in later))
            if (hold or isinstance(operand, Name) and operand.ident in self.env
                    and any(slot is self.env[operand.ident][0] for slot in excluded)):
                later = None
            source = self._emit_slot_call_read_operand(operand, label + ".item", later)
            roots.append(source)
            if hold:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._emit_hold_star(source, operand.span, label)
            if star:
                stars |= 1 << index
            words.append(self._as_gc_ptr(source))
            if named:
                name = keywords[index - len(positional)][0]
                names.append(ir.Constant(_CSTR, None) if name == "**"
                             else self._emit_str_literal(name).bitcast(_CSTR))
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        if merges:
            source = self._emit_slot_call_kwargs_object(keywords, None, span, label + ".kwargs", callable_root)
            roots.append(source)
            words.append(self._as_gc_ptr(source))
            names.append(ir.Constant(_CSTR, None))
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
        words.extend(names)
        array = call_words_array(self, len(words), label + ".unpacked.sources")
        for index, word in enumerate(words):
            address = self.builder.gep(array, [ir.Constant(_I32, 0), ir.Constant(_I32, index)])
            self.builder.store(word, address)
        status = self.builder.call(
            self.runtime["py_obj_call_unpacked_roots"],
            [self._as_gc_ptr(callable_root),
             self._as_gc_ptr(bound_self) if bound_self is not None else ir.Constant(_CSTR, None),
             self._as_gc_ptr(array), ir.Constant(_I64, len(positional) + 256 * len(names) + 65536 * stars),
             self._as_gc_ptr(output)],
            name=self._fresh(label + ".invoke.unpacked"),
        )
        self._slot_call_note_published(output)
        self._slot_call_check_status(status, "unpacked call", span)
        self._emit_post_call_err_check(span)

    def _emit_checked_allocator_call(self, expr, positional, keywords, roots, target, label,
                                     callable_root, output, excluded=()):
        """Pass checked positional occurrences to the class or selected allocator.

        The callable is already rooted. A decline emits no operand code. The
        runtime still resolves the actual class and owns any binder fallback.
        """
        if (keywords or self._has_unpacked_operands(expr.args, expr.kwargs)
                or getattr(self, "_generator_ctx_stack", ())):
            return False
        from pcc.ir.eqsat.calls import positional_order

        order = positional_order(len(positional))
        if order is None:
            return False
        sources = self._call_operand_sources(
            positional, roots, target, label, (output, callable_root, *excluded), require_local=False,
        )
        if sources is None:
            return False
        self._emit_borrowed_vector_call(
            callable_root, None, tuple(sources[i] for i in order), output, expr.span, label,
        )
        return True

    def _emit_borrowed_vector_call(self, callable_root, bound_self, operands, output, span, label):
        """Invoke an already loaded callable without consuming any operand slot."""
        sources = self._source_slot_array(operands, label + ".borrowed.sources")
        receiver = self._as_gc_ptr(bound_self) if bound_self is not None else ir.Constant(_CSTR, None)
        status = self.builder.call(
            self.runtime["py_obj_call_vector_borrowed_roots"],
            [self._as_gc_ptr(callable_root), receiver, sources,
             ir.Constant(_I64, len(operands)), self._as_gc_ptr(output), ir.Constant(_I64, 0)],
            name=self._fresh(label + ".invoke.borrowed.roots"),
        )
        self._slot_call_note_published(output)
        self._slot_call_check_status(status, "borrowed object call", span)
        self._emit_post_call_err_check(span)

    def _emit_slot_call_object(self, expr, label="object.call", module_name=None, attr_name=None,
                               receiver_slot=None, result_slot=None, *, loaded_positional_method=False,
                               callee=None):
        """Native callable dispatch with authoritative inputs and output.

        ``callee`` is evaluated in place of the function of ``expr``.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = result_slot if result_slot is not None else self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(label + ".result")
            roots.append(output)
        lexical_context = None
        previous_lexical = False
        lexical_state = 0
        try:
            from pcc.frontends.python.codegen.generator_lowering import (
                _spill_function,
                generator_expr_suspends,
            )
            function = _spill_function(self)
            if function is not None:
                fd, owner = function
                if not generator_expr_suspends(self, expr, fd, owner):
                    # Every root created below is retired before this call
                    # returns. Proven synchronous operands need lexical roots,
                    # not cells copied to/from every continuation checkpoint.
                    lexical_context = self._generator_ctx_stack[-1]
                    previous_lexical = lexical_context.get("lexical_slot_operands", False)
                    lexical_state = lexical_context["next_state"]
                    lexical_context["lexical_slot_operands"] = True
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            bound_self = None
            receiver = None
            if loaded_positional_method:
                if (receiver_slot is not None or module_name is not None
                        or not isinstance(expr.func, Attr)
                        or self._has_unpacked_operands(expr.args, expr.kwargs)
                        and not self._calls_method_of_roots(expr)):
                    raise L1CodegenError("invalid loaded method request")
                callable_root = self._emit_slot_attribute_projection(expr.func, label + ".callable")
                if callable_root is not None:
                    roots.append(callable_root)
                elif self._calls_method_of_roots(expr):
                    receiver, callable_root, bound_self = self._emit_slot_call_method_of_roots(
                        expr, output, roots, target, label,
                    )
                else:
                    callable_root, bound_self = self._emit_slot_call_method_target(expr.func, label + ".callable")
                    roots.append(callable_root)
                    roots.append(bound_self)
            elif receiver_slot is not None:
                callable_root = self._new_slot_call_root(label + ".callable")
                roots.append(callable_root)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_runtime_call(
                    "py_obj_getattr", (receiver_slot,), result_slot=callable_root,
                    suffix_args=(self._attr_name_ptr(expr.func.name),), span=expr.span,
                )
                self._emit_attribute_error_if_null(
                    self.builder.load(callable_root), expr.func.name, expr.func.span,
                )
            elif module_name is None:
                if (callee is None and isinstance(expr.func, Name)
                        and builtin_name_uses_module_lookup(self, expr.func.ident)):
                    callable_root = self._emit_slot_call_operand(
                        expr.func, label + ".callable", callee=True,
                    )
                else:
                    callable_root = self._emit_slot_call_operand(callee or expr.func, label + ".callable")
            else:
                callable_root = self._emit_slot_call_module_value(
                    module_name, attr_name, expr.span, label + ".callable",
                )
            if receiver_slot is None and not loaded_positional_method:
                roots.append(callable_root)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            positional, keywords = self._slot_call_split_operands(expr)
            keyword_sources = self._can_call_keyword_sources(positional, keywords)
            plan = None
            if not keyword_sources and keywords:
                checked = self._checked_keyword_sources(positional, keywords)
                if checked is not None:
                    positional, keywords, plan = checked
                    keyword_sources = True
            borrowed_sources = None
            if (not keywords and 1 <= len(positional) <= 8
                    and not self._has_unpacked_operands(expr.args, expr.kwargs)):
                borrowed_sources = self._call_operand_sources(
                    positional, roots, target, label, (output, callable_root, bound_self, receiver),
                    require_local=receiver is None,
                )
            if keyword_sources:
                self._emit_slot_call_keyword_sources(
                    positional, keywords, roots, target, label, expr.span, output,
                    callable_root, bound_self, plan, receiver,
                )
            elif borrowed_sources is not None:
                self._emit_borrowed_vector_call(
                    callable_root, bound_self, borrowed_sources, output, expr.span, label,
                )
            elif (bound_self is None and not keywords
                    and len(positional) <= 8
                    and not getattr(self, "_generator_ctx_stack", ())
                    and not self._has_unpacked_operands(expr.args, expr.kwargs)
                    and not any(self._expr_returns_unsafe_raw_pointer(arg) for arg in positional)):
                items = []
                for arg in positional:
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    item = self._emit_slot_call_operand(arg, label + ".item")
                    roots.append(item)
                    items.append(item)
                source_array = self._source_slot_array(items, label + ".sources")
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                status = self.builder.call(
                    self.runtime["py_obj_call_value_roots"],
                    [self._as_gc_ptr(callable_root), source_array,
                     ir.Constant(_I64, len(items)), self._as_gc_ptr(output)],
                    name=self._fresh(label + ".invoke.roots"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "object call", expr.span)
                self._emit_post_call_err_check(expr.span)
            elif self._can_call_unpacked(positional, keywords):
                self._emit_slot_call_unpacked(
                    positional, keywords, roots, target, label, expr.span, output,
                    callable_root, bound_self, receiver,
                )
            else:
                args, kwargs = emit_slot_call_packs(
                    self, positional, keywords, roots, target, label, expr.span, callable_root,
                )
                loaded_ready = None
                if bound_self is not None:
                    # The target helper owns the optional self separately; it
                    # releases fallback receivers at the original lookup boundary.
                    # A descriptor or shadowed attribute must invoke through the
                    # exact old slot ABI, not the raw loaded-method fallback.
                    loaded = self.current_function.append_basic_block(self._fresh(label + ".loaded.invoke"))
                    ordinary = self.current_function.append_basic_block(self._fresh(label + ".ordinary.invoke"))
                    loaded_ready = self.current_function.append_basic_block(self._fresh(label + ".invoke.ready"))
                    has_self = self.builder.icmp_unsigned(
                        "!=", self.builder.load(bound_self), ir.Constant(_CSTR, None),
                    )
                    self.builder.cbranch(has_self, loaded, ordinary)
                    self.builder.position_at_end(loaded)
                    if keywords:
                        self._slot_call_runtime_call(
                            "py_obj_call_method_kwargs", (callable_root, bound_self, args, kwargs),
                            result_slot=output, span=expr.span,
                        )
                    else:
                        self._slot_call_runtime_call(
                            "py_obj_call_method", (callable_root, bound_self, args),
                            result_slot=output, span=expr.span,
                        )
                    self.builder.branch(loaded_ready)
                    self.builder.position_at_end(ordinary)
                status = self.builder.call(
                    self.runtime["py_obj_call_slots"],
                    [self._as_gc_ptr(callable_root), self._as_gc_ptr(args),
                     self._as_gc_ptr(kwargs), self._as_gc_ptr(output)],
                    name=self._fresh(label + ".invoke"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "object call", expr.span)
                self._emit_post_call_err_check(expr.span)
                if loaded_ready is not None:
                    self.builder.branch(loaded_ready)
                    self.builder.position_at_end(loaded_ready)
            self._release_slot_call_roots(tuple(roots[1:]) if sink is None else tuple(roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
            if lexical_context is not None:
                lexical_context["lexical_slot_operands"] = previous_lexical
                if lexical_context["next_state"] != lexical_state:
                    raise L1CodegenError("synchronous call operands introduced a resume edge")
        if sink is not None:
            return self.builder.load(output, name=self._fresh(label + ".output"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _static_import_call_abi(self, fn) -> bool:
        """Whether ``fn``'s ABI takes and returns only objects or scalars."""
        function_type = fn.function_type
        for argument_type in function_type.args:
            if not (isinstance(argument_type, (ir.PointerType, ir.DoubleType))
                    or isinstance(argument_type, ir.IntType)
                    and argument_type.width in (1, 64)):
                return False
        return_type = function_type.return_type
        return (isinstance(return_type, (ir.PointerType, ir.DoubleType, ir.VoidType))
                or isinstance(return_type, ir.IntType) and return_type.width in (1, 64))

    def _emit_slot_call_from_roots(self, callable_root, positional_roots, keyword_roots,
                                   output, held_roots, target, span, label, deferred=False):
        """The dynamic call of already evaluated roots, publishing ``output``.

        A ``deferred`` call returns a lifted callable's continuation instead
        of driving it; its resumable caller drives it.
        """
        roots = list(held_roots)

        def guard():
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block

        args = self._new_slot_call_root(label + ".args")
        roots.append(args)
        sequence = self._new_slot_call_root(label + ".args.list")
        roots.append(sequence)
        guard()
        value = self.builder.call(
            self.runtime["py_list_new"], [ir.Constant(_I64, 0)],
            name=self._fresh("call.slot.list"),
        )
        self._publish_slot_call_owned(sequence, value, label="argument list")
        for root in positional_roots:
            self._slot_call_runtime_call("py_list_append", (sequence, root), span=span)
        self._slot_call_runtime_call("py_tuple_from_list", (sequence,), result_slot=args)
        self._release_slot_call_roots((sequence,))
        roots.pop()
        guard()
        if keyword_roots:
            kwargs = self._emit_slot_call_dict((), span, label + ".kwargs")
            roots.append(kwargs)
            guard()
            for keyword, root in keyword_roots:
                key = self._emit_slot_call_operand(
                    StrLit(span=span, ty=StrType(name="str"), value=keyword), label + ".key",
                )
                roots.append(key)
                guard()
                self._slot_call_runtime_call("py_dict_set", (kwargs, key, root), span=span)
                self._release_slot_call_roots((key,))
                roots.pop()
                guard()
        else:
            kwargs = self._emit_slot_call_operand(NoneLit(span=span, ty=NoneType(name="None")),
                                                  label + ".kwargs")
            roots.append(kwargs)
            guard()
        if deferred:
            self._slot_call_runtime_call(
                "py_obj_call_deferred", (callable_root, args, kwargs),
                result_slot=output, span=span,
            )
            self._release_slot_call_roots((args, kwargs))
            return
        status = self.builder.call(
            self.runtime["py_obj_call_slots"],
            [self._as_gc_ptr(callable_root), self._as_gc_ptr(args),
             self._as_gc_ptr(kwargs), self._as_gc_ptr(output)],
            name=self._fresh(label + ".invoke"),
        )
        self._slot_call_note_published(output)
        self._slot_call_check_status(status, "object call", span)
        self._emit_post_call_err_check(span)
        self._release_slot_call_roots((args, kwargs))

    def _reject_raw_operand_for_import_binding(self, expr, name, fd) -> None:
        """Name the parameter when a raw pointer meets an object parameter.

        Only providers without a raw-pointer signature reach the guarded
        call, and its operands may become the argument tuple of an ordinary
        call. A raw address is not an object, so it cannot be one of them.
        """
        named = [(index, None, argument) for index, argument in enumerate(expr.args)]
        named.extend((None, keyword, argument) for keyword, argument in expr.kwargs)
        for index, keyword, argument in named:
            if not self._expr_returns_unsafe_raw_pointer(argument):
                continue
            parameter = keyword
            if parameter is None:
                parameter = fd.args[index].name if index < len(fd.args) else "#" + str(index)
            span = argument.span
            raise L1CodegenError(
                span.file + ":" + str(span.line) + ":" + str(span.col)
                + ": raw pointer passed to object parameter '" + str(parameter)
                + "' of '" + name + "' through its import binding; annotate the"
                " parameter c_ptr so the provider is called natively"
            )

    def _import_call_uses_raw_pointer_abi(self, name) -> bool:
        """Whether ``from m import f`` names a provider function whose native
        signature carries a raw pointer.

        Such a function has no Python callable form: a raw address is not an
        object, so neither the live binding's guarded call nor the generic
        object call can pass or return one. The provider's native symbol is
        the only callee, called directly with its own ownership signature.
        """
        fd = self._cross_module_func_defs.get(name)
        fn = self.functions.get(name)
        if fd is None or not isinstance(fn, ir.Function):
            return False
        return self._provider_function_uses_raw_pointer_abi(fn, fd)

    def _provider_function_uses_raw_pointer_abi(self, fn, fd) -> bool:
        """Whether a provider function's native signature carries a raw
        pointer, however the caller reaches it (``from m import f`` or
        ``m.f``)."""
        if fd.manual_pointer_abi or (
                fn is not None and fn.name in self._manual_pointer_abi_functions):
            return True
        if isinstance(fd.return_ty, RawPointerType):
            return True
        for arg in fd.args:
            if isinstance(arg.annotation, RawPointerType):
                return True
        return False

    def _emit_slot_call_static_import(self, expr, name):
        """Call a live ``from m import f`` binding directly while it is ``f``.

        Python evaluates the callee before the arguments, so the binding is
        read first and every argument is then evaluated once into its own
        root. While the binding is the provider's plain function object those
        roots feed its native body; otherwise they become the argument tuple
        and keyword dict of the ordinary dynamic call. Returns None when the
        call needs the generic binder anyway.
        """
        adapter_name = self._cross_module_static_entries.get(name)
        fn = self.functions.get(name)
        fd = self._cross_module_func_defs.get(name)
        return self._emit_slot_call_guarded_native(expr, name, fn, fd, adapter_name)

    def _emit_slot_call_guarded_native(self, expr, name, fn, fd, adapter_name):
        """Use provider metadata only after checking the evaluated callable.

        Both imported names and module attributes retain their live lookup.
        A changed callable uses ordinary binding with the same evaluated
        arguments. Synchronous calls inside generators use lexical operand
        roots; no owner or raw address crosses a suspension.
        """
        if adapter_name is None or not isinstance(fn, ir.Function) or fd is None:
            return None
        self._reject_raw_operand_for_import_binding(expr, name, fd)
        if (self._has_unpacked_operands(expr.args, expr.kwargs)
                or fd.is_async
                or isinstance(fd.return_ty, RawPointerType)
                or fn.name in self._manual_pointer_abi_functions):
            return None
        payload_ty = None
        payload_arguments = None
        if not self._static_import_call_abi(fn):
            payload_ty = _guarded_import_payload_result(self, expr, name, fn, fd)
            if payload_ty is None:
                combined = isinstance(fn.function_type.return_type, ir.LiteralStructType)
                payload_arguments = _guarded_import_payload_arguments(
                    self, expr, name, fn, fd, combined,
                )
                if payload_arguments is None:
                    return None
                if combined:
                    payload_ty = _guarded_import_payload_result(
                        self, expr, name, fn, fd, payload_arguments,
                    )
                    if payload_ty is None:
                        return None
        if self._ordinary_call_needs_runtime_binding(expr, fd):
            return None
        try:
            self._resolve_call_kwargs(expr.args, expr.kwargs, fd.args)
        except L1CodegenError:
            return None
        return self._emit_slot_call_two_ways(
            expr, name, fn, fd, adapter_name, payload_ty=payload_ty, payload_arguments=payload_arguments)

    def _emit_slot_call_imported_class(self, expr, label, class_name):
        """Make the instance directly while ``expr.func``, a live import
        binding or an attribute of an imported module, has the class
        ``class_name`` of another module. Return None where the class object
        must make it."""
        if not self._names_class(class_name) or self._has_unpacked_operands(expr.args, expr.kwargs):
            return None
        info = self.class_lowering.classes[class_name]
        if (getattr(info, "valueclass", False) or not info.owning_module
                or not makes_plain_instances(
                    self._native_module_exports or {}, info.owning_module, info.export_class_name or info.name)
                or self._class_call_needs_runtime(expr, class_name, info)):
            return None
        owner = self._resolve_method_mro(class_name, "__init__")
        if owner is not None and not self._static_import_call_abi(owner.methods["__init__"]):
            return None
        return self._emit_slot_call_two_ways(expr, label, None, None, None, constructed=class_name)

    def _emit_slot_call_two_ways(self, expr, name, fn, fd, adapter_name, *, payload_ty=None,
                                 payload_arguments=None, constructed=None):
        """Evaluate the callable and then the operands once, each into a root.
        Call the body ``fn`` of ``fd`` where the callable has it, or make an
        instance of the class ``constructed`` where it is that class."""
        lexical_context = None
        previous_lexical = False
        lexical_state = 0
        if len(getattr(self, "_generator_ctx_stack", ())) > 0:
            from pcc.frontends.python.codegen.generator_lowering import (
                _spill_function,
                generator_expr_suspends,
            )
            function = _spill_function(self)
            if function is None:
                return None
            caller, owner = function
            if generator_expr_suspends(self, expr, caller, owner):
                return None
            lexical_context = self._generator_ctx_stack[-1]
            previous_lexical = lexical_context.get("lexical_slot_operands", False)
            lexical_state = lexical_context["next_state"]
        span = expr.span
        label = name + ".import"
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(label + ".result")
            roots.append(output)
        payload_slot = None
        if payload_ty is not None:
            # The two paths write an identical pointer-free payload. No
            # managed pointer or object owner may be hidden in this slot.
            payload_slot = self._alloca_in_entry(
                fn.function_type.return_type, name=self._fresh(label + ".payload"),
            )
        placeholders = []
        if lexical_context is not None:
            lexical_context["lexical_slot_operands"] = True

        def bind(root):
            # The root stays authoritative; a placeholder Name reads it.
            placeholder = self._fresh(".import.operand")
            self.env[placeholder] = (root, _CSTR, DynType(name="dyn"))
            placeholders.append(placeholder)
            return Name(span=span, ty=DynType(name="dyn"), ident=placeholder)

        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            callable_root = self._emit_slot_call_operand(expr.func, label + ".callable")
            roots.append(callable_root)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            positional = []
            positional_roots = []
            keywords = []
            keyword_roots = []
            payload_snapshots = None
            operands = expr.args + tuple(value for _, value in expr.kwargs)
            if payload_arguments is None:
                for index, argument in enumerate(expr.args):
                    root = self._emit_slot_call_operand(argument, label + ".arg", later=operands[index + 1:])
                    roots.append(root)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    positional.append(bind(root))
                    positional_roots.append(root)
                for index, (keyword, argument) in enumerate(expr.kwargs, len(expr.args)):
                    root = self._emit_slot_call_operand(argument, label + ".kwarg", later=operands[index + 1:])
                    roots.append(root)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    keywords.append((keyword, bind(root)))
                    keyword_roots.append((keyword, root))
            else:
                payload_snapshots = {}
                for index in range(len(expr.args) + len(expr.kwargs)):
                    keyword = None
                    if index < len(expr.args):
                        argument = expr.args[index]
                    else:
                        keyword, argument = expr.kwargs[index - len(expr.args)]
                    payload = payload_arguments.get(index)
                    if payload is not None:
                        declared, source, abi = payload
                        # Capture the value now, not from the original Name on
                        # the direct or fallback arm after later arguments ran.
                        # The late native-entry guard remains after all operands.
                        check_local_bound(self, argument)
                        snapshot = self._alloca_in_entry(abi, name=self._fresh(label + ".payload.arg"))
                        raw = self.builder.load(source, name=self._fresh(label + ".payload.arg.value"))
                        self.builder.store(raw, snapshot)
                        placeholder = self._fresh(".import.payload.operand")
                        self.env[placeholder] = (snapshot, abi, declared)
                        placeholders.append(placeholder)
                        operand = Name(span=span, ty=declared, ident=placeholder)
                        root = None
                        payload_snapshots[index] = (snapshot, declared)
                    else:
                        root = self._emit_slot_call_operand(argument, label + ".arg", later=operands[index + 1:])
                        roots.append(root)
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                        self._cpy_operand_cleanup_block = self._try_err_block
                        operand = bind(root)
                    if keyword is None:
                        positional.append(operand)
                        positional_roots.append(root)
                    else:
                        keywords.append((keyword, operand))
                        keyword_roots.append((keyword, root))
            if constructed is not None:
                static_condition = self.builder.icmp_unsigned(
                    "==", self.builder.load(callable_root),
                    self.builder.load(self.class_lowering.classes[constructed].global_var),
                    name=self._fresh(label + ".is.class"),
                )
            else:
                adapter = self.module.globals.get(adapter_name)
                if not isinstance(adapter, ir.Function):
                    adapter = ir.Function(
                        self.module, ir.FunctionType(_CSTR, [_CSTR, _CSTR]), name=adapter_name,
                    )
                is_static = self.builder.call(
                    self.runtime["py_func_slot_has_native_entry"],
                    [self._as_gc_ptr(callable_root), self.builder.bitcast(adapter, _CSTR)],
                    name=self._fresh(label + ".is.static"),
                )
                static_condition = self.builder.icmp_signed("!=", is_static, ir.Constant(_I64, 0))
            function = self.current_function
            direct_bb = function.append_basic_block(self._fresh(label + ".direct"))
            dynamic_bb = self._append_unlikely_block(label + ".dynamic")
            done_bb = function.append_basic_block(self._fresh(label + ".done"))
            self.builder.cbranch(static_condition, direct_bb, dynamic_bb)
            if not hasattr(self, "_slot_call_result_sinks"):
                self._slot_call_result_sinks = []
            # Ordinary calls join one object owner; a typed pointer-free
            # result keeps its raw payload while the fallback uses the sink.
            self.builder.position_at_end(direct_bb)
            callee = expr.func if constructed is None else Name(
                span=expr.func.span, ty=DynType(name="dyn"), ident=constructed)
            direct = Call(span=span, ty=expr.ty, func=callee,
                          args=tuple(positional), kwargs=tuple(keywords))
            if constructed is not None:
                # _emit_call knows by this node that the name is the class.
                saved_exact = self._exact_class_call
                self._exact_class_call = direct
                try:
                    made = self._emit_call(direct)
                finally:
                    self._exact_class_call = saved_exact
                self._publish_slot_call_owned(output, made, label="direct class call")
            elif payload_ty is not None:
                # The synthetic direct Call is not an object-sink consumer.
                # Keep its native result and its ordinary call error edge.
                raw = self._emit_static_user_function_call(direct, name, fn, fd)
                if not _pointer_free_valueclass_layout_matches(raw.type, fn.function_type.return_type):
                    raise L1CodegenError("direct import call changed valueclass payload ABI: " + name)
                self.builder.store(raw, payload_slot)
            else:
                self._slot_call_result_sinks.append((direct, output, False))
                try:
                    raw = self._emit_static_user_function_call(direct, name, fn, fd)
                finally:
                    _candidate, _slot, published = self._slot_call_result_sinks.pop()
                if not published:
                    # Pointer results were published at the call; a scalar or void
                    # result boxes from the callee's declared return type.
                    if isinstance(raw.type, ir.PointerType):
                        raise L1CodegenError("direct import call left its result unpublished: " + name)
                    result_ty = NoneType(name="None") if isinstance(raw.type, ir.VoidType) else fd.return_ty
                    boxed = marshal.marshal_to_object(
                        self.builder, self.module, self.runtime, raw, result_ty,
                    )
                    self._publish_slot_call_owned(output, boxed, label="direct import result")
                    self._emit_post_call_err_check(span)
            self.builder.branch(done_bb)
            self.builder.position_at_end(dynamic_bb)
            if payload_snapshots is None:
                self._emit_slot_call_from_roots(
                    callable_root, positional_roots, keyword_roots, output,
                    tuple(roots), target, span, label,
                )
            else:
                dynamic_roots = list(roots)
                # Only the dynamic callable needs object materialization. A
                # valueclass has no identity/finalizer/weakref and these payloads
                # contain only scalar leaves. Box the captured values in source
                # argument order, never reread a mutable lexical slot.
                for index in range(len(positional_roots) + len(keyword_roots)):
                    snapshot = payload_snapshots.get(index)
                    if snapshot is None:
                        continue
                    self._try_err_block = self._slot_call_cleanup_block(tuple(dynamic_roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    slot, declared = snapshot
                    root = self._emit_slot_call_valueclass_field(
                        slot, (), declared, False, label + ".payload.arg.box", span,
                    )
                    dynamic_roots.append(root)
                    if index < len(positional_roots):
                        positional_roots[index] = root
                    else:
                        offset = index - len(positional_roots)
                        keyword_roots[offset] = (keyword_roots[offset][0], root)
                self._try_err_block = self._slot_call_cleanup_block(tuple(dynamic_roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._emit_slot_call_from_roots(
                    callable_root, positional_roots, keyword_roots, output,
                    tuple(dynamic_roots), target, span, label,
                )
                self._release_slot_call_roots(tuple(dynamic_roots[len(roots):]))
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self.builder.branch(done_bb)
            self.builder.position_at_end(done_bb)
            if payload_ty is None:
                self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:]) if sink is None else tuple(roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
            for placeholder in placeholders:
                self.env.pop(placeholder, None)
            if lexical_context is not None:
                lexical_context["lexical_slot_operands"] = previous_lexical
                if lexical_context["next_state"] != lexical_state:
                    raise L1CodegenError("guarded synchronous call introduced a resume edge")
        if payload_ty is not None:
            # The old boxed path releases the callable and arguments before
            # the typed consumer unboxes. Do the dynamic projection only
            # after the common cleanup and restoration of its error target.
            # The original outer source root remains live on both branches;
            # the caller retires it, empty on the raw path.
            project_bb = function.append_basic_block(self._fresh(label + ".payload.dynamic"))
            payload_done = function.append_basic_block(self._fresh(label + ".payload.done"))
            self.builder.cbranch(static_condition, payload_done, project_bb)
            self.builder.position_at_end(project_bb)
            projected = self._emit_valueclass_payload_from_root(output, payload_ty)
            self.builder.store(projected, payload_slot)
            self.builder.branch(payload_done)
            self.builder.position_at_end(payload_done)
            return self.builder.load(payload_slot, name=self._fresh(label + ".payload.result"))
        if sink is not None:
            return self.builder.load(output, name=self._fresh(label + ".output"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _emit_slot_call_dict(self, pairs, span, label):
        output = self._new_slot_call_root(label)
        cells = operand_cells(self)
        taken = cells.cursor if cells is not None else 0
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            value = self.builder.call(self.runtime["py_dict_new"], [], name=self._fresh("call.slot.dict"))
            self._publish_slot_call_owned(output, value, label="keyword dict")
            if dict_display_evaluates_operands_first(pairs):
                entries = []
                for index, (key_expr, value_expr) in enumerate(pairs):
                    entry = []
                    after = pairs[index + 1:]
                    for operand, name, later in ((key_expr, ".key", (value_expr, after)),
                                                 (value_expr, ".value", (after,))):
                        source = emit_borrowed_runtime_operand(self, operand, label + name, later)
                        roots.append(source)
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                        self._cpy_operand_cleanup_block = self._try_err_block
                        entry.append(source)
                    entries.append((entry[0], entry[1]))
                for key, item in entries:
                    self._slot_call_runtime_call("py_dict_set", (output, key, item), span=span)
                self._release_slot_call_roots(tuple(roots[1:]))
                return output
            for key_expr, value_expr in pairs:
                if isinstance(key_expr, Name) and key_expr.ident == "**":
                    source = self._emit_slot_call_operand(value_expr, label + ".mapping", later=())
                    roots.append(source)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    status = self.builder.call(
                        self.runtime["py_dict_merge_mapping_slots"],
                        [self._as_gc_ptr(output), self._as_gc_ptr(source)],
                        name=self._fresh("dict.splat.status"),
                    )
                    self._slot_call_check_status(status, "dictionary expansion", value_expr.span)
                    self._emit_post_call_err_check(value_expr.span)
                else:
                    key = emit_borrowed_runtime_operand(self, key_expr, label + ".key", (value_expr,))
                    roots.append(key)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    item = emit_borrowed_runtime_operand(self, value_expr, label + ".value", ())
                    roots.append(item)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    self._slot_call_runtime_call("py_dict_set", (output, key, item), span=span)
                self._release_slot_call_roots(tuple(roots[1:]))
                if cells is not None:
                    cells.give_back(taken)
                roots = [output]
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_slot_call_slice(self, expr, label):
        """A slice object operand (``a[:, k]`` keys), built into its own root.

        As a direct slice key in _emit_slot_call_subscript: dynamic bounds are
        rooted, permanent bounds are borrowed, and the result owns a new root.
        """
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            bounds = []
            parts = (expr.lo, expr.hi, expr.step)
            for index, part in enumerate(parts):
                if part is None:
                    part = NoneLit(span=expr.span, ty=NoneType(name="None"))
                bound = emit_borrowed_runtime_operand(self, part, label + ".bound", parts[index + 1:])
                bounds.append(bound)
                roots.append(bound)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                "py_slice_new", tuple(bounds), result_slot=output, span=expr.span,
            )
            self._release_slot_call_roots(tuple(roots[1:]))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_slot_call_subscript(self, expr, label):
        """Publish native object indexing before cleanup; preserve separate bridge/payload routes."""
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            native_environ = self._is_os_environ_attr(expr.obj)
            if not native_environ:
                receiver = self._emit_slot_call_operand(expr.obj, label + ".receiver", later=(expr.idx,))
                roots.append(receiver)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            if isinstance(expr.idx, Slice):
                bounds = []
                parts = (expr.idx.lo, expr.idx.hi, expr.idx.step)
                for index, part in enumerate(parts):
                    if part is None:
                        part = NoneLit(span=expr.idx.span, ty=NoneType(name="None"))
                    bound = emit_borrowed_runtime_operand(
                        self, part, label + ".slice.bound", parts[index + 1:])
                    bounds.append(bound)
                    roots.append(bound)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                if native_environ:
                    key = self._new_slot_call_root(label + ".slice")
                    roots.append(key)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    self._slot_call_runtime_call(
                        "py_slice_new", tuple(bounds), result_slot=key, span=expr.idx.span,
                    )
            else:
                key = emit_borrowed_runtime_operand(self, expr.idx, label + ".key", ())
                roots.append(key)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            if native_environ:
                self._slot_call_runtime_call(
                    "py_os_environ_getitem", (key,), result_slot=output, span=expr.span,
                )
            else:
                if isinstance(expr.idx, Slice):
                    # py_obj_slice slices a builtin sequence by its bounds; a
                    # mapping or user instance gets them as one slice key.
                    self._slot_call_runtime_call(
                        "py_obj_slice", (receiver,) + tuple(bounds),
                        result_slot=output, span=expr.span,
                    )
                else:
                    # A typed list or tuple takes any index object here, also
                    # one that no word holds.
                    getter = "py_obj_subscript"
                    if isinstance(expr.obj.ty, DictType):
                        getter = "py_dict_getitem"
                    self._slot_call_runtime_call(
                        getter, (receiver, key), result_slot=output, span=expr.span,
                    )
            self._release_slot_call_roots(tuple(roots[1:]))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_slot_attribute_projection(self, expr, label):
        """Keep namespace/value-payload projections ahead of object lookup."""
        uname = self._emit_slot_call_os_uname_attr(expr, label)
        if uname is not None:
            return uname
        namespace = self._emit_slot_call_namespace_attribute(expr, label)
        if namespace is not None:
            return namespace
        projected = self._emit_slot_call_valueclass_attribute(expr, label)
        if projected is not None:
            return projected
        base = expr.obj
        while isinstance(base, Attr) and self._valueclass_payload_expr_type(base.obj) is not None:
            base = base.obj
        if self._is_valueclass_payload_type(expr.obj.ty) and not self._valueclass_binding_is_boxed(base):
            raise L1CodegenError("slot-call valueclass attribute requires a payload-slot producer")
        return None

    def _slot_attribute_runtime_name(self, expr):
        # Language Reference 6.2.1: inside a class body every ``x.__name``
        # reference is mangled with that class, whatever the receiver. A read
        # of a field without a fixed slot reaches this by-name lookup, so the
        # private spelling must be the lexical one; outside a class body and
        # for an already mangled name the key is the name itself.
        return self.class_lowering.private_field_key(expr.name)

    def _declared_instance_field_read_index(self, expr):
        """The fixed slot an ordinary read of ``expr`` loads, or None.

        Every attribute read that loads a declared field by index asks
        this: the slot-call operand, the exact-int read and _emit_attr's
        receivers (``self`` in a method body, a hinted or class-typed name,
        and a class-typed attribute chain). A class object, a ``self``
        without a proven layout, a live class attribute the field does not
        shadow, a property and a class descriptor keep the by-name lookup;
        a declared instance field is read by its index (emit_self_attr_load).
        """
        receiver = expr.obj
        lowering = self.class_lowering
        if isinstance(receiver, Name):
            if (lowering.classes.get(receiver.ident) is not None
                    or receiver.ident in self.env_class_object_hint):
                return None
            if receiver.ident == "self" and self.current_class is not None:
                self_slot = self.env.get("self")
                if self_slot is None or isinstance(self_slot[2], DynType):
                    return None
                hint = self._self_receiver_class_name()
                if hint is None or lowering.classes.get(hint) is None:
                    hint = self.current_class.name
            else:
                hint = self.env_class_hint.get(receiver.ident)
                if hint is None:
                    hint = self._class_hint_for_expr(receiver)
        elif isinstance(receiver, Attr) and _class_type_like(receiver.ty) is not None:
            # ``module.Class`` is the class object, not an instance, also
            # through a live import binding (the guard lookup).
            export = self._native_module_expr_export_info(receiver.obj, receiver.name, True)
            if export is not None and export[1].get("kind") == "class":
                return None
            hint = self._class_hint_for_expr(receiver)
        else:
            return None
        if hint is None:
            return None
        info = lowering.classes.get(hint)
        if info is None:
            return None
        runtime_name = self._slot_attribute_runtime_name(expr)
        if (lowering.lookup_class_attr(info, runtime_name) is not None
                and lowering.uses_live_class_attribute(info, runtime_name)
                and not self._instance_field_shadows_class_value(info, expr.name)):
            return None
        # An import alias can resolve a different declaration. For the
        # ordinary spelling the presence test already includes the getter.
        if hint != info.name and self._resolve_property_mro(hint, expr.name) is not None:
            return None
        if self._class_attr_descriptor_class(hint, expr.name) is not None:
            return None
        if self._class_has_property(info.name, expr.name):
            return None
        # lookup_field_index already checks the declaration before proving
        # that its position is stable across subclasses.
        return lowering.lookup_field_index(info, expr.name)

    def _attr_of_moduleless_builtin(self, expr) -> bool:
        """Whether ``expr`` reads an attribute of a module that builtin
        dispatch lowers and no compiled module object provides."""
        if not isinstance(expr.obj, Name):
            return False
        module = self._native_builtin_module_for_name(expr.obj.ident)
        return module is not None and module not in getattr(self, "_sibling_module_inits", ())

    def _emit_slot_call_attribute(self, expr, label):
        projected = self._emit_slot_attribute_projection(expr, label)
        if projected is not None:
            return projected
        runtime_name = self._slot_attribute_runtime_name(expr)
        field_index = self._declared_instance_field_read_index(expr)
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            # Attribute lookup does not replace its receiver source slot.
            # A local or unchanged parameter is read in its own slot; cells
            # and generators still copy.
            receivers = []
            receiver = borrowed_receiver_slot(self, expr.obj, label + ".receiver", receivers)
            self._try_err_block = self._slot_call_cleanup_block((output,) + tuple(receivers), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if field_index is not None:
                # The getter returns a NEW reference, or NULL for an unset
                # slot with no class fallback; ordinary reads raise the
                # AttributeError for that NULL, and so does this one.
                # A receiver whose class is only expected is resolved by name.
                proven = self._receiver_class_is_proven(expr.obj)
                if (proven and isinstance(expr.obj, Name)
                        and self.class_lowering.slots_need_a_name(self.current_class)):
                    getter = "py_instance_get_field_named"
                    field = (ir.Constant(_I32, field_index),
                             self.class_lowering.field_name_ptr(self.current_class, expr.name, field_index))
                elif proven:
                    getter = "py_instance_get_field"
                    field = (ir.Constant(_I32, field_index),)
                else:
                    getter = "py_obj_get_declared_field"
                    field = (self._attr_name_ptr(runtime_name),)
                self._slot_call_runtime_call(
                    getter, (receiver,), result_slot=output, suffix_args=field, span=expr.span,
                )
                self._emit_attribute_error_if_null(
                    self.builder.load(output, name=self._fresh(label + ".field")),
                    expr.name, expr.span,
                )
            else:
                self._slot_call_runtime_call(
                    "py_obj_getattr", (receiver,), result_slot=output,
                    suffix_args=(self._attr_name_ptr(runtime_name),), span=expr.span,
                )
            self._release_slot_call_roots(tuple(receivers))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _calls_method_of_roots(self, expr) -> bool:
        """Whether _emit_slot_call_object can load the method of ``expr`` with
        _emit_slot_call_method_of_roots: the slots of all its operands then
        go to the call."""
        positional, keywords = self._slot_call_split_operands(expr)
        if self._can_call_unpacked(positional, keywords):
            return self.builder._direct_indexed_no_text
        return ((self._can_call_keyword_sources(positional, keywords) or not keywords)
                and self._loads_method_of_roots(_call_operands(positional, keywords), None))

    def _emit_slot_call_method_of_roots(self, expr, output, roots, target, label):
        """Load the method that ``expr`` calls, before its arguments. Its
        receiver, both with a root in ``roots``, and the root of what comes
        before the arguments (_emit_method_load_of_roots)."""
        attr = expr.func
        operands = expr.args + tuple(value for _, value in expr.kwargs)
        receiver = borrowed_receiver_slot(self, attr.obj, label + ".receiver", roots, operands)
        if self._value_is_never_gc_object(receiver):
            # A literal is a value without a slot.
            literal = receiver
            receiver = self._new_slot_call_root(label + ".receiver.root")
            roots.append(receiver)
            self._publish_slot_call_owned(receiver, literal, label="permanent method receiver")
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        method = self._new_slot_call_root(label + ".method")
        roots.append(method)
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        name = self._slot_attribute_runtime_name(attr)
        first = self._emit_method_load_of_roots(
            receiver, self._attr_name_ptr(name), name, method, output, attr.span, label,
        )
        return receiver, method, first

    def _emit_slot_call_method_target(self, expr, label):
        """Load a callable plus its optional bound receiver before arguments.

        Both outputs are owning roots. No borrowed pointer or binding flag
        survives argument evaluation, which may suspend or collect. A plain
        method transfers the receiver owner; other descriptors release their
        temporary receiver immediately, as ordinary attribute evaluation does.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = []
        method = self._new_slot_call_root(label + ".method")
        roots.append(method)
        bound_self = self._new_slot_call_root(label + ".self")
        roots.append(bound_self)
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(expr.obj, label + ".receiver")
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            loaded_self = self._alloca_in_entry(_CSTR, self._fresh(label + ".loaded.self"), init_null=True)
            runtime_name = self._slot_attribute_runtime_name(expr)
            self._slot_call_runtime_call(
                "py_obj_load_method", (receiver,), result_slot=method,
                suffix_args=(self._attr_name_ptr(runtime_name), loaded_self), span=expr.span,
            )
            self._emit_attribute_error_if_null(self.builder.load(method), runtime_name, expr.span)
            has_self = self.builder.icmp_unsigned(
                "!=", self.builder.load(loaded_self), ir.Constant(_CSTR, None),
            )
            # Keep only the decision: the scratch out-pointer must not retain
            # a stale receiver address across a collecting/parking argument.
            self.builder.store(ir.Constant(_CSTR, None), loaded_self)
            bound = self.current_function.append_basic_block(self._fresh(label + ".bound"))
            ready = self.current_function.append_basic_block(self._fresh(label + ".ready"))
            self.builder.cbranch(has_self, bound, ready)
            self.builder.position_at_end(bound)
            borrowed = getattr(self, "_slot_call_borrowed_operands", {}).get(id(receiver)) is receiver
            if self._slot_call_root_is_registered(receiver) and not borrowed:
                moved = self._emit_root_slot_move(bound_self, receiver, label=label + ".move.self")
                self._slot_call_check_status(moved, "method receiver transfer", expr.span)
            elif self._value_is_never_gc_object(receiver):
                self._publish_slot_call_owned(bound_self, receiver, label="permanent method receiver")
            else:
                self._slot_call_copy_source(bound_self, receiver, borrowed=True, span=expr.span)
            self._slot_call_note_published(bound_self)
            self.builder.branch(ready)
            self.builder.position_at_end(ready)
            self._release_slot_call_roots((receiver,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return method, bound_self

    def _emit_slot_call_kwargs_object(self, kwargs, kwargs_expr, span, label="call.kwargs", callable_root=None):
        self._reject_kwargs_merge_with_explicit_keywords(kwargs_expr, kwargs)
        if not kwargs and kwargs_expr is None:
            return self._emit_slot_call_operand(NoneLit(span=span, ty=NoneType(name="None")), label)
        operands = []
        pairs = []
        for name, expr in kwargs:
            if name == "**":
                if pairs:
                    operands.append(("explicit", tuple(pairs)))
                    pairs = []
                operands.append(("mapping", expr))
            else:
                pairs.append((StrLit(span=expr.span, ty=StrType(name="str"), value=name), expr))
        if pairs:
            operands.append(("explicit", tuple(pairs)))
        if kwargs_expr is not None:
            if self._is_kwargs_merge(kwargs_expr):
                for expr in kwargs_expr.args:
                    operands.append(("mapping", expr))
            else:
                operands.append(("mapping", kwargs_expr))
        first_order = None
        if operands and operands[0][0] == "explicit":
            # Syntax supplies distinct string names. This first group already
            # builds a private owning dictionary in source evaluation order;
            # merging it into a fresh empty dictionary only copies owners.
            # Later mappings/groups still use the checked merge protocol.
            output = self._emit_slot_call_dict(operands[0][1], span, label)
            operands = operands[1:]
        else:
            if operands:
                from pcc.ir.eqsat.calls import first_merge_order

                first_order = first_merge_order(callable_root is not None)
            output = (self._new_slot_call_root(label) if first_order is not None
                      else self._emit_slot_call_dict((), span, label))
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            for kind, operand in operands:
                self._try_err_block = self._slot_call_cleanup_block((output,), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                source = (self._emit_slot_call_dict(operand, span, label + ".explicit")
                          if kind == "explicit" else self._emit_slot_call_operand(operand, label + ".mapping"))
                if first_order is not None:
                    # Publish the very first merge into the still-empty root.
                    # Later merges need the old contents until the new result
                    # has an owner, even across an error or a finalizer.
                    self._try_err_block = self._slot_call_cleanup_block((output, source), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    helper = "py_call_merge_kwargs_unique" if callable_root is None else "py_call_merge_kwargs_for_call"
                    inputs = (source,) if callable_root is None else (source, callable_root)
                    self._slot_call_runtime_call(
                        helper, inputs, result_slot=output, span=span,
                        suffix_args=(ir.Constant(_CSTR, None),), argument_order=first_order,
                    )
                    self._release_slot_call_roots((source,))
                    first_order = None
                    continue
                merged = self._new_slot_call_root(label + ".merged")
                self._try_err_block = self._slot_call_cleanup_block((output, source, merged), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                if callable_root is None:
                    self._slot_call_runtime_call(
                        "py_call_merge_kwargs_unique", (output, source), result_slot=merged, span=span,
                    )
                else:
                    self._slot_call_runtime_call(
                        "py_call_merge_kwargs_for_call", (output, source, callable_root),
                        result_slot=merged, span=span,
                    )
                # Preserve LIFO module-root order: move the completed merge
                # back into the oldest root before retiring either temporary.
                self.builder.call(self.runtime["pcc_gc_store_root"],
                                  [self._as_gc_ptr(output), ir.Constant(_CSTR, None)])
                moved = self._emit_root_slot_move(
                    output,
                    merged,
                )
                self._slot_call_check_status(moved, "keyword merge move", span)
                self._release_slot_call_roots((source, merged))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_call_arg_object(self, arg: Expr) -> ir.Value:
        # An unsafe import may put locals on the scalar scaffold. At this
        # object boundary a Python literal still owns its full precision.
        # Materializing an i64 first would turn e.g. 2**64 into zero.
        if isinstance(arg, IntLit) and isinstance(arg.ty, IntType) and arg.ty.name == "int":
            return self._emit_int_literal_object(arg.value)
        valueclass_payload = self._maybe_emit_valueclass_constructor_payload(
            arg.ty,
            arg,
        )
        if valueclass_payload is not None:
            boxed_valueclass = self._emit_valueclass_payload_to_object(
                valueclass_payload,
                arg.ty,
                result_slot=self._slot_call_result_sink(arg),
            )
            if boxed_valueclass is not None:
                return boxed_valueclass

        raw = self._emit_expr_keeping_object(arg)
        if raw in self._cpy_values:
            return self._emit_value_as_pcc_object_or_bridge(
                raw,
                arg.ty,
                "call.arg.bridge",
                result_slot=self._slot_call_result_sink(arg),
            )

        boxed_valueclass = self._emit_valueclass_payload_to_object(raw, arg.ty, result_slot=self._slot_call_result_sink(arg))
        if boxed_valueclass is not None:
            return boxed_valueclass

        boxed = marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            raw,
            arg.ty,
        )
        output = self._slot_call_result_sink(arg)
        if output is not None and isinstance(
            raw.type, (ir.IntType, ir.FloatType, ir.DoubleType, ir.VoidType)
        ):
            # A real void ABI result marshals to the immortal None singleton.
            # The actual scalar-to-object producer establishes this owner.
            # Pointer pass-through and annotations alone provide no such
            # evidence and retain the caller's strict provenance checks.
            self._publish_slot_call_owned(output, boxed, label="scalar boxing")
            if isinstance(arg, Call):
                self._emit_post_call_err_check(arg.span)
        return boxed

    def _emit_call_args_tuple(self, args: tuple[Expr, ...]) -> ir.Value:
        # Argument tuples have the same retaining slot contract as ordinary
        # tuple literals. Reuse their marshalling, temporary-owner release,
        # moving-GC protection and cleanup when a later argument raises.
        return self._emit_tuple_literal(TupleExpr(
            span=args[0].span if args else None,
            ty=TupleType(name="tuple", elems=tuple(arg.ty for arg in args)),
            elems=args,
        ))

    def _emit_dynamic_call_args_tuple(self, args: tuple[Expr, ...]) -> ir.Value:
        """Return one owned tuple for the native callable argument ABI."""
        if self._is_starred_unpack(args):
            source = args[0].args[0]
            seq = self._emit_as_object(source)
            tag = self.builder.call(self.runtime["py_obj_type_tag"], [seq])
            exact_tuple = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_TUPLE))
            function = self.current_function
            reuse_bb = function.append_basic_block(self._fresh("call.splat.tuple"))
            convert_bb = function.append_basic_block(self._fresh("call.splat.iterable"))
            done_bb = function.append_basic_block(self._fresh("call.splat.done"))
            self.builder.cbranch(exact_tuple, reuse_bb, convert_bb)
            self.builder.position_at_end(reuse_bb)
            retained = self._gc_retain(seq)
            self._gc_release_if_owned(seq, source)
            reuse_exit = self.builder.block
            self.builder.branch(done_bb)
            self.builder.position_at_end(convert_bb)
            converted = self.builder.call(
                self.runtime["py_tuple_from_splat"], [seq],
                name=self._fresh("call.splat.normalized"),
            )
            self._gc_release_if_owned(seq, source)
            self._emit_post_call_err_check(source.span)
            convert_exit = self.builder.block
            self.builder.branch(done_bb)
            self.builder.position_at_end(done_bb)
            result = self.builder.phi(_CSTR, name=self._fresh("call.splat.args"))
            result.add_incoming(retained, reuse_exit)
            result.add_incoming(converted, convert_exit)
            return result
        if self._has_starred_unpack(args):
            lst = self._emit_pcc_args_list(args, "dyn")
            tup = self.builder.call(
                self.runtime["py_tuple_from_list"],
                [lst],
                name=self._fresh("call.args.splat.tuple"),
            )
            self._gc_release(lst)
            return tup
        return self._emit_call_args_tuple(args)

    def _emit_dynamic_call_kwargs_object(
        self,
        kwargs: tuple[tuple[str, Expr], ...],
        kwargs_expr: Optional[Expr],
        span: SourceSpan,
    ) -> ir.Value:
        # Keep explicit-keyword runs together: Python evaluates a run's
        # values before merging it with a preceding **mapping. Every merge
        # rejects duplicate/non-string keys and preserves source order.
        self._reject_kwargs_merge_with_explicit_keywords(kwargs_expr, kwargs)
        if kwargs_expr is None and not kwargs:
            none_gv = declare_runtime_global(self.module, "py_None")
            return self.builder.load(none_gv, name=self._fresh("none"))
        operands = []
        pairs = []
        for kw_name, kw_expr in kwargs:
            if kw_name == "**":
                if pairs:
                    operands.append(("explicit", tuple(pairs)))
                    pairs = []
                operands.append(("mapping", kw_expr))
            else:
                pairs.append((
                    StrLit(span=kw_expr.span, ty=StrType(name="str"), value=kw_name),
                    kw_expr,
                ))
        if pairs:
            operands.append(("explicit", tuple(pairs)))
        if kwargs_expr is not None:
            if self._is_kwargs_merge(kwargs_expr):
                for mapping_expr in kwargs_expr.args:
                    operands.append(("mapping", mapping_expr))
            else:
                operands.append(("mapping", kwargs_expr))

        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy_error = self._cpy_operand_cleanup_block
        roots = []
        accumulator = None
        try:
            for kind, operand in operands:
                self._try_err_block = self._extern_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                if kind == "explicit":
                    value = self._emit_dynamic_call_kwargs_dict_literal(operand, span)
                    owned = True
                else:
                    value = self._emit_as_object(operand)
                    owned = self._owned_release_needed(value, operand)
                source_root = self._extern_enter_root(value, owned, "call.kwargs.source")
                roots.append(source_root)
                self._try_err_block = self._extern_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                if accumulator is None and kind == "explicit":
                    accumulator = source_root
                    continue
                base = (
                    ir.Constant(_CSTR, None) if accumulator is None
                    else self._extern_load_root(accumulator)
                )
                merged = self.builder.call(
                    self.runtime["py_call_merge_kwargs_unique"],
                    [base, self._extern_load_root(source_root)],
                    name=self._fresh("call.kwargs.merge.unique"),
                )
                self._emit_post_call_err_check(span)
                merged_root = self._extern_enter_root(merged, True, "call.kwargs.merged")
                # Merging produces a distinct dict. Protect it while retiring
                # both the previous accumulator and the temporary mapping;
                # either release can invoke a finalizer and collect.
                self._extern_release_roots(tuple(roots))
                roots = [merged_root]
                accumulator = merged_root
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy_error
        result = self._extern_take_root(accumulator)
        self._note_owned_object_value(result)
        return result

    def _emit_dynamic_call_kwargs_dict_literal(
        self,
        pairs: tuple[tuple[Expr, Expr], ...],
        span: SourceSpan,
    ) -> ir.Value:
        return self._emit_dict_literal(
            DictExpr(
                span=span,
                ty=DictType(
                    name="dict",
                    key=StrType(name="str"),
                    value=DynType(name="dyn"),
                ),
                pairs=pairs,
            )
        )

    def _emit_object_tuple_from_values(
        self,
        values: tuple[tuple[ir.Value, Type], ...],
        *,
        name: str,
    ) -> ir.Value:
        tup = self.builder.call(
            self.runtime["py_tuple_new"],
            [ir.Constant(_I64, len(values))],
            name=self._fresh(name),
        )
        for i, (raw, ty) in enumerate(values):
            obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                raw,
                ty,
            )
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [tup, ir.Constant(_I64, i), obj],
            )
        return tup

    def _emit_empty_tuple(self, name: str) -> ir.Value:
        return self.builder.call(
            self.runtime["py_tuple_new"],
            [ir.Constant(_I64, 0)],
            name=self._fresh(name),
        )
