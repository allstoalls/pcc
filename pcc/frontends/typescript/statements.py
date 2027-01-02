"""Statements and the whole file."""
from ..source_tree import Node, SourceError
from .declarations import DeclarationParser
from .expressions import is_after

# Kinds of declarations that need a block or the top level around them.
BLOCK_DECLARATIONS = ("class_declaration", "interface", "type_alias", "enum", "namespace", "import", "import_equals",
                      "export", "export_default", "export_assignment", "export_as_namespace")


class Parser(DeclarationParser):

    def __init__(self, text, filename, *, module_await=False):
        super().__init__(text, filename, module_await=module_await)
        self.statement_parsers = {
            "{": self.parse_block,
            ";": self.parse_empty,
            "if": self.parse_if,
            "do": self.parse_do,
            "while": self.parse_while,
            "for": self.parse_for,
            "continue": self.parse_jump,
            "break": self.parse_jump,
            "return": self.parse_return,
            "with": self.parse_with,
            "switch": self.parse_switch,
            "throw": self.parse_throw,
            "try": self.parse_try,
            "debugger": self.parse_debugger,
            "@": self.parse_decorated,
        }

    def parse_file(self):
        node = self.node("source_file")
        while self.token.kind != "end":
            node.children.append(self.parse_statement())
        node.value = "module" if self.module else "script"
        return node

    def parse_statement(self):
        """A statement or a declaration, as it stands in a list."""
        text = self.token.text
        parse = self.statement_parsers.get(text)
        if parse is not None:
            return parse()
        if self.at_word() and self.starts_declaration():
            position = self.token.position
            if text == "import":
                if self.peek().text in ("(", "."):
                    return self.parse_expression_statement()
            elif text == "export":
                return self.parse_export(position, [])
            return self.parse_declaration(position, [])
        return self.parse_expression_statement()

    def parse_nested_statement(self, *, allows_function=False):
        """The body of `if`, a loop or a label, which is not a place for declarations."""
        saved, self.container = self.container, "block"
        node = self.parse_statement()
        self.container = saved
        if (node.kind in BLOCK_DECLARATIONS or node.kind == "variables" and node.value != "var"
                or node.kind == "function_declaration" and not allows_function):
            raise SourceError(node.position, "a declaration needs a block here")
        return node

    def parse_expression_statement(self):
        node = self.parse_expression()
        if node.kind == "identifier" and self.accept(":"):
            body = self.parse_nested_statement(allows_function=True)
            return Node("labeled", node.position, None, [node, body])
        self.end_statement()
        return Node("expression_statement", node.position, None, [node])

    def parse_decorated(self):
        """A class with decorators, before or after its `export`."""
        position = self.token.position
        decorators = self.parse_decorators()
        if self.at("export"):
            return self.parse_export(position, decorators)
        return self.parse_declaration(position, decorators)

    def parse_block(self, container="block"):
        node = Node("block", self.expect("{").position)
        saved, self.container = self.container, container
        while not self.at("}"):
            if self.token.kind == "end":
                raise self.unexpected("'}'")
            node.children.append(self.parse_statement())
        self.container = saved
        self.advance()
        return node

    def parse_empty(self):
        return Node("empty", self.advance().position)

    def parse_debugger(self):
        node = Node("debugger", self.advance().position)
        self.end_statement()
        return node

    def parse_condition(self):
        self.expect("(")
        node = self.parse_expression()
        self.expect(")")
        return node

    # Conditions.

    def parse_if(self):
        """`if`. An `else if` chain is read in a loop and nested afterwards."""
        links, last = [], None
        while True:
            position = self.expect("if").position
            condition = self.parse_condition()
            consequent = self.parse_nested_statement(allows_function=True)
            if consequent.kind == "empty" and not self.source.filename.endswith((".js", ".jsx", ".cjs", ".mjs")):
                raise SourceError(consequent.position, "the body of an 'if' cannot be an empty statement")
            links.append((position, condition, consequent))
            if not self.accept("else"):
                break
            if not self.at("if"):
                last = self.parse_nested_statement(allows_function=True)
                break
        for position, condition, consequent in reversed(links):
            children = [condition, consequent]
            if last is not None:
                children.append(last)
            last = Node("if", position, None, children)
        return last

    def parse_switch(self):
        node = Node("switch", self.advance().position, None, [self.parse_condition()])
        self.expect("{")
        saved, self.container = self.container, "block"
        has_default = False
        while not self.at("}"):
            if self.at("default"):
                if has_default:
                    raise SourceError(self.token.position, "a switch has at most one default clause")
                has_default = True
                clause = Node("default", self.advance().position)
            else:
                clause = Node("case", self.expect("case").position, None, [self.parse_expression()])
            self.expect(":")
            while self.token.text not in ("case", "default", "}"):
                if self.token.kind == "end":
                    raise self.unexpected("'}'")
                clause.children.append(self.parse_statement())
            node.children.append(clause)
        self.container = saved
        self.expect("}")
        return node

    # Loops.

    def parse_do(self):
        position = self.advance().position
        body = self.parse_nested_statement()
        self.expect("while")
        condition = self.parse_condition()
        self.accept(";")  # Optional even without a line end.
        return Node("do_while", position, None, [body, condition])

    def parse_while(self):
        position = self.advance().position
        return Node("while", position, None, [self.parse_condition(), self.parse_nested_statement()])

    def parse_for(self):
        """The three-part `for`, whose missing parts are `omitted`, `for_in` or `for_of`."""
        position = self.advance().position
        waits = self.at("await")
        if waits:
            if not self.awaits and not self.top_level:
                raise self.unexpected("'(' outside an async function")
            self.advance()
        self.expect("(")
        saved, self.allows_in = self.allows_in, False
        start = self.token
        first = self.parse_for_start()
        self.allows_in = saved
        if self.at("of") and first.kind != "omitted" or waits:
            if start.text == "async" and first.kind == "identifier" and not waits:
                raise SourceError(start.position, "the target of 'for...of' cannot be 'async'")
            self.check_loop_target(first, "of")
            self.expect("of")
            children = [first, self.parse_assignment()]
            kind, value = "for_of", "await" if waits else None
        elif self.at("in") and first.kind != "omitted":
            self.check_loop_target(first, "in")
            self.advance()
            children = [first, self.parse_expression()]
            kind, value = "for_in", None
        else:
            self.check_pending_default()
            self.expect(";")
            test = self.node("omitted") if self.at(";") else self.parse_expression()
            self.expect(";")
            update = self.node("omitted") if self.at(")") else self.parse_expression()
            children = [first, test, update]
            kind, value = "for", None
        self.expect(")")
        children.append(self.parse_nested_statement())
        return Node(kind, position, value, children)

    def parse_for_start(self):
        if self.at(";"):
            return self.node("omitted")
        text = self.token.text
        if text in ("var", "let", "const") or text in ("using", "await") and self.starts_declaration():
            if text != "using" or not self.at_using_of():
                return self.parse_variables(self.token.position, [], in_for=True)
        self.pending_default = None
        node = self.parse_assignment_or_pattern()
        if self.at(","):
            self.check_pending_default()
            operands = [node]
            while self.accept(","):
                operands.append(self.parse_assignment())
            return Node("sequence", node.position, None, operands)
        return node

    def at_using_of(self):
        """Whether `using of` in a `for` head is a loop over the variable `using`."""
        if self.peek().text != "of":
            return False
        state = self.mark()
        self.advance()
        found = self.peek().text not in ("=", ";", ":")
        self.reset(state)
        return found

    def check_loop_target(self, node, word):
        """Raise unless a `for...of` or `for...in` can assign to the declaration or expression before the word."""
        if node.kind != "variables":
            self.pending_default = None
            self.check_pattern(node)
            return
        if len(node.children) != 1:
            raise SourceError(node.position, f"a 'for...{word}' declares one variable")
        for child in node.children[0].children:
            if child.kind in ("initializer", "type_annotation", "definite"):
                what = child.kind.replace("_", " ")
                raise SourceError(child.position, f"the variable of a 'for...{word}' cannot have {what}")

    # Jumps.

    def parse_jump(self):
        node = Node(self.token.text, self.advance().position)
        if not self.at_statement_end():
            node.children.append(self.identifier("a label"))
        self.end_statement()
        return node

    def parse_return(self):
        if not self.returns:
            raise SourceError(self.token.position, "a return must be inside a function")
        node = Node("return", self.advance().position)
        if not self.at_statement_end():
            node.children.append(self.parse_expression())
        self.end_statement()
        return node

    def parse_throw(self):
        position = self.advance().position
        if self.token.first:
            raise self.unexpected("an expression on the line of 'throw'")
        node = Node("throw", position, None, [self.parse_expression()])
        self.end_statement()
        return node

    def parse_with(self):
        position = self.advance().position
        return Node("with", position, None, [self.parse_condition(), self.parse_nested_statement()])

    def parse_try(self):
        node = Node("try", self.advance().position, None, [self.parse_block()])
        if self.at("catch"):
            clause = Node("catch", self.advance().position)
            if self.accept("("):
                target = self.parse_binding_target()
                children = [target]
                self.parse_type_annotation(children)
                clause.children.append(Node("variable", target.position, None, children))
                self.expect(")")
            clause.children.append(self.parse_block())
            node.children.append(clause)
        if self.at("finally"):
            node.children.append(Node("finally", self.advance().position, None, [self.parse_block()]))
        if len(node.children) == 1:
            raise self.unexpected("'catch' or 'finally'")
        return node


def read_file(text, filename, module_await, returns):
    """The parser, and either the tree or the first error."""
    parser = Parser(text, filename, module_await=module_await)
    parser.returns = returns
    try:
        return parser, parser.parse_file(), None
    except SourceError as error:
        if error.code is None and parser.arrow_failure is not None and is_after(parser.arrow_failure, error):
            error = parser.arrow_failure
        return parser, None, error
    except RecursionError:
        return parser, None, SourceError(parser.token.position, "the source is nested too deeply",
                                         code="typescript.unsupported.nesting-depth")


def parse_source(text, filename, returns=False):
    """The syntax tree of a TypeScript file. `returns` allows `return` outside of functions, as in CommonJS.

    Whether `await` is an operator at the top level depends on the file being a
    module, which an import or export anywhere in it decides. The file is read
    again if it is one and `await` was read as a name.
    """
    parser, tree, failure = read_file(text, filename, False, returns)
    if parser.await_name and (parser.module or failure is not None):
        module, module_tree, module_failure = read_file(text, filename, True, False)
        if parser.module or module.module:
            tree, failure = module_tree, module_failure
    if failure is not None:
        raise failure
    return tree
