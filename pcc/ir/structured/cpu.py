"""Lower a verified scalar function through PCC's existing CPU builder."""

from pcc.ir import ir
from pcc.ir.optimization.integer_fold_contract import signed_value

from .model import Function, WIDTHS, verify


def lower_cpu(function: Function, target: str) -> ir.Module:
    verify(function)
    module = ir.Module("structured")
    module.triple = target
    types = [ir.IntType(WIDTHS[op.dtype]) for op in function.operations]
    args = [ty for op, ty in zip(function.operations, types) if op.opcode == "arg"]
    signature = ir.FunctionType(types[function.result], args)
    fn = ir.Function(module, signature, name="evaluate")
    builder = ir.IRBuilder(fn.append_basic_block("entry"))
    binary = {"add": builder.add, "sub": builder.sub, "mul": builder.mul}
    values = []
    for op, ty in zip(function.operations, types):
        if op.opcode == "arg":
            value = fn.args[len(values)]
        elif op.opcode == "const":
            value = ir.Constant(ty, signed_value(op.value, WIDTHS[op.dtype]))
        elif op.opcode in binary:
            left, right = op.operands
            value = binary[op.opcode](values[left], values[right])
        else:
            raise ValueError(f"no CPU lowering for {op.opcode}")
        values.append(value)
    builder.ret(values[function.result])
    return module
