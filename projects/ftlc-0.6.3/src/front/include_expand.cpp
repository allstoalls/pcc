// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include "driver/include_report.cpp"
#include "front/libimage.h"
#if FTLC_CUDA
#include "front/openmp.h"
#endif
#include "support/parallel.h"
#include "support/scan.h"
#if FTLC_CUDA
#include "cuda/cuda.h"
#endif
#include "support/track.h"

namespace {
using Ftl::is_ident_char;

long read_or_fail(int fd, char* to, usize n, const char* path) {
    for (;;) {
        long k = read(fd, to, n);
        if (k >= 0) return k;
        if (errno != EINTR) Ftl::fatal("cannot read '%s': %s", path, std::strerror(errno));
    }
}

[[gnu::noinline]] void read_rest(int fd, String& s, long size, const char* path) {
    char buf[65536];
    for (long k; (size <= 0 || s.size() < usize(size)) && (k = read_or_fail(fd, buf, sizeof buf, path)) > 0;) {
        s.append(buf, usize(k));
        if (s.size() > (usize{1} << 31)) Ftl::fatal("'%s' is larger than 2 GiB", path);
    }
}

bool read_blocks(int fd, char* to, usize n) {
    constexpr usize block = usize{1} << 20;
    Atomic<bool> short_read{false};
    Ftl::parallel_for(Ftl::iota_order((n + block - 1) / block), n / 8 * Ftl::work_ns, [&](u32 k) {
        usize o = usize{k} * block, e = min(n, o + block);
        for (long r; o < e && (r = pread(fd, to + o, e - o, static_cast<off_t>(o))) > 0;) o += usize(r);
        if (o < e) short_read = true;
    });
    return !short_read;
}

String read_file(const char* path, StringView head = {}) {
#if FTLC_CUDA
    if (const Ftl::Own::File* f = Ftl::Own::file(path)) return String(f->text, f->size);
#endif
    bool std_in = path[0] == '-' && !path[1];
    int fd = std_in ? 0 : open(path, O_RDONLY);
    if (fd < 0) Ftl::fatal("cannot open '%s': %s", path, std::strerror(errno));
    struct stat st;
    bool stat_ok = fstat(fd, &st) == 0;
    if (!std_in && stat_ok && S_ISDIR(st.st_mode)) Ftl::fatal("'%s' is a directory", path);
    String stamp = !std_in && stat_ok ? Ftl::Track::read_stamp(st) : String();
    String s;
    long start = std_in ? lseek(fd, 0, SEEK_CUR) : 0;
    long size = stat_ok && S_ISREG(st.st_mode) && start >= 0 ? st.st_size - start : -1;
    usize n = 0;
    if (i64{size} > i64{1} << 31) Ftl::fatal("'%s' is larger than 2 GiB", path);
    if (size > 0) {
        usize want = usize(size), h = head.size();
        s.reserve(h + want + 16384);
        Ftl::prefault(s.data(), h + want);
        s.resize_and_overwrite(h + want, [](char*, usize m) { return m; });
        std::memcpy(s.data(), head.data(), h);
        char* to = s.data() + h;
        if (!std_in && want >= usize{4} << 20 && Ftl::jobs() > 1) {
            if (read_blocks(fd, to, want)) n = want;
            lseek(fd, static_cast<off_t>(n), SEEK_SET);
        }
        for (long k; n < want && (k = read_or_fail(fd, to + n, want - n, path)) > 0;) n += usize(k);
        s.resize(h + n);
    } else {
        s = head;
    }
    if (size <= 0 || n < usize(size)) read_rest(fd, s, size > 0 ? size + long(head.size()) : size, path);
    if (!std_in) close(fd);
    if (std_in) Ftl::Track::uncacheable("the input is standard input");
    else Ftl::Track::read(path, StringView(s).substr(head.size()), stamp);
    return s;
}

usize bom_size(const char* p, usize n) {
    return n >= 3 && u8(p[0]) == 0xEF && u8(p[1]) == 0xBB && u8(p[2]) == 0xBF
        ? 3
        : 0;
}

String read_source(const char* path, StringView head = {}) {
    String s = read_file(path, head);
    const usize h = head.size();
    if (usize b = bom_size(s.data() + h, s.size() - h)) s.erase(h, b);
    if (s.size() >= h + 2 && s[h] == '#' && s[h + 1] == '!')
        for (usize i = h; i < s.size() && s[i] != '\n'; ++i) s[i] = ' ';
    return s;
}

template <class F>
bool read_small_file(const char* path, F&& space) {
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return false;
    struct stat st;
    bool known = fstat(fd, &st) == 0;
    if (known && !S_ISREG(st.st_mode) && !S_ISCHR(st.st_mode)) {
        close(fd);
        Ftl::fatal("cannot include '%s': not a regular file", path);
    }
    usize want = known && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size < (1 << 20) ? usize(st.st_size) : 0, n = 0;
    if (want) {
        String stamp = Ftl::Track::read_stamp(st);
        char* buf = space(want);
        for (long k; n < want && (k = read(fd, buf + n, want - n)) > 0;) n += usize(k);
        if (n == want) Ftl::Track::read(path, StringView(buf, n), stamp);
    }
    close(fd);
    return want && n == want;
}

bool read_whole(const char* path, char* to, usize n, String& stamp) {
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return false;
    if (struct stat st; Ftl::Track::on()) {
        if (fstat(fd, &st) != 0 || usize(st.st_size) != n) return close(fd), false;
        stamp = Ftl::Track::read_stamp(st);
    }
    usize got = n >= usize{4} << 20 && Ftl::jobs() > 1 && read_blocks(fd, to, n) ? n : 0;
    for (long k; got < n && (k = read(fd, to + got, n - got)) > 0;) got += usize(k);
    close(fd);
    return got == n;
}

StringView read_included_file(const char* path, String& owned) {
#if FTLC_CUDA
    if (const Ftl::Own::File* f = Ftl::Own::file(path)) return StringView(f->text, f->size);
#endif
    StringView got;
    if (read_small_file(path, [&](usize n) {
            char* buf = static_cast<char*>(Ftl::arena().alloc(n, 1));
            got = StringView(buf, n);
            return buf;
        }))
        return got.substr(bom_size(got.data(), got.size()));
    owned = read_source(path);
    return owned;
}

String (*included_text_filter)(StringView) = nullptr;
StringView read_included(const char* path, String& owned) {
    StringView s = read_included_file(path, owned);
#if FTLC_CUDA
    if (Ftl::Cuda::on() && !StringView(path).starts_with(Ftl::Cuda::embedded_root)) Ftl::Cuda::note_names(s);
#endif
    if (included_text_filter) owned = included_text_filter(s), s = owned;
    return s;
}

String canonical_path(const String& path) {
#if FTLC_CUDA
    if (const Ftl::Cuda::EmbeddedFile* f = Ftl::Cuda::embedded_file(path))
        return String(Ftl::Cuda::embedded_root) + f->name;
    if (path.starts_with(Ftl::Cuda::embedded_root)) return path;
#endif
    String s = Ftl::real_path(path.c_str());
    if (s.empty()) {
        Ftl::Track::canon(path, "-");
        return path;
    }
    Ftl::Track::canon(path, s);
    return s;
}

String file_id(const String& path, usize* size = nullptr, int at = -1, const char* rel = nullptr) {
#if FTLC_CUDA
    if (path.starts_with(Ftl::Own::root)) {
        const Ftl::Own::File* f = Ftl::Own::file(path);
        if (f && size) *size = f->size;
        return f ? "own:" + String(f->name) : "";
    }
#endif
    struct stat st;
    bool found = at != -2 && (at >= 0 ? fstatat(at, rel, &st, 0) : stat(path.c_str(), &st)) == 0;
    bool tracked = Ftl::Track::on();
    String observed, id = found ? Ftl::Track::file_identity(st, tracked ? &observed : nullptr) : String();
    if (tracked) Ftl::Track::add(Ftl::Track::File, path, std::move(observed));
    if (id.empty()) return id;
    if (size && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size < (i64{1} << 31)) *size = usize(st.st_size);
    return id;
}
bool file_exists(const String& path) { return !file_id(path).empty(); }

#if FTLC_CUDA
#include "cuda/front/headers_at_first.h"
#endif
struct IncludeFiles {
    Vec<String> dirs;
    usize quote_dirs = 0;
    UnorderedMap<String, String> exists_cache{};
    UnorderedMap<String, String> canon_cache{};
    UnorderedMap<String, usize> sizes{};
    struct DirFds {
        Vec<int> fd{};
        Vec<String> of{};
        DirFds() = default;
        DirFds(const DirFds&) = delete;
        DirFds& operator=(const DirFds&) = delete;
        ~DirFds() {
            for (int f : fd)
                if (f >= 0) close(f);
        }
    } dir_fds{};
    int dir_fd(usize k) {
#ifdef O_PATH
        if (dir_fds.fd.size() < dirs.size()) dir_fds.fd.resize(dirs.size(), -1), dir_fds.of.resize(dirs.size());
        int& f = dir_fds.fd[k];
        if (dir_fds.of[k] != dirs[k]) {
            if (f >= 0) close(f);
            dir_fds.of[k] = dirs[k];
            if ((f = open(dirs[k].c_str(), O_PATH | O_DIRECTORY | O_CLOEXEC)) < 0)
                f = errno == ENOENT || errno == ENOTDIR ? -2 : -1;
        }
        return f;
#else
        (void)k;
        return -1;
#endif
    }
    UnorderedMap<String, bool> subdirs{};
    bool absent(usize k, StringView name) {
        usize slash = name.find('/');
        if (slash == StringView::npos) return false;
#if FTLC_CUDA
        if (dirs[k].starts_with(Ftl::Own::root)) return false;
#endif
        String a(name.substr(0, slash));
        auto [it, fresh] = subdirs.try_emplace(dirs[k] + "/" + a);
        if (fresh) {
            struct stat st;
            int at = dir_fd(k);
            it->second = at != -2 && (at >= 0 ? fstatat(at, a.c_str(), &st, 0) : stat(it->first.c_str(), &st)) == 0
                && S_ISDIR(st.st_mode);
        }
        return !it->second;
    }
#if FTLC_CUDA
#include "cuda/front/include_files_members.h"
#endif
    String resolve_include(StringView name, bool angle, const String& dir, int from = -1, int* at = nullptr) {
#if FTLC_CUDA
        if (name.substr(name.rfind('/') + 1).starts_with("curand")) Ftl::Cuda::has_curand = true;
#endif
        String n(name);
        if (at) *at = -1;
        if (n.empty()) return "";
        if (n[0] == '/') return exists(n) ? n : "";
        if (!angle && from < 0)
#if FTLC_CUDA
            if (String path = dir + n; !beside_own(dir, n) && exists(path)) return path;
        const bool library = Ftl::Cuda::from_nvidia(name);
        Ftl::Cuda::groups_read |= Ftl::Cuda::library_group(name);
#else
            if (String path = dir + n; exists(path)) return path;
#endif
        bool skip = dirs.size() > 1 && !Ftl::Track::on();
#if FTLC_CUDA
        for (usize k = max(usize(max(from, 0)), angle ? quote_dirs : 0); k < dirs.size(); ++k) {
            if (library && (installed(dirs[k]) || dirs[k].starts_with(Ftl::Cuda::embedded_root))) break;
            if (skip && absent(k, n)) continue;
            String path = dirs[k] + "/" + n;
            if (!id_of(path, k, n.c_str()).empty() && !(installed(dirs[k]) && chosen_elsewhere(n))) {
#else
        for (usize k = max(usize(max(from, 0)), angle ? quote_dirs : 0); k < dirs.size(); ++k)
            if (String path = dirs[k] + "/" + n; !(skip && absent(k, n)) && !id_of(path, k, n.c_str()).empty()) {
#endif
                if (at) *at = int(k);
                return path;
            }
#if FTLC_CUDA
        }
        if (skip && n.contains('/'))
            for (const String& d : dirs) exists_cache.try_emplace(d + "/" + n);
        if (n == "omp.h" && Ftl::OpenMP::supported)
            if (String path = String(Ftl::OpenMP::headers) + n; exists(path)) return path;
        if (library && Ftl::Cuda::lacks(name).empty())
            if (String path = Ftl::Cuda::toolkit + "/include/" + n; exists(path)) return path;
#endif
        return "";
    }
    struct Probe {
        String path;
        usize k, rel;
        String id{};
        usize size = 0;
        bool done = false;
    };
    void chain(Vec<Probe>& probes, Vec<u32>& chains, StringView name, bool angle, const String& dir, int from) {
        if (name.empty() || name.find_first_of("/\\") != StringView::npos) return;
        chains.push_back(u32(probes.size()));
        if (!angle && from < 0) probes.push_back({dir + String(name), 0, String::npos});
        for (usize k = max(usize(max(from, 0)), angle ? quote_dirs : 0); k < dirs.size(); ++k)
            probes.push_back({dirs[k] + "/" + String(name), k, dirs[k].size() + 1});
    }
    void prefetch(Vec<Probe>& probes, const Vec<u32>& chains) {
        StringSet claimed;
        Vec<u32> from;
        Vec<usize> to;
        for (usize c = 0; c < chains.size(); ++c) {
            usize e = c + 1 < chains.size() ? chains[c + 1] : probes.size(), a = chains[c], z = a;
            while (z < e && !exists_cache.contains(probes[z].path) && claimed.insert(probes[z].path).second) ++z;
            if (z > a) from.push_back(u32(a)), to.push_back(z);
        }
        Vec<int> fds(dirs.size());
        for (usize k = 0; k < dirs.size(); ++k) fds[k] = dir_fd(k);
        Ftl::parallel_for(Ftl::iota_order(from.size()), u64(claimed.size()) * 15 * Ftl::work_ns, [&](u32 c) {
            for (usize i = from[c]; i < to[c]; ++i) {
                Probe& p = probes[i];
                bool by_path = p.rel == String::npos;
                p.id = file_id(p.path, &p.size, by_path ? -1 : fds[p.k], by_path ? nullptr : p.path.c_str() + p.rel);
                p.done = true;
                if (!p.id.empty()) break;
            }
        });
        for (Probe& p : probes)
#if FTLC_CUDA
            if (p.done)
                if (auto [it, fresh] = exists_cache.try_emplace(p.path, std::move(p.id));
                    fresh && !it->second.empty()) {
                    if (p.size) sizes.emplace(p.path, p.size);
                    note_header(p.path);
                }
#else
            if (p.done && exists_cache.try_emplace(p.path, std::move(p.id)).second && p.size)
                sizes.emplace(p.path, p.size);
#endif
    }
    const String& id_of(const String& p, usize k = 0, const char* rel = nullptr) {
        auto [it, fresh] = exists_cache.try_emplace(p);
        if (fresh)
#if FTLC_CUDA
            if (usize n = 0; !(it->second = file_id(p, &n, rel ? dir_fd(k) : -1, rel)).empty()) {
                if (n) sizes.emplace(p, n);
                note_header(p);
            }
#else
            if (usize n = 0; !(it->second = file_id(p, &n, rel ? dir_fd(k) : -1, rel)).empty() && n)
                sizes.emplace(p, n);
#endif
        return it->second;
    }
    usize size_of(const String& p) const {
        auto it = sizes.find(p);
        return it == sizes.end() ? 0 : it->second;
    }
    bool exists(const String& p) { return !id_of(p).empty(); }
    String identity(const String& p) {
        if (Ftl::Track::on()) canonical(p);
        const String& id = id_of(p);
        return id.empty() ? p : id;
    }
    const String& canonical(const String& p) {
        auto [it, fresh] = canon_cache.try_emplace(p);
        if (fresh) it->second = canonical_path(p);
        return it->second;
    }
};

struct IncludeText {
    static bool digit_separator(StringView ln, usize i) {
        if (i + 1 >= ln.size() || !is_ident_char(ln[i + 1])) return false;
        usize j = i;
        while (j > 0 && (is_ident_char(ln[j - 1]) || ln[j - 1] == '.' || ln[j - 1] == '\'')) --j;
        if (j < i && ln[j] == '.') ++j;
        return j < i && ln[j] >= '0' && ln[j] <= '9';
    }
    static usize literal_over(StringView ln, usize at) {
        const char* d = ln.data();
        for (usize i = at < 16 ? 0 : usize(Ftl::find_byte(d, d + at, '"', '\'') - d); i < at; ++i)
            if (ln[i] == '"' || (ln[i] == '\'' && !digit_separator(ln, i)))
                if ((i = literal_end(ln, i)) >= at) return i;
        return StringView::npos;
    }
    static bool raw_quote(StringView ln, usize q) {
        if (q == 0 || ln[q - 1] != 'R') return false;
        usize j = q - 1;
        char c = j > 0 ? ln[j - 1] : 0;
        j -= c == 'L' || c == 'u' || c == 'U' ? 1 : c == '8' && j > 1 && ln[j - 2] == 'u' ? 2 : 0;
        return j == 0 || !is_ident_char(ln[j - 1]);
    }
    static usize literal_end(StringView ln, usize i) {
        if (ln[i] == '"' && raw_quote(ln, i)) {
            usize p = ln.find('(', i);
            usize q = p == StringView::npos ? p : ln.find(")" + String(ln.substr(i + 1, p - i - 1)) + "\"", p);
            return q == StringView::npos ? ln.size() : q + p - i;
        }
        char c = ln[i];
        for (++i; i < ln.size() && ln[i] != c; ++i) i += ln[i] == '\\';
        return min(i, ln.size());
    }
    static StringView directive_of(StringView ln) {
        usize k = 0;
        while (k < ln.size() && (ln[k] == ' ' || ln[k] == '\t')) ++k;
        if (k >= ln.size() || ln[k] != '#') return {};
        ++k;
        while (k < ln.size() && (ln[k] == ' ' || ln[k] == '\t')) ++k;
        return ln.substr(k);
    }
    static bool odd_directive(StringView ln, bool comment, StringView dir, bool joined) {
        if (!dir.empty()) {
            if (dir[0] == '/' || dir[0] == '\\') return true;
            StringView w = word(dir, 0);
            bool names = w == "define" || w == "undef";
            if (names) w = word(dir, w.size());
            StringView rest = dir.substr(usize(w.data() + w.size() - dir.data()));
            return (rest.starts_with('\\') && (joined || w.empty() || !names)) || (w.empty() && rest.starts_with('/'));
        }
        for (;; comment = false) {
            usize k = 0;
            while (!comment && k < ln.size() && (ln[k] == ' ' || ln[k] == '\t' || ln[k] == '\f' || ln[k] == '\v')) ++k;
            if (!comment && (k == ln.size() || (ln[k] != '/' && ln[k] != '#' && ln[k] != '%'))) return false;
            if (!comment && !ln.substr(k).starts_with("/*")) {
                StringView r = ln.substr(k);
                usize n = r.starts_with('#') ? 1 : r.starts_with("%:") ? 2 : r.size();
                return r.find_first_not_of(" \t\r", n) != StringView::npos;
            }
            usize e = ln.find("*/", comment ? 0 : k + 2);
            if (e == StringView::npos) return false;
            ln.remove_prefix(e + 2);
        }
    }
    static StringView word(StringView s, usize from) {
        while (from < s.size() && (s[from] == ' ' || s[from] == '\t')) ++from;
        usize e = from;
        while (e < s.size() && is_ident_char(s[e])) ++e;
        return s.substr(from, e - from);
    }
    static bool null_directive(StringView ln) {
        usize k = 0;
        while (k < ln.size() && (ln[k] == ' ' || ln[k] == '\t')) ++k;
        if (k >= ln.size() || ln[k] != '#') return false;
        StringView r = ln.substr(k + 1);
        auto trim = [](StringView& t) {
            while (!t.empty() && (t[0] == ' ' || t[0] == '\t' || t[0] == '\r')) t.remove_prefix(1);
        };
        trim(r);
        if (r.empty() || r.starts_with("//")) return !ln.ends_with('\\');
        if (!r.starts_with("/*")) return false;
        usize c = r.find("*/", 2);
        if (c == StringView::npos) return true;
        r.remove_prefix(c + 2);
        trim(r);
        return r.empty();
    }
    static bool plain_code(StringView ln) {
        while (!ln.empty() && (ln.back() == '\r' || ln.back() == ' ' || ln.back() == '\t')) ln.remove_suffix(1);
        if (ln.ends_with('\\')) return false;
        return ln.find_first_of("\"'") == StringView::npos || (!ln.contains('/') && !ln.contains("R\""));
    }
    static String guard_of(StringView src, usize* open_line, usize* close_line, bool branch = false) {
#if FTLC_CUDA
        if (src.find("ifndef") == StringView::npos) return "";
#endif
        String g;
        int d = 0, prefix_depth = 0, prefix_code = 0;
        bool in_comment = false, defined = false;
        usize pos = 0, g_line = 0;
        for (usize i = 0; pos <= src.size(); ++i) {
            usize e = src.find('\n', pos);
            if (e == StringView::npos) e = src.size();
            StringView ln = src.substr(pos, e - pos);
            bool has_next = e < src.size();
            usize start = pos;
            pos = e + 1;
            if (branch && !g.empty() && !defined && i > g_line + 32) return "";
            StringView dir = in_comment ? StringView{} : directive_of(ln);
            usize code_from = 0;
            bool started_in = in_comment;
            for (usize k = 0; k + 1 < ln.size();) {
                if (!in_comment) {
                    k = ln.find('/', k);
                    if (k == StringView::npos || k + 1 >= ln.size()) break;
                    if (ln[k + 1] == '/') break;
                    if (ln[k + 1] == '*') in_comment = true, k += 2;
                    else ++k;
                } else {
                    usize c = ln.find('/', k + 1);
                    while (c != StringView::npos && ln[c - 1] != '*') c = ln.find('/', c + 1);
                    if (c == StringView::npos) break;
                    if (started_in && code_from == 0) code_from = c + 1;
                    in_comment = false, k = c + 1;
                }
            }
            if (started_in) ln = code_from == 0 ? StringView{} : ln.substr(code_from);
            else if (g.empty() && null_directive(ln)) continue;
            if (dir.empty()) {
                if (g.empty() || d == 0) {
                    StringView t = ln;
                    while (!t.empty() && (t[0] == ' ' || t[0] == '\t' || t[0] == '\r')) t.remove_prefix(1);
                    if (!t.empty() && !(g.empty() && in_comment) && !(t[0] == '/' || t[0] == '*')
                        && !(branch && g.empty() && ++prefix_code <= 8 && plain_code(ln)))
                        return "";
                }
                continue;
            }
            if (g.empty()) {
                if (branch && (prefix_depth > 0 || !dir.starts_with("ifndef"))) {
                    if (ln.ends_with('\\')) return "";
                    if (dir.starts_with("if")) ++prefix_depth;
                    else if (dir.starts_with("endif")) {
                        if (prefix_depth-- == 0) return "";
                    } else if (prefix_depth == 0 && (dir.starts_with("else") || dir.starts_with("elif"))) return "";
                    continue;
                }
                if (!dir.starts_with("ifndef")) return "";
                g = String(word(dir, 6));
                if (g.empty() || !has_next) return "";
                if (branch) {
                    *open_line = pos;
                    g_line = i;
                    d = 1;
                    continue;
                }
                usize ne = src.find('\n', pos);
                StringView def = directive_of(src.substr(pos, ne == StringView::npos ? StringView::npos : ne - pos));
                if (!def.starts_with("define") || word(def, 6) != g) return "";
                *open_line = i;
                d = 1;
                continue;
            }
            if (d == 0) return "";
            if (branch) {
                bool end = d == 1 && (dir.starts_with("else") || dir.starts_with("elif") || dir.starts_with("endif"));
                if (d == 1 && dir.starts_with("define") && word(dir, 6) == g) defined = true;
                if (end) {
                    if (!defined) return "";
                    *close_line = start;
                    return g;
                }
            }
            if (dir.starts_with("if")) ++d;
            else if (dir.starts_with("endif") && --d == 0) {
                if (!branch) *close_line = i;
            } else if (!branch && d == 1 && (dir.starts_with("else") || dir.starts_with("elif"))) return "";
        }
        if (d != 0) return "";
        return g;
    }
    static bool only_closing(StringView t) {
        for (StringView ln : Ftl::split(t, '\n')) {
            if (StringView d = directive_of(ln); !d.empty()) {
                StringView w = word(d, 0);
                if (w == "if" || w == "ifdef" || w == "ifndef" || w.starts_with("elif") || w == "else" || w == "endif"
                    || (w == "pragma" && word(d, 6) == "once"))
                    continue;
                return false;
            }
            for (usize k = 0; k < ln.size() && !(ln[k] == '/' && k + 1 < ln.size() && ln[k + 1] == '/'); ++k)
                if (ln[k] != '}' && ln[k] != ';' && ln[k] != ' ' && ln[k] != '\t' && ln[k] != '\r') return false;
        }
        return true;
    }
    static bool in_dead_group(const Vec<u8>& groups) {
        return any_of(groups, [](u8 st) { return st == 2 || st == 3; });
    }
    void const_group(Vec<u8>& groups, StringView rest) {
        auto value = [&](StringView d, usize kw) {
            if (kw >= 5 && d.substr(kw - 3, 3) == "def") {
                int v = name_state(word(d, kw));
                return d[kw - 4] == 'n' && v >= 0 ? 1 - v : v;
            }
            return d.size() > kw && (d[kw] == ' ' || d[kw] == '\t' || d[kw] == '(') ? known_value(d.substr(kw)) : -1;
        };
        if (rest.starts_with("if")) {
            int v = value(rest, rest.starts_with("ifdef") ? 5 : rest.starts_with("ifndef") ? 6 : 2);
            groups.push_back(v == 1 ? 1 : v == 0 ? 2 : 0);
        } else if (rest.starts_with("el") && !groups.empty()) {
            u8& st = groups.back();
            if (st == 2 && rest.starts_with("elif")) {
                int v = value(rest, rest.starts_with("elifdef") ? 7 : rest.starts_with("elifndef") ? 8 : 4);
                st = v == 1 ? 1 : v == 0 ? 2 : 0;
            } else {
                st = st == 1 || st == 3 ? 3 : st == 2 && rest.starts_with("else") ? 4 : 0;
            }
        } else if (rest.starts_with("endif") && !groups.empty()) {
            groups.pop_back();
        }
    }
    int known_value(StringView e) {
        if (e.find("/*") != StringView::npos || e.find("//") != StringView::npos) return -1;
        usize i = 0;
        bool bad = false;
        int v = known_value(e, i, bad, 0);
        kv_blank(e, i);
        return bad || i != e.size() ? -1 : v;
    }
    static void kv_blank(StringView e, usize& i) {
        for (;;) {
            if (i < e.size() && (e[i] == ' ' || e[i] == '\t' || e[i] == '\r' || e[i] == '\n')) ++i;
            else if (i + 1 < e.size() && e[i] == '\\' && (e[i + 1] == '\n' || e[i + 1] == '\r')) ++i;
            else return;
        }
    }
    static StringView kv_name(StringView e, usize& i) {
        kv_blank(e, i);
        usize b = i;
        while (i < e.size() && is_ident_char(e[i])) ++i;
        return e.substr(b, i - b);
    }
    int known_value(StringView e, usize& i, bool& bad, int level) {
        if (level < 2) {
            StringView op = level == 0 ? "||" : "&&";
            int v = known_value(e, i, bad, level + 1);
            for (kv_blank(e, i); !bad && e.substr(i).starts_with(op); kv_blank(e, i)) {
                i += 2;
                int w = known_value(e, i, bad, level + 1);
                int absorb = level == 0 ? 1 : 0;
                v = v == absorb || w == absorb ? absorb : v == 1 - absorb && w == 1 - absorb ? 1 - absorb : -1;
            }
            return v;
        }
        kv_blank(e, i);
        if (i >= e.size()) return bad = true, -1;
        if (e[i] == '!' && (i + 1 >= e.size() || e[i + 1] != '=')) {
            ++i;
            int v = known_value(e, i, bad, 2);
            return v < 0 ? v : 1 - v;
        }
        if (e[i] == '(') {
            ++i;
            int v = known_value(e, i, bad, 0);
            kv_blank(e, i);
            if (i >= e.size() || e[i] != ')') return bad = true, -1;
            ++i;
            return v;
        }
        if (e[i] >= '0' && e[i] <= '9') {
            bool nonzero = false;
            for (; i < e.size() && e[i] >= '0' && e[i] <= '9'; ++i) nonzero |= e[i] != '0';
            while (i < e.size() && (e[i] == 'u' || e[i] == 'U' || e[i] == 'l' || e[i] == 'L')) ++i;
            if (i < e.size() && is_ident_char(e[i])) bad = true;
            return nonzero;
        }
        StringView n = kv_name(e, i);
        if (n.empty() || (n[0] >= '0' && n[0] <= '9')) return bad = true, -1;
        if (n == "defined") {
            kv_blank(e, i);
            bool paren = i < e.size() && e[i] == '(';
            if (paren) ++i;
            StringView m = kv_name(e, i);
            kv_blank(e, i);
            if (m.empty() || (paren && (i >= e.size() || e[i++] != ')'))) return bad = true, -1;
            return name_state(m) == 0 ? 0 : -1;
        }
        kv_blank(e, i);
        if (i < e.size() && e[i] == '(') return bad = true, -1;
        return name_state(n) == 0 ? 0 : -1;
    }
    const void* lib_image = nullptr;
    usize lib_image_size = 0;
    StringSet predefined;
    UnorderedMap<String, bool> library_may_name;
    int name_state(StringView n) {
        if (n.empty() || !lib_image) return -1;
        String s(n);
        if (predefined.contains(s)) return -1;
        auto [it, fresh] = library_may_name.try_emplace(std::move(s), true);
        if (fresh)
            it->second = n.starts_with("__has_") || n.starts_with("__STDC") || n.starts_with("__cpp_")
                || Ftl::find_header_int(n) || Ftl::pp_library_defined_name(n)
                || Ftl::pp_header_name(n) || Ftl::pp_header_gated_name(n) || Ftl::library_image_may_name(lib_image, lib_image_size, n);
        return it->second ? -1 : 0;
    }
};

struct IncludePlan : Ftl::ProgramFiles {
    IncludeFiles* files = nullptr;
    String text;
    StringView text_moved;
    Vec<Pair<u32, u32>> other_reads;
    Vec<String> paths;
    Vec<int> found_in;
    Vec<u8> system;
    usize system_from = ~usize{0};
    struct Computed {
        u32 file;
        bool next;
        Vec<String> names;
    };
    Vec<Computed> computed;
    Vec<Pair<usize, usize>> dead_text;
    Vec<Pair<usize, u32>> defines;
    bool odd_directive = false;
    bool late_defs = false;
    Vec<u32> end_lines;
    UnorderedMap<String, u32> ids, canon_ids;
    Vec<Unique<String>> late_owned;
    Vec<u32> head_lines;
    Vec<Pair<Vec<String>, usize>> searches;
    Vec<u8> search_cxx;
    Vec<u32> search_of;
    u32 search_now = 0;
    IncludeFiles& search(u32 f) {
        if (searches.size() > 1 && search_of[f] != search_now)
            search_now = search_of[f], std::tie(files->dirs, files->quote_dirs) = searches[search_now];
        return *files;
    }
    String key(const String& found, u32 s) const { return searches.size() > 1 ? found + '\n' + std::to_string(s) : found; }
    Vec<usize> begin;
    Vec<u8> eol_added;
    UnorderedMap<u32, String> homes;
    String dir(u32 f) const {
        auto home = homes.find(f);
        const String& path = home != homes.end() ? home->second : paths[f];
        usize s = path.rfind('/');
        return s == String::npos ? String() : path.substr(0, s + 1);
    }
    int next_from(u32 f, bool next) const { return next && f ? found_in[f] + 1 : -1; }
    static bool has_include_in(void* self, u32 f, StringView name, bool angle, bool next) {
        auto* p = static_cast<IncludePlan*>(self);
        return !p->search(f).resolve_include(name, angle, p->dir(f), p->next_from(f, next)).empty();
    }
#if FTLC_CUDA
    StringView scanned_text(u32 f) const {
        const usize end = f + 1 < begin.size() ? begin[f + 1] : text_moved.size();
        return text_moved.substr(begin[f], end - begin[f] - 3 - eol_added[f]);
    }
#endif
    static String read_guard_in(void* self, u32 f, bool* plain, bool* closing_rest) {
        auto* p = static_cast<IncludePlan*>(self);
        usize n = p->begin.size();
#if FTLC_CUDA
        StringView t = f < n ? p->scanned_text(f) : p->late_files[f - n].first;
#else
        StringView t = f < n ? p->text_moved.substr(p->begin[f], (f + 1 < n ? p->begin[f + 1] : p->text_moved.size()) - p->begin[f] - 3 - p->eol_added[f])
                             : p->late_files[f - n].first;
#endif
        for (u32 k = f < p->head_lines.size() ? p->head_lines[f] : 0; k > 0; --k) t.remove_prefix(t.find('\n') + 1);
        usize a = 0, b = 0;
        String g = IncludeText::guard_of(t, &a, &b);
        *plain = !g.empty();
        if (*plain) return g;
        g = IncludeText::guard_of(t, &a, &b, true);
        *closing_rest = !g.empty() && IncludeText::only_closing(t.substr(0, a))
            && IncludeText::only_closing(t.substr(b));
        if (!*closing_rest) return "";
        return g;
    }
    static String find_in(void* self, u32 f, StringView name, bool angle) {
        auto* p = static_cast<IncludePlan*>(self);
        return p->search(f).resolve_include(name, angle, p->dir(f));
    }
    Pair<u32, bool> file_of(const String& found, int dir_at, u32 s = 0, bool in_system = false) {
        auto [it, fresh] = ids.try_emplace(key(found, s), u32(paths.size()));
        if (!fresh && found_in[it->second] != dir_at)
            std::tie(it, fresh) = ids.try_emplace(key(found, s) + "\n" + std::to_string(dir_at), u32(paths.size()));
        if (fresh) {
            paths.push_back(found), found_in.push_back(dir_at), search_of.push_back(s);
            system.push_back(in_system || (dir_at >= 0 && usize(dir_at) >= system_from));
            auto [c, first] = canon_ids.try_emplace(files->identity(found), u32(id_file.size()));
            if (first) id_file.push_back(it->second);
            id.push_back(c->second);
        }
        return {it->second, fresh};
    }
    i32 target_of(u32 f, StringView name, bool angle, bool next, bool closed, int* dir_at, String* found) {
        *found = !closed || name.empty() ? String() : search(f).resolve_include(name, angle, dir(f), next_from(f, next), dir_at);
        if (!found->empty()) return 0;
        if (name.empty() && !angle && closed) return EmptyName;
        if (Ftl::builtin_header(name, search_cxx[search_of[f]], angle)) return Builtin;
        missing.emplace_back(name);
        return -2 - i32(missing.size());
    }
    static i32 late_in(void* self, u32 f, StringView name, bool angle, bool next) {
        auto* p = static_cast<IncludePlan*>(self);
        int dir_at = -1;
        String found;
        if (i32 t = p->target_of(f, name, angle, next, true, &dir_at, &found); found.empty()) return t;
        auto [file, fresh] = p->file_of(found, dir_at, p->search_of[f], p->system[f]);
        if (fresh) {
            u32 twin = p->id_file[p->id[file]], n = u32(p->first_line.size() - 1), lines;
            StringView body;
            if (twin != file && twin != 0 && p->units.empty() && p->found_in[twin] == dir_at
                && p->files->canonical(p->dir(file) + ".") == p->files->canonical(p->dir(twin) + ".")) {
                lines = twin < n ? p->first_line[twin + 1] - p->first_line[twin] - p->eol_added[twin]
                                 : (twin - n + 1 < p->late_files.size() ? p->late_files[twin - n + 1].second : p->next_line)
                        - p->late_files[twin - n].second;
#if FTLC_CUDA
            } else if (twin < n && Ftl::Cuda::embedded_file(found)) {
                body = p->scanned_text(twin);
                lines = p->first_line[twin + 1] - p->first_line[twin] - p->eol_added[twin];
#endif
            } else {
                String& owned = *p->late_owned.emplace_back(std::make_unique<String>());
                body = read_included(found.c_str(), owned);
                if (owned.empty()) owned = String(body);
                body = owned;
                lines = u32(std::ranges::count(owned, '\n')) + 2;
            }
            p->late_files.push_back({body, p->next_line});
            p->map.push_back({.file = found, .first = p->next_line, .orig_line = 1});
            p->next_line += lines;
            p->late_end.push_back(p->next_line);
        }
        return i32(file);
    }
    void add(StringView a, StringView b) {
        begin.push_back(text.size());
        room(a.size() + b.size());
        text += a, text += b;
        end_file();
    }
    void room(usize n) {
        usize have = text.size();
        if (text.capacity() < have + n + 4)
            text.reserve(max(have * (have < usize{4} << 20 ? 4 : 2), have + n * 9 / 8 + 65536));
    }
    void end_file() {
        eol_added.push_back(text.empty() || text.back() != '\n');
        if (eol_added.back()) text += '\n';
        text += "\n#\n";
    }
    void include_graph(const String& main, Vec<Ftl::IncludeFile>& out, Vec<Ftl::IncludeEdge>& edges) const {
        auto scanned = u32(first_line.size() - 1);
        auto file_at = [&](u32 line) {
            return u32(line < first_line.back()
                                        ? std::ranges::upper_bound(first_line, line) - first_line.begin() - 1
                                        : scanned + (std::ranges::upper_bound(late_end, line) - late_end.begin()));
        };
        auto own_line = [&](u32 f) {
            if (f >= scanned) return late_files[f - scanned].second;
            return first_line[f] + (f < head_lines.size() ? head_lines[f] : 0);
        };
        auto text_of = [&](u32 f) {
            if (f >= scanned) {
                auto [t, line] = late_files[f - scanned];
                for (usize a = 0; a < t.size(); ++line) {
                    usize e = min(t.find('\n', a), t.size());
                    Ftl::diag_set_line_text(line, String(t.substr(a, e - a)));
                    a = e + 1;
                }
                return String(t);
            }
            return f ? text.substr(begin[f], file_end(f) - eol_added[f] - begin[f]) : main;
        };
        Vec<u32> node_of(id_file.size(), ~0u);
        auto node = [&](u32 f) {
            if (u32& n = node_of[id[f]]; n == ~0u) {
                n = u32(out.size());
                usize dot = paths[f].rfind('.');
                StringView ext = dot == String::npos ? StringView() : StringView(paths[f]).substr(dot);
                bool header = ext == ".h" || ext == ".hpp" || ext == ".hh" || ext == ".hxx";
                out.push_back({paths[f], text_of(id_file[id[f]]), header});
            }
            return node_of[id[f]];
        };
        node(0);
        UnorderedSet<u64> seen;
        for (auto [line, t] : taken)
            if (u32 f = file_at(line); line >= own_line(f) && seen.insert(u64{line} << 32 | t).second)
                edges.push_back({node(f), node(t), line - own_line(f) + 1});
    }
    void own_file(const String& path, u32 s) {
        paths.push_back(path), found_in.push_back(-1), search_of.push_back(s), system.push_back(false);
        id.push_back(u32(id_file.size())), id_file.push_back(u32(paths.size() - 1));
    }
    usize file_end(usize f) const { return (f + 1 < begin.size() ? begin[f + 1] : text.size()) - 3; }
    usize head_bytes = 0;
    bool build(const String& input, usize predefs, String&& main) {
        file_of(input, -1);
        begin.push_back(0), head_bytes = predefs;
        text = std::move(main);
        end_file();
        head_lines.push_back(u32(std::count(text.begin(), text.begin() + predefs, '\n')));
#if FTLC_CUDA
        bool named = scan();
        leave_out_unnamed();
        return named;
#else
        return scan();
#endif
    }
    bool build_units(const Vec<String>& targets, const Vec<Ftl::ProgramFiles::UnitFiles>& us,
                     const Vec<Pair<StringView, StringView>>& roots, const Vec<u32>& unit_search) {
        std::tie(files->dirs, files->quote_dirs) = searches[0];
        usize total = 0;
        for (const String& t : targets) total += t.size() + 4;
        for (auto [a, b] : roots) total += a.size() + b.size() + 4;
        text.reserve(total + total / 2);
        for (const String& t : targets) own_file("<command line>", 0), add(t, {}), head_lines.push_back(0);
        for (usize k = 0; k < us.size(); ++k) {
            if (!us[k].home.empty()) homes[u32(paths.size())] = us[k].home;
            own_file(us[k].base, unit_search[k]), add(roots[k].first, roots[k].second);
            head_lines.push_back(u32(std::ranges::count(roots[k].first, '\n')));
        }
        units = us;
        bool named = scan();
#if FTLC_CUDA
        leave_out_unnamed();
#endif
        for (UnitFiles& u : units) u.main_line = first_line[u.root] + head_lines[u.root];
        if (share && !late_defs) blank_dead_groups();
        return named;
    }
    bool guard_known = true, guard_used = false;
    u8 compiler_guard(StringView rest) {
        bool no = rest.starts_with("ifndef");
        if (!guard_known || !(no || rest.starts_with("ifdef")) || IncludeText::word(rest, no ? 6 : 5) != "__FTLC__") return 0;
        guard_used = true;
        return no ? 2 : 1;
    }
    u8 known_if(u32 f, StringView c) {
        c = c.substr(0, min(c.find("//"), c.find("/*")));
        while (!c.empty() && (c.back() == ' ' || c.back() == '\t' || c.back() == '\r')) c.remove_suffix(1);
        if (c == "0") return 2;
        if (c == "defined(__has_include)" || c == "defined(__has_embed)") return 1;
        for (StringView q : {StringView("__has_include(\""), StringView("__has_embed(\"")})
            if (c.size() > q.size() + 2 && c.starts_with(q) && c.ends_with("\")"))
                return !search(f).resolve_include(c.substr(q.size(), c.size() - q.size() - 2), false, dir(f)).empty();
        return 0;
    }
    const void* lib_image = nullptr;
    usize lib_image_size = 0;
    void blank_dead_groups() {
        auto blank = [&](usize a, usize z) {
            for (; a < z; ++a)
                if (text[a] != '\n') text[a] = ' ';
        };
        IncludeText x;
        x.lib_image = lib_image, x.lib_image_size = lib_image_size;
        usize roots = head_lines.size();
        struct Directive {
            u32 line;
            usize from, to;
            StringView d;
            bool cond;
        };
        Vec<Vec<Directive>> dirs(begin.size());
        Vec<u8> unsure(begin.size());
        for (usize f = 0; f < begin.size(); ++f) {
            usize to = file_end(f);
            bool comment = false, split = false;
            u32 line = first_line[f];
            bool odd_chars = Ftl::find_byte(text.data() + begin[f], text.data() + to, '\f', '\v', '%') < text.data() + to;
            for (usize a = begin[f]; a < to; ++line) {
#if FTLC_CUDA
                if (text[a] == '\n') {
                    split = false, ++a;
                    continue;
                }
#endif
                const char* t = text.data();
                if (!split) {
                    const char* q = t + a;
                    auto comment_mark = [&] { return comment ? q + 1 < t + to && q[1] == '/' : q > t && q[-1] == '/'; };
                    while ((q = Ftl::find_byte(q, t + to, '#', '*', '\\')) < t + to && *q == '*' && !comment_mark()) ++q;
                    if (q == t + to) break;
                    while (q > t + a && q[-1] != '\n') --q;
                    line += u32(Ftl::count_byte(t + a, q, '\n'));
                    a = usize(q - t);
                }
                const char* s = Ftl::find_byte(t + a, t + to, '\n', '*');
                bool star = s < t + to && *s == '*';
                usize z = usize((star ? Ftl::find_byte(s, t + to, '\n') : s) - t);
                StringView ln(t + a, z - a);
                StringView d = comment ? StringView{} : IncludeText::directive_of(ln);
                bool cond = d.starts_with("if") || d.starts_with("el") || d.starts_with("endif");
                if ((star || (!comment && (d.empty() ? odd_chars : d.find_first_of("/\\") != StringView::npos)))
                    && IncludeText::odd_directive(ln, comment, d, z + 1 < to && is_ident_char(t[z + 1])))
                    return;
                if (!d.empty()) dirs[f].push_back({line, a, z, d, cond});
                unsure[f] |= (ln.ends_with('\\') || ln.ends_with("\\\r"))
                    && (cond || ln.contains("//") || (!d.empty() && !d.contains(' ') && !d.contains('\t')));
                usize i = split && !comment && ln.starts_with('*') ? 1 : 0;
                comment |= i == 1;
                split = ((ln.ends_with("/\\") || ln.ends_with("/\\\r")) && !ln.contains("//") && !ln.contains('"')
                         && !ln.contains('\''))
                    || (split && (ln == "\\" || ln == "\\\r"));
                for (; star && i + 1 < ln.size(); ++i) {
                    char c = ln[i], n = ln[i + 1];
                    if (comment) {
                        if (c == '*' && n == '/') comment = false, ++i;
                    } else if (c == '/' && n == '*') {
                        comment = true, ++i;
                    } else if (c == '/' && n == '/') {
                        break;
                    } else if (c == '"' || (c == '\'' && !IncludeText::digit_separator(ln, i))) {
                        i = IncludeText::literal_end(ln, i);
                    }
                }
                a = z + 1;
            }
            StringView t(text.data() + begin[f], to - begin[f]);
            for (usize q = t.find("R\""); q != StringView::npos && !unsure[f]; q = t.find("R\"", q + 2)) {
                StringView ln = t.substr(q, min(t.find('\n', q), t.size()) - q);
                unsure[f] |= IncludeText::raw_quote(text, begin[f] + q + 1) && ln.find('(') < ln.find('"', 2);
            }
        }
        auto note_name = [](StringSet& names, StringView d) {
            if (d.starts_with("define") || d.starts_with("undef"))
                names.emplace(IncludeText::word(d, d[0] == 'd' ? 6 : 5));
        };
        for (usize n = ~usize{0}; n != x.predefined.size();) {
            n = x.predefined.size();
            StringSet live;
            for (usize f = 0; f < begin.size(); ++f) {
                Vec<u8> groups;
                for (const Directive& r : dirs[f]) {
                    if (r.cond) x.const_group(groups, r.d);
                    else if (f < roots || unsure[f] || !IncludeText::in_dead_group(groups)) note_name(live, r.d);
                }
            }
            x.predefined = std::move(live);
        }
        UnorderedSet<u32> blanked;
        for (usize f = 0; f < begin.size(); ++f) {
            usize end = file_end(f);
            Vec<u8> groups;
            Vec<Pair<usize, usize>> dead;
            for (usize k = 0; k < dirs[f].size(); ++k) {
                const Directive& r = dirs[f][k];
                if (r.cond) x.const_group(groups, r.d);
                if (!IncludeText::in_dead_group(groups)) continue;
                if (!r.cond) blanked.insert(r.line);
                dead.push_back({r.cond ? r.to : r.from, k + 1 < dirs[f].size() ? dirs[f][k + 1].from : end});
            }
            if (f < roots && !unsure[f]) continue;
            if (unsure[f]) {
                for (const Directive& r : dirs[f]) blanked.erase(r.line);
                continue;
            }
            if (!search_cxx[search_of[f]]) continue;
            for (auto [a, z] : dead) blank(a, z);
        }
        Vec<u8> reached(begin.size(), 0);
        Vec<u32> work;
        for (usize f = 0; f < roots; ++f) reached[f] = 1, work.push_back(u32(f));
        while (!work.empty()) {
            u32 f = work.back();
            work.pop_back();
            u32 end = f + 1 < first_line.size() ? first_line[f + 1] : next_line;
            for (auto it = std::ranges::lower_bound(includes, first_line[f], {}, &Pair<u32, i32>::first);
                 it != includes.end() && it->first < end; ++it)
                if (it->second >= 0 && usize(it->second) < begin.size() && !blanked.contains(it->first)
                    && !exchange(reached[id_file[id[it->second]]], u8{1}))
                    work.push_back(id_file[id[it->second]]);
            for (auto it = std::ranges::lower_bound(other_reads, first_line[f], {}, &Pair<u32, u32>::first);
                 it != other_reads.end() && it->first < end; ++it)
                if (!blanked.contains(it->first) && !exchange(reached[it->second], u8{1})) work.push_back(it->second);
        }
        for (usize f = roots; f < begin.size(); ++f)
            if (!reached[f] && id_file[id[f]] == f && search_cxx[search_of[f]]) blank(begin[f], file_end(f));
    }
    usize next_define(const String& name, usize& i) const {
        if (odd_directive) {
            usize at = text.find(name, i);
            i = at + 1;
            return at;
        }
        const u32 want = first_bytes(name), mask = name.size() < 4 ? (1u << name.size() * 8) - 1 : ~0u;
        while (i < defines.size())
            if (auto [at, first] = defines[i++]; !((first ^ want) & mask) && StringView(text).substr(at).starts_with(name))
                return at;
        return String::npos;
    }
    bool head_defined = false;
    usize quiet(usize f) const { return f == 0 ? head_bytes : 0; }
    void head_defines() {
        if (exchange(head_defined, true) || !head_bytes) return;
        Vec<Pair<usize, u32>> head;
        StringView t = StringView(text).substr(0, head_bytes);
        for (usize d = 0; (d = t.find("define", d)) != StringView::npos;) {
            const Mark m = define_mark(text, d += 6);
            head.push_back({m.at, m.size});
        }
        defines.insert(defines.begin(), head.begin(), head.end());
    }
    bool read_computed(bool& ok, String& builtins) {
        ok = true, builtins.clear();
        head_defines();
        bool fresh = false;
        for (const Computed& c : computed) {
            Vec<String> names = c.names;
            bool other = false, named = false;
            for (usize k = 0; k < names.size(); ++k)
                for (usize i = 0, at; (at = next_define(names[k], i)) != String::npos;) {
                    usize d = at, e = at + names[k].size();
                    while (d > 0 && (text[d - 1] == ' ' || text[d - 1] == '\t')) --d;
                    if (d < 6 || text.compare(d - 6, 6, "define") != 0 || (e < text.size() && is_ident_char(text[e]))
                        || any_of(dead_text, [&](Pair<usize, usize> r) { return at >= r.first && at < r.second; }))
                        continue;
                    if (e < text.size() && text[e] == '(') continue;
                    usize q = text.find_first_not_of(" \t", e);
                    if (q != String::npos && text.compare(q, 2, "\\\n") == 0) q = text.find_first_not_of(" \t", q + 2);
                    bool angle = q != String::npos && text[q] == '<';
                    usize z = q != String::npos && (angle || text[q] == '"') ? text.find(angle ? '>' : '"', q + 1) : String::npos;
                    if (z == String::npos || text.find('\n', q) < z) {
                        other = true;
                        StringView g = q == String::npos ? StringView() : IncludeText::word(text, q);
                        usize after = q + g.size() < text.size() ? text.find_first_not_of(" \t\r", q + g.size()) : String::npos;
                        if (!g.empty() && (after == String::npos || text[after] == '\n') && !contains(names, g))
                            names.emplace_back(g);
                        continue;
                    }
                    named = true;
                    String name = text.substr(q + 1, z - q - 1), found;
                    int dir_at = -1;
                    i32 t = target_of(c.file, name, angle, c.next, true, &dir_at, &found);
                    if (t == Builtin) builtins += "#include <" + name + ">\n";
                    late_defs |= t != Builtin;
                    if (found.empty() || canon_ids.contains(files->identity(found))) continue;
                    file_of(found, dir_at, search_of[c.file], system[c.file]);
                    String owned;
                    add(read_included(found.c_str(), owned), {});
                    marks.resize(paths.size()), mark_files(paths.size() - 1, paths.size());
                    auto is_define = [](const Mark& m) { return m.kind == MarkDefine; };
                    for (const Mark& m : marks.back().list)
                        if (is_define(m)) defines.push_back({begin.back() + m.at, m.size});
                    erase_if(marks.back().list, is_define);
                    fresh = true;
                }
            ok &= named || !other;
            late_defs |= !named;
        }
        return fresh;
    }
    u32 scan_file(u32 f, u32 line) {
        first_line.push_back(line);
        if (f >= head_lines.size()) {
            map.push_back({.file = paths[f], .first = line, .orig_line = 1});
        } else {
            if (head_lines[f]) map.push_back({.file = "<command line>", .first = line, .orig_line = 1});
            map.push_back({.file = paths[f], .first = line + head_lines[f], .orig_line = 1});
        }
        const Marks found = std::move(marks[f]);
        Vec<u8> groups;
        int dead = 0;
        for (const Mark& m : found.list) {
            const usize at = begin[f] + m.at;
            const usize last = at + m.size - 1;
            if (dead) {
                if (m.kind <= MarkIfValue) ++dead;
                else if (m.kind == MarkEndif && --dead == 0) groups.pop_back();
                else if (dead == 1 && m.kind == MarkElse && groups.back() == 2) dead = 0, groups.back() = 0;
                if (!dead) dead_text.back().second = last;
                continue;
            }
            if (m.kind == MarkDefine) {
                defines.push_back({at, m.size});
                continue;
            }
            if (m.kind == MarkUndef) {
                guard_known = false, late_defs |= guard_used;
                continue;
            }
            if (m.kind == MarkOdd) {
                odd_directive = true;
                continue;
            }
            StringView rest(text.data() + at, m.size);
            if (m.kind <= MarkIfValue) {
                groups.push_back(m.kind == MarkIfValue ? known_if(f, if_value(rest)) : compiler_guard(rest));
                if ((dead = groups.back() == 2)) dead_text.push_back({last, file_end(f) + 3});
                continue;
            }
            if (m.kind != MarkInclude) {
                if (groups.empty()) continue;
                if (m.kind == MarkEndif) groups.pop_back();
                else if ((dead = groups.back() == 1)) dead_text.push_back({last, file_end(f) + 3});
                continue;
            }
            bool next = rest.starts_with("include_next");
            usize kw = next ? 12 : 7, q = kw;
            if (kw < rest.size() && is_ident_char(rest[kw])) continue;
            while (q < rest.size() && blank_char(rest[q])) ++q;
            if (q >= rest.size()) continue;
            if (rest[q] != '"' && rest[q] != '<') {
                Computed& c = computed.emplace_back(Computed{f, next, {}});
                for (usize i = q; i < rest.size(); ++i) {
                    StringView n = IncludeText::word(rest, i);
                    if (n.empty()) continue;
                    c.names.emplace_back(n);
                    i = usize(n.data() - rest.data()) + n.size();
                }
                if (std::any_of(computed.begin(), computed.end() - 1, [&](const Computed& o) {
                        return o.file == f && o.next == next && o.names == c.names;
                    }))
                    computed.pop_back();
                continue;
            }
            bool angle = rest[q] == '<';
            usize c = rest.find(angle ? '>' : '"', q + 1);
            StringView name = rest.substr(q + 1, c == StringView::npos ? StringView::npos : c - q - 1);
            int dir_at = -1;
            String path;
            i32 target = target_of(f, name, angle, next, c != StringView::npos, &dir_at, &path);
            if (!path.empty() && !ids.contains(key(path, search_of[f]))) {
                auto same = canon_ids.find(files->identity(path));
                if (same != canon_ids.end()) {
                    if (share) other_reads.push_back({line + m.line, id_file[same->second]});
                    continue;
                }
            }
            if (!path.empty()) {
                auto [file, fresh] = file_of(path, dir_at, search_of[f], system[f]);
                if (fresh) pending.push_back({file, 0});
                target = i32(file);
            }
            includes.push_back({line + m.line, target});
        }
        return line + found.lines + 2;
    }
    enum MarkKind : u8 { MarkIf, MarkIfValue, MarkElse, MarkEndif, MarkDefine, MarkInclude, MarkOdd, MarkUndef };
    struct Mark {
        u32 at, size, line;
        MarkKind kind;
    };
    struct Marks {
        Vec<Mark> list;
        u32 lines = 0;
        bool open = false, done = false;
    };
#if FTLC_CUDA
#include "cuda/front/include_plan_members.h"
#endif
    Vec<Marks> marks;
    static bool blank_char(char c) { return c == ' ' || c == '\t' || c == '\f' || c == '\v'; }
    static u32 first_bytes(StringView s) {
        u32 v = 0;
        std::memcpy(&v, s.data(), min<usize>(s.size(), 4));
        return v;
    }
    static Mark define_mark(StringView t, usize at) {
        while (at < t.size() && (t[at] == ' ' || t[at] == '\t')) ++at;
        u32 first = 0;
        if (at + 4 <= t.size()) std::memcpy(&first, t.data() + at, 4);
        else first = first_bytes(t.substr(at));
        return {u32(at), first, 0, MarkDefine};
    }
    static StringView if_value(StringView rest) {
        if (IncludeText::word(rest, 0) != "if") return {};
        usize z = rest.find_first_not_of(" \t", 2);
        StringView c = z == StringView::npos ? StringView() : rest.substr(z);
        const bool known = c.starts_with('0') || c.starts_with("__has_include(\"") || c.starts_with("__has_embed(\"")
            || c.starts_with("defined(__has_");
        return known ? c : StringView();
    }
    static void mark_directives(StringView t, usize from, usize to, bool open, Marks& r, usize quiet = 0) {
        const char *b = t.data(), *e = b + t.size(), *stop = b + to, *counted = b + from;
        usize code = from, eol = 0, star = 0;
        auto star_before = [&](const char* p, const char* le) {
            if (star < usize(p - b)) star = usize(Ftl::find_byte(p, stop, '*') - b);
            return b + star < le;
        };
        const char* h = b + from;
        auto comment_end = [&](const char* z) {
            while ((z = Ftl::find_byte(z, stop, '/')) < stop && z[-1] != '*') ++z;
            StringView comment(h, usize(min(z, stop) - h));
            for (usize d = 0; (d = comment.find("define", d)) != StringView::npos;)
                if (d += 6; usize(h - b) + d >= quiet) r.list.push_back(define_mark(t, usize(h - b) + d));
            r.open = z >= stop;
            h = r.open ? stop : z + 1;
            code = usize(h - b);
        };
        if (open) comment_end(h);
        for (; (h = Ftl::find_byte(h, stop, '#', '%', '/')) < stop; ++h) {
            if (*h == '/') {
                if (h + 1 >= e || (h[1] != '/' && h[1] != '*')) continue;
                if (b + eol <= h) eol = usize(Ftl::find_byte(h, stop, '\n') - b);
                const char* le = h[1] == '/' ? b + eol : nullptr;
                if (!le || star_before(h + 2, le)) {
                    const char* ls = h;
                    while (ls > b + code && ls[-1] != '\n') --ls;
                    StringView ln(ls, usize(b + eol - ls));
                    if (usize end = IncludeText::literal_over(ln, usize(h - ls)); end != StringView::npos) {
                        if (end < ln.size()) h = ls + end, code = usize(h + 1 - b);
                        continue;
                    }
                }
                if (le) {
                    h = le - 1;
                    continue;
                }
                comment_end(h + 3), --h;
                continue;
            }
            if (*h == '%' && (h + 1 == e || h[1] != ':')) continue;
            const char* ls = h;
            for (;;) {
                while (ls > b && blank_char(ls[-1])) --ls;
                if (ls - 2 < b || ls > b + code || ls[-1] != '/' || ls[-2] != '*') break;
                const char* o = ls - 2;
                while (o > b && !(o[-1] == '/' && o[0] == '*')) --o;
                ls = o > b ? o - 1 : b;
            }
            if (ls > b && ls[-1] != '\n') continue;
            const char* k = h + (*h == '#' ? 1 : 2);
            while (k < e && blank_char(*k)) ++k;
            StringView rest(k, usize(Ftl::find_byte(k, e, '\n') - k));
            h = k + rest.size() - 1;
            const usize at = usize(k - b);
            if (rest.empty() || !StringView("iedu/\\").contains(rest[0])) continue;
            if (rest[0] == 'd') {
                if (at >= quiet && rest.starts_with("define")) r.list.push_back(define_mark(t, at + 6));
                continue;
            }
            const MarkKind kind = rest.starts_with("if") ? if_value(rest).empty() ? MarkIf : MarkIfValue
                : rest.starts_with("el") ? MarkElse
                : IncludeText::word(rest, 0) == "endif" ? MarkEndif
                : rest.starts_with("include") ? MarkInclude
                : rest[0] == '/' || rest[0] == '\\' ? MarkOdd
                : IncludeText::word(rest, 0) == "undef" && IncludeText::word(rest, 5) == "__FTLC__" ? MarkUndef : MarkDefine;
            if (kind == MarkDefine) continue;
            if ((kind == MarkElse || kind == MarkEndif) && !r.list.empty() && r.list.back().kind == MarkIf) {
                if (kind == MarkEndif) r.list.pop_back();
                continue;
            }
            if (kind == MarkInclude) r.lines += u32(Ftl::count_byte(counted, k, '\n')), counted = k;
            r.list.push_back({u32(at), u32(rest.size()), r.lines, kind});
        }
        r.lines += u32(Ftl::count_byte(counted, stop, '\n'));
    }
    StringView file_text(usize f) const { return StringView(text).substr(begin[f], file_end(f) - begin[f]); }
    static usize line_outside_comment(StringView t, usize at) {
        auto line_after = [&](usize i) { return usize(Ftl::find_byte(t.data() + i, t.data() + t.size(), '\n') - t.data()) + 1; };
        at = min(line_after(at), t.size());
        const char *b = t.data() + at, *e = b + min<usize>(t.size() - at, 4096);
        for (const char* p = b; (p = Ftl::find_byte(p, e, '/')) + 1 < e && p[1] != '*'; ++p)
            if (p > b && p[-1] == '*') return min(line_after(usize(p - t.data())), t.size());
        return at;
    }
    void mark_files(usize f, usize end) {
        constexpr usize piece = usize{128} << 10;
        struct Piece {
            usize file, from, to;
            Marks m;
        };
        Vec<Piece> pieces;
        u64 bytes = 0;
        for (usize i = f; i < end; ++i)
            if (!marks[i].done) bytes += file_text(i).size();
        const bool threads = bytes >= usize{1} << 20 && Ftl::jobs() > 1;
        for (; f < end; ++f) {
            if (exchange(marks[f].done, true)) continue;
            StringView t = file_text(f);
#if FTLC_CUDA
            if (mark_pieces(t, paths[f], marks[f])) continue;
#endif
            if (!threads) {
                for (usize a = 0; a < t.size();) {
                    usize z = t.size() - a <= piece ? StringView::npos : t.find('\n', a + piece);
                    z = z == StringView::npos ? t.size() : z + 1;
                    mark_directives(t, a, z, exchange(marks[f].open, false), marks[f], quiet(f)), a = z;
                }
                continue;
            }
            usize a = 0;
            do {
                usize z = t.size() - a <= 2 * piece ? t.size() : line_outside_comment(t, a + piece);
                pieces.push_back({f, a, z, {}}), a = z;
            } while (a < t.size());
        }
        auto run = [&](u32 k) {
            Piece& p = pieces[k];
            mark_directives(file_text(p.file), p.from, p.to, false, p.m, quiet(p.file));
        };
        if (threads) Ftl::parallel_for(Ftl::iota_order(pieces.size()), bytes / 64 * Ftl::work_ns, run);
        for (const Piece& p : pieces)
            if (p.from) marks[p.file].lines += u32(p.m.list.size());
        for (Piece& p : pieces) {
            Marks& r = marks[p.file];
            if (r.open) p.m = {}, mark_directives(file_text(p.file), p.from, p.to, true, p.m, quiet(p.file));
            if (p.from == 0) {
                const usize more = exchange(r.lines, 0u);
                r = std::move(p.m);
                if (more) r.list.reserve(r.list.size() + more);
            } else {
                for (Mark m : p.m.list) m.line += r.lines, r.list.push_back(m);
                r.lines += p.m.lines, r.open = p.m.open;
            }
            r.done = true;
        }
    }
    struct Pending {
        u32 file;
        usize size;
    };
    Vec<Pending> pending;
    void prefetch(u32 f, u32 end) {
        if (files->dirs.size() >= 2) [[unlikely]]
            prefetch_lines(f, end);
    }
    [[gnu::noinline]] void prefetch_lines(u32 f, u32 end) {
        if (Ftl::jobs() < 2 || Ftl::Track::on() || searches.size() > 1) return;
        usize lines = 0;
        for (u32 i = f; i < end; ++i)
            for (const Mark& m : marks[i].list) lines += m.kind == MarkInclude;
        if (lines * files->dirs.size() < 512) return;
        Vec<IncludeFiles::Probe> probes;
        Vec<u32> chains;
        for (u32 i = f; i < end; ++i) {
            String d = dir(i);
            for (const Mark& m : marks[i].list) {
                if (m.kind != MarkInclude) continue;
                StringView rest(text.data() + begin[i] + m.at, m.size);
                bool next = rest.starts_with("include_next");
                usize q = next ? 12 : 7;
                while (q < rest.size() && blank_char(rest[q])) ++q;
                if (q >= rest.size() || (rest[q] != '"' && rest[q] != '<')) continue;
                usize c = rest.find(rest[q] == '<' ? '>' : '"', q + 1);
                if (c != StringView::npos)
                    files->chain(probes, chains, rest.substr(q + 1, c - q - 1), rest[q] == '<', d, next_from(i, next));
            }
        }
        files->prefetch(probes, chains);
    }
    void read_pending() {
        if (pending.empty()) return;
        usize n = pending.size(), base = text.size(), total = 0;
        u64 work = 0;
        constexpr usize large = usize{1} << 20;
        Vec<u32> small;
        Vec<usize> at(n), got(n);
        Vec<String> seen(Ftl::Track::on() ? n : 0);
        for (usize k = 0; k < n; ++k) {
            pending[k].size = included_text_filter ? 0 : files->size_of(paths[pending[k].file]);
            at[k] = base + total, total += pending[k].size + 3;
            if (pending[k].size < large) small.push_back(u32(k)), work += 8000 + pending[k].size / 2;
        }
        room(total);
        text.resize_and_overwrite(base + total, [](char*, usize m) { return m; });
        marks.resize(paths.size());
        auto load = [&](u32 k) {
            const auto [f, size] = pending[k];
            char* to = text.data() + at[k];
#if FTLC_CUDA
            const Ftl::Own::File* own = size ? Ftl::Own::file(paths[f]) : nullptr;
            if (own) std::memcpy(to, own->text, size);
            else {
                String stamp;
                if (!size || !read_whole(paths[f].c_str(), to, size, stamp)) return;
                if (Ftl::Cuda::on()) Ftl::Cuda::note_names(StringView(to, size));
                if (!seen.empty()) seen[k] = Ftl::Track::read_value(StringView(to, size), stamp);
            }
#else
            String stamp;
            if (!size || !read_whole(paths[f].c_str(), to, size, stamp)) return;
            if (!seen.empty()) seen[k] = Ftl::Track::read_value(StringView(to, size), stamp);
#endif
            if (size >= large && to[0] == '#' && to[1] == '!') return;
            got[k] = size;
            if (usize bom = bom_size(to, size)) std::memmove(to, to + bom, got[k] -= bom);
#if FTLC_CUDA
            if (size < large && !own) {
                mark_directives(StringView(to, got[k]), 0, got[k], false, marks[f]);
                marks[f].done = true;
            }
#else
            if (size < large) mark_directives(StringView(to, got[k]), 0, got[k], false, marks[f]), marks[f].done = true;
#endif
            static constexpr char tail[3] = {'\n', '#', '\n'};
            std::memcpy(to + got[k], tail, sizeof tail);
        };
        for (u32 k = 0; k < n; ++k)
            if (pending[k].size >= large) load(k);
        if (small.size() >= 8 && work >= 2000000) Ftl::parallel_for(small, work, load);
        else
            for (u32 k : small) load(k);
        for (usize k = 0; k < seen.size(); ++k)
#if FTLC_CUDA
            if (got[k] && !seen[k].empty())
                Ftl::Track::add(Ftl::Track::Read, paths[pending[k].file], std::move(seen[k]));
#else
            if (got[k]) Ftl::Track::add(Ftl::Track::Read, paths[pending[k].file], std::move(seen[k]));
#endif
        auto whole = [&](usize k) { return got[k] && got[k] == pending[k].size && text[at[k] + got[k] - 1] == '\n'; };
        usize k = 0;
        for (; k < n && whole(k); ++k) begin.push_back(at[k]), eol_added.push_back(false);
        if (k < n) {
            String tail = text.substr(at[k]);
            usize from = at[k];
            text.resize(from);
            for (; k < n; ++k) {
                String owned;
                if (got[k] && marks[pending[k].file].done && tail[at[k] - from + got[k] - 1] != '\n') ++marks[pending[k].file].lines;
                add(got[k] ? StringView(tail).substr(at[k] - from, got[k]) : read_included(paths[pending[k].file].c_str(), owned), {});
            }
        }
        pending.clear();
    }
    bool scan() {
        bool ok = true;
        String builtins;
        resolver = this, has_include = &has_include_in, late = &late_in, find = &find_in, read_guard = &read_guard_in;
        u32 line = 1;
        for (u32 f = 0; f < paths.size() || (!computed.empty() && read_computed(ok, builtins));) {
            marks.resize(paths.size());
            auto end = u32(paths.size());
            mark_files(f, end);
            prefetch(f, end);
            for (; f < end; ++f) line = scan_file(f, line);
            read_pending();
        }
        next_line = line;
        if (!builtins.empty()) {
            own_file("<command line>", 0);
            first_line.push_back(next_line);
            map.push_back({.file = "<command line>", .first = next_line, .orig_line = 1});
            add(builtins, {});
            for (usize b = begin.back(); text[b] != '\n'; b = text.find('\n', b) + 1) includes.push_back({next_line++, Builtin});
            next_line += 2;
        }
        first_line.push_back(next_line);
        for (usize f = 1; f < first_line.size(); ++f)
            end_lines.push_back(first_line[f] - 2), end_lines.push_back(first_line[f] - 1);
        return ok && (guard_known || !guard_used);
    }
};

}
