"""Objects with thread storage duration that need code, N4659 [basic.stc.thread], [basic.start.dynamic], [stmt.dcl].

Every thread has its own object, which starts from the constant initializer or
from zero. In a namespace, the first use of a variable by a thread initializes
all such objects of the unit in the order of their definitions
([basic.start.dynamic]/5 leaves this moment to the implementation). A use
therefore calls a function that does so and gives the address. It has the name
of the Itanium C++ ABI's thread wrapper. An object of a class with a constructor
or a destructor always has it unless it is declared `constinit`, so a unit that
only declares the variable knows that it must call it.

A block object has a guard variable of its own thread. The thread that reaches
the declaration first initializes it. If that throws, the next time tries again.

The system library runs the registered destructions when the thread ends, or
before the static objects are destroyed ([basic.start.term]/2).

Explicit gaps: Windows, data members, arrays of classes, inline variables, and
an external variable without such a class whose initializer is not constant:
another unit would read it without a call.
"""
from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple, is_x86_64_windows_triple
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete, trivial_special_members
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, unqualified


def available(parser):
    return not is_x86_64_windows_triple(parser.types.target_triple)


def _function_name(symbol):
    name = symbol.c_name
    return "_ZTW" + (name[2:] if name.startswith("_Z") else str(len(name)) + name)


def _prototype(parser, symbol):
    from pcc.frontends.cpp.heap_allocation import _prototype as publish
    declarations = len(parser.class_template_declarations)
    publish(parser, symbol.thread_function, PointerType(unqualified(symbol.dtype)), (), symbol.coord)
    if symbol.internal_linkage and len(parser.class_template_declarations) != declarations:
        parser.class_template_declarations[-1].storage = ["static"]
    parser.function_projection_names.add(symbol.thread_function)


def _needs_function(symbol, coord):
    if symbol.constinit or not is_class_type(symbol.dtype):
        return False
    try:
        require_complete(symbol.dtype, coord)
    except CppDiagnostic as error:
        if error.code != "cpp.incomplete-class":
            raise
        raise CppDiagnostic("cpp.unsupported.thread-local-objects",
                            "a use of a thread_local object before its class is complete is not implemented", coord)
    return not trivial_special_members(symbol.dtype)


def used(parser, symbol, coord):
    """The lvalue for a use of the namespace object `symbol`, or None if its name is enough."""
    if symbol.thread_function is None:
        if not available(parser) or not _needs_function(symbol, coord):
            return None
        symbol.thread_function = _function_name(symbol)
    if parser.unevaluated_depth:
        return None
    _prototype(parser, symbol)
    call = c_ast.FuncCall(c_ast.ID(symbol.thread_function, coord), c_ast.ExprList([], coord), coord)
    return c_ast.UnaryOp("*", call, coord)


def define(parser, symbol, initialize, first):
    """Run `initialize`, which parses the definition of `symbol`; collect the code that it adds."""
    code, parser.dynamic_initializers = parser.dynamic_initializers, parser.thread_initializers
    before = len(parser.dynamic_initializers)
    try:
        result = initialize()
    finally:
        parser.thread_initializers, parser.dynamic_initializers = parser.dynamic_initializers, code
    coord = symbol.coord
    needed = len(parser.thread_initializers) != before
    if needed and not available(parser):
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "a thread_local object that needs code is not implemented for Windows", coord)
    if not available(parser):
        return result
    if _needs_function(symbol, coord):
        symbol.thread_function = _function_name(symbol)
    elif needed:
        if not first or not symbol.internal_linkage:
            raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                                "dynamic initialization of a thread_local object that other declarations or units can "
                                "use is not implemented", coord)
        symbol.thread_function = _function_name(symbol)
    if symbol.thread_function is not None:
        parser.thread_functions.append(symbol)
    return result


def destroy_at_exit(parser, statements, coord):
    """The call that registers a function with these statements for the end of the thread."""
    from pcc.frontends.cpp.heap_allocation import _cast, _prototype as publish
    handler = parser._fresh_projection_name("__pcc_cpp_destroy_object_")
    publish(parser, handler, "void", (PointerType("void"),), coord)
    parser.class_template_declarations[-1].storage = ["static"]
    declaration = parser._decl(handler, "void", coord)
    unused = parser._decl("__pcc_cpp_unused", PointerType("void"), coord)
    declaration.type = c_ast.FuncDecl(c_ast.ParamList([unused], coord), declaration.type, coord)
    declaration.storage = ["static"]
    parser.destroying_functions.append(c_ast.FuncDef(declaration, None, c_ast.Compound(statements, coord), coord))
    pointer = PointerType("void")
    darwin = is_aarch64_darwin_triple(parser.types.target_triple)
    # The third argument, an address in this image, tells whose unloading must wait.
    register = "_tlv_atexit" if darwin else "__cxa_thread_atexit_impl"
    address = _cast(parser, c_ast.ID(handler, coord), pointer, coord)
    publish(parser, register, "int", (pointer,) * (2 if darwin else 3), coord)
    parser.function_projection_names.update((handler, register))
    null = _cast(parser, c_ast.Constant("int", "0", coord), pointer, coord)
    return c_ast.FuncCall(c_ast.ID(register, coord),
                          c_ast.ExprList([address, null] if darwin else [address, null, address], coord), coord)


def functions(parser):
    """The definitions behind the uses of this unit's variables."""
    from pcc.frontends.cpp.heap_allocation import _call
    if not parser.thread_functions:
        return []
    result, enter = [], None
    if parser.thread_initializers:
        coord = parser.thread_initializers[0].coord
        ready = parser._fresh_projection_name("__pcc_cpp_thread_ready_")
        flag = parser._decl(ready, "unsigned char", coord, c_ast.Constant("int", "0", coord))
        flag.storage = ["static", "thread_local"]
        # A use inside an initializer finds the flag set.
        started = c_ast.Assignment("=", c_ast.ID(ready, coord), c_ast.Constant("int", "1", coord), coord)
        body = c_ast.If(c_ast.UnaryOp("!", c_ast.ID(ready, coord), coord),
                        c_ast.Compound([started, *parser.thread_initializers], coord), None, coord)
        enter = parser._fresh_projection_name("__pcc_cpp_initialize_thread_")
        function = parser._decl(enter, "void", coord)
        function.type = c_ast.FuncDecl(c_ast.ParamList([], coord), function.type, coord)
        function.storage = ["static"]
        result += [flag, c_ast.FuncDef(function, None, c_ast.Compound([body], coord), coord)]
        parser.function_projection_names.update((ready, enter))
    for symbol in parser.thread_functions:
        coord = symbol.coord
        function = parser._decl(symbol.thread_function, PointerType(unqualified(symbol.dtype)), coord)
        function.type = c_ast.FuncDecl(c_ast.ParamList([], coord), function.type, coord)
        function.storage = ["static"] if symbol.internal_linkage else []
        statements = []
        if enter is not None:
            statements.append(c_ast.FuncCall(c_ast.ID(enter, coord), c_ast.ExprList([], coord), coord))
            # [basic.start.dynamic]/6: an exception from an initializer terminates the program.
            parser.terminating_calls.add(statements[0])
        statements.append(c_ast.Return(c_ast.UnaryOp("&", c_ast.ID(symbol.c_name, coord), coord), coord))
        result.append(c_ast.FuncDef(function, None, c_ast.Compound(statements, coord), coord))
    return result


def once(guard, statements, coord):
    """Run `statements` unless this thread has run them."""
    done = c_ast.Assignment("=", c_ast.ID(guard, coord), c_ast.Constant("int", "1", coord), coord)
    return c_ast.If(c_ast.UnaryOp("!", c_ast.ID(guard, coord), coord),
                    c_ast.Compound([*statements, done], coord), None, coord)
