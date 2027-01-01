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
import sys

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import ClassType
from pcc.frontends.cpp.declarators import DeclaratorParser
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.template_defaults import check_defaults, has_default, merge_defaults
from pcc.frontends.cpp.templates import (
    VALUE_ARGUMENTS, ArrayBoundPattern, Pattern, TemplateParameter, TypeParameter, ValueParameter,
    convert_integral_argument, dependent, parameter_kind, substitute, type_key, value_dependent,
)
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, PointerType, ReferenceType, Substitutions, VolatileType, array_type,
    contains_function, qualify_const, qualify_volatile, unqualified,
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
        self.bases = ()
        self.is_union = owner.class_key == 'union'


class ClassTemplatePattern:
    def __init__(self, name, parameters, scope, class_key, coord):
        self.name, self.parameters, self.scope = name, parameters, scope
        self.class_key, self.coord = class_key, coord
        self.qualified_name = scope.namespace_path() + (name,)
        self.enclosing_class = None  # The class of a member template.
        # The parameters with the names that the definition gives them ([temp.param]/6).
        self.body_parameters = parameters
        self.partial_patterns = []
        # A trailing parameter pack: of types, or of constants of `pack_type`.
        self.variadic, self.pack_name, self.pack_type = False, None, None
        self.expansions = {}  # The definition for each number of elements.
        self.pack_elements = frozenset()  # The parameters of a partial specialization that a pack stands for.
        self.pack_body_error = None
        self.constant_redeclarations = []
        self.alignment = ()  # The tokens of `alignas(...)` before the name.
        self.pack_limit = 0  # Of `#pragma pack`, at the definition.
        # The members that are defined after the class, and the complete specializations.
        self.outside_definitions, self.instantiations = [], []
        self.full_specialization = False
        # The deduction guides, and the tokens `template <...>` of the declarations (deduction_guides.py).
        self.guides, self.headers = [], []
        self.clear_definition()

    def clear_definition(self):
        """Forget the typed members, as before the definition."""
        self.members = None
        self.injected = InjectedClassPattern(self)
        self.member_scope = None
        self.member_symbols = []
        self.methods = []
        self.enums = []
        self.constructors = Symbol(self.name, 'function', self.coord)
        self.method_definition = None
        self.bases = ()
        self.nested_classes = []
        self.aliases = []
        self.static_constants = []
        # The tokens of a class body that each specialization binds.
        self.retained_body, self.definition_serial = None, 0
        # Those of a class whose definition was checked with typed members (parse_declaration).
        self.member_tokens = None
        self.constructor_guides = {}  # Its deduction candidates without (False) and with (True) its definition.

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
    if isinstance(dtype, (ValueParameter, *VALUE_ARGUMENTS, Pattern, InjectedClassPattern)):
        unsupported(coord, 'unsupported class template type default')
    if isinstance(dtype, ArrayType):
        return validate_type_default(dtype.element, index, coord)
    if isinstance(dtype, (ConstType, VolatileType)):
        validate_type_default(dtype.base, index, coord)
    elif isinstance(dtype, PointerType):
        validate_type_default(dtype.pointee, index, coord)
    elif isinstance(dtype, ReferenceType):
        validate_type_default(dtype.referent, index, coord)
    elif getattr(dtype, 'cpp_pack_expansion', False):
        _validate_default_argument(dtype.pattern, index, coord)
    elif getattr(dtype, 'cpp_template_id_pattern', False):
        for argument in dtype.arguments:
            _validate_default_argument(argument, index, coord)
    elif getattr(dtype, 'cpp_template_member_type_pattern', False):
        validate_type_default(dtype.owner, index, coord)
    elif dependent(dtype):
        unsupported(coord, 'unsupported dependent class template type default')


def _validate_default_argument(argument, index, coord):
    """An argument of a template-id in a default, which can also be a value."""
    if isinstance(argument, ValueParameter):
        if argument.index >= index:
            raise CppDiagnostic('cpp.invalid-template-default',
                                'class template default refers to itself or a later parameter', coord)
    elif not isinstance(argument, VALUE_ARGUMENTS) and not getattr(argument, 'cpp_retained_argument', False):
        validate_type_default(argument, index, coord)


def parameter_key(parameters):
    return tuple(map(parameter_kind, parameters))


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


def named_template(parser, scope, path):
    """The class template that the qualified name of a declaration in `scope` names ([temp.expl.spec]/2)."""
    from pcc.frontends.cpp.explicit_specializations import check_scope
    from pcc.frontends.cpp.sema import Scope
    lookup = Scope(scope)
    lookup.deferred_member_access = []  # [class.access]/6, [temp.expl.spec]/12: the declaration can name a private member.
    symbol = lookup.resolve_name(path)
    if symbol is None or symbol.kind != 'class-template':
        unsupported(path.coord, 'a qualified class template name must name a declared template')
    check_scope(scope, path, symbol)
    return symbol


def declare_template(parent, name, pattern, member_definition):
    """The new name of a class template, a member of the class whose definition is `member_definition`."""
    symbol = parent.declare(Symbol(name.value, 'class-template', name.coord, dtype=pattern))
    if member_definition is not None:
        owner = member_definition.dtype
        symbol.class_owner, symbol.access = owner, member_definition.access
        pattern.enclosing_class, pattern.qualified_name = owner, owner.qualified_name + (name.value,)
    return symbol


def check_class_key(pattern, keyword, name):
    """[dcl.type.elab]/3: each declaration of a union says `union`."""
    if (pattern.class_key == 'union') != (keyword == 'union'):
        raise CppDiagnostic('cpp.class-key-mismatch',
                            "'" + name.value + "' was declared with a different class-key", name.coord)


def check_member_name(name, member_definition):
    if member_definition is not None and name.value == member_definition.dtype.name:
        raise CppDiagnostic('cpp.class-name-member',
                            'a member class template cannot have its enclosing class name', name.coord)


def definition_serial(pattern):
    """What a definition at the cursor sees of the namespaces.

    A member template of a specialization is declared with the specialization.
    It sees what the enclosing template saw.
    """
    from pcc.frontends.cpp.sema import declaration_serial
    instantiation = getattr(pattern.enclosing_class, 'instantiation', None)
    return declaration_serial() if instantiation is None else instantiation.pattern.definition_serial


def parse_declaration(parser, parameters, parent, *, explicit=False, member_definition=None):
    from pcc.frontends.cpp.declarators import parse_qualified_name
    header = parser.cursor.tokens[parser.template_header_start:parser.cursor.position]
    keyword = parser.cursor.take()
    start, tokens = parser.cursor.position, parser.cursor.tokens
    while parser._peek().value == 'alignas' and tokens[parser.cursor.position + 1].value == '(':
        from pcc.frontends.cpp.parameter_packs import balanced_end
        parser.cursor.position = balanced_end(tokens, parser.cursor.position + 1)
    alignment = tokens[start:parser.cursor.position]
    path = parse_qualified_name(parser.cursor, parser._identifier, reject_template_ids=False)
    name, namespace = path.identifier, parent
    if path.global_scope or len(path.parts) > 1 or parser._peek().value == '<' and name.value not in parent.names:
        namespace = named_template(parser, parent, path).owner
    if any(parameter.name == name.value for parameter in parameters):
        raise CppDiagnostic('cpp.template-parameter-shadowing', 'a template parameter cannot have the template name', name.coord)
    if parent.kind != 'namespace' and member_definition is None:
        unsupported(keyword.coord, 'this declaration of a class template in a class or block is not implemented')
    check_member_name(name, member_definition)
    previous = namespace.names.get(name.value)
    partial = parser._peek().value == '<'
    packs, parser.partial_variant = parser.partial_variant, None
    if explicit and not partial:
        unsupported(name.coord, 'explicit class specialization requires a complete template-id')
    if partial:
        from pcc.frontends.cpp.class_template_partials import parse_partial
        pattern = parse_partial(parser, previous, parameters, namespace, keyword, name, packs)
    elif previous is None:
        check_defaults(parameters)
        pattern = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
        previous = declare_template(parent, name, pattern, member_definition)
    elif previous.kind != 'class-template':
        raise CppDiagnostic('cpp.redeclaration', 'class template conflicts with another declaration', name.coord)
    else:
        if previous.owner is not namespace:
            unsupported(name.coord, 'an imported class template cannot be redeclared in another namespace')
        pattern = previous.dtype
        check_class_key(pattern, keyword.value, name)
        if parameter_key(pattern.parameters) != parameter_key(parameters):
            raise CppDiagnostic('cpp.redeclaration', 'class template parameter lists differ', name.coord)
        merge_defaults(pattern.parameters, parameters)
    if pattern.variadic:
        raise CppDiagnostic('cpp.redeclaration', 'class template parameter lists differ', name.coord)
    if not partial:
        pattern.headers.append(header)
    if namespace is not parent:
        # [basic.lookup.unqual]/7: the definition sees the namespace of the template. Its arguments did not.
        parser.scope.parent = namespace
    if parser._accept(';'):
        if partial and pattern.members is None:  # [temp.class.spec]/1: the classes that it matches stay incomplete.
            from pcc.frontends.cpp.class_template_partials import declared
            declared(parser, previous, pattern, name.coord)
        return
    if pattern.members is not None:
        raise CppDiagnostic('cpp.class-redefinition', 'class template is already defined', name.coord)
    pattern.class_key, pattern.body_parameters, pattern.alignment = keyword.value, parameters, alignment
    pattern.pack_limit = keyword.pack_limit
    from pcc.frontends.cpp.retained_class_templates import belongs, retain
    if packs is not None or belongs(parser, pattern, partial):
        retain(parser, pattern, previous)
        return
    start, halved = parser.cursor.position, parser.cursor.halved
    try:
        _parse_members(parser, pattern, previous, keyword, name, partial)
    except CppDiagnostic as error:
        if not error.code.startswith('cpp.unsupported'):
            raise
        # The definition uses a form that has no typed member. Each
        # specialization binds the tokens anyway.
        parser.cursor.position, parser.cursor.halved = start, halved
        pattern.clear_definition()
        retain(parser, pattern, previous)


def _parse_members(parser, pattern, previous, keyword, name, partial):
    """Check the definition ahead with typed members, which are no part of a specialization."""
    start = parser.cursor.position
    bases = ()
    if parser._peek().value == ':':
        # [temp.dep]/3: a nondependent base is bound at the definition.
        from pcc.frontends.cpp.inheritance import parse_base_clause
        bases = parse_base_clause(parser, keyword.value, pattern.injected)
    pattern.bases = pattern.injected.bases = bases
    parser._expect('{')
    parameter_scope = parser.scope
    scope = Scope(parameter_scope, kind='class', name=name.value)
    scope.declare(Symbol(name.value, 'type', name.coord, dtype=pattern.injected))
    parser.scope = scope
    scope.class_type = pattern.injected
    pattern.member_scope = scope
    from pcc.frontends.cpp.class_template_members import PatternDefinition
    pattern.method_definition = PatternDefinition(pattern)
    pattern.method_definition.bases = bases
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
        # concrete template-id base; other partial storage/lifetime shapes
        # retain the original explicit capability diagnostic.
        if pattern.bases:
            from pcc.frontends.cpp.classes import trivial_special_members
            from pcc.frontends.cpp.inheritance import is_empty_class
            base_type = pattern.bases[0].dtype
            if not getattr(base_type, 'cpp_template_id_pattern', False) and (
                    getattr(base_type, 'template_origin', None) is None
                    or not is_empty_class(base_type) or not trivial_special_members(base_type)):
                unsupported(name.coord, 'partial class template base requires a trivial empty template specialization')
        if pattern.members or pattern.methods or pattern.nested_classes:
            unsupported(name.coord, 'partial class templates with object storage or lifetime are not implemented')
        from pcc.frontends.cpp.class_template_partials import declared
        declared(parser, previous, pattern, name.coord)
    pattern.class_key = keyword.value
    from pcc.frontends.cpp.class_template_members import bind_patterns
    bind_patterns(parser, pattern)
    pattern.member_tokens = tuple(parser.cursor.tokens[start:parser.cursor.position - 1])
    pattern.definition_serial = definition_serial(pattern)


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
    previous_function, name = parser.template_function, parser.cursor.tokens[parser.cursor.position - 1]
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
    if parser.retained_parameters is not None and parser.retained_parameters.template_names:
        from pcc.frontends.cpp.template_template_parameters import check_use
        check_use(parser, name, explicit)
    if pattern.variadic:
        from pcc.frontends.cpp.variadic_templates import bind_arguments as bind_pack
        return bind_pack(pattern, explicit, lambda parameters, given: _bind_explicit(
            parser, pattern, parameters, given, alias_owner, allow_dependent, allow_function_patterns,
            allow_default_patterns))
    return _bind_explicit(parser, pattern, pattern.parameters, explicit, alias_owner, allow_dependent,
                          allow_function_patterns, allow_default_patterns)


def _bind_explicit(parser, pattern, parameters, explicit, alias_owner, allow_dependent, allow_function_patterns,
                   allow_default_patterns):
    # In the declaration of a function template with a pack, `A<T...>` can name any number of the parameters.
    expands = not pattern.variadic and any([getattr(argument, 'expansion', False) for argument in explicit])
    if (len(explicit) > len(parameters)
            or not expands and not all(map(has_default, parameters[len(explicit):]))):
        raise CppDiagnostic('cpp.template-argument-count', 'class template argument count differs from its parameter list', pattern.coord)
    from pcc.frontends.cpp.function_arguments import converted_argument, dependent_parameter
    from pcc.frontends.cpp.parameter_packs import PackExpansion
    from pcc.frontends.cpp.retained_templates import bind_type
    bindings = []

    def destination_type(parameter):
        # The type of a pack's elements is already that of this specialization.
        if (dependent(parameter.dtype) if parameters is pattern.parameters else dependent_parameter(parameter)) and not any(
                isinstance(binding, ValueParameter) or dependent(binding)
                for binding in bindings if not isinstance(binding, VALUE_ARGUMENTS)):
            return bind_type(parser, parameter.dtype, bindings)
        from pcc.frontends.cpp.templates import dependent_template_id
        return (substitute(parameter.dtype, bindings, dependent_template_id) if parameters is pattern.parameters
                else parameter.dtype)

    for parameter, argument in zip(parameters, explicit):
        if isinstance(parameter, TemplateParameter):
            from pcc.frontends.cpp.template_template_parameters import bind_argument
            given = bind_argument(parameter, argument)
            if dependent(given) and not (allow_dependent or allow_function_patterns or allow_default_patterns):
                unsupported(argument.coord, 'dependent class template-ids are not implemented')
            bindings.append(given)
        elif isinstance(parameter, TypeParameter):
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
                from pcc.frontends.cpp.placeholder_parameters import placeholder
                if (type_key(destination) != type_key(source) and placeholder(destination) is None
                        and placeholder(source) is None):
                    if parser.partial_template_patterns and not argument.expansion and (
                            dependent(destination) or dependent(source)):
                        bindings.append(node.value)  # [temp.deduct.type]/17: the match compares the types.
                        continue
                    if dependent(destination) or dependent(source) or argument.expansion or not (
                            parser.types.integral(destination) and parser.types.integral(source)):
                        unsupported(argument.coord, 'this conversion of a dependent template argument is not implemented')
                    from pcc.frontends.cpp.retained_types import ConvertedParameter
                    kept = ConvertedParameter(parser, node.value, argument.coord)
                    kept.destination = destination
                    bindings.append(kept)
                    continue
                bindings.append(PackExpansion(node.value) if argument.expansion else node.value)
                continue
            dtype = destination_type(parameter)
            from pcc.frontends.cpp.placeholder_parameters import placeholder
            if value_dependent(argument.value) or dependent(dtype) and placeholder(dtype) is None:
                unsupported(argument.coord, 'value-dependent class template arguments are not implemented')
            bindings.append(converted_argument(argument.value, dtype, parser.types, argument.coord))
    if expands:
        return tuple(bindings)
    for index, parameter in enumerate(parameters[len(explicit):], len(explicit)):
        if any(isinstance(binding, ValueParameter) or dependent(binding)
               for binding in bindings if not isinstance(binding, VALUE_ARGUMENTS)):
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
                               allow_default_patterns=default_patterns,
                               partial_pattern=bool(parser.partial_template_patterns and parser.partial_template_ids))
    if symbol.template_parameter is not None or any(
            isinstance(argument, ValueParameter) or dependent(argument)
            for argument in arguments if not isinstance(argument, VALUE_ARGUMENTS)):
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
    untested = parser.undefined_in_substitution
    selected, selected_arguments = select(pattern, arguments, coord)
    from pcc.frontends.cpp.class_template_members import has_tu_local_type
    dtype = ClassType(pattern.name, pattern.qualified_name, coord,
                      internal_linkage=pattern.scope.internal_linkage or has_tu_local_type(arguments),
                      declaration_scope=pattern.scope)
    dtype.is_union = pattern.class_key == 'union'
    dtype.template_origin, dtype.template_arguments = symbol, arguments
    if pattern.enclosing_class is not None:
        dtype.enclosing_class = pattern.enclosing_class
    # The ABI encoding is deterministic across TUs and preserves nominal and
    # integral-argument type identity; it is not a source spelling cache key.
    from pcc.frontends.cpp.types import _mangle_type
    dtype.c_tag = '__pcc_cpp_class_template_' + _mangle_type(dtype, Substitutions())
    dtype.layout_state, dtype.layout_pattern, dtype.layout_arguments = 'incomplete', selected, selected_arguments
    dtype.layout_failure = None
    dtype.complete_layout = lambda at: complete_layout(parser, dtype, dtype.selected_pattern(), dtype.layout_arguments, at)
    if parser.undefined_in_substitution != untested:
        def select_layout():
            dtype.layout_pattern, dtype.layout_arguments = select(pattern, arguments, coord)
        dtype.select_layout = select_layout
    parser.lowered.records.add(dtype)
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
        arguments_now = tuple(argument if isinstance(argument, VALUE_ARGUMENTS)
                              else substitute_member(argument, arguments, instance, coord, parser)
                              for argument in dtype.arguments)
        if dtype.symbol.template_parameter is not None:
            from pcc.frontends.cpp.template_template_parameters import selected, template_id
            return template_id(parser, selected(dtype.symbol, arguments), arguments_now, coord)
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
    from pcc.frontends.cpp.retained_class_templates import instantiate
    if pattern.pack_body_error is not None:
        raise pattern.pack_body_error
    if dtype.layout_state == 'incomplete' and pattern.members is None:
        raise CppDiagnostic('cpp.incomplete-class', 'class template definition is unavailable', coord)
    complete_with(parser, dtype, coord, lambda: instantiate(parser, dtype, pattern, arguments, coord))


# [implimits] recommends 1024 nested instantiations. The parser uses at most this number of host frames for one.
MAX_DEPTH, FRAMES = 1024, 160


def complete_with(parser, dtype, coord, define):
    """Complete a class that a template declares, once. `define` reads its definition."""
    if dtype.layout_state == 'complete':
        return
    if dtype.layout_state == 'failed':
        raise dtype.layout_failure
    if dtype.layout_state == 'in-progress':
        raise CppDiagnostic('cpp.incomplete-class', 'recursive by-value class template layout', coord)
    dtype.layout_state = 'in-progress'
    outermost, parser.completing_classes = not parser.completing_classes, parser.completing_classes + 1
    from pcc.frontends.cpp.constant_calls import resume, suspend
    evaluation = suspend(parser)
    if outermost:
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(limit + MAX_DEPTH * FRAMES)
    try:
        if parser.completing_classes > MAX_DEPTH:
            raise RecursionError
        define()
        dtype.layout_state = 'complete'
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
        parser.completing_classes -= 1
        if outermost:
            sys.setrecursionlimit(limit)
        resume(parser, evaluation)


def emit_instance(parser, entry):
    dtype = entry.value
    if dtype.layout_state == 'incomplete':
        parser.class_template_declarations.append(c_ast.Decl(
            None, [], [], [], c_ast.Struct(dtype.c_tag, None, dtype.coord), None, None, dtype.coord))
    elif dtype.layout_state == 'failed':
        raise dtype.layout_failure
    return None
