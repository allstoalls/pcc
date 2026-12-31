"""What a statically linked test program needs besides its own units.

The static Linux links of the C++ tests contain no C library. A program with
exceptions gets the real support units of the driver and small definitions of
the C functions that those call. A program with thread storage gets a startup
function that builds the storage of its only thread. pcc compiles all of it.
"""
import functools

LIBRARY = """
static char pool[1 << 20] __attribute__((aligned(16)));
static unsigned long used;
__attribute__((weak)) void *malloc(unsigned long size) {
    unsigned long start = used;
    size = (size + 15) & ~15UL;
    if (size > sizeof pool - start) return 0;
    used = start + size;
    return pool + start;
}
__attribute__((weak)) void *aligned_alloc(unsigned long alignment, unsigned long size) {
    char *p = malloc(size + alignment);
    return p ? p + (-(unsigned long)p & (alignment - 1)) : 0;
}
__attribute__((weak)) void free(void *p) { (void)p; }
__attribute__((weak)) void abort(void) { __builtin_trap(); }
__attribute__((weak)) int sched_yield(void) { return 0; }
__attribute__((weak)) int usleep(unsigned time) { (void)time; return 0; }
__attribute__((weak)) int atexit(void (*f)(void)) { (void)f; return 0; }
__attribute__((weak)) int strcmp(const char *a, const char *b) {
    while (*a && *a == *b) { ++a; ++b; }
    return (unsigned char)*a - (unsigned char)*b;
}
"""

# The copies that the headers of the library make.
MEMORY = """
__attribute__((weak)) void *memmove(void *to, const void *from, unsigned long size) {
    unsigned char *t = to; const unsigned char *f = from;
    if (t < f) while (size) { *t = *f; ++t; ++f; --size; }
    else while (size) { --size; t[size] = f[size]; }
    return to;
}
__attribute__((weak)) void *memcpy(void *to, const void *from, unsigned long size) { return memmove(to, from, size); }
"""

# The kernel leaves argc, argv, the environment and the auxiliary vector on the
# stack. AT_PHDR (3) and AT_PHNUM (5) describe the program headers.
THREAD_STORAGE = """
struct program_header { unsigned type, flags; unsigned long offset, address, physical, stored, size, alignment; };
static char area[1 << 16] __attribute__((aligned(4096)));
void *cpp_test_thread_pointer(unsigned long *stack) {
    unsigned long *p = stack + 2 + stack[0], count = 0, i, k;
    const struct program_header *header = 0;
    while (*p) ++p;
    for (++p; *p; p += 2) {
        if (*p == 3) header = (const struct program_header *)p[1];
        if (*p == 5) count = p[1];
    }
    for (i = 0; i < count; ++i) {
        const struct program_header *tls = header + i;
        char *pointer = area + sizeof area / 2, *storage;
        if (tls->type != 7) continue;
        STORAGE
        for (k = 0; k < tls->stored; ++k) storage[k] = ((const char *)tls->address)[k];
        *(void **)pointer = pointer;
        return pointer;
    }
    return 0;
}
"""
# Where the storage lies relative to the thread pointer.
X86_64_STORAGE = "storage = pointer - ((tls->size + tls->alignment - 1) & -tls->alignment);"
AARCH64_STORAGE = "storage = pointer + ((16 + tls->alignment - 1) & -tls->alignment);"


def _compiled(name, text, target):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import compile_support_unit
    return emit_owned_object(compile_support_unit(name, text, target)[1], target)


@functools.lru_cache(maxsize=None)
def exception_objects(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.cpp.exception_runtime import support_units
    return (*[emit_owned_object(unit[1], target) for unit in support_units(target)],
            _compiled("cpp_test_library.c", LIBRARY, target))


@functools.lru_cache(maxsize=None)
def _memory_object(target):
    return _compiled("cpp_test_memory.c", MEMORY, target)


def memory_objects(target, ir_texts):
    """The functions that copy memory, if a unit only declares them."""
    lines = [line for ir_text in ir_texts for line in ir_text.splitlines() if line.startswith("declare ")]
    return [_memory_object(target)] if any("@memcpy" in line or "@memmove" in line for line in lines) else []


@functools.lru_cache(maxsize=None)
def thread_storage_object(target):
    storage = X86_64_STORAGE if target.startswith("x86_64") else AARCH64_STORAGE
    return _compiled("cpp_test_thread_storage.c", THREAD_STORAGE.replace("STORAGE", storage), target)


def runtime_objects(target, ir_texts):
    """The object files to link after those of the units."""
    needed = any("@__pcc_cxx_" in ir_text or "@_ZSt7nothrow" in ir_text or "@__cxa_guard_" in ir_text for ir_text in ir_texts)
    objects = list(exception_objects(target)) if needed else []
    if needed or any("thread_local" in ir_text for ir_text in ir_texts):
        objects.append(thread_storage_object(target))
    return objects
