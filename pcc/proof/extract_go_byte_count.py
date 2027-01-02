"""Exact source projection for the ordinary Count read and owner protocol.

One fixed Go function goes through the ordinary analyzer and lowerer. Their
general code is not part of the projection: the function that they emit for it
is, so a change for other programs leaves the projection as it is.
"""
import ast
from pathlib import Path
from pcc.frontends.go import native_byte_count
from pcc.proof import extract_go_byte_owner as owner
from pcc.proof import extract_go_byte_compare as compare

ROOT = Path(__file__).resolve().parents[2]
EMITTER = ROOT / "pcc/frontends/go/native_byte_count.py"
LOWERER = ROOT / "pcc/frontends/go/byte_count_group.py"
ORDINARY = ROOT / "pcc/frontends/go/lowering.py"
SEMA = ROOT / "pcc/frontends/go/sema.py"
UPSTREAM = ROOT / "tests/go/upstream/go1.27.3"
OUTPUT = Path(__file__).with_name("go_byte_count_source.py")


def emitted():
    """What the analyzer and the lowerer make of Go's own ``countGeneric``."""
    original, assembly = ((UPSTREAM / name).read_bytes() for name in
                          (native_byte_count.COUNT_SOURCE, native_byte_count.COUNT_ASSEMBLY))
    _, function = native_byte_count.emit_original_count_fallback(original, assembly, target=native_byte_count.TRIPLE)
    return function.render()


def translate(emitter=EMITTER, lowerer=LOWERER, ordinary=ORDINARY, sema=SEMA):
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
    owner.require_run(branch[0].body, text='''module, fallback = emit_original_count_fallback(original, assembly, target=target)
fn = ir.Function(module, ir.FunctionType(i64, [pointer, i8]), symbol)
handle, needle = fn.args
b = ir.IRBuilder(fn.append_basic_block("entry"))
b.ret(b.call(fallback, [handle, needle]))''')
    if compare.call_shapes(emit, "b", "call") != ["b.call(fallback, [handle, needle])"] or compare.call_shapes(emit, "b", "store"):
        raise ValueError("Count entry must delegate to untouched owned scalar fallback")
    owner.require_run(fns["emit_original_count_fallback"].body, text='''program, _, _ = locked_count_declarations(original, assembly, target=target)
proof = checked_count_fallback(program, original, assembly, target=target)
chosen = Program(program.token, [proof.function], [])
analyzer = Analyzer(chosen, require_main=False, package_path=BYTEALG_PACKAGE,
                    managed_count_fallback=proof)
analyzer.analyze()
validate_value_types(chosen)
validate_pointer_flow(chosen)
lowerer = Lowerer(chosen, target, "go_bytealg_count")
module = lowerer.lower()
fallback = module.globals[proof.function.abi_symbol]
fallback.linkage = "internal"
return module, fallback''')
    # The source gate binds these exact source bytes and ASM, the checked AST
    # recognizes the original three-statement count body and scalar equality.
    check = fns["checked_count_fallback"]
    if ast.unparse(check.body[-1]) != "return CountFallbackProof(fn, loop.exprs[0], original, assembly, target)":
        raise ValueError("Count original source range identity changed")
    owner.require_run(check.body, text="locked_count_declarations(original, assembly, target=target)\nmatches = [fn for fn in program.functions if fn.token.text == 'countGeneric']")
    lower_methods = owner.functions(ordinary, "Lowerer")
    capture = lower_methods["managed_count_range_inputs"]
    owner.require_exact(capture, '''proof = self.source_function.managed_count_fallback
if proof is None or ranged is not proof.range_expr or ranged.symbol is not self.source_function.parameters[0]:
    raise ValueError("unproved managed Count fallback range")
b = self.builder
pointer, i64 = ir.IntType(8).as_pointer(), ir.IntType(64)
count = ir.Function(self.module, ir.FunctionType(i64, [pointer]), "pcc_rt_managed_element_count")
data = ir.Function(self.module, ir.FunctionType(pointer, [pointer]), "pcc_rt_managed_data")
owner = b.load(self.slots[ranged.symbol])
limit = b.call(count, [owner])
origin = b.block
get = self.function.append_basic_block("count_fallback_data")
ready = self.function.append_basic_block("count_fallback_range_ready")
b.cbranch(b.icmp_unsigned("!=", limit, ir.Constant(i64, 0)), get, ready)
b.position_at_end(get)
payload = b.call(data, [owner])
b.branch(ready)
b.position_at_end(ready)
backing = b.phi(pointer)
backing.add_incoming(ir.Constant(pointer, None), origin)
backing.add_incoming(payload, get)
return limit, backing''')
    ranges = [node for node in ast.walk(lower_methods["statement"]) if isinstance(node, ast.If)
              and ast.unparse(node.test) == "kind == 'range'"]
    if len(ranges) != 1:
        raise ValueError("Count original typed range changed")
    ranged = ranges[0]
    owner.require_run(ranged.body, text="managed_count = ranged.kind == 'managed_count_range'\nif managed_count:\n    limit, data = self.managed_count_range_inputs(ranged)" + (
        "\nelif statement.evaluate_range or not array_range:\n"
        "    value = self.expression(ranged)\n"
        "    if uses_element and not span_range:\n"
        "        self.builder.store(value, self.temps[id(ranged)])"))
    owner.require_run(ranged.body, text='''self.builder.branch(check)
self.builder.position_at_end(check)
index = self.builder.load(index_slot)
compare = (self.builder.icmp_signed if not (span_range or array_range) and integer_signed(ranged.type)
           else self.builder.icmp_unsigned)
self.builder.cbranch(compare("<", index, limit), body, done)
self.builder.position_at_end(body)''')
    reads = [n for n in ast.walk(ranged) if isinstance(n, ast.If)
             and ast.unparse(n.test) == "span_range"]
    if len(reads) != 1:
        raise ValueError("Count loop must read the existing byte span only after the bounds check")
    owner.require_run(reads[0].body, text="address = self.span_element_address(data, dtype.element, index)")
    owner.require_run(ranged.body, text='''self.builder.position_at_end(post)
self.builder.store(self.builder.add(index, ir.Constant(index_type, 1)), index_slot)
self.builder.branch(check)
self.builder.position_at_end(done)
return''')
    owner.require_exact(lower_methods["span_element_address"], "return data if zero_sized(element_type) else self.builder.gep(data, [index])")
    # Keep the exact typed storage/read dispatch and the checked scalar body
    # projection in the hash inventory, without changing the underlying proof
    # assumptions about initialized live owner data.
    semantic = owner.functions(sema, "Analyzer")
    if "ranged is count_fallback.range_expr" not in ast.unparse(semantic["statement"]):
        raise ValueError("Count fallback ordinary semantic range identity changed")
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
    selected = [(name, fns[name]) for name in ("checked_count_fallback", "emit_original_count_fallback",
        "emit_count_loop", "emit_count_string_body", "emit_locked_count")]
    selected += [("Lowerer.managed_count_range_inputs", capture), ("Lowerer.range", ranged),
                 ("Lowerer.span_element_address", lower_methods["span_element_address"])]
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
    header += "#\n# What the ordinary lowerer emits for countGeneric:\n"
    header += "".join(("# " + line).rstrip() + "\n" for line in emitted().rstrip().split("\n"))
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
