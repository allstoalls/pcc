"""What a source-level loop rewrite has to know before it moves or copies code.

The rewrites work on names. A name stands for one value only while every write
to the object spells that name, so each rewrite asks here first whether an
object is private to its function, and whether code may run at another time or
more than once.
"""

from __future__ import annotations

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.passes.ast_utils import contains_node_type, get_int_value


# The typedef names are reserved for integer types, so their range is known to
# hold every value of a signed char.
_INTEGER_WORDS = frozenset(("char", "short", "int", "long", "signed", "unsigned"))
_INTEGER_TYPEDEFS = frozenset((
    "size_t", "ssize_t", "ptrdiff_t", "intptr_t", "uintptr_t",
    "int8_t", "int16_t", "int32_t", "int64_t", "uint8_t", "uint16_t", "uint32_t", "uint64_t",
))


def object_name(node) -> str | None:
    """The variable whose storage the lvalue `node` designates, if it names one."""
    while isinstance(node, (c_ast.StructRef, c_ast.ArrayRef, c_ast.Cast)):
        node = node.expr if isinstance(node, c_ast.Cast) else node.name
    return node.name if isinstance(node, c_ast.ID) else None


def written_names(node) -> set[str]:
    """Names declared in `node` or written by an expression that spells them."""
    names: set[str] = set()
    _collect_written(node, names)
    return names


def _collect_written(node, names) -> None:
    if node is None:
        return
    target = None
    if isinstance(node, c_ast.Assignment):
        target = object_name(node.lvalue)
    elif isinstance(node, c_ast.UnaryOp) and node.op in ("++", "--", "p++", "p--"):
        target = object_name(node.expr)
    elif isinstance(node, c_ast.Decl):
        target = node.name
    if target:
        names.add(target)
    for _, child in node.children():
        if isinstance(child, c_ast.Node):
            _collect_written(child, names)


def addressed_names(node) -> set[str]:
    """Names of objects whose address an expression in `node` takes."""
    names: set[str] = set()
    _collect_addressed(node, names)
    return names


def _collect_addressed(node, names) -> None:
    if node is None:
        return
    if isinstance(node, c_ast.UnaryOp) and node.op == "&":
        name = object_name(node.expr)
        if name:
            names.add(name)
    for _, child in node.children():
        if isinstance(child, c_ast.Node):
            _collect_addressed(child, names)


def cannot_trap(node) -> bool:
    """Whether evaluating `node` when the program would not is harmless."""
    if isinstance(node, c_ast.UnaryOp) and node.op == "*":
        return False
    if isinstance(node, c_ast.BinaryOp) and node.op in ("/", "%") and not get_int_value(node.right):
        return False
    return all(cannot_trap(child) for _, child in node.children() if isinstance(child, c_ast.Node))


def can_duplicate(node) -> bool:
    """Whether a second copy of `node` keeps its meaning.

    A label, a case, or an asm statement belongs to one place, and a static
    object would become one object for each copy.
    """
    if node is None:
        return True
    if isinstance(node, (c_ast.Label, c_ast.Case, c_ast.Default, c_ast.AsmStatement)):
        return False
    if isinstance(node, c_ast.Decl) and "static" in (node.storage or ()):
        return False
    return all(can_duplicate(child) for _, child in node.children() if isinstance(child, c_ast.Node))


def has_entry_point(node) -> bool:
    """Whether control can enter `node` other than at its start."""
    return contains_node_type(node, (c_ast.Label, c_ast.Case, c_ast.Default, c_ast.AsmStatement))


def induction_type(declaration):
    """The declared integer type names of a loop counter, or None.

    Volatile counters and types whose range the rewrites cannot bound, such as
    _Bool, floating types and unknown typedef names, are not counters.
    """
    dtype = declaration.type
    if not isinstance(dtype, c_ast.TypeDecl) or not isinstance(dtype.type, c_ast.IdentifierType):
        return None
    if "volatile" in (*(declaration.quals or ()), *(dtype.quals or ())):
        return None
    if declaration.storage or declaration.align:
        return None
    names = list(dtype.type.names)
    if set(names) <= _INTEGER_WORDS or len(names) == 1 and names[0] in _INTEGER_TYPEDEFS:
        return names
    return None


class UnitFacts:
    """Stable names of the function being rewritten, found when first needed."""

    def __init__(self):
        self._unit = self._function = None
        self._shared = self._constants = self._stable = None

    def enter_unit(self, unit) -> None:
        self._unit, self._shared, self._constants = unit, None, None

    def enter_function(self, function) -> None:
        self._function, self._stable = function, None

    def is_stable(self, names) -> bool:
        """Whether only code that spells them can write the objects `names`.

        That holds for enumerators, and for a local variable or a parameter
        that is not volatile and whose address is never taken. It never holds
        for a file-scope object, since a call can write it.
        """
        if self._function is None:
            return False
        if self._stable is None:
            self._stable = self._find_stable()
        return names <= self._stable

    def _find_stable(self) -> set[str]:
        if self._shared is None:
            self._shared, self._constants = set(), set()
            for declaration in getattr(self._unit, "ext", None) or ():
                if isinstance(declaration, c_ast.FuncDef):
                    continue
                if isinstance(declaration, c_ast.Decl) and declaration.name:
                    self._shared.add(declaration.name)
                _collect_enumerators(declaration, self._constants)
        declared: set[str] = set()
        excluded = self._shared | addressed_names(self._function)
        _collect_declared(self._function, declared, excluded)
        return (declared | self._constants) - excluded


def _collect_enumerators(node, names) -> None:
    if isinstance(node, c_ast.Enumerator):
        names.add(node.name)
    for _, child in node.children():
        if isinstance(child, c_ast.Node):
            _collect_enumerators(child, names)


def _collect_declared(node, names, excluded) -> None:
    if isinstance(node, c_ast.Decl) and node.name:
        names.add(node.name)
        if (any(word in (node.storage or ()) for word in ("static", "extern"))
                or "volatile" in (node.quals or ())
                or not isinstance(node.type, (c_ast.TypeDecl, c_ast.PtrDecl))
                or "volatile" in (node.type.quals or ())):
            excluded.add(node.name)
    for _, child in node.children():
        if isinstance(child, c_ast.Node):
            _collect_declared(child, names, excluded)
