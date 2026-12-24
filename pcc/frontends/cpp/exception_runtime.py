"""The support units of C++ exceptions and of the default allocation functions.

The driver compiles them and links them into each executable and each shared
library that needs them. pcc.backend.self_backend_unwind describes the marks
that the unwinder reads. pcc.frontends.cpp.exceptions describes the type
records. This is a private scheme: an exception crosses only functions that
pcc compiled from C++. Every other frame, a C function included, terminates
the program ([except.terminate]).

An exception object follows its header in one allocation. `handlers` counts
the active handlers; it is negative while a rethrown exception leaves them.
"""
import functools

from pcc.frontends.c.c_abi_layout import c_target_triple

_ALLOCATION = """
__attribute__((weak)) void *_Znwm(unsigned long size) {
    void *p = malloc(size ? size : 1);
    if (!p) __pcc_cxx_allocation_failed();
    return p;
}
__attribute__((weak)) void *_Znam(unsigned long size) { return _Znwm(size); }
char _ZSt7nothrow;
__attribute__((weak)) void *_ZnwmRKSt9nothrow_t(unsigned long size, void *tag) { (void)tag; return malloc(size ? size : 1); }
__attribute__((weak)) void *_ZnamRKSt9nothrow_t(unsigned long size, void *tag) { return _ZnwmRKSt9nothrow_t(size, tag); }
__attribute__((weak)) void _ZdlPv(void *p) { free(p); }
__attribute__((weak)) void _ZdlPvm(void *p, unsigned long size) { (void)size; _ZdlPv(p); }
__attribute__((weak)) void _ZdlPvRKSt9nothrow_t(void *p, void *tag) { (void)tag; _ZdlPv(p); }
__attribute__((weak)) void _ZdaPv(void *p) { _ZdlPv(p); }
__attribute__((weak)) void _ZdaPvm(void *p, unsigned long size) { (void)size; _ZdaPv(p); }
"""

# Itanium C++ ABI 3.3.3. The first byte of a guard variable tells that the object is initialized. The second,
# that a thread is at it. The others wait, first without giving up their time for long.
_GUARDS = """
int sched_yield(void);
int usleep(unsigned);
__attribute__((weak)) int __cxa_guard_acquire(long long *guard) {
    unsigned char *state = (unsigned char *)guard;
    int turns = 0;
    while (!__atomic_load_n(state, __ATOMIC_ACQUIRE)) {
        if (!__atomic_exchange_n(state + 1, 1, __ATOMIC_ACQ_REL)) {
            if (!__atomic_load_n(state, __ATOMIC_ACQUIRE)) return 1;
            __atomic_store_n(state + 1, 0, __ATOMIC_RELEASE);
            return 0;
        }
        if (++turns < 100) sched_yield(); else usleep(500);
    }
    return 0;
}
__attribute__((weak)) void __cxa_guard_release(long long *guard) {
    unsigned char *state = (unsigned char *)guard;
    __atomic_store_n(state, 1, __ATOMIC_RELEASE);
    __atomic_store_n(state + 1, 0, __ATOMIC_RELEASE);
}
__attribute__((weak)) void __cxa_guard_abort(long long *guard) {
    __atomic_store_n((unsigned char *)guard + 1, 0, __ATOMIC_RELEASE);
}
"""

_LIBRARY = """
void *malloc(unsigned long);
void free(void *);
void abort(void);
int strcmp(const char *, const char *);
"""

# The entry point that the mark at a return address names, 1 if the exception
# passes through, or 0 if it must not.
_AARCH64_MARK = """
static unsigned long entry_point(unsigned long address) {
    const unsigned *code = (const unsigned *)(address & 0x7fffffffffffUL);  // Without a signature.
    if (code[0] == 0xd503201fU) return 1;
    if ((code[0] & 0xff00001fU) == 0xb500001fU)
        return (unsigned long)(code + ((int)(code[0] << 8) >> 13));
    if (code[0] == 0xb400005fU && (code[1] & 0xfc000000U) == 0x14000000U)
        return (unsigned long)(code + 1 + ((int)(code[1] << 6) >> 6));
    return 0;
}
"""
_X86_64_MARK = """
static unsigned long entry_point(unsigned long address) {
    const unsigned char *code = (const unsigned char *)address;
    if (code[0] != 0x85 || code[1] != 0xe4) return 0;
    if (code[2] == 0x90) return 1;
    if (code[2] == 0x74) return address + 4 + (signed char)code[3];
    if (code[2] != 0x0f || code[3] != 0x84) return 0;
    return address + 8 + (int)(code[4] | code[5] << 8 | code[6] << 16 | (unsigned)code[7] << 24);
}
"""

RECORDS = """
struct __pcc_cxx_type {
    const char *name;  // A name that starts with '*' belongs to one unit.
    int kind;          // 0 other, 1 class, 2 pointer, 3 void, 4 std::nullptr_t, 5 function.
    int qualifiers;    // Of the type that a pointer points to: 1 const, 2 volatile.
    const struct __pcc_cxx_type *base;  // The public base, or the type that a pointer points to.
};
"""

_UNWINDER = RECORDS + """
struct exception {
    struct exception *next;
    long handlers;
    const struct __pcc_cxx_type *type;
    void (*destroy)(void *);
};
struct reserved { long used; long align; struct exception header; char object[128]; };
static struct reserved reserve[8];
static _Thread_local struct exception *caught;

void __pcc_cxx_terminate(void) { abort(); }

void *__pcc_cxx_allocate_exception(unsigned long size) {
    struct exception *e = malloc(sizeof(struct exception) + size);
    if (e) return e + 1;
    if (size <= sizeof(reserve[0].object))
        for (int i = 0; i < 8; ++i)
            if (!__atomic_exchange_n(&reserve[i].used, 1, __ATOMIC_ACQUIRE)) return reserve[i].object;
    __pcc_cxx_terminate();
    return 0;
}

void __pcc_cxx_free_exception(void *object) {
    for (int i = 0; i < 8; ++i)
        if (object == reserve[i].object) {
            __atomic_store_n(&reserve[i].used, 0, __ATOMIC_RELEASE);
            return;
        }
    free((struct exception *)object - 1);
}

static void unwind(struct exception *e, unsigned long *frame) {
    for (;;) {
        unsigned long entry = entry_point(frame[1]);
        frame = (unsigned long *)frame[0];
        if (!entry || !frame) break;
        if (entry != 1) __builtin_pcc_unwind(frame, entry, e);
    }
    __pcc_cxx_terminate();
}

void __pcc_cxx_throw(void *object, const struct __pcc_cxx_type *type, void (*destroy)(void *)) {
    struct exception *e = (struct exception *)object - 1;
    e->next = 0;
    e->handlers = 0;
    e->type = type;
    e->destroy = destroy;
    unwind(e, __builtin_pcc_frame());
    abort();
}

void __pcc_cxx_resume(void *e) {
    unwind(e, __builtin_pcc_frame());
    abort();
}

void __pcc_cxx_rethrow(void) {
    struct exception *e = caught;
    if (!e) __pcc_cxx_terminate();
    e->handlers = -e->handlers;
    unwind(e, __builtin_pcc_frame());
    abort();
}

void *__pcc_cxx_begin_catch(void *exception) {
    struct exception *e = exception;
    e->handlers = (e->handlers < 0 ? -e->handlers : e->handlers) + 1;
    if (caught != e) {
        e->next = caught;
        caught = e;
    }
    return e + 1;
}

void __pcc_cxx_end_catch(void) {
    struct exception *e = caught;
    if (e->handlers < 0) {
        if (++e->handlers == 0) caught = e->next;  // The exception goes on.
    } else if (--e->handlers == 0) {
        caught = e->next;
        if (e->destroy) e->destroy(e + 1);
        __pcc_cxx_free_exception(e + 1);
    }
}

static int same(const struct __pcc_cxx_type *a, const struct __pcc_cxx_type *b) {
    return a == b || a->name[0] != '*' && b->name[0] != '*' && strcmp(a->name, b->name) == 0;
}

static int derived(const struct __pcc_cxx_type *type, const struct __pcc_cxx_type *base) {
    for (; type; type = type->kind == 1 ? type->base : 0)
        if (same(type, base)) return 1;
    return 0;
}

/* [except.handle]/3 for pointers: [conv.qual], then [conv.ptr] at the first level. */
static int converts(const struct __pcc_cxx_type *from, const struct __pcc_cxx_type *to) {
    int outer_const = 1;
    for (int level = 0;; ++level) {
        if (from->qualifiers & ~to->qualifiers) return 0;
        if (from->qualifiers != to->qualifiers && !outer_const) return 0;
        outer_const &= to->qualifiers & 1;
        from = from->base;
        to = to->base;
        if (level == 0 && (to->kind == 3 && from->kind != 5 || derived(from, to))) return 1;
        if (same(from, to)) return 1;
        if (from->kind != 2 || to->kind != 2) return 0;
    }
}

/* The object for a handler of this type, or null. A base subobject is at offset 0. */
void *__pcc_cxx_match(void *exception, const struct __pcc_cxx_type *type) {
    struct exception *e = exception;
    if (derived(e->type, type)
        || type->kind == 2 && (e->type->kind == 4 || e->type->kind == 2 && converts(e->type, type)))
        return e + 1;
    return 0;
}
"""

_FAILURE = """
#include <new>
void __pcc_cxx_allocation_failed_throw() { throw std::bad_alloc(); }
extern "C" void __pcc_cxx_allocation_failed() { __pcc_cxx_allocation_failed_throw(); }
"""


def available(target_triple):
    """Whether this target has an unwinder."""
    triple = str(target_triple).lower()
    return "windows" not in triple and triple.split("-")[0] in ("arm64", "aarch64", "x86_64", "amd64")


@functools.lru_cache(maxsize=None)
def support_units(target_triple):
    """The compiled units: the C one, then the C++ one if exceptions are available."""
    from pcc.frontends.c.evaluator.c_evaluator import compile_support_unit
    target = c_target_triple(target_triple)
    if not available(target):
        text = _LIBRARY + "static void __pcc_cxx_allocation_failed(void) { abort(); }\n" + _ALLOCATION
        return (compile_support_unit("__pcc_cxx_allocation.c", text, target),)
    mark = _X86_64_MARK if target.split("-")[0] in ("x86_64", "amd64") else _AARCH64_MARK
    text = _LIBRARY + "void __pcc_cxx_allocation_failed(void);\n" + _ALLOCATION + _GUARDS + mark + _UNWINDER
    return (compile_support_unit("__pcc_cxx_allocation.c", text, target),
            compile_support_unit("__pcc_cxx_bad_alloc.cpp", _FAILURE, target))
