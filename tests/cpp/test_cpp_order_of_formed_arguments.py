"""Partial ordering of class templates whose arguments nothing is deduced from.

N4659 [temp.class.order], [temp.deduct.type]/5, [temp.res]/3.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('members-of-dependent-classes', 172321, r'''
struct Inner {
  using type = int;
  static constexpr int size = 3;
};
template <class T>
struct Box {
  using member = Inner;
  T value;
};
template <class T>
struct Same {
  using type = T;
};

template <class T, class U>
struct Pick {
  static int get() { return 0; }
};
template <class T>
struct Pick<T, typename Same<T>::type> {
  static int get() { return 1; }
};
template <class T>
struct Pick<T *, typename Same<T *>::type> {
  static int get() { return 2 + int(sizeof(T)); }
};
template <class T>
struct Pick<Box<T>, typename Same<Box<T>>::type> {
  static int get() { return 20 + int(sizeof(T)); }
};

template <class T, class U>
struct Link {
  static int get() { return 0; }
};
template <class T>
struct Link<T, typename T::member::type *> {
  static int get() { return 1; }
};
template <class T>
struct Link<Box<T>, typename Box<T>::member::type *> {
  static int get() { return 2; }
};
template <class T>
struct Link<T, typename T::member::type (*)(T)> {
  static int get() { return 3; }
};

struct Named {
  using member = Inner;
};

int cpp_test_entry() {
  int first = Pick<int, char>::get() + Pick<int, int>::get() * 3 + Pick<char *, char *>::get() * 5 +
              Pick<Box<short>, Box<short>>::get() * 7;
  int second = Link<Named, int *>::get() + Link<Box<int>, int *>::get() * 10 +
               Link<Named, int (*)(Named)>::get() * 100 + Link<Named, char *>::get() * 1000;
  return first * 1000 + second;
}
'''),
)
VALID = (
    'template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
    'int v = 0; }; template <class T> struct P<T, typename A<T>::type> { static const int v = 1; }; '
    'template <class T> struct P<T *, typename A<T *>::type> { static const int v = 2; }; '
    'static_assert(P<int *, int *>::v == 2 && P<int, int>::v == 1);',
    'template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
    'int v = 0; }; template <class T, class U> struct P<T *, U> { static const int v = 1; }; template '
    '<class T> struct P<T *, typename A<T *>::type> { static const int v = 2; }; static_assert(P<int *, '
    'int *>::v == 2 && P<int *, int>::v == 1);',
    'template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
    'int v = 0; }; template <class T> struct P<A<T>, typename A<T>::type> { static const int v = 1; }; '
    'template <class T> struct P<A<T *>, typename A<T *>::type> { static const int v = 2; }; '
    'static_assert(P<A<int *>, int *>::v == 2 && P<A<int>, int>::v == 1);',
    'template <class T, int N> struct A { }; template <class T> struct P { static const int v = 0; }; '
    'template <class T> struct P<A<T, sizeof(T)>> { static const int v = 1; }; template <class T> struct '
    'P<A<T *, sizeof(T *)>> { static const int v = 2; }; static_assert(P<A<int *, 8>>::v == 2 && P<A<int, '
    '4>>::v == 1 && P<A<int, 5>>::v == 0);',
    'template <class T> struct A { using type = T; }; template <class T, class U, class V> struct P { '
    'static const int v = 0; }; template <class T, class U> struct P<T, U, typename A<U>::type> { static '
    'const int v = 1; }; template <class T, class U> struct P<T *, U *, typename A<U *>::type> { static '
    'const int v = 2; }; static_assert(P<int *, char *, char *>::v == 2 && P<int, char, char>::v == 1);',
    'template <class T> struct I { using type = T; }; template <class T, class U> struct P; template '
    '<class T> struct P<T, typename I<T>::type> { }; template <class T> struct P<typename I<T>::type, T> { }; ',
    'template <class T> struct A { using type = T; }; template <class T> struct D { }; template <class T, '
    'class U> struct P { static const int v = 0; }; template <class T> struct P<D<T>, D<typename '
    'A<T>::type>> { static const int v = 1; }; template <class T> struct P<D<T *>, D<typename A<T '
    '*>::type>> { static const int v = 2; }; static_assert(P<D<int *>, D<int *>>::v == 2 && P<D<int>, '
    'D<int>>::v == 1);',
    'template <class T> struct A { using type = T; }; template <class T> struct D { }; template <class T, '
    'class U> struct P { static const int v = 0; }; template <class T> struct P<D<T>, D<typename '
    'A<D<T>>::type>> { static const int v = 1; }; template <class T> struct P<D<T *>, D<typename A<D<T '
    '*>>::type>> { static const int v = 2; }; static_assert(P<D<int *>, D<D<int *>>>::v == 2 && P<D<int>, '
    'D<D<int>>>::v == 1);',
    'template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
    'int v = 0; }; template <class T> struct P<T, typename A<const T>::type> { static const int v = 1; }; '
    'template <class T> struct P<T *, typename A<const T *>::type> { static const int v = 2; }; '
    'static_assert(P<int *, int *const>::v == 1 && P<int *, const int *>::v == 2);',
    'template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
    'int v = 0; }; template <class T> struct P<T, typename A<T>::type> { static const int v = 1; }; '
    'template <class T> struct P<T &, typename A<T &>::type> { static const int v = 2; }; template <class '
    'T> struct P<const T, typename A<const T>::type> { static const int v = 3; }; static_assert(P<int &, '
    'int &>::v == 2 && P<const int, const int>::v == 3 && P<int, int>::v == 1);',
    'template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
    'int v = 0; }; template <class T> struct P<T, typename A<T>::type> { static const int v = 1; }; '
    'template <> struct P<int, typename A<int>::type> { static const int v = 2; }; static_assert(P<int, '
    'int>::v == 2 && P<char, char>::v == 1);',
    'template <bool B, class T = void> struct E { }; template <class T> struct E<true, T> { using type = '
    'T; }; template <class T, class U = void> struct P { static const int v = 0; }; template <class T> '
    'struct P<T, typename E<(sizeof(T) > 1)>::type> { static const int v = 1; }; template <class T> struct '
    'P<T *, typename E<(sizeof(T *) > 1)>::type> { static const int v = 2; }; static_assert(P<int *>::v == '
    '2 && P<int>::v == 1 && P<char>::v == 0);',
    'template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
    'int v = 0; }; template <class T> struct P<T, typename A<T>::type> { static const int v = 1; }; '
    'template <class T> struct P<T *, typename A<int>::type> { static const int v = 2; }; int i = P<int *, '
    'int>::v; static_assert(P<int *, int>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T, class U> struct P { static const int v = 0; }; template <class T> struct P<T, typename '
    'T::type::inner> { static const int v = 1; }; template <class T> struct P<C<T>, typename '
    'C<T>::type::inner> { static const int v = 2; }; static_assert(P<C<int>, int>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T, class U> struct P { static const int v = 0; }; template <class T> struct P<T, typename T::type> { '
    'static const int v = 1; }; template <class T> struct P<C<T>, typename C<T>::type> { static const int '
    'v = 2; }; static_assert(P<C<int>, In>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T> struct D { }; template <class T, class U> struct P { static const int v = 0; }; template <class T> '
    'struct P<T, D<typename T::type::inner>> { static const int v = 1; }; template <class T> struct '
    'P<C<T>, D<typename C<T>::type::inner>> { static const int v = 2; }; static_assert(P<C<int>, '
    'D<int>>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T> struct D { }; template <class T, class U> struct P { static const int v = 0; }; template <class T> '
    'struct P<T, D<typename T::type::inner> *> { static const int v = 1; }; template <class T> struct '
    'P<C<T>, D<typename C<T>::type::inner> *> { static const int v = 2; }; static_assert(P<C<int>, D<int> '
    '*>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T> struct D { }; template <class T, class U> struct P { static const int v = 0; }; template <class T> '
    'struct P<T, typename T::type::inner *> { static const int v = 1; }; template <class T> struct P<C<T>, '
    'typename C<T>::type::inner *> { static const int v = 2; }; static_assert(P<C<int>, int *>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T> struct D { }; template <class T, class U> struct P { static const int v = 0; }; template <class T> '
    'struct P<T, void(typename T::type)> { static const int v = 1; }; template <class T> struct P<C<T>, '
    'void(typename C<T>::type)> { static const int v = 2; }; static_assert(P<C<int>, void(In)>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T> struct D { }; template <class T, class U> struct P { static const int v = 0; }; template <class T> '
    'struct P<T, void(typename T::type::inner)> { static const int v = 1; }; template <class T> struct '
    'P<C<T>, void(typename C<T>::type::inner)> { static const int v = 2; }; static_assert(P<C<int>, '
    'void(int)>::v == 2);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T, class U> struct P { static const int v = 0; }; template <class T> struct P<T, typename '
    'C<T>::type::inner &> { static const int v = 1; }; static_assert(P<int, int &>::v == 1 && P<int, '
    'int>::v == 0);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T, class U> struct P { static const int v = 0; }; template <class T> struct P<T, typename '
    'T::type::inner (*)(T)> { static const int v = 1; }; static_assert(P<C<int>, int (*)(C<int>)>::v == 1);',
    'struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
    'T> struct Q { }; template <class T> Q<typename T::type::inner *> f(T); template <class T> Q<typename '
    'T::type::inner *> f(T) { return {}; } void g() { f(C<int>()); }',
)
GAPS = (
    ('template <class T> struct A { template <class U> struct B { }; }; template <class T> struct P { '
     'static const int v = 0; }; template <class T> struct P<typename A<int>::template B<T>> { static '
     'const int v = 1; }; template <class T> struct P<typename A<int>::template B<T *>> { static const int '
     'v = 2; }; static_assert(P<A<int>::B<int *>>::v == 2 && P<A<int>::B<int>>::v == 1);',
     'cpp.unsupported.class-templates'),
    ('template <bool B, class T = void> struct E { using type = T; }; template <class T, class U = void> '
     'struct P { static const int v = 0; }; template <class T> struct P<T *, typename E<sizeof(T) == '
     '4>::type> { static const int v = 1; }; template <class T> struct P<const T *, typename E<sizeof(T) '
     '== 4>::type> { static const int v = 2; }; static_assert(P<const int *>::v == 2 && P<int *>::v == 1);',
     'cpp.unsupported.class-templates'),
    ('template <class T> struct A { using type = T; }; template <class T> struct D { }; template <class T, '
     'class U> struct P { static const int v = 0; }; template <class T, class U> struct P<D<T>, D<U>> { '
     'static const int v = 1; }; template <class T> struct P<D<T *>, D<typename A<T *>::type>> { static '
     'const int v = 2; }; static_assert(P<D<int *>, D<int *>>::v == 2 && P<D<int>, D<char>>::v == 1);',
     'cpp.unsupported.class-templates'),
    ('template <class T> struct A { using type = T; }; template <class T, class U> struct P { static const '
     'int v = 0; }; template <class T> struct P<T, typename A<T>::type> { static const int v = 1; }; '
     'template <class T> struct P<int *, T> { static const int v = 2; }; int i = P<int *, int *>::v;',
     'cpp.unsupported.class-templates'),
    ('struct In { using inner = int; }; template <class T> struct C { using type = In; }; template <class '
     'T, class U> struct P { static const int v = 0; }; template <class T, class U> struct P<T, U> ; '
     'template <class T> struct P<C<T>, typename C<T>::type> { static const int v = 2; }; '
     'static_assert(P<C<int>, In>::v == 2);',
     'cpp.unsupported.class-templates'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
