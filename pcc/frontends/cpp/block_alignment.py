"""`alignas` on the objects of a declaration in a block or a namespace, N4659 [dcl.align].

The specifiers come before the declaration and apply to each object that it
declares. The strictest nonzero alignment is the one in effect. It must not be
weaker than the alignment of the object's type. Thread-local objects,
references and the declarations of a Pattern body are not implemented.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType


def take_specifiers(parser):
    """Take each `alignas(...)` ahead and return the strictest alignment, or 0."""
    from pcc.frontends.cpp.size_queries import alignment
    requested = 0
    while parser._peek().value == "alignas":
        token = parser.cursor.take()
        if parser._sizeof_type_id_ahead():
            expression = alignment(parser, token)
        else:
            parser._expect("(")
            from pcc.frontends.cpp.lowered_unit import constant_argument
            expression = constant_argument(parser, parser._expression, token.coord)
            parser._expect(")")
        fact = expression.constant_fact
        if (not parser.types.integral_operand(expression.dtype)
                or fact is None or fact.status != KNOWN):
            raise CppDiagnostic("cpp.invalid-alignment",
                                "alignas requires a type or integral constant expression", token.coord)
        value = fact.value
        if value < 0 or value & (value - 1):
            raise CppDiagnostic("cpp.invalid-alignment",
                                "alignment must be zero or a power of two", token.coord)
        requested = max(requested, value)
    return requested


def declaration(parser, for_init):
    """The block declaration ahead, which starts with `alignas`."""
    token = parser._peek()
    if parser.template_function is not None:
        _unsupported(token, "alignas is not implemented in this template")
    requested = take_specifiers(parser)
    if parser._peek().value in ("thread_local", "extern"):
        _unsupported(token, "alignas on this object in a block is not implemented")
    if parser._peek().value != "constexpr" and not parser._is_declaration():
        raise CppDiagnostic("cpp.invalid-alignment", "alignas requires the declaration of an object", token.coord)
    names = parser.scope.names
    before = set(names)
    outside = [parser.static_storage, parser.inline_constant_objects, parser.class_template_declarations]
    counts = [len(nodes) for nodes in outside]  # The storage of static objects goes there.
    result = parser._one_statement(for_init)
    declared = {names[name].c_name: names[name] for name in names if name not in before}
    nodes = [*(result if isinstance(result, list) else [result]),
             *[node for nodes, count in zip(outside, counts) for node in nodes[count:]]]
    _align(parser, token, requested, declared, nodes)
    return result


def namespace_declaration(parser, parse):
    """The declaration of namespace objects ahead, which starts with `alignas`."""
    token, before = parser._peek(), set(parser.scope.names)
    requested = take_specifiers(parser)
    result = parse()
    nodes = [node for node in (result if isinstance(result, list) else [result]) if isinstance(node, c_ast.Decl)]
    named = {node.name for node in nodes}
    declared = {symbol.c_name: symbol for name, symbol in parser.scope.names.items()
                if getattr(symbol, "namespace_object", False) and (name not in before or symbol.c_name in named)}
    if not declared:
        if token.gnu:
            _unsupported(token, "the GNU attribute 'aligned' is implemented for objects only")
        raise CppDiagnostic("cpp.invalid-alignment", "alignas requires the declaration of an object", token.coord)
    later = {name: symbol for name, symbol in declared.items() if name not in named}
    _align(parser, token, requested, declared, nodes, later)
    if requested:  # The first use of an inline variable makes its declarations.
        parser.object_alignments.update(dict.fromkeys(later, requested))
    return result


def specifier(alignment, coord):
    """The C specifier of this alignment."""
    return c_ast.Alignas(c_ast.Constant("int", str(alignment), coord), coord),


def _align(parser, token, requested, declared, nodes, later=()):
    """Give the declarations in `nodes` of the objects `declared` the alignment `requested`."""
    from pcc.frontends.cpp.size_queries import object_layout
    for symbol in declared.values():
        if symbol.kind != "value" or isinstance(symbol.dtype, ReferenceType):
            _unsupported(token, "alignas is implemented for objects only")
        natural = object_layout(symbol.dtype, parser.types, symbol.coord).alignment
        if requested and requested < natural:
            if token.gnu:
                _unsupported(token, "the GNU attribute 'aligned' is not implemented to weaken an alignment")
            raise CppDiagnostic("cpp.invalid-alignment",
                                "alignas cannot weaken the alignment of the object's type", token.coord)
    if requested:
        found = set(later)
        for node in nodes:
            if isinstance(node, c_ast.Decl) and node.name in declared:
                node.align = specifier(requested, token.coord)
                found.add(node.name)
        if found != set(declared):
            _unsupported(token, "alignas is not implemented for this declaration")


def _unsupported(token, message):
    raise CppDiagnostic("cpp.unsupported.alignment", message, token.coord)
