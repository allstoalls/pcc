"""Function declarations in a block.

N4659 [basic.link]/6, [basic.scope.declarative], [basic.lookup.argdep]/3.
CPython's headers declare functions in function bodies with PyAPI_FUNC. Such a
declaration names a function of the enclosing namespace and hides the functions
of outer scopes. GAPS are valid C++17 that stays diagnosed; INVALID must be
rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('block-functions', 45182, r'''
int f(long x) { return (int)x * 100; }
extern "C" int twice_(int *p);
namespace n {
  int call() { int g(int); extern int h(const char *, int = 4); return g(3) * 10 + h("ab"); }
  int again() { int g(int); return g(1); }
  int g(int x) { return x + 1; }
  int h(const char *s, int k) { return s[1] - 'a' + k; }
}
int cpp_test_entry() {
  int f(int); int x(5);
  int r = f(3L) * 10 + f(4) + x;
  { int f(long); r = r * 10 + f(2); }
  r = r * 100 + n::call(); r = r * 10 + n::again();
  int *pick(int *, int *); int a = 1, b = 2; *pick(&a, &b) = 9;
  int twice_(int *); r = r * 10 + twice_(&b) + a;
  int (*p)(int) = f;
  return (r * 10 + p(1)) % 1000003;
}
int f(int x) { return x + 1; }
int *pick(int *a, int *b) { return *a < *b ? b : a; }
extern "C" int twice_(int *p) { return *p * 2; }
'''),
)
ADMITTED = (
    'int main(){int f(int);return f(0);}int f(int x){return x;}',
    'int main(){extern int f(int);return f(0);}int f(int x){return x;}',
    'extern "C" int g(){int h(int*);int x=0;return h(&x);}extern "C" int h(int*p){return *p;}int main(){return g();}',
    'int f(long){return 1;}int main(){int f(int);return f(0L);}int f(int x){return x;}',
    'int f(long){return 1;}int main(){{int f(int);f(0);}return f(0L)-1;}int f(int x){return x;}',
    'int main(){int f(int);{int f(long);return f(0);}}int f(int x){return 3;}int f(long){return 0;}',
    'int main(){int f(int);int f(long);return f(0);}int f(int x){return 0;}int f(long){return 4;}',
    'void h(){int f(int);}void k(){int f(int);f(1);}int f(int x){return 0;}int main(){return f(0);}',
    'namespace n{int g(){int f(int);return f(0);}int f(int x){return x;}}int main(){return n::g();}',
    'namespace n{int g(){int f(int);return f(0);}}int f(int x){return 1;}namespace n{int f(int x){return 0;}}int main(){return n::g();}',
    'static int f(int);int main(){int f(int);return f(0);}static int f(int x){return x;}',
    'int main(){int f(int x=3);return 0;}',
    'int main(){int x(5);return x-5;}',
    'int main(){int a=5;int x(a);return x-5;}',
    'int main(){int*f(int*);int a=0;return *f(&a);}int*f(int*p){return p;}',
    'int main(){const char*f(void);return f()[0];}const char*f(){return "";}',
    'struct S{int m(){int f(int);return f(0);}};int f(int x){return x;}int main(){S s;return s.m();}',
    'namespace n{struct A{int v;};int f(const A&){return 1;}}int main(){int f(const n::A&);n::A a;a.v=0;return f(a);}int f(const n::A&a){return a.v;}',
    'int main(){int f(int);int(*p)(int)=f;return p(0);}int f(int x){return x;}',
    'int main(){int f(int)noexcept;return 0;}',
    'int main(){void f();f();return 0;}void f(){}',
    'extern "C" int f(int x){return x;}int main(){int f(int);return f(0);}',
)
INVALID = (
    ('int main(){int f(int);long f(int);return 0;}', 'cpp.return-type-overload'),
    ('int main(){int f(int);int f;return 0;}', 'cpp.redeclaration'),
    ('int main(){int f=0;int f(int);return 0;}', 'cpp.redeclaration'),
    ('void h(){int f(int);}int main(){return f(0);}', 'cpp.undeclared'),
    ('void h(){int f(int);}long f(int);int main(){return 0;}', 'cpp.return-type-overload'),
    ('void h(){int f(int);}void k(){long f(int);}int main(){return 0;}', 'cpp.return-type-overload'),
    ('int main(){int f(int){return 0;}return 0;}', 'cpp.invalid-function-definition'),
    ('int f(int);int main(){long f(int);return 0;}', 'cpp.return-type-overload'),
    ('extern "C" int f(int);int main(){long f(int);return 0;}', 'cpp.return-type-overload'),
)
GAPS = (
    ('extern "C"{inline int g(){void abort(void);return 0;}}int main(){return g();}', 'cpp.unsupported.inline-declarations'),
    ('int main(){int f(int),g;return 0;}', 'cpp.unsupported.syntax'),
    ('int main(){typedef int T;T f(T);return f(0);}int f(int x){return x;}', 'cpp.unsupported.block-function-declarations'),
    ('struct S{typedef int T;int m(){T f(int);return f(0);}};int f(int x){return x;}int main(){S s;return s.m();}', 'cpp.unsupported.block-function-declarations'),
    ('template<class T>int t(T x){int f(int);return f(x);}int f(int x){return x;}int main(){return t(0);}', 'cpp.unsupported.syntax'),
    ('int main(){for(int f(int);;){}return 0;}', 'cpp.unsupported.syntax'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
