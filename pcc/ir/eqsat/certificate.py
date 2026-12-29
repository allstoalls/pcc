"""Translation validation for a single pure structured integer expression.

The search graph, its unions, rules and cost choices do not enter the checker.
The same executable accepts() that pcc.proof checks in eqsat.sound runs here.
Only load the proof library when a replacement could actually be published.
"""

from dataclasses import dataclass

from pcc.ir.structured.effects import permits
from pcc.ir.structured.model import Function, WIDTHS, verify


# Each bound protects a different expansion: SSA to trees, and multiplication
# of sums to a polynomial. A small DAG of repeated squares can exceed either.
MAX_DEFINITIONS = 48
MAX_TREE = 96
MAX_TERMS = 24


@dataclass(frozen=True)
class Certificate:
    dtype: str
    arity: int
    terms: tuple[tuple[int, tuple[int, ...]], ...]


def admitted(fn: Function) -> bool:
    verify(fn)
    if fn.blocks or len(fn.operations) > MAX_DEFINITIONS:
        return False
    dtype = fn.operations[fn.result].dtype
    sizes = []
    terms = []
    for op in fn.operations:
        if op.dtype != dtype or dtype not in ("i8", "i16", "i32", "i64"):
            return False
        if op.opcode == "arg":
            sizes.append(1)
            terms.append(1)
            continue
        if not permits("erase", op.opcode) or not permits("duplicate", op.opcode):
            return False
        if op.opcode == "const":
            sizes.append(1)
            terms.append(1)
            continue
        if op.opcode not in ("add", "sub", "mul"):
            return False
        a, b = op.operands
        size = sizes[a] + sizes[b] + (3 if op.opcode == "sub" else 1)
        count = terms[a] * terms[b] if op.opcode == "mul" else terms[a] + terms[b]
        if size > MAX_TREE or count > MAX_TERMS:
            return False
        sizes.append(size)
        terms.append(count)
    return True


def _term(fn, mask):
    from pcc.proof.ring import At, Num, Plus, Times

    values = []
    for index, op in enumerate(fn.operations):
        if op.opcode == "arg":
            value = At(index)
        elif op.opcode == "const":
            value = Num(op.value & mask)
        else:
            a, b = op.operands
            if op.opcode == "add":
                value = Plus(values[a], values[b])
            elif op.opcode == "mul":
                value = Times(values[a], values[b])
            elif op.opcode == "sub":
                value = Plus(values[a], Times(Num(mask), values[b]))
            else:
                raise ValueError("unproved opcode")
        values.append(value)
    return values[fn.result]


def _signature(fn):
    return fn.operations[fn.result].dtype, sum(op.opcode == "arg" for op in fn.operations)


def certificate(fn: Function) -> Certificate:
    """Produce a witness. The checker reconstructs both terms from the actual IR."""
    if not admitted(fn):
        raise ValueError("expression outside the fixed-width certificate domain")
    from pcc.proof.eqsat import normal

    dtype, arity = _signature(fn)
    mask = (1 << WIDTHS[dtype]) - 1
    terms = normal(_term(fn, mask), mask)
    return Certificate(dtype, arity, tuple((n, tuple(indices)) for n, indices in terms))


def check(original: Function, replacement: Function, cert: Certificate) -> bool:
    if type(cert) is not Certificate or type(cert.arity) is not int or type(cert.dtype) is not str:
        return False
    if not admitted(original) or not admitted(replacement):
        return False
    signature = _signature(original)
    if _signature(replacement) != signature or signature != (cert.dtype, cert.arity):
        return False
    if type(cert.terms) is not tuple or len(cert.terms) > MAX_TERMS:
        return False
    mask = (1 << WIDTHS[cert.dtype]) - 1
    terms = []
    for item in cert.terms:
        if type(item) is not tuple or len(item) != 2:
            return False
        n, indices = item
        if type(n) is not int or not 0 < n <= mask or type(indices) is not tuple or len(indices) > MAX_TREE:
            return False
        if any(type(i) is not int or not 0 <= i < cert.arity for i in indices):
            return False
        terms.append((n, list(indices)))
    from pcc.proof.eqsat import accepts

    return accepts(_term(original, mask), _term(replacement, mask), terms, mask)
