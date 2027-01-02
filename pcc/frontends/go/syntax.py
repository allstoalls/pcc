"""Owned Go scanner, source AST and recursive-descent parser.

The scanner implements Go's newline/EOF semicolon insertion, including block
comments containing newlines. No source rewriting or other-language parser is
used. Unsupported grammar fails with a source location, never discarded tokens.
"""

from dataclasses import dataclass, field
import unicodedata

from pcc.frontends.go.types import Results, TYPE_NAMES
from pcc.frontends.go.diagnostics import GoDiagnostic, UnsupportedGo
from pcc.frontends.go.strings import literal_bytes


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    filename: str
    line: int
    column: int


KEYWORDS = frozenset(
    "break default func interface select case defer go map struct chan else "
    "goto package switch const fallthrough if range type continue for import "
    "return var".split()
)
OPERATORS = tuple(sorted(
    "<<= >>= &^= ... == != <= >= := ++ -- && || << >> &^ += -= *= /= %= "
    "&= |= ^= <- + - * / % & | ^ ! < > = ( ) [ ] { } , ; : . ~".split(),
    key=len, reverse=True,
))
# The tokens that start a Type (https://go.dev/ref/spec#Types) and nothing else
# where a declaration's or a result's optional type may stand. A parenthesized
# type is left to the caller: "(" also opens a result list.
TYPE_STARTS = frozenset(("name", "[", "struct", "*", "interface", "func", "map", "chan", "<-"))


def _letter(char):
    return char == "_" or unicodedata.category(char).startswith("L")


def _digit(char):
    return unicodedata.category(char) == "Nd"


def _number(source, pos):
    """One numeric literal's extent and kind (https://go.dev/ref/spec#Floating-point_literals).

    The token runs as Go's scanner reads it: a hexadecimal mantissa takes a
    `p` exponent, a decimal one an `e` exponent, and a trailing `i` makes it
    imaginary. Following letters and digits stay in the token, so a
    malformed literal is diagnosed as one literal, not split.
    """
    end, hexadecimal = pos, source.startswith(("0x", "0X"), pos)
    digits = "0123456789abcdefABCDEF_" if hexadecimal else "0123456789_"
    if hexadecimal or source.startswith(("0b", "0B", "0o", "0O"), pos):
        end += 2
    floating = False
    while end < len(source) and source[end] in digits:
        end += 1
    if end < len(source) and source[end] == ".":
        floating, end = True, end + 1
        while end < len(source) and source[end] in digits:
            end += 1
    exponent = "pP" if hexadecimal else "eE"
    if end < len(source) and source[end] in exponent:
        floating, end = True, end + 1
        if end < len(source) and source[end] in "+-":
            end += 1
        while end < len(source) and source[end] in "0123456789_":
            end += 1
    kind = "float" if floating else "integer"
    if end < len(source) and source[end] == "i":
        kind, end = "imaginary", end + 1
    while end < len(source) and (source[end].isalnum() or source[end] == "_"):
        end += 1
    return source[pos:end], kind


def scan(source, filename="<go>", directives=None):
    """Tokenize one file; recognized //go:linkname directives go to directives."""
    tokens = []
    pos, line, column = 0, 1, 1
    pending = False

    def emit(kind, text, at_line, at_column):
        nonlocal pending
        tokens.append(Token(kind, text, filename, at_line, at_column))
        pending = kind in ("name", "integer", "float", "imaginary", "string", "rune") or text in (
            "break", "continue", "fallthrough", "return", "++", "--", ")", "]", "}"
        )

    def advance(text):
        nonlocal pos, line, column
        pos += len(text)
        count = text.count("\n")
        if count:
            line += count
            column = len(text.rsplit("\n", 1)[1]) + 1
        else:
            column += len(text)

    if source.startswith("\ufeff"):
        advance(source[0])
    while pos < len(source):
        char = source[pos]
        if char in " \t\r":
            advance(char)
            continue
        if char == "\n":
            if pending:
                emit(";", ";", line, column)
            advance(char)
            continue
        if source.startswith("//", pos):
            end = source.find("\n", pos)
            comment = source[pos:len(source) if end < 0 else end]
            # The Go compiler checks directive placement before interpreting
            # its keyword or arguments. Only source whitespace can precede a
            # //go: directive on this line; a preceding block comment is not
            # whitespace for this check, even if it began on an earlier line.
            if comment.startswith("//go:"):
                line_start = source.rfind("\n", 0, pos) + 1
                prefix = source[line_start:pos]
                if line_start == 0 and prefix.startswith("\ufeff"):
                    # scan() already consumed the sole permitted initial BOM.
                    # It is an encoding marker, not a preceding source token.
                    prefix = prefix[1:]
                if prefix.strip(" \t\r"):
                    raise GoDiagnostic(Token("comment", comment, filename, line, column),
                                       "misplaced compiler directive")
            # These are object-symbol ownership directives, not inert text.
            # Follow the official compiler's exact keyword-plus-space form;
            # block comments, literals and similarly spelled comments are
            # unaffected. Do not emit an ordinary global for a linker alias.
            if comment.startswith(("//go:linkname ", "//go:linknamestd ")):
                # Go strings.Fields uses Unicode White_Space; Python's
                # str.split additionally treats U+001C..U+001F as whitespace.
                whitespace = (" \t\n\v\f\r\u0085\u00a0\u1680\u2000\u2001\u2002\u2003"
                              "\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000")
                normalized = "".join(" " if char in whitespace else char for char in comment[2:])
                fields = [word for word in normalized.split(" ") if word]
                token = Token("comment", comment, filename, line, column)
                if len(fields) not in (2, 3):
                    raise GoDiagnostic(token, "usage: //" + fields[0] + " localname [linkname]")
                if fields[0] != "go:linkname" or directives is None:
                    # linknamestd is the standard library's own variant.
                    raise UnsupportedGo(token, 'go.unsupported.linkname-directives',
                                        "linkname directives require owned object-symbol binding and runtime ownership")
                directives.append(Linkname(token, fields[1], fields[2] if len(fields) == 3 else None))
            advance(comment)
            continue
        if source.startswith("/*", pos):
            end = source.find("*/", pos + 2)
            if end < 0:
                raise GoDiagnostic(Token("", "", filename, line, column), "unterminated comment")
            comment = source[pos:end + 2]
            if "\n" in comment and pending:
                emit(";", ";", line, column)
            advance(comment)
            continue
        at_line, at_column, start = line, column, pos
        if _letter(char):
            end = pos + 1
            while end < len(source) and (_letter(source[end]) or _digit(source[end])):
                end += 1
            text = source[pos:end]
            emit(text if text in KEYWORDS else "name", text, at_line, at_column)
            advance(text)
            continue
        if "0" <= char <= "9" or char == "." and "0" <= source[pos + 1:pos + 2] <= "9":
            text, kind = _number(source, pos)
            emit(kind, text, at_line, at_column)
            advance(text)
            continue
        if char in "\"'`":
            end = pos + 1
            while end < len(source):
                if source[end] == char:
                    end += 1
                    break
                if source[end] == "\\" and char != "`":
                    end += 2
                else:
                    end += 1
            else:
                raise GoDiagnostic(Token("", "", filename, line, column), "unterminated literal")
            text = source[start:end]
            emit("rune" if char == "'" else "string", text, at_line, at_column)
            advance(text)
            continue
        for op in OPERATORS:
            if source.startswith(op, pos):
                emit(op, op, at_line, at_column)
                advance(op)
                break
        else:
            raise GoDiagnostic(Token("", char, filename, line, column), f"unsupported character {char!r}")
    if pending:
        emit(";", ";", line, column)
    tokens.append(Token("eof", "", filename, line, column))
    return tokens


@dataclass
class PointerSyntax:
    token: Token
    element: object


@dataclass
class ArraySyntax:
    token: Token
    length: object
    element: object


@dataclass
class SliceSyntax:
    token: Token
    element: object


@dataclass
class FunctionTypeSyntax:
    """`func(params) results`, retained as written (https://go.dev/ref/spec#Function_types)."""
    token: Token
    parameters: list
    names: list
    result: object
    result_names: list
    variadic: bool = False


@dataclass
class FunctionLiteral:
    """`func(params) results { body }` (https://go.dev/ref/spec#Function_literals)."""
    signature: FunctionTypeSyntax
    body: list


@dataclass
class InterfaceMethodSyntax:
    token: Token
    parameters: tuple
    result: object
    variadic: bool = False


@dataclass
class InterfaceElementSyntax:
    token: Token
    terms: tuple


@dataclass
class InterfaceSyntax:
    token: Token
    elements: tuple


@dataclass
class TypeName:
    token: Token
    qualifier: str | None = None


@dataclass
class TypeInstantiationSyntax:
    base: TypeName
    arguments: tuple


@dataclass(frozen=True)
class TypeSetSyntax:
    token: Token
    tokens: tuple[Token, ...]


@dataclass
class MapSyntax:
    token: Token
    key: object
    element: object


@dataclass
class ChannelSyntax:
    token: Token
    direction: str
    element: object
    arrow: Token | None = None


@dataclass
class StructSyntax:
    token: Token
    fields: list
    tags: list = field(default_factory=list)
    embedded: list = field(default_factory=list)


@dataclass
class TypeDeclaration:
    token: Token
    type: object
    alias: bool = False
    resolved: object = None
    resolving: bool = False
    pointer_depth: int = 0
    identity: object = None
    signature_depth: int = 0
    type_parameters: list = field(default_factory=list)
    template: object = None


@dataclass
class Expr:
    kind: str
    token: Token
    value: object = None
    args: list = field(default_factory=list)
    type: str | None = None
    constant: object = None
    symbol: object = None
    qualifier: str | None = None
    callee: object = None
    receiver: object = None
    parenthesized: bool = False
    keys: list = field(default_factory=list)
    indices: list = field(default_factory=list)
    addressable: bool = False
    # Lexical region bounds, not alias identities or extended stack lifetimes.
    storage_depth: int = 0
    pointer_depth: int = 0
    pointer_nonnull: bool = False
    iteration_binding: bool = False
    indirect_receiver: bool = False
    # Set by the checker for an element literal whose type was elided.
    elided_type: object = None
    # Bound roles are kept separate from args so generic expression walks
    # see actual operands in source order, never placeholder expressions.
    slice_bounds: tuple = ()
    spread: object = None
    # A slice value over storage another owner keeps live (unsafe.Slice).
    borrowed_slice: bool = False
    # The pointer p of unsafe.Pointer(uintptr(p) + offset).
    unsafe_base: object = None
    variadic_use: bool = False
    variadic_mode: str | None = None
    pack_count: int = 0
    catalog_pointees: tuple = ()
    bounded_string_result: object = None


@dataclass
class Stmt:
    kind: str
    token: Token
    exprs: list = field(default_factory=list)
    body: list = field(default_factory=list)
    otherwise: list | None = None
    names: list = field(default_factory=list)
    type: str | None = None
    init: object = None
    post: object = None
    symbols: list = field(default_factory=list)
    terminates: bool = False
    targets: list = field(default_factory=list)
    iota: int | None = None
    cases: list = field(default_factory=list)
    range_declaration: bool = False
    range_index: object = None
    evaluate_range: bool = True
    label: Token | None = None
    control_target: object = None
    type_declarations: list = field(default_factory=list)
    catalog_symbol: object = None


@dataclass
class Function:
    token: Token
    params: list
    result: str
    body: list
    locals: list = field(default_factory=list)
    parameters: list = field(default_factory=list)
    abi_symbol: str = ""
    temporaries: list = field(default_factory=list)
    result_names: list = field(default_factory=list)
    result_symbols: list = field(default_factory=list)
    receiver: object = None
    type_parameters: list = field(default_factory=list)
    type_bindings: dict = field(default_factory=dict)
    variadic: bool = False
    pack_sites: list = field(default_factory=list)
    variadic_alloc_sites: int = 0
    variadic_frame_bytes: int = 0
    declaration_only: bool = False
    # Only the compiler's standard package declarations have this adapter.
    library_binding: object = None
    # cmd/compile object symbol ("importpath.name") and its //go:linkname.
    object_name: str = ""
    link_directive: object = None
    # A bodyless declaration resolved by the package graph link.
    link_pending: bool = False
    # Expressions naming this function; the link rebinds them.
    references: list = field(default_factory=list)
    byte_append_summary: object = None
    scalar_slice_owner_proof: object = None
    scalar_slice_consumer_proof: object = None
    native_byte_compare_binding: object = None
    native_cmpstring_binding: object = None
    native_count_binding: object = None
    managed_count_fallback: object = None
    managed_byte_equal: object = None
    bounded_byte_proof: object = None


@dataclass
class Import:
    token: Token
    alias: str | None
    path: str


@dataclass
class Linkname:
    """One //go:linkname localname [importpath.name] directive of a file."""
    token: Token
    local: str
    target: str | None


@dataclass
class Program:
    token: Token
    functions: list
    constants: list
    imports: list = field(default_factory=list)
    variables: list = field(default_factory=list)
    types: list = field(default_factory=list)
    linknames: list = field(default_factory=list)


BINARY_PRECEDENCE = {
    "||": 1, "&&": 2,
    "==": 3, "!=": 3, "<": 3, "<=": 3, ">": 3, ">=": 3,
    "+": 4, "-": 4, "|": 4, "^": 4,
    "*": 5, "/": 5, "%": 5, "<<": 5, ">>": 5, "&": 5, "&^": 5,
}


class GoParser:
    def parse(self, source, filename="<go>", *, require_main=True):
        linknames = []
        self.tokens = scan(source, filename, linknames)
        self.index = 0
        self.application_depth = 0
        self.named_literals = True
        self.type_switch_guards = None
        self.take("package")
        package = self.take("name")
        if require_main and package.text != "main":
            self.fail(package, "unsupported package: initial frontend requires package main")
        self.take(";")
        if package.text == "_":
            self.fail(package, "package name cannot be blank")
        functions, constants, imports, variables, types = [], [], [], [], []
        declarations_seen = False
        while not self.at("eof"):
            if self.at(";"):
                self.fail(self.current, "empty package declarations are not permitted")
            if not self.at("import"):
                declarations_seen = True
            if self.at("import"):
                if declarations_seen:
                    self.fail(self.current, "imports must precede package declarations")
                imports.extend(self.import_declaration())
            elif self.at("func"):
                functions.append(self.function())
            elif self.at("const"):
                constants.extend(self.declarations())
            elif self.at("var"):
                variables.extend(self.declarations())
            elif self.at("type"):
                types.extend(self.type_declarations())
            else:
                self.fail(self.current, "unsupported package declaration; expected func, const or var")
            self.end_statement()
        if linknames and not any(imported.path == "unsafe" for imported in imports):
            # cmd/compile: the directive subverts the type system, so a file
            # must import unsafe to use it.
            self.fail(linknames[0].token, '//go:linkname only allowed in Go files that import "unsafe"')
        return Program(package, functions, constants, imports, variables, types, linknames)

    @property
    def current(self):
        return self.tokens[self.index]

    def at(self, kind):
        return self.current.kind == kind

    def accept(self, kind):
        if self.at(kind):
            token = self.current
            self.index += 1
            return token
        return None

    def take(self, kind):
        token = self.accept(kind)
        if token is None:
            self.fail(self.current, f"expected {kind!r}, got {self.current.text!r}")
        return token

    def fail(self, token, message):
        raise GoDiagnostic(token, message)

    def unsupported(self, token, code, message):
        raise UnsupportedGo(token, code, message)

    def end_statement(self):
        if not self.accept(";") and not self.at("}") and not self.at("eof"):
            self.fail(self.current, "expected semicolon or newline")

    def import_declaration(self):
        self.take("import")
        grouped = bool(self.accept("("))
        imports = []
        while True:
            if grouped and self.accept(")"):
                break
            if grouped and self.at(";"):
                self.fail(self.current, "empty import specifications are not permitted")
            if self.at("name"):
                alias = self.take("name").text
            else:
                alias = "." if self.accept(".") else None
            token = self.take("string")
            # ImportPath is a Go string literal, not its quoted source spelling.
            # Decode once before validation and dependency identity/lookup.
            try:
                path = literal_bytes(token).decode("utf-8")
            except UnicodeDecodeError:
                self.fail(token, "invalid UTF-8 in import path")
            # Go permits graphic Unicode categories, excluding all spaces.
            # L/M/N/P/S remain after excluding the graphic Zs category.
            if (not path or any(unicodedata.category(char)[0] not in "LMNPS" for char in path) or
                    any(char in '!"#$%&\'()*,:;<=>?[\\]^`{|}\ufffd' for char in path)):
                self.fail(token, "unsupported or invalid import path")
            imports.append(Import(token, alias, path))
            if not grouped:
                break
            if not self.accept(";") and not self.at(")"):
                self.fail(self.current, "expected import separator")
        return imports

    def datatype(self, *, literal=False, signature=False, constraint=False):
        if self.accept("("):
            dtype = self.datatype(signature=signature, constraint=constraint)
            self.take(")")
            return dtype
        if self.at("interface"):
            return self.interface_type()
        if self.at("func"):
            return self.function_type()
        if self.at("map") and not signature:
            token = self.take("map")
            self.take("[")
            key = self.datatype()
            self.take("]")
            return MapSyntax(token, key, self.datatype())
        if self.current.kind in ("chan", "<-"):
            token = self.current
            if self.accept("<-"):
                self.take("chan")
                return ChannelSyntax(token, "receive", self.datatype(signature=signature), token)
            self.take("chan")
            arrow = self.take("<-") if self.at("<-") else None
            return ChannelSyntax(token, "send" if arrow else "both", self.datatype(signature=signature), arrow)
        if signature and self.at("map"):
            token = self.current
            self.constraint_type()
            self.unsupported(token, 'go.unsupported.interface-types',
                             "this interface signature type constructor needs semantic metadata support")
        if self.at("*"):
            token = self.take("*")
            return PointerSyntax(token, self.datatype(signature=signature))
        if self.at("["):
            token = self.take("[")
            if self.at("]"):
                # A slice type is ordinary syntax; outside signatures the
                # checker reports the missing backing storage at its use.
                self.take("]")
                return SliceSyntax(token, self.datatype(signature=signature))
            if self.accept("..."):
                if not literal:
                    self.fail(token, "inferred array length is only valid in a composite literal")
                length = None
            else:
                length = self.expression()
            self.take("]")
            element = self.datatype(signature=signature)
            return ArraySyntax(token, length, element)
        if self.at("struct"):
            token = self.take("struct")
            self.take("{")
            fields, tags, embedded = [], [], []
            while not self.at("}"):
                pointer = self.accept("*")
                following = self.tokens[self.index + 1].kind
                if pointer or (self.at("name") and (
                        following == "." or following == "[" and self.constraint_embedded_field())):
                    name = self.current
                    if not self.at("name"):
                        self.take("name")
                    base = self.datatype(signature=signature)
                    if isinstance(base, TypeInstantiationSyntax):
                        name = base.base.token
                    elif isinstance(base, TypeName):
                        name = base.token
                    fields.append((name, PointerSyntax(pointer, base) if pointer else base))
                    tags.append(self.accept("string"))
                    embedded.append(True)
                    self.end_statement()
                    continue
                names = [self.take("name")]
                while self.accept(","):
                    names.append(self.take("name"))
                anonymous = self.at(";") or self.at("}") or self.at("string")
                if self.at("."):
                    self.fail(names[0], "qualified embedded field cannot be mixed with a name list")
                if anonymous and (len(names) != 1 or names[0].text in TYPE_NAMES):
                    self.unsupported(names[0], 'go.unsupported.embedded-fields',
                                     "embedded fields require one supported named value record")
                dtype = TypeName(names[0]) if anonymous else self.datatype(signature=signature)
                tag = self.accept("string")
                fields.extend((name, dtype) for name in names)
                tags.extend([tag] * len(names))
                embedded.extend([anonymous] * len(names))
                self.end_statement()
            self.take("}")
            return StructSyntax(token, fields, tags, embedded)
        token = self.take("name")
        qualifier = token if self.accept(".") else None
        if qualifier is not None:
            token = self.take("name")
        if self.accept("["):
            # Keep real, ordered type arguments and the qualifier. A signature
            # may describe a slice without admitting a backing-store ABI.
            self.application_depth += 1
            if self.application_depth > 32:
                self.unsupported(token, 'go.unsupported.limit-type-expansion',
                                 "type application exceeds implementation limit (32 levels)")
            try:
                arguments = [self.datatype(signature=True)]
                while self.accept(",") and not self.at("]"):
                    if len(arguments) >= 256:
                        self.unsupported(token, 'go.unsupported.limit-function-arity',
                                         "type application exceeds implementation limit (256 arguments)")
                    arguments.append(self.datatype(signature=True))
                self.take("]")
            finally:
                self.application_depth -= 1
            return TypeInstantiationSyntax(TypeName(token, qualifier.text if qualifier else None), tuple(arguments))
        if qualifier is not None:
            return TypeName(token, qualifier.text)
        if token.text in TYPE_NAMES:
            return TYPE_NAMES[token.text]
        capability = ({"error": "interface-types", "any": "interface-types",
                       "complex64": "complex-types", "complex128": "complex-types"}).get(token.text)
        if capability is not None:
            self.unsupported(token, "go.unsupported." + capability,
                             f"unsupported type {token.text!r}; shared runtime or numeric support is missing")
        if token.text == "comparable":
            if constraint:
                return TypeName(token)
            self.fail(token, "comparable is only permitted as a type constraint")
        return TypeName(token)

    def interface_type(self):
        """Retain method signatures and ordered type elements, not value ABI."""
        token = self.take("interface")
        self.take("{")
        elements = []
        while not self.at("}"):
            start = self.current
            if self.at("name") and self.tokens[self.index + 1].kind == "[":
                end = self.constraint_bracket_end(self.index + 1)
                if end is not None and self.tokens[end].kind == "(":
                    self.fail(start, "interface methods must not declare type parameters")
                self.constraint_element()
                self.unsupported(start, 'go.unsupported.generic-boundaries',
                                 "instantiated interface elements require generic type resolution")
            if self.at("name") and self.tokens[self.index + 1].kind == "(":
                name = self.take("name")
                self.take("(")
                parameters, names, variadic = self.interface_parameters()
                results, result_names = [], []
                if self.accept("("):
                    results, result_names, _ = self.interface_parameters(allow_variadic=False)
                elif self.current.kind in ("name", "*", "[", "struct", "interface", "map", "chan", "<-", "func"):
                    results = [self.datatype(signature=True)]
                declared = set()
                for item in names + result_names:
                    if item is not None and item.text != "_":
                        if item.text in declared:
                            self.fail(item, "duplicate parameter or result name " + item.text)
                        declared.add(item.text)
                result = Results(tuple(results)) if len(results) > 1 else results[0] if results else "void"
                elements.append(InterfaceMethodSyntax(name, tuple(parameters), result, variadic))
            else:
                terms = []
                while True:
                    approximate = bool(self.accept("~"))
                    terms.append((approximate, self.datatype(signature=True, constraint=True)))
                    if not self.accept("|"):
                        break
                elements.append(InterfaceElementSyntax(start, tuple(terms)))
            self.end_statement()
        self.take("}")
        return InterfaceSyntax(token, tuple(elements))

    def interface_parameters(self, *, allow_variadic=True):
        types, names, naming, variadic = [], [], None, False
        unnamed_end = 0
        while not self.at(")"):
            named, unnamed_end = self._parameter_prefix(unnamed_end)
            if naming is not None and naming != named:
                self.fail(self.current, "mixed named and unnamed parameters")
            naming = named
            group = [self.take("name")] if named else [None]
            if named:
                while self.accept(","):
                    group.append(self.take("name"))
            ellipsis = self.accept("...")
            if ellipsis:
                if not allow_variadic:
                    self.fail(ellipsis, "variadic result is not permitted")
                if len(group) != 1:
                    self.fail(ellipsis, "variadic parameter must be exactly one parameter")
                variadic = True
            dtype = self.datatype(signature=True)
            if ellipsis:
                dtype = SliceSyntax(ellipsis, dtype)
            types.extend([dtype] * len(group))
            names.extend(group)
            if len(types) > 256:
                self.unsupported(self.current, 'go.unsupported.limit-function-arity',
                                 "interface signature exceeds implementation limit (256 results/parameters)")
            if not self.accept(","):
                break
            if variadic and not self.at(")"):
                self.fail(self.current, "variadic parameter must be last")
        self.take(")")
        return types, names, variadic

    def type_declarations(self):
        self.take("type")
        grouped = bool(self.accept("("))
        declarations = []
        while not grouped or not self.accept(")"):
            name = self.take("name")
            # `[N]element` remains an ordinary array type declaration. The
            # supported generic-declaration frontier must not steal that
            # preexisting grammar merely because both begin with a bracket.
            parameters = []
            if self.type_parameters_follow():
                self.take("[")
                parameters = self.type_parameter_list()
            alias = bool(self.accept("="))
            if parameters and (alias or not self.at("func")):
                self.unsupported(name, 'go.unsupported.generic-boundaries',
                                 "generic aliases and data type declarations require separate identity/layout checking")
            declarations.append(TypeDeclaration(name, self.datatype(), alias, type_parameters=parameters))
            if not grouped:
                break
            if not self.accept(";") and not self.at(")"):
                self.fail(self.current, "expected type declaration separator")
        return declarations

    def named_parameters(self):
        return self._parameter_prefix(0)[0]

    def _parameter_prefix(self, unnamed_end):
        """Classify a parameter group and return its unnamed prefix boundary.

        When a run of names ends without a following type, every remaining
        suffix of that run is also unnamed. Stop before a nested signature
        or a new group, which must make its own decision.
        """
        if self.index < unnamed_end:
            return False, unnamed_end
        index = self.index
        while self.tokens[index].kind == "name":
            index += 1
            kind = self.tokens[index].kind
            if kind == "[":
                end = self.constraint_bracket_end(index)
                if end is not None and self.tokens[end].kind in (",", ")"):
                    return False, index  # Box[T], unlike x [N]T.
            if kind in ("name", "[", "struct", "*", "interface", "(",
                        "map", "chan", "<-", "func", "..."):
                return True, 0
            if kind != ",":
                break
            index += 1
        return False, index

    def parameter_list(self, *, allow_variadic=False):
        # In Go the final ...T parameter has type []T inside the body, but
        # variadicness is also part of the signature. Never decay it to []T.
        types, names, variadic = [], [], False
        # The original declaration parser decides whether the parameter list
        # declares names at its first group. Retain its source diagnostics
        # for invalid named/unnamed mixes, including unmodified result lists.
        named = self.named_parameters()
        while not self.at(")"):
            group = [self.take("name")] if named else [None]
            if named:
                while self.accept(","):
                    group.append(self.take("name"))
            dots = self.accept("...")
            if dots and (not allow_variadic or len(group) != 1):
                self.fail(dots, "variadic parameter must be one final input parameter")
            dtype = self.datatype()
            if dots:
                variadic = True
                dtype = SliceSyntax(dots, dtype)
            types.extend([dtype] * len(group))
            names.extend(group)
            if len(types) > 256:
                self.unsupported(self.current, 'go.unsupported.limit-function-arity', "function exceeds implementation limit (256 results/parameters)")
            if not self.accept(","):
                break
            if variadic and not self.at(")"):
                self.fail(self.current, "variadic parameter must be last")
        self.take(")")
        return types, names, variadic

    def function(self):
        self.take("func")
        receiver = None
        if self.accept("("):
            receiver_types, receiver_names, _ = self.parameter_list()
            if len(receiver_types) != 1:
                self.fail(self.current, "method receiver must be exactly one non-variadic parameter")
            receiver = (receiver_names[0], receiver_types[0])
        name = self.take("name")
        type_parameters = self.type_parameter_list() if self.accept("[") else []
        self.take("(")
        types, names, variadic = self.parameter_list(allow_variadic=True)
        blank = Token("name", "_", name.filename, name.line, name.column)
        params = [(token or blank, dtype) for token, dtype in zip(names, types)]
        if receiver is not None:
            receiver = (receiver[0] or blank, receiver[1])
        result, result_names = self.function_results()
        declaration_only = self.at(";")
        if declaration_only and type_parameters:
            self.fail(name, "generic function declaration requires a body")
        body = [] if declaration_only else self.block()
        return Function(name, params, result, body, result_names=result_names,
                        receiver=receiver, type_parameters=type_parameters,
                        variadic=variadic, declaration_only=declaration_only)

    def type_parameters_follow(self):
        """Whether "[" opens a type parameter list and not an array length.

        `[P *C]` alone reads as the product P*C. As the Go specification
        resolves it (https://go.dev/ref/spec#Type_parameter_declarations), a
        comma after the constraint, or an element that only a type can spell,
        makes it a parameter list.
        """
        if not self.at("[") or self.tokens[self.index + 1].kind != "name":
            return False
        type_only = ("~", "interface", "struct", "chan", "map", "func")
        following = self.tokens[self.index + 2].kind
        if following != "*":
            return following in ("name", ",", "[") or following in type_only
        depth, index = 0, self.index
        while self.tokens[index].kind != "eof":
            kind = self.tokens[index].kind
            if depth == 1 and (kind == "," or kind in type_only
                               or kind == "[" and self.tokens[index - 1].kind in ("*", "|")):
                return True
            depth += kind in ("[", "(", "{")
            depth -= kind in ("]", ")", "}")
            index += 1
            if depth == 0:
                break
        return False

    def type_parameter_list(self):
        parameters = []
        if self.at("]"):
            self.fail(self.current, "type parameter list must not be empty")
        while True:
            names = [self.take("name")]
            while self.accept(","):
                names.append(self.take("name"))
            constraint = self.current
            # Parse type terms before reporting the capability boundary. A
            # valid exact *int, []int or struct constraint is not invalid Go;
            # conversely, a missing pointee/element/field type remains syntax
            # invalid. Compound forms retain their original token sequence.
            first = self.index
            simple_name = self.at("name") and self.tokens[self.index + 1].kind in (",", "]")
            self.constraint_element()
            if not self.at(",") and not self.at("]"):
                self.fail(self.current, "expected ',' or ']' after type parameter constraint")
            syntax = constraint if simple_name else TypeSetSyntax(constraint, tuple(self.tokens[first:self.index]))
            parameters.extend((name, syntax) for name in names)
            if len(parameters) > 256:
                self.unsupported(constraint, 'go.unsupported.limit-function-arity',
                                 "function exceeds implementation limit (256 type parameters)")
            if not self.accept(",") or self.at("]"):
                break
        self.take("]")
        return parameters

    def constraint_element(self):
        """Syntax-only TypeElem reader for the explicit type-set frontier."""
        while True:
            self.accept("~")
            self.constraint_type()
            if not self.accept("|"):
                return

    def constraint_type(self):
        # Unlike datatype(), this syntax reader admits runtime type spellings
        # without admitting their storage or operations.
        if self.accept("*"):
            self.constraint_type()
        elif self.accept("["):
            if not self.accept("]"):
                self.expression()
                self.take("]")
            self.constraint_type()
        elif self.accept("("):
            self.constraint_type()
            self.take(")")
        elif self.accept("map"):
            self.take("[")
            self.constraint_type()
            self.take("]")
            self.constraint_type()
        elif self.accept("chan"):
            self.accept("<-")
            self.constraint_type()
        elif self.accept("<-"):
            self.take("chan")
            self.constraint_type()
        elif self.accept("func"):
            self.constraint_signature()
        elif self.accept("struct"):
            self.take("{")
            while not self.at("}"):
                if self.at("*"):
                    self.take("*")
                    self.constraint_type_name()
                elif self.constraint_embedded_field():
                    self.constraint_type_name()
                else:
                    self.take("name")
                    while self.accept(","):
                        self.take("name")
                    self.constraint_type()
                self.accept("string")  # Optional field tag.
                self.end_statement()
            self.take("}")
        elif self.accept("interface"):
            self.take("{")
            while not self.at("}"):
                if self.at("name") and self.tokens[self.index + 1].kind == "(":
                    self.take("name")
                    self.constraint_signature()
                else:
                    self.constraint_element()
                self.end_statement()
            self.take("}")
        else:
            self.constraint_type_name()

    def constraint_embedded_field(self):
        if not self.at("name"):
            return False
        following = self.tokens[self.index + 1].kind
        if following in (";", "}", ".", "string"):
            return True
        if following != "[":
            return False
        # X[A] alone is an instantiated embedded type; X [N]int instead
        # declares a named array field. Do not guess from '[' alone.
        index = self.constraint_bracket_end(self.index + 1)
        return index is not None and self.tokens[index].kind in (";", "}", "string")

    def constraint_bracket_end(self, index):
        depth = 0
        while self.tokens[index].kind != "eof":
            kind = self.tokens[index].kind
            depth += kind == "["
            depth -= kind == "]"
            index += 1
            if depth == 0:
                return index
        return None

    def constraint_type_name(self):
        self.take("name")
        if self.accept("."):
            self.take("name")
        if self.accept("["):
            self.constraint_type()
            while self.accept(",") and not self.at("]"):
                self.constraint_type()
            self.take("]")

    def constraint_signature(self):
        self.take("(")
        self.constraint_parameters()
        if self.accept("("):
            self.constraint_parameters(allow_variadic=False)
        elif self.current.kind in TYPE_STARTS:
            self.constraint_type()

    def constraint_parameters(self, *, allow_variadic=True):
        naming = None
        unnamed_end = 0
        while not self.at(")"):
            named, unnamed_end = self._parameter_prefix(unnamed_end)
            if naming is not None and naming != named:
                self.fail(self.current, "mixed named and unnamed parameters")
            naming = named
            if named:
                self.take("name")
                while self.accept(","):
                    self.take("name")
            variadic = bool(self.accept("..."))
            if variadic and not allow_variadic:
                self.fail(self.current, "variadic result is not permitted")
            self.constraint_type()
            if not self.accept(","):
                break
            if variadic and not self.at(")"):
                self.fail(self.current, "variadic parameter must be last")
        self.take(")")

    def function_type(self):
        token = self.take("func")
        self.take("(")
        types, names, variadic = self.parameter_list(allow_variadic=True)
        result, result_names = self.function_results()
        return FunctionTypeSyntax(token, types, names, result, result_names, variadic)

    def function_results(self):
        if not self.accept("("):
            if self.current.kind in TYPE_STARTS:
                return self.datatype(), [None]
            return "void", []
        types, names, _ = self.parameter_list()
        return (Results(tuple(types)) if len(types) > 1 else types[0] if types else "void"), names

    def block(self):
        self.take("{")
        statements = []
        while not self.at("}"):
            if self.at("eof"):
                self.fail(self.current, "unterminated block")
            if self.accept(";"):
                continue
            if self.at("const") or self.at("var"):
                statements.extend(self.declarations())
            else:
                statements.append(self.statement())
            self.end_statement()
        self.take("}")
        return statements

    def declaration_value(self):
        """The optional type and initializers after a declaration's names."""
        dtype = self.datatype() if self.current.kind in TYPE_STARTS or self.at("(") else None
        return dtype, self.expression_list() if self.accept("=") else []

    def declarations(self):
        token = self.current
        self.index += 1
        grouped = bool(self.accept("("))
        declarations, previous = [], None
        while not grouped or not self.accept(")"):
            # An empty declaration group is valid, but empty ConstSpecs are
            # not: separators do not advance iota independently of a spec.
            names = [self.take("name")]
            while self.accept(","):
                names.append(self.take("name"))
            # A VarSpec/ConstSpec uses Type, including its parenthesized form.
            # The declaration group's own parentheses were consumed above.
            start = self.index
            dtype, exprs = self.declaration_value()
            if token.kind == "const":
                if exprs:
                    previous = start
                elif not grouped or previous is None or dtype is not None:
                    self.fail(names[0], "const declaration requires an initializer or a preceding ConstSpec")
                else:
                    # Omission repeats source expressions and their type, not
                    # the previous computed values or mutable typed AST. In
                    # particular iota and lexical references are evaluated at
                    # this new spec, so read the same tokens again.
                    resume, self.index = self.index, previous
                    dtype, exprs = self.declaration_value()
                    self.index = resume
            if not exprs and dtype is None:
                self.fail(names[0], "declaration requires a type or initializer")
            declarations.append(Stmt(token.kind, token, names=names, type=dtype,
                                     exprs=exprs, iota=len(declarations) if token.kind == "const" else None))
            if not grouped:
                break
            if not self.accept(";") and not self.at(")"):
                self.fail(self.current, "expected declaration separator")
        # Even an empty group is a declaration statement, not EmptyStmt.
        # Retain it so a preceding return cannot satisfy the final-statement
        # termination rule through an erased const()/var() declaration.
        return declarations or [Stmt(token.kind, token)]

    def statement(self):
        token = self.current
        if self.at("name") and self.tokens[self.index + 1].kind == ":":
            self.index += 2
            if self.at(";") or self.at("}"):
                body = [Stmt("empty", self.current)]
            elif self.at("const") or self.at("var"):
                body = self.declarations()
            else:
                body = [self.statement()]
            return Stmt("label", token, body=body, label=token)
        if self.at("{"):
            return Stmt("block", token, body=self.block())
        if self.accept("return"):
            exprs = [] if self.at(";") or self.at("}") else self.expression_list()
            return Stmt("return", token, exprs=exprs)
        if self.accept("break") or self.accept("continue"):
            return Stmt(token.kind, token, label=self.take("name") if self.at("name") else None)
        if self.accept("goto"):
            return Stmt("goto", token, label=self.take("name"))
        if self.accept("fallthrough"):
            return Stmt("fallthrough", token)
        if self.accept("switch"):
            previous_literals, self.named_literals = self.named_literals, False
            previous_guards, self.type_switch_guards = self.type_switch_guards, []
            init, selector, names, kind = None, None, [], "switch"
            if not self.at("{"):
                head = None if self.at(";") else self.simple()
                if self.accept(";"):
                    init = head
                    head = None if self.at("{") else self.simple()
                guards = self.type_switch_guards
                if guards:
                    guard = guards[0]
                    if (len(guards) != 1 or head is None or head.kind not in ("expression", ":=")
                            or len(head.exprs) != 1 or head.exprs[0] is not guard or guard.parenthesized
                            or (head.kind == ":=" and (len(head.names) != 1 or head.names[0].text == "_"))):
                        self.fail(guard.token, "invalid type switch guard")
                    kind, selector, names = "type_switch", guard.args[0], head.names
                elif head is not None and head.kind == "expression":
                    selector = head.exprs[0]
                elif head is not None:
                    self.fail(token, "switch requires a single expression or initialization clause")
            self.named_literals = previous_literals
            self.type_switch_guards = previous_guards
            self.take("{")
            cases, has_default = [], False
            while not self.accept("}"):
                label = self.current
                if self.accept("case"):
                    if kind == "type_switch":
                        expressions = [self.type_case()]
                        while self.accept(","):
                            expressions.append(self.type_case())
                    else:
                        expressions = self.expression_list()
                elif self.accept("default"):
                    if has_default and kind == "type_switch":
                        self.fail(label, "type switch has multiple defaults")
                    has_default = True
                    expressions = []
                else:
                    self.fail(label, "expected case or default in switch")
                self.take(":")
                body = self.clause_body()
                if kind == "type_switch":
                    for child in body:
                        if child.kind == "fallthrough":
                            self.fail(child.token, "cannot fallthrough in type switch")
                cases.append(Stmt(label.kind, label, exprs=expressions, body=body))
            return Stmt(kind, token, exprs=[] if selector is None else [selector], names=names, init=init, cases=cases)
        if self.accept("select"):
            self.take("{")
            cases, has_default = [], False
            while not self.accept("}"):
                label, communication = self.current, None
                if self.accept("case"):
                    communication = self.simple()
                    kind = communication.kind
                    receive = (kind in ("expression", "=", ":=") and len(communication.exprs) == 1
                               and communication.exprs[0].kind == "receive"
                               and len(communication.targets or []) <= 2)
                    if kind != "send" and not receive:
                        self.fail(communication.token, "select case requires send or receive")
                elif self.accept("default"):
                    if has_default:
                        self.fail(label, "select has multiple defaults")
                    has_default = True
                else:
                    self.fail(label, "expected case or default in select")
                self.take(":")
                body = self.clause_body()
                for child in body:
                    if child.kind == "fallthrough":
                        self.fail(child.token, "cannot fallthrough in select")
                cases.append(Stmt(label.kind, label, init=communication, body=body))
            return Stmt("select", token, cases=cases)
        if self.accept("if"):
            previous_literals, self.named_literals = self.named_literals, False
            # The optional SimpleStmt before ';' may itself be empty.
            # Keep an absent initializer out of semantic/evaluation handling.
            first = None if self.at(";") else self.simple()
            init = None
            if self.accept(";"):
                init, condition = first, self.expression()
            elif first is not None and first.kind == "expression" and len(first.exprs) == 1:
                condition = first.exprs[0]
            else:
                self.fail(token, "if requires a boolean condition")
            self.named_literals = previous_literals
            body, otherwise = self.block(), None
            if self.accept("else"):
                otherwise = [self.statement()] if self.at("if") else self.block()
            return Stmt("if", token, exprs=[condition], body=body, otherwise=otherwise, init=init)
        if self.accept("for"):
            previous_literals, self.named_literals = self.named_literals, False
            init, condition, post = None, None, None
            if self.accept("range"):
                ranged = Stmt("range", token, exprs=[self.expression()])
            else:
                ranged = None
            if ranged is None and not self.at("{"):
                first = None if self.at(";") else self.simple(allow_range=True)
                if first is not None and first.kind == "range":
                    ranged = first
                elif self.accept(";"):
                    init = first
                    condition = None if self.at(";") else self.expression()
                    self.take(";")
                    post = None if self.at("{") else self.simple()
                    if post is not None and post.kind == ":=":
                        self.fail(post.token, "for post statement cannot be a short variable declaration")
                elif first is not None and first.kind == "expression":
                    condition = first.exprs[0]
                else:
                    self.fail(token, "unsupported for clause")
            self.named_literals = previous_literals
            if ranged is not None:
                ranged.body = self.block()
                return ranged
            return Stmt("for", token, exprs=[] if condition is None else [condition],
                        body=self.block(), init=init, post=post)
        if token.kind == "type":
            # One declaration statement, including an empty group. Specs in
            # a group acquire their lexical names one at a time in Sema.
            return Stmt("type", token, type_declarations=self.type_declarations())
        if token.kind in ("defer", "go"):
            self.take(token.kind)
            # Both statements require an unparenthesized function or method call.
            start = self.current
            call = self.expression()
            if call.parenthesized:
                self.fail(start, f"expression in {token.kind} must not be parenthesized")
            if call.kind != "call":
                self.fail(start, f"expression in {token.kind} must be function call")
            return Stmt(token.kind, token, exprs=[call])
        if token.kind in KEYWORDS and token.kind != "func":
            # `func` starts an expression statement (a called function literal).
            self.fail(token, f"unsupported statement {token.text!r}")
        return self.simple()

    def simple(self, *, allow_range=False):
        first = self.expression()
        left = [first]
        while self.accept(","):
            left.append(self.expression())
        token = self.current
        if self.accept("<-"):
            if len(left) != 1:
                self.fail(token, "send requires one channel expression")
            return Stmt("send", token, exprs=[first, self.expression()])
        if token.kind in ("=", ":=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "&^=", "<<=", ">>="):
            self.index += 1
            if token.kind == ":=" and any(expr.kind != "name" for expr in left):
                self.fail(token, "short declaration requires identifiers")
            if token.kind == ":=" and any(expr.parenthesized for expr in left):
                self.fail(token, "short declaration requires unparenthesized identifiers")
            if allow_range and token.kind in ("=", ":=") and self.accept("range"):
                return Stmt("range", token, exprs=[self.expression()], names=[expr.token for expr in left],
                            targets=left, range_declaration=token.kind == ":=")
            return Stmt(token.kind, token, names=[expr.token for expr in left], exprs=self.expression_list(), targets=left)
        if self.accept("++") or self.accept("--"):
            if len(left) != 1:
                self.fail(token, "increment/decrement requires one variable")
            return Stmt(token.kind, token, names=[first.token], targets=left)
        if len(left) != 1:
            self.fail(token, "expression statement must contain one function call")
        return Stmt("expression", first.token, exprs=left)

    def clause_body(self):
        body = []
        while self.current.kind not in ("case", "default", "}"):
            if self.accept(";"):
                continue
            if self.current.kind in ("const", "var"):
                body.extend(self.declarations())
            else:
                body.append(self.statement())
            self.end_statement()
        return body

    def type_case(self):
        token = self.current
        return Expr("type", token, self.datatype())

    def expression_list(self, terminator=None):
        result = [self.expression()]
        while self.accept(","):
            if terminator is not None and self.at(terminator):
                break
            result.append(self.expression())
        return result

    def composite_literal(self, token, dtype):
        self.take("{")
        previous, self.named_literals = self.named_literals, True
        args, keys = [], []
        while not self.at("}"):
            item = self.literal_element()
            key = item if self.accept(":") else None
            args.append(self.literal_element() if key is not None else item)
            keys.append(key)
            if not self.accept(","):
                break
        self.take("}")
        self.named_literals = previous
        return Expr("array" if isinstance(dtype, ArraySyntax) else "composite", token, dtype, args, keys=keys)

    def literal_element(self):
        # Go spec, Composite literals: an element or key that is itself a
        # composite literal may elide its type ({...}); the checker supplies
        # it from the enclosing array, slice or map type, or rejects it.
        if self.at("{"):
            return self.composite_literal(self.current, None)
        return self.expression()

    def expression(self, minimum=1):
        token, start = self.current, self.index
        if token.kind in ("+", "-", "!", "^", "&", "*"):
            self.index += 1
            left = Expr("unary", token, token.kind, [self.expression(6)])
        elif self.accept("<-"):
            operand = self.expression(6)
            if operand.kind == "type" and not operand.parenthesized and isinstance(operand.value, ChannelSyntax):
                # A type operand receives the arrow; a completed conversion
                # is a value, so <-chan T(x) instead receives from that value.
                dtype, arrow = operand.value, token
                while isinstance(dtype, ChannelSyntax):
                    if dtype.direction == "receive":
                        self.fail(dtype.token, "expected chan after '<-'")
                    displaced = dtype.arrow
                    dtype.token, dtype.direction, dtype.arrow = arrow, "receive", arrow
                    if displaced is None:
                        break
                    dtype, arrow = dtype.element, displaced
                else:
                    self.fail(arrow, "expected channel type after '<-'")
                left = Expr("type", token, operand.value)
            else:
                left = Expr("receive", token, args=[operand])
        elif self.accept("("):
            previous, self.named_literals = self.named_literals, True
            left = self.expression()
            self.take(")")
            self.named_literals = previous
            left.parenthesized = True
        elif self.at("func"):
            # A function literal is a signature followed by a body; without
            # the body the same spelling is a function type operand.
            signature = self.function_type()
            if self.at("{"):
                previous, self.named_literals = self.named_literals, True
                body = self.block()
                self.named_literals = previous
                left = Expr("func_literal", token, FunctionLiteral(signature, body))
            else:
                left = Expr("type", token, signature)
        elif self.at("chan"):
            left = Expr("type", token, self.datatype())
        elif self.at("[") or self.at("struct") or self.at("interface") or self.at("map"):
            dtype = self.datatype(literal=True)
            left = self.composite_literal(token, dtype) if self.at("{") else Expr("type", token, dtype)
        elif self.accept("integer"):
            left = Expr("integer", token, token.text)
        elif self.accept("float"):
            left = Expr("float", token, token.text)
        elif self.at("imaginary"):
            self.unsupported(token, "go.unsupported.complex-types",
                             "imaginary literals require complex numeric support")
        elif self.accept("rune"):
            left = Expr("rune", token, token.text)
        elif self.accept("string"):
            left = Expr("string", token, token.text)
        elif self.accept("name"):
            left = Expr("name", token, token.text)
        else:
            self.fail(token, f"expected an expression, found {token.text!r}")
        while True:
            if self.accept("."):
                if self.at("("):
                    # https://go.dev/ref/spec#Type_assertions: PrimaryExpr "." "(" Type ")".
                    open_token = self.take("(")
                    if self.at("type"):
                        marker = self.take("type")
                        if self.type_switch_guards is None:
                            self.fail(marker, ".(type) is only permitted in a type switch guard")
                        self.take(")")
                        left = Expr("type_switch_guard", marker, args=[left])
                        self.type_switch_guards.append(left)
                        continue
                    target = self.datatype()
                    self.take(")")
                    left = Expr("type_assert", open_token, target, [left])
                    continue
                member = self.take("name")
                left = Expr("selector", member, member.text, [left])
            elif self.named_literals and self.at("{") and left.kind in ("name", "selector") and not left.parenthesized:
                if left.kind == "selector":
                    if left.args[0].kind != "name" or left.args[0].parenthesized:
                        self.fail(left.token, "composite literal requires an unparenthesized type name")
                    dtype = TypeName(left.token, left.args[0].value)
                else:
                    dtype = TypeName(left.token)
                left = self.composite_literal(left.token, dtype)
            elif (self.named_literals and self.at("{") and left.kind in ("index", "type_apply")
                  and not left.parenthesized):
                # `Name[A]{...}`: what read as an index names an instantiated
                # type, whose arguments are types. Read it again as one.
                generic = left.args[0] if left.kind == "index" else left.callee
                qualified = generic.kind == "selector" and generic.args[0].kind == "name"
                if (generic.parenthesized or not (generic.kind == "name" or qualified)
                        or qualified and generic.args[0].parenthesized):
                    self.fail(left.token, "composite literal requires an unparenthesized type name")
                self.index = start
                left = self.composite_literal(generic.token, self.datatype())
            elif self.accept("("):
                if left.kind not in ("name", "selector", "type", "index", "type_apply", "func_literal", "call",
                                     "type_assert", "receive") and not (left.kind == "unary" and left.value == "*"):
                    self.fail(token, "only named function calls/conversions are supported")
                previous, self.named_literals = self.named_literals, True
                args, spread = [], None
                while not self.at(")"):
                    args.append(self.expression())
                    if self.at("..."):
                        spread = self.take("...")
                        self.accept(",")
                        break
                    if not self.accept(","):
                        break
                self.take(")")
                self.named_literals = previous
                qualifier = left.args[0].value if left.kind == "selector" and left.args[0].kind == "name" else None
                left = Expr("call", left.token, left.value, args, qualifier=qualifier,
                            callee=left, spread=spread)
            elif self.at("["):
                opening = self.take("[")
                # Brackets end the ambiguity between a composite literal and
                # the block of an if, for or switch header.
                previous, self.named_literals = self.named_literals, True
                first = None if self.at(":") else self.expression()
                if self.accept(":"):
                    high = None if self.at("]") or self.at(":") else self.expression()
                    maximum = None
                    if self.at(":"):
                        colon = self.take(":")
                        if high is None or self.at("]"):
                            self.fail(colon, "three-index slice requires both high and maximum indices")
                        maximum = self.expression()
                    self.take("]")
                    self.named_literals = previous
                    bounds = (first, high, maximum)
                    left = Expr("slice", opening, args=[left, *(arg for arg in bounds if arg is not None)],
                                slice_bounds=tuple(arg is not None for arg in bounds))
                else:
                    arguments = [first]
                    while self.accept(",") and not self.at("]"):
                        arguments.append(self.expression())
                    self.take("]")
                    self.named_literals = previous
                    # A final comma does not add another argument. Keep the
                    # single-argument form ambiguous until Sema resolves it.
                    left = (Expr("index", first.token, args=[left, first]) if len(arguments) == 1 else
                            Expr("type_apply", left.token, args=arguments, callee=left))
            else:
                break
        while BINARY_PRECEDENCE.get(self.current.kind, 0) >= minimum:
            operator = self.current
            self.index += 1
            right = self.expression(BINARY_PRECEDENCE[operator.kind] + 1)
            left = Expr("binary", operator, operator.kind, [left, right])
        return left
