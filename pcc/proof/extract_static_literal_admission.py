"""Extract the actual generated static-literal admission/ready fold."""
import ast
import hashlib
from pathlib import Path
from pcc.proof.extract_root_transfer import normalized

SOURCE=Path(__file__).resolve().parents[1]/"frontends/python/codegen/literal_lowering.py"
DIGEST="bafdca1bef513d1009712720e5985fdfe9d1b3801e1aef7fffcb7fa9f1e75c0d"

def translate(path=SOURCE):
    tree=ast.parse(Path(path).read_text())
    methods=[m for c in tree.body if isinstance(c,ast.ClassDef) and c.name=="LiteralLoweringMixin"
             for m in c.body if isinstance(m,ast.FunctionDef) and m.name=="_finalize_static_literal_init"]
    if len(methods)!=1 or hashlib.sha256(normalized(methods[0]).encode()).hexdigest()!=DIGEST:
        raise ValueError("changed literal admission generator")
    method=methods[0]
    def stmt(text): return normalized(ast.parse(text).body[0])
    loops=[n for n in method.body if isinstance(n,ast.For)]
    expected=[stmt('result = builder.call(register, [builder.bitcast(gv, _CSTR)])'),
              stmt('failed = builder.or_(failed, builder.icmp_signed("<", result, ir.Constant(_I64, 0)))')]
    if len(loops)!=4 or any([normalized(n) for n in loop.body]!=expected for loop in loops):
        raise ValueError("missing per-literal admission result")
    expected_tail=ast.parse('''builder.cbranch(failed, failed_bb, registered_bb)
builder.position_at_end(failed_bb)
trap = self.module.globals.get("llvm.trap")
if not isinstance(trap, ir.Function):
    trap = ir.Function(self.module, ir.FunctionType(ir.VoidType(), []), name="llvm.trap")
builder.call(trap, [])
builder.unreachable()
builder.position_at_end(registered_bb)
builder.store_atomic(ir.Constant(_I32, 1), guard, "release", 4)
builder.branch(done_bb)
builder.position_at_end(done_bb)
builder.ret_void()
''').body
    start=[i for i,n in enumerate(method.body) if normalized(n)==normalized(expected_tail[0])]
    if len(start)!=1 or [normalized(n) for n in method.body[start[0]:start[0]+len(expected_tail)]]!=[normalized(n) for n in expected_tail]:
        raise ValueError("literal ready store must follow successful admission only")
    return '''"""Generated admission fold for all four literal pools.

The Boolean list is the actual signed-negative registration result for
each literal, in emitted order. The single ready store follows the zero-
failure branch and is release-ordered; the acquire fast path depends on
the lifetime of the admitted image and an earlier successful ready store.
Duplicate valid registrations rely on the exact-index idempotence contract.
The failure branch traps and has no normal continuation.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def fail_fold(failed: Bool,flags: list[Bool])->Bool:
    match flags:
        case []: return failed
        case [head,*rest]: return fail_fold(failed or head,rest)

def any_failed(flags: list[Bool])->Bool:
    match flags:
        case []: return False
        case [head,*rest]: return head or any_failed(rest)

def failure_at(flags: list[Bool],index: Nat)->Bool:
    match flags,index:
        case [],_: return False
        case [head,*rest],0: return head
        case [head,*rest],_: return failure_at(rest,index-1)

def publish_ready(flags: list[Bool])->Bool:
    return not fail_fold(False,flags)
'''

if __name__=="__main__":
    Path(__file__).with_name("static_literal_admission_source.py").write_text(translate())
