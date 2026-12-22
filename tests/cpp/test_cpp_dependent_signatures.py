"""Function templates whose signature holds an expression over the template parameters.

N4659 [temp.over.link]/4-6, [temp.deduct]/8, [temp.deduct.call]/3, [dcl.ref]/6.
GAPS are valid C++17 that is not implemented; INVALID must be rejected by both
compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

ENABLE = '''
template <bool C> struct EnableIfT {}; template <> struct EnableIfT<true> { using type = void; };
template <bool C> using EnableIf = typename EnableIfT<C>::type;
template <class T, class U> struct SameT { enum { value = 0 }; }; template <class T> struct SameT<T, T> { enum { value = 1 }; };
template <class T, class U> static inline constexpr bool IsSame() { return SameT<T, U>::value; }
template <class T> static inline constexpr bool IsFloat() { return IsSame<T, float>() || IsSame<T, double>(); }
template <bool C, class T, class F> struct IfT { using type = T; }; template <class T, class F> struct IfT<false, T, F> { using type = F; };
template <bool C, class T, class F> using If = typename IfT<C, T, F>::type;
template <unsigned long N> struct SizeTag { static constexpr unsigned long value = N; };
'''

PROGRAMS = (
    ('constraints-select-the-overload', 1234, ENABLE + '''
template <class T, EnableIf<IsFloat<T>()> * = nullptr> static inline int pick(T) { return 1; }
template <class T, EnableIf<!IsFloat<T>() && sizeof(T) == 4> * = nullptr> static inline int pick(T) { return 2; }
template <class T, EnableIf<!IsFloat<T>() && sizeof(T) != 4> * = nullptr> static inline int pick(T) { return 3; }
template <class T, class R = EnableIf<sizeof(T) == 1>> static int narrow(T) { return 4; }
int cpp_test_entry() { return pick(1.0f) * 1000 + pick(7) * 100 + pick('c') * 10 + narrow('a'); }
'''),
    ('result-type-from-an-expression', 41, ENABLE + '''
template <class T> static inline If<IsSame<T, double>(), double, float> widen(T x) { return x; }
template <class T> static SizeTag<sizeof(T)> tag(T) { return SizeTag<sizeof(T)>(); }
static int of(SizeTag<8>) { return 32; }
static int of(SizeTag<4>) { return 1; }
int cpp_test_entry() { return of(tag(1.0)) + of(tag(1)) + (int)sizeof(widen(1.0)) + (int)(widen(3) - 3.0f); }
'''),
    ('trailing-result-types', 247, ENABLE + '''
struct Plain { static constexpr bool value = false; }; struct Wide { static constexpr bool value = true; };
template <class T, class R = Plain> static constexpr auto make() -> SizeTag<((R::value + sizeof(T)) << 1)> {
    return SizeTag<((R::value + sizeof(T)) << 1)>();
}
static int of(SizeTag<8>) { return 2; }
static int of(SizeTag<10>) { return 4; }
auto next(int x) -> long { return x + 1; }
int cpp_test_entry() { return of(make<int>()) * 100 + of(make<int, Wide>()) * 10 + (int)next(6); }
'''),
    ('forwarding-references', 1102, '''
template <class T> struct IsReference { enum { value = 0 }; };
template <class T> struct IsReference<T &> { enum { value = 1 }; };
template <class T> static int kind(T &&x) { x = x + 1; return IsReference<T>::value * 100 + (int)x; }
template <class T> int both(T &&a, T &&b) { return a + b; }
template <class T> int read(const T &&x) { return x; }
struct P { int a; };
template <class T> int member(T &&p) { return p.a * (IsReference<T>::value ? 10 : 1); }
int cpp_test_entry() {
    int a = 4; const int c = 5; P p{3};
    int first = kind(a) * 10;
    return first + kind(1.0) + (a == 5) + both(a, a) + both(1, 2) + read(4) + member(p) + member(P{2})
        - (int)(c != 5) - 5 + kind(a) - 106 + c;
}
'''),
)
INVALID = (
    (ENABLE + 'template<class T,EnableIf<sizeof(T)==4>* =nullptr> int f(T){return 1;} int g(){return f(1.0);}', 'cpp.no-viable-overload'),
    (ENABLE + 'template<class T,EnableIf<sizeof(T)==4>* =nullptr> int f(T){return 1;} '
     'template<class T,EnableIf<sizeof(T)==4>* =nullptr> int f(T){return 2;}', 'cpp.redefinition'),
    ('template<class T> int f(T&&x){return x;} int g(){int c=3;return f<int>(c);}', 'cpp.no-viable-overload'),
    ('template<class T> int f(const T&&x){return x;} int g(){int c=3;return f(c);}', 'cpp.no-viable-overload'),
)
GAPS = (
    ('template<class T> auto f(T x)->decltype(x+1){return x+1;} int g(){return f(2);}', 'cpp.unsupported.decltype-templates'),
    ('template<unsigned long N> struct S{}; template<class T> S<sizeof(T)> f(){return S<sizeof(T)>();} void g(){f<int>();}',
     'cpp.unsupported.template-abi'),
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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
