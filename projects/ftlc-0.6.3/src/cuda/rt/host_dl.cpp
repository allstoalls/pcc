// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "host_dl.h"

#include <elf.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/auxv.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <atomic>
#include <mutex>
#include <thread>

#if defined(__x86_64__) && defined(__linux__)

struct HostSwitch {
    unsigned long own_fs, other_fs, sp;
    const unsigned long* start_main;
    unsigned long loader_entry, loader_sp;
    unsigned long fast;
};

extern "C" {
extern char** environ;

__attribute__((naked, noinline)) unsigned long __ftl_hostdl_gate(HostSwitch* state, long enter) {
    __asm__(
        "test %rsi, %rsi\n jnz 1f\n"
        "lea 2f(%rip), %rax\n ret\n"
        "1: push %rbx\n push %rbp\n push %r12\n push %r13\n push %r14\n push %r15\n"
        "mov %rsp, 16(%rdi)\n"
        "mov 32(%rdi), %rax\n mov 40(%rdi), %rsp\n"
        "xor %edx, %edx\n xor %ebp, %ebp\n"
        "jmp *%rax\n"
        "2: mov %rdx, %r9\n"
        "mov (%rsp), %rsi\n lea 8(%rsp), %rdx\n mov 16(%rsp), %rbx\n"
        "mov %rsp, %rax\n and $-16, %rsp\n push %rax\n push %rax\n"
        "lea 3f(%rip), %rdi\n xor %ecx, %ecx\n xor %r8d, %r8d\n"
        "mov 24(%rbx), %rax\n"
        "call *(%rax)\n hlt\n"
        "3: mov 8(%rsi), %rbx\n"
        "mov $158, %eax\n mov $0x1003, %edi\n lea 8(%rbx), %rsi\n syscall\n"
        "mov $158, %eax\n mov $0x1002, %edi\n mov (%rbx), %rsi\n syscall\n"
        "mov 16(%rbx), %rsp\n"
        "pop %r15\n pop %r14\n pop %r13\n pop %r12\n pop %rbp\n pop %rbx\n"
        "ret\n");
}
__attribute__((naked, noinline)) long __ftl_hostdl_call(void* fn, const long* args, long extra, HostSwitch* state) {
    __asm__(
        "push %rbx\n push %rbp\n push %r12\n push %r13\n push %r14\n push %r14\n"
        "mov %rsp, %rbp\n mov %rdi, %rbx\n mov %rsi, %r12\n mov %rdx, %r13\n mov %rcx, %r14\n"
        "mov 8(%r14), %rsi\n"
        "cmpq $0, 48(%r14)\n je 3f\n wrfsbase %rsi\n jmp 4f\n"
        "3: mov $158, %eax\n mov $0x1002, %edi\n syscall\n"
        "4: lea (,%r13,8), %rax\n sub %rax, %rsp\n and $-16, %rsp\n"
        "xor %ecx, %ecx\n"
        "1: cmp %r13, %rcx\n jge 2f\n mov 48(%r12,%rcx,8), %rax\n mov %rax, (%rsp,%rcx,8)\n inc %rcx\n jmp 1b\n"
        "2: mov (%r12), %rdi\n mov 8(%r12), %rsi\n mov 16(%r12), %rdx\n"
        " mov 24(%r12), %rcx\n mov 32(%r12), %r8\n mov 40(%r12), %r9\n"
        "xor %eax, %eax\n call *%rbx\n"
        "mov %rax, %rbx\n"
        "mov (%r14), %rsi\n"
        "cmpq $0, 48(%r14)\n je 5f\n wrfsbase %rsi\n jmp 6f\n"
        "5: mov $158, %eax\n mov $0x1002, %edi\n syscall\n"
        "6: mov %rbx, %rax\n mov %rbp, %rsp\n"
        "pop %r14\n pop %r14\n pop %r13\n pop %r12\n pop %rbp\n pop %rbx\n ret\n");
}
__attribute__((naked, noinline)) unsigned long __ftl_hostdl_lender() {
    __asm__(
        "lea 1f(%rip), %rax\n ret\n"
        "1: push %rbx\n mov %rdi, %rbx\n"
        "mov $158, %eax\n mov $0x1003, %edi\n mov %rbx, %rsi\n syscall\n"
        "movl $1, 8(%rbx)\n"
        "mov $202, %eax\n lea 8(%rbx), %rdi\n mov $1, %esi\n mov $1, %edx\n xor %r10d, %r10d\n syscall\n"
        "2: mov $34, %eax\n syscall\n jmp 2b\n");
}
}

namespace hostdl {
namespace {

HostSwitch across;
char message[256];
enum { NotTried, Running, Failed } state;
std::mutex lock;
enum { DlOpen, DlSym, DlError, StartMain, FoundCount };
const char* const found_names[FoundCount] = {"dlopen", "dlsym", "dlerror", "__libc_start_main"};
unsigned long found[FoundCount];

bool fail(const char* why) {
    snprintf(message, sizeof message, "%s", why);
    state = Failed;
    return false;
}

constexpr unsigned long page = 4096;
unsigned long down(unsigned long x) { return x & ~(page - 1); }
unsigned long up(unsigned long x) { return down(x + page - 1); }

inline __attribute__((always_inline)) void read_thread_pointer(unsigned long* to) {
    constexpr long arch_prctl = 158, get_fs = 0x1003;
    __asm__ volatile("syscall" : : "a"(arch_prctl), "D"(get_fs), "S"(to) : "rcx", "r11", "memory");
}
inline __attribute__((always_inline)) void set_signal_mask(const unsigned long* mask, unsigned long* old) {
    constexpr long rt_sigprocmask = 14, set_mask = 2;
    __asm__ volatile("mov %3, %%r10\n syscall"
                     : : "a"(rt_sigprocmask), "D"(set_mask), "S"(mask), "r"(8L), "d"(old)
                     : "rcx", "r11", "r10", "memory");
}
inline __attribute__((always_inline)) void sleep_while_zero(const int* word) {
    constexpr long futex = 202, wait = 0;
    long r;
    __asm__ volatile("xor %%r10d, %%r10d\n syscall"
                     : "=a"(r) : "a"(futex), "D"(word), "S"(wait), "d"(0L)
                     : "rcx", "r11", "r10", "memory");
}

bool map_loader(const char* path, unsigned long* base, unsigned long* entry) {
    int fd = ::open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    Elf64_Ehdr eh;
    Elf64_Phdr ph[32];
    bool ok = pread(fd, &eh, sizeof eh, 0) == (long)sizeof eh && !memcmp(eh.e_ident, ELFMAG, 4)
        && eh.e_machine == EM_X86_64 && eh.e_phnum <= 32
        && pread(fd, ph, eh.e_phnum * sizeof ph[0], (long)eh.e_phoff) == (long)(eh.e_phnum * sizeof ph[0]);
    unsigned long lo = ~0ul, hi = 0;
    for (int k = 0; ok && k < eh.e_phnum; ++k)
        if (ph[k].p_type == PT_LOAD) {
            lo = down(ph[k].p_vaddr) < lo ? down(ph[k].p_vaddr) : lo;
            hi = up(ph[k].p_vaddr + ph[k].p_memsz) > hi ? up(ph[k].p_vaddr + ph[k].p_memsz) : hi;
        }
    char* at = ok && hi > lo ? (char*)mmap(nullptr, hi - lo, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0)
        : (char*)MAP_FAILED;
    ok = at != (char*)MAP_FAILED;
    for (int k = 0; ok && k < eh.e_phnum; ++k) {
        const Elf64_Phdr& p = ph[k];
        if (p.p_type != PT_LOAD) continue;
        int prot = (p.p_flags & PF_R ? PROT_READ : 0) | (p.p_flags & PF_W ? PROT_WRITE : 0)
            | (p.p_flags & PF_X ? PROT_EXEC : 0);
        char* start = at + (down(p.p_vaddr) - lo);
        unsigned long lead = p.p_vaddr - down(p.p_vaddr);
        if (p.p_filesz
            && mmap(start, lead + p.p_filesz, prot, MAP_PRIVATE | MAP_FIXED, fd,
                    (long)(p.p_offset - lead)) == MAP_FAILED)
            ok = false;
        char *file_end = start + lead + p.p_filesz, *mem_end = start + lead + p.p_memsz,
            *whole = (char*)up((unsigned long)file_end);
        if (ok && p.p_memsz > p.p_filesz) {
            if (whole < mem_end
                && mmap(whole, up((unsigned long)mem_end) - (unsigned long)whole, prot,
                        MAP_PRIVATE | MAP_FIXED | MAP_ANONYMOUS, -1, 0) == MAP_FAILED)
                ok = false;
            if (ok) memset(file_end, 0, (size_t)(whole - file_end));
        }
    }
    close(fd);
    *base = (unsigned long)at - lo;
    *entry = *base + eh.e_entry;
    return ok;
}

struct Image {
    Elf64_Phdr ph[4];
    Elf64_Sym sym[5];
    Elf64_Rela rela[4];
    unsigned hash[2 + 1 + 5];
    Elf64_Dyn dyn[16];
    char str[128];
    char interp[64];
};

Image* make_program(const char* loader) {
    Image* im = (Image*)mmap(nullptr, up(sizeof(Image)), PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (im == (Image*)MAP_FAILED) return nullptr;
    unsigned long at = (unsigned long)im;
    unsigned n = 1;
    auto text = [&](const char* s) {
        unsigned o = n;
        strcpy(im->str + n, s);
        n += (unsigned)strlen(s) + 1;
        return o;
    };
    im->hash[0] = 1, im->hash[1] = 5, im->hash[2] = 1;
    for (int k = 0; k < FoundCount; ++k) {
        im->sym[k + 1].st_name = text(found_names[k]);
        im->sym[k + 1].st_info = ELF64_ST_INFO(STB_GLOBAL, STT_FUNC);
        im->rela[k].r_offset = (unsigned long)&found[k] - at;
        im->rela[k].r_info = ((unsigned long)(k + 1) << 32 | 6 );
        im->hash[3 + k] = k < 3 ? unsigned(k + 2) : 0;
    }
    int d = 0;
    auto dyn = [&](long tag, unsigned long v) { im->dyn[d].d_tag = tag, im->dyn[d++].d_un.d_val = v; };
    dyn(DT_NEEDED, text("libc.so.6")), dyn(DT_NEEDED, text("libdl.so.2"));
    dyn(DT_HASH, (unsigned long)im->hash - at);
    dyn(DT_STRTAB, (unsigned long)im->str - at);
    dyn(DT_SYMTAB, (unsigned long)im->sym - at);
    dyn(DT_STRSZ, sizeof im->str), dyn(DT_SYMENT, sizeof(Elf64_Sym));
    dyn(DT_RELA, (unsigned long)im->rela - at), dyn(DT_RELASZ, sizeof im->rela), dyn(DT_RELAENT, sizeof(Elf64_Rela));
    dyn(30 , 8 ), dyn(DT_DEBUG, 0), dyn(DT_NULL, 0);
    snprintf(im->interp, sizeof im->interp, "%s", loader);
    auto part = [&](int k, unsigned type, void* p, size_t size) {
        im->ph[k].p_type = type;
        im->ph[k].p_flags = PF_R | PF_W;
        im->ph[k].p_vaddr = im->ph[k].p_paddr = im->ph[k].p_offset = (unsigned long)p - at;
        im->ph[k].p_filesz = im->ph[k].p_memsz = size, im->ph[k].p_align = 8;
    };
    part(0, PT_PHDR, im->ph, sizeof im->ph);
    part(3, PT_INTERP, im->interp, strlen(im->interp) + 1);
    part(1, PT_LOAD, im, sizeof *im), im->ph[1].p_align = page;
    part(2, PT_DYNAMIC, im->dyn, sizeof im->dyn);
    return im;
}

unsigned long* make_stack(const Image& image, unsigned long base) {
    constexpr size_t stack_size = 1 << 20;
    char* stack = (char*)mmap(nullptr, stack_size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE,
                              -1, 0);
    if (stack == (char*)MAP_FAILED) return fail("out of memory"), nullptr;
    size_t env = 0;
    while (environ && environ[env]) ++env;
    constexpr int auxiliary = 64;
    unsigned long own[auxiliary] = {};
    int fd = ::open("/proc/self/auxv", O_RDONLY | O_CLOEXEC);
    const long bytes = fd >= 0 ? read(fd, own, sizeof own - 16) : 0;
    if (fd >= 0) close(fd);
    if (bytes <= 0) return fail("cannot read /proc/self/auxv"), nullptr;
    const size_t words = 1 + 3 + env + 1 + auxiliary;
    unsigned long* sp = (unsigned long*)(((unsigned long)(stack + stack_size) - 64 - words * 8) & ~63ul);
    unsigned long* w = sp;
    *w++ = 2, *w++ = (unsigned long)"ftlc-cuda", *w++ = (unsigned long)&across, *w++ = 0;
    for (size_t k = 0; k < env; ++k) *w++ = (unsigned long)environ[k];
    *w++ = 0;
    for (int k = 0; k < auxiliary - 2 && own[k] != AT_NULL; k += 2) {
        unsigned long v = own[k + 1];
        switch (own[k]) {
            case AT_PHDR: v = (unsigned long)image.ph; break;
            case AT_PHNUM: v = 4; break;
            case AT_PHENT: v = sizeof(Elf64_Phdr); break;
            case AT_BASE: v = base; break;
            case AT_ENTRY: v = (unsigned long)__ftl_hostdl_gate(&across, 0); break;
            default: break;
        }
        *w++ = own[k], *w++ = v;
    }
    *w++ = AT_NULL, *w++ = 0;
    return sp;
}

bool boot() {
    static const char* const loaders[] = {"/lib64/ld-linux-x86-64.so.2", "/lib/ld-linux-x86-64.so.2",
                                          "/usr/lib64/ld-linux-x86-64.so.2",
                                          "/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2"};
    unsigned long base = 0, entry = 0;
    const char* loader = nullptr;
    for (const char* l : loaders)
        if (!loader && map_loader(l, &base, &entry)) loader = l;
    if (!loader) return fail("the system has no dynamic loader (ld-linux-x86-64.so.2)");
    Image* image = make_program(loader);
    if (!image) return fail("out of memory");
    unsigned long* sp = make_stack(*image, base);
    if (!sp) return false;
    across.start_main = &found[StartMain], across.loader_entry = entry, across.loader_sp = (unsigned long)sp;
    read_thread_pointer(&across.own_fs);
    __ftl_hostdl_gate(&across, 1);
    if (!found[DlOpen] || !found[DlSym]) return fail("the system's loader did not find dlopen");
    state = Running;
    return true;
}

long call_with(HostSwitch* side, void* fn, const long* args, int n) {
    long six[6] = {};
    if (n < 6) {
        for (int k = 0; k < n; ++k) six[k] = args[k];
        args = six;
    }
    return __ftl_hostdl_call(fn, args, n > 6 ? n - 6 : 0, side);
}

struct Lender {
    unsigned long fs = 0;
    int ready = 0;
    Lender* next = nullptr;
};
Lender* idle;
void* create_thread;
struct Side {
    HostSwitch s{};
    Lender* lender = nullptr;
    ~Side() {
        if (!lender) return;
        std::lock_guard<std::mutex> g(lock);
        lender->next = idle, idle = lender;
    }
};
thread_local Side mine;
bool first_taken;

Lender* new_lender() {
    Lender* l = create_thread ? new Lender : nullptr;
    if (!l) return nullptr;
    unsigned long id = 0;
    long args[] = {(long)&id, 0, (long)__ftl_hostdl_lender(), (long)l};
    unsigned long all = ~0ul, old = 0;
    across.own_fs = mine.s.own_fs;
    set_signal_mask(&all, &old);
    long e = call_with(&across, create_thread, args, 4);
    set_signal_mask(&old, nullptr);
    if (e) return delete l, nullptr;
    while (!__atomic_load_n(&l->ready, __ATOMIC_ACQUIRE)) sleep_while_zero(&l->ready);
    return l;
}

HostSwitch* side() {
    if (mine.s.other_fs) return &mine.s;
    mine.s.fast = getauxval(AT_HWCAP2) >> 1 & 1;
    read_thread_pointer(&mine.s.own_fs);
    std::lock_guard<std::mutex> g(lock);
    if (!first_taken) {
        first_taken = true;
        mine.s.other_fs = across.other_fs;
        return &mine.s;
    }
    Lender* l = idle;
    if (l) idle = l->next;
    else l = new_lender();
    if (!l) {
        fprintf(stderr, "ftlc: cannot make a thread for the shared library\n");
        abort();
    }
    mine.lender = l, mine.s.other_fs = l->fs;
    return &mine.s;
}

}

bool start() {
    static std::mutex starting;
    std::lock_guard<std::mutex> once(starting);
    if (state != NotTried) return state == Running;
    static std::atomic<int> done;
    std::thread([] {
        bool ok = boot();
        done = ok ? 1 : 2, done.notify_all();
        while (ok) pause();
    }).detach();
    done.wait(0);
    if (done == 2) return false;
    side();
    void* threads = (void*)invoke((void*)found[DlOpen], "libpthread.so.0", 2 );
    if (threads) create_thread = symbol(threads, "pthread_create");
    std::lock_guard<std::mutex> g(lock);
    Lender* maker = new_lender();
    if (!maker) return fail("cannot make a thread");
    across.other_fs = maker->fs;
    return true;
}
const char* error() { return message; }
long call(void* fn, const long* args, int n) { return call_with(side(), fn, args, n); }
unsigned long thread_pointer() { return side()->other_fs; }
void* open(const char* library) {
    if (!start()) return nullptr;
    void* h = (void*)invoke((void*)found[DlOpen], library, 2 );
    if (!h) {
        const char* e = (const char*)invoke((void*)found[DlError]);
        snprintf(message, sizeof message, "%s", e ? e : "dlopen failed");
    }
    return h;
}
void* symbol(void* library, const char* name) { return (void*)invoke((void*)found[DlSym], library, name); }

}

#else

namespace hostdl {
bool start() { return false; }
const char* error() { return "shared libraries are supported on x86-64 Linux only"; }
void* open(const char*) { return nullptr; }
void* symbol(void*, const char*) { return nullptr; }
long call(void*, const long*, int) { return 0; }
unsigned long thread_pointer() { return 0; }
}

#endif
