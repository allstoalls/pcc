// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "unity.cpp"
#include "cli/driver.cpp"
static u64 start_of_arena;
#include "cli/snapshot.cpp"
#if !defined(__wasm__)
static void on_crash(int signal, siginfo_t* info, void*) {
    auto put = [](const char* s) { (void)!write(2, s, strlen(s)); };
    if (is_stack_overflow(info->si_addr)) put("ftl-ts: the code is nested too deeply\n");
    else {
        put(signal == SIGBUS ? "ftl-ts: internal error: bus error\n"
                             : "ftl-ts: internal error: invalid memory access\n");
        put(report_this);
        put("\n");
    }
    _exit(failed_exit_code);
}

static void explain_crashes() {
    struct sigaction a {};
    a.sa_sigaction = on_crash;
    a.sa_flags = SA_SIGINFO | SA_ONSTACK;
    for (int s : {SIGSEGV, SIGBUS, SIGILL, SIGFPE}) sigaction(s, &a, nullptr);
    signal(SIGXFSZ, SIG_IGN);
}
#endif
#ifdef __AVX2__
[[gnu::constructor(101)]] static void needs_new_processor() {
    static const char text[] = "ftl-ts: this processor lacks AVX2, BMI2 or LZCNT: use ftl-ts-portable\n";
    asm volatile(
        "mov $7, %%eax\n xor %%ecx, %%ecx\n cpuid\n and $0x128, %%ebx\n cmp $0x128, %%ebx\n jne 1f\n"
        "mov $0x80000001, %%eax\n cpuid\n test $0x20, %%ecx\n jne 2f\n"
        "1: mov $1, %%eax\n mov $2, %%edi\n mov %[text], %%rsi\n mov %[size], %%rdx\n syscall\n"
        "mov $231, %%eax\n mov %[code], %%edi\n syscall\n 2:\n"
        :
        : [text] "r"(text), [size] "r"(sizeof text - 1), [code] "i"(failed_exit_code)
        : "rax", "rbx", "rcx", "rdx", "rdi", "rsi", "r11", "cc", "memory");
}
#endif
int main(int argc, char** argv) {
    start_of_arena = u64(reinterpret_cast<uptr>(tls_arena.cur));
    static OsFS fs;
    static FdWriter out(1);
    Slice<Str> args;
    for (int i = 1; i < argc; ++i) {
        Str a(argv[i], int(strlen(argv[i])));
        if (a == "--threads") {
            Core::worker_threads = i + 1 < argc ? atoi(argv[++i]) : 0;
            if (Core::worker_threads < 1) {
                fprintf(stderr, "ftl-ts: --threads needs a number greater than 0\n");
                _exit(1);
            }
            continue;
        }
        args.push(a);
    }
    char buf[PATH_MAX];
#if defined(__wasm__)
    const char* at = getenv("PWD");
    if (!at) at = "/";
#else
    explain_crashes();
    const char* at = getcwd(buf, sizeof buf);
    if (!at) fail("cannot find out the current directory: was it deleted?");
#endif
    Str cwd(at, int(strlen(at)));
    static ReadyLibs none;
    ReadyLibs* libs = &none;
#if !defined(__wasm__) && !defined(FTL_WIDE)
    if (argc == 3 && Str(argv[1], int(strlen(argv[1]))) == "--embed-libs")
        return on_big_stack([&] { return Snapshot::embed("/proc/self/exe", argv[2]); });
    libs = &Snapshot::libs;
#endif
    int rc = on_big_stack([&] { return run(args, fs, cwd, out, *libs); });
    if (out.error && out.error != EPIPE) {
        fprintf(stderr, "ftl-ts: cannot write the output: %s\n", strerror(out.error));
        rc = max(rc, 1);
    }
#ifdef FTL_TRAIN
    exit(rc);
#endif
    _exit(rc);
}
