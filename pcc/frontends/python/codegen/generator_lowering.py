"""Generator lowering helpers for L1CodeGen."""

from __future__ import annotations

import os
import sys
from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.builtin_function_values import ASYNC_GENERATOR_HELPER, walrus_target_names
from pcc.frontends.python.codegen.code_descriptors import code_descriptor_pointer, function_captures
from pcc.frontends.python.class_body_statements import is_run_function
from pcc.frontends.python.generator_functions import funcdef_has_source_yield
from pcc.frontends.python.method_decorators import public_method_name
from pcc.frontends.python.private_names import source_name as _source_name
from pcc.frontends.python.py_ast import (
    Assign,
    Attr,
    AugAssign,
    BinOp,
    BoolExpr,
    BoolLit,
    BoolType,
    Break,
    BytesLit,
    Call,
    ClassDef,
    ClassType,
    Compare,
    ComplexLit,
    ComplexType,
    DictExpr,
    DictType,
    DynType,
    ExceptHandler,
    Expr,
    ExprStmt,
    FloatLit,
    FloatType,
    For,
    FuncDef,
    If,
    IfExpr,
    IntLit,
    IntType,
    Lambda,
    ListExpr,
    ListType,
    Name,
    NoneLit,
    NoneType,
    Pass,
    Raise,
    RawPointerType,
    Return,
    SetType,
    Slice,
    Stmt,
    StrLit,
    Subscript,
    Try,
    TupleExpr,
    Type,
    UnaryOp,
    While,
    With,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.errors import CPythonValueRequired, L1CodegenError
from pcc.frontends.python.codegen.hoist_analysis import _dataclass_field_names as _ast_field_names
from pcc.frontends.python.codegen.generator_frame_moves import emit_frame_cells, emit_frame_move, emit_frame_moves, emit_frame_takes, moves_itself
from pcc.frontends.python.codegen.generator_expressions import is_generator_expression, with_first_iterable
from pcc.frontends.python.codegen.hoist_boxing import closure_boxed_parameters
from pcc.frontends.python.codegen.local_bound_lowering import (
    generator_bound_frame_names,
    generator_expression_binding_names,
    mark_local_bound,
    prepare_generator_boundness,
)
from pcc.frontends.python.codegen.return_lowering import emit_return_handoff
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.vthread_effect_analysis import vthread_delegate_frame_name, vthread_method_owner_for_funcdef, vthread_proven_direct_name_call, vthread_proven_export_method_call_key, vthread_proven_method_call_key, vthread_proven_suspension_call_key, vthread_unproven_method_call_key
from pcc.frontends.python.codegen.vthread_tcp_frame import TCP_ARGUMENTS, TCP_FIELDS

_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


_GENERATOR_OPERAND_ROOT_GROUP_SIZE = 16
_GENERATOR_TERMINAL_CLEAR_GROUP_SIZE = 16
# Performance admission only, not an ownership proof. Restrict additional
# park control flow to large static frames with many proven delegate sites;
# small hot request/scheduler functions keep their original inline saves.
_SHARED_DELEGATE_MIN_STATIC_SLOTS = 64
_SHARED_DELEGATE_MIN_SITES = 16


def generator_save_suffix_matches(plan, longest, start: int) -> bool:
    """Only contiguous owned entries with an exact common identity prefix.

    The retained plan owns its slot and flag objects until deferred emission;
    equal names or value equality do not prove the same activation owner.
    Excluded save indices and nonowned values keep the original inline path.
    """
    for offset, (index, slot, flag) in enumerate(plan):
        if index != start + offset or flag is None:
            return False
        if offset < len(longest):
            prior = longest[offset]
            if prior[0] != index or prior[1] is not slot or prior[2] is not flag:
                return False
    return True


def generator_operand_root_group(host, slot):
    """Find only this resume function's owning-operand registration group."""
    contexts = getattr(host, "_generator_ctx_stack", ())
    if not contexts or contexts[-1].get("resume_function") is not host.current_function:
        return None
    record = contexts[-1].get("operand_root_group_members", {}).get(id(slot))
    if record is None:
        return None
    if record[0] is not slot:
        raise L1CodegenError("generator operand root identity mismatch")
    return record[1]


def allocate_generator_operand_root(host, name):
    """Allocate one owning operand cell in a bounded, entry-rooted group.

    Group only the physical registrations. Each cell keeps its independent
    owned flag, error cleanup and generator heap-frame save/restore entry.
    The existing positive-count map ABI traces contiguous pointer cells.
    Every map is fixed at 16 cells. Unused tail cells remain initialized NULL;
    neither text nor compact IR observes a map initializer changing later.
    """
    contexts = getattr(host, "_generator_ctx_stack", ())
    if not contexts or contexts[-1].get("resume_function") is not host.current_function:
        raise L1CodegenError("generator operand group requires its resume function")
    ctx = contexts[-1]
    groups = ctx.setdefault("operand_root_groups", [])
    members = ctx.setdefault("operand_root_group_members", {})
    group = groups[-1] if groups else None
    if group is not None and not (0 <= group["used"] <= _GENERATOR_OPERAND_ROOT_GROUP_SIZE):
        raise L1CodegenError("generator operand group index out of range")
    if group is None or group["used"] == _GENERATOR_OPERAND_ROOT_GROUP_SIZE:
        slots_type = ir.ArrayType(_CSTR, _GENERATOR_OPERAND_ROOT_GROUP_SIZE)
        base = host._alloca_in_entry(slots_type, name=host._fresh("gen.operand.roots"))
        # _fresh strips leading punctuation. Restore the reserved descriptor
        # prefix outside it so object shards retain this map's initializer.
        frame_map = ir.GlobalVariable(
            host.module, _I32, name="." + host._fresh("pcc.gc.frame.map.gen.operands"),
        )
        frame_map.linkage = "internal"
        frame_map.global_constant = True
        frame_map.initializer = ir.Constant(_I32, _GENERATOR_OPERAND_ROOT_GROUP_SIZE)
        saved_block = host.builder._block
        host._position_at_entry_hoist_point()
        # Initialize every address before the group's single entry. Do not
        # use empty padding instead of releasing any populated owner cell.
        for index in range(_GENERATOR_OPERAND_ROOT_GROUP_SIZE):
            cell = host.builder.gep(
                base, [ir.Constant(_I32, 0), ir.Constant(_I32, index)],
                name=host._fresh("gen.operand.empty.cell"),
            )
            host.builder.store(ir.Constant(_CSTR, None), cell)
        host.builder.position_at_end(saved_block)
        group = {"base": base, "map": frame_map, "used": 0, "registered": False}
        groups.append(group)
    index = group["used"]
    saved_block = host.builder._block
    host._position_at_entry_hoist_point()
    slot = host.builder.gep(
        group["base"], [ir.Constant(_I32, 0), ir.Constant(_I32, index)], name=name,
    )
    host.builder.position_at_end(saved_block)
    group["used"] = index + 1
    members[id(slot)] = (slot, group, index)
    return slot


def _generator_borrowed_frame_map(host, count: int) -> ir.GlobalVariable:
    name = ".pcc.gc.frame.map.borrowed." + str(count)
    existing = host.module.globals.get(name)
    if isinstance(existing, ir.GlobalVariable):
        return existing
    frame_map = ir.GlobalVariable(host.module, _I32, name=name)
    frame_map.linkage = "internal"
    frame_map.global_constant = True
    frame_map.initializer = ir.Constant(_I32, -count)
    return frame_map


def emit_generator_borrowed_owner_retirement(host) -> None:
    """Retire the resume body's private borrowed copies after their last use.

    Unregistering the root group does not erase its stack payload. A later
    conservative scan can revisit this returned frame and retain a generator
    through that stale pair. These are borrowed cells, so retirement needs no
    decref or runtime call. Patch the completed body before activation guards
    add a failure return that never initialized the pair.
    """
    ctx = host._generator_ctx_stack[-1]
    fn = ctx["resume_function"]
    for block in fn.blocks:
        if not block._instrs:
            continue
        terminator = block._instrs[-1]
        if host._instruction_opname_text(terminator) not in ("ret", "ret void", "ret_void"):
            continue
        builder = ir.IRBuilder(block)
        builder.position_before(terminator)
        builder.store(ir.Constant(_CSTR, None), ctx["gen_root"])
        builder.store(ir.Constant(_CSTR, None), ctx["frame_root"])


def register_generator_operand_root(host, name, slot, flag) -> None:
    """Give one generated operand the same persistent lifetime as a local.

    The wrapper is emitted after the resume body, so extending frame_names
    here also extends its fixed-size heap frame. Each resume restores every
    such owner before switching to a continuation; an entry alloca alone
    would be empty when execution resumes after its original definition.
    """
    ctx = host._generator_ctx_stack[-1]
    index = len(ctx["frame_slots"])
    ctx["frame_names"].append(name)
    ctx["frame_slots"][name] = (index, slot)
    if "operand_restore_bb" in ctx:
        member = ctx.get("operand_root_group_members", {}).get(id(slot))
        group = generator_operand_root_group(host, slot)
        cell = member[2] if group is not None else -1
        ctx.setdefault("operand_restores", []).append((index, slot, flag, group, cell))
        return
    saved = host.builder._block
    # SwitchInstr is a wrapper, not an InstructionRecord. Anchor to the
    # dispatch block's actual terminator record, preserving any state read
    # before these restores and dominating every saved continuation edge.
    host.builder.position_before(ctx["dispatch_bb"]._instrs[-1])
    frame = host.builder.load(ctx["frame_root"], name=host._fresh("gen.operand.frame"))
    current = host._generator_frame_take(frame, index, host._fresh("gen.operand.restore"))
    host.builder.store(current, slot)
    host.builder.store(ir.Constant(_I1, 1), flag)
    host.builder.position_at_end(saved)


def bind_generator_operand_root(host, name):
    """Allocate an owned operand cell that the environment knows as ``name``."""
    slot = allocate_generator_operand_root(host, name)
    host.env[name] = (slot, _CSTR, DynType(name="dyn"))
    host._owned_local_names.add(name)
    host._owned_local_has_value.add(name)
    host._ensure_owned_local_gc_root(name, slot, _CSTR)
    flag = host._ensure_owned_local_flag(name, slot)
    # Empty counts as owned too: an output-slot runtime call can
    # publish an owner before reporting failure to its caller.
    host.builder.store(ir.Constant(_I1, 1), flag)
    register_generator_operand_root(host, name, slot, flag)
    return slot, flag


def _resumed_context(host):
    """The context of the resume function that is being written, or None."""
    contexts = getattr(host, "_generator_ctx_stack", ())
    if contexts and contexts[-1].get("resume_function") is host.current_function:
        return contexts[-1]
    return None


def take_generator_operand(host):
    """An operand cell that earlier code is done with, marked as owning, or None.

    Every cell is a place in the frame that each later suspension saves, so a
    body with new cells for each ``await`` grows with the square of their number.
    """
    ctx = host._generator_ctx_stack[-1]
    free = ctx.get("free_operands")
    if not free:
        return None
    slot = free.pop()
    host.builder.store(ir.Constant(_I1, 1), host._slot_call_root_record(slot)[1])
    note_generator_operand(ctx, slot)
    return slot


def note_generator_operand(ctx, slot) -> None:
    """The statement that is being written has this cell until it ends."""
    operands = ctx.get("statement_operands")
    if operands is not None:
        operands.append(slot)


def free_generator_operands(host, roots) -> None:
    """Let later code have these cells. They are empty on every way to it: what
    had them released or moved their owners, and so did its error exits."""
    ctx = _resumed_context(host)
    if ctx is None:
        return
    operands = ctx.get("statement_operands")
    free = ctx.setdefault("free_operands", [])
    for slot in roots:
        if not host._slot_call_root_is_registered(slot) or host._slot_call_only_reads(slot):
            continue
        _slot, flag, lifo = host._slot_call_root_record(slot)
        if flag is None or lifo:
            continue
        if operands is not None:
            ctx["statement_operands"] = operands = [one for one in operands if one is not slot]
        free.append(slot)


def begin_statement_operands(host, stmt):
    """Where a simple statement of a resume function collects its cells, or None.
    A statement inside of another one leaves them to that one."""
    ctx = _resumed_context(host)
    if (ctx is None or ctx.get("statement_operands") is not None
            or not isinstance(stmt, (Assign, AugAssign, ExprStmt, Return))):
        return None
    ctx["statement_operands"] = []
    return ctx


def end_statement_operands(host, ctx) -> None:
    operands = ctx["statement_operands"]
    ctx["statement_operands"] = None
    free_generator_operands(host, operands)


def emit_generator_operand_restores(host) -> None:
    """Restore in original order, batching only adjacent existing owning cells.

    Delaying emission until the body is complete gives a fixed count without
    mutating projected IR. Imports and other nongroup cells split a run. The
    scalar branch retains each original take/store/owned-flag sequence.
    """
    ctx = host._generator_ctx_stack[-1]
    saved = host.builder._block
    host.builder.position_at_end(ctx["operand_restore_bb"])
    records = ctx.get("operand_restores", [])
    cursor = 0
    while cursor < len(records):
        first = records[cursor]
        group = first[3]
        end = cursor + 1
        if (group is not None and group["registered"]
                and host._generator_frame_helper("get").name == "py_gen_frame_get"):
            while end < len(records) and end - cursor < _GENERATOR_OPERAND_ROOT_GROUP_SIZE:
                following = records[end]
                if (following[3] is not group
                        or following[0] != first[0] + end - cursor
                        or following[4] != first[4] + end - cursor):
                    break
                end += 1
        run = records[cursor:end]
        joined = None
        if len(run) > 1:
            frame = host.builder.load(ctx["frame_root"], name=host._fresh("gen.operand.frame"))
            taken = host.builder.call(
                host.runtime["py_gen_frame_take_group"],
                [frame, ir.Constant(_I64, first[0]), ir.Constant(_I64, len(run)),
                 host._as_gc_ptr(first[1], name=host._fresh("gen.operand.outputs"))],
                name=host._fresh("gen.operand.group.taken"),
            )
            fast = host.current_function.append_basic_block(host._fresh("gen.operand.group.owned"))
            slow = host.current_function.append_basic_block(host._fresh("gen.operand.scalar"))
            joined = host.current_function.append_basic_block(host._fresh("gen.operand.restored"))
            host.builder.cbranch(
                host.builder.icmp_signed("!=", taken, ir.Constant(_I64, 0)), fast, slow,
            )
            host.builder.position_at_end(fast)
            for _, _, flag, _, _ in run:
                host.builder.store(ir.Constant(_I1, 1), flag)
            host.builder.branch(joined)
            host.builder.position_at_end(slow)
        for index, slot, flag, _, _ in run:
            # The group can decline after parking. Never reuse the raw frame
            # SSA passed into it, or a preceding scalar take's raw receiver.
            frame = host.builder.load(ctx["frame_root"], name=host._fresh("gen.operand.frame"))
            current = host._generator_frame_take(frame, index, host._fresh("gen.operand.restore"))
            host.builder.store(current, slot)
            host.builder.store(ir.Constant(_I1, 1), flag)
        if joined is not None:
            host.builder.branch(joined)
            host.builder.position_at_end(joined)
        cursor = end
    host.builder.branch(ctx["dispatch_bb"])
    host.builder.position_at_end(saved)


def _inline_generator_frames(host) -> bool:
    # Only the managed-object frame helpers accept the coallocated frame view.
    return (
        host._generator_frame_helper("get").name == "py_gen_frame_get"
        and str(os.environ.get("PCC_INLINE_GENERATOR_FRAMES", "1")).strip().lower()
        in ("1", "true", "yes", "on")
        and str(os.environ.get("PCC_DISABLE_BULK_GENERATOR_FRAME_INIT", "0")).strip().lower()
        not in ("1", "true", "yes", "on")
    )


_SOURCE_GENERATOR = 33554432  # PY_FLAG_GEN_SOURCE
_MAY_PARK = 1048576


def _generator_role_flags(host, fd) -> int:
    """What the header of a new generator of ``fd`` says besides its frame.

    Source generators preserve their parking effect marker, but a
    virtual-thread call must return them as data instead of delegating.
    Explicit continuation factories keep their established protocol.
    """
    flags = 0
    if funcdef_has_source_yield(fd) and not host._funcdef_is_continuation_factory(fd):
        flags |= _SOURCE_GENERATOR
    if (id(fd) in getattr(host, "_vthread_may_park_func_ids", set())
            or id(fd) in getattr(host, "_vthread_may_park_method_ids", set())):
        flags |= _MAY_PARK
    return flags


def _arguments_fill_the_frame(host, fn, parameters, frame_names, boxed) -> bool:
    """Whether the arguments of ``fn`` are objects that are the first cells of
    its generator's frame as they are, so that py_gen_make can put them there."""
    if not _inline_generator_frames(host) or host._generator_frame_helper("set").name != "py_gen_frame_set":
        return False
    names = [parameter.name for parameter in parameters]
    if TCP_ARGUMENTS[0] in frame_names or names != frame_names[:len(names)] or len(fn.args) != len(names):
        return False
    if len(frame_names) >= 1 << 20:
        return False
    for argument, parameter in zip(fn.args, parameters):
        if not isinstance(argument.type, ir.PointerType) or isinstance(parameter.annotation, RawPointerType):
            return False
        if parameter.name in boxed:
            return False
    return True


def _emit_generator_from_frame(
    host, fd, fn, runtime_args, argument_roots, argument_slots, frame_names, source_frame_count,
    boxed_param_names, resume_fn, descriptor, role_flags,
) -> None:
    """Make the generator in steps: its frame, each argument as the object that
    the frame holds, and then the object with its code."""
    bulk_frame_init = str(
        os.environ.get("PCC_DISABLE_BULK_GENERATOR_FRAME_INIT", "0") or "0"
    ).strip().lower() not in ("1", "true", "yes", "on")
    if TCP_ARGUMENTS[0] in frame_names:
        frame = host.builder.call(
            host.runtime["py_gen_inline_frame_new_sized"],
            [ir.Constant(_I64, len(frame_names)), ir.Constant(_I64, len(TCP_FIELDS))],
            name=host._fresh("gen.frame"),
        )
    elif bulk_frame_init:
        frame = host.builder.call(
            host.runtime["py_gen_inline_frame_new" if _inline_generator_frames(host) else "py_gen_frame_new"],
            [ir.Constant(_I64, len(frame_names))],
            name=host._fresh("gen.frame"),
        )
    else:
        frame = host.builder.call(
            host.runtime["py_list_new"],
            [ir.Constant(_I64, 0)],
            name=host._fresh("gen.frame"),
        )
    # The private frame is an owned construction temporary until gen_new
    # retains it. Root and pin only this construction lease.
    frame_slot = host._alloca_in_entry(_CSTR, name=host._fresh("gen.wrapper.frame"), init_null=True)
    host.builder.call(host.runtime["pcc_gc_store_root_take"], [frame_slot, frame])
    host._emit_current_gc_frame_enter_lifo(host._gc_one_slot_frame_map(), frame_slot)
    arg_by_name = {
        ast_arg.name: (ir_arg, ast_arg)
        for ir_arg, ast_arg in zip(fn.args, runtime_args)
    }
    none_gv = declare_runtime_global(host.module, "py_None")
    none_obj = host.builder.load(none_gv, name=host._fresh("gen.none"))
    empties_operands = bulk_frame_init and host._generator_frame_helper("set").name == "py_gen_frame_set"
    if empties_operands and len(frame_names) > source_frame_count:
        host.builder.call(
            host.runtime["py_gen_frame_empty_from"],
            [frame, ir.Constant(_I64, source_frame_count)],
        )
    for frame_index, name in enumerate(frame_names):
        arg_entry = arg_by_name.get(name)
        cell = None
        if arg_entry is None:
            if frame_index >= source_frame_count:
                # An unpublished call result is NULL, not the Python None
                # object. The slot-call ABI requires an actually empty
                # destination on first entry and after suspension.
                if empties_operands:
                    continue
                obj = ir.Constant(_CSTR, None)
            elif bulk_frame_init:
                continue
            else:
                obj = none_obj
        else:
            ir_arg, ast_arg = arg_entry
            if name in argument_slots:
                ir_arg = host.builder.load(
                    argument_slots[name], name=host._fresh("gen.argument.current")
                )
            obj = marshal.marshal_to_object(
                host.builder,
                host.module,
                host.runtime,
                ir_arg,
                ast_arg.annotation or DynType(name="dyn"),
            )
            if name in boxed_param_names:
                cell = host.builder.call(
                    host.runtime["py_list_new"],
                    [ir.Constant(_I64, 0)],
                    name=host._fresh(f"{name}.cell"),
                )
                host.builder.call(host.runtime["py_list_append"], [cell, obj])
                obj = cell
        if bulk_frame_init:
            host.builder.call(
                host._generator_frame_helper("set"),
                [frame, ir.Constant(_I64, frame_index), obj],
            )
        else:
            host.builder.call(host.runtime["py_list_append"], [frame, obj])
        if cell is not None:
            host._gc_release(cell)

    resume_ptr = host.builder.bitcast(
        resume_fn,
        _CSTR,
        name=host._fresh(f"{fd.name}.resume.ptr"),
    )
    gen = host.builder.call(
        host.runtime["py_gen_from_inline_frame" if _inline_generator_frames(host) else "py_gen_new"],
        [resume_ptr, frame],
        name=host._fresh(f"{fd.name}.gen"),
    )
    host.builder.call(host.runtime["py_gen_set_code"], [gen, descriptor])
    if role_flags & _SOURCE_GENERATOR:
        source_gen_bb = host.current_function.append_basic_block(name=host._fresh("gen.source.role"))
        source_done_bb = host.current_function.append_basic_block(name=host._fresh("gen.source.done"))
        host.builder.cbranch(
            host.builder.icmp_unsigned("!=", gen, ir.Constant(_CSTR, None)),
            source_gen_bb, source_done_bb,
        )
        host.builder.position_at_end(source_gen_bb)
        flags_addr = host.builder.gep(gen, [ir.Constant(_I64, 12)])
        flags_ptr = host.builder.bitcast(flags_addr, _I32.as_pointer())
        host.builder.atomic_rmw("or", flags_ptr, ir.Constant(_I32, _SOURCE_GENERATOR), "monotonic")
        host.builder.branch(source_done_bb)
        host.builder.position_at_end(source_done_bb)
    if role_flags & _MAY_PARK:
        host.builder.call(host.runtime["py_gen_set_may_park"], [gen])
    # No unrooted result may survive the construction-owner cleanup.
    host._emit_gc_frame_leave_lifo_for_slot(frame_slot)
    owned_frame = host.builder.call(
        host.runtime["pcc_gc_take_slot"],
        [frame_slot],
        name=host._fresh("gen.wrapper.frame.take"),
    )
    host._gc_release(owned_frame)
    if argument_roots is not None:
        host._emit_gc_frame_leave_lifo_for_slot(argument_roots)
    host.builder.ret(gen)


def function_qualname(host, fd, class_info) -> str:
    """The ``__qualname__`` of ``fd``: ``outer.<locals>.inner`` for a
    hoisted nested def, ``Class.method`` for a method of ``class_info``, else
    its source name."""
    hoisted = getattr(host, "_hoisted_qualnames", {})
    if class_info is not None and fd.name not in hoisted:
        class_qualname = hoisted.get(class_info.name) or class_info.name
        if is_run_function(fd):
            return class_qualname
        return class_qualname + "." + public_method_name(_source_name(fd))
    return hoisted.get(fd.name) or _source_name(fd)


# The state word of a suspended generator (py_gen_state, py_gen_step,
# py_gen_delegate and py_gen_line): the state, whether a source generator waits
# there instead of yielding, one more than the frame index of what it awaits or
# yields from, the line, and whether the runtime may step that iterator while
# the function stays suspended (_gen_resume).
_STATE_BITS = 21
_WAITS = 1 << _STATE_BITS
_DELEGATE_SHIFT = _STATE_BITS + 1
_DELEGATE_BITS = 20
_LINE_BITS = 20
_PASSES = 1 << (_DELEGATE_SHIFT + _DELEGATE_BITS + _LINE_BITS)


def _state_word(host, state_id: int, delegate: int = -1, waits: bool = False, yield_layout=None) -> int:
    """What the generator keeps while it is suspended at ``state_id``: the
    state, whether it ``waits`` there, the frame index ``delegate`` of the
    iterator it waits for, if any, and the line that its frame object shows, or
    0 if it stands for C code, which has no frame."""
    if state_id >> _STATE_BITS or (delegate + 1) >> _DELEGATE_BITS:
        raise L1CodegenError("a generator function suspends in too many places")
    span = host.module.source_span
    line = int(span.line) if span is not None and not host._stands_for_c_code() else 0
    line = min(max(line, 0), (1 << _LINE_BITS) - 1)
    if yield_layout is not None:
        from pcc.proof.eqsat_yield import emit

        if waits or delegate != -1:
            raise L1CodegenError("an async yield cannot delegate or park")
        return emit(yield_layout, state_id, line)
    word = state_id | ((delegate + 1) << _DELEGATE_SHIFT) | (line << (_DELEGATE_SHIFT + _DELEGATE_BITS))
    return word | _WAITS if waits else word


def steps_can_wait(host) -> bool:
    """Whether the function being lowered waits while a generator it steps
    waits. A module without parking callables has no virtual thread to
    suspend; there the runtime rejects a step that waits."""
    if not getattr(host, "_generator_ctx_stack", ()) or host.current_func_def.is_async:
        return False
    return bool(getattr(host, "_vthread_may_park_func_names", None)
                or getattr(host, "_vthread_may_park_method_keys", None))


def delegation_passes(host) -> bool:
    """Whether the runtime may step the iterator of the ``yield from`` being
    lowered while the function stays suspended. The iterator then runs without
    the handlers of the function, and nothing can wait."""
    contexts = getattr(host, "_generator_ctx_stack", ())
    return bool(
        contexts and contexts[-1]["source_generator"] and _inline_generator_frames(host)
        and not steps_can_wait(host)
        and not any(entry[0] is host.current_function for entry in host._handled_exception_scopes)
    )


_GENERATOR_FREE_CALLS = frozenset(("range", "sorted", "list", "tuple", "set", "dict", "frozenset", "reversed"))


def begin_waiting_step(host):
    """Open the block of one step of a generator (py_gen_step).

    Returns the cell that the step's runtime call reads and writes, and the
    block; ``finish_waiting_step`` closes them.
    """
    waits = host._alloca_in_entry(_I64, name=host._fresh("gen.step.waits"))
    block = host.current_function.append_basic_block(host._fresh("gen.step"))
    host.builder.store(ir.Constant(_I64, 0), waits)
    host.builder.branch(block)
    host.builder.position_at_end(block)
    return waits, block


def finish_waiting_step(host, step, generator_slot, unwound, result_slot=None) -> None:
    """Continue after a step that did not wait; else wait and step again.

    ``generator_slot`` keeps the generator in the frame. An exception that
    ends the wait goes through the generator first, as if the wait had been
    raised in its body, and then to ``unwound``. ``result_slot`` is the root
    that the step's result was published into, if any.
    """
    waits, block = step
    fn = host.current_function
    wait = fn.append_basic_block(host._fresh("gen.step.wait"))
    unwind = fn.append_basic_block(host._fresh("gen.step.unwind"))
    done = fn.append_basic_block(host._fresh("gen.step.done"))
    host.builder.cbranch(
        host.builder.icmp_signed(
            "!=", host.builder.load(waits, name=host._fresh("gen.step.waiting")), ir.Constant(_I64, 0),
        ),
        wait, done,
    )
    host.builder.position_at_end(wait)
    if result_slot is not None:
        host.builder.call(
            host.runtime["pcc_gc_store_root"],
            [host._as_gc_ptr(result_slot), ir.Constant(_CSTR, None)],
        )
    host._emit_generator_yield_value(host._emit_none_literal(), resume_err_target=unwind)
    host.builder.store(ir.Constant(_I64, 1), waits)
    host.builder.branch(block)
    host.builder.position_at_end(unwind)
    waiting = host.builder.call(
        host.runtime["py_gen_unwind_child"],
        [
            host._generator_current_object(host._generator_ctx_stack[-1]),
            host.builder.load(generator_slot, name=host._fresh("gen.step.unwind.generator")),
        ],
        name=host._fresh("gen.step.unwind.waiting"),
    )
    host.builder.cbranch(
        host.builder.icmp_unsigned("!=", waiting, ir.Constant(_CSTR, None)), wait, unwound,
    )
    host.builder.position_at_end(done)


def _generator_captures(host, fd, class_info) -> tuple:
    if class_info is not None and fd.name not in host._hoisted_qualnames:
        return function_captures(host, fd, class_info.name)
    return function_captures(host, fd)


def emit_generator_context_leaves(host, ctx) -> None:
    """Detach the two stack records installed by this resume activation."""
    if "handled_records" in ctx:
        host.builder.call(
            host.runtime["py_handled_context_leave"],
            [host._as_gc_ptr(ctx["handled_records"]), ctx["handled_innermost"]],
        )


def emit_generator_terminal_frame_clear(host) -> None:
    """Retire only the heap cells of this compiler-owned generator frame.

    The generator and its frame container may outlive completion. The current
    activation still owns its restored locals; release saved heap-cell owners
    before those locals, with an updateable frame root.
    """
    ctx = host._generator_ctx_stack[-1]
    frame = host.builder.call(
        host.runtime["pcc_gc_load_ptr"],
        [ir.Constant(_CSTR, None), host._as_gc_ptr(ctx["frame_root"])],
        name=host._fresh("gen.terminal.frame"),
    )
    # The private factory always supplies a managed list frame.
    keeper = host._enter_container_temp_root(frame, host._fresh("gen.terminal.frame.keeper"))
    none = host._emit_none_literal()
    # Later-emitted operands can extend the frame after an earlier return
    # was lowered. Retire the actual fixed frame length, not the partial
    # compile-time inventory visible at this return site.
    length_helper = "py_gen_frame_len" if _inline_generator_frames(host) else "py_list_len"
    length = host.builder.call(host.runtime[length_helper], [frame])
    index_slot = host._alloca_in_entry(_I64, name=host._fresh("gen.terminal.index"))
    host.builder.store(ir.Constant(_I64, 0), index_slot)
    test = host.current_function.append_basic_block(host._fresh("gen.terminal.test"))
    clear = host.current_function.append_basic_block(host._fresh("gen.terminal.clear"))
    done = host.current_function.append_basic_block(host._fresh("gen.terminal.done"))
    if host._generator_frame_helper("set").name == "py_gen_frame_set":
        # This try primitive admits ONLY whole nonowning ranges (NULL,
        # tagged ints and actual None). Any heap cell leaves the original
        # serial remainder untouched, including its callback/error order.
        group_test = host.current_function.append_basic_block(host._fresh("gen.terminal.group.test"))
        group_try = host.current_function.append_basic_block(host._fresh("gen.terminal.group.try"))
        group_done = host.current_function.append_basic_block(host._fresh("gen.terminal.group.accepted"))
        host.builder.branch(group_test)
        host.builder.position_at_end(group_test)
        group_index = host.builder.load(index_slot)
        remaining = host.builder.sub(length, group_index, name=host._fresh("gen.terminal.remaining"))
        host.builder.cbranch(
            host.builder.icmp_signed(">=", remaining, ir.Constant(_I64, 2)),
            group_try, test,
        )
        host.builder.position_at_end(group_try)
        limit = ir.Constant(_I64, _GENERATOR_TERMINAL_CLEAR_GROUP_SIZE)
        count = host.builder.select(
            host.builder.icmp_signed("<", remaining, limit), remaining, limit,
            name=host._fresh("gen.terminal.group.count"),
        )
        current = host.builder.call(
            host.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), host._as_gc_ptr(keeper)],
            name=host._fresh("gen.terminal.group.frame.current"),
        )
        cleared = host.builder.call(
            host.runtime["py_gen_frame_clear_group"], [current, group_index, count],
            name=host._fresh("gen.terminal.group.cleared"),
        )
        host.builder.cbranch(
            host.builder.icmp_signed("==", cleared, ir.Constant(_I64, 1)),
            group_done, test,
        )
        host.builder.position_at_end(group_done)
        host.builder.store(host.builder.add(group_index, count), index_slot)
        host.builder.branch(group_test)
    else:
        host.builder.branch(test)
    host.builder.position_at_end(test)
    index = host.builder.load(index_slot)
    host.builder.cbranch(host.builder.icmp_signed("<", index, length), clear, done)
    host.builder.position_at_end(clear)
    current = host.builder.call(
        host.runtime["pcc_gc_load_ptr"],
        [ir.Constant(_CSTR, None), host._as_gc_ptr(keeper)],
        name=host._fresh("gen.terminal.frame.current"),
    )
    host.builder.call(host._generator_frame_helper("set"), [current, index, none])
    host.builder.store(host.builder.add(index, ir.Constant(_I64, 1)), index_slot)
    host.builder.branch(test)
    host.builder.position_at_end(done)
    if not (host.current_func_def is not None and getattr(host, "_runtime_threads_enabled", False)):
        host._emit_gc_frame_leave_lifo_for_slot(keeper)
    owned_frame = host.builder.call(
        host.runtime["pcc_gc_take_slot"],
        [host._as_gc_ptr(keeper)],
        name=host._fresh("gen.terminal.frame.take"),
    )
    host._gc_release(owned_frame)


def emit_generator_may_park_call(
    host,
    expr: Call,
    callee_name: str,
    *,
    fn=None,
    ast_func_def: Optional[FuncDef] = None,
    effect_proven: bool = False,
) -> Optional[ir.Value]:
    """Delegate one ordinary call to a transitive ``may_park`` generator.

    Effect analysis has already changed both caller and callee to the existing
    native generator ABI.  This routine supplies the missing transparent-call
    bridge: it drives the child until it yields or completes, forwards each
    suspension through the parent, and returns ``StopIteration.value`` in the
    source expression's semantic representation.

    The child generator lives in a hidden managed frame slot.  Consequently a
    parent suspension never leaves the only live child reference in an SSA
    temporary or raw stack address, and relocating collectors can update it
    through the normal generator-frame/root contract.
    """
    if len(getattr(host, "_generator_ctx_stack", ())) == 0:
        return None
    if not effect_proven:
        may_park_names = getattr(host, "_vthread_may_park_func_names", set())
        if callee_name not in may_park_names:
            return None
        current_fd = getattr(host, "current_func_def", None)
        if (
            current_fd is None
            or vthread_proven_direct_name_call(
                current_fd,
                expr,
                may_park_names,
                getattr(host, "_vthread_binding_cache", None),
            )
            is None
        ):
            return None
    elif callee_name == "pcc.virtual_thread.call":
        current_fd = getattr(host, "current_func_def", None)
        if (
            current_fd is None
            or vthread_proven_suspension_call_key(
                host.ast_module,
                current_fd,
                expr,
                getattr(host, "_vthread_binding_cache", None),
            )
            != "pcc.virtual_thread.call"
        ):
            return None
    if fn is None:
        fn = host.functions.get(callee_name)
    if fn is None:
        return None
    if ast_func_def is None:
        ast_func_def = host._find_user_funcdef(callee_name)
    if ast_func_def is None:
        return None
    if funcdef_has_source_yield(ast_func_def):
        # An ordinary call that returns the generator: its body waits while
        # the generator is stepped.
        return None
    if ast_func_def.is_async:
        raise L1CodegenError(
            "may_park delegation does not accept async function "
            + repr(callee_name)
        )

    child = host._emit_direct_user_function_call(
        display_name=callee_name,
        fn=fn,
        ast_func_def=ast_func_def,
        args=expr.args,
        kwargs=expr.kwargs,
    )
    return emit_generator_may_park_child(
        host,
        expr,
        callee_name,
        child,
        may_be_generator=effect_proven,
    )


def _release_may_park_arg_provenance(host, pinned_arg_provenance) -> None:
    for value, managed, raw, owned in pinned_arg_provenance:
        if managed:
            if owned:
                host._gc_release(
                    value,
                    host._release_context_label("method_call_arg"),
                )
        elif raw and owned:
            raise L1CodegenError(
                "raw method argument cannot carry pcc ownership"
            )


def emit_generator_may_park_sync(
    host,
    expr: Call,
    callee_name: str,
    child: ir.Value,
    pinned_arg_provenance=(),
) -> ir.Value:
    """Run a ``may_park`` child to completion for a synchronous caller.

    A resumable caller forwards the child's suspensions
    (``emit_generator_may_park_child``).  The module body, or any function
    that is not itself resumable, has no parent to forward them to; such a
    call used to hand the raw child generator to user code as its value, so
    the callee's body never ran.  ``py_gen_run_may_park_sync`` finishes the
    child (outside a virtual thread every parking primitive blocks) and
    returns an owned ``StopIteration.value``.
    """
    result = host.builder.call(
        host.runtime["py_gen_run_may_park_sync"],
        [child],
        name=host._fresh("vthread.sync.result"),
    )
    result_ty = getattr(expr, "ty", None)
    sink = None
    if (result_ty is not None and not isinstance(result_ty, NoneType)
            and host._is_object(result_ty)
            and not host._is_valueclass_payload_type(result_ty)):
        sink = host._vthread_publish_owned_result(expr, result, "may_park result")
    host._gc_release(child)
    _release_may_park_arg_provenance(host, pinned_arg_provenance)
    host._emit_post_call_err_check(host._expr_span_or_none(expr))

    if result_ty is None or isinstance(result_ty, NoneType):
        host._gc_release(result)
        return host._emit_none_literal()
    if host._is_valueclass_payload_type(result_ty):
        payload = host._emit_object_to_valueclass_payload(result, result_ty)
        if payload is None:
            raise L1CodegenError(
                "may_park call cannot restore value payload from "
                + repr(callee_name)
            )
        host._emit_post_call_err_check(host._expr_span_or_none(expr))
        host._gc_release(result)
        return payload
    if host._is_object(result_ty):
        if sink is None:
            host._note_owned_object_value(result)
        return host._vthread_owned_result_value(sink, result, "vthread.sync.value")
    native_result = marshal.marshal_from_object(
        host.builder,
        host.module,
        host.runtime,
        result,
        result_ty,
    )
    host._emit_post_call_err_check(host._expr_span_or_none(expr))
    host._gc_release(result)
    return native_result


def _delegated_park_handoff_slot(host):
    """One activation-only owner cell for a delegate's fresh yielded result.

    Unlike the persistent child-frame slot, this cell is never saved: its
    sole nonnull store lies on a park edge and that edge has no continuation
    or error branch before the existing yielded-result take. Each resume
    activation initializes it to NULL and registers it before any body call.
    """
    ctx = host._generator_ctx_stack[-1]
    if (ctx.get("frame_slot_prefix_count", 0) < _SHARED_DELEGATE_MIN_STATIC_SLOTS
            or ctx.get("delegate_site_count", 0) < _SHARED_DELEGATE_MIN_SITES
            or str(os.environ.get("PCC_GENERATOR_SHARED_FRAME_SAVE", "1") or "1").strip() == "0"
            or str(os.environ.get("PCC_GENERATOR_SHARED_EXIT", "1") or "1").strip() == "0"
            or any(entry[0] is host.current_function for entry in host._handled_exception_scopes)
            or host._generator_frame_helper("set").name != "py_gen_frame_set"):
        return None
    for record in host._fn_valueclass_payload_root_slots.get(host.current_function.name, ()):
        if not record[3]:
            return None
    # A park that cannot share its exact leading save plan buys nothing
    # from this extra registered cell. Check the same conservative flag
    # inventory before allocating it; the save emitter validates again.
    prefix_count = ctx["frame_slot_prefix_count"]
    skipped = ctx.get("cpy_skip_save_names", ())
    for name, (index, slot) in ctx["frame_slots"].items():
        if index >= prefix_count:
            break
        if (name in skipped or name not in host._owned_local_names
                or name not in host._owned_local_has_value
                or host._owned_local_flag_allocas.get(name) is not slot
                or host._owned_local_flag_slots.get(name) is None):
            return None
    entry = ctx.get("delegated_park_handoff")
    if entry is not None:
        name, slot = entry
        # Structured lowering may restore a cloned lexical environment.
        # The activation root registry owns the original slot, regardless.
        if name not in host.env:
            host.env[name] = (slot, _CSTR, DynType(name="dyn"))
        return slot
    name = host._fresh("gen.delegate.handoff")
    slot = host._alloca_in_entry(_CSTR, name=name, init_null=True)
    host.env[name] = (slot, _CSTR, DynType(name="dyn"))
    # This slot is an owning frame root while the yielded value crosses the
    # save/cleanup calls. It is not a source local or a persistent operand:
    # ordinary local cleanup must not drop the owner before the handoff.
    host._ensure_local_gc_frame_root(name, slot, _CSTR, host._gc_one_slot_frame_map())
    ctx["delegated_park_handoff"] = (name, slot)
    return slot


def emit_generator_may_park_child(
    host,
    expr: Call,
    callee_name: str,
    child: ir.Value,
    pinned_arg_provenance=(),
    child_already_rooted: bool = False,
    may_be_generator: bool = False,
) -> ir.Value:
    """Drive an already-created child continuation through its parent.

    ``may_be_generator`` is for a callee whose body another module compiles:
    the call of a source generator there returns the generator itself.
    """
    if len(getattr(host, "_generator_ctx_stack", ())) == 0:
        if child_already_rooted:
            raise L1CodegenError(
                "may_park child delegation requires a generator parent: "
                + callee_name
            )
        return emit_generator_may_park_sync(
            host,
            expr,
            callee_name,
            child,
            pinned_arg_provenance,
        )
    child_slot, initial_child_root_ptr = generator_may_park_child_slot(
        host, expr, callee_name
    )
    if not child_already_rooted:
        host.builder.call(
            host.runtime["pcc_gc_store_root"],
            [initial_child_root_ptr, child],
        )
        # The root store retained the replacement and released the slot's prior
        # owner. Consume the direct call's owned temporary so the hidden slot
        # is the single local owner.
        host._gc_release(child)
    # Direct method calls pin receiver/argument temporaries across the call.
    # Keep those pins until the returned child has entered its traced frame
    # slot; releasing them earlier would put the only child reference in SSA
    # across collector-visible cleanup calls.
    _release_may_park_arg_provenance(host, pinned_arg_provenance)
    if may_be_generator:
        return host._drive_or_take_frame_result(
            expr, callee_name, child_slot, initial_child_root_ptr, True,
        )

    parent_fn = host.current_function
    next_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.next")
    )
    yielded_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.yielded")
    )
    stopped_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.stopped")
    )
    returned_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.returned")
    )
    unreturned_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.unreturned")
    )
    fast_completed = str(
        os.environ.get("PCC_FAST_COMPLETED_CONTINUATIONS", "1") or "1"
    ).strip().lower() in ("1", "true", "yes", "on")
    # The returned and immediate completions join here.
    result_ready_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.result.ready")
    )
    returned_slot = host._alloca_in_entry(
        _I64, name=host._fresh("vthread.delegate.returned.flag")
    )

    host.builder.branch(next_bb)
    host.builder.position_at_end(next_bb)
    current_child = host.builder.load(
        child_slot,
        name=host._fresh("vthread.delegate.child"),
    )
    if fast_completed:
        immediate = host.builder.call(
            host.runtime["py_gen_take_completed"],
            [current_child],
            name=host._fresh("vthread.delegate.completed.borrowed"),
        )
        is_immediate = host.builder.icmp_unsigned(
            "!=", immediate, ir.Constant(_CSTR, None),
            name=host._fresh("vthread.delegate.completed.ready"),
        )
        immediate_bb = parent_fn.append_basic_block(
            name=host._fresh("vthread.delegate.completed.capture")
        )
        step_bb = parent_fn.append_basic_block(
            name=host._fresh("vthread.delegate.step")
        )
        host.builder.cbranch(is_immediate, immediate_bb, step_bb)
        host.builder.position_at_end(immediate_bb)
        # The generator still owns its borrowed value. Capture it before
        # this retaining root store releases the generator in the same slot.
        host.builder.call(
            host.runtime["pcc_gc_store_root"],
            [host._as_gc_ptr(child_slot), immediate],
        )
        host.builder.branch(result_ready_bb)
        host.builder.position_at_end(step_bb)
        current_child = host.builder.call(
            host.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), host._as_gc_ptr(child_slot)],
            name=host._fresh("vthread.delegate.step.child"),
        )
    # The child's return is delivered to this driver, not raised as a
    # StopIteration: then the result is a new reference to the value.
    yielded = host.builder.call(
        host.runtime["py_gen_next_direct"],
        [current_child, host._as_gc_ptr(returned_slot)],
        name=host._fresh("vthread.delegate.value"),
    )
    returned = host.builder.load(
        returned_slot, name=host._fresh("vthread.delegate.returned.value")
    )
    host.builder.cbranch(
        host.builder.icmp_signed(
            "!=", returned, ir.Constant(_I64, 0),
            name=host._fresh("vthread.delegate.is_returned"),
        ),
        returned_bb,
        unreturned_bb,
    )
    host.builder.position_at_end(returned_bb)
    # The slot takes this owner and releases the completed child.
    host.builder.call(
        host.runtime["pcc_gc_store_root_take"],
        [host._as_gc_ptr(child_slot), yielded],
    )
    host.builder.branch(result_ready_bb)
    host.builder.position_at_end(unreturned_bb)
    is_stopped = host.builder.icmp_unsigned(
        "==",
        yielded,
        ir.Constant(_CSTR, None),
        name=host._fresh("vthread.delegate.is_stopped"),
    )
    host.builder.cbranch(is_stopped, stopped_bb, yielded_bb)

    host.builder.position_at_end(yielded_bb)
    outer_err_target = getattr(host, "_try_err_block", None)
    if outer_err_target is None:
        outer_err_target = host._ensure_fn_err_exit()
    child_unwind_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.child.unwind")
    )
    handoff_slot = _delegated_park_handoff_slot(host)
    if handoff_slot is not None:
        # From py_gen_next_direct's fresh owner to this edge the only
        # emitted instructions are scalar loads, comparisons and branches.
        # No intervening call may collect, finalize, or inspect the value.
        # The cell starts NULL on every activation and every publication
        # terminates in exactly one take; a raw store transfers this owner.
        host.builder.store(yielded, handoff_slot)
    # The child's step parks here, and so does its cleanup while the child is
    # being unwound (child_unwind_bb below).
    park_bb = parent_fn.append_basic_block(name=host._fresh("vthread.delegate.park"))
    yielded_end = host.builder._block
    host.builder.branch(park_bb)
    host.builder.position_at_end(park_bb)
    parked = host.builder.phi(_CSTR, name=host._fresh("vthread.delegate.parked"))
    parked.add_incoming(yielded, yielded_end)
    host._emit_generator_yield_value(
        parked,
        resume_err_target=child_unwind_bb,
        result_slot=handoff_slot,
    )
    resume_ok_bb = host.builder._block
    host.builder.position_at_end(child_unwind_bb)
    unwind_child = host.builder.load(
        child_slot,
        name=host._fresh("vthread.delegate.child.unwind.value"),
    )
    # Cancellation passes its GeneratorExit on to the child, whose cleanup may
    # park again; the parent then parks with it and later resumes the child
    # like any other step. Other throws finish the child here.
    unwind_parked = host.builder.call(
        host.runtime["py_gen_unwind_child"],
        [
            host._generator_current_object(host._generator_ctx_stack[-1]),
            unwind_child,
        ],
        name=host._fresh("vthread.delegate.child.unwind.parked"),
    )
    unwound_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.child.unwound")
    )
    suspended_bb = parent_fn.append_basic_block(
        name=host._fresh("vthread.delegate.child.unwind.suspended")
    )
    host.builder.cbranch(
        host.builder.icmp_unsigned(
            "!=", unwind_parked, ir.Constant(_CSTR, None),
            name=host._fresh("vthread.delegate.child.unwind.is_suspended"),
        ),
        suspended_bb,
        unwound_bb,
    )
    host.builder.position_at_end(suspended_bb)
    if handoff_slot is not None:
        host.builder.store(unwind_parked, handoff_slot)
    parked.add_incoming(unwind_parked, suspended_bb)
    host.builder.branch(park_bb)
    host.builder.position_at_end(unwound_bb)
    unwind_root_ptr = host._as_gc_ptr(
        child_slot,
        name=host._fresh("vthread.delegate.child.unwind.root"),
    )
    host.builder.call(
        host.runtime["pcc_gc_store_root"],
        [unwind_root_ptr, host._emit_none_literal()],
    )
    host.builder.branch(outer_err_target)
    host.builder.position_at_end(resume_ok_bb)
    if not host._builder_block_is_terminated():
        host.builder.branch(next_bb)

    host.builder.position_at_end(stopped_bb)
    # The child raised. A StopIteration is the body's own, not its return,
    # which py_gen_next_direct delivers.
    err_target = getattr(host, "_try_err_block", None)
    if err_target is None:
        err_target = host._ensure_fn_err_exit()
    host.builder.branch(err_target)

    host.builder.position_at_end(result_ready_bb)
    result_root_ptr = host._as_gc_ptr(
        child_slot, name=host._fresh("vthread.delegate.result.ready.root")
    )
    return generator_frame_result_value(
        host, expr, callee_name, child_slot, result_root_ptr,
    )


def generator_frame_result_value(
    host,
    expr: Call,
    callee_name: str,
    child_slot,
    result_root_ptr=None,
) -> ir.Value:
    """Return the call result held in ``child_slot`` as the call's value.

    The hidden frame slot owns the result object. An object result moves to
    an independent owner; another representation is restored from it, and
    the slot is cleared.
    """
    if result_root_ptr is None:
        result_root_ptr = host._as_gc_ptr(
            child_slot, name=host._fresh("vthread.delegate.result.root")
        )
    rooted_result = host.builder.call(
        host.runtime["pcc_gc_load_ptr"],
        [ir.Constant(_CSTR, None), result_root_ptr],
        name=host._fresh("vthread.delegate.result.rooted"),
    )

    result_ty = getattr(expr, "ty", None)
    if result_ty is None or isinstance(result_ty, NoneType):
        host.builder.call(
            host.runtime["pcc_gc_store_root"],
            [result_root_ptr, host._emit_none_literal()],
        )
        return host._emit_none_literal()
    if host._is_valueclass_payload_type(result_ty):
        payload = host._emit_object_to_valueclass_payload(
            rooted_result,
            result_ty,
        )
        if payload is None:
            raise L1CodegenError(
                "may_park call cannot restore value payload from "
                + repr(callee_name)
            )
        host._emit_post_call_err_check(expr.span)
        host.builder.call(
            host.runtime["pcc_gc_store_root"],
            [result_root_ptr, host._emit_none_literal()],
        )
        return payload
    if host._is_object(result_ty) or (
        isinstance(result_ty, IntType) and result_ty.name == "int"
        and host._int_exprs_are_boxed()
    ):
        # An ordinary call to an ``-> int`` function also returns the int
        # object there; the i64 lane has no room for a larger value.
        return take_generator_frame_result(host, expr, child_slot)
    native_result = marshal.marshal_from_object(
        host.builder,
        host.module,
        host.runtime,
        rooted_result,
        result_ty,
    )
    host._emit_post_call_err_check(expr.span)
    host.builder.call(
        host.runtime["pcc_gc_store_root"],
        [result_root_ptr, host._emit_none_literal()],
    )
    return native_result



def take_generator_frame_result(host, expr: Call, source_slot) -> ir.Value:
    """Publish an independent result owner before retiring a frame cell."""
    contexts = getattr(host, "_generator_ctx_stack", ())
    if (
        not contexts
        or contexts[-1].get("resume_function") is not host.current_function
        or not any(entry[1] is source_slot for entry in contexts[-1]["frame_slots"].values())
    ):
        raise L1CodegenError("continuation result has no authoritative frame owner")
    sink = host._slot_call_result_sink(expr)
    # This fixed result-publication region runs after the child's completion.
    # It lowers no AST, yields, or continuation entry. Its success take and
    # installed error cleanup both retire the lexical root before control
    # returns to the surrounding coroutine lowering.
    output = sink if sink is not None else host._new_slot_call_root(
        "vthread.result", synchronous_lexical=True,
    )
    previous = host._current_try_err_block()
    saved_cpy = host._cpy_operand_cleanup_block
    target = previous if previous is not None else host._ensure_fn_err_exit()
    try:
        if sink is None:
            host._try_err_block = host._slot_call_cleanup_block((output,), target)
            host._cpy_operand_cleanup_block = host._try_err_block
        # The retaining slot copy holds both authoritative cells under the
        # runtime graph lock. No borrowed result is wrapped after cleanup.
        host._slot_call_copy_source(output, source_slot, False, expr.span)
        host._slot_call_note_published(output)
        host.builder.call(
            host.runtime["pcc_gc_store_root"],
            [host._as_gc_ptr(source_slot), host._emit_none_literal()],
        )
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy
    if sink is None:
        return host._take_slot_call_root(output)
    return host.builder.load(output, name=host._fresh("vthread.result.current"))


def generator_may_park_child_slot(host, expr: Call, callee_name: str):
    """Return the compiler-managed frame slot for one delegation call site."""
    if len(getattr(host, "_generator_ctx_stack", ())) == 0:
        raise L1CodegenError(
            "may_park child delegation requires a generator parent: "
            + callee_name
        )
    ctx = host._generator_ctx_stack[-1]
    hidden_name = vthread_delegate_frame_name(expr, callee_name)
    frame_entry = ctx["frame_slots"].get(hidden_name)
    if frame_entry is None:
        planned = sorted(
            name for name in ctx["frame_slots"] if str(name).startswith("__pcc_vthread")
        )
        raise L1CodegenError(
            "may_park call missing managed child frame slot: " + callee_name
            + " (wanted " + hidden_name + "; planned delegation slots: "
            + (", ".join(planned) if planned else "none") + ")"
        )
    child_slot = frame_entry[1]
    # This address is reused by sibling retry, cleanup and resume blocks.  A
    # cast emitted at the current insertion point does not necessarily
    # dominate those blocks (the TCP observe/park/retry lowering exposed that
    # with the cast in one retry arm and uses in another).  Materialize the
    # stable frame-slot address in the function entry, before its terminator,
    # just like the entry GC-frame registration helpers do.
    saved_block = host.builder._block
    host._position_at_entry_hoist_point()
    root_ptr = host._as_gc_ptr(
        child_slot,
        name=host._fresh("vthread.delegate.child.root"),
    )
    host.builder.position_at_end(saved_block)
    return child_slot, root_ptr


def function_auto_park_role(host, fd: FuncDef) -> int:
    """The header role flag for ``fd``'s callable, or 0 for none.

    A returned continuation may be ordinary user data. Roles belong to the
    actual callable: auto-lifted functions and explicit continuation factories
    drive synchronously; source generators and async functions return data.
    """
    may_park = (id(fd) in getattr(host, "_vthread_may_park_func_ids", set())
                or id(fd) in getattr(host, "_vthread_may_park_method_ids", set()))
    if host._funcdef_is_transparent_call(fd):
        # A deferred caller's deferral passes through this wrapper to the
        # target its forward_call() returns.
        if may_park:
            raise L1CodegenError(
                "a pcc.virtual_thread.transparent_call wrapper must not park: " + fd.name
            )
        return 16777216
    if not may_park:
        return 0
    if host._funcdef_is_continuation_factory(fd):
        # The decorator's public contract is blocking-looking, including
        # first-class bound calls. Only explicit deferred contexts expose its
        # continuation to their resumable caller.
        return 67108864
    if fd.is_async or funcdef_has_source_yield(fd):
        return 0
    return 8388608


def function_header_flags(host, fd: FuncDef, qualname: str = "") -> int:
    """The header flags of ``fd``'s callable: its role, and its kind.

    The kind is what the source function is, however it is compiled:
    PY_FLAG_FUNC_ASYNC (0x200000) for an ``async def`` and PY_FLAG_FUNC_YIELDS
    (0x400000) for a ``yield`` of its own. A function that has the generator
    ABI because it may park has neither. A function of the module that
    ``__pcc_builtin_functions__`` names has PY_FLAG_FUNC_BUILTIN (0x20000000).
    """
    flags = function_auto_park_role(host, fd) | function_kind_flags(fd)
    if qualname == fd.name and qualname in host._builtin_function_names:
        flags |= 0x20000000
    return flags


def function_kind_flags(fd: FuncDef) -> int:
    # An async generator arrives as the ordinary function that
    # lower_async_generators made of it. That one ends by returning the
    # generator object; the coroutine inside it holds the marked yields.
    if fd.body:
        last = fd.body[len(fd.body) - 1]
        if (isinstance(last, Return) and isinstance(last.value, Call)
                and isinstance(last.value.func, Name)
                and last.value.func.ident == ASYNC_GENERATOR_HELPER):
            return 0x600000
    if fd.is_async:
        return 0x200000
    return 0x400000 if funcdef_has_source_yield(fd) else 0


def emit_function_auto_park_role(host, fd: FuncDef, function_object: ir.Value, qualname: str = "") -> None:
    """Mark the new callable with its role and kind, before any call."""
    role = function_header_flags(host, fd, qualname)
    if role == 0:
        return
    # A failed constructor returns NULL. The role write is guarded without a
    # helper call, so neither success nor failure inserts a new safepoint.
    mark = host.current_function.append_basic_block(host._fresh("func.role.mark"))
    done = host.current_function.append_basic_block(host._fresh("func.role.done"))
    present = host.builder.icmp_unsigned("!=", function_object,
                                         ir.Constant(function_object.type, None),
                                         name=host._fresh("func.role.present"))
    host.builder.cbranch(present, mark, done)
    host.builder.position_at_end(mark)
    flags_byte = host.builder.gep(function_object, [ir.Constant(_I64, 12)],
                                  name=host._fresh("func.role.flags.byte"))
    flags_ptr = host.builder.bitcast(flags_byte, _I32.as_pointer(),
                                    name=host._fresh("func.role.flags.ptr"))
    host.builder.atomic_rmw("or", flags_ptr, ir.Constant(_I32, role), "monotonic")
    host.builder.branch(done)
    host.builder.position_at_end(done)


def _dataclass_field_value(obj, field_name: str, default=None):
    return getattr(obj, field_name, default)


def _dataclass_field_names(obj):
    if obj is None:
        return ()
    if isinstance(obj, Call):
        return ("span", "ty", "func", "args", "kwargs", "operand_order", "is_set_literal", "builtin_callee")
    if isinstance(obj, Name):
        return ("span", "ty", "ident")
    if isinstance(obj, TupleExpr):
        return ("span", "ty", "elems")
    if isinstance(obj, Expr):
        # Native dataclasses do not expose CPython's reflection dictionary.
        # Use the shared AST schema so nested expressions retain their child
        # continuation slots in both the host and self-hosted compiler.
        return _ast_field_names(obj)
    if isinstance(obj, Assign):
        return ("span", "targets", "value", "annotation", "has_value")
    if isinstance(obj, AugAssign):
        return ("span", "target", "op", "value")
    if isinstance(obj, ExprStmt):
        return ("span", "expr")
    if isinstance(obj, If):
        return ("span", "cond", "body", "else_body")
    if isinstance(obj, While):
        return ("span", "cond", "body", "else_body")
    if isinstance(obj, For):
        return ("span", "target", "iter", "body", "else_body")
    if isinstance(obj, Return):
        return ("span", "value")
    if isinstance(obj, Try):
        return ("span", "body", "handlers", "else_body", "finally_body")
    if isinstance(obj, ExceptHandler):
        # ExceptHandler is not a Stmt, so without an entry here this table
        # answered () for it and the generic descent stopped at the handler
        # without ever reaching its body. Every collector built on this table
        # silently skipped `except` bodies: the frame-slot planner reserved no
        # delegation slot for an `await` inside a handler, and codegen then
        # failed with "may_park call missing managed child frame slot". One
        # caller had already worked around it by walking handlers by hand;
        # naming the fields fixes it for all of them.
        return ("span", "exc_type", "name", "body")
    if isinstance(obj, With):
        return ("span", "items", "body")
    if isinstance(obj, FuncDef):
        return (
            "span",
            "name",
            "args",
            "return_ty",
            "body",
            "decorators",
            "is_method",
            "is_async",
        )
    if isinstance(obj, ClassDef):
        return ("span", "name", "bases", "keywords", "body", "decorators")
    if isinstance(obj, Stmt):
        return _ast_field_names(obj)
    return ()


# A resumable function suspends inside an expression wherever a call parks:
# its resume edge enters after the park, where no SSA value computed before
# it is defined, and every operand Python evaluated before the park must keep
# that value. A simple statement therefore evaluates those operands, and the
# parking operand itself, into operand roots of the generator frame first, in
# Python evaluation order, and lowers the rest of the statement from them.

_SPILL_LITERALS = (IntLit, FloatLit, ComplexLit, BoolLit, NoneLit, StrLit, BytesLit)
_SPILL_WRAPPERS = ("*", "__starred__", "**")
_SPILL_COMPREHENSIONS = ("_list_comp", "_set_comp", "_dict_comp", "_gen_comp",
                         "_any_comp", "_all_comp", "_next_comp")
# Builtins that read a generator expression only up to the value they need. A
# parking one fills a list that then holds at most that value.
_SPILL_STOPPING_BUILTINS = {"any": "_any_comp", "all": "_all_comp", "next": "_next_comp"}
_SPILL_SCALAR_TYPES = (IntType, FloatType, BoolType, ComplexType)
# Receivers whose method lookup cannot observe argument evaluation.
_SPILL_FIXED_METHOD_TYPES = ("list", "dict", "set", "frozenset", "str", "bytes",
                             "bytearray", "tuple", "int", "float", "bool", "complex")


def looked_up_parking_method_key(host, call, fd, owner_class_name) -> Optional[str]:
    """The key of a method call that the resumable function ``fd`` makes on an
    object of unknown class, and that may find a parking method."""
    names = getattr(host, "_vthread_may_park_method_names", None)
    if (not names or fd is None
            or id(fd) not in getattr(host, "_vthread_may_park_func_ids", ())
            and id(fd) not in getattr(host, "_vthread_may_park_method_ids", ())):
        return None
    return vthread_unproven_method_call_key(
        call, names, host.ast_module, getattr(host, "_native_module_exports", None),
        owner_class_name, fd, getattr(host, "_vthread_binding_cache", None),
    )


def _iterable_may_wait(iterable) -> bool:
    """Whether a comprehension over ``iterable`` has to be a loop statement,
    whose steps can wait: not for a type or a call that names no generator."""
    if not isinstance(getattr(iterable, "ty", None), DynType):
        return False
    if isinstance(iterable, Call):
        func = iterable.func
        if isinstance(func, Name):
            return not iterable.builtin_callee and func.ident not in _GENERATOR_FREE_CALLS
        return not (isinstance(func, Attr) and func.name in ("items", "keys", "values"))
    return True


def module_function_parking_key(host, func: Attr) -> Optional[str]:
    """The key of ``module.function`` when that function can park, else None."""
    export = host._native_module_expr_export_info(func.obj, func.name, True)
    if export is None or export[1].get("kind") != "function" or not export[1].get("may_park", False):
        return None
    return export[0] + "." + func.name


def generator_call_suspends(host, node, fd, owner_class_name) -> bool:
    """Whether ``node`` can park its resumable caller.

    The classification is frame planning's: source yields and awaits,
    virtual-thread primitives and callbacks, proven may-park functions and
    methods, and (in a module with parking callables) threading primitives
    that park through their receiver.
    """
    if not isinstance(node, Call):
        return False
    if host._yield_sentinel_call(node) is not None:
        return True
    func = node.func
    if isinstance(func, Name) and func.ident == "__await__":
        return True
    clauses = _spill_comprehension_clauses(node)
    if clauses is not None and steps_can_wait(host):
        for _target, iterable, _conditions in clauses:
            if _iterable_may_wait(iterable):
                return True
    if host._vthread_suspension_call(node, fd):
        return True
    if host._vthread_dynamic_callback_call(node, fd):
        return True
    cache = getattr(host, "_vthread_binding_cache", None)
    may_park_names = getattr(host, "_vthread_may_park_func_names", set())
    may_park_method_keys = getattr(host, "_vthread_may_park_method_keys", set())
    if isinstance(func, Name):
        if (func.ident == "next" and node.args and steps_can_wait(host)
                and not host._iterator_builtin_is_shadowed("next")):
            return True
        return vthread_proven_direct_name_call(fd, node, may_park_names, cache) is not None
    if isinstance(func, Attr):
        receiver_type = getattr(getattr(func.obj, "ty", None), "name", "")
        if (func.name in ("acquire", "wait", "join")
                and (may_park_names or may_park_method_keys)
                and not isinstance(func.obj, StrLit) and not isinstance(func.obj, BytesLit)
                and receiver_type not in ("str", "bytes")):
            return True
        if vthread_proven_method_call_key(
            node,
            owner_class_name,
            may_park_method_keys,
            host.ast_module,
            fd,
            proof_cache=cache,
        ) is not None:
            return True
        return (vthread_proven_export_method_call_key(
            node, getattr(host, "_native_module_exports", None), host.ast_module, cache,
        ) is not None or module_function_parking_key(host, func) is not None
            or looked_up_parking_method_key(host, node, fd, owner_class_name) is not None)
    return False


def generator_expr_suspends(host, expr, fd, owner_class_name) -> bool:
    """Whether evaluating ``expr`` can park its resumable function."""
    work = [expr]
    while work:
        node = work.pop()
        if node is None:
            continue
        if isinstance(node, tuple):
            for item in node:
                work.append(item)
            continue
        if isinstance(node, FuncDef) or isinstance(node, ClassDef) or isinstance(node, Lambda):
            continue
        if isinstance(node, Call) and generator_call_suspends(host, node, fd, owner_class_name):
            return True
        for field in _dataclass_field_names(node):
            if field != "span" and field != "ty":
                work.append(_dataclass_field_value(node, field, None))
    return False


def _spill_operand_suspends(host, operand) -> bool:
    fd, owner = _spill_function(host)
    return generator_expr_suspends(host, operand, fd, owner)


def _spill_wrapped_operand(node):
    if (isinstance(node, Call) and isinstance(node.func, Name)
            and node.func.ident in _SPILL_WRAPPERS
            and len(node.args) == 1 and not node.kwargs):
        return node.args[0]
    return None


def _spill_placeholder(host, operand, state):
    """Record ``operand`` for evaluation into a frame root; return its name."""
    ty = getattr(operand, "ty", None)
    if isinstance(ty, RawPointerType) or (ty is not None and host._is_valueclass_payload_type(ty)):
        state["refused"] = True
        return operand
    if ty is None or isinstance(ty, _SPILL_SCALAR_TYPES):
        # A root holds the boxed object of a scalar operand.
        ty = DynType(name="dyn")
    ident = host._fresh("pcc.spill")
    state["hoists"].append((ident, operand))
    return Name(span=operand.span, ty=ty, ident=ident)


def _spill_ordered(host, operands, fd, owner, state):
    """Spill every operand up to the last one that can park; None if none can."""
    last = -1
    for index, operand in enumerate(operands):
        if operand is None:
            continue
        inner = _spill_wrapped_operand(operand)
        if generator_expr_suspends(host, inner if inner is not None else operand, fd, owner):
            last = index
    if last < 0:
        return None
    for index, operand in enumerate(operands):
        if (index < last and _spill_wrapped_operand(operand) is not None
                and operand.func.ident == "**"):
            # The keyword binder must expand and merge this mapping before
            # the later operand, including duplicate-key errors. Leave this
            # group intact; its nested values spill at their operand boundary.
            # Do not refuse the enclosing plan: its earlier receiver/operands
            # still need roots while this entire call is evaluated.
            return None
    result = []
    for index, operand in enumerate(operands):
        if operand is None or index > last or state["refused"]:
            result.append(operand)
            continue
        inner = _spill_wrapped_operand(operand)
        if inner is not None and index < last:
            # Python expands the iterable before the later park: spill a
            # list of its items then, and expand that list afterwards.
            starred = Call(span=operand.span, ty=operand.ty, func=operand.func,
                           args=(_spill_normalize(host, inner, fd, owner, state),), kwargs=())
            items = ListExpr(span=operand.span, ty=ListType(name="list", elem=DynType(name="dyn")),
                             elems=(starred,))
            result.append(Call(span=operand.span, ty=operand.ty, func=operand.func,
                               args=(_spill_placeholder(host, items, state),), kwargs=()))
            continue
        target = inner if inner is not None else operand
        if index < last and isinstance(target, _SPILL_LITERALS):
            result.append(operand)
            continue
        spilled = _spill_placeholder(
            host, _spill_normalize(host, target, fd, owner, state), state,
        )
        if inner is not None:
            spilled = Call(span=operand.span, ty=operand.ty, func=operand.func,
                           args=(spilled,), kwargs=())
        result.append(spilled)
    return result


def _spill_static_namespace(host, obj) -> bool:
    """A module or class whose attribute lowering is static, not a value."""
    if not isinstance(obj, Name) or obj.ident in host.env:
        return False
    if host._native_module_name_for_object_expr(obj) is not None:
        return True
    ident = obj.ident
    for aliases in (
        getattr(host, "_native_builtin_module_aliases", {}),
        getattr(host, "_native_module_aliases", {}),
        getattr(host, "_native_module_object_aliases", {}),
    ):
        if ident in aliases:
            return True
    return ident in host.class_lowering.classes


def _spill_receiver_lookup_is_fixed(host, obj) -> bool:
    """Whether the method lookup on ``obj`` may follow argument evaluation."""
    if host._class_hint_for_expr(obj) is not None:
        return True
    ty = getattr(obj, "ty", None)
    return ty is not None and getattr(ty, "name", "") in _SPILL_FIXED_METHOD_TYPES


def _spill_stopping_builtin(host, call, state):
    """``any``, ``all`` or ``next`` of a generator expression that parks."""
    func = call.func
    if not (isinstance(func, Name) and func.ident in _SPILL_STOPPING_BUILTINS
            and call.args and is_generator_expression(call.args[0])
            and not host._iterator_builtin_is_shadowed(func.ident)):
        return None
    source = call.args[0]
    if _spill_comprehension_clauses(source) is None or not _spill_operand_suspends(host, source):
        return None
    rest = tuple(call.args[1:])
    if rest and not isinstance(rest[0], _SPILL_LITERALS):
        # The default is evaluated after the first iterable and before the
        # generator runs.
        source = with_first_iterable(
            source, _spill_placeholder(host, source.args[1].args[1], state),
        )
        rest = (_spill_placeholder(host, rest[0], state),)
    values = _spill_placeholder(host, Call(
        span=source.span, ty=source.ty,
        func=Name(span=source.span, ty=source.func.ty, ident=_SPILL_STOPPING_BUILTINS[func.ident]),
        args=source.args, kwargs=(),
    ), state)
    if func.ident == "next":
        values = Call(span=source.span, ty=DynType(name="dyn"),
                      func=Name(span=source.span, ty=source.func.ty, ident="iter"),
                      args=(values,), kwargs=(), builtin_callee=True)
    return Call(span=call.span, ty=call.ty, func=func, args=(values,) + rest,
                kwargs=call.kwargs, operand_order=call.operand_order,
                builtin_callee=call.builtin_callee)


def _spill_call(host, call, fd, owner, state):
    stopping = _spill_stopping_builtin(host, call, state)
    if stopping is not None:
        return stopping
    func = call.func
    if (isinstance(func, Name) and func.ident in ("_walrus", "__walrus__")
            and len(call.args) == 2):
        # ``target := value`` binds its target after the park; the target is
        # not an operand to read before it.
        spilled = _spill_ordered(host, [call.args[1]], fd, owner, state)
        if spilled is None:
            return call
        return Call(span=call.span, ty=call.ty, func=func,
                    args=(call.args[0], spilled[0]), kwargs=call.kwargs,
                    operand_order=call.operand_order,
                    builtin_callee=call.builtin_callee)
    operands = []
    func_kind = ""
    if isinstance(func, Attr):
        if not _spill_static_namespace(host, func.obj):
            if _spill_receiver_lookup_is_fixed(host, func.obj):
                func_kind = "receiver"
                operands.append(func.obj)
            else:
                # Python looks the method up before the arguments run.
                func_kind = "bound"
                operands.append(func)
    elif not isinstance(func, Name):
        func_kind = "callable"
        operands.append(func)
    if call.is_set_literal:
        if len(call.args) != 1 or not isinstance(call.args[0], ListExpr):
            return call
        elems = call.args[0].elems
        spilled = _spill_ordered(host, list(elems), fd, owner, state)
        if spilled is None:
            return call
        listed = ListExpr(span=call.args[0].span, ty=call.args[0].ty, elems=tuple(spilled))
        return Call(span=call.span, ty=call.ty, func=call.func, args=(listed,),
                    kwargs=call.kwargs, operand_order=call.operand_order,
                    is_set_literal=True, builtin_callee=call.builtin_callee)
    order = []
    if call.operand_order:
        for kind, index in call.operand_order:
            if kind == "arg" or kind == "kw":
                order.append((kind, index))
    else:
        for index in range(len(call.args)):
            order.append(("arg", index))
        for index in range(len(call.kwargs)):
            order.append(("kw", index))
    for kind, index in order:
        if kind == "arg":
            operands.append(call.args[index])
        else:
            operands.append(call.kwargs[index][1])
    spilled = _spill_ordered(host, operands, fd, owner, state)
    if spilled is None:
        return call
    position = 0
    new_func = func
    if func_kind == "receiver":
        new_func = Attr(span=func.span, ty=func.ty, obj=spilled[0], name=func.name)
        position = 1
    elif func_kind == "bound" or func_kind == "callable":
        new_func = spilled[0]
        position = 1
    args = list(call.args)
    kwargs = list(call.kwargs)
    for kind, index in order:
        value = spilled[position]
        position += 1
        if kind == "arg":
            args[index] = value
        else:
            kwargs[index] = (kwargs[index][0], value)
    return Call(span=call.span, ty=call.ty, func=new_func, args=tuple(args),
                kwargs=tuple(kwargs), operand_order=call.operand_order,
                is_set_literal=call.is_set_literal,
                builtin_callee=call.builtin_callee)


def _spill_normalize(host, expr, fd, owner, state):
    """``expr`` with no SSA value live across a park inside it.

    Operands evaluated before the last parking operand, and that operand,
    move into ``state["hoists"]``; evaluating the result can still park, but
    only at its own root. Conditional expressions become a shared root whose
    selected branch is emitted as a statement, and a comprehension the root of
    its container, filled by a loop statement; nested scopes stay in place.
    """
    if expr is None or state["refused"]:
        return expr
    if not generator_expr_suspends(host, expr, fd, owner):
        return expr
    if isinstance(expr, Call):
        if _spill_comprehension_clauses(expr) is not None:
            return _spill_placeholder(host, expr, state)
        if host._vthread_dynamic_callback_call(expr, fd):
            # vt.call keeps its callable and argument list in frame roots
            # while a later argument parks.
            return expr
        return _spill_call(host, expr, fd, owner, state)
    if isinstance(expr, Attr):
        spilled = _spill_ordered(host, [expr.obj], fd, owner, state)
        if spilled is None:
            return expr
        return Attr(span=expr.span, ty=expr.ty, obj=spilled[0], name=expr.name)
    if isinstance(expr, Subscript):
        index = expr.idx
        if isinstance(index, Slice):
            spilled = _spill_ordered(
                host, [expr.obj, index.lo, index.hi, index.step], fd, owner, state,
            )
            if spilled is None:
                return expr
            sliced = Slice(span=index.span, ty=index.ty, lo=spilled[1],
                           hi=spilled[2], step=spilled[3])
            return Subscript(span=expr.span, ty=expr.ty, obj=spilled[0], idx=sliced)
        spilled = _spill_ordered(host, [expr.obj, index], fd, owner, state)
        if spilled is None:
            return expr
        return Subscript(span=expr.span, ty=expr.ty, obj=spilled[0], idx=spilled[1])
    if isinstance(expr, BinOp):
        spilled = _spill_ordered(host, [expr.lhs, expr.rhs], fd, owner, state)
        if spilled is None:
            return expr
        return BinOp(span=expr.span, ty=expr.ty, op=expr.op, lhs=spilled[0], rhs=spilled[1])
    if isinstance(expr, Compare):
        spilled = _spill_ordered(host, [expr.lhs, expr.rhs], fd, owner, state)
        if spilled is None:
            return expr
        return Compare(span=expr.span, ty=expr.ty, op=expr.op, lhs=spilled[0], rhs=spilled[1])
    if isinstance(expr, UnaryOp):
        spilled = _spill_ordered(host, [expr.operand], fd, owner, state)
        if spilled is None:
            return expr
        return UnaryOp(span=expr.span, ty=expr.ty, op=expr.op, operand=spilled[0])
    if isinstance(expr, BoolExpr):
        return _spill_placeholder(host, expr, state)
    if isinstance(expr, IfExpr):
        return _spill_placeholder(host, expr, state)
    if isinstance(expr, ListExpr):
        spilled = _spill_ordered(host, list(expr.elems), fd, owner, state)
        if spilled is None:
            return expr
        return ListExpr(span=expr.span, ty=expr.ty, elems=tuple(spilled))
    if isinstance(expr, TupleExpr):
        spilled = _spill_ordered(host, list(expr.elems), fd, owner, state)
        if spilled is None:
            return expr
        return TupleExpr(span=expr.span, ty=expr.ty, elems=tuple(spilled))
    if isinstance(expr, DictExpr):
        operands = []
        for key, value in expr.pairs:
            unpack = isinstance(key, Name) and key.ident == "**"
            operands.append(None if unpack else key)
            operands.append(value)
        spilled = _spill_ordered(host, operands, fd, owner, state)
        if spilled is None:
            return expr
        pairs = []
        for index, pair in enumerate(expr.pairs):
            key = pair[0] if spilled[2 * index] is None else spilled[2 * index]
            pairs.append((key, spilled[2 * index + 1]))
        return DictExpr(span=expr.span, ty=expr.ty, pairs=tuple(pairs))
    return expr


def _resume_receiver_type(host, fd, class_info, method_kind) -> Type:
    """The type a resumable method body gives its receiver.

    It is the class an ordinary method body binds, so ``self.field`` finds
    its slot here too, after a check of the object's class: a function
    borrowed from the class can be given any object
    (_receiver_class_is_proven). The body's state cases are lowered in source
    order but run in any order, so a receiver that any statement rebinds
    stays dynamic, as does one a returned closure keeps in a cell.
    """
    dynamic = DynType(name="dyn")
    if class_info is None or method_kind != "instance" or class_info.valueclass:
        return dynamic
    if not fd.args or not isinstance(fd.args[0].annotation, ClassType):
        return dynamic
    from pcc.frontends.python.pipeline_exports import scope_binding_counts

    name = fd.args[0].name
    cells = getattr(host, "_closure_boxed_params", {})
    if name in cells.get(class_info.name + "." + fd.name, cells.get(fd.name, ())):
        return dynamic
    if scope_binding_counts(fd.body, (), False).get(name, 0) != 0 or name in walrus_target_names(fd.body):
        return dynamic
    return fd.args[0].annotation


def _spill_plain_local(host, fd, ident) -> bool:
    """A local only this activation can rebind while it is parked."""
    if ident not in host.env or ident in getattr(host, "_current_global_names", set()):
        return False
    return ident not in closure_boxed_parameters(host, fd)


def _spill_function(host):
    """The resumable function being lowered and its method owner, or None."""
    contexts = getattr(host, "_generator_ctx_stack", ())
    if not contexts or contexts[-1].get("resume_function") is not host.current_function:
        return None
    fd = host.current_func_def
    if fd is None:
        return None
    owner = vthread_method_owner_for_funcdef(
        host.ast_module, fd, getattr(host, "_vthread_binding_cache", None),
    )
    return fd, owner


def synchronous_generator_statement_context(host, stmt):
    """Keep production frame policy until a diagnostic candidate wins A/B.

    The statement-wide trial reduced the request frame by three cells but
    increased complete-request instructions. Its proof remains available for
    explicit tests without changing generated production code.
    """
    return None


def diagnostic_synchronous_generator_statement_context(host, stmt):
    """Prove a complete temporary-root lifetime within one resume activation.

    Real local bindings keep their existing frame storage. Only operand roots
    created while emitting this expression/assignment use lexical storage.
    Keep control flow, target callbacks, payload scopes and nested definitions
    on their existing paths; the caller also checks emitted continuation state.
    """
    function = _spill_function(host)
    if function is None:
        return None
    if isinstance(stmt, ExprStmt):
        expr = stmt.expr
    elif (isinstance(stmt, Assign) and stmt.has_value
          and all(isinstance(target, Name) for target in stmt.targets)):
        expr = stmt.value
    else:
        return None
    # In particular, Lambda creation can evaluate defaults although the
    # existing suspension walker deliberately does not descend into its body.
    allowed = (Name, Call, Attr, Subscript, Slice, BinOp, UnaryOp, BoolExpr,
               Compare, IfExpr, ListExpr, TupleExpr, DictExpr,
               StrLit, BytesLit, IntLit, FloatLit, ComplexLit, BoolLit, NoneLit)
    pending = [expr]
    while pending:
        node = pending.pop()
        if node is None:
            continue
        if isinstance(node, tuple):
            pending.extend(node)
            continue
        if isinstance(node, Expr) and not isinstance(node, allowed):
            return None
        if (isinstance(node, Call) and isinstance(node.func, Name)
                and node.func.ident in ("_walrus", "__walrus__")):
            return None
        for field in _dataclass_field_names(node):
            if field != "span" and field != "ty":
                pending.append(_dataclass_field_value(node, field, None))
    fd, owner = function
    if generator_expr_suspends(host, expr, fd, owner):
        return None
    return host._generator_ctx_stack[-1]


def plan_generator_expression_spills(host, expr):
    """``(hoists, expression)`` for one truth test that parks after
    evaluating other operands, else None; see the statement plan."""
    function = _spill_function(host)
    if function is None:
        return None
    fd, owner = function
    state = {"hoists": [], "refused": False}
    rebuilt = _spill_normalize(host, expr, fd, owner, state)
    if state["refused"] or not state["hoists"]:
        return None
    return state["hoists"], rebuilt


# py_obj_inplace_op's operator codes (PyNumber_InPlace* order).
_SPILL_INPLACE_CODES = {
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


def _spill_target_operands(host, target, state):
    """Spill an attribute or subscript target's operands; the new target."""
    if isinstance(target, Attr):
        obj = target.obj
        if not _spill_static_namespace(host, obj):
            obj = _spill_placeholder(host, obj, state)
        return Attr(span=target.span, ty=target.ty, obj=obj, name=target.name)
    index = target.idx
    obj = _spill_placeholder(host, target.obj, state)
    if isinstance(index, Slice):
        parts = []
        for part in (index.lo, index.hi, index.step):
            if part is None or isinstance(part, _SPILL_LITERALS):
                parts.append(part)
            else:
                parts.append(_spill_placeholder(host, part, state))
        index = Slice(span=index.span, ty=index.ty, lo=parts[0], hi=parts[1], step=parts[2])
    elif not isinstance(index, _SPILL_LITERALS):
        index = _spill_placeholder(host, index, state)
    return Subscript(span=target.span, ty=target.ty, obj=obj, idx=index)


def plan_generator_statement_spills(host, stmt):
    """Return ``(hoists, statement, inplace)`` for a statement that parks
    after evaluating other operands, else None.

    ``hoists`` lists ``(name, operand)`` in Python evaluation order; the
    statement reads each spilled operand through its name. A ``for``
    statement keeps the roots of its iterable's operands until the loop
    ends, as its iterator usually keeps those values alive anyway.
    ``inplace`` describes an augmented assignment whose target's current
    value was spilled; it replaces ``statement``.
    """
    if not (isinstance(stmt, ExprStmt) or isinstance(stmt, Assign) or isinstance(stmt, Return)
            or isinstance(stmt, Raise) or isinstance(stmt, AugAssign)
            or isinstance(stmt, For)):
        return None
    function = _spill_function(host)
    if function is None:
        return None
    fd, owner = function
    state = {"hoists": [], "refused": False}
    rebuilt = None
    inplace = None
    if isinstance(stmt, ExprStmt):
        rebuilt = ExprStmt(span=stmt.span, expr=_spill_normalize(host, stmt.expr, fd, owner, state))
    elif isinstance(stmt, Assign):
        parked_targets = [target for target in stmt.targets
                          if generator_expr_suspends(host, target, fd, owner)]
        if not parked_targets:
            rebuilt = Assign(span=stmt.span, targets=stmt.targets,
                             value=_spill_normalize(host, stmt.value, fd, owner, state),
                             annotation=stmt.annotation, has_value=stmt.has_value)
        else:
            # Python evaluates the value, then the target's operands, then
            # stores; a later target's operands follow an earlier store, so
            # only a single attribute or subscript target is rewritten.
            target = stmt.targets[0]
            if len(stmt.targets) != 1 or not (isinstance(target, Attr) or isinstance(target, Subscript)):
                return None
            operands = [stmt.value]
            if isinstance(target, Attr):
                operands.append(target.obj)
            elif isinstance(target.idx, Slice):
                operands.extend([target.obj, target.idx.lo, target.idx.hi, target.idx.step])
            else:
                operands.extend([target.obj, target.idx])
            spilled = _spill_ordered(host, operands, fd, owner, state)
            if spilled is None:
                return None
            if isinstance(target, Attr):
                new_target = Attr(span=target.span, ty=target.ty, obj=spilled[1], name=target.name)
            elif isinstance(target.idx, Slice):
                new_target = Subscript(
                    span=target.span, ty=target.ty, obj=spilled[1],
                    idx=Slice(span=target.idx.span, ty=target.idx.ty,
                              lo=spilled[2], hi=spilled[3], step=spilled[4]),
                )
            else:
                new_target = Subscript(span=target.span, ty=target.ty, obj=spilled[1], idx=spilled[2])
            rebuilt = Assign(span=stmt.span, targets=(new_target,), value=spilled[0],
                             annotation=stmt.annotation, has_value=stmt.has_value)
    elif isinstance(stmt, Return):
        if stmt.value is None:
            return None
        rebuilt = Return(span=stmt.span, value=_spill_normalize(host, stmt.value, fd, owner, state))
    elif isinstance(stmt, Raise):
        spilled = _spill_ordered(host, [stmt.exc, stmt.cause], fd, owner, state)
        if spilled is None:
            return None
        rebuilt = Raise(span=stmt.span, exc=spilled[0], cause=spilled[1])
    elif isinstance(stmt, For):
        if stmt.is_async or generator_expr_suspends(host, stmt.target, fd, owner):
            return None
        rebuilt = For(span=stmt.span, target=stmt.target,
                      iter=_spill_normalize(host, stmt.iter, fd, owner, state),
                      body=stmt.body, else_body=stmt.else_body, is_async=False)
    else:
        target = stmt.target
        if (not generator_expr_suspends(host, stmt.value, fd, owner)
                or generator_expr_suspends(host, target, fd, owner)):
            return None
        if isinstance(target, Name) and _spill_plain_local(host, fd, target.ident):
            # The current value of a local that only this activation writes
            # is the same before and after the park.
            value = _spill_placeholder(
                host, _spill_normalize(host, stmt.value, fd, owner, state), state,
            )
            rebuilt = AugAssign(span=stmt.span, target=target, op=stmt.op, value=value)
        else:
            # Python evaluates the target's operands and reads its current
            # value before the value parks, then applies the in-place
            # operator and stores into the same target.
            code = _SPILL_INPLACE_CODES.get(stmt.op.rstrip("="))
            if code is None:
                return None
            if isinstance(target, Name):
                new_target = target
            elif isinstance(target, Attr) or isinstance(target, Subscript):
                new_target = _spill_target_operands(host, target, state)
            else:
                return None
            current = _spill_placeholder(host, new_target, state)
            value = _spill_placeholder(
                host, _spill_normalize(host, stmt.value, fd, owner, state), state,
            )
            inplace = (code, current.ident, value.ident, new_target, stmt.span)
    if state["refused"] or not state["hoists"]:
        return None
    return state["hoists"], rebuilt, inplace


def _spill_root_owner_name(host, root):
    for name, entry in host.env.items():
        if entry[0] is root:
            return name
    raise L1CodegenError("spilled operand root has no frame binding")


def emit_generator_unpack_assignment(host, stmt, target, source_root=None) -> bool:
    """Unpack into frame owners before evaluating any suspending target.

    The unpack itself precedes all target stores. Each destination then uses
    ordinary statement lowering, so a later target sees earlier stores and
    its operands can suspend without retaining pre-suspension SSA values.
    """
    function = _spill_function(host)
    if function is None:
        return False
    fd, owner = function
    if source_root is None and not generator_expr_suspends(host, target, fd, owner):
        return False
    roots = []
    values = []
    temporary_targets = []
    for destination in target.elems:
        root = host._new_slot_call_root("unpack.target")
        roots.append(root)
        value = Name(span=destination.span, ty=DynType(name="dyn"),
                     ident=_spill_root_owner_name(host, root))
        values.append(value)
        if host._is_starred_unpack_expr(destination):
            temporary_targets.append(Call(
                span=destination.span, ty=destination.ty,
                func=destination.func, args=(value,), kwargs=(),
            ))
        else:
            temporary_targets.append(value)
    temporary = TupleExpr(span=target.span, ty=target.ty,
                          elems=tuple(temporary_targets))
    previous = host._current_try_err_block()
    error = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    host._try_err_block = host._slot_call_cleanup_block(tuple(roots), error)
    host._cpy_operand_cleanup_block = host._try_err_block
    try:
        host._emit_stmt(Assign(span=stmt.span, targets=(temporary,), value=stmt.value))
        if source_root is not None:
            # This is the parent's private unpack owner, not a user binding.
            # Once the nested elements have independent owners, consuming
            # their temporary container lets each discarded item finalize
            # before the next target is evaluated, as UNPACK_SEQUENCE does.
            host._release_slot_call_roots((source_root,))
        for index, destination in enumerate(target.elems):
            if host._is_starred_unpack_expr(destination):
                destination = destination.args[0]
            assignment = Assign(span=stmt.span, targets=(destination,), value=values[index])
            nested = False
            if isinstance(destination, (TupleExpr, ListExpr)):
                nested = emit_generator_unpack_assignment(
                    host, assignment, destination, source_root=roots[index],
                )
            if not nested:
                host._emit_stmt(assignment)
            if not nested and not host._builder_block_is_terminated():
                # A consumed item dies before the next target's side effects,
                # even if a setter discards it instead of retaining it.
                host._release_slot_call_roots((roots[index],))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy
    return True


def _bind_spill_root(host, spills, ident, root, hint) -> None:
    """Read ``ident`` from ``root`` exactly as the root's own frame binding."""
    spills["roots"].append(root)
    host._try_err_block = host._slot_call_cleanup_block(tuple(spills["roots"]), spills["target"])
    host._cpy_operand_cleanup_block = host._try_err_block
    owner_name = _spill_root_owner_name(host, root)
    host.env[ident] = host.env[owner_name]
    added = []
    rooted = getattr(host, "_gc_rooted_local_names", None)
    borrowed = host._borrowed_gc_rooted_local_names
    if rooted is not None and owner_name in rooted:
        rooted.add(ident)
        added.append(rooted)
    if owner_name in borrowed:
        borrowed.add(ident)
        added.append(borrowed)
    if hint is not None:
        host.env_class_hint[ident] = hint
    spills["bound"].append((ident, added, hint is not None))


def _emit_conditional_spill(host, operand):
    """Let each selected arm use statement spill planning and one owner.

    Assign the root's actual owned-local name, not its read-only placeholder:
    an alias has no independent ownership flag to update across suspension.
    """
    root = host._new_slot_call_root("spill.conditional")
    target = Name(span=operand.span, ty=DynType(name="dyn"),
                  ident=_spill_root_owner_name(host, root))
    previous = host._current_try_err_block()
    error = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    host._try_err_block = host._slot_call_cleanup_block((root,), error)
    host._cpy_operand_cleanup_block = host._try_err_block
    try:
        if isinstance(operand, IfExpr):
            statement = If(
                span=operand.span, cond=operand.cond,
                body=(Assign(span=operand.span, targets=(target,), value=operand.then_e),),
                else_body=(Assign(span=operand.span, targets=(target,), value=operand.else_e),),
            )
        else:
            host._emit_stmt(Assign(span=operand.span, targets=(target,), value=operand.left))
            # A discarded left temporary dies before evaluating the right
            # operand, including before its side effects or first suspension.
            right = (
                Assign(span=operand.span, targets=(target,),
                       value=NoneLit(span=operand.span, ty=NoneType(name="None"))),
                Assign(span=operand.span, targets=(target,), value=operand.right),
            )
            statement = If(
                span=operand.span, cond=target,
                body=right if operand.op == "and" else (),
                else_body=right if operand.op == "or" else (),
            )
        host._emit_stmt(statement)
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy
    return root


def _spill_comprehension_clauses(expr):
    """The ``(target, iterable, conditions)`` clauses of a comprehension, or None."""
    if not (isinstance(expr, Call) and isinstance(expr.func, Name)
            and expr.func.ident in _SPILL_COMPREHENSIONS and len(expr.args) >= 2):
        return None
    clauses = []
    for clause in expr.args[1:]:
        if not (isinstance(clause, Call) and isinstance(clause.func, Name)
                and clause.func.ident == "_gen_clause" and len(clause.args) == 3
                and isinstance(clause.args[2], TupleExpr)):
            return None
        clauses.append((clause.args[0], clause.args[1], clause.args[2].elems))
    return clauses


def _spill_target_names(host, target, names) -> None:
    """Append the names that a comprehension target binds."""
    if isinstance(target, Name):
        if target.ident not in names:
            names.append(target.ident)
    elif isinstance(target, TupleExpr) or isinstance(target, ListExpr):
        for elem in target.elems:
            _spill_target_names(host, elem, names)
    elif host._is_starred_unpack_expr(target):
        _spill_target_names(host, target.args[0], names)


def _spill_renamed_target(host, target, owners):
    """``target`` storing into the roots ``owners`` names for its own names."""
    if isinstance(target, Name):
        return Name(span=target.span, ty=DynType(name="dyn"), ident=owners[target.ident])
    if isinstance(target, TupleExpr) or isinstance(target, ListExpr):
        elems = []
        for elem in target.elems:
            elems.append(_spill_renamed_target(host, elem, owners))
        return TupleExpr(span=target.span, ty=target.ty, elems=tuple(elems))
    if host._is_starred_unpack_expr(target):
        return Call(span=target.span, ty=target.ty, func=target.func,
                    args=(_spill_renamed_target(host, target.args[0], owners),), kwargs=())
    return target


def _spill_name_tables(host):
    """The per-name records that lowering a comprehension scope replaces."""
    return (host.env, host.env_class_hint, host._cpy_env_flags, host._exact_int_env_flags,
            host._owned_local_flag_slots, host._owned_local_flag_allocas)


def _spill_name_sets(host):
    return (host._owned_local_names, host._owned_local_has_value,
            host._gc_rooted_local_names, host._borrowed_gc_rooted_local_names)


def _enter_comprehension_names(host, owners):
    """Read each comprehension target from its root; return the outer scope.

    The targets hide the enclosing function's names. Only the loop stores into
    the roots, through their own names, so the targets need no ownership flag.
    """
    saved = []
    for name, owner in owners.items():
        for table in _spill_name_tables(host):
            for key in (name, ".bound." + name):
                if key in table:
                    saved.append((table, key, table.pop(key)))
        for names in _spill_name_sets(host):
            if name in names:
                saved.append((names, name, None))
                names.discard(name)
        host.env[name] = host.env[owner]
        host._gc_rooted_local_names.add(name)
        if owner in host._borrowed_gc_rooted_local_names:
            host._borrowed_gc_rooted_local_names.add(name)
    outer = (saved, host._current_param_names, host._current_global_names)
    host._current_param_names = host._current_param_names.difference(owners)
    host._current_global_names = host._current_global_names.difference(owners)
    return outer


def _leave_comprehension_names(host, owners, outer) -> None:
    saved, host._current_param_names, host._current_global_names = outer
    for name in owners:
        for table in _spill_name_tables(host):
            table.pop(name, None)
            table.pop(".bound." + name, None)
        for names in _spill_name_sets(host):
            names.discard(name)
    for owner, key, value in saved:
        if isinstance(owner, dict):
            owner[key] = value
        else:
            owner.add(key)


def _emit_comprehension_spill(host, operand):
    """Lower a comprehension that parks as a loop statement; its result's root.

    An element or condition is evaluated once for each item, so it cannot move
    in front of the statement as an ordinary operand does. The container, the
    targets and the iterators are frame roots, and each part of the loop body
    is a statement with its own spill plan.
    """
    span = operand.span
    dyn = DynType(name="dyn")
    kind = operand.func.ident
    stops = kind in ("_any_comp", "_all_comp", "_next_comp")
    clauses = _spill_comprehension_clauses(operand)
    roots = []

    result_root = host._new_slot_call_root("spill.comprehension")
    source_root = host._new_slot_call_root("comprehension.source")
    roots.append(source_root)
    source = Name(span=span, ty=dyn, ident=_spill_root_owner_name(host, source_root))
    names = []
    for target, _iterable, _conditions in clauses:
        _spill_target_names(host, target, names)
    owners = {}
    for name in names:
        root = host._new_slot_call_root("comprehension.target")
        roots.append(root)
        owners[name] = _spill_root_owner_name(host, root)

    result_name = _spill_root_owner_name(host, result_root)
    if kind == "_dict_comp":
        # Python evaluates the key before the value.
        result = Name(span=span, ty=DictType(name="dict", key=dyn, value=dyn), ident=result_name)
        empty = DictExpr(span=span, ty=result.ty, pairs=())
        stores = []
        for part in operand.args[0].elems:
            root = host._new_slot_call_root("comprehension.item")
            roots.append(root)
            item = Name(span=part.span, ty=dyn, ident=_spill_root_owner_name(host, root))
            stores.append(Assign(span=part.span, targets=(item,), value=part))
        entry = Subscript(span=span, ty=dyn, obj=result, idx=stores[0].targets[0])
        stores.append(Assign(span=span, targets=(entry,), value=stores[1].targets[0]))
        body = tuple(stores)
    else:
        if kind == "_set_comp":
            result = Name(span=span, ty=SetType(name="set", elem=dyn), ident=result_name)
            empty = Call(span=span, ty=result.ty, func=Name(span=span, ty=dyn, ident="set"),
                         args=(ListExpr(span=span, ty=ListType(name="list", elem=dyn), elems=()),),
                         kwargs=(), is_set_literal=True)
            add = "add"
        else:
            result = Name(span=span, ty=ListType(name="list", elem=dyn), ident=result_name)
            empty = ListExpr(span=span, ty=result.ty, elems=())
            add = "append"
        value = operand.args[0]
        if kind in ("_any_comp", "_all_comp"):
            value = BoolLit(span=span, ty=BoolType(name="bool"), value=kind == "_any_comp")
        body = (ExprStmt(span=span, expr=Call(
            span=span, ty=NoneType(name="None"),
            func=Attr(span=span, ty=dyn, obj=result, name=add),
            args=(value,), kwargs=(),
        )),)
        if stops:
            body = body + (Break(span=span),)
        if kind == "_any_comp":
            body = (If(span=span, cond=operand.args[0], body=body, else_body=()),)
        elif kind == "_all_comp":
            body = (If(span=span, cond=operand.args[0], body=(Pass(span=span),), else_body=body),)
    for index in range(len(clauses) - 1, -1, -1):
        if stops and index < len(clauses) - 1:
            # The loop inside may have found the value.
            body = body + (If(span=span, cond=result, body=(Break(span=span),), else_body=()),)
        target, iterable, conditions = clauses[index]
        for position in range(len(conditions) - 1, -1, -1):
            condition = conditions[position]
            body = (If(span=condition.span, cond=condition, body=body, else_body=()),)
        store = _spill_renamed_target(host, target, owners)
        if not isinstance(target, Name):
            root = host._new_slot_call_root("comprehension.item")
            roots.append(root)
            item = Name(span=target.span, ty=dyn, ident=_spill_root_owner_name(host, root))
            body = (Assign(span=target.span, targets=(store,), value=item),) + body
            store = item
        loop = For(span=target.span, target=store, iter=source if index == 0 else iterable,
                   body=body, else_body=(), is_async=False)
        iterator = host._generator_for_iter_name(loop)
        if iterator not in host._generator_ctx_stack[-1]["frame_slots"]:
            bind_generator_operand_root(host, iterator)
        body = (loop,)

    previous = host._current_try_err_block()
    error = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    host._try_err_block = host._slot_call_cleanup_block(tuple([result_root] + roots), error)
    host._cpy_operand_cleanup_block = host._try_err_block
    try:
        # The outermost iterable belongs to the enclosing scope.
        host._emit_stmt(Assign(span=clauses[0][1].span, targets=(source,), value=clauses[0][1]))
        host._emit_stmt(Assign(span=span, targets=(
            Name(span=span, ty=dyn, ident=result_name),), value=empty))
        outer = _enter_comprehension_names(host, owners)
        try:
            host._emit_stmt(body[0])
        finally:
            _leave_comprehension_names(host, owners, outer)
        host._release_slot_call_roots(tuple(roots))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy
    return result_root


def _generator_spill_last_uses(hoists, consumer, inplace=None):
    """Last completed hoist using each root, or the final consumer boundary.

    Count references in every later operand and the rebuilt statement, not
    emitted Name loads: a borrowed load is not an ownership handoff, and an
    augmented target can read the same receiver/index again when storing.
    Unreferenced roots conservatively keep their statement-wide lifetime.
    """
    final = len(hoists)
    last = {ident: final for ident, _operand in hoists}
    consumers = [operand for _ident, operand in hoists] + [consumer]
    if inplace is not None:
        consumers[-1] = (consumer, inplace[3])
    for index, operand in enumerate(consumers):
        pending = [operand]
        while pending:
            node = pending.pop()
            if isinstance(node, Name):
                if node.ident in last:
                    last[node.ident] = index
                continue
            if isinstance(node, tuple):
                pending.extend(node)
                continue
            for field in _dataclass_field_names(node):
                if field != "span" and field != "ty":
                    pending.append(_dataclass_field_value(node, field, None))
    if inplace is not None:
        # These two uses are encoded as identifiers, not AST Name nodes.
        last[inplace[1]] = final
        last[inplace[2]] = final
    return last


def begin_generator_statement_spills(host, hoists, consumer, inplace=None):
    """Root each hoist, then retire roots whose last expression completed.

    The operand emitter returns only after publishing its result and retiring
    input leases. Releasing a dependency here is therefore safe even when the
    result aliases it. Roots needed by later hoists or the final consumer stay
    live; errors before completion still enter the existing cleanup chain.
    """
    previous = host._current_try_err_block()
    spills = {
        "roots": [],
        "bound": [],
        "error": host._try_err_block,
        "cpy": host._cpy_operand_cleanup_block,
        "target": previous if previous is not None else host._ensure_fn_err_exit(),
    }
    last_uses = _generator_spill_last_uses(hoists, consumer, inplace)
    retire_after = [[] for _operand in hoists]
    for ident, index in last_uses.items():
        if index < len(hoists):
            retire_after[index].append(ident)
    live = {}
    for index, (ident, operand) in enumerate(hoists):
        hint = host._class_hint_for_expr(operand)
        if isinstance(operand, BoolExpr) and operand.op == "chain":
            root, _ = host._emit_chain_slots(operand, False)
        elif isinstance(operand, (BoolExpr, IfExpr)):
            root = _emit_conditional_spill(host, operand)
        elif (_spill_comprehension_clauses(operand) is not None
                and _spill_operand_suspends(host, operand)):
            root = _emit_comprehension_spill(host, operand)
        else:
            root = host._emit_slot_call_operand(operand, "spill")
        _bind_spill_root(host, spills, ident, root, hint)
        live[ident] = root
        retired = tuple(live.pop(name) for name in retire_after[index])
        if retired:
            host._release_slot_call_roots(retired)
            spills["roots"] = list(live.values())
            host._try_err_block = host._slot_call_cleanup_block(
                tuple(spills["roots"]), spills["target"],
            )
            host._cpy_operand_cleanup_block = host._try_err_block
    return spills


def emit_generator_operand_spills(host, operand, label):
    """Spill a nested operand when its enclosing binder must keep its order.

    Keyword expansion, for example, must merge an earlier mapping and detect
    duplicates before evaluating a later value. It cannot hoist the whole
    call, but each value still needs the same suspension-safe expression plan.
    """
    plan = plan_generator_expression_spills(host, operand)
    if plan is None:
        return None
    spills = begin_generator_statement_spills(host, plan[0], plan[1])
    try:
        result = host._emit_slot_call_operand(plan[1], label)
        finish_generator_statement_spills(host, spills)
        return result
    finally:
        unbind_generator_statement_spills(host, spills)


def emit_generator_spilled_inplace(host, spills, inplace):
    """Apply a spilled augmented assignment's operator; the store statement.

    The current value and the right operand are frame roots; the in-place
    result is published into a third root that the returned assignment
    stores into the target.
    """
    code, current, value, target, span = inplace
    result = host._new_slot_call_root("spill.inplace")
    host._slot_call_runtime_call(
        "py_obj_inplace_op", (host.env[current][0], host.env[value][0]),
        result_slot=result, suffix_args=(ir.Constant(_I64, code),), span=span,
    )
    ident = host._fresh("pcc.spill")
    _bind_spill_root(host, spills, ident, result, None)
    return Assign(span=span, targets=(target,), value=Name(span=span, ty=DynType(name="dyn"), ident=ident))


def finish_generator_statement_spills(host, spills) -> None:
    """Release the spilled operands once the statement completed normally.

    An exception reaches the cleanup block installed for them, and a return
    leaves them to the frame's owned-root cleanup.
    """
    if not host._builder_block_is_terminated():
        host._release_slot_call_roots(tuple(spills["roots"]))


def unbind_generator_statement_spills(host, spills) -> None:
    host._try_err_block = spills["error"]
    host._cpy_operand_cleanup_block = spills["cpy"]
    for ident, added, hinted in spills["bound"]:
        host.env.pop(ident, None)
        for names in added:
            names.discard(ident)
        if hinted:
            host.env_class_hint.pop(ident, None)


class GeneratorLoweringMixin:
    def _vthread_suspension_call(
        self,
        expr: Expr,
        fd: Optional[FuncDef] = None,
    ) -> bool:
        if not isinstance(expr, Call):
            return False
        if fd is None:
            fd = getattr(self, "current_func_def", None)
        if fd is None:
            return False
        return (
            vthread_proven_suspension_call_key(
                self.ast_module,
                fd,
                expr,
                self._vthread_binding_cache,
            )
            is not None
        )

    def _vthread_dynamic_callback_call(
        self,
        expr: Expr,
        fd: Optional[FuncDef] = None,
    ) -> bool:
        if fd is None:
            fd = getattr(self, "current_func_def", None)
        if fd is None:
            return False
        return (
            vthread_proven_suspension_call_key(
                self.ast_module,
                fd,
                expr,
                self._vthread_binding_cache,
            )
            == "pcc.virtual_thread.call"
        )

    def _funcdef_is_continuation_factory(self, fd: FuncDef) -> bool:
        if fd is None:
            return False
        for decorator in fd.decorators:
            if self._native_builtin_value_kind_for_expr(decorator) == "pcc.virtual_thread.continuation_factory":
                return True
        return False

    def _funcdef_is_transparent_call(self, fd: FuncDef) -> bool:
        """Whether ``fd`` is a ``pcc.virtual_thread.transparent_call`` wrapper."""
        if fd is None:
            return False
        for decorator in fd.decorators:
            if self._native_builtin_value_kind_for_expr(decorator) == "pcc.virtual_thread.transparent_call":
                return True
        return False

    def _funcdef_has_yield_sentinel(self, fd: FuncDef) -> bool:
        """Return True when ``fd`` contains a parser-lifted yield call.

        This is deliberately iterative rather than a nested walker so
        self-hosted pcc does not need closure conversion just to
        recognize generator functions.
        """
        cache_key = id(fd)
        if fd.is_async:
            return True
        if cache_key in self._funcdef_yield_sentinel_cache:
            return self._funcdef_yield_sentinel_cache[cache_key]
        if (
            cache_key in getattr(self, "_vthread_may_park_func_ids", set())
            or cache_key
            in getattr(self, "_vthread_may_park_method_ids", set())
        ):
            # ``may_park`` functions use the same heap-owned state-machine
            # shape as source generators, but calls between them are
            # transparently delegated by ``emit_generator_may_park_call``.
            self._funcdef_yield_sentinel_cache[cache_key] = True
            return True
        stack = []
        for stmt in fd.body:
            stack.append(stmt)
        while stack:
            node = stack.pop()
            if node is None:
                continue
            if isinstance(node, FuncDef) or isinstance(node, ClassDef):
                continue
            if (
                isinstance(node, Call)
                and isinstance(node.func, Name)
                and node.func.ident
                in (
                    "_yield",
                    "_yield_from",
                    "__yield__",
                    "__yield_from__",
                )
            ):
                self._funcdef_yield_sentinel_cache[cache_key] = True
                return True
            if self._vthread_suspension_call(node, fd):
                self._funcdef_yield_sentinel_cache[cache_key] = True
                return True
            for slot in _dataclass_field_names(node):
                if slot == "span":
                    continue
                value = _dataclass_field_value(node, slot, None)
                if isinstance(value, tuple):
                    for item in value:
                        stack.append(item)
                else:
                    stack.append(value)
        self._funcdef_yield_sentinel_cache[cache_key] = False
        return False

    def _yield_sentinel_call(self, expr: Expr) -> Optional[tuple[str, Call]]:
        if (
            isinstance(expr, Call)
            and isinstance(expr.func, Name)
            and expr.func.ident
            in (
                "_yield",
                "__yield__",
                "_yield_from",
                "__yield_from__",
            )
        ):
            if expr.func.ident in ("_yield_from", "__yield_from__"):
                return ("yield_from", expr)
            return ("yield", expr)
        return None

    def _generator_for_iter_name(self, stmt: For) -> str:
        span = stmt.span
        return f"__pcc_for_iter_{span.line}_{span.col}"

    def _generator_loop_broke_name(self, stmt) -> str:
        # Whether ``break`` left a loop that has an ``else`` clause: a frame
        # variable, for the loop's body can suspend before the clause asks.
        span = stmt.span
        return f"__pcc_loop_broke_{span.line}_{span.col}"

    def _generator_enum_cnt_name(self, stmt: For) -> str:
        # ``for ... in enumerate(...)`` desugars (in _normalise_for_enumerate)
        # to a synthetic running counter that is created *during* _emit_for,
        # i.e. after _collect_generator_frame_names has already walked the
        # original AST.  Both sides agree on this deterministic span-keyed
        # name so the counter gets a persisted generator frame slot and
        # survives yields (otherwise the index resets to NULL on resume).
        span = stmt.span
        return f"__pcc_enum_cnt_{span.line}_{span.col}"

    def _generator_return_value_name(self, stmt: Return) -> str:
        span = stmt.span
        return f"__pcc_return_value_{span.line}_{span.col}"

    def _generator_print_args_name(self, call: Call) -> str:
        """Name the persisted tuple used by a multi-argument ``print``.

        A print argument may suspend after earlier arguments have already
        populated the tuple.  Generator resume dispatch enters after that
        suspension, so an SSA-only tuple created in ``gen.start`` would not
        dominate the remaining tuple writes.  A deterministic hidden frame
        name lets print lowering keep the partially populated tuple in the
        same heap-owned state as ordinary generator locals.
        """
        span = call.span
        return f"__pcc_print_args_{span.line}_{span.col}"

    def _generator_tuple_build_name(self, expr: TupleExpr) -> str:
        span = expr.span
        return f"__pcc_tuple_build_{span.line}_{span.col}"

    def _generator_expr_may_suspend(self, expr: Expr) -> bool:
        work = [expr]
        while work:
            node = work.pop()
            if node is None:
                continue
            if isinstance(node, tuple):
                work.extend(node)
                continue
            if isinstance(node, (FuncDef, ClassDef)):
                continue
            if self._yield_sentinel_call(node) is not None:
                return True
            if isinstance(node, Call):
                if isinstance(node.func, Name) and node.func.ident == "__await__":
                    return True
                if self._vthread_suspension_call(node):
                    return True
                if isinstance(node.func, Name) and node.func.ident in self._vthread_may_park_func_names:
                    return True
                if isinstance(node.func, Attr) and self._vthread_may_park_method_keys:
                    # Method effects may need enclosing-class information that
                    # is not available during frame planning. A conservative
                    # managed temporary preserves the ordinary call semantics.
                    return True
            for field in _dataclass_field_names(node):
                if field not in ("span", "ty"):
                    work.append(_dataclass_field_value(node, field, None))
        return False

    def _generator_finally_exception_name(self, stmt: Try) -> str:
        span = stmt.span
        return f"__pcc_finally_exception_{span.line}_{span.col}"

    def _generator_with_context_name(self, item) -> str:
        # Multiple items in one `with` can share a lifted expression span.
        # Keep each item object alive and give it a deterministic ordinal;
        # the multi-manager lowering retains these same item tuples.
        for previous, name in self._generator_with_context_names:
            if previous is item:
                return name
        name = "__pcc_with_context_" + str(len(self._generator_with_context_names))
        self._generator_with_context_names.append((item, name))
        return name

    def _generator_handler_exception_name(self, stmt: Try, index: int) -> str:
        span = stmt.span
        return f"__pcc_handler_exception_{span.line}_{span.col}_{index}"

    def _collect_generator_target_names(
        self,
        names: list[str],
        target: Expr,
    ) -> None:
        stack = [target]
        idx = 0
        while idx < len(stack):
            cur = stack[idx]
            idx += 1
            if isinstance(cur, Name):
                if cur.ident and cur.ident not in names:
                    names.append(cur.ident)
                continue
            if isinstance(cur, (TupleExpr, ListExpr)):
                for item in cur.elems:
                    stack.append(item)
            elif isinstance(cur, Call) and self._is_starred_unpack_expr(cur):
                stack.append(cur.args[0])

    def _collect_generator_exact_int_frame_names(
        self,
        names: list[str],
        body,
    ) -> None:
        """Reserve managed operand roots independently of parking effects.

        Exact-int binary/comparison lowering evaluates the lhs before the rhs.
        In a generator that lhs must live in the heap frame while the rhs may
        allocate or trigger a relocating collection, even when the function
        has no virtual-thread ``may_park`` calls.  Keeping this inventory under
        the parking-effect guard made ordinary generators such as ``yield i*i``
        request a frame slot that had never been allocated.
        """
        work = list(body)
        idx = 0
        while idx < len(work):
            node = work[idx]
            idx += 1
            if node is None:
                continue
            if isinstance(node, tuple):
                work.extend(node)
                continue
            if isinstance(node, (FuncDef, ClassDef)):
                continue
            if (isinstance(node, Call) and isinstance(node.func, Name)
                    and node.func.ident == "print"
                    and (len(node.args) > 1 or bool(node.kwargs))):
                # A print that is not a statement of its own, for example the
                # value of ``return print(a, b)``.
                hidden = self._generator_print_args_name(node)
                if hidden not in names:
                    names.append(hidden)
            if isinstance(node, TupleExpr) and self._generator_expr_may_suspend(node):
                hidden = self._generator_tuple_build_name(node)
                for tuple_name in (hidden, hidden + "_item"):
                    if tuple_name not in names:
                        names.append(tuple_name)
            # Augmented assignment builds its BinOp during emission, after
            # the frame layout is fixed. It keeps the statement's span, so
            # reserve its operand under that same key before the first yield.
            if (
                isinstance(node, BinOp)
                and isinstance(node.lhs.ty, (IntType, BoolType))
                and isinstance(node.rhs.ty, (IntType, BoolType))
            ) or (
                isinstance(node, AugAssign)
                and isinstance(node.target, (Name, Attr))
                and isinstance(node.target.ty, IntType)
                and isinstance(node.value.ty, (IntType, BoolType))
                and node.op not in ("/=", "@=")
            ):
                hidden = vthread_delegate_frame_name(
                    node,
                    "pcc.exact_int.lhs",
                )
                if hidden not in names:
                    names.append(hidden)
            if (
                isinstance(node, Compare)
                and isinstance(node.lhs.ty, (IntType, BoolType))
                and isinstance(node.rhs.ty, (IntType, BoolType))
            ):
                hidden = vthread_delegate_frame_name(
                    node,
                    "pcc.exact_int.compare.lhs",
                )
                if hidden not in names:
                    names.append(hidden)
            for slot_name in _dataclass_field_names(node):
                if slot_name == "span":
                    continue
                value = _dataclass_field_value(node, slot_name, None)
                if isinstance(value, tuple):
                    work.extend(value)
                else:
                    work.append(value)

    def _collect_generator_frame_names(
        self,
        fd: FuncDef,
        owner_class_name: Optional[str] = None,
        delegate_sites=None,
    ) -> list[str]:
        names: list[str] = []
        global_names = self._collect_explicit_global_names(fd.body)

        for a in fd.args:
            if a.name != "":
                if a.name in global_names:
                    raise SyntaxError("name " + repr(a.name) + " is parameter and global")
                if a.name not in names:
                    names.append(a.name)

        work = []
        for stmt in fd.body:
            work.append(stmt)
        idx = 0
        while idx < len(work):
            s = work[idx]
            idx += 1
            if isinstance(s, FuncDef) or isinstance(s, ClassDef):
                continue
            if isinstance(s, ExprStmt):
                if (
                    isinstance(s.expr, Call)
                    and isinstance(s.expr.func, Name)
                    and s.expr.func.ident == "print"
                    # Keyword routes use the tuple-based print emitter even
                    # for zero or one positional argument. Its tuple must
                    # survive suspended argument/stream evaluation too.
                    and (len(s.expr.args) > 1 or bool(s.expr.kwargs))
                ):
                    hidden = self._generator_print_args_name(s.expr)
                    if hidden not in names:
                        names.append(hidden)
                continue
            if isinstance(s, Assign):
                for t in s.targets:
                    self._collect_generator_target_names(names, t)
                continue
            if isinstance(s, AugAssign):
                self._collect_generator_target_names(names, s.target)
                continue
            if isinstance(s, Return):
                if s.value is not None:
                    hidden = self._generator_return_value_name(s)
                    if hidden not in names:
                        names.append(hidden)
                continue
            if isinstance(s, (For, While)) and s.else_body:
                hidden = self._generator_loop_broke_name(s)
                if hidden not in names:
                    names.append(hidden)
            if isinstance(s, For):
                hidden = self._generator_for_iter_name(s)
                if hidden not in names:
                    names.append(hidden)
                it = s.iter
                if (
                    isinstance(it, Call)
                    and isinstance(it.func, Name)
                    and it.func.ident == "enumerate"
                ):
                    enum_cnt = self._generator_enum_cnt_name(s)
                    if enum_cnt not in names:
                        names.append(enum_cnt)
                self._collect_generator_target_names(names, s.target)
                for item in s.body:
                    work.append(item)
                for item in s.else_body:
                    work.append(item)
                continue
            if isinstance(s, If):
                for item in s.body:
                    work.append(item)
                for item in s.else_body:
                    work.append(item)
                continue
            if isinstance(s, While):
                for item in s.body:
                    work.append(item)
                for item in s.else_body:
                    work.append(item)
                continue
            if isinstance(s, With):
                for item in s.items:
                    _ctx, as_var = item
                    hidden = self._generator_with_context_name(item)
                    if hidden not in names:
                        names.append(hidden)
                    if as_var is not None:
                        self._collect_generator_target_names(names, as_var)
                for item in s.body:
                    work.append(item)
                continue
            if isinstance(s, Try):
                if s.finally_body:
                    hidden = self._generator_finally_exception_name(s)
                    if hidden not in names:
                        names.append(hidden)
                        names.append(hidden + ".handled")
                for item in s.body:
                    work.append(item)
                for handler_index, h in enumerate(s.handlers):
                    hidden = self._generator_handler_exception_name(s, handler_index)
                    if hidden not in names:
                        names.append(hidden)
                        if h.exc_type is not None:
                            names.append(hidden + ".handled")
                    if h.name:
                        if h.name not in names:
                            names.append(h.name)
                    for item in h.body:
                        work.append(item)
                for item in s.else_body:
                    work.append(item)
                for item in s.finally_body:
                    work.append(item)

        # ``name := value`` binds a local of this function from inside any
        # expression, a comprehension's included.
        for name in sorted(walrus_target_names(fd.body)):
            if name not in names:
                names.append(name)

        self._collect_generator_exact_int_frame_names(names, fd.body)

        # A transitive parking call is an expression, not a source ``yield``.
        # Reserve one managed child-generator slot for every such call site,
        # including calls nested inside larger expressions.  This second walk
        # is intentionally generic so future expression forms do not silently
        # leave a child continuation in an SSA-only temporary across a park.
        may_park_names = getattr(self, "_vthread_may_park_func_names", set())
        may_park_method_keys = getattr(
            self,
            "_vthread_may_park_method_keys",
            set(),
        )
        if may_park_names or may_park_method_keys:
            current_class_name = vthread_method_owner_for_funcdef(
                self.ast_module,
                fd,
                self._vthread_binding_cache,
            )
            if current_class_name is None:
                current_class_name = owner_class_name
            work = []
            for stmt in fd.body:
                work.append(stmt)
            idx = 0
            while idx < len(work):
                node = work[idx]
                idx += 1
                if node is None:
                    continue
                if isinstance(node, tuple):
                    for item in node:
                        work.append(item)
                    continue
                if isinstance(node, FuncDef) or isinstance(node, ClassDef):
                    continue
                if isinstance(node, Try):
                    # Handler bodies are the one statement list the generic
                    # dataclass descent below did not reach (ExceptHandler is
                    # not a Stmt); a delegation call inside ``except`` needs
                    # its frame slot like any other.
                    for handler in getattr(node, "handlers", ()) or ():
                        for handler_stmt in getattr(handler, "body", ()) or ():
                            work.append(handler_stmt)
                if (
                    isinstance(node, Call)
                    and isinstance(node.func, Attr)
                    and node.func.name in ("acquire", "wait", "join")
                ):
                    hidden = vthread_delegate_frame_name(node, "pcc.threading.receiver")
                    if hidden not in names:
                        names.append(hidden)
                primitive_key = vthread_proven_suspension_call_key(
                    self.ast_module,
                    fd,
                    node,
                    self._vthread_binding_cache,
                )
                if primitive_key in (
                    "pcc.virtual_thread.tcp_accept",
                    "pcc.virtual_thread.tcp_connect",
                    "pcc.virtual_thread.tcp_recv",
                    "pcc.virtual_thread.tcp_send_all",
                ):
                    if _inline_generator_frames(self) and not self._has_starred_unpack(node.args):
                        for name in TCP_ARGUMENTS[:len(node.args)]:
                            if name not in names:
                                names.append(name)
                    else:
                        hidden = vthread_delegate_frame_name(node, primitive_key)
                        if hidden not in names:
                            names.append(hidden)
                elif self._vthread_dynamic_callback_call(node, fd):
                    hidden = vthread_delegate_frame_name(
                        node,
                        "pcc.virtual_thread.call",
                    )
                    if hidden not in names:
                        names.append(hidden)
                    if delegate_sites is not None:
                        delegate_sites.add(hidden)
                elif (
                    isinstance(node, Call)
                    and isinstance(node.func, Name)
                    and vthread_proven_direct_name_call(
                        fd,
                        node,
                        may_park_names,
                        self._vthread_binding_cache,
                    )
                    is not None
                ):
                    hidden = vthread_delegate_frame_name(node, node.func.ident)
                    if hidden not in names:
                        names.append(hidden)
                    if delegate_sites is not None:
                        delegate_sites.add(hidden)
                elif isinstance(node, Call) and isinstance(node.func, Attr):
                    method_key = vthread_proven_method_call_key(
                        node,
                        current_class_name,
                        may_park_method_keys,
                        self.ast_module,
                        fd,
                        proof_cache=self._vthread_binding_cache,
                    )
                    if method_key is not None:
                        hidden = vthread_delegate_frame_name(
                            node,
                            method_key,
                        )
                        if hidden not in names:
                            names.append(hidden)
                        if delegate_sites is not None:
                            delegate_sites.add(hidden)
                        # A local method cannot simultaneously be a compiled
                        # sibling module export, so skip that independent
                        # resolution path.
                        for slot_name in _dataclass_field_names(node):
                            if slot_name == "span":
                                continue
                            value = _dataclass_field_value(node, slot_name, None)
                            if isinstance(value, tuple):
                                for item in value:
                                    work.append(item)
                            else:
                                work.append(value)
                        continue
                    export_method_key = vthread_proven_export_method_call_key(
                        node,
                        getattr(self, "_native_module_exports", None),
                        self.ast_module,
                        self._vthread_binding_cache,
                    )
                    if export_method_key is not None:
                        hidden = vthread_delegate_frame_name(
                            node,
                            export_method_key,
                        )
                        if hidden not in names:
                            names.append(hidden)
                        if delegate_sites is not None:
                            delegate_sites.add(hidden)
                        for slot_name in _dataclass_field_names(node):
                            if slot_name == "span":
                                continue
                            value = _dataclass_field_value(node, slot_name, None)
                            if isinstance(value, tuple):
                                for item in value:
                                    work.append(item)
                            else:
                                work.append(value)
                        continue
                    module_function_key = module_function_parking_key(self, node.func)
                    if module_function_key is not None:
                        hidden = vthread_delegate_frame_name(node, module_function_key)
                        if hidden not in names:
                            names.append(hidden)
                        if delegate_sites is not None:
                            delegate_sites.add(hidden)
                    looked_up_key = looked_up_parking_method_key(self, node, fd, current_class_name)
                    if looked_up_key is not None:
                        hidden = vthread_delegate_frame_name(node, looked_up_key)
                        if hidden not in names:
                            names.append(hidden)
                        if delegate_sites is not None:
                            delegate_sites.add(hidden)
                for slot_name in _dataclass_field_names(node):
                    if slot_name == "span":
                        continue
                    value = _dataclass_field_value(node, slot_name, None)
                    if isinstance(value, tuple):
                        for item in value:
                            work.append(item)
                    else:
                        work.append(value)

        # Every inventory walk shares this scope boundary, including exact-int
        # operand and parking temporaries. A source global must never acquire
        # a restored local slot that shadows the module binding with None.
        # The collector above ignores nested def/class global declarations.
        return [name for name in names if name not in global_names]

    def _emit_generator_wrapper_function(
        self,
        fd: FuncDef,
        fn: ir.Function,
        symbol_name: Optional[str] = None,
        class_info=None,
        method_kind: Optional[str] = None,
    ) -> None:
        worker_timing = str(
            os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", "") or ""
        ).strip().lower() in ("1", "true", "yes", "on")
        owner_class_name = None
        if class_info is not None:
            owner_class_name = class_info.name
        delegate_sites: set[str] = set()
        frame_names = self._collect_generator_frame_names(
            fd,
            owner_class_name,
            delegate_sites,
        )
        frame_names.extend(generator_expression_binding_names(self, fd, frame_names))
        frame_names.extend(generator_bound_frame_names(self, fd))
        # A C extension can update the generator's handled exception even
        # outside any lexical handler. Use an unspellable managed frame name.
        frame_names.append(".handled.base")
        if worker_timing:
            sys.stderr.write(
                "pcc frontend generator frames function="
                + fd.name
                + " count="
                + str(len(frame_names))
                + "\n"
            )
            sys.stderr.write(
                "pcc frontend generator resume start function=" + fd.name + "\n"
            )
        source_frame_count = len(frame_names)
        resume_fn = self._emit_generator_resume_function(
            fd,
            frame_names,
            symbol_name,
            class_info,
            method_kind,
            len(delegate_sites),
        )
        if worker_timing:
            sys.stderr.write(
                "pcc frontend generator resume done function=" + fd.name + "\n"
            )

        saved_builder = self.builder
        saved_fn = self.current_function
        saved_fd = self.current_func_def
        saved_env = self.env
        saved_loops = self.loop_stack
        saved_box_int_locals = self._box_int_locals
        saved_exact_int_flags = self._exact_int_env_flags
        saved_global_names = self._current_global_names

        self.current_function = fn
        self.current_func_def = fd
        self._current_global_names = self._collect_explicit_global_names(fd.body)
        entry = fn.append_basic_block(name="entry")
        self.builder = ir.IRBuilder(entry)
        self.env = {}
        self.loop_stack = []
        self._box_int_locals = self._generator_boxes_python_ints(fd)
        self._exact_int_env_flags = {}

        # Incoming object arguments must be updateable before the entry poll.
        # Keep one borrowed group so registering it publishes every argument
        # together; the wrapper still borrows, rather than retaining, inputs.
        runtime_args = [a for a in fd.args if a.name != ""]
        pointer_args = [arg for arg in fn.args if isinstance(arg.type, ir.PointerType)]
        argument_slots = {}
        argument_roots = None
        if pointer_args:
            argument_roots = self._alloca_in_entry(
                ir.ArrayType(_CSTR, len(pointer_args)),
                name=self._fresh("gen.arguments.borrowed"),
            )
            pointer_index = 0
            for ir_arg, ast_arg in zip(fn.args, runtime_args):
                if not isinstance(ir_arg.type, ir.PointerType):
                    continue
                slot = self.builder.gep(
                    argument_roots,
                    [ir.Constant(_I32, 0), ir.Constant(_I32, pointer_index)],
                    name=self._fresh("gen.argument.slot"),
                )
                self.builder.store(self._as_gc_ptr(ir_arg), slot)
                argument_slots[ast_arg.name] = slot
                pointer_index += 1
            self._emit_current_gc_frame_enter_lifo(
                _generator_borrowed_frame_map(self, len(pointer_args)),
                argument_roots,
            )
        self._emit_application_safepoint()

        # A parameter a returned closure captures is a list cell for the whole
        # body (hoisting rewrote its reads to ``name[0]``).  Ordinary functions
        # box it in their prologue; a generator's body starts in the resume
        # function, so the factory stores the cell in the frame instead.
        closure_boxed_params = getattr(self, "_closure_boxed_params", {})
        boxed_param_names = closure_boxed_params.get(fd.name, ())
        if owner_class_name is not None:
            boxed_param_names = closure_boxed_params.get(
                f"{owner_class_name}.{fd.name}",
                boxed_param_names,
            )
        # The generator has its function's code object and shows its
        # __qualname__ (and __name__, the last dotted part).
        descriptor = code_descriptor_pointer(
            self, fd, function_qualname(self, fd, class_info), _generator_captures(self, fd, class_info))
        role_flags = _generator_role_flags(self, fd)
        at_once = _arguments_fill_the_frame(self, fn, runtime_args, frame_names, boxed_param_names)
        if at_once:
            shape = len(runtime_args) | source_frame_count << 20 | len(frame_names) << 40
            made = self.builder.call(
                self.runtime["py_gen_make"],
                [
                    self.builder.bitcast(argument_roots, _CSTR) if argument_roots is not None else ir.Constant(_CSTR, None),
                    ir.Constant(_I64, shape),
                    self.builder.bitcast(resume_fn, _CSTR, name=self._fresh(f"{fd.name}.resume.ptr")),
                    descriptor,
                    ir.Constant(_I64, role_flags),
                ],
                name=self._fresh(f"{fd.name}.gen"),
            )
            if argument_roots is not None:
                self._emit_gc_frame_leave_lifo_for_slot(argument_roots)
            self.builder.ret(made)
        else:
            _emit_generator_from_frame(
                self, fd, fn, runtime_args, argument_roots, argument_slots, frame_names, source_frame_count,
                boxed_param_names, resume_fn, descriptor, role_flags,
            )

        self._strict_stub_user_function_with_cpy_fallback(resume_fn, fd)

        self.builder = saved_builder
        self.current_function = saved_fn
        self.current_func_def = saved_fd
        self.env = saved_env
        self.loop_stack = saved_loops
        self._box_int_locals = saved_box_int_locals
        self._exact_int_env_flags = saved_exact_int_flags
        self._current_global_names = saved_global_names

    def _emit_generator_resume_function(
        self,
        fd: FuncDef,
        frame_names: list[str],
        symbol_name: Optional[str] = None,
        class_info=None,
        method_kind: Optional[str] = None,
        delegate_site_count: int = 0,
    ) -> ir.Function:
        base_name = symbol_name or self._user_symbol(fd.name)
        name = f"{base_name}__gen_resume"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_CSTR, [_CSTR, _CSTR])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "internal"
        fn.args[0].name = "gen"
        fn.args[1].name = "frame"

        saved_builder = self.builder
        saved_fn = self.current_function
        saved_fd = self.current_func_def
        saved_env = self.env
        saved_env_class_hint = self.env_class_hint
        saved_env_class_object_hint = self.env_class_object_hint
        saved_env_list_elem_class_hint = self.env_list_elem_class_hint
        saved_loops = self.loop_stack
        saved_box_int_locals = self._box_int_locals
        saved_exact_int_flags = self._exact_int_env_flags
        saved_global_names = self._current_global_names
        saved_current_param_names = self._current_param_names
        saved_owned_local_names = self._owned_local_names
        saved_owned_local_has_value = self._owned_local_has_value
        saved_owned_local_flag_slots = self._owned_local_flag_slots
        saved_owned_local_flag_allocas = self._owned_local_flag_allocas
        saved_gc_rooted_local_names = self._gc_rooted_local_names
        saved_gc_rooted_local_order = getattr(self, "_gc_rooted_local_order", [])
        saved_borrowed_gc_rooted_local_names = self._borrowed_gc_rooted_local_names
        saved_pinned_gc_rooted_local_names = self._pinned_gc_rooted_local_names
        saved_class = self.current_class
        saved_method_kind = self.current_method_kind

        entry = fn.append_basic_block(name="entry")
        self.builder = ir.IRBuilder(entry)
        self.current_function = fn
        self.current_func_def = fd
        self._open_python_activation(fn)
        self.env = {}
        self.env_class_hint = {}
        self.env_class_object_hint = {}
        self.env_list_elem_class_hint = {}
        self.loop_stack = []
        self._box_int_locals = self._generator_boxes_python_ints(fd)
        self._exact_int_env_flags = {}
        self._current_global_names = self._collect_explicit_global_names(fd.body)
        self._current_param_names = set()
        self._owned_local_names = set()
        self._owned_local_has_value = set()
        self._owned_local_flag_slots = {}
        self._owned_local_flag_allocas = {}
        self._gc_rooted_local_names = set()
        self._gc_rooted_local_order = []
        self._borrowed_gc_rooted_local_names = set()
        self._pinned_gc_rooted_local_names = set()
        self.current_class = class_info
        self.current_method_kind = method_kind

        # Both borrowed ABI arguments must heal after arbitrary body calls.
        # An incoming SSA argument itself is not a root-derived value: reload
        # it from this registered group before exposing it to resume lowering.
        owner_root_name = self._fresh("gen.owner.borrowed")
        owner_root_type = ir.ArrayType(_CSTR, 2)
        owner_root = self._alloca_in_entry(owner_root_type, name=self._fresh("gen.owner.borrowed.slots"))
        gen_root = self.builder.gep(owner_root, [ir.Constant(_I32, 0), ir.Constant(_I32, 0)], name=self._fresh("gen.borrowed.slot"))
        frame_root = self.builder.gep(owner_root, [ir.Constant(_I32, 0), ir.Constant(_I32, 1)], name=self._fresh("gen.frame.borrowed.slot"))
        self.builder.store(fn.args[0], gen_root)
        self.builder.store(fn.args[1], frame_root)
        self.env[owner_root_name] = (owner_root, owner_root_type, DynType(name="dyn"))
        self._ensure_local_gc_frame_root(owner_root_name, owner_root, _CSTR, _generator_borrowed_frame_map(self, 2))
        self._emit_application_safepoint()
        gen_current = self.builder.load(gen_root, name=self._fresh("gen.borrowed.current"))
        frame_current = self.builder.load(frame_root, name=self._fresh("gen.frame.borrowed.current"))

        first_entry_init = str(
            os.environ.get("PCC_GENERATOR_FIRST_ENTRY_INIT", "1") or "1"
        ).strip().lower() in ("1", "true", "yes", "on")
        argument_names = {arg.name for arg in fd.args if arg.name != ""}
        if len(frame_names) == len(argument_names):
            # No placeholders means there is no first-entry work to elide.
            first_entry_init = False
        entry_state = None
        if first_entry_init:
            entry_state = self.builder.call(
                self.runtime["py_gen_state"],
                [gen_current],
                name=self._fresh("gen.entry.state"),
            )

        cells = emit_frame_cells(self, frame_current, len(frame_names)) if len(frame_names) > 1 and moves_itself(self) else None
        taken = []
        receiver_name = fd.args[0].name if fd.args else ""
        receiver_type = _resume_receiver_type(self, fd, class_info, method_kind)
        frame_slots: dict[str, tuple[int, ir.Value]] = {}
        for idx, local_name in enumerate(frame_names):
            # Root registration is hoisted ahead of the first application
            # safepoint, while frame restores below may execute afterwards.
            # Initialize every managed cell at allocation, before publication;
            # the later parameter/None/restored-owner stores retain their order.
            slot = self._alloca_in_entry(
                _CSTR, name=f"{local_name}.addr", init_null=True,
            )
            if first_entry_init and local_name not in argument_names:
                # The private factory filled these slots with immortal None.
                # Keep the same owned locals and roots without a retaining
                # list read before the function has executed its first line.
                item = self._emit_none_literal()
            elif cells is not None:
                item = None
                taken.append((idx, slot))
            else:
                item = self._generator_frame_take(
                    frame_current, idx, self._fresh(f"gen.frame.{local_name}"),
                )
            if item is not None:
                self.builder.store(item, slot)
            local_type = receiver_type if local_name == receiver_name else DynType(name="dyn")
            self.env[local_name] = (slot, _CSTR, local_type)
            frame_slots[local_name] = (idx, slot)
            self._owned_local_names.add(local_name)
            self._owned_local_has_value.add(local_name)
            flag = self._ensure_owned_local_flag(local_name, slot)
            self.builder.store(ir.Constant(_I1, 1), flag)
            self._ensure_owned_local_gc_root(local_name, slot, _CSTR)

        if taken:
            emit_frame_takes(self, frame_current, cells, taken)
        dispatch_bb = fn.append_basic_block(name="gen.dispatch")
        start_bb = fn.append_basic_block(name="gen.start")
        if first_entry_init:
            restore_bb = fn.append_basic_block(name="gen.restore.locals")
            is_first = self.builder.icmp_signed(
                "==", entry_state, ir.Constant(_I64, 0),
                name=self._fresh("gen.first.entry"),
            )
            self.builder.cbranch(is_first, dispatch_bb, restore_bb)
            self.builder.position_at_end(restore_bb)
            restored = [place for local_name, place in frame_slots.items() if local_name not in argument_names]
            if cells is not None:
                # These roots still contain only their initial immortal None.
                emit_frame_takes(self, frame_current, cells, restored)
                restored = []
            for idx, slot in restored:
                item = self._generator_frame_take(frame_current, idx, self._fresh("gen.frame.restored"))
                # This root still contains only its initial immortal None.
                self.builder.store(item, slot)
        self.builder.branch(dispatch_bb)
        self.builder.position_at_end(dispatch_bb)
        state = entry_state
        if state is None:
            state = self.builder.call(
                self.runtime["py_gen_state"],
                [gen_current],
                name=self._fresh("gen.state"),
            )
        # Keep the state read at its original point, then restore operands
        # before the state switch. The body discovers the final group sizes.
        operand_restore_bb = dispatch_bb
        dispatch_bb = fn.append_basic_block(name="gen.select")
        self.builder.position_at_end(dispatch_bb)
        records = self._alloca_in_entry(ir.ArrayType(_CSTR, 4), name=self._fresh("handled.records"))
        innermost = self.builder.call(
            self.runtime["py_handled_context_enter"],
            [self._as_gc_ptr(records), self._as_gc_ptr(frame_slots[".handled.base"][1])],
            name=self._fresh("handled.innermost"),
        )
        switch_inst = self.builder.switch(state, start_bb)
        self.builder.position_at_end(start_bb)
        # The body reads the generator and its frame through these rooted
        # slots only: a moving collector may relocate either while the body
        # is parked at an application gate (loop latch), and the slots heal
        # where an SSA copy loaded here would not.
        self._generator_ctx_stack.append(
            {
                "gen_root": gen_root,
                "resume_function": fn,
                "source_generator": not fd.is_async and funcdef_has_source_yield(fd),
                "frame_root": frame_root,
                "frame_slots": frame_slots,
                "handled_records": records,
                "handled_innermost": innermost,
                "frame_slot_prefix_count": len(frame_slots),
                "delegate_site_count": delegate_site_count,
                "frame_names": frame_names,
                "dispatch_bb": dispatch_bb,
                "switch": switch_inst,
                "next_state": 1,
                "active_exception_unwind_roots": [],
                "operand_root_groups": [],
                "operand_root_group_members": {},
                "operand_restore_bb": operand_restore_bb,
                "operand_restores": [],
            }
        )
        prepare_generator_boundness(self, fd, frame_slots)
        for arg in fd.args:
            if arg.name:
                mark_local_bound(self, arg.name)

        worker_timing = str(
            os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", "") or ""
        ).strip().lower() in ("1", "true", "yes", "on")
        if worker_timing:
            sys.stderr.write(
                "pcc frontend generator body start function=" + fd.name + "\n"
            )
        # A statement can stop mid-way on a CPython value it cannot bridge.
        # An ordinary function then becomes a strict fail-closed stub; the
        # wrapper stubs this resume function the same way once it holds a
        # CPython call. So stop the body there, put back the per-statement
        # state a completed body would have restored, and let the wrapper
        # stub it.
        saved_try_err_block = self._try_err_block
        saved_cpy_operand_cleanup_block = self._cpy_operand_cleanup_block
        saved_entry_block = self._current_entry_block
        saved_active_handler_excs = self._active_handler_excs
        saved_container_temp_root_slot_names = self._container_temp_root_slot_names
        saved_except_binding_names = self._except_binding_names
        body_abandoned = False
        try:
            self._emit_stmts(fd.body)
        except CPythonValueRequired:
            if self._strict_first_cpy_call(fn) is None:
                raise
            body_abandoned = True
            self._try_err_block = saved_try_err_block
            self._cpy_operand_cleanup_block = saved_cpy_operand_cleanup_block
            self._current_entry_block = saved_entry_block
            self._active_handler_excs = saved_active_handler_excs
            self._container_temp_root_slot_names = saved_container_temp_root_slot_names
            self._except_binding_names = saved_except_binding_names
        if worker_timing:
            sys.stderr.write(
                "pcc frontend generator body done function=" + fd.name + "\n"
            )
        if not body_abandoned:
            if not self._builder_block_is_terminated():
                self._emit_generator_finish()
            self._emit_generator_shared_exits(self._generator_ctx_stack[-1])

            emit_generator_operand_restores(self)
            emit_generator_borrowed_owner_retirement(self)
            # A method generator's frame shows ``Class.method``.
            self._instrument_python_activation(
                fn, function_qualname(self, fd, class_info), captured=_generator_captures(self, fd, class_info),
                generator=fn.args[0])
        self.builder = saved_builder
        self.current_function = saved_fn
        self.current_func_def = saved_fd
        self.env = saved_env
        self.env_class_hint = saved_env_class_hint
        self.env_class_object_hint = saved_env_class_object_hint
        self.env_list_elem_class_hint = saved_env_list_elem_class_hint
        self.loop_stack = saved_loops
        self._box_int_locals = saved_box_int_locals
        self._exact_int_env_flags = saved_exact_int_flags
        self._current_global_names = saved_global_names
        self._current_param_names = saved_current_param_names
        self._owned_local_names = saved_owned_local_names
        self._owned_local_has_value = saved_owned_local_has_value
        self._owned_local_flag_slots = saved_owned_local_flag_slots
        self._owned_local_flag_allocas = saved_owned_local_flag_allocas
        self._gc_rooted_local_names = saved_gc_rooted_local_names
        self._gc_rooted_local_order = saved_gc_rooted_local_order
        self._borrowed_gc_rooted_local_names = saved_borrowed_gc_rooted_local_names
        self._pinned_gc_rooted_local_names = saved_pinned_gc_rooted_local_names
        self._generator_ctx_stack.pop()
        self.current_class = saved_class
        self.current_method_kind = saved_method_kind
        return fn

    def _generator_shared_exit(self, ctx, kind: str):
        """The resume function's one shared exit of KIND ("park" or "finish").

        Every park and every return ends the activation, and each used to
        release every owned local inline, so a resume function's cleanup grew
        with parks times owned locals (a 263-line gateway function lowered to
        21935 release sequences). Each exit now does its own part and
        branches here; the exit releases the union of the exits' owned locals
        once, each by its runtime flag, after the body is complete. A park
        stores its state, the slot of the yielded owner to take (or null) and
        otherwise the value to return in entry slots the exit reads; no phi
        names the parks, so nothing depends on which block a park's branch
        ends up in (Stage1's direct capture rejected the first, phi-based
        exits). Returns None where an exit keeps its inline cleanup: a
        function with owned valueclass payload roots, or
        ``PCC_GENERATOR_SHARED_EXIT=0``.
        """
        if str(os.environ.get("PCC_GENERATOR_SHARED_EXIT", "1") or "1").strip() == "0":
            return None
        fn = self.current_function
        records = self._fn_valueclass_payload_root_slots.get(fn.name, ())
        for record in records:
            if not record[3]:
                return None
        exits = ctx.setdefault("shared_exits", {})
        shared = exits.get(kind)
        if shared is not None:
            return shared
        label = "gen.shared.finish"
        if kind == "park":
            label = "gen.shared.exit"
        block = fn.append_basic_block(name=self._fresh(label))
        shared = {
            "kind": kind,
            "block": block,
            "value": self._alloca_in_entry(
                _CSTR, name=self._fresh("gen.exit.value"), init_null=True,
            ),
            "owned": {},
            "rooted": {},
        }
        if kind == "park":
            shared["state"] = self._alloca_in_entry(_I64, name=self._fresh("gen.exit.state"))
            shared["take"] = self._alloca_in_entry(
                _CSTR, name=self._fresh("gen.exit.take"), init_null=True,
            )
        exits[kind] = shared
        return shared

    def _generator_shared_exit_merge(self, shared, skip_name) -> None:
        """Add this exit's cleanup plan (its exact slots and flags) to SHARED."""
        plan = self._owned_local_cleanup_plan(skip_name)
        for owned_entry in plan[0]:
            key = (id(owned_entry[1]), id(owned_entry[2]))
            if key not in shared["owned"]:
                shared["owned"][key] = owned_entry
        for root_entry in plan[1]:
            key = id(root_entry[1])
            if key not in shared["rooted"]:
                shared["rooted"][key] = root_entry

    def _emit_generator_shared_suffix_spine(self, ctx, info):
        """Emit the common owned suffix once, stopping at each state's cutoff.

        The static prefix has already run and its state value dominates this
        spine. Every eligible suffix is an exact prefix of the retained plan;
        no state runs an entry that its original suffix did not contain.
        Each continuation still owns its original park-specific cleanup.
        """
        longest = info[4]
        by_cutoff = {}
        for state_id, target, cutoff in info[5]:
            by_cutoff.setdefault(cutoff, []).append((state_id, target))
        state = info[1]
        entry = self.current_function.append_basic_block(self._fresh("gen.save.spine"))
        self.builder.position_at_end(entry)
        frame = self._generator_current_frame(ctx)
        begin = 0
        for cutoff in sorted(by_cutoff):
            self._emit_generator_frame_save_plan(ctx, longest[begin:cutoff], frame)
            cases = by_cutoff[cutoff]
            if cutoff == len(longest):
                if len(cases) == 1:
                    self.builder.branch(cases[0][1])
                else:
                    dispatch = self.builder.switch(state, cases[0][1])
                    for state_id, target in cases[1:]:
                        dispatch.add_case(ir.Constant(_I64, state_id), target)
                break
            next_block = self.current_function.append_basic_block(self._fresh("gen.save.spine"))
            if len(cases) == 1:
                state_id, target = cases[0]
                is_cutoff = self.builder.icmp_unsigned(
                    "==", state, ir.Constant(_I64, state_id),
                    name=self._fresh("gen.save.cutoff"),
                )
                self.builder.cbranch(is_cutoff, target, next_block)
            else:
                dispatch = self.builder.switch(state, next_block)
                for state_id, target in cases:
                    dispatch.add_case(ir.Constant(_I64, state_id), target)
            self.builder.position_at_end(next_block)
            begin = cutoff
        return entry

    def _emit_generator_shared_exits(self, ctx) -> None:
        """Fill the shared exits once the body has registered every slot."""
        # Finish each deferred save dispatch only now. The direct indexed
        # switch representation stores one contiguous case span: interleaving
        # its cases with the resume dispatch's cases while lowering the body
        # would corrupt both spans. All resume cases are complete here.
        for info in ctx.get("shared_frame_saves", {}).values():
            self.builder.position_at_end(info[6])
            cases = info[3]
            if info[5]:
                spine = self._emit_generator_shared_suffix_spine(ctx, info)
                self.builder.position_at_end(info[6])
                if not cases:
                    self.builder.branch(spine)
                else:
                    dispatch = self.builder.switch(info[1], spine)
                    for state_id, target in cases:
                        dispatch.add_case(ir.Constant(_I64, state_id), target)
                continue
            if len(cases) == 1:
                self.builder.branch(cases[0][1])
            else:
                dispatch = self.builder.switch(info[1], cases[0][1])
                for state_id, target in cases[1:]:
                    dispatch.add_case(ir.Constant(_I64, state_id), target)
        exits = ctx.get("shared_exits", {})
        for kind in ("park", "finish"):
            shared = exits.get(kind)
            if shared is None:
                continue
            self.builder.position_at_end(shared["block"])
            for owned_entry in shared["owned"].values():
                self._emit_release_owned_slot_if_flagged(
                    owned_entry[0], owned_entry[1], owned_entry[2],
                )
            for root_entry in shared["rooted"].values():
                self._emit_cleanup_root_clear(root_entry[1], root_entry[2])
            self._emit_exit_frame_leaves()
            # The exit's value slot is a plain entry cell: clear it after the
            # read so the returned frame keeps no stale object address.
            value = self.builder.load(shared["value"], name=self._fresh("gen.exit.value.load"))
            self.builder.store(ir.Constant(_CSTR, None), shared["value"])
            if kind == "finish":
                self.builder.ret(value)
                continue
            state = self.builder.load(shared["state"], name=self._fresh("gen.exit.state.load"))
            self.builder.call(
                self.runtime["py_gen_set_state"],
                [self._generator_current_object(ctx), state],
            )
            # A single owning park dominates its whole exit. Pass the
            # published root cell directly and return exactly what is taken.
            # Multiple parks may choose distinct cells or a plain value.
            sole_owner = shared.get("sole_owner")
            take_slot = sole_owner
            if take_slot is None:
                take_slot = self.builder.load(shared["take"], name=self._fresh("gen.exit.take.load"))
            # A null slot takes nothing (pcc_gc_take_slot returns null): that
            # park returns its value instead.
            taken = emit_return_handoff(self, take_slot, self._fresh("gen.yield.owner"))
            if sole_owner is not None:
                self.builder.ret(taken)
                continue
            no_take = self.builder.icmp_unsigned(
                "==", take_slot, ir.Constant(_CSTR, None),
                name=self._fresh("gen.exit.no.take"),
            )
            result = self.builder.select(
                no_take, value, taken, name=self._fresh("gen.exit.result"),
            )
            self.builder.ret(result)

    def _emit_generator_add_case(
        self,
        state_id: int,
        target: ir.Block,
    ) -> None:
        ctx = self._generator_ctx_stack[-1]
        cur = self.builder._block
        self.builder.position_at_end(ctx["dispatch_bb"])
        ctx["switch"].add_case(ir.Constant(_I64, state_id), target)
        self.builder.position_at_end(cur)

    def _generator_current_object(self, ctx) -> ir.Value:
        """The generator this resume body runs, reloaded from its rooted slot."""
        return self.builder.load(ctx["gen_root"], name=self._fresh("gen.current"))

    def _generator_current_frame(self, ctx) -> ir.Value:
        """The generator's frame, reloaded from its rooted slot."""
        return self.builder.load(ctx["frame_root"], name=self._fresh("gen.frame.current"))

    def _generator_frame_helper(self, operation: str):
        # Ordinary Python address values are boxed integers. Runtime/C-ABI
        # generators can carry opaque native pointers, so retain their checked
        # frame path instead of claiming a managed-object-only frame.
        proven = (
            self._known_object_refcounts
            and not self._freestanding_module
            and not self._runtime_port_module
            and not self._module_has_c_abi_export
        )
        prefix = "py_gen_frame_" if proven else "py_list_"
        return self.runtime[prefix + operation]

    def _generator_frame_take(self, frame: ir.Value, index: int, name: str) -> ir.Value:
        """Move one saved owner out of the frame into the resumed activation.

        The frame holds a generator's locals and operand roots only while it
        is suspended; a copy would keep each value alive until the next
        suspension or completion, after the body rebound or dropped it.
        """
        position = ir.Constant(_I64, index)
        take = self._generator_frame_helper("get")
        if take.name == "py_gen_frame_get":
            return self.builder.call(self.runtime["py_gen_frame_take"], [frame, position], name=name)
        value = self.builder.call(take, [frame, position], name=name)
        self.builder.call(
            self._generator_frame_helper("set"),
            [frame, position, ir.Constant(_CSTR, None)],
        )
        return value

    def _generator_frame_save_plan(self, ctx):
        # cpy for-loop targets hold raw libpython pointers while their loop
        # is being emitted; the lowering proves that these names are not read
        # across a suspension before registering them here.
        skip_names = ctx.get("cpy_skip_save_names", ())
        move_owned = self._generator_frame_helper("set").name == "py_gen_frame_set"
        plan = []
        for name, (idx, slot) in ctx["frame_slots"].items():
            if name in skip_names:
                continue
            flag = (self._owned_local_flag_slots.get(name)
                    if (move_owned and name in self._owned_local_names
                        and name in self._owned_local_has_value
                        and self._owned_local_flag_allocas.get(name) is slot) else None)
            plan.append((idx, slot, flag))
        return plan

    def _emit_generator_frame_save_plan(self, ctx, plan, frame=None) -> None:
        # One load serves the whole save: its runtime calls reach no gate.
        if frame is None:
            frame = self._generator_current_frame(ctx)
        if len(plan) > 1 and moves_itself(self) and all(flag is not None for _idx, _slot, flag in plan):
            emit_frame_moves(self, frame, plan)
            return
        for idx, slot, flag in plan:
            if flag is not None:
                emit_frame_move(self, frame, idx, slot, flag)
                continue
            value = self.builder.load(slot, name=self._fresh("gen.save"))
            self.builder.call(
                self._generator_frame_helper("set"),
                [frame, ir.Constant(_I64, idx), value],
            )

    def _emit_generator_save_frame(self) -> None:
        ctx = self._generator_ctx_stack[-1]
        self._emit_generator_frame_save_plan(ctx, self._generator_frame_save_plan(ctx))

    def _generator_store_park_exit(self, shared, state_word, result_slot, value) -> None:
        self.builder.store(state_word, shared["state"])
        first = "sole_owner" not in shared
        shared["sole_owner"] = None
        if result_slot is not None:
            owner = self._as_gc_ptr(result_slot)
            if first:
                shared["sole_owner"] = owner
            self.builder.store(owner, shared["take"])
            self.builder.store(ir.Constant(_CSTR, None), shared["value"])
        else:
            self.builder.store(ir.Constant(_CSTR, None), shared["take"])
            self.builder.store(value, shared["value"])

    def _emit_shared_generator_frame_save(self, ctx, shared, state_id, state_word, result_slot, value) -> bool:
        """Share the static frame-save prefix of parks with the same owners.

        The early shared edge reaches the same root-stack state as the
        existing shared park exit: no handled exception scopes, and the
        frame save itself enters/leaves no activation root frames. The
        dedicated registered delegate handoff carries the fresh owner.
        The park-specific suffix keeps exactly its original slots and flags.
        """
        count = ctx["frame_slot_prefix_count"]
        plan = self._generator_frame_save_plan(ctx)
        # An omitted initial slot (e.g. the yielded owner) or any non-owned
        # prefix entry keeps the original inline save. Since the prefix was
        # registered at entry, its exact slot/flag identities dominate all
        # eligible parks.
        prefix = plan[:count]
        if len(prefix) != count:
            return False
        for index, (position, _slot, flag) in enumerate(prefix):
            if position != index or flag is None:
                return False
        key = tuple((id(slot), id(flag)) for _idx, slot, flag in prefix)
        saved = ctx.setdefault("shared_frame_saves", {})
        info = saved.get(key)
        suffix = self.current_function.append_basic_block(self._fresh("gen.save.suffix"))
        self._generator_store_park_exit(shared, state_word, result_slot, value)
        if info is None:
            block = self.current_function.append_basic_block(self._fresh("gen.save.shared"))
            self.builder.branch(block)
            self.builder.position_at_end(block)
            self._emit_generator_frame_save_plan(ctx, prefix)
            state = self.builder.and_(
                self.builder.load(shared["state"], name=self._fresh("gen.save.state.word")),
                ir.Constant(_I64, (1 << _STATE_BITS) - 1), name=self._fresh("gen.save.state"),
            )
            # The terminator and all its cases are emitted together after
            # the main resume dispatch has received its last case, where the
            # save ends: it may have blocks of its own.
            info = [block, state, prefix, [], [], [], self.builder._block]
            saved[key] = info
        else:
            self.builder.branch(info[0])
        self.builder.position_at_end(suffix)
        tail = plan[count:]
        if tail and generator_save_suffix_matches(tail, info[4], count):
            if len(tail) > len(info[4]):
                info[4] = tail
            info[5].append((state_id, suffix, len(tail)))
        else:
            # Preserve the original program for nonowned, skipped or
            # different-identity plans, and avoid a new edge for empty saves.
            info[3].append((state_id, suffix))
            if tail:
                self._emit_generator_frame_save_plan(ctx, tail)
        return True

    def _emit_generator_finish(
        self,
        value: Optional[ir.Value] = None,
    ) -> None:
        ctx = self._generator_ctx_stack[-1]
        if value is None:
            value = self._emit_none_literal()
        for root_ptr in ctx.get("active_exception_unwind_roots", ()):
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [root_ptr, self._emit_none_literal()],
            )
        # Construct StopIteration while every live local is still registered
        # as an updateable root.  In particular, a return value preserved
        # across a parking finally block must not survive only as an SSA value
        # while py_gen_finish allocates the exception.
        result = self.builder.call(
            self.runtime["py_gen_finish"],
            [self._generator_current_object(ctx), value],
            name=self._fresh("gen.finish"),
        )
        # StopIteration now owns the return value, including an alias of a
        # saved cell. Keep that result while retiring frame/activation refs.
        emit_generator_terminal_frame_clear(self)
        shared = self._generator_shared_exit(ctx, "finish")
        if shared is None:
            self._emit_owned_local_cleanup()
            self.builder.ret(result)
            return
        self._generator_shared_exit_merge(shared, None)
        self.builder.store(result, shared["value"])
        self.builder.branch(shared["block"])

    def _emit_generator_return(self, stmt: Return) -> None:
        if stmt.value is None:
            self._emit_pending_finally_blocks()
            if not self._builder_block_is_terminated():
                self._emit_generator_finish()
            return

        ctx = self._generator_ctx_stack[-1]
        hidden = self._generator_return_value_name(stmt)
        frame_entry = ctx["frame_slots"].get(hidden)
        if frame_entry is None:
            raise L1CodegenError("generator return missing managed value slot")
        value_slot = frame_entry[1]
        value = self._emit_as_object(stmt.value)
        # Normalize the expression to one owned reference, then transfer that
        # reference into the heap-frame slot.  The slot is saved by any park in
        # a pending finally block and is rewritten by relocating collectors.
        if (
            isinstance(stmt.value, Name)
            and stmt.value.ident in self._owned_local_names
            and not self._value_is_owned_object(value)
        ):
            # Unlike an ordinary return, generator completion cleans every
            # local (and finally may overwrite this name). Capture a separate
            # owner instead of transferring the local's still-tracked owner.
            value = self._gc_retain(value, name=self._fresh("gen.return.retain"))
        else:
            value = self._retain_borrowed_return_value(value, stmt)
        value_root_ptr = self._as_gc_ptr(
            value_slot,
            name=self._fresh("gen.return.root"),
        )
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [value_root_ptr, value],
        )
        self._gc_release(value)

        saved_return_roots = self._return_cleanup_roots
        self._return_cleanup_roots = list(saved_return_roots) + [(self.current_function, value_slot, len(self.loop_stack))]
        try:
            self._emit_pending_finally_blocks()
        finally:
            self._return_cleanup_roots = saved_return_roots
        if self._builder_block_is_terminated():
            return
        # A finally block may park and resume through a separate entry edge.
        # The pre-finally cast no longer dominates that continuation.
        value_root_ptr = self._as_gc_ptr(
            value_slot,
            name=self._fresh("gen.return.resume.root"),
        )
        rooted_value = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), value_root_ptr],
            name=self._fresh("gen.return.value"),
        )
        self._emit_generator_finish(rooted_value)

    def _emit_generator_yield_value(
        self,
        value: ir.Value,
        *,
        resume_err_target: Optional[ir.Block] = None,
        resume_args_target: Optional[ir.Block] = None,
        result_slot=None,
        delegate_slot=None,
        source_yield: bool = False,
        yield_layout=None,
        passed_target: Optional[ir.Block] = None,
    ) -> None:
        """Suspend the function with ``value`` as the result of its resume.

        A ``source_yield`` gives the value to whoever iterates the generator.
        Any other suspension waits, which a source generator marks in its
        state so that its consumer can tell the two apart.

        With a ``passed_target`` the runtime may step the iterator in
        ``delegate_slot`` while the function stays suspended. The function
        then continues there, with the exception that ended the iterator.
        """
        ctx = self._generator_ctx_stack[-1]
        delegate = -1
        if delegate_slot is not None:
            for index, slot in ctx["frame_slots"].values():
                if slot is delegate_slot:
                    delegate = index
        result_name = None
        if result_slot is not None:
            # The producer published before any cleanup. Its registered owner
            # stays rooted while activation roots are retired; take it only
            # after the final operation that can park.
            for local_name, local in self.env.items():
                if local[0] is result_slot:
                    result_name = local_name
                    break
            if result_name is None:
                raise L1CodegenError("yield result has no registered local owner")
        worker_timing = str(
            os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", "") or ""
        ).strip().lower() in ("1", "true", "yes", "on")
        state_id = ctx["next_state"]
        ctx["next_state"] = state_id + 1
        word = _state_word(
            self, state_id, delegate, waits=ctx["source_generator"] and not source_yield,
            yield_layout=yield_layout,
        )
        state_word = ir.Constant(_I64, word)
        if passed_target is not None:
            if delegate < 0:
                raise L1CodegenError("delegated resume requires a frame cell")
            ctx["next_state"] = state_id + 2
            # What py_handled_context_set gave this function is what the
            # iterator has to see: then the function resumes to step it.
            own = self.builder.load(ctx["frame_slots"][".handled.base"][1], name=self._fresh("gen.handled.own"))
            state_word = self.builder.select(
                self.builder.icmp_unsigned("==", own, self._emit_none_literal()),
                ir.Constant(_I64, word | _PASSES), state_word, name=self._fresh("gen.passes.state"),
            )
        cont_bb = self.current_function.append_basic_block(
            name=self._fresh(f"gen.resume.{state_id}"),
        )
        if worker_timing:
            sys.stderr.write("pcc frontend generator yield save-frame start\n")
        saved_skip = ctx.get("cpy_skip_save_names", ())
        if result_name is not None:
            ctx["cpy_skip_save_names"] = tuple(saved_skip) + (result_name,)
        shared = None
        shared_save = False
        # Only the previously admitted, dedicated delegated-owner cell
        # uses this early common save edge. Ordinary yields, await outputs
        # and small hot virtual-thread functions retain the inline program.
        handoff = ctx.get("delegated_park_handoff")
        if handoff is not None and result_slot is handoff[1]:
            shared = self._generator_shared_exit(ctx, "park")
            if shared is not None:
                shared_save = self._emit_shared_generator_frame_save(
                    ctx, shared, state_id, state_word, result_slot, value,
                )
        if not shared_save:
            self._emit_generator_save_frame()
        ctx["cpy_skip_save_names"] = saved_skip
        if worker_timing:
            sys.stderr.write("pcc frontend generator yield save-frame done\n")
            sys.stderr.write("pcc frontend generator yield cleanup start\n")
        self._emit_suspend_handled_exception_scopes()
        if shared is None:
            shared = self._generator_shared_exit(ctx, "park")
        if shared is not None:
            # The shared park exit releases the union of every park's owned
            # locals, each by its flag; clear the yielded owner's flag so it
            # stays in its slot for the take after the cleanup.
            self._generator_shared_exit_merge(shared, result_name)
            if result_name is not None:
                result_flag = self._owned_local_flag_for(result_name, result_slot)
                if result_flag is not None:
                    self.builder.store(ir.Constant(_I1, 0), result_flag)
            self._emit_generator_add_case(state_id, cont_bb)
            if not shared_save:
                self._generator_store_park_exit(shared, state_word, result_slot, value)
            self.builder.branch(shared["block"])
            self.builder.position_at_end(cont_bb)
        else:
            self._emit_owned_local_cleanup(skip_name=result_name)
            if worker_timing:
                sys.stderr.write("pcc frontend generator yield cleanup done\n")
            self.builder.call(
                self.runtime["py_gen_set_state"],
                [self._generator_current_object(ctx), state_word],
            )
            if worker_timing:
                sys.stderr.write("pcc frontend generator yield add-case start\n")
            self._emit_generator_add_case(state_id, cont_bb)
            if worker_timing:
                sys.stderr.write("pcc frontend generator yield add-case done\n")
            if result_slot is not None:
                value = emit_return_handoff(
                    self, self._as_gc_ptr(result_slot), self._fresh("gen.yield.owner"),
                )
            self.builder.ret(value)
            self.builder.position_at_end(cont_bb)
        if passed_target is not None:
            self._emit_generator_add_case(state_id + 1, passed_target)
        if resume_args_target is not None:
            # Original throw arguments are ordinary managed values, never a
            # fake pending exception. Consume them before restoring handled
            # exceptions, chaining context, or invoking delegate callbacks.
            pending_args = self.builder.call(
                self.runtime["py_coroutine_has_throw_arguments"], [self._generator_current_object(ctx)],
                name=self._fresh("gen.resume.throw_args"),
            )
            normal_resume = self.current_function.append_basic_block(
                self._fresh("gen.resume.normal"),
            )
            self.builder.cbranch(
                self.builder.icmp_signed("!=", pending_args, ir.Constant(_I64, 0)),
                resume_args_target, normal_resume,
            )
            self.builder.position_at_end(normal_resume)
        self._emit_resume_handled_exception_scopes()
        pending = self.builder.call(
            self.runtime["py_err_occurred"],
            [],
            name=self._fresh("gen.resume.err"),
        )
        has_pending = self.builder.icmp_signed(
            "!=",
            pending,
            ir.Constant(_I64, 0),
            name=self._fresh("gen.resume.err.i1"),
        )
        ok_bb = self.current_function.append_basic_block(
            name=self._fresh("gen.resume.ok"),
        )
        err_target = resume_err_target
        if err_target is None:
            err_target = getattr(self, "_try_err_block", None)
            if err_target is None:
                err_target = self._ensure_fn_err_exit()
        # Only throw() and close() leave an exception for the resumed body.
        thrown_bb = self.current_function.append_basic_block(name=self._fresh("gen.resume.thrown"))
        self.builder.cbranch(has_pending, thrown_bb, ok_bb)
        self.builder.position_at_end(thrown_bb)
        self._emit_chain_pending_handled_exception()
        self.builder.branch(err_target)
        self.builder.position_at_end(ok_bb)

    def _emit_generator_take_send(self) -> ir.Value:
        ctx = self._generator_ctx_stack[-1]
        return self.builder.call(
            self.runtime["py_gen_take_send"],
            [self._generator_current_object(ctx)],
            name=self._fresh("gen.send.value"),
        )

    def _generator_yield_value_needs_retain(
        self,
        value: ir.Value,
        expr: Expr,
    ) -> bool:
        if not isinstance(value.type, ir.PointerType):
            return False
        if value in self._cpy_values:
            return False
        if self._expr_returns_unsafe_raw_pointer(expr):
            return False
        if self._value_is_owned_object(value):
            return False
        if isinstance(expr, Name):
            if expr.ident in getattr(self, "_owned_local_names", set()):
                return True
            if expr.ident in getattr(self, "_current_param_names", set()):
                return True
            if expr.ident in getattr(self, "_module_globals", {}):
                return True
            if expr.ident in self.env:
                return True
        if self._expr_returns_owned_object(expr):
            return False
        expr_ty = getattr(expr, "ty", None)
        return expr_ty is not None and self._is_object(expr_ty)

    def _emit_generator_yield_expr(self, expr: Call) -> ir.Value:
        if len(expr.args) > 1:
            raise NotImplementedError("yield accepts at most one value")
        layout = None
        if expr.args:
            item = expr.args[0]
            if (self.current_func_def.is_async and isinstance(item, Call) and item.builtin_callee
                    and isinstance(item.func, Name) and len(item.args) == 1 and not item.kwargs):
                from pcc.frontends.python.builtin_function_values import ASYNC_YIELD_HELPER
                from pcc.ir.eqsat.async_yield import checked_layout

                if item.func.ident == ASYNC_YIELD_HELPER:
                    layout = checked_layout(1 << _DELEGATE_SHIFT, 1 << (_DELEGATE_SHIFT + _DELEGATE_BITS), _PASSES)
                    if layout is not None:
                        item = item.args[0]
            value = self._emit_as_object(item)
            if self._generator_yield_value_needs_retain(value, item):
                value = self._gc_retain(
                    value,
                    name=self._fresh("gen.yield.retain"),
                )
        else:
            value = self._emit_none_literal()
        self._emit_generator_yield_value(value, source_yield=True, yield_layout=layout)
        return self._emit_generator_take_send()

    def _emit_generator_yield(self, expr: Call) -> None:
        sent = self._emit_generator_yield_expr(expr)
        self._gc_release(sent)

    def _emit_generator_yield_from_expr(self, expr: Call) -> ir.Value:
        """``yield from``: its value is what the delegate returns."""
        from pcc.frontends.python.codegen.async_await_lowering import emit_resumable_delegation

        if len(expr.args) != 1:
            raise NotImplementedError("yield from expects one iterable")
        return emit_resumable_delegation(self, expr, "py_obj_iter")

    def _emit_generator_yield_from(self, expr: Call) -> None:
        self._gc_release(self._emit_generator_yield_from_expr(expr))
