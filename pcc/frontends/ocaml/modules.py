"""Structures, signatures, module expressions and module types."""
from pcc.frontends.source_tree import Node, SourceError
from pcc.frontends.ocaml.classes import ClassParser
from pcc.frontends.ocaml.cursor import SIGNATURE_ITEM_START, attributed, moved
from pcc.frontends.ocaml.expressions import EXPRESSION_START

# Loosest first: `S with ...`, `S -> T`, `S [@a]`.
WITH, ARROW, ATTRIBUTE = 1, 2, 3


class ModuleParser(ClassParser):
    """The items of structures and signatures, and the module language.

    Items: eval(expression), value "rec"(binding...), val, external, type,
    type_substitution, type_extension, exception, module "M"(module expression),
    module_declaration "M"(module type), module_alias "M"(path),
    module_substitution "M"(path), rec_module(...), module_type "S"(type?),
    module_type_substitution, open(modifier?, module or path), include, class,
    class_type, extension_item and floating_attribute. `;;` only separates.

    Module expressions: module_name (a path), structure, functor(parameter...,
    body), module_apply(functor, argument), module_apply_unit(functor),
    module_constraint(module, type), unpack(expression), extension.
    Module types: module_type_name, signature, functor_type(parameter..., result),
    module_type_of(module), module_with(type, constraint...), extension.
    A parameter is functor_param "X"(module type) or functor_unit for `()`;
    `S -> T` has the parameter "_".

    package(path, with_type...) is the type of a first-class module.
    """

    def implementation(self):
        return self.whole_file("implementation", self.structure_items())

    def interface(self):
        return self.whole_file("interface", self.signature_items())

    def whole_file(self, kind, items):
        if self.token.kind != "eof":
            self.unexpected("a declaration" if kind == "interface" else "a definition or `;;`")
        return Node(kind, self.tokens[0].position, None, items)

    # Items

    def structure_items(self):
        """The items up to the first token that cannot start one; the caller checks that token."""
        items = []
        separated = True  # An expression may stand at the start and after `;;`.
        while True:
            token = self.token
            if self.accept(";;"):
                separated = True
                continue
            if token.kind == "let":
                header = self.let_header(local=separated)
                node, extension, attributes = header
                if node.kind == "local_declaration" or (separated and self.token.kind == "in"):
                    self.expect("in")
                    items.append(self.evaluated(self.sequence(header)))
                else:
                    node.kind = "value"
                    items.append(self.item(node, extension, "structure"))
            elif token.kind in SIGNATURE_ITEM_START:
                items.append(self.structure_item())
            elif separated and token.kind in EXPRESSION_START:
                items.append(self.evaluated(self.sequence()))
            else:
                return items
            separated = False

    def evaluated(self, node):
        return attributed(Node("eval", node.position, None, [node]), self.attributes("[@@"))

    def item(self, node, extension, container):
        """An item, inside `[%%name ...]` when its keyword carries `%name`."""
        if extension is None:
            return node
        return Node("extension_item", node.position, extension, [Node(container, node.position, None, [node])])

    def local_item(self):
        return self.structure_item(local=True)

    def structure_item(self, local=False):
        kind = self.token.kind
        if kind == "module":
            found = self.module_item()
        elif kind == "open":
            found = self.open_item(signature=False)
        elif kind == "include" and not local:
            found = self.include_item(signature=False)
        else:
            return self.common_item("structure")
        return self.item(found[0], found[1], "structure")

    def common_item(self, container):
        """The items with the same form in structures and signatures."""
        kind = self.token.kind
        signature = container == "signature"
        if kind == "[@@@":
            return self.attribute("floating_attribute")
        if kind == "[%%" or kind == "quoted_item":
            return attributed(self.extension("extension_item"), self.attributes("[@@"))
        if kind == "type":
            found = self.type_item(signature)
        elif kind == "exception":
            found = self.exception_item(signature)
        elif kind == "val" or kind == "external":
            found = self.value_item()
        elif kind == "class":
            found = self.class_item(signature)
        else:
            self.unexpected("a declaration")
        return self.item(found[0], found[1], container)

    def signature_items(self):
        items = []
        while self.token.kind in SIGNATURE_ITEM_START:
            if self.accept(";;"):
                continue
            kind = self.token.kind
            if kind == "module":
                found = self.module_declaration_item()
            elif kind == "open":
                found = self.open_item(signature=True)
            elif kind == "include":
                found = self.include_item(signature=True)
            else:
                items.append(self.common_item("signature"))
                continue
            items.append(self.item(found[0], found[1], "signature"))
        return items

    def open_item(self, signature):
        """`open M`; in a structure any module expression may be opened."""
        start = self.advance().position
        modifiers = self.modifiers(("!",))
        extension, attributes = self.extension_and_attributes()
        body = self.path("uident") if signature else self.module_expression()
        node = Node("open", start, None, [*modifiers, body])
        return attributed(node, [*attributes, *self.attributes("[@@")]), extension

    def include_item(self, signature):
        start = self.advance().position
        extension, attributes = self.extension_and_attributes()
        body = self.module_type() if signature else self.module_expression()
        return attributed(Node("include", start, None, [body]), [*attributes, *self.attributes("[@@")]), extension

    def module_type_item(self, start, signature):
        """`module type S = T` after its two keywords; in a signature also `module type S := T`."""
        extension, attributes = self.extension_and_attributes()
        name = self.ident()
        kind = "module_type"
        children = []
        if signature and self.accept(":="):
            kind = "module_type_substitution"
            children.append(self.module_type())
        elif self.accept("="):
            children.append(self.module_type())
        return attributed(Node(kind, start, name, children), [*attributes, *self.attributes("[@@")]), extension

    def module_item(self):
        """`module M (X : S) : T = E`, `module rec` or `module type`."""
        start = self.advance().position
        if self.accept("type"):
            return self.module_type_item(start, signature=False)
        extension, attributes = self.extension_and_attributes()
        recursive = self.accept("rec")
        bindings = []
        while True:
            position = self.token.position if recursive else start
            node = Node("module", position, self.module_name(), [self.module_binding()])
            bindings.append(attributed(node, [*attributes, *self.attributes("[@@")]))
            if not recursive:
                return bindings[0], extension
            if not self.accept("and"):
                return Node("rec_module", start, None, bindings), extension
            attributes = self.attributes()

    def module_binding(self):
        start = self.token.position
        parameters = []
        while self.token.kind == "(":
            parameters.append(self.functor_parameter())
        constraint = self.module_type() if self.accept(":") else None
        self.expect("=")
        body = self.module_expression()
        if constraint is not None:
            body = Node("module_constraint", body.position, None, [body, constraint])
        return Node("functor", start, None, [*parameters, body]) if parameters else body

    def module_declaration_item(self):
        """`module M (X : S) : T`, `module M = N`, `module M := N`, `module rec` or `module type`."""
        start = self.advance().position
        if self.accept("type"):
            return self.module_type_item(start, signature=True)
        extension, attributes = self.extension_and_attributes()
        if self.accept("rec"):
            declarations = []
            while True:
                position = self.token.position
                name = self.module_name()
                self.expect(":")
                node = Node("module_declaration", position, name, [self.module_type()])
                declarations.append(attributed(node, [*attributes, *self.attributes("[@@")]))
                if not self.accept("and"):
                    return Node("rec_module", start, None, declarations), extension
                attributes = self.attributes()
        anonymous = self.token.kind == "_"
        name = self.module_name()
        if self.accept("="):
            node = Node("module_alias", start, name, [self.path("uident", functors=False)])
        elif not anonymous and self.accept(":="):
            node = Node("module_substitution", start, name, [self.path("uident")])
        else:
            position = self.token.position
            parameters = []
            while self.token.kind == "(":
                parameters.append(self.functor_parameter())
            self.expect(":")
            body = self.module_type()
            if parameters:
                body = Node("functor_type", position, None, [*parameters, body])
            node = Node("module_declaration", start, name, [body])
        return attributed(node, [*attributes, *self.attributes("[@@")]), extension

    def functor_parameter(self):
        """`(X : S)`, `(_ : S)` or `()`."""
        opening = self.expect("(")
        if self.accept(")"):
            return Node("functor_unit", opening.position)
        name = self.module_name()
        self.expect(":")
        node = Node("functor_param", opening.position, name, [self.module_type()])
        self.close(")", opening)
        return node

    # Module expressions

    def module_expression(self):
        token = self.token
        kind, start = token.kind, token.position
        if kind == "functor":
            self.advance()
            attributes = self.attributes()
            parameters = [self.functor_parameter()]
            while self.token.kind == "(":
                parameters.append(self.functor_parameter())
            self.expect("->")
            node = Node("functor", start, None, [*parameters, self.module_expression()])
            return attributed(node, attributes)
        if kind == "struct":
            self.advance()
            attributes = self.attributes()
            node = attributed(Node("structure", start, None, self.structure_items()), attributes)
            self.close("end", token)
        elif kind == "uident":
            path = self.path("uident", functors=False)
            node = Node("module_name", start, path.value, path.children)
        elif kind == "[%" or kind == "quoted_extension":
            node = self.extension()
        elif kind == "(":
            node = self.parenthesized_module()
        else:
            self.unexpected("a module")
        while True:
            if self.token.kind == "[@":
                node = attributed(node, self.attributes())
            elif self.token.kind == "(" and self.peek() == ")":
                self.advance()
                self.advance()
                node = Node("module_apply_unit", start, None, [node])
            elif self.token.kind == "(":
                node = Node("module_apply", start, None, [node, self.parenthesized_module()])
            else:
                return node

    def parenthesized_module(self):
        """`(M)`, `(M : S)` or `(val e : S :> T)`."""
        opening = self.advance()
        start = opening.position
        if self.accept("val"):
            attributes = self.attributes()
            node = self.expression()
            if self.token.kind == ":" or self.token.kind == ":>":
                position, types = self.token.position, []
                if self.accept(":"):
                    types.append(self.package_as_type())
                kind = "constraint"
                if self.accept(":>"):
                    kind = "coerce"
                    types.append(self.package_as_type())
                node = Node(kind, position if node is None else node.position, None, [node, *types])
            node = attributed(Node("unpack", start, None, [node]), attributes)
        else:
            node = self.module_expression()
            if self.accept(":"):
                node = Node("module_constraint", start, None, [node, self.module_type()])
        self.close(")", opening)
        return moved(node, start)

    def package_as_type(self):
        node = self.package()
        return Node("type_package", node.position, None, [node])

    # Module types

    def module_type(self, minimum=WITH):
        node = self.module_type_operand()
        while True:
            kind = self.token.kind
            if kind == "[@":
                node = attributed(node, self.attributes())
            elif kind == "->" and minimum <= ARROW:
                self.advance()
                parameter = Node("functor_param", node.position, "_", [node])
                node = Node("functor_type", node.position, None, [parameter, self.module_type()])
            elif kind == "with" and minimum <= WITH:
                self.advance()
                constraints = [self.with_constraint()]
                while self.accept("and"):
                    constraints.append(self.with_constraint())
                node = Node("module_with", node.position, None, [node, *constraints])
            else:
                return node

    def module_type_operand(self):
        token = self.token
        kind, start = token.kind, token.position
        if kind == "functor" or (kind == "(" and (self.peek() == ")" or (self.peek(2) == ":"
                                                                       and self.peek() in ("uident", "_")))):
            attributes = self.attributes() if self.accept("functor") else []
            parameters = [self.functor_parameter()]
            while self.token.kind == "(":
                parameters.append(self.functor_parameter())
            self.expect("->")
            node = Node("functor_type", start, None, [*parameters, self.module_type()])
            return attributed(node, attributes)
        if kind == "sig":
            self.advance()
            attributes = self.attributes()
            node = Node("signature", start, None, self.signature_items())
            self.close("end", token)
            return attributed(node, attributes)
        if kind == "module":
            self.advance()
            self.expect("type")
            self.expect("of")
            attributes = self.attributes()
            return attributed(Node("module_type_of", start, None, [self.module_expression()]), attributes)
        if kind == "(":
            self.advance()
            node = moved(self.module_type(), start)
            self.close(")", token)
            return node
        if kind == "[%" or kind == "quoted_extension":
            return self.extension()
        if kind != "uident" and kind != "lident":
            self.unexpected("a module type")
        return self.path("ident", "module_type_name")

    def with_constraint(self):
        """with_type(path, type_param..., modifier "private"?, type, type_equation...), with_type_substitution,
        with_module(path, path), with_module_substitution, with_module_type(path, module type) and
        with_module_type_substitution.
        """
        start = self.token.position
        if self.accept("type"):
            parameters = self.type_parameters()
            path = self.path("lident", functors=False)
            if self.accept(":="):
                children = [path, *parameters, self.plain_type()]
                return Node("with_type_substitution", start, None, children)
            self.expect("=")
            children = [path, *parameters]
            self.private_modifier(children)
            children.append(self.plain_type())
            self.type_equations(children)
            return Node("with_type", start, None, children)
        self.expect("module")
        module_type = self.accept("type")
        kind = "with_module_type" if module_type else "with_module"
        path = self.path("ident") if module_type else self.path("uident", functors=False)
        if self.accept(":="):
            kind += "_substitution"
            right = self.module_type(ARROW) if module_type else self.path("uident")
        else:
            self.expect("=")
            right = self.module_type(ATTRIBUTE) if module_type else self.path("uident")
        return Node(kind, start, None, [path, right])

    def package(self):
        """The module type of `(module S with type t = u)`."""
        start = self.token.position
        node = self.module_type()
        attributes = []
        if node.kind == "attributed":
            attributes, node = node.children[1:], node.children[0]
        constraints = []
        if node.kind == "module_with":
            constraints, node = node.children[1:], node.children[0]
        if node.kind != "module_type_name":
            raise SourceError(start, "a package type is a module type name, possibly with type constraints")
        for constraint in constraints:
            if constraint.kind != "with_type" or len(constraint.children) != 2:
                raise SourceError(constraint.position, "a package type only allows constraints of the form"
                                                       " `with type t = u`")
        path = Node("path", node.position, node.value, node.children)
        return attributed(Node("package", start, None, [path, *constraints]), attributes)
