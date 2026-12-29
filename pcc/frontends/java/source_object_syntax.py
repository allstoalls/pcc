"""Syntax of the native object lane: classes with state, dispatch and references.

This parser reuses the owned tokens, statements and lambda syntax of
SourceParser. It adds the declarations and expressions which only the object
lane checks: instance members, `extends`/`implements`, interfaces, class type
parameters, `throws`, reference and nested arrays, `super` members, reference
casts and `instanceof`. Assignments of every target stay one `mutation` node.

Grammar outside this set keeps an explicit capability diagnostic. The
`trusted` flag marks the owned java.* definitions, the only source allowed to
declare a `native` method (an intrinsic of source_object_lowering).
"""
from dataclasses import replace
import re

from .floating_semantics import FLOAT_LITERAL
from .source_syntax import (
    ASSIGNMENTS, KEYWORDS, Node, PRECEDENCE, SourceClass, SourceField, SourceMethod, SourceParser,
    _VALUE_KEYWORDS,
)
from .source_types import ARRAY_COMPONENTS, ArrayType, DECLARED, NamedType, ObjectArrayType, Wildcard


IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")


def is_name(token):
    return IDENTIFIER.fullmatch(token.text) is not None and token.text not in _VALUE_KEYWORDS


def join_ellipses(tokens):
    """The `...` separator (JLS 3.11), which the shared scanner gives as dots."""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.text == "." and all(
                other.text == "." and (other.line, other.column) == (token.line, token.column + offset)
                for offset, other in enumerate(tokens[index:index + 3])) and len(tokens) > index + 2:
            token = replace(token, text="...")
            index += 2
        yield token
        index += 1


class ObjectParser(SourceParser):
    on_demand_types = True

    def __init__(self, source, filename, *, trusted=False):
        super().__init__(source, filename, class_model=True)
        self.trusted = trusted
        self.tokens = list(join_ellipses(self.tokens))

    # Types ---------------------------------------------------------------

    def array_suffix(self, dtype, *, local=False, signature=False):
        dimensions = 0
        while self.peek().text == "[" and self.peek(1).text == "]":
            token = self.take()
            self.take()
            if dtype == "void":
                token.error("an array component cannot have void type")
            dimensions += 1
        for _ in range(dimensions):
            dtype = self.array_of(dtype)
        return dtype

    def array_of(self, component):
        if component in ("float", "double"):
            self.peek().error("floating array components require the next array semantic domain",
                              code="java.unsupported.array-model-shape")
        return ArrayType(component) if component in ARRAY_COMPONENTS else ObjectArrayType(component)

    def reference_type_argument(self):
        token = self.take()
        if token.text not in DECLARED and token.text in KEYWORDS:
            token.error(f"expected a type argument, got {token.text!r}")
        dtype = self.array_suffix(self.declaration_type(token))
        if isinstance(dtype, str):
            token.error("a type argument must be a reference type")
        return dtype

    def class_type_parameters(self):
        """JLS 8.1.2 type parameters without bounds; bounds are an explicit gap."""
        names = []
        if self.accept("<"):
            while True:
                name = self.identifier(type_name=True)
                if self.peek().text == "extends":
                    self.peek().error("bounded type parameters require bound members and erasure",
                                      code="java.unsupported.generic-declarations")
                if name.text in {item.text for item in names}:
                    name.error("duplicate type parameter " + name.text)
                names.append(name)
                if not self.accept(","):
                    break
            self.expect(">")
        return tuple(names)

    def type_end(self, index):
        """Index after a possible reference type starting at `index`, or -1."""
        while True:
            if not is_name(self.peek(index)):
                return -1
            index += 1
            if self.peek(index).text != ".":
                break
            index += 1
        if self.peek(index).text == "<":
            depth = 0
            while True:
                text = self.peek(index).text
                if text in ("<", ">", ">>", ">>>"):
                    depth += 1 if text == "<" else -len(text)
                elif not (text in (".", ",", "?", "[", "]", "extends", "super") or text in DECLARED
                          or IDENTIFIER.fullmatch(text) and text not in KEYWORDS):
                    return -1
                index += 1
                if depth <= 0:
                    break
        while self.peek(index).text == "[" and self.peek(index + 1).text == "]":
            index += 2
        return index

    def reference_cast_start(self):
        """JLS 15.16: after `(`, a reference type, `)` and a UnaryExpressionNotPlusMinus."""
        if self.peek().text in ARRAY_COMPONENTS and self.peek(1).text == "[":
            return True
        end = self.type_end(0)
        if end < 0 or self.peek(end).text != ")":
            return False
        operand = self.peek(end + 1)
        return (operand.text in {"null", "this", "super", "new", "!", "~", "(", "true", "false"} or is_name(operand)
                or operand.text[0:1].isdigit() or operand.text[0:1] in ('"', "'"))

    # Declarations --------------------------------------------------------

    def class_declaration(self, mods, package, imports, static_imports, *, enclosing=None, enclosing_names=()):
        keyword = self.peek()
        if keyword.text in {"enum", "record", "@"}:
            keyword.error(keyword.text + " declarations require their own source domain",
                          code="java.unsupported.member-types")
        interface = keyword.text == "interface"
        allowed = {"public", "strictfp", "abstract"} | (set() if interface else {"final"})
        if enclosing is not None:
            allowed |= {"private", "protected", "static"}
        if mods - allowed or {"abstract", "final"} <= mods:
            keyword.error("invalid class or interface modifiers")
        self.expect("interface" if interface else "class")
        token = self.identifier(type_name=True)
        name = token.text
        if name in enclosing_names:
            token.error("member class cannot have the same simple name as an enclosing class")
        if enclosing is not None and not interface and not enclosing.is_interface and "static" not in mods:
            keyword.error("inner classes require an enclosing instance", code="java.unsupported.member-types")
        modifiers = set(mods)
        if interface:
            modifiers.add("abstract")
        if enclosing is not None:
            modifiers.add("static")
            if enclosing.is_interface:
                modifiers.add("public")
        owner = enclosing.name + "$" + name if enclosing is not None else (package + "/" if package else "") + name
        canonical = enclosing.source_name + "/" + name if enclosing is not None else owner
        program = SourceClass(owner, (), frozenset(modifiers), imports, token=token, static_imports=static_imports,
                              enclosing_name=enclosing.name if enclosing is not None else None,
                              canonical_name=canonical, is_interface=interface)
        program.type_parameters = self.class_type_parameters()
        interfaces = []
        if self.accept("extends"):
            if interface:
                interfaces.append(self.supertype("interface"))
                while self.accept(","):
                    interfaces.append(self.supertype("interface"))
            else:
                program.superclass = self.supertype("class")
        if not interface and self.accept("implements"):
            interfaces.append(self.supertype("interface"))
            while self.accept(","):
                interfaces.append(self.supertype("interface"))
        program.interfaces = tuple(interfaces)
        if self.peek().text == "permits":
            self.peek().error("sealed hierarchies require permitted-subclass checks",
                              code="java.unsupported.class-supertypes-generics")
        self.expect("{")
        self.class_body(program, package, (*enclosing_names, name))
        return program

    def class_body(self, program, package, enclosing_names):
        methods, fields, constructors, members = [], [], [], []
        # Instance and static steps keep their textual order (JLS 12.5, 12.4.2).
        initializers, initialization_steps, static_initializers = [], [], []
        while not self.accept("}"):
            if self.accept(";"):
                continue
            mods = self.modifiers()
            token = self.peek()
            if token.text in {"class", "interface", "enum", "record"} and (
                    token.text != "record" or is_name(self.peek(1)) and self.peek(2).text in {"(", "<"}):
                self.check_annotations("a class")
                members.append(self.class_declaration(mods, package, program.imports, program.static_imports,
                                                      enclosing=program, enclosing_names=enclosing_names))
                continue
            if token.text == "{":
                self.check_annotations("an initializer")
                if program.is_interface or mods - {"static"}:
                    token.error("invalid initializer")
                block = self.block()
                block.value = len(fields)
                if mods:
                    static_initializers.append(block)
                else:
                    initializers.append(block)
                    initialization_steps.append(block)
                continue
            if token.text == "default" and program.is_interface:
                self.take()
                mods = mods | self.modifiers(self.annotations) | {"default"}
                token = self.peek()
            type_parameters = ()
            if token.text == "<":
                if "static" not in mods:
                    token.error("generic instance methods and constructors require generic override and invocation rules",
                                code="java.unsupported.generic-declarations")
                type_parameters = self.class_type_parameters()
                token = self.peek()
            if token.text in {"transient", "volatile"}:
                token.error(token.text + " fields require the Java memory model or serialization",
                            code="java.unsupported.special-method-modifiers")
            if token.text == program.simple_name and self.peek(1).text == "(":
                if type_parameters:
                    token.error("generic constructors require their own invocation rules",
                                code="java.unsupported.generic-declarations")
                self.check_annotations("a constructor")
                self.take()
                if program.is_interface or mods - {"public", "private", "protected"}:
                    token.error("invalid constructor modifier")
                constructors.append(self.method_rest(program, token, "void", mods, None, constructor=True))
                continue
            result = self.take()
            result_type = self.array_suffix(self.declaration_type(result))
            name = self.identifier()
            if self.peek().text == "(":
                methods.append(self.method_rest(program, name, result_type, mods, self.annotations.get("Override"),
                                                type_parameters=type_parameters))
                continue
            if type_parameters:
                name.error("method type parameters require a method declaration")
            self.check_annotations("a field")
            if result_type == "void":
                result.error("a field cannot have void type")
            if mods - {"public", "private", "protected", "static", "final"}:
                result.error("invalid field modifier")
            if program.is_interface:
                if mods & {"private", "protected"}:
                    result.error("invalid interface field modifier")
                mods = mods | {"public", "static", "final"}
            while True:
                dtype = self.array_suffix(result_type)
                initializer = self.declarator_initializer(dtype) if self.accept("=") else None
                if program.is_interface and initializer is None:
                    name.error("an interface field requires an initializer")
                field = SourceField(name, dtype, initializer, frozenset(mods), program.name, len(fields))
                fields.append(field)
                if "static" not in mods and initializer is not None:
                    initialization_steps.append(field)
                if not self.accept(","):
                    break
                name = self.identifier()
            self.expect(";")
        program.methods, program.fields, program.constructors = tuple(methods), tuple(fields), tuple(constructors)
        program.instance_initializers, program.initialization_steps = tuple(initializers), tuple(initialization_steps)
        program.static_initializers, program.member_classes = tuple(static_initializers), tuple(members)

    def method_rest(self, program, name, result, mods, override, *, constructor=False, type_parameters=()):
        """Parameters, `throws` and body after a method or constructor name."""
        modifiers = set(mods)
        if program.is_interface:
            if mods - {"public", "abstract", "static", "strictfp", "default"}:
                name.error("private and special interface methods require the next interface domain",
                           code="java.unsupported.special-method-modifiers")
            if len(mods & {"abstract", "static", "default"}) > 1:
                name.error("an interface method is one of abstract, default or static")
            modifiers.add("public")
            if not mods & {"static", "default"}:
                modifiers.add("abstract")
        if "abstract" in modifiers and modifiers & {"private", "static", "final", "native", "synchronized",
                                                    "strictfp"}:
            name.error("invalid abstract method modifiers")
        if "synchronized" in mods or "native" in mods and not self.trusted:
            name.error("synchronized and native methods require monitors or native linkage",
                       code="java.unsupported.special-method-modifiers")
        startup = None
        if (name.text == "main" and {"public", "static"} <= mods and result == "void"
                and self.peek(1).text == "String"):
            # The startup array is not modeled, as in the static domain.
            place = self.position
            self.expect("(")
            startup = self.startup_parameter()
            if startup is None:
                self.position = place
        if startup is None:
            parameters, types, finals, varargs = self.formal_parameters(name, receiver="static" not in mods)
        else:
            self.expect(")")
            parameters, types, finals, varargs = (), (), (), False
        # Generic variable arity is admitted only after its sole method
        # variable and actual array parameter are resolved in bind_method.
        result = self.array_suffix(result)
        throws = []
        if self.accept("throws"):
            throws.append(self.declaration_type(self.take()))
            while self.accept(","):
                throws.append(self.declaration_type(self.take()))
        if modifiers & {"abstract", "native"}:
            if self.peek().text == "{":
                self.peek().error("abstract methods cannot have a body")
            self.expect(";")
            body = None
        else:
            if self.peek().text == ";":
                name.error("missing method body, or declare abstract")
            body = self.block()
        if "abstract" in modifiers and "abstract" not in program.modifiers:
            name.error("a class with an abstract method must be declared abstract")
        if override is not None and "static" in mods:
            override.annotation_error("method does not override or implement a method from a supertype")
        return SourceMethod(name, result, parameters, body, owner=program.name, modifiers=frozenset(modifiers),
                            parameter_types=types, parameter_final=finals, is_constructor=constructor,
                            override=override, throws=tuple(throws), is_varargs=varargs,
                            type_parameters=type_parameters, startup_arguments=startup)

    def formal_parameters(self, token, *, receiver):
        self.expect("(")
        parameters, types, finals, varargs = [], [], [], False
        if self.peek().text != ")":
            while True:
                finals.append(bool(self.accept("final")))
                type_token = self.take()
                dtype = self.array_suffix(self.declaration_type(type_token))
                if dtype == "void":
                    type_token.error("a parameter cannot have void type")
                if self.accept("..."):
                    dtype, varargs = self.array_of(dtype), True
                parameters.append(self.identifier())
                types.append(self.array_suffix(dtype))
                if not self.accept(","):
                    break
                if varargs:
                    self.peek().error("a variable arity parameter must be last")
        self.expect(")")
        if sum(2 if dtype in {"long", "double"} else 1 for dtype in types) + int(receiver) > 255:
            token.error("too many method parameters including receiver")
        return tuple(parameters), tuple(types), tuple(finals), varargs

    def local_declaration(self, type_token, *, is_final, allow_enhanced=False):
        common_type = self.array_suffix(self.declaration_type(type_token))
        if common_type == "void":
            type_token.error("a local variable cannot have void type")
        declarations = []
        while True:
            name = self.identifier()
            dtype = self.array_suffix(common_type)
            if allow_enhanced and not declarations and self.peek().text == ":":
                return Node("enhanced_var", name, dtype, is_final=is_final)
            children = [self.declarator_initializer(dtype)] if self.accept("=") else []
            declarations.append(Node("var", name, dtype, children, is_final=is_final))
            if not self.accept(","):
                break
        return (declarations[0] if len(declarations) == 1 else
                Node("sequence", type_token, "local_declarations", declarations))

    # Statements ----------------------------------------------------------

    def simple(self, allow_declaration=False, *, allow_enhanced=False):
        """A local declaration or a StatementExpression (JLS 14.8)."""
        token = self.peek()
        is_final = bool(self.accept("final"))
        if is_final and self.peek().text == "final":
            self.peek().error("duplicate final local modifier")
        start = self.peek()
        if start.text in {"class", "interface", "enum", "abstract", "static"}:
            start.error("local class declarations require the nested-class source domain",
                        code="java.unsupported.local-types")
        end = self.type_end(0)
        following = self.peek(end) if end > 0 else None
        primitive = start.text in DECLARED and self.peek(1).text != "."
        inferred = start.text == "var" and (is_name(self.peek(1))
                                            or self.peek(1).text == "[" and self.peek(2).text == "]")
        if primitive or inferred or following is not None and is_name(following):
            if not allow_declaration:
                start.error("a local declaration requires a block or for initializer")
            if inferred:
                return self.inferred_local(is_final=is_final, allow_enhanced=allow_enhanced)
            return self.local_declaration(self.take(), is_final=is_final, allow_enhanced=allow_enhanced)
        if is_final:
            start.error("expected a local variable type after final")
        expression = self.expression()
        if expression.kind not in {"call", "method_call", "super_call", "mutation", "class_new"}:
            expression.token.error("only assignment, increment or method invocation is an expression statement")
        return Node("expression", token, children=[expression])

    # Expressions ---------------------------------------------------------

    def try_statement(self):
        """JLS 14.20, the ordinary single-class catch domain (no finally/resources)."""
        token = self.expect("try")
        if self.peek().text == "(":
            token.error("try-with-resources requires shared exception unwinding of close and suppression",
                        code="java.unsupported.runtime-statements")
        body = self.block()
        catches = []
        while self.accept("catch"):
            self.expect("(")
            final = bool(self.accept("final"))
            dtype = self.declaration_type(self.take())
            if self.peek().text == "|":
                self.peek().error("multi-catch requires checked-exception flow and union parameter types",
                                  code="java.unsupported.runtime-statements")
            name = self.identifier()
            self.expect(")")
            parameter = Node("catch_parameter", name, dtype, is_final=final)
            catches.append(Node("catch", name, children=[parameter, self.block()]))
        if self.peek().text == "finally":
            token.error("try statements require shared exception unwinding of finally on every exit",
                        code="java.unsupported.runtime-statements")
        if not catches:
            token.error("try requires a catch or finally clause")
        return Node("try", token, children=[body, *catches])

    def statement(self, in_block=False):
        token = self.peek()
        if token.text == "try":
            return self.try_statement()
        if token.text != "assert":
            return super().statement(in_block)
        self.take()
        condition = self.expression()
        detail = [self.expression()] if self.accept(":") else []
        self.expect(";")
        # JLS 14.10: a failure throws an AssertionError made from the detail.
        error = NamedType(tuple(replace(token, text=name) for name in ("java", "lang", "AssertionError")))
        failure = Node("throw", token, children=[Node("class_new", token, error, detail)])
        return Node("assert", token, children=[condition, failure])

    def array_initializer(self, dtype):
        token = self.expect("{")
        values = []
        while self.peek().text != "}":
            values.append(self.declarator_initializer(dtype.component))
            if not self.accept(","):
                break
        self.expect("}")
        return Node("array_initializer", token, dtype, values)

    def declarator_initializer(self, dtype, *, field=False):
        if self.peek().text == "{":
            if not isinstance(dtype, (ArrayType, ObjectArrayType)):
                self.peek().error("an array initializer requires an array type")
            return self.array_initializer(dtype)
        return self.expression()

    def instance_test(self, operator, operand):
        """JLS 15.20.2: `instanceof Type` or `instanceof [final] Type name`."""
        final = self.peek().text == "final"
        if final:
            self.take()
        node = Node("instanceof", operator, self.array_suffix(self.declaration_type(self.take())), [operand])
        if is_name(self.peek()):
            node.pattern = Node("pattern", self.take(), is_final=final)
        elif self.peek().text == "(":
            self.peek().error("record patterns require the record domain", code="java.unsupported.object-expressions")
        elif final:
            self.peek().error("a type pattern requires a variable name")
        return node

    def expression(self, minimum=0, *, statement_target=False):
        if self.lambda_start():
            return self.lambda_expression()
        node = self.unary()
        while True:
            operator = self.peek()
            if operator.text == "instanceof" and max(minimum, 1) <= 7:
                self.take()
                node = self.instance_test(operator, node)
                continue
            if PRECEDENCE.get(operator.text, 0) < max(minimum, 1):
                break
            self.take()
            node = Node("binary", operator, operator.text, [node, self.expression(PRECEDENCE[operator.text] + 1)])
        if minimum <= 1 and self.peek().text == "?":
            operator = self.take()
            yes = self.expression()
            self.expect(":")
            node = Node("conditional", operator, children=[node, yes, self.expression(1)])
        if minimum == 0 and self.peek().text in ASSIGNMENTS:
            operator = self.take()
            node = Node("mutation", operator, operator.text, [node, self.expression()])
        return node

    def unary(self):
        token = self.peek()
        if token.text in ("++", "--"):
            self.take()
            return Node("mutation", token, token.text, [self.unary()])
        if token.text in ("+", "-", "~", "!"):
            self.take()
            return Node("unary", token, token.text, [self.unary()])
        if token.text == "(":
            self.take()
            if self.peek().text in DECLARED and self.peek(1).text == ")":
                dtype = self.take().text
                self.expect(")")
                return Node("cast", token, dtype, [self.unary()])
            if self.reference_cast_start():
                dtype = self.array_suffix(self.declaration_type(self.take()))
                self.expect(")")
                operand = self.lambda_expression() if self.lambda_start() else self.unary()
                return Node("cast", token, dtype, [operand])
            self.position -= 1
        node = self.postfix(self.primary())
        while self.peek().text in {"++", "--"}:
            operator = self.take()
            node = Node("mutation", operator, "post" + operator.text, [node])
        return node

    def primary(self):
        token = self.take()
        text = token.text
        if text == "(":
            node = Node("group", token, children=[self.expression()])
            self.expect(")")
            return node
        if text == "this":
            return Node("this", token)
        if text == "super":
            self.expect(".")
            if self.peek().text == "<":
                self.peek().error("explicit type arguments on super calls require generic virtual invocation",
                                  code="java.unsupported.generic-declarations")
            member = self.identifier()
            if self.accept("("):
                return Node("super_call", member, member.text, [Node("this", token), *self.arguments()])
            return Node("super_field", member, member.text, [Node("this", token)])
        if text == "null":
            return Node("null", token)
        if text == "new":
            return self.creation(token)
        if text in ("true", "false"):
            return Node("bool", token, text == "true")
        if text.startswith("'"):
            return Node("char", token, text)
        if text.startswith('"'):
            return Node("string", token, token.string_units)
        if FLOAT_LITERAL.fullmatch(text):
            return Node("floating", token, text)
        if text[0:1].isdigit():
            return Node("integer", token, text)
        if is_name(token):
            parts = [text]
            while self.peek().text == "." and is_name(self.peek(1)):
                self.take()
                parts.append(self.identifier().text)
            if self.accept("("):
                if parts == ["yield"]:
                    token.error("unqualified method invocation cannot use yield; qualify the method name")
                return Node("call", token, ".".join(parts), self.arguments())
            return Node("name", token, ".".join(parts))
        if text == "switch":
            token.error("switch expressions require value-producing control flow",
                        code="java.unsupported.switch-expressions")
        if text in {"try", "synchronized"}:
            token.error(text + " statements require shared exception unwinding or monitors",
                        code="java.unsupported.runtime-statements")
        if text == "assert":
            token.error("assert is a statement, not an expression")
        if text in DECLARED | {"void"}:
            token.error("class literals and array method references require java.lang.Class",
                        code="java.unsupported.object-expressions")
        token.error("expected a Java expression, got " + repr(text))

    def creation(self, token):
        """JLS 15.9 class instance creation or 15.10 array creation."""
        type_token = self.take()
        if type_token.text in DECLARED:
            dtype = type_token.text
        else:
            if not is_name(type_token):
                type_token.error("expected a class or array type after new")
            names = [type_token]
            while self.accept("."):
                names.append(self.identifier())
            arguments, diamond = (), False
            if self.peek().text == "<" and self.peek(1).text == ">":
                self.take()
                self.take()
                diamond = True
            elif self.peek().text == "<":
                arguments = self.type_arguments()
                if any(isinstance(argument, Wildcard) for argument in arguments):
                    type_token.error("a class instance creation cannot use wildcard type arguments")
            dtype = NamedType(tuple(names), arguments, diamond)
        if self.peek().text == "[":
            return self.array_creation(token, dtype)
        if isinstance(dtype, str):
            self.expect("[")
        self.expect("(")
        node = Node("class_new", token, dtype, self.arguments())
        if self.peek().text == "{":
            self.peek().error("anonymous class creation requires the nested-class source domain",
                              code="java.unsupported.member-types")
        return node

    def array_creation(self, token, dtype):
        dimensions, rank = [], 0
        while self.peek().text == "[":
            if self.peek(1).text == "]":
                self.take()
                self.take()
                rank += 1
                continue
            if rank > len(dimensions):
                if dimensions:
                    break  # `new int[2][][0]` is not a dimension expression.
                self.peek(1).error("an array dimension must precede the empty brackets")
            self.take()
            dimensions.append(self.expression())
            self.expect("]")
            rank += 1
        for _ in range(rank):
            dtype = self.array_of(dtype)
        if self.peek().text == "{":
            if dimensions:
                self.peek().error("an array creation with a dimension cannot also have an initializer")
            return self.array_initializer(dtype)
        if not dimensions:
            self.peek().error("array dimension missing")
        return Node("array_new", token, dtype, dimensions)

    def postfix(self, node):
        while True:
            token = self.peek()
            if token.text == "[":
                if node.kind in {"array_new"}:
                    token.error("an array creation cannot be indexed without parentheses")
                self.take()
                if self.peek().text == "]":
                    self.peek().error("array types are not expressions; class literals require java.lang.Class",
                                      code="java.unsupported.object-expressions")
                index = self.expression()
                self.expect("]")
                node = Node("array_access", token, children=[node, index])
            elif token.text == ".":
                self.take()
                if self.peek().text == "<":
                    start = self.peek()
                    if node.kind != "name":
                        start.error("explicit method type arguments on an expression receiver require generic virtual invocation",
                                    code="java.unsupported.generic-declarations")
                    types = self.type_arguments()
                    if any(isinstance(dtype, Wildcard) for dtype in types):
                        start.error("explicit method type arguments cannot be wildcards")
                    member = self.identifier()
                    self.expect("(")
                    node = Node("call", node.token, node.value + "." + member.text, self.arguments(),
                                explicit_type_arguments=types)
                    continue
                if self.peek().text in {"class", "new", "this", "super"}:
                    self.peek().error("class literals and inner creation require their own source domains",
                                      code="java.unsupported.object-expressions")
                member = self.identifier()
                if self.accept("("):
                    node = Node("method_call", member, member.text, [node, *self.arguments()])
                else:
                    node = Node("field_access", member, member.text, [node])
            elif token.text == ":" and self.peek(1).text == ":":
                token.error("method references require functional-interface typing",
                            code="java.unsupported.object-expressions")
            else:
                return node
