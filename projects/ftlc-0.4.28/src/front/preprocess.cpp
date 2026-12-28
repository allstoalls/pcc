// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <span>

#include "front/intarith.h"
#include "front/lexer_raw.cpp"
#include "front/ast.h"

namespace Ftl {
inline int binary_precedence(Tok k, ExprKind& op) {
    switch (k) {
        case Tok::PipePipe: op = ExprKind::LogOr; return 1;
        case Tok::AmpAmp: op = ExprKind::LogAnd; return 2;
        case Tok::Pipe: op = ExprKind::BitOr; return 3;
        case Tok::Caret: op = ExprKind::BitXor; return 4;
        case Tok::Amp: op = ExprKind::BitAnd; return 5;
        case Tok::EqEq: op = ExprKind::Eq; return 6;
        case Tok::Ne: op = ExprKind::Ne; return 6;
        case Tok::Lt: op = ExprKind::Lt; return 7;
        case Tok::Gt: op = ExprKind::Gt; return 7;
        case Tok::Le: op = ExprKind::Le; return 7;
        case Tok::Ge: op = ExprKind::Ge; return 7;
        case Tok::Shl: op = ExprKind::Shl; return 8;
        case Tok::Shr: op = ExprKind::Shr; return 8;
        case Tok::Plus: op = ExprKind::Add; return 9;
        case Tok::Minus: op = ExprKind::Sub; return 9;
        case Tok::Star: op = ExprKind::Mul; return 10;
        case Tok::Slash: op = ExprKind::Div; return 10;
        case Tok::Percent: op = ExprKind::Rem; return 10;
        default: return -1;
    }
}

namespace {

struct Macro {
    bool function_like = false;
    bool variadic = false;
    bool has_va_opt = false;
    bool has_paste = false;
    u32 serial = 0;
    Vec<u32> params;
    Vec<Token> body;
    Vec<u8> info;
};
struct MacroTable {
    UnorderedMap<u32, Macro> map;
    struct Source {
        const u8* end;
        u32 nsym, str_base, lazy_base, nstr, nlazy;
        bool spellings;
    };
    struct Lazy {
        const u8* at;
        u32 sym;
        u16 src;
        bool taken;
    };
    Vec<Source> sources;
    Vec<Lazy> lazy;
    Vec<u64> lazy_bits;
    usize live = 0;
    const char* text_at = nullptr;
    LexResult* text_lx = nullptr;
    u32 text_line = 1;
    u8 predefined = 0;
    u8 ldbl = 0;
    bool text_hidden = false;
    u32 str_from = 0, str_to = 0;
    bool maybe_lazy(u32 sym) const {
        return (sym >> 6) < lazy_bits.size() && (lazy_bits[sym >> 6] >> (sym & 63) & 1);
    }
    Lazy* lazy_of(u32 sym) {
        Lazy* e = std::lower_bound(lazy.data(), lazy.data() + lazy.size(), sym,
                                   [](const Lazy& a, u32 s) { return a.sym < s; });
        return e != lazy.data() + lazy.size() && e->sym == sym && !e->taken ? e : nullptr;
    }
    [[gnu::noinline]] Macro* decode(u32 sym);
    static constexpr u16 text_src = 0xffff;
    void add_text(StringView text, LexResult& l, UnorderedSet<u32>& names);
    Macro* decode_text(u32 sym, const char* at);
    void show_text(bool on) {
        if (!text_at || on != text_hidden) return;
        text_hidden = !on;
        for (Lazy& e : lazy)
            if (e.src != text_src) continue;
            else if (on) e.taken = false, ++live;
            else live -= !e.taken, e.taken = true, map.erase(e.sym);
    }
    Macro* find(u32 sym) {
        auto it = map.find(sym);
        if (it != map.end()) return &it->second;
        return maybe_lazy(sym) ? decode(sym) : nullptr;
    }
    bool contains(u32 sym) { return map.contains(sym) || (maybe_lazy(sym) && lazy_of(sym)); }
    void drop_lazy(u32 sym) {
        if (maybe_lazy(sym))
            if (Lazy* e = lazy_of(sym)) e->taken = true, --live;
    }
    u32 busy = 0;
    struct Retired {
        Vec<UnorderedMap<u32, Macro>::node_type> v;
        Retired() = default;
        Retired(const Retired&) {}
        Retired& operator=(const Retired&) { return *this; }
    } retired;
    void retire(u32 sym) {
        if (busy) [[unlikely]]
            if (auto nh = map.extract(sym)) retired.v.push_back(std::move(nh));
    }
    Macro& operator[](u32 sym) {
        drop_lazy(sym);
        retire(sym);
        return map[sym];
    }
    void erase(u32 sym) {
        drop_lazy(sym);
        retire(sym);
        map.erase(sym);
    }
    usize size() const { return map.size() + live; }
    template <class F>
    void for_each_name(F f) const {
        for (auto& [sym, m] : map) f(sym);
        for (const Lazy& e : lazy)
            if (!e.taken) f(e.sym);
    }
    UnorderedMap<u32, Macro>& all() {
        for (Lazy& e : lazy)
            if (!e.taken) decode(e.sym);
        return map;
    }
};
struct MacroArgs {
    Vec<Vec<Token>> v;
    usize n = 0;
    usize size() const { return n; }
    bool empty() const { return n == 0; }
    Vec<Token>& operator[](usize k) { return v[k]; }
    Vec<Token>& back() { return v[n - 1]; }
    void add() {
        if (n == v.size()) v.emplace_back();
        else v[n].clear();
        ++n;
    }
    void resize(usize k) {
        while (n < k) add();
        n = k;
    }
    void clear() { n = 0; }
};

void MacroTable::add_text(StringView text, LexResult& l, UnorderedSet<u32>& names) {
    text_at = text.data(), text_lx = &l;
    Vec<Lazy> add;
    for (usize at = 0; at < text.size(); at = text.find('\n', at) + 1) {
        StringView ln = text.substr(at + 8);
        u32 sym = interner().intern(ln.substr(0, ln.find_first_of("( \n")));
        names.insert(sym);
        map.erase(sym);
        Lazy* e = std::lower_bound(lazy.data(), lazy.data() + lazy.size(), sym,
                                   [](const Lazy& a, u32 s) { return a.sym < s; });
        Lazy r{reinterpret_cast<const u8*>(text.data() + at), sym, text_src, false};
        if (e != lazy.data() + lazy.size() && e->sym == sym) live += e->taken, *e = r;
        else add.push_back(r);
    }
    std::ranges::stable_sort(add, {}, &Lazy::sym);
    usize n = lazy.size();
    for (usize k = 0; k < add.size(); ++k)
        if (k + 1 == add.size() || add[k + 1].sym != add[k].sym) {
            lazy.push_back(add[k]), ++live;
            if ((add[k].sym >> 6) >= lazy_bits.size()) lazy_bits.resize((add[k].sym >> 6) + 1, 0);
            lazy_bits[add[k].sym >> 6] |= u64{1} << (add[k].sym & 63);
        }
    std::inplace_merge(lazy.begin(), lazy.begin() + n, lazy.end(),
                       [](const Lazy& a, const Lazy& b) { return a.sym < b.sym; });
}
Macro* MacroTable::decode_text(u32 sym, const char* at) {
    StringView ln(at, usize(std::strchr(at, '\n') - at));
    Vec<Token> v;
    RawLexer rl(ln, *text_lx, v);
    rl.line = text_line + u32(std::count(text_at, at, '\n'));
    rl.run();
    Macro m;
    usize k = 3;
    static const u32 sym_va = interner().intern("__VA_ARGS__");
    if (ln[8 + interner().name(sym).size()] == '(') {
        m.function_like = true;
        for (++k; v[k].kind != Tok::RParen; ++k)
            if (v[k].kind == Tok::Ellipsis) m.params.push_back(sym_va), m.variadic = true;
            else if (v[k].kind == Tok::Ident) m.params.push_back(v[k].sym);
        ++k;
    }
    for (usize b = k; v[k].kind != Tok::Eof; ++k) {
        Token& t = m.body.emplace_back(v[k]);
        if (k > b) t.space = ln[t.col - 2] == ' ' || ln[t.col - 2] == '\t';
        if (t.kind == Tok::Ident) text_lx->pasted_syms.push_back(t.sym);
    }
    return &map.try_emplace(sym, std::move(m)).first->second;
}

static bool listed_word(StringView list, StringView n) {
    for (usize at = list.find(n); at != StringView::npos; at = list.find(n, at + 1))
        if (at > 0 && list[at - 1] == ' ' && at + n.size() < list.size() && list[at + n.size()] == ' ') return true;
    return false;
}
}

int tgmath_generic(StringView n) {
    //@names-reported (not names the compiler looks up: the library image may leave them out)
    static const StringView complex_too =
        " acos asin atan acosh asinh atanh cos sin tan cosh sinh tanh exp log pow sqrt fabs ";
    static const StringView real_only =
        " atan2 cbrt ceil copysign erf erfc exp2 expm1 fdim floor fma fmax fmin fmod frexp hypot ilogb ldexp lgamma"
        " llrint llround log10 log1p log2 logb lrint lround nearbyint nextafter nexttoward remainder remquo round"
        " scalbn scalbln tgamma trunc roundeven fmaximum fminimum llogb nextup nextdown carg cimag conj cproj creal ";
    //@end
    static const StringView kept_name = "rint";
    if (n == kept_name) return 1;
    if (n.size() < 3 || n.size() > 10) return 0;
    return listed_word(complex_too, n) ? 2 : listed_word(real_only, n) ? 1 : 0;
}

#if defined(FTL_ARCH_X64) || defined(FTL_ARCH_WASM)
static constexpr HeaderInt arch_header_ints[] = {{"FE_INVALID", 1}, {"FE_DIVBYZERO", 4}, {"FE_OVERFLOW", 8},
    {"FE_UNDERFLOW", 16}, {"FE_INEXACT", 32}, {"FE_ALL_EXCEPT", 61}, {"FE_TONEAREST", 0}, {"FE_DOWNWARD", 0x400},
    {"FE_UPWARD", 0x800}, {"FE_TOWARDZERO", 0xc00}, {"FP_ILOGB0", -2147483647LL - 1},
    {"FP_ILOGBNAN", -2147483647LL - 1}, {"MAP_32BIT", 0x40}, {"SYS_read", 0}, {"SYS_write", 1}, {"SYS_open", 2},
    {"SYS_close", 3}, {"SYS_stat", 4}, {"SYS_fstat", 5}, {"SYS_lstat", 6}, {"SYS_poll", 7}, {"SYS_lseek", 8},
    {"SYS_mmap", 9}, {"SYS_mprotect", 10}, {"SYS_munmap", 11}, {"SYS_brk", 12}, {"SYS_rt_sigaction", 13},
    {"SYS_rt_sigprocmask", 14}, {"SYS_ioctl", 16}, {"SYS_pread64", 17}, {"SYS_pwrite64", 18}, {"SYS_readv", 19},
    {"SYS_writev", 20}, {"SYS_access", 21}, {"SYS_pipe", 22}, {"SYS_select", 23}, {"SYS_sched_yield", 24},
    {"SYS_mremap", 25}, {"SYS_madvise", 28}, {"SYS_dup", 32}, {"SYS_dup2", 33}, {"SYS_nanosleep", 35},
    {"SYS_getpid", 39}, {"SYS_sendfile", 40}, {"SYS_socket", 41}, {"SYS_connect", 42}, {"SYS_accept", 43},
    {"SYS_sendto", 44}, {"SYS_recvfrom", 45}, {"SYS_sendmsg", 46}, {"SYS_recvmsg", 47}, {"SYS_shutdown", 48},
    {"SYS_bind", 49}, {"SYS_listen", 50}, {"SYS_getsockname", 51}, {"SYS_getpeername", 52}, {"SYS_socketpair", 53},
    {"SYS_setsockopt", 54}, {"SYS_getsockopt", 55}, {"SYS_clone", 56}, {"SYS_fork", 57}, {"SYS_vfork", 58},
    {"SYS_execve", 59}, {"SYS_exit", 60}, {"SYS_wait4", 61}, {"SYS_kill", 62}, {"SYS_uname", 63}, {"SYS_fcntl", 72},
    {"SYS_flock", 73}, {"SYS_fsync", 74}, {"SYS_fdatasync", 75}, {"SYS_truncate", 76}, {"SYS_ftruncate", 77},
    {"SYS_getcwd", 79}, {"SYS_chdir", 80}, {"SYS_rename", 82}, {"SYS_mkdir", 83}, {"SYS_rmdir", 84},
    {"SYS_unlink", 87}, {"SYS_readlink", 89}, {"SYS_chmod", 90}, {"SYS_gettimeofday", 96}, {"SYS_getrlimit", 97},
    {"SYS_getuid", 102}, {"SYS_getgid", 104}, {"SYS_geteuid", 107}, {"SYS_getppid", 110}, {"SYS_gettid", 186},
    {"__NR_gettid", 186}, {"SYS_futex", 202}, {"SYS_epoll_create", 213}, {"SYS_getdents64", 217},
    {"SYS_clock_gettime", 228}, {"SYS_clock_nanosleep", 230}, {"SYS_exit_group", 231}, {"SYS_epoll_wait", 232},
    {"SYS_epoll_ctl", 233}, {"SYS_tgkill", 234}, {"SYS_openat", 257}, {"SYS_newfstatat", 262},
    {"SYS_epoll_pwait", 281}, {"SYS_accept4", 288}, {"SYS_eventfd2", 290}, {"SYS_epoll_create1", 291},
    {"SYS_pipe2", 293}, {"SYS_prlimit64", 302}, {"SYS_getrandom", 318}, {"__NR_getrandom", 318},
    {"SYS_memfd_create", 319}, {"SYS_statx", 332}, {"SYS_io_uring_setup", 425}, {"SYS_io_uring_enter", 426},
    {"SYS_io_uring_register", 427}, {"SYS_close_range", 436}, {"SYS_ioprio_set", 251}, {"SYS_ioprio_get", 252},
    {"SYS_epoll_pwait2", 441}, {"O_DIRECTORY", 0200000}, {"O_NOFOLLOW", 0400000}, {"O_DIRECT", 040000},
    {"SYS_pidfd_open", 434}, {"O_TMPFILE", 020200000}, {"SYS_sched_setaffinity", 203}, {"__NR_sched_setaffinity", 203},
    {"__NR_sched_getaffinity", 204}, {"MINSIGSTKSZ", 2048}, {"SIGSTKSZ", 8192}, {"SYS_getcpu", 309},
    {"__NR_getcpu", 309}, {"SYS_waitid", 247}, {"__NR_waitid", 247}, {"SYS_pidfd_send_signal", 424},
    {"__NR_pidfd_send_signal", 424}, {"__NR_clone", 56}, {"__NR_futex", 202},
    {"SYS_perf_event_open", 298}, {"__NR_perf_event_open", 298}, {"SYS_personality", 135}, {"__NR_personality", 135}};
#elif defined(FTL_ARCH_A64)
static constexpr HeaderInt arch_header_ints[] = {{"FE_INVALID", 1}, {"FE_DIVBYZERO", 2}, {"FE_OVERFLOW", 4},
    {"FE_UNDERFLOW", 8}, {"FE_INEXACT", 16}, {"FE_ALL_EXCEPT", 31}, {"FE_TONEAREST", 0}, {"FE_DOWNWARD", 0x800000},
    {"FE_UPWARD", 0x400000}, {"FE_TOWARDZERO", 0xc00000}, {"FP_ILOGB0", -2147483647}, {"FP_ILOGBNAN", 2147483647},
    {"SYS_read", 63}, {"SYS_write", 64}, {"SYS_close", 57}, {"SYS_fstat", 80}, {"SYS_lseek", 62}, {"SYS_mmap", 222},
    {"SYS_mprotect", 226}, {"SYS_munmap", 215}, {"SYS_brk", 214}, {"SYS_rt_sigaction", 134},
    {"SYS_rt_sigprocmask", 135}, {"SYS_ioctl", 29}, {"SYS_pread64", 67}, {"SYS_pwrite64", 68}, {"SYS_readv", 65},
    {"SYS_writev", 66}, {"SYS_sched_yield", 124}, {"SYS_mremap", 216}, {"SYS_madvise", 233}, {"SYS_dup", 23},
    {"SYS_nanosleep", 101}, {"SYS_getpid", 172}, {"SYS_sendfile", 71}, {"SYS_socket", 198}, {"SYS_connect", 203},
    {"SYS_accept", 202}, {"SYS_sendto", 206}, {"SYS_recvfrom", 207}, {"SYS_sendmsg", 211}, {"SYS_recvmsg", 212},
    {"SYS_shutdown", 210}, {"SYS_bind", 200}, {"SYS_listen", 201}, {"SYS_getsockname", 204}, {"SYS_getpeername", 205},
    {"SYS_socketpair", 199}, {"SYS_setsockopt", 208}, {"SYS_getsockopt", 209}, {"SYS_clone", 220}, {"SYS_execve", 221},
    {"SYS_exit", 93}, {"SYS_wait4", 260}, {"SYS_kill", 129}, {"SYS_uname", 160}, {"SYS_fcntl", 25}, {"SYS_flock", 32},
    {"SYS_fsync", 82}, {"SYS_fdatasync", 83}, {"SYS_truncate", 45}, {"SYS_ftruncate", 46}, {"SYS_getcwd", 17},
    {"SYS_chdir", 49}, {"SYS_gettimeofday", 169}, {"SYS_getrlimit", 163}, {"SYS_getuid", 174}, {"SYS_getgid", 176},
    {"SYS_geteuid", 175}, {"SYS_getppid", 173}, {"SYS_gettid", 178}, {"__NR_gettid", 178}, {"SYS_futex", 98},
    {"SYS_getdents64", 61}, {"SYS_clock_gettime", 113}, {"SYS_clock_nanosleep", 115}, {"SYS_exit_group", 94},
    {"SYS_epoll_ctl", 21}, {"SYS_tgkill", 131}, {"SYS_openat", 56}, {"SYS_newfstatat", 79}, {"SYS_epoll_pwait", 22},
    {"SYS_accept4", 242}, {"SYS_eventfd2", 19}, {"SYS_epoll_create1", 20}, {"SYS_pipe2", 59}, {"SYS_prlimit64", 261},
    {"SYS_getrandom", 278}, {"__NR_getrandom", 278}, {"SYS_memfd_create", 279}, {"SYS_statx", 291},
    {"SYS_io_uring_setup", 425}, {"SYS_io_uring_enter", 426}, {"SYS_io_uring_register", 427}, {"SYS_close_range", 436},
    {"SYS_ioprio_set", 30}, {"SYS_ioprio_get", 31}, {"SYS_epoll_pwait2", 441}, {"O_DIRECTORY", 040000},
    {"O_NOFOLLOW", 0100000}, {"O_DIRECT", 0200000}, {"SYS_pidfd_open", 434}, {"O_TMPFILE", 020040000},
    {"SYS_sched_setaffinity", 122}, {"__NR_sched_setaffinity", 122}, {"__NR_sched_getaffinity", 123},
    {"SYS_getcpu", 168}, {"__NR_getcpu", 168}, {"SYS_waitid", 95}, {"__NR_waitid", 95},
    {"SYS_pidfd_send_signal", 424}, {"__NR_pidfd_send_signal", 424}, {"__NR_clone", 220}, {"__NR_futex", 98},
    {"SYS_perf_event_open", 241}, {"__NR_perf_event_open", 241}, {"SYS_personality", 92}, {"__NR_personality", 92},
#if defined(FTL_OS_MACOS)
    {"MINSIGSTKSZ", 32768}, {"SIGSTKSZ", 131072}};
#else
    {"MINSIGSTKSZ", 5120}, {"SIGSTKSZ", 16384}};
#endif
#endif

static bool known_system_header(StringView name) {
    static constexpr StringView hdrs[] = {"assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h",
        "inttypes.h", "iso646.h", "limits.h", "locale.h", "math.h", "setjmp.h", "signal.h", "stdalign.h", "stdarg.h",
        "stdatomic.h", "stdbit.h", "stdbool.h", "stdckdint.h", "stddef.h", "stdint.h", "stdio.h", "stdlib.h",
        "stdnoreturn.h", "string.h", "tgmath.h", "threads.h", "time.h", "uchar.h", "wchar.h", "wctype.h", "unistd.h",
        "strings.h", "alloca.h", "fcntl.h", "dirent.h", "pthread.h", "sched.h", "semaphore.h", "spawn.h", "poll.h",
        "termios.h", "dlfcn.h", "malloc.h", "memory.h", "endian.h", "byteswap.h", "getopt.h", "libgen.h", "fnmatch.h",
        "glob.h", "pwd.h", "grp.h", "utime.h", "netdb.h", "syslog.h", "regex.h", "iconv.h", "langinfo.h", "nl_types.h",
        "search.h", "wordexp.h", "cpuid.h", "elf.h", "link.h", "immintrin.h", "x86intrin.h", "x86gprintrin.h", "mmintrin.h",
        "emmintrin.h", "xmmintrin.h", "smmintrin.h", "tmmintrin.h", "nmmintrin.h", "pmmintrin.h", "wmmintrin.h",
        "stdc-predef.h", "features.h", "execinfo.h", "ucontext.h", "sys/ucontext.h", "err.h", "ftw.h", "paths.h", "sysexits.h",
        "ifaddrs.h", "mntent.h", "utmp.h", "values.h", "sys/types.h", "sys/time.h", "sys/stat.h", "sys/wait.h",
        "sys/mman.h", "sys/socket.h", "sys/epoll.h", "sys/eventfd.h", "sys/ioctl.h", "sys/resource.h",
        "sys/syscall.h", "sys/un.h", "sys/random.h", "sys/vfs.h", "sys/select.h", "sys/uio.h", "sys/utsname.h",
        "sys/param.h", "sys/file.h", "sys/times.h", "sys/statvfs.h", "sys/sysinfo.h", "sys/prctl.h", "sys/auxv.h", "sys/sysmacros.h", "sys/signalfd.h", "sys/timerfd.h", "arpa/inet.h", "netinet/in.h",
        "netinet/tcp.h",
        "mqueue.h", "error.h", "resolv.h", "stdio_ext.h", "syscall.h", "sys/inotify.h", "sys/cdefs.h", "sys/mount.h",
        "sys/shm.h", "sys/ipc.h", "sys/msg.h", "sys/sem.h", "linux/futex.h", "linux/random.h", "linux/sockios.h",
        "linux/unistd.h", "bits/libc-header-start.h", "linux/perf_event.h", "asm/unistd.h", "sys/personality.h",
        "aio.h", "cpio.h", "fmtmsg.h", "monetary.h", "ndbm.h", "tar.h", "ulimit.h", "utmpx.h", "mm_malloc.h",
        "ammintrin.h", "rtmintrin.h", "xsaveintrin.h", "rdseedintrin.h", "prfchwintrin.h", "avxvnniintrin.h",
        "avx512fp16intrin.h", "clflushoptintrin.h", "shadow.h", "crypt.h", "printf.h", "obstack.h", "argp.h",
        "sys/poll.h", "sys/fcntl.h", "sys/signal.h", "sys/errno.h", "sys/termios.h", "libintl.h", "wait.h", "fts.h", "ar.h", "omp.h", "unwind.h", "stdint-gcc.h", "stdfix.h",
        "avxintrin.h", "avx2intrin.h", "fmaintrin.h", "f16cintrin.h", "bmiintrin.h", "bmi2intrin.h", "lzcntintrin.h",
        "popcntintrin.h", "ia32intrin.h", "adxintrin.h", "shaintrin.h", "vaesintrin.h", "vpclmulqdqintrin.h",
        "gfniintrin.h", "avx512fintrin.h", "avx512bwintrin.h", "avx512cdintrin.h", "avx512dqintrin.h",
        "avx512vlintrin.h", "avx512vlbwintrin.h", "avx512vldqintrin.h", "avx512vbmiintrin.h", "avx512vbmivlintrin.h",
        "avx512vbmi2intrin.h", "avx512vbmi2vlintrin.h", "avx512vpopcntdqintrin.h", "avx512vpopcntdqvlintrin.h",
        "avx512bitalgintrin.h", "avx512ifmaintrin.h", "avx512ifmavlintrin.h"};
    return any_of(hdrs, [&](StringView h) { return name == h; });
}
#if defined(FTL_OS_MACOS)
static bool linux_header(StringView n) {
    static const StringView names =
        " sys/epoll.h sys/eventfd.h sys/inotify.h sys/prctl.h sys/signalfd.h sys/timerfd.h sys/sysinfo.h sys/vfs.h"
        " sys/syscall.h syscall.h mqueue.h sys/auxv.h sys/ipc.h sys/shm.h sys/sem.h sys/msg.h ";
    return n.starts_with("linux/") || listed_word(names, n);
}
static bool apple_header(StringView n) {
    static const StringView names =
        " TargetConditionals.h Availability.h AvailabilityMacros.h AvailabilityVersions.h mach-o/dyld.h xlocale.h"
        " mach/mach_time.h mach/mach.h mach/mach_init.h mach/task.h mach/vm_map.h mach/vm_statistics.h"
        " mach/semaphore.h mach/mach_error.h malloc/malloc.h os/lock.h machine/endian.h sys/event.h sys/sysctl.h"
        " libkern/OSByteOrder.h libkern/OSCacheControl.h crt_externs.h libproc.h CommonCrypto/CommonRandom.h"
        " CommonCrypto/CommonCryptoError.h ";
    return listed_word(names, n);
}
#endif
static bool cxx_standard_header(StringView n) {
    static constexpr StringView names[] = {"algorithm", "any", "array", "atomic", "barrier", "bit", "bitset",
        "charconv", "chrono", "cmath", "compare", "complex", "concepts", "condition_variable", "coroutine",
        "deque", "exception", "execution", "expected", "filesystem", "flat_map", "flat_set", "format",
        "forward_list", "fstream", "functional", "future", "generator", "initializer_list", "inplace_vector",
        "iomanip", "ios", "iosfwd", "iostream", "istream", "iterator", "latch", "limits", "list", "locale", "map",
        "mdspan", "memory", "memory_resource", "mutex", "new", "numbers", "numeric", "optional", "ostream", "print",
        "queue", "random", "ranges", "ratio", "regex", "scoped_allocator", "semaphore", "set", "shared_mutex",
        "source_location", "span", "spanstream", "sstream", "stack", "stacktrace", "stdexcept", "stdfloat",
        "stop_token", "streambuf", "string", "string_view", "syncstream", "system_error", "thread",
        "tuple", "type_traits", "typeindex", "typeinfo", "unordered_map", "unordered_set", "utility",
        "valarray", "variant", "vector", "version", "cassert", "cctype", "cerrno", "cfenv", "cfloat",
        "cinttypes", "climits", "clocale", "csetjmp", "csignal", "cstdarg", "cstddef", "cstdint", "cstdio",
        "cstdlib", "cstring", "ctime", "cuchar", "cwchar", "cwctype", "ccomplex", "ciso646", "cstdalign",
        "cstdbool", "ctgmath"};
    return any_of(names, [&](StringView h) { return n == h; });
}
bool gnu_type_trait_name(StringView name) {
    static const char* gnu[] = {"__has_nothrow_assign", "__has_nothrow_constructor", "__has_nothrow_copy",
        "__has_trivial_assign", "__has_trivial_constructor", "__has_trivial_copy", "__has_trivial_destructor",
        "__has_virtual_destructor", "__is_pod",
        "__is_trivially_assignable", "__is_trivially_constructible", "__is_nothrow_assignable",
        "__is_nothrow_constructible", "__is_assignable", "__is_constructible", "__is_convertible",
        "__is_convertible_to", "__is_same", "__is_same_as"};
    if (std::ranges::contains(gnu, name)) return true;
    if (!name.starts_with("__is_") && !name.starts_with("__has_")) return false;
    static const char* std_traits[] = {"is_integral", "is_floating_point", "is_arithmetic", "is_pointer",
        "is_class", "is_signed", "is_unsigned", "is_void", "is_enum", "is_reference", "is_array", "is_const",
        "is_fundamental", "is_scalar", "is_lvalue_reference", "is_rvalue_reference", "is_base_of",
        "is_trivially_copyable", "is_trivial", "is_trivially_destructible", "is_nothrow_destructible",
        "is_destructible", "is_empty", "is_polymorphic", "is_union", "is_object", "is_member_pointer",
        "is_member_object_pointer", "is_member_function_pointer", "is_function", "is_standard_layout", "is_final",
        "is_abstract", "is_null_pointer", "is_compound", "is_bounded_array", "is_unbounded_array", "is_volatile",
        "has_unique_object_representations", "is_aggregate", "is_scoped_enum", "is_layout_compatible"};
    return std::ranges::contains(std_traits, name.substr(2));
}

static bool atomic_builtin_name(StringView n) {
    static const char* const names[] = {"__atomic_load", "__atomic_load_n", "__atomic_store", "__atomic_store_n",
        "__atomic_exchange", "__atomic_exchange_n", "__atomic_compare_exchange", "__atomic_compare_exchange_n",
        "__atomic_test_and_set", "__atomic_clear", "__atomic_thread_fence", "__atomic_signal_fence",
        "__atomic_is_lock_free", "__atomic_always_lock_free", "__sync_synchronize", "__sync_lock_test_and_set",
        "__sync_lock_release", "__sync_bool_compare_and_swap", "__sync_val_compare_and_swap"};
    if (std::ranges::contains(names, n)) return true;
    for (const char* op : {"add", "sub", "and", "or", "xor", "nand"})
        if (n == String("__atomic_fetch_") + op || n == String("__atomic_") + op + "_fetch"
            || n == String("__sync_fetch_and_") + op || n == String("__sync_") + op + "_and_fetch")
            return true;
    return false;
}

bool builtin_header(StringView name, bool cxx, bool angled) {
    if (name.find_first_of("./") == StringView::npos)
        return cxx
            && (cxx_standard_header(name) || name == "codecvt" || name == "strstream" || name == "text_encoding"
                || name == "debugging" || name == "contracts");
    static constexpr StringView dirs[] = {"sys/", "linux/", "asm/", "net/", "netinet/", "netpacket/", "arpa/", "bits/",
                                       "gnu/", "ext/", "experimental/", "tr1/", "rpc/", "scsi/"};
    if (angled && any_of(dirs, [&](StringView d) { return name.starts_with(d); })) return true;
#if defined(FTL_OS_MACOS)
    if (linux_header(name)) return false;
    if (apple_header(name)) return true;
#endif
    if (known_system_header(name)) return true;
    if (!cxx) return false;
    static constexpr StringView names[] = {"bits/stdc++.h", "cxxabi.h", "ftl/debug.h", "ftl/sha256.h",
                                        "experimental/iterator", "experimental/propagate_const",
                                        "experimental/type_traits", "experimental/utility"};
    return any_of(names, [&](StringView h) { return name == h; });
}
const HeaderInt* find_header_int(StringView name) {
    if (name == "CHAR_MIN" || name == "CHAR_MAX") {
        static thread_local HeaderInt plain[2] = {{"CHAR_MIN", 0}, {"CHAR_MAX", 0}};
        plain[0].v = target_char_min(), plain[1].v = target_char_max();
        return &plain[name[6] == 'A'];
    }
    static constexpr HeaderInt header_ints[] = {{"EOF", -1}, {"SEEK_SET", 0}, {"SEEK_CUR", 1}, {"SEEK_END", 2},
        {"BUFSIZ", 8192}, {"FILENAME_MAX", 4096}, {"PATH_MAX", 4096}, {"NAME_MAX", 255}, {"_IOFBF", 0}, {"_IOLBF", 1},
        {"_IONBF", 2}, {"RAND_MAX", 2147483647}, {"EXIT_SUCCESS", 0}, {"EXIT_FAILURE", 1}, {"CHAR_BIT", 8}, {"WORD_BIT", 32}, {"LONG_BIT", 64},
        {"SCHAR_MIN", -128}, {"SCHAR_MAX", 127}, {"UCHAR_MAX", 255}, {"SHRT_MIN", -32768}, {"SHRT_MAX", 32767},
        {"USHRT_MAX", 65535}, {"INT_MIN", -2147483647LL - 1}, {"INT_MAX", 2147483647}, {"UINT_MAX", 0xffffffffLL, 'u'},
        {"LONG_MIN", i64(0x8000000000000000ULL), 'l'}, {"LONG_MAX", 0x7fffffffffffffffLL, 'l'},
        {"LLONG_MIN", i64(0x8000000000000000ULL), 'x'}, {"LLONG_MAX", 0x7fffffffffffffffLL, 'x'},
        {"ULONG_MAX", -1, 'L'}, {"ULLONG_MAX", -1, 'y'}, {"INT8_MIN", -128}, {"INT8_MAX", 127}, {"UINT8_MAX", 255},
        {"INT16_MIN", -32768}, {"INT16_MAX", 32767}, {"UINT16_MAX", 65535}, {"INT32_MIN", -2147483647LL - 1},
        {"INT32_MAX", 2147483647}, {"UINT32_MAX", 0xffffffffLL, 'u'},
        {"INT64_MIN", i64(0x8000000000000000ULL), 'l'}, {"INT64_MAX", 0x7fffffffffffffffLL, 'l'},
        {"UINT64_MAX", -1, 'L'}, {"SIZE_MAX", -1, 'L'}, {"INTMAX_MAX", 0x7fffffffffffffffLL, 'l'},
        {"INTMAX_MIN", i64(0x8000000000000000ULL), 'l'}, {"UINTMAX_MAX", -1, 'L'},
        {"PTRDIFF_MAX", 0x7fffffffffffffffLL, 'l'}, {"PTRDIFF_MIN", i64(0x8000000000000000ULL), 'l'},
        {"INTPTR_MAX", 0x7fffffffffffffffLL, 'l'}, {"INTPTR_MIN", -0x7fffffffffffffffLL - 1, 'l'},
        {"FLT_HAS_SUBNORM", 1}, {"DBL_HAS_SUBNORM", 1}, {"LDBL_HAS_SUBNORM", 1}, {"FLT_IS_IEC_60559", 1},
        {"DBL_IS_IEC_60559", 1}, {"TSS_DTOR_ITERATIONS", 4}, {"UINTPTR_MAX", -1, 'L'}, {"FLT_DIG", 6}, {"DBL_DIG", 15},
        {"LDBL_DIG", 18}, {"FLT_MANT_DIG", 24}, {"DBL_MANT_DIG", 53},
        {"FLT_RADIX", 2}, {"FLT_MAX_EXP", 128}, {"DBL_MAX_EXP", 1024}, {"FLT_MIN_EXP", -125}, {"DBL_MIN_EXP", -1021},
        {"FLT_MAX_10_EXP", 38}, {"DBL_MAX_10_EXP", 308},
        {"DECIMAL_DIG", 21}, {"FLT_EVAL_METHOD", 0},
        {"FLT_MIN_10_EXP", -37}, {"DBL_MIN_10_EXP", -307}, {"FLT_DECIMAL_DIG", 9}, {"DBL_DECIMAL_DIG", 17},
        {"EPERM", 1}, {"ENOENT", 2}, {"ESRCH", 3}, {"EINTR", 4}, {"EIO", 5}, {"E2BIG", 7}, {"EBADF", 9},
        {"EAGAIN", 11}, {"ENOMEM", 12}, {"EACCES", 13}, {"EFAULT", 14}, {"EBUSY", 16}, {"EEXIST", 17}, {"ENOTDIR", 20},
        {"EISDIR", 21}, {"EINVAL", 22}, {"EMFILE", 24}, {"EFBIG", 27}, {"ENOSPC", 28}, {"ESPIPE", 29}, {"EROFS", 30},
        {"EPIPE", 32}, {"FNM_NOMATCH", 1}, {"FNM_PATHNAME", 1}, {"FNM_FILE_NAME", 1}, {"FNM_NOESCAPE", 2},
        {"FNM_PERIOD", 4}, {"FNM_LEADING_DIR", 8}, {"FNM_CASEFOLD", 16},
        {"preorder", 0}, {"postorder", 1}, {"endorder", 2}, {"leaf", 3}, {"FIND", 0}, {"ENTER", 1},
        {"REG_EXTENDED", 1}, {"REG_ICASE", 2}, {"REG_NEWLINE", 4}, {"REG_NOSUB", 8}, {"REG_NOTBOL", 1},
        {"REG_NOTEOL", 2}, {"REG_STARTEND", 4}, {"REG_NOMATCH", 1}, {"REG_BADPAT", 2}, {"REG_ECOLLATE", 3},
        {"REG_ECTYPE", 4}, {"REG_EESCAPE", 5}, {"REG_ESUBREG", 6}, {"REG_EBRACK", 7}, {"REG_EPAREN", 8},
        {"REG_EBRACE", 9}, {"REG_BADBR", 10}, {"REG_ERANGE", 11}, {"REG_ESPACE", 12}, {"REG_BADRPT", 13},
        {"NL_SETD", 1}, {"NL_CAT_LOCALE", 1},
        {"SSIZE_MAX", 0x7fffffffffffffffLL, 'l'}, {"IOV_MAX", 1024}, {"MAXPATHLEN", 4096}, {"LOG_EMERG", 0},
        {"LOG_ALERT", 1}, {"LOG_CRIT", 2}, {"LOG_ERR", 3}, {"LOG_WARNING", 4}, {"LOG_NOTICE", 5}, {"LOG_INFO", 6},
        {"LOG_DEBUG", 7}, {"LOG_KERN", 0}, {"LOG_USER", 8}, {"LOG_MAIL", 16}, {"LOG_DAEMON", 24}, {"LOG_AUTH", 32},
        {"LOG_SYSLOG", 40}, {"LOG_LPR", 48}, {"LOG_NEWS", 56}, {"LOG_UUCP", 64}, {"LOG_CRON", 72},
        {"LOG_AUTHPRIV", 80}, {"LOG_FTP", 88}, {"LOG_LOCAL0", 128}, {"LOG_LOCAL1", 136}, {"LOG_LOCAL2", 144},
        {"LOG_LOCAL3", 152}, {"LOG_LOCAL4", 160}, {"LOG_LOCAL5", 168}, {"LOG_LOCAL6", 176}, {"LOG_LOCAL7", 184},
        {"LOG_PID", 1}, {"LOG_CONS", 2}, {"LOG_ODELAY", 4}, {"LOG_NDELAY", 8}, {"LOG_NOWAIT", 16}, {"LOG_PERROR", 32},
        {"LOCK_SH", 1}, {"LOCK_EX", 2}, {"LOCK_NB", 4}, {"LOCK_UN", 8}, {"RTLD_LAZY", 1}, {"RTLD_NOW", 2},
        {"RTLD_NOLOAD", 4}, {"RTLD_GLOBAL", 256}, {"RTLD_LOCAL", 0}, {"RTLD_NODELETE", 4096}, {"SI_USER", 0},
        {"SI_KERNEL", 128}, {"SI_QUEUE", -1}, {"SIGTTIN", 21}, {"SIGTTOU", 22}, {"NSIG", 65}, {"S_ISUID", 04000},
        {"S_ISGID", 02000}, {"S_ISVTX", 01000}, {"NI_NUMERICHOST", 1}, {"NI_NUMERICSERV", 2}, {"NI_NOFQDN", 4},
        {"NI_NAMEREQD", 8}, {"NI_DGRAM", 16}, {"NI_MAXHOST", 1025}, {"NI_MAXSERV", 32}, {"EAI_OVERFLOW", -12},
        {"SYNC_FILE_RANGE_WAIT_BEFORE", 1}, {"SYNC_FILE_RANGE_WRITE", 2}, {"SYNC_FILE_RANGE_WAIT_AFTER", 4},
        {"ESOCKTNOSUPPORT", 94}, {"EPFNOSUPPORT", 96}, {"POSIX_FADV_NORMAL", 0}, {"POSIX_FADV_RANDOM", 1},
        {"POSIX_FADV_SEQUENTIAL", 2}, {"POSIX_FADV_WILLNEED", 3}, {"POSIX_FADV_DONTNEED", 4},
        {"POSIX_FADV_NOREUSE", 5}, {"POSIX_MADV_NORMAL", 0}, {"POSIX_MADV_RANDOM", 1}, {"POSIX_MADV_SEQUENTIAL", 2},
        {"POSIX_MADV_WILLNEED", 3}, {"POSIX_MADV_DONTNEED", 4}, {"FALLOC_FL_KEEP_SIZE", 1},
        {"FALLOC_FL_PUNCH_HOLE", 2}, {"FS_IOC_GETVERSION", 0x80087601, 'u'}, {"ESTALE", 116},
        {"LITTLE_ENDIAN", 1234}, {"BIG_ENDIAN", 4321}, {"PDP_ENDIAN", 3412}, {"BYTE_ORDER", 1234},
        {"GRND_NONBLOCK", 1}, {"GRND_RANDOM", 2}, {"EDOM", 33}, {"ERANGE", 34}, {"ENAMETOOLONG", 36}, {"ENOSYS", 38},
        {"ENOTEMPTY", 39}, {"EOVERFLOW", 75}, {"EILSEQ", 84}, {"ENOTSUP", 95}, {"ETIMEDOUT", 110}, {"ENXIO", 6},
        {"ENOEXEC", 8}, {"ECHILD", 10}, {"EWOULDBLOCK", 11}, {"ENOTBLK", 15}, {"EXDEV", 18}, {"ENODEV", 19},
        {"ENFILE", 23}, {"ENOTTY", 25}, {"ETXTBSY", 26}, {"EMLINK", 31}, {"EDEADLK", 35}, {"ENOLCK", 37},
        {"ELOOP", 40}, {"ENOMSG", 42}, {"EIDRM", 43}, {"ENOSTR", 60}, {"ENONET", 64}, {"ENODATA", 61}, {"ETIME", 62},
        {"ENOSR", 63}, {"EMULTIHOP", 72}, {"ENOLINK", 67}, {"EPROTO", 71}, {"EBADMSG", 74}, {"ENOTSOCK", 88}, {"EDESTADDRREQ", 89},
        {"EMSGSIZE", 90}, {"EPROTOTYPE", 91}, {"ENOPROTOOPT", 92}, {"EPROTONOSUPPORT", 93}, {"EOPNOTSUPP", 95},
        {"EAFNOSUPPORT", 97}, {"EADDRINUSE", 98}, {"EADDRNOTAVAIL", 99}, {"ENETDOWN", 100}, {"ENETUNREACH", 101},
        {"ENETRESET", 102}, {"ECONNABORTED", 103}, {"ECONNRESET", 104}, {"ENOBUFS", 105}, {"EISCONN", 106},
        {"ENOTCONN", 107}, {"ESHUTDOWN", 108}, {"ECONNREFUSED", 111}, {"EHOSTDOWN", 112}, {"EHOSTUNREACH", 113},
        {"EALREADY", 114}, {"EINPROGRESS", 115}, {"ECANCELED", 125}, {"EOWNERDEAD", 130}, {"ENOTRECOVERABLE", 131},
        {"FP_NAN", 0}, {"FP_INFINITE", 1}, {"FP_ZERO", 2}, {"FP_SUBNORMAL", 3}, {"FP_NORMAL", 4},
        {"CLOCKS_PER_SEC", 1000000, 'l'}, {"TIME_UTC", 1}, {"CLOCK_REALTIME", 0}, {"CLOCK_MONOTONIC", 1},
        {"CLOCK_PROCESS_CPUTIME_ID", 2}, {"CLOCK_THREAD_CPUTIME_ID", 3}, {"CLOCK_MONOTONIC_RAW", 4},
        {"CLOCK_REALTIME_COARSE", 5}, {"CLOCK_MONOTONIC_COARSE", 6}, {"CLOCK_BOOTTIME", 7}, {"MB_LEN_MAX", 16},
        {"WEOF", 0xffffffffLL, 'u'}, {"BOOL_WIDTH", 1}, {"BOOL_MAX", 1}, {"CHAR_WIDTH", 8}, {"SCHAR_WIDTH", 8}, {"UCHAR_WIDTH", 8},
        {"SHRT_WIDTH", 16}, {"USHRT_WIDTH", 16}, {"INT_WIDTH", 32}, {"UINT_WIDTH", 32}, {"LONG_WIDTH", 64},
        {"ULONG_WIDTH", 64}, {"LLONG_WIDTH", 64}, {"ULLONG_WIDTH", 64}, {"BITINT_MAXWIDTH", 128}, {"INT8_WIDTH", 8},
        {"INT16_WIDTH", 16}, {"INT32_WIDTH", 32}, {"INT64_WIDTH", 64}, {"UINT8_WIDTH", 8}, {"UINT16_WIDTH", 16},
        {"UINT32_WIDTH", 32}, {"UINT64_WIDTH", 64}, {"SIZE_WIDTH", 64}, {"INTPTR_WIDTH", 64}, {"UINTPTR_WIDTH", 64},
        {"INT_LEAST8_WIDTH", 8}, {"UINT_LEAST8_WIDTH", 8}, {"INT_LEAST16_WIDTH", 16}, {"UINT_LEAST16_WIDTH", 16},
        {"INT_LEAST32_WIDTH", 32}, {"UINT_LEAST32_WIDTH", 32}, {"INT_LEAST64_WIDTH", 64}, {"UINT_LEAST64_WIDTH", 64},
        {"INT_FAST8_WIDTH", 8}, {"UINT_FAST8_WIDTH", 8}, {"INT_FAST16_WIDTH", 64}, {"UINT_FAST16_WIDTH", 64},
        {"INT_FAST32_WIDTH", 64}, {"UINT_FAST32_WIDTH", 64}, {"INT_FAST64_WIDTH", 64}, {"UINT_FAST64_WIDTH", 64},
        {"SIG_ATOMIC_WIDTH", 32}, {"WCHAR_WIDTH", 32}, {"WINT_WIDTH", 32}, {"FLT_ROUNDS", 1}, {"FOPEN_MAX", 16},
        {"L_tmpnam", 20}, {"TMP_MAX", 238328}, {"MATH_ERRNO", 1}, {"MATH_ERREXCEPT", 2},
        {"math_errhandling", 2}, {"FP_INT_UPWARD", 0}, {"FP_INT_DOWNWARD", 1}, {"FP_INT_TOWARDZERO", 2},
        {"FP_INT_TONEARESTFROMZERO", 3}, {"FP_INT_TONEAREST", 4}, {"PTRDIFF_WIDTH", 64}, {"INTMAX_WIDTH", 64},
        {"UINTMAX_WIDTH", 64}, {"INT_LEAST8_MIN", -128}, {"INT_LEAST8_MAX", 127}, {"UINT_LEAST8_MAX", 255},
        {"INT_LEAST16_MIN", -32768}, {"INT_LEAST16_MAX", 32767}, {"UINT_LEAST16_MAX", 65535},
        {"INT_LEAST32_MIN", -2147483647LL - 1}, {"INT_LEAST32_MAX", 2147483647},
        {"UINT_LEAST32_MAX", 0xffffffffLL, 'u'}, {"INT_LEAST64_MIN", i64(0x8000000000000000ULL), 'l'},
        {"INT_LEAST64_MAX", 0x7fffffffffffffffLL, 'l'}, {"UINT_LEAST64_MAX", -1, 'L'}, {"INT_FAST8_MIN", -128},
        {"INT_FAST8_MAX", 127}, {"UINT_FAST8_MAX", 255},
        {"INT_FAST16_MIN", i64(0x8000000000000000ULL), 'l'},
        {"INT_FAST16_MAX", 0x7fffffffffffffffLL, 'l'},
        {"INT_FAST32_MIN", i64(0x8000000000000000ULL), 'l'},
        {"INT_FAST32_MAX", 0x7fffffffffffffffLL, 'l'},
        {"INT_FAST64_MIN", i64(0x8000000000000000ULL), 'l'},
        {"INT_FAST64_MAX", 0x7fffffffffffffffLL, 'l'}, {"UINT_FAST16_MAX", -1, 'L'}, {"UINT_FAST32_MAX", -1, 'L'},
        {"UINT_FAST64_MAX", -1, 'L'}, {"SIG_ATOMIC_MIN", -2147483647LL - 1}, {"SIG_ATOMIC_MAX", 2147483647},
        {"WCHAR_MIN", target_wchar_min, arch_info.wchar_signed ? 'i' : 'u'},
        {"WCHAR_MAX", target_wchar_max, arch_info.wchar_signed ? 'i' : 'u'}, {"WINT_MIN", 0, 'u'},
        {"WINT_MAX", 0xffffffffLL, 'u'}, {"memory_order_relaxed", 0}, {"memory_order_consume", 1},
        {"memory_order_acquire", 2}, {"memory_order_release", 3}, {"memory_order_acq_rel", 4},
        {"memory_order_seq_cst", 5}, {"ATOMIC_FLAG_INIT", 0}, {"ATOMIC_INT_LOCK_FREE", 2},
        {"ATOMIC_LONG_LOCK_FREE", 2}, {"ATOMIC_BOOL_LOCK_FREE", 2}, {"ATOMIC_POINTER_LOCK_FREE", 2},
        {"ATOMIC_CHAR_LOCK_FREE", 2}, {"ATOMIC_SHORT_LOCK_FREE", 2}, {"ATOMIC_LLONG_LOCK_FREE", 2},
        {"ATOMIC_CHAR16_T_LOCK_FREE", 2}, {"ATOMIC_CHAR32_T_LOCK_FREE", 2}, {"ATOMIC_WCHAR_T_LOCK_FREE", 2},
        {"ATOMIC_CHAR8_T_LOCK_FREE", 2}, {"thrd_success", 0}, {"thrd_error", 2}, {"thrd_nomem", 3}, {"thrd_busy", 1},
        {"thrd_timedout", 4}, {"mtx_plain", 0}, {"mtx_recursive", 1}, {"mtx_timed", 2}, {"SIGHUP", 1}, {"SIGINT", 2},
        {"SIGQUIT", 3}, {"SIGILL", 4}, {"SIGTRAP", 5}, {"SIGABRT", 6}, {"SIGBUS", 7}, {"SIGFPE", 8}, {"SIGKILL", 9},
        {"SIGUSR1", 10}, {"SIGSEGV", 11}, {"SIGUSR2", 12}, {"SIGPIPE", 13}, {"SIGALRM", 14}, {"SIGTERM", 15},
        {"SIGCHLD", 17}, {"SIGCONT", 18}, {"SIGSTOP", 19}, {"SIGTSTP", 20}, {"SIGWINCH", 28}, {"SIGURG", 23},
        {"SIGXCPU", 24}, {"SIGXFSZ", 25}, {"SIGVTALRM", 26}, {"SIGPROF", 27}, {"SIGIO", 29}, {"SIGSTKFLT", 16},
        {"SIGPWR", 30}, {"_NSIG", 65}, {"WCONTINUED", 8}, {"AT_EACCESS", 0x200}, {"SIGSYS", 31}, {"MFD_CLOEXEC", 1},
        {"MFD_ALLOW_SEALING", 2}, {"IN_ACCESS", 1}, {"IN_MODIFY", 2}, {"IN_ATTRIB", 4}, {"IN_CLOSE_WRITE", 8},
        {"IN_CLOSE_NOWRITE", 16}, {"IN_CLOSE", 24}, {"IN_OPEN", 32}, {"IN_MOVED_FROM", 64}, {"IN_MOVED_TO", 128},
        {"IN_MOVE", 192}, {"IN_CREATE", 256}, {"IN_DELETE", 512}, {"IN_DELETE_SELF", 1024}, {"IN_MOVE_SELF", 2048},
        {"IN_ALL_EVENTS", 4095}, {"IN_UNMOUNT", 8192}, {"IN_Q_OVERFLOW", 16384}, {"IN_IGNORED", 32768},
        {"IN_ONLYDIR", 16777216}, {"IN_DONT_FOLLOW", 33554432}, {"IN_MASK_ADD", 536870912}, {"IN_ISDIR", 1073741824},
        {"IN_ONESHOT", 2147483648, 'u'}, {"IN_CLOEXEC", 524288}, {"IN_NONBLOCK", 2048}, {"TIOCGWINSZ", 0x5413},
        {"TIOCSWINSZ", 0x5414}, {"TIOCSCTTY", 0x540E}, {"SIG_BLOCK", 0}, {"SIG_UNBLOCK", 1}, {"SIG_SETMASK", 2},
        {"LC_CTYPE", 0},
        {"LC_NUMERIC", 1}, {"LC_TIME", 2}, {"LC_COLLATE", 3}, {"LC_MONETARY", 4}, {"LC_MESSAGES", 5}, {"LC_ALL", 6},
        {"LC_CTYPE_MASK", 1}, {"LC_NUMERIC_MASK", 2}, {"LC_TIME_MASK", 4}, {"LC_COLLATE_MASK", 8},
        {"LC_MONETARY_MASK", 16}, {"LC_MESSAGES_MASK", 32}, {"LC_PAPER_MASK", 128}, {"LC_NAME_MASK", 256},
        {"LC_ADDRESS_MASK", 512}, {"LC_TELEPHONE_MASK", 1024}, {"LC_MEASUREMENT_MASK", 2048},
        {"LC_IDENTIFICATION_MASK", 4096}, {"LC_ALL_MASK", 8127}, {"CODESET", 14}, {"RADIXCHAR", 65536},
        {"THOUSEP", 65537}, {"YESEXPR", 327680}, {"NOEXPR", 327681}, {"ONCE_FLAG_INIT", 0}, {"PTHREAD_ONCE_INIT", 0},
        {"PTHREAD_STACK_MIN", target_pthread_stack_min}, {"PTHREAD_CREATE_JOINABLE", 0},
        {"PTHREAD_CREATE_DETACHED", 1}, {"PTHREAD_MUTEX_NORMAL", 0}, {"PTHREAD_MUTEX_DEFAULT", 0},
        {"PTHREAD_MUTEX_RECURSIVE", 1}, {"PTHREAD_MUTEX_ERRORCHECK", 2}, {"PTHREAD_BARRIER_SERIAL_THREAD", -1},
        {"PTHREAD_PROCESS_PRIVATE", 0}, {"PTHREAD_PROCESS_SHARED", 1}, {"PTHREAD_INHERIT_SCHED", 0},
        {"PTHREAD_EXPLICIT_SCHED", 1}, {"PTHREAD_SCOPE_SYSTEM", 0}, {"PTHREAD_SCOPE_PROCESS", 1},
        {"PTHREAD_CANCEL_ENABLE", 0}, {"PTHREAD_CANCEL_DISABLE", 1}, {"PTHREAD_CANCEL_DEFERRED", 0},
        {"PTHREAD_CANCEL_ASYNCHRONOUS", 1}, {"PTHREAD_MUTEX_STALLED", 0}, {"PTHREAD_MUTEX_ROBUST", 1},
        {"PTHREAD_PRIO_NONE", 0}, {"PTHREAD_PRIO_INHERIT", 1}, {"PTHREAD_PRIO_PROTECT", 2},
        {"PTHREAD_MUTEX_TIMED_NP", 0}, {"PTHREAD_MUTEX_RECURSIVE_NP", 1}, {"PTHREAD_MUTEX_ERRORCHECK_NP", 2},
        {"PTHREAD_MUTEX_ADAPTIVE_NP", 3}, {"PTHREAD_RWLOCK_PREFER_READER_NP", 0},
        {"PTHREAD_RWLOCK_PREFER_WRITER_NP", 1}, {"PTHREAD_RWLOCK_PREFER_WRITER_NONRECURSIVE_NP", 2},
        {"PTHREAD_RWLOCK_DEFAULT_NP", 0}, {"SCHED_OTHER", 0}, {"SCHED_FIFO", 1}, {"SCHED_RR", 2}, {"SCHED_BATCH", 3},
        {"SCHED_IDLE", 5}, {"PROT_NONE", 0}, {"MAP_FILE", 0}, {"PROT_READ", 1}, {"PROT_WRITE", 2}, {"PROT_EXEC", 4},
        {"MAP_SHARED", 1}, {"MAP_PRIVATE", 2}, {"MAP_FIXED", 0x10}, {"MAP_ANONYMOUS", 0x20}, {"MAP_ANON", 0x20},
        {"MAP_NORESERVE", 0x4000}, {"MAP_HUGETLB", 0x40000}, {"MAP_LOCKED", 0x2000}, {"MAP_GROWSDOWN", 0x100}, {"MAP_POPULATE", 0x8000}, {"MAP_STACK", 0x20000}, {"MAP_FIXED_NOREPLACE", 0x100000},
        {"MADV_NORMAL", 0}, {"MADV_RANDOM", 1}, {"MADV_SEQUENTIAL", 2}, {"MADV_WILLNEED", 3}, {"MADV_DONTNEED", 4},
        {"MS_ASYNC", 1}, {"MS_INVALIDATE", 2}, {"MS_SYNC", 4}, {"MADV_FREE", 8}, {"MADV_HUGEPAGE", 14},
        {"MADV_NOHUGEPAGE", 15}, {"FD_SETSIZE", 1024}, {"CPU_SETSIZE", 1024}, {"FUTEX_WAIT", 0}, {"FUTEX_WAKE", 1},
        {"MADV_DONTFORK", 10}, {"MADV_DOFORK", 11}, {"PROT_GROWSDOWN", 0x01000000}, {"PROT_GROWSUP", 0x02000000},
        {"FUTEX_PRIVATE_FLAG", 128}, {"FUTEX_WAIT_PRIVATE", 128}, {"FUTEX_WAKE_PRIVATE", 129},
        {"FUTEX_WAIT_BITSET", 9}, {"FUTEX_WAKE_BITSET", 10}, {"FUTEX_WAIT_BITSET_PRIVATE", 137},
        {"FUTEX_WAKE_BITSET_PRIVATE", 138}, {"FUTEX_BITSET_MATCH_ANY", 0xffffffffLL, 'u'}, {"PR_SET_PDEATHSIG", 1},
        {"PR_GET_PDEATHSIG", 2}, {"PR_GET_DUMPABLE", 3}, {"PR_SET_DUMPABLE", 4}, {"PR_SET_NAME", 15},
        {"PR_GET_NAME", 16}, {"PR_GET_TIMERSLACK", 30}, {"PR_SET_TIMERSLACK", 29}, {"PR_SET_NO_NEW_PRIVS", 38},
        {"PR_GET_NO_NEW_PRIVS", 39}, {"PR_SET_THP_DISABLE", 41}, {"PR_GET_THP_DISABLE", 42},
        {"PR_SET_VMA", 0x53564d41}, {"PR_SET_VMA_ANON_NAME", 0}, {"AT_NULL", 0}, {"AT_PHDR", 3}, {"AT_PHENT", 4},
        {"AT_PHNUM", 5}, {"AT_PAGESZ", 6}, {"AT_BASE", 7}, {"AT_FLAGS", 8}, {"AT_ENTRY", 9}, {"AT_UID", 11},
        {"AT_EUID", 12}, {"AT_GID", 13}, {"AT_EGID", 14}, {"AT_PLATFORM", 15}, {"AT_HWCAP", 16}, {"AT_CLKTCK", 17},
        {"AT_SECURE", 23}, {"AT_RANDOM", 25}, {"AT_HWCAP2", 26}, {"AT_EXECFN", 31}, {"AT_SYSINFO_EHDR", 33},
        {"AT_MINSIGSTKSZ", 51}, {"MREMAP_MAYMOVE", 1}, {"MREMAP_FIXED", 2}, {"RLIMIT_CPU", 0}, {"RLIMIT_FSIZE", 1},
        {"RLIMIT_DATA", 2}, {"RLIMIT_STACK", 3}, {"RLIMIT_CORE", 4}, {"RLIMIT_NOFILE", 7}, {"RLIMIT_AS", 9},
        {"RLIMIT_RSS", 5}, {"RLIMIT_NPROC", 6}, {"RLIMIT_MEMLOCK", 8}, {"RLIMIT_LOCKS", 10}, {"RLIMIT_SIGPENDING", 11},
        {"RLIMIT_MSGQUEUE", 12}, {"RLIMIT_NICE", 13}, {"RLIMIT_RTPRIO", 14}, {"RLIMIT_RTTIME", 15},
        {"RLIMIT_NLIMITS", 16}, {"RLIM_NLIMITS", 16}, {"RLIMIT_OFILE", 7}, {"RLIM_INFINITY", -1, 'L'},
        {"RLIM_SAVED_CUR", -1, 'L'}, {"RLIM_SAVED_MAX", -1, 'L'}, {"PRIO_PROCESS", 0}, {"PRIO_PGRP", 1},
        {"PRIO_USER", 2},
        {"O_RDONLY", 0}, {"O_WRONLY", 1}, {"O_RDWR", 2}, {"O_ACCMODE", 3}, {"O_CREAT", 64}, {"O_EXCL", 128}, {"O_NOCTTY", 256},
        {"O_TRUNC", 512}, {"O_APPEND", 1024}, {"O_NONBLOCK", 2048}, {"O_CLOEXEC", 02000000}, {"O_DSYNC", 010000}, {"O_SYNC", 04010000},
        {"O_RSYNC", 04010000}, {"AT_FDCWD", -100},
        {"AT_SYMLINK_NOFOLLOW", 0x100}, {"AT_REMOVEDIR", 0x200}, {"UTIME_NOW", 0x3fffffff, 'l'},
        {"UTIME_OMIT", 0x3ffffffe, 'l'}, {"STDIN_FILENO", 0}, {"STDOUT_FILENO", 1}, {"STDERR_FILENO", 2}, {"F_OK", 0},
        {"X_OK", 1}, {"W_OK", 2}, {"R_OK", 4}, {"WNOHANG", 1}, {"WUNTRACED", 2}, {"S_IFMT", 0170000}, {"ST_RDONLY", 1},
        {"ST_NOSUID", 2}, {"S_IFDIR", 0040000}, {"S_IFREG", 0100000}, {"S_IFLNK", 0120000}, {"S_IFIFO", 0010000},
        {"S_IFCHR", 0020000}, {"S_IFBLK", 0060000}, {"S_IFSOCK", 0140000}, {"S_IRWXU", 0700}, {"S_IRUSR", 0400},
        {"S_IWUSR", 0200}, {"S_IXUSR", 0100}, {"S_IRWXG", 070}, {"S_IRGRP", 040}, {"S_IWGRP", 020}, {"S_IXGRP", 010},
        {"S_IRWXO", 07}, {"S_IROTH", 04}, {"S_IWOTH", 02}, {"S_IXOTH", 01}, {"DT_UNKNOWN", 0}, {"DT_FIFO", 1},
        {"DT_CHR", 2}, {"DT_DIR", 4}, {"DT_BLK", 6}, {"DT_REG", 8}, {"DT_LNK", 10}, {"DT_SOCK", 12}, {"POLLIN", 1},
        {"POLLPRI", 2}, {"POLLOUT", 4}, {"POLLERR", 8}, {"POLLHUP", 16},
        {"IFNAMSIZ", 16}, {"IF_NAMESIZE", 16},
        {"AF_UNSPEC", 0}, {"AF_UNIX", 1}, {"AF_LOCAL", 1}, {"AF_INET", 2}, {"AF_INET6", 10}, {"AF_NETLINK", 16},
        {"AF_PACKET", 17}, {"PF_UNSPEC", 0}, {"PF_UNIX", 1}, {"PF_LOCAL", 1}, {"PF_INET", 2}, {"PF_INET6", 10},
        {"PF_NETLINK", 16}, {"PF_PACKET", 17}, {"SOL_IP", 0}, {"SOL_TCP", 6}, {"SOL_UDP", 17}, {"SOL_IPV6", 41},
        {"SOCK_STREAM", 1}, {"SOCK_DGRAM", 2}, {"SOCK_RAW", 3}, {"SOCK_SEQPACKET", 5}, {"SOCK_NONBLOCK", 2048},
        {"SOCK_CLOEXEC", 524288}, {"SOL_SOCKET", 1}, {"SO_DEBUG", 1}, {"SO_REUSEADDR", 2}, {"SO_TYPE", 3},
        {"SO_ERROR", 4}, {"SO_DONTROUTE", 5}, {"SO_BROADCAST", 6}, {"SO_SNDBUF", 7}, {"SO_RCVBUF", 8},
        {"SO_KEEPALIVE", 9}, {"SO_OOBINLINE", 10}, {"SO_LINGER", 13}, {"SO_REUSEPORT", 15}, {"SO_PEERCRED", 17},
        {"SO_RCVLOWAT", 18}, {"SO_SNDLOWAT", 19}, {"SO_RCVTIMEO", 20}, {"SO_SNDTIMEO", 21}, {"SO_BUSY_POLL", 46},
        {"SO_INCOMING_CPU", 49}, {"SO_ZEROCOPY", 60}, {"SOMAXCONN", 4096}, {"IPPROTO_IP", 0}, {"IPPROTO_ICMP", 1},
        {"IPPROTO_TCP", 6}, {"IPPROTO_UDP", 17}, {"IPPROTO_IPV6", 41}, {"IPPROTO_RAW", 255}, {"IPV6_V6ONLY", 26},
        {"IPV6_UNICAST_HOPS", 16}, {"IPV6_MULTICAST_IF", 17}, {"IPV6_MULTICAST_HOPS", 18}, {"IPV6_MULTICAST_LOOP", 19},
        {"IPV6_ADD_MEMBERSHIP", 20}, {"IPV6_DROP_MEMBERSHIP", 21}, {"IPV6_JOIN_GROUP", 20}, {"IPV6_LEAVE_GROUP", 21},
        {"IPV6_TCLASS", 67}, {"IPV6_RECVPKTINFO", 49}, {"IPV6_PKTINFO", 50}, {"IPV6_RECVTCLASS", 66},
        {"IP_PKTINFO", 8}, {"IP_RECVTOS", 13}, {"IP_TOS", 1}, {"IP_TTL", 2}, {"IP_MULTICAST_IF", 32}, {"IP_MULTICAST_TTL", 33},
        {"IP_MULTICAST_LOOP", 34}, {"IP_ADD_MEMBERSHIP", 35}, {"IP_DROP_MEMBERSHIP", 36}, {"TCP_NODELAY", 1},
        {"TCP_MAXSEG", 2}, {"TCP_CORK", 3}, {"TCP_KEEPIDLE", 4}, {"TCP_KEEPINTVL", 5}, {"TCP_KEEPCNT", 6},
        {"TCP_DEFER_ACCEPT", 9}, {"TCP_QUICKACK", 12}, {"TCP_USER_TIMEOUT", 18}, {"TCP_FASTOPEN", 23},
        {"TCP_NOTSENT_LOWAT", 25}, {"MSG_OOB", 1}, {"MSG_PEEK", 2}, {"MSG_DONTROUTE", 4}, {"MSG_TRUNC", 32},
        {"MSG_DONTWAIT", 64}, {"MSG_WAITALL", 256}, {"MSG_NOSIGNAL", 16384}, {"MSG_MORE", 32768},
        {"MSG_CMSG_CLOEXEC", 1073741824}, {"MSG_ZEROCOPY", 67108864}, {"SHUT_RD", 0}, {"SHUT_WR", 1}, {"SHUT_RDWR", 2},
        {"INET_ADDRSTRLEN", 16}, {"INET6_ADDRSTRLEN", 46}, {"AI_PASSIVE", 1}, {"AI_CANONNAME", 2},
        {"AI_NUMERICHOST", 4}, {"AI_V4MAPPED", 8}, {"AI_ALL", 16}, {"AI_ADDRCONFIG", 32}, {"AI_NUMERICSERV", 1024},
        {"HOST_NOT_FOUND", 1}, {"TRY_AGAIN", 2}, {"NO_RECOVERY", 3}, {"NO_DATA", 4}, {"NO_ADDRESS", 4},
        {"EAI_BADFLAGS", -1}, {"MSG_EOR", 128}, {"EAI_NONAME", -2}, {"EAI_AGAIN", -3}, {"EAI_FAIL", -4}, {"EAI_FAMILY", -6}, {"EAI_SOCKTYPE", -7},
        {"EAI_SERVICE", -8}, {"EAI_MEMORY", -10}, {"EPOLLIN", 1}, {"EPOLLPRI", 2}, {"EPOLLOUT", 4}, {"EPOLLERR", 8},
        {"EPOLLHUP", 16}, {"EPOLLRDNORM", 64}, {"EPOLLRDBAND", 128}, {"EPOLLWRNORM", 256}, {"EPOLLWRBAND", 512},
        {"EPOLLMSG", 1024}, {"EPOLLRDHUP", 8192}, {"EPOLLEXCLUSIVE", 268435456}, {"EPOLLWAKEUP", 536870912},
        {"EPOLLONESHOT", 1073741824}, {"EPOLL_CTL_ADD", 1}, {"EPOLL_CTL_DEL", 2}, {"EPOLL_CTL_MOD", 3},
        {"EPOLL_CLOEXEC", 524288}, {"EFD_SEMAPHORE", 1}, {"EFD_NONBLOCK", 2048}, {"EFD_CLOEXEC", 524288},
        {"SFD_NONBLOCK", 2048}, {"SFD_CLOEXEC", 524288}, {"TFD_NONBLOCK", 2048}, {"TFD_CLOEXEC", 524288},
        {"TFD_TIMER_ABSTIME", 1}, {"TFD_TIMER_CANCEL_ON_SET", 2}, {"FIONREAD", 21531}, {"FIONBIO", 21537}, {"TIOCOUTQ", 21521},
        {"SIOCINQ", 21531}, {"SIOCOUTQ", 21521}, {"EPOLLET", 0x80000000u, 'u'}, {"SA_NOCLDSTOP", 1},
        {"SA_NOCLDWAIT", 2},
        {"FPE_INTDIV", 1}, {"FPE_INTOVF", 2}, {"FPE_FLTDIV", 3}, {"FPE_FLTOVF", 4}, {"FPE_FLTUND", 5},
        {"FPE_FLTRES", 6}, {"FPE_FLTINV", 7}, {"FPE_FLTSUB", 8}, {"SEGV_MAPERR", 1}, {"SEGV_ACCERR", 2},
        {"BUS_ADRALN", 1}, {"BUS_ADRERR", 2}, {"BUS_OBJERR", 3}, {"ILL_ILLOPC", 1}, {"ILL_ILLOPN", 2},
        {"ILL_ILLADR", 3}, {"ILL_ILLTRP", 4}, {"ILL_PRVOPC", 5}, {"ILL_PRVREG", 6}, {"ILL_COPROC", 7},
        {"ILL_BADSTK", 8}, {"SA_SIGINFO", 4}, {"SA_ONSTACK", 0x08000000}, {"SS_ONSTACK", 1}, {"SS_DISABLE", 2},
        {"SA_RESTART", 0x10000000}, {"SA_NODEFER", 0x40000000},
        {"SA_RESETHAND", 0x80000000u, 'u'}, {"INADDR_ANY", 0, 'u'}, {"INADDR_LOOPBACK", 0x7f000001, 'u'},
        {"INADDR_BROADCAST", 0xffffffffu, 'u'}, {"INADDR_NONE", 0xffffffffu, 'u'}, {"POLLNVAL", 32},
        {"POSIX_SPAWN_RESETIDS", 1}, {"POSIX_SPAWN_SETPGROUP", 2}, {"POSIX_SPAWN_SETSIGDEF", 4},
        {"POSIX_SPAWN_SETSIGMASK", 8}, {"POSIX_SPAWN_SETSID", 128}, {"RUSAGE_SELF", 0}, {"_SC_ARG_MAX", 0},
        {"_SC_CLK_TCK", 2}, {"_SC_OPEN_MAX", 4}, {"_SC_PAGESIZE", 30}, {"_SC_PAGE_SIZE", 30},
        {"_SC_NPROCESSORS_CONF", 83}, {"_SC_NPROCESSORS_ONLN", 84}, {"_SC_PHYS_PAGES", 85}, {"_SC_AVPHYS_PAGES", 86},
        {"_SC_MINSIGSTKSZ", 249}, {"_SC_SIGSTKSZ", 250},
        {"RUSAGE_CHILDREN", -1}, {"F_SETOWN", 8}, {"F_GETOWN", 9}, {"FIOASYNC", 0x5452}, {"SCM_RIGHTS", 1},
        {"SCM_CREDENTIALS", 2}, {"MSG_CTRUNC", 8}, {"RUSAGE_THREAD", 1}, {"F_GETFD", 1}, {"F_SETFD", 2},
        {"F_GETFL", 3}, {"F_SETFL", 4}, {"FD_CLOEXEC", 1}, {"F_DUPFD", 0}, {"F_DUPFD_CLOEXEC", 1030}, {"F_GETLK", 5},
        {"F_SETLK", 6}, {"F_SETLKW", 7}, {"F_RDLCK", 0}, {"F_WRLCK", 1}, {"F_UNLCK", 2}, {"__LITTLE_ENDIAN", 1234},
        {"__BIG_ENDIAN", 4321}, {"__PDP_ENDIAN", 3412}, {"__BYTE_ORDER", 1234},
        {"O_PATH", 010000000}, {"O_NOATIME", 01000000}, {"O_ASYNC", 020000}, {"O_NDELAY", 04000},
        {"O_FSYNC", 04010000}, {"O_LARGEFILE", 0}, {"F_OFD_GETLK", 36}, {"F_OFD_SETLK", 37}, {"F_OFD_SETLKW", 38},
        {"F_SETLEASE", 1024}, {"F_GETLEASE", 1025}, {"F_NOTIFY", 1026}, {"F_SETPIPE_SZ", 1031}, {"F_GETPIPE_SZ", 1032},
        {"F_ADD_SEALS", 1033}, {"F_GET_SEALS", 1034}, {"F_SEAL_SEAL", 1}, {"F_SEAL_SHRINK", 2}, {"F_SEAL_GROW", 4},
        {"F_SEAL_WRITE", 8}, {"AT_SYMLINK_FOLLOW", 0x400}, {"AT_NO_AUTOMOUNT", 0x800}, {"AT_EMPTY_PATH", 0x1000},
        {"F_SEAL_FUTURE_WRITE", 0x10}, {"F_SEAL_EXEC", 0x20}, {"AT_RECURSIVE", 0x8000},
        {"DN_ACCESS", 1}, {"DN_MODIFY", 2}, {"DN_CREATE", 4}, {"DN_DELETE", 8}, {"DN_RENAME", 0x10}, {"DN_ATTRIB", 0x20},
        {"DN_MULTISHOT", 0x80000000LL, 'u'}, {"F_SETSIG", 10}, {"F_GETSIG", 11}, {"F_SETOWN_EX", 15}, {"F_GETOWN_EX", 16},
        {"SYS_landlock_create_ruleset", 444}, {"SYS_landlock_add_rule", 445}, {"SYS_landlock_restrict_self", 446},
        {"__NR_landlock_create_ruleset", 444}, {"__NR_landlock_add_rule", 445}, {"__NR_landlock_restrict_self", 446},
        {"LANDLOCK_RULE_PATH_BENEATH", 1}, {"LANDLOCK_RULE_NET_PORT", 2},
        {"SIGEV_SIGNAL", 0}, {"SIGEV_NONE", 1}, {"SIGEV_THREAD", 2}, {"SIGEV_THREAD_ID", 4}, {"SIGRTMIN", 34},
        {"SIGRTMAX", 64}, {"CLOCK_TAI", 11}, {"MQ_PRIO_MAX", 32768}, {"SEM_VALUE_MAX", 0x7fffffff},
        {"POSIX_SPAWN_SETSCHEDPARAM", 16}, {"POSIX_SPAWN_SETSCHEDULER", 32},
        {"IPC_PRIVATE", 0}, {"IPC_CREAT", 01000}, {"IPC_EXCL", 02000}, {"IPC_NOWAIT", 04000}, {"IPC_RMID", 0},
        {"IPC_SET", 1}, {"IPC_STAT", 2}, {"IPC_INFO", 3}, {"_PC_LINK_MAX", 0}, {"_PC_MAX_CANON", 1},
        {"_PC_MAX_INPUT", 2}, {"_PC_NAME_MAX", 3}, {"_PC_PATH_MAX", 4}, {"_PC_PIPE_BUF", 5},
        {"_PC_CHOWN_RESTRICTED", 6}, {"_PC_NO_TRUNC", 7}, {"_PC_VDISABLE", 8}, {"_PC_REC_MIN_XFER_SIZE", 16},
        {"_CS_PATH", 0}, {"_CS_GNU_LIBC_VERSION", 2}, {"_CS_GNU_LIBPTHREAD_VERSION", 3}, {"F_ULOCK", 0}, {"F_LOCK", 1},
        {"F_TLOCK", 2}, {"F_TEST", 3}, {"MSG_NOERROR", 010000}, {"MSG_EXCEPT", 020000}, {"GETPID", 11}, {"GETVAL", 12},
        {"GETALL", 13}, {"GETNCNT", 14}, {"GETZCNT", 15}, {"SETVAL", 16}, {"SETALL", 17}, {"SEM_UNDO", 0x1000},
        {"SHM_RDONLY", 010000}, {"SHM_RND", 020000}, {"SHM_LOCK", 11}, {"SHM_UNLOCK", 12},
        {"EDQUOT", 122}, {"POLLRDHUP", 0x2000}, {"PR_SET_CHILD_SUBREAPER", 36}, {"PR_GET_CHILD_SUBREAPER", 37},
        {"PR_SET_PTRACER", 0x59616d61}, {"PR_SET_PTRACER_ANY", -1, 'L'}, {"_SC_GETGR_R_SIZE_MAX", 69},
        {"_SC_GETPW_R_SIZE_MAX", 70}, {"_SC_SYMLOOP_MAX", 173}, {"RE_DUP_MAX", 0x7fff}, {"WSTOPPED", 2},
        {"WEXITED", 4}, {"WNOWAIT", 0x01000000}, {"CLD_EXITED", 1}, {"CLD_KILLED", 2}, {"CLD_DUMPED", 3},
        {"CLD_TRAPPED", 4}, {"CLD_STOPPED", 5}, {"CLD_CONTINUED", 6}, {"CLONE_VM", 0x100}, {"CLONE_PIDFD", 0x1000},
        {"CLONE_VFORK", 0x4000},
        {"PERF_TYPE_HARDWARE", 0}, {"PERF_TYPE_SOFTWARE", 1}, {"PERF_TYPE_TRACEPOINT", 2}, {"PERF_TYPE_HW_CACHE", 3},
        {"PERF_TYPE_RAW", 4}, {"PERF_TYPE_BREAKPOINT", 5}, {"PERF_TYPE_MAX", 6}, {"PERF_COUNT_HW_CPU_CYCLES", 0},
        {"PERF_COUNT_HW_INSTRUCTIONS", 1}, {"PERF_COUNT_HW_CACHE_REFERENCES", 2}, {"PERF_COUNT_HW_CACHE_MISSES", 3},
        {"PERF_COUNT_HW_BRANCH_INSTRUCTIONS", 4}, {"PERF_COUNT_HW_BRANCH_MISSES", 5}, {"PERF_COUNT_HW_BUS_CYCLES", 6},
        {"PERF_COUNT_HW_STALLED_CYCLES_FRONTEND", 7}, {"PERF_COUNT_HW_STALLED_CYCLES_BACKEND", 8},
        {"PERF_COUNT_HW_REF_CPU_CYCLES", 9}, {"PERF_COUNT_HW_MAX", 10}, {"PERF_COUNT_HW_CACHE_L1D", 0},
        {"PERF_COUNT_HW_CACHE_L1I", 1}, {"PERF_COUNT_HW_CACHE_LL", 2}, {"PERF_COUNT_HW_CACHE_DTLB", 3},
        {"PERF_COUNT_HW_CACHE_ITLB", 4}, {"PERF_COUNT_HW_CACHE_BPU", 5}, {"PERF_COUNT_HW_CACHE_NODE", 6},
        {"PERF_COUNT_HW_CACHE_MAX", 7}, {"PERF_COUNT_HW_CACHE_OP_READ", 0}, {"PERF_COUNT_HW_CACHE_OP_WRITE", 1},
        {"PERF_COUNT_HW_CACHE_OP_PREFETCH", 2}, {"PERF_COUNT_HW_CACHE_OP_MAX", 3},
        {"PERF_COUNT_HW_CACHE_RESULT_ACCESS", 0}, {"PERF_COUNT_HW_CACHE_RESULT_MISS", 1},
        {"PERF_COUNT_HW_CACHE_RESULT_MAX", 2}, {"PERF_COUNT_SW_CPU_CLOCK", 0}, {"PERF_COUNT_SW_TASK_CLOCK", 1},
        {"PERF_COUNT_SW_PAGE_FAULTS", 2}, {"PERF_COUNT_SW_CONTEXT_SWITCHES", 3}, {"PERF_COUNT_SW_CPU_MIGRATIONS", 4},
        {"PERF_COUNT_SW_PAGE_FAULTS_MIN", 5}, {"PERF_COUNT_SW_PAGE_FAULTS_MAJ", 6},
        {"PERF_COUNT_SW_ALIGNMENT_FAULTS", 7}, {"PERF_COUNT_SW_EMULATION_FAULTS", 8}, {"PERF_COUNT_SW_DUMMY", 9},
        {"PERF_COUNT_SW_BPF_OUTPUT", 10}, {"PERF_COUNT_SW_CGROUP_SWITCHES", 11}, {"PERF_COUNT_SW_MAX", 12},
        {"PERF_SAMPLE_IP", 1}, {"PERF_SAMPLE_TID", 2}, {"PERF_SAMPLE_TIME", 4}, {"PERF_SAMPLE_ADDR", 8},
        {"PERF_SAMPLE_READ", 16}, {"PERF_SAMPLE_CALLCHAIN", 32}, {"PERF_SAMPLE_ID", 64}, {"PERF_SAMPLE_CPU", 128},
        {"PERF_SAMPLE_PERIOD", 256}, {"PERF_SAMPLE_STREAM_ID", 512}, {"PERF_SAMPLE_RAW", 1024},
        {"PERF_SAMPLE_BRANCH_STACK", 2048}, {"PERF_SAMPLE_REGS_USER", 4096, 'u'}, {"PERF_SAMPLE_STACK_USER", 8192},
        {"PERF_SAMPLE_WEIGHT", 16384}, {"PERF_SAMPLE_DATA_SRC", 32768}, {"PERF_SAMPLE_IDENTIFIER", 65536},
        {"PERF_SAMPLE_TRANSACTION", 131072}, {"PERF_SAMPLE_REGS_INTR", 262144}, {"PERF_SAMPLE_PHYS_ADDR", 524288},
        {"PERF_SAMPLE_AUX", 1048576, 'u'}, {"PERF_SAMPLE_CGROUP", 2097152}, {"PERF_SAMPLE_DATA_PAGE_SIZE", 4194304},
        {"PERF_SAMPLE_CODE_PAGE_SIZE", 8388608}, {"PERF_SAMPLE_WEIGHT_STRUCT", 16777216},
        {"PERF_SAMPLE_MAX", 33554432}, {"PERF_FORMAT_TOTAL_TIME_ENABLED", 1}, {"PERF_FORMAT_TOTAL_TIME_RUNNING", 2},
        {"PERF_FORMAT_ID", 4}, {"PERF_FORMAT_GROUP", 8}, {"PERF_FORMAT_LOST", 16}, {"PERF_FORMAT_MAX", 32},
        {"PERF_IOC_FLAG_GROUP", 1}, {"UNAME26", 0x0020000}, {"ADDR_NO_RANDOMIZE", 0x0040000},
        {"FDPIC_FUNCPTRS", 0x0080000}, {"MMAP_PAGE_ZERO", 0x0100000}, {"ADDR_COMPAT_LAYOUT", 0x0200000},
        {"READ_IMPLIES_EXEC", 0x0400000}, {"ADDR_LIMIT_32BIT", 0x0800000}, {"SHORT_INODE", 0x1000000},
        {"WHOLE_SECONDS", 0x2000000}, {"STICKY_TIMEOUTS", 0x4000000}, {"ADDR_LIMIT_3GB", 0x8000000}, {"PER_LINUX", 0},
        {"PER_LINUX_32BIT", 0x0800000}, {"PER_LINUX_FDPIC", 0x0080000}, {"PER_SVR4", 0x4100001},
        {"PER_SVR3", 0x5000002}, {"PER_SCOSVR3", 0x7000003}, {"PER_OSR5", 0x6000003}, {"PER_WYSEV386", 0x5000004},
        {"PER_ISCR4", 0x4000005}, {"PER_BSD", 6}, {"PER_SUNOS", 0x4000006}, {"PER_XENIX", 0x5000007},
        {"PER_LINUX32", 8}, {"PER_LINUX32_3GB", 0x8000008}, {"PER_IRIX32", 0x4000009}, {"PER_IRIXN32", 0x400000a},
        {"PER_IRIX64", 0x400000b}, {"PER_RISCOS", 12}, {"PER_SOLARIS", 0x400000d}, {"PER_UW7", 0x410000e},
        {"PER_OSF4", 15}, {"PER_HPUX", 16}, {"PER_MASK", 0xff},
        {"PERF_EVENT_IOC_ENABLE", 0x2400, 'u'}, {"PERF_EVENT_IOC_DISABLE", 0x2401, 'u'},
        {"PERF_EVENT_IOC_REFRESH", 0x2402, 'u'}, {"PERF_EVENT_IOC_RESET", 0x2403, 'u'},
        {"PERF_EVENT_IOC_PERIOD", 0x40082404, 'L'}, {"PERF_EVENT_IOC_SET_OUTPUT", 0x2405, 'u'},
        {"PERF_EVENT_IOC_SET_FILTER", 0x40082406, 'L'}, {"PERF_EVENT_IOC_ID", 0x80082407, 'L'},
        {"PERF_EVENT_IOC_SET_BPF", 0x40042408, 'L'}, {"PERF_EVENT_IOC_PAUSE_OUTPUT", 0x40042409, 'L'},
        {"PERF_EVENT_IOC_QUERY_BPF", 0xc008240a, 'L'}, {"PERF_EVENT_IOC_MODIFY_ATTRIBUTES", 0x4008240b, 'L'},
        {"PERF_FLAG_FD_NO_GROUP", 1, 'L'}, {"PERF_FLAG_FD_OUTPUT", 2, 'L'}, {"PERF_FLAG_PID_CGROUP", 4, 'L'},
        {"PERF_FLAG_FD_CLOEXEC", 8, 'L'}, {"PERF_ATTR_SIZE_VER0", 64}, {"PERF_ATTR_SIZE_VER1", 72},
        {"PERF_ATTR_SIZE_VER2", 80}, {"PERF_ATTR_SIZE_VER3", 96}, {"PERF_ATTR_SIZE_VER4", 104},
        {"PERF_ATTR_SIZE_VER5", 112}, {"PERF_ATTR_SIZE_VER6", 120}, {"PERF_ATTR_SIZE_VER7", 128},
        {"PERF_ATTR_SIZE_VER8", 136}};
    if (name.empty()
        || !(name[0] == '_' || (name[0] >= 'A' && name[0] <= 'Z') || name[0] == 'm' || name[0] == 't' || name[0] == 'p'
             || name[0] == 'e' || name[0] == 'l'))
        return nullptr;
    if (x87_long_double && name[0] == 'L' && name.starts_with("LDBL_")) {
        static const HeaderInt ldbl[] = {{"LDBL_MANT_DIG", 64}, {"LDBL_MAX_EXP", 16384}, {"LDBL_MIN_EXP", -16381},
            {"LDBL_MAX_10_EXP", 4932}, {"LDBL_MIN_10_EXP", -4931}, {"LDBL_DECIMAL_DIG", 21}};
        for (const HeaderInt& c : ldbl)
            if (name == c.n) return &c;
    }
    if (!x87_long_double && (name[0] == 'L' || name[0] == 'D')) {
        static const HeaderInt ldbl[] = {{"LDBL_MANT_DIG", 53}, {"LDBL_MAX_EXP", 1024}, {"LDBL_MIN_EXP", -1021},
            {"LDBL_MAX_10_EXP", 308}, {"LDBL_MIN_10_EXP", -307}, {"LDBL_DECIMAL_DIG", 17}, {"LDBL_DIG", 15},
            {"DECIMAL_DIG", 17}};
        for (const HeaderInt& c : ldbl)
            if (name == c.n) return &c;
    }
    constexpr usize common = sizeof header_ints / sizeof header_ints[0];
    constexpr usize count = common + sizeof arch_header_ints / sizeof arch_header_ints[0];
    static constexpr auto entry = [](usize i) -> const HeaderInt& {
        return i < common ? header_ints[i] : arch_header_ints[i - common];
    };
    static constexpr auto bucket = [](const char* p) {
        return (u8(p[0]) * 131 + u8(p[1]) * 31 + u8(p[2])) & 511;
    };
    struct Index {
        u16 head[512] = {}, next[count] = {};
    };
    static constexpr Index idx = [] {
        Index x;
        for (usize i = count; i-- > 0;) {
            usize b = bucket(entry(i).n);
            x.next[i] = x.head[b];
            x.head[b] = u16(i + 1);
        }
        return x;
    }();
    if (name.size() < 3) return nullptr;
    for (u16 i = idx.head[bucket(name.data())]; i; i = idx.next[i - 1])
        if (name == entry(i - 1).n) return &entry(i - 1);
    return nullptr;
}

i64 logical_line(u32 line) {
    const LineMapEntry* e = line_map_find(lex_options.line_map, line);
    return e ? i64(line) - e->first + e->orig_line : line;
}

namespace {

const HeaderInt* pp_limit(u32 sym) {
    StringView n = interner().name(sym);
    if (n.size() < 3 || (n[0] == '_' && n[1] == '_' && !n.starts_with("__NR_"))) return nullptr;
    const HeaderInt* c = find_header_int(n);
    static const StringView enumerators = " preorder postorder endorder leaf FIND ENTER ";
    if (c && n.size() <= 9 && listed_word(enumerators, n)) return nullptr;
    if (c && (n.starts_with("memory_order_") || n.starts_with("thrd_") || n.starts_with("mtx_") || n.starts_with("LANDLOCK_")))
        return nullptr;
    return c;
}
template <class I, class T, class F, class N>
static void header_gated_macros(I&& included, T&& text, F&& fn, N&& intm) {
    if (included("libgen.h")) text("basename __xpg_basename\n");
    if (included("glob.h"))
        text("GLOB_ERR 1\nGLOB_MARK 2\nGLOB_NOSORT 4\nGLOB_DOOFFS 8\nGLOB_NOCHECK 16\nGLOB_APPEND 32\n"
                    "GLOB_NOESCAPE 64\nGLOB_PERIOD 128\nGLOB_MAGCHAR 256\nGLOB_ALTDIRFUNC 512\nGLOB_BRACE 1024\n"
                    "GLOB_NOMAGIC 2048\nGLOB_TILDE 4096\nGLOB_ONLYDIR 8192\nGLOB_TILDE_CHECK 16384\n"
                    "GLOB_NOSPACE 1\nGLOB_ABORTED 2\nGLOB_NOMATCH 3\nGLOB_NOSYS 4\nGLOB_ABEND 2\n");
#if defined(FTL_ARCH_X64)
    if (included("cpuid.h")) {
        fn("__cpuid(l, a, b, c, d) __asm__ __volatile__(\"cpuid\" : \"=a\"(a), \"=b\"(b), \"=c\"(c), \"=d\"(d) : \"a\"(l), \"c\"(0))\n"
                  "__cpuid_count(l, n, a, b, c, d) __asm__ __volatile__(\"cpuid\" : \"=a\"(a), \"=b\"(b), \"=c\"(c), \"=d\"(d) : \"a\"(l), \"c\"(n))\n");
        text("bit_SSE3 (1 << 0)\nbit_PCLMUL (1 << 1)\nbit_SSSE3 (1 << 9)\nbit_FMA (1 << 12)\n"
                    "bit_CMPXCHG16B (1 << 13)\nbit_SSE4_1 (1 << 19)\nbit_SSE4_2 (1 << 20)\nbit_MOVBE (1 << 22)\n"
                    "bit_POPCNT (1 << 23)\nbit_AES (1 << 25)\nbit_XSAVE (1 << 26)\nbit_OSXSAVE (1 << 27)\n"
                    "bit_AVX (1 << 28)\nbit_F16C (1 << 29)\nbit_RDRND (1 << 30)\nbit_CMPXCHG8B (1 << 8)\n"
                    "bit_CMOV (1 << 15)\nbit_MMX (1 << 23)\nbit_FXSAVE (1 << 24)\nbit_SSE (1 << 25)\n"
                    "bit_SSE2 (1 << 26)\nbit_FSGSBASE (1 << 0)\nbit_BMI (1 << 3)\nbit_AVX2 (1 << 5)\n"
                    "bit_BMI2 (1 << 8)\nbit_AVX512F (1 << 16)\nbit_AVX512DQ (1 << 17)\nbit_RDSEED (1 << 18)\n"
                    "bit_ADX (1 << 19)\nbit_AVX512IFMA (1 << 21)\nbit_AVX512CD (1 << 28)\nbit_SHA (1 << 29)\n"
                    "bit_AVX512BW (1 << 30)\nbit_AVX512VL (1u << 31)\nbit_LZCNT (1 << 5)\n");
    }
#endif
    if (included("endian.h"))
        fn("htobe16(x) __builtin_bswap16(x)\nbe16toh(x) __builtin_bswap16(x)\nhtole16(x) ((unsigned short)(x))\n"
           "le16toh(x) ((unsigned short)(x))\nhtobe32(x) __builtin_bswap32(x)\nbe32toh(x) __builtin_bswap32(x)\n"
           "htole32(x) ((unsigned int)(x))\nle32toh(x) ((unsigned int)(x))\nhtobe64(x) __builtin_bswap64(x)\n"
           "be64toh(x) __builtin_bswap64(x)\nhtole64(x) ((unsigned long)(x))\nle64toh(x) ((unsigned long)(x))\n");
    if (included("link.h")) fn("ElfW(t) Elf64_##t\n");
    if (included("unistd.h")) {
        intm("_POSIX_TIMERS", 200809);
        text("_POSIX_VERSION 200809L\n_POSIX_THREADS 200809L\n_POSIX_MONOTONIC_CLOCK 0\n_XOPEN_VERSION 700\n");
    }
    if (included("limits.h") || included("climits")) intm("_POSIX_ARG_MAX", 4096), intm("_POSIX_PIPE_BUF", 512);
    if (included("sysexits.h"))
        text("EX_OK 0\nEX__BASE 64\nEX_USAGE 64\nEX_DATAERR 65\nEX_NOINPUT 66\nEX_NOUSER 67\nEX_NOHOST 68\n"
             "EX_UNAVAILABLE 69\nEX_SOFTWARE 70\nEX_OSERR 71\nEX_OSFILE 72\nEX_CANTCREAT 73\nEX_IOERR 74\n"
             "EX_TEMPFAIL 75\nEX_PROTOCOL 76\nEX_NOPERM 77\nEX_CONFIG 78\nEX__MAX 78\n");
    if (included("dirent.h")) fn("IFTODT(mode) (((mode) & 0170000) >> 12)\nDTTOIF(dirtype) ((dirtype) << 12)\n");
    if (included("sys/time.h"))
        fn("timerisset(t) ((t)->tv_sec || (t)->tv_usec)\ntimerclear(t) ((t)->tv_sec = (t)->tv_usec = 0)\n"
           "timercmp(a, b, CMP) (((a)->tv_sec == (b)->tv_sec) ? ((a)->tv_usec CMP (b)->tv_usec) : "
           "((a)->tv_sec CMP (b)->tv_sec))\n"
           "timeradd(a, b, r) do { (r)->tv_sec = (a)->tv_sec + (b)->tv_sec; (r)->tv_usec = (a)->tv_usec + "
           "(b)->tv_usec; if ((r)->tv_usec >= 1000000) { ++(r)->tv_sec; (r)->tv_usec -= 1000000; } } while (0)\n"
           "timersub(a, b, r) do { (r)->tv_sec = (a)->tv_sec - (b)->tv_sec; (r)->tv_usec = (a)->tv_usec - "
           "(b)->tv_usec; if ((r)->tv_usec < 0) { --(r)->tv_sec; (r)->tv_usec += 1000000; } } while (0)\n");
    if (included("ftw.h"))
        text("FTW_F 0\nFTW_D 1\nFTW_DNR 2\nFTW_NS 3\nFTW_SL 4\nFTW_DP 5\nFTW_SLN 6\nFTW_PHYS 1\n"
                    "FTW_MOUNT 2\nFTW_CHDIR 4\nFTW_DEPTH 8\nFTW_ACTIONRETVAL 16\nFTW_CONTINUE 0\nFTW_STOP 1\n"
                    "FTW_SKIP_SUBTREE 2\nFTW_SKIP_SIBLINGS 3\n");
    if (included("termios.h"))
        text(
            "NCCS 32\nVINTR 0\nVQUIT 1\nVERASE 2\nVKILL 3\nVEOF 4\nVTIME 5\nVMIN 6\nVSWTC 7\nVSTART 8\n"
            "VSTOP 9\nVSUSP 10\nVEOL 11\nVREPRINT 12\nVDISCARD 13\nVWERASE 14\nVLNEXT 15\nVEOL2 16\n"
            "IGNBRK 0000001\nBRKINT 0000002\nIGNPAR 0000004\nPARMRK 0000010\nINPCK 0000020\nISTRIP 0000040\n"
            "INLCR 0000100\nIGNCR 0000200\nICRNL 0000400\nIUCLC 0001000\nIXON 0002000\nIXANY 0004000\n"
            "IXOFF 0010000\nIMAXBEL 0020000\nIUTF8 0040000\nOPOST 0000001\nOLCUC 0000002\nONLCR 0000004\n"
            "OCRNL 0000010\nONOCR 0000020\nONLRET 0000040\nOFILL 0000100\nOFDEL 0000200\nNLDLY 0000400\n"
            "NL0 0000000\nNL1 0000400\nCRDLY 0003000\nCR0 0000000\nCR1 0001000\nCR2 0002000\nCR3 0003000\n"
            "TABDLY 0014000\nTAB0 0000000\nTAB1 0004000\nTAB2 0010000\nTAB3 0014000\nXTABS 0014000\n"
            "BSDLY 0020000\nBS0 0000000\nBS1 0020000\nVTDLY 0040000\nVT0 0000000\nVT1 0040000\n"
            "FFDLY 0100000\nFF0 0000000\nFF1 0100000\nCBAUD 000000010017\nCBAUDEX 000000010000\n"
            "CIBAUD 002003600000\nCMSPAR 010000000000\nCRTSCTS 020000000000\nADDRB 04000000000\n"
            "B0 0000000\nB50 0000001\nB75 0000002\nB110 0000003\nB134 0000004\nB150 0000005\nB200 0000006\n"
            "B300 0000007\nB600 0000010\nB1200 0000011\nB1800 0000012\nB2400 0000013\nB4800 0000014\n"
            "B9600 0000015\nB19200 0000016\nB38400 0000017\nEXTA 0000016\nEXTB 0000017\nB57600 0010001\n"
            "B115200 0010002\nB230400 0010003\nB460800 0010004\nB500000 0010005\nB576000 0010006\n"
            "B921600 0010007\nB1000000 0010010\nB1152000 0010011\nB1500000 0010012\nB2000000 0010013\n"
            "B2500000 0010014\nB3000000 0010015\nB3500000 0010016\nB4000000 0010017\nCSIZE 0000060\n"
            "CS5 0000000\nCS6 0000020\nCS7 0000040\nCS8 0000060\nCSTOPB 0000100\nCREAD 0000200\n"
            "PARENB 0000400\nPARODD 0001000\nHUPCL 0002000\nCLOCAL 0004000\nISIG 0000001\nICANON 0000002\n"
            "XCASE 0000004\nECHO 0000010\nECHOE 0000020\nECHOK 0000040\nECHONL 0000100\nNOFLSH 0000200\n"
            "TOSTOP 0000400\nECHOCTL 0001000\nECHOPRT 0002000\nECHOKE 0004000\nFLUSHO 0010000\n"
            "PENDIN 0040000\nIEXTEN 0100000\nEXTPROC 0200000\nTCOOFF 0\nTCOON 1\nTCIOFF 2\nTCION 3\n"
            "TCIFLUSH 0\nTCOFLUSH 1\nTCIOFLUSH 2\nTCSANOW 0\nTCSADRAIN 1\nTCSAFLUSH 2\n_POSIX_VDISABLE '\\0'\n"
            "CEOF 4\nCEOL '\\0'\nCERASE 0177\nCINTR 3\nCSTATUS '\\0'\nCKILL 21\nCMIN 1\nCQUIT 034\n"
            "CSUSP 26\nCTIME 0\nCDSUSP 25\nCSTART 17\nCSTOP 19\nCLNEXT 22\nCDISCARD 15\nCWERASE 23\n"
            "CREPRINT 18\nCEOT 4\nCBRK '\\0'\nCRPRNT 18\nCFLUSH 15\n");
    if (included("endian.h") || included("sys/types.h") || included("machine/endian.h")) {
        intm("__LITTLE_ENDIAN", 1234);
        intm("__BIG_ENDIAN", 4321);
        intm("__PDP_ENDIAN", 3412);
        intm("__BYTE_ORDER", 1234);
    }
    if (included("linux/version.h")) {
        fn("KERNEL_VERSION(a, b, c) (((a) << 16) + ((b) << 8) + ((c) > 255 ? 255 : (c)))\n");
        intm("LINUX_VERSION_CODE", 395276);
        intm("LINUX_VERSION_MAJOR", 6);
        intm("LINUX_VERSION_PATCHLEVEL", 8);
        intm("LINUX_VERSION_SUBLEVEL", 12);
    }
    if (included("linux/landlock.h"))
        text("LANDLOCK_CREATE_RULESET_VERSION (1U << 0)\nLANDLOCK_ACCESS_FS_EXECUTE (1ULL << 0)\n"
             "LANDLOCK_ACCESS_FS_WRITE_FILE (1ULL << 1)\nLANDLOCK_ACCESS_FS_READ_FILE (1ULL << 2)\n"
             "LANDLOCK_ACCESS_FS_READ_DIR (1ULL << 3)\nLANDLOCK_ACCESS_FS_REMOVE_DIR (1ULL << 4)\n"
             "LANDLOCK_ACCESS_FS_REMOVE_FILE (1ULL << 5)\nLANDLOCK_ACCESS_FS_MAKE_CHAR (1ULL << 6)\n"
             "LANDLOCK_ACCESS_FS_MAKE_DIR (1ULL << 7)\nLANDLOCK_ACCESS_FS_MAKE_REG (1ULL << 8)\n"
             "LANDLOCK_ACCESS_FS_MAKE_SOCK (1ULL << 9)\nLANDLOCK_ACCESS_FS_MAKE_FIFO (1ULL << 10)\n"
             "LANDLOCK_ACCESS_FS_MAKE_BLOCK (1ULL << 11)\nLANDLOCK_ACCESS_FS_MAKE_SYM (1ULL << 12)\n"
             "LANDLOCK_ACCESS_FS_REFER (1ULL << 13)\nLANDLOCK_ACCESS_FS_TRUNCATE (1ULL << 14)\n"
             "LANDLOCK_ACCESS_FS_IOCTL_DEV (1ULL << 15)\nLANDLOCK_ACCESS_NET_BIND_TCP (1ULL << 0)\n"
             "LANDLOCK_ACCESS_NET_CONNECT_TCP (1ULL << 1)\nLANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET (1ULL << 0)\n"
             "LANDLOCK_SCOPE_SIGNAL (1ULL << 1)\n");
#if !defined(FTL_OS_MACOS)
    if (included("sys/ioctl.h")) {
        text("_IOC_NONE 0U\n_IOC_WRITE 1U\n_IOC_READ 2U\n_IOC_NRBITS 8\n_IOC_TYPEBITS 8\n_IOC_SIZEBITS 14\n"
             "_IOC_DIRBITS 2\n_IOC_NRSHIFT 0\n_IOC_TYPESHIFT 8\n_IOC_SIZESHIFT 16\n_IOC_DIRSHIFT 30\n");
        fn("_IOC(d, t, n, s) (((d) << 30) | ((t) << 8) | ((n) << 0) | ((s) << 16))\n_IO(t, n) _IOC(0U, (t), (n), 0)\n"
           "_IOR(t, n, s) _IOC(2U, (t), (n), sizeof(s))\n_IOW(t, n, s) _IOC(1U, (t), (n), sizeof(s))\n"
           "_IOWR(t, n, s) _IOC(3U, (t), (n), sizeof(s))\n_IOC_DIR(r) (((r) >> 30) & 3)\n"
           "_IOC_TYPE(r) (((r) >> 8) & 0xFF)\n_IOC_NR(r) (((r) >> 0) & 0xFF)\n_IOC_SIZE(r) (((r) >> 16) & 0x3FFF)\n");
    }
#endif
#if defined(FTL_OS_MACOS)
    if (included("TargetConditionals.h"))
        text(
            "TARGET_OS_MAC 1\nTARGET_OS_OSX 1\nTARGET_OS_IPHONE 0\nTARGET_OS_IOS 0\nTARGET_OS_TV 0\nTARGET_OS_WATCH "
            "0\n"
            "TARGET_OS_VISION 0\nTARGET_OS_SIMULATOR 0\nTARGET_OS_EMBEDDED 0\nTARGET_OS_MACCATALYST 0\n"
            "TARGET_IPHONE_SIMULATOR 0\nTARGET_CPU_ARM64 1\nTARGET_CPU_ARM 0\nTARGET_CPU_X86 0\nTARGET_CPU_X86_64 0\n"
            "TARGET_RT_64_BIT 1\nTARGET_RT_LITTLE_ENDIAN 1\nTARGET_RT_BIG_ENDIAN 0\n"
        );
    if (included("Availability.h") || included("AvailabilityMacros.h") || included("AvailabilityVersions.h"))
        text("MAC_OS_X_VERSION_10_12 101200\nMAC_OS_X_VERSION_10_15 101500\nMAC_OS_VERSION_11_0 110000\n"
             "MAC_OS_VERSION_12_0 120000\nMAC_OS_VERSION_13_0 130000\nMAC_OS_VERSION_14_0 140000\n"
             "__MAC_10_12 101200\n__MAC_10_15 101500\n__MAC_11_0 110000\n__MAC_12_0 120000\n__MAC_13_0 130000\n"
             "__MAC_14_0 140000\n__MAC_OS_X_VERSION_MIN_REQUIRED 110000\n__MAC_OS_X_VERSION_MAX_ALLOWED 140000\n"
             "MAC_OS_X_VERSION_MIN_REQUIRED 110000\nMAC_OS_X_VERSION_MAX_ALLOWED 140000\n");
    if (included("sys/stat.h"))
        text("st_atimespec st_atim\nst_mtimespec st_mtim\nst_ctimespec st_ctim\n");
    if (included("fcntl.h"))
        text("F_RDADVISE 44\nF_RDAHEAD 45\nF_NOCACHE 48\nF_GETPATH 50\nF_FULLFSYNC 51\n");
    if (included("mach/mach.h") || included("mach/mach_init.h") || included("mach/task.h") || included("mach/vm_map.h")
        || included("mach/semaphore.h") || included("mach/mach_error.h") || included("mach/vm_statistics.h"))
        text("KERN_SUCCESS 0\nKERN_INVALID_ARGUMENT 4\nKERN_FAILURE 5\nKERN_ABORTED 14\nKERN_OPERATION_TIMED_OUT 49\n"
             "SYNC_POLICY_FIFO 0\nMACH_PORT_NULL 0\nTASK_NULL 0\nMACH_TASK_BASIC_INFO 20\nMACH_TASK_BASIC_INFO_COUNT 12\n"
             "TASK_BASIC_INFO 18\nTASK_BASIC_INFO_64 18\nTASK_BASIC_INFO_COUNT 10\n"),
            fn("VM_MAKE_TAG(tag) ((tag) << 24)\n");
    if (included("sys/sysctl.h"))
        text("CTL_KERN 1\nCTL_HW 6\nKERN_OSRELEASE 2\nKERN_PROC 14\nKERN_PROC_PID 1\nP_TRACED 0x800\nHW_NCPU 3\n"
             "HW_PAGESIZE 7\nHW_MEMSIZE 24\nHW_AVAILCPU 25\n");
    if (included("netinet/tcp.h")) text("TCP_KEEPALIVE TCP_KEEPIDLE\n");
    if (included("sys/socket.h")) text("SO_NOSIGPIPE 0x1022\n");
    if (included("sys/resource.h")) text("PRIO_DARWIN_THREAD 3\nPRIO_DARWIN_PROCESS 4\nPRIO_DARWIN_BG 0x1000\n");
    if (included("libproc.h")) text("PROC_PIDREGIONINFO 7\nPROC_PIDREGIONINFO_SIZE 96\nPROC_PIDPATHINFO_MAXSIZE 4096\n");
    if (included("CommonCrypto/CommonRandom.h") || included("CommonCrypto/CommonCryptoError.h")) text("kCCSuccess 0\n");
    if (included("sys/mount.h") || included("sys/param.h")) text("MNT_RDONLY 0x1\nMNT_LOCAL 0x1000\n");
    if (included("sys/ioctl.h"))
        fn("_IOWR(g, n, t) (0xc0000000ul | (sizeof(t) & 0x1fff) << 16 | (g) << 8 | (n))\n");
    if (included("pthread.h"))
        text("QOS_CLASS_USER_INTERACTIVE 0x21\nQOS_CLASS_USER_INITIATED 0x19\nQOS_CLASS_DEFAULT 0x15\n"
             "QOS_CLASS_UTILITY 0x11\nQOS_CLASS_BACKGROUND 0x09\n");
    if (included("os/lock.h")) text("OS_UNFAIR_LOCK_INIT ((os_unfair_lock){0})\n");
    if (included("sys/event.h"))
        text("EVFILT_READ (-1)\nEVFILT_WRITE (-2)\nEVFILT_VNODE (-4)\nEVFILT_PROC (-5)\nEVFILT_SIGNAL (-6)\n"
             "EVFILT_TIMER (-7)\nEVFILT_USER (-10)\nEV_ADD 0x1\nEV_DELETE 0x2\nEV_ENABLE 0x4\nEV_DISABLE 0x8\n"
             "EV_ONESHOT 0x10\nEV_CLEAR 0x20\nEV_RECEIPT 0x40\nEV_DISPATCH 0x80\nEV_FLAG0 0x1000\nEV_FLAG1 0x2000\nEV_OOBAND 0x2000\nEV_ERROR 0x4000\nEV_EOF 0x8000\n"
             "NOTE_TRIGGER 0x1000000\nNOTE_DELETE 0x1\nNOTE_WRITE 0x2\nNOTE_EXTEND 0x4\nNOTE_ATTRIB 0x8\nNOTE_LINK 0x10\n"
             "NOTE_RENAME 0x20\nNOTE_REVOKE 0x40\nNOTE_EXIT 0x80000000\nNOTE_FORK 0x40000000\nNOTE_EXEC 0x20000000\n"
             "NOTE_SECONDS 0x1\nNOTE_USECONDS 0x2\nNOTE_NSECONDS 0x4\nNOTE_ABSOLUTE 0x8\nNOTE_CRITICAL 0x20\n"),
            fn("EV_SET(k, a, b, c, d, e, f) do { struct kevent* __k = (k); __k->ident = (a); __k->filter = (b); "
               "__k->flags = (c); __k->fflags = (d); __k->data = (e); __k->udata = (f); } while (0)\n");
    if (included("libkern/OSByteOrder.h"))
        fn("OSSwapInt16(x) __builtin_bswap16(x)\nOSSwapInt32(x) __builtin_bswap32(x)\nOSSwapInt64(x) "
           "__builtin_bswap64(x)\n"
           "OSSwapHostToBigInt16(x) __builtin_bswap16(x)\nOSSwapHostToBigInt32(x) __builtin_bswap32(x)\n"
           "OSSwapHostToBigInt64(x) __builtin_bswap64(x)\nOSSwapBigToHostInt16(x) __builtin_bswap16(x)\n"
           "OSSwapBigToHostInt32(x) __builtin_bswap32(x)\nOSSwapBigToHostInt64(x) __builtin_bswap64(x)\n"
           "OSSwapHostToLittleInt16(x) ((unsigned short)(x))\nOSSwapHostToLittleInt32(x) ((unsigned int)(x))\n"
           "OSSwapHostToLittleInt64(x) ((unsigned long)(x))\nOSSwapLittleToHostInt16(x) ((unsigned short)(x))\n"
           "OSSwapLittleToHostInt32(x) ((unsigned int)(x))\nOSSwapLittleToHostInt64(x) ((unsigned long)(x))\n");
#endif
    if (included("getopt.h")) {
        intm("no_argument", 0);
        intm("required_argument", 1);
        intm("optional_argument", 2);
    }
}
bool pp_header_gated_name(StringView n) {
    static const StringSet names = [] {
        StringSet s;
        auto lines = [&](StringView t, StringView stop) {
            for (usize at = 0; at < t.size();) {
                usize e = min(t.find('\n', at), t.size());
                StringView ln = t.substr(at, e - at);
                s.insert(String(ln.substr(0, min(ln.find_first_of(stop), ln.size()))));
                at = e + 1;
            }
        };
        header_gated_macros([](const char*) { return true; }, [&](const char* t) { lines(t, " "); },
                            [&](StringView t) { lines(t, "("); }, [&](const char* m, i64) { s.insert(m); });
        for (const char* m : {"and", "and_eq", "bitand", "bitor", "compl", "not", "not_eq", "or", "or_eq", "xor",
                              "xor_eq", "h_addr", "IN6ADDR_ANY_INIT", "IN6ADDR_LOOPBACK_INIT", "noreturn", "_Atomic",
                              "__bool_true_false_are_defined"})
            s.insert(m);
        return s;
    }();
    return n.starts_with("atomic_") || names.contains(String(n));
}

bool pp_header_name(StringView n) {
    if (n.size() < 3 || !((n[0] >= 'A' && n[0] <= 'Z') || n[0] == '_')) return false;
    //@names-reported
    static const StringView names =
        " NULL HUGE_VAL HUGE_VALF HUGE_VALL INFINITY NAN DBL_MAX DBL_MIN DBL_EPSILON DBL_TRUE_MIN DBL_NORM_MAX"
        " FLT_MAX FLT_MIN FLT_EPSILON FLT_TRUE_MIN FLT_NORM_MAX LDBL_MAX LDBL_MIN LDBL_EPSILON LDBL_TRUE_MIN"
        " LDBL_NORM_MAX DBL_SNAN FLT_SNAN ONCE_FLAG_INIT ATOMIC_FLAG_INIT MB_CUR_MAX SIG_DFL SIG_IGN SIG_ERR"
        " FE_DFL_ENV ";
    //@end
    return listed_word(names, n);
}

struct TokenSpan {
    const Token* p;
    usize n;
    TokenSpan(const Vec<Token>& v) : p(v.data()), n(v.size()) {}
    TokenSpan(const Token* b, usize c) : p(b), n(c) {}
    const Token& operator[](usize i) const { return p[i]; }
    usize size() const { return n; }
};

static void spell_char(String& r, char c, char quote) {
    if (c == quote || c == '\\') {
        r += '\\';
        r += c;
    } else if (c >= 7 && c <= 13) {
        r += '\\';
        r += "abtnvfr"[c - 7];
    } else if (u8(c) < 0x20 || c == 0x7f) {
        char b[8];
        snprintf(b, sizeof b, "\\%03o", u8(c));
        r += b;
    } else {
        r += c;
    }
}
String spell_text(const LexResult& lx, const Token& t) {
    switch (t.kind) {
        case Tok::Ident:
            if (t.spelling && t.spelling <= lx.strings.size() && lx.strings[t.spelling - 1].find('\\') != String::npos)
                return lx.strings[t.spelling - 1];
            return String(interner().name(t.sym));
        case Tok::PPNumber: return lx.strings[t.str];
        case Tok::IntLit: {
            if (t.spelling && !(t.suffix & SufBitInt)) return lx.strings[t.spelling - 1];
            String r = std::to_string(u64(t.ival));
            if (t.suffix & SufUnsigned) r += 'U';
            if (t.suffix & SufLong) r += t.suffix & SufLongLong ? "LL" : "L";
            return r;
        }
        case Tok::FloatLit: {
            if (t.spelling) return lx.strings[t.spelling - 1];
            char b[400];
            for (int fd = 1; fd <= 17; ++fd) {
                snprintf(b, sizeof b, "%.*f", fd, t.fval);
                if (std::strtod(b, nullptr) == t.fval) break;
            }
            String r = b;
            if (t.suffix & SufFloat) r += 'f';
            if (t.suffix & SufLong) r += 'L';
            return r;
        }
        case Tok::CharLit: {
            if (t.spelling) return lx.strings[t.spelling - 1];
            String r = t.suffix & SufChar8 ? "u8'" : "'";
            spell_char(r, char(t.ival), '\'');
            return r + "'";
        }
        case Tok::StrLit: {
            if (t.spelling) return lx.strings[t.spelling - 1];
            String r = !(t.suffix & SufWide) ? (t.suffix & SufStr8 ? "u8\"" : "\"")
                : t.suffix & SufChar16       ? "u\""
                : t.suffix & SufChar32       ? "U\""
                                             : "L\"";
            for (char c : lx.strings[t.str]) spell_char(r, c, '"');
            return r + "\"";
        }
        case Tok::PluginLit: return lx.lits[t.str].spelling;
        case Tok::Hash:
            return t.suffix == SufHashHash ? "##" : t.suffix == SufDigraph ? "%:" : t.suffix ? "%:%:" : "#";
        default:
            if (t.spelling && t.kind >= Tok::LParen && t.kind <= Tok::Hash) return lx.strings[t.spelling - 1];
            return t.suffix == SufDigraph && t.kind >= Tok::LParen && t.kind <= Tok::Hash ? digraph_spelling(t.kind) : token_name(t.kind);
    }
}

struct Preprocessor {
    TokenSpan in;
    UnorderedMap<u32, u32> alt_spellings;
    u32 alt_token_spelling(u32 name, const Token& body) {
        static const UnorderedSet<u32> names = [] {
            UnorderedSet<u32> r;
            for (const char* n : {"and", "and_eq", "bitand", "bitor", "compl", "not", "not_eq", "or", "or_eq", "xor", "xor_eq"})
                r.insert(interner().intern(n));
            return r;
        }();
        if (body.kind < Tok::LParen || body.kind > Tok::Hash || !names.contains(name)) return 0;
        u32& s = alt_spellings[name];
        if (!s) {
            lx.strings.emplace_back(interner().name(name));
            s = u32(lx.strings.size());
        }
        return s;
    }
    Vec<Token>* dst;
    LexResult& lx;
    Shared<MacroTable> table;
    MacroTable& macros;
    Vec<u32> active;
    void push_active(u32 sym) {
        if (sym >= active.size()) active.resize(sym + 1 + sym / 2, 0);
        ++active[sym];
    }
    void pop_active(u32 sym) { --active[sym]; }
    bool is_active(u32 sym) const { return sym < active.size() && active[sym]; }
    enum : u8 { SufPainted = 0x40 };
    Vec<Unique<MacroArgs>> arg_frames;
    usize arg_depth = 0;
    MacroArgs& take_args() {
        if (arg_depth == arg_frames.size()) arg_frames.push_back(std::make_unique<MacroArgs>());
        MacroArgs& a = *arg_frames[arg_depth++];
        a.n = 0;
        return a;
    }
    void give_args() { --arg_depth; }
    Vec<Unique<Vec<Token>>> seq_frames;
    usize seq_depth = 0;
    Vec<Token>& take_seq() {
        if (seq_depth == seq_frames.size()) seq_frames.push_back(std::make_unique<Vec<Token>>());
        Vec<Token>& v = *seq_frames[seq_depth++];
        v.clear();
        return v;
    }
    void give_seq() { --seq_depth; }
    usize i = 0;
    u32 sym_va_args, sym_line, sym_file, sym_defined;
    enum { BCounter, BDate, BTime, BAssert, BHasCAttr, BHasCppAttr, BPragma, BHasAttr, BBaseFile, BIncludeLevel,
           BHasBuiltin };
    u32 builtin_syms[BHasBuiltin + 1];
    static i64 include_level(u32 at) {
        const Vec<LineMapEntry>* map = lex_options.line_map;
        const char* df = diag_file();
        Vec<StringView> open;
        for (usize k = 0; map && k < map->size() && (*map)[k].first <= at; ++k) {
            const String& f = (*map)[k].file;
            auto it = std::find(open.begin(), open.end(), StringView(f));
            if (f.empty() || (df && f == df)) open.clear();
            else if (it != open.end()) open.erase(it + 1, open.end());
            else open.push_back(f);
        }
        return i64(open.size());
    }
    bool is_macro_or_builtin(u32 sym) const {
        return needs_expansion_check(sym) || (in_condition && sym == sym_defined);
    }
    bool kw_macros = false;
    bool painted = false;
    bool args_closed = false;
    bool args_from_source = false;
    u32 kw_marker = 0;
    u32 macro_serial = 0;
    static bool is_keyword(Tok k) { return k >= Tok::KwInt && k <= Tok::KwNoexcept; }
    static u32 name_sym(const Token& t) {
        if (t.kind == Tok::Ident) return t.sym;
        return is_keyword(t.kind) ? u32(t.kind) - kw_base : ~0u;
    }
    template <class Seq>
    bool try_expand_keyword(const Token& t, const Seq& seq, usize& k) {
        Token u = t;
        u.kind = Tok::Ident;
        u.sym = u32(t.kind) - kw_base;
        return macros.contains(u.sym) && try_expand_from(u, seq, k);
    }
    struct LineState {
        String file;
        i64 delta = 0;
        String name;
    };
    Vec<LineState> line_states;
    Vec<Pair<u32, Pair<bool, Macro>>> pushed_macros;
    static StringView map_file(u32 line) {
        const LineMapEntry* e = line_map_find(lex_options.line_map, line);
        const char* df = diag_file();
        return e && !(df && e->file == df) ? StringView(e->file) : StringView();
    }
    LineState* line_state(StringView file) {
        for (LineState& st : line_states)
            if (st.file == file) return &st;
        return nullptr;
    }
    i64 next_counter = 0;
    u32 expansion_line = 0;
    u32 use_line(const Token& t) const {
        if (t.line <= expansion_line) return expansion_line;
        if (!program_files) return t.line;
        const LineMapEntry* e = line_map_find(lex_options.line_map, t.line);
        return e == line_map_find(lex_options.line_map, expansion_line) ? t.line : expansion_line;
    }
    bool exc_coro_body = false;
    bool exc_lib_body = false;
    bool strict_directives = false;
    bool use_filter = false;
    Vec<u8> maybe_macro;
    void note_name(u32 sym, u8 bit) {
        if (sym >= maybe_macro.size()) maybe_macro.resize(sym + 1 + sym / 2, 0);
        maybe_macro[sym] |= bit;
    }
    void note_macro(u32 sym) {
        if (use_filter) note_name(sym, 1);
    }

    Preprocessor(
        TokenSpan input, Vec<Token>& output, LexResult& l, const Shared<MacroTable>& t = nullptr
    )
        : in(input),
          dst(&output),
          lx(l),
          table(t ? t : initial_table(l)),
          macros(*table) {
        sym_va_args = interner().intern("__VA_ARGS__");
        sym_line = interner().intern("__LINE__");
        sym_file = interner().intern("__FILE__");
        sym_defined = interner().intern("defined");
        kw_marker = interner().intern("keyword macros");
        if (!t) {
            if (!macros.predefined) predefine_core();
            predefine_flags();
            if (!lx.deferred_macros.empty() && in.size()) {
                macros.text_line = lx.deferred_line;
                macros.add_text(lx.deferred_macros, lx, user_macros);
            }
        }
        kw_macros = macros.contains(kw_marker);
        for (usize k = 0; k <= BHasBuiltin; ++k) {
            static const char* const names[] = {"__COUNTER__", "__DATE__", "__TIME__", "assert", "__has_c_attribute",
                                                "__has_cpp_attribute", "_Pragma", "__has_attribute", "__BASE_FILE__",
                                                "__INCLUDE_LEVEL__", "__has_builtin"};
            builtin_syms[k] = interner().intern(names[k]);
        }
        if (in.size() > macros.size()) {
            use_filter = true;
            macros.for_each_name([&](u32 sym) { note_macro(sym); });
            note_builtin(sym_line);
            note_builtin(sym_file);
            for (u32 b : builtin_syms) note_builtin(b);
        }
    }
    static Shared<MacroTable> initial_table(LexResult& l) {
        if (l.predefined_macros) {
            auto t = std::static_pointer_cast<MacroTable>(std::move(l.predefined_macros));
            l.predefined_macros = nullptr;
            if (t->predefined == 1 + (lex_options.cxx ? 1 : 0) + (lex_options.strict_std ? 2 : 0)
                && !lex_options.cxx26 && !lex_options.contracts) {
                usize n = l.strings.size();
                l.strings.reserve(n + (t->str_to - t->str_from));
                for (u32 k = t->str_from; k < t->str_to; ++k) l.strings.push_back(l.strings[k]);
                for (MacroTable::Source& src : t->sources) src.str_base += u32(n) - t->str_from;
                return t;
            }
        }
        return std::make_shared<MacroTable>();
    }
    void note_builtin(u32 sym) { note_name(sym, 2); }
    bool needs_expansion_check(u32 sym) const { return !use_filter || (sym < maybe_macro.size() && maybe_macro[sym]); }

    static const Vec<Pair<String, String>>& inttypes_macros(bool binary = false) {
        auto list = [](InitList<const char*> convs) {
            Vec<Pair<String, String>> r;
            for (const char* c : convs) {
                for (String pre : {"PRI", "SCN"}) {
                    if (pre == "SCN" && (String(c) == "X" || String(c) == "B")) continue;
                    auto add = [&](const String& suf, const String& len) { r.push_back({pre + c + suf, len + c}); };
                    for (String kind : {"", "LEAST", "FAST"}) {
                        add(kind + "8", pre == "SCN" ? "hh" : "");
                        add(kind + "16", kind == "FAST" ? "l" : pre == "SCN" ? "h" : "");
                        add(kind + "32", kind == "FAST" ? "l" : "");
                        add(kind + "64", "l");
                    }
                    add("MAX", "l");
                    add("PTR", "l");
                }
            }
            return r;
        };
        static Vec<Pair<String, String>> v[2] = {list({"d", "i", "u", "x", "X", "o"}), list({"b", "B"})};
        return v[binary];
    }
    const HeaderInt* limit(u32 sym) const {
        static const u32 eval = interner().intern("FLT_EVAL_METHOD");
        if (sym == eval && !lex_options.cxx && !std::ranges::contains(lx.includes, "float.h")) return nullptr;
        const HeaderInt* c = pp_limit(sym);
        if (!c) return c;
        auto any_included = [&](InitList<StringView> hs) {
            return any_of(hs, [&](StringView h) { return std::ranges::contains(lx.includes, h); });
        };
        StringView n = c->n;
        if (n.starts_with("LOG_")) return any_included({"syslog.h", "sys/syslog.h"}) ? c : nullptr;
        if (n != "BYTE_ORDER" && n != "LITTLE_ENDIAN" && n != "BIG_ENDIAN" && n != "PDP_ENDIAN") return c;
        if (any_included({"endian.h", "machine/endian.h", "sys/types.h", "sys/param.h", "stdlib.h", "aio.h",
                "aliases.h", "arpa/inet.h", "arpa/nameser.h", "arpa/nameser_compat.h", "fts.h", "ftw.h", "ifaddrs.h",
                "lastlog.h", "link.h", "mqueue.h", "netdb.h", "net/ethernet.h", "net/if.h", "net/if_arp.h",
                "net/if_ppp.h", "net/if_shaper.h", "net/route.h", "netinet/ether.h", "netinet/icmp6.h",
                "netinet/if_ether.h", "netinet/if_fddi.h", "netinet/if_tr.h", "netinet/igmp.h", "netinet/in.h",
                "netinet/in_systm.h", "netinet/ip.h", "netinet/ip6.h", "netinet/ip_icmp.h", "netinet/tcp.h",
                "netinet/udp.h", "nss.h", "proc_service.h", "protocols/routed.h", "protocols/rwhod.h",
                "protocols/talkd.h", "protocols/timed.h", "re_comp.h", "regex.h", "resolv.h", "semaphore.h", "spawn.h",
                "termcap.h", "thread_db.h", "utmp.h", "sys/acct.h", "sys/bitypes.h", "sys/epoll.h", "sys/fsuid.h",
                "sys/gmon.h", "sys/mtio.h", "sys/procfs.h", "sys/profil.h", "sys/quota.h", "sys/random.h",
                "sys/sem.h", "sys/sendfile.h", "sys/socket.h", "sys/socketvar.h", "sys/soundcard.h", "sys/uio.h",
                "sys/xattr.h"}))
            return c;
        return lex_options.cxx
                && any_included({"complex.h", "math.h", "tgmath.h", "bits/stdc++.h", "algorithm", "barrier", "bitset",
                    "chrono", "cmath", "codecvt", "complex", "condition_variable", "cstdlib", "execution",
                    "filesystem", "flat_map", "flat_set", "format", "fstream", "future", "generator", "iomanip", "ios",
                    "iostream", "istream", "iterator", "locale", "memory", "ostream", "print", "queue", "random",
                    "ranges", "regex", "spanstream", "sstream", "stack", "stacktrace", "stdexcept", "stop_token",
                    "streambuf", "string", "syncstream", "system_error", "thread", "valarray"})
            ? c
            : nullptr;
    }
    static bool is_predefined(u32 sym) {
        static UnorderedSet<u32> set = [] {
            UnorderedSet<u32> r;
            for (auto& [n, _] : inttypes_macros()) r.insert(interner().intern(n));
            static const char* const names[] = {"__FTLC__", "__attribute__", "__attribute", "__extension__",
                "__restrict", "__restrict__", "restrict", "_Noreturn", "__inline", "__inline__", "__asm__", "__STDC__",
                "__const", "__const__", "__signed", "__signed__", "__volatile", "__volatile__", "__complex", "__real",
                "__imag",
                "__STDC_VERSION__", "__STDC_HOSTED__", "__cplusplus", "__FILE__", "__BASE_FILE__", "__COUNTER__",
                "__DATE__", "__TIME__", arch_int_macro, os_int_macro, "INT8_C", "INT16_C", "INT32_C", "INT64_C",
                "INTMAX_C", "UINT8_C", "UINT16_C", "UINT32_C", "UINT64_C", "UINTMAX_C", "__FTL_STRICT_STD",
                "FLT_EVAL_METHOD",
                "__ORDER_LITTLE_ENDIAN__", "__ORDER_BIG_ENDIAN__", "__ORDER_PDP_ENDIAN__", "__BYTE_ORDER__",
                "__CHAR_BIT__", "__LP64__", "_LP64", "__SIZEOF_SHORT__", "__SIZEOF_INT__", "__SIZEOF_LONG__",
                "__SIZEOF_LONG_LONG__", "__SIZEOF_POINTER__", "__SIZEOF_SIZE_T__", "__SIZEOF_FLOAT__",
                "__SIZEOF_DOUBLE__", "__SIZEOF_INT128__",
                "__STDCPP_DEFAULT_NEW_ALIGNMENT__", "__STDCPP_FLOAT16_T__", "__STDCPP_FLOAT32_T__", "__STDCPP_FLOAT64_T__",
                "__STDCPP_FLOAT128_T__", "__STDCPP_BFLOAT16_T__", "__STDCPP_THREADS__", "__cpp_exceptions", "__VERSION__", "__OPTIMIZE__", "__OPTIMIZE_SIZE__",
                "__ATOMIC_RELAXED", "__ATOMIC_CONSUME", "__ATOMIC_ACQUIRE", "__ATOMIC_RELEASE", "__ATOMIC_ACQ_REL",
                "__ATOMIC_SEQ_CST", "__STDC_ENDIAN_LITTLE__", "__STDC_ENDIAN_BIG__", "__STDC_ENDIAN_NATIVE__"};
            for (const char* n : names) r.insert(interner().intern(n));
            for (auto& [n, v] : cxx_feature_macros) r.insert(interner().intern(n));
            for (const char* text : {gnu_type_macros, gnu_compiler_macros, arch_macros, os_macros, gnu_float_macros,
                                     gnu_float_c(), gnu_double_c(false), gnu_ldbl_x87})
                for (const char* p = text; *p;) {
                    const char* e = p;
                    while (*e != ' ' && *e != '\n') ++e;
                    r.insert(interner().intern(StringView(p, usize(e - p))));
                    while (*e && *e++ != '\n') {}
                    p = e;
                }
            for (const char* n : gnu_lang_macro_names) r.insert(interner().intern(n));
            return r;
        }();
        return set.contains(sym);
    }
    void int_macro(const char* n, i64 v, bool long_lit = false) {
        Macro m;
        Token t{};
        t.kind = Tok::IntLit;
        t.ival = v;
        t.suffix = long_lit || v > 0x7fffffff ? SufLong : 0;
        m.body.push_back(t);
        macros[interner().intern(n)] = std::move(m);
    }
    void gnu_source(u32 name) {
        static const u32 want = interner().intern("_GNU_SOURCE");
        if (name == want && !lex_options.cxx && std::ranges::contains(lx.includes, "string.h"))
            text_macros("strerror_r __ftl_strerror_gnu\n", true);
    }
    void floatn_limits(u32 name) {
        static const u32 want = interner().intern("__STDC_WANT_IEC_60559_TYPES_EXT__");
        if (name != want || lex_options.cxx || !std::ranges::contains(lx.includes, "float.h")) return;
        String text;
        static const char* const fields[][2] = {{"MANT_DIG", "MANT_DIG"}, {"DIG", "DIG"}, {"MIN_EXP", "MIN_EXP"},
            {"MIN_10_EXP", "MIN_10_EXP"}, {"MAX_EXP", "MAX_EXP"}, {"MAX_10_EXP", "MAX_10_EXP"}, {"MAX", "MAX"},
            {"EPSILON", "EPSILON"}, {"MIN", "MIN"}, {"DECIMAL_DIG", "DECIMAL_DIG"}, {"TRUE_MIN", "DENORM_MIN"},
            {"NORM_MAX", "NORM_MAX"}};
        static const char* const types[][3] = {{"FLT32_", "__FLT32_", "f"}, {"FLT64_", "__FLT64_", ""},
            {"FLT32X_", "__FLT32X_", ""}, {"FLT64X_", "__LDBL_", "l"},
            {"FLT16_", "__FLT16_", "f16"}, {"FLT128_", "__FLT128_", "f128"}};
        for (const auto& t : types) {
            for (const auto& f : fields) text += String(t[0]) + f[0] + " " + t[1] + f[1] + "__\n";
            if (c_stdc_version > 201710) text += String(t[0]) + "SNAN (__builtin_nans" + t[2] + " (\"\"))\n";
        }
        text_macros(text.c_str(), true);
    }
    void fn_macros(StringView text) {
        for (usize at = 0; at < text.size();) {
            usize nl = min(text.find('\n', at), text.size());
            usize open = text.find('(', at), close = text.find(')', open);
            Macro m;
            m.function_like = true;
            for (usize k = open + 1; k < close;) {
                usize e = min(text.find(',', k), close);
                StringView p = text.substr(k, e - k);
                while (p.starts_with(' ')) p.remove_prefix(1);
                m.params.push_back(interner().intern(p));
                k = e + 1;
            }
            Vec<Token> raw;
            RawLexer rl(text.substr(close + 1, nl - close - 1), lx, raw);
            rl.run();
            for (const Token& t : raw)
                if (t.kind != Tok::Eof) m.body.push_back(t);
            if (!m.body.empty()) m.body[0].line_start = false;
            macros[interner().intern(text.substr(at, open - at))] = std::move(m);
            at = nl + 1;
        }
    }
    void text_macros(const char* text, bool note = false) {
        Vec<Token> raw;
        RawLexer rl(StringView(text), lx, raw);
        rl.run();
        Macro* m = nullptr;
        for (const Token& t : raw) {
            if (t.kind == Tok::Eof) break;
            if (t.line_start) {
                m = &macros[t.sym];
                *m = Macro{};
                if (note) note_macro(t.sym);
            } else {
                m->body.push_back(t);
            }
        }
    }
    void define_inttypes_macros(bool binary = false) {
        for (auto& [n, v] : inttypes_macros(binary)) {
            Macro m;
            Token t{};
            t.kind = Tok::StrLit;
            t.str = u32(lx.strings.size());
            lx.strings.push_back(v);
            m.body.push_back(t);
            macros[interner().intern(n)] = std::move(m);
        }
    }
    static constexpr const char* avx512_imm_macros =
    "__ftl_vkk1(__ftl_RT, __ftl_E, __ftl_c_arg, __ftl_N, __ftl_a_arg) ({ __ftl_RT __ftl_c_ = (__ftl_c_arg); __ftl_RT __ftl_a_ = (__ftl_a_arg); __ftl_RT r; __builtin_ftl_vopk(__FTL_EUN | __FTL_KM | (__ftl_E), &r, &__ftl_a_, &__ftl_a_, &__ftl_a_, (__ftl_N), &__ftl_c_); r; })\n"
    "__ftl_vkk2(__ftl_RT, __ftl_E, __ftl_c_arg, __ftl_N, __ftl_a_arg, __ftl_b_arg) ({ __ftl_RT __ftl_c_ = (__ftl_c_arg); __ftl_RT __ftl_a_ = (__ftl_a_arg); __ftl_RT __ftl_b_ = (__ftl_b_arg); __ftl_RT r; __builtin_ftl_vopk(__FTL_KM | (__ftl_E), &r, &__ftl_a_, &__ftl_b_, &__ftl_b_, (__ftl_N), &__ftl_c_); r; })\n"
    "_mm512_roundscale_ps(a, n) __ftl_vk1(__m512, __m512, __FTL_Z | 0 | __FTL_E3A(0x08) | __FTL_EIMM((int)(n)), a)\n"
    "_mm512_mask_roundscale_ps(s, k, a, n) __ftl_vkk1(__m512, __FTL_Z | 0 | __FTL_E3A(0x08) | __FTL_EIMM((int)(n)), s, k, a)\n"
    "_mm512_maskz_roundscale_ps(k, a, n) __ftl_vkk1(__m512, __FTL_Z | __FTL_KZ | 0 | __FTL_E3A(0x08) | __FTL_EIMM((int)(n)), a, k, a)\n"
    "_mm512_floor_ps(a) _mm512_roundscale_ps(a, 1)\n"
    "_mm512_ceil_ps(a) _mm512_roundscale_ps(a, 2)\n"
    "_mm512_permute_ps(a, n) __ftl_vk1(__m512, __m512, __FTL_Z | 0 | __FTL_E3A(0x04) | __FTL_EIMM((int)(n)), a)\n"
    "_mm512_shuffle_ps(a, b, n) __ftl_vk2(__m512, __m512, __FTL_Z | __FTL_NP | 0xC6 | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm512_mask_shuffle_ps(s, k, a, b, n) __ftl_vkk2(__m512, __FTL_Z | __FTL_NP | 0xC6 | __FTL_EIMM((int)(n)), s, k, a, b)\n"
    "_mm512_maskz_shuffle_ps(k, a, b, n) __ftl_vkk2(__m512, __FTL_Z | __FTL_KZ | __FTL_NP | 0xC6 | __FTL_EIMM((int)(n)), a, k, a, b)\n"
    "_mm512_shuffle_f32x4(a, b, n) __ftl_vk2(__m512, __m512, __FTL_Z | 0 | __FTL_E3A(0x23) | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm512_mask_shuffle_f32x4(s, k, a, b, n) __ftl_vkk2(__m512, __FTL_Z | 0 | __FTL_E3A(0x23) | __FTL_EIMM((int)(n)), s, k, a, b)\n"
    "_mm512_maskz_shuffle_f32x4(k, a, b, n) __ftl_vkk2(__m512, __FTL_Z | __FTL_KZ | 0 | __FTL_E3A(0x23) | __FTL_EIMM((int)(n)), a, k, a, b)\n"
    "_mm256_range_ps(a, b, n) __ftl_vk2(__m256, __m256, __FTL_VL256 | 0 | __FTL_E3A(0x50) | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm_range_ps(a, b, n) __ftl_vk2(__m128, __m128, __FTL_EV | 0 | __FTL_E3A(0x50) | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm512_roundscale_pd(a, n) __ftl_vk1(__m512d, __m512d, __FTL_Z | __FTL_W | __FTL_E3A(0x09) | __FTL_EIMM((int)(n)), a)\n"
    "_mm512_mask_roundscale_pd(s, k, a, n) __ftl_vkk1(__m512d, __FTL_Z | __FTL_W | __FTL_E3A(0x09) | __FTL_EIMM((int)(n)), s, k, a)\n"
    "_mm512_maskz_roundscale_pd(k, a, n) __ftl_vkk1(__m512d, __FTL_Z | __FTL_KZ | __FTL_W | __FTL_E3A(0x09) | __FTL_EIMM((int)(n)), a, k, a)\n"
    "_mm512_floor_pd(a) _mm512_roundscale_pd(a, 1)\n"
    "_mm512_ceil_pd(a) _mm512_roundscale_pd(a, 2)\n"
    "_mm512_permute_pd(a, n) __ftl_vk1(__m512d, __m512d, __FTL_Z | __FTL_W | __FTL_E3A(0x05) | __FTL_EIMM((int)(n)), a)\n"
    "_mm512_shuffle_pd(a, b, n) __ftl_vk2(__m512d, __m512d, __FTL_Z | __FTL_W | 0xC6 | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm512_mask_shuffle_pd(s, k, a, b, n) __ftl_vkk2(__m512d, __FTL_Z | __FTL_W | 0xC6 | __FTL_EIMM((int)(n)), s, k, a, b)\n"
    "_mm512_maskz_shuffle_pd(k, a, b, n) __ftl_vkk2(__m512d, __FTL_Z | __FTL_KZ | __FTL_W | 0xC6 | __FTL_EIMM((int)(n)), a, k, a, b)\n"
    "_mm512_shuffle_f64x2(a, b, n) __ftl_vk2(__m512d, __m512d, __FTL_Z | __FTL_W | __FTL_E3A(0x23) | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm512_mask_shuffle_f64x2(s, k, a, b, n) __ftl_vkk2(__m512d, __FTL_Z | __FTL_W | __FTL_E3A(0x23) | __FTL_EIMM((int)(n)), s, k, a, b)\n"
    "_mm512_maskz_shuffle_f64x2(k, a, b, n) __ftl_vkk2(__m512d, __FTL_Z | __FTL_KZ | __FTL_W | __FTL_E3A(0x23) | __FTL_EIMM((int)(n)), a, k, a, b)\n"
    "_mm256_range_pd(a, b, n) __ftl_vk2(__m256d, __m256d, __FTL_VL256 | __FTL_W | __FTL_E3A(0x50) | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm_range_pd(a, b, n) __ftl_vk2(__m128d, __m128d, __FTL_EV | __FTL_W | __FTL_E3A(0x50) | __FTL_EIMM((int)(n)), a, b)\n"
    "_mm512_mask_cmp_ps_mask(k, a, b, p) ((__mmask16)((k) & _mm512_cmp_ps_mask(a, b, p)))\n"
    "_mm512_mask_cmp_pd_mask(k, a, b, p) ((__mmask8)((k) & _mm512_cmp_pd_mask(a, b, p)))\n"
    "_mm512_permutex_pd(a, n) __ftl_vk1(__m512d, __m512d, __FTL_Z | __FTL_W | __FTL_E3A(0x01) | __FTL_EIMM((int)(n)), a)\n";
    static constexpr const char* alt_token_macros =
        "and &&\nand_eq &=\nbitand &\nbitor |\ncompl ~\nnot !\nnot_eq !=\nor ||\nor_eq |=\nxor ^\nxor_eq ^=\n";
    void predefine_core() {
        if constexpr (target_has_x86_vector_ops) fn_macros(avx512_imm_macros);
        fn_macros("CMSG_ALIGN(len) (((len) + 7) & ~7ul)\n"
                      "CMSG_SPACE(len) (CMSG_ALIGN(len) + CMSG_ALIGN(sizeof(struct cmsghdr)))\n"
                      "CMSG_LEN(len) (CMSG_ALIGN(sizeof(struct cmsghdr)) + (len))\n"
                      "CMSG_DATA(c) ((unsigned char*)((struct cmsghdr*)(c) + 1))\n"
                      "CMSG_FIRSTHDR(m) ((m)->msg_controllen >= sizeof(struct cmsghdr) ? (struct cmsghdr*)(m)->msg_control : (struct cmsghdr*)0)\n"
                      "CMSG_NXTHDR(m, c) __ftl_cmsg_nxthdr(m, c)\n");
        if (lex_options.cxx) define_inttypes_macros();
        for (const char* n : {"__extension__", "_Noreturn"}) macros[interner().intern(n)] = Macro{};
        if (lex_options.cxx) text_macros("__decltype decltype\n");
        if (lex_options.cxx) text_macros(alt_token_macros);
        text_macros("__restrict __ftl_restrict\n__restrict__ __ftl_restrict\n");
        if (!lex_options.cxx) text_macros("restrict __ftl_restrict\n");
        text_macros("PTHREAD_MUTEX_INITIALIZER {0}\nPTHREAD_COND_INITIALIZER {0}\nPTHREAD_RWLOCK_INITIALIZER {0}\n");
        for (const char* pre : {"", "__"})
            fn_macros(String(pre) + "INT8_C(__x) __x\n" + pre + "INT16_C(__x) __x\n" + pre + "INT32_C(__x) __x\n" + pre
                + "INT64_C(__x) __x ## L\n" + pre + "INTMAX_C(__x) __x ## L\n" + pre + "UINT8_C(__x) __x\n" + pre
                + "UINT16_C(__x) __x\n" + pre + "UINT32_C(__x) __x ## U\n" + pre + "UINT64_C(__x) __x ## UL\n" + pre
                + "UINTMAX_C(__x) __x ## UL\n");
        int_macro("__STDC_HOSTED__", 1);
        int_macro("__STDC_EMBED_NOT_FOUND__", 0);
        int_macro("__STDC_EMBED_FOUND__", 1);
        int_macro("__STDC_EMBED_EMPTY__", 2);
        int_macro("__FTLC__", 1);
        int_macro("__FTLC_LOAD__", 1);
        int_macro(arch_int_macro, 1);
        int_macro(os_int_macro, 1);
        int_macro("FLT_EVAL_METHOD", 0);
        int_macro("__ORDER_LITTLE_ENDIAN__", 1234);
        if (!lex_options.cxx) {
            int_macro("__STDC_ENDIAN_LITTLE__", 1234);
            int_macro("__STDC_ENDIAN_BIG__", 4321);
            int_macro("__STDC_ENDIAN_NATIVE__", 1234);
        }
        int_macro("__ORDER_BIG_ENDIAN__", 4321);
        int_macro("__ORDER_PDP_ENDIAN__", 3412);
        int_macro("__BYTE_ORDER__", 1234);
        int_macro("__CHAR_BIT__", 8);
        if (target_lp64) {
            int_macro("__LP64__", 1);
            int_macro("_LP64", 1);
        }
        int_macro("__SIZEOF_SHORT__", 2);
        int_macro("__SIZEOF_INT__", 4);
        int_macro("__SIZEOF_LONG__", target_long_size);
        int_macro("__SIZEOF_LONG_LONG__", 8);
        int_macro("__SIZEOF_POINTER__", target_ptr_size);
        int_macro("__SIZEOF_SIZE_T__", target_long_size);
        int_macro("__SIZEOF_FLOAT__", 4);
        int_macro("__SIZEOF_DOUBLE__", 8);
        int_macro("__SIZEOF_INT128__", 16);
        static const char* const orders[] = {"__ATOMIC_RELAXED", "__ATOMIC_CONSUME", "__ATOMIC_ACQUIRE",
            "__ATOMIC_RELEASE", "__ATOMIC_ACQ_REL", "__ATOMIC_SEQ_CST"};
        for (int i = 0; i < 6; ++i) int_macro(orders[i], i);
        if (lex_options.cxx) {
            for (auto [n, v] : InitList<Pair<const char*, i64>>{{"__cpp_constexpr", 201304},
                    {"__cpp_decltype", 200707}, {"__cpp_lambdas", 200907}, {"__cpp_rvalue_references", 200610},
                    {"__cpp_variadic_templates", 200704}, {"__cpp_user_defined_literals", 200809},
                    {"__cpp_alias_templates", 200704}, {"__cpp_delegating_constructors", 200604},
                    {"__cpp_inheriting_constructors", 200802}, {"__cpp_raw_strings", 200710},
                    {"__cpp_unicode_literals", 200710}, {"__cpp_initializer_lists", 200806},
                    {"__cpp_static_assert", 201411}, {"__cpp_generic_lambdas", 201304},
                    {"__cpp_variable_templates", 201304}, {"__cpp_return_type_deduction", 201304},
                    {"__cpp_aggregate_bases", 201603}, {"__cpp_if_constexpr", 201606},
                    {"__cpp_binary_literals", 201304}, {"__cpp_init_captures", 201304},
                    {"__cpp_decltype_auto", 201304}, {"__cpp_aggregate_nsdmi", 201304},
                    {"__cpp_structured_bindings", 201606}, {"__cpp_fold_expressions", 201603},
                    {"__cpp_deduction_guides", 201703}, {"__cpp_inline_variables", 201606},
                    {"__cpp_guaranteed_copy_elision", 201606}, {"__cpp_capture_star_this", 201603},
                    {"__cpp_hex_float", 201603}, {"__cpp_nested_namespace_definitions", 201411},
                    {"__cpp_size_t_suffix", 202011}, {"__cpp_digit_separators", 201309},
                    {"__cpp_unicode_characters", 201411}})
                int_macro(n, v, true);
            int_macro("__cpp_lib_ranges", 201911, true);
            int_macro("__cpp_exceptions", 199711, true);
            for (auto& [n, v] : cxx_feature_macros) int_macro(n, v, true);
            if (lex_options.contracts) int_macro("__cpp_contracts", 202502, true);
            if (lex_options.contracts && lex_options.cxx26) {
                int_macro("__cpp_lib_contracts", 202502, true);
                int_macro("__cpp_lib_replaceable_contract_violation_handler", 202603, true);
            }
            if (lex_options.cxx26) {
                int_macro("__cpp_lib_constrained_equality", 202403, true);
                int_macro("__cpp_lib_saturation_arithmetic", 202603, true);
                int_macro("__cpp_lib_tuple_like", 202311, true);
            } else {
                int_macro("__cpp_lib_tuple_like", 202207, true);
            }
        }
        if (lex_options.strict_std) int_macro("__FTL_STRICT_STD", 1);
        text_macros("__VERSION__ \"ftlc\"\n");
        for (const char* text : {gnu_type_macros, gnu_compiler_macros, arch_macros, os_macros, gnu_float_macros})
            text_macros(text);
        text_macros(gnu_double_c(lex_options.cxx));
        text_macros(gnu_float_c());
        macros.ldbl = ldbl_kind(), text_macros(macros.ldbl == 1 ? gnu_ldbl_x87 : gnu_ldbl_double());
        if (!lex_options.cxx) int_macro("__BITINT_MAXWIDTH__", 128);
        int_macro("__STDC_IEC_559__", 1);
        int_macro("__STDC_IEC_559_COMPLEX__", 1);
        int_macro("__STDC_UTF_16__", 1);
        int_macro("__STDC_UTF_32__", 1);
        int_macro("__STDC_ISO_10646__", 201706, true);
        if (!lex_options.cxx) {
            int_macro("__bool_true_false_are_defined", 1);
            text_macros("_Noreturn __attribute__((noreturn))\n");
        }
        if (lex_options.cxx) {
            int_macro("__GNUG__", 16);
            int_macro("__EXCEPTIONS", 1);
            int_macro("__GXX_RTTI", 1);
            int_macro("__GXX_WEAK__", 1);
            int_macro("__GXX_EXPERIMENTAL_CXX0X__", 1);
            int_macro("__STDC__", 1);
            int_macro("__STDCPP_DEFAULT_NEW_ALIGNMENT__", 16);
            for (const char* n : {"__STDCPP_FLOAT16_T__", "__STDCPP_FLOAT32_T__", "__STDCPP_FLOAT64_T__",
                                  "__STDCPP_FLOAT128_T__", "__STDCPP_BFLOAT16_T__"})
                int_macro(n, 1);
            if (target_has_threads)
                int_macro("__STDCPP_THREADS__", 1);
            int_macro("__cplusplus", lex_options.cxx26 ? 202400 : 202302, true);
        } else {
            int_macro("__GNUC_STDC_INLINE__", 1);
            int_macro("__STDC__", 1);
            int_macro("__STDC_VERSION__", 202311, true);
        }
        text_macros("__inline inline\n__inline__ inline\n__const const\n__const__ const\n__signed signed\n"
                    "__signed__ signed\n__volatile volatile\n__volatile__ volatile\n__complex __complex__\n"
                    "__real __real__\n__imag __imag__\n");
    }
    static u8 ldbl_kind() {
        return x87_long_double ? 1 : 2;
    }
    void predefine_flags() {
        if (x87_long_double) int_macro("__FTL_X87_LONG_DOUBLE", 1);
        if (!lex_options.cxx && gnu89_inline) {
            macros.erase(interner().intern("__GNUC_STDC_INLINE__"));
            int_macro("__GNUC_GNU_INLINE__", 1);
        }
        if (!lex_options.cxx && c_stdc_version != 202311) {
            u32 sym = interner().intern("__STDC_VERSION__");
            if (c_stdc_version) int_macro("__STDC_VERSION__", c_stdc_version), macros[sym].body[0].suffix = SufLong;
            else macros.erase(sym);
            if (c_stdc_version < 199901) macros.erase(interner().intern("restrict"));
        }
        if (lex_options.optimize) int_macro("__OPTIMIZE__", 1);
        if (lex_options.optimize_size) int_macro("__OPTIMIZE_SIZE__", 1);
        if (!lex_options.optimize) int_macro("__NO_INLINE__", 1);
        if (macros.ldbl != ldbl_kind()) text_macros(x87_long_double ? gnu_ldbl_x87 : gnu_ldbl_double());
        auto included = [&](const char* h) { return std::ranges::contains(lx.includes, h); };
        if (!lex_options.cxx && included("iso646.h")) text_macros(alt_token_macros);
        if (lex_options.cxx && (included("stdbool.h") || included("cstdbool")))
            int_macro("__bool_true_false_are_defined", 1);
        if (lex_options.cxx && (included("signal.h") || included("csignal")))
            text_macros("SIGSTKSZ " "sysconf(250)\n" "MINSIGSTKSZ SIGSTKSZ\n");
        if (lex_options.cxx && (included("inttypes.h") || included("cinttypes"))) define_inttypes_macros(true);
        if (lex_options.cxx && included("stdatomic.h"))
            fn_macros("_Atomic(__x)std::atomic<__x>\n");
        if (included("netdb.h")) text_macros("h_addr h_addr_list[0]\n");
        if (included("netinet/in.h") || included("arpa/inet.h") || included("netdb.h"))
            text_macros("IN6ADDR_ANY_INIT { { 0 } }\nIN6ADDR_LOOPBACK_INIT { { 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1 } }\n");
        if (!lex_options.cxx) {
            auto hide = [&](const char* n) { macros.erase(interner().intern(n)); };
            if (included("inttypes.h")) define_inttypes_macros(), define_inttypes_macros(true);
            if (!included("stdint.h") && !included("inttypes.h"))
                for (const char* n : {"INT8_C", "INT16_C", "INT32_C", "INT64_C", "INTMAX_C", "UINT8_C", "UINT16_C",
                                      "UINT32_C", "UINT64_C", "UINTMAX_C"})
                    hide(n);
            if (!included("float.h")) hide("FLT_EVAL_METHOD");
            if (!included("stdbool.h")) hide("__bool_true_false_are_defined");
            if (!included("pthread.h"))
                for (const char* n : {"PTHREAD_MUTEX_INITIALIZER", "PTHREAD_COND_INITIALIZER", "PTHREAD_RWLOCK_INITIALIZER"})
                    hide(n);
            if (included("stdckdint.h")) int_macro("__STDC_VERSION_STDCKDINT_H__", 202311);
            if (included("stdbit.h")) int_macro("__STDC_VERSION_STDBIT_H__", 202311);
            if (included("stdnoreturn.h")) text_macros("noreturn _Noreturn\n");
            if (c_before_c23 && included("stdalign.h"))
                text_macros("alignas _Alignas\nalignof _Alignof\n__alignas_is_defined 1\n__alignof_is_defined 1\n");
            if (c_before_c23 && included("threads.h")) text_macros("thread_local _Thread_local\n");
            if (included("stdatomic.h"))
                text_macros(
                    "atomic_int_least8_t _Atomic signed char\natomic_uint_least8_t _Atomic unsigned char\n"
                    "atomic_int_least16_t _Atomic short\natomic_uint_least16_t _Atomic unsigned short\n"
                    "atomic_int_least32_t _Atomic int\natomic_uint_least32_t _Atomic unsigned int\n"
                    "atomic_int_least64_t _Atomic long\natomic_uint_least64_t _Atomic unsigned long\n"
                    "atomic_int_fast8_t _Atomic signed char\natomic_uint_fast8_t _Atomic unsigned char\n"
                    "atomic_int_fast16_t _Atomic long\natomic_uint_fast16_t _Atomic unsigned long\n"
                    "atomic_int_fast64_t _Atomic long\natomic_uint_fast64_t _Atomic unsigned long\n"
                    "atomic_uint_fast32_t _Atomic unsigned long\n");
        }
        header_gated_macros(included, [&](const char* t) { text_macros(t); }, [&](StringView t) { fn_macros(t); },
                            [&](const char* n, i64 v) { int_macro(n, v); });
    }

    bool at_line_end() const { return in[i].kind == Tok::Eof || in[i].line_start; }
    void skip_line() { while (!at_line_end()) ++i; }
    StringView directive_str() const {
        u32 n = at_line_end() ? ~0u : name_sym(in[i]);
        return n == ~0u ? StringView() : interner().name(n);
    }

    String spell(const Token& t) const { return spell_text(lx, t); }
    usize spelled_size(const Token& t) {
        if (t.kind == Tok::PluginLit) return lx.lits[t.str].spelling.size();
        if (t.kind == Tok::Ident) return t.spelling ? lx.strings[t.spelling - 1].size() : interner().name(t.sym).size();
        if (is_keyword(t.kind)) return interner().name(u32(t.kind) - kw_base).size();
        if (t.kind >= Tok::LParen && t.kind <= Tok::Hash) return t.suffix == SufDigraph ? 2 : std::strlen(token_name(t.kind));
        if (t.kind == Tok::PPNumber) return lx.strings[t.str].size();
        if (t.spelling && (t.kind != Tok::IntLit || !(t.suffix & SufBitInt))
            && (t.kind == Tok::IntLit || t.kind == Tok::FloatLit || t.kind == Tok::CharLit || t.kind == Tok::StrLit))
            return lx.strings[t.spelling - 1].size();
        if (t.kind == Tok::IntLit) {
            u64 v = t.ival < 0 ? u64{0} - u64(t.ival) : u64(t.ival);
            usize n = t.ival < 0 ? 2 : 1;
            for (; v >= 10; v /= 10) ++n;
            if (t.suffix & SufUnsigned) ++n;
            if (t.suffix & SufLong) n += t.suffix & SufLongLong ? 2 : 1;
            return n;
        }
        return spell(t).size();
    }
    bool gap(const Token& a, const Token& b) { return b.line != a.line || b.col > a.col + spelled_size(a); }
    static bool udl_suffix_of(const Vec<Token>& arg, usize k) {
        if (k == 0 || arg[k].kind != Tok::Ident || arg[k].line != arg[k - 1].line || arg[k].col != arg[k - 1].col)
            return false;
        Tok p = arg[k - 1].kind;
        return (p == Tok::StrLit || p == Tok::CharLit || p == Tok::IntLit || p == Tok::FloatLit)
            && interner().name(arg[k].sym).starts_with("operator\"\"");
    }
    Token stringify(const Vec<Token>& arg, const Token& at) {
        String s;
        for (usize k = 0; k < arg.size(); ++k) {
            bool suffix = udl_suffix_of(arg, k);
            if (k > 0 && !suffix && arg[k].space) s += ' ';
            if (suffix) {
                s += interner().name(arg[k].sym).substr(10);
            } else if (arg[k].kind == Tok::PluginLit) {
                s += lx.lits[arg[k].str].spelling;
                k += lx.lits[arg[k].str].ntok;
            } else {
                s += spell(arg[k]);
            }
        }
        Token t = at;
        t.kind = Tok::StrLit;
        t.suffix = 0;
        t.spelling = 0;
        if (any_of(arg, [&](const Token& a) { return stray_backslash(a) || ucn_ident(a); }))
            if (stringify_escaped(s, t)) return t;
        t.str = u32(lx.strings.size());
        lx.strings.push_back(std::move(s));
        return t;
    }
    bool ucn_ident(const Token& a) const {
        return a.kind == Tok::Ident && a.spelling && a.spelling <= lx.strings.size()
            && lx.strings[a.spelling - 1].find('\\') != String::npos;
    }
    bool stray_backslash(const Token& a) const {
        return a.kind == Tok::PluginLit && !lx.lits[a.str].plugin && lx.lits[a.str].spelling == "\\";
    }
    bool stringify_escaped(const String& s, Token& t) {
        String src = "\"";
        bool in = false;
        char q = 0;
        for (usize c = 0; c < s.size(); ++c) {
            char ch = s[c];
            if (!in) {
                in = ch == '"' || ch == '\'';
                q = ch;
            } else if (ch == '\\' && c + 1 < s.size()) {
                src += "\\\\";
                ch = s[++c];
                if (ch == '\\' || ch == '"') src += '\\';
                src += ch;
                continue;
            } else if (ch == q) {
                in = false;
            }
            if (ch == '"') src += '\\';
            src += ch;
        }
        usize tail = 0;
        while (tail < src.size() && src[src.size() - 1 - tail] == '\\') ++tail;
        if (in || tail % 2) return false;
        src += '"';
        Vec<Token> toks;
        lex_code(src, t.loc(), lx, toks);
        if (toks.size() != 1 || toks[0].kind != Tok::StrLit) return false;
        t.str = toks[0].str;
        t.spelling = u32(lx.strings.size()) + 1;
        lx.strings.push_back(std::move(src));
        return true;
    }
    Token paste(const Token& a, const Token& b) {
        if (b.kind == Tok::StrLit && b.suffix == 0 && a.kind == Tok::Ident) {
            StringView n = interner().name(a.sym);
            if (n == "L" || n == "u" || n == "U" || n == "u8") {
                Token t = b;
                t.spelling = 0;
                t.line = a.line, t.col = a.col;
                t.suffix = n == "u8" ? SufStr8 : SufWide | (n == "u" ? SufChar16 : n == "U" ? SufChar32 : 0);
                if (b.spelling && n != "u8") {
                    Vec<Token> toks;
                    lex_code(String(n) + lx.strings[b.spelling - 1], t.loc(), lx, toks);
                    if (toks.size() == 1 && toks[0].kind == Tok::StrLit) t.str = toks[0].str;
                }
                return t;
            }
        }
        String s = spell(a) + spell(b);
        Token t = a;
        t.spelling = 0;
        if (ucn_ident(a) || ucn_ident(b) || (!s.empty() && u8(s[0]) >= 0x80)) {
            Vec<Token> toks;
            lex_code(s, t.loc(), lx, toks);
            if (toks.size() == 1 && toks[0].kind == Tok::Ident) {
                t.kind = Tok::Ident;
                t.sym = toks[0].sym;
                t.suffix &= u8(~SufPainted);
                if (s.find('\\') != String::npos) {
                    t.spelling = u32(lx.strings.size()) + 1;
                    lx.strings.push_back(std::move(s));
                }
                lx.pasted_syms.push_back(t.sym);
                return t;
            }
        }
        if (!s.empty() && is_id_start(s[0]) && std::ranges::all_of(s, [](char c) { return is_id_char(c); })) {
            u32 sym = interner().intern(s);
            if (sym >= first_non_keyword_sym()) lx.pasted_syms.push_back(sym);
            if (sym < first_non_keyword_sym()) t.kind = static_cast<Tok>(kw_base + sym);
            else {
                t.kind = Tok::Ident;
                t.sym = sym;
                t.suffix &= u8(~SufPainted);
            }
        } else if (!s.empty() && (is_digit(s[0]) || (s[0] == '.' && s.size() > 1 && is_digit(s[1]))) && pp_number(s)) {
            t.kind = Tok::PPNumber;
            t.suffix = 0;
            t.str = u32(lx.strings.size());
            lx.strings.push_back(std::move(s));
        } else if (s == "##" || s == "%:%:") {
            t.kind = Tok::Hash;
            t.suffix = s[0] == '#' ? SufHashHash : u8(SufHashHash) | SufDigraph;
        } else {
            for (int k = int(Tok::LParen); k <= int(Tok::Ellipsis); ++k)
                if (s == token_name(static_cast<Tok>(k))) {
                    t.kind = static_cast<Tok>(k);
                    t.suffix = 0;
                    return t;
                }
            return pasted_other(a, b, s);
        }
        return t;
    }
    static bool pp_number(StringView s) {
        for (usize i = 1; i < s.size(); ++i) {
            char c = s[i];
            if (is_id_char(c) || c == '.' || u8(c) >= 0x80) continue;
            if ((c == '+' || c == '-') && std::strchr("eEpP", s[i - 1])) continue;
            if (c == '\'' && i + 1 < s.size() && is_id_char(s[i + 1])) continue;
            return false;
        }
        return true;
    }
    [[gnu::noinline]] Token pasted_other(const Token& a, const Token& b, const String& s) {
        Vec<Token> toks;
        if (!s.empty()) lex_code(s, a.loc(), lx, toks);
        bool two = toks.size() == 2 && lex_options.cxx && (s == "<=>" || s == "->*" || s == ".*");
        two |= toks.size() == 2 && toks[1].kind == Tok::Ident
            && interner().name(toks[1].sym).starts_with("operator\"\"");
        if (toks.size() != 1 && !two)
            fatal(a.loc(), "pasting \"{}\" and \"{}\" does not give a valid preprocessing token", spell(a),
                  spell(b));
        for (Token& t : toks) t.line = a.line, t.col = a.col, t.space = false, t.line_start = a.line_start;
        toks[0].space = a.space;
        pasted_two = two;
        if (two) pasted_second = toks[1];
        return toks[0];
    }
    Token pasted_second{};

    struct CondValue {
        i64 v;
        bool u;
    };
    Vec<Token> cond_toks;
    usize cond_pos = 0;
    int cond_unevaluated = 0;
    bool ce_check = false;
    bool in_condition = false;
    bool pasted_two = false;
    SrcLoc ce_at;
    i64 pp_const_expr(Vec<Token> ex, SrcLoc at) {
        Vec<Token> outer = std::move(cond_toks);
        usize pos = cond_pos;
        SrcLoc outer_at = ce_at;
        cond_toks = std::move(ex), cond_pos = 0, ce_at = at;
        i64 v = ce_expr(-1).v;
        if (cond_pos != cond_toks.size()) ce_error(cond_pos, "#embed limit() expects an integer constant expression");
        cond_toks = std::move(outer), cond_pos = pos, ce_at = outer_at;
        return v;
    }
    [[noreturn, gnu::noinline]] void ce_error(usize k, const String& msg) {
        SrcLoc at = k < cond_toks.size() ? cond_toks[k].loc() : ce_at;
        if (at.line == 0) at = ce_at;
        fatal(at, "{}", msg);
    }
    CondValue ce_primary() {
        if (stack_low()) stack_overflow(ce_at);
        if (cond_pos >= cond_toks.size()) {
            if (!ce_check) return {0, false};
            if (cond_toks.empty()) ce_error(cond_pos, "#if with no expression");
            ce_error(cond_pos, "operator '" + spell(cond_toks[cond_pos - 1]) + "' has no right operand");
        }
        const Token& t = cond_toks[cond_pos++];
        switch (t.kind) {
            case Tok::IntLit:
                if (t.suffix & (SufChar16 | SufChar32)) [[unlikely]] {
                    u8 w = t.suffix & (SufChar16 | SufChar32);
                    if (w == (SufChar16 | SufChar32) && arch_info.wchar_signed) return {i32(t.ival), false};
                    return {w == SufChar16 ? i64(u16(t.ival)) : i64(u32(t.ival)), true};
                }
                return {t.ival, (t.suffix & SufUnsigned) != 0 || (t.ival < 0 && t.suffix != SufNegChar)};
            case Tok::CharLit:
                if (t.suffix & SufChar8) return {u8(t.ival), true};
                return {t.ival, false};
            case Tok::Bang: return {!ce_primary().v, false};
            case Tok::Minus: {
                CondValue v = ce_primary();
                return {i64(0ULL - u64(v.v)), v.u};
            }
            case Tok::PPNumber: {
                const String& sp = lx.strings[t.str];
                StringView sv(sp);
                Vec<Token> tk;
                LexResult tmp;
                RawLexer rl(sv, tmp, tk);
                rl.relex_number(t.loc(), sv);
                if (tk.empty()) return {0, false};
                if (tk[0].kind == Tok::FloatLit && ce_check)
                    ce_error(cond_pos - 1, "floating constant in preprocessor expression");
                return {tk[0].ival, (tk[0].suffix & SufUnsigned) != 0 || tk[0].ival < 0};
            }
            case Tok::Plus: return ce_primary();
            case Tok::Tilde: {
                CondValue v = ce_primary();
                return {~v.v, v.u};
            }
            case Tok::LParen: {
                if (ce_check && cond_pos < cond_toks.size() && cond_toks[cond_pos].kind == Tok::RParen)
                    ce_error(cond_pos, "missing expression between '(' and ')'");
                CondValue v = ce_expr(-1);
                if (cond_pos < cond_toks.size() && cond_toks[cond_pos].kind == Tok::RParen) ++cond_pos;
                else if (ce_check)
                    ce_error(cond_pos - 1 < cond_toks.size() ? cond_pos : cond_pos - 1, "missing ')' in expression");
                return v;
            }
            case Tok::KwTrue:
                return {!c_before_c23 || lex_options.cxx || std::ranges::contains(lx.includes, "stdbool.h"), false};
            case Tok::Ident:
                if (const HeaderInt* h = limit(t.sym)) return {h->v, h->t == 'u' || h->t == 'L' || h->t == 'y'};
                return {0, false};
            default:
                if (ce_check && !is_keyword(t.kind)) {
                    if (t.kind == Tok::FloatLit)
                        ce_error(cond_pos - 1, "floating constant in preprocessor expression");
                    if (ce_prec(t.kind) >= 0 || t.kind == Tok::Question || t.kind == Tok::Colon
                        || t.kind == Tok::RParen)
                        ce_error(cond_pos - 1, cond_pos == 1 ? "operator '" + spell(t) + "' has no left operand"
                                               : "operator '" + spell(cond_toks[cond_pos - 2])
                                                     + "' has no right operand");
                    ce_error(cond_pos - 1, "token \"" + spell(t) + "\" is not valid in preprocessor expressions");
                }
                return {0, false};
        }
    }
    static int ce_prec(Tok k) {
        ExprKind op;
        return binary_precedence(k, op);
    }
    static i64 ce_shift(CondValue l, CondValue r, bool left) {
        u64 a = u64(l.v);
        if (!r.u && r.v < 0) {
            left = !left;
            r.v = r.v == INT64_MIN ? INT64_MAX : -r.v;
        }
        u64 n = u64(r.v);
        if (left) return n >= 64 ? 0 : i64(a << n);
        if (l.u) return n >= 64 ? 0 : i64(a >> n);
        return l.v >> (n >= 64 ? 63 : n);
    }
    CondValue ce_expr(int min_prec) {
        CondValue l = ce_primary();
        for (;;) {
            if (cond_pos >= cond_toks.size()) return l;
            Tok k = cond_toks[cond_pos].kind;
            if (k == Tok::Comma && min_prec < 0) {
                ++cond_pos;
                l = ce_expr(-1);
                continue;
            }
            if (k == Tok::Question && min_prec <= 0) {
                ++cond_pos;
                cond_unevaluated += !l.v;
                CondValue a = ce_expr(-1);
                cond_unevaluated -= !l.v;
                if (cond_pos < cond_toks.size() && cond_toks[cond_pos].kind == Tok::Colon) ++cond_pos;
                else if (ce_check) ce_error(cond_pos, "'?' without following ':'");
                cond_unevaluated += l.v != 0;
                CondValue b = ce_expr(0);
                cond_unevaluated -= l.v != 0;
                l = {l.v ? a.v : b.v, a.u || b.u};
                continue;
            }
            int pr = ce_prec(k);
            if (pr < 0 || pr < min_prec) {
                if (pr < 0 && ce_check && k != Tok::RParen && k != Tok::Colon && k != Tok::Question && k != Tok::Comma
                    && cond_toks[cond_pos - 1].kind != Tok::Ident)
                    ce_error(cond_pos, "missing binary operator before token \"" + spell(cond_toks[cond_pos]) + "\"");
                return l;
            }
            ++cond_pos;
            bool dead = (k == Tok::AmpAmp && !l.v) || (k == Tok::PipePipe && l.v);
            cond_unevaluated += dead;
            CondValue r = ce_expr(pr + 1);
            cond_unevaluated -= dead;
            bool u = l.u || r.u;
            u64 a = u64(l.v), b = u64(r.v);
            i64 x = l.v, y = r.v;
            switch (k) {
                case Tok::Star: l = {static_cast<i64>(a * b), u}; break;
                case Tok::Slash:
                case Tok::Percent:
                    if (!y && ce_check && !cond_unevaluated) ce_error(cond_pos - 1, "division by zero in #if");
                    l = {int_op(k == Tok::Slash ? '/' : '%', x, y, u, 64).v, u};
                    break;
                case Tok::Plus: l = {i64(a + b), u}; break;
                case Tok::Minus: l = {i64(a - b), u}; break;
                case Tok::Shl: l = {ce_shift(l, r, true), l.u}; break;
                case Tok::Shr: l = {ce_shift(l, r, false), l.u}; break;
                case Tok::Lt: l = {u ? a < b : x < y, false}; break;
                case Tok::Gt: l = {u ? a > b : x > y, false}; break;
                case Tok::Le: l = {u ? a <= b : x <= y, false}; break;
                case Tok::Ge: l = {u ? a >= b : x >= y, false}; break;
                case Tok::EqEq: l = {x == y, false}; break;
                case Tok::Ne: l = {x != y, false}; break;
                case Tok::Amp: l = {x & y, u}; break;
                case Tok::Caret: l = {x ^ y, u}; break;
                case Tok::Pipe: l = {x | y, u}; break;
                case Tok::AmpAmp: l = {x && y, false}; break;
                case Tok::PipePipe: l = {x || y, false}; break;
                default: break;
            }
        }
    }
    i64 query_value(StringView q, const String& arg, bool angled) const {
        i64 r = 0;
        if (q.starts_with("__has_include")) {
            if (program_files
                && program_files->has_include(program_files->resolver, cur_file, arg, angled, q.ends_with("_next")))
                return 1;
            r = builtin_header(arg, lex_options.cxx) && arg != "strstream";
        } else if (q == "__has_c_attribute" || q == "__has_cpp_attribute") {
            usize colons = arg.find("::");
            StringView a =
                attr_plain_name(colons == String::npos ? StringView(arg) : StringView(arg).substr(colons + 2));
            if (colons != String::npos) {
                StringView ns = attr_plain_name(StringView(arg).substr(0, colons));
                return (ns == "gnu" || ns == "clang") && known_gnu_attribute(a);
            }
            static const char* const c23_attrs[] = {"nodiscard", "maybe_unused", "deprecated", "fallthrough", "noreturn",
                                                    "unsequenced", "reproducible", "_Noreturn"};
            if (any_of(c23_attrs, [&](const char* n) { return a == n; })) r = 202311;
            static const Pair<const char*, i64> cxx_attrs[] = {{"nodiscard", 201907}, {"maybe_unused", 201603},
                {"deprecated", 201309}, {"fallthrough", 201603}, {"noreturn", 200809}, {"likely", 201803},
                {"unlikely", 201803}, {"no_unique_address", 201803}, {"assume", 202207},
                {"carries_dependency", 200809}};
            if (q == "__has_cpp_attribute") {
                r = 0;
                for (auto& [n, val] : cxx_attrs)
                    if (a == n) r = val;
            }
        } else if (q == "__has_ftlc_plugin") {
            r = Plugin::find(arg) != nullptr;
        } else if (q == "__has_builtin") {
            static const char* const lacks[] = {"__builtin_shufflevector", "__builtin_convertvector",
                "__builtin_nondeterministic_value", "__builtin_is_implicit_lifetime", "__builtin_debugtrap",
                "__builtin_readcyclecounter", "__builtin_counted_by_ref", "__builtin_preserve_access_index",
                "__builtin_allow_runtime_check", "__builtin_align_up", "__builtin_align_down", "__builtin_is_aligned",
                "__builtin_is_cpp_trivially_relocatable", "__builtin_is_replaceable", "__builtin_is_within_lifetime",
                "__builtin_is_virtual_base_of", "__builtin_trivially_relocate", "__builtin_structured_binding_size",
                "__builtin_common_type", "__builtin_get_vtable_pointer", "__builtin_verbose_trap",
                "__builtin_operator_new", "__builtin_operator_delete", "__builtin_char_memchr",
                "__builtin_assume_separate_storage", "__builtin_vectorelements", "__builtin_dump_struct",
                "__builtin_invoke", "__builtin_flt_rounds", "__builtin_set_flt_rounds", "__builtin_function_start"};
            static const char* const lacks_prefix[] = {"__builtin_elementwise_", "__builtin_reduce_",
                "__builtin_masked_", "__builtin_matrix_", "__builtin_bitreverse", "__builtin_arm_",
                "__builtin_aarch64_", "__builtin_neon_", "__builtin_sve_", "__builtin_mma_", "__builtin_vsx_",
                "__builtin_altivec_", "__builtin_ppc_", "__builtin_wasm_", "__builtin_riscv_", "__builtin_amdgcn_",
                "__builtin_nvvm_", "__builtin_ptx_", "__builtin_s390_", "__builtin_mips_", "__builtin_msa_",
                "__builtin_loongarch_", "__builtin_lsx_", "__builtin_lasx_", "__builtin_hexagon_"};
            auto fp_class_form = [](StringView a) {
                StringView m = a.substr(10);
                if (m == "finite") return true;
                if (m.size() < 2 || (m.back() != 'f' && m.back() != 'l')) return false;
                m.remove_suffix(1);
                for (const char* c : {"isnan", "isinf", "isfinite", "finite", "isnormal", "signbit", "fpclassify",
                                      "issignaling", "issubnormal", "iszero", "isinf_sign"})
                    if (m == c) return true;
                return false;
            };
            r = arg == "__load" || arg == "__load_lax"
                || (arg.starts_with("__builtin_") && none_of(lacks, [&](const char* x) { return arg == x; })
                    && none_of(lacks_prefix, [&](const char* x) { return arg.starts_with(x); })
                    && (arg.starts_with("__builtin_ia32_") ? interner().in_base(interner().intern(arg))
                                                           : !fp_class_form(arg) && !unsupported_name(arg)))
                || atomic_builtin_name(arg) || (lex_options.cxx && (arg == "__underlying_type" || gnu_type_trait_name(arg)));
        } else if (q == "__has_feature" || q == "__has_extension") {
            static const char* const cxx_features[] = {"cxx_access_control_sfinae", "cxx_alias_templates",
                "cxx_alignas", "cxx_alignof", "cxx_attributes", "cxx_auto_type", "cxx_binary_literals",
                "cxx_constexpr", "cxx_contextual_conversions", "cxx_decltype", "cxx_decltype_auto",
                "cxx_default_function_template_args", "cxx_defaulted_functions", "cxx_delegating_constructors",
                "cxx_deleted_functions", "cxx_exceptions", "cxx_explicit_conversions", "cxx_generalized_initializers",
                "cxx_generic_lambdas", "cxx_inheriting_constructors", "cxx_init_captures", "cxx_inline_namespaces",
                "cxx_lambdas", "cxx_local_type_template_args", "cxx_noexcept", "cxx_nonstatic_member_init",
                "cxx_nullptr", "cxx_override_control", "cxx_range_for", "cxx_raw_string_literals",
                "cxx_reference_qualified_functions", "cxx_relaxed_constexpr", "cxx_return_type_deduction", "cxx_rtti",
                "cxx_rvalue_references", "cxx_static_assert", "cxx_strong_enums", "cxx_thread_local",
                "cxx_trailing_return", "cxx_unicode_literals", "cxx_unrestricted_unions", "cxx_user_literals",
                "cxx_variable_templates", "cxx_variadic_templates", "cxx_aggregate_nsdmi"};
            static const char* const c_features[] = {"c_alignas", "c_alignof", "c_atomic", "c_generic_selections",
                "c_static_assert", "c_thread_local"};
            r = lex_options.cxx ? std::ranges::contains(cxx_features, StringView(arg))
                                : std::ranges::contains(c_features, StringView(arg));
        } else if (q == "__has_attribute") {
            r = known_gnu_attribute(attr_plain_name(arg));
        }
        return r;
    }
    static bool known_gnu_attribute(StringView a) {
        static const char* const gnu[] = {"packed", "aligned", "always_inline", "noinline", "unused", "used", "cold",
            "hot", "pure", "const", "noreturn", "nonnull", "warn_unused_result", "deprecated", "visibility", "format",
            "malloc", "may_alias", "section", "weak", "constructor", "destructor", "cleanup", "fallthrough", "flatten",
            "returns_nonnull", "alloc_size", "vector_size", "mode", "alias", "alloc_align", "artificial",
            "assume_aligned", "externally_visible", "format_arg", "gnu_inline", "init_priority", "leaf", "naked",
            "no_instrument_function", "no_stack_protector", "noclone", "nocommon", "nothrow", "sentinel", "target",
            "tls_model"};
        return any_of(gnu, [&](const char* g) { return a == g; });
    }
    bool eval_condition() {
        ce_at = in[i - 1].loc();
        ce_check = strict_directives && !map_file(ce_at.line).starts_with("/usr/");
        Vec<Token> raw;
        while (!at_line_end()) {
            const Token& t = in[i];
            if (t.kind == Tok::Ident && t.sym == sym_defined) {
                ++i;
                bool paren = !at_line_end() && in[i].kind == Tok::LParen;
                if (paren) ++i;
                if (at_line_end()) fatal(t.loc(), "operator 'defined' requires an identifier");
                Token v = t;
                v.kind = Tok::IntLit;
                v.ival = is_defined(name_sym(in[i]));
                ++i;
                if (paren) {
                    if (at_line_end() || in[i].kind != Tok::RParen) fatal(t.loc(), "missing ')' after 'defined'");
                    ++i;
                }
                raw.push_back(v);
                continue;
            }
            static const u32 sym_has_embed = interner().intern("__has_embed");
            if (program_files && t.kind == Tok::Ident && t.sym == sym_has_embed && in[i + 1].kind == Tok::LParen) {
                i += 2;
                bool angle;
                String name = header_operand(&angle);
                bool unsupported = false, zero_limit = false;
                for (int d = 1; !at_line_end(); ++i) {
                    if (in[i].kind == Tok::LParen) ++d;
                    else if (in[i].kind == Tok::RParen && --d == 0) break;
                    else if (d == 1 && in[i].kind == Tok::Ident) {
                        StringView p = attr_plain_name(interner().name(in[i].sym));
                        if (p == "limit" && in[i + 1].kind == Tok::LParen) {
                            Vec<Token> raw;
                            for (usize j = i + 2, dd = 1; j < in.size() && !(in[j].kind == Tok::RParen && --dd == 0); ++j)
                                dd += in[j].kind == Tok::LParen, raw.push_back(in[j]);
                            zero_limit |= pp_const_expr(expand_tokens(raw), in[i].loc()) == 0;
                        }
                        else unsupported |= p != "prefix" && p != "suffix" && p != "if_empty";
                    }
                }
                if (!at_line_end()) ++i;
                String path = program_files->find(program_files->resolver, cur_file, name, angle);
                struct stat st;
                if (!path.empty()) Track::probe(path);
                bool found = !path.empty() && stat(path.c_str(), &st) == 0;
                Token v = t;
                v.kind = Tok::IntLit;
                v.ival = !found || unsupported ? 0 : st.st_size == 0 || zero_limit ? 2 : 1;
                raw.push_back(v);
                continue;
            }
            if (t.kind == Tok::Ident && has_query(t.sym) && in[i + 1].kind == Tok::LParen
                && !(in[i + 2].kind == Tok::Ident && interner().name(t.sym).starts_with("__has_include"))) {
                StringView q = interner().name(t.sym);
                i += 2;
                String arg;
                bool angled = in[i].kind == Tok::Lt, quoted = in[i].kind == Tok::StrLit;
                if (quoted) arg = lx.strings[in[i].str];
                for (int d = 1; !at_line_end(); ++i) {
                    if (in[i].kind == Tok::LParen) ++d;
                    else if (in[i].kind == Tok::RParen && --d == 0) break;
                    else if (!quoted && in[i].kind != Tok::Lt && in[i].kind != Tok::Gt) arg += spell(in[i]);
                }
                if (!at_line_end()) ++i;
                Token v = t;
                v.kind = Tok::IntLit;
                v.ival = query_value(q, arg, angled);
                raw.push_back(v);
                continue;
            }
            raw.push_back(t);
            ++i;
        }
        in_condition = true;
        cond_toks = expand_tokens(raw);
        in_condition = false;
        if (!lx.lits.empty())
            for (const Token& x : cond_toks)
                if (x.kind == Tok::PluginLit)
                    fatal(x.loc(), lx.lits[x.str].plugin || lx.lits[x.str].spelling != "`"
                                       ? "a literal is not allowed in #if"
                                       : "a backtick is not allowed in #if (in a directive other than #define it "
                                         "opens no literal)");
        for (usize k = 0; k + 1 < cond_toks.size(); ++k) {
            if (cond_toks[k].kind != Tok::Ident || !has_query(cond_toks[k].sym)
                || cond_toks[k + 1].kind != Tok::LParen)
                continue;
            String arg;
            usize j = k + 2;
            bool angled = j < cond_toks.size() && cond_toks[j].kind == Tok::Lt;
            for (int d = 1; j < cond_toks.size(); ++j) {
                if (cond_toks[j].kind == Tok::LParen) ++d;
                else if (cond_toks[j].kind == Tok::RParen && --d == 0) break;
                else if (cond_toks[j].kind == Tok::StrLit) arg += lx.strings[cond_toks[j].str];
                else if (cond_toks[j].kind != Tok::Lt && cond_toks[j].kind != Tok::Gt) arg += spell(cond_toks[j]);
            }
            Token v = cond_toks[k];
            v.kind = Tok::IntLit;
            v.ival = query_value(interner().name(cond_toks[k].sym), arg, angled);
            cond_toks.erase(
                cond_toks.begin() + k + 1,
                cond_toks.begin() + (min(j + 1, cond_toks.size()))
            );
            cond_toks[k] = v;
        }
        cond_pos = 0;
        cond_unevaluated = 0;
        bool r = ce_expr(-1).v != 0;
        if (cond_pos < cond_toks.size() && ce_check) {
            if (cond_toks[cond_pos].kind == Tok::Colon) ce_error(cond_pos, "':' without preceding '?'");
            ce_error(cond_pos, "missing '(' in expression");
        }
        return r;
    }

    Vec<SrcLoc> open_ifs;
    void end_of_input_in_group(SrcLoc open) const {
        if (strict_directives) fatal(open, "unterminated conditional directive (no matching #endif)");
    }
    bool skip_group(SrcLoc open, bool to_endif = false) {
        static const u32 s_if = interner().intern("if"), s_ifdef = interner().intern("ifdef"),
                         s_ifndef = interner().intern("ifndef"), s_endif = interner().intern("endif"),
                         s_else = interner().intern("else"), s_elif = interner().intern("elif"),
                         s_elifdef = interner().intern("elifdef"), s_elifndef = interner().intern("elifndef");
        int depth = 0;
        while (in[i].kind != Tok::Eof) {
            const Token* t = &in[i];
            while (t->kind != Tok::Eof && !(t->kind == Tok::Hash && t->line_start)) ++t;
            i = usize(t - &in[0]);
            if (t->kind == Tok::Eof) break;
            ++i;
            if (at_line_end()) continue;
            u32 n = name_sym(in[i]);
            if (!open_reads.empty() && (n == s_if || n == s_ifdef || n == s_ifndef || n == s_elif || n == s_elifdef || n == s_elifndef))
                note_tests(i + 1, n != s_if && n != s_elif);
            if (n == s_if || n == s_ifdef || n == s_ifndef) {
                ++depth;
            } else if (n == s_endif) {
                if (depth-- == 0) {
                    skip_line();
                    return false;
                }
            } else if (depth > 0 || to_endif || (n != s_else && n != s_elif && n != s_elifdef && n != s_elifndef)) {
            } else if (n == s_else) {
                skip_line();
                return true;
            } else if (n == s_elif) {
                ++i;
                if (eval_condition()) return true;
                continue;
            } else {
                SrcLoc at = in[i].loc();
                ++i;
                bool def = is_defined(directive_name(interner().name(n), at));
                skip_line();
                if (def == (n == s_elifdef)) return true;
                continue;
            }
            ++i;
        }
        end_of_input_in_group(open);
        return false;
    }

    String header_operand(bool* angle) {
        if (at_line_end() || in[i].kind != Tok::Ident) {
            String name;
            *angle = in[i].kind == Tok::Lt;
            if (*angle)
                for (++i; !at_line_end() && in[i].kind != Tok::Gt; ++i) name += spell(in[i]);
            else if (in[i].kind == Tok::StrLit) name = lx.strings[in[i].str];
            if (!at_line_end()) ++i;
            return name;
        }
        Vec<Token> raw{in[i++]};
        const Macro* m = macros.find(raw[0].sym);
        if (m && m->function_like && !at_line_end() && in[i].kind == Tok::LParen)
            for (int d = 0; !at_line_end();) {
                Tok k = in[i].kind;
                raw.push_back(in[i++]);
                if (k == Tok::LParen) ++d;
                else if (k == Tok::RParen && --d == 0) break;
            }
        Vec<Token> ex = expand_tokens(raw);
        String name;
        *angle = !ex.empty() && ex[0].kind == Tok::Lt;
        if (ex.size() == 1 && ex[0].kind == Tok::StrLit) name = lx.strings[ex[0].str];
        for (usize k = 1; *angle && k < ex.size() && ex[k].kind != Tok::Gt; ++k) name += spell(ex[k]);
        return name;
    }
    void embed(SrcLoc loc) {
        if (in_args) fatal(loc, "#embed among a macro's arguments is not supported by FTLC yet");
        if (at_line_end()
            || (in[i].kind != Tok::StrLit && !(program_files && (in[i].kind == Tok::Lt || in[i].kind == Tok::Ident))))
            fatal(loc, "#embed expects \"FILENAME\"");
        String path;
        if (program_files) {
            bool angle;
            String name = header_operand(&angle);
            if (name.empty()) fatal(loc, "#embed expects \"FILENAME\"");
            path = program_files->find(program_files->resolver, cur_file, name, angle);
            if (path.empty()) fatal(loc, "'{}' file not found", name);
        } else {
            path = lx.strings[in[i++].str];
        }
        i64 limit = -1;
        Vec<Token> prefix, suffix, if_empty;
        while (!at_line_end()) {
            StringView p = in[i].kind == Tok::Ident ? attr_plain_name(interner().name(in[i].sym)) : StringView{};
            Vec<Token>* into =
                p == "prefix" ? &prefix : p == "suffix" ? &suffix : p == "if_empty" ? &if_empty : nullptr;
            if ((p == "limit" || into) && in[i + 1].kind == Tok::LParen) {
                i += 2;
                Vec<Token> raw;
                for (int dd = 1; !at_line_end(); ++i) {
                    if (in[i].kind == Tok::LParen) ++dd;
                    if (in[i].kind == Tok::RParen && --dd == 0) break;
                    raw.push_back(in[i]);
                }
                if (!at_line_end()) ++i;
                Vec<Token> ex = expand_tokens(raw);
                if (into) {
                    *into = std::move(ex);
                    continue;
                }
                if ((limit = pp_const_expr(std::move(ex), loc)) < 0) fatal(loc, "#embed limit() is negative");
            } else {
                fatal_printf(in[i].loc(), in[i + 1].kind == Tok::ColonColon ? "#embed parameter '%s' is not supported by FTLC yet"
                                                                   : "unknown #embed parameter '%s'", spell(in[i]).c_str());
            }
        }
        String bytes;
        struct stat st;
        bool found = stat(path.c_str(), &st) == 0;
        if (found && S_ISDIR(st.st_mode)) found = false;
        else if (found && !S_ISREG(st.st_mode) && !S_ISCHR(st.st_mode))
            fatal(loc, "cannot #embed '{}': not a regular file", path);
        else if (found && S_ISCHR(st.st_mode) && limit < 0)
            fatal(loc, "cannot #embed the device '{}' without limit(N)", path);
        if (FILE* f = found ? std::fopen(path.c_str(), "rb") : nullptr) {
            char buf[65536];
            usize want = limit >= 0 && !S_ISREG(st.st_mode) ? usize(limit) : ~usize{0};
            if (S_ISREG(st.st_mode) && st.st_size > 0)
                bytes.resize_and_overwrite(usize(st.st_size),
                                           [&](char* to, usize n) { return std::fread(to, 1, n, f); });
            for (usize n; bytes.size() < want
                 && (n = std::fread(buf, 1, min(sizeof buf, want - bytes.size()), f)) > 0;)
                bytes.append(buf, n);
            std::fclose(f);
            Track::read(path, bytes);
        } else {
            fatal(loc, "'{}' file not found", path);
        }
        if (limit >= 0 && u64(limit) < bytes.size()) bytes.resize(usize(limit));
        if (bytes.empty()) {
            for (Token& x : if_empty) dst->push_back(x);
            return;
        }
        for (Token& x : prefix) dst->push_back(x);
        Token t = in[i - 1];
        t.line = loc.line;
        t.col = loc.col;
        t.line_start = false;
        if (!dst->empty() && dst->back().kind == Tok::LBrace && in[i].kind == Tok::RBrace && suffix.empty()) {
            t.kind = Tok::EmbedLit;
            t.str = u32(lx.strings.size());
            lx.strings.push_back(std::move(bytes));
            dst->push_back(t);
            return;
        }
        for (usize k = 0; k < bytes.size(); ++k) {
            if (k) {
                Token c = t;
                c.kind = Tok::Comma;
                dst->push_back(c);
            }
            Token v = t;
            v.kind = Tok::IntLit;
            v.suffix = 0;
            v.spelling = 0;
            v.ival = u8(bytes[k]);
            dst->push_back(v);
        }
        for (Token& x : suffix) dst->push_back(x);
    }

    static bool has_query(u32 sym) {
        static const u32 queries[] = {interner().intern("__has_include"), interner().intern("__has_include_next"),
            interner().intern("__has_c_attribute"), interner().intern("__has_cpp_attribute"),
            interner().intern("__has_builtin"), interner().intern("__has_attribute"),
            interner().intern("__has_feature"), interner().intern("__has_extension"), interner().intern("__has_embed"),
            interner().intern("__has_ftlc_plugin")};
        return std::ranges::contains(queries, sym);
    }
    Vec<u8> builtin_named;
    bool is_defined(u32 sym) {
        if (sym == ~0u || macros.contains(sym)) return sym != ~0u;
        auto builtin = [&](bool any) {
            return has_query(sym) || (any ? pp_limit(sym) : limit(sym)) || pp_header_name(interner().name(sym)) || dynamic_macro(sym);
        };
        if (sym >= builtin_named.size()) builtin_named.resize(sym + 256);
        if (!builtin_named[sym]) builtin_named[sym] = builtin(true) ? 2 : 1;
        return builtin_named[sym] == 2 && builtin(false);
    }
    bool dynamic_macro(u32 sym) const {
        return sym == sym_line || sym == sym_file || sym == builtin_syms[BCounter] || sym == builtin_syms[BDate]
            || sym == builtin_syms[BTime] || sym == builtin_syms[BBaseFile] || sym == builtin_syms[BIncludeLevel];
    }

    u32 directive_name(StringView d, SrcLoc loc) const {
        if (at_line_end()) {
            if (strict_directives)
                fatal(loc, "no macro name given in #{} directive", d);
            return ~0u;
        }
        u32 sym = name_sym(in[i]);
        if (sym == ~0u && strict_directives) fatal(in[i].loc(), "macro names must be identifiers");
        return sym;
    }
    String directive_text() {
        String msg;
        auto stray_after = [&](usize k, u32 to) {
            StringView ln;
            u32 from = in[k].col + u32(spelled_size(in[k]));
            if (in[k].kind == Tok::PluginLit || !diag_source_line(in[k].line, &ln) || !in[k].col) return false;
            to = min(to, u32(ln.size()) + 1);
            if (from > to) return false;
            StringView g = ln.substr(from - 1, to - from);
            usize a = g.find_first_not_of(" \t"), z = g.find_last_not_of(" \t");
            if (a == StringView::npos || g.contains("/*") || g.contains("//")) return false;
            msg += (a && !msg.empty() ? " " : "") + String(g.substr(a, z - a + 1)) + (z + 1 < g.size() ? " " : "");
            return true;
        };
        for (u32 end = 0; !at_line_end(); ++i) {
            bool stray = i && in[i - 1].line == in[i].line && stray_after(i - 1, in[i].col);
            if (!stray && !msg.empty() && (in[i].line != in[i - 1].line || in[i].col != end)) msg += " ";
            StringView ln;
            if ((in[i].kind == Tok::CharLit || in[i].kind == Tok::StrLit) && (in[i].suffix & SufUnterminated)
                && diag_source_line(in[i].line, &ln) && in[i].col && in[i].col <= ln.size()) {
                msg += trim_right(ln.substr(in[i].col - 1));
                while (!at_line_end()) ++i;
                return msg;
            }
            String sp = spell(in[i]);
            if (in[i].kind == Tok::PluginLit && diag_source_line(in[i].line, &ln) && in[i].col && in[i].col <= ln.size()) {
                usize to = !in[i + 1].line_start && in[i + 1].line == in[i].line ? in[i + 1].col - 1 : ln.size();
                sp = String(trim_right(ln.substr(in[i].col - 1, to - (in[i].col - 1))));
            }
            end = in[i].col + u32(sp.size());
            msg += sp;
        }
        if (i && in[i - 1].kind != Tok::Hash) stray_after(i - 1, ~0u >> 1);
        while (!msg.empty() && msg.back() == ' ') msg.pop_back();
        return msg;
    }
    [[gnu::noinline]] void pp_message(SrcLoc loc, int level, String msg) {
        if (level == 2) {
            error(loc, "{}", msg);
            return;
        }
        if (level == 1 && msg.starts_with("#warning")) {
            warning(Warn::Cpp, loc, "{}", msg);
            return;
        }
        if (level == 1) {
            Diagnostic g;
            g.loc = loc;
            g.severity = DiagSeverity::Warning;
            g.message = std::move(msg);
            diag_report(std::move(g));
            return;
        }
        String file(map_file(loc.line));
        const char* f = !file.empty() ? file.c_str() : diag_file() ? diag_file() : "<stdin>";
        String line = String(f) + ":" + std::to_string(logical_line(loc.line)) + ":" + std::to_string(loc.col)
            + ": note: '#pragma message: " + msg + "'";
        diag_report_line(line.c_str());
    }
    UnorderedSet<u32> user_macros;
    [[gnu::noinline]] void redefinition_check(SrcLoc loc, u32 name, const Macro& m) {
        if (!user_macros.insert(name).second) {
            const Macro* old = macros.find(name);
            auto same = [&] {
                if (old->function_like != m.function_like || old->variadic != m.variadic || old->params != m.params
                    || old->body.size() != m.body.size())
                    return false;
                for (usize k = 0; k < m.body.size(); ++k)
                    if (old->body[k].kind != m.body[k].kind || spell(old->body[k]) != spell(m.body[k])
                        || (k > 0 && old->body[k].space != m.body[k].space))
                        return false;
                return true;
            };
            if (old && !same() && !map_file(loc.line).starts_with("/usr/")) {
                Diagnostic g;
                g.loc = loc;
                g.severity = DiagSeverity::Warning;
                g.message = "'" + String(interner().name(name)) + "' redefined";
                diag_report(std::move(g));
            }
        }
    }
    bool pp_message_pragma() {
        usize at = i;
        static const u32 sym_gcc = interner().intern("GCC"), sym_message = interner().intern("message"),
                         sym_warning = interner().intern("warning"), sym_error = interner().intern("error");
        bool gcc = in[i].sym == sym_gcc && !in[i + 1].line_start && in[i + 1].kind == Tok::Ident;
        u32 what = in[gcc ? i + 1 : i].sym;
        if (!((what == sym_message && !gcc) || (gcc && (what == sym_warning || what == sym_error)))) return false;
        i += gcc ? 2 : 1;
        SrcLoc where = gcc && !at_line_end() ? in[i].loc() : in[at].loc();
        bool paren = !at_line_end() && in[i].kind == Tok::LParen;
        if (paren) ++i;
        String msg;
        for (; !at_line_end() && in[i].kind == Tok::StrLit; ++i) msg += lx.strings[in[i].str];
        if (paren && !at_line_end() && in[i].kind == Tok::RParen) ++i;
        if (!strict_directives) return true;
        if (msg.empty() && what != sym_message) {
            i = at;
            return false;
        }
        pp_message(where, what == sym_error ? 2 : what == sym_warning ? 1 : 0, std::move(msg));
        return true;
    }
    i64 line_number(const Vec<Token>& ex) const {
        String s = ex.empty() || (ex[0].kind != Tok::IntLit && ex[0].kind != Tok::PPNumber) ? "" : spell(ex[0]);
        i64 n = s.empty() ? -1 : 0;
        for (char c : s) n = !is_digit(c) || n < 0 ? -1 : min<i64>(n * 10 + (c - '0'), i64{1} << 40);
        return n;
    }
    void line_directive_check(const Vec<Token>& ex, SrcLoc loc) const {
        if (ex.empty()) fatal(loc, "unexpected end of line after #line");
        if (line_number(ex) < 0) fatal(ex[0].loc(), "\"{}\" after #line is not a positive integer", spell(ex[0]));
        if (line_number(ex) > 2147483647) fatal(ex[0].loc(), "line number out of range");
        if (ex.size() >= 2 && ex[1].kind != Tok::StrLit) fatal(ex[1].loc(), "invalid filename \"{}\"", spell(ex[1]));
        if (ex.size() >= 3) {
            Diagnostic g;
            g.loc = ex[2].loc();
            g.severity = DiagSeverity::Warning;
            g.message = "extra tokens at end of #line directive";
            diag_report(std::move(g));
        }
    }
    void directive() {
        expansion_line = in[i].line;
        ++i;
        if (at_line_end()) return;
        if (in[i].kind == Tok::EmbedLit) {
            if (program_files) return include_program_file(in[i].loc());
            fatal(in[i].loc(), "'{}' file not found", lx.strings[in[i + 1].str].substr(1));
        }
        StringView d = directive_str();
        SrcLoc loc = in[i].loc();
        bool marker = d.empty() && in[i].kind == Tok::IntLit;
        if (!marker) ++i;
        if (!poisoned.empty() && !at_line_end() && in[i].kind == Tok::Ident
            && (d == "define" || d == "undef" || d == "ifdef" || d == "ifndef")) [[unlikely]]
            poisoned_use(in[i]);
        if (!open_reads.empty() && (d.starts_with("if") || d.starts_with("elif"))) note_tests(i, d.ends_with("def"), d == "ifndef");
        if (d == "define") {
            if (at_line_end()) fatal(loc, "no macro name given in #define directive");
            u32 name = name_sym(in[i]);
            if (name == ~0u) fatal(loc, "macro names must be identifiers");
            if (is_keyword(in[i].kind) && !kw_macros) {
                kw_macros = true;
                macros[kw_marker] = Macro{};
            }
            u32 name_col = in[i].col;
            SrcLoc name_loc = in[i].loc();
            ++i;
            Macro m;
            bool kw_param = false;
            if (in[i].kind == Tok::LParen && in[i].col == name_col + spelled_size(in[i - 1]) && !at_line_end()) {
                m.function_like = true;
                ++i;
                auto missing = [&] { fatal(in[at_line_end() ? i - 1 : i].loc(), "missing ')' in macro parameter list"); };
                if (at_line_end()) missing();
                if (in[i].kind != Tok::RParen)
                    for (;;) {
                        if (at_line_end()) missing();
                        u32 ps = name_sym(in[i]);
                        if (in[i].kind == Tok::Ellipsis) {
                            m.params.push_back(sym_va_args);
                            m.variadic = true;
                            ++i;
                        } else if (ps != ~0u) {
                            if (std::ranges::contains(m.params, ps))
                                fatal(in[i].loc(), "duplicate macro parameter '{}'", spell(in[i]));
                            m.params.push_back(ps);
                            kw_param |= in[i].kind != Tok::Ident;
                            ++i;
                            if (!at_line_end() && in[i].kind == Tok::Ellipsis) {
                                m.variadic = true;
                                ++i;
                            }
                        } else {
                            fatal(in[i].loc(), "expected a parameter name but found '{}'", spell(in[i]));
                        }
                        if (at_line_end()) missing();
                        if (in[i].kind == Tok::RParen) break;
                        if (m.variadic) fatal(in[i].loc(), "missing ')' after \"...\"");
                        if (in[i].kind != Tok::Comma)
                            fatal(in[i].loc(), "expected ',' or ')' but found '{}'", spell(in[i]));
                        ++i;
                    }
                ++i;
            }
            usize body_end = i;
            while (in[body_end].kind != Tok::Eof && !in[body_end].line_start) ++body_end;
            m.body.assign(&in[i], &in[i] + (body_end - i));
            i = body_end;
            for (usize k = 1; k < m.body.size(); ++k) m.body[k].space = gap(m.body[k - 1], m.body[k]);
            if (strict_directives && m.body.size() > 1) {
                usize last = m.body.size() - 2, hh = hash_hash_at(m.body, 0) ? 0 : hash_hash_at(m.body, last) ? last : ~usize{0};
                static const u32 sym_asm = interner().intern("__ASSEMBLER__");
                if (hh != ~usize{0} && !macros.find(sym_asm))
                    warning(Warn::InvalidPaste, m.body[hh].loc(), "'##' cannot appear at either end of a macro expansion");
            }
            if (kw_param)
                for (Token& t : m.body)
                    if (is_keyword(t.kind) && std::find(m.params.begin(), m.params.end(), name_sym(t)) != m.params.end()) {
                        t.sym = name_sym(t);
                        t.kind = Tok::Ident;
                    }
            static const u32 exc_coro_syms[] = {S_throw, S_try,
                                                interner().intern("co_await"), interner().intern("co_yield"),
                                                interner().intern("co_return"), S_contract_assert,
                                                S_pre, S_post};
            for (const Token& t : m.body)
                if (t.kind == Tok::Ident && !exc_lib_body) {
                    if (!exc_coro_body)
                        for (u32 w : std::span(exc_coro_syms).first(lex_options.cxx ? exc_cxx_words : exc_c_words))
                            exc_coro_body |= t.sym == w;
                    if (lex_options.cxx && exc_library_word(t.sym)) exc_coro_body = exc_lib_body = true;
                }
            if (strict_directives) [[unlikely]]
                redefinition_check(name_loc, name, m);
            unit_change(name);
            if (share) note_define(name), m.serial = ++macro_serial;
            macros[name] = std::move(m);
            note_macro(name);
            floatn_limits(name);
            gnu_source(name);
            log_change(name);
        } else if (d == "undef") {
            u32 name = directive_name(d, loc);
            Macro* m = macros.find(name);
            Tok k = !m || m->body.size() != 1 ? Tok::Ident : m->body[0].kind;
            if ((k != Tok::KwInline && k != Tok::KwConst && k != Tok::KwSigned && k != Tok::KwVolatile)
                || !interner().name(name).starts_with("__")) {
                if (share) note_define(name);
                unit_change(name);
                macros.erase(name);
                log_change(name);
            }
            skip_line();
        } else if (d == "ifdef" || d == "ifndef") {
            bool defined = is_defined(directive_name(d, loc));
            skip_line();
            if (defined == (d == "ifdef") || skip_group(loc)) open_ifs.push_back(loc);
        } else if (d == "if") {
            if (eval_condition() || skip_group(loc)) open_ifs.push_back(loc);
        } else if (d == "else" || d == "elif" || d == "elifdef" || d == "elifndef") {
            if (open_ifs.empty() && strict_directives)
                fatal(loc, "#{} without #if", d);
            SrcLoc open = open_ifs.empty() ? loc : open_ifs.back();
            if (!open_ifs.empty()) open_ifs.pop_back();
            skip_line();
            skip_group(open, true);
        } else if (d == "line" || marker) {
            Vec<Token> raw;
            while (!at_line_end()) raw.push_back(in[i++]);
            Vec<Token> ex = expand_tokens(raw);
            if (!marker && strict_directives) line_directive_check(ex, loc);
            String file(map_file(loc.line));
            LineState* st = line_state(file);
            if (!st) st = &line_states.emplace_back(LineState{file});
            if (line_number(ex) >= 0) st->delta = line_number(ex) - logical_line(loc.line) - 1;
            if (ex.size() >= 2 && ex[1].kind == Tok::StrLit) st->name = lx.strings[ex[1].str];
            lx.line_marks.push_back({loc.line, st->delta, st->name});
        } else if (d == "endif") {
            if (open_ifs.empty() && strict_directives) fatal(loc, "#endif without #if");
            if (!open_ifs.empty()) open_ifs.pop_back();
            skip_line();
        } else if (d == "embed") {
            embed(loc);
        } else if (d == "ident" || d == "sccs") {
            skip_line();
        } else if (d == "warning") {
            if (strict_directives) pp_message(loc, 1, "#warning " + directive_text());
            skip_line();
        } else if (d == "pragma" && !at_line_end() && in[i].kind == Tok::Ident && pp_message_pragma()) {
            skip_line();
        } else if (d == "pragma") {
            static const u32 sym_once = interner().intern("once");
            if (program_files && !at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_once)
                once[program_files->id[cur_file]] = 1;
            auto pragma_operator = [&](Token t, String text) {
                t.line_start = false;
                t.kind = Tok::Ident;
                t.sym = builtin_syms[BPragma];
                dst->push_back(t);
                t.kind = Tok::LParen;
                dst->push_back(t);
                t.kind = Tok::StrLit;
                t.suffix = 0;
                t.str = u32(lx.strings.size());
                lx.strings.push_back(std::move(text));
                dst->push_back(t);
                t.kind = Tok::RParen;
                dst->push_back(t);
            };
            static const u32 sym_gcc = interner().intern("GCC"), sym_unroll = interner().intern("unroll");
            if (!at_line_end() && in[i].kind == Tok::Ident && interner().name(in[i].sym) == "pack") {
                String text;
                for (; !at_line_end(); ++i) text += spell(in[i]);
                pragma_operator(in[i - 1], std::move(text));
            } else if (!at_line_end() && in[i].kind == Tok::Ident
                       && (in[i].sym == sym_gcc || interner().name(in[i].sym) == "clang")
                       && in[i + 1].kind == Tok::Ident && !in[i + 1].line_start
                       && (interner().name(in[i + 1].sym) == "diagnostic"
                           || (in[i].sym == sym_gcc && is_target_pragma(interner().name(in[i + 1].sym))))) {
                Token at = in[i];
                String text;
                for (; !at_line_end(); ++i)
                    text += (text.empty() ? "" : " ")
                        + (in[i].kind == Tok::StrLit ? "\"" + lx.strings[in[i].str] + "\"" : String(spell(in[i])));
                pragma_operator(at, std::move(text));
            } else if (!at_line_end() && in[i].kind == Tok::Ident
                       && (interner().name(in[i].sym) == "push_macro" || interner().name(in[i].sym) == "pop_macro")
                       && in[i + 1].kind == Tok::LParen && in[i + 2].kind == Tok::StrLit) {
                push_pop_macro(interner().name(in[i].sym) == "push_macro", lx.strings[in[i + 2].str]);
            } else if (!at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_gcc
                       && in[i + 1].kind == Tok::Ident && !in[i + 1].line_start
                       && interner().name(in[i + 1].sym) == "poison") {
                i += 2;
                poison_names();
            } else if (lx.preprocessed && !at_line_end() && !(in[i].kind == Tok::Ident && in[i].sym == sym_once)) {
                Token at = in[i];
                pragma_operator(at, directive_text());
            } else if (!at_line_end() && in[i].kind == Tok::Ident && interner().name(in[i].sym) == "weak"
                       && in[i + 1].kind == Tok::Ident && !in[i + 1].line_start) {
                if (in[i + 2].kind == Tok::Assign && !in[i + 2].line_start)
                    fatal(loc, "FTLC does not support #pragma weak NAME = TARGET");
                lx.weak_vars.insert(u64(unit_at) << 32 | in[i + 1].sym);
            } else {
                if (!at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_gcc) ++i;
                if (!at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_unroll
                    && in[i + 1].kind == Tok::IntLit && !in[i + 1].line_start)
                    pragma_operator(in[i], "unroll " + std::to_string(in[i + 1].ival));
            }
            skip_line();
        } else if (d == "error") {
            error(loc, "#error {}", directive_text());
            skip_line();
        } else if (program_files && (d == "include" || d == "include_next")) {
            Vec<Token> raw;
            while (!at_line_end()) raw.push_back(in[i++]);
            Vec<Token> ex = expand_tokens(raw);
            String name;
            bool angle = !ex.empty() && ex[0].kind == Tok::Lt;
            bool quoted = ex.size() == 1 && ex[0].kind == Tok::StrLit && !ex[0].suffix;
            if (quoted) name = lx.strings[ex[0].str];
            for (usize k = 1; angle && k < ex.size() && ex[k].kind != Tok::Gt; ++k) name += spell(ex[k]);
            if (name.empty() && !quoted)
                fatal(loc, "#{} expects \"FILENAME\" or <FILENAME>", String(d));
            include_named(loc, name, angle, d == "include_next");
        } else if (d == "include" || d == "include_next") {
            fatal(loc, "#{} with a computed name is not supported in library text", String(d));
        } else {
            const Token& n = in[i - 1];
            String sp = !d.empty() ? String(d) : n.kind == Tok::PluginLit ? lx.lits[n.str].spelling : spell(n);
            fatal(loc, "invalid preprocessing directive #{}", sp);
        }
    }

    Vec<Token> expand_tokens(const Vec<Token>& seq) {
        Vec<Token> res;
        expand_into(seq, res);
        return res;
    }
    bool expand_into(const Vec<Token>& seq, Vec<Token>& res, bool* tail = nullptr) {
        Vec<Token>* saved = dst;
        dst = &res;
        usize start = res.size(), had = start;
        bool carry = false, lead_empty = false;
        for (usize k = 0; k < seq.size(); ++k) {
            const Token& t = seq[k];
            if ((t.kind == Tok::Ident && is_macro_or_builtin(t.sym) && try_expand_from(t, seq, k))
                || (kw_macros && is_keyword(t.kind) && try_expand_keyword(t, seq, k))) {
                if (res.size() == had) {
                    if (had == start && !lead_empty) lead_empty = true;
                    else carry |= t.space;
                } else if (carry) {
                    res[had].space = true, carry = false;
                }
                carry |= tail_space;
                had = res.size();
                continue;
            }
            res.push_back(t);
            if (carry) res.back().space = true, carry = false;
            had = res.size();
        }
        dst = saved;
        if (tail) *tail = carry;
        return lead_empty;
    }

    int param_index(const Macro& m, const Token& b) {
        if (b.kind != Tok::Ident || !m.function_like) return -1;
        auto it = std::ranges::find(m.params, b.sym);
        return it == m.params.end() ? -1 : int(it - m.params.begin());
    }

    bool hash_hash_at(const Vec<Token>& b, usize j) {
        return j + 1 < b.size() && b[j].kind == Tok::Hash && b[j + 1].kind == Tok::Hash
            && !(b[j + 1].line == b[j].line && b[j + 1].col > b[j].col + spelled_size(b[j]));
    }
    static constexpr usize info_max_params = 127;
    static constexpr int pre_max_params = 64;
    void prepare(Macro& m) {
        if (m.params.size() >= info_max_params) return;
        static const u32 sym_va_opt = interner().intern("__VA_OPT__");
        m.info.resize(m.body.size());
        for (usize j = 0; j < m.body.size(); ++j) {
            const Token& t = m.body[j];
            int pi = t.kind == Tok::Ident ? param_index(m, t) : -1;
            m.info[j] = u8(pi + 1) | (t.kind == Tok::Hash && hash_hash_at(m.body, j) ? 0x80 : 0);
            m.has_paste |= (m.info[j] & 0x80) != 0;
            m.has_va_opt |= t.kind == Tok::Ident && t.sym == sym_va_opt;
        }
    }

    void expand(const Token& at, const Macro& m, u32 name, MacroArgs& args) {
        if (!open_reads.empty()) [[unlikely]]
            if (bool identity = m.body.size() == 1 && !m.function_like && m.body[0].kind == Tok::Ident && m.body[0].sym == name;
                !identity && open_reads.back().expanded.insert(name).second)
                note_dep(name, value_of(name));
        if (m.function_like) {
            usize n = args.size() <= 1 && (args.empty() || args[0].empty()) ? m.params.empty() ? 0 : 1 : args.size();
            usize need = m.params.size() - (m.variadic ? 1 : 0);
            StringView mn = interner().name(name);
            if (n < need)
                fatal(at.loc(), "macro '%.*s' requires %zu argument%s, but only %zu given", int(mn.size()), mn.data(),
                      need, need == 1 ? "" : "s", n);
            if (n > need && !m.variadic)
                fatal(at.loc(), "macro '%.*s' passed %zu arguments, but takes just %zu", int(mn.size()), mn.data(), n,
                      need);
        }
        static const u32 sym_strict = interner().intern("__STRICT_ANSI__");
        const bool va_absent = m.variadic && args.size() < m.params.size()
            && !(m.params.size() == 1 && macros.contains(sym_strict));
        bool va_lead_space = false;
        if (m.variadic && !va_absent && m.params.size() >= 2 && arg_commas.size() + 1 == args.size()
            && !args[m.params.size() - 1].empty()) {
            const Token& c = arg_commas[m.params.size() - 2];
            const Token& f = args[m.params.size() - 1][0];
            va_lead_space = !(f.line == c.line && f.col == c.col + 1);
        }
        if (m.variadic) {
            usize fixed = m.params.size() - 1;
            if (args.size() > fixed + 1) {
                bool orig = arg_commas.size() + 1 == args.size();
                for (usize k = fixed + 1; k < args.size(); ++k) {
                    Token comma = at;
                    comma.kind = Tok::Comma;
                    comma.space = false;
                    if (orig && arg_commas[k - 1].space && !args[fixed].empty()) {
                        comma.space = true;
                        comma.line = arg_commas[k - 1].line;
                        comma.col = arg_commas[k - 1].col;
                    } else if (!args[fixed].empty()) {
                        const Token& last = args[fixed].back();
                        comma.line = last.line;
                        comma.col = u32(last.col + spell(last).size());
                    } else if (orig) {
                        comma.line = arg_commas[k - 1].line;
                        comma.col = arg_commas[k - 1].col;
                    }
                    comma.suffix = 0;
                    if (!args[k].empty())
                        args[k][0].space = args[k][0].space || (orig && args_from_source && gap(arg_commas[k - 1], args[k][0]));
                    args[fixed].push_back(comma);
                    args[fixed].insert(args[fixed].end(), args[k].begin(), args[k].end());
                }
                args.resize(fixed + 1);
            }
        }
        if (m.function_like) args.resize(m.params.size());
        if (!m.function_like && m.body.size() == 1 && lex_options.cxx)
            if (u32 alt = alt_token_spelling(name, m.body[0])) {
                Token t = m.body[0];
                t.spelling = alt;
                t.space = at.space;
                t.line = at.line;
                t.col = at.col;
                t.line_start = false;
                dst->push_back(t);
                open_dst = dst;
                open_at = dst->size() - 1;
                tail_space = false;
                return;
            }
        push_active(name);
        if (!m.function_like && !m.has_paste && m.info.size() == m.body.size()) {
            const Vec<Token>& b = m.body;
            open_dst = nullptr;
            bool tail = false;
            for (usize k = 0; k < b.size(); ++k) {
                Token t = b[k];
                if (k == 0) t.space = at.space;
                t.line = at.line;
                t.col = at.col;
                t.line_start = false;
                if (tail) t.space = true, tail = false;
                usize had = dst->size();
                if ((t.kind == Tok::Ident && is_macro_or_builtin(t.sym) && try_expand_from(t, b, k))
                    || (kw_macros && is_keyword(t.kind) && try_expand_keyword(t, b, k))) {
                    if (k + 1 < b.size()) open_dst = nullptr;
                    tail = (dst->size() == had && t.space && k > 0) || tail_space;
                    continue;
                }
                dst->push_back(t);
                open_dst = k + 1 == b.size() ? dst : nullptr;
                open_at = dst->size() - 1;
            }
            tail_space = tail;
            pop_active(name);
            return;
        }
        MacroArgs& pre = take_args();
        u64 pre_done = 0, pre_lead = 0, pre_tail = 0;
        auto pre_expand = [&](usize u) {
            while (pre.size() <= u) pre.add();
            bool tail = false;
            if (expand_into(args[u], pre[u], &tail)) pre_lead |= u64{1} << u;
            if (tail) pre_tail |= u64{1} << u;
            pre_done |= u64{1} << u;
        };
        const Vec<Token>* bp = &m.body;
        Vec<Token> va_opt;
        bool carry = false, gnu_comma = false, va_tail = false;
        auto subst = [&](const Vec<Token>& b, bool prepared, Vec<Token>& seq) {
            Vec<usize> pastes;
            auto param_at = [&](usize j) { return prepared ? int{m.info[j] & 0x7f} - 1 : param_index(m, b[j]); };
            for (usize j = 0; j < b.size(); ++j) {
                if (prepared ? (m.info[j] & 0x80) != 0 : hash_hash_at(b, j)) {
                    if (m.variadic && !seq.empty() && seq.back().kind == Tok::Comma && j + 2 < b.size()
                        && param_at(j + 2) == int(m.params.size()) - 1) {
                        if (va_absent) seq.pop_back();
                        gnu_comma = true;
                        ++j;
                        continue;
                    }
                    pastes.push_back(seq.size());
                    ++j;
                    continue;
                }
                if (b[j].kind == Tok::Hash && m.function_like && j + 1 < b.size() && param_at(j + 1) >= 0) {
                    seq.push_back(stringify(args[param_at(j + 1)], at));
                    seq.back().space = b[j].space;
                    ++j;
                    continue;
                }
                int pi = param_at(j);
                if (pi >= 0) {
                    bool paste_prev = !pastes.empty() && pastes.back() == seq.size();
                    bool paste_next = prepared ? j + 1 < b.size() && (m.info[j + 1] & 0x80) : hash_hash_at(b, j + 1);
                    usize first = seq.size();
                    bool lead_empty = false, arg_tail_space = false;
                    if (paste_prev || paste_next || gnu_comma) {
                        seq.insert(seq.end(), args[pi].begin(), args[pi].end());
                        if (args[pi].empty() && (paste_prev || paste_next)) {
                            Token pm = b[j];
                            pm.kind = Tok::Eof;
                            seq.push_back(pm);
                        }
                    } else if (pi < pre_max_params) {
                        usize u = usize(pi);
                        if (!(pre_done >> u & 1)) {
                            pop_active(name);
                            pre_expand(u);
                            push_active(name);
                        }
                        lead_empty = pre_lead >> u & 1;
                        arg_tail_space = pre_tail >> u & 1;
                        seq.insert(seq.end(), pre[u].begin(), pre[u].end());
                    } else {
                        pop_active(name);
                        lead_empty = expand_into(args[pi], seq, &arg_tail_space);
                        push_active(name);
                    }
                    if (gnu_comma) {
                        if (seq.size() > first) seq[first].space = va_lead_space || (lead_empty && seq[first].space);
                        else
                            carry |= (va_lead_space || arg_tail_space) && !va_absent;
                        gnu_comma = false;
                    } else if (seq.size() > first) {
                        seq[first].space = b[j].space || carry || (lead_empty && seq[first].space);
                        carry = arg_tail_space;
                    } else if (!paste_prev && !paste_next) {
                        carry |= b[j].space || arg_tail_space;
                    }
                    continue;
                }
                seq.push_back(b[j]);
                if (carry) seq.back().space = true, carry = false;
            }
            usize removed = 0;
            for (usize k = 0; k < pastes.size(); ++k) {
                usize p = pastes[k] - removed;
                if (p == 0 || p >= seq.size()) continue;
                if (seq[p].kind != Tok::Eof) {
                    bool space = seq[p - 1].space;
                    seq[p - 1] = seq[p - 1].kind == Tok::Eof ? seq[p] : paste(seq[p - 1], seq[p]);
                    seq[p - 1].space = space;
                    if (pasted_two) {
                        seq[p] = pasted_second;
                        pasted_two = false;
                        continue;
                    }
                }
                seq.erase(seq.begin() + p);
                ++removed;
            }
            for (usize k = pastes.empty() ? 0 : seq.size(); k-- > 0;)
                if (seq[k].kind == Tok::Eof) seq.erase(seq.begin() + k);
        };
        if (m.variadic) {
            static const u32 sym_va_opt = interner().intern("__VA_OPT__");
            bool has = m.has_va_opt;
            if (m.info.size() != m.body.size() || m.body.empty())
                for (const Token& t : m.body) has |= t.kind == Tok::Ident && t.sym == sym_va_opt;
            if (has) {
                bool present = !args.empty() && !args.back().empty();
                if (present) {
                    usize u = args.size() - 1;
                    pop_active(name);
                    if (u < usize(pre_max_params)) {
                        pre_expand(u);
                        present = !pre[u].empty();
                    } else {
                        Vec<Token>& x = take_seq();
                        expand_into(args.back(), x);
                        present = !x.empty();
                        give_seq();
                    }
                    push_active(name);
                }
                for (usize j = 0; j < m.body.size(); ++j) {
                    const Token& t = m.body[j];
                    if (t.kind == Tok::Ident && t.sym == sym_va_opt && j + 1 < m.body.size()
                        && m.body[j + 1].kind == Tok::LParen) {
                        usize e = j + 2;
                        for (int d = 1; e < m.body.size(); ++e) {
                            if (m.body[e].kind == Tok::LParen) ++d;
                            else if (m.body[e].kind == Tok::RParen && --d == 0) break;
                        }
                        bool str = !va_opt.empty() && va_opt.back().kind == Tok::Hash
                            && !(va_opt.size() >= 2 && va_opt[va_opt.size() - 2].kind == Tok::Hash);
                        if (str) {
                            va_opt.pop_back();
                            Vec<Token> content;
                            if (present) {
                                Vec<Token> x(m.body.begin() + (j + 2), m.body.begin() + e);
                                bool c = carry, g = gnu_comma;
                                carry = gnu_comma = false;
                                subst(x, false, content);
                                carry = c, gnu_comma = g;
                            }
                            va_opt.push_back(stringify(content, at));
                        } else if (present && e > j + 2) {
                            usize first = va_opt.size();
                            va_opt.insert(
                                va_opt.end(), m.body.begin() + (j + 2),
                                m.body.begin() + e
                            );
                            va_opt[first].space = t.space || carry;
                            carry = false;
                        } else {
                            carry |= t.space;
                            if ((va_opt.size() >= 2 && hash_hash_at(va_opt, va_opt.size() - 2))
                                || hash_hash_at(m.body, e + 1)) {
                                Token pm = t;
                                pm.kind = Tok::Eof;
                                va_opt.push_back(pm);
                            }
                        }
                        j = e;
                        continue;
                    }
                    va_opt.push_back(t);
                    if (carry) va_opt.back().space = true, carry = false;
                }
                va_tail = carry;
                carry = false;
                bp = &va_opt;
            }
        }
        Vec<Token>& seq = take_seq();
        subst(*bp, bp == &m.body && m.info.size() == bp->size(), seq);
        bool body_tail = carry || va_tail;
        if (!seq.empty()) seq[0].space = at.space;
        carry = false;
        open_dst = nullptr;
        for (usize k = 0; k < seq.size(); ++k) {
            Token t = seq[k];
            t.line = at.line;
            t.col = at.col;
            t.line_start = false;
            if (carry) t.space = true, carry = false;
            usize had = dst->size();
            if ((t.kind == Tok::Ident && is_macro_or_builtin(t.sym) && try_expand_from(t, seq, k))
                || (kw_macros && is_keyword(t.kind) && try_expand_keyword(t, seq, k))) {
                carry = (dst->size() == had && t.space && k > 0) || tail_space;
                if (k + 1 < seq.size()) open_dst = nullptr;
                continue;
            }
            dst->push_back(t);
            if (incomplete_dst == dst && incomplete_at + 1 == dst->size()) {
                for (++k; k < seq.size(); ++k) {
                    Token u = seq[k];
                    u.line = at.line;
                    u.col = at.col;
                    u.line_start = false;
                    dst->push_back(u);
                }
                open_dst = nullptr;
                break;
            }
            open_dst = k + 1 == seq.size() ? dst : nullptr;
            open_at = dst->size() - 1;
        }
        tail_space = carry || body_tail;
        pop_active(name);
        give_args();
        give_seq();
    }

    void push_pop_macro(bool push, StringView name) {
        u32 sym = interner().intern(name);
        if (push) {
            const Macro* m = macros.find(sym);
            if (!open_reads.empty()) note_dep(sym, value_of(sym));
            pushed_macros.push_back({sym, {m != nullptr, m ? *m : Macro{}}});
            return;
        }
        for (usize k = pushed_macros.size(); k-- > 0;)
            if (pushed_macros[k].first == sym) {
                unit_change(sym);
                if (pushed_macros[k].second.first) {
                    macros[sym] = std::move(pushed_macros[k].second.second);
                    note_macro(sym);
                } else {
                    macros.erase(sym);
                }
                pushed_macros.erase(pushed_macros.begin() + k);
                log_change(sym);
                return;
            }
    }
    Vec<u32> poisoned;
    [[gnu::noinline]] void poison_names() {
        for (; !at_line_end(); ++i) {
            if (in[i].kind != Tok::Ident) fatal(in[i].loc(), "invalid #pragma GCC poison directive");
            u32 sym = in[i].sym;
            if (macros.find(sym) && !contains(poisoned, sym)) {
                Diagnostic g;
                g.loc = in[i].loc();
                g.severity = DiagSeverity::Warning;
                g.message = "poisoning existing macro \"" + String(interner().name(sym)) + "\"";
                diag_report(std::move(g));
            }
            if (!contains(poisoned, sym)) poisoned.push_back(sym);
            note_macro(sym);
        }
    }
    [[gnu::noinline]] void poisoned_use(const Token& t) {
        if (contains(poisoned, t.sym)) error(t.loc(), "attempt to use poisoned \"{}\"", interner().name(t.sym));
    }
    Vec<u64> pragma_messages_done;
    [[gnu::noinline]] bool pragma_message_operator(const Token& str, const Token& op) {
        SrcLoc loc{use_line(op), use_line(op) == op.line ? op.col : 1};
        String sp = spell(str), d;
        usize q = sp.find('"');
        if (q == String::npos) return false;
        for (usize i = q + 1; i + 1 < sp.size(); ++i)
            d += sp[i] == '\\' && (sp[i + 1] == '"' || sp[i + 1] == '\\') ? sp[++i] : sp[i];
        StringView s = d;
        auto blank = [&](usize at) { return at < s.size() && (s[at] == ' ' || s[at] == '\t'); };
        auto word = [&](StringView w) {
            return s.starts_with(w) && (s.size() == w.size() || blank(w.size()) || s[w.size()] == '(' || s[w.size()] == '"');
        };
        auto skip_space = [&] {
            while (blank(0)) s.remove_prefix(1);
        };
        skip_space();
        int level = 0;
        if (word("GCC")) {
            s.remove_prefix(3);
            skip_space();
            level = word("error") ? 2 : word("warning") ? 1 : -1;
            if (level < 0) return false;
            s.remove_prefix(level == 2 ? 5 : 7);
            skip_space();
            loc.col = 1 + u32(d.size() - s.size());
        } else if (!word("message") || lx.preprocessed) {
            return false;
        } else {
            s.remove_prefix(7);
        }
        Vec<Token> toks;
        String text(s);
        if (!text.empty()) lex_code(text, loc, lx, toks);
        usize j = !toks.empty() && toks[0].kind == Tok::LParen;
        String msg;
        for (; j < toks.size() && toks[j].kind == Tok::StrLit; ++j) msg += lx.strings[toks[j].str];
        if (msg.empty() && level) return false;
        u64 key = u64(loc.line) << 32 ^ u64(str.col) << 20 ^ str.line;
        if (!contains(pragma_messages_done, key)) {
            pragma_messages_done.push_back(key);
            pp_message(loc, level, std::move(msg));
        }
        return level != 0;
    }
    template <class Seq>
    bool pragma_push_pop(const Seq& seq, usize& k) {
        if (k + 3 >= seq.size() || seq[k + 1].kind != Tok::LParen || seq[k + 2].kind != Tok::StrLit
            || seq[k + 3].kind != Tok::RParen)
            return false;
        StringView s = lx.strings[seq[k + 2].str];
        auto skip_space = [&] {
            while (!s.empty() && (s[0] == ' ' || s[0] == '\t')) s.remove_prefix(1);
        };
        skip_space();
        if (strict_directives && (s.starts_with("GCC") || s.starts_with("message"))
            && pragma_message_operator(seq[k + 2], seq[k])) [[unlikely]] {
            k += 3;
            return true;
        }
        if (program_files && s == "once") {
            once[program_files->id[cur_file]] = 1;
            k += 3;
            return true;
        }
        bool push = s.starts_with("push_macro");
        if (!push && !s.starts_with("pop_macro")) return false;
        s.remove_prefix(push ? 10 : 9);
        skip_space();
        if (!s.starts_with("(")) return false;
        s.remove_prefix(1);
        skip_space();
        usize q = s.size() > 1 && s[0] == '"' ? s.find('"', 1) : StringView::npos;
        if (q == StringView::npos) return false;
        StringView name = s.substr(1, q - 1);
        s.remove_prefix(q + 1);
        skip_space();
        if (s != ")") return false;
        push_pop_macro(push, name);
        k += 3;
        return true;
    }
    template <class Seq>
    bool defined_from(const Token& t, const Seq& seq, usize& k) {
        usize j = k + 1;
        bool paren = j < seq.size() && seq[j].kind == Tok::LParen;
        j += paren;
        if (j >= seq.size() || (seq[j].kind != Tok::Ident && !is_keyword(seq[j].kind)))
            fatal(t.loc(), "operator 'defined' requires an identifier");
        Token v = t;
        v.kind = Tok::IntLit;
        v.suffix = 0;
        v.ival = is_defined(name_sym(seq[j]));
        if (paren && (++j >= seq.size() || seq[j].kind != Tok::RParen)) fatal(t.loc(), "missing ')' after 'defined'");
        dst->push_back(v);
        k = j;
        return true;
    }
    template <class Seq>
    bool try_expand_from(const Token& t, const Seq& seq, usize& k) {
        static const u32 sym_ndebug = interner().intern("NDEBUG");
        tail_space = false;
        if (in_condition && t.sym == sym_defined && t.kind == Tok::Ident) [[unlikely]]
            return defined_from(t, seq, k);
        if (t.sym == builtin_syms[BPragma] && t.kind == Tok::Ident) [[unlikely]]
            return pragma_push_pop(seq, k);
        if (!needs_expansion_check(t.sym)) return false;
        if (t.kind == Tok::Ident && (t.suffix & SufPainted)) return false;
        if ((t.sym == builtin_syms[BHasCAttr] || t.sym == builtin_syms[BHasCppAttr] || t.sym == builtin_syms[BHasAttr]
             || t.sym == builtin_syms[BHasBuiltin])
            && t.kind == Tok::Ident && k + 3 < seq.size()
            && seq[k + 1].kind == Tok::LParen && (seq[k + 2].kind == Tok::Ident || is_keyword(seq[k + 2].kind))) {
            String arg(interner().name(name_sym(seq[k + 2])));
            usize e = k + 3;
            if (e + 2 < seq.size() && seq[e].kind == Tok::ColonColon && seq[e + 1].kind == Tok::Ident)
                arg += "::", arg += interner().name(seq[e + 1].sym), e += 2;
            if (seq[e].kind == Tok::RParen) {
                Token v = t;
                v.kind = Tok::IntLit;
                v.suffix = SufLong;
                v.ival = query_value(interner().name(t.sym), arg, false);
                dst->push_back(v);
                k = e;
                return true;
            }
        }
        Macro* it = macros.find(t.sym);
        bool builtin_assert = false;
        if (it && t.sym == builtin_syms[BAssert] && !it->function_like && it->body.size() == 1
            && it->body[0].kind == Tok::Ident && it->body[0].sym == builtin_syms[BAssert])
            it = nullptr, builtin_assert = true;
        if (builtin_assert && !open_reads.empty()) [[unlikely]]
            note_dep(sym_ndebug, macros.contains(sym_ndebug) ? "\x02" : "\x01");
        if (!it && t.sym == sym_line) {
            Token l = t;
            l.kind = Tok::IntLit;
            l.suffix = 0;
            u32 at = use_line(t);
            const LineState* st = line_states.empty() ? nullptr : line_state(map_file(at));
            l.ival = logical_line(at) + (st ? st->delta : 0);
            dst->push_back(l);
            return true;
        }
        if (!it && t.kind == Tok::Ident) {
            if (t.sym == builtin_syms[BCounter] || t.sym == builtin_syms[BIncludeLevel]) {
                Token c = t;
                c.kind = Tok::IntLit;
                c.suffix = 0;
                c.ival = t.sym == builtin_syms[BCounter] ? next_counter++
                    : program_files                  ? i64(frames.size())
                                              : include_level(use_line(t));
                if (t.sym == builtin_syms[BCounter] && !open_reads.empty() && !replaying) {
                    read_log.push_back({0, 0, 4, {}});
                    if (share) note_dep(t.sym, {});
                }
                dst->push_back(c);
                return true;
            }
            if (t.sym == builtin_syms[BDate] || t.sym == builtin_syms[BTime]) {
                std::time_t now;
                const char* sde = std::getenv("SOURCE_DATE_EPOCH");
                if (sde) {
                    char* end = nullptr;
                    errno = 0;
                    long long v = std::strtoll(sde, &end, 10);
                    if (errno || end == sde || *end || v < 0 || v > 253402300799LL)
                        fatal(t.loc(), "environment variable 'SOURCE_DATE_EPOCH' must expand to a non-negative integer "
                                       "less than or equal to 253402300799");
                    now = static_cast<std::time_t>(v);
                } else {
                    Track::uncacheable("__DATE__ / __TIME__");
                    now = std::time(nullptr);
                }
                char buf[32];
                std::strftime(buf, sizeof buf, t.sym == builtin_syms[BDate] ? "%b %e %Y" : "%H:%M:%S",
                              sde ? std::gmtime(&now) : std::localtime(&now));
                Token c = t;
                c.kind = Tok::StrLit;
                c.str = u32(lx.strings.size());
                lx.strings.push_back(buf);
                dst->push_back(c);
                return true;
            }
        }
        if (!it && (t.sym == sym_file || (t.sym == builtin_syms[BBaseFile] && t.kind == Tok::Ident))) {
            Token f = t;
            f.kind = Tok::StrLit;
            f.str = u32(lx.strings.size());
            const char* df = diag_file();
            u32 at = use_line(t);
            String name;
            if (t.sym == sym_file) {
                String file(map_file(at));
                const LineState* st = line_states.empty() ? nullptr : line_state(file);
                name = st && !st->name.empty() ? st->name : !file.empty() ? file : df && *df ? String(df) : "input.c";
            } else {
                for (const auto& [first, unit] : unit_base_files)
                    if (first <= at) name = unit;
                if (name.empty()) name = df && *df ? String(df) : "input.c";
            }
            for (usize m = macro_prefix_map.size(); m-- > 0;)
                if (name.starts_with(macro_prefix_map[m].first)) {
                    name = macro_prefix_map[m].second + name.substr(macro_prefix_map[m].first.size());
                    break;
                }
            lx.strings.push_back(std::move(name));
            dst->push_back(f);
            return true;
        }
        if (!it && builtin_assert && !lx.preprocessed && k + 1 < seq.size() && seq[k + 1].kind == Tok::LParen
            && !macros.contains(sym_ndebug)) {
            usize r = k + 1;
            for (int depth = 0; r < seq.size(); ++r)
                if (seq[r].kind == Tok::LParen) ++depth;
                else if (seq[r].kind == Tok::RParen && --depth == 0) break;
            if (r < seq.size()) {
                Vec<Token> arg;
                for (usize i = k + 2; i < r; ++i) {
                    arg.push_back(seq[i]);
                    if constexpr (std::is_same_v<Seq, TokenSpan>)
                        if (i > k + 2) arg.back().space = gap(seq[i - 1], seq[i]);
                }
                Token a = t;
                a.suffix |= SufPainted;
                painted = true;
                dst->push_back(a);
                dst->push_back(seq[k + 1]);
                dst->push_back(stringify(arg, t));
                Token c = t;
                c.kind = Tok::Comma, c.suffix = 0, c.ival = 0;
                dst->push_back(c);
                ++k;
                return true;
            }
        }
        if (!it) {
            if (builtin_assert && k + 1 >= seq.size() && macros.contains(sym_ndebug)) {
                Token v = t;
                v.sym = interner().intern("__ftl_assert_off");
                dst->push_back(v);
                return true;
            }
            if (!builtin_assert || k + 1 >= seq.size() || seq[k + 1].kind != Tok::LParen
                || !macros.contains(sym_ndebug))
                return false;
            MacroArgs& args = take_args();
            k += 2;
            collect_args(seq, k, args);
            --k;
            give_args();
            Token v = t;
            for (Tok kind : {Tok::LParen, Tok::LParen, Tok::KwVoid, Tok::RParen, Tok::IntLit, Tok::RParen}) {
                v.kind = kind;
                v.ival = 0;
                v.suffix = 0;
                dst->push_back(v);
            }
            return true;
        }
        if (is_active(t.sym)) {
            if (t.kind != Tok::Ident) return false;
            Token u = t;
            if (t.sym <= u32(Tok::KwNoexcept) - kw_base) u.kind = static_cast<Tok>(kw_base + t.sym), u.ival = 0;
            u.suffix |= SufPainted;
            dst->push_back(u);
            painted = true;
            return true;
        }
        if (it->info.size() != it->body.size()) prepare(*it);
        const Macro& m = *it;
        if (m.function_like && (k + 1 >= seq.size() || seq[k + 1].kind != Tok::LParen)) return false;
        MacroArgs& args = take_args();
        struct Busy {
            MacroTable& t;
            explicit Busy(MacroTable& t) : t(t) { ++t.busy; }
            ~Busy() {
                if (--t.busy == 0 && !t.retired.v.empty()) [[unlikely]] t.retired.v.clear();
            }
        } busy(macros);
        if (m.function_like) {
            usize name_at = k;
            k += 2;
            collect_args(seq, k, args);
            --k;
            if constexpr (std::is_same_v<Seq, TokenSpan>) {
                if (!args_closed) {
                    StringView mn = interner().name(t.sym);
                    fatal(t.loc(), "unterminated argument list invoking macro '{}'", mn);
                }
            } else if (!args_closed) {
                k = name_at;
                give_args();
                incomplete_dst = dst;
                incomplete_at = dst->size();
                return false;
            }
        }
        if (lx.macro_at.empty() || lx.macro_at.back().line != t.line || lx.macro_at.back().col != t.col)
            lx.macro_at.push_back(t.loc());
        usize before = dst->size();
        expand(t, m, t.sym, args);
        give_args();
        if (incomplete_dst == dst && incomplete_at >= before && incomplete_at < dst->size()) {
            incomplete_dst = nullptr;
            usize at = incomplete_at, j = k + 1;
            Vec<Token> call(dst->begin() + at, dst->end());
            int depth = 0;
            for (const Token& c : call) depth += (c.kind == Tok::LParen) - (c.kind == Tok::RParen);
            for (; depth > 0 && j < seq.size() && seq[j].kind != Tok::Eof; ++j) {
                call.push_back(seq[j]);
                if constexpr (std::is_same_v<Seq, TokenSpan>)
                    call.back().space = gap(seq[j - 1], seq[j]);
                depth += (seq[j].kind == Tok::LParen) - (seq[j].kind == Tok::RParen);
            }
            if (depth == 0) {
                dst->resize(at);
                usize h = 0;
                if (try_expand_from(call[0], call, h)) {
                    for (++h; h < call.size(); ++h) dst->push_back(call[h]);
                    k = j - 1;
                    return true;
                }
                dst->insert(dst->end(), call.begin(), call.end());
                return true;
            }
            incomplete_dst = dst;
        }
        if (dst->size() > before && (dst->back().kind == Tok::Ident || (kw_macros && is_keyword(dst->back().kind)))
            && k + 1 < seq.size() && seq[k + 1].kind == Tok::LParen && open_dst == dst && open_at + 1 == dst->size()) {
            u32 s = name_sym(dst->back());
            const Macro* f = macros.find(s);
            if (f && f->function_like && !is_active(s) && !(dst->back().suffix & SufPainted)) {
                Token u = dst->back();
                dst->pop_back();
                Token v = u;
                v.kind = Tok::Ident;
                v.sym = s;
                if (!try_expand_from(v, seq, k)) dst->push_back(u);
            }
        }
        return true;
    }

    Vec<Token> arg_commas;
    Vec<Token>* incomplete_dst = nullptr;
    usize incomplete_at = 0;
    Vec<Token>* open_dst = nullptr;
    usize open_at = 0;
    template <class Seq>
    void collect_args(const Seq& seq, usize& k, MacroArgs& args) {
        int depth = 0;
        args.add();
        arg_commas.clear();
        args_closed = false;
        args_from_source = std::is_same_v<Seq, TokenSpan>;
        for (; k < seq.size(); ++k) {
            Tok kind = seq[k].kind;
            if (kind == Tok::Eof) break;
            if constexpr (std::is_same_v<Seq, TokenSpan>)
                if (kind == Tok::Hash && seq[k].line_start && &seq[k] == &in[k]) {
                    usize was = i;
                    i = k;
                    in_args = true;
                    u32 line_was = expansion_line;
                    directive();
                    expansion_line = line_was;
                    in_args = false;
                    k = i - 1;
                    i = was;
                    continue;
                }
            if (kind == Tok::LParen) ++depth;
            if (kind == Tok::RParen && depth-- == 0) {
                ++k;
                args_closed = true;
                break;
            }
            if (kind == Tok::Comma && depth == 0) {
                Token c = seq[k];
                if constexpr (std::is_same_v<Seq, TokenSpan>)
                    if (k > 0) c.space = gap(seq[k - 1], seq[k]);
                arg_commas.push_back(c);
                args.add();
                continue;
            }
            args.back().push_back(seq[k]);
            if constexpr (std::is_same_v<Seq, TokenSpan>) {
                if (args.back().size() > 1) args.back().back().space = gap(seq[k - 1], seq[k]);
                if (!poisoned.empty() && kind == Tok::Ident) [[unlikely]]
                    poisoned_use(seq[k]);
            }
        }
        if (args.size() == 1 && args[0].empty()) args.clear();
    }

    void unpaint(usize from) {
        for (usize k = from; k < dst->size(); ++k)
            if (name_sym((*dst)[k]) != ~0u) (*dst)[k].suffix &= u8(~SufPainted);
        painted = false;
    }
    template <bool Kw>
    bool run_tokens() {
        while (in[i].kind != Tok::Eof) {
            const Token& t = in[i];
            if (t.kind == Tok::Hash && t.line_start) {
                space_next = false;
                directive();
                if (!Kw && kw_macros) return false;
                continue;
            }
            if (t.kind == Tok::Ident && needs_expansion_check(t.sym)) {
                if (!poisoned.empty()) [[unlikely]]
                    poisoned_use(t);
                usize k = i, k0 = i, had = dst->size();
                expansion_line = t.line;
                if (try_expand_from(t, in, k)) {
                    i = k + 1;
                    space_next = (dst->size() == had && k0 > 0 && gap(in[k0 - 1], t)) || tail_space;
                    if (painted) unpaint(had);
                    continue;
                }
            } else if (Kw && is_keyword(t.kind)) {
                usize k = i, had = dst->size();
                expansion_line = t.line;
                if (try_expand_keyword(t, in, k)) {
                    i = k + 1;
                    if (painted) unpaint(had);
                    continue;
                }
            }
            usize j = i + 1;
            if (use_filter) {
                const Token* u = in.p + j;
                const u8* mm = maybe_macro.data();
                usize mn = maybe_macro.size();
                for (;; ++u)
                    if (u->kind == Tok::Ident ? u->sym < mn && mm[u->sym]
                                              : u->kind == Tok::Eof || (u->kind == Tok::Hash && u->line_start)
                                                    || (Kw && is_keyword(u->kind)))
                        break;
                j = usize(u - in.p);
            }
            usize at = dst->size();
            if (j - i <= 4) {
                for (usize k = i; k < j; ++k) dst->push_back(in[k]);
            } else {
                dst->insert(dst->end(), &in[i], &in[i] + (j - i));
            }
            if (space_next) (*dst)[at].space = true, space_next = false;
            i = j;
        }
        return true;
    }
    ProgramFiles* program_files = nullptr;
    TokenSpan all{nullptr, 0};
    struct Frame {
        TokenSpan in;
        usize i;
        u32 file;
        usize ifs;
        Vec<Token> own;
        String line_file;
        Vec<LineState> line_saved;
    };
    Vec<Frame> frames;
    Vec<Token> own;
    u32 cur_file = 0;
    bool in_args = false;
    Vec<u8> once;
    Vec<u32> guards;
    Vec<Vec<Token>> late, late_builtin;
    TokenSpan file_span(u32 f) {
        usize n = program_files->tok_begin.size() - 1;
        if (f >= n) {
            late.resize(program_files->late_files.size());
            if (late[f - n].empty()) {
                auto [text, line] = program_files->late_files[f - n];
                u32 twin = program_files->id_file[program_files->id[f]];
                Vec<Token> v;
                if (twin != f && text.empty()) {
                    TokenSpan t = file_span(twin);
                    u32 from = first_line_of(twin);
                    v.assign(t.p, t.p + t.n);
                    for (Token& x : v) x.line = x.line - from + line;
                } else {
                    RawLexer rl(text.data(), text.data() + text.size(), lx, v);
                    rl.line = line;
                    rl.run();
                }
                for (const Token& x : v)
                    if (x.kind == Tok::Ident) lx.pasted_syms.push_back(x.sym);
                late[f - n] = std::move(v);
            }
            return TokenSpan(late[f - n]);
        }
        return {all.p + program_files->tok_begin[f], program_files->tok_begin[f + 1] - program_files->tok_begin[f]};
    }
    u32 first_line_of(u32 f) const {
        usize n = program_files->tok_begin.size() - 1;
        return f < n ? program_files->first_line[f] : program_files->late_files[f - n].second;
    }
    TokenSpan reading(u32 f) {
        TokenSpan s = file_span(f);
        if (program_files->units.empty()) return s;
        usize n = program_files->tok_begin.size() - 1;
        u32 first = first_line_of(f);
        u32 end = f < n ? program_files->first_line[f + 1] : program_files->late_end[f - n];
        u32 base = program_files->next_line;
        program_files->next_line += end - first;
        own.assign(s.p, s.p + s.n);
        static const u32 sym_support = interner().intern("__ftl_support");
        bool support = false;
        for (Token& t : own) {
            t.line += base - first;
            if (t.kind == Tok::Ident && t.sym == sym_support) support = !support;
            if (t.kind == Tok::StrLit) {
                String text = lx.strings[t.str];
                SrcLoc at = support && share ? SrcLoc{~0u, t.str} : t.loc();
                t.str = u32(lx.strings.size());
                lx.strings.push_back(std::move(text));
                copied_strings.push_back({t.str, at});
            }
        }
        Vec<LineMapEntry>& map = program_files->map;
        const LineMapEntry* at = line_map_find(&map, first);
        usize k = at ? usize(at - map.data()) : 0;
        for (usize e = map.size(); k < e && map[k].first < end; ++k) {
            u32 from = max(map[k].first, first);
            LineMapEntry copy{map[k].file, from + base - first, map[k].orig_line + from - map[k].first};
            map.push_back(std::move(copy));
        }
        program_files->line_alias.push_back({base, first});
        if (share)
            program_files->line_reads.push_back({base, open_reads.empty() ? 0 : open_reads.back().n}),
                unit_files.insert(program_files->id[f]);
        Vec<u8>& ml = *program_files->main_lines;
        ml.resize(base, 0);
        ml.resize(program_files->next_line, share && !unit_langs ? 0 : 2);
        if (f == program_files->units[unit_at].root)
            std::fill(ml.begin() + base + (program_files->units[unit_at].main_line - first),
                      ml.end() - (share && !unit_langs ? 2 : 0), u8{1});
        return TokenSpan(own);
    }
    Vec<Pair<u32, SrcLoc>> copied_strings;
    void order_unit_strings(usize base, u32 strings_from) {
        if (!program_files || program_files->units.empty()) return;
        const Vec<Pair<u32, u32>>& order = program_files->order;
        struct Key {
            u32 rank, line, col, index;
        };
        Vec<Key> keys;
        keys.reserve(copied_strings.size());
        for (auto [index, at] : copied_strings) {
            auto it = std::upper_bound(order.begin(), order.end(), at.line,
                                       [](u32 l, const Pair<u32, u32>& p) { return l < p.first; });
            keys.push_back({it == order.begin() ? 0 : it[-1].second, at.line, at.col, index});
        }
        sort(keys, [](const Key& a, const Key& b) {
            return a.rank != b.rank ? a.rank < b.rank : a.line != b.line ? a.line < b.line : a.col != b.col ? a.col < b.col : a.index < b.index;
        });
        usize n = lx.strings.size() - strings_from;
        Vec<u32> to(n, ~0u);
        u32 next = strings_from;
        for (const Key& k : keys) to[k.index - strings_from] = next++;
        for (u32& t : to)
            if (t == ~0u) t = next++;
        Vec<String> moved(n);
        for (usize j = 0; j < n; ++j) moved[to[j] - strings_from] = std::move(lx.strings[strings_from + j]);
        for (usize j = 0; j < n; ++j) lx.strings[strings_from + j] = std::move(moved[j]);
        for (usize k = base; k < dst->size(); ++k) {
            Token& t = (*dst)[k];
            if ((t.kind == Tok::StrLit || t.kind == Tok::PPNumber || t.kind == Tok::EmbedLit) && t.str >= strings_from) t.str = to[t.str - strings_from];
            if (t.spelling > strings_from) t.spelling = to[t.spelling - 1 - strings_from] + 1;
        }
    }
    void start_program_files(ProgramFiles* pf) {
        program_files = pf;
        share = pf->share;
        all = in;
        once.assign(pf->first_line.size(), 0);
        guards.assign(pf->first_line.size(), ~u32{0});
        pf->order.clear(), pf->out_at.clear();
        if (!pf->units.empty()) return begin_unit();
        in = file_span(0);
        next_rank(0);
    }
    usize unit_at = 0;
    u32 cur_target = ~0u;
    bool saving_target = false;
    void begin_unit() {
        const ProgramFiles::UnitFiles& u = program_files->units[unit_at];
        std::ranges::fill(once, 0);
        ns_open.clear(), ns_scanned = dst->size();
        expansion_line = 0;
        line_states.clear(), open_ifs.clear();
        unit_base_files.push_back({program_files->next_line, u.base});
        program_files->unit_lines.push_back(program_files->next_line);
        diag_set_unit_lines(&program_files->unit_lines);
        macros.show_text(u.intrinsics);
        if (u.intrinsics && macros.text_at)
            for (const MacroTable::Lazy& e : macros.lazy)
                if (e.src == MacroTable::text_src) user_macros.insert(e.sym);
        in = reading(u.root), i = 0, cur_file = u.root;
        if (u.target != cur_target) {
            restore(target_saved);
            cur_target = u.target;
            if (u.target != ~0u) {
                frames.push_back({in, 0, u.root, 0, std::move(own)});
                in = reading(u.target), cur_file = u.target;
                saving_target = true;
            }
        }
        next_rank(in[0].line);
    }
    bool next_unit() {
        if (!program_files || program_files->units.empty()) return false;
        if (!open_ifs.empty()) end_of_input_in_group(open_ifs.back());
        restore(unit_saved);
        next_counter = 0, pushed_macros.clear(), user_macros.clear(), poisoned.clear();
        if (share) note_unit_reads();
        if (++unit_at == program_files->units.size()) return false;
        static const u32 sym_tu_end = interner().intern("__ftl_tu_end");
        Token end = in[i];
        end.kind = Tok::Ident, end.sym = sym_tu_end, end.line_start = true, end.space = false;
        dst->push_back(end);
        if (unit_langs && (*unit_langs)[unit] != (*unit_langs)[unit + 1]) end_sharing();
        if (unit_langs) switch_language((*unit_langs)[++unit]);
        begin_unit();
        return true;
    }

    void next_rank(u32 line) const {
        program_files->order.push_back({line, u32(program_files->order.size())});
        program_files->out_at.push_back(u32(dst->size()));
    }
    u32 guard_of(u32 f) {
        if (guards[f] != ~u32{0}) return guards[f];
        static const u32 s_if = interner().intern("if"), s_ifdef = interner().intern("ifdef"),
                         s_ifndef = interner().intern("ifndef"), s_endif = interner().intern("endif"),
                         s_else = interner().intern("else"), s_elif = interner().intern("elif"),
                         s_elifdef = interner().intern("elifdef"), s_elifndef = interner().intern("elifndef");
        TokenSpan s = file_span(f);
        guards[f] = 0;
        usize lead = 0;
        while (lead + 1 < s.size() && s[lead].kind == Tok::Hash && s[lead + 1].line_start) ++lead;
        s = TokenSpan(&s[lead], s.size() - lead);
        if (s.size() < 4 || s[0].kind != Tok::Hash || name_sym(s[1]) != s_ifndef || s[2].kind != Tok::Ident
            || !(s[3].line_start || s[3].kind == Tok::Eof))
            return 0;
        int depth = 0;
        usize k = 0;
        for (; k + 1 < s.size(); ++k) {
            if (s[k].kind != Tok::Hash || !s[k].line_start || s[k + 1].line_start) continue;
            u32 n = name_sym(s[k + 1]);
            if (n == s_if || n == s_ifdef || n == s_ifndef) ++depth;
            else if (n == s_endif && --depth == 0) break;
            else if (depth == 1 && (n == s_else || n == s_elif || n == s_elifdef || n == s_elifndef)) return 0;
        }
        for (k += 2; k < s.size() && s[k].kind != Tok::Eof && !s[k].line_start; ++k) {}
        if (k < s.size() && s[k].kind == Tok::Eof) guards[f] = s[2].sym;
        return guards[f];
    }
    void include_program_file(SrcLoc loc) {
        auto f = i32(in[i].ival);
        bool angle = in[i].suffix & 1, next = in[i].suffix & 2;
        ++i;
        if (f == ProgramFiles::Unseen) {
            String name = lx.strings[in[i++].str].substr(1);
            skip_line();
            return include_named(loc, name, angle, next);
        }
        skip_line();
        include_file(loc, f);
    }
    void include_named(SrcLoc loc, const String& name, bool angle, bool next) {
        i32 f = program_files->late(program_files->resolver, cur_file, name, angle, next);
        if (f != ProgramFiles::Builtin) return include_file(loc, f);
        Vec<Token>& v = late_builtin.emplace_back();
        ProgramFiles* was = exchange(lex_options.files, nullptr);
        String text = "#include <" + name + ">\n";
        RawLexer rl(text.data(), text.data() + text.size(), lx, v);
        rl.line = loc.line;
        rl.run();
        lex_options.files = was;
        frames.push_back({in, i, cur_file, open_ifs.size(), std::move(own)});
        in = TokenSpan(v), i = 0;
    }
    void include_file(SrcLoc loc, i32 f) {
        if (f == ProgramFiles::EmptyName) fatal(loc, "empty file name in #include");
        if (f < 0) fatal(loc, "'{}' file not found", program_files->missing[-3 - f]);
        if (in_args) fatal(loc, "#include among a macro's arguments is not supported by FTLC yet");
        auto file = u32(f);
        program_files->taken.push_back({loc.line, file});
        u32 twin = program_files->id_file[program_files->id[file]];
        once.resize(program_files->id_file.size()), guards.resize(program_files->id.size(), ~u32{0});
        if (sharing() && !shared_include(file, twin)) return;
        if (once[program_files->id[file]] || (guard_of(twin) && macros.contains(guards[twin]))) return;
        if (frames.size() >= 200) fatal(loc, "#include nested too deeply (200 levels)");
        if (sharing()) open_read(file);
        frames.push_back({in, i, cur_file, open_ifs.size(), std::move(own)});
        program_files->pushed.push_back(file);
        in = reading(file);
        i = 0;
        cur_file = file;
        frames.back().line_file = map_file(in[0].line);
        if (auto it = std::ranges::find(line_states, frames.back().line_file, &LineState::file); it != line_states.end())
            frames.back().line_saved.push_back(std::move(*it)), line_states.erase(it);
        next_rank(program_files->units.empty() ? first_line_of(file) : program_files->line_alias.back().first);
    }
    bool pop_file() {
        if (frames.empty()) return false;
        if (open_ifs.size() > frames.back().ifs) end_of_input_in_group(open_ifs.back());
        if (!open_reads.empty() && open_reads.back().frame == frames.size()) close_read();
        in = frames.back().in, i = frames.back().i, cur_file = frames.back().file;
        own = std::move(frames.back().own);
        erase_if(line_states, [&](const LineState& s) { return s.file == frames.back().line_file; });
        for (LineState& s : frames.back().line_saved) line_states.push_back(std::move(s));
        frames.pop_back();
        saving_target = saving_target && !frames.empty();
        next_rank(i ? min(in[i].line, in[i - 1].line + 1) : in[i].line);
        return true;
    }
    void run() {
        do {
            do {
                if (kw_macros || !run_tokens<false>()) run_tokens<true>();
            } while (pop_file());
        } while (next_unit());
        if (!open_ifs.empty()) end_of_input_in_group(open_ifs.back());
        dst->push_back(in[i]);
        if (unit_langs) switch_language(lib_cxx);
    }
    const Vec<u8>* unit_langs = nullptr;
    usize unit = 0;
    bool lib_cxx = false;
    bool tail_space = false;
    bool space_next = false;
    struct SavedBuiltin {
        bool had = false;
        Macro m;
    };
    struct UnitChange {
        u32 sym;
        u32 read;
        u8 kind;
        Macro m;
    };
    Vec<UnitChange> read_log;
    UnorderedMap<u32, Pair<u32, u32>> reads;
    UnorderedSet<u32> unit_reads;
    struct Saved {
        Vec<Pair<u32, SavedBuiltin>> log;
        Vec<u8> in;
    };
    Saved unit_saved;
    Saved target_saved;
    void restore(Saved& saved) {
        for (auto& [sym, b] : saved.log) {
            if (sym < def_read.size()) def_read[sym] = 0;
            if (b.had) macros[sym] = std::move(b.m), note_macro(sym);
            else macros.erase(sym);
            saved.in[sym] = 0;
        }
        saved.log.clear();
    }
    bool share = false, no_new_read = false;
    void unit_change(u32 sym) {
        Saved& saved = saving_target ? target_saved : unit_saved;
        if (!((program_files && !program_files->units.empty()) || saving_target)) return;
        if (sym >= saved.in.size()) saved.in.resize(sym + 256);
        if (exchange(saved.in[sym], 1)) return;
        SavedBuiltin& b = saved.log.emplace_back(sym, SavedBuiltin{}).second;
        if (Macro* m = macros.find(sym)) b = {true, macros.busy ? *m : std::move(*m)};
    }
    u32 replaying = 0;
    Vec<u32> def_read;
    static constexpr u32 text_bit = 1u << 31;
    void set_def_read(u32 sym, u32 n) {
        if (sym >= def_read.size()) def_read.resize(sym + 256, 0);
        def_read[sym] = n;
    }
    void log_change(u32 sym) {
        if (!share) return;
        if (open_reads.empty()) {
            if (!replaying) set_def_read(sym, 0);
            if (macros.contains(sym)) note_shadow(sym);
            return;
        }
        u32 n = open_reads.back().n;
        if (read_file[n] != program_files->id[cur_file] && !read_guard_of(cur_file).sym && !has_pragma_once(cur_file))
            n |= text_bit;
        if (replaying) return;
        set_def_read(sym, n);
        Macro* m = macros.find(sym);
        if (m) note_shadow(sym);
        read_log.push_back({sym, n, u8(m != nullptr), m ? *m : Macro{}});
    }
    bool has_read(u32 read, u32 guard) {
        return guard != ~0u ? is_defined(guard) : unit_reads.contains(read) || once[read_file[read]];
    }
    void reuse(u32 read, u32 guard) {
        if (!open_reads.empty() && !replaying) read_log.push_back({guard, read, 2, {}});
        if (has_read(read, guard)) return;
        auto it = reads.find(read);
        if (it == reads.end()) return;
        unit_reads.insert(read);
        unit_read_of.try_emplace(read_file[read], read);
        ++replaying;
        for (u32 k = it->second.first; k < it->second.second; ++k) {
            const UnitChange& c = read_log[k];
            if (c.kind == 2) {
                reuse(c.read, c.sym);
            } else if (c.kind == 4) {
                ++next_counter;
            } else if (c.kind == 3) {
                if (has_read(c.read, c.sym)) {
                    if (auto r = reads.find(c.read); r != reads.end()) k = r->second.second - 1;
                    continue;
                }
                unit_reads.insert(c.read);
                unit_read_of.try_emplace(read_file[c.read], c.read);
            } else {
                unit_change(c.sym);
                set_def_read(c.sym, c.read);
                if (c.kind) macros[c.sym] = c.m, note_macro(c.sym), note_shadow(c.sym);
                else macros.erase(c.sym);
            }
        }
        --replaying;
    }
    struct Dep {
        u32 sym;
        u32 via;
        String value;
    };
    struct FileRead {
        Vec<u32> ctx;
        Vec<Dep> deps;
        u32 n;
    };
    struct OpenRead {
        UnorderedSet<u32> defined;
        UnorderedSet<u32> expanded, included;
        Vec<Dep> deps;
        UnorderedMap<u64, Vec<String>> dep_keys;
        u32 n, log_from;
        usize frame, cond;
        Vec<u32> ctx;
        bool kept;
        i64 counter;
    };
    UnorderedMap<u32, Vec<FileRead>> file_reads;
    Vec<OpenRead> open_reads;
    Vec<u32> read_file{0}, read_parent{0};
    UnorderedMap<u32, Vec<Dep>> read_deps;
    UnorderedMap<u32, Vec<u32>> read_nested, reads_inside;
    Vec<u32> read_guard_sym{0};
    struct Use {
        String value;
        u32 sym;
        u32 serial;
    };
    UnorderedMap<u32, Vec<Use>> used_from;
    UnorderedMap<u64, u32> used_at;
    UnorderedMap<u32, Vec<u32>> used_inside;
    UnorderedMap<u64, bool> same_value;
    UnorderedMap<u32, u32> unit_read_of;
    UnorderedSet<u32> unit_files, unit_reads_all;
    Vec<u8> pragma_once;
    Vec<u32> ns_open;
    u32 ns_pending = 0, ns_line = 0;
    usize ns_scanned = 0;
    String macro_value(const Macro* m) const {
        if (!m) return "\x01";
        String v = m->function_like ? "(" : "";
        for (u32 p : m->params) v += interner().name(p), v += ',';
        if (m->variadic) v += "...";
        if (m->function_like) v += ')';
        for (const Token& t : m->body)
            v += t.space ? " " : "", v += t.kind == Tok::StrLit ? '"' + lx.strings[t.str] + '"' + std::to_string(t.suffix) : spell(t);
        return v;
    }
    String value_of(u32 sym) const { return macro_value(macros.find(sym)); }
    void note_define(u32 sym) {
        if (open_reads.empty()) return;
        usize c = cond_now();
        for (OpenRead& r : open_reads)
            if (r.cond == c) r.defined.insert(sym);
    }
    usize cond_now() {
        auto guarded = [&](u32 f) { return read_guard_of(f).plain; };
        usize g = guarded(cur_file);
        for (const Frame& f : frames) g += guarded(f.file);
        return open_ifs.size() - min(g, open_ifs.size());
    }
    void note_dep(u32 sym, const String& value, u32 via = 0) {
        u32 d = sym < def_read.size() ? def_read[sym] : 0;
        if (u32 m = d & ~text_bit; m && !via && m != open_reads.back().n && value != "\x01" && value != "\x03")
            if (auto [at, fresh] = used_at.try_emplace(u64{m} << 32 | sym, 0); fresh || used_from[m][at->second].value != value)
                at->second = u32(used_from[m].size()), used_from[m].push_back({String(value), sym, serial_of(sym)});
        auto own = [&](const OpenRead& r) {
            u32 seen = 0;
            for (u32 a = d & ~text_bit; a; a = read_parent[a])
                if (a == r.n) return ~0u;
                else if (r.included.contains(read_file[a])) {
                    if (!(d & text_bit)) return ~0u;
                    seen = seen ? seen : a;
                }
            return seen;
        };
        for (usize k = open_reads.size(); k-- > 0;) {
            OpenRead& r = open_reads[k];
            u32 o = r.defined.contains(sym) ? ~0u : own(r);
            if (o == ~0u) return;
            bool cond = o && !via && !value.starts_with('\x06');
            u32 w = cond ? o : via;
            Vec<String>& noted = r.dep_keys[u64{sym} << 32 | w];
            String v = sym == builtin_syms[BCounter] ? std::to_string(r.counter) : cond ? "\x06" + value : value;
            if (std::ranges::contains(noted, v)) return;
            noted.push_back(v), r.deps.push_back({sym, w, v});
            if (!via) via = r.n;
        }
    }
    void note_tests(usize j, bool def_only, bool ifndef = false) {
        static const u32 s_define = interner().intern("define"), s_endif = interner().intern("endif");
        if (ifndef && in[j].kind == Tok::Ident && value_of(in[j].sym) == "\x01" && in[j + 1].kind == Tok::Hash
            && in[j + 1].line_start && name_sym(in[j + 2]) == s_define && in[j + 3].kind == Tok::Ident
            && in[j + 3].sym == in[j].sym && in[j + 4].kind != Tok::LParen) {
            usize k = j + 4;
            while (in[k].kind != Tok::Eof && !in[k].line_start) ++k;
            if (in[k].kind == Tok::Hash && name_sym(in[k + 1]) == s_endif) return note_dep(in[j].sym, "\x03");
        }
        bool after_defined = false;
        for (; in[j].kind != Tok::Eof && !in[j].line_start; ++j) {
            if (in[j].kind != Tok::Ident) continue;
            if (in[j].sym == sym_defined) {
                after_defined = true;
                continue;
            }
            String v = value_of(in[j].sym);
            note_dep(in[j].sym, (def_only || after_defined) && v != "\x01" ? String("\x02") : v);
            after_defined = false;
        }
    }
    String first_value(u32 n, u32 sym) const {
        auto it = reads.find(n);
        for (u32 k = it == reads.end() ? 0 : it->second.first; it != reads.end() && k < it->second.second; ++k)
            if (const UnitChange& c = read_log[k]; c.kind == 2) {
                if (String v = first_value(c.read, sym); v != "\x04") return v;
            } else if (c.kind < 2 && c.sym == sym) {
                return c.kind ? macro_value(&c.m) : "\x01";
            }
        return "\x04";
    }
    bool branch_guarded(u32 id) const { return id < read_guards.size() && read_guards[id].sym && !read_guards[id].plain; }
    bool nested_hold(u32 n) {
        auto it = used_inside.find(n);
        if (it == used_inside.end()) return true;
        for (u32 m : it->second) {
            if (!has_read(m, read_guard_sym[m])) continue;
            for (const Use& u : used_from.find(m)->second) {
                if (u.sym < def_read.size() && (def_read[u.sym] & ~text_bit) == m) continue;
                if (u.value == "\x02") {
                    if (!is_defined(u.sym)) return false;
                    continue;
                }
                u32 s = serial_of(u.sym);
                if (s && s == u.serial) continue;
                auto [eq, fresh] = same_value.try_emplace(u64{s} << 32 | u.serial, false);
                if (fresh || !s || !u.serial) eq->second = value_of(u.sym) == u.value;
                if (!eq->second) return false;
            }
        }
        return true;
    }
    u32 serial_of(u32 sym) const {
        const Macro* m = macros.find(sym);
        return m ? m->serial : 0;
    }
    bool deps_hold(const Vec<Dep>& deps, u32 n) const {
        return std::ranges::all_of(deps, [&](const Dep& d) {
            bool cond = d.value.starts_with('\x06'), has = d.via && unit_read_of.contains(read_file[d.via]);
            if (cond ? !has : has && !branch_guarded(read_file[d.via])) return true;
            String v = d.sym == builtin_syms[BCounter] ? std::to_string(next_counter) : value_of(d.sym);
            StringView want = StringView(d.value).substr(cond);
            if (want == "\x03") return v == "\x01" || v == first_value(n, d.sym);
            return v == want || (want == "\x02" && v != "\x01");
        });
    }
    bool has_pragma_once(u32 file) {
        u32 id = program_files->id[file];
        if (pragma_once.size() <= id) pragma_once.resize(program_files->id_file.size(), 0);
        if (!pragma_once[id]) {
            static const u32 s_pragma = interner().intern("pragma"), s_once = interner().intern("once");
            TokenSpan s = file_span(file);
            pragma_once[id] = 1;
            for (usize k = 0; k + 2 < s.size(); ++k)
                if (s[k].kind == Tok::Hash && s[k].line_start && name_sym(s[k + 1]) == s_pragma && s[k + 2].kind == Tok::Ident
                    && s[k + 2].sym == s_once && !s[k + 2].line_start)
                    pragma_once[id] = 2;
        }
        return pragma_once[id] == 2;
    }
    Vec<u8> file_state;
    u8 file_state_of(u32 file) {
        u32 id = program_files->id[file];
        if (file_state.size() <= id) file_state.resize(program_files->id_file.size(), 0);
        if (file_state[id]) return file_state[id];
        file_state[id] = 1;
        TokenSpan s = file_span(file);
        Vec<u8> braces;
        usize inside = 0, parens = 0;
        bool is_static = false, is_const = false, call = false, ns = false, in_static = false, first = true, init = false;
        auto fresh = [&] { is_static = is_const = call = ns = init = false, parens = 0, first = true; };
        for (usize k = 0; k < s.size(); ++k) {
            Tok t = s[k].kind;
            if (t == Tok::Hash && s[k].line_start) {
                while (k + 1 < s.size() && !s[k + 1].line_start) ++k;
                continue;
            }
            if (t == Tok::KwNamespace && k + 1 < s.size() && s[k + 1].kind == Tok::LBrace) return file_state[id] = 3;
            if (t == Tok::KwNamespace || (t == Tok::KwExtern && first)) ns = true;
            else if (t == Tok::KwStatic) is_static = true;
            else if (t == Tok::KwConst || t == Tok::KwConstexpr) is_const = true;
            else if (t == Tok::Star && !init) is_const = false;
            else if (t == Tok::Comma && parens == 0) init = false;
            else if (t == Tok::LParen) call = true, ++parens;
            else if (t == Tok::RParen && parens) --parens;
            first = false;
            if (t == Tok::Assign && parens == 0) init = true;
            bool ends = t == Tok::Semi || (parens == 0 && (t == Tok::Assign || t == Tok::LBrace));
            if (ends && is_static && !is_const && !(call && t == Tok::LBrace) && (!inside || in_static)) file_state[id] = 2;
            if (t == Tok::LBrace) {
                bool open = !inside && ns && !call;
                if (!inside && !open) in_static = is_static && call;
                braces.push_back(!open), inside += !open;
                fresh();
            } else if (t == Tok::RBrace) {
                if (!braces.empty()) inside -= take_back(braces);
                fresh();
            } else if (t == Tok::Semi && parens == 0) {
                fresh();
            }
        }
        return file_state[id];
    }
    Vec<u32> ns_context() {
        for (; ns_scanned < dst->size(); ++ns_scanned) {
            const Token& t = (*dst)[ns_scanned];
            if (t.kind == Tok::KwNamespace) {
                const Token* n = ns_scanned + 1 < dst->size() ? &(*dst)[ns_scanned + 1] : nullptr;
                ns_pending = n && n->kind == Tok::Ident && n->line == t.line ? n->sym : 0, ns_line = t.line;
            } else if (t.kind == Tok::LBrace) {
                ns_open.push_back(t.line == ns_line ? ns_pending : 0), ns_pending = 0;
            } else if (t.kind == Tok::RBrace && !ns_open.empty()) {
                ns_open.pop_back();
            }
        }
        Vec<u32> ctx;
        for (u32 n : ns_open)
            if (n) ctx.push_back(n);
        return ctx;
    }
    UnorderedMap<u32, Vec<u32>> plain_in, shadowed;
    Vec<u32> plain_seen;
    UnorderedSet<u32> shadows;
    usize plain_from = 0;
    void note_plain() {
        if (open_reads.empty() || plain_from > dst->size()) return void(plain_from = dst->size());
        u32 n = open_reads.back().n;
        for (; plain_from < dst->size(); ++plain_from) {
            const Token& t = (*dst)[plain_from];
            if (t.kind != Tok::Ident) continue;
            if (t.sym >= plain_seen.size()) plain_seen.resize(t.sym + 1 + t.sym / 2, 0);
            if (exchange(plain_seen[t.sym], n) != n && !macros.contains(t.sym)) plain_in[t.sym].push_back(n);
        }
    }
    void note_shadow(u32 sym) {
        if (sym >= plain_seen.size() || !plain_seen[sym] || !shadows.insert(sym).second) return;
        if (auto it = plain_in.find(sym); it != plain_in.end())
            for (u32 n : it->second) shadowed[n].push_back(sym);
    }
    bool plain_hold(u32 n) {
        if (shadowed.empty()) return true;
        Vec<u32> work{n};
        UnorderedSet<u32> seen;
        while (!work.empty()) {
            u32 m = take_back(work);
            if (!seen.insert(m).second || (m != n && has_read(m, read_guard_sym[m]))) continue;
            if (auto it = shadowed.find(m); it != shadowed.end())
                for (u32 sym : it->second)
                    if (macros.contains(sym)) return false;
            if (auto it = reads_inside.find(m); it != reads_inside.end()) work.insert(work.end(), it->second.begin(), it->second.end());
        }
        return true;
    }
    void have_read(u32 n) {
        Vec<u32> work{n};
        while (!work.empty()) {
            u32 m = take_back(work);
            if (auto u = unit_read_of.find(read_file[m]); m != n && u != unit_read_of.end() && u->second != m) continue;
            if (!unit_reads_all.insert(m).second) continue;
            if (auto it = reads_inside.find(m); it != reads_inside.end()) work.insert(work.end(), it->second.begin(), it->second.end());
        }
    }
    void share_read(u32 n) {
        if (!open_reads.empty()) reads_inside[open_reads.back().n].push_back(n);
        have_read(n);
        if (auto d = read_deps.find(n); d != read_deps.end())
            for (const Dep& e : d->second) note_dep(e.sym, e.value, e.via ? e.via : n);
        bool top = cond_now() == 0;
        if (!open_reads.empty() && top) read_nested[open_reads.back().n].push_back(n);
        share_seen.resize(read_file.size());
        share_seen[n] = ++share_stamp;
        Vec<Pair<u32, usize>> path{{n, 0}};
        Vec<u32> post;
        while (!path.empty()) {
            u32 m = path.back().first;
            auto it = read_nested.find(m);
            if (usize k = path.back().second++; it != read_nested.end() && k < it->second.size()) {
                if (u32 c = it->second[k]; exchange(share_seen[c], share_stamp) != share_stamp) path.push_back({c, 0});
                continue;
            }
            post.push_back(m);
            path.pop_back();
        }
        UnorderedSet<u32> walked;
        for (usize k = post.size(); k-- > 0;) {
            if (auto [u, fresh] = unit_read_of.try_emplace(read_file[post[k]], post[k]); fresh) walked.insert(u->first);
            else if (walked.contains(u->first)) u->second = post[k];
            for (OpenRead& r : open_reads) r.included.insert(read_file[post[k]]);
            if (top) once[read_file[post[k]]] = 1;
        }
    }
    Vec<u32> share_seen;
    u32 share_stamp = 0;
    Vec<u32> include_ctx;
    struct ReadGuard {
        u32 sym = 0;
        bool plain = false, looked = false, closing_rest = false;
    };
    Vec<ReadGuard> read_guards;
    ReadGuard& read_guard_of(u32 file) {
        u32 id = program_files->id[file];
        if (read_guards.size() <= id) read_guards.resize(program_files->id_file.size());
        ReadGuard& g = read_guards[id];
        if (!g.looked) {
            g.looked = true;
            String n =
                program_files->read_guard(program_files->resolver, program_files->id_file[id], &g.plain, &g.closing_rest);
            g.sym = n.empty() ? 0 : interner().intern(n);
        }
        return g;
    }
    bool shared_include(u32 file, u32 twin) {
        u32 id = program_files->id[file];
        no_new_read = false;
        for (const Frame& f : frames)
            if (program_files->id[f.file] == id) {
                for (usize k = open_reads.size(); k-- > 0 && read_file[open_reads[k].n] != id;) open_reads[k].kept = false;
                return true;
            }
        if (program_files->id[cur_file] == id) return true;
        for (OpenRead& r : open_reads) r.included.insert(id);
        ReadGuard& rg = read_guard_of(file);
        u32 g = rg.plain ? rg.sym : 0, bg = rg.plain ? 0 : rg.sym;
        bool po = has_pragma_once(file);
        bool reread = g && !po && !is_defined(g);
        if (reread) once[id] = 0;
        bool skip = once[id] || (guard_of(twin) && macros.contains(guards[twin]));
        include_ctx = ns_context();
        u32 same = 0;
        if (!skip && (g || po || bg))
            if (auto it = file_reads.find(id); it != file_reads.end())
                for (const FileRead& r : it->second)
                    if (r.ctx == include_ctx && deps_hold(r.deps, r.n) && nested_hold(r.n) && plain_hold(r.n)) {
                        same = r.n;
                        break;
                    }
        u32 hit = g || po ? same : 0;
        u32 n = hit;
        if (auto u = unit_read_of.find(id); !n && u != unit_read_of.end() && !reread) n = u->second;
        u32 guard = g ? g : po ? ~0u : bg ? bg : ~0u;
        u8 had = once[id];
        if (n) {
            reuse(n, guard);
            share_read(n);
        }
        if (hit) {
            once[id] = 1;
            unit_read_of[id] = n;
            return false;
        }
        if (same && !hit) {
            bool rest = rg.closing_rest && !unit_files.contains(id);
            reuse(same, bg);
            share_read(same);
            no_new_read = true;
            if (rest) return false;
        }
        once[id] = had;
        return true;
    }
    void open_read(u32 file) {
        ReadGuard& rg = read_guard_of(file);
        u32 g = rg.plain ? rg.sym : 0, bg = rg.plain ? 0 : rg.sym;
        bool po = has_pragma_once(file);
        usize c = cond_now();
        if (no_new_read || !(g || po || (c == 0 && bg))) return;
        note_plain();
        auto n = u32(read_file.size());
        read_file.push_back(program_files->id[file]),
            read_parent.push_back(open_reads.empty() ? 0 : open_reads.back().n),
            read_guard_sym.push_back(g ? g : po || !bg ? ~0u : bg);
        u32 id = program_files->id[file];
        unit_reads.insert(n);
        if (!open_reads.empty()) read_log.push_back({read_guard_sym[n], n, 3, {}});
        if (!open_reads.empty() && c == 0) read_nested[open_reads.back().n].push_back(n);
        open_reads.push_back({{}, {}, {}, {}, {}, n, u32(read_log.size()), frames.size() + 1, c, include_ctx, true, next_counter});
        if (file_state_of(file) == 2
            && none_of(open_reads, [&](const OpenRead& r) { return file_state[read_file[r.n]] == 3; }))
            for (OpenRead& r : open_reads) r.kept = false;
        u32 guard = g ? g : po ? 0 : bg;
        if (guard)
            for (OpenRead& r : open_reads) r.defined.insert(guard);
        if (bg && is_defined(bg)) unit_read_of.try_emplace(id, n);
        else unit_read_of[id] = n;
        if (open_reads.size() > 1) reads_inside[open_reads[open_reads.size() - 2].n].push_back(n);
        have_read(n);
    }
    void close_read() {
        note_plain();
        OpenRead r = std::move(open_reads.back());
        open_reads.pop_back();
        reads[r.n] = {r.log_from, u32(read_log.size())};
        read_deps[r.n] = r.deps;
        Vec<u32> inside;
        if (auto it = reads_inside.find(r.n); it != reads_inside.end())
            for (u32 c : it->second) {
                if (used_from.contains(c)) inside.push_back(c);
                if (auto s = used_inside.find(c); s != used_inside.end()) inside.insert(inside.end(), s->second.begin(), s->second.end());
            }
        sort(inside);
        inside.erase(std::unique(inside.begin(), inside.end()), inside.end());
        if (!inside.empty()) used_inside[r.n] = std::move(inside);
        Vec<FileRead>& fr = file_reads[read_file[r.n]];
        if (fr.size() < 32 && r.kept) fr.push_back({std::move(r.ctx), std::move(r.deps), r.n});
    }
    bool sharing() const { return share && (!unit_langs || (*unit_langs)[unit]); }
    void end_sharing() {
        file_reads.clear(), read_deps.clear(), read_nested.clear(), reads_inside.clear(), read_guards.clear();
        used_from.clear(), used_at.clear(), used_inside.clear(), same_value.clear(), plain_in.clear();
    }
    void note_unit_reads() {
        UnorderedSet<u32> files(unit_files.begin(), unit_files.end());
        for (u32 m : unit_reads_all) files.insert(read_file[m]);
        Vec<u32>& s = program_files->unit_read_sets.emplace_back();
        for (u32 r = 1; r < read_file.size(); ++r)
            if (files.contains(read_file[r])) s.push_back(r);
        Vec<u32>& x = program_files->unit_exact_reads.emplace_back(unit_reads_all.begin(), unit_reads_all.end());
        sort(x);
        unit_reads_all.clear(), unit_files.clear(), unit_read_of.clear(), shadows.clear(), shadowed.clear();
        open_reads.clear(), unit_reads.clear();
    }
    void start_units(const Vec<u8>* langs) {
        unit_langs = langs;
        lib_cxx = lex_options.cxx;
        switch_language((*langs)[0]);
    }
    void switch_language(bool cxx) {
        if (cxx == lex_options.cxx) return;
        auto predefined = [&](bool c) {
            lex_options.cxx = c;
            Vec<Token> none;
            Preprocessor p(TokenSpan(nullptr, 0), none, lx);
            return std::move(p.macros.all());
        };
        UnorderedMap<u32, Macro> before = predefined(!cxx), now = predefined(cxx);
        lex_options.cxx = cxx;
        for (auto& [sym, m] : before)
            if (!now.contains(sym)) macros.erase(sym);
        for (auto& [sym, m] : now) {
            note_macro(sym);
            macros[sym] = std::move(m);
        }
    }
};

#if defined(FTLC_MKIMAGE)
Shared<MacroTable> predefined_core_table(LexResult& lx) {
    bool spellings = lex_options.spellings, x87 = x87_long_double;
    lex_options.spellings = true;
    x87_long_double = target_long_double == LongDouble::X87;
    Vec<Token> none;
    Preprocessor p(TokenSpan(nullptr, 0), none, lx, std::make_shared<MacroTable>());
    p.table->str_from = u32(lx.strings.size());
    p.predefine_core();
    p.table->str_to = u32(lx.strings.size());
    lex_options.spellings = spellings;
    x87_long_double = x87;
    return p.table;
}
#endif

}

}
