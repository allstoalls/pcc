"""The token cursor of the OCaml parser, with names, paths, attributes and extension nodes."""
from pcc.frontends.source_tree import Node, SourceError
from pcc.frontends.ocaml.lexer import KEYWORDS, scan

# Tokens that are a value name between parentheses, as in `( + )`.
INFIX_OPERATORS = frozenset(["infix0", "infix1", "infix2", "infix3", "infix4", "+", "+.", "+=", "-", "-.", "*", "%",
                             "=", "<", ">", "or", "||", "&", "&&", ":="])
OPERATOR_NAMES = INFIX_OPERATORS | {"prefix", "letop", "andop", "hashop", "!"}
CLOSERS = {"(": ")", "[": "]", "{": "}"}
SIGNATURE_ITEM_START = frozenset(["val", "external", "type", "exception", "module", "open", "include", "class", ";;",
                                  "[%%", "[@@@", "quoted_item"])


def describe(token):
    if token.kind == "eof":
        return "end of file"
    text = token.text.split("\n")[0]
    return f"`{text if len(text) <= 40 else text[:37] + '...'}`"


def attributed(node, attributes, first=False):
    """`node` with more attributes; a node has one `attributed` wrapper at most."""
    if not attributes:
        return node
    if node.kind != "attributed":
        return Node("attributed", node.position, None, [node, *attributes])
    if first:
        return Node("attributed", node.position, None, [node.children[0], *attributes, *node.children[1:]])
    return Node("attributed", node.position, None, [*node.children, *attributes])


def moved(node, position):
    """The same node, starting at the bracket around it."""
    node.position = position
    return node


class Cursor:
    """Tokens and the constructs that occur in every part of the grammar.

    The names in the tree: `path` is a dotted name, its value the last component
    and its child the prefix (a `path`, or a `path_apply` for `F(X)`). The kinds
    var, constructor, type_name and so on have the same form.

    `attributed` wraps a node and its `attribute` nodes in source order. An
    attribute or extension has the payload as its child: structure, signature,
    type_payload or pattern_payload; an empty structure is left out.
    """

    def __init__(self, text, filename):
        self.tokens = scan(text, filename)
        self.last = len(self.tokens) - 1
        self.index = 0
        self.token = self.tokens[0]

    def advance(self):
        token = self.token
        if self.index < self.last:
            self.index += 1
            self.token = self.tokens[self.index]
        return token

    def peek(self, distance=1):
        """The kind of a later token."""
        return self.tokens[min(self.index + distance, self.last)].kind

    def accept(self, kind):
        if self.token.kind == kind:
            return self.advance()
        return None

    def expect(self, kind):
        if self.token.kind != kind:
            self.unexpected(f"`{kind}`")
        return self.advance()

    def close(self, kind, opening):
        """Expect the closing token of the bracket or keyword `opening`."""
        if self.token.kind != kind:
            line = opening.position.line
            self.unexpected(f"`{kind}` for the `{opening.kind}` at line {line}, column {opening.position.column}")
        return self.advance()

    def unexpected(self, expected):
        if self.token.kind == "error":
            raise self.token.value
        raise SourceError(self.token.position, f"unexpected {describe(self.token)}, expected {expected}")

    # Names and paths

    def lident(self):
        token = self.token
        if token.kind != "lident":
            self.unexpected("a lowercase name")
        self.advance()
        return token.value or token.text

    def uident(self):
        token = self.token
        if token.kind != "uident":
            self.unexpected("a capitalized name")
        self.advance()
        return token.value or token.text

    def ident(self):
        return self.uident() if self.token.kind == "uident" else self.lident()

    def module_name(self):
        """A module name, or `_`."""
        return self.advance().text if self.token.kind == "_" else self.uident()

    def operator_name(self):
        """(name, number of tokens) of a parenthesized operator at the cursor, or (None, 0)."""
        kind = self.peek()
        if self.token.kind != "(":
            return None, 0
        if kind in OPERATOR_NAMES:
            return (self.tokens[self.index + 1].text, 3) if self.peek(2) == ")" else (None, 0)
        opening = self.peek(2)
        if kind != "dotop" or opening not in CLOSERS:
            return None, 0
        name, distance = self.tokens[self.index + 1].text + opening, 3
        if self.peek(3) == ";" and self.peek(4) == "..":
            name, distance = name + ";..", 5
        if self.peek(distance) != CLOSERS[opening]:
            return None, 0
        name += CLOSERS[opening]
        if self.peek(distance + 1) == "<-":
            name, distance = name + "<-", distance + 1
        return (name, distance + 2) if self.peek(distance + 1) == ")" else (None, 0)

    def at_value_name(self):
        return self.token.kind == "lident" or self.operator_name()[1] > 0

    def value_name(self):
        if self.token.kind == "lident":
            return self.lident()
        name, count = self.operator_name()
        if not count:
            if self.accept("("):
                self.unfinished_name("an operator", OPERATOR_NAMES)
            self.unexpected("a value name")
        for _ in range(count):
            self.advance()
        return name

    def unfinished_name(self, expected, names=OPERATOR_NAMES | {"::"}):
        """Fail after `(`: at the token after an operator, else at the token that is not `expected`."""
        if self.token.kind in names:
            self.advance()
            self.unexpected("`)`")
        self.unexpected(expected)

    def path(self, final, kind="path", functors=True):
        """A dotted name whose last component is a "lident", "uident" or either ("ident").

        `functors` allows applications such as `F(X).t` before the last component.
        """
        start = self.token.position
        prefix = None
        while True:
            token = self.token
            if token.kind == "lident":
                if final == "uident":
                    self.unexpected("a module name")
                name = self.lident()
                return Node(kind, start, name, [prefix] if prefix is not None else [])
            node = Node("path", start, self.uident(), [prefix] if prefix is not None else [])
            while functors and self.token.kind == "(":
                opening = self.advance()
                argument = self.path("uident")
                self.close(")", opening)
                node = Node("path_apply", start, None, [node, argument])
            if self.token.kind != "." or (final == "uident" and self.peek() != "uident"):
                if final == "uident":
                    return node
                if final == "ident" and node.kind == "path":
                    node.kind = kind
                    return node
                self.unexpected("`.` and a lowercase name" if final == "lident" else "`.` and a name")
            self.advance()
            prefix = node

    def quoted_name(self):
        """The name of a type variable after its quote."""
        self.expect("'")
        return self.ident()

    # Attributes and extension nodes

    def attribute_name(self):
        parts = []
        while True:
            token = self.token
            if token.kind != "lident" and token.kind != "uident" and token.kind not in KEYWORDS:
                self.unexpected("an attribute or extension name")
            parts.append(token.value or token.text)
            self.advance()
            if not self.accept("."):
                return ".".join(parts)

    def attributes(self, opening="[@"):
        found = []
        while self.token.kind == opening:
            found.append(self.attribute())
        return found

    def attribute(self, kind="attribute"):
        opening = self.advance()
        name = self.attribute_name()
        node = Node(kind, opening.position, name, self.payload())
        self.close("]", opening)
        return node

    def extension(self, kind="extension"):
        """`[%id payload]` or `{%id|text|}`; the item forms have the kind `extension_item`."""
        opening = self.advance()
        if opening.kind in ("quoted_extension", "quoted_item"):
            name, text = opening.value
            return self.wrap_extension(name, Node("string", opening.position, text), kind)
        name = self.attribute_name()
        node = Node(kind, opening.position, name, self.payload())
        self.close("]", opening)
        return node

    def wrap_extension(self, name, node, kind="extension"):
        """`[%name node]`, which is also what `let%name` and `match%name` mean."""
        payload = Node("structure", node.position, None, [Node("eval", node.position, None, [node])])
        return Node(kind, node.position, name, [payload])

    def payload(self):
        start = self.token.position
        if self.accept(":"):
            if self.token.kind == "]" or self.token.kind in SIGNATURE_ITEM_START:
                return [Node("signature", start, None, self.signature_items())]
            return [Node("type_payload", start, None, [self.core_type()])]
        if self.accept("?"):
            children = [self.pattern()]
            guard = self.token.position
            if self.accept("when"):
                children.append(Node("when", guard, None, [self.sequence()]))
            return [Node("pattern_payload", start, None, children)]
        items = self.structure_items()
        return [Node("structure", start, None, items)] if items else []

    def extension_name(self):
        """The name of a `%id` after a keyword, or None."""
        return self.attribute_name() if self.accept("%") else None

    def extension_and_attributes(self):
        return self.extension_name(), self.attributes()

    def finish(self, node, extension, attributes):
        """An expression whose keyword carries `%extension` and attributes."""
        node = attributed(node, attributes)
        return node if extension is None else self.wrap_extension(extension, node)
