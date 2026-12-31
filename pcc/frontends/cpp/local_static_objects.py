"""Block objects with static storage that code initializes, N4659 [stmt.dcl]/4.

The object is zero-initialized storage. The first thread that reaches the
declaration initializes it, while others wait, and registers its destruction
with `atexit`. The guard variable and the functions that it is for are those of
the Itanium C++ ABI 3.3.3, so all units share the object of an inline function
or a template specialization. If the initialization throws, the next call
tries again.

An object with thread storage duration has a guard of its own thread, and its
destruction is registered for the end of the thread (thread_objects.py).

local_statics.py keeps the objects that need no code. Explicit gaps: a reference
that extends the lifetime of a temporary object, and shared objects in
constructors and destructors.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constinit import require_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.objects import mutable
from pcc.frontends.cpp.types import PointerType, ReferenceType, array_type, unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.static-initialization-analysis", message, coord)


def _encoding(function):
    return function.c_name[2:] if function.c_name.startswith("_Z") else str(len(function.c_name)) + function.c_name


def _numbered(seen):
    return "" if not seen else "_" + str(seen - 1) if seen <= 10 else "__" + str(seen - 1) + "_"


def shared_name(owner, name):
    """The name of the object `name` that all units defining `owner` share (Itanium C++ ABI 5.1.6)."""
    seen = owner.shared_statics.get(name, 0)
    owner.shared_statics[name] = seen + 1
    return "Z" + _encoding(owner) + "E" + str(len(name)) + name + _numbered(seen)


def local_name(function, name):
    """The parts of the name of a class in `function`: its encoding, the name in it, and the discriminator."""
    seen = function.local_classes.get(name, 0)
    function.local_classes[name] = seen + 1
    if name is None:
        return _encoding(function), "Ut" + (str(seen - 1) if seen else "") + "_", ""
    return _encoding(function), str(len(name)) + name, _numbered(seen)


def declare(parser, owner, dtype, name, for_init, constinit=False, thread=False):
    """The declaration whose declarator, for the object `name`, is ahead. Returns its statements."""
    from pcc.frontends.cpp.static_data_members import has_inline_definitions
    coord = name.coord
    shared = getattr(owner, "definition_linkage", None) == "external_odr"
    if shared and (getattr(owner, "constructor", False) or getattr(owner, "destructor", False)
                   or not has_inline_definitions(parser)):
        unsupported(coord, "this static object of an inline constructor or destructor is not implemented")
    if shared:
        encoding = shared_name(owner, name.value)
        storage, guard = "_Z" + encoding, "_ZGV" + encoding
    else:
        storage = parser._fresh_projection_name("__pcc_cpp_static_")
        guard = parser._fresh_projection_name("__pcc_cpp_guard_")
    parser.function_projection_names.update((storage, guard))
    parser.storage_name = name.value, storage
    parser.lifetimes.enter()
    enclosing_frame, parser.static_frame = parser.static_frame, parser.lifetimes.frames[-1]
    try:
        items = parser._init_declarator(dtype, for_init)
        parser.lifetimes.take_marks()  # The object outlives an exception that leaves the block later.
        cleanup = [entry.stmt for entry in parser.lifetimes.current_cleanup(coord)]
    finally:
        parser.storage_name, parser.static_frame = None, enclosing_frame
        parser.lifetimes.leave()
    if parser.cursor.tokens[parser.cursor.position - 1].value != ";":
        code = "cpp.unsupported.for-declaration-list" if for_init else "cpp.unsupported.init-declarator-list"
        raise CppDiagnostic(code, "multiple static init-declarators are not implemented", parser._peek().coord)
    symbol = parser.scope.names[name.value]
    symbol.jump_entry, symbol.thread_local = "static", thread
    statements, initializer, proven = [], None, False
    items = items if isinstance(items, list) else [items]
    if is_class_type(symbol.dtype):
        # [stmt.dcl]/4: a constant initializes the object before any code can use it.
        from pcc.frontends.cpp.constant_objects import constructed
        initializer, proven = constructed(parser, symbol, symbol.dtype, items)
    for item in items if initializer is None else []:
        if not isinstance(item, c_ast.Decl):
            statements.append(item)
        elif item.name != storage:
            if isinstance(symbol.dtype, ReferenceType):
                unsupported(coord, "a static reference to a temporary object is not implemented")
            statements.append(item)
        elif item.init is not None:
            statements += _store(parser, storage, symbol.dtype, item.init, coord)
    if (parser.switch_contexts or constinit) and is_class_type(symbol.dtype) and not proven:
        from pcc.frontends.cpp.dynamic_initialization import _reject_constant_construction
        _reject_constant_construction(unqualified(symbol.dtype).definition, statements, coord)
    symbol.constinit = constinit
    require_constant(symbol, bool(statements), coord)
    if cleanup:
        from pcc.frontends.cpp.dynamic_initialization import _destroy_at_exit
        statements.append(_destroy_at_exit(parser, cleanup, coord, thread))
    _define_storage(parser, storage, mutable(symbol.dtype), shared, coord, initializer, thread)
    if not statements:
        return c_ast.EmptyStatement(coord)
    if thread:
        from pcc.frontends.cpp.thread_objects import once
        _define_storage(parser, guard, "unsigned char", shared, coord, thread=True)
        return once(guard, statements, coord)
    _define_storage(parser, guard, "long long", shared, coord)
    return _once(parser, guard, statements, coord)


def shared_once(parser, symbol, statements, coord):
    """Run `statements`, which initialize the inline variable `symbol`, in one of the units that define it."""
    guard = "_ZGV" + _encoding(symbol)
    parser.function_projection_names.add(guard)
    _define_storage(parser, guard, "long long", True, coord)
    return _once(parser, guard, statements, coord)


def thread_guard(parser, symbol, coord):
    """The variable that tells whether this thread has initialized `symbol`, shared like the object."""
    guard = "_ZGV" + _encoding(symbol)
    parser.function_projection_names.add(guard)
    _define_storage(parser, guard, "unsigned char", not symbol.internal_linkage, coord, thread=True)
    return guard


def _define_storage(parser, name, dtype, shared, coord, initializer=None, thread=False):
    declaration = parser._decl(name, dtype, coord)
    declaration.storage = ["extern" if shared else "static", *(["thread_local"] if thread else [])]
    if initializer is not None and not shared:  # It comes after everything that its initializer can name.
        definition = parser._decl(name, dtype, coord, initializer)
        definition.storage = list(declaration.storage)
        parser.inline_constant_objects.append(definition)
    if shared:
        definition = parser._decl(name, dtype, coord, initializer if initializer is not None else
                                  c_ast.InitList([], coord) if dtype != "long long"
                                  and not isinstance(dtype, (ReferenceType, PointerType)) else
                                  c_ast.Constant("int", "0", coord))
        definition.definition_linkage = "external_odr_data"
        if thread:
            definition.storage = ["thread_local"]
        parser.inline_constant_objects.append(definition)
    parser.static_storage.append(declaration)


def _store(parser, name, dtype, value, coord):
    target = c_ast.ID(name, coord)
    if array_type(dtype) or is_class_type(dtype):
        local = parser._fresh_projection_name("__pcc_cpp_initial_")
        plain = mutable(dtype)
        size = c_ast.UnaryOp("sizeof", c_ast.ID(local, coord), coord)
        copy = c_ast.FuncCall(c_ast.ID("__builtin_memcpy", coord), c_ast.ExprList([
            c_ast.UnaryOp("&", target, coord), c_ast.UnaryOp("&", c_ast.ID(local, coord), coord), size], coord), coord)
        return [parser._decl(local, plain, coord, value), copy]
    return [c_ast.Assignment("=", target, value, coord)]


def _once(parser, guard, statements, coord):
    """Run `statements` unless the guard shows that they have run."""
    from pcc.frontends.cpp.heap_allocation import declare_function
    pointer = PointerType("long long")

    def call(function, result):
        declare_function(parser, function, result, (pointer,), coord)
        return c_ast.FuncCall(c_ast.ID(function, coord), c_ast.ExprList(
            [c_ast.UnaryOp("&", c_ast.ID(guard, coord), coord)], coord), coord)
    # The first byte tells that the object is initialized. __ATOMIC_ACQUIRE is 2.
    first = c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, PointerType("unsigned char"), coord), coord),
                       c_ast.UnaryOp("&", c_ast.ID(guard, coord), coord), coord)
    ready = c_ast.FuncCall(c_ast.ID("__atomic_load_n", coord), c_ast.ExprList(
        [first, c_ast.Constant("int", "2", coord)], coord), coord)
    region = c_ast.UnwindRegion(call("__cxa_guard_abort", "void"), True, coord)
    body = c_ast.Compound([region, *statements, c_ast.UnwindLeave(region, call("__cxa_guard_release", "void"), coord)],
                          coord)
    return c_ast.If(c_ast.UnaryOp("!", ready, coord),
                    c_ast.If(call("__cxa_guard_acquire", "int"), body, None, coord), None, coord)
