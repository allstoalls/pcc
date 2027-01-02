"""The integer type in which a source-level rewrite may compute an expression.

The rewrites run before types are resolved. Operands may change places only
where every step is done in one integer type: `a + 1 + n` with an unsigned `a`
and a long `n` wraps in the first sum, and a floating sum rounds in each step.
"""

from __future__ import annotations

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.passes.ast_utils import get_safe_int_value

_WORDS = frozenset(("char", "short", "int", "long", "signed", "unsigned"))
# Reserved for integer types, which the standard headers define alike everywhere.
_TYPEDEFS = frozenset((
    "size_t", "ssize_t", "ptrdiff_t", "intptr_t", "uintptr_t",
    "int8_t", "int16_t", "int32_t", "int64_t", "uint8_t", "uint16_t", "uint32_t", "uint64_t",
))
LARGEST_INT = 0x7FFFFFFF


def _named_type(dtype) -> str | None:
    """The type that arithmetic on an object of the declared type `dtype` has."""
    if isinstance(dtype, c_ast.Typename):
        dtype = dtype.type
    if (not isinstance(dtype, c_ast.TypeDecl) or not isinstance(dtype.type, c_ast.IdentifierType)
            or set(dtype.quals or ()) - {"const"}):
        return None
    names = dtype.type.names
    if len(names) == 1 and names[0] in _TYPEDEFS:
        return names[0]
    if names == ["_Bool"] or "char" in names or "short" in names:
        return "int"
    if not names or not set(names) <= _WORDS:
        return None
    return ("unsigned " if "unsigned" in names else "") + ("long " * names.count("long") or "int ").strip()


class IntegerTypes:
    """The arithmetic types of the names of one function, as far as its text shows them."""

    def __init__(self):
        self._shared: set[str] = set()
        self._declared: dict[str, object] = {}

    def enter_unit(self, unit) -> None:
        self._shared = set()
        for declaration in unit.ext:
            if isinstance(declaration, c_ast.FuncDef):
                self._shared.add(declaration.decl.name)
                continue
            if isinstance(declaration, c_ast.Decl) and declaration.name:
                self._shared.add(declaration.name)
            self._shared.update(node.name for node in _walk(declaration) if isinstance(node, c_ast.Enumerator))

    def enter_function(self, function) -> None:
        self._declared = {}
        if function is not None:
            self._collect(function.decl.type)
            self._collect(function.body)

    def _collect(self, node) -> None:
        if node is None:
            return
        if isinstance(node, (c_ast.Decl, c_ast.Enumerator, c_ast.Typedef)) and node.name:
            known = isinstance(node, c_ast.Decl) and not set(node.quals or ()) - {"const"}
            # One name for two objects is as good as no type: a name says nothing of its scope.
            self._declared[node.name] = node.type if known and node.name not in self._declared else None
        for _, child in node.children():
            if isinstance(child, c_ast.Node):
                self._collect(child)

    def _declarator(self, node):
        if isinstance(node, c_ast.ID):
            return None if node.name in self._shared else self._declared.get(node.name)
        if isinstance(node, c_ast.Cast):
            return node.to_type
        if isinstance(node, c_ast.UnaryOp) and node.op == "*":
            pointer = self._declarator(node.expr)
            return pointer.type if isinstance(pointer, (c_ast.ArrayDecl, c_ast.PtrDecl)) else None
        return None

    def of(self, node) -> str | None:
        """The type that arithmetic on `node` has, or None where that is not certain."""
        if isinstance(node, c_ast.Constant):
            value = get_safe_int_value(node)
            return "int" if value is not None and value <= LARGEST_INT else None
        if isinstance(node, c_ast.BinaryOp):
            if node.op in ("==", "!=", "<", ">", "<=", ">=", "&&", "||"):
                return "int"
            if node.op in ("<<", ">>"):
                return self.of(node.left)
            return self.common(node.left, node.right)
        if isinstance(node, c_ast.UnaryOp) and node.op in ("-", "+", "~"):
            return self.of(node.expr)
        if isinstance(node, c_ast.UnaryOp) and node.op == "!":
            return "int"
        return _named_type(self._declarator(node))

    def common(self, *operands) -> str | None:
        """The one type of every step of an expression over these operands.

        A plain constant takes the type of the operands beside it."""
        types = {self.of(operand) for operand in operands if not isinstance(operand, c_ast.Constant)}
        constants = [operand for operand in operands if isinstance(operand, c_ast.Constant)]
        if None in types or len(types) > 1 or any(self.of(constant) is None for constant in constants):
            return None
        return types.pop() if types else "int"


def _walk(node):
    yield node
    for _, child in node.children():
        if isinstance(child, c_ast.Node):
            yield from _walk(child)
