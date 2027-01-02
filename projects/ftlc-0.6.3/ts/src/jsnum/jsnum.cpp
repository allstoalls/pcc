// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace JsNum {
Number nan() { return Number(Math::nan()); }
bool number_is_na_n(Number n) { return Math::is_na_n(double(n)); }
Number inf(int sign) { return Number(Math::inf(sign)); }
bool number_is_inf(Number n) { return Math::is_inf(double(n), 0); }

bool is_non_finite(double x) {
    constexpr i64 mask = 9218868437227405312LL;
    return (Math::float64bits(x) & mask) == mask;
}

u32 number_to_uint32(Number x) { return u32(JsNum::number_to_int32(x)); }

i32 number_to_int32(Number n) {
    auto x = double(n);
    if (auto smi = i32(x); double(smi) == x) return smi;
    if (is_non_finite(x)) return 0;
    x = Math::trunc(x);
    x = Math::mod(x, 4.294967296e+09);
    return i32(i64(x));
}

u32 number_to_shift_count(Number x) { return JsNum::number_to_uint32(x) & 31; }

Number number_signed_right_shift(Number x, Number y) {
    return Number(JsNum::number_to_int32(x) >> JsNum::number_to_shift_count(y));
}

Number number_unsigned_right_shift(Number x, Number y) {
    return Number(JsNum::number_to_uint32(x) >> JsNum::number_to_shift_count(y));
}

Number number_left_shift(Number x, Number y) {
    return Number(JsNum::number_to_int32(x) << JsNum::number_to_shift_count(y));
}

Number number_bitwise_not(Number x) { return Number(~JsNum::number_to_int32(x)); }
Number number_bitwise_or(Number x, Number y) { return Number(JsNum::number_to_int32(x) | JsNum::number_to_int32(y)); }
Number number_bitwise_and(Number x, Number y) { return Number(JsNum::number_to_int32(x) & JsNum::number_to_int32(y)); }
Number number_bitwise_xor(Number x, Number y) { return Number(JsNum::number_to_int32(x) ^ JsNum::number_to_int32(y)); }
Number number_abs(Number x) { return Number(Math::abs(double(x))); }

Number number_remainder(Number n, Number d) {
    if (number_is_na_n(n) || number_is_na_n(d) || number_is_inf(n) || d == 0) return nan();
    if (number_is_inf(d) || n == 0) return n;
    return Number(Math::mod(double(n), double(d)));
}

struct PseudoBigInt {
    bool negative{};
    Str base10_value{};
    bool operator==(const PseudoBigInt&) const = default;
    u64 hash() const { return hash_all(negative, base10_value); }
    Str string() {
        if (len(base10_value) == 0) return "0";
        if (negative) return Str("-") + base10_value;
        return base10_value;
    }

    int sign() {
        if (len(base10_value) == 0) return 0;
        if (negative) return -1;
        return 1;
    }

    int compare(PseudoBigInt other) {
        if (auto c = Cmp::compare(sign(), other.sign()); c != 0) return c;
        auto c = Cmp::compare(len(base10_value), len(other.base10_value));
        if (c == 0) c = Strings::compare(base10_value, other.base10_value);
        if (negative) c = -c;
        return c;
    }
};

PseudoBigInt new_pseudo_big_int(Str value, bool negative) {
    value = Strings::trim_left(value, "0");
    return PseudoBigInt{.negative = negative && len(value) != 0, .base10_value = value};
}

PseudoBigInt parse_valid_big_int(Str text) {
    bool negative{};
    tie(text, negative) = Strings::cut_prefix(text, "-");
    return new_pseudo_big_int(parse_pseudo_big_int(text), negative);
}

}
