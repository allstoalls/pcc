// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/load.h"
#include "plugin/plugin.h"
#include "front/parser_impl.h"

#include "support/track.h"

#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstring>

namespace Ftl {
Vec<String> load_deps;
Vec<String> load_dirs;
Vec<Vec<String>> load_unit_dirs;

bool is_c_cxx_keyword(StringView s) {
    static constexpr StringView c23_cxx23_keywords[] = {
        "_Alignas",       "_Alignof",      "_Atomic",       "_BitInt",   "_Bool",            "_Complex",
        "_Decimal128",    "_Decimal32",    "_Decimal64",    "_Generic",  "_Imaginary",       "_Noreturn",
        "_Static_assert", "_Thread_local", "alignas",       "alignof",   "and",              "and_eq",
        "asm",            "auto",          "bitand",        "bitor",     "bool",             "break",
        "case",           "catch",         "char",          "char16_t",  "char32_t",         "char8_t",
        "class",          "co_await",      "co_return",     "co_yield",  "compl",            "concept",
        "const",          "const_cast",    "consteval",     "constexpr", "constinit",        "continue",
        "decltype",       "default",       "delete",        "do",        "double",           "dynamic_cast",
        "else",           "enum",          "explicit",      "export",    "extern",           "false",
        "float",          "for",           "friend",        "goto",      "if",               "inline",
        "int",            "long",          "mutable",       "namespace", "new",              "noexcept",
        "not",            "not_eq",        "nullptr",       "operator",  "or",               "or_eq",
        "private",        "protected",     "public",        "register",  "reinterpret_cast", "requires",
        "restrict",       "return",        "short",         "signed",    "sizeof",           "static",
        "static_assert",  "static_cast",   "struct",        "switch",    "template",         "this",
        "thread_local",   "throw",         "true",          "try",       "typedef",          "typeid",
        "typename",       "typeof",        "typeof_unqual", "union",     "unsigned",         "using",
        "virtual",        "void",          "volatile",      "wchar_t",   "while",            "xor",
        "xor_eq"
    };
    static_assert(std::ranges::is_sorted(c23_cxx23_keywords));
    return std::ranges::binary_search(c23_cxx23_keywords, s);
}

String Plugin::project(StringView name) {
    String r;
    bool gap = false;
    for (char ch : name) {
        char c = ch >= 'A' && ch <= 'Z' ? char(ch - 'A' + 'a') : ch;
        bool ok = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
        if (!ok) {
            gap = true;
            continue;
        }
        if (gap && !r.empty()) r += '_';
        gap = false;
        r += c;
    }
    while (!r.empty() && r.back() == '_') r.pop_back();
    usize lead = 0;
    while (lead < r.size() && r[lead] == '_') ++lead;
    r.erase(0, lead);
    if (r.empty()) return r;
    if (r[0] >= '0' && r[0] <= '9') r.insert(r.begin(), '_');
    if (is_c_cxx_keyword(r)) r += '_';
    return r;
}

namespace {
bool plain_identifier(StringView s) {
    if (s.empty() || (s[0] >= '0' && s[0] <= '9')) return false;
    for (char c : s)
        if (!is_ident_char(c)) return false;
    return !is_c_cxx_keyword(s);
}
}

String Plugin::field_name(StringView key) { return plain_identifier(key) ? String(key) : project(key); }

usize Plugin::bind_field(const Vec<StringView>& fields, StringView key) {
    for (usize i = 0; i < fields.size(); ++i)
        if (!fields[i].empty() && fields[i] == key) return i;
    String p = project(key);
    if (p.empty()) return ~usize{1};
    for (usize i = 0; i < fields.size(); ++i)
        if (!fields[i].empty() && fields[i] == p) return i;
    return ~usize{0};
}

StringView Plugin::trim(StringView s) {
    while (!s.empty() && (s.front() == ' ' || s.front() == '\t')) s.remove_prefix(1);
    while (!s.empty() && (s.back() == ' ' || s.back() == '\t')) s.remove_suffix(1);
    return s;
}

namespace {
const char* float_text(StringView text, char (&buf)[64], String& big) {
    if (!text.empty() && text[0] == '+') text.remove_prefix(1);
    if (text.size() < sizeof buf && !std::memchr(text.data(), '_', text.size())) {
        std::memcpy(buf, text.data(), text.size());
        buf[text.size()] = 0;
        return buf;
    }
    for (char c : text)
        if (c != '_') big += c;
    return big.c_str();
}
bool float_in_range(StringView text, bool is_inf, bool is_zero) {
    if (!is_inf && !is_zero) return true;
    if (text.find('n') != StringView::npos) return true;
    if (is_inf) return false;
    for (char c : text) {
        if (c == 'e' || c == 'E') break;
        if (c >= '1' && c <= '9') return false;
    }
    return true;
}
template <typename F>
bool parse_floating(StringView text, F* out) {
    char buf[64];
    String big;
    const char* t = float_text(text, buf, big);
    F v;
    if constexpr (sizeof(F) == 4) v = std::strtof(t, nullptr);
    else v = std::strtod(t, nullptr);
    *out = v;
    return float_in_range(text, v - v != 0, v == 0);
}
}

bool Plugin::parse_double(StringView text, f64* out) { return parse_floating(text, out); }
bool Plugin::parse_float(StringView text, f32* out) { return parse_floating(text, out); }

int Plugin::parse_number(StringView v, bool* neg, u64* mag, bool* is_float) {
    NumberRules rules;
    rules.plus = true;
    Number n = scan_number(v, rules);
    *neg = n.neg;
    *is_float = n.is_float;
    if (n.error != NumberError::None || n.len != v.size()) return 0;
    if (n.is_float) return 1;
    if (n.over || (n.neg && n.mag > 0x8000000000000000ULL)) return 2;
    *mag = n.mag;
    return 1;
}

namespace {

struct LoadFile {
    String path;
    String bytes;
};

bool load_file_exists(const String& p) {
#if FTLC_CUDA
    Track::other_inputs = true;
#endif
    Track::probe(p);
    struct stat st;
    return ::stat(p.c_str(), &st) == 0 || (errno != ENOENT && errno != ENOTDIR);
}

constexpr usize load_max_bytes = usize{1} << 31;

const char* load_errno(int e) {
    if (e == ELOOP) return "too many levels of symbolic links";
    if (e == EACCES) return "permission denied";
    if (e == ENOENT) return "no such file";
    return std::strerror(e);
}
const char* read_load_file(const String& path, String& out) {
    constexpr const char* too_large = "it is too large to load (2 GiB at most)";
    struct stat st;
    const char* why = nullptr;
    int fd = -1;
    if (::stat(path.c_str(), &st) != 0) why = load_errno(errno);
    else if (S_ISREG(st.st_mode) && (fd = ::open(path.c_str(), O_RDONLY | O_NONBLOCK | O_CLOEXEC)) < 0)
        why = load_errno(errno);
    else if (fd >= 0 && ::fstat(fd, &st) != 0) why = load_errno(errno);
    if (why) return why;
    String stamp = Track::read_stamp(st);
    if (S_ISDIR(st.st_mode)) why = "it is a directory";
    else if (S_ISFIFO(st.st_mode)) why = "it is a FIFO (named pipe), not a regular file";
    else if (S_ISSOCK(st.st_mode)) why = "it is a socket, not a regular file";
    else if (S_ISCHR(st.st_mode) || S_ISBLK(st.st_mode)) why = "it is a device, not a regular file";
    else if (!S_ISREG(st.st_mode)) why = "it is not a regular file";
    else if (u64(st.st_size) > load_max_bytes) why = too_large;
    usize n = 0;
    if (!why) {
        out.resize(usize(st.st_size) + 1);
        for (;;) {
            if (n == out.size()) {
                if (n > load_max_bytes) {
                    why = too_large;
                    break;
                }
                out.resize(min(n * 2, load_max_bytes + 1));
            }
            ssize_t k = ::read(fd, out.data() + n, out.size() - n);
            if (k < 0 && errno == EINTR) continue;
            if (k < 0) why = load_errno(errno);
            if (k <= 0) break;
            n += usize(k);
        }
    }
    if (fd >= 0) ::close(fd);
    out.resize(why ? 0 : n);
    if (!why) Track::read(path, out, stamp);
    return why;
}

}

bool is_load_pattern(StringView p) { return p.find_first_of("*?") != StringView::npos; }

bool component_matches(StringView pat, StringView name) {
    usize p = 0, n = 0, star = StringView::npos, mark = 0;
    while (n < name.size()) {
        if (p < pat.size() && pat[p] == '?') {
            ++p, ++n;
            while (n < name.size() && (u8(name[n]) & 0xc0) == 0x80) ++n;
        } else if (p < pat.size() && pat[p] == '*') {
            star = p++;
            mark = n;
        } else if (p < pat.size() && pat[p] == name[n]) {
            ++p, ++n;
        } else if (star != StringView::npos) {
            p = star + 1;
            n = ++mark;
        } else {
            return false;
        }
    }
    while (p < pat.size() && pat[p] == '*') ++p;
    return p == pat.size();
}

void glob_files(const String& dir, const Vec<String>& comps, usize ci, Vec<String>& out, Vec<String>& dirs) {
    const String& c = comps[ci];
    bool last = ci + 1 == comps.size();
    if (c == "**") {
        if (last) return;
        glob_files(dir, comps, ci + 1, out, dirs);
    } else if (!is_load_pattern(c)) {
        String p = dir + c;
        struct stat st;
        Track::probe(p);
        if (last) {
            if (::stat(p.c_str(), &st) == 0 && S_ISREG(st.st_mode)) out.push_back(p);
        } else if (::stat(p.c_str(), &st) == 0 && S_ISDIR(st.st_mode)) {
            glob_files(p + "/", comps, ci + 1, out, dirs);
        }
        return;
    }
    String opened = dir.empty() ? String(".") : dir;
#if FTLC_CUDA
    Track::other_inputs = true;
#endif
    Track::dir(opened);
    DIR* d = ::opendir(opened.c_str());
    if (!d) return;
    dirs.push_back(dir.empty() ? String(".") : dir.substr(0, dir.size() - 1));
    Vec<String> names;
    while (struct dirent* e = ::readdir(d)) names.push_back(e->d_name);
    ::closedir(d);
    sort(names);
    for (const String& name : names) {
        if (name == "." || name == "..") continue;
        if (name[0] == '.' && (c == "**" || c[0] != '.')) continue;
        String p = dir + name;
        struct stat st;
        if (::lstat(p.c_str(), &st) != 0) continue;
        bool is_dir = S_ISDIR(st.st_mode);
        if (c == "**") {
            if (is_dir) glob_files(p + "/", comps, ci, out, dirs);
            continue;
        }
        if (!component_matches(c, name)) continue;
        if (last) {
            if (S_ISLNK(st.st_mode)) Track::probe(p);
            if (S_ISLNK(st.st_mode) && ::stat(p.c_str(), &st) != 0) continue;
            if (S_ISREG(st.st_mode)) out.push_back(p);
        } else if (is_dir) {
            glob_files(p + "/", comps, ci + 1, out, dirs);
        }
    }
}

Vec<String> glob_pattern(const String& base, StringView pattern, Vec<String>& dirs) {
    Vec<String> comps;
    usize i = 0;
    while (i <= pattern.size()) {
        usize sl = pattern.find('/', i);
        if (sl == StringView::npos) sl = pattern.size();
        if (sl > i) comps.push_back(String(pattern.substr(i, sl - i)));
        i = sl + 1;
    }
    Vec<String> out;
    if (!comps.empty()) glob_files(!pattern.empty() && pattern[0] == '/' ? String("/") : base, comps, 0, out, dirs);
    sort_unique(out);
    return out;
}

namespace {

using Plugin::DK;
using Plugin::field_name;
using Plugin::parse_double;
using Plugin::parse_float;
using Plugin::parse_number;
using Plugin::project;
using Plugin::trim;
using Plugin::DNode;
using Plugin::Doc;
using Plugin::utf8_invalid;
const char* dk_name(DK k) {
    switch (k) {
        case DK::Null: return "null";
        case DK::Bool: return "a boolean";
        case DK::Int:
        case DK::UInt: return "an integer";
        case DK::Float: return "a number";
        case DK::Str:
        case DK::Raw: return "a string";
        case DK::Arr: return "an array";
        case DK::Obj: return "an object";
    }
    return "a value";
}

struct LoadState {
    UnorderedMap<String, LoadFile*> files;
    UnorderedMap<String, Type*> auto_types;
    UnorderedMap<String, Var*> shared;
    Var* blob = nullptr;
    Vec<u64> blob_index;
    usize blob_count = 0;
    u32 struct_n = 0, hidden_n = 0;
    bool tu_ends_ready = false;
    Vec<usize> tu_ends;
    Vec<Pair<u32, i64>> c_enums;
};

struct Loader {
    Parser& parser;
    LoadState& state;
    LoadFile* file = nullptr;
    SrcLoc at;
    String root;
    struct Seg {
        u32 sym;
        i64 index;
        u32 col_a = 0, col_n = 0;
    };
    Vec<Seg> path;
    Doc doc;
    Vec<DNode>& nodes = doc.nodes;
    Vec<u32>& kids = doc.kids;
    bool lax = false, c_enums_ready = false;
    u32 span_len = 0;
    Vec<const Field*> inits_ok;
    Plugin::Diags diags;

    Loader(Parser& p, LoadState& s, SrcLoc a, String r, LoadFile* f = nullptr, bool lx = false)
        : parser(p), state(s), file(f), at(a), root(std::move(r)), lax(lx) {
        if (f) doc.bytes = f->bytes;
    }
    void load(const Plugin::Plugin& fmt) {
        fmt.load(hook_in(fmt, diags), doc);
        if (!doc.err_deferred) report_error(diags);
        report_warnings(fmt);
    }
    void report_warnings(const Plugin::Plugin& fmt) const {
        if (!Plugin::warnings_on(&fmt)) return;
        Diagnostic g;
        bool have = false;
        for (const Plugin::Message& m : diags.messages) {
            if (m.severity == Plugin::Severity::Error) continue;
            if (m.severity == Plugin::Severity::Note && have) {
                g.notes.push_back({DiagNote::Plain, file_loc(m.at), m.text, {}});
                continue;
            }
            if (have) diag_report(std::move(g));
            g = Diagnostic{};
            g.loc = file_loc(m.at);
            g.message = m.text;
            g.flag = Plugin::warning_flag(&fmt);
            g.severity = DiagSeverity::Warning;
            g.notes.push_back({DiagNote::LoadedHere, at, "loaded here", {}});
            have = true;
        }
        if (have) diag_report(std::move(g));
    }
    void report_error(const Plugin::Diags& d) {
        const Vec<Plugin::Message>& ms = d.messages;
        for (usize i = 0; i < ms.size(); ++i) {
            if (ms[i].severity != Plugin::Severity::Error) continue;
            if (!diag_quiet())
                for (usize k = i + 1; k < ms.size() && ms[k].severity == Plugin::Severity::Note; ++k)
                    diag_note_at(file_loc(ms[k].at), "{}", ms[k].text);
            if (ms[i].at == Plugin::at_call) type_fail(ms[i].text);
            span_len = ms[i].len;
            fail(ms[i].at, "%s", ms[i].text.c_str());
        }
    }
    bool cxx() const { return parser.cxx(); }

    String path_text() const {
        String r = root;
        for (const Seg& s : path) {
            if (s.sym) r += "." + String(interner().name(s.sym));
            else r += "[" + std::to_string(s.index) + "]";
        }
        return r;
    }
    String column_note() const {
        for (usize k = path.size(); k-- > 0;)
            if (path[k].col_n || (path[k].sym && path[k].col_a == ~0u)) {
                if (path[k].col_a == ~0u) return "";
                return " (" + String(doc.label_word) + " '" + String(doc.str(nodes[path[k].col_a])) + "')";
            }
        return "";
    }
    [[noreturn]] __attribute__((format(printf, 3, 4))) void fail(u32 off, const char* fmt, ...) const {
        va_list ap;
        va_start(ap, fmt);
        String buf = vformat(fmt, ap);
        va_end(ap);
        String msg = path.empty() && root.empty() ? buf : "in " + path_text() + column_note() + ": " + buf;
        fail_at(off, msg);
    }
    [[noreturn]] void fail_at(u32 off, const String& msg) const {
        SrcLoc loc = file_loc(off);
        if (!diag_quiet()) {
            u32 len = span_len;
            for (usize k = 0; !len && k < nodes.size(); ++k)
                if (nodes[k].pos == off && (nodes[k].k == DK::Int || nodes[k].k == DK::UInt || nodes[k].k == DK::Float))
                    len = nodes[k].len;
            if (len) diag_span(loc, len);
            diag_note_kind(DiagNote::LoadedHere, at, "loaded here");
        }
        fatal(loc, "{}", msg);
    }
    SrcLoc file_loc(u32 off) const {
        const String& b = file->bytes;
        if (off > b.size()) off = u32(b.size());
        usize ls = off;
        while (ls > 0 && b[ls - 1] != '\n') --ls;
        u32 line = 1;
        for (const char* p = b.data(); (p = static_cast<const char*>(std::memchr(p, '\n', b.data() + ls - p)));) {
            ++line;
            ++p;
        }
        usize le = b.find('\n', ls);
        if (le == String::npos) le = b.size();
        if (le > ls && b[le - 1] == '\r') --le;
        String shown = b.substr(ls, min<usize>(le - ls, max<usize>(400, off - ls + 100)));
        for (char& c : shown)
            if (c == '\t') c = ' ';
        u32 synth = diag_foreign_line(file->path, line, shown);
        return {synth, u32(off - ls + 1)};
    }
    [[noreturn]] void type_fail(const String& msg) const {
        fatal(at, "{}", (path.empty() ? msg : "in " + path_text() + ": " + msg));
    }

    enum class TC : u8 { Int, Bool, Float, Enum, StrView, CStr, CharArr, Array, StdArray, Span, Optional, Struct };
    static bool std_class(Type* t, const char* name) {
        return t->kind == TypeKind::Struct && t->sd && t->sd->tmpl && t->sd->tmpl->runtime
            && interner().name(t->sd->tmpl->name) == name;
    }
    static bool plain_char(Type* t) { return t->kind == TypeKind::Char && t->chr == 0 && t->alt == 0; }
    Type* field_type(Type* t, const char* name, u32* off) {
        const Field* f = parser.find_field(t, interner().intern(name), off);
        if (!f) type_fail("loading a '" + Types::display(t) + "' is not supported by FTLC yet");
        return f->ty;
    }
    Type* elem_of(Type* t, TC c) {
        u32 off;
        if (c == TC::Array) return Types::unqual(t->base);
        if (c == TC::StdArray) return Types::unqual(field_type(t, "__a", &off)->base);
        if (c == TC::Span) return Types::unqual(field_type(t, "__p", &off)->base);
        return nullptr;
    }
    i64 fixed_count(Type* t, TC c, u32* at) {
        if (c == TC::Array) return t->count;
        u32 ao;
        i64 n = Types::unqual(field_type(t, "__a", &ao))->count;
        *at += ao;
        return n;
    }
    TC classify(Type* t) {
        t = Types::unqual(t);
        switch (t->vkind()) {
            case TypeKind::Bool: return TC::Bool;
            case TypeKind::Char:
            case TypeKind::UChar:
            case TypeKind::Short:
            case TypeKind::UShort:
            case TypeKind::Int:
            case TypeKind::UInt:
            case TypeKind::Long:
            case TypeKind::ULong:
                if (t->bitw) type_fail("loading a _BitInt is not supported by FTLC yet");
                return t->is_enum ? TC::Enum : TC::Int;
            case TypeKind::Float:
            case TypeKind::Double: return TC::Float;
            case TypeKind::Ptr:
                if (plain_char(t->base) && !t->mem_of) return TC::CStr;
                type_fail("a pointer other than 'const char*' cannot be loaded ('" + Types::display(t) + "')");
            case TypeKind::Array:
                if (t->vla()) type_fail("a variable-length array cannot be loaded");
                return plain_char(Types::unqual(t->base)) ? TC::CharArr : TC::Array;
            case TypeKind::Ref: type_fail("a reference cannot be loaded ('" + Types::display(t) + "')");
            case TypeKind::String:
                type_fail("'" + Types::display(t) + "' allocates; use std::string_view / an array or std::span");
            case TypeKind::Struct:
                if (t->is_vector())
                    type_fail("'" + Types::display(t) + "' allocates; use std::string_view / an array or std::span");
                break;
            default: type_fail("type '" + Types::display(t) + "' cannot be loaded");
        }
        StructDef* sd = t->sd;
        if (sd->str_view) return TC::StrView;
        if (std_class(t, "array")) return TC::StdArray;
        if (std_class(t, "span")) return TC::Span;
        if (std_class(t, "optional")) return TC::Optional;
        auto shown = [&] { return Types::display(t); };
        if (sd->is_union) type_fail("a union cannot be loaded ('" + shown() + "')");
        if (sd->tmpl && sd->tmpl->runtime) {
            static const char* const alloc[] = {
                "basic_string",  "string",       "vector",           "map",     "unordered_map", "set",
                "unordered_set", "multimap",     "multiset",         "list",    "deque",         "unique_ptr",
                "shared_ptr",    "forward_list", "function"
            };
            StringView n = interner().name(sd->tmpl->name);
            for (const char* a : alloc)
                if (n == a) type_fail("'" + shown() + "' allocates; use std::string_view / an array or std::span");
            if (n == "variant") type_fail("std::variant cannot be loaded");
        }
        if (!sd->complete) type_fail("incomplete type '" + shown() + "'");
        if (sd->polymorphic) type_fail("'" + shown() + "' has virtual functions (not an aggregate)");
        if (!sd->bases.empty() || sd->lib_base)
            type_fail("'" + shown() + "' has base classes (loading a class with bases is not supported by FTLC yet)");
        if (sd->hidden_fields) type_fail("'" + shown() + "' has private or protected members (not an aggregate)");
        if (parser.has_user_ctor(t)) type_fail("'" + shown() + "' has user-declared constructors (not an aggregate)");
        return TC::Struct;
    }
    Vec<Type*> validated;
    void validate(Type* t, int depth = 0) {
        if (depth > 64) return;
        t = Types::unqual(t);
        TC c = classify(t);
        if (c == TC::Array || c == TC::StdArray || c == TC::Span) {
            path.push_back({0, 0});
            validate(elem_of(t, c), depth + 1);
            path.pop_back();
        } else if (c == TC::Optional) {
            u32 off;
            validate(field_type(t, "__v", &off), depth + 1);
        } else if (c == TC::Struct && !contains(validated, t)) {
            validated.push_back(t);
            for (const Field& f : t->sd->fields) {
                if (!f.name) continue;
                path.push_back({f.name, 0});
                validate(f.ty, depth + 1);
                path.pop_back();
            }
        }
        if (c == TC::Array && t->count < 0 && depth > 0)
            type_fail("an array of unknown size inside a type cannot be loaded");
    }

    Var* img = nullptr;
    usize reloc_hint = 0;
    void put_int(u32 off, Type* t, u64 v) const {
        t = Types::unqual(t);
        std::memcpy(img->data().data() + off, &v, t->size);
    }
    void put_bits(u32 off, const Field& f, u64 v) const {
        u64 mask = f.bit_width >= 64 ? ~0ULL : ((1ULL << f.bit_width) - 1);
        u64 unit = 0;
        std::memcpy(&unit, img->data().data() + off, f.ty->size);
        unit = (unit & ~(mask << f.bit_offset)) | ((v & mask) << f.bit_offset);
        std::memcpy(img->data().data() + off, &unit, f.ty->size);
    }
    StringView blob_text(u64 e) const {
        return StringView(reinterpret_cast<const char*>(state.blob->data().data()) + (e & 0xffffffffu) - 1, e >> 32);
    }
    void blob_reserve(usize n) {
        Vec<u64>& ix = state.blob_index;
        usize size = ix.empty() ? 1024 : ix.size();
        while (size < 2 * n) size *= 2;
        if (size == ix.size()) return;
        Vec<u64> old = std::move(ix);
        ix.assign(size, 0);
        for (u64 e : old)
            if (e) {
                usize h = std::hash<StringView>()(blob_text(e)) & (size - 1);
                while (ix[h]) h = (h + 1) & (size - 1);
                ix[h] = e;
            }
    }
    u32 blob_string(StringView s) {
        if (!state.blob) {
            state.blob = hidden_global(Types::array(Types::qual(Types::char_type, Type::cv_const), 1));
            state.blob->data().clear();
        }
        Vec<u8>& b = state.blob->data();
        Vec<u64>& ix = state.blob_index;
        if (2 * (state.blob_count + 1) > ix.size()) blob_reserve(state.blob_count + 1);
        usize h = std::hash<StringView>()(s) & (ix.size() - 1);
        for (; ix[h]; h = (h + 1) & (ix.size() - 1))
            if (blob_text(ix[h]) == s) return u32((ix[h] & 0xffffffffu) - 1);
        if (b.size() + s.size() + 1 > 0xfffffff0u) fail(0, "the loaded strings exceed 4 GiB");
        u32 at = u32(b.size());
        b.insert(b.end(), s.begin(), s.end());
        b.push_back(0);
        ix[h] = (u64(s.size()) << 32) | (at + 1u);
        ++state.blob_count;
        return at;
    }
    void put_str_ptr(u32 off, StringView s) {
        u32 at = blob_string(s);
        img->relocs().push_back({off, -1, state.blob, i64(at)});
    }
    Var* hidden_global(Type* t) {
        Var* g = parser.new_global("__load." + std::to_string(state.hidden_n++), t);
        g->is_const = g->has_init = g->const_agg = true;
        return g;
    }

    static bool int_fits(Type* t, bool neg, u64 mag, u64* out, int bit_width = 0) {
        int bits = bit_width ? bit_width : int(t->size * 8);
        bool uns = t->is_unsigned();
        if (t->kind == TypeKind::Bool) return false;
        if (uns) {
            if (neg && mag) return false;
            if (bits < 64 && mag >> bits) return false;
            *out = mag;
            return true;
        }
        u64 lim = 1ULL << (bits - 1);
        if (neg ? mag > lim : mag >= lim) return false;
        *out = neg ? u64(-i64(mag - 1) - 1) : mag;
        return true;
    }
    String range_text(Type* t, int bit_width) {
        int bits = bit_width ? bit_width : int(t->size * 8);
        char b[96];
        if (t->is_unsigned()) {
            u64 hi = bits >= 64 ? ~0ULL : (1ULL << bits) - 1;
            std::snprintf(b, sizeof b, "0 .. %llu", static_cast<unsigned long long>(hi));
        } else {
            i64 hi = bits >= 64 ? INT64_MAX : i64((1ULL << (bits - 1)) - 1);
            std::snprintf(b, sizeof b, "%lld .. %lld", static_cast<long long>(-hi - 1), static_cast<long long>(hi));
        }
        return b;
    }
    void put_integer(u32 off, Type* t, const Field* bf, bool neg, u64 mag, u32 pos, StringView num) {
        t = Types::unqual(t);
        TC c = classify(t);
        if (c == TC::Float) {
            f64 d = t->size == 4 ? f64(f32(mag)) : f64(mag);
            if (neg) d = -d;
            parser.write_float_const(img->data().data() + off, t, d);
            return;
        }
        if (c == TC::Bool) fail(pos, "expected true or false, got a number");
        if (c == TC::Enum) {
            i64 v = i64(neg ? 0 - mag : mag);
            bool found = false;
            if (auto* sc = parser.enum_scope(t))
                for (auto& [s, ev] : *sc) found |= ev == v;
            if (!found)
                fail(
                    pos, "%s%llu is not the value of any enumerator of '%s'", neg ? "-" : "",
                    static_cast<unsigned long long>(mag), parser.shown_type(t).c_str()
                );
            if (bf) put_bits(off, *bf, u64(v));
            else put_int(off, t, u64(v));
            return;
        }
        if (c != TC::Int) fail(pos, "expected %s, got a number", expected_text(t).c_str());
        u64 v;
        int bw = bf ? bf->bit_width : 0;
        if (!int_fits(t, neg, mag, &v, bw)) {
            span_len = u32(num.size());
            fail(
                pos, "%.*s is out of the range of %s'%s'%s (%s)", int(num.size()), num.data(),
                bw ? ("a " + std::to_string(bw) + "-bit ").c_str() : "", parser.shown_type(t).c_str(),
                bw ? " bit-field" : "", range_text(t, bw).c_str()
            );
        }
        if (bf) put_bits(off, *bf, v);
        else put_int(off, t, v);
    }
    void put_floating(u32 off, Type* t, const Field* bf, StringView num, u32 pos) {
        t = Types::unqual(t);
        TC c = classify(t);
        f64 d = 0;
        bool in_range = true;
        if (c != TC::Float || t->kind != TypeKind::Float) in_range = parse_double(num, &d);
        if (c == TC::Float) {
            if (t->kind == TypeKind::Float) {
                f32 f = 0;
                in_range = parse_float(num, &f);
                std::memcpy(img->data().data() + off, &f, 4);
            } else {
                parser.write_float_const(img->data().data() + off, t, d);
            }
            if (!in_range) {
                span_len = u32(num.size());
                fail(
                    pos, "%.*s is out of the range of '%s'", int(num.size()), num.data(),
                    parser.shown_type(t).c_str()
                );
            }
            return;
        }
        if (c == TC::Int || c == TC::Enum) {
            if (num.find('n') != StringView::npos)
                fail(
                    pos, "'%.*s' needs a floating-point target, not '%s'", int(num.size()), num.data(),
                    parser.shown_type(t).c_str()
                );
            if (d < -9223372036854775808.0 || d >= 18446744073709551616.0)
                fail(
                    pos, "%.*s is out of the range of '%s' (%s)", int(num.size()), num.data(),
                    parser.shown_type(t).c_str(),
                    range_text(t, bf ? bf->bit_width : 0).c_str()
                );
            if (!in_range || d != std::floor(d))
                fail(pos, "%.*s is not an integer (target '%s')", int(num.size()), num.data(),
                     parser.shown_type(t).c_str());
            bool neg = d < 0;
            u64 mag = neg ? u64(-d) : u64(d);
            put_integer(off, t, bf, neg, mag, pos, num);
            return;
        }
        fail(pos, "expected %s, got a number", expected_text(t).c_str());
    }
    String expected_text(Type* t) {
        TC c = classify(t);
        switch (c) {
            case TC::Int: return "an integer";
            case TC::Bool: return "true or false";
            case TC::Float: return "a number";
            case TC::Enum: return "an enumerator name";
            case TC::StrView:
            case TC::CStr:
            case TC::CharArr: return "a string";
            case TC::Array:
            case TC::StdArray:
            case TC::Span: return "an array";
            case TC::Optional: return "a value";
            case TC::Struct: return "an object";
        }
        return "a value";
    }
    void put_string(u32 off, Type* t, const Field* bf, StringView s, u32 pos) {
        t = Types::unqual(t);
        TC c = classify(t);
        switch (c) {
            case TC::StrView: {
                put_str_ptr(off, s);
                u64 n = s.size();
                std::memcpy(img->data().data() + off + 8, &n, 8);
                return;
            }
            case TC::CStr:
                if (s.find('\0') != StringView::npos)
                    fail(pos, "the string contains U+0000 (a 'const char*' cannot hold it)");
                put_str_ptr(off, s);
                return;
            case TC::CharArr:
                if (i64(s.size()) + 1 > t->count)
                    fail(
                        pos, "a string of %zu bytes does not fit '%s' (with its terminating NUL)", s.size(),
                        parser.shown_type(t).c_str()
                    );
                std::memcpy(img->data().data() + off, s.data(), s.size());
                return;
            case TC::Enum: put_enum(off, t, bf, s, pos); return;
            case TC::Int:
                if (!parser.cxx()) {
                    put_c_enum(off, t, bf, s, pos);
                    return;
                }
                [[fallthrough]];
            default: fail(pos, "expected %s, got a string", expected_text(t).c_str());
        }
    }
    static usize edit_distance(StringView a, StringView b) {
        Vec<usize> row(b.size() + 1);
        for (usize j = 0; j <= b.size(); ++j) row[j] = j;
        for (usize i = 1; i <= a.size(); ++i) {
            usize prev = row[0];
            row[0] = i;
            for (usize j = 1; j <= b.size(); ++j) {
                usize cur = row[j];
                char x = a[i - 1], y = b[j - 1];
                if (x >= 'A' && x <= 'Z') x = char(x - 'A' + 'a');
                if (y >= 'A' && y <= 'Z') y = char(y - 'A' + 'a');
                row[j] = min({row[j] + 1, row[j - 1] + 1, prev + (x == y ? 0 : 1)});
                prev = cur;
            }
        }
        return row[b.size()];
    }
    void put_c_enum(u32 off, Type* t, const Field* bf, StringView s, u32 pos) {
        if (!c_enums_ready) {
            c_enums_ready = true, state.c_enums.clear();
            for (usize sym = 0; sym < parser.table_.size(); ++sym)
                for (const Entry& e : parser.table_[sym])
                    if (e.kind == EntryKind::EnumConst && !e.rt)
                        state.c_enums.push_back({static_cast<u32>(sym), e.value});
        }
        enum_value(off, t, bf, s, pos, state.c_enums, "an enumerator");
    }
    void put_enum(u32 off, Type* t, const Field* bf, StringView s, u32 pos) {
        auto* sc = parser.enum_scope(t);
        if (!sc || sc->empty())
            fail(pos, "enum '%s' has no named enumerators to match a string", parser.shown_type(t).c_str());
        enum_value(off, t, bf, s, pos, *sc, nullptr);
    }
    UnorderedMap<const void*, UnorderedMap<String, const Pair<u32, i64>*>> enum_hits;
    void enum_value(
        u32 off, Type* t, const Field* bf, StringView s, u32 pos, const Vec<Pair<u32, i64>>& list, const char* what
    ) {
        const Pair<u32, i64>*& known = enum_hits[&list][String(s)];
        const Pair<u32, i64>* hit = known;
        if (!hit)
            for (auto& e : list)
                if (interner().name(e.first) == s) hit = &e;
        if (!hit) {
            String ps = project(s);
            usize alike = 0;
            for (auto& e : list)
                if (project(interner().name(e.first)) == ps) ++alike, hit = &e;
            if (alike != 1) hit = nullptr;
        }
        if (!hit) {
            const Pair<u32, i64>* best = nullptr;
            usize bd = ~usize{0};
            for (auto& e : list) {
                usize d = edit_distance(project(s), project(interner().name(e.first)));
                if (d < bd) bd = d, best = &e;
            }
            String sugg;
            if (best && bd <= max<usize>(2, s.size() / 3)
                && bd < min(s.size(), interner().name(best->first).size()))
                sugg = "; did you mean '" + String(interner().name(best->first)) + "'?";
            String w = what ? String(what) : "an enumerator of '" + parser.shown_type(t) + "'";
            fail(pos, "'%.*s' is not %s%s", int(s.size()), s.data(), w.c_str(), sugg.c_str());
        }
        known = hit;
        if (!t->is_enum) {
            u64 v;
            bool neg = hit->second < 0;
            if (!int_fits(
                    t, neg, neg ? 0 - u64(hit->second) : u64(hit->second), &v,
                    bf ? bf->bit_width : 0
                ))
                fail(
                    pos, "the value of '%.*s' is out of the range of '%s'", int(s.size()), s.data(),
                    parser.shown_type(t).c_str()
                );
        }
        if (bf) put_bits(off, *bf, u64(hit->second));
        else put_int(off, t, u64(hit->second));
    }

    Var* put_span(u32 off, Type* t, Type* et, usize n) {
        Var* backing = hidden_global(Types::array(et, i64(n)));
        backing->relocs().reserve(exchange(reloc_hint, 0));
        u32 poff, noff;
        field_type(t, "__p", &poff);
        field_type(t, "__n", &noff);
        Var::Reloc r{off + poff, -1};
        r.target = backing;
        img->relocs().push_back(r);
        i64 nn = i64(n);
        std::memcpy(img->data().data() + off + noff, &nn, 8);
        return backing;
    }

    void missing_field(u32 off, Type* st, const Field& f, u32 pos, const char* what) {
        if (f.init || f.init_pos) {
            if (!f.init && !contains(inits_ok, &f)) {
                if (!parser.softly([&] { return parser.field_init(f, st), true; }))
                    type_fail(
                        "the default member initializer of '" + String(interner().name(f.name))
                        + "' cannot be evaluated alone (does it name other members? that is not supported by FTLC yet)"
                    );
                inits_ok.push_back(&f);
            }
            Expr* e = parser.field_init(f, st);
            if (e) {
                Expr* c = parser.check_init(f.ty, e);
                if (f.bit_width) {
                    i64 v;
                    if (!parser.constant_int(c, &v))
                        type_fail(
                            "the default member initializer of '" + String(interner().name(f.name))
                            + "' is not a constant"
                        );
                    put_bits(off + f.offset, f, u64(v));
                } else {
                    parser.write_const(img, f.ty, c, off + f.offset);
                }
                return;
            }
        }
        if (lax) {
            lax_fill(off + f.offset, f.ty);
            return;
        }
        if (classify(f.ty) == TC::Optional) return;
        path.push_back({f.name, 0});
        fail(pos, "%s", what);
    }

    void lax_fill(u32 off, Type* t) {
        t = Types::unqual(t);
        TC c = classify(t);
        if (c == TC::CStr) put_str_ptr(off, "");
        else if (c == TC::StrView) put_string(off, t, nullptr, "", 0);
        else if (c == TC::Array || c == TC::StdArray) {
            u32 base = off;
            Type* et = elem_of(t, c);
            i64 n = fixed_count(t, c, &base);
            for (i64 k = 0; k < n; ++k) lax_fill(base + u32(k) * et->size, et);
        } else if (c == TC::Struct) {
            for (const Field& f : t->sd->fields)
                if (f.name && !f.bit_width) lax_fill(off + f.offset, f.ty);
        }
    }

    Type* engage_optional(u32& off, Type* t) {
        u32 hoff, voff;
        field_type(t, "__has", &hoff);
        Type* vt = field_type(t, "__v", &voff);
        img->data()[off + hoff] = 1;
        off += voff;
        return vt;
    }

    void build(u32 off, Type* t, u32 vi, const Field* bf = nullptr) {
        t = Types::unqual(t);
        const DNode& v = nodes[vi];
        TC c = classify(t);
        if (c == TC::Optional) {
            if (v.k == DK::Null || (v.k == DK::Raw && v.n == 0)) return;
            Type* vt = engage_optional(off, t);
            build(off, vt, vi);
            return;
        }
        switch (v.k) {
            case DK::Raw: build_raw(off, t, bf, &v, v.pos); return;
            case DK::Null:
                if (c == TC::CStr) return;
                fail(v.pos, "expected %s, got null", expected_text(t).c_str());
            case DK::Bool:
                if (c != TC::Bool)
                    fail(v.pos, "expected %s, got %s", expected_text(t).c_str(), v.b ? "true" : "false");
                if (bf) put_bits(off, *bf, v.b);
                else img->data()[off] = v.b;
                return;
            case DK::Int:
                put_integer(off, t, bf, v.i < 0, v.i < 0 ? 0 - u64(v.i) : u64(v.i), v.pos,
                            StringView(file->bytes).substr(v.pos, v.len));
                return;
            case DK::UInt:
                put_integer(off, t, bf, false, v.u, v.pos, StringView(file->bytes).substr(v.pos, v.len));
                return;
            case DK::Float: {
                put_floating(off, t, bf, doc.str(v), v.pos);
                return;
            }
            case DK::Str:
                utf8_check(v);
                put_string(off, t, bf, doc.str(v), v.pos);
                return;
            case DK::Arr: {
                if (v.mark & DNode::checked) run_doc_checks(vi, false);
                if ((v.mark & DNode::positional) && c == TC::Struct) return build_positional(off, t, vi);
                if (c != TC::Array && c != TC::StdArray && c != TC::Span)
                    fail(v.pos, "expected %s, got an array", expected_text(t).c_str());
                Type* et = elem_of(t, c);
                u32 base = off;
                Var* saved = img;
                if (c == TC::Span) {
                    Var* back = put_span(off, t, et, v.n);
                    img = back;
                    base = 0;
                } else {
                    i64 n = fixed_count(t, c, &base);
                    if (n != i64(v.n))
                        fail(v.pos, "expected an array of %lld elements, got %u", static_cast<long long>(n), v.n);
                }
                int rec = -1;
                for (u32 k = 0; k < v.n; ++k) {
                    path.push_back({0, k});
                    u32 kid = kids[v.a + k];
                    if (nodes[kid].mark == DNode::positional && (rec < 0 ? rec = classify(et) == TC::Struct : rec))
                        build_positional(base + k * et->size, et, kid);
                    else build(base + k * et->size, et, kid);
                    path.pop_back();
                }
                img = saved;
                return;
            }
            case DK::Obj: {
                if (c != TC::Struct) fail(v.pos, "expected %s, got an object", expected_text(t).c_str());
                if (lax) check_duplicate_keys(v);
                ThinVec<Field>& fs = t->sd->fields;
                Vec<u32> bound(fs.size(), ~0u);
                for (u32 k = 0; k < v.n; ++k) {
                    u32 m = kids[v.a + k];
                    StringView key = doc.key(nodes[m]);
                    usize fi = bind_field(t, key);
                    if (fi == ~usize{1})
                        fail(
                            nodes[m].kpos, "key '%.*s' projects to an empty name", int(key.size()),
                            key.data()
                        );
                    if (fi == ~usize{0}) {
                        if (lax) {
                            path.push_back({interner().intern(key), 0});
                            utf8_check(nodes[m], true);
                            path.pop_back();
                            continue;
                        }
                        fail(
                            nodes[m].kpos, "no field '%.*s' in '%s'%s", int(key.size()), key.data(),
                            parser.shown_type(t).c_str(), field_hint(t, key).c_str()
                        );
                    }
                    if (bound[fi] != ~0u) {
                        StringView prev = doc.key(nodes[bound[fi]]);
                        fail(
                            nodes[m].kpos, "duplicate key '%.*s' (field '%s' is already set by '%.*s')",
                            int(key.size()), key.data(), String(interner().name(fs[fi].name)).c_str(),
                            int(prev.size()), prev.data()
                        );
                    }
                    bound[fi] = m;
                }
                auto rival = [&](usize fi) {
                    const Field& f = fs[fi];
                    for (usize j = 0; f.in_union && j < fs.size(); ++j)
                        if (j != fi && bound[j] != ~0u && fs[j].in_union && fs[j].top_anon == f.top_anon
                            && fs[j].offset < f.offset + f.ty->size && f.offset < fs[j].offset + fs[j].ty->size)
                            return j;
                    return fs.size();
                };
                for (usize fi = 0; fi < fs.size(); ++fi) {
                    const Field& f = fs[fi];
                    if (!f.name) continue;
                    usize r = rival(fi);
                    if (r < fi && bound[fi] != ~0u) {
                        StringView a = doc.key(nodes[bound[r]]), b = doc.key(nodes[bound[fi]]);
                        fail(
                            nodes[bound[fi]].kpos,
                            "keys '%.*s' and '%.*s' name two members of one anonymous union (each would be loaded "
                            "over the other)",
                            int(a.size()), a.data(), int(b.size()), b.data()
                        );
                    }
                    if (bound[fi] == ~0u) {
                        if (r < fs.size() && (lax || f.init || f.init_pos)) continue;
                        String what = "missing key '" + String(interner().name(f.name)) + "'";
                        missing_field(off, t, f, v.pos, what.c_str());
                        continue;
                    }
                    path.push_back({f.name, 0});
                    build(off + f.offset, f.ty, bound[fi], f.bit_width ? &f : nullptr);
                    path.pop_back();
                }
                return;
            }
        }
    }
    void run_doc_checks(u32 vi, bool after) const {
        for (const Doc::Check& c : doc.checks)
            if (c.node == vi && c.after == after) fail(c.pos, "%s", c.text.c_str());
    }
    void build_positional(u32 off, Type* t, u32 vi) {
        const DNode& v = nodes[vi];
        const ThinVec<Field>& fs = t->sd->fields;
        Vec<u8> done(fs.size(), 0);
        const u32* ck = kids.data() + v.a;
        for (usize k = 0; k < doc.columns.size(); ++k) {
            const Doc::Column& col = doc.columns[k];
            if (col.field == ~0u) continue;
            const Field& f = fs[col.field];
            done[col.field] = 1;
            Seg sg{f.name, 0};
            if (col.label != ~0u) sg.col_a = col.label, sg.col_n = nodes[col.label].n;
            else sg.col_a = ~0u;
            path.push_back(sg);
            build_raw(off + f.offset, f.ty, f.bit_width ? &f : nullptr, k < v.n ? &nodes[ck[k]] : nullptr, v.pos);
            path.pop_back();
        }
        if (v.mark & DNode::checked) run_doc_checks(vi, true);
        for (usize fi = 0; fi < fs.size(); ++fi)
            if (!done[fi] && fs[fi].name) {
                String name(interner().name(fs[fi].name));
                String what;
                if (doc.missing.empty()) what = "missing key '" + name + "'";
                for (usize i = 0; i < doc.missing.size(); ++i) {
                    if (doc.missing.compare(i, 7, "{field}") == 0) what += name, i += 6;
                    else if (doc.missing.compare(i, 3, "{n}") == 0) what += std::to_string(v.n), i += 2;
                    else what += doc.missing[i];
                }
                missing_field(off, t, fs[fi], v.pos, what.c_str());
            }
    }
    void check_duplicate_keys(const DNode& v) {
        if (v.n < 2) return;
        StringSet seen;
        for (u32 k = 0; k < v.n; ++k) {
            const DNode& m = doc.kid(v, k);
            StringView key = doc.key(m);
            if (project(key).empty())
                fail(m.kpos, "key '%.*s' projects to an empty name", int(key.size()), key.data());
            if (!seen.insert(String(key)).second)
                fail(m.kpos, "duplicate key '%.*s'", int(key.size()), key.data());
        }
    }
    void utf8_check(const DNode& v, bool nested = false) {
        if (v.k == DK::Str && v.bad) fail(v.bad - 1, "invalid UTF-8 in a string");
        for (u32 k = 0; nested && (v.k == DK::Arr || v.k == DK::Obj) && k < v.n; ++k) {
            const DNode& c = doc.kid(v, k);
            path.push_back(v.k == DK::Obj ? Seg{interner().intern(doc.key(c)), 0} : Seg{0, k});
            utf8_check(c, true);
            path.pop_back();
        }
    }
    [[gnu::noinline]] usize bind_field(Type* t, StringView key) {
        const ThinVec<Field>& fs = t->sd->fields;
        for (usize i = 0; i < fs.size(); ++i)
            if (fs[i].name && interner().name(fs[i].name) == key) return i;
        String p = project(key);
        if (p.empty()) return ~usize{1};
        for (usize i = 0; i < fs.size(); ++i)
            if (fs[i].name && interner().name(fs[i].name) == p) return i;
        return ~usize{0};
    }
    String field_hint(Type* t, StringView key) {
        String best;
        usize bd = ~usize{0};
        for (const Field& f : t->sd->fields) {
            if (!f.name) continue;
            usize d = edit_distance(project(key), interner().name(f.name));
            if (d < bd) bd = d, best = String(interner().name(f.name));
        }
        if (!best.empty() && bd <= max<usize>(2, key.size() / 3) && bd < min(key.size(), best.size()))
            return "; did you mean '" + best + "'?";
        return "";
    }

    void build_raw(u32 off, Type* t, const Field* bf, const DNode* cell, u32 row_pos) {
        t = Types::unqual(t);
        TC c = classify(t);
        if (c == TC::Optional) {
            if (!cell || cell->n == 0) return;
            Type* vt = engage_optional(off, t);
            build_raw(off, vt, nullptr, cell, row_pos);
            return;
        }
        StringView s = cell ? doc.str(*cell) : StringView();
        u32 pos = cell ? cell->pos : row_pos;
        if (c == TC::StrView || c == TC::CStr || c == TC::CharArr) {
            put_string(off, t, bf, s, pos);
            return;
        }
        if (!cell || s.empty()) {
            if (lax) return lax_fill(off, t);
            fail(pos, "empty cell (expected %s)", expected_text(t).c_str());
        }
        StringView v = trim(s);
        switch (c) {
            case TC::Bool: {
                if (Plugin::iequal(v, "true") || Plugin::iequal(v, "false")) {
                    bool b = Plugin::iequal(v, "true");
                    if (bf) put_bits(off, *bf, b);
                    else img->data()[off] = b;
                    return;
                }
                fail(pos, "expected true or false, got '%.*s'", int(s.size()), s.data());
            }
            case TC::Int:
            case TC::Float:
            case TC::Enum: {
                bool neg, is_float;
                u64 mag;
                int r = parse_number(v, &neg, &mag, &is_float);
                if (r == 2) fail(pos, "integer out of the 64-bit range");
                if (r == 0) {
                    if (c == TC::Enum || !parser.cxx()) {
                        put_string(off, t, bf, v, pos);
                        return;
                    }
                    fail(
                        pos, "expected %s, got '%.*s'", expected_text(t).c_str(), int(s.size()), s.data()
                    );
                }
                if (is_float) put_floating(off, t, bf, v, pos);
                else put_integer(off, t, bf, neg, mag, pos, v);
                return;
            }
            default: fail(pos, "%s cannot fill '%s'", doc.raw_noun, parser.shown_type(t).c_str());
        }
    }

    struct IT {
        DK k = DK::Null;
        bool opt = false;
        bool neg = false;
        u32 pos = 0;
        u32 n = 0;
        IT* elem = nullptr;
        Vec<Pair<String, IT*>> fields;
    };
    Vec<IT*> its;
    ~Loader() {
        for (IT* t : its) delete t;
    }
    IT* new_it(DK k, u32 pos) {
        IT* t = new IT;
        t->k = k;
        t->pos = pos;
        its.push_back(t);
        return t;
    }
    IT* copy_it(const IT* a) {
        IT* t = new_it(a->k, a->pos);
        *t = *a;
        return t;
    }
    [[noreturn]] void infer_fail(u32 pos, const char* why) const {
        fail(pos, "cannot infer a type; declare one (%s)", why);
    }
    IT* unify(IT* a, IT* b, u32 pos) {
        if (a->k == DK::Null) {
            IT* r = copy_it(b);
            r->opt = true;
            return r;
        }
        if (b->k == DK::Null) {
            IT* r = copy_it(a);
            r->opt = true;
            return r;
        }
        bool opt = a->opt || b->opt;
        auto num = [](DK k) { return k == DK::Int || k == DK::UInt || k == DK::Float; };
        IT* r;
        if (a->k == b->k && a->k != DK::Arr && a->k != DK::Obj) {
            r = copy_it(a);
            r->neg = a->neg || b->neg;
        } else if (num(a->k) && num(b->k)) {
            DK k = a->k == DK::Float || b->k == DK::Float ? DK::Float : DK::UInt;
            if (k == DK::UInt && (a->neg || b->neg)) infer_fail(pos, "integers beyond both the i64 and the u64 range");
            r = new_it(k, a->pos);
        } else if (a->k == DK::Arr && b->k == DK::Arr) {
            if (a->n != b->n) infer_fail(pos, "arrays of different lengths");
            r = copy_it(a);
            r->elem = unify(a->elem, b->elem, pos);
        } else if (a->k == DK::Obj && b->k == DK::Obj) {
            r = new_it(DK::Obj, a->pos);
            for (auto& [n, t] : a->fields) {
                IT* other = nullptr;
                for (auto& [m, u] : b->fields)
                    if (m == n) other = u;
                IT* f = other ? unify(t, other, pos) : copy_it(t);
                if (!other) f->opt = true;
                r->fields.push_back({n, f});
            }
            for (auto& [m, u] : b->fields) {
                bool seen = false;
                for (auto& [n, t] : a->fields) seen |= n == m;
                if (seen) continue;
                IT* f = copy_it(u);
                f->opt = true;
                r->fields.push_back({m, f});
            }
        } else {
            char why[96];
            std::snprintf(why, sizeof why, "%s and %s in one array", dk_name(a->k), dk_name(b->k));
            infer_fail(pos, why);
        }
        r->opt = opt;
        return r;
    }
    IT* infer(u32 vi) {
        const DNode& v = nodes[vi];
        if (v.k != DK::Arr && v.k != DK::Obj) {
            utf8_check(v);
            IT* r = new_it(v.k == DK::Raw ? DK::Str : v.k, v.pos);
            r->neg = v.k == DK::Int && v.i < 0;
            return r;
        }
        if (v.k == DK::Arr) {
            if (v.n == 0) infer_fail(v.pos, "an empty array");
            path.push_back({0, 0});
            IT* e = infer(kids[v.a]);
            for (u32 k = 1; k < v.n; ++k) {
                path.back().index = k;
                e = unify(e, infer(kids[v.a + k]), nodes[kids[v.a + k]].pos);
            }
            path.pop_back();
            IT* r = new_it(DK::Arr, v.pos);
            r->n = v.n;
            r->elem = e;
            return r;
        }
        IT* r = new_it(DK::Obj, v.pos);
        for (u32 k = 0; k < v.n; ++k) {
            const DNode& m = doc.kid(v, k);
            StringView key = doc.key(m);
            String fn = field_name(key);
            if (fn.empty())
                fail(m.kpos, "key '%.*s' projects to an empty name", int(key.size()), key.data());
            for (auto& [n, ft] : r->fields)
                if (n == fn)
                    fail(
                        m.kpos, "duplicate key '%.*s' (field '%s')", int(key.size()), key.data(),
                        fn.c_str()
                    );
            path.push_back({interner().intern(fn), 0});
            r->fields.push_back({fn, infer(kids[v.a + k])});
            path.pop_back();
        }
        return r;
    }
    Type* std_type(const char* name) const {
        const Entry* e = parser.lookup_q(-2, interner().intern(name));
        if (!e || (e->kind != EntryKind::Type && e->kind != EntryKind::Template))
            type_fail(String("std::") + name + " is not available (include its header)");
        return e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
    }
    Type* std_template(const char* name, Vec<TArg> args) {
        const Entry* e = parser.lookup_q(-2, interner().intern(name));
        if (!e || e->kind != EntryKind::Template)
            type_fail(String("std::") + name + " is not available (include its header)");
        return parser.instantiate_class(static_cast<TemplateDef*>(e->p), std::move(args));
    }
    Type* make_struct(const Vec<Pair<String, Type*>>& fs) {
        Type* t = arena().make<Type>();
        t->kind = TypeKind::Struct;
        t->sd = arena().make<StructDef>();
        t->sd->name = interner().intern("__load_struct_" + std::to_string(state.struct_n++));
        t->sd->ns = 0;
        u32 off = 0, al = 1;
        for (auto& [n, ft] : fs) {
            off = (off + ft->align - 1) / ft->align * ft->align;
            t->sd->fields.push_back({interner().intern(n), ft, off, nullptr});
            off += ft->size;
            al = max(al, ft->align);
        }
        t->size = max<u32>(1, (off + al - 1) / al * al);
        t->align = al;
        t->sd->dsize = t->sd->nvsize = t->size;
        t->sd->complete = true;
        return t;
    }
    Type* materialize(const IT* it) {
        Type* t = nullptr;
        switch (it->k) {
            case DK::Null: infer_fail(it->pos, "a value that is null everywhere");
            case DK::Bool: t = Types::bool_type; break;
            case DK::Int: t = Types::long_type; break;
            case DK::UInt: t = Types::ulong_type; break;
            case DK::Float: t = Types::double_type; break;
            case DK::Str:
            case DK::Raw:
                t = std_or_cstr();
                break;
            case DK::Arr: {
                Type* e = materialize(it->elem);
                t = parser.cxx() ? std_template("array", {{e, 0}, {nullptr, i64(it->n)}})
                                 : Types::array(e, it->n);
                break;
            }
            case DK::Obj: {
                Vec<Pair<String, Type*>> fs;
                for (auto& [n, ft] : it->fields) fs.push_back({n, materialize(ft)});
                t = make_struct(fs);
                break;
            }
        }
        if (it->opt) {
            if (!parser.cxx())
                fail(it->pos, "a value that is missing or null somewhere needs an optional: declare the type");
            t = std_template("optional", {{t, 0}});
        }
        return t;
    }
    void build_blob(Type* t) {
        TC tc = classify(t);
        const String& b = file->bytes;
        if (tc == TC::StrView) return put_string(0, t, nullptr, b, 0);
        u32 off = 0;
        Type* arr = tc == TC::Array || tc == TC::CharArr ? t : nullptr;
        if (tc == TC::StdArray || tc == TC::Span)
            arr = Types::unqual(field_type(t, tc == TC::Span ? "__p" : "__a", &off));
        Type* e = arr ? Types::unqual(arr->base) : nullptr;
        bool bytes = e && (e->kind == TypeKind::Char || e->kind == TypeKind::UChar) && e->chr == 0;
        usize dot = file->path.rfind('.'), slash = file->path.rfind('/');
        bool ext = dot != String::npos && (slash == String::npos || dot > slash) && dot + 1 < file->path.size();
        if (ext && (!arr || (arr == t && !bytes)))
            type_fail("no plugin of this ftlc reads '" + file->path.substr(dot) + "' files: without one a file loads only "
                      "as bytes, not as '" + Types::display(t) + "' (FTLC built with plugins reads .json, .csv and .toml)");
        if (!arr || (arr == t && !bytes))
            type_fail(
                "a binary file loads into a byte array, std::array / std::span of bytes or std::string_view, "
                "not '"
                + Types::display(t) + "'"
            );
        if (!bytes)
            type_fail("a binary file loads into bytes (unsigned char, char, std::byte), not '" + Types::display(t)
                      + "'");
        if (tc == TC::Span) {
            Var* back = put_span(0, t, e, b.size());
            std::memcpy(back->data().data(), b.data(), b.size());
            return;
        }
        if (arr->count != i64(b.size()))
            type_fail(
                "the file has " + std::to_string(b.size()) + " bytes, '" + Types::display(t) + "' holds "
                + std::to_string(arr->count)
            );
        std::memcpy(img->data().data() + off, b.data(), b.size());
    }
    Plugin::FileIn hook_in(const Plugin::Plugin& fmt, Plugin::Diags& d) const {
        d.plugin = &fmt;
        return {.path = file->path, .bytes = file->bytes, .lax = lax, .cxx = cxx(), .diags = &d, .plugin = &fmt};
    }
    void report_hook(const Plugin::Diags& hd) {
        report_error(hd);
        if (!doc.err_deferred) return;
        if (doc.err_index >= 0) path.push_back({0, doc.err_index});
        if (doc.err_has_field) {
            Seg sg{interner().intern(doc.err_field), 0};
            if (doc.err_label != ~0u) sg.col_a = doc.err_label, sg.col_n = nodes[doc.err_label].n;
            path.push_back(sg);
        }
        report_error(diags);
    }
    Plugin::TargetType describe(Type* t) {
        using K = Plugin::TargetType::Kind;
        Plugin::TargetType d;
        t = Types::unqual(t);
        d.shown = Types::display(t);
        u32 at0 = 0;
        switch (classify(t)) {
            case TC::StrView:
            case TC::CStr: d.kind = K::String; break;
            case TC::CharArr: d.kind = K::CharArray, d.count = t->count; break;
            case TC::Array: d.kind = K::Array, d.count = t->count; break;
            case TC::StdArray: d.kind = K::StdArray, d.count = fixed_count(t, TC::StdArray, &at0); break;
            case TC::Span: d.kind = K::Span; break;
            case TC::Struct:
                d.kind = K::Record;
                for (const Field& f : t->sd->fields) d.fields.push_back(f.name ? interner().name(f.name) : StringView());
                break;
            default: break;
        }
        return d;
    }
    void shape(const Plugin::Plugin& fmt, Type* t) {
        if (!fmt.shape) return;
        Plugin::Target tg;
        tg.type = describe(t);
        if (tg.type.array_like()) tg.elem = describe(elem_of(Types::unqual(t), classify(t)));
        Plugin::Diags hd;
        fmt.shape(hook_in(fmt, hd), tg, doc);
        report_hook(hd);
    }
    Type* infer_hook(const Plugin::Plugin& fmt) {
        if (!fmt.infer) return nullptr;
        Plugin::Diags hd;
        Plugin::InferOut io;
        fmt.infer(hook_in(fmt, hd), doc, io);
        report_hook(hd);
        using K = Plugin::InferOut::Kind;
        if (io.kind == K::Generic) return nullptr;
        if (io.kind == K::String) return std_or_cstr();
        Vec<Pair<String, Type*>> fs;
        for (const Plugin::InferOut::Field& f : io.fields) {
            Type* ft = nullptr;
            switch (f.base) {
                case Plugin::InferOut::Base::String: ft = std_or_cstr(); break;
                case Plugin::InferOut::Base::Long: ft = Types::long_type; break;
                case Plugin::InferOut::Base::ULong: ft = Types::ulong_type; break;
                case Plugin::InferOut::Base::Double: ft = Types::double_type; break;
                case Plugin::InferOut::Base::Bool: ft = Types::bool_type; break;
            }
            if (f.optional) ft = std_template("optional", {{ft, 0}});
            fs.push_back({f.name, ft});
        }
        Type* rowt = make_struct(fs);
        return cxx() ? std_template("array", {{rowt, 0}, {nullptr, io.count}}) : Types::array(rowt, io.count);
    }
    Type* std_or_cstr() const {
        return parser.cxx() ? std_type("string_view") : Types::ptr(Types::qual(Types::char_type, Type::cv_const));
    }
};

Var* Parser::load_variable(u32 name, Type* ty, bool is_auto, bool is_const, SrcLoc dloc, Var* into) {
    if (!load_) load_ = new LoadState;
    LoadState& state = *load_;
    next();
    const Token& call = next();
    usize call_pos = pos_ - 1;
    bool lax = call.sym == sym_load_lax_;
    const char* fname = lax ? "__load_lax" : "__load";
    expect(Tok::LParen);
    if (!is(Tok::StrLit)) fatal(peek().loc(), "{} expects a string literal (the path)", fname);
    SrcLoc lit = peek().loc();
    String rel;
    while (is(Tok::StrLit)) rel += lx_.strings[next().str];
    if (!is(Tok::RParen)) fatal(peek().loc(), "{} takes one argument: a string literal", fname);
    next();
    if (!is(Tok::Semi) && !is(Tok::Comma))
        fatal(peek().loc(), "'{}' can only initialize a variable (as the whole initializer)", fname);
    if (!is_auto && is_dependent(ty)) return nullptr;
    Vec<String> bases;
    if (!rel.empty() && rel[0] == '/') {
        bases.push_back("");
    } else {
        const char* inc_file = nullptr;
        u32 inc_line = 0;
        diag_line_file(call.line, &inc_file, &inc_line);
        String dir = inc_file ? String(inc_file) : String();
        usize sl = dir.rfind('/');
        bases.push_back(sl == String::npos ? String() : dir.substr(0, sl + 1));
        const Vec<String>* dirs = &load_dirs;
        if (load_unit_dirs.size() > 1) {
            if (!state.tu_ends_ready) {
                state.tu_ends_ready = true;
                u32 tu_end = interner().intern("__ftl_tu_end");
                for (usize k = user_start_; k < toks_.size(); ++k)
                    if (toks_[k].kind == Tok::Ident && toks_[k].sym == tu_end) state.tu_ends.push_back(k);
            }
            usize unit = usize(
                std::upper_bound(state.tu_ends.begin(), state.tu_ends.end(), call_pos) - state.tu_ends.begin()
            );
            if (unit < load_unit_dirs.size()) dirs = &load_unit_dirs[unit];
        }
        for (const String& d : *dirs) bases.push_back(d + "/");
    }
    auto read_file = [&](const String& found) {
        LoadFile*& lf = state.files[found];
        if (!lf) {
            lf = new LoadFile;
            lf->path = found;
            if (const char* why = read_load_file(found, lf->bytes))
                fatal(lit, "cannot load '{}': {}", found, why);
            load_deps.push_back(found);
        }
        return lf;
    };
    auto format_of = [&](const String& path) {
        const Plugin::Plugin* fmt = nullptr;
        usize dot = path.rfind('.'), sl = path.rfind('/');
        if (dot != String::npos && (sl == String::npos || dot > sl))
            fmt = Plugin::find_loader(StringView(path).substr(dot));
        return fmt;
    };
    auto finish = [&](Var* g, Type* t) {
        if (state.blob)
            state.blob->ty =
                array(Types::qual(Types::char_type, Type::cv_const), i64(state.blob->data().size()));
        if (!is_auto) g->ty = ty->kind == TypeKind::Array && ty->count < 0 ? array(ty->base, t->count) : ty;
        else if (cxx() && is_const) g->ty = Types::qual(t, Type::cv_const);
        g->has_init = true;
        g->is_const = g->is_const || is_const;
        g->const_agg = cxx() && is_const && t->is_aggregate();
        if (t->is_integer() && is_const) {
            i64 v = 0;
            std::memcpy(&v, g->data().data(), t->size);
            if (!t->is_unsigned() && t->size < 8) v = (v << (64 - 8 * t->size)) >> (64 - 8 * t->size);
            g->const_init = true;
            g->const_value = v;
        }
    };
    auto new_global = [&](Type* t) {
        Var* g = into;
        if (!g) {
            g = arena().make<Var>();
            g->name = name;
            g->loc = dloc;
            g->global = true;
            prog_.globals.push_back(g);
        }
        g->ty = t;
        g->data().assign(t->size, 0);
        g->relocs().clear();
        return g;
    };
    auto copy_of = [&](const Var* prev) {
        Var* g = new_global(prev->ty);
        g->data() = prev->data();
        g->relocs() = prev->relocs();
        g->has_init = prev->has_init, g->is_const = prev->is_const, g->const_agg = prev->const_agg;
        g->const_init = prev->const_init, g->const_value = prev->const_value;
        return g;
    };
    if (is_load_pattern(rel)) {
        Vec<String> files, dirs;
        for (const String& b : bases) {
            files = glob_pattern(b, rel, dirs);
            if (!files.empty()) break;
        }
        for (const String& d : dirs)
            if (!contains(load_deps, d)) load_deps.push_back(d);
        if (files.empty()) fatal(lit, "'{}' matches no file", rel);
        Loader L(*this, state, call.loc(), String(interner().name(name)));
        if (is_auto)
            L.type_fail(
                "a path pattern loads one element per file: declare the type (T[], std::array<T, N> or "
                "std::span<const T>)"
            );
        Type* t = Types::unqual(ty);
        Loader::TC tc = L.classify(t);
        if (tc != Loader::TC::Array && tc != Loader::TC::StdArray && tc != Loader::TC::Span)
            L.type_fail(
                "a path pattern loads one element per file: '" + Types::display(t)
                + "' is not an array (T[], std::array<T, N> or std::span<const T>)"
            );
        L.validate(t);
        Type* et = L.elem_of(t, tc);
        i64 n = i64(files.size());
        if (t->kind == TypeKind::Array && t->count < 0) t = array(t->base, n);
        u32 base = 0;
        if (tc != Loader::TC::Span) {
            i64 want = L.fixed_count(t, tc, &base);
            if (want != n)
                fatal(
                    lit, "'%s' matches %lld files, '%s' holds %lld", rel.c_str(), static_cast<long long>(n),
                    Types::display(t).c_str(), static_cast<long long>(want)
                );
        }
        Var* g = new_global(t);
        Var* img = g;
        if (tc == Loader::TC::Span) {
            L.img = g;
            img = L.put_span(0, t, et, files.size());
        }
        for (usize k = 0; k < files.size(); ++k) {
            const Plugin::Plugin* fmt = format_of(files[k]);
            Loader E(*this, state, call.loc(), L.root + "[" + std::to_string(k) + "]", read_file(files[k]), lax);
            if (fmt) E.load(*fmt), E.shape(*fmt, et);
            Var elem;
            elem.data().assign(et->size, 0);
            E.img = &elem;
            if (fmt) E.build(0, et, E.doc.root);
            else E.build_blob(et);
            u32 at = base + u32(k) * et->size;
            std::memcpy(img->data().data() + at, elem.data().data(), et->size);
            for (Var::Reloc r : elem.relocs()) {
                r.offset += at;
                img->relocs().push_back(r);
            }
        }
        finish(g, t);
        return g;
    }
    String found;
    for (const String& b : bases)
        if (found.empty() && load_file_exists(b + rel)) found = b + rel;
    if (found.empty()) fatal(lit, "'{}' file not found", rel);
    auto key_of = [&](Type* t) {
        Type* e = t;
        while (e->kind == TypeKind::Array) e = e->base;
        return found + (lax ? "|lax|" : "|strict|") + Types::str(t) + "|"
             + std::to_string(reinterpret_cast<uptr>(Types::unqual(e)));
    };
    String early_key;
    if (is_const && !into) {
        early_key = is_auto ? found + (lax ? "|lax|" : "|strict|") + (cxx() ? "auto" : "auto c")
                            : "declared|" + key_of(Types::unqual(ty));
        if (auto it = state.shared.find(early_key); it != state.shared.end() && it->second) return copy_of(it->second);
    }
    LoadFile* lf = read_file(found);
    const Plugin::Plugin* fmt = format_of(found);
    Loader L(*this, state, call.loc(), String(interner().name(name)), lf, lax);
    if (fmt) L.load(*fmt);
    Type* t = Types::unqual(ty);
    if (is_auto) {
        String key = found + "|" + (fmt ? fmt->name : "other") + (cxx() ? "|c++" : "|c");
        Type*& inferred = state.auto_types[key];
        if (!inferred && fmt) inferred = L.infer_hook(*fmt);
        if (!inferred) {
            if (fmt) {
                if (!cxx() && L.nodes[L.doc.root].k == DK::Arr) {
                    String up = fmt->name;
                    for (char& c : up) c = char(c >= 'a' && c <= 'z' ? c - 'a' + 'A' : c);
                    fatal(L.at, "auto: a C __load of a {} array needs a declared type", up);
                }
                inferred = L.materialize(L.infer(L.doc.root));
            } else if (!cxx())
                fatal(L.at, "auto: a C __load of a binary file needs a declared type (unsigned char[])");
            else inferred = L.std_template("span", {{Types::qual(uchar_type, Type::cv_const), 0}});
        }
        t = inferred;
    }
    L.validate(t);
    Loader::TC tc = L.classify(t);
    i64 n_data = -1;
    if (!fmt) n_data = i64(lf->bytes.size());
    else {
        L.shape(*fmt, t);
        const DNode& r = L.nodes[L.doc.root];
        if (r.k == DK::Arr) n_data = r.n;
        if ((r.k == DK::Str || r.k == DK::Raw) && tc == Loader::TC::CharArr) n_data = r.n + 1;
    }
    if (t->kind == TypeKind::Array && t->count < 0) {
        if (n_data < 0) L.fail(0, "expected an array");
        t = array(t->base, n_data);
    }
    String share_key;
    if (is_const && !into) {
        share_key = key_of(t);
        if (Var* prev = state.shared[share_key]) return copy_of(state.shared[early_key] = prev);
    }
    Var* g = new_global(t);
    L.img = g;
    if (fmt) {
        usize strs = 0, bytes = 0;
        for (const DNode& v : L.nodes)
            if (v.k == DK::Str || v.k == DK::Raw) ++strs, bytes += v.n + 1;
        if (strs > 4096) {
            L.blob_string("");
            state.blob->data().reserve(state.blob->data().size() + bytes);
            L.blob_reserve(state.blob_count + strs);
            L.reloc_hint = strs;
        }
    }
    if (fmt) L.build(0, t, L.doc.root);
    else L.build_blob(t);
    finish(g, t);
    if (!share_key.empty()) state.shared[share_key] = state.shared[early_key] = g;
    return g;
}

}
}
