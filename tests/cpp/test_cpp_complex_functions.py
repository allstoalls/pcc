"""Arithmetic, transcendental functions and streams of std::complex, N4659 [complex.ops], [complex.transcendentals].

C11 Annex G gives the values for infinities, NaNs and signed zeros.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl atan2\natan2:\n  ud2\n.globl atan2f\natan2f:\n  ud2\n.globl copysign\ncopysign:\n  ud2\n.globl copysignf\ncopysignf:\n  ud2\n.globl cos\ncos:\n  ud2\n.globl cosf\ncosf:\n  ud2\n.globl cosh\ncosh:\n  ud2\n.globl coshf\ncoshf:\n  ud2\n.globl exp\nexp:\n  ud2\n.globl expf\nexpf:\n  ud2\n.globl fmax\nfmax:\n  ud2\n.globl fmaxf\nfmaxf:\n  ud2\n.globl frexp\nfrexp:\n  ud2\n.globl frexpf\nfrexpf:\n  ud2\n.globl hypot\nhypot:\n  ud2\n.globl hypotf\nhypotf:\n  ud2\n.globl ldexp\nldexp:\n  ud2\n.globl ldexpf\nldexpf:\n  ud2\n.globl log\nlog:\n  ud2\n.globl logf\nlogf:\n  ud2\n.globl sin\nsin:\n  ud2\n.globl sinf\nsinf:\n  ud2\n.globl sinh\nsinh:\n  ud2\n.globl sinhf\nsinhf:\n  ud2\n.globl sqrt\nsqrt:\n  ud2\n.globl sqrtf\nsqrtf:\n  ud2\n.globl tan\ntan:\n  ud2\n.globl tanf\ntanf:\n  ud2\n.globl strtod\nstrtod:\n  ud2\n.globl strtof\nstrtof:\n  ud2\n'
PROGRAMS = (
    ('first-look', 1921770729, r'''
#include <complex>
#include <sstream>
''' + RECORDER + r'''
int cpp_test_entry() {
  std::complex<double> a(3, 4), b(1, -2);
  std::complex<double> q = a / b, r = std::sqrt(a), e = std::exp(std::complex<double>(0, 1));
  a *= b;
  printf("%g %g %g %g\n", a.real(), a.imag(), q.real(), q.imag());
  printf("%.6f %.6f %.6f %.6f\n", r.real(), r.imag(), e.real(), e.imag());
  std::stringstream text;
  text << std::complex<float>(1.5f, -2) << " (7)";
  std::complex<float> x, y;
  text >> x >> y;
  printf("%g %g %g %g\n", x.real(), x.imag(), y.real(), y.imag());
  return recorded();
}
'''),
    ('near', 1969649848, r'''
#include <complex>
''' + RECORDER + r'''
typedef std::complex<double> C; typedef std::complex<float> F;
template <class T> bool near(std::complex<T> a, std::complex<T> b, T e) { return std::abs(a - b) <= e * (1 + std::abs(b)); }
template <class T> int all(T e) { typedef std::complex<T> Z; int bad = 0, n = 0; T v[] = {T(-30), T(-2.5), T(-1), T(-0.3), T(-1e-3), T(0), T(1e-3), T(0.7), T(1), T(3), T(20)};
  for (T a : v) for (T b : v) { Z z(a, b); ++n; auto check = [&](const char *w, Z x, Z y) { if (!near(x, y, e)) { ++bad; if (bad < 20) printf("%s (%g,%g): (%g,%g) (%g,%g)\n", w, (double)a, (double)b, (double)x.real(), (double)x.imag(), (double)y.real(), (double)y.imag()); } };
    Z r = std::sqrt(z); check("sqrt", r * r, z); if (std::abs(a) < 5 && std::abs(b) < 5) { Z s = std::sin(z), c = std::cos(z); check("sincos", s * s + c * c, Z(1)); check("tan", std::tan(z) * c, s); Z sh = std::sinh(z), ch = std::cosh(z); check("sinhcosh", ch * ch - sh * sh, Z(1)); check("tanh", std::tanh(z) * ch, sh); check("exp", sh + ch, std::exp(z)); }
    check("asin", std::sin(std::asin(z)), z); check("acos", std::cos(std::acos(z)), z); check("asinh", std::sinh(std::asinh(z)), z); check("acosh", std::cosh(std::acosh(z)), z);
    if (std::abs(z - Z(1)) > T(1e-2) && std::abs(z + Z(1)) > T(1e-2) && std::abs(z) < 5) check("atanh", std::tanh(std::atanh(z)), z); if (std::abs(z - Z(0, 1)) > T(1e-2) && std::abs(z + Z(0, 1)) > T(1e-2) && std::abs(z) < 5) check("atan", std::tan(std::atan(z)), z);
    if (a != 0 || b != 0) { check("quotient", (z * Z(2, 3)) / z, Z(2, 3)); check("pow", std::complex<T>(std::pow(z, T(2))), z * z); check("log", std::exp(std::log(z)), z); check("div", T(1) / z * z, Z(1)); } Z k = z; k *= Z(1, 2); k /= Z(1, 2); check("compound", k, z); }
  return bad * 1000 + n; }
int entry() { int a = all<double>(1e-9), b = all<float>(2e-3f); std::complex<double> p = std::pow(2.0, C(0, 1)), q = std::pow(C(1, 2), 0.5), r = std::pow(F(1, 2), 2.0f), s = std::pow(2.0f, F(3, 0)); printf("%d %d %.6f %.6f %.6f %.6f %.6f %.6f %.6f\n", a, b, p.real(), p.imag(), q.real(), q.imag(), r.real(), r.imag(), s.real()); return a + b; }
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('conversions', 5142221, r'''
#include <complex>
typedef std::complex<double> C; typedef std::complex<float> F; typedef std::complex<long double> L;
int take(C z) { return (int)z.real(); }
int cpp_test_entry() { constexpr F f(1.5f, 2); C d = f; L l = d; F g(d); C e(l); e = f; e += f; e -= F(1, 0);
  e *= F(0, 1); e /= L(0, 1); d = l;
  static_assert(!std::is_convertible_v<C, F> && std::is_convertible_v<F, C> && std::is_constructible_v<F, L> && !std::is_convertible_v<L, C>); C h = {1, 2}; h += 1; h = 5; bool same = e == C(2, 4) && 5.0 == h && h == 5.0 && h != 4.0 && 2.0 - C(1, 1) == C(1, -1) && C(1, 1) - 1.0 == C(0, 1) && 1.0 + C(1, 1) == C(1, 1) + 1.0; return take(f) + (int)g.imag() * 10 + (int)l.imag() * 100 + (int)e.real() * 1000 + (int)e.imag() * 10000 + same * 100000 + (int)h.real() * 1000000; }
'''),
    ('pow', 21325, r'''
#include <complex>
int cpp_test_entry() { std::complex<float> y(2, 1), r = std::pow(3.0f, y);
  std::complex<double> z = std::pow(2.0, std::complex<double>(0, 1)), w = std::pow(std::complex<double>(1, 2), 2), q = std::pow(std::complex<double>(1, 2), 0.5), u = std::pow(std::complex<double>(1, 2), std::complex<double>(0.5, 1)); return (int)(r.real() * 100) + (int)(r.imag() * 100) * 3 + (int)(z.real() * 1000) * 7 + (int)(z.imag() * 1000) * 11 + (int)(w.real() * 10) + (int)(w.imag() * 10) + (int)(q.real() * 1000) + (int)(u.imag() * 10000); }
'''),
    ('complex-stream', 318467240, r'''
#include <complex>
#include <sstream>
''' + RECORDER + r'''
int entry() {
  std::stringstream s; std::complex<float> a(1, 2), b; std::complex<double> c(1.5, -0.25), d;
  s << a << ' ' << c; printf("%s\n", s.str().c_str());
  s >> b >> d; printf("%g %g %g %g\n", b.real(), b.imag(), d.real(), d.imag());
  std::stringstream t("7 (8) (9,1 (3;4)"); std::complex<double> e;
  for (int i = 0; i < 4; ++i) { bool ok = bool(t >> e); printf("%d %g %g\n", ok, e.real(), e.imag()); }
  return 0;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('formats', 1041793558, r'''
#include <complex>
#include <iomanip>
#include <sstream>
''' + RECORDER + r'''
int entry() { std::ostringstream out;
  std::complex<double> big(1e300, -2.5e299), z(0.5, 3);
  out << std::fixed << std::setprecision(400) << big << '\n' << std::setprecision(2) << std::setfill('*');
  out << std::setw(16) << z << '|' << std::left << std::setw(16) << z << '|' << std::showpos << z << '\n';
  out << std::scientific << std::complex<float>(1, 2) << std::complex<long double>(3, 4) << std::endl;
  out << std::noshowpos; std::wostringstream w; w << std::complex<double>(1, 2.5); out << w.str().size() << (w.str() == L"(1,2.5)") << '\n';
  std::istringstream i("(1 , 2 ) 5; (1;2)"); std::complex<double> v;
  i >> v; out << v << i.good(); i >> v; out << v << i.good() << char(i.get()); i >> v; out << v << i.fail() << i.eof();
  printf("%s\n", out.str().c_str()); return 0;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
)
INVALID = (
    '#include <complex>\nstd::complex<float> f(std::complex<double> a){std::complex<float> b=a;return b;}',
    '#include <complex>\nbool f(std::complex<double> a){return a<a;}',
    '#include <complex>\nauto f(std::complex<double> a,std::complex<float> b){return a*b;}',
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
