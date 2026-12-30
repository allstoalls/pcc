/* The scalar types of the Arm C Language Extensions' <arm_neon.h>.
 *
 * float16_t is `__fp16`, the type of Arm's C ABI for a stored binary16 value.
 * The vector types and the intrinsics are not provided, so a use of them is
 * diagnosed.
 */
#ifndef PCC_OWNED_CPP_ARM_NEON
#define PCC_OWNED_CPP_ARM_NEON

#pragma GCC system_header

#if !defined(__aarch64__)
#error "pcc: <arm_neon.h> needs an AArch64 target"
#endif

#include <stdint.h>

typedef __fp16 float16_t;
typedef float float32_t;
typedef double float64_t;

#endif
