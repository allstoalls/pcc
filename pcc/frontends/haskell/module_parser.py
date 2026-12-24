"""Modules: the header, exports, imports and the top-level block."""
from ..source_tree import Node, SourceError
from .declaration_parser import DeclarationParser, group_clauses
from .parser_base import is_constructor_name

_NAME_KINDS = ("varid", "qvarid", "conid", "qconid")
_NAME_OPERATORS = ("varsym", "consym", "qvarsym", "qconsym")


class ModuleParser(DeclarationParser):
    def __init__(self, stream, extensions):
        super().__init__(stream, extensions)
        self.importing = True  # No declaration of the module was read yet.

    def module(self, pragmas):
        """The whole file. `pragmas` are the nodes that the scanner made of its header."""
        token = self.stream.current
        position, name, children = token.position, None, []
        if pragmas:
            children.append(Node("pragmas", pragmas[0].position, None, pragmas))
        if self.at_word("signature") and self.stream.after_current().kind in ("conid", "qconid"):
            raise SourceError(position, "module signatures are not supported",
                              code="haskell.unsupported.module-signature")
        if self.take("module"):
            name = self.module_name().text
            children += self.name_warning()
            if self.at("("):
                children.append(self.exports())
            self.expect("where")
        elif not self.at("{"):
            self.stream.open_file()
        items = self.block(self.top_item)
        if self.stream.current.kind != "eof":
            raise self.unexpected("a declaration")
        imports = [item for item in items if item.kind == "import"]
        if imports:
            children.append(Node("imports", imports[0].position, None, imports))
        rest = items[len(imports):]
        children.append(Node("declarations", rest[0].position if rest else position, None, group_clauses(rest)))
        return Node("module", position, name, children)

    def top_item(self):
        if self.importing and self.at("import"):
            return self.import_declaration()
        self.importing = False
        return self.top_declaration()

    def exports(self):
        position = self.expect("(").position
        if self.take(","):
            self.expect(")")
            return Node("exports", position)
        return Node("exports", position, None, self.listed(self.export))

    def listed(self, item):
        """Items separated by commas up to the closing parenthesis; one more comma may follow the last."""
        items = []
        while not self.at(")"):
            items.append(item())
            if not self.take(","):
                break
        self.expect(")")
        return items

    def export(self):
        """An exported name, module, pattern synonym or default declaration."""
        position, children = self.stream.current.position, self.name_warning()
        if self.take("module"):
            return Node("module-export", position, self.module_name().text, children)
        if self.take("default"):
            token = self.name(("conid", "qconid"), "a class name")
            return Node("default-export", position, token.text, children)
        node = self.listed_name("export")
        node.position = position
        node.children = children + node.children
        return node

    def listed_name(self, kind):
        """An entry of an export or import list with its namespace and members."""
        token, children = self.stream.current, []
        if self.at("type") or self.at("data"):
            self.need("ExplicitNamespaces", token.position, f"{token.text} before a name")
            children = self.namespace()
        elif self.take("pattern"):
            children.append(Node("namespace", token.position, token.text))
        name = self.name(_NAME_KINDS, "a name", _NAME_OPERATORS)
        if self.at("("):
            children.append(self.members(kind))
        return Node(kind, token.position, name.text, children)

    def members(self, kind):
        position = self.expect("(").position
        items = self.listed(self.listed_member)
        if len(items) > 1:
            for item in items:
                if item.kind == "all":
                    if kind != "export":
                        raise SourceError(item.position, ".. must stand alone in an import")
                    self.need("PatternSynonyms", item.position, ".. next to other names")
        return Node("members", position, None, items)

    def listed_member(self):
        token = self.stream.current
        if self.take(".."):
            return Node("all", token.position)
        children = self.namespace()
        name = self.name(_NAME_KINDS, "a name", _NAME_OPERATORS)
        return Node("con" if is_constructor_name(name.text) else "var", token.position, name.text, children)

    def import_declaration(self):
        position, children = self.expect("import").position, []
        token = self.stream.current
        if token.kind == "pragma" and token.text == "SOURCE":
            self.stream.advance()
            self.expect_pragma_end()
            children.append(Node("source", token.position))
        level = self.import_level(children)
        if self.at_word("safe"):
            children.append(Node("safe", self.stream.advance().position))
        qualified = self.at_word("qualified")
        if qualified:
            children.append(Node("qualified", self.stream.advance().position))
        if self.stream.current.kind == "string":
            package = self.string()
            self.need("PackageImports", package.position, "the package of an import")
            children.append(Node("package", package.position, package.value))
        name = self.module_name().text
        if not level:
            self.import_level(children)
        if self.at_word("qualified"):
            self.need("ImportQualifiedPost", self.stream.current.position, "qualified after the module name")
            if qualified:
                raise SourceError(self.stream.current.position, "qualified is written twice")
            children.append(Node("qualified", self.stream.advance().position))
        if self.take_word("as"):
            alias = self.module_name()
            children.append(Node("as", alias.position, alias.text))
        hiding = self.at_word("hiding")
        if hiding:
            self.stream.advance()
        if self.at("(") or hiding:
            children.append(self.import_list("hiding" if hiding else "names"))
        return Node("import", position, name, children)

    def import_level(self, children):
        token = self.stream.current
        if "ExplicitLevelImports" in self.extensions and (self.at_word("splice") or self.at_word("quote")):
            self.stream.advance()
            children.append(Node("level", token.position, token.text))
            return True
        return False

    def import_list(self, kind):
        position = self.expect("(").position
        return Node(kind, position, None, self.listed(self.imported))

    def imported(self):
        position = self.stream.current.position
        if self.take("module"):
            return Node("module-import", position, self.module_name().text)
        return self.listed_name("name")
