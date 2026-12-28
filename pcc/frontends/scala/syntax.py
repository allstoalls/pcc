"""Scala 2.13 templates and expressions, retaining Scala declaration distinctions."""
from dataclasses import dataclass

from pcc.frontends.java.source_syntax import Node, Token
from pcc.frontends.java.source_types import NamedType
from .lexer import ScalaError, fail, tokenize


@dataclass(frozen=True)
class Parameter:
    token: Token
    dtype: NamedType
    accessor: bool = False
    override: Token | None = None


@dataclass(frozen=True)
class Method:
    token: Token
    parameters: tuple[Parameter, ...]
    has_parentheses: bool
    result: NamedType
    body: Node | None
    modifiers: dict[str, Token]


@dataclass(frozen=True)
class Value:
    token: Token
    dtype: NamedType | None
    initializer: Node
    modifiers: dict[str, Token]


@dataclass(frozen=True)
class Template:
    kind: str
    token: Token
    package: str
    imports: tuple
    modifiers: dict[str, Token]
    parameters: tuple[Parameter, ...]
    parents: tuple[NamedType, ...]
    methods: tuple[Method, ...]
    values: tuple[Value, ...]
    visibility: str | None
    super_arguments: tuple[Node, ...] | None

    @property
    def name(self):
        return (self.package + "." if self.package else "") + self.token.text


_RESERVED = frozenset((
    "abstract case catch class def do else extends false final finally for forSome if implicit import "
    "lazy match new null object override package private protected return sealed super this throw trait "
    "try true type val var while with yield _"
).split())
# Scala 2.13 SLS 6.12.3 uses the first character, including for shifts.
_OPERATORS = frozenset("+ - * / % < > <= >= == != && || & | ^ << >> >>>".split())
_PRECEDENCE = {"|": 1, "^": 2, "&": 3, "=": 4, "!": 4, "<": 5, ">": 5, "+": 6, "-": 6,
               "*": 7, "/": 7, "%": 7}


class Parser:
    def __init__(self, source, filename):
        self.tokens = tokenize(source, filename)
        self.index = 0

    def peek(self):
        return self.tokens[self.index]

    def take(self):
        token = self.peek()
        if token.text == "<eof>":
            fail(token, "unexpected end of Scala source")
        self.index += 1
        return token

    def accept(self, text):
        if self.peek().text == text:
            return self.take()
        return None

    def expect(self, text):
        token = self.accept(text)
        if token is None:
            fail(self.peek(), f"expected {text!r}, found {self.peek().text!r}")
        return token

    def identifier(self):
        token = self.take()
        if token.text in _RESERVED or not (token.text[0].isalpha() or token.text[0] in "_$"):
            fail(token, "expected identifier, found " + repr(token.text))
        return token

    def path(self):
        parts = [self.identifier()]
        while self.accept("."):
            if self.peek().text in {"_", "{"}:
                fail(self.peek(), "wildcard or selective import", "import-selector")
            parts.append(self.identifier())
        return tuple(parts)

    def separator(self):
        if self.accept(";"):
            while self.accept(";"):
                pass
        elif self.peek().text not in {"}", "<eof>"} and self.peek().line == self.tokens[self.index - 1].line:
            fail(self.peek(), "expected a newline or ';' before " + repr(self.peek().text))

    def dtype(self):
        names = self.path()
        arguments = []
        if self.accept("["):
            arguments.append(self.dtype())
            while self.accept(","):
                arguments.append(self.dtype())
            self.expect("]")
        return NamedType(names, tuple(arguments))

    def parameters(self, constructor=False):
        parameters = []
        self.expect("(")
        if self.accept(")"):
            return ()
        while True:
            override = self.accept("override") if constructor else None
            accessor = bool(self.accept("val")) if constructor else False
            if override and not accessor:
                fail(override, "override requires a val parameter")
            name = self.identifier()
            self.expect(":")
            parameters.append(Parameter(name, self.dtype(), accessor, override))
            if not self.accept(","):
                break
        self.expect(")")
        return tuple(parameters)

    def modifiers(self, allowed):
        modifiers = {}
        while self.peek().text in allowed:
            token = self.take()
            if token.text in modifiers:
                fail(token, "duplicate modifier " + token.text)
            modifiers[token.text] = token
        return modifiers

    def member(self):
        modifiers = self.modifiers({"private", "protected", "final", "override"})
        if self.accept("val"):
            name = self.identifier()
            dtype = self.dtype() if self.accept(":") else None
            self.expect("=")
            initializer = self.expression()
            self.separator()
            return Value(name, dtype, initializer, modifiers)
        if self.peek().text != "def":
            fail(self.peek(), "expected a def or val member, found " + repr(self.peek().text), "member")
        self.take()
        name = self.identifier()
        parentheses = self.peek().text == "("
        parameters = self.parameters() if parentheses else ()
        if not self.accept(":"):
            fail(self.peek(), "method requires an explicit result type", "result-inference")
        result = self.dtype()
        body = self.expression() if self.accept("=") else None
        self.separator()
        return Method(name, parameters, parentheses, result, body, modifiers)

    def template_modifiers(self, package):
        modifiers = {}
        visibility = None
        while self.peek().text in {"private", "final", "abstract"}:
            token = self.take()
            if token.text in modifiers:
                fail(token, "duplicate modifier " + token.text)
            modifiers[token.text] = token
            if token.text == "private":
                visibility = package
                if self.accept("["):
                    qualifier = self.identifier()
                    parts = package.split(".")
                    if qualifier.text not in parts:
                        fail(qualifier, "private qualifier must name an enclosing package")
                    position = len(parts) - parts[::-1].index(qualifier.text)
                    visibility = ".".join(parts[:position])
                    self.expect("]")
        return modifiers, visibility

    def unit(self):
        package = ""
        imports, templates = [], []
        while self.accept("package"):
            part = ".".join(token.text for token in self.path())
            package = package + "." + part if package else part
            self.separator()
        while self.accept("import"):
            imports.append(self.path())
            self.separator()
        while self.peek().text != "<eof>":
            modifiers, visibility = self.template_modifiers(package)
            kind = self.take()
            if kind.text not in {"object", "class", "trait"}:
                fail(kind, "expected an object, class or trait, found " + repr(kind.text), "template")
            name = self.identifier()
            parameters = self.parameters(True) if kind.text == "class" and self.peek().text == "(" else ()
            parents, super_arguments = [], None
            if self.accept("extends"):
                parents.append(self.dtype())
                if self.peek().text == "(":
                    if kind.text != "class":
                        fail(self.peek(), "superclass arguments require a primary class constructor",
                             "super-constructor")
                    super_arguments = tuple(self.arguments())
                while self.accept("with"):
                    parents.append(self.dtype())
            methods, values = [], []
            if self.accept("{"):
                while not self.accept("}"):
                    member = self.member()
                    if isinstance(member, Value):
                        values.append(member)
                    else:
                        methods.append(member)
            templates.append(Template(kind.text, name, package, tuple(imports), modifiers,
                                      parameters, tuple(parents), tuple(methods), tuple(values),
                                      visibility, super_arguments))
            self.separator()
        return tuple(templates)

    def arguments(self):
        self.expect("(")
        if self.accept(")"):
            return []
        arguments = [self.expression()]
        while self.accept(","):
            arguments.append(self.expression())
        self.expect(")")
        return arguments

    def block(self, token):
        items = []
        while not self.accept("}"):
            start = self.peek()
            if start.text in {"val", "var"}:
                self.take()
                name = self.identifier()
                dtype = self.dtype() if self.accept(":") else None
                self.expect("=")
                item = Node("var", name, dtype, [self.expression()], is_final=start.text == "val",
                            inference_token=start if dtype is None else None)
            elif self.accept("return"):
                item = Node("return", start, children=[self.expression()])
            else:
                item = self.expression()
                if item.kind in {"name", "call"} and self.peek().text in {"=", "+=", "-=", "*=", "/=", "%="}:
                    operation = self.take()
                    if item.kind == "name":
                        item = Node("assign", item.token, operation.text, [self.expression()])
                    else:
                        item = Node("update", operation, operation.text, [item, self.expression()])
            items.append(item)
            self.separator()
        return Node("block", token, children=items)

    def expression(self, minimum=0):
        token = self.peek()
        if self.accept("{"):
            left = self.block(token)
        elif self.accept("("):
            if self.accept(")"):
                left = Node("unit", token)
            else:
                left = Node("group", token, children=[self.expression()])
                self.expect(")")
        elif self.accept("if") or self.accept("while"):
            self.expect("(")
            condition = self.expression()
            self.expect(")")
            body = self.expression()
            if token.text == "while":
                return Node("while", token, children=[condition, body])
            otherwise = self.expression() if self.accept("else") else Node("unit", token)
            return Node("if", token, children=[condition, body, otherwise])
        elif token.text in {"+", "-", "~", "!"}:
            self.take()
            left = Node("unary", token, token.text, [self.expression(8)])
        elif self.accept("new"):
            dtype = self.dtype()
            left = Node("class_new", token, dtype, self.arguments() if self.peek().text == "(" else [])
        elif token.text[0].isdigit():
            left = Node("integer", self.take(), token.text)
        elif token.string_units is not None:
            left = Node("string", self.take(), token.string_units)
        elif token.text in {"false", "true"}:
            left = Node("bool", self.take(), token.text == "true")
        elif token.text in {"this", "super", "null"}:
            left = Node(token.text, self.take())
        else:
            name = self.identifier()
            if self.peek().text == "(" and self.peek().line == name.line:
                left = Node("call", name, name.text, self.arguments())
            else:
                left = Node("name", name, name.text)
        while self.accept("."):
            name = self.identifier()
            if self.peek().text == "(" and self.peek().line == name.line:
                left = Node("invoke", name, name.text, [left, *self.arguments()])
            else:
                left = Node("select", name, name.text, [left])
        while self.peek().text in _OPERATORS:
            operator = self.peek()
            precedence = _PRECEDENCE[operator.text[0]]
            if precedence < minimum or operator.line > self.tokens[self.index - 1].line:
                break
            self.take()
            left = Node("binary", operator, operator.text, [left, self.expression(precedence + 1)])
        return left


def parse_source(source, *, filename="<scala>"):
    """Read complete Scala units. Preserve parameterless methods and ordered parents."""
    try:
        return Parser(source, filename).unit()
    except RecursionError as error:
        raise ScalaError(f"{filename}: Scala syntax nesting limit exceeded",
                         code="scala.unsupported.nesting-limit") from error
