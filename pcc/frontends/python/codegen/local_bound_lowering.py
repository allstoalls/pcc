"""Lexical boundness, separate from value representation and reference ownership."""

from pcc.ir.compat import ir
from pcc.frontends.python.py_ast import (
    RawPointerType,
    Assign,
    AugAssign,
    Break,
    Continue,
    Delete,
    ExceptHandler,
    ExprStmt,
    For,
    Global,
    If,
    Nonlocal,
    Pass,
    Raise,
    Return,
    Try,
    While,
    With,
    Call,
    ClassDef,
    DynType,
    FuncDef,
    Import,
    ImportFrom,
    IntType,
    Lambda,
    Name,
    TupleExpr,
    ListExpr,
)
from pcc.frontends.python.codegen.definite_assignment import (
    bound_load_facts, definitely_bound_loads, load_key, names_stored_once,
)
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.exact_int_lowering import collect_function_bindings
from pcc.frontends.python.codegen.hoist_analysis import _dataclass_field_names, _dataclass_field_value
from pcc.frontends.python.codegen.hoist_boxing import (
    CELL_READ, function_cells, function_local_bindings,
)
from pcc.frontends.python.assignment_expressions import written_name

_I1 = ir.IntType(1)


def function_named(host, name):
    """The compiled module function a bare name reads here, or None.

    A local variable of that name hides the function.
    """
    return None if name in host.env else host.functions.get(name)


# In place of a flag: a name is bound while its cell is not null.
BOUND_WHILE_SET = ir.Constant(_I1, 1)


def _bound_while_set(host, name) -> bool:
    """Whether the cell of a local says all that a flag would: it holds an
    object, or null before the first store and after ``del``."""
    entry = host.env.get(name)
    return (entry is not None and host.builder._direct_indexed_no_text and not host._generator_ctx_stack
            and isinstance(entry[1], ir.PointerType) and host._ir_type_matches(entry[1], ir.IntType(8).as_pointer())
            and not isinstance(entry[2], RawPointerType)
            and (host._is_object(entry[2]) or isinstance(entry[2], IntType))
            and not host._cpy_env_flags.get(name, False))


def local_bound_flag(host, name):
    return getattr(host, "_owned_local_flag_slots", {}).get(".bound." + name)


_FRAME_FLAG = ".isbound."


def generator_expression_binding_names(host, fd, frame_names) -> list:
    """Locals a generator binds outside a store statement: ``:=`` and ``class``.

    An import keeps its compile-time binding, which needs no slot.
    """
    if host._freestanding_module or host._runtime_port_module or host._module_has_c_abi_export:
        return []
    metadata_names = _collect_local_metadata_names(host, fd)
    return [name for name in function_local_bindings(fd)
            if name not in frame_names and name not in metadata_names]


def generator_bound_frame_names(host, fd) -> list:
    """Hidden frame names holding the boundness of a generator's locals.

    An ordinary function keeps an i1 per local. A generator's state must
    survive its suspensions, so a local that some load may find unbound gets a
    frame slot of its own: None while unbound, True once bound.
    """
    if host._freestanding_module or host._runtime_port_module or host._module_has_c_abi_export:
        return []
    unproven = bound_load_facts(fd)[1]
    return [_FRAME_FLAG + name for name in function_local_bindings(fd) if name in unproven]


def prepare_generator_boundness(host, fd, frame_slots) -> None:
    """Let the frame slots of ``generator_bound_frame_names`` serve the checks."""
    host._definitely_bound_loads |= definitely_bound_loads(fd)
    for name in function_local_bindings(fd):
        entry = frame_slots.get(_FRAME_FLAG + name)
        if entry is not None:
            host._owned_local_flag_slots[".bound." + name] = entry[1]


def _is_frame_flag(host, name, flag) -> bool:
    if not host._generator_ctx_stack:
        return False
    entry = host._generator_ctx_stack[-1]["frame_slots"].get(_FRAME_FLAG + name)
    return entry is not None and entry[1] is flag


def _bound_marker(host, bound):
    if not bound:
        return host._emit_none_literal()
    return host.builder.load(
        declare_runtime_global(host.module, "py_True"), name=host._fresh("local.bound.marker"),
    )


def load_local_bound(host, name):
    """The i1 that tells whether ``name`` is bound now."""
    flag = local_bound_flag(host, name)
    if flag is BOUND_WHILE_SET:
        held = host.builder.load(host.env[name][0], name=host._fresh(name + ".bound.value"))
        return host.builder.icmp_unsigned(
            "!=", held, ir.Constant(held.type, None), name=host._fresh(name + ".bound"),
        )
    if not _is_frame_flag(host, name, flag):
        return host.builder.load(flag, name=host._fresh(name + ".bound"))
    return host.builder.icmp_unsigned(
        "!=", host.builder.load(flag, name=host._fresh(name + ".bound.marker")),
        _bound_marker(host, False), name=host._fresh(name + ".bound"),
    )


def module_locals_are_globals(host):
    """PEP 667 gives a module's top-level code its live global namespace.

    A class suite can execute in the module initializer's IR function, but
    its prepared namespace is distinct. Nested functions keep their own
    snapshot and binding rules.
    """
    lambda_scope = getattr(host, "_lambda_locals_scope", None)
    if lambda_scope is not None and lambda_scope[0] is host.current_function:
        return False
    return (
        host.current_func_def is None and host.current_class is None
        and getattr(host, "_class_body_scope", None) is None
        and getattr(host, "_class_namespace_context", None) is None
        and not host._generator_ctx_stack
    )


def _captured_name_storage(host, root, names) -> dict[str, bool]:
    """Whether each captured name of one function or lambda holds a cell.

    A read of a cell carries its own marker, and a ``nonlocal`` name always
    has one. A name the body only passes on to another function says nothing
    about its storage, and stays out of the answer.
    """
    storage: dict[str, bool] = {}
    pending = [root]
    while pending:
        node = pending.pop()
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        if isinstance(node, Nonlocal):
            for name in node.names:
                storage[name] = True
            continue
        if isinstance(node, Name):
            if node.ident in names:
                storage.setdefault(node.ident, False)
            continue
        if isinstance(node, Call) and isinstance(node.func, Name):
            if node.func.ident == CELL_READ:
                storage[node.args[1].value] = True
                continue
            if host._hoisted_capture_params.get(node.func.ident):
                pending.extend(argument for argument in node.args if not isinstance(argument, Name))
                continue
        for field in _dataclass_field_names(node):
            if field not in ("span", "ty", "annotation", "return_ty"):
                pending.append(_dataclass_field_value(node, field, None))
    return storage


def _exception_handler_names(body) -> set[str]:
    """Names the ``except ... as name`` clauses of one function body bind."""
    names: set[str] = set()
    pending = list(body)
    while pending:
        statement = pending.pop()
        if isinstance(statement, (FuncDef, ClassDef)):
            continue
        if isinstance(statement, ExceptHandler) and statement.name:
            names.add(statement.name)
        for field in ("body", "else_body", "finally_body", "handlers"):
            pending.extend(getattr(statement, field, ()))
    return names


def snapshot_local_bindings(host):
    """Source bindings represented by ordinary local slots, in declaration order.

    Never expose compiler storage (including closure cells) to user code.
    A frame we cannot describe completely retains the deferred diagnostic.
    """
    fd = host.current_func_def
    lambda_scope = getattr(host, "_lambda_locals_scope", None)
    if lambda_scope is not None and lambda_scope[0] is host.current_function:
        _adapter, params, captured, body = lambda_scope
        storage = _captured_name_storage(host, body, captured)
        if any(name not in storage or name not in host.env for name in captured):
            return None
        return [(name, False) for name in params] + [(name, storage[name]) for name in captured]
    if (fd is None or host._freestanding_module or host._runtime_port_module
            or host._module_has_c_abi_export or host._generator_ctx_stack
            or getattr(host, "_class_namespace_context", None) is not None):
        return None
    cells = set(function_cells(host, fd))
    # A frame lists its own names before the ones it captures.
    captured = host._hoisted_capture_params.get(fd.name) or ()
    # ``*args`` and ``**kwargs`` follow every named parameter in a frame.
    collected = [arg.name for arg in fd.args if arg.name and arg.kind in ("*args", "**kwargs")]
    named = [arg.name for arg in fd.args if arg.name and arg.name not in collected]
    local_names = function_local_bindings(fd)
    names = [name for name in named + collected if name in local_names]
    names.extend(name for name in local_names if name not in names)
    names = [name for name in names if name not in captured]
    names.extend(captured)
    storage = _captured_name_storage(host, fd.body, captured) if captured else {}
    for name in captured:
        if name not in storage:
            return None
        if storage[name]:
            cells.add(name)
    handler_names = _exception_handler_names(fd.body)
    bindings = []
    for name in names:
        entry = host.env.get(name)
        if entry is None and name in handler_names and name not in _collect_local_metadata_names(host, fd):
            # ``except E as name`` binds inside its handler only, and no
            # handler that binds it encloses this call.
            continue
        if (entry is None or (local_bound_flag(host, name) is None and name not in captured)
                or host._cpy_env_flags.get(name, False) or isinstance(entry[2], RawPointerType)):
            return None
        bindings.append((name, name in cells))
    return bindings


def is_unpublished_def(host, name: str) -> bool:
    """Whether ``name`` is a function that the compiler put in the module,
    such as a generator expression's. The module's namespace has no such
    name, so a read of it is always the function itself."""
    return name.startswith("__pcc_") and name not in host._module_globals


def mark_local_bound(host, name, bound=True) -> None:
    flag = local_bound_flag(host, name)
    if flag is not None and flag is not BOUND_WHILE_SET and not host._builder_block_is_terminated():
        if _is_frame_flag(host, name, flag):
            # Both markers are immortal, so the slot's owner needs no update.
            host.builder.store(_bound_marker(host, bound), flag)
        else:
            host.builder.store(ir.Constant(_I1, 1 if bound else 0), flag)


def mark_bound_target(host, target, bound=True) -> None:
    if isinstance(target, Name):
        mark_local_bound(host, target.ident, bound)
    elif isinstance(target, (TupleExpr, ListExpr)):
        for child in target.elems:
            mark_bound_target(host, child, bound)
    elif isinstance(target, Call) and isinstance(target.func, Name):
        if target.func.ident in ("*", "__starred__", "_walrus", "__walrus__"):
            for child in target.args:
                mark_bound_target(host, child, bound)


def is_preplanned_owned_local(host, name, slot) -> bool:
    """Match only storage registered with an owning map before body emission."""
    return slot is not None and host._owned_local_flag_allocas.get(
        ".planned.owner." + name,
    ) is slot


def _append_owned_metadata_children(node, pending) -> bool:
    """Project only statement children of a canonical frozen source node.

    Metadata is introduced by Assign/Import/ImportFrom statements, not
    expression nodes (including walrus calls). The order of each append
    matches the legacy reflected field order before the LIFO pop. Decline
    unknown records and malformed control containers to the old walker.
    """
    kind = type(node)
    try:
        if kind is If or kind is While or kind is For:
            body = node.body
            else_body = node.else_body
            if type(body) is not tuple or type(else_body) is not tuple:
                return False
            pending.extend(body)
            pending.extend(else_body)
            return True
        if kind is Try:
            body = node.body
            handlers = node.handlers
            else_body = node.else_body
            finally_body = node.finally_body
            if (type(body) is not tuple or type(handlers) is not tuple
                    or type(else_body) is not tuple or type(finally_body) is not tuple):
                return False
            pending.extend(body)
            pending.extend(handlers)
            pending.extend(else_body)
            pending.extend(finally_body)
            return True
        if kind is With or kind is ExceptHandler:
            body = node.body
            if type(body) is not tuple:
                return False
            pending.extend(body)
            return True
    except AttributeError:
        # No child was published before validating the complete container.
        return False
    return (kind is Assign or kind is AugAssign or kind is ExprStmt
            or kind is Return or kind is Pass or kind is Break
            or kind is Continue or kind is Raise or kind is Global
            or kind is Nonlocal or kind is Delete)


def _collect_local_metadata_names(host, fd):
    """Preserve metadata callback order while avoiding irrelevant AST fields."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    owned = (type(host) is L1CodeGen
             and host._owned_frozen_scope_input
             and host.current_func_def is fd
             and type(fd) is FuncDef
             and type(fd.body) is tuple)
    metadata_names = []
    pending = list(fd.body)
    while pending:
        node = pending.pop()
        if isinstance(node, Import):
            metadata_names.extend(alias or module.split(".", 1)[0] for module, alias in node.names)
            continue
        if isinstance(node, ImportFrom):
            if node.module != "builtins":
                metadata_names.extend(alias or name for name, alias in node.names)
            continue
        if isinstance(node, Assign):
            value = node.value
            marker = host._native_builtin_value_kind_for_expr(value)
            if (marker is not None or isinstance(value, Call) and isinstance(value.func, Name)
                    and getattr(host, "_extern_bindings", {}).get(value.func.ident) == "extern"):
                for target in node.targets:
                    if isinstance(target, Name):
                        metadata_names.append(target.ident)
        if node is None or isinstance(node, (str, int, float, bool, bytes)):
            continue
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        # A descendant's body/default target bindings are its own scope.
        if isinstance(node, (FuncDef, ClassDef, Lambda)):
            continue
        if owned and _append_owned_metadata_children(node, pending):
            continue
        for field in _dataclass_field_names(node):
            if field not in ("span", "ty", "annotation", "return_ty"):
                pending.append(_dataclass_field_value(node, field, None))
    return metadata_names


def prepare_local_boundness(host, fd, binding_plan=None) -> None:
    if host._freestanding_module or host._runtime_port_module or host._module_has_c_abi_export:
        return
    if binding_plan is None:
        binding_plan = collect_function_bindings(host, fd)
    names, bindings, first_write = binding_plan
    params = tuple(arg.name for arg in fd.args if arg.name)
    # Keys are source positions, so one module-wide set serves every function.
    host._definitely_bound_loads |= definitely_bound_loads(fd)
    # Reuse the existing representation inventory and entry-slot policy.
    # Compile-time imports/aliases own metadata, so a placeholder env entry
    # must never displace those bindings.
    metadata_names = _collect_local_metadata_names(host, fd)
    once = names_stored_once(fd) if host.builder._direct_indexed_no_text else ()
    for index in range(first_write, len(bindings)):
        name, ty = bindings[index]
        if name not in names or name in host.env or name in metadata_names:
            continue
        if ty is None:
            ty = DynType(name="dyn")
        if not (host._is_scalar(ty) or host._is_object(ty) or host._is_valueclass_payload_type(ty)):
            continue
        ir_ty = host._local_slot_ir_type(name, ty)
        slot = host._alloca_in_entry(ir_ty, name=name + ".addr", init_null=isinstance(ir_ty, ir.PointerType))
        host.env[name] = (slot, ir_ty, host._local_slot_decl_type(name, ty))
        if (isinstance(ir_ty, ir.PointerType)
                and not isinstance(ty, RawPointerType)
                and host._ir_type_matches(ir_ty, ir.IntType(8).as_pointer())):
            host._ensure_owned_local_gc_root(name, slot, ir_ty)
            host._ensure_owned_local_flag(name, slot, always=True)
            # This per-scope ledger is already saved/restored with the flags.
            # A flag alone does not prove that the physical map is owning.
            host._owned_local_flag_allocas[".planned.owner." + name] = slot
            if name in once:
                host._owned_local_flag_allocas[".stored.once." + name] = slot
    for name in names:
        if _bound_while_set(host, name):
            host._owned_local_flag_slots[".bound." + name] = BOUND_WHILE_SET
            continue
        flag = host._ensure_owned_local_flag(".bound." + name)
        if name in params:
            host._store_entry_initializer(flag, ir.Constant(_I1, 1))


def is_bound_here(host, expr) -> bool:
    """Whether the name ``expr`` needs no check that it is bound."""
    return local_bound_flag(host, expr.ident) is None or load_key(expr) in host._definitely_bound_loads


def check_local_bound(host, expr) -> None:
    if is_bound_here(host, expr):
        return
    ready = load_local_bound(host, expr.ident)
    ok = host.current_function.append_basic_block(name=host._fresh(expr.ident + ".bound.ok"))
    missing = host.current_function.append_basic_block(name=host._fresh(expr.ident + ".bound.error"))
    host.builder.cbranch(ready, ok, missing)
    host.builder.position_at_end(missing)
    host._emit_builtin_exception_and_branch(
        "UnboundLocalError", "cannot access local variable '" + written_name(expr.ident) + "' where it is not associated with a value", expr.span,
    )
    host.builder.position_at_end(ok)
