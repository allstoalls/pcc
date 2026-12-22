"""Function-shaped class arguments and callback fields used by callable wrappers."""
import os
import platform
import subprocess
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic
from scripts.verify_nolibpython import check_native_linkage
from tests.cpp.test_cpp_class_template_enums import lower


PROGRAM = r"""
struct PyObject;
struct PyArrayObject { int token; };
typedef unsigned char npy_bool;
template<class Signature> class Bound;
template<class R, class A, class B> class Bound<R(A,B)> {
    typedef R (*Pointer)(A,B);
    Pointer target;
public:
    Bound(Pointer f) : target(f) {}
    R operator()(A a, B b) const { return target(a,b); }
};
PyArrayObject *seen;
npy_bool seen_flag;
PyObject *first(PyArrayObject *obj, npy_bool flag) {
    seen=obj; seen_flag=flag; return nullptr;
}
PyObject *second(PyArrayObject *obj, npy_bool flag) {
    seen=obj; seen_flag=flag+2; return nullptr;
}
int main() {
    PyArrayObject token;
    PyArrayObject *arr = &token;
    Bound<PyObject *(PyArrayObject *, npy_bool)> x(first);
    Bound<PyObject *(PyArrayObject *, npy_bool)> y(second);
    if (x(arr,1) || seen != arr || seen_flag != 1) return 1;
    if (y(arr,3) || seen != arr || seen_flag != 5) return 2;
    return 0;
}
"""


def test_function_pattern_retains_callback_projection():
    ir = lower(PROGRAM)
    assert "define" in ir and "ret i32 0" in ir


def test_function_pattern_deduces_repeat_and_orders_specializations():
    ir = lower("""
        template<class T> struct Shape { enum { kind=0 }; };
        template<class R, class A> struct Shape<R(A)> { enum { kind=1 }; };
        template<class R> struct Shape<R(R)> { enum { kind=2 }; };
        static_assert(Shape<int(int)>::kind==2, "");
        static_assert(Shape<int(long)>::kind==1, "");
        static_assert(Shape<int(int,int)>::kind==0, "");
        static_assert(Shape<int>::kind==0, "");
        int main(){return 42;}
    """)
    assert "ret i32 42" in ir


def test_function_typedef_retains_empty_signature_identity():
    ir = lower("""
        template<class S> struct Shape { enum { kind=0 }; };
        template<class R> struct Shape<R()> { enum { kind=1 }; };
        typedef long Empty(void);
        static_assert(Shape<Empty>::kind==1, "");
        static_assert(Shape<long(void)>::kind==1, "");
        static_assert(Shape<long(int)>::kind==0, "");
        int main(){return 42;}
    """)
    assert "ret i32 42" in ir


@pytest.mark.parametrize(
    "program",
    [
        "template<class S> struct T; template<class R> struct T<R(R, ...)> {};",
        "template<class S> struct T; T<int() noexcept> t;",
        "template<int N> struct T {}; T<int()> t;",
        "template<class S> struct T {}; typedef int Fn(); T<Fn()> t;",
        "template<class T> struct A {}; template<class U, class R> struct A<R()> {};",
    ],
)
def test_unimplemented_function_patterns_fail_closed(program):
    with pytest.raises(CppDiagnostic):
        lower(program)


@pytest.mark.integration
def test_numpy_callback_signature_executes_natively(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("the regression checks the owned Linux x86-64 path")
    source = tmp_path / "callable.cpp"
    source.write_text(PROGRAM)
    binary = tmp_path / "callable"
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent",
               PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    p = subprocess.run([sys.executable, "-m", "pcc.tools.meson_cc", "cpp", "-O2",
                        "-o", binary, source], env=env, capture_output=True, text=True, timeout=90)
    assert p.returncode == 0, p.stderr
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env={"PATH": "/nonexistent"}, check=True, timeout=5)
