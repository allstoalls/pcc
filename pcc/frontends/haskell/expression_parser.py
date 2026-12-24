"""Expressions, patterns, statements and alternatives.

`e` in `p <- e`, `p = e` or `e` alone may start with a pattern or an expression.
Both are read by the same methods. A node that only a pattern may contain goes
to `undecided`; the caller settles it with `as_pattern` or `as_expression`.
"""
from ..source_tree import Node, SourceError
from .parser_base import OPERATOR_KINDS, is_constructor_name
from .type_parser import TypeParser

_LITERALS = frozenset(("integer", "fraction", "char", "string"))
_ATOM_KINDS = _LITERALS | frozenset(("varid", "conid", "qvarid", "qconid", "primitive", "label", "ipvar", "quasi"))
_BLOCK_WORDS = frozenset(("let", "\\", "if", "case", "do", "mdo", "proc"))
_ATOM_WORDS = _BLOCK_WORDS | frozenset((
    "(", "[", "(#", "_", "[|", "[||", "[p|", "[d|", "[t|", "(|", "'", "''"))
_BLOCK_NODES = frozenset(("let", "lambda", "lambda-case", "lambda-cases", "if", "case", "do", "mdo", "proc"))
_ARROW_TAILS = ("-<", ">-", "-<<", ">>-")
_PATTERN_LEAVES = _LITERALS | frozenset(("con", "primitive", "wildcard", "splice", "quasi-quote", "type-argument",
                                         "embedded-type"))
_PATTERN_PARENTS = frozenset(("tuple", "unboxed-tuple", "unboxed-alternative", "list", "paren", "as", "lazy", "bang",
                              "or"))


class ExpressionParser(TypeParser):
    def __init__(self, stream, extensions):
        super().__init__(stream, extensions)
        self.commands = 0  # The number of enclosing `proc` bodies, where `-<` is allowed.

    # Settling what was read.

    def as_expression(self, node, mark):
        """Reject the pattern-only nodes read since `mark`."""
        for item in self.undecided[mark:]:
            if item.kind == "function":
                continue
            what = {"as": "an as-pattern", "lazy": "a lazy pattern", "bang": "a bang pattern", "view": "a view pattern",
                    "or": "an or-pattern"}[item.kind]
            raise SourceError(item.position, f"{what} in an expression")
        del self.undecided[mark:]
        return node

    def as_pattern(self, node, mark):
        del self.undecided[mark:]
        self.check_pattern(node)
        return node

    def check_pattern(self, node):
        kind = node.kind
        if kind == "var":
            if "." in node.value and node.value[0].isupper():
                raise SourceError(node.position, f"a pattern cannot bind the qualified name {node.value}")
        elif kind in _PATTERN_LEAVES:
            pass
        elif kind in _PATTERN_PARENTS:
            for child in node.children:
                self.check_pattern(child)
        elif kind == "apply":
            if node.children[0].kind != "con":
                raise SourceError(node.position, "only a constructor can be applied in a pattern")
            for child in node.children[1:]:
                self.check_pattern(child)
        elif kind == "operators":
            self.check_operator_pattern(node)
        elif kind == "record":
            for field in node.children[1:]:
                for child in field.children:
                    self.check_pattern(child)
        elif kind == "typed":
            self.check_pattern(node.children[0])
        elif kind == "view":
            self.need("ViewPatterns", node.position, "a view pattern")
            self.check_pattern(node.children[1])
        elif kind == "negate" and node.children[0].kind in ("integer", "fraction"):
            pass
        elif kind != "function":
            raise SourceError(node.position, "this expression is not a pattern")

    def check_operator_pattern(self, node):
        items = node.children
        if "NPlusKPatterns" in self.extensions and len(items) == 3 and items[0].kind == "var" \
                and items[1].kind == "operator" and items[1].value == "+" and items[2].kind == "integer":
            node.kind, node.value, node.children = "n-plus-k", items[2].value, [items[0]]
            return
        for index, item in enumerate(items):
            if item.kind == "minus":
                if items[index + 1].kind not in ("integer", "fraction"):
                    raise SourceError(item.position, "only a number can be negated in a pattern")
            elif item.kind == "operator":
                if not is_constructor_name(item.value):
                    raise SourceError(item.position, f"the operator {item.value} is not a constructor in a pattern")
            else:
                self.check_pattern(item)

    def pattern(self):
        """A pattern as read by `exp`."""
        mark = len(self.undecided)
        return self.as_pattern(self.undecided_expression(), mark)

    def expression(self):
        mark = len(self.undecided)
        return self.as_expression(self.undecided_expression(), mark)

    # Expressions.

    def undecided_expression(self):
        """exp: an operator expression with its signature, or an arrow application."""
        token = self.stream.current
        if token.kind == "pragma" and token.text == "SCC":
            return Node("cost-centre", token.position, self.cost_centre(), [self.undecided_expression()])
        if self.at("type"):
            return self.embedded_type()
        return self.typed(self.operator_expression())

    def typed(self, body):
        if self.take("::"):
            return Node("typed", body.position, None, [body, self.type()])
        token = self.stream.current
        if token.kind == "reserved" and token.text in _ARROW_TAILS:
            if not self.commands:
                raise SourceError(token.position, f"{token.text} outside the body of a proc expression")
            self.stream.advance()
            return Node("arrow-application", body.position, token.text, [body, self.undecided_expression()])
        return body

    def embedded_type(self):
        position = self.stream.advance().position
        self.need("ExplicitNamespaces", position, "a type in an expression")
        return Node("embedded-type", position, None, [self.type_atom()])

    def cost_centre(self):
        """The label of an SCC pragma in an expression."""
        self.stream.advance()
        token = self.stream.current
        if token.kind not in ("string", "varid"):
            raise self.unexpected("a cost centre name")
        self.stream.advance()
        self.expect_pragma_end()
        return token.value if token.kind == "string" else token.text

    def element(self):
        """What may stand in a list or a field: also view patterns and arrows, but no section."""
        node, is_section = self.element_or_section()
        if is_section:
            raise SourceError(node.position, "an operator section must have its own parentheses")
        return node

    def element_or_section(self):
        """(node, False) or (section, True); only parentheses around it make a section valid."""
        frames, mark = [], len(self.undecided)
        token = self.stream.current
        if token.kind == "pragma" and token.text == "SCC" or self.at("type"):
            return self.undecided_expression(), False
        section = self.right_section()
        if section is not None:
            return section, True
        while True:
            position = self.stream.current.position
            if self.at("forall"):
                self.need("RequiredTypeArguments", position, "forall in an expression")
                visible, binders = self.telescope()
                frames.append(("forall", position, visible, [binders]))
                continue
            body = self.operator_expression(trailing=True)
            if body.kind == "open-section":
                if frames:
                    raise SourceError(body.position, "an operator section must have its own parentheses")
                body.kind = "left-section"
                return body, True
            if self.at("->"):
                is_view = "ViewPatterns" in self.extensions or "RequiredTypeArguments" not in self.extensions
                self.stream.advance()
                if is_view:
                    self.as_expression(body, mark)
                frames.append(("view" if is_view else "function", position, None, [body]))
                mark = len(self.undecided)
            elif self.at("=>"):
                self.need("RequiredTypeArguments", position, "a context in an expression")
                self.stream.advance()
                frames.append(("qualified", position, None, [self.context_of(body)]))
            elif self.at_prefix("%"):
                multiplicity = self.multiplicity()
                self.expect("->")
                frames.append(("linear-function", position, None, [multiplicity, body]))
            else:
                body = self.typed(body)
                break
        while frames:
            kind, position, value, children = frames.pop()
            body = Node(kind, position, value, children + [body])
            if kind == "view":
                self.undecided.append(body)
        return body, False

    def right_section(self):
        token = self.stream.current
        if token.kind not in OPERATOR_KINDS and not self.at("`"):
            return None
        if token.text == "-" and token.kind == "varsym" and "LexicalNegation" not in self.extensions:
            return None
        operator = self.operator()
        return Node("right-section", token.position, None, [operator, self.operator_expression()])

    def operator_expression(self, trailing=False):
        """Operands and operators as a flat list. With `trailing`, the last operator may lack its operand."""
        position, parts = self.stream.current.position, []
        while True:
            token = self.stream.current
            if token.kind == "varsym" and token.text == "-":
                self.stream.advance()
                parts.append(Node("minus", token.position))
                parts.append(self.application())
            elif parts and token.kind == "pragma" and token.text == "SCC":
                parts.append(self.annotated_operand())
            else:
                parts.append(self.application())
            operator = self.operator()
            if operator is None:
                break
            if trailing and self.ends_section():
                left = parts[0] if len(parts) == 1 else Node("operators", position, None, parts)
                return Node("open-section", position, None, [left, operator])
            parts.append(operator)
        return parts[0] if len(parts) == 1 else Node("operators", position, None, parts)

    def ends_section(self):
        return self.at(")") or self.at("#)") or self.at(",") or self.at("]") or self.at("|")

    def annotated_operand(self):
        """An operand after an SCC pragma, which covers this operand only."""
        position = self.stream.current.position
        label = self.cost_centre()
        token = self.stream.current
        if token.kind == "pragma" and token.text == "SCC":
            return Node("cost-centre", position, label, [self.annotated_operand()])
        if token.kind == "varsym" and token.text == "-":
            self.stream.advance()
            operand = Node("operators", token.position, None, [Node("minus", token.position), self.application()])
        else:
            operand = self.application()
        return Node("cost-centre", position, label, [operand])

    def application(self):
        """fexp: an operand applied to arguments and types."""
        position = self.stream.current.position
        if self.at("static"):
            self.stream.advance()
            head = Node("static", position, None, [self.atom()])
        else:
            head = self.atom()
        arguments = []
        while True:
            token = self.stream.current
            if token.kind == "prefix" and token.text == "@":
                self.need("TypeApplications", token.position, "a type argument")
                self.stream.advance()
                arguments.append(Node("type-argument", token.position, None, [self.type_atom()]))
            elif self.starts_atom():
                arguments.append(self.atom())
            else:
                break
        if not arguments:
            return head
        if "BlockArguments" not in self.extensions:
            for item in [head] + arguments:
                if item.kind in _BLOCK_NODES:
                    self.need("BlockArguments", item.position, f"{item.kind} as a function or an argument")
        return Node("apply", position, None, [head] + arguments)

    def starts_atom(self):
        token = self.stream.current
        if token.kind in _ATOM_KINDS:
            return True
        if token.kind == "reserved":
            return token.text in _ATOM_WORDS
        return token.kind == "prefix" and token.text in ("!", "~", "-", "$", "$$")

    def atom(self):
        """aexp: a prefix form, a block construct, or a simple expression with its fields."""
        token = self.stream.current
        position = token.position
        if token.kind == "prefix" and token.text in ("!", "~", "-"):
            self.stream.advance()
            if token.text == "-":
                return Node("negate", position, None, [self.atom()])
            if token.text == "!":
                self.need("BangPatterns", position, "a bang pattern")
            node = Node("bang" if token.text == "!" else "lazy", position)
            self.undecided.append(node)
            node.children.append(self.atom())
            return node
        if token.kind == "varid":
            following = self.stream.after_current()
            if following.kind == "tight" and following.text == "@":
                self.stream.advance()
                self.stream.advance()
                node = Node("as", position, token.text)
                self.undecided.append(node)
                node.children.append(self.atom())
                return node
        if token.kind == "reserved" and token.text in _BLOCK_WORDS:
            return self.block_construct(token)
        body = self.simple()
        while True:
            token = self.stream.current
            if token.kind == "reserved" and token.text == "{":
                body = self.record(body)
            elif token.kind == "tight" and token.text == ".":
                self.stream.advance()
                body = Node("get-field", position, self.field_name(), [body])
            else:
                return body

    def field_name(self):
        return self.name(("varid",), "a field name").text

    def block_construct(self, token):
        position, word = token.position, token.text
        self.stream.advance()
        if word == "let":
            bindings = self.bindings()
            return self.let_expression(position, bindings)
        if word == "\\":
            return self.lambda_expression(position)
        if word == "if":
            return self.conditional(position)
        if word == "case":
            subject = self.expression()
            self.expect("of")
            return Node("case", position, None, [subject, self.alternatives(self.alternative)])
        if word == "proc":
            mark = len(self.undecided)
            pattern = self.as_pattern(self.atom(), mark)
            self.expect("->")
            self.commands += 1
            body = self.expression()
            self.commands -= 1
            return Node("proc", position, None, [pattern, body])
        return Node(word, position, token.value, self.statements(position))

    def let_expression(self, position, bindings):
        self.expect("in")
        return Node("let", position, None, [bindings, self.expression()])

    def lambda_expression(self, position):
        if self.at("case") or self.at("cases"):
            word = self.stream.current.text
            self.need("LambdaCase", self.stream.current.position, f"\\{word}")
            self.stream.advance()
            if word == "case":
                return Node("lambda-case", position, None, [self.alternatives(self.alternative)])
            return Node("lambda-cases", position, None, [self.alternatives(self.clause_alternative, starts=("|",))])
        patterns = self.argument_patterns()
        if not patterns.children:
            raise self.unexpected("a pattern")
        self.expect("->")
        return Node("lambda", position, None, [patterns, self.expression()])

    def argument_patterns(self):
        position, patterns = self.stream.current.position, []
        while True:
            token = self.stream.current
            if token.kind == "prefix" and token.text == "@":
                self.stream.advance()
                patterns.append(Node("type-argument", token.position, None, [self.type_atom()]))
            elif self.starts_atom():
                mark = len(self.undecided)
                patterns.append(self.as_pattern(self.atom(), mark))
            else:
                return Node("patterns", position, None, patterns)

    def conditional(self, position):
        if self.at("|") or self.at("{"):
            return self.multiple_conditional(position)
        condition = self.expression()
        self.optional_semicolon("then")
        self.expect("then")
        first = self.expression()
        self.optional_semicolon("else")
        self.expect("else")
        return Node("if", position, None, [condition, first, self.expression()])

    def optional_semicolon(self, word):
        """In a do block, `then` and `else` may stand at the column of the statements."""
        if self.at_semicolon() and self.next_is(word):
            self.need("DoAndIfThenElse", self.stream.current.position, f"a semicolon before {word}")
            self.stream.advance()

    def multiple_conditional(self, position):
        self.need("MultiWayIf", position, "an if with guards")
        explicit = self.take("{")
        if not self.at("|"):
            raise self.unexpected("|")
        choices = self.guarded("->")
        self.close_block(explicit)
        return Node("multi-if", position, None, choices)

    # Alternatives, right-hand sides and bindings.

    def alternatives(self, item, starts=()):
        position = self.stream.current.position
        return Node("alternatives", position, None, self.block(item, starts=starts))

    def alternative(self):
        """One pattern with its right-hand side. Patterns separated by semicolons form an or-pattern."""
        position = self.stream.current.position
        choices = [self.pattern()]
        while self.at_semicolon() and "OrPatterns" in self.extensions:
            self.stream.advance()
            choices.append(self.pattern())
        pattern = choices[0] if len(choices) == 1 else Node("or", position, None, choices)
        patterns = Node("patterns", position, None, [pattern])
        return Node("alternative", position, None, [patterns, self.right_side("->")])

    def clause_alternative(self):
        position = self.stream.current.position
        patterns = self.argument_patterns()
        return Node("alternative", position, None, [patterns, self.right_side("->")])

    def right_side(self, sign):
        """`= e` or `-> e` or guards, with the bindings of `where`."""
        position = self.stream.current.position
        if self.at("|"):
            children = self.guarded(sign)
        else:
            self.expect(sign)
            children = [self.expression()]
        if self.at("where"):
            children.append(self.where(self.declaration))
        return Node("right-side", position, None, children)

    def where(self, item):
        """`where` with a block of declarations, or with implicit parameters."""
        position = self.expect("where").position
        return Node("where", position, None, self.declarations(item))

    def bindings(self):
        """The block after `let`."""
        position = self.stream.current.position
        return Node("bindings", position, None, self.declarations(self.declaration))

    def guarded(self, sign):
        choices = []
        while self.at("|"):
            position = self.stream.advance().position
            guards = Node("guards", position, None, self.qualifiers())
            self.expect(sign)
            choices.append(Node("guarded", position, None, [guards, self.expression()]))
        return choices

    def qualifiers(self):
        items = [self.qualifier()]
        while self.take(","):
            items.append(self.qualifier())
        return items

    def qualifier(self):
        """A binding, a let or a condition; also a statement of a do block."""
        token = self.stream.current
        if self.at("let"):
            self.stream.advance()
            bindings = self.bindings()
            if not self.at("in"):
                return Node("let-statement", token.position, None, bindings.children)
            body = self.let_expression(token.position, bindings)
            return Node("expression", token.position, None, [body])
        if self.at("then"):
            return self.transform()
        mark = len(self.undecided)
        body = self.undecided_expression()
        if self.at("<-"):
            pattern = self.as_pattern(body, mark)
            self.stream.advance()
            return Node("bind", token.position, None, [pattern, self.expression()])
        return Node("expression", token.position, None, [self.as_expression(body, mark)])

    def transform(self):
        """The qualifiers of a transforming comprehension that start with `then`."""
        position = self.stream.current.position
        self.need("TransformListComp", position, "then in a comprehension")
        self.stream.advance()
        words, parts = "then", []
        if self.take_word("group"):
            words = "then group"
        else:
            parts.append(self.expression())
        if self.take("by"):
            words += " by"
            parts.append(self.expression())
        if words.startswith("then group"):
            self.expect("using")
            words += " using"
            parts.append(self.expression())
        return Node("transform", position, words, parts)

    def statements(self, position):
        """The statements of a do block; the last one must be an expression."""
        items = self.block(self.statement)
        if not items or items[-1].kind != "expression":
            where = items[-1].position if items else position
            raise SourceError(where, "the last statement of a do block must be an expression")
        return items

    def statement(self):
        if self.at("rec"):
            position = self.stream.advance().position
            return Node("rec", position, None, self.block(self.statement))
        return self.qualifier()

    # Simple expressions.

    def simple(self):
        """aexp2: names, literals, brackets, quotations and splices."""
        token = self.stream.current
        position, kind = token.position, token.kind
        if kind in _ATOM_KINDS:
            self.stream.advance()
            if kind in ("varid", "qvarid"):
                return Node("var", position, token.text)
            if kind in ("conid", "qconid"):
                return Node("con", position, token.text)
            if kind == "ipvar":
                return Node("implicit-variable", position, token.value)
            if kind == "quasi":
                return Node("quasi-quote", position, (token.text, token.value))
            return Node(kind, position, token.value)
        if kind == "prefix" and token.text in ("$", "$$"):
            return self.splice()
        if kind == "reserved":
            text = token.text
            if text == "(":
                return self.parentheses()
            if text == "(#":
                return self.unboxed()
            if text == "[":
                return self.brackets()
            if text == "_":
                self.stream.advance()
                return Node("wildcard", position)
            if text in ("'", "''"):
                return self.name_quotation()
            if text in ("[|", "[||", "[p|", "[d|", "[t|"):
                return self.quotation()
            if text == "(|":
                return self.arrow_form()
        raise self.unexpected("an expression")

    def parentheses(self):
        position = self.stream.current.position
        built_in = self.built_in_constructor()
        if built_in is not None:
            return built_in
        self.stream.advance()
        token = self.stream.current
        if self.next_is(")") and (token.kind in OPERATOR_KINDS or self.at("->")):
            self.stream.advance()
            self.stream.advance()
            kind = "con" if token.text == "->" or is_constructor_name(token.text) else "var"
            return Node(kind, position, token.text)
        if token.kind == "prefix" and token.text == ".":
            return self.projection(position)
        items = []
        if not self.at(","):
            first, is_section = self.element_or_section()
            if is_section:
                self.expect(")")
                first.position = position
                return first
            items = [first]
            if self.at(";"):
                items = self.or_pattern(items)
        items = self.elements(items, ")")
        return Node("tuple" if len(items) > 1 else "paren", position, None, items)

    def or_pattern(self, items):
        position = items[0].position
        self.need("OrPatterns", position, "an or-pattern")
        while self.take(";"):
            items.append(self.element())
        node = Node("or", position, None, items)
        self.undecided.append(node)
        return [node]

    def projection(self, position):
        names = []
        while self.at_prefix(".") if not names else self.stream.current.kind == "tight":
            self.stream.advance()
            names.append(self.field_name())
        self.expect(")")
        return Node("projection", position, ".".join(names))

    def elements(self, items, close):
        """The elements of a tuple up to its closing bracket; `items` holds the first one unless it is missing."""
        if not items:
            items.append(self.missing())
        while self.take(","):
            items.append(self.missing() if self.at(",") or self.at(close) else self.element())
        self.expect(close)
        return items

    def missing(self):
        """The place of an absent element in a tuple section."""
        position = self.stream.current.position
        self.need("TupleSections", position, "a tuple section")
        return Node("missing", position)

    def unboxed(self):
        position = self.stream.current.position
        built_in = self.built_in_constructor()
        if built_in is not None:
            return built_in
        self.stream.advance()
        before = 0
        while self.take("|"):
            before += 1
        items = [] if self.at(",") else [self.element()]
        if not before and not self.at("|"):
            return Node("unboxed-tuple", position, None, self.elements(items, "#)"))
        bars = before
        while self.take("|"):
            bars += 1
        self.expect("#)")
        return Node("unboxed-alternative", position, (before + 1, bars + 1), items)

    def brackets(self):
        """A list, a range or a comprehension."""
        position = self.stream.advance().position
        if self.take("]"):
            return Node("con", position, "[]")
        items = [self.element()]
        if self.at("|"):
            return self.comprehension(position, items[0])
        while self.take(","):
            items.append(self.element())
        if len(items) <= 2 and self.take(".."):
            form = "from" if len(items) == 1 else "from-then"
            if not self.at("]"):
                form += "-to"
                items.append(self.element())
            self.expect("]")
            return Node("range", position, form, items)
        self.expect("]")
        return Node("list", position, None, items)

    def comprehension(self, position, body):
        branches = []
        while self.at("|"):
            bar = self.stream.advance().position
            if branches:
                self.need("ParallelListComp", bar, "a comprehension with parallel branches")
            branches.append(Node("qualifiers", bar, None, self.qualifiers()))
        self.expect("]")
        return Node("comprehension", position, None, [body] + branches)

    def record(self, body):
        """Construction or update with the fields between braces."""
        self.need("TraditionalRecordSyntax", self.expect("{").position, "a record")
        fields = []
        while not self.at("}"):
            position = self.stream.current.position
            if self.take(".."):
                self.need("RecordWildCards", position, ".. in a record")
                fields.append(Node("all-fields", position))
                break
            fields.append(self.field(position))
            if not self.take(","):
                break
        self.expect("}")
        if body.kind == "con":
            return Node("record", body.position, None, [body] + fields)
        for field in fields:
            if field.kind == "all-fields":
                raise SourceError(field.position, ".. in a record update")
        return Node("record-update", body.position, None, [body] + fields)

    def field(self, position):
        name = self.name(("varid", "qvarid"), "a field name", ("varsym", "qvarsym")).text
        while self.stream.current.kind == "tight" and self.stream.current.text == ".":
            self.need("OverloadedRecordUpdate", position, "a nested field")
            self.stream.advance()
            name += "." + self.field_name()
        if not self.take("="):
            self.need("NamedFieldPuns", position, "a field without a value")
            return Node("field-pun", position, name)
        return Node("field", position, name, [self.element()])

    # Quotations, splices and arrow notation.

    def splice(self):
        token = self.stream.advance()
        body = self.simple()
        return Node("splice" if token.text == "$" else "typed-splice", token.position, None, [body])

    def name_quotation(self):
        token = self.stream.advance()
        self.need("TemplateHaskellQuotes", token.position, "a quoted name")
        body = self.simple() if token.text == "'" else self.type_atom()
        if body.kind not in ("var", "con"):
            raise SourceError(body.position, "expected a name after the quotation mark")
        return Node("quoted-name" if token.text == "'" else "quoted-type-name", token.position, None, [body])

    def quotation(self):
        token = self.stream.advance()
        self.need("TemplateHaskellQuotes", token.position, "a quotation")
        text = token.text
        if text == "[d|":
            return self.quoted(token, "quoted-declarations", self.top_block())
        if text == "[t|":
            return self.quoted(token, "quoted-type", [self.type_with_kind()])
        if text == "[p|":
            mark = len(self.undecided)
            return self.quoted(token, "quoted-pattern", [self.as_pattern(self.operator_expression(), mark)])
        body = [self.expression()]
        return self.quoted(token, "quoted-expression" if text == "[|" else "typed-quotation", body)

    def quoted(self, token, kind, children):
        self.expect("||]" if token.text == "[||" else "|]")
        return Node(kind, token.position, None, children)

    def arrow_form(self):
        position = self.stream.advance().position
        items = [self.atom()]
        while self.starts_atom():
            items.append(self.atom())
        self.expect("|)")
        return Node("arrow-form", position, None, items)
