// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/unsupported.h"
#include <cstring>

//@names-reported
namespace Ftl {

[[noreturn, gnu::cold, gnu::noinline]] void fatal_unsupported(SrcLoc loc, const UnsupportedFeature& n) {
    fatal(loc, "FTLC does not support {}{}{}", n.feature, n.use ? "; use " : "",
          n.use ? n.use : "");
}

const UnsupportedFeature* unsupported_name(StringView n) {
    using namespace Unsupported;
    struct Entry {
        const char* name;
        const UnsupportedFeature* what;
    };
    constexpr Entry exact[] = {
        {"_Decimal32", &decimal}, {"_Decimal64", &decimal}, {"_Decimal128", &decimal}, {"_Decimal64x", &decimal},
        {"DEC_EVAL_METHOD", &decimal},
        {"__ibm128", &ibm128},
        {"rsize_t", &annex_k}, {"errno_t", &annex_k}, {"RSIZE_MAX", &annex_k}, {"constraint_handler_t", &annex_k},
        {"wregex", &wide_regex}, {"__ftl_np_wide_regex", &wide_regex}, {"wsmatch", &wide_regex}, {"wcmatch", &wide_regex}, {"wssub_match", &wide_regex},
        {"wcsub_match", &wide_regex}, {"wsregex_iterator", &wide_regex}, {"wcregex_iterator", &wide_regex},
        {"wsregex_token_iterator", &wide_regex}, {"wcregex_token_iterator", &wide_regex},
        {"ctype_byname", &named_locales}, {"codecvt_byname", &named_locales}, {"numpunct_byname", &named_locales},
        {"collate_byname", &named_locales}, {"moneypunct_byname", &money},
        {"time_get_byname", &named_locales}, {"time_put_byname", &named_locales},
        {"messages_byname", &named_locales},
        {"moneypunct", &money}, {"money_get", &money}, {"money_put", &money}, {"money_base", &money},
        {"get_money", &money}, {"put_money", &money},
        {"tzdb", &tzdb}, {"tzdb_list", &tzdb}, {"get_tzdb", &tzdb}, {"get_tzdb_list", &tzdb},
        {"reload_tzdb", &tzdb}, {"remote_version", &tzdb}, {"time_zone_link", &tzdb}, {"leap_second", &tzdb},
        {"__tile1024i", &amx},
        {"_cmpccxadd_epi32", &cmpccxadd}, {"_cmpccxadd_epi64", &cmpccxadd},
        {"_urdmsr", &usermsr}, {"_uwrmsr", &usermsr}, {"_hreset", &hreset},
        {"__m128h", &fp16}, {"__m256h", &fp16}, {"__m512h", &fp16},
        {"__builtin_setjmp", &builtin_setjmp}, {"__builtin_longjmp", &builtin_setjmp},
        {"__m128h_u", &fp16}, {"__m256h_u", &fp16}, {"__m512h_u", &fp16},
        {"__builtin_apply", &builtin_apply}, {"__builtin_apply_args", &builtin_apply},
        {"__builtin_return", &builtin_apply}, {"__builtin_clear_padding", &clear_padding},
        {"__builtin_va_arg_pack", &va_arg_pack}, {"__builtin_va_arg_pack_len", &va_arg_pack},
        {"__builtin_stack_save", &stack_save}, {"__builtin_stack_restore", &stack_save},
        {"__builtin_memcmp_eq", &memcmp_eq}, {"__builtin_cexpi", &cexpi}, {"__builtin_cexpif", &cexpi},
        {"__builtin_cexpil", &cexpi}, {"__builtin_isinff", &isinf_fl}, {"__builtin_isinfl", &isinf_fl},
        {"__builtin_unwind_init", &unwind_init}, {"__builtin_coro_suspended", &coro_suspended},
        {"__float80", &float80},
        {"cyl_bessel_i", &cxx_bessel}, {"cyl_bessel_if", &cxx_bessel}, {"cyl_bessel_il", &cxx_bessel},
        {"cyl_bessel_j", &cxx_bessel}, {"cyl_bessel_jf", &cxx_bessel}, {"cyl_bessel_jl", &cxx_bessel},
        {"cyl_bessel_k", &cxx_bessel}, {"cyl_bessel_kf", &cxx_bessel}, {"cyl_bessel_kl", &cxx_bessel},
        {"cyl_neumann", &cxx_bessel}, {"cyl_neumannf", &cxx_bessel}, {"cyl_neumannl", &cxx_bessel},
        {"sph_bessel", &cxx_bessel}, {"sph_besself", &cxx_bessel}, {"sph_bessell", &cxx_bessel},
        {"sph_neumann", &cxx_bessel}, {"sph_neumannf", &cxx_bessel}, {"sph_neumannl", &cxx_bessel},
    };
    for (const Entry& e : exact)
        if (n == e.name) return e.what;
    auto has = [&](const char* s) { return n.find(s) != StringView::npos; };
    if (n.starts_with("DEC32_") || n.starts_with("DEC64_") || n.starts_with("DEC128_")) return &decimal;
    if (n.starts_with("_Unwind_")) return &unwind;
    if (n.starts_with("__builtin_ms_va_")) return &ms_abi;
    if (n.starts_with("__builtin_ia32_")) return &ia32_builtins;
    if (n.starts_with("__builtin_")) {
        StringView m = n.substr(10);
        constexpr const char* gnu[] = {"drem", "significand", "pow10", "gamma", "j0", "j1", "jn", "y0", "y1", "yn",
                                       "lceil", "lfloor", "llceil", "llfloor", "iceil", "ifloor", "scalb"};
        if (m == "gamma_r" || m == "gammaf_r" || m == "gammal_r") return &gnu_math;
        for (const char* g : gnu)
            if (m == g || (m.size() == std::strlen(g) + 1 && m.starts_with(g) && (m.back() == 'f' || m.back() == 'l')))
                return &gnu_math;
    }
    if (n.starts_with("_tile_") || n.starts_with("__tile_")) return &amx;
    if (n.starts_with("_mm")) {
        if (has("_loadiwkey") || has("_encodekey") || has("kl_u8")) return &keylocker;
        if (has("sha512") || has("_sm3") || has("_sm4")) return &sha512;
        if (has("bcstne") || has("cvtneebf16") || has("cvtneeph") || has("cvtneobf16") || has("cvtneoph")
            || has("cvtneps_avx_pbh"))
            return &neconvert;
        if (has("cvtps_ph") || has("cvt_roundps_ph")) return nullptr;
        if (n.ends_with("_ph") || n.ends_with("_sh") || n.ends_with("_pch") || n.ends_with("_sch")
            || n.ends_with("_ph_mask") || n.ends_with("_sh_mask"))
            return &fp16;
    }
    constexpr const char* stems[] = {
        "sqrt",  "cbrt",   "fabs",   "exp",   "exp2",  "expm1", "log",   "log2",     "log10",     "log1p",
        "pow",   "sin",    "cos",    "tan",   "asin",  "acos",  "atan",  "atan2",    "sinh",      "cosh",
        "tanh",  "asinh",  "acosh",  "atanh", "floor", "ceil",  "round", "trunc",    "rint",      "nearbyint",
        "fmod",  "fmin",   "fmax",   "fma",   "hypot", "frexp", "ldexp", "modf",     "copysign",  "nan",
        "erf",   "erfc",   "lgamma", "tgamma", "remainder", "lround", "llround", "lrint", "llrint", "scalbn",
        "strto", "strfrom", "quantize", "samequantum", "quantum", "llquantexp", "fdim", "logb", "ilogb", "nextafter",
        "inf", "nans", "huge_val"};
    for (StringView suffix : {"d32", "d64", "d128", "d64x"})
        if (n.ends_with(suffix)) {
            StringView stem = n.substr(0, n.size() - suffix.size());
            if (stem.starts_with("__builtin_")) stem.remove_prefix(10);
            for (const char* m : stems)
                if (stem == m) return &decimal;
        }
    constexpr const char* annex[] = {
        "strcpy_s",   "strncpy_s",  "strcat_s",   "strncat_s",  "strtok_s",   "strerror_s", "strerrorlen_s",
        "strnlen_s",  "memcpy_s",   "memmove_s",  "memset_s",   "sprintf_s",  "snprintf_s", "printf_s",
        "fprintf_s",  "vsprintf_s", "vsnprintf_s", "vprintf_s", "vfprintf_s", "scanf_s",    "sscanf_s",
        "fscanf_s",   "vscanf_s",   "vsscanf_s",  "vfscanf_s",  "gets_s",     "fopen_s",    "freopen_s",
        "tmpfile_s",  "tmpnam_s",   "getenv_s",   "qsort_s",    "bsearch_s",  "localtime_s", "gmtime_s",
        "ctime_s",    "asctime_s",  "wcscpy_s",   "wcsncpy_s",  "wcscat_s",   "wcsncat_s",  "wcstok_s",
        "wcsnlen_s",  "wmemcpy_s",  "wmemmove_s", "swprintf_s", "wprintf_s",  "mbstowcs_s", "wcstombs_s",
        "wcrtomb_s",  "wctomb_s",   "mbsrtowcs_s", "wcsrtombs_s", "set_constraint_handler_s",
        "abort_handler_s", "ignore_handler_s"};
    if (n.ends_with("_s"))
        for (const char* a : annex)
            if (n == a) return &annex_k;
    return nullptr;
}

const UnsupportedFeature* unsupported_suffix(StringView sfx) {
    using namespace Unsupported;
    String l(sfx);
    for (char& c : l) c = char(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c);
    if (l == "df" || l == "dd" || l == "dl" || l == "d32" || l == "d64" || l == "d128" || l == "d64x") return &decimal;
    return nullptr;
}
[[noreturn, gnu::cold, gnu::noinline]] void fatal_absent(SrcLoc loc, StringView fn, const AbsentFacility& a,
                                                         const char* via) {
    if (fn.starts_with("__FTL_NR_")) fn.remove_prefix(9);
    String target = target_name();
    if (via) diag_note("'{}' is called by the library's '{}'", fn, via);
    fatal(loc, "'{}' is not available on {} (absent: {}): {}", fn, target, a.cause,
          a.what);
}

const AbsentFacility* absent_facility(StringView fn) {
    if (target_os_unix && fn.starts_with("__FTL_NR_"))
        fn = "syscall";
    static const AbsentFacility groups[] = {
        {target_has_processes, "processes", "it has no processes (fork, exec, wait, system, popen, posix_spawn)",
         " fork vfork execve execv execvp execvpe execl execlp execle fexecve waitpid wait wait3 wait4 waitid system"
         " popen pclose posix_spawn posix_spawnp __ftl_spawn daemon setsid setpgid getpgid getsid pidfd_open "},
        {target_has_dup, "descriptors",
         "it cannot duplicate descriptors (WASI's fd_renumber moves one) or lock files",
         " dup dup2 dup3 flock "},
        {target_has_sockets, "sockets", "it has no pipes or sockets",
         " pipe pipe2 mkfifo socket socketpair bind listen accept accept4 connect"
         " shutdown sockatmark sendto recvfrom sendmsg recvmsg sendmmsg recvmmsg setsockopt getsockopt getsockname getpeername "},
        {target_has_sockets, "sockets",
         "it cannot wait for descriptors or events (poll, select, epoll, eventfd, timerfd, inotify)",
         " poll ppoll select pselect epoll_create epoll_create1 epoll_ctl epoll_wait epoll_pwait eventfd"
         " timerfd_create"
         " timerfd_settime timerfd_gettime inotify_init inotify_init1 inotify_add_watch inotify_rm_watch signalfd "},
        {target_has_signals, "signals",
         "no signal arrives from outside the program (raise() runs a handler; alarms, timers and waits for signals "
         "do not exist)",
         " sigsuspend sigwait sigwaitinfo sigtimedwait pause alarm ualarm setitimer getitimer timer_create"
         " timer_settime timer_gettime timer_getoverrun timer_delete sigaltstack killpg "},
        {target_has_ipc, "mmap", "it has no shared memory, IPC or page residency",
         " shm_open shm_unlink shmget shmat shmdt shmctl semget"
         " semop semctl msgget msgsnd msgrcv msgctl mq_open mq_close mq_unlink mq_send mq_receive mq_timedsend"
         " mq_timedreceive mq_notify mq_getattr mq_setattr mincore "},
        {!target_os_macos && !target_os_windows, "Linux's own calls",
         target_os_macos ? "macOS has no such call (kqueue, POSIX semaphores and Mach stand in its place)"
                         : "Windows has no such call", " syscall "},
        {target_has_users, "users", "it has no users, groups or terminals",
         " setuid setgid seteuid setegid setreuid setregid setgroups"
         " initgroups chroot tcgetpgrp tcsetpgrp ttyname ttyname_r sethostname"
         " setdomainname "},
    };
    if (fn.empty() || fn.size() > 40) return nullptr;
    String key = " " + String(fn) + " ";
    for (const AbsentFacility& g : groups)
        if (std::strstr(g.names, key.c_str())) return g.present ? nullptr : &g;
    return nullptr;
}

}
//@end
