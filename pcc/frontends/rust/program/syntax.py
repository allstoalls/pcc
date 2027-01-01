"""The syntax trees of Rust: paths, types, patterns, expressions and items (Reference: items to patterns).

`pos` is a position in `tokens.SOURCES`. A name that can be a local variable has the `mark` of the expansion that
wrote it. What a body needs only on demand stays a token tree: see `Fn.body` and `Lazy`.
"""
from __future__ import annotations

from dataclasses import dataclass, field


def node(cls):
    return dataclass(slots=True, eq=False)(cls)


@node
class Attribute:
    """`#[path tokens]`. `tokens` are those after the path: a group, or `=` and a value."""
    pos: int
    path: str
    tokens: list
    unsafe: bool = False
    whole: list = field(default_factory=list)  # All that stands between the brackets.


@node
class Lazy:
    """An expression that is parsed when something asks for it: the value of a constant or the length of an array."""
    pos: int
    tokens: list
    context: object
    parsed: object = None
    owner: object = None  # What the evaluation keeps for it.


# Paths and types

@node
class Constraint:
    """`Name<args> = Type`, `NAME = value` or `Name: Bounds` in the arguments of a trait."""
    pos: int
    name: str
    arguments: object
    value: object = None
    bounds: object = None


@node
class Arguments:
    """`<...>`, or `(A, B) -> C` if `called`. A bare path in `types` can still name a constant."""
    pos: int
    lifetimes: list
    types: list
    constraints: list
    called: bool = False


@node
class Segment:
    pos: int
    name: str
    mark: int = 0
    arguments: object = None


@node
class Path:
    """`qself` is the type of `<T as Trait>::...`, and the first `through` segments are then the path of the trait."""
    pos: int
    segments: list
    absolute: bool = False
    qself: object = None
    through: int = 0
    crate: object = None  # The crate that `$crate` means.

    def __str__(self):
        return ("::" if self.absolute else "") + "::".join(s.name for s in self.segments)


@node
class PathType:
    pos: int
    path: Path


@node
class RefType:
    pos: int
    lifetime: object
    mutable: bool
    target: object


@node
class PointerType:
    pos: int
    mutable: bool
    target: object


@node
class SliceType:
    pos: int
    element: object


@node
class ArrayType:
    pos: int
    element: object
    length: Lazy


@node
class TupleType:
    pos: int
    elements: list


@node
class NeverType:
    pos: int


@node
class InferType:
    pos: int


@node
class FunctionType:
    pos: int
    parameters: list
    result: object
    unsafe: bool = False
    abi: object = None
    variadic: bool = False
    lifetimes: tuple = ()


@node
class DynType:
    pos: int
    bounds: list


@node
class ImplType:
    pos: int
    bounds: list


@node
class MacroType:
    pos: int
    call: object


@node
class PatternType:
    """`pattern_type!(T is pattern)`: the values of T that the pattern accepts."""
    pos: int
    base: object
    pattern: object


@node
class Bound:
    """A trait or a lifetime (`lifetime` is its name). `modifier` is "", "?", "const" or "[const]"."""
    pos: int
    path: object = None
    lifetime: object = None
    modifier: str = ""
    lifetimes: tuple = ()
    negative: bool = False


@node
class GenericParameter:
    """`kind` is "lifetime", "type" or "const"."""
    pos: int
    kind: str
    name: str
    bounds: list
    type: object = None
    default: object = None
    attributes: list = field(default_factory=list)
    mark: int = 0


@node
class WherePredicate:
    pos: int
    type: object  # The name of a lifetime, or a type.
    bounds: list
    lifetimes: tuple = ()


@node
class Generics:
    parameters: list
    where: list


# Patterns

@node
class WildPattern:
    pos: int


@node
class RestPattern:
    pos: int


@node
class BindingPattern:
    """`ref mut name @ inner`. Without a mode and an inner pattern the name can be a constant."""
    pos: int
    name: str
    mark: int
    reference: object = None  # None, "ref" or "ref mut"
    mutable: bool = False
    inner: object = None


@node
class LiteralPattern:
    """A literal, a negated one, or a `const { }` block."""
    pos: int
    value: object


@node
class RangePattern:
    pos: int
    low: object
    high: object
    inclusive: bool


@node
class RefPattern:
    pos: int
    inner: object
    mutable: bool


@node
class TuplePattern:
    pos: int
    elements: list


@node
class SlicePattern:
    pos: int
    elements: list


@node
class PathPattern:
    pos: int
    path: Path


@node
class TupleStructPattern:
    pos: int
    path: Path
    elements: list


@node
class FieldPattern:
    pos: int
    name: str
    pattern: object


@node
class StructPattern:
    pos: int
    path: Path
    fields: list
    rest: bool


@node
class OrPattern:
    pos: int
    alternatives: list


@node
class BoxPattern:
    pos: int
    inner: object


@node
class DerefPattern:
    """`deref!(inner)`: the pattern for what a smart pointer refers to."""
    pos: int
    inner: object


@node
class GuardPattern:
    pos: int
    inner: object
    guard: object


# Expressions

@node
class Literal:
    """`kind` is that of the token: "integer", "float", "string", "bytes", "c string", "char", "byte" or "bool"."""
    pos: int
    kind: str
    value: object
    suffix: str = ""


@node
class PathExpression:
    pos: int
    path: Path


@node
class Unary:
    """`-`, `!` or `*`."""
    pos: int
    operator: str
    operand: object


@node
class Binary:
    pos: int
    operator: str
    left: object
    right: object


@node
class Assign:
    pos: int
    target: object
    value: object


@node
class AssignOperator:
    pos: int
    operator: str
    target: object
    value: object


@node
class Borrow:
    """`&x`, `&mut x`, `&raw const x` or `&raw mut x`."""
    pos: int
    mutable: bool
    raw: bool
    operand: object


@node
class Call:
    pos: int
    function: object
    arguments: list


@node
class MethodCall:
    pos: int
    receiver: object
    segment: Segment
    arguments: list


@node
class Field:
    """`name` is that of a member, or the number of one as text."""
    pos: int
    base: object
    name: str


@node
class Index:
    pos: int
    base: object
    index: object


@node
class Range:
    pos: int
    low: object
    high: object
    inclusive: bool


@node
class Tuple:
    pos: int
    elements: list


@node
class Array:
    pos: int
    elements: list


@node
class Repeat:
    pos: int
    element: object
    length: Lazy


@node
class FieldValue:
    pos: int
    name: str
    value: object


@node
class StructExpression:
    """`rest` is the expression after `..`, or True for `..` alone."""
    pos: int
    path: Path
    fields: list
    rest: object = None


@node
class Block:
    """`kind` is "", "unsafe", "const", "async" or "try". `end` is the position of its brace."""
    pos: int
    statements: list
    value: object = None
    kind: str = ""
    label: object = None
    items: object = None  # The scope of the items in the block, if it has any.
    end: int = 0
    move: bool = False


@node
class Let:
    """A statement, or a condition if it stands in an expression. `super let` keeps its variables for the block outside."""
    pos: int
    pattern: object
    type: object = None
    value: object = None
    otherwise: object = None
    is_super: bool = False


@node
class ExpressionStatement:
    pos: int
    expression: object
    semicolon: bool


@node
class ItemStatement:
    pos: int
    item: object


@node
class If:
    pos: int
    condition: object
    then: Block
    otherwise: object = None


@node
class Arm:
    pos: int
    pattern: object
    guard: object
    body: object


@node
class Match:
    pos: int
    value: object
    arms: list


@node
class Loop:
    pos: int
    body: Block
    label: object = None


@node
class While:
    pos: int
    condition: object
    body: Block
    label: object = None


@node
class For:
    pos: int
    pattern: object
    value: object
    body: Block
    label: object = None


@node
class ClosureParameter:
    pos: int
    pattern: object
    type: object = None


@node
class Closure:
    pos: int
    parameters: list
    result: object
    body: object
    move: bool = False
    kind: str = ""  # "async" or "static"
    lifetimes: tuple = ()


@node
class Return:
    pos: int
    value: object = None


@node
class Break:
    pos: int
    label: object = None
    value: object = None


@node
class Continue:
    pos: int
    label: object = None


@node
class Try:
    pos: int
    value: object


@node
class Await:
    pos: int
    value: object


@node
class Cast:
    pos: int
    value: object
    type: object


@node
class Parenthesized:
    pos: int
    value: object


@node
class Underscore:
    """`_` as the target of an assignment."""
    pos: int


@node
class FormatArguments:
    """`format_args!`: texts and (argument, trait, options) in order; `arguments` are the expressions."""
    pos: int
    pieces: list
    arguments: list


@node
class AssemblyOperand:
    """`name = direction(register) value`, also `inout(register) value => target`. The register is a class unless it
    is `explicit`. `value` is None for an output, and `target` for an input or `_`."""
    pos: int
    direction: str
    name: object
    register: str
    explicit: bool
    value: object
    target: object


@node
class Assembly:
    """`asm!` or `naked_asm!`."""
    pos: int
    name: str
    templates: list
    operands: list
    options: tuple


@node
class Builtin:
    """A form that only a built-in macro writes: "offset_of", "deref", "unreachable", "type_ascribe", ..."""
    pos: int
    name: str
    operands: list


@node
class MacroCall:
    pos: int
    path: Path
    tokens: object  # The group.
    context: object = None
    name: object = None  # For `macro_rules! name`.
    mark: int = 0


# Items

@node
class Item:
    """What all items have. `visibility` is None (private), "pub", or the path of the module that can use it."""
    pos: int
    attributes: list
    visibility: object
    name: str
    mark: int = 0


@node
class SelfParameter:
    """`self`, `&self`, `&'a mut self` or `self: Type`."""
    pos: int
    reference: bool
    mutable: bool
    type: object = None
    lifetime: object = None


@node
class Parameter:
    pos: int
    pattern: object
    type: object
    attributes: list = field(default_factory=list)


@node
class Fn(Item):
    generics: Generics = None
    receiver: object = None
    parameters: list = None
    result: object = None
    body: object = None  # The group. None for a declaration.
    qualifiers: frozenset = frozenset()  # Of "const", "async", "unsafe", "safe" and "default".
    abi: object = None
    variadic: bool = False
    context: object = None


@node
class FieldDefinition:
    pos: int
    attributes: list
    visibility: object
    name: str
    type: object
    default: object = None


@node
class Struct(Item):
    """`shape` is "named", "tuple" or "unit"; `kind` "struct" or "union"."""
    generics: Generics = None
    fields: list = None
    shape: str = "named"
    kind: str = "struct"


@node
class Variant:
    pos: int
    attributes: list
    name: str
    fields: list
    shape: str
    discriminant: object = None


@node
class Enum(Item):
    generics: Generics = None
    variants: list = None


@node
class Const(Item):
    generics: Generics = None
    type: object = None
    value: object = None
    default: bool = False


@node
class Static(Item):
    type: object = None
    value: object = None
    mutable: bool = False
    qualifiers: frozenset = frozenset()


@node
class TypeAlias(Item):
    generics: Generics = None
    bounds: list = None
    type: object = None
    default: bool = False


@node
class Trait(Item):
    generics: Generics = None
    bounds: list = None
    items: list = None
    unsafe: bool = False
    automatic: bool = False
    alias: bool = False
    constant: bool = False


@node
class Impl(Item):
    generics: Generics = None
    trait: object = None
    type: object = None
    items: list = None
    unsafe: bool = False
    negative: bool = False
    constant: bool = False
    default: bool = False


@node
class ModuleItem(Item):
    """`items` is None for `mod name;`."""
    items: object = None
    context: object = None


@node
class UseTree:
    """One imported path. `name` is what it gets here, None for `*`."""
    pos: int
    path: Path
    name: object
    mark: int = 0
    glob: bool = False


@node
class Use(Item):
    trees: list = None


@node
class ExternCrate(Item):
    crate: str = ""


@node
class Foreign(Item):
    """`extern "C" { ... }`"""
    abi: str = "C"
    items: list = None
    unsafe: bool = False


@node
class MacroDefinition(Item):
    """`macro_rules! name { rules }`, or `macro name(...) { ... }` if `declared`."""
    rules: object = None
    declared: bool = False
    context: object = None


@node
class MacroItem(Item):
    call: MacroCall = None
