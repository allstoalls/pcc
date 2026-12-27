// The exceptions that the containers and strings throw. <stdexcept> defines
// these functions, and its classes need std::string first.
#ifndef _PCC_CXX_THROW
#define _PCC_CXX_THROW

#pragma GCC system_header

namespace std {
[[noreturn]] inline void __pcc_throw_length_error(const char *__what);
[[noreturn]] inline void __pcc_throw_out_of_range(const char *__what);
[[noreturn]] inline void __pcc_throw_invalid_argument(const char *__what);
[[noreturn]] inline void __pcc_throw_overflow_error(const char *__what);
}
#endif
