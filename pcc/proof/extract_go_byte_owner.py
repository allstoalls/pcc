"""Project the source-bound, zero-filled Go byte result owner transfer.

The actual allocator/registry is an unchanged source-bound premise. The
projection checks the new private ABI's failure paths, transfer, and the
ordinary exclusive consumer's retirement. It does not prove general Go
slice aliases, moving GC, machine code, concurrency, or upstream package tests.
"""
import ast
import hashlib
from pathlib import Path

from pcc.proof.long_ways import answered_no

ROOT = Path(__file__).resolve().parents[1]
EMITTER = ROOT / "frontends/go/native_bytealg.py"
LOWERER = ROOT / "frontends/go/scalar_slice_group.py"
SCALAR = ROOT / "frontends/go/scalar_slice_runtime.py"
LIBRARY = ROOT / "frontends/go/standard_library.py"
RUNTIME = ROOT / "runtime/py/py_shared_managed.py"
ALLOCATOR = ROOT / "runtime/py/py_obj.py"
OUTPUT = Path(__file__).with_name("go_byte_owner_source.py")


def functions(path, owner=None):
    tree = ast.parse(Path(path).read_text())
    nodes = tree.body
    if owner is not None:
        nodes = next(n.body for n in nodes if isinstance(n, ast.ClassDef) and n.name == owner)
    return {n.name:n for n in nodes if isinstance(n, ast.FunctionDef)}


def normalized(nodes):
    return [ast.unparse(n) for n in nodes]


def require_run(nodes, *, text):
    actual=normalized(nodes)
    expected=normalized(ast.parse(text).body)
    locations=[i for i in range(len(actual)-len(expected)+1) if actual[i:i+len(expected)]==expected]
    if len(locations)!=1:
        raise ValueError("Go byte owner source projection changed: "+text)
    return locations[0]


def require_exact(node, text):
    body=node.body
    if isinstance(body[0],ast.Expr) and isinstance(body[0].value,ast.Constant):
        body=body[1:]
    if normalized(body)!=normalized(ast.parse(text).body):
        raise ValueError("Go byte owner source projection changed: "+node.name)


def digest(node):
    return hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest()


def translate(emitter=EMITTER, lowerer=LOWERER, runtime=RUNTIME, allocator=ALLOCATOR, library=LIBRARY):
    require_run(ast.parse(Path(emitter).read_text()).body,text="GO_MAX_ALLOC = 1 << 48")
    emit=functions(emitter)["emit_locked_make_no_zero"]
    require_run(emit.body,text="""symbol = function_symbol("MakeNoZero", BYTEALG_PACKAGE)
function = ir.Function(module, ir.FunctionType(i32, [i64, ptr.as_pointer(), i64.as_pointer()]), symbol)
n, owner_out, length_out = function.args""")
    # Require all guards and output writes as one exact contiguous projection.
    # The immutable descriptor and native ABI are independently checked below.
    require_run(emit.body,text="""a, z = b.ptrtoint(owner_out, i64), b.ptrtoint(length_out, i64)
zero = ir.Constant(i64, 0)
distance = b.select(b.icmp_unsigned("<", a, z), b.sub(z, a), b.sub(a, z))
bad = b.or_(b.or_(b.icmp_unsigned("==", a, zero), b.icmp_unsigned("==", z, zero)), b.icmp_unsigned("<", distance, ir.Constant(i64, 8)))
b.cbranch(bad, invalid, length)
b.position_at_end(invalid)
b.ret(ir.Constant(i32, _BAD_LAYOUT))
b.position_at_end(length)
b.cbranch(b.icmp_unsigned(">", n, ir.Constant(i64, GO_MAX_ALLOC)), negative, allocate)
b.position_at_end(negative)
b.ret(ir.Constant(i32, _OVERFLOW))
b.position_at_end(allocate)
temporary = b.alloca(ptr)
status = runtime.allocate(b, "uint8", n, temporary)
b.cbranch(b.icmp_unsigned("==", status, ir.Constant(i32, 0)), publish, failed)
b.position_at_end(failed)
b.ret(status)
b.position_at_end(publish)
b.store(b.load(temporary), owner_out)
b.store(n, length_out)
b.ret(ir.Constant(i32, 0))
return module, symbol""")
    # No other output writes or hidden allocation calls anywhere in the emitter.
    stores=[ast.unparse(n) for n in ast.walk(emit) if isinstance(n,ast.Call) and ast.unparse(n.func)=="b.store"]
    if stores != ["b.store(b.load(temporary), owner_out)", "b.store(n, length_out)"]:
        raise ValueError("Go byte owner unexpected result writes")
    scalar_tree=ast.parse(SCALAR.read_text())
    require_run(scalar_tree.body,text="""_OVERFLOW = 2
_BAD_LAYOUT = 3""")
    scalar=functions(SCALAR,"ScalarSliceRuntime")
    require_run(scalar["descriptor"].body[1].body,text="""values = (1, refs.fixed_size, refs.element_stride, refs.alignment, 0, 0)
storage.initializer = ir.Constant(storage.value_type, [ir.Constant(i64, n) for n in values])
self.descriptors[element] = storage""")
    if ast.unparse(scalar["allocate"].body[-1])!="return builder.call(alloc, [builder.bitcast(desc, pointer), count, output])":
        raise ValueError("Go byte owner allocator ABI differs")
    ms=functions(lowerer,"_ScalarGroupLowerer")
    # A view that a library call borrows has neither an owner nor a length slot.
    # Every other temporary of a slice type would be a second owner.
    require_run([node for node in ast.walk(ms["lower_body"]) if isinstance(node,ast.If)],text="""if isinstance(expr.type, SliceType) and expr.kind not in ("library_array_bytes", "library_string_bytes"):
    _gap(expr.token, "unproved scalar slice temporary")""")
    require_run(ms["expression"].body,text="""if isinstance(expr.type, SliceType) and expr.kind not in ("library_array_bytes", "library_string_bytes"):
    _gap(expr.token, "scalar slice value outside its proved owner operation")""")
    views=functions(library)
    require_run(views["byte_argument"].body,text="""span = Expr(kind, arg.token, args=[value], type=BYTES, borrowed_slice=True)
checker.function.temporaries.append(span)
return span""")
    view=views["byte_view"]
    reached={n.attr for n in ast.walk(view) if isinstance(n,ast.Attribute)
             and isinstance(n.value,ast.Name) and n.value.id=="lower"}
    calls=[n for n in ast.walk(view) if isinstance(n,ast.Call) and ast.unparse(n.func) in ("b.call","lower.builder.call")]
    if calls or not reached<={"builder","expression","address","temps"} or ast.unparse(view.body[-1])!="return store_descriptor(lower, expr, (data, size, size), ir)":
        raise ValueError("Go byte owner borrowed view differs")
    initialize=[node for node in ast.walk(ms["lower_body"]) if isinstance(node,ast.If)
                and ast.unparse(node.test)=="isinstance(symbol.type, SliceType)"]
    if len(initialize)!=1:
        raise ValueError("Go byte owner initialization differs")
    require_run(initialize[0].body,text="""self.owner_symbol = symbol
self.owner_slot = self.builder.alloca(_POINTER, name="slice_owner")
self.length_slot = self.builder.alloca(_I64, name="slice_length")
self.builder.store(ir.Constant(_POINTER, None), self.owner_slot)
self.builder.store(ir.Constant(_I64, 0), self.length_slot)""")
    require_exact(ms["retire"],"""if self.owner_slot is not None:
    self.builder.call(self.drop, [self.builder.load(self.owner_slot)])
    self.builder.store(ir.Constant(_POINTER, None), self.owner_slot)
    self.builder.store(ir.Constant(_I64, 0), self.length_slot)""")
    consumer=ms["statement"].body[0]
    if not isinstance(consumer,ast.If) or ast.unparse(consumer.test)!="self.consumer is not None":
        raise ValueError("Go byte owner consumer route differs")
    acquire=consumer.body[0]
    require_run(acquire.body,text="""args = self.values(expr.args)
b = self.builder
status = b.call(self.functions[expr.symbol.abi_symbol], [*args, self.owner_slot, self.length_slot])
ready = self.function.append_basic_block("scalar_consumer_acquired")
failed = self.function.append_basic_block("scalar_consumer_acquire_failed")
b.cbranch(b.icmp_unsigned("==", status, ir.Constant(_I32, 0)), ready, failed)
b.position_at_end(failed)
self.retire()""")
    stores=[n for n in consumer.body if isinstance(n,ast.If)
            and ast.unparse(n.test)=="statement.kind == '=' and self.consumer.element == 'uint8'"]
    if len(stores)!=1:
        raise ValueError("Go byte owner store route differs")
    require_run(stores[0].body,text="""offset = self.expression(target.args[1])
value = self.expression(statement.exprs[0])
address = self.checked_index_address(target, offset)
self.builder.store(value, address)
return""")
    returns=[n for n in consumer.body if isinstance(n,ast.If) and ast.unparse(n.test)=="statement.kind == 'return'"]
    if len(returns)!=1:
        raise ValueError("Go byte owner result route differs")
    require_run(returns[0].body,text="""value = self.expression(statement.exprs[0])
self.retire()
self.builder.ret(value)
return""")
    require_run(ms["checked_index_address"].body,text="""b.cbranch(b.icmp_unsigned("<", offset, length), ready, failed)
b.position_at_end(failed)
self.retire()
self.builtin_io.string_bounds_panic(offset, length, signed=signed, mode="index")
b.position_at_end(ready)
owner = b.load(self.owner_slot)
payload = b.call(self.module.globals["pcc_rt_managed_data"], [owner])
return b.gep(b.bitcast(payload, ir_type(self.slice_type.element).as_pointer()), [offset])""")
    # Existing shared managed allocation and GC-zeroing operations are premises,
    # bound to their actual source, not to a synthetic Python heap.
    rt=functions(runtime)
    require_run(rt["_new_handle"].body,text="""store_ptr(handle, H_OBJECT, null())
token = root_register(ptr_add(handle, H_OBJECT))
if ptr_is_null(token):
    free(handle)
    return null()
store_ptr(handle, H_REGISTRATION, token)
return handle""")
    require_run(rt["pcc_rt_managed_alloc"].body,text="""handle = _new_handle()
if ptr_is_null(handle):
    return OOM
obj = pcc_gc_alloc(load_i64(layout, L_TOTAL), PY_TYPE_TUPLE, 0)
if ptr_is_null(obj):
    root_unregister(load_ptr(handle, H_REGISTRATION))
    free(handle)
    return OOM
store_ptr(handle, H_OBJECT, obj)""")
    require_run(rt["pcc_rt_managed_alloc"].body,text="""store_ptr(output, 0, handle)
return OK""")
    require_exact(rt["pcc_rt_managed_drop"],"""if ptr_is_null(handle):
    return
obj = load_ptr(handle, H_OBJECT)
store_ptr(handle, H_OBJECT, null())
root_unregister(load_ptr(handle, H_REGISTRATION))
free(handle)
py_decref(obj)""")
    gc=answered_no(functions(allocator)["pcc_gc_alloc"])
    require_run(gc.body,text="""obj = pcc_allocator_alloc_object(size)
if ptr_is_null(obj) != 0:
    return obj
memset(obj, 0, size)""")
    entries=[("native_bytealg.emit_locked_make_no_zero",emit),
             *[("scalar_slice_group."+name,ms[name]) for name in
               ("lower_body","statement","retire","checked_index_address")],
             *[("scalar_slice_runtime."+name,scalar[name]) for name in ("descriptor","allocate")],
             *[("py_shared_managed."+name,rt[name]) for name in ("_new_handle","_layout","pcc_rt_managed_alloc","pcc_rt_managed_drop")],
             ("py_obj.pcc_gc_alloc",gc)]
    comments="".join("# "+name+" "+digest(n)+"\n" for name,n in entries)
    return HEADER+comments+MODEL


HEADER='''"""Projected Go byte-owner result and transfer; generated, do not edit.

Zeroed, registered allocation and a serialized live carrier are premises
from the checked shared allocator source. No collector algorithm is changed
or established by this model. Root count measures only the fresh result.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import Null, Ptr
from pcc.proof.runtime import Bool, Data, Nat, suc

'''
MODEL='''
class ByteResult(Data):
    pass

@dataclass(frozen=True)
class Refused(ByteResult):
    owner: Ptr
    length: Nat
    baseline: Nat
    status: Nat

@dataclass(frozen=True)
class Published(ByteResult):
    owner: Ptr
    length: Nat
    capacity: Nat
    baseline: Nat
    zeroed: Bool

def outcome(slots_ok: Bool, length_ok: Bool, allocation_ok: Bool,
            old_owner: Ptr, old_length: Nat, baseline: Nat,
            new_owner: Ptr, length: Nat, failure: Nat) -> ByteResult:
    return (Refused(old_owner, old_length, baseline, 3) if not slots_ok
            else Refused(old_owner, old_length, baseline, 2) if not length_ok
            else Refused(old_owner, old_length, baseline, failure) if not allocation_ok
            else Published(new_owner, length, length, baseline, True))

def roots(result: ByteResult) -> Nat:
    match result:
        case Refused(_, _, baseline, _):
            return baseline
        case Published(_, _, _, baseline, _):
            return suc(baseline)

def retire(result: ByteResult) -> ByteResult:
    match result:
        case Refused(owner, length, baseline, status):
            return Refused(owner, length, baseline, status)
        case Published(_, _, _, baseline, _):
            return Refused(Null(), 0, baseline, 0)
'''


if __name__=="__main__":
    OUTPUT.write_text(translate())
