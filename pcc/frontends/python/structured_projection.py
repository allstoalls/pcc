"""Project an eligible typed Python function into the structured IR layer.

It reads the typed py_ast produced by ``parse_and_lift`` and
``infer_module`` and returns a verified ``pcc.ir.structured.model.Function``
describing the value of the function body. Ordinary code generation embeds
single-return arithmetic expressions in the existing function. The broader
control-flow subset remains available to explicit callers.

Only explicit ``pcc.i64`` lanes qualify. Their ``+``, ``-`` and ``*`` wrap
modulo 2**64, as the plain LLVM ``add``, ``sub`` and ``mul`` of the existing
route do. An ordinary ``int`` keeps Python's arbitrary precision and is
refused. So are ``pcc.u64`` (its comparisons would need unsigned predicates),
other operators, unary operators, calls, names other than parameters and
assigned locals, defaults and decorators.

A body consists of assignments to local names, ``if``, ``while``, ``pass`` and
``return``. A condition is one comparison of two ``pcc.i64`` lanes. Truth
tests, ``and``, ``or``, chained comparisons, ``break``, ``continue`` and a loop
``else`` are refused. So are a local that may be unassigned where it is read,
a path that ends without ``return`` and statements after one.

The result covers the arithmetic only. Argument conversion at the object
boundary (an out-of-range ``int`` raises OverflowError), recursion
accounting, safepoints and frames remain with the existing route. A consumer
that replaces the emitted function has to preserve them.
"""

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.types import IntType
from pcc.ir.structured.model import Builder, Edge, Function

_I64_MIN = -(1 << 63)
_I64_END = 1 << 63
_BINARY_OPCODES = {"+": "add", "-": "sub", "*": "mul"}
_PREDICATES = {"==": "eq", "!=": "ne", "<": "slt", "<=": "sle", ">": "sgt", ">=": "sge"}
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
        reason = "is pcc.u64; unsigned comparisons are not projected"
    else:
        reason = f"has type {name}; only pcc.i64 qualifies"
    raise ProjectionError(f"{_location(node)}{what} {reason}")


def _project_expression(root, names: dict, builder: Builder) -> int:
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
            if node.ident not in names:
                raise ProjectionError(
                    f"{_location(node)}name {node.ident!r} is not a parameter or a local "
                    "assigned on every path; a global can be rebound at run time"
                )
            results.append(names[node.ident])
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


def _project_condition(node, names: dict, builder: Builder) -> int:
    if not isinstance(node, pa.Compare) or node.op not in _PREDICATES:
        what = f"operator {node.op!r}" if isinstance(node, pa.Compare) else type(node).__name__
        raise ProjectionError(
            f"{_location(node)}{what} is not one comparison of two pcc.i64 lanes"
        )
    left = _project_expression(node.lhs, names, builder)
    right = _project_expression(node.rhs, names, builder)
    return builder.compare(_PREDICATES[node.op], left, right)


def _assigned_name(target, node) -> str:
    if not isinstance(target, pa.Name):
        raise ProjectionError(f"{_location(node)}only a local name can be assigned")
    return target.ident


def _assigned_names(statements) -> set[str]:
    names = set()
    for node in statements:
        if isinstance(node, pa.Assign):
            names.update(target.ident for target in node.targets if isinstance(target, pa.Name))
        elif isinstance(node, pa.AugAssign) and isinstance(node.target, pa.Name):
            names.add(node.target.ident)
        elif isinstance(node, (pa.If, pa.While)):
            names |= _assigned_names(node.body) | _assigned_names(node.else_body)
    return names


def _project_assignment(node, names: dict, builder: Builder) -> None:
    if isinstance(node, pa.AugAssign):
        name = _assigned_name(node.target, node)
        operation = pa.BinOp(
            span=node.span, ty=node.target.ty, op=node.op.removesuffix("="),
            lhs=node.target, rhs=node.value,
        )
        names[name] = _project_expression(operation, names, builder)
        return
    if len(node.targets) != 1 or not node.has_value:
        raise ProjectionError(f"{_location(node)}an assignment needs one target and a value")
    name = _assigned_name(node.targets[0], node)
    _require_i64(node.targets[0].ty, node, f"local {name!r}")
    if node.annotation is not None:
        _require_i64(node.annotation, node, f"local {name!r}")
    names[name] = _project_expression(node.value, names, builder)


def _project_if(node, names: dict, builder: Builder) -> dict | None:
    condition = _project_condition(node.cond, names, builder)
    head = builder.block
    builder.begin()
    taken = builder.block
    after_taken = _project_statements(node.body, dict(names), builder)
    taken_end = builder.block
    builder.begin()
    otherwise = builder.block
    after_otherwise = _project_statements(node.else_body, dict(names), builder)
    otherwise_end = builder.block
    builder.branch(head, condition, Edge(taken), Edge(otherwise))
    if after_taken is None:
        return after_otherwise
    if after_otherwise is None:
        builder.begin()
        builder.jump(taken_end, builder.block)
        return after_taken
    # A name assigned on one path only may be unassigned afterwards.
    merged = {name: value for name, value in after_taken.items() if name in after_otherwise}
    changed = [name for name in merged if merged[name] != after_otherwise[name]]
    parameters = builder.begin(*["i64"] * len(changed))
    builder.jump(taken_end, builder.block, *(after_taken[name] for name in changed))
    builder.jump(otherwise_end, builder.block, *(after_otherwise[name] for name in changed))
    merged.update(zip(changed, parameters))
    return merged


def _project_while(node, names: dict, builder: Builder) -> dict:
    if node.else_body:
        raise ProjectionError(f"{_location(node)}a loop else has no structured form")
    assigned = _assigned_names(node.body)
    carried = [name for name in names if name in assigned]
    before = builder.block
    inside = dict(names)
    inside.update(zip(carried, builder.begin(*["i64"] * len(carried))))
    header = builder.block
    builder.jump(before, header, *(names[name] for name in carried))
    condition = _project_condition(node.cond, inside, builder)
    builder.begin()
    body = builder.block
    after = _project_statements(node.body, dict(inside), builder)
    if after is not None:
        builder.jump(builder.block, header, *(after[name] for name in carried))
    builder.begin()
    builder.branch(header, condition, Edge(body), Edge(builder.block))
    # The loop may run zero times, so names first assigned inside stay unknown.
    return inside


def _project_statements(statements, names: dict, builder: Builder) -> dict | None:
    """Return the names assigned at the end, or None when every path returned."""
    for position, node in enumerate(statements):
        if isinstance(node, pa.Return) and node.value is not None:
            builder.ret(builder.block, _project_expression(node.value, names, builder))
            after = None
        elif isinstance(node, (pa.Assign, pa.AugAssign)):
            _project_assignment(node, names, builder)
            after = names
        elif isinstance(node, pa.If):
            after = _project_if(node, names, builder)
        elif isinstance(node, pa.While):
            after = _project_while(node, names, builder)
        elif isinstance(node, pa.Pass):
            after = names
        else:
            raise ProjectionError(
                f"{_location(node)}{type(node).__name__} statement has no structured form"
            )
        if after is None:
            if position + 1 != len(statements):
                following = statements[position + 1]
                raise ProjectionError(f"{_location(following)}statement is unreachable")
            return None
        names = after
    return names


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
    if _project_statements(function.body, parameters, builder) is not None:
        raise ProjectionError(f"{where}{label} must return a value on every path")
    return builder.finish()


def project_module_function(module, name: str) -> Function:
    """Project the only module-level definition of ``name``."""
    matches = [stmt for stmt in module.body if isinstance(stmt, pa.FuncDef) and stmt.name == name]
    if len(matches) != 1:
        raise ProjectionError(
            f"expected one module-level definition of {name!r}, found {len(matches)}"
        )
    return project_function(matches[0])
