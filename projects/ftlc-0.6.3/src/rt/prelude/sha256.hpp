// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/sha256.h
namespace ftl {
using crypto::sha256;
using crypto::sha256_state;
template <size_t N> auto sha256(char (&text)[N]) { return crypto::sha256(string_view(text)); }
inline string sha256_hex(string_view bytes) { return crypto::hex(crypto::sha256(bytes)); }
}
