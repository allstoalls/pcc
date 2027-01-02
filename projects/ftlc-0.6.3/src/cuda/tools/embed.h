// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "../../tools/embed.h"

namespace Embed {

struct CudaExport {
    String name, result, outside, inside, args, pointers;
    bool by_value = false, returns = false;
    [[nodiscard]] String symbol() const { return by_value ? "__ftl_ref_" + name : name; }
};
inline Vec<CudaExport> cuda_exports(const fs::path& dir) {
    static constexpr StringView classes[] = {
        "dim3", "cudaExtent", "cudaPos", "cudaPitchedPtr", "cudaChannelFormatDesc", "cudaIpcMemHandle_t",
        "cudaIpcEventHandle_t", "cudaMemAccessDesc", "cudaMemLocation", "cudaMemPoolProps", "cudaUUID_t",
        "CUuuid", "CUipcMemHandle", "CUipcEventHandle", "CUmemLocation", "CUmemPoolProps",
        "cudaPitchedPtr_st", "cudaExternalMemoryHandleDesc", "cudaGraphEdgeData",
    };
    Vec<CudaExport> all;
    for (const char* name : {"__ftl_cuda_finish", "__ftl_cuda_fresh"}) all.push_back({name, "void", "", "", "", ""});
    bool block = false;
    int depth = 0;
    auto braces = [](StringView line) {
        int d = 0;
        for (usize i = 0; i < line.size(); ++i)
            if (line[i] == '"' || line[i] == '\'') {
                for (const char q = line[i++]; i < line.size() && line[i] != q; ++i) i += line[i] == '\\';
            } else if (line[i] == '/' && i + 1 < line.size() && line[i + 1] == '/') break;
            else d += (line[i] == '{') - (line[i] == '}');
        return d;
    };
    String source = read(dir / "runtime.cpp") + read(dir / "nvrtc_impl.h");
    for (usize at = 0, next; at < source.size(); at = next) {
        next = std::min(source.find('\n', at), source.size() - 1) + 1;
        StringView line = StringView(source).substr(at, next - at - 1);
        if (line == "extern \"C\" {") {
            block = true, depth = 0;
            continue;
        }
        if (block && (depth += braces(line)) < 0) block = false;
        if (!block || line.empty() || !word(line[0]) || line.starts_with("static ") || line.starts_with("template"))
            continue;
        usize open = line.find('('), start = open;
        if (open == StringView::npos || line.ends_with(';')) continue;
        while (start && word(line[start - 1])) --start;
        CudaExport e;
        e.name = String(line.substr(start, open - start)), e.result = String(trim(line.substr(0, start)));
        if (e.result.starts_with("struct ")) e.result.erase(0, 7);
        if (!e.name.starts_with("cu") && !e.name.starts_with("nvrtc") && !e.name.starts_with("__")) continue;
        usize close = at + open + 1;
        for (int depth = 1; close < source.size(); ++close)
            if (depth += (source[close] == '(') - (source[close] == ')'); !depth) break;
        String parameters = source.substr(at + open + 1, close - at - open - 1);
        for (StringView p : split(parameters, ',')) {
            p = trim(p);
            if (p.empty() || p == "void") continue;
            p = trim(p.substr(0, p.find('=')));
            if (p.starts_with("struct ")) p = p.substr(7);
            usize n = p.size();
            while (n && word(p[n - 1])) --n;
            StringView type = trim(p.substr(0, n));
            String name(p.substr(n));
            if (type.empty() || name.empty() || name == "int") type = p, name = "p" + std::to_string(e.args.size());
            StringView bare = type.starts_with("const ") ? type.substr(6) : type;
            bool value = std::ranges::find(classes, bare) != std::end(classes);
            StringView comma = e.args.empty() ? "" : ", ";
            e.by_value |= value;
            e.outside += String(comma) + String(type) + " " + name;
            e.inside += String(comma) + String(type) + (value ? "* " : " ") + name;
            e.args += String(comma) + (value ? "*" : "") + name;
            e.pointers += String(comma) + (value ? "&" : "") + name;
        }
        if (std::ranges::find(classes, e.result) != std::end(classes)) {
            StringView comma = e.args.empty() ? "" : ", ";
            e.by_value = e.returns = true;
            e.inside = e.result + "* result" + String(comma) + e.inside;
            e.pointers = "&result" + String(comma) + e.pointers;
        }
        all.push_back(std::move(e));
    }
    return all;
}
inline String cuda_export_list(const Vec<CudaExport>& all) {
    String out;
    for (const CudaExport& e : all)
        if (e.by_value)
            out += "extern \"C\" " + (e.returns ? "void" : e.result) + " " + e.symbol() + "(" + e.inside + ") { "
                + (e.returns ? "*result = " : "return ") + e.name + "(" + e.args + "); }\n";
    out += "asm(\".text\\n.globl __ftl_cuda_entries\\n__ftl_cuda_entries:\\n\"\n";
    for (const CudaExport& e : all) out += "\"jmp " + e.symbol() + "\\n\"\n";
    return out + ");\n";
}
inline String cuda_stubs(const Vec<CudaExport>& all) {
    String out, driver;
    for (const CudaExport& e : all)
        if (e.by_value) {
            String& text = e.name.starts_with("cu") && !e.name.starts_with("cuda") ? driver : out;
            text += "extern \"C\" " + (e.returns ? "void" : e.result) + " " + e.symbol() + "(" + e.inside + ");\n";
            text += "extern \"C\" " + e.result + " " + e.name + "(" + e.outside + ") { "
                + (e.returns ? e.result + " result; " : "return ") + e.symbol() + "(" + e.pointers + ");"
                + (e.returns ? " return result;" : "") + " }\n";
        }
    out += "#if defined(__FTL_LOOKS_UP__) || defined(__FTL_NAMES_CUIPC__)\n#include <cuda.h>\n" + driver
        + "#endif\n#undef __FTL_NAMES_CUIPC__\n#undef __FTL_LOOKS_UP__\n";
    return out + "asm(\"# ftl stubs\\n\");\n";
}
inline String cuda_stub_names(const Vec<CudaExport>& all) {
    String out;
    for (const CudaExport& e : all) out += e.symbol() + "\n";
    return out;
}

inline String cuda_image(const fs::path& low, const fs::path& high) {
    auto u = [](const String& s, usize at, int n) {
        u64 v = 0;
        for (int k = n; k--;) v = v << 8 | static_cast<u8>(s.at(at + static_cast<usize>(k)));
        return v;
    };
    struct Memory {
        u64 base, size, entry, text;
        String bytes;
    };
    auto load = [&](const fs::path& path) {
        String elf = read(path);
        if (!elf.starts_with("\x7f" "ELF")) throw std::runtime_error(path.string() + ": not a program");
        Memory m{~u64{0}, 0, u(elf, 24, 8), 0, {}};
        u64 at = u(elf, 32, 8), n = u(elf, 56, 2);
        for (u64 k = 0; k < n; ++k, at += 56) {
            if (u(elf, at, 4) != 1) continue;
            u64 off = u(elf, at + 8, 8), addr = u(elf, at + 16, 8), file = u(elf, at + 32, 8), mem = u(elf, at + 40, 8);
            if (m.base == ~u64{0}) m.base = addr, m.text = mem;
            if (file) {
                m.bytes.resize(addr - m.base, '\0');
                m.bytes += elf.substr(off, file);
            }
            m.size = addr + mem - m.base;
        }
        return m;
    };
    Memory a = load(low), b = load(high);
    if (b.base - a.base != 0x10000000 || a.bytes.size() != b.bytes.size())
        throw std::runtime_error("the two images do not match");
    String moves, head;
    u64 count = 0, last = 0;
    for (usize k = 0; k < a.bytes.size(); ++k) {
        if (a.bytes[k] == b.bytes[k]) continue;
        if (k < 3 || static_cast<u8>(b.bytes[k] - a.bytes[k]) != 0x10)
            throw std::runtime_error("the two images differ in more than addresses");
        u64 step = k - 3 - last;
        last = k - 3, ++count;
        for (; step >= 128; step >>= 7) moves += static_cast<char>(step | 128);
        moves += static_cast<char>(step);
    }
    auto put = [&](u64 v, int n) { for (; n--; v >>= 8) head += static_cast<char>(v); };
    const usize marks = a.bytes.find("ftlc-cuda-marks!");
    if (marks == String::npos) throw std::runtime_error("the image has no marks");
    put(a.base, 8), put(a.size, 8), put(a.bytes.size(), 8), put(a.entry, 8), put(a.text, 8);
    put(count, 4), put(moves.size(), 4);
    put((72 + moves.size() + 15) & ~usize{15}, 8);
    for (usize lea_end : {marks - 8, marks - 1})
        put(a.base + lea_end + static_cast<u64>(static_cast<i64>(static_cast<i32>(u(a.bytes, lea_end - 4, 4)))), 8);
    head += moves;
    while (head.size() % 16) head += '\0';
    return head + a.bytes;
}

struct HeaderPieces {
    struct Piece {
        u32 file, from, to;
        u32 lines;
        Vec<String> names, uses;
    };
    struct Macro {
        Vec<String> params;
        String body;
    };
    Vec<Piece> pieces;
    Vec<std::set<String>> words;
    std::map<String, Macro> macros;

    static usize skip_string(StringView s, usize i) {
        char q = s[i];
        for (++i; i < s.size() && s[i] != q; ++i) i += s[i] == '\\';
        return std::min(i + 1, s.size());
    }
    static usize word_end(StringView s, usize i) {
        while (i < s.size() && word(s[i])) ++i;
        return i;
    }
    static usize blank_end(StringView s, usize i) {
        while (i < s.size() && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n')) ++i;
        return i;
    }
    static usize close(StringView s, usize i) {
        int depth = 0;
        while (i < s.size()) {
            char c = s[i];
            if (c == '"' || (c == '\'' && !(i && word(s[i - 1])))) {
                i = skip_string(s, i);
                continue;
            }
            ++i;
            if (c == '(' || c == '{' || c == '[') ++depth;
            if ((c == ')' || c == '}' || c == ']') && --depth == 0) return i;
        }
        throw std::runtime_error("CUDA header: a bracket is not closed: " + String(s.substr(0, 80)));
    }
    static usize close_angle(StringView s, usize i) {
        for (int depth = 0; i < s.size(); ++i) {
            if (s[i] == '(') i = close(s, i) - 1;
            else if (s[i] == '<') ++depth;
            else if (s[i] == '>' && --depth == 0) return i + 1;
        }
        return i;
    }
    static Vec<String> arguments(StringView s) {
        Vec<String> out;
        usize from = 0;
        for (usize i = 0; i <= s.size();) {
            if (i == s.size() || s[i] == ',') {
                out.emplace_back(trim(s.substr(from, i - from)));
                from = ++i;
            } else if (s[i] == '(' || s[i] == '{' || s[i] == '[') i = close(s, i);
            else if (s[i] == '"') i = skip_string(s, i);
            else ++i;
        }
        return out;
    }
    static String substitute(const Macro& d, const Vec<String>& args, StringView name) {
        String text;
        usize left = 0;
        StringView b = d.body;
        auto argument = [&](StringView n) -> const String* {
            for (usize k = 0; k < args.size(); ++k)
                if (d.params[k] == n || (d.params[k] == "..." && n == "__VA_ARGS__")) return &args[k];
            return nullptr;
        };
        for (usize k = 0; k < b.size();) {
            if (b[k] == '"') {
                usize z = skip_string(b, k);
                text += b.substr(k, z - k), k = z, left = text.size();
            } else if (word(b[k])) {
                usize z = word_end(b, k);
                const String* a = argument(b.substr(k, z - k));
                text += a ? StringView(*a) : b.substr(k, z - k), k = z, left = text.size();
            } else if (b.substr(k).starts_with("##")) {
                text.resize(left), k = blank_end(b, k + 2);
            } else if (b[k] == '#') {
                usize z = word_end(b, k + 1);
                const String* a = argument(b.substr(k + 1, z - k - 1));
                if (!a) throw std::runtime_error("CUDA header: # in " + String(name));
                text += "\"" + *a + "\"", k = z, left = text.size();
            } else {
                text += b[k];
                if (b[k++] != ' ') left = text.size();
            }
        }
        return text;
    }
    String expand(StringView s) {
        String out;
        for (usize i = 0; i < s.size();) {
            if (s[i] == '"') {
                usize e = skip_string(s, i);
                out += s.substr(i, e - i), i = e;
            } else if (word(s[i])) {
                usize e = word_end(s, i);
                String w(s.substr(i, e - i));
                auto m = macros.find(w);
                usize open = blank_end(s, e);
                if (m == macros.end() || open >= s.size() || s[open] != '(') {
                    out += w, i = e;
                    continue;
                }
                usize end = close(s, open);
                Vec<String> args = arguments(s.substr(open + 1, end - open - 2));
                const Macro& d = m->second;
                bool rest = !d.params.empty() && d.params.back() == "...";
                if (rest && args.size() + 1 == d.params.size()) args.emplace_back();
                if (rest)
                    while (args.size() > d.params.size()) {
                        String last = args.back();
                        args.pop_back(), args.back() += ", " + last;
                    }
                if (args.size() != d.params.size())
                    throw std::runtime_error("CUDA header: wrong argument count for " + w);
                out += expand(substitute(d, args, w)), i = end;
            } else out += s[i++];
        }
        return out;
    }
    static bool common(StringView n) {
        static const std::set<String> all{
            "__attribute__", "__asm__", "alignas", "noexcept", "decltype", "sizeof", "operator", "__FTL_VDEF",
        };
        return all.contains(String(n));
    }
    static Vec<String> names_of(StringView s) {
        Vec<String> out;
        auto add = [&](StringView n) {
            if (!n.empty() && !digit(n[0]) && std::ranges::find(out, n) == out.end()) out.emplace_back(n);
        };
        usize i = 0;
        if (s.starts_with("#")) {
            i = blank_end(s, word_end(s, blank_end(s, 1)));
            add(s.substr(i, word_end(s, i) - i));
            return out;
        }
        bool type = false, is_typedef = false, is_enum = false, body = false;
        StringView last, first_tag;
        for (; i < s.size();) {
            char c = s[i];
            if (c == '"') i = skip_string(s, i);
            else if (word(c)) {
                usize e = word_end(s, i), n = blank_end(s, e);
                StringView w = s.substr(i, e - i);
                i = e;
                if (w == "template" && n < s.size() && s[n] == '<') {
                    i = close_angle(s, n);
                    continue;
                }
                if (w == "operator") return {};
                if (common(w)) {
                    if (n < s.size() && s[n] == '(') i = close(s, n);
                    continue;
                }
                if (w == "typedef") { is_typedef = true; continue; }
                if (w == "struct" || w == "class" || w == "union" || w == "enum") {
                    type = true, is_enum = w == "enum";
                    continue;
                }
                if (type && first_tag.empty()) first_tag = w;
                usize a = n;
                if (a < s.size() && s[a] == '<' && !type) {
                    int depth = 0;
                    for (; a < s.size() && s[a] != '(' && s[a] != ';'; ++a) {
                        depth += (s[a] == '<') - (s[a] == '>');
                        if (!depth) break;
                    }
                    a = blank_end(s, a + 1);
                }
                if (a < s.size() && s[a] == '(' && !(type && body)) {
                    if (is_typedef) {
                        usize b = a + 1;
                        while (b < s.size() && !word(s[b])) ++b;
                        add(s.substr(b, word_end(s, b) - b));
                        return out;
                    }
                    add(w);
                    return out;
                }
                if (n < s.size() && (s[n] == '=' || (s[n] == ';' && !is_typedef)) && !type) {
                    add(w);
                    return out;
                }
                last = w;
            } else if (c == '{') {
                usize e = close(s, i);
                if (!type) return {};
                body = true;
                if (is_enum)
                    for (const String& a : arguments(s.substr(i + 1, e - i - 2)))
                        add(StringView(a).substr(0, word_end(a, 0)));
                last = {};
                i = e;
            } else if (c == '(') {
                if (is_typedef) {
                    usize b = i + 1;
                    while (b < s.size() && !word(s[b])) ++b;
                    add(s.substr(b, word_end(s, b) - b));
                    return out;
                }
                i = close(s, i);
            } else ++i;
        }
        if (type && (!is_typedef || body)) add(first_tag);
        if (is_typedef || type) add(last);
        return out;
    }
    static void add_library_names(Vec<String>& names) {
        static const Vec<String> hyperbolic{
            "sinh", "cosh", "tanh", "asinh", "acosh", "atanh", "expm1", "log1p", "log10",
        };
        static const std::map<String, Vec<String>> used_by{
            {"sin", {"sincos", "random", "polar", "lgamma", "tgamma"}},
            {"cos", {"sincos", "random", "polar", "lgamma", "tgamma"}},
            {"log1p", {"random", "tgamma"}},
            {"log", {"random", "logb", "lgamma", "tgamma"}},
            {"frexp", {"pow", "exp", "log", "logb"}},
            {"exp", {"tanh", "cosh", "erf", "erfc", "random", "tgamma"}},
            {"hypot", {"abs", "complex"}},
            {"fabs", {"abs"}},
            {"sqrt", {"random"}},
            {"floor", {"random"}},
            {"tan", {"random"}},
            {"pow", {"random"}},
            {"lgamma", {"random"}},
            {"ilogb", {"logb"}},
            {"remquo", {"remainder"}},
            {"round", {"erf", "erfc", "erfcx", "lgamma", "tgamma"}},
            {"__ftl_divlu",
             {"__int128", "__uint128_t", "__int128_t", "fmod", "remainder", "remquo"}}};
        auto used = [&](const Vec<String>& others) {
            for (const String& by : others) names.push_back(by), names.push_back(by + "f");
        };
        for (usize k = 0, n = names.size(); k < n; ++k)
            for (StringView prefix : {"__ftl_dev_", "__ftl_fast_"}) {
                if (!names[k].starts_with(prefix)) continue;
                String plain = names[k].substr(prefix.size());
                names.push_back(plain);
                const bool is_float = plain.ends_with('f') && plain != "erf" && plain != "modf";
                names.push_back(is_float ? plain.substr(0, plain.size() - 1) : plain + "f");
                if (is_float) plain.pop_back();
                if (auto u = used_by.find(plain); u != used_by.end()) used(u->second);
                if (plain == "round" || std::ranges::contains(hyperbolic, plain)) used(hyperbolic);
            }
    }
    void add_piece(u32 file, StringView s, usize from, usize to, bool keep) {
        StringView t = s.substr(from, to - from);
        const u32 lines = static_cast<u32>(std::ranges::count(t, '\n'));
        Piece p{file, static_cast<u32>(from), static_cast<u32>(to), lines, {}, {}};
        if (!keep) p.names = names_of(t);
        for (const String& n : p.names)
            if (t.starts_with(n + "(") && s.contains("#define " + n + "("))
                throw std::runtime_error("CUDA header: what " + n + "(...) declares has no name here");
        if (std::ranges::find(p.names, "static_assert") != p.names.end())
            throw std::runtime_error("CUDA header: a static_assert belongs in runtime.cpp");
        std::set<String> seen;
        for (usize i = 0; i < t.size();) {
            if (t[i] == '"') i = skip_string(t, i);
            else if (word(t[i])) {
                usize e = word_end(t, i);
                String w(t.substr(i, e - i));
                if (!digit(w[0]) && seen.insert(w).second && std::ranges::find(p.names, w) == p.names.end())
                    p.uses.push_back(w);
                i = e;
            } else ++i;
        }
        add_library_names(p.names);
        pieces.push_back(std::move(p));
    }
    void cut(u32 file, StringView s) {
        if (s.contains("/*") || s.contains("*/")) throw std::runtime_error("CUDA header: a comment is left");
        auto piece = [&](usize from, usize to, bool keep) { add_piece(file, s, from, to, keep); };
        for (usize i = 0; (i = blank_end(s, i)) < s.size();) {
            usize from = i;
            if (!pieces.empty() && pieces.back().file == file) {
                Piece& last = pieces.back();
                last.lines = static_cast<u32>(std::ranges::count(s.substr(last.from, i - last.from), '\n'));
                last.to = static_cast<u32>(i);
            }
            if (s[i] == '#') {
                while (i < s.size() && !(s[i] == '\n' && s[i - 1] != '\\')) ++i;
                StringView d = s.substr(blank_end(s, from + 1));
                piece(from, i, !d.starts_with("define") && !d.starts_with("undef __"));
                continue;
            }
            StringView t = s.substr(i);
            if (t.starts_with("extern \"C\" {") || t.starts_with("}") || t.starts_with("namespace ")
                || t.starts_with("inline namespace ")) {
                i += t.find_first_of("{};") + 1;
                piece(from, i, true);
                continue;
            }
            bool value = false, type = false;
            StringView before;
            for (bool more = true; more && i < s.size();) {
                char c = s[i];
                if (word(c)) {
                    usize e = word_end(s, i);
                    StringView w = s.substr(i, e - i);
                    type |= w == "struct" || w == "class" || w == "union" || w == "enum" || w == "typedef";
                    before = w, i = w == "template" ? close_angle(s, e) : e;
                } else if (c == '"') i = skip_string(s, i);
                else if (c == '(' || c == '[') i = close(s, i), type &= common(before);
                else if (c == '{') i = close(s, i), more = value || type;
                else if (c == ';') ++i, more = false;
                else value |= c == '=', ++i;
            }
            piece(from, i, false);
        }
    }
    String prepare(StringView source) {
        String out;
        Vec<String> own;
        for (usize i = 0; i < source.size();) {
            usize e = i;
            while (e < source.size() && !(source[e] == '\n' && (!e || source[e - 1] != '\\'))) ++e;
            StringView line = source.substr(i, e - i);
            if (line.starts_with("#define __FTL_") && line.substr(8, word_end(line, 8) - 8).size() + 8 < line.size()
                && line[word_end(line, 8)] == '(') {
                usize open = word_end(line, 8), shut = line.find(')');
                String name(line.substr(8, open - 8));
                if ((source.find("#undef " + name + "\n") != StringView::npos || name.starts_with("__FTL_PTX")
                     || name.starts_with("__FTL_SURF_") || name.starts_with("__FTL_T_"))
                    && name != "__FTL_DEF" && name != "__FTL_DEV" && name != "__FTL_VDEF") {
                    Macro m;
                    m.params = arguments(line.substr(open + 1, shut - open - 1));
                    for (char c : line.substr(shut + 1)) if (c != '\\') m.body += c;
                    macros[name] = std::move(m);
                    if (!name.starts_with("__FTL_PTX")) {
                        own.push_back(name), i = std::min(e + 1, source.size());
                        continue;
                    }
                }
            }
            if (line.starts_with("#undef __FTL_") && std::ranges::find(own, line.substr(7)) != own.end()) {
                i = std::min(e + 1, source.size());
                continue;
            }
            auto m = macros.find(String(line.substr(0, word_end(line, 0))));
            if (m != macros.end() && word_end(line, 0) < line.size() && line[word_end(line, 0)] == '(') {
                usize shut = close(source, i + word_end(line, 0));
                out += expand(source.substr(i, shut - i)) + "\n";
                i = shut;
                while (i < source.size() && source[i] == ' ') ++i;
                if (i < source.size() && source[i] == '\n') ++i;
                continue;
            }
            const bool uses_own = !line.starts_with("#")
                && std::ranges::any_of(own, [&](const String& name) { return line.contains(name + "("); });
            out += uses_own ? expand(line) : String(line), out += '\n', i = std::min(e + 1, source.size());
        }
        for (const String& name : own)
            if (out.contains(name + "("))
                throw std::runtime_error("CUDA header: " + name + " is not at the start of a line");
        return out;
    }
    static void add_words(StringView s, std::set<String>& to) {
        for (usize i = 0; i < s.size();)
            if (s[i] == '"') i = skip_string(s, i);
            else if (word(s[i])) {
                usize e = word_end(s, i);
                to.emplace(s.substr(i, e - i)), i = e;
            } else ++i;
    }
    static std::set<String> pasted(StringView source) {
        std::map<String, Vec<Macro>> known;
        std::set<String> out;
        auto calls = [&](auto& self, StringView s) -> void {
            for (usize i = 0; i < s.size();) {
                if (s[i] == '"') {
                    i = skip_string(s, i);
                    continue;
                }
                if (!word(s[i])) {
                    ++i;
                    continue;
                }
                const usize e = word_end(s, i);
                const auto m = known.find(String(s.substr(i, e - i)));
                i = e;
                if (m == known.end() || e >= s.size() || s[e] != '(') continue;
                const Vec<String> args = arguments(s.substr(e + 1, close(s, e) - e - 2));
                for (const Macro& d : m->second) {
                    if (d.params.size() != args.size()) continue;
                    const String text = substitute(d, args, m->first);
                    add_words(text, out), self(self, text);
                }
            }
        };
        for (usize i = 0; i < source.size();) {
            usize e = i;
            if (source[i] != '#') {
                e = std::min(source.find("\n#", i), source.size());
                calls(calls, source.substr(i, e - i));
            } else {
                while (e < source.size() && !(source[e] == '\n' && source[e - 1] != '\\')) ++e;
                const StringView line = source.substr(i, e - i);
                const usize open = line.starts_with("#define ") ? word_end(line, 8) : line.size();
                if (line.starts_with("#undef ")) known.erase(String(line.substr(7, word_end(line, 7) - 7)));
                if (open < line.size() && line[open] == '(') {
                    const usize shut = line.find(')');
                    Macro m{arguments(line.substr(open + 1, shut - open - 1)), {}};
                    for (char c : line.substr(shut + 1)) if (c != '\\') m.body += c;
                    if (m.body.contains("##")
                        || std::ranges::any_of(known, [&](const auto& k) { return m.body.contains(k.first + "("); }))
                        known[String(line.substr(8, open - 8))].push_back(std::move(m));
                }
            }
            i = e + 1;
        }
        return out;
    }
    [[nodiscard]] String tables(const Vec<String>& roots) const {
        std::set<String> named, wanted_names;
        for (const Piece& p : pieces) {
            named.insert(p.names.begin(), p.names.end());
            for (const Vec<String>* v : {&p.names, &p.uses})
                for (const String& w : *v)
                    if (w.starts_with("__ftl_dev_") || w.starts_with("__ftl_fast_")) wanted_names.insert(w);
        }
        for (const String& w : wanted_names)
            if (!named.contains(w) && !w.ends_with("_")) throw std::runtime_error("CUDA header: no piece names " + w);
        std::map<String, u32> ids;
        for (const Piece& p : pieces)
            for (const String& n : p.names) ids.try_emplace(n, static_cast<u32>(ids.size()));
        auto list = [](StringView type, StringView name, const Vec<u32>& v) {
            String t = "static const " + String(type) + " " + String(name) + "[] = {";
            for (usize k = 0; k < v.size(); ++k) t += (k % 32 ? "" : "\n") + std::to_string(v[k]) + ",";
            return t + "0};\n";
        };
        Vec<Vec<u32>> of(ids.size());
        Vec<u32> uses, ends, places, by_name, name_at, wanted, file_uses, file_uses_at{0};
        for (const std::set<String>& w : words) {
            for (const String& n : w)
                if (auto it = ids.find(n); it != ids.end()) file_uses.push_back(it->second);
            file_uses_at.push_back(static_cast<u32>(file_uses.size()));
        }
        for (u32 k = 0; k < pieces.size(); ++k) {
            const Piece& p = pieces[k];
            for (const String& n : p.names) of[ids[n]].push_back(k);
            for (const String& n : p.uses)
                if (auto it = ids.find(n); it != ids.end()) uses.push_back(it->second);
            for (u32 v : {p.file, p.from, p.to, static_cast<u32>(uses.size()), u32(p.names.empty()), p.lines})
                places.push_back(v);
        }
        for (const Vec<u32>& v : of) {
            name_at.push_back(static_cast<u32>(by_name.size()));
            by_name.insert(by_name.end(), v.begin(), v.end());
        }
        name_at.push_back(static_cast<u32>(by_name.size()));
        for (const String& r : roots)
            if (auto it = ids.find(r); it != ids.end()) wanted.push_back(it->second);
        usize slots = 1;
        while (slots < ids.size() * 2) slots *= 2;
        Vec<u32> table(slots, 0);
        Vec<String> names(ids.size());
        for (const auto& [n, id] : ids) {
            names[id] = n;
            u64 h = 1469598103934665603ull;
            for (char c : n) h = (h ^ static_cast<u8>(c)) * 1099511628211ull;
            usize at = (h ^ h >> 32) & (slots - 1);
            while (table[at]) at = (at + 1) & (slots - 1);
            table[at] = id + 1;
        }
        String text = list("HeaderPiece", "piece_places", places) + list("unsigned short", "piece_uses", uses)
            + list("unsigned short", "piece_by_name", by_name) + list("unsigned short", "piece_name_at", name_at)
            + list("unsigned short", "piece_roots", wanted) + list("unsigned short", "piece_table", table)
            + list("unsigned short", "file_uses", file_uses) + list("unsigned", "file_uses_at", file_uses_at)
            + "static const char* const piece_names[] = {\n";
        if (ids.size() > 65000 || pieces.size() > 65000) throw std::runtime_error("too many pieces of CUDA headers");
        for (const String& n : names) text += "\"" + n + "\",";
        return text
            + "\"\"};\nconst HeaderPieces& header_pieces() {\n    static const HeaderPieces p{piece_places, piece_uses, "
              "piece_by_name, piece_name_at, piece_roots, piece_table, file_uses, file_uses_at, piece_names, "
            + std::to_string(pieces.size()) + ", " + std::to_string(ids.size()) + ", " + std::to_string(wanted.size())
            + ", " + std::to_string(slots) + "};\n    return p;\n}\n";
    }
};

inline String cuda_embed(const fs::path& dir) {
    std::vector<fs::path> files;
    std::error_code error;
    if (fs::is_directory(dir, error))
        for (const auto& entry : fs::recursive_directory_iterator(dir))
            if (entry.is_regular_file() && entry.path().extension() != ".md")
                files.push_back(entry.path().lexically_relative(dir));
    std::sort(files.begin(), files.end());
    String text = "namespace Ftl::Cuda {\nstatic const EmbeddedFile embedded_file_list[] = {\n";
    if (!files.empty()) files.push_back("stubs.inc"), files.push_back("stubs.names");
    HeaderPieces headers;
    std::map<String, String> prepared;
    static constexpr const char* piecewise[] = {
        "device_functions.h", "vector_types.h", "driver_types.h", "vector_functions.h", "cache_hints.h",
        "math_functions.h", "device_math.h", "channel_descriptor.h", "cuda_runtime_api.h", "cuda_runtime.h",
        "cuda_device_runtime_api.h", "warp_functions.h", "atomic_functions.h", "nv_atomic.h",
        "simd_functions.h", "texture_functions.h", "cuComplex.h", "cuda.h", "__ftl_cu_more.h", "thrust/detail/thrust.h", "thrust/detail/device.h",
        "thrust/detail/set.h", "thrust/detail/random.h", "cub/detail/util.h", "cub/detail/block.h",
        "cub/detail/device.h", "cub/detail/copy.h", "cub/detail/more.h", "cub/util_allocator.cuh",
    };
    for (const char* f : piecewise)
        if (fs::path p = fs::path("include") / f; fs::exists(dir / p, error))
            prepared[p.string()] = headers.prepare(strip_comments(read(dir / p)));
    headers.words.resize(files.size());
    for (const fs::path& file : files) {
        const bool in_pieces = prepared.contains(file.string());
        String source = file == "stubs.inc" ? cuda_stubs(cuda_exports(dir))
            : file == "stubs.names"         ? cuda_stub_names(cuda_exports(dir))
            : in_pieces                     ? prepared[file.string()]
                                            : strip_comments(read(dir / file));
        const usize number = static_cast<usize>(&file - files.data());
        if (file == "stubs.inc" || in_pieces) headers.cut(static_cast<u32>(number), source);
        else {
            if (*file.begin() == "include") headers.words[number] = HeaderPieces::pasted(source);
            HeaderPieces::add_words(source, headers.words[number]);
        }
        if (source.find(")FTLRT\"") != String::npos)
            throw std::runtime_error(file.string() + " contains the raw-string terminator");
        text += "{\"" + file.string() + "\", R\"FTLRT(" + source + ")FTLRT\", " + std::to_string(source.size())
            + "},\n";
    }
    Vec<String> roots{"__assert_fail", "__ftl_cuda_default_stream", "__ftl_managed_at", "copysign", "fma"};
    const fs::path src = dir / ".." / "..";
    for (const fs::path& p : {src / "cuda" / "front" / "cuda.cpp", src / "cuda" / "ptx" / "codegen.cpp",
                              src / "cuda" / "front" / "stubs.cpp"}) {
        String t = strip_comments(read(p));
        const bool all = p.filename() == "cuda.cpp";
        for (usize i = 0; i < t.size();)
            if (word(t[i])) {
                usize e = HeaderPieces::word_end(t, i);
                if (String w = t.substr(i, e - i); all || w.starts_with("__ftl_")) roots.push_back(w);
                i = e;
            } else ++i;
    }
    std::sort(roots.begin(), roots.end());
    roots.erase(std::unique(roots.begin(), roots.end()), roots.end());
    text += "{nullptr, nullptr, 0}};\n" + headers.tables(roots)
        + "const EmbeddedFile* embedded_files(usize* n) {\n    *n = " + std::to_string(files.size())
        + ";\n    return embedded_file_list;\n}\n}\n";
    return text;
}

void cuda_files(const fs::path& src, const fs::path& gen, auto write) {
    write(gen / "cuda_embed.cpp", cuda_embed(src / "cuda" / "rt"));
    write(gen / "cuda_exports.inc", cuda_export_list(cuda_exports(src / "cuda" / "rt")));
}
int cuda_image_files(char** argv, auto write) {
    const fs::path gen = argv[4];
    const String digest = read(gen / "ftlc_src_digest.h");
    write(gen / "cuda_image.bin", cuda_image(argv[2], argv[3]));
    write(gen / "cuda_image.inc",
          "constexpr char cuda_image_digest[] = " + digest.substr(digest.find('"'), 66) + ";\n"
          "constexpr unsigned char cuda_image_bytes[] = {\n#embed \"cuda_image.bin\"\n};\n");
    return 0;
}

inline String own_files(const fs::path& rt, std::initializer_list<const char*> folders) {
    std::map<String, String> files;
    for (const char* from : folders)
        for (const auto& entry : fs::recursive_directory_iterator(rt / from))
            if (entry.is_regular_file())
                files[entry.path().lexically_relative(rt).generic_string()] = strip_comments(read(entry.path()));
    String text = "// Generated by mkembed.\n#include \"support/own_files.h\"\nnamespace Ftl::Own {\n"
                  "static constexpr File carried[] = {\n";
    for (const auto& [name, source] : files) {
        if (source.contains(")FTLOWN\"")) throw std::runtime_error(name + " contains the raw-string terminator");
        text += "{\"" + name + "\", R\"FTLOWN(" + source + ")FTLOWN\", " + std::to_string(source.size()) + "},\n";
    }
    text += "};\nconst File* file(StringView path) {\n    if (!is_own(path)) return nullptr;\n"
            "    if (const File* f = cuda_file(path)) return f;\n"
            "    path.remove_prefix(root.size());\n    for (const File& f : carried)\n"
            "        if (path == f.name) return &f;\n    return nullptr;\n}\n}\n";
    return text;
}

inline fs::path cuda_rt(const fs::path& src, const fs::path& gen) {
    const fs::path out = gen / "rt";
    fs::remove_all(out);
    fs::create_directories(gen);
    fs::copy(src / "rt", out, fs::copy_options::recursive);
    for (const auto& entry : fs::recursive_directory_iterator(src / "rt")) {
        if (!entry.is_regular_file()) continue;
        const String text = read(entry.path());
        if (!names_build_marker(text)) continue;
        std::ofstream(out / entry.path().lexically_relative(src / "rt"), std::ios::binary | std::ios::trunc)
            << build_text(text, true, entry.path().string());
    }
    fs::copy(src / "cuda" / "core_rt", out, fs::copy_options::recursive | fs::copy_options::overwrite_existing);
    return out;
}

}
