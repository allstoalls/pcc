// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/containers.h"

namespace Ftl {

struct Hash128 {
    u64 lo = 0, hi = 0;
    bool operator==(const Hash128&) const = default;
    String hex() const {
        char buf[33];
        u64 w[2] = {hi, lo};
        for (int k = 0; k < 32; ++k) buf[k] = "0123456789abcdef"[(w[k / 16] >> (60 - 4 * (k % 16))) & 15];
        buf[32] = 0;
        return buf;
    }
};

class Hasher {
   public:
    Hasher& add(StringView s) {
        if (s.empty()) return *this;
        const char* p = s.data();
        usize n = s.size();
        len_ += n;
        if (fill_) {
#if FTLC_CUDA
            usize take = std::min(n, usize{16} - fill_);
#else
            usize take = min(n, usize{16} - fill_);
#endif
            std::memcpy(buf_ + fill_, p, take);
            fill_ += take, p += take, n -= take;
            if (fill_ < 16) return *this;
            block(buf_);
            fill_ = 0;
        }
        for (; n >= 16; p += 16, n -= 16) block(p);
        std::memcpy(buf_, p, n);
        fill_ = n;
        return *this;
    }
    Hasher& add_u64(u64 v) {
        if (fill_ == 8) {
            std::memcpy(buf_ + 8, &v, 8);
            len_ += 8;
            block(buf_);
            fill_ = 0;
            return *this;
        }
        if (fill_ == 0) {
            std::memcpy(buf_, &v, 8);
            len_ += 8;
            fill_ = 8;
            return *this;
        }
        char b[8];
        std::memcpy(b, &v, 8);
        return add(StringView(b, 8));
    }
    Hasher& field(StringView s) {
        add_u64(s.size()).add(s);
        static const char zeros[8] = {};
        if (s.size() % 8) add(StringView(zeros, 8 - s.size() % 8));
        return *this;
    }
    Hash128 finish() const {
        u64 a = a_, b = b_;
        char last[16] = {};
        std::memcpy(last, buf_, fill_);
        u64 x, y;
        std::memcpy(&x, last, 8);
        std::memcpy(&y, last + 8, 8);
        a = mum(a ^ x ^ k2, y ^ len_ ^ k3);
        b = mum(b ^ y ^ k0, x ^ (len_ << 1) ^ k1);
        Hash128 h;
        h.lo = mum(a ^ k1, b ^ k2);
        h.hi = mum(b ^ k3, a ^ h.lo ^ k0);
        return h;
    }

   private:
    static constexpr u64 k0 = 0xa0761d6478bd642fULL, k1 = 0xe7037ed1a0b428dbULL, k2 = 0x8ebc6af09c88c6e3ULL,
                         k3 = 0x589965cc75374cc3ULL;
    static u64 mum(u64 x, u64 y) {
        u128 r = u128(x) * y;
        return u64(r) ^ u64(r >> 64);
    }
    void block(const char* p) {
        u64 x, y;
        std::memcpy(&x, p, 8);
        std::memcpy(&y, p + 8, 8);
        u64 s = a_ ^ x, t = b_ ^ y;
        u128 r = u128(s) * t;
        a_ = u64(r) + (t << 23 | t >> 41);
        b_ = u64(r >> 64) + (s << 37 | s >> 27);
    }
    u64 a_ = 0x243f6a8885a308d3ULL, b_ = 0x13198a2e03707344ULL, len_ = 0;
    char buf_[16] = {};
    usize fill_ = 0;
};

inline Hash128 hash128(StringView s) { return Hasher().add(s).finish(); }

}
