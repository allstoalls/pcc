"""Project an eligible typed Python function into the structured IR layer.

It reads the typed py_ast produced by ``parse_and_lift`` and
``infer_module`` and returns a verified ``pcc.ir.structured.model.Function``
describing the value of the function body. The ordinary compile route does
not call it yet; see docs/design/pcc-ir-optimization.md.

Only explicit ``pcc.i64`` lanes qualify. Their ``+``, ``-`` and ``*`` wrap
modulo 2**64, as the plain LLVM ``add``, ``sub`` and ``mul`` of the existing
route do. An ordinary ``int`` keeps Python's arbitrary precision and is
refused. So are ``pcc.u64`` (structured operations record no signedness),
other operators, unary operators, calls, names other than parameters,
defaults, decorators and any body other than a single ``return``.

The result covers the arithmetic only. Argument conversion at the object
boundary (an out-of-range ``int`` raises OverflowError), recursion
accounting, safepoints and frames remain with the existing route. A consumer
that replaces the emitted function has to preserve them.
"""

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.types import IntType
from pcc.ir.structured.model import Builder, Function, verify

_I64_MIN = -(1 << 63)
_I64_END = 1 << 63
_BINARY_OPCODES = {"+": "add", "-": "sub", "*": "mul"}
_POSITIONAL_KINDS = ("pos", "pos_only")


class ProjectionError(ValueError):
    """The function lies outside the projectable fixed-width subset."""


def _location(node) -> str:
    span = getattr(node, "span", None)
    if span is None:
        return ""
    return f"{span.file}:{span.line}:{span.col}: "


def _type_name(ty) -> str:
    return getattr(ty, "name", type(ty).__name__)


def _require_i64(ty, node, what: str) -> None:
    if isinstance(ty, IntType) and ty.name == "pcc.i64" and ty.width == 64 and ty.signed:
        return
    name = _type_name(ty)
    if name == "int":
        reason = "is an ordinary int with arbitrary precision; annotate the lane as pcc.i64"
    elif name == "pcc.u64":
        reason = "is pcc.u64; structured operations do not record unsigned results"
    else:
        reason = f"has type {name}; only pcc.i64 qualifies"
    raise ProjectionError(f"{_location(node)}{what} {reason}")


def _project_expression(root, parameters: dict, builder: Builder) -> int:
    # Post-order with an explicit stack so the nesting depth of the source
    # expression never becomes Python recursion depth.
    results: list[int] = []
    pending = [(root, False)]
    while pending:
        node, operands_ready = pending.pop()
        if operands_ready:
            right = results.pop()
            left = results.pop()
            results.append(builder.binary(_BINARY_OPCODES[node.op], left, right))
            continue
        _require_i64(getattr(node, "ty", None), node, f"{type(node).__name__} expression")
        if isinstance(node, pa.Name):
            if node.ident not in parameters:
                raise ProjectionError(
                    f"{_location(node)}name {node.ident!r} is not a parameter; "
                    "a global can be rebound at run time"
                )
            results.append(parameters[node.ident])
        elif isinstance(node, pa.IntLit):
            value = node.value
            if type(value) is not int or not _I64_MIN <= value < _I64_END:
                raise ProjectionError(f"{_location(node)}literal {value!r} does not fit pcc.i64")
            results.append(builder.literal("i64", value))
        elif isinstance(node, pa.BinOp):
            if node.op not in _BINARY_OPCODES:
                raise ProjectionError(
                    f"{_location(node)}operator {node.op!r} is not a wrapping pcc.i64 operation"
                )
            # Python evaluates the left operand first; keep that order.
            pending.append((node, True))
            pending.append((node.rhs, False))
            pending.append((node.lhs, False))
        else:
            raise ProjectionError(
                f"{_location(node)}{type(node).__name__} has no structured operation"
            )
    (result,) = results
    return result


def project_function(function) -> Function:
    """Return the structured value of one typed ``pcc.i64`` function."""
    if not isinstance(function, pa.FuncDef):
        raise ProjectionError("expected a typed function definition")
    where = _location(function)
    label = f"function {function.name!r}"
    if function.is_async or function.is_method or function.decorators:
        raise ProjectionError(f"{where}{label} must be a plain undecorated module function")
    if not function.has_return_annotation:
        raise ProjectionError(f"{where}{label} needs an explicit pcc.i64 return annotation")
    _require_i64(function.return_ty, function, f"{label} return")
    builder = Builder()
    parameters: dict[str, int] = {}
    for arg in function.args:
        # The native parser keeps '/' as an unnamed pos_only separator.
        if arg.kind == "pos_only" and not arg.name:
            continue
        if arg.kind not in _POSITIONAL_KINDS or arg.has_default or arg.default is not None:
            raise ProjectionError(
                f"{where}{label} parameter {arg.name!r} must be positional without a default"
            )
        if arg.name in parameters:
            raise ProjectionError(f"{where}{label} has duplicate parameter {arg.name!r}")
        _require_i64(arg.annotation, function, f"{label} parameter {arg.name!r}")
        parameters[arg.name] = builder.argument("i64")
    body = function.body
    if len(body) != 1 or not isinstance(body[0], pa.Return) or body[0].value is None:
        raise ProjectionError(f"{where}{label} body must be a single return of an expression")
    projected = builder.finish(_project_expression(body[0].value, parameters, builder))
    verify(projected)
    return projected


def project_module_function(module, name: str) -> Function:
    """Project the only module-level definition of ``name``."""
    matches = [stmt for stmt in module.body if isinstance(stmt, pa.FuncDef) and stmt.name == name]
    if len(matches) != 1:
        raise ProjectionError(
            f"expected one module-level definition of {name!r}, found {len(matches)}"
        )
    return project_function(matches[0])
