"""Range-based for statements, N4659 [stmt.ranged].

`for (D : R) S` is rewritten as the standard writes it: the range, its first
and its last position are objects of the statement, and each iteration
declares D from `*__begin`. The declarations are parsed from tokens, so they
follow the rules of the ordinary ones. A prvalue R initializes the range
object itself, which is the object that `auto &&` would keep.

A class needs members `begin` and `end`, or functions of these names that
argument-dependent lookup finds.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import array_type, unqualified


def ahead(tokens, index):
    """The index of the `:` before the range if the parenthesis with this first token has one."""
    depth = conditions = 0
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value in ("(", "[", "{"):
            depth += 1
        elif value in (")", "]", "}"):
            if not depth:
                return None
            depth -= 1
        elif not depth and value == ";":
            return None
        elif not depth and value == "?":
            conditions += 1
        elif not depth and value == ":":
            colons = 1
            while tokens[index + colons].value == ":":
                colons += 1
            if colons % 2:  # Each `::` is two tokens.
                if not conditions:
                    return index
                conditions -= 1
            index += colons
            continue
        index += 1
    return None


def _scaffold(parser, source, coord):
    from pcc.frontends.c.parse.plyparser import Coord
    from pcc.frontends.cpp.parser import CppToken
    result = []
    for token in parser._tokenize(source, coord.file)[:-1]:
        # The two tokens of a `::` are adjacent.
        second = token.value == ":" and result and result[-1].value == ":" and result[-1].coord is coord
        result.append(CppToken(token.kind, token.value,
                               Coord(coord.file, coord.line, coord.column + 1) if second else coord))
    return tuple(result)


def _parse(parser, tokens, coord, action):
    """The result of `action` on these tokens."""
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    enclosing = parser.cursor
    parser.cursor = TokenCursor(tuple(tokens) + (CppToken("EOF", "", coord),))
    try:
        return action()
    finally:
        parser.cursor = enclosing


def _declared(parser, tokens, coord):
    items = _parse(parser, tokens, coord, lambda: parser._statement(for_init=True))
    return items if isinstance(items, list) else [items]


def _members(parser, dtype, coord):
    """Whether the positions come from members of this class ([stmt.ranged]/1.3)."""
    from pcc.frontends.cpp.inheritance import find_member
    from pcc.frontends.cpp.sema import argument_dependent_lookup
    require_complete(dtype, coord)
    owner = unqualified(dtype)
    found = [find_member(owner, name)[0] is not None for name in ("begin", "end")]
    if all(found):
        return True
    for name in ("begin", "end"):
        associated = argument_dependent_lookup(name, [dtype], None, coord)
        if associated is None:
            raise CppDiagnostic("cpp.invalid-range", "this range has no '" + name + "'", coord)
        ordinary = parser.scope.lookup(name)
        if ordinary is not None and (ordinary.kind != "function" or any(
                candidate not in associated.overloads for candidate in ordinary.overloads)):
            raise CppDiagnostic("cpp.unsupported.range-for",
                                "another '" + name + "' hides the function of this range", coord)
    return False


def _positions(parser, tokens, coord):
    """The declarations of the range, `__begin` and `__end`."""
    def scaffold(source):
        return _scaffold(parser, source, coord)

    if tokens[0].value == "{":
        items = _declared(parser, scaffold("auto __range =") + tokens + scaffold(";"), coord)
        return items + _declared(parser, scaffold("auto __begin = __range.begin();"), coord) + _declared(
            parser, scaffold("auto __end = __range.end();"), coord)

    def read():
        expression = parser._expression()
        parser._expect(";")
        return expression

    parser.unevaluated_depth += 1
    try:
        expression = _parse(parser, tokens + scaffold(";"), coord, read)
    finally:
        parser.unevaluated_depth -= 1
    dtype = expression.dtype
    if array_type(dtype):
        if dtype.bound is None:
            raise CppDiagnostic("cpp.invalid-range", "an array of unknown bound has no end", coord)
        return _declared(parser, scaffold("auto __begin = (") + tokens + scaffold(") + 0;"), coord) + _declared(
            parser, scaffold("auto __end = __begin + " + str(dtype.bound) + ";"), coord)
    if not is_class_type(dtype):
        raise CppDiagnostic("cpp.invalid-range", "a range must be an array or an object of a class", coord)
    held = "auto &&" if expression.lvalue or expression.assignment_result or expression.xvalue_object else "auto"
    items = _declared(parser, scaffold(held + " __range =") + tokens + scaffold(";"), coord)
    member = _members(parser, dtype, coord)
    for name in ("begin", "end"):
        call = "__range." + name + "()" if member else name + "(__range)"
        items += _declared(parser, scaffold("auto __" + name + " = " + call + ";"), coord)
    return items


def parse(parser, colon, coord):
    """The statement whose `for (` is read, with the `:` at the index `colon`."""
    from pcc.frontends.cpp.sema import Scope
    if parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.range-for", "range-for in this template is not implemented", coord)
    cursor = parser.cursor
    declaration = tuple(cursor.tokens[cursor.position:colon])
    if not declaration or any(token.value == "=" for token in declaration):
        raise CppDiagnostic("cpp.invalid-range", "a range declaration has no initializer", coord)
    start = colon + 1
    cursor.position, depth = start, 0
    while depth or parser._peek().value != ")":
        token = cursor.take()
        if token.kind == "EOF":
            parser._expect(")")
        depth += (token.value in ("(", "[", "{")) - (token.value in (")", "]", "}"))
    tokens = tuple(cursor.tokens[start:cursor.position])
    parser._expect(")")
    if not tokens:
        raise CppDiagnostic("cpp.invalid-range", "a range-based for needs a range", coord)
    parent = parser.scope
    parser.scope = Scope(parent)
    parser.lifetimes.enter()
    try:
        items = _positions(parser, tokens, coord)
        condition = _parse(parser, _scaffold(parser, "__begin != __end;", coord), coord, parser._expression)
        condition = parser._converted_condition(condition, coord)
        step = _parse(parser, _scaffold(parser, "++__begin;", coord), coord, parser._discarded_expression_sequence)
        body = _iteration(parser, declaration, coord)
        cleanup = parser.lifetimes.current_cleanup(coord)
    finally:
        parser.lifetimes.leave()
        parser.scope = parent
    return c_ast.Compound([*items, c_ast.For(None, condition, step, body, coord), *cleanup], coord)


def _iteration(parser, declaration, coord):
    """The declaration of one element and the statement that uses it."""
    from pcc.frontends.cpp.sema import Scope
    parent = parser.scope
    parser.scope = Scope(parent)
    parser.loop_depth += 1
    parser.lifetimes.push_control("loop")
    parser.lifetimes.enter()
    try:
        items = _declared(parser, declaration + _scaffold(parser, "= *__begin;", coord), coord)
        body = parser._substatement(for_scope=parser.scope)
        return c_ast.Compound([*items, body, *parser.lifetimes.current_cleanup(coord)], coord)
    finally:
        parser.lifetimes.leave()
        parser.lifetimes.pop_control()
        parser.loop_depth -= 1
        parser.scope = parent
