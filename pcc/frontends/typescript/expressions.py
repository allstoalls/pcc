"""Expressions: precedence climbing, arrow functions, templates and assignment targets."""
from ..source_tree import Node, SourceError
from .patterns import PatternParser

# Binary operators by precedence. All associate to the left except `**`.
PRECEDENCE = {
    "??": 1, "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5,
    "==": 6, "!=": 6, "===": 6, "!==": 6,
    "<": 7, ">": 7, "<=": 7, ">=": 7, "instanceof": 7, "in": 7, "as": 7, "satisfies": 7,
    "<<": 8, ">>": 8, ">>>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10, "**": 11,
}
RELATIONAL = PRECEDENCE["in"]
UNARY_OPERATORS = frozenset(["+", "-", "!", "~", "typeof", "void", "delete"])
ASSIGNMENTS = frozenset(["=", "+=", "-=", "*=", "/=", "%=", "**=", "<<=", ">>=", ">>>=", "&=", "|=", "^=",
                         "&&=", "||=", "??="])
CONSTANTS = ("this", "null", "true", "false")
# Words that continue an expression after a name and so cannot be the operand of an `await`.
INFIX_WORDS = ("in", "instanceof", "of", "as", "satisfies")


def is_after(error, other):
    """Whether the first error stands later in the file."""
    return (error.position.line, error.position.column) > (other.position.line, other.position.column)


class ExpressionParser(PatternParser):

    # Whole expressions.

    def parse_expression(self):
        """An expression, with the operands of a comma operator as children of one `sequence`."""
        node = self.parse_assignment()
        if not self.at(","):
            return node
        operands = [node]
        while self.accept(","):
            operands.append(self.parse_assignment())
        return Node("sequence", node.position, None, operands)

    def parse_expression_with_in(self):
        saved, self.allows_in = self.allows_in, True
        node = self.parse_expression()
        self.allows_in = saved
        return node

    def parse_assignment_with_in(self):
        saved, self.allows_in = self.allows_in, True
        node = self.parse_assignment()
        self.allows_in = saved
        return node

    def parse_assignment(self, in_branch=False):
        """An assignment expression.

        `in_branch` tells that a `:` follows because this is the middle of a
        conditional expression. In `a ? (b) : c => d` that `:` is not a return type.
        """
        outer, self.pending_default = self.pending_default, None
        node = self.parse_assignment_or_pattern(in_branch)
        self.check_pending_default()
        self.pending_default = outer
        return node

    def check_pending_default(self):
        if self.pending_default is not None:
            raise SourceError(self.pending_default, "a default value is allowed only in a pattern")

    def parse_assignment_or_pattern(self, in_branch=False):
        """Like `parse_assignment`, but `{name = value}` may become valid if a `=` follows farther out.

        `a ? b : c ? d : e` is read in a loop and nested afterwards.
        """
        links = []
        while True:
            node, is_operand = self.parse_simple_assignment(in_branch)
            if not is_operand or not self.accept("?"):
                break
            saved, self.allows_in = self.allows_in, True
            consequent = self.parse_assignment(True)
            self.allows_in = saved
            self.expect(":")
            links.append((node, consequent))
        for test, consequent in reversed(links):
            node = Node("conditional", test.position, None, [test, consequent, node])
        return node

    def parse_simple_assignment(self, in_branch):
        """An assignment expression up to a `?`, and whether it can be the test before the `?`."""
        text = self.token.text
        if text == "yield" and self.yields:
            return self.parse_yield(), False
        if text == "(" or text == "async" or text == "<":
            node = self.parse_arrow_function(in_branch)
            if node is not None:
                return node, False
        before, self.pending_default = self.pending_default, None
        node = self.parse_binary(0)
        is_literal = node.kind == "array" or node.kind == "object"
        if not is_literal:
            self.check_pending_default()
        text = self.token.text
        if text == "=" and is_literal:
            self.check_pattern(node)
            self.pending_default = None
        self.pending_default = before or self.pending_default
        if text == "=>" and node.kind == "identifier" and not self.token.first:
            parameter = Node("parameter", node.position, None, [node])
            return self.parse_arrow_body(node.position, [Node("parameters", node.position, None, [parameter])],
                                         False, in_branch), False
        if text not in ASSIGNMENTS:
            return node, True
        if node.kind in ("as", "satisfies", "type_assertion"):
            raise SourceError(node.position, "an assertion needs parentheses to be an assignment target")
        if text != "=" or not is_literal:
            self.check_simple_target(node)
        self.advance()
        return Node("assignment", node.position, text, [node, self.parse_assignment(in_branch)]), False

    def parse_yield(self):
        node = Node("yield", self.advance().position)
        if self.token.first:
            return node
        if self.accept("*"):
            node.value = "*"
        elif not self.starts_expression(self.token):
            return node
        node.children.append(self.parse_assignment())
        return node

    # Assignment targets. A destructuring assignment keeps the array and object literals.

    def check_simple_target(self, node):
        """Raise unless the expression names a variable or a property."""
        target = node
        while target.kind in ("parenthesized", "non_null", "as", "satisfies", "type_assertion"):
            target = target.children[-1 if target.kind == "type_assertion" else 0]
        if target.kind not in ("identifier", "member", "index"):
            raise SourceError(node.position, "invalid assignment target")
        while target.kind in ("member", "index", "call", "non_null"):
            if target.value == "?.":
                raise SourceError(node.position, "an optional chain cannot be an assignment target")
            target = target.children[0]

    def check_pattern(self, node):
        """Raise unless the array or object literal is a pattern of assignment targets."""
        pending = [node]
        while pending:
            node = pending.pop()
            if node.kind != "array" and node.kind != "object":
                self.check_simple_target(node)
                continue
            for item in node.children:
                if item.kind == "spread":
                    if item is not node.children[-1] or item.position in self.trailing_commas:
                        raise SourceError(item.position, "a rest element must be the last one")
                    if node.kind == "object":
                        self.check_simple_target(item.children[0])
                    pending.append(item.children[0])
                elif item.kind == "property":
                    pending.append(self.without_default(item.children[1]))
                elif node.kind == "array" and item.kind != "hole":
                    pending.append(self.without_default(item))
                elif item.kind != "shorthand" and item.kind != "hole":
                    raise SourceError(item.position, "invalid assignment target")

    def without_default(self, node):
        if node.kind == "assignment" and node.value == "=":
            return node.children[0]
        return node

    # Arrow functions.

    def parse_arrow_function(self, in_branch):
        """An arrow function that starts with `(`, `<` or `async`, or None for another expression."""
        certain = self.at_arrow_function()
        if certain is False:
            return None
        if certain:
            only_name = self.at("async") and self.peek().text not in ("(", "<")
            position, children, is_async = self.parse_arrow_head()
            return self.parse_arrow_body(position, children, is_async, in_branch and only_name)
        key = (self.scanner.start, self.awaits, self.yields, in_branch)
        if key in self.not_arrows:
            return None
        state = self.mark()
        try:
            position, children, is_async = self.parse_arrow_head()
        except SourceError as error:
            self.note_arrow_failure(error)
            self.not_arrows.add(key)
            self.reset(state)
            return None
        if not in_branch or children[-1].kind != "return_type":
            return self.parse_arrow_body(position, children, is_async, in_branch)
        try:
            node = self.parse_arrow_body(position, children, is_async, True)
        except SourceError as error:
            self.note_arrow_failure(error)
            node = None
        if node is None or not self.at(":"):
            self.not_arrows.add(key)
            self.reset(state)
            return None
        return node

    def note_arrow_failure(self, error):
        """Keep the failure that got farthest: it says more than the one of the other reading."""
        if error.code is not None:  # A missing capability is missing in both readings.
            raise error
        if self.arrow_failure is None or is_after(error, self.arrow_failure):
            self.arrow_failure = error

    def at_arrow_function(self):
        """True or False if a few tokens decide it, or None if only the whole head does."""
        state = self.mark()
        found = self.scan_arrow_start()
        self.reset(state)
        return found

    def scan_arrow_start(self):
        if self.at("async"):
            self.advance()
            if self.token.first:
                return False
            if self.at_identifier():  # `async name => ...`
                following = self.peek()
                return following.text == "=>"
            if not self.at("(") and not self.at_less():
                return False
        opening = self.advance().text
        if opening == "<":
            self.accept("const")
            if not self.at_identifier():
                return False
            if not self.markup:
                return None
            self.advance()  # In a file with markup only `<T,` and `<T extends` start type parameters.
            if self.accept("extends"):
                return not (self.at("=") or self.at(">") or self.at("/"))
            return self.at(",") or self.at("=")
        if self.at(")"):
            following = self.peek().text
            return following == "=>" or following == ":" or following == "{"
        if self.at("..."):
            return True
        if self.at("[") or self.at("{"):
            return None
        if not self.at_identifier() and not self.at("this"):
            return False
        self.advance()
        if self.at(":"):
            return True
        if self.at("?"):
            return self.peek().text in (":", ",", "=", ")")
        if self.at(",") or self.at("=") or self.at(")"):
            return None
        return False

    def parse_arrow_head(self):
        """Everything before the `=>`: the position, the child nodes and whether it is async."""
        position, children = self.token.position, []
        is_async = self.at("async")
        saved = self.awaits
        if is_async:
            children.append(self.modifier())
            self.awaits = True
        if self.at_identifier():
            name = self.identifier()
            children.append(Node("parameters", name.position, None,
                                 [Node("parameter", name.position, None, [name])]))
        else:
            self.parse_signature(children, implementation=True)
        self.awaits = saved
        if self.token.first or not self.at("=>"):
            raise self.unexpected("'=>' on the same line")
        return position, children, is_async

    def parse_arrow_body(self, position, children, is_async, in_branch):
        self.expect("=>")
        if self.at("{"):
            children.append(self.parse_function_body(is_async, False))
        else:
            saved = self.awaits, self.yields, self.top_level
            self.awaits, self.yields, self.top_level = is_async, False, False
            children.append(self.parse_assignment(in_branch))
            self.awaits, self.yields, self.top_level = saved
        return self.code("arrow_function", position, None, children, position)

    def parse_function_body(self, is_async, is_generator):
        """The block of a function, in which its own `await`, `yield` and `return` are valid."""
        saved = (self.awaits, self.yields, self.allows_in, self.top_level, self.returns, self.container,
                 self.pending_default)
        self.awaits, self.yields, self.allows_in = is_async, is_generator, True
        self.top_level, self.returns = False, True
        node = self.parse_block()
        (self.awaits, self.yields, self.allows_in, self.top_level, self.returns, self.container,
         self.pending_default) = saved
        return node

    # Operators.

    def parse_binary(self, minimum):
        """Operands joined by operators that bind more tightly than the minimum."""
        if self.token.kind == "private_name":
            node = self.private_name()
            if not self.at("in") or not self.allows_in or minimum >= RELATIONAL:
                raise SourceError(node.position, "a private name can stand alone only before 'in'")
        else:
            node = self.parse_unary()
        while True:
            if self.token.text == ">":
                self.token = self.scanner.rescan_greater(self.token)
            operator = self.token.text
            precedence = PRECEDENCE.get(operator, 0)
            if precedence <= minimum and not (operator == "**" and precedence == minimum):
                return node
            if operator == "as" or operator == "satisfies":
                if self.token.first:
                    return node
                self.advance()
                node = Node(operator, node.position, None, [node, self.parse_assertion_type(operator == "as")])
                continue
            if operator == "in" and not self.allows_in:
                return node
            self.advance()
            right = self.parse_binary(precedence)
            if precedence <= 2:
                self.check_logical_operands(operator, node, right)
            node = Node("binary", node.position, operator, [node, right])

    def check_logical_operands(self, operator, left, right):
        """`??` cannot be mixed with `||` or `&&` without parentheses (ECMAScript 13.13)."""
        for operand in (left, right):
            if operand.kind == "binary" and (operator == "??" and operand.value in ("||", "&&")
                                             or operator != "??" and operand.value == "??"):
                raise SourceError(left.position, "'??' needs parentheses next to '||' and '&&'")

    def parse_assertion_type(self, allows_const):
        """The type of an assertion. `const` stands for itself."""
        if allows_const and self.at("const"):
            return Node("const_type", self.advance().position)
        return self.parse_type()

    def parse_unary(self):
        token = self.token
        text = token.text
        if text in UNARY_OPERATORS:
            self.advance()
            node = Node("unary", token.position, text, [self.parse_unary()])
        elif text == "await" and self.at_await():
            self.advance()
            node = Node("await", token.position, None, [self.parse_unary()])
        elif text == "<" and not self.markup:
            self.advance()
            asserted = self.parse_assertion_type(True)
            self.expect(">")
            node = Node("type_assertion", token.position, None, [asserted, self.parse_unary()])
        elif text == "++" or text == "--":
            self.advance()
            operand = self.parse_left_hand_side()
            self.check_simple_target(operand)
            return Node("prefix_update", token.position, text, [operand])
        else:
            node = self.parse_left_hand_side()
            if (self.at("++") or self.at("--")) and not self.token.first:
                self.check_simple_target(node)
                node = Node("postfix_update", node.position, self.advance().text, [node])
            return node
        if self.at("**"):
            raise SourceError(token.position, "the left operand of '**' needs parentheses")
        return node

    def at_await(self):
        """Whether the `await` is an operator. At the top level only a module has it.

        A file is known to be a module only at its end. Until then an `await` with an
        operand on its line is the operator, and any other one is noted as a name.
        """
        if self.awaits:
            return True
        following = self.peek()
        operand = (following.kind in ("name", "reserved", "string", "number", "bigint") and not following.first
                   and following.text not in INFIX_WORDS)
        if operand and not self.top_level:
            raise SourceError(self.token.position, "'await' is allowed only in an async function or a module")
        return operand

    # Calls and members.

    def parse_left_hand_side(self, calls=True):
        """A primary expression with its members, calls, tagged templates and type arguments.

        Without `calls` this is the operand of `new`, which ends at its own arguments.
        """
        node = self.parse_primary(calls)
        position, chained = node.position, False
        while True:
            token = self.token
            text = token.text
            if text == ".":
                self.advance()
                node = Node("member", position, None, [node, self.parse_property(node, chained)])
            elif text == "[":
                self.advance()
                node = Node("index", position, None, [node, self.parse_expression_with_in()])
                self.expect("]")
            elif text == "(" and calls:
                node = self.finish_call(node, None)
            elif text == "?.":
                if not calls:
                    raise SourceError(token.position, "an optional chain cannot be the operand of 'new'")
                if node.kind == "super":
                    raise SourceError(token.position, "'super' cannot start an optional chain")
                chained = True
                self.advance()
                node = self.parse_optional_link(node)
            elif text == "!" and not token.first:
                self.advance()
                node = Node("non_null", position, None, [node])
            elif token.kind == "template" or token.kind == "template_head":
                if chained:
                    raise SourceError(token.position, "a tagged template cannot be part of an optional chain")
                children = node.children if node.kind == "instantiation" else [node]
                template = self.parse_template_parts("template", self.parse_expression_with_in, tagged=True)
                node = Node("tagged_template", position, None, children + [template])
            elif text == "<" or text == "<<":
                arguments = self.parse_expression_type_arguments()
                if arguments is None:
                    return node
                node = Node("instantiation", position, None, [node, arguments])
            else:
                return node

    def finish_call(self, node, link):
        """A call, with the type arguments read before its parentheses."""
        children = list(node.children) if node.kind == "instantiation" and link is None else [node]
        children.append(self.parse_arguments())
        return Node("call", node.position, link, children)

    def parse_optional_link(self, node):
        """What follows a `?.`: a name, an index or a call."""
        if self.accept("["):
            node = Node("index", node.position, "?.", [node, self.parse_expression_with_in()])
            self.expect("]")
            return node
        if self.at("("):
            return self.finish_call(node, "?.")
        if self.at_less():
            children = [node, self.parse_type_arguments(), self.parse_arguments()]
            return Node("call", node.position, "?.", children)
        return Node("member", node.position, "?.", [node, self.parse_property(node, True)])

    def parse_property(self, node, chained=False):
        """The name after the dot that follows the node."""
        if node.kind == "instantiation":
            raise SourceError(self.token.position, "a property access cannot follow type arguments")
        if self.token.kind != "private_name":
            return self.word()
        if chained:
            raise SourceError(self.token.position, "an optional chain cannot contain a private name")
        return self.private_name()

    def parse_arguments(self):
        node = Node("arguments", self.expect("(").position)
        node.children = self.parse_items(")", False)
        return node

    def parse_items(self, closing, is_array):
        """The expressions and spreads before the closing bracket. An array also has holes."""
        items = []
        saved, self.allows_in = self.allows_in, True
        while not self.at(closing):
            if is_array and self.at(","):
                items.append(Node("hole", self.advance().position))
                continue
            position = self.token.position
            spread = self.accept("...")
            item = self.parse_assignment_or_pattern() if is_array else self.parse_assignment()
            if spread:
                item = Node("spread", position, None, [item])
            items.append(item)
            if not self.accept(","):
                break
            if spread and self.at(closing):
                self.trailing_commas.add(position)
        self.expect(closing)
        self.allows_in = saved
        return items

    def parse_expression_type_arguments(self):
        """`<A, B>` after an expression, or None if the `<` is an operator.

        The text must be a list of types, and what follows the `>` must not be
        an operand: `a < b > c` is two comparisons.
        """
        state = self.mark()
        try:
            if not self.at_less():
                return None
            node = self.parse_closed_type_arguments()
        except SourceError:
            node = None
        if node is None or not self.can_follow_type_arguments():
            self.reset(state)
            return None
        return node

    def parse_closed_type_arguments(self):
        """Type arguments whose `>` is not the start of a longer operator."""
        position = self.expect("<").position
        types = [self.parse_type()]
        while self.accept(","):
            types.append(self.parse_type())
        if not self.at(">") or self.scanner.rescan_greater(self.token).text != ">":
            return None
        self.advance()
        return Node("type_arguments", position, None, types)

    def can_follow_type_arguments(self):
        token = self.token
        if token.text == "(" or token.kind in ("template", "template_head"):
            return True
        if token.text in ("<", ">", "+", "-"):
            return False
        return token.first or token.text in PRECEDENCE or not self.starts_expression(token)

    def starts_expression(self, token):
        """Whether an expression can start with the token."""
        if token.kind == "reserved":
            return token.text in ("this", "super", "null", "true", "false", "function", "class", "new", "delete",
                                  "typeof", "void", "import")
        if token.kind != "punctuator":
            return token.kind != "end"
        return token.text in ("(", "[", "{", "+", "-", "~", "!", "++", "--", "<", "/", "/=", "@")

    def parse_new(self):
        position = self.advance().position
        if self.accept("."):
            if not self.at("target"):
                raise self.unexpected("'target'")
            self.advance()
            return Node("meta_property", position, "new.target")
        node = self.parse_left_hand_side(False)
        children = list(node.children) if node.kind == "instantiation" else [node]
        if self.at("("):
            children.append(self.parse_arguments())
        return Node("new", position, None, children)

    def parse_import_expression(self, calls):
        """`import.meta`, `import(module, options)` or `import.defer(module)`."""
        position, phase = self.advance().position, None
        if self.accept("."):
            if self.accept("meta"):
                self.module = True
                return Node("meta_property", position, "import.meta")
            if not self.accept("defer"):
                raise self.unexpected("'meta' or 'defer'")
            phase = "defer"
        if not calls:
            raise SourceError(position, "a dynamic import cannot be the operand of 'new'")
        arguments = self.parse_arguments()
        if not 1 <= len(arguments.children) <= 2 or any(item.kind == "spread" for item in arguments.children):
            raise SourceError(arguments.position, "a dynamic import has a module and optional attributes")
        return Node("import_call", position, phase, [arguments])

    # Primary expressions.

    def parse_primary(self, calls=True):
        """The start of a member chain. Without `calls` it is the operand of `new`."""
        token = self.token
        kind, text = token.kind, token.text
        if kind == "name":
            if text == "async":
                following = self.peek()
                if following.text == "function" and not following.first:
                    return self.parse_function_expression()
            return self.identifier("an expression")
        if kind in ("string", "number", "bigint"):
            return self.literal()
        if kind == "template" or kind == "template_head":
            return self.parse_template_parts("template", self.parse_expression_with_in)
        if text in CONSTANTS:
            self.advance()
            return Node(text, token.position)
        if text == "(":
            self.advance()
            node = Node("parenthesized", token.position, None, [self.parse_expression_with_in()])
            self.expect(")")
            return node
        if text == "[":
            self.advance()
            node = Node("array", token.position)
            node.children = self.parse_items("]", True)
            return node
        if text == "{":
            return self.parse_object()
        if text == "function":
            return self.parse_function_expression()
        if text == "new":
            return self.parse_new()
        if text == "import":
            return self.parse_import_expression(calls)
        if text == "super":
            self.advance()
            if self.token.text not in ("(", ".", "["):
                raise self.unexpected("'(', '.' or '[' after 'super'")
            return Node("super", token.position)
        if text == "class" or text == "@":
            decorators = self.parse_decorators()
            return self.parse_class("class_expression", token.position, decorators)
        if text == "/" or text == "/=":
            self.token = self.scanner.rescan_regular_expression(token)
            return self.literal()
        if text == "<" and self.markup:
            raise SourceError(token.position, "markup in an expression is not supported",
                              code="typescript.unsupported.jsx")
        raise self.unexpected("an expression")

    def parse_function_expression(self):
        position, children = self.token.position, []
        is_async = self.at("async")
        if is_async:
            children.append(self.modifier())
        self.expect("function")
        generator = "generator" if self.accept("*") else None
        saved = self.awaits, self.yields
        self.awaits, self.yields = is_async, generator is not None
        if not self.at("(") and not self.at_less():
            children.append(self.identifier())
        self.awaits, self.yields = saved
        self.parse_function_rest(children, is_async, generator is not None)
        return self.code("function_expression", position, generator, children, position)

    def parse_function_rest(self, children, is_async, is_generator):
        """The signature and the body, both under the function's own `await` and `yield`."""
        saved = self.awaits, self.yields, self.top_level
        self.awaits, self.yields, self.top_level = is_async, is_generator, False
        self.parse_signature(children, implementation=True)
        children.append(self.parse_function_body(is_async, is_generator))
        self.awaits, self.yields, self.top_level = saved

    # Object literals.

    def parse_object(self):
        node = Node("object", self.expect("{").position)
        saved, self.allows_in = self.allows_in, True
        while not self.at("}"):
            item = self.parse_object_member()
            node.children.append(item)
            if not self.accept(","):
                break
            if item.kind == "spread" and self.at("}"):
                self.trailing_commas.add(item.position)
        self.expect("}")
        self.allows_in = saved
        return node

    def parse_object_member(self):
        position, children = self.token.position, []
        if self.accept("..."):
            return Node("spread", position, None, [self.parse_assignment_or_pattern()])
        if (self.at("get") or self.at("set")) and self.starts_member_name(self.peek()):
            kind = "getter" if self.advance().text == "get" else "setter"
            children.append(self.parse_member_name())
            self.parse_function_rest(children, False, False)
            self.check_accessor(kind, children)
            return self.code(kind, position, None, children, position)
        is_async = False
        if self.at("async"):
            following = self.peek()
            is_async = not following.first and (following.text == "*" or self.starts_member_name(following))
            if is_async:
                children.append(self.modifier())
        generator = "generator" if self.accept("*") else None
        shorthand = self.token
        children.append(self.parse_member_name())
        if is_async or generator or self.at("(") or self.at_less():
            self.parse_function_rest(children, is_async, generator is not None)
            return self.code("method", position, generator, children, position)
        if self.accept(":"):
            children.append(self.parse_assignment_or_pattern())
            return Node("property", position, None, children)
        if not self.names_something(shorthand):
            raise self.unexpected("':'")
        if shorthand.text == "await" and self.top_level:
            self.await_name = True
        if self.at("="):
            self.pending_default = self.pending_default or self.token.position
            self.parse_initializer(children)
        return Node("shorthand", position, None, children)
