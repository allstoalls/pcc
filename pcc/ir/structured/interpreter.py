"""Bounded scalar reference execution. Results are unsigned bit patterns."""

from .model import Function, WIDTHS, verify


def execute(function: Function, arguments: tuple[int, ...], *, budget: int = 4096) -> int:
    if len(function.operations) > budget:
        raise ValueError("operation budget exceeded")
    verify(function)
    if len(arguments) != sum(op.opcode == "arg" for op in function.operations):
        raise ValueError("argument count mismatch")
    values = []
    for op in function.operations:
        width = WIDTHS[op.dtype]
        if op.opcode == "arg":
            value = arguments[len(values)]
            if type(value) is not int or not -(1 << (width - 1)) <= value < 1 << width:
                raise ValueError(f"argument outside {op.dtype}")
        elif op.opcode == "const":
            value = op.value
        else:
            left, right = op.operands
            if op.opcode == "add":
                value = values[left] + values[right]
            elif op.opcode == "sub":
                value = values[left] - values[right]
            elif op.opcode == "mul":
                value = values[left] * values[right]
            else:
                raise ValueError(f"no reference execution for {op.opcode}")
        values.append(value & ((1 << width) - 1))
    return values[function.result]
