"""Default template arguments that depend on earlier parameters.

N4659 [temp.param]/1,9-15, [temp.arg]/8. A default that names an alias template,
a member type or a parameter in a constant expression is bound for each
template-id that omits the argument.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

TARGETS = ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu')

PROGRAMS = (
    ('dependent-defaults-select-specializations', 57, '''
template <class T> struct RemoveConst { using type = T; };
template <class T> struct RemoveConst<const T> { using type = T; };
template <class T> using Plain = typename RemoveConst<T>::type;
template <class T> constexpr bool Small() { return sizeof(T) < 4; }
namespace n { template <class T> constexpr int width() { return sizeof(T) * 8; } }
template <class T, class V = Plain<T>, bool = Small<V>()> struct Op { static constexpr int kind = 1; };
template <class T, class V> struct Op<T, V, false> { using type = T; static constexpr int kind = 2; };
static_assert(Op<const char>::kind == 1 && Op<int>::kind == 2, "");
template <int N = 3, int M = N + 1, bool B = (N > 2)> struct Sum { int v[M]; };
static_assert(sizeof(Sum<>) == 16 && sizeof(Sum<5>) == 24, "");
struct Tag { using type = short; };
template <class G, class T = typename G::type> struct Member { T v; };
template <class T, int W = n::width<T>()> struct Wide { int w() const { return W; } };
template <class T, class V = RemoveConst<Plain<T>>> struct Nested { typename V::type v; };
template <class T, class V = Plain<T>> int size(T) { return sizeof(V); }
template <int N, int M = N + 1> int next() { return M; }
int use(Sum<> *, Sum<3, 4, true> *same, Member<Tag> *, Member<Tag, short> *) { return same == nullptr; }
int cpp_test_entry() {
    Member<Tag> x; x.v = 3;
    Wide<short> w;
    Nested<const long> n; n.v = 9;
    return x.v + w.w() + size('a') + next<6>() + next<6, 1>() + int(n.v) + int(sizeof(n)) + Op<int>::kind * 5
        + use(nullptr, nullptr, &x, &x) + sizeof(x.v) - 1;
}
'''),
    ('names-are-bound-where-the-default-is-declared', 45, '''
constexpr int pick(long) { return 4; }
template <class T, int N = pick(sizeof(T))> struct Early { int v[N]; };
constexpr int pick(unsigned long) { return 9; }
template <class T, int N = pick(sizeof(T))> struct Late { char v[N]; };
template <class A, class B = A *> struct Renamed;
template <class X, class Y> struct Renamed { Y y; X x; };
struct Later {
    int n;
    template <class C, class U = C> U add(C c) const;
    template <class C, int N = sizeof(C)> int size(C c) const;
    int use() const { return add(4); }
};
template <class C, class U> U Later::add(C c) const { return c + n; }
template <class C, int N> int Later::size(C c) const { return c + N; }
template <class X> struct Owner { template <class C, class U = C *> static U none(const C &); };
template <class X> template <class C, class U> U Owner<X>::none(const C &) { return nullptr; }
int cpp_test_entry() {
    int v = 1;
    Renamed<int> r; r.y = &v; r.x = 0;
    Later l{2};
    int later = l.add(1) + int(l.add<long, char>(2)) + l.size(1) + l.size<char>(2) + l.size<char, 9>(1) + l.use();
    return sizeof(Early<int>) / 4 + sizeof(Late<int>) + *r.y + r.x + later - (Owner<int>::none(1) != nullptr);
}
'''),
    ('member-of-a-specialization', 84188, r'''
template<class T> struct tr { typedef T type; }; template<class T> struct tr<T *> { typedef T type; };
  template<class T> struct size { static constexpr int v = sizeof(T); };
  template<class I, class H = size<typename tr<I>::type>, class K = typename tr<I>::type> struct S {
  static constexpr int v = H::v * 10 + sizeof(K); };
  template<class I, class H = size<typename tr<I>::type>> int f(I, H = H()) { return H::v; } int cpp_test_entry() {
  double d = 0; return S<double *>::v + S<char, size<int>>::v * 100 + f(&d) * 10000; }
'''),
)
VALID = (
    'template<class T,class U=T*> struct S{U u;}; template<class T,class U=S<T>> struct X{U u;}; '
    'static_assert(sizeof(X<char>)==sizeof(char*));',
    'template<class,int> struct S{static constexpr int v=3;}; static_assert(S<int,2>::v==3,"");',
    'template<class T,class=void> struct S{enum{v=1};}; template<class T> struct S<T*,void>{enum{v=2};}; '
    'static_assert(S<int>::v==1&&S<int*>::v==2,"");',
    'template<int A,bool=(A>1)> struct S{}; template<int A> struct S<A,true>{enum{v=7};}; static_assert(S<4>::v==7,"");',
    'template<class T,int N=sizeof(T)> using Array=T[N]; static_assert(sizeof(Array<int>)==16,"");',
    'struct V{const short *data()const;}; template<class T> T *fake(); struct L{template<class C,class U=decltype(fake<C>()->data())> '
    'static U f(const C &);}; template<class C,class U=decltype(fake<C>()->data())> struct S{U u;}; '
    'static_assert(sizeof(S<V>)==sizeof(short*)&&sizeof(*L::f(V{}))==2,"");',
    'struct L{template<class C,class U=C*> static U f(const C &);}; static_assert(sizeof(*L::f(1))==4,"");',
    'template<class X> struct L{template<class C,class U=C> static U f(const C &);}; static_assert(sizeof(L<int>::f(1))==4,"");',
)
INVALID = (
    ('template<class T=int,int N> struct S;', 'cpp.invalid-template-default-order'),
    ('template<int N=3,class T> struct S;', 'cpp.invalid-template-default-order'),
    ('template<class T,int N=T::missing> struct S{int v[N];}; struct E{}; S<E> s;', 'cpp.undeclared'),
    ('int n; template<class T,int N=sizeof(T)+n> struct S{}; S<int> s;', 'cpp.nonconstant-template-argument'),
    ('template<class T,T v=> struct S;', 'cpp.invalid-template-default'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


def parse(source, target='arm64-apple-darwin'):
    parser = CppParser(target_triple=target)
    parser.parse(units(source, target)[0][1], 'unit.cpp')
    return parser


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


@pytest.mark.parametrize('target', TARGETS)
@pytest.mark.parametrize('source', VALID)
def test_constant_assertions_hold(source, target):
    parse(source, target)


@pytest.mark.parametrize('source,code', INVALID)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in VALID]
                         + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
