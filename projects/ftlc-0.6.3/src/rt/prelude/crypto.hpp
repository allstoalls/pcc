// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/crypto.h
namespace ftl::crypto {
class bytes {
 public:
  constexpr bytes() = default;
  bytes(const void* p, size_t n) : __p((const unsigned char*)p), __n(n) {}
  template <class R>
    requires is_convertible_v<const R&, string_view>
             || (sizeof(remove_cvref_t<decltype(*std::data(declval<const R&>()))>) == 1)
  bytes(const R& r) {
    if constexpr (is_convertible_v<const R&, string_view>) {
      string_view s = r;
      __p = (const unsigned char*)s.data(), __n = s.size();
    } else {
      __p = (const unsigned char*)std::data(r), __n = std::size(r);
    }
  }
  template <size_t N> bytes(char (&)[N]) = delete;
  const unsigned char* data() const { return __p; }
  size_t size() const { return __n; }

 private:
  const unsigned char* __p = nullptr;
  size_t __n = 0;
};
[[nodiscard]] inline bool equal(bytes a, bytes b) {
  if (a.size() != b.size()) return false;
  return __ftl_ct_equal(a.data(), b.data(), a.size());
}
inline void wipe(void* p, size_t n) { explicit_bzero(p, n); }
template <class R>
  requires (sizeof(*std::data(declval<R&>())) == 1)
void wipe(R& r) { explicit_bzero(std::data(r), std::size(r)); }
inline void random_bytes(span<unsigned char> out) { arc4random_buf(out.data(), out.size()); }
template <size_t N> array<unsigned char, N> random_bytes() {
  array<unsigned char, N> r;
  arc4random_buf(r.data(), N);
  return r;
}
inline string hex(bytes b) {
  string s(2 * b.size(), '0');
  for (size_t i = 0; i < b.size(); ++i) {
    unsigned h = b.data()[i] >> 4, l = b.data()[i] & 15;
    s[2 * i] = (char)(h + '0' + ((9 - h) >> 8 & 39)), s[2 * i + 1] = (char)(l + '0' + ((9 - l) >> 8 & 39));
  }
  return s;
}
class sha256_state {
 public:
  static constexpr size_t size = 32, block = 64;
  sha256_state() { __ftl_sha256_init(&__s); }
  sha256_state& update(bytes b) {
    __ftl_sha256_update(&__s, b.data(), b.size());
    return *this;
  }
  array<unsigned char, size> finish() {
    array<unsigned char, size> d;
    __ftl_sha256_finish(&__s, d.data());
    __ftl_sha256_init(&__s);
    return d;
  }

 private:
  __ftl_sha256_ctx __s;
};
template <size_t N> class __sha512_state {
 public:
  static constexpr size_t size = N, block = 128;
  __sha512_state() { __init(); }
  __sha512_state& update(bytes b) {
    __ftl_sha512_update(&__s, b.data(), b.size());
    return *this;
  }
  array<unsigned char, size> finish() {
    array<unsigned char, size> d;
    __ftl_sha512_finish(&__s, d.data(), N);
    __init();
    return d;
  }

 private:
  void __init() {
    if constexpr (N == 48) __ftl_sha384_init(&__s);
    else __ftl_sha512_init(&__s);
  }
  __ftl_sha512_ctx __s;
};
using sha384_state = __sha512_state<48>;
using sha512_state = __sha512_state<64>;
template <class H> using digest = array<unsigned char, H::size>;
inline digest<sha256_state> sha256(bytes b) { return sha256_state().update(b).finish(); }
inline digest<sha384_state> sha384(bytes b) { return sha384_state().update(b).finish(); }
inline digest<sha512_state> sha512(bytes b) { return sha512_state().update(b).finish(); }
template <class H = sha256_state> class hmac {
 public:
  explicit hmac(bytes key) {
    unsigned char k[H::block] = {};
    if (key.size() > H::block) {
      digest<H> d = H().update(key).finish();
      __builtin_memcpy(k, d.data(), H::size);
      wipe(d);
    } else if (key.size()) {
      __builtin_memcpy(k, key.data(), key.size());
    }
    for (unsigned char& b : k) b ^= 0x36;
    __in.update({k, H::block});
    for (unsigned char& b : k) b ^= 0x36 ^ 0x5c;
    __out.update({k, H::block});
    __s = __in;
    wipe(k, H::block);
  }
  hmac(const hmac&) = default;
  hmac& operator=(const hmac&) = default;
  ~hmac() { wipe(this, sizeof *this); }
  hmac& update(bytes b) {
    __s.update(b);
    return *this;
  }
  digest<H> finish() {
    digest<H> d = __s.finish();
    __s = __out;
    d = __s.update(d).finish();
    __s = __in;
    return d;
  }
  [[nodiscard]] bool verify(bytes tag) { return equal(finish(), tag); }

 private:
  H __in, __out, __s;
};
inline digest<sha256_state> hmac_sha256(bytes key, bytes b) { return hmac<sha256_state>(key).update(b).finish(); }
inline digest<sha384_state> hmac_sha384(bytes key, bytes b) { return hmac<sha384_state>(key).update(b).finish(); }
inline digest<sha512_state> hmac_sha512(bytes key, bytes b) { return hmac<sha512_state>(key).update(b).finish(); }
template <class H = sha256_state> digest<H> hkdf_extract(bytes salt, bytes secret) {
  return hmac<H>(salt).update(secret).finish();
}
template <class H = sha256_state>
[[nodiscard]] bool hkdf_expand(span<unsigned char> out, bytes prk, bytes info) {
  if (out.size() > 255 * H::size) return false;
  hmac<H> m(prk);
  digest<H> t;
  unsigned char i = 1;
  for (size_t at = 0; at < out.size(); at += H::size, ++i) {
    if (at) m.update(t);
    t = m.update(info).update({&i, 1}).finish();
    __builtin_memcpy(out.data() + at, t.data(), min(H::size, out.size() - at));
  }
  wipe(t);
  return true;
}
template <size_t N, class H = sha256_state> array<unsigned char, N> hkdf_expand(bytes prk, bytes info) {
  static_assert(N <= 255 * H::size, "HKDF gives at most 255 digests");
  array<unsigned char, N> out;
  (void)hkdf_expand<H>(span<unsigned char>(out), prk, info);
  return out;
}
template <size_t N, class H = sha256_state> array<unsigned char, N> hkdf(bytes secret, bytes salt, bytes info) {
  digest<H> prk = hkdf_extract<H>(salt, secret);
  array<unsigned char, N> out = hkdf_expand<N, H>(prk, info);
  wipe(prk);
  return out;
}
template <class C> class __aead {
 public:
  static constexpr size_t key_size = C::key, nonce_size = 12, tag_size = 16;
  explicit __aead(bytes key) {
    if (key.size() != key_size) abort();
    __c.init(key.data());
  }
  __aead(const __aead&) = default;
  __aead& operator=(const __aead&) = default;
  ~__aead() { wipe(&__c, sizeof __c); }
  void seal(span<unsigned char> out, bytes nonce, bytes ad, bytes text) const {
    if (out.size() < tag_size || out.size() - tag_size != text.size()) abort();
    __run(out.data(), nonce, ad, text, out.data() + text.size(), 0);
  }
  [[nodiscard]] bool open(span<unsigned char> out, bytes nonce, bytes ad, bytes sealed) const {
    if (sealed.size() < tag_size) {
      wipe(out.data(), out.size());
      return false;
    }
    size_t n = sealed.size() - tag_size;
    if (out.size() != n) abort();
    unsigned char got[16], want[16];
    __builtin_memcpy(want, sealed.data() + n, 16);
    __run(out.data(), nonce, ad, {sealed.data(), n}, got, 1);
    bool ok = __ftl_ct_equal(got, want, 16);
    wipe(got, 16);
    if (!ok) wipe(out.data(), n);
    return ok;
  }
  vector<unsigned char> seal(bytes nonce, bytes ad, bytes text) const {
    vector<unsigned char> out(text.size() + tag_size);
    seal(out, nonce, ad, text);
    return out;
  }
  optional<vector<unsigned char>> open(bytes nonce, bytes ad, bytes sealed) const {
    vector<unsigned char> out(sealed.size() < tag_size ? 0 : sealed.size() - tag_size);
    if (!open(out, nonce, ad, sealed)) return nullopt;
    return out;
  }

 private:
  void __run(unsigned char* out, bytes nonce, bytes ad, bytes in, unsigned char* tag, int dir) const {
    if (nonce.size() != nonce_size || in.size() > C::most) abort();
    __c.run(nonce.data(), ad.data(), ad.size(), out, in.data(), in.size(), tag, dir);
  }
  C __c;
};
template <size_t K> struct __aes_gcm_core {
  static constexpr size_t key = K, most = (1ul << 36) - 32;
  __ftl_aes_gcm_key __g;
  void init(const unsigned char* k) { __ftl_aes_gcm_init(&__g, k, K); }
  void run(const unsigned char* nonce, const unsigned char* ad, size_t adn, unsigned char* out, const unsigned char* in,
           size_t n, unsigned char* tag, int open) const {
    __ftl_aes_gcm_run(&__g, nonce, ad, adn, out, in, n, tag, open);
  }
};
struct __chacha20_poly1305_core {
  static constexpr size_t key = 32, most = (1ul << 38) - 64;
  unsigned char __k[32];
  void init(const unsigned char* k) { __builtin_memcpy(__k, k, 32); }
  void run(const unsigned char* nonce, const unsigned char* ad, size_t adn, unsigned char* out, const unsigned char* in,
           size_t n, unsigned char* tag, int open) const {
    __ftl_chacha20_poly1305(__k, nonce, ad, adn, out, in, n, tag, open);
  }
};
using aes128_gcm = __aead<__aes_gcm_core<16>>;
using aes256_gcm = __aead<__aes_gcm_core<32>>;
using chacha20_poly1305 = __aead<__chacha20_poly1305_core>;
}
