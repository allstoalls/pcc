"""Classes, functions, interfaces, enums, namespaces, imports and exports."""
from ..source_tree import Node, SourceError
from .expressions import ExpressionParser
from .patterns import ACCESSIBILITY

MEMBER_MODIFIERS = ("public", "private", "protected", "static", "abstract", "override", "readonly", "declare",
                    "accessor", "async")
METHOD_MODIFIERS = ACCESSIBILITY + ("static", "abstract", "override", "async")
MODIFIERS_BY_MEMBER = {
    "constructor": ACCESSIBILITY,
    "method": METHOD_MODIFIERS,
    "getter": METHOD_MODIFIERS[:-1],
    "setter": METHOD_MODIFIERS[:-1],
    "property": MEMBER_MODIFIERS[:-1],
    "index_signature": ("static", "readonly"),
}


class DeclarationParser(ExpressionParser):

    # What a statement starts with.

    def starts_declaration(self):
        """Whether the word at the token starts a declaration and is not an ordinary name."""
        text = self.token.text
        if text in ("function", "class", "enum", "const", "var", "import", "export"):
            return True
        if text not in ("let", "using", "await", "interface", "type", "namespace", "module", "global", "abstract",
                        "declare", "async"):
            return False
        following = self.peek()
        if text == "let":
            return self.names_something(following) or following.text in ("[", "{")
        if following.first:
            return False
        if text == "using":
            return self.names_something(following)
        if text in ("interface", "type", "namespace"):
            return self.names_something(following)
        if text == "module":
            return self.names_something(following) or following.kind == "string"
        if text == "global":
            return following.text == "{"
        if text == "abstract":
            return following.text == "class"
        if text == "async":
            return following.text == "function"
        state = self.mark()
        self.advance()
        if text == "await":
            found = self.at("using") and self.starts_declaration()
        else:
            found = self.starts_declaration() and not self.at("export")
        self.reset(state)
        return found

    def parse_declaration(self, position, children):
        """The declaration at the token, whose decorators and first modifiers are already in `children`."""
        saved = self.ambient
        while self.token.text in ("declare", "abstract", "async"):
            if self.at("declare"):
                self.ambient = True
            elif self.at("async") and self.ambient:
                raise self.unexpected("a declaration without 'async' in an ambient context")
            self.append_modifier(children)
        text = self.token.text
        if text == "const" and self.peek().text == "enum":
            children.append(self.modifier())
            text = "enum"
        if text != "class":
            self.check_undecorated(children)
        if text in ("var", "let", "const", "using", "await"):
            node = self.parse_variables(position, children)
            self.end_statement()
        elif text == "function":
            node = self.parse_function_declaration(position, children)
        elif text == "class":
            node = self.parse_class("class_declaration", position, children, needs_name=True)
        elif text == "interface":
            node = self.parse_interface(position, children)
        elif text == "type":
            node = self.parse_type_alias(position, children)
        elif text == "enum":
            node = self.parse_enum(position, children)
        elif text == "import":
            node = self.parse_import(position, children)
        elif text in ("namespace", "module", "global"):
            node = self.parse_namespace(position, children)
        else:
            raise self.unexpected("a declaration")
        self.ambient = saved
        return node

    def check_undecorated(self, children):
        if any(child.kind == "decorator" for child in children):
            raise self.unexpected("a class after the decorator")

    # Variables.

    def parse_variables(self, position, children, *, in_for=False):
        """`let a = 1, b: T`. The value is the keyword, or `await using`."""
        keyword = self.advance().text
        if keyword == "await":
            self.advance()
            keyword = "await using"
        resource = keyword in ("using", "await using")
        while True:
            if resource and not self.at_identifier():
                raise self.unexpected("a name")
            children.append(self.parse_variable(keyword, in_for))
            if not self.accept(","):
                break
        return Node("variables", position, keyword, children)

    def parse_variable(self, keyword, in_for):
        position = self.token.position
        target = self.parse_binding_target()
        children = [target]
        definite = target.kind == "identifier" and self.parse_definite(children)
        self.parse_type_annotation(children)
        if self.at("=") and not definite:
            self.parse_initializer(children)
        elif not self.ambient and not (in_for and (self.at("of") or self.at("in"))):
            if keyword in ("const", "using", "await using") or target.kind != "identifier":
                raise self.unexpected("an initializer")
        return Node("variable", position, None, children)

    def parse_definite(self, children):
        """The `!` after a name, which promises a value and needs a type instead of an initializer."""
        if not self.at("!") or self.token.first:
            return False
        children.append(Node("definite", self.advance().position))
        if not self.at(":"):
            raise self.unexpected("a type annotation after '!'")
        return True

    # Functions.

    def parse_function_declaration(self, position, children, *, needs_name=True):
        """A function with its body, or an overload or ambient signature without one."""
        is_async = any(child.kind == "modifier" and child.value == "async" for child in children)
        start = self.expect("function").position
        generator = "generator" if self.accept("*") else None
        if needs_name or not (self.at("(") or self.at_less()):
            children.append(self.identifier())
        self.parse_optional_body(children, is_async, generator is not None)
        return self.code("function_declaration", position, generator, children, start)

    def parse_optional_body(self, children, is_async, is_generator, *, constructor=False):
        """A signature, and a block or the end of the statement."""
        saved = self.awaits, self.yields, self.top_level
        self.awaits, self.yields, self.top_level = is_async, is_generator, False
        if constructor:
            children.append(self.parse_parameters(implementation=True, constructor=True))
        else:
            self.parse_signature(children, implementation=True)
        if self.at("{"):
            if self.ambient:
                raise self.unexpected("';', because an ambient function has no body")
            children.append(self.parse_function_body(is_async, is_generator))
        else:
            for child in children:
                if child.kind == "parameters":
                    self.check_signature_parameters(child)
            self.end_statement()
        self.awaits, self.yields, self.top_level = saved

    def check_signature_parameters(self, parameters):
        for parameter in parameters.children:
            for child in parameter.children:
                if child.kind == "initializer":
                    raise SourceError(child.position, "a parameter of a signature cannot have an initializer")

    # Classes.

    def parse_decorators(self):
        """`@name.member<Type>(arguments)` or `@(expression)`, any number of them."""
        decorators = []
        while self.at("@"):
            position = self.advance().position
            if self.at("("):
                node = self.parse_primary()
            else:
                node = self.identifier()
                while self.at(".") or self.at("!"):
                    if self.advance().text == "!":
                        node = Node("non_null", node.position, None, [node])
                    else:
                        node = Node("member", node.position, None, [node, self.parse_property(node)])
                children = [node]
                if self.at_less():
                    children.append(self.parse_type_arguments())
                if self.at("(") or len(children) > 1:
                    children.append(self.parse_arguments())
                    node = Node("call", node.position, None, children)
            decorators.append(Node("decorator", position, None, [node]))
        return decorators

    def parse_class(self, kind, position, children, *, needs_name=False):
        start = self.expect("class").position
        names_class = self.at_identifier()
        if self.at("implements"):  # `class implements A {}` has no name.
            names_class = not self.names_something(self.peek())
        if names_class or needs_name:
            children.append(self.identifier())
        if self.at_less():
            children.append(self.parse_type_parameters())
        if self.at("extends"):
            children.append(Node("extends", self.advance().position, None, [self.parse_superclass()]))
        if self.at("implements"):
            children.append(self.parse_heritage("implements"))
        abstract = any(child.kind == "modifier" and child.value == "abstract" for child in children)
        children.append(self.parse_class_body(abstract))
        return self.code(kind, position, None, children, start)

    def parse_superclass(self):
        node = self.parse_left_hand_side()
        children = [node]
        if node.kind == "instantiation":
            children = node.children
        elif self.at_less():
            children.append(self.parse_type_arguments())
        return Node("heritage", node.position, None, children)

    def parse_heritage(self, kind):
        """`extends` or `implements` with a list of type names."""
        node = Node(kind, self.advance().position)
        while True:
            name = self.parse_entity_name()
            children = [name]
            if self.at_less():
                children.append(self.parse_type_arguments())
            node.children.append(Node("heritage", name.position, None, children))
            if not self.accept(","):
                return node

    def parse_class_body(self, abstract):
        node = Node("class_body", self.expect("{").position)
        saved = self.allows_in, self.pending_default
        self.allows_in, self.pending_default = True, None
        while not self.at("}"):
            if self.at(";"):
                node.children.append(Node("empty", self.advance().position))
            else:
                node.children.append(self.parse_class_member(abstract))
        self.expect("}")
        self.allows_in, self.pending_default = saved
        return node

    def parse_class_member(self, abstract):
        position = self.token.position
        if self.at("static") and self.peek().text == "{":
            self.advance()
            return Node("static_block", position, None, [self.parse_static_block()])
        children = self.parse_decorators()
        while self.token.text in MEMBER_MODIFIERS and self.at_member_modifier(children):
            self.append_modifier(children)
        node = self.parse_modified_member(position, children)
        for child in children:
            if child.kind == "modifier":
                if child.value not in MODIFIERS_BY_MEMBER[node.kind]:
                    name = node.kind.replace("_", " ")
                    raise SourceError(child.position, f"a {name} cannot have the modifier '{child.value}'")
                if child.value == "abstract":
                    self.check_abstract_member(child, children, abstract)
        return node

    def at_member_modifier(self, children):
        """Whether the word is a modifier, because a member name still follows it."""
        following = self.peek()
        if self.at("static"):
            if any(child.kind == "modifier" and child.value == "static" for child in children):
                return False
        elif following.first:
            return False
        return self.starts_member_name(following) or following.text == "*"

    def check_abstract_member(self, modifier, children, abstract):
        if not abstract:
            raise SourceError(modifier.position, "an abstract member needs an abstract class")
        for child in children:
            if child.kind == "block":
                raise SourceError(child.position, "an abstract member cannot have a body")
            if child.kind == "initializer":
                raise SourceError(child.position, "an abstract member cannot have an initializer")

    def parse_static_block(self):
        saved, self.returns = self.returns, False
        node = self.parse_member_scope(self.parse_block)
        self.returns = saved
        return node

    def parse_member_scope(self, parse):
        """Parse outside the function and the module around the class: no `await` and no `yield`."""
        saved = self.awaits, self.yields, self.top_level, self.container
        self.awaits = self.yields = self.top_level = False
        node = parse()
        self.awaits, self.yields, self.top_level, self.container = saved
        return node

    def parse_modified_member(self, position, children):
        if (self.at("get") or self.at("set")) and self.starts_member_name(self.peek()):
            return self.parse_class_accessor(position, children)
        if self.at("[") and self.at_index_signature():
            node = self.parse_index_signature(position, children)
            self.end_statement()
            return node
        start = self.token.position
        generator = "generator" if self.accept("*") else None
        name = self.parse_member_name(private=True)
        self.check_private_name(name, children)
        is_constructor = generator is None and name.kind != "computed_name" and name.value == "constructor"
        if is_constructor:
            self.parse_optional_body(children, False, False, constructor=True)
            return Node("constructor", position, None, children)
        children.append(name)
        if self.at("?"):
            children.append(Node("optional", self.advance().position))
        if generator or self.at("(") or self.at_less():
            is_async = any(child.kind == "modifier" and child.value == "async" for child in children)
            self.parse_optional_body(children, is_async, generator is not None)
            return self.code("method", position, generator, children, start)
        definite = children[-1] is name and self.parse_definite(children)
        self.parse_type_annotation(children)
        if self.at("=") and not definite:
            assign = self.advance().position
            value = self.parse_member_scope(self.parse_assignment)
            children.append(Node("initializer", assign, None, [value]))
        self.end_statement()
        return Node("property", position, None, children)

    def check_private_name(self, name, children):
        if name.kind != "private_name":
            return
        if name.value == "#constructor":
            raise SourceError(name.position, "'#constructor' is a reserved name")
        for child in children:
            if child.kind == "modifier" and child.value in ACCESSIBILITY + ("abstract", "declare"):
                raise SourceError(child.position, f"a private name cannot have the modifier '{child.value}'")

    def parse_class_accessor(self, position, children):
        start = self.advance()
        kind = "getter" if start.text == "get" else "setter"
        name = self.parse_member_name(private=True)
        self.check_private_name(name, children)
        if name.kind == "identifier" and name.value == "constructor":
            raise SourceError(name.position, "a constructor cannot be an accessor")
        children.append(name)
        self.parse_optional_body(children, False, False)
        self.check_accessor(kind, children)
        return self.code(kind, position, None, children, start.position)

    # Types with a name.

    def parse_interface(self, position, children):
        self.expect("interface")
        children.append(self.identifier())
        if self.at_less():
            children.append(self.parse_type_parameters())
        if self.at("extends"):
            children.append(self.parse_heritage("extends"))
        children.append(self.parse_object_type())
        return Node("interface", position, None, children)

    def parse_type_alias(self, position, children):
        self.expect("type")
        children.append(self.identifier())
        if self.at_less():
            children.append(self.parse_type_parameters())
        self.expect("=")
        children.append(self.parse_aliased_type())
        self.end_statement()
        return Node("type_alias", position, None, children)

    def parse_aliased_type(self):
        """The type of an alias. `intrinsic` alone stands for a type the compiler provides."""
        if self.at("intrinsic"):
            if self.peek().text != ".":
                return Node("keyword_type", self.advance().position, "intrinsic")
        return self.parse_type()

    def parse_enum(self, position, children):
        self.expect("enum")
        children.append(self.identifier())
        self.expect("{")
        while not self.at("}"):
            name = self.parse_member_name()
            computed = name.kind == "computed_name" and name.children[0]
            if name.kind in ("number", "bigint") or computed and computed.kind not in ("string", "template"):
                raise SourceError(name.position, "the name of an enum member must be a word or a string")
            member = Node("enum_member", name.position, None, [name])
            self.parse_initializer(member.children)
            children.append(member)
            if not self.accept(","):
                break
        self.expect("}")
        return Node("enum", position, None, children)

    def parse_namespace(self, position, children):
        """`namespace A.B {}`, `module "name" {}` or `global {}`. The value is the keyword."""
        keyword = self.token
        if keyword.text == "global":
            children.append(self.identifier())
        else:
            self.advance()
            if keyword.text == "module" and self.token.kind == "string":
                if not self.ambient:
                    raise SourceError(keyword.position, "a module with a quoted name needs 'declare'")
                children.append(self.literal())
            else:
                children.append(self.parse_entity_name())
        if children[-1].kind == "string" and not self.at("{"):
            self.end_statement()
            return Node("namespace", position, keyword.text, children)
        saved = self.awaits, self.top_level, self.returns
        self.awaits = self.top_level = self.returns = False
        children.append(self.parse_block("namespace"))
        self.awaits, self.top_level, self.returns = saved
        return Node("namespace", position, keyword.text, children)

    # Imports and exports.

    def check_container(self, position):
        if self.container == "block":
            raise SourceError(position, "an import or export must be at the top level of a file or namespace")

    def parse_import(self, position, children):
        """`import a, { b as c } from "module"` or `import a = b.c`. The value is `type` or `defer`."""
        self.check_container(position)
        self.expect("import")
        if self.token.kind == "string":
            return self.finish_import(position, None, children)
        phase = None
        if self.at("type") and self.at_import_phase():
            phase = self.advance().text
        elif self.at("defer") and self.peek().text == "*":
            phase = self.advance().text
        if self.at_identifier():
            name = self.identifier()
            if self.at("="):
                return self.parse_import_equals(position, phase, children, name)
            children.append(Node("default_import", name.position, None, [name]))
            if self.at("from"):
                return self.finish_import_from(position, phase, children)
            self.expect(",")
            if phase:
                raise SourceError(position, "a type-only import has either a default name or a list")
        if self.at("*"):
            star = self.advance().position
            self.expect("as")
            children.append(Node("namespace_import", star, None, [self.identifier()]))
        else:
            children.append(self.parse_specifiers("named_imports", "import_specifier", phase == "type"))
        return self.finish_import_from(position, phase, children)

    def at_import_phase(self):
        """Whether the `type` after `import` makes it type-only and is not the imported name."""
        following = self.peek()
        if following.text in ("{", "*"):
            return True
        if not self.names_something(following):
            return False
        if following.text != "from":
            return True
        state = self.mark()  # `import type from "a"` or `import type from from "a"`.
        self.advance()
        found = self.peek().text in ("from", "=")
        self.reset(state)
        return found

    def finish_import_from(self, position, phase, children):
        self.expect("from")
        return self.finish_import(position, phase, children)

    def finish_import(self, position, phase, children):
        self.module = self.module or self.container == "file"
        self.finish_module_name(children)
        return Node("import", position, phase, children)

    def finish_module_name(self, children):
        children.append(self.string("a module name"))
        if self.at("with") or self.at("assert") and not self.token.first:
            children.append(self.parse_import_attributes(self.advance()))
        self.end_statement()

    def parse_import_equals(self, position, phase, children, name):
        """`import a = require("module")` or `import a = b.c`."""
        self.expect("=")
        children.append(name)
        if self.at("require") and self.peek().text == "(":
            self.module = self.module or self.container == "file"
            start = self.advance().position
            self.expect("(")
            children.append(Node("external_module", start, None, [self.string("a module name")]))
            self.expect(")")
        else:
            children.append(self.parse_entity_name())
        self.end_statement()
        return Node("import_equals", position, phase, children)

    def parse_specifiers(self, list_kind, kind, type_only):
        """`{ a, b as c, type d }`. A specifier has the outer name, and the local one after `as`."""
        node = Node(list_kind, self.expect("{").position)
        while not self.at("}"):
            node.children.append(self.parse_specifier(kind, type_only))
            if not self.accept(","):
                break
        self.expect("}")
        return node

    def parse_specifier(self, kind, type_only):
        position, phase = self.token.position, None
        if self.at("type") and self.at_type_specifier():
            self.advance()
            phase = "type"
            if type_only:
                raise SourceError(position, "'type' is already written before the list")
        names = [self.token]
        children = [self.parse_module_name()]
        if self.accept("as"):
            names.append(self.token)
            children.append(self.parse_module_name())
        if kind == "import_specifier" and not self.names_something(names[-1]):
            raise SourceError(names[-1].position, "an import needs a local name")
        return Node(kind, position, phase, children)

    def parse_module_name(self):
        """The name of an export: a word or a string."""
        return self.literal() if self.token.kind == "string" else self.word()

    def at_type_specifier(self):
        """Whether the `type` in an import or export list is a modifier.

        `type`, `type as x` and `type as as x` name an export called `type`.
        `type x`, `type as` and `type as as` mark an export, the last two one called `as`.
        """
        state = self.mark()
        self.advance()
        found = self.at_word() or self.token.kind == "string"
        if found and self.accept("as"):
            if self.accept("as"):
                found = self.at_word() or self.token.kind == "string"
            else:
                found = not (self.at_word() or self.token.kind == "string")
        self.reset(state)
        return found

    def parse_export(self, position, children):
        """An `export`, whose decorators are in `children`."""
        export = self.modifier()
        if children and not (self.at("default") or self.at("class") or self.at("abstract")):
            raise self.unexpected("a class after the decorator")
        self.check_container(position)
        text = self.token.text
        self.module = self.module or self.container == "file" and text != "as"
        if text == "=":
            self.advance()
            node = Node("export_assignment", position, None, [self.parse_assignment()])
            self.end_statement()
            return node
        if text == "as":
            self.advance()
            self.expect("namespace")
            node = Node("export_as_namespace", position, None, [self.identifier()])
            self.end_statement()
            return node
        phase = None
        if text == "type" and self.peek().text in ("{", "*"):
            phase = self.advance().text
        if self.at("{") or self.at("*"):
            return self.parse_export_list(position, phase)
        children.append(export)
        if text == "default":
            children.append(self.modifier())
            return self.parse_export_default(position, children)
        if text == "@":
            children += self.parse_decorators()
        if not self.starts_declaration() or self.token.text in ("export", "using", "await"):
            raise self.unexpected("a declaration")
        return self.parse_declaration(position, children)

    def parse_export_list(self, position, phase):
        if self.at("*"):
            star = self.advance().position
            names = [self.parse_module_name()] if self.accept("as") else []
            children = [Node("export_all", star, None, names)]
            self.expect("from")
            self.finish_module_name(children)
            return Node("export", position, phase, children)
        node = self.parse_specifiers("named_exports", "export_specifier", phase == "type")
        children = [node]
        if self.accept("from"):
            self.finish_module_name(children)
            return Node("export", position, phase, children)
        for specifier in node.children:
            local = specifier.children[0]
            if local.kind == "string":
                raise SourceError(local.position, "an export without 'from' needs a local name")
        self.end_statement()
        return Node("export", position, phase, children)

    def parse_export_default(self, position, children):
        text = self.token.text
        if text == "@":
            self.check_undecorated(children)
            children += self.parse_decorators()
            text = self.token.text
        following = self.peek()
        if text == "function" or text == "async" and following.text == "function" and not following.first:
            if text == "async":
                children.append(self.modifier())
            return self.parse_function_declaration(position, children, needs_name=False)
        if text == "class" or text == "abstract" and following.text == "class" and not following.first:
            if text == "abstract":
                children.append(self.modifier())
            return self.parse_class("class_declaration", position, children)
        self.check_undecorated(children)
        if text == "interface" and self.names_something(following) and not following.first:
            return self.parse_interface(position, children)
        node = Node("export_default", position, None, [self.parse_assignment()])
        self.end_statement()
        return node
