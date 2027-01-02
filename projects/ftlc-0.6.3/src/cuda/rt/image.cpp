// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define FTLC_CUDA_IMAGE 1
#include "runtime.cpp"

#include <thread>

#include "loader.h"

extern "C" long __ftl_tls_info[5];

#include "cuda_exports.inc"
extern "C" void __ftl_cuda_entries();
extern "C" unsigned long __ftl_cuda_entries_address();
asm(".text\n.globl __ftl_cuda_entries_address\n__ftl_cuda_entries_address: lea __ftl_cuda_entries(%rip), %rax\n ret\n");

int main(int, char** argv) {
    auto* h = (cudaimage::Handoff*)argv[1];
    __ftl_image = h;
    environ = *h->environment;
    for (int k = 0; k < 5; ++k) h->tls[k] = __ftl_tls_info[k];
    h->entries = __ftl_cuda_marks() ? __ftl_cuda_entries_address() : 0;
    __asm__("mov %%fs:0, %0" : "=r"(h->image_fs));
    std::thread([] {}).join();
    __asm__ volatile(
        "mov %0, %%rbx\n mov $158, %%eax\n mov $0x1002, %%edi\n mov 16(%%rbx), %%rsi\n syscall\n mov 32(%%rbx), %%rsp\n"
        "pop %%r15\n pop %%r14\n pop %%r13\n pop %%r12\n pop %%rbp\n pop %%rbx\n ret\n"
        : : "r"(h) : "memory");
    __builtin_unreachable();
}
