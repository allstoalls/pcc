"""The bounded direct, nonescaping automatic scalar effect owner."""
import pytest

from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.codegen.c_direct_volatile import admit_direct_volatile_unit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.c.parse import make_c_parser
from pcc.frontends.c.passes.base import PassPipeline
from pcc.ir.compat import ir

TARGET="x86_64-unknown-linux-gnu"


def _counts(text):
    return (sum("load volatile" in line for line in text.splitlines()),
            sum("store volatile" in line for line in text.splitlines()))


@pytest.mark.parametrize("source,expected", (
    ("int f(){volatile int x=41;return x*0;}",(1,1)),
    ("int f(){volatile int x=41;return x;}",(1,1)),
    ("int f(){volatile int x=41;int y=x;return y;}",(1,1)),
    ("int f(){volatile int x=0;return (x=42);}",(0,2)),
    ("int f(){volatile int x=40;x+=2;return x;}",(2,2)),
    ("int f(){volatile int x;x=42;return x;}",(1,1)),
    ("double f(){volatile double x=1.0;return x+1.0;}",(1,1)),
    ("int f(){volatile unsigned char x=41;return ++x;}",(1,2)),
))
def test_direct_volatile_observable_accesses_survive_ast_and_owned_ir(source,expected):
    assert len(admit_direct_volatile_unit(make_c_parser().parse(source)))==1
    ev=CEvaluator(backend="self",target_triple=TARGET)
    units=ev.compile_translation_units([TranslationUnit("volatile.c",None,source)],use_system_cpp=False,use_compile_cache=False)
    assert _counts(units[0][1])==expected
    assert _counts(ev._prepare_self_backend_units(units,optimize=True)[0][1])==expected


LEGACY=(
    "int f(){int x=40;x+=2;return x;}",
    "int f(){volatile int x;return 42;}",
    "int f(){volatile int x=41;{int x=1;x++;}return x;}",
    "int f(){volatile int x=40;volatile int*p=&x;return *p;}",
    "volatile int n=42;int main(void){volatile int*p=&n;return *p;}",
    "volatile int value;volatile int*probe(void){return &value;}",
    "volatile int*probe(volatile int*p){return &*p;}",
    "struct Inner{volatile unsigned char value;};struct Outer{struct Inner inner;};struct Outer object;volatile unsigned char*probe(void){return &object.inner.value;}",
    "int f(){volatile int x=42;int* p=(int*)&x;return *p;}",
    "int f(){volatile int x=42;volatile int y[2]={1,2};return x+y[0];}",
)


@pytest.mark.parametrize("source",LEGACY)
def test_mixed_address_or_ordinary_legacy_routes_never_enter_new_owner(source,monkeypatch):
    assert not admit_direct_volatile_unit(make_c_parser().parse(source))
    def forbidden(*args,**kwargs):pytest.fail("legacy route entered direct volatile optimization barrier")
    monkeypatch.setattr(PassPipeline,"minimal",forbidden)
    ev=CEvaluator(backend="self",target_triple=TARGET)
    units=ev.compile_translation_units([TranslationUnit("legacy.c",None,source)],use_system_cpp=False,use_compile_cache=False)
    assert _counts(units[0][1])==(0,0)


@pytest.mark.parametrize("direct", (False,True))
def test_dedicated_volatile_ir_operations_publish_real_direct_flags(monkeypatch,direct):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE","1" if direct else "0")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT","1" if direct else "0")
    monkeypatch.delenv("PCC_DIRECT_INDEXED_KERNEL_VALIDATE",raising=False)
    monkeypatch.delenv("PCC_TEXT_INDEXED_KERNEL_EMIT",raising=False)
    module=ir.Module(name="volatile")
    module.triple=TARGET
    i32=ir.IntType(32)
    fn=ir.Function(module,ir.FunctionType(i32,[]),name="f")
    b=ir.IRBuilder(fn.append_basic_block("entry"))
    p=b.alloca(i32,name="p")
    b.store_volatile(ir.Constant(i32,41),p)
    v=b.load_volatile(p)
    b.ret(v)
    if direct:
        assert b._direct_indexed_no_text
        captured=module.direct_indexed_module()
        kernel=get_indexed_function_kernel(captured.functions[0])
        block=kernel.block_fact(0)
        assert [kernel.instruction_is_volatile_by_id(block.first+i) for i in range(block.second)]==[False,True,True]
    else:
        assert _counts(str(module))==(1,1)
