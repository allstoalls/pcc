"""Constructors that a using-declaration takes from a direct base.

N4659 [namespace.udecl]/3,15, [class.inhctor.init], [over.match.funcs]/8. Each
constructor of the base becomes a candidate for the construction of the derived
class. It has the parameters, default arguments, access and `explicit` of the
original. Its body passes its own parameters on without copies: the base gets
the addresses and values that the caller supplied. The members are initialized
as the defaulted default constructor does it.

A copy or move constructor of the base is not inherited, and neither is one
whose parameter types a constructor of the derived class has. Constructor
templates and constant evaluation of an inherited constructor are gaps.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import ReferenceType, unqualified


class Passed:
    """The mem-initializer of that base: the constructor and the C arguments."""

    def __init__(self, constructor, arguments):
        self.constructor, self.arguments = constructor, arguments
        self.expressions = ()

    def call(self, parser, address, coord, tables):
        from pcc.frontends.cpp.class_template_members import request_body
        from pcc.frontends.cpp.default_constructors import request_definition
        request_body(parser, self.constructor, coord)
        node = c_ast.FuncCall(c_ast.ID(self.constructor.c_name, coord),
                              c_ast.ExprList([address, *tables, *self.arguments], coord), coord)
        request_definition(parser, self.constructor)
        return node


def _inherited(constructor, base):
    """Whether the constructor is a candidate for the derived class ([over.match.funcs]/8)."""
    first = constructor.parameters[0] if constructor.parameters else None
    return not isinstance(first, ReferenceType) or unqualified(first.referent) is not base


def declare(parser, definition):
    from pcc.frontends.cpp.constructors import _complete_name, _declaration
    from pcc.frontends.cpp.default_constructors import defer_definition
    if definition.inherits_constructors is None:
        return []
    specifier, coord = definition.inherits_constructors
    owner, base = definition.dtype, unqualified(specifier.dtype)
    declarations = []
    declared = [constructor.parameters for constructor in definition.constructors.overloads]
    for original in base.definition.constructors.overloads:
        if original.template_parameters:
            raise CppDiagnostic("cpp.unsupported.base-classes",
                                "inheriting a constructor template is not implemented", coord)
        if not _inherited(original, base) or original.parameters in declared:
            continue
        symbol = Symbol(owner.name, "function", coord, dtype="void", parameters=original.parameters)
        symbol.class_owner, symbol.access, symbol.owner = owner, original.access, definition.scope
        symbol.constructor, symbol.constructor_inherited = True, original
        symbol.constructor_explicit = original.constructor_explicit
        symbol.constructor_user_provided = symbol.constructor_defaulted_on_first_declaration = False
        symbol.constructor_defaulted, symbol.constructor_trivial = True, False
        symbol.method_static = symbol.method_const = False
        symbol.internal_linkage = owner.internal_linkage
        symbol.default_arguments = getattr(original, "default_arguments", ())
        symbol.c_name = _complete_name(owner, symbol.parameters)
        definition.constructors.overloads.append(symbol)
        parser.function_projection_names.add(symbol.c_name)
        parameters = [(None, dtype) for dtype in symbol.parameters]
        declaration, this = _declaration(parser, symbol, parameters, [None] * len(parameters), True)
        defer_definition(definition, symbol, Scope(definition.scope), declaration, this)
        declarations.append(declaration)
    return declarations


def initializers(pending):
    """What the body of a defaulted constructor initializes explicitly."""
    original = getattr(pending.symbol, "constructor_inherited", None)
    if original is None:
        return {}
    from pcc.frontends.cpp.virtual_tables import hidden_parameters
    owner = pending.symbol.class_owner
    parameters = pending.declaration.type.args.params[1 + len(hidden_parameters(owner, pending.coord)):]
    specifier, _coord = owner.definition.inherits_constructors
    return {unqualified(specifier.dtype) if specifier.virtual else specifier: Passed(
        original, [c_ast.ID(parameter.name, pending.coord) for parameter in parameters])}
