"""Declarations: bindings, signatures, data types, classes, instances, foreign imports and pragmas."""
from ..source_tree import Node, SourceError
from .expression_parser import ExpressionParser
from .parser_base import is_constructor_name

_FIXITIES = ("infix", "infixl", "infixr")
_CALLING_CONVENTIONS = {"ccall": None, "stdcall": None, "prim": None, "javascript": None, "capi": "CApiFFI"}
_SAFETY = {"safe": None, "unsafe": None, "interruptible": "InterruptibleFFI"}
_OVERLAPS = frozenset(("OVERLAPPING", "OVERLAPPABLE", "OVERLAPS", "INCOHERENT"))
_STRATEGIES = ("stock", "anyclass")


class DeclarationParser(ExpressionParser):
    # Lists of declarations.

    def declarations(self, item):
        """A block of declarations with the clauses of each function grouped."""
        return group_clauses(self.block(item))

    def top_block(self):
        return self.declarations(self.top_declaration)

    def top_declaration(self):
        token = self.stream.current
        position = token.position
        if token.kind == "reserved":
            text = token.text
            if text in ("data", "newtype"):
                self.stream.advance()
                return self.data_declaration(text, position)
            if text == "type":
                self.stream.advance()
                return self.type_declaration(position)
            if text == "class":
                return self.class_declaration()
            if text == "instance":
                return self.instance_declaration()
            if text == "deriving":
                return self.standalone_deriving()
            if text == "default":
                return self.default_declaration()
            if text == "foreign":
                return self.foreign_declaration()
            if text == "import":
                raise SourceError(position, "an import after the first declaration")
        elif token.kind == "pragma":
            if token.text == "RULES":
                return self.rules()
            if token.text in ("DEPRECATED", "WARNING"):
                return self.warnings()
            if token.text == "ANN":
                return self.annotation()
        return self.declaration(top=True)

    def declaration(self, top=False):
        """decl: what may also stand in where and let."""
        token = self.stream.current
        if token.kind == "reserved":
            if token.text in _FIXITIES:
                return self.fixity()
            if token.text == "pattern":
                if not top:
                    raise SourceError(token.position, "a pattern synonym must stand at the top level of a module")
                return self.pattern_synonym()
        elif token.kind == "pragma":
            return self.declaration_pragma()
        elif token.kind == "ipvar":
            self.stream.advance()
            self.expect("=")
            return Node("implicit-binding", token.position, token.value, [self.expression()])
        return self.binding(top)

    # Bindings and signatures.

    def binding(self, top=False):
        """A signature, a function clause, a pattern binding, or a splice as a declaration."""
        position, mark = self.stream.current.position, len(self.undecided)
        multiplicity = []
        if self.at_prefix("%"):
            multiplicity = [Node("multiplicity", position, None, [self.multiplicity()])]
        left = self.operator_expression()
        if self.at(",") and not multiplicity:
            self.as_expression(left, mark)
            names = [self.signature_name(left)]
            while self.take(","):
                names.append(self.variable())
            self.expect("::")
            return Node("signature", position, None, names + [self.type()])
        if self.take("::"):
            written = self.type()
            if not self.at("=") and not self.at("|") and not multiplicity:
                self.as_expression(left, mark)
                return Node("signature", position, None, [self.signature_name(left), written])
            left = Node("typed", position, None, [left, written])
        if self.at("=") or self.at("|"):
            node = self.bound(position, left, mark)
            node.children = multiplicity + node.children
            return node
        if left.kind in ("splice", "typed-splice", "quasi-quote"):
            return Node("splice-declaration", position, None, [left])
        if top:
            self.need("TemplateHaskell", position, "an expression as a declaration")
            return Node("splice-declaration", position, None, [self.as_expression(left, mark)])
        raise self.unexpected("= or ::")

    def signature_name(self, node):
        if node.kind != "var" or "." in node.value and node.value[0].isupper():
            raise SourceError(node.position, "a type signature needs a variable name")
        return node

    def bound(self, position, left, mark):
        """The binding of `left`, whose `=` or guards come next."""
        del self.undecided[mark:]
        function = _function_left_side(left)
        if function is None:
            self.check_pattern(left)
            return Node("pattern-binding", position, None, [left, self.right_side("=")])
        name, style, arguments = function
        if "." in name.value and name.value[0].isupper():
            raise SourceError(name.position, f"a binding cannot define the qualified name {name.value}")
        for item in arguments:
            self.check_pattern(item)
        patterns = Node("patterns", arguments[0].position if arguments else name.position, None, arguments)
        clause = Node("clause", position, style, [patterns, self.right_side("=")])
        return Node("function", position, name.value, [clause])

    def fixity(self):
        token = self.stream.advance()
        precedence, position = 9, self.stream.current.position
        if self.stream.current.kind == "integer":
            precedence = self.stream.advance().value
        children = self.namespace()
        while True:
            if self.at("->"):
                arrow = self.stream.advance()
                operator = Node("operator", arrow.position, "->")
            else:
                operator = self.operator()
            if operator is None:
                raise self.unexpected("an operator")
            children.append(operator)
            if not self.take(","):
                break
        if not 0 <= precedence <= 9 and [item.value for item in children] != ["->"]:
            raise SourceError(position, "the precedence of an operator is from 0 to 9")
        return Node("fixity", token.position, (token.text, precedence), children)

    def namespace(self):
        token = self.stream.current
        if self.at("type") or self.at("data"):
            self.stream.advance()
            return [Node("namespace", token.position, token.text)]
        return []

    # Pattern synonyms.

    def pattern_synonym(self):
        position = self.stream.advance().position
        if self.stream.current.kind == "varid":
            left = self.variable()
            operator = self.operator()
            if operator is None or not is_constructor_name(operator.value):
                raise SourceError(position, "malformed left side of a pattern synonym")
            name, parameters = operator.value, Node("infix", left.position, None, [left, self.variable()])
        else:
            first = self.constructor()
            if self.at(",") or self.at("::"):
                names = [first]
                while self.take(","):
                    names.append(self.constructor())
                self.expect("::")
                return Node("pattern-signature", position, None, names + [self.type()])
            name, where = first.value, self.stream.current.position
            if self.take("{"):
                fields = [self.variable()]
                while self.take(","):
                    fields.append(self.variable())
                self.expect("}")
                parameters = Node("record", where, None, fields)
            else:
                fields = []
                while self.stream.current.kind == "varid":
                    fields.append(self.variable())
                parameters = Node("prefix", where, None, fields)
        one_way = self.at("<-")
        if not one_way and not self.at("="):
            raise self.unexpected("= or <-")
        self.stream.advance()
        children = [parameters, self.pattern()]
        if one_way and self.at("where"):
            clauses = self.where(self.synonym_clause)
            for item in clauses.children:
                if item.value != name:
                    raise SourceError(item.position, f"expected a definition of the pattern synonym {name}")
            if not clauses.children:
                raise SourceError(clauses.position, f"the pattern synonym {name} has no definition after where")
            children.append(clauses)
        return Node("one-way-pattern" if one_way else "two-way-pattern", position, name, children)

    def synonym_clause(self):
        """A clause that defines a pattern synonym as an expression; its left side has the form of a pattern."""
        position, mark = self.stream.current.position, len(self.undecided)
        left = self.as_pattern(self.operator_expression(), mark)
        style, arguments = None, []
        if left.kind == "apply":
            left, arguments = left.children[0], left.children[1:]
        elif left.kind == "operators" and len(left.children) == 3:
            arguments, left, style = [left.children[0], left.children[2]], left.children[1], "infix"
        if left.kind not in ("con", "operator"):
            raise SourceError(position, "expected a definition of the pattern synonym")
        patterns = Node("patterns", arguments[0].position if arguments else left.position, None, arguments)
        clause = Node("clause", position, style, [patterns, self.right_side("=")])
        return Node("function", position, left.value, [clause])

    # Data types.

    def data_declaration(self, word, position, in_class=None):
        """A data or newtype declaration after its keyword; also families and instances."""
        prefix = ""
        if word != "type-data":
            if word == "data" and in_class != "instance" and self.take_word("family") or in_class == "class":
                if word != "data":
                    raise SourceError(position, "a newtype in a class")
                return self.data_family(position)
            if self.take("instance") or in_class == "instance":
                prefix = "-instance"
        children = []
        if self.stream.current.kind == "pragma" and self.stream.current.text == "CTYPE":
            children.append(self.c_type())
        if prefix:
            children += self.instance_head()
        else:
            children += self.declaration_head()
            if children[-2:-1] and children[-2].kind == "context":
                self.need("DatatypeContexts", children[-2].position, "the context of a data type")
        self.kind_annotation(children)
        if self.at("where"):
            start = self.stream.advance().position
            self.need("GADTSyntax", start, "where in a data declaration")
            children.append(Node("gadt-constructors", start, None,
                                 self.block(self.gadt_constructor, ends=("deriving",))))
        elif self.at("=") and children[-1].kind != "kind":
            start = self.stream.advance().position
            constructors = [self.data_constructor()]
            while self.take("|"):
                constructors.append(self.data_constructor())
            children.append(Node("constructors", start, None, constructors))
        while self.at("deriving"):
            children.append(self.deriving())
        return Node(word + prefix, position, None, children)

    def instance_head(self):
        """Binders, context and type of a data family instance."""
        children = []
        if self.at("forall"):
            _, binders = self.telescope()
            children.append(binders)
        left = self.operator_type()
        if self.take("=>"):
            children.append(self.context_of(left))
            left = self.operator_type()
        children.append(left)
        return children

    def data_family(self, position):
        self.need("TypeFamilies", position, "a data family")
        children = [self.head_of(self.operator_type())]
        self.kind_annotation(children)
        return Node("data-family", position, None, children)

    def kind_annotation(self, children):
        """Add the kind that may follow the head of a data type or family."""
        if self.at("::"):
            position = self.stream.advance().position
            self.need("KindSignatures", position, "a kind signature")
            children.append(Node("kind", position, None, [self.type()]))

    def c_type(self):
        """The C type of a CTYPE pragma, with its header when one is given."""
        position = self.stream.advance().position
        names = [self.string().value]
        if self.stream.current.kind == "string":
            names.append(self.string().value)
        self.expect_pragma_end()
        return Node("c-type", position, tuple(names))

    def data_constructor(self):
        position, children = self.stream.current.position, []
        if self.at("forall"):
            visible, binders = self.telescope()
            if visible:
                raise SourceError(position, "a visible forall in a constructor")
            children.append(binders)
        if self.at("(#"):
            body = self.unboxed_constructor()
        else:
            body = self.constructor_body()
            if self.take("=>"):
                children.append(self.context_of(body))
                body = self.unboxed_constructor() if self.at("(#") else self.constructor_body()
        kind, name, fields = self.constructor_parts(body)
        return Node(kind, position, name, children + fields)

    def constructor_body(self):
        self.fields_allowed = True
        body = self.operator_type()
        self.fields_allowed = False
        return body

    def unboxed_constructor(self):
        """An unboxed tuple, or an alternative of an unboxed sum with bars for the other ones."""
        position = self.stream.current.position
        if self.next_is("#)") or self.next_is(","):
            return self.unboxed_type()
        self.stream.advance()
        before = bars = 0
        while self.take("|"):
            before += 1
        items = [self.type_with_kind()]
        while not before and self.take(","):
            items.append(self.type_with_kind())
        while self.take("|"):
            bars += 1
        self.expect("#)")
        if before or bars:
            if len(items) > 1:
                raise SourceError(position, "an alternative of an unboxed sum has one field")
            return Node("unboxed-alternative", position, (before + 1, before + bars + 1), items)
        return Node("unboxed-tuple", position, None, items)

    def constructor_parts(self, body):
        """(node kind, constructor name, fields) of the type that a constructor was read as."""
        head, arguments = body, []
        if body.kind == "apply":
            head, arguments = body.children[0], body.children[1:]
        if head.kind == "con":
            if head.value[0] not in "([" and not is_constructor_name(head.value):
                raise SourceError(head.position, f"{head.value} is not a constructor name")
            if len(arguments) == 1 and arguments[0].kind == "fields":
                return "record-constructor", head.value, arguments[0].children
            for item in arguments:
                if item.kind == "fields":
                    raise SourceError(item.position, "record fields must be the only argument of a constructor")
            return "constructor", head.value, arguments
        if body.kind == "type-operators" and len(body.children) == 3 and body.children[1].kind == "operator":
            left, operator, right = body.children
            if not is_constructor_name(operator.value):
                raise SourceError(operator.position, f"{operator.value} is not a constructor operator")
            return "infix-constructor", operator.value, [left, right]
        if body.kind == "tuple":
            return "constructor", "(" + "," * (len(body.children) - 1) + ")", body.children
        if body.kind == "unboxed-tuple":
            return "constructor", "(#" + "," * (len(body.children) - 1) + "#)", body.children
        if body.kind == "unboxed-alternative":
            alternative, arity = body.value
            return "constructor", "(#" + "|" * (alternative - 1) + "_" + "|" * (arity - alternative) + "#)", \
                body.children
        raise SourceError(body.position, "malformed constructor in a data declaration")

    def gadt_constructor(self):
        position = self.stream.current.position
        names = [self.constructor()]
        while self.take(","):
            names.append(self.constructor())
        self.expect("::")
        self.fields_allowed = True
        written = self.type()
        self.fields_allowed = False
        inner = written
        while inner.kind in ("forall", "qualified"):
            inner = inner.children[-1]
        if inner.kind == "linear-function" and inner.children[1].kind == "fields":
            raise SourceError(inner.position, "the fields of a constructor need an ordinary arrow after them")
        return Node("gadt-constructor", position, None, names + [written])

    def deriving(self):
        position, strategy = self.expect("deriving").position, self.strategy()
        if self.at("("):
            built_in = self.built_in_constructor()
            if built_in is not None and built_in.value != "()":
                raise SourceError(built_in.position, "expected a class name")
            classes = []
            if built_in is None:
                self.stream.advance()
                classes.append(self.type_with_kind())
                while self.take(","):
                    classes.append(self.type_with_kind())
                self.expect(")")
        else:
            token = self.name(("conid", "qconid"), "a class name")
            classes = [Node("con", token.position, token.text)]
        if strategy is None and self.at_word("via"):
            via = self.stream.advance().position
            self.need("DerivingVia", via, "deriving via")
            classes.append(Node("via", via, None, [self.type_with_kind()]))
        return Node("deriving", position, strategy, classes)

    def strategy(self):
        token = self.stream.current
        if token.kind == "varid" and token.text in _STRATEGIES or self.at("newtype"):
            self.need("DerivingStrategies", token.position, "a deriving strategy")
            self.stream.advance()
            return token.text
        return None

    def standalone_deriving(self):
        position, strategy, children = self.expect("deriving").position, self.strategy(), []
        self.need("StandaloneDeriving", position, "a deriving declaration")
        if strategy is None and self.at_word("via"):
            via = self.stream.advance().position
            self.need("DerivingVia", via, "deriving via")
            children.append(Node("via", via, None, [self.type_with_kind()]))
        self.expect("instance")
        children += self.instance_pragmas()
        children.append(self.type())
        return Node("standalone-deriving", position, strategy, children)

    # Type synonyms, families and kinds.

    def type_declaration(self, position, in_class=None):
        """A declaration that starts with `type`, after that word."""
        if self.take("instance"):
            return self.type_equation("type-instance", position)
        if in_class == "instance":
            return self.type_equation("type-instance", position)
        if self.at_word("family") or in_class == "class":
            declared = self.take_word("family")
            return self.type_family(position, in_class, declared)
        if self.take("data"):
            return self.data_declaration("type-data", position)
        if self.at_word("role"):
            return self.role_annotation(position)
        left = self.operator_type()
        if self.at("::") or self.at(","):
            names = [left]
            while self.take(","):
                names.append(self.type_atom())
            for item in names:
                if item.kind != "con":
                    raise SourceError(item.position, "a kind signature needs the name of a type")
            self.need("StandaloneKindSignatures", self.expect("::").position, "the kind signature of a type")
            return Node("kind-signature", position, None, names + [self.type_with_kind()])
        head = self.head_of(left)
        self.expect("=")
        return Node("type-synonym", position, None, [head, self.type_with_kind()])

    def type_equation(self, kind, position):
        """An equation of a type family."""
        self.need("TypeFamilies", position, "an equation of a type family")
        children = []
        if self.at("forall"):
            _, binders = self.telescope()
            children.append(binders)
        children.append(self.operator_type())
        self.expect("=")
        children.append(self.type_with_kind())
        return Node(kind, position, None, children)

    def type_family(self, position, in_class, declared):
        """A family, or in a class the default equation of one."""
        if self.at("forall"):
            return self.type_equation("type-instance", position)
        self.need("TypeFamilies", position, "a type family")
        left = self.operator_type()
        if self.at("::"):
            children = [self.head_of(left)]
            self.kind_annotation(children)
            if self.take("|"):
                children.append(self.injectivity())
        elif self.at("="):
            start = self.stream.advance().position
            result = self.type_with_kind()
            if in_class and not declared and not self.at("|"):
                return Node("type-instance", position, None, [left, result])
            children = [self.head_of(left), Node("result", start, None, [self.binder_of(result)])]
            if self.take("|"):
                children.append(self.injectivity())
        else:
            children = [self.head_of(left)]
        if self.at("where") and not in_class:
            start = self.stream.advance().position
            children.append(Node("equations", start, None, self.block(self.family_equation, starts=("..",))))
        return Node("type-family", position, None, children)

    def family_equation(self):
        position = self.stream.current.position
        if self.take(".."):
            return Node("abstract-equations", position)
        return self.type_equation("equation", position)

    def injectivity(self):
        token = self.name(("varid",), "a type variable")
        self.expect("->")
        names = [self.variable()]
        while self.stream.current.kind == "varid":
            names.append(self.variable())
        return Node("injectivity", token.position, token.text, names)

    def role_annotation(self, position):
        self.need("RoleAnnotations", self.stream.advance().position, "a role annotation")
        name = self.type_atom()
        if name.kind != "con":
            raise SourceError(name.position, "a role annotation needs the name of a type")
        roles = []
        while self.stream.current.kind == "varid" or self.at("_"):
            token = self.stream.advance()
            if token.text not in ("nominal", "representational", "phantom", "_"):
                raise SourceError(token.position, f"unknown role {token.text}")
            roles.append(Node("role", token.position, token.text))
        return Node("role-annotation", position, name.value, roles)

    # Classes and instances.

    def class_declaration(self):
        position = self.expect("class").position
        children = self.declaration_head()
        if self.at("|"):
            children.append(self.dependencies())
        if self.at("where"):
            children.append(self.where(self.class_item))
        return Node("class", position, None, children)

    def dependencies(self):
        position, items = self.expect("|").position, []
        self.need("FunctionalDependencies", position, "a functional dependency")
        while True:
            start, sides = self.stream.current.position, []
            for _ in range(2):
                names, place = [], self.stream.current.position
                while self.stream.current.kind == "varid":
                    names.append(self.variable())
                sides.append(Node("variables", place, None, names))
                if len(sides) == 1:
                    self.expect("->")
            items.append(Node("dependency", start, None, sides))
            if not self.take(","):
                return Node("dependencies", position, None, items)

    def class_item(self):
        token = self.stream.current
        if self.take("type"):
            return self.type_declaration(token.position, in_class="class")
        if self.take("data"):
            self.take_word("family")
            return self.data_declaration("data", token.position, in_class="class")
        if self.take("default"):
            self.need("DefaultSignatures", token.position, "a default signature")
            name = self.signature_name(self.operator_expression())
            self.expect("::")
            return Node("default-signature", token.position, None, [name, self.type()])
        return self.declaration()

    def instance_declaration(self):
        position = self.expect("instance").position
        children = self.instance_pragmas()
        children.append(self.type())
        if self.at("where"):
            children.append(self.where(self.instance_item))
        return Node("instance", position, None, children)

    def instance_item(self):
        token = self.stream.current
        if self.take("type"):
            return self.type_declaration(token.position, in_class="instance")
        if self.at("data") or self.at("newtype"):
            self.stream.advance()
            return self.data_declaration(token.text, token.position, in_class="instance")
        return self.declaration()

    def instance_pragmas(self):
        children = self.name_warning()
        token = self.stream.current
        if token.kind == "pragma" and token.text in _OVERLAPS:
            self.stream.advance()
            self.expect_pragma_end()
            children.append(Node("overlap", token.position, token.text))
        return children

    def default_declaration(self):
        """The types that `default` tries, for all numeric classes or for one named class."""
        position, value = self.expect("default").position, None
        if self.stream.current.kind in ("conid", "qconid"):
            value = self.stream.advance().text
        self.expect("(")
        items = []
        while not self.at(")"):
            items.append(self.type_with_kind())
            if not self.take(","):
                break
        self.expect(")")
        return Node("default", position, value, items)

    def foreign_declaration(self):
        """foreign import or export: value is (calling convention, safety or None, entity or None)."""
        position = self.expect("foreign").position
        exported = self.take_word("export")
        if not exported:
            self.expect("import")
        convention = self.foreign_word(_CALLING_CONVENTIONS, "a calling convention")
        safety = entity = None
        if not exported and self.stream.current.kind == "varid" and self.stream.current.text in _SAFETY \
                and not self.next_is("::"):
            safety = self.foreign_word(_SAFETY, "a safety level")
        if self.stream.current.kind == "string":
            entity = self.string().value
        name = self.variable()
        self.expect("::")
        return Node("foreign-export" if exported else "foreign-import", position, (convention, safety, entity),
                    [name, self.type()])

    def foreign_word(self, words, wanted):
        token = self.stream.current
        if token.kind != "varid" or token.text not in words:
            raise self.unexpected(wanted)
        if words[token.text] is not None:
            self.need(words[token.text], token.position, token.text)
        self.stream.advance()
        return token.text

    # Pragmas.

    def declaration_pragma(self):
        token = self.stream.current
        position, text = token.position, token.text
        if text in ("INLINE", "INLINABLE", "NOINLINE", "INLINE CONLIKE", "NOINLINE CONLIKE", "OPAQUE"):
            self.stream.advance()
            children = [] if text == "OPAQUE" else self.activation()
            children.append(self.qualified_name())
            node = Node("inline", position, text, children)
        elif text in ("SPECIALIZE", "SPECIALIZE INLINE", "SPECIALIZE NOINLINE"):
            self.stream.advance()
            node = self.specialize(position, text)
        elif text == "COMPLETE":
            self.stream.advance()
            children = [self.constructor(qualified=True)]
            while self.take(","):
                children.append(self.constructor(qualified=True))
            if self.take("::"):
                children.append(Node("result", self.stream.current.position, None, [self.type_atom()]))
            node = Node("complete", position, None, children)
        elif text == "MINIMAL":
            self.stream.advance()
            children = [] if self.stream.current.kind == "pragma-end" else [self.formula()]
            node = Node("minimal", position, None, children)
        elif text == "SCC":
            self.stream.advance()
            children = [self.qualified_name()]
            if self.stream.current.kind == "string":
                children.append(Node("string", self.stream.current.position, self.string().value))
            node = Node("cost-centre-declaration", position, None, children)
        else:
            raise SourceError(position, f"a misplaced {text} pragma")
        self.expect_pragma_end()
        return node

    def qualified_name(self):
        token = self.stream.current
        if token.kind == "reserved" and token.text in ("(", "["):
            built_in = self.built_in_constructor()
            if built_in is not None:
                return built_in
        token = self.name(("varid", "conid", "qvarid", "qconid"), "a name", ("varsym", "consym", "qvarsym", "qconsym"))
        return Node("con" if is_constructor_name(token.text) else "var", token.position, token.text)

    def activation(self, rule=False):
        """The phases of a pragma: [1], [~1], and [~] for a rule that is never active."""
        if not self.at("["):
            return []
        position, value = self.stream.advance().position, ""
        if self.at_operator("~"):
            self.stream.advance()
            value = "~"
        if self.stream.current.kind == "integer":
            value += str(self.stream.advance().value)
        elif not rule or not value:
            raise self.unexpected("a phase number")
        self.expect("]")
        return [Node("activation", position, value)]

    def rule_binders(self):
        """Up to two foralls: the type variables, when there are two, and the variables."""
        found = []
        while self.at("forall") and len(found) < 2:
            position, binders = self.stream.advance().position, []
            while not self.at_operator("."):
                token = self.stream.current
                if self.take("("):
                    name = self.name(("varid",), "a variable")
                    self.expect("::")
                    binders.append(Node("binder", token.position, name.text, [self.type()]))
                    self.expect(")")
                else:
                    name = self.name(("varid",), "a variable")
                    binders.append(Node("binder", name.position, name.text))
            self.stream.advance()
            found.append(Node("binders", position, None, binders))
        return found

    def specialize(self, position, text):
        value = text.partition(" ")[2] or None
        if value is None and self.take("instance"):
            return Node("specialize-instance", position, None, [self.type()])
        children = self.activation() + self.rule_binders()
        mark = len(self.undecided)
        children.append(self.as_expression(self.operator_expression(), mark))
        if self.take("::"):
            children.append(self.type())
            while self.take(","):
                children.append(self.type())
        return Node("specialize", position, value, children)

    def formula(self):
        """The Boolean formula of a MINIMAL pragma: | binds less than a comma."""
        position, choices = self.stream.current.position, []
        while True:
            start, parts = self.stream.current.position, []
            while True:
                if self.at("(") and not (self.stream.after_current().kind in ("varsym", "consym")):
                    self.stream.advance()
                    parts.append(self.formula())
                    self.expect(")")
                else:
                    parts.append(self.variable_or_constructor())
                if not self.take(","):
                    break
            choices.append(parts[0] if len(parts) == 1 else Node("all-of", start, None, parts))
            if not self.take("|"):
                break
        return choices[0] if len(choices) == 1 else Node("any-of", position, None, choices)

    def pragma_items(self, item):
        """The items of a pragma that are separated by semicolons, written or from layout."""
        items = []
        while True:
            while self.at_semicolon():
                self.stream.advance()
            if self.stream.current.kind == "pragma-end":
                self.stream.advance()
                return items
            items.append(item())
            if not self.at_semicolon() and self.stream.current.kind != "pragma-end":
                raise self.unexpected("; or #-}")

    def rules(self):
        position = self.stream.advance().position
        return Node("rules", position, None, self.pragma_items(self.rule))

    def rule(self):
        name = self.string()
        children = self.activation(rule=True) + self.rule_binders()
        mark = len(self.undecided)
        children.append(self.as_expression(self.operator_expression(), mark))
        self.expect("=")
        children.append(self.expression())
        return Node("rule", name.position, name.value, children)

    def warnings(self):
        token = self.stream.advance()
        kind = "warnings" if token.text == "WARNING" else "deprecations"
        return Node(kind, token.position, None, self.pragma_items(self.warning))

    def warning(self):
        """Names with their messages; a category may come first."""
        position, children = self.stream.current.position, self.warning_category()
        children += self.namespace()
        children.append(self.variable_or_constructor())
        while self.take(","):
            children.append(self.variable_or_constructor())
        return Node("warning", position, self.messages(), children)

    def warning_category(self):
        if not self.at("in"):
            return []
        position = self.stream.advance().position
        return [Node("category", position, self.string().value)]

    def messages(self):
        if self.stream.current.kind == "string":
            return (self.string().value,)
        self.expect("[")
        messages = []
        while not self.at("]"):
            messages.append(self.string().value)
            if not self.take(","):
                break
        self.expect("]")
        return tuple(messages)

    def name_warning(self):
        """[the DEPRECATED or WARNING pragma of a module, an export or an instance] or []."""
        token = self.stream.current
        if token.kind != "pragma" or token.text not in ("DEPRECATED", "WARNING"):
            return []
        self.stream.advance()
        children = self.warning_category() if token.text == "WARNING" else []
        messages = self.messages()
        self.expect_pragma_end()
        return [Node("deprecated" if token.text == "DEPRECATED" else "warned", token.position, messages, children)]

    def annotation(self):
        position, target, children = self.stream.advance().position, "value", []
        if self.take("module"):
            target = "module"
        elif self.take("type"):
            target = "type"
            token = self.name(("conid",), "a type name", ("varsym", "consym"))
            children.append(Node("con", token.position, token.text))
        else:
            children.append(self.variable_or_constructor())
        mark = len(self.undecided)
        children.append(self.as_expression(self.atom(), mark))
        self.expect_pragma_end()
        return Node("annotation", position, target, children)


def _function_left_side(node):
    """(name node, "infix" or None, argument patterns) when `node` defines a function, else None."""
    extra = []
    while True:
        if node.kind == "var":
            return node, None, extra
        if node.kind == "apply":
            extra = node.children[1:] + extra
            node = node.children[0]
        elif node.kind == "paren" and extra:
            node = node.children[0]
        else:
            break
    if node.kind != "operators":
        return None
    items = node.children
    for index in range(len(items) - 1, -1, -1):
        item = items[index]
        if item.kind == "operator" and not is_constructor_name(item.value):
            return item, "infix", [_operand(items[:index]), _operand(items[index + 1:])] + extra
    return None


def _operand(items):
    return items[0] if len(items) == 1 else Node("operators", items[0].position, None, items)


def group_clauses(items):
    """Join neighbouring clauses with arguments of one function into one node."""
    grouped = []
    for item in items:
        if item.kind == "function" and grouped and grouped[-1].kind == "function" \
                and grouped[-1].value == item.value and grouped[-1].children[0].kind == "clause" \
                and item.children[0].kind == "clause" and grouped[-1].children[0].children[0].children:
            grouped[-1].children.extend(item.children)
        else:
            grouped.append(item)
    return grouped
