// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/sha256.h
namespace ftl {
inline array<unsigned char, 32> sha256(string_view bytes) {
  array<unsigned char, 32> d;
  __ftl_sha256(bytes.data(), bytes.size(), d.data());
  return d;
}
inline string sha256_hex(string_view bytes) {
  array<unsigned char, 32> d = sha256(bytes);
  string s(64, '0');
  for (int i = 0; i < 32; ++i) s[2 * i] = "0123456789abcdef"[d[i] >> 4], s[2 * i + 1] = "0123456789abcdef"[d[i] & 15];
  return s;
}
class sha256_state {
 public:
  sha256_state() { __ftl_sha256_init(&__s); }
  sha256_state& update(string_view bytes) {
    __ftl_sha256_update(&__s, bytes.data(), bytes.size());
    return *this;
  }
  array<unsigned char, 32> finish() {
    array<unsigned char, 32> d;
    __ftl_sha256_finish(&__s, d.data());
    __ftl_sha256_init(&__s);
    return d;
  }

 private:
  __ftl_sha256_ctx __s;
};
}
