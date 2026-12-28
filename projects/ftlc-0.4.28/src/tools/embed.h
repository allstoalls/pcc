// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <stdexcept>

#include "../support/containers.h"

namespace Embed {

namespace fs = std::filesystem;

inline String read(const fs::path& path) {
    std::ifstream file(path, std::ios::binary);
    return String(std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>());
}

inline StringView trim(StringView text, StringView characters = " \t\n\r\f\v") {
    text.remove_prefix(std::min(text.find_first_not_of(characters), text.size()));
    return text.substr(0, text.find_last_not_of(characters) + 1);
}

inline bool digit(char c) { return c >= '0' && c <= '9'; }
inline bool word(char c) { return digit(c) || ((c | 32) >= 'a' && (c | 32) <= 'z') || c == '_'; }

inline String expand_marked_macros(StringView source) {
    struct Macro {
        String name;
        Vec<String> params;
        Vec<String> lines;
    };
    Vec<Macro> macros;
    Vec<StringView> lines = split(source, '\n');
    auto unescaped = [](StringView line) {
        line = trim(line, " \t\r");
        if (line.ends_with('\\')) line.remove_suffix(1);
        return String(line.substr(0, line.find_last_not_of(" \t\r") + 1));
    };
    auto substitute = [](StringView body, const Vec<String>& params, const Vec<String>& args) {
        String out;
        for (usize i = 0; i < body.size();) {
            char c = body[i];
            if (digit(c) || (c == '.' && i + 1 < body.size() && digit(body[i + 1]))) {
                usize j = i + 1;
                while (j < body.size()
                       && (word(body[j]) || body[j] == '.'
                           || ((body[j] == '+' || body[j] == '-')
                               && ((body[j - 1] | 32) == 'e' || (body[j - 1] | 32) == 'p'))))
                    ++j;
                out.append(body.substr(i, j - i));
                i = j;
            } else if (word(c)) {
                usize j = i;
                while (j < body.size() && word(body[j]))
                    ++j;
                StringView w = body.substr(i, j - i);
                usize k = 0;
                while (k < params.size() && params[k] != w)
                    ++k;
                out.append(k < params.size() ? StringView(args[k]) : w);
                i = j;
            } else if (c == '#' && i + 1 < body.size() && body[i + 1] == '#') {
                while (!out.empty() && (out.back() == ' ' || out.back() == '\t'))
                    out.pop_back();
                i += 2;
                while (i < body.size() && (body[i] == ' ' || body[i] == '\t'))
                    ++i;
            } else {
                out.push_back(c);
                ++i;
            }
        }
        return out;
    };
    auto parse_list = [](StringView text) {
        Vec<String> items;
        for (StringView item : split(text, ','))
            items.emplace_back(trim(item));
        return items;
    };
    String out;
    for (usize i = 0; i < lines.size(); ++i) {
        StringView line = lines[i];
        if (trim(line) == "//@expand" && i + 1 < lines.size() && lines[i + 1].starts_with("#define ")) {
            StringView def = lines[++i].substr(8);
            usize open = def.find('('), close = def.find(')');
            if (open == def.npos || close == def.npos || close < open)
                throw std::runtime_error("//@expand: not a function-like macro");
            Macro m;
            m.name = String(trim(def.substr(0, open)));
            m.params = parse_list(def.substr(open + 1, close - open - 1));
            StringView first = def.substr(close + 1);
            bool more = trim(first, " \t\r").ends_with('\\');
            if (String body = unescaped(first); !body.empty()) m.lines.push_back(std::move(body));
            while (more && i + 1 < lines.size()) {
                StringView next = lines[++i];
                more = trim(next, " \t\r").ends_with('\\');
                m.lines.push_back(unescaped(next));
            }
            macros.push_back(std::move(m));
            out += "\n";
            continue;
        }
        const Macro* use = nullptr;
        StringView t = trim(line);
        for (const Macro& m : macros)
            if (t.starts_with(m.name) && t.size() > m.name.size() && t[m.name.size()] == '(' && t.ends_with(')'))
                use = &m;
        if (!use) {
            out.append(line);
            if (i + 1 < lines.size()) out += "\n";
            continue;
        }
        Vec<String> args = parse_list(t.substr(use->name.size() + 1, t.size() - use->name.size() - 2));
        if (args.size() != use->params.size()) throw std::runtime_error("//@expand: wrong argument count for " + use->name);
        for (const String& body : use->lines)
            out += substitute(body, use->params, args) + "\n";
    }
    return out;
}

inline String library_text(const fs::path& path, StringView os = "") {
    std::error_code error;
    if (!fs::is_directory(path, error)) return read(path);
    String text;
    String order = read(path / "order.txt");
    for (StringView line : split(order, '\n')) {
        line = trim(line, " \t\r");
        if (line.empty() || line.starts_with('#')) continue;
        usize space = line.find(' ');
        if (space != StringView::npos && trim(line.substr(space)) != os) continue;
        fs::path part = path / line.substr(0, space);
        if (!fs::is_regular_file(part, error)) throw std::runtime_error((path / "order.txt").string() + ": no file " + String(line));
        text += read(part);
    }
    if (text.empty()) throw std::runtime_error(path.string() + ": no parts (order.txt)");
    return text;
}

inline fs::path library_source(const fs::path& rt, StringView name, StringView ext) {
    std::error_code error;
    return fs::is_directory(rt / name, error) ? rt / name : rt / (String(name) + String(ext));
}

inline String runtime_text(const fs::path& runtime, StringView arch, StringView os) {
    fs::path rt = runtime.parent_path();
    String family(arch.starts_with("wasm") ? "wasm" : arch);
    auto part = [](const fs::path& path) {
        std::error_code error;
        return fs::is_regular_file(path, error) ? read(path) : String();
    };
    return part(rt / "os" / (String(os) + "_sys.h")) + library_text(runtime, os) + part(rt / "arch" / (family + ".c"))
           + (os != "linux" && os != "wasi" ? part(rt / "os" / "linux.c") : String())
           + part(rt / "os" / (String(os) + ".c"));
}

inline String strip_comments(StringView s) {
    String out;
    out.reserve(s.size());
    for (usize i = 0; i < s.size();) {
        char c = s[i];
        if (c == '/' && s.substr(i, 3) == "//@") {
            usize end = std::min(s.find('\n', i), s.size());
            out += s.substr(i, end - i), i = end;
        } else if (c == '/' && i + 1 < s.size() && s[i + 1] == '/') {
            for (i = std::min(s.find('\n', i), s.size()); s[i - 1] == '\\' && i < s.size();)
                out += '\n', i = std::min(s.find('\n', i + 1), s.size());
        } else if (c == '/' && i + 1 < s.size() && s[i + 1] == '*') {
            usize end = s.find("*/", i + 2);
            end = end == StringView::npos ? s.size() : end + 2;
            bool notice = s.substr(i, end - i).contains("SPDX-License-Identifier:");
            for (; i < end; ++i)
                out += notice || s[i] == '\n' ? s[i] : ' ';
        } else if (c == '"' && i && s[i - 1] == 'R') {
            usize open = s.find('(', i);
            String close = ")" + String(s.substr(i + 1, open - i - 1)) + "\"";
            usize end = std::min(s.find(close, open), s.size() - close.size()) + close.size();
            out += s.substr(i, end - i), i = end;
        } else if (c == '"' || c == '\'') {
            usize start = i;
            while (start && word(s[start - 1]))
                --start;
            bool separator = c == '\'' && start < i && digit(s[start]);
            usize end = i + 1;
            if (!separator) {
                for (; end < s.size() && s[end] != c && s[end] != '\n'; ++end)
                    end += s[end] == '\\';
                end = std::min(end + (end < s.size() && s[end] == c), s.size());
            }
            out += s.substr(i, end - i), i = end;
        } else {
            if (c == '\n')
                while (!out.empty() && (out.back() == ' ' || out.back() == '\t'))
                    out.pop_back();
            out += c, ++i;
        }
    }
    return out;
}

inline String runtime_embed(const fs::path& rt, StringView target) {
    StringView arch = target.substr(0, target.find('-')), os = target.substr(target.find('-') + 1);
    String text = "namespace Ftl {\n";
    u64 hash = 1469598103934665603ull;
    constexpr u64 prime = 1099511628211ull;
    for (StringView name : {"runtime_source", "prelude_source"}) {
        bool runtime = name == "runtime_source";
        fs::path path = library_source(rt, runtime ? "runtime" : "prelude", runtime ? ".c" : ".hpp");
        String source = strip_comments(expand_marked_macros(runtime ? runtime_text(path, arch, os) : library_text(path, os)));
        if (source.find(")FTLRT\"") != String::npos) throw std::runtime_error(path.string() + " contains the raw-string terminator");
        if (!runtime) hash *= prime;
        for (char c : source) hash = (hash ^ static_cast<u8>(c)) * prime;
        String n(name);
        text += "extern const unsigned long long " + n + "_size;\nconst unsigned long long " + n + "_size = "
                + std::to_string(source.size()) + "ULL;\n";
        text += "extern const char* const " + n + ";\nconst char* const " + n + " = R\"FTLRT(";
        text += source;
        text += ")FTLRT\";\n";
    }
    text += "extern const unsigned long long lib_source_hash;\nconst unsigned long long lib_source_hash = "
            + std::to_string(hash) + "ULL;\n}\n";
    return text;
}

inline String rtmemo(const fs::path& dir, String* summary = nullptr) {
    std::map<String, std::map<String, String>> seen;
    String digest;
    std::set<String> names;
    std::error_code error;
    for (auto it = fs::recursive_directory_iterator(dir, error); !error && it != fs::recursive_directory_iterator();
         it.increment(error)) {
        if (!it->is_regular_file(error)) continue;
        String name = it->path().filename().string();
        if (name == "digest") digest = read(it->path());
        if (name.starts_with("name-")) names.insert(name.substr(5));
        if (name.size() != 65 || name[32] != '.') continue;
        auto& codes = seen[name.substr(0, 32)];
        if (auto [code, fresh] = codes.try_emplace(name.substr(33)); fresh) code->second = read(it->path());
    }
    String entries, bytes;
    std::map<StringView, usize> placed;
    usize n = 0, dropped = 0;
    for (auto& [k, codes] : seen) {
        if (codes.size() != 1) {
            ++dropped;
            continue;
        }
        const String& code = codes.begin()->second;
        auto [at, fresh] = placed.try_emplace(code, bytes.size());
        if (fresh) bytes += code;
        entries += "{0x" + k.substr(16) + "ull, 0x" + k.substr(0, 16) + "ull, " + std::to_string(at->second) + ", "
                   + std::to_string(code.size()) + "},\n";
        ++n;
    }
    String text = "// Generated by the embed tool: the runtime memo.\nconstexpr char rtmemo_digest[] = \"" + digest
                  + "\";\nconstexpr usize rtmemo_count = " + std::to_string(n) + ";\nconstexpr RtMemoEntry rtmemo_entries["
                  + std::to_string(std::max<usize>(n, 1)) + "] = {\n" + entries + "};\nconstexpr usize rtmemo_name_count = "
                  + std::to_string(names.size()) + ";\nconstexpr u64 rtmemo_names["
                  + std::to_string(std::max<usize>(names.size(), 1)) + "] = {\n";
    for (const String& name : names) text += "0x" + name + "ull,\n";
    text += "};\nconstexpr char rtmemo_bytes[] =\n\"";
    for (usize i = 0; i < bytes.size(); ++i) {
        auto c = static_cast<unsigned char>(bytes[i]);
        if (c >= 0x20 && c < 0x7f && c != '\\' && c != '"' && c != '?') text += static_cast<char>(c);
        else text += {'\\', char('0' + (c >> 6)), char('0' + ((c >> 3) & 7)), char('0' + (c & 7))};
        if (i % 96 == 95) text += "\"\n\"";
    }
    text += "\";\n";
    if (summary)
        *summary = std::to_string(n) + " functions (" + std::to_string(placed.size()) + " codes, " + std::to_string(bytes.size())
                   + " bytes; " + std::to_string(dropped) + " keys with two codes left out)";
    return text;
}

}
