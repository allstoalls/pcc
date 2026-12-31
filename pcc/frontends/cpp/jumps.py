"""goto statements and labels of one function body.

N4659 [stmt.goto], [stmt.label], [stmt.dcl]/3. A label has function scope, so
a jump is checked when the body ends. The jump may leave and enter blocks, but
it must not pass a declaration that initializes a variable still in scope at
the label. [stmt.jump]/2: it destroys the automatic objects that are in scope
at the jump and not at the label, so their destructors run before it.

Labels under `if constexpr` stay diagnosed, because [stmt.if]/2 restricts the
jumps that reach them and a discarded substatement emits no label.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic


class Point:
    """The bindings and live objects at one end of a jump."""

    def __init__(self, parser, coord):
        self.coord = coord
        self.bindings, scope = [], parser.scope
        while scope is not None and scope.kind != "namespace":
            self.bindings.extend(symbol for symbol in scope.names.values()
                                 if symbol.kind == "value" and symbol.owner is scope)
            scope = scope.parent
        self.objects = [entry for frame in parser.lifetimes.frames for entry in frame]
        self.protected = list(parser.lifetimes.protected)


class FunctionJumps:
    def __init__(self):
        self.labels = {}
        self.jumps = []

    def finish(self, parser):
        for name, source, statement in self.jumps:
            target = self.labels.get(name)
            if target is None:
                raise CppDiagnostic("cpp.undeclared-label", "use of undeclared label '" + name + "'", source.coord)
            present = set(source.bindings)
            for symbol in target.bindings:
                if symbol in present:
                    continue
                passes = passable(parser, symbol, source.coord)
                if passes is False:
                    raise CppDiagnostic("cpp.jump-bypasses-initialization",
                                        "goto '" + name + "' bypasses initialization of '" + symbol.name + "'",
                                        source.coord)
                if passes is None:
                    raise CppDiagnostic("cpp.unsupported.goto-lifetime",
                                        "a jump past the declaration of '" + symbol.name + "' is not implemented",
                                        source.coord)
            if source.protected[:len(target.protected)] != target.protected:
                raise CppDiagnostic("cpp.jump-into-try",
                                    "goto '" + name + "' enters a try block or a handler", source.coord)
            if source.objects[:len(target.objects)] != target.objects:
                raise CppDiagnostic("cpp.unsupported.goto-lifetime",
                                    "a jump into the scope of an object with a destructor is not implemented", source.coord)
            statement.block_items[:0] = parser.lifetimes.leave_objects(source.objects[len(target.objects):], source.coord)


def passable(parser, symbol, coord):
    """[stmt.dcl]/3: whether a jump can pass the declaration of `symbol`, or None if that is not known."""
    entry = getattr(symbol, "jump_entry", None)
    if entry == "class-default":  # Without an initializer.
        from pcc.frontends.cpp.type_traits_queries import QUERIES
        return all(QUERIES[name][0](parser, symbol.dtype, coord)
                   for name in ("__is_trivially_constructible", "__is_trivially_destructible"))
    return {"uninitialized": True, "static": True, "initialized": False}.get(entry)


def label_ahead(parser):
    """`identifier :`, where the colon does not start a `::`."""
    from pcc.frontends.cpp.declarators import separator_at
    tokens, index = parser.cursor.tokens, parser.cursor.position
    return tokens[index].kind == "ID" and tokens[index + 1].value == ":" and not separator_at(tokens, index + 1)


def _context(parser, coord):
    if parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.goto", "goto and labels in a template pattern are not implemented", coord)
    if parser.function_jumps is None:
        raise CppDiagnostic("cpp.unsupported.goto", "goto and labels are implemented in function bodies only", coord)
    if getattr(parser.current_function, "constexpr_function", False):
        # [dcl.constexpr]/3
        raise CppDiagnostic("cpp.constexpr-goto", "a constexpr function body cannot contain goto or a label", coord)
    return parser.function_jumps


def parse_goto(parser):
    token = parser._expect("goto")
    jumps = _context(parser, token.coord)
    if parser._peek().value == "*":
        raise CppDiagnostic("cpp.unsupported.goto", "computed goto is not implemented", token.coord)
    name = parser._identifier()
    parser._expect(";")
    statement = c_ast.Compound([c_ast.Goto(name.value, token.coord)], token.coord)
    jumps.jumps.append((name.value, Point(parser, token.coord), statement))
    return statement


def parse_label(parser):
    name = parser._identifier()
    jumps = _context(parser, name.coord)
    if parser.constexpr_if_depth:
        raise CppDiagnostic("cpp.unsupported.goto", "a label in a constexpr if substatement is not implemented",
                            name.coord)
    if name.value in jumps.labels:
        raise CppDiagnostic("cpp.duplicate-label", "redefinition of label '" + name.value + "'", name.coord)
    jumps.labels[name.value] = Point(parser, name.coord)
    parser._expect(":")
    if parser._peek().value == "}":
        raise CppDiagnostic("cpp.label-statement-required", "C++17 labels require a following statement", name.coord)
    statement = parser._statement()
    items = statement if isinstance(statement, list) else [] if statement is None else [statement]
    # A declaration after the label belongs to the enclosing block.
    return [c_ast.Label(name.value, c_ast.EmptyStatement(name.coord), name.coord), *items]
