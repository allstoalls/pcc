// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include "driver/include_report.cpp"
#include "front/libimage.h"
#include "support/parallel.h"
#include "support/scan.h"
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

String read_file(const char* path) {
    bool std_in = path[0] == '-' && !path[1];
    int fd = std_in ? 0 : open(path, O_RDONLY);
    if (fd < 0) Ftl::fatal("cannot open '%s': %s", path, std::strerror(errno));
    struct stat st;
    bool stat_ok = fstat(fd, &st) == 0;
    if (!std_in && stat_ok && S_ISDIR(st.st_mode)) Ftl::fatal("'%s' is a directory", path);
    String s;
    long start = std_in ? lseek(fd, 0, SEEK_CUR) : 0;
    long size = stat_ok && S_ISREG(st.st_mode) && start >= 0 ? st.st_size - start : -1;
    usize n = 0;
    if (size > 0) {
        usize want = usize(size);
        s.reserve(want);
        Ftl::prefault(s.data(), want);
        s.resize_and_overwrite(want, [](char*, usize m) { return m; });
        constexpr usize block = usize{1} << 20;
        if (!std_in && want >= 4 * block && Ftl::jobs() > 1) {
            usize nb = (want + block - 1) / block;
            Vec<u32> order = Ftl::iota_order(nb);
            Atomic<bool> short_read{false};
            Ftl::parallel_for(order, want / 8 * Ftl::work_ns, [&](u32 k) {
                usize o = usize{k} * block, e = min(want, o + block);
                for (long r; o < e && (r = pread(fd, s.data() + o, e - o, static_cast<off_t>(o))) > 0;)
                    o += usize(r);
                if (o < e) short_read = true;
            });
            if (!short_read) n = want;
            lseek(fd, static_cast<off_t>(n), SEEK_SET);
        }
        for (long k; n < s.size() && (k = read_or_fail(fd, s.data() + n, s.size() - n, path)) > 0;) n += usize(k);
        s.resize(n);
    }
    if (size <= 0 || s.size() < usize(size)) read_rest(fd, s, size, path);
    if (!std_in) close(fd);
    if (std_in) Ftl::Track::uncacheable("the input is standard input");
    else Ftl::Track::read(path, s);
    return s;
}

usize bom_size(const char* p, usize n) {
    return n >= 3 && u8(p[0]) == 0xEF && u8(p[1]) == 0xBB && u8(p[2]) == 0xBF
        ? 3
        : 0;
}

String read_source(const char* path) {
    String s = read_file(path);
    if (usize b = bom_size(s.data(), s.size())) s.erase(0, b);
    if (s.size() >= 2 && s[0] == '#' && s[1] == '!')
        for (usize i = 0; i < s.size() && s[i] != '\n'; ++i) s[i] = ' ';
    return s;
}

StringView read_included_file(const char* path, String& owned) {
    if (int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC); fd >= 0) {
        struct stat st;
        bool known = fstat(fd, &st) == 0;
        if (known && !S_ISREG(st.st_mode) && !S_ISCHR(st.st_mode)) {
            close(fd);
            Ftl::fatal("cannot include '%s': not a regular file", path);
        }
        if (known && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size < (1 << 20)) {
            usize want = usize(st.st_size), n = 0;
            char* buf = static_cast<char*>(Ftl::arena().alloc(want, 1));
            for (long k; n < want && (k = read(fd, buf + n, want - n)) > 0;) n += usize(k);
            close(fd);
            if (n == want) {
                Ftl::Track::read(path, StringView(buf, n));
                usize b = bom_size(buf, n);
                return StringView(buf + b, n - b);
            }
        } else {
            close(fd);
        }
    }
    owned = read_source(path);
    return owned;
}

String (*included_text_filter)(StringView) = nullptr;
StringView read_included(const char* path, String& owned) {
    StringView s = read_included_file(path, owned);
    if (included_text_filter) owned = included_text_filter(s), s = owned;
    return s;
}

String canonical_path(const String& path) {
    String s = Ftl::real_path(path.c_str());
    if (s.empty()) {
        Ftl::Track::canon(path, "-");
        return path;
    }
    Ftl::Track::canon(path, s);
    return s;
}

String file_id(const String& path) {
    Ftl::Track::probe(path);
    struct stat st;
    if (stat(path.c_str(), &st) != 0 || S_ISDIR(st.st_mode)) return "";
    return std::to_string(st.st_dev) + ':' + std::to_string(st.st_ino);
}
bool file_exists(const String& path) { return !file_id(path).empty(); }

struct IncludeFiles {
    Vec<String> dirs;
    usize quote_dirs = 0;
    UnorderedMap<String, String> exists_cache{};
    UnorderedMap<String, String> canon_cache{};
    String resolve_include(StringView name, bool angle, const String& dir, int from = -1, int* at = nullptr) {
        String n(name);
        if (at) *at = -1;
        if (n.empty()) return "";
        if (n[0] == '/') return exists(n) ? n : "";
        if (!angle && from < 0)
            if (String path = dir + n; exists(path)) return path;
        for (usize k = max(usize(max(from, 0)), angle ? quote_dirs : 0); k < dirs.size(); ++k)
            if (String path = dirs[k] + "/" + n; exists(path)) {
                if (at) *at = int(k);
                return path;
            }
        return "";
    }
    const String& id_of(const String& p) {
        auto [it, fresh] = exists_cache.try_emplace(p);
        if (fresh) it->second = file_id(p);
        return it->second;
    }
    bool exists(const String& p) { return !id_of(p).empty(); }
    String identity(const String& p) {
        if (Ftl::Track::on()) return canonical(p);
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
            it->second = n.starts_with("__has_") || n.starts_with("__STDC") || Ftl::find_header_int(n)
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
    static String read_guard_in(void* self, u32 f, bool* plain, bool* closing_rest) {
        auto* p = static_cast<IncludePlan*>(self);
        usize n = p->begin.size();
        StringView t = f < n ? p->text_moved.substr(p->begin[f], (f + 1 < n ? p->begin[f + 1] : p->text_moved.size()) - p->begin[f] - 3 - p->eol_added[f])
                             : p->late_files[f - n].first;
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
        if (text.capacity() < text.size() + a.size() + b.size() + 4)
            text.reserve(max(text.size() * 2, text.size() + (a.size() + b.size()) * 9 / 8 + 65536));
        text += a, text += b;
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
    bool build(const String& input, StringView predefs, StringView main) {
        file_of(input, -1);
        add(predefs, main);
        head_lines.push_back(u32(std::ranges::count(predefs, '\n')));
        return scan();
    }
    bool build_units(const Vec<String>& targets, const Vec<Ftl::ProgramFiles::UnitFiles>& us,
                     const Vec<Pair<StringView, StringView>>& roots, const Vec<u32>& unit_search) {
        std::tie(files->dirs, files->quote_dirs) = searches[0];
        for (const String& t : targets) own_file("<command line>", 0), add(t, {}), head_lines.push_back(0);
        for (usize k = 0; k < us.size(); ++k) {
            if (!us[k].home.empty()) homes[u32(paths.size())] = us[k].home;
            own_file(us[k].base, unit_search[k]), add(roots[k].first, roots[k].second);
            head_lines.push_back(u32(std::ranges::count(roots[k].first, '\n')));
        }
        units = us;
        bool named = scan();
        for (UnitFiles& u : units) u.main_line = first_line[u.root] + head_lines[u.root];
        if (share && !late_defs) blank_dead_groups();
        return named;
    }
    u8 known_if(u32 f, StringView rest) {
        usize z = rest.find_first_not_of(" \t", 2);
        StringView c = z == StringView::npos ? StringView() : rest.substr(z);
        if (!c.starts_with('0') && !c.starts_with("__has_") && !c.starts_with("defined(__has_")) return 0;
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
            for (usize a = begin[f]; a < to; ++line) {
                const char *t = text.data(), *s = Ftl::find_byte(t + a, t + to, '\n', '*');
                bool star = s < t + to && *s == '*';
                usize z = usize((star ? Ftl::find_byte(s, t + to, '\n') : s) - t);
                StringView ln(t + a, z - a);
                StringView d = comment ? StringView{} : IncludeText::directive_of(ln);
                bool cond = d.starts_with("if") || d.starts_with("el") || d.starts_with("endif");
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
    bool read_computed(bool& ok, String& builtins) {
        ok = true, builtins.clear();
        bool fresh = false;
        for (const Computed& c : computed) {
            Vec<String> names = c.names;
            bool other = false, named = false;
            for (usize k = 0; k < names.size(); ++k)
                for (usize at = text.find(names[k]); at != String::npos; at = text.find(names[k], at + 1)) {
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
                    fresh = true;
                }
            ok &= named || !other;
            late_defs |= !named;
        }
        return fresh;
    }
    bool scan() {
        bool ok = true;
        String builtins;
        resolver = this, has_include = &has_include_in, late = &late_in, find = &find_in, read_guard = &read_guard_in;
        u32 line = 1;
        auto blank = [](char c) { return c == ' ' || c == '\t' || c == '\f' || c == '\v'; };
        auto at = [&](const char* p) { return usize(p - text.data()); };
        Vec<u8> groups;
        for (u32 f = 0; f < paths.size() || (!computed.empty() && read_computed(ok, builtins)); ++f) {
            first_line.push_back(line);
            if (f >= head_lines.size()) {
                map.push_back({.file = paths[f], .first = line, .orig_line = 1});
            } else {
                if (head_lines[f]) map.push_back({.file = "<command line>", .first = line, .orig_line = 1});
                map.push_back({.file = paths[f], .first = line + head_lines[f], .orig_line = 1});
            }
            const char* b = text.data() + begin[f];
            const char* e = text.data() + (f + 1 < begin.size() ? begin[f + 1] : text.size());
            const char* counted = b;
            int dead = 0;
            usize code = 0;
            usize eol = 0;
            groups.clear();
            for (const char* h = b; (h = Ftl::find_byte(h, e, '#', '%', '/')) < e; ++h) {
                if (*h == '/') {
                    if (h + 1 >= e || (h[1] != '/' && h[1] != '*')) continue;
                    const char* le = h[1] == '/' ? Ftl::find_byte(h, e, '\n') : nullptr;
                    if (!le || Ftl::find_byte(h + 2, le, '*') < le) {
                        const char* ls = h;
                        while (ls > b + code && ls[-1] != '\n') --ls;
                        if (b + eol <= h) eol = usize(Ftl::find_byte(h, e, '\n') - b);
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
                    const char* z = h + 3;
                    while ((z = Ftl::find_byte(z, e, '/')) < e && z[-1] != '*') ++z;
                    h = z == e ? e - 1 : z;
                    code = usize(h + 1 - b);
                    continue;
                }
                if (*h == '%' && (h + 1 == e || h[1] != ':')) continue;
                const char* ls = h;
                for (;;) {
                    while (ls > b && blank(ls[-1])) --ls;
                    if (ls - 2 < b || ls[-1] != '/' || ls[-2] != '*') break;
                    const char* o = ls - 2;
                    while (o > b && !(o[-1] == '/' && o[0] == '*')) --o;
                    ls = o > b ? o - 1 : b;
                }
                if (ls > b && ls[-1] != '\n') continue;
                const char* k = h + (*h == '#' ? 1 : 2);
                while (k < e && blank(*k)) ++k;
                StringView rest(k, usize(Ftl::find_byte(k, e, '\n') - k));
                h = rest.data() + rest.size() - 1;
                StringView w = IncludeText::word(rest, 0);
                if (dead) {
                    if (w.starts_with("if")) ++dead;
                    else if (w == "endif" && --dead == 0) groups.pop_back();
                    else if (dead == 1 && w.starts_with("el") && groups.back() == 2) dead = 0, groups.back() = 0;
                    if (!dead) dead_text.back().second = at(h);
                    continue;
                }
                if (w.starts_with("if")) {
                    groups.push_back(w == "if" ? known_if(f, rest) : 0);
                    if ((dead = groups.back() == 2)) dead_text.push_back({at(h), at(e)});
                    continue;
                }
                if (!groups.empty() && (w == "endif" || w.starts_with("el"))) {
                    if (w == "endif") groups.pop_back();
                    else if ((dead = groups.back() == 1)) dead_text.push_back({at(h), at(e)});
                    continue;
                }
                if (!rest.starts_with("include")) continue;
                bool next = rest.starts_with("include_next");
                usize kw = next ? 12 : 7, q = kw;
                if (kw < rest.size() && is_ident_char(rest[kw])) continue;
                while (q < rest.size() && blank(rest[q])) ++q;
                if (q >= rest.size()) continue;
                if (rest[q] != '"' && rest[q] != '<') {
                    Computed& c = computed.emplace_back(Computed{f, next, {}});
                    for (usize w = q; w < rest.size(); ++w) {
                        StringView n = IncludeText::word(rest, w);
                        if (n.empty()) continue;
                        c.names.emplace_back(n);
                        w = usize(n.data() - rest.data()) + n.size();
                    }
                    continue;
                }
                StringView skipped(counted, usize(rest.data() - counted));
                line += u32(Ftl::count_byte(skipped.data(), skipped.data() + skipped.size(), '\n'));
                counted += skipped.size();
                bool angle = rest[q] == '<';
                usize c = rest.find(angle ? '>' : '"', q + 1);
                StringView name = rest.substr(q + 1, c == StringView::npos ? StringView::npos : c - q - 1);
                int dir_at = -1;
                String found;
                i32 target = target_of(f, name, angle, next, c != StringView::npos, &dir_at, &found);
                if (!found.empty() && !ids.contains(key(found, search_of[f])) && canon_ids.contains(files->identity(found))) {
                    if (share) other_reads.push_back({line, id_file[canon_ids.find(files->identity(found))->second]});
                    continue;
                }
                if (!found.empty()) {
                    auto [file, fresh] = file_of(found, dir_at, search_of[f], system[f]);
                    if (fresh) {
                        String owned;
                        StringView body = read_included(found.c_str(), owned);
                        usize off_b = usize(b - text.data()), off_e = usize(e - text.data()),
                              off_h = usize(h - text.data()), off_c = usize(counted - text.data());
                        add(body, {});
                        b = text.data() + off_b, e = text.data() + off_e, h = text.data() + off_h;
                        counted = text.data() + off_c;
                    }
                    target = i32(file);
                }
                includes.push_back({line, target});
            }
            line += u32(Ftl::count_byte(counted, e, '\n'));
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
        return ok;
    }
};

}
