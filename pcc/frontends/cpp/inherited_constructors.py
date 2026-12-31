"""Constructors that a using-declaration takes from a direct base.

N4659 [namespace.udecl]/3,15, [class.inhctor.init], [over.match.funcs]/8. Each
constructor of the base becomes a candidate for the construction of the derived
class. It has the parameters, default arguments, access and `explicit` of the
original. Its body passes its own parameters on without copies: the base gets
the addresses and values that the caller supplied. The members are initialized
as the defaulted default constructor does it.

A copy or move constructor of the base is not inherited, and neither is one
whose parameter types a constructor of the derived class has. The other bases
are initialized as the defaulted default constructor does it, too.

A constructor template of the base gives a template of the derived class. The
two share the signature and the rules that deduce and substitute it. Each
specialization of the new one stands for the same specialization of the other.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import SubstitutionFailure
from pcc.frontends.cpp.sema import Scope, Symbol, function_specialization
from pcc.frontends.cpp.templates import signature_key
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


# What overload resolution reads of a template and does not depend on its class.
_TEMPLATE_RULES = ("template_parameters", "alias_template_ids", "bind_signature_type", "bind_default", "retained_body", "parameter_symbols",
                   "pack_position", "pack_elements", "pack_parameters", "pack_placeholder", "pack_gap")


class InheritedPack:
    """The PackTemplate of an inherited constructor template with a pack. The base makes the variants."""

    def __init__(self, parser, symbol, original):
        self.parser, self.symbol, self.original = parser, symbol, original
        self.packs = original.packs
        self.variants = {}

    def variant(self, arguments, explicit):
        original = self.original.variant(arguments, explicit)
        if original is None:
            return None
        counts = original.pack_variant[1]
        if counts not in self.variants:
            symbol = _template(self.parser, self.symbol.class_owner.definition, original)
            symbol.pack_variant = (self, counts)
            self.variants[counts] = symbol
        return self.variants[counts]


def _excluded(parameters, defaults, owner, base):
    """[over.match.funcs]/8: a constructor for one argument, which is an object of the derived class or of a base.

    That base is the one that declares the constructor, or a class between the two.
    """
    from pcc.frontends.cpp.inheritance import base_chain
    first = parameters[0] if parameters else None
    if not isinstance(first, ReferenceType) or any(default is None for default in defaults[1:]):
        return False
    referent = unqualified(first.referent)
    chain = [owner, *base_chain(owner)]
    return any(item is referent for item in chain[:1 + next(at for at, item in enumerate(chain) if item is base)])


def _candidate(definition, original, coord):
    owner = definition.dtype
    symbol = Symbol(owner.name, "function", coord, dtype="void", parameters=original.parameters,
                    arity=len(original.parameters))
    symbol.class_owner, symbol.access, symbol.owner = owner, original.access, definition.scope
    symbol.constructor, symbol.constructor_inherited = True, original
    symbol.constructor_explicit = original.constructor_explicit
    symbol.constructor_user_provided = symbol.constructor_defaulted_on_first_declaration = False
    symbol.constructor_defaulted, symbol.constructor_trivial = True, False
    symbol.constructor_deleted = False
    symbol.method_static = symbol.method_const = False
    symbol.internal_linkage = owner.internal_linkage
    symbol.default_arguments = getattr(original, "default_arguments", ())
    return symbol


def _template(parser, definition, original):
    """The template of the derived class for a constructor template of the base."""
    symbol = _candidate(definition, original, original.coord)
    for name in _TEMPLATE_RULES:
        setattr(symbol, name, getattr(original, name))
    symbol.deleted = getattr(original, "deleted", False)
    symbol.inherited_specializations = {}
    symbol.specialize_inherited = lambda arguments: _specialize(parser, symbol, arguments)
    return symbol


def _specialize(parser, origin, arguments):
    """The declaration of an inherited constructor template for these template arguments."""
    from pcc.frontends.cpp.default_constructors import plan
    from pcc.frontends.cpp.member_template_instances import mangle_member_instance
    symbol = origin.inherited_specializations.get(arguments)
    if symbol is not None:
        return symbol
    original = function_specialization(origin.constructor_inherited, arguments)
    definition = origin.class_owner.definition
    defaults = origin.default_arguments or (None,) * len(original.parameters)
    if _excluded(original.parameters, defaults, definition.dtype, original.class_owner):
        raise SubstitutionFailure("cpp.invalid-constructor", "a constructor for an object of the base is not inherited",
                                  origin.coord)
    symbol = _candidate(definition, original, origin.coord)
    symbol.template_origin, symbol.template_arguments = origin, arguments
    symbol.deleted = origin.deleted
    symbol.internal_linkage = symbol.internal_linkage or original.internal_linkage
    symbol.static_definition = symbol.internal_linkage
    symbol.c_name = mangle_member_instance(origin, arguments)
    origin.inherited_specializations[arguments] = symbol
    if not symbol.deleted:
        _define(parser, definition, symbol)
        if definition.complete:
            plan(parser, definition, symbol)
    return symbol


def _define(parser, definition, symbol):
    from pcc.frontends.cpp.constructors import _declaration
    from pcc.frontends.cpp.default_constructors import defer_definition
    parser.function_projection_names.add(symbol.c_name)
    parameters = [(None, dtype) for dtype in symbol.parameters]
    declaration, this = _declaration(parser, symbol, parameters, [None] * len(parameters), True)
    defer_definition(definition, symbol, Scope(definition.scope), declaration, this)
    return declaration


def declare(parser, definition):
    from pcc.frontends.cpp.constructors import _complete_name
    if definition.inherits_constructors is None:
        return []
    specifier, coord = definition.inherits_constructors
    owner, base = definition.dtype, unqualified(specifier.dtype)
    declarations = []
    declared = [signature_key(constructor) for constructor in definition.constructors.overloads]
    for original in base.definition.constructors.overloads:
        if signature_key(original) in declared:
            continue
        if original.template_parameters:
            symbol = _template(parser, definition, original)
            if original.pack_template is not None:
                symbol.pack_template = InheritedPack(parser, symbol, original.pack_template)
            definition.constructors.overloads.append(symbol)
            continue
        defaults = getattr(original, "default_arguments", ()) or (None,) * len(original.parameters)
        if _excluded(original.parameters, defaults, owner, base):
            continue
        symbol = _candidate(definition, original, coord)
        symbol.c_name = _complete_name(owner, symbol.parameters)
        definition.constructors.overloads.append(symbol)
        declarations.append(_define(parser, definition, symbol))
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
