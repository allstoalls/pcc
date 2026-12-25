"""Declarations in the parentheses of `if`, `switch`, `while` and `for`.

N4659 [stmt.stmt]/2, [stmt.select]/2, [stmt.if]/3, [stmt.while]/2, [stmt.for]/1.

`if (init-statement condition)` and `switch (init-statement condition)` are the
statement in a block of its own that starts with the init-statement. The object
that a condition declares belongs to the same block. In a loop each iteration
constructs and destroys it, so the loop tests it inside of its body.

The typed Pattern lane has no such block; its templates keep their tokens.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import unmodeled
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope
from pcc.frontends.cpp.types import TYPE_WORDS, array_type

_OPENING = {"(": ")", "[": "]", "{": "}"}


def _end(tokens, index, stop):
    """The position of the first `stop` or closing bracket from `index` on, outside of nested brackets."""
    closings = []
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if not closings and value in stop:
            return index
        if value in _OPENING:
            closings.append(_OPENING[value])
        elif closings and value == closings[-1]:
            closings.pop()
        index += 1
    return index


def has_init_statement(parser):
    """Whether a `;` follows before the `)` that ends the condition at the cursor."""
    tokens = parser.cursor.tokens
    return tokens[_end(tokens, parser.cursor.position, (";", ")"))].value == ";"


def ahead(tokens, index):
    """Whether the statement at `index` declares something in its condition, for template definitions."""
    if tokens[index].value not in ("if", "while", "switch"):
        return False
    index += 1 + (tokens[index + 1].value == "constexpr")
    if tokens[index].value != "(":
        return False
    if tokens[_end(tokens, index + 1, (";", ")"))].value == ";":
        return True
    index += 1
    while tokens[index].value == "const":
        index += 1
    return tokens[index].value in TYPE_WORDS and tokens[index + 1].kind == "ID" and tokens[index + 2].value in ("=", "{")


def _reject_pattern(parser, coord):
    if parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.condition-declaration",
                            "a declaration in a condition is not implemented in this template definition", coord)


class Block:
    """The block of the names that a statement declares in its parentheses."""

    def __init__(self, parser):
        self.parser = parser
        self.parent = parser.scope
        self.items = []

    def __enter__(self):
        self.parser.scope = Scope(self.parent)
        self.parser.lifetimes.enter()
        return self

    def __exit__(self, *_):
        self.parser.lifetimes.leave()
        self.parser.scope = self.parent

    def add(self, statement):
        if statement is not None:
            self.items.extend(statement if isinstance(statement, list) else [statement])

    def statement(self, node, coord):
        cleanup = self.parser.lifetimes.current_cleanup(coord)
        return c_ast.Compound([*self.items, node, *cleanup], coord) if self.items or cleanup else node


def init_statement(parser, block):
    """Take the init-statement at the cursor, if there is one."""
    if not has_init_statement(parser):
        return
    coord = parser._peek().coord
    _reject_pattern(parser, coord)
    if parser._peek().value in _STATEMENTS:
        raise CppDiagnostic("cpp.invalid-init-statement",
                            "an init-statement is an expression statement or a simple declaration", coord)
    block.add(parser._statement(for_init=True))


_STATEMENTS = frozenset(("if", "for", "while", "do", "switch", "return", "break", "continue", "goto", "case", "default",
                         "try", "{", "using", "namespace"))


def declared(parser):
    """Whether the condition at the cursor is a declaration."""
    from pcc.frontends.cpp.deduction_guides import template_ahead
    from pcc.frontends.cpp.placeholder_types import ahead as placeholder_ahead
    return (parser._peek().value == "constexpr" or placeholder_ahead(parser)
            or template_ahead(parser) is not None or parser._is_declaration())


def declare(parser, block, end=")"):
    """Take the declaration of a condition up to `end`; the value of the declared object."""
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    from pcc.frontends.cpp.deduction_guides import declared_type, template_ahead
    from pcc.frontends.cpp.placeholder_types import ahead as placeholder_ahead, deduced_type
    first = parser._peek()
    _reject_pattern(parser, first.coord)
    if first.value in ("static", "thread_local", "constexpr", "alignas", "typedef", "extern"):
        raise CppDiagnostic("cpp.unsupported.condition-declaration",
                            "'" + first.value + "' in the declaration of a condition is not implemented", first.coord)
    tokens, start = parser.cursor.tokens, parser.cursor.position
    previous, parser.condition_end = parser.condition_end, tokens[_end(tokens, start, (";", ")"))]
    names = set(parser.scope.names)
    try:
        template = template_ahead(parser)
        dtype = (deduced_type(parser) if placeholder_ahead(parser) else
                 parser._type() if template is None else declared_type(parser, template))
        block.add(parser._marked(parser._init_declarator(dtype, True)))
    finally:
        parser.condition_end = previous
    if tokens[parser.cursor.position].value != end:
        raise CppDiagnostic("cpp.invalid-condition", "a condition declares one object", parser._peek().coord)
    added = [symbol for name, symbol in parser.scope.names.items() if name not in names and symbol.kind == "value"]
    if len(added) != 1 or not _initialized(tokens, start, parser.cursor.position):
        raise CppDiagnostic("cpp.invalid-condition", "a condition requires a declaration with an initializer", first.coord)
    symbol, = added
    if array_type(symbol.dtype):
        raise CppDiagnostic("cpp.invalid-condition", "a condition cannot declare an array", first.coord)
    cursor = parser.cursor
    parser.cursor = TokenCursor((CppToken("ID", symbol.name, first.coord), CppToken("EOF", "", first.coord)))
    try:
        return parser._expression()
    finally:
        parser.cursor = cursor


def _initialized(tokens, start, end):
    """[stmt.stmt]/2: the declarator has a brace-or-equal-initializer."""
    return tokens[_end(tokens, start, ("=", "{", ";", ")"))].value in ("=", "{") and start < end


def tested(parser, value, coord):
    """The contextually converted bool of the declared object."""
    from pcc.frontends.cpp.conversion_functions import converted
    from pcc.frontends.cpp.parser import Expression
    value = converted(parser, value, "bool", coord, direct=True)
    return Expression(parser._converted_condition(value, coord), "bool",
                      constant_fact=unmodeled("bool", "object of a condition", coord))


def leave_unless(parser, block, end=")"):
    """The start of an iteration: the declared object, and the exit from the loop when it is false."""
    coord = parser._peek().coord
    condition = tested(parser, declare(parser, block, end), coord)
    leave = parser.lifetimes.jump("break", c_ast.Break(coord), coord)
    block.add(c_ast.If(condition.node, c_ast.EmptyStatement(coord), leave, coord))


def while_statement(parser, coord):
    """`while (T x = value) statement`; the `(` was taken."""
    parser.loop_depth += 1
    parser.lifetimes.push_control("loop")
    try:
        with Block(parser) as block:
            leave_unless(parser, block)
            parser._expect(")")
            body = parser._substatement(for_scope=parser.scope)
            iteration = block.statement(body, coord)
    finally:
        parser.lifetimes.pop_control()
        parser.loop_depth -= 1
    return c_ast.While(c_ast.Constant("int", "1", coord), iteration, coord)


def for_loop(parser, coord):
    """`for (init; T x = value; step) statement` from the declaration on, without `init`."""
    outer = parser.scope
    parser.loop_depth += 1
    parser.lifetimes.push_control("loop")
    try:
        with Block(parser) as block:
            leave_unless(parser, block, ";")
            parser._expect(";")
            step = None
            if parser._peek().value != ")":
                step = parser._discarded_expression_sequence()
                if _names(step, parser.scope.names.values()):
                    raise CppDiagnostic("cpp.unsupported.condition-declaration",
                                        "a loop step that uses the object of the condition is not implemented", coord)
            parser._expect(")")
            names = Scope(outer)
            names.names.update({**outer.names, **parser.scope.names})
            iteration = block.statement(parser._substatement(for_scope=names), coord)
    finally:
        parser.lifetimes.pop_control()
        parser.loop_depth -= 1
    return c_ast.For(None, None, step, iteration, coord)


def _names(root, symbols):
    """Whether this tree names one of the objects."""
    names, pending = {symbol.c_name for symbol in symbols}, [root]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.ID) and node.name in names:
            return True
        pending.extend(child for _, child in node.children())
    return False
