"""C++17 [depr.c.headers], [depr.ccomplex.syn], [cmplx.over], [dcl.inline].

The compatibility headers and the real-scalar norm overloads. Objects of
complex<T> are tested in test_cpp_library_values.py.
The reference compiles the *same* program against its own system headers.
"""
import os
import re
import shutil
import struct
import subprocess

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.owned_execution import (
    Execution, TARGET, compile_host_cpp, compile_reference_cpp, run_executable, write_host_executable,
)

HEAD = '#include <complex.h>\n#include <ccomplex>\n#include <complex>\n'
FP = ('float', 'double')
INTEGER = ('bool', 'char', 'signed char', 'unsigned char', 'wchar_t', 'short', 'unsigned short',
           'int', 'unsigned int', 'long', 'unsigned long', 'long long', 'unsigned long long')
UNITS = (
    ('provider.cpp', '#include <ccomplex>\n' + '''
double square(int n){ return std::norm(n); }
int kind(std::complex<double>*){return 13;}
int kind(std::complex<float>*){return 17;}
'''),
    ('entry.cpp', HEAD + '''
double square(int);
int kind(std::complex<double>*);
int kind(std::complex<float>*);
int pick(float){return 1;} int pick(double){return 2;} int pick(long double);
int cpp_test_entry(){
    // Implicit nullptr initialization is the supported standard route.
    // Explicit static_cast<T*>(nullptr) remains separately, negatively tested.
    std::complex<double>* zd=nullptr; std::complex<float>* zf=nullptr;
    if (kind(zd) != 13 || kind(zf) != 17) return 1;
    if (pick(std::norm(6.5f)) != 1 || pick(std::norm(6.5)) != 2 ||
        pick(std::norm(-50000)) != 2 || pick(std::norm(true)) != 2) return 2;
    if (square(-50000) != 2500000000.0 || std::norm(-3.5f) != 12.25f ||
        std::norm(-1.25) != 1.5625 || std::norm(true) != 1.0) return 3;
    double sign = -0.0;
    double posinf = 1.0/(-sign);
    double notnumber = sign/sign;
    if (std::norm(sign) != 0.0 || 1.0/std::norm(sign) != posinf ||
        std::norm(-posinf) != posinf || std::norm(notnumber) == std::norm(notnumber)) return 4;
    unsigned long long hi=18446744073709551615ULL;
    double accepted=18446744073709551616.0;
    if (std::norm(hi) != accepted*accepted) return 5;
    if (std::norm(-1.5L) != 2.25L || sizeof(std::norm(1.5L)) != sizeof(long double)) return 6;
    return 42;
}
'''),
)
EXPECTED = Execution(42, struct.pack('<i', 42), b'')


def parse(source, target=TARGET):
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(source, target_triple=target))
    return parser


@pytest.mark.parametrize('suffix', ('complex.h', 'ccomplex', 'complex'))
def test_real_compatibility_header_preserves_lookup_and_reserved_guards(suffix, tmp_path):
    source = '#include <'+suffix+'>\n' + HEAD + '''
#if defined(complex) || defined(I) || defined(__PCC_REAL_NORM) || defined(__PCC_REAL_NORM_FP)
#error leaked C macro or private arithmetic generator
#endif
'''
    std = parse(source).scope.names['std'].namespace_scope
    assert std.names['complex'].kind == 'class-template'
    functions = std.names['norm'].overloads
    poisoned = [f for f in functions if f.deleted_template]
    assert len(poisoned) == 1 and poisoned[0].defined
    assert sum(bool(f.template_parameters) for f in functions) == 2
    overloads = {f.parameters[0]: f for f in functions if not f.template_parameters}
    assert set(overloads) == {*FP, *INTEGER, 'long double'}
    for operand, f in overloads.items():
        assert f.dtype == ('double' if operand in INTEGER else operand)
        assert f.defined and f.definition_linkage == 'external_odr'
    with pytest.raises(RuntimeError, match='header not found'):
        preprocess_cpp('#include <'+suffix+'>\n', cpp_args=['-nostdinc'])
    (tmp_path/suffix).write_text('int user_owned_header;\n')
    text = preprocess_cpp('#include <'+suffix+'>\n', include_dirs=[str(tmp_path)])
    assert 'int user_owned_header;' in text and 'class complex;' not in text


def test_linux_arm64_inline_members_have_weak_linkage():
    parser = parse(HEAD + 'double placeholder(std::complex<double>*);', 'aarch64-unknown-linux-gnu')
    overloads = parser.scope.names['std'].namespace_scope.names['norm'].overloads
    scalar = [f for f in overloads if not f.template_parameters]
    assert len(scalar) == len(INTEGER) + 3
    for function in scalar:
        assert function.defined == (function.parameters[0] != 'long double')
        if function.defined:
            assert function.definition_linkage == 'external_odr'


@pytest.mark.parametrize('target', ('x86_64-pc-windows-msvc',))
def test_target_without_external_odr_keeps_declarations_not_strong_fallback(target):
    parser = parse(HEAD + 'double placeholder(std::complex<double>*);', target)
    overloads = parser.scope.names['std'].namespace_scope.names['norm'].overloads
    scalar = [f for f in overloads if not f.template_parameters]
    assert all(not f.defined for f in scalar) and len(scalar) == len(INTEGER)+3
    assert sum(f.deleted_template for f in overloads) == 1
    with pytest.raises(CppDiagnostic, match='external-ODR'):
        parse('namespace demo{inline int f(int x){return x;}}', target)


@pytest.mark.parametrize('source', (
    'namespace n { inline thread_local int global=1; }',
    'namespace n{inline inline int f(){return 0;}}',
    'namespace n{inline int f(){return 1;} inline int f(){return 2;}}',
    'namespace n{int f();inline double f(){return 1.0;}}',
    HEAD + 'int f(){return sizeof(std::complex<int>);}',
    HEAD + 'int f(std::complex<float> &z){z = std::proj(z); return 42;}',
    HEAD + 'int f(int *p){return std::norm(p);}',
    HEAD + 'enum E{v=3}; double f(){return std::norm(v);}',
    HEAD + 'void f(int *p){std::norm(p);}',
    HEAD + 'void f(int *p){decltype(std::norm(p))* q;}',
    'template<class T> int f(T) = delete; int g(){return f(3);}',
    'template<class T> int f(T) = delete; int g(){return sizeof(f(3));}',
    'template<class T> int f(T) = delete; int g(){decltype(f(3)) x;}',
    'template<class T> int f(T); template<class U> int f(U) = delete;',
    'template<class T> int f(T) = delete; template<class U> int f(U x){return 2;}',
    'template<class T> int f(T) = delete; int g(){return f<int>(3);}',

    HEAD + 'int f(){return int(std::conj(2));}',
))
def test_invalid_or_unimplemented_operations_never_publish_an_object(source):
    with pytest.raises(CppDiagnostic):
        parse(source)


def test_long_double_norm_is_diagnosed_without_binary128_arithmetic():
    with pytest.raises(CppDiagnostic) as error:
        parse(HEAD + 'int f(){return int(std::norm(0.5L));}', 'aarch64-unknown-linux-gnu')
    assert error.value.code == 'cpp.unsupported.extended-float'


def test_user_deleted_template_applies_only_after_normal_overload_selection():
    parser = parse('template<class T> int f(T) = delete; int f(int x){return x;} int g(){return f(42);}')
    group = parser.scope.names['f'].overloads
    assert sum(f.deleted_template for f in group) == 1
    assert not next(f for f in group if f.deleted_template).instances


def owned_artifact(monkeypatch):
    # Never invoke a host preprocessor/compiler/assembler/linker on the owned path.
    with monkeypatch.context() as m:
        def forbidden(*args, **kwargs):
            raise AssertionError('external process during owned C++ compile/object/link')
        m.setattr(subprocess, 'Popen', forbidden)
        return compile_host_cpp(tuple((n, preprocess_cpp(s, target_triple=TARGET)) for n,s in UNITS))


def test_two_original_translation_units_coalesce_typed_definitions(monkeypatch):
    artifact = owned_artifact(monkeypatch)
    # External inline definitions are emitted only where used. Both units
    # must contribute the weak int overload that the linker coalesces.
    for obj, used in zip(artifact.objects, ("i", "fdibye"), strict=True):
        symbols = parse_relocatable(obj).symbols
        definitions = {s.name: s.binding for s in symbols if s.section_index and s.name.startswith('_ZSt4norm')}
        assert definitions == {'_ZSt4norm' + suffix: 2 for suffix in used}


@pytest.mark.pcc_gate(platforms=('linux',), machines=('x86_64', 'amd64'))
def test_two_original_translation_units_execute(tmp_path, monkeypatch):
    artifact = owned_artifact(monkeypatch)
    output = tmp_path/'owned-elf'; write_host_executable(artifact, output)
    assert run_executable(output) == EXPECTED


def _assert_external_syntax(result, accepts, context):
    # Keep the oracle's acceptance rule. Report one compiler error, not the
    # process environment, invocation, include stack or full source listing.
    if (result.returncode == 0) == accepts:
        return
    match = re.search(rb'(?m)(?:^|(?::([0-9]+(?::[0-9]+)?))?: )((?:fatal )?error: [^\r\n]+)', result.stderr)
    diagnostic = match.group(2).decode('utf-8', 'replace') if match else 'no compiler error line'
    if match and match.group(1):
        diagnostic = match.group(1).decode('ascii') + ': ' + diagnostic
    diagnostic = re.sub(r"""(?<!\w)(?:[A-Za-z]:)?[/\\][^\s'"<>]+""", '<path>', diagnostic)
    diagnostic = ''.join(c if c.isprintable() else ' ' for c in diagnostic)[:240]
    expected = 'accept' if accepts else 'reject'
    pytest.fail(f'{context}: expected {expected}, exit {result.returncode}; {diagnostic}', pytrace=False)


@pytest.mark.integration
# The Windows reference compiler follows the Microsoft C++ ABI and dialect.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_scalar_complex_originals_match_separate_system_cxx17(tmp_path):
    compiler = shutil.which(os.environ.get('PCC_CPP_ORACLE', 'clang++'))
    assert compiler, 'explicit C++17 test reference is required'
    executable = compile_reference_cpp(UNITS, tmp_path/'reference', compiler=compiler)
    assert run_executable(executable) == EXPECTED
    # Directly compare the rejected calls as well. System headers are the
    # independent external oracle; compiling our bounded header in a second
    # invocation checks its source-level (not just PCC-parser) semantics.
    from pathlib import Path
    owned_include = Path(__file__).resolve().parents[2] / 'pcc/frontends/cpp/include'
    for label, settings in (('system', ()), ('owned', ('-nostdinc++', '-I' + str(owned_include)))):
        def check_syntax(source, accepts, case):
            action = subprocess.run([compiler, '-std=c++17', *settings, '-x', 'c++',
                                     '-fsyntax-only', '-'], input=source.encode(),
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            _assert_external_syntax(action, accepts, f'{label}/c++17/{case}')
        check_syntax(HEAD + 'double f(){return std::norm(true)+std::norm(-50000);}', True, 'norm(bool,int)')
        check_syntax(HEAD + 'double f(char16_t x, char32_t y){return std::norm(x)+std::norm(y);}',
                     True, 'norm(char16_t,char32_t)')
        # Check all three call-expression probes against each independent header,
        # not merely that the header parses after splitting the specializations.
        check_syntax(r"""
#include <type_traits>
struct C { int call(int) noexcept; };
using M = decltype(&C::call);
using F = int(*)(int);
static_assert(std::is_invocable_v<F,int>);
static_assert(std::is_invocable_v<M,C&,int> && std::is_invocable_v<M,C*,int>);
static_assert(!std::is_invocable_v<M,int,int> && !std::is_invocable_v<M,C*>);
static_assert(std::is_same_v<std::invoke_result_t<M,C&,int>,int>);
static_assert(std::is_same_v<std::invoke_result_t<M,C*,int>,int>);
static_assert(std::is_nothrow_invocable_v<M,C&,int> && std::is_nothrow_invocable_v<M,C*,int>);
""", True, 'direct and member call expression traits')
        for invalid in (
            'void f(int *p){std::norm(p);}',
            'void f(int *p){decltype(std::norm(p))* q;}',
            'enum E{v=3}; double f(){return std::norm(v);}',
        ):
            check_syntax(HEAD + invalid, False, invalid)


# Only compile-time type questions; deliberately no destructor call or object
# execution. The entire source is checked against each independent header set.
DESTRUCTOR_TRAITS = r'''
#include <type_traits>
struct Incomplete;
struct Plain { int value; };
struct CtorOnly { CtorOnly(); };
struct Defaulted { ~Defaulted() = default; };
struct Nontrivial { ~Nontrivial() noexcept; };
struct Throwing { ~Throwing() noexcept(false); };
struct MemberThrow { Throwing value; };
struct BaseThrow : Throwing {};
struct Deleted { ~Deleted() = delete; };
class Private { ~Private() = default; };
class Protected { protected: ~Protected() = default; };
struct PrivateBase : Private {};
struct ProtectedBase : Protected {};
struct MemberDeleted { Deleted value; };
struct MemberPrivate { Private value; };
struct VirtualMethod { virtual int method(); };
struct Abstract { virtual int method() = 0; };
struct VirtualDestructor { virtual ~VirtualDestructor() = default; };
union PlainUnion { int value; double other; };
union DeletedUnion { Deleted value; int other; };
enum Example { first };
using Function = int(char);
using QualifiedFunction = int(char) const;

template<class T, bool D, bool Trivial, bool Nothrow>
constexpr bool destruction =
    std::is_destructible<T>::value == D && std::is_destructible_v<T> == D &&
    std::is_trivially_destructible<T>::value == Trivial &&
    std::is_trivially_destructible_v<T> == Trivial &&
    std::is_nothrow_destructible<T>::value == Nothrow &&
    std::is_nothrow_destructible_v<T> == Nothrow &&
    std::is_same_v<typename std::is_destructible<T>::type, std::integral_constant<bool, D>> &&
    std::is_same_v<typename std::is_trivially_destructible<T>::type, std::integral_constant<bool, Trivial>> &&
    std::is_same_v<typename std::is_nothrow_destructible<T>::type, std::integral_constant<bool, Nothrow>>;
#define YES(T) static_assert(destruction<T, true, true, true>)
#define NO(T) static_assert(destruction<T, false, false, false>)
#define NONTRIVIAL(T) static_assert(destruction<T, true, false, true>)
#define MAYTHROW(T) static_assert(destruction<T, true, false, false>)
YES(bool); YES(int); YES(const volatile int); YES(decltype(nullptr)); YES(Example);
YES(Plain); YES(CtorOnly); YES(Defaulted); YES(ProtectedBase);
YES(PlainUnion); YES(VirtualMethod); YES(Abstract);
YES(int&); YES(const Plain&&); YES(Incomplete&); YES(Incomplete&&);
YES(Deleted&); YES(Private&&); YES(Function&); YES(Function*);
YES(int[2]); YES(const Plain[2][3]); YES(Plain(&)[2]);
NO(void); NO(const volatile void); NO(Function); NO(QualifiedFunction);
NO(int[]); NO(Plain[][2]); NO(Incomplete[]);
NO(Deleted); NO(Private); NO(Protected); NO(PrivateBase);
NO(MemberDeleted); NO(MemberPrivate); NO(DeletedUnion); NO(Deleted[2]); NO(Private[2][3]);
NONTRIVIAL(Nontrivial); NONTRIVIAL(VirtualDestructor); NONTRIVIAL(Nontrivial[2]);
MAYTHROW(Throwing); MAYTHROW(MemberThrow); MAYTHROW(BaseThrow);
MAYTHROW(const Throwing[2][3]);
#undef YES
#undef NO
#undef NONTRIVIAL
#undef MAYTHROW
'''


# An array of unknown bound is among the admitted inputs in
# [meta.unary.prop], N4659 table 42. Clang 19 with libstdc++ 14 rejects the class-form
# is_trivially_destructible<Incomplete[]> inside its own header, while GCC
# and the PCC header accept it. Keep that requirement in PCC's full source,
# and isolate only the known system-oracle limitation from the common cases.
INCOMPLETE_ARRAY_TRAITS = r"""
#include <type_traits>
struct Incomplete;
static_assert(!std::is_destructible<Incomplete[]>::value);
static_assert(!std::is_trivially_destructible<Incomplete[]>::value);
static_assert(!std::is_nothrow_destructible<Incomplete[]>::value);
static_assert(std::is_same_v<typename std::is_trivially_destructible<Incomplete[]>::type,std::false_type>);
"""


def _known_system_incomplete_array_diagnostic(result, *, full_template=False):
    if result.returncode == 0:
        return False
    errors = re.findall(rb"(?m)^.*?\berror: ([^\r\n]+)", result.stderr)
    incomplete = b"incomplete type 'Incomplete' used in type trait expression"
    missing_type = b"no type named 'type' in 'std::is_trivially_destructible<Incomplete[]>'"
    if len(errors) == 2 and set(errors) == {incomplete, missing_type}:
        return True
    if not full_template or errors != [incomplete]:
        return False
    # Clang's command-line diagnostic recovery can stop at the first error
    # when the same trait is instantiated through destruction<T,...>.
    # Admit only the exact system-header error and its full instantiation
    # chain, not a new source error or an arbitrary one-error failure.
    return bool(re.search(
        rb"(?m)^.*[/\\]include[/\\]c\+\+[/\\]14[/\\]type_traits:\d+:\d+: error: " +
        re.escape(incomplete) + rb"$", result.stderr
    )) and all(note in result.stderr for note in (
        b"note: in instantiation of template class 'std::is_trivially_destructible<Incomplete[]>' requested here",
        b"note: in instantiation of variable template specialization 'destruction<Incomplete[], false, false, false>' requested here",
        b"note: forward declaration of 'Incomplete'",
    ))


def test_known_incomplete_array_oracle_diagnostic_is_narrow():
    from types import SimpleNamespace
    exact = (b"type_traits:1407:23: error: incomplete type 'Incomplete' used in type trait expression\n"
             b"unit.cpp:35:64: error: no type named 'type' in 'std::is_trivially_destructible<Incomplete[]>'\n")
    assert _known_system_incomplete_array_diagnostic(SimpleNamespace(returncode=1, stderr=exact))
    for status, diagnostics in (
        (0, exact),
        (1, exact.splitlines()[0]),
        (1, exact.replace(b"Incomplete[]", b"Other[]")),
        (1, exact + b"unit.cpp:60:1: error: unrelated compile failure\n"),
        (1, b"error: compiler not found\n"),
    ):
        assert not _known_system_incomplete_array_diagnostic(
            SimpleNamespace(returncode=status, stderr=diagnostics))


def test_full_incomplete_array_oracle_diagnostic_is_narrow():
    from types import SimpleNamespace
    # CI #60's actual single-error diagnostic chain in both dialects.
    full = (
        b"/usr/bin/../lib/gcc/x86_64-linux-gnu/14/../../../../include/c++/14/type_traits:1407:23: "
        b"error: incomplete type 'Incomplete' used in type trait expression\n"
        b"<stdin>:30:10: note: in instantiation of template class "
        b"'std::is_trivially_destructible<Incomplete[]>' requested here\n"
        b"<stdin>:48:28: note: in instantiation of variable template specialization "
        b"'destruction<Incomplete[], false, false, false>' requested here\n"
        b"<stdin>:3:8: note: forward declaration of 'Incomplete'\n"
        b"1 error generated.\n"
    )
    result = SimpleNamespace(returncode=1, stderr=full)
    assert not _known_system_incomplete_array_diagnostic(result)
    assert _known_system_incomplete_array_diagnostic(result, full_template=True)
    for status, diagnostics in (
        (0, full),
        (1, full.splitlines()[0]),
        (1, full.replace(b"/include/c++/14/type_traits", b"/owned/type_traits")),
        (1, full.replace(b"trivially_destructible<Incomplete[]>", b"destructible<Incomplete[]>")),
        (1, full.replace(b"destruction<Incomplete[]", b"destruction<Other[]")),
        (1, full + b"unit.cpp:60:1: error: unrelated compile failure\n"),
    ):
        assert not _known_system_incomplete_array_diagnostic(
            SimpleNamespace(returncode=status, stderr=diagnostics), full_template=True)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
@pytest.mark.parametrize("standard", ("c++17", "c++20"))
def test_external_type_traits_destructibility(standard, record_property):
    from pathlib import Path
    compiler = shutil.which(os.environ.get('PCC_CPP_ORACLE', 'clang++'))
    assert compiler, 'explicit C++ reference is required'
    owned_include = Path(__file__).resolve().parents[2] / 'pcc/frontends/cpp/include'

    def syntax(source, settings=()):
        return subprocess.run([compiler, '-std=' + standard, '-pedantic-errors',
                               *settings, '-x', 'c++', '-fsyntax-only', '-'],
                              input=source.encode(), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=15)

    # Retain every common independent assertion, and verify the complete
    # original source against the owned header. Never reinterpret an
    # unexpected independent compiler failure as acceptance.
    assert DESTRUCTOR_TRAITS.count('NO(Incomplete[]);') == 1
    common = DESTRUCTOR_TRAITS.replace('NO(Incomplete[]);', '')
    _assert_external_syntax(syntax(common), True, f'system/{standard}/destructibility-common')
    probe = syntax(INCOMPLETE_ARRAY_TRAITS)
    if _known_system_incomplete_array_diagnostic(probe):
        full = syntax(DESTRUCTOR_TRAITS)
        # The full system source must fail for this same isolated reason.
        assert _known_system_incomplete_array_diagnostic(full, full_template=True), full.stderr
        record_property("system_incomplete_unknown_bound", "known_system_oracle_diagnostic")
        print("system reference: incomplete unknown-bound array is a known oracle limitation")
    else:
        _assert_external_syntax(probe, True, f'system/{standard}/incomplete-array')
        _assert_external_syntax(syntax(DESTRUCTOR_TRAITS), True, f'system/{standard}/destructibility')
        record_property("system_incomplete_unknown_bound", "accepted")
    owned_settings = ('-nostdinc++', '-I' + str(owned_include))
    _assert_external_syntax(syntax(DESTRUCTOR_TRAITS, owned_settings), True, f'owned/{standard}/destructibility')
    _assert_external_syntax(syntax(INCOMPLETE_ARRAY_TRAITS, owned_settings), True, f'owned/{standard}/incomplete-array')

    # Direct incomplete class is outside the standard trait precondition. The
    # legacy fallback deliberately diagnoses it instead of reporting false.
    # Probe the actual capability rather than guessing from compiler version:
    # modern compiler intrinsics keep their pre-existing behavior.
    features = subprocess.run([compiler, '-std=' + standard, '-E', '-P', '-x', 'c++', '-'],
                              input=b'''
#if defined(__GNUC__) && !defined(__clang__) && defined(__has_builtin)
#if __has_builtin(__has_trivial_destructor) && (!__has_builtin(__is_destructible) || !__has_builtin(__is_trivially_destructible) || !__has_builtin(__is_nothrow_destructible))
#define LEGACY 1
#endif
#endif
#ifdef LEGACY
legacy
#else
modern_or_other
#endif
''', stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
    assert features.returncode == 0 and features.stdout.strip() in (b'legacy', b'modern_or_other')
    if features.stdout.strip() == b'legacy':
        for trait in ('is_destructible', 'is_trivially_destructible', 'is_nothrow_destructible'):
            for dtype in ('Later', 'Later[2]'):
                source = '#include <type_traits>\nstruct Later;\nconstexpr bool answer = std::' + trait + '_v<' + dtype + '>;'
                _assert_external_syntax(syntax(source, ('-nostdinc++', '-I' + str(owned_include))),
                                        False, f'owned/{standard}/{trait}<{dtype}>')


@pytest.mark.parametrize('target', ('aarch64-apple-darwin', 'x86_64-unknown-linux-gnu'))
@pytest.mark.parametrize('standard', ('c++17', 'c++20'))
def test_owned_destructibility_keeps_intrinsics_with_gnu_compat_macro(target, standard):
    source = '''#include <type_traits>
struct Deleted { ~Deleted() = delete; };
struct Throwing { ~Throwing() noexcept(false); };
static_assert(std::is_destructible_v<int[2]> && std::is_trivially_destructible_v<int>);
static_assert(!std::is_destructible_v<Deleted> && !std::is_nothrow_destructible_v<Throwing>);
'''
    def preprocessed(extra):
        return preprocess_cpp(source, target_triple=target,
                              cpp_args=['-std=' + standard, *extra], line_markers=False)
    plain = preprocessed([])
    compat = preprocessed(['-D__GNUC__=14'])
    assert [line for line in plain.splitlines() if line.strip()] == [
        line for line in compat.splitlines() if line.strip()]
    for name in ('__is_destructible', '__is_trivially_destructible', '__is_nothrow_destructible'):
        assert name in compat
    assert '__pcc_destruct_query' not in compat
    CppParser(target_triple=target).parse(compat)
