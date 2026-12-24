"""Expressions, let bindings and functions."""
from pcc.frontends.source_tree import Node, SourceError
from pcc.frontends.ocaml.cursor import CLOSERS, attributed, moved
from pcc.frontends.ocaml.patterns import CONSTANTS, PARAMETER_START, SIMPLE_PATTERN_START, PatternParser

# Loosest first. A sequence `a; b` is looser than all of them and prefix `-` is tighter.
ASSIGN, COMMA, OR, AND, COMPARE, CONCATENATE, ATTRIBUTE, CONS, SUM, PRODUCT, POWER = range(1, 12)
RIGHT_ASSOCIATIVE = frozenset([ASSIGN, OR, AND, CONCATENATE, CONS, POWER])
LEVELS = {":=": ASSIGN, ",": COMMA, "or": OR, "||": OR, "&": AND, "&&": AND,
          "infix0": COMPARE, "=": COMPARE, "<": COMPARE, ">": COMPARE, "infix1": CONCATENATE, "[@": ATTRIBUTE,
          "::": CONS, "infix2": SUM, "+": SUM, "+.": SUM, "+=": SUM, "-": SUM, "-.": SUM,
          "infix3": PRODUCT, "*": PRODUCT, "%": PRODUCT, "infix4": POWER}

SIMPLE_START = CONSTANTS | {"lident", "uident", "(", "[", "[|", "{", "{<", "`", "true", "false", "begin", "new",
                            "object", "!", "prefix", "[%", "quoted_extension"}
LABEL_START = frozenset(["label", "optlabel", "~", "?"])
ARGUMENT_START = SIMPLE_START | LABEL_START
EXPRESSION_START = SIMPLE_START | {"let", "letop", "fun", "function", "match", "try", "if", "while", "for", "assert",
                                   "lazy", "-", "-.", "+", "+.", "label", "~"}
# After `let`, these start a declaration that is local to the expression after `in`.
LOCAL_ITEM_START = frozenset(["module", "open", "exception", "type", "external", "val", "class", "[%%", "quoted_item",
                              "[@@@"])


class ExpressionParser(PatternParser):
    """Expressions: sequences, then operands joined by operators, then simple expressions.

    var and constructor are names with an optional path. An operator application
    `a + b` is apply(var "+", a, b) and `-x` is apply(var "~-", x); a sign before
    a literal belongs to the literal. Arguments with labels are labelled "x" and
    optional "x", with puns written out.

    int, float, char, string, construct(constructor, argument), variant, tuple,
    cons, list, array, record(record_base?, record_field...),
    field(expression, path), set_field(expression, path, value),
    index and set_index with the opening bracket as the value,
    send, new, set_instance, override, object, sequence, let "rec" (binding...,
    body), let_operator(binding_operator..., body), local_declaration(item,
    body), local_open(path, expression), fun(parameter..., annotation?, body),
    function(case...), match, try, case(pattern, when?, body), unreachable, if,
    while, for "to" or "downto", assert, lazy, constraint(expression, type),
    coerce(expression, from?, to), pack(module, package?), extension.

    A function whose body is `function ...` directly has a `cases` node as its
    body: both belong to one function of more parameters.
    """

    def __init__(self, text, filename):
        super().__init__(text, filename)
        self.target = None  # The field access or index that ends the last simple expression, if any.
        self.function = None  # The last expression when it is `function ...` alone.

    # Sequences and lets, in a loop: the body of a long function nests deeply but parses at one depth.

    def sequence(self, header=None):
        """`a; b; c`, with `let ... in` at any place; `header` is a let already read up to `in`."""
        pending = [header] if header is not None else []  # Nodes that wait for their last child, and its extension.
        while True:
            if self.token.kind == "let":
                pending.append(self.let_header())
                self.expect("in")
                continue
            if self.token.kind == "letop":
                pending.append((self.binding_operators(), None, []))
                self.expect("in")
                continue
            node = self.expression()
            if self.function is node or not self.accept(";"):
                break
            extension = None
            if self.accept("%"):
                extension = self.attribute_name()
            elif self.token.kind not in EXPRESSION_START:
                break
            if extension is None and pending and pending[-1][0].kind == "sequence" and pending[-1][1] is None:
                pending[-1][0].children.append(node)
            else:
                pending.append((Node("sequence", node.position, None, [node]), extension, []))
        while pending:
            outer, extension, attributes = pending.pop()
            outer.children.append(node)
            node = self.finish(outer, extension, attributes)
        return node

    def let_header(self, local=True):
        """`let ... ` up to its `in`: (node without its body, extension, attributes).

        `local` allows a local declaration such as `let open M`.
        """
        start = self.advance().position
        extension, attributes = self.extension_and_attributes()
        if local and self.token.kind in LOCAL_ITEM_START:
            return Node("local_declaration", start, None, [self.local_item()]), extension, attributes
        return self.let_bindings(start, "let", extension, attributes), extension, []

    def let_bindings(self, start, kind, extension, attributes):
        """The bindings after `let` and its attributes, which belong to the first binding."""
        recursive = "rec" if self.accept("rec") else None
        bindings = []
        while True:
            node = self.binding(extension is not None)
            bindings.append(attributed(node, [*attributes, *self.attributes("[@@")]))
            if not self.accept("and"):
                return Node(kind, start, recursive, bindings)
            attributes = self.attributes()

    def binding(self, pun=False):
        """binding(pattern, annotation or coercion, expression); `pun` allows `let%x name` alone.

        annotation(type) may start with the param_type nodes of `type a b. t`.
        """
        start = self.token.position
        if not self.at_value_name():
            pattern, position, constraint = self.bound_pattern()
            annotation = [Node("annotation", position, None, [constraint])] if constraint is not None else []
            self.expect("=")
            return Node("binding", start, None, [pattern, *annotation, self.sequence()])
        name = self.value_name()
        pattern = Node("pat_var", start, name)
        kind = self.token.kind
        if kind == "=":
            self.advance()
            return Node("binding", start, None, [pattern, self.sequence()])
        if kind in PARAMETER_START:
            return Node("binding", start, None, [pattern, self.function_binding()])
        if kind == ":" or kind == ":>":
            annotation = self.binding_annotation()
            self.expect("=")
            return Node("binding", start, None, [pattern, annotation, self.sequence()])
        if kind in ("as", "|", ",", "[@", "::"):
            pattern = self.pattern(first=pattern, binding=True)
            self.expect("=")
            return Node("binding", start, None, [pattern, self.sequence()])
        if not pun:
            self.unexpected("`=`")
        return Node("binding", start, None, [pattern, Node("var", start, name)])

    def bound_pattern(self):
        """(pattern, position of `:`, type) of a binding that does not start with a name.

        Only a simple pattern may have a type; the last two are None without one.
        """
        if self.token.kind in ("exception", "effect"):
            self.unexpected("a binding")
        if self.token.kind not in SIMPLE_PATTERN_START:
            return self.pattern(binding=True), None, None
        constant = self.constant_ahead()
        pattern = self.simple_pattern()
        if self.token.kind == ":":
            position = self.advance().position
            return pattern, position, self.core_type()
        return self.pattern(first=self.constant_argument(pattern, constant), binding=True), None, None

    def binding_annotation(self):
        """`: t`, `: 'a. t`, `: type a. t`, `: t :> u` or `:> u`."""
        if self.token.kind == ":" and self.peek() == "type":
            start = self.advance().position
            self.advance()
            names = []
            while not names or self.token.kind == "lident":
                position = self.token.position
                names.append(Node("param_type", position, self.lident()))
            self.expect(".")
            return Node("annotation", start, None, [*names, self.core_type()])
        if self.token.kind == ":" and self.poly_ahead(1):
            start = self.advance().position
            return Node("annotation", start, None, [self.poly_type()])
        return self.type_constraint()

    def type_constraint(self):
        """annotation(t) for `: t`, coercion(t, u) for `: t :> u` and coercion(u) for `:> u`."""
        start = self.token.position
        types = [self.core_type()] if self.accept(":") else []
        if self.accept(":>"):
            return Node("coercion", start, None, [*types, self.core_type()])
        if not types:
            self.unexpected("`:`")
        return Node("annotation", start, None, types)

    def constrained(self, node, constraint, position):
        """`node` with the type constraint of `(e : t)` or `(e : t :> u)`."""
        kind = "constraint" if constraint.kind == "annotation" else "coerce"
        return Node(kind, position, None, [node, *constraint.children])

    def function_binding(self):
        """The parameters, result type and body of `let f x y : t = body`."""
        start = self.token.position
        children = self.parameters()
        if self.token.kind == ":" or self.token.kind == ":>":
            children.append(self.type_constraint())
        self.expect("=")
        children.append(self.function_body())
        return Node("fun", start, None, children)

    def function_body(self):
        """An expression, or `cases` when the body is `function ...`."""
        if self.token.kind != "function":
            return self.sequence()
        start = self.advance().position
        extension, attributes = self.extension_and_attributes()
        if extension is not None:
            return self.finish(Node("function", start, None, self.cases()), extension, attributes)
        return attributed(Node("cases", start, None, self.cases()), attributes)

    def binding_operators(self):
        """`let* p = e and* q = f`; the body follows `in`."""
        start = self.token.position
        bindings = []
        while not bindings or self.token.kind == "andop":
            token = self.advance()
            position = self.token.position
            if self.at_value_name():
                name = self.value_name()
                pattern = Node("pat_var", position, name)
                if self.accept("="):
                    value = self.sequence()
                elif self.token.kind in PARAMETER_START:
                    value = self.function_binding()
                elif self.accept(":"):
                    pattern = Node("pat_constraint", position, None, [pattern, self.core_type()])
                    self.expect("=")
                    value = self.sequence()
                elif self.token.kind in ("as", "|", ",", "[@", "::"):
                    pattern = self.pattern(first=pattern, binding=True)
                    self.expect("=")
                    value = self.sequence()
                else:
                    value = Node("var", position, name)
            else:
                pattern, _, constraint = self.bound_pattern()
                if constraint is not None:
                    pattern = Node("pat_constraint", position, None, [pattern, constraint])
                self.expect("=")
                value = self.sequence()
            bindings.append(Node("binding_operator", token.position, token.text, [pattern, value]))
        return Node("let_operator", start, None, bindings)

    # Operators

    def expression(self, minimum=ASSIGN):
        """Operands joined by the operators of at least the level `minimum`.

        The operators that wait for their right operand are on a stack, so a
        long chain of a right associative operator needs no recursion.
        """
        function = self.token.kind == "function"
        operands, operators = [self.operator_operand()], []
        function = function and operands[0].kind != "tuple"
        while True:
            level = LEVELS.get(self.token.kind)
            if level is None or level < minimum:
                break
            while operators and (operators[-1][0] > level
                                 or (operators[-1][0] == level and level not in RIGHT_ASSOCIATIVE)):
                self.reduce(operands, operators)
            if function:
                break  # `function ... -> .` is not a left operand.
            if level == ATTRIBUTE:
                operands[-1] = attributed(operands[-1], self.attributes())
            elif level == COMMA:
                operands[-1] = self.tuple(operands[-1])
            else:
                operators.append((level, self.advance()))
                operands.append(self.operator_operand())
        while operators:
            self.reduce(operands, operators)
        self.function = operands[0] if function else None
        return operands[0]

    def operator_operand(self):
        """An operand; `function ... -> .` before a comma is the first component of a tuple at any level."""
        function = self.token.kind == "function"
        node = self.operand()
        return self.tuple(node) if function and self.token.kind == "," else node

    def reduce(self, operands, operators):
        operator = operators.pop()[1]
        right = operands.pop()
        left = operands[-1]
        if operator.kind == "::":
            operands[-1] = Node("cons", left.position, None, [left, right])
        else:
            function = Node("var", operator.position, operator.text)
            operands[-1] = Node("apply", left.position, None, [function, left, right])

    def tuple(self, first):
        elements = [first]
        while self.accept(","):
            if self.token.kind == "label" or self.token.kind == "~":
                elements.append(self.argument())
            else:
                elements.append(self.expression(OR))
        return Node("tuple", first.position, None, elements)

    def operand(self):
        """An expression without a binary operator at its top; the keyword forms extend as far as they can."""
        token = self.token
        kind = token.kind
        if kind in SIMPLE_START:
            return self.application()
        if kind == "let" or kind == "letop":
            return self.sequence()
        if kind in ("-", "-.", "+", "+."):
            self.advance()
            if self.token.kind != "function":
                return self.signed(token, self.operand())
            # The sign binds tighter than `|`: only one case belongs to this `function`.
            position = self.advance().position
            extension, attributes = self.extension_and_attributes()
            self.accept("|")
            node = self.finish(Node("function", position, None, [self.case()]), extension, attributes)
            return self.signed(token, node)
        if kind == "label" or kind == "~":
            first = self.argument()
            if self.token.kind != ",":
                self.unexpected("`,` in a labeled tuple")
            return self.tuple(first)
        if kind not in EXPRESSION_START:
            self.unexpected("an expression")
        self.advance()
        extension, attributes = self.extension_and_attributes()
        return self.finish(self.keyword_expression(token), extension, attributes)

    def keyword_expression(self, token):
        """The rest of an expression after its keyword, extension and attributes."""
        kind, start = token.kind, token.position
        if kind == "fun":
            return self.fun_expression(start)
        if kind == "function":
            return Node("function", start, None, self.cases())
        if kind == "match" or kind == "try":
            subject = self.sequence()
            self.close("with", token)
            return Node(kind, start, None, [subject, *self.cases()])
        if kind == "if":
            return self.if_expression(token)
        if kind == "while":
            return Node("while", start, None, [self.sequence(), self.loop_body()])
        if kind == "for":
            return self.for_expression(start)
        return Node(kind, start, None, [self.simple_expression()])  # assert and lazy

    def signed(self, sign, node):
        """`-e`: a negative literal, or an application of `~-`."""
        if node.kind == "float" or (node.kind == "int" and len(sign.text) == 1):
            value = node.value
            if sign.text[0] == "-":
                value = value[1:] if value.startswith("-") else "-" + value
            return Node(node.kind, sign.position, value)
        return Node("apply", sign.position, None, [Node("var", sign.position, "~" + sign.text), node])

    def fun_expression(self, position):
        children = self.parameters()
        start = self.token.position
        if self.accept(":"):
            children.append(Node("annotation", start, None, [self.atomic_type()]))
        self.expect("->")
        children.append(self.function_body())
        return Node("fun", position, None, children)

    def cases(self):
        self.accept("|")
        found = [self.case()]
        while self.accept("|"):
            found.append(self.case())
        return found

    def case(self):
        children = [self.pattern()]
        start = self.token.position
        if self.accept("when"):
            children.append(Node("when", start, None, [self.sequence()]))
        self.expect("->")
        start = self.token.position
        unreachable = len(children) == 1 and self.accept(".")
        children.append(Node("unreachable", start) if unreachable else self.sequence())
        return Node("case", children[0].position, None, children)

    def if_expression(self, token):
        branches = []  # The `else if` branches: a loop, not a recursion.
        extension, attributes = None, []
        while True:
            condition = self.sequence()
            self.close("then", token)
            branches.append((token, extension, attributes, [condition, self.expression()]))
            if not self.accept("else"):
                break
            if self.token.kind != "if":
                branches[-1][3].append(self.expression())
                break
            token = self.advance()
            extension, attributes = self.extension_and_attributes()
        node = None
        while branches:
            token, extension, attributes, children = branches.pop()
            if node is not None:
                children.append(node)
            node = self.finish(Node("if", token.position, None, children), extension, attributes)
        return node

    def for_expression(self, position):
        children = [self.pattern()]
        self.expect("=")
        children.append(self.sequence())
        if self.token.kind != "to" and self.token.kind != "downto":
            self.unexpected("`to` or `downto`")
        direction = self.advance().kind
        children.append(self.sequence())
        children.append(self.loop_body())
        return Node("for", position, direction, children)

    def loop_body(self):
        opening = self.expect("do")
        body = self.sequence()
        self.close("done", opening)
        return body

    # Application

    def application(self):
        """A simple expression with its arguments, a constructor with its argument, or an assignment."""
        token = self.token
        if token.kind == "lident" and self.peek() == "<-":
            name = self.lident()
            self.advance()
            return Node("set_instance", token.position, name, [self.expression()])
        constant = self.constant_ahead()
        node = self.primary()
        if constant and node.kind in ("constructor", "variant") and self.token.kind in SIMPLE_START:
            argument = self.simple_expression()
            if node.kind == "variant":
                node.children.append(argument)
                return node
            return Node("construct", token.position, None, [node, argument])
        node = self.postfix(node)
        if self.token.kind == "<-" and self.target is node:
            return self.assignment(node)
        if self.token.kind not in ARGUMENT_START:
            return node
        children = [node]
        while self.token.kind in ARGUMENT_START:
            children.append(self.argument())
        return Node("apply", token.position, None, children)

    def assignment(self, target):
        """`a.x <- e`, `a.(i) <- e` or `a.%(i) <- e`, the last one an application of `.%()<-`."""
        self.advance()
        value = self.expression()
        if target.kind == "apply":
            operator = target.children[0]
            operator.value += "<-"
            target.children.append(value)
            return target
        if target.value == "[":
            raise SourceError(target.position, "strings are immutable: there is no assignment `s.[i] <- c`")
        return Node("set_" + target.kind, target.position, target.value, [*target.children, value])

    def argument(self):
        """An argument: labelled "x" or optional "x" with its value, or a simple expression."""
        token = self.token
        if token.kind not in LABEL_START:
            return self.simple_expression()
        self.advance()
        if token.kind == "label" or token.kind == "optlabel":
            kind = "labelled" if token.kind == "label" else "optional"
            return Node(kind, token.position, token.value, [self.simple_expression()])
        if token.kind == "?":
            start = self.token.position
            name = self.lident()
            return Node("optional", token.position, name, [Node("var", start, name)])
        opening = self.accept("(")
        start = self.token.position
        name = self.lident()
        node = Node("var", start, name)
        if opening:
            node = self.constrained(node, self.type_constraint(), opening.position)
            self.close(")", opening)
        return Node("labelled", token.position, name, [node])

    # Simple expressions

    def simple_expression(self):
        return self.postfix(self.primary())

    def postfix(self, node, tight=False):
        """Field access, indexing, method calls and `#` operators; `tight` allows only the first two."""
        self.target = None
        while True:
            kind = self.token.kind
            if kind == ".":
                node = self.field_or_index(node)
                self.target = node
            elif kind == "dotop":
                node = self.operator_index(node, [])
                self.target = node
            elif kind == "#" and not tight:
                self.advance()
                node = Node("send", node.position, self.lident(), [node])
                self.target = None
            elif kind == "hashop" and not tight:
                operator = self.advance()
                right = self.postfix(self.primary(), tight=True)
                function = Node("var", operator.position, operator.text)
                node = Node("apply", node.position, None, [function, node, right])
                self.target = None
            else:
                return node

    def field_or_index(self, node):
        self.advance()
        opening = self.token
        if opening.kind == "lident":
            path = Node("path", opening.position, self.lident())
            return Node("field", node.position, None, [node, path])
        if opening.kind == "uident":
            prefix = self.path("uident", functors=False)
            if self.token.kind == "dotop":
                return self.operator_index(node, [prefix])
            self.expect(".")
            path = Node("path", opening.position, self.lident(), [prefix])
            return Node("field", node.position, None, [node, path])
        if opening.kind not in CLOSERS:
            self.unexpected("a field name or an index")
        self.advance()
        index = self.sequence()
        self.close(CLOSERS[opening.kind], opening)
        indices = [index]
        if opening.kind == "{" and index.kind == "tuple" and all(item.kind != "labelled" for item in index.children):
            indices = index.children  # A big array has one index for each dimension.
        return Node("index", node.position, opening.kind, [node, *indices])

    def operator_index(self, node, prefix):
        """`a.%(i)` applies `.%()`; `a.%(i; j)` applies `.%(;..)` to an array of the indices."""
        operator = self.advance()
        opening = self.token
        if opening.kind not in CLOSERS:
            self.unexpected("`(`, `[` or `{`")
        self.advance()
        closing = CLOSERS[opening.kind]
        indices = self.elements(closing)
        self.close(closing, opening)
        many = len(indices) > 1
        index = Node("array", opening.position, None, indices) if many else indices[0]
        name = operator.text + opening.kind + (";.." if many else "") + closing
        return Node("apply", node.position, None, [Node("var", operator.position, name, prefix), node, index])

    def elements(self, closing):
        """One or more expressions separated, and optionally ended, by `;`."""
        found = [self.expression()]
        while self.accept(";"):
            if self.token.kind == closing:
                break
            found.append(self.expression())
        return found

    def primary(self):
        """A simple expression without the postfix forms."""
        token = self.token
        kind, start = token.kind, token.position
        if kind == "lident":
            return Node("var", start, self.lident())
        if kind == "uident":
            return self.qualified()
        if kind in CONSTANTS:
            return self.literal()
        if kind == "(":
            return self.parenthesized()
        if kind in ("[", "[|", "{", "{<"):
            return self.delimited()
        if kind == "!" or kind == "prefix":
            self.advance()
            return Node("apply", start, None, [Node("var", start, token.text), self.primary()])
        if kind == "`":
            return self.tag_name("variant")
        if kind == "true" or kind == "false":
            return Node("constructor", start, self.advance().text)
        if kind == "begin":
            self.advance()
            extension, attributes = self.extension_and_attributes()
            if self.accept("end"):
                return self.finish(Node("constructor", start, "()"), extension, attributes)
            node = moved(self.sequence(), start)
            self.close("end", token)
            node = attributed(node, attributes, first=True)
            return node if extension is None else self.wrap_extension(extension, node)
        if kind == "[%" or kind == "quoted_extension":
            return self.extension()
        if kind == "new":
            self.advance()
            extension, attributes = self.extension_and_attributes()
            return self.finish(Node("new", start, None, [self.path("lident", functors=False)]), extension, attributes)
        if kind == "object":
            self.advance()
            extension, attributes = self.extension_and_attributes()
            return self.finish(self.object_body(token), extension, attributes)
        self.unexpected("an expression")

    def qualified(self):
        """`C`, `M.C`, `M.x`, `M.( + )`, or a local open such as `M.(e)` and `M.[e]`."""
        start, prefix = self.token.position, None
        while True:
            name = self.uident()
            prefixes = [prefix] if prefix is not None else []
            if self.token.kind != ".":
                return Node("constructor", start, name, prefixes)
            self.advance()
            prefix = Node("path", start, name, prefixes)
            if self.token.kind != "uident":
                break
        opening = self.token
        if self.at_value_name():
            return Node("var", start, self.value_name(), [prefix])
        if opening.kind == "(" and self.peek() == "::":
            return Node("constructor", start, self.constructor_name(), [prefix])
        if opening.kind == "(":
            node = self.parenthesized(opened=True)
        elif opening.kind in ("[", "[|", "{", "{<"):
            node = self.delimited()
        else:
            self.unexpected("a name or an opening bracket")
        return Node("local_open", start, None, [prefix, node])

    def parenthesized(self, opened=False):
        """`(e)`, `(e : t)`, `()`, `( + )`, `(::)` or `(module M : S)`; after `M.` a type constraint is not allowed."""
        opening = self.token
        if self.constructor_ahead():
            return Node("constructor", opening.position, self.constructor_name())
        if self.operator_name()[1]:
            return Node("var", opening.position, self.value_name())
        self.advance()
        if self.accept("module"):
            extension, attributes = self.extension_and_attributes()
            children = [self.module_expression()]
            if opened:
                self.expect(":")
                children.append(self.package())
            elif self.accept(":"):
                children.append(self.package())
            self.close(")", opening)
            return self.finish(Node("pack", opening.position, None, children), extension, attributes)
        if self.token.kind not in EXPRESSION_START:
            self.unfinished_name("an expression")
        node = self.sequence()
        if not opened and (self.token.kind == ":" or self.token.kind == ":>"):
            node = self.constrained(node, self.type_constraint(), opening.position)
        self.close(")", opening)
        return moved(node, opening.position)

    def delimited(self):
        """A list, array, record or object copy."""
        opening = self.token
        if opening.kind == "[" and self.peek() == "]":
            return Node("constructor", opening.position, self.constructor_name())
        self.advance()
        if opening.kind == "{":
            return self.record(opening)
        if opening.kind == "{<":
            return self.override(opening)
        closing = "]" if opening.kind == "[" else "|]"
        elements = [] if self.token.kind == closing else self.elements(closing)
        self.close(closing, opening)
        return Node("list" if opening.kind == "[" else "array", opening.position, None, elements)

    def record_field_ahead(self):
        """Whether `M.x` followed by `=`, `:`, `;` or `}` starts here, and not the record before `with`."""
        distance = 0
        while self.peek(distance) == "uident" and self.peek(distance + 1) == ".":
            distance += 2
        return self.peek(distance) == "lident" and self.peek(distance + 1) in ("=", ":", ":>", ";", "}")

    def record(self, opening):
        children = []
        if not self.record_field_ahead():
            start = self.token.position
            children.append(Node("record_base", start, None, [self.simple_expression()]))
            self.expect("with")
        while True:
            path = self.path("lident", functors=False)
            start = self.token.position
            constraint = self.type_constraint() if self.token.kind in (":", ":>") else None
            if self.accept("="):
                node = self.expression()
            else:
                start = path.position
                node = Node("var", start, path.value)
            if constraint is not None:
                node = self.constrained(node, constraint, start)
            children.append(Node("record_field", path.position, None, [path, node]))
            if not self.accept(";") or self.token.kind == "}":
                break
        self.close("}", opening)
        return Node("record", opening.position, None, children)

    def override(self, opening):
        """`{< x = e; y >}`"""
        fields = []
        while self.token.kind != ">}":
            start = self.token.position
            name = self.lident()
            value = self.expression() if self.accept("=") else Node("var", start, name)
            fields.append(Node("override_field", start, name, [value]))
            if not self.accept(";"):
                break
        self.close(">}", opening)
        return Node("override", opening.position, None, fields)
