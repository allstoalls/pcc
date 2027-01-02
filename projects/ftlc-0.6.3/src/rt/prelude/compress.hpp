// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/compress.h
namespace ftl::compress {
enum class effort { fast, small };
struct limits {
  size_t max_size = 256 << 20;
  size_t max_window = 128 << 20;
};
inline unsigned crc32(string_view data, unsigned before = 0) {
  return __ftl_crc32(before, (const unsigned char*)data.data(), data.size());
}

template <class Z> class __packer {
 public:
  static constexpr bool __zstd = is_same_v<Z, __ftl_zstd>;
  static constexpr size_t __block = 1 << 17;
  __packer(effort e, size_t size)
      : __z(make_unique_for_overwrite<Z>()), __out(make_unique_for_overwrite<unsigned char[]>(__block + 256)) {
    bool small = e == effort::small;
    int need = bit_width(size | 255), window = __zstd ? min(small ? 23 : 21, max(need, 10)) : 15,
        chain = min(window, need);
    int head = min(__zstd ? small ? 18 : 17 : 16, need);
    if (__zstd && !small) chain = min(16, need);
    if (small) ++chain, __p = make_unique_for_overwrite<__ftl_prices>(), __p->known = 0;
    __table.resize((1ul << head) + (1ul << chain));
    auto& z = __z->lz;
    z = {};
    z.head = __table.data(), z.chain = z.head + (1ul << head), z.head_log = head, z.chain_log = chain;
    z.window = 1u << window, z.depth = small ? 32 : __zstd ? 0 : 12, z.lazy = 1, z.reps = __zstd, z.prices = __p.get();
    z.enough = small ? __zstd ? 256 : 258 : 64;
    __z->w = {__out.get(), 0, 0};
  }
  void __add(string& out, const unsigned char* b, size_t from, size_t to, bool last) {
    b += __gone, from -= __gone, to -= __gone;
    do {
      if (from > 1u << 30) {
        size_t by = from - __z->lz.window;
        __ftl_lz_moved(&__z->lz, by), b += by, from -= by, to -= by, __gone += by;
      }
      size_t end = min(to, from + __block);
      if constexpr (__zstd) __ftl_zstd_block(__z.get(), b, from, end, last && end == to);
      else __ftl_deflate_block(__z.get(), b, from, end, last && end == to);
      __take(out), from = end;
    } while (from < to);
  }
  void __take(string& out) {
    out.append((const char*)__out.get(), __z->w.at - __out.get());
    __z->w.at = __out.get();
  }
  unique_ptr<Z> __z;
  size_t __gone = 0;

 private:
  unique_ptr<unsigned char[]> __out;
  unique_ptr<__ftl_prices> __p;
  vector<unsigned> __table;
};
template <class Z> class __packing {
 public:
  explicit __packing(effort e = effort::fast) : __e(e) {}
  string update(string_view part) {
    string out;
    __n += part.size();
    if constexpr (!__packer<Z>::__zstd) __crc = crc32(part, __crc);
    while (!part.empty()) {
      size_t k = min(part.size(), __packer<Z>::__block - (__b.size() - __done));
      __b.append(part.substr(0, k)), part.remove_prefix(k);
      if (__b.size() - __done == __packer<Z>::__block && !part.empty()) __write(out, false);
    }
    return out;
  }
  string flush() {
    string out;
    if (__b.size() > __done) __write(out, false);
    if constexpr (!__packer<Z>::__zstd)
      if (__p) __ftl_deflate_block(__p->__z.get(), (const unsigned char*)"", 0, 0, 0), __p->__take(out);
    return out;
  }
  string finish() {
    string out;
    __write(out, true);
    *this = __packing(__e);
    return out;
  }
  static string __whole(string_view data, effort e) {
    string out;
    __packer<Z> p(e, data.size());
    __begin(out, p, e, data.size(), true);
    p.__add(out, (const unsigned char*)data.data(), 0, data.size(), true);
    if constexpr (!__packer<Z>::__zstd) __end(out, p, crc32(data), data.size());
    return out;
  }

 private:
  static void __begin(string& out, __packer<Z>& p, effort e, size_t size, bool sized) {
    if constexpr (__packer<Z>::__zstd) __ftl_zstd_begin(p.__z.get(), size, sized), p.__take(out);
    else out.append({'\x1f', '\x8b', 8, 0, 0, 0, 0, 0, e == effort::small ? '\2' : '\0', '\xff'});
  }
  static void __end(string& out, __packer<Z>& p, unsigned crc, unsigned size) {
    if (p.__z->w.have) out += (char)p.__z->w.buf;
    out.append((const char*)&crc, 4).append((const char*)&size, 4);
  }
  void __write(string& out, bool last) {
    if (!__p) __p = make_unique<__packer<Z>>(__e, last ? __n : ~0ul >> 1), __begin(out, *__p, __e, __n, last);
    __p->__add(out, (const unsigned char*)__b.data(), __done, __b.size(), last), __done = __b.size();
    if constexpr (!__packer<Z>::__zstd)
      if (last) __end(out, *__p, __crc, __n);
    size_t keep = __p->__z->lz.window;
    if (__done < 2 * keep + (1 << 20)) return;
    __ftl_lz_moved(&__p->__z->lz, __done - keep), __b.erase(0, __done - keep), __done = keep;
  }
  effort __e;
  unique_ptr<__packer<Z>> __p;
  string __b;
  size_t __done = 0, __n = 0;
  unsigned __crc = 0;
};
using gzip_state = __packing<__ftl_deflate>;
using zstd_state = __packing<__ftl_zstd>;
inline string gzip(string_view data, effort e = effort::fast) { return gzip_state::__whole(data, e); }
inline string zstd(string_view data, effort e = effort::fast) { return zstd_state::__whole(data, e); }

enum { __needs_input, __needs_room, __finished, __damaged };
template <class Z> class __unpacking {
 public:
  explicit __unpacking(limits l = {}) : __l(l), __z(make_unique_for_overwrite<Z>()) { __start(); }
  expected<string, string> update(string_view part) {
    if (!__error.empty()) return unexpected(__error);
    __in.append(part);
    size_t from = __to, used = __go(__in, false);
    __in.erase(0, used);
    if (!__error.empty()) return unexpected(__error);
    string out = __b.substr(from, __to - from);
    size_t keep = min(__to, __window());
    if (__to > 2 * keep + (1 << 18))
      memmove(__b.data(), __b.data() + __to - keep, keep), __made += __to - keep, __to = keep;
    return out;
  }
  bool complete() const { return __error.empty() && __whole_ && __in.empty(); }
  static expected<string, string> __all(string_view data, limits l) {
    __unpacking u(l);
    if constexpr (!__zstd)
      if (data.size() > 4) u.__grow(__claimed(__ftl_load4((const unsigned char*)data.data() + data.size() - 4), data));
    size_t used = u.__go(data, true);
    if (u.__error.empty() && (used < data.size() || !u.__whole_)) u.__error = "the data ends too early";
    if (!u.__error.empty()) return unexpected(u.__error);
    u.__b.resize(u.__to);
    if (u.__b.capacity() > 2 * u.__b.size() + 4096) u.__b.shrink_to_fit();
    return std::move(u.__b);
  }

 private:
  static constexpr bool __zstd = is_same_v<Z, __ftl_zstd_reader>;
  static constexpr size_t __slack = __zstd ? (1 << 17) + 64 : 1024;
  static size_t __claimed(size_t n, string_view data) { return min(n, 64 * data.size()); }
  void __grow(size_t want) {
    __b.resize_and_overwrite(max(__b.size(), min(want, __l.max_size - __made) + __slack) + __slack,
                             [](char*, size_t n) { return n; });
  }
  size_t __window() const {
    if constexpr (__zstd) return __whole_ ? 0 : __z->window;
    else return 32768;
  }
  void __start() {
    if constexpr (__zstd) __ftl_unzstd_init(__z.get());
    else __ftl_inflate_init(__z.get());
  }
  static long __header(const unsigned char* p, size_t n) {
    static constexpr unsigned char first[] = {0x1f, 0x8b, 8};
    for (size_t i = 0; i < min<size_t>(n, 3); ++i)
      if (p[i] != first[i]) return -1;
    if (n < 10) return 0;
    if (p[3] & 0xE0) return -1;
    size_t at = 10;
    if (p[3] & 4) {
      if (n < 12) return 0;
      at = 12 + p[10] + 256 * p[11];
    }
    for (int bit = 8; bit < 32; bit *= 2)
      if (p[3] & bit) {
        while (at < n && p[at]) ++at;
        ++at;
      }
    if (p[3] & 2) at += 2;
    if (at > n) return n > 1 << 17 ? -1 : 0;
    return p[3] & 2 && (__ftl_crc32(0, p, at - 2) & 0xFFFF) != p[at - 2] + 256u * p[at - 1] ? -1 : (long)at;
  }
  size_t __go(string_view data, bool all) {
    const unsigned char* in = (const unsigned char*)data.data();
    size_t at = 0, n = data.size(), used;
    for (int why;;) {
      if constexpr (!__zstd) {
        if (__at == 0) {
          if (at == n) break;
          long k = __header(in + at, n - at);
          if (k < 0) __error = at || !__whole_first ? "damaged gzip data" : "not gzip data";
          if (k <= 0) break;
          at += k, __at = 1, __whole_ = __whole_first = false, __crc = __size = 0, __start();
        }
        if (__at == 2) {
          if (n - at < 8) break;
          if (__ftl_load4(in + at) != __crc || __ftl_load4(in + at + 4) != __size) {
            __error = "damaged gzip data";
            break;
          }
          at += 8, __at = 0, __whole_ = true;
          continue;
        }
      } else if (at < n) __whole_ = false;
      size_t before = __to;
      if constexpr (__zstd)
        why = __ftl_unzstd(__z.get(), in + at, n - at, &used, (unsigned char*)__b.data(), &__to, __b.size(),
                           all ? ~0ul : __l.max_window);
      else {
        why = __ftl_inflate(__z.get(), in + at, n - at, &used, (unsigned char*)__b.data(), &__to, __b.size());
        __crc = __ftl_crc32(__crc, (const unsigned char*)__b.data() + before, __to - before), __size += __to - before;
      }
      if (why == __damaged) __error = __zstd ? "damaged zstd data, or none" : "damaged gzip data";
      else if (__made + __to > __l.max_size) __error = "larger than the limit";
      if (!__error.empty()) break;
      at += used;
      if (why == __needs_input) break;
      if (why == __needs_room) {
        size_t want = max(2 * __to, all ? 4 * n : 0);
        if constexpr (__zstd)
          if (all && __z->sized) want = __to + __claimed(__z->size - __z->made, data);
        __grow(want);
      } else if constexpr (__zstd) {
        __whole_ = true;
        if (at == n) break;
      } else __at = 2;
    }
    return at;
  }
  limits __l;
  unique_ptr<Z> __z;
  string __in, __b, __error;
  size_t __to = 0, __made = 0;
  unsigned __crc = 0, __size = 0;
  int __at = 0;
  bool __whole_ = false, __whole_first = true;
};
using gunzip_state = __unpacking<__ftl_inflater>;
using unzstd_state = __unpacking<__ftl_zstd_reader>;
inline expected<string, string> gunzip(string_view data, limits l = {}) { return gunzip_state::__all(data, l); }
inline expected<string, string> unzstd(string_view data, limits l = {}) { return unzstd_state::__all(data, l); }
}
