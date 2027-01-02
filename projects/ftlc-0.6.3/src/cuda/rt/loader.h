// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "image.h"

extern "C" unsigned long __ftl_cuda_host_run = 0;
extern "C" void __ftl_cuda_refresh() noexcept;
extern "C" void __ftl_cuda_boot_jump(cudaimage::Handoff* h, unsigned long entry, unsigned long sp) noexcept;
extern "C" void __ftl_cuda_tell(long kind, void* fn) noexcept;
extern "C" unsigned long __ftl_cuda_out_address() noexcept;
extern "C" unsigned long __ftl_cuda_marks() noexcept;

asm(R"(
.text
.globl __ftl_cuda_loader
__ftl_cuda_loader:
    push %rax
    push %rdi
    push %rsi
    push %rdx
    push %rcx
    push %r8
    push %r9
    push %r10
    sub $136, %rsp
    movups %xmm0, (%rsp)
    movups %xmm1, 16(%rsp)
    movups %xmm2, 32(%rsp)
    movups %xmm3, 48(%rsp)
    movups %xmm4, 64(%rsp)
    movups %xmm5, 80(%rsp)
    movups %xmm6, 96(%rsp)
    movups %xmm7, 112(%rsp)
    mov %r10, %rdi
    call __ftl_cuda_load
    test %eax, %eax
    jne 1f
    movups (%rsp), %xmm0
    movups 16(%rsp), %xmm1
    movups 32(%rsp), %xmm2
    movups 48(%rsp), %xmm3
    movups 64(%rsp), %xmm4
    movups 80(%rsp), %xmm5
    movups 96(%rsp), %xmm6
    movups 112(%rsp), %xmm7
    add $136, %rsp
    pop %r10
    pop %r9
    pop %r8
    pop %rcx
    pop %rdx
    pop %rsi
    pop %rdi
    pop %rax
    mov (%r10), %r11
    jmp *%r11
1:  mov 136(%rsp), %r10
    mov 8(%r10), %rax
    mov $3, %edi
    call *%rax

.globl __ftl_cuda_tell
__ftl_cuda_tell:
    mov __ftl_cuda_host_run(%rip), %rax
    jmp *%rax
.globl __ftl_cuda_refresh
__ftl_cuda_refresh:
    mov $1, %eax
    jmp __ftl_cuda_gate

.globl __ftl_cuda_gate
__ftl_cuda_gate:
    mov %fs:56, %r11
    test %r11, %r11
    je 9f
1:  mov 32(%r11), %r10
    pop 96(%r11,%r10,8)
    incq 32(%r11)
    cmpq $0, 24(%r11)
    je 5f
    mov (%r11), %r10
    .byte 0xf3, 0x49, 0x0f, 0xae, 0xd2
2:  mov 16(%r11), %r10
    mov %eax, %eax
    lea (%rax,%rax,4), %rax
    add %rax, %r10
    call *%r10
    mov %fs:56, %r11
    cmpq $0, 24(%r11)
    je 6f
    mov 8(%r11), %r10
    .byte 0xf3, 0x49, 0x0f, 0xae, 0xd2
3:  decq 32(%r11)
    mov 32(%r11), %r10
    push 96(%r11,%r10,8)
    ret
5:  mov %rax, 40(%r11)
    mov %rcx, 48(%r11)
    mov %rdi, 56(%r11)
    mov %rsi, 64(%r11)
    mov %rdx, 72(%r11)
    mov %r11, %rdx
    mov $158, %eax
    mov $0x1002, %edi
    mov (%rdx), %rsi
    syscall
    mov %rdx, %r11
    mov 40(%r11), %rax
    mov 48(%r11), %rcx
    mov 56(%r11), %rdi
    mov 64(%r11), %rsi
    mov 72(%r11), %rdx
    jmp 2b
6:  mov %rax, 40(%r11)
    mov %rdx, 72(%r11)
    mov %r11, %rdx
    mov $158, %eax
    mov $0x1002, %edi
    mov 8(%rdx), %rsi
    syscall
    mov %rdx, %r11
    mov 40(%r11), %rax
    mov 72(%r11), %rdx
    jmp 3b
9:  push %rax
    push %rdi
    push %rsi
    push %rdx
    push %rcx
    push %r8
    push %r9
    sub $128, %rsp
    movups %xmm0, (%rsp)
    movups %xmm1, 16(%rsp)
    movups %xmm2, 32(%rsp)
    movups %xmm3, 48(%rsp)
    movups %xmm4, 64(%rsp)
    movups %xmm5, 80(%rsp)
    movups %xmm6, 96(%rsp)
    movups %xmm7, 112(%rsp)
    mov %r10, %rdi
    call __ftl_cuda_enter
    movups (%rsp), %xmm0
    movups 16(%rsp), %xmm1
    movups 32(%rsp), %xmm2
    movups 48(%rsp), %xmm3
    movups 64(%rsp), %xmm4
    movups 80(%rsp), %xmm5
    movups 96(%rsp), %xmm6
    movups 112(%rsp), %xmm7
    add $128, %rsp
    pop %r9
    pop %r8
    pop %rcx
    pop %rdx
    pop %rsi
    pop %rdi
    pop %rax
    mov %fs:56, %r11
    jmp 1b

.globl __ftl_cuda_out_address
__ftl_cuda_out_address:
    lea __ftl_cuda_out(%rip), %rax
    ret
.globl __ftl_cuda_out
__ftl_cuda_out:
    push %rbx
    push %r12
    push %r13
    push %r14
    push %r15
    mov %fs:56, %rbx
    mov %rdi, %r12
    mov %rsi, %r13
    mov %rdx, %r14
    mov %rcx, %r15
    mov %r8, 80(%rbx)
    mov $158, %eax
    mov $0x1002, %edi
    mov 8(%rbx), %rsi
    syscall
    mov %r12, %rdi
    mov %r13, %rsi
    mov %r14, %rdx
    mov %r15, %rcx
    mov 80(%rbx), %r8
    mov __ftl_cuda_host_run(%rip), %rax
    call *%rax
    mov $158, %eax
    mov $0x1002, %edi
    mov (%rbx), %rsi
    syscall
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rbx
    ret

.globl __ftl_cuda_boot_jump
__ftl_cuda_boot_jump:
    push %rbx
    push %rbp
    push %r12
    push %r13
    push %r14
    push %r15
    mov %rsp, 32(%rdi)
    mov %rsi, %rax
    mov %rdx, %rsp
    xor %edx, %edx
    xor %ebp, %ebp
    jmp *%rax

.globl __ftl_cuda_marks
__ftl_cuda_marks:
    lea __ftl_cuda_loader(%rip), %rax
    lea __ftl_cuda_gate(%rip), %rax
    ret
    .byte 102, 116, 108, 99, 45, 99, 117, 100, 97, 45, 109, 97, 114, 107, 115, 33
)");
static_assert(__builtin_offsetof(cudaimage::Handoff, host_fs) == 16
              && __builtin_offsetof(cudaimage::Handoff, host_sp) == 32);

namespace {

constexpr long call_read = 0, call_open = 2, call_close = 3, call_mmap = 9, call_mprotect = 10, call_sched_yield = 24;
constexpr long read_write = 3, read_execute = 5;
constexpr long private_pages = 0x4022;
constexpr long below_2_gb = 0x40;
constexpr long page = 4096;

inline __attribute__((always_inline)) long system_call(long n, long a, long b, long c, long d = 0, long e = 0,
                                                       long f = 0) {
    long r;
    register long r10 __asm__("r10") = d;
    register long r8 __asm__("r8") = e;
    register long r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11",
                     "memory");
    return r;
}
inline __attribute__((always_inline)) unsigned long rounded(unsigned long x, unsigned long to) {
    return (x + to - 1) & ~(to - 1);
}
inline __attribute__((always_inline)) char* new_pages(unsigned long size, long flags = 0) {
    long p = system_call(call_mmap, 0, long(rounded(size, page)), read_write, private_pages | flags, -1, 0);
    return p < 0 && p > -page ? nullptr : (char*)p;
}
inline __attribute__((always_inline)) void copy(void* to, const void* from, unsigned long n) {
    __asm__ volatile("rep movsb" : "+D"(to), "+S"(from), "+c"(n) : : "memory");
}
inline __attribute__((always_inline)) void lock(cudaimage::Handoff* h) {
    while (__atomic_exchange_n(&h->lock, 1, __ATOMIC_ACQUIRE)) system_call(call_sched_yield, 0, 0, 0);
}
inline __attribute__((always_inline)) void unlock(cudaimage::Handoff* h) {
    __atomic_store_n(&h->lock, 0, __ATOMIC_RELEASE);
}
inline unsigned long thread_pointer() {
    unsigned long fs;
    __asm__("mov %%fs:0, %0" : "=r"(fs));
    return fs;
}

}

extern "C" __attribute__((used)) int __ftl_cuda_load(cudaimage::Handoff* handoff) {
    lock(handoff);
    int bad = 0;
    if (!handoff->gate) {
        const cudaimage::Header& h = *handoff->file;
        const unsigned char* moves = (const unsigned char*)(&h + 1);
        char* at = new_pages(h.memory, below_2_gb);
        if (at) {
            copy(at, (const char*)&h + h.image, h.bytes);
            unsigned by = unsigned((unsigned long)at - h.base);
            char* place = at;
            for (unsigned k = 0; k < h.relocations; ++k) {
                unsigned long step = 0;
                for (int shift = 0;; shift += 7) {
                    unsigned char c = *moves++;
                    step |= (unsigned long)(c & 127) << shift;
                    if (c < 128) break;
                }
                place += step;
                unsigned v;
                __builtin_memcpy(&v, place, 4);
                v += by;
                __builtin_memcpy(place, &v, 4);
            }
            bad = system_call(call_mprotect, long(at), long(rounded(h.text, page)), read_execute) != 0;
            if (!bad) __atomic_store_n(&handoff->gate, h.gate + by, __ATOMIC_RELEASE);
        } else bad = 1;
    }
    unlock(handoff);
    return bad;
}

static void start(cudaimage::Handoff* handoff) {
    const cudaimage::Header& h = *handoff->file;
    constexpr unsigned long stack_size = 256 << 10;
    char* stack = new_pages(stack_size);
    if (!stack) __ftl_cuda_tell(cudaimage::Stop, nullptr);
    char** environment = *handoff->environment;
    unsigned long env = 0;
    while (environment && environment[env]) ++env;
    constexpr int auxiliary = 80;
    unsigned long own[auxiliary] = {};
    static const char auxv[] = "/proc/self/auxv";
    if (long fd = system_call(call_open, long(auxv), 0, 0); fd >= 0)
        system_call(call_read, fd, long(own), (auxiliary - 2) * 8), system_call(call_close, fd, 0, 0);
    const unsigned long words = 1 + 3 + env + 1 + auxiliary;
    unsigned long* sp = (unsigned long*)(((unsigned long)(stack + stack_size) - words * 8) & ~63ul);
    unsigned long* w = sp;
    *w++ = 2, *w++ = (unsigned long)"ftlc-cuda", *w++ = (unsigned long)handoff, *w++ = 0;
    for (unsigned long k = 0; k < env; ++k) *w++ = (unsigned long)environment[k];
    *w++ = 0;
    for (int k = 0; k < auxiliary - 2 && own[k]; k += 2) {
        if (own[k] == 26 ) handoff->fast = own[k + 1] & 2;
        *w++ = own[k], *w++ = own[k + 1];
    }
    *w++ = 0, *w++ = 0;

    __ftl_cuda_host_run = handoff->run, handoff->call = __ftl_cuda_out_address();
    handoff->host_fs = thread_pointer();
    __ftl_cuda_boot_jump(handoff, h.entry + (handoff->gate - h.gate), (unsigned long)sp);
}

static unsigned long new_thread_storage(cudaimage::Handoff* handoff) {
    const long* tls = handoff->tls;
    unsigned long align = (unsigned long)tls[3], size = rounded((unsigned long)tls[1], align);
    char* block = new_pages(size + align + 128);
    if (!block) __ftl_cuda_tell(cudaimage::Stop, nullptr);
    unsigned long tcb = rounded((unsigned long)block, align) + size;
    copy((char*)tcb - tls[4], (char*)tls[0] + tls[1] - tls[4], (unsigned long)tls[4]);
    *(unsigned long*)tcb = tcb;
    ((unsigned long*)tcb)[5] = ((unsigned long*)handoff->image_fs)[5];
    return tcb;
}

extern "C" __attribute__((used)) void __ftl_cuda_enter(cudaimage::Handoff* handoff) {
    using namespace cudaimage;
    lock(handoff);
    const bool first = !handoff->started;
    if (first) handoff->started = true, start(handoff);
    cudaimage::Side* s = handoff->spare;
    const bool used = s;
    if (s) handoff->spare = s->next;
    else {
        s = (cudaimage::Side*)new_pages(sizeof(cudaimage::Side));
        if (!s) __ftl_cuda_tell(Stop, nullptr);
        if (first) s->image_fs = handoff->image_fs;
        else s->image_fs = new_thread_storage(handoff);
        s->entries = handoff->entries, s->fast = handoff->fast;
        *(cudaimage::Side**)(s->image_fs + 56) = s;
    }
    s->host_fs = thread_pointer(), s->depth = 0;
    *(cudaimage::Side**)(s->host_fs + 56) = s;
    unlock(handoff);
    __ftl_cuda_tell(first ? KeepFirst : Keep, s);
    if (used) __ftl_cuda_refresh();
}
