"""Initialization by code before main, N4659 [basic.start.static], [basic.start.dynamic].

An object with static storage duration whose initializer is proven not to be a
constant expression is zero-initialized, and then one function of the unit
stores its value. That function is a constructor function of the object file, so
it runs before main, or while a shared library is loaded. The stores follow the
order of the definitions ([basic.start.dynamic]/2.3) and, in an aggregate, the
order of its elements ([dcl.init.list]/4), so each one can read what precedes
it.

An initializer whose constant value has no model here keeps its diagnostic:
such an object could need its value before any code runs.

An object of a class with a constructor or a destructor is initialized as the
same declaration in a block is. After its construction the function registers
the destruction with `atexit`, so the destructors run in the reverse order
([basic.start.term]/1).

Explicit gaps: a constexpr constructor, whose call could be a constant
initializer, arrays of classes with constructors or destructors, character
arrays that a string literal initializes among such elements, and objects of
variable templates. The static data members of class templates have no order
with other objects; their code runs first, once in the program, with the guard
variable that inline variables have.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constants import NOT_CONSTANT
from pcc.frontends.cpp.constinit import require_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.lowered_unit import required_fact
from pcc.frontends.cpp.types import PointerType, array_type, unqualified, vector_type


class NotStatic(CppDiagnostic):
    """One scalar that has no static initializer.

    `value` is its converted expression. `proven` tells whether [expr.const]
    excludes it, or only no constant model covers it.
    """

    def __init__(self, code, message, coord, value, proven):
        super().__init__(code, message, coord)
        self.value, self.proven = value, proven


def not_static(parser, expression, value, code, message, coord):
    return NotStatic(code, message, coord, value, required_fact(parser, expression).status == NOT_CONSTANT)


class Elements:
    """The conversion of an aggregate's scalars, which notes those that need code."""

    def __init__(self, element):
        self.element, self.dynamic, self.unproven = element, False, None

    def convert(self, expression, target, coord):
        try:
            return self.element(expression, target, coord)
        except NotStatic as error:
            if error.proven:
                self.dynamic = True
            elif self.unproven is None:
                self.unproven = error
            return error.value

    def finish(self):
        """Whether the object needs code. One such element makes it so ([basic.start.static]/2)."""
        if self.unproven is not None and not self.dynamic:
            raise self.unproven
        return self.dynamic


def _store(parser, target, dtype, value, coord, statements):
    """Initialize `target` from a lowered initializer, one scalar at a time."""
    if array_type(dtype) or vector_type(dtype) and isinstance(value, c_ast.InitList):
        if not isinstance(value, c_ast.InitList):
            raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                                "a string literal in a dynamically initialized aggregate is not implemented", coord)
        for index, element in enumerate(value.exprs):
            _store(parser, c_ast.ArrayRef(target, c_ast.Constant("int", str(index), coord), coord),
                   unqualified(dtype).element, element, coord, statements)
        return
    if is_class_type(dtype) and isinstance(value, c_ast.InitList):
        from pcc.frontends.cpp.base_layout import base_fields_of
        definition = unqualified(dtype).definition
        types = {**base_fields_of(definition), **{member.c_name: member.dtype for member in definition.members}}
        for name, element in zip(types, value.exprs):
            if isinstance(element, c_ast.NamedInitializer):
                name, element = element.name[0].name, element.expr
            _store(parser, c_ast.StructRef(target, ".", c_ast.ID(name, coord), coord), types[name],
                   element, coord, statements)
        return
    # A const object is written once, here.
    plain = unqualified(dtype)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, PointerType(plain), coord), coord)
    address = c_ast.Cast(typename, c_ast.UnaryOp("&", target, coord), coord)
    statements.append(c_ast.Assignment("=", c_ast.UnaryOp("*", address, coord), value, coord))


def _check_context(parser, coord):
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                            "dynamic initialization in a template is not implemented", coord)


def initialize(parser, name, dtype, value, coord):
    """Store the lowered initializer `value` in the object `name` before main."""
    _check_context(parser, coord)
    _store(parser, c_ast.ID(name, coord), dtype, value, coord, parser.dynamic_initializers)


def define_object(parser, symbol, dtype, *, strict=False):
    """Construct the namespace object or array `symbol` from the initializer ahead.

    Returns its C initializer where the construction is a constant expression.
    Otherwise code constructs the object before main, and the result is None.
    """
    from pcc.frontends.cpp.arrays import element_type
    from pcc.frontends.cpp.class_arrays import construct
    from pcc.frontends.cpp.constant_objects import constructed
    from pcc.frontends.cpp.class_temporaries import FullExpression
    from pcc.frontends.cpp.sema import Scope
    from pcc.frontends.cpp.virtual_functions import require_concrete
    coord = symbol.coord
    _check_context(parser, coord)
    require_concrete(element_type(dtype), coord)
    enclosing = parser.scope, parser.full_expression, parser.temporary_storage
    parser.scope, parser.full_expression, parser.temporary_storage = Scope(parser.scope), FullExpression(), []
    parser.lifetimes.enter()
    enclosing_frame, parser.static_frame = parser.static_frame, parser.lifetimes.frames[-1]
    try:
        items = construct(parser, symbol)
        parser.lifetimes.take_marks()
        cleanup = parser.lifetimes.current_cleanup(coord)
        storage = parser.temporary_storage
    finally:
        parser.lifetimes.leave()
        parser.static_frame = enclosing_frame
        parser.scope, parser.full_expression, parser.temporary_storage = enclosing
    symbol.initialization_complete = True
    statements, dtype = [], symbol.dtype
    items = items if isinstance(items, list) else [items]
    initializer, proven = constructed(parser, symbol, dtype, [*storage, *items])
    for item in items if initializer is None else []:
        if not isinstance(item, c_ast.Decl) or item.name != symbol.c_name:
            statements.append(item)
        elif item.init is not None:
            _store(parser, c_ast.ID(symbol.c_name, coord), dtype, item.init, coord, statements)
    if not proven and strict and statements:
        raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                            "whether the initializer of this object is a constant expression is not known", coord)
    if not proven:
        _reject_constant_construction(unqualified(element_type(dtype)).definition, statements, coord)
    require_constant(symbol, bool(statements), coord)
    if cleanup:
        statements.append(_destroy_at_exit(parser, [entry.stmt for entry in cleanup], coord,
                                           thread=getattr(symbol, "thread_local", False)))
    if statements:
        parser.dynamic_initializers.append(c_ast.Compound([*(storage if initializer is None else []), *statements],
                                                          coord))
    return initializer


def _reject_constant_construction(definition, statements, coord):
    """[basic.start.static]/2: a constant initializer takes effect before any code runs."""
    constant = {constructor.c_name for constructor in definition.constructors.overloads
                if getattr(constructor, "constexpr", False)}
    pending = list(statements) if constant else []
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID) and node.name.name in constant:
            raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                                "a namespace object with a constexpr constructor is not implemented", coord)
        pending.extend([child for _name, child in node.children()])


def _destroy_at_exit(parser, statements, coord, thread=False):
    """The call that registers a function with these statements."""
    if thread:
        from pcc.frontends.cpp.thread_objects import destroy_at_exit
        return destroy_at_exit(parser, statements, coord)
    declaration = parser._decl(parser._fresh_projection_name("__pcc_cpp_destroy_object_"), "void", coord)
    declaration.type = c_ast.FuncDecl(c_ast.ParamList([], coord), declaration.type, coord)
    declaration.storage = ["static"]
    parser.destroying_functions.append(
        c_ast.FuncDef(declaration, None, c_ast.Compound(statements, coord), coord))
    parser.function_projection_names.add("atexit")
    return c_ast.FuncCall(c_ast.ID("atexit", coord), c_ast.ExprList([c_ast.ID(declaration.name, coord)], coord), coord)


def functions(parser):
    """The constructor function of this unit and the functions that it registers."""
    from pcc.frontends.c.parse import make_c_parser
    registered = parser.destroying_functions
    prototype = make_c_parser().parse("int atexit(void (*)(void));").ext if registered else []
    from pcc.frontends.cpp.thread_objects import functions as thread_functions
    return [*prototype, *registered, *thread_functions(parser),
            *([_constructor_function(parser)] if parser.dynamic_initializers else [])]


def _constructor_function(parser):
    statements = parser.dynamic_initializers
    coord = statements[0].coord
    declaration = parser._decl(parser._fresh_projection_name("__pcc_cpp_initialize_objects_"), "void", coord)
    declaration.type = c_ast.FuncDecl(c_ast.ParamList([], coord), declaration.type, coord)
    declaration.storage = ["static"]
    declaration.attributes = (c_ast.GnuAttribute("constructor", [], coord),)
    return c_ast.FuncDef(declaration, None, c_ast.Compound(statements, coord), coord)
