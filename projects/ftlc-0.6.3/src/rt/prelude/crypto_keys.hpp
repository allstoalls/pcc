// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/crypto.h
namespace ftl::crypto {
class __private_key {
 public:
  const array<unsigned char, 32>& private_key() const { return __k; }

 protected:
  __private_key() { random_bytes(__k); }
  explicit __private_key(bytes key) {
    if (key.size() != 32) abort();
    __builtin_memcpy(__k.data(), key.data(), 32);
  }
  ~__private_key() { wipe(__k); }
  __private_key(const __private_key&) = default;
  __private_key& operator=(const __private_key&) = default;
  array<unsigned char, 32> __k;
};
class x25519_key : public __private_key {
 public:
  x25519_key() = default;
  explicit x25519_key(bytes key) : __private_key(key) {}
  array<unsigned char, 32> public_key() const {
    static constexpr unsigned char nine[32] = {9};
    array<unsigned char, 32> r;
    __ftl_x25519(r.data(), __k.data(), nine);
    return r;
  }
  optional<array<unsigned char, 32>> agree(bytes peer) const {
    array<unsigned char, 32> r;
    if (peer.size() != 32 || !__ftl_x25519(r.data(), __k.data(), peer.data())) return nullopt;
    return r;
  }
};
class p256_key : public __private_key {
 public:
  p256_key() {
    while (!__ftl_p256_public(__p.data(), __k.data())) random_bytes(__k);
  }
  explicit p256_key(bytes key) : __private_key(key) {
    if (!__ftl_p256_public(__p.data(), __k.data())) abort();
  }
  const array<unsigned char, 65>& public_key() const { return __p; }
  optional<array<unsigned char, 32>> agree(bytes peer) const {
    array<unsigned char, 32> r;
    if (peer.size() != 65 || !__ftl_p256_ecdh(r.data(), __k.data(), peer.data())) return nullopt;
    return r;
  }
  array<unsigned char, 64> sign(bytes digest) const { return __sign(digest, random_bytes<32>()); }
  array<unsigned char, 64> __sign(bytes digest, bytes extra) const {
    array<unsigned char, 32> k{}, v, h;
    array<unsigned char, 64> sig;
    __ftl_p256_digest(h.data(), digest.data(), digest.size());
    v.fill(1);
    for (unsigned char i = 0; i < 2; ++i) {
      k = hmac<>(k).update(v).update({&i, 1}).update(__k).update(h).update(extra).finish();
      v = hmac_sha256(k, v);
    }
    for (unsigned char zero = 0;;) {
      v = hmac_sha256(k, v);
      if (__ftl_p256_sign(sig.data(), __k.data(), v.data(), digest.data(), digest.size())) break;
      k = hmac<>(k).update(v).update({&zero, 1}).finish();
      v = hmac_sha256(k, v);
    }
    wipe(k), wipe(v);
    return sig;
  }

 private:
  array<unsigned char, 65> __p;
};
[[nodiscard]] inline bool p256_verify(bytes public_key, bytes digest, bytes signature) {
  return public_key.size() == 65 && signature.size() == 64
         && __ftl_ecdsa_verify(256, public_key.data(), digest.data(), digest.size(), signature.data());
}
[[nodiscard]] inline bool p384_verify(bytes public_key, bytes digest, bytes signature) {
  return public_key.size() == 97 && signature.size() == 96
         && __ftl_ecdsa_verify(384, public_key.data(), digest.data(), digest.size(), signature.data());
}
inline vector<unsigned char> ecdsa_to_der(bytes signature) {
  vector<unsigned char> out{0x30, 0};
  size_t n = signature.size() / 2;
  for (const unsigned char* p : {signature.data(), signature.data() + n}) {
    size_t skip = 0;
    while (skip + 1 < n && !p[skip]) ++skip;
    bool pad = p[skip] & 0x80;
    out.push_back(2), out.push_back((unsigned char)(n - skip + pad));
    if (pad) out.push_back(0);
    out.insert(out.end(), p + skip, p + n);
  }
  out[1] = (unsigned char)(out.size() - 2);
  return out;
}
template <size_t N> optional<array<unsigned char, 2 * N>> ecdsa_from_der(bytes der) {
  static_assert(N <= 48);
  const unsigned char *p = der.data(), *end = p + der.size();
  array<unsigned char, 2 * N> r{};
  if (der.size() < 8 || p[0] != 0x30 || p[1] != der.size() - 2 || p[1] >= 128) return nullopt;
  p += 2;
  for (size_t at : {N, 2 * N}) {
    if (end - p < 3 || p[0] != 2) return nullopt;
    size_t n = p[1];
    p += 2;
    if (!n || n > (size_t)(end - p) || p[0] & 0x80 || (n > 1 && !p[0] && !(p[1] & 0x80))) return nullopt;
    if (!p[0] && n > 1) ++p, --n;
    if (n > N) return nullopt;
    __builtin_memcpy(r.data() + at - n, p, n);
    p += n;
  }
  if (p != end) return nullopt;
  return r;
}
template <class H>
optional<array<unsigned char, 1024>> __rsa_open(bytes& modulus, unsigned long e, bytes digest, bytes sig) {
  if (modulus.size() && !modulus.data()[0]) modulus = {modulus.data() + 1, modulus.size() - 1};
  array<unsigned char, 1024> m;
  if (digest.size() != H::size || sig.size() != modulus.size()
      || !__ftl_rsa_public(m.data(), modulus.data(), modulus.size(), e, sig.data()))
    return nullopt;
  return m;
}
template <class H>
[[nodiscard]] bool rsa_verify_pkcs1(bytes modulus, unsigned long e, bytes digest, bytes signature) {
  auto m = __rsa_open<H>(modulus, e, digest, signature);
  if (!m) return false;
  constexpr unsigned char size = H::size, id = size == 32 ? 1 : size == 48 ? 2 : 3;
  const unsigned char info[19] = {0x30, 17 + size, 0x30, 13, 6,  9, 0x60, 0x86, 0x48, 1,
                                  0x65, 3,         4,    2,  id, 5, 0,    4,    size};
  array<unsigned char, 1024> want;
  size_t n = modulus.size(), at = n - size - 19;
  want.fill(0xff);
  want[0] = 0, want[1] = 1, want[at - 1] = 0;
  __builtin_memcpy(want.data() + at, info, 19);
  __builtin_memcpy(want.data() + at + 19, digest.data(), size);
  return equal({m->data(), n}, {want.data(), n});
}
template <class H>
[[nodiscard]] bool rsa_verify_pss(bytes modulus, unsigned long e, bytes digest, bytes signature) {
  auto m = __rsa_open<H>(modulus, e, digest, signature);
  if (!m) return false;
  constexpr size_t h = H::size;
  int top = 7 - __builtin_clz(modulus.data()[0]) + 24;
  unsigned char* p = m->data();
  size_t n = modulus.size();
  if (!top) {
    if (p[0]) return false;
    ++p, --n, top = 8;
  }
  size_t db = n - h - 1;
  if (p[n - 1] != 0xbc || p[0] >> top) return false;
  for (unsigned i = 0, at = 0; at < db; ++i, at += h) {
    unsigned char c[4] = {(unsigned char)(i >> 24), (unsigned char)(i >> 16), (unsigned char)(i >> 8),
                          (unsigned char)i};
    ftl::crypto::digest<H> mask = H().update({p + db, h}).update(c).finish();
    for (size_t j = 0; j < h && at + j < db; ++j) p[at + j] ^= mask[j];
  }
  p[0] &= (unsigned char)((1 << top) - 1);
  for (size_t i = 0; i < db - h - 1; ++i)
    if (p[i]) return false;
  if (p[db - h - 1] != 1) return false;
  const unsigned char zeros[8] = {};
  return equal(H().update(zeros).update(digest).update({p + db - h, h}).finish(), {p + db, h});
}
class mlkem768_key {
 public:
  mlkem768_key() : mlkem768_key(random_bytes<64>()) {}
  explicit mlkem768_key(bytes seed) {
    if (seed.size() != 64) abort();
    __ftl_mlkem768_key(&__k, seed.data());
  }
  ~mlkem768_key() { wipe(&__k, sizeof __k); }
  mlkem768_key(const mlkem768_key&) = default;
  mlkem768_key& operator=(const mlkem768_key&) = default;
  span<const unsigned char, 1184> public_key() const { return span<const unsigned char, 1184>(__k.ek, 1184); }
  optional<array<unsigned char, 32>> decapsulate(bytes ciphertext) const {
    if (ciphertext.size() != 1088) return nullopt;
    array<unsigned char, 32> r;
    __ftl_mlkem768_decaps(&__k, r.data(), ciphertext.data());
    return r;
  }

 private:
  __ftl_mlkem768 __k;
};
struct mlkem768_message {
  array<unsigned char, 1088> ciphertext;
  array<unsigned char, 32> secret;
};
inline optional<mlkem768_message> __mlkem768_encapsulate(bytes public_key, bytes m) {
  __ftl_mlkem768 k;
  optional<mlkem768_message> r;
  if (public_key.size() != 1184 || !__ftl_mlkem768_public(&k, public_key.data())) return r;
  r.emplace();
  __ftl_mlkem768_encaps(&k, r->ciphertext.data(), r->secret.data(), m.data());
  return r;
}
inline optional<mlkem768_message> mlkem768_encapsulate(bytes public_key) {
  return __mlkem768_encapsulate(public_key, random_bytes<32>());
}
}
