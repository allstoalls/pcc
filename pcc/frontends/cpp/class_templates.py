"""Typed class-template member patterns and lazy, language-owned layout.

N4659 [temp.class], [temp.inst]: forming a pointer to a specialization does
not instantiate its layout. The shared InstanceRegistry owns identity and
scheduling; this owner only checks C++ completeness and emits ordinary C
records. No token replacement, alternate layout engine, or instance cache.
Ordinary member bodies are typed once at definition time and instantiated on
ODR-use. Complete-object D1s share the ordinary lifetime owner. Typed array
bounds retain definition-point Patterns and substitute before layout.
A single nondependent base is bound at the definition and shared by every
specialization (layout, construction, destruction and conversions use
inheritance.py). A dependent template-id base, such as
`integral_constant<bool, __is_base_of(B, D)>`, is named by each specialization;
its class template has no member declarations, whose lookup would have to ignore
that base ([temp.dep]/3). Virtual members and overriders are declared per
specialization, which then owns its table (virtual_functions.py); a
nondependent signature's override rules are checked at the definition.
Member classes ([temp.mem.class]) holding data members only are
NestedClassPatterns: each specialization builds its own nested class (Itanium
nested name under that specialization) before laying out its own members.
Naming base members inside member bodies, other dependent and template-id bases,
class-element array lifetimes, member functions of member classes and
specializations remain explicit capability boundaries, never unparsed,
supposedly validated bodies.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import ClassDefinition, ClassType
from pcc.frontends.cpp.declarators import DeclaratorParser
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.template_defaults import has_default
from pcc.frontends.cpp.templates import (
    ArrayBoundPattern, IntegralArgument, Pattern, TypeParameter, ValueParameter,
    convert_integral_argument, dependent, substitute, type_key, value_dependent,
)
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, PointerType, ReferenceType, VolatileType, array_type,
    contains_function, is_enum_type, qualify_const, qualify_volatile, unqualified,
)


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.class-templates', message, coord)


class InjectedClassPattern:
    cpp_class_pattern = True

    def __init__(self, owner):
        self.owner = owner
        self.name, self.qualified_name, self.coord = owner.name, owner.qualified_name, owner.coord
        self.internal_linkage = owner.scope.internal_linkage
        self.declaration_scope = owner.scope


class ClassTemplatePattern:
    def __init__(self, name, parameters, scope, class_key, coord):
        self.name, self.parameters, self.scope = name, parameters, scope
        self.class_key, self.coord = class_key, coord
        self.qualified_name = scope.namespace_path() + (name,)
        self.members = None
        self.injected = InjectedClassPattern(self)
        self.member_scope = None
        self.member_symbols = []
        self.methods = []
        self.enums = []
        self.constructors = Symbol(name, 'function', coord)
        self.method_definition = None
        self.base = None
        self.nested_classes = []
        self.partial_patterns = []
        self.aliases = []
        self.static_constants = []
        # A trailing parameter pack: of types, or of constants of `pack_type`.
        self.variadic, self.pack_name, self.pack_type = False, None, None
        self.expansions = {}  # The definition for each number of elements.
        self.pack_elements = frozenset()  # The parameters of a partial specialization that a pack stands for.
        self.constant_redeclarations = []
        self.full_specialization = False
        # The tokens of a class body that each specialization binds.
        self.retained_body, self.definition_serial = None, 0
        # Those of a class that has typed members too (retained_class_templates.binds_tokens).
        self.member_tokens = None

    @property
    def declares_friends(self):
        return self.retained_body is not None and any([token.value == 'friend' for token in self.retained_body])

    @property
    def canonical(self):
        return self

    def variants(self, arguments):
        """The definitions of a partial specialization that can match. PartialPack has several."""
        return (self,)


class NestedClassPattern:
    """A member class of a class template: one class per specialization.

    N4659 [temp.mem.class], [temp.dep.type]/1: a member class of the current
    instantiation is a dependent type. Its data member types are Patterns over
    the enclosing parameters, member enums and earlier member classes.
    """
    cpp_dependent_type = True
    cpp_nested_class_pattern = True

    def __init__(self, owner, name, class_key, coord, access):
        self.owner, self.name, self.class_key = owner, name, class_key
        self.coord, self.access = coord, access
        self.members = None
        self.member_scope = Scope(owner.member_scope, kind='class', name=name)
        self.member_scope.class_type = self

    def __str__(self):
        return self.owner.name + '::' + self.name


def parse_nested_class_pattern(parser, owner, access):
    """`struct|union|class name { data members };` inside a class template."""
    keyword = parser.cursor.take()
    name = parser._identifier()
    if any(parameter.name == name.value for parameter in owner.parameters):
        raise CppDiagnostic('cpp.template-parameter-shadowing',
                            'a member class cannot have a template parameter name', name.coord)
    if name.value == owner.name:
        raise CppDiagnostic('cpp.class-name-member', 'a member class cannot have its enclosing class name', name.coord)
    if name.value in owner.member_scope.names:
        raise CppDiagnostic('cpp.redeclaration', "'" + name.value + "' is already declared in this class", name.coord)
    if parser._peek().value == ':':
        if keyword.value == 'union':
            raise CppDiagnostic('cpp.invalid-union-base', 'a union cannot have base classes', parser._peek().coord)
        unsupported(parser._peek().coord, 'bases of member classes of class templates are not implemented')
    if parser._peek().value != '{':
        unsupported(name.coord, 'member class declarations of class templates require a definition here')
    nested = NestedClassPattern(owner, name.value, keyword.value, name.coord, access)
    # Declared before its body: members may point to the class itself.
    symbol = owner.member_scope.declare(Symbol(name.value, 'type', name.coord, dtype=nested))
    symbol.class_owner, symbol.access = owner.injected, access
    parser._expect('{')
    previous = parser.scope
    parser.scope = nested.member_scope
    members = []
    member_access = 'private' if keyword.value == 'class' else 'public'
    try:
        while not parser._accept('}'):
            token = parser._peek()
            if token.value in ('public', 'protected', 'private'):
                member_access = parser.cursor.take().value
                parser._expect(':')
                continue
            if parser._accept(';'):
                continue
            if token.value in ('using', 'typedef', 'class', 'struct', 'union', 'enum', 'friend', 'template',
                               'explicit', 'constexpr', 'static', 'virtual', 'mutable', '~', 'operator') or (
                    token.value == name.value and parser.cursor.tokens[parser.cursor.position + 1].value == '('):
                unsupported(token.coord, 'member classes of class templates currently hold data members only')
            base = member_declaration_type(parser)
            while True:
                from pcc.frontends.cpp.operators import declaration_name
                declaration = DeclaratorParser(parser.cursor, lambda: declaration_name(parser),
                                               parse_array_bound=lambda: parse_array_bound(parser, owner),
                                               parse_functions=False).parse()
                parser._inert_attributes()
                member = declaration.name.identifier
                if declaration.name.global_scope or len(declaration.name.parts) != 1 or member.kind != 'ID':
                    unsupported(declaration.coord, 'member classes of class templates currently hold data members only')
                if parser._peek().value in ('(', '=', '{', ':'):
                    unsupported(parser._peek().coord, 'member classes of class templates currently hold data members only')
                dtype = base
                for chunk in reversed(declaration.chunks):
                    if chunk.kind == 'array':
                        dtype = pattern_array_type(parser, dtype, chunk.bound, chunk.coord, nested_element=True)
                        continue
                    if chunk.kind != 'pointer' or 'volatile' in chunk.qualifiers:
                        unsupported(chunk.coord, 'member class reference/function/volatile members are not implemented')
                    dtype = PointerType(dtype, restricted="__restrict" in chunk.qualifiers, coord=chunk.coord)
                    if 'const' in chunk.qualifiers:
                        dtype = qualify_const(dtype)
                if unqualified(dtype) is nested:
                    raise CppDiagnostic('cpp.incomplete-class', 'a class cannot contain itself by value', member.coord)
                if member.value == name.value:
                    raise CppDiagnostic('cpp.class-name-member', 'a member cannot have its class name', member.coord)
                if array_type(dtype) and dtype.bound is None:
                    raise CppDiagnostic('cpp.invalid-array-bound', 'an array data member requires a bound', member.coord)
                if unqualified(dtype) == 'void':
                    raise CppDiagnostic('cpp.invalid-object-type', 'a data member cannot have type void', member.coord)
                member_symbol = nested.member_scope.declare(Symbol(member.value, 'member', member.coord, dtype=dtype))
                member_symbol.class_owner, member_symbol.access = nested, member_access
                members.append((member.value, dtype, member.coord, member_access))
                if not parser._accept(','):
                    break
            parser._expect(';')
        parser._expect(';')
    finally:
        parser.scope = previous
    nested.members = tuple(members)
    owner.nested_classes.append(nested)


def member_declaration_type(parser, member_types=False):
    """A member declaration's type, where a template-id may be dependent.

    `member_types` admits `typename T::name` too.
    """
    previous = getattr(parser, 'class_template_member_declaration', False), parser.dependent_member_types
    parser.class_template_member_declaration, parser.dependent_member_types = True, member_types
    try:
        return parser._type(check_lowering=False)
    finally:
        parser.class_template_member_declaration, parser.dependent_member_types = previous


def contains_template_id_pattern(dtype):
    """Whether a member's type names a class or a member type that depends on the arguments."""
    while True:
        dtype = unqualified(dtype)
        if getattr(dtype, 'cpp_template_id_pattern', False) or getattr(dtype, 'cpp_template_member_type_pattern', False):
            return True
        if isinstance(dtype, PointerType):
            dtype = dtype.pointee
        elif isinstance(dtype, ArrayType):
            dtype = dtype.element
        elif isinstance(dtype, ReferenceType):
            dtype = dtype.referent
        else:
            return False


def trivial_pattern_element(element):
    """A member class pattern or class whose array elements need no lifetime actions."""
    if getattr(unqualified(element), 'cpp_nested_class_pattern', False):
        return True  # Checked again on the substituted class.
    from pcc.frontends.cpp.classes import is_class_type, trivial_special_members
    return is_class_type(element) and trivial_special_members(element)


def instantiate_nested_classes(parser, pattern, definition, instance, arguments):
    """Build this specialization's member classes before its own members."""
    definition.template_nested = {}
    for nested in pattern.nested_classes:
        dtype = ClassType(nested.name, pattern.qualified_name + (nested.name,), nested.coord,
                          internal_linkage=instance.internal_linkage, declaration_scope=definition.scope)
        dtype.is_union = nested.class_key == 'union'
        # Itanium 5.1.2: a nested-name under this specialization.
        dtype.enclosing_class = instance
        dtype.c_tag = instance.c_tag + '_' + str(len(nested.name)) + nested.name
        symbol = definition.scope.declare(Symbol(nested.name, 'type', nested.coord, dtype=dtype))
        symbol.class_owner, symbol.access = instance, nested.access
        definition.template_nested[nested] = dtype
    for nested in pattern.nested_classes:
        dtype = definition.template_nested[nested]
        member_definition = ClassDefinition(dtype, definition.scope, nested.class_key)
        member_definition.layout_types = parser.types
        for name, member_type, at, access in nested.members:
            member_type = substitute_member(member_type, arguments, instance, at, parser)
            member_definition.set_access(access)
            member_definition.add_member(Symbol(name, 'member', at, dtype=member_type))
        member_definition.finish()
        parser.class_template_declarations.append(member_definition.c_declaration(parser._scalar_type))


def validate_type_default(dtype, index, coord):
    """A type default may refer only to earlier type parameters.

    This initial owner retains a real type pattern, not source tokens. Value
    expressions, injected class patterns and self/forward references remain
    closed until their separate template default rules are implemented.
    """
    if isinstance(dtype, TypeParameter):
        if dtype.index >= index:
            raise CppDiagnostic('cpp.invalid-template-default',
                                'class template default refers to itself or a later parameter', coord)
        return
    if isinstance(dtype, (ValueParameter, IntegralArgument, Pattern, ArrayType, InjectedClassPattern)):
        unsupported(coord, 'unsupported class template type default')
    if isinstance(dtype, (ConstType, VolatileType)):
        validate_type_default(dtype.base, index, coord)
    elif isinstance(dtype, PointerType):
        validate_type_default(dtype.pointee, index, coord)
    elif isinstance(dtype, ReferenceType):
        validate_type_default(dtype.referent, index, coord)
    elif getattr(dtype, 'cpp_template_id_pattern', False):
        for argument in dtype.arguments:
            validate_type_default(argument, index, coord)
    elif getattr(dtype, 'cpp_template_member_type_pattern', False):
        validate_type_default(dtype.owner, index, coord)
    elif dependent(dtype):
        unsupported(coord, 'unsupported dependent class template type default')


def parameter_key(parameters):
    return tuple(('type',) if isinstance(p, TypeParameter)
                 else ('value', type_key(p.dtype)) for p in parameters)


def parse_array_bound(parser, pattern):
    """Parse once using the same typed expression owner as member bodies."""
    previous = parser.template_function
    parser.template_function = pattern
    try:
        return parser._expression()
    finally:
        parser.template_function = previous


def pattern_array_type(parser, element, expression, coord, nested_element=False):
    from pcc.frontends.cpp.arrays import check_array_element, make_array_type
    if getattr(unqualified(element), 'cpp_nested_class_pattern', False):
        # The element's layout exists only per specialization.
        if expression is None:
            raise CppDiagnostic('cpp.invalid-array-bound', 'an array data member requires a bound', coord)
        if not dependent(expression.dtype) and not parser.types.integral_operand(expression.dtype):
            raise CppDiagnostic('cpp.invalid-array-bound',
                                'array bound requires an integral converted constant expression', coord)
        return ArrayType(element, ArrayBoundPattern(expression))
    allow_class = nested_element and trivial_pattern_element(element)
    check_array_element(element, coord, allow_class)
    if expression is not None and value_dependent(expression):
        if not dependent(expression.dtype) and not parser.types.integral_operand(expression.dtype):
            raise CppDiagnostic('cpp.invalid-array-bound',
                                'array bound requires an integral converted constant expression', coord)
        return ArrayType(element, ArrayBoundPattern(expression))
    return make_array_type(element, expression, parser.types, coord, allow_class)


def parse_declaration(parser, parameters, parent, *, explicit=False):
    keyword = parser.cursor.take()
    name = parser._identifier()
    if any(parameter.name == name.value for parameter in parameters):
        raise CppDiagnostic('cpp.template-parameter-shadowing', 'a template parameter cannot have the template name', name.coord)
    if parent.kind != 'namespace':
        unsupported(keyword.coord, 'nested/local class templates are not implemented')
    previous = parent.names.get(name.value)
    partial = parser._peek().value == '<'
    packs, parser.partial_variant = parser.partial_variant, None
    if explicit and not partial:
        unsupported(name.coord, 'explicit class specialization requires a complete template-id')
    if partial:
        from pcc.frontends.cpp.class_template_partials import parse_partial
        pattern = parse_partial(parser, previous, parameters, parent, keyword, name, packs)
    elif previous is None:
        seen_default = False
        for parameter in parameters:
            if seen_default and not has_default(parameter):
                raise CppDiagnostic('cpp.invalid-template-default-order',
                                    'class template parameters following a default require defaults', parameter.coord)
            seen_default = seen_default or has_default(parameter)
        pattern = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
        previous = parent.declare(Symbol(name.value, 'class-template', name.coord, dtype=pattern))
    elif previous.kind != 'class-template':
        raise CppDiagnostic('cpp.redeclaration', 'class template conflicts with another declaration', name.coord)
    else:
        if previous.owner is not parent:
            unsupported(name.coord, 'an imported class template cannot be redeclared in another namespace')
        pattern = previous.dtype
        if parameter_key(pattern.parameters) != parameter_key(parameters):
            raise CppDiagnostic('cpp.redeclaration', 'class template parameter lists differ', name.coord)
        if any(map(has_default, parameters)):
            raise CppDiagnostic('cpp.unsupported.template-default-arguments',
                                'class template default redeclarations require a merge owner', name.coord)
    if pattern.variadic:
        raise CppDiagnostic('cpp.redeclaration', 'class template parameter lists differ', name.coord)
    if parser._accept(';'):
        if partial:
            unsupported(name.coord, 'partial class template declarations require a definition')
        return
    if pattern.members is not None:
        raise CppDiagnostic('cpp.class-redefinition', 'class template is already defined', name.coord)
    pattern.class_key = keyword.value
    from pcc.frontends.cpp.retained_class_templates import belongs, retain
    if packs is not None or belongs(parser, pattern, partial):
        retain(parser, pattern, previous)
        return
    start = parser.cursor.position
    base = None
    if parser._peek().value == ':':
        # [temp.dep]/3: a nondependent base is bound at the definition.
        from pcc.frontends.cpp.inheritance import parse_base_clause
        base = parse_base_clause(parser, keyword.value, pattern.injected)
    pattern.base = base
    pattern.injected.base = base
    parser._expect('{')
    parameter_scope = parser.scope
    scope = Scope(parameter_scope, kind='class', name=name.value)
    scope.declare(Symbol(name.value, 'type', name.coord, dtype=pattern.injected))
    parser.scope = scope
    scope.class_type = pattern.injected
    pattern.member_scope = scope
    from pcc.frontends.cpp.class_template_members import PatternDefinition
    pattern.method_definition = PatternDefinition(pattern)
    pattern.method_definition.base = base
    members = []
    access = 'private' if keyword.value == 'class' else 'public'
    try:
        while not parser._accept('}'):
            token = parser._peek()
            if token.value in ('public', 'protected', 'private'):
                access = parser.cursor.take().value
                parser._expect(':')
                continue
            if parser._accept(';'):
                continue
            if token.value == 'using':
                parse_alias_pattern(parser, pattern, access)
                continue
            if partial and token.value != 'enum':
                unsupported(token.coord, 'partial class templates currently admit only compile-time aliases and member enums')
            if (token.value in ('static', 'constexpr')
                    and parser.cursor.tokens[parser.cursor.position + 1].value in ('static', 'constexpr')
                    and token.value != parser.cursor.tokens[parser.cursor.position + 1].value):
                from pcc.frontends.cpp.class_template_static_constants import parse_static_constant
                parse_static_constant(parser, pattern, access)
                continue
            if token.value == 'enum':
                from pcc.frontends.cpp.class_template_enums import parse_enum_pattern
                parse_enum_pattern(parser, pattern, access)
                continue
            if (token.value in ('class', 'struct', 'union')
                    and parser.cursor.tokens[parser.cursor.position + 1].kind == 'ID'
                    and parser.cursor.tokens[parser.cursor.position + 2].value in ('{', ':')):
                parse_nested_class_pattern(parser, pattern, access)
                continue
            if token.value in ('using', 'typedef', 'class', 'struct', 'union',
                               'friend', 'template', 'explicit',
                               'constexpr'):
                unsupported(token.coord, 'class template members currently require scalar/pointer data declarations')
            if token.value == '__attribute__':
                parser._leading_member_attributes()
                continue
            from pcc.frontends.cpp.class_template_members import parse_signature
            pattern.method_definition.access = access
            virtual = None
            if token.value == 'virtual':
                from pcc.frontends.cpp.virtual_functions import take_virtual
                virtual = take_virtual(parser, None)
                token = parser._peek()
                if token.value == 'virtual':
                    take_virtual(parser, virtual)
            if token.value == '~':
                from pcc.frontends.cpp.class_template_members import parse_destructor_signature
                parse_destructor_signature(parser, pattern, virtual=virtual)
                continue
            if token.value == name.value and parser.cursor.tokens[parser.cursor.position + 1].value == '(':
                if virtual is not None:
                    raise CppDiagnostic('cpp.invalid-virtual', 'a constructor cannot be virtual', virtual.coord)
                parse_signature(parser, pattern, parser._identifier(), 'void', constructor=True)
                continue
            static = parser._accept('static') is not None
            parser._inert_attributes()
            mutable = parser._accept('mutable') is not None
            base = member_declaration_type(parser, member_types=True)
            method = False
            prior_data = False
            while True:
                from pcc.frontends.cpp.operators import declaration_name
                declaration = DeclaratorParser(parser.cursor, lambda: declaration_name(parser),
                                                parse_array_bound=lambda: parse_array_bound(parser, pattern),
                                                parse_functions=False).parse()
                parser._inert_attributes()
                if declaration.name.global_scope or len(declaration.name.parts) != 1:
                    unsupported(declaration.coord, 'qualified class template member declarators are not implemented')
                member = declaration.name.identifier
                if member.kind == 'OPERATOR_FUNCTION_ID' and member.value not in ('operator[]', 'operator='):
                    unsupported(member.coord, 'only class-template subscript and copy-assignment declarations have owned operator semantics')
                if member.kind == 'OPERATOR_FUNCTION_ID' and parser._peek().value != '(':
                    code = 'cpp.invalid-subscript-operator' if member.value == 'operator[]' else 'cpp.invalid-assignment-operator'
                    raise CppDiagnostic(code, 'operator name must declare a function', member.coord)
                dtype = base
                for chunk in reversed(declaration.chunks):
                    if chunk.kind == 'array':
                        dtype = pattern_array_type(parser, dtype, chunk.bound, chunk.coord)
                        continue
                    if chunk.kind == 'lvalue-reference':
                        from pcc.frontends.cpp.references import lvalue_reference
                        dtype = lvalue_reference(dtype, chunk.coord)
                        continue
                    if chunk.kind != 'pointer':
                        unsupported(chunk.coord, 'class template array/reference/function members are not implemented')
                    if 'volatile' in chunk.qualifiers:
                        raise CppDiagnostic('cpp.unsupported.volatile', 'volatile members are not implemented', chunk.coord)
                    if isinstance(unqualified(dtype), ReferenceType):
                        raise CppDiagnostic('cpp.invalid-reference-type', 'a pointer cannot point to a reference', chunk.coord)
                    dtype = PointerType(dtype, restricted="__restrict" in chunk.qualifiers, coord=chunk.coord)
                    if 'const' in chunk.qualifiers:
                        dtype = qualify_const(dtype)
                if parser._peek().value == '(':
                    if contains_template_id_pattern(dtype):
                        unsupported(member.coord, 'dependent template-ids in member function signatures are not implemented')
                    if mutable:
                        raise CppDiagnostic('cpp.invalid-mutable', 'mutable applies only to data members', member.coord)
                    if prior_data:
                        unsupported(member.coord, 'mixed data/function declarator lists are not implemented')
                    parse_signature(parser, pattern, member, dtype, static=static, virtual=virtual)
                    method = True
                    break
                if virtual is not None:
                    raise CppDiagnostic('cpp.invalid-virtual', 'virtual applies only to member functions', virtual.coord)
                if static or parser._peek().value in ('=', '{', ':'):
                    unsupported(parser._peek().coord, 'class template static data, member initializers and bit-fields are not implemented')
                if member.value == name.value:
                    unsupported(member.coord, 'same-named class template data members are not implemented')
                if array_type(dtype) and dtype.bound is None:
                    raise CppDiagnostic('cpp.invalid-array-bound',
                                        'an array data member requires a bound', member.coord)
                if contains_function(dtype) or isinstance(unqualified(dtype), ReferenceType):
                    unsupported(member.coord, 'class template function/reference members are not implemented')
                if isinstance(unqualified(dtype), ClassType):
                    unsupported(member.coord, 'by-value class template subobjects are not implemented')
                if unqualified(dtype) == 'void':
                    raise CppDiagnostic('cpp.invalid-object-type', 'a data member cannot have type void', member.coord)
                from pcc.frontends.cpp.arrays import const_array_elements
                if mutable and const_array_elements(dtype):
                    raise CppDiagnostic('cpp.invalid-mutable', 'a mutable member cannot be const-qualified', member.coord)
                symbol = scope.declare(Symbol(member.value, 'member', member.coord, dtype=dtype))
                symbol.class_owner, symbol.access, symbol.mutable = pattern.injected, access, mutable
                pattern.member_symbols.append(symbol)
                members.append((symbol.name, dtype, member.coord, access, mutable))
                prior_data = True
                if not parser._accept(','):
                    break
            if not method:
                parser._expect(';')
        parser._expect(';')
    finally:
        parser.scope = parameter_scope
    # Resolved nondependent type identities are stored now, not looked up again
    # in the specialization's use-site namespace. Renamed redeclaration
    # parameters still substitute by their stable mixed-list ordinal.
    pattern.members = tuple(members)
    if partial:
        # The existing empty-base owner proves offset zero and requires no
        # constructor/destructor actions. Admit just one completed, trivial
        # concrete template-id base, or a dependent one that instantiate_base
        # checks per specialization; other partial storage/lifetime shapes
        # retain the original explicit capability diagnostic.
        if pattern.base is not None:
            from pcc.frontends.cpp.classes import trivial_special_members
            from pcc.frontends.cpp.inheritance import is_empty_class
            base_type = pattern.base.dtype
            if not getattr(base_type, 'cpp_template_id_pattern', False) and (
                    getattr(base_type, 'template_origin', None) is None
                    or not is_empty_class(base_type) or not trivial_special_members(base_type)):
                unsupported(name.coord, 'partial class template base requires a trivial empty template specialization')
        if pattern.members or pattern.methods or pattern.nested_classes:
            unsupported(name.coord, 'partial class templates with object storage or lifetime are not implemented')
        previous.dtype.partial_patterns.append(pattern)
    pattern.class_key = keyword.value
    from pcc.frontends.cpp.class_template_members import bind_patterns
    bind_patterns(parser, pattern)
    if not partial:
        from pcc.frontends.cpp.sema import declaration_serial
        pattern.member_tokens = tuple(parser.cursor.tokens[start:parser.cursor.position - 1])
        pattern.definition_serial = declaration_serial()


def parse_alias_pattern(parser, owner, access):
    keyword = parser._expect('using')
    name = parser._identifier()
    if name.value == owner.name or name.value in owner.member_scope.names or any(p.name == name.value for p in owner.parameters):
        raise CppDiagnostic('cpp.redeclaration', 'duplicate or shadowing class template alias', name.coord)
    parser._expect('=')
    previous = getattr(parser, 'class_template_member_alias', False)
    parser.class_template_member_alias = owner
    try:
        dtype = parser._abstract_pointer_type(member_declaration_type(parser, member_types=True))
    finally:
        parser.class_template_member_alias = previous
    if getattr(dtype, 'cpp_template_id_pattern', False):
        unsupported(keyword.coord, 'dependent template-id aliases require a separate qualified substitution owner')
    parser._expect(';')
    symbol = owner.member_scope.declare(Symbol(name.value, 'type', name.coord, dtype=dtype))
    symbol.class_owner, symbol.access = owner.injected, access
    owner.aliases.append(symbol)


class DependentIntegralArgumentPattern:
    cpp_dependent_type = True
    cpp_dependent_integral_argument = True

    def __init__(self, expression, destination, coord):
        self.expression, self.destination, self.coord = expression, destination, coord


class TemplateIdPattern:
    """A class template-id retaining dependent argument declaration identities.

    N4659 [temp.dep.type]/9: the simple-template-id is a dependent type. Each
    enclosing specialization substitutes the arguments and names the ordinary
    shared specialization (instance identity stays with InstanceRegistry).
    """
    cpp_dependent_type = True
    cpp_template_id_pattern = True

    def __init__(self, symbol, arguments, coord):
        self.symbol, self.arguments, self.coord = symbol, arguments, coord
        self.name = symbol.dtype.name

    def __str__(self):
        return self.name + '<...>'


class OmittedDefault:
    """The default argument that a dependent template-id omits.

    [temp.arg]/8: it depends on the arguments before it, so each substitution
    evaluates it. In deduction it is a non-deduced context.
    """
    cpp_dependent_type = True
    cpp_omitted_default = True

    def __init__(self, parser, pattern, index, coord):
        self.parser, self.pattern, self.index, self.coord = parser, pattern, index, coord

    def value(self, arguments):
        """The default after these nondependent arguments."""
        return omitted_default(self.parser, self.pattern, self.index, arguments)

    def private_name(self):
        return 'pcc_default'


def omitted_default(parser, pattern, index, bindings):
    parameter = pattern.parameters[index]
    if parameter.retained_default is not None:
        from pcc.frontends.cpp.template_defaults import bind
        return bind(parser, parameter, bindings, pattern.coord)
    if parameter.default_value is not None:
        return parameter.default_value
    default = substitute(parameter.default_type, bindings,
                         lambda symbol, args, at: specialization(parser, symbol, args, at))
    if dependent(default):
        unsupported(pattern.coord, 'class template default remains dependent after substitution')
    return default


def _dependent_default(parser, pattern, index, bindings):
    """[temp.arg]/8 for a template-id of a signature whose earlier arguments are dependent."""
    from pcc.frontends.cpp.templates import _innermost
    parameter = pattern.parameters[index]
    if parameter.retained_default is None:
        if parameter.default_value is not None:
            return parameter.default_value
        if isinstance(_innermost(parameter.default_type), TypeParameter) or not dependent(parameter.default_type):
            return substitute(parameter.default_type, bindings)
    return OmittedDefault(parser, pattern, index, pattern.coord)


def bind_arguments(parser, pattern, allow_dependent=False, allow_function_patterns=False,
                   allow_default_patterns=False, *, partial_pattern=False):
    alias_owner = getattr(parser, 'class_template_member_alias', False)
    previous_function = parser.template_function
    if alias_owner:
        parser.template_function = alias_owner
    try:
        explicit = parser._explicit_template_arguments(
            allow_class_types=True, partial_pattern=partial_pattern, class_argument=True,
            class_parameters=pattern.parameters, type_pack=pattern.variadic and pattern.pack_type is None,
            value_pack=pattern.variadic and pattern.pack_type is not None,
        )
    finally:
        parser.template_function = previous_function
    if pattern.variadic:
        from pcc.frontends.cpp.variadic_templates import bind_arguments as bind_pack
        return bind_pack(pattern, explicit, lambda parameters, given: _bind_explicit(
            parser, pattern, parameters, given, alias_owner, allow_dependent, allow_function_patterns,
            allow_default_patterns))
    return _bind_explicit(parser, pattern, pattern.parameters, explicit, alias_owner, allow_dependent,
                          allow_function_patterns, allow_default_patterns)


def _bind_explicit(parser, pattern, parameters, explicit, alias_owner, allow_dependent, allow_function_patterns,
                   allow_default_patterns):
    if (len(explicit) > len(parameters)
            or not all(map(has_default, parameters[len(explicit):]))):
        raise CppDiagnostic('cpp.template-argument-count', 'class template argument count differs from its parameter list', pattern.coord)
    from pcc.frontends.cpp.parameter_packs import PackExpansion
    bindings = []

    def destination_type(parameter):
        # The type of a pack's elements is already that of this specialization.
        return substitute(parameter.dtype, bindings) if parameters is pattern.parameters else parameter.dtype

    for parameter, argument in zip(parameters, explicit):
        if isinstance(parameter, TypeParameter):
            if argument.kind != 'type':
                raise CppDiagnostic('cpp.template-argument-kind', 'class template parameter requires a type argument', argument.coord)
            dtype = argument.value
            if (isinstance(unqualified(dtype), InjectedClassPattern)
                    or isinstance(unqualified(dtype), TypeParameter) and not (allow_function_patterns or allow_default_patterns) or (
                    dependent(dtype) and not (allow_dependent or allow_function_patterns))):
                unsupported(argument.coord, 'dependent class template-ids are not implemented')
            bindings.append(dtype)
        else:
            if argument.kind != 'value':
                raise CppDiagnostic('cpp.template-argument-kind', 'class template parameter requires a value argument', argument.coord)
            if getattr(argument.value, 'cpp_retained_argument', False):
                argument.value.destination = parameter.dtype
                bindings.append(PackExpansion(argument.value) if argument.expansion else argument.value)
                continue
            if allow_function_patterns and value_dependent(argument.value):
                node = argument.value.node
                # Retain the declaration identity rather than source tokens.
                # Expressions such as N+1 need a typed expression substitution
                # owner and are not interchangeable with the parameter N.
                if not (isinstance(node, Pattern) and node.kind == 'template-value'
                        and isinstance(node.value, ValueParameter)):
                    destination = destination_type(parameter)
                    if (alias_owner and isinstance(node, Pattern)
                            and node.kind in ('sizeof', 'dependent-qualified-value', 'type-query')
                            and not dependent(destination) and parser.types.integral(destination)):
                        bindings.append(DependentIntegralArgumentPattern(argument.value, destination, argument.coord))
                        continue
                    unsupported(argument.coord, 'dependent class template arguments require a directly named integral parameter')
                destination = destination_type(parameter)
                source = node.value.dtype
                if type_key(destination) != type_key(source):
                    unsupported(argument.coord, 'dependent integral template argument conversion requires a separate substitution owner')
                bindings.append(PackExpansion(node.value) if argument.expansion else node.value)
                continue
            dtype = destination_type(parameter)
            if value_dependent(argument.value) or dependent(dtype):
                unsupported(argument.coord, 'value-dependent class template arguments are not implemented')
            bindings.append(convert_integral_argument(argument.value, dtype, parser.types, argument.coord))
    for index, parameter in enumerate(parameters[len(explicit):], len(explicit)):
        if any(isinstance(binding, ValueParameter) or dependent(binding)
               for binding in bindings if not isinstance(binding, IntegralArgument)):
            if allow_function_patterns and not alias_owner and not pattern.variadic and parameters is pattern.parameters:
                bindings.append(_dependent_default(parser, pattern, index, bindings))
                continue
            raise CppDiagnostic('cpp.unsupported.template-default-arguments',
                                'omitted defaults on a dependent template-id are not implemented', pattern.coord)
        bindings.append(omitted_default(parser, pattern, pattern.parameters.index(parameter), bindings))
    return tuple(bindings)


def specialize(parser, symbol, coord):
    pattern = symbol.dtype
    member_declaration = getattr(parser, 'class_template_member_declaration', False)
    function_patterns = (getattr(parser, 'function_template_type_patterns', False)
                         or getattr(parser, 'class_template_member_alias', False)
                         or parser.partial_template_patterns)
    default_patterns = getattr(parser, 'class_template_default_pattern', False)
    if parser.parsing_template and not (member_declaration or function_patterns or default_patterns):
        unsupported(coord, 'dependent/nested template-id member type patterns are not implemented')
    if parser._peek().value != '<':
        unsupported(coord, 'class template argument deduction is not implemented')
    arguments = bind_arguments(parser, pattern, allow_dependent=member_declaration or default_patterns,
                               allow_function_patterns=function_patterns,
                               allow_default_patterns=default_patterns)
    if any(isinstance(argument, ValueParameter) or dependent(argument)
           for argument in arguments if not isinstance(argument, IntegralArgument)):
        return TemplateIdPattern(symbol, arguments, coord)
    return specialization(parser, symbol, arguments, coord)


def specialization(parser, symbol, arguments, coord):
    """The shared specialization of `symbol` for bound, nondependent arguments."""
    pattern = symbol.dtype
    key = (symbol, arguments)
    entry = parser.instance_registry.get(key)
    if entry is not None:
        return entry.value
    from pcc.frontends.cpp.class_template_partials import select
    selected, selected_arguments = select(pattern, arguments, coord)
    from pcc.frontends.cpp.class_template_members import has_tu_local_type
    dtype = ClassType(pattern.name, pattern.qualified_name, coord,
                      internal_linkage=pattern.scope.internal_linkage or has_tu_local_type(arguments),
                      declaration_scope=pattern.scope)
    dtype.template_origin, dtype.template_arguments = symbol, arguments
    # The ABI encoding is deterministic across TUs and preserves nominal and
    # integral-argument type identity; it is not a source spelling cache key.
    from pcc.frontends.cpp.types import _mangle_type
    dtype.c_tag = '__pcc_cpp_class_template_' + _mangle_type(dtype, [])
    dtype.layout_state, dtype.layout_pattern = 'incomplete', selected
    dtype.layout_failure = None
    dtype.complete_layout = lambda at: complete_layout(parser, dtype, selected, selected_arguments, at)
    parser.instance_registry.request(key, dtype, selected)
    return dtype


def substitute_member(dtype, arguments, instance, coord, parser=None):
    if isinstance(dtype, (TypeParameter, ValueParameter)):
        return arguments[dtype.index]
    if getattr(dtype, 'cpp_dependent_integral_argument', False):
        if parser is None:
            unsupported(coord, 'dependent integral alias arguments require a typed instantiation context')
        expression = parser._instantiate_expression(dtype.expression, arguments, {})
        return convert_integral_argument(expression, dtype.destination, parser.types, dtype.coord)
    if getattr(dtype, 'cpp_template_member_type_pattern', False):
        if parser is None:
            unsupported(coord, 'qualified dependent type aliases require a typed instantiation context')
        owner = substitute_member(dtype.owner, arguments, instance, coord, parser)
        from pcc.frontends.cpp.template_id_members import select_member_type
        return select_member_type(owner, dtype.name, dtype.scope, dtype.coord)
    if getattr(dtype, 'cpp_enum_pattern', False):
        return instance.definition.template_enums[dtype]
    if getattr(dtype, 'cpp_nested_class_pattern', False):
        return instance.definition.template_nested[dtype]
    if getattr(dtype, 'cpp_template_id_pattern', False):
        if parser is None:
            unsupported(coord, 'dependent template-ids require a typed instantiation context')
        arguments_now = tuple(argument if isinstance(argument, IntegralArgument)
                              else substitute_member(argument, arguments, instance, coord, parser)
                              for argument in dtype.arguments)
        return specialization(parser, dtype.symbol, arguments_now, coord)
    if isinstance(dtype, InjectedClassPattern):
        return instance
    if isinstance(dtype, ConstType):
        return qualify_const(substitute_member(dtype.base, arguments, instance, coord, parser))
    if isinstance(dtype, VolatileType):
        return qualify_volatile(substitute_member(dtype.base, arguments, instance, coord, parser))
    if isinstance(dtype, ReferenceType):
        from pcc.frontends.cpp.references import substitute_reference
        return substitute_reference(
            dtype, substitute_member(dtype.referent, arguments, instance, coord, parser), coord,
        )
    if isinstance(dtype, PointerType):
        pointee = substitute_member(dtype.pointee, arguments, instance, coord, parser)
        if isinstance(unqualified(pointee), ReferenceType):
            raise CppDiagnostic('cpp.invalid-reference-type', 'substitution cannot form a pointer to a reference', coord)
        return PointerType(pointee, restricted=dtype.restricted, coord=coord)
    if isinstance(dtype, ArrayType):
        from pcc.frontends.cpp.arrays import check_array_element, make_array_type
        element = substitute_member(dtype.element, arguments, instance, coord, parser)
        # Elements of a member class need no lifetime actions when every
        # special member is trivial (classes.trivial_special_members).
        allow_class = trivial_pattern_element(element)
        check_array_element(element, coord, allow_class)
        if isinstance(dtype.bound, ArrayBoundPattern):
            if parser is None:
                raise CppDiagnostic('cpp.unsupported.array-templates',
                                    'dependent array bounds require a typed instantiation context', dtype.bound.coord)
            # Instantiation consumes the retained expression and bindings,
            # never tokens or use-site lookup. The ordinary bound owner checks
            # positivity, target size_t representation and constant proof.
            expression = parser._instantiate_expression(dtype.bound.expression, arguments, {})
            return make_array_type(element, expression, parser.types, dtype.bound.coord, allow_class)
        return ArrayType(element, dtype.bound)
    return dtype


def complete_layout(parser, dtype, pattern, arguments, coord):
    if dtype.layout_state == 'complete':
        return
    if dtype.layout_state == 'failed':
        raise dtype.layout_failure
    if dtype.layout_state == 'in-progress':
        raise CppDiagnostic('cpp.incomplete-class', 'recursive by-value class template layout', coord)
    if pattern.members is None:
        raise CppDiagnostic('cpp.incomplete-class', 'class template definition is unavailable', coord)
    dtype.layout_state = 'in-progress'
    outermost, parser.completing_class = not parser.completing_class, True
    previous_specialization = getattr(parser, 'template_specialization', None)
    from pcc.frontends.cpp.constant_calls import resume, suspend
    evaluation = suspend(parser)
    try:
        from pcc.frontends.cpp.retained_class_templates import binds_tokens, instantiate
        if binds_tokens(pattern, arguments):
            instantiate(parser, dtype, pattern, arguments, coord)
            dtype.layout_state = 'complete'
            return
        definition = ClassDefinition(dtype, pattern.scope, pattern.class_key)
        # A nondependent base specifier is shared by every specialization.
        definition.base = pattern.base
        if pattern.base is not None and dependent(pattern.base.dtype):
            from pcc.frontends.cpp.inheritance import instantiate_base
            definition.base = instantiate_base(parser, pattern.base, arguments, dtype)
        definition.layout_types = parser.types
        # Member-enumerator Patterns (in enumerators and array bounds) name
        # this specialization's enumerators.
        parser.template_specialization = dtype
        from pcc.frontends.cpp.class_template_static_constants import declare_constants
        declare_constants(parser, pattern, definition, arguments)
        from pcc.frontends.cpp.class_template_enums import instantiate_enums
        instantiate_enums(parser, pattern, definition, arguments)
        instantiate_nested_classes(parser, pattern, definition, dtype, arguments)
        for alias in pattern.aliases:
            value = substitute_member(alias.dtype, arguments, dtype, alias.coord, parser)
            if dependent(value):
                unsupported(alias.coord, 'class template member alias remains dependent after substitution')
            symbol = Symbol(alias.name, 'type', alias.coord, dtype=value)
            symbol.class_owner, symbol.access = dtype, alias.access
            definition.scope.declare(symbol)
        for name, member_type, at, access, mutable in pattern.members:
            template_id_member = getattr(unqualified(member_type), 'cpp_template_id_pattern', False) or array_type(
                unqualified(member_type)) and contains_template_id_pattern(member_type)
            member_type = substitute_member(member_type, arguments, dtype, at, parser)
            plain = unqualified(member_type)
            if isinstance(plain, ReferenceType) or contains_function(member_type):
                unsupported(at, 'substituted reference/function members are not implemented')
            if is_enum_type(plain) and not plain.complete:
                raise CppDiagnostic('cpp.incomplete-enum', 'a member requires a complete enum type', at)
            if not (isinstance(plain, PointerType) or isinstance(plain, ClassType) or array_type(plain) or is_enum_type(plain)
                    or isinstance(plain, str) and (plain == 'nullptr' or parser.types.arithmetic_operand(plain))):
                raise CppDiagnostic('cpp.invalid-object-type', 'class template member does not have an object type', at)
            if isinstance(plain, ClassType) and plain is not dtype and not template_id_member and not (
                    getattr(plain, 'enclosing_class', None) is dtype and trivial_pattern_element(plain)):
                # A member class of this specialization whose special members
                # are all trivial needs no construction or destruction.
                unsupported(at, 'by-value class template subobjects are not implemented')
            definition.set_access(access)
            definition.add_member(Symbol(name, 'member', at, dtype=member_type), mutable)
        from pcc.frontends.cpp.class_template_members import declare_instances
        before = len(parser.class_template_declarations)
        declare_instances(parser, pattern, definition, arguments)
        definition.finish()
        if any(array_type(member.dtype) for member in definition.members):
            from pcc.frontends.cpp.size_queries import sizeof_type
            sizeof_type(dtype, parser.types, coord)
        tables = []
        if definition.polymorphic:
            # After every member declaration of this specialization: its own
            # table holds each final overrider, so each is ODR-used.
            from pcc.frontends.cpp.virtual_functions import complete_class
            tables = complete_class(parser, definition, synthesize_constructors=False)
            from pcc.frontends.cpp.class_template_members import request_table_bodies
            request_table_bodies(parser, definition)
        dtype.layout_state = 'complete'
        parser.class_template_declarations.insert(before, definition.c_declaration(parser._scalar_type))
        parser.class_template_declarations.extend(tables)
    except BaseException as error:
        if dtype.definition is not None:
            dtype.definition.complete = False
        dtype.layout_failure, dtype.layout_state = error, 'failed'
        if outermost and isinstance(error, RecursionError):
            # [implimits]: a class can name ever new specializations. The parser uses the host stack.
            raise CppDiagnostic('cpp.unsupported.instantiation-depth',
                                'class template specializations are nested too deeply', coord) from error
        raise
    finally:
        if outermost:
            parser.completing_class = False
        parser.template_specialization = previous_specialization
        resume(parser, evaluation)


def emit_instance(parser, entry):
    dtype = entry.value
    if dtype.layout_state == 'incomplete':
        parser.class_template_declarations.append(c_ast.Decl(
            None, [], [], [], c_ast.Struct(dtype.c_tag, None, dtype.coord), None, None, dtype.coord))
    elif dtype.layout_state == 'failed':
        raise dtype.layout_failure
    return None
