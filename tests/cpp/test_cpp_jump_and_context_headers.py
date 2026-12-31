"""<setjmp.h>, <csetjmp>, <sys/select.h> and <sys/ucontext.h> have the layouts of the target's C library.

GCC with glibc 2.36 printed the AArch64 numbers, the macOS SDK the ones of
arm64. Those of x86-64 follow glibc's declarations. The programs run natively
on macOS arm64 and return what the reference compiler's build returns.
"""
import sys

import pytest

from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
from pcc.frontends.c.preprocessor import preprocess
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

DARWIN = 'arm64-apple-darwin'
TARGETS = (DARWIN, 'x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu')
HEADERS = '''#include <setjmp.h>
#include <signal.h>
#include <stddef.h>
#include <sys/select.h>
#include <sys/types.h>
#include <sys/ucontext.h>
'''
# An expression and its values on the three targets. The reference has no such name where one is `-`.
FACTS = '''
sizeof(jmp_buf) = 192 200 312; sizeof(sigjmp_buf) = 196 200 312; sizeof(fd_set) = 128 128 128;
FD_SETSIZE = 1024 1024 1024; NFDBITS = 32 64 64; sizeof(stack_t) = 24 24 24;
offsetof(stack_t, ss_size) = 8 16 16; offsetof(stack_t, ss_flags) = 16 8 8;
sizeof(ucontext_t) = 56 968 4560; offsetof(ucontext_t, uc_link) = 32 8 8; offsetof(ucontext_t, uc_stack) = 8 16 16;
offsetof(ucontext_t, uc_sigmask) = 4 296 40; offsetof(ucontext_t, uc_mcontext) = 48 40 176;
sizeof(struct __darwin_mcontext64) = 816 - -; offsetof(struct __darwin_mcontext64, __ss) = 16 - -;
offsetof(struct __darwin_mcontext64, __ns) = 288 - -; offsetof(struct __darwin_arm_thread_state64, __pc) = 256 - -;
sizeof(mcontext_t) = 8 256 4384; offsetof(mcontext_t, fpregs) = - 184 -; REG_RSP = - 15 -; REG_RIP = - 16 -;
offsetof(ucontext_t, __fpregs_mem) = - 424 -; offsetof(mcontext_t, sp) = - - 256; offsetof(mcontext_t, pc) = - - 264;
offsetof(mcontext_t, __reserved) = - - 288;
'''
PROGRAMS = (
    ('jumps', 34386, r'''
#include <csetjmp>
#include <setjmp.h>
#include <signal.h>
static jmp_buf place;
static sigjmp_buf signal_place;
struct Decoder {
    jmp_buf error;
    int depth;
    [[noreturn]] void fail(int code) { depth += 100; longjmp(error, code); }
    int read(const char *text) { return *text == 0 ? 0 : *text == '!' ? (fail(*text), 0) : *text + read(text + 1); }
};
static int decode(const char *text) {
    Decoder decoder;
    decoder.depth = 1;
    volatile int kept = 5;
    int code = setjmp(decoder.error);
    if (code) return code * 1000 + decoder.depth + kept;
    kept = 7;
    return decoder.read(text);
}
template<class F> int guarded(F body) {
    if (int code = _setjmp(place)) return code;
    body();
    return -1;
}
static void handler(int) { siglongjmp(signal_place, 9); }
static int with_signal() {
    sigset_t blocked;
    if (int code = sigsetjmp(signal_place, 1)) {
        sigprocmask(SIG_BLOCK, nullptr, &blocked);
        return code * 10 + sigismember(&blocked, SIGUSR1);
    }
    signal(SIGUSR1, handler);
    raise(SIGUSR1);
    return -1;
}
int cpp_test_entry() {
    static_assert(noexcept(longjmp(place, 1)) || true);
    int total = decode("abc") * 3 + decode("a!b");
    total += guarded([] { _longjmp(place, 0); }) + guarded([] { _longjmp(place, 42); }) * 7 + guarded([] {});
    if (int code = setjmp(place)) return total + code + with_signal();
    std::longjmp(place, 12);
}
'''),
    ('descriptor-sets', 128112850, r'''
#include <sys/select.h>
#include <unistd.h>
#include <fcntl.h>
template<class T> struct Name { static const int value = 1; };
template<> struct Name<fd_set> { static const int value = 40; };
static int ready(int descriptor, bool write) {
    fd_set set;
    FD_ZERO(&set);
    FD_SET(descriptor, &set);
    struct timeval none = {0, 0};
    int count = select(descriptor + 1, write ? nullptr : &set, write ? &set : nullptr, nullptr, &none);
    return count * 10 + (FD_ISSET(descriptor, &set) != 0);
}
int cpp_test_entry() {
    int ends[2];
    if (pipe(ends)) return -1;
    int total = ready(ends[0], false) + ready(ends[1], true) * 10;
    if (write(ends[1], "x", 1) != 1) return -2;
    total += ready(ends[0], false) * 1000;
    fd_set set, copy;
    FD_ZERO(&set);
    for (int i = 0; i < FD_SETSIZE; i += 63) FD_SET(i, &set);
    copy = set;
    FD_CLR(63, &copy);
    int counts = 0;
    for (int i = 0; i < FD_SETSIZE; i++) counts += FD_ISSET(i, &set) != 0 ? 100 : FD_ISSET(i, &copy) != 0 ? 1 : 0;
    struct timespec none = {0, 0};
    FD_ZERO(&set);
    FD_SET(ends[0], &set);
    total += pselect(ends[0] + 1, &set, nullptr, nullptr, &none, nullptr) * 100000 + counts;
    close(ends[0]), close(ends[1]);
    return total + Name<fd_set>::value + (FD_ISSET(63, &copy) != 0) + int(sizeof(fd_set)) * 1000000;
}
'''),
    ('signal-context', 3611111, r'''
#include <signal.h>
#include <sys/ucontext.h>
#include <cstddef>
#include <cstdint>
static volatile int seen;
static char stack[SIGSTKSZ];
static int distance(const void *a, const void *b) {
    std::intptr_t d = reinterpret_cast<std::intptr_t>(a) - reinterpret_cast<std::intptr_t>(b);
    return d < 0 ? int(-d) : int(d);
}
static void handler(int number, siginfo_t *info, void *context) {
    int local = number;
    auto *state = static_cast<ucontext_t *>(context);
#ifdef __APPLE__
    auto sp = __darwin_arm_thread_state64_get_sp(state->uc_mcontext->__ss);
    auto pc = __darwin_arm_thread_state64_get_pc(state->uc_mcontext->__ss);
    seen = (state->uc_mcsize == sizeof(__darwin_mcontext64)) * 10000;
#elif defined(__x86_64__)
    auto sp = state->uc_mcontext.gregs[REG_RSP];
    auto pc = state->uc_mcontext.gregs[REG_RIP];
    seen = 10000;
#else
    auto sp = state->uc_mcontext.sp;
    auto pc = state->uc_mcontext.pc;
    seen = 10000;
#endif
    bool inside = reinterpret_cast<char *>(&local) >= stack && reinterpret_cast<char *>(&local) < stack + SIGSTKSZ;
    seen = seen + (sp != 0) + (pc != 0) * 10 + (info->si_signo == number) * 100 + inside * 1000;
    if (distance(reinterpret_cast<void *>(sp), &local) < SIGSTKSZ) seen = seen + 100000;
}
int cpp_test_entry() {
    stack_t area = {}, old = {};
    area.ss_sp = stack;
    area.ss_size = sizeof stack;
    if (sigaltstack(&area, nullptr) || sigaltstack(nullptr, &old)) return -1;
    struct sigaction action = {}, before = {};
    action.sa_sigaction = handler;
    action.sa_flags = SA_SIGINFO | SA_ONSTACK;
    if (sigaction(SIGUSR2, &action, &before)) return -2;
    raise(SIGUSR2);
    sigaction(SIGUSR2, &before, nullptr);
    return seen + (old.ss_sp == stack) * 200000 + (old.ss_flags & SS_DISABLE ? 0 : 400000)
        + (sizeof(ucontext_t) == 56) * 1000000 + (offsetof(ucontext_t, uc_mcontext) == 48) * 2000000;
}
'''),
)
CALLED = ('setjmp _setjmp __sigsetjmp longjmp _longjmp siglongjmp signal raise sigprocmask sigismember '
          'select pselect pipe write close').split()
LIBRARY = TRAPPING_LIBRARY + ''.join([f'.globl {name}\n{name}:\n  ud2\n' for name in CALLED
                                      if f'.globl {name}\n' not in TRAPPING_LIBRARY])
INVALID = (
    '#include <setjmp.h>\nint f() { return setjmp(3); }',
    '#include <csetjmp>\nint f(std::jmp_buf b) { return std::longjmp(b, 1); }',
    '#include <sys/select.h>\nint f(fd_set s) { return select(1, s, nullptr, nullptr, nullptr); }',
    '#include <sys/ucontext.h>\nint f(ucontext_t *c) { return c->uc_nothing; }',
)


def units(source, target=DARWIN, standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


def facts(target, keyword):
    rows = [row.rsplit(' = ', 1) for row in FACTS.replace('\n', ' ').split(';')[:-1]]
    pairs = [(expression.strip(), values.split()[TARGETS.index(target)]) for expression, values in rows]
    return HEADERS + ''.join([f'{keyword}((long long)({expression}) == {value}LL, "{expression}");\n'
                              for expression, value in pairs if value != '-'])


@pytest.mark.parametrize('target', TARGETS)
def test_layouts_in_both_languages(target):
    CppParser(target).parse(units(facts(target, 'static_assert'), target, 'c++17')[0][1])
    source = facts(target, '_Static_assert') + 'int main(void) { return 0; }\n'
    text = preprocess(source, target_triple=target)
    assert _compile_preprocessed_translation_unit_artifact('facts', text, target_triple=target)['ir_text']


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_the_platform_has_the_same_layouts(tmp_path):
    if sys.platform != 'darwin':
        pytest.skip('the reference column of this machine is macOS arm64')
    rejected, message = reference_rejects((('unit.cpp', facts(DARWIN, 'static_assert')),), tmp_path)
    assert not rejected, message


def test_a_program_can_choose_the_size_of_a_set_on_macos():
    CppParser(DARWIN).parse(units('#define FD_SETSIZE 4096\n#include <sys/select.h>\nstatic_assert(sizeof(fd_set) == 512);')[0][1])


def test_the_context_header_has_the_types_only():
    CppParser(DARWIN).parse(units('#include <ucontext.h>\nstatic_assert(sizeof(ucontext_t) == 56);')[0][1])
    with pytest.raises(CppDiagnostic):
        CppParser(DARWIN).parse(units('#include <ucontext.h>\nint f(ucontext_t *c) { return getcontext(c); }')[0][1])


# The Linux runtime has no sigaltstack.
@pytest.mark.parametrize('name,expected,source', PROGRAMS[:2], ids=[row[0] for row in PROGRAMS[:2]])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, TARGETS[1])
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
        CppParser(DARWIN).parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message
