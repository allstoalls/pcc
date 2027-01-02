// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/openmp.h"

#include "cuda/cuda.h"

namespace Ftl::OpenMP {

namespace {

struct Range {
    usize from = 0, to = 0;
    [[nodiscard]] bool empty() const { return from >= to; }
};
struct Clause {
    StringView name;
    Range args;
};
struct Directive {
    SrcLoc at;
    Vec<StringView> words;
    Vec<Clause> clauses;
    usize end = 0;
    [[nodiscard]] bool is(StringView word) const { return std::ranges::contains(words, word); }
    [[nodiscard]] const Clause* clause(StringView name) const {
        auto it = std::ranges::find(clauses, name, &Clause::name);
        return it == clauses.end() ? nullptr : &*it;
    }
    [[nodiscard]] String text() const {
        String s;
        for (StringView w : words) s += (s.empty() ? "" : " ") + String(w);
        return s;
    }
};

constexpr StringView composed[] = {
    "parallel", "for", "sections", "master", "masked", "simd", "taskloop", "target", "teams", "distribute",
    "loop",
};
constexpr StringView alone[] = {
    "barrier", "flush", "taskwait", "taskyield", "cancel", "cancellation", "nothing", "requires",
    "threadprivate", "declare", "end", "begin", "assumes", "error", "interop", "depobj", "scan",
};
constexpr StringView data_clauses[] = {"private", "firstprivate", "lastprivate", "linear", "reduction"};
constexpr StringView hints[] = {
    "shared", "default", "proc_bind", "schedule", "collapse", "ordered", "nowait", "num_threads", "if",
    "copyin", "copyprivate", "map", "device", "is_device_ptr", "has_device_addr", "use_device_ptr",
    "use_device_addr", "num_teams", "thread_limit", "defaultmap", "dist_schedule", "safelen", "simdlen",
    "aligned", "nontemporal", "order", "allocate", "uses_allocators", "untied", "mergeable", "final",
    "priority", "grainsize", "num_tasks", "nogroup", "depend", "bind", "filter", "hint", "threads", "simd",
    "from", "to", "read", "write", "update", "capture", "seq_cst", "acq_rel", "acquire", "release",
    "relaxed", "", "holds", "affinity",
};

struct Rewriter {
    LexResult& lx;
    Vec<Token>& t;
    usize from;
    const Vec<u8>* unit_langs;
    bool cxx;
    int count = 0;
    const u32 marker = interner().intern(directive_name), unit_end = interner().intern("__ftl_tu_end");
    SrcLoc place{};
    usize unit = 0;
    Vec<Token> out;

    [[nodiscard]] usize close(usize k) const {
        int d = 0;
        for (; k < t.size(); ++k)
            if ((d += nesting(t[k].kind)) == 0) return k;
        return t.size() - 1;
    }
    [[nodiscard]] StringView word(usize k) const {
        if (t[k].kind == Tok::Ident) return interner().name(t[k].sym);
        const char* keyword = keyword_text(t[k].kind);
        return keyword ? keyword : StringView();
    }
    [[nodiscard]] bool is_directive(usize k) const { return t[k].kind == Tok::Ident && t[k].sym == marker; }
    [[nodiscard]] String number() { return std::to_string(count++); }

    void code(StringView text) {
        const usize from = out.size();
        lex_code(text, place, lx, out);
        for (usize k = from; k < out.size(); ++k)
            if (out[k].kind == Tok::Amp) out[k].suffix |= SufAddress;
    }
    void copy(Range r) {
        for (usize k = r.from; k < r.to;) {
            if (is_directive(k)) {
                const SrcLoc outer = place;
                k = directive(k);
                place = outer;
                continue;
            }
            if (t[k].kind == Tok::Ident && t[k].sym == unit_end && unit_langs)
                cxx = (*unit_langs)[min(++unit, unit_langs->size() - 1)];
            out.push_back(t[k++]);
        }
    }

    [[nodiscard]] Directive read(usize k) const {
        Directive d{t[k].loc(), {}, {}, close(k + 1) + 1};
        const usize end = d.end - 1;
        k += 2;
        for (; k < end; ++k) {
            const StringView w = word(k);
            const bool more = d.words.empty()
                || (std::ranges::contains(composed, d.words[0]) && std::ranges::contains(composed, w))
                || (d.words.size() == 1
                    && (d.words[0] == "declare" || d.words[0] == "begin" || d.words[0] == "end"
                        || d.words[0] == "cancellation"))
                || (d.words[0] == "target" && d.words.size() < 3
                    && (w == "data" || w == "enter" || w == "exit" || w == "update"));
            if (!more || w.empty()) break;
            d.words.push_back(w);
        }
        while (k < end) {
            if (t[k].kind == Tok::Comma) {
                ++k;
                continue;
            }
            Clause c{word(k), {}};
            if (!c.name.empty()) ++k;
            else if (t[k].kind != Tok::LParen) fatal(t[k].loc(), "expected a clause of '#pragma omp {}'", d.text());
            if (k < end && t[k].kind == Tok::LParen) c.args = {k + 1, close(k)}, k = c.args.to + 1;
            d.clauses.push_back(c);
        }
        return d;
    }
    [[nodiscard]] bool stands_alone(const Directive& d) const {
        return d.words.empty() || std::ranges::contains(alone, d.words[0])
            || (d.words[0] == "ordered" && d.clause("depend"))
            || (d.words[0] == "target" && (d.is("enter") || d.is("exit") || d.is("update")));
    }

    [[nodiscard]] usize statement_end(usize k) const {
        for (;;) {
            const StringView w = word(k);
            if (is_directive(k)) {
                const Directive d = read(k);
                k = d.end;
                if (stands_alone(d)) return k;
            } else if (t[k].kind == Tok::LBrack && t[k + 1].kind == Tok::LBrack) {
                k = close(k) + 1;
            } else if (t[k].kind == Tok::LBrace) {
                return close(k) + 1;
            } else if (t[k].kind == Tok::KwIf) {
                while (t[k].kind != Tok::LParen && t[k].kind != Tok::LBrace) ++k;
                k = statement_end(t[k].kind == Tok::LParen ? close(k) + 1 : k);
                if (t[k].kind != Tok::KwElse) return k;
                ++k;
            } else if (t[k].kind == Tok::KwFor || t[k].kind == Tok::KwWhile || t[k].kind == Tok::KwSwitch) {
                k = close(k + 1) + 1;
            } else if (t[k].kind == Tok::KwDo || w == "try") {
                k = statement_end(k + 1);
                while (word(k) == "catch") k = close(close(k + 1) + 1) + 1;
                if (w == "try") return k;
            } else if (t[k].kind == Tok::Ident && t[k + 1].kind == Tok::Colon) {
                k += 2;
            } else {
                while (t[k].kind != Tok::Semi && t[k].kind != Tok::RBrace && t[k].kind != Tok::Eof)
                    k = opens(t[k].kind) ? close(k) + 1 : k + 1;
                return k + (t[k].kind == Tok::Semi);
            }
        }
    }

    void check_exits(const Directive& d, Range r, bool loop) const {
        usize inner = loop ? r.from : r.to;
        usize start = r.from;
        for (usize k = r.from; k < r.to; ++k) {
            while (k < r.to && is_directive(k)) k = start = read(k).end;
            if (k >= r.to) break;
            const Tok x = t[k].kind, before = t[k - 1].kind;
            const bool operand = k > start
                && (before == Tok::Ident || before == Tok::RParen || before == Tok::RBrack || before == Tok::StrLit);
            if ((x == Tok::LBrack && !operand && t[k + 1].kind != Tok::LBrack) || x == Tok::KwStruct
                || x == Tok::KwClass) {
                usize q = x == Tok::LBrack ? close(k) + 1 : k + 1;
                while (q < r.to && t[q].kind != Tok::LBrace && t[q].kind != Tok::Semi && !closes(t[q].kind))
                    q = t[q].kind == Tok::LParen ? close(q) + 1 : q + 1;
                if (t[q].kind == Tok::LBrace) k = close(q);
            } else if (x == Tok::KwFor || x == Tok::KwWhile || x == Tok::KwDo || x == Tok::KwSwitch) {
                if (k >= inner) inner = statement_end(k);
            } else if (x == Tok::KwReturn || (x == Tok::KwBreak && loop && k >= inner)) {
                fatal(t[k].loc(), "'{}' leaves the region of '#pragma omp {}'", word(k), d.text());
            }
        }
    }

    [[nodiscard]] StringView deduced() const { return cxx ? "auto" : "__auto_type"; }
    [[nodiscard]] String type_at(const String& pointer) const {
        return (cxx ? "__typeof__(*" : "typeof_unqual(*") + pointer + ")";
    }
    void assign(const String& to, const String& from, const String& like) {
        if (!cxx) return code("__builtin_memcpy(" + to + ", " + from + ", sizeof " + like + ");");
        code("{ typedef __typeof__");
        out.back().suffix = SufElement;
        code("(" + like + ") __omp_t; typedef __typeof__");
        out.back().suffix = SufElement | SufSource;
        code("(" + like + ") __omp_from; for (unsigned long __omp_k = 0; __omp_k < sizeof " + like
             + " / sizeof(__omp_t); ++__omp_k) ((__omp_t*)" + to + ")[__omp_k] = ((__omp_from*)" + from
             + ")[__omp_k]; }");
    }

    struct Item {
        StringView kind;
        String name, outer;
        String op;
        Range section, step;
        bool last_too = false;
    };
    [[nodiscard]] String reduction_name(Range r) const {
        static constexpr Pair<Tok, StringView> names[] = {
            {Tok::Plus, "add"}, {Tok::Minus, "add"}, {Tok::Star, "mul"}, {Tok::Amp, "and"},
            {Tok::Pipe, "or"}, {Tok::Caret, "xor"}, {Tok::AmpAmp, "all"}, {Tok::PipePipe, "any"},
        };
        if (r.to - r.from == 1)
            for (auto [kind, name] : names)
                if (t[r.from].kind == kind) return String(name);
        if (r.empty() || t[r.to - 1].kind != Tok::Ident) fatal(place, "unknown reduction operator");
        return String(word(r.to - 1));
    }
    [[nodiscard]] String identity(const Item& v, const String& type) const {
        if (v.op == "min" || v.op == "max") return "*" + v.outer;
        return v.op == "and" ? "(" + type + ")~0LL" : v.op == "mul" || v.op == "all" ? "1" : "0";
    }
    [[nodiscard]] String combine(const Item& v, const String& into, const String& value) const {
        if (cxx) return "__ftl_omp_combine_" + v.op + "(" + into + ", " + value + ");";
        if (v.op == "min" || v.op == "max")
            return "if (" + value + (v.op == "min" ? " < " : " > ") + into + ") " + into + " = " + value + ";";
        static constexpr Pair<StringView, StringView> signs[] = {
            {"add", "+"}, {"mul", "*"}, {"and", "&"}, {"or", "|"}, {"xor", "^"}, {"all", "&&"},
            {"any", "||"},
        };
        auto sign = std::ranges::find(signs, StringView(v.op), &Pair<StringView, StringView>::first);
        if (sign == std::end(signs))
            fatal(place, "FTLC does not support the OpenMP reduction '{}' in C, only the built-in ones", v.op);
        return into + " = " + into + " " + String(sign->second) + " " + value + ";";
    }

    void element_type(const Item& v) {
        code("typedef __typeof__");
        out.back().suffix = SufElement;
        code("(" + (v.section.empty() ? "*" + v.outer : v.outer + "[0]") + ") " + v.outer + "_own_t;");
    }
    [[nodiscard]] static String initial(const Item& v) {
        return "[&](void* __omp_to, " + v.outer + "_own_t& __omp_from) { __ftl_omp_init_" + v.op
            + "(__omp_to, __omp_from); }";
    }
    [[nodiscard]] static String each_element(const Item& v) {
        return "for (unsigned long __omp_k = 0; __omp_k < sizeof " + v.name + " / sizeof(" + v.outer
            + "_own_t); ++__omp_k) ";
    }
    [[nodiscard]] static String element(const Item& v, const String& pointer) {
        return "((" + v.outer + "_own_t*)" + pointer + ")[__omp_k]";
    }

    [[nodiscard]] static int angles(Tok k) { return k == Tok::Lt ? 1 : k == Tok::Gt ? -1 : k == Tok::Shr ? -2 : 0; }
    [[nodiscard]] Vec<Range> list(Range r, bool types = false) const {
        Vec<Range> v;
        int inner = 0;
        for (usize k = r.from, start = k; k <= r.to && !r.empty(); ++k) {
            if (k < r.to && (t[k].kind != Tok::Comma || inner > 0)) {
                if (opens(t[k].kind)) k = close(k);
                else if (types) inner += angles(t[k].kind);
                continue;
            }
            v.push_back({start, k});
            start = k + 1;
        }
        return v;
    }
    [[nodiscard]] usize find(Range r, Tok kind) const {
        for (usize k = r.from; k < r.to; ++k) {
            if (t[k].kind == kind) return k;
            if (opens(t[k].kind)) k = close(k);
            else if (kind == Tok::Colon && t[k].kind == Tok::Question) k = find({k + 1, r.to}, kind);
        }
        return r.to;
    }

    [[nodiscard]] Vec<Item> data_items(const Directive& d) {
        Vec<Item> items;
        for (const Clause& c : d.clauses) {
            if (!std::ranges::contains(data_clauses, c.name)) continue;
            Range names = c.args, step{};
            String op;
            const usize colon = find(c.args, Tok::Colon);
            if (c.name == "reduction") {
                if (colon == c.args.to) fatal(d.at, "expected 'operator:' in the reduction clause");
                Range said{c.args.from, colon};
                if (usize comma = find(said, Tok::Comma); comma != said.to) {
                    if (word(said.from) != "default")
                        fatal(d.at, "FTLC does not support OpenMP's '{}' reductions", word(said.from));
                    said.from = comma + 1;
                }
                op = reduction_name(said), names.from = colon + 1;
            } else if (colon != c.args.to) {
                if (c.name != "linear") fatal(d.at, "FTLC does not support this form of OpenMP's '{}' clause", c.name);
                names.to = colon, step = {colon + 1, c.args.to};
            }
            for (Range r : list(names)) {
                Item v{c.name, String(word(r.from)), "__omp_v" + number(), op, {}, step};
                if (t[r.from].kind != Tok::Ident
                    || (r.to - r.from > 1
                        && (c.name != "reduction" || t[r.from + 1].kind != Tok::LBrack
                            || close(r.from + 1) + 1 != r.to)))
                    fatal(d.at, "FTLC does not support this item of OpenMP's '{}' clause", c.name);
                if (r.to - r.from > 1) v.section = {r.from + 2, r.to - 1};
                auto other = std::ranges::find_if(items, [&](const Item& o) { return o.name == v.name; });
                if (other == items.end()) {
                    items.push_back(v);
                    continue;
                }
                if (v.kind == "firstprivate") other->kind = v.kind;
                else if (v.kind != "lastprivate") continue;
                other->last_too = true;
            }
        }
        return items;
    }
    void outer_address(const Item& v) {
        if (v.section.empty()) return code(String(deduced()) + " " + v.outer + " = &" + v.name + ";");
        const usize colon = find(v.section, Tok::Colon);
        if (colon + 1 >= v.section.to)
            fatal(place, "a reduction of an array section needs its length: '{}[from:length]'", v.name);
        code("const long " + v.outer + "_from = ");
        if (colon == v.section.from) code("0");
        else copy({v.section.from, colon});
        code("; const long " + v.outer + "_size = ");
        copy({colon + 1, v.section.to});
        code("; " + String(deduced()) + " " + v.outer + " = &" + v.name + "[" + v.outer + "_from];");
    }
    void own_section(const Item& v) {
        const String type = type_at(v.outer), own = v.outer + "_own";
        if (cxx) {
            element_type(v);
            code("::__ftl_omp::Buffer<" + own + "_t> " + own + "((" + own + "_t*)" + v.outer + ", " + v.outer
                 + "_size * sizeof(" + type + ") / sizeof(" + own + "_t), " + initial(v) + "); " + type + "* " + v.name
                 + " = (" + type + "*)" + own + ".at - " + v.outer + "_from;");
            return;
        }
        const String first_value = v.op == "min" || v.op == "max" ? v.outer + "[__omp_k]" : identity(v, type);
        code(type + "* " + own + " = (" + type + "*)__ftl_omp_allocate(" + v.outer + "_size * sizeof(" + type
             + ")); for (long __omp_k = 0; __omp_k < " + v.outer + "_size; ++__omp_k) " + own + "[__omp_k] = "
             + first_value + "; " + type + "* " + v.name + " = " + own + " - " + v.outer + "_from;");
    }
    void own_variable(const Item& v) {
        const String type = type_at(v.outer), own = v.outer + "_own";
        if (v.kind == "firstprivate") {
            if (cxx) {
                code(type + " " + v.name + " =");
                out.back().suffix = SufCopy;
                code("*" + v.outer + ";");
            } else
                code(type + " " + v.name + "; __builtin_memcpy(&" + v.name + ", " + v.outer + ", sizeof " + v.name
                     + ");");
        } else if (v.kind == "reduction") {
            element_type(v);
            code(type + " " + v.name);
            if (cxx) {
                code("=");
                out.back().suffix = SufCopy;
                code("::__ftl_omp::build((" + own + "_t*)&" + v.name + ", (" + own + "_t*)" + v.outer + ", sizeof "
                     + v.name + " / sizeof(" + own + "_t), " + initial(v) + ");");
            } else
                code("; " + each_element(v) + element(v, "&" + v.name) + " = "
                     + (v.op == "min" || v.op == "max" ? element(v, v.outer) : identity(v, own + "_t")) + ";");
        } else {
            code(type + " " + v.name + ";");
            if (v.kind != "linear") return;
            code("const " + type + " " + own + "_first = *" + v.outer + "; const long " + own + "_step = ");
            if (v.step.empty()) code("1");
            else copy(v.step);
            code(";");
        }
    }
    void enter_data(const Vec<Item>& items) {
        if (items.empty()) return;
        code("{");
        for (const Item& v : items) outer_address(v);
        code("{");
        for (const Item& v : items)
            if (v.section.empty()) own_variable(v);
            else own_section(v);
    }
    void leave_data(const Vec<Item>& items, const String& loop = {}, bool whole = false) {
        if (items.empty()) return;
        if (!whole && std::ranges::any_of(items, [](const Item& v) {
                return v.last_too || v.kind == "linear" || v.kind == "reduction";
            }))
            code("__ftl_omp_barrier();");
        for (const Item& v : items) {
            if (v.kind == "linear")
                code("if (" + loop + ".last) *" + v.outer + " = " + v.outer + "_own_first + " + loop + ".count * "
                     + v.outer + "_own_step;");
            if (v.kind == "lastprivate" || v.last_too) {
                code("if (" + loop + ".last)");
                assign(v.outer, "&" + v.name, v.name);
            }
        }
        if (std::ranges::any_of(items, [](const Item& v) { return v.kind == "reduction"; })) {
            code("__ftl_omp_team_lock();");
            for (const Item& v : items) {
                if (v.kind != "reduction") continue;
                const String own = v.outer + "_own";
                if (v.section.empty())
                    code(each_element(v) + combine(v, element(v, v.outer), element(v, "&" + v.name)));
                else
                    code("for (long __omp_k = 0; __omp_k < " + v.outer + "_size; ++__omp_k) "
                         + combine(v, v.outer + "[__omp_k]",
                                   (cxx ? "((" + type_at(v.outer) + "*)" + own + ".at)" : own) + "[__omp_k]"));
            }
            code("__ftl_omp_team_unlock();");
            for (const Item& v : items)
                if (!cxx && !v.section.empty()) code("__ftl_omp_release(" + v.outer + "_own);");
        }
        code("}}");
    }

    struct Level {
        usize name = 0;
        bool declared = false;
        Range init, bound, step, next, range;
        String compare, down;
    };
    [[noreturn]] void bad_loop(usize k) const {
        fatal(t[k].loc(), "OpenMP can divide only a loop of the form 'for (type i = first; i < end; i += step)'");
    }
    [[nodiscard]] Level level(usize loop) const {
        const Range head{loop + 2, close(loop + 1)};
        Level l;
        const usize first = find(head, Tok::Semi);
        if (first == head.to) {
            const usize colon = find(head, Tok::Colon);
            if (colon == head.to || !cxx) bad_loop(loop);
            l.declared = true, l.init = {head.from, colon}, l.range = {colon + 1, head.to};
            return l;
        }
        const usize second = find({first + 1, head.to}, Tok::Semi);
        l.init = {head.from, first}, l.next = {second + 1, head.to};
        usize name = find(l.init, Tok::Assign);
        if (name == l.init.to)
            for (usize k = l.init.from; k < l.init.to; ++k)
                if (opens(t[k].kind) && close(k) + 1 == l.init.to) name = k;
        if (name == l.init.to || name == l.init.from || t[name - 1].kind != Tok::Ident) bad_loop(loop);
        l.name = name - 1, l.declared = l.name != l.init.from;
        auto is_variable = [&](usize k) { return t[k].kind == Tok::Ident && t[k].sym == t[l.name].sym; };
        static constexpr struct {
            Tok kind;
            const char *same, *swapped;
        } tests[] = {
            {Tok::Lt, "<", ">"}, {Tok::Le, "<=", ">="}, {Tok::Gt, ">", "<"}, {Tok::Ge, ">=", "<="},
            {Tok::Ne, "!=", "!="},
        };
        const Range test{first + 1, second};
        if (test.to - test.from < 3) bad_loop(loop);
        for (const auto& c : tests) {
            if (is_variable(test.from) && t[test.from + 1].kind == c.kind)
                l.compare = c.same, l.bound = {test.from + 2, test.to};
            else if (is_variable(test.to - 1) && t[test.to - 2].kind == c.kind)
                l.compare = c.swapped, l.bound = {test.from, test.to - 2};
        }
        const Range n = l.next;
        const usize size = n.to - n.from;
        if (size < 2 || l.compare.empty()) bad_loop(loop);
        const usize sign = is_variable(n.from) ? n.from + 1 : n.from;
        const Tok s = t[sign].kind;
        if (size == 2 && (s == Tok::PlusPlus || s == Tok::MinusMinus) && (sign > n.from || is_variable(n.to - 1))) {
            l.down = s == Tok::MinusMinus ? "-" : "";
        } else if (sign > n.from && (s == Tok::PlusEq || s == Tok::MinusEq)) {
            l.down = s == Tok::MinusEq ? "-" : "", l.step = {sign + 1, n.to};
        } else if (sign > n.from && s == Tok::Assign && size > 4) {
            if (is_variable(sign + 1) && (t[sign + 2].kind == Tok::Plus || t[sign + 2].kind == Tok::Minus))
                l.down = t[sign + 2].kind == Tok::Minus ? "-" : "", l.step = {sign + 3, n.to};
            else if (is_variable(n.to - 1) && t[n.to - 2].kind == Tok::Plus) l.step = {sign + 1, n.to - 2};
            else bad_loop(loop);
            if (!l.down.empty() && (find(l.step, Tok::Plus) != l.step.to || find(l.step, Tok::Minus) != l.step.to))
                bad_loop(loop);
        } else {
            bad_loop(loop);
        }
        return l;
    }
    [[nodiscard]] i64 collapsed(const Directive& d) const {
        const Clause* c = d.clause("collapse");
        if (!c) return 1;
        if (c->args.to - c->args.from != 1 || t[c->args.from].kind != Tok::IntLit)
            fatal(d.at, "FTLC needs a number in OpenMP's 'collapse' clause");
        return t[c->args.from].ival;
    }
    [[nodiscard]] Vec<Item> counters(const Directive& d, usize loop, const Vec<Item>& named) {
        Vec<Item> v;
        const usize end = statement_end(loop);
        for (i64 left = collapsed(d); left > 0 && loop < end && t[loop].kind == Tok::KwFor; --left) {
            const String name(word(loop + 2));
            if (t[loop + 2].kind == Tok::Ident && t[loop + 3].kind == Tok::Assign
                && std::ranges::none_of(named, [&](const Item& o) { return o.name == name; }))
                v.push_back({d.is("simd") && (d.is("for") || d.is("taskloop")) ? "lastprivate" : "private", name, "__omp_v" + number(), {}, {}, {}});
            loop = close(loop + 1) + 1;
            while (loop < end && t[loop].kind != Tok::KwFor) ++loop;
        }
        return v;
    }
    [[nodiscard]] Vec<Level> levels(const Directive& d, usize loop, Range& body) const {
        const i64 depth = collapsed(d);
        Vec<Level> v;
        for (;;) {
            if (t[loop].kind != Tok::KwFor)
                fatal(t[loop].loc(), "expected a 'for' loop after '#pragma omp {}'", d.text());
            v.push_back(level(loop));
            const usize start = close(loop + 1) + 1;
            body = {start, statement_end(start)};
            usize inner = start;
            while (t[inner].kind == Tok::LBrace) ++inner;
            if (static_cast<i64>(v.size()) == depth || t[inner].kind != Tok::KwFor) return v;
            usize end = statement_end(inner);
            while (end < body.to && t[end].kind == Tok::RBrace) ++end;
            const Range head{inner + 1, close(inner + 1)};
            const bool depends = std::ranges::any_of(v, [&](const Level& outer) {
                if (!outer.range.empty()) return true;
                for (usize k = head.from; k < head.to; ++k)
                    if (t[k].kind == Tok::Ident && t[k].sym == t[outer.name].sym) return true;
                return false;
            });
            if (end != body.to || depends) return v;
            loop = inner;
        }
    }

    bool loop_schedule(const Directive& d, const String& id, bool whole) {
        code("{ struct __ftl_omp_loop " + id + ";");
        String kind = "0";
        Range chunk;
        if (const Clause* c = d.clause("schedule")) {
            Range said = c->args;
            if (usize colon = find(said, Tok::Colon); colon != said.to) said.from = colon + 1;
            static constexpr StringView kinds[] = {"static", "dynamic", "guided", "runtime", "auto"};
            auto it = std::ranges::find(kinds, said.empty() ? StringView() : word(said.from));
            if (it == std::end(kinds)) fatal(d.at, "unknown schedule in '#pragma omp {}'", d.text());
            kind = std::to_string(it - kinds);
            if (usize comma = find(said, Tok::Comma); comma != said.to) chunk = {comma + 1, said.to};
        }
        const bool ordered = !whole && d.clause("ordered");
        if (ordered && !d.clause("ordered")->args.empty())
            fatal(d.at, "FTLC does not support OpenMP's 'ordered' clause with a number");
        code("__ftl_omp_loop_schedule(&" + id + ", " + (whole ? "-1" : kind) + ", ");
        if (chunk.empty()) code("0");
        else copy(chunk);
        code(ordered ? ", 1);" : ", 0);");
        return ordered;
    }
    void loop_count(const Level& l, const String& n) {
        const String name(l.range.empty() ? word(l.name) : StringView());
        if (!l.range.empty()) {
            code("auto&& " + n + "_range = ");
            copy(l.range);
            code("; const auto " + n + "_first = ::__ftl_omp::first(" + n + "_range); const long " + n
                 + "_count = ::__ftl_omp::count(" + n + "_range); ");
        } else {
            copy(l.init);
            code("; const " + String(deduced()) + " " + n + "_first = " + name + "; const " + String(deduced())
                 + " " + n + "_end = (");
            copy(l.bound);
            const String sign = l.compare[0] == '<' ? "(long)" + l.down
                : l.compare[0] == '!'               ? l.down + "(int)"
                : l.down.empty()                    ? "-(long)-"
                                                    : "-(long)";
            code("); const long " + n + "_step = " + sign + "(");
            if (l.step.empty()) code("1");
            else copy(l.step);
            const String first = n + "_first", end = n + "_end";
            code("); const long " + n + "_count = "
                 + (cxx ? "::__ftl_omp::iterations(" : "__ftl_omp_iterations(")
                 + first + " " + l.compare + " " + end + ", "
                 + (cxx ? first + ", " + end
                        : "(long)" + first + ", (long)" + end + ", (long)((__typeof__(" + first + " + 0))0 + 1)")
                 + ", " + (l.compare.ends_with("=") && l.compare != "!=" ? "1" : "0") + ", " + n + "_step);");
        }
    }
    void loop_rounds(const Vec<Level>& nest, const String& id) {
        const usize last = nest.size() - 1;
        const String inner = id + "_" + std::to_string(last);
        code("long __omp_begin = " + id + ".begin, __omp_end = " + id + ".end;");
        if (last) {
            code("for (long " + id + "_k = " + id + ".begin; " + id + "_k < " + id + ".end; " + id
                 + "_k += __omp_end - __omp_begin) { long " + id + "_q = " + id + "_k;");
            code("__omp_begin = " + id + "_q % " + inner + "_count; " + id + "_q /= " + inner
                 + "_count; __omp_end = " + inner + "_count - __omp_begin < " + id + ".end - " + id + "_k ? " + inner
                 + "_count : __omp_begin + (" + id + ".end - " + id + "_k);");
            for (usize k = last; k-- > 0;) {
                const String n = id + "_" + std::to_string(k), name(word(nest[k].name));
                code(name + " = " + advance(n, id + "_q % " + n + "_count") + "; " + id + "_q /= " + n + "_count;");
            }
        }
    }
    void loop(const Directive& d, usize at, bool whole) {
        Range body;
        const Vec<Level> nest = levels(d, at, body);
        check_exits(d, body, true);
        const String id = "__omp_l" + number();
        const bool ordered = loop_schedule(d, id, whole);

        Vec<Item> items = data_items(d);
        const Vec<Item> all_counters = counters(d, at, {});
        for (Item& v : items)
            if (v.kind == "linear" && std::ranges::any_of(all_counters, [&](const Item& c) { return c.name == v.name; }))
                v.kind = "lastprivate";
        for (Item& v : counters(d, at, items)) items.push_back(std::move(v));
        if (usize(collapsed(d)) > nest.size() && std::ranges::any_of(items, [](const Item& v) { return v.kind == "linear"; }))
            fatal(d.at, "FTLC does not support 'linear' for loops with 'collapse' whose bounds depend on an outer loop");
        enter_data(items);
        String total;
        for (usize k = 0; k < nest.size(); ++k) {
            const String n = id + "_" + std::to_string(k);
            loop_count(nest[k], n);
            total += (k ? " * " : "") + n + "_count";
        }
        code("__ftl_omp_loop_start(&" + id + ", " + total + "); while (__ftl_omp_loop_next(&" + id + ")) {");
        for (const Item& v : items)
            if (v.kind == "linear") code("long " + v.outer + "_at = " + id + ".begin;");
        if (ordered) code("long " + id + "_at = " + id + ".begin;");
        loop_rounds(nest, id);
        const usize last = nest.size() - 1;
        const String inner = id + "_" + std::to_string(last);
        const Level& l = nest[last];
        Token loop_word = t[at];
        for (usize k = at, left = last; left; ++k)
            if (t[k].kind == Tok::KwFor && k > at) loop_word = t[k], --left;
        if (!l.range.empty()) {
            out.push_back(loop_word);
            code("(long __omp_k = __omp_begin; __omp_k < __omp_end; ++__omp_k) {");
            copy(l.init);
            code(" = " + inner + "_first[__omp_k];");
        } else {
            const String name(word(l.name));
            code("const " + String(deduced()) + " " + inner + "_stop = " + advance(inner, "__omp_end") + ";");
            out.push_back(loop_word);
            const String before_stop = l.compare[0] == '!' ? " != " : l.compare[0] == '<' ? " < " : " > ";
            code("(" + name + " = " + advance(inner, "__omp_begin") + "; " + name + before_stop + inner + "_stop; ");
            copy(l.next);
            code(") {");
        }
        for (const Item& v : items)
            if (v.kind == "linear")
                code(v.name + " = " + v.outer + "_own_first + " + v.outer + "_at++ * " + v.outer + "_own_step;");
        if (ordered) code("__ftl_omp_iteration(&" + id + ", " + id + "_at++); do {");
        copy(body);
        if (ordered) code("} while (0); __ftl_omp_iteration_end(&" + id + ");");
        code(last ? "}}}" : "}}");
        for (usize k = 0; k <= last; ++k)
            if (!nest[k].declared) {
                const String n = id + "_" + std::to_string(k);
                code("if (" + id + ".last) " + String(word(nest[k].name)) + " = " + advance(n, n + "_count") + ";");
            }
        code("__ftl_omp_loop_end(&" + id + ");");
        leave_data(items, id, whole);
        code("}");
    }
    [[nodiscard]] String advance(const String& level, const String& by) const {
        return cxx ? "::__ftl_omp::advance(" + level + "_first, (" + by + ") * " + level + "_step)"
                   : "(__typeof__(" + level + "_first))(" + level + "_first + (" + by + ") * " + level + "_step)";
    }

    void sections(const Directive& d, Range block) {
        if (t[block.from].kind != Tok::LBrace)
            fatal(t[block.from].loc(), "expected '{{' after '#pragma omp {}'", d.text());
        check_exits(d, block, true);
        Vec<Range> parts;
        usize start = block.from + 1;
        for (usize k = start; k <= block.to - 1;) {
            const bool next = k < block.to - 1 && is_directive(k) && word(k + 2) == "section";
            if (next || k == block.to - 1) {
                if (k > start) parts.push_back({start, k});
                k = start = k == block.to - 1 ? k + 1 : close(k + 1) + 1;
            } else {
                k = statement_end(k);
            }
        }
        const String id = "__omp_l" + number();
        const Vec<Item> items = data_items(d);
        code("{ struct __ftl_omp_loop " + id + "; __ftl_omp_loop_schedule(&" + id + ", 1, 1, 0);");
        enter_data(items);
        code("__ftl_omp_loop_start(&" + id + ", " + std::to_string(parts.size()) + "); while (__ftl_omp_loop_next(&"
             + id + ")) for (long " + id + "_k = " + id + ".begin; " + id + "_k < " + id + ".end; ++" + id + "_k) {");
        for (usize k = 0; k < parts.size(); ++k) {
            code((k ? "else if (" : "if (") + id + "_k == " + std::to_string(k) + ") {");
            copy(parts[k]);
            code("}");
        }
        code("} __ftl_omp_loop_end(&" + id + ");");
        leave_data(items, id);
        code("}");
    }

    void barrier_unless_nowait(const Directive& d) {
        if (!d.clause("nowait")) code("__ftl_omp_barrier();");
    }
    void single(const Directive& d, Range body) {
        const Vec<Item> items = data_items(d);
        const String id = "__omp_s" + number();
        code("{ const int " + id + " = __ftl_omp_single();");
        enter_data(items);
        code("if (" + id + ") {");
        copy(body);
        code("}");
        leave_data(items);
        for (const Clause& c : d.clauses)
            if (c.name == "copyprivate")
                for (Range r : list(c.args)) {
                    const String name(word(r.from)), from = "__omp_v" + number();
                    code("{ __typeof__(" + name + ")* " + from + " = (__typeof__(" + name + ")*)__ftl_omp_broadcast("
                         + id + " ? (void*)&" + name + " : (void*)0); if (!" + id + ")");
                    assign("&" + name, from, name);
                    code("__ftl_omp_barrier(); }");
                }
        barrier_unless_nowait(d);
        code("}");
    }

    void work(const Directive& d, Range body, bool whole) {
        const bool master = d.is("master") || d.is("masked");
        auto only_master = [&] {
            code("if (__ftl_omp_me.id == ");
            if (const Clause* c = d.clause("filter")) code("("), copy(c->args), code(")");
            else code("0");
            code(") {");
        };
        if (d.is("for") || d.is("loop") || d.is("taskloop")) {
            if (master) only_master();
            loop(d, body.from, whole || master);
            if (master) code("}");
            return;
        }
        if (d.is("sections")) return sections(d, body);
        const Vec<Item> items = data_items(d);
        enter_data(items);
        if (master) only_master();
        check_exits(d, body, false);
        copy(body);
        if (master) code("}");
        leave_data(items);
    }
    void parallel(const Directive& d, Range body) {
        const String f = "__omp_f" + number();
        Vec<Pair<String, String>> copied;
        code("{");
        for (const Clause& c : d.clauses)
            if (c.name == "copyin")
                for (Range r : list(c.args)) {
                    copied.push_back({String(word(r.from)), "__omp_v" + number()});
                    code(String(deduced()) + " " + copied.back().second + " = &" + copied.back().first + ";");
                }
        code(cxx ? "::__ftl_omp::parallel(" : "const int " + f + "_size = ");
        if (const Clause* c = d.clause("num_threads")) copy(c->args);
        else code("0");
        code(cxx ? ", " : "; const _Bool " + f + "_if = ");
        bool condition = false;
        for (const Clause& c : d.clauses) {
            if (c.name != "if") continue;
            Range said = c.args;
            if (t[said.from + 1].kind == Tok::Colon) {
                if (word(said.from) != "parallel") continue;
                said.from += 2;
            }
            code("!!(");
            copy(said);
            code(")");
            condition = true;
        }
        if (!condition) code("1");
        code(cxx ? ", [" : "; __auto_type " + f + " = [");
        out.back().suffix = SufTeam;
        code("&] {");
        for (const auto& [name, from] : copied) {
            code("if (" + from + " != &" + name + ")");
            assign("&" + name, from, name);
        }
        if (!copied.empty()) code("__ftl_omp_barrier();");
        work(d, body, false);
        code(cxx ? "}); }"
                 : "}; typedef __typeof__(" + f + ") " + f + "_t; __ftl_omp_fork(" + f + "_size, " + f
                     + "_if, [](void* __omp_p) { (*(" + f + "_t*)__omp_p)(); }, &" + f + "); }");
    }

    void task(const Directive& d, Range body) {
        const Clause* rest = d.clause("default");
        const bool share = rest && word(rest->args.from) == "shared";
        code("{ (");
        code("[");
        out.back().suffix = SufTask;
        code(share ? "&" : "=");
        UnorderedSet<String> named;
        auto by_reference = [&](StringView name) {
            if (!share && named.insert(String(name)).second) code(", &" + String(name));
        };
        for (const Clause& c : d.clauses) {
            if (c.name != "shared" && c.name != "firstprivate" && c.name != "reduction" && c.name != "lastprivate"
                && c.name != "linear")
                continue;
            Range names = c.args;
            if (usize colon = find(names, Tok::Colon); colon != names.to)
                (c.name == "linear" ? names.to : names.from) = colon + (c.name != "linear");
            for (Range r : list(names))
                if (cxx || r.to - r.from == 1) by_reference(word(r.from));
        }
        if (d.is("taskloop") && d.is("simd"))
            for (const Item& v : counters(d, body.from, {})) by_reference(v.name);
        code(cxx ? "]() mutable {" : "]() {");
        work(d, body, true);
        code("})(); }");
    }

    struct Update {
        Range target, value;
        String op;
        bool before = false;
        bool old = false;
    };
    [[nodiscard]] static int precedence(Tok k) {
        switch (k) {
            case Tok::Star: case Tok::Slash: case Tok::Percent: return 9;
            case Tok::Plus: case Tok::Minus: return 8;
            case Tok::Shl: case Tok::Shr: return 7;
            case Tok::Lt: case Tok::Gt: case Tok::Le: case Tok::Ge: return 6;
            case Tok::EqEq: case Tok::Ne: return 5;
            case Tok::Amp: return 4;
            case Tok::Caret: return 3;
            case Tok::Pipe: return 2;
            case Tok::AmpAmp: case Tok::PipePipe: case Tok::Question: return 1;
            default: return 0;
        }
    }
    [[nodiscard]] bool same(Range a, Range b) const {
        if (a.to - a.from != b.to - b.from) return false;
        for (usize k = 0; k < a.to - a.from; ++k)
            if (t[a.from + k].kind != t[b.from + k].kind
                || spell_token(lx, t[a.from + k]) != spell_token(lx, t[b.from + k]))
                return false;
        return true;
    }
    [[nodiscard]] bool is_operand(Range r, Tok op, bool left) const {
        bool operand = false;
        for (usize k = r.from; k < r.to; ++k) {
            const Tok x = t[k].kind;
            if (const int p = precedence(x); p && operand) {
                const bool associative = op != Tok::Minus && op != Tok::Slash && op != Tok::Percent && op != Tok::Shl
                    && op != Tok::Shr;
                const bool free = op == Tok::Plus ? x == Tok::Plus || x == Tok::Minus : x == op && associative;
                if (p < precedence(op) || (p == precedence(op) && !left && !free)) return false;
                operand = false;
                continue;
            }
            operand = !precedence(x) && x != Tok::Tilde && x != Tok::Bang;
            if (opens(x)) k = close(k);
        }
        return true;
    }
    [[nodiscard]] bool read_update(Range r, Update& u) const {
        while (t[r.from].kind == Tok::LParen && close(r.from) + 1 == r.to) ++r.from, --r.to;
        const Tok first = t[r.from].kind, last = t[r.to - 1].kind;
        if (first == Tok::PlusPlus || first == Tok::MinusMinus)
            return u = {{r.from + 1, r.to}, {}, first == Tok::PlusPlus ? "+" : "-"}, true;
        if (last == Tok::PlusPlus || last == Tok::MinusMinus)
            return u = {{r.from, r.to - 1}, {}, last == Tok::PlusPlus ? "+" : "-", false, true}, true;
        for (usize k = r.from; k < r.to; ++k) {
            if (opens(t[k].kind)) {
                k = close(k);
                continue;
            }
            if (t[k].kind == Tok::Assign) {
                const Range target{r.from, k}, value{k + 1, r.to};
                const usize n = target.to - target.from;
                u = {target, value, {}};
                if (value.to - value.from < n + 2) return true;
                const usize head = value.from + n, tail = value.to - n;
                if (same(target, {value.from, head}) && precedence(t[head].kind)) {
                    if (!is_operand({head + 1, value.to}, t[head].kind, false)) return false;
                    u.op = spell_token(lx, t[head]), u.value = {head + 1, value.to};
                } else if (same(target, {tail, value.to}) && precedence(t[tail - 1].kind)) {
                    if (!is_operand({value.from, tail - 1}, t[tail - 1].kind, true)) return false;
                    u.op = spell_token(lx, t[tail - 1]), u.value = {value.from, tail - 1}, u.before = true;
                }
                return true;
            }
            if (is_assign_or_incdec(t[k].kind) && t[k].kind != Tok::PlusPlus && t[k].kind != Tok::MinusMinus) {
                String op = spell_token(lx, t[k]);
                op.pop_back();
                return u = {{r.from, k}, {k + 1, r.to}, op}, true;
            }
        }
        return false;
    }
    void atomic(const Directive& d, Range body) {
        if (Cuda::device()) return copy(body);
        const String p = "__omp_a" + number(), type = type_at(p);
        const Range plain{body.from, body.to - 1};
        auto fail = [&] { fatal(t[body.from].loc(), "this statement has no form that '#pragma omp atomic' allows"); };
        auto address = [&](Range target) {
            code("{ " + String(deduced()) + " " + p + " = &(");
            copy(target);
            code(");");
        };
        auto change = [&](const Update& u) {
            address(u.target);
            if (u.op.empty()) {
                code(type + " " + p + "_old, " + p + "_new = (" + type + ")(");
                copy(u.value);
                code("); __atomic_exchange(" + p + ", &" + p + "_new, &" + p + "_old, 5);");
                return;
            }
            code("const " + String(deduced()) + " " + p + "_by = (");
            if (u.value.empty()) code("1");
            else copy(u.value);
            const String old = p + "_old", by = p + "_by";
            code("); " + type + " " + old + ", " + p + "_new;");
            if (cxx && u.op == "+") return code("::__ftl_omp::add(" + p + ", " + by + ", " + old + ", " + p + "_new);");
            code("__atomic_load(" + p + ", &" + old + ", 0); do " + p + "_new = (" + type + ")("
                 + (u.before ? by + " " + u.op + " " + old : old + " " + u.op + " " + by)
                 + "); while (!__atomic_compare_exchange(" + p + ", &" + old + ", &" + p + "_new, 0, 5, 0));");
        };
        auto keep = [&](Range into, bool old) {
            copy(into);
            code(" = " + p + (old ? "_old;" : "_new;"));
        };
        if (d.clause("compare")) fatal(d.at, "FTLC does not support '#pragma omp atomic compare'");
        Update u;
        const usize assign = find(plain, Tok::Assign);
        if (d.clause("read")) {
            if (assign == plain.to) fail();
            address({assign + 1, plain.to});
            code(type + " " + p + "_old; __atomic_load(" + p + ", &" + p + "_old, 5);");
            keep({plain.from, assign}, true);
        } else if (!d.clause("capture")) {
            if (t[body.from].kind == Tok::LBrace || !read_update(plain, u) || u.op.empty() != !!d.clause("write"))
                fail();
            change(u);
        } else if (t[body.from].kind != Tok::LBrace) {
            if (assign == plain.to || !read_update({assign + 1, plain.to}, u)) fail();
            change(u);
            keep({plain.from, assign}, u.old);
        } else {
            const usize middle = statement_end(body.from + 1);
            const Range first{body.from + 1, middle - 1}, second{middle, body.to - 2};
            Update a, b;
            if (second.empty() || !read_update(first, a) || !read_update(second, b)) fail();
            if (a.op.empty()) {
                if (!same(a.value, b.target)) fail();
                change(b);
                keep(a.target, true);
            } else {
                if (!b.op.empty() || !same(b.value, a.target)) fail();
                change(a);
                keep(b.target, false);
            }
        }
        code("}");
    }

    void threadprivate(const Directive& d) {
        if (d.clauses.empty()) fatal(d.at, "expected '(' after '#pragma omp threadprivate'");
        threadprivate_used = true;
        const auto linkage = [&](usize brace) {
            return brace > 1 && out[brace - 1].kind == Tok::StrLit && out[brace - 2].kind == Tok::KwExtern;
        };
        for (Range r : list(d.clauses[0].args)) {
            const u32 name = t[r.from].sym;
            for (usize k = out.size(); k-- > 0;) {
                if (out[k].kind == Tok::RBrace) {
                    if (const usize open = opening(k); !linkage(open)) k = open;
                } else if (out[k].kind == Tok::LBrace) {
                    if (!linkage(k)) break;
                } else if (out[k].kind == Tok::Ident) {
                    if (out[k].sym == unit_end) break;
                    if (out[k].sym == name) out[k].suffix |= SufThreadPrivate;
                }
            }
            code(String(cxx ? "static_assert(" : "_Static_assert(") + String(threadprivate_check) + "(");
            copy(r);
            code("), \"no declaration of '" + String(word(r.from))
                 + "' before '#pragma omp threadprivate' in its scope\");");
        }
    }
    [[nodiscard]] usize opening(usize k) const {
        for (int depth = 0;; --k)
            if ((depth += nesting(out[k].kind)) == 0 || k == 0) return k;
    }
    void declare_reduction(const Directive& d) {
        if (!cxx) fatal(d.at, "FTLC does not support '#pragma omp declare reduction' in C");
        const Range said = d.clauses.empty() ? Range{} : d.clauses[0].args;
        const usize first = find(said, Tok::Colon),
                    second = first < said.to ? find({first + 1, said.to}, Tok::Colon) : said.to;
        if (second >= said.to)
            fatal(d.at, "expected '(name : types : combiner)' after '#pragma omp declare reduction'");
        const String name = reduction_name({said.from, first});
        static constexpr StringView own[] = {"add", "mul", "and", "or", "xor", "all", "any", "min", "max"};
        const bool local = in_function(), builtin = std::ranges::contains(own, StringView(name));
        const StringView init = "init";
        auto functions = [&](StringView which, auto&& body) {
            const String f = "__ftl_omp_" + String(which) + "_" + name;
            if (local) code("const ::__ftl_omp::Overloads " + f + "{");
            else if (builtin) code("using ::" + f + ";");
            for (Range type : list({first + 1, second}, true)) {
                code(local ? "[](" : "inline void " + f + "(");
                if (which == init) code("void* __omp_to");
                else copy(type), code("& omp_out");
                code(", ");
                copy(type);
                code(which == init ? "& omp_orig) { typedef " : "& omp_in) { typedef ");
                copy(type);
                code("__omp_t; ");
                body();
                code(local ? "; }, " : "; }");
            }
            if (local) code(builtin ? "[](auto& x, auto& y) { ::" + f + "(x, y); }};" : "};");
        };
        const auto expression = [&](Range r) {
            for (usize k = r.from; k + 3 < r.to; ++k) {
                if (word(k) != "decltype" || !word(k + 2).starts_with("omp_") || t[k + 3].kind != Tok::RParen) continue;
                copy({r.from, k});
                code("__omp_t");
                r.from = k + 4;
                k += 3;
            }
            copy(r);
        };
        functions("combine", [&] { expression({second + 1, said.to}); });
        const Clause* given = d.clause("initializer");
        if (!given && builtin) return;
        functions(init, [&] {
            Range value = given ? given->args : Range{};
            const bool own = given && word(value.from) == "omp_priv",
                       assigned = own && t[value.from + 1].kind == Tok::Assign;
            if (own) value.from += assigned ? 2 : 1;
            const bool wrap = assigned && t[value.from].kind != Tok::LBrace;
            code("__omp_t& omp_priv = *::new (__omp_to) __omp_t");
            if (!given) return code("()");
            if (!own) code(";");
            if (wrap) code("(");
            expression(value);
            if (wrap) code(")");
        });
    }
    [[nodiscard]] bool in_function() const {
        int depth = 0;
        for (usize k = out.size(); k > 1; --k) {
            depth += nesting(out[k - 1].kind);
            if (depth <= 0) continue;
            depth = 0;
            for (usize q = k - 1; out[k - 1].kind == Tok::LBrace && q > 0; --q) {
                const Tok x = out[q - 1].kind;
                if (x == Tok::Semi || x == Tok::RBrace || x == Tok::LBrace) break;
                if (x == Tok::RParen) return true;
                if (x == Tok::KwNamespace || x == Tok::KwStruct || x == Tok::KwClass) break;
            }
        }
        return false;
    }

    [[noreturn]] static void unsupported(const Directive& d) {
        fatal(d.at, "FTLC does not support '#pragma omp {}'", d.text());
    }

    void standalone_directive(const Directive& d) {
        const StringView w = d.words[0];
        if (w == "barrier") code("__ftl_omp_barrier();");
        else if (w == "flush") code("__atomic_thread_fence(5);");
        else if (w == "threadprivate") threadprivate(d);
        else if (w == "declare" && d.is("reduction")) declare_reduction(d);
        else if (w == "ordered" || w == "interop" || w == "depobj" || w == "scan" || w == "error"
                 || (w == "begin" && !d.clause("target")))
            unsupported(d);
        else if (w == "taskwait" || w == "taskyield" || w == "cancel" || w == "cancellation" || w == "target")
            code(";");
    }
    void check_clauses(const Directive& d) const {
        const StringView w = d.words[0];
        for (const Clause& c : d.clauses) {
            if (c.name == "default" && c.args.to - c.args.from == 1
                && (word(c.args.from) == "private" || word(c.args.from) == "firstprivate"))
                fatal(d.at, "FTLC does not support OpenMP's 'default({})'", word(c.args.from));
            if (w != "critical" && !std::ranges::contains(data_clauses, c.name)
                && !std::ranges::contains(hints, c.name) && !(w == "atomic" && c.name == "compare"))
                fatal(d.at, "FTLC does not support the clause '{}' of '#pragma omp {}'", c.name, d.text());
        }
    }
    void simd(const Directive& d, Range body) {
        Vec<Item> items = data_items(d);
        std::erase_if(items, [](const Item& v) { return v.kind != "private"; });
        const Vec<Item> own = counters(d, body.from, items);
        items.insert(items.end(), own.begin(), own.end());
        code("{");
        enter_data(items);
        copy(body);
        for (const Item& v : own) assign(v.outer, "&" + v.name, v.name);
        leave_data(items);
        code("}");
    }
    void critical(const Directive& d, Range body) {
        String name;
        if (!d.clauses.empty() && d.clauses[0].name.empty()) name = word(d.clauses[0].args.from);
        check_exits(d, body, false);
        const String lock = "__omp_c" + number();
        code("{ int* const " + lock + " = __ftl_omp_critical(\"" + name + "\"); __ftl_omp_lock(" + lock + ");");
        copy(body);
        code("__ftl_omp_unlock(" + lock + "); }");
    }
    usize directive(usize k) {
        const Directive d = read(k);
        place = d.at;
        if (d.words.empty()) fatal(d.at, "expected a directive after '#pragma omp'");
        const StringView w = d.words[0];
        if (stands_alone(d)) {
            standalone_directive(d);
            return d.end;
        }
        check_clauses(d);
        const Range body{d.end, statement_end(d.end)};
        if (d.is("parallel")) {
            parallel(d, body);
        } else if (w == "for" || w == "sections" || w == "master" || w == "masked") {
            code("{");
            work(d, body, false);
            if (w == "for" || w == "sections") barrier_unless_nowait(d);
            code("}");
        } else if (w == "single") {
            check_exits(d, body, false);
            single(d, body);
        } else if (w == "simd") {
            simd(d, body);
        } else if (w == "critical") {
            critical(d, body);
        } else if (w == "atomic") {
            atomic(d, body);
        } else if (w == "ordered") {
            check_exits(d, body, false);
            code("{ __ftl_omp_ordered();");
            copy(body);
            code("}");
        } else if (w == "task" || w == "taskloop") {
            task(d, body);
        } else if (w == "taskgroup" || w == "assume" || (w == "target" && d.is("data")) || w == "tile"
                   || w == "unroll") {
            copy(body);
        } else {
            unsupported(d);
        }
        return body.to;
    }
};

}

void rewrite_tokens(LexResult& lx, usize from, bool cxx, const Vec<u8>* unit_langs) {
    Rewriter r{lx, lx.tokens, from, unit_langs, unit_langs ? unit_langs->front() != 0 : cxx};
    r.out.reserve(lx.tokens.size() - from + 4096);
    r.copy({from, lx.tokens.size()});
    lx.tokens.resize(from);
    lx.tokens.insert(lx.tokens.end(), r.out.begin(), r.out.end());
    lx.marks.words = LexResult::WordsAll;
}

}
