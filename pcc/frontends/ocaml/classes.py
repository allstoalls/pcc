"""Objects, classes and class types."""
from pcc.frontends.source_tree import Node, SourceError
from pcc.frontends.ocaml.cursor import attributed, moved
from pcc.frontends.ocaml.expressions import ARGUMENT_START, ExpressionParser

BRACKETS_OPEN = frozenset(["(", "[", "[|", "[<", "[>", "[@", "[%", "{", "<"])
BRACKETS_CLOSE = frozenset([")", "]", "|]", "}", ">"])
# Tokens of a tuple type outside of brackets.
TUPLE_TYPE_PARTS = frozenset(["lident", "uident", ".", "*", "'", "_", "#", ":", "?", "optlabel", "quoted_extension"])


class ClassParser(ExpressionParser):
    """Class declarations and the bodies of objects.

    object holds self(pattern)? and fields; class_signature holds
    self_type(type)? and fields. The fields are inherit "alias", with a
    `modifier "override"` for `inherit!`; instance_variable and method, whose
    last child is the value, or the type under a `modifier "virtual"`;
    type_equation, initializer, extension_item and floating_attribute.

    Class expressions: class_name(path, type...), object, class_fun(parameter...,
    body), class_apply(class, argument...), class_let "rec"(binding..., body),
    class_constraint(class, class type), class_open(path, body), extension.
    Class types: class_type_name(path, type...), class_signature,
    class_arrow(domain, codomain) with a label value as in type_arrow,
    class_type_open(path, body), extension.
    """

    def class_item(self, signature):
        """`class c = ...`, `class c : ...` in a signature, or `class type c = ...`."""
        start = self.advance().position
        class_type = self.accept("type") is not None
        extension, attributes = self.extension_and_attributes()
        if class_type:
            kind = "class_type_declaration"
        else:
            kind = "class_description" if signature else "class_declaration"
        declarations = []
        while True:
            position = self.token.position
            modifiers = self.modifiers(("virtual",))
            parameters = self.class_parameters()
            name = self.lident()
            if class_type:
                self.expect("=")
                body = self.class_signature()
            elif signature:
                self.expect(":")
                body = self.class_type()
            else:
                body = self.class_binding()
            node = Node(kind, position, name, [*modifiers, *parameters, body])
            declarations.append(attributed(node, [*attributes, *self.attributes("[@@")]))
            if not self.accept("and"):
                return Node("class_type" if class_type else "class", start, None, declarations), extension
            attributes = self.attributes()

    def modifiers(self, allowed):
        """The keywords among `allowed`, each at most once and in any order."""
        found = []
        while self.token.kind in allowed:
            token = self.advance()
            allowed = tuple(kind for kind in allowed if kind != token.kind)
            found.append(Node("modifier", token.position, "override" if token.kind == "!" else token.kind))
        return found

    def class_parameters(self):
        opening = self.accept("[")
        if not opening:
            return []
        parameters = [self.type_parameter()]
        while self.accept(","):
            parameters.append(self.type_parameter())
        self.close("]", opening)
        return parameters

    def class_binding(self):
        """`x y : ct = ce` after the name of a class."""
        start = self.token.position
        parameters = []
        while self.token.kind != "=" and self.token.kind != ":":
            parameters.append(self.parameter())
        constraint = self.class_type() if self.accept(":") else None
        self.expect("=")
        body = self.class_expression()
        if constraint is not None:
            body = Node("class_constraint", body.position, None, [body, constraint])
        return Node("class_fun", start, None, [*parameters, body]) if parameters else body

    # Class expressions

    def class_expression(self):
        token = self.token
        if token.kind == "fun":
            self.advance()
            attributes = self.attributes()
            parameters = self.parameters(types=False)
            self.expect("->")
            node = Node("class_fun", token.position, None, [*parameters, self.class_expression()])
            return attributed(node, attributes)
        if token.kind == "let":
            self.advance()
            if self.token.kind == "open":
                return self.class_open(token.position, "class_open")
            node = self.let_bindings(token.position, "class_let", None, self.attributes())
            self.expect("in")
            node.children.append(self.class_expression())
            return node
        extension = token.kind == "[%" or token.kind == "quoted_extension"
        node = self.extension() if extension else self.simple_class()
        if not extension and self.token.kind in ARGUMENT_START:
            children = [node]
            while self.token.kind in ARGUMENT_START:
                children.append(self.argument())
            node = Node("class_apply", token.position, None, children)
        return attributed(node, self.attributes())

    def class_open(self, start, kind):
        """`open M in body` after `let`."""
        self.advance()
        modifiers = self.modifiers(("!",))
        attributes = self.attributes()
        path = self.path("uident", functors=False)
        self.expect("in")
        body = self.class_expression() if kind == "class_open" else self.class_signature()
        return attributed(Node(kind, start, None, [*modifiers, path, body]), attributes)

    def simple_class(self):
        token = self.token
        if token.kind == "object":
            self.advance()
            attributes = self.attributes()
            return attributed(self.object_body(token), attributes)
        if token.kind == "(":
            self.advance()
            node = self.class_expression()
            if self.accept(":"):
                node = Node("class_constraint", token.position, None, [node, self.class_type()])
            self.close(")", token)
            return moved(node, token.position)
        arguments = self.class_arguments()
        if self.token.kind not in ("lident", "uident"):
            self.unexpected("a class")
        return Node("class_name", token.position, None, [self.path("lident", functors=False), *arguments])

    def class_arguments(self):
        """`[t, u]` before a class name."""
        opening = self.accept("[")
        if not opening:
            return []
        arguments = [self.core_type()]
        while self.accept(","):
            arguments.append(self.core_type())
        self.close("]", opening)
        return arguments

    def object_body(self, opening):
        """The self pattern and fields after `object`, and its `end`."""
        children = []
        start = self.token.position
        if self.token.kind == "(":
            bracket = self.advance()
            pattern = self.pattern()
            if self.accept(":"):
                pattern = Node("pat_constraint", start, None, [pattern, self.core_type()])
            self.close(")", bracket)
            children.append(Node("self", start, None, [moved(pattern, start)]))
        while self.token.kind != "end":
            children.append(self.object_field(opening))
        self.close("end", opening)
        return Node("object", opening.position, None, children)

    def object_field(self, opening):
        token = self.token
        kind = token.kind
        if kind == "[@@@":
            return self.attribute("floating_attribute")
        if kind == "[%%" or kind == "quoted_item":
            return attributed(self.extension("extension_item"), self.attributes("[@@"))
        if kind not in ("inherit", "val", "method", "constraint", "initializer"):
            self.close("end", opening)
        self.advance()
        override = self.modifiers(("!",)) if kind in ("inherit", "val", "method") else []
        attributes = self.attributes()
        if kind == "inherit":
            body = self.class_expression()
            alias = self.lident() if self.accept("as") else None
            node = Node("inherit", token.position, alias, [*override, body])
        elif kind == "constraint":
            node = self.type_equation()
        elif kind == "initializer":
            node = Node("initializer", token.position, None, [self.sequence()])
        else:
            method = kind == "method"
            modifiers = self.modifiers(("private" if method else "mutable", "virtual"))
            virtual = any(modifier.value == "virtual" for modifier in modifiers)
            if virtual and override:
                self.unexpected("no `!` on a virtual field")
            name = self.lident()
            if virtual:
                self.expect(":")
                body = [self.poly_type() if method else self.core_type()]
            else:
                body = self.method_body() if method else [self.variable_value()]
            node = Node("method" if method else "instance_variable", token.position, name,
                        [*override, *modifiers, *body])
        return attributed(node, [*attributes, *self.attributes("[@@")])

    def variable_value(self):
        start = self.token.position
        constraint = self.type_constraint() if self.token.kind in (":", ":>") else None
        self.expect("=")
        value = self.sequence()
        return value if constraint is None else self.constrained(value, constraint, start)

    def method_body(self):
        """An optional annotation and the expression of a method."""
        if self.accept("="):
            return [self.sequence()]
        if self.token.kind == ":":
            annotation = self.method_annotation()
            self.expect("=")
            return [annotation, self.sequence()]
        return [self.function_binding()]

    def method_annotation(self):
        if self.peek() == "type":
            node = self.binding_annotation()
            names = [child.value for child in node.children if child.kind == "param_type"]
            pending = [node.children[-1]]
            while pending:  # `type a. t` also quantifies t over 'a, so t may not use 'a itself.
                found = pending.pop()
                if found.kind in ("type_var", "type_alias") and found.value in names:
                    raise SourceError(found.position, f"the type variable '{found.value} is in the scope of"
                                                      f" the type {found.value}")
                if found.kind != "extension" and found.kind != "attribute":
                    pending.extend(reversed(found.children))
            return node
        start = self.advance().position
        return Node("annotation", start, None, [self.poly_type()])

    # Class types

    def class_arrow_ahead(self):
        """Whether an arrow follows the type or the class type that starts here.

        `[t] c -> ct` and `[t] c` differ only after the name, so this looks past
        the tokens that a tuple type may contain.
        """
        distance, depth = 0, 0
        while True:
            kind = self.peek(distance)
            if kind in BRACKETS_OPEN:
                depth += 1
            elif kind in BRACKETS_CLOSE:
                depth -= 1
            elif kind == "eof" or kind == "error":
                return False
            elif depth == 0 and kind not in TUPLE_TYPE_PARTS:
                return kind == "->"
            distance += 1

    def class_type(self):
        arrows = []
        while self.class_arrow_ahead():
            start = self.token.position
            label = self.argument_label()
            domain = self.tuple_type()
            self.expect("->")
            arrows.append((start, label, domain))
        node = self.class_signature()
        for start, label, domain in reversed(arrows):
            node = Node("class_arrow", start, label, [domain, node])
        return node

    def class_signature(self):
        token = self.token
        if token.kind == "let":
            self.advance()
            if self.token.kind != "open":
                self.unexpected("`open`")
            return self.class_open(token.position, "class_type_open")
        if token.kind == "object":
            self.advance()
            attributes = self.attributes()
            node = attributed(self.class_signature_body(token), attributes)
        elif token.kind == "[%" or token.kind == "quoted_extension":
            node = self.extension()
        else:
            arguments = self.class_arguments()
            if self.token.kind not in ("lident", "uident"):
                self.unexpected("a class type")
            node = Node("class_type_name", token.position, None, [self.path("lident"), *arguments])
        return attributed(node, self.attributes())

    def class_signature_body(self, opening):
        children = []
        bracket = self.accept("(")
        if bracket:
            children.append(Node("self_type", bracket.position, None, [self.core_type()]))
            self.close(")", bracket)
        while self.token.kind != "end":
            children.append(self.class_signature_field(opening))
        self.close("end", opening)
        return Node("class_signature", opening.position, None, children)

    def class_signature_field(self, opening):
        token = self.token
        kind = token.kind
        if kind == "[@@@":
            return self.attribute("floating_attribute")
        if kind == "[%%" or kind == "quoted_item":
            return attributed(self.extension("extension_item"), self.attributes("[@@"))
        if kind not in ("inherit", "val", "method", "constraint"):
            self.close("end", opening)
        self.advance()
        attributes = self.attributes()
        if kind == "inherit":
            node = Node("inherit", token.position, None, [self.class_signature()])
        elif kind == "constraint":
            node = self.type_equation()
        else:
            method = kind == "method"
            modifiers = self.modifiers(("private" if method else "mutable", "virtual"))
            name = self.lident()
            self.expect(":")
            body = self.poly_type() if method else self.core_type()
            node = Node("method" if method else "instance_variable", token.position, name, [*modifiers, body])
        return attributed(node, [*attributes, *self.attributes("[@@")])
