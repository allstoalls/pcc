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

Explicit gaps: objects with a destructor or a nontrivial constructor, which
also need code at exit, character arrays that a string literal initializes
among such elements, thread storage, and objects of inline variables and of
variable templates, which have no such order.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constants import NOT_CONSTANT
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, array_type, unqualified


class NotStatic(CppDiagnostic):
    """One scalar that has no static initializer.

    `value` is its converted expression. `proven` tells whether [expr.const]
    excludes it, or only no constant model covers it.
    """

    def __init__(self, code, message, coord, value, proven):
        super().__init__(code, message, coord)
        self.value, self.proven = value, proven


def not_static(parser, expression, value, code, message, coord):
    return NotStatic(code, message, coord, value, parser._constant_fact(expression).status == NOT_CONSTANT)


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
    if array_type(dtype):
        if not isinstance(value, c_ast.InitList):
            raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                                "a string literal in a dynamically initialized aggregate is not implemented", coord)
        for index, element in enumerate(value.exprs):
            _store(parser, c_ast.ArrayRef(target, c_ast.Constant("int", str(index), coord), coord), dtype.element,
                   element, coord, statements)
        return
    if is_class_type(dtype) and isinstance(value, c_ast.InitList):
        definition = unqualified(dtype).definition
        if definition.base is not None:
            raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                                "dynamic initialization of a base class is not implemented", coord)
        for member, element in zip(definition.members, value.exprs):
            _store(parser, c_ast.StructRef(target, ".", c_ast.ID(member.c_name, coord), coord), member.dtype,
                   element, coord, statements)
        return
    # A const object is written once, here.
    plain = unqualified(dtype)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, PointerType(plain), coord), coord)
    address = c_ast.Cast(typename, c_ast.UnaryOp("&", target, coord), coord)
    statements.append(c_ast.Assignment("=", c_ast.UnaryOp("*", address, coord), value, coord))


def initialize(parser, name, dtype, value, coord):
    """Store the lowered initializer `value` in the object `name` before main."""
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                            "dynamic initialization in a template is not implemented", coord)
    _store(parser, c_ast.ID(name, coord), dtype, value, coord, parser.dynamic_initializers)


def function(parser):
    """The constructor function of this unit."""
    statements = parser.dynamic_initializers
    coord = statements[0].coord
    declaration = parser._decl(parser._fresh_projection_name("__pcc_cpp_initialize_objects_"), "void", coord)
    declaration.type = c_ast.FuncDecl(c_ast.ParamList([], coord), declaration.type, coord)
    declaration.storage = ["static"]
    declaration.attributes = (c_ast.GnuAttribute("constructor", [], coord),)
    return c_ast.FuncDef(declaration, None, c_ast.Compound(statements, coord), coord)
