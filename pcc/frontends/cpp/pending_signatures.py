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
when that class is complete. The definition of a member outside its class
template, for one specialization, is also read then.

A specialization such as `optional<S>` in the signature of a function that S
itself declares can have a member of S. It is so completed after S, where the
bodies are bound, or by a call.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ArrayType, function_type, unqualified


class AwaitedClass(CppDiagnostic):
    """A definition uses a class that is not complete, and can be read again when it is."""

    def __init__(self, awaited, coord):
        super().__init__("cpp.incomplete-class", "incomplete class '" + awaited.name + "'", coord)
        self.awaited = awaited


def _incomplete(symbol):
    """The first class in the signature of a function that is not complete, or None."""
    from pcc.frontends.cpp.classes import is_class_type
    for dtype in (symbol.dtype, *symbol.parameters):
        dtype = unqualified(dtype)
        if is_class_type(dtype) and not dtype.complete:
            return dtype
    return None


def await_class(parser, dtype, coord):
    """Postpone the definition ahead, of a member outside its class template, until this class is complete."""
    from pcc.frontends.cpp.classes import being_completed, is_class_type
    dtype = unqualified(dtype)
    if (parser.kept_definition is not None and is_class_type(dtype) and not dtype.complete
            and (being_completed(dtype) or getattr(dtype, "complete_layout", None) is None)):
        raise AwaitedClass(dtype, coord)


def awaited_argument(dtype, *, declared=False):
    """A class whose definition is being read and that an object of this incomplete specialization can hold, or None.

    A function that is only `declared` can also await the definition of any other class.
    """
    from pcc.frontends.cpp.classes import is_class_type
    dtype, seen = unqualified(dtype), []
    pending = list(dtype.template_arguments) if is_class_type(dtype) and _instantiable(dtype) else []
    while pending:
        argument = unqualified(pending.pop())
        if isinstance(argument, ArrayType):
            pending.append(argument.element)
        elif function_type(argument):
            pending.extend((argument.result, *argument.parameters))
        if not is_class_type(argument) or argument.complete or any([other is argument for other in seen]):
            continue
        seen.append(argument)
        if _instantiable(argument):
            pending.extend(argument.template_arguments)
        elif declared or _being_read(argument):
            return argument
    return None


def _being_read(dtype):
    """Whether the definition of the class, or of a class around it that can still define it, is being read."""
    from pcc.frontends.cpp.classes import being_completed
    while dtype is not None:
        if being_completed(dtype):
            return True
        dtype = getattr(dtype.declaration_scope, "class_type", None)
    return False


def require_template_operand(dtype, coord):
    """[dcl.fct.def.general]/2 for the definition of a member template: the class of its result or of a parameter.

    A class that depends on a template parameter, a specialization that a use can
    complete and a class whose definition is being read can still be complete later.
    """
    from pcc.frontends.cpp.classes import is_class_type
    dtype = unqualified(dtype)
    if (is_class_type(dtype) and not dtype.complete and getattr(dtype, "template_arguments", None) is None
            and getattr(dtype, "complete_layout", None) is None and not _being_read(dtype)):
        raise CppDiagnostic("cpp.incomplete-class", "incomplete class '" + dtype.name + "'", coord)


def _instantiable(dtype):
    """Whether this is a specialization that a use can complete."""
    from pcc.frontends.cpp.classes import being_completed
    return (not dtype.complete and getattr(dtype, "complete_layout", None) is not None and not being_completed(dtype)
            and getattr(dtype, "template_arguments", None) is not None)


def later_member(parser, dtype, member_definition):
    """Whether the member function that is defined ahead can await this incomplete class."""
    from pcc.frontends.cpp.classes import being_completed
    return (member_definition is not None and parser._peek().value == "{"
            and (dtype.declaration_scope is member_definition.scope or being_completed(dtype)
                 or awaited_argument(dtype) is not None))


class DeferredDefinition:
    """The rest of an in-class function definition that awaits a member class."""

    def __init__(self, parser, definition, symbol, scope, parameter_symbols, parameters):
        from pcc.frontends.cpp.inline_constructors import collect_body, collect_definition
        from pcc.frontends.cpp.inline_methods import own_definition
        own_definition(symbol)
        self.definition, self.symbol, self.scope = definition, symbol, scope
        self.parameter_symbols, self.parameters = parameter_symbols, parameters
        self.constructor = getattr(symbol, "constructor", False)
        self.body = collect_definition(parser) if self.constructor else collect_body(parser)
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
        if self.constructor:
            return self._constructor(parser)
        names = ["__pcc_cpp_unnamed_" + str(index) if parameter is None else parameter.c_name
                 for index, parameter in enumerate(self.parameter_symbols)]
        this = None if getattr(symbol, "method_static", False) else Symbol(
            "this", "value", coord, c_name=parser._local_projection_name("this"), dtype=object_pointer_type(symbol))
        declaration = _declaration(parser, symbol, names, self.parameter_symbols, this)
        method = DeferredMethod(symbol, symbol.dtype, self.scope, self.parameter_symbols, declaration, this, self.body, coord)
        self.definition.inline_methods.append(method)
        self._add(parser, method)
        if self.late:
            if getattr(symbol, "method_virtual", False):
                from pcc.frontends.cpp.class_template_members import request_body
                request_body(parser, symbol, coord, table_use=True)
        return declaration

    def _add(self, parser, pending):
        self.symbol.awaiting_definition = None
        if self.late:
            self.definition.dtype.instantiation.add(parser, self.definition, pending)

    def _constructor(self, parser):
        from pcc.frontends.cpp.constructors import _declaration as declare_constructor, _require_value_parameter
        from pcc.frontends.cpp.classes import is_class_type
        from pcc.frontends.cpp.inline_constructors import DeferredConstructor
        symbol = self.symbol
        for dtype in filter(is_class_type, self.parameters):
            _require_value_parameter(parser, symbol.class_owner, dtype, symbol.coord, used=True)
        declaration, this = declare_constructor(
            parser, symbol, list(zip(self.parameter_symbols, self.parameters)), self.parameter_symbols, True)
        pending = DeferredConstructor(symbol, self.scope, declaration, this, self.body, symbol.coord)
        self.definition.inline_constructors.append(pending)
        self._add(parser, pending)
        return declaration


def require_definitions(definition):
    """The class is complete, and so must be the classes that its functions use."""
    from pcc.frontends.cpp.classes import being_completed
    for symbol in definition.awaiting_definitions:
        if symbol.awaiting_definition is not None:
            awaited = _incomplete(symbol)
            instantiated = getattr(definition.dtype, "instantiation", None) is not None
            while not instantiated and awaited is not None and _instantiable(awaited) and awaited_argument(awaited) is None:
                awaited.complete_layout(symbol.coord)
                awaited = _incomplete(symbol)
            if awaited is None and symbol.awaiting_definition is None:
                continue
            if instantiated and (awaited is None or being_completed(awaited) or _instantiable(awaited)):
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


def when_complete(symbol, action):
    """Run `action` when the classes of the signature are complete, which can be now. Returns whether it ran."""
    awaited = _incomplete(symbol)
    if awaited is None:
        action()
    else:
        awaited.awaiting_prototypes.append((symbol, action))
    return awaited is None


def declarations(parser, dtype):
    """The C declarations of the functions that awaited this class, which is complete now."""
    functions, dtype.awaiting_functions = dtype.awaiting_functions, []
    found = []
    for symbol in functions:
        if _incomplete(symbol) is not None:
            defer(symbol)
            continue
        found.append(_declaration(parser, symbol) if symbol.awaiting_definition is None
                     else symbol.awaiting_definition.declaration(parser))
        if getattr(symbol, "method_virtual", False):
            symbol.virtual_prototype = found[-1]
    prototypes, dtype.awaiting_prototypes = dtype.awaiting_prototypes, []
    for symbol, action in prototypes:
        when_complete(symbol, action)
    friends, dtype.awaiting_friends = dtype.awaiting_friends, []
    if friends:
        from pcc.frontends.cpp.friend_functions import declare_one
        for definition, item in friends:
            declare_one(parser, definition, item, found)
    outside, dtype.awaiting_outside = dtype.awaiting_outside, []
    if outside:
        from pcc.frontends.cpp.outside_members import define
        for instantiation, definition in outside:
            define(parser, instantiation, definition)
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
    if getattr(symbol, "constructor", False):
        from pcc.frontends.cpp.constructors import _declaration as declare_constructor, _require_value_parameter
        for dtype in filter(is_class_type, symbol.parameters):
            _require_value_parameter(parser, owner, dtype, coord, used=True)
        return declare_constructor(parser, symbol, [(None, dtype) for dtype in symbol.parameters],
                                   [None] * len(symbol.parameters), False)[0]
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
