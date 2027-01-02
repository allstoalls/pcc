// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <dirent.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cstdio>

#include "support/hash.h"
#include "support/track.h"

namespace Ftl::BuildCache {

constexpr StringView manifest_magic = "FTLC-M2\n", result_magic = "FTLC-R2\n";
constexpr usize max_candidates = 8;

struct Config {
    bool enabled = false;
    String dir;
    u64 max_bytes = u64{2} << 30;
};

inline Config config(int flag , bool always_dir = false) {
    Config c;
    const char* e = std::getenv("FTLC_CACHE");
    c.enabled = e && (std::strcmp(e, "1") == 0 || std::strcmp(e, "on") == 0);
    if (flag >= 0) c.enabled = flag == 1;
    if (!c.enabled && !always_dir) return c;
    if (const char* n = std::getenv("FTLC_NOCACHE"); n && *n && std::strcmp(n, "0") != 0) c.enabled = false;
    if (const char* d = std::getenv("FTLC_CACHE_DIR"); d && *d) c.dir = d;
    else if (const char* x = std::getenv("XDG_CACHE_HOME"); x && *x) c.dir = String(x) + "/ftlc";
    else if (const char* h = std::getenv("HOME"); h && *h) c.dir = String(h) + "/.cache/ftlc";
    else c.enabled = false;
    if (const char* s = std::getenv("FTLC_CACHE_SIZE"); s && *s) {
        char* end = nullptr;
        u64 v = std::strtoull(s, &end, 10);
        int sh = 0;
        if (end && (*end == 'k' || *end == 'K')) sh = 10;
        else if (end && (*end == 'm' || *end == 'M')) sh = 20;
        else if (end && (*end == 'g' || *end == 'G')) sh = 30;
        if (end == s || end[sh ? 1 : 0]) v = 0;
        if (v) c.max_bytes = v > (~u64(0) >> sh) ? ~u64(0) : v << sh;
    }
    return c;
}

inline bool put_atomic(const String& path, StringView bytes) { return write_file_atomically(path, bytes, true) == 0; }
inline void touch(const String& path) { utimensat(AT_FDCWD, path.c_str(), nullptr, 0); }

inline String tag_path(const Config& c) { return c.dir + "/CACHEDIR.TAG"; }
inline bool marked(const Config& c) { return access(tag_path(c).c_str(), F_OK) == 0; }
inline void mark(const Config& c) {
    if (marked(c)) return;
    for (usize at = 1; at < c.dir.size(); ++at)
        if (c.dir[at] == '/') mkdir(c.dir.substr(0, at).c_str(), 0777);
    if (mkdir(c.dir.c_str(), 0777) != 0) {
        DIR* d = opendir(c.dir.c_str());
        if (!d) return;
        bool empty = true;
        while (struct dirent* e = readdir(d))
            if (std::strcmp(e->d_name, ".") != 0 && std::strcmp(e->d_name, "..") != 0) {
                empty = false;
                break;
            }
        closedir(d);
        if (!empty) return;
    }
    put_atomic(tag_path(c), "Signature: 8a477f597d28d172789f06886806bc55\n# A cache directory made by ftlc.\n");
}

inline void put_u64(String& out, u64 v) { out.append(reinterpret_cast<const char*>(&v), 8); }
inline void put_field(String& out, StringView v) {
    put_u64(out, v.size());
    out.append(v);
}
inline Hash128 checksum(StringView data, Hash128 key) {
    return Hasher().add_u64(key.lo).add_u64(key.hi).add(data).finish();
}
inline void seal(String& out, Hash128 key = {}) {
    Hash128 h = checksum(out, key);
    put_u64(out, h.lo);
    put_u64(out, h.hi);
}

struct Reader {
    StringView in;
    bool ok = true;
    u64 u() {
        if (in.size() < 8) return ok = false, 0;
        u64 v;
        std::memcpy(&v, in.data(), 8);
        in.remove_prefix(8);
        return v;
    }
    StringView field() {
        u64 n = u();
        if (!ok || n > in.size()) return ok = false, StringView();
        StringView v = in.substr(0, n);
        in.remove_prefix(n);
        return v;
    }
};

inline bool unseal(StringView data, StringView magic, StringView& body, Hash128 key = {}) {
    if (data.size() < magic.size() + 16 || !data.starts_with(magic)) return false;
    StringView all = data.substr(0, data.size() - 16);
    Hash128 h = checksum(all, key), want;
    std::memcpy(&want.lo, data.data() + all.size(), 8);
    std::memcpy(&want.hi, data.data() + all.size() + 8, 8);
    if (!(h == want)) return false;
    body = all.substr(magic.size());
    return true;
}

inline String entry_path(const Config& c, char kind, const Hash128& h) {
    String x = h.hex();
    return c.dir + "/" + kind + "/" + x.substr(0, 2) + "/" + x.substr(2);
}

inline String build_id(const Config& c) {
    static String memo;
    if (!memo.empty()) return memo;
    int fd = open("/proc/self/exe", O_RDONLY | O_CLOEXEC);
    struct stat st;
    if (fd < 0) return {};
    if (fstat(fd, &st) != 0) return close(fd), String();
    String key = std::to_string(st.st_dev) + "-" + std::to_string(st.st_ino) + "-" + std::to_string(st.st_size) + "-"
        + std::to_string(st.st_mtim.tv_sec) + "." + std::to_string(st.st_mtim.tv_nsec) + "-"
        + std::to_string(st.st_ctim.tv_sec) + "." + std::to_string(st.st_ctim.tv_nsec);
    String path = c.dir + "/id/" + key, id;
    if (read_regular_file(path, id) && id.size() == 32) return close(fd), memo = id;
    String exe;
    bool whole = read_fd(fd, exe) && exe.size() == usize(st.st_size);
    close(fd);
    if (!whole) return {};
    id = hash128(exe).hex();
    if (c.enabled) mark(c), put_atomic(path, id);
    return memo = id;
}

struct Output {
    char kind;
    String path, bytes, plugin;
    bool operator==(const Output&) const = default;
};

struct Result {
    String err;
    String plugin_dir;
    bool emitters = false;
    Vec<Output> outputs;
    bool operator==(const Result&) const = default;
};

inline String encode(const Result& r, Hash128 key) {
    String out(result_magic);
    put_field(out, r.err);
    put_field(out, r.plugin_dir);
    put_u64(out, r.emitters);
    put_u64(out, r.outputs.size());
    for (const Output& o : r.outputs) {
        put_field(out, StringView(&o.kind, 1));
        put_field(out, o.path);
        put_field(out, o.bytes);
        put_field(out, o.plugin);
    }
    seal(out, key);
    return out;
}

inline bool decode(String& data, Result& r, Hash128 key) {
    StringView body;
    if (!unseal(data, result_magic, body, key)) return false;
    Reader rd{body};
    r.err = rd.field();
    r.plugin_dir = rd.field();
    r.emitters = rd.u() != 0;
    u64 n = rd.u();
    for (u64 k = 0; rd.ok && k < n; ++k) {
        Output o;
        StringView kind = rd.field();
        o.kind = kind.size() == 1 ? kind[0] : '?';
        o.path = rd.field();
        StringView bytes = rd.field();
        o.plugin = rd.field();
        if (n == 1 && rd.ok && rd.in.empty()) {
            usize at = usize(bytes.data() - data.data());
            data.resize(at + bytes.size());
            data.erase(0, at);
            o.bytes = std::move(data);
        } else o.bytes = bytes;
        r.outputs.push_back(std::move(o));
    }
    return rd.ok && rd.in.empty();
}

struct Candidate {
    Vec<Track::Entry> deps;
    Hash128 result;
};

inline Hash128 result_key(const Hash128& m, const Vec<Track::Entry>& deps) {
    Hasher h;
    h.add_u64(m.lo).add_u64(m.hi);
    for (const Track::Entry& e : deps) {
        StringView v = e.value;
        if (e.kind == Track::Read) v = v.substr(0, v.find('@'));
        h.field(StringView(reinterpret_cast<const char*>(&e.kind), 1)).field(e.path).field(v);
    }
    return h.finish();
}

inline bool decode(StringView data, Vec<Candidate>& out, Hash128 key) {
    StringView body;
    if (!unseal(data, manifest_magic, body, key)) return false;
    Reader rd{body};
    u64 n = rd.u();
    for (u64 k = 0; rd.ok && k < n; ++k) {
        Candidate c;
        u64 d = rd.u();
        for (u64 j = 0; rd.ok && j < d; ++j) {
            StringView kind = rd.field();
            Track::Entry e{kind.size() == 1 ? static_cast<Track::Kind>(kind[0]) : Track::Read, String(rd.field()),
                           String(rd.field())};
            c.deps.push_back(std::move(e));
        }
        c.result.lo = rd.u();
        c.result.hi = rd.u();
        out.push_back(std::move(c));
    }
    return rd.ok && rd.in.empty();
}

inline String encode(const Vec<Candidate>& cs, Hash128 key) {
    String out(manifest_magic);
    put_u64(out, cs.size());
    for (const Candidate& c : cs) {
        put_u64(out, c.deps.size());
        for (const Track::Entry& e : c.deps) {
            char k = char(e.kind);
            put_field(out, StringView(&k, 1));
            put_field(out, e.path);
            put_field(out, e.value);
        }
        put_u64(out, c.result.lo);
        put_u64(out, c.result.hi);
    }
    seal(out, key);
    return out;
}

inline String observe(const Track::Entry& e) {
    switch (e.kind) {
        case Track::Read: {
            String bytes;
            return read_regular_file(e.path, bytes) ? hash128(bytes).hex() : String("-");
        }
        case Track::Probe: return Track::probe_value(e.path.c_str());
        case Track::File: {
            String value;
            Track::file_identity(e.path.c_str(), &value);
            return value;
        }
        case Track::Dir: return Track::dir_value(e.path.c_str());
        case Track::Canon: {
            String s = real_path(e.path.c_str());
            return s.empty() ? String("-") : s;
        }
    }
    return "?";
}

inline bool lookup(const Config& c, const Hash128& m, Result& out) {
    String path = entry_path(c, 'm', m), data;
    if (!read_regular_file(path, data)) return false;
    Vec<Candidate> cs;
    if (!decode(data, cs, m)) {
        unlink(path.c_str());
        return false;
    }
    UnorderedMap<String, String> now;
    UnorderedMap<String, String> sigs;
    for (const Candidate& cand : cs) {
        bool holds = true;
        for (const Track::Entry& e : cand.deps) {
            usize at = e.kind == Track::Read ? e.value.find('@') : String::npos;
            if (at != String::npos) {
                auto [s, fresh] = sigs.try_emplace(e.path);
                if (fresh) s->second = Track::stat_sig(e.path.c_str(), false);
                if (StringView(s->second) == StringView(e.value).substr(at + 1)) continue;
            }
            String key = String(1, char(e.kind)) + e.path;
            auto [it, fresh] = now.try_emplace(std::move(key));
            if (fresh) it->second = observe(e);
            if (StringView(it->second) != StringView(e.value).substr(0, at)) {
                holds = false;
                break;
            }
        }
        if (!holds) continue;
        String rpath = entry_path(c, 'r', cand.result), rdata;
        if (!read_regular_file(rpath, rdata)) continue;
        Result r;
        if (!decode(rdata, r, cand.result)) {
            unlink(rpath.c_str());
            continue;
        }
        touch(rpath);
        touch(path);
        out = std::move(r);
        return true;
    }
    return false;
}

constexpr StringView pack_magic = "FTLC-P2\n";

template <class Code>
String encode_pack(const Vec<Code>& funcs, Hash128 key) {
    String out(pack_magic);
    u64 n = 0;
    for (const Code& c : funcs) n += !c.code.empty() || !c.reused.empty();
    put_u64(out, n);
    for (const Code& c : funcs)
        if (!c.code.empty() || !c.reused.empty()) put_field(out, c.key), put_field(out, c.code.empty() ? c.reused : c.code);
    seal(out, key);
    return out;
}

inline bool decode_pack(StringView data, UnorderedMap<String, StringView>& out, Hash128 key) {
    StringView body;
    if (!unseal(data, pack_magic, body, key)) return false;
    Reader rd{body};
    u64 n = rd.u();
    for (u64 k = 0; rd.ok && k < n; ++k) {
        StringView name = rd.field(), code = rd.field();
        if (rd.ok) out.emplace(String(name), code);
    }
    return rd.ok && rd.in.empty();
}

inline u64 pack_cap(const Config& c) { return c.max_bytes / 8; }

template <class F>
void for_each_entry(const Config& c, F fn) {
    for (char kind : {'m', 'r', 'p', 'i'}) {
        String top = c.dir + "/" + kind;
        DIR* d = opendir(top.c_str());
        if (!d) continue;
        Vec<String> subs;
        while (struct dirent* e = readdir(d))
            if (e->d_name[0] != '.') subs.push_back(top + "/" + e->d_name);
        closedir(d);
        for (const String& sub : subs) {
            DIR* s = opendir(sub.c_str());
            if (!s) continue;
            while (struct dirent* e = readdir(s)) {
                StringView name = e->d_name;
                String p = sub + "/" + e->d_name;
                struct stat st;
                if (name != "." && name != ".." && lstat(p.c_str(), &st) == 0) fn(kind, name, p, st);
            }
            closedir(s);
        }
    }
}

inline void evict(const Config& c) {
    if (!marked(c)) return;
    struct File {
        String path;
        i64 mtime;
        u64 size;
    };
    Vec<File> files[2];
    u64 total = 0, packs = 0;
    for_each_entry(c, [&](char kind, StringView name, const String& p, const struct stat& st) {
        if (!S_ISREG(st.st_mode)) return;
        if (name[0] == '.' && st.st_mtim.tv_sec + 3600 > std::time(nullptr)) return;
        bool pack = kind == 'p' || kind == 'i';
        files[pack].push_back({p, st.st_mtim.tv_sec * 1000000000 + st.st_mtim.tv_nsec, u64(st.st_size)});
        total += u64(st.st_size);
        if (pack) packs += u64(st.st_size);
    });
    if (total <= c.max_bytes && packs <= pack_cap(c)) return;
    auto by_age = [](const File& a, const File& b) { return a.mtime != b.mtime ? a.mtime < b.mtime : a.path < b.path; };
    sort(files[1], by_age);
    bool over = total > c.max_bytes;
    usize gone = 0;
    if (packs > pack_cap(c))
        for (; gone < files[1].size() && packs > pack_cap(c) / 10 * 8; ++gone)
            if (unlink(files[1][gone].path.c_str()) == 0) total -= files[1][gone].size, packs -= files[1][gone].size;
    if (!over) return;
    files[0].insert(files[0].end(), files[1].begin() + gone, files[1].end());
    sort(files[0], by_age);
    for (const File& f : files[0]) {
        if (total <= c.max_bytes / 10 * 8) break;
        if (unlink(f.path.c_str()) == 0) total -= f.size;
    }
}

constexpr StringView link_magic = "FTLC-I1\n";

inline void store_link(const Config& c, const Hash128& from, const Hash128& to) {
    String out(link_magic);
    put_u64(out, to.lo), put_u64(out, to.hi);
    seal(out, from);
    put_atomic(entry_path(c, 'i', from), out);
}

inline bool load_link(const Config& c, const Hash128& from, Hash128& to) {
    String path = entry_path(c, 'i', from), data;
    StringView body;
    if (!read_regular_file(path, data) || !unseal(data, link_magic, body, from)) return false;
    Reader rd{body};
    to.lo = rd.u(), to.hi = rd.u();
    if (rd.ok && rd.in.empty()) touch(path);
    return rd.ok && rd.in.empty();
}

inline void discard_program(const Config& c, const Hash128& program) {
    if (Hash128 of; load_link(c, program, of)) unlink(entry_path(c, 'r', of).c_str());
    unlink(entry_path(c, 'i', program).c_str());
}

inline bool lookup_program(const Config& c, const Hash128& program, String& exe) {
    Hash128 key;
    if (!load_link(c, program, key)) return false;
    Result r;
    String rpath = entry_path(c, 'r', key), bytes;
    if (!read_regular_file(rpath, bytes) || !decode(bytes, r, key)) return false;
    for (Output& o : r.outputs)
        if (o.kind == 'x') return touch(rpath), exe = std::move(o.bytes), true;
    return false;
}

inline void store(const Config& c, const Hash128& m, Vec<Track::Entry> deps, const Result& r,
                  const Hash128* program = nullptr) {
    mark(c);
    sort(deps, [](const Track::Entry& x, const Track::Entry& y) {
        return x.path != y.path ? x.path < y.path : x.kind < y.kind;
    });
    Hash128 rk = result_key(m, deps);
    String rpath = entry_path(c, 'r', rk);
    struct stat st;
    u64 size = 0;
    if (stat(rpath.c_str(), &st) != 0) {
        String bytes = encode(r, rk);
        size = bytes.size();
        if (!put_atomic(rpath, bytes)) return;
    }
    String mpath = entry_path(c, 'm', m), data;
    Vec<Candidate> cs, old;
    cs.push_back({std::move(deps), rk});
    if (read_regular_file(mpath, data) && decode(data, old, m))
        for (Candidate& o : old) {
            if (o.result == rk) continue;
            if (cs.size() < max_candidates) cs.push_back(std::move(o));
            else unlink(entry_path(c, 'r', o.result).c_str());
        }
    put_atomic(mpath, encode(cs, m));
    if (program) store_link(c, *program, rk);
    if ((rk.lo & 31) == 0 || size > c.max_bytes / 256 || c.max_bytes < (u64{1} << 20)) evict(c);
}

inline void discard_results(const Config& c, Hash128 key) {
    String manifest = entry_path(c, 'm', key), data;
    Vec<Candidate> entries;
    if (read_regular_file(manifest, data) && decode(data, entries, key))
        for (const Candidate& e : entries) unlink(entry_path(c, 'r', e.result).c_str());
    unlink(manifest.c_str());
}

constexpr u64 stats_fold_bytes = 64 << 10;

inline bool record_lock(int fd, short type, bool wait) {
    struct {
        short type, whence = 0;
        i64 start = 0, len = 0;
        int pid = 0, pad = 0;
    } fl{type};
    int r;
    while ((r = fcntl(fd, wait ? 7 : 6 , &fl)) < 0 && wait && errno == EINTR) {}
    return r == 0;
}

inline void stats_totals(const Config& c, u64 (&v)[3]) {
    String data;
    if (!read_regular_file(c.dir + "/stats-total", data)) return;
    unsigned long long h = 0, m = 0, u = 0;
    if (std::sscanf(data.c_str(), "%llu %llu %llu", &h, &m, &u) == 3) v[0] += h, v[1] += m, v[2] += u;
}

inline void count_outcome(const Config& c, int which ) {
    String path = c.dir + "/stats";
    int fd = open(path.c_str(), O_RDWR | O_APPEND | O_CREAT | O_CLOEXEC, 0666);
    if (fd < 0) return;
    record_lock(fd, 0, true);
    if (write(fd, &"hmu"[which], 1) != 1) {}
    struct stat st;
    if (fstat(fd, &st) == 0 && u64(st.st_size) >= stats_fold_bytes
        && record_lock(fd, 1, false) && fstat(fd, &st) == 0) {
        String data(usize(st.st_size), '\0');
        long n = pread(fd, data.data(), data.size(), 0);
        if (n == st.st_size) {
            u64 v[3] = {};
            stats_totals(c, v);
            for (char ch : data) ++v[ch == 'h' ? 0 : ch == 'm' ? 1 : 2];
            char buf[96];
            std::snprintf(buf, sizeof buf, "%llu %llu %llu\n", static_cast<unsigned long long>(v[0]),
                          static_cast<unsigned long long>(v[1]), static_cast<unsigned long long>(v[2]));
            if (put_atomic(c.dir + "/stats-total", buf) && ftruncate(fd, 0) != 0) {}
        }
    }
    close(fd);
}

inline bool cache_name(StringView n) {
    if (n.starts_with('.')) return true;
    if (n.ends_with(".lock") || n.ends_with(".build")) n = n.substr(0, n.rfind('.'));
    return !n.empty() && n.find_first_not_of("0123456789abcdef.-") == StringView::npos;
}
inline void remove_tree(const String& path) {
    DIR* d = opendir(path.c_str());
    if (!d) return;
    Vec<String> names;
    while (struct dirent* e = readdir(d))
        if (std::strcmp(e->d_name, ".") != 0 && std::strcmp(e->d_name, "..") != 0 && cache_name(e->d_name))
            names.push_back(e->d_name);
    closedir(d);
    for (const String& n : names) {
        String p = path + "/" + n;
        struct stat st;
        if (lstat(p.c_str(), &st) == 0 && S_ISDIR(st.st_mode)) remove_tree(p), rmdir(p.c_str());
        else unlink(p.c_str());
    }
}

inline int stats_or_clear_command(const Config& c, StringView what, StringView unset = {}) {
    if (c.dir.empty()) {
        std::fprintf(stderr, "ftlc: error: no cache directory: set FTLC_CACHE_DIR, XDG_CACHE_HOME or HOME\n");
        return 1;
    }
    if (what == "clear") {
        if (!marked(c) && access(c.dir.c_str(), F_OK) == 0) {
            std::fprintf(stderr, "ftlc: error: %s has no CACHEDIR.TAG: not a cache directory ftlc made; nothing removed\n",
                         c.dir.c_str());
            return 1;
        }
        for (const char* sub : {"m", "r", "p", "i", "id", "run"})
            remove_tree(c.dir + "/" + sub), rmdir((c.dir + "/" + sub).c_str());
        unlink((c.dir + "/stats").c_str());
        unlink((c.dir + "/stats-total").c_str());
        std::printf("cache cleared: %s\n", c.dir.c_str());
        return 0;
    }
    u64 n[3] = {}, bytes = 0, pack_bytes = 0;
    for_each_entry(c, [&](char kind, StringView name, const String&, const struct stat& st) {
        if (name[0] == '.') return;
        if (kind != 'i') ++n[kind == 'm' ? 0 : kind == 'r' ? 1 : 2];
        bytes += u64(st.st_size);
        if (kind == 'p') pack_bytes += u64(st.st_size);
    });
    String data;
    u64 v[3] = {};
    stats_totals(c, v);
    if (read_regular_file(c.dir + "/stats", data))
        for (char ch : data) ++v[ch == 'h' ? 0 : ch == 'm' ? 1 : 2];
    std::printf("cache directory  %s (%s)\n", c.dir.c_str(), c.enabled ? "on" : "off: --cache=on or FTLC_CACHE=1");
    if (!unset.empty())
        std::printf("not used now     %.*s is set: no compile is cached while it is\n", int(unset.size()),
                    unset.data());
    std::printf("results          %lu (%lu distinct commands)\n", n[1], n[0]);
    auto size = [](u64 b) {
        char t[32];
        std::snprintf(t, sizeof t, b < 1000000 ? "%.1f KB" : "%.1f MB", f64(b) / (b < 1000000 ? 1e3 : 1e6));
        return String(t);
    };
    std::printf("size             %s of %s\n", size(bytes).c_str(), size(c.max_bytes).c_str());
    std::printf("function code    %lu files, %s of %s\n", n[2], size(pack_bytes).c_str(), size(pack_cap(c)).c_str());
    u64 looked = v[0] + v[1];
    std::printf("hits             %lu of %lu lookups (%.1f%%)\n", v[0], looked,
                looked ? 100.0 * f64(v[0]) / f64(looked) : 0.0);
    std::printf("not cacheable    %lu\n", v[2]);
    return 0;
}

}

namespace Ftl::Run {

inline pid_t fork_child() {
    std::fflush(nullptr);
#if defined(__ftl_windows__)
    Ftl::fatal("not available on Windows yet");
#else
    pid_t pid = fork();
    if (pid < 0) Ftl::fatal("cannot run a child process: %s", std::strerror(errno));
    return pid;
#endif
}

inline int spawn(
    const Vec<String>& args, int in_fd, int out_fd, int err_fd, unsigned timeout, const char* path = nullptr
) {
#if defined(__wasi__)
    static_cast<void>(in_fd), static_cast<void>(out_fd), static_cast<void>(err_fd), static_cast<void>(timeout);
    static_cast<void>(path);
    Ftl::fatal("'%s': running a program is not available in the WebAssembly ftlc", args[0].c_str());
#else
    Vec<char*> av;
    for (const String& a : args) av.push_back(const_cast<char*>(a.c_str()));
    av.push_back(nullptr);
#if defined(__ftl_windows__)
    std::fflush(nullptr);
    posix_spawn_file_actions_t moves;
    posix_spawn_file_actions_init(&moves);
    for (int to = 0; int fd : {in_fd, out_fd, err_fd}) {
        if (fd >= 0) posix_spawn_file_actions_adddup2(&moves, fd, to);
        ++to;
    }
    pid_t pid = -1;
    int failed = posix_spawnp(&pid, path ? path : av[0], &moves, nullptr, av.data(), environ);
    posix_spawn_file_actions_destroy(&moves);
    if (failed) return 127 << 8;
#else
    pid_t pid = fork_child();
    if (pid == 0) {
        if (in_fd >= 0) dup2(in_fd, 0);
        if (out_fd >= 0) dup2(out_fd, 1);
        if (err_fd >= 0) dup2(err_fd, 2);
        if (timeout) alarm(timeout);
        execvp(path ? path : av[0], av.data());
        _exit(127);
    }
#endif
    bool killed = false;
    int ws = 0;
#if defined(__linux__)
    if (int pfd = timeout ? int(syscall(SYS_pidfd_open, pid, 0)) : -1; pfd >= 0) {
        pollfd p{pfd, POLLIN, 0};
        if (poll(&p, 1, int(timeout * 1000 + 1000)) == 0) killed = kill(pid, SIGKILL) == 0;
        close(pfd);
    }
#else
    for (unsigned ms = 0; timeout && ms <= timeout * 1000 + 1000; ms += 5) {
        if (waitpid(pid, &ws, WNOHANG) == pid) return ws;
        usleep(5000);
    }
    if (timeout) killed = kill(pid, SIGKILL) == 0;
#endif
    while (waitpid(pid, &ws, 0) < 0)
        if (errno != EINTR) return -1;
    return killed ? SIGALRM : ws;
#endif
}

inline String read_whole_fd(int fd) {
    String s;
    lseek(fd, 0, SEEK_SET);
    read_fd(fd, s);
    return s;
}

inline int temp_fd(const String& dir) {
    String t = dir + "/ftlc-XXXXXX";
    int fd = mkstemp(t.data());
    if (fd >= 0) unlink(t.c_str());
    return fd;
}

}
