// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <dirent.h>
#include <mutex>
#include <sys/stat.h>

#include "support/hash.h"

namespace Ftl::Track {

enum Kind : char { Read = 'R', Probe = 'P', Canon = 'C', Dir = 'D', File = 'F' };

struct Entry {
    Kind kind;
    String path;
    String value;
};

inline String stat_sig(const struct stat& st, bool settled) {
    if (!S_ISREG(st.st_mode)) return "";
    i64 m = i64(st.st_mtim.tv_sec) * 1000000000 + st.st_mtim.tv_nsec;
    i64 c = i64(st.st_ctim.tv_sec) * 1000000000 + st.st_ctim.tv_nsec;
    if (settled) {
        struct timespec now;
        clock_gettime(CLOCK_REALTIME, &now);
        i64 n = i64(now.tv_sec) * 1000000000 + now.tv_nsec;
        if (m > n - 1000000000 || c > n - 1000000000) return "";
    }
    return std::to_string(st.st_dev) + ":" + std::to_string(st.st_ino) + ":" + std::to_string(st.st_size) + ":"
        + std::to_string(m) + ":" + std::to_string(c);
}

inline String stat_sig(const char* path, bool settled) {
    struct stat st;
    return stat(path, &st) == 0 ? stat_sig(st, settled) : String();
}

struct Recorder {
    std::mutex mu;
    Vec<Entry> entries;
    UnorderedMap<String, usize> index;
    const char* uncacheable = nullptr;
};

inline Recorder* recorder = nullptr;

inline void add(Kind k, StringView path, String value) {
    Recorder* r = recorder;
    if (!r) return;
    std::lock_guard<std::mutex> g(r->mu);
    String key;
    key.reserve(path.size() + 1);
    key += char(k);
    key += path;
    auto [it, fresh] = r->index.try_emplace(std::move(key), r->entries.size());
    if (fresh) r->entries.push_back({k, String(path), std::move(value)});
    else if (r->entries[it->second].value != value && !r->uncacheable)
        r->uncacheable = "an input changed while it was read";
}

inline String file_identity(const struct stat& st, String* observed = nullptr) {
    if (S_ISDIR(st.st_mode)) return {};
    String id = std::to_string(st.st_dev) + ':' + std::to_string(st.st_ino);
    if (observed) *observed = st.st_nlink > 1 ? id : String("f");
    return id;
}
inline String file_identity(const char* path, String* observed = nullptr) {
    struct stat st;
    return stat(path, &st) == 0 ? file_identity(st, observed) : String();
}

inline String probe_value(const char* path) {
    struct stat st;
    if (stat(path, &st) != 0) return "-";
    if (S_ISDIR(st.st_mode)) return "d";
    if (!S_ISREG(st.st_mode)) return "o";
    return "f" + std::to_string(u64(st.st_size));
}

inline String dir_value(const char* path) {
    DIR* d = opendir(path);
    if (!d) return "-";
    Vec<String> names;
    while (struct dirent* e = readdir(d)) names.push_back(e->d_name);
    closedir(d);
    std::sort(names.begin(), names.end());
    Hasher h;
    for (const String& n : names) {
        struct stat st;
        String p = String(path) + "/" + n;
        char kind = lstat(p.c_str(), &st) != 0 ? '-' : S_ISDIR(st.st_mode) ? 'd' : S_ISLNK(st.st_mode) ? 'l' : 'f';
        h.field(n).add(StringView(&kind, 1));
    }
    return h.finish().hex();
}

inline bool on() { return recorder != nullptr; }
inline String read_stamp(const struct stat& st) { return on() ? stat_sig(st, true) : String(); }
inline String read_value(StringView bytes, StringView stamp) {
    String v = hash128(bytes).hex();
    if (!stamp.empty()) v += '@', v += stamp;
    return v;
}
inline void read(StringView path, StringView bytes, StringView stamp = {}) {
    if (on()) add(Read, path, read_value(bytes, stamp));
}
inline void probe(const String& path) {
    if (on()) add(Probe, path, probe_value(path.c_str()));
}
inline void canon(StringView path, StringView result) {
    if (on()) add(Canon, path, String(result));
}
inline void dir(const String& path) {
    if (on()) add(Dir, path, dir_value(path.c_str()));
}
#if FTLC_CUDA
inline std::atomic<bool> other_inputs = false;
#endif
inline void uncacheable(const char* why) {
#if FTLC_CUDA
    other_inputs = true;
#endif
    if (Recorder* r = recorder) {
        std::lock_guard<std::mutex> g(r->mu);
        if (!r->uncacheable) r->uncacheable = why;
    }
}

}
