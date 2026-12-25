"""Exact source projection for the ordinary Count read and owner protocol."""
import ast
from pathlib import Path
from pcc.proof import extract_go_byte_owner as owner
from pcc.proof import extract_go_byte_compare as compare

ROOT = Path(__file__).resolve().parents[2]
EMITTER = ROOT / "pcc/frontends/go/native_byte_count.py"
LOWERER = ROOT / "pcc/frontends/go/byte_count_group.py"
OUTPUT = Path(__file__).with_name("go_byte_count_source.py")


def translate(emitter=EMITTER, lowerer=LOWERER):
    if compare.OUTPUT.read_text() != compare.translate():
        raise ValueError("Count requires unchanged source-bound full-byte owner protocol")
    fns = owner.functions(emitter)
    loop = fns["emit_count_loop"]
    owner.require_exact(loop, '''i64 = ir.IntType(64)
zero, one = ir.Constant(i64, 0), ir.Constant(i64, 1)
origin = b.block
check = function.append_basic_block("count_check")
read = function.append_basic_block("count_read")
done = function.append_basic_block("count_done")
b.branch(check)
b.position_at_end(check)
index = b.phi(i64)
total = b.phi(i64)
index.add_incoming(zero, origin)
total.add_incoming(zero, origin)
b.cbranch(b.icmp_unsigned("<", index, length), read, done)
b.position_at_end(read)
value = b.load(b.gep(payload, [index]))
increment = b.select(b.icmp_unsigned("==", value, needle), one, zero)
following = b.add(index, one)
counted = b.add(total, increment)
b.branch(check)
index.add_incoming(following, read)
total.add_incoming(counted, read)
b.position_at_end(done)
b.ret(total)''')
    owner.require_exact(fns["emit_count_string_body"], '''b = ir.IRBuilder(function.append_basic_block("entry"))
string, needle = function.args
payload, length = b.extract_value(string, 0), b.extract_value(string, 1)
emit_count_loop(function, b, payload, length, needle)''')
    emit = fns["emit_locked_count"]
    branch = [x for x in ast.walk(emit) if isinstance(x, ast.If) and ast.unparse(x.test) == "name == 'Count'"]
    if len(branch) != 1:
        raise ValueError("Count managed entry changed")
    owner.require_run(branch[0].body, text='''count = ir.Function(module, ir.FunctionType(i64, [pointer]), "pcc_rt_managed_element_count")
data = ir.Function(module, ir.FunctionType(pointer, [pointer]), "pcc_rt_managed_data")
fn = ir.Function(module, ir.FunctionType(i64, [pointer, i8]), symbol)
handle, needle = fn.args
b = ir.IRBuilder(fn.append_basic_block("entry"))
empty = fn.append_basic_block("empty")
setup = fn.append_basic_block("nonempty")
length = b.call(count, [handle])
b.cbranch(b.icmp_unsigned("==", length, ir.Constant(i64, 0)), empty, setup)
b.position_at_end(empty)
b.ret(ir.Constant(i64, 0))
b.position_at_end(setup)
payload = b.call(data, [handle])
emit_count_loop(fn, b, payload, length, needle)''')
    if sorted(compare.call_shapes(emit, "b", "call")) != sorted(["b.call(count, [handle])", "b.call(data, [handle])"]) or compare.call_shapes(emit, "b", "store"):
        raise ValueError("Count managed owner must be only read, not retain or mutate")
    methods = owner.functions(lowerer, "_ByteCountLowerer")
    if set(methods) != {"lower", "statement"}:
        raise ValueError("Count must inherit the checked acquisition/bounds/retirement methods")
    classes = [n for n in ast.parse(Path(lowerer).read_text()).body if isinstance(n, ast.ClassDef) and n.name == "_ByteCountLowerer"]
    if len(classes) != 1 or [ast.unparse(v) for v in classes[0].bases] != ["_ByteCompareLowerer"]:
        raise ValueError("Count caller's source-bound inherited owner methods changed")
    owner.require_run(methods["lower"].body, text='''self.lower_body(self.entry)
return self.module''')
    terminal = methods["statement"].body[0]
    if not isinstance(terminal, ast.If):
        raise ValueError("Count final call differs")
    owner.require_run(terminal.body, text='''args = [self.owner_operand(expr.args[0]), self.expression(expr.args[1])]
result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)
self.retire()
self.builder.ret(result)
return''')
    if ast.unparse(methods["statement"].body[-1]) != "super().statement(statement)":
        raise ValueError("Count acquisition/store route differs")
    selected = [(name, fns[name]) for name in ("emit_count_loop", "emit_count_string_body", "emit_locked_count")]
    selected += [("byte_count_group." + name, methods[name]) for name in ("lower", "statement")]
    header = '''"""Projected Count owner/read states; generated, do not edit.

Premises: existing source-bound allocator creates registered initialized
full byte owners and serialized live backing. Static string backing is an
ordinary immutable descriptor. No proof of general slice lifetimes.
"""
from pcc.proof.go_byte_compare_source import Owners, Pair, borrowed_compare, registered_left, retired, roots
from pcc.proof.runtime import Bool, Nat, suc

'''
    for name, node in selected:
        header += "# " + name + " " + owner.digest(node) + "\n"
    return header + '''
def advance_count(total: Nat, matched: Bool) -> Nat:
    return suc(total) if matched else total

def begin_count(base: Nat, acquired: Bool) -> Owners:
    return registered_left(base, acquired)

def borrowed_count(base: Nat, acquired: Bool) -> Owners:
    return Pair(base, acquired, False)
'''


if __name__ == "__main__":
    OUTPUT.write_text(translate())
