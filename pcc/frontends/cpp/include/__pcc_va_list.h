// The target's own va_list shape, shared with the existing C ABI owner.
// SysV x86_64: the parameter-array record of
// pcc/backend/self_backend_sysv_varargs.py. Linux arm64: AAPCS64's record,
// passed by value. Apple arm64 and wasm64: a char * cursor, the platform's
// own type (every variadic argument is in the stack area).
// No void-pointer replacement on any.
#ifndef _PCC_CXX_VA_LIST
#define _PCC_CXX_VA_LIST
#if defined(__linux__) && defined(__x86_64__)
struct __pcc_sysv_va_list {
    unsigned int gp_offset;
    unsigned int fp_offset;
    void *overflow_arg_area;
    void *reg_save_area;
};
typedef __pcc_sysv_va_list va_list[1];
#elif defined(__linux__) && defined(__aarch64__)
struct __pcc_aapcs64_va_list {
    void *__stack;
    void *__gr_top;
    void *__vr_top;
    int __gr_offs;
    int __vr_offs;
};
typedef __pcc_aapcs64_va_list va_list;
#elif defined(__APPLE__) && defined(__aarch64__) || defined(__wasm64__)
typedef char *va_list;
#else
#error owned C++ va_list currently requires a Linux, arm64 Darwin or wasm64 ABI
#endif
#endif
