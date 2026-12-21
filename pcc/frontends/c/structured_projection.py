"""Project an eligible C function definition into the structured IR layer.

It reads the ``c_ast.FileAST`` produced by ``make_c_parser().parse`` and
returns a verified ``pcc.ir.structured.model.Function`` describing the value
of one function body. The ordinary C route does not call it yet; see
docs/design/pcc-ir-optimization.md.

Only unsigned integer lanes of at least ``int`` rank qualify: ``unsigned
int``, ``unsigned long`` and ``unsigned long long``, sized by the target's C
layout. Their ``+``, ``-`` and ``*`` wrap modulo 2**N (C11 6.2.5p9), as the
plain ``add``, ``sub`` and ``mul`` of the C route do. Narrower unsigned types
promote to signed ``int`` and signed overflow is undefined, so both are
refused. Parameters and the result share one lane type. An integer constant
joins an operation only when its own type (C11 6.4.4.1) does not outrank the
lane, so the usual arithmetic conversions select the lane and keep its value.
An operation between two constants is evaluated in the constants' type, not
the lane, and is refused.

Volatile access, pointers, other operators, unary operators, casts, calls,
globals, storage classes, function specifiers, attributes, typedef names,
unprototyped or variadic parameter lists and any body other than a single
``return`` are refused.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import (
    builtin_scalar_layout,
    c_target_triple,
    integer_literal_type_name,
    integer_literal_value,
)
from pcc.ir.structured.model import Builder, Function, verify

_BINARY_OPCODES = {"+": "add", "-": "sub", "*": "mul"}
# C11 6.3.1.1: integer conversion rank of the standard types at least int.
_RANK = {"int": 1, "long": 2, "long long": 3}
_UNSIGNED_LANES = {
    ("unsigned",): "unsigned int",
    ("int", "unsigned"): "unsigned int",
    ("long", "unsigned"): "unsigned long",
    ("int", "long", "unsigned"): "unsigned long",
    ("long", "long", "unsigned"): "unsigned long long",
    ("int", "long", "long", "unsigned"): "unsigned long long",
}
_BUILTIN_TYPE_WORDS = frozenset({
    "void", "char", "short", "int", "long", "float", "double", "signed",
    "unsigned", "_Bool", "_Complex", "__int128", "_Float16",
})


class ProjectionError(ValueError):
    """The function lies outside the projectable unsigned subset."""


def _location(node) -> str:
    coord = getattr(node, "coord", None)
    return f"{coord}: " if coord is not None else ""


def _rank(type_name: str) -> int:
    return _RANK[type_name.removeprefix("unsigned ")]


def _volatile(node) -> bool:
    while node is not None:
        if "volatile" in (getattr(node, "quals", None) or ()):
            return True
        node = getattr(node, "type", None)
    return False


def _lane_of(node, what: str) -> str:
    """Return the lane type a declarator spells, or refuse it."""
    if _volatile(node):
        raise ProjectionError(f"{_location(node)}{what} has a volatile access, which is observable")
    declarator = node.type if isinstance(node, c_ast.Decl) else node
    if not isinstance(declarator, c_ast.TypeDecl):
        raise ProjectionError(
            f"{_location(node)}{what} is a {type(declarator).__name__}; only unsigned integers qualify"
        )
    spelling = declarator.type
    if not isinstance(spelling, c_ast.IdentifierType):
        raise ProjectionError(
            f"{_location(node)}{what} has type {type(spelling).__name__}; only unsigned integers qualify"
        )
    names = tuple(spelling.names)
    lane = _UNSIGNED_LANES.get(tuple(sorted(names)))
    if lane is not None:
        return lane
    words = " ".join(names)
    if not set(names) <= _BUILTIN_TYPE_WORDS:
        reason = "names a typedef, which this projection does not resolve"
    elif "unsigned" in names or "_Bool" in names:
        reason = "promotes to signed int before arithmetic"
    elif {"char", "short", "int", "long"} & set(names):
        reason = "is signed; signed overflow is undefined and only unsigned lanes wrap"
    else:
        reason = "is not an integer lane"
    raise ProjectionError(f"{_location(node)}{what} {words!r} {reason}")


def _plain(decl, what: str) -> None:
    extras = [
        label for label, present in (
            ("a storage class", decl.storage),
            ("a function specifier", decl.funcspec),
            ("an attribute", getattr(decl, "attributes", ())),
            ("an alignment specifier", getattr(decl, "align", ())),
            ("a bit-field width", decl.bitsize),
            ("an initializer", decl.init),
        ) if present
    ]
    if extras:
        raise ProjectionError(f"{_location(decl)}{what} has {extras[0]}")


def _parameters(function_decl, label: str) -> list:
    params = function_decl.args
    if params is None:
        raise ProjectionError(
            f"{_location(function_decl)}{label} has no prototype; write (void) for no parameters"
        )
    items = list(params.params)
    if (
        len(items) == 1 and isinstance(items[0], c_ast.Typename)
        and isinstance(items[0].type, c_ast.TypeDecl)
        and isinstance(items[0].type.type, c_ast.IdentifierType)
        and items[0].type.type.names == ["void"] and not items[0].quals
        and not items[0].type.quals
    ):
        return []
    for item in items:
        if isinstance(item, c_ast.EllipsisParam):
            raise ProjectionError(f"{_location(item)}{label} is variadic")
        if not isinstance(item, c_ast.Decl) or not item.name:
            raise ProjectionError(f"{_location(item)}{label} has an unnamed parameter")
    return items


def _project_expression(root, parameters: dict, lane: str, dtype: str,
                        triple: str, builder: Builder) -> int:
    width = int(dtype[1:])
    # Post-order with an explicit stack so the nesting depth of the source
    # expression never becomes Python recursion depth. Each result records
    # whether its C type is already the lane or still a constant's own type.
    results: list[tuple[int, bool]] = []
    pending = [(root, False)]
    while pending:
        node, operands_ready = pending.pop()
        if operands_ready:
            right, right_lane = results.pop()
            left, left_lane = results.pop()
            if not (left_lane or right_lane):
                raise ProjectionError(
                    f"{_location(node)}operator {node.op!r} between constants is evaluated "
                    f"in their own type, not {lane}"
                )
            results.append((builder.binary(_BINARY_OPCODES[node.op], left, right), True))
        elif isinstance(node, c_ast.ID):
            if node.name not in parameters:
                raise ProjectionError(
                    f"{_location(node)}name {node.name!r} is not a parameter; "
                    "an object outside the function can change between calls"
                )
            results.append((parameters[node.name], True))
        elif isinstance(node, c_ast.Constant):
            if node.type != "int":
                raise ProjectionError(f"{_location(node)}{node.type} constant {node.value} is not an integer constant")
            try:
                own = integer_literal_type_name(node.value, triple)
                value = integer_literal_value(node.value)
            except ValueError as error:
                raise ProjectionError(f"{_location(node)}integer constant {node.value}: {error}") from None
            if _rank(own) > _rank(lane):
                raise ProjectionError(
                    f"{_location(node)}integer constant {node.value} has type {own}, which outranks "
                    f"{lane}; the usual arithmetic conversions would leave the lane"
                )
            results.append((builder.literal(dtype, value % (1 << width)), False))
        elif isinstance(node, c_ast.BinaryOp):
            if node.op not in _BINARY_OPCODES:
                raise ProjectionError(
                    f"{_location(node)}operator {node.op!r} is not a wrapping unsigned operation"
                )
            # The operands are unsequenced in C and have no side effects
            # here; keep the source order for stable SSA numbering.
            pending.append((node, True))
            pending.append((node.right, False))
            pending.append((node.left, False))
        else:
            raise ProjectionError(f"{_location(node)}{type(node).__name__} has no structured operation")
    ((result, _),) = results
    return result


def project_function(definition, target_triple=None) -> Function:
    """Return the structured value of one unsigned C function definition."""
    if not isinstance(definition, c_ast.FuncDef):
        raise ProjectionError("expected a C function definition")
    decl = definition.decl
    label = f"function {decl.name!r}"
    _plain(decl, label)
    if definition.param_decls:
        raise ProjectionError(f"{_location(definition)}{label} uses an old-style parameter list")
    function_decl = decl.type
    if not isinstance(function_decl, c_ast.FuncDecl):
        raise ProjectionError(f"{_location(decl)}{label} is not a function declarator")
    triple = c_target_triple(target_triple)
    lane = _lane_of(function_decl.type, f"{label} return type")
    dtype = f"i{builtin_scalar_layout(lane.split(), triple).size * 8}"
    builder = Builder()
    parameters: dict[str, int] = {}
    for param in _parameters(function_decl, label):
        what = f"{label} parameter {param.name!r}"
        _plain(param, what)
        if param.name in parameters:
            raise ProjectionError(f"{_location(param)}{label} has duplicate parameter {param.name!r}")
        own = _lane_of(param, what)
        if own != lane:
            raise ProjectionError(f"{_location(param)}{what} is {own}, not the result type {lane}")
        parameters[param.name] = builder.argument(dtype)
    items = definition.body.block_items or []
    if len(items) != 1 or not isinstance(items[0], c_ast.Return) or items[0].expr is None:
        raise ProjectionError(
            f"{_location(definition.body)}{label} body must be a single return of an expression"
        )
    result = _project_expression(items[0].expr, parameters, lane, dtype, triple, builder)
    projected = builder.finish(result)
    verify(projected)
    return projected


def project_translation_unit_function(translation_unit, name: str, target_triple=None) -> Function:
    """Project the only file-scope definition of ``name``."""
    matches = [
        node for node in getattr(translation_unit, "ext", None) or ()
        if isinstance(node, c_ast.FuncDef) and node.decl.name == name
    ]
    if len(matches) != 1:
        raise ProjectionError(f"expected one definition of {name!r}, found {len(matches)}")
    return project_function(matches[0], target_triple)
