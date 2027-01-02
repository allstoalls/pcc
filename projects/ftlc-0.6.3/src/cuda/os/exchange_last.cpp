// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace Ftl::Backend {

void set_image_base(u64 base) { fixed_image_base = base; }

bool exchange_last(const char* path, const Hash128& key, Span<const StringView> bytes) {
    struct stat st;
    if (lstat(path, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size < i64(sizeof(Trailer))) return false;
    const int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    Trailer t;
    String head;
    bool same = pread(fd, &t, sizeof t, st.st_size - i64(sizeof t)) == i64(sizeof t)
             && std::memcmp(t.magic, Trailer{}.magic, sizeof t.magic) == 0 && t.key == key && t.at < static_cast<u64>(st.st_size);
    for (usize n = 0; same && n < t.at;) {
        head.resize(t.at);
        const isize got = pread(fd, head.data() + n, t.at - n, i64(n));
        same = got > 0, n += same ? static_cast<usize>(got) : 0;
    }
    close(fd);
    const StringView cpu(head);
    if (!same || make_trailer(key, {&cpu, 1}, t.at).before != t.before) return false;
    u64 size = 0;
    for (StringView part : bytes) size += part.size();
    const usize segments = get_le<u64>(head, 32), sections = get_le<u64>(head, 40);
    for (usize k = 0; k < get_le<u16>(head, 56); ++k)
        if (const usize ph = segments + 56 * k; get_le<u32>(head, ph) == 1 && get_le<u64>(head, ph + 8) == t.at) {
            std::memcpy(&head[ph + 32], &size, 8);
            std::memcpy(&head[ph + 40], &size, 8);
        }
    for (usize k = 0; k < get_le<u16>(head, 60); ++k)
        if (const usize sh = sections + 64 * k; get_le<u64>(head, sh + 24) == t.at)
            std::memcpy(&head[sh + 32], &size, 8);
    t = make_trailer(key, {&cpu, 1}, t.at);
    Vec<StringView> all{cpu};
    all.insert(all.end(), bytes.begin(), bytes.end());
    all.push_back(StringView(reinterpret_cast<const char*>(&t), sizeof t));
    write_output_file(path, all, true);
    return true;
}

}
