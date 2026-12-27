"""Definition-point member Patterns, instantiated only after ODR-use.

Original tokens are parsed once after the primary class's member declarations
are complete. Instances consume typed Patterns and declaration identities, not
source text or tokens. Concrete initialization and destruction reuse the C1/D1
owners; projection and external-ODR linkage use the ordinary member machinery.
"""

from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_specifications import parse_exception_specification
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.templates import dependent
from pcc.frontends.cpp.types import ConstType, PointerType, ReferenceType, contains_array, contains_function, is_enum_type, unqualified


class MethodPattern:
    def __init__(self, owner, symbol, parameters, parameter_symbols, scope, tokens):
        self.owner, self.symbol = owner, symbol
        self.parameters, self.parameter_symbols = parameters, parameter_symbols
        self.parameter_scope, self.tokens = scope, tokens
        self.body = None
        self.initializers = None
        self.this = None


class PatternDefinition:
    """Declaration-only view for the shared member semantic owner, not a layout."""
    def __init__(self, owner):
        self.dtype, self.scope = owner.injected, owner.member_scope
        self.access = 'private' if owner.class_key == 'class' else 'public'
        self.destructor, self.bases, self.using_declarations = None, (), []


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.member-templates', message, coord)


def self_reference(dtype, owner):
    """A borrow of this declaration's injected/concrete class, not any T&."""
    return isinstance(dtype, ReferenceType) and unqualified(dtype.referent) is owner


def parse_destructor_signature(parser, owner, virtual=None):
    """Retain a primary D1 declaration and typed body, without a concrete name."""
    from pcc.frontends.cpp.destructors import declare_destructor, parse_parameters, parse_virt_specifiers
    from pcc.frontends.cpp.inline_constructors import collect_body
    parser._expect('~')
    name = parser._identifier()
    definition = owner.method_definition
    parameter_scope, exception_specification = parse_parameters(
        parser, definition, name, check_lowering=False)
    specifiers = parse_virt_specifiers(parser)
    if parser._peek().value not in (';', '{'):
        unsupported(name.coord, 'defaulted/deleted/ref-qualified template destructors require special-member rules')
    symbol = declare_destructor(definition, name, encode_name=False,
                                exception_specification=exception_specification)
    symbol.class_template_pattern = owner
    symbol.definition_linkage = 'external_odr'
    symbol.template_virtual = (virtual, specifiers, False)
    check_pattern_destructor(owner, symbol, name.coord)
    if parser._accept(';'):
        tokens = None
    else:
        tokens = collect_body(parser)
    record = MethodPattern(owner, symbol, (), (), parameter_scope, tokens)
    symbol.member_pattern = record
    owner.methods.append(record)
    return record


def pattern_bases(owner):
    from pcc.frontends.cpp.base_graph import base_chain
    return base_chain(owner)


def check_pattern_virtual(owner, symbol, coord):
    """Diagnose a nondependent signature's override rules at the definition."""
    from pcc.frontends.cpp.virtual_functions import _check_final, _check_return, overridden_in, static_override
    virtual, specifiers, pure = symbol.template_virtual
    if virtual is None and not specifiers and not pure:
        overridden = overridden_in(pattern_bases(owner), symbol) if not dependent_signature(symbol) else None
        if overridden is not None:
            # [class.virtual]/2: an implicit overrider obeys the same rules.
            if getattr(symbol, 'method_static', False):
                static_override(coord)
            _check_final(overridden, coord)
            _check_return(owner.method_definition, symbol, overridden, coord)
        return
    if getattr(symbol, 'method_static', False):
        raise CppDiagnostic('cpp.invalid-virtual', 'a static member function cannot be virtual', coord)
    if virtual is None and pure:
        raise CppDiagnostic('cpp.invalid-pure-specifier', 'a pure-specifier requires a virtual function', coord)
    if symbol.name.startswith('operator'):
        from pcc.frontends.cpp.virtual_functions import _unsupported
        _unsupported(coord, 'virtual operator functions require further table entries')
    if dependent_signature(symbol):
        return  # Checked by each specialization's declaration.
    overridden = overridden_in(pattern_bases(owner), symbol)
    if 'override' in specifiers and overridden is None:
        raise CppDiagnostic('cpp.invalid-override',
                            "'" + symbol.name + "' is marked override but does not override a base member", coord)
    if virtual is None and overridden is None:
        raise CppDiagnostic('cpp.invalid-virt-specifier', 'final requires a virtual function', coord)
    if overridden is not None:
        _check_final(overridden, coord)
        _check_return(owner.method_definition, symbol, overridden, coord)


def check_pattern_destructor(owner, symbol, coord):
    from pcc.frontends.cpp.destructors import check_override_exception_specification
    from pcc.frontends.cpp.virtual_functions import _check_final
    virtual, specifiers, _ = symbol.template_virtual
    bases = pattern_bases(owner)
    overridden = next((base.definition.destructor for base in bases[:1]
                       if getattr(base.definition.destructor, 'method_virtual', False)), None)
    if 'override' in specifiers and overridden is None:
        raise CppDiagnostic('cpp.invalid-override',
                            "'" + symbol.name + "' is marked override but does not override a base member", coord)
    if virtual is None and overridden is None and specifiers:
        raise CppDiagnostic('cpp.invalid-virt-specifier', 'final requires a virtual function', coord)
    if overridden is not None:
        _check_final(overridden, coord)
        # Explicit, nondependent specifications are known at the primary
        # declaration. An implicit specification is bound on the concrete
        # specialization, after its potentially dependent members.
        if symbol.destructor_exception_specification is not None:
            check_override_exception_specification(overridden, symbol.nonthrowing, coord)


def dependent_signature(symbol):
    return any(dependent(dtype) for dtype in (symbol.dtype, *symbol.parameters))


def parse_signature(parser, owner, name, result_type, static=False, constructor=False, virtual=None):
    """Register an ordinary member of a primary class template, not a member template."""
    from pcc.frontends.cpp.inline_constructors import collect_body, collect_definition
    from pcc.frontends.cpp.members import declare_member_function
    parent = parser.scope
    parameter_scope = Scope(owner.member_scope)
    parser.scope = parameter_scope
    params, parameter_symbols = [], []
    previous_signature = getattr(parser, 'class_template_signature', False)
    parser.class_template_signature = True
    try:
        parser._expect('(')
        parser._parameter_clause(params, parameter_symbols, check_lowering=False)
        parser._expect(')')
        exception_specification = parse_exception_specification(parser) if constructor else None
    finally:
        parser.class_template_signature = previous_signature
        parser.scope = parent
    # [class.copy.ctor]/5 forbids this declaration even without a body or
    # specialization. Defaults are not admitted here, so only one parameter
    # can meet the 'all other parameters have defaults' condition.
    if constructor and len(params) == 1 and unqualified(params[0][1]) is owner.injected:
        raise CppDiagnostic('cpp.invalid-constructor', 'a constructor cannot take its own class by value as its sole parameter', name.coord)
    copy_declaration = ((constructor or name.value == 'operator=') and len(params) == 1
                        and self_reference(params[0][1], owner.injected))
    if name.value == 'operator=' and not copy_declaration:
        from pcc.frontends.cpp.class_templates import unsupported as unsupported_class_template
        unsupported_class_template(name.coord, 'only self-reference copy-assignment declarations are implemented')
    const = parser._accept('const') is not None
    parser._inert_attributes()
    if constructor and const:
        raise CppDiagnostic('cpp.constructor-cv', 'constructors cannot have cv-qualifiers', name.coord)
    from pcc.frontends.cpp.virtual_functions import parse_member_specifiers
    specifiers, pure = parse_member_specifiers(parser)
    if constructor and (specifiers or pure):
        raise CppDiagnostic('cpp.invalid-virtual', 'a constructor cannot be virtual or overriding', name.coord)
    if parser._peek().value in ('volatile', '&', '&&', 'noexcept', 'throw', 'try', '=', '->'):
        unsupported(parser._peek().coord, 'member ref/exception/default/delete/trailing contracts are not implemented')
    from pcc.frontends.cpp.operators import validate
    validate(name, [dtype for _, dtype in params], member=True, static=static)
    if copy_declaration and parser._peek().value != ';':
        unsupported(name.coord, 'copy-reference member definitions require explicit copy/lifetime semantics')
    from pcc.frontends.cpp.references import check_result
    check_result(result_type, name.coord)
    for index, dtype in enumerate((result_type,) + tuple(t for _, t in params)):
        plain = unqualified(dtype)
        if isinstance(plain, ReferenceType) and index and not copy_declaration:
            raise CppDiagnostic('cpp.unsupported.references', 'class template member reference signatures require referent Pattern semantics', name.coord)
        if contains_array(dtype):
            raise CppDiagnostic('cpp.unsupported.array-templates', 'array member signatures require template array semantics', name.coord)
        nominal = unqualified(plain.referent) if isinstance(plain, ReferenceType) else plain
        nominal = unqualified(nominal.pointee) if isinstance(nominal, PointerType) else nominal
        if is_enum_type(nominal):
            raise CppDiagnostic('cpp.unsupported.enum-templates', 'enum member signatures need typed template support', name.coord)
        if contains_function(dtype):
            unsupported(name.coord, 'class template callback signatures are not implemented')
    symbol = Symbol(name.value, 'function', name.coord, dtype=result_type,
                    parameters=tuple(unqualified(dtype) for _, dtype in params))
    symbol.class_template_pattern = owner
    symbol.template_copy_declaration = copy_declaration
    symbol.definition_linkage = 'external_odr'
    if constructor:
        if static:
            raise CppDiagnostic('cpp.invalid-member-storage', 'a constructor cannot be static', name.coord)
        if any(item.parameters == symbol.parameters for item in owner.constructors.overloads):
            raise CppDiagnostic('cpp.redeclaration', 'constructor redeclared in its class', name.coord)
        symbol.constructor = True
        symbol.constructor_exception_specification = exception_specification
        symbol.nonthrowing = bool(exception_specification)
        symbol.class_owner, symbol.owner = owner.injected, owner.member_scope
        symbol.access = owner.method_definition.access
        symbol.method_static = symbol.method_const = False
        symbol.internal_linkage = owner.scope.internal_linkage
        owner.constructors.overloads.append(symbol)
    else:
        symbol = declare_member_function(owner.method_definition, symbol, const=const, static=static, encode_name=False)
        symbol.template_virtual = (virtual, specifiers, pure)
        check_pattern_virtual(owner, symbol, name.coord)
    for parameter in parameter_symbols:
        if parameter is not None:
            parameter.c_name = parser._local_projection_name(parameter.name)
    if parser._accept(';'):
        tokens = None
    else:
        tokens = collect_definition(parser) if constructor else collect_body(parser)
    record = MethodPattern(owner, symbol, tuple(params), tuple(parameter_symbols), parameter_scope, tokens)
    symbol.member_pattern = record
    owner.methods.append(record)
    return record


def bind_patterns(parser, owner):
    """Validate every definition at the primary definition point, even if unused."""
    from pcc.frontends.cpp.mem_initializers import parse as parse_member_initializers
    from pcc.frontends.cpp.arrays import const_array_elements
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    fields = ('cursor', 'scope', 'template_function', 'return_type', 'member_function',
              'this_symbol', 'current_function')
    saved = {field: getattr(parser, field) for field in fields}
    previous = getattr(parser, 'class_template_method', None)
    try:
        for record in owner.methods:
            if record.tokens is None:
                continue
            symbol = record.symbol
            parser.class_template_method = record
            parser.cursor = TokenCursor(record.tokens + (CppToken('EOF', '', symbol.coord),))
            parser.scope = record.parameter_scope
            parser.template_function = parser.member_function = parser.current_function = symbol
            parser.return_type = symbol.dtype
            if symbol.method_static:
                parser.this_symbol = None
            else:
                referent = ConstType(owner.injected) if symbol.method_const else owner.injected
                record.this = Symbol('this', 'value', symbol.coord,
                                     c_name=parser._local_projection_name('this'), dtype=PointerType(referent))
                parser.this_symbol = record.this
            if getattr(symbol, 'constructor', False):
                record.initializers = parse_member_initializers(parser, owner.method_definition)
                for field, expression in record.initializers.items():
                    if expression is not None:
                        parser._convert(expression, field.dtype, field.coord, contextual=True)
                for field in owner.member_symbols:
                    if (field not in record.initializers and const_array_elements(field.dtype)
                            and not dependent(field.dtype)):
                        raise CppDiagnostic('cpp.const-initializer', 'const data member requires initialization', field.coord)
            record.body = parser._block(new_scope=False)
            if parser._peek().kind != 'EOF':
                raise CppDiagnostic('cpp.unsupported.syntax', 'unexpected class template method body tail', parser._peek().coord)
            symbol.defined = True
    finally:
        parser.class_template_method = previous
        for field, value in saved.items():
            setattr(parser, field, value)


def has_tu_local_type(types):
    """Whether another unit cannot name one of these types. No specialization's layout is instantiated."""
    from pcc.frontends.cpp.templates import VALUE_ARGUMENTS
    from pcc.frontends.cpp.types import ArrayType, FunctionType
    pending, seen = list(types), set()
    while pending:
        dtype = unqualified(pending.pop())
        if isinstance(dtype, VALUE_ARGUMENTS):
            if getattr(getattr(dtype, 'symbol', None), 'internal_linkage', False):
                return True  # [basic.link]/6: the function has no name in another unit.
            pending.append(dtype.dtype)
            continue
        if id(dtype) in seen:
            continue
        seen.add(id(dtype))
        if getattr(dtype, 'internal_linkage', False):
            return True
        if isinstance(dtype, PointerType):
            pending.append(dtype.pointee)
        elif isinstance(dtype, ReferenceType):
            pending.append(dtype.referent)
        elif isinstance(dtype, ArrayType):
            pending.append(dtype.element)
        elif isinstance(dtype, FunctionType):
            pending.extend((dtype.result,) + dtype.parameters)
        pending.extend(getattr(dtype, 'template_arguments', ()))
    return False


def request_table_bodies(parser, definition):
    """Every non-null slot projected into the concrete table names a function."""
    for table in definition.virtual_tables:
        for entry in table.entries:
            if not entry.deleting and not entry.overrider.method_pure:
                request_body(parser, entry.overrider, definition.dtype.coord, table_use=True)


def request_body(parser, symbol, coord, *, table_use=False):
    context = getattr(symbol, 'class_template_instance', None)
    if parser.unevaluated_depth and not table_use:
        return
    if context is None:
        if parser.default_initializer_requests is not None:
            # The class is not complete yet, so its functions have no bodies to ask for.
            parser.default_initializer_requests.append((symbol, coord))
        return
    if parser.constant_manifest and symbol.constant_body is not None:
        # The call is evaluated, and nothing emits it.
        parser.lowered.select(symbol, lambda at: context.request(parser, at))
        return
    context.request(parser, coord)


def pattern_member_access(parser, expression, operator, token):
    """Bind current-instantiation fields to their declaration identity."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.templates import Pattern
    from pcc.frontends.cpp.types import qualify_const
    dtype = unqualified(expression.dtype)
    if operator == '->':
        dtype = unqualified(parser._decay_array(expression).dtype)
        if not isinstance(dtype, PointerType):
            raise CppDiagnostic('cpp.invalid-member-access', 'arrow requires a class pointer', token.coord)
        dtype = dtype.pointee
    owner = unqualified(dtype)
    current = parser.class_template_method.owner
    if getattr(owner, 'cpp_nested_class_pattern', False) and owner.owner is current:
        # [temp.dep.type]/6: a member class of the current instantiation is
        # looked up at the definition; each specialization's own member
        # class supplies the field when the body is instantiated.
        symbol = owner.member_scope.names.get(token.value)
        if symbol is None or symbol.kind != 'member':
            raise CppDiagnostic('cpp.no-member', "member class '" + owner.name + "' has no data member "
                                + token.value, token.coord)
        if symbol.access != 'public':
            unsupported(token.coord, 'non-public members of member classes are not implemented in member Patterns')
        if operator == '.' and not expression.lvalue:
            unsupported(token.coord, 'class template temporary member access requires materialization')
        result_type = symbol.dtype
        if isinstance(dtype, ConstType):
            result_type = qualify_const(result_type)
        return Expression(Pattern('member-field', token.coord, (symbol, operator, token), [expression]),
                          result_type, True, symbol, decltype_entity=symbol.dtype)
    if getattr(owner, 'cpp_template_id_pattern', False):
        # [temp.dep.expr]/5: a member of an object of dependent class type is
        # looked up when the body is instantiated, in the concrete class.
        if operator == '.' and not expression.lvalue:
            unsupported(token.coord, 'class template temporary member access requires materialization')
        if parser._accept('('):
            arguments = parser._call_arguments()
            return Expression(Pattern('dependent-member-call', token.coord, (token, operator),
                                      [expression] + list(arguments)), None)
        return Expression(Pattern('member-field', token.coord, (None, operator, token), [expression]),
                          None, True)
    if owner is not current.injected:
        unsupported(token.coord, 'dependent/foreign-class member lookup is not implemented in member Patterns')
    symbol = current.member_scope.names.get(token.value)
    if symbol is None and current.bases:
        from pcc.frontends.cpp.base_graph import find_member
        if find_member(current.bases[0].dtype, token.value)[0] is not None:
            raise CppDiagnostic('cpp.unsupported.class-templates',
                                'base members named in class template members are not implemented', token.coord)
    if symbol is None:
        raise CppDiagnostic('cpp.no-member', 'class template has no member ' + token.value, token.coord)
    parser.scope.check_member_access(symbol, token.coord)
    if symbol.kind == 'function':
        from pcc.frontends.cpp.members import is_static_group
        if not parser._accept('('):
            unsupported(token.coord, 'member function values require pointer-to-member semantics')
        return pattern_call(parser, symbol, expression, parser._call_arguments(), token.coord,
                            is_static_group(symbol), operator == '->')
    if symbol.kind != 'member':
        unsupported(token.coord, 'member Pattern does not designate a value')
    if operator == '.' and not expression.lvalue:
        unsupported(token.coord, 'class template temporary member access requires materialization')
    result_type = symbol.dtype
    if isinstance(dtype, ConstType) and not symbol.mutable:
        result_type = qualify_const(result_type)
    return Expression(Pattern('member-field', token.coord, (symbol, operator, token), [expression]),
                      result_type, True, symbol, decltype_entity=symbol.dtype)


def pattern_call(parser, group, receiver, arguments, coord, static, address_available=True):
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.templates import Pattern
    from pcc.frontends.cpp.members import select_member_overload
    from pcc.frontends.cpp.sema import resolve_overload
    owner = parser.class_template_method.owner
    if receiver is not None and not address_available:
        receiver = parser._unary_expression('&', receiver, coord)
        address_available = True
    if getattr(group, 'class_owner', None) is not owner.injected:
        unsupported(coord, 'foreign-class member call binding is not implemented in class template Patterns')
    candidates = [method for method in group.overloads if len(method.parameters) == len(arguments)]
    if not candidates:
        raise CppDiagnostic('cpp.no-viable-overload', 'no member has the supplied argument count', coord)
    if not static and isinstance(unqualified(receiver.dtype).pointee, ConstType):
        candidates = [method for method in candidates if method.method_const]
        if not candidates:
            raise CppDiagnostic('cpp.no-viable-overload', 'const object has no viable member overload', coord)
    selected = None
    if (not any(dependent(argument.dtype) for argument in arguments)
            and not any(dependent(dtype) for method in candidates for dtype in method.parameters)):
        if static:
            selected = resolve_overload(group, [arg.dtype for arg in arguments], parser.types, coord,
                                        [arg.null_pointer for arg in arguments],
                                        [arg.lvalue or arg.assignment_result for arg in arguments])
        else:
            selected = select_member_overload(parser, group, receiver, arguments, coord)
        parser.scope.check_member_access(selected, coord)
    dtype = selected.dtype if selected is not None else candidates[0].dtype if len(candidates) == 1 else None
    children = ([] if receiver is None else [receiver]) + list(arguments)
    result = dtype.referent if isinstance(dtype, ReferenceType) else dtype
    return Expression(Pattern('member-call', coord,
                              (group, static, receiver is not None, address_available), children), result,
                      isinstance(dtype, ReferenceType))
