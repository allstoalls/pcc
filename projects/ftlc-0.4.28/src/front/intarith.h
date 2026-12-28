// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl {

struct IntOp {
    i64 v;
    bool ub;
};

inline IntOp int_op(char op, i64 a, i64 b, bool u, u32 bits, bool neg = false) {
    u64 ua = u64(a), b64 = u64(b);
    i64 r;
    bool o = false;
    switch (op) {
        case '+': o = __builtin_add_overflow(a, b, &r); break;
        case '-': o = __builtin_sub_overflow(a, b, &r); break;
        case '*': o = __builtin_mul_overflow(a, b, &r); break;
        case '/':
        case '%':
            if (!b) return {0, true};
            if (!u && b == -1)
                return {op == '/' ? i64(0 - ua) : 0,
                        a == (bits >= 64 ? INT64_MIN : i64(~u64{0} << (bits - 1)))};
            if (op == '/') return {u ? i64(ua / b64) : a / b, false};
            return {u ? i64(ua % b64) : a % b, false};
        default: {
            u32 n = shift_count(b, bits);
            return {op == 'l' ? i64(ua << n) : u ? i64(ua >> n) : a >> n, neg || b64 >= bits};
        }
    }
    return {r, !u && (o || (bits < 64 && r != i64(u64(r) << (64 - bits)) >> (64 - bits)))};
}

}
