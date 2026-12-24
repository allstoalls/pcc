"""Type expressions, type declarations, type extensions and exceptions."""
from pcc.frontends.source_tree import Node, SourceError
from pcc.frontends.ocaml.cursor import Cursor, attributed, moved

VARIANCES = {"+": "+", "-": "-", "+-": "+-", "-+": "+-", "!": "!", "+!": "+!", "!+": "+!", "-!": "-!", "!-": "-!",
             "+-!": "+-!", "-+!": "+-!", "!+-": "+-!", "!-+": "+-!"}
VARIANT_OPENINGS = ("[", "[>", "[<")


class TypeParser(Cursor):
    """Types, loosest first: `as`, `->`, `*`, constructor application.

    type_any, type_var, type_name, type_apply(name, argument...),
    type_class(path, argument...) for `#c`, type_tuple, type_alias,
    type_arrow(domain, codomain) with the value "x" or "?x" for a label,
    type_functor(package, codomain) for `(module M : S) -> t`,
    type_poly(type_var..., type), type_open(path, type),
    type_object(object_field or type_inherit...) with the value "open" for `..`,
    type_variant with its opening bracket as the value and row_tag, row_inherit
    and lower_bound children, type_package(package), extension.
    `labelled` marks the components of a labeled tuple.
    """

    def core_type(self):
        node = self.plain_type()
        return attributed(node, self.attributes())

    def plain_type(self):
        """A type without the attributes that may follow it."""
        node = self.function_type()
        while self.accept("as"):
            node = Node("type_alias", node.position, self.quoted_name(), [node])
        return node

    def function_type(self):
        domains = []  # (position, node kind, value, first children)
        while True:
            start = self.token.position
            label = self.argument_label()
            if self.token.kind == "(" and self.peek() == "module" and not (label or "").startswith("?"):
                opening, position = self.advance(), self.token.position
                self.advance()
                extension, attributes = self.extension_and_attributes()
                if self.token.kind == "uident" and self.peek() == ":":
                    if extension is not None:
                        raise SourceError(position, "an extension on the module parameter of a function type",
                                          code="ocaml.unsupported.module-parameter-extension")
                    name = self.uident()
                    self.advance()
                    package = attributed(self.package(), attributes, first=True)
                    self.close(")", opening)
                    if self.token.kind != "->":
                        self.unexpected("`->`")
                    if label is not None:
                        package = Node("labelled", start, label, [package])
                    domains.append((start, "type_functor", name, package))
                    self.advance()
                    continue
                node = self.package_type(opening, position, extension, attributes)
                node = self.type_application(node, opening.position)
                proper, node = self.tuple_rest(node)
            elif self.token.kind == "(" and self.poly_ahead(1):
                opening = self.advance()
                node = moved(self.poly_type(), opening.position)
                self.close(")", opening)
                if self.token.kind != "->":
                    self.unexpected("`->`")
                proper = False
            else:
                proper, node = self.tuple_rest(self.atomic_type())
            if self.token.kind == "->":
                self.advance()
                domains.append((start, "type_arrow", label, node))
                continue
            if label is not None:
                # `x:t * u` without an arrow is a labeled tuple.
                if not proper or label.startswith("?"):
                    self.unexpected("`->`")
                first = node.children[0]
                node = Node("type_tuple", start, None, [Node("labelled", start, label, [first]), *node.children[1:]])
            for position, kind, value, domain in reversed(domains):
                node = Node(kind, position, value, [domain, node])
            return node

    def argument_label(self):
        """`x:`, `?x:` or `? x:` before an argument type; None without a label."""
        if self.token.kind == "optlabel":
            return "?" + self.advance().value
        if self.token.kind == "?" and self.peek() == "lident" and self.peek(2) == ":":
            self.advance()
            label = "?" + self.lident()
        elif self.token.kind == "lident" and self.peek() == ":":
            label = self.lident()
        else:
            return None
        self.advance()
        return label

    def tuple_rest(self, first):
        """(True, tuple) when `*` follows the first component, else (False, first)."""
        if self.token.kind != "*":
            return False, first
        elements = [first]
        while self.accept("*"):
            start = self.token.position
            if self.token.kind == "lident" and self.peek() == ":":
                label = self.lident()
                self.advance()
                elements.append(Node("labelled", start, label, [self.atomic_type()]))
            else:
                elements.append(self.atomic_type())
        return True, Node("type_tuple", first.position, None, elements)

    def tuple_type(self):
        return self.tuple_rest(self.atomic_type())[1]

    # Atomic types

    def atomic_type(self):
        token = self.token
        kind, start = token.kind, token.position
        if kind == "lident":
            node = Node("type_name", start, self.lident())
        elif kind == "'":
            node = Node("type_var", start, self.quoted_name())
        elif kind == "uident":
            path = self.path("uident")
            self.expect(".")
            if self.token.kind == "lident":
                node = Node("type_name", start, self.lident(), [path])
            elif self.token.kind in VARIANT_OPENINGS:
                node = Node("type_open", start, None, [path, self.variant_type()])
            elif self.token.kind == "(":
                opening = self.advance()
                if self.token.kind == "module":
                    position = self.advance().position
                    inner = self.package_type(opening, position, *self.extension_and_attributes())
                else:
                    inner = self.core_type()
                    self.close(")", opening)
                node = Node("type_open", start, None, [path, inner])
            else:
                self.unexpected("a type name")
        elif kind == "(":
            self.advance()
            if self.token.kind == "module":
                position = self.advance().position
                node = self.package_type(token, position, *self.extension_and_attributes())
            else:
                arguments = [self.core_type()]
                while self.accept(","):
                    arguments.append(self.core_type())
                self.close(")", token)
                if len(arguments) == 1:
                    node = moved(arguments[0], start)
                elif self.token.kind == "#":
                    self.advance()
                    node = Node("type_class", start, None, [self.path("lident"), *arguments])
                else:
                    if self.token.kind != "lident" and self.token.kind != "uident":
                        self.unexpected("a type name")
                    node = Node("type_apply", start, None, [self.path("lident", "type_name"), *arguments])
        elif kind == "_":
            self.advance()
            node = Node("type_any", start)
        elif kind in VARIANT_OPENINGS:
            node = self.variant_type()
        elif kind == "<":
            node = self.object_type()
        elif kind == "#":
            self.advance()
            node = Node("type_class", start, None, [self.path("lident")])
        elif kind == "[%" or kind == "quoted_extension":
            node = self.extension()
        else:
            self.unexpected("a type")
        return self.type_application(node, start)

    def type_application(self, node, start):
        """The postfix constructors after a type, as in `int list option`."""
        while True:
            if self.token.kind == "lident" or self.token.kind == "uident":
                node = Node("type_apply", start, None, [self.path("lident", "type_name"), node])
            elif self.accept("#"):
                node = Node("type_class", start, None, [self.path("lident"), node])
            else:
                return node

    def package_type(self, opening, position, extension, attributes):
        """The rest of `(module S)`, after its keyword, extension and attributes."""
        node = Node("type_package", opening.position, None, [self.package()])
        self.close(")", opening)
        node = attributed(node, attributes)
        if extension is None:
            return node
        return Node("extension", opening.position, extension, [Node("type_payload", position, None, [node])])

    def variant_type(self):
        opening = self.advance()
        rows = []
        if opening.kind == "[>" and self.token.kind == "]":
            self.advance()
            return Node("type_variant", opening.position, opening.kind)
        bar = self.accept("|")
        rows.append(self.variant_row())
        if opening.kind == "[" and bar is None and rows[0].kind == "row_inherit" and self.token.kind != "|":
            self.unexpected("`|`")  # `[t]` would be ambiguous with class parameters.
        while self.accept("|"):
            rows.append(self.variant_row())
        if opening.kind == "[<" and self.token.kind == ">":
            start = self.advance().position
            tags = [self.tag_name("tag")]
            while self.token.kind == "`":
                tags.append(self.tag_name("tag"))
            rows.append(Node("lower_bound", start, None, tags))
        self.close("]", opening)
        return Node("type_variant", opening.position, opening.kind, rows)

    def tag_name(self, kind):
        start = self.expect("`").position
        return Node(kind, start, self.ident())

    def variant_row(self):
        """`A of t & u`; `A of & t` also has the tag without an argument, a `row_constant` child."""
        if self.token.kind != "`":
            node = self.core_type()
            return Node("row_inherit", node.position, None, [node])
        node = self.tag_name("row_tag")
        if self.accept("of"):
            if self.token.kind == "&":
                node.children.append(Node("row_constant", self.advance().position))
            node.children.append(self.plain_type())
            while self.accept("&"):
                node.children.append(self.plain_type())
        return attributed(node, self.attributes())

    def object_type(self):
        opening = self.advance()
        fields, value = [], None
        while self.token.kind != ">":
            start = self.token.position
            if self.accept(".."):
                value = "open"
                break
            if self.token.kind == "lident" and self.peek() == ":":
                name = self.lident()
                self.advance()
                node = Node("object_field", start, name, [self.poly_type(attributes=False)])
                node = attributed(node, self.attributes())
                more = self.accept(";")
                if more:
                    node = attributed(node, self.attributes())
            else:
                node = Node("type_inherit", start, None, [self.atomic_type()])
                more = self.accept(";")
            fields.append(node)
            if not more:
                break
        self.close(">", opening)
        return Node("type_object", opening.position, value, fields)

    # Polymorphic types

    def poly_ahead(self, distance=0):
        """Whether `'a 'b.` starts at a later token."""
        start = distance
        while self.peek(distance) == "'" and self.peek(distance + 1) in ("lident", "uident"):
            distance += 2
        return distance > start and self.peek(distance) == "."

    def poly_type(self, attributes=True):
        """A type, with quantified variables or not."""
        start = self.token.position
        variables = self.quantified_variables() if self.poly_ahead() else []
        body = self.core_type() if attributes else self.plain_type()
        return Node("type_poly", start, None, [*variables, body]) if variables else body

    def quantified_variables(self):
        variables = []
        while self.token.kind == "'":
            start = self.token.position
            variables.append(Node("type_var", start, self.quoted_name()))
        self.expect(".")
        return variables

    # Type declarations

    def type_item(self, signature):
        """`type ... and ...`, a type extension, or in a signature a substitution `type t := u`.

        type_declaration holds, in this order and each only when present:
        type_param..., modifier "private", manifest(type), one of constructors,
        record_type, open_type and external_type, and type_equation(t, u)...
        """
        start = self.advance().position
        extension, attributes = self.extension_and_attributes()
        nonrecursive = self.accept("nonrec")
        declaration_start = self.token.position
        parameters = self.type_parameters()
        if self.token.kind == "uident" or self.peek() == "+=":
            path = self.path("lident")
            if self.token.kind != "+=":
                self.unexpected("`+=`")
            if nonrecursive is not None:
                raise SourceError(nonrecursive.position, "`nonrec` in a type extension")
            node = self.type_extension(start, path, parameters, signature)
            return attributed(node, [*attributes, *self.attributes("[@@")]), extension
        name = self.lident()
        substitution = signature and self.token.kind == ":="
        if substitution and nonrecursive is not None:
            raise SourceError(nonrecursive.position, "`nonrec` in a type substitution")
        node = self.type_declaration(declaration_start, name, parameters, substitution)
        declarations = [attributed(node, [*attributes, *self.attributes("[@@")])]
        while self.token.kind == "and":
            position = self.advance().position
            attributes = self.attributes()
            parameters = self.type_parameters()
            node = self.type_declaration(position, self.lident(), parameters, substitution)
            declarations.append(attributed(node, [*attributes, *self.attributes("[@@")]))
        if substitution:
            return Node("type_substitution", start, None, declarations), extension
        return Node("type", start, "nonrec" if nonrecursive is not None else None, declarations), extension

    def type_parameters(self):
        if self.token.kind == "(":
            opening = self.advance()
            parameters = [self.type_parameter()]
            while self.accept(","):
                parameters.append(self.type_parameter())
            self.close(")", opening)
            return parameters
        if self.token.kind in ("'", "_", "+", "-", "!", "infix2", "prefix"):
            return [self.type_parameter()]
        return []

    def type_parameter(self):
        start = self.token.position
        variance = ""
        if self.token.kind in ("+", "-", "!", "infix2", "prefix"):
            variance = self.token.text
            if variance not in VARIANCES:
                self.unexpected("a variance")
            self.advance()
            if self.token.kind in ("+", "-", "!") and variance + self.token.text in ("+!", "-!", "!+", "!-"):
                variance += self.advance().text
        position = self.token.position
        if self.accept("_"):
            variable = Node("type_any", position)
        else:
            variable = Node("type_var", position, self.quoted_name())
        return Node("type_param", start, VARIANCES.get(variance), [variable])

    def type_declaration(self, start, name, parameters, substitution):
        children = list(parameters)
        if substitution:
            self.expect(":=")
            self.type_kind(children)
        elif self.accept("="):
            self.type_kind(children)
        self.type_equations(children)
        return Node("type_declaration", start, name, children)

    def type_equations(self, children):
        while self.accept("constraint"):
            children.append(self.type_equation())

    def type_equation(self):
        left = self.core_type()
        self.expect("=")
        return Node("type_equation", left.position, None, [left, self.core_type()])

    def private_modifier(self, children):
        token = self.accept("private")
        if token:
            children.append(Node("modifier", token.position, "private"))
        return token

    def type_kind(self, children):
        """The right side of a type declaration, appended to its children."""
        start = self.token.position
        if self.accept("external"):
            children.append(Node("external_type", start, None, [self.string_node()]))
            return
        private = self.private_modifier(children)
        if self.type_representation(children):
            return
        manifest = Node("manifest", self.token.position, None, [self.core_type()])
        if private is None and self.accept("="):
            self.private_modifier(children)
            children.append(manifest)
            if not self.type_representation(children):
                self.unexpected("constructors, a record or `..`")
        else:
            children.append(manifest)

    def type_representation(self, children):
        """Constructors, a record or `..` when one starts here."""
        start = self.token.position
        if self.accept(".."):
            children.append(Node("open_type", start))
        elif self.token.kind == "{":
            children.append(self.record_type())
        elif self.token.kind == "|" or self.constructor_ahead():
            constructors = []
            if self.accept("|") and not self.constructor_ahead():
                children.append(Node("constructors", start))
                return True
            constructors.append(self.constructor_declaration())
            while self.accept("|"):
                constructors.append(self.constructor_declaration())
            children.append(Node("constructors", start, None, constructors))
        else:
            return False
        return True

    def string_node(self):
        if self.token.kind != "string":
            self.unexpected("a string")
        token = self.advance()
        return Node("string", token.position, token.value)

    def record_type(self):
        opening = self.advance()
        labels = []
        while not labels or self.token.kind != "}":
            start = self.token.position
            modifiers = [Node("modifier", start, "mutable")] if self.accept("mutable") else []
            name = self.lident()
            self.expect(":")
            node = Node("label_declaration", start, name, [*modifiers, self.poly_type(attributes=False)])
            node = attributed(node, self.attributes())
            more = self.accept(";")
            labels.append(attributed(node, self.attributes()) if more else node)
            if not more:
                break
        self.close("}", opening)
        return Node("record_type", opening.position, None, labels)

    # Constructors

    def constructor_ahead(self):
        """Whether a constructor name starts here, and not a type such as `M.t` or `(int)`."""
        kind, following = self.token.kind, self.peek()
        if kind == "uident":
            return following != "." and following != "("
        if kind == "(":
            return following == ")" or (following == "::" and self.peek(2) == ")")
        return (kind == "[" and following == "]") or kind == "true" or kind == "false"

    def constructor_name(self):
        """A declared constructor: a capitalized name, `true`, `false`, `()`, `[]` or `(::)`."""
        kind = self.token.kind
        if kind in ("true", "false"):
            return self.advance().text
        if kind == "(":
            self.advance()
            name = "::" if self.accept("::") else "()"
            self.expect(")")
            return name
        if kind == "[":
            self.advance()
            self.expect("]")
            return "[]"
        if kind != "uident":
            self.unexpected("a constructor name")
        return self.uident()

    def constructor_path(self):
        """The path of an existing constructor."""
        start, prefix = self.token.position, None
        while self.token.kind == "uident" and self.peek() == ".":
            prefix = Node("path", start, self.uident(), [prefix] if prefix is not None else [])
            self.advance()
            if self.token.kind != "uident" and not (self.token.kind == "(" and self.peek() == "::"):
                self.unexpected("a constructor name")
        return Node("path", start, self.constructor_name(), [prefix] if prefix is not None else [])

    def constructor_declaration(self, extension=False):
        """`C of t * u`, `C : 'a. t * u -> r`, or in a type extension also `C = D`.

        constructor_declaration has the children quantified(type_var...),
        arguments(type...) or record_type, and result(type), each when present.
        """
        start = self.token.position
        name = self.constructor_name()
        if extension and self.accept("="):
            return attributed(Node("constructor_alias", start, name, [self.constructor_path()]), self.attributes())
        node = Node("constructor_declaration", start, name, self.constructor_arguments())
        return attributed(node, self.attributes())

    def constructor_arguments(self):
        start = self.token.position
        if self.accept("of"):
            return [self.argument_types(start)]
        if not self.accept(":"):
            return []
        children = []
        if self.poly_ahead():
            children.append(Node("quantified", self.token.position, None, self.quantified_variables()))
        arguments = self.argument_types(self.token.position)
        if self.token.kind == "->" or arguments.kind == "record_type" or len(arguments.children) > 1:
            self.expect("->")
            children.append(arguments)
            arguments = Node("result", self.token.position, None, [self.atomic_type()])
        else:
            arguments.kind = "result"
        children.append(arguments)
        return children

    def argument_types(self, start):
        if self.token.kind == "{":
            return self.record_type()
        types = [self.atomic_type()]
        while self.accept("*"):
            types.append(self.atomic_type())
        return Node("arguments", start, None, types)

    def type_extension(self, start, path, parameters, signature):
        self.advance()
        children = [path, *parameters]
        self.private_modifier(children)
        self.accept("|")
        children.append(self.constructor_declaration(extension=not signature))
        while self.accept("|"):
            children.append(self.constructor_declaration(extension=not signature))
        return Node("type_extension", start, None, children)

    def exception_item(self, signature):
        """`exception C of t` or `exception C = D`; inline attributes belong to the constructor."""
        start = self.advance().position
        extension, attributes = self.extension_and_attributes()
        node = attributed(self.constructor_declaration(extension=not signature), attributes, first=True)
        return attributed(Node("exception", start, None, [node]), self.attributes("[@@")), extension

    def value_item(self):
        """`val x : t` or `external x : t = "primitive"...`; the strings follow the type."""
        keyword = self.advance()
        extension, attributes = self.extension_and_attributes()
        name = self.value_name()
        self.expect(":")
        children = [self.poly_type()]
        if keyword.kind == "external":
            self.expect("=")
            children.append(self.string_node())
            while self.token.kind == "string":
                children.append(self.string_node())
        node = Node(keyword.kind, keyword.position, name, children)
        return attributed(node, [*attributes, *self.attributes("[@@")]), extension
