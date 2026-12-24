"""Types, type parameters, type arguments and the members of object types."""
from ..source_tree import Node, SourceError
from .cursor import Cursor

KEYWORD_TYPES = frozenset(
    "any bigint boolean never null number object string symbol undefined unknown void".split())
TYPE_OPERATORS = ("keyof", "unique", "readonly")
LITERAL_KINDS = ("string", "number", "bigint")
# The reserved words that can label a tuple element: those a type can start with.
RESERVED_LABELS = ("false", "function", "import", "new", "null", "this", "true", "typeof", "void")


class TypeParser(Cursor):

    # Whole types.

    def parse_type(self):
        if not (self.awaits or self.yields):
            return self.parse_conditional_type()
        saved = self.awaits, self.yields
        self.awaits = self.yields = False
        node = self.parse_conditional_type()
        self.awaits, self.yields = saved
        return node

    def parse_type_with(self, conditional):
        """A type in which a conditional type is allowed, or in which a `?` belongs to the type around it."""
        saved, self.allows_conditional = self.allows_conditional, conditional
        node = self.parse_type()
        self.allows_conditional = saved
        return node

    def parse_conditional_type(self):
        """A type. `A extends B ? C : D extends E ? F : G` is read in a loop and nested afterwards."""
        links = []
        while True:
            if self.at_function_type():
                node = self.parse_function_type()
                break
            node = self.parse_type_list("|", "union_type", self.parse_intersection_type)
            if not self.allows_conditional or self.token.first or not self.accept("extends"):
                break
            extended = self.parse_type_with(False)
            self.expect("?")
            consequent = self.parse_type_with(True)
            self.expect(":")
            links.append((node, extended, consequent))
        for checked, extended, consequent in reversed(links):
            node = Node("conditional_type", checked.position, None, [checked, extended, consequent, node])
        return node

    def parse_type_list(self, separator, kind, parse_operand):
        """Operands between `|` or `&`. A single one stands for itself unless a separator leads."""
        position = self.token.position
        operands = []
        leading = self.accept(separator)
        while True:
            if (leading or operands) and self.at_function_type():
                raise self.unexpected("a type; a function type needs parentheses here")
            operands.append(parse_operand())
            if not self.accept(separator):
                break
        if len(operands) == 1 and not leading:
            return operands[0]
        return Node(kind, position, None, operands)

    def parse_intersection_type(self):
        return self.parse_type_list("&", "intersection_type", self.parse_type_operator)

    def parse_type_operator(self):
        position, text = self.token.position, self.token.text
        if text in TYPE_OPERATORS:
            self.advance()
            return Node("type_operator", position, text, [self.parse_type_operator()])
        if text == "infer":
            self.advance()
            children = [self.identifier()]
            constraint = self.parse_infer_constraint()
            if constraint is not None:
                children.append(constraint)
            return Node("infer_type", position, None, children)
        saved, self.allows_conditional = self.allows_conditional, True
        node = self.parse_postfix_type()
        self.allows_conditional = saved
        return node

    def parse_infer_constraint(self):
        """`extends T` after `infer U`, unless a `?` shows that it starts a conditional type."""
        if not self.at("extends"):
            return None
        state = self.mark()
        position = self.advance().position
        constraint = Node("constraint", position, None, [self.parse_type_with(False)])
        if self.allows_conditional and self.at("?"):
            self.reset(state)
            return None
        return constraint

    def parse_postfix_type(self):
        node = self.parse_primary_type()
        while not self.token.first and self.accept("["):
            if self.accept("]"):
                node = Node("array_type", node.position, None, [node])
            else:
                node = Node("indexed_access_type", node.position, None, [node, self.parse_type()])
                self.expect("]")
        return node

    def parse_primary_type(self):
        token = self.token
        position, text = token.position, token.text
        if token.kind in LITERAL_KINDS or text in ("true", "false"):
            return Node("literal_type", position, None, [self.parse_type_literal()])
        if text == "-":
            self.advance()
            if self.token.kind not in ("number", "bigint"):
                raise self.unexpected("a number")
            return Node("literal_type", position, None, [Node("unary", position, "-", [self.literal()])])
        if token.kind in ("template", "template_head"):
            return self.parse_template_parts("template_literal_type", self.parse_type)
        if text == "(":
            self.advance()
            node = Node("parenthesized_type", position, None, [self.parse_type()])
            self.expect(")")
            return node
        if text == "[":
            return self.parse_tuple_type()
        if text == "{":
            return self.parse_mapped_type() if self.at_mapped_type() else self.parse_object_type()
        if text == "this":
            self.advance()
            return Node("this_type", position)
        if text == "import":
            return self.parse_import_type(position, None)
        if text == "typeof":
            self.advance()
            if self.at("import"):
                return self.parse_import_type(position, "typeof")
            name = self.parse_entity_name(self.node("this") if self.at("this") else None)
            return Node("type_query", position, None, self.with_type_arguments([name]))
        if text in KEYWORD_TYPES and (token.kind == "reserved" or self.peek().text != "."):
            self.advance()
            return Node("keyword_type", position, text)
        if not self.at_identifier():
            raise self.unexpected("a type")
        return Node("type_reference", position, None, self.with_type_arguments([self.parse_entity_name()]))

    def parse_type_literal(self):
        if self.token.kind in LITERAL_KINDS:
            return self.literal()
        return Node(self.token.text, self.advance().position)

    def with_type_arguments(self, children):
        if not self.token.first and self.at_less():
            children.append(self.parse_type_arguments())
        return children

    def parse_type_arguments(self):
        """`<A, B>`. The closing `>` is a token of its own."""
        position = self.expect("<").position
        types = [self.parse_type()]
        while self.accept(","):
            types.append(self.parse_type())
        self.expect(">")
        return Node("type_arguments", position, None, types)

    def parse_entity_name(self, first=None):
        """`A.B.C`, where only the first name must not be a reserved word."""
        if first is None:
            node = self.identifier()
        else:
            node = first
            self.advance()
        while self.accept("."):
            node = Node("qualified_name", node.position, None, [node, self.word()])
        return node

    def parse_tuple_type(self):
        node = Node("tuple_type", self.expect("[").position)
        while not self.at("]"):
            node.children.append(self.parse_tuple_element())
            if not self.accept(","):
                break
        self.expect("]")
        return node

    def parse_tuple_element(self):
        position = self.token.position
        rest = self.accept("...")
        if (self.at_identifier() or self.token.text in RESERVED_LABELS) and self.at_tuple_label():
            children = [Node("rest", rest.position)] if rest else []
            children.append(self.word())
            if self.at("?"):
                children.append(Node("optional", self.advance().position))
            self.expect(":")
            children.append(self.parse_type())
            return Node("named_tuple_member", position, None, children)
        node = self.parse_type()
        if rest:
            return Node("rest_type", position, None, [node])
        if not self.token.first and self.accept("?"):
            return Node("optional_type", position, None, [node])
        return node

    def at_tuple_label(self):
        following = self.peek().text
        if following != "?":
            return following == ":"
        state = self.mark()
        self.advance()
        labels = self.peek().text == ":"
        self.reset(state)
        return labels

    def parse_import_type(self, position, value):
        """`import("module", { with: {...} }).Name<Arguments>`, after `typeof` if the value says so."""
        self.expect("import")
        self.expect("(")
        children = [self.string("a module name")]
        if self.accept(",") and not self.at(")"):
            self.expect("{")
            if not (self.at("with") or self.at("assert")):
                raise self.unexpected("'with'")
            keyword = self.advance()
            self.expect(":")
            children.append(self.parse_import_attributes(keyword))
            self.accept(",")
            self.expect("}")
            self.accept(",")
        self.expect(")")
        if self.at("."):
            qualifier = Node("qualifier", self.advance().position, None, [self.word()])
            while self.accept("."):
                name = qualifier.children[0]
                qualifier.children[0] = Node("qualified_name", name.position, None, [name, self.word()])
            children.append(qualifier)
        return Node("import_type", position, value, self.with_type_arguments(children))

    def parse_import_attributes(self, keyword):
        """`{ name: "value" }`. The keyword before it is `with` or the older `assert`."""
        node = Node("import_attributes", keyword.position, keyword.text)
        self.expect("{")
        while not self.at("}"):
            name = self.literal() if self.token.kind == "string" else self.word()
            self.expect(":")
            node.children.append(Node("import_attribute", name.position, None, [name, self.string()]))
            if not self.accept(","):
                break
        self.expect("}")
        return node

    def parse_template_parts(self, kind, parse_hole, *, tagged=False):
        """A template whose children are its texts, each (cooked, raw), and between them its holes.

        After a tag an invalid escape is allowed and leaves the cooked text None.
        """
        node = self.node(kind)
        while True:
            token = self.token
            if token.value[2] is not None and not tagged:
                raise token.value[2]
            node.children.append(Node("template_text", token.position, token.value[:2]))
            self.advance()
            if token.kind in ("template", "template_tail"):
                return node
            node.children.append(parse_hole())
            if not self.at("}"):
                raise self.unexpected("'}'")
            self.token = self.scanner.rescan_template(self.token)

    # Function types.

    def at_function_type(self):
        text = self.token.text
        if text == "(":
            return self.at_function_parameters()
        return text == "new" or text == "abstract" and self.peek().text == "new" or self.at_less()

    def at_function_parameters(self):
        """Whether a `(` starts parameters and not a type in parentheses."""
        state = self.mark()
        self.advance()
        found = self.at(")") or self.at("...")
        if not found and self.skip_parameter_name():
            found = self.token.text in (":", ",", "?", "=")
            if self.at(")"):
                found = self.peek().text == "=>"
        self.reset(state)
        return found

    def skip_parameter_name(self):
        if self.at_identifier() or self.at("this"):
            self.advance()
            return True
        if not (self.at("{") or self.at("[")):
            return False
        try:
            self.parse_binding_target()
        except SourceError:
            return False
        return True

    def parse_function_type(self):
        position = self.token.position
        children = [self.modifier()] if self.at("abstract") else []
        kind = "constructor_type" if self.accept("new") else "function_type"
        self.parse_signature(children, arrow=True)
        return Node(kind, position, None, children)

    def parse_signature(self, children, *, arrow=False, implementation=False):
        """Append the type parameters, the parameters and the return type of a function."""
        if self.at_less():
            children.append(self.parse_type_parameters())
        children.append(self.parse_parameters(implementation=implementation))
        if arrow:
            children.append(self.parse_return_type(self.expect("=>")))
        elif self.at(":"):
            children.append(self.parse_return_type(self.advance()))

    def parse_return_type(self, mark):
        """The type after the `:` or `=>`: a type or a predicate such as `asserts x is T`."""
        saved = self.awaits, self.yields
        self.awaits = self.yields = False
        position = self.token.position
        following = self.peek() if self.at_identifier() or self.at("this") else None
        predicate = None
        if following is not None and not following.first:
            if following.text == "is":
                predicate = Node("type_predicate", position, None, [self.parse_predicate_name()])
            elif self.at("asserts") and (following.text == "this" or self.names_something(following)):
                self.advance()
                predicate = Node("type_predicate", position, "asserts", [self.parse_predicate_name()])
        if predicate is None:
            node = self.parse_type_with(True)
        else:
            node = predicate
            if self.accept("is"):
                node.children.append(self.parse_type_with(True))
        self.awaits, self.yields = saved
        return Node("return_type", mark.position, None, [node])

    def parse_predicate_name(self):
        if self.at("this"):
            return Node("this_type", self.advance().position)
        return self.identifier()

    def parse_type_parameters(self):
        node = Node("type_parameters", self.expect("<").position)
        while True:
            node.children.append(self.parse_type_parameter())
            if not self.accept(",") or self.at(">"):
                break
        self.expect(">")
        return node

    def parse_type_parameter(self):
        position, children = self.token.position, []
        while self.at("const") or self.at("in") or self.at("out") and self.names_something(self.peek()):
            children.append(self.modifier())
        children.append(self.identifier())
        if self.at("extends"):
            children.append(Node("constraint", self.advance().position, None, [self.parse_type()]))
        if self.at("="):
            children.append(Node("default_type", self.advance().position, None, [self.parse_type()]))
        return Node("type_parameter", position, None, children)

    def modifier(self):
        node = self.node("modifier", self.token.text)
        self.advance()
        return node

    def parse_type_annotation(self, children):
        if self.at(":"):
            children.append(Node("type_annotation", self.advance().position, None, [self.parse_type()]))

    # Object types.

    def parse_object_type(self):
        node = self.node("object_type")
        node.children = self.parse_type_members()
        return node

    def parse_type_members(self):
        """`{ ... }` with members that end with `;`, `,` or a line."""
        self.expect("{")
        members = []
        while not self.at("}"):
            members.append(self.parse_type_member())
            if not self.accept(","):
                self.end_statement()
        self.expect("}")
        return members

    def starts_member_name(self, token):
        return token.kind in ("name", "reserved", "private_name", "string", "number", "bigint") or token.text == "["

    def at_index_signature(self):
        """Whether the `[` starts `[name: Type]` and not a computed name."""
        state = self.mark()
        self.advance()
        found = self.at_identifier() and self.peek().text == ":"
        self.reset(state)
        return found

    def parse_index_signature(self, position, children):
        self.expect("[")
        name = self.identifier()
        parameter = Node("parameter", name.position, None, [name])
        self.parse_type_annotation(parameter.children)
        self.expect("]")
        children.append(Node("parameters", parameter.position, None, [parameter]))
        self.parse_type_annotation(children)
        return Node("index_signature", position, None, children)

    def parse_type_member(self):
        position, children = self.token.position, []
        if self.at("(") or self.at_less():
            self.parse_signature(children)
            return Node("call_signature", position, None, children)
        if self.at("new") and self.peek().text in ("(", "<"):
            self.advance()
            self.parse_signature(children)
            return Node("construct_signature", position, None, children)
        if self.at("readonly"):
            following = self.peek()
            if not following.first and self.starts_member_name(following):
                children.append(self.modifier())
        if self.at("[") and self.at_index_signature():
            return self.parse_index_signature(position, children)
        if (self.at("get") or self.at("set")) and self.starts_member_name(self.peek()):
            kind = "getter" if self.advance().text == "get" else "setter"
            children.append(self.parse_member_name())
            self.parse_signature(children)
            self.check_accessor(kind, children)
            return Node(kind, position, None, children)
        children.append(self.parse_member_name())
        if self.at("?"):
            children.append(Node("optional", self.advance().position))
        if self.at("(") or self.at_less():
            self.parse_signature(children)
            return Node("method_signature", position, None, children)
        self.parse_type_annotation(children)
        return Node("property_signature", position, None, children)

    def check_accessor(self, kind, children):
        """A getter has no parameter and a setter has exactly one, `this` aside."""
        for child in children:
            if child.kind == "type_parameters":
                raise SourceError(child.position, "an accessor cannot have type parameters")
            if child.kind == "parameters":
                count = sum(item.children[0].kind != "this" for item in child.children)
                if count != (0 if kind == "getter" else 1):
                    wanted = "no parameter" if kind == "getter" else "exactly one parameter"
                    raise SourceError(child.position, f"a {kind} has {wanted}")
            if child.kind == "return_type" and kind == "setter":
                raise SourceError(child.position, "a setter cannot have a return type")

    def at_mapped_type(self):
        state = self.mark()
        self.advance()
        if self.at("+") or self.at("-"):
            found = self.peek().text == "readonly"
        else:
            self.accept("readonly")
            found = False
            if self.accept("[") and self.at_identifier():
                found = self.peek().text == "in"
        self.reset(state)
        return found

    def parse_mapped_type(self):
        """`{ readonly [K in Keys as Name]?: Type }`, where `+` or `-` can precede both modifiers."""
        position, children = self.expect("{").position, []
        self.parse_mapped_modifier("readonly", "readonly", children)
        self.expect("[")
        name = self.identifier()
        self.expect("in")
        children.append(Node("mapped_parameter", name.position, None, [name, self.parse_type()]))
        if self.at("as"):
            children.append(Node("name_type", self.advance().position, None, [self.parse_type()]))
        self.expect("]")
        self.parse_mapped_modifier("?", "optional", children)
        self.parse_type_annotation(children)
        self.end_statement()
        self.expect("}")
        return Node("mapped_type", position, None, children)

    def parse_mapped_modifier(self, spelling, kind, children):
        position = self.token.position
        sign = self.advance().text if self.at("+") or self.at("-") else None
        if sign or self.at(spelling):
            self.expect(spelling)
            children.append(Node(kind, position, sign))
