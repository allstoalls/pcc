"""Assignment statement lowering helpers for L1CodeGen."""

from __future__ import annotations

from pcc.frontends.python.codegen.float_tree_lowering import (
    emit_boxed_float_tree, emit_float_place_store, emit_float_tree_store, emit_float_update, float_store_leaves,
    float_tree_leaves,
)
from pcc.frontends.python.codegen.attr_store_lowering import (
    rooted_attribute_store,
)
from pcc.frontends.python.codegen.cpy_import_state import (
    live_import_expr_binding,
    live_import_name_slot,
)
from pcc.frontends.python.codegen.raw_pointer_provenance import reject_raw_helper_result_for_managed_target
import sys
import os
from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    Assign,
    Attr,
    AugAssign,
    BinOp,
    BoolExpr,
    BoolType,
    ByteArrayType,
    BytesType,
    Call,
    ClassType,
    DictExpr,
    DictType,
    DynType,
    Expr,
    ExprStmt,
    FloatType,
    FuncType,
    IfExpr,
    IntLit,
    IntType,
    ListExpr,
    ListType,
    Name,
    RawPointerType,
    Slice,
    SetType,
    StrLit,
    StrType,
    Subscript,
    TupleExpr,
    TupleType,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.call_object_lowering import frame_operand_sources, name_keeps_operand
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.hoist_boxing import _names_read_in_lambdas
from pcc.frontends.python.codegen.local_bound_lowering import is_preplanned_owned_local, mark_local_bound
from pcc.frontends.python.codegen.str_append_lowering import emit_local_str_append
from pcc.frontends.python.py_ast import assignment_storage_annotation, augmented_scalar_changes_type
from pcc.frontends.python.codegen.ownership_lowering import (
    ALWAYS_OWNED,
    cell_is_empty,
    cell_is_owned,
    move_owner_to_name,
    note_owned_cell,
    operand_just_emptied,
    reject_unowned_store,
)

_I1 = ir.IntType(1)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()
# py_obj_inplace_op's operator codes (PyNumber_InPlace* order).
_INPLACE_OP_CODES = {
    "+": 0,
    "-": 1,
    "*": 2,
    "/": 3,
    "//": 4,
    "%": 5,
    "|": 6,
    "&": 7,
    "^": 8,
    "<<": 9,
    ">>": 10,
    "**": 11,
    "@": 12,
}
# The operators that py_float_update_local knows.
_FLOAT_UPDATES = ("+", "-", "*")


def _assign_has_attr(obj, name: str) -> bool:
    return hasattr(obj, name)


def _assign_dataclass_field_names(obj):
    fields = getattr(obj, "__dataclass_fields__", None)
    if fields is None:
        return ()
    return fields.keys()


def _assign_expr_type_name(obj) -> str:
    try:
        return str(obj.ty.name)
    except AttributeError:
        return ""


def _assign_type_name(ty) -> str:
    try:
        return str(ty.name)
    except AttributeError:
        return ""


def _assign_is_name(obj) -> bool:
    return isinstance(obj, Name) or _assign_has_attr(obj, "ident")


def _assign_is_tuple_or_list_expr(obj) -> bool:
    if isinstance(obj, (TupleExpr, ListExpr)):
        return True
    ty_name = _assign_expr_type_name(obj)
    return _assign_has_attr(obj, "elems") and ty_name in (
        "tuple",
        "tuple_variadic",
        "list",
    )


def _assign_is_tuple_expr(obj) -> bool:
    if isinstance(obj, TupleExpr):
        return True
    ty_name = _assign_expr_type_name(obj)
    return _assign_has_attr(obj, "elems") and (
        ty_name == "tuple" or ty_name == "tuple_variadic"
    )


def _assign_is_subscript(obj) -> bool:
    return isinstance(obj, Subscript) or (
        _assign_has_attr(obj, "obj") and _assign_has_attr(obj, "idx")
    )


def _assign_is_attr(obj) -> bool:
    return isinstance(obj, Attr) or (
        _assign_has_attr(obj, "obj") and _assign_has_attr(obj, "name")
    )


def _assign_update_dict_literal_pair(
    dict_expr: DictExpr,
    key_expr: StrLit,
    value_expr: Expr,
) -> DictExpr:
    updated_pairs = []
    replaced = False
    for existing_key, existing_value in dict_expr.pairs:
        if isinstance(existing_key, StrLit) and existing_key.value == key_expr.value:
            updated_pairs.append((existing_key, value_expr))
            replaced = True
        else:
            updated_pairs.append((existing_key, existing_value))
    if not replaced:
        updated_pairs.append((key_expr, value_expr))
    return DictExpr(
        span=dict_expr.span,
        ty=dict_expr.ty,
        pairs=tuple(updated_pairs),
    )


def _assign_is_dyn_type(ty) -> bool:
    return isinstance(ty, DynType) or _assign_type_name(ty) == "dyn"


def _assign_unpack_needs_unbox(ty) -> bool:
    # Container elements already own the exact Python integer. Preserve that
    # object until the destination requests an explicit machine projection.
    ordinary_int = isinstance(ty, IntType) and ty.name == "int"
    return not _assign_is_dyn_type(ty) and not ordinary_int


def _assign_is_list_type(ty) -> bool:
    return isinstance(ty, ListType) or (
        _assign_type_name(ty) == "list" and _assign_has_attr(ty, "elem")
    )


def _assign_is_tuple_type(ty) -> bool:
    name = _assign_type_name(ty)
    return isinstance(ty, TupleType) or (
        _assign_has_attr(ty, "elems") and (name == "tuple" or name == "tuple_variadic")
    )


def _assign_tuple_elems(ty) -> tuple:
    if not _assign_is_tuple_type(ty):
        return ()
    try:
        return tuple(ty.elems)
    except AttributeError:
        return ()


def _assign_list_elem(ty):
    try:
        return ty.elem
    except AttributeError:
        return DynType(name="dyn")


def _stored_local_slot(host, target):
    """The slot of a local that takes a value where it is, else None."""
    if host.current_function is None or not host._slot_call_in_place_operand(target):
        return None
    name = target.ident
    slot = host.env[name][0]
    if name in host._borrowed_gc_rooted_local_names and host._owned_local_flag_for(name, slot) is None:
        # The assignment gives a borrowed parameter another slot.
        return None
    return slot


def _updated_local_slot(host, stmt, op):
    """The slot of the local that ``x <op>= y`` reads and stores where it is,
    once ``y`` is evaluated, else None."""
    if op not in _INPLACE_OP_CODES:
        return None
    slot = _stored_local_slot(host, stmt.target)
    if (slot is not None and not host._slot_call_in_place_operand(stmt.value)
            and not name_keeps_operand(host, stmt.target, (stmt.value,))):
        # The value can bind the local, or it is evaluated in several parts.
        return None
    return slot


def _emit_float_assignment(host, stmt, target) -> bool:
    """``x = y`` where ``y`` is an expression over floats, stored in the slot
    of the local ``x``. Other values of its locals take the ordinary way."""
    if host._module_uses_raw_int_scaffold:
        return False
    names = float_tree_leaves(host, stmt.value)
    slot = None if names is None else _stored_local_slot(host, target)
    if slot is None:
        return False
    general = host.current_function.append_basic_block(name=host._fresh("assign.general"))
    done = host.current_function.append_basic_block(name=host._fresh("assign.done"))
    emit_float_tree_store(host, stmt.value, names, general, target.ident, slot, stmt.value.span)
    host.builder.branch(done)
    host.builder.position_at_end(general)
    host._float_tree_general = True
    try:
        host._emit_assign_unchecked_lowered(stmt)
    finally:
        host._float_tree_general = False
    if host.env[target.ident][0] is not slot or target.ident not in host._owned_local_names:
        raise L1CodegenError("assignment moved its local: " + target.ident)
    host.builder.branch(done)
    host.builder.position_at_end(done)
    return True


def _emit_float_place_assignment(host, stmt, target, value, again) -> bool:
    """``target = value`` for a field or an item, where ``value`` is an
    expression over floats; ``again`` lowers the whole statement the ordinary
    way."""
    if host._module_uses_raw_int_scaffold:
        return False
    leaves = float_store_leaves(host, value, target)
    if leaves is None:
        return False
    general = host.current_function.append_basic_block(name=host._fresh("place.general"))
    done = host.current_function.append_basic_block(name=host._fresh("place.done"))
    boxed = emit_float_place_store(host, value, leaves, target, general, done)
    host._note_owned_object_value(boxed)
    host._guard_cpy_value_not_null(boxed)
    if isinstance(target, Attr):
        host._emit_attr_store_value(target, boxed, DynType(name="dyn"), release_on_error=(boxed,))
        host._gc_release(boxed, host._release_context_label("float.place"))
    else:
        host._emit_subscript_store_value(target, boxed, DynType(name="dyn"), release_expr=value)
    host.builder.branch(done)
    host.builder.position_at_end(general)
    host._float_tree_general = True
    try:
        again(stmt)
    finally:
        host._float_tree_general = False
    host.builder.branch(done)
    host.builder.position_at_end(done)
    return True


def _emit_number_update(host, stmt, op, slot, source, done):
    """``x <op>= y`` for small ints, by a store into the slot of ``x``; ``y``
    is in ``source``, or is a literal without one.

    A small int is its own word and has no owner. What the slot held was one
    too, so there is nothing to release, whatever the slot's owned flag says.
    Two floats go to the runtime. A bool is added and subtracted as the int it
    is, but an object's method gets the bool itself. The builder ends where any
    other pair goes on.
    """
    boolean = isinstance(stmt.value.ty, BoolType)
    floats = op in _FLOAT_UPDATES
    flags = op in ("+", "-") and isinstance(stmt.value.ty, (DynType, BoolType))
    if boolean and not (flags or floats):
        # No numeric arm applies. Stay at the RHS exit so the ordinary
        # in-place operation consumes the bool there, with its type intact.
        return
    general = host.current_function.append_basic_block(name=host._fresh("augassign.general"))
    left = host.builder.load(slot, name=host._fresh("accumulator.current"))
    if source is None:
        host.builder.store(host._emit_tagged_int_fast_path(op, left, None, general, stmt.value), slot)
        host.builder.branch(done)
        host.builder.position_at_end(general)
        return
    right = host.builder.load(source, name=host._fresh("accumulator.value"))
    if not boolean:
        objects = general
        if flags or floats:
            objects = host.current_function.append_basic_block(name=host._fresh("augassign.objects"))
        host.builder.store(host._emit_tagged_int_fast_path(op, left, right, objects), slot)
        host.builder.branch(done)
        host.builder.position_at_end(objects)
    if flags:
        others = general
        if floats:
            others = host.current_function.append_basic_block(name=host._fresh("augassign.others"))
        _emit_flag_update(host, op, slot, left, right, others, done)
        host.builder.position_at_end(others)
    if floats:
        emit_float_update(host, stmt.target.ident, slot, right, _INPLACE_OP_CODES[op], general, stmt.span)
        host.builder.branch(done)
    host.builder.position_at_end(general)


def _emit_flag_update(host, op, slot, left, right, others, done):
    """``x <op>= y`` for a small int and a bool; ``others`` takes any other
    pair."""
    builder = host.builder
    true = builder.icmp_unsigned("==", right, builder.load(declare_runtime_global(host.module, "py_True")))
    false = builder.icmp_unsigned("==", right, builder.load(declare_runtime_global(host.module, "py_False")))
    known = host.current_function.append_basic_block(name=host._fresh("augassign.flag"))
    builder.cbranch(builder.or_(true, false, name=host._fresh("accumulator.flag")), known, others)
    builder.position_at_end(known)
    number = builder.select(true, host._emit_int_literal_object(1), host._emit_int_literal_object(0),
                            name=host._fresh("accumulator.flag.int"))
    builder.store(host._emit_tagged_int_fast_path(op, left, number, others), slot)
    builder.branch(done)


def _emit_local_augassign(host, stmt, op, slot):
    """``x <op>= y`` for a local that is read and stored in its own slot.

    Nothing binds the local while ``y`` is evaluated or the operator runs, so
    its slot keeps the object, as in an in-place binary operation.
    """
    combined = BinOp(span=stmt.span, ty=DynType(name="dyn"), op=op, lhs=stmt.target, rhs=stmt.value)
    names = float_tree_leaves(host, combined)
    done = host.current_function.append_basic_block(name=host._fresh("augassign.done"))
    if names is not None:
        general = host.current_function.append_basic_block(name=host._fresh("augassign.general"))
        emit_float_tree_store(host, combined, names, general, stmt.target.ident, slot, stmt.span)
        host.builder.branch(done)
        host.builder.position_at_end(general)
    previous = host._current_try_err_block()
    target = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    roots = ()
    stored = done
    word = None
    try:
        if isinstance(stmt.value, IntLit) and host._slot_call_in_place_operand(stmt.value):
            # A small int, no managed object, so its word needs no root.
            source = host._alloca_in_entry(_CSTR, name=host._fresh("augassign.word"))
            word = ir.Constant(_I64, (stmt.value.value << 1) | 1).inttoptr(_CSTR)
        elif host._slot_call_in_place_operand(stmt.value):
            source = host._slot_call_name_source(stmt.value)[0]
        else:
            source = host._emit_slot_call_operand(stmt.value, "accumulator.input")
            roots = (source,)
            stored = host.current_function.append_basic_block(name=host._fresh("augassign.stored"))
            host._try_err_block = host._slot_call_cleanup_block(roots, target)
            host._cpy_operand_cleanup_block = host._try_err_block
        if (names is None and op in host._INLINE_TAGGED_BINOPS
                and isinstance(stmt.target.ty, (DynType, IntType, BoolType))
                and isinstance(stmt.value.ty, (DynType, IntType, BoolType))):
            _emit_number_update(host, stmt, op, slot, source if word is None else None, stored)
        if word is not None:
            host.builder.store(word, source)
        result = host._new_slot_call_root("accumulator.replacement")
        host._try_err_block = host._slot_call_cleanup_block((result,) + roots, target)
        host._cpy_operand_cleanup_block = host._try_err_block
        host._slot_call_runtime_call(
            "py_obj_inplace_op", (slot, source), result_slot=result,
            suffix_args=(ir.Constant(_I64, _INPLACE_OP_CODES[op]),), span=stmt.span,
        )
        host._store_unpack_root_target(stmt.target, result, DynType(name="dyn"))
        if host.env[stmt.target.ident][0] is not slot:
            raise L1CodegenError("augmented assignment moved its local: " + stmt.target.ident)
        host._release_slot_call_roots((result,))
        host.builder.branch(stored)
        if roots:
            host.builder.position_at_end(stored)
            host._release_slot_call_roots(roots)
            host.builder.branch(done)
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy
    host.builder.position_at_end(done)


def _emit_rooted_name_augassign(host, stmt, op, declared):
    """Own both operands and replace the binding through the root protocol."""
    slot = _updated_local_slot(host, stmt, op)
    if slot is not None:
        _emit_local_augassign(host, stmt, op, slot)
        return
    code = _INPLACE_OP_CODES.get(op)
    combined = BinOp(span=stmt.span, ty=DynType(name="dyn"), op=op,
                     lhs=stmt.target, rhs=stmt.value)
    names = None if code is None else float_tree_leaves(host, combined)
    if code is None:
        result = host._emit_slot_call_operand(combined, "augassign.result")
        roots = [result]
    else:
        result = host._new_slot_call_root("augassign.result")
        roots = [result]
    previous = host._current_try_err_block()
    target = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    try:
        host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
        host._cpy_operand_cleanup_block = host._try_err_block
        if names is not None:
            slow = host.current_function.append_basic_block(name=host._fresh("augassign.float.slow"))
            float_join = host.current_function.append_basic_block(name=host._fresh("augassign.float.join"))
            emit_boxed_float_tree(host, combined, names, slow, result)
            host.builder.branch(float_join)
            host.builder.position_at_end(slow)
        if code is not None:
            for expr in (stmt.target, stmt.value):
                roots.append(host._emit_slot_call_operand(expr, "augassign.input"))
                host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
                host._cpy_operand_cleanup_block = host._try_err_block
            join = None
            if (op in host._INLINE_TAGGED_BINOPS and host.current_function is not None
                    and isinstance(stmt.target.ty, (DynType, IntType, BoolType))
                    and isinstance(stmt.value.ty, (DynType, IntType, BoolType))):
                # Two tagged ints whose result is again a tagged int need no
                # call: the immediate goes straight into the empty result
                # root, as in the rooted binary operation.
                slow = host.current_function.append_basic_block(name=host._fresh("augassign.slow"))
                join = host.current_function.append_basic_block(name=host._fresh("augassign.join"))
                fast_result = host._emit_tagged_int_fast_path(
                    op,
                    host.builder.load(roots[1], name=host._fresh("augassign.left")),
                    host.builder.load(roots[2], name=host._fresh("augassign.right")),
                    slow,
                )
                host.builder.store(fast_result, result)
                host._slot_call_note_published(result)
                host.builder.branch(join)
                host.builder.position_at_end(slow)
            host._slot_call_runtime_call(
                "py_obj_inplace_op", tuple(roots[1:]), result_slot=result,
                suffix_args=(ir.Constant(_I64, code),), span=stmt.span,
            )
            if join is not None:
                host.builder.branch(join)
                host.builder.position_at_end(join)
        if names is not None:
            # The float arm has no operands to release.
            host._release_slot_call_roots(tuple(roots[1:]))
            roots = [result]
            host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
            host._cpy_operand_cleanup_block = host._try_err_block
            host.builder.branch(float_join)
            host.builder.position_at_end(float_join)
        host._store_unpack_root_target(stmt.target, result, DynType(name="dyn"))
        host._release_slot_call_roots(tuple(roots))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy


def _assign_uses_owned_unpack(host, rhs):
    if (getattr(host, "_freestanding_module", False)
            or getattr(host, "_runtime_port_module", False)
            or host._expr_looks_cpython(rhs)
            or host._expr_returns_unsafe_raw_pointer(rhs)):
        return False
    function = host.current_function
    return function is None or not (
        function.name in getattr(host, "_manual_pointer_abi_functions", ())
        or function.name in getattr(host, "_c_abi_export_symbols", ())
    )


def _starred_target_index(host, target) -> int:
    """The position of the one ``*name`` among the targets, or -1."""
    found = -1
    for index, lhs in enumerate(target.elems):
        if host._is_starred_unpack_expr(lhs):
            if found >= 0:
                raise L1CodegenError("multiple starred expressions in assignment")
            found = index
    return found


def _emit_items_into_roots(host, source, items, span) -> None:
    """Every item of ``source`` to a root of its own, or the error."""
    status = host.builder.call(
        host.runtime["py_unpack_any_into_roots"],
        [host.builder.load(source, name=host._fresh("unpack.source.value")),
         host._source_slot_array(items, "unpack.roots"), ir.Constant(_I64, len(items))],
        name=host._fresh("unpack.status"),
    )
    for item in items:
        host._slot_call_note_published(item)
    host._emit_post_call_err_check(span, error_status=status)


def _emit_starred_items_unpack(host, stmt, star, source, items, roots, error) -> None:
    """CPython's UNPACK_EX of the source into ``items``, the starred one a list."""
    parts = host._new_slot_call_root("unpack.star.parts")
    roots.append(parts)
    host._iterator_install_cleanup(roots, error)
    host._slot_call_runtime_call(
        "py_obj_unpack_ex", (source,), result_slot=parts,
        suffix_args=(ir.Constant(_I64, star), ir.Constant(_I64, len(items) - star - 1)),
        span=stmt.span,
    )
    _emit_items_into_roots(host, parts, items, stmt.span)
    host._release_slot_call_roots((parts,))


def _unpack_local_names(host, target):
    """The targets when each is another local name of the function with an
    owned object root of its own, else None."""
    if host.current_func_def is None or not 1 <= len(target.elems) <= 8:
        return None
    names = [host._coerce_unpack_name_like(lhs) for lhs in target.elems]
    parameters = getattr(host, "_current_param_names", ())
    seen = set()
    for name in names:
        # The root of a parameter may hold a borrowed value that the name
        # keeps when the unpacking fails.
        if (not isinstance(name, Name) or name.ident in seen or name.ident in parameters
                or name.ident in host._current_global_names
                or name.ident in host._borrowed_gc_rooted_local_names
                or live_import_name_slot(host, name.ident) is not None):
            return None
        seen.add(name.ident)
        entry = host.env.get(name.ident)
        if entry is not None and host._is_valueclass_payload_type(entry[2]):
            return None
    if any(host._unpack_local_slot(name) is None for name in names):
        return None
    return names


def loop_unpack_names(host, stmt):
    """The target names of the loop ``stmt`` when its first statement unpacks
    the hidden item into locals by _emit_local_names_unpack, else None."""
    first = stmt.body[0] if stmt.body else None
    if (not isinstance(first, Assign) or len(first.targets) != 1
            or not isinstance(first.targets[0], (TupleExpr, ListExpr))
            or not isinstance(first.value, Name) or first.value.ident != stmt.target.ident
            or first.value.ident not in host._for_unpack_temporary_names
            or not _assign_uses_owned_unpack(host, first.value)):
        return None
    return _unpack_local_names(host, first.targets[0])


def unpack_root_arguments(host, names):
    """The addresses of the roots of ``names``, the mask of the roots that
    own their values now, and the flags that say so."""
    roots = host._alloca_in_entry(ir.ArrayType(_CSTR, len(names)), name=host._fresh("unpack.local.roots"))
    settled = 0
    asked = None
    flags = []
    for index, name in enumerate(names):
        slot = host.env[name.ident][0]
        host._ensure_local_gc_frame_root(name.ident, slot, _CSTR, allow_module=True)
        flag = host._ensure_owned_local_flag(name.ident, slot)
        flags.append(flag)
        if flag is ALWAYS_OWNED:
            settled |= 1 << index
        else:
            bit = host.builder.zext(cell_is_owned(host, flag, "unpack.local.owned"), _I64)
            if index:
                bit = host.builder.shl(bit, ir.Constant(_I64, index))
            asked = bit if asked is None else host.builder.or_(asked, bit)
        host.builder.store(
            host._as_gc_ptr(slot),
            host.builder.gep(roots, [ir.Constant(_I32, 0), ir.Constant(_I32, index)], inbounds=True),
        )
    owned = ir.Constant(_I64, settled)
    if asked is not None:
        owned = host.builder.or_(asked, owned) if settled else asked
    return host._as_gc_ptr(roots), owned, flags


def mark_unpacked(host, names, flags) -> None:
    """The roots of ``names`` own the values that the runtime stored."""
    for name, flag in zip(names, flags):
        note_owned_cell(host, flag)
        mark_local_bound(host, name.ident)


def _emit_local_names_unpack(host, stmt, target, names, source_root) -> None:
    """Unpack by one call that stores in the locals.

    The call gives every item its new owner before it changes a local, so it
    can read a source that stands in a local from there. The text form has
    its call answer 0 for a source that is no tuple or list, or has another
    length, with no local changed; the general unpacking then runs.
    """
    previous = host._current_try_err_block()
    saved_cpy = host._cpy_operand_cleanup_block
    source = source_root
    in_place = None
    try:
        if source_root is None and isinstance(stmt.value, Name):
            held = frame_operand_sources(host, (stmt.value,))
            if held is not None:
                in_place = source = held[0][0]
        if source is None:
            source = host._emit_slot_call_operand(stmt.value, "unpack.source")
            host._iterator_install_cleanup(
                (source,), previous if previous is not None else host._ensure_fn_err_exit())
        roots, owned, flags = unpack_root_arguments(host, names)
        in_one_call = host.builder._direct_indexed_no_text
        done = host.builder.call(
            host.runtime["py_unpack_names" if in_one_call else "py_unpack_into_roots"],
            [host.builder.load(source, name=host._fresh("unpack.local.source")),
             roots, ir.Constant(_I64, len(names)), owned],
            name=host._fresh("unpack.local.done"),
        )
        if in_one_call:
            host._emit_post_call_err_check(stmt.span, error_status=done)
            mark_unpacked(host, names, flags)
            if source_root is not None:
                host.builder.call(
                    host.runtime["pcc_gc_store_root"], [host._as_gc_ptr(source), ir.Constant(_CSTR, None)])
            elif in_place is None:
                host._release_slot_call_roots((source,))
            return
        fn = host.current_function
        stored = fn.append_basic_block(host._fresh("unpack.local.stored"))
        general = host._append_unlikely_block("unpack.local.general")
        join = fn.append_basic_block(host._fresh("unpack.local.join"))
        host.builder.cbranch(
            host.builder.icmp_signed("!=", done, ir.Constant(_I64, 0)), stored, general)
        host.builder.position_at_end(stored)
        mark_unpacked(host, names, flags)
        if source_root is not None:
            host.builder.call(
                host.runtime["pcc_gc_store_root"], [host._as_gc_ptr(source), ir.Constant(_CSTR, None)])
        host.builder.branch(join)
        host.builder.position_at_end(general)
        _emit_general_unpack(host, stmt, target, source if in_place is None else None)
        host.builder.branch(join)
        host.builder.position_at_end(join)
        if source_root is None and in_place is None:
            host._release_slot_call_roots((source,))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy


def _emit_live_import_sequence_unpack(host, stmt, target, source_root=None):
    names = _unpack_local_names(host, target)
    if names is None:
        _emit_general_unpack(host, stmt, target, source_root)
    else:
        _emit_local_names_unpack(host, stmt, target, names, source_root)


def _emit_general_unpack(host, stmt, target, source_root):
    """Validate one unpack boundary before publishing any of its targets.

    The runtime gives each item to a root of its own, or raises. A starred
    target takes the list of the items the others leave. ``source_root`` is
    the parent's root of the source, which the parent releases after an error.
    """
    previous = host._current_try_err_block()
    error = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    roots = []
    items = []
    count = len(target.elems)
    star = _starred_target_index(host, target)
    try:
        # Item frames outlive the source's frame. Clear an item's owner after
        # its store, then leave lexical frames in reverse order.
        for _index in range(count):
            item = host._new_slot_call_root("unpack.item")
            items.append(item)
            roots.append(item)
            host._iterator_install_cleanup(roots, error)
        source = source_root
        if source is None:
            source = host._emit_slot_call_operand(stmt.value, "unpack.source", later=())
            roots.append(source)
            host._iterator_install_cleanup(roots, error)
        if star >= 0:
            _emit_starred_items_unpack(host, stmt, star, source, items, roots, error)
        else:
            _emit_items_into_roots(host, source, items, stmt.span)
        # The items are out: nobody needs their container any more.
        if source_root is None:
            host._release_slot_call_roots((source,))
        else:
            host.builder.call(
                host.runtime["pcc_gc_store_root"], [host._as_gc_ptr(source), ir.Constant(_CSTR, None)])
        host._iterator_install_cleanup(items, error)
        element_types = _assign_tuple_elems(stmt.value.ty)
        for index, lhs in enumerate(target.elems):
            element_type = element_types[index] if len(element_types) == count else DynType(name="dyn")
            if star >= 0:
                element_type = DynType(name="dyn")
                if index == star:
                    lhs = lhs.args[0]
                    element_type = ListType(name="list", elem=element_type)
            host._store_unpack_root_target(lhs, items[index], element_type)
            if not operand_just_emptied(host, items[index]):
                host.builder.call(host.runtime["pcc_gc_store_root"], [host._as_gc_ptr(items[index]), ir.Constant(_CSTR, None)])
        if not host._gc_frames_unregistered():
            # Every item's cell is empty: this leaves their frames.
            host._release_slot_call_roots(tuple(items))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy


class AssignmentStatementLoweringMixin:
    def _literal_self_method_dispatch_entries(self, dict_expr: DictExpr):
        if not isinstance(dict_expr, DictExpr) or not dict_expr.pairs:
            return None
        receiver_class = self._self_receiver_class_name()
        current_class = getattr(self, "current_class", None)
        if receiver_class is None and current_class is not None:
            receiver_class = current_class.name
        if receiver_class is None or "self" not in self.env:
            return None

        entries = []
        seen_keys = set()
        for key_expr, value_expr in dict_expr.pairs:
            if not isinstance(key_expr, StrLit):
                return None
            if key_expr.value in seen_keys:
                return None
            seen_keys.add(key_expr.value)
            if not isinstance(value_expr, Attr):
                return None
            if not isinstance(value_expr.obj, Name) or value_expr.obj.ident != "self":
                return None
            method_info = self._resolve_method_mro(receiver_class, value_expr.name)
            if method_info is None or value_expr.name not in method_info.methods:
                return None
            if method_info.method_kinds.get(value_expr.name, "instance") != "instance":
                return None
            entries.append(
                (
                    key_expr.value,
                    method_info,
                    method_info.methods[value_expr.name],
                    value_expr.name,
                )
            )
        return tuple(entries)

    def _literal_dispatch_name_uses_are_call_only(self, name: str) -> bool:
        current_func = getattr(self, "current_func_def", None)
        body = getattr(current_func, "body", None)
        if body is None:
            return False

        seen_dispatch_call = False
        saw_bad_use = False

        def visit(node) -> None:
            nonlocal seen_dispatch_call, saw_bad_use
            if saw_bad_use or node is None:
                return
            if isinstance(node, Name):
                if node.ident == name:
                    saw_bad_use = True
                return
            if isinstance(node, Call):
                func = node.func
                if (
                    isinstance(func, Subscript)
                    and isinstance(func.obj, Name)
                    and func.obj.ident == name
                ):
                    seen_dispatch_call = True
                    visit(func.idx)
                    for arg in node.args:
                        visit(arg)
                    for _kw_name, kw_expr in node.kwargs:
                        visit(kw_expr)
                    return
            if isinstance(node, Assign):
                for target in node.targets:
                    if not (isinstance(target, Name) and target.ident == name):
                        visit(target)
                visit(node.value)
                return
            if isinstance(node, AugAssign):
                visit(node.target)
                visit(node.value)
                return
            if isinstance(node, (tuple, list)):
                for item in node:
                    visit(item)
                return
            for field_name in _assign_dataclass_field_names(node):
                if field_name in ("span", "ty", "annotation"):
                    continue
                visit(getattr(node, field_name))

        visit(body)
        return seen_dispatch_call and not saw_bad_use

    def _maybe_emit_virtual_literal_dispatch_assign(
        self,
        target: Name,
        value_expr: Expr,
        target_ty,
    ) -> bool:
        if not isinstance(value_expr, DictExpr):
            return False
        if self.env.get(target.ident) is not None:
            return False
        if self._literal_self_method_dispatch_entries(value_expr) is None:
            return False
        if not self._literal_dispatch_name_uses_are_call_only(target.ident):
            return False
        alloca = self._alloca_in_entry(
            _CSTR,
            name=f"{target.ident}.addr",
            init_null=True,
        )
        self.env[target.ident] = (alloca, _CSTR, target_ty)
        self.builder.store(ir.Constant(_CSTR, None), alloca)
        self._virtual_literal_dict_expr_bindings.add(target.ident)
        self._cpy_env_flags.pop(target.ident, None)
        self._weakref_env_flags.pop(target.ident, None)
        self._owned_local_names.discard(target.ident)
        self._owned_local_has_value.discard(target.ident)
        return True

    def _maybe_emit_valueclass_constructor_payload(
        self,
        target_ty,
        value_expr,
    ):
        if not self._is_valueclass_payload_type(target_ty):
            return None
        if not isinstance(value_expr, Call):
            return None
        if not isinstance(value_expr.func, Name):
            return None
        if not hasattr(self, "class_lowering"):
            return None
        if self._local_hides_class(value_expr.func.ident):
            return None
        class_name = self._resolve_class_alias(value_expr.func.ident)
        info = self.class_lowering.classes.get(class_name)
        if info is None or not bool(getattr(info, "valueclass", False)):
            return None
        payload_ty = self._valueclass_payload_ir_type(target_ty)
        if payload_ty is None:
            return None

        resolved_args = value_expr.args
        if value_expr.kwargs:
            init_fd = self.class_lowering._find_method_def(class_name, "__init__")
            if init_fd is None:
                mro_info = self._resolve_method_mro(class_name, "__init__")
                if mro_info is not None:
                    init_fd = self.class_lowering._find_method_def(
                        mro_info.name,
                        "__init__",
                    )
            if init_fd is None:
                return None
            resolved_args = tuple(
                self._resolve_call_kwargs(
                    value_expr.args,
                    value_expr.kwargs,
                    init_fd.args,
                    skip_self=True,
                )
            )

        fields = tuple(getattr(target_ty, "fields", ()))
        if len(resolved_args) != len(fields):
            return None

        payload_slot = self._new_owned_valueclass_payload(target_ty, "value." + class_name + ".constructor")
        roots = self._valueclass_payload_owned_roots(payload_slot)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cleanup = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block(roots, target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            zero = ir.Constant(ir.IntType(32), 0)
            for index, ((_field_name, field_ty), arg_expr) in enumerate(zip(fields, resolved_args)):
                field_ptr = self.builder.gep(payload_slot, [zero, ir.Constant(ir.IntType(32), index)],
                                             inbounds=True, name=self._fresh("value.constructor.field"))
                if self._is_valueclass_payload_type(field_ty):
                    nested = self._emit_valueclass_payload_expr(arg_expr, field_ty)
                    self._copy_valueclass_payload_fields(payload_slot, (index,), nested, field_ty)
                elif isinstance(field_ty, IntType):
                    self.builder.store(self._emit_expr_as_i64(arg_expr), field_ptr)
                elif isinstance(field_ty, FloatType):
                    raw = self._emit_expr(arg_expr)
                    self.builder.store(self._to_double(raw, arg_expr.ty), field_ptr)
                    self._gc_release_if_owned(raw, arg_expr)
                elif isinstance(field_ty, BoolType):
                    raw = self._emit_expr(arg_expr)
                    self.builder.store(self._truthy(raw, arg_expr.ty), field_ptr)
                    self._gc_release_if_owned(raw, arg_expr)
                elif isinstance(field_ty, RawPointerType):
                    raw = self._emit_expr(arg_expr)
                    self.builder.store(self._coerce(raw, arg_expr.ty, field_ty, arg_expr), field_ptr)
                else:
                    source = self._emit_slot_call_operand(arg_expr, "value.constructor.field")
                    destination = self._slot_call_valueclass_field_source(payload_slot, (index,), False)[0]
                    field_error = self._try_err_block
                    field_cleanup = self._cpy_operand_cleanup_block
                    self._try_err_block = self._slot_call_cleanup_block((source,), field_error)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    status = self._emit_root_slot_move(
                        destination,
                        source,
                    )
                    self._slot_call_check_status(status, "valueclass constructor field move", arg_expr.span)
                    self._slot_call_note_published(destination)
                    self._release_slot_call_roots((source,))
                    self._try_err_block = field_error
                    self._cpy_operand_cleanup_block = field_cleanup
            return self._load_valueclass_payload(payload_slot, target_ty)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cleanup

    def _release_unboxed_source(self, source, value, expr) -> None:
        """End an object made only for the scalar that a slot now holds.

        ``x: i64 = i64(y)`` makes an exact int and stores its machine value;
        no slot owns the object, so its reference is released here.
        """
        if (isinstance(source.type, ir.PointerType)
                and isinstance(value.type, (ir.IntType, ir.FloatType, ir.DoubleType))):
            self._gc_release_if_owned(source, expr)

    def _emit_assign(self, stmt: Assign) -> None:
        from pcc.frontends.python.codegen.local_bound_lowering import mark_bound_target
        if not stmt.has_value:
            # ``receiver.attr: T`` and ``receiver[key]: T`` evaluate the
            # receiver/key, but never load or store the annotated location.
            for target in stmt.targets:
                if isinstance(target, (Attr, Subscript)):
                    self._emit_expr_stmt(ExprStmt(stmt.span, target.obj))
                if isinstance(target, Subscript):
                    if isinstance(target.idx, Slice):
                        for part in (target.idx.lo, target.idx.hi, target.idx.step):
                            if part is not None:
                                self._emit_expr_stmt(ExprStmt(stmt.span, part))
                    else:
                        self._emit_expr_stmt(ExprStmt(stmt.span, target.idx))
            return
        reject_raw_helper_result_for_managed_target(self, stmt)
        unpack_name = ""
        if (
            _assign_is_name(stmt.value)
            and stmt.value.ident in self._for_unpack_temporary_names
            and stmt.value.ident in getattr(self, "_owned_local_names", set())
        ):
            unpack_name = stmt.value.ident
        if unpack_name:
            self._emit_for_unpack_assign(stmt, unpack_name)
        else:
            self._emit_assign_unchecked(stmt)
        for target in stmt.targets:
            mark_bound_target(self, target)

    def _emit_for_unpack_assign(self, stmt: Assign, name: str) -> None:
        """End a normalized loop item's ownership after its unpack.

        Keep the registered slot and flag for the next iteration. Both a
        successful unpack and an exception caught outside the loop must drop
        this compiler-only reference before user code continues.
        """
        slot = self.env[name]
        outer_err = getattr(self, "_try_err_block", None)
        error_bb = self.current_function.append_basic_block(
            name=self._fresh("for.unpack.error")
        )
        done_bb = self.current_function.append_basic_block(
            name=self._fresh("for.unpack.done")
        )
        self._try_err_block = error_bb
        self._emit_assign_unchecked(stmt)
        self._try_err_block = outer_err
        if not self._builder_block_is_terminated():
            self._emit_release_owned_local_if_flagged(name, slot[0])
            self.builder.branch(done_bb)
        self.builder.position_at_end(error_bb)
        # Disposing the tuple can invoke a weakref callback or finalizer,
        # whose unraisable boundary clears TLS. Keep the selecting exception
        # in the existing rooted owner protocol while that cleanup runs.
        pending = self.builder.call(
            self.runtime["py_current_exception"],
            [],
            name=self._fresh("for.unpack.exception"),
        )
        exception_slot = self._exception_selection_owner_slot(
            pending, "for.unpack.exception"
        )
        self.builder.call(self.runtime["py_clear_exception"], [])
        self._emit_release_owned_local_if_flagged(name, slot[0])
        self.builder.call(self.runtime["py_clear_exception"], [])
        pending = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), self._as_gc_ptr(exception_slot)],
            name=self._fresh("for.unpack.exception.restore"),
        )
        self.builder.call(self.runtime["py_raise"], [pending])
        self._clear_exception_selection_owner_slot(exception_slot)
        self.builder.branch(
            outer_err if outer_err is not None else self._ensure_fn_err_exit()
        )
        self.builder.position_at_end(done_bb)

    def _emit_chained_assign(self, stmt: Assign) -> None:
        """Evaluate the RHS once, then evaluate and store each target in order."""
        if not stmt.targets:
            raise L1CodegenError("assignment requires at least one target")
        value_type = stmt.value.ty
        raw = (
            getattr(self, "_freestanding_module", False)
            or getattr(self, "_runtime_port_module", False)
            or self._expr_returns_unsafe_raw_pointer(stmt.value)
            or self._is_valueclass_payload_type(value_type)
            or isinstance(value_type, IntType) and value_type.name != "int"
            or self._expr_looks_cpython(stmt.value)
        )
        if raw:
            # Keep explicit machine/payload projections in their existing
            # assignment producer. Its target tree visits the right child
            # first, so build it from the last destination back to the first.
            function = Name(span=stmt.span, ty=DynType(name="dyn"), ident="_walrus")
            targets = stmt.targets[0]
            for target in stmt.targets[1:]:
                targets = Call(span=stmt.span, ty=value_type, func=function,
                               args=(target, targets), kwargs=())
            expression = Call(span=stmt.span, ty=value_type, func=function,
                              args=(targets, stmt.value), kwargs=())
            self._emit_expr_stmt(ExprStmt(span=stmt.span, expr=expression))
            return
        root = self._emit_slot_call_operand(stmt.value, "assignment.chain")
        ident = self._fresh("pcc.assignment.chain")
        source = Name(span=stmt.value.span, ty=DynType(name="dyn"), ident=ident)
        self.env[ident] = (root, _CSTR, source.ty)
        # This is a read-only alias. The root itself owns the value; every
        # destination obtains its own reference through ordinary assignment.
        self._borrowed_gc_rooted_local_names.add(ident)
        class_object = self._class_object_hint_for_expr(stmt.value)
        if class_object is not None:
            self.env_class_object_hint[ident] = class_object
        else:
            hint = self._class_hint_for_expr(stmt.value)
            if hint is not None:
                self.env_class_hint[ident] = hint
        previous = self._current_try_err_block()
        error = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block((root,), error)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            for target in stmt.targets:
                self._emit_stmt(Assign(span=stmt.span, targets=(target,), value=source,
                                       annotation=stmt.annotation))
            if not self._builder_block_is_terminated():
                self._release_slot_call_roots((root,))
        finally:
            self.env.pop(ident, None)
            self._borrowed_gc_rooted_local_names.discard(ident)
            self.env_class_hint.pop(ident, None)
            self.env_class_object_hint.pop(ident, None)
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _assignment_binds_only_once(self, ident: str) -> bool:
        """Whether the assignment being lowered is the only statement of its
        scope that binds ``ident``: only then is a compile-time alias of the
        assigned value sound."""
        return self._scope_binding_count(ident) <= 1

    def _scope_binding_count(self, ident: str) -> int:
        """How many statements bind ``ident`` in the scope that owns it."""
        from pcc.frontends.python.pipeline_exports import scope_binding_counts

        current = self.current_func_def
        if current is None or ident in self._current_global_names:
            if hasattr(self, "class_lowering"):
                counts = self.class_lowering.module_binding_counts()
            else:
                counts = scope_binding_counts(self.ast_module.body)
            return counts.get(ident, 0)
        params = [arg.name for arg in current.args]
        return scope_binding_counts(current.body, params, False).get(ident, 0)

    def _emit_assign_unchecked(self, stmt: Assign) -> None:
        """Lower ``stmt``; a store or unpack that fails is located at its
        target, as CPython locates STORE_* and UNPACK_* (the value's own
        expressions carry their spans)."""
        if len(stmt.targets) != 1:
            return self._emit_chained_assign(stmt)
        previous_span = self.module.source_span
        span = getattr(stmt.targets[0], "span", None)
        if span is not None and not isinstance(stmt.targets[0], Name):
            self.module.source_span = span
        try:
            return self._emit_assign_unchecked_lowered(stmt)
        finally:
            self.module.source_span = previous_span

    def _emit_assign_unchecked_lowered(self, stmt: Assign) -> None:
        target = stmt.targets[0]

        if len(self._generator_ctx_stack) > 0:
            sentinel = self._yield_sentinel_call(stmt.value)
            if sentinel is not None:
                kind, call = sentinel
                if kind == "yield":
                    sent = self._emit_generator_yield_expr(call)
                else:
                    sent = self._emit_generator_yield_from_expr(call)
                self._store_unpack_target(target, sent, DynType(name="dyn"), True)
                return

        if emit_local_str_append(self, stmt):
            return
        if _emit_float_place_assignment(self, stmt, target, stmt.value, self._emit_assign_unchecked_lowered):
            return

        # Tuple-unpacking assignment: ``a, b = x, y`` where the RHS is a
        # matching TupleExpr literal. Lower to a sequence of plain
        # assignments; Python semantics require that the whole RHS be
        # evaluated before any LHS is bound, which we mimic by emitting
        # every RHS into an SSA value first and only then storing.
        if _assign_is_tuple_or_list_expr(target):
            return self._emit_tuple_unpack_assign(stmt, target)

        # Subscript target: ``lst[i] = v`` / ``d[k] = v``.
        if _assign_is_subscript(target):
            # ``os.environ[key] = value`` store hook (native_os.py):
            # CPython mapping semantics via py_os_environ_setitem.
            if self._emit_native_os_environ_setitem_store(target, stmt.value):
                return
            if isinstance(target.obj, Name):
                tracked_dict = self._literal_dict_expr_bindings.get(target.obj.ident)
                if tracked_dict is not None and isinstance(target.idx, StrLit):
                    updated_dict = _assign_update_dict_literal_pair(
                        tracked_dict,
                        target.idx,
                        stmt.value,
                    )
                    for tracked_name, tracked_value in tuple(
                        self._literal_dict_expr_bindings.items()
                    ):
                        if tracked_value == tracked_dict:
                            self._literal_dict_expr_bindings[tracked_name] = (
                                updated_dict
                            )
                elif target.obj.ident in self._literal_dict_expr_bindings:
                    self._literal_dict_expr_bindings = {}
                self._virtual_literal_dict_expr_bindings.discard(
                    target.obj.ident
                )
            self._emit_subscript_store(target, stmt.value)
            return

        # Attribute target: currently only ``self.<attr> = value`` inside
        # a method body. Delegates to the class lowering helper which
        # uses the per-class field layout when known and falls back to
        # ``py_obj_setattr`` otherwise.
        if _assign_is_attr(target):
            self._emit_attr_store(target, stmt.value)
            return

        if not _assign_is_name(target):
            raise NotImplementedError(
                f"Layer 1/2 assignment target must be Name or Subscript; got "
                f"{type(target).__name__}"
            )
        literal_dict_expr = None
        if isinstance(stmt.value, DictExpr):
            literal_dict_expr = stmt.value
        elif isinstance(stmt.value, Name):
            literal_dict_expr = self._literal_dict_expr_bindings.get(stmt.value.ident)
        self._literal_dict_expr_bindings.pop(target.ident, None)
        self._virtual_literal_dict_expr_bindings.discard(
            target.ident
        )
        if literal_dict_expr is not None:
            self._literal_dict_expr_bindings[target.ident] = literal_dict_expr

        if self._maybe_emit_discard_assignment(target, stmt.value):
            return

        # ``my_fn = extern("symbol", ...)`` — pcc.extern scaffold
        # declaration. No runtime IR emitted; just record the decl.
        if self._maybe_register_extern_assign(stmt):
            # The local scan reserved a slot before seeing the declaration.
            # It will never receive an object and must not shadow this C call.
            self.env.pop(target.ident, None)
            return

        imported_native_module = self._native_literal_dunder_import_module(
            stmt.value
        )
        if imported_native_module is not None:
            if self._is_native_builtin_dynamic_module(imported_native_module):
                self._register_native_builtin_module_alias(
                    target.ident,
                    imported_native_module,
                )
                self._clear_native_module_object_alias(target.ident)
            else:
                self._register_native_module_object_alias(
                    target.ident,
                    imported_native_module,
                )
                self._clear_native_builtin_module_alias(target.ident)
            self._clear_native_builtin_value_alias(target.ident)
            self.env.pop(target.ident, None)
            self.env_class_hint.pop(target.ident, None)
            self.env_class_object_hint.pop(target.ident, None)
            self._cpy_env_flags.pop(target.ident, None)
            self._weakref_env_flags.pop(target.ident, None)
            return
        self._clear_native_module_object_alias(target.ident)
        self._clear_native_builtin_module_alias(target.ident)

        builtin_alias_kind = self._native_builtin_value_kind_for_expr(stmt.value)
        if builtin_alias_kind is not None and not self._assignment_binds_only_once(target.ident):
            # Another binding (a second branch, an import, a handler's
            # fallback) can hold a different value when a later read runs,
            # so the name stays an ordinary variable.
            builtin_alias_kind = None
        if (builtin_alias_kind is not None and builtin_alias_kind.startswith("builtins.")
                and self.current_func_def is not None and target.ident not in self._current_global_names):
            # The aliases are the module's: another function that reads its
            # global of this name would get the class as well.
            builtin_alias_kind = None
        if builtin_alias_kind is not None:
            self._register_native_builtin_value_alias(
                target.ident,
                builtin_alias_kind,
            )
            self.env.pop(target.ident, None)
            self.env_class_hint.pop(target.ident, None)
            self.env_class_object_hint.pop(target.ident, None)
            self._cpy_env_flags.pop(target.ident, None)
            self._weakref_env_flags.pop(target.ident, None)
            module_global_alias = target.ident in self._module_globals and (
                self.current_func_def is None
                or target.ident in self._current_global_names
            )
            if not module_global_alias:
                return
            # A module-level alias is both useful compiler metadata and a real
            # Python binding.  Falling out of this branch materializes and
            # publishes the builtin object below.  Returning here left the
            # corresponding ``.modvar`` null, so a sibling's
            # ``from mod import alias`` raised AttributeError even though the
            # assignment had executed (for example ``binary_type = bytes``).
        else:
            self._clear_native_builtin_value_alias(target.ident)

        if not hasattr(self, "_ir_builder_env_flags"):
            self._ir_builder_env_flags = {}
        if isinstance(stmt.value, Name):
            kind = self._scaffold_local_kind(stmt.value.ident)
        elif isinstance(stmt.value, Attr):
            kind = self._scaffold_field_receiver_kind(stmt.value)
        else:
            kind = self._scaffold_result_class_for_call(stmt.value)
        if kind:
            self._ir_builder_env_flags[target.ident] = kind
        else:
            self._ir_builder_env_flags.pop(target.ident, None)

        # Track class hint for ``p = MyClass(args)`` so that ``p.method()``
        # can dispatch to ``MyClass``'s method even when type inference
        # labels ``p`` as ``DynType``.
        if isinstance(stmt.value, Call) and isinstance(stmt.value.func, Name):
            callee = stmt.value.func.ident
            if (
                hasattr(self, "class_lowering")
                and callee in self.class_lowering.classes
            ):
                self.env_class_hint[target.ident] = callee
            else:
                self.env_class_hint.pop(target.ident, None)
        elif isinstance(target.ty, ClassType):
            hint = self._ensure_class_type_registered(target.ty)
            if hint is not None:
                self.env_class_hint[target.ident] = hint
            else:
                self.env_class_hint.pop(target.ident, None)
        else:
            # Any other RHS invalidates the class hint.
            self.env_class_hint.pop(target.ident, None)
        class_object_hint = None
        if hasattr(self, "class_lowering"):
            class_object_hint = self._class_object_hint_for_expr(stmt.value)
        if class_object_hint is not None:
            # A rebound class statement publishes the class under its
            # original name. Calling it constructs an instance. Only the
            # instance can use the class's __call__ method as its target.
            self.env_class_hint.pop(target.ident, None)
            self.env_class_object_hint[target.ident] = class_object_hint
        else:
            self.env_class_object_hint.pop(target.ident, None)
        list_elem_hint = self._list_elem_class_hint_for_expr(stmt.value)
        if list_elem_hint is not None:
            self.env_list_elem_class_hint[target.ident] = list_elem_hint
        else:
            self.env_list_elem_class_hint.pop(target.ident, None)
        target_ty_for_hints = (
            assignment_storage_annotation(stmt.annotation, stmt.value, stmt.has_value)
            if stmt.annotation is not None else target.ty
        )
        threading_elem_kind = self._threading_list_elem_kind_for_type(
            target_ty_for_hints
        ) or self._threading_list_elem_kind_for_expr(stmt.value)
        if threading_elem_kind is not None:
            self._threading_list_elem_flags[target.ident] = threading_elem_kind
        else:
            self._threading_list_elem_flags.pop(target.ident, None)
        threading_kind = self._threading_constructor_kind_for_expr(stmt.value)
        if threading_kind is not None:
            self._threading_env_flags[target.ident] = threading_kind
        else:
            self._threading_env_flags.pop(target.ident, None)
        weakref_kind = self._weakref_constructor_kind_for_expr(stmt.value)
        if weakref_kind is not None:
            self._weakref_env_flags[target.ident] = True
        else:
            self._weakref_env_flags.pop(target.ident, None)

        target_ty = assignment_storage_annotation(stmt.annotation, stmt.value, stmt.has_value) if stmt.annotation is not None else target.ty
        # A later assignment can lose its concrete inferred type while the
        # binding still uses a valueclass aggregate. Select that actual slot's
        # projection before any RHS preparation, including scalar boxing, so
        # the producer is evaluated once into the required rooted boundary.
        global_slot = self._module_globals.get(target.ident)
        if global_slot is not None and (
            self.current_func_def is None
            or target.ident in self._current_global_names
        ):
            if (isinstance(global_slot[0].value_type, ir.LiteralStructType)
                    and self._is_valueclass_payload_type(global_slot[1])):
                target_ty = global_slot[1]
        else:
            existing_slot = self.env.get(target.ident)
            if (existing_slot is not None
                    and isinstance(existing_slot[1], ir.LiteralStructType)
                    and self._is_valueclass_payload_type(existing_slot[2])):
                target_ty = existing_slot[2]
        if self._maybe_emit_virtual_literal_dispatch_assign(
            target,
            stmt.value,
            target_ty,
        ):
            return
        if _emit_float_assignment(self, stmt, target):
            return
        forced_exact_int_target = (
            isinstance(target_ty, IntType) and target_ty.name == "int"
        ) and bool(
            self._exact_int_env_flags.get(target.ident, False)
            or target.ident
            in getattr(self, "_planned_exact_int_local_names", set())
        )
        boxed_int_target = (
            isinstance(target_ty, IntType) and target_ty.name == "int"
        ) and (
            self._int_exprs_are_boxed() or forced_exact_int_target
        )
        exact_int_value = None
        if boxed_int_target and isinstance(stmt.value.ty, (IntType, BoolType)):
            exact_int_value = self._emit_exact_int_operand_object(stmt.value)
        elif boxed_int_target and self._is_walrus_sentinel(stmt.value):
            # Chained assignment is lifted as ``outer = _walrus(inner, rhs)``
            # and the sentinel itself is Dyn-typed.  Its real RHS still needs
            # the exact projection, while evaluating the sentinel performs
            # the hidden target stores exactly once.
            exact_int_value = self._emit_walrus(stmt.value)
        elif isinstance(
            target_ty, IntType
        ) and self._int_expr_needs_exact_object_boundary(stmt.value):
            exact_int_value = self._maybe_emit_exact_int_object(stmt.value)
        valueclass_target_ty = target_ty
        if not self._is_valueclass_payload_type(
            valueclass_target_ty
        ) and self._is_valueclass_payload_type(stmt.value.ty):
            valueclass_target_ty = stmt.value.ty
        # Only a source-annotated local valueclass assignment requests the
        # guarded native-result join. Inferred valueclass intermediates
        # (including object slots and object returns) retain the old boxed
        # import route. The intent is scoped to this exact RHS identity.
        payload_sinks = getattr(self, "_slot_call_payload_sinks", None)
        explicit_payload_result = (
            payload_sinks is not None
            and self.current_func_def is not None
            and isinstance(target, Name)
            and target.ident not in self._current_global_names
            and stmt.has_value
            and isinstance(stmt.value, Call)
            and isinstance(stmt.annotation, ClassType)
            and isinstance(target_ty, ClassType)
            and stmt.annotation.valueclass
            and target_ty.valueclass
            and stmt.annotation.module == target_ty.module
            and stmt.annotation.name == target_ty.name
            and stmt.annotation.fields == target_ty.fields
            and self._is_valueclass_payload_type(target_ty)
        )
        if explicit_payload_result:
            payload_sinks.append((stmt.value, target_ty))
        try:
            valueclass_payload = self._emit_valueclass_payload_expr(stmt.value, valueclass_target_ty)
        finally:
            if explicit_payload_result:
                payload_sinks.pop()
        if valueclass_payload is not None:
            value = valueclass_payload
            local_target_ty = valueclass_target_ty
        elif exact_int_value is not None:
            value = exact_int_value
            local_target_ty = target_ty
        elif isinstance(target_ty, FuncType) and isinstance(stmt.value.ty, FuncType):
            value = self._emit_expr_with_native_callable_values(stmt.value)
            local_target_ty = target_ty
        elif (
            self._is_object(target_ty)
            and isinstance(stmt.value, IfExpr)
            and self._is_valueclass_payload_type(stmt.value.ty)
        ):
            value = self._emit_expr_as_pcc_object(stmt.value)
            local_target_ty = target_ty
        elif self._is_object(target_ty) and isinstance(stmt.value, BoolExpr):
            value = self._emit_expr_as_pcc_object(stmt.value)
            local_target_ty = target_ty
        elif self._is_object(target_ty) and isinstance(stmt.value.ty, IntType):
            # Select the Python integer object before scalar lowering can
            # discard an out-of-lane value (notably int(object) / int(str)).
            # Keep the ordinary object-local ownership path: the producer's
            # ledger distinguishes new results from borrowed integer objects.
            value = self._emit_expr_as_pcc_object(stmt.value)
            local_target_ty = target_ty
        else:
            value = self._emit_expr(stmt.value)
            local_target_ty = target_ty

        if (
            value in self._cpy_values
            and self.current_func_def is not None
            and target.ident not in self._current_global_names
        ):
            lambda_reads = []
            _names_read_in_lambdas(self.current_func_def.body, (), False, lambda_reads)
            if target.ident in lambda_reads:
                # A lambda copies a local bound once when it is created
                # (hoist_boxing.definitely_bound_capture_locals) and keeps
                # only native values. Bridge the foreign result here, as the
                # cell store of a boxed local does, and dispose of its
                # CPython reference: the local then holds a native owner.
                value = self._emit_value_as_pcc_object_or_bridge(
                    value, stmt.value.ty, "lambda.capture.bridge",
                )
                self._note_owned_object_value(value)
        rhs_native_file_is_owned = value in self._native_file_values
        rhs_fileinput = value in getattr(self, "_native_fileinput_values", ())
        if (rhs_native_file_is_owned or rhs_fileinput
                or self._native_file_env_flags or self._native_fileinput_env_flags):
            key = (self.current_function.name, target.ident)
            if rhs_native_file_is_owned:
                self._native_file_env_flags[key] = True
            else:
                self._native_file_env_flags.pop(key, None)
            if rhs_fileinput:
                self._native_fileinput_env_flags[key] = True
            else:
                self._native_fileinput_env_flags.pop(key, None)

        # Track "this local holds a CPython PyObject*" so subsequent
        # loads of the variable keep the tag, letting _to_int64 /
        # print / compare dispatch via the libpython helpers.
        if value in self._cpy_values:
            self._cpy_env_flags[target.ident] = True
        else:
            self._cpy_env_flags.pop(target.ident, None)

        # If this is a module-level global (seeded in the first pass),
        # write into the module variable and skip the local alloca
        # path. Guard on being inside the synthetic ``main`` body —
        # user-defined functions may still shadow with a local of the
        # same name, which is what the env fallback below handles.
        module_globals = self._module_globals
        if (
            self.current_func_def is not None
            and target.ident in self._current_global_names
        ):
            target_ty = assignment_storage_annotation(stmt.annotation, stmt.value, stmt.has_value) if stmt.annotation is not None else target.ty
            self._ensure_module_global_name(target.ident, target_ty)
        if target.ident in module_globals and (
            self.current_func_def is None or target.ident in self._current_global_names
        ):
            gv, declared_ty = module_globals[target.ident]
            boxed_module_int = (
                isinstance(declared_ty, IntType)
                and isinstance(gv.value_type, ir.PointerType)
            )
            stored = value
            if boxed_module_int:
                if not isinstance(value.type, ir.PointerType):
                    value = marshal.marshal_to_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        value,
                        stmt.value.ty,
                    )
            else:
                value = self._coerce(value, stmt.value.ty, declared_ty, stmt.value)
                self._release_unboxed_source(stored, value, stmt.value)
            self._note_scalar_box(stored, value)
            if value in self._cpy_values:
                self._cpy_module_flags[target.ident] = True
                is_cpy_value = True
            else:
                self._cpy_module_flags.pop(target.ident, None)
                is_cpy_value = False
            value_is_owned = exact_int_value is not None or self._owned_release_needed(
                value,
                stmt.value,
            )
            self._store_module_global_root_value(
                gv,
                value,
                declared_ty=declared_ty,
                value_is_owned=False,
                is_cpy_value=is_cpy_value,
                raw_pointer=self._expr_returns_unsafe_raw_pointer(stmt.value),
            )
            self._publish_module_global_assignment(
                target.ident,
                value,
                declared_ty,
                is_cpy_value=is_cpy_value,
                value_is_owned=value_is_owned,
            )
            return

        slot = self.env.get(target.ident)
        if slot is None:
            # First assignment — allocate.
            if not (
                self._is_scalar(local_target_ty)
                or self._is_object(local_target_ty)
                or self._is_valueclass_payload_type(local_target_ty)
            ):
                raise NotImplementedError(
                    f"Layer 1/2 cannot allocate variable "
                    f"{target.ident!r} of type {type(local_target_ty).__name__}"
                )
            ir_ty = (
                _CSTR
                if (boxed_int_target or exact_int_value is not None)
                else self._local_slot_ir_type(target.ident, local_target_ty)
            )
            init_null = isinstance(ir_ty, ir.PointerType) and self._ir_type_matches(
                ir_ty, _CSTR
            )
            alloca = self._alloca_in_entry(
                ir_ty,
                name=f"{target.ident}.addr",
                init_null=init_null,
            )
            self.env[target.ident] = (
                alloca,
                ir_ty,
                self._local_slot_decl_type(target.ident, local_target_ty),
            )
            slot = self.env[target.ident]

        alloca, ir_ty, declared_ty = slot
        target_storage_ty = (
            _CSTR
            if (boxed_int_target or exact_int_value is not None)
            else self._local_slot_ir_type(target.ident, local_target_ty)
        )
        if (
            forced_exact_int_target
            and isinstance(ir_ty, ir.PointerType)
            and self._ir_type_matches(ir_ty, _CSTR)
        ):
            # A planned local can temporarily carry a Dyn/object for-target
            # binding and later return to its exact-int projection.  Keep the
            # entry-allocated pointer slot, but restore the semantic type now;
            # otherwise the assignment stores a valid PyInt* while subsequent
            # Name loads still follow the Dyn path and the exact-int flag that
            # the loop cleared is never re-established.
            declared_ty = local_target_ty
            self.env[target.ident] = (alloca, ir_ty, declared_ty)
        if (
            not (boxed_int_target or exact_int_value is not None)
            and self._ir_type_matches(ir_ty, target_storage_ty)
            and _assign_type_name(declared_ty) != _assign_type_name(local_target_ty)
        ):
            # Python locals are rebindable. When the storage ABI stays the
            # same PyObject* shape, keep the existing alloca but update the
            # codegen type so later loads/augassigns use the current inferred
            # type instead of the first assignment's type. A planned mixed
            # local keeps its authoritative object-storage semantic type.
            declared_ty = self._local_slot_decl_type(target.ident, local_target_ty)
            self.env[target.ident] = (alloca, ir_ty, declared_ty)
        if (
            (boxed_int_target or exact_int_value is not None)
            and not self._ir_type_matches(ir_ty, _CSTR)
            and exact_int_value is not None
        ):
            declared_ty = local_target_ty
            alloca = self._alloca_in_entry(
                _CSTR,
                name=f"{target.ident}.obj.addr",
                init_null=True,
            )
            self.env[target.ident] = (alloca, _CSTR, declared_ty)
            ir_ty = _CSTR
        if isinstance(declared_ty, IntType) and isinstance(ir_ty, ir.PointerType):
            if not isinstance(value.type, ir.PointerType):
                value = self._note_scalar_box(value, marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    value,
                    stmt.value.ty,
                ))
            self._exact_int_env_flags[target.ident] = True
        elif (
            (target.ident in getattr(self, "_planned_object_local_names", set())
             # An explicitly object-typed local may already have an owning
             # frame-map slot without being a mixed-type planner local. The
             # native float box is NEW here, not a borrowed coerced object.
             or (isinstance(stmt.value.ty, FloatType)
                 and not isinstance(value.type, ir.PointerType)
                 and is_preplanned_owned_local(self, target.ident, alloca)))
            and isinstance(ir_ty, ir.PointerType)
            and self._ir_type_matches(ir_ty, _CSTR)
        ):
            self._exact_int_env_flags.pop(target.ident, None)
            if not isinstance(value.type, ir.PointerType):
                # The planner selected an object slot, so scalar boxing is a
                # real object producer even though the RHS still has its
                # float/bool semantic type. Publish that owner before old-local
                # cleanup can collect, then move it into the registered local.
                output = self._new_slot_call_root(target.ident + ".scalar.box")
                previous = self._current_try_err_block()
                error = previous if previous is not None else self._ensure_fn_err_exit()
                saved_cpy = self._cpy_operand_cleanup_block
                self._try_err_block = self._slot_call_cleanup_block((output,), error)
                self._cpy_operand_cleanup_block = self._try_err_block
                try:
                    value = marshal.marshal_to_object(
                        self.builder, self.module, self.runtime, value, stmt.value.ty,
                    )
                    self._publish_slot_call_owned(output, value, label="local scalar box")
                    # A successful lease does not establish that allocation
                    # succeeded. Preserve the previous binding on boxing error.
                    self._emit_post_call_err_check(stmt.span)
                    current = self.builder.load(output, name=self._fresh("local.scalar.current"))
                    failed = self.builder.icmp_unsigned("==", current, ir.Constant(_CSTR, None))
                    error_bb = self.current_function.append_basic_block(self._fresh("local.scalar.error"))
                    ready_bb = self.current_function.append_basic_block(self._fresh("local.scalar.ready"))
                    self.builder.cbranch(failed, error_bb, ready_bb)
                    self.builder.position_at_end(error_bb)
                    self._emit_builtin_exception_and_branch(
                        "MemoryError", "out of memory boxing local scalar", stmt.span,
                    )
                    self.builder.position_at_end(ready_bb)
                    self._ensure_owned_local_gc_root(target.ident, alloca, ir_ty)
                    status = move_owner_to_name(
                        self, target.ident, alloca, output, target.ident + ".scalar.move",
                    )
                    self._owned_local_names.add(target.ident)
                    self._owned_local_has_value.add(target.ident)
                    flag = self._ensure_owned_local_flag(target.ident, alloca)
                    note_owned_cell(self, flag)
                    self._slot_call_check_status(status, "local scalar owner move", stmt.span)
                    self._release_slot_call_roots((output,))
                finally:
                    self._try_err_block = previous
                    self._cpy_operand_cleanup_block = saved_cpy
                return
        else:
            if not forced_exact_int_target:
                self._exact_int_env_flags.pop(target.ident, None)
            source = value
            value = self._note_scalar_box(source, self._coerce(value, stmt.value.ty, declared_ty, stmt.value))
            self._release_unboxed_source(source, value, stmt.value)
        rhs_local_copy_is_owned = False
        exact_int_name_source_is_borrowed = False
        if exact_int_value is not None and isinstance(stmt.value, Name):
            source_slot = self.env.get(stmt.value.ident)
            exact_int_name_source_is_borrowed = bool(
                source_slot is not None
                and isinstance(source_slot[1], ir.PointerType)
            )
            if not exact_int_name_source_is_borrowed:
                module_global = self._module_globals.get(stmt.value.ident)
                if module_global is not None:
                    global_storage_ty = getattr(
                        module_global[0],
                        "value_type",
                        None,
                    )
                    exact_int_name_source_is_borrowed = isinstance(
                        global_storage_ty,
                        ir.PointerType,
                    )
        exact_int_name_copy = (
            exact_int_value is not None
            and isinstance(stmt.value, Name)
            and exact_int_name_source_is_borrowed
            and isinstance(value.type, ir.PointerType)
            and value not in self._cpy_values
        )
        operand_root_name_copy = False
        if isinstance(stmt.value, Name):
            source_slot = self.env.get(stmt.value.ident)
            operand_root_name_copy = (
                source_slot is not None and self._slot_call_root_is_registered(source_slot[0])
                or self._slot_call_root_is_registered(alloca)
            )
        if (
            isinstance(stmt.value, Name)
            and (
                stmt.value.ident in getattr(self, "_owned_local_names", set())
                or stmt.value.ident in self._except_binding_names
                or exact_int_name_copy
                or operand_root_name_copy
            )
            and isinstance(value.type, ir.PointerType)
            and self._ir_type_matches(ir_ty, _CSTR)
            and value not in self._cpy_values
        ):
            # `except ... as e` stores a retained handler exception but does
            # not register `e` as a normal owned local because handler cleanup
            # releases it at block exit. A surviving copy (`saved = e`) must
            # take its own ref and then use the normal owned-local root path.
            # An operand-root alias also loads a borrowed reference whose
            # temporary owner will be retired, and assignment into an owning
            # operand root must itself acquire a reference to a named source.
            value = self._gc_retain(
                value,
                name=self._fresh(target.ident + ".local.copy.retain"),
            )
            rhs_local_copy_is_owned = True
        exact_int_result_is_owned = exact_int_value is not None and not (
            isinstance(stmt.value, Name) and exact_int_name_source_is_borrowed
        )
        rhs_emitted_value_is_owned = self._value_is_owned_object(value)
        rhs_is_safe_owned_in_raw = (
            rhs_local_copy_is_owned
            or rhs_emitted_value_is_owned
            or self._raw_scaffold_object_rhs_is_owned(stmt.value)
            or exact_int_result_is_owned
        )
        rhs_returns_owned_object = (
            rhs_local_copy_is_owned
            or rhs_emitted_value_is_owned
            or rhs_native_file_is_owned
            or self._expr_returns_owned_object(stmt.value)
            or exact_int_result_is_owned
        )
        if (
            not rhs_returns_owned_object
            and is_preplanned_owned_local(self, target.ident, alloca)
            and isinstance(value.type, ir.PointerType)
            and self._ir_type_matches(ir_ty, _CSTR)
            and value not in self._cpy_values
            and not self._expr_returns_unsafe_raw_pointer(stmt.value)
            and not getattr(self, "_suppress_implicit_gc_roots", False)
        ):
            # Entry-planned object locals have an owning frame map on every
            # edge. A borrowed initial value needs its own reference there,
            # even when a later conditional unpack is never executed.
            if not self._value_is_never_gc_object(value):
                value = self._gc_retain(
                    value, name=self._fresh(target.ident + ".local.borrowed.retain"),
                )
            rhs_local_copy_is_owned = True
            rhs_is_safe_owned_in_raw = True
            rhs_returns_owned_object = True
        in_raw_scaffold = self._module_uses_raw_int_scaffold
        # In raw-scaffold mode, only enable owned-local management when the
        # local was already tracked (e.g. previously bound to a tracked
        # local) OR the new RHS is an object-producing expression.
        # Modules with explicit C-ABI exports keep manual runtime ref
        # management and thus still get conservative coverage.
        manages_owned_local = (
            isinstance(ir_ty, ir.PointerType)
            and self._ir_type_matches(ir_ty, _CSTR)
            and (
                target.ident not in getattr(self, "_current_param_names", set())
                or forced_exact_int_target
            )
            and target.ident not in getattr(self, "_current_global_names", set())
            and (
                target.ident in getattr(self, "_owned_local_names", set())
                # This statement can run again after a later statement in the
                # loop has made the same slot owned. Emit the flag protocol
                # at the first borrowed store too, rather than depending on
                # which assignment was visited first during code generation.
                or (
                    bool(self.loop_stack)
                    and not getattr(self, "_suppress_implicit_gc_roots", False)
                    and value not in self._cpy_values
                    and self._is_object(stmt.value.ty)
                    and not self._expr_returns_unsafe_raw_pointer(stmt.value)
                )
                or (
                    rhs_returns_owned_object
                    and (not in_raw_scaffold or rhs_is_safe_owned_in_raw)
                )
            )
        )
        exact_root_store = (
            manages_owned_local
            and (exact_int_result_is_owned or rhs_local_copy_is_owned)
            # A borrowed alias can occupy this slot before its first owned
            # assignment. store_root_take releases the previous slot value
            # unconditionally; that would consume the caller's reference.
            # Such locals need the normal ownership-flag-guarded replacement.
            and target.ident not in self._borrowed_gc_rooted_local_names
            and isinstance(value.type, ir.PointerType)
            and value not in self._cpy_values
            and self._ir_type_matches(ir_ty, _CSTR)
        )
        # exact_root_store transfers the fresh value's reference into the slot
        # with one pcc_gc_store_root_take call; the previous pin / store_root /
        # unpin / release quartet cost four runtime calls per exact-int
        # assignment (tests/python/test_exact_int_loop_protocol_ratchet.py).
        owned_alias_kept = None
        if manages_owned_local and not exact_root_store:
            # A borrowed value may be the very object the slot owns
            # (``x = x or default`` in a raw-scaffold module selects the old
            # value without a reference); the slot then keeps its reference.
            incoming = None
            if (
                not rhs_returns_owned_object
                and isinstance(value.type, ir.PointerType)
                and self._ir_type_matches(ir_ty, _CSTR)
                and value not in self._cpy_values
            ):
                incoming = value
            owned_alias_kept = self._emit_release_owned_local_if_flagged(
                target.ident, alloca, incoming=incoming,
            )
        if manages_owned_local:
            self._owned_local_names.discard(target.ident)
        if (
            manages_owned_local
            and rhs_returns_owned_object
            and not exact_root_store
            and isinstance(value.type, ir.PointerType)
            and self._ir_type_matches(ir_ty, _CSTR)
            and value not in self._cpy_values
        ):
            value = self.builder.call(
                self.runtime["pcc_gc_resolve_owned_ptr"],
                [value],
                name=self._fresh(target.ident + ".owned.resolve"),
            )
        if (
            isinstance(value.type, ir.IntType)
            and isinstance(ir_ty, ir.IntType)
            and value.type.width != ir_ty.width
        ):
            if value.type.width < ir_ty.width:
                is_unsigned = False
                rhs_type = getattr(stmt.value, "type", None)
                if isinstance(rhs_type, IntType) and not rhs_type.signed:
                    is_unsigned = True
                if is_unsigned:
                    value = self.builder.zext(value, ir_ty, name=self._fresh("zext"))
                else:
                    value = self.builder.sext(value, ir_ty, name=self._fresh("sext"))
            else:
                value = self.builder.trunc(value, ir_ty, name=self._fresh("trunc"))
        if exact_root_store and cell_is_empty(self, target.ident, alloca):
            self.builder.store(value, alloca)
        elif exact_root_store:
            self.builder.call(
                self.runtime["pcc_gc_store_root_take"],
                [self._as_gc_ptr(alloca), value],
            )
        elif self._is_valueclass_payload_type(declared_ty) and isinstance(ir_ty, ir.LiteralStructType):
            # Rebinding a parameter must not change its borrowed physical
            # slots into owning slots. Give the new binding its own storage.
            registry = self._fn_valueclass_payload_root_slots.get(self.current_function.name, ())
            if any(record[0] is alloca and record[3] for record in registry):
                alloca = self._alloca_in_entry(ir_ty, name=self._fresh(target.ident + ".owned.payload"))
                self.env[target.ident] = (alloca, ir_ty, declared_ty)
            self._ensure_valueclass_payload_gc_roots(target.ident, alloca, declared_ty, borrowed=False)
            self._copy_valueclass_payload(alloca, value, declared_ty)
        else:
            self.builder.store(value, alloca)
        if (
            rhs_local_copy_is_owned
            or rhs_emitted_value_is_owned
            or rhs_native_file_is_owned
            or exact_int_result_is_owned
        ):
            self._owned_local_names.add(target.ident)
            self._ensure_owned_local_gc_root(target.ident, alloca, ir_ty)
        elif owned_alias_kept is not None:
            # Ownership is now decided at run time: keep the flag protocol so
            # every later release and exit consults it. The slot may hold the
            # borrowed value, so it is also a borrowed root: a later
            # exact_root_store would otherwise release it unconditionally.
            self._owned_local_names.add(target.ident)
            self._ensure_owned_local_gc_root(target.ident, alloca, ir_ty)
            self._ensure_borrowed_local_gc_root(target.ident, alloca, ir_ty)
        else:
            self._mark_owned_local_if_object(target.ident, ir_ty, stmt.value)
        if target.ident in self._owned_local_names:
            flag = self._ensure_owned_local_flag(target.ident, alloca)
            note_owned_cell(self, flag, owned_alias_kept)
            self._owned_local_has_value.add(target.ident)
        else:
            flag = self._owned_local_flag_for(target.ident, alloca)
            if flag is ALWAYS_OWNED:
                reject_unowned_store(value in self._cpy_values, target.ident)
            if flag is not None:
                self.builder.store(ir.Constant(_I1, 0), flag)
            self._owned_local_has_value.discard(target.ident)
            if (
                isinstance(stmt.value, Name)
                and stmt.value.ident in self._except_binding_names
                and isinstance(ir_ty, ir.PointerType)
                and self._ir_type_matches(ir_ty, _CSTR)
                and target.ident not in getattr(self, "_current_param_names", set())
                and target.ident not in getattr(self, "_current_global_names", set())
            ):
                # `saved = e` borrows a caught exception (`e` is an except
                # binding). Once the handler's retain is released at handler end,
                # `saved` is the surviving reference; it MUST be a GC root or the
                # tracing collect (#1/#2/#3/#4) never grays the exception and
                # sweeps its message. See
                # gc-5backend-exception-referent-roots-no-libpython.md.
                self._ensure_owned_local_gc_root(target.ident, alloca, ir_ty)
            elif (
                not getattr(self, "_suppress_implicit_gc_roots", False)
                and isinstance(value.type, ir.PointerType)
                and self._ir_type_matches(ir_ty, _CSTR)
                and value not in self._cpy_values
                and self._is_object(stmt.value.ty)
                and not self._expr_returns_unsafe_raw_pointer(stmt.value)
            ):
                # Ownership and rootability are separate. A borrowed object
                # local must remain an updateable GC root if it lives across
                # later allocations; only the owned flag controls release.
                self._ensure_borrowed_local_gc_root(target.ident, alloca, ir_ty)
            else:
                self._discard_owned_local_gc_root(target.ident, alloca)

    def _emit_destructured_literal_element(self, elem: Expr):
        """Evaluate one element of ``a, b = <e0>, <e1>`` with its ownership.

        Each element is stored through the tuple-unpack protocol, whose default
        ("any non-Dyn value is owned", Dyn is borrowed) is written for
        ``py_tuple_get`` results.  A ``Name`` element that is itself an owned
        local loads a *borrowed* reference to a managed object, so binding it
        as owned made two locals own one reference, and binding it as borrowed
        left the target's loop-carried owned flag from the previous iteration in
        place, so the next owned store released the borrowed pointer.  Either
        way the object was freed while the source still owned it:
        ``symbol, offset = item, 0`` in ``arm64_asm_driver._append_line``
        (``item`` a comprehension element, hence Dyn) followed by
        ``symbol = symbol.strip()`` released ``item``'s string, and ``item``'s
        cleanup then reached a dead cell.  Mirror plain ``x = y``: a copy of an
        owned local (or an ``except ... as e`` binding) takes its own reference,
        emitted before any target is stored so ``a, b = b, a`` also survives
        the release of the old values.  Every other element keeps the existing
        protocol.
        """
        value = self._emit_expr(elem)
        if not isinstance(value.type, ir.PointerType):
            return value, None
        if value in self._cpy_values:
            return value, None
        if isinstance(elem, Name) and (
            elem.ident in getattr(self, "_owned_local_names", set())
            or elem.ident in self._except_binding_names
        ):
            return (
                self._gc_retain(
                    value,
                    name=self._fresh(elem.ident + ".unpack.copy.retain"),
                ),
                True,
            )
        return value, None

    def _emit_raw_runtime_unpack_source(self, rhs: Expr, targets):
        # Raw runtime ports normally own their pointer ABI by hand. In an
        # immediate flat unpack there is no named owner for the temporary
        # result; let the *actual* local direct-call emitter establish one
        # only for a total fresh-tuple producer. Do not change ordinary
        # binding, imported/dynamic calls, or pointer results by name.
        if (not getattr(self, "_runtime_port_module", False)
                or not self._module_has_c_abi_export
                or self.current_func_def is None
                or not isinstance(rhs, Call) or not isinstance(rhs.func, Name)
                or not targets):
            return self._emit_expr(rhs)
        for lhs in targets:
            if (not isinstance(lhs, Name)
                    or lhs.ident in self._current_global_names):
                return self._emit_expr(rhs)
        sinks = self._raw_runtime_unpack_sinks
        sinks.append((rhs, len(targets)))
        try:
            return self._emit_expr(rhs)
        finally:
            sinks.pop()

    def _emit_tuple_unpack_assign(
        self,
        stmt: Assign,
        target: TupleExpr,
    ) -> None:
        """Lower ``a, b = <rhs>`` into pair-wise name/subscript/attr
        assigns.

        Two RHS shapes are handled:

        * ``TupleExpr`` literal — each elem evaluated in source order,
          then bound into the corresponding target.
        * Any expression whose inferred type is ``TupleType`` with the
          correct arity — value is evaluated once, then each target is
          assigned from ``py_tuple_get(result, i)`` marshaled back to
          the declared element type.

        Anything else (e.g. list RHS, unknown iterable) remains
        unsupported.
        """
        from pcc.frontends.python.codegen.generator_lowering import (
            emit_generator_unpack_assignment,
        )
        if emit_generator_unpack_assignment(self, stmt, target):
            return
        star_indices = [
            i for i, lhs in enumerate(target.elems) if self._is_starred_unpack_expr(lhs)
        ]
        if star_indices:
            return self._emit_starred_unpack_assign(stmt, target, star_indices)

        rhs = stmt.value
        payload_target = any(self._is_valueclass_payload_type(getattr(lhs, "ty", None)) for lhs in target.elems)
        payload_element = any(self._is_valueclass_payload_type(item) for item in _assign_tuple_elems(rhs.ty))
        if (payload_target or payload_element) and (not _assign_is_tuple_expr(rhs) or any(
                self._is_starred_unpack_expr(elem) for elem in rhs.elems)):
            _emit_live_import_sequence_unpack(self, stmt, target)
            return
        live_target = any(
            (isinstance(lhs, (Attr, Subscript)) and live_import_expr_binding(self, lhs.obj))
            or (isinstance(lhs, Name) and live_import_name_slot(self, lhs.ident) is not None)
            for lhs in target.elems
        )
        if live_target and (not _assign_is_tuple_expr(rhs) or any(
                self._is_starred_unpack_expr(elem) for elem in rhs.elems)):
            _emit_live_import_sequence_unpack(self, stmt, target)
            return
        if _assign_is_tuple_expr(rhs) and any(
            self._is_starred_unpack_expr(e) for e in rhs.elems
        ):
            if _assign_uses_owned_unpack(self, rhs):
                _emit_live_import_sequence_unpack(self, stmt, target)
                return
            tup_val = self._emit_expr(rhs)
            elem_ty = DynType(name="dyn")
            for i, lhs in enumerate(target.elems):
                elem_obj = self.builder.call(
                    self.runtime["py_tuple_get"],
                    [tup_val, ir.Constant(_I64, i)],
                    name=self._fresh(f"unpack.splat.{i}"),
                )
                self._store_unpack_target(
                    lhs,
                    elem_obj,
                    elem_ty,
                    value_is_owned=True,
                )
            self._gc_release_if_owned(tup_val, rhs)
            return
        if _assign_is_tuple_expr(rhs):
            if len(rhs.elems) != len(target.elems):
                if _assign_uses_owned_unpack(self, rhs):
                    _emit_live_import_sequence_unpack(self, stmt, target)
                    return
                raise L1CodegenError(
                    f"tuple unpack arity mismatch: {len(target.elems)} "
                    f"targets, {len(rhs.elems)} values"
                )
            # Python evaluates the complete RHS before publishing any target,
            # including fresh names. A later evaluation can allocate, relocate
            # earlier results, or raise, so managed elements remain independent
            # authoritative owners until the assignment phase finishes.
            previous = self._current_try_err_block()
            error_target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            roots = []
            rhs_vals = []
            rhs_roots = []
            rhs_owned = []
            try:
                for index, elem in enumerate(rhs.elems):
                    lhs = target.elems[index]
                    planned_exact_int = (
                        isinstance(lhs, Name)
                        and lhs.ident in getattr(self, "_planned_exact_int_local_names", set())
                        and isinstance(elem.ty, (IntType, BoolType))
                    )
                    managed = (
                        (self._is_object(elem.ty) or self._is_valueclass_payload_type(elem.ty) or planned_exact_int
                         # A nested target iterates its element, so a machine
                         # number becomes the object that reports the error.
                         or isinstance(lhs, (TupleExpr, ListExpr))
                         or isinstance(lhs, (Attr, Subscript)) and live_import_expr_binding(self, lhs.obj)
                         or isinstance(lhs, Attr) and rooted_attribute_store(self, lhs))
                        and not getattr(self, "_freestanding_module", False)
                        and not self._expr_returns_unsafe_raw_pointer(elem)
                        and not self._expr_looks_cpython(elem)
                    )
                    if managed:
                        root = self._emit_slot_call_operand(elem, "unpack.literal")
                        roots.append(root)
                        rhs_roots.append(root)
                        rhs_vals.append(None)
                        rhs_owned.append(True)
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), error_target)
                        self._cpy_operand_cleanup_block = self._try_err_block
                    else:
                        value, owned = self._emit_destructured_literal_element(elem)
                        rhs_vals.append(value)
                        rhs_roots.append(None)
                        rhs_owned.append(owned)
                for index, lhs in enumerate(target.elems):
                    root = rhs_roots[index]
                    if root is not None:
                        self._store_unpack_root_target(lhs, root, rhs.elems[index].ty)
                    else:
                        self._store_unpack_target(
                            lhs, rhs_vals[index], rhs.elems[index].ty,
                            value_is_owned=rhs_owned[index],
                        )
                self._release_slot_call_roots(tuple(roots))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            return

        if _assign_uses_owned_unpack(self, rhs):
            _emit_live_import_sequence_unpack(self, stmt, target)
            return
        rhs_ty = rhs.ty
        rhs_elems = _assign_tuple_elems(rhs_ty)
        if _assign_is_tuple_type(rhs_ty) and len(rhs_elems) == len(target.elems):
            tup_val = self._emit_raw_runtime_unpack_source(rhs, target.elems)
            tup_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                tup_val,
                rhs_ty,
            )
            for i, (lhs, elem_ty) in enumerate(zip(target.elems, rhs_elems)):
                idx_val = ir.Constant(_I64, i)
                elem_obj = self.builder.call(
                    self.runtime["py_tuple_get"],
                    [tup_obj, idx_val],
                    name=self._fresh(f"tup.{i}"),
                )
                # Ordinary int elements already carry their exact Python
                # value. Let the target's planned storage choose whether a
                # checked machine conversion is required; unboxing here
                # first loses the bignum before an object slot can keep it.
                native_val = elem_obj
                if _assign_unpack_needs_unbox(elem_ty):
                    native_val = marshal.marshal_from_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        elem_obj,
                        elem_ty,
                    )
                self._store_unpack_target(
                    lhs,
                    native_val,
                    elem_ty,
                    value_is_owned=True,
                )
            self._gc_release_if_owned(tup_obj, rhs)
            return

        if isinstance(rhs_ty, SetType):
            # Sets are iterable but deliberately not subscriptable.  Check the
            # exact unpack arity before materialising iteration order into a
            # temporary list, then reuse the normal owned-result stores.
            set_val = self._emit_expr(rhs)
            set_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                set_val,
                rhs_ty,
            )
            actual_n = self.builder.call(
                self.runtime["py_obj_len"],
                [set_obj],
                name=self._fresh("unpack.set.len"),
            )
            arity_ok = self.builder.icmp_signed(
                "==",
                actual_n,
                ir.Constant(_I64, len(target.elems)),
                name=self._fresh("unpack.set.arity.ok"),
            )
            fn = self.current_function
            arity_ok_bb = fn.append_basic_block(
                name=self._fresh("unpack.set.arity.match")
            )
            arity_bad_bb = fn.append_basic_block(
                name=self._fresh("unpack.set.arity.mismatch")
            )
            self.builder.cbranch(arity_ok, arity_ok_bb, arity_bad_bb)
            self.builder.position_at_end(arity_bad_bb)
            arity_msg = self._ptr_to_cstr(
                self._cstr_global(
                    "cannot unpack set: arity mismatch "
                    f"(expected {len(target.elems)})",
                    ".set.unpack.arity",
                )
            )
            arity_exc = self.builder.call(
                self.runtime["py_exc_new"],
                [ir.Constant(_I64, 2), arity_msg],
                name=self._fresh("unpack.set.arity.exc"),
            )
            self.builder.call(self.runtime["py_raise"], [arity_exc])
            arity_err_target = (
                getattr(self, "_try_err_block", None) or self._ensure_fn_err_exit()
            )
            self.builder.branch(arity_err_target)
            self.builder.position_at_end(arity_ok_bb)

            unpack_list = self.builder.call(
                self.runtime["py_list_new"],
                [ir.Constant(_I64, 0)],
                name=self._fresh("unpack.set.list"),
            )
            self._emit_list_append_via_iter(
                unpack_list,
                set_obj,
                getattr(rhs, "span", None),
            )
            elem_ty = rhs_ty.elem
            for i, lhs in enumerate(target.elems):
                elem_obj = self.builder.call(
                    self.runtime["py_list_get"],
                    [unpack_list, ir.Constant(_I64, i)],
                    name=self._fresh(f"unpack.set.{i}"),
                )
                native_val = elem_obj
                if _assign_unpack_needs_unbox(elem_ty):
                    native_val = marshal.marshal_from_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        elem_obj,
                        elem_ty,
                    )
                self._store_unpack_target(
                    lhs,
                    native_val,
                    elem_ty,
                    value_is_owned=True,
                )
            self._gc_release(
                unpack_list,
                self._release_context_label("unpack.set.list"),
            )
            self._gc_release_if_owned(set_obj, rhs)
            return

        # DynType / ListType / TupleType-with-unknown-arity RHS:
        # assume a runtime sequence (any ``py_obj_getitem`` /
        # ``py_list_get``-friendly container). Indices are generated at
        # runtime regardless of the element count, so a mismatch
        # between the declared TupleType arity and the target arity
        # just means the inferer was imprecise (e.g. ``tuple(seq)`` at
        # runtime; inferer gave a TupleType of arbitrary size).
        if _assign_is_tuple_type(rhs_ty) and len(rhs_elems) != len(target.elems):
            rhs_ty = DynType(name="dyn")
        if _assign_is_dyn_type(rhs_ty) or _assign_is_list_type(rhs_ty):
            tup_val = self._emit_raw_runtime_unpack_source(rhs, target.elems)
            elem_ty = (
                _assign_list_elem(rhs_ty)
                if _assign_is_list_type(rhs_ty)
                else DynType(name="dyn")
            )
            use_list_get = _assign_is_list_type(rhs_ty)
            for i, lhs in enumerate(target.elems):
                if use_list_get:
                    elem_obj = self.builder.call(
                        self.runtime["py_list_get"],
                        [tup_val, ir.Constant(_I64, i)],
                        name=self._fresh(f"unpack.{i}"),
                    )
                else:
                    idx_box = self.builder.call(
                        self.runtime["py_int_from_i64"],
                        [ir.Constant(_I64, i)],
                        name=self._fresh("unpack.idx.box"),
                    )
                    elem_obj = self.builder.call(
                        self.runtime["py_obj_getitem"],
                        [tup_val, idx_box],
                        name=self._fresh(f"unpack.{i}"),
                    )
                native_val = elem_obj
                if _assign_unpack_needs_unbox(elem_ty):
                    native_val = marshal.marshal_from_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        elem_obj,
                        elem_ty,
                    )
                self._store_unpack_target(
                    lhs,
                    native_val,
                    elem_ty,
                    value_is_owned=True,
                )
            self._gc_release_if_owned(tup_val, rhs)
            return

        raise NotImplementedError(
            "Layer 1 tuple-unpacking supports a TupleExpr RHS or an "
            "expression whose inferred type is a concrete tuple; "
            f"got {type(rhs).__name__} of type {rhs_ty}"
        )

    def _emit_starred_unpack_assign(
        self,
        stmt: Assign,
        target: TupleExpr,
        star_indices: list[int],
    ) -> None:
        if len(star_indices) != 1:
            raise NotImplementedError(
                "Layer 1 starred unpack assignment supports one starred target"
            )
        rhs = stmt.value
        rhs_ty = rhs.ty
        star_i = star_indices[0]
        before = star_i
        after = len(target.elems) - star_i - 1
        rest_target = target.elems[star_i]
        assert isinstance(rest_target, Call)
        rest_inner = rest_target.args[0]
        if isinstance(rest_inner, (TupleExpr, ListExpr)) or any(
                isinstance(lhs, (TupleExpr, ListExpr)) for lhs in target.elems):
            _emit_live_import_sequence_unpack(self, stmt, target)
            return
        # A captured name arrives as its cell subscript; store it like the
        # other unpack targets.
        if not isinstance(rest_inner, (Name, Subscript, Attr)):
            raise NotImplementedError(
                "Layer 1 starred unpack target must be a name, subscript or attribute"
            )
        elem_ty: Type = DynType(name="dyn")
        if isinstance(rhs_ty, ListType):
            elem_ty = rhs_ty.elem
        # CPython's UNPACK_EX iterates the value once into the leading items,
        # a list of the middle ones and the trailing items. A non-iterable
        # value raises TypeError and too few items ValueError.
        seq = self._emit_as_object(rhs)
        parts = self.builder.call(
            self.runtime["py_obj_unpack_ex"],
            [seq, ir.Constant(_I64, before), ir.Constant(_I64, after)],
            name=self._fresh("unpack.star.parts"),
        )
        self._gc_release_if_owned(seq, rhs)
        self._emit_post_call_err_check(stmt.span)
        # Pinned and rooted while the targets are stored; a failing target
        # store releases it with the pending exception preserved.
        parts_root = self._enter_container_temp_root(parts, self._fresh("unpack.star.parts"))
        outer_err = getattr(self, "_try_err_block", None)
        parts_err = self.current_function.append_basic_block(name=self._fresh("unpack.star.error"))
        self._try_err_block = parts_err
        index = 0
        while index < len(target.elems):
            elem = self.builder.call(
                self.runtime["py_list_get"],
                [parts, ir.Constant(_I64, index)],
                name=self._fresh("unpack.star.item"),
            )
            if index == star_i:
                self._store_unpack_target(
                    rest_inner,
                    elem,
                    ListType(name="list", elem=elem_ty),
                    value_is_owned=True,
                )
            else:
                native_val = elem
                if _assign_unpack_needs_unbox(elem_ty):
                    native_val = marshal.marshal_from_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        elem,
                        elem_ty,
                    )
                self._store_unpack_target(
                    target.elems[index],
                    native_val,
                    elem_ty,
                    value_is_owned=True,
                )
            index += 1
        self._try_err_block = outer_err
        done_block = self.builder._block
        if not self._builder_block_is_terminated():
            self._leave_container_temp_root(parts_root)
            self._gc_release(parts)
            done_block = self.builder._block

        self.builder.position_at_end(parts_err)
        pending = self.builder.call(
            self.runtime["py_current_exception"],
            [],
            name=self._fresh("unpack.star.exception"),
        )
        exception_slot = self._exception_selection_owner_slot(
            pending, "unpack.star.exception"
        )
        self.builder.call(self.runtime["py_clear_exception"], [])
        self._leave_container_temp_root(parts_root)
        self._gc_release(parts)
        self.builder.call(self.runtime["py_clear_exception"], [])
        pending = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), self._as_gc_ptr(exception_slot)],
            name=self._fresh("unpack.star.exception.restore"),
        )
        self.builder.call(self.runtime["py_raise"], [pending])
        self._clear_exception_selection_owner_slot(exception_slot)
        self.builder.branch(
            outer_err if outer_err is not None else self._ensure_fn_err_exit()
        )
        self.builder.position_at_end(done_block)

    def _emit_augassign(self, stmt: AugAssign) -> None:
        from pcc.frontends.python.codegen.local_bound_lowering import check_local_bound
        if isinstance(stmt.target, Name):
            check_local_bound(self, stmt.target)
        op_bare = stmt.op.rstrip("=")
        if isinstance(stmt.target, (Attr, Subscript)) and _emit_float_place_assignment(
                self, stmt, stmt.target,
                BinOp(span=stmt.span, ty=DynType(name="dyn"), op=op_bare, lhs=stmt.target, rhs=stmt.value),
                self._emit_augassign):
            return
        if isinstance(stmt.target, Name):
            if live_import_name_slot(self, stmt.target.ident) is not None:
                _emit_rooted_name_augassign(
                    self, stmt, op_bare, self._module_globals[stmt.target.ident][1],
                )
                return
            exact_int = (isinstance(stmt.target.ty, IntType)
                         and self._exact_int_env_flags.get(stmt.target.ident, False))
            if exact_int and augmented_scalar_changes_type(stmt):
                # The inferred target is the input of the operation. Its slot
                # holds a Python object, and the result need not be an int.
                _emit_rooted_name_augassign(self, stmt, op_bare, stmt.target.ty)
                return
            # A machine integer of a runtime port, which the slot of a C
            # argument can hold in fewer bits.
            machine_int = (isinstance(stmt.target.ty, IntType) and stmt.target.ty.name == "int"
                           and self._runtime_port_module and not self._int_exprs_are_boxed())
            if exact_int or machine_int or isinstance(stmt.target.ty, (StrType, BytesType, ByteArrayType)):
                # Reuse the exact Assign path so lhs pinning, RHS error
                # cleanup, owned-result replacement, root barriers, and the
                # local owned flag stay identical to ``x = x <op> rhs``.
                # str/bytes are immutable, so ``+=`` IS ``x = x + rhs``; the
                # generic augassign store below never released the previous
                # owned value (a 20k-char ``cur += ch`` loop retained 299 MB,
                # tests/python/test_ownership_str_iadd_and_len_call_result.py).
                # The bytearray in-place operator returns a NEW reference
                # to the same object and needs the same owned-slot transfer.
                combined = BinOp(
                    span=stmt.span,
                    ty=stmt.target.ty,
                    op=op_bare,
                    lhs=stmt.target,
                    rhs=stmt.value,
                )
                # An operand that can fail falls back as ``x <op>= y`` does,
                # so its TypeError names ``<op>=``; int with int and str
                # with str keep the exact binary helper.
                previous_inplace = self._inplace_binop
                code = _INPLACE_OP_CODES.get(op_bare)
                value_ty = getattr(stmt.value, "ty", None)
                operands_exact = (
                    isinstance(stmt.target.ty, IntType)
                    and isinstance(value_ty, (IntType, BoolType))
                ) or (
                    isinstance(stmt.target.ty, StrType) and isinstance(value_ty, StrType)
                )
                if code is not None and not operands_exact:
                    self._inplace_binop = (combined, code)
                try:
                    self._emit_assign(
                        Assign(
                            span=stmt.span,
                            targets=(stmt.target,),
                            value=combined,
                            annotation=stmt.target.ty,
                        )
                    )
                finally:
                    self._inplace_binop = previous_inplace
                return
            slot = self.env.get(stmt.target.ident)
            module_global_target = stmt.target.ident in self._module_globals and (
                self.current_func_def is None
                or stmt.target.ident in self._current_global_names
            )
            if slot is None and not module_global_target:
                raise L1CodegenError(
                    f"augassign to undefined name {stmt.target.ident!r}"
                )
            if module_global_target:
                _gv, declared_ty = self._module_globals[stmt.target.ident]
                storage_ty = _gv.value_type
            else:
                alloca, storage_ty, declared_ty = slot
            combined = BinOp(
                span=stmt.span, ty=declared_ty, op=op_bare,
                lhs=stmt.target, rhs=stmt.value,
            )
            if (
                isinstance(storage_ty, ir.PointerType)
                and self._ir_type_matches(storage_ty, _CSTR)
                and self._slot_call_binary_runtime(combined, object_boundary=True) is not None
            ):
                # Later statements may infer Dyn even when this slot began
                # as bytes/bytearray. A raw pointer store then loses the old
                # owner. Root inputs before RHS callbacks, publish the NEW
                # in-place result, and transfer it through ordinary binding
                # replacement, including borrowed parameters and aliases.
                _emit_rooted_name_augassign(self, stmt, op_bare, declared_ty)
                return
            if module_global_target:
                cur = self._emit_name(stmt.target)
            else:
                cur = self.builder.load(
                    alloca,
                    name=self._fresh(stmt.target.ident),
                )
            # If the augassign target holds a CPython value (e.g. ``a`` after
            # ``a = np.ones(3)``), the freshly loaded ``cur`` is a new SSA value
            # that is not in ``_cpy_values`` even though the variable is cpy
            # (cpy-ness for NAMES is tracked in ``_cpy_env_flags``, not per-SSA).
            # Tag the load so the binop below routes through ``py_cpy_binop``
            # (libpython) instead of the native ``+`` dispatch, which raises
            # ``TypeError: unsupported operand`` on a real CPython object. Inert
            # in no-libpython (no cpy names => target never looks cpy).
            if self._expr_looks_cpython(stmt.target) and isinstance(
                cur.type, ir.PointerType
            ):
                self._cpy_values.add(cur)
            rhs = self._emit_expr(stmt.value)
            # CPython augmented assignment tries type(a).__iop__ FIRST;
            # the plain binop only runs when __iop__ is missing or
            # returns NotImplemented. Targets that can hold a mutable
            # object route through py_obj_inplace_op (instances dispatch
            # __iadd__ etc., lists extend, dicts and sets update in place);
            # immutable scalars keep the static binop path.
            _inplace_code = _INPLACE_OP_CODES.get(op_bare)
            if (
                _inplace_code is not None
                and isinstance(declared_ty, (DynType, ClassType, FuncType, ListType, DictType, SetType))
                and isinstance(cur.type, ir.PointerType)
                and cur not in self._cpy_values
            ):
                rhs_obj = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    rhs,
                    stmt.value.ty,
                )
                result = self.builder.call(
                    self.runtime["py_obj_inplace_op"],
                    [cur, rhs_obj, ir.Constant(_I64, _inplace_code)],
                    name=self._fresh("augassign.inplace"),
                )
                # __iop__/binop can raise; without this check the
                # pending exception skips enclosing try/except blocks
                self._emit_post_call_err_check(getattr(stmt, "span", None))
            else:
                previous_inplace = self._binop_inplace_code
                self._binop_inplace_code = _inplace_code
                try:
                    result = self._emit_binop_value(
                        op_bare,
                        cur,
                        declared_ty,
                        rhs,
                        stmt.value.ty,
                        result_ty=declared_ty,
                    )
                finally:
                    self._binop_inplace_code = previous_inplace
            result = self._coerce(result, declared_ty, declared_ty)
            self._store_value_at_name(
                stmt.target,
                result,
                declared_ty,
                value_is_owned=(
                    isinstance(result.type, ir.PointerType)
                    and result not in self._cpy_values
                ),
            )
            return
        if isinstance(stmt.target, Subscript):
            # ``d[k] += rhs`` → d[k] = d[k] <op> rhs
            obj_val = self._emit_expr(stmt.target.obj)
            obj_ty = stmt.target.obj.ty
            if isinstance(stmt.target.idx, Slice):
                lo_obj = self._emit_slice_bound_object(stmt.target.idx.lo)
                hi_obj = self._emit_slice_bound_object(stmt.target.idx.hi)
                step_obj = self._emit_slice_bound_object(stmt.target.idx.step)
                obj_as_obj = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    obj_val,
                    obj_ty,
                )
                cur_obj = self.builder.call(
                    self.runtime["py_obj_slice"],
                    [obj_as_obj, lo_obj, hi_obj, step_obj],
                    name=self._fresh("augassign.slice.cur"),
                )
                owned = self._owned_operands(((obj_as_obj, stmt.target.obj),))
                self._emit_post_call_err_check(stmt.target.span, release_on_error=owned)
                owned += self._owned_operands(((cur_obj, None),))
                rhs = self._emit_expr(stmt.value)
                rhs_obj = self._note_scalar_box(rhs, marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    rhs,
                    stmt.value.ty,
                ))
                owned += self._owned_operands(((rhs_obj, stmt.value),))
                result_raw = self._emit_binop_value(
                    op_bare,
                    cur_obj,
                    DynType(name="dyn"),
                    rhs_obj,
                    DynType(name="dyn"),
                    result_ty=DynType(name="dyn"),
                )
                if not self._ir_type_matches(result_raw.type, _CSTR):
                    result_raw = marshal.marshal_to_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        result_raw,
                        IntType(name="int"),
                    )
                self.builder.call(
                    self.runtime["py_obj_set_slice"],
                    [obj_as_obj, lo_obj, hi_obj, step_obj, result_raw],
                )
                owned += self._owned_operands(((result_raw, None),))
                self._emit_post_call_err_check(stmt.target.span, release_on_error=owned)
                self._release_operands(owned)
                return
            # Exact list receivers use the raising typed accessors with a
            # single i64 index evaluation; everything else keeps the generic
            # object-key dispatchers. Load and store branch together so the
            # inplace/binop middle stays shared.
            idx_i64 = None
            idx_obj = None
            if isinstance(obj_ty, ListType) and isinstance(
                stmt.target.idx.ty, (IntType, BoolType)
            ):
                idx_i64 = self._emit_index_expr_as_i64(stmt.target.idx)
            else:
                idx_obj = self._emit_subscript_key_object(stmt.target.idx)
            obj_as_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                obj_val,
                obj_ty,
            )
            if idx_i64 is not None:
                cur_obj = self.builder.call(
                    self.runtime["py_list_getitem"],
                    [obj_as_obj, idx_i64],
                    name=self._fresh("augassign.list.cur"),
                )
            else:
                cur_obj = self.builder.call(
                    self.runtime["py_obj_subscript"],
                    [obj_as_obj, idx_obj],
                    name=self._fresh("augassign.cur"),
                )
            # The load raises for out-of-range/missing keys (IndexError /
            # KeyError) BEFORE the RHS is evaluated (CPython aug-assign
            # order); without this check the pending exception skips the
            # enclosing try/except and the inplace op runs on NULL. Like
            # the store back, it is located at the target, the operator at
            # the statement.
            owned = self._owned_operands(((obj_as_obj, stmt.target.obj),))
            if idx_obj is not None:
                owned += self._owned_operands(((idx_obj, stmt.target.idx),))
            self._emit_post_call_err_check(stmt.target.span, release_on_error=owned)
            owned += self._owned_operands(((cur_obj, None),))
            rhs = self._emit_expr(stmt.value)
            rhs_obj = self._note_scalar_box(rhs, marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                stmt.value.ty,
            ))
            owned += self._owned_operands(((rhs_obj, stmt.value),))
            _ip_code = _INPLACE_OP_CODES.get(op_bare)
            if _ip_code is not None:
                # CPython tries type(cur).__iop__ first (instances);
                # plain values fall through to the binary dispatchers
                # inside py_obj_inplace_op.
                result_raw = self.builder.call(
                    self.runtime["py_obj_inplace_op"],
                    [cur_obj, rhs_obj, ir.Constant(_I64, _ip_code)],
                    name=self._fresh("augassign.inplace"),
                )
                self._emit_post_call_err_check(
                    getattr(stmt, "span", None), release_on_error=owned,
                )
            else:
                result_raw = self._emit_binop_value(
                    op_bare,
                    cur_obj,
                    DynType(name="dyn"),
                    rhs_obj,
                    DynType(name="dyn"),
                    result_ty=DynType(name="dyn"),
                )
            # Box if not already a PyObject* (Dyn int binops return
            # i64).
            if not self._ir_type_matches(result_raw.type, _CSTR):
                result_raw = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    result_raw,
                    IntType(name="int"),
                )
            if idx_i64 is not None:
                self.builder.call(
                    self.runtime["py_list_setitem"],
                    [obj_as_obj, idx_i64, result_raw],
                )
            else:
                self.builder.call(
                    self.runtime["py_obj_assign_subscript"],
                    [obj_as_obj, idx_obj, result_raw],
                )
            # The store-back shares the raising user-visible contract
            # (out-of-range list store -> IndexError, user __setitem__ can
            # raise, an immutable container cannot be assigned to).
            owned += self._owned_operands(((result_raw, None),))
            self._emit_post_call_err_check(stmt.target.span, release_on_error=owned)
            self._release_operands(owned)
            return
        if isinstance(stmt.target, Attr):
            target = stmt.target
            # A typed scalar field on ``self`` must use the same
            # receiver-aware field layout as ordinary ``self.x`` loads and
            # stores.  This matters for methods defined on a mixin: the
            # lexical class does not own the composed receiver's fixed field
            # slots, and generic ``py_obj_getattr`` cannot recover those slots
            # by name.  The old dynamic-only path made L1CodeGen's inherited
            # ``self._tmp_counter += 1`` load NULL inside pcc1.
            typed_self = (
                isinstance(target.obj, Name)
                and target.obj.ident == "self"
                and isinstance(target.ty, (IntType, FloatType))
            )
            if isinstance(target.ty, FloatType) and not isinstance(stmt.value.ty, (IntType, FloatType, BoolType)):
                # The other operand can make the result something else.
                typed_self = False
            object_int_field = (
                typed_self and isinstance(target.ty, IntType)
                and self._int_expr_needs_exact_object_boundary(target)
                and not self._runtime_port_module and not self._freestanding_module
            )
            if object_int_field:
                # Both the old field and the result are Python objects. A
                # bounded RHS says nothing about either value. Use the exact
                # tagged fast path for integer operations, including when this
                # method lives in a module with a raw integer scaffold.
                if isinstance(stmt.value.ty, (IntType, BoolType)) and op_bare not in ("/", "@"):
                    combined = BinOp(span=stmt.span, ty=target.ty, op=op_bare, lhs=target, rhs=stmt.value)
                    previous_inplace = self._inplace_binop
                    self._inplace_binop = (combined, _INPLACE_OP_CODES[op_bare])
                    try:
                        self._emit_attr_store(target, combined)
                    finally:
                        self._inplace_binop = previous_inplace
                    return
                # Mixed operators can change the type. Keep the receiver's
                # declared slot while using the normal in-place protocol.
                typed_self = False
            if typed_self:
                cur = self._emit_attr(target)
                rhs = self._emit_expr(stmt.value)
                result = self._emit_binop_value(
                    op_bare,
                    cur,
                    target.ty,
                    rhs,
                    stmt.value.ty,
                    result_ty=target.ty,
                )
                result = self._coerce(result, target.ty, target.ty)
                owned = self._owned_operands(((cur, target), (rhs, stmt.value)))
                if not isinstance(result.type, ir.PointerType):
                    result = self._note_scalar_box(result, marshal.marshal_to_object(
                        self.builder, self.module, self.runtime, result, target.ty,
                    ))
                    owned += self._owned_operands(((result, target),))
                else:
                    owned += self._owned_operands(((result, None),))
                self._emit_attr_store_value(target, result, target.ty)
                self._release_operands(owned)
                return

            if isinstance(target.obj, Name) and (
                    target.obj.ident == "self" or self._shared_module_variable(target) is not None):
                cur = (self._emit_exact_int_operand_object(target) if object_int_field
                       else self._emit_attr(target))
                cur_obj = self._note_scalar_box(cur, marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    cur,
                    target.ty,
                ))
                owned = self._owned_operands(((cur_obj, target),))
                rhs = self._emit_expr_for_type(stmt.value, DynType(name="dyn"))
                rhs_obj = self._note_scalar_box(rhs, marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    rhs,
                    stmt.value.ty,
                ))
                owned += self._owned_operands(((rhs_obj, stmt.value),))
                _ip_code = _INPLACE_OP_CODES.get(op_bare)
                if _ip_code is not None:
                    result_obj = self.builder.call(
                        self.runtime["py_obj_inplace_op"],
                        [cur_obj, rhs_obj, ir.Constant(_I64, _ip_code)],
                        name=self._fresh("augassign.self.inplace"),
                    )
                    self._emit_post_call_err_check(
                        getattr(stmt, "span", None), release_on_error=owned,
                    )
                else:
                    result_obj = self._emit_binop_value(
                        op_bare,
                        cur_obj,
                        DynType(name="dyn"),
                        rhs_obj,
                        DynType(name="dyn"),
                        result_ty=DynType(name="dyn"),
                    )
                    if not self._ir_type_matches(result_obj.type, _CSTR):
                        result_obj = marshal.marshal_to_object(
                            self.builder,
                            self.module,
                            self.runtime,
                            result_obj,
                            IntType(name="int"),
                        )
                owned += self._owned_operands(((result_obj, None),))
                self._emit_attr_store_value(
                    target, result_obj, DynType(name="dyn"), release_on_error=owned,
                )
                self._release_operands(owned)
                return

            # Dynamic/object attribute augmented assignment keeps Python's
            # get/in-place-op/set protocol (including descriptors). A
            # private name is the class body's mangled spelling (Language
            # Reference 6.2.1), and a failed read or write raises its own
            # error instead of passing NULL on to the operator.
            obj_val = self._emit_expr(target.obj)
            name_ptr = self._attr_name_ptr(
                self.class_lowering.private_field_key(target.name)
            )
            cur_obj = self.builder.call(
                self.runtime["py_obj_getattr"],
                [obj_val, name_ptr],
                name=self._fresh("augassign.attr.cur"),
            )
            self._emit_attribute_error_if_null(cur_obj, target.name, target.span)
            owned = self._owned_operands(((obj_val, target.obj), (cur_obj, None)))
            rhs = self._emit_expr_for_type(stmt.value, DynType(name="dyn"))
            rhs_obj = self._note_scalar_box(rhs, marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                stmt.value.ty,
            ))
            owned += self._owned_operands(((rhs_obj, stmt.value),))
            _ip_code = _INPLACE_OP_CODES.get(op_bare)
            if _ip_code is not None:
                # CPython tries type(cur).__iop__ first (instances);
                # plain values fall through to the binary dispatchers
                # inside py_obj_inplace_op.
                result_raw = self.builder.call(
                    self.runtime["py_obj_inplace_op"],
                    [cur_obj, rhs_obj, ir.Constant(_I64, _ip_code)],
                    name=self._fresh("augassign.inplace"),
                )
                self._emit_post_call_err_check(
                    getattr(stmt, "span", None), release_on_error=owned,
                )
            else:
                result_raw = self._emit_binop_value(
                    op_bare,
                    cur_obj,
                    DynType(name="dyn"),
                    rhs_obj,
                    DynType(name="dyn"),
                    result_ty=DynType(name="dyn"),
                )
            if not self._ir_type_matches(result_raw.type, _CSTR):
                result_raw = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    result_raw,
                    IntType(name="int"),
                )
            status = self.builder.call(
                self.runtime["py_obj_setattr"],
                [obj_val, name_ptr, result_raw],
                name=self._fresh("augassign.setattr.rc"),
            )
            # The status is in hand, so the operands end before its check, on
            # both edges.
            self._release_operands(
                owned + self._owned_operands(((result_raw, None),)))
            self._emit_attribute_error_if_status_failed(
                status,
                target.name,
                target.span,
            )
            return
        raise NotImplementedError(
            f"Layer 1 augassign target type "
            f"{type(stmt.target).__name__} not supported"
        )
