"""Default member initializers: N4659 [class.mem], [class.base.init].

Original tokens are parsed after class completion, before leaving its declaration
point. Lowered receiver nodes retain identity; substitution is never by spelling.
No implicit constructor symbol, inline ownership or exception machinery is added.

A scalar member takes `= value` or a braced list, and an array of scalars an
empty one. A class member with constructors takes a braced list, whose
arguments the enclosing constructor passes on.
"""
from copy import copy as shallow_copy, deepcopy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import PointerType, array_type, unqualified


def unsupported(coord):
    raise CppDiagnostic('cpp.unsupported.default-member-initializer-path',
                        'this initialization path does not yet consume default member initializers', coord)


def has_initializers(definition):
    from pcc.frontends.cpp.classes import is_class_type
    return any(getattr(member, 'default_initializer_tokens', None) is not None
               or (is_class_type(member.dtype) and has_initializers(unqualified(member.dtype).definition))
               for member in definition.members)


def collect(parser):
    """Retain a declaration tail, from its `=` or `{`; semantic parsing decides its grammar."""
    tokens, closings = [], []
    pairs = {'(': ')', '[': ']', '{': '}'}
    while closings or parser._peek().value != ';':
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


def bind(parser, definition):
    """Bind in completed class scope, not the scope of any consuming constructor."""
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    owner = definition.dtype
    from pcc.frontends.cpp.classes import is_class_type
    if not any(getattr(member, 'default_initializer_tokens', None) is not None for member in definition.members):
        return
    previous = (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
                getattr(parser, 'default_initializer_receivers', None))
    context = Symbol('<default-member-initializer>', 'function', owner.coord, dtype='void')
    context.class_owner = owner
    context.method_static = context.method_const = False
    this = Symbol('this', 'value', owner.coord, dtype=PointerType(owner),
                  c_name=parser._local_projection_name('dmi_this'))
    try:
        parser.scope, parser.member_function, parser.this_symbol = definition.scope, context, this
        for member in definition.members:
            tokens = getattr(member, 'default_initializer_tokens', None)
            if tokens is None:
                continue
            parser.cursor = TokenCursor(tokens + (CppToken('EOF', '', member.coord),))
            parser.default_initializer_receivers = []
            copy = parser._accept('=') is not None
            expression = None
            if is_class_type(member.dtype):
                _bind_class(parser, member, copy)
            elif array_type(member.dtype):
                _bind_array(parser, member)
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
                # No guessed split at commas: template argument commas belong
                # to the real parser. Multiple declarators remain a named gap.
                unsupported(parser._peek().coord)
            if expression is not None and parser.types.integral(member.dtype):
                from pcc.frontends.cpp.constants import converted_fact
                member.default_initializer_fact = converted_fact(
                    parser._constant_fact(expression), member.dtype, parser.types, member.coord)
            member.default_initializer_receivers = tuple(parser.default_initializer_receivers)
    finally:
        (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
         parser.default_initializer_receivers) = previous


def _bind_array(parser, member):
    from pcc.frontends.cpp.arrays import require_trivial_member_array
    if parser._peek().value != '{' or parser.cursor.tokens[parser.cursor.position + 1].value != '}':
        unsupported(member.coord)
    require_trivial_member_array(member.dtype, member.coord)
    parser.cursor.take()
    parser.cursor.take()


def _bind_class(parser, member, copy):
    from pcc.frontends.cpp.constructor_lists import parse_arguments
    if (copy or parser._peek().value != '{' or parser.template_function is not None
            or not unqualified(member.dtype).definition.constructors.overloads):
        unsupported(member.coord)
    arguments = tuple(parse_arguments(parser))
    member.default_initializer_constructor = _check_arguments(parser, member, arguments)
    member.default_initializer_arguments = arguments


def _check_arguments(parser, member, arguments):
    """The selected constructor. The program is ill-formed even if nothing uses the initializer."""
    from pcc.frontends.cpp.constructor_lists import check_arguments, require_simple_candidates
    from pcc.frontends.cpp.sema import resolve_overload
    group = unqualified(member.dtype).definition.constructors
    if not arguments:
        for candidate in group.overloads:
            if not candidate.parameters:
                return candidate
    require_simple_candidates(group, member.coord, arguments, unqualified(member.dtype))
    selected = resolve_overload(group, [item.dtype for item in arguments], parser.types, member.coord,
                                [item.null_pointer for item in arguments],
                                [item.lvalue or item.assignment_result for item in arguments])
    parser.scope.check_member_access(selected, member.coord)
    check_arguments(parser, arguments, selected.parameters)
    return selected


def nonthrowing(parser, member):
    """[except.spec]/7: whether no call of this initializer can throw."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.exceptions import calls_nonthrowing
    if array_type(member.dtype):
        return True
    if is_class_type(member.dtype):
        return member.default_initializer_constructor.nonthrowing and all(
            calls_nonthrowing(parser, argument.node) for argument in member.default_initializer_arguments)
    return calls_nonthrowing(parser, member.default_initializer_node)


def _clone(member, node, receiver):
    """Clone the bound tree and replace only recorded receiver node identities."""
    replacements = {id(item): deepcopy(receiver) for item in member.default_initializer_receivers}
    return deepcopy(node, replacements)


def omitted(member, coord):
    """[dcl.init.aggr]/8: the C initializer of a member for which an aggregate's list has no clause."""
    from pcc.frontends.cpp.classes import is_class_type
    if is_class_type(member.dtype) or member.default_initializer_receivers:
        unsupported(coord)
    if array_type(member.dtype):
        return c_ast.InitList([c_ast.Constant('int', '0', coord)], coord)
    return deepcopy(member.default_initializer_node)


def value(member, receiver):
    return _clone(member, member.default_initializer_node, receiver)


def arguments(member, receiver):
    """The constructor arguments of a class member's default initializer, or None."""
    from pcc.frontends.cpp.member_initialization import MemberArguments
    if getattr(member, 'default_initializer_tokens', None) is None:
        return None
    expressions = []
    for expression in member.default_initializer_arguments:
        bound = shallow_copy(expression)
        bound.node = _clone(member, expression.node, receiver)
        expressions.append(bound)
    return MemberArguments(expressions, direct_list=True)


def initialize_local(parser, symbol):
    """Default-initialize an automatic complete object; omit unspecified stores."""
    from pcc.frontends.cpp.classes import default_initialize, is_class_type
    if any(is_class_type(member.dtype) for member in unqualified(symbol.dtype).definition.members):
        unsupported(symbol.coord)
    default_initialize(symbol.dtype, symbol.coord)
    parser._end_init_declarator()
    receiver = c_ast.UnaryOp('&', c_ast.ID(symbol.c_name, symbol.coord), symbol.coord)
    statements = [parser._decl(symbol.c_name, symbol.dtype, symbol.coord)]
    for member in unqualified(symbol.dtype).definition.members:
        if getattr(member, 'default_initializer_tokens', None) is None:
            continue
        field = c_ast.StructRef(deepcopy(receiver), '->', c_ast.ID(member.c_name, member.coord), member.coord)
        if array_type(member.dtype):
            from pcc.frontends.cpp.arrays import zero_array_member
            statements.append(zero_array_member(parser, member.dtype, field, member.coord))
            continue
        statements.append(c_ast.Assignment('=', field, value(member, receiver), member.coord))
    symbol.initialization_complete = True
    symbol.jump_entry = 'initialized'
    return statements
