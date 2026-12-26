"""Lower a verified scalar function through PCC's existing CPU builder."""

from pcc.ir import ir
from pcc.ir.optimization.integer_fold_contract import signed_value, unsigned_value

from .model import COMPARISONS, Function, WIDTHS, verify

_RELATIONS = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}


def _constant(ty: ir.Type, dtype: str, value: int) -> ir.Constant:
    # The IR spells a true condition as 1, not as a signed -1.
    spell = unsigned_value if dtype == "i1" else signed_value
    return ir.Constant(ty, spell(value, WIDTHS[dtype]))


def _emit_scalar(builder, op, ty, values):
    if op.opcode == "const":
        return _constant(ty, op.dtype, op.value)
    lhs, rhs = op.operands
    left, right = values[lhs], values[rhs]
    if op.opcode == "add":
        return builder.add(left, right)
    if op.opcode == "sub":
        return builder.sub(left, right)
    if op.opcode == "mul":
        return builder.mul(left, right)
    if op.opcode in COMPARISONS:
        compare = builder.icmp_unsigned if op.opcode[0] == "u" else builder.icmp_signed
        return compare(_RELATIONS[op.opcode[-2:]], left, right)
    raise ValueError(f"no CPU lowering for {op.opcode}")


def emit_expression(function: Function, builder: ir.IRBuilder, arguments) -> ir.Value:
    """Emit one verified expression in the caller's block, leaving its exit to the caller."""
    verify(function)
    if function.blocks:
        raise ValueError("an embedded expression must have a single block")
    params = [op for op in function.operations if op.opcode == "arg"]
    if len(params) != len(arguments):
        raise ValueError("expression argument count mismatch")
    for op, argument in zip(params, arguments):
        if not isinstance(argument.type, ir.IntType) or argument.type.width != WIDTHS[op.dtype]:
            raise ValueError(f"expression argument must have type {op.dtype}")
    values = list(arguments)
    for op in function.operations[len(params):]:
        values.append(_emit_scalar(builder, op, ir.IntType(WIDTHS[op.dtype]), values))
    return values[function.result]


def lower_cpu(function: Function, target: str) -> ir.Module:
    verify(function)
    module = ir.Module("structured")
    module.triple = target
    operations, blocks = function.operations, function.body()
    types = [ir.IntType(WIDTHS[op.dtype]) for op in operations]
    args = [ty for op, ty in zip(operations, types) if op.opcode == "arg"]
    result = next(types[block.value] for block in blocks if not block.edges)
    fn = ir.Function(module, ir.FunctionType(result, args), name="evaluate")
    targets = [
        fn.append_basic_block(f"block{index}" if index else "entry")
        for index in range(len(blocks))
    ]
    builder = ir.IRBuilder(targets[0])
    values = []
    for index, block in enumerate(blocks):
        builder.position_at_end(targets[index])
        for op, ty in zip(operations[len(values):block.end], types[len(values):block.end]):
            if op.opcode == "arg":
                value = fn.args[len(values)]
            elif op.opcode == "param":
                value = builder.phi(ty)
            else:
                value = _emit_scalar(builder, op, ty, values)
            values.append(value)
        if not block.edges:
            builder.ret(values[block.value])
        elif block.value is None:
            builder.branch(targets[block.edges[0].target])
        else:
            taken, otherwise = (targets[edge.target] for edge in block.edges)
            builder.cbranch(values[block.value], taken, otherwise)
    # An argument can be defined after the parameter it feeds.
    for index, block in enumerate(blocks):
        for edge in block.edges:
            start = blocks[edge.target - 1].end
            for offset, argument in enumerate(edge.arguments):
                values[start + offset].add_incoming(values[argument], targets[index])
    return module
