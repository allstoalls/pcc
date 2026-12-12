// The target's own va_list shape, shared with the existing C ABI owner.
// SysV x86_64: the parameter-array record of
// pcc/backend/self_backend_sysv_varargs.py. Apple arm64: a char * cursor,
// the platform's own type (every variadic argument is in the stack area).
// No void-pointer replacement on either.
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
#elif defined(__APPLE__) && defined(__aarch64__)
typedef char *va_list;
#else
#error owned C++ va_list currently requires the Linux x86_64 or arm64 Darwin ABI
#endif
#endif
