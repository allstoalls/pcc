// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

usize last_offset(usize end, u64 align) { return (end + align - 1) & ~(align - 1); }
struct Trailer {
    Hash128 key, before;
    u64 at = 0;
    char magic[8] = {'f', 't', 'l', 'c', 'l', 'a', 's', 't'};
};
Trailer make_trailer(const Hash128& key, Span<const StringView> before, usize at) {
    Hasher h;
    for (StringView part : before) h.add(part);
    return {key, h.finish(), at};
}
