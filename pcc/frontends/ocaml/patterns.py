"""Patterns and function parameters."""
from pcc.frontends.source_tree import Node
from pcc.frontends.ocaml.core_types import TypeParser
from pcc.frontends.ocaml.cursor import attributed, moved

# Loosest first. `as` and attributes are postfix; the others are infix.
ALIAS, ALTERNATIVE, COMMA, ATTRIBUTE, CONS = 1, 2, 3, 4, 5
LEVELS = {"as": ALIAS, "|": ALTERNATIVE, ",": COMMA, "[@": ATTRIBUTE, "::": CONS}

CONSTANTS = frozenset(["int", "float", "char", "string"])
SIMPLE_PATTERN_START = CONSTANTS | {"lident", "uident", "_", "(", "{", "[", "[|", "-", "+", "true", "false", "`", "#",
                                    "[%", "quoted_extension"}
PATTERN_START = SIMPLE_PATTERN_START | {"lazy", "exception", "effect", "label", "~"}
PARAMETER_START = SIMPLE_PATTERN_START | {"label", "optlabel", "~", "?"}


class PatternParser(TypeParser):
    """Patterns: an operand, then infix and postfix parts by precedence.

    pat_any, pat_var, pat_constant(literal), pat_interval(literal, literal),
    pat_constructor (a path) and pat_construct(pat_constructor, param_type...,
    pattern), pat_variant, pat_tuple and pat_record with the value "open" for a
    final `..` or `_`, pat_field(path, pattern) with puns written out, pat_list,
    pat_cons, pat_array, pat_or with two or more alternatives, pat_alias,
    pat_constraint(pattern, type), pat_type for `#t`, pat_lazy, pat_exception,
    pat_effect(effect, continuation), pat_open(path, pattern),
    pat_module(package?) for `(module M : S)`, extension.
    """

    def pattern(self, minimum=ALIAS, first=None, binding=False):
        """`first` is an operand already read. In a `binding` no component of a tuple is an exception or effect."""
        node = self.pattern_operand(binding) if first is None else first
        while True:
            level = LEVELS.get(self.token.kind)
            if level is None or level < minimum:
                return node
            if level == ALIAS:
                self.advance()
                node = Node("pat_alias", node.position, self.value_name(), [node])
            elif level == ATTRIBUTE:
                node = attributed(node, self.attributes())
            elif level == COMMA:
                node = self.pattern_tuple(node, binding)
            elif level == ALTERNATIVE:
                alternatives = [node]
                while self.accept("|"):
                    alternatives.append(self.pattern(COMMA))
                node = Node("pat_or", node.position, None, alternatives)
            else:
                heads = [node]
                while self.accept("::"):
                    heads.append(self.pattern_operand())
                node = heads.pop()
                while heads:
                    head = heads.pop()
                    node = Node("pat_cons", head.position, None, [head, node])

    def pattern_tuple(self, first, binding=False):
        """The components after the first one, which the cursor follows."""
        elements = [first]
        while self.accept(","):
            if self.accept(".."):
                return Node("pat_tuple", first.position, "open", elements)
            if self.token.kind == "label" or self.token.kind == "~":
                elements.append(self.labelled_pattern())
            elif binding and self.token.kind in ("exception", "effect"):
                self.unexpected("a pattern")
            else:
                elements.append(self.pattern(ATTRIBUTE))
        return Node("pat_tuple", first.position, None, elements)

    def labelled_pattern(self):
        """`~x`, `~x:p` or `~(x : t)` as a tuple component."""
        token = self.advance()
        if token.kind == "label":
            return Node("labelled", token.position, token.value, [self.simple_pattern()])
        start = self.token.position
        if self.token.kind != "(":
            name = self.lident()
            return Node("labelled", token.position, name, [Node("pat_var", start, name)])
        opening = self.advance()
        start = self.token.position
        name = self.lident()
        self.expect(":")
        node = Node("pat_constraint", opening.position, None, [Node("pat_var", start, name), self.core_type()])
        self.close(")", opening)
        return Node("labelled", token.position, name, [node])

    def pattern_operand(self, binding=False):
        """A pattern without infix or postfix parts at its top."""
        token = self.token
        kind = token.kind
        if kind == "label" or kind == "~":
            first = self.labelled_pattern()
            if self.token.kind != ",":
                self.unexpected("`,`")
            return self.pattern_tuple(first, binding)
        if kind == "exception":
            self.advance()
            extension, attributes = self.extension_and_attributes()
            node = attributed(Node("pat_exception", token.position, None, [self.pattern_operand()]), attributes)
            return self.wrap_pattern(extension, node)
        if kind == "effect":
            self.advance()
            if self.token.kind in ("label", "~", "exception", "effect"):
                self.unexpected("an effect pattern")
            effect = self.pattern_operand()
            self.expect(",")
            return Node("pat_effect", token.position, None, [effect, self.simple_pattern()])
        if kind == "lazy":
            self.advance()
            extension, attributes = self.extension_and_attributes()
            node = attributed(Node("pat_lazy", token.position, None, [self.simple_pattern()]), attributes)
            return self.wrap_pattern(extension, node)
        constant = self.constant_ahead()
        return self.constant_argument(self.simple_pattern(), constant)

    def constant_ahead(self):
        """Whether a constructor or variant tag starts here, which may take an argument."""
        return self.token.kind == "uident" or self.token.kind == "`" or self.constructor_ahead()

    def constant_argument(self, node, constant):
        """`node` with the argument that follows it when it is a constructor or tag; `(C)` takes none."""
        if not constant or self.token.kind not in PATTERN_START:
            return node
        if node.kind == "pat_variant":
            node.children.append(self.pattern_operand())
            return node
        if node.kind != "pat_constructor":
            return node
        children = [node]
        if self.token.kind == "(" and self.peek() == "type":
            children.extend(self.type_parameter_names())
            children.append(self.simple_pattern())
        else:
            children.append(self.pattern_operand())
        return Node("pat_construct", node.position, None, children)

    def wrap_pattern(self, extension, node):
        if extension is None:
            return node
        payload = Node("pattern_payload", node.position, None, [node])
        return Node("extension", node.position, extension, [payload])

    def type_parameter_names(self):
        """`(type a b)`"""
        opening = self.advance()
        self.advance()
        names = []
        while not names or self.token.kind == "lident":
            start = self.token.position
            names.append(Node("param_type", start, self.lident()))
        self.close(")", opening)
        return names

    # Simple patterns

    def simple_pattern(self):
        """A pattern that may stand as a parameter: a constructor here has no argument."""
        token = self.token
        kind, start = token.kind, token.position
        if kind == "lident":
            return Node("pat_var", start, self.lident())
        if kind == "_":
            self.advance()
            return Node("pat_any", start)
        if kind == "uident":
            return self.qualified_pattern()
        if kind == "(":
            return self.parenthesized_pattern()
        if kind in ("{", "[", "[|"):
            return self.delimited_pattern()
        if kind == "true" or kind == "false":
            return Node("pat_constructor", start, self.advance().text)
        if kind == "`":
            return self.tag_name("pat_variant")
        if kind == "[%" or kind == "quoted_extension":
            return self.extension()
        if kind == "#":
            self.advance()
            return Node("pat_type", start, None, [self.path("lident")])
        if kind in CONSTANTS or kind == "-" or kind == "+":
            literal = self.signed_literal()
            if self.accept(".."):
                return Node("pat_interval", start, None, [literal, self.signed_literal()])
            return Node("pat_constant", start, None, [literal])
        self.unexpected("a pattern")

    def literal(self):
        """int and float keep their spelling as the value, a string is `bytes`, a char is its code."""
        token = self.token
        if token.kind not in CONSTANTS:
            self.unexpected("a literal")
        self.advance()
        return Node(token.kind, token.position, token.text if token.value is None else token.value)

    def signed_literal(self):
        sign = self.token
        if sign.kind != "-" and sign.kind != "+":
            return self.literal()
        self.advance()
        if self.token.kind != "int" and self.token.kind != "float":
            self.unexpected("a number")
        node = self.literal()
        return Node(node.kind, sign.position, "-" + node.value if sign.kind == "-" else node.value)

    def qualified_pattern(self):
        """`C`, `M.C`, `M.(p)`, `M.[p]`, `M.{l}` or `M.[|p|]`."""
        start, prefix = self.token.position, None
        while True:
            name = self.uident()
            prefixes = [prefix] if prefix is not None else []
            if self.token.kind != ".":
                return Node("pat_constructor", start, name, prefixes)
            self.advance()
            prefix = Node("path", start, name, prefixes)
            if self.token.kind != "uident":
                break
        opening = self.token
        if opening.kind == "(" and self.peek() == "::":
            return Node("pat_constructor", start, self.constructor_name(), [prefix])
        if opening.kind == "(" and self.peek() != ")":
            self.advance()
            node = moved(self.pattern(), opening.position)
            self.close(")", opening)
        elif opening.kind == "(":
            node = Node("pat_constructor", opening.position, self.constructor_name())
        elif opening.kind in ("{", "[", "[|"):
            node = self.delimited_pattern()
        else:
            self.unexpected("a pattern")
        return Node("pat_open", start, None, [prefix, node])

    def delimited_pattern(self):
        """A list, array or record pattern."""
        opening = self.token
        if opening.kind == "[" and self.peek() == "]":
            return Node("pat_constructor", opening.position, self.constructor_name())
        self.advance()
        if opening.kind == "{":
            return self.record_pattern(opening)
        closing = "]" if opening.kind == "[" else "|]"
        elements = []
        while (not elements and opening.kind == "[") or self.token.kind != closing:
            elements.append(self.pattern())
            if not self.accept(";"):
                break
        self.close(closing, opening)
        return Node("pat_list" if opening.kind == "[" else "pat_array", opening.position, None, elements)

    def record_pattern(self, opening):
        fields, value = [], None
        while not fields or self.token.kind != "}":
            if fields and self.accept("_"):
                value = "open"
                self.accept(";")
                break
            path = self.path("lident", functors=False)
            start = self.token.position
            constraint = self.core_type() if self.accept(":") else None
            if self.accept("="):
                node = self.pattern()
            else:
                start = path.position
                node = Node("pat_var", start, path.value)
            if constraint is not None:
                node = Node("pat_constraint", start, None, [node, constraint])
            fields.append(Node("pat_field", path.position, None, [path, node]))
            if not self.accept(";"):
                break
        self.close("}", opening)
        return Node("pat_record", opening.position, value, fields)

    def parenthesized_pattern(self, parameter=False):
        """`(p)`, `(p : t)`, an operator name, `()`, `(::)` or `(module M)`.

        Only a parameter may have a quantified type: `(p : 'a. t)`.
        """
        opening = self.token
        if self.operator_name()[1]:
            return Node("pat_var", opening.position, self.value_name())
        if self.constructor_ahead():
            return Node("pat_constructor", opening.position, self.constructor_name())
        self.advance()
        if self.accept("module"):
            extension, attributes = self.extension_and_attributes()
            name = self.module_name()
            children = [self.package()] if self.accept(":") else []
            node = attributed(Node("pat_module", opening.position, name, children), attributes)
            node = self.wrap_pattern(extension, node)
        else:
            if self.token.kind not in PATTERN_START:
                self.unfinished_name("a pattern")
            node = self.pattern()
            if self.accept(":"):
                constraint = self.poly_type() if parameter else self.core_type()
                node = Node("pat_constraint", opening.position, None, [node, constraint])
        self.close(")", opening)
        return moved(node, opening.position)

    # Parameters

    def parameters(self, types=True):
        """One or more parameters of a function; `types` allows `(type a)`."""
        found = []
        while not found or self.token.kind in PARAMETER_START:
            if types and self.token.kind == "(" and self.peek() == "type":
                found.extend(self.type_parameter_names())
            else:
                found.append(self.parameter())
        return found

    def parameter(self):
        """param, param_labelled "x" and param_optional "x" (with its default as the second child)."""
        token = self.token
        kind, start = token.kind, token.position
        if kind == "label":
            self.advance()
            return Node("param_labelled", start, token.value, [self.parameter_pattern()])
        if kind == "optlabel":
            self.advance()
            if self.token.kind == "(":
                return Node("param_optional", start, token.value, self.optional_pattern(None))
            position = self.token.position
            node = Node("pat_any", position) if self.accept("_") else Node("pat_var", position, self.lident())
            return Node("param_optional", start, token.value, [node])
        if kind == "~" or kind == "?":
            self.advance()
            position = self.token.position
            kind = "param_labelled" if kind == "~" else "param_optional"
            if self.token.kind != "(":
                name = self.lident()
                return Node(kind, start, name, [Node("pat_var", position, name)])
            if self.peek() != "lident":
                self.advance()
                self.lident()
            name_token = self.tokens[self.index + 1]
            name = name_token.value or name_token.text
            children = self.optional_pattern(Node("pat_var", name_token.position, name), kind == "param_optional")
            return Node(kind, start, name, children)
        return Node("param", start, None, [self.parameter_pattern()])

    def parameter_pattern(self):
        if self.token.kind == "(":
            return self.parenthesized_pattern(parameter=True)
        return self.simple_pattern()

    def optional_pattern(self, name, default=True):
        """`(p : t = default)`; with a `name` pattern only the name itself may stand for `p`."""
        opening = self.advance()
        if name is None:
            node = self.pattern()
        else:
            node = name
            self.advance()
        if self.accept(":"):
            node = Node("pat_constraint", node.position, None, [node, self.poly_type()])
        children = [node]
        if default and self.accept("="):
            children.append(self.sequence())
        self.close(")", opening)
        return children
