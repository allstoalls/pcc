// NULL for the owned C++17 headers, N4659 [support.types.nullptr]/2.
// A variadic call can pass it as the final null pointer, so it has a pointer's
// width, as the `__null` of GCC and Clang has. `(void*)0` is no null pointer
// constant in C++.
#ifndef NULL
#if __SIZEOF_POINTER__ > __SIZEOF_LONG__
#define NULL 0LL
#else
#define NULL 0L
#endif
#endif
