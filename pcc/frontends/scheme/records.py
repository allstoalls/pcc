"""`define-record-type` in the forms of R7RS and R6RS, as ordinary definitions."""
from ..source_tree import Node, SourceError
from .syntax import Alias, bare, base_name, is_symbol

CLAUSES = frozenset(["fields", "parent", "protocol", "sealed", "opaque", "nongenerative"])


class _Builder:
    def __init__(self, expander, node):
        self.expander, self.node, self.result = expander, node, []

    def make(self, *children):
        return Node("list", self.node.position, None, list(children))

    def core(self, text):
        return bare(Alias(text, self.expander.base), self.node.position)

    def symbol(self, text):
        return bare(text, self.node.position)

    def quote(self, item):
        return self.make(self.core("quote"), item)

    def define(self, target, value):
        self.result.append(self.make(self.core("define"), target, value))

    def accessors(self, type_name, fields):
        for index, names in enumerate(fields):
            number = Node("number", self.node.position, index + 1)
            for maker, name in zip(("%record-accessor", "%record-modifier"), names):
                if name is not None:
                    self.define(name, self.make(self.core(maker), type_name, number, self.quote(name)))


def _is_clause(node):
    return node.kind == "list" and node.children and is_symbol(node.children[0]) \
        and base_name(node.children[0].value) in CLAUSES


def record_definitions(expander, node):
    name, *rest = expander.arguments(node, 1)
    builder = _Builder(expander, node)
    if all(_is_clause(item) for item in rest):
        _r6rs(builder, name, rest)
    else:
        _r7rs(builder, name, *expander.arguments(node, 3)[1:])
    return builder.result


def _r7rs(builder, name, constructor, predicate, *fields):
    """`(define-record-type name (make field ...) pred (field get set) ...)`"""
    make, core = builder.make, builder.core
    if name.kind == "list":
        name = name.children[0]
    names = [(field if is_symbol(field) else field.children[0]) for field in fields]
    builder.define(name, make(core("%record-type"), builder.quote(name), builder.quote(make(*names)),
                              core("%no-parent"), core("%no-protocol")))
    if constructor.kind == "list":
        maker, *given = constructor.children
        order = [item.value for item in given]
        values = [item if item.value in order else core("%unset") for item in names]
        builder.define(maker, make(core("lambda"), make(*given), make(core("%record"), name, *values)))
    elif is_symbol(constructor):
        builder.define(constructor, make(core("lambda"), make(*names), make(core("%record"), name, *names)))
    if is_symbol(predicate):
        builder.define(predicate, make(core("%record-predicate"), name))
    elif predicate.kind != "boolean":
        raise SourceError(predicate.position, "invalid syntax: define-record-type")
    builder.accessors(name, [() if is_symbol(field) else field.children[1:] for field in fields])


def _r6rs(builder, name, clauses):
    """`(define-record-type name (fields x (mutable y)) (parent p) (protocol e))`"""
    make, core, symbol = builder.make, builder.core, builder.symbol
    if name.kind == "list":
        name, maker, predicate = builder.expander.exactly(name, 3)
    else:
        text = base_name(name.value)
        maker, predicate = symbol("make-" + text), symbol(text + "?")
    parent, protocol, fields, names = core("%no-parent"), core("%no-protocol"), [], []
    plain = True
    for clause in clauses:
        kind, *items = clause.children
        kind = base_name(kind.value)
        if kind == "parent":
            parent, plain = items[0], False
        elif kind == "protocol":
            protocol, plain = items[0], False
        elif kind == "fields":
            for item in items:
                mutable = item.kind == "list" and base_name(item.children[0].value) == "mutable"
                field, *given = (item,) if is_symbol(item) else item.children[1:]
                access = base_name(name.value) + "-" + base_name(field.value)
                given += [symbol(access), symbol(access + "-set!")][len(given):]
                fields.append(given if mutable else given[:1])
                names.append(field)
    builder.define(name, make(core("%record-type"), builder.quote(name), builder.quote(make(*names)), parent, protocol))
    if plain:
        builder.define(maker, make(core("lambda"), make(*names), make(core("%record"), name, *names)))
    else:
        builder.define(maker, make(core("%record-maker"), name))
    builder.define(predicate, make(core("%record-predicate"), name))
    builder.accessors(name, fields)
