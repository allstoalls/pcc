"""Default member initializers: N4659 [class.mem], [class.base.init].

Original tokens are parsed after class completion, before leaving its declaration
point. Lowered receiver nodes retain identity; substitution is never by spelling.
No implicit constructor symbol, inline ownership or exception machinery is added.

A scalar member takes `= value` or a braced list, and an array a braced list. A
reference takes an object that is no temporary, and its value is the address.
The tree of a scalar is copied into each constructor. One that makes
class temporaries, and that of a class member, is bound for each constructor.
The bodies of a class template's members that the tree calls are requested by
the constructors that use it. In a specialization of a class template the first
use binds the initializer, and none without one ([temp.inst]/3).
"""
from copy import deepcopy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.anonymous_unions import default_variant, field as member_field, is_unnamed
from pcc.frontends.cpp.classes import element_class, is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.reference_members import reference
from pcc.frontends.cpp.types import PointerType, array_type, unqualified


def unsupported(coord):
    raise CppDiagnostic('cpp.unsupported.default-member-initializer-path',
                        'this initialization path does not yet consume default member initializers', coord)


def has_initializers(definition):
    return any(getattr(member, 'default_initializer_tokens', None) is not None
               or (element_class(member.dtype) is not None and has_initializers(element_class(member.dtype).definition))
               for member in definition.members) or any(
        [has_initializers(unqualified(specifier.dtype).definition) for specifier in definition.bases])


def collect(parser):
    """Retain an initializer, from its `=` or `{`; semantic parsing decides its grammar."""
    tokens, closings = [], []
    pairs = {'(': ')', '[': ']', '{': '}'}
    while closings or parser._peek().value != ';' and not _next_declarator(parser, tokens):
        token = parser.cursor.take()
        if token.kind == 'EOF':
            raise CppDiagnostic('cpp.invalid-default-member-initializer', 'unterminated initializer', token.coord)
        if token.value in pairs:
            closings.append(pairs[token.value])
        elif token.value in (')', ']', '}'):
            if not closings or closings.pop() != token.value:
                raise CppDiagnostic('cpp.invalid-default-member-initializer', 'unbalanced initializer', token.coord)
        tokens.append(token)
    return tuple(tokens)


def _next_declarator(parser, tokens):
    """Whether the comma ahead ends the initializer. In `= t<a, b>()` it separates template arguments."""
    if parser._peek().value != ',':
        return False
    if all(token.value != '<' for token in tokens):
        return True
    from pcc.frontends.cpp.template_defaults import opens_arguments
    opened, start = 0, parser.cursor.position - len(tokens)  # Lists of template arguments.
    for index, token in enumerate(tokens):
        if token.value == '<' and opens_arguments(parser, start + index):  # `a < b` compares unless a names a template.
            opened += 1
        elif token.value in ('>', '>>'):
            opened = max(0, opened - len(token.value))
    if opened:
        return False
    ahead, index = parser.cursor.tokens, parser.cursor.position + 1
    while ahead[index].value in ('*', '&', 'const'):
        index += 1
    return ahead[index].kind == 'ID' and ahead[index + 1].value in (',', ';', '=', '{', '[')


def bind(parser, definition):
    """Bind in completed class scope, not the scope of any consuming constructor."""
    owner = definition.dtype
    members = [default_variant(member) for member in definition.members
               if getattr(member, 'default_initializer_tokens', None) is not None]
    instantiation = getattr(owner, 'instantiation', None)
    if instantiation is not None and not instantiation.pattern.full_specialization:
        for member in members:
            member.awaited_initializer = lambda member=member: _instantiate(parser, definition, instantiation, member)
    elif members:
        _bind_members(parser, definition, members)


def _instantiate(parser, definition, instantiation, member):
    from pcc.frontends.cpp.outside_members import own_names
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    saved = enter(parser, member.default_initializer_tokens, definition.scope, instantiation.scope,
                  instantiation.pattern.definition_serial)
    try:
        with own_names(instantiation.scope):
            _bind_members(parser, definition, [member])
    finally:
        leave(parser, saved)


def _ready(member):
    """Bind the initializer of `member` if it is one that waits for its first use."""
    member = default_variant(member)
    awaited = getattr(member, 'awaited_initializer', None)
    if awaited is not None:
        member.awaited_initializer = None
        try:
            awaited()
        except CppDiagnostic:
            member.awaited_initializer = awaited  # The next use has the same error.
            raise


def _bind_members(parser, definition, members):
    from pcc.frontends.cpp.arrays import element_type
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    owner = definition.dtype
    previous = (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
                getattr(parser, 'default_initializer_receivers', None), parser.default_initializer_requests)
    context = Symbol('<default-member-initializer>', 'function', owner.coord, dtype='void')
    context.class_owner = owner
    context.method_static = context.method_const = False
    this = Symbol('this', 'value', owner.coord, dtype=PointerType(owner),
                  c_name=parser._local_projection_name('dmi_this'))
    try:
        parser.scope, parser.member_function, parser.this_symbol = definition.scope, context, this
        for member in members:
            tokens = member.default_initializer_tokens
            parser.cursor = TokenCursor(tokens + (CppToken('EOF', '', member.coord),))
            parser.default_initializer_receivers, parser.default_initializer_requests = [], []
            if is_class_type(element_type(member.dtype)) or array_type(member.dtype) and (
                    [token.value for token in tokens if token.value != '='] != ['{', '}']):
                _check_anew(parser, member)
                continue
            try:
                _bind_shared(parser, member)
            except CppDiagnostic as error:
                if not error.code.startswith('cpp.unsupported.') or array_type(member.dtype):
                    raise
                _check_anew(parser, member)
    finally:
        (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
         parser.default_initializer_receivers, parser.default_initializer_requests) = previous


def _bind_shared(parser, member):
    """The tree of a member without class type that every constructor copies."""
    parser._accept('=')
    expression = None
    if array_type(member.dtype):
        from pcc.frontends.cpp.arrays import require_trivial_member_array
        require_trivial_member_array(member.dtype, member.coord)
        _array_list(parser)
    elif reference(member.dtype):
        member.default_initializer_node = _referent(parser, member)
    elif parser._peek().value == '{':
        from pcc.frontends.cpp.initializers import _lower_scalar, parse_initializer_list
        clauses = parse_initializer_list(parser)
        member.default_initializer_node = _lower_scalar(
            member.dtype, clauses, parser.types, parser._convert, member.coord)
        if clauses.clauses:
            expression = clauses.clauses[0]
        elif parser.types.integral(member.dtype):
            from pcc.frontends.cpp.constants import known
            member.default_initializer_fact = known(unqualified(member.dtype), 0, member.coord)
    else:
        from pcc.frontends.cpp.conversion_functions import converted
        expression = converted(parser, parser._expression(), unqualified(member.dtype), member.coord)
        parser._require_value(expression)
        member.default_initializer_node = parser._convert(expression, member.dtype, member.coord)
    if parser._peek().kind != 'EOF':
        unsupported(parser._peek().coord)
    if expression is not None and parser.types.integral(member.dtype):
        from pcc.frontends.cpp.constants import converted_fact
        member.default_initializer_fact = converted_fact(
            parser._constant_fact(expression), member.dtype, parser.types, member.coord)
    member.default_initializer_receivers = tuple(parser.default_initializer_receivers)
    member.default_initializer_requests = tuple(parser.default_initializer_requests)


def array_list(parser, member, this):
    """The list of an array member, bound for one constructor."""
    return _bound_anew(parser, member, this)


def array_stores(parser, member, this):
    """The statements that initialize an array member from its default member initializer."""
    from pcc.frontends.cpp.arrays import zero_array_member
    from pcc.frontends.cpp.class_arrays import constructed, member as array_member
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.mem_initializers import ArrayList
    if constructed(member.dtype):
        return array_member(parser, member, this, {})
    if not bound_anew(member):
        field = member_field(c_ast.ID(this.c_name, member.coord), '->', member, member.coord)
        return [zero_array_member(parser, member.dtype, field, member.coord)]
    stores = ArrayList(array_list(parser, member, this)).stores(parser, member, this)
    return [end_statement(parser, c_ast.Compound(stores, member.coord), member.coord)]


def _array_list(parser):
    from pcc.frontends.cpp.initializers import parse_initializer_list
    parser._accept('=')
    return parse_initializer_list(parser)


def _check_anew(parser, member):
    """Bind the initializer once, because the program is ill-formed even if nothing uses it."""
    from pcc.frontends.cpp.class_temporaries import FullExpression
    previous = parser.full_expression, parser.temporary_storage, parser.open_temporaries
    parser.full_expression, parser.temporary_storage, parser.open_temporaries = FullExpression(), [], {}
    member.default_initializer_anew, parser.default_initializer_receivers = True, None
    try:
        if array_type(member.dtype):
            given = c_ast.Compound(array_stores(parser, member, parser.this_symbol), member.coord)
        else:
            given = _bound_anew(parser, member, parser.this_symbol)
        if is_class_type(member.dtype):
            from pcc.frontends.cpp.member_initialization import initialize
            given = initialize(parser, member, parser.this_symbol, given)
        member.default_initializer_node = given
    finally:
        parser.full_expression, parser.temporary_storage, parser.open_temporaries = previous


def _bound_anew(parser, member, this):
    """The initializer for one constructor or aggregate, whose object `this` points to.

    A class member gets constructor arguments, another one its C value.
    """
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    owner = member.class_owner
    context = Symbol('<default-member-initializer>', 'function', owner.coord, dtype='void')
    context.class_owner, context.default_initializer_of = owner, member
    context.method_static = context.method_const = False
    previous = (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
                parser.default_initializer_receivers)
    try:
        parser.cursor = TokenCursor(member.default_initializer_tokens + (CppToken('EOF', '', member.coord),))
        parser.scope, parser.member_function, parser.this_symbol = owner.definition.scope, context, this
        parser.default_initializer_receivers = None
        if array_type(member.dtype):
            value = _array_list(parser)
        else:
            value = _class_arguments(parser, member) if is_class_type(member.dtype) else _scalar_value(parser, member)
        if parser._peek().kind != 'EOF':
            unsupported(parser._peek().coord)
        return value
    finally:
        (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
         parser.default_initializer_receivers) = previous


def _class_arguments(parser, member):
    from pcc.frontends.cpp.class_values import listed
    from pcc.frontends.cpp.constructor_lists import list_arguments
    from pcc.frontends.cpp.conversion_functions import argument
    from pcc.frontends.cpp.initializers import parse_initializer_list
    from pcc.frontends.cpp.member_initialization import MemberArguments
    owner, coord = unqualified(member.dtype), member.coord
    copy = parser._accept('=') is not None
    if parser._peek().value == '{':
        initializer = parse_initializer_list(parser)
        if copy or owner.definition.aggregate:
            return MemberArguments([listed(parser, owner, initializer, coord, copy_initialization=copy)])
        return MemberArguments(list_arguments(parser, initializer), direct_list=True)
    expression = parser._expression()
    if unqualified(expression.dtype) is not owner:
        from pcc.frontends.cpp.class_result_prvalues import converted
        given = argument(parser, owner, [parser._decay_array(expression)], coord, direct=False)
        if unqualified(given[0].dtype) is not owner:
            given = [converted(parser, owner, given, coord, copy_initialization=True)]
        expression, = given
    return MemberArguments([expression])


def _scalar_value(parser, member):
    from pcc.frontends.cpp.conversion_functions import converted
    dtype = unqualified(member.dtype)
    parser._accept('=')
    if reference(dtype):
        return _referent(parser, member)
    if parser._peek().value == '{':
        from pcc.frontends.cpp.initializers import _lower_scalar, parse_initializer_list
        return _lower_scalar(dtype, parse_initializer_list(parser), parser.types, parser._convert, member.coord)
    expression = converted(parser, parser._expression(), dtype, member.coord)
    parser._require_value(expression)
    return parser._convert(expression, dtype, member.coord)


def _referent(parser, member):
    """The address that `expression` or `{expression}` ahead gives a reference member."""
    from pcc.frontends.cpp.initializers import parse_initializer_list
    from pcc.frontends.cpp.reference_members import bound
    if parser._peek().value == '{':
        clauses = parse_initializer_list(parser).clauses
        if len(clauses) > 1 or clauses and not hasattr(clauses[0], 'dtype'):
            unsupported(member.coord)
        expression = clauses[0] if clauses else None
    else:
        expression = parser._expression()
    try:
        return bound(parser, member, expression, member.coord)
    except CppDiagnostic as error:
        if error.code == 'cpp.invalid-reference-binding' and expression is not None and not expression.lvalue:
            # [class.temporary]/6: valid in the list of an aggregate only, which extends its lifetime.
            unsupported(member.coord)
        raise


def nonthrowing(parser, member):
    """[except.spec]/7: whether no call of this initializer can throw."""
    from pcc.frontends.cpp.exceptions import calls_nonthrowing
    _ready(member)
    node = getattr(default_variant(member), 'default_initializer_node', None)
    return node is None or calls_nonthrowing(parser, node)


def _clone(member, node, receiver):
    """Clone the bound tree and replace only recorded receiver node identities."""
    replacements = {id(item): deepcopy(receiver) for item in member.default_initializer_receivers}
    return deepcopy(node, replacements)


def omitted(member, coord):
    """[dcl.init.aggr]/8: the C initializer of a member for which an aggregate's list has no clause."""
    if is_unnamed(member):
        variant = default_variant(member)
        return c_ast.InitList([c_ast.NamedInitializer([c_ast.ID(variant.c_name, coord)], omitted(variant, coord))], coord)
    if (is_class_type(member.dtype) or bound_anew(member) or member.default_initializer_receivers
            or member.default_initializer_requests):
        unsupported(coord)
    if array_type(member.dtype):
        return c_ast.InitList([c_ast.Constant('int', '0', coord)], coord)
    return deepcopy(member.default_initializer_node)


def bound_anew(member):
    """Whether each constructor binds the tokens again, because of temporaries that it owns."""
    if getattr(member, 'awaited_initializer', None) is not None and is_class_type(member.dtype):
        return True
    _ready(member)
    return getattr(member, 'default_initializer_anew', False)


def value(parser, member, this):
    """The C value of a member that has no class type; `this` is the pointer to its object."""
    if bound_anew(member):
        return _bound_anew(parser, member, this)
    from pcc.frontends.cpp.class_template_members import request_body
    for function, coord in member.default_initializer_requests:
        request_body(parser, function, coord)
    return _clone(member, member.default_initializer_node, c_ast.ID(this.c_name, member.coord))


def arguments(parser, member, this):
    """The constructor arguments of a class member's default initializer, or None."""
    if getattr(member, 'default_initializer_tokens', None) is None:
        return None
    return _bound_anew(parser, member, this)


def initialize_local(parser, symbol):
    """Default-initialize an automatic complete object; omit unspecified stores."""
    from pcc.frontends.cpp.classes import default_initialize
    if any(element_class(member.dtype) is not None for member in unqualified(symbol.dtype).definition.members):
        unsupported(symbol.coord)
    default_initialize(symbol.dtype, symbol.coord)
    parser._end_init_declarator()
    receiver = c_ast.UnaryOp('&', c_ast.ID(symbol.c_name, symbol.coord), symbol.coord)
    pointer = PointerType(unqualified(symbol.dtype))
    this = Symbol('this', 'value', symbol.coord, dtype=pointer, c_name=parser._fresh_projection_name('__pcc_cpp_new_'))
    statements = [parser._decl(symbol.c_name, symbol.dtype, symbol.coord),
                  parser._decl(this.c_name, pointer, symbol.coord, receiver)]
    for member in unqualified(symbol.dtype).definition.members:
        if getattr(member, 'default_initializer_tokens', None) is None:
            continue
        if array_type(member.dtype):
            statements.extend(array_stores(parser, member, this))
            continue
        field = c_ast.StructRef(deepcopy(receiver), '->', c_ast.ID(member.c_name, member.coord), member.coord)
        from pcc.frontends.cpp.class_temporaries import end_statement
        store = c_ast.Assignment('=', field, value(parser, member, this), member.coord)
        statements.append(end_statement(parser, store, member.coord))
    symbol.initialization_complete = True
    symbol.jump_entry = 'initialized'
    return statements
