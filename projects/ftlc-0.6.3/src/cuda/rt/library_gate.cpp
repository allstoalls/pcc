// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <stdio.h>
#include <string.h>
#include <sys/auxv.h>

extern "C" unsigned long __ftl_cuda_library(const char* library, const char* name, void** function);
extern "C" bool __ftl_cuda_library_begin();
extern "C" void __ftl_cuda_library_end();

namespace {
struct Slot {
    void* function;
    unsigned long functions;
    char names[];
};
struct Call {
    unsigned long own_fs, other_fs;
    void* function;
    unsigned long rbx, back;
    unsigned long fast;
    unsigned long recorded;
};
thread_local Call call;
}

extern "C" __attribute__((used)) Call* __ftl_library_enter(Slot* s, const unsigned long* last_argument) {
    for (int k = 0; k < 6; ++k)
        if (s->functions >> k & 1 && last_argument[5 - k]) {
            s->functions = 0;
            fprintf(stderr,
                    "FTLC: %s of %s gets functions of this program, but it cannot call them: a crash is likely if it "
                    "does\n",
                    s->names + strlen(s->names) + 1, s->names);
            break;
        }
    call.other_fs = __ftl_cuda_library(s->names, s->names + strlen(s->names) + 1, &s->function);
    call.function = s->function;
    call.fast = getauxval(AT_HWCAP2) & 2;
    call.recorded = __ftl_cuda_library_begin();
    __asm__("mov %%fs:0, %0" : "=r"(call.own_fs));
    return &call;
}

asm(R"(
.text
.globl __ftl_library_gate
__ftl_library_gate:
    push %rdi
    push %rsi
    push %rdx
    push %rcx
    push %r8
    push %r9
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
    lea 136(%rsp), %rsi
    call __ftl_library_enter
    mov %rbx, 24(%rax)
    mov %rax, %rbx
    mov 8(%rbx), %rsi
    call __ftl_library_switch
    movups (%rsp), %xmm0
    movups 16(%rsp), %xmm1
    movups 32(%rsp), %xmm2
    movups 48(%rsp), %xmm3
    movups 64(%rsp), %xmm4
    movups 80(%rsp), %xmm5
    movups 96(%rsp), %xmm6
    movups 112(%rsp), %xmm7
    add $136, %rsp
    pop %r9
    pop %r8
    pop %rcx
    pop %rdx
    pop %rsi
    pop %rdi
    pop 32(%rbx)
    call *16(%rbx)
    mov (%rbx), %rsi
    call __ftl_library_switch
    cmpq $0, 48(%rbx)
    je 1f
    sub $32, %rsp
    mov %rax, (%rsp)
    movups %xmm0, 16(%rsp)
    call __ftl_cuda_library_end
    mov (%rsp), %rax
    movups 16(%rsp), %xmm0
    add $32, %rsp
1:  push 32(%rbx)
    mov 24(%rbx), %rbx
    ret
__ftl_library_switch:
    cmpq $0, 40(%rbx)
    je 1f
    .byte 0xf3, 0x48, 0x0f, 0xae, 0xd6   # wrfsbase %rsi
    ret
1:  mov %rax, %r8
    mov $158, %eax
    mov $0x1002, %edi
    syscall
    mov %r8, %rax
    ret
)");
