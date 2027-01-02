// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <span>
#if FTLC_CUDA
#include "cuda/cuda.h"
#else

#endif
#include "version.h"
#include "front/intarith.h"
#include "front/lexer_raw.cpp"
#include "front/ast.h"
#if FTLC_CUDA
#include "front/openmp.h"
#endif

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
    bool has_hash = false;
    bool plain = false;
#if FTLC_CUDA
    bool of_cuda = false;
#endif
    u32 reused = 0;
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
        bool spellings, trusted;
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
    static const u32 sym_va = static_name("__VA_ARGS__");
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
    {"__NR_gettid", 186}, {"__NR_eventfd2", 290}, {"SYS_futex", 202}, {"SYS_epoll_create", 213}, {"SYS_getdents64", 217},
    {"SYS_clock_gettime", 228}, {"SYS_clock_nanosleep", 230}, {"SYS_exit_group", 231}, {"SYS_epoll_wait", 232},
    {"SYS_epoll_ctl", 233}, {"SYS_tgkill", 234}, {"SYS_openat", 257}, {"SYS_newfstatat", 262},
    {"SYS_rt_tgsigqueueinfo", 297}, {"__NR_rt_tgsigqueueinfo", 297},
    {"SYS_epoll_pwait", 281}, {"SYS_accept4", 288}, {"SYS_eventfd2", 290}, {"SYS_epoll_create1", 291},
    {"SYS_pipe2", 293}, {"SYS_prlimit64", 302}, {"SYS_getrandom", 318}, {"__NR_getrandom", 318},
    {"SYS_memfd_create", 319}, {"SYS_statx", 332}, {"SYS_io_uring_setup", 425}, {"SYS_io_uring_enter", 426},
    {"SYS_io_uring_register", 427}, {"SYS_close_range", 436}, {"SYS_ioprio_set", 251}, {"SYS_ioprio_get", 252},
    {"SYS_epoll_pwait2", 441}, {"O_DIRECTORY", 0200000}, {"O_NOFOLLOW", 0400000}, {"O_DIRECT", 040000},
    {"SYS_pidfd_open", 434}, {"O_TMPFILE", 020200000}, {"SYS_sched_setaffinity", 203}, {"__NR_sched_setaffinity", 203},
    {"__NR_sched_getaffinity", 204}, {"MINSIGSTKSZ", 2048}, {"SIGSTKSZ", 8192}, {"SYS_getcpu", 309},
    {"__NR_getcpu", 309}, {"SYS_waitid", 247}, {"__NR_waitid", 247}, {"SYS_pidfd_send_signal", 424},
    {"__NR_pidfd_send_signal", 424}, {"__NR_clone", 56}, {"__NR_futex", 202},
    {"SYS_perf_event_open", 298}, {"__NR_perf_event_open", 298}, {"SYS_personality", 135}, {"__NR_personality", 135},
    {"SYS_arch_prctl", 158}, {"__NR_arch_prctl", 158}, {"SYS_sched_getaffinity", 204},
    {"SYS_renameat2", 316}, {"__NR_renameat2", 316}, {"SYS_dup3", 292}, {"__NR_dup3", 292},
    {"SYS_copy_file_range", 326}, {"__NR_copy_file_range", 326}, {"SYS_preadv2", 327}, {"__NR_preadv2", 327},
    {"SYS_pwritev2", 328}, {"__NR_pwritev2", 328}, {"SYS_setxattr", 188}, {"__NR_setxattr", 188},
    {"SYS_getxattr", 191}, {"__NR_getxattr", 191}, {"SYS_capget", 125}, {"__NR_capget", 125}, {"SYS_capset", 126},
    {"__NR_capset", 126}, {"SYS_setuid", 105}, {"__NR_setuid", 105}, {"SYS_setgid", 106}, {"__NR_setgid", 106},
    {"SYS_rt_sigreturn", 15}, {"SYS_msync", 26}, {"SYS_mincore", 27}, {"SYS_shmget", 29}, {"SYS_shmat", 30},
    {"SYS_shmctl", 31}, {"SYS_pause", 34}, {"SYS_getitimer", 36}, {"SYS_alarm", 37}, {"SYS_setitimer", 38},
    {"SYS_semget", 64}, {"SYS_semop", 65}, {"SYS_semctl", 66}, {"SYS_shmdt", 67}, {"SYS_msgget", 68},
    {"SYS_msgsnd", 69}, {"SYS_msgrcv", 70}, {"SYS_msgctl", 71}, {"SYS_getdents", 78}, {"SYS_fchdir", 81},
    {"SYS_creat", 85}, {"SYS_link", 86}, {"SYS_symlink", 88}, {"SYS_fchmod", 91}, {"SYS_chown", 92}, {"SYS_fchown", 93},
    {"SYS_lchown", 94}, {"SYS_umask", 95}, {"SYS_getrusage", 98}, {"SYS_sysinfo", 99}, {"SYS_times", 100},
    {"SYS_ptrace", 101}, {"SYS_syslog", 103}, {"SYS_getegid", 108}, {"SYS_setpgid", 109}, {"SYS_getpgrp", 111},
    {"SYS_setsid", 112}, {"SYS_setreuid", 113}, {"SYS_setregid", 114}, {"SYS_getgroups", 115}, {"SYS_setresuid", 117},
    {"SYS_getresuid", 118}, {"SYS_setresgid", 119}, {"SYS_getresgid", 120}, {"SYS_getpgid", 121}, {"SYS_setfsuid", 122},
    {"SYS_setfsgid", 123}, {"SYS_getsid", 124}, {"SYS_rt_sigpending", 127}, {"SYS_rt_sigtimedwait", 128},
    {"SYS_rt_sigqueueinfo", 129}, {"SYS_rt_sigsuspend", 130}, {"SYS_sigaltstack", 131}, {"SYS_utime", 132},
    {"SYS_mknod", 133}, {"SYS_uselib", 134}, {"SYS_ustat", 136}, {"SYS_statfs", 137}, {"SYS_fstatfs", 138},
    {"SYS_sysfs", 139}, {"SYS_getpriority", 140}, {"SYS_setpriority", 141}, {"SYS_sched_setparam", 142},
    {"SYS_sched_getparam", 143}, {"SYS_sched_setscheduler", 144}, {"SYS_sched_getscheduler", 145},
    {"SYS_sched_get_priority_max", 146}, {"SYS_sched_get_priority_min", 147}, {"SYS_sched_rr_get_interval", 148},
    {"SYS_mlock", 149}, {"SYS_munlock", 150}, {"SYS_mlockall", 151}, {"SYS_munlockall", 152}, {"SYS_vhangup", 153},
    {"SYS_modify_ldt", 154}, {"SYS_pivot_root", 155}, {"SYS__sysctl", 156}, {"SYS_prctl", 157}, {"SYS_adjtimex", 159},
    {"SYS_setrlimit", 160}, {"SYS_chroot", 161}, {"SYS_sync", 162}, {"SYS_acct", 163}, {"SYS_settimeofday", 164},
    {"SYS_mount", 165}, {"SYS_umount2", 166}, {"SYS_swapon", 167}, {"SYS_swapoff", 168}, {"SYS_reboot", 169},
    {"SYS_sethostname", 170}, {"SYS_setdomainname", 171}, {"SYS_iopl", 172}, {"SYS_ioperm", 173},
    {"SYS_create_module", 174}, {"SYS_init_module", 175}, {"SYS_delete_module", 176}, {"SYS_get_kernel_syms", 177},
    {"SYS_query_module", 178}, {"SYS_quotactl", 179}, {"SYS_nfsservctl", 180}, {"SYS_getpmsg", 181},
    {"SYS_putpmsg", 182}, {"SYS_afs_syscall", 183}, {"SYS_tuxcall", 184}, {"SYS_security", 185}, {"SYS_readahead", 187},
    {"SYS_lsetxattr", 189}, {"SYS_fsetxattr", 190}, {"SYS_lgetxattr", 192}, {"SYS_fgetxattr", 193},
    {"SYS_listxattr", 194}, {"SYS_llistxattr", 195}, {"SYS_flistxattr", 196}, {"SYS_removexattr", 197},
    {"SYS_lremovexattr", 198}, {"SYS_fremovexattr", 199}, {"SYS_tkill", 200}, {"SYS_time", 201},
    {"SYS_set_thread_area", 205}, {"SYS_get_thread_area", 211}, {"SYS_lookup_dcookie", 212}, {"SYS_epoll_ctl_old", 214},
    {"SYS_epoll_wait_old", 215}, {"SYS_remap_file_pages", 216}, {"SYS_set_tid_address", 218},
    {"SYS_restart_syscall", 219}, {"SYS_semtimedop", 220}, {"SYS_fadvise64", 221}, {"SYS_timer_create", 222},
    {"SYS_timer_settime", 223}, {"SYS_timer_gettime", 224}, {"SYS_timer_getoverrun", 225}, {"SYS_timer_delete", 226},
    {"SYS_clock_settime", 227}, {"SYS_clock_getres", 229}, {"SYS_utimes", 235}, {"SYS_vserver", 236},
    {"SYS_mq_open", 240}, {"SYS_mq_unlink", 241}, {"SYS_mq_timedsend", 242}, {"SYS_mq_timedreceive", 243},
    {"SYS_mq_notify", 244}, {"SYS_mq_getsetattr", 245}, {"SYS_kexec_load", 246}, {"SYS_add_key", 248},
    {"SYS_request_key", 249}, {"SYS_keyctl", 250}, {"SYS_inotify_init", 253}, {"SYS_inotify_add_watch", 254},
    {"SYS_inotify_rm_watch", 255}, {"SYS_migrate_pages", 256}, {"SYS_mkdirat", 258}, {"SYS_mknodat", 259},
    {"SYS_fchownat", 260}, {"SYS_futimesat", 261}, {"SYS_unlinkat", 263}, {"SYS_renameat", 264}, {"SYS_linkat", 265},
    {"SYS_symlinkat", 266}, {"SYS_readlinkat", 267}, {"SYS_fchmodat", 268}, {"SYS_faccessat", 269},
    {"SYS_pselect6", 270}, {"SYS_ppoll", 271}, {"SYS_unshare", 272}, {"SYS_set_robust_list", 273},
    {"SYS_get_robust_list", 274}, {"SYS_splice", 275}, {"SYS_tee", 276}, {"SYS_sync_file_range", 277},
    {"SYS_vmsplice", 278}, {"SYS_move_pages", 279}, {"SYS_utimensat", 280}, {"SYS_signalfd", 282},
    {"SYS_timerfd_create", 283}, {"SYS_eventfd", 284}, {"SYS_fallocate", 285}, {"SYS_timerfd_settime", 286},
    {"SYS_timerfd_gettime", 287}, {"SYS_signalfd4", 289}, {"SYS_inotify_init1", 294}, {"SYS_preadv", 295},
    {"SYS_pwritev", 296}, {"SYS_recvmmsg", 299}, {"SYS_fanotify_init", 300}, {"SYS_fanotify_mark", 301},
    {"SYS_name_to_handle_at", 303}, {"SYS_open_by_handle_at", 304}, {"SYS_clock_adjtime", 305}, {"SYS_syncfs", 306},
    {"SYS_sendmmsg", 307}, {"SYS_setns", 308}, {"SYS_process_vm_readv", 310}, {"SYS_process_vm_writev", 311},
    {"SYS_kcmp", 312}, {"SYS_finit_module", 313}, {"SYS_sched_setattr", 314}, {"SYS_sched_getattr", 315},
    {"SYS_seccomp", 317}, {"SYS_kexec_file_load", 320}, {"SYS_bpf", 321}, {"SYS_execveat", 322},
    {"SYS_userfaultfd", 323}, {"SYS_membarrier", 324}, {"SYS_mlock2", 325}, {"SYS_pkey_mprotect", 329},
    {"SYS_pkey_alloc", 330}, {"SYS_pkey_free", 331}, {"SYS_io_pgetevents", 333}, {"SYS_rseq", 334},
    {"SYS_open_tree", 428}, {"SYS_move_mount", 429}, {"SYS_fsopen", 430}, {"SYS_fsconfig", 431}, {"SYS_fsmount", 432},
    {"SYS_fspick", 433}, {"SYS_clone3", 435}, {"SYS_pidfd_getfd", 438}, {"SYS_faccessat2", 439},
    {"SYS_process_madvise", 440}, {"SYS_mount_setattr", 442}, {"SYS_quotactl_fd", 443}, {"SYS_memfd_secret", 447},
    {"SYS_process_mrelease", 448}, {"SYS_futex_waitv", 449}, {"SYS_set_mempolicy_home_node", 450},
    {"SYS_cachestat", 451}, {"SYS_fchmodat2", 452}, {"SYS_map_shadow_stack", 453}, {"SYS_futex_wake", 454},
    {"SYS_futex_wait", 455}, {"SYS_futex_requeue", 456}, {"SYS_statmount", 457}, {"SYS_listmount", 458},
    {"SYS_lsm_get_self_attr", 459}, {"SYS_lsm_set_self_attr", 460}, {"SYS_lsm_list_modules", 461},
    {"SYS_setgroups", 116}, {"__NR_setgroups", 116}, {"SYS_get_mempolicy", 239}, {"__NR_get_mempolicy", 239},
    {"SYS_set_mempolicy", 238}, {"__NR_set_mempolicy", 238}, {"SYS_mbind", 237}, {"__NR_mbind", 237},
    {"SYS_io_setup", 206}, {"__NR_io_setup", 206}, {"SYS_io_destroy", 207}, {"__NR_io_destroy", 207},
    {"SYS_io_getevents", 208}, {"__NR_io_getevents", 208}, {"SYS_io_submit", 209}, {"__NR_io_submit", 209},
    {"SYS_io_cancel", 210}, {"__NR_io_cancel", 210}};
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
    {"SYS_geteuid", 175}, {"SYS_getppid", 173}, {"SYS_gettid", 178}, {"__NR_gettid", 178}, {"__NR_eventfd2", 19}, {"SYS_futex", 98},
    {"SYS_getdents64", 61}, {"SYS_clock_gettime", 113}, {"SYS_clock_nanosleep", 115}, {"SYS_exit_group", 94},
    {"SYS_epoll_ctl", 21}, {"SYS_tgkill", 131}, {"SYS_openat", 56}, {"SYS_newfstatat", 79}, {"SYS_epoll_pwait", 22},
    {"SYS_rt_tgsigqueueinfo", 240}, {"__NR_rt_tgsigqueueinfo", 240},
    {"SYS_accept4", 242}, {"SYS_eventfd2", 19}, {"SYS_epoll_create1", 20}, {"SYS_pipe2", 59}, {"SYS_prlimit64", 261},
    {"SYS_getrandom", 278}, {"__NR_getrandom", 278}, {"SYS_memfd_create", 279}, {"SYS_statx", 291},
    {"SYS_io_uring_setup", 425}, {"SYS_io_uring_enter", 426}, {"SYS_io_uring_register", 427}, {"SYS_close_range", 436},
    {"SYS_ioprio_set", 30}, {"SYS_ioprio_get", 31}, {"SYS_epoll_pwait2", 441}, {"O_DIRECTORY", 040000},
    {"O_NOFOLLOW", 0100000}, {"O_DIRECT", 0200000}, {"SYS_pidfd_open", 434}, {"O_TMPFILE", 020040000},
    {"SYS_sched_setaffinity", 122}, {"__NR_sched_setaffinity", 122}, {"__NR_sched_getaffinity", 123},
    {"SYS_getcpu", 168}, {"__NR_getcpu", 168}, {"SYS_waitid", 95}, {"__NR_waitid", 95},
    {"SYS_pidfd_send_signal", 424}, {"__NR_pidfd_send_signal", 424}, {"__NR_clone", 220}, {"__NR_futex", 98},
    {"SYS_perf_event_open", 241}, {"__NR_perf_event_open", 241}, {"SYS_personality", 92}, {"__NR_personality", 92},
    {"SYS_sched_getaffinity", 123},
    {"SYS_renameat2", 276}, {"__NR_renameat2", 276}, {"SYS_dup3", 24}, {"__NR_dup3", 24}, {"SYS_copy_file_range", 285},
    {"__NR_copy_file_range", 285}, {"SYS_preadv2", 286}, {"__NR_preadv2", 286}, {"SYS_pwritev2", 287},
    {"__NR_pwritev2", 287}, {"SYS_setxattr", 5}, {"__NR_setxattr", 5}, {"SYS_getxattr", 8}, {"__NR_getxattr", 8},
    {"SYS_capget", 90}, {"__NR_capget", 90}, {"SYS_capset", 91}, {"__NR_capset", 91}, {"SYS_setuid", 146},
    {"__NR_setuid", 146}, {"SYS_setgid", 144}, {"__NR_setgid", 144}, {"SYS_setgroups", 159}, {"__NR_setgroups", 159},
    {"SYS_get_mempolicy", 236}, {"__NR_get_mempolicy", 236}, {"SYS_set_mempolicy", 237}, {"__NR_set_mempolicy", 237},
    {"SYS_mbind", 235}, {"__NR_mbind", 235}, {"SYS_io_setup", 0}, {"__NR_io_setup", 0}, {"SYS_io_destroy", 1},
    {"__NR_io_destroy", 1}, {"SYS_io_getevents", 4}, {"__NR_io_getevents", 4}, {"SYS_io_submit", 2},
    {"__NR_io_submit", 2}, {"SYS_io_cancel", 3}, {"__NR_io_cancel", 3},
#if defined(FTL_OS_MACOS)
    {"MINSIGSTKSZ", 32768}, {"SIGSTKSZ", 131072}};
#else
    {"SYS_lsetxattr", 6}, {"SYS_fsetxattr", 7}, {"SYS_lgetxattr", 9}, {"SYS_fgetxattr", 10}, {"SYS_listxattr", 11},
    {"SYS_llistxattr", 12}, {"SYS_flistxattr", 13}, {"SYS_removexattr", 14}, {"SYS_lremovexattr", 15},
    {"SYS_fremovexattr", 16}, {"SYS_lookup_dcookie", 18}, {"SYS_inotify_init1", 26}, {"SYS_inotify_add_watch", 27},
    {"SYS_inotify_rm_watch", 28}, {"SYS_mknodat", 33}, {"SYS_mkdirat", 34}, {"SYS_unlinkat", 35}, {"SYS_symlinkat", 36},
    {"SYS_linkat", 37}, {"SYS_renameat", 38}, {"SYS_umount2", 39}, {"SYS_mount", 40}, {"SYS_pivot_root", 41},
    {"SYS_nfsservctl", 42}, {"SYS_statfs", 43}, {"SYS_fstatfs", 44}, {"SYS_fallocate", 47}, {"SYS_faccessat", 48},
    {"SYS_fchdir", 50}, {"SYS_chroot", 51}, {"SYS_fchmod", 52}, {"SYS_fchmodat", 53}, {"SYS_fchownat", 54},
    {"SYS_fchown", 55}, {"SYS_vhangup", 58}, {"SYS_quotactl", 60}, {"SYS_preadv", 69}, {"SYS_pwritev", 70},
    {"SYS_pselect6", 72}, {"SYS_ppoll", 73}, {"SYS_signalfd4", 74}, {"SYS_vmsplice", 75}, {"SYS_splice", 76},
    {"SYS_tee", 77}, {"SYS_readlinkat", 78}, {"SYS_sync", 81}, {"SYS_sync_file_range", 84}, {"SYS_timerfd_create", 85},
    {"SYS_timerfd_settime", 86}, {"SYS_timerfd_gettime", 87}, {"SYS_utimensat", 88}, {"SYS_acct", 89},
    {"SYS_set_tid_address", 96}, {"SYS_unshare", 97}, {"SYS_set_robust_list", 99}, {"SYS_get_robust_list", 100},
    {"SYS_getitimer", 102}, {"SYS_setitimer", 103}, {"SYS_kexec_load", 104}, {"SYS_init_module", 105},
    {"SYS_delete_module", 106}, {"SYS_timer_create", 107}, {"SYS_timer_gettime", 108}, {"SYS_timer_getoverrun", 109},
    {"SYS_timer_settime", 110}, {"SYS_timer_delete", 111}, {"SYS_clock_settime", 112}, {"SYS_clock_getres", 114},
    {"SYS_syslog", 116}, {"SYS_ptrace", 117}, {"SYS_sched_setparam", 118}, {"SYS_sched_setscheduler", 119},
    {"SYS_sched_getscheduler", 120}, {"SYS_sched_getparam", 121}, {"SYS_sched_get_priority_max", 125},
    {"SYS_sched_get_priority_min", 126}, {"SYS_sched_rr_get_interval", 127}, {"SYS_restart_syscall", 128},
    {"SYS_tkill", 130}, {"SYS_sigaltstack", 132}, {"SYS_rt_sigsuspend", 133}, {"SYS_rt_sigpending", 136},
    {"SYS_rt_sigtimedwait", 137}, {"SYS_rt_sigqueueinfo", 138}, {"SYS_rt_sigreturn", 139}, {"SYS_setpriority", 140},
    {"SYS_getpriority", 141}, {"SYS_reboot", 142}, {"SYS_setregid", 143}, {"SYS_setreuid", 145}, {"SYS_setresuid", 147},
    {"SYS_getresuid", 148}, {"SYS_setresgid", 149}, {"SYS_getresgid", 150}, {"SYS_setfsuid", 151},
    {"SYS_setfsgid", 152}, {"SYS_times", 153}, {"SYS_setpgid", 154}, {"SYS_getpgid", 155}, {"SYS_getsid", 156},
    {"SYS_setsid", 157}, {"SYS_getgroups", 158}, {"SYS_sethostname", 161}, {"SYS_setdomainname", 162},
    {"SYS_setrlimit", 164}, {"SYS_getrusage", 165}, {"SYS_umask", 166}, {"SYS_prctl", 167}, {"SYS_settimeofday", 170},
    {"SYS_adjtimex", 171}, {"SYS_getegid", 177}, {"SYS_sysinfo", 179}, {"SYS_mq_open", 180}, {"SYS_mq_unlink", 181},
    {"SYS_mq_timedsend", 182}, {"SYS_mq_timedreceive", 183}, {"SYS_mq_notify", 184}, {"SYS_mq_getsetattr", 185},
    {"SYS_msgget", 186}, {"SYS_msgctl", 187}, {"SYS_msgrcv", 188}, {"SYS_msgsnd", 189}, {"SYS_semget", 190},
    {"SYS_semctl", 191}, {"SYS_semtimedop", 192}, {"SYS_semop", 193}, {"SYS_shmget", 194}, {"SYS_shmctl", 195},
    {"SYS_shmat", 196}, {"SYS_shmdt", 197}, {"SYS_readahead", 213}, {"SYS_add_key", 217}, {"SYS_request_key", 218},
    {"SYS_keyctl", 219}, {"SYS_fadvise64", 223}, {"SYS_swapon", 224}, {"SYS_swapoff", 225}, {"SYS_msync", 227},
    {"SYS_mlock", 228}, {"SYS_munlock", 229}, {"SYS_mlockall", 230}, {"SYS_munlockall", 231}, {"SYS_mincore", 232},
    {"SYS_remap_file_pages", 234}, {"SYS_migrate_pages", 238}, {"SYS_move_pages", 239}, {"SYS_recvmmsg", 243},
    {"SYS_fanotify_init", 262}, {"SYS_fanotify_mark", 263}, {"SYS_name_to_handle_at", 264},
    {"SYS_open_by_handle_at", 265}, {"SYS_clock_adjtime", 266}, {"SYS_syncfs", 267}, {"SYS_setns", 268},
    {"SYS_sendmmsg", 269}, {"SYS_process_vm_readv", 270}, {"SYS_process_vm_writev", 271}, {"SYS_kcmp", 272},
    {"SYS_finit_module", 273}, {"SYS_sched_setattr", 274}, {"SYS_sched_getattr", 275}, {"SYS_seccomp", 277},
    {"SYS_bpf", 280}, {"SYS_execveat", 281}, {"SYS_userfaultfd", 282}, {"SYS_membarrier", 283}, {"SYS_mlock2", 284},
    {"SYS_pkey_mprotect", 288}, {"SYS_pkey_alloc", 289}, {"SYS_pkey_free", 290}, {"SYS_io_pgetevents", 292},
    {"SYS_rseq", 293}, {"SYS_kexec_file_load", 294}, {"SYS_open_tree", 428}, {"SYS_move_mount", 429},
    {"SYS_fsopen", 430}, {"SYS_fsconfig", 431}, {"SYS_fsmount", 432}, {"SYS_fspick", 433}, {"SYS_clone3", 435},
    {"SYS_openat2", 437}, {"SYS_pidfd_getfd", 438}, {"SYS_faccessat2", 439}, {"SYS_process_madvise", 440},
    {"SYS_mount_setattr", 442}, {"SYS_quotactl_fd", 443}, {"SYS_landlock_create_ruleset", 444},
    {"SYS_landlock_add_rule", 445}, {"SYS_landlock_restrict_self", 446}, {"SYS_memfd_secret", 447},
    {"SYS_process_mrelease", 448}, {"SYS_futex_waitv", 449}, {"SYS_set_mempolicy_home_node", 450},
    {"SYS_cachestat", 451}, {"SYS_fchmodat2", 452}, {"SYS_map_shadow_stack", 453}, {"SYS_futex_wake", 454},
    {"SYS_futex_wait", 455}, {"SYS_futex_requeue", 456}, {"SYS_statmount", 457}, {"SYS_listmount", 458},
    {"SYS_lsm_get_self_attr", 459}, {"SYS_lsm_set_self_attr", 460}, {"SYS_lsm_list_modules", 461},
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
        " mach/thread_act.h mach/thread_policy.h mach/mach_time.h mach/mach.h mach/mach_init.h mach/task.h mach/vm_map.h mach/vm_statistics.h"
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
        "__has_virtual_destructor", "__is_pod", "__is_literal_type",
        "__is_trivially_assignable", "__is_trivially_constructible", "__is_nothrow_assignable",
        "__is_nothrow_constructible", "__is_nothrow_convertible",
        "__is_assignable", "__is_constructible", "__is_convertible",
        "__is_convertible_to", "__is_same", "__is_same_as"};
    if (std::ranges::contains(gnu, name)) return true;
    if (name == "__builtin_is_implicit_lifetime") return true;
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

static bool provided_linux_header(StringView n) {
#if defined(FTL_OS_LINUX)
    static constexpr StringView names = " linux/input.h linux/input-event-codes.h linux/hidraw.h linux/capability.h"
        " linux/fiemap.h linux/aio_abi.h linux/mempolicy.h linux/taskstats.h linux/magic.h linux/netlink.h"
        " linux/rtnetlink.h linux/if_link.h linux/if_addr.h linux/neighbour.h linux/if.h linux/openat2.h"
        " linux/xattr.h linux/ioctl.h linux/types.h linux/version.h linux/landlock.h sys/xattr.h net/if.h ";
    return listed_word(names, n);
#else
    (void)n;
    return false;
#endif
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
    if (known_system_header(name) || provided_linux_header(name)) return true;
    if (!cxx) return false;
    static constexpr StringView names[] = {"bits/stdc++.h", "cxxabi.h", "ftl/compress.h", "ftl/crypto.h", "ftl/debug.h",
                                        "ftl/jit.h", "ftl/json.h", "ftl/sha256.h", "ftl/tls.h", "ftl/web.h",
                                        "experimental/iterator", "experimental/propagate_const",
                                        "experimental/type_traits", "experimental/utility"};
    return any_of(names, [&](StringView h) { return name == h; });
}
static constexpr HeaderInt gated_header_ints[] = {
        {"ABS_X", 0}, {"ABS_Y", 1}, {"ABS_Z", 2}, {"ABS_RX", 3}, {"ABS_RY", 4}, {"ABS_RZ", 5}, {"ABS_THROTTLE", 6},
        {"ABS_RUDDER", 7}, {"ABS_WHEEL", 8}, {"ABS_GAS", 9}, {"ABS_BRAKE", 0xA}, {"ABS_HAT0X", 0x10},
        {"ABS_HAT0Y", 0x11}, {"ABS_HAT1X", 0x12}, {"ABS_HAT1Y", 0x13}, {"ABS_HAT2X", 0x14}, {"ABS_HAT2Y", 0x15},
        {"ABS_HAT3X", 0x16}, {"ABS_HAT3Y", 0x17}, {"ABS_PRESSURE", 0x18}, {"ABS_DISTANCE", 0x19}, {"ABS_TILT_X", 0x1A},
        {"ABS_TILT_Y", 0x1B}, {"ABS_TOOL_WIDTH", 0x1C}, {"ABS_VOLUME", 0x20}, {"ABS_PROFILE", 0x21},
        {"ABS_MISC", 0x28}, {"ABS_RESERVED", 0x2E}, {"ABS_MT_SLOT", 0x2F}, {"ABS_MT_TOUCH_MAJOR", 0x30},
        {"ABS_MT_TOUCH_MINOR", 0x31}, {"ABS_MT_WIDTH_MAJOR", 0x32}, {"ABS_MT_WIDTH_MINOR", 0x33},
        {"ABS_MT_ORIENTATION", 0x34}, {"ABS_MT_POSITION_X", 0x35}, {"ABS_MT_POSITION_Y", 0x36},
        {"ABS_MT_TOOL_TYPE", 0x37}, {"ABS_MT_BLOB_ID", 0x38}, {"ABS_MT_TRACKING_ID", 0x39}, {"ABS_MT_PRESSURE", 0x3A},
        {"ABS_MT_DISTANCE", 0x3B}, {"ABS_MT_TOOL_X", 0x3C}, {"ABS_MT_TOOL_Y", 0x3D}, {"ABS_MAX", 0x3F},
        {"ABS_CNT", 0x40}, {"BTN_0", 0x100}, {"BTN_MISC", 0x100}, {"BTN_1", 0x101}, {"BTN_2", 0x102}, {"BTN_3", 0x103},
        {"BTN_4", 0x104}, {"BTN_5", 0x105}, {"BTN_6", 0x106}, {"BTN_7", 0x107}, {"BTN_8", 0x108}, {"BTN_9", 0x109},
        {"BTN_LEFT", 0x110}, {"BTN_MOUSE", 0x110}, {"BTN_RIGHT", 0x111}, {"BTN_MIDDLE", 0x112}, {"BTN_SIDE", 0x113},
        {"BTN_EXTRA", 0x114}, {"BTN_FORWARD", 0x115}, {"BTN_BACK", 0x116}, {"BTN_TASK", 0x117},
        {"BTN_JOYSTICK", 0x120}, {"BTN_TRIGGER", 0x120}, {"BTN_THUMB", 0x121}, {"BTN_THUMB2", 0x122},
        {"BTN_TOP", 0x123}, {"BTN_TOP2", 0x124}, {"BTN_PINKIE", 0x125}, {"BTN_BASE", 0x126}, {"BTN_BASE2", 0x127},
        {"BTN_BASE3", 0x128}, {"BTN_BASE4", 0x129}, {"BTN_BASE5", 0x12A}, {"BTN_BASE6", 0x12B}, {"BTN_DEAD", 0x12F},
        {"BTN_A", 0x130}, {"BTN_GAMEPAD", 0x130}, {"BTN_SOUTH", 0x130}, {"BTN_B", 0x131}, {"BTN_EAST", 0x131},
        {"BTN_C", 0x132}, {"BTN_NORTH", 0x133}, {"BTN_X", 0x133}, {"BTN_WEST", 0x134}, {"BTN_Y", 0x134},
        {"BTN_Z", 0x135}, {"BTN_TL", 0x136}, {"BTN_TR", 0x137}, {"BTN_TL2", 0x138}, {"BTN_TR2", 0x139},
        {"BTN_SELECT", 0x13A}, {"BTN_START", 0x13B}, {"BTN_MODE", 0x13C}, {"BTN_THUMBL", 0x13D}, {"BTN_THUMBR", 0x13E},
        {"BTN_DIGI", 0x140}, {"BTN_TOOL_PEN", 0x140}, {"BTN_TOOL_RUBBER", 0x141}, {"BTN_TOOL_BRUSH", 0x142},
        {"BTN_TOOL_PENCIL", 0x143}, {"BTN_TOOL_AIRBRUSH", 0x144}, {"BTN_TOOL_FINGER", 0x145},
        {"BTN_TOOL_MOUSE", 0x146}, {"BTN_TOOL_LENS", 0x147}, {"BTN_TOOL_QUINTTAP", 0x148}, {"BTN_STYLUS3", 0x149},
        {"BTN_TOUCH", 0x14A}, {"BTN_STYLUS", 0x14B}, {"BTN_STYLUS2", 0x14C}, {"BTN_TOOL_DOUBLETAP", 0x14D},
        {"BTN_TOOL_TRIPLETAP", 0x14E}, {"BTN_TOOL_QUADTAP", 0x14F}, {"BTN_GEAR_DOWN", 0x150}, {"BTN_WHEEL", 0x150},
        {"BTN_GEAR_UP", 0x151}, {"BTN_DPAD_UP", 0x220}, {"BTN_DPAD_DOWN", 0x221}, {"BTN_DPAD_LEFT", 0x222},
        {"BTN_DPAD_RIGHT", 0x223}, {"BTN_TRIGGER_HAPPY", 0x2C0}, {"BTN_TRIGGER_HAPPY1", 0x2C0},
        {"BTN_TRIGGER_HAPPY2", 0x2C1}, {"BTN_TRIGGER_HAPPY3", 0x2C2}, {"BTN_TRIGGER_HAPPY4", 0x2C3},
        {"BTN_TRIGGER_HAPPY5", 0x2C4}, {"BTN_TRIGGER_HAPPY6", 0x2C5}, {"BTN_TRIGGER_HAPPY7", 0x2C6},
        {"BTN_TRIGGER_HAPPY8", 0x2C7}, {"BTN_TRIGGER_HAPPY9", 0x2C8}, {"BTN_TRIGGER_HAPPY10", 0x2C9},
        {"BTN_TRIGGER_HAPPY11", 0x2CA}, {"BTN_TRIGGER_HAPPY12", 0x2CB}, {"BTN_TRIGGER_HAPPY13", 0x2CC},
        {"BTN_TRIGGER_HAPPY14", 0x2CD}, {"BTN_TRIGGER_HAPPY15", 0x2CE}, {"BTN_TRIGGER_HAPPY16", 0x2CF},
        {"BTN_TRIGGER_HAPPY17", 0x2D0}, {"BTN_TRIGGER_HAPPY18", 0x2D1}, {"BTN_TRIGGER_HAPPY19", 0x2D2},
        {"BTN_TRIGGER_HAPPY20", 0x2D3}, {"BTN_TRIGGER_HAPPY21", 0x2D4}, {"BTN_TRIGGER_HAPPY22", 0x2D5},
        {"BTN_TRIGGER_HAPPY23", 0x2D6}, {"BTN_TRIGGER_HAPPY24", 0x2D7}, {"BTN_TRIGGER_HAPPY25", 0x2D8},
        {"BTN_TRIGGER_HAPPY26", 0x2D9}, {"BTN_TRIGGER_HAPPY27", 0x2DA}, {"BTN_TRIGGER_HAPPY28", 0x2DB},
        {"BTN_TRIGGER_HAPPY29", 0x2DC}, {"BTN_TRIGGER_HAPPY30", 0x2DD}, {"BTN_TRIGGER_HAPPY31", 0x2DE},
        {"BTN_TRIGGER_HAPPY32", 0x2DF}, {"BTN_TRIGGER_HAPPY33", 0x2E0}, {"BTN_TRIGGER_HAPPY34", 0x2E1},
        {"BTN_TRIGGER_HAPPY35", 0x2E2}, {"BTN_TRIGGER_HAPPY36", 0x2E3}, {"BTN_TRIGGER_HAPPY37", 0x2E4},
        {"BTN_TRIGGER_HAPPY38", 0x2E5}, {"BTN_TRIGGER_HAPPY39", 0x2E6}, {"BTN_TRIGGER_HAPPY40", 0x2E7}, {"EV_SYN", 0},
        {"EV_KEY", 1}, {"EV_REL", 2}, {"EV_ABS", 3}, {"EV_MSC", 4}, {"EV_SW", 5}, {"EV_LED", 0x11}, {"EV_SND", 0x12},
        {"EV_REP", 0x14}, {"EV_FF", 0x15}, {"EV_PWR", 0x16}, {"EV_FF_STATUS", 0x17}, {"EV_MAX", 0x1F},
        {"EV_CNT", 0x20}, {"EV_VERSION", 0x10001}, {"EVIOCGEFFECTS", 0x80044584, 'L'}, {"EVIOCGID", 0x80084502, 'L'},
        {"EVIOCGKEYCODE", 0x80084504, 'L'}, {"EVIOCGKEYCODE_V2", 0x80284504, 'L'}, {"EVIOCGMASK", 0x80104592, 'L'},
        {"EVIOCGRAB", 0x40044590, 'L'}, {"EVIOCGREP", 0x80084503, 'L'}, {"EVIOCGVERSION", 0x80044501, 'L'},
        {"EVIOCREVOKE", 0x40044591, 'L'}, {"EVIOCRMFF", 0x40044581, 'L'}, {"EVIOCSCLOCKID", 0x400445A0, 'L'},
        {"EVIOCSFF", 0x40304580, 'L'}, {"EVIOCSKEYCODE", 0x40084504, 'L'}, {"EVIOCSKEYCODE_V2", 0x40284504, 'L'},
        {"EVIOCSMASK", 0x40104593, 'L'}, {"EVIOCSREP", 0x40084503, 'L'}, {"FF_STATUS_STOPPED", 0},
        {"FF_STATUS_MAX", 1}, {"FF_STATUS_PLAYING", 1}, {"FF_EFFECT_MIN", 0x50}, {"FF_RUMBLE", 0x50},
        {"FF_PERIODIC", 0x51}, {"FF_CONSTANT", 0x52}, {"FF_SPRING", 0x53}, {"FF_FRICTION", 0x54}, {"FF_DAMPER", 0x55},
        {"FF_INERTIA", 0x56}, {"FF_EFFECT_MAX", 0x57}, {"FF_RAMP", 0x57}, {"FF_SQUARE", 0x58},
        {"FF_WAVEFORM_MIN", 0x58}, {"FF_TRIANGLE", 0x59}, {"FF_SINE", 0x5A}, {"FF_SAW_UP", 0x5B},
        {"FF_SAW_DOWN", 0x5C}, {"FF_CUSTOM", 0x5D}, {"FF_WAVEFORM_MAX", 0x5D}, {"FF_GAIN", 0x60},
        {"FF_MAX_EFFECTS", 0x60}, {"FF_AUTOCENTER", 0x61}, {"FF_MAX", 0x7F}, {"FF_CNT", 0x80}, {"ID_BUS", 0},
        {"ID_VENDOR", 1}, {"ID_PRODUCT", 2}, {"ID_VERSION", 3}, {"INPUT_PROP_POINTER", 0}, {"INPUT_PROP_DIRECT", 1},
        {"INPUT_PROP_BUTTONPAD", 2}, {"INPUT_PROP_SEMI_MT", 3}, {"INPUT_PROP_TOPBUTTONPAD", 4},
        {"INPUT_PROP_POINTING_STICK", 5}, {"INPUT_PROP_ACCELEROMETER", 6}, {"INPUT_PROP_MAX", 0x1F},
        {"INPUT_PROP_CNT", 0x20}, {"KEY_RESERVED", 0}, {"KEY_ESC", 1}, {"KEY_1", 2}, {"KEY_2", 3}, {"KEY_3", 4},
        {"KEY_4", 5}, {"KEY_5", 6}, {"KEY_6", 7}, {"KEY_7", 8}, {"KEY_8", 9}, {"KEY_9", 0xA}, {"KEY_0", 0xB},
        {"KEY_MINUS", 0xC}, {"KEY_EQUAL", 0xD}, {"KEY_BACKSPACE", 0xE}, {"KEY_TAB", 0xF}, {"KEY_Q", 0x10},
        {"KEY_W", 0x11}, {"KEY_E", 0x12}, {"KEY_R", 0x13}, {"KEY_T", 0x14}, {"KEY_Y", 0x15}, {"KEY_U", 0x16},
        {"KEY_I", 0x17}, {"KEY_O", 0x18}, {"KEY_P", 0x19}, {"KEY_LEFTBRACE", 0x1A}, {"KEY_RIGHTBRACE", 0x1B},
        {"KEY_ENTER", 0x1C}, {"KEY_LEFTCTRL", 0x1D}, {"KEY_A", 0x1E}, {"KEY_S", 0x1F}, {"KEY_D", 0x20},
        {"KEY_F", 0x21}, {"KEY_G", 0x22}, {"KEY_H", 0x23}, {"KEY_J", 0x24}, {"KEY_K", 0x25}, {"KEY_L", 0x26},
        {"KEY_SEMICOLON", 0x27}, {"KEY_APOSTROPHE", 0x28}, {"KEY_GRAVE", 0x29}, {"KEY_LEFTSHIFT", 0x2A},
        {"KEY_BACKSLASH", 0x2B}, {"KEY_Z", 0x2C}, {"KEY_X", 0x2D}, {"KEY_C", 0x2E}, {"KEY_V", 0x2F}, {"KEY_B", 0x30},
        {"KEY_N", 0x31}, {"KEY_M", 0x32}, {"KEY_COMMA", 0x33}, {"KEY_DOT", 0x34}, {"KEY_SLASH", 0x35},
        {"KEY_RIGHTSHIFT", 0x36}, {"KEY_KPASTERISK", 0x37}, {"KEY_LEFTALT", 0x38}, {"KEY_SPACE", 0x39},
        {"KEY_CAPSLOCK", 0x3A}, {"KEY_F1", 0x3B}, {"KEY_F2", 0x3C}, {"KEY_F3", 0x3D}, {"KEY_F4", 0x3E},
        {"KEY_F5", 0x3F}, {"KEY_F6", 0x40}, {"KEY_F7", 0x41}, {"KEY_F8", 0x42}, {"KEY_F9", 0x43}, {"KEY_F10", 0x44},
        {"KEY_NUMLOCK", 0x45}, {"KEY_SCROLLLOCK", 0x46}, {"KEY_KP7", 0x47}, {"KEY_KP8", 0x48}, {"KEY_KP9", 0x49},
        {"KEY_KPMINUS", 0x4A}, {"KEY_KP4", 0x4B}, {"KEY_KP5", 0x4C}, {"KEY_KP6", 0x4D}, {"KEY_KPPLUS", 0x4E},
        {"KEY_KP1", 0x4F}, {"KEY_KP2", 0x50}, {"KEY_KP3", 0x51}, {"KEY_KP0", 0x52}, {"KEY_KPDOT", 0x53},
        {"KEY_ZENKAKUHANKAKU", 0x55}, {"KEY_102ND", 0x56}, {"KEY_F11", 0x57}, {"KEY_F12", 0x58}, {"KEY_RO", 0x59},
        {"KEY_KATAKANA", 0x5A}, {"KEY_HIRAGANA", 0x5B}, {"KEY_HENKAN", 0x5C}, {"KEY_KATAKANAHIRAGANA", 0x5D},
        {"KEY_MUHENKAN", 0x5E}, {"KEY_KPJPCOMMA", 0x5F}, {"KEY_KPENTER", 0x60}, {"KEY_RIGHTCTRL", 0x61},
        {"KEY_KPSLASH", 0x62}, {"KEY_SYSRQ", 0x63}, {"KEY_RIGHTALT", 0x64}, {"KEY_LINEFEED", 0x65}, {"KEY_HOME", 0x66},
        {"KEY_UP", 0x67}, {"KEY_PAGEUP", 0x68}, {"KEY_LEFT", 0x69}, {"KEY_RIGHT", 0x6A}, {"KEY_END", 0x6B},
        {"KEY_DOWN", 0x6C}, {"KEY_PAGEDOWN", 0x6D}, {"KEY_INSERT", 0x6E}, {"KEY_DELETE", 0x6F}, {"KEY_MACRO", 0x70},
        {"KEY_MIN_INTERESTING", 0x71}, {"KEY_MUTE", 0x71}, {"KEY_VOLUMEDOWN", 0x72}, {"KEY_VOLUMEUP", 0x73},
        {"KEY_POWER", 0x74}, {"KEY_KPEQUAL", 0x75}, {"KEY_KPPLUSMINUS", 0x76}, {"KEY_PAUSE", 0x77},
        {"KEY_SCALE", 0x78}, {"KEY_KPCOMMA", 0x79}, {"KEY_HANGEUL", 0x7A}, {"KEY_HANGUEL", 0x7A}, {"KEY_HANJA", 0x7B},
        {"KEY_YEN", 0x7C}, {"KEY_LEFTMETA", 0x7D}, {"KEY_RIGHTMETA", 0x7E}, {"KEY_COMPOSE", 0x7F}, {"KEY_STOP", 0x80},
        {"KEY_AGAIN", 0x81}, {"KEY_PROPS", 0x82}, {"KEY_UNDO", 0x83}, {"KEY_FRONT", 0x84}, {"KEY_COPY", 0x85},
        {"KEY_OPEN", 0x86}, {"KEY_PASTE", 0x87}, {"KEY_FIND", 0x88}, {"KEY_CUT", 0x89}, {"KEY_HELP", 0x8A},
        {"KEY_MENU", 0x8B}, {"KEY_CALC", 0x8C}, {"KEY_SETUP", 0x8D}, {"KEY_SLEEP", 0x8E}, {"KEY_WAKEUP", 0x8F},
        {"KEY_FILE", 0x90}, {"KEY_SENDFILE", 0x91}, {"KEY_DELETEFILE", 0x92}, {"KEY_XFER", 0x93}, {"KEY_PROG1", 0x94},
        {"KEY_PROG2", 0x95}, {"KEY_WWW", 0x96}, {"KEY_MSDOS", 0x97}, {"KEY_COFFEE", 0x98}, {"KEY_SCREENLOCK", 0x98},
        {"KEY_DIRECTION", 0x99}, {"KEY_ROTATE_DISPLAY", 0x99}, {"KEY_CYCLEWINDOWS", 0x9A}, {"KEY_MAIL", 0x9B},
        {"KEY_BOOKMARKS", 0x9C}, {"KEY_COMPUTER", 0x9D}, {"KEY_BACK", 0x9E}, {"KEY_FORWARD", 0x9F},
        {"KEY_CLOSECD", 0xA0}, {"KEY_EJECTCD", 0xA1}, {"KEY_EJECTCLOSECD", 0xA2}, {"KEY_NEXTSONG", 0xA3},
        {"KEY_PLAYPAUSE", 0xA4}, {"KEY_PREVIOUSSONG", 0xA5}, {"KEY_STOPCD", 0xA6}, {"KEY_RECORD", 0xA7},
        {"KEY_REWIND", 0xA8}, {"KEY_PHONE", 0xA9}, {"KEY_ISO", 0xAA}, {"KEY_CONFIG", 0xAB}, {"KEY_HOMEPAGE", 0xAC},
        {"KEY_REFRESH", 0xAD}, {"KEY_EXIT", 0xAE}, {"KEY_MOVE", 0xAF}, {"KEY_EDIT", 0xB0}, {"KEY_SCROLLUP", 0xB1},
        {"KEY_SCROLLDOWN", 0xB2}, {"KEY_KPLEFTPAREN", 0xB3}, {"KEY_KPRIGHTPAREN", 0xB4}, {"KEY_NEW", 0xB5},
        {"KEY_REDO", 0xB6}, {"KEY_F13", 0xB7}, {"KEY_F14", 0xB8}, {"KEY_F15", 0xB9}, {"KEY_F16", 0xBA},
        {"KEY_F17", 0xBB}, {"KEY_F18", 0xBC}, {"KEY_F19", 0xBD}, {"KEY_F20", 0xBE}, {"KEY_F21", 0xBF},
        {"KEY_F22", 0xC0}, {"KEY_F23", 0xC1}, {"KEY_F24", 0xC2}, {"KEY_PLAYCD", 0xC8}, {"KEY_PAUSECD", 0xC9},
        {"KEY_PROG3", 0xCA}, {"KEY_PROG4", 0xCB}, {"KEY_ALL_APPLICATIONS", 0xCC}, {"KEY_DASHBOARD", 0xCC},
        {"KEY_SUSPEND", 0xCD}, {"KEY_CLOSE", 0xCE}, {"KEY_PLAY", 0xCF}, {"KEY_FASTFORWARD", 0xD0},
        {"KEY_BASSBOOST", 0xD1}, {"KEY_PRINT", 0xD2}, {"KEY_HP", 0xD3}, {"KEY_CAMERA", 0xD4}, {"KEY_SOUND", 0xD5},
        {"KEY_QUESTION", 0xD6}, {"KEY_EMAIL", 0xD7}, {"KEY_CHAT", 0xD8}, {"KEY_SEARCH", 0xD9}, {"KEY_CONNECT", 0xDA},
        {"KEY_FINANCE", 0xDB}, {"KEY_SPORT", 0xDC}, {"KEY_SHOP", 0xDD}, {"KEY_ALTERASE", 0xDE}, {"KEY_CANCEL", 0xDF},
        {"KEY_BRIGHTNESSDOWN", 0xE0}, {"KEY_BRIGHTNESSUP", 0xE1}, {"KEY_MEDIA", 0xE2}, {"KEY_SWITCHVIDEOMODE", 0xE3},
        {"KEY_KBDILLUMTOGGLE", 0xE4}, {"KEY_KBDILLUMDOWN", 0xE5}, {"KEY_KBDILLUMUP", 0xE6}, {"KEY_SEND", 0xE7},
        {"KEY_REPLY", 0xE8}, {"KEY_FORWARDMAIL", 0xE9}, {"KEY_SAVE", 0xEA}, {"KEY_DOCUMENTS", 0xEB},
        {"KEY_BATTERY", 0xEC}, {"KEY_BLUETOOTH", 0xED}, {"KEY_WLAN", 0xEE}, {"KEY_UWB", 0xEF}, {"KEY_UNKNOWN", 0xF0},
        {"KEY_VIDEO_NEXT", 0xF1}, {"KEY_VIDEO_PREV", 0xF2}, {"KEY_BRIGHTNESS_CYCLE", 0xF3},
        {"KEY_BRIGHTNESS_AUTO", 0xF4}, {"KEY_BRIGHTNESS_ZERO", 0xF4}, {"KEY_DISPLAY_OFF", 0xF5}, {"KEY_WIMAX", 0xF6},
        {"KEY_WWAN", 0xF6}, {"KEY_RFKILL", 0xF7}, {"KEY_MICMUTE", 0xF8}, {"KEY_OK", 0x160}, {"KEY_SELECT", 0x161},
        {"KEY_GOTO", 0x162}, {"KEY_CLEAR", 0x163}, {"KEY_POWER2", 0x164}, {"KEY_OPTION", 0x165}, {"KEY_INFO", 0x166},
        {"KEY_TIME", 0x167}, {"KEY_VENDOR", 0x168}, {"KEY_ARCHIVE", 0x169}, {"KEY_PROGRAM", 0x16A},
        {"KEY_CHANNEL", 0x16B}, {"KEY_FAVORITES", 0x16C}, {"KEY_EPG", 0x16D}, {"KEY_PVR", 0x16E}, {"KEY_MHP", 0x16F},
        {"KEY_LANGUAGE", 0x170}, {"KEY_TITLE", 0x171}, {"KEY_SUBTITLE", 0x172}, {"KEY_ANGLE", 0x173},
        {"KEY_FULL_SCREEN", 0x174}, {"KEY_ZOOM", 0x174}, {"KEY_MODE", 0x175}, {"KEY_KEYBOARD", 0x176},
        {"KEY_ASPECT_RATIO", 0x177}, {"KEY_SCREEN", 0x177}, {"KEY_PC", 0x178}, {"KEY_TV", 0x179}, {"KEY_TV2", 0x17A},
        {"KEY_VCR", 0x17B}, {"KEY_VCR2", 0x17C}, {"KEY_SAT", 0x17D}, {"KEY_SAT2", 0x17E}, {"KEY_CD", 0x17F},
        {"KEY_TAPE", 0x180}, {"KEY_RADIO", 0x181}, {"KEY_TUNER", 0x182}, {"KEY_PLAYER", 0x183}, {"KEY_TEXT", 0x184},
        {"KEY_DVD", 0x185}, {"KEY_AUX", 0x186}, {"KEY_MP3", 0x187}, {"KEY_AUDIO", 0x188}, {"KEY_VIDEO", 0x189},
        {"KEY_DIRECTORY", 0x18A}, {"KEY_LIST", 0x18B}, {"KEY_MEMO", 0x18C}, {"KEY_CALENDAR", 0x18D},
        {"KEY_RED", 0x18E}, {"KEY_GREEN", 0x18F}, {"KEY_YELLOW", 0x190}, {"KEY_BLUE", 0x191}, {"KEY_CHANNELUP", 0x192},
        {"KEY_CHANNELDOWN", 0x193}, {"KEY_FIRST", 0x194}, {"KEY_LAST", 0x195}, {"KEY_AB", 0x196}, {"KEY_NEXT", 0x197},
        {"KEY_RESTART", 0x198}, {"KEY_SLOW", 0x199}, {"KEY_SHUFFLE", 0x19A}, {"KEY_BREAK", 0x19B},
        {"KEY_PREVIOUS", 0x19C}, {"KEY_DIGITS", 0x19D}, {"KEY_TEEN", 0x19E}, {"KEY_TWEN", 0x19F},
        {"KEY_VIDEOPHONE", 0x1A0}, {"KEY_GAMES", 0x1A1}, {"KEY_ZOOMIN", 0x1A2}, {"KEY_ZOOMOUT", 0x1A3},
        {"KEY_ZOOMRESET", 0x1A4}, {"KEY_WORDPROCESSOR", 0x1A5}, {"KEY_EDITOR", 0x1A6}, {"KEY_SPREADSHEET", 0x1A7},
        {"KEY_GRAPHICSEDITOR", 0x1A8}, {"KEY_PRESENTATION", 0x1A9}, {"KEY_DATABASE", 0x1AA}, {"KEY_NEWS", 0x1AB},
        {"KEY_VOICEMAIL", 0x1AC}, {"KEY_ADDRESSBOOK", 0x1AD}, {"KEY_MESSENGER", 0x1AE},
        {"KEY_BRIGHTNESS_TOGGLE", 0x1AF}, {"KEY_DISPLAYTOGGLE", 0x1AF}, {"KEY_SPELLCHECK", 0x1B0},
        {"KEY_LOGOFF", 0x1B1}, {"KEY_DOLLAR", 0x1B2}, {"KEY_EURO", 0x1B3}, {"KEY_FRAMEBACK", 0x1B4},
        {"KEY_FRAMEFORWARD", 0x1B5}, {"KEY_CONTEXT_MENU", 0x1B6}, {"KEY_MEDIA_REPEAT", 0x1B7},
        {"KEY_10CHANNELSUP", 0x1B8}, {"KEY_10CHANNELSDOWN", 0x1B9}, {"KEY_IMAGES", 0x1BA},
        {"KEY_NOTIFICATION_CENTER", 0x1BC}, {"KEY_PICKUP_PHONE", 0x1BD}, {"KEY_HANGUP_PHONE", 0x1BE},
        {"KEY_LINK_PHONE", 0x1BF}, {"KEY_DEL_EOL", 0x1C0}, {"KEY_DEL_EOS", 0x1C1}, {"KEY_INS_LINE", 0x1C2},
        {"KEY_DEL_LINE", 0x1C3}, {"KEY_FN", 0x1D0}, {"KEY_FN_ESC", 0x1D1}, {"KEY_FN_F1", 0x1D2}, {"KEY_FN_F2", 0x1D3},
        {"KEY_FN_F3", 0x1D4}, {"KEY_FN_F4", 0x1D5}, {"KEY_FN_F5", 0x1D6}, {"KEY_FN_F6", 0x1D7}, {"KEY_FN_F7", 0x1D8},
        {"KEY_FN_F8", 0x1D9}, {"KEY_FN_F9", 0x1DA}, {"KEY_FN_F10", 0x1DB}, {"KEY_FN_F11", 0x1DC},
        {"KEY_FN_F12", 0x1DD}, {"KEY_FN_1", 0x1DE}, {"KEY_FN_2", 0x1DF}, {"KEY_FN_D", 0x1E0}, {"KEY_FN_E", 0x1E1},
        {"KEY_FN_F", 0x1E2}, {"KEY_FN_S", 0x1E3}, {"KEY_FN_B", 0x1E4}, {"KEY_FN_RIGHT_SHIFT", 0x1E5},
        {"KEY_BRL_DOT1", 0x1F1}, {"KEY_BRL_DOT2", 0x1F2}, {"KEY_BRL_DOT3", 0x1F3}, {"KEY_BRL_DOT4", 0x1F4},
        {"KEY_BRL_DOT5", 0x1F5}, {"KEY_BRL_DOT6", 0x1F6}, {"KEY_BRL_DOT7", 0x1F7}, {"KEY_BRL_DOT8", 0x1F8},
        {"KEY_BRL_DOT9", 0x1F9}, {"KEY_BRL_DOT10", 0x1FA}, {"KEY_NUMERIC_0", 0x200}, {"KEY_NUMERIC_1", 0x201},
        {"KEY_NUMERIC_2", 0x202}, {"KEY_NUMERIC_3", 0x203}, {"KEY_NUMERIC_4", 0x204}, {"KEY_NUMERIC_5", 0x205},
        {"KEY_NUMERIC_6", 0x206}, {"KEY_NUMERIC_7", 0x207}, {"KEY_NUMERIC_8", 0x208}, {"KEY_NUMERIC_9", 0x209},
        {"KEY_NUMERIC_STAR", 0x20A}, {"KEY_NUMERIC_POUND", 0x20B}, {"KEY_NUMERIC_A", 0x20C}, {"KEY_NUMERIC_B", 0x20D},
        {"KEY_NUMERIC_C", 0x20E}, {"KEY_NUMERIC_D", 0x20F}, {"KEY_CAMERA_FOCUS", 0x210}, {"KEY_WPS_BUTTON", 0x211},
        {"KEY_TOUCHPAD_TOGGLE", 0x212}, {"KEY_TOUCHPAD_ON", 0x213}, {"KEY_TOUCHPAD_OFF", 0x214},
        {"KEY_CAMERA_ZOOMIN", 0x215}, {"KEY_CAMERA_ZOOMOUT", 0x216}, {"KEY_CAMERA_UP", 0x217},
        {"KEY_CAMERA_DOWN", 0x218}, {"KEY_CAMERA_LEFT", 0x219}, {"KEY_CAMERA_RIGHT", 0x21A},
        {"KEY_ATTENDANT_ON", 0x21B}, {"KEY_ATTENDANT_OFF", 0x21C}, {"KEY_ATTENDANT_TOGGLE", 0x21D},
        {"KEY_LIGHTS_TOGGLE", 0x21E}, {"KEY_ALS_TOGGLE", 0x230}, {"KEY_ROTATE_LOCK_TOGGLE", 0x231},
        {"KEY_REFRESH_RATE_TOGGLE", 0x232}, {"KEY_BUTTONCONFIG", 0x240}, {"KEY_TASKMANAGER", 0x241},
        {"KEY_JOURNAL", 0x242}, {"KEY_CONTROLPANEL", 0x243}, {"KEY_APPSELECT", 0x244}, {"KEY_SCREENSAVER", 0x245},
        {"KEY_VOICECOMMAND", 0x246}, {"KEY_ASSISTANT", 0x247}, {"KEY_KBD_LAYOUT_NEXT", 0x248},
        {"KEY_EMOJI_PICKER", 0x249}, {"KEY_DICTATE", 0x24A}, {"KEY_CAMERA_ACCESS_ENABLE", 0x24B},
        {"KEY_CAMERA_ACCESS_DISABLE", 0x24C}, {"KEY_CAMERA_ACCESS_TOGGLE", 0x24D}, {"KEY_ACCESSIBILITY", 0x24E},
        {"KEY_DO_NOT_DISTURB", 0x24F}, {"KEY_BRIGHTNESS_MIN", 0x250}, {"KEY_BRIGHTNESS_MAX", 0x251},
        {"KEY_KBDINPUTASSIST_PREV", 0x260}, {"KEY_KBDINPUTASSIST_NEXT", 0x261},
        {"KEY_KBDINPUTASSIST_PREVGROUP", 0x262}, {"KEY_KBDINPUTASSIST_NEXTGROUP", 0x263},
        {"KEY_KBDINPUTASSIST_ACCEPT", 0x264}, {"KEY_KBDINPUTASSIST_CANCEL", 0x265}, {"KEY_RIGHT_UP", 0x266},
        {"KEY_RIGHT_DOWN", 0x267}, {"KEY_LEFT_UP", 0x268}, {"KEY_LEFT_DOWN", 0x269}, {"KEY_ROOT_MENU", 0x26A},
        {"KEY_MEDIA_TOP_MENU", 0x26B}, {"KEY_NUMERIC_11", 0x26C}, {"KEY_NUMERIC_12", 0x26D}, {"KEY_AUDIO_DESC", 0x26E},
        {"KEY_3D_MODE", 0x26F}, {"KEY_NEXT_FAVORITE", 0x270}, {"KEY_STOP_RECORD", 0x271}, {"KEY_PAUSE_RECORD", 0x272},
        {"KEY_VOD", 0x273}, {"KEY_UNMUTE", 0x274}, {"KEY_FASTREVERSE", 0x275}, {"KEY_SLOWREVERSE", 0x276},
        {"KEY_DATA", 0x277}, {"KEY_ONSCREEN_KEYBOARD", 0x278}, {"KEY_PRIVACY_SCREEN_TOGGLE", 0x279},
        {"KEY_SELECTIVE_SCREENSHOT", 0x27A}, {"KEY_NEXT_ELEMENT", 0x27B}, {"KEY_PREVIOUS_ELEMENT", 0x27C},
        {"KEY_AUTOPILOT_ENGAGE_TOGGLE", 0x27D}, {"KEY_MARK_WAYPOINT", 0x27E}, {"KEY_SOS", 0x27F},
        {"KEY_NAV_CHART", 0x280}, {"KEY_FISHING_CHART", 0x281}, {"KEY_SINGLE_RANGE_RADAR", 0x282},
        {"KEY_DUAL_RANGE_RADAR", 0x283}, {"KEY_RADAR_OVERLAY", 0x284}, {"KEY_TRADITIONAL_SONAR", 0x285},
        {"KEY_CLEARVU_SONAR", 0x286}, {"KEY_SIDEVU_SONAR", 0x287}, {"KEY_NAV_INFO", 0x288},
        {"KEY_BRIGHTNESS_MENU", 0x289}, {"KEY_MACRO1", 0x290}, {"KEY_MACRO2", 0x291}, {"KEY_MACRO3", 0x292},
        {"KEY_MACRO4", 0x293}, {"KEY_MACRO5", 0x294}, {"KEY_MACRO6", 0x295}, {"KEY_MACRO7", 0x296},
        {"KEY_MACRO8", 0x297}, {"KEY_MACRO9", 0x298}, {"KEY_MACRO10", 0x299}, {"KEY_MACRO11", 0x29A},
        {"KEY_MACRO12", 0x29B}, {"KEY_MACRO13", 0x29C}, {"KEY_MACRO14", 0x29D}, {"KEY_MACRO15", 0x29E},
        {"KEY_MACRO16", 0x29F}, {"KEY_MACRO17", 0x2A0}, {"KEY_MACRO18", 0x2A1}, {"KEY_MACRO19", 0x2A2},
        {"KEY_MACRO20", 0x2A3}, {"KEY_MACRO21", 0x2A4}, {"KEY_MACRO22", 0x2A5}, {"KEY_MACRO23", 0x2A6},
        {"KEY_MACRO24", 0x2A7}, {"KEY_MACRO25", 0x2A8}, {"KEY_MACRO26", 0x2A9}, {"KEY_MACRO27", 0x2AA},
        {"KEY_MACRO28", 0x2AB}, {"KEY_MACRO29", 0x2AC}, {"KEY_MACRO30", 0x2AD}, {"KEY_MACRO_RECORD_START", 0x2B0},
        {"KEY_MACRO_RECORD_STOP", 0x2B1}, {"KEY_MACRO_PRESET_CYCLE", 0x2B2}, {"KEY_MACRO_PRESET1", 0x2B3},
        {"KEY_MACRO_PRESET2", 0x2B4}, {"KEY_MACRO_PRESET3", 0x2B5}, {"KEY_KBD_LCD_MENU1", 0x2B8},
        {"KEY_KBD_LCD_MENU2", 0x2B9}, {"KEY_KBD_LCD_MENU3", 0x2BA}, {"KEY_KBD_LCD_MENU4", 0x2BB},
        {"KEY_KBD_LCD_MENU5", 0x2BC}, {"KEY_MAX", 0x2FF}, {"KEY_CNT", 0x300}, {"LED_NUML", 0}, {"LED_CAPSL", 1},
        {"LED_SCROLLL", 2}, {"LED_COMPOSE", 3}, {"LED_KANA", 4}, {"LED_SLEEP", 5}, {"LED_SUSPEND", 6}, {"LED_MUTE", 7},
        {"LED_MISC", 8}, {"LED_MAIL", 9}, {"LED_CHARGING", 0xA}, {"LED_MAX", 0xF}, {"LED_CNT", 0x10},
        {"MSC_SERIAL", 0}, {"MSC_PULSELED", 1}, {"MSC_GESTURE", 2}, {"MSC_RAW", 3}, {"MSC_SCAN", 4},
        {"MSC_TIMESTAMP", 5}, {"MSC_MAX", 7}, {"MSC_CNT", 8}, {"MT_TOOL_FINGER", 0}, {"MT_TOOL_PEN", 1},
        {"MT_TOOL_PALM", 2}, {"MT_TOOL_DIAL", 0xA}, {"MT_TOOL_MAX", 0xF}, {"REL_X", 0}, {"REL_Y", 1}, {"REL_Z", 2},
        {"REL_RX", 3}, {"REL_RY", 4}, {"REL_RZ", 5}, {"REL_HWHEEL", 6}, {"REL_DIAL", 7}, {"REL_WHEEL", 8},
        {"REL_MISC", 9}, {"REL_RESERVED", 0xA}, {"REL_WHEEL_HI_RES", 0xB}, {"REL_HWHEEL_HI_RES", 0xC},
        {"REL_MAX", 0xF}, {"REL_CNT", 0x10}, {"REP_DELAY", 0}, {"REP_MAX", 1}, {"REP_PERIOD", 1}, {"REP_CNT", 2},
        {"SND_CLICK", 0}, {"SND_BELL", 1}, {"SND_TONE", 2}, {"SND_MAX", 7}, {"SND_CNT", 8}, {"SW_LID", 0},
        {"SW_TABLET_MODE", 1}, {"SW_HEADPHONE_INSERT", 2}, {"SW_RADIO", 3}, {"SW_RFKILL_ALL", 3},
        {"SW_MICROPHONE_INSERT", 4}, {"SW_DOCK", 5}, {"SW_LINEOUT_INSERT", 6}, {"SW_JACK_PHYSICAL_INSERT", 7},
        {"SW_VIDEOOUT_INSERT", 8}, {"SW_CAMERA_LENS_COVER", 9}, {"SW_KEYPAD_SLIDE", 0xA}, {"SW_FRONT_PROXIMITY", 0xB},
        {"SW_ROTATE_LOCK", 0xC}, {"SW_LINEIN_INSERT", 0xD}, {"SW_MUTE_DEVICE", 0xE}, {"SW_PEN_INSERTED", 0xF},
        {"SW_MACHINE_COVER", 0x10}, {"SW_MAX", 0x10}, {"SW_CNT", 0x11}, {"SYN_REPORT", 0}, {"SYN_CONFIG", 1},
        {"SYN_MT_REPORT", 2}, {"SYN_DROPPED", 3}, {"SYN_MAX", 0xF}, {"SYN_CNT", 0x10},
        {"HIDIOCGRAWINFO", 0x80084803, 'L'}, {"HIDIOCGRDESC", 0x90044802, 'L'}, {"HIDIOCGRDESCSIZE", 0x80044801, 'L'},
        {"HID_MAX_DESCRIPTOR_SIZE", 0x1000},
        {"BPF_FS_MAGIC", 0xCAFE4A11, 'u'}, {"BTRFS_SUPER_MAGIC", 0x9123683E, 'u'}, {"CGROUP_SUPER_MAGIC", 0x27E0EB},
        {"CGROUP2_SUPER_MAGIC", 0x63677270}, {"CIFS_SUPER_MAGIC", 0xFF534D42, 'u'}, {"DEBUGFS_MAGIC", 0x64626720},
        {"DEVPTS_SUPER_MAGIC", 0x1CD1}, {"EXFAT_SUPER_MAGIC", 0x2011BAB0}, {"EXT2_SUPER_MAGIC", 0xEF53},
        {"EXT3_SUPER_MAGIC", 0xEF53}, {"EXT4_SUPER_MAGIC", 0xEF53}, {"F2FS_SUPER_MAGIC", 0xF2F52010, 'u'},
        {"FUSE_SUPER_MAGIC", 0x65735546}, {"HUGETLBFS_MAGIC", 0x958458F6, 'u'}, {"MSDOS_SUPER_MAGIC", 0x4D44},
        {"NFS_SUPER_MAGIC", 0x6969}, {"NSFS_MAGIC", 0x6E736673}, {"OVERLAYFS_SUPER_MAGIC", 0x794C7630},
        {"PIPEFS_MAGIC", 0x50495045}, {"PROC_SUPER_MAGIC", 0x9FA0}, {"RAMFS_MAGIC", 0x858458F6, 'u'},
        {"SECURITYFS_MAGIC", 0x73636673}, {"SELINUX_MAGIC", 0xF97CFF8C, 'u'}, {"SMB_SUPER_MAGIC", 0x517B},
        {"SMB2_SUPER_MAGIC", 0xFE534D42, 'u'}, {"SOCKFS_MAGIC", 0x534F434B}, {"SQUASHFS_MAGIC", 0x73717368},
        {"SYSFS_MAGIC", 0x62656572}, {"TMPFS_MAGIC", 0x1021994}, {"TRACEFS_MAGIC", 0x74726163},
        {"XFS_SUPER_MAGIC", 0x58465342},
        {"CAP_CHOWN", 0}, {"CAP_DAC_OVERRIDE", 1}, {"CAP_DAC_READ_SEARCH", 2}, {"CAP_FOWNER", 3}, {"CAP_FSETID", 4},
        {"CAP_KILL", 5}, {"CAP_SETGID", 6}, {"CAP_SETUID", 7}, {"CAP_SETPCAP", 8}, {"CAP_LINUX_IMMUTABLE", 9},
        {"CAP_NET_BIND_SERVICE", 0xA}, {"CAP_NET_BROADCAST", 0xB}, {"CAP_NET_ADMIN", 0xC}, {"CAP_NET_RAW", 0xD},
        {"CAP_IPC_LOCK", 0xE}, {"CAP_IPC_OWNER", 0xF}, {"CAP_SYS_MODULE", 0x10}, {"CAP_SYS_RAWIO", 0x11},
        {"CAP_SYS_CHROOT", 0x12}, {"CAP_SYS_PTRACE", 0x13}, {"CAP_SYS_PACCT", 0x14}, {"CAP_SYS_ADMIN", 0x15},
        {"CAP_SYS_BOOT", 0x16}, {"CAP_SYS_NICE", 0x17}, {"CAP_SYS_RESOURCE", 0x18}, {"CAP_SYS_TIME", 0x19},
        {"CAP_SYS_TTY_CONFIG", 0x1A}, {"CAP_MKNOD", 0x1B}, {"CAP_LEASE", 0x1C}, {"CAP_AUDIT_WRITE", 0x1D},
        {"CAP_AUDIT_CONTROL", 0x1E}, {"CAP_SETFCAP", 0x1F}, {"CAP_MAC_OVERRIDE", 0x20}, {"CAP_MAC_ADMIN", 0x21},
        {"CAP_SYSLOG", 0x22}, {"CAP_WAKE_ALARM", 0x23}, {"CAP_BLOCK_SUSPEND", 0x24}, {"CAP_AUDIT_READ", 0x25},
        {"CAP_PERFMON", 0x26}, {"CAP_BPF", 0x27}, {"CAP_CHECKPOINT_RESTORE", 0x28}, {"CAP_LAST_CAP", 0x28},
        {"_LINUX_CAPABILITY_U32S_3", 2}, {"_LINUX_CAPABILITY_VERSION_1", 0x19980330},
        {"_LINUX_CAPABILITY_VERSION_2", 0x20071026}, {"_LINUX_CAPABILITY_VERSION_3", 0x20080522},
        {"FIEMAP_EXTENT_DATA_ENCRYPTED", 0x80}, {"FIEMAP_EXTENT_DATA_INLINE", 0x200},
        {"FIEMAP_EXTENT_DATA_TAIL", 0x400}, {"FIEMAP_EXTENT_DELALLOC", 4}, {"FIEMAP_EXTENT_ENCODED", 8},
        {"FIEMAP_EXTENT_LAST", 1}, {"FIEMAP_EXTENT_MERGED", 0x1000}, {"FIEMAP_EXTENT_NOT_ALIGNED", 0x100},
        {"FIEMAP_EXTENT_SHARED", 0x2000}, {"FIEMAP_EXTENT_UNKNOWN", 2}, {"FIEMAP_EXTENT_UNWRITTEN", 0x800},
        {"FIEMAP_FLAGS_COMPAT", 3}, {"FIEMAP_FLAG_CACHE", 4}, {"FIEMAP_FLAG_SYNC", 1}, {"FIEMAP_FLAG_XATTR", 2},
        {"FIEMAP_MAX_OFFSET", -1, 'y'}, {"IOCB_FLAG_IOPRIO", 2}, {"IOCB_FLAG_RESFD", 1}, {"MPOL_F_ADDR", 2},
        {"MPOL_F_MEMS_ALLOWED", 4}, {"MPOL_F_NODE", 1}, {"MPOL_F_RELATIVE_NODES", 0x4000},
        {"MPOL_F_STATIC_NODES", 0x8000}, {"MPOL_MF_MOVE", 2}, {"MPOL_MF_MOVE_ALL", 4}, {"MPOL_MF_STRICT", 1},
        {"TASKSTATS_GENL_VERSION", 1}, {"TASKSTATS_VERSION", 0xF}, {"TS_COMM_LEN", 0x20}, {"XATTR_CREATE", 1},
        {"XATTR_REPLACE", 2},
        {"NT_PRSTATUS", 1}, {"NT_PRFPREG", 2}, {"NT_FPREGSET", 2}, {"NT_PRPSINFO", 3}, {"NT_PRXREG", 4},
        {"NT_TASKSTRUCT", 4}, {"NT_PLATFORM", 5}, {"NT_AUXV", 6}, {"NT_GWINDOWS", 7}, {"NT_ASRS", 8},
        {"NT_PSTATUS", 10}, {"NT_PSINFO", 13}, {"NT_PRCRED", 14}, {"NT_UTSNAME", 15}, {"NT_LWPSTATUS", 16},
        {"NT_LWPSINFO", 17}, {"NT_PRFPXREG", 20}, {"NT_SIGINFO", 0x53494749}, {"NT_FILE", 0x46494c45},
        {"NT_PRXFPREG", 0x46e62b7f}, {"NT_386_TLS", 0x200}, {"NT_386_IOPERM", 0x201}, {"NT_X86_XSTATE", 0x202},
        {"NT_X86_SHSTK", 0x204}, {"NT_ARM_VFP", 0x400}, {"NT_ARM_TLS", 0x401}, {"NT_ARM_HW_BREAK", 0x402},
        {"NT_ARM_HW_WATCH", 0x403}, {"NT_ARM_SYSTEM_CALL", 0x404}, {"NT_ARM_SVE", 0x405}, {"NT_ARM_PAC_MASK", 0x406},
        {"NT_ARM_PACA_KEYS", 0x407}, {"NT_ARM_PACG_KEYS", 0x408}, {"NT_ARM_TAGGED_ADDR_CTRL", 0x409},
        {"NT_ARM_PAC_ENABLED_KEYS", 0x40a}, {"NT_VMCOREDD", 0x700}, {"NT_VERSION", 1}, {"NT_GNU_ABI_TAG", 1},
        {"NT_GNU_HWCAP", 2}, {"NT_GNU_BUILD_ID", 3}, {"NT_GNU_GOLD_VERSION", 4}, {"NT_GNU_PROPERTY_TYPE_0", 5},
        {"NT_FDO_PACKAGING_METADATA", 0xcafe1a7e, 'u'},
        {"ALG_SET_KEY", 1}, {"ALG_SET_IV", 2}, {"ALG_SET_OP", 3}, {"ALG_SET_AEAD_ASSOCLEN", 4},
        {"ALG_SET_AEAD_AUTHSIZE", 5}, {"ALG_SET_DRBG_ENTROPY", 6}, {"ALG_SET_KEY_BY_KEY_SERIAL", 7},
        {"ALG_OP_DECRYPT", 0}, {"ALG_OP_ENCRYPT", 1},
        {"MAX_LINKS", 0x20}, {"NETLINK_ROUTE", 0}, {"NETLINK_ADD_MEMBERSHIP", 1}, {"NETLINK_UNUSED", 1},
        {"NETLINK_DROP_MEMBERSHIP", 2}, {"NETLINK_USERSOCK", 2}, {"NETLINK_FIREWALL", 3}, {"NETLINK_PKTINFO", 3},
        {"NETLINK_BROADCAST_ERROR", 4}, {"NETLINK_INET_DIAG", 4}, {"NETLINK_SOCK_DIAG", 4}, {"NETLINK_NFLOG", 5},
        {"NETLINK_NO_ENOBUFS", 5}, {"NETLINK_RX_RING", 6}, {"NETLINK_XFRM", 6}, {"NETLINK_SELINUX", 7},
        {"NETLINK_TX_RING", 7}, {"NETLINK_ISCSI", 8}, {"NETLINK_LISTEN_ALL_NSID", 8}, {"NETLINK_AUDIT", 9},
        {"NETLINK_LIST_MEMBERSHIPS", 9}, {"NETLINK_CAP_ACK", 0xA}, {"NETLINK_FIB_LOOKUP", 0xA},
        {"NETLINK_CONNECTOR", 0xB}, {"NETLINK_EXT_ACK", 0xB}, {"NETLINK_GET_STRICT_CHK", 0xC},
        {"NETLINK_NETFILTER", 0xC}, {"NETLINK_IP6_FW", 0xD}, {"NETLINK_DNRTMSG", 0xE}, {"NETLINK_KOBJECT_UEVENT", 0xF},
        {"NETLINK_GENERIC", 0x10}, {"NETLINK_SCSITRANSPORT", 0x12}, {"NETLINK_ECRYPTFS", 0x13}, {"NETLINK_RDMA", 0x14},
        {"NETLINK_CRYPTO", 0x15}, {"NETLINK_SMC", 0x16}, {"NLA_TYPE_MASK", -49153}, {"NLA_ALIGNTO", 4},
        {"NLA_HDRLEN", 4}, {"NLA_F_NET_BYTEORDER", 0x4000}, {"NLA_F_NESTED", 0x8000}, {"NLM_F_REQUEST", 1},
        {"NLM_F_MULTI", 2}, {"NLM_F_ACK", 4}, {"NLM_F_ECHO", 8}, {"NLM_F_DUMP_INTR", 0x10},
        {"NLM_F_DUMP_FILTERED", 0x20}, {"NLM_F_CAPPED", 0x100}, {"NLM_F_NONREC", 0x100}, {"NLM_F_REPLACE", 0x100},
        {"NLM_F_ROOT", 0x100}, {"NLM_F_ACK_TLVS", 0x200}, {"NLM_F_BULK", 0x200}, {"NLM_F_EXCL", 0x200},
        {"NLM_F_MATCH", 0x200}, {"NLM_F_DUMP", 0x300}, {"NLM_F_ATOMIC", 0x400}, {"NLM_F_CREATE", 0x400},
        {"NLM_F_APPEND", 0x800}, {"NLMSG_NOOP", 1}, {"NLMSG_ERROR", 2}, {"NLMSG_DONE", 3}, {"NLMSG_ALIGNTO", 4, 'u'},
        {"NLMSG_OVERRUN", 4}, {"NLMSG_HDRLEN", 0x10}, {"NLMSG_MIN_TYPE", 0x10},
        {"RTA_ALIGNTO", 4, 'u'}, {"RTA_MAX", 0x1E}, {"RTEXT_FILTER_VF", 1}, {"RTEXT_FILTER_BRVLAN", 2},
        {"RTEXT_FILTER_BRVLAN_COMPRESSED", 4}, {"RTEXT_FILTER_SKIP_STATS", 8}, {"RTM_BASE", 0x10},
        {"RTM_NEWLINK", 0x10}, {"RTM_DELLINK", 0x11}, {"RTM_GETLINK", 0x12}, {"RTM_SETLINK", 0x13},
        {"RTM_NEWADDR", 0x14}, {"RTM_DELADDR", 0x15}, {"RTM_GETADDR", 0x16}, {"RTM_NEWROUTE", 0x18},
        {"RTM_DELROUTE", 0x19}, {"RTM_GETROUTE", 0x1A}, {"RTM_NEWNEIGH", 0x1C}, {"RTM_DELNEIGH", 0x1D},
        {"RTM_GETNEIGH", 0x1E}, {"RTM_NEWRULE", 0x20}, {"RTM_DELRULE", 0x21}, {"RTM_GETRULE", 0x22},
        {"RTM_NEWQDISC", 0x24}, {"RTM_DELQDISC", 0x25}, {"RTM_GETQDISC", 0x26}, {"RTM_NEWTCLASS", 0x28},
        {"RTM_DELTCLASS", 0x29}, {"RTM_GETTCLASS", 0x2A}, {"RTM_NEWTFILTER", 0x2C}, {"RTM_DELTFILTER", 0x2D},
        {"RTM_GETTFILTER", 0x2E}, {"RTM_NEWACTION", 0x30}, {"RTM_DELACTION", 0x31}, {"RTM_GETACTION", 0x32},
        {"RTM_NEWPREFIX", 0x34}, {"RTM_GETMULTICAST", 0x3A}, {"RTM_GETANYCAST", 0x3E}, {"RTM_NEWNEIGHTBL", 0x40},
        {"RTM_GETNEIGHTBL", 0x42}, {"RTM_SETNEIGHTBL", 0x43}, {"RTM_NEWNDUSEROPT", 0x44}, {"RTM_NEWNETCONF", 0x50},
        {"RTM_DELNETCONF", 0x51}, {"RTM_GETNETCONF", 0x52}, {"RTM_NEWMDB", 0x54}, {"RTM_DELMDB", 0x55},
        {"RTM_GETMDB", 0x56}, {"RTM_NEWNSID", 0x58}, {"RTM_DELNSID", 0x59}, {"RTM_GETNSID", 0x5A},
        {"RTM_NEWSTATS", 0x5C}, {"RTM_GETSTATS", 0x5E}, {"RTM_SETSTATS", 0x5F}, {"RTM_NEWCHAIN", 0x64},
        {"RTM_DELCHAIN", 0x65}, {"RTM_GETCHAIN", 0x66}, {"RTM_NEWNEXTHOP", 0x68}, {"RTM_DELNEXTHOP", 0x69},
        {"RTM_GETNEXTHOP", 0x6A}, {"RTM_NEWLINKPROP", 0x6C}, {"RTM_DELLINKPROP", 0x6D}, {"RTM_GETLINKPROP", 0x6E},
        {"RTM_NEWVLAN", 0x70}, {"RTM_DELVLAN", 0x71}, {"RTM_GETVLAN", 0x72}, {"RTM_F_NOTIFY", 0x100},
        {"RTM_F_CLONED", 0x200}, {"RTM_F_EQUALIZE", 0x400}, {"RTM_F_PREFIX", 0x800}, {"RTM_F_LOOKUP_TABLE", 0x1000},
        {"RTM_F_FIB_MATCH", 0x2000}, {"RTMGRP_LINK", 1}, {"RTMGRP_NOTIFY", 2}, {"RTMGRP_NEIGH", 4}, {"RTMGRP_TC", 8},
        {"RTMGRP_IPV4_IFADDR", 0x10}, {"RTMGRP_IPV4_MROUTE", 0x20}, {"RTMGRP_IPV4_ROUTE", 0x40},
        {"RTMGRP_IPV4_RULE", 0x80}, {"RTMGRP_IPV6_IFADDR", 0x100}, {"RTMGRP_IPV6_MROUTE", 0x200},
        {"RTMGRP_IPV6_ROUTE", 0x400}, {"RTMGRP_IPV6_IFINFO", 0x800}, {"RTMGRP_IPV6_PREFIX", 0x20000}, {"RTN_MAX", 0xB},
        {"RTNH_F_DEAD", 1}, {"RTNH_F_PERVASIVE", 2}, {"RTNH_ALIGNTO", 4}, {"RTNH_F_ONLINK", 4}, {"RTNH_F_OFFLOAD", 8},
        {"RTNH_F_LINKDOWN", 0x10}, {"RTNH_F_UNRESOLVED", 0x20}, {"RTNH_F_TRAP", 0x40}, {"RTNLGRP_NONE", 0},
        {"RTNLGRP_LINK", 1}, {"RTNLGRP_NOTIFY", 2}, {"RTNLGRP_NEIGH", 3}, {"RTNLGRP_TC", 4},
        {"RTNLGRP_IPV4_IFADDR", 5}, {"RTNLGRP_IPV4_MROUTE", 6}, {"RTNLGRP_IPV4_ROUTE", 7}, {"RTNLGRP_IPV4_RULE", 8},
        {"RTNLGRP_IPV6_IFADDR", 9}, {"RTNLGRP_IPV6_MROUTE", 0xA}, {"RTNLGRP_IPV6_ROUTE", 0xB},
        {"RTNLGRP_IPV6_IFINFO", 0xC}, {"RTNLGRP_IPV6_PREFIX", 0x12}, {"RTNLGRP_IPV6_RULE", 0x13},
        {"RTNLGRP_ND_USEROPT", 0x14}, {"RTNLGRP_PHONET_IFADDR", 0x15}, {"RTNLGRP_PHONET_ROUTE", 0x16},
        {"RTNLGRP_DCB", 0x17}, {"RTNLGRP_IPV4_NETCONF", 0x18}, {"RTNLGRP_IPV6_NETCONF", 0x19}, {"RTNLGRP_MDB", 0x1A},
        {"RTNLGRP_MPLS_ROUTE", 0x1B}, {"RTNLGRP_NSID", 0x1C}, {"RTNLGRP_MPLS_NETCONF", 0x1D},
        {"RTNLGRP_IPV4_MROUTE_R", 0x1E}, {"RTNLGRP_IPV6_MROUTE_R", 0x1F}, {"RTNLGRP_NEXTHOP", 0x20},
        {"RTNLGRP_BRVLAN", 0x21}, {"RTPROT_UNSPEC", 0}, {"RTPROT_REDIRECT", 1}, {"RTPROT_KERNEL", 2},
        {"RTPROT_BOOT", 3}, {"RTPROT_STATIC", 4}, {"RTPROT_RA", 9}, {"RTPROT_ZEBRA", 0xB}, {"RTPROT_BIRD", 0xC},
        {"RTPROT_DHCP", 0x10}, {"RTPROT_KEEPALIVED", 0x12}, {"RTPROT_BABEL", 0x2A}, {"RTPROT_BGP", 0xBA},
        {"RTPROT_ISIS", 0xBB}, {"RTPROT_OSPF", 0xBC}, {"RTPROT_RIP", 0xBD}, {"RTPROT_EIGRP", 0xC0}, {"IFLA_MAX", 0x42},
        {"IFA_F_SECONDARY", 1}, {"IFA_F_TEMPORARY", 1}, {"IFA_F_NODAD", 2}, {"IFA_F_OPTIMISTIC", 4},
        {"IFA_F_DADFAILED", 8}, {"IFA_MAX", 0xB}, {"IFA_F_HOMEADDRESS", 0x10}, {"IFA_F_DEPRECATED", 0x20},
        {"IFA_F_TENTATIVE", 0x40}, {"IFA_F_PERMANENT", 0x80}, {"IFA_F_MANAGETEMPADDR", 0x100},
        {"IFA_F_NOPREFIXROUTE", 0x200}, {"IFA_F_MCAUTOJOIN", 0x400}, {"IFA_F_STABLE_PRIVACY", 0x800},
        {"NDA_MAX", 0x11}, {"NTF_USE", 1}, {"NTF_SELF", 2}, {"NTF_MASTER", 4}, {"NTF_PROXY", 8},
        {"NTF_EXT_LEARNED", 0x10}, {"NTF_ROUTER", 0x80}, {"NUD_NONE", 0}, {"NUD_INCOMPLETE", 1}, {"NUD_REACHABLE", 2},
        {"NUD_STALE", 4}, {"NUD_DELAY", 8}, {"NUD_PROBE", 0x10}, {"NUD_FAILED", 0x20}, {"NUD_NOARP", 0x40},
        {"NUD_PERMANENT", 0x80},
        {"IFF_UP", 1}, {"IFF_BROADCAST", 2}, {"IFF_DEBUG", 4}, {"IFF_LOOPBACK", 8}, {"IFF_POINTOPOINT", 0x10},
        {"IFF_NOTRAILERS", 0x20}, {"IFF_RUNNING", 0x40}, {"IFF_NOARP", 0x80}, {"IFF_PROMISC", 0x100},
        {"IFF_ALLMULTI", 0x200}, {"IFF_MASTER", 0x400}, {"IFF_SLAVE", 0x800}, {"IFF_MULTICAST", 0x1000},
        {"IFF_PORTSEL", 0x2000}, {"IFF_AUTOMEDIA", 0x4000}, {"IFF_DYNAMIC", 0x8000}, {"IFF_LOWER_UP", 0x10000},
        {"IFF_DORMANT", 0x20000}, {"IFF_ECHO", 0x40000}, {"IFHWADDRLEN", 6}, {"SIOCETHTOOL", 0x8946},
        {"SIOCGARP", 0x8954}, {"SIOCGIFADDR", 0x8915}, {"SIOCGIFBRDADDR", 0x8919}, {"SIOCGIFCONF", 0x8912},
        {"SIOCGIFDSTADDR", 0x8917}, {"SIOCGIFFLAGS", 0x8913}, {"SIOCGIFHWADDR", 0x8927}, {"SIOCGIFINDEX", 0x8933},
        {"SIOCGIFMETRIC", 0x891D}, {"SIOCGIFMTU", 0x8921}, {"SIOCGIFNAME", 0x8910}, {"SIOCGIFNETMASK", 0x891B},
        {"SIOCGIFTXQLEN", 0x8942}, {"SIOCSIFADDR", 0x8916}, {"SIOCSIFBRDADDR", 0x891A}, {"SIOCSIFDSTADDR", 0x8918},
        {"SIOCSIFFLAGS", 0x8914}, {"SIOCSIFHWADDR", 0x8924}, {"SIOCSIFMTU", 0x8922}, {"SIOCSIFNAME", 0x8923},
        {"SIOCSIFNETMASK", 0x891C}
};
static constexpr HeaderInt gated_enumerators[] = {
        {"__IFA_MAX", 0xC}, {"IFA_UNSPEC", 0}, {"IFA_ADDRESS", 1}, {"IFA_LOCAL", 2}, {"IFA_LABEL", 3},
        {"IFA_BROADCAST", 4}, {"IFA_ANYCAST", 5}, {"IFA_CACHEINFO", 6}, {"IFA_MULTICAST", 7}, {"IFA_FLAGS", 8},
        {"IFA_PROTO", 0xB}, {"IFA_RT_PRIORITY", 9}, {"IFA_TARGET_NETNSID", 0xA}, {"__IFLA_MAX", 0x43},
        {"IFLA_UNSPEC", 0}, {"IFLA_ADDRESS", 1}, {"IFLA_BROADCAST", 2}, {"IFLA_IFNAME", 3}, {"IFLA_MTU", 4},
        {"IFLA_LINK", 5}, {"IFLA_QDISC", 6}, {"IFLA_STATS", 7}, {"IFLA_COST", 8}, {"IFLA_PRIORITY", 9},
        {"IFLA_MASTER", 0xA}, {"IFLA_WIRELESS", 0xB}, {"IFLA_PROTINFO", 0xC}, {"IFLA_TXQLEN", 0xD}, {"IFLA_MAP", 0xE},
        {"IFLA_WEIGHT", 0xF}, {"IFLA_OPERSTATE", 0x10}, {"IFLA_LINKMODE", 0x11}, {"IFLA_LINKINFO", 0x12},
        {"IFLA_IFALIAS", 0x14}, {"IFLA_STATS64", 0x17}, {"IFLA_GROUP", 0x1B}, {"IFLA_PROMISCUITY", 0x1E},
        {"IFLA_CARRIER", 0x21}, {"IFLA_PAD", 0x2A}, {"IFLA_XDP", 0x2B}, {"IFLA_EVENT", 0x2C}, {"IFLA_ALLMULTI", 0x3D},
        {"IFLA_AF_SPEC", 0x1A}, {"IFLA_ALT_IFNAME", 0x35}, {"IFLA_CARRIER_CHANGES", 0x23},
        {"IFLA_CARRIER_DOWN_COUNT", 0x30}, {"IFLA_CARRIER_UP_COUNT", 0x2F}, {"IFLA_DEVLINK_PORT", 0x3E},
        {"IFLA_DPLL_PIN", 0x41}, {"IFLA_EXT_MASK", 0x1D}, {"IFLA_GRO_IPV4_MAX_SIZE", 0x40},
        {"IFLA_GRO_MAX_SIZE", 0x3A}, {"IFLA_GSO_IPV4_MAX_SIZE", 0x3F}, {"IFLA_GSO_MAX_SEGS", 0x28},
        {"IFLA_GSO_MAX_SIZE", 0x29}, {"IFLA_IF_NETNSID", 0x2E}, {"IFLA_LINK_NETNSID", 0x25}, {"IFLA_MAX_MTU", 0x33},
        {"IFLA_MIN_MTU", 0x32}, {"IFLA_NET_NS_PID", 0x13}, {"IFLA_NET_NS_FD", 0x1C}, {"IFLA_NEW_NETNSID", 0x2D},
        {"IFLA_NEW_IFINDEX", 0x31}, {"IFLA_NUM_VF", 0x15}, {"IFLA_NUM_RX_QUEUES", 0x20}, {"IFLA_NUM_TX_QUEUES", 0x1F},
        {"IFLA_PARENT_DEV_NAME", 0x38}, {"IFLA_PARENT_DEV_BUS_NAME", 0x39}, {"IFLA_PERM_ADDRESS", 0x36},
        {"IFLA_PHYS_PORT_ID", 0x22}, {"IFLA_PHYS_PORT_NAME", 0x26}, {"IFLA_PHYS_SWITCH_ID", 0x24},
        {"IFLA_PORT_SELF", 0x19}, {"IFLA_PROP_LIST", 0x34}, {"IFLA_PROTO_DOWN", 0x27},
        {"IFLA_PROTO_DOWN_REASON", 0x37}, {"IFLA_TARGET_NETNSID", 0x2E}, {"IFLA_TSO_MAX_SIZE", 0x3B},
        {"IFLA_TSO_MAX_SEGS", 0x3C}, {"IFLA_VF_PORTS", 0x18}, {"IFLA_VFINFO_LIST", 0x16}, {"IOCB_CMD_PREAD", 0},
        {"IOCB_CMD_PWRITE", 1}, {"IOCB_CMD_FSYNC", 2}, {"IOCB_CMD_FDSYNC", 3}, {"IOCB_CMD_POLL", 5},
        {"IOCB_CMD_NOOP", 6}, {"IOCB_CMD_PREADV", 7}, {"IOCB_CMD_PWRITEV", 8}, {"MPOL_DEFAULT", 0},
        {"MPOL_PREFERRED", 1}, {"MPOL_BIND", 2}, {"MPOL_INTERLEAVE", 3}, {"MPOL_LOCAL", 4}, {"__NDA_MAX", 0x12},
        {"NDA_UNSPEC", 0}, {"NDA_DST", 1}, {"NDA_LLADDR", 2}, {"NDA_CACHEINFO", 3}, {"NDA_PROBES", 4}, {"NDA_VLAN", 5},
        {"NDA_PORT", 6}, {"NDA_VNI", 7}, {"NDA_IFINDEX", 8}, {"NDA_MASTER", 9}, {"NDA_PROTOCOL", 0xC},
        {"NDA_FDB_EXT_ATTRS", 0xE}, {"NDA_FLAGS_EXT", 0xF}, {"NDA_LINK_NETNSID", 0xA}, {"NDA_NDM_FLAGS_MASK", 0x11},
        {"NDA_NDM_STATE_MASK", 0x10}, {"NDA_NH_ID", 0xD}, {"NDA_SRC_VNI", 0xB}, {"NETLINK_UNCONNECTED", 0},
        {"NETLINK_CONNECTED", 1}, {"NLMSGERR_ATTR_UNUSED", 0}, {"NLMSGERR_ATTR_MSG", 1}, {"NLMSGERR_ATTR_OFFS", 2},
        {"NLMSGERR_ATTR_COOKIE", 3}, {"NLMSGERR_ATTR_POLICY", 4}, {"P_ALL", 0}, {"P_PID", 1}, {"P_PGID", 2},
        {"P_PIDFD", 3}, {"__RTA_MAX", 0x1F}, {"RTA_UNSPEC", 0}, {"RTA_DST", 1}, {"RTA_SRC", 2}, {"RTA_IIF", 3},
        {"RTA_OIF", 4}, {"RTA_GATEWAY", 5}, {"RTA_PRIORITY", 6}, {"RTA_PREFSRC", 7}, {"RTA_METRICS", 8},
        {"RTA_MULTIPATH", 9}, {"RTA_PROTOINFO", 0xA}, {"RTA_FLOW", 0xB}, {"RTA_CACHEINFO", 0xC}, {"RTA_SESSION", 0xD},
        {"RTA_TABLE", 0xF}, {"RTA_MARK", 0x10}, {"RTA_VIA", 0x12}, {"RTA_NEWDST", 0x13}, {"RTA_PREF", 0x14},
        {"RTA_ENCAP", 0x16}, {"RTA_EXPIRES", 0x17}, {"RTA_PAD", 0x18}, {"RTA_UID", 0x19}, {"RTA_SPORT", 0x1C},
        {"RTA_DPORT", 0x1D}, {"RTA_ENCAP_TYPE", 0x15}, {"RTA_IP_PROTO", 0x1B}, {"RTA_MFC_STATS", 0x11},
        {"RTA_MP_ALGO", 0xE}, {"RTA_NH_ID", 0x1E}, {"RTA_TTL_PROPAGATE", 0x1A}, {"__RTN_MAX", 0xC}, {"RTN_UNSPEC", 0},
        {"RTN_UNICAST", 1}, {"RTN_LOCAL", 2}, {"RTN_BROADCAST", 3}, {"RTN_ANYCAST", 4}, {"RTN_MULTICAST", 5},
        {"RTN_BLACKHOLE", 6}, {"RTN_UNREACHABLE", 7}, {"RTN_PROHIBIT", 8}, {"RTN_THROW", 9}, {"RTN_NAT", 0xA},
        {"RTN_XRESOLVE", 0xB}, {"RT_SCOPE_UNIVERSE", 0}, {"RT_SCOPE_SITE", 0xC8}, {"RT_SCOPE_LINK", 0xFD},
        {"RT_SCOPE_HOST", 0xFE}, {"RT_SCOPE_NOWHERE", 0xFF}, {"RT_TABLE_UNSPEC", 0, 'u'},
        {"RT_TABLE_COMPAT", 0xFC, 'u'}, {"RT_TABLE_DEFAULT", 0xFD, 'u'}, {"RT_TABLE_MAIN", 0xFE, 'u'},
        {"RT_TABLE_LOCAL", 0xFF, 'u'}, {"RT_TABLE_MAX", 0xFFFFFFFF, 'u'}, {"TCP_ESTABLISHED", 1}, {"TCP_CLOSE", 7},
        {"TCP_LISTEN", 0xA}, {"TCP_CLOSING", 0xB}, {"TCP_CLOSE_WAIT", 8}, {"TCP_FIN_WAIT1", 4}, {"TCP_FIN_WAIT2", 5},
        {"TCP_LAST_ACK", 9}, {"TCP_SYN_SENT", 2}, {"TCP_SYN_RECV", 3}, {"TCP_TIME_WAIT", 6}
};
static const char* header_int_gate(const HeaderInt* c) {
#if defined(FTL_OS_LINUX)
    static const HeaderInt *af = find_header_int("AF_FILE"), *last = find_header_int("SIOCGSTAMPNS_OLD");
    if (c >= af && c <= last)
        return " arpa/inet.h ifaddrs.h linux/atmbr2684.h linux/gsmmux.h linux/icmp.h linux/if.h linux/if_arp.h"
               " linux/if_bonding.h linux/if_pppox.h linux/if_tunnel.h linux/ip6_tunnel.h linux/llc.h linux/mctp.h"
               " linux/mptcp.h linux/net.h linux/netdevice.h linux/netfilter_bridge.h linux/route.h linux/sockios.h"
               " linux/tipc.h linux/vm_sockets.h linux/wireless.h net/if.h net/if_arp.h net/if_ppp.h net/if_shaper.h"
               " net/route.h netdb.h netinet/ether.h netinet/icmp6.h netinet/if_ether.h netinet/igmp.h netinet/in.h"
               " netinet/ip.h netinet/ip6.h netinet/ip_icmp.h netinet/tcp.h protocols/routed.h protocols/talkd.h"
               " resolv.h sys/socket.h sys/socketvar.h ";
#endif
    if (c >= gated_enumerators && c < std::end(gated_enumerators)) return "";
    if (c < gated_header_ints || c >= std::end(gated_header_ints)) return nullptr;
    struct Gate {
        StringView prefix;
        const char* headers;
    };
    static constexpr const char* netlink
        = " linux/netlink.h linux/rtnetlink.h linux/genetlink.h linux/if_link.h linux/if_addr.h linux/neighbour.h ";
    static constexpr const char* input = " linux/input.h linux/uinput.h linux/joystick.h ";
    static constexpr Gate gates[] = {{"HID", " linux/hidraw.h "}, {"CAP_", " linux/capability.h sys/capability.h "},
        {"_LINUX_CAP", " linux/capability.h sys/capability.h "}, {"FIEMAP_", " linux/fiemap.h "},
        {"IOCB_", " linux/aio_abi.h "}, {"MPOL_", " linux/mempolicy.h numaif.h "},
        {"ALG_", " linux/if_alg.h "}, {"NT_", " elf.h link.h "}, {"TASKSTATS_", " linux/taskstats.h "}, {"TS_COMM", " linux/taskstats.h "},
        {"XATTR_", " sys/xattr.h linux/xattr.h "}, {"IFLA_", " linux/if_link.h linux/rtnetlink.h "},
        {"IFA_", " linux/if_addr.h linux/rtnetlink.h "}, {"NDA_", " linux/neighbour.h linux/rtnetlink.h "},
        {"NTF_", " linux/neighbour.h linux/rtnetlink.h "}, {"NUD_", " linux/neighbour.h linux/rtnetlink.h "},
        {"IFF_LOWER_UP", " linux/if.h "}, {"IFF_DORMANT", " linux/if.h "}, {"IFF_ECHO", " linux/if.h "},
        {"IFF_", " net/if.h linux/if.h "}, {"IFHWADDRLEN", " net/if.h linux/if.h "},
        {"SIOCETHTOOL", " linux/sockios.h "}, {"SIOC", " sys/ioctl.h linux/sockios.h linux/input.h linux/uinput.h "},
        {"RT", " linux/rtnetlink.h "}, {"NETLINK_", netlink}, {"NL", netlink}, {"MAX_LINKS", netlink}, {"EVIOC", input},
        {"EV_VERSION", input}, {"FF_", input}, {"ID_", input}, {"MT_TOOL_", input}};
    StringView n = c->n;
    for (const Gate& g : gates)
        if (n.starts_with(g.prefix)) return g.headers;
    return n.ends_with("_MAGIC") ? " linux/magic.h " : " linux/input.h linux/input-event-codes.h linux/uinput.h linux/joystick.h ";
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
#if FTLC_CUDA
        {"EDEADLOCK", 35}, {"ECHRNG", 44}, {"EL2NSYNC", 45}, {"EL3HLT", 46}, {"EL3RST", 47}, {"ELNRNG", 48},
        {"EUNATCH", 49}, {"ENOCSI", 50}, {"EL2HLT", 51}, {"EBADE", 52}, {"EBADR", 53}, {"EXFULL", 54}, {"ENOANO", 55},
        {"EBADRQC", 56}, {"EBADSLT", 57}, {"EBFONT", 59}, {"ENOPKG", 65}, {"EREMOTE", 66}, {"EADV", 68},
        {"ESRMNT", 69}, {"ECOMM", 70}, {"EDOTDOT", 73}, {"ENOTUNIQ", 76}, {"EBADFD", 77}, {"EREMCHG", 78},
        {"ELIBACC", 79}, {"ELIBBAD", 80}, {"ELIBSCN", 81}, {"ELIBMAX", 82}, {"ELIBEXEC", 83}, {"ERESTART", 85},
        {"ESTRPIPE", 86}, {"EUSERS", 87}, {"ETOOMANYREFS", 109}, {"EUCLEAN", 117}, {"ENOTNAM", 118}, {"ENAVAIL", 119},
        {"EISNAM", 120}, {"EREMOTEIO", 121}, {"EDQUOT", 122}, {"ENOMEDIUM", 123}, {"EMEDIUMTYPE", 124},
        {"ENOKEY", 126}, {"EKEYEXPIRED", 127}, {"EKEYREVOKED", 128}, {"EKEYREJECTED", 129}, {"ERFKILL", 132},
#endif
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
#if FTLC_CUDA
        {"MAP_NORESERVE", 0x4000}, {"MAP_HUGETLB", 0x40000}, {"MAP_LOCKED", 0x2000}, {"MAP_GROWSDOWN", 0x100},
        {"MAP_POPULATE", 0x8000}, {"MAP_NONBLOCK", 0x10000}, {"MAP_STACK", 0x20000}, {"MAP_FIXED_NOREPLACE", 0x100000},
#else
        {"MAP_NORESERVE", 0x4000}, {"MAP_HUGETLB", 0x40000}, {"MAP_LOCKED", 0x2000}, {"MAP_GROWSDOWN", 0x100}, {"MAP_POPULATE", 0x8000}, {"MAP_STACK", 0x20000}, {"MAP_FIXED_NOREPLACE", 0x100000},
#endif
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
#if defined(FTL_ARCH_A64)
        {"HWCAP_FP", 1LL << 0}, {"HWCAP_ASIMD", 1LL << 1}, {"HWCAP_EVTSTRM", 1LL << 2}, {"HWCAP_AES", 1LL << 3},
        {"HWCAP_PMULL", 1LL << 4}, {"HWCAP_SHA1", 1LL << 5}, {"HWCAP_SHA2", 1LL << 6}, {"HWCAP_CRC32", 1LL << 7},
        {"HWCAP_ATOMICS", 1LL << 8}, {"HWCAP_FPHP", 1LL << 9}, {"HWCAP_ASIMDHP", 1LL << 10},
        {"HWCAP_CPUID", 1LL << 11}, {"HWCAP_ASIMDRDM", 1LL << 12}, {"HWCAP_JSCVT", 1LL << 13},
        {"HWCAP_FCMA", 1LL << 14}, {"HWCAP_LRCPC", 1LL << 15}, {"HWCAP_DCPOP", 1LL << 16}, {"HWCAP_SHA3", 1LL << 17},
        {"HWCAP_SM3", 1LL << 18}, {"HWCAP_SM4", 1LL << 19}, {"HWCAP_ASIMDDP", 1LL << 20},
        {"HWCAP_SHA512", 1LL << 21}, {"HWCAP_SVE", 1LL << 22}, {"HWCAP_ASIMDFHM", 1LL << 23},
        {"HWCAP_DIT", 1LL << 24}, {"HWCAP_USCAT", 1LL << 25}, {"HWCAP_ILRCPC", 1LL << 26},
        {"HWCAP_FLAGM", 1LL << 27}, {"HWCAP_SSBS", 1LL << 28}, {"HWCAP_SB", 1LL << 29}, {"HWCAP_PACA", 1LL << 30},
        {"HWCAP_PACG", 1LL << 31}, {"HWCAP2_DCPODP", 1LL << 0}, {"HWCAP2_SVE2", 1LL << 1},
        {"HWCAP2_SVEAES", 1LL << 2}, {"HWCAP2_SVEPMULL", 1LL << 3}, {"HWCAP2_SVEBITPERM", 1LL << 4},
        {"HWCAP2_SVESHA3", 1LL << 5}, {"HWCAP2_SVESM4", 1LL << 6}, {"HWCAP2_FLAGM2", 1LL << 7},
        {"HWCAP2_FRINT", 1LL << 8}, {"HWCAP2_SVEI8MM", 1LL << 9}, {"HWCAP2_SVEF32MM", 1LL << 10},
        {"HWCAP2_SVEF64MM", 1LL << 11}, {"HWCAP2_SVEBF16", 1LL << 12}, {"HWCAP2_I8MM", 1LL << 13},
        {"HWCAP2_BF16", 1LL << 14}, {"HWCAP2_DGH", 1LL << 15}, {"HWCAP2_RNG", 1LL << 16}, {"HWCAP2_BTI", 1LL << 17},
        {"HWCAP2_MTE", 1LL << 18},
#endif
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
        {"S_IFCHR", 0020000}, {"S_IFBLK", 0060000}, {"S_IFSOCK", 0140000}, {"S_IRWXU", 0700}, {"S_IRUSR", 0400}, {"CLONE_IO", 0x80000000LL}, {"MS_RDONLY", 1}, {"MS_NOSUID", 2}, {"MS_NODEV", 4}, {"MS_NOEXEC", 8},
        {"MS_SYNCHRONOUS", 16}, {"MS_REMOUNT", 32}, {"MS_MANDLOCK", 64}, {"MS_DIRSYNC", 128}, {"MS_NOATIME", 1024}, {"MS_NODIRATIME", 2048},
        {"MS_BIND", 4096}, {"MS_MOVE", 8192}, {"MS_REC", 16384}, {"MS_SILENT", 32768}, {"MS_UNBINDABLE", 1 << 17}, {"MS_PRIVATE", 1 << 18},
        {"MS_SLAVE", 1 << 19}, {"MS_SHARED", 1 << 20}, {"MS_RELATIME", 1 << 21}, {"MS_STRICTATIME", 1 << 24}, {"MNT_FORCE", 1},
        {"MNT_DETACH", 2}, {"MNT_EXPIRE", 4}, {"UMOUNT_NOFOLLOW", 8},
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
#if defined(FTL_OS_LINUX) || defined(FTL_OS_MACOS)
        {"IPTOS_ECN_MASK", 0x03}, {"IPTOS_ECN_ECT1", 0x01}, {"IPTOS_ECN_ECT0", 0x02}, {"IPTOS_ECN_CE", 0x03},
        {"IPTOS_LOWDELAY", 0x10}, {"IPTOS_THROUGHPUT", 0x08}, {"IPTOS_RELIABILITY", 0x04}, {"IPTOS_MINCOST", 0x02},
        {"IPTOS_PREC_ROUTINE", 0x00}, {"IPTOS_PREC_PRIORITY", 0x20}, {"IPTOS_PREC_IMMEDIATE", 0x40},
        {"IPTOS_PREC_FLASH", 0x60}, {"IPTOS_PREC_FLASHOVERRIDE", 0x80}, {"IPTOS_PREC_CRITIC_ECP", 0xa0},
        {"IPTOS_PREC_INTERNETCONTROL", 0xc0}, {"IPTOS_PREC_NETCONTROL", 0xe0},
#endif
#if defined(FTL_OS_LINUX)
        {"IPTOS_ECN_NOT_ECT", 0x00}, {"IPTOS_LOWCOST", 0x02}, {"IPTOS_TOS_MASK", 0x1e}, {"IPTOS_PREC_MASK", 0xe0},
        {"IPTOS_CLASS_MASK", 0xe0}, {"IPTOS_CLASS_DEFAULT", 0x00}, {"IPTOS_CLASS_CS0", 0x00},
        {"IPTOS_CLASS_CS1", 0x20}, {"IPTOS_CLASS_CS2", 0x40}, {"IPTOS_CLASS_CS3", 0x60}, {"IPTOS_CLASS_CS4", 0x80},
        {"IPTOS_CLASS_CS5", 0xa0}, {"IPTOS_CLASS_CS6", 0xc0}, {"IPTOS_CLASS_CS7", 0xe0}, {"IPTOS_DSCP_MASK", 0xfc},
        {"IPTOS_DSCP_AF11", 0x28}, {"IPTOS_DSCP_AF12", 0x30}, {"IPTOS_DSCP_AF13", 0x38}, {"IPTOS_DSCP_AF21", 0x48},
        {"IPTOS_DSCP_AF22", 0x50}, {"IPTOS_DSCP_AF23", 0x58}, {"IPTOS_DSCP_AF31", 0x68}, {"IPTOS_DSCP_AF32", 0x70},
        {"IPTOS_DSCP_AF33", 0x78}, {"IPTOS_DSCP_AF41", 0x88}, {"IPTOS_DSCP_AF42", 0x90}, {"IPTOS_DSCP_AF43", 0x98},
        {"IPTOS_DSCP_EF", 0xb8}, {"IPTOS_DSCP_VA", 0xb0}, {"IPTOS_DSCP_LE", 0x04},
#endif
#if defined(FTL_OS_MACOS)
        {"IPTOS_ECN_NOTECT", 0x00}, {"IPTOS_CE", 0x01}, {"IPTOS_ECT", 0x02}, {"IPTOS_DSCP_SHIFT", 2},
#endif
#if defined(FTL_OS_LINUX) || defined(FTL_OS_MACOS)
        {"IP_UNBLOCK_SOURCE", 37}, {"IP_BLOCK_SOURCE", 38}, {"IP_ADD_SOURCE_MEMBERSHIP", 39},
        {"IP_DROP_SOURCE_MEMBERSHIP", 40}, {"MCAST_JOIN_GROUP", 42}, {"MCAST_BLOCK_SOURCE", 43},
        {"MCAST_UNBLOCK_SOURCE", 44}, {"MCAST_LEAVE_GROUP", 45}, {"MCAST_JOIN_SOURCE_GROUP", 46},
        {"MCAST_LEAVE_SOURCE_GROUP", 47},
#endif
        {"IP_PKTINFO", 8}, {"IP_RECVTOS", 13}, {"IP_TOS", 1}, {"IP_TTL", 2}, {"IP_MULTICAST_IF", 32}, {"IP_MULTICAST_TTL", 33},
        {"IP_MULTICAST_LOOP", 34}, {"IP_ADD_MEMBERSHIP", 35}, {"IP_DROP_MEMBERSHIP", 36}, {"TCP_NODELAY", 1},
#if !defined(FTL_OS_MACOS)
        {"TCP_CORK", 3},
#endif
        {"TCP_MAXSEG", 2}, {"TCP_KEEPIDLE", 4}, {"TCP_KEEPINTVL", 5}, {"TCP_KEEPCNT", 6},
        {"TCP_DEFER_ACCEPT", 9}, {"TCP_QUICKACK", 12}, {"TCP_USER_TIMEOUT", 18}, {"TCP_FASTOPEN", 23},
        {"TCP_NOTSENT_LOWAT", 25}, {"MSG_OOB", 1}, {"MSG_PEEK", 2}, {"MSG_DONTROUTE", 4}, {"MSG_TRUNC", 32},
        {"MSG_DONTWAIT", 64}, {"MSG_WAITALL", 256}, {"MSG_NOSIGNAL", 16384}, {"MSG_MORE", 32768},
        {"MSG_CMSG_CLOEXEC", 1073741824}, {"MSG_ZEROCOPY", 67108864}, {"SHUT_RD", 0}, {"SHUT_WR", 1}, {"SHUT_RDWR", 2},
        {"INET_ADDRSTRLEN", 16}, {"INET6_ADDRSTRLEN", 46}, {"AI_PASSIVE", 1}, {"AI_CANONNAME", 2},
        {"AI_NUMERICHOST", 4}, {"AI_V4MAPPED", 8}, {"AI_ALL", 16}, {"AI_ADDRCONFIG", 32}, {"AI_NUMERICSERV", 1024},
        {"HOST_NOT_FOUND", 1}, {"TRY_AGAIN", 2}, {"NO_RECOVERY", 3}, {"NO_DATA", 4}, {"NO_ADDRESS", 4},
#if FTLC_CUDA
        {"EAI_BADFLAGS", -1}, {"MSG_EOR", 128}, {"EAI_NONAME", -2}, {"EAI_AGAIN", -3}, {"EAI_FAIL", -4},
        {"EAI_FAMILY", -6}, {"EAI_SOCKTYPE", -7}, {"EAI_SERVICE", -8}, {"EAI_MEMORY", -10}, {"EAI_SYSTEM", -11},
        {"EPOLLIN", 1}, {"EPOLLPRI", 2}, {"EPOLLOUT", 4}, {"EPOLLERR", 8},
#else
        {"EAI_BADFLAGS", -1}, {"MSG_EOR", 128}, {"EAI_NONAME", -2}, {"EAI_AGAIN", -3}, {"EAI_FAIL", -4}, {"EAI_FAMILY", -6}, {"EAI_SOCKTYPE", -7},
        {"EAI_SERVICE", -8}, {"EAI_MEMORY", -10}, {"EPOLLIN", 1}, {"EPOLLPRI", 2}, {"EPOLLOUT", 4}, {"EPOLLERR", 8},
#endif
        {"EPOLLHUP", 16}, {"EPOLLRDNORM", 64}, {"EPOLLRDBAND", 128}, {"EPOLLWRNORM", 256}, {"EPOLLWRBAND", 512},
        {"EPOLLMSG", 1024}, {"EPOLLRDHUP", 8192}, {"EPOLLEXCLUSIVE", 268435456}, {"EPOLLWAKEUP", 536870912},
        {"EPOLLONESHOT", 1073741824}, {"EPOLL_CTL_ADD", 1}, {"EPOLL_CTL_DEL", 2}, {"EPOLL_CTL_MOD", 3},
        {"EPOLL_CLOEXEC", 524288}, {"EFD_SEMAPHORE", 1}, {"EFD_NONBLOCK", 2048}, {"EFD_CLOEXEC", 524288},
        {"SFD_NONBLOCK", 2048}, {"SFD_CLOEXEC", 524288}, {"TFD_NONBLOCK", 2048}, {"TFD_CLOEXEC", 524288},
        {"TFD_TIMER_ABSTIME", 1}, {"TFD_TIMER_CANCEL_ON_SET", 2}, {"FIONREAD", 21531}, {"FIONBIO", 21537}, {"TIOCOUTQ", 21521},
        {"SIOCINQ", 21531}, {"SIOCOUTQ", 21521}, {"EPOLLET", 0x80000000u, 'u'}, {"SA_NOCLDSTOP", 1},
        {"SA_NOCLDWAIT", 2},
#if defined(FTL_OS_LINUX)
        {"AF_FILE", 1}, {"AF_AX25", 3}, {"AF_IPX", 4}, {"AF_APPLETALK", 5}, {"AF_NETROM", 6}, {"AF_BRIDGE", 7},
        {"AF_ATMPVC", 8}, {"AF_X25", 9}, {"AF_ROSE", 11}, {"AF_DECnet", 12}, {"AF_NETBEUI", 13}, {"AF_SECURITY", 14},
        {"AF_KEY", 15}, {"AF_ROUTE", 16}, {"AF_ASH", 18}, {"AF_ECONET", 19}, {"AF_ATMSVC", 20}, {"AF_RDS", 21},
        {"AF_SNA", 22}, {"AF_IRDA", 23}, {"AF_PPPOX", 24}, {"AF_WANPIPE", 25}, {"AF_LLC", 26}, {"AF_IB", 27},
        {"AF_MPLS", 28}, {"AF_CAN", 29}, {"AF_TIPC", 30}, {"AF_BLUETOOTH", 31}, {"AF_IUCV", 32}, {"AF_RXRPC", 33},
        {"AF_ISDN", 34}, {"AF_PHONET", 35}, {"AF_IEEE802154", 36}, {"AF_CAIF", 37}, {"AF_ALG", 38}, {"AF_NFC", 39},
        {"AF_VSOCK", 40}, {"AF_KCM", 41}, {"AF_QIPCRTR", 42}, {"AF_SMC", 43}, {"AF_XDP", 44}, {"AF_MCTP", 45},
        {"AF_MAX", 46},
        {"PF_FILE", 1}, {"PF_AX25", 3}, {"PF_IPX", 4}, {"PF_APPLETALK", 5}, {"PF_NETROM", 6}, {"PF_BRIDGE", 7},
        {"PF_ATMPVC", 8}, {"PF_X25", 9}, {"PF_ROSE", 11}, {"PF_DECnet", 12}, {"PF_NETBEUI", 13}, {"PF_SECURITY", 14},
        {"PF_KEY", 15}, {"PF_ROUTE", 16}, {"PF_ASH", 18}, {"PF_ECONET", 19}, {"PF_ATMSVC", 20}, {"PF_RDS", 21},
        {"PF_SNA", 22}, {"PF_IRDA", 23}, {"PF_PPPOX", 24}, {"PF_WANPIPE", 25}, {"PF_LLC", 26}, {"PF_IB", 27},
        {"PF_MPLS", 28}, {"PF_CAN", 29}, {"PF_TIPC", 30}, {"PF_BLUETOOTH", 31}, {"PF_IUCV", 32}, {"PF_RXRPC", 33},
        {"PF_ISDN", 34}, {"PF_PHONET", 35}, {"PF_IEEE802154", 36}, {"PF_CAIF", 37}, {"PF_ALG", 38}, {"PF_NFC", 39},
        {"PF_VSOCK", 40}, {"PF_KCM", 41}, {"PF_QIPCRTR", 42}, {"PF_SMC", 43}, {"PF_XDP", 44}, {"PF_MCTP", 45},
        {"PF_MAX", 46},
        {"SOCK_RDM", 4}, {"SOCK_DCCP", 6}, {"SOCK_PACKET", 10},
        {"SOL_RAW", 255}, {"SOL_DECNET", 261}, {"SOL_X25", 262}, {"SOL_PACKET", 263}, {"SOL_ATM", 264},
        {"SOL_AAL", 265}, {"SOL_IRDA", 266}, {"SOL_NETBEUI", 267}, {"SOL_LLC", 268}, {"SOL_DCCP", 269},
        {"SOL_NETLINK", 270}, {"SOL_TIPC", 271}, {"SOL_RXRPC", 272}, {"SOL_PPPOL2TP", 273}, {"SOL_BLUETOOTH", 274},
        {"SOL_PNPIPE", 275}, {"SOL_RDS", 276}, {"SOL_IUCV", 277}, {"SOL_CAIF", 278}, {"SOL_ALG", 279}, {"SOL_NFC", 280},
        {"SOL_KCM", 281}, {"SOL_TLS", 282}, {"SOL_XDP", 283}, {"SOL_MPTCP", 284}, {"SOL_MCTP", 285}, {"SOL_SMC", 286},
        {"SO_NO_CHECK", 11}, {"SO_PRIORITY", 12}, {"SO_BSDCOMPAT", 14}, {"SO_PASSCRED", 16}, {"SO_RCVTIMEO_OLD", 20},
        {"SO_SNDTIMEO_OLD", 21}, {"SO_SECURITY_AUTHENTICATION", 22}, {"SO_SECURITY_ENCRYPTION_TRANSPORT", 23},
        {"SO_SECURITY_ENCRYPTION_NETWORK", 24}, {"SO_BINDTODEVICE", 25}, {"SO_ATTACH_FILTER", 26},
        {"SO_GET_FILTER", 26}, {"SO_DETACH_BPF", 27}, {"SO_DETACH_FILTER", 27}, {"SO_PEERNAME", 28},
        {"SO_TIMESTAMP", 29}, {"SO_TIMESTAMP_OLD", 29}, {"SO_ACCEPTCONN", 30}, {"SO_PEERSEC", 31},
        {"SO_SNDBUFFORCE", 32}, {"SO_RCVBUFFORCE", 33}, {"SO_PASSSEC", 34}, {"SO_TIMESTAMPNS", 35},
        {"SO_TIMESTAMPNS_OLD", 35}, {"SO_MARK", 36}, {"SO_TIMESTAMPING", 37}, {"SO_TIMESTAMPING_OLD", 37},
        {"SO_PROTOCOL", 38}, {"SO_DOMAIN", 39}, {"SO_RXQ_OVFL", 40}, {"SO_WIFI_STATUS", 41}, {"SO_PEEK_OFF", 42},
        {"SO_NOFCS", 43}, {"SO_LOCK_FILTER", 44}, {"SO_SELECT_ERR_QUEUE", 45}, {"SO_MAX_PACING_RATE", 47},
        {"SO_BPF_EXTENSIONS", 48}, {"SO_ATTACH_BPF", 50}, {"SO_ATTACH_REUSEPORT_CBPF", 51},
        {"SO_ATTACH_REUSEPORT_EBPF", 52}, {"SO_CNX_ADVICE", 53}, {"SO_MEMINFO", 55}, {"SO_INCOMING_NAPI_ID", 56},
        {"SO_COOKIE", 57}, {"SO_PEERGROUPS", 59}, {"SO_TXTIME", 61}, {"SO_BINDTOIFINDEX", 62}, {"SO_TIMESTAMP_NEW", 63},
        {"SO_TIMESTAMPNS_NEW", 64}, {"SO_TIMESTAMPING_NEW", 65}, {"SO_RCVTIMEO_NEW", 66}, {"SO_SNDTIMEO_NEW", 67},
        {"SO_DETACH_REUSEPORT_BPF", 68}, {"SO_PREFER_BUSY_POLL", 69}, {"SO_BUSY_POLL_BUDGET", 70},
        {"SO_NETNS_COOKIE", 71}, {"SO_BUF_LOCK", 72}, {"SO_RESERVE_MEM", 73}, {"SO_TXREHASH", 74}, {"SO_RCVMARK", 75},
        {"SO_PASSPIDFD", 76}, {"SO_PEERPIDFD", 77},
        {"SCM_SECURITY", 3}, {"SCM_PIDFD", 4}, {"SCM_TIMESTAMP", 29}, {"SCM_TIMESTAMPNS", 35}, {"SCM_TIMESTAMPING", 37},
        {"SCM_WIFI_STATUS", 41}, {"SCM_TIMESTAMPING_OPT_STATS", 54}, {"SCM_TIMESTAMPING_PKTINFO", 58},
        {"SCM_TXTIME", 61},
        {"MSG_TRYHARD", 0x4}, {"MSG_PROXY", 0x10}, {"MSG_FIN", 0x200}, {"MSG_SYN", 0x400}, {"MSG_CONFIRM", 0x800},
        {"MSG_RST", 0x1000}, {"MSG_ERRQUEUE", 0x2000}, {"MSG_WAITFORONE", 0x10000}, {"MSG_BATCH", 0x40000},
        {"MSG_FASTOPEN", 0x20000000},
        {"FIOSETOWN", 0x8901}, {"FIOGETOWN", 0x8903},
        {"SIOCSPGRP", 0x8902}, {"SIOCGPGRP", 0x8904}, {"SIOCATMARK", 0x8905}, {"SIOCGSTAMP_OLD", 0x8906},
        {"SIOCGSTAMPNS_OLD", 0x8907},
#endif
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
        {"RESOLVE_NO_XDEV", 0x01}, {"RESOLVE_NO_MAGICLINKS", 0x02}, {"RESOLVE_NO_SYMLINKS", 0x04},
        {"RESOLVE_BENEATH", 0x08}, {"RESOLVE_IN_ROOT", 0x10}, {"RESOLVE_CACHED", 0x20}, {"SYS_openat2", 437},
        {"__NR_openat2", 437},
        {"CLONE_CHILD_CLEARTID", 0x200000}, {"CLONE_CHILD_SETTID", 0x1000000}, {"CLONE_FILES", 0x400},
        {"CLONE_FS", 0x200}, {"CLONE_NEWCGROUP", 0x2000000}, {"CLONE_NEWIPC", 0x8000000}, {"CLONE_NEWNET", 0x40000000},
        {"CLONE_NEWNS", 0x20000}, {"CLONE_NEWPID", 0x20000000}, {"CLONE_NEWUSER", 0x10000000},
        {"CLONE_NEWUTS", 0x4000000}, {"CLONE_PARENT", 0x8000}, {"CLONE_PARENT_SETTID", 0x100000},
        {"CLONE_PTRACE", 0x2000}, {"CLONE_SETTLS", 0x80000}, {"CLONE_SIGHAND", 0x800}, {"CLONE_SYSVSEM", 0x40000},
        {"CLONE_THREAD", 0x10000}, {"CLONE_UNTRACED", 0x800000}, {"FUTEX_CMP_REQUEUE", 4}, {"FUTEX_LOCK_PI", 6},
        {"FUTEX_REQUEUE", 3}, {"FUTEX_TRYLOCK_PI", 8}, {"FUTEX_UNLOCK_PI", 7}, {"FUTEX_WAKE_OP", 5},
        {"FUTEX_FD", 2}, {"FUTEX_WAIT_REQUEUE_PI", 11}, {"FUTEX_CMP_REQUEUE_PI", 12}, {"FUTEX_LOCK_PI2", 13},
        {"FUTEX_CLOCK_REALTIME", 256}, {"FUTEX_CMD_MASK", -385}, {"FUTEX_REQUEUE_PRIVATE", 131},
        {"FUTEX_CMP_REQUEUE_PRIVATE", 132}, {"FUTEX_WAKE_OP_PRIVATE", 133}, {"FUTEX_LOCK_PI_PRIVATE", 134},
        {"FUTEX_UNLOCK_PI_PRIVATE", 135}, {"FUTEX_TRYLOCK_PI_PRIVATE", 136}, {"FUTEX_WAIT_REQUEUE_PI_PRIVATE", 139},
        {"FUTEX_CMP_REQUEUE_PI_PRIVATE", 140}, {"FUTEX_LOCK_PI2_PRIVATE", 141}, {"FUTEX_WAITERS", 0x80000000, 'u'},
        {"FUTEX_OWNER_DIED", 0x40000000}, {"FUTEX_TID_MASK", 0x3fffffff},
        {"POSIX_SPAWN_USEVFORK", 0x40}, {"SO_PASSCRED", 0x10}, {"ST_NOATIME", 0x400}, {"ST_NODEV", 4},
        {"ST_NODIRATIME", 0x800}, {"ST_NOEXEC", 8}, {"ST_RELATIME", 0x1000}, {"ST_SYNCHRONOUS", 0x10},
        {"TIMER_ABSTIME", 1},
#if defined(FTL_OS_LINUX)
        {"SPLICE_F_MOVE", 1}, {"SPLICE_F_NONBLOCK", 2}, {"SPLICE_F_MORE", 4}, {"SPLICE_F_GIFT", 8},
#endif
#if !defined(FTL_OS_WASI)
        {"CLOSE_RANGE_UNSHARE", 2}, {"CLOSE_RANGE_CLOEXEC", 4},
#endif
        {"EREMOTE", 66}, {"S_IREAD", 0400}, {"S_IWRITE", 0200}, {"S_IEXEC", 0100}, {"EAI_SYSTEM", -11},
        {"SI_TIMER", -2}, {"SI_MESGQ", -3}, {"SI_ASYNCIO", -4}, {"SI_SIGIO", -5}, {"SI_TKILL", -6},
        {"PR_TASK_PERF_EVENTS_DISABLE", 31}, {"PR_TASK_PERF_EVENTS_ENABLE", 32}, {"BUS_PCI", 0x01},
        {"BUS_ISAPNP", 0x02}, {"BUS_USB", 0x03}, {"BUS_HIL", 0x04}, {"BUS_BLUETOOTH", 0x05}, {"BUS_VIRTUAL", 0x06},
        {"BUS_ISA", 0x10}, {"BUS_I8042", 0x11}, {"BUS_XTKBD", 0x12}, {"BUS_RS232", 0x13}, {"BUS_GAMEPORT", 0x14},
        {"BUS_PARPORT", 0x15}, {"BUS_AMIGA", 0x16}, {"BUS_ADB", 0x17}, {"BUS_I2C", 0x18}, {"BUS_HOST", 0x19},
        {"BUS_GSC", 0x1A}, {"BUS_ATARI", 0x1B}, {"BUS_SPI", 0x1C}, {"BUS_RMI", 0x1D}, {"BUS_CEC", 0x1E},
        {"BUS_INTEL_ISHTP", 0x1F}, {"BUS_AMD_SFH", 0x20},
        {"ABDAY_1", 0x20000}, {"ABDAY_2", 0x20001}, {"ABDAY_3", 0x20002}, {"ABDAY_4", 0x20003}, {"ABDAY_5", 0x20004},
        {"ABDAY_6", 0x20005}, {"ABDAY_7", 0x20006}, {"DAY_1", 0x20007}, {"DAY_2", 0x20008}, {"DAY_3", 0x20009},
        {"DAY_4", 0x2000A}, {"DAY_5", 0x2000B}, {"DAY_6", 0x2000C}, {"DAY_7", 0x2000D}, {"ABMON_1", 0x2000E},
        {"ABMON_2", 0x2000F}, {"ABMON_3", 0x20010}, {"ABMON_4", 0x20011}, {"ABMON_5", 0x20012}, {"ABMON_6", 0x20013},
        {"ABMON_7", 0x20014}, {"ABMON_8", 0x20015}, {"ABMON_9", 0x20016}, {"ABMON_10", 0x20017},
        {"ABMON_11", 0x20018}, {"ABMON_12", 0x20019}, {"MON_1", 0x2001A}, {"MON_2", 0x2001B}, {"MON_3", 0x2001C},
        {"MON_4", 0x2001D}, {"MON_5", 0x2001E}, {"MON_6", 0x2001F}, {"MON_7", 0x20020}, {"MON_8", 0x20021},
        {"MON_9", 0x20022}, {"MON_10", 0x20023}, {"MON_11", 0x20024}, {"MON_12", 0x20025}, {"AM_STR", 0x20026},
        {"PM_STR", 0x20027}, {"D_T_FMT", 0x20028}, {"D_FMT", 0x20029}, {"T_FMT", 0x2002A}, {"T_FMT_AMPM", 0x2002B},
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
        {"_SC_GETPW_R_SIZE_MAX", 70}, {"_SC_SYMLOOP_MAX", 173}, {"_SC_THREAD_STACK_MIN", 75}, {"RE_DUP_MAX", 0x7fff}, {"WSTOPPED", 2},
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
#if FTLC_CUDA
#else
    if (x87_long_double && name[0] == 'L' && name.starts_with("LDBL_")) {
#endif
#if FTLC_CUDA
    const bool host_ldbl = x87_long_double || Cuda::device();
    if (host_ldbl && name[0] == 'L' && name.starts_with("LDBL_")) {
#endif
        static const HeaderInt ldbl[] = {{"LDBL_MANT_DIG", 64}, {"LDBL_MAX_EXP", 16384}, {"LDBL_MIN_EXP", -16381},
            {"LDBL_MAX_10_EXP", 4932}, {"LDBL_MIN_10_EXP", -4931}, {"LDBL_DECIMAL_DIG", 21}};
        for (const HeaderInt& c : ldbl)
            if (name == c.n) return &c;
    }
#if !FTLC_CUDA
    if (!x87_long_double && (name[0] == 'L' || name[0] == 'D')) {
#endif
#if FTLC_CUDA
    if (!host_ldbl && (name[0] == 'L' || name[0] == 'D')) {
#endif
        static const HeaderInt ldbl[] = {{"LDBL_MANT_DIG", 53}, {"LDBL_MAX_EXP", 1024}, {"LDBL_MIN_EXP", -1021},
            {"LDBL_MAX_10_EXP", 308}, {"LDBL_MIN_10_EXP", -307}, {"LDBL_DECIMAL_DIG", 17}, {"LDBL_DIG", 15},
            {"DECIMAL_DIG", 17}};
        for (const HeaderInt& c : ldbl)
            if (name == c.n) return &c;
    }
    constexpr usize common = sizeof header_ints / sizeof header_ints[0];
    constexpr usize arch = common + sizeof arch_header_ints / sizeof arch_header_ints[0];
    constexpr usize gated = arch + sizeof gated_header_ints / sizeof gated_header_ints[0];
    constexpr usize count = gated + sizeof gated_enumerators / sizeof gated_enumerators[0];
    static_assert(count < 65536);
    static constexpr auto entry = [](usize i) -> const HeaderInt& {
        return i < common ? header_ints[i]
            : i < arch    ? arch_header_ints[i - common]
            : i < gated   ? gated_header_ints[i - arch]
                          : gated_enumerators[i - gated];
    };
    static constexpr auto bucket = [](StringView s) {
        usize n = s.size();
        return (u8(s[0]) * 131 + u8(s[1]) * 31 + u8(s[2]) + n * 73 + u8(s[n - 1]) * 7 + u8(s[n - 2]) * 3) & 2047;
    };
    struct Index {
        u16 head[2048] = {}, next[count] = {};
    };
    static constexpr Index idx = [] {
        Index x;
        for (usize i = count; i-- > 0;) {
            usize b = bucket(StringView(entry(i).n));
            x.next[i] = x.head[b];
            x.head[b] = u16(i + 1);
        }
        return x;
    }();
    if (name.size() < 3) return nullptr;
    for (u16 i = idx.head[bucket(name)]; i; i = idx.next[i - 1])
        if (name == entry(i - 1).n) return &entry(i - 1);
    if (name.starts_with("__NR_")) return find_header_int(String("SYS_") + String(name.substr(5)));
    return nullptr;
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
static void header_gated_macros(I&& included, T&& text, F&& fn, N&& intm, bool uapi) {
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
                    "bit_AVX512BW (1 << 30)\nbit_AVX512VL (1u << 31)\nbit_LZCNT (1 << 5)\n"
                    "bit_PCLMULQDQ (1 << 1)\nbit_AVX512VBMI (1 << 1)\nbit_AVX512VBMI2 (1 << 6)\nbit_GFNI (1 << 8)\n"
                    "bit_VAES (1 << 9)\nbit_VPCLMULQDQ (1 << 10)\nbit_AVX512VNNI (1 << 11)\nbit_AVX512BITALG (1 << 12)\n"
                    "bit_AVX512VPOPCNTDQ (1 << 14)\nbit_LAHF_LM (1 << 0)\n");
    }
#endif
    if (included("endian.h"))
        fn("htobe16(x) __builtin_bswap16(x)\nbe16toh(x) __builtin_bswap16(x)\nhtole16(x) ((unsigned short)(x))\n"
           "le16toh(x) ((unsigned short)(x))\nhtobe32(x) __builtin_bswap32(x)\nbe32toh(x) __builtin_bswap32(x)\n"
           "htole32(x) ((unsigned int)(x))\nle32toh(x) ((unsigned int)(x))\nhtobe64(x) __builtin_bswap64(x)\n"
           "be64toh(x) __builtin_bswap64(x)\nhtole64(x) ((unsigned long)(x))\nle64toh(x) ((unsigned long)(x))\n");
    if (included("link.h")) fn("ElfW(t) Elf64_##t\n");
#if defined(FTL_OS_LINUX)
    if (included("netinet/ip.h") || included("netinet/ip_icmp.h"))
        fn("IPTOS_ECN(x) ((x) & IPTOS_ECN_MASK)\nIPTOS_DSCP(x) ((x) & IPTOS_DSCP_MASK)\n"
           "IPTOS_CLASS(x) ((x) & IPTOS_CLASS_MASK)\nIPTOS_PREC(x) IPTOS_CLASS(x)\n"
           "IPTOS_TOS(x) ((x) & IPTOS_TOS_MASK)\n");
#endif
    if (included("unistd.h")) {
        intm("_POSIX_TIMERS", 200809);
        if constexpr (target_os_macos) text("_POSIX_THREAD_ATTR_STACKSIZE 200112L\n");
        text("_POSIX_VERSION 200809L\n_POSIX_THREADS 200809L\n_POSIX_MONOTONIC_CLOCK 0\n_XOPEN_VERSION 700\n");
#if FTLC_CUDA
        if (target_os_linux)
            text("_POSIX_MAPPED_FILES 200809L\n_POSIX_MEMORY_PROTECTION 200809L\n_POSIX_MEMLOCK_RANGE 200809L\n"
                 "_POSIX_ADVISORY_INFO 200809L\n_POSIX_FSYNC 200809L\n_POSIX_SYNCHRONIZED_IO 200809L\n"
                 "_POSIX_SEMAPHORES 200809L\n_POSIX_SHARED_MEMORY_OBJECTS 200809L\n_POSIX_SPAWN 200809L\n"
                 "_POSIX_REGEXP 200809L\n_POSIX_TIMEOUTS 200809L\n"
                 "_POSIX_BARRIERS 200809L\n_POSIX_SPIN_LOCKS 200809L\n_POSIX_READER_WRITER_LOCKS 200809L\n"
                 "_POSIX_CLOCK_SELECTION 200809L\n_POSIX_THREAD_SAFE_FUNCTIONS 200809L\n"
                 "_POSIX_PRIORITY_SCHEDULING 200809L\n");
#endif
    }
    if (included("limits.h") || included("climits"))
        intm("_POSIX_ARG_MAX", 4096), intm("_POSIX_PIPE_BUF", 512), intm("PIPE_BUF", target_os_macos ? 512 : 4096);
#if FTLC_CUDA
    if (included("stdio.h") || included("cstdio")) text("P_tmpdir \"/tmp\"\n");
#endif
#if defined(FTL_OS_LINUX)
    if (included("malloc.h"))
        text("M_MXFAST 1\nM_NLBLKS 2\nM_GRAIN 3\nM_KEEP 4\nM_TRIM_THRESHOLD -1\nM_TOP_PAD -2\nM_MMAP_THRESHOLD -3\n"
             "M_MMAP_MAX -4\nM_CHECK_ACTION -5\nM_PERTURB -6\nM_ARENA_TEST -7\nM_ARENA_MAX -8\n");
#endif
    if (included("sysexits.h"))
        text("EX_OK 0\nEX__BASE 64\nEX_USAGE 64\nEX_DATAERR 65\nEX_NOINPUT 66\nEX_NOUSER 67\nEX_NOHOST 68\n"
             "EX_UNAVAILABLE 69\nEX_SOFTWARE 70\nEX_OSERR 71\nEX_OSFILE 72\nEX_CANTCREAT 73\nEX_IOERR 74\n"
             "EX_TEMPFAIL 75\nEX_PROTOCOL 76\nEX_NOPERM 77\nEX_CONFIG 78\nEX__MAX 78\n");
    if (included("sys/param.h")) intm("NOFILE", 256), intm("MAXHOSTNAMELEN", target_os_macos ? 256 : 64);
    if (included("sys/stat.h")) intm("ACCESSPERMS", 0777), intm("ALLPERMS", 07777), intm("DEFFILEMODE", 0666);
    if (included("dirent.h")) fn("IFTODT(mode) (((mode) & 0170000) >> 12)\nDTTOIF(dirtype) ((dirtype) << 12)\n");
#if FTLC_CUDA
    if (included("sys/un.h"))
        fn("SUN_LEN(p) (__builtin_offsetof(struct sockaddr_un, sun_path) + __builtin_strlen((p)->sun_path))\n");
#endif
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
    if (uapi && included("linux/version.h")) {
        fn("KERNEL_VERSION(a, b, c) (((a) << 16) + ((b) << 8) + ((c) > 255 ? 255 : (c)))\n");
        intm("LINUX_VERSION_CODE", 395276);
        intm("LINUX_VERSION_MAJOR", 6);
        intm("LINUX_VERSION_PATCHLEVEL", 8);
        intm("LINUX_VERSION_SUBLEVEL", 12);
    }
    if (uapi && included("linux/landlock.h"))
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
    bool joystick = uapi && included("linux/joystick.h"), input = joystick || (uapi && included("linux/input.h")),
         hidraw = uapi && included("linux/hidraw.h");
    if (included("sys/ioctl.h") || input || hidraw || (uapi && included("linux/ioctl.h"))) {
        text("_IOC_NONE 0U\n_IOC_WRITE 1U\n_IOC_READ 2U\n_IOC_NRBITS 8\n_IOC_TYPEBITS 8\n_IOC_SIZEBITS 14\n"
             "_IOC_DIRBITS 2\n_IOC_NRSHIFT 0\n_IOC_TYPESHIFT 8\n_IOC_SIZESHIFT 16\n_IOC_DIRSHIFT 30\n");
        fn("_IOC(d, t, n, s) (((d) << 30) | ((t) << 8) | ((n) << 0) | ((s) << 16))\n_IO(t, n) _IOC(0U, (t), (n), 0)\n"
           "_IOR(t, n, s) _IOC(2U, (t), (n), sizeof(s))\n_IOW(t, n, s) _IOC(1U, (t), (n), sizeof(s))\n"
           "_IOWR(t, n, s) _IOC(3U, (t), (n), sizeof(s))\n_IOC_DIR(r) (((r) >> 30) & 3)\n"
           "_IOC_TYPE(r) (((r) >> 8) & 0xFF)\n_IOC_NR(r) (((r) >> 0) & 0xFF)\n_IOC_SIZE(r) (((r) >> 16) & 0x3FFF)\n");
    }
    if (input)
        fn("EVIOCGNAME(len) _IOC(_IOC_READ, 'E', 0x06, len)\nEVIOCGPHYS(len) _IOC(_IOC_READ, 'E', 0x07, len)\n"
           "EVIOCGUNIQ(len) _IOC(_IOC_READ, 'E', 0x08, len)\nEVIOCGPROP(len) _IOC(_IOC_READ, 'E', 0x09, len)\n"
           "EVIOCGMTSLOTS(len) _IOC(_IOC_READ, 'E', 0x0a, len)\nEVIOCGKEY(len) _IOC(_IOC_READ, 'E', 0x18, len)\n"
           "EVIOCGLED(len) _IOC(_IOC_READ, 'E', 0x19, len)\nEVIOCGSND(len) _IOC(_IOC_READ, 'E', 0x1a, len)\n"
           "EVIOCGSW(len) _IOC(_IOC_READ, 'E', 0x1b, len)\nEVIOCGBIT(ev, len) _IOC(_IOC_READ, 'E', 0x20 + (ev), len)\n"
           "EVIOCGABS(abs) _IOR('E', 0x40 + (abs), struct input_absinfo)\n"
           "EVIOCSABS(abs) _IOW('E', 0xc0 + (abs), struct input_absinfo)\n");
    if (joystick) {
        text("JS_VERSION 0x020100\nJS_EVENT_BUTTON 0x01\nJS_EVENT_AXIS 0x02\nJS_EVENT_INIT 0x80\nJS_CORR_NONE 0x00\n"
             "JS_CORR_BROKEN 0x01\nJSIOCGVERSION _IOR('j', 0x01, __u32)\nJSIOCGAXES _IOR('j', 0x11, __u8)\n"
             "JSIOCGBUTTONS _IOR('j', 0x12, __u8)\nJSIOCSCORR _IOW('j', 0x21, struct js_corr)\n"
             "JSIOCGCORR _IOR('j', 0x22, struct js_corr)\nJSIOCSAXMAP _IOW('j', 0x31, __u8[ABS_CNT])\n"
             "JSIOCGAXMAP _IOR('j', 0x32, __u8[ABS_CNT])\nJSIOCSBTNMAP _IOW('j', 0x33, __u16[KEY_MAX - BTN_MISC + 1])\n"
             "JSIOCGBTNMAP _IOR('j', 0x34, __u16[KEY_MAX - BTN_MISC + 1])\n");
        fn("JSIOCGNAME(len) _IOC(_IOC_READ, 'j', 0x13, len)\n");
    }
    if (hidraw)
        fn("HIDIOCGRAWNAME(len) _IOC(_IOC_READ, 'H', 0x04, len)\nHIDIOCGRAWPHYS(len) _IOC(_IOC_READ, 'H', 0x05, len)\n"
           "HIDIOCSFEATURE(len) _IOC(_IOC_WRITE | _IOC_READ, 'H', 0x06, len)\n"
           "HIDIOCGFEATURE(len) _IOC(_IOC_WRITE | _IOC_READ, 'H', 0x07, len)\n"
           "HIDIOCGRAWUNIQ(len) _IOC(_IOC_READ, 'H', 0x08, len)\n"
           "HIDIOCSINPUT(len) _IOC(_IOC_WRITE | _IOC_READ, 'H', 0x09, len)\n"
           "HIDIOCGINPUT(len) _IOC(_IOC_WRITE | _IOC_READ, 'H', 0x0A, len)\n"
           "HIDIOCSOUTPUT(len) _IOC(_IOC_WRITE | _IOC_READ, 'H', 0x0B, len)\n"
           "HIDIOCGOUTPUT(len) _IOC(_IOC_WRITE | _IOC_READ, 'H', 0x0C, len)\n");
    bool rtnetlink = uapi && included("linux/rtnetlink.h"), if_link = uapi && included("linux/if_link.h"),
         if_addr = uapi && included("linux/if_addr.h");
    if (rtnetlink || if_link || if_addr || (uapi && (included("linux/netlink.h") || included("linux/neighbour.h")
        || included("linux/genetlink.h"))))
        fn("NLMSG_ALIGN(len) (((len) + NLMSG_ALIGNTO - 1) & ~(NLMSG_ALIGNTO - 1))\n"
           "NLMSG_LENGTH(len) ((len) + NLMSG_HDRLEN)\nNLMSG_SPACE(len) NLMSG_ALIGN(NLMSG_LENGTH(len))\n"
           "NLMSG_DATA(nlh) ((void*)(((char*)nlh) + NLMSG_HDRLEN))\n"
           "NLMSG_NEXT(nlh, len) ((len) -= NLMSG_ALIGN((nlh)->nlmsg_len), "
           "(struct nlmsghdr*)(((char*)(nlh)) + NLMSG_ALIGN((nlh)->nlmsg_len)))\n"
           "NLMSG_OK(nlh, len) ((len) >= NLMSG_HDRLEN && (nlh)->nlmsg_len >= NLMSG_HDRLEN "
           "&& (nlh)->nlmsg_len <= (len))\n"
           "NLMSG_PAYLOAD(nlh, len) ((nlh)->nlmsg_len - NLMSG_SPACE((len)))\n"
           "NLA_ALIGN(len) (((len) + NLA_ALIGNTO - 1) & ~(NLA_ALIGNTO - 1))\n");
    if (rtnetlink)
        fn("RTA_ALIGN(len) (((len) + RTA_ALIGNTO - 1) & ~(RTA_ALIGNTO - 1))\n"
           "RTA_OK(rta, len) ((len) >= (int)RTA_LENGTH(0) && (rta)->rta_len >= RTA_LENGTH(0) "
           "&& (rta)->rta_len <= (len))\n"
           "RTA_NEXT(rta, attrlen) ((attrlen) -= RTA_ALIGN((rta)->rta_len), "
           "(struct rtattr*)(((char*)(rta)) + RTA_ALIGN((rta)->rta_len)))\n"
           "RTA_LENGTH(len) (RTA_ALIGN(sizeof(struct rtattr)) + (len))\nRTA_SPACE(len) RTA_ALIGN(RTA_LENGTH(len))\n"
           "RTA_DATA(rta) ((void*)(((char*)(rta)) + RTA_LENGTH(0)))\n"
           "RTA_PAYLOAD(rta) ((int)((rta)->rta_len) - RTA_LENGTH(0))\nRTM_FAM(cmd) (((cmd) - RTM_BASE) >> 2)\n"
           "RTM_RTA(r) ((struct rtattr*)(((char*)(r)) + NLMSG_ALIGN(sizeof(struct rtmsg))))\n"
           "RTM_PAYLOAD(n) NLMSG_PAYLOAD(n, sizeof(struct rtmsg))\n"
           "RTNH_ALIGN(len) (((len) + RTNH_ALIGNTO - 1) & ~(RTNH_ALIGNTO - 1))\n"
           "RTNH_OK(rtnh, len) ((rtnh)->rtnh_len >= RTNH_LENGTH(0) && ((int)(rtnh)->rtnh_len) <= (len))\n"
           "RTNH_NEXT(rtnh) ((struct rtnexthop*)(((char*)(rtnh)) + RTNH_ALIGN((rtnh)->rtnh_len)))\n"
           "RTNH_LENGTH(len) (RTNH_ALIGN(sizeof(struct rtnexthop)) + (len))\n"
           "RTNH_SPACE(len) RTNH_ALIGN(RTNH_LENGTH(len))\n"
           "RTNH_DATA(rtnh) ((struct rtattr*)(((char*)(rtnh)) + RTNH_LENGTH(0)))\n"
           "TCA_RTA(r) ((struct rtattr*)(((char*)(r)) + NLMSG_ALIGN(sizeof(struct tcmsg))))\n"
           "TCA_PAYLOAD(n) NLMSG_PAYLOAD(n, sizeof(struct tcmsg))\n");
    if (rtnetlink || if_link)
        fn("IFLA_RTA(r) ((struct rtattr*)(((char*)(r)) + NLMSG_ALIGN(sizeof(struct ifinfomsg))))\n"
           "IFLA_PAYLOAD(n) NLMSG_PAYLOAD(n, sizeof(struct ifinfomsg))\n");
    if (rtnetlink || if_addr)
        fn("IFA_RTA(r) ((struct rtattr*)(((char*)(r)) + NLMSG_ALIGN(sizeof(struct ifaddrmsg))))\n"
           "IFA_PAYLOAD(n) NLMSG_PAYLOAD(n, sizeof(struct ifaddrmsg))\n");
    if ((uapi && included("linux/capability.h")) || included("sys/capability.h"))
        fn("CAP_TO_INDEX(x) ((x) >> 5)\nCAP_TO_MASK(x) (1U << ((x) & 31))\n"
           "cap_valid(x) ((x) >= 0 && (x) <= CAP_LAST_CAP)\n");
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
        text("st_atimespec st_atim\nst_mtimespec st_mtim\nst_ctimespec st_ctim\nst_birthtime st_birthtimespec.tv_sec\n");
    if (included("fcntl.h"))
        text("F_RDADVISE 44\nF_RDAHEAD 45\nF_NOCACHE 48\nF_GETPATH 50\nF_FULLFSYNC 51\n");
    if (included("mach/mach_time.h") || included("mach/mach.h") || included("mach/mach_init.h") || included("mach/task.h") || included("mach/vm_map.h")
        || included("mach/semaphore.h") || included("mach/mach_error.h") || included("mach/vm_statistics.h")
        || included("mach/thread_act.h") || included("mach/thread_policy.h"))
        text("KERN_SUCCESS 0\nKERN_INVALID_ARGUMENT 4\nKERN_FAILURE 5\nKERN_ABORTED 14\nKERN_OPERATION_TIMED_OUT 49\n"
             "THREAD_AFFINITY_POLICY 4\nTHREAD_AFFINITY_POLICY_COUNT 1\n"
             "SYNC_POLICY_FIFO 0\nMACH_PORT_NULL 0\nTASK_NULL 0\nMACH_TASK_BASIC_INFO 20\nMACH_TASK_BASIC_INFO_COUNT 12\n"
             "TASK_BASIC_INFO 18\nTASK_BASIC_INFO_64 18\nTASK_BASIC_INFO_COUNT 10\n"),
            fn("VM_MAKE_TAG(tag) ((tag) << 24)\n"),
        text("VM_FLAGS_FIXED 0\nVM_FLAGS_ANYWHERE 1\nHOST_VM_INFO64 4\nvm_page_size ((vm_size_t)16384)\n"
             "HOST_VM_INFO64_COUNT ((mach_msg_type_number_t)(sizeof(vm_statistics64_data_t) / sizeof(integer_t)))\n");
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
             "NOTE_RENAME 0x20\nNOTE_REVOKE 0x40\nNOTE_EXIT 0x80000000\nNOTE_FORK 0x40000000\nNOTE_EXEC 0x20000000\nNOTE_EXITSTATUS 0x4000000\n"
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
                            [&](StringView t) { lines(t, "("); }, [&](const char* m, i64) { s.insert(m); }, true);
        for (const char* m : {"and", "and_eq", "bitand", "bitor", "compl", "not", "not_eq", "or", "or_eq", "xor",
                              "xor_eq", "h_addr", "IN6ADDR_ANY_INIT", "IN6ADDR_LOOPBACK_INIT", "noreturn", "_Atomic",
                              "__bool_true_false_are_defined"})
            s.insert(m);
        return s;
    }();
    return n.starts_with("atomic_") || names.contains(String(n));
}
bool pp_library_defined_name(StringView n) {
    //@names-reported
    static constexpr StringView starts[] = {"M_", "PRI", "SCN", "_mm", "_MM_", "_CMP_", "_SIDD_", "_cvt", "__ftl_", "__FTL_",
                                            "pthread_cleanup_", "alloca", "_setjmp", "_longjmp"};
    //@end
    return any_of(starts, [&](StringView p) { return n.starts_with(p); });
}

bool pp_header_name(StringView n) {
    if (n.size() < 3 || !((n[0] >= 'A' && n[0] <= 'Z') || n[0] == '_')) return false;
    //@names-reported
    static const StringView names =
        " NULL HUGE_VAL HUGE_VALF HUGE_VALL INFINITY NAN DBL_MAX DBL_MIN DBL_EPSILON DBL_TRUE_MIN DBL_NORM_MAX"
        " FLT_MAX FLT_MIN FLT_EPSILON FLT_TRUE_MIN FLT_NORM_MAX LDBL_MAX LDBL_MIN LDBL_EPSILON LDBL_TRUE_MIN"
        " LDBL_NORM_MAX DBL_SNAN FLT_SNAN ONCE_FLAG_INIT ATOMIC_FLAG_INIT MB_CUR_MAX SIG_DFL SIG_IGN SIG_ERR"
        " FE_DFL_ENV PTHREAD_CANCELED ";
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
    bool empty() const { return n == 0; }
    const Token* begin() const { return p; }
    const Token* end() const { return p + n; }
};
struct TokenList : TokenSpan {
    using TokenSpan::TokenSpan;
};
struct MacroArgs {
    Vec<TokenList> v;
    Vec<Token> own, tail;
    Vec<Vec<Token>> pre;
    void clear() { v.clear(), own.clear(); }
    void add(const Token* p, usize n) { v.push_back(TokenList(p, n)); }
    void resize(usize k) {
        while (v.size() < k) add(nullptr, 0);
        while (v.size() > k) v.pop_back();
    }
    usize size() const { return v.size(); }
    bool empty() const { return v.empty(); }
    TokenList& operator[](usize k) { return v[k]; }
    TokenList& back() { return v.back(); }
};

#ifdef __SSE2__
struct TokenPlace {
    __m128i at, keep = _mm_set_epi32(-1, 0, 0, int(0xff00ffff));
    explicit TokenPlace(const Token& t) : at(_mm_set_epi32(0, int(t.col), int(t.line), 0)) {}
    void put(Token* d, const Token& t) const {
        __m128i x = _mm_loadu_si128(reinterpret_cast<const __m128i*>(&t));
        _mm_storeu_si128(reinterpret_cast<__m128i*>(d), _mm_or_si128(_mm_and_si128(x, keep), at));
        d->ival = t.ival;
    }
};
inline void put_token(Token* d, const Token& t) {
    _mm_storeu_si128(reinterpret_cast<__m128i*>(d), _mm_loadu_si128(reinterpret_cast<const __m128i*>(&t)));
    d->ival = t.ival;
}
inline void put_token(Token* d, const Token& t, bool space) {
    __m128i x = _mm_loadu_si128(reinterpret_cast<const __m128i*>(&t));
    x = _mm_andnot_si128(_mm_cvtsi32_si128(int(0xff000000)), x);
    _mm_storeu_si128(reinterpret_cast<__m128i*>(d), _mm_or_si128(x, _mm_cvtsi32_si128(int(u32(space) << 24))));
    d->ival = t.ival;
}
#else
struct TokenPlace {
    u32 line, col;
    explicit TokenPlace(const Token& t) : line(t.line), col(t.col) {}
    void put(Token* d, const Token& t) const {
        *d = t;
        d->line = line, d->col = col, d->line_start = false;
    }
};
inline void put_token(Token* d, const Token& t) { *d = t; }
inline void put_token(Token* d, const Token& t, bool space) {
    *d = t;
    d->space = space;
}
#endif
inline void append_tokens(Vec<Token>& v, const Token* p, usize n, bool lead) {
    if (n > 12) {
        usize first = v.size();
        v.insert(v.end(), p, p + n);
        if (lead) v[first].space = true;
        return;
    }
    put_token(&v.emplace_back(), *p, lead || p->space);
    for (const Token* e = p + n; ++p < e;) put_token(&v.emplace_back(), *p);
}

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
#if FTLC_CUDA
            if (t.suffix & 1) {
                static const u32 std_sym = interner().intern("std");
                if (t.sym == std_sym) return "::std";
            }
#endif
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

constexpr bool is_keyword(Tok k) { return k >= Tok::KwInt && k <= Tok::KwNoexcept; }

static const String& version_macros() {
    static const String text = [] {
        String v = ftlc_public_version, t = "__VERSION__ \"ftlc " + v + "\"\n";
        usize a = v.find('.'), b = v.find('.', a + 1), e = v.find_first_not_of("0123456789", b + 1);
        t += "__FTLC_MAJOR__ " + v.substr(0, a) + "\n__FTLC_MINOR__ " + v.substr(a + 1, b - a - 1) + "\n";
        return t + "__FTLC_PATCHLEVEL__ " + v.substr(b + 1, e == String::npos ? e : e - b - 1) + "\n";
    }();
    return text;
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
        a.clear();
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
    u32 sym_va_args, sym_va_opt, sym_line, sym_file, sym_defined;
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
    const Vec<LineMapEntry>* line_map() const { return trial ? &program_files->map : lex_options.line_map; }
    i64 logical_line(u32 line) const {
        const LineMapEntry* e = line_map_find(line_map(), line);
        return e ? i64(line) - e->first + e->orig_line : line;
    }
    StringView map_file(u32 line) const {
        const LineMapEntry* e = line_map_find(line_map(), line);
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
        const LineMapEntry* e = line_map_find(line_map(), t.line);
        return e == line_map_find(line_map(), expansion_line) ? t.line : expansion_line;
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
        sym_va_opt = interner().intern("__VA_OPT__");
        sym_line = interner().intern("__LINE__");
        sym_file = interner().intern("__FILE__");
        sym_defined = interner().intern("defined");
        kw_marker = interner().intern("keyword macros");
        if (!t) {
            if (!macros.predefined) predefine_core();
            predefine_flags();
            if (!lx.deferred_macros.empty() && !in.empty()) {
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
        static const u32 eval = static_name("FLT_EVAL_METHOD");
        if (sym == eval && !lex_options.cxx && !std::ranges::contains(lx.includes, "float.h")) return nullptr;
        const HeaderInt* c = pp_limit(sym);
        if (!c) return c;
        if (const char* headers = header_int_gate(c))
            return any_of(lx.includes, [&](const String& h) { return listed_word(headers, h); }) ? c : nullptr;
        auto any_included = [&](InitList<StringView> hs) {
            return any_of(hs, [&](StringView h) { return std::ranges::contains(lx.includes, h); });
        };
        StringView n = c->n;
        if (n.starts_with("LOG_")) return any_included({"syslog.h", "sys/syslog.h"}) ? c : nullptr;
        if (n.starts_with("IPTOS_")) return any_included({"netinet/ip.h", "netinet/ip_icmp.h"}) ? c : nullptr;
        if (n.starts_with("MCAST_") || (n.starts_with("IP_") && n.contains("_SOURCE")))
            return any_included({"netinet/in.h", "arpa/inet.h", "net/route.h", "netdb.h", "netinet/icmp6.h",
                       "netinet/igmp.h", "netinet/ip.h", "netinet/ip6.h", "netinet/ip_icmp.h", "resolv.h"})
                ? c
                : nullptr;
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
                "__STDCPP_FLOAT128_T__", "__STDCPP_BFLOAT16_T__", "__STDCPP_THREADS__", "__cpp_exceptions", "__VERSION__", "__FTLC_MAJOR__", "__FTLC_MINOR__", "__FTLC_PATCHLEVEL__", "__OPTIMIZE__", "__OPTIMIZE_SIZE__",
                "__ATOMIC_RELAXED", "__ATOMIC_CONSUME", "__ATOMIC_ACQUIRE", "__ATOMIC_RELEASE", "__ATOMIC_ACQ_REL",
                "__ATOMIC_SEQ_CST", "__STDC_ENDIAN_LITTLE__", "__STDC_ENDIAN_BIG__", "__STDC_ENDIAN_NATIVE__", "__cpp_lib_string_udls"};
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
        static const u32 want = static_name("_GNU_SOURCE");
        if (name == want) c_strerror_r();
    }
    void c_strerror_r() {
        static const u32 gnu = interner().intern("_GNU_SOURCE");
        if (lex_options.cxx) return;
        if (macros.contains(gnu) && std::ranges::contains(lx.includes, "string.h"))
            text_macros("strerror_r __ftl_strerror_gnu\n", true);
        else if (unit_langs && lib_cxx)
            text_macros("strerror_r __ftl_strerror_xsi\n", true);
    }
    void floatn_limits(u32 name) {
        static const u32 want = static_name("__STDC_WANT_IEC_60559_TYPES_EXT__");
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
                if (note) unit_change(t.sym);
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
            for (auto [n, v] : InitList<Pair<const char*, i64>>{{"__cpp_constexpr", 202211},
                    {"__cpp_decltype", 200707}, {"__cpp_lambdas", 200907}, {"__cpp_rvalue_references", 200610},
                    {"__cpp_variadic_templates", 200704}, {"__cpp_user_defined_literals", 200809},
                    {"__cpp_alias_templates", 200704}, {"__cpp_delegating_constructors", 200604},
                    {"__cpp_inheriting_constructors", 201511}, {"__cpp_raw_strings", 200710},
                    {"__cpp_unicode_literals", 200710}, {"__cpp_initializer_lists", 200806},
                    {"__cpp_static_assert", 201411}, {"__cpp_generic_lambdas", 201707},
                    {"__cpp_variable_templates", 201304}, {"__cpp_return_type_deduction", 201304},
                    {"__cpp_aggregate_bases", 201603}, {"__cpp_if_constexpr", 201606},
                    {"__cpp_binary_literals", 201304}, {"__cpp_init_captures", 201803},
                    {"__cpp_decltype_auto", 201304}, {"__cpp_aggregate_nsdmi", 201304},
                    {"__cpp_structured_bindings", 201606}, {"__cpp_fold_expressions", 201603},
                    {"__cpp_deduction_guides", 202207}, {"__cpp_inline_variables", 201606},
                    {"__cpp_guaranteed_copy_elision", 201606}, {"__cpp_capture_star_this", 201603},
                    {"__cpp_hex_float", 201603}, {"__cpp_nested_namespace_definitions", 201411},
                    {"__cpp_size_t_suffix", 202011}, {"__cpp_digit_separators", 201309},
                    {"__cpp_unicode_characters", 201411}})
                int_macro(n, v, true);
            int_macro("__cpp_lib_ranges", 202302, true);
            int_macro("__cpp_exceptions", 199711, true);
            for (auto& [n, v] : cxx_feature_macros) int_macro(n, v, true);
            if (lex_options.contracts) int_macro("__cpp_contracts", 202502, true);
            if (lex_options.contracts && lex_options.cxx26) {
                int_macro("__cpp_lib_contracts", 202502, true);
                int_macro("__cpp_lib_replaceable_contract_violation_handler", 202603, true);
            }
            if (lex_options.cxx26) {
                int_macro("__cpp_deleted_function", 202403, true);
                int_macro("__cpp_lib_constrained_equality", 202403, true);
                int_macro("__cpp_lib_saturation_arithmetic", 202603, true);
                int_macro("__cpp_lib_tuple_like", 202311, true);
            } else {
                int_macro("__cpp_lib_tuple_like", 202207, true);
            }
        }
        if (lex_options.strict_std) int_macro("__FTL_STRICT_STD", 1);
        text_macros(version_macros().c_str());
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
#if FTLC_CUDA
        return x87_long_double || Cuda::device() ? 1 : 2;
#else
        return x87_long_double ? 1 : 2;
#endif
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
#if FTLC_CUDA
        if (macros.ldbl != ldbl_kind()) text_macros(ldbl_kind() == 1 ? gnu_ldbl_x87 : gnu_ldbl_double());
#else
        if (macros.ldbl != ldbl_kind()) text_macros(x87_long_double ? gnu_ldbl_x87 : gnu_ldbl_double());
#endif
        auto included = [&](const char* h) { return std::ranges::contains(lx.includes, h); };
        static constexpr const char* string_users[] = {"bits/stdc++.h", "barrier", "bitset", "chrono", "complex",
            "condition_variable", "execution", "filesystem", "flat_map", "format", "fstream", "future", "generator",
            "iomanip", "ios", "iostream", "istream", "iterator", "locale", "memory", "ostream", "print", "queue",
            "random", "ranges", "regex", "spanstream", "sstream", "stack", "stacktrace", "stdexcept", "stop_token",
            "streambuf", "string", "syncstream", "system_error", "thread", "version"};
        if (lex_options.cxx && any_of(string_users, included)) int_macro("__cpp_lib_string_udls", 201304, true);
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
                            [&](const char* n, i64 v) { int_macro(n, v); },
                            any_of(lx.includes, [](const String& h) { return h.starts_with("linux/"); }));
    }

    bool at_line_end() const { return in[i].kind == Tok::Eof || in[i].line_start; }
    void skip_line() { while (!at_line_end()) ++i; }
    StringView directive_str() const {
        u32 n = at_line_end() ? ~0u : name_sym(in[i]);
        return n == ~0u ? StringView() : interner().name(n);
    }

    String spell(const Token& t) const { return spell_text(lx, t); }
    static constexpr Array<u8, 256> escape_size = [] {
        Array<u8, 256> a{};
        for (usize c = 0; c < 256; ++c) a[c] = c == '"' || c == '\\' || (c >= 7 && c <= 13) ? 1 : c < 0x20 || c == 0x7f ? 3 : 0;
        return a;
    }();
    usize spelled_size(const Token& t) {
        if (t.kind == Tok::StrLit && !t.spelling) {
            const String& s = lx.strings[t.str];
            usize n = s.size() + (t.suffix & SufWide ? 3 : t.suffix & SufStr8 ? 4 : 2);
            for (char c : s) n += escape_size[u8(c)];
            return n;
        }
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
    usize spell_size(const Token& t) {
        if (!t.spelling && t.kind == Tok::Ident) return interner().name(t.sym).size();
        if (!t.spelling && !t.suffix && t.kind >= Tok::LParen && t.kind < Tok::Hash) return std::strlen(token_name(t.kind));
        return t.kind == Tok::StrLit && !t.spelling ? spelled_size(t) : spell(t).size();
    }
    bool gap(const Token& a, const Token& b) {
        if (b.line == a.line && b.col <= a.col + (a.kind == Tok::Ident || (a.kind >= Tok::LParen && a.kind <= Tok::Hash) ? 1
                                                  : a.kind == Tok::StrLit && !a.spelling ? lx.strings[a.str].size() + 2 : 0))
            return false;
        return b.line != a.line || b.col > a.col + spelled_size(a) + global_std_text(b).size();
    }
    static constexpr usize udl_operator_size = 10;
    bool gap_before(const TokenSpan& seq, usize k) {
        const Token &a = seq[k - 1], &b = seq[k];
        if (!udl_suffix_of(seq, k - 1)) return gap(a, b);
        usize name = interner().name(a.sym).size(), suffix = name - min(name, udl_operator_size);
        return b.line != a.line || b.col > a.col + spelled_size(seq[k - 2]) + suffix + global_std_text(b).size();
    }
    static bool udl_suffix_of(const TokenSpan& arg, usize k) {
        if (k == 0 || arg[k].kind != Tok::Ident || arg[k].line != arg[k - 1].line || arg[k].col != arg[k - 1].col)
            return false;
        Tok p = arg[k - 1].kind;
        return (p == Tok::StrLit || p == Tok::CharLit || p == Tok::IntLit || p == Tok::FloatLit)
            && interner().name(arg[k].sym).starts_with("operator\"\"");
    }
    template <class Out>
    void add_spelling(Out& s, const Token& t) const {
        if (!t.spelling && t.kind == Tok::Ident) s += interner().name(t.sym);
        else if (!t.spelling && !t.suffix && t.kind >= Tok::LParen && t.kind < Tok::Hash) s += StringView(token_name(t.kind));
        else if (t.kind == Tok::PPNumber || (t.spelling && (t.kind == Tok::StrLit || t.kind == Tok::CharLit || t.kind == Tok::FloatLit)))
            s += StringView(lx.strings[t.kind == Tok::PPNumber ? t.str : t.spelling - 1]);
        else s += StringView(spell(t));
    }
    struct Spelling {
        char buf[120];
        usize n = 0;
        String big;
        void operator+=(StringView t) {
            if (big.empty() && n + t.size() <= sizeof buf) {
                std::memcpy(buf + n, t.data(), t.size());
                n += t.size();
                return;
            }
            if (big.empty()) big.assign(buf, n);
            big += t;
        }
        StringView view() const { return big.empty() ? StringView(buf, n) : StringView(big); }
    };
    Token stringify(const TokenSpan& arg, const Token& at) {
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
                s += global_std_text(arg[k]);
                add_spelling(s, arg[k]);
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
        if (b.kind == Tok::StrLit && !(b.suffix & ~SufUnevalEscape) && a.kind == Tok::Ident) {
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
        Spelling both;
        add_spelling(both, a), add_spelling(both, b);
        StringView s = both.view();
        Token t = a;
        t.spelling = 0;
        if (ucn_ident(a) || ucn_ident(b) || (!s.empty() && u8(s[0]) >= 0x80)) {
            Vec<Token> toks;
            lex_code(s, t.loc(), lx, toks);
            if (toks.size() == 1 && toks[0].kind == Tok::Ident) {
                t.kind = Tok::Ident;
                t.sym = toks[0].sym;
                t.suffix &= u8(~SufPainted);
                if (s.find('\\') != StringView::npos) {
                    t.spelling = u32(lx.strings.size()) + 1;
                    lx.strings.push_back(String(s));
                }
                lx.pasted_syms.push_back(t.sym);
                return t;
            }
        }
        StringView id = s;
        if (a.kind == Tok::Ident && interner().name(a.sym).starts_with("operator\"\"")) id.remove_prefix(10);
        if (!s.empty() && is_id_start(s[0]) && std::ranges::all_of(id, [](char c) { return is_id_char(c); })) {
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
            lx.strings.push_back(String(s));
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
    [[gnu::noinline]] Token pasted_other(const Token& a, const Token& b, StringView s) {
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
            if (program_files) {
                static Mutex mu;
                std::unique_lock<Mutex> lock(mu, std::defer_lock);
                if (trial) lock.lock();
                if (program_files->has_include(program_files->resolver, cur_file, arg, angled, q.ends_with("_next")))
                    return 1;
            }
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
            end_trial();
            r = Plugin::find(arg) != nullptr;
        } else if (q == "__has_builtin") {
            static const char* const lacks[] = {"__builtin_assoc_barrier", "__builtin_shufflevector", "__builtin_convertvector",
                "__builtin_nondeterministic_value", "__builtin_debugtrap",
                "__builtin_readcyclecounter", "__builtin_counted_by_ref", "__builtin_preserve_access_index",
                "__builtin_allow_runtime_check", "__builtin_align_up", "__builtin_align_down", "__builtin_is_aligned",
                "__builtin_is_cpp_trivially_relocatable", "__builtin_is_replaceable", "__builtin_is_within_lifetime",
                "__builtin_is_virtual_base_of", "__builtin_trivially_relocate", "__builtin_structured_binding_size",
                "__builtin_common_type", "__builtin_get_vtable_pointer", "__builtin_verbose_trap",
                "__builtin_operator_new", "__builtin_operator_delete", "__builtin_char_memchr",
                "__builtin_assume_separate_storage", "__builtin_vectorelements", "__builtin_dump_struct",
#if FTLC_CUDA
                "__builtin_invoke", "__builtin_bswapg", "__builtin_flt_rounds", "__builtin_set_flt_rounds",
                "__builtin_function_start", "__builtin_isfpclass", "__builtin_lt_synthesizes_from_spaceship"};
#else
                "__builtin_invoke", "__builtin_flt_rounds", "__builtin_set_flt_rounds", "__builtin_function_start",
                "__builtin_isfpclass", "__builtin_lt_synthesizes_from_spaceship"};
#endif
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
                || atomic_builtin_name(arg) || (lex_options.cxx && (arg == "__underlying_type" || arg == "__remove_cv" || arg == "__remove_reference" || arg == "__remove_cvref"
                                            || arg == "__remove_pointer" || gnu_type_trait_name(arg)));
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
        Vec<Token>& raw = take_seq();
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
            static const u32 sym_has_embed = static_name("__has_embed");
            if (program_files && t.kind == Tok::Ident && t.sym == sym_has_embed && in[i + 1].kind == Tok::LParen) {
                end_trial();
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
        cond_toks.clear();
        expand_into(raw, cond_toks);
        in_condition = false;
        give_seq();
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
    Vec<u8> had_else;
    bool group_else = false;
    bool no_open_if() const { return open_ifs.size() == (frames.empty() ? 0 : frames.back().ifs); }
    void open_if(SrcLoc loc) {
        open_ifs.push_back(loc);
        had_else.resize(open_ifs.size());
        had_else.back() = group_else;
    }
    void next_branch(StringView d, SrcLoc loc) {
        if (group_else && strict_directives) fatal(loc, "#{} after #else", d);
        group_else |= d == "else";
    }
    void end_of_input_in_group(SrcLoc open) const {
        if (strict_directives) fatal(open, "unterminated conditional directive (no matching #endif)");
    }
    bool skip_group(SrcLoc open, bool to_endif = false) {
        static const u32 s_if = static_name("if"), s_ifdef = static_name("ifdef"),
                         s_ifndef = static_name("ifndef"), s_endif = static_name("endif"),
                         s_else = static_name("else"), s_elif = static_name("elif"),
                         s_elifdef = static_name("elifdef"), s_elifndef = static_name("elifndef");
        int depth = 0;
        u64 nested_else = 0;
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
                if (++depth <= 64) nested_else &= ~(u64(1) << (depth - 1));
            } else if (n == s_endif) {
                if (depth-- == 0) {
                    skip_line();
                    return false;
                }
            } else if (n != s_else && n != s_elif && n != s_elifdef && n != s_elifndef) {
            } else if (depth > 0) {
                if (strict_directives && depth <= 64) {
                    u64 bit = u64(1) << (depth - 1);
                    if (nested_else & bit) fatal(in[i].loc(), "#{} after #else", interner().name(n));
                    if (n == s_else) nested_else |= bit;
                }
            } else if (next_branch(interner().name(n), in[i].loc()); to_endif) {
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
        end_trial();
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
            struct stat opened;
            String stamp = Track::on() && fstat(fileno(f), &opened) == 0 ? Track::read_stamp(opened) : String();
            char buf[65536];
            usize want = limit >= 0 && (!S_ISREG(st.st_mode) || !Track::on()) ? usize(limit) : ~usize{0};
            if (S_ISREG(st.st_mode) && st.st_size > 0)
                bytes.resize_and_overwrite(min(usize(st.st_size), want),
                                           [&](char* to, usize n) { return std::fread(to, 1, n, f); });
            for (usize n; bytes.size() < want
                 && (n = std::fread(buf, 1, min(sizeof buf, want - bytes.size()), f)) > 0;)
                bytes.append(buf, n);
            std::fclose(f);
            Track::read(path, bytes, stamp);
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
        static const u32 queries[] = {static_name("__has_include"), static_name("__has_include_next"),
            static_name("__has_c_attribute"), static_name("__has_cpp_attribute"),
            static_name("__has_builtin"), static_name("__has_attribute"),
            static_name("__has_feature"), static_name("__has_extension"), static_name("__has_embed"),
            static_name("__has_ftlc_plugin")};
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
        end_trial();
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
    [[gnu::noinline]] void pp_message(SrcLoc loc, int level, String msg) const {
        end_trial();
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
        static const u32 sym_gcc = static_name("GCC"), sym_message = static_name("message"),
                         sym_warning = static_name("warning"), sym_error = static_name("error");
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
#if FTLC_CUDA
            missing_file(in[i].loc(), lx.strings[in[i + 1].str].substr(1));
        }
        static const u32 s_library_include = static_name(library_include);
        if (in[i].kind == Tok::Ident && in[i].sym == s_library_include) {
            library_includes[open_reads.empty() ? 0 : open_reads.back().n].push_back(in[i + 1].sym);
            i += 2;
            return;
#else
            fatal(in[i].loc(), "'{}' file not found", lx.strings[in[i + 1].str].substr(1));
#endif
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
            if (in[i].kind == Tok::LParen && in[i].line == in[i - 1].line && in[i].col == name_col + spelled_size(in[i - 1])
                && !at_line_end()) {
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
            for (usize k = 1; k < m.body.size(); ++k) m.body[k].space = gap_before(m.body, k);
            if (strict_directives && m.function_like) {
                static const u32 sym_asm = static_name("__ASSEMBLER__");
                for (usize k = 0; k < m.body.size(); ++k) {
                    if (m.body[k].kind != Tok::Hash) continue;
                    if (hash_hash_at(m.body, k)) ++k;
                    else if ((k + 1 == m.body.size()
                              || (name_sym(m.body[k + 1]) != sym_va_opt && !contains(m.params, name_sym(m.body[k + 1]))))
                             && !macros.find(sym_asm))
                        fatal(m.body[k].loc(), "'#' is not followed by a macro parameter");
                }
            }
            if (strict_directives && m.body.size() > 1) {
                usize last = m.body.size() - 2, hh = hash_hash_at(m.body, 0) ? 0 : hash_hash_at(m.body, last) ? last : ~usize{0};
                static const u32 sym_asm = static_name("__ASSEMBLER__");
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
                                                static_name("co_await"), static_name("co_yield"),
                                                static_name("co_return"), S_contract_assert,
                                                S_pre, S_post};
            static const u64 exc_coro_bits = [] {
                u64 b = 0;
                for (u32 w : exc_coro_syms) b |= u64{1} << (w & 63);
                return b;
            }();
            for (const Token& t : m.body)
                if (t.kind == Tok::Ident && !exc_lib_body) {
                    if (!exc_coro_body && (exc_coro_bits >> (t.sym & 63) & 1))
                        for (u32 w : std::span(exc_coro_syms).first(lex_options.cxx ? exc_cxx_words : exc_c_words))
                            exc_coro_body |= t.sym == w;
                    if (lex_options.cxx && exc_library_word(t.sym)) exc_coro_body = exc_lib_body = true;
                }
            if (strict_directives) [[unlikely]]
                redefinition_check(name_loc, name, m);
#if FTLC_CUDA
            m.of_cuda = in_cuda_header();
#endif
            unit_change(name);
            if (share) {
                note_define(name);
                const Macro* old = macros.find(name);
                m.serial = old && same_macro(*old, m) ? old->serial : ++macro_serial;
            }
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
                static const u32 own_strerror_r = interner().intern("strerror_r");
                if (name == own_strerror_r) c_strerror_r();
                log_change(name);
            }
            skip_line();
        } else if (d == "ifdef" || d == "ifndef") {
            bool defined = is_defined(directive_name(d, loc));
            skip_line();
            group_else = false;
            if (defined == (d == "ifdef") || skip_group(loc)) open_if(loc);
        } else if (d == "if") {
            group_else = false;
            if (eval_condition() || skip_group(loc)) open_if(loc);
        } else if (d == "else" || d == "elif" || d == "elifdef" || d == "elifndef") {
            if (no_open_if() && strict_directives)
                fatal(loc, "#{} without #if", d);
            SrcLoc open = open_ifs.empty() ? loc : open_ifs.back();
            group_else = !open_ifs.empty() && had_else[open_ifs.size() - 1];
            next_branch(d, loc);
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
            if (no_open_if() && strict_directives) fatal(loc, "#endif without #if");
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
            static const u32 sym_once = static_name("once");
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
            static const u32 sym_gcc = static_name("GCC"), sym_unroll = static_name("unroll");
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
#if FTLC_CUDA
            } else if (!at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_omp && openmp()) {
                Vec<Token> directive;
                const SrcLoc at = in[i].loc();
                for (++i; !at_line_end(); ++i) directive.push_back(in[i]);
                openmp_directive(at, directive);
#endif
            } else if (!at_line_end() && in[i].kind == Tok::Ident && interner().name(in[i].sym) == "weak"
                       && in[i + 1].kind == Tok::Ident && !in[i + 1].line_start) {
                if (in[i + 2].kind == Tok::Assign && !in[i + 2].line_start)
                    fatal(loc, "FTLC does not support #pragma weak NAME = TARGET");
                lx.weak_vars.insert(u64(unit_at) << 32 | in[i + 1].sym);
            } else {
                if (!at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_gcc) ++i;
#if FTLC_CUDA
                if (!at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_unroll) {
                    const Token at = in[i++];
                    if (String text = Cuda::on() ? cuda_unroll() : String(); !text.empty()) pragma_operator(at, std::move(text));
                    else if (!Cuda::on() && !at_line_end() && in[i].kind == Tok::IntLit) {
                        pragma_operator(at, "unroll " + std::to_string(in[i].ival));
                    }
                }
#else
                if (!at_line_end() && in[i].kind == Tok::Ident && in[i].sym == sym_unroll
                    && in[i + 1].kind == Tok::IntLit && !in[i + 1].line_start)
                    pragma_operator(in[i], "unroll " + std::to_string(in[i + 1].ival));
#endif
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
            bool quoted = ex.size() == 1 && ex[0].kind == Tok::StrLit && !(ex[0].suffix & ~SufUnevalEscape);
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
    bool may_expand(const Token& t) const {
        return t.kind == Tok::Ident ? is_macro_or_builtin(t.sym) : kw_macros && is_keyword(t.kind);
    }
    struct Names {
        const u8* may;
        usize n;
        u32 also;
        bool keywords;
        explicit Names(const Preprocessor& p)
            : may(p.maybe_macro.data()), n(p.use_filter ? p.maybe_macro.size() : 0),
              also(p.in_condition ? p.sym_defined : ~0u), keywords(p.kw_macros) {}
        [[gnu::always_inline]] bool has(const Token& t) const {
            return t.kind == Tok::Ident ? !n || (t.sym < n && may[t.sym]) || t.sym == also : keywords && is_keyword(t.kind);
        }
    };
    bool expand_token(const Token& t, const TokenList& seq, usize& k) {
        return t.kind == Tok::Ident ? try_expand_from(t, seq, k) : try_expand_keyword(t, seq, k);
    }
    bool expand_into(const TokenList& seq, Vec<Token>& res, bool* tail = nullptr) {
        Vec<Token>* saved = dst;
        dst = &res;
        if (incomplete_dst == dst) incomplete_dst = nullptr;
        usize start = res.size(), had = start;
        bool carry = false, lead_empty = false;
        for (usize k = 0; k < seq.size(); ++k) {
            const Names names(*this);
            if (!names.has(seq[k])) {
                put_token(&res.emplace_back(), seq[k], carry || seq[k].space);
                carry = false;
                while (++k < seq.size() && !names.has(seq[k])) put_token(&res.emplace_back(), seq[k]);
                had = res.size();
                if (k == seq.size()) break;
            }
            const Token& t = seq[k];
            if (expand_token(t, seq, k)) {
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
            append_tokens(res, &t, 1, carry);
            carry = false;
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
    static constexpr usize plain_max_params = 16;
    void prepare(Macro& m) {
        m.has_va_opt = m.variadic && std::ranges::any_of(m.body, [&](const Token& t) {
            return t.kind == Tok::Ident && t.sym == sym_va_opt;
        });
        if (m.params.size() >= info_max_params) return;
        m.info.resize(m.body.size());
        u32 seen = 0;
        for (usize j = 0; j < m.body.size(); ++j) {
            const Token& t = m.body[j];
            int pi = t.kind == Tok::Ident ? param_index(m, t) : -1;
            m.info[j] = u8(pi + 1) | (t.kind == Tok::Hash && hash_hash_at(m.body, j) ? 0x80 : 0);
            m.has_paste |= (m.info[j] & 0x80) != 0;
            m.has_hash |= t.kind == Tok::Hash;
            if (pi >= 0 && pi < int(plain_max_params)) (seen >> pi & 1 ? m.reused : seen) |= 1u << pi;
        }
        m.plain = !m.has_paste && !m.has_va_opt && m.params.size() <= plain_max_params;
    }

    void expand(const Token& at, const Macro& m, u32 name, MacroArgs& args) {
        if (!open_reads.empty()) [[unlikely]]
            if (bool identity = m.body.size() == 1 && !m.function_like && m.body[0].kind == Tok::Ident && m.body[0].sym == name;
                !identity && open_reads.back().expanded.insert(name).second)
                note_dep(name, value_of(name));
        if (m.function_like) {
            usize n = args.size() <= 1 && (args.empty() || args[0].empty()) ? m.params.empty() ? 0 : 1 : args.size();
            usize need = m.params.size() - (m.variadic ? 1 : 0);
            if (n != need && (n < need || !m.variadic)) [[unlikely]] {
                StringView mn = interner().name(name);
                if (n < need)
                    fatal(at.loc(), "macro '%.*s' requires %zu argument%s, but only %zu given", int(mn.size()), mn.data(),
                          need, need == 1 ? "" : "s", n);
                fatal(at.loc(), "macro '%.*s' passed %zu arguments, but takes just %zu", int(mn.size()), mn.data(), n,
                      need);
            }
        }
        static const u32 sym_strict = static_name("__STRICT_ANSI__");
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
                Vec<Token>& all = args.tail;
                usize n = args.size() - fixed - 1;
                for (usize k = fixed; k < args.size(); ++k) n += args[k].size();
                all.clear();
                all.reserve(n);
                all.insert(all.end(), args[fixed].begin(), args[fixed].end());
                for (usize k = fixed + 1; k < args.size(); ++k) {
                    Token comma = at;
                    comma.kind = Tok::Comma;
                    comma.space = false;
                    if (orig && arg_commas[k - 1].space && !all.empty()) {
                        comma.space = true;
                        comma.line = arg_commas[k - 1].line;
                        comma.col = arg_commas[k - 1].col;
                    } else if (!all.empty()) {
                        const Token& last = all.back();
                        comma.line = last.line;
                        comma.col = u32(last.col + spell_size(last));
                    } else if (orig) {
                        comma.line = arg_commas[k - 1].line;
                        comma.col = arg_commas[k - 1].col;
                    }
                    comma.suffix = 0;
                    all.push_back(comma);
                    if (args[k].empty()) continue;
                    usize first = all.size();
                    all.insert(all.end(), args[k].begin(), args[k].end());
                    if (orig && args_from_source && !all[first].space) all[first].space = gap(arg_commas[k - 1], all[first]);
                }
                args[fixed] = TokenList(all);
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
        if (m.body.empty()) {
            open_dst = nullptr;
            tail_space = false;
            return;
        }
        if (!m.function_like && m.body.size() == 1 && !may_expand(m.body[0])) {
            Token& t = dst->emplace_back();
            TokenPlace(at).put(&t, m.body[0]);
            if (t.space != at.space) t.space = at.space;
            open_dst = dst;
            open_at = dst->size() - 1;
            tail_space = false;
            return;
        }
        push_active(name);
        if (m.plain && m.function_like) {
            expand_plain(at, m, name, args);
            pop_active(name);
            return;
        }
        if (!m.function_like && !m.has_paste && m.info.size() == m.body.size()) {
            tail_space = rescan(m.body, at);
            pop_active(name);
            return;
        }
        Vec<Vec<Token>>& pre = args.pre;
        u64 pre_done = 0, pre_lead = 0, pre_tail = 0;
        auto pre_expand = [&](usize u) {
            if (pre.size() <= u) pre.resize(u + 1);
            pre[u].clear();
            bool tail = false;
            if (expand_into(args[u], pre[u], &tail)) pre_lead |= u64{1} << u;
            if (tail) pre_tail |= u64{1} << u;
            pre_done |= u64{1} << u;
        };
        bool va_present = m.has_va_opt && !args.empty() && !args.back().empty();
        if (va_present) {
            usize u = args.size() - 1;
            pop_active(name);
            if (u < usize(pre_max_params)) {
                pre_expand(u);
                va_present = !pre[u].empty();
            } else {
                Vec<Token>& x = take_seq();
                expand_into(args.back(), x);
                va_present = !x.empty();
                give_seq();
            }
            push_active(name);
        }
        const Vec<Token>& b = m.body;
        const bool prepared = m.info.size() == b.size();
        bool carry = false, gnu_comma = false;
        auto va_opt_at = [&](usize j) {
            return m.has_va_opt && b[j].kind == Tok::Ident && b[j].sym == sym_va_opt && j + 1 < b.size()
                && b[j + 1].kind == Tok::LParen;
        };
        auto subst = [&](auto& self, usize from, usize to, Vec<Token>& seq) -> void {
            Vec<usize> pastes;
            auto param_at = [&](usize j) { return prepared ? int{m.info[j] & 0x7f} - 1 : param_index(m, b[j]); };
            auto placemarker = [&](const Token& t) {
                seq.push_back(t);
                seq.back().kind = Tok::Eof;
            };
            auto va_opt = [&](usize& j, Vec<Token>& out) {
                usize open = j + 1;
                for (int d = 0; j + 1 < to;)
                    if (Tok k = b[++j].kind; k == Tok::LParen) ++d;
                    else if (k == Tok::RParen && --d == 0) break;
                if (va_present) self(self, open + 1, j, out);
            };
            for (usize j = from; j < to; ++j) {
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
                if (b[j].kind == Tok::Hash && j + 1 < to && va_opt_at(j + 1)) {
                    const bool space = std::exchange(carry, false) || b[j].space;
                    Vec<Token> content;
                    va_opt(++j, content);
                    std::erase_if(content, [](const Token& t) { return t.kind == Tok::Eof; });
                    seq.push_back(stringify(content, at));
                    seq.back().space = space;
                    carry = false;
                    continue;
                }
                if (va_opt_at(j)) {
                    const Token& t = b[j];
                    const usize first = seq.size();
                    const bool paste_prev = !pastes.empty() && pastes.back() == first;
                    const bool lead = t.space || carry;
                    carry = false;
                    va_opt(j, seq);
                    usize text = first;
                    while (text < seq.size() && seq[text].kind == Tok::Eof) ++text;
                    if (text < seq.size()) {
                        seq[text].space = lead || (text > first && seq[text].space);
                    } else {
                        carry |= lead;
                        if (text == first && (paste_prev || hash_hash_at(b, j + 1))) placemarker(t);
                    }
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
                        if (args[pi].empty() && (paste_prev || paste_next)) placemarker(b[j]);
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
                        if (to < b.size()) placemarker(b[j]);
                    }
                    continue;
                }
                seq.push_back(b[j]);
                if (carry) seq.back().space = true, carry = false;
            }
            if (pastes.empty()) return;
            usize kept = 0;
            for (usize k = 0, next = 0; k < seq.size(); ++k) {
                bool pasting = false;
                for (; next < pastes.size() && pastes[next] == k; ++next) pasting = kept > 0;
                if (!pasting) {
                    seq[kept++] = seq[k];
                } else if (seq[k].kind != Tok::Eof) {
                    Token& left = seq[kept - 1];
                    bool space = left.space;
                    left = left.kind == Tok::Eof ? seq[k] : paste(left, seq[k]);
                    left.space = space;
                    if (exchange(pasted_two, false)) seq[kept++] = pasted_second;
                }
            }
            seq.resize(kept);
        };
        Vec<Token>& seq = take_seq();
        subst(subst, 0, b.size(), seq);
        std::erase_if(seq, [](const Token& t) { return t.kind == Tok::Eof; });
        bool body_tail = carry;
        carry = rescan(seq, at);
        tail_space = carry || body_tail;
        pop_active(name);
        give_seq();
    }
    struct Substituted { u32 at, n; bool lead_empty, tail_space, space; };
    void expand_plain(const Token& at, const Macro& m, u32 name, MacroArgs& args) {
        Vec<Token>& seq = take_seq();
        const Token* b = m.body.data();
        const u8* info = m.info.data();
        const usize n = m.body.size();
        Substituted done[plain_max_params];
        u32 have = 0;
        bool carry = false;
        for (usize j = 0; j < n; ++j) {
            usize first = seq.size();
            if (!info[j]) {
                if (b[j].kind == Tok::Hash && j + 1 < n && info[j + 1]) {
                    seq.push_back(stringify(args[info[j + 1] - 1u], at));
                    seq.back().space = b[j++].space;
                    continue;
                }
                usize e = j + 1;
                while (e < n && !info[e] && !(m.has_hash && b[e].kind == Tok::Hash)) ++e;
                append_tokens(seq, b + j, e - j, carry);
                carry = false;
                j = e - 1;
                continue;
            }
            u32 u = info[j] - 1u;
            Substituted s;
            if (have >> u & 1) {
                s = done[u];
                seq.resize(first + s.n);
                if (s.n) std::memcpy(seq.data() + first, seq.data() + s.at, s.n * sizeof(Token));
            } else {
                pop_active(name);
                s.lead_empty = expand_into(args[u], seq, &s.tail_space);
                push_active(name);
                s.at = u32(first), s.n = u32(seq.size() - first);
                s.space = s.n && seq[first].space;
                if (m.reused >> u & 1) done[u] = s, have |= 1u << u;
            }
            if (s.n) {
                bool space = b[j].space || carry || (s.lead_empty && s.space);
                if (seq[first].space != space) seq[first].space = space;
                carry = s.tail_space;
            } else {
                carry |= b[j].space || s.tail_space;
            }
        }
        tail_space = rescan(seq, at) || carry;
        give_seq();
    }
    void put_unexpanded(const TokenSpan& s, usize from, const TokenPlace& place) {
        for (usize k = from; k < s.n; ++k) {
            Token& t = dst->emplace_back();
            place.put(&t, s[k]);
            if (t.kind == Tok::Ident && is_active(t.sym)) t.suffix |= SufPainted, painted = true;
        }
        open_dst = nullptr;
    }
    bool rescan(const TokenList& s, const Token& at) {
        TokenPlace place(at);
        bool carry = false;
        open_dst = nullptr;
        for (usize k = 0; k < s.n; ++k) {
            const Names names(*this);
            if (!names.has(s[k])) {
                Vec<Token>& out = *dst;
                usize first = out.size(), e = k;
                do place.put(&out.emplace_back(), s[e]);
                while (++e < s.n && !names.has(s[e]));
                if (bool space = carry || (k == 0 ? at.space : out[first].space); space != out[first].space)
                    out[first].space = space;
                carry = false;
                open_dst = e == s.n ? dst : nullptr;
                open_at = dst->size() - 1;
                if (e == s.n) break;
                k = e;
            }
            Token t;
            place.put(&t, s[k]);
            if (k == 0) t.space = at.space;
            if (carry) t.space = true, carry = false;
            usize had = dst->size();
            if (expand_token(t, s, k)) {
                carry = (dst->size() == had && t.space && k > 0) || tail_space;
                if (k + 1 < s.n) open_dst = nullptr;
                continue;
            }
            dst->push_back(t);
            if (incomplete_dst == dst && incomplete_at + 1 == dst->size()) {
                put_unexpanded(s, k + 1, place);
                break;
            }
            open_dst = k + 1 == s.n ? dst : nullptr;
            open_at = dst->size() - 1;
        }
        return carry;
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
#if FTLC_CUDA
    const u32 sym_omp = static_name("omp");
    [[nodiscard]] bool openmp() const {
        static const u32 enabled = static_name(OpenMP::enabled_macro);
        return macros.contains(enabled);
    }
    void openmp_directive(SrcLoc loc, const Vec<Token>& directive) {
        static const u32 name = static_name(OpenMP::directive_name);
        Vec<Token> expanded = expand_tokens(directive);
        Token t{};
        t.line = loc.line, t.col = loc.col, t.kind = Tok::Ident, t.sym = name;
        dst->push_back(t);
        t.kind = Tok::LParen, t.ival = 0;
        dst->push_back(t);
        for (Token& x : expanded) x.line_start = false, dst->push_back(x);
        t.kind = Tok::RParen;
        dst->push_back(t);
        lx.openmp = true;
    }
#endif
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
#if FTLC_CUDA
        if (s.starts_with("omp ") && !lx.preprocessed && openmp()) {
            Vec<Token> directive;
            const String text(s.substr(4));
            lex_code(text, seq[k].loc(), lx, directive);
            openmp_directive(seq[k].loc(), directive);
            k += 3;
            return true;
        }
#endif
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
    [[gnu::noinline]] bool expand_builtin(const Token& t, const Seq& seq, usize& k, Macro*& it) {
        static const u32 sym_ndebug = static_name("NDEBUG");
        if (t.sym == builtin_syms[BPragma] && t.kind == Tok::Ident) [[unlikely]] {
            it = nullptr;
#if FTLC_CUDA
            const bool loop = k + 2 < seq.size() && seq[k + 2].kind == Tok::StrLit
                && lx.strings[seq[k + 2].str].starts_with("unroll");
            if (!share && !loop) Cuda::state_lines.push_back(use_line(t));
#endif
            return pragma_push_pop(seq, k);
        }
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
#if FTLC_CUDA
                if (t.sym == builtin_syms[BCounter] && !share) Cuda::state_lines.push_back(use_line(t));
#endif
                if (t.sym == builtin_syms[BCounter] && !open_reads.empty() && !replaying) {
                    read_log.push_back({0, 0, 4, {}});
                    if (share) note_dep(t.sym, {});
                }
                dst->push_back(c);
                return true;
            }
            if (t.sym == builtin_syms[BDate] || t.sym == builtin_syms[BTime]) {
                end_trial();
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
                for (const auto& [first, unit] : trial ? trial_base : unit_base_files)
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
                        if (i > k + 2) arg.back().space = gap_before(seq, i);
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
                assert_off_named = true;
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
        return false;
    }
    template <class Seq>
    bool try_expand_from(const Token& t, const Seq& seq, usize& k) {
        tail_space = false;
        if (in_condition && t.sym == sym_defined && t.kind == Tok::Ident) [[unlikely]]
            return defined_from(t, seq, k);
        if (!needs_expansion_check(t.sym)) return false;
        if (t.suffix & SufPainted && t.kind == Tok::Ident && t.sym != builtin_syms[BPragma]) return false;
        Macro* it = macros.find(t.sym);
        if (!use_filter || maybe_macro[t.sym] & 2)
            if (expand_builtin(t, seq, k, it)) return true;
        if (!it) return false;
#if FTLC_CUDA
        if (!it->of_cuda && interner().name(t.sym).size() == 1 && in_cuda_header()) return false;
#endif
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
            collect_args(seq, k, args, m.variadic);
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
        while (incomplete_dst == dst && incomplete_at >= before && incomplete_at < dst->size()) {
            incomplete_dst = nullptr;
            usize at = incomplete_at, j = k + 1;
            Vec<Token> call(dst->begin() + at, dst->end());
            int depth = 0;
            for (const Token& c : call) depth += (c.kind == Tok::LParen) - (c.kind == Tok::RParen);
            for (; depth > 0 && j < seq.size() && seq[j].kind != Tok::Eof; ++j) {
                if constexpr (std::is_same_v<Seq, TokenSpan>)
                    if (seq[j].kind == Tok::Hash && seq[j].line_start && &seq[j] == &in[j]) {
                        j = directive_in_args(j) - 1;
                        continue;
                    }
                call.push_back(seq[j]);
                if constexpr (std::is_same_v<Seq, TokenSpan>)
                    call.back().space = gap_before(seq, j);
                depth += (seq[j].kind == Tok::LParen) - (seq[j].kind == Tok::RParen);
            }
            if (depth > 0) {
                if constexpr (std::is_same_v<Seq, TokenSpan>)
                    fatal(t.loc(), "unterminated argument list invoking macro '{}'", interner().name(name_sym(call[0])));
                incomplete_dst = dst;
                put_unexpanded(seq, k + 1, TokenPlace(t));
                k = seq.size() - 1;
                break;
            }
            dst->resize(at);
            usize h = 0;
            if (!try_expand_from(call[0], TokenList(call), h)) dst->insert(dst->end(), call.begin(), call.end());
            k = j - 1;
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
    usize directive_in_args(usize k) {
        usize was = std::exchange(i, k);
        in_args = true;
        u32 line_was = expansion_line;
        directive();
        expansion_line = line_was;
        in_args = false;
        return std::exchange(i, was);
    }
    template <class Seq>
    void collect_args(const Seq& seq, usize& k, MacroArgs& args, bool commas = false) {
        constexpr bool source = std::is_same_v<Seq, TokenSpan>;
        int depth = 0;
        arg_commas.clear();
        args_closed = false;
        args_from_source = source;
        Vec<Token>& own = args.own;
        usize first = source ? 0 : k;
        for (; k < seq.size(); ++k) {
            const Token& t = seq[k];
            Tok kind = t.kind;
            if (kind == Tok::Eof) break;
            if constexpr (source)
                if (kind == Tok::Hash && t.line_start && &t == &in[k]) {
                    k = directive_in_args(k) - 1;
                    continue;
                }
            if (kind == Tok::LParen) ++depth;
            if (kind == Tok::RParen && depth-- == 0) {
                ++k;
                args_closed = true;
                break;
            }
            if (kind == Tok::Comma && depth == 0) {
                if (commas) {
                    arg_commas.push_back(t);
                    if constexpr (source)
                        if (k > 0) arg_commas.back().space = gap_before(seq, k);
                }
                if constexpr (source) args.add(nullptr, own.size() - first), first = own.size();
                else args.add(seq.p + first, k - first), first = k + 1;
                continue;
            }
            if constexpr (source) {
                bool space = own.size() > first ? gap_before(seq, k) : t.space;
                put_token(&own.emplace_back(), t, space);
                if (!poisoned.empty() && kind == Tok::Ident) [[unlikely]]
                    poisoned_use(t);
            }
        }
        if constexpr (source) {
            args.add(nullptr, own.size() - first);
            const Token* p = own.data();
            for (TokenList& a : args.v) a.p = p, p += a.n;
        } else {
            args.add(seq.p + first, (args_closed ? k - 1 : k) - first);
        }
        if (args.size() == 1 && args[0].empty()) args.clear();
    }

    void unpaint(usize from) {
        for (usize k = from; k < dst->size(); ++k)
            if (name_sym((*dst)[k]) != ~0u) (*dst)[k].suffix &= u8(~SufPainted);
        painted = false;
    }
    u32 *marks = nullptr, *mark_end = nullptr, *mark_cap = nullptr;
    usize noted = 0;
    Vec<u32>* mark_store = nullptr;
    enum : u8 { RunPass, RunIdent, RunStop, RunHash, RunKeyword, RunMark, RunMarkKeyword };
    static constexpr Array<u8, 256> run_class = [] {
        Array<u8, 256> a{};
        for (usize k = 0; k < 256; ++k)
            if (is_keyword(static_cast<Tok>(k))) a[k] = RunKeyword;
        a[u8(Tok::Ident)] = RunIdent, a[u8(Tok::Eof)] = RunStop, a[u8(Tok::Hash)] = RunHash;
        for (Tok k : finish_checked) a[u8(k)] = is_keyword(k) ? RunMarkKeyword : RunMark;
        return a;
    }();
    void note_output(usize to, usize room) {
        while (mark_end != marks && mark_end[-1] >= to) --mark_end;
        const Token* t = dst->data();
        usize k = min(noted, to);
        if (usize n = to - k + room; usize(mark_cap - mark_end) < n) {
            if (!mark_store) return void(marks = nullptr);
            usize have = usize(mark_end - marks);
            mark_store->resize(max(2 * mark_store->size(), have + n));
            marks = mark_store->data(), mark_end = marks + have, mark_cap = marks + mark_store->size();
        }
        for (; k < to; ++k) {
            u8 c = run_class[u8(t[k].kind)];
            if (c >= RunMark || (c == RunIdent && t[k].sym == builtin_syms[BPragma])) *mark_end++ = u32(k);
        }
        noted = to;
    }
    template <bool Kw>
    bool run_tokens() {
#if FTLC_CUDA
        const usize size = dst->size() + (in.size() - i);
        if (in.size() > i && size > dst->capacity()) dst->reserve(std::max(size, dst->capacity() * 2));
#endif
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
            if (use_filter && marks) note_output(dst->size(), in.size() - i);
            if (use_filter && marks) {
                const Token* u = in.p + i;
                const u8* mm = maybe_macro.data();
                const usize mn = maybe_macro.size(), shift = dst->size() - i;
                u32* mk = mark_end;
                if (u8 c = run_class[u8(u->kind)]; c >= RunMark || (c == RunIdent && u->sym == builtin_syms[BPragma]))
                    *mk++ = u32(i + shift);
                for (++u;; ++u) {
                    if (u->kind == Tok::Ident) {
                        if (u->sym < mn && mm[u->sym]) break;
                        continue;
                    }
                    u8 c = run_class[u8(u->kind)];
                    if (c == RunPass) [[likely]] continue;
                    if (c == RunStop || (c == RunHash && u->line_start) || (Kw && (c == RunKeyword || c == RunMarkKeyword)))
                        break;
                    if (c >= RunMark) *mk++ = u32(usize(u - in.p) + shift);
                }
                mark_end = mk;
                j = usize(u - in.p);
                noted = j + shift;
            } else if (use_filter) {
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
#if FTLC_CUDA
        bool has_lines;
#endif
        usize ifs;
        Vec<Token> own;
        String line_file;
        Vec<LineState> line_saved;
    };
    Vec<Frame> frames;
    Vec<Token> own;
    u32 cur_file = 0;
#if FTLC_CUDA
#include "cuda/front/preprocess_members.h"
#endif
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
                    u32 from = tokens_line(twin);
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
    Vec<u32> read_at;
    u32 tokens_line(u32 f) const { return f < read_at.size() && read_at[f] ? read_at[f] : first_line_of(f); }
    TokenSpan reading(u32 f) {
        TokenSpan s = file_span(f);
        if (program_files->units.empty()) return s;
        usize n = program_files->tok_begin.size() - 1;
        u32 first = first_line_of(f);
        u32 end = f < n ? program_files->first_line[f + 1] : program_files->late_end[f - n];
        u32 base = program_files->next_line;
        program_files->next_line += end - first;
        u32 from = tokens_line(f);
        if (from != first || !lx.plugin_uses.empty() || trial) {
            own.assign(s.p, s.p + s.n);
            s = TokenSpan(own);
        } else {
            if (read_at.size() <= f) read_at.resize(f + 1, 0);
            read_at[f] = base;
        }
        static const u32 sym_support = static_name("__ftl_support");
        bool support = false;
        for (usize k = 0; k < s.n; ++k) {
            Token& t = const_cast<Token&>(s.p[k]);
            t.line += base - from;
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
#if FTLC_CUDA
        unit_files.insert(program_files->id[f]);
        if (share) {
            const u32 around = open_reads.empty() ? 0 : open_reads.back().n;
            program_files->line_reads.push_back({base, plain_n ? exchange(plain_n, 0) : around});
        }
#else
        if (share)
            program_files->line_reads.push_back({base, plain_n ? exchange(plain_n, 0) : open_reads.empty() ? 0 : open_reads.back().n}),
                unit_files.insert(program_files->id[f]);
#endif
        Vec<u8>& ml = *program_files->main_lines;
        u32 ml_from = trial ? lines_from : 0;
        ml.resize(base - ml_from, 0);
        ml.resize(program_files->next_line - ml_from, share && !unit_langs ? 0 : 2);
        if (f == program_files->units[unit_at].root)
            std::fill(ml.begin() + (base - ml_from) + (program_files->units[unit_at].main_line - first),
                      ml.end() - (share && !unit_langs ? 2 : 0), u8{1});
        return s;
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
        for (Token *p = dst->data() + base, *e = dst->data() + dst->size(); p < e; ++p) {
            Token& t = *p;
            if (t.spelling > strings_from) t.spelling = to[t.spelling - 1 - strings_from] + 1;
            if (t.kind != Tok::StrLit && t.kind != Tok::PPNumber && t.kind != Tok::EmbedLit) continue;
            if (t.str >= strings_from) t.str = to[t.str - strings_from];
        }
    }
    void start_program_files(ProgramFiles* pf) {
        program_files = pf;
        share = pf->share;
#if FTLC_CUDA
        part_from = dst->size();
#endif
        all = in;
        once.assign(pf->first_line.size(), 0);
        guards.assign(pf->first_line.size(), ~u32{0});
        pf->order.clear(), pf->out_at.clear();
        if (!pf->units.empty()) {
            apart = !trial && units_apart();
            if (!trial && !apart) begin_unit();
            return;
        }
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
        if (trial) {
            trial_base.assign(1, {program_files->next_line, u.base});
        } else {
            unit_base_files.push_back({program_files->next_line, u.base});
            program_files->unit_lines.push_back(program_files->next_line);
            diag_set_unit_lines(&program_files->unit_lines);
        }
        macros.show_text(u.intrinsics);
        if (unit_langs) c_strerror_r();
        if (u.intrinsics && macros.text_at)
            for (const MacroTable::Lazy& e : macros.lazy)
                if (e.src == MacroTable::text_src) user_macros.insert(e.sym);
        in = reading(u.root), i = 0, cur_file = u.root;
#if FTLC_CUDA
        if (Cuda::on()) cuda_names();
#endif
        if (u.target != cur_target) {
            restore(target_saved);
            cur_target = u.target;
            if (u.target != ~0u) {
#if FTLC_CUDA
                frames.push_back({in, 0, u.root, false, 0, std::move(own)});
#else
                frames.push_back({in, 0, u.root, 0, std::move(own)});
#endif
                in = reading(u.target), cur_file = u.target;
                saving_target = true;
            }
        }
        next_rank(in[0].line);
    }
    void end_unit() {
        if (!open_ifs.empty()) end_of_input_in_group(open_ifs.back());
        restore(unit_saved);
        next_counter = 0, pushed_macros.clear(), user_macros.clear(), poisoned.clear();
    }
    bool next_unit() {
#if FTLC_CUDA
        if (!program_files || program_files->units.empty()) {
            note_library_includes(take_library_includes());
            return false;
        }
#else
        if (!program_files || program_files->units.empty()) return false;
#endif
        end_unit();
#if FTLC_CUDA
        note_library_includes(take_library_includes());
#endif
        if (share) note_unit_reads();
        if (++unit_at == program_files->units.size()) return false;
        static const u32 sym_tu_end = static_name("__ftl_tu_end");
        Token end = in[i];
        end.kind = Tok::Ident, end.sym = sym_tu_end, end.line_start = true, end.space = false;
        dst->push_back(end);
#if FTLC_CUDA
        lx.several_units = true;
#endif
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
        static const u32 s_if = static_name("if"), s_ifdef = static_name("ifdef"),
                         s_ifndef = static_name("ifndef"), s_endif = static_name("endif"),
                         s_else = static_name("else"), s_elif = static_name("elif"),
                         s_elifdef = static_name("elifdef"), s_elifndef = static_name("elifndef");
        TokenSpan s = file_span(f);
        guards[f] = 0;
        usize lead = 0;
#if FTLC_CUDA
        static const u32 s_library_include = static_name(library_include);
        auto skippable = [&](usize k) { return s[k].line_start || name_sym(s[k]) == s_library_include; };
        while (lead + 1 < s.size() && s[lead].kind == Tok::Hash && skippable(lead + 1))
            lead += s[lead + 1].line_start ? 1 : 3;
#else
        while (lead + 1 < s.size() && s[lead].kind == Tok::Hash && s[lead + 1].line_start) ++lead;
#endif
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
        end_trial();
        i32 f = program_files->late(program_files->resolver, cur_file, name, angle, next);
#if !FTLC_CUDA
        if (f != ProgramFiles::Builtin) return include_file(loc, f);
#endif
#if FTLC_CUDA
        if (f != ProgramFiles::Builtin) {
            include_file(loc, f);
            if (Cuda::on()) late_cuda_names(loc);
            return;
        }
#endif
        Vec<Token>& v = late_builtin.emplace_back();
        ProgramFiles* was = exchange(lex_options.files, nullptr);
        String text = "#include <" + name + ">\n";
        RawLexer rl(text.data(), text.data() + text.size(), lx, v);
        rl.line = loc.line;
        rl.run();
        lex_options.files = was;
#if FTLC_CUDA
        frames.push_back({in, i, cur_file, false, open_ifs.size(), std::move(own)});
#else
        frames.push_back({in, i, cur_file, open_ifs.size(), std::move(own)});
#endif
        in = TokenSpan(v), i = 0;
    }
#if FTLC_CUDA
    [[noreturn]] static void missing_file(SrcLoc loc, const String& name) {
        if (!Cuda::on()) missing_cuda_header(name);
        fatal(loc, "'{}' file not found", name);
    }
#endif
    void include_file(SrcLoc loc, i32 f) {
        if (f == ProgramFiles::EmptyName) fatal(loc, "empty file name in #include");
#if FTLC_CUDA
        if (f < 0) missing_file(loc, program_files->missing[-3 - f]);
#else
        if (f < 0) fatal(loc, "'{}' file not found", program_files->missing[-3 - f]);
#endif
        if (in_args) fatal(loc, "#include among a macro's arguments is not supported by FTLC yet");
        auto file = u32(f);
        program_files->taken.push_back({loc.line, file});
        u32 twin = program_files->id_file[program_files->id[file]];
        once.resize(program_files->id_file.size()), guards.resize(program_files->id.size(), ~u32{0});
        if (sharing() && !shared_include(file, twin)) return;
        if (once[program_files->id[file]] || (guard_of(twin) && macros.contains(guards[twin]))) return;
        if (frames.size() >= 200) fatal(loc, "#include nested too deeply (200 levels)");
        if (sharing()) open_read(file);
#if FTLC_CUDA
        frames.push_back({in, i, cur_file, false, open_ifs.size(), std::move(own)});
#else
        frames.push_back({in, i, cur_file, open_ifs.size(), std::move(own)});
#endif
        program_files->pushed.push_back(file);
        in = reading(file);
        i = 0;
        cur_file = file;
#if FTLC_CUDA
        frames.back().has_lines = true;
#endif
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
#if FTLC_CUDA
        if (frames.back().has_lines)
            erase_if(line_states, [&](const LineState& s) { return s.file == frames.back().line_file; });
#else
        erase_if(line_states, [&](const LineState& s) { return s.file == frames.back().line_file; });
#endif
        for (LineState& s : frames.back().line_saved) line_states.push_back(std::move(s));
        frames.pop_back();
        saving_target = saving_target && !frames.empty();
        next_rank(i ? min(in[i].line, in[i - 1].line + 1) : in[i].line);
        return true;
    }
#if !FTLC_CUDA
    void run_files() {
#endif
#if FTLC_CUDA
    void run_files() {
        if (Cuda::on()) cuda_names();
#endif
        do {
            if (kw_macros || !run_tokens<false>()) run_tokens<true>();
        } while (pop_file());
#if FTLC_CUDA
        static const u32 s_per_thread = static_name(Cuda::per_thread_macro);
        if (Cuda::on() && macros.contains(s_per_thread)) lx.weak_vars.insert(u64(unit_at) << 32 | s_per_thread);
#endif
    }
    void run() {
        if (apart) return run_units_apart();
        do run_files();
        while (next_unit());
        if (!open_ifs.empty()) end_of_input_in_group(open_ifs.back());
        if (marks && use_filter) note_output(dst->size(), 0);
        else marks = nullptr;
        dst->push_back(in[i]);
        if (assert_off_named) {
            const u32 off = interner().intern("__ftl_assert_off"), own = interner().intern("assert");
            Vec<Token>& all = *dst;
            for (usize k = 0; k + 1 < all.size(); ++k)
                if (all[k].kind == Tok::Ident && all[k].sym == off && all[k + 1].kind != Tok::LParen) all[k].sym = own;
        }
        if (unit_langs) switch_language(lib_cxx);
    }
    struct UnitOut {
        Vec<Token> toks;
        Vec<String> strings;
        Vec<u32> string_to;
        Token end;
        usize copied = 0;
        Vec<LineMapEntry> map;
        Vec<Pair<u32, u32>> line_alias, taken, order;
#if FTLC_CUDA
        Vec<u32> pushed, out_at, marks, pasted, library_includes;
#else
        Vec<u32> pushed, out_at, marks, pasted;
#endif
        Vec<u8> main_lines;
        Vec<LexResult::LineMark> line_marks;
        Vec<SrcLoc> macro_at;
        Vec<u64> weak;
        Vec<Diagnostic> reports;
        Vec<Pair<StringView, u64>> names;
        Vec<u32> syms;
        usize tok_at = 0, copied_at = 0, other_at = 0;
        u32 lines = 0, line_shift = 0, first_name = 0;
        bool ok = false, marked = false, coro = false, lib = false;
    };
    bool apart = false, trial = false;
    usize apart_threads = 0;
    u64 apart_work = 0;
    u32 lines_from = 0, strings_at = 0, strings_own = 0, strings_from = 0;
    usize map_own = 0;
    Vec<Pair<u32, String>> trial_base;
    static constexpr u32 not_copied = 1u << 31;
    bool units_apart() {
        usize n = program_files->units.size();
        if (n < 2 || share || unit_langs || lex_options.cxx) return false;
#if FTLC_CUDA
        for (StringView w : std::initializer_list<StringView>{"__VA_ARGS__", "__VA_OPT__", "FLT_EVAL_METHOD",
                              "_GNU_SOURCE",
#else
        for (const char* w : {"__VA_ARGS__", "__VA_OPT__", "FLT_EVAL_METHOD", "_GNU_SOURCE",
#endif
                              "__STDC_WANT_IEC_60559_TYPES_EXT__", "__has_embed", "if", "ifdef", "ifndef", "endif", "else",
                              "elif", "elifdef", "elifndef", "__has_include", "__has_include_next", "__has_c_attribute",
                              "__has_cpp_attribute", "__has_builtin", "__has_attribute", "__has_feature",
                              "__has_extension", "__has_ftlc_plugin", "GCC", "message", "warning", "error",
                              "__ASSEMBLER__", "once", "unroll", "__STRICT_ANSI__", "NDEBUG", "__ftl_support",
                              "__ftl_tu_end", "__ftl_assert_off", "define", "pragma", "co_await", "co_yield", "co_return",
#if FTLC_CUDA
                              "_Pragma", "__LINE__", OpenMP::enabled_macro})
#else
                              "_Pragma", "__LINE__"})
#endif
            interner().intern(w);
        static_cast<void>(is_predefined(0)), static_cast<void>(alt_token_spelling(0, Token{}));
        if (lx.preprocessed || !lx.lits.empty() || in_parallel_job()) return false;
        usize toks = n * 1024, largest = 0;
        for (const ProgramFiles::UnitFiles& u : program_files->units)
            toks += file_span(u.root).size(), largest = max(largest, file_span(u.root).size());
        if (toks < largest + largest / 2) return false;
        apart_work = toks * 4 * work_ns;
        return (apart_threads = thread_count(n, apart_work)) > 1;
    }
    void use_marks(Vec<u32>& store) {
        if (store.empty()) store.resize(4096);
        mark_store = &store, noted = 0;
        marks = mark_end = store.data(), mark_cap = marks + store.size();
    }
    void take_target(usize u) {
        const auto& us = program_files->units;
        u32 t = us[u].target;
        if (u == 0 || us[u - 1].target != t) {
            restore(target_saved);
            cur_target = ~0u;
            return;
        }
        if (t == cur_target || t == ~0u) return;
        restore(target_saved);
        cur_target = t;
        const usize strings = lx.strings.size();
        ProgramFiles* was = program_files;
        ProgramFiles tmp = *was;
        Vec<u8> ml;
        Vec<Token> none;
        tmp.main_lines = &ml;
        program_files = &tmp, dst = &none, marks = nullptr, unit_at = u, expansion_line = 0;
        saving_target = true;
        in = reading(t), i = 0, cur_file = t;
        if (kw_macros || !run_tokens<false>()) run_tokens<true>();
        saving_target = false;
        user_macros.clear();
        lx.strings.resize(strings);
        program_files = was;
    }
    void run_unit(usize u, UnitOut& o, Vec<u32>& mark_room) {
        take_target(u);
        unit_at = u;
        if (trial) lx.strings.resize(strings_at);
        const usize first_string = lx.strings.size();
        copied_strings.clear();
        dst = &o.toks, open_dst = incomplete_dst = nullptr, space_next = false;
        if (trial) {
            ProgramFiles& pf = *program_files;
            pf.next_line = lines_from;
            pf.map.erase(pf.map.begin() + isize(map_own), pf.map.end());
            pf.line_alias.clear(), pf.taken.clear(), pf.order.clear(), pf.pushed.clear(), pf.out_at.clear();
            pf.main_lines->clear();
            lx.line_marks.clear(), lx.macro_at.clear(), lx.pasted_syms.clear(), lx.weak_vars.clear();
            exc_coro_body = exc_lib_body = false;
            macros.show_text(false);
        }
        usize ranks = program_files->order.size();
        use_marks(mark_room);
        begin_unit();
        run_files();
        end_unit();
#if FTLC_CUDA
        o.library_includes = take_library_includes();
#endif
        if (use_filter) note_output(dst->size(), 0), o.marks.assign(marks, mark_end), o.marked = true;
        o.end = in[i];
        o.order.assign(program_files->order.begin() + isize(ranks), program_files->order.end());
        rank_strings(o, u32(first_string));
    }
    void rank_strings(UnitOut& o, u32 from) {
        Vec<Pair<u32, u32>> order = o.order;
        auto by_line = [](const Pair<u32, u32>& a, const Pair<u32, u32>& b) { return a.first < b.first; };
        stable_sort(order, by_line);
        order.erase(std::unique(order.begin(), order.end(), [](const auto& a, const auto& b) { return a.first == b.first; }),
                    order.end());
        struct Key {
            u32 rank, line, col, index;
        };
        Vec<Key> keys;
        keys.reserve(copied_strings.size());
        for (auto [index, at] : copied_strings) {
            auto it = std::upper_bound(order.begin(), order.end(), at.line,
                                       [](u32 l, const Pair<u32, u32>& p) { return l < p.first; });
            keys.push_back({it == order.begin() ? 0 : it[-1].second + 1, at.line, at.col, index});
        }
        sort(keys, [](const Key& a, const Key& b) {
            return a.rank != b.rank ? a.rank < b.rank : a.line != b.line ? a.line < b.line : a.col != b.col ? a.col < b.col : a.index < b.index;
        });
        o.string_to.assign(lx.strings.size() - from, ~0u);
        u32 next = 0, other = not_copied;
        for (const Key& k : keys) o.string_to[k.index - from] = next++;
        for (u32& t : o.string_to)
            if (t == ~0u) t = other++;
        o.copied = keys.size();
    }
    bool try_unit(usize u, UnitOut& o, Vec<u32>& mark_room) {
        jmp_buf here;
        if (setjmp(here)) {
            trial_jmp = nullptr, trial_reports = nullptr;
            return false;
        }
        trial_jmp = &here, trial_reports = &o.reports;
        run_unit(u, o, mark_room);
        trial_jmp = nullptr, trial_reports = nullptr;
        ProgramFiles& pf = *program_files;
        if (o.toks.size() < o.toks.capacity() / 4) o.toks.shrink_to_fit();
        o.lines = pf.next_line - lines_from;
        o.strings.assign(std::make_move_iterator(lx.strings.begin() + isize(strings_at)), std::make_move_iterator(lx.strings.end()));
        o.map.assign(std::make_move_iterator(pf.map.begin() + isize(map_own)), std::make_move_iterator(pf.map.end()));
        o.line_alias.swap(pf.line_alias), o.taken.swap(pf.taken), o.pushed.swap(pf.pushed), o.out_at.swap(pf.out_at);
        o.main_lines.swap(*pf.main_lines);
        o.line_marks.swap(lx.line_marks), o.macro_at.swap(lx.macro_at), o.pasted.swap(lx.pasted_syms);
        o.weak.assign(lx.weak_vars.begin(), lx.weak_vars.end());
        o.coro = exc_coro_body, o.lib = exc_lib_body;
        o.first_name = trial_names->base, o.names.swap(trial_names->names);
        if (!o.names.empty()) builtin_named.clear();
        return o.ok = lx.lits.empty();
    }
    void adopt_unit(UnitOut& o, const ProgramFiles::UnitFiles& u) {
        ProgramFiles& pf = *program_files;
        u32 dl = o.line_shift = pf.next_line - lines_from;
        for (auto [n, h] : o.names) o.syms.push_back(interner().intern_hashed(n, h));
        auto name = [&](u32 s) { return s < o.first_name || o.syms.empty() ? s : o.syms[s - o.first_name]; };
        unit_base_files.push_back({pf.next_line, u.base});
        pf.unit_lines.push_back(pf.next_line);
        diag_set_unit_lines(&pf.unit_lines);
        for (LineMapEntry& e : o.map) e.first += dl, pf.map.push_back(std::move(e));
        for (auto [line, first] : o.line_alias) pf.line_alias.push_back({line + dl, first});
        for (auto [line, file] : o.taken) pf.taken.push_back({line + dl, file});
        for (auto [line, rank] : o.order) pf.order.push_back({line + dl, u32(pf.order.size())});
        pf.pushed.insert(pf.pushed.end(), o.pushed.begin(), o.pushed.end());
        for (u32 at : o.out_at) pf.out_at.push_back(u32(o.tok_at) + at);
        pf.main_lines->resize(pf.next_line, 0);
        pf.main_lines->insert(pf.main_lines->end(), o.main_lines.begin(), o.main_lines.end());
        for (LexResult::LineMark& m : o.line_marks) m.from += dl, lx.line_marks.push_back(std::move(m));
        for (SrcLoc at : o.macro_at) lx.macro_at.push_back({at.line + dl, at.col});
        for (u32 s : o.pasted) lx.pasted_syms.push_back(name(s));
        for (u64 w : o.weak) lx.weak_vars.insert(w >> 32 << 32 | name(u32(w)));
        exc_coro_body |= o.coro, exc_lib_body |= o.lib;
        pf.next_line += o.lines;
        for (Diagnostic& g : o.reports) g.loc.line += dl, diag_report(std::move(g));
    }
    void run_units_apart() {
        struct Worker {
            LexResult lx;
            ProgramFiles pf;
            Vec<Token> none;
            Vec<u8> main_lines;
            Vec<u32> marks;
            Preprocessor pp;
            explicit Worker(const Preprocessor& m)
                : pf(*m.program_files), pp(m.all, none, lx, std::make_shared<MacroTable>(m.macros)) {
                lx.includes = m.lx.includes;
                lx.strings.resize(m.strings_at);
                std::copy(m.lx.strings.begin() + isize(m.strings_own), m.lx.strings.end(), lx.strings.begin() + isize(m.strings_own));
                pf.main_lines = &main_lines;
                pp.macros.text_lx = &lx;
                pp.trial = true, pp.strict_directives = m.strict_directives;
                pp.lines_from = m.lines_from, pp.strings_at = m.strings_at, pp.map_own = pf.map.size();
                pp.start_program_files(&pf);
            }
        };
        Vec<Token>& to = *dst;
        const auto& units = program_files->units;
        const usize n = units.size(), names_each = 2048, base = to.size();
        lines_from = program_files->next_line, strings_at = u32(lx.strings.size());
        Vec<UnitOut> outs(n);
        u64 total = 0;
        Vec<u32> order = largest_first(n, [&](usize u) { return u64(file_span(units[u].root).size()); }, total);
        u32 names_at = interner().trial_room(apart_threads * names_each);
        Atomic<usize> next{0}, seats{0}, lost{0};
        parallel_team(apart_threads, apart_work, [&] {
            usize seat = seats.fetch_add(1);
            if (seat >= apart_threads) return;
            TrialNames names{names_at + u32(seat * names_each), u32(names_each), {}};
            trial_names = &names;
            Unique<Worker> w;
            for (usize k; lost.load() <= 4 + n / 8 && (k = next.fetch_add(1)) < n;) {
                if (!w) w = std::make_unique<Worker>(*this);
                UnitOut& o = outs[order[k]];
                o.toks.reserve(8192);
                if (!w->pp.try_unit(order[k], o, w->marks)) lost.fetch_add(1), static_cast<void>(w.release());
                if (!names.names.empty() || !o.names.empty()) names.names.clear(), RawLexer::forget_names();
            }
            trial_names = nullptr;
            if constexpr (skip_teardown) {
                [[maybe_unused]] Worker* kept = w.release();
            }
        });
        usize toks = base, copied = 0, others = 0, marked = 0;
        bool all_marked = true;
        Vec<u32> mark_room, in_turn;
        for (usize u = 0; u < n; ++u) {
            UnitOut& o = outs[u];
            if (u) ++toks;
            o.tok_at = toks;
            if (o.ok) {
                adopt_unit(o, units[u]);
            } else {
                usize at = program_files->out_at.size();
                o = UnitOut{};
                o.tok_at = toks;
                run_unit(u, o, mark_room);
                for (; at < program_files->out_at.size(); ++at) program_files->out_at[at] += u32(toks);
            }
#if FTLC_CUDA
            note_library_includes(o.library_includes);
#endif
            o.copied_at = copied, o.other_at = others;
            if (!o.ok)
                for (u32 t : o.string_to) in_turn.push_back(t + u32(t & not_copied ? others : copied));
            toks += o.toks.size(), copied += o.copied, others += o.string_to.size() - o.copied, marked += o.marks.size();
            all_marked &= o.marked;
        }
        const u32 first = strings_from, fixed = strings_at - first, other_from = first + u32(copied) + fixed;
        Vec<String> read(std::make_move_iterator(lx.strings.begin() + isize(strings_at)), std::make_move_iterator(lx.strings.end()));
        lx.strings.resize(strings_at);
        Vec<String> own(std::make_move_iterator(lx.strings.begin() + isize(first)), std::make_move_iterator(lx.strings.end()));
        lx.strings.resize(other_from + others);
        std::move(own.begin(), own.end(), lx.strings.begin() + isize(first + copied));
        to.reserve(toks + 1);
        prefault(to.data() + base, (toks + 1 - base) * sizeof(Token));
        to.resize(toks);
        mark_store = nullptr;
        marks = mark_end = all_marked ? static_cast<u32*>(std::malloc((marked + 1) * sizeof(u32))) : nullptr;
        Vec<usize> marks_at(n);
        for (usize u = 0; marks && u < n; ++u) marks_at[u] = usize(mark_end - marks), mark_end += outs[u].marks.size();
        static const u32 sym_tu_end = static_name("__ftl_tu_end");
        auto string_at = [&](u32 r) { return r & not_copied ? other_from + (r & ~not_copied) : first + r; };
        for (usize k = 0; k < read.size(); ++k) lx.strings[string_at(in_turn[k])] = std::move(read[k]);
#if FTLC_CUDA
        lx.several_units |= n > 1;
#endif
        order = largest_first(n, [&](usize u) { return u64(outs[u].toks.size()); }, total);
        parallel_for(order, total / 4 * work_ns, [&](u32 u) {
            UnitOut& o = outs[u];
            auto string_to = [&](u32 s) {
                if (s < first) return s;
                if (s < strings_at) return s + u32(copied);
                if (!o.ok) return string_at(in_turn[s - strings_at]);
                u32 r = o.string_to[s - strings_at];
                return string_at(r + u32(r & not_copied ? o.other_at : o.copied_at));
            };
            for (usize k = 0; k < o.strings.size(); ++k) lx.strings[string_to(strings_at + u32(k))] = std::move(o.strings[k]);
            Token* d = to.data() + o.tok_at;
            if (u) {
                Token t = outs[u - 1].end;
                t.line += outs[u - 1].line_shift;
                t.kind = Tok::Ident, t.sym = sym_tu_end, t.line_start = true, t.space = false;
                d[-1] = t;
            }
            for (Token t : o.toks) {
                if (t.line >= lines_from) t.line += o.line_shift;
                if (t.kind == Tok::Ident) {
                    if (t.sym >= o.first_name && !o.syms.empty()) t.sym = o.syms[t.sym - o.first_name];
                } else if (t.kind == Tok::StrLit || t.kind == Tok::PPNumber || t.kind == Tok::EmbedLit) {
                    t.str = string_to(t.str);
                }
                if (t.spelling) t.spelling = string_to(t.spelling - 1) + 1;
                *d++ = t;
            }
            for (usize k = 0; marks && k < o.marks.size(); ++k) marks[marks_at[u] + k] = o.marks[k] + u32(o.tok_at);
            Vec<Token>().swap(o.toks);
        });
        Token end = outs[n - 1].end;
        end.line += outs[n - 1].line_shift;
        to.push_back(end);
        dst = &to;
        if constexpr (skip_teardown) new (arena().alloc(sizeof(Vec<UnitOut>))) Vec<UnitOut>(std::move(outs));
    }
    const Vec<u8>* unit_langs = nullptr;
    usize unit = 0;
    bool lib_cxx = false;
    bool assert_off_named = false;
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
        unit_read_of.note(read_file[read], read);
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
                unit_read_of.note(read_file[c.read], c.read);
            } else {
                unit_change(c.sym);
                set_def_read(c.sym, c.read);
                if (c.kind) macros[c.sym] = c.m, note_macro(c.sym), note_shadow(c.sym);
                else macros.erase(c.sym);
            }
        }
        --replaying;
    }
#if FTLC_CUDA
    struct ReadSet {
        Vec<Pair<u32, u64>> words;
        explicit ReadSet(u32 n) : words{{n / 64, u64{1} << (n & 63)}} {}
        bool contains(u32 n) const {
            auto it = std::ranges::lower_bound(words, n / 64, {}, &Pair<u32, u64>::first);
            return it != words.end() && it->first == n / 64 && (it->second >> (n & 63) & 1);
        }
        void take_new(ReadSet& from) {
            Vec<Pair<u32, u64>> added;
            usize i = 0, kept = 0;
            for (auto [at, bits] : from.words) {
                while (i < words.size() && words[i].first < at) ++i;
                if (i < words.size() && words[i].first == at) {
                    u64 had = exchange(words[i].second, words[i].second | bits);
                    bits &= ~had;
                } else {
                    added.push_back({at, bits});
                }
                if (bits) from.words[kept++] = {at, bits};
            }
            from.words.resize(kept);
            if (added.empty()) return;
            usize mid = words.size();
            words.insert(words.end(), added.begin(), added.end());
            std::inplace_merge(words.begin(), words.begin() + mid, words.end(),
                               [](auto& a, auto& b) { return a.first < b.first; });
        }
        void name_own(u32 n) {
            if (!contains(0)) return;
            if (!(words[0].second &= ~u64{1})) words.erase(words.begin());
            ReadSet own(n);
            take_new(own);
        }
        bool all(auto&& f) const {
            for (auto [at, bits] : words)
                for (; bits; bits &= bits - 1)
                    if (!f(at * 64 + u32(std::countr_zero(bits)))) return false;
            return true;
        }
    };
#endif
    struct Dep {
#if FTLC_CUDA
#else
        u32 sym;
        u32 via;
#endif
#if FTLC_CUDA
        u32 sym, value;
        bool cond;
        ReadSet vias;
#else
        String value;
#endif
    };
    struct FileRead {
        Vec<u32> ctx;
        Vec<Dep> deps;
        u32 n;
        Vec<u32> own;
    };
    struct IdSet {
        Vec<u64> bits;
        bool contains(u32 id) const { return id / 64 < bits.size() && (bits[id / 64] >> (id & 63) & 1); }
        void insert(u32 id) {
            if (id / 64 >= bits.size()) bits.resize(id / 64 + 8, 0);
            bits[id / 64] |= u64{1} << (id & 63);
        }
    };
    struct UnitReads {
        Vec<u32> read;
        u32 of(u32 file) const { return file < read.size() ? read[file] : 0; }
        u32& operator[](u32 file) {
            if (file >= read.size()) read.resize(file + 64, 0);
            return read[file];
        }
        void note(u32 file, u32 n) {
            if (u32& r = (*this)[file]; !r) r = n;
        }
        void clear() { std::ranges::fill(read, 0); }
    };
    struct OpenRead {
        UnorderedSet<u32> defined, expanded, unsure;
        IdSet included;
        Vec<Dep> deps;
#if FTLC_CUDA
        UnorderedMap<u32, Vec<u32>> deps_of;
#else
        UnorderedMap<u64, Vec<String>> dep_keys;
#endif
        u32 n, log_from;
        usize frame, cond;
        Vec<u32> ctx;
        bool kept;
        i64 counter;
        usize state_from = 0;
        UnorderedMap<u32, Pair<u32, u32>> was;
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
    UnitReads unit_read_of;
    Vec<Vec<u32>> read_order;
    Vec<u32> walked_at;
    UnorderedSet<u32> unit_files, unit_reads_all;
    UnorderedMap<u32, u32> read_after;
    usize unit_out_from = 0;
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
    bool same_macro(const Macro& a, const Macro& b) const {
        if (a.function_like != b.function_like || a.variadic != b.variadic || a.params != b.params || a.body.size() != b.body.size())
            return false;
        for (usize k = 0; k < a.body.size(); ++k) {
            const Token &x = a.body[k], &y = b.body[k];
            if (x.kind != y.kind || x.space != y.space) return false;
            if (x.kind == Tok::StrLit ? lx.strings[x.str] != lx.strings[y.str] || x.suffix != y.suffix
                                      : !(x.suffix == y.suffix && x.spelling == y.spelling && x.ival == y.ival) && spell(x) != spell(y))
                return false;
        }
        return true;
    }
    u32 macro_state(u32 sym) const {
        const Macro* m = macros.find(sym);
        return m ? m->serial : ~0u;
    }
    void note_define(u32 sym) {
        if (open_reads.empty()) return;
        u32 s = macro_state(sym), at = u32(read_file.size());
        for (OpenRead& r : open_reads) r.was.try_emplace(sym, s, at);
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
#if !FTLC_CUDA
    void note_dep(u32 sym, const String& value, u32 via = 0, u32 from = 0) {
#endif
#if FTLC_CUDA
    void note_dep(u32 sym, const String& value) {
#endif
        u32 d = sym < def_read.size() ? def_read[sym] : 0;
#if FTLC_CUDA
        if (u32 m = d & ~text_bit; m && m != open_reads.back().n && value != "\x01" && value != "\x03")
#else
        if (u32 m = d & ~text_bit; m && !via && m != open_reads.back().n && value != "\x01" && value != "\x03")
#endif
            if (auto [at, fresh] = used_at.try_emplace(u64{m} << 32 | sym, 0); fresh || used_from[m][at->second].value != value)
                at->second = u32(used_from[m].size()), used_from[m].push_back({String(value), sym, serial_of(sym)});
#if FTLC_CUDA
        add_dep(sym, interner().intern(value), false, ReadSet(0));
    }
    void add_dep(u32 sym, u32 value, bool cond, ReadSet vias, u32 from = 0) {
        u32 d = sym < def_read.size() ? def_read[sym] : 0;
#endif
        for (u32 a = d & ~text_bit; from && a; a = read_parent[a])
            if (a == from) d = 0;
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
        for (OpenRead& r : open_reads)
            if (r.unsure.contains(sym)) r.kept = false;
#if FTLC_CUDA
        for (usize k = open_reads.size(); k-- > 0 && !vias.words.empty();) {
#else
        for (usize k = open_reads.size(); k-- > 0;) {
#endif
            OpenRead& r = open_reads[k];
            u32 o = r.defined.contains(sym) ? ~0u : own(r);
            if (o == ~0u) return;
#if !FTLC_CUDA
            bool cond = o && !via && !value.starts_with('\x06');
            u32 w = cond ? o : via;
            Vec<String>& noted = r.dep_keys[u64{sym} << 32 | w];
#endif
#if FTLC_CUDA
            const bool counter = sym == builtin_syms[BCounter], after = o && !cond && vias.contains(0);
            const u32 known = counter ? interner().intern(std::to_string(r.counter)) : value;
            Dep& e = dep_of(r, sym, known, !counter && (cond || after));
            if (after) {
                ReadSet first(o);
                e.vias.take_new(first);
                if (first.words.empty()) return;
            } else {
                e.vias.take_new(vias);
            }
            vias.name_own(r.n);
#else
            String v = sym == builtin_syms[BCounter] ? std::to_string(r.counter) : cond ? "\x06" + value : value;
            if (std::ranges::contains(noted, v)) return;
            noted.push_back(v), r.deps.push_back({sym, w, v});
            if (!via) via = r.n;
#endif
        }
    }
#if FTLC_CUDA
    Dep& dep_of(OpenRead& r, u32 sym, u32 value, bool cond) {
        Vec<u32>& of = r.deps_of[sym];
        for (u32 k : of)
            if (r.deps[k].value == value && r.deps[k].cond == cond) return r.deps[k];
        of.push_back(u32(r.deps.size()));
        ReadSet none(0);
        none.words.clear();
        return r.deps.emplace_back(sym, value, cond, std::move(none));
    }
#endif
    void note_tests(usize j, bool def_only, bool ifndef = false) {
        static const u32 s_define = static_name("define"), s_endif = static_name("endif");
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
#if !FTLC_CUDA
        return std::ranges::all_of(deps, [&](const Dep& d) {
#endif
#if FTLC_CUDA
        return std::ranges::all_of(deps, [&](const Dep& d) { return dep_holds(d, n); });
    }
    bool dep_holds(const Dep& d, u32 n) const {
        const bool unneeded = d.vias.all([&](u32 via) {
            bool has = via && unit_read_of.of(read_file[via]);
            return d.cond ? !has : has && !branch_guarded(read_file[via]);
#else
            bool cond = d.value.starts_with('\x06'), has = d.via && unit_read_of.of(read_file[d.via]);
            if (cond ? !has : has && !branch_guarded(read_file[d.via])) return true;
            String v = d.sym == builtin_syms[BCounter] ? std::to_string(next_counter) : value_of(d.sym);
            StringView want = StringView(d.value).substr(cond);
            if (want == "\x03") return v == "\x01" || v == first_value(n, d.sym);
            return v == want || (want == "\x02" && v != "\x01");
#endif
        });
#if FTLC_CUDA
        if (unneeded) return true;
        String v = d.sym == builtin_syms[BCounter] ? std::to_string(next_counter) : value_of(d.sym);
        StringView want = interner().name(d.value);
        if (want == "\x03") return v == "\x01" || v == first_value(n, d.sym);
        return v == want || (want == "\x02" && v != "\x01");
#endif
    }
    bool has_pragma_once(u32 file) {
        u32 id = program_files->id[file];
        if (pragma_once.size() <= id) pragma_once.resize(program_files->id_file.size(), 0);
        if (!pragma_once[id]) {
            static const u32 s_pragma = static_name("pragma"), s_once = static_name("once");
            TokenSpan s = file_span(file);
            pragma_once[id] = 1;
#if FTLC_CUDA
            for (usize k = 0; k + 2 < s.size() && pragma_once[id] == 1; ++k)
#else
            for (usize k = 0; k + 2 < s.size(); ++k)
#endif
                if (s[k].kind == Tok::Hash && s[k].line_start && name_sym(s[k + 1]) == s_pragma && s[k + 2].kind == Tok::Ident
                    && s[k + 2].sym == s_once && !s[k + 2].line_start)
                    pragma_once[id] = 2;
        }
        return pragma_once[id] == 2;
    }
    u8 static_words(const Token* t, usize n) const {
        u8 r = 0;
        for (usize k = 0; k < n; ++k)
            if (t[k].kind == Tok::KwConst || t[k].kind == Tok::KwConstexpr) return 0;
            else if (t[k].kind == Tok::KwStatic) r = 1;
            else if (r && (t[k].kind == Tok::Semi || t[k].kind == Tok::Assign)) r = 2;
            else if (r && t[k].kind == Tok::LBrace) return 0;
        return r;
    }
    static bool opens_unnamed(const Token* t, usize n) {
        for (usize k = 0; k < n; ++k)
            if (t[k].kind == Tok::KwNamespace && (k + 1 == n || t[k + 1].kind == Tok::LBrace)) return true;
        return false;
    }
#if FTLC_CUDA
    bool of_own_file(u32 file) { return Own::is_own(StringView(map_file(program_files->first_line[file]))); }
#endif
    Vec<u8> file_state;
    u8 file_state_of(u32 file) {
        u32 id = program_files->id[file];
        if (file_state.size() <= id) file_state.resize(program_files->id_file.size(), 0);
#if FTLC_CUDA
        if (!file_state[id]) file_state[id] = token_state(file_span(file), nullptr, of_own_file(file));
#else
        if (!file_state[id]) file_state[id] = token_state(file_span(file));
#endif
        return file_state[id];
    }
#if FTLC_CUDA
    u8 token_state(TokenSpan s, bool* internal = nullptr, bool ours = false) {
#else
    u8 token_state(TokenSpan s, bool* internal = nullptr) {
#endif
        static const u32 s_define = interner().intern("define");
#if FTLC_CUDA
        static const u32 device_words[] = {static_name("__device__"), static_name("__constant__"),
                                           static_name("__managed__")};
        static const u32 variable_words[] = {static_name("__constant__"), static_name("__managed__")};
        static const u32 attribute_words[] = {static_name("__align__"), static_name("__attribute__"),
                                              static_name("__declspec"), S_alignas, S_decltype, S___typeof__};
        constexpr u8 of_device = 4;
        const auto words_of = [&](const Token* t, usize n) {
            const auto names_device = [&](const Token& x) {
                return x.kind == Tok::Ident && contains(device_words, x.sym);
            };
            return u8(static_words(t, n) | (Cuda::on() && std::any_of(t, t + n, names_device) ? of_device : 0));
        };
#endif
        UnorderedMap<u32, u8> here;
        UnorderedSet<u32> unnamed_here;
        bool unnamed = false;
        Vec<u8> braces;
#if FTLC_CUDA
        usize inside = 0, parens = 0, brackets = 0;
        bool is_static = false, is_const = false, is_extern = false, is_variable = false, shared = false, tmpl = false;
        bool call = false, ns = false, init = false, on_device = false, in_static = false, first = true;
        auto fresh = [&] {
            is_static = is_const = shared = tmpl = call = ns = init = on_device = is_extern = is_variable = false;
            parens = brackets = 0, first = true;
        };
        const auto macro_of = [&](u32 sym) { return needs_expansion_check(sym) ? macros.find(sym) : nullptr; };
        const auto is_macro = [&](const Token& x) {
            return x.kind == Tok::Ident && (here.contains(x.sym) || macro_of(x.sym));
        };
        const auto opens_parameters = [&](usize k) {
            if (!k || parens || brackets || is_variable || s[k - 1].kind == Tok::RParen) return false;
            if (k + 1 < s.size() && (begins_value(s[k + 1].kind) || is_macro(s[k + 1]))) return false;
            return !is_macro(s[k - 1]) && !(s[k - 1].kind == Tok::Ident && contains(attribute_words, s[k - 1].sym));
        };
#else
        usize inside = 0, parens = 0;
        bool is_static = false, is_const = false, call = false, ns = false, in_static = false, first = true, init = false;
        bool shared = false, tmpl = false;
        auto fresh = [&] { is_static = is_const = shared = tmpl = call = ns = init = false, parens = 0, first = true; };
#endif
        for (usize k = 0; k < s.size(); ++k) {
            Tok t = s[k].kind;
            if (t == Tok::Hash && s[k].line_start) {
                usize at = k;
                while (k + 1 < s.size() && !s[k + 1].line_start) ++k;
                if (k >= at + 3 && s[at + 2].kind == Tok::Ident && s[at + 1].kind == Tok::Ident && s[at + 1].sym == s_define) {
#if FTLC_CUDA
                    here[s[at + 2].sym] = words_of(&s[at + 3], k - at - 2);
#else
                    if (u8 w = k > at + 3 ? static_words(&s[at + 3], k - at - 2) : 0) here[s[at + 2].sym] = w;
#endif
                    if (opens_unnamed(&s[at + 3], k - at - 2)) unnamed_here.insert(s[at + 2].sym);
                }
                continue;
            }
            if (t == Tok::Ident && !unnamed) {
#if FTLC_CUDA
                const Macro* m = macro_of(s[k].sym);
#else
                const Macro* m = needs_expansion_check(s[k].sym) ? macros.find(s[k].sym) : nullptr;
#endif
                unnamed = (m && opens_unnamed(m->body.data(), m->body.size()))
                       || (!unnamed_here.empty() && unnamed_here.contains(s[k].sym));
            }
            if (t == Tok::Ident && !inside) {
                u8 w = 0;
                if (auto h = here.find(s[k].sym); h != here.end()) w = h->second;
#if FTLC_CUDA
                else if (const Macro* m = macro_of(s[k].sym))
                    w = words_of(m->body.data(), m->body.size());
                is_variable |= Cuda::on() && contains(variable_words, s[k].sym);
                on_device |= w & of_device || (Cuda::on() && contains(device_words, s[k].sym));
                w &= ~of_device;
#else
                else if (const Macro* m = needs_expansion_check(s[k].sym) ? macros.find(s[k].sym) : nullptr)
                    w = static_words(m->body.data(), m->body.size());
#endif
                if (w == 2) return 2;
                is_static |= w == 1;
            }
#if FTLC_CUDA
            is_extern |= t == Tok::KwExtern;
#endif
            if (t == Tok::KwNamespace && k + 1 < s.size() && s[k + 1].kind == Tok::LBrace) unnamed = true;
            if (t == Tok::KwNamespace || (t == Tok::KwExtern && first)) ns = true;
            else if (t == Tok::KwStatic) is_static = true;
            else if (t == Tok::KwInline || t == Tok::KwTemplate) shared = true, tmpl |= t == Tok::KwTemplate;
            else if (t == Tok::KwConst || t == Tok::KwConstexpr) is_const = true;
            else if (t == Tok::Star && !init) is_const = false;
            else if (t == Tok::Comma && parens == 0) init = false;
#if FTLC_CUDA
            else if (t == Tok::LParen) call |= opens_parameters(k), ++parens;
#else
            else if (t == Tok::LParen) call = true, ++parens;
#endif
            else if (t == Tok::RParen && parens) --parens;
#if FTLC_CUDA
            else if (t == Tok::LBrack) ++brackets;
            else if (t == Tok::RBrack && brackets) --brackets;
#endif
            first = false;
            if (t == Tok::Assign && parens == 0) init = true;
            if (init && t == Tok::Assign && !inside && is_const && !shared && k + 1 < s.size() && s[k + 1].kind == Tok::LBrack)
                return 2;
            bool ends = t == Tok::Semi || (parens == 0 && (t == Tok::Assign || t == Tok::LBrace));
            if (internal && ends && is_static && call && t == Tok::LBrace && !inside) *internal = true;
            if (ends && is_static && !is_const && !(call && t == Tok::LBrace) && (!inside || in_static)) return 2;
#if !FTLC_CUDA
            if (ends && is_static && tmpl && !call && !inside) return 2;
#endif
#if FTLC_CUDA
            if (ends && on_device && !is_extern && !is_const && !call) return 2;
            if (ends && is_static && tmpl && !call && !inside) return 2;
            if (inside && in_static && !ours && lex_options.cxx
#else
            if (inside && in_static && lex_options.cxx
#endif
                && (t == Tok::KwStruct || t == Tok::KwClass || t == Tok::KwEnum || (t == Tok::Ident && s[k].sym == S_union)
                    || (t == Tok::LBrack && s[k - 1].kind != Tok::Ident && s[k - 1].kind != Tok::RBrack && s[k - 1].kind != Tok::RParen)))
                return 2;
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
        if (internal) *internal |= unnamed;
        return unnamed ? 3 : 1;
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
        const Token *p = dst->data() + plain_from, *e = dst->data() + dst->size();
        plain_from = dst->size();
        for (; p < e; ++p) {
            const Token& t = *p;
            if (t.kind != Tok::Ident) continue;
            if (t.sym < plain_seen.size() && plain_seen[t.sym] == n) continue;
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
#if FTLC_CUDA
    struct Declared {
        u32 name;
        bool internal;
        bool function;
        u64 text;
        u64 scope;
        usize from, to;
    };
    struct FileText {
        u32 read = 0;
        int angles = 0;
        Vec<Pair<usize, usize>> parts;
        usize part = 0, at = 0;
        enum Brace : u8 { Scope, Unnamed, Enumerators, Body };
        Vec<Brace> braces;
        Vec<u64> scopes;
        usize parens = 0, bodies = 0, unnamed = 0, first = 0, from = SIZE_MAX;
        struct Statement {
            bool scope = false, enumeration = false, alias = false;
            bool is_static = false, constant = false, shared = false;
            bool value = false, bases = false, params = false, named = false;
            u64 text = fnv_seed;
        } now;
        u64 digest = fnv_seed;
        Vec<Declared> declares;
        UnorderedSet<u32> names;
        void end_statement(usize to) {
            for (; first < declares.size(); ++first) {
                declares[first].text = now.text;
                declares[first].from = from;
                declares[first].to = to;
            }
            now = {}, from = SIZE_MAX;
        }
    };
    struct ReadText {
        u32 unit = 0;
        bool listed = false, open = false;
        usize at = 0, reads = 0;
        FileText text;
        Vec<u32> mentions;
    };
    Vec<ReadText> read_text{1};
    struct UnitText {
        FileText own;
        Vec<u32> reads;
        UnorderedMap<u32, u32> read_at;
        usize place(u32 read) const {
            auto it = read_at.find(read);
            return it == read_at.end() ? SIZE_MAX : it->second;
        }
    };
    Vec<UnitText> unit_text{1};
    Vec<Vec<u32>> reads_of;
    UnorderedMap<u32, Vec<u32>> declared_in;
    usize reads_scanned = 0;
    usize part_from = 0;
    void end_part() {
        FileText& f = open_reads.empty() ? unit_text.back().own : read_text[open_reads.back().n].text;
        if (part_from < dst->size()) f.parts.push_back({part_from, dst->size()});
        part_from = dst->size();
    }
    const FileText& scanned(FileText& f) {
        for (; f.part < f.parts.size(); ++f.part, f.at = 0) {
            const auto [from, to] = f.parts[f.part];
            for (usize k = max(f.at, from); k < to; ++k)
                scan(f, k, k > from ? (*dst)[k - 1] : Token{}, k + 1 < to ? (*dst)[k + 1] : Token{});
        }
        return f;
    }
    static bool declares_name(const FileText& f, const Token& token, const Token& before, const Token& after) {
        static const u32 s_union = static_name("union"), s_final = static_name("final");
        const FileText::Statement& now = f.now;
        const Tok b = before.kind, next = after.kind;
        if (!f.braces.empty() && f.braces.back() == FileText::Enumerators) return b == Tok::LBrace || b == Tok::Comma;
        const bool tag = b == Tok::KwStruct || b == Tok::KwClass || b == Tok::KwEnum
            || (b == Tok::Ident && before.sym == s_union);
        if (tag && next == Tok::Semi) return false;
        if (tag && (next == Tok::Lt || (next == Tok::Ident && after.sym == s_final))) return true;
        const bool ends = next == Tok::LParen || next == Tok::LBrack || next == Tok::LBrace || next == Tok::RBrace
            || next == Tok::Assign || next == Tok::Semi || next == Tok::Comma || next == Tok::Colon;
        if (!ends || b == Tok::KwNamespace || b == Tok::ColonColon || now.bases || now.params) return false;
        return !now.value || (b == Tok::Comma && !now.alias);
    }
    void scan(FileText& f, usize at, const Token& before, const Token& after) {
        static const UnorderedSet<u32> no_names = [] {
            UnorderedSet<u32> v;
            for (const char* n : {"decltype", "__attribute__", "__declspec", "_Pragma", "alignas", "_Alignas",
                                  "requires", "operator", "asm", "__asm__", "static_assert", "_Static_assert",
                                  "typeof", "__typeof__", "explicit"})
                v.insert(static_name(n));
            return v;
        }();
        const Token& token = (*dst)[at];
        const Tok t = token.kind, next = after.kind;
        const u64 value = t == Tok::StrLit || t == Tok::PPNumber ? fnv1a(lx.strings[token.str]) : u64(token.ival) << 8;
        for (u64* h : {&f.now.text, &f.digest}) *h = (*h ^ u64(t) ^ value) * 1099511628211ULL;
        FileText::Statement& now = f.now;
        f.from = min(f.from, at);
        const bool named = std::exchange(now.named, false);
        auto opens_angle = [&] {
            if (t != Tok::Lt || f.bodies || (now.value && now.enumeration)) return false;
            return before.kind == Tok::KwTemplate || (before.kind == Tok::Ident && !no_names.contains(before.sym));
        };
        if (t == Tok::LParen) {
            now.params |= !f.parens++ && named;
        } else if (t == Tok::RParen) {
            f.parens -= f.parens > 0;
        } else if (f.parens) {
        } else if (f.angles || opens_angle()) {
            f.angles = t == Tok::Semi ? 0 : max(f.angles + angle_nesting(t), 0);
            if (t == Tok::Semi) f.end_statement(at);
        } else if (t == Tok::LBrace) {
            const bool scope = !f.bodies && now.scope;
            const FileText::Brace brace = scope && before.kind == Tok::KwNamespace ? FileText::Unnamed
                : scope                                                            ? FileText::Scope
                : !f.bodies && now.enumeration                                     ? FileText::Enumerators
                                                                                   : FileText::Body;
            f.braces.push_back(brace);
            f.bodies += brace == FileText::Body, f.unnamed += brace == FileText::Unnamed;
            if (scope) {
                const bool transparent = now.shared || brace == FileText::Unnamed;
                f.scopes.push_back((f.scopes.empty() ? 0 : f.scopes.back()) ^ (transparent ? 0 : now.text));
                f.end_statement(at);
            }
        } else if (t == Tok::RBrace) {
            const FileText::Brace b = f.braces.empty() ? FileText::Scope : take_back(f.braces);
            f.bodies -= b == FileText::Body, f.unnamed -= b == FileText::Unnamed;
            if (b <= FileText::Unnamed && !f.scopes.empty()) f.scopes.pop_back();
            if (b == FileText::Enumerators) now.enumeration = false;
            else if (b != FileText::Body || (!f.bodies && now.params)) f.end_statement(at);
        } else if (f.bodies) {
        } else if (t == Tok::Semi) {
            f.end_statement(at);
        } else if (t == Tok::Assign) {
            now.value = true;
        } else if (t == Tok::Colon) {
            now.bases = !now.enumeration;
        } else if (t == Tok::KwStatic) {
            now.is_static = true;
        } else if (t == Tok::KwConst || t == Tok::KwConstexpr) {
            now.constant = true;
        } else if (t == Tok::KwInline) {
            now.shared = true;
        } else if (t == Tok::KwUsing) {
            now.alias = true;
        } else if (t == Tok::KwNamespace || t == Tok::KwExtern) {
            now.scope = true, now.shared |= t == Tok::KwExtern;
        } else if (t == Tok::KwEnum) {
            now.enumeration = true;
        } else if (t == Tok::Ident && !no_names.contains(token.sym)) {
            if (!declares_name(f, token, before, after)) return;
            now.named = true;
            if (f.names.insert(token.sym).second) declared_in[token.sym].push_back(f.read);
            const bool function = next == Tok::LParen;
            const bool internal = f.unnamed || now.is_static || (now.constant && !now.shared && !function);
            f.declares.push_back({token.sym, internal, function, 0, f.scopes.empty() ? 0 : f.scopes.back(), at, at});
        }
    }
    const Vec<u32>& mentions_of(u32 n) {
        Vec<u32>& v = read_text[n].mentions;
        if (read_text[n].listed) return v;
        read_text[n].listed = !read_text[n].open, v.clear();
        for (const auto& [from, to] : read_text[n].text.parts)
            for (usize k = from; k < to; ++k)
                if ((*dst)[k].kind == Tok::Ident) v.push_back((*dst)[k].sym);
        if (auto it = reads_inside.find(n); it != reads_inside.end())
            for (u32 m : it->second) {
                const Vec<u32>& in = mentions_of(m);
                v.insert(v.end(), in.begin(), in.end());
            }
        sort(v);
        v.erase(std::unique(v.begin(), v.end()), v.end());
        return v;
    }
    struct Place {
        UnitText& unit;
        usize own, reads;
        u32 n;
    };
    Place place_of(u32 n) {
        const ReadText& r = read_text[n];
        UnitText& u = unit_text[r.unit];
        const Vec<Declared>& own = scanned(u.own).declares;
        const auto first = std::ranges::partition_point(own, [&](const Declared& d) { return d.from < r.at; });
        return {u, usize(first - own.begin()), r.reads, n};
    }
    bool includes(u32 m, const Place& p) const {
        if (!p.n) return read_text[m].open;
        u32 n = read_parent[p.n];
        while (n && n != m) n = read_parent[n];
        return n;
    }
    void scan_readings() {
        for (; reads_scanned < read_text.size(); ++reads_scanned) scanned(read_text[reads_scanned].text);
        if (!open_reads.empty()) reads_scanned = open_reads[0].n;
    }
    bool names_differ(const Place& a, const Place& b, u32 n, auto&& found) {
        const Vec<u32>* mentions = nullptr;
        auto mentioned = [&](u32 name) {
            if (!mentions) mentions = &mentions_of(n);
            return std::ranges::binary_search(*mentions, name);
        };
        auto check = [&](u32 name) { return mentioned(name) && found(name); };
        const Vec<Declared> &own = scanned(a.unit.own).declares, &its = scanned(b.unit.own).declares;
        auto differs = [&](const Declared& d) {
            auto same = [&](const Declared& e) {
                const bool overloads = d.function && !d.internal && e.function && !e.internal;
                return e.name != d.name || e.scope != d.scope || e.text == d.text || overloads;
            };
            if (!std::all_of(its.begin(), its.begin() + isize(b.own), same)) return true;
            bool found = false;
            scan_readings();
            for (u32 r : declared_in[d.name])
                if (r && b.unit.place(r) < b.reads) {
                    if (!std::ranges::all_of(read_text[r].text.declares, same)) return true;
                    found = true;
                }
            return d.internal && !found
                && std::none_of(its.begin(), its.begin() + isize(b.own),
                                [&](const Declared& e) { return e.name == d.name; });
        };
        for (usize k = 0; k < a.own; ++k)
            if (mentioned(own[k].name) && differs(own[k]) && found(own[k].name)) return true;
        for (usize k = 0, j = 0; k < a.reads; ++k) {
            const u32 m = a.unit.reads[k];
            if (j < b.reads && b.unit.reads[j] == m) {
                ++j;
                continue;
            }
            if (const usize at = b.unit.place(m); at < b.reads) {
                j = at + 1;
                continue;
            }
            u32 x = 0;
            for (u32 r : reads_of[read_file[m]])
                if (b.unit.place(r) < b.reads) x = r;
            const Vec<Declared>& names = scanned(read_text[m].text).declares;
            if (x) {
                if (std::ranges::any_of(other_names(m, x), check)) return true;
            } else {
                const bool around = includes(m, a);
                auto other = [&](const Declared& d) {
                    if ((!d.internal && !around) || !mentioned(d.name)) return false;
                    return (d.internal || differs(d)) && found(d.name);
                };
                if (std::ranges::any_of(names, other)) return true;
            }
        }
        return false;
    }
    struct OtherNames {
        UnorderedSet<u32> other;
        UnorderedSet<u64> texts;
        usize compared = 0;
        bool closed = false;
        Vec<u32> names;
    };
    UnorderedMap<u64, OtherNames> other_names_;
    const Vec<u32>& other_names(u32 m, u32 x) {
        const u64 pair = u64{m} << 32 | x;
        auto key = [](const Declared& d) { return (d.text * 31 + d.name) * 31 + d.scope; };
        const FileText &a = scanned(read_text[m].text), &b = scanned(read_text[x].text);
        if (!other_names_.contains(pair)) {
            OtherNames o;
            other_names_[pair];
            auto take = [&](u32 name) { return o.other.insert(name), false; };
            names_differ(place_of(m), place_of(x), x, take), names_differ(place_of(x), place_of(m), x, take);
            for (const Declared& d : b.declares) o.texts.insert(key(d));
            other_names_[pair] = std::move(o);
        }
        OtherNames& o = other_names_[pair];
        for (; o.compared < a.first; ++o.compared) {
            const Declared& d = a.declares[o.compared];
            const bool alone = !o.texts.erase(key(d));
            bool differs = alone && (d.internal || b.names.contains(d.name));
            if (!alone && !o.other.empty() && (d.internal || !d.function))
                differs = std::any_of(dst->begin() + isize(d.from), dst->begin() + isize(d.to), [&](const Token& t) {
                    return t.kind == Tok::Ident && o.other.contains(t.sym);
                });
            if (differs) o.names.push_back(d.name), o.other.insert(d.name);
        }
        if (!read_text[m].open && !o.closed) {
            o.closed = true;
            for (const Declared& d : b.declares)
                if (o.texts.contains(key(d)) && (d.internal || a.names.contains(d.name))) o.names.push_back(d.name);
            o.texts = {}, o.other = {};
        }
        return o.names;
    }
    bool of_own_header(u32 n) const {
        const u32 first_line = program_files->first_line[program_files->id_file[read_file[n]]];
        return Own::is_own(StringView(map_file(first_line)));
    }
    bool same_names(u32 n) {
        const u32 unit = read_text[n].unit;
        if (unit + 1 == unit_text.size() || of_own_header(n)) return true;
        end_part();
        UnitText& here = unit_text.back();
        const Place now{here, scanned(here.own).declares.size(), here.reads.size(), 0}, then = place_of(n);
        auto any = [](u32) { return true; };
        return !names_differ(now, then, n, any) && !names_differ(then, now, n, any);
    }
#endif
    u32 unit_out_line() const {
        static const u32 mark = static_name("__ftl_support");
        auto is_mark = [&](usize k) { return (*dst)[k].kind == Tok::Ident && (*dst)[k].sym == mark; };
        usize k = dst->size();
        while (k > unit_out_from) {
            if (!is_mark(k - 1)) return (*dst)[k - 1].line;
            for (--k; k > unit_out_from && !is_mark(k - 1);) --k;
            if (k > unit_out_from) --k;
        }
        return 0;
    }
    void have_read(u32 n) {
        Vec<u32> work{n};
        u32 line = ~0u;
        while (!work.empty()) {
            u32 m = take_back(work);
            if (u32 u = unit_read_of.of(read_file[m]); m != n && u && u != m) continue;
            if (!unit_reads_all.insert(m).second) continue;
#if FTLC_CUDA
            UnitText& u = unit_text.back();
            u.read_at[m] = u32(u.reads.size()), u.reads.push_back(m);
#endif
            if (line == ~0u) line = unit_out_line();
            if (line) read_after[m] = line;
            if (auto it = reads_inside.find(m); it != reads_inside.end()) work.insert(work.end(), it->second.begin(), it->second.end());
        }
    }
    void unsure_after(u32 sym, u32 n) {
        usize upto = open_reads.size();
        for (; upto; --upto)
            if (auto w = open_reads[upto - 1].was.find(sym); w != open_reads[upto - 1].was.end() && w->second.second <= n) break;
        for (usize k = 0; k < upto; ++k) open_reads[k].unsure.insert(sym), open_reads[k].expanded.erase(sym);
    }
    UnorderedMap<u32, Vec<Pair<u32, u32>>> read_net;
    void unsure_from(u32 n) {
        if (open_reads.empty()) return;
        if (auto it = read_net.find(n); it != read_net.end())
            for (auto [sym, s] : it->second)
                if (macro_state(sym) != s) unsure_after(sym, ~0u);
    }
    void share_read(u32 n) {
        if (!open_reads.empty()) reads_inside[open_reads.back().n].push_back(n);
        have_read(n);
        if (auto d = open_reads.empty() ? read_deps.end() : read_deps.find(n); d != read_deps.end())
#if FTLC_CUDA
            for (const Dep& e : d->second) {
                ReadSet vias = e.vias;
                vias.name_own(n);
                add_dep(e.sym, e.value, e.cond, std::move(vias), n);
            }
#else
            for (const Dep& e : d->second) note_dep(e.sym, e.value, e.via ? e.via : n, n);
#endif
        bool top = cond_now() == 0;
        if (!open_reads.empty() && top) read_nested[open_reads.back().n].push_back(n);
        ++share_stamp;
        for (u32 m : nested_order(n)) {
            u32 file = read_file[m];
            if (file >= walked_at.size()) walked_at.resize(file + 64, 0);
            if (u32& u = unit_read_of[file]; !u) u = m, walked_at[file] = share_stamp;
            else if (walked_at[file] == share_stamp) u = m;
            for (OpenRead& r : open_reads) r.included.insert(file);
            if (top && unit_reads.contains(m)) once[file] = 1;
        }
    }
    const Vec<u32>& nested_order(u32 n) {
        if (n >= read_order.size()) read_order.resize(read_file.size());
        Vec<u32>& post = read_order[n];
        if (!post.empty()) return post;
        share_seen.resize(read_file.size());
        share_seen[n] = ++share_stamp;
        Vec<Pair<u32, usize>> path{{n, 0}};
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
        reverse(post);
        return post;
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
    bool defined_in(u32 sym, u32 n) const {
        u32 a = sym < def_read.size() ? def_read[sym] & ~text_bit : 0;
        while (a && a != n) a = read_parent[a];
        return a;
    }
    void read_before(u32 n) {
        auto d = read_deps.find(n);
        if (d == read_deps.end()) return;
        for (OpenRead& r : open_reads)
            if (r.kept && n < r.n)
                r.kept = none_of(d->second, [&](const Dep& e) {
                    return e.sym != read_guard_sym[n] && (r.defined.contains(e.sym) || defined_in(e.sym, r.n))
#if FTLC_CUDA
                        && !dep_holds(e, n);
#else
                        && !deps_hold({e}, n);
#endif
                });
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
        if (u32 r = po ? unit_read_of.of(id) : 0; r && unit_reads.contains(r)) once[id] = 1;
        bool reread = g && !po && !is_defined(g);
        if (reread) once[id] = 0;
        bool skip = once[id] || (guard_of(twin) && macros.contains(guards[twin]));
        include_ctx = ns_context();
        u32 same = 0;
        if (!skip && (g || po || bg))
            if (auto it = file_reads.find(id); it != file_reads.end())
                for (const FileRead& r : it->second)
                    if (r.ctx == include_ctx && deps_hold(r.deps, r.n) && nested_hold(r.n) && plain_hold(r.n)
#if FTLC_CUDA
                        && own_hold(r.own) && same_names(r.n)) {
#else
                        && own_hold(r.own)) {
#endif
                        same = r.n;
                        break;
                    }
        u32 hit = g || po ? same : 0;
        u32 n = hit;
        if (!n && !reread) n = unit_read_of.of(id);
        u32 guard = g ? g : po ? ~0u : bg ? bg : ~0u;
        u8 had = once[id];
        if (n && !hit) read_before(n);
        if (skip && !(g || po || bg))
            for (OpenRead& r : open_reads) r.kept = false;
        if (n) unsure_from(n);
        if (n) {
            reuse(n, guard);
            share_read(n);
        }
#if FTLC_CUDA
        if (hit || (n && po && !skip)) {
#else
        if (hit) {
#endif
            once[id] = 1;
            unit_read_of[id] = n;
            return false;
        }
        if (same && !hit) {
            bool rest = rg.closing_rest && !unit_files.contains(id);
            unsure_from(same);
            reuse(same, bg);
            share_read(same);
            no_new_read = true;
            if (rest) return false;
        }
        once[id] = had;
        return true;
    }
    u32 plain_n = 0;
    void plain_read(u32 file) {
#if FTLC_CUDA
        if (file_state_of(file) == 1 && !open_reads.empty()) return;
#else
        if (file_state_of(file) == 1) return;
#endif
        plain_n = u32(read_file.size());
        read_file.push_back(program_files->id[file]);
        read_parent.push_back(open_reads.empty() ? 0 : open_reads.back().n);
        read_guard_sym.push_back(~0u);
        unit_reads.insert(plain_n);
        for (OpenRead& r : open_reads) r.kept = false;
#if FTLC_CUDA
        read_text.push_back({.unit = u32(unit_text.size() - 1)});
#endif
        have_read(plain_n);
    }
    void open_read(u32 file) {
        ReadGuard& rg = read_guard_of(file);
        u32 g = rg.plain ? rg.sym : 0, bg = rg.plain ? 0 : rg.sym;
        bool po = has_pragma_once(file);
        usize c = cond_now();
        if (no_new_read) return;
        if (!(g || po || (c == 0 && bg))) return plain_read(file);
        note_plain();
        auto n = u32(read_file.size());
        read_file.push_back(program_files->id[file]),
            read_parent.push_back(open_reads.empty() ? 0 : open_reads.back().n),
            read_guard_sym.push_back(g ? g : po || !bg ? ~0u : bg);
        u32 id = program_files->id[file];
        unit_reads.insert(n);
#if FTLC_CUDA
        end_part();
#endif
        if (!open_reads.empty()) read_log.push_back({read_guard_sym[n], n, 3, {}});
        if (!open_reads.empty() && c == 0) read_nested[open_reads.back().n].push_back(n);
        open_reads.push_back({{}, {}, {}, {}, {}, {}, n, u32(read_log.size()), frames.size() + 1, c, include_ctx, true, next_counter});
        open_reads.back().state_from = file_state_of(file) == 1 ? ~usize{0} : dst->size();
        u32 guard = g ? g : po ? 0 : bg;
        if (guard)
            for (OpenRead& r : open_reads) r.defined.insert(guard);
        if (bg && is_defined(bg)) unit_read_of.note(id, n), open_reads.back().kept = false;
        else unit_read_of[id] = n;
        if (open_reads.size() > 1) reads_inside[open_reads[open_reads.size() - 2].n].push_back(n);
#if FTLC_CUDA
        const usize reads = unit_text.back().reads.size();
        read_text.push_back({.unit = u32(unit_text.size() - 1), .open = true, .at = dst->size(), .reads = reads});
        read_text[n].text.read = n;
        reads_of.resize(program_files->id_file.size()), reads_of[id].push_back(n);
#endif
        have_read(n);
    }
    UnorderedSet<u32> unshared;
    UnorderedMap<u32, Vec<u32>> own_inside;
    Vec<u32> own_of(u32 n) {
        Vec<u32> own;
        if (unshared.empty()) return own;
        if (auto it = reads_inside.find(n); it != reads_inside.end())
            for (u32 c : it->second) {
                if (c < n && unshared.contains(c)) own.push_back(c);
                if (auto s = own_inside.find(c); s != own_inside.end()) own.insert(own.end(), s->second.begin(), s->second.end());
            }
        sort(own);
        own.erase(std::unique(own.begin(), own.end()), own.end());
        return own;
    }
    bool own_hold(const Vec<u32>& own) {
        return std::ranges::all_of(own, [&](u32 m) { return has_read(m, read_guard_sym[m]); });
    }
    Vec<u8> file_internal;
    bool read_internal(u32 n) {
        u32 id = read_file[n];
        if (file_internal.size() <= id) file_internal.resize(program_files->id_file.size(), 0);
        if (!file_internal[id]) {
            bool internal = false;
            bool vars = token_state(file_span(program_files->id_file[id]), &internal) == 2;
            file_internal[id] = internal || vars ? 2 : 1;
        }
        return file_internal[id] == 2;
    }
    void close_read() {
        note_plain();
        if (usize b = open_reads.back().state_from; b < dst->size() && token_state(TokenSpan(dst->data() + b, dst->size() - b)) != 1)
            for (OpenRead& r : open_reads) r.kept = false;
#if FTLC_CUDA
        end_part();
#endif
        OpenRead r = std::move(open_reads.back());
        open_reads.pop_back();
#if FTLC_CUDA
        read_text[r.n].open = false;
#endif
        reads[r.n] = {r.log_from, u32(read_log.size())};
        read_deps[r.n] = r.deps;
        Vec<Pair<u32, u32>> net;
        for (const auto& [sym, w] : r.was)
            if (u32 now = macro_state(sym); now != w.first && sym != read_guard_sym[r.n]) {
                net.push_back({sym, now});
                if (!open_reads.empty()) unsure_after(sym, r.n);
            }
        if (!net.empty()) read_net[r.n] = std::move(net);
        Vec<u32> inside;
        if (auto it = reads_inside.find(r.n); it != reads_inside.end())
            for (u32 c : it->second) {
                if (used_from.contains(c)) inside.push_back(c);
                if (auto s = used_inside.find(c); s != used_inside.end()) inside.insert(inside.end(), s->second.begin(), s->second.end());
            }
        sort(inside);
        inside.erase(std::unique(inside.begin(), inside.end()), inside.end());
        Vec<u32> own = own_of(r.n);
        if (!own.empty() && read_internal(r.n)) {
            r.kept = false;
            for (OpenRead& o : open_reads) o.kept = false;
        }
        if (!r.kept) unshared.insert(r.n);
        if (!own.empty()) own_inside[r.n] = own;
        if (!inside.empty()) used_inside[r.n] = std::move(inside);
        Vec<FileRead>& fr = file_reads[read_file[r.n]];
        if (fr.size() < 32 && r.kept) fr.push_back({std::move(r.ctx), std::move(r.deps), r.n, std::move(own)});
    }
    bool sharing() const { return share && (!unit_langs || (*unit_langs)[unit]); }
    void end_sharing() {
        file_reads.clear(), read_deps.clear(), read_net.clear(), read_nested.clear(), reads_inside.clear(), read_guards.clear();
        read_order.clear();
        used_from.clear(), used_at.clear(), used_inside.clear(), same_value.clear(), plain_in.clear();
    }
#if FTLC_CUDA
    UnorderedMap<u32, Vec<u32>> library_includes;
    UnorderedSet<u32> library_included;
    bool includes_library(StringView name) const { return library_included.contains(u32(interner().find(name))); }
    Vec<u32> take_library_includes() {
        Vec<u32> syms = std::move(library_includes[0]);
        library_includes[0].clear();
        for (u32 n : unit_reads_all)
            if (auto it = library_includes.find(n); it != library_includes.end())
                syms.insert(syms.end(), it->second.begin(), it->second.end());
        sort(syms);
        syms.erase(std::unique(syms.begin(), syms.end()), syms.end());
        return syms;
    }
    void note_library_includes(const Vec<u32>& syms) {
        library_included.insert(syms.begin(), syms.end());
        if (!program_files) return;
        Vec<String>& names = program_files->unit_includes.emplace_back();
        for (u32 s : syms) names.emplace_back(interner().name(s));
    }
#endif
    void note_unit_reads() {
        UnorderedSet<u32> files(unit_files.begin(), unit_files.end());
        for (u32 m : unit_reads_all) files.insert(read_file[m]);
        Vec<u32>& s = program_files->unit_read_sets.emplace_back();
        for (u32 r = 1; r < read_file.size(); ++r)
            if (files.contains(read_file[r])) s.push_back(r);
        Vec<u32>& x = program_files->unit_exact_reads.emplace_back(unit_reads_all.begin(), unit_reads_all.end());
        sort(x);
        Vec<u32>& after = program_files->unit_read_after.emplace_back();
        for (u32 r : x) {
            auto it = read_after.find(r);
            after.push_back(it == read_after.end() ? 0 : it->second);
        }
        read_after.clear(), unit_out_from = dst->size();
#if FTLC_CUDA
        unit_files.clear();
        unit_reads_all.clear(), unit_read_of.clear(), shadows.clear(), shadowed.clear();
#else
        unit_reads_all.clear(), unit_files.clear(), unit_read_of.clear(), shadows.clear(), shadowed.clear();
#endif
        open_reads.clear(), unit_reads.clear();
#if FTLC_CUDA
        end_part(), unit_text.emplace_back();
#endif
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
