"""Functions declared with a class that is not complete yet.

N4659 [dcl.fct]/9, [expr.call]/4,7: the class of a parameter or of the result can
be incomplete in a declaration that is not a definition. It must be complete
where the function is defined or called. The C declaration depends on the layout
of the class, so it follows the definition of the class. A unit that never
defines the class has none, and nothing there can call the function.

[class.mem]/6: a function that a class defines can use a member class that the
same class defines later. Its body is bound when the whole class is complete.

[temp.inst]/2,3: completing a specialization declares its functions and does not
define them. A base class can so define members and friends with values of the
class that derives from it, whose definition is being read. They are declared
when that class is complete.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified


class AwaitedClass(CppDiagnostic):
    """A friend definition uses a class whose definition is being read."""

    def __init__(self, awaited, coord):
        super().__init__("cpp.incomplete-class", "incomplete class '" + awaited.name + "'", coord)
        self.awaited = awaited


def _incomplete(symbol):
    from pcc.frontends.cpp.classes import is_class_type
    for dtype in (symbol.dtype, *symbol.parameters):
        dtype = unqualified(dtype)
        if is_class_type(dtype) and not dtype.complete:
            return dtype
    return None


def later_member(parser, dtype, member_definition):
    """Whether the member function that is defined ahead can await this incomplete class."""
    from pcc.frontends.cpp.classes import being_completed
    return (member_definition is not None and parser._peek().value == "{"
            and (dtype.declaration_scope is member_definition.scope or being_completed(dtype)))


class DeferredDefinition:
    """The rest of an in-class function definition that awaits a member class."""

    def __init__(self, parser, definition, symbol, scope, parameter_symbols, parameters):
        from pcc.frontends.cpp.inline_constructors import collect_body
        from pcc.frontends.cpp.inline_methods import own_definition
        own_definition(symbol)
        self.definition, self.symbol, self.scope = definition, symbol, scope
        self.parameter_symbols, self.parameters = parameter_symbols, parameters
        self.body = collect_body(parser)
        self.late = False  # Whether the class that defines the function is complete already.
        symbol.awaiting_definition = self
        definition.awaiting_definitions.append(symbol)
        defer(symbol)

    def declaration(self, parser):
        """The C declaration, after which the class binds the body with those of its other functions."""
        from pcc.frontends.cpp.inline_methods import DeferredMethod
        from pcc.frontends.cpp.sema import Symbol
        from pcc.frontends.cpp.members import object_pointer_type
        symbol, coord = self.symbol, self.symbol.coord
        names = ["__pcc_cpp_unnamed_" + str(index) if parameter is None else parameter.c_name
                 for index, parameter in enumerate(self.parameter_symbols)]
        this = None if getattr(symbol, "method_static", False) else Symbol(
            "this", "value", coord, c_name=parser._local_projection_name("this"), dtype=object_pointer_type(symbol))
        declaration = _declaration(parser, symbol, names, self.parameter_symbols, this)
        method = DeferredMethod(symbol, symbol.dtype, self.scope, self.parameter_symbols, declaration, this, self.body, coord)
        self.definition.inline_methods.append(method)
        if self.late:
            self.definition.dtype.instantiation.add(parser, self.definition, method)
        symbol.awaiting_definition = None
        return declaration


def require_definitions(definition):
    """The class is complete, and so must be the classes that its functions use."""
    from pcc.frontends.cpp.classes import being_completed
    for symbol in definition.awaiting_definitions:
        if symbol.awaiting_definition is not None:
            awaited = _incomplete(symbol)
            instantiated = getattr(definition.dtype, "instantiation", None) is not None
            if instantiated and (awaited is None or being_completed(awaited)):
                symbol.awaiting_definition.late = True  # The class that is read now, or the one around this one.
                continue
            if awaited is None:
                raise CppDiagnostic("cpp.unsupported.class-value-abi",
                                    "class by-value function ABI/lifetime is not implemented", symbol.coord)
            if getattr(awaited, "layout_state", None) == "failed":
                continue  # [temp.inst]/2: a use of the function in a specialization reports it.
            raise CppDiagnostic("cpp.incomplete-class", "'" + awaited.name + "' in the signature of a function that "
                                "its class defines is incomplete", symbol.coord)
    definition.awaiting_definitions = []


def defer(symbol):
    """Declare the function to C when the classes of its signature are complete."""
    awaited = _incomplete(symbol).awaiting_functions
    if not any(function is symbol for function in awaited):
        awaited.append(symbol)


def declarations(parser, dtype):
    """The C declarations of the functions that awaited this class, which is complete now."""
    functions, dtype.awaiting_functions = dtype.awaiting_functions, []
    found = []
    for symbol in functions:
        if _incomplete(symbol) is not None:
            defer(symbol)
        elif symbol.awaiting_definition is not None:
            found.append(symbol.awaiting_definition.declaration(parser))
        else:
            found.append(_declaration(parser, symbol))
    friends, dtype.awaiting_friends = dtype.awaiting_friends, []
    if friends:
        from pcc.frontends.cpp.friend_functions import declare_one
        for definition, item in friends:
            declare_one(parser, definition, item, found)
    return found


def _declaration(parser, symbol, names=None, parameter_symbols=None, this=None):
    """With `names`, the declaration of a definition with these parameters and this object pointer."""
    from pcc.frontends.cpp.class_result_abi import classify_result
    from pcc.frontends.cpp.class_result_declarations import DeferredClassResultDeclaration
    from pcc.frontends.cpp.class_values import available
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.empty_values import split_parameters
    from pcc.frontends.cpp.members import object_pointer_type
    coord, owner = symbol.coord, getattr(symbol, "class_owner", None)
    indirect = is_class_type(symbol.dtype) and classify_result(parser, symbol.dtype, coord) == "indirect"
    for index, dtype in enumerate((symbol.dtype, *symbol.parameters)):
        if is_class_type(dtype) and not (indirect and not index) and not available(
                parser, dtype) and not parser._class_value_parameter(
                    unqualified(dtype), symbol, index, owner, symbol.variadic, False, ()):
            raise CppDiagnostic("cpp.unsupported.class-value-abi",
                                "class by-value function ABI/lifetime is not implemented", coord)
    parameters = [parser._decl(name, dtype, coord) for name, dtype in zip(
        names or [None] * len(symbol.parameters), symbol.parameters)]
    parameters, objects = split_parameters(parser, parameters, parameter_symbols or [None] * len(parameters),
                                           symbol.parameters)
    if names is not None:
        symbol.parameter_objects = objects
    if symbol.variadic:
        parameters.append(c_ast.EllipsisParam(coord))
    if owner is not None and not getattr(symbol, "method_static", False):
        name = parser._local_projection_name("this") if this is None else this.c_name
        parameters.insert(0, parser._decl(name, object_pointer_type(symbol), coord))
    declaration = DeferredClassResultDeclaration(symbol, parameters, coord)
    return declaration.materialize(parser) if indirect else declaration.ordinary(parser)
