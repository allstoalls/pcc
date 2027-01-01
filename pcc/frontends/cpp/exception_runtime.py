"""The support units of C++ exceptions and of the default allocation functions.

The driver compiles them and links them into each executable and each shared
library that needs them. pcc.backend.self_backend_unwind describes the marks
that the unwinder reads. pcc.frontends.cpp.exceptions describes the type
records. This is a private scheme: an exception crosses only functions that
pcc compiled from C++. Every other frame, a C function included, terminates
the program ([except.terminate]).

An exception object follows its header in one allocation. `handlers` counts
the active handlers. It is negative while a rethrown exception leaves them.
Each rethrow through an exception_ptr gets its own handler chain and adjusted
pointer. Only the primary header owns the object and its atomic owner count.
"""
import functools
import re

from pcc.frontends.c.c_abi_layout import c_target_triple
from pcc.ir import unwinding
from pcc.ir.unwinding import words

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
__attribute__((weak)) void _ZdaPvRKSt9nothrow_t(void *p, void *tag) { (void)tag; _ZdaPv(p); }
"""

# The same functions with a std::align_val_t, for types whose alignment is greater than that of malloc's storage.
_ALIGNED_ALLOCATION = """
void *aligned_alloc(unsigned long, unsigned long);
static void *__pcc_cxx_aligned(unsigned long size, unsigned long alignment) {
    unsigned long whole;
    if (alignment < sizeof(void *)) alignment = sizeof(void *);
    whole = ((size ? size : 1) + alignment - 1) & ~(alignment - 1);
    return whole < size ? 0 : aligned_alloc(alignment, whole);
}
__attribute__((weak)) void *_ZnwmSt11align_val_t(unsigned long size, unsigned long alignment) {
    void *p = __pcc_cxx_aligned(size, alignment);
    if (!p) __pcc_cxx_allocation_failed();
    return p;
}
__attribute__((weak)) void *_ZnamSt11align_val_t(unsigned long size, unsigned long alignment) {
    return _ZnwmSt11align_val_t(size, alignment);
}
__attribute__((weak)) void *_ZnwmSt11align_val_tRKSt9nothrow_t(unsigned long size, unsigned long alignment, void *tag) {
    (void)tag; return __pcc_cxx_aligned(size, alignment);
}
__attribute__((weak)) void *_ZnamSt11align_val_tRKSt9nothrow_t(unsigned long size, unsigned long alignment, void *tag) {
    return _ZnwmSt11align_val_tRKSt9nothrow_t(size, alignment, tag);
}
__attribute__((weak)) void _ZdlPvSt11align_val_t(void *p, unsigned long alignment) { (void)alignment; free(p); }
__attribute__((weak)) void _ZdlPvmSt11align_val_t(void *p, unsigned long size, unsigned long alignment) {
    (void)size; _ZdlPvSt11align_val_t(p, alignment);
}
__attribute__((weak)) void _ZdlPvSt11align_val_tRKSt9nothrow_t(void *p, unsigned long alignment, void *tag) {
    (void)tag; _ZdlPvSt11align_val_t(p, alignment);
}
__attribute__((weak)) void _ZdaPvSt11align_val_t(void *p, unsigned long alignment) { _ZdlPvSt11align_val_t(p, alignment); }
__attribute__((weak)) void _ZdaPvmSt11align_val_t(void *p, unsigned long size, unsigned long alignment) {
    (void)size; _ZdaPvSt11align_val_t(p, alignment);
}
__attribute__((weak)) void _ZdaPvSt11align_val_tRKSt9nothrow_t(void *p, unsigned long alignment, void *tag) {
    (void)tag; _ZdaPvSt11align_val_t(p, alignment);
}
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

RECORDS = """
struct __pcc_cxx_base;
struct __pcc_cxx_type {
    const char *name;  // A name that starts with '*' belongs to one unit.
    int kind;          // 0 other, 1 class, 2 pointer, 3 void, 4 std::nullptr_t, 5 function.
    int qualifiers;    // Of the type that a pointer points to: 1 const, 2 volatile, 4 noexcept.
    const struct __pcc_cxx_type *pointee;
    const struct __pcc_cxx_base *bases;  // The direct bases of a class; the last one has no type.
};
struct __pcc_cxx_base {
    const struct __pcc_cxx_type *type;
    long place;        // The offset, or the number of the word before the table that has the offset.
    int shared;        // Whether the base is a virtual one.
    int open;          // Whether it is public.
};
"""

_UNWINDER = RECORDS + """
struct exception {
    struct exception *next;
    long handlers;
    const struct __pcc_cxx_type *type;
    void (*destroy)(void *);
    void *adjusted;    // A pointer to a base class subobject for a handler.
    struct exception *primary;
    long owners;
    long padding;      // Keep the exception object aligned to 16 bytes.
};
struct reserved { long used; long align; struct exception header; char object[128]; };
static struct reserved reserve[8];
static _Thread_local struct exception *caught;

/* [except.terminate], [terminate.handler]. Each executable and each shared library that pcc links has its own handler. */
static void (*handler)(void);
void (*_ZSt13set_terminatePFvvE(void (*next)(void)))(void) { return __atomic_exchange_n(&handler, next, __ATOMIC_ACQ_REL); }
void (*_ZSt13get_terminatev(void))(void) { return __atomic_load_n(&handler, __ATOMIC_ACQUIRE); }
void _ZSt9terminatev(void) {
    void (*chosen)(void) = __atomic_load_n(&handler, __ATOMIC_ACQUIRE);
    if (chosen) chosen();
    abort();
}
void __pcc_cxx_terminate(void) { _ZSt9terminatev(); }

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
    // The supplied frame is the language caller's, not this helper's.
    __pcc_unwind(e, frame);
    __pcc_cxx_terminate();
}

void __pcc_cxx_throw(void *object, const struct __pcc_cxx_type *type, void (*destroy)(void *)) {
    struct exception *e = (struct exception *)object - 1;
    e->next = 0;
    e->handlers = 0;
    e->type = type;
    e->destroy = destroy;
    e->primary = e;
    e->owners = 1;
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

void __pcc_cxx_retain_primary(void *handle) {
    struct exception *primary = handle;
    if (primary) __atomic_fetch_add(&primary->owners, 1, __ATOMIC_RELAXED);
}

void __pcc_cxx_release_primary(void *handle) {
    struct exception *primary = handle;
    if (primary && __atomic_fetch_sub(&primary->owners, 1, __ATOMIC_ACQ_REL) == 1) {
        if (primary->destroy) primary->destroy(primary + 1);
        __pcc_cxx_free_exception(primary + 1);
    }
}

void *__pcc_cxx_current_primary(void) {
    return caught ? caught->primary : 0;
}

void __pcc_cxx_rethrow_primary(void *handle) {
    struct exception *primary = handle;
    if (!primary) __pcc_cxx_terminate();
    // A new unwind can overlap another catch, even on another thread.
    struct exception *e = (struct exception *)__pcc_cxx_allocate_exception(0) - 1;
    __pcc_cxx_retain_primary(primary);
    e->next = 0;
    e->handlers = 0;
    e->type = primary->type;
    e->primary = primary;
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
    return e->primary + 1;
}

void __pcc_cxx_end_catch(void) {
    struct exception *e = caught;
    if (e->handlers < 0) {
        if (++e->handlers == 0) caught = e->next;  // The exception goes on.
    } else if (--e->handlers == 0) {
        caught = e->next;
        struct exception *primary = e->primary;
        if (e != primary) __pcc_cxx_free_exception(e + 1);
        __pcc_cxx_release_primary(primary);
    }
}

static int same(const struct __pcc_cxx_type *a, const struct __pcc_cxx_type *b) {
    return a == b || a->name[0] != '*' && b->name[0] != '*' && strcmp(a->name, b->name) == 0;
}

/* The subobjects of one type in an object, the object itself included. */
struct search {
    const struct __pcc_cxx_type *type;
    const char *only;  // If not null, only the one at this address counts.
    char *found;       // The first one.
    int many;          // Whether there is another one.
    int open;          // Whether some way to the first one has only public bases.
};

static void add(struct search *s, char *object, int open) {
    if (!s->found) {
        s->found = object;
        s->open = open;
    } else if (s->found == object)
        s->open |= open;
    else
        s->many = 1;
}

/* The place of a base in an object. Without an object a virtual base only needs an address of its own. */
static char *place(const struct __pcc_cxx_base *base, char *object, int none) {
    if (!base->shared) return object + base->place;
    return none ? (char *)base->type : object + (*(long **)object)[-3 - base->place];
}

static void visit(const struct __pcc_cxx_type *type, char *object, int none, int open, struct search *s) {
    const struct __pcc_cxx_base *base;
    if (same(type, s->type)) {
        if (!s->only || s->only == object) add(s, object, open);
    } else if (type->kind == 1)
        for (base = type->bases; base && base->type; ++base)
            visit(base->type, place(base, object, none), none, open & base->open, s);
}

/* The objects of the type s->type that contain `part`, a subobject of the type `held`. */
static void enclosing(const struct __pcc_cxx_type *type, char *object, const char *part,
                      const struct __pcc_cxx_type *held, struct search *s) {
    const struct __pcc_cxx_base *base;
    if (same(type, s->type)) {
        struct search inner = {held, part, 0, 0, 0};
        visit(type, object, 0, 1, &inner);
        if (inner.found) add(s, object, inner.open);
    } else
        for (base = type->bases; base && base->type; ++base)
            enclosing(base->type, place(base, object, 0), part, held, s);
}

/* [except.handle]/3: the unambiguous public base class subobject, or null. */
static void *base_of(const struct __pcc_cxx_type *type, char *object, int none, const struct __pcc_cxx_type *base) {
    struct search s = {base, 0, 0, 0, 0};
    visit(type, object, none, 1, &s);
    return s.found && !s.many && s.open ? s.found : 0;
}

/* [except.handle]/3 for pointers: [conv.qual], then [conv.ptr] or [conv.fctptr] at the first level. */
static int converts(const struct __pcc_cxx_type *from, const struct __pcc_cxx_type *to, void **pointer) {
    int outer_const = 1;
    for (int level = 0;; ++level) {
        int held = from->qualifiers, wanted = to->qualifiers;
        if (level == 0 && !(wanted & 4)) held &= 3;
        if ((held & 4) != (wanted & 4) || held & ~wanted) return 0;
        if (held != wanted && !outer_const) return 0;
        outer_const &= wanted & 1;
        from = from->pointee;
        to = to->pointee;
        if (same(from, to)) return 1;
        if (level == 0 && to->kind == 3 && from->kind != 5) return 1;
        if (level == 0 && from->kind == 1 && to->kind == 1) {
            // Any address that is not null stands for the object of a null pointer.
            void *base = base_of(from, *pointer ? *pointer : (void *)from, !*pointer, to);
            if (*pointer) *pointer = base;
            return base != 0;
        }
        if (from->kind != 2 || to->kind != 2) return 0;
    }
}

/* The object for a handler of this type, or null. */
void *__pcc_cxx_match(void *exception, const struct __pcc_cxx_type *type) {
    struct exception *e = exception;
    void *pointer;
    void *object = e->primary + 1;
    if (same(e->type, type)) return object;
    if (e->type->kind == 1 && type->kind == 1) return base_of(e->type, object, 0, type);
    if (type->kind != 2) return 0;
    if (e->type->kind == 4) return object;
    if (e->type->kind != 2) return 0;
    pointer = *(void **)object;
    if (!converts(e->type, type, &pointer)) return 0;
    if (pointer == *(void **)object) return object;
    e->adjusted = pointer;
    return &e->adjusted;
}

/* [expr.dynamic.cast]/8. The words before the table of an object are its type and the offset to the whole object,
   which is the result if no type is wanted. */
void *__pcc_cxx_dynamic_cast(const void *object, const void *held, const void *wanted) {
    if (!object) return 0;
    const struct __pcc_cxx_type *type = (*(const struct __pcc_cxx_type ***)object)[-1], *from = held, *to = wanted;
    char *whole = (char *)object + (*(long **)object)[-2];
    if (!to) return whole;
    struct search down = {to, 0, 0, 0, 0}, self = {from, object, 0, 0, 0};
    enclosing(type, whole, object, from, &down);
    if (down.found && !down.many && down.open) return down.found;
    visit(type, whole, 0, 1, &self);
    return self.open ? base_of(type, whole, 0, to) : 0;
}
"""

_FAILURE = """
#include <new>
#include <typeinfo>
void __pcc_cxx_allocation_failed_throw() { throw std::bad_alloc(); }
extern "C" void __pcc_cxx_allocation_failed() { __pcc_cxx_allocation_failed_throw(); }
extern "C" void *__pcc_cxx_dynamic_cast(const void *, const void *, const void *);
extern "C" void *__pcc_cxx_dynamic_cast_reference(const void *object, const void *from, const void *to) {
    void *found = __pcc_cxx_dynamic_cast(object, from, to);
    if (!found) throw std::bad_cast();
    return found;
}
extern "C" const void *__pcc_cxx_typeid(const void *object) {
    if (!object) throw std::bad_typeid();
    return (*static_cast<const void *const *const *>(object))[-1];
}
"""


def available(target_triple):
    """Whether this target has an unwinder."""
    return unwinding.available(target_triple)


@functools.lru_cache(maxsize=None)
def support_units(target_triple):
    """The compiled units: the C one, then the C++ one if exceptions are available."""
    from pcc.frontends.c.evaluator.c_evaluator import compile_support_unit
    target = c_target_triple(target_triple)
    allocation = _ALLOCATION
    if "windows" in target.lower():
        # The Itanium names end with the letter of std::size_t there.
        allocation = re.sub(r"(_Zn[wa]|_Zd[la]Pv)m\b|(_Zn[wa])m(?=RK)", r"\1\2y", allocation)
    else:
        allocation += _ALIGNED_ALLOCATION
    if not available(target):
        text = words(_LIBRARY + "static void __pcc_cxx_allocation_failed(void) { abort(); }\n" + allocation, target)
        return (compile_support_unit("__pcc_cxx_allocation.c", text, target),)
    text = (words(_LIBRARY + "void __pcc_cxx_allocation_failed(void);\n" + allocation + _GUARDS, target)
            + unwinding.source(target) + words(_UNWINDER, target))
    return (compile_support_unit("__pcc_cxx_allocation.c", text, target),
            compile_support_unit("__pcc_cxx_bad_alloc.cpp", _FAILURE, target))
