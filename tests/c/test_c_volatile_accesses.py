"""Accesses through volatile-qualified lvalues."""
import pytest

from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.ir.compat import ir
from tests.owned_c_execution import compile_and_run_owned_c

TARGET="x86_64-unknown-linux-gnu"
# pcc's <fenv.h> has its functions only there.
on_macos=pytest.mark.pcc_gate(unavailable=None if host_target_triple()=="arm64-apple-darwin" else "macOS C library")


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
    ev=CEvaluator(backend="self",target_triple=TARGET)
    units=ev.compile_translation_units([TranslationUnit("volatile.c",None,source)],use_system_cpp=False,use_compile_cache=False)
    assert _counts(units[0][1])==expected
    assert _counts(ev._prepare_self_backend_units(units,optimize=True)[0][1])==expected


# Loads and stores per function, as Clang marks them.
QUALIFIED=(
    ("int f(){int x=40;x+=2;return x;}",(0,0)),
    ("int f(){volatile int x;return 42;}",(0,0)),
    ("int f(){volatile int x=41;{int x=1;x++;}return x;}",(1,1)),
    ("int f(){volatile int x=40;volatile int*p=&x;return *p;}",(1,1)),
    ("int f(){volatile int x=42;int* p=(int*)&x;return *p;}",(0,1)),
    ("volatile int n=42;int f(void){volatile int*p=&n;return *p+n;}",(2,0)),
    ("volatile int value;volatile int*f(void){return &value;}",(0,0)),
    ("volatile int*f(volatile int*p){return &*p;}",(0,0)),
    ("int f(volatile int*p){int a=*p;int b=*p;return b;}",(2,0)),
    ("int f(int*p){int a=*p;int b=*p;return b;}",(0,0)),
    ("int f(volatile int*p){*p;*p=1;*p+=2;return p[1]++;}",(3,3)),
    ("int f(long a){return *(volatile int*)a;}",(1,0)),
    ("int f(volatile int n){n=1;return n;}",(1,2)),
    ("typedef volatile int T;int f(T*p){return *p*0;}",(1,0)),
    ("typedef int R[2];int f(volatile R*p){return p[1][0]+(*p)[1];}",(2,0)),
    ("int f(void){static const volatile float tiny=1e-30f;return tiny*0==0;}",(1,0)),
    ("int f(int*volatile p){return *p;}",(1,1)),
    ("struct S{volatile int a;int b;};int f(struct S*p){p->a=p->b;return p->a;}",(1,1)),
    ("struct S{int a;struct{int b;};};int f(volatile struct S*p){return p->a+p->b+(*p).a;}",(3,0)),
    ("struct S{struct S*volatile next;int v;};int f(struct S*p){return p->next->next->v;}",(2,0)),
    ("struct S{struct S*volatile next;int v;}s;int f(void){return s.v;}",(0,0)),
    ("int(*volatile g)(int);int f(void){return g(1);}",(1,0)),
    ("int f(volatile int*a,int*b,int c){return *(c?a:b);}",(1,0)),
    ("int f(volatile int*a){return *(a+1)+(&a[1])[0];}",(2,0)),
    ("int f(volatile int*a){return sizeof*a;}",(0,0)),
)


@pytest.mark.parametrize("source,expected",QUALIFIED)
@pytest.mark.parametrize("target",(TARGET,"arm64-apple-darwin"))
def test_the_declared_type_of_an_lvalue_decides(source,expected,target):
    ev=CEvaluator(backend="self",target_triple=target)
    units=ev.compile_translation_units([TranslationUnit("volatile.c",None,source)],use_system_cpp=False,use_compile_cache=False)
    assert _counts(units[0][1])==expected
    assert _counts(ev._prepare_self_backend_units(units,optimize=True)[0][1])==expected


def test_other_functions_of_the_unit_keep_the_ast_passes():
    source="int f(volatile int*p){return *p*0;}int g(int a){int b=a*0;return b+1;}"
    units=CEvaluator(backend="self",target_triple=TARGET).compile_translation_units(
        [TranslationUnit("volatile.c",None,source)],use_system_cpp=False,use_compile_cache=False)
    ordinary=units[0][1].split("@g(")[1]
    assert "mul" in units[0][1].split("@g(")[0] and "mul" not in ordinary


@on_macos
def test_a_volatile_access_raises_its_floating_point_exceptions():
    """NumPy's complex power raises `invalid` with such an object and returned without it."""
    result=compile_and_run_owned_c(r"""#include <fenv.h>
double invalid(double x){volatile double tmp=__builtin_inf();tmp-=__builtin_inf();x=tmp;return 1.0;}
float inexact(void){static const volatile float tiny=3.9443045e-31f;volatile float junk=1+tiny;return 0;}
int main(void){
    int seen;
    feclearexcept(FE_ALL_EXCEPT);invalid(2.0);seen=!!fetestexcept(FE_INVALID);
    feclearexcept(FE_ALL_EXCEPT);inexact();seen+=2*!!fetestexcept(FE_INEXACT);
    return seen-3;
}
""")
    assert (result.returncode,result.stdout,result.stderr)==(0,"","")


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
