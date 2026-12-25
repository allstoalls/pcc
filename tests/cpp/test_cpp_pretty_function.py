"""The text of `__PRETTY_FUNCTION__` (type_spelling.py).

GCC manual, "Function Names as Strings". The spelling is that of Clang 21, recorded with a program that prints it.
Programs that use the text are in test_cpp_returned_lists_and_function_names.py.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp

DECLARATIONS = '''
#include <array>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <string_view>
#include <vector>
struct S {}; enum class E : char { A, B };
namespace m {
enum F { X };
struct O { enum G { Y }; enum class H { Z }; union U { int k; }; template <class T> struct I {}; };
inline namespace v { struct In {}; }
namespace { struct Hidden {}; }
template <class T> struct C { struct In {}; };
}
template <long V> struct L {}; template <unsigned V> struct U {}; template <char V> struct Ch {};
template <unsigned char V> struct Uc {}; template <bool V> struct B {}; template <E V> struct En {};
template <m::F V> struct Ef {}; template <m::O::G V> struct Eg {}; template <int... V> struct Ip {};
template <class... T> struct Pk {}; template <template <class> class T> struct TT {}; template <class T> struct Q {};
template <class T, class D = int> struct Df {};
template <class T> constexpr std::string_view text() { return __PRETTY_FUNCTION__; }
'''
# A type and its spelling, where it differs from the type as it is written here.
TYPES = (
    ('int',), ('unsigned long',), ('unsigned', 'unsigned int'), ('short',), ('signed char',), ('bool',), ('void',),
    ('long double',), ('char16_t',), ('wchar_t',), ('decltype(nullptr)', 'std::nullptr_t'), ('S',), ('E',),
    ('const char *',), ('const S &&',), ('int &',), ('int *&',), ('int *const *',), ('const volatile int *const',),
    ('int[3]',), ('const int[2]',), ('int[]',), ('int (&)[3]',), ('int (*)[2][3]',), ('const char *(&)[2]',),
    ('int()', 'int ()'), ('void(int, char)', 'void (int, char)'), ('int (*)(int)',), ('void (&)(int)',),
    ('int (*[3])(int)',), ('int (*(*)(int))(char)',), ('void (S::*)(int) const',), ('int (S::*)()',),
    ('m::O::U',), ('m::O::I<int>',), ('m::O::H',), ('m::O::G',), ('m::F',), ('const m::O *',), ('m::v::In', 'm::In'),
    ('m::Hidden', 'm::(anonymous namespace)::Hidden'), ('m::C<m::C<int>>',), ('m::C<int>::In',),
    ('L<5>',), ('L<-5>',), ('U<7>',), ("Ch<'x'>",), ("Ch<'\\''>",), ("Ch<'\\n'>",), ('Ch<0>', "Ch<'\\x00'>"),
    ("Uc<65>", "Uc<'A'>"), ('Uc<200>', "Uc<'\\xc8'>"), ('B<true>',), ('En<E::B>',), ('En<E(9)>', 'En<9>'), ('Ef<m::X>',),
    ('Eg<m::O::Y>',), ('Ip<>',), ('Ip<1, 2>',), ('Pk<>',), ('Pk<int, char>',), ('TT<Q>',), ('Df<int>',),
    ('Df<int, int>', 'Df<int>'), ('Df<int, char>',),
    ('std::string',), ('std::wstring',), ('std::string_view',), ('const std::string &',), ('std::vector<std::string>',),
    ('std::map<int, std::string>',), ('std::shared_ptr<int>',), ('std::unique_ptr<int>',), ('std::array<int, 3>',),
    ('std::function<void(int)>', 'std::function<void (int)>'), ('std::less<>', 'std::less<void>'),
    ('std::true_type', 'std::integral_constant<bool, true>'),
)
# Declarations, a call and the text that it returns.
V = 'constexpr std::string_view '
P = '{ return __PRETTY_FUNCTION__; }'
FUNCTIONS = (
    (V + 'f(int a[3], const char *const *, int (*)(int, char)) ' + P, 'f(0, 0, 0)',
     'std::string_view f(int *, const char *const *, int (*)(int, char))'),
    ('static inline ' + V + 'f() noexcept ' + P, 'f()', 'std::string_view f()'),
    ('constexpr auto f(int) -> const char * ' + P, 'std::string_view(f(1))', 'const char *f(int)'),
    ('constexpr auto f() ' + P, 'std::string_view(f())', 'auto f()'),
    ('namespace n { inline namespace w { namespace { ' + V + 'f() ' + P + ' } } }', 'n::f()',
     'std::string_view n::(anonymous namespace)::f()'),
    ('template <class T, int N, class... R> ' + V + 'f(const T (&)[N], R...) ' + P + ' constexpr int a[2]{};',
     "f(a, 1, 'c')", 'std::string_view f(const T (&)[N], R...) [T = int, N = 2, R = <int, char>]'),
    ('template <class T, class... R> ' + V + 'f(T, R...) ' + P, 'f(1)',
     'std::string_view f(T, R...) [T = int, R = <>]'),
    ('template <int... N> ' + V + 'f() ' + P, 'f<1, 2>()', 'std::string_view f() [N = <1, 2>]'),
    ('template <class T> ' + V + 'f(m::C<T>, const m::C<T *> &) ' + P, 'f(m::C<int>(), m::C<int *>())',
     'std::string_view f(C<T>, const C<T *> &) [T = int]'),
    ('template <class T> ' + V + 'f(T) ' + P + 'template <> ' + V + 'f(char) ' + P, "f('c')", 'std::string_view f(char)'),
    ('template <template <class> class T> ' + V + 'f() ' + P, 'f<Q>()', 'std::string_view f() [T = Q]'),
    ('template <E e, bool b, char c, long l, unsigned u, m::F x> ' + V + 'f() ' + P, "f<E::B, true, 'x', -5, 7, m::X>()",
     "std::string_view f() [e = E::B, b = true, c = 'x', l = -5L, u = 7U, x = m::X]"),
    ('template <E e, short s, unsigned char u, wchar_t w, char32_t v, unsigned long long l> ' + V + 'f() ' + P,
     "f<E(7), 3, 65, L'w', U'\\x1F600', 8>()",
     "std::string_view f() [e = (E)7, s = (short)3, u = (unsigned char)'A', w = L'w', v = U'\\\\U0001f600', l = 8ULL]"),
    ('void g(int); template <void (*p)(int)> ' + V + 'f() ' + P, 'f<g>()', 'std::string_view f() [p = &g]'),
    ('template <void (*p)(int)> ' + V + 'f() ' + P, 'f<nullptr>()', 'std::string_view f() [p = nullptr]'),
    ('struct T { ' + V + 'f(int) const & ' + P + ' };', 'T().f(1)', 'std::string_view T::f(int) const &'),
    ('struct T { static ' + V + 'f() ' + P + ' };', 'T::f()', 'static std::string_view T::f()'),
    ('struct T { ' + V + 'operator()(int, ...) ' + P + ' };', 'T()(1)', 'std::string_view T::operator()(int, ...)'),
    ('struct T { constexpr operator const char *() const ' + P + ' }; constexpr const char *c = T();', 'std::string_view(c)',
     'const char *T::operator const char *() const'),
    ('struct T { const char *p; constexpr T(int) : p(0) { p = __PRETTY_FUNCTION__; } };', 'std::string_view(T(1).p)',
     'T::T(int)'),
    ('template <class T> struct D { template <class W> ' + V + 'f(W) const ' + P + ' };', 'D<int>().f(1.5)',
     'std::string_view D<int>::f(W) const [T = int, W = double]'),
    ('template <class T> struct D { struct In { static ' + V + 'f() ' + P + ' }; };', 'D<S>::In::f()',
     'static std::string_view D<S>::In::f() [T = S]'),
    ('template <class T> struct D; template <class T> struct D<T *> { static ' + V + 'f() ' + P + ' };', 'D<int *>::f()',
     'static std::string_view D<int *>::f() [T = int *]'),
    ('template <class T> struct D; template <> struct D<char> { static ' + V + 'f() ' + P + ' };', 'D<char>::f()',
     'static std::string_view D<char>::f()'),
    ('constexpr auto f = [](auto x) ' + P + ';', 'std::string_view(f(1))', 'auto (anonymous class)::operator()(auto) const '
     '[x:auto = int]'),
)
# Clang spells the types of the member of a class template with the parameters of the template.
DIFFERENT = (
    ('template <class T> struct D { ' + V + 'f(T) ' + P + ' };', 'D<int>().f(1)', 'std::string_view D<int>::f(int) [T = int]'),
)
GAPS = (
    ('const char *f(){return 0;}const char *a=__PRETTY_FUNCTION__;', 'cpp.unsupported.function-names'),
)


def parse(source, target='arm64-apple-darwin'):
    text = preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++20'])
    return CppParser(target).parse(text, 'unit.cpp')


@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'))
def test_types_are_spelled_as_clang_does(target):
    rows = [(row[0], row[-1].replace('\\', '\\\\')) for row in TYPES]
    parse(DECLARATIONS + '\n'.join(['static_assert(text<%s>() == "std::string_view text() [T = %s]");' % row for row in rows]),
          target)


@pytest.mark.parametrize('declarations,call,expected', FUNCTIONS + DIFFERENT)
def test_functions_are_spelled(declarations, call, expected):
    parse(DECLARATIONS + declarations + '\nstatic_assert(%s == "%s");' % (call, expected))


@pytest.mark.parametrize('source,code', GAPS)
def test_missing_forms_are_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code
