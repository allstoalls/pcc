"""C++ declarator syntax, separate from semantic type identity and lowering.

Chunks run from the declared name outwards: ``*f()`` has function/pointer
chunks, whereas ``(*f)()`` has pointer/function chunks. Sema can apply them in
reverse to a resolved base type. They are not CppTypes, and parsing a chunk
does not authorize lowering it as a C pointer, reference, array or function.

The public frontend applies a separate semantic gate to builtin pointer and
free-function chunks. Other rich declarators remain syntax-only until lookup,
conversion, lifetime and ABI rules exist; ``parse_plain_name`` remains a strict
reader for callers that require the scalar-name-only subset.
Parameter and array callbacks must retain their semantic payloads; this module
neither rewrites source text nor evaluates or discards those expressions.
"""

from pcc.frontends.cpp.diagnostics import CppDiagnostic


_CV_QUALIFIERS = ("const", "volatile")
_POINTER_QUALIFIERS = _CV_QUALIFIERS + ("__restrict", "__restrict__")
_CHUNK_FEATURES = {
    "pointer": "pointers",
    "lvalue-reference": "references",
    "rvalue-reference": "references",
    "array": "arrays-or-lambdas",
    "function": "function-declarators",
}


def _unsupported(feature, token):
    raise CppDiagnostic(
        "cpp.unsupported." + feature,
        "C++ declarator semantics not implemented at '" + token.value + "'",
        token.coord,
    )


def _scope_separator(cursor):
    """Consume one scope token, accommodating the existing C lexer's colons.

    Two separate preprocessing tokens ``: :`` must not become ``::``. Source
    coordinates distinguish adjacency without rebuilding or rewriting text.
    A future C++ lexer can supply the single scope token directly.
    """
    first = cursor.peek()
    if first.value == "::":
        cursor.take()
        return first
    if not separator_at(cursor.tokens, cursor.position):
        return None
    cursor.take()
    cursor.take()
    return first


def separator_at(tokens, index):
    """Whether two adjacent colons start at this token."""
    if tokens[index].value != ":" or index + 1 >= len(tokens):
        return False
    first, second = tokens[index], tokens[index + 1]
    return (second.value == ":" and first.coord.file == second.coord.file and first.coord.line == second.coord.line
            and first.coord.column is not None and second.coord.column == first.coord.column + 1)


class QualifiedName:
    """An unresolved identifier path; never a claim that lookup succeeded."""

    def __init__(self, tokens, global_scope=False, coord=None):
        self.tokens = tuple(tokens)
        self.parts = tuple(token.value for token in tokens)
        self.identifier = tokens[-1]
        self.global_scope = global_scope
        self.coord = coord if coord is not None else tokens[0].coord
        # Where `template` precedes the last identifier.
        self.template_keyword = None


def parse_qualified_name(cursor, parse_identifier, reject_template_ids=True,
                         current_instantiation=None, allow_template_keyword=False):
    """Read an identifier path, leaving all lookup and dependent typing to Sema.

    ``parse_identifier`` consumes one ordinary identifier on the same cursor
    and enforces the frontend's keyword/extension spelling policy.
    ``current_instantiation(token)`` may consume a template argument list
    after a path component that names the current instantiation
    ([temp.dep.type]/1); the component then stands for the injected class.
    ``allow_template_keyword`` admits ``template`` before the last identifier
    of a template-id; the caller checks that it names a template.
    Other template-ids and member-pointer operators are explicit remaining gaps.
    """
    start = cursor.peek()
    template_keyword = None
    global_scope = _scope_separator(cursor) is not None
    tokens = [parse_identifier()]
    while True:
        if (current_instantiation is not None and cursor.peek().value == "<"
                and current_instantiation(tokens[-1])):
            continue
        if reject_template_ids and cursor.peek().value == "<":
            _unsupported("template-id-declarators", cursor.peek())
        if _scope_separator(cursor) is None:
            break
        if cursor.peek().value == "*":
            _unsupported("member-pointers", cursor.peek())
        if cursor.peek().value == "template":
            if not allow_template_keyword:
                _unsupported("dependent-template-names", cursor.peek())
            template_keyword = cursor.take().coord
        tokens.append(parse_identifier())
        if template_keyword is not None:
            break
    # A single colon belongs to the enclosing grammar (for example a
    # bit-field width), not to a malformed scope operator. Only diagnose a
    # separated pair here; never consume or reinterpret the punctuation. In
    # `a ? b : ::c` the colon stands before a scope operator.
    index = cursor.position + 1
    if (cursor.peek().value == ":" and index < len(cursor.tokens)
            and cursor.tokens[index].value == ":" and not separator_at(cursor.tokens, index)):
        raise CppDiagnostic(
            "cpp.invalid-qualified-name", "expected an adjacent '::' token",
            cursor.peek().coord,
        )
    name = QualifiedName(tokens, global_scope, start.coord)
    name.template_keyword = template_keyword
    return name


def parse_cv_qualifiers(cursor, *, pointer=False):
    """Keep the two GNU spellings local to a pointer operator."""
    qualifiers = []
    accepted = _POINTER_QUALIFIERS if pointer else _CV_QUALIFIERS
    while cursor.peek().value in accepted:
        token = cursor.take()
        if token.value in ("__restrict", "__restrict__"):
            if "__restrict" not in qualifiers:
                qualifiers.append("__restrict")
            continue
        if token.value in qualifiers:
            raise CppDiagnostic(
                "cpp.duplicate-cv-qualifier", "duplicate '" + token.value + "' qualifier",
                token.coord,
            )
        qualifiers.append(token.value)
    return tuple(value for value in accepted if value in qualifiers)


class DeclaratorChunk:
    def __init__(self, kind, token, qualifiers=(), parameters=None, bound=None,
                 ref_qualifier=None, exception_specification=None):
        self.kind = kind
        self.token = token
        self.coord = token.coord
        self.qualifiers = qualifiers
        self.parameters = parameters
        self.bound = bound
        self.ref_qualifier = ref_qualifier
        self.exception_specification = exception_specification


class Declarator:
    def __init__(self, name, chunks, coord):
        self.name = name
        self.chunks = tuple(chunks)
        self.coord = coord


def check_reference_chunks(chunks):
    """[dcl.ref]/5: no declarator forms a pointer or reference to a reference.

    A name that denotes a reference type is not part of the declarator:
    references.collapsed applies the first reference operator to it.
    """
    for applied, chunk in zip(chunks[1:], chunks):
        if applied.kind in ("lvalue-reference", "rvalue-reference") and chunk.kind in (
                "pointer", "lvalue-reference", "rvalue-reference"):
            raise CppDiagnostic("cpp.invalid-reference-type",
                                "a declarator cannot form a pointer or reference to a reference", chunk.coord)


class DeclaratorParser:
    """Recursive named/abstract declarator syntax on the buffered cursor.

    Callbacks are called after an opening delimiter and must leave its closing
    delimiter unconsumed. They return checked parameter/bound objects, which
    are retained by identity. With no callback, only an empty clause/bound is
    recognized. Callbacks used during tentative parsing must be scope-read-only,
    just as this parser is. The caller owns declaration/expression ambiguity.

    Abstract syntax is entered only through parse_abstract; its semantic
    admission stays with the caller. Attributes, packs, trailing returns,
    template-ids and exception specifications remain explicit boundaries.
    """

    def __init__(self, cursor, parse_identifier, parse_parameters=None,
                 parse_array_bound=None, parse_functions=True, on_name=None, parse_noexcept=None,
                 member_owner=None, parse_trailing_type=None):
        self.cursor = cursor
        self.parse_identifier = parse_identifier
        self.parse_parameters = parse_parameters
        self.parse_array_bound = parse_array_bound
        self.parse_functions = parse_functions
        self.on_name = on_name
        self.parse_noexcept = parse_noexcept
        # Reads `-> type-id` and keeps the type.
        self.parse_trailing_type = parse_trailing_type
        # Reads `nested-name::*` (member_pointers.OwnerReader).
        self.member_owner = member_owner

    def _expect(self, value):
        token = self.cursor.peek()
        if token.value != value:
            raise CppDiagnostic(
                "cpp.invalid-declarator", "expected '" + value + "' in declarator",
                token.coord,
            )
        return self.cursor.take()

    def parse(self, parse_suffixes=True):
        return self._parse(parse_suffixes, False)

    def parse_abstract(self):
        """Read real abstract-declarator chunks, without a synthetic name.

        The caller supplies the already-resolved base type. A parenthesized
        pointer/reference declarator differs from a function suffix; no source
        token is inserted or changed to reuse the named grammar.
        """
        return self._parse(True, False, abstract=True)

    def _parse(self, parse_suffixes, plain_only, abstract=False):
        start = self.cursor.peek()
        prefixes = []
        while True:
            token = self.cursor.peek()
            if self.member_owner is not None and self.member_owner.ahead():
                prefixes.append(self.member_owner.take())
                continue
            if token.value not in ("*", "&", "&&"):
                break
            kind = {"*": "pointer", "&": "lvalue-reference",
                    "&&": "rvalue-reference"}[token.value]
            if plain_only:
                _unsupported(_CHUNK_FEATURES[kind], token)
            self.cursor.take()
            qualifiers = ()
            if kind == "pointer":
                qualifiers = parse_cv_qualifiers(self.cursor, pointer=True)
            elif self.cursor.peek().value in _CV_QUALIFIERS:
                raise CppDiagnostic(
                    "cpp.invalid-declarator", "reference operators cannot have cv qualifiers",
                    self.cursor.peek().coord,
                )
            prefixes.append(DeclaratorChunk(kind, token, qualifiers))
        grouping = (self.cursor.peek().value == "(" and
                    (not abstract or self.cursor.tokens[self.cursor.position + 1].value
                     in ("*", "&", "&&", "(", "[")
                     or self.member_owner is not None
                     and self.member_owner.ahead(self.cursor.position + 1)))
        if grouping:
            self.cursor.take()
            inner = self._parse(parse_suffixes, plain_only, abstract)
            self._expect(")")
            name, chunks = inner.name, list(inner.chunks)
        elif abstract:
            name, chunks = None, []
        else:
            name = parse_qualified_name(self.cursor, self.parse_identifier)
            if self.on_name is not None and self.on_name(name) is False:
                self.parse_functions = False  # It names an object, so a `(` starts its initializer.
            chunks = []
        if plain_only and (name.global_scope or len(name.parts) != 1):
            _unsupported("qualified-names", name.tokens[0])
        while parse_suffixes and (self.cursor.peek().value == "[" or
                                  self.parse_functions and self.cursor.peek().value == "("):
            token = self.cursor.take()
            if token.value == "[":
                if self.cursor.peek().value == "[":
                    _unsupported("attributes", token)
                bound = None
                if self.cursor.peek().value != "]":
                    if self.parse_array_bound is None:
                        _unsupported("array-bounds", self.cursor.peek())
                    bound = self.parse_array_bound()
                    if bound is None:
                        raise CppDiagnostic(
                            "cpp.invalid-declarator", "array-bound callback discarded its expression",
                            token.coord,
                        )
                self._expect("]")
                chunks.append(DeclaratorChunk("array", token, bound=bound))
            else:
                parameters = ()
                if self.cursor.peek().value != ")":
                    if self.parse_parameters is None:
                        _unsupported("function-parameters", self.cursor.peek())
                    parameters = self.parse_parameters()
                    if parameters is None:
                        raise CppDiagnostic(
                            "cpp.invalid-declarator", "parameter callback discarded its clause",
                            token.coord,
                        )
                self._expect(")")
                qualifiers = parse_cv_qualifiers(self.cursor)
                ref_qualifier = None
                if self.cursor.peek().value in ("&", "&&"):
                    ref_qualifier = self.cursor.take().value
                chunks.append(DeclaratorChunk(
                    "function", token, qualifiers, parameters=parameters,
                    ref_qualifier=ref_qualifier,
                ))
                if self.cursor.peek().value == "noexcept" and self.parse_noexcept is not None:
                    chunks[-1].exception_specification = self.parse_noexcept()
                if self.cursor.peek().value in ("noexcept", "throw"):
                    _unsupported("exceptions", self.cursor.peek())
                if self.cursor.peek().value == "->" and self.parse_trailing_type is not None:
                    self.parse_trailing_type()
                if self.cursor.peek().value == "->":
                    _unsupported("trailing-return-types", self.cursor.peek())
        chunks.extend(reversed(prefixes))
        return Declarator(name, chunks, start.coord)


def groups_function(tokens, index):
    """Whether the declarator at `index` names a function whose result a parenthesized group continues.

    `(*f(A))(B)` is a function that returns a pointer to a function, `(*p)(B)` is an object.
    A parameter clause such as `(T (&a)[2])` has no operator before its first name.
    """
    opened = grouped = False
    while tokens[index].value in ("*", "&", "&&", "(") + _POINTER_QUALIFIERS:
        grouped = grouped or opened and tokens[index].value != "("
        opened = opened or tokens[index].value == "("
        index += 1
    while tokens[index].kind == "ID" or tokens[index].value == "::" or separator_at(tokens, index):
        if tokens[index].kind == "ID" and tokens[index + 1].value == "(":
            return grouped
        index += 1 + separator_at(tokens, index)
    return False


def require_plain_name(declarator):
    """Capability boundary: syntax success is not permission to lower a type."""
    name = declarator.name
    if name.global_scope or len(name.parts) != 1:
        _unsupported("qualified-names", name.tokens[0])
    for chunk in declarator.chunks:
        _unsupported(_CHUNK_FEATURES[chunk.kind], chunk.token)
    return name.identifier


def parse_plain_name(cursor, parse_identifier):
    """Read an optionally parenthesized scalar/function name, and nothing more.

    The owning parser keeps its parameter clause/direct initializer. Reject
    unsupported prefixes immediately, including inside redundant parentheses,
    rather than mistaking them for a missing closing parenthesis.
    """
    parser = DeclaratorParser(cursor, parse_identifier)
    return require_plain_name(parser._parse(False, True))
