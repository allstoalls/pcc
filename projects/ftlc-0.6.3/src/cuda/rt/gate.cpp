// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <pthread.h>
#include <stdio.h>
#include <sys/syscall.h>
#include <unistd.h>

#include <cuda_runtime_api.h>

#if defined(__FTL_NAMES_CALLBACKS__) || defined(__FTL_LOOKS_UP__)
#define FTLC_CUDA_START_CALLBACKS
#endif
#undef __FTL_NAMES_CALLBACKS__
#include "image.h"

extern "C" const __ftl_cuda_symbol __ftl_cuda_symbols[];
extern "C" const char __ftl_cuda_ptx[];
extern "C" const unsigned char __ftl_cuda_image[];
extern "C" __ftl_cuda_work_t __ftl_cuda_work = {};
static int forks = 0;
extern "C" char** environ;
extern "C" void __ftl_cuda_finish();
extern "C" cudaimage::Handoff __ftl_cuda_handoff = {0, 0, 0, 0, 0, 0, (const cudaimage::Header*)__ftl_cuda_image,
                                                    __ftl_cuda_symbols, __ftl_cuda_ptx, &__ftl_cuda_work, &forks,
                                                    &environ};

asm(R"(
.text
.globl __ftl_cuda_gate
__ftl_cuda_gate:
    lea __ftl_cuda_handoff(%rip), %r10
    mov (%r10), %r11
    test %r11, %r11
    je 1f
    jmp *%r11
1:  push %rax
    push %rdi
    push %rsi
    push %rdx
    push %rcx
    lea 3f(%rip), %rax
    mov %rax, 8(%r10)
    mov 48(%r10), %rdi
    mov %rdi, %rsi
    and $-4096, %rdi
    sub %rdi, %rsi
    add 48(%rsi,%rdi), %rsi
    mov 48(%r10), %rdx
    add 32(%rdx), %rsi
    mov $5, %edx
    mov $10, %eax
    syscall
    lea __ftl_cuda_handoff(%rip), %r10
    mov 48(%r10), %r11
    test %eax, %eax
    jne 2f
    mov 56(%r11), %rax
    sub (%r11), %rax
    add 48(%r11), %r11
    add %rax, %r11
    pop %rcx
    pop %rdx
    pop %rsi
    pop %rdi
    pop %rax
    jmp *%r11
2:  mov $3, %edi
    call 3f
3:  sub $8, %rsp
    call __ftl_cuda_run
    add $8, %rsp
    ret
)");
#include "stubs.inc"

static cudaimage::Side* sides;
extern "C" unsigned long (*__ftl_sig_home)();
static int this_thread() { return int(syscall(SYS_gettid)); }
static unsigned long home() {
    const int thread = this_thread();
    for (auto* s = __atomic_load_n(&sides, __ATOMIC_ACQUIRE); s; s = s->other)
        if (__atomic_load_n(&s->thread, __ATOMIC_ACQUIRE) == thread) return s->host_fs;
    return 0;
}
static void enlist(cudaimage::Side* s) {
    if (!s->listed) {
        s->listed = true;
        s->other = __atomic_load_n(&sides, __ATOMIC_RELAXED);
        while (!__atomic_compare_exchange_n(&sides, &s->other, s, true, __ATOMIC_RELEASE, __ATOMIC_RELAXED)) {}
    }
    __atomic_store_n(&s->thread, this_thread(), __ATOMIC_RELEASE);
    __ftl_sig_home = home;
}

static void leave(void* p) {
    auto* side = (cudaimage::Side*)p;
    __atomic_store_n(&side->thread, 0, __ATOMIC_RELEASE);
    unsigned long fs;
    __asm__("mov %%fs:0, %0" : "=r"(fs));
    *(unsigned long*)(fs + 56) = 0;
    cudaimage::Handoff& h = __ftl_cuda_handoff;
    while (__atomic_exchange_n(&h.lock, 1, __ATOMIC_ACQUIRE)) {}
    side->next = h.spare, h.spare = side;
    __atomic_store_n(&h.lock, 0, __ATOMIC_RELEASE);
}

extern "C" __attribute__((used)) void __ftl_cuda_run(long kind, void* fn, long a, long b, long c) {
    using namespace cudaimage;
    if (kind == Call) ((void (*)(void*))fn)((void*)a);
    else if (kind == StreamCall) ((cudaStreamCallback_t)fn)((cudaStream_t)a, cudaError_t(int(b)), (void*)c);
    else if (kind == SizeCall)
        [&]() noexcept { *(size_t*)b = ((size_t (*)(int))fn)(int(a)); }();
#ifdef FTLC_CUDA_START_CALLBACKS
    else if (kind == StartCallbacks) *static_cast<bool*>(fn) = start_callbacks();
#endif
    else if (kind == Flush) fflush(stdout);
    else if (kind == Stop) {
        static const char why[] = "ftlc: cannot start the runtime: the system does not allow new code in memory, "
                                  "or there is no memory below 2 GB\n";
        (void)!write(2, why, sizeof why - 1), _exit(127);
    }
    else {
        static const pthread_key_t key = [] {
            pthread_key_t k = ~0u;
            pthread_key_create(&k, leave);
            return k;
        }();
        pthread_setspecific(key, fn);
        enlist((cudaimage::Side*)fn);
        if (kind == KeepFirst) pthread_atfork(nullptr, nullptr, [] { ++forks; });
        if (kind == KeepFirst) static struct Finish { ~Finish() { __ftl_cuda_finish(); } } at_exit;
    }
}
