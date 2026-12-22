"""Static projection of a bounded local C++17 value-capture closure.

The closure object is a real nominal record with one member per capture,
initialized once at the original declaration. Its call operator uses the
ordinary completed-class binder and a TU-local function. This owner does not
admit generic lambdas, capture defaults, by-reference or init-captures,
conversion to a function pointer, or lambdas in template definitions.
"""
from pcc.frontends.cpp.classes import ClassType, _parse_class_definition, project_class_declarations
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.inline_constructors import _balanced, collect_body
from pcc.frontends.cpp.lifetimes import AutomaticLifetimes
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import contains_function, pointer_type, unqualified


def ahead(parser):
    tokens, i = parser.cursor.tokens, parser.cursor.position
    if tokens[i].value != 'auto':
        return False
    return tokens[i + 1].kind == 'ID' and tokens[i + 2].value == '=' and tokens[i + 3].value == '['


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.lambda', message, coord)


def guard_outer_use(parser, symbol, coord):
    if symbol.kind != 'value':
        return
    owner = getattr(parser.member_function, 'class_owner', None)
    scope = getattr(owner, 'closure_outer_scope', None)
    while scope is not None and scope.kind != 'namespace':
        if symbol.owner is scope:
            # Fail closed even for a constant/unevaluated local use; those
            # have separate C++ odr-use rules and zero-storage projections.
            raise CppDiagnostic('cpp.lambda-uncaptured',
                                'a closure cannot use an uncaptured outer local', coord)
        scope = scope.parent


def declaration(parser):
    from pcc.frontends.cpp.parser import CppToken, TokenCursor

    mark = parser._expect('auto')
    if (parser.current_function is None or parser.member_function is not None
            or parser.parsing_template or parser.instantiating_template
            or parser.retained_parameters is not None or parser.template_function is not None):
        unsupported(mark.coord, 'closures in members or templates are not implemented')
    variable = parser._identifier()
    parser._expect('=')
    parser._expect('[')
    capture_scope = parser.scope
    captures, seen = [], set()
    if parser._peek().value == ']':
        unsupported(mark.coord, 'this closure owner requires an explicit value capture')
    while True:
        if parser._peek().value in ('&', '='):
            unsupported(parser._peek().coord, 'reference capture and capture defaults are not implemented')
        capture = parser._identifier()
        symbol = capture_scope.lookup(capture.value)
        if capture.value in seen or capture.value == variable.value:
            unsupported(capture.coord, 'duplicate or self capture is not implemented')
        if (symbol is None or symbol.kind != 'value' or symbol.owner is None
                or symbol.owner.kind != 'block' or getattr(symbol, 'jump_entry', None) == 'static'
                or getattr(symbol, 'inline_object', None)
                or not (parser.types.integral(symbol.dtype) or pointer_type(symbol.dtype))
                or contains_function(symbol.dtype)):
            unsupported(capture.coord, 'a value capture requires an automatic integer or object pointer')
        captures.append((capture, symbol.dtype))
        seen.add(capture.value)
        if not parser._accept(','):
            break
    parser._expect(']')
    start = parser.cursor.position
    _balanced(parser, '(')
    parameters = tuple(parser.cursor.tokens[start:parser.cursor.position])
    parser._expect('->')
    # Retain the written result type, including its qualifiers and aliases.
    start = parser.cursor.position
    result = parser._abstract_pointer_type(parser._type())
    if (unqualified(result) != 'void' and not parser.types.integral(result)
            and not pointer_type(result)):
        unsupported(mark.coord, 'a closure result must be an explicitly typed integer, pointer, or void')
    result_tokens = tuple(parser.cursor.tokens[start:parser.cursor.position])
    body = collect_body(parser)
    end = parser._expect(';')
    caller_cursor = parser.cursor

    # Only synthetic scaffolding is tokenized. Parameter, result and body
    # tokens retain their original source locations for normal C++ semantics.
    def scaffold(source):
        return tuple(CppToken(t.kind, t.value, mark.coord)
                     for t in parser._tokenize(source, mark.coord.file)[:-1])

    class_name = parser._fresh_projection_name('__pcc_closure_')
    dtype = ClassType(class_name, (class_name,), mark.coord, internal_linkage=True,
                      declaration_scope=capture_scope)
    dtype.closure_outer_scope = capture_scope
    aliases = Scope(capture_scope)
    fields = []
    for capture, capture_type in captures:
        alias = parser._fresh_projection_name('__pcc_capture_type_')
        aliases.declare(Symbol(alias, 'type', capture.coord, dtype=capture_type))
        fields.extend(scaffold(alias + ' ' + capture.value + ';'))
    keyword, opening = scaffold('struct {')
    tokens = ((opening,) + tuple(fields) + result_tokens + scaffold('operator()') +
              parameters + scaffold('const') + body + scaffold('}') +
              (CppToken('EOF', '', end.coord),))
    # A nested function body owns its cleanup stack, loops and control flow.
    context = parser.lifetimes, parser.loop_depth, parser.switch_contexts
    parser.lifetimes, parser.loop_depth, parser.switch_contexts = AutomaticLifetimes(), 0, []
    parser.scope, parser.cursor = aliases, TokenCursor(tokens)
    try:
        record = _parse_class_definition(parser, keyword, dtype)
    finally:
        parser.scope, parser.cursor = capture_scope, caller_cursor
        parser.lifetimes, parser.loop_depth, parser.switch_contexts = context
    for method in dtype.definition.inline_methods:
        if any(parameter is not None and parameter.name in seen
               for parameter in method.parameter_symbols):
            raise CppDiagnostic('cpp.lambda-capture-parameter',
                                'a parameter cannot have the same name as a capture', mark.coord)
    parser.local_closure_declarations.extend(project_class_declarations(record, dtype.definition))

    initializer = (variable,) + scaffold('{')
    for i, (capture, _) in enumerate(captures):
        if i:
            initializer += scaffold(',')
        initializer += (capture,)
    initializer += scaffold('}') + (end, CppToken('EOF', '', end.coord))
    parser.cursor = TokenCursor(initializer)
    dtype.initializing_captures = True
    try:
        return parser._init_declarator_list(dtype, for_init=False)
    finally:
        dtype.initializing_captures = False
        for field in dtype.definition.members:
            field.access = 'private'
        parser.cursor = caller_cursor
