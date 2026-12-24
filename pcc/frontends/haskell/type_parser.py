"""Types, kinds, contexts and the heads of type and class declarations."""
from ..source_tree import Node, SourceError
from .parser_base import OPERATOR_KINDS, ParserBase

_ATOM_KINDS = frozenset(("varid", "conid", "qconid", "integer", "char", "string", "quasi"))
_ATOM_WORDS = frozenset(("_", "(", "(#", "["))
_STARS = ("*", "\u2605")


class TypeParser(ParserBase):
    def __init__(self, stream, extensions):
        super().__init__(stream, extensions)
        self.star_is_type = "StarIsType" in extensions
        self.fields_allowed = False  # `{...}` belongs to data constructors only.

    def type_with_kind(self):
        """A type with an optional kind signature."""
        body = self.type()
        if self.at("::"):
            self.need("KindSignatures", self.stream.advance().position, "a kind signature")
            return Node("kinded", body.position, None, [body, self.type()])
        return body

    def type(self):
        """A type: quantifiers, contexts and arrows to the right, collected in a loop."""
        frames = []
        while True:
            token = self.stream.current
            if token.kind == "reserved" and token.text == "forall":
                visible, binders = self.telescope()
                frames.append(("forall", token.position, visible, [binders]))
                continue
            if token.kind == "ipvar":
                self.stream.advance()
                self.expect("::")
                body = Node("implicit-parameter", token.position, token.value, [self.type()])
                break
            left = self.operator_type()
            if self.take("=>"):
                frames.append(("qualified", token.position, None, [self.context_of(left)]))
            elif self.take("->"):
                frames.append(("function", token.position, None, [left]))
            elif self.at_prefix("%"):
                multiplicity = self.multiplicity()
                self.expect("->")
                frames.append(("linear-function", token.position, None, [multiplicity, left]))
            elif self.at("\u22b8"):
                arrow = self.stream.advance()
                frames.append(("linear-function", token.position, None,
                               [Node("integer", arrow.position, 1), left]))
            else:
                body = left
                break
        while frames:
            kind, position, value, children = frames.pop()
            body = Node(kind, position, value, children + [body])
        return body

    def multiplicity(self):
        self.stream.advance()
        return self.type_atom()

    def telescope(self):
        """`forall` with its binders: ("visible" for an arrow or None, the binders)."""
        position = self.expect("forall").position
        self.need("ExplicitForAll", position, "forall in a type")
        binders = Node("binders", position, None, self.type_binders())
        if self.take("->"):
            return "visible", binders
        self.expect_dot()
        return None, binders

    def expect_dot(self):
        if not self.at_operator("."):
            raise self.unexpected(".")
        self.stream.advance()

    def type_binders(self):
        binders = []
        while True:
            token = self.stream.current
            if token.kind == "varid" or self.at("_"):
                self.stream.advance()
                binders.append(Node("binder", token.position, token.text))
            elif self.at("(") or self.at("{"):
                binders.append(self.bracketed_binder())
            else:
                return binders

    def bracketed_binder(self):
        opening = self.stream.advance()
        inferred = opening.text == "{"
        name = self.stream.current
        if name.kind != "varid" and (inferred or not self.at("_")):
            raise self.unexpected("a type variable")
        self.stream.advance()
        kinds = []
        if self.at("::") or not inferred:
            self.expect("::")
            kinds.append(self.type())
        self.expect("}" if inferred else ")")
        return Node("inferred-binder" if inferred else "binder", opening.position, name.text, kinds)

    def operator_type(self):
        """Applications joined by type operators, kept as a flat list until fixities are known."""
        position, parts = self.stream.current.position, []
        while True:
            parts.append(self.applied_type())
            operator = self.type_operator()
            if operator is None:
                break
            if operator.value != "~" and not self.fields_allowed:  # A constructor may be an operator.
                self.need("TypeOperators", operator.position, "an operator in a type")
            parts.append(operator)
        return parts[0] if len(parts) == 1 else Node("type-operators", position, None, parts)

    def type_operator(self):
        token = self.stream.current
        if token.kind == "reserved" and token.text == "'":
            following = self.stream.after_current()
            if following.kind not in ("consym", "qconsym", "varsym") and not self.next_is("`"):
                return None
            self.stream.advance()
            operator = self.operator()
            return Node("promoted-operator", token.position, operator.value)
        if token.kind == "varsym" and token.text in _STARS and self.star_is_type:
            return None
        return self.operator()

    def applied_type(self):
        """A type applied to arguments. An unpacking pragma covers the whole application."""
        token = self.stream.current
        if token.kind == "pragma" and token.text in ("UNPACK", "NOUNPACK"):
            return self.unpacked(self.applied_type)
        head, arguments = self.type_atom(), []
        while True:
            token = self.stream.current
            if token.kind == "pragma" and token.text in ("UNPACK", "NOUNPACK"):
                arguments.append(self.unpacked(self.type_atom))
            elif token.kind == "prefix" and token.text == "@":
                self.stream.advance()
                arguments.append(Node("type-argument", token.position, None, [self.type_atom()]))
            elif self.starts_type_atom():
                arguments.append(self.type_atom())
            else:
                break
        return Node("apply", head.position, None, [head] + arguments) if arguments else head

    def unpacked(self, inner):
        pragma = self.stream.advance()
        self.expect_pragma_end()
        return Node("unpack" if pragma.text == "UNPACK" else "no-unpack", pragma.position, None, [inner()])

    def expect_pragma_end(self):
        if self.stream.current.kind != "pragma-end":
            raise self.unexpected("#-}")
        self.stream.advance()

    def starts_type_atom(self):
        token = self.stream.current
        if token.kind in _ATOM_KINDS:
            return True
        if token.kind == "reserved":
            if token.text == "'":
                following = self.stream.after_current()
                return following.kind not in ("consym", "qconsym", "varsym") and not self.next_is("`")
            return token.text in _ATOM_WORDS or token.text == "{" and self.fields_allowed
        if token.kind == "prefix":
            return token.text in ("!", "~", "$", "$$")
        return token.kind == "varsym" and token.text in _STARS and self.star_is_type

    def type_atom(self):
        token = self.stream.current
        position = token.position
        if token.kind in _ATOM_KINDS:
            self.stream.advance()
            if token.kind == "varid":
                return Node("var", position, token.text)
            if token.kind in ("conid", "qconid"):
                return Node("con", position, token.text)
            if token.kind == "quasi":
                return Node("quasi-quote", position, (token.text, token.value))
            return Node(token.kind, position, token.value)
        if token.kind == "prefix" and token.text in ("!", "~"):
            self.stream.advance()
            return Node("strict" if token.text == "!" else "lazy", position, None, [self.type_atom()])
        if token.kind == "prefix" and token.text in ("$", "$$"):
            return self.splice()
        if token.kind == "varsym" and token.text in _STARS and self.star_is_type:
            self.stream.advance()
            return Node("star", position)
        if token.kind == "reserved":
            if token.text == "_":
                self.stream.advance()
                return Node("wildcard", position)
            if token.text == "'":
                return self.promoted()
            if token.text == "{" and self.fields_allowed:
                return Node("fields", position, None, self.field_declarations())
            if token.text in _ATOM_WORDS:
                allowed, self.fields_allowed = self.fields_allowed, False
                result = {"(": self.type_parentheses, "(#": self.unboxed_type,
                          "[": self.bracketed_type}[token.text]()
                self.fields_allowed = allowed
                return result
        raise self.unexpected("a type")

    def splice(self):
        raise self.unexpected("a type")  # The expression parser reads splices.

    def promoted(self):
        position = self.expect("'").position
        token = self.stream.current
        if token.kind not in ("conid", "qconid") and not self.at("(") and not self.at("["):
            raise self.unexpected("a constructor, a list or a tuple after '")
        return Node("promoted", position, None, [self.type_atom()])

    def type_parentheses(self):
        position = self.stream.current.position
        built_in = self.built_in_constructor()
        if built_in is not None:
            return built_in
        self.stream.advance()
        token = self.stream.current
        if self.next_is(")") and (token.kind in OPERATOR_KINDS or self.at("->")) \
                and not (self.star_is_type and token.text in _STARS):
            self.stream.advance()
            self.stream.advance()
            return Node("con", position, token.text)
        items = [self.type_with_kind()]
        while self.take(","):
            items.append(self.type_with_kind())
        self.expect(")")
        return Node("paren" if len(items) == 1 else "tuple", position, None, items)

    def unboxed_type(self):
        position = self.stream.advance().position
        if self.take("#)"):
            return Node("con", position, "(##)")
        if self.at(","):
            count = 0
            while self.take(","):
                count += 1
            self.expect("#)")
            return Node("con", position, "(#" + "," * count + "#)")
        if self.at("|"):
            bars = 0
            while self.take("|"):
                bars += 1
            self.expect("#)")
            return Node("con", position, "(#" + "|" * bars + "#)")
        items = [self.type_with_kind()]
        separator = "|" if self.at("|") else ","
        while self.take(separator):
            items.append(self.type_with_kind())
        self.expect("#)")
        return Node("unboxed-sum" if separator == "|" else "unboxed-tuple", position, None, items)

    def bracketed_type(self):
        position = self.stream.advance().position
        if self.take("]"):
            return Node("con", position, "[]")
        items = [self.type_with_kind()]
        while self.take(","):
            items.append(self.type_with_kind())
        self.expect("]")
        return Node("list-type" if len(items) == 1 else "list", position, None, items)

    def field_declarations(self):
        """The record fields between braces."""
        self.need("TraditionalRecordSyntax", self.expect("{").position, "a record")
        fields, allowed, self.fields_allowed = [], self.fields_allowed, False
        while not self.at("}"):
            position = self.stream.current.position
            children = [self.variable()]
            while self.take(","):
                children.append(self.variable())
            if self.at_prefix("%"):
                percent = self.stream.current.position
                children.append(Node("multiplicity", percent, None, [self.multiplicity()]))
            self.expect("::")
            children.append(self.type())
            fields.append(Node("field-declaration", position, None, children))
            if not self.take(","):
                break
        self.expect("}")
        self.fields_allowed = allowed
        return fields

    def context_of(self, node):
        """The constraints written before `=>`."""
        position = node.position
        while node.kind == "paren":
            node = node.children[0]
        if node.kind == "tuple":
            constraints = node.children
        elif node.kind == "con" and node.value == "()":
            constraints = []
        else:
            constraints = [node]
        return Node("context", position, None, constraints)

    # Heads of declarations.

    def declaration_head(self):
        """[context if there is one, head] of a class or data declaration."""
        left = self.operator_type()
        if self.take("=>"):
            return [self.context_of(left), self.head_of(self.operator_type())]
        return [self.head_of(left)]

    def head_of(self, node):
        """The declared name with its parameters, from the type that was written."""
        position, extra = node.position, []
        while True:
            if node.kind == "paren":
                node = node.children[0]
                if node.kind == "star":
                    node = Node("con", node.position, "*")  # A family named * although * is a type here.
            elif node.kind == "apply":
                extra = node.children[1:] + extra
                node = node.children[0]
            else:
                break
        if node.kind == "con":
            name = node.value
        elif node.kind == "type-operators" and len(node.children) == 3 and node.children[1].kind == "operator":
            name = node.children[1].value
            extra = [node.children[0], node.children[2]] + extra
        else:
            raise SourceError(node.position, "malformed head of a type or class declaration")
        return Node("head", position, name, [self.binder_of(item) for item in extra])

    def binder_of(self, node):
        position, kind = node.position, "binder"
        if node.kind == "type-argument":
            node, kind = node.children[0], "invisible-binder"
        while node.kind == "paren":
            node = node.children[0]
        kinds = []
        if node.kind == "kinded":
            kinds = [node.children[1]]
            node = node.children[0]
        if node.kind == "var":
            return Node(kind, position, node.value, kinds)
        if node.kind == "wildcard":
            return Node(kind, position, "_", kinds)
        raise SourceError(node.position, "a parameter of a declaration must be a type variable")
