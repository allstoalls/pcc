"""<chrono>: durations, points in time, their conversions and literals, and the clocks.

N4659 [time]. A conversion that loses precision has to be a cast, and floor,
ceil and round differ from it for negative values.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The shared compile-only library now owns both clock_gettime and nanosleep.
# Add only chrono's extra time symbol; keep all three as trapping stand-ins.
LIBRARY = TRAPPING_LIBRARY + '.globl time\ntime:\n  ud2\n'
PROGRAMS = (
    ('durations-points-and-clocks', 818099812, r'''
#include <chrono>
#include <type_traits>
''' + RECORDER + r'''
using namespace std::chrono;
template<class D> inline void show(D d) {
    printf("%lld*%lld/%lld ", (long long)d.count(), (long long)D::period::num, (long long)D::period::den);
}
template<class C> inline bool advances() {
    typename C::time_point a = C::now(), b = C::now();
    return a <= b && b - a < std::chrono::minutes(5) && b.time_since_epoch().count() > 0;
}
using Frames = duration<int, std::ratio<1, 30>>;
using Real = duration<double>;
struct Meter { long n; };
#ifdef PCC_CHRONO_REFERENCE
// [time.syn]: the library chooses a signed representation for milliseconds.
// [time.traits.specializations]: common duration uses the common rep and exact period.
static_assert(std::is_same<std::common_type<milliseconds, Frames>::type,
    duration<typename std::common_type<milliseconds::rep, Frames::rep>::type, std::ratio<1, 3000>>>::value, "");
#else
static_assert(std::is_same<std::common_type<milliseconds, Frames>::type, duration<long long, std::ratio<1, 3000>>>::value, "");
#endif
static_assert(std::is_convertible<seconds, milliseconds>::value && !std::is_convertible<milliseconds, seconds>::value, "");
static_assert(std::is_convertible<milliseconds, Real>::value && !std::is_constructible<seconds, double>::value, "");
static_assert(!std::is_convertible<int, seconds>::value && !std::is_convertible<Real, seconds>::value, "");
#ifdef PCC_CHRONO_REFERENCE
// [time.clock.hires]: high_resolution_clock may alias either clock.
static_assert(std::is_same<system_clock::time_point::clock, system_clock>::value
    && std::is_same<high_resolution_clock::time_point::clock, high_resolution_clock>::value
    && std::ratio_less_equal<high_resolution_clock::period, system_clock::period>::value
    && std::ratio_less_equal<high_resolution_clock::period, steady_clock::period>::value, "");
#else
static_assert(sizeof(system_clock::time_point) == 8 && std::is_same<high_resolution_clock, steady_clock>::value, "");
#endif
static_assert(steady_clock::is_steady && !system_clock::is_steady, "");
static_assert(std::is_trivially_copyable<seconds>::value, "");

int cpp_test_entry() {
    seconds s(5);
    milliseconds ms = s;
    show(s); show(ms); show(s + milliseconds(250)); show(minutes(3) - s); show(Frames(45) + s); printf("\n");
    show(s * 3); show(4 * s); show(s / 2); show(s % 3); show(milliseconds(5250) % s); show(-s); show(+minutes(1)); printf("\n");
    printf("%lld %d %.2f\n", (long long)(minutes(2) / s), s == milliseconds(5000), Real(milliseconds(1250)).count());
    printf("%d%d%d%d%d%d\n", s < milliseconds(5001), s > minutes(1), s <= seconds(5), s >= hours(1), s != minutes(1), Real(.5) < s);
    show(duration_cast<seconds>(milliseconds(-1999))); show(floor<seconds>(milliseconds(-1999)));
    show(ceil<seconds>(milliseconds(1001))); show(round<seconds>(milliseconds(2500))); show(round<seconds>(milliseconds(3500)));
    show(round<seconds>(milliseconds(-2501))); show(duration_cast<minutes>(Real(200.5))); show(duration_cast<Frames>(milliseconds(1010))); printf("\n");
    ms += seconds(1); ms -= milliseconds(1); ms *= 2; ms /= 3; show(ms); ms %= 1000; show(ms); ms++; ++ms; ms--; show(ms--); show(ms);
    ms %= milliseconds(100); show(ms); printf("\n");
    show(seconds::zero()); printf("%d %d\n", seconds::min().count() < 0, seconds::max().count() > 0);
    show(abs(seconds(-7))); show(abs(milliseconds(7))); printf("\n");

    using namespace std::literals;
    show(1h); show(2min); show(30s); show(40ms); show(50us); show(60ns); show(1h + 2min + 30s); printf("\n");

    using Point = time_point<system_clock, milliseconds>;
    Point p(milliseconds(12345)), q;
    show(p.time_since_epoch()); show(q.time_since_epoch()); show((p + 5s).time_since_epoch()); show((1min + p).time_since_epoch());
    show((p - 345ms).time_since_epoch()); show(p - Point(2s)); printf("\n");
    p += 55ms; p -= 1s;
    time_point<system_clock, microseconds> fine = p;
    show(fine.time_since_epoch()); show(floor<seconds>(p).time_since_epoch()); show(ceil<seconds>(p).time_since_epoch());
    show(round<seconds>(p).time_since_epoch()); show(time_point_cast<seconds>(p).time_since_epoch()); printf("\n");
    printf("%d%d%d%d%d%d\n", fine == p, p != q, p < q, p > q, p <= fine, q >= p);
    printf("%lld %d\n", (long long)system_clock::to_time_t(system_clock::from_time_t(1700000000)),
           (Point::min)() < (Point::max)());
    printf("%d%d%d\n", advances<system_clock>(), advances<steady_clock>(), advances<high_resolution_clock>());
    auto start = steady_clock::now();
    std::time_t now = std::time(nullptr);
    auto difference = system_clock::now() - system_clock::from_time_t(now);
    printf("%d %d\n", difference < 10s && difference > -10s, steady_clock::now() - start < 60s);
    timespec wait = {0, 2000000};
    nanosleep(&wait, nullptr);
    printf("%d\n", duration_cast<microseconds>(steady_clock::now() - start).count() >= 1900);
  return recorded();
}
'''),
    ('floating-literals', 1796377540, r'''
#include <chrono>
''' + RECORDER + r'''
int cpp_test_entry() {
    using namespace std::literals;
    printf("%.3f %.3f %.3f %d\n", (double)(1.5h).count(), (double)(2.5s).count(), (double)std::chrono::milliseconds(0.25ms == 250us ? 4 : 5).count(), 90min == 1.5h);
    auto exact = 1.25us;
    printf("%.3f %.3f %lld\n", (double)(2.5ns).count(), (double)(0.5min + exact).count(),
           (long long)std::chrono::duration_cast<std::chrono::nanoseconds>(exact).count());
  return recorded();
}
'''),
)
INVALID = (
    '#include <chrono>\nstd::chrono::seconds s = std::chrono::milliseconds(5);',
    '#include <chrono>\nstd::chrono::seconds s = 5;',
    '#include <chrono>\nstd::chrono::seconds s(2.5);',
    '#include <chrono>\nusing namespace std::chrono;\nbool f(system_clock::time_point a, steady_clock::time_point b) { return a < b; }',
    '#include <chrono>\nusing namespace std::chrono;\nauto g(steady_clock::time_point a, steady_clock::time_point b) -> decltype(a + b);',
    '#include <chrono>\nstd::chrono::duration<int, int> d;',
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


# The x86-64 backend does not return a long double yet.
LINUX = tuple(row for row in PROGRAMS if row[0] not in ('floating-literals',))


@pytest.mark.parametrize('name,expected,source', LINUX, ids=[row[0] for row in LINUX])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    for symbol in ("clock_gettime", "nanosleep", "time"):
        assert LIBRARY.count(f"\n{symbol}:\n  ud2\n") == 1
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
    # Check the same chrono contracts without assuming the PCC clock aliases
    # and duration representations are the development library's choices.
    assert run_reference_cpp((('unit.cpp', '#define PCC_CHRONO_REFERENCE 1\n' + source),),
                             tmp_path, 'c++20') == expected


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
