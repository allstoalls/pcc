"""Source projection for the finite full-byte comparison owner and read loop."""
from pathlib import Path
import ast
from pcc.proof import extract_go_byte_owner as owner

ROOT = Path(__file__).resolve().parents[2]
EMITTER = ROOT / "pcc/frontends/go/native_byte_compare.py"
LOWERER = ROOT / "pcc/frontends/go/byte_compare_group.py"
RUNTIME = ROOT / "pcc/runtime/py/py_shared_managed.py"
OUTPUT = Path(__file__).with_name("go_byte_compare_source.py")


def call_shapes(node, receiver, method):
    return [ast.unparse(item) for item in ast.walk(node) if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Attribute) and item.func.attr == method
            and ast.unparse(item.func.value) == receiver]


def translate(emitter=EMITTER, lowerer=LOWERER, runtime=RUNTIME):
    if owner.OUTPUT.read_text() != owner.translate():
        raise ValueError("Go Compare existing byte allocation proof projection differs")
    emit = owner.functions(emitter)["emit_locked_compare"]
    methods = owner.functions(lowerer, "_ByteCompareLowerer")
    rt = owner.functions(runtime)
    owner.require_run(emit.body, text='''alen, blen = b.call(count, [left]), b.call(count, [right])
extent = b.select(b.icmp_unsigned("<", alen, blen), alen, blen)
b.cbranch(b.icmp_unsigned("!=", extent, zero), setup, lengths)
b.position_at_end(setup)
a, z = b.call(data, [left]), b.call(data, [right])
b.branch(check)
b.position_at_end(check)
index = b.phi(i64)
index.add_incoming(zero, setup)
b.cbranch(b.icmp_unsigned("<", index, extent), read, lengths)
b.position_at_end(read)
x, y = b.load(b.gep(a, [index])), b.load(b.gep(z, [index]))
b.cbranch(b.icmp_unsigned("==", x, y), step, mismatch)
b.position_at_end(step)
next_index = b.add(index, one)
b.branch(check)
index.add_incoming(next_index, step)
b.position_at_end(mismatch)
b.ret(b.select(b.icmp_unsigned("<", x, y), minus, one))
b.position_at_end(lengths)
b.ret(b.select(b.icmp_unsigned("<", alen, blen), minus, b.select(b.icmp_unsigned(">", alen, blen), one, zero)))''')
    if (sorted(call_shapes(emit, "b", "call")) != sorted([
            "b.call(count, [left])", "b.call(count, [right])", "b.call(data, [left])", "b.call(data, [right])"])
            or sorted(call_shapes(emit, "b", "load")) != sorted(["b.load(b.gep(a, [index]))", "b.load(b.gep(z, [index]))"])
            or call_shapes(emit, "b", "store")):
        raise ValueError("Go Compare read-only loop call/load/store inventory differs")
    owner.require_run(emit.body, text='''count = ir.Function(module, ir.FunctionType(i64, [ptr]), "pcc_rt_managed_element_count")
data = ir.Function(module, ir.FunctionType(ptr, [ptr]), "pcc_rt_managed_data")
symbol = function_symbol("Compare", BYTEALG_PACKAGE)
function = ir.Function(module, ir.FunctionType(i64, [ptr, ptr]), symbol)''')
    owner.require_run(emit.body, text='''zero, one, minus = (ir.Constant(i64, n) for n in (0, 1, -1))''')
    init = [item for item in ast.walk(methods["lower_body"]) if isinstance(item, ast.If)
            and ast.unparse(item.test) == "symbol.type == _BYTE"]
    if len(init) != 1:
        raise ValueError("Go Compare owner initialization differs")
    owner.require_run(init[0].body, text='''slot = self.builder.alloca(_POINTER, name="compare_owner_" + str(index))
length = self.builder.alloca(_I64, name="compare_length_" + str(index))
self.builder.store(ir.Constant(_POINTER, None), slot)
self.builder.store(ir.Constant(_I64, 0), length)
self.owners[symbol] = (slot, length)''')
    owner.require_exact(methods["retire"], '''for slot, length in reversed(tuple(self.owners.values())):
    self.builder.call(self.drop, [self.builder.load(slot)])
    self.builder.store(ir.Constant(_POINTER, None), slot)
    self.builder.store(ir.Constant(_I64, 0), length)''')
    owner.require_run(methods["acquire"].body, text='''args = self.values(expr.args)
b = self.builder
status = b.call(self.functions[expr.symbol.abi_symbol], [*args, slot, length])
ready = self.function.append_basic_block("compare_acquired")
failed = self.function.append_basic_block("compare_acquire_failed")
b.cbranch(b.icmp_unsigned("==", status, ir.Constant(_I32, 0)), ready, failed)
b.position_at_end(failed)
self.retire()''')
    owner.require_run(methods["store_byte"].body, text='''b.cbranch(b.icmp_unsigned("<", offset, length), ready, failed)
b.position_at_end(failed)
self.retire()
self.builtin_io.string_bounds_panic(offset, length, signed=signed, mode="index")
b.position_at_end(ready)
owner = b.load(slot)
payload = b.call(self.module.globals["pcc_rt_managed_data"], [owner])
b.store(byte, b.gep(payload, [offset]))''')
    finish = [item for item in methods["statement"].body if isinstance(item, ast.If)
              and ast.unparse(item.test) == "statement.kind == 'return' and len(statement.exprs) == 1"]
    if len(finish) != 1:
        raise ValueError("Go Compare final result route differs")
    owner.require_run(finish[0].body, text='''args = [self.owner_operand(arg) for arg in expr.args]
result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)
self.retire()
self.builder.ret(result)
return''')
    owner.require_exact(rt["pcc_rt_managed_data"], '''if ptr_is_null(handle):
    return null()
obj = load_ptr(handle, H_OBJECT)
return ptr_add(obj, load_i64(_metadata(obj), M_DATA_OFFSET))''')
    owner.require_exact(rt["pcc_rt_managed_element_count"], '''if ptr_is_null(handle):
    return 0
return load_i64(_metadata(load_ptr(handle, H_OBJECT)), M_COUNT)''')
    selected = [("native_byte_compare.emit_locked_compare", emit)]
    selected += [("byte_compare_group." + name, methods[name]) for name in
                 ("lower", "lower_body", "retire", "acquire", "owner_operand", "store_byte", "statement")]
    selected += [("py_shared_managed." + name, rt[name]) for name in
                 ("pcc_rt_managed_element_count", "pcc_rt_managed_data", "pcc_rt_managed_drop")]
    header = '''"""Projected full byte comparison read/owner states; generated, do not edit.

Existing registered allocation, serialized live handles and their stable
storage are premises. The comparison borrows both cells without publication;
only the existing caller retires distinct acquisitions. No GC claim beyond
that source-bound conditional protocol is made here.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat, suc

'''
    for name, node in selected:
        header += "# " + name + " " + owner.digest(node) + "\n"
    return header + '''
class Owners(Data):
    pass

@dataclass(frozen=True)
class Pair(Owners):
    baseline: Nat
    left: Bool
    right: Bool

def roots(state: Owners) -> Nat:
    match state:
        case Pair(base, left, right):
            return suc(suc(base)) if left and right else suc(base) if left or right else base

def registered_left(base: Nat, success: Bool) -> Owners:
    return Pair(base, success, False)

def registered_right(state: Owners, success: Bool) -> Owners:
    match state:
        case Pair(base, left, _):
            return Pair(base, left, success)

def borrowed_compare(state: Owners) -> Owners:
    return state

def retired(state: Owners) -> Owners:
    match state:
        case Pair(base, _, _):
            return Pair(base, False, False)

def extent(a: Nat, b: Nat) -> Nat:
    return a if a < b else b
'''


if __name__ == "__main__":
    OUTPUT.write_text(translate())
