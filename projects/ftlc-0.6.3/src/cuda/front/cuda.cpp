// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/front/cuda.h"

namespace Ftl::Cuda {

Declared declared;
UnorderedMap<const StructDef*, ClosureSide> closure_sides;
UnorderedMap<const Func*, Vec<TArg>> instance_args;
UnorderedMap<const Func*, Vec<StructDef*>> closures;
UnorderedMap<const TemplateDef*, Type*> patterns;
UnorderedMap<const Func*, String> kernel_symbols;
UnorderedMap<const Func*, u32> kernel_units;
UnorderedMap<const Var*, String> variable_symbols;
UnorderedMap<const void*, u32> own_units;
UnorderedSet<const Var*> file_variables;
UnorderedSet<const Var*> host_statics;
Vec<HostSymbol> host_symbols;

static bool in_file(SrcLoc loc, const String& start) {
    const char* file = nullptr;
    u32 line = 0;
    return diag_line_file(loc.line, &file, &line) && StringView(file).starts_with(start);
}
bool in_toolkit_header(SrcLoc loc, StringView name) {
    return !toolkit.empty() && in_file(loc, toolkit + "/include/" + String(name));
}

static String length_and_name(StringView n) {
    if (n == "std ") n.remove_suffix(1);
    return std::to_string(n.size()) + String(n);
}

static StringView plain_name(StringView n) {
    int depth = 0;
    usize from = 0, to = n.size();
    for (usize i = 0; i < n.size(); ++i) {
        if (depth == 0 && n.substr(from).starts_with("operator")) return n.substr(from, 8);
        if (n[i] == '<') {
            if (depth++ == 0) to = i;
        } else if (n[i] == '>') {
            --depth;
        } else if (depth == 0 && n[i] == ':') {
            from = i + 1, to = n.size();
        }
    }
    if (n.substr(from).starts_with("operator")) return n.substr(from, 8);
    if (from < to && n[from] == '~') ++from;
    return n.substr(from, to - from);
}
template <class T>
static const T* said_at(const UnorderedMap<u64, T>& plain, const UnorderedMap<u64, Vec<Pair<u32, T>>>& macros,
                        SrcLoc l, StringView name) {
    if (auto it = plain.find(place(l)); it != plain.end()) return &it->second;
    if (macros.empty()) return nullptr;
    auto it = macros.find(place(l));
    if (it == macros.end()) return nullptr;
    auto called = [&](StringView x) -> const T* {
        const u32 sym = interner().intern(x);
        for (const auto& [n, what] : it->second)
            if (n == sym) return &what;
        return nullptr;
    };
    const StringView n = plain_name(name);
    const T* r = called(n);
    const usize dot = r ? StringView::npos : n.rfind('.');
    if (dot == StringView::npos || dot == 0 || n.find_first_not_of("0123456789", dot + 1) != StringView::npos) return r;
    return called(n.substr(0, dot));
}
const u8* function_at(SrcLoc l, StringView name) {
    return said_at(declared.functions, declared.macro_functions, l, name);
}
const Space* variable_at(SrcLoc l, StringView name) {
    return said_at(declared.variables, declared.macro_variables, l, name);
}

u8 side_of(const Func* f) {
    if (f->cuda_side) return f->cuda_side;
    const StringView name = interner().name(f->name);
    if (const u8* s = function_at(f->loc, name)) return *s;
    if (f->def_loc.line)
        if (const u8* s = function_at(f->def_loc, name)) return *s;
    return default_device ? HostSide | DeviceSide : 0;
}
bool runs_on_device(const Func* f) {
    for (; f; f = f->cls && f->cls->sd->is_closure ? f->cls->sd->closure_of : nullptr)
        if (f->constexpr_kind >= 2 || (side_of(f) & (DeviceSide | KernelSide))) return true;
    return false;
}
Space space_of(const Var* v) {
    const Space* s = variable_at(v->loc, interner().name(v->name));
    return s ? *s : Space::None;
}

bool replaced_function(StringView n) {
    static const UnorderedSet<StringView> names = {
        "memcpy", "memmove", "memset", "malloc", "calloc", "free", "__ftl_alloc", "__ftl_alloc_raw",
        "__ftl_operator_new", "__ftl_free_slow", "__ftl_assert_fail",
    };
    return names.contains(n);
}
bool trapping_function(StringView n) {
    static const UnorderedSet<StringView> names = {
        "abort", "exit", "_Exit", "__ftl_exit", "__ftl_ubsan", "__ftl_terminate_msg",
        "__ftl_terminate_report", "__stack_chk_fail", "__ftl_throw", "__ftl_alloc_exc", "terminate",
        "std::terminate", "__cxa_pure_virtual", "__ftl_pure_virtual", "__ftl_uncaught",
    };
    return names.contains(n);
}
i32 reflected(StringView option) {
    if (option == "__CUDA_FTZ") return rules.ftz || rules.fast_math;
    if (option == "__CUDA_PREC_SQRT" || option == "__CUDA_PREC_DIV") return !rules.fast_math;
    if (option == "__CUDA_ARCH") return i32(arch.sm * 10);
    return 0;
}

String symbol_name(StringView n) {
    String s;
    for (char c : n) {
        if (is_ident_char(c)) s += c;
        else if (c == ':') s += s.ends_with('_') ? "" : "_";
        else if (c == ' ') continue;
        else
            s += c == '<' || c == '('  ? "_L"
                : c == '>' || c == ')' ? "E"
                : c == ','             ? "_"
                : c == '*'             ? "P"
                : c == '&'             ? "R"
                                       : "$";
    }
    if (s.empty() || (s[0] >= '0' && s[0] <= '9')) s.insert(0, "_");
    return s;
}

static String nested_name(StringView n) {
    String s = "_ZN";
    for (usize at = 0, e = 0; e != StringView::npos; at = e + 2) {
        e = n.find("::", at);
        StringView p = n.substr(at, e == StringView::npos ? e : e - at);
        s += p.starts_with("(") ? String("12_GLOBAL__N_1") : length_and_name(p);
    }
    return s + "E";
}
String variable_name(StringView n) {
    return n.contains('<') || !n.contains("::") ? symbol_name(n) : nested_name(n);
}

String kernel_name(const Func* f, StringView params) {
    String plain(interner().name(f->name));
    for (usize a = 0; (a = plain.find("(anonymous", a)) != String::npos;) {
        usize e = a += 10;
        while (e < plain.size() && plain[e] >= '0' && plain[e] <= '9') ++e;
        plain.erase(a, e - a);
    }
    for (usize a = 0; (a = plain.find('@', a)) != String::npos;) {
        usize e = a + 1;
        while (e < plain.size() && plain[e] >= '0' && plain[e] <= '9') ++e;
        plain.erase(a, e - a);
    }
    StringView n = plain;
    if (f->extern_c) return String(n);
    if (n.find_first_of("<(") == StringView::npos) {
        Vec<StringView> parts;
        for (usize at = 0;;) {
            usize e = n.find("::", at);
            parts.push_back(n.substr(at, e == StringView::npos ? e : e - at));
            if (e == StringView::npos) break;
            at = e + 2;
        }
        String s = parts.size() > 1 ? "_ZN" : "_Z";
        for (StringView p : parts) s += length_and_name(p);
        return s + (parts.size() > 1 ? "E" : "") + (params.empty() ? "v" : String(params));
    }
    return symbol_name(n);
}

namespace {

enum Word : u8 {
    WNone, WGlobal, WDevice, WHost, WShared, WConstant, WManaged, WForceInline, WNoInline, WKernelLimit,
    WAlign, WGridConst, WNoEffect, WAttribute, WAlignas
};

struct EmbeddedText {
    bool holds(const Token& x) {
        if (x.line < begin || x.line >= end) {
            begin = x.line, end = x.line + 1;
            const LineMapEntry* e = line_map_entry(x.line, &end);
            ours = e && StringView(e->file).starts_with(embedded_root);
        }
        return ours;
    }

private:
    bool ours = false;
    u32 begin = 0, end = 0;
};

struct Rewriter {
    LexResult& lx;
    Vec<Token>& t;
    usize from;
    Vec<u8> words;
    Vec<Token> out;

    Rewriter(LexResult& l, usize f) : lx(l), t(l.tokens), from(f) {
        static constexpr Pair<const char*, Word> cuda_words[] = {
            {"__global__", WGlobal}, {"__device__", WDevice}, {"__host__", WHost}, {"__shared__", WShared},
            {"__constant__", WConstant}, {"__managed__", WManaged}, {"__forceinline__", WForceInline},
            {"__noinline__", WNoInline}, {"__launch_bounds__", WKernelLimit}, {"__align__", WAlign},
            {"__grid_constant__", WGridConst}, {"__attribute__", WAttribute}, {"__attribute", WAttribute},
            {"alignas", WAlignas}, {"__declspec", WAttribute}, {"decltype", WAlignas},
            {"noexcept", WAlignas}, {"__nv_pure__", WNoEffect}, {"__cluster_dims__", WKernelLimit},
            {"__maxnreg__", WKernelLimit}, {"__block_size__", WKernelLimit},
        };
        for (auto [n, w] : cuda_words) {
            const u32 s = interner().intern(n);
            if (s >= words.size()) words.resize(s + 1, WNone);
            words[s] = w;
        }
    }
    [[nodiscard]] u8 word(usize k) const {
        if (k >= t.size() || t[k].kind != Tok::Ident) return WNone;
        return t[k].sym < words.size() ? words[t[k].sym] : static_cast<u8>(WNone);
    }
    [[nodiscard]] bool is(usize k, Tok x) const { return k < t.size() && t[k].kind == x; }
    [[nodiscard]] bool is_name(usize k, u32 sym) const { return is(k, Tok::Ident) && t[k].sym == sym; }
    [[nodiscard]] bool is_target_word(usize k) const { return word(k) >= WGlobal && word(k) <= WManaged; }
    [[nodiscard]] static bool has(u32 words, Word w) { return words >> w & 1; }
    [[nodiscard]] usize close(usize k) const {
        int d = 0;
        for (; k < t.size(); ++k)
            if ((d += nesting(t[k].kind)) == 0) return k;
        return t.size() - 1;
    }
    [[nodiscard]] usize skip_words(usize k) const {
        for (;;) {
            u8 w = word(k);
            if (w == WAttribute || w == WKernelLimit || w == WAlign || w == WAlignas) {
                ++k;
                if (k < t.size() && t[k].kind == Tok::LParen) k = close(k) + 1;
            } else if (w) {
                ++k;
            } else if (k + 1 < t.size() && t[k].kind == Tok::LBrack && t[k + 1].kind == Tok::LBrack) {
                k = close(k) + 1;
            } else {
                return k;
            }
        }
    }
    [[nodiscard]] usize angles(usize k) const {
        int d = 0;
        for (usize s = k; k < t.size() && k < s + 4096; ++k) {
            Tok x = t[k].kind;
            if (x == Tok::Semi || x == Tok::LBrace) return s;
            if (opens(x)) {
                k = close(k);
                continue;
            }
            d += angle_nesting(x);
            if (d <= 0) return k;
        }
        return k;
    }
    [[nodiscard]] bool is_restrict(usize k) const {
        static const u32 names[] = {
            interner().intern("__restrict__"), interner().intern("__restrict"),
            interner().intern("__ftl_restrict"),
        };
        return t[k].kind == Tok::Ident && std::ranges::contains(names, t[k].sym);
    }
    [[nodiscard]] bool before_name(usize k) const {
        const Tok x = t[k].kind;
        if (x == Tok::Ident) return word(k) || is_restrict(k) || (k + 1 < t.size() && t[k + 1].kind == Tok::ColonColon);
        return x == Tok::Star || x == Tok::Amp || x == Tok::AmpAmp || x == Tok::KwConst || x == Tok::KwVolatile
            || x == Tok::LParen || x == Tok::ColonColon;
    }
    [[nodiscard]] usize declarator_start(usize name) const {
        usize k = name;
        while (k > from) {
            if (t[k].kind == Tok::ColonColon && angle_nesting(t[k - 1].kind) < 0) {
                for (int d = 0; k > from && (d += angle_nesting(t[--k].kind)) < 0;) {}
                if (k > from) --k;
            } else if (before_name(k - 1)) --k;
            else break;
        }
        return k;
    }
    [[nodiscard]] bool only_a_type(usize b, usize e) const {
        auto qualifies = [](Tok x) { return x == Tok::KwConst || x == Tok::KwVolatile || x == Tok::KwTypename; };
        while (b < e && (word(b) || qualifies(t[b].kind))) ++b;
        do {
            if (t[b].kind == Tok::ColonColon) ++b;
            if (b >= e || t[b].kind != Tok::Ident) return false;
            if (t[++b].kind == Tok::Lt) b = angles(b) + 1;
        } while (b < e && t[b].kind == Tok::ColonColon);
        return b == e;
    }
    struct Grouped {
        usize name = 0, end = 0;
        bool function = false;
    };
    [[nodiscard]] Grouped grouped(usize k, usize variable) const {
        if (k + 1 >= t.size() || t[k].kind != Tok::LParen) return {};
        const usize end = close(k) + 1;
        const Tok after = end < t.size() ? t[end].kind : Tok::Eof;
        const bool any = k > from && (t[k - 1].kind != Tok::Ident || (variable && only_a_type(variable, k)))
            && (after == Tok::Semi || after == Tok::Comma || after == Tok::Assign || after == Tok::LBrace);
        if (!any && after != Tok::LParen && after != Tok::LBrack) return {};
        usize n = k + 1;
        while (n < end && before_name(n)) ++n;
        if (t[n].kind != Tok::Ident
            || (t[n + 1].kind != Tok::RParen && t[n + 1].kind != Tok::LParen && t[n + 1].kind != Tok::LBrack))
            return {};
        return {n, end, n == k + 1 && after == Tok::LParen};
    }
    [[nodiscard]] usize body_or_semicolon(usize k) const {
        static const u32 sym_requires = interner().intern("requires");
        while (k < t.size() && t[k].kind != Tok::LBrace && t[k].kind != Tok::Semi) {
            const Token& before = t[k - 1];
            const bool expression = t[k].kind == Tok::Ident && t[k].sym == sym_requires
                && (before.kind == Tok::AmpAmp || before.kind == Tok::PipePipe
                    || (before.kind == Tok::Ident && before.sym == sym_requires));
            if (t[k].kind == Tok::LParen) k = close(k);
            ++k;
            if (expression && t[k].kind == Tok::LParen) k = close(k) + 1;
            if (expression && t[k].kind == Tok::LBrace) k = close(k) + 1;
        }
        return k;
    }
    struct Decl {
        usize name = 0;
        Vec<usize> names;
        usize end = 0;
        bool function = false;
        bool friend_or_alias = false;
    };
    [[nodiscard]] Decl declaration(usize k, u32 words) const {
        Decl d;
        const usize variable = words & (1u << WShared | 1u << WConstant | 1u << WManaged) ? k : 0;
        usize in_group = 0;
        for (; k < t.size();) {
            usize s = skip_words(k);
            if (s != k) {
                k = s;
                continue;
            }
            Tok x = t[k].kind;
            if (x == Tok::Semi || x == Tok::RBrace || x == Tok::Eof || x == Tok::RParen) break;
            if (x == Tok::KwUsing || x == Tok::KwTypedef) {
                d.friend_or_alias = true;
                break;
            }
            static const u32 sym_operator = interner().intern("operator");
            if (x == Tok::Ident && t[k].sym == sym_operator) {
                d.function = true, d.name = k;
                usize p = k + 1;
                if (p < t.size() && t[p].kind == Tok::LParen) p += 2;
                while (p < t.size() && t[p].kind != Tok::LParen && t[p].kind != Tok::Semi) ++p;
                d.end = p;
                return d;
            }
            static const u32 sym_union = interner().intern("union");
            if (x == Tok::Ident && t[k].sym == sym_union) {
                if (k + 2 < t.size() && t[k + 1].kind == Tok::Ident && t[k + 2].kind == Tok::LBrace) ++k;
                ++k;
                continue;
            }
            if (const Grouped g = grouped(k, variable); g.function) {
                d.function = true, d.name = g.name, d.end = g.end;
                return d;
            } else if (g.name) {
                in_group = k = g.name;
                continue;
            }
            if (x == Tok::Ident && k + 1 < t.size() && !grouped(k + 1, variable).name) {
                usize nx = skip_words(k + 1);
                Tok y = nx < t.size() ? t[nx].kind : Tok::Eof;
                const bool value = y == Tok::LParen && (variable || begins_value(t[nx + 1].kind));
                if (y == Tok::LParen && !value) {
                    d.function = true, d.name = k, d.end = nx;
                    return d;
                }
                if (y == Tok::Lt) {
                    usize e = angles(nx);
                    if (e > nx) {
                        if (e + 1 < t.size() && t[e + 1].kind == Tok::LParen) {
                            d.function = true, d.name = k, d.end = e + 1;
                            return d;
                        }
                        k = e + 1;
                        continue;
                    }
                }
                if (value || y == Tok::LBrack || y == Tok::Assign || y == Tok::Semi || y == Tok::Comma
                    || y == Tok::LBrace || (y == Tok::RParen && k == in_group)) {
                    const Tok before = k > 0 ? t[k - 1].kind : Tok::Semi;
                    const bool head = y == Tok::LBrace
                        && (before == Tok::KwStruct || before == Tok::KwEnum || before == Tok::KwClass);
                    if (!head) d.names.push_back(k);
                    k = nx;
                    while (k < t.size() && t[k].kind != Tok::Semi && (head || t[k].kind != Tok::Comma)) {
                        if (opens(t[k].kind)) {
                            k = close(k) + 1;
                            if (head) break;
                        } else {
                            ++k;
                        }
                    }
                    if (!head && t[k].kind == Tok::Semi) break;
                    if (!head) ++k;
                    continue;
                }
            }
            if (opens(x)) k = close(k) + 1;
            else ++k;
        }
        d.end = k;
        return d;
    }
    [[nodiscard]] usize decl_start(usize k) const {
        while (k > from) {
            Tok x = t[k - 1].kind;
            if (x == Tok::Semi || x == Tok::LBrace || x == Tok::RBrace || x == Tok::Colon) break;
            if (closes(x)) {
                int d = 0;
                usize j = k - 1;
                for (; j > from; --j)
                    if ((d += nesting(t[j].kind)) == 0) break;
                k = j;
                continue;
            }
            --k;
        }
        return k;
    }
    void code(StringView text, SrcLoc at) { lex_code(text, at, lx, out); }
    void ident(const char* n, const Token& like) {
        Token x = like;
        x.kind = Tok::Ident, x.sym = interner().intern(n), x.suffix = 0;
        out.push_back(x);
    }

    struct Parameter {
        usize end = 0;
        usize name = 0;
        usize name_place = 0;
        bool pack = false, may_be_reference = false;
        bool none = false;
    };
    [[nodiscard]] Parameter parameter(usize begin, usize list_end) const {
        static const u32 sym_typename = interner().intern("typename"), sym_decltype = interner().intern("decltype");
        Vec<usize> at;
        usize e = begin, grouped = 0, default_value = 0;
        usize place = 0;
        bool reference = false;
        for (; e < list_end && t[e].kind != Tok::Comma; ++e) {
            if (const usize behind = skip_words(e); behind != e) {
                const auto type = std::find_if(
                    t.begin() + static_cast<isize>(e), t.begin() + static_cast<isize>(behind),
                    [](const Token& x) { return x.kind == Tok::Ident && x.sym == sym_decltype; });
                if (usize q = static_cast<usize>(type - t.begin()); q < behind && !default_value) at.push_back(q);
                e = behind - 1;
                continue;
            }
            const Tok x = t[e].kind, next = t[e + 1].kind;
            if (x == Tok::Assign && !default_value) default_value = e;
            if (x == Tok::Lt && !default_value)
                if (usize a = angles(e); a > e) {
                    e = a, at.push_back(a);
                    continue;
                }
            if (x == Tok::Lt && default_value && t[e - 1].kind == Tok::Ident) {
                const usize a = angles(e);
                const bool arguments = a > e
                    && std::none_of(t.begin() + static_cast<isize>(e), t.begin() + static_cast<isize>(a),
                                    [](const Token& y) { return y.kind == Tok::Assign; });
                if (arguments) {
                    e = a;
                    continue;
                }
            }
            if (x == Tok::LParen && !default_value && !grouped
                && (next == Tok::Star || next == Tok::Amp || next == Tok::AmpAmp))
                for (usize q = e + 2, z = close(e); q < z && !grouped; ++q)
                    if (t[q].kind == Tok::Ident && !word(q) && !is_restrict(q)) grouped = q;
            if (!default_value && !grouped && !place && !at.empty()) {
                if (x == Tok::LParen && next != Tok::RParen && before_name(e + 1)) place = close(e);
                else if (x == Tok::LBrack || x == Tok::LParen) place = e;
            }
            if (!default_value)
                reference |= x == Tok::Amp || x == Tok::AmpAmp || (grouped && x == Tok::LParen && next != Tok::Star);
            if (opens(x)) e = close(e);
            else if (!default_value) at.push_back(e);
        }
        usize name = grouped;
        if (!name && at.size() > 1 && t[at.back()].kind == Tok::Ident && !is_restrict(at.back())
            && t[at[at.size() - 2]].kind != Tok::ColonColon) {
            auto qualifies = [&](usize k) {
                const Tok x = t[k].kind;
                return x == Tok::KwConst || x == Tok::KwVolatile || x == Tok::KwStruct || x == Tok::KwEnum
                    || x == Tok::KwClass || (x == Tok::Ident && t[k].sym == sym_typename);
            };
            if (!std::all_of(at.begin(), at.end() - 1, qualifies)) name = at.back();
        }
        reference |= std::ranges::any_of(at, [&](usize k) { return t[k].kind == Tok::Ident && k != name; })
            && std::ranges::none_of(at, [&](usize k) { return t[k].kind == Tok::Star; });
        const bool none = !name && (at.empty() || (at.size() == 1 && t[at[0]].kind == Tok::KwVoid && !place));
        const bool pack = !none && t[name ? name - 1 : at.back()].kind == Tok::Ellipsis;
        return {e, name, place ? place : default_value ? default_value : e, pack, reference, none};
    }
    String stub(usize open, UnorderedMap<usize, String>& names) const {
        String addresses, by_ref, one_is_ref;
        bool any_ref = false;
        int unnamed = 0;
        for (usize k = open + 1, end = close(open); k < end;) {
            const Parameter p = parameter(k, end);
            k = p.end + 1;
            any_ref |= p.may_be_reference;
            if (p.none) continue;
            const String name = p.name ? String(interner().name(t[p.name].sym)) : "__ftl_p" + std::to_string(unnamed++);
            if (!p.name) names[p.name_place] = name;
            const String dots = p.pack ? "..., " : ", ";
            addresses += "(void*)__builtin_addressof(" + name + ")" + dots;
            const String is_ref = "__is_reference(decltype(" + name + "))";
            by_ref += is_ref + dots;
            one_is_ref += p.pack ? "(" + is_ref + " || ...) || " : is_ref + " || ";
        }
        String s = "{ void* __ftl_a[] = {" + addresses + "nullptr}; ";
        if (any_ref)
            s += "void* __ftl_r[sizeof __ftl_a / sizeof *__ftl_a]; if constexpr (" + one_is_ref
                + "false) { const bool __ftl_b[] = {" + by_ref
                + "false}; for (unsigned long __ftl_i = 0; __ftl_i < sizeof __ftl_b; ++__ftl_i) if (__ftl_b[__ftl_i]) "
                  "__ftl_r[__ftl_i] = __ftl_a[__ftl_i], __ftl_a[__ftl_i] = &__ftl_r[__ftl_i]; } ";
        return s + "__ftl_cuda_launch((const void*)";
    }

    Vec<usize> launch_ends;

    [[nodiscard]] usize opened_at(usize end) const {
        int depth = 0;
        for (; end > 0; --end)
            if ((depth += nesting(out[end - 1].kind)) == 0) return end - 1;
        return end;
    }
    [[nodiscard]] std::optional<usize> callee_start() const {
        static const u32 sym_template = interner().intern("template");
        usize s = out.size();
        for (;;) {
            if (s == 0) return {};
            const Tok x = out[s - 1].kind;
            if (x == Tok::Gt || x == Tok::Shr) {
                int depth = 0;
                for (; s > 0; --s) {
                    const Tok y = out[s - 1].kind;
                    if (closes(y)) {
                        s = opened_at(s) + 1;
                        continue;
                    }
                    depth -= angle_nesting(y);
                    if (depth <= 0) break;
                }
                if (s) --s;
                continue;
            }
            if (closes(x)) {
                s = opened_at(s);
                if (s == 0) return {};
                const Tok y = out[s - 1].kind;
                if (closes(y)) {
                    const usize b = opened_at(s);
                    const usize h = b && out[b - 1].kind == Tok::KwConstexpr ? b - 1 : b;
                    const Tok head = h ? out[h - 1].kind : Tok::Eof;
                    const bool attribute = out[b].kind == Tok::LBrack && out[b + 1].kind == Tok::LBrack;
                    const bool condition = head == Tok::KwIf || head == Tok::KwWhile || head == Tok::KwFor
                        || head == Tok::KwSwitch;
                    if (y != Tok::RBrace && !attribute && !condition) continue;
                }
                if (y != Tok::Ident && y != Tok::Gt && y != Tok::Shr) return s;
                continue;
            }
            if (x != Tok::Ident) return {};
            --s;
            while (s > 0 && out[s - 1].kind == Tok::Ident && out[s - 1].sym == sym_template) --s;
            const Tok before = s ? out[s - 1].kind : Tok::Eof;
            if (before != Tok::ColonColon && before != Tok::Dot && before != Tok::Arrow) return s;
            --s;
            const bool global = s == 0 || (out[s - 1].kind != Tok::Ident && out[s - 1].kind != Tok::Gt);
            if (before == Tok::ColonColon && global) return s;
        }
    }
    bool launch(usize& i) {
        usize end = i + 2;
        for (; end + 1 < t.size(); ++end) {
            const Tok x = t[end].kind;
            if (opens(x)) end = close(end);
            else if (x == Tok::Semi || closes(x)) return false;
            else if (x == Tok::Shr && t[end + 1].kind == Tok::Gt) break;
        }
        if (end + 2 >= t.size()) return false;
        const std::optional<usize> start = callee_start();
        if (!start) return false;
        const Vec<Token> callee(out.begin() + static_cast<isize>(*start), out.end());
        out.resize(*start);
        const Token at = t[i];
        Token sign = at;
        sign.kind = Tok::LParen, sign.ival = 0;
        const bool called = t[end + 2].kind == Tok::LParen;
        if (called) out.push_back(sign), launch_ends.push_back(close(end + 2));
        ident("__cudaPushCallConfiguration", at);
        out.push_back(sign);
        for (usize k = i + 2; k < end; ++k) out.push_back(t[k]);
        sign.kind = Tok::RParen, out.push_back(sign);
        sign.kind = Tok::Comma, out.push_back(sign);
        out.insert(out.end(), callee.begin(), callee.end());
        i = end + 2;
        return true;
    }

    [[nodiscard]] u64 text(u64 h, const Token& x) const {
        u64 v = x.kind == Tok::StrLit || x.kind == Tok::PPNumber ? std::hash<StringView>{}(lx.strings[x.str])
            : x.kind == Tok::Ident                               ? x.sym
            : x.kind == Tok::IntLit || x.kind == Tok::FloatLit || x.kind == Tok::CharLit ? static_cast<u64>(x.ival)
                                                                                         : 0;
        return (h ^ (v * 31 + static_cast<u64>(x.kind))) * 0x9e3779b97f4a7c15 + (h >> 29);
    }

    struct Extent {
        usize begin, last;
    };
    UnorderedMap<u32, Vec<Extent>> declared_at;
    std::map<Pair<usize, usize>, bool> compared;

    void note_declaration(Extent d) {
        bool in_enum = false;
        for (usize k = d.begin; k < d.last; ++k) {
            const Tok x = t[k].kind, next = t[k + 1].kind;
            in_enum |= x == Tok::KwEnum;
            if (x == Tok::KwTemplate && next == Tok::Lt) {
                k = angles(k + 1);
            } else if (x == Tok::Ident && !(next == Tok::LParen && interner().name(t[k].sym).starts_with("__"))) {
                const bool ends = next == Tok::Assign || next == Tok::Colon || next == Tok::LBrace
                    || next == Tok::LParen;
                if (ends || next == Tok::Semi || next == Tok::Comma || next == Tok::LBrack || next == Tok::RBrace)
                    declared_at[t[k].sym].push_back(d);
                if (ends && !in_enum) return;
            } else if (opens(x) && !(in_enum && x == Tok::LBrace)) {
                k = close(k);
            }
        }
    }
    [[nodiscard]] bool opens_namespace(usize i, usize& k) const {
        for (k = i; k > from && (t[k - 1].kind == Tok::Ident || t[k - 1].kind == Tok::ColonColon);) --k;
        usize word = k;
        while (word > from && (t[word - 1].kind == Tok::RParen || t[word - 1].kind == Tok::RBrack)) {
            for (int depth = nesting(t[--word].kind); depth && word > from;) depth += nesting(t[--word].kind);
            while (word > from && t[word - 1].kind == Tok::Ident) --word;
        }
        return word > from && t[word - 1].kind == Tok::KwNamespace;
    }
    [[nodiscard]] bool opens_linkage(usize i) const {
        return i > from + 1 && t[i - 1].kind == Tok::StrLit && t[i - 2].kind == Tok::KwExtern;
    }
    void note_declarations() {
        usize begin = from, name = 0;
        for (usize i = from; i < t.size(); ++i) {
            if (t[i].kind == Tok::LBrace && (opens_namespace(i, name) || opens_linkage(i))) {
                begin = i + 1;
            } else if (t[i].kind == Tok::LBrace) {
                bool has_parameters = false;
                for (usize k = begin; k < i && !has_parameters; ++k)
                    if (t[k].kind == Tok::KwTemplate && t[k + 1].kind == Tok::Lt) k = angles(k + 1);
                    else has_parameters = t[k].kind == Tok::LParen;
                i = close(i);
                if (has_parameters) note_declaration({begin, i}), begin = i + 1;
            } else if (t[i].kind == Tok::Semi) {
                note_declaration({begin, i}), begin = i + 1;
            } else if (t[i].kind == Tok::RBrace) {
                begin = i + 1;
            } else if (t[i].kind == Tok::LParen) {
                i = close(i);
            }
        }
    }
    [[nodiscard]] const Extent* newest_declaration(usize mention) const {
        auto it = declared_at.find(t[mention].sym);
        if (it == declared_at.end()) return nullptr;
        auto after = std::ranges::upper_bound(it->second, mention, {}, &Extent::begin);
        return after == it->second.begin() ? nullptr : &after[-1];
    }
    bool same_meaning(Extent a, Extent b) {
        if (a.begin == b.begin) return true;
        if (a.last - a.begin != b.last - b.begin) return false;
        if (compared.empty()) note_declarations();
        auto [it, fresh] = compared.try_emplace({a.begin, b.begin}, true);
        for (usize i = a.begin, j = b.begin; i <= a.last && fresh && it->second; ++i, ++j) {
            it->second = text(0, t[i]) == text(0, t[j]);
            const Tok before = i > from ? t[i - 1].kind : Tok::Eof;
            if (t[i].kind != Tok::Ident || before == Tok::Dot || before == Tok::Arrow) continue;
            const Extent *x = newest_declaration(i), *y = newest_declaration(j);
            it->second &= !x || !y || same_meaning(*x, *y);
        }
        return it->second;
    }

    [[nodiscard]] String parameter_types(usize open, usize end) const {
        String types;
        for (usize k = open + 1; k < end; ++k) {
            const Tok before = t[k - 1].kind, next = t[k + 1].kind;
            const bool begins_type = before == Tok::LParen || before == Tok::Comma || before == Tok::ColonColon
                || before == Tok::KwConst || before == Tok::KwStruct;
            const bool ends = next == Tok::Comma || next == Tok::RParen || next == Tok::Assign || next == Tok::LBrack;
            if (t[k].kind == Tok::Ident && !begins_type && ends) {
                if (next == Tok::Assign)
                    for (++k; k + 1 < end && t[k + 1].kind != Tok::Comma;)
                        k = opens(t[k + 1].kind) ? close(k + 1) : k + 1;
                continue;
            }
            types += t[k].kind == Tok::Ident ? String(interner().name(t[k].sym)) + " "
                                             : std::to_string(static_cast<int>(t[k].kind)) + ",";
        }
        return types;
    }

    struct Seen {
        usize unit, at;
        u64 body;
        bool defined, shared;
        Extent extent;
    };
    void find_file_locals() {
        if (!lx.several_units) return;
        static const u32 sym_end = interner().intern("__ftl_tu_end"), sym_inline = interner().intern("inline"),
                         sym_consteval = interner().intern("consteval");
        UnorderedMap<String, Vec<Seen>> all;
        Vec<Pair<usize, String>> scopes;
        usize unit = 0;
        String prefix;
        for (usize i = from; i < t.size();) {
            while (!scopes.empty() && i >= scopes.back().first) prefix = scopes.back().second, scopes.pop_back();
            if (t[i].kind == Tok::LBrace) {
                usize k = i;
                const bool ns = opens_namespace(i, k);
                usize e = close(i);
                if (!ns && !opens_linkage(i)) {
                    i = e + 1;
                    continue;
                }
                scopes.push_back({e, prefix});
                if (ns) {
                    for (; k < i; ++k)
                        if (t[k].kind == Tok::Ident) prefix += String(interner().name(t[k].sym)) + "::";
                    if (t[i - 1].kind == Tok::KwNamespace) prefix += "(" + std::to_string(unit) + ")::";
                }
                ++i;
                continue;
            }
            if (is_name(i, sym_end)) ++unit;
            if (!is_target_word(i)) {
                i += t[i].kind == Tok::LParen ? close(i) - i + 1 : 1;
                continue;
            }
            const usize start = i;
            u32 words = 0;
            for (; is_target_word(i); ++i) words |= 1u << word(i);
            const Decl d = declaration(i, words);
            const bool for_host = has(words, WHost) && (pass != Pass::Device || !has(words, WDevice));
            if (d.friend_or_alias || has(words, WGlobal) || has(words, WShared) || for_host
                || (!d.function && d.names.empty()))
                continue;
            const usize name = d.function ? d.name : d.names[0], begin = decl_start(start);
            bool fixed = t[name - 1].kind == Tok::ColonColon;
            bool shared = false;
            for (usize k = begin; k < name; ++k) {
                const Tok x = t[k].kind;
                fixed |= x == Tok::KwStatic || x == Tok::KwExtern
                    || (x == Tok::KwTemplate && t[k + 1].kind == Tok::Lt && t[k + 2].kind == Tok::Gt);
                shared |= x == Tok::KwTemplate || x == Tok::KwInline || x == Tok::KwConstexpr || word(k) == WForceInline
                    || is_name(k, sym_inline) || is_name(k, sym_consteval);
            }
            if (!d.function) {
                if (!fixed && !shared)
                    for (usize n : d.names)
                        all[prefix + String(interner().name(t[n].sym))].push_back({unit, start, 0, true, false, {}});
                i = std::max(i, d.end);
                continue;
            }
            const usize e = close(d.end), body = body_or_semicolon(e + 1);
            const bool defined = is(body, Tok::LBrace);
            const usize last = defined ? close(body) : body;
            u64 hash = 0;
            for (usize k = begin; k <= last && defined; ++k) hash = text(hash, t[k]);
            const String key = prefix + String(interner().name(t[name].sym)) + "(" + parameter_types(d.end, e);
            if (!fixed) all[key].push_back({unit, start, hash, defined, shared, {begin, last}});
            i = last + 1;
        }
        note_file_locals(all);
    }
    void note_file_locals(const UnorderedMap<String, Vec<Seen>>& all) {
        EmbeddedText embedded;
        for (const auto& [key, seen] : all) {
            const Seen* first = nullptr;
            auto differs = [&](const Seen& s) {
                return !(s.shared || first->shared) || s.body != first->body
                    || (!embedded.holds(t[s.at]) && !same_meaning(s.extent, first->extent));
            };
            bool local = false;
            for (const Seen& s : seen) {
                if (!s.defined) continue;
                if (!first) first = &s;
                else local |= s.unit != first->unit && differs(s);
            }
            if (!local) continue;
            for (const Seen& s : seen)
                if (std::ranges::any_of(seen, [&](const Seen& o) { return o.defined && o.unit == s.unit; }))
                    file_local.insert(s.at);
        }
    }

    UnorderedSet<usize> file_local;

    void note_body(usize name, usize open) const {
        const usize end = close(open);
        u64 h = fnv_seed;
        for (usize k = open; k < end; ++k) {
            const Tok x = t[k].kind;
            const u64 value = x == Tok::Ident            ? fnv1a(interner().name(t[k].sym))
                : x == Tok::StrLit || x == Tok::PPNumber ? fnv1a(lx.strings[t[k].str])
                                                         : u64(t[k].ival);
            h = (h ^ u64(x) ^ value) * 1099511628211ULL;
        }
        kernel_bodies.push_back(
            {t[open].line, t[open].col, t[end].line, t[end].col, h, String(interner().name(t[name].sym))});
    }

    [[nodiscard]] bool in_macro(usize k) const {
        return (k && t[k - 1].line == t[k].line && t[k - 1].col == t[k].col)
            || (k + 1 < t.size() && t[k + 1].line == t[k].line && t[k + 1].col == t[k].col);
    }
    template <class T>
    [[nodiscard]] static T& slot(Vec<Pair<u32, T>>& v, u32 name) {
        for (auto& [n, what] : v)
            if (n == name) return what;
        return v.emplace_back(name, T{}).second;
    }
    [[nodiscard]] u8& function_said(usize k, u32 name) const {
        return in_macro(k) ? slot(declared.macro_functions[place(t[k].loc())], name)
                           : declared.functions[place(t[k].loc())];
    }
    [[nodiscard]] Space& variable_said(usize k, u32 name) const {
        return in_macro(k) ? slot(declared.macro_variables[place(t[k].loc())], name)
                           : declared.variables[place(t[k].loc())];
    }
    [[nodiscard]] usize parameter_name(usize k) const {
        usize name = 0;
        auto ends = [](Tok x) { return x == Tok::Comma || x == Tok::RParen || x == Tok::Assign || x == Tok::Semi; };
        for (; k < t.size() && !ends(t[k].kind); ++k) {
            if (t[k].kind == Tok::Ident) name = k;
            else if (opens(t[k].kind)) k = close(k);
            else if (t[k].kind == Tok::Lt) k = angles(k);
        }
        return name;
    }
    static u32 operator_name() {
        static const u32 s = interner().intern("operator");
        return s;
    }

    void body_side(usize k, u8 side) const {
        for (; k < t.size() && t[k].kind != Tok::LBrace; ++k) {
            if (t[k].kind == Tok::Semi || closes(t[k].kind)) return;
            if (opens(t[k].kind)) k = close(k);
        }
        if (k < t.size()) function_said(k, operator_name()) = side;
    }

    void add(usize begin, usize end) {
        out.insert(out.end(), t.begin() + static_cast<isize>(begin), t.begin() + static_cast<isize>(end));
    }

    struct Stub {
        usize body;
        String text;
    };
    Vec<Stub> stubs;
    UnorderedMap<usize, String> parameter_names;
    Vec<usize> limits;
    UnorderedMap<usize, Vec<usize>> body_limits;
    UnorderedSet<usize> unsized;
    usize last_kernel = 0;
    bool own_std = false;

    usize plain_tokens(usize i) {
        static const u32 sym_cuda = interner().intern("cuda"), sym_pragma_operator = interner().intern("_Pragma");
        if (!parameter_names.empty() || !stubs.empty() || !body_limits.empty() || !launch_ends.empty()) return i;
        usize end = i;
        for (; end < t.size(); ++end) {
            const Token& x = t[end];
            if (x.kind == Tok::Hash || x.kind == Tok::Shl) break;
            if (x.kind == Tok::Ident && (word(end) || x.sym == sym_cuda || x.sym == sym_pragma_operator)) break;
        }
        if (end != i) add(i, end);
        return end;
    }
    usize kernel_stub(usize i) {
        const SrcLoc at = t[i].loc();
        code(stubs.back().text, at);
        Token id = t[i];
        id.kind = Tok::IntLit, id.ival = open_stub_id, id.suffix = 0;
        out.push_back(id);
        stubs.pop_back();
        u64 hash = fnv_seed;
        const usize end = close(i);
        for (usize k = i; k < end; ++k) {
            const bool text = t[k].kind == Tok::StrLit || t[k].kind == Tok::PPNumber;
            hash = (hash ^ u64(t[k].kind) ^ (text ? fnv1a(lx.strings[t[k].str]) : u64(t[k].ival))) * 1099511628211ULL;
        }
        code(", __ftl_a); (void)" + std::to_string(hash >> 2) + "; }", at);
        return end + 1;
    }
    usize unroll_directive(usize i) {
        auto before_loop = [&](usize k) { return is(k, Tok::KwFor) || is(k, Tok::KwWhile) || is(k, Tok::KwDo); };
        const Token at = t[i];
        const usize begin = i + 3;
        usize end = begin;
        while (end < t.size() && t[end].line == at.line && !before_loop(end)) ++end;
        if (end > begin && before_loop(end)) {
            ident("__ftl_unroll", at), code("(", at.loc());
            add(begin, end);
            code(")", at.loc());
        } else if (Cuda::device() && before_loop(end)) {
            t[end].suffix = Cuda::unroll_fully;
        }
        return end;
    }
    usize limits_of_body(usize i, const Vec<usize>& words) {
        out.push_back(t[i++]);
        for (usize limit : words) {
            code("__ftl" + String(interner().name(t[limit].sym)) + "<(", t[i].loc());
            for (usize k = limit + 2, end = close(limit + 1); k < end; ++k) {
                if (t[k].kind == Tok::Comma) {
                    code("), (", t[k].loc());
                    continue;
                }
                out.push_back(t[k]);
                for (usize e = opens(t[k].kind) ? close(k) : t[k].kind == Tok::Lt ? angles(k) : k; k < e;)
                    out.push_back(t[++k]);
            }
            code(")>();", t[i].loc());
        }
        return i;
    }
    usize other_token(usize i) {
        static const u32 sym_pragma = interner().intern("pragma"), sym_unroll = interner().intern("unroll"),
                         sym_pragma_operator = interner().intern("_Pragma"), sym_cuda = interner().intern("cuda"),
                         sym_std = interner().intern("std"), sym_own_std = interner().intern("__ftl_own_std"),
                         sym_barrier = interner().intern("barrier");
        if (is(i, Tok::Hash) && is_name(i + 1, sym_pragma) && is_name(i + 2, sym_unroll)) return unroll_directive(i);
        if (is_name(i, sym_pragma_operator) && is(i + 2, Tok::StrLit)
            && lx.strings[t[i + 2].str].starts_with("unroll")) {
            ident("__ftl_unroll", t[i]), code("(" + lx.strings[t[i + 2].str].substr(6) + ")", t[i].loc());
            return i + 4;
        }
        if (is_name(i, sym_cuda)) {
            own_std |= is_name(i + 3, sym_own_std);
            if (own_std && is(i + 1, Tok::ColonColon) && is_name(i + 2, sym_std)) {
                if (!is(i + 3, Tok::ColonColon) || !is_name(i + 4, sym_barrier)) return i + 2;
                code("cuda::__ftl_std_barrier", t[i].loc());
                return i + 5;
            }
        }
        if (!body_limits.empty())
            if (auto it = body_limits.find(i); it != body_limits.end()) return limits_of_body(i, it->second);
        if (is(i, Tok::Shl) && is(i + 1, Tok::Lt)) {
            if (launch(i)) return i;
            fatal(t[i].loc(), "a kernel launch needs the form 'kernel<<<grid, block>>>(arguments)'");
        }
        out.push_back(t[i]);
        if (!launch_ends.empty() && launch_ends.back() == i) out.push_back(t[i]), launch_ends.pop_back();
        return i + 1;
    }
    usize attribute_word(usize i) {
        const SrcLoc at = t[i].loc();
        const bool has_arguments = is(i + 1, Tok::LParen);
        switch (word(i)) {
            case WAttribute:
            case WAlignas: {
                const usize end = has_arguments && word(i) == WAttribute ? close(i + 1) + 1 : i + 1;
                add(i, end);
                return end;
            }
            case WForceInline: code("inline __attribute__((always_inline))", at); return i + 1;
            case WNoInline: code("__attribute__((noinline))", at); return i + 1;
            case WAlign: {
                if (!has_arguments) return i + 1;
                const usize end = close(i + 1) + 1;
                code("__attribute__((aligned", at);
                add(i + 1, end);
                code("))", at);
                return end;
            }
            case WKernelLimit:
                if (!has_arguments) return i + 1;
                limits.push_back(i);
                return close(i + 1) + 1;
            case WGridConst:
                if (usize name = parameter_name(i + 1)) t[name].suffix |= SufGridConstantName;
                return i + 1;
            default: return i + 1;
        }
    }
    void note_function(const Decl& d, u32 words, usize start, usize end) {
        Token& name = t[d.name];
        u8& side = function_said(d.name, name.sym);
        if (has(words, WHost)) side |= HostSide;
        if (has(words, WDevice)) side |= DeviceSide;
        if (has(words, WGlobal)) side |= KernelSide, name.suffix |= SufKernel;
        const u8 said = side;
        if (interner().name(name.sym) == "operator") body_side(d.end, said);
        for (usize k = declarator_start(d.name); k < d.name; ++k) function_said(k, name.sym) = said;
        if (!has(words, WGlobal) || last_kernel == d.name) return;
        last_kernel = d.name;
        const usize body = body_or_semicolon(close(d.end) + 1);
        const bool defined = is(body, Tok::LBrace);
        if (pass == Pass::Device && defined) {
            std::erase_if(limits, [&](usize k) {
                return std::any_of(
                    t.begin() + static_cast<isize>(close(k + 1)), t.begin() + static_cast<isize>(start),
                    [](const Token& x) { return x.kind == Tok::Semi || x.kind == Tok::RBrace; });
            });
            for (usize k = end; k < d.name; ++k)
                if (word(k) == WKernelLimit && t[k + 1].kind == Tok::LParen) limits.push_back(k);
            if (!limits.empty()) body_limits[body] = limits;
        }
        limits.clear();
        if (pass == Pass::Host && defined) {
            stubs.push_back({body, stub(d.end, parameter_names)});
            note_body(d.name, body);
        }
    }
    void note_variables(const Decl& d, u32 words) {
        const bool shared = has(words, WShared);
        for (usize n : d.names) {
            Space& space = variable_said(n, t[n].sym);
            const bool dynamic = shared && is(n + 1, Tok::LBrack) && is(n + 2, Tok::RBrack);
            const Space wanted = dynamic ? Space::SharedDynamic
                : shared                 ? Space::Shared
                : has(words, WConstant)  ? Space::Const
                : has(words, WManaged)   ? Space::Managed
                : has(words, WDevice)    ? Space::Global
                                         : Space::None;
            if (space == Space::None || (space == Space::Global && wanted != Space::None)) space = wanted;
            const Space said = space;
            for (usize k = declarator_start(n); k < n; ++k) variable_said(k, t[n].sym) = said;
            if (dynamic) unsized.insert(n + 1);
            if (shared) t[n].suffix |= SufShared;
        }
    }
    usize shared_variables(const Decl& d, usize start, usize i) {
        bool is_static = false, is_extern = false;
        for (usize k = decl_start(start); k < d.end && k < d.names[0]; ++k) {
            is_static |= t[k].kind == Tok::KwStatic;
            is_extern |= t[k].kind == Tok::KwExtern;
        }
        auto ends = [](Tok x) { return x == Tok::Semi || x == Tok::LBrace || x == Tok::RBrace; };
        if (is_extern)
            for (usize k = out.size(); k > 0 && !ends(out[k - 1].kind); --k)
                if (out[k - 1].kind == Tok::KwExtern) out.erase(out.begin() + static_cast<isize>(k - 1));
        while (word(i) == WAlignas && t[i + 1].kind == Tok::LParen) {
            const usize end = close(i + 1) + 1;
            add(i, end);
            i = end;
        }
        if (!is_static) {
            Token x = t[start];
            x.kind = Tok::KwStatic;
            usize to = out.size();
            while (to > 0 && (out[to - 1].kind == Tok::KwConst || out[to - 1].kind == Tok::KwVolatile)) --to;
            if (to > 0 && out[to - 1].kind == Tok::Star)
                while (to > 0 && !ends(out[to - 1].kind) && out[to - 1].kind != Tok::Colon) --to;
            else to = out.size();
            out.insert(out.begin() + static_cast<isize>(to), x);
        }
        for (; i < d.end; ++i) {
            if (t[i].kind != Tok::KwExtern && !is_target_word(i)) out.push_back(t[i]);
            if (!unsized.contains(i)) continue;
            Token one = t[start];
            one.kind = Tok::IntLit, one.ival = 1, one.suffix = 0;
            out.push_back(one);
        }
        return i;
    }
    usize target_words(usize i) {
        const usize start = i;
        if (!file_local.empty() && file_local.contains(start)) {
            Token x = t[start];
            x.kind = Tok::KwStatic, x.suffix = 0;
            out.push_back(x);
        }
        u32 words = 0;
        for (; is_target_word(i); ++i) words |= 1u << word(i);
        const Tok before = out.empty() ? Tok::Eof : out.back().kind;
        const bool lambda = before == Tok::RBrack ? is(i, Tok::LParen) || is(i, Tok::LBrace)
                                                  : before == Tok::Gt && is(i, Tok::LParen);
        if (lambda) {
            const u8 host = has(words, WHost) ? HostSide : 0, device = has(words, WDevice) ? DeviceSide : 0;
            const u8 side = host | device;
            function_said(i, operator_name()) = side;
            body_side(i, side);
            return i;
        }
        const Decl d = declaration(i, words);
        if (d.friend_or_alias) return i;
        if (d.function) {
            note_function(d, words, start, i);
            return i;
        }
        note_variables(d, words);
        if (!has(words, WShared)) return i;
        if (d.names.empty()) fatal(t[start].loc(), "'__shared__' needs a variable to declare");
        return shared_variables(d, start, i);
    }

    void run() {
        out.reserve(t.size() - from + 256);
        find_file_locals();
        for (usize i = from; i < t.size();) {
            if (const usize next = plain_tokens(i); next != i) {
                i = next;
                continue;
            }
            if (!parameter_names.empty())
                if (auto it = parameter_names.find(i); it != parameter_names.end()) ident(it->second.c_str(), t[i]);
            if (!stubs.empty() && stubs.back().body == i) i = kernel_stub(i);
            else if (!word(i)) i = other_token(i);
            else if (is_target_word(i)) i = target_words(i);
            else i = attribute_word(i);
        }
        t.resize(from);
        t.insert(t.end(), out.begin(), out.end());
    }
};

}

static void plain_words(Vec<Token>& t, usize from) {
    static const u32 attribute = interner().intern("__attribute__");
    static const Pair<u32, u32> words[] = {
        {interner().intern("device"), interner().intern("__device__")},
        {interner().intern("host"), interner().intern("__host__")},
        {interner().intern("global"), interner().intern("__global__")},
        {interner().intern("shared"), interner().intern("__shared__")},
        {interner().intern("constant"), interner().intern("__constant__")},
        {interner().intern("managed"), interner().intern("__managed__")},
    };
    const usize n = t.size();
    usize out = from;
    auto keep = [&](usize i, usize count) {
        if (out != i) std::memmove(&t[out], &t[i], count * sizeof(Token));
        out += count;
    };
    for (usize i = from; i < n;) {
        const Token *x = &t[i], *end = t.data() + n;
        while (x < end && x->sym != attribute) ++x;
        const usize before = static_cast<usize>(x - &t[i]);
        keep(i, before), i += before;
        if (i == n) break;
        if (t[i].kind == Tok::Ident && i + 5 < n && t[i + 1].kind == Tok::LParen && t[i + 2].kind == Tok::LParen
            && t[i + 3].kind == Tok::Ident && t[i + 4].kind == Tok::RParen && t[i + 5].kind == Tok::RParen)
            if (auto w = std::ranges::find(words, t[i + 3].sym, &Pair<u32, u32>::first); w != std::end(words)) {
                t[out] = t[i + 3];
                t[out++].sym = w->second;
                i += 6;
                continue;
            }
        keep(i++, 1);
    }
    t.resize(out);
}

static bool has_device_code(const Vec<Token>& tokens, usize from) {
    static const u32 device = interner().intern("__device__"), shared = interner().intern("__shared__"),
                     kernel = interner().intern("__global__"), constant = interner().intern("__constant__"),
                     managed = interner().intern("__managed__");
    EmbeddedText embedded;
    if (default_device) return true;
    return std::any_of(tokens.begin() + static_cast<isize>(from), tokens.end(), [&](const Token& t) {
        if (t.kind != Tok::Ident) return false;
        if (t.sym == kernel || t.sym == constant || t.sym == managed) return true;
        return (t.sym == device || t.sym == shared) && !embedded.holds(t);
    });
}

bool rewrite_tokens(LexResult& lx, usize from) {
    declared = {}, kernel_bodies.clear();
    plain_words(lx.tokens, from);
    if (device() && beside_host && !has_device_code(lx.tokens, from)) return false;
    Rewriter(lx, from).run();
    return true;
}

}

const Ftl::Own::File* Ftl::Own::cuda_file(StringView path) { return Cuda::embedded_file(path); }

bool Ftl::Cuda::needed_elsewhere(const Func* f) {
    const char* file = "";
    u32 line = 0;
    diag_line_file(f->loc.line, &file, &line);
    return (side_of(f) & (DeviceSide | KernelSide)) || StringView(file).starts_with(Own::root);
}
