// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <ftl/crypto.h>
#include <ftl/sha256.h>

#include <cstdio>

int main() {
    using namespace ftl::crypto;
    std::string text = "abc";
    std::puts(hex(sha256(text)).c_str());
    std::puts(hex(sha384(text)).c_str());
    std::puts(hex(sha512(text)).c_str());
    std::puts(ftl::sha256_hex(text).c_str());
    auto key = random_bytes<32>();
    auto tag = hmac_sha256(key, text);
    std::printf("%d\n", hmac<sha256_state>(key).update(text).verify(tag));
    std::puts(hex(hkdf<32>(key, "salt", text)).c_str());
    std::puts(hex(hkdf<32, sha384_state>(key, "salt", text)).c_str());
    std::vector<unsigned char> sealed = aes256_gcm(key).seal(random_bytes<12>(), "header", text);
    sealed = chacha20_poly1305(key).seal(random_bytes<12>(), "header", text);
    std::printf("%zu %d\n", sealed.size(), aes128_gcm(random_bytes<16>()).open(random_bytes<12>(), {}, sealed).has_value());
    wipe(key);
}
