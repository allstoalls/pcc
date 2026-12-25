"""Class templates with a constant parameter whose type depends on earlier parameters.

N4659 [temp.param]/4,9, [temp.arg.nontype]/2: `enable_if_t<..., int> = 0` and `typename id<T>::type V`.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('ranges-constants-and-defaults', 42574633, r'''
''' + RECORDER + r'''
template<class T> struct is_int { static constexpr bool value = false; };
template<> struct is_int<int> { static constexpr bool value = true; };
template<> struct is_int<long> { static constexpr bool value = true; };
template<bool B, class T> struct enable_if {};
template<class T> struct enable_if<true, T> { using type = T; };
template<bool B, class T> using enable_if_t = typename enable_if<B, T>::type;
template<class T> struct id { using type = T; };
template<class I, bool one = false, enable_if_t<is_int<I>::value, int> = 0> struct Iterator {
    I v; explicit Iterator(I x) : v(x) {}
    I operator*() const { return v; }
    Iterator &operator++() { ++v; return *this; }
    bool operator==(const Iterator &o) const { if constexpr (one) return o.v < 0 || v == o.v; else return v == o.v; }
    bool operator!=(const Iterator &o) const { return !(*this == o); }
};
template<class I, bool one = false, enable_if_t<is_int<I>::value, bool> = true> struct Range {
    using iterator = Iterator<I, one>;
    iterator first, last; Range(I x, I y) : first(x), last(y) {}
    iterator begin() const { return first; }
    iterator end() const { return last; }
};
template<class T, typename id<T>::type V> struct Constant { static constexpr T value = V; T get() const { return V; } };
template<class T, typename id<T>::type V = 3> struct Declared;
template<class T, typename id<T>::type V> struct Declared { T x; int size() const { return sizeof(V); } T sum() const { return x + V; } };
template<class T> long total(const Declared<T> &d) { return d.sum(); }
template<class A, class B> struct same { static constexpr bool value = false; };
template<class A> struct same<A, A> { static constexpr bool value = true; };
static_assert(same<Constant<int, 1>, Constant<int, 1>>::value && !same<Constant<int, 1>, Constant<int, 2>>::value);
int cpp_test_entry() {
    int t = 0; for (int i : Range<int>(0, 5)) t += i; printf("%d ", t);
    for (long i : Range<long, true>(3, 6)) printf("%ld ", i);
    for (long i : Range<long, true>(0, -4)) printf("never %ld ", i);
    printf("\n");
    Constant<int, 4> a; Constant<long, 5> b; Constant<bool, true> c; Constant<unsigned char, 200> d;
    printf("%d %ld %d %d %d\n", a.get(), b.get(), int(c.get()), int(d.get()), Constant<int, 7>::value);
    Declared<int> e{4}; Declared<long> f{4}; Declared<char, 'b'> g{1};
    printf("%ld %ld %d %d %d %d\n", total(e), total(f), e.size(), f.size(), g.size(), int(g.sum()));
  return recorded();
}
'''),
    ('enclosing-template', 247534167, r'''
''' + RECORDER + r'''
template <class T> struct Outer {
  template <class U, typename Outer<U>::type V> struct Inner { static constexpr int value = V + sizeof(U); };
  using type = T;
};
int cpp_test_entry() {
  printf("%d %d\n", Outer<int>::Inner<char, 3>::value, Outer<char>::Inner<long, 100000>::value);
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> struct id { using type = T; }; template<class T, typename id<T>::type V> struct C {}; C<unsigned char, 300> c;',
    'template<class T> struct id {}; template<class T, typename id<T>::type V> struct C {}; C<int, 3> c;',
    'template<bool B, class T> struct enable_if {}; template<class T> struct enable_if<true, T> { using type = T; }; template<class T, typename enable_if<sizeof(T) == 4, int>::type = 0> struct C {}; C<char> c;',
    'template<class T> struct id { using type = T; }; template<class T, typename id<T>::type V> struct C {}; C<int, int> c;',
)
GAPS = (
    ('template<class T> struct id { using type = T; }; template<class T, typename id<T>::type V> using A = T; A<int, 3> a;', 'cpp.unsupported.non-type-template-parameters'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
