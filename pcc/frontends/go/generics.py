"""Go declaration checking and value-function instances, not type erasure.

Only scheduling/identity reuse the language-neutral InstanceRegistry. Go's
constraints, inference, scopes, source bodies and concrete representations stay
here. Abstract bodies are checked even when no concrete call requests code.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
import json

from pcc.support.instantiation import InstanceRegistry
from pcc.frontends.go.diagnostics import GoDiagnostic, UnsupportedGo
from pcc.frontends.go.records import DefinedType, InterfaceType, StructType, is_named, same_underlying, underlying
from pcc.frontends.go.interface_methods import interface_type
from pcc.frontends.go.syntax import TypeSetSyntax
from pcc.frontends.go.types import (
    ArrayType, PointerType, Results, SliceType, TYPE_NAMES, is_float, is_integer, is_pointer, is_string,
)

MAX_FUNCTION_INSTANCES = 128


@dataclass(frozen=True)
class ConstraintIdentity:
    name: str


ANY = ConstraintIdentity('any')
COMPARABLE = ConstraintIdentity('comparable')
# Exact built-in types, not their underlying named-type families.
BYTE_SEQUENCE = ConstraintIdentity('string | []byte')
PREDECLARED_CONSTRAINTS = {'any': ANY, 'comparable': COMPARABLE}


@dataclass(frozen=True)
class TypeParameter:
    owner: object
    index: int
    name: str
    constraint: ConstraintIdentity

    def __str__(self):
        return self.name


def is_byte_sequence_parameter(dtype):
    return isinstance(dtype, TypeParameter) and dtype.constraint is BYTE_SEQUENCE


def require_constraint(parameter, argument, token):
    """Source identity membership shared by function and callable instances.

    The finite exact union has precisely two types. A named type with the
    same underlying representation is not a member; an alias to either is.
    A forwarded abstract type parameter is admissible only if its complete
    constraint proves membership independently of future instances.
    """
    if parameter.constraint is COMPARABLE:
        if not comparable(argument):
            raise GoDiagnostic(token, str(argument) + ' does not satisfy comparable')
    elif parameter.constraint is BYTE_SEQUENCE:
        if not (argument == 'string' or argument == SliceType('uint8')
                or is_byte_sequence_parameter(argument)):
            raise GoDiagnostic(token, str(argument) + ' does not satisfy string | []byte')
    elif parameter.constraint is not ANY:
        raise AssertionError('unowned type constraint reached generic selection')


def contains_parameter(dtype):
    from .callables import CallableType
    if isinstance(dtype, DefinedType) and dtype.template is not None:
        return any(contains_parameter(a) for a in dtype.type_arguments)
    if isinstance(dtype, CallableType):
        return any(contains_parameter(a) for a in dtype.parameters + (dtype.result,))
    if isinstance(dtype, TypeParameter):
        return True
    if isinstance(dtype, (ArrayType, PointerType, SliceType)):
        return contains_parameter(dtype.element)
    if isinstance(dtype, Results):
        return any(contains_parameter(item) for item in dtype.elements)
    if isinstance(dtype, StructType):
        return any(contains_parameter(field.type) for field in dtype.fields)
    if isinstance(dtype, InterfaceType):
        return any(contains_parameter(item) for method in dtype.methods
                   for item in method.signature.parameters + (method.signature.result,))
    return False


def substitute(dtype, bindings, token, *, signature=False):
    from .callables import CallableType
    if isinstance(dtype, DefinedType) and dtype.template is not None:
        return dtype.template.instantiate(tuple(substitute(a, bindings, token, signature=True)
                                                for a in dtype.type_arguments), token)
    if isinstance(dtype, CallableType):
        return CallableType(tuple(substitute(a, bindings, token, signature=True) for a in dtype.parameters),
                            substitute(dtype.result, bindings, token, signature=True), dtype.variadic)
    if isinstance(dtype, SliceType):
        return SliceType(substitute(dtype.element, bindings, token, signature=True))
    if signature and isinstance(dtype, PointerType):
        return PointerType(substitute(dtype.element, bindings, token, signature=True))
    if isinstance(dtype, TypeParameter):
        return bindings.get(dtype, dtype)
    if isinstance(dtype, Results):
        return Results(tuple(substitute(item, bindings, token, signature=signature) for item in dtype.elements))
    if isinstance(dtype, ArrayType):
        if signature:
            return ArrayType(dtype.count, substitute(dtype.element, bindings, token, signature=True))
        from pcc.frontends.go.sema import checked_array_type
        return checked_array_type(token, dtype.count, substitute(dtype.element, bindings, token))
    # Concrete nominal types retain declaration identity; dependent pointer
    # and record layouts still fail during source type resolution.
    return dtype


def infer_argument(formal, actual, token, parameters, explicit, bindings, *, exact=False):
    """Assignment equations are loose at the root, exact inside an array.

    In particular, [2]Named and [2]int cannot agree merely because Named's
    underlying type is int. A named outer array may still match [2]T.
    Untyped constants are collected separately by select, never recursively.
    """
    if isinstance(formal, TypeParameter) and formal in parameters:
        if formal in explicit:
            return  # Source assignability is checked after substitution.
        previous = bindings.get(formal)
        if previous is None:
            bindings[formal] = actual
        elif previous != actual:
            if not exact and same_underlying(previous, actual) and not (is_named(previous) and is_named(actual)):
                if is_named(actual):
                    bindings[formal] = actual
            else:
                raise GoDiagnostic(token, 'conflicting inferred type arguments')
        return
    from .callables import CallableType
    if isinstance(formal, DefinedType) and formal.template is not None and contains_parameter(formal):
        if not exact and isinstance(actual, CallableType):
            # Loose assignment: an unnamed original function may implement
            # the instantiated named signature. Named-vs-named remains exact.
            infer_argument(underlying(formal), actual, token, parameters, explicit, bindings, exact=True)
            return
        if not isinstance(actual, DefinedType) or formal.template is not actual.template:
            raise GoDiagnostic(token, 'cannot infer type arguments from a different named callable')
        for a, b in zip(formal.type_arguments, actual.type_arguments):
            infer_argument(a, b, token, parameters, explicit, bindings, exact=True)
        return
    if isinstance(formal, CallableType) and contains_parameter(formal):
        other = actual if exact else underlying(actual)
        if (not isinstance(other, CallableType) or other.variadic != formal.variadic
                or len(other.parameters) != len(formal.parameters)):
            raise GoDiagnostic(token, 'cannot infer type arguments from incompatible function')
        for a, b in zip(formal.parameters + (formal.result,), other.parameters + (other.result,)):
            infer_argument(a, b, token, parameters, explicit, bindings, exact=True)
        return
    if isinstance(formal, ArrayType) and contains_parameter(formal):
        actual_array = underlying(actual) if not exact else actual
        if not isinstance(actual_array, ArrayType) or formal.count != actual_array.count:
            raise GoDiagnostic(token, 'cannot infer type arguments from incompatible array argument')
        infer_argument(formal.element, actual_array.element, token, parameters, explicit,
                       bindings, exact=True)


def type_code(dtype, token=None, remaining=None):
    # A phantom parameter of a nominal callable can carry identity even when
    # its signature does not store that parameter. Never conflate it with the
    # underlying func(), or expand unlimited metadata to obtain an ABI name.
    remaining = [4096] if remaining is None else remaining
    remaining[0] -= 1
    if remaining[0] < 0:
        raise UnsupportedGo(token, 'go.unsupported.limit-type-expansion',
                            'generic symbol type encoding exceeds 4096 nodes')
    def code(t):
        return type_code(t, token, remaining)
    if isinstance(dtype, SliceType):
        return ['slice', code(dtype.element)]
    if isinstance(dtype, PointerType):
        return ['ptr', code(dtype.element)]
    if isinstance(dtype, Results):
        return ['results', [code(t) for t in dtype.elements]]
    if isinstance(dtype, InterfaceType):
        return ['interface', [[m.name, m.package, m.signature.variadic,
                [code(t) for t in m.signature.parameters], code(m.signature.result)]
                for m in dtype.methods]]
    from .callables import CallableType
    if isinstance(dtype, CallableType):
        return ['func...' if dtype.variadic else 'func', [code(a) for a in dtype.parameters], code(dtype.result)]
    if isinstance(dtype, DefinedType):
        if dtype.template is not None:
            return ['instance', dtype.package, dtype.name, [code(a) for a in dtype.type_arguments]]
        if dtype.local_site:
            return ['local', dtype.package, dtype.name, *dtype.local_site]
        return ['defined', dtype.package, dtype.name]
    if isinstance(dtype, ArrayType):
        return ['array', dtype.count, code(dtype.element)]
    if isinstance(dtype, StructType):
        # Keep existing untagged symbol spellings stable. Tag bytes and
        # embeddedness distinguish otherwise identical anonymous arguments.
        return ['struct', [
            [field.name, field.package, code(field.type)] +
            ([field.embedded, field.tag.hex()] if field.embedded or field.tag else [])
            for field in dtype.fields]]
    if isinstance(dtype, TypeParameter):
        raise AssertionError('nonconcrete or pointer type argument reached Go symbol encoding')
    return ['scalar', dtype]


def comparable(dtype):
    if isinstance(dtype, TypeParameter):
        return dtype.constraint is COMPARABLE
    dtype = underlying(dtype)
    if isinstance(dtype, ArrayType):
        return comparable(dtype.element)
    if isinstance(dtype, StructType):
        return all(comparable(field.type) for field in dtype.fields)
    if isinstance(dtype, InterfaceType):
        # Interface comparison is legal, but dynamic values may panic.
        # Instantiation/value admission retains its separate capability gate.
        return True
    return (is_pointer(dtype) or is_integer(dtype) or is_float(dtype)
            or is_string(dtype) or dtype == 'bool')


class GenericSession:
    """One explicit package graph's declarations, checks and shared worklist."""
    def __init__(self):
        self.instances = InstanceRegistry()
        self.callable_instances = 0
        self.parameters = {}
        self.owners = {}
        self.raw_bodies = {}
        # Calls of unsafe.Sizeof and the like that depend on a type parameter.
        self.variable_layouts = set()
        self.abstract_calls = []

    def parameter_scope(self, owner, specs, identity):
        scope = {}
        parameters = []
        declared_names = {name.text for name, _ in specs if name.text != '_'}
        for index, (name, constraint) in enumerate(specs):
            resolved_constraint = self.resolve_constraint(owner, constraint, declared_names)
            owner.check_name(name)
            if name.text in scope:
                raise GoDiagnostic(name, 'duplicate type parameter ' + name.text)
            parameter = TypeParameter(identity, index, name.text, resolved_constraint)
            parameters.append(parameter)
            # Blank slots retain their index, constraint and instance argument,
            # but never declare a source name (even when repeated).
            if name.text != '_':
                scope[name.text] = parameter
        return scope, tuple(parameters)

    def prepare(self, owner, function):
        scope, parameters = self.parameter_scope(owner, function.type_parameters, function.abi_symbol)
        if parameters:
            self.parameters[id(function)] = parameters
            self.owners[id(function)] = owner
            self.raw_bodies[id(function)] = deepcopy(function.body)
        function.type_bindings = scope
        return scope

    def resolve_constraint(self, owner, token, declared_names):
        if isinstance(token, TypeSetSyntax):
            # This exact finite union has common operations used by the
            # original internal/bytealg generic declarations. Do not erase
            # arbitrary type terms, approximations or named constraints to
            # this identity. Both built-in names must really be unshadowed.
            terms = tuple(item.text for item in token.tokens)
            byte_aliases = ('byte', 'uint8')
            named = ()
            if len(terms) == 5:
                if terms[:4] == ('string', '|', '[', ']') and terms[4] in byte_aliases:
                    named = (token.tokens[0], token.tokens[4])
                elif terms[0:2] == ('[', ']') and terms[2] in byte_aliases and terms[3:] == ('|', 'string'):
                    named = (token.tokens[2], token.tokens[4])
            if named:
                for name in named:
                    if name.text in declared_names:
                        raise GoDiagnostic(name, 'type parameter cannot be used as a constraint')
                    if (owner.dot_imported(name, use=False) is not None or
                            name.text in owner.types or name.text in owner.globals or
                            name.text in owner.functions or name.text in owner.imports.get(name.filename, {})):
                        raise UnsupportedGo(name, 'go.unsupported.generic-boundaries',
                                            'shadowed byte sequence type requires general type-set resolution')
                return BYTE_SEQUENCE
            raise UnsupportedGo(token.token, 'go.unsupported.generic-boundaries',
                                'non-name constraints require general type-set resolution')
        # Type parameters are in scope throughout this signature. Do not
        # interpret a shadowed spelling as a predeclared constraint identity.
        if token.text in declared_names:
            raise GoDiagnostic(token, 'type parameter cannot be used as a constraint')
        imported = owner.dot_imported(token)
        if imported is not None:
            if token.text in imported.types:
                return self.resolve_named_constraint(imported, token)
            raise GoDiagnostic(token, 'constraint must denote a type')
        if token.text in owner.globals or token.text in owner.functions:
            raise GoDiagnostic(token, 'constraint must denote a type')
        if token.text in owner.types:
            return self.resolve_named_constraint(owner, token)
        if token.text in owner.imports.get(token.filename, {}):
            raise GoDiagnostic(token, 'package name is not a type constraint')
        constraint = PREDECLARED_CONSTRAINTS.get(token.text)
        if constraint is None:
            if token.text in TYPE_NAMES:
                raise UnsupportedGo(token, 'go.unsupported.generic-boundaries',
                                    'exact-type constraints require general type-set resolution')
            raise GoDiagnostic(token, 'undefined type constraint ' + token.text)
        # Package/import/type-parameter declarations shadowing predeclared
        # names currently have their own explicit frontend frontier. Neither
        # that frontier nor future admitted shadows may silently bind here.
        return constraint

    def resolve_named_constraint(self, owner, token):
        # Resolution completes aliases and embedded basic interfaces first.
        # An empty method set here has no type terms: general type sets are
        # rejected by the source interface resolver, not erased into any.
        dtype = owner.resolve_type_declaration(owner.types[token.text])
        interface = interface_type(dtype)
        if interface is not None and not interface.methods:
            return ANY
        raise UnsupportedGo(token, 'go.unsupported.generic-boundaries',
                            'method-bearing and exact-type constraints require general type-set resolution')

    def resolve_argument(self, caller, expression):
        if expression.kind == 'name' and expression.value in ('any', 'error', 'comparable'):
            raise UnsupportedGo(expression.token, 'go.unsupported.generic-boundaries',
                                'interface/constraint type arguments require their own value representation')
        if expression.kind == 'name' and expression.value in ('float32', 'float64', 'complex64', 'complex128'):
            code = 'floating-types' if expression.value.startswith('float') else 'complex-types'
            raise UnsupportedGo(expression.token, 'go.unsupported.' + code,
                                'type argument requires unimplemented numeric representation')
        dtype = caller.type_operand(expression)
        if dtype is None:
            raise GoDiagnostic(expression.token, 'generic type argument must denote a type')
        if interface_type(dtype) is not None:
            raise UnsupportedGo(expression.token, 'go.unsupported.generic-boundaries',
                                'interface type arguments require abstract dynamic-value checking')
        return dtype

    def select(self, caller, function, expressions, explicit=None):
        from pcc.frontends.go.sema import default_type
        parameters = self.parameters.get(id(function), ())
        if not parameters:
            if explicit is not None:
                raise GoDiagnostic(function.token, 'type arguments supplied to a nongeneric function')
            return function
        values = caller.values(expressions)
        if any(value.type == 'void' for value in values):
            raise GoDiagnostic(function.token, 'void function call used as a value')
        if len(values) != len(function.params):
            raise GoDiagnostic(function.token, 'argument count mismatch for ' + function.token.text)
        arguments = [] if explicit is None else [self.resolve_argument(caller, arg) for arg in explicit]
        if len(arguments) > len(parameters):
            raise GoDiagnostic(function.token, 'too many generic type arguments')
        bindings = dict(zip(parameters, arguments))
        explicit_parameters = set(bindings)
        constants = {}
        for (_, formal), value in zip(function.params, values):
            if isinstance(value.type, str) and value.type.startswith('untyped '):
                if isinstance(formal, TypeParameter) and formal in parameters:
                    constants.setdefault(formal, []).append(value)
                continue
            infer_argument(formal, value.type, value.token, parameters, explicit_parameters, bindings)
        for parameter in parameters:
            if parameter not in bindings:
                types = {value.type for value in constants.get(parameter, []) if value.type != 'untyped nil'}
                if types and types <= {'untyped int', 'untyped rune'}:
                    kind = 'untyped rune' if 'untyped rune' in types else 'untyped int'
                elif len(types) == 1:
                    kind = next(iter(types))
                else:
                    raise GoDiagnostic(function.token, 'cannot infer type argument ' + parameter.name)
                bindings[parameter] = default_type(kind)
            argument = bindings[parameter]
            if interface_type(argument) is not None:
                raise UnsupportedGo(function.token, 'go.unsupported.generic-boundaries',
                                    'interface type arguments require abstract dynamic-value checking')
            if is_pointer(argument):
                raise UnsupportedGo(function.token, 'go.unsupported.generic-boundaries',
                                    'pointer type arguments require an abstract escape/result contract')
            require_constraint(parameter, argument, function.token)
        arguments = tuple(bindings[parameter] for parameter in parameters)
        params = [(token, substitute(dtype, bindings, token)) for token, dtype in function.params]
        result = substitute(function.result, bindings, function.token)
        if caller.abstract_function:
            # A signature-only selection is sufficient to check this source
            # call. It never requests code or substitutes a favorable concrete
            # body for the independent declaration check.
            stub = replace(function, params=params, result=result, body=[], locals=[], parameters=[],
                           temporaries=[], pack_sites=[], variadic_alloc_sites=0, variadic_frame_bytes=0,
                           result_symbols=[], type_parameters=[], type_bindings={},
                           abi_symbol=function.abi_symbol + '_abstract_' + str(len(self.abstract_calls)))
            self.abstract_calls.append(stub)
            return stub
        if any(contains_parameter(argument) for argument in arguments):
            raise AssertionError('abstract Go type escaped declaration checking')
        key = (id(function), arguments)
        existing = self.instances.get(key)
        if existing is not None:
            return existing.value
        if len(self.instances) >= MAX_FUNCTION_INSTANCES:
            raise UnsupportedGo(function.token, 'go.unsupported.limit-generic-instances',
                                'generic function instances exceed implementation limit (128)')
        spelling = json.dumps([type_code(argument, function.token) for argument in arguments],
                              ensure_ascii=True, separators=(',', ':')).encode('ascii').hex()
        instance = replace(function, params=params, result=result,
                           body=deepcopy(self.raw_bodies[id(function)]), locals=[], parameters=[],
                           temporaries=[], pack_sites=[], variadic_alloc_sites=0, variadic_frame_bytes=0,
                           result_symbols=[], type_parameters=[],
                           type_bindings={parameter.name: bindings[parameter] for parameter in parameters
                                          if parameter.name != '_'},
                           abi_symbol=function.abi_symbol + '_instance_' + spelling)
        return self.instances.request(key, instance, self.owners[id(function)]).value

    def materialize(self):
        def build(entry):
            owner = entry.context
            owner.analyze_function(entry.value)
            owner.program.functions.append(entry.value)
            return entry.value
        # No package is emitted/finalized before all cross-package requests
        # (including requests made by instances) have drained to completion.
        self.instances.drain(build)

    def validate_abstract(self, programs, *, source_only=False):
        from pcc.frontends.go.pointer_flow import validate_pointer_flow
        from pcc.frontends.go.syntax import Program
        functions = [function for program in programs for function in program.functions
                     if not (source_only and function.byte_append_summary is not None)]
        # Abstract calls retain concrete pointer parameters and their source
        # obligations. No pointer type argument is admitted, and generic
        # declarations themselves are independently checked even when unused.
        validate_pointer_flow(Program(programs[-1].token, functions + self.abstract_calls, []))
