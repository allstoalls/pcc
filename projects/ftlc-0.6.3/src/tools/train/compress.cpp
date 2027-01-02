// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <ftl/compress.h>

#include <cstdio>

int main() {
    using namespace ftl::compress;
    std::string text = "to be, or not to be, that is the question";
    for (effort e : {effort::fast, effort::small})
        std::printf("%zu %zu %x\n", gunzip(gzip(text, e))->size(), unzstd(zstd(text, e))->size(), crc32(text));
}
