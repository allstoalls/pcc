"""pcc_py AST node definitions (frozen v0.1).

See Section 2 of docs/plans/python-frontend-interfaces.md for the
authoritative contract. These dataclasses are ``frozen=True`` — no
mutation after construction. Type inference runs as a separate pass
that constructs fresh nodes.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class SourceSpan:
    """Line/column range for diagnostics."""

    file: str
    line: int
    col: int
    end_line: int
    end_col: int


# -- Types -------------------------------------------------------------------


@dataclass(frozen=True)
class Type:
    """Base; every type has a name."""

    name: str


@dataclass(frozen=True)
class RawPointerType(Type):
    """Compiler-unmanaged pointer view, never an automatic GC owner/root.

    Runtime-port C ABIs may use this view for a manually managed PyObject
    address; it does not assert that the underlying allocation is foreign.
    """

    pass


@dataclass(frozen=True)
class IntType(Type):  # name = "int"
    width: int = 64  # tagged default; 32 for explicit i32, etc.
    signed: bool = True


@dataclass(frozen=True)
class FloatType(Type):  # name = "float"
    width: int = 64


@dataclass(frozen=True)
class ComplexType(Type):  # name = "complex"
    pass


@dataclass(frozen=True)
class BoolType(Type):
    pass  # name = "bool"


@dataclass(frozen=True)
class NoneType(Type):
    pass  # name = "None"


@dataclass(frozen=True)
class StrType(Type):
    pass  # name = "str"


@dataclass(frozen=True)
class BytesType(Type):
    pass  # name = "bytes"


@dataclass(frozen=True)
class ByteArrayType(Type):
    pass  # name = "bytearray"


@dataclass(frozen=True)
class MemoryViewType(Type):
    pass  # name = "memoryview"


@dataclass(frozen=True)
class ListType(Type):
    elem: Type


@dataclass(frozen=True)
class SetType(Type):
    """First-class set/frozenset projection for native lowering."""

    elem: Type


@dataclass(frozen=True)
class ValueArrayType(Type):
    """Fixed-length pcc-owned array of one valueclass payload type."""

    elem: Type
    length: int


@dataclass(frozen=True)
class DictType(Type):
    key: Type
    value: Type


@dataclass(frozen=True)
class TupleType(Type):
    elems: tuple[Type, ...]


@dataclass(frozen=True)
class FuncType(Type):
    params: tuple[Type, ...]
    ret: Type


@dataclass(frozen=True)
class ClassType(Type):
    module: str
    fields: tuple[tuple[str, Type], ...] = ()
    bases: tuple["ClassType", ...] = ()
    # ``@property`` declarations: name → declared return type. Kept
    # separate from ``fields`` so callers cannot pass a property name
    # to a positional constructor, and from method tables so
    # ``c.prop()`` doesn't accidentally type-check. See
    # docs/investigations/pcc-py-type-infer-property-return-type.md.
    properties: tuple[tuple[str, Type], ...] = ()
    valueclass: bool = False


@dataclass(frozen=True)
class ValueClassType(ClassType):
    """Opt-in identity-free class type for the Valhalla value model."""

    flattened: bool = True
    nullable_fields: bool = False


@dataclass(frozen=True)
class DynType(Type):
    pass  # name = "dyn"; fallback when untyped


# -- Expressions -------------------------------------------------------------


@dataclass(frozen=True)
class Expr:
    span: SourceSpan
    ty: Type


@dataclass(frozen=True)
class IntLit(Expr):
    # A source literal has no bound (``0xFFFFFFFFFFFFFFFF``, ``10 ** 30``
    # folded), so this is deliberately not ``int``: in pcc's own raw-int
    # build an ``int`` field reads through the i64 lane, which raised on
    # (and formerly zeroed) every literal beyond it -- Stage2 stopped in
    # ``_emit_expr_as_i64`` on c_codegen.py's 64-bit masks.
    value: object


@dataclass(frozen=True)
class FloatLit(Expr):
    value: float


@dataclass(frozen=True)
class ComplexLit(Expr):
    real: float
    imag: float


@dataclass(frozen=True)
class BoolLit(Expr):
    value: bool


@dataclass(frozen=True)
class NoneLit(Expr):
    pass


@dataclass(frozen=True)
class StrLit(Expr):
    value: str


@dataclass(frozen=True)
class BytesLit(Expr):
    value: bytes


@dataclass(frozen=True)
class Name(Expr):
    ident: str


@dataclass(frozen=True)
class BinOp(Expr):
    op: str  # "+", "-", "*", "/", "//", "%", "**",
    # "&", "|", "^", "<<", ">>"
    lhs: Expr
    rhs: Expr


@dataclass(frozen=True)
class UnaryOp(Expr):
    op: str  # "-", "+", "~", "not"
    operand: Expr


@dataclass(frozen=True)
class Compare(Expr):
    op: str  # "==", "!=", "<", "<=", ">", ">=", "is", "is not", "in", "not in"
    lhs: Expr
    rhs: Expr


@dataclass(frozen=True)
class BoolExpr(Expr):
    # In a comparison chain each later comparison consumes the preceding
    # right value. An explicit "and" evaluates both expressions separately.
    op: str  # "and", "or", "chain"
    left: Expr
    right: Expr


def boolean_operands(expr: BoolExpr) -> tuple[Expr, ...]:
    """Flatten just this operation. A comparison chain is a separate unit."""
    op = expr.op
    values: list[Expr] = []
    stack: list[Expr] = [expr]
    while stack:
        cur = stack.pop()
        if isinstance(cur, BoolExpr) and cur.op == op:
            stack.append(cur.right)
            stack.append(cur.left)
        else:
            values.append(cur)
    return tuple(values)


@dataclass(frozen=True)
class Call(Expr):
    func: Expr
    args: tuple[Expr, ...]
    kwargs: tuple[tuple[str, Expr], ...] = ()
    # Source order across the separately stored positional/starred and
    # keyword operands.  Each entry is ("arg" | "kw", index).  The native
    # parser retains this order, while splitting args/kwargs without this
    # metadata loses cases such as ``f(**m(), x=g())``.
    operand_order: tuple[tuple[str, int], ...] = ()
    # A set display is represented by a synthetic set(ListExpr(...)) call.
    # Keep that syntax provenance: unlike an explicit sequence constructor,
    # it does not resolve a user binding named set or evaluate a list first.
    is_set_literal: bool = False
    # The compiler wrote this call of a builtin by its name: an f-string
    # field's format(), a conversion's repr(), a rewritten loop's range().
    # The callee is the builtin itself, never a binding of the program.
    builtin_callee: bool = False


@dataclass(frozen=True)
class Attr(Expr):
    obj: Expr
    name: str


@dataclass(frozen=True)
class Subscript(Expr):
    obj: Expr
    idx: Expr


@dataclass(frozen=True)
class Slice(Expr):
    lo: Optional[Expr]
    hi: Optional[Expr]
    step: Optional[Expr]


@dataclass(frozen=True)
class ListExpr(Expr):
    elems: tuple[Expr, ...]


@dataclass(frozen=True)
class DictExpr(Expr):
    pairs: tuple[tuple[Expr, Expr], ...]


@dataclass(frozen=True)
class TupleExpr(Expr):
    elems: tuple[Expr, ...]


@dataclass(frozen=True)
class IfExpr(Expr):
    cond: Expr
    then_e: Expr
    else_e: Expr


@dataclass(frozen=True)
class Lambda(Expr):
    params: tuple["Arg", ...]
    body: Expr


# -- Statements --------------------------------------------------------------


@dataclass(frozen=True)
class Stmt:
    span: SourceSpan


@dataclass(frozen=True)
class Assign(Stmt):
    targets: tuple[Expr, ...]  # Name/Attr/Subscript
    value: Expr
    annotation: Optional[Type] = None
    # A declaration-only annotation carries an inert value placeholder.
    # Explicit ``= None`` is a real initializer and must remain distinct.
    has_value: bool = True


def is_python_scalar_annotation(annotation: Optional[Type]) -> bool:
    """A Python scalar that must be boxed when a default can be None."""
    return annotation is not None and annotation.name in ("int", "float", "bool", "complex")


def class_default_may_be_descriptor(annotation: Type | None, value: Expr) -> bool:
    """An ordinary class can bind an object whose read has a different type.

    A call can supply a descriptor or a declaration consumed by a metaclass.
    Neither the annotation nor the call proves a builtin representation for
    reads before an instance shadows the class attribute.
    """
    if not isinstance(value, Call):
        return False
    if isinstance(annotation, IntType):
        return annotation.name == "int" and annotation.width == 64
    return isinstance(annotation, (BoolType, FloatType, ComplexType, StrType, BytesType))


def assignment_storage_annotation(annotation: Optional[Type], value: Expr,
                                  has_value: bool) -> Optional[Type]:
    """Keep annotation metadata separate from a nullable scalar value lane.

    Ordinary Python annotations do not prevent explicit None initialization.
    Raw machine scalar names are deliberately excluded from this widening.
    """
    if has_value and isinstance(value, NoneLit) and is_python_scalar_annotation(annotation):
        return DynType(name="dyn")
    return annotation


@dataclass(frozen=True)
class AugAssign(Stmt):
    target: Expr
    op: str  # "+=", etc.
    value: Expr


def augmented_scalar_changes_type(stmt: AugAssign) -> bool:
    """The type of a name in an AugAssign describes its incoming value.

    Reserve space for a promoted Python result even when no later assignment
    reveals its type. Explicit machine integers keep their fixed ABI.
    """
    incoming = stmt.target.ty
    if isinstance(incoming, IntType) and incoming.name == "int":
        return stmt.op == "/=" or isinstance(stmt.value.ty, (FloatType, ComplexType))
    if isinstance(incoming, BoolType):
        return not (stmt.op in ("&=", "|=", "^=") and isinstance(stmt.value.ty, BoolType))
    if isinstance(incoming, FloatType) and incoming.name == "float":
        # A value of unknown type can be a complex number, or give any object
        # in its own __radd__.
        return not isinstance(stmt.value.ty, (IntType, FloatType, BoolType))
    return False


@dataclass(frozen=True)
class ExprStmt(Stmt):
    expr: Expr


@dataclass(frozen=True)
class If(Stmt):
    cond: Expr
    body: tuple[Stmt, ...]
    else_body: tuple[Stmt, ...] = ()


@dataclass(frozen=True)
class While(Stmt):
    cond: Expr
    body: tuple[Stmt, ...]
    else_body: tuple[Stmt, ...] = ()


@dataclass(frozen=True)
class For(Stmt):
    target: Expr
    iter: Expr
    body: tuple[Stmt, ...]
    else_body: tuple[Stmt, ...] = ()
    is_async: bool = False


@dataclass(frozen=True)
class Return(Stmt):
    value: Optional[Expr]


@dataclass(frozen=True)
class Pass(Stmt):
    pass


@dataclass(frozen=True)
class Break(Stmt):
    pass


@dataclass(frozen=True)
class Continue(Stmt):
    pass


@dataclass(frozen=True)
class Raise(Stmt):
    exc: Optional[Expr]
    cause: Optional[Expr]


@dataclass(frozen=True)
class Try(Stmt):
    body: tuple[Stmt, ...]
    handlers: tuple["ExceptHandler", ...]
    else_body: tuple[Stmt, ...]
    finally_body: tuple[Stmt, ...]


@dataclass(frozen=True)
class ExceptHandler:
    exc_type: Optional[Expr]
    name: Optional[str]
    body: tuple[Stmt, ...]
    span: SourceSpan


@dataclass(frozen=True)
class With(Stmt):
    items: tuple[tuple[Expr, Optional[Expr]], ...]  # (ctx, as_var?)
    body: tuple[Stmt, ...]
    is_async: bool = False


@dataclass(frozen=True)
class Import(Stmt):
    names: tuple[tuple[str, Optional[str]], ...]  # (module, asname?)


@dataclass(frozen=True)
class ImportFrom(Stmt):
    module: str
    names: tuple[tuple[str, Optional[str]], ...]
    level: int = 0


@dataclass(frozen=True)
class Global(Stmt):
    names: tuple[str, ...]


@dataclass(frozen=True)
class Nonlocal(Stmt):
    names: tuple[str, ...]


@dataclass(frozen=True)
class Delete(Stmt):
    targets: tuple[Expr, ...]


# -- Top-level & declarations -----------------------------------------------


@dataclass(frozen=True)
class Arg:
    name: str
    annotation: Optional[Type]
    default: Optional[Expr]
    kind: str  # "pos", "kw_only", "pos_only", "*args", "**kwargs"
    has_default: bool = False
    # The source annotation names exactly one builtin type (``str``,
    # ``list[int]``), not ``Optional[str]`` or ``str | None``, which lift to
    # the same type. Compiled code checks such a parameter's argument at
    # entry; parameters the compiler synthesizes are never checked.
    annotation_contract: bool = False


@dataclass(frozen=True)
class FuncDef(Stmt):
    name: str
    args: tuple[Arg, ...]
    return_ty: Optional[Type]
    body: tuple[Stmt, ...]
    decorators: tuple[Expr, ...] = ()
    is_method: bool = False
    is_async: bool = False
    # Inference replaces a missing return annotation with DynType; retain
    # whether that type came from an explicit source contract.
    has_return_annotation: bool = False
    # Set by the defining module's verified native pointer-lane directive.
    manual_pointer_abi: bool = False
    # Inside a class a private name binds its mangled spelling (Language
    # Reference 6.2.1, see private_names.py): ``name`` is ``_C__f`` while the
    # function's ``__name__`` stays ``__f``, kept here. Empty when the two
    # agree.
    source_name: str = ""


@dataclass(frozen=True)
class ClassDef(Stmt):
    name: str
    bases: tuple[Expr, ...]
    keywords: tuple[tuple[str, Expr], ...]  # for metaclass=
    body: tuple[Stmt, ...]
    decorators: tuple[Expr, ...] = ()
    # The written name, when ``name`` is its mangled spelling (as for FuncDef).
    source_name: str = ""


@dataclass(frozen=True)
class Module:
    name: str
    body: tuple[Stmt, ...]
    docstring: Optional[str] = None


def _note_assigned_attribute_target(target, names: dict) -> None:
    if isinstance(target, Attr):
        names[target.name] = True
    elif isinstance(target, (TupleExpr, ListExpr)):
        for element in target.elems:
            _note_assigned_attribute_target(element, names)


def module_assigned_attribute_names(module, instance_stores=None) -> dict:
    """Collect writes and deletes, including literal setattr/delattr calls.

    Instance stores can shadow methods. Only the descriptor replacement
    query supplies a set of known instance targets to exclude.
    """
    names: dict = {}
    pending = list(module.body)
    while pending:
        statement = pending.pop()
        if isinstance(statement, (Assign, Delete)):
            for target in statement.targets:
                if instance_stores and id(target) in instance_stores:
                    continue
                _note_assigned_attribute_target(target, names)
        elif isinstance(statement, AugAssign):
            if not instance_stores or id(statement.target) not in instance_stores:
                _note_assigned_attribute_target(statement.target, names)
        elif isinstance(statement, ExprStmt):
            call = statement.expr
            if (isinstance(call, Call) and isinstance(call.func, Name)
                    and call.func.ident in ("setattr", "delattr")
                    and len(call.args) >= 2 and isinstance(call.args[1], StrLit)):
                names[call.args[1].value] = True
        elif isinstance(statement, For):
            _note_assigned_attribute_target(statement.target, names)
            pending.extend(statement.body)
            pending.extend(statement.else_body)
        elif isinstance(statement, (If, While)):
            pending.extend(statement.body)
            pending.extend(statement.else_body)
        elif isinstance(statement, With):
            for item in statement.items:
                if item[1] is not None:
                    _note_assigned_attribute_target(item[1], names)
            pending.extend(statement.body)
        elif isinstance(statement, Try):
            pending.extend(statement.body)
            for handler in statement.handlers:
                pending.extend(handler.body)
            pending.extend(statement.else_body)
            pending.extend(statement.finally_body)
        elif isinstance(statement, (FuncDef, ClassDef)):
            pending.extend(statement.body)
    return names
