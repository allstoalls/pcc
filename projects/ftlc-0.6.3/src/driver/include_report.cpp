// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "plugin/load.h"
#include "support/common.h"

namespace Ftl {

struct IncludeFile {
    String path;
    String text;
    bool header = false;
};
struct IncludeEdge {
    u32 parent, child;
    u32 line;
};

namespace Incl {

struct Tk {
    StringView text;
    u32 line, col;
    char kind;
    bool dir = false;
};

inline bool id_start(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_'; }

inline u32 scan_file(StringView s, Vec<Tk>& out, Vec<Pair<String, u32>>& sys) {
    u32 line = 1, lb_line = 1;
    usize lb = 0;
    bool line_start = true, dir = false;
    for (usize i = 0; i < s.size();) {
        char c = s[i];
        if (c == '\n') {
            ++line, ++i, line_start = true, dir = false;
            continue;
        }
        if (c == ' ' || c == '\t' || c == '\r') {
            ++i;
            continue;
        }
        if (c == '\\' && i + 1 < s.size() && s[i + 1] == '\n') {
            i += 2, ++line;
            continue;
        }
        if (c == '/' || c == '"' || c == '\'') {
            const char* t = Plugin::skip_cxx_token(s.data(), s.data() + i, s.data() + s.size());
            usize e = t ? usize(t - s.data()) : s.size();
            for (usize k = i; k < e; ++k) line += s[k] == '\n';
            if (e != i) {
                i = e;
                continue;
            }
        }
        if (c == '#' && line_start) {
            usize k = i + 1;
            while (k < s.size() && (s[k] == ' ' || s[k] == '\t')) ++k;
            if (s.substr(k, 7) == "include") {
                usize a = s.find_first_of("<\"\n", k + 7);
                if (a != StringView::npos && s[a] == '<') {
                    usize b = s.find('>', a);
                    if (b != StringView::npos) sys.push_back({String(s.substr(a + 1, b - a - 1)), line});
                }
                while (i < s.size() && s[i] != '\n') ++i;
                continue;
            }
            out.push_back({s.substr(i, 1), line, 0, '#', true});
            ++i;
            line_start = false, dir = true;
            continue;
        }
        line_start = false;
        if (id_start(c)) {
            usize e = i;
            while (e < s.size() && is_ident_char(s[e])) ++e;
            StringView w = s.substr(i, e - i);
            if (e < s.size() && s[e] == '"' && (w == "R" || w == "u8R" || w == "LR" || w == "uR" || w == "UR")) {
                i = e;
                continue;
            }
            if (lb_line != line) {
                usize nl = s.rfind('\n', i);
                lb = nl == StringView::npos ? 0 : nl + 1, lb_line = line;
            }
            out.push_back({w, line, u32(i - lb + 1), 'i', dir});
            i = e;
            continue;
        }
        if (c >= '0' && c <= '9') {
            usize b = i;
            while (i < s.size() && (is_ident_char(s[i]) || s[i] == '.' || s[i] == '\'')) ++i;
            if (usize u = s.substr(b, i - b).find('_'); u != StringView::npos)
                out.push_back({s.substr(b + u, i - b - u), line, 0, 'i', dir});
            continue;
        }
        if (c == ':' && i + 1 < s.size() && s[i + 1] == ':') {
            out.push_back({s.substr(i, 2), line, 0, 'p', dir});
            i += 2;
            continue;
        }
        out.push_back({s.substr(i, 1), line, 0, 'p', dir});
        ++i;
    }
    return line - 1;
}

inline bool keyword(StringView w) {
    static constexpr StringView more[] = {
        "__attribute__", "__declspec", "__inline", "__restrict", "__extension__", "std",
        "defined", "define", "ifdef", "ifndef", "endif", "pragma", "once", "elif", "undef"};
    return is_c_cxx_keyword(w) || contains(more, w);
}

inline void declared_names(const Vec<Tk>& t, UnorderedSet<StringView>& out) {
    Vec<char> braces;
    int parens = 0;
    usize stmt = 0;
    auto file_scope = [&] {
        for (char b : braces)
            if (b != 'n') return false;
        return true;
    };
    for (usize i = 0; i < t.size(); ++i) {
        const Tk& k = t[i];
        if (k.kind == '#') {
            if (i + 2 < t.size() && t[i + 1].text == "define" && t[i + 2].kind == 'i' && t[i + 2].dir)
                out.insert(t[i + 2].text);
            while (i + 1 < t.size() && t[i + 1].dir && t[i + 1].kind != '#') ++i;
            stmt = i + 1;
            continue;
        }
        if (k.kind == 'p') {
            char c = k.text[0];
            if (k.text.size() == 1 && c == '(') ++parens;
            if (k.text.size() == 1 && c == ')') --parens;
            if (k.text.size() == 1 && c == '{') {
                char kind = 'o';
                for (usize j = stmt; j < i; ++j) {
                    StringView w = t[j].text;
                    if (w == "namespace" || w == "extern") kind = 'n';
                    else if (w == "enum") kind = 'e';
                    else if ((w == "struct" || w == "class" || w == "union") && kind == 'o') kind = 'c';
                    else if (w == "(" || w == "=") break;
                }
                braces.push_back(kind);
                stmt = i + 1;
            } else if (k.text.size() == 1 && c == '}') {
                if (!braces.empty()) braces.pop_back();
                stmt = i + 1;
            } else if (k.text.size() == 1 && c == ';' && parens == 0) {
                stmt = i + 1;
            }
            continue;
        }
        if (i + 1 >= t.size()) continue;
        StringView n = t[i + 1].text, p = i > 0 ? t[i - 1].text : StringView();
        if (parens == 1 && n == ")" && (p == "(" || p == "*") && file_scope() && !keyword(k.text))
            out.insert(k.text);
        if (parens != 0) continue;
        if (!braces.empty() && braces.back() == 'e') {
            bool outer = true;
            for (usize b = 0; b + 1 < braces.size(); ++b) outer &= braces[b] == 'n';
            if (outer && (n == "," || n == "=" || n == "}") && (p == "{" || p == ",") && !keyword(k.text))
                out.insert(k.text);
            continue;
        }
        if (!file_scope()) continue;
        bool next_ok = n == "(" || n == ";" || n == "=" || n == "[" || n == "," || n == "{" || n == ":";
        bool prev_ok =
            i > 0 && (t[i - 1].kind == 'i' || p == "*" || p == "&" || p == ">" || p == "::" || p == "}" || p == "~"
                      || p == "," || p == ")");
        if (next_ok && prev_ok && !keyword(k.text)) out.insert(k.text);
    }
}

struct StdHeader {
    const char* name;
    const char* names;
};
//@names-reported
inline const StdHeader std_headers[] = {
    {"vector", "*vector"},
    {"map", "*map *multimap"},
    {"set", "*set *multiset"},
    {"unordered_map", "*unordered_map *unordered_multimap"},
    {"unordered_set", "*unordered_set *unordered_multiset"},
    {"deque", "*deque"},
    {"list", "*list"},
    {"forward_list", "*forward_list"},
    {"queue", "*queue *priority_queue"},
    {"stack", "*stack"},
    {"optional", "*optional *nullopt nullopt_t *make_optional bad_optional_access"},
    {"variant", "*variant visit *holds_alternative get_if monostate variant_size variant_alternative bad_variant_access get"},
    {"iostream", "*cout *cin *cerr *clog wcout wcin wcerr wclog endl ends flush ws ostream istream iostream wostream wistream wiostream basic_ostream basic_istream basic_iostream"},
    {"sstream", "*stringstream *istringstream *ostringstream wstringstream wistringstream wostringstream basic_stringstream basic_istringstream basic_ostringstream stringbuf wstringbuf basic_stringbuf"},
    {"fstream", "*ifstream *ofstream *fstream filebuf wifstream wofstream basic_ifstream basic_ofstream basic_fstream"},
    {"iomanip", "*setw *setprecision *setfill *put_time get_time *quoted setbase resetiosflags setiosflags"},
    {"numeric", "*accumulate *iota reduce inner_product partial_sum adjacent_difference gcd lcm transform_reduce inclusive_scan exclusive_scan transform_inclusive_scan transform_exclusive_scan midpoint"},
    {"mutex", "*mutex *lock_guard unique_lock *scoped_lock *recursive_mutex timed_mutex recursive_timed_mutex once_flag call_once try_lock lock defer_lock adopt_lock try_to_lock"},
    {"thread", "*thread this_thread *jthread"},
    {"chrono", "*chrono chrono_literals"},
    {"string", "*string wstring u8string u16string u32string basic_string char_traits *to_string *stoi *stol *stoll *stoul *stoull *stof *stod stold getline"},
    {"string_view", "string_view wstring_view u8string_view u16string_view u32string_view basic_string_view"},
    {"bit", "bit_cast byteswap has_single_bit bit_ceil bit_floor bit_width rotl rotr countl_zero countl_one countr_zero countr_one popcount endian"},
    {"charconv", "to_chars from_chars to_chars_result from_chars_result chars_format"},
    {"expected", "expected unexpected unexpect unexpect_t bad_expected_access"},
    {"filesystem", "filesystem"},
    {"format", "format format_to format_to_n formatted_size vformat vformat_to formatter format_string wformat_string format_args wformat_args make_format_args make_wformat_args basic_format_arg basic_format_args basic_format_context format_context wformat_context format_parse_context wformat_parse_context basic_format_parse_context format_error visit_format_arg runtime_format range_format format_kind range_formatter enable_nonlocking_formatter_optimization"},
    {"ranges", "ranges views"},
    {"span", "span dynamic_extent as_bytes as_writable_bytes"},
    {"ftl/sha256.h", "sha256 sha256_hex sha256_state"},
    {"functional", "*function bind hash less greater plus minus multiplies divides modulus negate equal_to not_equal_to greater_equal less_equal logical_and logical_or logical_not bit_and bit_or bit_xor bit_not ref cref reference_wrapper invoke invoke_r mem_fn not_fn placeholders bind_front bind_back identity default_searcher boyer_moore_searcher boyer_moore_horspool_searcher move_only_function"},
};
//@end

inline const StdHeader* std_header(StringView n) {
    for (const StdHeader& h : std_headers)
        if (n == h.name) return &h;
    return nullptr;
}
template <class F>
void each_name(const StdHeader& h, F f) {
    StringView s(h.names);
    while (!s.empty()) {
        usize e = s.find(' ');
        StringView w = s.substr(0, e);
        bool unique = !w.empty() && w[0] == '*';
        if (unique) w.remove_prefix(1);
        f(w, unique);
        if (e == StringView::npos) break;
        s.remove_prefix(e + 1);
    }
}

}

inline u32 include_out_line(const Vec<LineMapEntry>* map, const String& path, u32 line) {
    if (!map || map->empty()) return line;
    u32 best = 0;
    for (usize k = 0; k < map->size(); ++k) {
        const LineMapEntry& e = (*map)[k];
        if (e.file != path || e.orig_line > line) continue;
        u32 out = e.first + (line - e.orig_line);
        if (k + 1 < map->size() && (*map)[k + 1].first <= out) continue;
        best = out;
    }
    return best;
}

inline void include_report(const Vec<IncludeFile>& files, const Vec<IncludeEdge>& edges, const Vec<LineMapEntry>* map,
                           bool cxx) {
    using namespace Incl;
    if (!cxx && edges.empty()) return;
    usize n = files.size();
    Vec<Vec<Tk>> toks(n);
    Vec<Vec<Pair<String, u32>>> sys(n);
    Vec<UnorderedSet<StringView>> declared(n), uses(n);
    Vec<u32> lines(n, 0);
    Vec<u8> opaque(n, 0);
    for (usize f = 1; f < n; ++f) opaque[f] = !files[f].header;
    for (const IncludeEdge& e : edges) opaque[e.parent] = 0;
    for (usize f = 0; f < n; ++f) {
        if (opaque[f]) continue;
        lines[f] = Incl::scan_file(files[f].text, toks[f], sys[f]);
        if (files[f].header) declared_names(toks[f], declared[f]);
        for (const Tk& t : toks[f])
            if (t.kind == 'i') uses[f].insert(t.text);
    }
    Vec<Vec<u32>> kids(n);
    for (const IncludeEdge& e : edges) kids[e.parent].push_back(e.child);
    Vec<Vec<u8>> reach(n, Vec<u8>(n, 0));
    for (usize f = 0; f < n; ++f) {
        Vec<u32> work{u32(f)};
        reach[f][f] = 1;
        while (!work.empty()) {
            u32 g = take_back(work);
            for (u32 c : kids[g])
                if (!reach[f][c]) reach[f][c] = 1, work.push_back(c);
        }
    }
    auto std_names_used = [&](usize f, const StdHeader& h) {
        bool used = false;
        each_name(h, [&](StringView w, bool) { used |= uses[f].contains(w); });
        return used;
    };
    UnorderedMap<StringView, Vec<u32>> name_users;
    for (usize f = 0; f < n; ++f)
        for (StringView w : uses[f]) name_users[w].push_back(u32(f));
    Vec<Vec<u8>> users_memo(n);
    auto users_of = [&](usize h) -> const Vec<u8>& {
        Vec<u8>& u = users_memo[h];
        if (!u.empty()) return u;
        u.assign(n, 0);
        auto mark = [&](StringView w) {
            if (auto it = name_users.find(w); it != name_users.end())
                for (u32 g : it->second) u[g] = 1;
        };
        for (usize g = 0; g < n; ++g) {
            if (!reach[h][g]) continue;
            for (StringView w : declared[g]) mark(w);
            for (auto& [sn, ln] : sys[g])
                if (const StdHeader* sh = std_header(sn)) each_name(*sh, [&](StringView w, bool) { mark(w); });
        }
        return u;
    };
    auto includes = [&](usize f, StringView s) {
        return any_of(sys[f], [&](const Pair<String, u32>& x) { return x.first == s; });
    };
    auto base_name = [](StringView p) {
        if (usize sl = p.rfind('/'); sl != StringView::npos) p.remove_prefix(sl + 1);
        return p;
    };
    auto unknown_sys = [&](usize h, usize f) {
        for (usize g = 0; g < n; ++g)
            if (reach[h][g])
                for (auto& [s, ln] : sys[g])
                    if (!includes(f, s)) return true;
        return false;
    };
    int unused_project = 0, unused_std = 0, missing = 0;
    Vec<Vec<u32>> unused_kids(n);
    struct Finding {
        u32 line, col, len;
        String msg, label, help;
    };
    Vec<Finding> found;
    auto fmt = [](const char* f, auto... a) {
        return fmt_printf(f, a...);
    };
    auto line_len = [](u32 out) { return u32(diag_source_between({out, 1}, {out, 4096}).size()); };
    Vec<u8> undefs(n, 0);
    for (usize g = 0; g < n; ++g)
        for (usize i = 0; i + 1 < toks[g].size() && !undefs[g]; ++i)
            undefs[g] = toks[g][i].kind == '#' && (toks[g][i + 1].text == "undef" || (toks[g][i + 1].text == "pragma"
                            && (i + 2 >= toks[g].size() || toks[g][i + 2].text != "once")));
    for (const IncludeEdge& e : edges) {
        usize f = e.parent, h = e.child;
        if (!files[h].header || h == f) continue;
        bool undef = false;
        for (usize g = 0; g < n && !undef; ++g) undef = reach[h][g] && undefs[g];
        if (undef) continue;
        if (reach[h][f] || users_of(h)[f] || unknown_sys(h, f)) continue;
        bool needed = false;
        for (usize g = 0; g < n && !needed; ++g)
            if (g != f && !reach[g][h] && !reach[h][g]) needed = opaque[g] || users_of(h)[g];
        if (needed) continue;
        u32 out = include_out_line(map, files[f].path, e.line);
        if (!out) continue;
        u32 drop = 0;
        for (usize g = 0; g < n; ++g) {
            if (!reach[h][g]) continue;
            if (none_of(kids[f], [&](u32 c) { return c != h && reach[c][g]; })) drop += lines[g];
        }
        unused_kids[f].push_back(u32(h));
        ++unused_project;
        StringView name = base_name(files[h].path);
        found.push_back({out, 1, line_len(out), fmt("unused include \"%.*s\"", int(name.size()), name.data()),
                         "nothing it declares is used in this file",
                         fmt("remove this line (%u fewer line%s to compile)", drop, drop == 1 ? "" : "s")});
    }
    Vec<u8> kept(n, 0);
    Vec<u32> work;
    for (usize f = 0; f < n; ++f)
        if (!files[f].header) kept[f] = 1, work.push_back(u32(f));
    while (!work.empty()) {
        u32 f = take_back(work);
        for (u32 c : kids[f])
            if (!kept[c] && !contains(unused_kids[f], c)) kept[c] = 1, work.push_back(c);
    }
    u32 saved = 0;
    for (usize g = 0; g < n; ++g)
        if (!kept[g]) saved += lines[g];
    if (cxx) {
        bool any_opaque = contains(opaque, 1);
        UnorderedMap<StringView, const StdHeader*> unique_of;
        for (const StdHeader& h : std_headers)
            each_name(h, [&](StringView w, bool unique) {
                if (unique) unique_of.emplace(w, &h);
            });
        for (usize f = 0; f < n; ++f) {
            for (auto& [s, ln] : sys[f]) {
                const StdHeader* sh = std_header(s);
                if (!sh || std_names_used(f, *sh)) continue;
                bool needed = any_opaque;
                for (usize g = 0; g < n && !needed; ++g)
                    if (g != f && std_names_used(g, *sh)) needed = !includes(g, s);
                if (needed) continue;
                u32 out = include_out_line(map, files[f].path, ln);
                if (!out) continue;
                ++unused_std;
                found.push_back({out, 1, line_len(out), fmt("unused include <%s>", s.c_str()),
                                 fmt("no name from <%s> is used here", s.c_str()), "remove this line"});
            }
            Vec<const char*> told;
            for (usize i = 2; i < toks[f].size(); ++i) {
                const Tk& t = toks[f][i];
                if (t.kind != 'i' || toks[f][i - 1].text != "::" || toks[f][i - 2].text != "std") continue;
                if (i >= 4 && toks[f][i - 3].text == "::"
                    && (toks[f][i - 4].kind == 'i' || toks[f][i - 4].text == ">"))
                    continue;
                auto u = unique_of.find(t.text);
                for (const StdHeader* hp = u == unique_of.end() ? nullptr : u->second; hp; hp = nullptr) {
                    const StdHeader& h = *hp;
                    if (includes(f, h.name) || contains(told, h.name)) break;
                    String via;
                    bool umbrella = false;
                    for (usize g = 0; g < n && via.empty(); ++g)
                        if (g != f && reach[f][g])
                            for (auto& [s2, l2] : sys[g])
                                if (s2 == h.name) {
                                    umbrella = sys[g].size() >= 5;
                                    via = String(base_name(files[g].path));
                                }
                    u32 out = umbrella ? 0 : include_out_line(map, files[f].path, t.line);
                    if (out) {
                        ++missing;
                        u32 col = toks[f][i - 2].col;
                        String label = !via.empty()
                            ? fmt("declared in <%s>, which this file gets only through \"%s\"", h.name, via.c_str())
                            : fmt("declared in <%s>, which this file does not include", h.name);
                        found.push_back({out, col, u32(5 + t.text.size()),
                                         fmt("'std::%.*s' is used without including <%s>", int(t.text.size()),
                                             t.text.data(), h.name),
                                         label, fmt("add '#include <%s>'", h.name)});
                    }
                    told.push_back(h.name);
                    break;
                }
            }
        }
    }
    auto by_reading = [](const Finding& a, const Finding& b) {
        return diag_read_order(a.line) < diag_read_order(b.line);
    };
    stable_sort(found, by_reading);
    for (const Finding& x : found) {
        diag_span({x.line, x.col}, x.len);
        diag_label("{}", x.label);
        diag_help("{}", x.help);
        warning(Warn::Include, {x.line, x.col}, "{}", x.msg);
    }
    int unused = unused_project + unused_std;
    if (unused || missing) {
        String r = "include report: ";
        r += std::to_string(unused) + " unused include" + (unused == 1 ? "" : "s");
        if (unused_project && unused_std)
            r += " (" + std::to_string(unused_project) + " project, " + std::to_string(unused_std) + " standard)";
        else if (unused) r += unused_project ? " (project)" : " (standard)";
        r += ", " + std::to_string(missing) + " missing direct include" + (missing == 1 ? "" : "s");
        if (saved) r += "; removing the unused project headers saves " + std::to_string(saved) + " lines";
        diag_report_line(r.c_str());
    }
}

}
