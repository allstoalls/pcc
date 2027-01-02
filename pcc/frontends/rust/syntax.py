"""A Rust token stream and recursive-descent/Pratt parser, not a translator."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .crate_policy import CratePolicy
from .visibility import parse_visibility, restriction_components
from .types import ArrayLength, DynTrait, FixedArrayType, QualifiedType, SharedReference, SliceType, TupleType, TypeApplication


class RustError(ValueError):
    """A located syntax, type, or unsupported-capability diagnostic."""


@dataclass(frozen=True)
class Token:
    text: str
    kind: str
    line: int
    column: int
    source_start: int | None = None
    source_end: int | None = None
    literal_value: str | int | None = None
    source_path: str | None = None
    # macro_rules! hygiene: 0 for source tokens, else the expansion whose
    # transcriber wrote this token (locals resolve by name and mark).
    hygiene: int = 0

    def error(self, message: str) -> RustError:
        prefix = self.source_path + ": " if self.source_path is not None else ""
        return RustError(f"{prefix}{self.line}:{self.column}: {message}")


# Rust uses Unicode Pattern_White_Space, not Python str.isspace().
_WHITESPACE = "\t\n\v\f\r \u0085\u200e\u200f\u2028\u2029"
_KEYWORDS = set("as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while yield abstract become box do final macro override priv typeof unsized virtual try".split())
# Weak keywords (Rust Reference keywords.html#weak-keywords) lex as names:
# `union` starts an item only before an identifier (Parser.union_item),
# `macro_rules` only before `!`.
_OPERATORS = ("<<=", ">>=", "->", "=>", "::", "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<", ">>", "..=", "..")


_RANGE_GAP = "range expressions outside a for loop are not implemented"
_FLOAT_GAP = "floating-point patterns are not implemented"


def _number(source: str, start: int) -> tuple[int, str]:
    """The end and kind of the numeric literal at `start`.

    Rust Reference tokens.html#floating-point-literals: a decimal literal is
    floating-point with a `.` that no `.`, `_` or identifier follows, with an
    exponent, or with an `f32`/`f64` suffix.
    """
    def word(end):
        while end < len(source) and source[end].isascii() and (source[end].isalnum() or source[end] == "_"):
            end += 1
        return end

    end, kind = word(start + 1), "integer"
    if source.startswith(("0x", "0o", "0b"), start):
        return end, kind
    if all(char in "0123456789_" for char in source[start:end]) and source.startswith(".", end):
        following = source[end + 1:end + 2]
        if not (following in {".", "_"} or following.isalpha()):
            end, kind = word(end + 1), "float"
    # What follows the digits: an exponent, a type suffix or nothing.
    tail = source[start:end].lstrip("0123456789_.")
    if (tail in {"e", "E"} and source[end:end + 1] in {"+", "-"}
            and source[end + 1:end + 2] in set("0123456789_")):
        return word(end + 1), "float"
    if tail in {"f32", "f64"} or tail[:1] in {"e", "E"} and tail[1:2] in set("0123456789_"):
        kind = "float"
    return end, kind


def lex(source: str) -> list[Token]:
    tokens: list[Token] = []
    i, line, col = 0, 1, 1

    def advance(end: int) -> None:
        nonlocal i, line, col
        text = source[i:end]
        count = text.count("\n")
        col = len(text.rsplit("\n", 1)[-1]) + 1 if count else col + len(text)
        line += count
        i = end

    while i < len(source):
        start, ln, column = i, line, col
        char = source[i]
        if char in _WHITESPACE:
            advance(i + 1)
            continue
        # Retain documentation as tokens, never ordinary comment whitespace.
        # Payload normalization follows Rust CRLF processing; spans refer to
        # codepoint offsets in the untouched original source.
        line_doc = source.startswith("//!", i) or (source.startswith("///", i) and not source.startswith("////", i))
        block_doc = source.startswith("/*!", i) or (source.startswith("/**", i) and i + 3 < len(source) and source[i + 3] not in "*/")
        if line_doc:
            end = source.find("\n", i)
            if end < 0:
                end = len(source)
            value = source[i + 3:end]
            if end < len(source) and value.endswith("\r"):
                value = value[:-1]
            if "\r" in value:
                raise Token(source[i:i + 3], "", ln, column).error("bare carriage return in documentation comment")
            kind = "doc_inner" if source[i + 2] == "!" else "doc_outer"
            tokens.append(Token(source[start:end], kind, ln, column, start, end, value))
            advance(end)
            continue
        if source.startswith("//", i):
            end = source.find("\n", i)
            advance(len(source) if end < 0 else end)
            continue
        if source.startswith("/*", i):
            depth, end = 1, i + 2
            while depth and end < len(source):
                if source.startswith("/*", end):
                    depth += 1
                    end += 2
                elif source.startswith("*/", end):
                    depth -= 1
                    end += 2
                else:
                    end += 1
            if depth:
                raise Token("/*", "", ln, column).error("unterminated block comment")
            if block_doc:
                value = source[i + 3:end - 2].replace("\r\n", "\n")
                if "\r" in value:
                    raise Token(source[i:i + 3], "", ln, column).error("bare carriage return in documentation comment")
                kind = "doc_inner" if source[i + 2] == "!" else "doc_outer"
                tokens.append(Token(source[start:end], kind, ln, column, start, end, value))
            advance(end)
            continue
        if char == "'":
            from .character_literals import scan_quote
            kind, value, end = scan_quote(source, i, Token(char, "", ln, column))
            tokens.append(Token(source[start:end], kind, ln, column, start, end, value))
            advance(end)
            continue
        if source.startswith("b'", i):
            from .character_literals import scan_byte
            value, end = scan_byte(source, i, Token("b'", "", ln, column))
            tokens.append(Token(source[start:end], "byte", ln, column, start, end, value))
            advance(end)
            continue
        if char == '"' or char == 'r' and i + 1 < len(source) and source[i + 1] in '#"':
            from .attribute_strings import scan_string
            scanned = scan_string(source, i, Token(char, "", ln, column))
            if scanned is not None:
                value, end = scanned
                tokens.append(Token(source[start:end], "string", ln, column, start, end, value))
                advance(end)
                continue
        if char.isascii() and (char.isalpha() or char == "_"):
            end = i + 1
            while end < len(source) and source[end].isascii() and (source[end].isalnum() or source[end] == "_"):
                end += 1
            word = source[i:end]
            tokens.append(Token(word, "keyword" if word in _KEYWORDS else "name", ln, column))
            advance(end)
            continue
        if char.isascii() and char.isdigit():
            end, kind = _number(source, i)
            if kind == "float" and tokens and tokens[-1].text == ".":
                # `pair.1.0` selects two tuple fields.
                end, kind = i + 1, "integer"
                while end < len(source) and source[end] in "0123456789_":
                    end += 1
            tokens.append(Token(source[i:end], kind, ln, column))
            advance(end)
            continue
        op = next((op for op in _OPERATORS if source.startswith(op, i)), None)
        # `$` is a Rust token (reference/tokens.html#punctuation) used only by
        # macros by example; the parser reports macro syntax as a gap. `@`
        # separates an identifier pattern from its subpattern. `~` has been no
        # operator since Rust 1.0 but is still a token, for macros and for the
        # unstable `~const Trait` bound.
        if op is None and char in "{}()[];,:.+-*/%!=<>&|^#?$@~":
            op = char
        if op is None:
            raise Token(char, "", ln, column).error(f"unsupported Rust token {char!r}")
        tokens.append(Token(op, "punct", ln, column))
        advance(start + len(op))
    tokens.append(Token("<eof>", "eof", line, col))
    return tokens


@dataclass(frozen=True)
class Documentation:
    token: Token
    text: str | None
    inner: bool
    # Half-open Unicode-codepoint offsets in the original source, not bytes.
    source_span: tuple[int, int]
    syntax: str
    options: tuple = ()


@dataclass
class Expr:
    kind: str
    token: Token
    value: object = None
    children: list[Expr] = field(default_factory=list)
    ty: object = None
    binding: object = None
    # Generic arguments on an associated/method path segment, distinct from
    # the owner's type arguments and from a value field's spelling.
    type_arguments: tuple[object, ...] | None = None
    # Parser identity survives raw-template deepcopy and semantic rewriting.
    source_call_id: int | None = None


def integer_expression(token):
    # Byte literals are exactly unsigned 8-bit integers; retain the original
    # token and span while sharing all integer range/inference/pattern logic.
    value = f"{token.literal_value}u8" if token.kind == "byte" else token.text
    return Expr("integer", token, value)


@dataclass
class AttributedLet(Expr):
    """Only an attributed local carries metadata; ordinary AST nodes stay small."""
    lint_attributes: tuple = ()
    source_span: tuple[int, int] | None = None


@dataclass
class ConfiguredBlock(Expr):
    """Only blocks with cfg statements carry this original-source metadata."""
    conditional_statements: tuple = ()


class _InactiveStatementTokens:
    """Share lexed source; isolate the parser's contextual '>>' token splits."""
    def __init__(self, original):
        self.original = original
        self.splits = {}

    def __len__(self):
        return len(self.original)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        return self.splits.get(index, self.original[index])

    def __setitem__(self, index, token):
        self.splits[index] = token


@dataclass(frozen=True)
class Implementation:
    token: Token
    owner: object
    type_parameters: tuple[Token, ...] = ()
    trait: object = None  # A trait path, or a TypeApplication of one.
    documentation: tuple[Documentation, ...] = ()
    parameter_bounds: tuple[tuple[Token, tuple[TypeBound, ...]], ...] = ()
    where_predicates: tuple[WherePredicate, ...] = ()
    associated_types: tuple[AssociatedType, ...] = ()
    # Erased after the matching actual rustc check (items/implementations.html#generic-implementations).
    lifetime_parameters: tuple[Token, ...] = ()
    # In a resolved module crate: the ModuleId the impl is declared in, whose
    # scope its owner, signatures and bodies resolve in.
    module: object = None
    associated_consts: tuple[AssociatedConst, ...] = ()

    @property
    def effective_parameter_bounds(self):
        return merge_parameter_bounds(self.parameter_bounds, self.where_predicates)


@dataclass
class Trait:
    token: Token
    methods: list[Function] = field(default_factory=list)
    documentation: tuple[Documentation, ...] = ()
    public: bool = False
    language_item: object = None
    type_parameters: tuple[Token, ...] = ()
    supertraits: tuple = ()
    associated_types: list[AssociatedType] = field(default_factory=list)
    associated_consts: list[AssociatedConst] = field(default_factory=list)
    parameter_bounds: tuple[tuple[Token, tuple[TypeBound, ...]], ...] = ()
    where_predicates: tuple[WherePredicate, ...] = ()
    # In a resolved module crate: the ModuleId the trait is declared in.
    module: object = None

    @property
    def effective_parameter_bounds(self):
        return merge_parameter_bounds(self.parameter_bounds, self.where_predicates)


@dataclass(frozen=True)
class AssociatedConst:
    token: Token
    ty: str
    literal: Token | None = None
    documentation: tuple[Documentation, ...] = ()


@dataclass(frozen=True)
class AssociatedType:
    token: Token
    bounds: tuple[TypeBound, ...] = ()
    value: object = None
    documentation: tuple[Documentation, ...] = ()

    @property
    def effective_parameter_bounds(self):
        return ((self.token, self.bounds),)


@dataclass(frozen=True)
class ClosureSignature:
    moves: bool
    parameters: tuple[tuple[object, object], ...]
    result: object = None


# Standard closure traits accepting parenthesized argument sugar.
CALLABLE_TRAITS = frozenset({'Fn', 'FnMut', 'FnOnce'})


@dataclass(frozen=True)
class CallableSignature:
    """Parenthesized Fn-family sugar: `Fn(A, B) -> R` (reference/trait-bound.html).

    Inputs and the output keep their unnormalized source types; an omitted
    output is the unit type.
    """
    inputs: tuple[object, ...]
    output: object = "()"


@dataclass(frozen=True)
class AssociatedConstraint:
    """`Name = Type` inside a trait bound's generic arguments (an
    AssociatedItemConstraint, reference/paths.html#paths-in-expressions)."""
    name: Token
    type: object


@dataclass(frozen=True)
class TypeBound:
    token: Token
    path: str
    relaxed: bool = False
    callable: CallableSignature | None = None
    # `Trait<'a, T, Name = U>`, retained as written.
    lifetimes: tuple[str, ...] = ()
    arguments: tuple[object, ...] = ()
    constraints: tuple[AssociatedConstraint, ...] = ()

    @property
    def generic(self):
        return bool(self.lifetimes or self.arguments or self.constraints)


@dataclass(frozen=True)
class WherePredicate:
    parameter: Token
    bounds: tuple[TypeBound, ...]


def merge_parameter_bounds(parameter_bounds, where_predicates):
    # Keep source ASTs intact; repeated predicates accumulate obligations.
    merged = {}
    groups = list(parameter_bounds)
    groups.extend((predicate.parameter, predicate.bounds) for predicate in where_predicates)
    for parameter, bounds in groups:
        token, combined = merged.setdefault(parameter.text, (parameter, []))
        combined.extend(bounds)
        if len(combined) > 16:
            raise parameter.error('combined type parameter bounds exceed implementation limit (16)')
    return tuple((token, tuple(bounds)) for token, bounds in merged.values())


@dataclass
class Function:
    token: Token
    params: list[tuple[Token, object, bool]]
    result: object
    body: Expr | None
    abi: str = "Rust"
    public: bool = False
    no_mangle: bool = False
    unsafe: bool = False
    type_parameters: tuple[Token, ...] = ()
    instance_arguments: tuple[object, ...] | None = None
    instance_name: str | None = None
    implementation: Implementation | None = None
    receiver: bool = False
    lifetime_parameters: tuple[Token, ...] = ()
    explicit_receiver: bool = False
    documentation: tuple[Documentation, ...] = ()
    item_identity: object = None
    parameter_bounds: tuple[tuple[Token, tuple[TypeBound, ...]], ...] = ()
    # Abstract trait signature only: never an emitted body or separate instance.
    bound_trait: tuple[str, object] | None = None
    where_token: Token | None = None
    where_predicates: tuple[WherePredicate, ...] = ()
    # Trait method `where Self: ...` bounds; Self is not a method parameter.
    self_bounds: tuple[TypeBound, ...] = ()
    inline_attributes: tuple[object, ...] = ()
    # `const fn`: callable at run time like any function. Its const-context
    # body rules are rustc's to check (compilation already requires that
    # check or its attestation); PCC never evaluates it at compile time.
    const_fn: bool = False
    # Parameter and result types as written, before normalization erases the
    # lifetime arguments of data types (pcc/frontends/rust/regions.py).
    written_signature: tuple | None = None
    # Synthesized concrete body inherited from this declaration-owned default.
    default_source: tuple[str, str] | None = None
    # In a resolved module crate, a trait method's ModuleId: its signature
    # and default body resolve in the trait's module.
    scope_module: object = None
    # Tool-specific lints are source metadata, not a PCC lint or rustc receipt.
    tool_lint_attributes: tuple[object, ...] = ()

    @property
    def effective_parameter_bounds(self):
        # Preserve both source forms on the AST. Their obligations accumulate
        # by declared parameter; a later predicate must never reset an earlier
        # inline/where constraint. Keep duplicates for relaxed-bound validation.
        return merge_parameter_bounds(self.parameter_bounds, self.where_predicates)

    @property
    def inherited_template(self):
        """A default inherited by a generic implementation: it was checked
        where it is declared, and only its instances are checked again."""
        return (self.default_source is not None and bool(self.type_parameters)
                and bool(self.implementation.type_parameters))

    @property
    def owner_parameter_count(self):
        return len(self.implementation.type_parameters) if self.implementation else 0

    @property
    def declaration_name(self):
        if self.implementation is None:
            return self.item_identity.binding_key if self.item_identity is not None else self.token.text
        owner = self.implementation.owner
        if self.implementation.trait is not None:
            return "<" + str(owner) + " as " + str(self.implementation.trait) + ">::" + self.token.text
        return (owner.name if isinstance(owner, TypeApplication) else str(owner)) + "::" + self.token.text

    @property
    def identity(self):
        if self.instance_name:
            return self.instance_name
        if self.implementation is not None:
            return "__pcc_rust_method_" + self.declaration_name.encode('utf-8').hex()
        if self.item_identity is not None:
            return "__pcc_rust_item_" + self.declaration_name.encode('utf-8').hex()
        return self.declaration_name

    @property
    def export_name(self):
        if self.item_identity is not None:
            name = '::'.join((*self.item_identity.module.components, self.token.text))
            if self.instance_arguments is not None:
                name += "::<" + ", ".join(map(str, self.instance_arguments)) + ">"
            return name
        if self.instance_arguments is None:
            return self.declaration_name
        return self.declaration_name + "::<" + ", ".join(map(str, self.instance_arguments)) + ">"


@dataclass
class Record:
    token: Token
    fields: list[tuple[Token, object]]
    repr_c: bool = False
    type_parameters: tuple[Token, ...] = ()
    documentation: tuple[Documentation, ...] = ()
    field_documentation: tuple[tuple[Documentation, ...], ...] = ()
    public: object = False  # False, True or a VisibilityRestriction
    field_public: tuple[object, ...] = ()
    item_identity: object = None
    lifetime_parameters: tuple[Token, ...] = ()
    derives: tuple = ()
    helper_attributes: tuple = ()
    # `T: 'a + 'static`: (type parameter token, lifetime tokens), in order.
    outlives_bounds: tuple = ()
    # `struct S(T, U);`: positional fields named 0, 1, ... and a constructor
    # in the value namespace (Rust Reference items/structs.html).
    tuple_fields: bool = False
    # `struct S;` has a unit constructor in the value namespace, distinct
    # from an empty braced or tuple struct.
    unit_struct: bool = False

    @property
    def declaration_name(self):
        return self.item_identity.binding_key if self.item_identity is not None else self.token.text


@dataclass(frozen=True)
class NonExhaustiveAttribute:
    """A retained enum-level marker with its original source extent."""
    token: Token
    source_span: tuple[int, int]


@dataclass
class Enumeration:
    token: Token
    variants: list[tuple[Token, Expr | None]]
    representation: str | None = None
    discriminants: dict[str, int] = field(default_factory=dict)
    payloads: dict[str, tuple[object, ...]] = field(default_factory=dict)
    type_parameters: tuple[Token, ...] = ()
    documentation: tuple[Documentation, ...] = ()
    variant_documentation: tuple[tuple[Documentation, ...], ...] = ()
    payload_documentation: dict[str, tuple[tuple[Documentation, ...], ...]] = field(default_factory=dict)
    # Struct-like variants: field name tokens in declaration (payload) order.
    named_payloads: dict[str, tuple[Token, ...]] = field(default_factory=dict)
    public: bool = False
    item_identity: object = None
    lifetime_parameters: tuple[Token, ...] = ()
    derives: tuple = ()
    helper_attributes: tuple = ()
    # `T: 'a + 'static`: (type parameter token, lifetime tokens), in order.
    outlives_bounds: tuple = ()
    # Rust permits exhaustive matches and construction within the defining
    # crate. Foreign enum layout/import is not implemented; retain the marker
    # on canonical declaration so no future foreign consumer can erase it.
    non_exhaustive: NonExhaustiveAttribute | None = None

    @property
    def declaration_name(self):
        return self.item_identity.binding_key if self.item_identity is not None else self.token.text


@dataclass
class Module:
    """A lexical module boundary, never a flattened translation unit."""
    token: Token
    public: bool
    documentation: tuple[Documentation, ...]
    path: str | None
    body: object = None  # ModuleBody for inline modules; None for `mod name;`.
    # macro_rules! definitions textually in scope at an outlined `mod name;`.
    macros: object = None


@dataclass
class CrateSelfAlias:
    token: Token
    public: bool = False
    documentation: tuple[Documentation, ...] = ()


@dataclass(frozen=True)
class ExternalCrateAlias:
    """Local binding of a supplied external source crate; never a fake definition."""
    token: Token
    provider_name: str
    public: bool
    documentation: tuple[Documentation, ...]


@dataclass(frozen=True)
class ExternCrateItem:
    token: Token
    crate: Token
    alias: Token | None
    public: bool
    documentation: tuple[Documentation, ...]
    source_span: tuple[int, int]


@dataclass(frozen=True)
class UseDeclaration:
    """One module-scope use path; never a copied target declaration.

    `public` is a `pub use` re-export: the binding is visible wherever a
    `pub` item of its module would be (Rust Reference items/use-declarations,
    "use Visibility").
    """
    token: Token
    path: tuple[Token, ...]
    alias: Token | None
    documentation: tuple[Documentation, ...]
    source_span: tuple[int, int]
    public: bool = False
    # A terminal `self` inside braces imports its parent in the TYPE
    # namespace only. Keep the actual token for diagnostics and provenance.
    group_self: Token | None = None
    # A star is a weak binding set, NOT a binding named after its module.
    glob: Token | None = None

    @property
    def binding(self):
        return None if self.glob is not None else (self.alias if self.alias is not None else self.path[-1])


@dataclass
class ConstItem:
    """A module-scope `const NAME: Type = expr;` item (Rust Reference
    items/constant-items). Each use denotes the evaluated value itself; the
    item has no address or storage."""
    token: Token
    ty: object
    expression: Expr
    public: object = False
    documentation: tuple[Documentation, ...] = ()
    item_identity: object = None
    value: object = None
    evaluated: bool = False

    @property
    def declaration_name(self):
        return self.item_identity.binding_key if self.item_identity is not None else self.token.text


@dataclass
class StaticItem:
    """A module-scope `static [mut] NAME: Type = expr;` (Rust Reference
    items/static-items): one place in memory, unlike a const."""
    token: Token
    ty: object
    expression: Expr
    mutable: bool = False
    public: object = False
    documentation: tuple[Documentation, ...] = ()
    item_identity: object = None
    value: object = None
    evaluated: bool = False

    @property
    def declaration_name(self):
        return self.item_identity.binding_key if self.item_identity is not None else self.token.text


@dataclass
class ModuleBody:
    functions: list[Function]
    records: list[Record]
    enums: list[Enumeration]
    implementations: list[Implementation]
    traits: list[Trait]
    modules: list[Module]
    documentation: tuple[Documentation, ...]
    crate_aliases: list[CrateSelfAlias | ExternalCrateAlias] = field(default_factory=list)
    crate_policy: CratePolicy = field(default_factory=CratePolicy)
    conditional_items: tuple = ()
    uses: list[UseDeclaration] = field(default_factory=list)
    consts: list[ConstItem] = field(default_factory=list)
    statics: list[StaticItem] = field(default_factory=list)
    inner_lints: tuple = ()


@dataclass
class Pattern:
    kind: str
    token: Token
    value: object = None
    children: list[Pattern] = field(default_factory=list)
    ty: object = None
    binding: object = None
    variant: str | None = None
    # A struct-like variant pattern `V { a, b: p, .. }`: written field tokens
    # and the rest flag, until checking converts it to positional children.
    named_fields: object = None
    named: bool = False


_TYPES = {"i32", "i64", "u32", "u64", "isize", "usize", "bool", "()"}
# Rust Reference expressions.html#expression-precedence: unlike C, `&`, `^`
# and `|` bind tighter than comparisons, and shifts sit between them and `+`.
_PRECEDENCE = {"=": 1, "+=": 1, "-=": 1, "*=": 1, "/=": 1, "%=": 1, "&=": 1, "|=": 1, "^=": 1,
               "<<=": 1, ">>=": 1, "||": 2, "&&": 3,
               "==": 4, "!=": 4, "<": 4, "<=": 4, ">": 4, ">=": 4, "|": 5, "^": 6, "&": 7,
               "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10, "as": 11}
_COMPARISONS = {"==", "!=", "<", "<=", ">", ">="}
DELIMITERS_CLOSE = {"(": ")", "[": "]", "{": "}"}
# Macros core/std define that are not expanded by the owned parser yet.
# (Those std_macros.py expands are absent: where they are unavailable, as in
# a no_std crate's `vec!`, rustc's `cannot find macro` is the right error.)
STANDARD_MACROS = frozenset({
    "print", "eprint", "dbg", "include", "include_str", "include_bytes", "line", "column", "file",
    "module_path", "thread_local", "const_format_args"})
# The element a destructuring `for` binds before its pattern: not a Rust
# identifier (no `.`), so no source name can refer to or shadow it.
FOR_ELEMENT = "for.element"
# Pattern kinds irrefutable whenever their parts are, for every type they
# check against (a reference pattern has the one constructor `&`).
IRREFUTABLE_PATTERNS = frozenset({"tuple", "reference", "binding", "wildcard", "unit"})


def _append_metadata(records, item):
    """Allocate a module buffer only on its first record."""
    if isinstance(records, tuple):
        records = list(records)
    records.append(item)
    return records


class Parser:
    # Built-in derives and core's macros (env!, option_env!, matches!) come
    # from core; lang-item context inspection (a crate defining core items
    # itself) turns them off.
    core_prelude = True
    _inactive_cfg_statement = False

    def __init__(self, source: str, *, source_path=None, edition=2021, rustc_check=None,
                 configuration=None, environment=None, external_crate_names=()):
        self.external_crate_names = frozenset(external_crate_names)
        if type(edition) is not int or edition not in {2015, 2018, 2021, 2024}:
            raise RustError('Rust parser crate policy requires an explicit recognized edition')
        if configuration is not None:
            from .configuration import OwnedRustConfiguration
            if type(configuration) is not OwnedRustConfiguration or configuration.edition != edition:
                raise RustError('Rust parser configuration must be an OwnedRustConfiguration for this edition')
            if rustc_check is not None:
                raise RustError('an owned cfg configuration and a CheckedRustSource cannot both '
                                'select cfg; the checked command fixes its own configuration')
        self._configuration = configuration
        if environment is not None:
            from .builtin_macros import CompileEnvironment
            if type(environment) is not CompileEnvironment:
                raise RustError('Rust parser environment must be a CompileEnvironment')
        # Explicit env!/option_env! input, and every built-in expansion made.
        self.environment = environment
        self.macro_expansions = []
        self._macro_scope = ()
        self.source = source
        self.crate_policy = CratePolicy(edition)
        self.crate_aliases = []
        self.uses = []
        self.consts = []
        self.statics = []
        # Every parsed `pub(...)`, shared with inline child-module parsers.
        self.visibility_restrictions = []
        self.line_offsets = [0]
        for index, char in enumerate(source):
            if char == "\n":
                self.line_offsets.append(index + 1)
        self.tokens = lex(source)
        if source_path is not None:
            self.tokens = [replace(token, source_path=source_path) for token in self.tokens]
        self.crate_documentation: tuple[Documentation, ...] = ()
        self.crate_lint_attributes: tuple | list = ()
        self.crate_cfg_attributes: tuple | list = ()
        self.crate_cfg_syntax: tuple | list = ()
        self.item_cfg_syntax: tuple | list = ()
        self.conditional_items: tuple | list = ()
        self._rustc_check = rustc_check
        self.crate_stability = None
        self.attribute_requirements = []
        self.pos = 0
        self.call_serial = 0
        self.records: list[Record] = []
        self.enums: list[Enumeration] = []
        self.implementations: list[Implementation] = []
        self.traits: list[Trait] = []
        self.type_argument_depth = 0
        self.last_split_shift = None  # (token position, `<<` token) most recently taken apart
        self.modules: list[Module] = []
        self.module_depth = 0
        # macro_rules! definitions in textual scope, and the crate's expansion
        # state (marks, depths and limits) shared with every child parser.
        self.macros = {}
        self.macro_state = {'count': 0, 'depths': {}, 'tokens': 0}

    @property
    def token(self) -> Token:
        return self.tokens[self.pos]

    def take(self) -> Token:
        token = self.token
        self.pos += 1
        return token

    def accept(self, text: str) -> bool:
        if self.token.text == text:
            self.take()
            return True
        return False

    def expect(self, text: str) -> Token:
        if self.token.text != text:
            raise self.token.error(f"expected {text!r}, found {self.token.text!r}")
        return self.take()

    def name(self) -> Token:
        if self.token.kind != "name" or self.token.text == "_":
            raise self.token.error("expected an identifier")
        return self.take()

    def union_item(self) -> bool:
        """rustc's is_union_item: the weak keyword `union` followed by a
        non-reserved identifier. Anywhere else `union` is an identifier."""
        following = self.tokens[self.pos + 1]
        return self.token.text == "union" and following.kind == "name" and following.text != "_"

    def type(self) -> object:
        token = self.take()
        text = token.text
        if text == "_":
            # Preserve the source placeholder, not a shared inference variable.
            # Only call-site/local normalization may mint a fresh variable for it.
            return text
        if text == "[":
            element = self.type()
            if self.accept("]"):
                return SliceType(element, token)
            self.expect(";")
            length = self.expression()
            self.expect("]")
            return FixedArrayType(element, ArrayLength(length))
        if text == "dyn":
            if self.crate_policy.edition < 2018:
                raise token.error("owned dyn Trait syntax currently requires edition 2018 or later")
            principal = self.type()
            if not isinstance(principal, str) or principal in {"()", "_", "Self"} or self.token.text == "+":
                raise token.error("trait objects require one local nongeneric principal trait; additional bounds are not implemented")
            return DynTrait(principal)
        if text == "&&":
            raise token.error("unit and nested references require additional reference layout/lifetime support")
        if text == "&":
            lifetime = self.take().text if self.token.kind == "lifetime" else None
            mutable = self.accept("mut")
            return SharedReference(self.type(), mutable, lifetime)
        if text == "(":
            if self.accept(")"):
                return "()"
            first = self.type()
            if self.accept(")"):
                return first
            self.expect(",")
            elements = [first]
            while not self.accept(")"):
                elements.append(self.type())
                if self.accept(")"):
                    break
                self.expect(",")
            return TupleType(tuple(elements))
        if text in _TYPES or text in {"Self", "self", "super", "crate"} or (token.kind == "name" and text != "_"):
            while self.accept("::"):
                segment = self.take()
                if segment.kind != "name" and segment.text != "super":
                    raise segment.error("expected a type path segment")
                text += "::" + segment.text
            if self.token.text in {"<", "<<"}:
                lifetimes = []
                arguments = self.type_arguments(lifetimes=lifetimes)
                return TypeApplication(text, arguments, tuple(lifetimes))
            return text
        if text == "<":
            return QualifiedType(*self.qualified_path())
        raise token.error(f"unsupported Rust type {text!r}; references and traits are not implemented")

    def qualified_path(self):
        """The rest of `<Owner as Trait<..>>::name`, after its `<`."""
        owner = self.type()
        self.expect("as")
        start = self.token
        trait = self.type()
        if not isinstance(trait, (str, TypeApplication)) or trait in {"()", "_"}:
            raise start.error("expected a trait path")
        if isinstance(trait, TypeApplication) and trait.lifetimes:
            raise start.error("lifetime arguments of traits are not implemented")
        self.expect(">")
        self.expect("::")
        return owner, trait, self.name().text

    def split_shift(self):
        """Take `<<` apart where a type's arguments start with `<T as Trait>`."""
        token = self.token
        if token.text == "<<":
            self.last_split_shift = self.pos, token
            start = token.source_start
            self.tokens[self.pos] = replace(token, text="<", column=token.column + 1,
                                            source_start=None if start is None else start + 1)
            return replace(token, text="<", source_end=None if start is None else start + 1)
        return self.expect("<")

    def generic_close(self) -> bool:
        # Rust punctuation is split only in a type-argument context. Keep the
        # remainder (including '=') with its own original source coordinate.
        token = self.token
        if token.text == ">":
            self.take()
            return True
        if token.text in {">>", ">=", ">>="}:
            self.tokens[self.pos] = replace(token, text=token.text[1:], column=token.column + 1,
                                            source_start=None if token.source_start is None else token.source_start + 1)
            return True
        return False

    def type_arguments(self, *, allow_empty=False, lifetimes=None) -> tuple[object, ...]:
        """Generic type arguments. With a `lifetimes` list, leading lifetime
        arguments (`'a`, `'_`, `'static`) are collected into it (Rust
        Reference paths.html#paths-in-expressions, GenericArgs)."""
        start = self.split_shift()
        self.type_argument_depth += 1
        if self.type_argument_depth > 16:
            raise start.error("generic argument nesting exceeds implementation limit (16)")
        arguments = []
        try:
            if self.generic_close():
                if allow_empty:
                    return ()
                raise start.error("empty/inferred generic arguments are not implemented; supply explicit types")
            while True:
                if self.token.kind == "lifetime":
                    lifetime = self.take()
                    if lifetimes is None:
                        raise lifetime.error("lifetime arguments in this generic argument list are not implemented")
                    if arguments:
                        raise lifetime.error("lifetime arguments must be provided before type arguments (rustc E0747)")
                    lifetimes.append(lifetime.text)
                else:
                    arguments.append(self.type())
                    if self.token.text == "=":
                        raise self.token.error("associated item constraints in this generic argument list are not implemented")
                if len(arguments) + (len(lifetimes) if lifetimes is not None else 0) > 16:
                    raise start.error("generic argument count exceeds implementation limit (16)")
                if self.generic_close():
                    return tuple(arguments)
                self.expect(",")
                if self.generic_close():
                    return tuple(arguments)
        finally:
            self.type_argument_depth -= 1

    def generic_parameters(self, *, allow_lifetimes=False, allow_bounds=False,
                           allow_outlives=False) -> tuple[Token, ...]:
        self.last_lifetime_parameters = []
        self.last_parameter_bounds = []
        self.last_outlives_bounds = []
        if not self.accept("<"):
            return ()
        if self.token.text == ">":
            raise self.token.error("empty generic parameter lists are not implemented")
        parameters = []
        while True:
            if self.token.text == "const":
                raise self.token.error("const generic parameters are not implemented")
            lifetime_parameter = self.token.kind == "lifetime"
            if lifetime_parameter:
                if not allow_lifetimes:
                    raise self.token.error("lifetime parameters on data declarations are not implemented")
                self.last_lifetime_parameters.append(self.take())
            else:
                parameters.append(self.name())
            if len(parameters) + len(self.last_lifetime_parameters) > 16:
                raise self.token.error("generic parameter count exceeds implementation limit (16)")
            if self.token.text == ":" and allow_bounds and not lifetime_parameter:
                self.take()
                self.last_parameter_bounds.append((parameters[-1], self.type_parameter_bounds({',', '>'})))
            if self.token.text == ":" and allow_outlives and not lifetime_parameter:
                self.take()
                lifetimes = self.outlives_bounds()
                if lifetimes:  # `T:` with no bounds constrains nothing
                    self.last_outlives_bounds.append((parameters[-1], lifetimes))
            if self.token.text in {":", "="}:
                raise self.token.error("generic bounds and default arguments require trait/constraint checking, which is not implemented")
            if self.accept(">"):
                break
            self.expect(",")
            if self.accept(">"):
                break
        return tuple(parameters)

    def outlives_bounds(self):
        """`T: 'a + 'static` on a struct or enum type parameter.

        Rust Reference items/generics.html and trait-bounds.html#lifetime-bounds:
        the bound only constrains regions. PCC keeps it for the matching actual
        rustc check, which proves it, and erases it; trait bounds on data
        declarations need trait solving and stay an explicit gap. An empty
        list (`T:`) and a trailing `+` are valid.
        """
        lifetimes = []
        while self.token.text not in {',', '>'}:
            if self.token.kind != 'lifetime':
                raise self.token.error('trait bounds on struct and enum type parameters require trait solving '
                                       'and well-formedness checking, which is not implemented')
            lifetime = self.take()
            if lifetime.text == "'_":
                raise lifetime.error("`'_` cannot be used in a bound (rustc E0637)")
            declared = {item.text for item in self.last_lifetime_parameters}
            if lifetime.text != "'static" and lifetime.text not in declared:
                raise lifetime.error(f"use of undeclared lifetime name `{lifetime.text}` (rustc E0261)")
            lifetimes.append(lifetime)
            if len(lifetimes) > 16:
                raise lifetime.error('type parameter bounds exceed implementation limit (16)')
            if not self.accept('+'):
                break
        return tuple(lifetimes)

    def type_parameter_bounds(self, terminators):
        bounds = []
        while self.token.text not in terminators:
            bound_token = self.token
            if self.token.kind == 'lifetime':
                raise self.token.error('lifetime bounds require lifetime solving, which is not implemented')
            if self.token.text == 'for':
                raise self.token.error('higher-ranked trait bounds are not implemented')
            if self.token.text == '(':
                raise self.token.error('parenthesized trait bounds are not implemented')
            if self.token.text == '~':
                raise self.token.error('const trait bounds are not implemented')
            relaxed = self.accept('?')
            path = self.take().text if self.token.text in {'crate', 'self', 'super'} else self.name().text
            while self.accept('::'):
                path += '::' + (self.take().text if self.token.text == 'super' else self.name().text)
            callable = None
            if self.token.text == '(':
                if path.rsplit('::', 1)[-1] not in CALLABLE_TRAITS:
                    raise self.token.error('parenthesized arguments are only Fn, FnMut and FnOnce trait sugar')
                if relaxed:
                    raise bound_token.error('only Sized bounds can be relaxed')
                callable = self.callable_signature()
            lifetimes, arguments, constraints = (), (), ()
            if self.token.text == '<':
                if callable is not None:
                    raise self.token.error('Fn-family sugar takes no further generic arguments')
                lifetimes, arguments, constraints = self.bound_arguments()
            bounds.append(TypeBound(bound_token, path, relaxed, callable, lifetimes, arguments, constraints))
            if len(bounds) > 16:
                raise bound_token.error('type parameter bounds exceed implementation limit (16)')
            if not self.accept('+'):
                break
        return tuple(bounds)

    def bound_arguments(self):
        """`<'a, T, Name = U>` of a trait bound: lifetimes, then types, then
        associated item constraints, each kept in source order."""
        start = self.expect('<')
        self.type_argument_depth += 1
        if self.type_argument_depth > 16:
            raise start.error('generic argument nesting exceeds implementation limit (16)')
        lifetimes, arguments, constraints = [], [], []
        try:
            if self.generic_close():
                return (), (), ()
            while True:
                if self.token.kind == 'lifetime':
                    if arguments or constraints:
                        raise self.token.error('lifetime arguments must be provided before type arguments (rustc E0747)')
                    lifetimes.append(self.take().text)
                elif self.token.kind == 'name' and self.tokens[self.pos + 1].text == '=':
                    name = self.take()
                    self.take()
                    constraints.append(AssociatedConstraint(name, self.type()))
                elif self.token.kind == 'name' and self.tokens[self.pos + 1].text == ':':
                    raise self.token.error('associated type bounds are not implemented')
                else:
                    if constraints:
                        raise self.token.error('generic arguments must come before associated item constraints')
                    arguments.append(self.type())
                if len(lifetimes) + len(arguments) + len(constraints) > 16:
                    raise start.error('generic argument count exceeds implementation limit (16)')
                if self.generic_close():
                    return tuple(lifetimes), tuple(arguments), tuple(constraints)
                self.expect(',')
                if self.generic_close():
                    return tuple(lifetimes), tuple(arguments), tuple(constraints)
        finally:
            self.type_argument_depth -= 1

    def closure_expression(self, token):
        """`move`? `|params|` (`-> T` block | expression), reference/expressions/closure-expr.html.

        The body extends as far as an ordinary expression. Parameter patterns
        are single (unparenthesized `|` cannot start an or-pattern here).
        """
        moves = token.text == "move"
        opener = self.take() if moves else token
        parameters = []
        if opener.text == "|":
            while not self.accept("|"):
                pattern = self.pattern(alternatives=False)
                annotation = self.type() if self.accept(":") else None
                parameters.append((pattern, annotation))
                if len(parameters) > 16:
                    raise pattern.token.error("closure parameter count exceeds implementation limit (16)")
                if self.token.text != "|":
                    self.expect(",")
        result = None
        if self.accept("->"):
            result = self.type()
            if self.token.text != "{":
                raise self.token.error("a closure with an explicit return type requires a block body")
            body = self.block()
        else:
            body = self.expression()
        return Expr("closure", opener, ClosureSignature(moves, tuple(parameters), result), [body])

    def callable_signature(self):
        self.expect('(')
        inputs = []
        while not self.accept(')'):
            inputs.append(self.type())
            if len(inputs) > 16:
                raise self.token.error('Fn-family parameter count exceeds implementation limit (16)')
            if self.token.text != ')':
                self.expect(',')
        return CallableSignature(tuple(inputs), self.type() if self.accept('->') else '()')

    def associated_const(self, *, declaration, documentation=()):
        self.expect("const")
        name = self.name()
        self.expect(":")
        ty = self.type()
        if ty != "usize":
            raise name.error("only associated types and associated constants of exact usize type are implemented")
        literal = None
        if not declaration:
            self.expect("=")
            literal = self.take()
            if literal.kind != "integer":
                raise literal.error("associated constant initializers other than an integer literal are not implemented")
        self.expect(";")
        return AssociatedConst(name, ty, literal, documentation)

    def associated_type(self, *, declaration, documentation=()):
        self.expect('type')
        name = self.name()
        if self.token.text == '<':
            raise self.token.error('generic associated types are not implemented')
        bounds = ()
        if self.accept(':'):
            if not declaration:
                raise name.error('bounds on a trait implementation associated type are not allowed')
            bounds = self.type_parameter_bounds({';', '=', 'where'})
        if self.token.text == 'where':
            raise self.token.error('associated type where constraints are not implemented')
        value = None
        if declaration:
            if self.token.text == '=':
                raise self.token.error('associated type defaults are not implemented')
        else:
            self.expect('=')
            value = self.type()
            if self.token.text == 'where':
                raise self.token.error('associated type where constraints are not implemented')
        self.expect(';')
        return AssociatedType(name, bounds, value, tuple(documentation))

    def function_where_clause(self, parameters, *, owner_parameters=None, declaration=False):
        declared = {parameter.text for parameter in parameters}
        owners = {parameter.text for parameter in owner_parameters or ()}
        # Required associated functions end in a semicolon; provided methods
        # continue into a body after the same parameter-only where clause.
        terminators = {'{', ';'} if declaration else {'{'}
        predicates = []
        self.last_self_bounds = []
        while self.token.text not in terminators:
            if self.token.kind == 'lifetime' or self.token.text == 'for':
                raise self.token.error('lifetime and higher-ranked where predicates are not implemented')
            if owner_parameters is not None and self.token.text == 'Self':
                if not declaration:
                    raise self.token.error('where Self predicates on implementation methods require concrete-owner obligations, which are not implemented')
                # A trait method's Self predicate; the trait owner checks it.
                subject = self.take()
                if self.token.text != ':':
                    raise self.token.error('where projections/equality predicates are not implemented; expected a parameter colon')
                self.take()
                self.last_self_bounds.extend(self.type_parameter_bounds({','} | terminators))
                if len(self.last_self_bounds) > 16:
                    raise subject.error('combined Self bounds exceed implementation limit (16)')
                if not self.accept(','):
                    break
                continue
            if self.token.kind != 'name' or self.token.text not in declared:
                raise self.token.error('where predicate subjects must be declared type parameters; concrete/compound predicates are not implemented')
            parameter = self.take()
            if self.token.text != ':':
                raise self.token.error('where projections/equality predicates are not implemented; expected a parameter colon')
            self.take()
            bounds = self.type_parameter_bounds({','} | terminators)
            if parameter.text in owners and any(bound.relaxed for bound in bounds):
                # The enclosing impl/data parameter already has its Sized
                # declaration. A method cannot retroactively relax it.
                raise parameter.error('relaxed bounds on enclosing impl parameters are not supported; declare relaxation at the parameter definition')
            predicates.append(WherePredicate(parameter, bounds))
            if len(predicates) > 64:
                raise parameter.error('where predicates exceed implementation limit (64)')
            if not self.accept(','):
                break
        return tuple(predicates)

    def expression_path(self, token: Token) -> tuple[object, str | None]:
        parts = [token.text]
        self.last_path_type_arguments = None
        while self.accept("::"):
            if self.token.text == "<":
                arguments = self.type_arguments(allow_empty=True)
                if not arguments and self.token.text != "(":
                    raise token.error("empty/inferred generic owner arguments are not implemented; use a direct function call or explicit owner types")
                owner = TypeApplication("::".join(parts), arguments)
                if not self.accept("::"):
                    if len(parts) == 1 or self.token.text == "{":
                        return owner, None
                    self.last_path_type_arguments = arguments
                    return "::".join(parts[:-1]), parts[-1]
                return owner, self.name().text
            segment = self.take()
            if segment.kind != "name" and segment.text != "super":
                raise segment.error("expected an expression path segment")
            parts.append(segment.text)
        if len(parts) == 1:
            return parts[0], None
        return "::".join(parts[:-1]), parts[-1]

    def documentation(self, *, inner=False, crate=False):
        result = []
        while True:
            token = self.token
            if token.kind in {"doc_inner", "doc_outer"}:
                actual_inner = token.kind == "doc_inner"
                if actual_inner != inner:
                    if inner:
                        break
                    raise token.error("inner documentation attribute is not allowed at this item position")
                self.take()
                syntax = "block" if self.source[token.source_start:token.source_start + 2] == "/*" else "line"
                result.append(Documentation(token, token.literal_value, inner, (token.source_start, token.source_end), syntax))
                continue
            if token.text != "#":
                break
            actual_inner = self.tokens[self.pos + 1].text == "!"
            if actual_inner != inner:
                if inner:
                    break
                raise token.error("inner attribute is not allowed at this item position")
            name_index = self.pos + (3 if inner else 2)
            if name_index >= len(self.tokens) or self.tokens[name_index - 1].text != "[" or self.tokens[name_index].text != "doc":
                break
            self.take()
            if inner:
                self.expect("!")
            self.expect("[")
            self.expect("doc")
            options, value = (), None
            if self.token.text == "(":
                from .attribute_metadata import meta_list, validate_doc_options
                options = meta_list(self)
                self.attribute_requirements.extend(validate_doc_options(options, crate=crate))
            elif self.accept("=") and self.token.kind == "string":
                value = self.take().literal_value
            else:
                raise token.error("documentation attributes require literal string payloads or structured doc options; macro expansion is not implemented")
            end = self.expect("]")
            start_offset = self.line_offsets[token.line - 1] + token.column - 1
            end_offset = self.line_offsets[end.line - 1] + end.column
            result.append(Documentation(token, value, inner, (start_offset, end_offset), "attribute", options))
        return tuple(result)

    def record(self, repr_c: bool, documentation=(), public=False, helpers=False) -> None:
        name = self.name()
        parameters = self.generic_parameters(allow_lifetimes=True, allow_outlives=True)
        lifetime_parameters = tuple(self.last_lifetime_parameters)
        outlives_bounds = tuple(self.last_outlives_bounds)
        if self.token.text == "where":
            raise self.token.error("generic where constraints and traits are not implemented")
        from .derives import helper_attributes
        fields, field_docs, field_public, retained = [], [], [], []
        tuple_fields = self.accept("(")
        unit_struct = not tuple_fields and self.accept(";")
        if tuple_fields:
            # TupleStruct: `struct S<..>(Vis? Type, ..) WhereClause? ;`. Field
            # names are the decimal indices that `s.0` uses.
            while not self.accept(")"):
                field_docs.append(self.documentation())
                retained.extend(helper_attributes(self, helpers))
                field_public.append(parse_visibility(self))
                start = self.token
                fields.append((replace(start, kind="integer", text=str(len(fields))), self.type()))
                if len(fields) > 64:
                    raise start.error("tuple struct field count exceeds implementation limit (64)")
                if self.accept(")"):
                    break
                self.expect(",")
            if self.token.text == "where":
                raise self.token.error("generic where constraints and traits are not implemented")
            self.expect(";")
        elif not unit_struct:
            self.expect("{")
        while not tuple_fields and not unit_struct and not self.accept("}"):
            field_docs.append(self.documentation())
            retained.extend(helper_attributes(self, helpers))
            field_public.append(parse_visibility(self))
            field = self.name()
            self.expect(":")
            fields.append((field, self.type()))
            if self.accept("}"):
                break
            self.expect(",")
        self.records.append(Record(name, fields, repr_c, parameters, documentation, tuple(field_docs), public,
                                   tuple(field_public), lifetime_parameters=lifetime_parameters,
                                   helper_attributes=tuple(retained), outlives_bounds=outlives_bounds,
                                   tuple_fields=tuple_fields, unit_struct=unit_struct))

    def module_body(self):
        # Reuse the exact token/source coordinate space. No slicing, rewriting,
        # or re-lexing an inline module; declaration collections remain separate.
        if self.module_depth >= 32:
            raise self.token.error("inline module nesting exceeds implementation limit (32)")
        child = object.__new__(type(self))
        child.__dict__ = self.__dict__.copy()
        child.module_depth += 1
        child._macro_scope = self._macro_scope + (self.pos,)
        child.macros = dict(self.macros)  # textual scope enters, never leaves, the module
        child.records, child.enums, child.implementations, child.traits = [], [], [], []
        child.modules, child.attribute_requirements, child.crate_aliases = [], [], []
        child.uses = []
        child.consts = []
        child.statics = []
        child.crate_stability = None
        child.crate_documentation = ()
        child.crate_lint_attributes = ()
        child.crate_cfg_attributes = ()
        child.crate_cfg_syntax = ()
        child.item_cfg_syntax = ()
        child.conditional_items = ()
        functions = child.parse(_module=True, _inline=True)
        self.pos = child.pos
        return ModuleBody(functions, child.records, child.enums, child.implementations,
                          child.traits, child.modules, child.crate_documentation,
                          child.crate_aliases, child.crate_policy, child.conditional_items,
                          uses=child.uses, consts=child.consts, statics=child.statics,
                          inner_lints=child.crate_lint_attributes)

    def const_item(self, public, documentation):
        """`const NAME: Type = Expression;` (Rust Reference items/constant-items)."""
        if self.token.text == '_':
            raise self.token.error('unnamed const items (`const _`) are not implemented')
        name = self.name()
        self.expect(':')
        ty = self.type()
        if not self.accept('='):
            raise self.token.error('a free const item requires an initializer expression')
        expression = self.expression()
        self.expect(';')
        self.consts.append(ConstItem(name, ty, expression, public, documentation))

    def use_declaration(self, token, public, documentation):
        """Retain bounded SimplePaths; resolution owns every actual binding.

        Rust Reference items/use-declarations.html: a grouped UseTree
        `prefix::{tree, ...}` (including an empty prefix, `use {a, b::c};`,
        nesting and a trailing comma) declares one binding per leaf, with the
        prefix and leaf paths concatenated, exactly as separate simple use
        declarations would. Every leaf keeps the declaration's `use` token,
        documentation and source span; resolution checks each one, used or
        not. A grouped `self` leaf binds only its parent type namespace.
        A terminal star retains its source module; absolute paths and empty groups remain gaps.
        A `pub use` re-export keeps `public`; resolution checks that every
        re-exported binding is itself public (rustc E0364/E0365).
        """
        from .attribute_metadata import offset
        if self.token.text == '::':
            raise self.token.error('absolute use paths are not implemented')
        leaves = []
        self.use_tree(token, (), leaves, 0)
        end = self.expect(';')
        span = (offset(self, token), offset(self, end) + 1)
        for path, alias, group_self, glob in leaves:
            self.uses.append(UseDeclaration(token, path, alias, documentation, span, public, group_self, glob))

    def use_tree(self, token, prefix, leaves, depth):
        if self.token.text == '*':
            self.use_glob(token, prefix, leaves)
            return
        if self.token.text == '{':
            self.use_group(token, prefix, leaves, depth)
            return
        group_self = None
        if (depth and self.token.text == 'self'
                and self.tokens[self.pos + 1].text in {',', '}', 'as'}):
            group_self = self.take()
            if not prefix or prefix[-1].kind != 'name':
                raise group_self.error('grouped self import needs a supported named parent path')
            if len(prefix) + 1 > 128:
                raise token.error('use path exceeds implementation limit (128 segments)')
            path = list(prefix)
        else:
            path = list(prefix)
            while True:
                if self.token.text in {'crate', 'self', 'super'}:
                    if path and not (self.token.text == 'super' and all(p.text == 'super' for p in path)):
                        raise self.token.error('nonleading self/crate/super use segments are not implemented')
                    path.append(self.take())
                else:
                    path.append(self.name())
                if len(path) > 128:
                    raise token.error('use path exceeds implementation limit (128 segments)')
                if not self.accept('::'):
                    break
                if self.token.text == '*':
                    self.use_glob(token, tuple(path), leaves)
                    return
                if self.token.text == '{':
                    self.use_group(token, tuple(path), leaves, depth)
                    return
        alias = None
        if self.accept('as'):
            if self.token.text == '_':
                raise self.token.error('anonymous use bindings are not implemented')
            alias = self.name()
        if path[-1].kind != 'name':
            raise path[-1].error('use paths naming a module qualifier alone are not implemented')
        if len(leaves) >= 4096:
            raise token.error('use declaration binding count exceeds implementation limit (4096)')
        leaves.append((tuple(path), alias, group_self, None))

    def use_glob(self, token, prefix, leaves):
        star = self.expect('*')
        if not prefix:
            raise star.error('a glob use needs a supported explicit module path')
        if len(prefix) + 1 > 128 or len(leaves) >= 4096:
            raise star.error('glob use exceeds path or binding implementation limit')
        if self.token.text not in {',', '}', ';'}:
            raise star.error('a glob use is terminal and cannot be renamed')
        leaves.append((tuple(prefix), None, None, star))

    def use_group(self, token, prefix, leaves, depth):
        opener = self.expect('{')
        if depth >= 32:
            raise opener.error('use tree nesting exceeds implementation limit (32)')
        if self.token.text == '}':
            raise opener.error('empty use groups require binding-free path resolution, which is not implemented')
        seen_direct_self = False
        while True:
            # The pinned reference frontend (rustc 1.91.1) forbids repeated
            # direct self imports even under different aliases (E0430).
            if self.token.text == 'self' and self.tokens[self.pos + 1].text in {',', '}', 'as'}:
                if seen_direct_self:
                    raise self.token.error('multiple direct self imports in one group are not implemented')
                seen_direct_self = True
            self.use_tree(token, prefix, leaves, depth + 1)
            if self.accept('}'):
                return
            self.expect(',')
            if self.accept('}'):
                return

    def extern_crate_item(self, token, start, public, documentation):
        """Parse the real extern-crate grammar, including inactive items."""
        from .attribute_metadata import offset
        crate = self.take() if self.token.text == 'self' else self.name()
        alias = None
        if self.accept('as'):
            alias = self.take() if self.token.text == '_' else self.name()
        end = self.expect(';')
        return ExternCrateItem(token, crate, alias, public, documentation,
                               (offset(self, start), offset(self, end) + 1))

    def register_extern_crate(self, item):
        # Inactive dependency declarations never enter this semantic owner.
        # A real external name must be present in the selected source graph.
        # System library names are not supplied by arbitrary callers.
        if item.crate.text != 'self':
            if item.crate.text not in self.external_crate_names:
                raise item.crate.error('external crate dependency loading is not implemented without a supplied owned source dependency')
            binding = item.alias or item.crate
            if binding.text == '_':
                raise binding.error('anonymous crate aliases are not implemented')
            self.crate_aliases.append(ExternalCrateAlias(binding, item.crate.text, item.public,
                                                         item.documentation))
            return
        if item.alias is None:
            raise item.crate.error("expected 'as' for an explicit crate-self alias")
        if item.alias.text == '_':
            raise item.alias.error('anonymous crate aliases are not implemented')
        self.crate_aliases.append(CrateSelfAlias(item.alias, item.public, item.documentation))

    def parse(self, *, _module=False, _inline=False) -> list[Function]:
        # Each module owns its buffers. Publish immutable metadata once,
        # including partial syntax when a later item raises a diagnostic.
        try:
            return self._parse_items(_module, _inline)
        finally:
            if self.crate_lint_attributes:
                self.crate_lint_attributes = tuple(self.crate_lint_attributes)
            if self.crate_cfg_syntax:
                self.crate_cfg_syntax = tuple(self.crate_cfg_syntax)
            if self.crate_cfg_attributes:
                self.crate_cfg_attributes = tuple(self.crate_cfg_attributes)
            if self.item_cfg_syntax:
                self.item_cfg_syntax = tuple(self.item_cfg_syntax)
            if self.conditional_items:
                self.conditional_items = tuple(self.conditional_items)

    def _parse_items(self, _module, _inline) -> list[Function]:
        functions: list[Function] = []
        first_expansion = len(self.macro_expansions)
        crate_docs = []
        while True:
            crate_docs.extend(self.documentation(inner=True, crate=not _module))
            if self.token.text != "#" or self.tokens[self.pos + 1].text != "!":
                break
            start = self.take(); self.expect("!"); self.expect("[")
            attribute = self.take()
            if _module and attribute.text not in {'allow', 'warn', 'deny', 'forbid'}:
                raise attribute.error("semantic inner module attributes require module context; this form is not implemented")
            if attribute.text in {'allow', 'warn', 'deny', 'forbid'}:
                from .attribute_metadata import crate_lint_attribute
                lint = crate_lint_attribute(self, attribute, start)
                self.crate_lint_attributes = _append_metadata(self.crate_lint_attributes, lint)
                self.crate_documentation = tuple(crate_docs)
                if lint.builtin_lints:
                    self.require_checked_crate_lint(lint)
                continue
            if attribute.text == 'cfg_attr':
                from .configuration import crate_cfg_attribute, apply_crate_cfg
                syntax = crate_cfg_attribute(self, attribute, start)
                self.crate_cfg_syntax = _append_metadata(self.crate_cfg_syntax, syntax)
                self.crate_documentation = tuple(crate_docs)
                context = self.cfg_configuration(attribute, 'cfg_attr')
                self.crate_policy, configured = apply_crate_cfg(syntax, context, self.crate_policy)
                self.crate_cfg_attributes = _append_metadata(self.crate_cfg_attributes, configured)
                continue
            if attribute.text == "stable":
                from .attribute_metadata import stable_metadata
                if self.crate_stability is not None:
                    raise attribute.error("multiple stability levels on the same crate")
                self.crate_stability = stable_metadata(self, attribute, start)
                self.attribute_requirements.append((attribute, "staged_api"))
                continue
            if attribute.text == "no_core":
                self.crate_documentation = tuple(crate_docs)
                self.expect("]")
                self.crate_policy = self.crate_policy.with_no_core(attribute)
                self.validate_crate_policy()
                continue
            if self.compiler_context_attribute(attribute, start):
                continue
            if attribute.text != "no_std":
                self.crate_documentation = tuple(crate_docs)
                raise attribute.error(f"unsupported semantic crate attribute {attribute.text!r}; no attribute is silently ignored")
            self.expect("]")
            self.crate_policy = self.crate_policy.with_no_std(attribute)
        self.crate_documentation = tuple(crate_docs)
        self.validate_attribute_context()
        pending_cfg = None
        while self.token.kind != "eof" and not (_inline and self.token.text == "}"):
            self.finish_configured_item(pending_cfg, functions)
            pending_cfg = None
            item_start = self.pos
            cfg_attributes = []
            item_snapshot = self.item_snapshot(functions)
            try:
                repr_c = no_mangle = False
                module_path = None
                enum_repr = None
                language_item = None
                non_exhaustive = None
                docs = []
                inline_attributes = []
                derives = []
                helpers = []
                while True:
                    docs.extend(self.documentation())
                    if not self.accept("#"):
                        break
                    attribute_start = self.tokens[self.pos - 1]
                    self.expect("[")
                    attribute = self.take()
                    if attribute.text == 'inline':
                        from .inline_attributes import inline_attribute
                        inline_attributes.append(inline_attribute(self, attribute, attribute_start))
                        continue
                    if attribute.text == 'non_exhaustive':
                        if non_exhaustive is not None:
                            raise attribute.error("repeated non_exhaustive attributes are not implemented")
                        if self.token.text != ']':
                            raise attribute.error("non_exhaustive requires the bare attribute form in this implementation")
                        from .attribute_metadata import offset
                        end = self.expect(']')
                        non_exhaustive = NonExhaustiveAttribute(
                            attribute, (offset(self, attribute_start), offset(self, end) + 1))
                        continue
                    if attribute.text == 'cfg':
                        from .configuration import item_cfg_attribute, ConfiguredItemAttribute
                        syntax = item_cfg_attribute(self, attribute, attribute_start)
                        self.item_cfg_syntax = _append_metadata(self.item_cfg_syntax, syntax)
                        context = self.cfg_configuration(attribute, 'cfg')
                        cfg_attributes.append(ConfiguredItemAttribute(syntax, context, context.predicate(syntax.predicate)))
                        continue
                    if attribute.text == "lang":
                        if language_item is not None:
                            raise attribute.error("multiple lang attributes on one item are not implemented")
                        language_item = self.language_item_attribute(attribute)
                    elif attribute.text == "path" and module_path is None:
                        self.expect("=")
                        literal = self.take()
                        if literal.kind != "string":
                            raise literal.error("module path requires a literal string; macro paths are not implemented")
                        module_path = literal.literal_value
                    elif attribute.text == "repr" and not repr_c and enum_repr is None:
                        self.expect("(")
                        representation = self.take()
                        if representation.text == "C":
                            repr_c = True
                        elif representation.text in {"i32", "i64", "u32", "u64"}:
                            enum_repr = representation.text
                        else:
                            raise representation.error("unsupported representation; enum repr supports i32/i64/u32/u64")
                        self.expect(")")
                    elif attribute.text == "no_mangle" and not no_mangle:
                        no_mangle = True
                    elif attribute.text == "derive" and not self.core_prelude:
                        raise attribute.error("unsupported Rust attribute in this context: built-in derives expand to "
                                              "impls of core traits, which this context does not model")
                    elif attribute.text == "derive":
                        from .derives import derive_attribute
                        derives.extend(derive_attribute(self, attribute, attribute_start))
                        continue
                    else:
                        from .derives import has_procedural_derive, helper_attribute
                        if has_procedural_derive(derives):
                            helpers.append(helper_attribute(self, attribute))
                            continue
                        raise attribute.error("unsupported Rust attribute; only repr(C) records and no_mangle functions are admitted")
                    self.expect("]")
                if docs and self.token.kind == "eof":
                    raise docs[-1].token.error("outer documentation attribute has no following item")
                # Taken before the visibility, so a disabled item's `pub(in ..)`
                # restriction is rolled back with everything else it declared.
                cfg_snapshot = self.item_snapshot(functions) if cfg_attributes else None
                public = parse_visibility(self)
                from .inline_attributes import require_function_target
                require_function_target(self, inline_attributes)
                if non_exhaustive is not None and self.token.text != "enum":
                    raise non_exhaustive.token.error(
                        "non_exhaustive is implemented only for enum declarations; other targets remain unsupported")
                if derives and self.token.text not in {"struct", "enum", "union"}:
                    raise derives[0].token.error("`derive` may only be applied to `struct`s, `enum`s and `union`s (rustc E0774)")
                if cfg_attributes and not (self.token.text == 'extern' and self.tokens[self.pos + 1].text == 'crate'):
                    # Any other item is parsed in full (rustc strips only parsed
                    # items), then kept or rolled back when the next item starts.
                    pending_cfg = (tuple(cfg_attributes), item_start, cfg_snapshot)
                if language_item is not None and self.token.text != "trait":
                    raise language_item.token.error("language item requires a trait target")
                if self.accept("mod"):
                    if repr_c or enum_repr or no_mangle:
                        raise self.token.error("representation/no_mangle attributes do not apply to modules")
                    name = self.name()
                    if self.accept(";"):
                        body = None
                    else:
                        if module_path is not None:
                            raise name.error("path attributes on inline modules are not implemented")
                        self.expect("{")
                        body = self.module_body()
                    self.modules.append(Module(name, public, tuple(docs), module_path, body,
                                               macros=dict(self.macros) if body is None else None))
                    continue
                if module_path is not None:
                    raise self.token.error("path attribute is implemented only for outlined modules")
                if self.accept('use'):
                    use_token = self.tokens[self.pos - 1]
                    if repr_c or enum_repr or no_mangle:
                        raise use_token.error('representation/no_mangle attributes do not apply to use declarations')
                    self.use_declaration(use_token, public, tuple(docs))
                    continue
                const_fn = None
                if self.token.text == 'const' and self.tokens[self.pos + 1].text not in {'fn', 'unsafe', 'extern', 'async'}:
                    const_token = self.take()
                    if repr_c or enum_repr or no_mangle or inline_attributes or language_item is not None:
                        raise const_token.error('representation/no_mangle/inline/lang attributes do not apply to const items')
                    self.const_item(public, tuple(docs))
                    continue
                if self.token.text == 'static':
                    static_token = self.take()
                    if repr_c or enum_repr or no_mangle or inline_attributes or language_item is not None:
                        raise static_token.error('representation/no_mangle/inline/lang attributes on static items are not implemented')
                    mutable = self.accept('mut')
                    name = self.name()
                    self.expect(':')
                    ty = self.type()
                    self.expect('=')
                    expression = self.expression()
                    self.expect(';')
                    self.statics.append(StaticItem(name, ty, expression, mutable, public, tuple(docs)))
                    continue
                if self.token.text == 'const':
                    # `const fn` / `const unsafe fn` / `const extern "C" fn`
                    # (Rust Reference items/functions.html#const-functions).
                    const_fn = self.take()
                    if self.token.text == 'async':
                        raise self.token.error('async functions are not implemented')
                if self.accept("trait"):
                    if repr_c or enum_repr or no_mangle:
                        raise self.token.error("attributes on traits are not implemented")
                    name = self.name()
                    parameters = self.generic_parameters(allow_lifetimes=True, allow_bounds=language_item is None)
                    parameter_bounds = tuple(self.last_parameter_bounds)
                    if language_item is not None and (parameters or self.last_lifetime_parameters):
                        raise language_item.token.error("language item trait requires exactly zero generic parameters")
                    if self.last_lifetime_parameters:
                        raise self.last_lifetime_parameters[0].error("lifetime parameters on traits are not implemented")
                    supertraits = []
                    if self.accept(":"):
                        while self.token.text != "{":
                            bound = self.token
                            if bound.kind == "lifetime" or bound.text in {"?", "for", "~"}:
                                raise bound.error("lifetime, relaxed, higher-ranked and const supertraits are not implemented")
                            name_path = self.type()
                            if not isinstance(name_path, str):
                                raise bound.error("generic supertraits are not implemented")
                            supertraits.append((bound, name_path))
                            if len(supertraits) > 128:
                                raise bound.error("supertrait list exceeds implementation limit (128)")
                            if not self.accept("+"):
                                break
                    where_predicates = ()
                    if language_item is None and self.accept("where"):
                        where_predicates = self.function_where_clause(parameters, owner_parameters=(), declaration=True)
                        for bound in self.last_self_bounds:  # `where Self: Super` declares a supertrait.
                            if bound.relaxed or bound.generic or bound.callable is not None:
                                raise bound.token.error("generic, relaxed and callable supertraits are not implemented")
                            supertraits.append((bound.token, bound.path))
                    self.expect("{")
                    trait = Trait(name, documentation=tuple(docs), public=public,
                                  language_item=language_item, type_parameters=parameters,
                                  supertraits=tuple(supertraits), parameter_bounds=parameter_bounds,
                                  where_predicates=where_predicates)
                    while not self.accept("}"):
                        from .inline_attributes import function_attributes
                        method_docs, method_inline = function_attributes(self)
                        require_function_target(self, method_inline)
                        if self.token.text == 'type':
                            if language_item is not None:
                                raise self.token.error('associated types on inspected language-item traits are not implemented')
                            trait.associated_types.append(self.associated_type(
                                declaration=True, documentation=method_docs))
                            continue
                        if self.token.text == "const":
                            if language_item is not None:
                                raise self.token.error("associated constants on inspected language-item traits are not implemented")
                            trait.associated_consts.append(self.associated_const(
                                declaration=True, documentation=method_docs))
                            continue
                        if self.token.text != "fn":
                            raise self.token.error("only safe required or default trait methods and associated types are implemented; associated constants and unsafe methods are not implemented")
                        trait.methods.append(self.function("Rust", False, False, False,
                            declaration=True, implementation=Implementation(name, "Self", trait=name.text),
                            trait_declaration=True, documentation=method_docs, inline_attributes=method_inline))
                    self.traits.append(trait)
                    continue
                if self.accept("impl"):
                    if public or repr_c or enum_repr or no_mangle:
                        raise self.token.error("visibility and attributes on impl blocks are not implemented")
                    token = self.tokens[self.pos - 1]
                    parameters = self.generic_parameters(allow_lifetimes=True, allow_bounds=True)
                    parameter_bounds = tuple(self.last_parameter_bounds)
                    lifetime_parameters = tuple(self.last_lifetime_parameters)
                    owner = self.type()
                    trait_name = None
                    if self.accept("for"):
                        trait_name, owner = owner, self.type()
                    where_predicates = ()
                    if self.token.text == "where":
                        self.take()
                        where_predicates = self.function_where_clause(parameters, owner_parameters=())
                    self.expect("{")
                    docs.extend(self.documentation(inner=True))
                    implementation = Implementation(token, owner, parameters, trait_name, tuple(docs),
                                                    parameter_bounds, where_predicates,
                                                    lifetime_parameters=lifetime_parameters)
                    self.implementations.append(implementation)
                    associated_types, associated_consts = [], []
                    while not self.accept("}"):
                        method_start = self.pos
                        method_cfg, method_lints = (), ()
                        if trait_name is None:
                            method_docs, method_inline, method_cfg = self.inherent_method_attributes()
                        else:
                            method_docs, method_inline, method_lints = self.trait_impl_method_attributes()
                        method_snapshot = self.item_snapshot(functions) if method_cfg else None
                        visible = parse_visibility(self)
                        require_function_target(self, method_inline)
                        if method_lints and self.token.text != 'fn':
                            raise method_lints[0].token.error('tool lint attributes here require a trait implementation method')
                        const_method = None
                        if self.token.text == 'const' and self.tokens[self.pos + 1].text in {'fn', 'unsafe', 'extern'}:
                            const_method = self.take()
                            if trait_name is not None:
                                raise const_method.error('functions in trait impls cannot be declared const (rustc E0379)')
                        elif self.token.text == 'const':
                            if trait_name is None or visible:
                                raise self.token.error('inherent or visible associated constants in impls are not implemented')
                            associated_consts.append(self.associated_const(
                                declaration=False, documentation=method_docs))
                            continue
                        unsafe = self.accept("unsafe")
                        if trait_name is not None and (visible or unsafe):
                            raise self.token.error("trait impl methods must be safe and have no visibility qualifier in this slice")
                        if self.token.text == 'type':
                            if trait_name is None:
                                raise self.token.error('inherent associated types are not implemented')
                            associated_types.append(self.associated_type(
                                declaration=False, documentation=method_docs))
                            continue
                        if trait_name is not None and self.token.text != "fn":
                            raise self.token.error("trait associated constants are not implemented")
                        functions.append(self.function("Rust", visible, False, unsafe,
                            implementation=implementation, documentation=method_docs,
                            inline_attributes=method_inline))
                        functions[-1].const_fn = const_method is not None
                        functions[-1].tool_lint_attributes = method_lints
                        # Parse the entire existing method grammar first. A
                        # disabled method must not reach name/sema/IR owners,
                        # but cfg does not waive unsupported or malformed syntax.
                        if method_cfg:
                            self.finish_configured_item((method_cfg, method_start, method_snapshot), functions)
                    if associated_types or associated_consts:
                        original = implementation
                        implementation = replace(original, associated_types=tuple(associated_types),
                                                 associated_consts=tuple(associated_consts))
                        self.implementations[-1] = implementation
                        for function in functions:
                            if function.implementation is original:
                                function.implementation = implementation
                    continue
                if self.accept("enum"):
                    if repr_c or no_mangle:
                        raise self.token.error("enum repr(C) and no_mangle are not supported")
                    from .derives import has_procedural_derive
                    self.enumeration(enum_repr, tuple(docs), public=public, helpers=has_procedural_derive(derives))
                    self.enums[-1].derives = tuple(derives)
                    self.enums[-1].helper_attributes = tuple(helpers) + self.enums[-1].helper_attributes
                    self.enums[-1].non_exhaustive = non_exhaustive
                    continue
                if enum_repr is not None:
                    raise self.token.error("integer repr applies only to an enum")
                if self.accept("struct"):
                    if no_mangle:
                        raise self.token.error("no_mangle is supported only on extern C function definitions")
                    from .derives import has_procedural_derive
                    self.record(repr_c, tuple(docs), public=public, helpers=has_procedural_derive(derives))
                    self.records[-1].derives = tuple(derives)
                    self.records[-1].helper_attributes = tuple(helpers) + self.records[-1].helper_attributes
                    continue
                if repr_c:
                    raise self.token.error("repr(C) applies only to a struct")
                if self.token.kind == "name" and self.tokens[self.pos + 1].text == "!":
                    if docs or derives or public or cfg_attributes or inline_attributes:
                        raise self.token.error("attributes, documentation and visibility on macro items "
                                               "are not implemented")
                    if self.item_macro():
                        continue
                if self.union_item():
                    raise self.token.error("union items require untagged overlapping field layout and "
                                           "unsafe field reads, which are not implemented")
                if self.token.text == "type":
                    raise self.token.error("type alias items are not implemented")
                unsafe = self.accept("unsafe")
                abi = "Rust"
                if self.accept("extern"):
                    extern_token = self.tokens[self.pos - 1]
                    if self.accept("crate"):
                        if const_fn is not None:
                            raise const_fn.error("expected `fn` after `const extern`")
                        if unsafe or no_mangle or repr_c or enum_repr is not None or language_item is not None:
                            raise self.token.error("attributes/unsafe on crate aliases are not implemented")
                        item = self.extern_crate_item(extern_token, self.tokens[item_start], public, tuple(docs))
                        if cfg_attributes:
                            from .configuration import ConfiguredItem
                            configured = ConfiguredItem(tuple(cfg_attributes), item,
                                                        tuple(self.tokens[item_start:self.pos]), item.source_span)
                            self.conditional_items = _append_metadata(self.conditional_items, configured)
                            if not configured.enabled:
                                del self.visibility_restrictions[cfg_snapshot[-1]:]
                                continue
                        self.register_extern_crate(item)
                        continue
                    if self.token.kind == "string":
                        token = self.take()
                        if token.literal_value == "C-unwind":
                            raise token.error("C-unwind requires owned cross-language unwinding, which is not implemented")
                        if token.literal_value != "C":
                            raise token.error('only the non-unwinding extern "C" ABI is supported')
                    abi = "C"
                    if self.accept("{"):
                        if const_fn is not None:
                            raise const_fn.error("an extern block cannot be `const`")
                        if no_mangle or public or docs:
                            raise self.token.error("attributes and visibility on extern blocks are not supported")
                        while not self.accept("}"):
                            from .inline_attributes import function_attributes
                            declaration_docs, declaration_inline = function_attributes(self)
                            visible = parse_visibility(self)
                            require_function_target(self, declaration_inline)
                            functions.append(self.function("C", visible, False, True, declaration=True,
                                documentation=declaration_docs, inline_attributes=declaration_inline))
                        continue
                functions.append(self.function(abi, public, no_mangle, unsafe, documentation=tuple(docs),
                                               inline_attributes=tuple(inline_attributes)))
                functions[-1].const_fn = const_fn is not None
            except RustError as error:
                # rustc strips a disabled item before resolving or expanding
                # anything in it; it only has to be valid syntax, which the
                # required rustc check (or its attestation) guarantees. When
                # PCC's own parse of such an item reaches an unimplemented
                # form, skip it by delimiter structure instead.
                if not any(not attribute.enabled for attribute in cfg_attributes):
                    raise
                pending_cfg = None
                self.skip_disabled_item(item_start, tuple(cfg_attributes), item_snapshot, functions, error)
        self.finish_configured_item(pending_cfg, functions)
        if _inline:
            self.expect("}")
        self.validate_attribute_context()
        if not _module and not (self.modules or self.crate_aliases or self.uses):
            # A single-module crate: every restriction is owned by the root.
            # Module crates validate each one against its owner in resolution.
            for restriction in self.visibility_restrictions:
                restriction_components(restriction, (), self.crate_policy.edition)
        if self.uses and len(self.macro_expansions) != first_expansion:
            from .print_macros import require_unshadowed_output
            require_unshadowed_output(self, first_expansion)
        return functions

    def validate_crate_policy(self):
        self.crate_policy.require_owned_lang_item_context()

    def inherent_method_attributes(self):
        """Interleave cfg with the existing docs/inline inherent-method grammar.

        Associated type/const and trait-item cfg remain outside this owner.
        Preserve the original attribute tokens and require the same owned or
        source/options-bound checked configuration as ordinary items.
        """
        from .inline_attributes import function_attributes
        from .configuration import item_cfg_attribute, ConfiguredItemAttribute
        docs, hints, cfg = [], [], []
        while True:
            method_docs, method_hints = function_attributes(self)
            docs.extend(method_docs)
            hints.extend(method_hints)
            position = self.pos
            if not (self.token.text == '#' and self.tokens[position + 1].text == '['
                    and self.tokens[position + 2].text == 'cfg'):
                return tuple(docs), tuple(hints), tuple(cfg)
            start = self.take()
            self.expect('[')
            token = self.take()
            syntax = item_cfg_attribute(self, token, start)
            self.item_cfg_syntax = _append_metadata(self.item_cfg_syntax, syntax)
            context = self.cfg_configuration(token, 'cfg')
            cfg.append(ConfiguredItemAttribute(syntax, context, context.predicate(syntax.predicate)))

    def trait_impl_method_attributes(self):
        """Retain finite tool-scoped lint words alongside docs and inline hints.

        The registered tools' lints are not run by rustc during ordinary
        compilation. No builtin lint, cfg, arbitrary attribute or tool execution
        is authorized by this metadata.
        """
        from .inline_attributes import function_attributes
        from .attribute_metadata import scoped_tool_lint_attribute
        docs, hints, lints = [], [], []
        while True:
            method_docs, method_hints = function_attributes(self)
            docs.extend(method_docs)
            hints.extend(method_hints)
            position = self.pos
            if not (self.token.text == '#' and self.tokens[position + 1].text == '['
                    and self.tokens[position + 2].text in {'allow', 'warn', 'deny', 'forbid'}):
                return tuple(docs), tuple(hints), tuple(lints)
            start = self.take()
            self.expect('[')
            token = self.take()
            lints.append(scoped_tool_lint_attribute(self, token, start))

    def cfg_configuration(self, attribute, kind):
        """The one cfg owner of this parse: owned, or an actual checked command."""
        if self._configuration is not None:
            return self._configuration
        from .external_check import CheckedRustSource
        if type(self._rustc_check) is not CheckedRustSource:
            raise attribute.error(f'{kind} requires an actual source/options-bound CheckedRustSource configuration')
        return self._rustc_check.configuration(self.source, edition=self.crate_policy.edition)

    # Every parser collection one module item can extend. A disabled item is
    # parsed like any other, then each collection is cut back to its length
    # before the item, so nothing it declared reaches names, files or IR.
    _ITEM_COLLECTIONS = ('records', 'enums', 'implementations', 'traits', 'modules', 'uses', 'consts', 'statics',
                         'crate_aliases', 'attribute_requirements', 'visibility_restrictions',
                         'macro_expansions')

    # Items whose syntax ends with a braced body (or `;` when bodiless); the
    # others end only at a top-level `;`, even when they contain braces.
    _BRACED_ITEMS = frozenset({'fn', 'struct', 'enum', 'union', 'trait', 'impl', 'mod', 'macro_rules'})
    _SEMICOLON_ITEMS = frozenset({'use', 'const', 'static', 'type'})

    def skip_token_tree(self):
        opener = self.take()
        closers = {'(': ')', '[': ']', '{': '}'}
        stack = [closers[opener.text]]
        while stack:
            token = self.take()
            if token.kind == 'eof':
                raise opener.error(f'unclosed delimiter {opener.text!r}')
            if token.kind == 'punct' and token.text in closers:
                stack.append(closers[token.text])
            elif token.kind == 'punct' and token.text in {')', ']', '}'}:
                if token.text != stack.pop():
                    raise token.error(f'mismatched closing delimiter {token.text!r}')

    def skip_disabled_item(self, start, attributes, snapshot, functions, error):
        """Skip one cfg-disabled item by token-tree structure and record it."""
        from .attribute_metadata import offset
        from .configuration import ConfiguredItem
        del functions[snapshot[0]:]
        for name, length in zip(self._ITEM_COLLECTIONS, snapshot[1:]):
            del getattr(self, name)[length:]
        self.pos = start
        while True:
            if self.token.kind == 'doc_outer':
                self.take()
            elif self.token.text == '#' and self.tokens[self.pos + 1].text == '[':
                self.take()
                self.skip_token_tree()
            else:
                break
        kind = None
        while True:
            token = self.token
            if token.kind == 'eof':
                raise error
            if kind is None and token.text in self._BRACED_ITEMS | self._SEMICOLON_ITEMS | {'extern'}:
                following = self.tokens[self.pos + 1]
                if token.text == 'const' and following.text in {'fn', 'unsafe', 'async', 'extern'}:
                    kind = 'fn'
                elif token.text == 'extern':
                    kind = 'use' if following.text == 'crate' else 'fn'
                else:
                    kind = token.text
            if token.text == ';':
                self.take()
                break
            if token.text in {'(', '[', '{'}:
                braced = token.text == '{' and kind not in self._SEMICOLON_ITEMS
                self.skip_token_tree()
                if braced:
                    break
                continue
            self.take()
        first, last = self.tokens[start], self.tokens[self.pos - 1]
        end = last.source_end if last.source_end is not None else offset(self, last) + len(last.text)
        configured = ConfiguredItem(
            attributes, (), tuple(self.tokens[start:self.pos]), (offset(self, first), end),
        )
        self.conditional_items = _append_metadata(self.conditional_items, configured)

    def item_snapshot(self, functions):
        return (len(functions),) + tuple(len(getattr(self, name)) for name in self._ITEM_COLLECTIONS)

    def finish_configured_item(self, pending, functions):
        if pending is None:
            return
        from .attribute_metadata import offset
        from .configuration import ConfiguredItem
        attributes, start, snapshot = pending
        declared = [functions[snapshot[0]:]] + [
            getattr(self, name)[length:] for name, length in zip(self._ITEM_COLLECTIONS, snapshot[1:])]
        first, last = self.tokens[start], self.tokens[self.pos - 1]
        end = last.source_end if last.source_end is not None else offset(self, last) + len(last.text)
        configured = ConfiguredItem(attributes, tuple(item for group in declared for item in group),
                                    tuple(self.tokens[start:self.pos]), (offset(self, first), end))
        self.conditional_items = _append_metadata(self.conditional_items, configured)
        if not configured.enabled:
            del functions[snapshot[0]:]
            for name, length in zip(self._ITEM_COLLECTIONS, snapshot[1:]):
                del getattr(self, name)[length:]

    def require_checked_crate_lint(self, attribute):
        # Without an actual check, the owned missing_docs lint
        # (pcc/frontends/rust/missing_docs.py) decides the crate's lint level
        # once the whole crate is parsed. A supplied check of the exact
        # source owns all lint-level effects and must still match it.
        from .external_check import CheckedRustSource
        checked = self._rustc_check
        if checked is None:
            return
        if type(checked) is not CheckedRustSource:
            raise attribute.token.error('missing_docs lint semantics require an actual source/options-bound CheckedRustSource; owned Rust lint checking is not implemented')
        record = checked.provenance
        try:
            checked.validate(self.source, target_triple=record.target_triple,
                             overflow_checks=record.overflow_checks,
                             edition=self.crate_policy.edition)
        except RustError as error:
            raise attribute.token.error(str(error)) from error

    def compiler_context_attribute(self, attribute, start):
        return False

    def language_item_attribute(self, attribute):
        raise attribute.error("unsupported Rust attribute; language items require an owned compiler context")

    def validate_attribute_context(self):
        # Retained metadata is not permission to discard staging/feature rules.
        # No public override exists for unowned feature/lang/no_core semantics.
        if self.attribute_requirements:
            token, feature = self.attribute_requirements[0]
            raise token.error(f"attribute metadata requires {feature} compiler context; this context is not implemented")

    def function(self, abi, public, no_mangle, unsafe, declaration=False,
                 implementation=None, trait_declaration=False, documentation=(),
                 inline_attributes=()) -> Function:
        self.expect("fn")
        name = self.name()
        # Bound spelling belongs to the function/method suffix. StaticTraits
        # separately validates the canonical contract of required/impl methods;
        # an impl prefix still has its own implicit Sized obligations.
        parameters = self.generic_parameters(allow_lifetimes=True, allow_bounds=True)
        parameter_bounds = tuple(self.last_parameter_bounds)
        lifetime_parameters = tuple(self.last_lifetime_parameters)
        if implementation is not None:
            # Keep one declaration-bound parameter vector for the shared
            # function registry, with a fixed impl prefix and a method suffix.
            parameters = implementation.type_parameters + parameters
        if parameters and (abi != "Rust" or no_mangle or declaration and not trait_declaration):
            raise name.error("generic function foreign/export ABI is not implemented")
        self.expect("(")
        params = []
        receiver = False
        explicit_receiver = False
        if not self.accept(")"):
            while True:
                mutable = self.accept("mut")
                if self.token.text == "&":
                    ampersand = self.take()
                    if mutable:
                        raise ampersand.error("mut must follow & in a reference receiver")
                    lifetime = self.take().text if self.token.kind == "lifetime" else None
                    reference_mutable = self.accept("mut")
                    param = self.expect("self")
                    if implementation is None or params:
                        raise param.error("self receiver must be the first parameter of an inherent method")
                    if self.token.text == ":":
                        raise self.token.error("explicit receiver types are not implemented")
                    params.append((param, SharedReference("Self", reference_mutable, lifetime), False))
                    receiver = True
                    if self.accept(")"):
                        break
                    self.expect(",")
                    if self.accept(")"):
                        break
                    continue
                if self.token.text == "self":
                    param = self.take()
                    if implementation is None or params:
                        raise param.error("self receiver must be the first parameter of an inherent method")
                    explicit_receiver = self.accept(":")
                    receiver_type = self.type() if explicit_receiver else "Self"
                    if receiver_type != "Self" and not (isinstance(receiver_type, SharedReference) and receiver_type.referent == "Self"):
                        raise param.error("arbitrary explicit receiver types are not implemented")
                    params.append((param, receiver_type, mutable))
                    receiver = True
                    if self.accept(")"):
                        break
                    self.expect(",")
                    if self.accept(")"):
                        break
                    continue
                if declaration and not trait_declaration and mutable:
                    raise self.token.error("extern declarations cannot contain parameter patterns")
                param = self.name()
                self.expect(":")
                params.append((param, self.type(), mutable))
                if self.accept(")"):
                    break
                self.expect(",")
                if self.accept(")"):
                    break
        result = self.type() if self.accept("->") else "()"
        where_token, where_predicates, self_bounds = None, (), ()
        if self.token.text == "where":
            where_token = self.take()
            if abi != 'Rust' or no_mangle or declaration and not trait_declaration:
                raise where_token.error('where constraints are implemented only on Rust functions and method type parameters')
            # Owner predicates constrain this method, not the whole impl.
            # Keep their subjects in the existing fixed-prefix/suffix vector;
            # GenericFunctions checks both before requesting an instance.
            where_predicates = self.function_where_clause(parameters,
                owner_parameters=implementation.type_parameters if implementation is not None else None,
                declaration=trait_declaration)
            self_bounds = tuple(self.last_self_bounds)
        if declaration and not (trait_declaration and self.token.text == "{"):
            self.expect(";")
            body = None
        else:
            body = self.block(function_inner_docs=True)
            documentation += self.last_function_documentation
        return Function(name, params, result, body, abi, public, no_mangle, unsafe,
                        type_parameters=parameters, implementation=implementation, receiver=receiver,
                        lifetime_parameters=lifetime_parameters, explicit_receiver=explicit_receiver, documentation=documentation,
                        parameter_bounds=parameter_bounds,
                        where_token=where_token, where_predicates=where_predicates,
                        self_bounds=self_bounds, inline_attributes=inline_attributes)

    def local_cfg_start(self):
        return (self.token.text == '#' and self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].text == '[' and self.tokens[self.pos + 2].text == 'cfg')

    def local_cfg_statement(self):
        """Stable outer cfg on a direct if/if-let or a semicolon-terminated macro.

        Parse the body even when removed, but do not expand macros, resolve
        names, or give its call IDs or type-token mutations to the live parser.
        Rust's configure-before-expansion ordering is in rustc_expand's
        config.rs / expand.rs; required operand positions are not this owner.
        """
        from .attribute_metadata import offset
        from .configuration import ConfiguredBlockStatement, item_cfg_attribute
        attributes = []
        while self.local_cfg_start():
            start = self.take()
            self.expect('[')
            attributes.append(item_cfg_attribute(self, self.take(), start))
        target = self.token
        is_if = target.text == 'if'
        is_macro = target.kind == 'name' and self.tokens[self.pos + 1].text == '!'
        if not (is_if or is_macro):
            raise target.error('unsupported local statement attribute target: cfg currently applies '
                               'only to a direct if or a semicolon-terminated macro statement')
        context = self._configuration
        if context is None:
            raise attributes[0].token.error('local statement cfg requires an explicit OwnedRustConfiguration; '
                                             'a checked command or the host is not this owner')
        enabled = not self._inactive_cfg_statement
        decisions = []
        for attribute in attributes:
            decision = context.predicate(attribute.predicate) if enabled else None
            decisions.append(decision)
            enabled = decision is True
        reader = self
        if not enabled and not self._inactive_cfg_statement:
            reader = object.__new__(type(self))
            reader.__dict__ = self.__dict__.copy()
            reader.tokens = _InactiveStatementTokens(self.tokens)
            reader.macro_expansions = []
            reader._inactive_cfg_statement = True
        head = reader.take()
        expr = reader.if_expression(head) if is_if else reader.expression_macro(head)
        if is_if and reader.token.text == '.':
            raise reader.token.error('local cfg on a postfix expression is not supported; '
                                     'the conditional statement must be a direct if')
        semi = reader.accept(';')
        if is_macro and not semi:
            raise reader.token.error("a cfg macro statement requires its own ';'")
        last = reader.tokens[reader.pos - 1]
        self.pos = reader.pos
        span = (attributes[0].source_span[0], offset(reader, last) + len(last.text))
        info = ConfiguredBlockStatement(tuple(attributes), context, tuple(decisions),
                                        'if' if is_if else 'macro', span)
        return expr if enabled else None, semi, info

    def block(self, *, function_inner_docs=False) -> Expr:
        # A macro_rules! definition in a block is in scope until its end.
        outer_macros = self.macros
        self.macros = dict(outer_macros)
        try:
            return self.block_body(function_inner_docs=function_inner_docs)
        finally:
            self.macros = outer_macros

    def block_body(self, *, function_inner_docs=False) -> Expr:
        token = self.expect("{")
        inner_docs = self.documentation(inner=True) if function_inner_docs else ()
        statements: list[Expr] = []
        tail = None
        conditionals = None
        last_can_be_tail = False
        while self.token.text != "}":
            if self.token.kind == "eof":
                raise self.token.error("unterminated block")
            if self.token.text == 'use':
                raise self.token.error('block-scoped use declarations require lexical item scopes, which are not implemented')
            if self.token.text in {'const', 'static'}:
                raise self.token.error('block-scoped const/static items and inline const blocks require lexical item scopes, which are not implemented')
            if self.accept(";"):
                last_can_be_tail = False  # An empty statement survives cfg.
                continue
            attributes = ()
            configured = self.token.text == '#' and self.local_cfg_start()
            if configured:
                expr, semi, info = self.local_cfg_statement()
                if conditionals is None:
                    conditionals = []
                conditionals.append(info)
                if expr is None:
                    continue
            elif self.token.text == '#':
                from .attribute_metadata import local_let_lints
                attributes = local_let_lints(self)
            last_can_be_tail = False
            if (not configured and self.token.kind == "name" and self.tokens[self.pos + 1].text == "!"
                    and self.statement_macro()):
                continue
            if not configured and self.accept("let"):
                mutable = self.accept("mut")
                if self.token.text == "[":
                    raise self.token.error("array destructuring patterns are not implemented")
                if self.token.text in {"(", "&", "&&"}:
                    # `let (a, mut b) = init;` / `let &x = r;` (Rust Reference
                    # statements.html#let-statements): an irrefutable pattern,
                    # checked and bound like a match arm.
                    if mutable:
                        raise self.token.error("`mut` must be attached to each individual binding")
                    pattern = self.pattern(alternatives=False)
                    annotation = self.type() if self.accept(":") else None
                    kind, binding, value = "pattern_let", pattern.token, (pattern, annotation)
                else:
                    wildcard = self.token.text == "_"
                    if (self.token.text in {"Self", "self", "super", "crate"} or self.token.kind == "name"
                            and self.tokens[self.pos + 1].text in {"::", "(", "{"}):
                        raise self.token.error("struct, tuple struct and enum variant patterns in let statements "
                                               "are not implemented")
                    binding = self.take() if wildcard else self.name()
                    if wildcard and mutable:
                        raise binding.error("wildcard let patterns cannot be mutable")
                    annotation = self.type() if self.accept(":") else None
                    kind, value = ("wildcard_let" if wildcard else "let"), (annotation, mutable)
                self.expect("=")
                init = self.expression()
                if self.token.text == "else":
                    raise self.token.error("let-else statements are not implemented")
                end = self.expect(";")
                if attributes:
                    from .attribute_metadata import offset
                    span = (attributes[0].source_span[0], offset(self, end) + 1)
                    node = AttributedLet(kind, binding, value, [init],
                                         lint_attributes=attributes, source_span=span)
                else:
                    node = Expr(kind, binding, value, [init])
                statements.append(node)
                continue
            if not configured:
                expr = self.expression(complete_block=True)
                semi = self.accept(';')
            if semi:
                statements.append(Expr("discard", expr.token, children=[expr]))
            elif self.token.text == "}":
                tail = expr
                break
            elif expr.kind in {"if", "if_let", "block", "while", "while_let", "for", "for_range", "for_range_inclusive", "loop", "unsafe", "match"}:
                statements.append(Expr("statement", expr.token, children=[expr]))
                last_can_be_tail = True
            else:
                raise self.token.error("expected ';' or end of block")
        self.expect("}")
        # rustc lowers the last remaining semicolon-free expression to the
        # block value *after* cfg removal. An explicit ';' stays a discard.
        if tail is None and last_can_be_tail:
            tail, = statements.pop().children
        if function_inner_docs:
            self.last_function_documentation = inner_docs
        children = statements + ([tail] if tail else [])
        if conditionals is not None:
            return ConfiguredBlock('block', token, len(statements), children,
                                   conditional_statements=tuple(conditionals))
        return Expr("block", token, len(statements), children)

    def for_body(self, destructure) -> Expr:
        """The loop body; with a destructuring pattern, `{ let PAT = element; body }`."""
        body = self.block()
        if destructure is None:
            return body
        element = Expr("name", replace(destructure.token, text=FOR_ELEMENT), FOR_ELEMENT)
        bind = Expr("pattern_let", destructure.token, (destructure, None), [element])
        return Expr("block", body.token, 1, [bind, body])

    def if_expression(self, token: Token) -> Expr:
        pattern = None
        if self.accept("let"):
            pattern = self.pattern()
            self.expect("=")
        condition = self.expression(allow_struct=False)
        if pattern is not None and (
                condition.kind == "assign"
                or condition.kind == "binary" and condition.value in {"&&", "||"}):
            raise condition.token.error(
                "if let condition chains and ungrouped assignment scrutinees are not implemented; "
                "group a boolean or assignment scrutinee explicitly")
        children = [condition, self.block()]
        if self.accept("else"):
            # An else-if is an IfExpression, not a fresh postfix expression.
            # Trailing indexing/field/call syntax belongs to the complete
            # outer chain in value context (or to its statement boundary).
            children.append(self.if_expression(self.take()) if self.token.text == "if" else self.block())
        return Expr("if_let" if pattern is not None else "if", token,
                    value=pattern, children=children)

    def item_macro(self):
        """A `macro_rules!` definition or an invocation in item position (its
        expansion is parsed as items in place). False for other macros."""
        from .macro_rules import define, expand, splice
        if self.token.text == "macro_rules":
            define(self)
            return True
        if self.token.text not in self.macros:
            self.unknown_macro(self.token)
        start, name = self.pos, self.take()
        braced = self.tokens[self.pos + 1].text == "{"
        tokens = expand(self, name)
        if not braced:
            self.expect(";")  # an item invocation in () or [] ends with `;`
        splice(self, start, tokens)
        return True

    def statement_macro(self):
        """A `macro_rules!` definition or an invocation in statement position
        whose expansion is parsed as statements in place (it ends the
        statement); False when the invocation is an expression's start."""
        from .macro_rules import closing, define, expand, splice
        if self.token.text == "macro_rules":
            define(self)
            return True
        if self.token.text not in self.macros:
            return False
        opener = self.pos + 2
        if self.tokens[opener].text not in "([{":
            return False
        after = self.tokens[closing(self.tokens, opener) + 1].text
        if self.tokens[opener].text != "{" and after not in {";", "}"}:
            return False
        start, name = self.pos, self.take()
        splice(self, start, expand(self, name))
        return True

    def unknown_macro(self, token):
        if token.text in STANDARD_MACROS:
            raise token.error(f"the standard macro `{token.text}!` is not implemented")
        raise token.error(f"cannot find macro `{token.text}` in this scope")

    def text_macro(self, token):
        """`stringify!` and `concat!` (core), evaluated to string literals."""
        from .macro_rules import closing
        self.expect("!")
        opener = self.token
        if opener.text not in "([{":
            raise opener.error(f"expected a delimited input after `{token.text}!`")
        end = closing(self.tokens, self.pos)
        if token.text == "stringify":
            inner = self.tokens[self.pos + 1:end]
            self.pos = end + 1
            if len(inner) > 1:
                raise token.error("stringify! of several tokens requires rustc's token pretty-printing, "
                                  "which is not implemented")
            return Expr("string", token, inner[0].text if inner else "")
        self.take()
        parts = []
        while self.pos < end:
            argument = self.expression()
            while argument.kind == "group":
                argument = argument.children[0]
            if argument.kind == "string":
                parts.append(argument.value)
            elif argument.kind == "bool":
                parts.append("true" if argument.value else "false")
            elif argument.kind == "integer" and str(argument.value).isdecimal():
                parts.append(str(int(argument.value)))
            else:
                raise argument.token.error("concat! arguments other than string, bool and unsuffixed decimal "
                                           "integer literals are not implemented")
            if self.pos < end:
                self.expect(",")
        self.expect(DELIMITERS_CLOSE[opener.text])
        return Expr("string", token, "".join(parts))

    def expression_macro(self, token):
        if self._inactive_cfg_statement:
            self.expect('!')
            if self.token.text not in {'(', '[', '{'}:
                raise self.token.error('expected a delimited macro input')
            self.skip_token_tree()
            return Expr('unexpanded_cfg_macro', token)
        if token.text in self.macros:
            # A macro_rules! in textual scope shadows the core/std prelude macros.
            from .macro_rules import expand, splice
            start = self.pos - 1
            tokens = expand(self, token)
            # An expression position sees the expansion as one expression.
            splice(self, start, [Token("(", "punct", token.line, token.column, source_path=token.source_path),
                                 *tokens,
                                 Token(")", "punct", token.line, token.column, source_path=token.source_path)])
            return self.expression(14)
        if self.core_prelude and token.text in {'env', 'option_env', 'matches'}:
            from .builtin_macros import expand_expression_macro, expand_matches
            return expand_matches(self, token) if token.text == 'matches' else expand_expression_macro(self, token)
        if (self.core_prelude and self.crate_policy.implicit_library_import == 'std'
                and token.text in {'println', 'eprintln'}):
            from .print_macros import expand_std_output
            return expand_std_output(self, token)
        from .std_macros import expand as expand_standard, expands
        if expands(self, token.text):
            return expand_standard(self, token)
        if self.core_prelude and token.text in {"stringify", "concat"}:
            return self.text_macro(token)
        self.unknown_macro(token)

    def get_argument(self) -> Expr:
        """Keep the optional bounds separate until the receiver type is known."""
        start = None if self.token.text in {"..", "..="} else self.expression(range_start=True)
        if self.token.text not in {"..", "..="}:
            return start
        operator = self.take()
        inclusive = operator.text == "..="
        end = self.expression() if inclusive or self.token.text not in {")", ","} else None
        return Expr("range_argument", operator, (start is not None, end is not None, inclusive),
                    [bound for bound in (start, end) if bound is not None])

    def expression(self, minimum: int = 1, allow_struct: bool = True, *, complete_block: bool = False,
                   range_start: bool = False) -> Expr:
        """One expression; `range_start` lets the caller read a `..` after it."""
        token = self.take()
        text = token.text
        if token.kind in {"doc_inner", "doc_outer"}:
            raise token.error("documentation attributes on statements and nested block expressions are not implemented")
        if token.kind in {"integer", "byte"}:
            expr = integer_expression(token)
        elif token.kind == "float":
            if text.endswith("f32"):
                raise token.error("f32 literals are not implemented")
            digits = text.removesuffix("f64").replace("_", "")
            try:
                number = float(digits)
            except ValueError:
                raise token.error("invalid floating-point literal")
            if not number < float("inf"):
                raise token.error("floating-point literal out of range for f64")
            expr = Expr("float", token, number)
        elif text in {"..", "..="}:
            raise token.error(_RANGE_GAP)
        elif token.kind == "character":
            expr = Expr("character", token, ord(token.literal_value))
        elif token.kind == "string":
            # A string literal is a `&'static str` value (see types.STATIC_STR).
            expr = Expr("string", token, token.literal_value)
        elif text in {"true", "false"}:
            expr = Expr("bool", token, text == "true")
        elif text == "[":
            if self.accept("]"):
                expr = Expr("array", token, children=[])
            else:
                first = self.expression()
                if self.accept(";"):
                    length = self.expression()
                    self.expect("]")
                    expr = Expr("array_repeat", token, ArrayLength(length), [first])
                else:
                    items = [first]
                    while self.accept(",") and self.token.text != "]":
                        items.append(self.expression())
                    self.expect("]")
                    expr = Expr("array", token, children=items)
        elif text == "(":
            if self.accept(")"):
                expr = Expr("unit", token)
            else:
                first = self.expression()
                if self.accept(","):
                    elements = [first]
                    while not self.accept(")"):
                        elements.append(self.expression())
                        if self.accept(")"):
                            break
                        self.expect(",")
                    expr = Expr("tuple", token, children=elements)
                else:
                    self.expect(")")
                    expr = Expr("group", token, children=[first])
        elif text == "{":
            self.pos -= 1
            expr = self.block()
        elif text == "unsafe":
            expr = Expr("unsafe", token, children=[self.block()])
        elif text == "if":
            expr = self.if_expression(token)
        elif text == "while":
            if self.accept("let"):
                pattern = self.pattern()
                self.expect("=")
                condition = self.expression(allow_struct=False)
                if condition.kind == "binary" and condition.value in {"&&", "||"}:
                    raise condition.token.error("while let condition chains are not implemented; group a boolean scrutinee explicitly")
                expr = Expr("while_let", token, pattern, [condition, self.block()])
            else:
                condition = self.expression(allow_struct=False)
                expr = Expr("while", token, children=[condition, self.block()])
        elif text == "loop":
            expr = Expr("loop", token, children=[self.block()])
        elif text == "for":
            pattern = self.pattern()
            destructure = None
            if pattern.kind not in {"binding", "wildcard"}:
                # `for PAT in src { body }` binds each element to PAT
                # (Rust Reference expressions/loop-expr.html#iterator-loops):
                # the element is bound to FOR_ELEMENT, which no source can
                # name, then destructured like `let PAT = element;` around
                # the body. Only patterns that are irrefutable for every type
                # they check against are admitted, as for `let`.
                pending = [pattern]
                while pending:
                    item = pending.pop()
                    if item.kind not in IRREFUTABLE_PATTERNS:
                        raise item.token.error("for patterns other than tuple, reference, binding and wildcard "
                                               "patterns require irrefutability checking, which is not implemented")
                    pending.extend(item.children)
                destructure = pattern
                pattern = Pattern("binding", replace(pattern.token, text=FOR_ELEMENT), False)
            self.expect("in")
            source = self.expression(allow_struct=False, range_start=True)
            if self.token.text in {"..", "..="}:
                # Rust Reference range expressions: `start..end` / `start..=end`.
                # Both bounds are evaluated once, start first, before the loop.
                operator = self.take()
                if self.token.text == "{":
                    raise operator.error("unbounded range iteration (RangeFrom) is not implemented")
                end = self.expression(allow_struct=False)
                kind = "for_range_inclusive" if operator.text == "..=" else "for_range"
                expr = Expr(kind, operator, pattern, [source, end, self.for_body(destructure)])
            else:
                expr = Expr("for", token, pattern, [source, self.for_body(destructure)])
        elif text == "match":
            scrutinee = self.expression(allow_struct=False)
            self.expect("{")
            patterns, arms = [], []
            while not self.accept("}"):
                patterns.append(self.pattern())
                # Rust Reference match-expr.html#match-guards: `pattern if
                # guard => arm`. The guarded arm wraps (guard, arm) so that
                # traversals see the guard where it is evaluated.
                guard_token = self.token
                guard = self.expression() if self.accept("if") else None
                self.expect("=>")
                arm = self.expression(complete_block=True)
                arms.append(arm if guard is None else Expr("match_guard", guard_token, children=[guard, arm]))
                if self.accept("}"):
                    break
                if not self.accept(",") and arm.kind not in {"if", "if_let", "block", "while", "while_let", "for", "for_range", "for_range_inclusive", "loop", "unsafe", "match"}:
                    raise self.token.error("expected ',' between match arms")
            expr = Expr("match", token, patterns, [scrutinee] + arms)
        elif text in {"return", "break", "continue"}:
            children = []
            if self.token.text not in {";", "}", ")", ","}:
                if text != "return":
                    raise token.error("break values and loop labels are not implemented")
                children.append(self.expression())
            expr = Expr(text, token, children=children)
        elif text in {"-", "!"}:
            expr = Expr("unary", token, text, [self.expression(12, allow_struct=allow_struct)])
        elif text == "~":
            raise token.error("`~` cannot be used as a unary operator; `!` is bitwise not")
        elif text in {"&", "*"}:
            mutable = text == "&" and self.accept("mut")
            expr = Expr("borrow" if text == "&" else "deref", token, mutable,
                        children=[self.expression(12, allow_struct=allow_struct)])
        elif text == "<":
            expr = Expr("trait_path", token, self.qualified_path())
        elif text in {"|", "||"} or (text == "move" and self.token.text in {"|", "||"}):
            expr = self.closure_expression(token)
        elif token.kind == "name" and self.token.text == "!":
            expr = self.expression_macro(token)
        elif (token.kind == "name" and text != "_") or text in {"self", "Self", "super", "crate"}:
            owner, variant = self.expression_path(token)
            if variant is not None:
                if self.last_path_type_arguments is not None and self.token.text != "(":
                    raise token.error("generic associated items require a direct call; stored function values are not implemented")
                expr = Expr("variant", token, (owner, variant),
                            type_arguments=self.last_path_type_arguments)
            else:
                expr = Expr("name", token, owner)
        else:
            if text in (";", ",", ")", "]", "}", "") or text in _OPERATORS:
                raise token.error(f"expected an expression, found {text!r}")
            raise token.error(f"unsupported expression {text!r}; borrowing, heap, macros and panic are not implemented")
        while True:
            # Statement/arm grammar gives a complete ExpressionWithBlock
            # priority over an ambiguous call/index/infix continuation. Dot
            # access cannot begin a new expression and remains a continuation.
            # Grouped expressions and initializer/operand value contexts do
            # not have this restriction. Keep else-if under the same context.
            if (complete_block and expr.kind in {"if", "if_let", "block", "while", "while_let", "for", "for_range", "for_range_inclusive", "loop", "unsafe", "match"}
                    and self.token.text != "."):
                break
            if self.token.text == "::" and expr.kind in {"field", "variant", "trait_path"}:
                separator = self.take()
                if expr.kind == "field" and expr.token.kind != "name":
                    raise separator.error("tuple fields do not have generic method arguments")
                if expr.type_arguments is not None or self.token.text != "<":
                    raise separator.error("expected one method type-argument list")
                expr.type_arguments = self.type_arguments(allow_empty=True)
                if self.token.text != "(":
                    raise separator.error("generic associated items require a direct call; stored function values are not implemented")
                continue
            if self.token.text == "{" and expr.kind in {"name", "variant"} and allow_struct:
                self.take()
                fields, values = [], []
                while not self.accept("}"):
                    field = self.name()
                    fields.append(field)
                    values.append(self.expression() if self.accept(":") else Expr("name", field, field.text))
                    if self.accept("}"):
                        break
                    self.expect(",")
                path = expr.value
                if expr.kind == "variant":
                    owner, member = path
                    if not isinstance(owner, str):
                        raise expr.token.error("named-field associated constructors are not implemented")
                    path = owner + "::" + member
                expr = Expr("construct", expr.token, fields, values, binding=path)
                continue
            if self.token.text == "[":
                index_token = self.take()
                index = self.expression()
                self.expect("]")
                expr = Expr("index", index_token, children=[expr, index])
                continue
            if self.token.text == "?":
                # The question-mark operator is postfix and binds like field,
                # call and index continuations, before any unary operator.
                expr = Expr("try", self.take(), children=[expr])
                continue
            if self.token.text == ".":
                self.take()
                field = self.take()
                if field.kind != "name" and not (field.kind == "integer" and field.text.isdecimal() and field.text == str(int(field.text))):
                    raise field.error("expected a named field or unsuffixed decimal tuple index")
                expr = Expr("field", field, field.text, [expr])
                continue
            if self.token.text == "(" and minimum <= 13:
                self.take()
                args: list[Expr] = []
                if not self.accept(")"):
                    while True:
                        if expr.kind == "field" and expr.value == "get":
                            args.append(self.get_argument())
                        else:
                            args.append(self.expression())
                        if self.accept(")"):
                            break
                        self.expect(",")
                        if self.accept(")"):
                            break
                self.call_serial += 1
                expr = Expr("call", expr.token, children=[expr] + args, source_call_id=self.call_serial)
                continue
            op = self.token.text
            level = _PRECEDENCE.get(op, 0)
            if level < minimum:
                break
            operator = self.take()
            if op == "as":
                self.last_split_shift = None
                try:
                    target = self.type()
                except RustError:
                    if self.last_split_shift is None:
                        raise
                    # rustc's parser reads `<<` after a cast type as generic
                    # arguments and rejects it; the operand needs parentheses.
                    position, shift = self.last_split_shift
                    raise shift.error(f"`<<` is interpreted as a start of generic arguments for "
                                      f"`{self.tokens[position - 1].text}`, not a shift") from None
                expr = Expr("cast", operator, target, [expr])
                continue
            if op in _COMPARISONS and expr.kind == "binary" and expr.value in _COMPARISONS:
                raise operator.error("comparison operators cannot be chained")
            right = self.expression(level if level == 1 else level + 1, allow_struct=allow_struct)
            expr = Expr("assign" if level == 1 else "binary", operator, op, [expr, right])
        if minimum == 1 and not range_start and self.token.text in {"..", "..="}:
            raise self.token.error(_RANGE_GAP)
        # A bare qualified trait path is an associated constant only after
        # concrete trait/owner/member resolution; semantic checking still
        # rejects stored method values and other unsupported projections.
        return expr

    def enumeration(self, representation, documentation=(), public=False, helpers=False) -> None:
        name = self.name()
        parameters = self.generic_parameters(allow_lifetimes=True, allow_outlives=True)
        lifetime_parameters = tuple(self.last_lifetime_parameters)
        outlives_bounds = tuple(self.last_outlives_bounds)
        if self.token.text == "where":
            raise self.token.error("generic where constraints and traits are not implemented")
        self.expect("{")
        from .derives import helper_attributes
        variants, payloads, variant_docs, payload_docs, retained = [], {}, [], {}, []
        named_payloads = {}
        while not self.accept("}"):
            variant_docs.append(self.documentation())
            retained.extend(helper_attributes(self, helpers))
            variant = self.name()
            if self.accept("("):
                fields, field_docs = [], []
                while not self.accept(")"):
                    field_docs.append(self.documentation())
                    retained.extend(helper_attributes(self, helpers))
                    fields.append(self.type())
                    if self.accept(")"):
                        break
                    self.expect(",")
                if not fields:
                    raise variant.error("empty tuple variants are not implemented; use a unit variant")
                payloads[variant.text] = tuple(fields)
                payload_docs[variant.text] = tuple(field_docs)
            if self.accept("{"):
                # A struct-like variant (Rust Reference items/enumerations):
                # stored positionally like a tuple payload, with its names.
                fields, field_docs, names = [], [], []
                while not self.accept("}"):
                    field_docs.append(self.documentation())
                    retained.extend(helper_attributes(self, helpers))
                    if self.token.text == "pub":
                        raise self.token.error("visibility qualifiers are not permitted on enum variant fields (rustc E0449)")
                    field_name = self.name()
                    if field_name.text in {item.text for item in names}:
                        raise field_name.error(f"field `{field_name.text}` is already declared (rustc E0124)")
                    self.expect(":")
                    names.append(field_name)
                    fields.append(self.type())
                    if self.accept("}"):
                        break
                    self.expect(",")
                if not fields:
                    raise variant.error("empty struct-like variants are not implemented; use a unit variant")
                payloads[variant.text] = tuple(fields)
                payload_docs[variant.text] = tuple(field_docs)
                named_payloads[variant.text] = tuple(names)
            value = self.expression() if self.accept("=") else None
            variants.append((variant, value))
            if self.accept("}"):
                break
            self.expect(",")
        if not variants:
            raise name.error("empty enums require uninhabited-type analysis, which is not implemented")
        if payloads and representation is None and any(value is not None for _, value in variants):
            raise name.error("explicit discriminants on an enum with payloads require an integer repr")
        self.enums.append(Enumeration(name, variants, representation, payloads=payloads, public=public,
                                      type_parameters=parameters, documentation=documentation,
                                      variant_documentation=tuple(variant_docs), payload_documentation=payload_docs,
                                      lifetime_parameters=lifetime_parameters, helper_attributes=tuple(retained),
                                      named_payloads=named_payloads, outlives_bounds=outlives_bounds))

    def pattern(self, *, alternatives=True) -> Pattern:
        if alternatives:
            self.accept("|")
        token = self.take()
        if token.text == "[":
            raise token.error("array destructuring patterns are not implemented")
        if token.text == "_":
            result = Pattern("wildcard", token)
        elif token.text == "(":
            if self.accept(")"):
                result = Pattern("unit", token)
            else:
                first = self.pattern()
                if self.accept(")"):
                    result = first
                else:
                    self.expect(",")
                    children = [first]
                    while not self.accept(")"):
                        children.append(self.pattern())
                        if self.accept(")"):
                            break
                        self.expect(",")
                    result = Pattern("tuple", token, children=children)
        elif token.kind in {"integer", "byte"} or token.text in {"-", "true", "false"}:
            self.pos -= 1
            # A literal pattern is not an arbitrary constant expression.
            if token.text == "-":
                self.take()
                literal = self.take()
                if literal.kind == "float":
                    raise literal.error(_FLOAT_GAP)
                if literal.kind != "integer":
                    raise literal.error("negative literal pattern requires an integer")
                value = Expr("unary", token, "-", [Expr("integer", literal, literal.text)])
            elif token.kind in {"integer", "byte"}:
                value = integer_expression(self.take())
            else:
                self.take()
                value = Expr("bool", token, token.text == "true")
            result = Pattern("literal", token, value)
        elif (token.kind == "name" or token.text in {"Self", "self", "super", "crate"}) and self.token.text == "::":
            owner, variant = self.expression_path(token)
            if self.last_path_type_arguments is not None:
                raise token.error("type arguments on enum variant pattern segments are not implemented; supply them on the enum owner")
            if variant is None:
                raise token.error("generic type path is not a value binding pattern")
            result = Pattern("variant", token, (owner, variant))
            if self.accept("{"):
                result.kind, result.named = "payload", True
                written, rest = [], False
                while not self.accept("}"):
                    if self.accept(".."):
                        rest = True
                        self.expect("}")
                        break
                    if self.token.text == "ref":
                        raise self.token.error("ref binding patterns are not implemented")
                    mutable = self.accept("mut")
                    field_name = self.name()
                    if mutable or not self.accept(":"):
                        result.children.append(Pattern("binding", field_name, mutable))
                    else:
                        result.children.append(self.pattern())
                    written.append(field_name)
                    if self.accept("}"):
                        break
                    self.expect(",")
                result.named_fields = (tuple(written), rest)
            elif self.accept("("):
                result.kind = "payload"
                while not self.accept(")"):
                    result.children.append(self.pattern())
                    if self.accept(")"):
                        break
                    self.expect(",")
        elif token.kind == "name" and self.token.text == "(":
            # An unqualified tuple-struct/variant pattern such as `Some(e)`.
            # Resolution of the single value-namespace segment is semantic.
            result = Pattern("payload", token, (None, token.text))
            self.take()
            while not self.accept(")"):
                result.children.append(self.pattern())
                if self.accept(")"):
                    break
                self.expect(",")
        elif token.kind == "name" or token.text == "mut":
            name = self.name() if token.text == "mut" else token
            if name.text == "_":
                raise name.error("mut wildcard is not a binding")
            result = Pattern("binding", name, token.text == "mut")
            if self.accept("@"):
                # Rust Reference patterns.html#identifier-patterns:
                # `ref? mut? IDENTIFIER @ PatternNoTopAlt`. The binding takes
                # the whole matched value; the subpattern decides the match.
                # A top-level `|` after it belongs to the enclosing pattern.
                result.kind = "at"
                result.children.append(self.pattern(alternatives=False))
        elif token.text == "ref":
            raise token.error("ref binding patterns are not implemented")
        elif token.kind == "float":
            raise token.error(_FLOAT_GAP)
        elif token.kind == "string":
            result = Pattern("string_literal", token, token.literal_value)
        elif token.text in {"&", "&&"}:
            # Rust Reference patterns.html#reference-patterns:
            # `(& | &&) mut? PatternWithoutRange`. `&&` is two reference
            # patterns, and `mut` belongs to the innermost one: `&mut x`
            # matches `&mut T` and binds x by value.
            mutable = self.accept("mut")
            result = Pattern("reference", token, mutable, children=[self.pattern(alternatives=False)])
            if token.text == "&&":
                result = Pattern("reference", token, False, children=[result])
        else:
            raise token.error("range, named-field and rest patterns are not implemented")
        if self.token.text in {"..", "..="}:
            raise self.token.error("range, named-field and rest patterns are not implemented")
        if alternatives and self.accept("|"):
            options = [result, self.pattern(alternatives=False)]
            while self.accept("|"):
                options.append(self.pattern(alternatives=False))
            result = Pattern("or", token, children=options)
        return result
