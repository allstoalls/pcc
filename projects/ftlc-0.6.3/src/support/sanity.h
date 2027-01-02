// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#if __cplusplus <= 202002L
#error "ftlc requires C++23"
#elif !(defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__))) && !defined(__wasm__) && !defined(__ftl_host_os__)
#error "ftlc runs on x86-64 and arm64 Linux and, built by its own cross compiler, on macOS, Windows and WASI"
#elif !(defined(__GNUC__) || defined(__clang__) || defined(__FTLC__))
#error "ftlc builds with GCC, Clang or ftlc only"
#elif !defined(__FTLC__) && (defined(__clang__) ? __clang_major__ < 18 : __GNUC__ < 14)
#error "ftlc builds with GCC 14+ or Clang 18+ only"
#elif __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "ftlc writes target bytes from host objects: the host must be little-endian"
#elif defined(__FAST_MATH__)
#error "-ffast-math breaks IEEE semantics that constant folding relies on"
#elif !defined(__SIZEOF_INT128__)
#error "ftlc needs 128-bit integers (u128) for wide multiplications"
#endif

#include <climits>
#include <cstddef>
#include <cstdint>
#include <limits>

static_assert(CHAR_BIT == 8);
static_assert(sizeof(short) == 2 && sizeof(int) == 4);
static_assert(sizeof(long) == 8 && sizeof(long long) == 8);
#if defined(__wasm32__)
static_assert(sizeof(void*) == 4 && sizeof(std::size_t) == 8);
#else
static_assert(sizeof(void*) == 8 && sizeof(std::size_t) == 8);
#endif
static_assert(char(-1) < 0);
static_assert(int(0xFFFFFFFFu) == -1 && (-8 >> 1) == -4);
static_assert(std::numeric_limits<float>::is_iec559 && sizeof(float) == 4);
static_assert(std::numeric_limits<double>::is_iec559 && sizeof(double) == 8);
static_assert(alignof(std::max_align_t) <= 16);
