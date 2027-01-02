// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "sanity.h"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <initializer_list>
#include <iterator>
#include <map>
#include <memory>
#include <queue>
#include <string>
#include <string_view>
#include <unordered_map>
#include <type_traits>
#include <unordered_set>
#include <utility>
#include <vector>

using u8   = std::uint8_t;   using u16   = std::uint16_t; using u32   = std::uint32_t;  using u64 = std::uint64_t;
using i8   = std::int8_t;    using i16   = std::int16_t;  using i32   = std::int32_t;   using i64 = std::int64_t;
__extension__ using u128 = unsigned __int128;
using f32  = float;          using f64   = double;
using uptr = std::uintptr_t; using usize = std::size_t;   using isize = std::ptrdiff_t;

inline f64 int_to_fp(i64 x, bool is_unsigned, bool to_float) {
    bool neg = !is_unsigned && x < 0;
    u64 m = neg ? 0 - u64(x) : u64(x);
    if (!to_float) return neg ? -f64(m) : f64(m);
    int sh = 0;
    while ((m >> sh) >= (1ull << 53)) ++sh;
    u64 kept = m >> sh;
    if (sh && (m & ((1ull << sh) - 1))) kept |= 1;
    f64 d = f64(kept) * f64(1ull << sh);
    return f64(f32(neg ? -d : d));
}

inline bool int_to_fp_exact(i64 x, bool is_unsigned, bool to_float) {
    bool neg = !is_unsigned && x < 0;
    u64 m = neg ? 0 - u64(x) : u64(x);
    int bits = to_float ? 24 : 53;
    return !m || (m >> std::countr_zero(m)) < (1ull << bits);
}

inline bool fp_fold_exact(char op, f64 x, f64 y, f64 r, bool to_float) {
    if (std::isnan(r)) return true;
    if (std::isinf(r)) return std::isinf(x) || std::isinf(y) || (op == '/' && y == 0);
    if (to_float && f64(f32(r)) != r) return false;
    switch (op) {
        case '+':
        case '-': {
            f64 b = op == '-' ? -y : y;
            if (r == 0) return x == 0 && b == 0 && std::signbit(x) == std::signbit(b);
            f64 bb = r - x;
            return (x - (r - bb)) + (b - bb) == 0;
        }
        case '*': return std::fabs(r) < 0x1p-967 && !to_float ? x == 0 || y == 0 : __builtin_fma(x, y, -r) == 0;
        case '/':
            return (std::fabs(x) < 0x1p-967 || std::fabs(r) < 0x1p-1022) && !to_float ? x == 0 && y != 0
                                                                                      : y != 0 && __builtin_fma(r, y, -x) == 0;
        default: return true;
    }
}

inline f32 f32_value(f64 x) {
    if (x == x) return f32(x);
    u64 b = std::bit_cast<u64>(x);
    u32 m = u32(b >> 29) & 0x7FFFFF;
    return std::bit_cast<f32>(u32(b >> 63) << 31 | 0x7F800000u | (m ? m : 0x400000u));
}
inline f64 f32_as_f64(f32 x) {
    if (x == x) return f64(x);
    u32 b = std::bit_cast<u32>(x);
    return std::bit_cast<f64>(u64{b >> 31} << 63 | u64{0x7FF} << 52 | u64{b & 0x7FFFFF} << 29);
}

using String = std::string;
using StringView = std::string_view;

template <typename T, usize N>                      using Array        = std::array<T, N>;
template <typename Signature>                       using Function     = std::function<Signature>;
template <typename T>                               using InitList     = std::initializer_list<T>;
template <typename K, typename V>                   using OrderedMap   = std::map<K, V>;
template <typename T, typename U>                   using Pair         = std::pair<T, U>;
template <typename T>                               using Shared       = std::shared_ptr<T>;
template <typename T>                               using Unique       = std::unique_ptr<T>;
template <typename K, typename V, typename... Hash> using UnorderedMap = std::unordered_map<K, V, Hash...>;
template <typename T, typename... Hash>             using UnorderedSet = std::unordered_set<T, Hash...>;

struct StringHash {
    using is_transparent = void;
    usize operator()(std::string_view s) const { return std::hash<std::string_view>{}(s); }
};
struct StringEq {
    using is_transparent = void;
    bool operator()(std::string_view a, std::string_view b) const { return a == b; }
};
template <typename V> using StringMap = std::unordered_map<std::string, V, StringHash, StringEq>;
template <typename T> using Vec       = std::vector<T>;

template <typename V>
auto take_back(V& v) {
    typename V::value_type x = std::move(v.back());
    v.pop_back();
    return x;
}

template <typename V>
void sort_unique(V& v) {
    std::sort(v.begin(), v.end());
    v.erase(std::unique(v.begin(), v.end()), v.end());
}

template <class It, class T, class Less>
It lower_bound_from(It it, It end, const T& v, Less less) {
    It hi = it;
    for (std::ptrdiff_t step = 1; hi != end && less(*hi, v); step *= 2)
        it = hi + 1, hi = end - hi > step ? hi + step : end;
    return std::lower_bound(it, hi, v, less);
}

template <typename T, u32 N>
class SmallVec {
#if FTLC_CUDA
    static_assert(std::is_trivially_copy_constructible_v<T> && std::is_trivially_destructible_v<T>,
                  "SmallVec: elements that memcpy can copy");
#else
    static_assert(std::is_trivially_copyable_v<T>, "SmallVec: trivially copyable elements");
#endif

   public:
    using value_type = T;
    using iterator = T*;
    using const_iterator = const T*;
    using size_type = usize;

    SmallVec() = default;
    SmallVec(InitList<T> l) { assign(l.begin(), l.end()); }
    SmallVec(const SmallVec& o) { assign(o.begin(), o.end()); }
    SmallVec(SmallVec&& o) noexcept { take(o); }
    ~SmallVec() {
        if (p_ != inline_buf()) std::free(p_);
    }
    SmallVec& operator=(const SmallVec& o) {
        if (this != &o) assign(o.begin(), o.end());
        return *this;
    }
    SmallVec& operator=(SmallVec&& o) noexcept {
        if (this != &o) {
            if (p_ != inline_buf()) std::free(p_);
            take(o);
        }
        return *this;
    }
    SmallVec& operator=(InitList<T> l) {
        assign(l.begin(), l.end());
        return *this;
    }
    [[gnu::always_inline]] void init_inline(const T* v, usize k) {
        for (usize j = 0; j < k; ++j) reinterpret_cast<T*>(buf_)[j] = v[j];
        n_ = u32(k);
    }

    T* data() { return p_; }
    const T* data() const { return p_; }
    T* begin() { return p_; }
    T* end() { return p_ + n_; }
    const T* begin() const { return p_; }
    const T* end() const { return p_ + n_; }
    usize size() const { return n_; }
    bool empty() const { return n_ == 0; }
    T& operator[](usize k) { return p_[k]; }
    const T& operator[](usize k) const { return p_[k]; }
    T& front() { return p_[0]; }
    const T& front() const { return p_[0]; }
    T& back() { return p_[n_ - 1]; }
    const T& back() const { return p_[n_ - 1]; }

    void clear() { n_ = 0; }
    void reserve(usize k) {
        if (k > cap_) grow(k);
    }
    void push_back(const T& v) {
        if (n_ == cap_) [[unlikely]]
            return push_slow(v);
        p_[n_++] = v;
    }
    [[gnu::noinline]] void push_slow(T v) {
        grow(n_ + 1);
        p_[n_++] = v;
    }
    template <typename... A>
    T& emplace_back(A&&... args) {
        push_back(T{std::forward<A>(args)...});
        return back();
    }
    void append(const T* first, const T* last) {
        usize k = usize(last - first);
        if (n_ + k > cap_) [[unlikely]]
            grow(n_ + k);
        for (T* d = p_ + n_; first != last; ++first, ++d) *d = *first;
        n_ += u32(k);
    }
    void pop_back() { --n_; }
    void resize(usize k, T v = T{}) {
        reserve(k);
        for (usize j = n_; j < k; ++j) p_[j] = v;
        n_ = u32(k);
    }
    void assign(usize k, T v) {
        n_ = 0;
        resize(k, v);
    }
    template <std::forward_iterator It>
    [[gnu::always_inline]] void assign(It first, It last) {
        usize k = usize(std::distance(first, last));
        n_ = 0;
        if (k > cap_) [[unlikely]]
            grow(k);
        T* d = p_;
        for (; first != last; ++first) *d++ = *first;
        n_ = u32(k);
    }
    void assign(InitList<T> l) { assign(l.begin(), l.end()); }
    T* erase(const T* pos) { return erase(pos, pos + 1); }
    T* erase(const T* first, const T* last) {
        usize at = usize(first - p_), cnt = usize(last - first);
        std::memmove(static_cast<void*>(p_ + at), p_ + at + cnt, (n_ - at - cnt) * sizeof(T));
        n_ -= u32(cnt);
        return p_ + at;
    }
    void release() {
        if (p_ != inline_buf()) std::free(p_);
        p_ = inline_buf();
        n_ = 0;
        cap_ = N;
    }
    bool operator==(const SmallVec& o) const { return n_ == o.n_ && std::equal(begin(), end(), o.begin()); }

   private:
    T* inline_buf() { return reinterpret_cast<T*>(buf_); }
    void take(SmallVec& o) {
        n_ = o.n_;
        if (o.p_ == o.inline_buf()) {
            p_ = inline_buf();
            cap_ = N;
            std::memcpy(static_cast<void*>(buf_), o.buf_, sizeof(buf_));
        } else {
            p_ = o.p_;
            cap_ = o.cap_;
        }
        o.p_ = o.inline_buf();
        o.n_ = 0;
        o.cap_ = N;
    }
    void grow(usize k) {
        usize c = std::max<usize>(k, 2 * usize(cap_));
        T* p = static_cast<T*>(std::malloc(c * sizeof(T)));
        if (!p) std::abort();
        std::memcpy(static_cast<void*>(p), p_, n_ * sizeof(T));
        if (p_ != inline_buf()) std::free(p_);
        p_ = p;
        cap_ = u32(c);
    }
    T* p_ = reinterpret_cast<T*>(buf_);
    u32 n_ = 0, cap_ = N;
    alignas(T) unsigned char buf_[N * sizeof(T)];
};

alignas(8) inline constinit u32 thin_none[2] = {};
template <typename A, typename B>
struct PlainPair {
    A first;
    B second;
    bool operator==(const PlainPair&) const = default;
};
template <typename T>
class ThinVec;
template <typename T>
struct ListRef {
    const T* p;
    usize n;
    ListRef(const Vec<T>& v) : p(v.data()), n(v.size()) {}
    ListRef(const ThinVec<T>& v);
    ListRef(InitList<T> l) : p(l.begin()), n(l.size()) {}
    const T* begin() const { return p; }
    const T* end() const { return p + n; }
    usize size() const { return n; }
    bool empty() const { return !n; }
    const T& operator[](usize i) const { return p[i]; }
    const T& back() const { return p[n - 1]; }
    Vec<T> vec() const { return Vec<T>(p, p + n); }
};

template <typename T>
class ThinVec {
    static_assert(std::is_trivially_copyable_v<T> && alignof(T) <= 8, "ThinVec: elements that memcpy moves");

   public:
    using value_type = T;
    using iterator = T*;
    using const_iterator = const T*;
    using size_type = usize;

    ThinVec() = default;
    ThinVec(InitList<T> l) { copy(l.begin(), l.size()); }
    template <std::input_iterator It>
    ThinVec(It first, It last) { insert(end(), first, last); }
    ThinVec(const Vec<T>& o) { copy(o.data(), o.size()); }
    ThinVec(ListRef<T> o) { copy(o.p, o.n); }
    ThinVec(const ThinVec& o) { copy(o.data(), o.size()); }
    ThinVec(ThinVec&& o) noexcept : h_(o.h_) { o.h_ = thin_none; }
    ~ThinVec() {
        if (h_ != thin_none) std::free(h_);
    }
    ThinVec& operator=(const ThinVec& o) {
        if (this != &o) clear(), copy(o.data(), o.size());
        return *this;
    }
    ThinVec& operator=(ThinVec&& o) noexcept {
        if (this != &o) {
            if (h_ != thin_none) std::free(h_);
            h_ = o.h_, o.h_ = thin_none;
        }
        return *this;
    }
    Vec<T> vec() const { return Vec<T>(begin(), end()); }

    T* data() { return reinterpret_cast<T*>(h_ + 2); }
    const T* data() const { return reinterpret_cast<const T*>(h_ + 2); }
    T* begin() { return data(); }
    T* end() { return data() + h_[0]; }
    const T* begin() const { return data(); }
    const T* end() const { return data() + h_[0]; }
    usize size() const { return h_[0]; }
    bool empty() const { return !h_[0]; }
    T& operator[](usize k) { return data()[k]; }
    const T& operator[](usize k) const { return data()[k]; }
    T& at(usize k) {
        if (k >= size()) std::abort();
        return data()[k];
    }
    auto rbegin() const { return std::reverse_iterator(end()); }
    auto rend() const { return std::reverse_iterator(begin()); }
    T& front() { return *data(); }
    const T& front() const { return *data(); }
    T& back() { return end()[-1]; }
    const T& back() const { return end()[-1]; }

    void clear() { h_ != thin_none ? void(h_[0] = 0) : void(); }
    void reserve(usize k) {
        if (k > h_[1]) grow(k);
    }
    void push_back(const T& v) {
        if (h_[0] == h_[1]) [[unlikely]]
            return push_slow(v);
        new (static_cast<void*>(end())) T(v);
        ++h_[0];
    }
    template <typename... A>
    T& emplace_back(A&&... args) {
        push_back(T{std::forward<A>(args)...});
        return back();
    }
    void pop_back() { --h_[0]; }
    void resize(usize k, T v = T{}) {
        if (k == size()) return;
        reserve(k);
        for (usize j = size(); j < k; ++j) new (static_cast<void*>(data() + j)) T(v);
        h_[0] = u32(k);
    }
    void assign(usize k, T v) {
        clear();
        resize(k, v);
    }
    template <std::input_iterator It>
    void assign(It first, It last) {
        clear();
        insert(end(), first, last);
    }
    T* insert(const T* pos, T v) {
        T* p = open(pos, 1);
        return new (static_cast<void*>(p)) T(v);
    }
    template <std::input_iterator It>
    T* insert(const T* pos, It first, It last) {
        if constexpr (!std::forward_iterator<It>) {
            ThinVec t;
            for (; first != last; ++first) t.push_back(*first);
            return insert(pos, t.begin(), t.end());
        }
        usize k = usize(std::distance(first, last));
        if (!k) return data() + (pos - data());
        T *p = open(pos, k), *d = p;
        for (; first != last; ++first, ++d) new (static_cast<void*>(d)) T(*first);
        return p;
    }
    T* erase(const T* pos) { return erase(pos, pos + 1); }
    T* erase(const T* first, const T* last) {
        T* p = data() + (first - data());
        if (first == last) return p;
        std::memmove(static_cast<void*>(p), last, usize(end() - last) * sizeof(T));
        h_[0] -= u32(last - first);
        return p;
    }
    void erase_value(T x) { erase(std::remove(begin(), end(), x), end()); }
    bool operator==(const ThinVec& o) const { return size() == o.size() && std::equal(begin(), end(), o.begin()); }

   private:
    void copy(const T* p, usize n) {
        if (!n) return;
        reserve(n);
        std::memcpy(static_cast<void*>(data()), p, n * sizeof(T));
        h_[0] = u32(n);
    }
    [[gnu::noinline]] void push_slow(T v) {
        grow(std::max<usize>(size() + 1, 24 / sizeof(T)));
        new (static_cast<void*>(end())) T(v);
        ++h_[0];
    }
    T* open(const T* pos, usize k) {
        usize at = usize(pos - data()), n = size();
        reserve(n + k);
        T* p = data() + at;
        std::memmove(static_cast<void*>(p + k), p, (n - at) * sizeof(T));
        h_[0] = u32(n + k);
        return p;
    }
    [[gnu::noinline]] void grow(usize k) {
        usize n = std::min<usize>(std::max<usize>(k, 2 * usize(h_[1])), UINT32_MAX);
        if (k > n) std::abort();
        usize bytes = (8 + n * sizeof(T) + 15) & ~usize{15};
        u32* h = static_cast<u32*>(std::malloc(bytes));
        if (!h) std::abort();
        h[0] = h_[0], h[1] = u32((bytes - 8) / sizeof(T));
        if (h_ != thin_none) {
            std::memcpy(h + 2, h_ + 2, h_[0] * sizeof(T));
            std::free(h_);
        }
        h_ = h;
    }
    u32* h_ = thin_none;
};
template <typename T>
ListRef<T>::ListRef(const ThinVec<T>& v) : p(v.data()), n(v.size()) {}

inline Vec<StringView> split(StringView s, char sep) {
    Vec<StringView> r;
    for (usize b = 0;;) {
        usize e = s.find(sep, b);
        r.push_back(s.substr(b, e == StringView::npos ? StringView::npos : e - b));
        if (e == StringView::npos) return r;
        b = e + 1;
    }
}
