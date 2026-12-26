"""Prove an explicit raw ABI view without globally retyping opaque pointers."""
from pcc.frontends.python.py_ast import (
    Assign, Attr, AugAssign, Call, ClassDef, Delete, DynType, ExceptHandler,
    For, FuncDef, Global, IfExpr, Import, ImportFrom, IntType, Lambda, Name, Nonlocal,
    Raise, RawPointerType, Return, TupleExpr, ListExpr, With,
)
from pcc.frontends.python.pipeline_exports import module_import_origins, scope_binding_counts
from pcc.frontends.python.py_ast_contract import PY_AST_FIELD_NAME_OVERRIDES
from pcc.frontends.python.typing_values import cast_has_two_operands

# These are explicit unsafe pointer operations, not Python-object producers.
# The result stays unknown in inference: only an explicit c_ptr destination
# selects this unmanaged ABI view. In particular, tag_int is NOT a raw address.
_RAW_VIEW_INTRINSICS = frozenset({
    'malloc', 'calloc', 'realloc', 'cstr', 'global_addr', 'function_addr',
    'global_load_ptr', 'ptr_add', 'stack_alloc', 'int_to_ptr', 'null', 'frame_address',
    'capture_gc_registers', 'load_ptr',
    'memset', 'memcpy', 'memmove', 'getenv', 'call_ptr0', 'call_ptr1', 'call_ptr2',
    'call_ptr3', 'call_ptr4', 'call_ptr_ptr_i64', 'call_ptr_ptr_ptr_i32',
    'call_ptr_ptr_ptr_i64_ptr', 'call_ptr_i64_i64', 'dynamic_library_open',
    'dynamic_library_open_global', 'darwin_library_open_first', 'dynamic_library_symbol',
    'darwin_libsystem_symbol',
    'darwin_errno_location', 'page_alloc', 'getcwd', 'va_arg_ptr', 'va_cursor',
    'uname_field', 'initial_environ', 'va_start',
})


def is_typing_cast(host, expr):
    """Recognize the imported function, including a compiled sibling module.

    The spelling alone cannot distinguish the module from a parameter or
    an application object. Only a stable import can select a raw ABI view.
    """
    if not isinstance(expr, Call) or len(expr.args) != 2 or expr.kwargs:
        return False
    func = expr.func
    if isinstance(func, Attr) and func.name == "cast" and isinstance(func.obj, Name):
        local = func.obj.ident
        expected = ("typing", "")
    elif isinstance(func, Name):
        local = func.ident
        expected = ("typing", "cast")
    else:
        return False
    if local in host.env:
        return False
    origins = host._module_import_origins
    if origins is None:
        origins = module_import_origins(host.ast_module.body)
        host._module_import_origins = origins
    origin = origins.get(local)
    if origin is not None:
        return (origin == expected and host.class_lowering.module_binding_counts().get(local) == 1
                and cast_has_two_operands(expr))
    if local != "cast" and not isinstance(func, Attr):
        return False
    current = host.current_func_def
    if current is not None and module_import_origins(current.body).get(local) == expected:
        return (scope_binding_counts(current.body, module_scope=False).get(local) == 1
                and cast_has_two_operands(expr))
    return (isinstance(func, Name) and local == "cast" and origins.get("*") == ("typing", "*")
            and local not in host.class_lowering.module_binding_counts() and cast_has_two_operands(expr))


def _binds(target, name):
    if isinstance(target, Name):
        return target.ident == name
    if isinstance(target, (TupleExpr, ListExpr)):
        return any(_binds(item, name) for item in target.elems)
    return False


def _local_sources(function, name):
    """All lexical stores, conservatively rejecting non-simple bindings."""
    sources = []
    pending = list(function.body)
    while pending:
        node = pending.pop()
        if node is None or isinstance(node, (str, int, float, bool, bytes)):
            continue
        if isinstance(node, (Global, Nonlocal)) and name in node.names:
            return None
        if isinstance(node, (FuncDef, ClassDef)):
            if node.name == name:
                return None
            continue
        if isinstance(node, Lambda):
            continue
        if isinstance(node, Assign):
            if any(_binds(target, name) for target in node.targets):
                if node.annotation is not None and not isinstance(node.annotation, RawPointerType):
                    return None
                if not node.has_value:
                    continue
                if not all(isinstance(target, Name) for target in node.targets):
                    return None
                sources.append(node.value)
        elif isinstance(node, (Delete, AugAssign)):
            targets = node.targets if isinstance(node, Delete) else (node.target,)
            if any(_binds(target, name) for target in targets):
                return None
        elif isinstance(node, For) and _binds(node.target, name):
            return None
        elif isinstance(node, With):
            if any(target is not None and _binds(target, name) for _expr, target in node.items):
                return None
        elif isinstance(node, ExceptHandler) and node.name == name:
            return None
        elif isinstance(node, Import):
            if any((alias or module.split('.')[0]) == name for module, alias in node.names):
                return None
        elif isinstance(node, ImportFrom):
            if any((alias or imported) == name for imported, alias in node.names):
                return None
        elif isinstance(node, Call) and isinstance(node.func, Name) and node.func.ident == '_walrus':
            if node.args and _binds(node.args[0], name):
                return None
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        for field in PY_AST_FIELD_NAME_OVERRIDES.get(type(node).__name__, ()):
            if field not in ('span', 'ty', 'annotation', 'return_ty'):
                pending.append(getattr(node, field, None))
    return sources


def raw_abi_expression_provenance(host, expr, visiting=()):
    """True only for a proven low-level view at an explicit raw destination.

    Unknown parameters and Python results do not qualify merely because their
    physical representation is ptr. Every local store must have a raw origin;
    mixed branches, rebinding, deletion and lexical shadowing fail closed.
    """
    if isinstance(expr, Name):
        function = host.current_func_def
        if function is None or expr.ident in visiting:
            return False
        sources = _local_sources(function, expr.ident)
        if sources is None:
            return False
        for arg in function.args:
            if arg.name == expr.ident:
                if not isinstance(arg.annotation, RawPointerType):
                    return False
                if not sources:
                    return True
        if not sources:
            return False
        return all(raw_abi_expression_provenance(host, source, visiting + (expr.ident,))
                   for source in sources)
    if isinstance(expr.ty, RawPointerType):
        return True
    if not isinstance(expr.ty, (DynType, IntType)):
        return False
    if isinstance(expr, IfExpr):
        return (raw_abi_expression_provenance(host, expr.then_e, visiting)
                and raw_abi_expression_provenance(host, expr.else_e, visiting))
    if is_typing_cast(host, expr):
        # cast(T, v) is v itself, so it carries v's provenance.
        return raw_abi_expression_provenance(host, expr.args[1], visiting)
    if not isinstance(expr, Call) or not isinstance(expr.func, Name):
        return False
    name = expr.func.ident
    if name in host.functions:
        return _helper_returns_raw_view(host, name, visiting)
    if host._unsafe_intrinsic_for_name(name) in _RAW_VIEW_INTRINSICS:
        return True
    if name in host.env or name in getattr(host, '_module_globals', {}):
        return False
    declaration = getattr(host, '_extern_decls', {}).get(name)
    if declaration is not None:
        restype = declaration[2]
        return restype == 'c_rawptr' or (
            restype == 'c_ptr' and not host._raw_addresses_are_ints()
        )
    return False


def _function_returns(function):
    """Every ``return`` of this body, not of nested definitions."""
    returns = []
    pending = list(function.body)
    while pending:
        node = pending.pop()
        if node is None or isinstance(node, (str, int, float, bool, bytes)):
            continue
        if isinstance(node, (FuncDef, ClassDef, Lambda)):
            continue
        if isinstance(node, Return):
            returns.append(node)
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        for field in PY_AST_FIELD_NAME_OVERRIDES.get(type(node).__name__, ()):
            if field not in ('span', 'ty', 'annotation', 'return_ty'):
                pending.append(getattr(node, field, None))
    return returns


def _helper_returns_raw_view(host, name, visiting):
    """A private helper whose every return is a proven raw view yields one.

    ``def _record_at(i): return int_to_ptr(base + i * SIZE)`` hands its caller
    the same unmanaged address as the intrinsic does, but under the ``dyn``
    type of a Python result. Only an application runtime port's unannotated
    private helper qualifies: an annotation, a C ABI export, a generator, a
    bare ``return`` or a path that falls off the end keeps the call opaque.
    """
    if not _managed_runtime_port(host):
        return False
    function = host.functions.get(name)
    symbol = getattr(function, "name", None)
    definition = getattr(host, "_native_symbol_funcdefs", {}).get(symbol)
    if (definition is None or definition.has_return_annotation
            or symbol in host._manual_pointer_abi_functions
            or host._funcdef_has_yield_sentinel(definition)):
        return False
    key = "call:" + name
    if key in visiting:
        return False
    # Falling off the end returns None, a Python object.
    if not definition.body or not isinstance(definition.body[-1], (Return, Raise)):
        return False
    returns = _function_returns(definition)
    if not returns or any(ret.value is None for ret in returns):
        return False
    # Names of the caller's locals do not bind in the callee.
    callee_visiting = tuple(item for item in visiting if item.startswith("call:")) + (key,)
    saved = host.current_func_def
    host.current_func_def = definition
    try:
        return all(raw_abi_expression_provenance(host, ret.value, callee_visiting)
                   for ret in returns)
    finally:
        host.current_func_def = saved


def _managed_runtime_port(host):
    """An application runtime port: pointer-lane inference, managed frames.

    The runtime library and freestanding modules suppress implicit GC roots and
    borrowed-return retains, so an unannotated pointer there is never managed.
    """
    return (getattr(host, "_runtime_port_module", False)
            and not getattr(host, "_freestanding_module", False)
            and not getattr(host, "_suppress_implicit_gc_roots", False))


def reject_raw_value_for_object_slot(host, expr, what, hint):
    """Fail closed when a proven raw view would become a managed object.

    Pointer intrinsics in a runtime port infer as ``dyn`` like Python objects.
    An unannotated return is a managed object slot there: returning a local or
    parameter retains it, which writes a reference count into foreign memory
    such as an Objective-C ``isa``. Passing the view as an argument only roots
    it, and the collector ignores an address it does not own.
    """
    if expr is None or not _managed_runtime_port(host):
        return
    if isinstance(getattr(expr, "ty", None), RawPointerType):
        # A declared raw value already stops at the coercion boundary.
        return
    if not raw_abi_expression_provenance(host, expr):
        return
    from pcc.frontends.python.codegen.errors import L1CodegenError

    span = getattr(expr, "span", None)
    where = (span.file + ":" + str(span.line) + ":" + str(span.col) + ": "
             if span is not None else "")
    raise L1CodegenError(
        where + "raw pointer reaches " + what + ", a managed Python object "
        "slot in a runtime port; " + hint
    )


def reject_raw_helper_result_for_managed_target(host, stmt):
    """Fail closed when a helper's raw result is bound to a managed slot.

    A private helper that returns a raw view (``return int_to_ptr(...)``)
    without ``-> c_ptr`` gives its caller a ``dyn`` result. A managed caller
    owns a bound result: its reference-count and release operations then
    write into the foreign memory the address names. Passing the same result
    straight to a call is unaffected, as is a binding in a manual-ABI export.
    """
    if not _managed_runtime_port(host):
        return
    current = getattr(host, "current_function", None)
    function = host.current_func_def
    if (current is None or function is None
            or current.name in host._manual_pointer_abi_functions):
        return
    value = getattr(stmt, "value", None)
    if (not isinstance(value, Call) or not isinstance(value.func, Name)
            or value.func.ident not in host.functions):
        return
    if (isinstance(getattr(value, "ty", None), RawPointerType)
            or isinstance(getattr(stmt, "annotation", None), RawPointerType)):
        return
    if not _helper_returns_raw_view(host, value.func.ident, ()):
        return
    from pcc.frontends.python.codegen.errors import L1CodegenError
    target = stmt.targets[0] if stmt.targets else None
    label = (repr(target.ident) if isinstance(target, Name) else "an assignment target")
    span = getattr(stmt, "span", None)
    where = (span.file + ":" + str(span.line) + ":" + str(span.col) + ": "
             if span is not None else "")
    raise L1CodegenError(
        where + "raw pointer returned by " + repr(value.func.ident) + " reaches "
        + label + " of " + repr(function.name) + ", a managed Python object slot in a "
        "runtime port; annotate the return of " + repr(value.func.ident) + " -> c_ptr"
    )


def _returns_parameter(definition, parameter):
    """Whether an unannotated body returns ``parameter`` itself."""
    if definition is None or definition.has_return_annotation:
        return False
    for ret in _function_returns(definition):
        value = ret.value
        branches = (value.then_e, value.else_e) if isinstance(value, IfExpr) else (value,)
        if any(isinstance(item, Name) and item.ident == parameter for item in branches):
            return True
    return False


def reject_raw_argument_returned_by_callee(host, expr, symbol, parameter, display):
    """Fail closed when a raw argument comes back as the callee's result.

    Rooting an argument is inert, but an unannotated helper that returns its
    parameter retains it: the reference count lands in the foreign memory.
    """
    if symbol in host._manual_pointer_abi_functions:
        return
    definition = getattr(host, "_native_symbol_funcdefs", {}).get(symbol)
    if not _returns_parameter(definition, parameter):
        return
    reject_raw_value_for_object_slot(
        host, expr,
        "object parameter " + repr(parameter) + " of " + repr(display)
        + " (returned by it)",
        "annotate the parameter and the return c_ptr",
    )
