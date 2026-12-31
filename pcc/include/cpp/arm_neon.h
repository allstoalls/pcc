/* The vector types of the Arm C Language Extensions' <arm_neon.h> and the
 * intrinsics that load, store, fill, add, subtract, compare for equality,
 * combine bits, read or write one lane, or reinterpret a vector.
 *
 * float16_t is `__fp16`, the type of Arm's C ABI for a stored binary16 value.
 * A vector is a `vector_size` type here, which the Itanium C++ ABI encodes in
 * another way than Arm's names. A use of any other intrinsic is diagnosed.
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

typedef int8_t int8x8_t __attribute__((vector_size(8)));
typedef int8_t int8x16_t __attribute__((vector_size(16)));
typedef int16_t int16x4_t __attribute__((vector_size(8)));
typedef int16_t int16x8_t __attribute__((vector_size(16)));
typedef int32_t int32x2_t __attribute__((vector_size(8)));
typedef int32_t int32x4_t __attribute__((vector_size(16)));
typedef int64_t int64x2_t __attribute__((vector_size(16)));
typedef uint8_t uint8x8_t __attribute__((vector_size(8)));
typedef uint8_t uint8x16_t __attribute__((vector_size(16)));
typedef uint16_t uint16x4_t __attribute__((vector_size(8)));
typedef uint16_t uint16x8_t __attribute__((vector_size(16)));
typedef uint32_t uint32x2_t __attribute__((vector_size(8)));
typedef uint32_t uint32x4_t __attribute__((vector_size(16)));
typedef uint64_t uint64x2_t __attribute__((vector_size(16)));
typedef float32_t float32x2_t __attribute__((vector_size(8)));
typedef float32_t float32x4_t __attribute__((vector_size(16)));
typedef float64_t float64x2_t __attribute__((vector_size(16)));

#define _PCC_NEON static inline __attribute__((always_inline, unused))
#define _PCC_NEON_MOVES(Q, S, V, E) \
    _PCC_NEON V vld1##Q##_##S(const E *from) { V value; __builtin_memcpy(&value, from, sizeof(V)); return value; } \
    _PCC_NEON void vst1##Q##_##S(E *to, V value) { __builtin_memcpy(to, &value, sizeof(V)); } \
    _PCC_NEON V vdup##Q##_n_##S(E value) { return value - (V){}; } \
    _PCC_NEON V vmov##Q##_n_##S(E value) { return value - (V){}; } \
    _PCC_NEON V vadd##Q##_##S(V a, V b) { return a + b; } \
    _PCC_NEON V vsub##Q##_##S(V a, V b) { return a - b; } \
    _PCC_NEON E vget##Q##_lane_##S(V value, int lane) { return value[lane]; } \
    _PCC_NEON V vset##Q##_lane_##S(E element, V value, int lane) { value[lane] = element; return value; }
#define _PCC_NEON_BITS(Q, S, V, U) \
    _PCC_NEON V vand##Q##_##S(V a, V b) { return a & b; } \
    _PCC_NEON V vorr##Q##_##S(V a, V b) { return a | b; } \
    _PCC_NEON V veor##Q##_##S(V a, V b) { return a ^ b; } \
    _PCC_NEON V vbic##Q##_##S(V a, V b) { return a & ~b; }
#define _PCC_NEON_EQUAL(Q, S, V, U) \
    _PCC_NEON U vceq##Q##_##S(V a, V b) { return (U)(a == b); }

_PCC_NEON_MOVES(, s8, int8x8_t, int8_t)
_PCC_NEON_BITS(, s8, int8x8_t, uint8x8_t)
_PCC_NEON_EQUAL(, s8, int8x8_t, uint8x8_t)
_PCC_NEON_MOVES(, s16, int16x4_t, int16_t)
_PCC_NEON_BITS(, s16, int16x4_t, uint16x4_t)
_PCC_NEON_EQUAL(, s16, int16x4_t, uint16x4_t)
_PCC_NEON_MOVES(, s32, int32x2_t, int32_t)
_PCC_NEON_BITS(, s32, int32x2_t, uint32x2_t)
_PCC_NEON_EQUAL(, s32, int32x2_t, uint32x2_t)
_PCC_NEON_MOVES(, u8, uint8x8_t, uint8_t)
_PCC_NEON_BITS(, u8, uint8x8_t, uint8x8_t)
_PCC_NEON_EQUAL(, u8, uint8x8_t, uint8x8_t)
_PCC_NEON_MOVES(, u16, uint16x4_t, uint16_t)
_PCC_NEON_BITS(, u16, uint16x4_t, uint16x4_t)
_PCC_NEON_EQUAL(, u16, uint16x4_t, uint16x4_t)
_PCC_NEON_MOVES(, u32, uint32x2_t, uint32_t)
_PCC_NEON_BITS(, u32, uint32x2_t, uint32x2_t)
_PCC_NEON_EQUAL(, u32, uint32x2_t, uint32x2_t)
_PCC_NEON_MOVES(, f32, float32x2_t, float32_t)
_PCC_NEON_EQUAL(, f32, float32x2_t, uint32x2_t)
_PCC_NEON_MOVES(q, s8, int8x16_t, int8_t)
_PCC_NEON_BITS(q, s8, int8x16_t, uint8x16_t)
_PCC_NEON_EQUAL(q, s8, int8x16_t, uint8x16_t)
_PCC_NEON_MOVES(q, s16, int16x8_t, int16_t)
_PCC_NEON_BITS(q, s16, int16x8_t, uint16x8_t)
_PCC_NEON_EQUAL(q, s16, int16x8_t, uint16x8_t)
_PCC_NEON_MOVES(q, s32, int32x4_t, int32_t)
_PCC_NEON_BITS(q, s32, int32x4_t, uint32x4_t)
_PCC_NEON_EQUAL(q, s32, int32x4_t, uint32x4_t)
_PCC_NEON_MOVES(q, s64, int64x2_t, int64_t)
_PCC_NEON_BITS(q, s64, int64x2_t, uint64x2_t)
_PCC_NEON_EQUAL(q, s64, int64x2_t, uint64x2_t)
_PCC_NEON_MOVES(q, u8, uint8x16_t, uint8_t)
_PCC_NEON_BITS(q, u8, uint8x16_t, uint8x16_t)
_PCC_NEON_EQUAL(q, u8, uint8x16_t, uint8x16_t)
_PCC_NEON_MOVES(q, u16, uint16x8_t, uint16_t)
_PCC_NEON_BITS(q, u16, uint16x8_t, uint16x8_t)
_PCC_NEON_EQUAL(q, u16, uint16x8_t, uint16x8_t)
_PCC_NEON_MOVES(q, u32, uint32x4_t, uint32_t)
_PCC_NEON_BITS(q, u32, uint32x4_t, uint32x4_t)
_PCC_NEON_EQUAL(q, u32, uint32x4_t, uint32x4_t)
_PCC_NEON_MOVES(q, u64, uint64x2_t, uint64_t)
_PCC_NEON_BITS(q, u64, uint64x2_t, uint64x2_t)
_PCC_NEON_EQUAL(q, u64, uint64x2_t, uint64x2_t)
_PCC_NEON_MOVES(q, f32, float32x4_t, float32_t)
_PCC_NEON_EQUAL(q, f32, float32x4_t, uint32x4_t)
_PCC_NEON_MOVES(q, f64, float64x2_t, float64_t)
_PCC_NEON_EQUAL(q, f64, float64x2_t, uint64x2_t)

/* Vectors of the same size, whose bits keep their places. */
#define _PCC_NEON_SAME(Q, S, V, T, W) \
    _PCC_NEON V vreinterpret##Q##_##S##_##T(W value) { return (V)value; }
_PCC_NEON_SAME(, s8, int8x8_t, s16, int16x4_t)
_PCC_NEON_SAME(, s8, int8x8_t, s32, int32x2_t)
_PCC_NEON_SAME(, s8, int8x8_t, u8, uint8x8_t)
_PCC_NEON_SAME(, s8, int8x8_t, u16, uint16x4_t)
_PCC_NEON_SAME(, s8, int8x8_t, u32, uint32x2_t)
_PCC_NEON_SAME(, s8, int8x8_t, f32, float32x2_t)
_PCC_NEON_SAME(, s16, int16x4_t, s8, int8x8_t)
_PCC_NEON_SAME(, s16, int16x4_t, s32, int32x2_t)
_PCC_NEON_SAME(, s16, int16x4_t, u8, uint8x8_t)
_PCC_NEON_SAME(, s16, int16x4_t, u16, uint16x4_t)
_PCC_NEON_SAME(, s16, int16x4_t, u32, uint32x2_t)
_PCC_NEON_SAME(, s16, int16x4_t, f32, float32x2_t)
_PCC_NEON_SAME(, s32, int32x2_t, s8, int8x8_t)
_PCC_NEON_SAME(, s32, int32x2_t, s16, int16x4_t)
_PCC_NEON_SAME(, s32, int32x2_t, u8, uint8x8_t)
_PCC_NEON_SAME(, s32, int32x2_t, u16, uint16x4_t)
_PCC_NEON_SAME(, s32, int32x2_t, u32, uint32x2_t)
_PCC_NEON_SAME(, s32, int32x2_t, f32, float32x2_t)
_PCC_NEON_SAME(, u8, uint8x8_t, s8, int8x8_t)
_PCC_NEON_SAME(, u8, uint8x8_t, s16, int16x4_t)
_PCC_NEON_SAME(, u8, uint8x8_t, s32, int32x2_t)
_PCC_NEON_SAME(, u8, uint8x8_t, u16, uint16x4_t)
_PCC_NEON_SAME(, u8, uint8x8_t, u32, uint32x2_t)
_PCC_NEON_SAME(, u8, uint8x8_t, f32, float32x2_t)
_PCC_NEON_SAME(, u16, uint16x4_t, s8, int8x8_t)
_PCC_NEON_SAME(, u16, uint16x4_t, s16, int16x4_t)
_PCC_NEON_SAME(, u16, uint16x4_t, s32, int32x2_t)
_PCC_NEON_SAME(, u16, uint16x4_t, u8, uint8x8_t)
_PCC_NEON_SAME(, u16, uint16x4_t, u32, uint32x2_t)
_PCC_NEON_SAME(, u16, uint16x4_t, f32, float32x2_t)
_PCC_NEON_SAME(, u32, uint32x2_t, s8, int8x8_t)
_PCC_NEON_SAME(, u32, uint32x2_t, s16, int16x4_t)
_PCC_NEON_SAME(, u32, uint32x2_t, s32, int32x2_t)
_PCC_NEON_SAME(, u32, uint32x2_t, u8, uint8x8_t)
_PCC_NEON_SAME(, u32, uint32x2_t, u16, uint16x4_t)
_PCC_NEON_SAME(, u32, uint32x2_t, f32, float32x2_t)
_PCC_NEON_SAME(, f32, float32x2_t, s8, int8x8_t)
_PCC_NEON_SAME(, f32, float32x2_t, s16, int16x4_t)
_PCC_NEON_SAME(, f32, float32x2_t, s32, int32x2_t)
_PCC_NEON_SAME(, f32, float32x2_t, u8, uint8x8_t)
_PCC_NEON_SAME(, f32, float32x2_t, u16, uint16x4_t)
_PCC_NEON_SAME(, f32, float32x2_t, u32, uint32x2_t)
_PCC_NEON_SAME(q, s8, int8x16_t, s16, int16x8_t)
_PCC_NEON_SAME(q, s8, int8x16_t, s32, int32x4_t)
_PCC_NEON_SAME(q, s8, int8x16_t, s64, int64x2_t)
_PCC_NEON_SAME(q, s8, int8x16_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, s8, int8x16_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, s8, int8x16_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, s8, int8x16_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, s8, int8x16_t, f32, float32x4_t)
_PCC_NEON_SAME(q, s8, int8x16_t, f64, float64x2_t)
_PCC_NEON_SAME(q, s16, int16x8_t, s8, int8x16_t)
_PCC_NEON_SAME(q, s16, int16x8_t, s32, int32x4_t)
_PCC_NEON_SAME(q, s16, int16x8_t, s64, int64x2_t)
_PCC_NEON_SAME(q, s16, int16x8_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, s16, int16x8_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, s16, int16x8_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, s16, int16x8_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, s16, int16x8_t, f32, float32x4_t)
_PCC_NEON_SAME(q, s16, int16x8_t, f64, float64x2_t)
_PCC_NEON_SAME(q, s32, int32x4_t, s8, int8x16_t)
_PCC_NEON_SAME(q, s32, int32x4_t, s16, int16x8_t)
_PCC_NEON_SAME(q, s32, int32x4_t, s64, int64x2_t)
_PCC_NEON_SAME(q, s32, int32x4_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, s32, int32x4_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, s32, int32x4_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, s32, int32x4_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, s32, int32x4_t, f32, float32x4_t)
_PCC_NEON_SAME(q, s32, int32x4_t, f64, float64x2_t)
_PCC_NEON_SAME(q, s64, int64x2_t, s8, int8x16_t)
_PCC_NEON_SAME(q, s64, int64x2_t, s16, int16x8_t)
_PCC_NEON_SAME(q, s64, int64x2_t, s32, int32x4_t)
_PCC_NEON_SAME(q, s64, int64x2_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, s64, int64x2_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, s64, int64x2_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, s64, int64x2_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, s64, int64x2_t, f32, float32x4_t)
_PCC_NEON_SAME(q, s64, int64x2_t, f64, float64x2_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, s8, int8x16_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, s16, int16x8_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, s32, int32x4_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, s64, int64x2_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, f32, float32x4_t)
_PCC_NEON_SAME(q, u8, uint8x16_t, f64, float64x2_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, s8, int8x16_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, s16, int16x8_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, s32, int32x4_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, s64, int64x2_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, f32, float32x4_t)
_PCC_NEON_SAME(q, u16, uint16x8_t, f64, float64x2_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, s8, int8x16_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, s16, int16x8_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, s32, int32x4_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, s64, int64x2_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, f32, float32x4_t)
_PCC_NEON_SAME(q, u32, uint32x4_t, f64, float64x2_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, s8, int8x16_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, s16, int16x8_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, s32, int32x4_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, s64, int64x2_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, f32, float32x4_t)
_PCC_NEON_SAME(q, u64, uint64x2_t, f64, float64x2_t)
_PCC_NEON_SAME(q, f32, float32x4_t, s8, int8x16_t)
_PCC_NEON_SAME(q, f32, float32x4_t, s16, int16x8_t)
_PCC_NEON_SAME(q, f32, float32x4_t, s32, int32x4_t)
_PCC_NEON_SAME(q, f32, float32x4_t, s64, int64x2_t)
_PCC_NEON_SAME(q, f32, float32x4_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, f32, float32x4_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, f32, float32x4_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, f32, float32x4_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, f32, float32x4_t, f64, float64x2_t)
_PCC_NEON_SAME(q, f64, float64x2_t, s8, int8x16_t)
_PCC_NEON_SAME(q, f64, float64x2_t, s16, int16x8_t)
_PCC_NEON_SAME(q, f64, float64x2_t, s32, int32x4_t)
_PCC_NEON_SAME(q, f64, float64x2_t, s64, int64x2_t)
_PCC_NEON_SAME(q, f64, float64x2_t, u8, uint8x16_t)
_PCC_NEON_SAME(q, f64, float64x2_t, u16, uint16x8_t)
_PCC_NEON_SAME(q, f64, float64x2_t, u32, uint32x4_t)
_PCC_NEON_SAME(q, f64, float64x2_t, u64, uint64x2_t)
_PCC_NEON_SAME(q, f64, float64x2_t, f32, float32x4_t)

#undef _PCC_NEON_MOVES
#undef _PCC_NEON_BITS
#undef _PCC_NEON_EQUAL
#undef _PCC_NEON_SAME
#undef _PCC_NEON

#endif
