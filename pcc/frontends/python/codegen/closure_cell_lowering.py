"""Compiler-owned access to a closure's ordinary list-backed storage.

An internal NULL payload is unbound. Python None is the distinct py_None
object. The normal list getter/setter retain the shared GC slot/barrier and
publication-before-finalization contracts; no physical list layout is exposed
here. Only impossible source identifiers emitted by hoist_boxing reach this
lowering, so user callables cannot accidentally select it.
"""
from pcc.ir.compat import ir
from pcc.frontends.python.py_ast import (
    BoolLit,
    Call,
    DynType,
    Name,
    StrLit,
)
from pcc.frontends.python.codegen.hoist_boxing import (
    CELL_CAPTURE,
    CELL_READ,
    CELL_RECEIVER,
    CELL_UNBOUND,
    CLASS_NAMESPACE,
    FUNCTION_REDEFINE,
    GLOBAL_READ,
    cell_capture_key,
)


def _emit_global_read(host, expr):
    """The name an enclosing function's binding hides, in an owning root."""
    ident = expr.args[0].value
    missing = object()
    env = host.env
    saved = env.pop(ident, missing)
    # Nor is it asked whether that binding has a value yet.
    flags, flag_name = host._owned_local_flag_slots, ".bound." + ident
    saved_flag = flags.pop(flag_name, missing)
    context = getattr(host, "_class_namespace_context", None)
    if expr.args[1].value:
        host._class_namespace_context = None
    elif context is not None:
        # A class namespace that is a mapping is still asked first.
        outer = dict(context[3])
        outer.pop(ident, None)
        host._class_namespace_context = context[:3] + (outer,) + context[4:]
    sink = host._slot_call_result_sink(expr)
    previous = host._current_try_err_block()
    saved_cleanup = host._cpy_operand_cleanup_block
    try:
        root = host._emit_slot_call_operand(Name(expr.span, DynType(name="dyn"), ident), "global.read")
        if sink is None:
            value = host._take_slot_call_root(root)
            host._note_owned_object_value(value)
            return value
        target = previous if previous is not None else host._ensure_fn_err_exit()
        host._try_err_block = host._slot_call_cleanup_block((root,), target)
        host._cpy_operand_cleanup_block = host._try_err_block
        host._slot_call_check_status(host._emit_root_slot_move(sink, root), "global read", expr.span)
        host._slot_call_note_published(sink)
        host._release_slot_call_roots((root,))
        return host.builder.load(sink, name=host._fresh("global.read.current"))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cleanup
        host._class_namespace_context = context
        if saved is not missing:
            env[ident] = saved
        if saved_flag is not missing:
            flags[flag_name] = saved_flag


def _emit_class_namespace(host, expr):
    source = expr.args[0]
    if isinstance(source, Call):
        # A function-local class: the function captured the cell.
        return host._emit_owned_operand_runtime_call(
            expr, "py_class_cell_namespace", 1, operand_exprs=(source.args[0],))
    info = host.current_class
    if info is None or not info.calls_metaclass or info.class_cell_var is None:
        return host._emit_owned_operand_runtime_call(
            expr, "py_class_cell_namespace", 1, operand_exprs=(source,))
    sink = host._slot_call_result_sink(expr)
    output = sink if sink is not None else host._new_slot_call_root("class.namespace")
    host._slot_call_runtime_call(
        "py_class_cell_namespace", (info.class_cell_var,), result_slot=output, span=expr.span)
    if sink is None:
        return host._take_slot_call_root(output, source_expr=expr)
    return host.builder.load(output, name=host._fresh("class.namespace.current"))


def emit_closure_cell_expr(host, expr):
    if not isinstance(expr, Call) or not isinstance(expr.func, Name):
        return None
    if expr.func.ident == FUNCTION_REDEFINE:
        return host._emit_owned_operand_runtime_call(expr, "py_func_redefine", 2)
    if expr.func.ident == CLASS_NAMESPACE:
        return _emit_class_namespace(host, expr)
    if expr.func.ident == GLOBAL_READ:
        return _emit_global_read(host, expr)
    capture = expr.func.ident == CELL_CAPTURE
    receiver = expr.func.ident == CELL_RECEIVER
    if capture:
        if len(expr.args) != 2 or expr.kwargs or not isinstance(expr.args[1], StrLit):
            raise ValueError("malformed compiler class-cell capture")
    else:
        if expr.func.ident == CELL_UNBOUND and not expr.args and not expr.kwargs:
            return ir.Constant(ir.IntType(8).as_pointer(), None)
        if expr.func.ident != CELL_READ and not receiver:
            return None
        if not receiver and (
                len(expr.args) != 3 or expr.kwargs
                or not isinstance(expr.args[1], StrLit)
                or not isinstance(expr.args[2], BoolLit)):
            raise ValueError("malformed compiler closure-cell read")

    sink = host._slot_call_result_sink(expr)
    output = sink
    roots = []
    if output is None:
        output = host._new_slot_call_root("cell.payload")
        roots.append(output)
    previous = host._current_try_err_block()
    target = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cleanup = host._cpy_operand_cleanup_block
    try:
        host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
        host._cpy_operand_cleanup_block = host._try_err_block
        # A body's captured cell is a parameter nothing rebinds: its caller
        # keeps it alive, so the read needs no second owner.
        owner = host._emit_slot_call_operand(expr.args[0], "cell.source", borrow_stable=True)
        roots.append(owner)
        host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
        host._cpy_operand_cleanup_block = host._try_err_block
        if capture:
            key = cell_capture_key(expr.args[1].value)
            host._slot_call_runtime_call(
                "py_instance_getattr_default", (owner,), result_slot=output,
                suffix_args=(host._attr_name_ptr(key),), span=expr.span,
            )
            value = host.builder.load(output, name=host._fresh("class.cell.capture"))
            host._emit_attribute_error_if_null(value, key, expr.span)
        else:
            # py_list_getitem returns NEW: GC0 retains the selected item;
            # other modes retain the actual traced item under the graph lock
            # and preserve its result root through the terminal return bridge.
            # Keep the actual list owner leased through that call, and publish
            # its result before error probing or releasing the list temporary.
            host._slot_call_runtime_call(
                "py_list_getitem", (owner,), result_slot=output,
                suffix_args=(ir.Constant(ir.IntType(64), 0),), span=expr.span,
            )
            value = host.builder.load(output, name=host._fresh("cell.value"))
            # The runtime already raised IndexError for malformed empty cells.
            # Only a successful NULL payload denotes an unbound variable.
            bound = host.builder.icmp_unsigned(
                "!=", value, ir.Constant(value.type, None),
                name=host._fresh("cell.bound"),
            )
            ready = host.current_function.append_basic_block(name=host._fresh("cell.bound.ok"))
            missing = host.current_function.append_basic_block(name=host._fresh("cell.bound.error"))
            host.builder.cbranch(bound, ready, missing)
            host.builder.position_at_end(missing)
            name = "" if receiver else expr.args[1].value
            if receiver:
                exc = "RuntimeError"
                message = "super(): arg[0] deleted"
            elif expr.args[2].value:
                exc = "NameError"
                message = "cannot access free variable '" + name + "' where it is not associated with a value in enclosing scope"
            else:
                exc = "UnboundLocalError"
                message = "cannot access local variable '" + name + "' where it is not associated with a value"
            host._emit_builtin_exception_and_branch(
                exc, message, expr.span, about=name if exc == "NameError" else "")
            host.builder.position_at_end(ready)
        host._release_slot_call_roots((owner,))
        host._slot_call_note_published(output)
        if sink is not None:
            return host.builder.load(output, name=host._fresh("cell.current"))
        return host._take_slot_call_root(output)
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cleanup
