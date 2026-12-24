"""Names and patterns that a declaration binds, parameters and member names."""
from ..source_tree import Node, SourceError
from .types import TypeParser

PARAMETER_MODIFIERS = ("public", "private", "protected", "readonly", "override")
ACCESSIBILITY = ("public", "private", "protected")
AFTER_ACCESSIBILITY = ACCESSIBILITY + ("static", "abstract", "override", "readonly", "accessor", "async")
# The modifiers that cannot stand before each modifier: a repetition, a wrong order or a contradiction.
CANNOT_FOLLOW = {
    "public": AFTER_ACCESSIBILITY,
    "private": AFTER_ACCESSIBILITY,
    "protected": AFTER_ACCESSIBILITY,
    "static": ("static", "abstract", "override", "readonly", "accessor", "async"),
    "abstract": ("abstract", "private", "static", "override", "accessor", "async"),
    "override": ("override", "declare", "readonly", "accessor", "async"),
    "readonly": ("readonly", "accessor", "async"),
    "accessor": ("accessor", "readonly", "declare"),
    "declare": ("declare", "override", "accessor", "async"),
    "async": ("async", "abstract", "declare"),
}


class PatternParser(TypeParser):

    def parse_member_name(self, *, private=False):
        """The name of a property: a word, a string, a number, `[expression]` or `#name`."""
        kind = self.token.kind
        if kind in ("string", "number", "bigint"):
            return self.literal()
        if kind == "private_name" and private:
            return self.private_name()
        if self.at("["):
            position = self.advance().position
            node = Node("computed_name", position, None, [self.parse_assignment_with_in()])
            self.expect("]")
            return node
        if not self.at_word():
            raise self.unexpected("a property name")
        return self.word()

    def parse_initializer(self, children):
        if self.at("="):
            children.append(Node("initializer", self.advance().position, None, [self.parse_assignment()]))

    def parse_initializer_with_in(self, children):
        saved, self.allows_in = self.allows_in, True
        self.parse_initializer(children)
        self.allows_in = saved

    def parse_binding_target(self):
        if self.at("{"):
            return self.parse_object_pattern()
        if self.at("["):
            return self.parse_array_pattern()
        return self.identifier("a name or a pattern")

    def parse_object_pattern(self):
        """`{ name, name: target, name = value, ...rest }`.

        A `binding` with one child besides its initializer binds the property of that name.
        """
        node = Node("object_pattern", self.expect("{").position)
        while not self.at("}"):
            position, children = self.token.position, []
            rest = self.accept("...")
            if rest:
                children = [Node("rest", rest.position), self.identifier()]
            elif self.token.kind == "name" and self.peek().text != ":":
                children = [self.identifier()]
            else:
                children = [self.parse_member_name()]
                self.expect(":")
                children.append(self.parse_binding_target())
            if not rest:
                self.parse_initializer_with_in(children)
            node.children.append(Node("binding", position, None, children))
            if rest or not self.accept(","):
                break
        self.expect("}")
        return node

    def parse_array_pattern(self):
        node = Node("array_pattern", self.expect("[").position)
        while not self.at("]"):
            if self.at(","):
                node.children.append(Node("hole", self.advance().position))
                continue
            position, children = self.token.position, []
            rest = self.accept("...")
            if rest:
                children.append(Node("rest", rest.position))
            children.append(self.parse_binding_target())
            if not rest:
                self.parse_initializer_with_in(children)
            node.children.append(Node("binding", position, None, children))
            if rest or not self.accept(","):
                break
        self.expect("]")
        return node

    # Parameters.

    def parse_parameters(self, *, implementation=False, constructor=False):
        """`(a, b?: T, c = 1, ...rest)`. Only an implementation has initializers."""
        node = Node("parameters", self.expect("(").position)
        saved, self.allows_in = self.allows_in, True
        optional = False
        while not self.at(")"):
            parameter = self.parse_parameter(implementation, constructor, not node.children)
            node.children.append(parameter)
            kinds = [child.kind for child in parameter.children]
            if optional and not ("optional" in kinds or "initializer" in kinds or "rest" in kinds):
                raise SourceError(parameter.position, "a required parameter cannot follow an optional one")
            optional = optional or "optional" in kinds
            if "rest" in kinds or not self.accept(","):
                break
        self.expect(")")
        self.allows_in = saved
        return node

    def parse_parameter(self, implementation, constructor, is_first):
        position, children = self.token.position, []
        if implementation:
            children = self.parse_decorators()
        while constructor and self.token.text in PARAMETER_MODIFIERS and self.starts_parameter(self.peek()):
            self.append_modifier(children)
        rest = self.accept("...")
        if rest:
            children.append(Node("rest", rest.position))
        if self.at("this") and is_first and not rest:
            children.append(Node("this", self.advance().position))
            self.parse_type_annotation(children)
            return Node("parameter", position, None, children)
        children.append(self.parse_binding_target())
        optional = None if rest else self.accept("?")
        if optional:
            children.append(Node("optional", optional.position))
        self.parse_type_annotation(children)
        if implementation and not rest and not optional:
            self.parse_initializer(children)
        return Node("parameter", position, None, children)

    def starts_parameter(self, token):
        return token.kind == "name" or token.text in ("{", "[")

    def append_modifier(self, children):
        """Append the modifier at the token if it can follow the ones before it."""
        text = self.token.text
        for child in children:
            if child.kind == "modifier" and child.value in CANNOT_FOLLOW.get(text, ()):
                raise SourceError(self.token.position, f"the modifier '{text}' cannot follow '{child.value}'")
        children.append(self.modifier())
