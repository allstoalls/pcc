"""Lower a closed, folded expression to a shaped i32 Kernel IR fill."""

from pcc.ir.optimization.integer_fold_contract import signed_value
from pcc.kernel_ir.ir import (
    BufferParam, KernelFunc, KernelModule, KernelOp, ScalarType, validate_kernel,
)

from .model import Function, verify


def lower_fill(function: Function, shape: tuple[int, int]) -> KernelModule:
    verify(function)
    if (type(shape) is not tuple or len(shape) != 2
            or any(type(n) is not int or n <= 0 for n in shape)
            or shape[0] * shape[1] >= 1 << 32):
        raise ValueError("expected a positive rank-two shape with a u32 element count")
    if function.blocks:
        raise ValueError("kernel fill requires a constant expression without control flow")
    result = function.operations[function.result]
    if result.dtype != "i32" or any(op.opcode != "const" for op in function.operations):
        raise ValueError("kernel fill requires a closed constant i32 expression")
    out = BufferParam("out", ScalarType.I32, rank=2, shape=shape)
    fill = KernelOp("fill", ("out",), {"value": signed_value(result.value, 32)})
    threads = 32
    blocks = (shape[0] * shape[1] + threads - 1) // threads
    kernel = KernelFunc("fill_matrix", params=(out,), body=(fill,), grid=(blocks,), threads=threads)
    return validate_kernel(KernelModule("structured", funcs=(kernel,)))
