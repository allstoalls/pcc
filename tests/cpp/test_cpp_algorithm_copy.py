"""Bounded actual C++17 [alg.copy] pointer iterator instantiations.
No class iterator/reference materialization, overload partial ordering or
complete <algorithm> claim. Owned execution and host oracle stay separate.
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
from tests.cpp.owned_execution import Execution, TARGET, assert_exact, run_executable
from tests.cpp.test_cpp_public_driver_execution import link_object

POSITIVE = (
    ("copy-return-and-bounds",
     "int main(){const int src[3]={17,25,9};int dst[4]={1,2,3,4};"
     "const int*p=src;int*q=dst+1;int*r=std::copy(p,p+2,q);"
     "if(r!=dst+3||dst[0]!=1||dst[3]!=4||src[2]!=9)return 1;return dst[1]+dst[2];}"),
    ("copy-n-negative-zero",
     "int main(){int src[1]={9};int dst[1]={42};int*p=src;int*q=dst;"
     "if(std::copy_n(p,-1,q)!=q||std::copy_n(p,0,q)!=q)return 1;return dst[0];}"),
    ("copy-n-actual-numpy-expression",
     "int main(){int source=42;int target=0;char*data=(char*)&target;int*value=&source;"
     "std::copy_n(value, 1, (int *)data);return target;}"),
    ("copy-n-unsigned-wide",
     "int main(){unsigned long long src[2]={4294967296ULL,8589934592ULL};"
     "unsigned long long dst[3]={0,0,99};unsigned long long*p=src;unsigned long long*q=dst;"
     "if(std::copy_n(p,2u,q)!=q+2||dst[0]!=src[0]||dst[1]!=src[1]||dst[2]!=99)return 1;return 42;}"),
    ("copy-empty",
     "int main(){int x=42;int*p=&x;return std::copy(p,p,p)==p?x:1;}"),
    ("c-style-representation-roundtrip-once",
     "int* next(int*p,int*count){*count=*count+1;return p;}"
     "int main(){int value=42;int calls=0;int*p=&value;"
     "char* bytes=(char*)next(p,&calls);const char* observed=(const char*)p;"
     "if(calls!=1||bytes!=observed||((int*)bytes)!=p)return 1;return *((int*)bytes);}"),
    ("exact-former-pointer-template-frontier",
     "template<class T>T f(T p){return p;}int g(){int x=1;f(&x);return 0;}"
     "int main(){return g()+42;}"),
    ("exact-former-pointer-difference-frontier",
     "template<class T>long distance(T first,T last){return last-first;}"
     "int cpp_test_entry(){int a[4]{};int*p=a;if(distance(p,p+4)!=4)return 1;"
     "if(distance(7,4)!=-3)return 2;return 42;}int main(){return cpp_test_entry();}"),
    ("generic-pointer-identity",
     "template<class T>T f(T p){return p;}int main(){int x=42;return *f(&x);}"),
    ("generic-pointer-difference",
     "template<class T>long distance(T first,T last){return last-first;}"
     "int main(){int a[4]{};int*p=a;if(distance(p,p+4)!=4)return 1;"
     "if(distance(7,4)!=-3)return 2;return 42;}"),
)
NEGATIVE = (
    ("const-output", "int main(){int a=1;const int b=2;std::copy_n(&a,1,&b);return 0;}", "cpp.const-assignment"),
    ("scalar-dereference", "int main(){int b=0;std::copy_n(3,1,&b);return 0;}", "cpp.invalid-dereference"),
    ("void-pointer", "int main(){void*p=nullptr;int b=0;std::copy_n(p,1,&b);return 0;}", "cpp.unsupported.pointer-templates"),
    ("unmodeled-overload", "template<class T>T f(T x){return x;}int*f(int*x){return x;}int main(){int a=0;return *f(&a);}", "cpp.unsupported.pointer-templates"),
    ("declarator-gap", "template<class T>T*f(T*x){return x;}int main(){return 0;}", "cpp.unsupported.pointer-templates"),
    ("reference-gap", "template<class T>const T&f(const T&x){return x;}int main(){return 0;}", "cpp.unsupported.references"),
    ("c-style-const-removal", "int main(){const int x=1;char*p=(char*)&x;return 0;}", "cpp.unsupported.c-style-cast"),
    ("c-style-void-recovery", "int main(){void*p=nullptr;int*q=(int*)p;return 0;}", "cpp.unsupported.c-style-cast"),
    ("c-style-pointer-to-integer", "int main(){int x=1;return (long long)&x;}", "cpp.unsupported.c-style-cast"),
)


def source(text):
    return "#include <algorithm>\n" + text


@pytest.mark.parametrize("name,body,code", NEGATIVE, ids=[row[0] for row in NEGATIVE])
def test_algorithm_keeps_invalid_and_unmodeled_forms(name, body, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(source(body), target_triple=TARGET))
    assert error.value.code == code


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda:sys.platform.startswith("linux") and platform.machine() in ("x86_64","amd64"))
@pytest.mark.parametrize("name,body", POSITIVE, ids=[row[0] for row in POSITIVE])
def test_algorithm_copy_owned_original_matches_cpp17(tmp_path,monkeypatch,name,body):
    text=source(body)
    unit=tmp_path/(name+".cpp");unit.write_text(text)
    with monkeypatch.context() as strict:
        def forbidden(*args,**kwargs):pytest.fail("owned algorithm invoked host tool")
        strict.setattr(subprocess,"Popen",forbidden)
        evaluator=CEvaluator(backend="self",target_triple=TARGET)
        units=evaluator.compile_translation_units([TranslationUnit(unit.name,None,text)],
            use_system_cpp=False,use_compile_cache=False,frontend_opt_level=0)
        obj=emit_owned_object(units[0][1],TARGET)
        binary=tmp_path/"owned";binary.write_bytes(link_object(obj));binary.chmod(0o700)
    actual=run_executable(binary)
    assert_exact(actual,Execution(42,b"",b""))
    compiler=shutil.which(os.environ.get("PCC_CPP_ORACLE","g++"));assert compiler
    oracle=tmp_path/"reference"
    result=subprocess.run([compiler,"-std=c++17","-pedantic-errors","-O0",str(unit),"-o",str(oracle)],capture_output=True,timeout=20)
    assert result.returncode==0,result.stderr
    assert_exact(actual,run_executable(oracle))
