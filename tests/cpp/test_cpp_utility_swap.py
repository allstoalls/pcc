"""Actual bounded C++17 mutable scalar lvalue reference-template swap.
No class move, array, rvalue, ref-return or conditional noexcept capability.
"""
import os
import platform
import shutil
import subprocess
import sys
import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.owned_execution import TARGET, Execution, assert_exact, run_executable
from tests.cpp.test_cpp_public_driver_execution import link_object

POSITIVE = (
    ("scalar-alias-swap", "int main(){int a=17;int b=25;std::swap(a,b);return a==25&&b==17?42:1;}"),
    ("exact-numpy-sort-expression", "int main(){int a=17;int b=25;int*pj=&a;int*pr=&b;std::swap(*pj,*pr);return a==25&&b==17?42:1;}"),
    ("self-swap", "int main(){int a=42;std::swap(a,a);return a;}"),
    ("arguments-evaluated-once", "int* next(int*p,int*c){*c=*c+1;return p;}int main(){int a=17;int b=25;int c=0;int d=0;std::swap(*next(&a,&c),*next(&b,&d));return a==25&&b==17&&c==1&&d==1?42:1;}"),
    ("explicit-template-type", "int main(){double a=17.5;double b=24.5;std::swap<double>(a,b);return a==24.5&&b==17.5?42:1;}"),
    ("dependent-call-replay", "template<class P>void sort_two(P first,P last){std::swap(*first,*last);}int main(){int a=17;int b=25;sort_two(&a,&b);return a==25&&b==17?42:1;}"),
    ("generic-owner-not-stdlib-special", "template<class T>void assign(T&a,T&b){a=b;}int main(){long long a=0;long long b=4294967296LL;assign(a,b);return a==b?42:1;}"),
)
NEGATIVE = (
    ("const-referent", "int main(){const int a=1;const int b=2;std::swap(a,b);return 0;}", "cpp.unsupported.references"),
    ("rvalue", "int main(){int a=1;std::swap(a,2);return 0;}", "cpp.no-viable-overload"),
    ("conflicting-type-deduction", "int main(){int a=1;long b=2;std::swap(a,b);return 0;}", "cpp.no-viable-overload"),
    ("class-values", "struct X{int n;};int main(){X a{1};X b{2};std::swap(a,b);return 0;}", "cpp.unsupported.class-value-abi"),
    ("array-values", "int main(){int a[2]{};int b[2]{};std::swap(a,b);return 0;}", "cpp.unsupported.array-templates"),
    ("ref-return-gap", "template<class T>T&f(T&n){return n;}int main(){return 0;}", "cpp.unsupported.references"),
    ("const-ref-template-gap", "template<class T>void f(const T&n){}int main(){return 0;}", "cpp.unsupported.references"),
    ("ref-overload-order-gap", "template<class T>void f(T&n){}void f(int&n){}int main(){int a=1;f(a);return 0;}", "cpp.unsupported.references"),
    ("ref-local-gap", "template<class T>void f(T&n){T&r=n;}int main(){return 0;}", "cpp.unsupported.references"),
    ("rvalue-ref-gap", "template<class T>void f(T&&n){}int main(){return 0;}", "cpp.unsupported.references"),
)

def original(body):
    return "#include <utility>\n" + body

@pytest.mark.parametrize("name,body,code", NEGATIVE, ids=[row[0] for row in NEGATIVE])
def test_utility_mutable_reference_boundaries(name, body, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(original(body), target_triple=TARGET))
    assert error.value.code == code

@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda:sys.platform.startswith("linux") and platform.machine() in ("x86_64","amd64"))
@pytest.mark.parametrize("name,body", POSITIVE, ids=[row[0] for row in POSITIVE])
def test_utility_swap_owned_original_matches_reference(tmp_path,monkeypatch,name,body):
    text=original(body)
    unit=tmp_path/(name+".cpp");unit.write_text(text)
    with monkeypatch.context() as strict:
        def forbidden(*args,**kwargs):pytest.fail("owned swap invoked host tools")
        strict.setattr(subprocess,"Popen",forbidden)
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit(unit.name,None,text)],
            use_system_cpp=False,use_compile_cache=False,frontend_opt_level=0)
        obj=emit_owned_object(units[0][1],TARGET)
        binary=tmp_path/"owned";binary.write_bytes(link_object(obj));binary.chmod(0o700)
    actual=run_executable(binary);assert_exact(actual,Execution(42,b"",b""))
    compiler=shutil.which(os.environ.get("PCC_CPP_ORACLE","g++"));assert compiler
    oracle=tmp_path/"reference"
    result=subprocess.run([compiler,"-std=c++17","-pedantic-errors","-O0",str(unit),"-o",str(oracle)],capture_output=True,timeout=20)
    assert result.returncode==0,result.stderr
    assert_exact(actual,run_executable(oracle))
