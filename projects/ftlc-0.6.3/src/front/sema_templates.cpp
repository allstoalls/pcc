// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if FTLC_CUDA

#include "cuda/front/cuda.h"
#endif
#include "front/parser_impl.h"
#include "support/hash.h"

namespace Ftl {

static usize skip_group(const Vec<Token>& toks, usize k) {
    Tok t = toks[k].kind;
    if (opens(t)) {
        usize c = bracket_close(toks.data(), toks.size(), k);
        return toks[c].kind == Tok::Eof ? c : c + 1;
    }
    if (t != Tok::Lt) return t == Tok::Eof ? k : k + 1;
    for (usize j = k, d = 0;;) {
        Tok u = toks[j].kind;
        if (u == Tok::Lt || u == Tok::Gt || u == Tok::Shr) {
            if (u == Tok::Lt) ++d;
            else if (usize c = u == Tok::Gt ? 1 : 2; c <= d) d -= c;
            else return k + 1;
            if (d == 0) return j + 1;
            ++j;
        } else if (opens(u)) {
            j = skip_group(toks, j);
        } else if (closes(u) || u == Tok::Semi || u == Tok::Eof) {
            return k + 1;
        } else {
            ++j;
        }
    }
}

static Vec<Pair<usize, usize>> param_ranges(const Vec<Token>& toks, usize k) {
    Vec<Pair<usize, usize>> v;
    usize first = k + 1, end = 0;
    for (usize j = k + 1;;) {
        Tok t = toks[j].kind;
        bool last = closes(t) || t == Tok::Semi || t == Tok::Eof;
        if (last || t == Tok::Comma) {
            if (j > first) v.push_back({first, end ? end : j});
            if (last) break;
            first = ++j, end = 0;
            continue;
        }
        if (t == Tok::Assign && !end) end = j;
        j = skip_group(toks, j);
    }
    if (v.size() == 1 && v[0].second == v[0].first + 1 && toks[v[0].first].kind == Tok::KwVoid) v.clear();
    return v;
}

static usize param_name(const Vec<Token>& toks, usize first, usize end) {
    for (usize j = first; j < end; ++j)
        if (toks[j].kind == Tok::Ident && j > first && toks[j + 1].kind == Tok::RParen
            && (toks[j - 1].kind == Tok::Amp || toks[j - 1].kind == Tok::AmpAmp || toks[j - 1].kind == Tok::Star)
            && (toks[j - 2].kind == Tok::LParen || (toks[j - 1].kind == Tok::Star && toks[j - 2].kind == Tok::ColonColon)))
            return j;
    for (usize j = first; j < end; j = skip_group(toks, j)) {
        if (toks[j].kind != Tok::Ident || j == first) continue;
        if (usize nx = j + 1; nx != end && toks[nx].kind != Tok::LBrack) continue;
        usize q = j;
        while (q > first && (toks[q - 1].kind == Tok::KwConst || toks[q - 1].kind == Tok::KwVolatile)) --q;
        Tok prev = toks[q - 1].kind;
        if (q == first || prev == Tok::ColonColon || prev == Tok::KwTypename || prev == Tok::KwStruct
            || prev == Tok::KwClass || prev == Tok::KwEnum)
            continue;
        return j;
    }
    return 0;
}

static usize type_end(const Vec<Token>& toks, usize k) {
    auto builtin = [&](Tok t) {
        return (t >= Tok::KwInt && t <= Tok::KwFloat && t != Tok::KwBool2) || t == Tok::KwAuto;
    };
    while (toks[k].kind == Tok::KwConst || toks[k].kind == Tok::KwVolatile || toks[k].kind == Tok::KwTypename
           || toks[k].kind == Tok::KwStruct || toks[k].kind == Tok::KwClass)
        ++k;
    if (builtin(toks[k].kind)) {
        while (builtin(toks[k].kind) || toks[k].kind == Tok::KwConst || toks[k].kind == Tok::KwVolatile) ++k;
        return k;
    }
    for (;;) {
        if (toks[k].kind == Tok::ColonColon) ++k;
        if (toks[k].kind != Tok::Ident) return k;
        ++k;
        if (toks[k].kind == Tok::Lt) k = skip_group(toks, k);
        if (toks[k].kind != Tok::ColonColon || toks[k + 1].kind != Tok::Ident) return k;
    }
}

template <class F> static usize signature_tokens(const Vec<Token>& toks, usize k, const TemplateDef* td, F&& each) {
    auto tparam = [&](usize j) {
        return td && toks[j].kind == Tok::Ident
            && any_of(td->params, [&](const TParamDef& q) { return q.sym == toks[j].sym; });
    };
    Vec<Pair<usize, usize>> ps = param_ranges(toks, k);
    for (usize n = 0; n < ps.size(); ++n) {
        auto [first, end] = ps[n];
        usize nm = param_name(toks, first, end), last_ind = 0;
        Vec<usize> top_cv;
        for (usize j = first; j < end; j = skip_group(toks, j)) {
            Tok tk = toks[j].kind;
            if (tk == Tok::Star || tk == Tok::Amp || tk == Tok::AmpAmp || tk == Tok::LParen || tk == Tok::LBrack)
                last_ind = j, top_cv.clear();
            if (tk == Tok::KwConst || tk == Tok::KwVolatile) top_cv.push_back(j);
        }
        if (last_ind && toks[last_ind].kind != Tok::Star) top_cv.clear();
        each(n, SIZE_MAX);
        bool ns_qual = false;
        Vec<Pair<usize, usize>> moved;
        for (usize j = first; j <= end; ++j) {
            for (auto [at, q] : moved)
                if (at == j) each(n, q);
            if (j == end) break;
            Tok tk = toks[j].kind;
            bool cv = contains(top_cv, j);
            if ((tk == Tok::KwConst || tk == Tok::KwVolatile) && !cv
                && (j == first || toks[j - 1].kind == Tok::Lt || toks[j - 1].kind == Tok::Comma
                    || toks[j - 1].kind == Tok::LParen)) {
                moved.push_back({type_end(toks, j + 1), j});
                continue;
            }
            bool qualifier = tk == Tok::KwTypename || tk == Tok::KwStruct || tk == Tok::KwClass
                || (tk == Tok::ColonColon && (j == first || ns_qual));
            ns_qual = tk == Tok::Ident && !tparam(j) && toks[j + 1].kind == Tok::ColonColon && toks[j + 2].kind != Tok::Star;
            if (j != nm && !cv && !qualifier && !ns_qual) each(n, j);
        }
    }
    return ps.size();
}

static usize tparam_index(const TemplateDef* t, u32 sym) {
    if (t)
        for (usize i = 0; i < t->params.size(); ++i)
            if (t->params[i].sym == sym) return i;
    return SIZE_MAX;
}

static bool loose_param_token(const Token& t, const TemplateDef* td) {
    return t.kind == Tok::KwAuto || t.kind == Tok::Ellipsis
        || (t.kind == Tok::Ident
            && (t.sym == S_decltype || t.sym == S_typeof || t.sym == S___typeof__
                || any_of(td->params, [&](const TParamDef& q) { return q.sym == t.sym; })));
}

void Parser::lazy_named(StructDef* sd, u32 sym) {
    if (sd->lazy_members || sd->nx_defer) [[unlikely]]
        lazy_named_slow(sd, sym);
}

Parser::InstHit& Parser::inst_hit(Vec<InstHit>& c, u64 h) {
    if (c.empty()) [[unlikely]] c.resize(1024);
    return c[h & 1023];
}

String Parser::type_key(Type* t) {
    String k;
    type_key_to(t, k);
    return k;
}

void Parser::deduce_ret_now(Func* f) {
    if (f->ty->base == auto_ret_ || f->ty->base == auto_ref_ret_ || f->ty->base == decltype_auto_ret_)
        parse_lazy_for_eval(f);
}

static u32 instance_name(const TemplateDef* td, const String& key) {
    thread_local String name;
    name.assign(interner().name(td->name));
    name += '<';
    if (key.size() > 4096) name += '#', name += hash128(key).hex();
    else name += key;
    name += '>';
    return interner().intern(name);
}

namespace {

template <class C, class Of> void Parser::declare_all(const C& names, Of of) {
    if (names.empty()) return;
    u32 d = depth();
    bool plain = d > 0 && d != cond_body_depth_ && !force_global_ && !lazy_decl_sym_ && !anon_decl_name_;
    Entry e{EntryKind::Type, d, nullptr, 0, in_runtime(), cur_ns_, class_body_depth_ > 0, in_user_std_};
    Vec<u32>& scope = scopes_.v[d];
    for (const auto& n : names) {
        auto [sym, kind, p, value] = of(n);
        if (plain && sym < table_.size() && !(sym < decl_pending_.size() && (decl_pending_[sym] & 1))) [[likely]] {
            Vec<Entry>& stack = table_[sym];
            if (stack.empty() || stack.back().depth != d) [[likely]] {
                e.kind = kind, e.p = p, e.value = value;
                stack.push_back(e);
                scope.push_back(sym);
#if FTLC_CUDA
                if (!lk_memo_.empty()) lk_memo_[sym % lk_memo_size].ns = UINT32_MAX;
#else
                if (sym < lk_memo_.size()) lk_memo_[sym].ns = UINT32_MAX;
#endif
                if (kind == EntryKind::Template) note_overload_decl(sym);
                continue;
            }
        }
        declare(sym, kind, p, value, {});
    }
    tok_lookup_.at = SIZE_MAX;
}

void Parser::bind_template_param(u32 sym, const TArg& a) {
    if (a.obj()) {
        if (const Entry* o = lookup(sym); !(o && o->p == a.obj() && o->depth == depth()))
            declare(sym, EntryKind::Var, a.obj(), a.ref_param, {});
    } else if (a.ty) declare(sym, EntryKind::Type, a.ty, 0, {});
    else if (a.fn()) declare(sym, EntryKind::Func, a.fn(), (a.ref_param ? fn_nttp_ref : fn_nttp_ptr) | (a.fn_throws ? fn_nttp_throws : 0), {});
    else if (a.tt()) declare(sym, EntryKind::Template, a.tt(), 0, {});
    else declare(sym, EntryKind::EnumConst, vph_entry_p(a.vph, a.vty), a.value, {});
}

void Parser::bind_template_params(const ThinVec<PlainPair<u32, TArg>>& b) {
    if (b.empty()) return;
    if (any_of(b, [](const auto& n) { return n.second.obj() || (!n.second.ty && n.second.fn()); })) {
        for (auto& [sym, a] : b) bind_template_param(sym, a);
        return;
    }
    declare_all(b, [](const auto& n) -> NamedEntry {
        const TArg& a = n.second;
        if (a.ty) return {n.first, EntryKind::Type, a.ty, 0};
        if (a.tt()) return {n.first, EntryKind::Template, a.tt(), 0};
        return {n.first, EntryKind::EnumConst, vph_entry_p(a.vph, a.vty), a.value};
    });
}

bool Parser::lt_compares(usize k, const TemplateDef* td) {
    Tok pk = toks_[k - 1].kind;
    if (pk == Tok::RBrack) {
        usize b = opener(k - 1);
        return !b || b == SIZE_MAX || (toks_[b - 1].kind != Tok::Lt && toks_[b - 1].kind != Tok::Comma);
    }
    if (pk == Tok::IntLit || pk == Tok::FloatLit || pk == Tok::CharLit || pk == Tok::RParen)
        return true;
    if (pk != Tok::Ident || toks_[k - 2].kind == Tok::KwTemplate) return false;
    u32 sym = toks_[k - 1].sym;
    if (toks_[k - 2].kind == Tok::ColonColon) {
        if (toks_[k - 2].suffix & SufTemplateNext) return false;
        auto is_tparam = [&](u32 s) {
            if (td && any_of(td->params, [&](const TParamDef& p) { return p.is_type && p.sym == s; }))
                return true;
            const Entry* e = lookup(s);
            return e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->kind == TypeKind::TParam;
        };
        if (Tok q = toks_[k - 3].kind; q != Tok::Ident && q != Tok::Gt && q != Tok::Shr && q != Tok::RParen
            && q != Tok::RBrack) {
            const Entry* m = lookup_in(0, sym);
            return m && (m->kind == EntryKind::Var || m->kind == EntryKind::EnumConst);
        }
        bool dep_args = false;
        usize j = k - 3;
        for (;;) {
            if (toks_[j].kind == Tok::Gt || toks_[j].kind == Tok::Shr) {
                for (int d = 0; j > 0; --j) {
                    Tok u = toks_[j].kind;
                    d += u == Tok::Gt ? 1 : u == Tok::Shr ? 2 : u == Tok::Lt ? -1 : 0;
                    if (u == Tok::Ident && is_tparam(toks_[j].sym)) dep_args = true;
                    if (d <= 0) break;
                }
                if (j == 0) return false;
                --j;
            }
            if (toks_[j].kind != Tok::Ident) return false;
            if (j < 2 || toks_[j - 1].kind != Tok::ColonColon
                || (toks_[j - 2].kind != Tok::Ident && toks_[j - 2].kind != Tok::Gt && toks_[j - 2].kind != Tok::Shr))
                break;
            j -= 2;
        }
        if ((j > 0 && toks_[j - 1].kind == Tok::KwTypename) || (j > 1 && toks_[j - 1].kind == Tok::ColonColon
                                                                && toks_[j - 2].kind == Tok::KwTypename))
            return false;
        if (toks_[k - 3].kind != Tok::Ident) {
            if (dep_args) return true;
            usize from = j - (j > 0 && toks_[j - 1].kind == Tok::ColonColon), save = pos_;
            Vec<Token> tk(toks_.begin() + from, toks_.begin() + (k - 2));
            Type* cls = nullptr;
            softly([&] {
                usize at = append_tokens(tk, tk.back());
                pos_ = at;
                cls = type_name();
                bool ok = is(Tok::Eof);
                drop_synthetic(at, tk.size() + 1);
                return ok;
            });
            pos_ = save;
            return cls && cls->is_struct() && !has_member_template_named(cls, sym)
                && static_member(cls, sym, toks_[k - 1].loc());
        }
        u32 qn = qualifier_ns(k - 1, cur_ns_);
        if (const Entry* qe = qn == cur_ns_ ? lookup(toks_[k - 3].sym) : nullptr;
            qn != cur_ns_ || (qe && qe->kind == EntryKind::Namespace)) {
            const Entry* m = lookup_in(qn, sym);
            return m && (m->kind == EntryKind::Var || m->kind == EntryKind::EnumConst);
        }
        Tok q4 = toks_[k - 4].kind;
        if (q4 == Tok::KwTemplate) return false;
        u32 q = toks_[k - 3].sym;
        if (q4 != Tok::ColonColon && td
            && any_of(td->params, [&](const TParamDef& p) { return p.is_type && p.sym == q; }))
            return true;
        const Entry* e = q4 != Tok::ColonColon ? lookup(q) : nullptr;
        if (u32 on = q4 == Tok::ColonColon ? qualifier_ns(k - 3, cur_ns_) : cur_ns_; on != cur_ns_)
            e = lookup_in(on, q);
        if (!e || e->kind != EntryKind::Type) return false;
        Type* t = static_cast<Type*>(e->p);
        if (t->kind == TypeKind::TParam) return !t->tmpl;
        if (t->is_enum) return true;
        return t->is_struct() && !t->sd->tmpl && !has_member_template_named(t, sym)
            && any_of(t->sd->statics, [&](const PlainPair<u32, Var*>& m) { return m.first == sym; });
    }
    if (toks_[k - 2].kind == Tok::Dot || toks_[k - 2].kind == Tok::Arrow) return false;
    if (td)
        for (const TParamDef& p : td->params)
            if (p.sym == sym) return !p.is_type && !p.is_template;
    const Entry* e = lookup(sym);
    return e && (e->kind == EntryKind::Var || e->kind == EntryKind::EnumConst) && !concept_defs_.contains(sym);
}

void Parser::skip_template_arg(const TemplateDef* td) {
    usize start = pos_;
    int angle = 0, paren = 0;
    for (;;) {
        Tok k = peek().kind;
        if (k == Tok::Eof) fatal(toks_[start].loc(), "unterminated template parameter list");
        if (paren == 0 && angle == 0 && (k == Tok::Comma || k == Tok::Gt || k == Tok::Shr)) return;
        if (k == Tok::Shr && angle == 1 && paren == 0) {
            close_angle();
            return;
        }
        if (paren == 0 && (k != Tok::Lt || !lt_compares(pos_, td))) angle += angle_nesting(k);
        paren += nesting(k);
        next();
    }
}

TemplateDef* Parser::parse_template_header() {
    auto nearer_concept = [&](u32 s) {
        if (!is_concept_sym(s) || peek(1).kind == Tok::ColonColon) return false;
        const ConceptDef* cd = concept_named(s, pos_);
        int r = cd ? ns_rank(cd->ns) : -1;
        if (r < 0) return false;
        const Entry* e = lookup(s);
        return e && e->depth == 0 && e->kind != EntryKind::Namespace && ns_rank(e->ns) > r;
    };
    next();
    usize lt = pos_;
    expect(Tok::Lt);
    TemplateDef* td = arena().make<TemplateDef>();
    td->runtime = in_runtime();
    td->ns = cur_ns_;
#if FTLC_CUDA
    td->params_pos = lt;
#endif
    if (is(Tok::Gt)) {
        td->pos = SIZE_MAX;
        next();
        return td;
    }
    push_scope();
    while (!is(Tok::Gt)) {
        TParamDef p;
        usize ttp_list = 0;
        u32 paren_name = 0;
        if (is(Tok::ColonColon) && peek(1).kind == Tok::Ident && lookup(peek(1).sym) == lookup_in(0, peek(1).sym)) {
            usize k = past_qualifier_ids(pos_ + 1);
            if (toks_[k].kind == Tok::Ident && is_concept_sym(toks_[k].sym)) next();
        }
        bool tn = is(Tok::KwTypename);
#if FTLC_CUDA
        const bool names_type = tn
            && (peek(1).kind == Tok::ColonColon
                || (peek(1).kind == Tok::Ident && (peek(2).kind == Tok::ColonColon || peek(2).kind == Tok::Lt)));
        if (names_type
#else
        if ((tn && peek(1).kind == Tok::Ident && (peek(2).kind == Tok::ColonColon || peek(2).kind == Tok::Lt))
#endif
            || (is(Tok::Ident) && peek(1).kind == Tok::ColonColon
                && any_of(td->params, [&](const TParamDef& q) { return q.is_type && q.sym == peek().sym; }))) {
            if (tn) next();
            p.type_pos = pos_;
            p.is_type = false;
            for (int d = 0, pd = 0;;) {
                Tok k = peek().kind;
                if (k == Tok::Eof) fatal(toks_[lt].loc(), "unterminated template parameter list");
                if (d == 0 && pd == 0 && (k == Tok::Comma || k == Tok::Gt || k == Tok::Shr || k == Tok::Assign)) break;
                if (d == 0 && pd == 0 && k == Tok::Ident && toks_[pos_ - 1].kind != Tok::ColonColon
                    && toks_[pos_ - 1].kind != Tok::KwTypename && peek(1).kind != Tok::ColonColon
                    && peek(1).kind != Tok::Lt)
                    break;
                if (k == Tok::Shr && d == 1 && pd == 0) {
                    close_angle();
                    break;
                }
                if (k == Tok::LParen) ++pd;
                else if (k == Tok::RParen) --pd;
                else if (pd == 0 && (k != Tok::Lt || !lt_compares(pos_, td))) d += angle_nesting(k);
                if (k == Tok::Ellipsis && d == 0 && pd == 0) p.is_pack = pack_types_ = true;
                next();
            }
        } else if (is(Tok::KwTemplate) && peek(1).kind == Tok::Lt) {
            next();
#if FTLC_CUDA
            bool pack = false, start = true, last_pack = false;
#else
            bool pack = false, start = true;
#endif
            u32 n = 0, values = 0;
            for (usize k = pos_ + 1, d = 0; toks_[k].kind != Tok::Eof; ++k) {
                Tok t = toks_[k].kind;
                if (d == 0 && (t == Tok::Gt || t == Tok::Shr)) break;
                if (start && n < 32) {
                    usize c = past_qualifier_ids(k);
                    values |= u32{t != Tok::KwTypename && t != Tok::KwClass && t != Tok::KwTemplate
                                  && !(toks_[c].kind == Tok::Ident && is_concept_sym(toks_[c].sym))} << n++;
                }
                start = d == 0 && t == Tok::Comma;
                pack |= t == Tok::Ellipsis;
#if FTLC_CUDA
                last_pack = !start && (last_pack || (d == 0 && t == Tok::Ellipsis));
#endif
                if (t == Tok::Lt || t == Tok::LParen) ++d;
                if ((t == Tok::Gt || t == Tok::RParen) && d > 0) --d;
                if (t == Tok::Shr) {
                    if (d == 1) break;
                    d -= 2;
                }
            }
#if FTLC_CUDA
            if ((!pack || (last_pack && n > 1)) && values) p.ttp_n = u8(n);
#else
            if (!pack && values) p.ttp_n = u8(n);
#endif
            p.ttp_lone_pack = pack && n == 1;
            p.ttp_values = values;
            if (!pack && n < 32) p.ttp_arity = u8(n + 1);
            ttp_list = pos_;
            p.ttp_pos = pos_ - 1;
            skip_angles();
            if (!accept(Tok::KwClass)) expect(Tok::KwTypename);
            p.is_type = false;
            p.is_template = true;
            if (accept(Tok::Ellipsis)) p.is_pack = pack_types_ = true;
        } else if (!(is(Tok::KwTypename) && peek(1).kind == Tok::ColonColon) && (accept(Tok::KwTypename) || accept(Tok::KwClass))) {
            p.is_type = true;
            if (accept(Tok::Ellipsis)) p.is_pack = pack_types_ = true;
        } else if (is(Tok::Ident) && (!is_type_start(0) || nearer_concept(peek().sym)) &&
                   none_of(td->params, [&](const TParamDef& q) {
                       return q.is_type && q.sym == peek().sym;
                   })) {
            p.constraint_pos = pos_;
            skip_constraint_name();
            usize c = p.constraint_pos, n = 1;
            while (toks_[c + 1].kind == Tok::ColonColon) c += 2;
            int d = 1;
            for (usize j = c + 2; toks_[c + 1].kind == Tok::Lt && j < pos_ && d > 0; ++j) {
                d += toks_[j].kind == Tok::Lt || toks_[j].kind == Tok::LParen ? 1 : toks_[j].kind == Tok::Gt || toks_[j].kind == Tok::RParen ? -1
                    : toks_[j].kind == Tok::Shr ? -2 : 0;
                n += (d == 1 && toks_[j].kind == Tok::Comma) || (j == c + 2 && toks_[j].kind != Tok::Gt);
            }
            if (const ConceptDef* cd = constraint_concept_at(p.constraint_pos, c); cd && n > cd->td->params.size()
                && none_of(cd->td->params, &TParamDef::is_pack))
                fatal(toks_[c].loc(), "wrong number of template arguments (%zu, should be %zu)", n, cd->td->params.size());
            p.is_type = true;
            if (accept(Tok::Ellipsis)) p.is_pack = pack_types_ = true;
        } else {
#if FTLC_CUDA
            auto type_param = [&](u32 sym) {
                return any_of(td->params, [&](const TParamDef& q) { return q.is_type && q.sym == sym; });
            };
            usize own = pos_;
            while (toks_[own].kind == Tok::KwConst || toks_[own].kind == Tok::KwVolatile) ++own;
            const Tok after = toks_[own + 1].kind;
            const bool whole_type = after == Tok::Ident || after == Tok::Ellipsis || after == Tok::Comma
                || after == Tok::Assign || after == Tok::Gt || after == Tok::Shr;
            if (whole_type && toks_[own].kind == Tok::Ident && type_param(toks_[own].sym)) pos_ = own;
#endif
            p.type_pos = pos_;
            {
                usize k = past_qualifier_ids(pos_);
                if (toks_[k].kind == Tok::Ident && is_concept_sym(toks_[k].sym)) {
                    usize e = toks_[k + 1].kind == Tok::Lt ? angle_end(k + 1) : k + 1;
                    if (e && toks_[e].kind == Tok::KwAuto) p.constraint_pos = pos_, p.type_pos = e;
                }
            }
#if FTLC_CUDA
            if (is(Tok::Ident) && type_param(peek().sym)) next();
#else
            if (is(Tok::Ident) && any_of(td->params, [&](const TParamDef& q) {
                    return q.is_type && q.sym == peek().sym;
                }))
                next();
#endif
            else if (!skip_dependent_tparam_type(td)) {
                bool sv = header_type_;
                header_type_ = true;
                usize from = pos_;
                decl_spec();
                header_type_ = sv;
                for (usize k = from; k < pos_; ++k)
                    if (toks_[k].kind < Tok::KwInt || toks_[k].kind > Tok::KwFloat) {
                        ++tparam_types_parsed_;
                        break;
                    }
            }
#if FTLC_CUDA
            while (accept(Tok::Star) || accept(Tok::Amp) || accept(Tok::KwConst) || accept(Tok::KwVolatile)) {}
#else
            while (accept(Tok::Star) || accept(Tok::Amp) || accept(Tok::KwConst)) {}
#endif
            auto colons_after = [&](usize j) -> usize {
                usize a = j + 1, e = peek(a).kind == Tok::Lt ? angle_end(pos_ + a) : pos_ + a;
                return e && peek(e - pos_).kind == Tok::ColonColon ? e - pos_ : 0;
            };
            {
                usize j = peek(0).kind == Tok::ColonColon;
                for (usize a; peek(j).kind == Tok::Ident && (a = colons_after(j));) j = a + 1;
                if (j && peek(j - 1).kind == Tok::ColonColon && peek(j).kind == Tok::Star) pos_ += j;
            }
#if FTLC_CUDA
            while (accept(Tok::Star) || accept(Tok::Amp) || accept(Tok::KwConst) || accept(Tok::KwVolatile)) {}
#else
            while (accept(Tok::Star) || accept(Tok::Amp) || accept(Tok::KwConst)) {}
#endif
            p.is_type = false;
            if (accept(Tok::Ellipsis)) p.is_pack = pack_types_ = true;
            auto suffixes = [&] {
                while (is(Tok::LBrack) || is(Tok::LParen)) {
                    pos_ = skip_group(toks_, pos_);
                    while (is(Tok::KwConst) || is(Tok::KwVolatile) || is(Tok::Amp) || is(Tok::AmpAmp)) next();
                    if (accept(Tok::KwNoexcept) && is(Tok::LParen)) skip_parens();
                    if (accept(Tok::Arrow))
                        while (!is(Tok::Eof) && !is(Tok::Comma) && !is(Tok::Gt) && !is(Tok::Shr) && !is(Tok::Assign)
                               && !is(Tok::RParen))
                            pos_ = skip_group(toks_, pos_);
                }
            };
            int depth = 0;
            for (;; ++depth) {
                usize cls = 0;
                for (usize j = 1, a; is(Tok::LParen) && peek(j).kind == Tok::Ident && (a = colons_after(j));) {
                    j = a + 1;
                    if (peek(j).kind == Tok::Star) cls = j - 1;
                }
                if (!is(Tok::LParen) || (peek(cls + 1).kind != Tok::Star && peek(cls + 1).kind != Tok::Amp)) break;
                pos_ += cls + 2;
                while (accept(Tok::KwConst)) {}
                if (accept(Tok::Ellipsis)) p.is_pack = pack_types_ = true;
            }
            if (depth && is(Tok::Ident)) paren_name = next().sym;
            for (int d = depth; d > 0; --d) {
                suffixes();
                expect(Tok::RParen);
            }
            if (depth) suffixes();
        }
        if (paren_name) p.sym = paren_name;
        else if (is(Tok::Ident)) p.sym = next().sym;
        else p.sym = interner().intern("__tparam_" + std::to_string(td->params.size()));
        while (!p.is_type && (is(Tok::LParen) || is(Tok::LBrack))) pos_ = skip_group(toks_, pos_);
        if (ttp_list) {
            if (Vec<usize>& l = ttp_lists_[p.sym]; !contains(l, ttp_list)) l.push_back(ttp_list);
        }
        if (accept(Tok::Assign)) {
            p.dflt_pos = pos_;
            skip_template_arg(td);
        }
        td->params.push_back(p);
        if (p.is_template && !p.is_pack) {
            declare(p.sym, EntryKind::Template, ttp_placeholder(p, td->params.size() - 1), 0, {});
        } else if (p.is_type || p.is_template) {
            declare(p.sym, EntryKind::Type, tparam_type(td->params.size() - 1, p.is_pack), 0, {});
        } else {
            declare(p.sym, EntryKind::EnumConst, nullptr, 0, {});
        }
        if (!accept(Tok::Comma)) break;
    }
    pop_scope();
    close_angle();
    if (is_ident(S_requires)) {
        td->head_req_pos = pos_ + 1;
        skip_requires_clause();
    }
    if (is(Tok::LBrack)) [[unlikely]]
        lib_fn_attributes();
    td->pos = pos_;
    return td;
}

bool Parser::bind_ttp(Type* pat, Type* at, Vec<TArg>& out, TBound& bound) {
    TemplateDef* t = at->sd->spec_of ? at->sd->spec_of : at->sd->tmpl;
    usize i = usize(pat->tmpl->ttp_index), n = pat->params.size();
    if (!t || i >= out.size() || !pat->tmpl->ttp_kinds_fit(t)) return false;
    auto scalar_kw = [&](usize k) {
        while (toks_[k].kind == Tok::KwConst || toks_[k].kind == Tok::KwConstexpr) ++k;
        int r = 0;
        for (; toks_[k].kind >= Tok::KwInt && toks_[k].kind <= Tok::KwFloat && toks_[k].kind != Tok::KwVoid; ++k)
            r = max(r, toks_[k].kind >= Tok::KwDouble ? 2 : 1);
        return r;
    };
    for (usize j = 0; pat->tmpl->ttp_exact && j < min(pat->tmpl->params.size(), t->params.size()); ++j) {
        const TParamDef &a = pat->tmpl->params[j], &b = t->params[j];
        if (a.is_type || !a.type_pos || b.is_type || b.is_template || b.is_pack || !b.type_pos) continue;
        Type *ca = nttp_class_type(pat->tmpl, j), *cb = nttp_class_type(t, j);
        int ka = scalar_kw(a.type_pos), kb = scalar_kw(b.type_pos);
        if (ca ? (cb ? !same_type(ca, cb) : kb) : cb ? ka : ka && kb && ka != kb) return false;
    }
    bool no_pack = none_of(pat->params, [](Type* q) { return q && find_pack(q); });
    if (n < t->params.size() && !t->params[n].dflt_pos && !t->params[n].is_pack && no_pack) return false;
    const auto& as = at->sd->partial ? at->sd->primary_args : at->sd->bindings;
    if (n < t->params.size() && no_pack && !at->is_vector() && as.size() == t->params.size() && t->params[n].dflt_pos && !t->params[n].is_pack) {
        Vec<TArg> given, full;
        for (usize k = 0; k < n; ++k) given.push_back(as[k].second);
        if (!softly([&] { return (full = template_args(t, std::move(given))).size() == as.size(); })) return false;
        for (usize k = n; k < full.size(); ++k)
            if (full[k].ty ? !as[k].second.ty || !same_type(full[k].ty, as[k].second.ty)
                           : full[k].tt() != as[k].second.tt() || full[k].value != as[k].second.value)
                return false;
    }
#if FTLC_CUDA
    if (bound[i]) return out[i].tt() == t;
#else
    if (bound[i]) return out[i].tt() == t || alias_of_template(out[i].tt()) == t;
#endif
    out[i] = TArg{};
    out[i].set_tt(t);
    bound[i] = true;
    return true;
}

TemplateDef* Parser::alias_of_template(TemplateDef* a) {
#if FTLC_CUDA
    if (!a->is_alias || a->constraints()) return nullptr;
    for (const Type* o = a->owner; o && o->is_struct(); o = o->sd->outer)
        if (o->sd->tmpl) return nullptr;
    Override lossy(tree_lossy_, false);
    const DepNode* n = alias_tree(a) && a->tree->kind == TypeKind::Dep ? a->tree->dep() : nullptr;
    TemplateDef* c = n && n->op == DepOp::TemplateId ? n->tmpl : nullptr;
    if (!c || c->ttp_index >= 0 || c->constraints()) return nullptr;
    if (c->params.size() != a->params.size() || n->targs.size() != a->params.size()) return nullptr;
    for (usize i = 0; i < a->params.size(); ++i) {
        const TParamDef &p = a->params[i], &q = c->params[i];
        const TArg& t = n->targs[i];
        const bool same = t.ty   ? t.ty->kind == TypeKind::TParam && t.ty->count == i64(i)
                        : t.tt() ? t.tt()->ttp_index == i32(i)
                                 : t.vph == 1 && t.value == value_param(i);
        if (!same || p.is_type != q.is_type || p.is_pack != q.is_pack || !p.dflt_pos != !q.dflt_pos) return nullptr;
        if (p.dflt_pos && !same_default(i, a, c)) return nullptr;
#else
    if (!a || !a->is_alias) return nullptr;
    usize k = past_qualifier_ids(a->pos);
    if (toks_[k].kind != Tok::Ident || toks_[k + 1].kind != Tok::Lt) return nullptr;
    const Entry* e = lookup_in(qualifier_ns(k, a->ns), toks_[k].sym);
    auto* c = e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr;
    if (!c || !c->is_class || c->is_alias || c->params.size() != a->params.size()) return nullptr;
    usize j = k + 2;
    for (usize n = 0; n < a->params.size(); n++) {
        const TParamDef& q = a->params[n];
        if (toks_[j].kind != Tok::Ident || toks_[j].sym != q.sym || q.is_pack != c->params[n].is_pack) return nullptr;
        j += q.is_pack && toks_[j + 1].kind == Tok::Ellipsis ? 2 : 1;
        if (toks_[j].kind != (n + 1 < a->params.size() ? Tok::Comma : Tok::Gt)) return nullptr;
        j++;
#endif
    }
#if FTLC_CUDA
    return c;
#else
    return toks_[j].kind == Tok::Semi ? c : nullptr;
#endif
}

bool Parser::builtin_ttp_view(Type* at, TemplateDef** tt, Vec<Type*>& as) {
    auto tmpl = [&](u32 name) -> TemplateDef* {
        const Entry* e = name ? lookup_q(-2, name) : nullptr;
        return e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr;
    };
    auto inst = [&](const char* name, Type* arg) -> Type* {
        TemplateDef* td = tmpl(interner().intern(name));
        if (!td) return nullptr;
        Vec<TArg> aa;
        aa.push_back(TArg{arg});
        return instantiate_class(td, std::move(aa));
    };
#if FTLC_CUDA
    if (is_function_wrapper(at)) {
        *tt = named_template(!move_only_wrappers_.contains(at->sd) ? "__ftl_function_t" : "__ftl_move_only_function_t");
        as = {at->base};
        return *tt != nullptr;
    }
#endif
    if (!at->is_string()) return false;
    *tt = tmpl(hook(HookId::lib_basic_string));
    TemplateDef* tr = hook_template(HookId::lib_char_traits);
    as = {char_type, tr ? instantiate_class(tr, {TArg{char_type, 0}}) : nullptr, inst("allocator", char_type)};
    return *tt && none_of(as, [](Type* a) { return !a; });
}

TemplateDef* Parser::ttp_placeholder(const TParamDef& tp, usize index) const {
    u32 sym = tp.sym;
    TemplateDef* td = arena().make<TemplateDef>();
    td->name = sym;
    td->ns = cur_ns_;
    td->is_class = true;
    td->ttp_index = i32(index);
    td->ttp_exact = tp.ttp_n || tp.ttp_lone_pack;
    td->ttp_pack = !tp.ttp_arity;
    if (tp.ttp_n) {
        for (usize i = 0, k = tp.ttp_pos + 2; i < tp.ttp_n; ++i) {
            TParamDef p;
            p.sym = interner().intern("__ttp_arg" + std::to_string(i));
            p.is_type = !(tp.ttp_values >> i & 1);
            if (!p.is_type) p.type_pos = k;
            for (int d = 0; i + 1 < tp.ttp_n && d >= 0 && (d > 0 || toks_[k].kind != Tok::Comma); ++k)
                d += toks_[k].kind == Tok::LParen || toks_[k].kind == Tok::Lt ? 1
                    : toks_[k].kind == Tok::RParen || toks_[k].kind == Tok::Gt ? -1
                    : toks_[k].kind == Tok::Shr                                ? -2 : 0;
            ++k;
#if FTLC_CUDA
            p.is_pack = td->ttp_pack && i + 1 == tp.ttp_n;
#endif
            td->params.push_back(p);
        }
        return td;
    }
    TParamDef any;
    any.sym = interner().intern("__ttp_args");
    any.is_type = !(tp.ttp_values & 1);
    any.is_template = tp.ttp_lone_pack && toks_[tp.ttp_pos + 2].kind == Tok::KwTemplate;
    any.is_pack = true;
    td->params.push_back(any);
    return td;
}

TemplateDef* Parser::template_name_arg() {
#if FTLC_CUDA
    TemplateDef* t = named_template_arg();
    while (TemplateDef* c = t ? alias_of_template(t) : nullptr) t = c;
    return t;
}

TemplateDef* Parser::named_template_arg() {
#endif
    usize start = pos_, qe;
    int q = qual_chain(0, &qe);
    int ns = -1;
    if (q != -1) {
        pos_ += qe;
        if (q >= 0 || q == -2) ns = q;
    }
    if (is(Tok::Ident)) {
        const Entry* e = lookup_q(ns, peek().sym);
        if (e && e->kind == EntryKind::Template && peek(1).kind != Tok::Lt && peek(1).kind != Tok::ColonColon) {
            next();
            return static_cast<TemplateDef*>(e->p);
        }
#if FTLC_CUDA
        if (StringView n = interner().name(peek().sym); !e && is_function_wrapper_name(n)
            && (peek(1).kind == Tok::Comma || peek(1).kind == Tok::Gt || peek(1).kind == Tok::Shr)) {
            const char* wrapper = n == "function" ? "__ftl_function_t" : "__ftl_move_only_function_t";
            if (TemplateDef* t = named_template(wrapper)) {
                next();
                return t;
            }
        }
#endif
        auto injected = [&](Type* t) {
            auto in = [&](Type* c) {
                for (; c && c->is_struct() && c->sd; c = c->sd->outer)
                    if (c->sd == t->sd || is_base_of(t, c, nullptr)) return true;
                return false;
            };
            return in(cur_class_) || in(body_class_)
                || any_of(defining_, [&](StructDef* d) { return d == t->sd; });
        };
        if (e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_struct()
            && static_cast<Type*>(e->p)->sd->tmpl && static_cast<Type*>(e->p)->sd->tmpl->name == peek().sym
            && (peek(1).kind == Tok::Comma || peek(1).kind == Tok::Gt || peek(1).kind == Tok::Shr)
            && (!fn_ || e->member || injected(static_cast<Type*>(e->p)))) {
            next();
            return static_cast<Type*>(e->p)->sd->tmpl;
        }
        if (!e && (q == -2 || q == -1) && is_function_wrapper_name(interner().name(peek().sym)) && peek(1).kind != Tok::Lt
            && peek(1).kind != Tok::ColonColon) {
            bool move = interner().name(peek().sym) == "move_only_function";
            if (TemplateDef* t = hook_template(move ? HookId::fn_move_ttp : HookId::fn_ttp)) return next(), t;
        }
    }
    pos_ = start;
    return member_template_arg();
}

TemplateDef* Parser::member_template_arg() {
    usize start = pos_, end = pos_, last = 0;
    if (toks_[end].kind == Tok::KwTypename) ++end;
    usize cls_from = end;
    for (int d = 0;; ++end) {
        Tok t = toks_[end].kind;
        if (t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace) return nullptr;
        if (d == 0 && (t == Tok::Comma || t == Tok::Gt || t == Tok::Shr || t == Tok::Ellipsis || t == Tok::RParen))
            break;
        if (t == Tok::LParen) {
            end = closer(end);
            continue;
        }
        if (t == Tok::Lt) ++d;
        else if (t == Tok::Gt) --d;
        else if (t == Tok::Shr) d -= 2;
        if (d < 0) return nullptr;
        if (d == 0 && t == Tok::ColonColon) last = end;
    }
    if (!last || last == cls_from) return nullptr;
    usize name_at = last + 1 + (toks_[last + 1].kind == Tok::KwTemplate);
    if (toks_[name_at].kind != Tok::Ident || name_at + 1 != end) return nullptr;
    u32 name = toks_[name_at].sym;
    Vec<Token> tk(toks_.begin() + cls_from, toks_.begin() + last);
    Type* cls = nullptr;
    softly([&] {
        usize at = append_tokens(tk, tk.back());
        pos_ = at;
        cls = type_name();
        bool ok = is(Tok::Eof);
        drop_synthetic(at, tk.size() + 1);
        return ok;
    });
    pos_ = start;
#if FTLC_CUDA
    if (!cls || !cls->is_struct() || !cls->sd) {
        tree_lossy_ |= tree_mode_;
        return nullptr;
    }
#else
    if (!cls || !cls->is_struct() || !cls->sd) return nullptr;
#endif
    complete_lazy(cls);
    TemplateDef* found = nullptr;
    bool amb = false;
    if (!class_or_base(cls, [&](Type* c) {
            for (auto& [sym, td] : c->sd->nested_templates)
                if (sym == name && !td->is_var) return found = td, true;
            return false;
        }, &amb))
        return nullptr;
    if (found) pos_ = end;
    return found;
}

static Vec<Type*> instances_so_far(const TemplateDef* td) {
    Vec<Type*> v;
    v.reserve(td->class_inst.size());
    for (const auto& [key, inst] : td->class_inst) v.push_back(inst);
    return v;
}

void Parser::skip_constraint_name() {
    for (;;) {
        bool qualified = accept(Tok::ColonColon);
        while (peek().kind == Tok::Ident && peek(1).kind == Tok::ColonColon) pos_ += 2, qualified = true;
        u32 sym = expect(Tok::Ident).sym;
        if (!qualified && is(Tok::LParen) && interner().name(sym).starts_with("__")) {
            skip_parens();
            return;
        }
#if FTLC_CUDA
        const usize name = pos_ - 1;
#endif
        if (is(Tok::Lt)) skip_angles();
        if (!is(Tok::ColonColon) || peek(1).kind != Tok::Ident) return;
#if FTLC_CUDA
        const bool in_namespace = toks_[name - 1].kind == Tok::ColonColon;
        const Entry* e = in_namespace ? lookup_in(qualifier_ns(name, cur_ns_), sym) : lookup(sym);
        if (!e && concept_named(sym, name)) return;
        if (e && e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class) return;
#endif
        next();
    }
}
void Parser::skip_angles(const TemplateDef* td) {
    usize start = pos_;
    int d = 0;
    do {
        if (!is(Tok::Lt) || d == 0 || !lt_compares(pos_, td)) d += angle_nesting(peek().kind);
        if (is(Tok::LParen)) {
            skip_parens();
            continue;
        }
        if (is(Tok::Eof)) fatal(toks_[start].loc(), "unterminated template argument list");
        next();
    } while (d > 0);
}
usize Parser::requires_clause_end(usize at) {
    Override sv(pos_, at - 1);
    skip_requires_clause();
    return pos_;
}
void Parser::skip_requires_clause() {
    next();
    for (;;) {
        while (accept(Tok::Bang)) {}
        if (is(Tok::LParen)) skip_parens();
        else if (is_ident(S_requires)) {
            next();
            if (is(Tok::LParen)) skip_parens();
            skip_braces();
        } else if (is(Tok::KwTrue) || is(Tok::KwFalse)) next();
        else skip_constraint_name();
        if (is(Tok::AmpAmp) || is(Tok::PipePipe)) {
            next();
            continue;
        }
        break;
    }
}

bool Parser::var_template_decl(TemplateDef* td) {
    int ang = 0;
    auto past = [&](usize k, int& d) {
        if (d > 0 && toks_[k].kind == Tok::LParen) return closer(k) + 1;
        return d += angle_nesting(toks_[k].kind), k + 1;
    };
    usize start = pos_;
    while (toks_[start].kind == Tok::Ident && toks_[start + 1].kind == Tok::LParen
           && (toks_[start].sym == S_alignas || toks_[start].sym == S__Alignas)) {
        start = closer(start + 1) + 1;
    }
    bool paren_decl = false;
    bool plain = true;
    for (usize j = start;; ++j) {
        Tok tk = toks_[j].kind;
        if (tk == Tok::LParen && ang == 0 && j > start && toks_[j - 1].kind == Tok::Ident
            && toks_[j - 1].sym == S_decltype) {
            j = closer(j);
            if (toks_[j].kind == Tok::Eof) return false;
            continue;
        }
        plain &= tk != Tok::LParen && tk != Tok::LBrace
            && !(tk == Tok::Ident && toks_[j].sym == S_operator);
        if (tk == Tok::Semi && ang == 0 && plain && !class_body_depth_) {
            usize nm = j - 1;
            if (int d = 0; toks_[nm].kind == Tok::RBrack)
                for (usize k = start + 1; k < j; k = past(k, d))
                    if (d == 0 && toks_[k].kind == Tok::Ident && toks_[k + 1].kind == Tok::LBrack) {
                        nm = k;
                        break;
                    }
            if (nm <= start || toks_[nm].kind != Tok::Ident || toks_[nm - 1].kind == Tok::ColonColon
                || toks_[nm - 1].kind == Tok::KwStruct || toks_[nm - 1].kind == Tok::KwClass
                || toks_[nm - 1].kind == Tok::KwEnum || is_ident(S_friend) || is_ident(S_union)
                || toks_[start].kind == Tok::KwStruct || toks_[start].kind == Tok::KwClass
                || (toks_[nm - 1].kind == Tok::Ident && toks_[nm - 1].sym == S_union))
                return false;
            td->is_var = true;
            td->name = toks_[nm].sym;
            var_template_body(td, j);
            td->var_init = j;
            return true;
        }
        if (tk == Tok::Eof || tk == Tok::Semi) return false;
        if (tk == Tok::LBrack && ang == 0) {
            j = closer(j);
            if (toks_[j].kind == Tok::Eof) return false;
            continue;
        }
        if (tk == Tok::LParen && ang == 0 && !paren_decl && j > start + 1 && toks_[j - 1].kind == Tok::Ident
            && toks_[j - 2].kind != Tok::ColonColon && direct_init_parens(j, td)) {
            td->is_var = true;
            td->name = toks_[j - 1].sym;
            return var_template_body(td, j);
        }
        if (tk == Tok::LParen) {
            auto memptr = [&] {
                usize m = j + 1 + (toks_[j + 1].kind == Tok::ColonColon);
                while (toks_[m].kind == Tok::Ident && toks_[m + 1].kind == Tok::ColonColon) m += 2;
                return m > j + 1 && toks_[m - 1].kind == Tok::ColonColon && toks_[m].kind == Tok::Star;
            };
            if (ang == 0 && !paren_decl && toks_[j + 1].kind != Tok::Star && !memptr()) return false;
            if (ang == 0) paren_decl = true;
            j = closer(j);
            if (toks_[j].kind == Tok::Eof) return false;
            continue;
        }
        ang += angle_nesting(tk);
        if (ang != 0 || (tk != Tok::Assign && tk != Tok::LBrace)) continue;
        usize nm = j - 1;
        if (int d = 0; toks_[nm].kind == Tok::RBrack || toks_[nm].kind == Tok::RParen || paren_decl)
            for (usize k = start + 1; k < j; k = past(k, d))
                if (d == 0 && toks_[k].kind == Tok::Ident && (toks_[k + 1].kind == Tok::LBrack
                                                    || ((toks_[k - 1].kind == Tok::Star || toks_[k - 1].kind == Tok::KwConst)
                                                        && toks_[k + 1].kind == Tok::RParen))) {
                    nm = k + 1;
                    break;
                }
        if (nm != j - 1 && toks_[nm - 1].kind == Tok::Ident && toks_[nm - 2].kind != Tok::ColonColon) {
            td->is_var = true;
            td->name = toks_[nm - 1].sym;
            return var_template_body(td, j);
        }
        if (paren_decl) return false;
        if (!(j > start + 1 && toks_[j - 1].kind == Tok::Ident && toks_[j - 2].kind != Tok::ColonColon
              && toks_[j - 1].sym != S_operator && toks_[j - 1].sym != S_requires
              && toks_[j - 2].kind != Tok::KwStruct && toks_[j - 2].kind != Tok::KwClass))
            return false;
        td->is_var = true;
        td->name = toks_[j - 1].sym;
        return var_template_body(td, j);
    }
}

bool Parser::member_var_template_def(TemplateDef* td) {
    usize j = pos_;
    for (int ang = 0;; ++j) {
        Tok tk = toks_[j].kind;
        if (tk == Tok::Eof || tk == Tok::Semi || (tk == Tok::LParen && ang == 0)) return false;
        if (tk == Tok::LParen) {
            j = closer(j);
            if (toks_[j].kind == Tok::Eof) return false;
            continue;
        }
        ang += angle_nesting(tk);
        if (ang == 0 && (tk == Tok::Assign || tk == Tok::LBrace)) break;
    }
    if (j < pos_ + 3 || toks_[j - 1].kind != Tok::Ident || toks_[j - 2].kind != Tok::ColonColon
        || toks_[j - 3].kind != Tok::Ident)
        return false;
    usize q = j - 3;
    while (q >= pos_ + 2 && toks_[q - 1].kind == Tok::ColonColon && toks_[q - 2].kind == Tok::Ident) q -= 2;
    int ns = -1;
    Type* cls = nullptr;
    for (; q < j - 1; q += 2) {
        if (cls) {
            cls = cls->is_struct() && cls->sd ? cls->sd->nested_named(toks_[q].sym) : nullptr;
            if (!cls) return false;
            continue;
        }
        const Entry* e = ns >= 0 ? lookup_in(u32(ns), toks_[q].sym) : lookup(toks_[q].sym);
        if (e && e->kind == EntryKind::Namespace) ns = int(e->value);
        else if (e && e->kind == EntryKind::Type) cls = static_cast<Type*>(e->p);
        else return false;
    }
    if (!cls || !cls->is_struct()) return false;
    TemplateDef* old = nullptr;
    for (auto& [sym, m] : cls->sd->nested_templates)
        if (sym == toks_[j - 1].sym && m->is_var && !m->var_init) old = m;
    if (!old || old->params.size() != td->params.size()) return false;
    old->params = td->params;
    return var_template_body(old, j);
}

#if FTLC_CUDA
const Entry* Parser::other_files_class_template(const TemplateDef* td, const Entry* e) const {
    auto fits = [&](const Entry& x) {
        const auto* old = static_cast<const TemplateDef*>(x.p);
        return x.kind != EntryKind::Template || !old->is_class
            || std::ranges::equal(old->params, td->params, [](const TParamDef& a, const TParamDef& b) {
                   return a.is_type == b.is_type && a.is_template == b.is_template && a.is_pack == b.is_pack;
               });
    };
    if (!e || e->rt || fits(*e) || !entry_hidden(td->name, *e)) return e;
    for (const Entry& x : table_[td->name])
        if (x.depth == 0 && x.ns == e->ns && !x.rt && x.kind == EntryKind::Template && fits(x)) return &x;
    return nullptr;
}

TemplateDef* Parser::earlier_file_class_template(const TemplateDef* td, bool fwd, bool& versions) {
    if (!tu_main_lines_ || !tu_count_ || depth() != 0 || class_body_depth_ != 0 || in_runtime()) return nullptr;
    const auto names = tu_prev_names_.find(td->name);
    if (names == tu_prev_names_.end()) return nullptr;
    auto defined_at = [&](usize k) {
        return word_at(k, td->name) && toks_[k - 2].kind == Tok::Gt
            && (toks_[k + 1].kind == Tok::LBrace || toks_[k + 1].kind == Tok::Colon || word_at(k + 1, S_final));
    };
    usize here = fwd ? 0 : td->pos;
    for (usize k = pos_; !here && !ends_unit(k); ++k)
        if (defined_at(k)) here = k - 1;
    for (usize i = names->second.size(); i--;) {
        const Entry& e = names->second[i].entry;
        auto* old = e.kind == EntryKind::Template ? static_cast<TemplateDef*>(e.p) : nullptr;
        if (!old || !old->is_class || old->is_alias || old->ns != td->ns || e.in_std != in_user_std_
            || old->params.size() != td->params.size())
            continue;
        versions = true;
        if (old->class_fwd || !here || same_file_template(old->pos, here, td->name)) return old;
    }
    return nullptr;
}

bool Parser::ends_unit(usize k) const { return toks_[k].kind == Tok::Eof || word_at(k, sym_tu_end_); }

bool Parser::same_file_template(usize then, usize here, u32 name) {
    auto outside_declaration = [&](usize k) {
        const Tok t = toks_[k].kind;
        return t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace || t == Tok::LParen;
    };
    auto rest = [&](usize at) {
        Vec<usize> found;
        for (usize k = at + 2; !ends_unit(k); ++k) {
            if (!word_at(k, name) || toks_[k + 1].kind != Tok::Lt) continue;
            usize from = k;
            while (!outside_declaration(from - 1)) --from;
            if (toks_[from].kind != Tok::KwTemplate || toks_[from + 1].kind != Tok::Lt) continue;
            if (!found.empty() && found.back() == from) continue;
            usize end = k + 1;
            for (int d = 0; !ends_unit(end); ++end)
                if ((d += angle_nesting(toks_[end].kind)) <= 0) break;
            const Tok before = toks_[k - 1].kind;
            const bool is_class = before == Tok::KwStruct || before == Tok::KwClass || word_at(k - 1, S_union);
            if (is_class || toks_[end + 1].kind == Tok::ColonColon) found.push_back(from);
        }
        return found;
    };
    auto unknown_here = [&](usize k) {
        const u32 sym = toks_[k].sym;
        return toks_[k].kind == Tok::Ident && sym != name && tu_prev_names_.contains(sym) && !lookup(sym);
    };
    Vec<usize> was = rest(then), now = rest(here);
    if (was.size() != now.size()) return false;
    was.insert(was.begin(), then), now.insert(now.begin(), here);
    for (usize i = 0; i < now.size(); ++i) {
        if (tu_first_difference(was[i], now[i], true) != SIZE_MAX) return false;
        usize end = now[i];
        while (toks_[end].kind != Tok::LBrace && toks_[end].kind != Tok::Semi) ++end;
        if (toks_[end].kind == Tok::LBrace) end = closer(end);
        for (usize k = now[i]; i && k < end; ++k)
            if (unknown_here(k)) return false;
        if (uses_file_variable(now[i], end) || tu_means_other(was[i], now[i], name, end)) return false;
    }
    return true;
}

bool Parser::specialization_differs(usize then, usize here, usize at, u32 name) {
    if (!in_tu_main(toks_[at].loc())) return tu_means_other(then, here, name);
    while (toks_[at].kind != Tok::LBrace) ++at;
    return tu_means_other(then, here, name, closer(at)) || (Cuda::on() && uses_file_variable(at, closer(at)));
}

bool Parser::uses_file_variable(usize from, usize end) const {
    Vec<const Func*> seen;
    auto same_in_each = [](const Var* v) {
        const Type* t = v->ty;
        while (t->kind == TypeKind::Array) t = t->base;
        const bool constant = v->is_const || (v->cv & Var::obj_const) || (Types::obj_cv(v->ty) & Type::cv_const);
        if (!constant || t->is_arith()) return constant;
        const auto on_device = [](const Var* x) { return Cuda::space_of(x) != Cuda::Space::None; };
        return !on_device(v)
            && std::ranges::none_of(v->crelocs(), [&](const Var::Reloc& r) { return r.target && on_device(r.target); });
    };
    auto named_at = [&](usize k) -> const Entry* {
        const Tok before = toks_[k - 1].kind;
        if (toks_[k].kind != Tok::Ident || before == Tok::Dot || before == Tok::Arrow) return nullptr;
        if (before != Tok::ColonColon) return lookup(toks_[k].sym);
        usize head = k, last = 0;
        while (toks_[head - 1].kind == Tok::ColonColon) head -= toks_[head - 2].kind == Tok::Ident ? 2 : 1;
        const int in = qual_chain(head - pos_, &last);
        return in >= 0 && pos_ + last == k ? lookup_in(u32(in), toks_[k].sym) : nullptr;
    };
    auto of_this_file = [&](const Var* v) {
        if (same_in_each(v) || !in_tu_main(v->loc) || in_group_header(v->loc)) return false;
        return (!Cuda::separate && Cuda::space_of(v) != Cuda::Space::None)
            || any_of(tu_local_, [&](const Pair<u32, void*>& l) { return l.second == v; });
    };
    auto names_one = [&](auto& self, usize from, usize end) -> bool {
        for (usize k = from; k < end; ++k) {
            const Entry* e = named_at(k);
            if (!e || e->depth || e->rt || e->member) continue;
            if (e->kind == EntryKind::Var && of_this_file(static_cast<const Var*>(e->p))) return true;
            if (e->kind != EntryKind::Func) continue;
            for (const Func* f = static_cast<const Func*>(e->p); f; f = f->next_overload) {
                if (!(f->attrs & FnAttr::Internal) || contains(seen, f)) continue;
                seen.push_back(f);
                auto def = tu_defs_.find(const_cast<Func*>(f));
                if (def == tu_defs_.end() || def->second.unit != tu_count_) continue;
                const usize body = def->second.pos;
                if (toks_[body].kind == Tok::LBrace && self(self, body, closer(body))) return true;
            }
        }
        return false;
    };
    return names_one(names_one, from, end);
}

bool Parser::used_between(u32 name, usize from, usize to) const {
    usize begin = from;
    bool named = false;
    for (usize k = from; k < to; ++k) {
        const Tok t = toks_[k].kind;
        if (t == Tok::Semi) {
            if (named && toks_[begin].kind != Tok::KwTemplate && begin != from) return true;
            begin = k + 1, named = false;
        } else if (t == Tok::LBrace || t == Tok::RBrace) {
            if (named) return true;
            begin = k + 1;
        }
        named |= t == Tok::Ident && toks_[k].sym == name;
    }
    return false;
}

#endif
void Parser::define_forward_template(TemplateDef* old, ThinVec<TParamDef> params, usize pos) {
    old->pos = pos;
    inherit_template_defaults(params, old->params);
    old->params = std::move(params);
    old->class_fwd = false;
    ThinVec<Type*> pending = std::move(old->pending);
#if FTLC_CUDA
    bool waits = !old->runtime;
#else
    bool waits = false;
#endif
    for (usize q = pos; old->runtime && !pending.empty() && q < toks_.size() && toks_[q].kind != Tok::LBrace; ++q)
        if (const Entry* e = toks_[q].kind == Tok::Ident && toks_[q].sym != old->name ? lookup(toks_[q].sym) : nullptr)
            waits |= e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->class_fwd;
    bool quiet = old->runtime && !waits;
    waits |= quiet;
    for (Type* st : pending) {
        for (usize i = 0; i < st->sd->bindings.size() && i < old->params.size(); ++i)
            st->sd->bindings[i].first = old->params[i].sym;
        if (!waits) {
            class_instance_body(old, st);
            continue;
        }
        Vec<TArg> args;
        for (const auto& [sym, a] : st->sd->bindings) args.push_back(a);
        String key = targ_key(args);
        st->sd->lazy = true;
        auto [at, made] = lazy_insts_.emplace(st, LazyInst{st, old, std::move(args), std::move(key), nullptr, true, quiet});
        quiet_lazy_ += made && quiet;
    }
}

void Parser::inherit_template_defaults(ThinVec<TParamDef>& to, const ThinVec<TParamDef>& from) {
    if (to.size() != from.size()) return;
    const Vec<u32>* names = nullptr;
    for (usize i = 0; i < to.size(); ++i) {
        if (to[i].dflt_pos || !from[i].dflt_pos) continue;
        to[i].dflt_pos = from[i].dflt_pos;
        to[i].dflt_names = from[i].dflt_names;
        if (to[i].dflt_names) continue;
        bool same = true;
        for (usize j = 0; j < i; ++j) same &= from[j].sym == to[j].sym;
        if (same) continue;
        if (!names) {
            Vec<u32>* v = arena().make<Vec<u32>>();
            for (const TParamDef& q : from) v->push_back(q.sym);
            names = v;
        }
        to[i].dflt_names = names;
    }
}

u32 Parser::operator_name_at(usize k) {
    const Token& o = toks_[k + 1];
    String n = "operator";
    if (o.kind == Tok::LParen) n += "()";
    else if (o.kind == Tok::LBrack) n += "[]";
    else if (o.kind == Tok::Arrow && toks_[k + 2].kind == Tok::Star) n += "->*";
    else if (o.kind == Tok::Le && toks_[k + 2].kind == Tok::Gt) n += "<=>";
    else if (o.kind == Tok::Ident) {
        n += " " + String(interner().name(o.sym)) + (toks_[k + 2].kind == Tok::LBrack ? "[]" : "");
        if (!in_runtime()) alloc_ops_ = true;
    } else if (o.kind == Tok::StrLit && toks_[k + 2].kind == Tok::Ident) {
        StringView id = interner().name(toks_[k + 2].sym);
        return id.starts_with("operator\"\"") ? toks_[k + 2].sym : interner().intern("operator\"\"" + String(id));
    } else n += token_name(o.kind);
    if (o.kind == Tok::Comma) comma_op_ = true;
    if (o.kind == Tok::Amp && !in_runtime()) amp_op_ = true;
    return interner().intern(n);
}

static usize params_at(const Vec<Token>& toks, usize k, bool required, usize* total = nullptr) {
    Vec<Pair<usize, usize>> ps = param_ranges(toks, k);
    if (total) *total = ps.size();
    if (!required) return ps.size();
    usize n = 0;
    for (; n < ps.size() && toks[ps[n].second].kind != Tok::Assign; ++n)
        for (usize j = ps[n].first; j < ps[n].second; j = skip_group(toks, j))
            if (toks[j].kind == Tok::Ellipsis) return n;
    return n;
}

void Parser::member_template(Type* cls, TemplateDef* pre) {
    usize start = pos_;
    if (!pre && !in_runtime() && peek(1).kind == Tok::Lt && peek(2).kind == Tok::Gt) {
        usize k = pos_ + 3;
        while (toks_[k].kind != Tok::LParen && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::LBrace
               && toks_[k].kind != Tok::Lt && toks_[k].kind != Tok::Eof)
            ++k;
        u32 n = toks_[k].kind == Tok::LParen && toks_[k - 1].kind == Tok::Ident ? toks_[k - 1].sym : 0;
        if (n == S_operator) n = 0;
        if (n && none_of(cls->sd->member_templates, [&](const TemplateDef* t) { return t->name == n; }))
            fatal(toks_[k - 1].loc(), "explicit specialization of '{}', which is not a member template",
                  String(interner().name(n)));
    }
    u32 ctor_name = cls->sd->tmpl ? cls->sd->tmpl->name : cls->sd->ctor_name ? cls->sd->ctor_name : cls->sd->name;
    const MemberTmplMemo* memo = nullptr;
    if (!pre && split_pos_ == SIZE_MAX && renamed_toks_.empty())
        if (auto it = member_tmpl_memo_.find(start);
            it != member_tmpl_memo_.end() && it->second.ns == cur_ns_ && it->second.ctor_name == ctor_name)
            memo = &it->second;
    if (memo && memo->proto->is_class)
        if (const Entry* e = lookup(memo->proto->name); e && e->kind == EntryKind::Template && e->depth == depth()
                                                        && static_cast<TemplateDef*>(e->p)->class_fwd
                                                        && static_cast<TemplateDef*>(e->p)->owner == cls)
            memo = nullptr;
#ifndef FTL_CHECKED
    if (memo) {
        TemplateDef* td = arena().make<TemplateDef>(*memo->proto);
        td->owner = cls;
        pos_ = memo->end;
        if (td->is_class) {
            member_class_template(cls, td);
            return;
        }
        if (td->is_ctor) td->name = cls->sd->name;
        cls->sd->member_templates.push_back(td);
        note_member_vtmpl(td);
        mark_member_name(td->name);
        return;
    }
#endif
    u32 types_before = tparam_types_parsed_;
    int diags_before = diag_errors() + diag_warnings();
    TemplateDef* td = pre ? pre : parse_template_header();
    auto recordable = [&] {
        return !pre && td->pos != SIZE_MAX && split_pos_ == SIZE_MAX && renamed_toks_.empty()
            && tparam_types_parsed_ == types_before && diag_errors() + diag_warnings() == diags_before;
    };
    auto record = [&] {
#ifdef FTL_CHECKED
        if (memo && (memo->end != pos_ || !same_member_template(memo->proto, td)))
            fatal(toks_[start].loc(), "internal: the recorded member template declaration differs from a fresh parse");
#endif
        if (!memo) member_tmpl_memo_.emplace(start, MemberTmplMemo{arena().make<TemplateDecl>(*td), pos_, cur_ns_, ctor_name});
    };
    td->owner = cls;
    bool class_key = is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union);
    if (!pre && td->pos == SIZE_MAX && !is(Tok::KwUsing)) {
        if (!class_key && member_specialization(cls)) return;
        td->pos = pos_;
    }
    if (!pre && class_key && peek(1).kind == Tok::Ident
        && peek(2).kind == Tok::Lt)
        if (const Entry* e = lookup(peek(1).sym);
            e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class
            && static_cast<TemplateDef*>(e->p)->owner == cls) {
            TemplateDef* primary = static_cast<TemplateDef*>(e->p);
            td->is_class = true;
            td->name = primary->name;
            pos_ += 2;
            td->args_pos = pos_;
#if FTLC_CUDA
            skip_angles(td);
#else
            skip_angles();
#endif
            if (accept(Tok::Semi)) return;
            td->body_pos = pos_;
            skip_to_class_body(td);
            skip_braces();
            expect(Tok::Semi);
            primary->partials.push_back(td);
            return;
        }
    bool abbreviated = false;
    usize fin = is_ident(S_final, 2);
    if ((is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union)) && peek(1).kind == Tok::Ident
        && (peek(2 + fin).kind == Tok::LBrace || peek(2 + fin).kind == Tok::Colon)) {
        td->is_class = true;
        td->name = peek(1).sym;
        td->pos = pos_;
        skip_to_class_body(td);
        skip_braces();
        expect(Tok::Semi);
        if (const Entry* e = lookup(td->name); e && e->kind == EntryKind::Template && e->depth == depth()
                                              && static_cast<TemplateDef*>(e->p)->class_fwd
                                              && static_cast<TemplateDef*>(e->p)->owner == cls) {
            define_forward_template(static_cast<TemplateDef*>(e->p), td->params, td->pos);
            return;
        }
        if (recordable()) record();
        member_class_template(cls, td);
        return;
    }
    if ((is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union)) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Semi) {
        if (const Entry* e = lookup(peek(1).sym); !(e && e->kind == EntryKind::Template && e->depth == depth()
                                                    && static_cast<TemplateDef*>(e->p)->owner == cls)) {
            td->is_class = true;
            td->class_fwd = true;
            td->name = peek(1).sym;
            td->pos = pos_;
            member_class_template(cls, td);
        }
        pos_ += 3;
        return;
    }
    if (is(Tok::KwUsing) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Assign) {
        td->is_class = true;
        td->is_alias = true;
        td->name = peek(1).sym;
        pos_ += 3;
        td->pos = pos_;
        while (!is(Tok::Semi) && !is(Tok::Eof))
            if (is(Tok::LBrace)) skip_braces();
            else next();
        next();
        cls->sd->nested_templates.push_back({td->name, td});
        sym_bit_set(nested_template_names, td->name);
        mark_member_name(td->name);
        declare(td->name, EntryKind::Template, td, 0, {});
        return;
    }
    if (guide_decl(td)) return;
    if (!pre && var_template_spec(td)) return;
    if (var_template_decl(td)) {
        member_class_template(cls, td);
        return;
    }
    if (!pre) {
        usize j = pos_;
        bool is_static = false;
        for (int d = 0;; ++j) {
            Tok tk = toks_[j].kind;
            if (tk == Tok::Eof || tk == Tok::LParen || tk == Tok::LBrace || tk == Tok::Assign || tk == Tok::KwClass
                || tk == Tok::KwStruct || tk == Tok::KwUsing || (tk == Tok::Ident && toks_[j].sym == S_friend))
                break;
            is_static |= tk == Tok::KwStatic;
            d += angle_nesting(tk);
            if (tk == Tok::Semi) {
                if (d == 0 && is_static && j > pos_ + 1 && toks_[j - 1].kind == Tok::Ident
                    && toks_[j - 2].kind != Tok::ColonColon) {
                    td->is_var = true;
                    td->name = toks_[j - 1].sym;
                    td->pos = pos_;
                    td->var_init = 0;
                    pos_ = j + 1;
                    member_class_template(cls, td);
                    return;
                }
                break;
            }
        }
    }
    if (!pre) abbreviated = append_abbreviated(td) != 0;
    usize k = pos_;
    bool first = true, friend_decl = false, any_friend = false;
    int angles = 0;
    for (;; ++k) {
#if FTLC_CUDA
        if (first && word_at(k, ctor_name) && toks_[k + 1].kind == Tok::Lt) {
            Override end(pos_, k + 1);
            skip_angles(td);
            if (is(Tok::LParen) && peek(2).kind != Tok::RParen) {
                toks_[pos_ - 1] = toks_[k];
                for (; k < pos_ - 1; ++k) toks_[k].kind = Tok::KwInline;
            }
        }
#endif
        const Token& t = toks_[k];
        u32 w = t.kind == Tok::Ident ? t.sym : 0;
        if (t.kind == Tok::Lt && k > pos_ && toks_[k - 1].kind == Tok::Ident) ++angles;
        else if (t.kind == Tok::Gt && angles > 0) --angles;
        else if (t.kind == Tok::Shr) angles = max(0, angles - 2);
        if (t.kind == Tok::LParen && angles > 0 && toks_[closer(k)].kind == Tok::RParen) {
            k = closer(k);
            continue;
        }
#if FTLC_CUDA
        const usize given = friend_decl && w && angles == 0 && toks_[k + 1].kind == Tok::Lt ? angle_end(k + 1) : 0;
        const bool declared_before = given && toks_[given].kind == Tok::LParen
            && toks_[closer(given) + 1].kind != Tok::LParen;
        if (declared_before || t.kind == Tok::Eof || t.kind == Tok::Semi || t.kind == Tok::LBrace) {
            if (declared_before) add_friend(cls->sd, w);
            else if (friend_decl) add_friend_class(cls, pos_, k);
#else
        if (t.kind == Tok::Eof || t.kind == Tok::Semi || t.kind == Tok::LBrace) {
            if (friend_decl) add_friend_class(cls, pos_, k);
#endif
            while (!is(Tok::Semi) && !is(Tok::LBrace)) next();
            if (is(Tok::LBrace)) skip_braces();
            accept(Tok::Semi);
            return;
        }
        if (t.kind == Tok::KwStatic) td->is_static = true;
        if (first && w == S_friend) friend_decl = any_friend = true;
        if (t.kind == Tok::Ident && t.sym == S_operator) {
            const Token& o = toks_[k + 1];
            StringView on = o.kind == Tok::Ident ? interner().name(o.sym) : "";
            bool conversion = (o.kind == Tok::Ident && on != "new" && on != "delete" && on != "co_await")
                || o.kind == Tok::ColonColon
                || (o.kind != Tok::Ident && o.kind != Tok::StrLit && !(o.kind >= Tok::LParen && o.kind <= Tok::Ellipsis));
            td->name = conversion ? interner().intern("operator ") : operator_name_at(k);
            if (friend_decl) add_friend(cls->sd, td->name);
            if (on == "new" || on == "delete") td->is_static = true;
            {
                usize q = o.kind == Tok::LParen || o.kind == Tok::LBrack ? k + 3 : k + 2;
                if (conversion)
                    for (int d = 0; toks_[q].kind != Tok::Eof && toks_[q].kind != Tok::Semi && toks_[q].kind != Tok::LBrace
                                    && !(d <= 0 && toks_[q].kind == Tok::LParen);
                         ++q)
                        d += angle_nesting(toks_[q].kind);
                else
                    while (q < k + 6 && toks_[q].kind != Tok::LParen && toks_[q].kind != Tok::Eof) ++q;
                td->xobj = toks_[q].kind == Tok::LParen && toks_[q + 1].kind == Tok::Ident && toks_[q + 1].sym == S_this;
            }
            break;
        }
        if (w == S_explicit) {
            td->has_explicit = true;
            td->always_explicit = toks_[k + 1].kind != Tok::LParen;
        }
        if (toks_[k + 1].kind == Tok::LParen && (w == S_explicit || w == S_decltype)) {
            if (w == S_decltype) first = false;
            k = closer(k + 1);
            continue;
        }
        if (t.kind == Tok::Ident && toks_[k + 1].kind == Tok::LParen && toks_[k + 2].kind == Tok::Ident
            && ((toks_[k + 3].kind == Tok::RParen && toks_[k + 4].kind == Tok::LParen)
                || toks_[k + 2].sym == S_operator)) {
            first = false;
            continue;
        }
#if FTLC_CUDA
        const bool named_instance = first && w && w == ctor_name && cls->sd->tmpl && toks_[k + 1].kind == Tok::Lt;
        usize ctor_args = named_instance ? angle_end(k + 1) : 0;
        if (ctor_args && (toks_[ctor_args].kind != Tok::LParen || toks_[closer(ctor_args)].kind != Tok::RParen
                          || toks_[closer(ctor_args) + 1].kind == Tok::LParen))
            ctor_args = 0;
#endif
        if (t.kind == Tok::Ident && angles == 0
#if FTLC_CUDA
            && (toks_[k + 1].kind == Tok::LParen || ctor_args
#else
            && (toks_[k + 1].kind == Tok::LParen
#endif
                || (toks_[k + 1].kind == Tok::RParen && toks_[k - 1].kind == Tok::LParen
                    && toks_[k + 2].kind == Tok::LParen && k > pos_ + 1))) {
            td->name = t.sym;
            if (friend_decl) add_friend(cls->sd, t.sym);
            friend_decl = friend_decl && toks_[k - 1].kind != Tok::ColonColon;
            td->is_ctor = first && t.sym == ctor_name;
            if (td->is_ctor) td->name = cls->sd->name;
            td->xobj = toks_[k + 2].kind == Tok::Ident && toks_[k + 2].sym == S_this;
#if FTLC_CUDA
            usize lp = ctor_args ? ctor_args : k + (toks_[k + 1].kind == Tok::RParen ? 2 : 1);
            usize np, rq = params_at(toks_, lp, true, &np);
#else
            usize lp = k + (toks_[k + 1].kind == Tok::RParen ? 2 : 1), np, rq = params_at(toks_, lp, true, &np);
#endif
            td->sig_params = np;
            signature_tokens(toks_, lp, td, [&](usize n, usize j) {
                if (j != SIZE_MAX && n < 31 && loose_param_token(toks_[j], td)) td->loose_params |= 1u << n;
            });
            td->sig_required = u16(min<usize>(rq, 0xffff));
            break;
        }
        bool kw = t.kind == Tok::KwStatic || t.kind == Tok::KwInline || t.kind == Tok::KwConstexpr
            || (t.kind == Tok::Ident && (w == S_consteval || w == S_explicit || w == S_virtual));
        if (!kw) first = false;
    }
    usize j = pos_;
    bool arrow = false;
    for (int d = 0; toks_[j].kind != Tok::Eof; ++j) {
        Tok tk = toks_[j].kind;
        if (tk == Tok::LParen || tk == Tok::LBrack) ++d;
        else if (tk == Tok::RParen || tk == Tok::RBrack) --d;
        else if (d == 0 && (tk == Tok::LBrace || tk == Tok::Semi || tk == Tok::Colon)) break;
        else if (d == 0 && tk == Tok::Arrow) arrow = true;
        else if (d == 0 && arrow && tk == Tok::Lt && toks_[j - 1].kind == Tok::Ident) {
            Override saved(pos_, j);
            skip_angles(td);
            j = pos_ - 1;
        } else if (d == 0 && tk == Tok::Ident && j > k && toks_[j].sym == S_requires) {
            Override saved(pos_, j);
            skip_requires_clause();
            j = pos_ - 1;
        }
    }
    int d = 0;
    for (usize q = k + 1; q < j; ++q) {
        Tok tk = toks_[q].kind;
        if (tk == Tok::LParen || tk == Tok::LBrack) ++d;
        else if (tk == Tok::RParen || tk == Tok::RBrack) --d;
        else if (d == 0 && tk == Tok::Ident && toks_[q].sym == S_requires) {
            td->trailing_req_pos = q + 1;
            break;
        }
    }
    if (toks_[j].kind == Tok::Semi) {
        td->fwd_decl = true;
        note_deleted_template(td, j);
        pos_ = j;
        if (friend_decl) td->is_static = true, friend_tmpls_.insert(td), note_lookup_change();
    } else {
        pos_ = j;
        skip_method_body();
        if (friend_decl) {
            td->is_static = true;
            friend_tmpls_.insert(td);
            note_lookup_change();
            if (const Entry* ne = lookup_in(cls->sd->ns, td->name); ne && ne->kind == EntryKind::Template)
                for (TemplateDef* nt = static_cast<TemplateDef*>(ne->p); nt; nt = nt->next)
                    if (nt->fwd_decl && !nt->def && !nt->owner && nt->params.size() == td->params.size()
                        && fn_params_at(nt->pos, td->name) == fn_params_at(td->pos, td->name))
                        nt->def = td;
        }
    }
    accept(Tok::Semi);
#if FTLC_CUDA
    if (any_friend && td->fwd_decl && !td->deleted) return;
#else
    if (any_friend && td->fwd_decl) return;
#endif
    if (!abbreviated && !any_friend && recordable()) record();
#ifdef FTL_CHECKED
    else if (memo)
        fatal(toks_[start].loc(), "internal: a recorded member template declaration is not recordable in a fresh parse");
#endif
    cls->sd->member_templates.push_back(td);
    note_member_vtmpl(td);
    mark_member_name(td->name);
}

void Parser::member_class_template(Type* cls, TemplateDef* td) {
    if (TemplateDef* ct = cls->sd->tmpl)
        for (TemplateDef* ps : ct->member_partials)
            if (ps->name == td->name) add_member_partial(td, ps, cls);
    cls->sd->nested_templates.push_back({td->name, td});
    note_member_vtmpl(td);
    sym_bit_set(nested_template_names, td->name);
    mark_member_name(td->name);
    declare(td->name, EntryKind::Template, td, 0, {});
}

bool Parser::same_member_template(const TemplateDecl* a, const TemplateDecl* b) const {
    if (a->params.size() != b->params.size()) return false;
    for (usize i = 0; i < a->params.size(); ++i) {
        const TParamDef &p = a->params[i], &q = b->params[i];
        if (p.sym != q.sym || p.is_type != q.is_type || p.is_pack != q.is_pack || p.is_template != q.is_template
            || p.ttp_n != q.ttp_n || p.ttp_arity != q.ttp_arity || p.dflt_simple != q.dflt_simple
            || p.type_simple != q.type_simple || p.ttp_values != q.ttp_values || p.dflt_pos != q.dflt_pos
            || p.dflt_names != q.dflt_names || p.type_pos != q.type_pos || p.constraint_pos != q.constraint_pos)
            return false;
    }
    return (a->is_ctor ? b->is_ctor : a->name == b->name) && a->ns == b->ns && a->runtime == b->runtime
        && a->is_class == b->is_class && a->has_explicit == b->has_explicit && a->always_explicit == b->always_explicit
        && a->is_ctor == b->is_ctor && a->is_static == b->is_static && a->xobj == b->xobj && a->fwd_decl == b->fwd_decl
        && a->deleted == b->deleted && a->is_alias == b->is_alias && a->is_var == b->is_var
        && a->sig_required == b->sig_required && a->pos == b->pos && a->sig_params == b->sig_params
        && a->head_req_pos == b->head_req_pos && a->trailing_req_pos == b->trailing_req_pos && a->var_init == b->var_init
        && a->args_pos == b->args_pos && a->body_pos == b->body_pos
        && a->ttp_index == b->ttp_index && a->lambda_sig == b->lambda_sig && a->static_data == b->static_data;
}

static bool forwards_lvalue(const Type* pattern, const Type* declared) {
    return pattern->kind == TypeKind::Ref && pattern->rref && !pattern->pcv && pattern->base->kind == TypeKind::TParam
        && !pattern->base->cv && declared->kind == TypeKind::Ref && !declared->rref && !declared->copy_in;
}

static Type* decl_arg(const Type* pattern, Type* declared) {
    if (pattern->kind != TypeKind::Ref || declared->kind != TypeKind::Ref) return declared;
    if (forwards_lvalue(pattern, declared)) return Types::ref(Types::qual(declared->base, declared->pcv));
    u8 cv = (declared->pcv | declared->base->cv) & ~(pattern->pcv | pattern->base->cv);
    return Types::qual(declared->base, cv);
}

bool Parser::member_specialization(Type* own) {
    usize lead = 0;
    while (peek(lead).kind == Tok::KwInline || peek(lead).kind == Tok::KwConstexpr) ++lead;
    if (peek(lead).kind == Tok::Ident && peek(lead + 1).kind == Tok::ColonColon && is_ident(S_operator, lead + 2)
        && (is_type_start(lead + 3) || peek(lead + 3).kind == Tok::KwBool)) {
        Type* cls = typedef_named(peek(lead).sym);
        if (!cls || !cls->is_struct() || !cls->sd) return false;
        static const u32 conv = interner().intern("operator ");
        usize at = pos_ + lead + 2;
        pos_ = at + 1;
        Type* to = conversion_type_id();
        pos_ = at - 2 - lead;
        TemplateDef* best = nullptr;
        Vec<TArg> best_args;
        for (TemplateDef* m : cls->sd->member_templates) {
            if (m->name != conv || m->params.empty()) continue;
            Vec<Expr*> none;
            Vec<TArg> got;
            if (!m->pattern) softly([&] { return deduce(m, none, got); });
            TBound bound;
            if (!m->pattern || m->pattern->kind != TypeKind::Func || !m->pattern->base
                || !deduce_conv(m, to, got, bound) || bound.size() != m->params.size()
                || contains(bound, false))
                continue;
            if (!best || conversion_more_specialized(m, best) > 0) best = m, best_args = std::move(got);
        }
        if (!best)
            for (TemplateDef* m : cls->sd->member_templates)
                if (!best && m->name == conv && !m->params.empty() && m->params[0].is_type)
                    best = m, best_args = {{to, 0}};
        if (!best) return false;
        best->member_specs.push_back({targ_key(template_args(best, best_args)), at});
        skip_declaration();
        return true;
    }
    usize k = pos_, tmpl_start = SIZE_MAX, cls_start = 0, name_end = 0;
    u32 name_sym = 0;
    Pair<u32, usize> last_name;
    auto name_here = [&](usize p) {
        if (toks_[p].kind != Tok::Ident) return false;
        usize e = p + 1;
        name_sym = toks_[p].sym;
        if (name_sym == S_operator && toks_[p + 1].kind >= Tok::LParen && toks_[p + 1].kind <= Tok::Ellipsis) {
            usize sv = exchange(pos_, p + 1);
            name_sym = operator_name();
            e = exchange(pos_, sv);
        }
        if (toks_[e].kind != Tok::Lt && toks_[e].kind != Tok::LParen) return false;
        name_end = e;
        return true;
    };
    for (int d = 0; own && !cls_start; ++k) {
        Tok tk = toks_[k].kind;
        if (tk == Tok::Eof || tk == Tok::Semi || tk == Tok::LBrace || tk == Tok::LParen || tk == Tok::Assign) return false;
        if (d == 0 && tk == Tok::Ident && name_here(k)) {
            usize e = toks_[name_end].kind == Tok::Lt ? angle_end(name_end) : name_end;
            if (e && toks_[e].kind == Tok::LParen) cls_start = k;
        }
        d += angle_nesting(tk);
    }
    for (int d = 0; !own; ++k) {
        Tok tk = toks_[k].kind;
        if (tk == Tok::Eof || tk == Tok::Semi || tk == Tok::LBrace || tk == Tok::LParen) return false;
        if (tk == Tok::Lt) {
            if (d == 0 && k > pos_ && toks_[k - 1].kind == Tok::Ident) tmpl_start = k - 1;
            ++d;
        } else if (tk == Tok::Gt || tk == Tok::Shr) {
            d -= tk == Tok::Gt ? 1 : 2;
            if (d == 0 && tmpl_start != SIZE_MAX && toks_[k + 1].kind == Tok::ColonColon && name_here(k + 2)) {
                cls_start = tmpl_start;
                break;
            }
        }
        if (d == 0 && tk == Tok::Ident && toks_[k + 1].kind == Tok::ColonColon && name_here(k + 2))
            cls_start = k, last_name = {name_sym, name_end};
        if (cls_start && toks_[k + 1].kind == Tok::LParen && d == 0) {
            std::tie(name_sym, name_end) = last_name;
            break;
        }
    }
    usize qual_from = 0;
    Type* cls = nullptr;
    if (own) {
        cls = own;
    } else if (toks_[cls_start + 1].kind == Tok::Lt) {
        usize s = cls_start, end;
        while (s >= pos_ + 2 && toks_[s - 1].kind == Tok::ColonColon && toks_[s - 2].kind == Tok::Ident) s -= 2;
        if (s >= pos_ + 1 && toks_[s - 1].kind == Tok::ColonColon) --s;
        int q = s < cls_start ? qual_chain(s - pos_, &end) : -1;
        const Entry* te = q >= 0 && pos_ + end == cls_start ? lookup_in(u32(q), toks_[cls_start].sym)
                                                            : lookup(toks_[cls_start].sym);
        if (!te || te->kind != EntryKind::Template || !static_cast<TemplateDef*>(te->p)->is_class) return false;
        TemplateDef* ctd = static_cast<TemplateDef*>(te->p);
        usize sv = pos_;
        pos_ = cls_start + 1;
        cls = instantiate_class(ctd, template_args(ctd, parse_template_arg_list(ctd)));
        pos_ = sv;
        if (q >= 0 && pos_ + end == cls_start) qual_from = s;
    } else {
        cls = qualified_class_before(cls_start);
        complete_lazy(cls);
        while (cls_start >= pos_ + 2 && toks_[cls_start - 1].kind == Tok::ColonColon
               && toks_[cls_start - 2].kind == Tok::Ident)
            cls_start -= 2;
    }
    if (!cls || !cls->is_struct() || !cls->sd) return false;
    TemplateDef* mt = nullptr;
    Vec<TemplateDef*> cands;
#if FTLC_CUDA
    const u32 class_name = cls->sd->ctor_name ? cls->sd->ctor_name : cls->sd->name;
    bool ctor = name_sym == (cls->sd->tmpl ? cls->sd->tmpl->name : class_name);
    u32 member_name = ctor ? cls->sd->name : name_sym;
    lazy_named(cls->sd, member_name);
#else
    if (cls->sd->tmpl && name_sym == cls->sd->tmpl->name) name_sym = cls->sd->name;
    lazy_named(cls->sd, name_sym);
#endif
    for (TemplateDef* m : cls->sd->member_templates)
#if FTLC_CUDA
        if (m->name == member_name && !m->is_class && !m->params.empty()) mt = m, cands.push_back(m);
#else
        if (m->name == name_sym && !m->is_class && !m->params.empty()) mt = m, cands.push_back(m);
#endif
    if (!mt) return false;
    usize start = pos_;
    bool deleted = false;
    u32 reason = 0;
    bool has_body = false;
    {
        usize j = name_end;
        if (toks_[j].kind == Tok::Lt) {
            for (int d = 0; toks_[j].kind != Tok::Eof; ++j) {
                d += angle_nesting(toks_[j].kind);
                if (d <= 0) break;
            }
            if (toks_[j].kind != Tok::Eof) ++j;
        }
        if (toks_[j].kind == Tok::LParen) {
            j = closer(j);
            while (toks_[j].kind != Tok::Eof && toks_[j].kind != Tok::LBrace && toks_[j].kind != Tok::Semi
                   && toks_[j].kind != Tok::Assign && toks_[j].kind != Tok::LazyBody)
                ++j;
            has_body = toks_[j].kind == Tok::LBrace || toks_[j].kind == Tok::LazyBody;
            deleted = toks_[j].kind == Tok::Assign && toks_[j + 1].kind == Tok::Ident
                && toks_[j + 1].sym == S_delete;
            if (deleted) {
                Override saved(pos_, j + 2);
                reason = delete_reason();
                expect(Tok::Semi);
            }
        }
    }
    auto add_spec = [&](TemplateDef* m, const Vec<TArg>& args) {
        String key = targ_key(args);
        if (!deleted) {
            if (has_body || none_of(m->member_specs, [&](const auto& sp) { return sp.first == key; }))
                m->member_specs.push_back({key, start});
            auto it = m->func_inst.find(key);
            Func* old = it != m->func_inst.end() ? it->second : nullptr;
#if FTLC_CUDA
            if (old && !old->body && has_body) {
#else
            if (old && !old->body && (!old->lazy || (toks_[old->lazy->pos].kind == Tok::Semi)) && has_body) {
#endif
                m->func_inst.erase(it);
                forget_func_hits();
                usize sv = pos_;
                Func* nf = instantiate_func(m, args);
                pos_ = sv;
                if (nf && nf->lazy) {
                    cls->sd->methods.vec.erase_value(nf);
                    nf->inst_of = nullptr;
                    old->lazy = exchange(nf->lazy, nullptr);
                    m->func_inst[key] = old;
                    forget_func_hits();
                    lazy_queue_.push_back(old);
                }
            } else if (!old && has_body && tu_main_lines_ && !in_runtime() && in_tu_main(toks_[start].loc())) {
                usize sv = pos_;
                if (Func* nf = instantiate_func(m, args); nf && nf->lazy && !nf->queued)
                    nf->queued = true, lazy_queue_.push_back(nf);
                pos_ = sv;
            }
        } else if (!in_runtime()) deleted_member_specs_[m].push_back({std::move(key), reason}), deleted_templates_ = true;
        if (m->is_ctor && has_body) skip_method_body();
        else skip_declaration();
        return true;
    };
#if FTLC_CUDA
    auto param_types = [&](usize lparen, int n) {
        Vec<Type*> types;
        Override in_class_ns(cur_ns_, own ? cur_ns_ : cls->sd->ns);
        push_scope();
        if (!own) enter_class_scope(cls);
        push_scope();
        pos_ = lparen + 1;
        for (int i = 0; i < n; ++i) {
            DeclSpec pds = decl_spec();
            u32 pn = 0;
            types.push_back(declarator(pds, &pn, nullptr));
            if (accept(Tok::Assign))
                while (!is(Tok::Comma) && !is(Tok::RParen) && !is(Tok::Eof)) next();
            if (!accept(Tok::Comma)) break;
        }
        pop_scope();
        pop_scope();
        return types;
    };
    auto declared_name = [&](const TemplateDef* m) {
        usize q = m->pos;
        while (toks_[q].kind != Tok::Eof && toks_[q].kind != Tok::LBrace && toks_[q].kind != Tok::Semi
               && !(word_at(q, name_sym) && toks_[q + 1].kind == Tok::LParen))
            ++q;
        return q;
    };
#endif
    if (toks_[name_end].kind == Tok::LParen) {
#if FTLC_CUDA
        bool of_template = start >= 4 && toks_[start - 4].kind == Tok::Gt;
#else
        bool two_heads = pos_ > 3 && toks_[pos_ - 4].kind == Tok::Gt;
#endif
        for (const Func* m : cls->sd->methods)
#if FTLC_CUDA
            if (!own && !of_template && m->method == member_name && !m->tmpl_inst && cls->sd->tmpl) return false;
#else
            if (!own && !two_heads && m->method == name_sym && !m->tmpl_inst && cls->sd->tmpl) return false;
#endif
        DeclSpec ds;
#if FTLC_CUDA
        if (ctor) ds.ty = void_type, pos_ = cls_start;
#else
        ds.ty = void_type;
        if (mt->is_ctor) pos_ = cls_start;
#endif
        else ds = decl_spec();
        Type* rt = ds.const_kw ? Types::qual(ds.ty, ds.ty->cv | Type::cv_const) : ds.ty;
        for (;;) {
            if (accept(Tok::Star)) rt = ptr(rt);
            else if (accept(Tok::Amp) || accept(Tok::AmpAmp)) rt = ref(rt);
            else if (accept(Tok::KwConst)) {
            } else break;
        }
        bool at = pos_ == cls_start || (qual_from && pos_ >= qual_from && pos_ < cls_start);
        int want = param_count_at(name_end);
#if FTLC_CUDA
#endif
        Vec<Type*> pts;
#if FTLC_CUDA
        if (at) pts = param_types(name_end, want);
#else
        if (at && want > 0) {
            pos_ = name_end + 1;
            push_scope();
            enter_class_scope(cls);
            for (int i = 0; i < want; ++i) {
                DeclSpec pds = decl_spec();
                u32 pn = 0;
                pts.push_back(declarator(pds, &pn, nullptr));
                if (accept(Tok::Assign))
                    while (!is(Tok::Comma) && !is(Tok::RParen) && !is(Tok::Eof)) next();
                if (!accept(Tok::Comma)) break;
            }
            pop_scope();
        }
#endif
        pos_ = start;
        if (!at) return false;
        TemplateDef* pick = nullptr;
        Vec<TArg> args;
        int best = 0;
        auto quals_at = [&](usize lp) { return ref_qual_at(lp) * 2 + (toks_[closer(lp) + 1].kind == Tok::KwConst); };
        int want_q = cands.size() > 1 ? quals_at(name_end) : 0;
        for (TemplateDef* m : cands) {
            if (cands.size() > 1) {
#if FTLC_CUDA
                usize q = declared_name(m);
#else
                usize q = m->pos;
                while (toks_[q].kind != Tok::Eof && toks_[q].kind != Tok::LBrace && toks_[q].kind != Tok::Semi
                       && !(toks_[q].kind == Tok::Ident && toks_[q].sym == m->name && toks_[q + 1].kind == Tok::LParen))
                    ++q;
#endif
                if (toks_[q].kind == Tok::Ident && quals_at(q + 1) != want_q) continue;
            }
            signature_pattern(m);
            if (!m->pattern || m->pattern->kind != TypeKind::Func
                || m->pattern->params.size() != usize(want))
                continue;
            Deduction d(*this, m->params.size());
            Type *pr = m->pattern->base, *r = rt;
            if (pr->kind == TypeKind::Ref && r->kind == TypeKind::Ref) pr = pr->base, r = r->base;
            bool ret_ok = d.type(pr, r), ok = true;
            for (usize i = 0; i < pts.size() && i < m->pattern->params.size() && ok; ++i)
                ok = d.type(unref(m->pattern->params[i]), decl_arg(m->pattern->params[i], pts[i]));
            int fit = ok ? ref_cv_fit(m->pattern->params, pts) : -1;
            if (fit < best || (!ret_ok && pts.empty())) continue;
#if FTLC_CUDA
            usize n = 0;
            while (n < d.bound.size() && d.bound[n]) ++n;
            Vec<TArg> got(d.out.begin(), d.out.begin() + static_cast<long>(n));
            bool rest_fits = true;
            for (usize i = n; i < d.bound.size() && rest_fits; ++i) {
                const bool last_pack = m->params[i].is_pack && i + 1 == d.bound.size();
                rest_fits = !d.bound[i] && (m->params[i].dflt_pos ? nttp_type_ok(m, got, i) : last_pack);
            }
            if (!n || !rest_fits) continue;
            if (pick && fit <= best && more_specialized(pick, m, want, want, 0, 0) > 0) continue;
            if (softly([&] { return got = template_args(m, got), true; })) pick = m, args = std::move(got), best = fit;
#else
            usize nb = d.bound.size();
            bool empty_tail = nb && !d.bound[nb - 1] && nb == m->params.size() && m->params[nb - 1].is_pack;
            if (std::all_of(d.bound.begin(), d.bound.end() - empty_tail, [](bool b) { return b; }))
                if (!pick || fit > best || more_specialized(pick, m, want, want, 0, 0) <= 0) {
                    pick = m, args = d.out, best = fit;
                    if (empty_tail) args.resize(nb - 1);
                }
#endif
        }
        if (!pick) return false;
#if FTLC_CUDA
        return add_spec(pick, args);
#else
        return add_spec(pick, template_args(pick, args));
#endif
    }
    pos_ = name_end;
    if (cands.size() > 1) {
        usize j = pos_;
        for (int d = 0; toks_[j].kind != Tok::Eof; ++j) {
            d += angle_nesting(toks_[j].kind);
            if (d <= 0 && toks_[j].kind != Tok::Lt) break;
        }
        if (toks_[j].kind != Tok::Eof && toks_[j + 1].kind == Tok::LParen) {
            int want = param_count_at(j + 1), want_rq = ref_qual_at(j + 1);
            bool want_c = toks_[closer(j + 1) + 1].kind == Tok::KwConst;
            Vec<TemplateDef*> same;
            for (TemplateDef* m : cands) {
#if FTLC_CUDA
                usize q = declared_name(m);
#else
                usize q = m->pos;
                while (toks_[q].kind != Tok::Eof && toks_[q].kind != Tok::LBrace && toks_[q].kind != Tok::Semi
                       && !(toks_[q].kind == Tok::Ident && toks_[q].sym == m->name && toks_[q + 1].kind == Tok::LParen)
                )
                    ++q;
#endif
                if (toks_[q].kind == Tok::Ident && param_count_at(q + 1) == want && ref_qual_at(q + 1) == want_rq
                    && (toks_[closer(q + 1) + 1].kind == Tok::KwConst) == want_c)
                    mt = m, same.push_back(m);
            }
#if FTLC_CUDA
#endif
            if (same.size() > 1) {
#if FTLC_CUDA
                Vec<Type*> pts = param_types(j + 1, want);
#else
                Vec<Type*> pts;
                pos_ = j + 2;
                push_scope();
                enter_class_scope(cls);
                for (int i = 0; i < want; ++i) {
                    DeclSpec pds = decl_spec();
                    u32 pn = 0;
                    pts.push_back(declarator(pds, &pn, nullptr));
                    if (!accept(Tok::Comma)) break;
                }
                pop_scope();
#endif
                pos_ = name_end;
                Vec<TArg> given;
                if (is(Tok::Lt)) given = parse_template_arg_list(mt, &same), pos_ = name_end;
                int best = 0;
                TemplateDef* pick = nullptr;
                for (TemplateDef* m : same) {
                    signature_pattern(m);
                    if (!m->pattern || m->pattern->kind != TypeKind::Func || m->pattern->params.size() != pts.size())
                        continue;
                    Deduction d(*this, m->params.size());
                    bool ok = true;
                    for (usize i = 0; i < given.size() && i < m->params.size() && !m->params[i].is_pack && ok; ++i)
                        if ((ok = m->params[i].is_type == (given[i].ty != nullptr))) d.out[i] = given[i], d.bound[i] = true;
                    for (usize i = 0; i < pts.size() && ok; ++i) ok = d.type(unref(m->pattern->params[i]), decl_arg(m->pattern->params[i], pts[i]));
#if FTLC_CUDA
                    for (usize i = given.size(); i < m->params.size() && ok && !given.empty(); ++i)
                        ok = nttp_type_ok(m, given, i);
#endif
                    if (int fit = ok ? ref_cv_fit(m->pattern->params, pts) : -1; fit > best || (fit == best && (!pick || more_specialized(pick, m, pts.size(), pts.size(), 0, 0) <= 0)))
                        mt = pick = m, best = fit;
                }
            }
        }
    }
#if FTLC_CUDA
    Vec<TArg> args = parse_template_arg_list(mt);
    if (is(Tok::LParen) && args.size() < mt->params.size()) {
        const usize list_end = pos_;
        const Vec<Type*> pts = param_types(list_end, param_count_at(list_end));
        pos_ = list_end;
        signature_pattern(mt);
        Deduction d(*this, mt->params.size());
        const Type* pattern = mt->pattern;
        bool ok = pattern && pattern->kind == TypeKind::Func && pattern->params.size() == pts.size();
        for (usize i = 0; i < args.size() && ok; ++i) d.out[i] = args[i], d.bound[i] = true;
        for (usize i = 0; i < pts.size() && ok; ++i)
            ok = d.type(unref(pattern->params[i]), decl_arg(pattern->params[i], pts[i]));
        for (usize i = args.size(); i < mt->params.size() && ok && d.bound[i] && !mt->params[i].is_pack; ++i)
            args.push_back(d.out[i]);
    }
    return add_spec(mt, template_args(mt, args));
#else
    Vec<TArg> args = template_args(mt, parse_template_arg_list(mt));
    return add_spec(mt, args);
#endif
}

int Parser::ref_cv_fit(ListRef<Type*> ps, ListRef<Type*> pts) {
    int fit = 0;
    for (usize i = 0; i < ps.size() && i < pts.size(); ++i) {
        Type *p = ps[i], *a = pts[i];
        if (p->kind != TypeKind::Ref || p->copy_in) continue;
        u8 pcv = p->pcv | p->base->cv, acv = a->kind == TypeKind::Ref ? a->pcv | a->base->cv : 0;
        if (pcv & ~acv) return -1;
        fit += ((pcv & Type::cv_const) != 0) + ((pcv & Type::cv_volatile) != 0);
    }
    return fit;
}

int Parser::ref_qual_at(usize k) {
    k = closer(k);
    for (++k; toks_[k].kind == Tok::KwConst || toks_[k].kind == Tok::Amp || toks_[k].kind == Tok::AmpAmp; ++k)
        if (toks_[k].kind != Tok::KwConst) return toks_[k].kind == Tok::Amp ? 1 : 2;
    return 0;
}

int Parser::param_count_at(usize k) { return int(params_at(toks_, k, false)); }

void Parser::specialization() {
    while (cxx() && is(Tok::KwTemplate) && peek(1).kind == Tok::Lt && peek(2).kind == Tok::Gt) pos_ += 3;
    skip_class_qualifier();
    if ((is(Tok::KwStruct) || is(Tok::KwClass) || is_ident(S_union)) && peek(1).kind == Tok::Ident
        && peek(2).kind == Tok::Lt) {
        bool is_union = is_ident(S_union);
        next();
        u32 tn = next().sym;
        bool std_scope = class_qual_ns_ == -2 || (class_qual_ns_ == -1 && in_user_std_ && !cur_ns_ && !in_runtime());
#if FTLC_CUDA
        const Entry* e = lookup_q(class_qual_ns_, tn);
#else
        const Entry* e = class_qual_ns_ >= 0 ? lookup_in(u32(class_qual_ns_), tn) : nullptr;
#endif
        if (!e && !class_qual_tmpl_) e = lookup(tn);
        if (std_scope && !class_qual_tmpl_ && e && !e->rt && !e->in_std) e = lookup_q(-2, tn);
        if (!class_qual_tmpl_ && (!e || e->kind != EntryKind::Template))
            fatal(toks_[pos_ - 1].loc(), "'{}' is not a class template", String(interner().name(tn)));
        TemplateDef* td = class_qual_tmpl_ ? class_qual_tmpl_ : static_cast<TemplateDef*>(e->p);
        u32 sv_ns = cur_ns_;
        if (class_qual_ns_ >= 0) cur_ns_ = td->ns;
        struct NsUndo {
            u32& ns;
            u32 v;
            ~NsUndo() { ns = v; }
        } ns_undo{cur_ns_, sv_ns};
        Vec<TArg> args = template_args(td, parse_template_arg_list(td));
        Type* outer = nullptr;
        while (td->is_class && is(Tok::ColonColon) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Lt) {
            Type* inst = instantiate_class(td, args);
            complete_lazy(inst);
            TemplateDef* m = nullptr;
            if (inst->is_struct())
                for (auto& [sym, nt] : inst->sd->nested_templates)
                    if (sym == peek(1).sym && nt->is_class) m = nt;
            if (!m) fatal(peek(1).loc(), "no member template '{}'", interner().name(peek(1).sym));
            pos_ += 2;
            td = m;
            outer = inst;
            args = template_args(td, parse_template_arg_list(td));
        }
        if (!outer && td->runtime && in_user_std_ && !in_runtime() && is(Tok::Semi)
            && std::ranges::all_of(args, [](const TArg& a) { return a.ty && a.ty->is_arith() && !a.ty->is_enum; })) {
            next();
            return;
        }
        if (!outer && td->owner && td->owner->is_struct()) outer = td->owner;
        if (td->is_class && is(Tok::ColonColon) && peek(1).kind == Tok::Ident
            && (peek(2).kind == Tok::LBrace || peek(2).kind == Tok::Colon || peek(2).kind == Tok::Semi)) {
            Type* inst = instantiate_class(td, args);
            complete_lazy(inst);
            Type* nt = inst->is_struct() ? inst->sd->nested_named(peek(1).sym) : nullptr;
            if (!nt || !nt->is_class())
                fatal(peek(1).loc(), "no member class '{}'", interner().name(peek(1).sym));
            pos_ += 2;
            StructDef* old = nt->sd;
            nt->size = 0, nt->align = 1;
            nt->sd = arena().make<StructDef>();
            nt->sd->name = old->name, nt->sd->ctor_name = old->ctor_name, nt->sd->is_union = old->is_union;
            nt->sd->ns = old->ns, nt->sd->outer = inst;
            if (accept(Tok::Semi)) return;
            push_scope();
            enter_class_scope(inst);
            push_scope();
            class_body(nt, nt->sd->name);
            pop_scope(), pop_scope();
            expect(Tok::Semi);
            return;
        }
        String key = targ_key(args);
        auto prev = td->class_inst.find(key);
#if FTLC_CUDA
        bool own = false;
#endif
        if (prev != td->class_inst.end() && prev->second && prev->second->sd && prev->second->sd->complete
            && prev->second->sd->tmpl != td && is(Tok::Semi)) {
            next();
            return;
        }
#if FTLC_CUDA
        bool other_text = false;
#endif
        if (prev != td->class_inst.end() && prev->second && prev->second->is_struct() && prev->second->sd->spec_of == td
            && prev->second->sd->complete && prev->second->sd->def_pos && prev->second->sd->def_unit != tu_count_) {
#if FTLC_CUDA
            auto same = [&](const Type* t) {
                const usize then = t->sd->def_pos;
                return tu_first_difference(then, pos_) == SIZE_MAX
                    && !specialization_differs(then, pos_, pos_, td->name);
            };
            other_text = tu_first_difference(prev->second->sd->def_pos, pos_) != SIZE_MAX;
            own = !same(prev->second);
            if (own)
                for (auto& [other_key, other] : other_specs_[td])
                    if (other_key == key && same(other)) {
                        std::swap(other, td->class_inst[key]), forget_instances(), own = false;
                        break;
                    }
            if (!own) {
                class_redefined(td->class_inst[key], peek().loc());
                expect(Tok::Semi);
                return;
            }
        }
        if (Vec<MemberText> added;
            other_text && members_of_other_text(prev->second->sd->def_pos, pos_, td->name, added)) {
            add_members(prev->second, added);
            skip_class_body();
#else
            class_redefined(prev->second, peek().loc());
#endif
            expect(Tok::Semi);
            return;
        }
        Type* st = prev != td->class_inst.end() && prev->second && prev->second->is_class() && prev->second->sd
                && (prev->second->sd->tmpl == td || !prev->second->sd->complete)
            ? prev->second
            : arena().make<Type>();
#if FTLC_CUDA
        for (usize i = td->pending.size(); i-- > 0;)
            if (td->pending[i] == st) td->pending.erase(td->pending.begin() + i);
        lazy_insts_.erase(st);
        if (st->sd && !in_runtime()) drop_friends(st);
#endif
        st->kind = TypeKind::Struct;
        st->size = 0;
        st->align = 1;
        st->sd = arena().make<StructDef>();
        st->sd->name = instance_name(td, key);
        st->sd->ctor_name = td->name;
        st->sd->spec_of = td;
#if FTLC_CUDA
        if (own || td->file_own) st->sd->local_id = ++local_classes_;
#endif
        st->sd->is_union = is_union;
        st->sd->ns = cur_ns_;
        st->sd->outer = outer;
        pair_params(td->params, args, st->sd->primary_args);
#if FTLC_CUDA
        if (own) other_specs_[td].push_back({key, prev->second});
        if (prev != td->class_inst.end() && prev->second != st) forget_instances();
#else
        if (prev != td->class_inst.end() && prev->second != st)
            for (InstHit& h : inst_hits_) h.td = nullptr;
#endif
        td->class_inst[key] = st;
        td->pending.erase_value(st);
        if (td->runtime && !in_runtime()) note_program_spec(td, args.empty() ? nullptr : args[0].ty);
        if (outer) {
            push_scope();
            enter_class_scope(outer);
            push_scope();
        }
        if (is(Tok::LBrace) || is(Tok::Colon)
            || (is_ident(S_final) && (peek(1).kind == Tok::LBrace || peek(1).kind == Tok::Colon))) {
            if (tu_main_lines_) st->sd->def_pos = u32(pos_), st->sd->def_unit = u32(tu_count_);
            class_body(st, st->sd->name);
        }
        if (outer) pop_scope(), pop_scope();
        expect(Tok::Semi);
        return;
    }
    if (cxx()) {
        TemplateDef* vs = arena().make<TemplateDef>();
        vs->ns = cur_ns_;
        vs->runtime = in_runtime();
        if (TemplateDef* primary = var_template_spec(vs)) return define_var_template_spec(primary, vs);
    }
    if (cxx() && member_specialization()) return;
    spec_pending_ = true;
    top_level();
    spec_pending_ = false;
}

void Parser::skip_class_qualifier() {
    class_qual_ns_ = -1;
    class_qual_tmpl_ = nullptr;
#if FTLC_CUDA
    if ((is(Tok::KwStruct) || is(Tok::KwClass)) && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident) {
        toks_[pos_ + 1] = toks_[pos_];
        ++pos_;
    }
#endif
    if (!(is(Tok::KwStruct) || is(Tok::KwClass)) || peek(1).kind != Tok::Ident || peek(2).kind != Tok::ColonColon)
        return;
    usize qe;
    class_qual_ns_ = qual_chain(1, &qe);
    usize k = past_qualifier_ids(pos_ + 1);
    Tok nx = toks_[k + 1].kind;
    bool body = nx == Tok::LBrace || (nx == Tok::Colon && toks_[k + 2].kind != Tok::Colon)
        || (nx == Tok::Ident && (toks_[k + 1].sym == S_final));
    if (toks_[k].kind != Tok::Ident || (nx != Tok::Lt && !body)) return;
    Type* c = nullptr;
    for (usize j = pos_ + 1; class_qual_ns_ < 0 && j + 1 < k; j += 2) {
        const Entry* e = j == pos_ + 1 ? lookup(toks_[j].sym) : nullptr;
        c = c ? c->sd->nested_named(toks_[j].sym) : e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
        if (!c || !c->is_struct()) break;
    }
    if (c && c->is_struct())
        for (auto& [sym, nt] : c->sd->nested_templates)
            if (sym == toks_[k].sym) class_qual_tmpl_ = nt;
    toks_[k - 1] = toks_[pos_];
    pos_ = k - 1;
}

TemplateDef* Parser::abbreviated_template(usize paren) {
    usize k = paren ? paren : pos_;
    if (!paren && (pos_ >> 12) < no_abbrev_.size() && no_abbrev_[pos_ >> 12]
        && (no_abbrev_[pos_ >> 12][(pos_ >> 6) & 63] >> (pos_ & 63) & 1))
        return nullptr;
    auto none = [&]() -> TemplateDef* {
        if (!paren) note_no_abbrev();
        return nullptr;
    };
    int d = 0;
    for (; !paren; ++k) {
        Tok kd = toks_[k].kind;
        if (kd == Tok::Eof || ((kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::Assign) && d == 0)) return none();
        if (kd == Tok::Ident && d == 0 && toks_[k].sym == S_operator) {
            usize j = k + 1;
            if (toks_[j].kind == Tok::LParen && toks_[j + 1].kind == Tok::RParen) j += 2;
            if (decltype_auto_at(j - pos_)) j += 4;
            while (toks_[j].kind != Tok::LParen && toks_[j].kind != Tok::Eof && toks_[j].kind != Tok::Semi
                   && toks_[j].kind != Tok::LBrace)
                ++j;
            if (toks_[j].kind != Tok::LParen) return none();
            k = j;
            break;
        }
        if (kd == Tok::Lt) ++d;
        else if (kd == Tok::Gt && d > 0) --d;
        else if (kd == Tok::Shr && d >= 2)
            d -= 2;
        if (kd == Tok::LParen && d == 0 && k > pos_ && toks_[k - 1].kind == Tok::Ident) {
            if (u32 w = toks_[k - 1].sym; w != S_decltype && w != S_explicit) break;
            int p = 0;
            for (; toks_[k].kind != Tok::Eof; ++k) {
                if (toks_[k].kind == Tok::LParen) ++p;
                if (toks_[k].kind == Tok::RParen && --p == 0) break;
            }
        }
    }
    for (usize j = k, dd = 0;; ++j) {
        Tok kd = toks_[j].kind;
        if (kd == Tok::KwAuto) break;
        if (kd == Tok::Eof) return none();
        if (opens(kd)) ++dd;
        else if (closes(kd) && --dd == 0) return none();
    }
    int n = 0, depth = 0;
    bool start = true;
    usize qual_start = 0;
    Vec<usize> constrained;
    Vec<bool> packs;
    auto pack_at = [&](usize e) {
        while (toks_[e].kind == Tok::Amp || toks_[e].kind == Tok::AmpAmp || toks_[e].kind == Tok::KwConst
               || toks_[e].kind == Tok::Star)
            ++e;
        return toks_[e].kind == Tok::Ellipsis;
    };
    for (usize j = k; toks_[j].kind != Tok::Eof; ++j) {
        Tok kd = toks_[j].kind;
        if (opens(kd)) {
            ++depth;
            start = depth == 1;
            continue;
        }
        if (closes(kd)) {
            if (--depth == 0) break;
            continue;
        }
        if (depth != 1) continue;
        if (kd == Tok::Comma) {
            start = true;
            continue;
        }
        if (start && (kd == Tok::KwConst || kd == Tok::KwVolatile)) continue;
        if (start && kd == Tok::Ident && toks_[j].sym == S_this) continue;
        if (start && ((kd == Tok::Ident && toks_[j + 1].kind == Tok::ColonColon)
                      || (kd == Tok::ColonColon && toks_[j + 1].kind == Tok::Ident && !qual_start))) {
            if (!qual_start) qual_start = kd == Tok::ColonColon ? j + 1 : j;
            if (kd == Tok::ColonColon) continue;
            ++j;
            continue;
        }
        if (start
            && (kd == Tok::KwAuto || (kd == Tok::Ident && toks_[j + 1].kind == Tok::KwAuto && !lookup(toks_[j].sym)))
            && !auto_trailing_return(kd == Tok::KwAuto ? j + 1 : j + 2)) {
            ++n;
            constrained.push_back(kd == Tok::Ident ? (qual_start ? qual_start : j) : 0);
            packs.push_back(pack_at(kd == Tok::Ident ? j + 2 : j + 1));
        } else if (start && kd == Tok::Ident && toks_[j + 1].kind == Tok::Lt && is_concept_sym(toks_[j].sym)) {
            usize e = j + 1;
            for (int ad = 0; toks_[e].kind != Tok::Eof; ++e) {
                ad += angle_nesting(toks_[e].kind);
                if (ad <= 0) break;
            }
            if ((toks_[e].kind == Tok::Gt || toks_[e].kind == Tok::Shr) && toks_[e + 1].kind == Tok::KwAuto) {
                ++n;
                constrained.push_back(qual_start ? qual_start : j);
                packs.push_back(pack_at(e + 2));
                j = e + 1;
            }
        }
        qual_start = 0;
        start = false;
    }
    if (n == 0) return none();
    TemplateDef* td = arena().make<TemplateDef>();
    td->runtime = in_runtime();
    td->ns = cur_ns_;
    for (int i = 0; i < n; ++i) {
        TParamDef p;
        p.sym = interner().intern((paren ? "__auto_l" + std::to_string(paren) + "_" : String("__auto_")) + std::to_string(i));
        p.is_type = true;
        p.constraint_pos = constrained[i];
        p.is_pack = packs[i];
        td->params.push_back(p);
    }
    td->pos = pos_;
    return td;
}

usize Parser::append_abbreviated(TemplateDef* td) {
    if (!cxx()) return 0;
    TemplateDef* ab = abbreviated_template();
    if (!ab) return 0;
    for (const TParamDef& p : ab->params) td->params.push_back(p);
    return ab->params.size();
}

bool Parser::direct_init_parens(usize k, const TemplateDef* td) {
    usize e = closer(k);
    if (toks_[e].kind != Tok::RParen || toks_[e + 1].kind != Tok::Semi) return false;
    for (usize j = k + 1; j < e; ++j) {
        if (toks_[j].kind == Tok::Comma) return false;
        if (toks_[j].kind == Tok::LParen || toks_[j].kind == Tok::LBrack || toks_[j].kind == Tok::LBrace)
            j = skip_group(toks_, j) - 1;
    }
    usize f = k + 1 + (toks_[k + 1].kind == Tok::Minus || toks_[k + 1].kind == Tok::Plus);
    Tok t = toks_[f].kind;
    if (t == Tok::IntLit || t == Tok::FloatLit || t == Tok::CharLit || t == Tok::StrLit) return true;
    if (t != Tok::Ident || toks_[f + 1].kind == Tok::ColonColon) return false;
    for (const TParamDef& p : td->params)
        if (p.sym == toks_[f].sym) return !p.is_type && !p.is_template;
    const Entry* en = lookup(toks_[f].sym);
    return en && (en->kind == EntryKind::Var || en->kind == EntryKind::EnumConst);
}

bool Parser::var_template_body(TemplateDef* td, usize eq) {
#if FTLC_CUDA
    for (; is_ident(S_constexpr) || is_ident(S_inline) || is(Tok::KwStatic) || is_ident(S_constinit); next())
        td->is_static |= is(Tok::KwStatic);
#else
    while (is_ident(S_constexpr) || is_ident(S_inline) || is(Tok::KwStatic) || is_ident(S_constinit)) next();
#endif
    td->pos = pos_;
    td->var_init = eq + 1;
    pos_ = eq;
    skip_var_init();
    next();
    return true;
}
void Parser::skip_var_init() {
    while (!is(Tok::Semi) && !is(Tok::Eof)) {
        if (is(Tok::LBrace)) skip_braces();
        else if (is(Tok::LParen)) skip_parens();
        else next();
    }
}

TemplateDef* Parser::member_var_template_of_instance(usize k) {
    usize q = k - 2;
    for (int d = 0; q > pos_; --q) {
        Tok tq = toks_[q].kind;
        d += tq == Tok::Gt ? 1 : tq == Tok::Shr ? 2 : tq == Tok::Lt ? -1 : 0;
        if (d == 0) break;
    }
    const Entry* ce = toks_[q - 1].kind == Tok::Ident ? lookup(toks_[q - 1].sym) : nullptr;
    if (usize q0 = q - 1, qe = 0; q0 > pos_ + 1 && toks_[q0 - 1].kind == Tok::ColonColon) {
        while (q0 > pos_ + 1 && toks_[q0 - 1].kind == Tok::ColonColon && toks_[q0 - 2].kind == Tok::Ident)
            q0 -= 2;
        if (int qn = qual_chain(q0 - pos_, &qe); qn != -1 && qe == q - 1 - pos_)
            ce = lookup_q(qn, toks_[q - 1].sym);
    }
    if (ce && ce->kind == EntryKind::Template && static_cast<TemplateDef*>(ce->p)->is_class) {
        auto* ct = static_cast<TemplateDef*>(ce->p);
        Override at(pos_, q);
        Type* inst = instantiate_class(ct, template_args(ct, parse_template_arg_list(ct)));
        complete_lazy(inst);
        if (inst->is_struct())
            for (auto& [sym, nt] : inst->sd->nested_templates)
                if (sym == toks_[k].sym && nt->is_var) return nt;
    }
    return nullptr;
}

#if !FTLC_CUDA
const Entry* Parser::earlier_class_template(u32 name, const TemplateDef* td, const Entry* found, bool fwd) {
    if (!view_filter_ || in_runtime() || !cxx() || depth() != 0 || class_body_depth_ || name >= table_.size()) return found;
    const Entry* e = found && class_template_entry(*found) && found->ns == cur_ns_ && found->depth == 0 ? found : nullptr;
    for (const Entry& x : table_[name])
        if (!e && x.depth == 0 && !x.rt && !x.member && x.ns == cur_ns_ && class_template_entry(x)) {
            const auto* old = static_cast<const TemplateDef*>(x.p);
            if (old->is_alias == td->is_alias && old->params.size() == td->params.size()
                && (old->class_fwd || fwd
                    || tu_first_difference(old->pos, td->pos, td->is_alias) == SIZE_MAX))
                e = &x;
        }
    if (!e || e->rt) return found;
    tu_view_decls_[e->p].push_back({static_cast<u32>(tu_count_), read_of_line(toks_[td->pos].loc().line)});
    return e;
}

#endif
TemplateDef* Parser::var_template_spec(TemplateDef* td) {
    int ang = 0;
    for (usize k = pos_;; ++k) {
        Tok tk = toks_[k].kind;
        if (tk == Tok::LParen && (ang > 0 || (k > pos_ && toks_[k - 1].sym == S_decltype))) {
            k = closer(k);
            continue;
        }
        if (tk == Tok::Eof || tk == Tok::Semi || tk == Tok::LParen || tk == Tok::LBrace || tk == Tok::Assign)
            return nullptr;
        bool outer = ang == 0;
        ang = max(0, ang + angle_nesting(tk));
        if (!outer || tk != Tok::Ident || toks_[k + 1].kind != Tok::Lt) continue;
        auto named = [&](usize at) {
            const Entry* e = lookup(toks_[at].sym);
            if (usize q0 = at, qe = 0; at > pos_ + 1 && toks_[at - 1].kind == Tok::ColonColon) {
                while (q0 > pos_ + 1 && toks_[q0 - 1].kind == Tok::ColonColon && toks_[q0 - 2].kind == Tok::Ident)
                    q0 -= 2;
                if (q0 > pos_ && toks_[q0 - 1].kind == Tok::ColonColon) --q0;
                if (int q = qual_chain(q0 - pos_, &qe); q != -1 && qe == at - pos_) e = lookup_q(q, toks_[at].sym);
            }
            return e;
        };
        const Entry* e = named(k);
        TemplateDef* member = nullptr;
        bool qualified = k > pos_ + 1 && toks_[k - 1].kind == Tok::ColonColon && toks_[k - 2].kind == Tok::Ident;
        const Entry* qe = qualified && !(k > pos_ + 2 && toks_[k - 3].kind == Tok::ColonColon) ? named(k - 2) : nullptr;
        Type* c = qe && qe->kind == EntryKind::Type ? static_cast<Type*>(qe->p) : nullptr;
        usize q0 = k;
        while (qualified && !qe && q0 > pos_ + 1 && toks_[q0 - 1].kind == Tok::ColonColon
               && toks_[q0 - 2].kind == Tok::Ident)
            q0 -= 2;
        for (usize at = q0; at < k; at += 2) {
            const Entry* x = c ? nullptr : named(at);
            if (c && c->is_struct() && c->sd) complete_lazy(c);
            c = c ? (c->is_struct() && c->sd ? c->sd->nested_named(toks_[at].sym) : nullptr)
                  : x && x->kind == EntryKind::Type ? static_cast<Type*>(x->p) : nullptr;
            if (!c && !(x && x->kind == EntryKind::Namespace)) break;
        }
        if (c && c->is_struct() && c->sd)
            for (auto& [sym, nt] : c->sd->nested_templates)
                if (sym == toks_[k].sym) member = nt;
        bool ranges_q = k >= 2 && toks_[k - 1].kind == Tok::ColonColon && toks_[k - 2].kind == Tok::Ident
            && toks_[k - 2].sym == S_ranges;
        bool in_ranges = cur_ns_ && nss_[cur_ns_].sym == S_ranges;
        if ((!e || e->kind != EntryKind::Template) && (ranges_q || in_ranges)) {
            u32 mapped = interner().intern("__ranges_" + String(interner().name(toks_[k].sym)));
            if (pending(mapped)) declare_pending(mapped);
            e = lookup(mapped);
        }
        TemplateDef* primary = member ? member
            : e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr;
        if (!primary && td->params.empty() && k > 3 && toks_[k - 1].kind == Tok::ColonColon
            && (toks_[k - 2].kind == Tok::Gt || toks_[k - 2].kind == Tok::Shr))
            primary = member_var_template_of_instance(k);
        if (!primary || !primary->is_var) continue;
        usize j = k + 1;
        int d = 0;
        do {
            Tok kj = toks_[j].kind;
            d += angle_nesting(kj);
            if (kj == Tok::LParen) {
                j = skip_group(toks_, j);
                continue;
            }
            if (kj == Tok::Eof) return nullptr;
            ++j;
        } while (d > 0);
        while (toks_[j].kind == Tok::LBrack) j = skip_group(toks_, j);
        bool declares = cxx() && member && td->params.empty() && toks_[j].kind == Tok::Semi && !in_runtime();
        bool no_init = declares || (toks_[j].kind == Tok::Semi && !primary->owner);
        if (toks_[j].kind != Tok::Assign && toks_[j].kind != Tok::LBrace && toks_[j].kind != Tok::LParen && !no_init)
            return nullptr;
        td->is_var = true;
        td->name = primary->name;
        td->args_pos = k + 1;
        for (TemplateDef* p : primary->partials)
            if (member && p->params.empty() && td->params.empty() && (declares || !p->var_init) && same_args_tokens(p, td)) {
                if (declares) return pos_ = j + 1, primary;
                var_template_body(td, j);
                *p = *td;
                return primary;
            }
        if (declares) {
            while (is_ident(S_constexpr) || is_ident(S_inline) || is_ident(S_constinit)) next();
            td->pos = pos_;
            primary->partials.push_back(td);
            pos_ = j + 1;
            return primary;
        }
#if FTLC_CUDA
        TemplateDef* again = nullptr;
        if (tu_main_lines_)
            for (TemplateDef* p : primary->partials)
                if (p->pos < tu_start_ && same_head(p, td, 0) && same_args_tokens(p, td)) again = p;
        note_partial_view(again ? again : td, td->pos);
        if (!again) primary->partials.push_back(td);
#else
        if (!(tu_main_lines_ && any_of(primary->partials, [&](TemplateDef* p) {
                return p->pos < tu_start_ && p->params.size() == td->params.size() && same_args_tokens(p, td);
            })))
            primary->partials.push_back(td);
#endif
        var_template_body(td, j);
        if (no_init) td->var_init = j;
        return primary;
    }
}

void Parser::define_var_template_spec(TemplateDef* primary, const TemplateDef* spec) {
    if (in_runtime() || !spec->var_init) return;
    for (usize k = spec->pos; toks_[--k].kind != Tok::Gt;)
        if (toks_[k].kind == Tok::KwConstexpr) return;
    Override at(pos_, spec->args_pos);
    Override init(fn_, global_init_func());
    var_template_ref(primary, toks_[pos_ - 1].loc());
}

void Parser::note_tmpl_friends() {
    if (tmpl_friends_ || !is(Tok::LBrace) || in_runtime()) return;
    for (usize k = pos_ + 1, e = closer(pos_); k < e && !tmpl_friends_; ++k)
        tmpl_friends_ = toks_[k].kind == Tok::Ident && toks_[k].sym == S_friend;
}

bool Parser::member_var_partial(TemplateDef* td) {
    if (is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union) || is(Tok::KwUsing)) return false;
    for (usize k = pos_; toks_[k].kind != Tok::Eof && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Assign
                         && toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::LParen;
         ++k) {
        if (toks_[k].kind != Tok::Ident || toks_[k + 1].kind != Tok::Lt) continue;
        const Entry* e = lookup(toks_[k].sym);
        usize j = angle_end(k + 1);
        if (!e || e->kind != EntryKind::Template || !static_cast<TemplateDef*>(e->p)->is_class || !j
            || toks_[j].kind != Tok::ColonColon || toks_[j + 1].kind != Tok::Ident || toks_[j + 2].kind != Tok::Lt)
            return false;
        usize eq = angle_end(j + 2);
        if (!eq || (toks_[eq].kind != Tok::Assign && toks_[eq].kind != Tok::LBrace)) return false;
        td->is_var = true;
        td->name = toks_[j + 1].sym;
        td->args_pos = j + 2;
        var_template_body(td, eq);
        member_partial_of(static_cast<TemplateDef*>(e->p), td, k + 1);
        return true;
    }
    return false;
}

bool Parser::after_typename(usize k) {
    while (k > pos_ + 1 && toks_[k - 1].kind == Tok::ColonColon && toks_[k - 2].kind == Tok::Ident) k -= 2;
    return k > pos_ && toks_[k - 1].kind == Tok::KwTypename;
}

void Parser::template_decl(TemplateDef* pre) {
    SrcLoc loc = peek().loc();
    auto class_body_after = [&](usize j) {
        usize k = j + 2 + (toks_[j + 2].kind == Tok::Ident && (toks_[j + 2].sym == S_final));
        return toks_[k].kind == Tok::LBrace || (toks_[k].kind == Tok::Colon && toks_[k + 1].kind != Tok::Colon);
    };
    auto skip_class_def = [&](const TemplateDef* of) {
        skip_to_class_body(of);
        note_tmpl_friends();
        skip_braces();
        expect(Tok::Semi);
    };
    TemplateDef* td = pre ? pre : parse_template_header();
    if (td->pos == SIZE_MAX) {
        if (cxx() && !pre && is(Tok::KwTemplate) && peek(1).kind == Tok::Lt && peek(2).kind != Tok::Gt) {
            TemplateDef* inner = parse_template_header();
            inner->outer = td;
            template_decl(inner);
            return;
        }
        specialization();
        return;
    }
    if (cxx() && !pre && is(Tok::KwTemplate) && peek(1).kind == Tok::Lt && peek(2).kind != Tok::Gt) {
        TemplateDef* inner = parse_template_header();
        inner->outer = td;
        td = inner;
        while (is(Tok::KwTemplate) && peek(1).kind == Tok::Lt && peek(2).kind != Tok::Gt) {
            TemplateDef* inner2 = parse_template_header();
            inner2->outer = td;
            td = inner2;
        }
    }
    if (is_ident(S_concept)) {
        next();
        u32 csym = expect(Tok::Ident).sym;
        expect(Tok::Assign);
        ConceptDef* cd = arena().make<ConceptDef>();
        cd->td = td;
        td->name = csym;
        cd->expr_pos = pos_;
        cd->ns = cur_ns_;
        cd->unit = u32(tu_count_);
#if FTLC_CUDA
        const ConceptDef* before = nullptr;
#endif
        if (auto it = in_runtime() ? concept_defs_.end() : concept_defs_.find(csym); it != concept_defs_.end())
#if FTLC_CUDA
            for (const ConceptDef* c = it->second; c; c = c->other) {
                if (c->ns != cur_ns_ || c->expr_pos < user_start_ || c->expr_pos == cd->expr_pos) continue;
                if (c->unit == cd->unit)
#else
            for (const ConceptDef* c = it->second; c; c = c->other)
                if (c->ns == cur_ns_ && c->unit == cd->unit && c->expr_pos >= user_start_
                    && c->expr_pos != cd->expr_pos)
#endif
                    fatal(toks_[pos_ - 2].loc(), "redefinition of concept '{}'", String(interner().name(csym)));
#if FTLC_CUDA
                before = c;
            }
#endif
        if (!in_runtime() && tu_count_ == 0 && csym < table_.size())
            for (const Entry& e : table_[csym])
                if (e.depth == 0 && !e.rt && !e.member && e.ns == cur_ns_)
                    fatal(toks_[pos_ - 2].loc(), "redefinition of '{}' as a different kind of entity: a concept",
                          interner().name(csym));
        add_concept(csym, cd);
        int d = 0;
        bool braces = false;
        while (!(d == 0 && is(Tok::Semi))) {
            if (usize e = d == 0 && is(Tok::Lt) ? targs_end(pos_) : 0) {
                pos_ = e;
                continue;
            }
            braces |= is(Tok::LBrace);
            if (d == 0 && !braces && is(Tok::Question))
                fatal(peek().loc(), "a conditional expression in a concept needs parentheses");
            d += nesting(peek().kind);
            next();
        }
        cd->expr_end = pos_;
#if FTLC_CUDA
        if (before && before->expr_end - before->expr_pos == cd->expr_end - cd->expr_pos
            && tu_first_difference(before->expr_pos, cd->expr_pos, true) == SIZE_MAX)
            cd->expr_pos = before->expr_pos, cd->expr_end = before->expr_end;
#endif
        next();
        return;
    }
    usize guide_at = pos_;
    bool expl_guide = is_ident(S_explicit) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::LParen;
    if (expl_guide) next();
    else if (is_ident(S_explicit) && peek(1).kind == Tok::LParen)
        pos_ = skip_group(toks_, pos_ + 1);
    if (is(Tok::Ident) && peek(1).kind == Tok::LParen) {
        const Entry* e = lookup(peek().sym);
        usize k = skip_group(toks_, pos_ + 1);
        if (e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class
            && toks_[k].kind == Tok::Arrow) {
            td->name = peek().sym;
            td->is_ctor = true;
            td->pos = pos_;
            td->guide_ret = k + 1;
            td->always_explicit = expl_guide;
            add_guide(static_cast<TemplateDef*>(e->p), td);
            for (pos_ = k + 1; !is(Tok::Semi) && !is(Tok::Eof);) {
                if (is_ident(S_requires) && !td->trailing_req_pos) td->trailing_req_pos = pos_ + 1;
                pos_ = skip_group(toks_, pos_);
            }
            next();
            return;
        }
    }
    pos_ = guide_at;
    if (is(Tok::KwUsing) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Assign) {
        td->is_class = true;
        td->is_alias = true;
        td->name = peek(1).sym;
        pos_ += 3;
        td->pos = pos_;
        while (!is(Tok::Semi)) {
            if (is(Tok::Eof)) fatal(loc, "unterminated alias template");
            if (is(Tok::LBrace)) skip_braces();
            else next();
        }
#if FTLC_CUDA
        const Entry* prev = lookup(td->name);
        const bool of_scope = prev && prev->kind == EntryKind::Template && prev->depth == depth()
            && prev->ns == cur_ns_;
        const auto* old = of_scope ? static_cast<const TemplateDef*>(prev->p) : nullptr;
        const bool again = old && old->is_alias && old->params.size() == td->params.size()
            && (!view_filter_ || in_runtime() || old->pos >= tu_start_);
        if (!again && !earlier_unit_template(td, toks_[td->pos].loc()))
#else
        const Entry* prev = earlier_class_template(td->name, td, lookup(td->name));
        bool again = prev && prev->kind == EntryKind::Template && prev->depth == depth() && prev->ns == cur_ns_
            && static_cast<TemplateDef*>(prev->p)->is_alias
            && static_cast<TemplateDef*>(prev->p)->params.size() == td->params.size();
        if (!again && !earlier_unit_template(td))
#endif
            declare(td->name, EntryKind::Template, td, 0, loc);
#if FTLC_CUDA
        next();
#else
        next();
#endif
        return;
    }
    if (td->outer && member_var_partial(td)) return;
    if (td->outer && (is(Tok::KwClass) || is(Tok::KwStruct)) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Lt)
        if (const Entry* e = lookup(peek(1).sym); e && e->kind == EntryKind::Template
                                                 && static_cast<TemplateDef*>(e->p)->is_class) {
            usize j = pos_ + 2, lt = j;
            for (int d = 0; toks_[j].kind != Tok::Eof;) {
                Tok tk = toks_[j++].kind;
                d += tk == Tok::Lt ? 1 : tk == Tok::Gt ? -1 : tk == Tok::Shr ? -2 : 0;
                if (d <= 0) break;
            }
            if (toks_[j].kind == Tok::ColonColon && toks_[j + 1].kind == Tok::Ident && toks_[j + 2].kind == Tok::Lt) {
                td->is_class = true;
                td->name = toks_[j + 1].sym;
                pos_ = j + 2;
                td->args_pos = pos_;
#if FTLC_CUDA
                skip_angles(td);
#else
                skip_angles();
#endif
                td->body_pos = pos_;
                skip_class_def(td);
                member_partial_of(static_cast<TemplateDef*>(e->p), td, lt);
                return;
            }
            if (toks_[j].kind == Tok::ColonColon && toks_[j + 1].kind == Tok::Ident && class_body_after(j)) {
                TemplateDef* primary = static_cast<TemplateDef*>(e->p);
                td->is_class = true;
                td->name = toks_[j + 1].sym;
                td->args_pos = pos_ + 2;
                td->pos = j;
                if (td->outer->params.empty()) {
                    pos_ += 2;
                    Type* inst = instantiate_class(primary, template_args(primary, parse_template_arg_list(primary)));
                    complete_lazy(inst);
                    if (inst->is_struct())
                        for (auto& [sym, m] : inst->sd->nested_templates)
                            if (sym == td->name && m->is_class && !m->is_alias && m->params.size() == td->params.size()) {
                                m->pos = td->pos, m->params = td->params, m->class_fwd = false;
                                m->class_inst.clear();
                                for (InstHit& h : inst_hits_) h.td = h.td == m ? nullptr : h.td;
                            }
                    pos_ = j + 2;
                    skip_class_def(td);
                    return;
                }
                pos_ = j + 2;
                skip_class_def(td);
                primary->nested_defs.push_back(td);
                for (Type* inst : instances_so_far(primary))
                    if (inst && inst->is_struct() && inst->sd->tmpl == primary && inst->sd->complete)
                        define_member_class_template(inst, td);
                return;
            }
        }
    usize qe = 1;
    int qn = qual_none;
    if (!td->outer && (is(Tok::KwClass) || is(Tok::KwStruct)) && peek(1).kind == Tok::Ident
        && peek(2).kind == Tok::ColonColon && (qn = qual_chain(1, &qe), peek(qe).kind == Tok::Ident)
        && peek(qe + 1).kind == Tok::ColonColon && peek(qe + 2).kind == Tok::Ident)
        if (const Entry* e = qn == qual_none ? lookup(peek(qe).sym) : lookup_q(qn, peek(qe).sym);
            e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_struct()) {
            usize j = pos_ + qe + 1;
            if (class_body_after(j)) {
                Type* cls = static_cast<Type*>(e->p);
                td->is_class = true;
                td->name = toks_[j + 1].sym;
                td->pos = j;
#if FTLC_CUDA
                bool found = false, again = false;
#else
                bool found = false, again = false, same = false;
#endif
                for (auto& [sym, m] : cls->sd->nested_templates)
                    if (sym == td->name && m->is_class) {
#if FTLC_CUDA
                        found |= m->class_fwd || m->def;
                        again |= !m->class_fwd && m->def
                            && (m->def->pos >= tu_start_ || tu_first_difference(m->def->pos, j) != SIZE_MAX);
#else
                        found |= m->class_fwd;
                        bool differs = !m->class_fwd && m->def && tu_first_difference(m->def->pos, j) != SIZE_MAX;
                        again |= differs;
                        same |= !m->class_fwd && m->def && !differs && m->def->pos < tu_start_;
#endif
                    }
                if (again)
                    error(toks_[j + 1].loc(), "redefinition of '{}'", interner().name(td->name));
#if FTLC_CUDA
                if (found) {
#else
                if (found || again || same) {
#endif
                    pos_ = j + 2;
                    skip_class_def(td);
                    define_member_class_template(cls, td);
                    return;
                }
            }
        }
    if (!td->outer && is(Tok::KwEnum) && member_enum_def(td)) return;
    skip_class_qualifier();
    if ((is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union)) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Lt
        && !td->outer)
        if (const Entry* e = class_qual_tmpl_ ? nullptr
#if FTLC_CUDA
                                                 : lookup_q(class_qual_ns_, peek(1).sym);
#else
                : class_qual_ns_ >= 0         ? lookup_in(u32(class_qual_ns_), peek(1).sym)
                                              : lookup(peek(1).sym);
#endif
            class_qual_tmpl_ || (e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class)) {
            usize j = angle_end(pos_ + 2);
            if (j && toks_[j].kind == Tok::ColonColon && toks_[j + 1].kind == Tok::Ident
                && toks_[j + 2].kind == Tok::ColonColon && toks_[j + 3].kind == Tok::Ident && class_body_after(j + 2))
                j += 2;
            if (j && toks_[j].kind == Tok::ColonColon && toks_[j + 1].kind == Tok::Ident && class_body_after(j)) {
                TemplateDef* primary = class_qual_tmpl_ ? class_qual_tmpl_ : static_cast<TemplateDef*>(e->p);
                td->is_class = true;
                td->name = toks_[j + 1].sym;
                td->args_pos = pos_ + 2;
                td->body_pos = j + 2;
                if (class_qual_ns_ >= 0) td->ns = u32(class_qual_ns_);
                pos_ = j + 2;
                skip_class_def(td);
                primary->nested_defs.push_back(td);
                for (auto& [key, inst] : primary->class_inst)
                    if (inst && inst->is_struct() && inst->sd->tmpl == primary && inst->sd->complete
                        && inst->sd->primary_args.empty() && primary_args_written(td))
                        for (auto& [sym, t] : nested_def_owner(inst, td)->sd->nested)
                            if (sym == td->name && t->is_struct() && t->sd && !t->sd->complete && !t->sd->lazy) {
                                t->sd->lazy = true;
                                nested_pending_[t] = {inst, td};
                            }
                return;
            }
        }
    if ((is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union)) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Lt
        && !elaborated_template_id(pos_)) {
        bool std_scope = class_qual_ns_ == -2 || (class_qual_ns_ == -1 && in_user_std_ && !cur_ns_ && !in_runtime());
#if FTLC_CUDA
        const Entry* e = lookup_q(class_qual_ns_, peek(1).sym);
#else
        const Entry* e = class_qual_ns_ >= 0 ? lookup_in(u32(class_qual_ns_), peek(1).sym) : nullptr;
#endif
        if (!e && !class_qual_tmpl_) e = lookup(peek(1).sym);
        if (std_scope && !class_qual_tmpl_ && e && !e->rt && !e->in_std) e = lookup_q(-2, peek(1).sym);
        if (!class_qual_tmpl_ && (!e || e->kind != EntryKind::Template || !static_cast<TemplateDef*>(e->p)->is_class))
            fatal(peek(1).loc(), "'{}' is not a class template", String(interner().name(peek(1).sym)));
        TemplateDef* primary = class_qual_tmpl_ ? class_qual_tmpl_ : static_cast<TemplateDef*>(e->p);
        if (primary->runtime && !in_runtime()) note_program_spec(primary, nullptr, pos_ + 2);
        td->is_class = true;
        td->name = primary->name;
        pos_ += 2;
        td->args_pos = pos_;
        for (int d = 0;;) {
            do {
                if (!is(Tok::Lt) || d == 0 || !lt_compares(pos_, td)) d += angle_nesting(peek().kind);
                if (is(Tok::LParen)) skip_parens(), --pos_;
                next();
            } while (d > 0);
            if (!is(Tok::ColonColon) || peek(1).kind != Tok::Ident || peek(2).kind != Tok::Lt || !primary->is_class)
                break;
            usize j = pos_;
            pos_ = td->args_pos;
            Type* inst = instantiate_class(primary, template_args(primary, parse_template_arg_list(primary)));
            complete_lazy(inst);
            TemplateDef* m = nullptr;
            if (inst->is_struct())
                for (auto& [sym, nt] : inst->sd->nested_templates)
                    if (sym == toks_[j + 1].sym && nt->is_class) m = nt;
            pos_ = m ? j + 2 : j;
            if (!m) break;
            primary = m, td->name = m->name, td->args_pos = pos_;
        }
        auto named_in = [&](usize k, usize end, u32 sym) {
            for (; k < end; ++k)
                if (toks_[k].kind == Tok::Ident && toks_[k].sym == sym) return k;
            return SIZE_MAX;
        };
        auto param_end = [&](usize k) {
            for (int d = 0; k < td->args_pos; ++k) {
                Tok t = toks_[k].kind;
                if (d == 0 && (t == Tok::Comma || t == Tok::Gt || t == Tok::Shr)) break;
                d += t == Tok::LParen || t == Tok::LBrack || t == Tok::Lt ? 1 : t == Tok::RParen || t == Tok::RBrack || t == Tok::Gt ? -1 : 0;
            }
            return k;
        };
        u64 named = 0;
        for (bool grew = td->params.size() <= 64; grew;) {
            grew = false;
            for (usize i = 0; i < td->params.size(); ++i) {
                bool n = !(named >> i & 1) && named_in(td->args_pos, pos_, td->params[i].sym) != SIZE_MAX;
                for (usize j = 0; j < td->params.size() && !(named >> i & 1) && !n; ++j)
                    if (const TParamDef& q = td->params[j]; (named >> j & 1) && q.type_pos)
                        n = named_in(q.type_pos, param_end(q.type_pos), td->params[i].sym) != SIZE_MAX;
                if (n) named |= u64{1} << i, grew = true;
            }
        }
        for (usize i = 0; i < td->params.size() && td->params.size() <= 64; ++i)
            if (!(named >> i & 1))
                fatal(toks_[td->args_pos - 1].loc(), "template parameters not deducible in partial specialization: '{}'",
                      String(interner().name(td->params[i].sym)));
#if FTLC_CUDA
        TemplateDef* other = nullptr;
#endif
        if (tu_main_lines_)
            for (TemplateDef* p : primary->partials)
#if FTLC_CUDA
                if (p->pos < tu_start_ && same_head(p, td, 0) && same_args_tokens(p, td)
#else
                if (p->pos < tu_start_ && p->params.size() == td->params.size() && same_args_tokens(p, td)
#endif
                    && (p->body_pos || is(Tok::Semi))) {
#if FTLC_CUDA
                    auto another_version = [&] {
                        if (tu_first_difference(p->body_pos, pos_) != SIZE_MAX)
                            return !other_text_of_template(primary, p, pos_);
                        return specialization_differs(p->args_pos, td->args_pos, pos_, td->name);
                    };
                    if ((is(Tok::LBrace) || is(Tok::Colon)) && another_version() && view_filter_ && fn_hidden(p)) {
                        other = p;
                        continue;
                    }
                    note_partial_view(p, td->pos);
                    if (accept(Tok::Semi)) return;
                    use_partial(primary, p);
                    skip_class_def(td);
#else
                    if (!accept(Tok::Semi)) skip_class_def(td);
#endif
                    return;
                }
        TemplateDef** declared = nullptr;
        bool defined = false, semi = is(Tok::Semi);
        for (TemplateDef*& p : primary->partials)
#if FTLC_CUDA
            if ((!p->body_pos || semi) && same_head(p, td, 0)
#else
            if (p->params.size() == td->params.size() && (!p->body_pos || semi)
#endif
                && (same_args_tokens(p, td) || (!p->body_pos && same_args_types(primary, p, td)))) {
                if (p->body_pos) defined = true;
                else declared = &p;
            }
#if FTLC_CUDA
        note_partial_view(td, td->pos);
#endif
        if (accept(Tok::Semi)) {
            if (!declared && !defined) primary->partials.push_back(td);
            return;
        }
        td->body_pos = pos_;
        skip_class_def(td);
#if FTLC_CUDA
        if (other) td->file_own = true, use_partial(primary, td);
#endif
        if (declared) *declared = td;
        else primary->partials.push_back(td);
        if (!primary->pending.empty()) {
            ThinVec<Type*> still;
            for (Type* st : std::move(primary->pending)) {
                Vec<TArg> a;
                for (const auto& [sym, x] : st->sd->bindings) a.push_back(x);
                auto saved = std::move(st->sd->bindings);
                st->sd->bindings.clear();
                if (!instantiate_partial(primary, a, targ_key(a), st)) {
                    st->sd->bindings = std::move(saved);
                    still.push_back(st);
                }
            }
            primary->pending = std::move(still);
        }
        return;
    }
    if ((is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union)) && peek(1).kind == Tok::Ident
        && (peek(2).kind == Tok::LBrace || peek(2).kind == Tok::Colon || peek(2).kind == Tok::Semi
            || (is_ident(S_final, 2) && (peek(3).kind == Tok::LBrace || peek(3).kind == Tok::Colon)))) {
        td->is_class = true;
        td->name = peek(1).sym;
        bool fwd = peek(2).kind == Tok::Semi;
        usize name_at = pos_ + 1;
        if (class_qual_ns_ >= 0) td->pos = pos_;
        pos_ += 2;
        skip_to_class_body(td);
        note_tmpl_friends();
        if (is(Tok::LBrace)) skip_braces();
        expect(Tok::Semi);
        if (class_qual_ns_ >= 0) td->ns = u32(class_qual_ns_);
#if !FTLC_CUDA
        const Entry* e = class_qual_ns_ >= 0 ? lookup_in(td->ns, td->name)
                                             : earlier_class_template(td->name, td, lookup(td->name), fwd);
#endif
#if FTLC_CUDA
        const Entry* e = class_qual_ns_ >= 0 ? lookup_in(td->ns, td->name) : lookup(td->name);
#endif
        if (e && !e->rt && !e->in_std && (class_qual_ns_ == -2 || (class_qual_ns_ == -1 && in_user_std_ && !cur_ns_ && !in_runtime())))
            e = lookup_q(-2, td->name);
#if FTLC_CUDA
#else
        if (e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class
            && static_cast<TemplateDef*>(e->p)->ns == td->ns
            && (static_cast<TemplateDef*>(e->p)->runtime == td->runtime
                || (fwd && in_user_std_ && !static_cast<TemplateDef*>(e->p)->class_fwd))) {
            TemplateDef* old = static_cast<TemplateDef*>(e->p);
#endif
#if FTLC_CUDA
        const bool named = view_filter_ && depth() == 0 && class_body_depth_ == 0 && !in_runtime();
        if (named) {
            note_fn_place(td->name, loc);
            e = other_files_class_template(td, entry_of_scope(td->name, td->ns, e));
        }
        bool versions = false;
        if (!e || e->kind != EntryKind::Template || e->rt || e->ns != td->ns)
            if (TemplateDef* old = earlier_file_class_template(td, fwd, versions)) {
                declare(td->name, EntryKind::Template, old, 0, loc);
                e = lookup_in(td->ns, td->name);
            }
        TemplateDef* own = nullptr;
        auto means_other = [&](const TemplateDef* old) {
            if (fwd || old->class_fwd || in_runtime() || old->pos >= tu_start_) return false;
            auto it = tu_forwards_.find(old);
            const bool declared = it != tu_forwards_.end() && it->second->pos >= tu_start_;
            const bool free = !declared || !used_between(td->name, it->second->pos, td->pos);
            if (declared && free) own = it->second;
            if (tu_first_difference(old->pos, td->pos) == SIZE_MAX)
                return tu_means_other(old->pos, td->pos, td->name, 0, free);
            return free && device_code_differs(old->pos, td->pos, td->name);
        };
        td->file_own = header_unnamed(loc);
        TemplateDef* old = e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr;
        if (old && (!old->is_class || old->ns != td->ns)) old = nullptr;
        if (old && old->pos < tu_start_) {
            td->file_own = td->file_own || means_other(old);
            if (td->file_own) old = nullptr;
        }
        const bool redeclares_std = old && fwd && in_user_std_ && (!old->class_fwd || !old->partials.empty());
        if (old && (old->runtime == td->runtime || redeclares_std)) {
            if (named) note_name(td->name, td->ns, old, 0, loc);
#endif
            if (!fwd && !old->class_fwd && old->pos != td->pos
                && (old->pos >= tu_start_ || (td->runtime && tu_first_difference(old->pos, td->pos) != SIZE_MAX))) {
                usize was = toks_[old->pos + 1].sym == td->name ? old->pos + 1 : old->pos;
                diag_secondary(toks_[was].loc(), 0, "previous definition here");
                error(toks_[name_at].loc(), "redefinition of '{}'", interner().name(td->name));
                return;
            }
#if FTLC_CUDA
            if (fwd) {
                if (old->pos < tu_start_ && !old->class_fwd) {
                    TemplateDef*& declared = tu_forwards_[old];
                    if (!declared || declared->pos < tu_start_) declared = td;
                }
                return inherit_template_defaults(old->params, td->params);
            }
            if (!old->class_fwd && tu_main_lines_ && !td->runtime
                && tu_first_difference(old->pos, td->pos) != SIZE_MAX
                && other_text_of_template(old, nullptr, td->pos + 2))
                return;
            define_forward_template(old, td->params, td->pos);
            return;
        }
        if (own && td->file_own && named) {
            erase_if(name_places_[{td->name, td->ns, e->p, 0}],
                     [&](Pair<u32, u32> at) { return at.first == reading_unit(); });
            own->file_own = own->class_fwd = true;
            declare(td->name, EntryKind::Template, own, 0, loc);
            define_forward_template(own, td->params, td->pos);
#else
            if (fwd) inherit_template_defaults(old->params, td->params);
            if (!fwd) define_forward_template(old, td->params, td->pos);
#endif
            return;
        }
        td->class_fwd = fwd;
#if FTLC_CUDA
        td->file_own |= versions;
#endif
        declare(td->name, EntryKind::Template, td, 0, loc);
        return;
    }
    if (var_template_spec(td)) return;
    if (member_var_template_def(td)) return;
    if (usize start = pos_; var_template_decl(td)) {
        if (lx_.sections && !in_runtime() && attrs_in(td->pos, SIZE_MAX).section)
            fatal(loc, "a section attribute on a variable template is not supported by FTLC yet");
        if (TemplateDef* old = extern_var_template(td)) {
            old->pos = td->pos, old->var_init = td->var_init, old->params = td->params;
            return;
        }
#if FTLC_CUDA
        if (!earlier_unit_template(td, loc)) {
#else
        if (!earlier_unit_template(td)) {
#endif
            declare(td->name, EntryKind::Template, td, 0, loc);
            if (tu_main_lines_ && !in_runtime() && !main_line(loc.line)
                && std::any_of(toks_.begin() + start, toks_.begin() + td->var_init, [](const Token& t) { return t.kind == Tok::KwStatic; }))
                tu_local_.push_back({td->name, td});
        }
        return;
    }
    usize invented = pre ? 0 : append_abbreviated(td);
    usize k = pos_;
    u32 name = 0;
    TemplateDef* owner = nullptr;
    usize owner_at = 0, owner_end = 0;
    int angles = 0;
    Vec<int> paren_angles;
    auto skip_member_def = [&] {
        for (bool arrow = false; !is(Tok::LBrace) && !is(Tok::Semi) && !is(Tok::Colon) && !is(Tok::Eof);) {
            if (is(Tok::LParen)) skip_parens();
            else if (is_ident(S_requires)) skip_requires_clause();
            else if (arrow && is(Tok::Lt) && toks_[pos_ - 1].kind == Tok::Ident)
                skip_angles(td);
            else arrow |= is(Tok::Arrow), next();
        }
        if (is(Tok::LBrace) || is(Tok::Colon)) skip_method_body();
        else next();
    };
    auto plain_member_def = [&] {
        if (owner || k < pos_ + 2 || toks_[k - 1].kind != Tok::ColonColon || toks_[k - 2].kind != Tok::Ident) return false;
        Type* cls = qualified_class_before(k - 2);
        if (!cls || !cls->is_struct() || cls->sd->tmpl) return false;
        TemplateDef* pick = nullptr;
        auto again = [&](const TemplateDef* m) {
            return tu_main_lines_ && m->def->pos < tu_start_ && tu_first_difference(m->def->pos, td->pos) == SIZE_MAX;
        };
        int best = -1;
        for (TemplateDef* m : cls->sd->member_templates)
            if (m->name == name && m->fwd_decl && (!m->def || again(m)) && m->params.size() == td->params.size()
                && fn_params_at(m->pos, name) == fn_params_at(pos_, name)) {
                usize ml = decl_lparen(m->pos, name), dl = decl_lparen(pos_, name);
                bool obj = cv_after_params(m->pos, name) == cv_after_params(pos_, name)
                    && ml && dl && ref_qual_at(ml) == ref_qual_at(dl);
                int score = obj * 8 + same_head(m, td, name) * 2 + same_param_tokens(pos_, m->pos, name, td, m);
                if (score > best) pick = m, best = score;
                if (score == 13) break;
            }
        if (!pick) return false;
        if (!pick->def) pick->def = td;
        skip_member_def();
        return true;
    };
#if FTLC_CUDA
    auto spec_member_def = [&](usize k) {
        if (owner && owner_end + 1 == k && !td->outer) {
            bool dep = false;
            for (usize q = owner_at + 2; q < owner_end && !dep; ++q)
                if (toks_[q].kind == Tok::Ident)
                    dep = std::ranges::any_of(td->params, [&](auto& p) { return p.sym == toks_[q].sym; });
            if (!dep) {
                usize sv = pos_;
                pos_ = owner_at + 1;
                Vec<TArg> oa = template_args(owner, parse_template_arg_list(owner));
                pos_ = sv;
                auto it = owner->class_inst.find(targ_key_view(oa));
                TemplateDef* pick = nullptr;
                int best = -1;
                if (it != owner->class_inst.end() && it->second && it->second->is_struct()
                    && it->second->sd->spec_of == owner)
                    for (TemplateDef* m : it->second->sd->member_templates)
                        if ((m->name == name || (name == owner->name && m->name == it->second->sd->name))
                            && m->fwd_decl && !m->def && m->params.size() == td->params.size()) {
                            int score = (cv_after_params(m->pos, name) == cv_after_params(td->pos, name) ? 4 : 0)
                                + same_head(m, td, name);
                            if (score > best) pick = m, best = score;
                        }
                if (pick) {
                    pick->def = td;
                    skip_member_def();
                    return true;
                }
            }
        }
        return false;
    };
#endif
    auto parenthesized_member = [&](usize p) {
        while (toks_[p + 1].kind == Tok::Ident && toks_[p + 2].kind == Tok::ColonColon) p += 2;
        return toks_[p].kind == Tok::ColonColon && toks_[p + 1].kind == Tok::Ident && toks_[p + 2].kind == Tok::RParen
            && toks_[p + 3].kind == Tok::LParen;
    };
    auto qualified_in_parens = [&](usize n) {
        usize j = n - 1;
        while (toks_[j].kind == Tok::ColonColon && j >= 2 && toks_[j - 1].kind == Tok::Ident) j -= 2;
        return j + 1 < n && toks_[j].kind == Tok::LParen;
    };
    for (;; ++k) {
        if (toks_[k].kind == Tok::LBrace && angles > 0)
            k = closer(k);
        if (toks_[k].kind == Tok::LParen && angles > 0) {
            k = closer(k);
            continue;
        }
        if (toks_[k + 1].kind == Tok::LParen && toks_[k].kind == Tok::Ident
            && (toks_[k].sym == S_alignas || toks_[k].sym == S__Alignas)) {
            k = closer(k + 1);
            continue;
        }
        const Token& t = toks_[k];
        if (t.kind == Tok::KwStatic) td->is_static = true;
        bool less = t.kind == Tok::Lt && k > pos_ && (angles > 0 || toks_[k - 1].kind == Tok::Ident)
            && lt_compares(k, td);
        if (!less && t.kind == Tok::Lt && !paren_angles.empty() && k > pos_ && toks_[k - 1].kind == Tok::Ident) {
            const Entry* e = lookup(toks_[k - 1].sym);
            less = e && e->kind != EntryKind::Template
                && !(e->kind == EntryKind::Type && static_cast<Type*>(e->p)->kind == TypeKind::TParam
                     && static_cast<Type*>(e->p)->tmpl);
        }
        if (t.kind == Tok::LParen) paren_angles.push_back(angles);
        else if (t.kind == Tok::RParen && !paren_angles.empty()) angles = paren_angles.back(), paren_angles.pop_back();
        else if (t.kind == Tok::Lt && !less) ++angles;
        else if (t.kind == Tok::Gt && angles > (paren_angles.empty() ? 0 : paren_angles.back())) --angles;
        else if (t.kind == Tok::Shr) angles = max(paren_angles.empty() ? 0 : paren_angles.back(), angles - 2);
        if (t.kind == Tok::Eof || t.kind == Tok::Semi || t.kind == Tok::LBrace)
            fatal(loc, "cannot parse template declaration");
        if (t.kind == Tok::Ident && toks_[k + 1].kind == Tok::LParen && t.sym == S_decltype) {
            k = closer(k + 1);
            continue;
        }
        if (t.kind == Tok::Ident && t.sym == S_operator) {
            const Token& o = toks_[k + 1];
            StringView on = o.kind == Tok::Ident ? interner().name(o.sym) : "";
            if (o.kind == Tok::StrLit && toks_[k + 2].kind == Tok::Ident) {
                name = operator_name_at(k);
                break;
            }
#if FTLC_CUDA
            if ((o.kind == Tok::Ident && on != "new" && on != "delete" && on != "co_await") || o.kind == Tok::ColonColon
#else
            if ((o.kind == Tok::Ident && on != "new" && on != "delete" && on != "co_await")
#endif
                || (owner &&
                    (is_type_start(k + 1 - pos_) || o.kind == Tok::KwBool))) {
                name = interner().intern("operator ");
                break;
            }
            name = operator_name_at(k);
#if FTLC_CUDA
            if (spec_member_def(k)) return;
#endif
            if (plain_member_def()) return;
            break;
        }
        if (t.kind == Tok::Ident && toks_[k + 1].kind == Tok::Lt && !owner && !after_typename(k) && angles == 0) {
            const Entry* e = lookup(t.sym);
            if (usize q0 = k; (!e || e->kind != EntryKind::Template) && q0 >= pos_ + 2 && toks_[q0 - 1].kind == Tok::ColonColon) {
                while (q0 >= pos_ + 2 && toks_[q0 - 1].kind == Tok::ColonColon && toks_[q0 - 2].kind == Tok::Ident) q0 -= 2;
                if (q0 >= pos_ + 1 && toks_[q0 - 1].kind == Tok::ColonColon) --q0;
                usize qe = 0;
                int q = qual_chain(q0 - pos_, &qe);
                if (q >= 0 && pos_ + qe == k) e = lookup_q(q, t.sym);
            }
            TemplateDef* ct = e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr;
            if ((!ct || !ct->is_class) && k >= pos_ + 2 && toks_[k - 1].kind == Tok::ColonColon && toks_[k - 2].kind == Tok::Ident)
                if (Type* cls = qualified_class_before(k - 2); cls && cls->is_struct() && cls->has_own_nested())
                    for (auto& [sym, m] : cls->sd->nested_templates)
                        if (sym == t.sym) ct = m;
            if (ct && ct->is_class) {
                usize j = k + 2;
                int depth = 1;
                while (depth > 0 && toks_[j].kind != Tok::Eof) {
                    depth += angle_nesting(toks_[j].kind);
                    ++j;
                }
                if (toks_[j].kind == Tok::ColonColon)
                    owner = ct, owner_at = k, owner_end = j;
            }
        }
        if (owner && owner_end + 1 == k && t.kind == Tok::Ident && toks_[k + 1].kind == Tok::LParen) {
            usize j = closer(k + 1);
            if (toks_[j].kind == Tok::RParen && toks_[j + 1].kind == Tok::Semi) {
                name = t.sym;
                td->static_data = true;
                break;
            }
        }
#if FTLC_CUDA
        if (t.kind == Tok::Ident && t.sym != S_operator && toks_[k + 1].kind == Tok::LParen && angles == 0
            && toks_[skip_group(toks_, k + 1)].kind == Tok::LParen)
#else
        if (t.kind == Tok::Ident && toks_[k + 1].kind == Tok::LParen && toks_[k + 2].kind == Tok::Ident
            && toks_[k + 3].kind == Tok::RParen && toks_[k + 4].kind == Tok::LParen && angles == 0)
#endif
            continue;
        if (t.kind == Tok::Ident && toks_[k + 1].kind == Tok::LParen && angles == 0 && parenthesized_member(k + 1)) continue;
        if (t.kind == Tok::Ident && toks_[k + 1].kind == Tok::LParen && angles == 0
            && (toks_[k + 2].kind == Tok::Star
                || ((toks_[k + 2].kind == Tok::Amp || toks_[k + 2].kind == Tok::AmpAmp)
                    && toks_[k + 3].kind == Tok::Ident && toks_[k + 4].kind == Tok::LParen)
                || (toks_[k + 2].kind == Tok::Ident && toks_[k + 3].kind == Tok::ColonColon && toks_[k + 4].kind == Tok::Star)))
#if FTLC_CUDA
#endif
            continue;
#if FTLC_CUDA
        auto name_in_parens = [&] {
            if (toks_[k + 1].kind != Tok::RParen || toks_[k + 2].kind != Tok::LParen || k <= pos_ + 1) return false;
            const usize name_start = owner && owner_end + 1 == k ? owner_at : k;
            return toks_[name_start - 1].kind == Tok::LParen || qualified_in_parens(k);
        };
        if (t.kind == Tok::Ident && angles == 0 && (toks_[k + 1].kind == Tok::LParen || name_in_parens())) {
#else
        if (t.kind == Tok::Ident && (toks_[k + 1].kind == Tok::LParen
                                     || (toks_[k + 1].kind == Tok::RParen
                                         && (toks_[k - 1].kind == Tok::LParen || qualified_in_parens(k))
                                         && toks_[k + 2].kind == Tok::LParen && k > pos_ + 1))
            && angles == 0) {
#endif
            name = t.sym;
            if (Tok pk = toks_[k - 1].kind; owner && k > owner_end + 1
                && (pk == Tok::Ident || pk == Tok::Star || pk == Tok::Amp || pk == Tok::AmpAmp || pk == Tok::KwConst))
                owner = nullptr;
#if FTLC_CUDA
#else
            if (owner && owner_end + 1 == k && !td->outer) {
                bool dep = false;
                for (usize q = owner_at + 2; q < owner_end && !dep; ++q)
                    if (toks_[q].kind == Tok::Ident)
                        dep = any_of(td->params, [&](auto& p) { return p.sym == toks_[q].sym; });
                if (!dep) {
                    usize sv = pos_;
                    pos_ = owner_at + 1;
                    Vec<TArg> oa = template_args(owner, parse_template_arg_list(owner));
                    pos_ = sv;
                    auto it = owner->class_inst.find(targ_key_view(oa));
                    TemplateDef* pick = nullptr;
                    int best = -1;
                    if (it != owner->class_inst.end() && it->second && it->second->is_struct()
                        && it->second->sd->spec_of == owner)
                        for (TemplateDef* m : it->second->sd->member_templates)
#endif
#if FTLC_CUDA
            if (spec_member_def(k)) return;
#else
                            if ((m->name == name || (name == owner->name && m->name == it->second->sd->name))
                                && m->fwd_decl && !m->def && m->params.size() == td->params.size()) {
                                int score = (cv_after_params(m->pos, name) == cv_after_params(td->pos, name) ? 4 : 0)
                                    + same_head(m, td, name);
                                if (score > best) pick = m, best = score;
                            }
                    if (pick) {
                        pick->def = td;
                        skip_member_def();
                        return;
                    }
                }
            }
#endif
            if (plain_member_def()) return;
            break;
        }
        if (owner && k > owner_end && t.kind == Tok::Ident
            && (toks_[k + 1].kind == Tok::Assign || toks_[k + 1].kind == Tok::Semi || toks_[k + 1].kind == Tok::LBrace
                || toks_[k + 1].kind == Tok::LBrack || (toks_[k + 1].kind == Tok::RParen && owner_end + 1 == k))) {
            name = t.sym;
            td->static_data = true;
            break;
        }
    }
    auto conv_class = [&]() -> Type* {
        if (!owner) {
            Type* cls = toks_[k - 2].kind == Tok::Ident ? qualified_class_before(k - 2) : nullptr;
            return cls && cls->is_struct() && !cls->sd->tmpl ? cls : nullptr;
        }
        if (owner_end + 1 != k || td->outer) return nullptr;
        for (usize q = owner_at + 2; q < owner_end; ++q)
            if (toks_[q].kind == Tok::Ident && any_of(td->params, [&](auto& p) { return p.sym == toks_[q].sym; }))
                return nullptr;
        usize sv = pos_;
        pos_ = owner_at + 1;
        Vec<TArg> oa = template_args(owner, parse_template_arg_list(owner));
        pos_ = sv;
        auto it = owner->class_inst.find(targ_key_view(oa));
        return it != owner->class_inst.end() && it->second && it->second->is_struct()
                && it->second->sd->spec_of == owner
            ? it->second
            : nullptr;
    };
    if (static const u32 conv = interner().intern("operator "); toks_[k].sym == S_operator
        && (name == conv || toks_[k + 1].kind == Tok::KwConst || is_type_start(k + 1 - pos_)) && k >= pos_ + 2
        && toks_[k - 1].kind == Tok::ColonColon)
        if (Type* cls = conv_class()) {
            name = conv;
            auto spelled = [&](const TemplateDef* t, usize at) {
                Vec<String> w;
                bool ptr_seen = false;
                usize e = at + 1;
                while (toks_[e].kind != Tok::LParen && toks_[e].kind != Tok::Eof) ++e;
                e = closer(e);
                for (usize j = at + 1; j <= e + (toks_[e + 1].kind == Tok::KwConst); ++j) {
                    usize q = toks_[j].kind == Tok::Ident ? tparam_index(t, toks_[j].sym) : SIZE_MAX;
                    w.push_back(q != SIZE_MAX ? "$" + std::to_string(q)
                                : toks_[j].kind == Tok::Ident ? String(interner().name(toks_[j].sym))
                                                               : std::to_string(int(toks_[j].kind)));
                    if (toks_[j].kind == Tok::KwConst && w.size() > 1
                        && toks_[j - 1].kind != Tok::Star
                        && (w.size() == 2 || !ptr_seen))
                        std::rotate(w.begin(), w.end() - 1, w.end());
                    ptr_seen |= toks_[j].kind == Tok::Star || toks_[j].kind == Tok::Amp || toks_[j].kind == Tok::AmpAmp
                        || toks_[j].kind == Tok::LParen || toks_[j].kind == Tok::Lt;
                }
                return w;
            };
            Vec<String> want = spelled(td, k);
            TemplateDef* pick = nullptr;
            int best = -1;
            for (TemplateDef* m : cls->sd->member_templates) {
                if (m->name != name || !m->fwd_decl || m->def || m->params.size() != td->params.size()) continue;
                usize at = m->pos;
                while (toks_[at].kind != Tok::Eof && !(toks_[at].kind == Tok::Ident && toks_[at].sym == S_operator)) ++at;
                if (spelled(m, at) != want) continue;
                if (int score = same_head(m, td, S_operator); score > best) pick = m, best = score;
            }
            if (pick) {
                pick->def = td;
                pos_ = k;
                while (!is(Tok::LBrace) && !is(Tok::Semi) && !is(Tok::Colon) && !is(Tok::Eof))
                    if (is(Tok::LParen)) skip_parens();
                    else next();
                if (is(Tok::LBrace) || is(Tok::Colon)) skip_method_body();
                else skip_declaration();
                return;
            }
        }
    usize lp = k + 1;
    if (toks_[k].kind == Tok::Ident && toks_[lp].kind == Tok::RParen) ++lp;
    if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_operator) {
        lp = toks_[k + 1].kind == Tok::LParen ? k + 3 : k + 2;
        while (toks_[lp].kind != Tok::LParen && toks_[lp].kind != Tok::Eof && toks_[lp].kind != Tok::Semi
               && toks_[lp].kind != Tok::LBrace)
            ++lp;
    }
    auto shape_word = [&](usize j, char sep) {
        String& s = td->sig_shape;
        if (toks_[j].kind == Tok::IntLit) s += "#" + std::to_string(toks_[j].ival);
        else if (toks_[j].kind != Tok::Ident) s += std::to_string(int(toks_[j].kind));
        else if (usize q = tparam_index(td, toks_[j].sym); q != SIZE_MAX) s += "$" + std::to_string(q);
        else s += interner().name(toks_[j].sym);
        s += sep;
    };
    usize alias_shape_at = 0;
    if (!td->static_data && toks_[lp].kind == Tok::LParen) {
        td->sig_exact = !(toks_[lp + 1].kind == Tok::KwVoid && toks_[lp + 2].kind == Tok::RParen);
        usize cv = skip_group(toks_, lp);
        td->sig_const = toks_[cv + (toks_[cv].kind == Tok::KwVolatile)].kind == Tok::KwConst;
        usize shape_at = td->sig_shape.size();
        td->sig_params = signature_tokens(toks_, lp, td, [&](usize n, usize j) {
            if (j == SIZE_MAX) {
                td->sig_shape += ',';
                return;
            }
            Tok tk = toks_[j].kind;
            td->sig_exact &= tk != Tok::Ellipsis;
            if (n < 31 && loose_param_token(toks_[j], td)) td->loose_params |= 1u << n;
            shape_word(j, ' ');
        });
        bool any = false;
        auto class_alias = [&](usize j) -> u32 {
            if (toks_[j].kind != Tok::Ident || toks_[j + 1].kind == Tok::Lt || toks_[j + 1].kind == Tok::ColonColon
                || toks_[j - 1].kind == Tok::ColonColon || tparam_index(td, toks_[j].sym) != SIZE_MAX)
                return 0;
            const Entry* e = lookup(toks_[j].sym);
            const Type* t = e && e->kind == EntryKind::Type ? static_cast<const Type*>(e->p) : nullptr;
            return t && t->is_struct() && t->sd && !t->cv && !t->sd->tmpl && t->sd->name != toks_[j].sym ? t->sd->name : 0;
        };
#if FTLC_CUDA
        if (!td->runtime && toks_[k - 1].kind != Tok::ColonColon)
            for (usize j = lp + 1; j + 1 < cv && !any; ++j) {
                if (toks_[j].kind != Tok::Ident || toks_[j - 1].kind == Tok::ColonColon) continue;
                TemplateDef* a;
                any = toks_[j + 1].kind == Tok::Lt ? short_alias(lookup(toks_[j].sym), &a) != 0 : class_alias(j) != 0;
            }
#else
        for (usize j = lp + 1; j + 1 < cv && !any && !td->runtime && toks_[k - 1].kind != Tok::ColonColon; ++j)
            any = class_alias(j) != 0;
        for (usize j = lp + 1; j + 1 < cv && !any && !td->runtime && toks_[k - 1].kind != Tok::ColonColon; ++j)
            if (TemplateDef* a; toks_[j].kind == Tok::Ident && toks_[j + 1].kind == Tok::Lt && toks_[j - 1].kind != Tok::ColonColon)
                any = short_alias(toks_[j].sym, &a);
#endif
        if (usize skip_to = 0, plain = td->sig_shape.size(); any) {
            any = false;
            signature_tokens(toks_, lp, td, [&](usize, usize j) {
                if (j == SIZE_MAX) return void(td->sig_shape += ',');
                if (j < skip_to) return;
                if (Vec<usize> ts; toks_[j].kind == Tok::Ident && toks_[j + 1].kind == Tok::Lt && toks_[j - 1].kind != Tok::ColonColon
                                   && (skip_to = alias_type_tokens(td, j, ts)))
                    for (usize b : ts) any = true, shape_word(b, ' ');
                else if (u32 cls = class_alias(j))
                    any = true, td->sig_shape += interner().name(cls), td->sig_shape += ' ';
                else
                    shape_word(j, ' ');
            });
            alias_shape_buf_ = any ? td->sig_shape.substr(0, shape_at) + td->sig_shape.substr(plain) : String();
            td->sig_shape.resize(plain);
            alias_shape_at = plain;
        }
        for (const TParamDef& p : td->params) {
            td->sig_shape += "|";
            int dd = 0;
            for (usize j = p.type_pos; j && toks_[j].kind != Tok::Eof; ++j) {
                Tok tk = toks_[j].kind;
                Tok nx = toks_[j + 1].kind;
                if (dd == 0 && (tk == Tok::Comma || tk == Tok::Gt || tk == Tok::Shr || tk == Tok::Assign)) break;
                if (dd == 0 && tk == Tok::Ident && toks_[j].sym == p.sym
                    && (nx == Tok::Comma || nx == Tok::Gt || nx == Tok::Shr || nx == Tok::Assign || nx == Tok::Ellipsis))
                    break;
                if (tk == Tok::Shr && dd == 1) {
                    td->sig_shape += std::to_string(int(Tok::Gt)) + " ";
                    break;
                }
#if FTLC_CUDA
                if (tk == Tok::LParen)
                    for (usize e = closer(j); j < e; ++j) shape_word(j, ' ');
                else if (!less_than(td, j)) dd += angle_nesting(tk);
#else
                dd += tk == Tok::Lt || tk == Tok::LParen ? 1 : tk == Tok::Gt || tk == Tok::RParen ? -1 : tk == Tok::Shr ? -2 : 0;
#endif
                shape_word(j, ' ');
            }
        }
    }
    for (usize j = pos_; !td->static_data && j + 2 < k; ++j)
        if (toks_[j].kind == Tok::Ident && toks_[j + 1].kind == Tok::ColonColon && toks_[j + 2].kind == Tok::Ident
            && any_of(td->params, [&](const TParamDef& q) { return q.sym == toks_[j].sym; }))
            td->sig_shape += "^", shape_word(j + 2, ' ');
    if (k > pos_ && toks_[k].kind == Tok::Ident) pos_ = k;
    bool skipped = false, arrow = false;
    if (td->static_data) skip_var_init();
    while (!is(Tok::LBrace) && !is(Tok::Semi)) {
        if (is(Tok::Colon)) {
            skip_method_body();
            skipped = true;
            break;
        }
        if (is_ident(S_requires)) {
            td->trailing_req_pos = pos_ + 1;
            skip_requires_clause();
            continue;
        }
        if (is(Tok::LParen)) {
            skip_parens();
            continue;
        }
        if (arrow && is(Tok::Lt) && toks_[pos_ - 1].kind == Tok::Ident) {
            skip_angles(td);
            continue;
        }
        arrow |= is(Tok::Arrow);
        if (is(Tok::LBrack)) skip_to(closer(pos_) - 1);
        next();
    }
    if (skipped) {
    } else if (is(Tok::LBrace)) skip_method_body();
    else {
        td->fwd_decl = !owner && !td->static_data;
        if (is(Tok::Semi)) note_deleted_template(td, pos_);
        next();
    }
    for (usize at : {td->head_req_pos, td->trailing_req_pos})
        if (at && !td->static_data) {
            td->sig_shape += "|r";
            for (usize j = at, e = requires_clause_end(at); j < e; ++j) shape_word(j, ' ');
        }
    if (!alias_shape_buf_.empty()) alias_shapes_[td] = exchange(alias_shape_buf_, String()) + td->sig_shape.substr(alias_shape_at);
    td->name = name;
    note_overload_decl(name);
#if FTLC_CUDA
    if (!owner) note_template_view(td, toks_[td->pos].loc(), true);
#else
    if (tu_main_lines_) note_fn_place(name, toks_[td->pos].loc());
#endif
    if (owner) {
        if (invented && !td->outer && td->params.size() > invented) {
            TemplateDef* outer = arena().make<TemplateDef>();
            *outer = *td;
            outer->params.resize(td->params.size() - invented);
            td->params.erase(td->params.begin(), td->params.begin() + outer->params.size());
            td->outer = outer;
        }
        if (const TemplateDef* h = td->outer ? (td->outer->outer ? nullptr : td->outer) : td; h && owner_end) {
            usize n = 0, j = owner_at + 2;
            for (u64 seen = 0; j + 1 < owner_end; ++n, j += toks_[j].kind == Tok::Comma) {
                usize q = find(h->params, toks_[j].sym, &TParamDef::sym) - h->params.begin();
                if (toks_[j].kind != Tok::Ident || q >= min<usize>(h->params.size(), 64) || (seen >> q & 1)) break;
                seen |= u64{1} << q, j += 1 + (toks_[j + 1].kind == Tok::Ellipsis);
            }
            if (j + 1 == owner_end && n == owner->params.size() && h->params.size() > n)
                fatal(toks_[owner_end + 1].loc(), "got %zu template parameters for '%s' but %zu required",
                      h->params.size(), String(interner().name(owner->name)).c_str(), n);
        }
        if (tu_main_lines_)
            for (TemplateDef* m : owner->members)
                if (td->static_data ? m->static_data && m->name == td->name && m->sig_shape == td->sig_shape && m->outer == td->outer
                                    : m->name == td->name && m->pos < tu_start_ && main_line(toks_[td->pos].loc().line) != 1
                                        && tu_first_difference(m->pos, td->pos, true) == SIZE_MAX) {
                    m->also_at.push_back(u32(td->pos));
                    return;
                }
        owner->members.push_back(td);
        if (in_tu_main(toks_[td->pos].loc())) unit_member_defs_ = true;
        if (td->outer && td->outer->params.empty()) owner->own_member_defs = true;
        if (td->static_data && !td->outer)
            for (Type* inst : instances_so_far(owner))
                if (inst && inst->is_struct() && inst->sd->tmpl == owner && inst->sd->complete && !inst->sd->lazy
                    && !contains(instantiating_, inst->sd))
                    define_static_members(inst, td);
        return;
    }
    auto alias_sig = [&](const TemplateDef* t) -> const String& {
        auto it = alias_shapes_.find(t);
        return it != alias_shapes_.end() ? it->second : t->sig_shape;
    };
    auto same_decl = [&](const TemplateDef* f) {
        return f->fwd_decl && !f->def && f->params.size() == td->params.size() && f->sig_params == td->sig_params
            && (f->sig_shape == td->sig_shape || (!alias_shapes_.empty() && alias_sig(f) == alias_sig(td)))
            && !(f->deleted && f->pos < tu_start_);
    };
    auto decl_of = [&](TemplateDef* t, u32 ns) {
        TemplateDef* pick = nullptr;
        int best = -1;
        for (TemplateDef* f = t; f; f = f->next)
            if (int score = (ns == UINT32_MAX || f->ns == ns) && same_decl(f) ? same_head(f, td, name) : -1;
                score > best && (score || f->constraints() == td->constraints())) {
                pick = f, best = score;
                if (score == 2) break;
            }
        return pick;
    };
    if (u32 qns = td->ns; k >= 2 && toks_[k].sym == name && toks_[k - 1].kind == Tok::ColonColon) {
        usize s = k;
        while (s >= 2 && toks_[s - 1].kind == Tok::ColonColon && toks_[s - 2].kind == Tok::Ident) s -= 2;
        bool all = true;
        for (usize q = s; q < k && all; q += 2) {
            const Entry* ne = q == s ? (toks_[q - 1].kind == Tok::ColonColon ? lookup_in(0, toks_[q].sym) : lookup(toks_[q].sym))
                                     : lookup_in(qns, toks_[q].sym);
            all = ne && ne->kind == EntryKind::Namespace;
            if (all) qns = u32(ne->value);
        }
        if (all && qns != td->ns) {
            td->ns = qns;
            if (const Entry* qe = lookup_in(qns, name, false); qe && qe->kind == EntryKind::Template
                && !static_cast<TemplateDef*>(qe->p)->is_class && !td->fwd_decl)
                if (TemplateDef* f = decl_of(static_cast<TemplateDef*>(qe->p), qns)) {
                    f->def = td;
                    return;
                }
        }
    }
    const Entry* e = lookup(name);
#if FTLC_CUDA
    if (view_filter_ && depth() == 0 && !in_runtime()) e = entry_of_scope(name, td->ns, e);
    auto again = [&](TemplateDef* f) { note_template_view(f, toks_[td->pos].loc(), false); };
#endif
    if (demand_reading_ && in_runtime() && e && !e->rt && name < table_.size())
        for (usize i = table_[name].size(); i-- > 0;)
            if (table_[name][i].rt && table_[name][i].depth == 0) {
                e = &table_[name][i];
                break;
            }
#if FTLC_CUDA
    auto global_template = [](const Entry& x) {
        return x.kind == EntryKind::Template && !x.rt && x.ns == 0 && x.depth == 0;
    };
    if (e && global_template(*e) && !in_runtime() && cxx() && cur_ns_ == 0 && depth() == 0
        && !static_cast<TemplateDef*>(e->p)->is_class && e->in_std != in_user_std_) {
        e = nullptr;
        for (const Entry& x : table_[name])
            if (global_template(x) && x.in_std == in_user_std_) e = &x;
    }
#endif
    if (e && e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class && e->rt == in_runtime()
        && static_cast<TemplateDef*>(e->p)->ns == td->ns) {
        TemplateDef* t = static_cast<TemplateDef*>(e->p);
#if FTLC_CUDA
        TemplateDef* declared = nullptr;
        auto defines_same = [&](const TemplateDef* f) {
            return f->ns == td->ns && (!f->fwd_decl || f->def) && !f->runtime && f->params.size() == td->params.size()
                && f->sig_params == td->sig_params && f->sig_required == td->sig_required
                && f->sig_shape == td->sig_shape && same_head(f, td, name) == 2
                && f->constraints() == td->constraints();
        };
        auto specialized = [](const TemplateDef* f) {
            return std::ranges::any_of(f->func_inst,
                                       [](const auto& inst) { return inst.second && !inst.second->inst_depth; });
        };
        auto hide_other_versions = [&](const TemplateDef* own) {
            for (TemplateDef* f = t; f; f = f->next) {
                if (f == own || f->pos >= tu_start_ || !f->view_kept || !defines_same(f)) continue;
                auto& places = tu_view_decls_[f];
                erase_if(places, [&](Pair<u32, u32> at) { return at.first == tu_count_; }), places.known_size = 0;
                if (own == td) {
                    inherit_template_defaults(td->params, f->params);
                    if (!specialized(f) && internal_template(td) && same_template_text(f, td, pos_)) continue;
                    td->file_own = true;
                }
                f->replaced_in = u32(tu_count_ + 1);
                if (usize np = 0; f->def && params_at(toks_, decl_lparen(f->pos, name), true, &np) < np) declared = f;
            }
        };
        if (tu_main_lines_ && !(view_filter_ && internal_template(td)))
#else
        if (tu_main_lines_)
#endif
            for (TemplateDef* g = t; g; g = g->next)
                for (TemplateDef* f : {g, g->def})
#if FTLC_CUDA
                    if (f && f->pos < tu_start_ && f->ns == td->ns && same_template_text(f, td, pos_)
                        && same_head(f, td, name) == 2) {
                        if (td->fwd_decl && g->replaced_in == tu_count_ + 1) return;
                        if (!td->fwd_decl && (g->file_own || g->replaced_in))
                            hide_other_versions(g), g->replaced_in = 0;
                        return again(g);
#else
                if (f && f->pos < tu_start_ && f->ns == td->ns && tu_first_difference(f->pos, td->pos, true) == SIZE_MAX) {
                    if (auto v = tu_view_decls_.find(td); v != tu_view_decls_.end() && f->deleted) {
                        auto seen = v->second.back();
                        tu_view_decls_[f].push_back(seen);
#endif
                    }
#if FTLC_CUDA
        if (tu_main_lines_ && !td->fwd_decl && !in_runtime()) hide_other_versions(td);
        if (declared && !decl_of(t, UINT32_MAX)) {
            auto* own = arena().make<TemplateDef>(static_cast<const TemplateDecl&>(*declared));
            own->def = nullptr, own->pattern = nullptr;
            own->view_kept = false, own->replaced_in = 0, own->file_own = true;
            declared->next = own;
        }
#else
                    f->also_at.push_back(u32(td->pos)), g->view_unit = 0;
                    return;
                }
#endif
        if (!td->fwd_decl) {
            if (TemplateDef* f = decl_of(t, UINT32_MAX)) {
#if FTLC_CUDA
                inherit_template_defaults(f->params, td->params);
#endif
                f->def = td;
#if FTLC_CUDA
                if (f->pattern) add_definition_defaults(f);
                return again(f);
#else
                return;
#endif
            }
#if !FTLC_CUDA
        } else if (!in_runtime() && [&] {
#endif
#if !FTLC_CUDA
                       if (any_of(td->params, [](const TParamDef& p) { return p.dflt_pos != 0; })) return false;
                       for (usize j = td->pos; j < pos_; ++j)
                           if (toks_[j].kind == Tok::Assign || toks_[j].kind == Tok::IntLit) return false;
                       for (TemplateDef* f = t; f; f = f->next)
                           if (!f->runtime && f->ns == td->ns && f->pos >= tu_start_ && f->params.size() == td->params.size()
                               && f->sig_params == td->sig_params && f->sig_shape == td->sig_shape && !f->deleted
                               && f->constraints() == td->constraints() && same_head(f, td, name) == 2)
                               return true;
                       return false;
                   }()) {
            return;
#endif
        } else if (td->constraints()) {
            for (TemplateDef* f = t; f; f = f->next)
                if (f->ns == td->ns && f->fwd_decl && f->params.size() == td->params.size()
                    && f->sig_params == td->sig_params && f->sig_shape == td->sig_shape
                    && f->constraints() == td->constraints() && !(f->deleted && f->pos < tu_start_)
                    && same_head(f, td, name) == 2)
#if !FTLC_CUDA
                    return;
        }
#endif
#if FTLC_CUDA
                    return again(f);
        }
        if (td->fwd_decl && !in_runtime() && !td->deleted) {
            bool dflt = false;
            for (usize j = td->pos; j < pos_ && !dflt; ++j) dflt = toks_[j].kind == Tok::Assign;
            for (TemplateDef* f = t; f && !dflt; f = f->next)
                if ((!tu_main_lines_ || f->pos >= tu_start_) && f->ns == td->ns && same_decl(f) && !f->deleted
                    && !f->runtime && f->sig_required == td->sig_required && f->sig_shape == td->sig_shape
                    && same_head(f, td, name) == 2 && f->constraints() == td->constraints())
                    return inherit_template_defaults(f->params, td->params);
        }
        if (td->fwd_decl && !in_runtime() && !td->deleted)
            for (TemplateDef* f = t; f; f = f->next)
                if (defines_same(f)) return again(f);
#endif
        while (t->next && t->next->ns == td->ns && t->next->runtime == td->runtime) t = t->next;
        td->next = t->next;
        t->next = td;
        if (depth() == 0 && !in_runtime() && pos_ >= first_pass_end_) td->seq = ++decl_seq_;
        return;
    }
    if (e && e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class && e->rt && !in_runtime()
        && e->ns == 0 && e->depth == 0 && cur_ns_ == 0 && depth() == 0) {
        TemplateDef* lib = static_cast<TemplateDef*>(e->p);
#if FTLC_CUDA
        const StringView spelling = interner().name(name);
        if (in_user_std_ || spelling.starts_with("operator")
            || (math_header() && std_math_name(spelling) && std_hypot3(name)))
            td->next = lib;
#else
        if (in_user_std_ || interner().name(name).starts_with("operator")) td->next = lib;
#endif
        td->plain = lib->plain;
#if FTLC_CUDA
        for (const Entry& o : table_[name]) {
            if (td->plain || o.kind != EntryKind::Func || !o.rt || o.ns || o.depth) continue;
            if (Func* f = static_cast<Func*>(o.p); !c_header_unseen(f)) td->plain = f;
        }
#endif
        declare(name, EntryKind::Template, td, 0, loc);
        return;
    }
    if (e && e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class && e->ns == cur_ns_
        && e->depth == depth() && static_cast<TemplateDef*>(e->p)->ns != td->ns) {
        TemplateDef* used = static_cast<TemplateDef*>(e->p);
        td->next = used;
        td->plain = used->plain;
        const_cast<Entry*>(e)->p = td;
        return;
    }
    if (e && e->kind == EntryKind::Func && e->depth == depth()
        && ((static_cast<Func*>(e->p)->runtime == in_runtime() && (in_runtime() || e->rt || e->ns == cur_ns_))
            || (e->ns == cur_ns_ && !e->rt) || (e->rt && ns_lib_funcs_.contains(u64(cur_ns_) << 32 | name))
            || (e->rt && !in_runtime() && cur_ns_ == 0 && e->ns == 0 && !c_header_unseen(static_cast<Func*>(e->p)))))
        td->plain = static_cast<Func*>(e->p);
    u32 seq = decl_seq_;
    declare(name, EntryKind::Template, td, 0, loc);
    if (decl_seq_ != seq) td->seq = decl_seq_;
}

#if FTLC_CUDA
bool Parser::static_template(const TemplateDef* td) const {
    if (td->is_var) return td->is_static;
    for (usize j = td->pos;; ++j) {
        const Tok t = toks_[j].kind;
        if (t == Tok::KwStatic) return true;
        if (t == Tok::Semi || t == Tok::LBrace || t == Tok::LazyBody || t == Tok::Eof) return false;
    }
}

#endif
bool Parser::c_header_unseen(const Func* f) const {
    StringView n = f->c_runtime ? interner().name(f->name) : StringView();
    if (n != "raise" && n != "signal" && n != "kill" && n != "sigaction") return false;
    for (const char* h : {"csignal", "signal.h", "sys/signal.h"})
#if FTLC_CUDA
        if (library_header(h)) return false;
#else
        if (contains(lx_.includes, StringView(h))) return false;
#endif
    return true;
}

TemplateDef* Parser::extern_var_template(const TemplateDef* td) const {
    auto declared_extern = [&](const TemplateDef* t) {
        for (usize k = t->pos; k < t->var_init; ++k)
            if (toks_[k].kind == Tok::KwExtern) return true;
        return false;
    };
    if (depth() != 0 || class_body_depth_ != 0 || !td->is_var || declared_extern(td)) return nullptr;
    const Entry* e = lookup(td->name);
    if (!e || e->kind != EntryKind::Template || e->depth != 0) return nullptr;
    auto* old = static_cast<TemplateDef*>(e->p);
    if (old == td || !old->is_var || old->ns != td->ns || old->owner
        || toks_[old->var_init].kind != Tok::Semi || old->params.size() != td->params.size())
        return nullptr;
    return declared_extern(old) ? old : nullptr;
}

#if FTLC_CUDA
bool Parser::same_template_text(const TemplateDef* old, const TemplateDef* td, usize end) {
    const bool heads = old->params_pos && td->params_pos;
    const usize then = heads ? old->params_pos : old->pos, here = heads ? td->params_pos : td->pos;
    if (tu_first_difference(then, here, true) != SIZE_MAX) return false;
    return in_runtime() || !tu_means_other(then, here, td->name, end);
}

bool Parser::earlier_unit_template(const TemplateDef* td, SrcLoc loc) {
#else
bool Parser::earlier_unit_template(const TemplateDef* td) const {
#endif
    if (!tu_main_lines_ || depth() != 0 || class_body_depth_ != 0) return false;
    const Entry* e = lookup(td->name);
#if FTLC_CUDA
    if (view_filter_ && !in_runtime()) e = entry_of_scope(td->name, td->ns, e);
#endif
    if (!e || e->kind != EntryKind::Template || e->depth != 0) return false;
    const auto* old = static_cast<const TemplateDef*>(e->p);
#if FTLC_CUDA
    if (old->ns != td->ns || old->is_alias != td->is_alias || old->is_var != td->is_var) return false;
    if (old->pos >= tu_start_) return false;
    if (view_filter_ && !in_runtime()) {
        note_fn_place(td->name, loc);
        if (td->is_alias || internal_template(td)) return false;
        if (entry_hidden(td->name, *e) && !same_template_text(old, td, pos_)) return false;
        note_name(td->name, td->ns, old, 0, loc);
    }
    return true;
#else
    return old->ns == td->ns && old->is_alias == td->is_alias && old->is_var == td->is_var && old->pos < tu_start_;
#endif
}

static void str_key_to(const Type* t, String& k) {
    if (const char* s = t->is_enum ? nullptr : Types::scalar_str(t)) k += s;
    else k += Types::str(t);
}

void Parser::type_key_to(Type* t, String& k) {
    if (t->cv) {
#if FTLC_CUDA
        type_key_to(t->unq, k);
        k += t->cv == 1 ? ":K" : t->cv == 2 ? ":V" : ":KV";
        return;
#else
        k += t->cv == 1 ? "K:" : t->cv == 2 ? "V:" : "KV:";
        t = t->unq;
#endif
    }
    auto pcv = [t] {
        return !t->pcv || (t->kind != TypeKind::Ptr && t->kind != TypeKind::Ref) ? ""
               : t->pcv == 1                                                        ? "~k"
               : t->pcv == 2                                                        ? "~v"
                                                                                    : "~kv";
    };
    if (t->mem_of) {
        k += pcv();
#if FTLC_CUDA
        k += '(';
#endif
        type_key_to(t->mem_of, k);
        k += t->mref == 1 ? "::*&" : t->mref == 2 ? "::*&&" : "::*";
        Type plain = *t;
        plain.mem_of = nullptr;
        type_key_to(plain.kind == TypeKind::Long ? plain.base : &plain, k);
#if FTLC_CUDA
        k += ')';
#endif
        return;
    }
    if (c_enum_keys_ && (t->is_enum || t->kind == TypeKind::UInt) && !t->chr && !scoped_enum(t)) [[unlikely]]
        if (const char* s = t->kind == TypeKind::Int || t->kind == TypeKind::UInt ? "int" : Types::scalar_str(t)) {
            k += s;
            return;
        }
    if (int o = t->is_enum ? ordering_kind(t) : -1; o >= 0) {
        k += o == 0 ? "strong_ordering" : o == 1 ? "weak_ordering" : "partial_ordering";
        return;
    }
    if (t->kind == TypeKind::Void && t->tmpl) {
        TArg a;
        a.set_tt(t->tmpl);
        targ_key_rare(a, k);
        return;
    }
    if (const EnumDef* d = t->is_enum ? enum_def(t) : nullptr; d && !d->key.empty()) {
        k += d->key;
        return;
    }
    switch (t->vkind()) {
        case TypeKind::Ptr:
            if (t->nullp) {
                k += "nullptr_t";
                return;
            }
            type_key_to(t->base, k);
            k += pcv();
            k += '*';
            return;
        case TypeKind::Ref:
            type_key_to(t->base, k);
            if (t->copy_in) return;
            k += pcv();
            k += '&';
            if (t->rref) k += '&';
            return;
        case TypeKind::Array:
            type_key_to(t->base, k);
            k += '[';
            k += std::to_string(t->count);
            k += ']';
            return;
        case TypeKind::Struct:
            if (t->is_vector()) {
                k += "vector<";
                type_key_to(t->base, k);
                k += '>';
            } else if (t->sd->outer) {
                type_key_to(t->sd->outer, k);
                k += "::";
                k += interner().name(t->sd->name);
            } else if (t->sd->local_id) {
                k += interner().name(t->sd->name);
                k += '@';
                k += std::to_string(t->sd->local_id);
            } else {
                StructDef* sd = t->sd;
                if (sd->key_text.empty() || sd->key_name != sd->name || sd->key_ns != sd->ns) {
                    sd->key_text.clear();
                    if (sd->shadows_lib) sd->key_text += "::";
                    ns_prefix_to(sd->ns, sd->key_text);
                    sd->key_text += interner().name(sd->name);
                    sd->key_name = sd->name, sd->key_ns = sd->ns;
                }
                k += sd->key_text;
            }
            static const u32 anon_sym = interner().intern("__anon_struct");
            if (t->sd->name == anon_sym) append_key_id(k, t->sd);
            return;
        case TypeKind::String: k += "string"; return;
        case TypeKind::Long:
            if (t->ntv) {
                if (t->nt_obj() || t->nt_fn()) {
                    TArg a;
                    a.set_obj(t->nt_obj());
                    if (Func* f = t->nt_fn()) a.set_fn(f);
                    targ_key_rare(a, k);
                    return;
                }
                k += t->vph == 1 ? "#$v" : t->vph == 2 ? "#$d" : "#";
#if FTLC_CUDA
                TArg number{nullptr, t->count};
                number.vty = t->base, number.vph = t->vph;
                if (Func* f = member_function(number)) member_key_to(f, k);
                else k += std::to_string(t->count);
#else
                k += std::to_string(t->count);
#endif
                if (t->base) k += ':', type_key_to(t->base, k);
                return;
            }
            str_key_to(t, k);
            return;
        case TypeKind::TParam:
            if (t->pack && t->count == Type::unknown_count) {
                k += "pack(";
                for (Type* e : t->params) {
                    type_key_to(e, k);
                    k += ',';
                }
                k += ')';
                return;
            }
            k += t->pack ? "$*" : "$";
            k += std::to_string(t->count);
            return;
        case TypeKind::Func:
            type_key_to(t->base, k);
            k += '(';
            for (usize i = 0; i < t->params.size(); ++i) {
                if (i) k += ',';
                type_key_to(t->params[i], k);
            }
            if (t->variadic) k += t->params.empty() ? "..." : ",...";
            k += t->nx ? ")!" : ")";
            if (t->fn_const) k += " const";
            if (t->fn_vol) k += " volatile";
            if (t->mref) k += t->mref == 1 ? " &" : " &&";
            return;
        case TypeKind::Dep:
            if (t->tmpl && t->count != Type::ctad_count) {
#if FTLC_CUDA
                template_key_to(t->tmpl, k);
#else
                k += "tt:", k += interner().name(t->tmpl->name);
                append_key_id(k, t->tmpl);
#endif
                k += '<';
                for (Type* e : t->params) {
                    if (e) type_key_to(e, k);
                    k += ',';
                }
                k += '>';
                return;
            }
            [[fallthrough]];
        default: str_key_to(t, k); return;
    }
}

void Parser::append_key_id(String& k, const void* entity) {
    k += '@';
    k += std::to_string(key_ids_.try_emplace(entity, u32(key_ids_.size())).first->second);
}

void Parser::targ_key_rare(const TArg& a, String& k) {
    if (Var* o = a.obj()) {
        static const char* hex = "0123456789abcdef";
        if (a.ref) {
#if FTLC_CUDA
            k += "ref:", k += Cuda::on() ? cuda_name(o) : interner().name(o->name);
#else
            k += "ref:", k += interner().name(o->name);
#endif
            append_key_id(k, o);
            return;
        }
        type_key_to(o->ty, k);
        k += '{';
#if FTLC_CUDA
        Vec<u8> data(o->data().begin(), o->data().end());
        if (Cuda::on()) functions_key_to(o->ty, 0, data, k);
        for (u8 c : data) {
#else
        for (u8 c : o->data()) {
#endif
            k += hex[c >> 4];
            k += hex[c & 15];
        }
        for (const Var::Reloc& r : o->crelocs()) {
            k += ':', k += std::to_string(r.offset), k += ':', k += std::to_string(r.string_index);
#if FTLC_CUDA
            if (Cuda::on() && r.target) k += cuda_name(r.target);
#endif
            append_key_id(k, r.target);
            k += '+';
            k += std::to_string(r.addend);
        }
        k += "}";
        return;
    }
    if (TemplateDef* t = a.tt()) {
#if FTLC_CUDA
        template_key_to(t, k);
#else
        k += "tt:", k += interner().name(t->name);
        append_key_id(k, t);
#endif
        return;
    }
    if (Func* f = a.fn()) {
        k += '&';
#if FTLC_CUDA
        if (f->cls && Cuda::on()) type_key_to(f->cls, k), k += "::", member_key_to(f, k);
        else if (f->cls) type_key_to(f->cls, k), k += "::", k += interner().name(f->method);
#else
        if (f->cls) type_key_to(f->cls, k), k += "::", k += interner().name(f->method);
#endif
        else k += interner().name(f->name);
        k += ':';
        type_key_to(f->ty, k);
        if (f->tmpl_inst || (f->attrs & FnAttr::Internal)) append_key_id(k, f);
        return;
    }
}

String Parser::targ_key(const Vec<TArg>& args) { return String(targ_key_view(args)); }

StringView Parser::targ_key_view(const Vec<TArg>& args) {
#if FTLC_CUDA
    key_buf_.clear();
    targs_key_to(args, key_buf_);
    return key_buf_;
}

void Parser::targs_key_to(const Vec<TArg>& args, String& k) {
#else
    String& k = key_buf_;
    k.clear();
#endif
    for (usize i = 0; i < args.size(); ++i) {
        if (i) k += ',';
        if (args[i].obj() || args[i].tt() || args[i].fn()) {
            targ_key_rare(args[i], k);
            continue;
        }
        if (args[i].vty) type_key_to(args[i].vty, k), k += ':';
        if (args[i].ty) type_key_to(args[i].ty, k);
#if FTLC_CUDA
        else if (Func* f = member_function(args[i])) member_key_to(f, k);
#endif
        else k += args[i].vph == 1 ? "$v" : args[i].vph == 2 ? "$d" : "", k += std::to_string(args[i].value);
    }
#if !FTLC_CUDA
    return k;
#endif
}

bool Parser::is_dependent(Type* t) {
    if (!t) return false;
    switch (t->vkind()) {
        case TypeKind::TParam: return !(t->pack && t->count == Type::unknown_count);
        case TypeKind::Dep: return true;
        case TypeKind::Array:
            return is_value_param(t->count) || is_dependent(t->base);
        case TypeKind::Ptr:
            return is_dependent(t->base) || (t->mem_of && is_dependent(t->mem_of));
        case TypeKind::Ref: return is_dependent(t->base);
        case TypeKind::Struct: return t->base && is_dependent(t->base);
        case TypeKind::Func:
            for (Type* p : t->params)
                if (is_dependent(p)) return true;
#if FTLC_CUDA
            return is_value_param(t->count) || is_dependent(t->base);
#else
            return is_dependent(t->base);
#endif
        default: return t->mem_of && (is_dependent(t->mem_of) || is_dependent(t->base));
    }
}

#if FTLC_CUDA
Func* Parser::function_of_id(i64 id) const {
    for (auto& [f, fid] : id < 0 ? unevaluated_func_ids_ : func_ids_)
        if (fid == id) return f;
    return nullptr;
}

Func* Parser::constant_function(Expr* e, Expr** designator) {
    Expr* fe = e->kind == ExprKind::AddrOf ? e->a : e;
    if (fe->kind == ExprKind::Deref && fe->ty->kind == TypeKind::Func)
        for (fe = fe->a; fe->kind == ExprKind::Cast && fe->a->ty->is_ptr();) fe = fe->a;
    if (designator) *designator = fe;
    if (fe->kind == ExprKind::FuncRef) return fe->fn;
    if (!fe->ty->is_ptr() || fe->ty->mem_of || fe->ty->base->kind != TypeKind::Func) return nullptr;
    i64 id = fe->kind == ExprKind::Int ? fe->ival : 0;
    if (fe->kind != ExprKind::Int && (in_pattern_ || reads_dependent(fe) || !const_eval(fe, &id))) return nullptr;
    return id ? function_of_id(id) : nullptr;
}

#endif
static bool int_constant(const Expr* e) { return e->kind == ExprKind::Int && !e->var && e->ty->is_integer(); }

bool Parser::expand_pattern_arg(Vec<TArg>& v, bool value, const TParamDef* tp, bool in_parens, TemplateDef* td) {
    usize start = pos_, k = pos_;
    if (no_pattern_at_.has(start)) return false;
    int depth = 0;
    bool dots = false;
    for (;; ++k) {
        Tok kd = toks_[k].kind;
        if (in_parens && depth == 0 && (kd == Tok::RParen || kd == Tok::Gt || kd == Tok::Shr)) {
            if (kd != Tok::RParen) return false;
            break;
        }
        if (kd == Tok::Eof || kd == Tok::Semi || (kd == Tok::LBrace && depth == 0 && !value)) return false;
        dots |= kd == Tok::Ellipsis;
        if (opens(kd)) {
            usize e = skip_group(toks_, k);
            if (toks_[e].kind == Tok::Eof) return false;
            for (usize j = k; j < e; ++j) dots |= toks_[j].kind == Tok::Ellipsis;
            k = e - 1;
        } else if (kd == Tok::Lt) {
            ++depth;
        } else if (kd == Tok::RParen || kd == Tok::RBrack || kd == Tok::RBrace) {
            if (--depth < 0) return false;
        } else if (kd == Tok::Gt || kd == Tok::Shr) {
            if (depth == 0) break;
            depth -= kd == Tok::Shr ? 2 : 1;
            if (depth < 0) return false;
        } else if (kd == Tok::Comma && depth == 0) {
            break;
        }
    }
    if (k == start || toks_[k - 1].kind != Tok::Ellipsis) {
        if (!dots) no_pattern_at_.mark(start, k);
        return false;
    }
    PatternPacks pp;
    int pn = pattern_packs(start, k - 1, pp, true);
    if (pn == -2 && soft_depth) fatal(toks_[start].loc(), "packs expanded together have different lengths");
    if (pn < 0) return false;
    usize n = usize(pn);
    Override packs(pattern_packs_, &pp.packs);
    for (usize i = 0; i < n; ++i) {
        usize rmark = renamed_toks_.size();
        pos_ = start;
        push_scope();
        bind_pattern_elem(pp, i);
        if (value) {
            bool sv = no_gt_;
            no_gt_ = true;
            Func* sv_fn = fn_;
            if (!fn_) fn_ = global_init_func();
            bool sv_lazy = exchange(decl_types_lazy_, false);
            Expr* e = conditional();
            decl_types_lazy_ = sv_lazy;
            fn_ = sv_fn;
            no_gt_ = sv;
            pop_scope();
            undo_renames(rmark);
            if (!is(Tok::Ellipsis)) fatal(peek().loc(), "expected '...' after a pack expansion pattern");
            if (e->ty->is_class()) {
                v.push_back({nullptr, 0, nttp_object(Types::unqual(e->ty), e, e->loc)});
                continue;
            }
#if FTLC_CUDA
            if (Func* f = constant_function(e)) {
                v.push_back({nullptr, i64(reinterpret_cast<uptr>(f))});
                v.back().set_fn(f);
                f->referenced = true;
                continue;
            }
#endif
            if (!in_pattern_ && !reads_dependent(e)) {
#if !FTLC_CUDA
                Expr* fe = e->kind == ExprKind::AddrOf ? e->a : e;
                Func* f = fe->kind == ExprKind::FuncRef && !fe->fn->next_overload ? fe->fn : nullptr;
                if (fe->kind == ExprKind::Int && fe->ival > 0 && fe->ty->is_ptr() && !fe->ty->mem_of
                    && fe->ty->base->kind == TypeKind::Func)
                    f = func_of_id(fe->ival);
                if (f) {
                    v.push_back({nullptr, i64(reinterpret_cast<uptr>(f))});
                    v.back().set_fn(f);
                    f->referenced = true;
                    continue;
                }
#endif
                if (Var* g = int_constant(e) ? nullptr : nttp_address_or_float_global(td, v.size(), e, start)) {
                    v.push_back({nullptr, 0, g});
                    v.back().ref = g == e->var && !g->nttp;
                    continue;
                }
                if (Type* et = Types::unqual(e->ty); et->nullp || (et->is_ptr() && !et->mem_of)) {
                    v.push_back({nullptr, const_int(e)});
                    v.back().vty = et;
                    continue;
                }
            }
            v.push_back({nullptr, const_int(e)});
            if (Type* et = Types::unqual(e->ty); et->is_enum
                || (tp && tp->type_pos && toks_[tp->type_pos].kind == Tok::KwAuto && et != int_type && et->is_integer()))
                v.back().vty = et;
            continue;
        }
        saw_ellipsis_ = false;
        bool sv_targ = exchange(in_type_arg_, in_type_arg_ || in_runtime());
        Type* t = type_name();
        in_type_arg_ = sv_targ;
        saw_ellipsis_ = false;
        pop_scope();
        undo_renames(rmark);
        v.push_back({t, 0});
    }
    pos_ = k;
    return true;
}

int Parser::pattern_packs(usize from, usize to, PatternPacks& p, bool whole) {
    int fn_n = -1;
    Vec<Pair<usize, usize>> inner;
    inner_expansions(from, to, inner);
    usize ii = 0;
    for (usize j = from; j < to; ++j) {
        if (ii < inner.size() && j >= inner[ii].first) {
            j = inner[ii++].second;
            continue;
        }
        if (toks_[j].kind == Tok::KwSizeof && toks_[j + 1].kind == Tok::Ellipsis) {
            j += toks_[j + 2].kind == Tok::LParen ? 4 : 2;
            continue;
        }
        if (!pack_names_.empty() && toks_[j].kind == Tok::Ident && pack_names_.contains(toks_[j].sym)
            && toks_[j - 1].kind != Tok::ColonColon) {
            if (int c = param_pack_size(toks_[j].sym); c >= 0) {
                if (fn_n >= 0 && c != fn_n) return -3;
                fn_n = c;
                p.fpacks.push_back({j, toks_[j].sym});
                continue;
            }
        }
        Type* t = unexpanded_pack_at(j);
        if (t && none_of(p.packs, [&](auto& q) { return q.first == toks_[j].sym; }))
            p.packs.push_back({toks_[j].sym, t});
    }
    if (p.packs.empty() && p.fpacks.empty()) return -1;
    usize n = p.packs.empty() ? usize(fn_n) : p.packs[0].second->params.size();
    for (auto& [sy, pk] : p.packs)
        if (pk->params.size() != n) return -2;
    for (auto& [a, b] : inner)
        for (usize j = a; whole && j <= b; ++j)
            if (toks_[j].kind == Tok::Ident
                && any_of(p.packs, [&](auto& q) { return q.first == toks_[j].sym; }))
                p.whole.push_back({j, interner().intern("__ftl_outer_" + String(interner().name(toks_[j].sym)))});
    return fn_n >= 0 && usize(fn_n) != n ? -3 : int(n);
}

void Parser::bind_pattern_elem(const PatternPacks& p, usize i) {
    for (auto& [j, sy] : p.fpacks) {
        renamed_toks_.push_back({j, sy});
        toks_[j].sym = pack_elem_sym(sy, int(i));
    }
    for (auto& [j, sy] : p.whole) {
        for (auto& [psy, pk] : p.packs)
            if (psy == toks_[j].sym) declare(sy, EntryKind::Type, pk, 0, {});
        renamed_toks_.push_back({j, toks_[j].sym});
        toks_[j].sym = sy;
    }
    for (auto& [sy, pk] : p.packs) declare_pack_elem(sy, pk->params[i]);
}

[[gnu::always_inline]] static const TParamDef* tparam_at(const TemplateDef* o, usize i) {
    for (usize k = 0; k < o->params.size() && k <= i; ++k)
        if (o->params[k].is_pack) return &o->params[k];
    return i < o->params.size() ? &o->params[i] : nullptr;
}

static Type* nttp_int_only(Type* t) {
    if (!t) return nullptr;
    t = Types::unqual(t);
    return t->is_integer() && t != int_type && t->kind != TypeKind::TParam ? t : nullptr;
}

Vec<TArg> Parser::parse_template_arg_list(TemplateDef* td_in, const Vec<TemplateDef*>* overloads, const TArg* first) {
    usize name_at = pos_ - 1;
    expect(Tok::Lt);
    auto overloads_agree_on_kind_at = [&](usize i) -> TemplateDef* {
        int kind = -1;
        TemplateDef* has = nullptr;
        auto check = [&](TemplateDef* o) {
            const TParamDef* pp = tparam_at(o, i);
            if (!pp) return true;
            const TParamDef& p = *pp;
            int k = p.is_template ? 2 : p.is_type ? 1 : 0;
            if (kind >= 0 && k != kind) return false;
            kind = k;
            if (!has) has = o;
            return true;
        };
        if (overloads) {
            for (TemplateDef* o : *overloads)
                if (!o->is_class && !check(o)) return nullptr;
        } else if (td_in && !td_in->is_class)
            for (TemplateDef* o = td_in; o; o = o->next)
                if (!check(o)) return nullptr;
        return td_in && i >= td_in->params.size() && has ? has : td_in;
    };
    bool one = !overloads && (!td_in || td_in->is_class);
    Vec<TArg> v;
    if (first) v.push_back(*first);
    if (!is(Tok::Gt) && !is(Tok::Shr)) {
        if (td_in && !td_in->params.empty()) v.reserve(td_in->params.size());
        do {
            TemplateDef* td = one ? td_in : overloads_agree_on_kind_at(v.size());
            if (!one && (is(Tok::StrLit) || is(Tok::LBrace))
                && (!td || (!td->is_class && !nttp_class_type(td, v.size())))) {
                auto has_class = [&](TemplateDef* o) { return !o->is_class && nttp_class_type(o, v.size()); };
                if (overloads) {
                    for (TemplateDef* o : *overloads)
                        if (has_class(o)) td = o;
                } else
                    for (TemplateDef* o = td_in; o; o = o->next)
                        if (has_class(o)) td = o;
            }
            const TParamDef* tp = td ? tparam_at(td, v.size()) : nullptr;
            bool type_param = tp ? tp->is_type : is_type_start(0);
            const Entry* te = tp && td->ttp_index >= 0 && !td->ttp_exact && is(Tok::Ident)
                    && peek(1).kind != Tok::ColonColon ? lookup(peek().sym) : nullptr;
            if (cxx() && (!tp || (te && te->kind == EntryKind::Template))) {
                usize at = pos_;
                TemplateDef* bare = template_name_arg();
                if (bare && (is(Tok::Comma) || is(Tok::Gt) || is(Tok::Shr))) {
                    TArg a;
                    a.set_tt(bare);
                    v.push_back(a);
                    continue;
                }
                pos_ = at;
            }
            if (!tp && type_param && cxx()) {
                usize at = pos_;
                Tok after = Tok::Eof;
                softly([&] {
                    type_name();
                    after = peek().kind;
                    return true;
                });
                pos_ = at;
                type_param = after == Tok::Comma || after == Tok::Gt || after == Tok::Shr || after == Tok::Ellipsis;
                if (type_param && is(Tok::Ident) && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident)
                    if (const Entry* e = lookup(peek().sym); e && e->kind == EntryKind::Type
                        && static_cast<Type*>(e->p)->is_enum)
                        type_param = false;
            }
            bool tt_param = tp && tp->is_template;
            Type* tpk = nullptr;
            if (tt_param && is(Tok::Ident) && peek(1).kind == Tok::Ellipsis)
                if (const Entry* e = lookup(peek().sym); e && e->kind == EntryKind::Type) {
                    Type* t = static_cast<Type*>(e->p);
                    if (t->kind == TypeKind::TParam && t->pack && !t->ntv) tpk = t;
                }
            if (tpk) {
                pos_ += 2;
                if (tpk->count == Type::unknown_count) {
                    for (Type* el : tpk->params) {
                        if (el->kind != TypeKind::Void || !el->tmpl) fatal(peek().loc(), "expected a pack of templates");
                        TArg a;
                        a.set_tt(el->tmpl);
                        v.push_back(a);
                    }
                } else {
                    v.push_back({tpk, 0});
                }
            } else if (tt_param) {
                TemplateDef* t = template_name_arg();
                if (!t && in_pattern_ && (is(Tok::KwTypename) || is(Tok::Ident))) {
                    for (int d = 0; !is(Tok::Eof); next()) {
                        if (d == 0 && (is(Tok::Comma) || is(Tok::Gt) || is(Tok::Shr))) break;
                        d += is(Tok::Lt) || is(Tok::LParen) ? 1 : is(Tok::Gt) || is(Tok::RParen) ? -1 : 0;
                    }
                    v.push_back(TArg{});
                    continue;
                }
                if (!t) fatal(peek().loc(), "expected a template name (template template argument)");
                TArg a;
                a.set_tt(t);
                v.push_back(a);
            } else if (Type* lt = type_param ? lone_type_id() : nullptr) {
                saw_ellipsis_ = false;
                v.push_back({lt, 0});
            } else if (type_param && expand_pattern_arg(v)) {
                tree_lossy_ = true;
            } else if (type_param) {
                saw_ellipsis_ = false;
                bool sv_targ = exchange(in_type_arg_, true);
                bool sv_lazy = exchange(decl_types_lazy_, decl_types_lazy_ || !in_runtime());
                usize from = pos_;
                Type* t = type_name();
                decl_types_lazy_ = sv_lazy;
                in_type_arg_ = sv_targ;
#if FTLC_CUDA
                if (t && has_vla(t) && !sfinae_fails())
                    fatal(toks_[from].loc(), "a variable-length array cannot be a template argument");
#endif
                bool ell = accept(Tok::Ellipsis) || saw_ellipsis_;
                saw_ellipsis_ = false;
                Type* pk = ell ? find_pack(t) : nullptr;
                tree_lossy_ |= ell && pk != t;
                if (ell && !pk && t && (t->kind != TypeKind::Dep || t->tmpl))
                    if (Type* epk = pattern_pack(from, toks_[pos_ - 1].kind == Tok::Ellipsis ? pos_ - 1 : pos_);
                        epk && epk->count >= 0) {
                        Type* stand = dep_type();
                        stand->base = pk = epk;
                        stand->count = pattern_pack_marker;
                        stand->size = 8;
                        stand->params.push_back(t);
                        t = stand;
                    }
                if (pk && pk->count == Type::unknown_count) {
                    for (Type* el : pk->params) {
                        if (t == pk && el->kind == TypeKind::Void && el->tmpl) {
                            TArg a;
                            a.set_tt(el->tmpl);
                            v.push_back(a);
                        } else {
                            v.push_back({subst_pack(t, pk, el), 0});
                        }
                    }
                } else {
                    v.push_back({t, 0});
                }
            } else if (is_ident(sym_integer_pack_) && peek(1).kind == Tok::LParen) {
                next();
                next();
                Expr* ne = assignment();
                i64 n = const_int(ne);
                expect(Tok::RParen);
                expect(Tok::Ellipsis);
                if (const Expr* ph = vph_expr(ne)) {
                    v.push_back({nullptr, ph->ival});
                    v.back().vph = ph->vph();
                } else
                    for (i64 i = 0; i < n; ++i) v.push_back({nullptr, i});
            } else if (Type* pk = is(Tok::Ident) && peek(1).kind == Tok::Ellipsis
                                  && !(lex_options.cxx26 && peek(2).kind == Tok::LBrack) ? value_pack(peek().sym) : nullptr) {
                next();
                next();
                if (pk->count == Type::unknown_count) {
#if FTLC_CUDA
                    const bool typed = td && (one || nttp_types_agree(td_in, overloads, v.size()));
#endif
                    for (Type* el : pk->params) {
#if FTLC_CUDA
                        const TParamDef* to = typed ? tparam_at(td, v.size()) : nullptr;
#endif
                        if (is_pack_param(el)) {
                            v.push_back({el, 0});
                            continue;
                        }
                        v.push_back({nullptr, el->count, el->nt_obj()});
                        v.back().vph = el->vph;
                        v.back().vty = el->base;
                        if (Func* f = el->nt_fn()) v.back().set_fn(f);
                        v.back().ref_param = el->nt_ref;
#if FTLC_CUDA
                        const bool integer = el->ntv && !el->nt_obj() && !el->nt_fn() && !el->vph;
                        if (Type* dt = integer ? nttp_given_int(td, to, v) : nullptr) {
                            nttp_convert(v.back(), dt);
                            if (dt == int_type) v.back().vty = nullptr;
                        }
#endif
                    }
                } else {
                    v.push_back({pk, 0});
                }
            } else if (Type* vp = is(Tok::Ident) && !type_param && (peek(1).kind == Tok::Comma || peek(1).kind == Tok::Gt || peek(1).kind == Tok::Shr)
                           ? value_pack(peek().sym) : nullptr; vp && vp->count >= 0) {
                next();
                v.push_back({nullptr, value_param(usize(vp->count))});
                v.back().vph = 1;
            } else if (Type* ct = nttp_class_type(td, v.size()); ct && expand_pattern_arg(v, true, tp, false, td)) {
            } else if (ct) {
                bool sv_lazy = exchange(decl_types_lazy_, false);
                complete_grown(ct);
                bool sv = no_gt_;
                no_gt_ = true;
                SrcLoc loc = peek().loc();
                Func* sv_fn = fn_;
                if (!fn_) fn_ = global_init_func();
                Expr* e = is(Tok::LBrace) ? initializer() : conditional();
                fn_ = sv_fn;
                no_gt_ = sv;
                if (e->vph()) {
                    v.push_back({nullptr, e->ival});
                    v.back().vph = e->vph();
                }
                else if (i64 iv; is_ctad_placeholder(ct) && e->kind != ExprKind::InitList && e->ty->is_integer()
                         && constant_int(e, &iv)) {
                    Var* obj = nullptr;
                    if (!softly([&] { return (obj = nttp_object(ct, e, loc)) != nullptr; })) obj = nullptr;
                    if (obj) v.push_back({nullptr, 0, obj});
                    else v.push_back({nullptr, iv});
                }
                else v.push_back({nullptr, 0, nttp_object(ct, e, loc)});
                decl_types_lazy_ = sv_lazy;
            } else if (expand_pattern_arg(v, true, tp, false, td)) {
            } else {
                bool sv = no_gt_;
                no_gt_ = true;
                Func* sv_fn = fn_;
                if (!fn_) fn_ = global_init_func();
                bool sv_lazy = exchange(decl_types_lazy_, false);
                usize arg_at = pos_;
                Expr* e = conditional();
                decl_types_lazy_ = sv_lazy;
                fn_ = sv_fn;
                no_gt_ = sv;
#if !FTLC_CUDA
                Expr* fe = e->kind == ExprKind::AddrOf ? e->a : e;
#endif
#if !FTLC_CUDA
                if (fe->kind == ExprKind::Deref && fe->ty->kind == TypeKind::Func)
                    for (fe = fe->a; fe->kind == ExprKind::Cast && fe->a->ty->is_ptr();) fe = fe->a;
                Func* afn = fe->kind == ExprKind::FuncRef ? fe->fn : nullptr;
                auto fn_of_id = [&](i64 id) {
                    for (auto& [f, fid] : func_ids_)
                        if (fid == id) afn = f;
                };
#endif
#if !FTLC_CUDA
                if (fe->kind == ExprKind::Int && fe->ival > 0 && fe->ty->is_ptr() && !fe->ty->mem_of
                    && fe->ty->base->kind == TypeKind::Func)
                    fn_of_id(fe->ival);
#endif
#if !FTLC_CUDA
                if (i64 id = 0; !afn && !in_pattern_ && fe->kind != ExprKind::Int && fe->ty->is_ptr() && !fe->ty->mem_of
                    && fe->ty->base->kind == TypeKind::Func && !reads_dependent(fe) && const_eval(fe, &id) && id > 0)
                    fn_of_id(id);
#endif
#if FTLC_CUDA
                Expr* fe = nullptr;
                Func* afn = constant_function(e, &fe);
#endif
                if (afn && fe->kind == ExprKind::FuncRef && td && tp && !tp->is_pack && !in_pattern_
#if FTLC_CUDA
                    && (names_several(fe) || template_refs_.contains(afn) || mixed_refs_.contains(fe))) {
#else
                    && (afn->next_overload || template_refs_.contains(afn) || mixed_refs_.contains(fe) || overload_refs_.contains(fe))) {
#endif
                    Type* pt = nullptr;
                    usize ti = usize(tp - td->params.data());
                    softly([&] { return (pt = nttp_param_type(td, v, ti, true)) != nullptr; });
                    if (pt && (pt->kind == TypeKind::Ptr || pt->kind == TypeKind::Ref) && pt->base->kind == TypeKind::Func) {
                        Expr* a = nullptr;
                        softly([&] { return (a = cast_full(fe, ptr(pt->base), false)) != nullptr; });
#if FTLC_CUDA
                        if (a && a->kind == ExprKind::Int)
                            if (Func* f = function_of_id(a->ival)) afn = f;
#else
                        if (a && a->kind == ExprKind::Int && a->ival > 0) fn_of_id(a->ival);
#endif
                    }
                }
                if (!mfp_overloads_.empty() && td && tp && !tp->is_pack && !in_pattern_ && mfp_overloads_.contains(e)) {
                    Type* pt = nullptr;
                    softly([&] { return (pt = nttp_param_type(td, v, usize(tp - td->params.data()), true)) != nullptr; });
                    if (pt && (pt->mem_of || (pt->is_ptr() && pt->base->kind == TypeKind::Func))) e = resolve_member_fn_pointer(e, pt);
#if FTLC_CUDA
                    if (!e->ty->mem_of && e->kind == ExprKind::Int)
                        if (Func* f = function_of_id(e->ival)) afn = f;
#else
                    if (!e->ty->mem_of && e->kind == ExprKind::Int && e->ival > 0) fn_of_id(e->ival);
#endif
                }
                if (Type* et = Types::unqual(e->ty); td && tp && !tp->is_pack && !in_pattern_ && !in_runtime()
                    && (et->is_float() || scoped_enum(et)) && !reads_dependent(e)
                    && (td->is_class || td->is_var || (!td->next && (!overloads || overloads->size() < 2)))) {
                    Type* pt = nullptr;
                    usize ti = usize(tp - td->params.data());
                    softly([&] { return (pt = nttp_param_type(td, v, ti, true)) != nullptr; });
                    if (pt && !is_dependent(pt) && (pt = Types::unqual(pt)) && (pt->is_integer() || pt->is_float())
                        && !same_type(pt, et)) {
                        if (sfinae_) sfinae_fail_ = true;
                        else
                            fatal(e->loc, "conversion from '{}' to '{}' in a converted constant expression",
                                  Types::display(et), Types::display(pt));
                    }
                }
                if (afn) {
                    Type* pt = nullptr;
                    if (settle_nx(afn); afn->is_noexcept && td && tp && !tp->is_pack && !in_pattern_)
                        softly([&] { return (pt = nttp_param_type(td, v, usize(tp - td->params.data()), true)) != nullptr; });
                    v.push_back({nullptr, i64(reinterpret_cast<uptr>(afn))});
                    v.back().fn_throws = pt && (pt->kind == TypeKind::Ptr || pt->kind == TypeKind::Ref)
                        && pt->base->kind == TypeKind::Func && !pt->base->nx;
                    v.back().set_fn(afn);
                    afn->referenced = true;
                    u8 rp = 0;
                    nttp_address_or_float_global(td, v.size() - 1, e, arg_at, &rp);
                    v.back().ref_param = rp;
                } else if (u8 rp = 0; Var* g = int_constant(e) && !verify_memos()
                               ? nullptr : nttp_address_or_float_global(td, v.size(), e, arg_at, &rp)) {
                    if (int_constant(e)) fatal(e->loc, "internal: a global bound to an integer constant");
                    usize ti = td && tp ? usize(tp - td->params.data()) : 0;
                    if (Type* pt = nullptr; tp && !tp->is_pack && !in_pattern_ && !rp && g->nttp && g->ty->is_ptr()
                        && g->crelocs().size() == 1 && tp->type_pos && toks_[tp->type_pos].kind != Tok::KwAuto
                        && softly([&] { return (pt = nttp_param_type(td, v, ti, true)) != nullptr; })
                        && pt->is_ptr() && !is_dependent(pt) && !same_type(pt, g->ty)) {
                        if (!qual_converts(g->ty, pt))
                            fatal(e->loc, "conversion from '{}' to '{}' in a converted constant expression",
                                  Types::display(g->ty), Types::display(pt));
                        g = nttp_global(pt, g->crelocs()[0].target, g->crelocs()[0].addend), g->nttp = true;
                    }
                    v.push_back({nullptr, 0, g});
                    v.back().ref = (g == e->var && !(g->nttp && !rp))
                        || (rp && g->ty->kind != TypeKind::Ref && !g->nttp);
                    v.back().ref_param = rp;
#if !FTLC_CUDA
                } else if (Type* it = e->ty->is_class() && tp && !tp->is_pack ? nttp_declared_int(td, tp) : nullptr;
                           it && !in_pattern_ && !reads_dependent(e)) {
#endif
#if FTLC_CUDA
#else
                    Expr* c = nullptr;
                    softly([&] { return (c = user_conversion(e, it)) != nullptr; });
                    i64 x = 0;
                    if (!c || !constant_int(c, &x)) fatal(e->loc, "template argument is not a constant expression");
                    if (c->kind == ExprKind::Cast) class_arg_narrowing(c, x, it);
                    v.push_back({nullptr, x});
                    type_value_arg(td, tp, v.back());
#endif
                } else if (e->ty->is_class()) {
#if FTLC_CUDA
                    v.push_back(class_value_arg(td, tp, e));
#else
                    v.push_back({nullptr, 0, nttp_object(Types::unqual(e->ty), e, peek().loc())});
#endif
                } else if (i64 x; (in_pattern_ && (is(Tok::Ellipsis) || !softly([&] { return constant_int(e, &x); }) || names_value_param(e)))
                           || reads_dependent(e)) {
                    v.push_back({nullptr, dependent_value});
                    v.back().vph = 2;
                    accept(Tok::Ellipsis);
                } else {
                    if (i64 x; e->ty->is_ptr() && !constant_int(e, &x)) {
                        ConstVal c = const_value(e);
                        if (c.kind != ConstVal::Int || c.i) fatal(e->loc, "template argument is not a constant expression");
                        e = int_lit(c.i, e->ty, e->loc);
                    }
                    v.push_back({nullptr, const_int(e)});
                    if (const Expr* ph = vph_expr(e)) v.back().value = ph->ival, v.back().vph = ph->vph();
                    if (Type* et = Types::unqual(e->ty); tp && tp->type_pos && et != int_type
                                                         && (et->is_integer() || et->mem_of || et->kind == TypeKind::Ptr)
                                                         && (toks_[tp->type_pos].kind == Tok::KwAuto || et->mem_of
                                                             || (toks_[tp->type_pos].kind == Tok::Ident
                                                                 && toks_[tp->type_pos + 2].kind == Tok::KwAuto
                                                                 && toks_[tp->type_pos].sym == S_decltype)))
                        v.back().vty = et;
                    if (Type* pt = nullptr; v.back().vty && v.back().vty->mem_of && td && !in_pattern_ && !tp->is_pack
                        && toks_[tp->type_pos].kind != Tok::KwAuto && toks_[tp->type_pos].sym != S_decltype
                        && softly([&] { return (pt = nttp_param_type(td, v, usize(tp - td->params.data()), true)) != nullptr; })
                        && pt->mem_of && !is_dependent(pt)) {
                        bool fits = same_or_drops_nx(v.back().vty, Types::unqual(pt));
                        bool several = overloads ? overloads->size() > 1 : !td->is_class && !td->is_var && td->next;
                        if (!fits && !several) {
                            if (!sfinae_)
                                fatal(e->loc, "conversion from '{}' to '{}' in a converted constant expression",
                                      Types::display(v.back().vty), Types::display(pt));
                            sfinae_fail_ = true;
                        }
                        if (fits || !several) v.back().vty = Types::unqual(pt);
                    }
                    if (Type* et = Types::unqual(e->ty); !tp && et != int_type && (et->is_integer() || et->mem_of)
                                                         && !v.back().vph)
                        v.back().vty = et;
                    usize ti = td && tp ? usize(tp - td->params.data()) : 0;
                    auto same_type_in = [&](TemplateDef* o, Type* dt) {
                        const TParamDef* p = tparam_at(o, ti);
                        Type* t = nullptr;
                        return o == td || o->is_class || !p
                            || (!p->is_type && !p->is_template && !p->is_pack
                                && softly([&] { return (t = nttp_param_type(o, v, ti, true)); }) && same_type(t, dt));
                    };
                    auto overloads_agree_on = [&](Type* dt) {
                        if (overloads) return std::ranges::all_of(*overloads, [&](TemplateDef* o) { return same_type_in(o, dt); });
                        for (TemplateDef* o = td; o; o = o->next)
                            if (!same_type_in(o, dt)) return false;
                        return true;
                    };
                    if (Type *dt = nullptr, *et = Types::unqual(e->ty); td && tp && !tp->is_pack && !in_pattern_
                        && (et->nullp || et->kind == TypeKind::Ptr) && !v.back().value && !v.back().vty
                        && softly([&] { return (dt = nttp_param_type(td, v, ti, true)); })
                        && (dt->kind == TypeKind::Ptr || dt->mem_of)
                        && (td->is_class || td->is_var || overloads_agree_on(dt)))
                        v.back().vty = dt;
                    auto convert = [&](auto&& conv, bool every = true) {
                        i64 before = v.back().value;
                        conv();
                        bool narrows = v.back().vty && v.back().value != before && Types::unqual(e->ty)->is_integer();
                        if (narrows && sfinae_ && !every) sfinae_fail_ = true;
                        else if (narrows && !in_runtime() && !in_template_code()) {
                            if (sfinae_) sfinae_fail_ = true;
                            else if (every || (!overloads && (!td_in || td_in->is_class || !td_in->next)))
                                fatal(e->loc, "narrowing conversion of '%lld' from '%s' to '%s' in a template argument",
                                      static_cast<long long>(before), Types::display(e->ty).c_str(),
                                      Types::display(v.back().vty).c_str());
                        }
                    };
                    if (nttp_types_agree(td_in, overloads, v.size() - 1)) {
                        TArg& a = v.back();
                        if (!a.ty && !a.obj() && !a.fn() && !a.tt() && !a.vty && !a.vph)
                            convert([&] {
                                type_value_arg(td, tp, a);
                                if (!a.vty && a.value != i32(a.value) && nttp_declared_int(td, tp))
                                    nttp_convert(a, int_type);
                            });
#if FTLC_CUDA
                    } else if (Type* et = Types::unqual(e->ty); et->is_enum && !v.back().vty) {
#else
                    } else if (Type* et = Types::unqual(e->ty); scoped_enum(et) && !v.back().vty) {
#endif
                        v.back().vty = et;
                    }
                    auto ends = [&](usize j) { Tok t = toks_[j].kind; return t == Tok::Comma || t == Tok::Gt || t == Tok::Assign; };
                    if (Tok k = tp && tp->type_pos ? toks_[tp->type_pos].kind : Tok::Eof;
                        (k == Tok::KwDouble || k == Tok::KwFloat) && Types::unqual(e->ty)->is_integer() && !in_runtime()
                        && !v.back().vph && !reads_dependent(e)
                        && (ends(tp->type_pos + 1) || (toks_[tp->type_pos + 1].kind == Tok::Ident && ends(tp->type_pos + 2)))) {
                        if (sfinae_) sfinae_fail_ = true;
                        else
                            fatal(e->loc, "conversion from '{}' to '{}' in a converted constant expression",
                                  Types::display(e->ty), k == Tok::KwDouble ? "double" : "float");
                    }
                    if (tp && tp->type_pos && toks_[tp->type_pos].kind == Tok::Ident && !v.back().vty)
                        for (usize j = 0; j < td->params.size() && j < v.size() - 1; ++j)
                            if (td->params[j].is_type && !td->params[j].is_pack
                                && td->params[j].sym == toks_[tp->type_pos].sym && v[j].ty) {
                                Type* bt = Types::unqual(v[j].ty);
                                Type* from = Types::unqual(e->ty);
                                if (sfinae_ && bt->is_integer() && !bt->is_enum && from != bt
                                    && (scoped_enum(from)
                                        || (bt == int_type && from->is_integer()
                                            && v.back().value != i32(v.back().value))))
                                    sfinae_fail_ = true;
                                if (bt->is_integer() && bt != int_type) convert([&] { nttp_convert(v.back(), bt); }, false);
                            }
                    if (usize ti = v.size() - 1; tp && tp->type_pos && !tp->is_pack && ti < td->params.size()
                        && tp == &td->params[ti] && !v.back().vty
                        && toks_[tp->type_pos + 1].sym != tp->sym
                        && !v.back().vph && !in_pattern_ && nttp_type_names_earlier_param(td, ti)
                        && std::none_of(v.begin(), v.end() - 1, [](const TArg& g) { return is_dependent(g.ty) || g.vph; })) {
                        Type* pt = nullptr;
                        softly([&] { return (pt = nttp_param_type(td, v, ti)) != nullptr; });
                        if ((pt = nttp_int_only(pt))) convert([&] { nttp_convert(v.back(), pt); }, false);
                    }
                }
            }
#if !FTLC_CUDA
        } while (accept(Tok::Comma));
#endif
#if FTLC_CUDA
        } while (accept(Tok::Comma) && !(Cuda::on() && (is(Tok::Gt) || is(Tok::Shr))));
#endif
        TemplateDef* td = one ? td_in : overloads_agree_on_kind_at(0);
        const TParamDef* tp = nullptr;
        for (usize i = 0; td && i < v.size(); ++i) {
            tp = tp && tp->is_pack ? tp : i < td->params.size() ? &td->params[i] : nullptr;
            if (tp && !tp->is_type && !tp->is_template && tp->is_pack)
                type_value_arg(td, tp, v[i]);
            if (!tp || tp->is_type || tp->is_template || !tp->type_pos || v[i].ty || v[i].obj() || v[i].fn() || v[i].vty
                || v[i].vph || toks_[tp->type_pos].kind != Tok::Ident || toks_[tp->type_pos + 1].kind == Tok::ColonColon)
                continue;
            for (usize j = 0; j < td->params.size() && j < v.size(); ++j)
                if (td->params[j].is_type && !td->params[j].is_pack && td->params[j].sym == toks_[tp->type_pos].sym
                    && v[j].ty)
                    if (Type* bt = Types::unqual(v[j].ty); bt->is_integer() && bt != int_type)
                        v[i].vty = bt;
            if (tp->is_pack && td->owner && td->owner->is_struct() && td->owner->sd)
                for (auto& [s, b] : instance_bindings(td->owner))
                    if (usize k = i - usize(tp - td->params.data());
                        s == toks_[tp->type_pos].sym && b.ty && b.ty->pack && k < b.ty->params.size())
                        if (Type* bt = Types::unqual(b.ty->params[k]); bt != int_type && (bt->is_integer() || bt->is_enum))
                            v[i].vty = bt;
        }
    }
    if (!typedef_aligned_.empty())
        for (TArg& a : v)
            if (auto it = a.ty ? typedef_aligned_.find(a.ty) : typedef_aligned_.end(); it != typedef_aligned_.end()) a.ty = it->second;
    close_angle();
    targ_name_at_ = name_at, targ_end_ = pos_;
    return v;
}

bool Parser::skip_dependent_tparam_type(TemplateDef* td) {
    usize k = pos_;
    bool dep = false;
    auto is_tparam = [&](u32 sym) {
        return any_of(td->params, [&](const TParamDef& q) { return !q.is_template && q.sym == sym; });
    };
    auto past_parens = [&](usize n) {
        for (int p = 0; toks_[n].kind != Tok::Eof; ++n) {
            if (toks_[n].kind == Tok::Ident && is_tparam(toks_[n].sym)) dep = true;
            if (toks_[n].kind == Tok::LParen) ++p;
            if (toks_[n].kind == Tok::RParen && --p == 0) break;
        }
        return n;
    };
    if (is_ident(S_decltype) && toks_[k + 1].kind == Tok::LParen) {
        usize n = past_parens(k + 1);
        if (!dep || toks_[n].kind == Tok::Eof) return false;
        pos_ = n + 1;
        return true;
    }
    if (toks_[k].kind == Tok::KwTypename) ++k;
    if (toks_[k].kind == Tok::ColonColon) ++k;
    while (toks_[k].kind == Tok::Ident) {
        usize n = k + 1;
        if (toks_[n].kind == Tok::Lt) {
            int d = 0;
            for (; toks_[n].kind != Tok::Eof && toks_[n].kind != Tok::Semi && toks_[n].kind != Tok::LBrace; ++n) {
                if (toks_[n].kind == Tok::Ident && is_tparam(toks_[n].sym)) dep = true;
                if (toks_[n].kind == Tok::LParen) {
                    n = past_parens(n);
                    if (toks_[n].kind == Tok::Eof) break;
                    continue;
                }
                if (toks_[n].kind == Tok::Lt && (toks_[n - 1].kind != Tok::Ident || lt_compares(n, td)))
                    continue;
                d += angle_nesting(toks_[n].kind);
                if (d <= 0) break;
            }
            if (d > 0 || d < -1 || !dep) return false;
            if (d == -1) {
                pos_ = n;
                close_angle();
                return true;
            }
            ++n;
        }
        if (toks_[n].kind != Tok::ColonColon) {
            if (!dep) return false;
            pos_ = n;
            return true;
        }
        k = n + 1;
        if (toks_[k].kind == Tok::KwTemplate) ++k;
    }
    return false;
}

Type* Parser::nttp_int_type(TemplateDef* td, const TParamDef* tp) {
    if (!tp || tp->is_type || tp->is_template || !tp->type_pos) return nullptr;
    if (tp->int_ty_known) return tp->int_ty;
    tp->int_ty_known = true;
#if FTLC_CUDA
    Type* t = nttp_int_type_of(td, tp);
    tp->is_int = t && Types::unqual(t) == int_type;
    return tp->int_ty = nttp_int_only(t);
#else
    return tp->int_ty = nttp_int_type_of(td, tp);
#endif
}

bool Parser::nttp_types_agree(TemplateDef* td, const Vec<TemplateDef*>* overloads, usize i) {
    Type* first = nullptr;
    bool any = false, agree = true;
    auto check = [&](TemplateDef* o) {
        if (o->is_class || o->is_var) return;
        const TParamDef* p = tparam_at(o, i);
        if (!p || p->is_type || p->is_template) return;
        Type* t = nttp_int_type(o, p);
        if (any && t != first) agree = false;
        if (!any) first = t, any = true;
    };
    if (overloads) {
        for (TemplateDef* o : *overloads) check(o);
    } else if (td && !td->is_class) {
        for (TemplateDef* o = td; o; o = o->next) check(o);
    }
    return agree;
}

void Parser::type_value_arg(TemplateDef* td, const TParamDef* tp, TArg& a) {
#if FTLC_CUDA
    if (a.vty && a.vty->is_enum && !scoped_enum(a.vty))
        if (Type* t = nttp_declared_int(td, tp); t && !t->is_enum) a.vty = nullptr;
#endif
    if (a.ty || a.obj() || a.fn() || a.tt() || a.vty || a.vph) return;
    Type* dt = nttp_int_type(td, tp);
    if (!dt) return;
    nttp_convert(a, dt);
}

void Parser::nttp_convert(TArg& a, Type* dt) {
    a.vty = dt;
    if (a.vph) return;
    if (dt->kind == TypeKind::Bool) {
        a.value = a.value != 0;
    } else if (dt->size < 8) {
        u64 bits = u64(dt->size) * 8, u = u64(a.value) & ((1ULL << bits) - 1);
        a.value = !dt->is_unsigned() && (u >> (bits - 1)) ? i64(u | ~((1ULL << bits) - 1))
                                                          : static_cast<i64>(u);
    }
}

Type* Parser::nttp_declared_int(TemplateDef* td, const TParamDef* tp) {
    if (Type* t = nttp_int_type(td, tp)) return t;
#if FTLC_CUDA
    return tp && tp->is_int ? int_type : nullptr;
}

Type* Parser::nttp_given_int(TemplateDef* td, const TParamDef* tp, const Vec<TArg>& args) {
    if (Type* t = nttp_declared_int(td, tp)) return t;
    if (!tp || !tp->type_pos || toks_[tp->type_pos].kind != Tok::Ident) return nullptr;
    usize i = tparam_index(td, toks_[tp->type_pos].sym);
    Type* t = i < args.size() && !td->params[i].is_pack && args[i].ty ? Types::unqual(args[i].ty) : nullptr;
    return t && t->is_integer() ? t : nullptr;
#else
    return tp && tp->type_pos && toks_[tp->type_pos].kind == Tok::KwInt
            && (toks_[tp->type_pos + 1].kind == Tok::Ident || toks_[tp->type_pos + 1].kind == Tok::Ellipsis)
        ? int_type
        : nullptr;
#endif
}

Type* Parser::nttp_int_type_of(TemplateDef* td, const TParamDef* tp) {
    usize k = tp->type_pos, s = k;
    bool kw = true;
    for (;; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::KwConst || t == Tok::KwVolatile || (t >= Tok::KwInt && t <= Tok::KwSigned && t != Tok::KwVoid))
            continue;
        if (k == s || toks_[s].kind == Tok::KwConst) kw = k > s && toks_[k - 1].kind != Tok::KwConst;
        break;
    }
    Tok end = toks_[k].kind;
    Type* t = nullptr;
#if FTLC_CUDA
    const bool named = end == Tok::Ident && toks_[k + 1].kind != Tok::ColonColon;
    if (kw && k > s && (named || end == Tok::Ellipsis || end == Tok::Comma || end == Tok::Gt || end == Tok::Assign
                        || end == Tok::Shr)) {
#else
    if (kw && k > s && (end == Tok::Ident || end == Tok::Ellipsis || end == Tok::Comma || end == Tok::Gt
                        || end == Tok::Assign || end == Tok::Shr)) {
#endif
        usize sv = pos_;
        pos_ = s;
        t = type_name();
        pos_ = sv;
    } else if (k == s || (k == s + 1 && toks_[s].kind == Tok::KwConst)) {
        if (toks_[k].kind == Tok::KwTypename) return nttp_type_parsed(td, tp);
        if (toks_[k].kind != Tok::Ident && toks_[k].kind != Tok::ColonColon) return nullptr;
        if (toks_[k].kind == Tok::Ident && tparam_index(td, toks_[k].sym) != SIZE_MAX) return nullptr;
        if (td->owner && td->owner->is_struct()) return nttp_type_parsed(td, tp);
        SavedState st = save();
        push_floor_scope();
        cur_class_ = body_class_ = nullptr;
        pos_ = k;
        cur_ns_ = td->ns;
        usize qe;
        int q = qual_chain(0, &qe);
        k += qe;
        const Entry* e = toks_[k].kind == Tok::Ident && toks_[k + 1].kind != Tok::ColonColon
                             && toks_[k + 1].kind != Tok::Lt ? lookup_q(q, toks_[k].sym) : nullptr;
        usize n = past_qualifier_ids(k);
        if (Tok d = toks_[n + 1].kind;
            n > k && toks_[n].kind == Tok::Ident
            && (d == Tok::Ident || d == Tok::Ellipsis || d == Tok::Comma || d == Tok::Gt || d == Tok::Assign
                || d == Tok::Shr)
            && tparam_index(td, toks_[k].sym) == SIZE_MAX) {
            pos_ = s;
            softly([&] { return (t = type_name()) != nullptr; });
        }
        pop_scope();
        restore(st);
        if (!e && q == -1 && toks_[k].kind == Tok::Ident && toks_[k + 1].kind != Tok::ColonColon
            && toks_[k + 1].kind != Tok::Lt)
            e = lookup(toks_[k].sym);
        Tok d = toks_[k + 1].kind;
        if (!t && (!e || e->kind != EntryKind::Type
                   || !(d == Tok::Ident || d == Tok::Ellipsis || d == Tok::Comma || d == Tok::Gt || d == Tok::Assign
                        || d == Tok::Shr)))
            return nttp_type_parsed(td, tp);
        if (!t) t = static_cast<Type*>(e->p);
    }
#if FTLC_CUDA
    return t;
#else
    return nttp_int_only(t);
#endif
}

Type* Parser::nttp_type_parsed(TemplateDef* td, const TParamDef* tp) {
    usize i = usize(tp - td->params.data());
    if (i >= td->params.size()) return nullptr;
    int parens = 0, angles = 0;
    for (usize k = tp->type_pos; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Ident) {
            if (parens == 0 && angles == 0 && toks_[k].sym == tp->sym) break;
            for (const TParamDef& p : td->params)
                if (&p != tp && p.sym == toks_[k].sym) return nullptr;
        } else if (t == Tok::LParen || t == Tok::LBrack) {
            ++parens;
        } else if (t == Tok::RParen || t == Tok::RBrack) {
            if (--parens < 0) break;
        } else if (parens == 0) {
            if (t == Tok::Lt) ++angles;
            else if (t == Tok::Gt || t == Tok::Shr) angles -= t == Tok::Gt ? 1 : 2;
            if (angles < 0 || (angles == 0 && (t == Tok::Comma || t == Tok::Assign || t == Tok::Ellipsis))
                || t == Tok::Semi || t == Tok::LBrace)
                break;
        }
    }
    Type* t = nullptr;
    softly([&] { return (t = nttp_param_type(td, {}, i)) != nullptr; });
#if FTLC_CUDA
    return t;
#else
    return nttp_int_only(t);
#endif
}

Type* Parser::nttp_class_type(TemplateDef* td, usize i) {
    if (const TParamDef* tp = td ? tparam_at(td, i) : nullptr)
        i = usize(tp - td->params.data());
    if (!td || i >= td->params.size() || td->params[i].is_type || !td->params[i].type_pos) return nullptr;
    const TParamDef& p = td->params[i];
    if (!p.class_ty_known) p.class_ty = nttp_class_type_uncached(td, i), p.class_ty_known = true;
    return p.class_ty;
}
Type* Parser::nttp_class_type_uncached(TemplateDef* td, usize i) {
    usize k = td->params[i].type_pos;
    while (toks_[k].kind == Tok::KwConst || toks_[k].kind == Tok::KwConstexpr) ++k;
    usize k0 = k;
    if (toks_[k].kind != Tok::Ident && toks_[k].kind != Tok::ColonColon) return nullptr;
    if (toks_[k].kind == Tok::Ident && tparam_index(td, toks_[k].sym) != SIZE_MAX)
        return nullptr;
    usize sv_pos = pos_;
    u32 sv_ns = cur_ns_;
    pos_ = k;
    cur_ns_ = td->ns;
    usize qe;
    int q = qual_chain(0, &qe);
    k += qe;
    const Entry* e = toks_[k].kind == Tok::Ident && toks_[k + 1].kind != Tok::ColonColon ? lookup_q(q, toks_[k].sym)
                                                                                        : nullptr;
    pos_ = sv_pos;
    cur_ns_ = sv_ns;
    if (!e && q == -1 && toks_[k].kind == Tok::Ident) e = lookup(toks_[k].sym);
    if (!e) return nullptr;
    {
#if FTLC_CUDA
        usize d = toks_[k + 1].kind == Tok::Lt ? angle_end(k + 1, false, true) : k + 1;
#else
        usize d = toks_[k + 1].kind == Tok::Lt ? angle_end(k + 1) : k + 1;
#endif
        while (d && (toks_[d].kind == Tok::KwConst || toks_[d].kind == Tok::KwVolatile)) ++d;
        Tok dk = d ? toks_[d].kind : Tok::Eof;
        if (dk == Tok::Star || dk == Tok::Amp || dk == Tok::AmpAmp || dk == Tok::ColonColon || dk == Tok::LParen)
            return nullptr;
        if (dk == Tok::Ident && (toks_[d + 1].kind == Tok::ColonColon || toks_[d + 1].kind == Tok::Lt
                                 || toks_[d + 1].kind == Tok::LParen || toks_[d + 1].kind == Tok::LBrack))
            return nullptr;
    }
    if (e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class) {
        if (toks_[k + 1].kind == Tok::Lt) {
#if FTLC_CUDA
            for (usize j = k + 2, end = angle_end(k + 1, false, true); j < end; ++j)
#else
            for (usize j = k + 2, end = angle_end(k + 1); j < end; ++j)
#endif
                if (toks_[j].kind == Tok::Ident && tparam_index(td, toks_[j].sym) != SIZE_MAX) return nullptr;
            Type* t = nullptr;
            swap(pos_, k0), swap(cur_ns_, sv_ns);
            softly([&] { return (t = type_name()) != nullptr; });
            swap(pos_, k0), swap(cur_ns_, sv_ns);
            return t && t->is_class() ? Types::unqual(t) : nullptr;
        }
        return ctad_type(static_cast<TemplateDef*>(e->p));
    }
    if (Type* t = e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr; t && t->is_class() && !is_i128(t))
        return t;
    return nullptr;
}

Type* Parser::ctad_aggregate(TemplateDef* td, Vec<Expr*>& args_in, const CtadFixed* fixed) {
    if (td->params.empty()) return nullptr;
    Vec<Expr*> args = args_in;
    usize name_at = td->pos;
    while (toks_[name_at].kind != Tok::Eof && !(toks_[name_at].kind == Tok::Ident && toks_[name_at].sym == td->name))
        ++name_at;
    if (toks_[name_at].kind == Tok::Eof) return nullptr;
    auto word = [&](usize j, const char* w) { return toks_[j].kind == Tok::Ident && interner().name(toks_[j].sym) == w; };
    bool priv = toks_[name_at - 1].kind == Tok::KwClass;
    usize k = name_at + 1;
    while (toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Colon && toks_[k].kind != Tok::Eof) ++k;
    struct Elem {
        usize fs = 0, fe = 0, os = 0, oe = 0, bs = 0, be = 0, pe = 0;
    };
    Vec<Elem> fields;
    bool fresh_elems = false;
    if (toks_[k].kind == Tok::Colon) {
        for (++k;;) {
            bool bpriv = priv;
            for (;; ++k) {
                if (word(k, "virtual")) return nullptr;
                if (word(k, "public")) bpriv = false;
                else if (word(k, "private") || word(k, "protected")) bpriv = true;
                else break;
            }
            if (bpriv) return nullptr;
            usize s = k;
            for (int d = 0; toks_[k].kind != Tok::Eof; ++k) {
                Tok t = toks_[k].kind;
                if (t == Tok::Lt) {
                    usize e = angle_end(k);
                    if (!e) return nullptr;
                    k = e - 1;
                    continue;
                }
                if (d == 0 && (t == Tok::Comma || t == Tok::LBrace)) break;
                if (opens(t)) ++d;
                if (closes(t) && d) --d;
            }
            if (toks_[k].kind == Tok::Eof || k == s) return nullptr;
            fields.push_back({s, k, k, k});
            if (toks_[k].kind == Tok::LBrace) break;
            ++k;
        }
    }
    if (toks_[k].kind != Tok::LBrace) return nullptr;
    for (++k; toks_[k].kind != Tok::RBrace && toks_[k].kind != Tok::Eof;) {
        for (;;)
            if (word(k, "__ftl_no_unique_address")) ++k;
            else if (word(k, "alignas") && toks_[k + 1].kind == Tok::LParen) k = skip_group(toks_, k + 1);
            else break;
        usize s = k, name_end = 0, arr_at = 0, paren_name = 0;
        bool data = true, class_head = toks_[s].kind == Tok::KwStruct || toks_[s].kind == Tok::KwClass
                                       || toks_[s].kind == Tok::KwEnum || word(s, "union");
        int d = 0;
        for (;; ++k) {
            Tok t = toks_[k].kind;
            if (t == Tok::Eof) return nullptr;
            if (t == Tok::Ident && toks_[k].sym == S_operator && d == 0 && !name_end) data = false;
            if (t == Tok::LParen && d == 0 && !name_end && !paren_name && k > s
                && (toks_[k + 1].kind == Tok::Star || toks_[k + 1].kind == Tok::Amp || toks_[k + 1].kind == Tok::AmpAmp)) {
                usize c = skip_group(toks_, k) - 1;
                if (toks_[c].kind == Tok::RParen && toks_[c - 1].kind == Tok::Ident) {
                    paren_name = c - 1;
                    k = c;
                    continue;
                }
            }
            if (t == Tok::Lt && !name_end && toks_[k - 1].kind == Tok::Ident) {
                if (usize e = angle_end(k)) {
                    k = e - 1;
                    continue;
                }
            }
            if (d == 0 && !name_end && (t == Tok::Assign || t == Tok::LBrace || t == Tok::Comma || t == Tok::Semi
                                        || (t == Tok::Colon && k > s && !class_head)))
                name_end = k;
            if (t == Tok::LBrack && d == 0 && !name_end && k > s + 1
                && toks_[k - 1].kind == (arr_at ? Tok::RBrack : Tok::Ident)) {
                arr_at = arr_at ? arr_at : k;
                ++d;
            } else if (t == Tok::LParen || t == Tok::LBrack) {
                if (d == 0 && !name_end && !paren_name) data = false;
                ++d;
            } else if (t == Tok::RParen || t == Tok::RBrack) {
                --d;
            } else if (t == Tok::LBrace) {
                if (d == 0 && !data) {
                    k = closer(k);
                    if (toks_[k++].kind == Tok::Eof) return nullptr;
                    break;
                }
                ++d;
            } else if (t == Tok::RBrace) {
                --d;
            } else if (t == Tok::Semi && d == 0) {
                ++k;
                break;
            } else if (t == Tok::Colon && d == 0 && k == s + 1
                       && (word(s, "public") || word(s, "private") || word(s, "protected"))) {
                priv = !word(s, "public");
                ++k;
                data = false;
                break;
            }
        }
        {
            usize j = s;
            while (word(j, "explicit") || toks_[j].kind == Tok::KwInline || toks_[j].kind == Tok::KwConstexpr || word(j, "consteval")) {
                if (toks_[++j].kind == Tok::LParen) j = skip_group(toks_, j);
            }
            if (toks_[j].kind == Tok::Ident && toks_[j].sym == td->name) {
                usize q = toks_[j + 1].kind == Tok::Lt ? angle_end(j + 1) : j + 1;
                if (q && toks_[q].kind == Tok::LParen) return nullptr;
            }
            if (word(s, "virtual")) return nullptr;
        }
        Tok first = toks_[s].kind;
        if ((first == Tok::KwStruct || first == Tok::KwClass || word(s, "union")) && name_end
            && toks_[name_end].kind == Tok::LBrace) {
            usize e = closer(name_end);
            if (toks_[e + 1].kind == Tok::Semi) continue;
            if (priv) return nullptr;
            for (usize j = e + 1, b = 0; j < k; ++j) {
                Tok t = toks_[j].kind;
                if (opens(t)) ++b;
                if (closes(t) && b) --b;
                if (b == 0 && (t == Tok::Comma || t == Tok::Semi)) fields.push_back({});
            }
            continue;
        }
        if (!data || name_end < s + 2) continue;
        usize f = s;
        while (toks_[f].kind == Tok::KwInline || word(f, "thread_local") || word(f, "_Thread_local") || word(f, "__thread") || word(f, "mutable"))
            ++f;
        Tok lead = toks_[f].kind;
        if (lead == Tok::KwUsing || lead == Tok::KwTypedef || lead == Tok::KwStatic || lead == Tok::KwTemplate
            || lead == Tok::KwEnum || lead == Tok::KwStruct || lead == Tok::KwClass || lead == Tok::KwConstexpr
            || (lead == Tok::Ident && (toks_[f].sym == S_friend || toks_[f].sym == S_static_assert)))
            continue;
        if (priv) return nullptr;
        auto ptr_op = [](Tok t) { return t == Tok::Star || t == Tok::Amp || t == Tok::AmpAmp; };
        usize spec_end = arr_at ? arr_at - 1 : name_end - 1;
        for (usize j = s, a = 0; j < spec_end; ++j) {
            Tok t = toks_[j].kind;
            a += t == Tok::Lt || t == Tok::LParen ? 1 : 0;
            if ((t == Tok::Gt || t == Tok::RParen) && a) --a;
            if (t == Tok::Shr) a = a > 2 ? a - 2 : 0;
            if (a == 0 && ptr_op(t)) {
                spec_end = j;
                break;
            }
        }
        if (paren_name) {
            fields.push_back({s, paren_name, paren_name, paren_name, 0, 0, name_end});
            continue;
        }
        if (arr_at) {
            fields.push_back({s, spec_end, spec_end, arr_at - 1, arr_at, name_end});
            continue;
        }
        if (toks_[name_end - 1].kind != Tok::Ident) {
            if (toks_[name_end].kind == Tok::Colon) continue;
            return nullptr;
        }
        fields.push_back({s, spec_end, spec_end, name_end - 1});
        for (usize j = name_end, b = 0; j < k; ++j) {
            Tok t = toks_[j].kind;
            if (opens(t)) ++b;
            if (closes(t) && b) --b;
            if (t != Tok::Comma || b) continue;
            usize q = j + 1;
            while (ptr_op(toks_[q].kind) || toks_[q].kind == Tok::KwConst || toks_[q].kind == Tok::KwVolatile) ++q;
            if (toks_[q].kind != Tok::Ident || toks_[q + 1].kind == Tok::LBrack) return nullptr;
            fields.push_back({s, spec_end, j + 1, q});
        }
    }
    if (!args.empty() && args[0]->kind == ExprKind::Desig) {
        Vec<Elem> f;
        usize at = 0;
        for (Expr*& a : args) {
            if (a->kind != ExprKind::Desig || a->ty != void_type || !a->a || a->a->kind == ExprKind::Desig) return nullptr;
            while (at < fields.size() && !(fields[at].fe && toks_[fields[at].oe].kind == Tok::Ident
                                           && toks_[fields[at].oe].sym == u32(a->ival)))
                ++at;
            if (at == fields.size()) return nullptr;
            f.push_back(fields[at++]);
            a = a->a;
        }
        fields = std::move(f);
    }
    usize pack_at = SIZE_MAX;
    for (usize i = 0; i < fields.size(); ++i)
        if (fields[i].fe && toks_[fields[i].fe - 1].kind == Tok::Ellipsis) {
            if (i + 1 != fields.size()) return nullptr;
            pack_at = i;
            if (fields.size() < args.size()) fields.insert(fields.end(), args.size() - fields.size(), Elem(fields[i]));
            break;
        }
    bool designated = !args_in.empty() && args_in[0]->kind == ExprKind::Desig;
    for (usize i = 0; !designated && pack_at == SIZE_MAX && i < args.size() && i < fields.size(); ++i) {
        usize fs = fields[i].fs, fe = fields[i].fe;
        if (!fe || fields[i].bs || fields[i].os != fields[i].oe || args[i]->kind == ExprKind::InitList
            || args[i]->kind == ExprKind::Str)
            continue;
        bool dependent = false;
        for (usize j = fs; j < fe && !dependent; ++j)
            dependent = toks_[j].kind == Tok::Ident && tparam_index(td, toks_[j].sym) != SIZE_MAX;
        if (dependent) continue;
        Type* ft = nullptr;
        softly([&] {
            SavedState st = enter_template(td->ns);
            pos_ = fs;
            ft = type_name();
            bool ok = pos_ == fe;
            pop_scope();
            restore(st);
            return ok;
        });
        if (!ft || !ft->is_struct() || !ft->sd->complete || !ft->sd->bases.empty() || !aggregate_class(ft->sd)
            || ft->sd->fields.empty() || probe_convertible(args[i]->ty, ft))
            continue;
        Vec<Elem> elems;
        for (const Field& m : ft->sd->fields) {
            if (!m.name || m.variant || m.bit_width || m.ty->kind == TypeKind::Array) {
                elems.clear();
                break;
            }
            Token proto = toks_[fs];
            Vec<Token> tk;
            auto add = [&](StringView text) {
                LexResult lx;
                lex(text, lx);
                for (Token t : lx.tokens)
                    if (t.kind != Tok::Eof) t.line = proto.line, t.col = proto.col, tk.push_back(t);
            };
            add("decltype(((");
            tk.insert(tk.end(), toks_.begin() + fs, toks_.begin() + fe);
            add("*)0)->");
            proto.kind = Tok::Ident;
            proto.sym = m.name;
            tk.push_back(proto);
            add(")");
            usize at = append_tokens(tk, proto);
            usize e = at + tk.size();
            elems.push_back({at, e, e, e});
            fresh_elems = true;
        }
        if (elems.empty()) continue;
        fields.erase(fields.begin() + i);
        fields.insert(fields.begin() + i, elems.begin(), elems.end());
        --i;
    }
    for (usize i = 0; i < args.size() && i < fields.size(); ++i) {
        if (!fields[i].bs || args[i]->kind == ExprKind::InitList || args[i]->kind == ExprKind::Str) continue;
        i64 n = 1;
        for (usize b = fields[i].bs; n >= 1 && n <= 4096 && b < fields[i].be; b = skip_group(toks_, b)) {
            i64 m = -1;
            softly([&] {
                SavedState st = enter_template(td->ns);
                pos_ = b + 1;
                Expr* e = assignment();
                bool ok = toks_[pos_].kind == Tok::RBrack && constant_int(e, &m);
                pop_scope();
                restore(st);
                return ok;
            });
            n = m < 1 || m > 4096 ? 0 : n * m;
        }
        if (n < 1 || n > 4096) return nullptr;
        fields[i].bs = fields[i].be = 0;
        fields.insert(fields.begin() + i, usize(n - 1), Elem(fields[i]));
        if (pack_at != SIZE_MAX && pack_at > i) pack_at += n - 1;
    }
    if (fields.size() < args.size()) return nullptr;
    Vec<Expr*> dargs;
    for (usize i = 0; i < args.size(); ++i)
        if (fields[i].fe) dargs.push_back(args[i]);
    String key = std::to_string(reinterpret_cast<uptr>(td));
    for (usize i = 0; i < args.size() && !fresh_elems; ++i) {
        const Elem& f = fields[i];
        for (usize v : {f.fs, f.fe, f.os, f.oe, f.bs, f.be, f.pe, usize(args[i]->kind == ExprKind::Str),
                        usize(i > pack_at)})
            key += ',' + std::to_string(v);
    }
    TemplateDef* made = nullptr;
    TemplateDef*& memo = fresh_elems ? made : agg_guides_[key];
    if (!memo) {
        Vec<Token> tk;
        Token name = toks_[name_at];
        auto punct = [&](Tok kind) {
            Token t = name;
            t.kind = kind;
            tk.push_back(t);
        };
        auto self = [&] {
            tk.push_back(name);
            punct(Tok::Lt);
            for (usize i = 0; i < td->params.size(); ++i) {
                if (i) punct(Tok::Comma);
                Token p = name;
                p.sym = td->params[i].sym;
                tk.push_back(p);
                if (td->params[i].is_pack) punct(Tok::Ellipsis);
            }
            punct(Tok::Gt);
        };
        tk.push_back(name);
        punct(Tok::LParen);
        for (usize i = 0, n = 0; i < args.size(); ++i) {
            const Elem& f = fields[i];
            if (!f.fe || (i > pack_at)) continue;
            if (n++) punct(Tok::Comma);
            auto copy = [&](usize from, usize to) {
                tk.insert(tk.end(), toks_.begin() + from, toks_.begin() + to);
            };
            copy(f.fs, f.fe), copy(f.os, f.oe);
            if (f.pe) copy(f.oe + 1, f.pe);
            if (f.bs) {
                if (args[i]->kind == ExprKind::Str) punct(Tok::KwConst);
                punct(Tok::LParen);
                punct(args[i]->kind == ExprKind::Str ? Tok::Amp : Tok::AmpAmp);
                punct(Tok::RParen);
                copy(f.bs, f.be);
            }
        }
        punct(Tok::RParen);
        punct(Tok::Arrow);
        usize ret = tk.size();
        self();
        punct(Tok::Semi);
        usize start = append_tokens(tk, name);
        TemplateDef* g = arena().make<TemplateDef>();
        g->name = td->name;
        g->ns = td->ns;
        g->params = td->params;
        g->owner = td->owner;
        g->is_ctor = true;
        g->pos = start;
        g->guide_ret = start + ret;
        memo = g;
    }
    TemplateDef* g = memo;
    Vec<TArg> bound;
    if (!softly([&] { return fixed ? alias_deduce(g, dargs, bound, *fixed) : deduce(g, dargs, bound); })) return nullptr;
    for (usize j = 0; j < g->params.size(); ++j)
        if (j >= bound.size() || (g->params[j].is_type && !bound[j].ty)) return nullptr;
    return guide_type(g, bound);
}

Type* Parser::guide_type(TemplateDef* g, const Vec<TArg>& bound, bool params) {
    SavedState st = enter_template(g->ns);
    if (g->owner) enter_class_scope(g->owner), push_scope();
    bind_params(g->params, bound);
    Vec<Var*> dp;
    bool written = !params && !g->owner && toks_[g->pos + 1].kind == Tok::LParen && g->pos + 2 < g->guide_ret;
    if (written) {
        written = false;
        for (usize k = g->guide_ret; toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof; ++k)
            written |= toks_[k].kind == Tok::Ident && toks_[k].sym == S_decltype;
    }
    if (written) {
        push_scope();
        pos_ = g->pos + 1;
        declarator(void_type, nullptr, &dp);
        for (Var* v : dp)
            if (v && v->name) declare(v->name, EntryKind::Var, v, 0, v->loc);
    }
    pos_ = g->guide_ret;
    Type* r = params ? reparse_params(g, dp) : type_name();
    if (written) pop_scope();
    if (g->owner) pop_scope();
    pop_scope();
    restore(st);
    return r;
}

Var* Parser::nttp_global(Type* ty, Var* to, i64 off) {
    Var* g = new_var(interner().intern("__nttp" + std::to_string(nttp_counter_++)), ty);
    g->global = g->is_const = true;
    if (to) {
        g->has_init = true, g->data().assign(target_ptr_size, 0), g->relocs().push_back({0, -1, to, off});
        prog_.globals.push_back(g);
    }
    return g;
}

Var* Parser::nttp_address_or_float_global(TemplateDef* td, usize i, Expr* e, usize arg_at, u8* ref_param) {
    char decl = 0;
    bool cst = false;
    if (const TParamDef* tparam = td ? tparam_at(td, i) : nullptr)
        i = usize(tparam - td->params.data());
    if (td && i < td->params.size() && !td->params[i].is_type && td->params[i].type_pos) {
        usize tp = td->params[i].type_pos;
        for (usize k = tp;; ++k) {
            Tok t = toks_[k].kind;
            if (t == Tok::Lt) {
                k = skip_group(toks_, k) - 1;
                continue;
            }
            if (t == Tok::Eof || t == Tok::Comma || t == Tok::Gt || t == Tok::Shr || t == Tok::Ellipsis
                || (t == Tok::Ident && toks_[k].sym == td->params[i].sym))
                break;
            if (t == Tok::Amp || t == Tok::AmpAmp) decl = '&';
            if (t == Tok::Star) decl = '*', cst = false;
            if (t == Tok::KwConst && decl != '&') cst = true;
        }
        bool paren = arg_at && toks_[arg_at].kind == Tok::LParen;
        if (!decl && arg_at && toks_[tp].kind == Tok::Ident && toks_[tp].sym == S_decltype
            && toks_[tp + 1].kind == Tok::LParen && toks_[tp + 2].kind == Tok::KwAuto
            && (paren ? e->is_lvalue() || (e->kind == ExprKind::Int && e->var && e->var->global)
                      : e->is_lvalue() && e->kind != ExprKind::Var)) {
            decl = '&';
            cst = (e->ty->cv & Type::cv_const) || (e->kind != ExprKind::Deref && e->var && e->var->is_const);
        }
    }
    if (ref_param) *ref_param = decl != '&' ? 0 : cst ? ref_nttp_const : ref_nttp_mark;
    if (decl == '&' && e->kind == ExprKind::Var && e->var->global) return e->var;
    if (decl == '&' && e->kind == ExprKind::Int && e->var && e->var->global) return e->var;
    if (e->kind == ExprKind::Var && e->var->global && e->var->is_const && e->ty->is_ptr() && e->var->crelocs().size() == 1
        && e->var->cdata().size() == target_ptr_size) {
        const Var::Reloc& r = e->var->crelocs()[0];
        if (!r.target) return e->var;
        Var* g = nttp_global(Types::unqual(e->ty), r.target, r.addend);
        g->nttp = true;
        return g;
    }
    Expr* target = e->kind == ExprKind::AddrOf ? e->a : e;
    bool addr = e->kind == ExprKind::AddrOf || (e->ty->kind == TypeKind::Array && decl != '&');
    if (e->kind == ExprKind::Var && e->var->global && e->var->ty->kind == TypeKind::Ref && e->ty->is_ptr()
        && e->var->crelocs().size() == 1) {
        Var* g = nttp_global(e->ty, e->var->crelocs()[0].target, e->var->crelocs()[0].addend);
        g->nttp = true;
        return g;
    }
    if (addr && target->kind == ExprKind::Var && target->var->global) {
        Var* g = nttp_global(e->kind == ExprKind::AddrOf ? e->ty : ptr(e->ty->base), target->var, 0);
        g->nttp = true;
        return g;
    }
    ConstVal sub = decl == '&' && e->kind != ExprKind::Var ? const_value(e, ConstVal::Address)
        : decl != '&' && e->ty->is_ptr() && !e->ty->mem_of ? const_value(e)
                                                           : ConstVal{};
    if (decl == '&' && sub.kind == ConstVal::Sym && sub.var && sub.var->global && !sub.i
        && unqual(sub.var->ty) == unqual(e->ty))
        return sub.var;
    if (sub.kind == ConstVal::Sym && sub.var && sub.var->global) {
        Var* g = nttp_global(decl == '&' ? ref(e->ty) : Types::unqual(e->ty), sub.var, sub.i);
        g->nttp = decl != '&';
        return g;
    }
    if (!e->ty->is_float()) return nullptr;
    Var* g = nttp_global(Types::unqual(e->ty), nullptr, 0);
    g->has_init = true;
    f64 d;
    if (!const_eval_float(e, &d)) {
        if (ce_hard_) explain_const_failure();
        fatal(e->loc, "template argument is not a constant expression");
    }
    g->data().assign(e->ty->size, 0);
    if (e->ty->kind == TypeKind::Float) {
        f32 f = f32(d);
        std::memcpy(g->data().data(), &f, sizeof f);
    } else {
        std::memcpy(g->data().data(), &d, min<usize>(sizeof d, e->ty->size));
    }
    g->const_agg = g->nttp = true;
    prog_.globals.push_back(g);
    return g;
}

static bool structural(const Type* t) {
    while (t->kind == TypeKind::Array) t = t->base;
    if (t->is_owning()) return false;
    if (!t->is_class()) return true;
    if (!t->sd || !t->sd->vbases.empty()) return false;
    for (const auto& [n, a] : t->sd->nonpub)
        if (contains(t->sd->fields, n, &Field::name)) return false;
    for (const BaseSpec& b : t->sd->bases)
        if (b.access != 0 || !structural(b.ty)) return false;
    return none_of(t->sd->fields, [](const Field& f) { return f.is_mutable || !structural(f.ty); });
}

bool Parser::const_copy_into(Var* g, Expr* init, Expr* c) {
    Var* src = init->kind == ExprKind::Var ? init->var : nullptr;
    if (!src || !src->global || !src->const_agg || !src->has_init || !src->crelocs().empty() || src->cdata().size() != src->ty->size)
        return const_eval_into(g, c, g->data());
    Type* tys[2] = {g->ty, init->ty};
    String key(reinterpret_cast<const char*>(tys), sizeof tys);
    key.append(reinterpret_cast<const char*>(src->data().data()), src->cdata().size());
    if (auto it = copy_values_.find(key); it != copy_values_.end()) {
        if (verify_memos() && (!const_eval_into(g, c, g->data()) || g->data() != it->second || !g->crelocs().empty())) [[unlikely]]
            fatal(init->loc, "internal: stale constant copy memo");
        g->data() = it->second;
        return true;
    }
    if (!const_eval_into(g, c, g->data())) return false;
    if (g->crelocs().empty() && !ce_identity_) copy_values_.emplace(std::move(key), g->data());
    return true;
}

Var* Parser::nttp_object(Type* ty, Expr* init, SrcLoc loc) {
    Func* sv_fn = fn_;
    if (!fn_) fn_ = global_init_func();
    if (is_ctad_placeholder(ty) && init->ty->is_class() && init->ty->sd->tmpl == ty->tmpl) {
        ty = Types::unqual(init->ty);
    } else if (is_ctad_placeholder(ty)) {
        Vec<Expr*> args{init};
        if (init->kind == ExprKind::InitList) args = init->args();
        ty = ctad_deduce(ty, args, loc);
    }
    if (!structural(ty)) fatal(loc, "'{}' cannot be a template argument: it is not a structural type", Types::display(ty));
    Var* g = nttp_global(ty, nullptr, 0);
    g->loc = loc;
    g->data().assign(ty->size, 0);
    Expr* c;
    if (init->kind == ExprKind::InitList || init->ty->is_class()) {
        c = init_object(g, init, loc);
    } else {
        Vec<Expr*> args{init};
        c = construct(ty, var_ref(g, loc), args, loc);
    }
    fn_ = sv_fn;
    if (!c || !const_copy_into(g, init, c)) {
        if (c && ce_hard_) explain_const_failure();
        fatal(loc, "template argument is not a constant expression");
    }
    g->has_init = true;
    g->const_agg = true;
    {
        const void* id = ty->is_class() ? static_cast<const void*>(ty->sd) : Types::unqual(ty);
        String key(reinterpret_cast<const char*>(&id), sizeof id);
        key.append(reinterpret_cast<const char*>(g->data().data()), g->cdata().size());
        key.append(reinterpret_cast<const char*>(g->relocs().data()), g->crelocs().size() * sizeof(Var::Reloc));
        Var*& same = nttp_objects_[key];
        if (same) return same;
        same = g;
    }
    prog_.globals.push_back(g);
    return g;
}

TemplateDef* Parser::alias_ctad_target(TemplateDef* td, Type** pattern) {
    *pattern = nullptr;
    if (td->params.empty() || td->params.size() > 16) return nullptr;
    Vec<TArg> args;
    for (usize i = 0; i < td->params.size(); ++i) {
        if (td->params[i].is_pack) return nullptr;
        if (td->params[i].is_type) {
            args.push_back({tparam_type(i), 0});
        } else {
            args.push_back({nullptr, value_param(i)});
            args.back().vph = 1;
        }
    }
    Type* t = instantiate_class(td, args);
    if (t && t->is_vector() && t->sd && t->sd->tmpl && is_vector_template(t->sd->tmpl) && args.size() == 1
        && t->base == args[0].ty)
        return t->sd->tmpl;
    if (!t || t->kind != TypeKind::Dep || !t->tmpl || !t->tmpl->is_class || t->count == Type::ctad_count)
        return nullptr;
    bool same = t->params.size() == args.size();
    for (usize i = 0; same && i < args.size(); ++i) {
        const Type* p = t->params[i];
        same = args[i].ty ? p == args[i].ty : p->kind == TypeKind::Void && p->count == args[i].value && p->vph == args[i].vph;
    }
    if (!same || td->constraints()) *pattern = t;
    return t->tmpl;
}

Type* Parser::unexpanded_pack_at(usize j) {
    if (toks_[j].kind != Tok::Ident) return nullptr;
    const Entry* e = lookup(toks_[j].sym);
    if (!e || e->kind != EntryKind::Type) return nullptr;
    Type* t = static_cast<Type*>(e->p);
    return t && t->kind == TypeKind::TParam && t->pack && t->count == Type::unknown_count ? t : nullptr;
}

void Parser::collapse_pack(TemplateDef* td, Vec<TArg>& given) {
    if (!td->params.empty() && td->params.back().is_pack && given.size() + 1 >= td->params.size())
        collapse_pack_at(td, given, td->params.size() - 1);
}

void Parser::collapse_pack_at(TemplateDef* td, Vec<TArg>& given, usize k) {
    if (given.size() == k + 1 && given[k].ty && given[k].ty->kind == TypeKind::TParam && given[k].ty->pack) return;
    ThinVec<Type*> elems;
    if (given.size() > k) elems.reserve(given.size() - k);
    for (usize i = k; i < given.size(); ++i) elems.push_back(pack_elem(given[i]));
    given.resize(k + 1);
    given[k] = TArg{};
    given[k].ty = make_pack(std::move(elems));
    given[k].ty->ntv = !td->params[k].is_type && !td->params[k].is_template;
}

void Parser::deduce_spec_rest(TemplateDef* td, Vec<TArg>& given, Type* fty) {
    if (td->is_class || given.size() >= td->params.size() || fty->kind != TypeKind::Func) return;
    bool packs = false;
    for (usize i = given.size(); i < td->params.size(); ++i) {
        if (td->params[i].is_template) return;
        packs |= td->params[i].is_pack;
    }
    signature_pattern(td);
    if (!td->pattern || td->pattern->kind != TypeKind::Func) return;
    Deduction d(*this, td->params.size());
    for (usize i = 0; i < given.size(); ++i) d.out[i] = given[i], d.bound[i] = true;
    if (packs) {
        if (softly([&] { return d.type(td->pattern, fty); }) && !contains(d.bound, false))
            given = std::move(d.out);
        return;
    }
    if (td->pattern->params.size() != fty->params.size()) return;
    bool ok = true;
    for (usize i = 0; i < fty->params.size() && ok; ++i) {
        Type *p = td->pattern->params[i], *a = decl_arg(p, fty->params[i]);
        ok = d.type(unref(p), p->kind == TypeKind::Ref ? a : unref(a));
    }
    if (!ok) return;
    if (Deduction r = d; td->pattern->base && fty->base && r.type(td->pattern->base, fty->base))
        d.take(std::move(r));
    usize n = given.size();
    while (n < d.out.size() && d.bound[n]) ++n;
    given.assign(d.out.begin(), d.out.begin() + n);
}

bool Parser::spec_sig_matches(TemplateDef* td, const Vec<TArg>& args, Type* fty) {
    if (Vec<TArg> out; td->pattern && fty->kind == TypeKind::Func && args.size() == td->params.size()
        && any_of(td->params, [](const TParamDef& q) { return q.is_pack; }))
        return deduce_funcaddr(td, fty, out) && same_targs(out, args);
    if (!td->pattern || td->pattern->kind != TypeKind::Func || fty->kind != TypeKind::Func
        || td->pattern->params.size() != fty->params.size() || args.size() != td->params.size())
        return false;
    for (usize i = 0; i < args.size(); ++i)
        if (td->params[i].is_pack || td->params[i].is_template) return false;
    if (ref_cv_fit(td->pattern->params, fty->params) < 0) return false;
    TBound all;
    all.assign(args.size(), true);
    Deduction d(*this, args, all);
    bool ok = true;
    for (usize i = 0; i < fty->params.size() && ok; ++i) {
        Type* pp = td->pattern->params[i];
        Type* at = fty->params[i];
        if (at->kind == TypeKind::Ref && at->copy_in && pp->kind != TypeKind::Ref) at = at->base;
        bool forwards = forwards_lvalue(pp, at);
        if (forwards) at = decl_arg(pp, at), pp = pp->base;
        while (!forwards) {
            if ((pp->kind == TypeKind::Ptr || pp->kind == TypeKind::Ref) && pp->kind == at->kind && !pp->mem_of
                && !at->mem_of && pp->rref == at->rref && (at->pcv & pp->pcv) == pp->pcv
                && pp->base->kind == TypeKind::TParam && pp->base->count >= 0
                && usize(pp->base->count) < args.size() && args[pp->base->count].ty) {
                u8 tcv = args[pp->base->count].ty->cv & pp->pcv;
                at = Types::qual(at->base, u8((at->pcv & ~pp->pcv) | tcv));
                pp = pp->base;
                break;
            }
            if ((pp->kind == TypeKind::Ref) != (at->kind == TypeKind::Ref)) ok = false;
            else if (pp->kind == TypeKind::Ref && pp->rref != at->rref) ok = false;
            else if (pp->kind == TypeKind::Ptr && at->kind == TypeKind::Ptr && pp->pcv != at->pcv) ok = false;
            else if ((pp->kind == TypeKind::Ref || pp->kind == TypeKind::Ptr) && pp->kind == at->kind
                     && !pp->mem_of && !at->mem_of) {
                if (pp->kind == TypeKind::Ref && pp->pcv != at->pcv) ok = false;
                pp = pp->base, at = at->base;
                continue;
            }
            break;
        }
        if (ok) ok = d.type(pp, at);
    }
    return ok;
}

bool Parser::nttp_type_names_earlier_param(const TemplateDef* td, usize i) const {
    const TParamDef& p = td->params[i];
    if (p.type_names_earlier) return p.type_names_earlier == 2;
    p.type_names_earlier = 1;
    bool names = false;
    int parens = 0, angles = 0;
    for (usize k = p.type_pos; k; ++k) {
        Tok t = toks_[k].kind;
#if FTLC_CUDA
        if (t == Tok::Ident && toks_[k].sym == p.sym) break;
#else
        if (t == Tok::Ident && toks_[k].sym == p.sym) {
            if (names) p.type_names_earlier = 2;
            break;
        }
#endif
        if (t == Tok::Ident)
            for (usize j = 0; j < i; ++j) names = names || td->params[j].sym == toks_[k].sym;
        else if (t == Tok::LParen || t == Tok::LBrack) ++parens;
        else if (t == Tok::RParen || t == Tok::RBrack) --parens;
        else if (parens == 0 && (t == Tok::Lt || t == Tok::Gt || t == Tok::Shr))
            angles += t == Tok::Lt ? 1 : t == Tok::Gt ? -1 : -2;
        if (parens < 0 || angles < 0 || t == Tok::Eof || t == Tok::Semi || (parens == 0 && t == Tok::LBrace)
            || (parens == 0 && angles == 0 && (t == Tok::Comma || t == Tok::Assign)))
            break;
    }
#if FTLC_CUDA
    if (names) p.type_names_earlier = 2;
    return names;
}

void Parser::enter_params_class(TemplateDef* td, const Vec<TArg>& given) {
    Type* in = td->owner;
    if (const TemplateDef* c = td->guide_of; c && given.size() >= c->params.size())
        in = instantiate_class(td->guide_of, {given.begin(), given.begin() + c->params.size()});
    if (in && in->is_struct()) enter_class_scope_cached(in, td), cur_class_ = in;
    else cur_class_ = body_class_ = nullptr;
    push_scope();
#else
    return p.type_names_earlier == 2;
#endif
}

Type* Parser::nttp_param_type(TemplateDef* td, const Vec<TArg>& given, usize i, bool declared) {
    SavedState st = save();
    split_pos_ = SIZE_MAX;
    push_floor_scope();
    cur_ns_ = td->ns;
#if FTLC_CUDA
    enter_params_class(td, given);
#else
    if (td->owner && td->owner->is_struct()) enter_class_scope_cached(td->owner, td), cur_class_ = td->owner;
    else cur_class_ = body_class_ = nullptr;
#endif
    for (usize j = 0; j < i && j < given.size(); ++j) bind_template_param(td->params[j].sym, given[j]);
    pos_ = td->params[i].type_pos;
    no_gt_ = true;
    Type* t;
    if (declared) {
        DeclSpec ds = decl_spec();
        u32 name;
        t = declarator(ds, &name, nullptr);
    } else {
        t = type_name();
    }
#if FTLC_CUDA
    pop_scope(), pop_scope();
#else
    pop_scope();
#endif
    restore(st);
    return t;
}

StringView Parser::subst_memo_key(TemplateDef* td, const Vec<TArg>& given, usize i, char what) {
    TParamDef& p = td->params[i];
    if (what == 'd' && !p.is_type && !p.is_template && toks_[p.dflt_pos].kind == Tok::IntLit
        && (toks_[p.dflt_pos + 1].kind == Tok::Gt || toks_[p.dflt_pos + 1].kind == Tok::Comma)
        && !nttp_class_type(td, i) && !nttp_type_names_earlier_param(td, i))
        return key_buf_ = "#=" + std::to_string(i);
    u8& simple = what == 'd' ? p.dflt_simple : p.type_simple;
    if (!simple) simple = simple_tokens(what == 'd' ? p.dflt_pos : p.type_pos, true, true) ? 1 : 2;
    targ_key_view(given);
    String& key = key_buf_;
    key += '#';
    key += what;
    key += in_runtime() ? 'r' : 'u';
    if (what == 'd') key += decl_types_lazy_ ? 'l' : 'e';
    key += std::to_string(i);
    if (simple == 2 || (td->owner && (has_bases(cur_class_) || has_bases(body_class_)))) {
        u64 ctx[3] = {reinterpret_cast<uptr>(cur_class_), reinterpret_cast<uptr>(body_class_), simple == 2 ? decl_seq_ : 0};
        key.append(reinterpret_cast<const char*>(ctx), sizeof ctx);
    }
    return key;
}

String Parser::class_dflt_key(TemplateDef* td, const Vec<TArg>& given) {
    for (usize i = given.size(); i < td->params.size(); ++i) {
        TParamDef& p = td->params[i];
        if (!p.dflt_pos) continue;
        if (!p.dflt_simple) p.dflt_simple = simple_tokens(p.dflt_pos, true, true) ? 1 : 2;
        if (p.dflt_simple != 1) return {};
    }
    String key = targ_key(given);
    key += in_runtime() ? 'r' : 'u';
    key += decl_types_lazy_ ? 'l' : 'e';
    if (td->owner && (has_bases(cur_class_) || has_bases(body_class_))) {
        u64 ctx[2] = {reinterpret_cast<uptr>(cur_class_), reinterpret_cast<uptr>(body_class_)};
        key.append(reinterpret_cast<const char*>(ctx), sizeof ctx);
    }
    return key;
}

bool Parser::has_bases(const Type* c) {
    for (; c && c->is_struct() && c->sd; c = c->sd->outer)
        if (!c->sd->bases.empty()) return true;
    return false;
}

bool Parser::default_targ_memoized(TemplateDef* td, const Vec<TArg>& given, usize i, TArg& got, char tag) {
    StringView k = subst_memo_key(td, given, i, tag);
    if (auto it = td->subst_memo.find(k); it != td->subst_memo.end()) return (got = it->second.arg), it->second.ok;
    String key(k);
    u32 access_before = access_asked_;
    int diags_before = diag_errors() + diag_warnings();
    bool ok;
    {
        DropTemps drop(fn_);
        ok = softly([&] {
            if (tag == 'n') nttp_param_type(td, given, i);
            else got = template_args(td, given, i + 1)[i];
            return true;
        });
    }
    if (access_asked_ == access_before && diag_errors() + diag_warnings() == diags_before && (ok || !names_incomplete(given)))
        td->subst_memo.emplace(std::move(key), TemplateDef::SubstMemo{ok, ok ? got : TArg{}});
    return ok;
}

void Parser::ttp_defaults(TemplateDef* td, usize at, Vec<TArg>& given) {
    if (toks_[at].kind != Tok::Ident) return;
    auto it = ttp_lists_.find(toks_[at].sym);
    if (it == ttp_lists_.end()) return;
    usize list = 0;
    for (usize l : it->second)
        if (l < at && l > list) list = l;
    const Entry* e = list && toks_[list].kind == Tok::Lt && toks_[list - 1].kind == Tok::KwTemplate ? lookup(toks_[at].sym) : nullptr;
    if (!e || e->kind != EntryKind::Template || e->p != td) return;
    Vec<usize> dflt;
    Vec<u32> names;
    bool open = true;
    usize end = skip_group(toks_, list);
    for (usize k = list + 1, d = 0; k + 1 < end; ++k) {
        Tok t = toks_[k].kind;
        if (open) dflt.push_back(0), names.push_back(0), open = false;
        if (d == 0 && t == Tok::Comma) open = true;
        else if (d == 0 && t == Tok::Assign) dflt.back() = k + 1;
        else if (d == 0 && t == Tok::Ident && !dflt.back()) names.back() = toks_[k].sym;
        if (t == Tok::Lt || t == Tok::LParen) ++d;
        if ((t == Tok::Gt || t == Tok::RParen) && d > 0) --d;
        if (t == Tok::Shr) d = d > 2 ? d - 2 : 0;
    }
    for (usize i = given.size(); i < dflt.size() && i < td->params.size() && dflt[i] && td->params[i].is_type
                                 && !td->params[i].is_pack;
         ++i) {
        SavedState st = save();
        split_pos_ = SIZE_MAX;
        push_scope();
        for (usize j = 0; j < i; ++j)
            if (names[j]) bind_template_param(names[j], given[j]);
        pos_ = dflt[i];
        in_type_arg_ = true;
        Type* t = type_name();
        pop_scope();
        restore(st);
        given.push_back({t, 0});
    }
}

bool Parser::tt_arg_fits(const TParamDef& p, TemplateDef* a) {
    if (!p.ttp_pos || !a->constraints()) return true;
    TemplateDef*& h = ttp_heads_[p.ttp_pos];
    if (!h) {
        SavedState st = save();
        pos_ = p.ttp_pos;
        softly([&] { return (h = parse_template_header()) != nullptr; });
        restore(st);
        if (!h) return true;
    }
    if (h->params.size() != a->params.size()) return true;
    const NormForm &np = norm_form(h), &na = norm_form(a);
    if (!np.ok || !na.ok || np.nodes.empty()) return true;
    bool equivalent = false;
    int o = subsumption_order(np, na, &equivalent);
    return o == 1 || equivalent;
}

Expr* Parser::nttp_default_overload(Expr* e, TemplateDef* td, const Vec<TArg>& given, usize i) {
    Expr* fe = e->kind == ExprKind::AddrOf ? e->a : e;
#if FTLC_CUDA
    bool set = fe->kind == ExprKind::FuncRef && names_several(fe);
#else
    bool set = fe->kind == ExprKind::FuncRef && (fe->fn->next_overload || overload_refs_.contains(fe));
#endif
    if (!set && (mfp_overloads_.empty() || !mfp_overloads_.contains(e))) return e;
    Type* pt = nttp_param_type(td, given, i);
    if (!pt || !pt->is_ptr() || pt->base->kind != TypeKind::Func) return e;
    if (!set) return resolve_member_fn_pointer(e, pt);
    Func* f = pt->mem_of ? nullptr : target_overload(fe, pt->base);
    return f ? (use(f), func_address(f, e->loc)) : e;
}

Func* Parser::nttp_default_func(Expr* e) {
#if FTLC_CUDA
    if (e->kind == ExprKind::FuncRef) return names_several(e) ? nullptr : e->fn;
#else
    if (e->kind == ExprKind::FuncRef) return e->fn->next_overload ? nullptr : e->fn;
#endif
    if (e->kind == ExprKind::Int && e->ival > 0 && e->ty->is_ptr() && !e->ty->mem_of && e->ty->base->kind == TypeKind::Func)
        for (auto& [f, id] : func_ids_)
            if (id == e->ival) return f;
    return nullptr;
}

#if FTLC_CUDA
TArg Parser::class_value_arg(TemplateDef* td, const TParamDef* tp, Expr* e) {
    Type* it = tp && !tp->is_pack && !in_pattern_ && !reads_dependent(e) ? nttp_declared_int(td, tp) : nullptr;
    if (!it) return {nullptr, 0, nttp_object(Types::unqual(e->ty), e, e->loc)};
    Expr* c = nullptr;
    softly([&] { return (c = user_conversion(e, it)) != nullptr; });
    i64 x = 0;
    if (!c || !constant_int(c, &x)) fatal(e->loc, "template argument is not a constant expression");
    if (c->kind == ExprKind::Cast) class_arg_narrowing(c, x, it);
    TArg a{nullptr, x};
    type_value_arg(td, tp, a);
    return a;
}

#endif
Vec<TArg> Parser::template_args(TemplateDef* td, Vec<TArg> given, usize upto) {
    if (usize at = exchange(targ_name_at_, 0); at && pos_ == targ_end_ && given.size() < td->params.size()
                                                    && !ttp_lists_.empty())
        ttp_defaults(td, at, given);
    collapse_pack(td, given);
    if (given.size() > td->params.size())
        fatal(peek().loc(), "too many template arguments for '{}'", String(interner().name(td->name)));
    for (usize i = given.size(); i < td->params.size() && i < upto; ++i) {
        const TParamDef& p = td->params[i];
        if (!p.dflt_pos && p.is_pack) {
            Type* pk = make_pack({});
            pk->ntv = !p.is_type && !p.is_template;
            given.push_back({pk, 0});
            continue;
        }
        if (!p.dflt_pos) {
            StringView n = interner().name(td->name);
            fatal(peek().loc(), "too few template arguments for '{}'", n);
        }
        SavedState st = save();
        split_pos_ = SIZE_MAX;
        push_scope();
        if (!td->lambda_sig) floor_ = depth();
        cur_ns_ = td->ns;
#if FTLC_CUDA
        enter_params_class(td, given);
#else
        if (td->owner && td->owner->is_struct()) enter_class_scope_cached(td->owner, td), cur_class_ = td->owner;
        else cur_class_ = body_class_ = nullptr;
#endif
        for (usize j = 0; j < i; ++j) bind_template_param(p.dflt_names ? (*p.dflt_names)[j] : td->params[j].sym, given[j]);
        pos_ = p.dflt_pos;
        if (p.is_template) {
            TArg a;
            a.set_tt(template_name_arg());
            if (!a.tt()) fatal(peek().loc(), "expected a template name (template template argument)");
            given.push_back(a);
        } else if (p.is_type) {
            in_type_arg_ = true;
            decl_types_lazy_ = decl_types_lazy_ || !in_runtime();
            given.push_back({type_name(), 0});
#if FTLC_CUDA
            Type* t = given.back().ty;
            if (is(Tok::ColonColon) && peek(1).kind == Tok::Ident && !in_pattern_ && t && !is_dependent(t)) {
                if (sfinae_) sfinae_fail_ = true;
                else if (!in_runtime() && t->is_class() && t->sd->complete && !t->sd->lazy)
                    fatal(peek(1).loc(), "no type named '{}' in '{}'", interner().name(peek(1).sym), Types::display(t));
            }
#endif
        } else if (Type* ct = nttp_class_type(td, i)) {
            no_gt_ = true;
            SrcLoc loc = peek().loc();
            if (!fn_) fn_ = global_init_func();
            Expr* e = is(Tok::LBrace) ? initializer() : conditional();
            given.push_back({nullptr, 0, nttp_object(ct, e, loc)});
        } else {
            no_gt_ = true;
            ScopeConstTemps sct(*this);
            if (accept(Tok::LBrace)) {
                i64 v = is(Tok::RBrace) ? 0 : const_int(conditional());
                expect(Tok::RBrace);
                given.push_back({nullptr, v});
            } else if (Expr* e = conditional(); e->ty->is_class()) {
#if FTLC_CUDA
                given.push_back(class_value_arg(td, &p, e));
#else
                given.push_back({nullptr, 0, nttp_object(Types::unqual(e->ty), e, e->loc)});
#endif
            } else if (e->ty->is_float()) {
                given.push_back({nullptr, 0, nttp_address_or_float_global(td, i, e)});
            } else if (reads_dependent(e)) {
                given.push_back({nullptr, dependent_value});
                given.back().vph = 2;
            } else if (Func* af = nttp_default_func(e = nttp_default_overload(e, td, given, i))) {
                given.push_back({nullptr, i64(reinterpret_cast<uptr>(af))});
                given.back().set_fn(af);
                u8 rp = 0;
                nttp_address_or_float_global(td, i, e, 0, &rp);
                given.back().ref_param = rp;
            } else if (Var* g = int_constant(e) ? nullptr : nttp_address_or_float_global(td, i, e)) {
                given.push_back({nullptr, 0, g});
#if FTLC_CUDA
            } else if (i64 x; in_pattern_ && !softly([&] { return constant_int(e, &x); })) {
                given.push_back({nullptr, dependent_value});
                given.back().vph = 2;
#endif
            } else {
                given.push_back({nullptr, const_int(e)});
                if (Type* et = Types::unqual(e->ty); (p.type_pos && toks_[p.type_pos].kind == Tok::KwAuto
                                                      && (et->is_integer() || et->kind == TypeKind::Ptr) && et != int_type)
                                                     || et->mem_of)
                    given.back().vty = et;
                else if (nttp_type_names_earlier_param(td, i)) {
                    if (Type* pt = nttp_int_only(nttp_param_type(td, given, i))) nttp_convert(given.back(), pt);
                } else if (Type* pt = (et->nullp || et->kind == TypeKind::Ptr) && !given.back().value
                               ? nttp_param_type(td, given, i)
                               : nullptr;
                           pt && pt->kind == TypeKind::Ptr)
                    given.back().vty = pt;
            }
            if (!given.back().vty) type_value_arg(td, &p, given.back());
        }
#if FTLC_CUDA
        pop_scope(), pop_scope();
#else
        pop_scope();
#endif
        restore(st);
    }
    const TParamDef* tp = nullptr;
    for (usize i = 0; i < given.size(); ++i) {
        tp = tp && tp->is_pack ? tp : i < td->params.size() ? &td->params[i] : nullptr;
        if (tp && tp->is_template && given[i].tt() && !tt_arg_fits(*tp, given[i].tt()))
            fatal(peek().loc(), "template template argument '{}' is more constrained than its parameter",
                  String(interner().name(given[i].tt()->name)));
        type_value_arg(td, tp, given[i]);
        TArg& a = given[i];
#if FTLC_CUDA
        if (TArg none; tp && !tp->is_type && !tp->is_template && !tp->is_pack && tp->type_pos && !td->runtime
            && !in_pattern_ && toks_[tp->type_pos].kind != Tok::KwAuto && toks_[tp->type_pos + 1].kind != Tok::Ident
            && nttp_type_names_earlier_param(td, i) && !any_dependent(given)
            && !default_targ_memoized(td, given, i, none, 'n'))
            nttp_param_type(td, given, i);
#endif
        if (tp && !tp->is_type && !tp->is_template && !tp->is_pack && tp->type_pos && !a.ty && !a.obj() && !a.fn() && !a.tt()
            && !a.vty && !a.vph && toks_[tp->type_pos].kind == Tok::Ident)
            for (usize j = 0; j < i && j < td->params.size(); ++j)
                if (td->params[j].is_type && !td->params[j].is_pack && td->params[j].sym == toks_[tp->type_pos].sym
                    && given[j].ty)
                    if (Type* bt = Types::unqual(given[j].ty); bt->is_integer() && bt != int_type) nttp_convert(a, bt);
    }
    return given;
}

static bool empty_pack(const TArg& a) { return a.ty && a.ty->pack && a.ty->params.empty(); }
static bool empty_pack_only(const Vec<TArg>& args) { return args.size() == 1 && empty_pack(args[0]); }
static bool empty_lib_instance(const Type* t) {
    const StructDef* sd = t && t->is_struct() ? t->sd : nullptr;
    return sd && sd->lazy && sd->tmpl && sd->tmpl->runtime && sd->bindings.size() == 1 && empty_pack(sd->bindings[0].second);
}

static const Type* library_arg_type(const TArg& a) {
    return a.ty && (a.ty->kind == TypeKind::Ref || a.ty->kind == TypeKind::Ptr) ? a.ty->base : a.ty;
}

bool Parser::lib_instance_waits(const TemplateDef* td, const Vec<TArg>& args) const {
    if (!td->runtime) return false;
    if (td->is_class && !nested_pending_.empty() && any_of(args, [&](const TArg& a) { return waits_for_outer(a.ty); }))
        return true;
    if (in_runtime() && !naming_alias_) return false;
    if (naming_alias_ && decl_types_lazy_ && defining_.empty() && td->is_class && any_of(args, [](const TArg& a) {
            return a.ty && a.ty->is_struct() && a.ty->sd && a.ty->sd->user_class;
        }))
        return true;
    if (in_runtime()) return false;
    static const u32 il_sym = interner().intern("initializer_list");
    if (td->is_class && td->name != il_sym && (!lazy_insts_.empty() || !nested_pending_.empty()))
        for (const TArg& a : args) {
            const Type* t = library_arg_type(a);
            if (t && t->is_class() && t->sd && t->sd->lazy) return true;
        }
    if (!in_type_arg_ || defining_.empty()) return false;
    return any_of(args, [&](const TArg& a) {
        auto it = a.ty && a.ty->is_struct() && a.ty->sd && a.ty->sd->lazy ? lazy_insts_.find(a.ty) : lazy_insts_.end();
        return it != lazy_insts_.end() && it->second.on_demand && !it->second.owner;
    });
}

#if FTLC_CUDA
void Parser::make_waiting(bool all) {
    for (usize i = 0; i < waiting_insts_.size();) {
        Type* t = waiting_insts_[i];
        if (!all && waits_for_argument(t)) {
            ++i;
            continue;
        }
        waiting_insts_.erase(waiting_insts_.begin() + static_cast<long>(i));
        complete_lazy(t);
        i = 0;
    }
}

bool Parser::waits_for_argument(const Type* t) const {
    if (t && t->cv) t = t->unq;
    if (!t || !t->is_struct() || !t->sd || !t->sd->lazy || t->sd->complete) return false;
    auto incomplete = [this](const TArg& a) {
        const StructDef* sd = a.ty && a.ty->is_struct() ? a.ty->sd : nullptr;
        return sd && !sd->complete && (!sd->lazy || waits_for_argument(a.ty));
    };
    auto it = lazy_insts_.find(const_cast<Type*>(t));
    if (it == lazy_insts_.end() || it->second.owner || !any_of(it->second.args, incomplete)) return false;
    const TemplateDef* td = it->second.td;
    if (!td || td->runtime) return false;
    usize k = td->body_pos ? td->body_pos : td->pos;
    while (toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof) ++k;
    if (toks_[k].kind != Tok::LBrace) return false;
    static const UnorderedSet<u32> needs_complete = [] {
        UnorderedSet<u32> r{S_static_assert, S__Static_assert};
        for (const char* n : {"sizeof", "alignof", "__alignof__", "alignas"}) r.insert(interner().intern(n));
        return r;
    }();
    for (usize end = closer(k); k < end; ++k) {
        if (toks_[k].kind == Tok::KwSizeof) return true;
        if (toks_[k].kind != Tok::Ident) continue;
        const u32 sym = toks_[k].sym;
        if (needs_complete.contains(sym)) return true;
        if (toks_[k + 1].kind == Tok::ColonColon && tparam_index(td, sym) != SIZE_MAX) return true;
    }
    return false;
}

#endif
Type* Parser::instantiate_class(TemplateDef* td, Vec<TArg> args) {
    if (tree_mode_ && (td->ttp_index >= 0 || any_of(args, [](const TArg& a) {
                           return is_dependent(a.ty) || (!a.ty && !a.tt() && a.vph) || (a.tt() && a.tt()->ttp_index >= 0);
                       }))) [[unlikely]]
        return tree_template_id(td, std::move(args));
    if (td->runtime && args.size() == 1 && args[0].ty && td->params.size() == 1) [[unlikely]]
        if (td->name == hook(HookId::fn_ttp) || td->name == hook(HookId::fn_move_ttp)) {
            bool move = td->name == hook(HookId::fn_move_ttp);
            Type* s = args[0].ty;
            if (s->kind != TypeKind::Func || (!move && (s->fn_const || s->mref || s->nx)))
                return undefined_function_wrapper(s, move ? "move_only_function" : "function");
            return function_wrapper(s, move);
        }
    static const UnorderedSet<u32> lazy_args = [] {
        UnorderedSet<u32> r;
        for (const char* n : {"enable_if", "conditional", "conjunction", "disjunction", "__ftl_junc", "type_identity", "remove_cv",
                              "remove_const", "remove_volatile", "remove_cvref", "remove_reference", "remove_pointer",
                              "remove_extent", "remove_all_extents", "add_pointer", "add_const", "add_volatile",
                              "add_cv", "add_lvalue_reference", "add_rvalue_reference", "decay", "__ftl_decay",
                              "__ftl_add_ptr", "__ftl_add_lref", "__ftl_add_rref"}) {
            r.insert(interner().intern(n));
            r.insert(interner().intern(String(n) + "_t"));
        }
        r.insert(interner().intern("void_t"));
        return r;
    }();
    if (td->runtime && (!lazy_insts_.empty() || !nested_pending_.empty()) && !lazy_args.contains(td->name)
        && !lib_instance_waits(td, args) && !(td->is_class && lazy_mark(td) == 2))
        for (const TArg& a : args) {
#if FTLC_CUDA
            auto named = [](const Type* x) {
                const bool derived = x
                    && (x->kind == TypeKind::Ref || x->kind == TypeKind::Ptr || x->kind == TypeKind::Array);
                return derived ? x->base : x;
            };
#else
            auto named = [](const Type* x) { return x && (x->kind == TypeKind::Ref || x->kind == TypeKind::Ptr) ? x->base : x; };
#endif
            const Type* t = named(a.ty);
            if (a.ty && a.ty->kind == TypeKind::Ptr && none_of(args, [&](const TArg& b) {
                    const Type* u = named(b.ty);
                    return u && u != t && u->is_struct();
                }))
                continue;
#if FTLC_CUDA
            if (waits_for_argument(t)) waiting_insts_.push_back(const_cast<Type*>(t));
            else if (!waits_for_outer(t) && !empty_lib_instance(t)) complete_lazy(t);
#else
            if (!waits_for_outer(t) && !empty_lib_instance(t)) complete_lazy(t);
#endif
        }
    if (!args.empty() && args[0].ty && is_vector_template(td))
        if (Type* t = vector_instance(td, args)) return t;
    if (!args.empty() && args[0].ty && td->runtime && is_hook(td->name, HookId::lib_basic_string))
        if (Type* t = string_instance(args)) return t;
    if (td->runtime && args.size() == 3 && args[0].ty && args[2].ty && args[2].ty->is_struct()
        && is_hook(td->name, HookId::lib_astring))
        if (const TemplateDef* of = instance_template(args[2].ty);
            of && of->runtime && interner().name(of->name) == "allocator")
            if (TemplateDef* bs = hook_template(HookId::lib_basic_string)) return instantiate_class(bs, args);
    if (td->is_alias) return instantiate_alias(td, std::move(args));
    if (Type* t = char_string_instance(td, args)) return t;
    bool dep = td->ttp_index >= 0
        || any_of(args, [&](const TArg& a) {
                   return is_dependent(a.ty) || (!a.ty && !a.tt() && a.vph == 1)
                       || (!a.ty && !a.tt() && !a.obj() && a.vph == 2) || (a.tt() && a.tt()->ttp_index >= 0);
               });
    if (dep) {
        Type* t = dep_type();
        t->tmpl = td;
        for (const TArg& a : args) {
            if (a.ty) {
                t->params.push_back(a.ty);
            } else if (a.tt()) {
                t->params.push_back(tt_marker(a.tt()));
            } else {
                Type* v = arena().make<Type>();
                v->kind = TypeKind::Void;
                v->copy_in = true;
                v->count = a.value;
                v->vph = a.vph;
                v->base = a.vty;
                v->set_nt(a.obj(), a.fn(), a.ref_param);
                t->params.push_back(v);
            }
        }
        return t;
    }
    if (args.size() < td->params.size()) {
        String dk = !ttp_lists_.empty() && targ_name_at_ && pos_ == targ_end_ ? String{} : class_dflt_key(td, args);
        if (auto dm = dk.empty() ? td->dflt_memo.end() : td->dflt_memo.find(dk); dm != td->dflt_memo.end()) {
            args = dm->second;
        } else {
            u32 access_before = access_asked_;
            int diags_before = diag_errors() + diag_warnings();
            args = template_args(td, std::move(args));
            if (!dk.empty() && access_asked_ == access_before && diag_errors() + diag_warnings() == diags_before)
                td->dflt_memo.emplace(std::move(dk), args);
        }
    } else {
        args = template_args(td, std::move(args));
    }
    InstHit& hit = inst_hit(inst_hits_, inst_hash(td, args));
    if (hit.td == td && same_inst_args(hit.args, args)) return hit.t;
    StringView kv = targ_key_view(args);
    auto it = td->class_inst.find(kv);
    if (it != td->class_inst.end()) {
        hit.td = td, hit.args = args, hit.t = it->second;
        return it->second;
    }
    String key(kv);
    SpecAside spec;
    if (spec_pending_) [[unlikely]] spec_aside(spec);
    usize rmark = renamed_toks_.size();
    for (usize i = 0; i < rmark; ++i)
        if (auto [j, sy] = renamed_toks_[i];
            std::none_of(renamed_toks_.begin(), renamed_toks_.begin() + i, [j](auto& x) { return x.first == j; }))
            renamed_toks_.push_back({j, toks_[j].sym}), toks_[j].sym = sy;
    Type* r = instantiate_class_new(td, args, key);
    undo_renames(rmark);
    if (spec.pending) [[unlikely]] spec_back(spec);
    return r;
}

static bool plain_ref(const Type* t) { return t->kind == TypeKind::Ref && !t->mem_of && !t->cv; }
static u64 inst_type_bits(const Type* t) {
    return t && plain_ref(t) ? reinterpret_cast<uptr>(t->base) + 1 + t->pcv + (t->rref ? 4 : 0) : reinterpret_cast<uptr>(t);
}

u64 Parser::inst_hash(const TemplateDef* td, const Vec<TArg>& args) {
    u64 h = reinterpret_cast<uptr>(td) * 0x9E3779B97F4A7C15ull;
    for (const TArg& a : args) {
        if (a.ty && is_arg_pack(a.ty))
            for (const Type* e : a.ty->params) h = (h ^ inst_type_bits(e)) * 0x100000001B3ull;
        else h = (h ^ inst_type_bits(a.ty)) * 0x100000001B3ull;
        h = (h ^ u64(a.value) ^ reinterpret_cast<uptr>(a.obj()) ^ reinterpret_cast<uptr>(a.tt())) * 0x100000001B3ull;
    }
    return h ^ h >> 29;
}

bool Parser::same_value_targ(const TArg& a, const TArg& b) {
    if (a.value != b.value || a.vph != b.vph || a.fn() != b.fn()) return false;
    if (a.obj() == b.obj()) return true;
    return a.obj() && b.obj() && targ_key({a}) == targ_key({b});
}

bool Parser::same_targs(const Vec<TArg>& a, const Vec<TArg>& b) {
    if (a.size() != b.size()) return false;
    for (usize i = 0; i < a.size(); ++i)
        if (a[i].ty != b[i].ty || a[i].value != b[i].value || a[i].obj() != b[i].obj() || a[i].fn() != b[i].fn() || a[i].tt() != b[i].tt()
            || a[i].ref != b[i].ref || a[i].ref_param != b[i].ref_param || a[i].vty != b[i].vty || a[i].vph != b[i].vph)
            return false;
    return true;
}

bool Parser::same_inst_type(const Type* a, const Type* b) {
    return a == b || (a && b && plain_ref(a) && plain_ref(b) && a->base == b->base && a->pcv == b->pcv && a->rref == b->rref
                      && a->copy_in == b->copy_in);
}

bool Parser::same_inst_args(const Vec<TArg>& a, const Vec<TArg>& b) {
    if (a.size() != b.size()) return false;
    for (usize i = 0; i < a.size(); ++i) {
        const TArg &p = a[i], &q = b[i];
        const Type *x = p.ty, *y = q.ty;
        auto differ = [](const void* u, const void* v) { return reinterpret_cast<uptr>(u) ^ reinterpret_cast<uptr>(v); };
        if (u64(p.value ^ q.value) | differ(p.obj(), q.obj()) | differ(p.fn(), q.fn()) | differ(p.tt(), q.tt()) | differ(p.vty, q.vty)
            | u64(p.ref != q.ref) | u64(p.ref_param ^ q.ref_param) | u64(p.vph ^ q.vph))
            return false;
        if (same_inst_type(x, y)) continue;
        if (!x || !y || !is_arg_pack(x) || !is_arg_pack(y) || x->ntv != y->ntv || x->cv || y->cv
            || !std::ranges::equal(x->params, y->params, same_inst_type))
            return false;
    }
    return true;
}

usize Parser::defining_base(const TemplateDef* td) const {
    for (usize j = 0; j < defining_.size(); ++j) {
        const TemplateDef* d = defining_[j]->tmpl;
        if (!d || !d->runtime || d == td) continue;
        for (usize q = td->pos; q < toks_.size(); ++q) {
            Tok k = toks_[q].kind;
            if (k == Tok::LBrace || k == Tok::Semi || k == Tok::LazyBody) break;
            if (k == Tok::Ident && toks_[q].sym == d->name) return j;
        }
    }
    return defining_.size();
}

Type* Parser::instantiate_class_new(TemplateDef* td, Vec<TArg>& args, String& key) {
    Override no_lambda(lambda_auto_types_, nullptr);
    static const u32 make_seq_sym = interner().intern("__ftl_make_seq");
    if (td->runtime && args.size() == 2 && args[0].ty && !args[1].ty && td->name == make_seq_sym) {
        const Entry* e = std_entry(interner().intern("integer_sequence"));
        if (!e || e->kind != EntryKind::Template) fatal(peek().loc(), "integer_sequence is not declared");
        if (args[1].value < 0 || args[1].value > (i64{1} << 20))
            fatal(peek().loc(), "make_integer_sequence of %lld elements (the limit is 1048576)",
                  static_cast<long long>(args[1].value));
        ThinVec<Type*> elems;
        Type* vt = Types::unqual(args[0].ty);
        if (!vt->is_integer() || vt == int_type || vt->is_enum) vt = nullptr;
        for (i64 i = 0; i < args[1].value; ++i) elems.push_back(ntv_type(i, vt));
        Type* pk = make_pack(std::move(elems));
        pk->ntv = true;
        Type* seq = instantiate_class(static_cast<TemplateDef*>(e->p), {args[0], {pk, 0}});
        Type* st = arena().make<Type>();
        st->kind = TypeKind::Struct;
        st->size = 1;
        st->sd = arena().make<StructDef>();
        st->sd->name = interner().intern("__ftl_make_seq<" + key + ">");
        st->sd->complete = true;
        st->sd->add_nested(interner().intern("type"), seq);
        td->class_inst.emplace(std::move(key), st);
        return st;
    }
    if (td->runtime && !td->program_spec && !td->owner && !args.empty() && args.size() <= 3) {
        static const u32 sel[] = {interner().intern("conditional"), interner().intern("remove_reference"),
            interner().intern("remove_cv"), interner().intern("remove_cvref"), interner().intern("remove_pointer"),
            interner().intern("add_pointer"), interner().intern("add_lvalue_reference"),
            interner().intern("add_rvalue_reference"), interner().intern("decay")};
        if (contains(sel, td->name))
            if (const Entry* e = std_entry(interner().intern(String(interner().name(td->name)) + "_t"));
                e && e->kind == EntryKind::Template)
                if (Type* ans = trait_alias(static_cast<TemplateDef*>(e->p), args)) {
                    if (verify_memos()) [[unlikely]] {
                        Type* full = nullptr;
                        no_trait_alias_ = true;
                        softly([&] { return (full = instantiate_alias(static_cast<TemplateDef*>(e->p), args)) != nullptr; });
                        no_trait_alias_ = false;
                        if (!full || !same_type_exact(ans, full) || (ans->kind == TypeKind::Ref) != (full->kind == TypeKind::Ref)
                            || ans->rref != full->rref)
                            fatal(peek().loc(), "internal: built-in selection trait differs from the library's");
                        if (auto it = td->class_inst.find(key); it != td->class_inst.end()) return it->second;
                    }
                    Type* st = arena().make<Type>();
                    st->kind = TypeKind::Struct;
                    st->size = 1;
                    st->sd = arena().make<StructDef>();
                    st->sd->name = instance_name(td, key);
                    st->sd->ns = td->ns;
                    st->sd->tmpl = td;
                    st->sd->complete = true;
                    pair_params(td->params, args, st->sd->bindings);
                    st->sd->add_nested(interner().intern("type"), ans);
                    td->class_inst.emplace(std::move(key), st);
                    return st;
                }
    }
    if ((!td->runtime || soft_depth) && td->constraints() && !check_constraints(td, args))
        fatal(peek().loc(), "template constraint failure for '{}'", String(interner().name(td->name)));
    usize owner = defining_.size();
    bool grows = grows_instance(td, args);
    if (!grows)
        for (const TArg& a : args) owner = min(owner, defining_index(a.ty));
    if (!grows && td->runtime && td->is_class) owner = min(owner, defining_base(td));
    if (!grows && owner == defining_.size() && !td->runtime)
        for (const TArg& a : args)
            if (a.ty && a.ty->is_class() && a.ty->sd && !a.ty->sd->complete && !a.ty->sd->lazy) grows = true;
#if FTLC_CUDA
    auto open_traits = [&] {
        if (!td->runtime || in_runtime() || args.size() != 2 || !args[1].ty || !args[1].ty->is_class()) return false;
        const StructDef* traits = args[1].ty->sd;
        return traits && !traits->complete && !traits->lazy && interner().name(td->name).starts_with("basic_");
    };
    bool on_demand = !grows && (((decl_types_lazy_ || decl_ptr_lazy_) && !td->runtime)
                                || lib_instance_waits(td, args) || open_traits()
#else
    bool on_demand = !grows && (((decl_types_lazy_ || decl_ptr_lazy_) && !td->runtime) || lib_instance_waits(td, args)
#endif
                                || (td->runtime && td->is_class && !defining_.empty() && lazy_mark(td) == 2)
                                || (td->runtime && td->is_class && !in_runtime() && empty_pack_only(args)));
    if (on_demand && owner == defining_.size()) grows = true;
    Type* st = nullptr;
    if (owner == defining_.size() && !grows && !td->partials.empty() && (st = instantiate_partial(td, args, key)))
        return st;
    st = arena().make<Type>();
    st->kind = TypeKind::Struct;
    st->sd = arena().make<StructDef>();
    st->sd->name = instance_name(td, key);
    st->sd->ns = td->ns;
    if (td->owner && td->is_class) st->sd->outer = td->owner;
#if FTLC_CUDA
    if (td->file_own) st->sd->local_id = ++local_classes_;
#endif
    td->class_inst.emplace(key, st);
    if (owner < defining_.size() || grows) {
        st->sd->lazy = true;
        st->sd->tmpl = td;
        st->sd->bindings.reserve(args.size());
        pair_params(td->params, args, st->sd->bindings);
        StructDef* own = grows ? nullptr : defining_[owner];
        lazy_insts_.emplace(st, LazyInst{st, td, std::move(args), std::move(key), own, on_demand});
        if (own) lazy_owned_[own].push_back(st);
        return st;
    }
    instance_now(td, args, key, st);
    return st;
}

bool Parser::contains_type(Type* t, Type* sub, int depth) {
    if (!t || depth > 8) return false;
    if (depth > 0 && same_type(t, sub)) return true;
    if (t->is_class()) {
        if (!t->sd) return false;
        for (auto& [n, a] : t->sd->bindings)
            if (contains_type(a.ty, sub, depth + 1)) return true;
        return false;
    }
    if (contains_type(t->base, sub, depth + 1)) return true;
    return any_of(t->params, [&](Type* p) { return contains_type(p, sub, depth + 1); });
}

bool Parser::grows_instance(TemplateDef* td, const Vec<TArg>& args) {
    for (usize n = defining_.size(), j = n + instantiating_.size(); j-- > 0;) {
        StructDef* d = j < n ? defining_[j] : instantiating_[j - n];
        if (d->tmpl != td || d->bindings.size() != args.size()) continue;
        bool strict = false, ok = true;
        for (usize i = 0; i < args.size() && ok; ++i)
            if (const TArg& o = d->bindings[i].second; !args[i].ty || !o.ty)
                ok = !args[i].ty && !o.ty && args[i].value == o.value && args[i].tt() == o.tt();
        for (usize i = 0; i < args.size() && ok; ++i) {
            const TArg& o = d->bindings[i].second;
            if (!args[i].ty || same_type(args[i].ty, o.ty)) continue;
            if (contains_type(args[i].ty, o.ty, 0)) strict = true;
            else ok = false;
        }
        if (ok && strict) return true;
    }
    return false;
}

#if FTLC_CUDA
#endif
Type* Parser::instantiate_alias(TemplateDef* td, Vec<TArg> args) {
#if FTLC_CUDA
    Type* t = expand_alias(td, std::move(args));
    return in_pattern_ && t == void_type && is(Tok::ColonColon) ? dep_type() : t;
}

Type* Parser::expand_alias(TemplateDef* td, Vec<TArg> args) {
#endif
    if (stack_low()) stack_overflow(nesting_loc());
    if (sfinae_) {
        if (!softly([&] { return args = template_args(td, std::move(args)), true; })) {
            sfinae_fail_ = true;
            return void_type;
        }
    } else {
        args = template_args(td, std::move(args));
    }
#if FTLC_CUDA
    const bool open = in_pattern_
        && (any_of(args, [](const TArg& a) { return !a.ty || is_dependent(a.ty); })
            || (td->owner && is_dependent(td->owner)));
    Override pattern(in_pattern_, open);
#endif
    if (Type* t = char_string_alias(td, args)) return t;
    if (Type* t = rebind_alias(td, args)) return t;
    if (Type* t = trait_alias(td, args)) {
        if (verify_memos() && !(lib_redirects_ & 1)) [[unlikely]] {
            Type* full = t;
            no_trait_alias_ = true;
            softly([&] { return (full = instantiate_alias(td, args)) != nullptr; });
            no_trait_alias_ = false;
            if (!same_type_exact(t, full) || (t->kind == TypeKind::Ref) != (full->kind == TypeKind::Ref)
                || t->rref != full->rref)
                fatal(peek().loc(), "internal: built-in trait alias {} differs from the library's {}",
                      Types::display(t), Types::display(full));
        }
        return t;
    }
    bool memoizable = !in_pattern_ && none_of(args, [](const TArg& a) {
        return is_dependent(a.ty) || (!a.ty && !a.tt() && a.vph)
            || (a.tt() && a.tt()->ttp_index >= 0);
    });
    if (memoizable && td->constraints() && !check_constraints(td, args)) {
        if (sfinae_) return sfinae_fail_ = true, void_type;
        fatal(peek().loc(), "template constraint failure for '{}'", String(interner().name(td->name)));
    }
    String key, context_free_key;
    if (memoizable) {
        StringView kv = targ_key_view(args);
        key.reserve(kv.size() + 1 + sizeof(u64) * 5);
        key = kv;
        u64 ctx[5] = {cur_ns_, u64{in_runtime()}, reinterpret_cast<uptr>(cur_class_), reinterpret_cast<uptr>(body_class_),
                      decl_seq_};
        if (!td->alias_simple) td->alias_simple = simple_tokens(td->pos, false) ? 1 : 2;
        if (td->alias_simple == 1) {
            context_free_key = key;
            context_free_key += '#';
            context_free_key += in_runtime() ? 'r' : 'u';
            context_free_key += decl_types_lazy_ ? 'l' : 'e';
            if (td->owner && has_bases(body_class_)) {
                u64 cls = reinterpret_cast<uptr>(body_class_);
                context_free_key.append(reinterpret_cast<const char*>(&cls), sizeof cls);
            }
        }
        key += '|';
        key.append(reinterpret_cast<const char*>(ctx), sizeof ctx);
        if (auto it = td->alias_inst.find(key); it != td->alias_inst.end()) return it->second;
        if (!context_free_key.empty())
            if (auto it = td->alias_inst.find(context_free_key); it != td->alias_inst.end()) {
                if (it->second != &alias_fails_ && it->second != &alias_fails_surely_) return it->second;
                if (sfinae_) {
                    sure_fail_ |= it->second == &alias_fails_surely_;
                    return sfinae_fail_ = true, void_type;
                }
            }
    }
    if (!td->alias_self) td->alias_self = names_itself(td) ? 1 : 2;
    bool fallback = context_free_key.empty() || td->alias_self == 1 || (td->owner && has_bases(body_class_))
                 || !alias_tree(td);
    u32 access_before = access_asked_;
    int errors_before = diag_hard_errors(), diags_before = diag_errors() + diag_warnings();
    bool sure_before = exchange(sure_fail_, false), failed = false;
    DropTemps drop(fn_);
    SavedState st = save();
    split_pos_ = SIZE_MAX;
    no_gt_ = false;
    push_floor_scope();
    cur_ns_ = td->ns;
    Entry outer{};
    usize self_at = td->alias_self == 1 ? names_itself(td) : 0;
    if (td->owner && td->owner->is_struct()) {
        if (self_at) {
            cur_class_ = body_class_ = nullptr;
            if (const Entry* e = lookup_table(td->name)) outer = *e;
        }
    } else {
        cur_class_ = body_class_ = nullptr;
    }
    Type* entered_from = cur_class_;
    if (td->owner && td->owner->is_struct()) cur_class_ = td->owner;
    auto bind = [&] {
        if (td->owner && td->owner->is_struct()) {
            Type* sv = exchange(cur_class_, entered_from);
            enter_class_scope(td->owner);
            cur_class_ = sv;
        }
        bind_params(td->params, args);
    };
    if (fallback) bind();
    else if (td->owner && td->owner->is_struct()) complete_lazy(td->owner);
    usize hidden_mark = hidden_entries_.size();
    if (outer.p && outer.p != td) {
        declare(td->name, outer.kind, outer.p, outer.value, {});
    } else if (self_at) {
        hide_entry(td->name, td);
        const Entry* e = lookup(td->name);
        if (!e)
            fatal(toks_[self_at].loc(), "'{}' does not name a type: an alias template cannot name itself",
                  String(interner().name(td->name)));
        Entry named = *e;
        unhide_entries(hidden_mark);
        declare(td->name, named.kind, named.p, named.value, {});
    }
    pos_ = td->pos;
    Type* t = void_type;
    bool whole = false;
    auto no_member = [&] {
        bool no = memoizable && !header_type_ && !whole && is(Tok::ColonColon) && peek(1).kind == Tok::Ident
               && !in_runtime() && t->is_class() && t->sd->complete && !t->sd->lazy && !is_dependent(t)
               && !names_member(t, peek(1).sym);
        sure_fail_ = sure_fail_ || no;
        return no;
    };
    auto parse = [&] {
        if (!fallback) {
            bool stop = false;
            bool fail_before = sfinae_fail_;
            t = subst(td->tree, td, args, fallback, &stop);
            if (!fallback) {
#ifdef FTL_CHECKED
                usize at = pos_;
                bind();
                pos_ = td->pos;
                Type* parsed = type_name();
                if (stop ? pos_ != at || parsed != t : !is(Tok::Semi) || !same_type_exact(parsed, t))
                    fatal(toks_[td->pos].loc(), "internal: an alias template's substituted type is not its parse");
                pos_ = at;
#endif
                return whole = !stop;
            }
            if (sfinae_) sfinae_fail_ = fail_before;
            bind();
            pos_ = td->pos;
        }
        t = type_name(), whole = is(Tok::Semi);
        return whole;
    };
    if (!sfinae_) {
        parse();
        if (no_member())
            fatal(peek(1).loc(), "no type named '{}' in '{}'", String(interner().name(peek(1).sym)),
                  Types::display(t));
    } else if (!softly([&] { return parse() || (no_member(), false); })) {
        failed = sfinae_fail_ = true;
        if (!t) t = void_type;
    }
    unhide_entries(hidden_mark);
    pop_scope();
    restore(st);
    bool surely = sure_fail_;
    sure_fail_ = surely || sure_before;
#if FTLC_CUDA
    if (memoizable && whole && !(sfinae_ ? failed : sfinae_fail_) && diag_hard_errors() == errors_before) {
        if (!context_free_key.empty() && access_asked_ == access_before
#else
    if (memoizable && !(sfinae_ ? failed : sfinae_fail_) && diag_hard_errors() == errors_before) {
        if (!context_free_key.empty() && whole && access_asked_ == access_before
#endif
            && diag_errors() + diag_warnings() == diags_before)
            td->alias_inst.emplace(std::move(context_free_key), t);
        td->alias_inst.emplace(std::move(key), t);
    } else if (failed && !context_free_key.empty() && access_asked_ == access_before
               && diag_errors() + diag_warnings() == diags_before && !names_incomplete(args)) {
        td->alias_inst.emplace(std::move(context_free_key), surely ? &alias_fails_surely_ : &alias_fails_);
    }
    if (in_pattern_ && !is_dependent(t) && any_dependent(args))
        for (usize k = td->pos; toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof; ++k)
            if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_decltype) return dep_type();
    return t;
}

void Parser::note_no_abbrev() {
    usize page = pos_ >> 12;
    if (page >= no_abbrev_.size()) no_abbrev_.resize(page + 1);
    if (!no_abbrev_[page]) no_abbrev_[page] = arena().make<Array<u64, 64>>()->data();
    no_abbrev_[page][(pos_ >> 6) & 63] |= u64{1} << (pos_ & 63);
}

void Parser::hide_entry(u32 sym, const void* p) {
    if (sym >= table_.size()) return;
    Vec<Entry>& st = table_[sym];
    for (usize i = st.size(); i-- > 0;)
        if (st[i].p == p) {
            hidden_entries_.push_back({sym, i, st[i]});
            st.erase(st.begin() + i);
            forget_lookup(sym);
            return;
        }
}

Type* Parser::alias_type() {
    SrcLoc at = peek().loc();
    bool sv = exchange(in_type_arg_, true);
    Type* t = type_name();
    in_type_arg_ = sv;
    if (is_ctad_placeholder(t) && !in_runtime())
        fatal(at, "use of class template '{}' requires template arguments in an alias declaration",
              t->tmpl ? String(interner().name(t->tmpl->name)).c_str() : "?");
    return t;
}

usize Parser::names_itself(const TemplateDef* td) const {
    for (usize k = td->pos; toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof; ++k)
        if (toks_[k].kind == Tok::Ident && toks_[k].sym == td->name && toks_[k - 1].kind != Tok::ColonColon
            && toks_[k - 1].kind != Tok::Dot && toks_[k - 1].kind != Tok::Arrow)
            return k;
    return 0;
}

static bool names_no_value(const Token* toks, usize k) {
    for (; toks[k].kind != Tok::Semi; ++k) {
        Tok t = toks[k].kind, n = toks[k + 1].kind;
        if (t == Tok::Star || t == Tok::Amp || t == Tok::AmpAmp) {
            if (n != Tok::Gt && n != Tok::Shr && n != Tok::Comma && n != Tok::Semi && n != Tok::Star && n != Tok::Amp
                && n != Tok::AmpAmp && n != Tok::Ellipsis && n != Tok::KwConst && n != Tok::KwVolatile)
                return false;
        } else if (t != Tok::Ident && t != Tok::ColonColon && t != Tok::Lt && t != Tok::Gt && t != Tok::Shr
                   && t != Tok::Comma && t != Tok::Ellipsis && !(t > Tok::PPNumber && t < Tok::EmbedLit)) {
            return false;
        }
    }
    return true;
}

bool Parser::alias_tree(TemplateDef* td) {
    if (td->tree_state) return td->tree_state == 1;
    td->tree_state = 2;
    if (!names_no_value(toks_.data(), td->pos)) return false;
    DropTemps drop(fn_);
    SavedState st = save();
    split_pos_ = SIZE_MAX;
    no_gt_ = false;
    push_floor_scope();
    cur_ns_ = td->ns;
    cur_class_ = body_class_ = nullptr;
    if (td->owner && td->owner->is_struct()) enter_class_scope(td->owner), cur_class_ = td->owner;
    bind_placeholders(td);
    pos_ = td->pos;
    bool sv_mode = exchange(tree_mode_, true);
#if FTLC_CUDA
    bool sv_lossy = exchange(tree_lossy_, false);
#else
    tree_lossy_ = false;
#endif
    Type* t = nullptr;
    bool ok = softly([&] {
        in_pattern_ = true;
        return (t = type_name()) != nullptr && is(Tok::Semi);
    });
    tree_mode_ = sv_mode;
    pop_scope();
    restore(st);
#if FTLC_CUDA
    if (bool lossy = exchange(tree_lossy_, sv_lossy); ok && !lossy && tree_ok(t, td)) td->tree = t, td->tree_state = 1;
#else
    if (ok && !tree_lossy_ && tree_ok(t, td)) td->tree = t, td->tree_state = 1;
#endif
    return td->tree_state == 1;
}

Type* Parser::tree_template_id(TemplateDef* td, Vec<TArg> args) {
    auto* n = arena().make<DepNode>();
    n->op = DepOp::TemplateId, n->pos = u32(pos_), n->tmpl = td, n->targs = std::move(args);
    if (usize at = targ_name_at_; at && pos_ == targ_end_ && n->targs.size() < td->params.size())
        tree_lossy_ |= toks_[at].kind == Tok::Ident && ttp_lists_.contains(toks_[at].sym);
    Type* t = dep_type();
    t->tmpl = td;
    t->set_dep(n);
    return t;
}

static bool is_value_placeholder(const TArg& a, const TemplateDef* td) {
    usize i = value_param_index(a.value);
    return a.vph == 1 && is_value_param(a.value) && i < td->params.size() && !td->params[i].is_type
        && !td->params[i].is_template && !td->params[i].is_pack;
}
static bool is_type_pack(const Type* t) { return t->kind == TypeKind::TParam && t->pack && !t->ntv && !t->cv; }

bool Parser::tree_ok(Type* t, const TemplateDef* td) const {
    if (t->cv) return false;
    if (t->kind == TypeKind::TParam) return !t->pack && !t->ntv;
    if (t->kind != TypeKind::Dep) return !is_dependent(t);
    const DepNode* n = t->dep();
    if (!n || t->count == Type::ctad_count) return false;
    if (n->op == DepOp::Member) return tree_ok(n->qual, td);
    for (const TArg& a : n->targs)
        if (a.ty ? !is_type_pack(a.ty) && !tree_ok(a.ty, td) : !a.tt() && !is_value_placeholder(a, td)) return false;
    return true;
}

Type* Parser::subst(Type* t, const TemplateDef* td, const Vec<TArg>& args, bool& fallback, bool* stop) {
    if (t->kind == TypeKind::TParam) {
        auto i = usize(t->count);
        if (i >= args.size() || !args[i].ty) return fallback = true, nullptr;
        return args[i].ty;
    }
    if (t->kind != TypeKind::Dep) return t;
    const DepNode* n = t->dep();
    if (n->op == DepOp::Member) {
        Type* q = subst(n->qual, td, args, fallback, stop);
        if (!q || (stop && *stop)) return q;
        pos_ = n->pos;
        TemplateDef* tmpl = nullptr;
        Type* m = member_type(q, n->sym, toks_[n->pos + 1].loc(), tmpl);
        if (!m && stop && !tmpl && sfinae_ && sfinae_fail_) return *stop = true, q;
        if (!m) return fallback = true, nullptr;
        return m;
    }
    Vec<TArg> targs;
    for (TArg a : n->targs) {
        if (a.ty && is_type_pack(a.ty)) {
            auto i = usize(a.ty->count);
            Type* pk = i < args.size() ? args[i].ty : nullptr;
            if (!pk || pk->kind != TypeKind::TParam || !pk->pack || pk->count != Type::unknown_count)
                return fallback = true, nullptr;
            for (Type* el : pk->params) {
                TArg e;
                if (el->kind == TypeKind::Void && el->tmpl) e.set_tt(el->tmpl);
                else e.ty = el;
                targs.push_back(e);
            }
            continue;
        }
        if (a.ty) {
            if (!(a.ty = subst(a.ty, td, args, fallback, nullptr))) return nullptr;
        } else if (usize i = a.tt() ? usize(a.tt()->ttp_index) : value_param_index(a.value);
                   (a.tt() && a.tt()->ttp_index >= 0) || (!a.tt() && a.vph == 1)) {
            if (!a.tt() || i >= args.size() || args[i].ty || !args[i].tt() != !a.tt() || args[i].obj() || args[i].fn() || args[i].ref_param)
                return fallback = true, nullptr;
            a = args[i];
        }
        targs.push_back(a);
    }
    TemplateDef* tmpl = n->tmpl;
    if (auto i = usize(tmpl->ttp_index); tmpl->ttp_index >= 0)
        if (!(i < args.size() && (tmpl = args[i].tt()))) return fallback = true, nullptr;
    pos_ = n->pos;
    return instantiate_class(tmpl, std::move(targs));
}

bool Parser::alias_deduce(TemplateDef* g, Vec<Expr*>& args, Vec<TArg>& bound, const CtadFixed& fixed) {
    if (!g->guide_ret) return deduce_impl(g, args, bound, nullptr, &fixed);
    if (!g->pattern && !g->params.empty()) build_pattern(g);
    Type* rt = g->params.empty() || !g->pattern || g->pattern->kind != TypeKind::Func ? nullptr : g->pattern->base;
    if (!rt || rt->kind != TypeKind::Dep) return deduce(g, args, bound);
    Vec<TArg> at;
    for (usize i = 0; i < rt->params.size(); ++i)
        if (Type* p = rt->params[i]; p->kind == TypeKind::TParam && !p->pack && !p->cv && p->count >= 0) at.resize(i + 1), at[i].ty = p;
    CtadFixed out;
    for (auto& [i, a] : fixed)
        if (TArg b = a; i < at.size() && at[i].ty && (!a.ty || (b.ty = ctad_subst(a.ty, at))))
            out.push_back({usize(at[i].ty->count), b});
    return deduce_impl(g, args, bound, nullptr, &out);
}

bool Parser::simple_tokens(usize from, bool in_targs, bool groups) const {
    int angles = 0, parens = 0;
    for (usize k = from;; ++k) {
        const Token& tk = toks_[k];
        if (parens > 0 && (tk.kind == Tok::RParen || tk.kind == Tok::Lt || tk.kind == Tok::Gt || tk.kind == Tok::Shr
                           || tk.kind == Tok::Comma || tk.kind == Tok::Assign)) {
            parens -= tk.kind == Tok::RParen;
            continue;
        }
        switch (tk.kind) {
            case Tok::LParen: {
                Tok b = toks_[k - 1].kind;
                if (!groups || !(b == Tok::Lt || b == Tok::LParen || b == Tok::Comma || b == Tok::Bang || b == Tok::Tilde
                                 || b == Tok::Question || b == Tok::Colon || (b >= Tok::Plus && b <= Tok::Caret)
                                 || (b >= Tok::Le && b <= Tok::Shl)))
                    return false;
                ++parens;
                break;
            }
            case Tok::Eof:
            case Tok::LBrace:
            case Tok::LBrack:
            case Tok::KwSizeof:
            case Tok::KwNoexcept: return false;
            case Tok::Semi: return !in_targs && angles == 0;
            case Tok::Lt: ++angles; break;
            case Tok::Gt:
            case Tok::Shr:
                angles -= tk.kind == Tok::Shr ? 2 : 1;
                if (angles < 0) return in_targs && angles == -1 && (tk.kind == Tok::Gt || groups);
                break;
            case Tok::Comma:
            case Tok::Assign:
                if (angles == 0) return in_targs;
                break;
            case Tok::Ident: {
                StringView n = interner().name(tk.sym);
                if (n == "decltype" || n == "requires" || n == "alignof" || n == "this" || n.starts_with("__")) return false;
                break;
            }
            default: break;
        }
    }
}

const TemplateDef* Parser::instance_template(Type* t) const {
    if (t->sd->tmpl || !t->sd->lazy) return t->sd->tmpl;
    auto it = lazy_insts_.find(t);
    return it == lazy_insts_.end() ? nullptr : it->second.td;
}

Type* Parser::vector_instance(const TemplateDef* td, const Vec<TArg>& args) {
    if (args.size() >= 2 && args[1].ty) {
        Type* a = args[1].ty;
        if (a->kind == TypeKind::TParam) return nullptr;
        if (!td->class_fwd && program_allocator(a)) return nullptr;
    }
    if (args[0].ty->kind == TypeKind::TParam && args[0].ty->pack) return nullptr;
    if (args[0].ty->kind == TypeKind::Ref) [[unlikely]]
        fatal(toks_[pos_ ? pos_ - 1 : 0].loc(), "forming pointer to reference type '{}' (std::vector<{}>)",
              Types::display(args[0].ty), Types::display(args[0].ty));
    Type* t = Types::vector(args[0].ty);
    if (!t->sd->tmpl) {
        t->sd->tmpl = const_cast<TemplateDef*>(td);
        t->sd->bindings.push_back({td->params[0].sym, {t->base, 0}});
    }
    if (args.size() >= 2 && args[1].ty && t->sd->bindings.size() == 1)
        t->sd->bindings.push_back({td->params[1].sym, args[1]});
    return t;
}

void Parser::vector_bindings(Type* t) {
    StructDef* sd = t->sd;
    if (sd->bindings.size() != 1 || sd->tmpl->params.size() < 2) return;
    TemplateDef* atd = named_template("allocator");
    Type* a = atd ? instantiate_class(atd, {{t->base, 0}}) : nullptr;
    if (sd->bindings.size() == 1) sd->bindings.push_back({sd->tmpl->params[1].sym, {a, 0}});
}

bool Parser::program_allocator(Type* a) {
    if (!a) return false;
    const TemplateDef* of = a->is_class() ? instance_template(a) : a->kind == TypeKind::Dep ? a->tmpl : nullptr;
    if (!a->is_class() && !of) return false;
    if (of && of->runtime && interner().name(of->name) == "allocator") return false;
    return !of || of->ttp_index < 0;
}

TemplateDef* Parser::named_template(StringView name) {
    u32 sym = interner().intern(name);
    const Entry* e = std_entry(sym);
    return e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr;
}

Type* Parser::rebind_alias(TemplateDef* td, const Vec<TArg>& args) {
    if (!td->runtime || args.size() != 2 || !args[0].ty || !args[1].ty || !args[0].ty->is_class()
        || !args[0].ty->sd->tmpl || args[0].ty->sd->bindings.empty() || interner().name(td->name) != "__ftl_rebind0")
        return nullptr;
    Vec<TArg> a;
    for (auto& [sym, arg] : args[0].ty->sd->bindings) a.push_back(arg);
    a[0] = args[1];
    return instantiate_class(args[0].ty->sd->tmpl, std::move(a));
}

void Parser::note_program_spec(TemplateDef* td, Type* arg, usize pattern) {
    program_specs_ = td->program_spec = true;
    if (interner().name(td->name) != "iterator_traits") return;
    lib_redirects_ |= 1;
    if (arg) {
        iter_spec_keys_.insert(reinterpret_cast<uptr>(Types::unqual(arg)));
        return;
    }
    u32 name = 0;
    usize k = pattern + 1;
    if (toks_[k].kind == Tok::Ident) name = toks_[k++].sym;
    const Entry* e = name && toks_[k].kind == Tok::Lt ? lookup(name) : nullptr;
    if (e && e->kind == EntryKind::Template) iter_spec_keys_.insert(reinterpret_cast<uptr>(e->p));
    else iter_spec_any_ = true;
}

Type* Parser::program_traits(Type* i) {
    if (!i->is_class() || !i->sd || is_dependent(i)) return nullptr;
    if (!iter_spec_any_ && !iter_spec_keys_.contains(reinterpret_cast<uptr>(i))
        && !(i->sd->tmpl && iter_spec_keys_.contains(reinterpret_cast<uptr>(i->sd->tmpl))))
        return nullptr;
    TemplateDef* tr = named_template("iterator_traits");
    if (!tr || contains(iter_traits_busy_, i)) return nullptr;
    iter_traits_busy_.push_back(i);
    Type* t = instantiate_class(tr, {TArg{i}});
    if (t && t->is_struct() && t->sd && t->sd->lazy) complete_lazy(t);
    iter_traits_busy_.pop_back();
    if (!t || !t->is_struct() || !t->sd || (t->sd->spec_of != tr && (!t->sd->partial || t->sd->partial->runtime)))
        return nullptr;
    return t;
}

Type* Parser::iter_traits_arg(TemplateDef* td, Vec<TArg>& args) {
    static const u32 readers[] = {interner().intern("iter_value_t"), interner().intern("iter_difference_t"),
                                  interner().intern("__ftl_iter_is"), interner().intern("__ftl_ra_legacy"),
                                  interner().intern("__ftl_single_pass_it")},
                     members[] = {interner().intern("value_type"), interner().intern("difference_type"),
                                  interner().intern("iterator_concept"), interner().intern("iterator_category")};
    const u32* r = find(readers, td->name);
    if (!td->runtime || args.empty() || !args[0].ty || r == std::end(readers)) return nullptr;
    Type* t = program_traits(Types::unqual(args[0].ty->kind == TypeKind::Ref ? Types::pointee(args[0].ty) : args[0].ty));
    if (!t) return nullptr;
    complete_lazy(t);
    auto member = [&](u32 m) {
        Type* found = nullptr;
        class_or_base(t, [&](Type* c) { return (found = c->sd->nested_named(m)) != nullptr; });
        return found;
    };
    args[0].ty = t;
    if (r - readers < 2) return member(members[r - readers]);
    if (!member(members[2]) && !member(members[3]))
        if (const Entry* e = std_entry(interner().intern("__ftl_no_iter")); e && e->kind == EntryKind::Type)
            args[0].ty = static_cast<Type*>(e->p);
    return nullptr;
}

ConceptDef* Parser::concept_redirect(TemplateDef* td, ConceptDef*& cd, Vec<TArg>& args, Type*& tag) {
    static const u32 ra = interner().intern("__ftl_ra"), readable = interner().intern("indirectly_readable"),
                     contig = interner().intern("contiguous_iterator");
    auto library = [&](StringView name) {
        u32 s = interner().intern(name);
        (void)std_entry(s);
        return concept_named(s, 0);
    };
    if (!td->runtime || args.size() != 1 || !args[0].ty
        || (td->name != ra && td->name != readable && td->name != contig)) {
        if (lib_redirects_ & 1) iter_traits_arg(td, args);
        return nullptr;
    }
    if (td->name == readable) return lib_redirects_ & 2 ? library("__ftl_rvref_ok") : nullptr;
    if (!(lib_redirects_ & 1) || !program_traits(Types::unqual(args[0].ty))) return nullptr;
    if (td->name == contig) {
        if (ConceptDef* c = library("__ftl_contiguous_tr")) cd = c;
        return nullptr;
    }
    const Entry* e = std_entry(interner().intern("random_access_iterator_tag"));
    if (!e || e->kind != EntryKind::Type) return nullptr;
    tag = static_cast<Type*>(e->p);
    return concept_named(interner().intern("__ftl_iter_is"), 0);
}

Type* Parser::shape_alias(StringView n, Type* t) {
    if (n.starts_with("iter_")) {
        if (!shape_iterator(t)) return nullptr;
        if (n == "iter_reference_t") return collapse_ref(Types::pointee(t), false);
        if (n == "iter_rvalue_reference_t") return collapse_ref(Types::pointee(t), true);
        if (n == "iter_value_t") return t->base->kind == TypeKind::Array ? nullptr : Types::unqual(t->base);
        if (n == "iter_difference_t") return long_type;
        return nullptr;
    }
    if (unref(t)->kind != TypeKind::Array) return nullptr;
    if (n == "__ranges_borrowed_iterator_t") {
        if (t->kind != TypeKind::Ref || t->rref) return nullptr;
    } else if (n != "__ftl_it_t" && n != "__ftl_se_t") return nullptr;
    Type* item = shape_range_item(t);
    return item ? Types::ptr(item) : nullptr;
}

Type* Parser::trait_alias(TemplateDef* td, Vec<TArg>& args) {
    if (!td->runtime || args.empty() || td->owner || no_trait_alias_) return nullptr;
    StringView n = interner().name(td->name);
    if (args.size() == 1 && args[0].ty && !args[0].vph && !program_specs_ && (n.starts_with("iter_") || n.starts_with("__")))
        return shape_alias(n, args[0].ty);
    if (!n.ends_with("_t")) return nullptr;
    if (program_specs_) {
        if (lib_redirects_ & 1)
            if (Type* m = iter_traits_arg(td, args)) return m;
        if (const Entry* c = lookup_q(qual_std, interner().intern(n.substr(0, n.size() - 2)));
            c && c->kind == EntryKind::Template && static_cast<TemplateDef*>(c->p)->program_spec)
            return nullptr;
    }
    auto plain = [](const TArg& a) { return a.ty && !a.vph && !is_dependent(a.ty); };
    auto flag = [](const TArg& a) { return !a.ty && !a.vph && !a.obj() && !a.fn() && !a.tt(); };
    if (n == "conditional_t" && args.size() == 3 && flag(args[0]) && plain(args[1]) && plain(args[2]))
        return args[args[0].value ? 1 : 2].ty;
    if (n == "enable_if_t" && args.size() == 2 && flag(args[0]) && args[0].value && plain(args[1])) return args[1].ty;
    if (n == "invoke_result_t") return closure_call_result(args);
    if (args.size() != 1 || !args[0].ty || (!n.starts_with("remove_") && !n.starts_with("add_") && n != "decay_t"))
        return nullptr;
    Type* t = args[0].ty;
    if (args[0].vph || is_dependent(t)) return nullptr;
    auto no_cv = [](Type* u) { return u->kind == TypeKind::Array ? Types::unqual_elems(u) : Types::unqual(u); };
    Type* u = t->kind == TypeKind::Ref ? Types::pointee(t) : t;
    bool abominable = t->kind == TypeKind::Func && (t->fn_const || t->fn_vol || t->mref);
    if (n == "remove_reference_t") return u;
    if (n == "remove_cvref_t") return t->kind == TypeKind::Func ? t : no_cv(u);
    if (n == "remove_cv_t") return t->kind == TypeKind::Func || t->kind == TypeKind::Ref ? t : no_cv(t);
    if (n == "decay_t") {
        if (u->kind == TypeKind::Array) return Types::ptr(u->base);
        if (u->kind == TypeKind::Func) return abominable ? t : Types::ptr(u);
        return no_cv(u);
    }
    if (n == "add_lvalue_reference_t" || n == "add_rvalue_reference_t")
        return t->kind == TypeKind::Void || abominable ? t : collapse_ref(t, n[4] == 'r');
    if (n == "add_pointer_t") return abominable ? t : Types::ptr(u);
    if (n == "remove_pointer_t") return t->kind == TypeKind::Ptr && !t->nullp && !t->mem_of ? Types::pointee(t) : t;
    return nullptr;
}

Type* Parser::closure_call_result(const Vec<TArg>& args) {
    if (args.size() != 2 || !args[0].ty || args[0].vph || is_dependent(args[0].ty)) return nullptr;
    const Type* pk = args[1].ty;
    if (!pk || pk->kind != TypeKind::TParam || !pk->pack || pk->ntv || pk->count != Type::unknown_count) return nullptr;
    for (Type* a : pk->params)
        if (!a || a->vph || is_dependent(a)) return nullptr;
    Type* f = unref(args[0].ty);
    if (!f->is_class() || !f->sd || !f->sd->is_closure) return nullptr;
    Type* r = nullptr;
    ++decltype_depth_;
    softly([&] {
        Vec<Expr*> es;
        for (Type* a : pk->params) es.push_back(declval_expr(a));
        Expr* e = method_call(declval_expr(args[0].ty), S_operator_call, es, SrcLoc{});
        if (e && e->kind == ExprKind::Call && !e->xvalue && !e->ty->is_class() && e->ty->kind != TypeKind::Ref
            && e->ty->kind != TypeKind::Array && e->ty->kind != TypeKind::Func && e->ty->kind != TypeKind::Void)
            r = e->ty;
        return e != nullptr;
    });
    --decltype_depth_;
    return r;
}

Type* Parser::string_instance(const Vec<TArg>& args) {
    if (args.size() >= 3 && args[1].ty && args[2].ty)
        if (TemplateDef* aware = program_allocator(args[2].ty) ? hook_template(HookId::lib_astring) : nullptr)
            return instantiate_class(aware, args);
    if (args[0].ty->kind == TypeKind::Char && (args.size() < 2 || (args[1].ty && char_traits_of_char(args[1].ty)))
        && (args.size() < 3 || !args[2].ty || !is_dependent(args[2].ty)))
        return string_type;
    return nullptr;
}

Type* Parser::char_string_alias(TemplateDef* td, const Vec<TArg>& args) {
    if (!td->runtime || args.size() < 2 || !args[0].ty || !args[1].ty) return nullptr;
    if (interner().name(td->name) != "basic_string_view") return nullptr;
    TemplateDef* us = named_template("__ftl_ustring_view");
    if (!us) return nullptr;
    return instantiate_class(us, {args[0], args[1]});
}

bool Parser::char_traits_of_char(const Type* tr) {
    return tr->kind == TypeKind::Struct && tr->sd->tmpl && tr->sd->tmpl->runtime
        && is_hook(tr->sd->tmpl->name, HookId::lib_char_traits) && !tr->sd->bindings.empty()
        && tr->sd->bindings[0].second.ty && tr->sd->bindings[0].second.ty->kind == TypeKind::Char;
}

Type* Parser::char_string_instance(TemplateDef* td, const Vec<TArg>& args) {
    if (!td->runtime || args.empty() || !args[0].ty || args[0].ty->kind != TypeKind::Char) return nullptr;
    if (args.size() >= 2 && (!args[1].ty || !char_traits_of_char(args[1].ty))) return nullptr;
    if (interner().name(td->name) != "__ftl_ustring_view") return nullptr;
    const Entry* e = lookup_q(qual_std, interner().intern("string_view"));
    return e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
}

void Parser::instance_now(TemplateDef* td, const Vec<TArg>& args, const String& key, Type* st) {
    StructDef* sd = st->sd;
    sd->tmpl = td;
    sd->ns = td->ns;
    sd->bindings.clear();
    sd->bindings.reserve(args.size());
    pair_params(td->params, args, sd->bindings);
    if (td->class_fwd) {
        td->pending.push_back(st);
        return;
    }
    if (++class_inst_depth_ > max_inst_depth) inst_depth_exceeded("class", interner().name(sd->name));
    class_inst_at_.resize(class_inst_depth_ - 1);
    class_inst_at_.push_back({st, pos_, fn_});
    build_instance(td, args, key, st, [&] { class_instance_body(td, st); });
    --class_inst_depth_;
}

void Parser::unbuild_instance(TemplateDef* td, const Vec<TArg>& args, const String& key, Type* st, const Type& before) {
    StructDef* sd = st->sd;
    Type* quals = st->quals;
    Type* pc = st->ptr_cache;
    *st = before;
    st->sd = sd, st->quals = quals, st->ptr_cache = pc;
    u32 name = sd->name;
    *sd = StructDef{};
    sd->name = name;
    sd->ns = td->ns;
    if (td->owner && td->is_class) sd->outer = td->owner;
    sd->lazy = true;
    sd->tmpl = td;
    pair_params(td->params, args, sd->bindings);
    if (auto it = lazy_insts_.find(st); it != lazy_insts_.end()) quiet_lazy_ -= it->second.quiet;
    lazy_insts_.insert_or_assign(st, LazyInst{st, td, args, key, nullptr, false});
    if (st->quals) Types::sync_quals(st);
}

void Parser::inst_depth_exceeded(const char* what, StringView name) {
    soft_depth = 0;
    recover_jmp = nullptr;
    if (name.size() > 200) name = name.substr(0, 200);
    fatal(peek().loc(),
          "template instantiation depth exceeds the maximum of %u (instantiating %s '%.*s'; the limit is fixed: "
          "-ftemplate-depth= has no effect)",
          max_inst_depth, what, int(name.size()), name.data());
}

usize Parser::defining_index(const Type* t, int depth) const {
    usize best = defining_.size();
    if (!t || depth > 6) return best;
    if (t->is_class() && t->sd) {
        if (t->sd->lazy) {
            if (auto it = lazy_insts_.find(t); it != lazy_insts_.end())
                for (usize i = 0; i < defining_.size(); ++i)
                    if (defining_[i] == it->second.owner) return i;
            return best;
        }
        if (t->sd->complete) return best;
        for (usize i = 0; i < defining_.size(); ++i)
            if (defining_[i] == t->sd) return i;
        return best;
    }
    best = min(best, defining_index(t->base, depth + 1));
    for (const Type* p : t->params) best = min(best, defining_index(p, depth + 1));
    return best;
}

void Parser::complete_lazy_slow(const Type* t) {
    if (complete_nested(t)) return;
    auto it = lazy_insts_.find(t);
    if (it == lazy_insts_.end()) return;
    LazyInst l = std::move(it->second);
    lazy_insts_.erase(it);
    quiet_lazy_ -= l.quiet;
    l.st->sd->lazy = false;
    bool sv_lazy_types = exchange(decl_types_lazy_, false);
    l.st->sd->bindings.clear();
    if (l.td->partials.empty() || !instantiate_partial(l.td, l.args, l.key, l.st)) instance_now(l.td, l.args, l.key, l.st);
    decl_types_lazy_ = sv_lazy_types;
}

void Parser::complete_grown_slow(const Type* t) {
    if (complete_nested(t)) return;
    if (auto it = lazy_insts_.find(t); it != lazy_insts_.end() && !it->second.owner) complete_lazy_slow(t);
}

void Parser::flush_lazy(StructDef* owner) {
    for (;;) {
        auto own = lazy_owned_.find(owner);
        if (own == lazy_owned_.end()) return;
        Vec<const Type*> ts = std::move(own->second);
        lazy_owned_.erase(own);
        for (const Type* t : ts) {
            auto it = lazy_insts_.find(t);
            if (it == lazy_insts_.end() || it->second.owner != owner) continue;
            if (it->second.on_demand) it->second.owner = nullptr;
            else complete_lazy(t);
        }
    }
}

int Parser::lazy_mark(TemplateDef* td) {
    if (td->lazy_marked < 0) {
        usize k = td->pos + 2;
        while (toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof) ++k;
        bool named = toks_[k].kind == Tok::LBrace && toks_[k + 1].kind == Tok::KwUsing && toks_[k + 2].kind == Tok::Ident;
        StringView n = named ? interner().name(toks_[k + 2].sym) : StringView{};
        td->lazy_marked = n == "__ftl_lazy_members" ? 1 : n == "__ftl_lazy_class" ? 2 : 0;
    }
    return td->lazy_marked;
}

#if FTLC_CUDA
void Parser::instance_body(TemplateDef* td, TemplateDef* ps, Type* st, const Vec<MemberText>* more) {
#else
void Parser::instance_body(TemplateDef* td, TemplateDef* ps, Type* st) {
#endif
    StructDef* sd = st->sd;
    SavedState s = enter_template(td->ns);
    cur_class_ = nullptr;
    this_var_ = nullptr;
    bool inner = td->owner && td->is_class;
    if (inner && !ps) {
        enter_class_scope(td->owner);
        sd->outer = td->owner;
        push_scope();
    } else if (inner) {
        sd->outer = td->owner;
        if (!ps->owner) ps->owner = td->owner;
        partial_owner_scope(ps);
    }
    if (inner && !ps && td->def && td->def->outer)
        bind_params(td->def->outer->params, td->owner->sd->bindings);
    bind_template_params(sd->bindings);
    declare(td->name, EntryKind::Type, st, 0, {});
    if (td->runtime && lazy_members_marked(ps ? ps : td)) {
        sd->vec_members = is_hook(td->name, HookId::lib_vec_members);
        sd->lazy_members = arena().make<LazyMembers>();
    }
    if (sd->lazy_members) sd->lazy_members->cls = st;
    pos_ = ps ? ps->body_pos : td->pos + 2;
    usize kw = ps ? ps->args_pos - 2 : td->pos;
    if ((!ps || ps->args_pos >= 2) && toks_[kw].kind == Tok::Ident && toks_[kw].sym == S_union)
        sd->is_union = true;
    bool sv_s = sfinae_, sv_f = sfinae_fail_, sv_pat = in_pattern_;
#if FTLC_CUDA
    sfinae_ = sfinae_fail_ = false;
#else
    sfinae_ = false;
#endif
    in_pattern_ = false;
#if FTLC_CUDA
    if (!more) {
        if (!ps) packed_body_ = toks_[td->pos].suffix, instantiating_.push_back(sd);
        class_body(st, sd->name);
        if (!ps) instantiating_.pop_back();
        if (!added_members_.empty())
            if (auto it = added_members_.find(sd->body_begin - 1); it != added_members_.end()) more = &it->second;
    }
    if (more) add_members(st, Vec<MemberText>(*more));
#else
    if (!ps) packed_body_ = toks_[td->pos].suffix, instantiating_.push_back(sd);
    class_body(st, sd->name);
    if (!ps) instantiating_.pop_back();
#endif
    sfinae_ = sv_s;
    sfinae_fail_ = sv_f;
    in_pattern_ = sv_pat;
    if (inner) pop_scope();
    pop_scope();
    restore(s);
    if (!td->members.empty()) define_static_members(st);
    if (td->owner && td->owner->is_struct() && td->owner->sd->tmpl
        && (!td->owner->sd->tmpl->members.empty() || td->owner->sd->tmpl->owner))
        define_member_template_statics(st);
}

#if FTLC_CUDA
bool Parser::other_text_of_template(TemplateDef* td, TemplateDef* ps, usize again) {
    Vec<MemberText> added;
    if (!members_of_other_text(ps ? ps->body_pos : td->pos + 2, again, td->name, added)) return false;
    if (added.empty()) return true;
    for (Type* st : instances_so_far(td))
        if (st && st->is_struct() && st->sd->tmpl == td && st->sd->complete && st->sd->partial == ps)
            instance_body(td, ps, st, &added);
    return true;
}

#endif
void Parser::class_instance_body(TemplateDef* td, Type* st) {
    instance_body(td, nullptr, st);
    for (TemplateDef* def : td->nested_defs)
        if (def->outer) define_member_class_template(st, def);
        else for (auto& [sym, t] : nested_def_owner(st, def)->sd->nested)
            if (sym != def->name || !primary_args_written(def)) continue;
            else if (t->is_enum) define_nested_class(st, def);
            else if (t->is_struct() && t->sd && !t->sd->complete && !t->sd->lazy) {
                t->sd->lazy = true;
                nested_pending_[t] = {st, def};
            }
}

void Parser::define_member_class_template(Type* cls, TemplateDef* def) {
    if (def->outer && (cls->sd->bindings.size() != def->outer->params.size() || !primary_args_written(def)))
        return;
    for (auto& [sym, m] : cls->sd->nested_templates) {
        if (sym != def->name || !m->class_fwd || !m->is_class || m->is_alias || m->params.size() != def->params.size())
            continue;
        m->def = def;
        define_forward_template(m, def->params, def->pos);
    }
}

bool Parser::primary_args_written(const TemplateDef* def) const {
    usize k = def->args_pos;
    if (toks_[k].kind != Tok::Lt) return false;
    const ThinVec<TParamDef>& ps = def->outer ? def->outer->params : def->params;
    for (usize i = 0; i < ps.size(); ++i) {
        if (toks_[k + 1].kind != Tok::Ident || toks_[k + 1].sym != ps[i].sym) return false;
        k += 2;
        if (toks_[k].kind == Tok::Ellipsis) ++k;
        if (toks_[k].kind != (i + 1 == ps.size() ? Tok::Gt : Tok::Comma)) return false;
    }
    return true;
}

bool Parser::same_args_tokens(const TemplateDef* a, const TemplateDef* b) const {
    if (!const_cast<Parser*>(this)->same_requires_tokens(a->head_req_pos, b->head_req_pos, a, b)) return false;
    for (usize i = 0; i < a->params.size() && i < b->params.size(); ++i) {
        usize x = a->params[i].constraint_pos, y = b->params[i].constraint_pos;
        if (!x != !y || (x && toks_[x].sym != toks_[y].sym)) return false;
    }
    return same_args_tokens_at(a->args_pos, a, b->args_pos, b);
}

#if FTLC_CUDA
static bool opaque(const Type* t) {
    if (!t) return false;
    if (t->unq && t->unq != t) return opaque(t->unq);
    if (t->ntv || (t->kind == TypeKind::Dep && !t->tmpl)) return true;
    return any_of(t->params, opaque) || opaque(t->base) || opaque(t->mem_of);
}

#endif
bool Parser::same_args_types(TemplateDef* primary, TemplateDef* a, TemplateDef* b) {
#if !FTLC_CUDA
    auto opaque = [](auto& self, const Type* t) -> bool {
        if (!t) return false;
        if (t->unq && t->unq != t) return self(self, t->unq);
        if (t->ntv || (t->kind == TypeKind::Dep && !t->tmpl)) return true;
        return any_of(t->params, [&](const Type* p) { return self(self, p); }) || self(self, t->base) || self(self, t->mem_of);
    };
#endif
    const Vec<TArg>*x = partial_pattern(primary, a, primary->params.size()), *y = partial_pattern(primary, b, primary->params.size());
#if FTLC_CUDA
    if (a->pattern_memo->verify || b->pattern_memo->verify || x->size() != y->size()) return false;
#else
    if (a->pattern_memo->written_decltype || b->pattern_memo->written_decltype || x->size() != y->size()) return false;
#endif
    for (const Vec<TArg>* v : {x, y})
#if FTLC_CUDA
        if (any_of(*v, [&](const TArg& t) { return !t.ty || opaque(t.ty); })) return false;
#else
        if (any_of(*v, [&](const TArg& t) { return !t.ty || opaque(opaque, t.ty); })) return false;
#endif
    return targ_key(*x) == targ_key(*y);
}

static bool same_token(const Token& x, const Token& y, const TemplateDef* ta, const TemplateDef* tb,
                       const Vec<String>& strs) {
    auto integral = [](Tok k) { return k == Tok::IntLit || k == Tok::CharLit; };
    if (integral(x.kind) && integral(y.kind)) return x.ival == y.ival;
    if (x.kind != y.kind) return false;
    if (x.kind == Tok::Ident && (x.sym != y.sym || ta != tb)) {
        usize i = ta ? tparam_index(ta, x.sym) : SIZE_MAX, j = tb ? tparam_index(tb, y.sym) : SIZE_MAX;
        return x.sym != y.sym ? i != SIZE_MAX && i == j : i == j || i == SIZE_MAX || j == SIZE_MAX;
    }
    if (x.kind == Tok::StrLit) return x.suffix == y.suffix && strs[x.str] == strs[y.str];
    return x.kind != Tok::FloatLit || x.ival == y.ival;
}

bool Parser::same_args_tokens_at(usize i, const TemplateDef* a, usize j, const TemplateDef* b) const {
    if (toks_[i].kind != Tok::Lt || toks_[j].kind != Tok::Lt) return false;
    for (int d = 0, group = 0;; ++i, ++j) {
        const Token &x = toks_[i], &y = toks_[j];
        if (x.kind == Tok::Eof || !same_token(x, y, a, b, *prog_.strings)) return false;
        group += opens(x.kind) ? 1 : x.kind == Tok::RParen || x.kind == Tok::RBrack || x.kind == Tok::RBrace ? -1 : 0;
        if (group == 0) d += angle_nesting(x.kind);
        if (d <= 0) return d == 0;
    }
}

#if FTLC_CUDA
bool Parser::same_default(usize i, TemplateDef* a, TemplateDef* b) {
    auto in_scope = [&](TemplateDef* t, auto&& f) {
        SavedState st = enter_template(t->ns);
        if (t->owner && t->owner->is_struct()) enter_class_scope(t->owner), cur_class_ = t->owner;
        auto r = f();
        pop_scope();
        restore(st);
        return r;
    };
    auto key = [&](TemplateDef* t) {
        return in_scope(t, [&] {
            Override pattern(in_pattern_, true);
            bind_placeholders(t);
            pos_ = t->params[i].dflt_pos;
            TArg r;
            const bool known = softly([&] {
                if (t->params[i].is_type) return (r.ty = type_name()) && !opaque(r.ty);
                no_gt_ = true;
                Expr* e = conditional();
                if (!nttp_declared_int(t, &t->params[i])) r.vty = Types::unqual(e->ty);
                return !reads_dependent(e) && e->ty->is_integer() && constant_int(e, &r.value);
            });
            return known ? targ_key({r}) : String();
        });
    };
    usize x = a->params[i].dflt_pos, y = b->params[i].dflt_pos;
    if (!a->params[i].is_template)
        if (const String p = key(a), q = key(b); !p.empty() && !q.empty()) return p == q;
    using Entity = std::tuple<EntryKind, void*, i64>;
    auto entity = [&](TemplateDef* t, u32 sym) {
        return in_scope(t, [&] {
            const Entry* e = lookup(sym);
            return e ? Entity{e->kind, e->p, e->value} : Entity{};
        });
    };
    for (int d = 0;; ++x, ++y) {
        const Tok k = toks_[x].kind;
        if (k == Tok::Eof || !same_token(toks_[x], toks_[y], a, b, *prog_.strings)) return false;
        if (d == 0 && (k == Tok::Comma || k == Tok::Gt || k == Tok::Shr)) return true;
        if ((d += nesting(k) + angle_nesting(k)) < 0) return true;
        if (k == Tok::Ident && toks_[x - 1].kind != Tok::ColonColon && tparam_index(a, toks_[x].sym) == SIZE_MAX
            && entity(a, toks_[x].sym) != entity(b, toks_[y].sym))
            return false;
    }
}

#endif
Type* Parser::nested_def_owner(Type* inst, const TemplateDef* def) const {
    usize k = def->body_pos;
    Type* via = toks_[k - 2].kind == Tok::ColonColon && toks_[k - 3].kind == Tok::Ident && toks_[k - 4].kind == Tok::ColonColon
        ? inst->sd->nested_named(toks_[k - 3].sym) : nullptr;
    return via && via->is_struct() && via->sd ? via : inst;
}

bool Parser::waits_for_outer(const Type* t) const {
    if (!t || nested_pending_.empty()) return false;
    if (t->pack) return any_of(t->params, [&](const Type* p) { return waits_for_outer(p); });
    if (t->cv) t = t->unq;
    if (auto it = nested_pending_.find(const_cast<Type*>(t)); it != nested_pending_.end())
        return !it->second.first->sd->complete;
    auto it = t->is_struct() && t->sd && t->sd->lazy ? lazy_insts_.find(t) : lazy_insts_.end();
    return it != lazy_insts_.end() && any_of(it->second.args, [&](const TArg& a) { return waits_for_outer(a.ty); });
}

bool Parser::complete_nested(const Type* t) {
    if (nested_pending_.empty()) return false;
    auto it = nested_pending_.find(const_cast<Type*>(t));
    if (it == nested_pending_.end()) return false;
    auto [inst, def] = it->second;
    nested_pending_.erase(it);
    define_nested_class(inst, def);
    return true;
}

void Parser::class_arg_narrowing(Expr* c, i64 x, Type* it) {
    i64 y;
    if (!c->a->ty->is_integer() || !constant_int(c->a, &y)) return;
    if (y == x && !(y < 0 && Types::unqual(it)->is_unsigned() != Types::unqual(c->a->ty)->is_unsigned())) return;
    if (sfinae_) sfinae_fail_ = true;
    else
        fatal(c->loc, "narrowing conversion of '%lld' from '%s' to '%s' in a template argument", static_cast<long long>(y),
              Types::display(c->a->ty).c_str(), Types::display(it).c_str());
}

bool Parser::member_enum_def(TemplateDef* td) {
    usize n = pos_ + 1 + (peek(1).kind == Tok::KwClass || peek(1).kind == Tok::KwStruct), j = 0;
    if (toks_[n].kind != Tok::Ident || toks_[n + 1].kind != Tok::Lt || !(j = angle_end(n + 1))
        || toks_[j].kind != Tok::ColonColon || toks_[j + 1].kind != Tok::Ident
        || (toks_[j + 2].kind != Tok::Colon && toks_[j + 2].kind != Tok::LBrace))
        return false;
    const Entry* e = lookup(toks_[n].sym);
    if (!e || e->kind != EntryKind::Template || !static_cast<TemplateDef*>(e->p)->is_class) return false;
    TemplateDef* primary = static_cast<TemplateDef*>(e->p);
    td->name = toks_[j + 1].sym;
    td->args_pos = n + 1;
    td->body_pos = j + 2;
    pos_ = j + 2;
    while (!is(Tok::LBrace)) next();
    skip_braces();
    expect(Tok::Semi);
    primary->nested_defs.push_back(td);
    for (Type* inst : instances_so_far(primary))
        if (inst && inst->is_struct() && inst->sd->tmpl == primary && inst->sd->complete
            && inst->sd->primary_args.empty() && primary_args_written(td))
            define_nested_class(inst, td);
    return true;
}

void Parser::define_nested_class(Type* inst, TemplateDef* def) {
    Type* owner = nested_def_owner(inst, def);
    Type* nt = owner->sd->nested_named(def->name);
    bool en = nt && nt->is_enum && !enum_scope(nt);
    if (!en && (!nt || !nt->is_struct() || !nt->sd || nt->sd->complete)) return;
    if (inst->sd->bindings.size() != def->params.size()) return;
    if (!en) nt->sd->lazy = false;
    SavedState s = enter_template(def->ns);
    cur_class_ = nullptr;
    this_var_ = nullptr;
    enter_class_scope(owner);
    push_scope();
    bind_params(def->params, inst->sd->bindings);
    for (usize i = 0; !en && nt->sd->bindings.empty() && i < def->params.size(); ++i)
        if (def->params[i].sym != inst->sd->bindings[i].first) {
            pair_params(def->params, inst->sd->bindings, nt->sd->bindings);
            break;
        }
    if (inst->sd->tmpl) declare(inst->sd->tmpl->name, EntryKind::Type, inst, 0, {});
    if (!en) nt->sd->outer = owner;
    pos_ = def->body_pos;
    bool sv_s = sfinae_, sv_pat = in_pattern_;
    sfinae_ = false;
    in_pattern_ = false;
    if (en) {
        pos_ = def->args_pos - 2 - (toks_[def->args_pos - 2].kind != Tok::KwEnum);
        enum_out_of_class_ = {nt, owner, def->body_pos - 1};
        enum_spec();
    } else {
        class_body(nt, def->name);
    }
    sfinae_ = sv_s;
    in_pattern_ = sv_pat;
    pop_scope();
    pop_scope();
    restore(s);
    if (!en && inst->sd->tmpl && !inst->sd->tmpl->members.empty()) define_static_members(inst, nullptr, nt);
}

bool Parser::trailing_names_param(TemplateDef* td) {
    if (auto it = trailing_param_use_.find(td); it != trailing_param_use_.end()) return it->second;
    return trailing_param_use_[td] = names_param(td, td->trailing_req_pos, requires_clause_end(td->trailing_req_pos));
}

bool Parser::names_param(const TemplateDef* td, usize from, usize to) {
    for (usize k = from; k < to; ++k) {
        if (toks_[k].kind != Tok::Ident) continue;
        for (usize j = td->pos; j + 1 < from; ++j) {
            Tok nx = toks_[j + 1].kind;
            if (toks_[j].kind == Tok::Ident && toks_[j].sym == toks_[k].sym
                && (nx == Tok::Comma || nx == Tok::RParen || nx == Tok::Assign || nx == Tok::LBrack))
                return true;
        }
    }
    return false;
}

Type* Parser::reparse_params(TemplateDef* td, Vec<Var*>& dp) {
    Type* fty;
    Override sv_trailing(trailing_ret_, trailing_ret_);
    Override sv_qual(qual_class_, qual_class_);
    pos_ = td->pos;
    bool explicit_conv;
    if (td->is_ctor) {
        skip_to_ctor_name();
        next();
        fty = declarator(void_type, nullptr, &dp);
    } else if (conversion_template_head(td, &explicit_conv)) {
        u32 name;
        fty = conversion_declarator(&name, &dp);
    } else {
        DeclSpec ds = decl_spec();
        u32 name;
        fty = declarator(ds, &name, &dp);
    }
    explicit_this_ = nullptr;
    return fty;
}

void Parser::decl_defaults(TemplateDef* td, const Vec<TArg>& args, Vec<Var*>& params) {
    if (none_of(params, [](Var* p) { return p->dflt_pos == 0; })) return;
    Vec<Var*> dp;
    softly([&] {
        push_scope();
        bind_params(td->params, args);
        reparse_params(td, dp);
        return true;
    });
    if (dp.size() != params.size()) return;
    for (usize i = 0; i < params.size(); ++i)
        if (!params[i]->dflt_pos) params[i]->dflt_pos = dp[i]->dflt_pos;
}

static bool incomplete_in(const Type* t) {
    while (t && (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref || t->kind == TypeKind::Array)) t = t->base;
    if (!t || !t->is_struct() || !t->sd) return false;
    if (!t->sd->complete) return true;
    for (const auto& [sym, b] : t->sd->bindings)
        if (incomplete_in(b.ty)) return true;
    return false;
}

static bool defined_in_unit(const Type* t, u32 unit) {
    while (t && (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref || t->kind == TypeKind::Array)) t = t->base;
    if (!t || !t->is_struct() || !t->sd) return false;
    return (t->sd->def_unit == unit && !t->sd->tmpl)
        || any_of(t->sd->bindings, [&](const auto& b) { return defined_in_unit(b.second.ty, unit); });
}

bool Parser::names_incomplete(const Vec<TArg>& args) {
    return any_of(args, [](const TArg& a) { return incomplete_in(a.ty); });
}

Func* Parser::instantiate_func(TemplateDef* td, const Vec<TArg>& args) {
    if (args.size() > td->params.size()) return nullptr;
#if FTLC_CUDA
    bool per_file = td->is_static && !td->owner && !td->runtime && tu_main_lines_ && !of_cuda_header(td->pos);
#else
    bool per_file = td->is_static && !td->owner && !td->runtime && tu_main_lines_;
#endif
    InstHit& hit = inst_hit(func_hits_, inst_hash(td, args));
    if (hit.td == td && !per_file && same_inst_args(hit.args, args)) return hit.f;
    StringView kv = targ_key_view(args);
    auto it = td->func_inst.find(kv);
    if (per_file && it == td->func_inst.end())
        key_buf_ += "@file" + std::to_string(tu_count_), kv = key_buf_, it = td->func_inst.find(kv);
    if (it != td->func_inst.end()) {
        if (it->second) hit.td = td, hit.args = args, hit.f = it->second;
        return it->second;
    }
    String key(kv);
    struct PatternUndo {
        bool& p;
        bool v;
        ~PatternUndo() { p = v; }
    } pattern_undo{in_pattern_, exchange(in_pattern_, false)};
    u32 inst_depth = (fn_ ? fn_->inst_depth : 0) + 1;
    if (inst_depth > max_inst_depth) inst_depth_exceeded("function", interner().name(td->name));
    if (signature_may_fail(td, &args)) {
        SavedState s = enter_template(td->ns);
        cur_class_ = nullptr;
        if (!friend_tmpls_.contains(td)) body_class_ = nullptr;
        ThinVec<PlainPair<u32, TArg>> b;
        pair_params(td->params, args, b);
        bind_template_params(b);
        if (td->owner) {
            push_scope();
            enter_class_scope(td->owner);
            push_scope();
            bind_template_params(b);
            cur_class_ = td->owner;
        }
        pos_ = td->pos;
#if FTLC_CUDA
        u32 circular_before = circular_;
#endif
        bool failed = !softly([&] {
            for (const TParamDef& p : td->params)
                if (p.type_pos) {
                    pos_ = p.type_pos;
                    decl_spec();
                }
            pos_ = td->pos;
            Vec<Var*> params;
            bool explicit_conv;
            if (td->is_ctor) {
                skip_to_ctor_name();
                next();
                declarator(void_type, nullptr, &params);
            } else if (conversion_template_head(td, &explicit_conv)) {
                u32 name;
                conversion_declarator(&name, &params);
            } else {
                decl_types_lazy_ = !td->runtime;
                DeclSpec ds = decl_spec();
                u32 name;
                declarator(ds, &name, &params);
                decl_types_lazy_ = false;
            }
            return true;
        });
        trailing_ret_ = false;
        if (td->owner) pop_scope(), pop_scope();
        pop_scope();
        restore(s);
        if (failed) {
#if FTLC_CUDA
            if (!names_incomplete(args) && circular_ == circular_before) td->func_inst[key] = nullptr, ++td->func_epoch;
#else
            if (!names_incomplete(args)) td->func_inst[key] = nullptr, ++td->func_epoch;
#endif
            return nullptr;
        }
    }
    SavedState s = enter_template(td->ns);
    ThinVec<PlainPair<u32, TArg>> b;
    if (td->owner && !td->def && (td->fwd_decl || own_member_defs_of(td))) attach_member_template_def(td);
    const TemplateDef* names = td->owner && td->def ? td->def : td;
    pair_params(names->params, args, b);
    if (td->owner && td->def && td->def->outer)
        pair_params(td->def->outer->params, instance_bindings(td->owner), b);
    if (const TemplateDef* o = td->owner && td->def && td->def->outer ? td->def->outer->outer : nullptr; o)
        for (Type* w = td->owner->sd->tmpl ? td->owner->sd->tmpl->owner : nullptr; o && w && w->is_struct();
             o = o->outer, w = w->sd->tmpl ? w->sd->tmpl->owner : nullptr)
            pair_params(o->params, w->sd->bindings, b);
    bind_template_params(b);
    pos_ = td->owner && td->def ? td->def->pos : td->pos;
    bool member_spec = false;
    if (td->owner)
        for (auto& [k2, at] : td->member_specs)
            if (k2 == key) pos_ = at, member_spec = true;
    SrcLoc loc = peek().loc();
    usize decl_from = pos_;
    if (!td->owner) cur_class_ = nullptr;
    if (!td->owner && !friend_tmpls_.contains(td)) body_class_ = nullptr;
    if (td->owner) {
        push_scope();
        enter_class_scope(td->owner);
        push_scope();
        bind_template_params(b);
        cur_class_ = td->owner;
        auto leave = [&](Func* f) {
            pop_scope();
            pop_scope();
            pop_scope();
            restore(s);
            return f;
        };
        auto no_candidate = [&] {
            trailing_ret_ = false;
            td->func_inst[key] = nullptr, ++td->func_epoch;
            return leave(nullptr);
        };
        Vec<Var*> params;
        Type* ty;
        u32 name = td->name;
        bool is_static = false, xobj = false, is_inline = false;
        bool explicit_conv = false, is_consteval = false, is_constexpr = false;
        auto consteval_before = [&](usize head) {
            for (usize i = head; i < pos_; ++i) {
                is_consteval |= toks_[i].kind == Tok::Ident && toks_[i].sym == S_consteval;
                is_constexpr |=
                    toks_[i].kind == Tok::KwConstexpr || (toks_[i].kind == Tok::Ident && toks_[i].sym == S_constexpr);
            }
        };
        auto explicit_as_declared = [&](auto explicit_at) {
            if (member_spec || (td->owner && td->def)) {
                usize sv = exchange(pos_, td->pos);
                explicit_conv |= explicit_at();
                pos_ = sv;
            }
        };
        if (usize head = pos_; conversion_template_head(td, &explicit_conv)) {
            consteval_before(head);
            explicit_as_declared([&] {
                bool e = false;
                conversion_template_head(td, &e);
                return e;
            });
            explicit_this_ = nullptr;
            ty = conversion_declarator(&name, &params);
            xobj = explicit_this_ && !params.empty() && params[0] == explicit_this_;
            explicit_this_ = nullptr;
            is_static = xobj;
        } else if (td->is_ctor) {
            explicit_bad_ = false;
            explicit_conv = skip_to_ctor_name(true);
            if (explicit_bad_) return no_candidate();
            explicit_as_declared([&] { return skip_to_ctor_name(true); });
            consteval_before(head);
            next();
            ty = declarator(void_type, nullptr, &params);
            bool rest_default = true;
            for (usize i = 1; i < params.size(); ++i) rest_default &= params[i]->dflt_pos != 0;
            if (!params.empty() && rest_default && params[0]->ty->kind == TypeKind::Ref && params[0]->ty->copy_in
                && params[0]->ty->base->is_struct() && params[0]->ty->base->sd == td->owner->sd)
                return no_candidate();
        } else {
            decl_types_lazy_ = !td->runtime;
            DeclSpec ds = decl_spec();
            is_static = ds.is_static || td->is_static;
            is_inline = ds.is_inline;
            is_consteval = ds.is_consteval;
            is_constexpr = ds.is_constexpr;
            Type* sv_qual = qual_class_;
            skip_decl_t_args_ = member_spec;
            decl_ns_ = -1;
            explicit_this_ = nullptr;
            ty = declarator(ds, &name, &params);
            decl_types_lazy_ = false;
            skip_decl_t_args_ = false;
            xobj = explicit_this_ && !params.empty() && params[0] == explicit_this_;
            explicit_this_ = nullptr;
            is_static = is_static || xobj;
            qual_class_ = sv_qual;
            deduced_return(ds, ty);
        }
        usize contracts_at = exchange(last_contracts_, 0);
        if (((td->def && td->def->pos != td->pos) || member_spec) && ty->kind == TypeKind::Func) decl_defaults(td, args, params);
        if (ty->kind != TypeKind::Func) return no_candidate();
        Func* f = make_method(td->owner, td->is_ctor ? td->owner->sd->name : name, ty, params, is_static);
        f->strict_noexcept = last_noexcept_strict_ && !td->runtime;
        f->access = td->access;
        declaration_attrs(f, decl_from);
        bool in_class_too = td->def && !member_spec && !(td->owner->sd->tmpl && (!td->def->outer || td->def->outer->params.empty()));
        if (in_class_too && contract_words_) member_template_contracts(f, td, b);
        if (contracts_at) declare_contracts(f, contracts_at, params, in_class_too, b);
        if (td->def && !member_spec) declaration_attrs(f, td->pos, SIZE_MAX);
        f->xobj = xobj;
        f->is_ctor = td->is_ctor;
        f->is_explicit = explicit_conv;
        f->declared_inline = is_inline;
        f->in_class = !td->def;
        if (is_consteval && !td->runtime) f->constexpr_kind = 3;
        else if (is_constexpr && !td->runtime) f->constexpr_kind = 2;
        else if (!td->runtime && !interner().name(td->owner->sd->name).starts_with("__lambda"))
            f->constexpr_kind = 1;
        trailing_ret_ = false;
        while (is_ident(S_override) || is_ident(S_final)) next();
        f->lazy = arena().make<LazyBody>(pos_, params, std::move(b));
        if (td->deleted && interner().name(f->method).starts_with("operator ")) deleted_convs_.insert(f);
        f->inst_depth = inst_depth;
        td->func_inst.emplace(std::move(key), f), ++td->func_epoch;
#if FTLC_CUDA
        if (Cuda::on() && !td->runtime) [[unlikely]] Cuda::instance_args[f] = args, f->cuda_side |= template_side(td);
#endif
        f->on_placeholders = pattern_undo.v && any_dependent(args);
        f->tmpl_inst = true;
        f->inst_of = td;
        return leave(f);
    }
    decl_types_lazy_ = !td->runtime;
    DeclSpec ds = decl_spec();
    u32 name;
    Vec<Var*> params;
    Type* ty = declarator(ds, &name, &params);
    usize def_from = 0;
    decl_types_lazy_ = false;
    usize decl_contracts = td->def ? exchange(last_contracts_, 0) : 0;
    Vec<Var*> decl_params;
    ThinVec<PlainPair<u32, TArg>> decl_bindings;
    if (decl_contracts) [[unlikely]] decl_params = params, decl_bindings = b;
    if (td->def) {
        trailing_ret_ = false;
        ThinVec<PlainPair<u32, TArg>> b2;
        pair_params(td->def->params, args, b2);
        pop_scope();
        push_scope();
        bind_template_params(b2);
        b = std::move(b2);
        pos_ = td->def->pos;
        def_from = pos_;
        Vec<Var*> params2;
        decl_types_lazy_ = !td->runtime;
        ds = decl_spec();
        ty = declarator(ds, &name, &params2);
        decl_types_lazy_ = false;
        for (usize i = 0; i < params.size() && i < params2.size(); ++i)
            if (!params2[i]->dflt_pos) params2[i]->dflt_pos = params[i]->dflt_pos;
        params = std::move(params2);
    }
    if (ty->kind != TypeKind::Func) fatal(loc, "template is not a function");
    bool sig_noexcept = last_noexcept_;
    bool sig_nx_false = last_noexcept_spec_ && !last_noexcept_;
    bool sig_strict = last_noexcept_strict_ && !td->runtime;
    deduced_return(ds, ty);
    trailing_ret_ = false;
    add_sret_param(ty, params);
    thread_local String iname;
    iname.clear();
    ns_prefix_to(td->ns, iname);
    iname += interner().name(td->name), iname += '<', iname += key, iname += '>';
    u32 inst_name = interner().intern(iname);
    if (tu_count_ && !td->is_static && !td->fwd_decl && !td->runtime && in_tu_main(loc) && in_tu_main(toks_[td->pos].loc())
        && none_of(args, [&](const TArg& a) { return defined_in_unit(a.ty, u32(tu_count_)); }))
        for (u32 i = last_function_named(inst_name); i != UINT32_MAX; i = earlier_named_[i]) {
            Func* g = prog_.funcs[i];
            TemplateDef* prev = g->inst_of;
#if FTLC_CUDA
            if (g->cuda_side & Cuda::KernelSide) continue;
#endif
            if (!prev || prev->pos >= tu_start_ || prev->owner || prev->is_static || prev->sig_shape != td->sig_shape
                || !same_type(g->ty, ty) || tu_first_difference(prev->pos, td->pos, true) != SIZE_MAX)
                continue;
            td->func_inst.emplace(std::move(key), g), ++td->func_epoch;
            pop_scope();
            restore(s);
            return g;
        }
    Func* f = arena().make<Func>();
    f->set_pack_syms(packs_of(ty));
    f->name = inst_name;
    f->ns = td->ns;
    f->ty = ty;
    f->loc = loc;
    f->hidden = ty->base->is_aggregate() ? 1 : 0;
    f->runtime = td->runtime;
    if (td->runtime && !prog_.rt_fn_attrs.empty())
        if (auto it = prog_.rt_fn_attrs.find(td->name); it != prog_.rt_fn_attrs.end()) prog_.rt_fn_attrs[f->name] |= it->second;
    if (!td->runtime && ds.is_constexpr && !ds.is_consteval) f->constexpr_kind = 2;
    else if (!td->runtime && !ds.is_consteval && !td->lambda_sig) f->constexpr_kind = 1;
    if (!td->runtime && ds.is_consteval) f->constexpr_kind = 3;
    f->ret_cv = last_ret_cv_;
    f->is_noexcept = sig_noexcept;
    f->strict_noexcept = sig_strict;
    f->noexcept_false = sig_nx_false;
    f->declared_inline = ds.is_inline;
    declaration_attrs(f, decl_from);
    if (td->def) declaration_attrs(f, def_from, SIZE_MAX);
    f->tmpl_inst = true;
#if FTLC_CUDA
    if (Cuda::on() && !td->runtime) [[unlikely]] note_device_instance(f, td, args);
#endif
    set_defaults(f, params);
    usize def_contracts = exchange(last_contracts_, 0);
    if (decl_contracts) [[unlikely]] declare_contracts(f, decl_contracts, decl_params, false, std::move(decl_bindings));
    if (def_contracts) [[unlikely]] declare_contracts(f, def_contracts, params, td->def != nullptr, b);
    f->lazy = arena().make<LazyBody>(pos_, params, std::move(b));
    prog_.funcs.push_back(f);
    f->inst_depth = inst_depth;
    td->func_inst.emplace(std::move(key), f), ++td->func_epoch;
    f->on_placeholders = pattern_undo.v && any_dependent(args);
    f->inst_of = td;
    pop_scope();
    restore(s);
    return f;
}

void Parser::member_template_contracts(Func* f, TemplateDef* td, const ThinVec<PlainPair<u32, TArg>>& def_bindings) {
    usize k = td->pos;
    for (; toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof && !contract_token(k); ++k)
        if (opens(toks_[k].kind)) k = closer(k);
    if (!contract_token(k)) return;
    Override at(pos_, td->pos);
    ThinVec<PlainPair<u32, TArg>> b = td->owner->sd->bindings;
    for (usize i = 0; i < td->params.size() && i < td->def->params.size(); ++i)
        for (const auto& [sym, a] : def_bindings)
            if (sym == td->def->params[i].sym) b.push_back({td->params[i].sym, a});
    push_scope();
    bind_template_params(b);
    u32 name;
    bool conv_explicit;
    Vec<Var*> params;
    if (conversion_template_head(td, &conv_explicit)) {
        conversion_declarator(&name, &params);
    } else if (td->is_ctor) {
        skip_to_ctor_name(true), next();
        declarator(void_type, nullptr, &params);
    } else {
        DeclSpec ds = decl_spec();
        declarator(ds, &name, &params);
    }
    pop_scope();
    if (last_contracts_) declare_contracts(f, last_contracts_, params, false, std::move(b));
}

bool Parser::conversion_template_head(TemplateDef* td, bool* is_explicit) {
    *is_explicit = false;
    static const u32 conv = interner().intern("operator ");
    if (td->name != conv) return false;
    usize at = pos_;
    for (;; next()) {
        if (is(Tok::KwConstexpr) || is(Tok::KwInline) || is_ident(S_constexpr) || is_ident(S_consteval)) continue;
        if (is_ident(S_explicit)) {
            *is_explicit = explicit_spec();
            --pos_;
            continue;
        }
        break;
    }
    for (usize e; is(Tok::Ident) && !is_ident(S_operator);)
        if (peek(1).kind == Tok::ColonColon) pos_ += 2;
        else if (peek(1).kind == Tok::Lt && (e = angle_end(pos_ + 1)) && toks_[e].kind == Tok::ColonColon) pos_ = e + 1;
        else break;
    if (is_ident(S_operator)) return true;
    pos_ = at;
    *is_explicit = false;
    return false;
}

Type* Parser::conversion_declarator(u32* name, Vec<Var*>* params) {
    next();
    Type* to = conversion_type_id();
    *name = conversion_name(to);
    return declarator(to, nullptr, params);
}

Type* Parser::member_fn_type(Type* at) {
    if (!at->mem_of || at->kind != TypeKind::Ptr || !at->base || at->base->kind != TypeKind::Func
        || at->base->params.empty())
        return nullptr;
    ThinVec<Type*> ps(at->base->params.begin() + 1, at->base->params.end());
    Type* f = func(at->base->base, std::move(ps), at->base->variadic);
    f->nx = at->base->nx;
    f->fn_const = (at->pcv & Type::cv_const) != 0;
    f->fn_vol = (at->pcv & Type::cv_volatile) != 0;
    f->mref = at->mref;
    return f;
}

bool Parser::unique_object_reps(Type* t, int depth) {
    t = Types::unqual(t);
    if (is_sf(t)) return false;
    if (depth > 32) return false;
    if (t->kind == TypeKind::Array)
        return (t->count > 0 || t->count == Type::unknown_count) && unique_object_reps(t->base, depth + 1);
    if (t->mem_of) return true;
    if (t->nullp || t->kind == TypeKind::Ref || t->kind == TypeKind::Func || t->kind == TypeKind::Void) return false;
    if (t->kind == TypeKind::Ptr) return true;
    if (!t->is_struct()) return t->is_integer();
    if (!t->is_class()) return false;
    complete_lazy(t);
    const StructDef* sd = t->sd;
    if (!sd->complete || sd->polymorphic || !sd->vbases.empty() || !trivial_copy_type(t) || !trivially_destructible(t))
        return false;
    u64 bits = 0;
    for (const BaseSpec& b : sd->bases) {
        if (empty_class(b.ty)) continue;
        if (!unique_object_reps(b.ty, depth + 1)) return false;
        bits += u64{b.ty->size} * 8;
    }
    for (const Field& f : sd->fields) {
        if (f.ty->kind == TypeKind::Ref || !unique_object_reps(f.ty, depth + 1)) return false;
        u64 fb = f.bit_width ? f.bit_width : u64{f.ty->size} * 8;
        if (sd->is_union) {
            if (fb != u64{t->size} * 8) return false;
        } else {
            bits += fb;
        }
    }
    return sd->is_union ? !sd->fields.empty() : bits == u64{t->size} * 8;
}

bool Parser::skip_to_ctor_name(bool evaluate) {
    bool ex = false;
    while (peek().kind != Tok::Ident || peek(1).kind != Tok::LParen || is_ident(S_explicit))
        if (is_ident(S_explicit)) {
            if (evaluate) {
                ex = explicit_spec();
            } else {
                next();
                if (is(Tok::LParen)) skip_parens();
            }
        } else if (is(Tok::Lt) && pos_ > 0 && toks_[pos_ - 1].kind == Tok::Ident) {
            usize e = angle_end(pos_);
#if FTLC_CUDA
            if (e && toks_[e].kind == Tok::LParen) return pos_ = e - 1, ex;
#endif
            if (e) pos_ = e;
            else next();
        } else {
            next();
        }
    return ex;
}

void Parser::guide_member_aliases(TemplateDef* cls) {
    usize k = cls->pos;
    while (toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof) ++k;
    if (toks_[k].kind != Tok::LBrace) return;
    usize sv = pos_;
    for (int d = 0; toks_[k].kind != Tok::Eof; ++k) {
        d += toks_[k].kind == Tok::LBrace ? 1 : toks_[k].kind == Tok::RBrace ? -1 : 0;
        if (d == 0) break;
        bool tdef = toks_[k].kind == Tok::KwTypedef;
        if (d != 1 || (!tdef && (toks_[k].kind != Tok::KwUsing || toks_[k + 1].kind != Tok::Ident
                                 || toks_[k + 2].kind != Tok::Assign)))
            continue;
        pos_ = tdef ? k + 1 : k + 3;
        Type* t = nullptr;
        u32 name = toks_[k + 1].sym;
        if (softly([&] {
                return (t = type_name()) != nullptr && (!tdef || (is(Tok::Ident) && (name = next().sym, true)))
                    && is(Tok::Semi);
            }))
            declare(name, EntryKind::Type, t, 0, {});
    }
    pos_ = sv;
}

void Parser::signature_pattern(TemplateDef* td) {
    Vec<Expr*> none;
    Vec<TArg> tmp;
    if (!td->pattern) deduce(td, none, tmp);
}

#if FTLC_CUDA
Type* Parser::value_param_type(u32 sym) {
    const Entry* e = lookup(sym);
    if (!pattern_of_ || !e || e->kind != EntryKind::EnumConst || e->p == &vph_dep_entry) return nullptr;
    if (!is_value_param(e->value)) return e->p == &vph_entry ? nullptr : enum_const_lit(*e, {})->ty;
    usize i = value_param_index(e->value);
    if (i >= pattern_of_->params.size() || pattern_of_->params[i].is_type) return nullptr;
    const usize start = pattern_of_->params[i].type_pos;
    if (!start) return nullptr;
    usize k = start;
    while (toks_[k].kind >= Tok::KwInt && toks_[k].kind <= Tok::KwFloat && toks_[k].kind != Tok::KwVoid) ++k;
    const Tok end = toks_[k].kind;
    if (k == start || (end != Tok::Ident && end != Tok::Comma && end != Tok::Gt && end != Tok::Assign)) return nullptr;
    usize sv = std::exchange(pos_, start);
    Type* t = decl_spec().ty;
    pos_ = sv;
    return t;
}

void Parser::add_definition_defaults(TemplateDef* td) {
    usize np, required = params_at(toks_, decl_lparen(td->def->pos, td->name), true, &np);
    for (usize i = required; i < min(np, usize(td->pattern_defaults.size())); ++i) td->pattern_defaults[i] = true;
}

#endif
void Parser::build_pattern(TemplateDef* td) {
    SavedState s = save();
#if FTLC_CUDA
    Override of(pattern_of_, static_cast<const TemplateDef*>(td));
#endif
    split_pos_ = SIZE_MAX;
    push_floor_scope();
    fn_ = nullptr;
    cur_ns_ = td->ns;
    if (!friend_tmpls_.contains(td)) cur_class_ = td->owner, body_class_ = nullptr;
    if (td->owner) enter_class_scope(td->owner), push_scope();
    bool outer = td->lambda_sig && pattern_lambda_ && pattern_lambda_->tmpl == td;
    if (outer) bind_lambda_outer(pattern_lambda_, {}), push_scope();
    Vec<TArg> own = bind_placeholders(td);
    bool guide_names_tmpl = false;
    if (td->guide_ret)
        for (usize k = td->pos + 2; k + 1 < td->guide_ret && !guide_names_tmpl; ++k)
            guide_names_tmpl = toks_[k].kind == Tok::Ident && toks_[k].sym == td->name && toks_[k + 1].kind == Tok::Lt;
#if FTLC_CUDA
    if (td->is_ctor && !guide_names_tmpl)
#else
    if (td->is_ctor && !td->owner && !guide_names_tmpl)
#endif
        if (const Entry* e = lookup(td->name); e && e->kind == EntryKind::Template
#if !FTLC_CUDA
            && static_cast<TemplateDef*>(e->p)->is_class && static_cast<TemplateDef*>(e->p)->params.size() == own.size()) {
            auto* cls = static_cast<TemplateDef*>(e->p);
            declare(td->name, EntryKind::Type, instantiate_class(cls, own), 0, {});
#endif
#if FTLC_CUDA
            && static_cast<TemplateDef*>(e->p)->is_class && static_cast<TemplateDef*>(e->p)->owner == td->owner
            && (td->guide_of ? static_cast<TemplateDef*>(e->p)->params.size() <= own.size()
                              : static_cast<TemplateDef*>(e->p)->params.size() == own.size())) {
            auto* cls = static_cast<TemplateDef*>(e->p);
            Type* self = instantiate_class(cls, {own.begin(), own.begin() + cls->params.size()});
            declare(td->name, EntryKind::Type, self, 0, {});
#endif
            if (!td->guide_ret) guide_member_aliases(cls);
        }
    pos_ = td->pos;
    Vec<Var*> params;
    bool sv_pat = in_pattern_;
    bool sv_fail = sfinae_fail_;
    in_pattern_ = true;
    if (td->lambda_sig) {
        td->pattern = declarator(void_type, nullptr, &params);
    } else if (td->is_ctor) {
        skip_to_ctor_name();
        next();
        bool sv_guide = exchange(ctor_guide_, !td->owner && !td->guide_ret && !in_runtime());
        td->pattern = declarator(void_type, nullptr, &params);
        ctor_guide_ = sv_guide;
    } else if (bool ex; conversion_template_head(td, &ex)) {
        u32 name;
        td->pattern = conversion_declarator(&name, &params);
    } else {
        DeclSpec ds;
        usize end = pos_;
        if (softly([&] { return ds = decl_spec(), end = pos_, true; }, true)) {
            pos_ = end;
        } else {
            for (int angles = 0;
                 !(angles == 0 && is(Tok::Ident) && (peek(1).kind == Tok::LParen || peek().sym == S_operator))
                 && !is(Tok::Eof);) {
                angles += angle_nesting(peek().kind);
                if (is(Tok::LBrace) || is(Tok::LParen)) is(Tok::LBrace) ? skip_braces() : skip_parens();
                else next();
            }
            ds.ty = dep_type();
        }
        u32 name;
        td->pattern = declarator(ds, &name, &params);
    }
    in_pattern_ = sv_pat;
    sfinae_fail_ = sv_fail;
    for (Var* p : params) td->pattern_defaults.push_back(p->dflt_pos != 0);
#if FTLC_CUDA
    if (td->def) add_definition_defaults(td);
#endif
    if (outer) pop_scope();
    if (td->owner) pop_scope();
    pop_scope();
    restore(s);
}

Vec<TArg> Parser::bind_placeholders(const TemplateDef* td) {
    Vec<TArg> own;
    for (usize i = 0; i < td->params.size(); ++i) {
        TArg a;
        if (td->params[i].is_template && !td->params[i].is_pack) {
            a.set_tt(ttp_placeholder(td->params[i], i));
            declare(td->params[i].sym, EntryKind::Template, a.tt(), 0, {});
        } else if (td->params[i].is_type || td->params[i].is_pack) {
            Type* ph = tparam_type(i, td->params[i].is_pack);
            ph->ntv =!td->params[i].is_type && !td->params[i].is_template;
            declare(td->params[i].sym, EntryKind::Type, ph, 0, {});
            a.ty = ph;
        } else {
            a.value = value_param(i);
            a.vph = 1;
            declare(td->params[i].sym, EntryKind::EnumConst, &vph_entry, a.value, {});
        }
        own.push_back(a);
    }
    return own;
}

bool Parser::pointer_args_fit(TemplateDef* td, const Vec<TArg>& given) {
    for (usize i = 0; !td->runtime && i < given.size() && i < td->params.size(); ++i) {
        const TParamDef& p = td->params[i];
        const TArg& a = given[i];
        Type *pt = nullptr, *at = a.fn() ? visible_func_type(a.fn()) : a.vty && a.vty->mem_of ? a.vty : nullptr;
        if (!at || p.is_type || p.is_template || p.is_pack || toks_[p.type_pos].kind == Tok::KwAuto
            || toks_[p.type_pos].sym == S_decltype || is_dependent(at)
            || !softly([&] { return (pt = nttp_param_type(td, given, i, true)) != nullptr; }) || is_dependent(pt))
            continue;
        pt = Types::unqual(pt);
        if (a.fn() && pt->kind == TypeKind::Ref) pt = Types::unqual(pt->base);
        if (a.fn() && pt->kind == TypeKind::Ptr) pt = pt->base;
        if (!same_or_drops_nx(at, pt)) return false;
    }
    return true;
}

#if !FTLC_CUDA
bool Parser::deduce(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out) {
#endif
#if FTLC_CUDA
#else
    if (td->deleted && !td->owner && view_filter_ && !td->runtime && unseen_exact(td)) return false;
    if (template_hidden(td)) return false;
#endif
#if FTLC_CUDA
bool Parser::given_args_fit(TemplateDef* td, const Vec<TArg>& given) {
    for (usize i = 0; i < given.size() && i < td->params.size() && !td->params[i].is_pack; ++i) {
        const TArg& a = given[i];
        const TParamDef& p = td->params[i];
        if (!(a.ty && a.ty->ntv) && (p.is_type ? !a.ty : p.is_template ? !a.tt() : a.ty || a.tt())) return false;
        if (!a.ty && !a.obj() && !a.fn() && !a.tt() && !a.vph && !p.is_type && !p.is_template) {
#else
    for (usize i = 0; i < out.size() && i < td->params.size(); ++i)
        if (const TArg& a = out[i]; !a.ty && !a.obj() && !a.fn() && !a.tt() && !a.vph && !td->params[i].is_type
            && !td->params[i].is_template && !td->params[i].is_pack) {
#endif
            if (nttp_class_type(td, i)) return false;
#if FTLC_CUDA
            Type* dt = nttp_int_type(td, &p);
            bool same = dt && a.vty && same_type(Types::unqual(a.vty), dt);
            if (dt && !same && (a.vty ? dt->is_enum || scoped_enum(a.vty) : scoped_enum(dt))) return false;
#else
            Type* dt = nttp_int_type(td, &td->params[i]);
            if (dt && (scoped_enum(dt) || (a.vty && scoped_enum(a.vty))) && (!a.vty || !same_type(Types::unqual(a.vty), dt)))
                return false;
#endif
        }
#if FTLC_CUDA
    }
    return true;
}

bool Parser::deduce(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out) {
    if (fn_hidden(td)) return false;
    if (!given_args_fit(td, out)) return false;
    if (any_of(args, [&](const Expr* a) { return void_arg(a); })) return false;
#endif
    if (!why_) {
        if (Type* pat = td->pattern; pat && pat->kind == TypeKind::Func && out.empty() && !td->params.empty()
            && !td->is_class && !args.empty() && !pat->params.empty()) {
            usize n = args.size(), lead = 0;
            auto plain = [](const Expr* a) {
                if (a->kind == ExprKind::InitList || a->kind == ExprKind::FuncRef) return false;
                const Type* at = Types::unqual(a->ty);
                return at->kind >= TypeKind::Bool && at->kind <= TypeKind::Double && !at->mem_of;
            };
            while (lead < n && lead < 4 && plain(args[lead])) ++lead;
            u32 known = 0, shift = u32(n * 4 + lead) * 2;
            if (n <= 3) known = (td->never_memo >> shift) & 3;
            if (!known) {
                known = never_deduces(pat, args, find_pack(pat->params.back())) ? 2 : 1;
                if (n <= 3) td->never_memo |= known << shift;
            }
            if (known == 2) {
                return false;
            }
        }
        if (Type* pat = td->pattern; pat && pat->kind == TypeKind::Func && !td->is_class && args.size() != pat->params.size()
            && std::none_of(pat->params.begin(), pat->params.end() - (pat->params.empty() ? 0 : 1),
                            [&](Type* p) { return find_pack(p) != nullptr; })) {
            usize np = pat->params.size();
            bool pack_param = np && find_pack(pat->params[np - 1]);
            if (args.size() > np && !pat->variadic && !pack_param) return false;
            for (usize i = args.size(); i < np; ++i)
                if ((i >= td->pattern_defaults.size() || !td->pattern_defaults[i]) && !(pack_param && i == np - 1))
                    return false;
        }
        if (out.empty() && class_arg_mismatch(td, args)) {
            if (verify_memos() && deduce_impl(td, args, out, nullptr)) [[unlikely]]
                fatal("internal: class_arg_mismatch");
            return false;
        }
        return deduce_impl(td, args, out, nullptr);
    }
    DeduceWhy* why = why_;
    why_ = nullptr;
    bool r = deduce_impl(td, args, out, why);
    why_ = why;
    return r;
}

bool Parser::never_deduces(Type* pat, const Vec<Expr*>& args, bool pack_param) {
    usize np = pat->params.size();
    for (usize i = 0; i < args.size() && i < np && !(pack_param && i + 1 >= np); ++i) {
        const Expr* a = args[i];
        if (a->kind == ExprKind::InitList || a->kind == ExprKind::FuncRef) return false;
        Type* at = Types::unqual(a->ty);
        if (at->kind < TypeKind::Bool || at->kind > TypeKind::Double || at->mem_of) return false;
        Type* pp = pat->params[i];
        Type* bp = unref(pp);
        if (pp->mem_of || bp->mem_of) return false;
        switch (bp->vkind()) {
            case TypeKind::Dep:
                if (bp->tmpl && Deduction::participates(bp)) return true;
                break;
            case TypeKind::Ptr:
            case TypeKind::Array:
            case TypeKind::Struct:
            case TypeKind::Func:
                if (is_dependent(bp)) return true;
                break;
            case TypeKind::TParam:
                if (bp->pack) return false;
                break;
            default: break;
        }
    }
    return false;
}

bool Parser::deduce_impl(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out, DeduceWhy* why, const CtadFixed* fixed) {
    if (td->is_class) return false;
    if (!td->pattern) {
        if (contains(patterns_building_, td)) return false;
        patterns_building_.push_back(td);
        build_pattern(td);
        patterns_building_.pop_back();
    }
    Type* pat = td->pattern;
    if (pat->kind != TypeKind::Func) return false;
    usize np = pat->params.size();
    bool any_pack = np > 1 && any_of(td->params, [](const TParamDef& q) { return q.is_pack; });
    for (usize i = 0; any_pack && i + 1 < np; ++i) {
        Type* pk = find_pack(pat->params[i]);
        if (!pk || pk->kind != TypeKind::TParam || pk->count < 0 || usize(pk->count) >= td->params.size()
#if FTLC_CUDA
            || !td->params[pk->count].is_pack || td->params[pk->count].is_template)
#else
            || !td->params[pk->count].is_pack || !td->params[pk->count].is_type)
#endif
            continue;
        usize k = usize(pk->count);
        ThinVec<Type*> elems;
        if (out.size() == k + 1 && out[k].ty && out[k].ty->kind == TypeKind::TParam && out[k].ty->pack) {
            if (out[k].ty->count != Type::unknown_count) break;
            elems.assign(out[k].ty->params.begin(), out[k].ty->params.end());
        } else {
#if FTLC_CUDA
            const bool is_type = td->params[k].is_type;
            for (usize j = k; j < out.size(); ++j) elems.push_back(out[j].ty || is_type ? out[j].ty : int_type);
#else
            for (usize j = k; j < out.size(); ++j) elems.push_back(out[j].ty);
#endif
        }
        if (any_of(elems, [&](Type* e) { return !e || is_dependent(e); })) break;
#if FTLC_CUDA
        if (!td->params[k].is_type) std::ranges::fill(elems, int_type);
#endif
        ThinVec<Type*> ps(pat->params.begin(), pat->params.begin() + i);
        ps.insert(ps.end(), elems.begin(), elems.end());
        ps.insert(ps.end(), pat->params.begin() + i + 1, pat->params.end());
        ThinVec<bool> defs = td->pattern_defaults;
        if (i < defs.size()) {
            defs.erase(defs.begin() + i);
            for (usize k = 0; k < elems.size(); ++k) defs.insert(defs.begin() + i, false);
        }
        Type* flat = func(pat->base, std::move(ps), pat->variadic);
        auto fps = td->fixed_params;
        swap(td->pattern, flat);
        swap(td->pattern_defaults, defs);
        td->fixed_params = 0;
        bool ok = deduce_impl(td, args, out, why, fixed);
        swap(td->pattern, flat);
        swap(td->pattern_defaults, defs);
        td->fixed_params = fps;
        return ok;
    }
    bool pack_param = np && find_pack(pat->params[np - 1]);
    if (why) why->kind = DeduceWhy::Arity;
    if (args.size() > np && !pat->variadic && !pack_param) return false;
    for (usize i = args.size(); i < np; ++i)
        if ((i >= td->pattern_defaults.size() || !td->pattern_defaults[i]) && !(pack_param && i == np - 1))
            return false;
    if (why) why->kind = DeduceWhy::Explicit;
    if (!td->params.empty() && td->params.back().is_pack && out.size() >= td->params.size()
        && std::none_of(td->params.begin(), td->params.end() - 1, [](const TParamDef& p) { return p.is_pack; }))
        collapse_pack(td, out);
    for (usize k = 0; k + 1 < td->params.size() && k < out.size(); ++k) {
        if (!td->params[k].is_pack) continue;
        collapse_pack_at(td, out, k);
        break;
    }
    if (out.size() > td->params.size()) return false;
    for (usize i = 0; i < out.size(); ++i) {
        const TParamDef& p = td->params[i];
        if (p.is_pack && out[i].ty && out[i].ty->kind == TypeKind::TParam && out[i].ty->pack
            && out[i].ty->count == Type::unknown_count)
            for (Type* e : out[i].ty->params) {
                bool tt = e && e->kind == TypeKind::Void && e->tmpl, val = e && e->ntv;
                if (e && (p.is_template ? !tt && !is_dependent(e) : p.is_type ? val || tt : !val && !is_dependent(e)))
                    return false;
            }
        if (p.is_pack || p.is_template || out[i].tt()) continue;
        if (p.is_type && !out[i].ty) return false;
        if (!p.is_type && out[i].ty && out[i].ty->kind != TypeKind::TParam && !out[i].ty->pack && !out[i].ty->ntv
            && out[i].ty->kind != TypeKind::Dep)
            return false;
        if (!p.is_type && out[i].obj() && out[i].obj()->ty->is_class() && !has_conversions(Types::unqual(out[i].obj()->ty))
            && nttp_declared_int(td, &p))
            return false;
        if (!p.is_type && !td->runtime && !out[i].ty && !out[i].obj() && !out[i].fn() && !out[i].vph
            && (!out[i].vty || out[i].vty->is_integer()))
            if (Type* dt = nttp_int_type(td, &p); dt && dt != out[i].vty) {
                TArg c = out[i];
                c.vty = nullptr;
                type_value_arg(td, &p, c);
                if (c.value != out[i].value) return false;
            }
    }
    if (!pointer_args_fit(td, out)) return false;
    TBound bound;
    bound.assign(td->params.size(), false);
    for (usize i = 0; i < out.size(); ++i) bound[i] = true;
    usize explicit_n = out.size();
    u64 given_bits = given_prefix(explicit_n);
    out.resize(td->params.size());
    if (fixed) [[unlikely]]
        for (auto& [i, a] : *fixed)
            if (i < 63 && i < bound.size() && !bound[i]) out[i] = a, bound[i] = true, given_bits |= 1ull << i;
    if (why) why->kind = DeduceWhy::None, why->from.assign(td->params.size(), 0);
    if (!deduce_call_args(td, args, out, bound, given_bits, why)) return false;
    if (fixed) [[unlikely]]
        for (auto& [i, a] : *fixed)
            if (i < 63 && i < out.size() && a.ty && is_dependent(a.ty) && !(out[i].ty = ctad_subst(a.ty, out))) return false;
    for (usize i = 0; i < td->params.size(); ++i) {
        if (bound[i]) {
            if (!td->params[i].is_type && !td->params[i].is_pack) type_value_arg(td, &td->params[i], out[i]);
            continue;
        }
        if (why) why->kind = DeduceWhy::Undeduced, why->param = i;
        if (!td->params[i].dflt_pos) return false;
        Vec<TArg> given(out.begin(), out.begin() + i);
        TArg got;
        if (!default_targ_memoized(td, given, i, got)) return false;
        const TParamDef& p = td->params[i];
#if FTLC_CUDA
        if (!p.is_pack && signature_may_fail(td) && !nttp_type_ok(td, given, i))
#else
        if (!p.is_type && !p.is_template && !p.is_pack && p.type_pos && signature_may_fail(td) && !nttp_type_ok(td, given, i))
#endif
            return false;
        out[i] = got;
    }
    if (why) why->kind = DeduceWhy::Substitution;
    for (usize i = 0; i < td->params.size(); ++i)
        if (const TParamDef& p = td->params[i]; p.is_template && !p.is_pack && p.ttp_arity && out[i].tt()) {
            usize k = p.ttp_arity - 1u, req = 0;
            bool any = false;
            for (const TParamDef& q : out[i].tt()->params) req += !q.dflt_pos && !q.is_pack, any |= q.is_pack;
            if (k < req || (!any && k > out[i].tt()->params.size()) || !tt_arg_fits(p, out[i].tt())) return false;
        }
    for (usize i = 0; i < td->params.size() && i < explicit_n; ++i)
        if (const TParamDef& p = td->params[i]; !p.is_pack && (p.is_template ? !out[i].tt() : out[i].tt() && !out[i].ty))
            return false;
#if FTLC_CUDA
    if (why) why->kind = DeduceWhy::None;
    if (td->constraints() && !check_constraints_impl(td, out, why)) return false;
    if (why) why->kind = DeduceWhy::Substitution;
    if (!td->guide_ret && !td->guide_of && signature_may_fail(td, &out) && !instantiate_func(td, out)) return false;
#else
    if (!td->guide_ret && !(td->is_ctor && !td->owner) && signature_may_fail(td, &out) && !instantiate_func(td, out)) return false;
#endif
    if (why) why->kind = DeduceWhy::None;
#if FTLC_CUDA
    return true;
#else
    return !td->constraints() || check_constraints_impl(td, out, why);
#endif
}

bool Parser::deduce_call_args(TemplateDef* td, Vec<Expr*>& args, Vec<TArg>& out, TBound& bound, u64 given_bits,
                              DeduceWhy* why) {
    Type* pat = td->pattern;
    usize np = pat->params.size(), nt = td->params.size();
    bool pack_param = np && find_pack(pat->params[np - 1]);
    Deduction d(*this, std::move(out), std::move(bound));
    d.given = given_bits;
    if (!td->deduce_tables) deduce_tables(td);
    d.value_type_of = &td->value_type_of, d.value_packs = &td->value_packs, d.decl_of = td;
    Vec<Type*> given(given_bits ? nt : 0, nullptr);
    auto given_at = [&](usize k) { return k < given.size() ? given[k] : nullptr; };
    for (usize k = 0; given_bits && k < nt; ++k)
        if (given_bit(given_bits, k) && td->params[k].is_pack && is_arg_pack(d.out[k].ty)) given[k] = d.out[k].ty, d.bound[k] = false;
    Type* fpat = pack_param ? Deduction::expansion(pat->params[np - 1]) : nullptr;
    SmallVec<PackAt, 4> fidx;
    if (fpat) d.packs_in(fpat, fidx);
    Vec<ThinVec<Type*>> fgot(fidx.size());
    Vec<bool> fset(fidx.size(), false);
    usize skip = 0;
    for (usize k = 0; k < fidx.size(); ++k)
        if (Type* g = given_at(fidx[k].first)) {
            fgot[k].assign(g->params.begin(), g->params.end()), fset[k] = true;
            skip = max(skip, g->params.size());
        }
    for (usize i = 0; i < args.size(); ++i) {
        bool in_pack = pack_param && i + 1 >= np;
        if (!in_pack && i >= np) {
            if (std::any_of(args.begin() + i, args.end(), [](Expr* e) { return e->kind == ExprKind::InitList; }))
                return false;
            break;
        }
        if (in_pack && i - (np - 1) < skip) continue;
        Type* pp = in_pack ? fpat : pat->params[i];
        if (why) why->arg = i;
        usize n0 = d.cur.size();
        if (in_pack)
            for (auto& k : fidx) d.cur.push_back({k.first, nullptr});
        TBound before;
        if (given_bits || why) before = d.bound;
        int r = deduce_call_arg(d, td, pp, args[i], why);
        if (in_pack) {
            for (usize k = 0; k < fidx.size(); ++k)
                if (Type* e = d.cur[n0 + k].el) fgot[k].push_back(e), fset[k] = true;
            d.cur.resize(n0);
        }
        if (r == 0) {
            if ((!(given_prefix(nt) & ~given_bits) || tparams_given(pp, given_bits)) && !in_pack) {
                if (given_bits || why) d.bound = before;
                d.conflict = SIZE_MAX;
                continue;
            }
            if (why) {
                if (d.conflict < nt && d.conflict_a)
                    why->kind = DeduceWhy::Conflict, why->param = d.conflict, why->a = d.conflict_a, why->b = d.conflict_b;
                else if (why->kind != DeduceWhy::Mismatch)
                    why->kind = DeduceWhy::Mismatch, why->a = pp, why->b = args[i]->ty;
            }
            return false;
        }
        if (why)
            for (usize k = 0; k < nt && k < d.bound.size(); ++k)
                if (d.bound[k] && !before[k] && k < why->from.size()) why->from[k] = i;
    }
    for (usize k = 0; k < fidx.size(); ++k) {
        if (!fset[k]) continue;
        Type* pk = make_pack(std::move(fgot[k]));
        pk->ntv = fidx[k].second->ntv;
        if (!d.bind_pack(fidx[k].first, pk)) return false;
    }
    for (usize k = 0; k < nt; ++k) {
        if (!td->params[k].is_pack) continue;
        if (Type* g = given_at(k)) {
            if (!d.bound[k]) {
                d.out[k] = {g, 0}, d.bound[k] = true;
                continue;
            }
            const auto& e = d.out[k].ty->params;
            if (e.size() < g->params.size()) return false;
            for (usize j = 0; j < g->params.size(); ++j)
                if (!g->params[j] || !same_type_cv(g->params[j], e[j])) return false;
            continue;
        }
        if (!d.bound[k]) {
            d.grow(k);
            d.out[k] = {make_pack({}), 0};
            d.out[k].ty->ntv = !td->params[k].is_type && !td->params[k].is_template;
            d.bound[k] = true;
        }
    }
    out = std::move(d.out), bound = std::move(d.bound);
    out.resize(nt), bound.resize(nt, false);
    return true;
}

int Parser::deduce_call_list(Deduction& d, TemplateDef* td, Type* bp, Expr* e, DeduceWhy* why) {
    const Vec<Expr*>& il = e->args();
    if (il.empty()) return -1;
    static const u32 il_sym = interner().intern("initializer_list");
    if (bp->kind == TypeKind::Dep && bp->tmpl && bp->tmpl->runtime && bp->tmpl->name == il_sym && !bp->params.empty()
        && bp->params[0]) {
        for (Expr* x : il)
            if (deduce_call_arg(d, td, bp->params[0], x, why) == 0) return 0;
        return 1;
    }
    if (bp->kind == TypeKind::Array) {
        auto bind_n = [&](usize vi) {
            return d.in_cur(vi) ? d.bind_elem(vi, ntv_type(i64(il.size()), nullptr))
                                : d.bind_value(vi, TArg{nullptr, i64(il.size())});
        };
        if (tparams_given(bp->base, d.given))
            return is_value_param(bp->count) ? bind_n(value_param_index(bp->count)) ? 1 : 0 : -1;
        if (is_value_param(bp->count) && !bind_n(value_param_index(bp->count))) return 0;
        for (Expr* x : il)
            if (deduce_call_arg(d, td, bp->base, x, why) == 0) return 0;
        return 1;
    }
    return -1;
}

Type* Parser::overload_set_arg(Deduction& d, Type* pp, Expr* e) {
    Type* only = nullptr;
    usize hits = 0;
    bool r = pp->kind == TypeKind::Ref && !pp->copy_in;
    Vec<Func*> set;
    if (auto o = overload_refs_.find(e); o != overload_refs_.end()) {
        set = o->second;
#if FTLC_CUDA
    } else if (e->fn->next_overload) {
#else
    } else {
#endif
        for (Func* g = e->fn; g; g = g->next_overload) set.push_back(g);
        if (any_of(set, [](Func* g) { return !g->runtime; }))
            erase_if(set, [](Func* g) { return g->runtime; });
        if (set.size() == 1) return visible_func_type(set[0]);
#if FTLC_CUDA
    } else if (e->fn->inst_of) {
        return visible_func_type(e->fn);
    } else {
        collect_methods(e->fn->cls, e->fn->method, set);
        erase_if(set, [](Func* g) { return !g->is_static; });
        if (set.size() < 2) return visible_func_type(e->fn);
#endif
    }
    for (Func* g : set) {
        Deduction t = d;
        Type* gt = visible_func_type(g);
        if (t.type(r ? pointee(pp) : Types::unqual(pp), r ? gt : ptr(gt))) only = gt, ++hits;
    }
    return hits == 1 ? only : hits ? nullptr : visible_func_type(e->fn);
}

int Parser::deduce_call_arg(Deduction& d, TemplateDef* td, Type* pp, Expr* e, DeduceWhy* why) {
    if (pp->kind == TypeKind::Ref && pp->copy_in) pp = pp->base;
    Type* bp = unref(pp);
    static const u32 bfs_sym = interner().intern("basic_format_string");
    if (bp->kind == TypeKind::Dep && bp->tmpl && bp->tmpl->runtime && bp->tmpl->name == bfs_sym)
        return -1;
    if (!Deduction::participates(pp)) return -1;
    if (e->kind == ExprKind::InitList) return deduce_call_list(d, td, bp, e, why);
    Type* at = Types::unqual(e->ty)->kind == TypeKind::Struct ? e->ty : Types::unqual(e->ty);
    bool fn_lv = false;
    if (e->kind == ExprKind::FuncRef) {
        if (template_refs_.contains(e->fn)) return -1;
        if (auto m = mixed_refs_.find(e); m != mixed_refs_.end()
            && any_of(m->second, [&](const TemplateDef* t) {
                   return !t->runtime || (e->fn->runtime && !e->fn->c_runtime);
               }))
            return -1;
#if FTLC_CUDA
        at = visible_func_type(e->fn), fn_lv = true;
        const bool several = names_several(e);
        if (several || (e->fn->cls && e->fn->is_static && e->fn->cls->is_struct())) {
            Type* only = overload_set_arg(d, pp, e);
            if (!only || (!several && !same_type(only, visible_func_type(e->fn)))) return -1;
            at = only;
        }
#else
        fn_lv = true;
        at = e->fn->next_overload || overload_refs_.contains(e) ? overload_set_arg(d, pp, e) : visible_func_type(e->fn);
        if (!at) return -1;
#endif
    } else if (at->kind == TypeKind::Func) {
        fn_lv = true;
    } else if (auto m = mfp_overloads_.find(e); m != mfp_overloads_.end()) {
        Type* only = nullptr;
        usize hits = 0;
        for (Func* g : m->second.all)
            if (Type* gt = g->is_static ? nullptr : member_fn_type(g, m->second.cls); gt) {
                Deduction t = d;
                if (t.type(Types::unqual(unref(pp)), gt)) only = gt, ++hits;
            }
        if (hits != 1) return -1;
        at = only;
    }
    auto obj_cv = [&](u8 known = 0) {
        u8 c = !(known & Type::cv_const) && (e->kind == ExprKind::Str || obj_const(e)) ? Type::cv_const : 0;
        return u8(c | (!(known & Type::cv_volatile) && obj_vol(e) ? Type::cv_volatile : 0));
    };
    if (pp->kind == TypeKind::Ref && !pp->copy_in) {
        bool fwd = pp->rref && pp->base->kind == TypeKind::TParam && !pp->pcv && !pp->base->cv;
        bool rv = is_rvalue(e);
        bool prvalue = rv && !comma_last(e)->xvalue && !fn_lv && e->kind != ExprKind::Str;
        if (pp->rref && !fwd && !fn_lv && cxx() && is_dependent(pp->base)
            && (at->is_struct() || at->is_scalar()) && !rv)
            return 0;
        if (pp->rref && !fwd && fn_lv && pp->base->kind == TypeKind::TParam) return 0;
        Type* p = pointee(pp);
        u8 cv = u8(at->cv | (prvalue ? 0 : obj_cv(fwd ? 0 : Deduction::inner_cv(p))));
        Type* a = cv ? Types::qual(at, cv) : at;
        if (fwd && (!rv || fn_lv || e->kind == ExprKind::Str)) a = ref(a);
        if (a->kind == TypeKind::Func && Types::unqual(p)->kind == TypeKind::TParam) p = Types::unqual(p);
        if (a->kind == TypeKind::Func && a->nx && p->kind == TypeKind::Func && !p->nx && !is_value_param(p->count))
            a = func(a->base, a->params, a->variadic);
        u8 want = Deduction::inner_cv(p);
        Type* el = Types::unqual(p);
        while (el->kind == TypeKind::Array) el = Types::unqual(el->base);
        if (usize k = usize(el->count); el->kind == TypeKind::TParam && !el->pack && el->count >= 0
            && k < d.bound.size() && d.bound[k] && d.out[k].ty)
            want |= Deduction::inner_cv(d.out[k].ty);
        if (!fwd && a->kind != TypeKind::Ref && a->kind != TypeKind::Func
            && (want & ~Deduction::inner_cv(a)))
            a = Deduction::elems_cv(a, want);
        if (!pp->rref && rv && !fn_lv && cxx() && plain_rvalue(e)
            && !((want | Deduction::inner_cv(a)) & Type::cv_const))
            return 0;
        if (deduce_call_pa(d, p, qual_conv_arg(p, a))) return 1;
        if (why && d.conflict == SIZE_MAX) why->kind = DeduceWhy::Mismatch, why->a = pp, why->b = a;
        return 0;
    }
    Type* p = Types::unqual(pp);
    Type* a = at->kind == TypeKind::Array ? at : Types::unqual(at);
    if (a->kind == TypeKind::Array) {
        u8 cv = u8(obj_cv() | (e->ty->cv & Type::cv_const));
        a = ptr(cv ? Types::qual(a->base, cv) : a->base);
    } else if (a->kind == TypeKind::Func) {
        a = ptr(a);
    } else if (a->kind == TypeKind::Ptr && !(a->pcv & Type::cv_const) && a->base->kind != TypeKind::Func && !a->nullp
               && e->kind != ExprKind::Int && cxx() && points_to_const(e)) {
        a = ptr(Types::qual(a->base, a->pcv | Type::cv_const));
    }
    if (p->kind == TypeKind::Ptr && a->kind == TypeKind::Ptr && !p->mem_of && !a->mem_of && a->base->kind == TypeKind::Func
        && a->base->nx && p->base->kind == TypeKind::Func && !p->base->nx && !is_value_param(p->base->count))
        a = ptr(func(a->base->base, a->base->params, a->base->variadic));
    if (p->mem_of && a->mem_of && p->kind == a->kind && p->base && a->base) {
        Type* nb = nullptr;
        if (p->kind != TypeKind::Ptr && (p->base->cv & ~a->base->cv))
            nb = Types::qual(Types::unqual(a->base), u8(p->base->cv | a->base->cv));
        if (p->kind == TypeKind::Ptr && a->base->kind == TypeKind::Func && a->base->nx && p->base->kind == TypeKind::Func
            && !p->base->nx && !is_value_param(p->base->count)) {
            nb = func(a->base->base, a->base->params, a->base->variadic);
            nb->fn_const = a->base->fn_const, nb->fn_vol = a->base->fn_vol, nb->mref = a->base->mref;
        }
        if (nb) {
            Type* q = arena().make<Type>();
            *q = *Types::unqual(a);
            q->base = nb, q->ptr_cache = nullptr, q->unq = q->quals = nullptr, q->cv = 0;
            a = q;
        }
    }
    return deduce_call_pa(d, p, qual_conv_arg(p, a)) ? 1 : 0;
}

Type* Parser::qual_conv_arg(Type* pt, Type* t) {
    pt = Types::unqual(pt);
    if (pt->kind != TypeKind::Ptr || t->kind != TypeKind::Ptr || pt->mem_of || t->mem_of || t->nullp) return t;
    Type *qp = pointee(pt), *pa = pointee(t);
    auto with_cv = [&](Type* r) { return t->cv ? Types::qual(r, t->cv) : r; };
    if (Types::unqual(qp)->kind == TypeKind::Array && Types::unqual(pa)->kind == TypeKind::Array) {
        u8 add = Deduction::inner_cv(qp) & ~Deduction::inner_cv(pa);
        return add ? with_cv(ptr(Deduction::elems_cv(pa, add))) : t;
    }
    u8 cv = u8(qp->cv | pa->cv);
    Type* in = qual_conv_arg(Types::unqual(qp), Types::unqual(pa));
    return in == Types::unqual(pa) && cv == pa->cv ? t : with_cv(ptr(cv ? Types::qual(in, cv) : in));
}

bool Parser::deduce_call_pa(Deduction& d, Type* p, Type* a) {
    Type *pc = p, *ac = a;
    if (pc->kind == TypeKind::Ptr && ac->kind == TypeKind::Ptr && !pc->mem_of && !ac->mem_of)
        pc = pointee(pc), ac = pointee(ac);
    bool vec = Types::unqual(pc)->is_vector() && is_dependent(Types::unqual(pc));
    bool tid = (Types::unqual(pc)->kind == TypeKind::Dep && Types::unqual(pc)->tmpl) || vec;
    if (!tid || !ac->is_struct()) return d.type(p, a);
    TBound sb = d.bound;
    usize nc = d.cur.size();
    bool nd = d.nondeduced;
    if (d.type(p, a)) return true;
    d.bound = sb, d.cur.resize(nc), d.nondeduced = nd;
    Vec<Type*> bases;
    auto collect = [&](auto& self, Type* t, int depth) -> void {
        if (depth > 1024) return;
        if (!t->is_struct() || !t->sd) return;
        complete_lazy(t);
        auto add = [&](Type* b) {
            if (b && b->is_struct() && !contains(bases, b)) bases.push_back(b), self(self, b, depth + 1);
        };
        for (const BaseSpec& b : t->sd->bases) add(b.ty);
        add(t->sd->lib_base);
    };
    collect(collect, Types::unqual(ac), 0);
    Vec<Pair<Type*, Deduction>> hits;
    u8 cv = ac->cv;
    auto lib = [&](u32 name) { return interner().name(name).starts_with("__ftl_"); };
    bool lib_p = Types::unqual(pc)->tmpl && lib(Types::unqual(pc)->tmpl->name);
    for (Type* b : bases) {
        if (!lib_p && lib(b->sd->tmpl ? b->sd->tmpl->name : b->sd->name)
            && !(b->sd->tmpl && is_hook(b->sd->tmpl->name, HookId::lib_astring)))
            continue;
        Deduction t = d;
        Type* bb = cv ? Types::qual(b, cv) : b;
        if (t.type(p, p == pc ? bb : a->cv ? Types::qual(ptr(bb), a->cv) : ptr(bb))) hits.push_back({b, std::move(t)});
    }
    Vec<usize> best;
    for (usize i = 0; i < hits.size(); ++i)
        if (!any_of(hits, [&](auto& o) { return o.first != hits[i].first && is_base_of(hits[i].first, o.first, nullptr); }))
            best.push_back(i);
    if (best.size() != 1) return false;
    d.take(std::move(hits[best[0]].second));
    d.conflict = SIZE_MAX;
    return true;
}

void Parser::add_concept(u32 sym, ConceptDef* cd) {
    if (sym >= concept_sym_.size()) concept_sym_.resize(usize(sym) + 1 + sym / 4, 0);
    concept_sym_[sym] = 1;
    auto [it, fresh] = concept_defs_.try_emplace(sym, cd);
    if (fresh) return;
    u32 n = ns_effective(cd->ns);
    ConceptDef** link = &cd->other;
    for (ConceptDef* c = it->second; c; c = c->other)
        if (ns_effective(c->ns) != n) *link = c, link = &c->other;
    *link = nullptr;
    it->second = cd;
}

ConceptDef* Parser::concept_named(u32 sym, usize k) const {
    auto it = concept_defs_.find(sym);
    if (it == concept_defs_.end()) return nullptr;
    ConceptDef* cd = it->second;
    if (!cd->other) [[likely]]
        return cd;
    usize s = k;
    auto ident = [&](usize i, u32 sym) { return toks_[i].kind == Tok::Ident && toks_[i].sym == sym; };
    while (s >= 2 && toks_[s - 1].kind == Tok::ColonColon && toks_[s - 2].kind == Tok::Ident && !ident(s - 2, S_requires))
        s -= 2;
    int q = -1;
    if (s >= 1 && toks_[s - 1].kind == Tok::ColonColon) {
        Tok p = s >= 2 ? toks_[s - 2].kind : Tok::Eof;
        usize o = s - 1;
        for (int d = 0; p == Tok::RParen && --o > 0;)
            if (!(d += toks_[o].kind == Tok::RParen ? 1 : toks_[o].kind == Tok::LParen ? -1 : 0)) break;
        if ((p == Tok::Ident && !ident(s - 2, S_requires)) || p == Tok::Gt || p == Tok::Shr
            || (p == Tok::RParen && o > 0 && ident(o - 1, S_decltype)))
            return cd;
        q = 0;
    }
    for (usize j = s; j < k; j += 2) {
        if (toks_[j].sym == S_std) {
            if (q < 0) q = 0;
            continue;
        }
        const Entry* e = q >= 0 ? lookup_in(u32(q), toks_[j].sym) : lookup(toks_[j].sym);
        if (!e || e->kind != EntryKind::Namespace) return cd;
        q = int(e->value);
    }
    if (q >= 0) {
        for (ConceptDef* c = cd; c; c = c->other)
            if (ns_effective(c->ns) == ns_effective(u32(q))) return c;
        return cd;
    }
    ConceptDef* best = cd;
    int rank = INT32_MAX;
    for (ConceptDef* c = cd; c; c = c->other)
        if (int r = ns_rank(c->ns); r >= 0 && r < rank) best = c, rank = r;
    return best;
}

int Parser::closure_accepts(Type* callee, ListRef<Type*> args, bool pred) {
    constexpr u8 vol = Type::cv_volatile;
    Type* f = unref(callee);
    if (generic_lambdas_.contains(f->sd) || f->sd->methods.empty()) return -1;
    const Func* op = nullptr;
    for (const Func* m : f->sd->methods)
        if (m->method == S_operator_call) {
            if (op) return -1;
            op = m;
        }
    if (!op || op->xobj || op->ty->variadic || op->req_pos || op->ty->params.size() != args.size() + op->hidden) return -1;
    u8 fcv = cv_through(callee);
    if (fcv & vol || (fcv && op->mutable_lambda)) return -1;
    if (pred && op->ty->base->kind != TypeKind::Bool) return -1;
    for (usize i = 0; i < args.size(); ++i) {
        Type *a = args[i], *p = op->ty->params[i + op->hidden];
        if (!a || a->vph || !p || p->vph || p->copy_in) return -1;
        Type *ta = Types::unqual(unref(a)), *tp = Types::unqual(unref(p));
        if (cv_through(a) & vol || (p->kind == TypeKind::Ref && cv_through(p) & vol)) return -1;
        if (p->kind != TypeKind::Ref) {
            bool arith = tp->is_arith() && ta->is_arith() && !tp->is_enum && !ta->is_enum;
            if (!arith && !(tp->is_scalar() && ta == tp)) return -1;
        } else {
            if (p->rref || ta != tp || tp->kind == TypeKind::Array || tp->kind == TypeKind::Func) return -1;
            if (!(cv_through(p) & Type::cv_const) && (a->kind != TypeKind::Ref || a->rref || cv_through(a) & Type::cv_const)) return -1;
        }
    }
    return 1;
}

int Parser::closure_concept(const TemplateDef* td, const Vec<TArg>& args) {
    if (!td->runtime || args.empty() || args.size() > 2 || !args[0].ty || args[0].vph) return -1;
    Type* f = unref(args[0].ty);
    if (!f->is_class() || !f->sd || !f->sd->is_closure) return -1;
    constexpr u8 vol = Type::cv_volatile;
    StringView n = interner().name(td->name);
    bool same = n == "constructible_from";
    if (same || n == "copy_constructible" || n == "move_constructible" || n == "destructible") {
        if (args[0].ty != f || f->cv || args.size() != (same ? 2 : 1)) return -1;
        if (same) {
            const Type* pk = args[1].ty;
            if (!pk || pk->kind != TypeKind::TParam || !pk->pack || pk->ntv
                || pk->params.size() != 1)
                return -1;
            Type* a = pk->params[0];
            if (!a || a->vph || Types::unqual(unref(a)) != f || cv_through(a) & vol) return -1;
        }
        for (const Field& x : f->sd->fields)
            if (!x.ty || x.ty->vol || x.ty->cv & vol || x.is_volatile || !(x.ty->is_scalar() || x.ty->kind == TypeKind::Ref)) return -1;
        return 1;
    }
    bool pred = n == "predicate";
    if ((!pred && n != "invocable" && n != "regular_invocable") || args.size() != 2) return -1;
    const Type* pk = args[1].ty;
    if (!pk || pk->kind != TypeKind::TParam || !pk->pack || pk->ntv || pk->count != Type::unknown_count) return -1;
    return closure_accepts(args[0].ty, pk->params, pred);
}

bool Parser::shape_object(const Type* t) {
    if (t->vol || t->cv & Type::cv_volatile || t->atomic || t->mem_of || t->bitw || t->vph || t->ntv || !t->size) return false;
    while (t->kind == TypeKind::Array) t = t->base;
    return t->is_scalar() || t->is_vector() || (t->is_struct() && t->sd && t->sd->complete);
}
bool Parser::shape_scalar(const Type* t) {
    if (!t->is_scalar() || t->cv || t->vol || t->atomic || t->mem_of || t->bitw || t->vph || t->ntv || t->nullp || !t->size) return false;
    if (!t->is_ptr()) return true;
    TypeKind k = t->base ? t->base->kind : TypeKind::Func;
    return k != TypeKind::Func && k != TypeKind::Dep && k != TypeKind::TParam && !(t->pcv & Type::cv_volatile);
}
bool Parser::shape_iterator(const Type* t) {
    return shape_scalar(t) && t->is_ptr() && shape_object(t->base) && !is_dependent(t->base);
}
Type* Parser::shape_range_item(Type* t) {
    Type* r = unref(t);
    u8 cv = cv_through(t);
    if (cv & Type::cv_volatile || r->vol || r->atomic || is_dependent(t)) return nullptr;
    if (r->kind == TypeKind::Array ? r->count <= 0 : !r->is_vector() || r->base->kind == TypeKind::Bool) return nullptr;
    return shape_object(r->base) ? Types::qual(r->base, cv) : nullptr;
}

enum class ShapeRule : u8 { None, Iterator, SameIterator, IteratorIs, Range, InputRange, Scalar, OrderedScalar, ConstructFrom, AssignFrom, SameRef, PredicateOver, ImplicitDefault };
static ShapeRule shape_rule(StringView n) {
    static constexpr Pair<StringView, ShapeRule> rules[] = {
        {"__ftl_bidi_iter", ShapeRule::Iterator}, {"__ftl_fw_it", ShapeRule::SameIterator}, {"__ftl_fw_rng", ShapeRule::InputRange},
        {"__ftl_in_it", ShapeRule::SameIterator}, {"__ftl_in_rng", ShapeRule::InputRange}, {"__ftl_ipred", ShapeRule::PredicateOver},
        {"__ftl_iter_is", ShapeRule::IteratorIs}, {"__ftl_rng", ShapeRule::Range}, {"__ftl_tup_impdef", ShapeRule::ImplicitDefault}, {"assignable_from", ShapeRule::AssignFrom},
        {"bidirectional_iterator", ShapeRule::Iterator}, {"common_reference_with", ShapeRule::SameRef},
        {"constructible_from", ShapeRule::ConstructFrom}, {"contiguous_iterator", ShapeRule::Iterator},
        {"copy_constructible", ShapeRule::Scalar}, {"copyable", ShapeRule::Scalar}, {"equality_comparable", ShapeRule::OrderedScalar},
        {"forward_iterator", ShapeRule::Iterator}, {"incrementable", ShapeRule::Iterator}, {"indirect_unary_predicate", ShapeRule::PredicateOver},
        {"indirectly_readable", ShapeRule::Iterator}, {"input_iterator", ShapeRule::Iterator},
        {"input_or_output_iterator", ShapeRule::Iterator}, {"movable", ShapeRule::Scalar}, {"move_constructible", ShapeRule::Scalar},
        {"random_access_iterator", ShapeRule::Iterator}, {"regular", ShapeRule::OrderedScalar}, {"semiregular", ShapeRule::Scalar},
        {"sentinel_for", ShapeRule::SameIterator}, {"sized_sentinel_for", ShapeRule::SameIterator},
        {"swappable", ShapeRule::Scalar}, {"totally_ordered", ShapeRule::OrderedScalar}, {"weakly_incrementable", ShapeRule::Iterator},
    };
    for (const auto& [name, r] : rules)
        if (name == n) return r;
    return ShapeRule::None;
}

#ifdef SHAPE_VERIFY
static usize shape_seen = 0;
#endif
int Parser::shape_concept(const ConceptDef* cd, const Vec<TArg>& args) {
    if (cd->shape == 255) cd->shape = cd->td->runtime ? u8(shape_rule(interner().name(cd->td->name))) : 0;
    ShapeRule rule = ShapeRule(cd->shape);
    if (rule == ShapeRule::None || args.empty()) return -1;
    for (const TArg& a : args)
        if (!a.ty || a.vph) return -1;
    constexpr u8 vol = Type::cv_volatile;
    auto object = shape_object;
    auto scalar = shape_scalar;
    auto iterator = shape_iterator;
    Type* t = args[0].ty;
    auto packed = [&]() -> Type* {
        const Type* pk = args.size() == 2 ? args[1].ty : nullptr;
        return pk && pk->kind == TypeKind::TParam && pk->pack && !pk->ntv && pk->count == Type::unknown_count && pk->params.size() == 1
            ? pk->params[0] : nullptr;
    };
    switch (rule) {
        case ShapeRule::Iterator: return args.size() == 1 && iterator(t) ? 1 : -1;
        case ShapeRule::SameIterator: return args.size() == 2 && args[1].ty == t && iterator(t) ? 1 : -1;
        case ShapeRule::IteratorIs: {
            const Type* tag = args.size() == 2 ? args[1].ty : nullptr;
            if (!iterator(t) || !tag->is_class() || !tag->sd || tag->sd->user_class) return -1;
            StringView n = interner().name(tag->sd->name);
            return n == "input_iterator_tag" || n == "forward_iterator_tag" || n == "bidirectional_iterator_tag" || n == "random_access_iterator_tag" ? 1 : -1;
        }
        case ShapeRule::Range:
        case ShapeRule::InputRange: {
            if (args.size() != 1) return -1;
            if (iterator(t) || (scalar(t) && t->is_arith() && !t->is_enum)) return 0;
            return shape_range_item(t) ? 1 : -1;
        }
        case ShapeRule::Scalar: return args.size() == 1 && scalar(t) ? 1 : -1;
        case ShapeRule::ImplicitDefault: return args.size() == 1 && (scalar(t) || (!t->cv && (t->std_vector || t->std_string) && object(t))) ? 1 : -1;
        case ShapeRule::OrderedScalar: return args.size() == 1 && scalar(t) && !t->is_enum && !is_dependent(t) ? 1 : -1;
        case ShapeRule::ConstructFrom: {
            Type* a = packed();
            return a && !a->vph && scalar(t) && Types::unqual(unref(a)) == t && !(cv_through(a) & vol) ? 1 : -1;
        }
        case ShapeRule::AssignFrom: {
            if (args.size() != 2 || t->kind != TypeKind::Ref || t->rref || cv_through(t)) return -1;
            Type *l = unref(t), *r = args[1].ty;
            return scalar(l) && Types::unqual(unref(r)) == l && !(cv_through(r) & vol) ? 1 : -1;
        }
        case ShapeRule::SameRef: {
            if (args.size() != 2) return -1;
            Type* u = args[1].ty;
            if (t->kind != TypeKind::Ref || u->kind != TypeKind::Ref || t->rref || u->rref || is_dependent(t)) return -1;
            return Types::unqual(unref(t)) == Types::unqual(unref(u)) && cv_through(t) == cv_through(u) && !(cv_through(t) & vol) && object(Types::unqual(unref(t))) ? 1 : -1;
        }
        case ShapeRule::PredicateOver: {
            if (args.size() < 2 || t->kind == TypeKind::Ref || !t->is_class() || !t->sd || !t->sd->is_closure || !iterator(args[1].ty)) return -1;
            if (args.size() == 3) {
                const Type* id = args[2].ty;
                if (!id->is_class() || !id->sd || id->sd->user_class || id->cv || interner().name(id->sd->name) != "identity") return -1;
            }
            static const TemplateDef copies = [] { TemplateDef d; d.runtime = true; d.name = interner().intern("copy_constructible"); return d; }();
            if (closure_concept(&copies, {args[0]}) != 1) return -1;
            Type *item = args[1].ty->base, *seen = Types::ref(Types::qual(item, args[1].ty->pcv)), *lv = Types::ref(t);
            if (closure_accepts(lv, {seen}, true) != 1) return -1;
            return !args[1].ty->pcv || closure_accepts(lv, {Types::ref(item)}, true) == 1 ? 1 : -1;
        }
        default: return -1;
    }
}

bool Parser::eval_concept(ConceptDef* cd, Vec<TArg> args) {
    if (!cd) return true;
    TemplateDef* td = cd->td;
    collapse_pack(td, args);
    InstHit& hit = inst_hit(concept_hits_, inst_hash(td, args));
    if (hit.td == td && same_inst_args(hit.args, args)) return hit.b;
    String key = std::to_string(reinterpret_cast<uintptr_t>(td)) + ":" + targ_key(args);
    auto [c, fresh] = concept_cache_.try_emplace(std::move(key), 2);
    if (!fresh) {
        if (c->second == 2 && !td->runtime) {
            if (sfinae_) sfinae_fail_ = true;
            return false;
        }
        return c->second;
    }
    if (closure_concept(td, args) == 1) return c->second = 1, true;
    int shape = shape_concept(cd, args);
#ifdef SHAPE_VERIFY
    if (shape >= 0) shape_seen++;
#else
    if (shape >= 0) return c->second = shape;
#endif
    ConceptDef* post = nullptr;
    Type* tag = nullptr;
    if (lib_redirects_) [[unlikely]] post = concept_redirect(td, cd, args, tag);
    u8& slot = c->second;
    bool r = softly([&] {
        push_floor_scope();
        Type* sv_cls = cur_class_;
        Var* sv_this = this_var_;
        u32 sv_ns = cur_ns_;
        cur_class_ = nullptr;
        this_var_ = nullptr;
        Override in_c(in_concept_, true);
        cur_ns_ = td->ns;
        Vec<TArg> dflt;
        if (args.size() < td->params.size()) dflt = template_args(td, args);
        const Vec<TArg>& full = args.size() < td->params.size() ? dflt : args;
        bind_params(td->params, full);
        bool ok = constraint_value(cd->expr_pos, cd->expr_end);
        cur_class_ = sv_cls;
        this_var_ = sv_this;
        cur_ns_ = sv_ns;
        pop_scope();
        return ok;
    });
    if (post && r) [[unlikely]] {
        Vec<TArg> on{TArg{Types::unqual(args[0].ty->kind == TypeKind::Ref ? Types::pointee(args[0].ty) : args[0].ty)}};
        if (tag) on.push_back(TArg{tag});
        r = eval_concept(post, std::move(on));
    }
    slot = r;
#ifdef SHAPE_VERIFY
    if (shape >= 0 && shape != r) { String m = "SHAPE " + String(interner().name(td->name)); for (auto& a : args) m += " " + Types::str(a.ty); m += r ? " =1\n" : " =0\n"; (void)!write(2, m.data(), m.size()); }
#endif
    InstHit& h = inst_hit(concept_hits_, inst_hash(td, args));
    h.td = td, h.args = std::move(args), h.b = r;
    return r;
}

bool Parser::concept_id_at(usize k) {
    usize start = k;
    while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) k += 2;
    if (peek(k).kind != Tok::Ident || !is_concept_sym(peek(k).sym)) return false;
    if (in_runtime())
        if (auto it = concept_defs_.find(peek(k).sym); it != concept_defs_.end()) {
            bool lib = false;
            for (const ConceptDef* c = it->second; c && !lib; c = c->other) lib = c->td && c->td->runtime;
            if (!lib) return false;
        }
    if (usize len; k >= start + 2) {
        if (const Entry* e = k == start + 2 ? lookup(peek(start).sym) : nullptr; e && e->kind == EntryKind::Type)
            return false;
        u32 m = ranges_name(k - 2, &len);
        if (m && len == 2 && is_concept_sym(m)) return false;
        if (usize end; !in_runtime())
            if (int q = qual_chain(start, &end); q > 0 && end == k)
                if (const Entry* e = lookup_in(u32(q), peek(k).sym); e && !e->rt) return false;
        if (k == start + 2 && peek(start).sym == S_std) {
            bool in_std = false;
            if (auto it = concept_defs_.find(peek(k).sym); it != concept_defs_.end())
                for (const ConceptDef* c = it->second; c && !in_std; c = c->other)
                    in_std = c->td->runtime || (ns_effective(c->ns) && nss_[ns_effective(c->ns)].sym == S_std);
            if (!in_std) return false;
        }
    }
    if (k == start) {
        if (u32 off; cur_class_ && cur_class_->is_struct() && cur_class_->sd
                     && (find_field(cur_class_, peek(k).sym, &off) || (!in_runtime() && class_member_named(cur_class_, peek(k).sym))))
            return false;
        if (const Entry* e = lookup(peek(k).sym);
            e
            && ((e->kind == EntryKind::Var && e->depth > 0)
#if !FTLC_CUDA
                || (!e->rt && e->kind != EntryKind::Type && e->kind != EntryKind::Namespace))) {
#endif
#if FTLC_CUDA
                || (!e->rt && e->kind != EntryKind::Type && e->kind != EntryKind::Namespace
                    && !declared_late(peek(k).sym, e, true)))) {
#endif
            return in_runtime();
        }
    }
    return true;
}

bool Parser::type_constraint(TArg first) {
    u32 ranges_sym = 0;
    if (is(Tok::ColonColon) && peek(1).kind == Tok::Ident) next();
    while (peek().kind == Tok::Ident && peek(1).kind == Tok::ColonColon) {
        usize len;
        if (u32 m = ranges_name(0, &len); m && len == 2 && is_concept_sym(m)) ranges_sym = m;
        pos_ += 2;
    }
    u32 sym = expect(Tok::Ident).sym;
    if (ranges_sym) sym = ranges_sym;
    Vec<TArg> args{first};
    ConceptDef* cd = concept_named(sym, pos_ - 1);
    if (is(Tok::Lt)) {
        Vec<TArg> all = parse_template_arg_list(cd ? cd->td : nullptr, nullptr, &first);
        if (cd) args = std::move(all);
    }
    if (first.ty && first.ty->kind == TypeKind::TParam && first.ty->pack
        && first.ty->count == Type::unknown_count) {
        for (Type* el : first.ty->params) {
            Vec<TArg> a = args;
            a[0] = {el->ntv ? el->base ? el->base : el->nt_obj() ? Types::unqual(el->nt_obj()->ty) : int_type : el, 0};
            if (!eval_concept(cd, std::move(a))) return false;
        }
        return true;
    }
    return eval_concept(cd, std::move(args));
}

Expr* Parser::requires_expr(SrcLoc loc) {
    next();
    push_scope();
    Func* sv_fn = fn_;
    bool sv_plain = exchange(req_plain_, !in_concept_ && sv_fn && !sv_fn->tmpl_inst && !in_vtmpl_
                                                  && !(sv_fn->cls && sv_fn->cls->sd && !sv_fn->cls->sd->bindings.empty()));
    auto sv_lambdas = std::move(lambdas_);
    lambdas_.clear();
    fn_ = arena().make<Func>();
    fn_->ty = arena().make<Type>();
    fn_->ty->kind = TypeKind::Func;
    fn_->ty->base = void_type;
    Override req_ctx(requires_ctx_, in_concept_ ? nullptr : sv_fn && sv_fn == requires_fn_ ? requires_ctx_ : sv_fn);
    Override req_fn(requires_fn_, fn_);
    Override req_nn(not_noexcept_, not_noexcept_);
    bool sv_req = exchange(in_requires_, true);
    bool ok = true;
    usize list_end = is(Tok::LParen) ? skip_group(toks_, pos_) : pos_;
    bool any_pack = std::any_of(toks_.begin() + pos_, toks_.begin() + list_end,
                                [](const Token& t) { return t.kind == Tok::Ellipsis; });
    if (is(Tok::LParen)) ok = softly([&] {
        next();
        while (!accept(Tok::RParen)) {
            u32 n = 0, ename = 0;
            u8 dcv = 0;
            auto param = [&]() -> Type* {
                DeclSpec ds = decl_spec();
                saw_ellipsis_ = false;
                Type* t = declarator(ds, &n, nullptr);
                saw_ellipsis_ = false;
                if (Type* u = t->kind == TypeKind::Ref ? t->base : t;
                    (n || ename) && Types::unqual(u)->kind == TypeKind::Void)
                    return nullptr;
                dcv = decl_cv_;
                if (t->kind == TypeKind::Array) {
                    u8 ecv = (dcv & Var::obj_const ? Type::cv_const : 0) | (dcv & Var::obj_vol ? Type::cv_volatile : 0);
                    t = ptr(ecv ? Types::qual(t->base, ecv) : t->base);
                    dcv = ecv & Type::cv_const ? Var::pointee_const : 0;
                } else if (t->kind == TypeKind::Func) {
                    t = ptr(t);
                }
                complete_grown(t);
                return t;
            };
            auto var = [&](u32 name, Type* t) {
                Var* v = new_var(name, t);
                v->loc = loc;
                v->cv = dcv;
                declare(name, EntryKind::Var, v, 0, loc);
            };
            usize from = pos_;
            PatternPacks pp;
            int np = -1;
            ParamExtent px = any_pack ? param_ellipsis() : ParamExtent{};
            if (px.ell) {
                np = pattern_packs(from, px.scan_end, pp);
                if (np < -1) return false;
                ename = toks_[px.ell + 1].kind == Tok::Ident ? toks_[px.ell + 1].sym : 0;
                if (np >= 0 && ename) declare_pack(ename);
            }
            for (int i = 0; i < np; ++i) {
                usize rmark = renamed_toks_.size();
                push_scope();
                bind_pattern_elem(pp, usize(i));
                pos_ = from;
                Type* t = param();
                pop_scope();
                undo_renames(rmark);
                if (!t) return false;
                if (ename) var(pack_elem_sym(ename, i), t);
            }
            if (np >= 0) pos_ = px.end;
            else {
                Type* t = param();
                if (!t) return false;
                if (n) var(n, t);
            }
            accept(Tok::Comma);
        }
        return true;
    }, true);
    pos_ = list_end;
    expect(Tok::LBrace);
    while (!accept(Tok::RBrace)) {
        usize end = pos_;
        int d = 0;
        for (;; ++end) {
            Tok k = toks_[end].kind;
            if (k == Tok::Eof) fatal(loc, "unterminated requires-expression");
            d += nesting(k);
            if (k == Tok::Semi && d == 0) break;
        }
        if (ok)
            ok = softly([&] {
                bool cast = toks_[end - 1].kind == Tok::RParen || toks_[end - 1].kind == Tok::RBrace;
                if (!cast && accept(Tok::KwTypename)) {
                    type_name();
                    return pos_ == end;
                }
                if (is_ident(S_requires)) {
                    next();
                    return constraint_value(pos_, end);
                }
                if (accept(Tok::LBrace)) {
                    usize lb = pos_;
                    usize mark = temps_.size();
                    bool sv_check = no_exc_check_;
                    no_exc_check_ = true;
                    Expr* e = expression();
                    no_exc_check_ = sv_check;
                    temps_.resize(mark);
                    usize at = pos_ - 1;
                    for (; toks_[lb].kind == Tok::LParen && closer(lb) == at; ++lb) --at;
                    bool named = toks_[at].kind == Tok::Ident;
                    expect(Tok::RBrace);
                    if (overload_set_value(e)) return false;
                    if (accept(Tok::KwNoexcept) && !no_throw(e)) return false;
                    if (accept(Tok::Arrow)) {
                        Type* t = e->ty;
                        const Expr* q = (e->kind == ExprKind::Assign || e->kind == ExprKind::PreInc) && e->a ? e->a : e;
                        u8 ecv = (obj_const(q) ? Type::cv_const : 0) | (obj_vol(q) ? Type::cv_volatile : 0);
                        bool folded = (e->kind == ExprKind::Int && e->var && !e->var->nttp)
                            || e == vtmpl_const_expr_;
                        if (folded && (!e->var || e->var->is_const || (e->var->cv & Var::obj_const))) ecv |= Type::cv_const;
                        const Expr* last = comma_last(e);
                        bool lv_op = (e->kind == ExprKind::PreInc || e->kind == ExprKind::Assign || e->kind == ExprKind::Comma)
                            && designates_lvalue(e) && !e->xvalue
                            && !(last->kind == ExprKind::Var && (last->var->prvalue || last->var->is_temp));
                        if (const Expr* l = comma_last(e); (l->kind == ExprKind::Assign || l->kind == ExprKind::PreInc) && l->a
                            && l->a->kind == ExprKind::Member && l->a->bit_width)
                            lv_op = true;
                        if (((e->kind == ExprKind::Deref || e->kind == ExprKind::Var) && e->is_lvalue() && !e->xvalue
                             && t->kind != TypeKind::Ref) || (folded && t->kind != TypeKind::Ref)
                            || (e->kind == ExprKind::FuncRef && t->kind == TypeKind::Func)
                            || ((lv_op || e->kind == ExprKind::Str || (e->kind == ExprKind::Cond && !is_rvalue(e)))
                                && t->kind != TypeKind::Ref)
                            || (named && e->kind == ExprKind::Member && lvalue_like(e) && !e->xvalue && t->kind != TypeKind::Ref))
                            t = Types::ref(Types::qual(t, ecv));
                        else if (e->xvalue && t->kind != TypeKind::Ref) {
                            t = ref(Types::qual(t, ecv));
                            t->rref = true;
                        }
                        return type_constraint({t, 0});
                    }
                    return true;
                }
                Expr* e = expression();
                return pos_ == end && !overload_set_value(e);
            });
        pos_ = end + 1;
    }
    req_plain_ = sv_plain;
    in_requires_ = sv_req;
    fn_ = sv_fn;
    lambdas_ = std::move(sv_lambdas);
    pop_scope();
    return int_lit(ok, bool_type, loc);
}

bool Parser::overload_set_value(const Expr* e) const {
    auto library_c = [](const Func* f) { return f->runtime && f->c_runtime; };
    auto with_others = [&](const Func* f) {
        if (library_c(f)) return f->next_overload != nullptr;
        for (const Func* o = f->next_overload; o; o = o->next_overload)
            if (!library_c(o)) return true;
        return false;
    };
#if FTLC_CUDA
    if (mfp_overloads_.contains(e)) return true;
    if (e->kind != ExprKind::FuncRef) return false;
    return mixed_refs_.contains(e)
        || (names_several(e) && (overload_refs_.contains(e) || with_others(e->fn)) && !template_refs_.contains(e->fn));
#else
    return mfp_overloads_.contains(e)
        || (e->kind == ExprKind::FuncRef
            && (overload_refs_.contains(e) || mixed_refs_.contains(e)
                || (with_others(e->fn) && !template_refs_.contains(e->fn))));
#endif
}

bool Parser::program_overload_set(const Expr* e) const {
    if (!overload_set_value(e)) return false;
    if (e->kind != ExprKind::FuncRef) return true;
    for (const Func* f = e->fn; f; f = f->next_overload)
        if (!f->runtime) return true;
    return false;
}

#if FTLC_CUDA
usize Parser::short_alias(const Entry* e, TemplateDef** out, usize limit) {
#else
usize Parser::short_alias(u32 sym, TemplateDef** out, usize limit) {
    const Entry* e = lookup(sym);
#endif
    auto* a = e && e->kind == EntryKind::Template && e->depth == 0 ? static_cast<TemplateDef*>(e->p) : nullptr;
    if (!a || !a->is_alias || any_of(a->params, &TParamDef::is_pack)) return 0;
    int d = 0;
    for (usize n = a->pos; n < a->pos + limit && toks_[n].kind != Tok::Eof; d += nesting(toks_[n++].kind))
        if (d == 0 && toks_[n].kind == Tok::Semi) return *out = a, n;
    return 0;
}

usize Parser::alias_type_tokens(const TemplateDef* td, usize j, Vec<usize>& out) {
    TemplateDef* a = nullptr;
#if FTLC_CUDA
    usize end = tparam_index(td, toks_[j].sym) == SIZE_MAX ? short_alias(lookup(toks_[j].sym), &a) : 0;
#else
    usize end = tparam_index(td, toks_[j].sym) == SIZE_MAX ? short_alias(toks_[j].sym, &a) : 0;
#endif
    Vec<Pair<usize, usize>> args;
    usize q = j + 2, s = q;
    for (int d = 0; end && toks_[q].kind != Tok::Eof && toks_[q].kind != Tok::Shr; ++q) {
        Tok x = toks_[q].kind;
        if (d == 0 && (x == Tok::Comma || x == Tok::Gt)) args.push_back({s, q}), s = q + 1;
        if (d == 0 && x == Tok::Gt) break;
        d += nesting(x) + angle_nesting(x);
    }
    if (!end || toks_[q].kind != Tok::Gt || args.size() != a->params.size()
        || any_of(args, [](const Pair<usize, usize>& r) { return r.second != r.first + 1; }))
        return 0;
    for (usize b = a->pos; b < end; ++b) {
        usize p = toks_[b].kind == Tok::Ident ? tparam_index(a, toks_[b].sym) : SIZE_MAX;
        if (p == SIZE_MAX && toks_[b].kind == Tok::Ident && tparam_index(td, toks_[b].sym) != SIZE_MAX) return 0;
        out.push_back(p == SIZE_MAX ? b : args[p].first);
    }
    return q + 1;
}

String Parser::norm_text(usize from, usize to, const Vec<u32>& names, const Vec<String>* map) {
    String k;
    for (usize i = from; i < to; ++i) {
#if FTLC_CUDA
        Tok prev = i > from ? toks_[i - 1].kind : Tok::Eof;
        const Entry* member = nullptr;
        if (usize q = i + (toks_[i].kind == Tok::ColonColon);
            toks_[q].kind == Tok::Ident && toks_[q + 1].kind == Tok::ColonColon && prev != Tok::ColonColon) {
            usize end;
            int ns = qual_chain(i - pos_, &end);
            end += pos_;
            if (ns > 0 && end < to && toks_[end].kind == Tok::Ident)
                member = lookup_in(static_cast<u32>(ns), toks_[end].sym);
            if (member && !member->rt && member->kind == EntryKind::Template) i = end, prev = Tok::Eof;
            else member = nullptr;
        }
#endif
        const Token& t = toks_[i];
        if (t.kind == Tok::Ident && t.sym == S_std && i + 1 < to && toks_[i + 1].kind == Tok::ColonColon) {
            ++i;
            continue;
        }
#if !FTLC_CUDA
        Tok prev = i > from ? toks_[i - 1].kind : Tok::Eof;
#endif
        if ((t.kind == Tok::ColonColon && prev != Tok::Ident && prev != Tok::Gt) || t.kind == Tok::KwTypename) continue;
        if (t.kind == Tok::Ident) {
            usize j = 0;
#if !FTLC_CUDA
            while (j < names.size() && names[j] != t.sym) ++j;
#endif
#if FTLC_CUDA
            while (j < names.size() && (member || names[j] != t.sym)) ++j;
            const bool free = j == names.size() && prev != Tok::ColonColon && prev != Tok::Dot && prev != Tok::Arrow;
            const Entry* e = member ? member : free ? lookup(t.sym) : nullptr;
#endif
            TemplateDef* a = nullptr;
            u32 asym = t.sym;
            usize at = i, limit = 12;
            if (t.sym == S_ranges && i + 3 < to && toks_[i + 1].kind == Tok::ColonColon && toks_[i + 2].kind == Tok::Ident
                && toks_[i + 3].kind == Tok::Lt)
                if (i64 m = interner().find("__ranges_" + String(interner().name(toks_[i + 2].sym))); m >= 0)
                    asym = u32(m), at = i + 2, limit = 32;
            usize end = j == names.size() && at + 1 < to && toks_[at + 1].kind == Tok::Lt && norm_alias_depth_ < 8
                            && (prev != Tok::ColonColon || (i >= from + 2 && toks_[i - 2].sym == S_std))
#if FTLC_CUDA
                            ? short_alias(e && asym == t.sym ? e : lookup(asym), &a, limit)
#else
                            ? short_alias(asym, &a, limit)
#endif
                            : 0;
            if (Vec<String> args; end) {
                usize m = norm_args(at + 1, to, names, map, args);
                norm_defaults(a, args);
                for (String& x : args)
                    if (std::ranges::count(x, ' ') > 1)
                        x = "k" + std::to_string(int(Tok::LParen)) + " " + x + "k" + std::to_string(int(Tok::RParen)) + " ";
                if (m < to && args.size() == a->params.size()) {
                    Vec<u32> anames;
                    for (const TParamDef& p : a->params) anames.push_back(p.sym);
                    usize sv_gt = exchange(norm_gt_at_, SIZE_MAX);
                    ++norm_alias_depth_;
#if FTLC_CUDA
                    Override in_ns(cur_ns_, a->ns);
#endif
                    k += norm_text(a->pos, end, anames, &args);
                    --norm_alias_depth_;
                    norm_gt_at_ = sv_gt;
                    i = m;
                    continue;
                }
            }
            if (j < names.size() && map) {
                k += (*map)[j];
                continue;
            }
            k += j < names.size() ? "$" + std::to_string(j) : "i" + std::to_string(t.sym);
#if FTLC_CUDA
            if (e && !e->rt && e->kind == EntryKind::Template && e->depth == 0)
                if (const auto* td = static_cast<const TemplateDef*>(e->p); td->is_class || td->is_var || td->is_alias)
                    k += "@" + std::to_string(ns_effective(td->ns));
#endif
        } else {
            Tok kind = t.kind == Tok::Shr ? Tok::Gt : t.kind;
            if (t.kind == Tok::Shr && i != norm_gt_at_) k += "k" + std::to_string(int(Tok::Gt)) + " ";
            k += 'k';
            k += std::to_string(int(kind));
            if (t.kind == Tok::StrLit)
                k += ":" + std::to_string(t.suffix) + ":" + (*prog_.strings)[t.str];
            else if (t.kind == Tok::IntLit || t.kind == Tok::FloatLit || t.kind == Tok::CharLit)
                k += ':' + std::to_string(t.ival);
        }
        k += ' ';
    }
    return k;
}

static bool norm_concept_args(const TemplateDef* ctd, Vec<String>& args) {
    usize n = ctd ? ctd->params.size() : 0;
    bool pack = n && ctd->params.back().is_pack;
    if (!n || !(pack ? args.size() + 1 >= n : args.size() == n)
        || std::any_of(ctd->params.begin(), ctd->params.end() - 1, [](const TParamDef& p) { return p.is_pack; }))
        return false;
    if (!pack) return true;
    String ell = "k" + std::to_string(int(Tok::Ellipsis)) + " ";
    args.resize(max(args.size(), n));
    for (usize i = n; i < args.size(); ++i) args[n - 1] += "k" + std::to_string(int(Tok::Comma)) + " " + args[i];
    if (args.size() == n && args.back().ends_with(ell)) args.back().resize(args.back().size() - ell.size());
    args.resize(n);
    return true;
}

i32 Parser::norm_constraint(usize from, usize to, const Vec<u32>& names, const Vec<String>* map, NormForm& nf, int depth) {
    if (!nf.ok || from >= to || nf.nodes.size() > 2048) return nf.ok = false, -1;
    for (Tok op : {Tok::PipePipe, Tok::AmpAmp}) {
        Vec<Pair<usize, usize>> parts;
        int d = 0;
        usize s = from;
        for (usize k = from; k <= to; ++k) {
            Tok t = k < to ? toks_[k].kind : Tok::Eof;
            d += nesting(t);
            if (k < to && !(d == 0 && t == op)) continue;
            parts.push_back({s, k});
            s = k + 1;
        }
        if (parts.size() < 2) continue;
        i32 r = -1;
        for (auto [b, e] : parts) {
            i32 x = norm_constraint(b, e, names, map, nf, depth);
            if (!nf.ok) return -1;
            if (r >= 0) nf.nodes.push_back({u8(op == Tok::AmpAmp ? 1 : 2), 0, r, x}), x = i32(nf.nodes.size() - 1);
            r = x;
        }
        return r;
    }
    if (toks_[from].kind == Tok::LParen && toks_[to - 1].kind == Tok::RParen) {
        usize m = min(closer(from), to);
        auto fold_op = [&](usize j) { return toks_[j].kind == Tok::AmpAmp || toks_[j].kind == Tok::PipePipe; };
        bool fold = toks_[from + 1].kind == Tok::Ellipsis || toks_[to - 2].kind == Tok::Ellipsis;
        for (usize j = from + 2; j + 2 < to && !fold; ++j)
            fold = toks_[j].kind == Tok::Ellipsis && fold_op(j - 1) && fold_op(j + 1);
        if (m == to - 1 && !fold) return norm_constraint(from + 1, to - 1, names, map, nf, depth);
    }
    usize q = from + (toks_[from].kind == Tok::ColonColon);
    while (q + 1 < to && toks_[q].kind == Tok::Ident && toks_[q + 1].kind == Tok::ColonColon) q += 2;
    if (ConceptDef* c = toks_[q].kind == Tok::Ident && q + 1 < to && toks_[q + 1].kind == Tok::Lt && depth < 256
                            ? constraint_concept_at(from, q)
                            : nullptr) {
        Vec<String> args;
        usize m = norm_args(q + 1, to, names, map, args);
        const TemplateDef* ctd = c->td;
        if (ctd) norm_defaults(ctd, args);
        bool pack_ok = norm_concept_args(ctd, args);
        if (m == to - 1 && pack_ok) {
            String key = std::to_string(c->expr_pos);
            for (const String& a : args) key += '|', key += a;
            i32 at = i32(nf.nodes.size());
            if (auto it = norm_memo_.find(key); it != norm_memo_.end()) {
                for (NormNode x : it->second) nf.nodes.push_back(x.kind ? NormNode{x.kind, 0, x.a + at, x.b + at} : x);
                if (nf.nodes.size() > 2048) nf.ok = false;
                return nf.ok ? i32(nf.nodes.size() - 1) : -1;
            }
            Vec<u32> cnames;
            for (const TParamDef& p : ctd->params) cnames.push_back(p.sym);
            SavedState st = enter_template(c->ns);
            i32 r = norm_constraint(c->expr_pos, c->expr_end, cnames, &args, nf, depth + 1);
            pop_scope();
            restore(st);
            if (nf.ok && r + 1 == i32(nf.nodes.size())) {
                Vec<NormNode> sub(nf.nodes.begin() + at, nf.nodes.end());
                for (NormNode& x : sub)
                    if (x.kind) x.a -= at, x.b -= at;
                norm_memo_.try_emplace(std::move(key), std::move(sub));
            }
            return r;
        }
    }
    String key = std::to_string(from);
    if (map)
        for (usize j = 0; j < map->size(); ++j) {
            bool named = j >= names.size();
            for (usize k = from; k < to && !named; ++k) named = toks_[k].kind == Tok::Ident && toks_[k].sym == names[j];
            key += '|';
            if (named) key += (*map)[j];
        }
    nf.nodes.push_back({0, norm_atoms_.try_emplace(key, u32(norm_atoms_.size())).first->second, -1, -1});
    return i32(nf.nodes.size() - 1);
}

usize Parser::norm_args(usize lt, usize to, const Vec<u32>& names, const Vec<String>* map, Vec<String>& args) {
    int ad = 0, pd = 0;
    usize m = lt, s = lt + 1;
    for (; m < to; ++m) {
        Tok x = toks_[m].kind;
        pd += nesting(x);
        int an = m == norm_gt_at_ ? -1 : angle_nesting(x);
        ad += an;
        if (((ad == 1 && pd == 0 && x == Tok::Comma) || ad <= 0) && m > s) {
            bool half = an == -2 && ad == 0;
            usize sv_gt = half ? exchange(norm_gt_at_, m) : norm_gt_at_;
            args.push_back(norm_arg(s, m + half, names, map));
            norm_gt_at_ = sv_gt;
        }
        if ((ad == 1 && pd == 0 && x == Tok::Comma) || ad <= 0) s = m + 1;
        if (ad <= 0) break;
    }
    return ad == 0 ? m : to;
}

String Parser::norm_arg(usize from, usize to, const Vec<u32>& names, const Vec<String>* map) {
    if (to == from + 1 && toks_[from].kind == Tok::IntLit) return "v" + std::to_string(toks_[from].ival) + " ";
    for (usize k = from; k < to; ++k) {
        const Token& t = toks_[k];
        if (t.kind == Tok::LBrace || t.kind == Tok::LBrack) return norm_text(from, to, names, map);
        if (t.kind == Tok::Ident && t.sym == S_std && toks_[k + 1].kind == Tok::ColonColon) continue;
#if FTLC_CUDA
        if (k > from + 1 && toks_[k - 1].kind == Tok::ColonColon) continue;
#endif
        const Entry* e = t.kind == Tok::Ident ? lookup(t.sym) : nullptr;
        if (t.kind == Tok::Ident && (contains(names, t.sym) || !e || e->depth || e->member))
            return norm_text(from, to, names, map);
    }
    String out;
    SavedState st = save();
    Token sv_gt = gt_tok_;
    usize sv_at = norm_gt_at_;
    int sv_depth = norm_alias_depth_;
    auto at_end = [&] {
        return pos_ == to || (to - 1 == norm_gt_at_ && pos_ == to - 1 && split_pos_ == pos_);
    };
    bool ok = softly([&] {
        pos_ = from;
        split_pos_ = SIZE_MAX;
        if (is_type_start(0)) {
            decl_types_lazy_ = in_type_arg_ = true;
            Type* t = type_name();
            return at_end() && (out = "t" + type_key(t) + " ", true);
        }
        no_gt_ = true;
        if (!fn_) fn_ = global_init_func();
        i64 v;
        Expr* e = conditional();
        return at_end() && constant_int(e, &v) && (out = "v" + std::to_string(v) + " ", true);
    });
    restore(st);
    gt_tok_ = sv_gt, norm_gt_at_ = sv_at, norm_alias_depth_ = sv_depth;
    return ok ? out : norm_text(from, to, names, map);
}

void Parser::norm_defaults(const TemplateDef* ctd, Vec<String>& args) {
    Vec<u32> cnames;
    for (usize i = 0; i < args.size() && i < ctd->params.size(); ++i) cnames.push_back(ctd->params[i].sym);
    while (args.size() < ctd->params.size() && ctd->params[args.size()].dflt_pos) {
        usize b = ctd->params[args.size()].dflt_pos, e = b;
        for (int d = 0; toks_[e].kind != Tok::Eof && !(d == 0 && toks_[e].kind == Tok::Comma); ++e)
            if ((d += nesting(toks_[e].kind) + angle_nesting(toks_[e].kind)) < 0) break;
        args.push_back(norm_arg(b, e, cnames, &args));
        cnames.push_back(ctd->params[args.size() - 1].sym);
    }
}

ConceptDef* Parser::constraint_concept_at(usize start, usize k) {
#if FTLC_CUDA
    const bool of_std = k >= start + 4 && toks_[k - 4].sym == S_std;
    if (k >= start + 2 && !of_std && toks_[k - 2].kind == Tok::Ident)
        if (const Entry* own = lookup_in(qualifier_ns(k - 2, cur_ns_), toks_[k - 2].sym);
            own && !own->rt && own->kind == EntryKind::Namespace
            && !std::ranges::contains(std_ranges_ns_, static_cast<u32>(own->value)))
            return concept_named(toks_[k].sym, k);
#endif
    auto alias = k >= start + 2 ? range_aliases_.find(toks_[k - 2].sym) : range_aliases_.end();
    if (k >= start + 2 && toks_[k - 2].kind == Tok::Ident
        && (alias != range_aliases_.end() ? alias->second == "__ranges_" : toks_[k - 2].sym == S_ranges))
        if (u32 m = interner().intern("__ranges_" + String(interner().name(toks_[k].sym))); is_concept_sym(m))
            return concept_defs_[m];
    return concept_named(toks_[k].sym, k);
}

const Parser::NormForm& Parser::norm_form(TemplateDef* td) {
    if (auto it = norm_forms_.find(td); it != norm_forms_.end()) return it->second;
    NormForm nf;
    SavedState st = enter_template(td->ns);
    Vec<u32> names;
    for (const TParamDef& p : td->params) names.push_back(p.sym);
    i32 r = -1;
    auto add = [&](i32 x) {
        if (!nf.ok) return;
        if (r >= 0) nf.nodes.push_back({1, 0, r, x}), x = i32(nf.nodes.size() - 1);
        r = x;
    };
    for (usize at : {td->head_req_pos, td->trailing_req_pos}) {
        if (!at) continue;
        usize end = requires_clause_end(at);
        add(norm_constraint(at, end, names, nullptr, nf, 0));
    }
    for (usize i = 0; i < td->params.size() && nf.ok; ++i) {
        const TParamDef& p = td->params[i];
        if (!p.constraint_pos) continue;
        usize k = past_qualifier_ids(p.constraint_pos);
        ConceptDef* c = toks_[k].kind == Tok::Ident ? constraint_concept_at(p.constraint_pos, k) : nullptr;
        Vec<String> args{"$" + std::to_string(i) + " "};
        if (toks_[k + 1].kind == Tok::Lt) norm_args(k + 1, toks_.size(), names, nullptr, args);
        const TemplateDef* ctd = c ? c->td : nullptr;
        if (ctd) norm_defaults(ctd, args);
        if (!p.is_pack && norm_concept_args(ctd, args)) {
            Vec<u32> cnames;
            for (const TParamDef& cp : ctd->params) cnames.push_back(cp.sym);
#if FTLC_CUDA
            SavedState at = enter_template(c->ns);
            i32 x = norm_constraint(c->expr_pos, c->expr_end, cnames, &args, nf, 1);
            pop_scope();
            restore(at);
            add(x);
#else
            add(norm_constraint(c->expr_pos, c->expr_end, cnames, &args, nf, 1));
#endif
        } else {
            String key = "tc" + std::to_string(toks_[k].sym) + (p.is_pack ? "..." : "");
            for (const String& a : args) key += '|', key += a;
            nf.nodes.push_back({0, norm_atoms_.try_emplace(key, u32(norm_atoms_.size())).first->second, -1, -1});
            add(i32(nf.nodes.size() - 1));
        }
    }
    if (r >= 0 && r + 1 != i32(nf.nodes.size())) nf.ok = false;
    pop_scope();
    restore(st);
    return norm_forms_[td] = std::move(nf);
}

bool Parser::norm_clauses(const NormForm& nf, i32 n, Vec<Vec<u32>>& out) {
    const NormNode& x = nf.nodes[n];
    out.clear();
    if (x.kind == 0) return out.push_back({x.atom}), true;
    Vec<Vec<u32>> l, r;
    if (!norm_clauses(nf, x.a, l) || !norm_clauses(nf, x.b, r)) return false;
    if (x.kind == 1) {
        out = std::move(l);
        for (auto& c : r) out.push_back(std::move(c));
    } else {
        if (l.size() * r.size() > 256) return false;
        for (const auto& a : l)
            for (const auto& b : r) {
                Vec<u32> u = a;
                for (u32 t : b)
                    if (!contains(u, t)) u.push_back(t);
                out.push_back(std::move(u));
            }
    }
    return out.size() <= 256;
}

bool Parser::norm_implies(const NormForm& nf, i32 n, const Vec<u32>& clause) {
    const NormNode& x = nf.nodes[n];
    if (x.kind == 0) return contains(clause, x.atom);
    if (x.kind == 1) return norm_implies(nf, x.a, clause) || norm_implies(nf, x.b, clause);
    return norm_implies(nf, x.a, clause) && norm_implies(nf, x.b, clause);
}

bool Parser::norm_subsumes(const NormForm& p, const Vec<u32>& pa, const NormForm& q, i32 n, bool* ok) {
    const NormNode& x = q.nodes[n];
    if (!pa.empty() && x.kind == 0) return std::ranges::binary_search(pa, x.atom);
    if (!pa.empty() && x.kind == 2) return norm_subsumes(p, pa, q, x.a, ok) || norm_subsumes(p, pa, q, x.b, ok);
    if (x.kind == 1) return norm_subsumes(p, pa, q, x.a, ok) && norm_subsumes(p, pa, q, x.b, ok);
    if (norm_has(p, i32(p.nodes.size() - 1), q, n)) return true;
    Vec<Vec<u32>> cq;
    if (!norm_clauses(q, n, cq)) return *ok = false;
    for (const auto& c : cq)
        if (!norm_implies(p, i32(p.nodes.size() - 1), c)) return false;
    return true;
}

bool Parser::norm_has(const NormForm& p, i32 m, const NormForm& q, i32 n) {
    auto same = [&](auto& self, i32 i, i32 j) -> bool {
        const NormNode &a = p.nodes[i], &b = q.nodes[j];
        return a.kind == b.kind && (a.kind == 0 ? a.atom == b.atom : self(self, a.a, b.a) && self(self, a.b, b.b));
    };
    const NormNode& a = p.nodes[m];
    return same(same, m, n) || (a.kind == 1 && (norm_has(p, a.a, q, n) || norm_has(p, a.b, q, n)));
}

int Parser::subsumption_order(TemplateDef* a, TemplateDef* b, bool* equivalent) {
    const NormForm& na = norm_form(a);
    return subsumption_order(na, norm_form(b), equivalent);
}

int Parser::subsumption_order(const NormForm& na, const NormForm& nb, bool* equivalent) {
    if (!na.ok || !nb.ok) return 2;
    auto subsumes = [&](const NormForm& p, const NormForm& q, bool* ok) {
        if (q.nodes.empty() || p.nodes.empty()) return q.nodes.empty();
        Vec<u32> pa;
        if (none_of(p.nodes, [](const NormNode& x) { return x.kind == 2; })) {
            for (const NormNode& x : p.nodes)
                if (x.kind == 0) pa.push_back(x.atom);
            sort(pa);
        }
        return norm_subsumes(p, pa, q, i32(q.nodes.size() - 1), ok);
    };
    bool ok = true;
    bool ab = subsumes(na, nb, &ok), ba = subsumes(nb, na, &ok);
    if (!ok) return 2;
    auto same = [](const NormNode& x, const NormNode& y) {
        return x.kind == y.kind && x.atom == y.atom && x.a == y.a && x.b == y.b;
    };
    if (equivalent) *equivalent = ab && ba && equal(na.nodes, nb.nodes, same);
    return ab == ba ? 0 : ab ? 1 : -1;
}

TemplateDef* Parser::constraints_tmpl(Func* f) {
    if (f->inst_of || !f->cls || !f->cls->is_struct() || f->method != S_operator_call) return f->inst_of;
    auto g = generic_lambdas_.find(f->cls->sd);
    return g != generic_lambdas_.end() ? g->second->cons : nullptr;
}

int Parser::constraint_cmp(Func* f, Func* g, bool* unordered) {
    if (unordered) *unordered = false;
    if (f->req_unsat != g->req_unsat) return f->req_unsat ? -1 : 1;
    TemplateDef *ft = constraints_tmpl(f), *gt = constraints_tmpl(g);
    if (ft == gt ? ft || (!f->req_pos && !g->req_pos) : !ft != !gt || (!ft->constraints() && !gt->constraints()))
        return 0;
    auto member = [](const Func* h) { return h->cls && !h->is_static && !h->xobj; };
    auto nonmember = [](const Func* h) { return (!h->cls || h->is_static) && !h->xobj; };
    int mf = member(f) && nonmember(g) ? 1 : member(g) && nonmember(f) ? -1 : 0;
    bool objs = !mf && (f->xobj != g->xobj || f->is_static != g->is_static);
    usize fs = f->hidden - (mf > 0), gs = g->hidden - (mf < 0);
    usize n = f->ty->params.size() - fs;
    bool same = objs || n == g->ty->params.size() - gs;
    auto obj_param = [&](Func* h) {
        return Types::ref(Types::qual(h->cls, u8((h->const_method ? Type::cv_const : 0) | (h->vol_method ? Type::cv_volatile : 0))));
    };
    for (usize i = 0; !objs && same && i < n; ++i)
        same = same_type(i == 0 && mf > 0 ? obj_param(f) : f->ty->params[fs + i], i == 0 && mf < 0 ? obj_param(g) : g->ty->params[gs + i]);
    const Type *pf = ft ? ft->pattern : nullptr, *pg = gt ? gt->pattern : nullptr;
    if (same && !objs && pf && pg && pf->kind == TypeKind::Func && pg->kind == TypeKind::Func) {
        usize pfs = mf < 0 ? 1 : 0, pgs = mf > 0 ? 1 : 0;
        same = ft->params.size() == gt->params.size() && pf->params.size() - pfs == pg->params.size() - pgs;
        auto opaque = [&](Type* t) {
            while (t && (t->kind == TypeKind::Ref || t->kind == TypeKind::Ptr || t->kind == TypeKind::Array))
                t = t->base;
            return t && t->kind != TypeKind::TParam && is_dependent(t);
        };
        for (usize i = 0; same && i + pfs < pf->params.size(); ++i) {
            Type *x = pf->params[i + pfs], *y = pg->params[i + pgs];
            same = opaque(x) || opaque(y) || Deduction::same(x, y);
        }
        auto type_end = [&](usize j, const TParamDef& p) {
            Tok t = toks_[j].kind;
            return t == Tok::Assign || t == Tok::Comma || t == Tok::Gt || t == Tok::Ellipsis || t == Tok::Eof
                || (t == Tok::Ident && toks_[j].sym == p.sym);
        };
        for (usize i = 0; same && i < ft->params.size(); ++i) {
            const TParamDef &a = ft->params[i], &b = gt->params[i];
            same = a.is_type == b.is_type && a.is_template == b.is_template && a.is_pack == b.is_pack;
            for (usize j = a.type_pos, k = b.type_pos; same && !a.is_type && !a.is_template && j && k; ++j, ++k) {
                bool ex = type_end(j, a), ey = type_end(k, b);
                if (ex || ey) {
                    same = ex && ey;
                    break;
                }
                same = toks_[j].kind == toks_[k].kind && (toks_[j].kind != Tok::Ident || toks_[j].sym == toks_[k].sym);
            }
        }
    }
    if (!same) {
        if (unordered) *unordered = true;
        return 0;
    }
    bool equivalent = false;
    auto clause = [&](Func* h) {
        NormForm nf;
        if (h->req_pos) norm_constraint(h->req_pos, requires_clause_end(h->req_pos), {}, nullptr, nf, 0);
        return nf;
    };
    int o = ft ? subsumption_order(ft, gt, &equivalent) : subsumption_order(clause(f), clause(g), &equivalent);
    if (unordered) *unordered = (o == 0 && !equivalent) || o == 2;
    return o == 2 ? 0 : o;
}

bool Parser::check_constraints(TemplateDef* td, const Vec<TArg>& args) {
    return check_constraints_impl(td, args, nullptr);
}

bool Parser::incomplete_class_in(const Type* t, int depth) {
    while (t && (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref || t->kind == TypeKind::Array)) t = t->base;
    if (!t || !t->is_struct() || !t->sd) return false;
    if (!t->sd->complete && !t->sd->lazy) return true;
    if (depth > 0 && t->sd->tmpl)
        for (const auto& [sym, a] : t->sd->bindings)
            if (incomplete_class_in(a.ty, depth - 1)) return true;
    return false;
}

bool Parser::sat_memo_key(const Vec<TArg>& args, String& key) {
    for (const TArg& a : args)
        if (a.ty && (is_dependent(a.ty) || incomplete_class_in(a.ty, 2))) return false;
    StringView kv = targ_key_view(args);
    key.reserve(kv.size() + 1 + sizeof(u64) * (4 + block_usings_.size() + lib_usings_.size()));
    key = kv;
    bool cls = has_bases(cur_class_) || has_bases(body_class_);
    u64 ctx[4] = {cls ? reinterpret_cast<uptr>(cur_class_) : 0, cls ? reinterpret_cast<uptr>(body_class_) : 0,
                  u64(in_runtime()) | u64(decl_types_lazy_) << 1 | u64(in_pattern_) << 2 | u64(class_inst_depth_ != 0) << 3
                      | u64(fn_ && fn_->inst_depth) << 4 | u64(pos_ >= demand_from_) << 5,
                  user_using_pos_.size() | u64(block_usings_.size()) << 20 | u64(lib_usings_.size()) << 40};
    key += '#';
    key.append(reinterpret_cast<const char*>(ctx), sizeof ctx);
    for (auto& [d, u] : block_usings_) key.append(reinterpret_cast<const char*>(&u), sizeof u);
    for (auto& [d, u] : lib_usings_) key.append(reinterpret_cast<const char*>(&u), sizeof u);
    return true;
}

bool Parser::check_constraints_impl(TemplateDef* td, const Vec<TArg>& args, DeduceWhy* why) {
    auto replay = [&](const TemplateDef::SatMemo& m) {
        if (m.ok || !why) return;
        why->kind = static_cast<DeduceWhy::Kind>(m.why_kind), why->pos = m.why_pos;
        if (m.why_kind == DeduceWhy::Constraint) why->param = m.why_param, why->a = m.why_a;
    };
    Override pattern(in_pattern_, in_pattern_ && any_dependent(args));
    String key;
    bool keep = sat_memo_key(args, key);
    if (keep)
        if (auto it = td->sat_memo.find(key); it != td->sat_memo.end()) {
            TemplateDef::SatMemo m = it->second;
            if (verify_memos()) [[unlikely]] {
                DeduceWhy w;
                CeLast last = ce_last_;
                bool ok = check_constraints_uncached(td, args, &w);
                ce_last_ = last;
                if (ok != m.ok || (!ok && (w.kind != m.why_kind || w.pos != m.why_pos)))
                    fatal(peek().loc(), "internal: stale constraint satisfaction memo");
            }
            replay(m);
            return m.ok;
        }
    u32 access_before = access_asked_;
    int diags_before = diag_errors() + diag_warnings();
    Func* fn = fn_;
    usize locals_before = fn ? fn->locals.size() : 0;
    DeduceWhy w;
    bool ok = check_constraints_uncached(td, args, &w);
    TemplateDef::SatMemo m{ok, u8(w.kind), w.param, w.pos, w.a};
    if (keep && access_asked_ == access_before && diag_errors() + diag_warnings() == diags_before
        && fn == fn_ && (fn ? fn->locals.size() : 0) == locals_before)
        td->sat_memo.emplace(std::move(key), m);
    replay(m);
    return ok;
}

bool Parser::constraint_value(usize at, usize end) {
    ScopeConstTemps st(*this);
    auto value = [&](usize s, usize e, bool* clean) {
        if (toks_[s].kind == Tok::LParen && skip_group(toks_, s) == e) {
            bool logic = false, other = false;
            auto is_logic = [](Tok t) { return t == Tok::AmpAmp || t == Tok::PipePipe; };
            for (usize k = s + 1; k + 1 < e && !other; k = opens(toks_[k].kind) ? skip_group(toks_, k) : k + 1) {
                Tok t = toks_[k].kind;
                logic |= is_logic(t);
                other = t == Tok::Question
                    || (t == Tok::Ellipsis && (is_logic(toks_[k - 1].kind) || is_logic(toks_[k + 1].kind)));
            }
            if (logic && !other) return (*clean = true), constraint_value(s + 1, e - 1);
        }
        Tok after = toks_[end].kind;
        Override frozen(bracket_links_frozen, bracket_links_frozen || after == Tok::LParen);
        if (after == Tok::LParen) toks_[end].kind = Tok::Semi;
        bool r = softly([&] {
            pos_ = s;
            no_gt_ = false;
            split_pos_ = rename_pos_ = SIZE_MAX;
            Expr* x = binary_expr(e == end && s == at ? 0 : 3);
            *clean = pos_ == e;
            i64 v = 0;
            return (const_eval(x, &v) || (x->kind == ExprKind::Int && ((v = x->ival), true))) && v != 0;
        });
        toks_[end].kind = after;
        return r;
    };
    bool any = false, all = true, clean = true;
    for (usize s = at, j = at;; j = opens(toks_[j].kind) ? skip_group(toks_, j) : j + 1) {
        Tok t = j < end ? toks_[j].kind : Tok::Eof;
        if (t != Tok::AmpAmp && t != Tok::PipePipe && j < end) continue;
        if (!any && all) {
            all = value(s, min(j, end), &clean);
            if (!clean) break;
        }
        if (t != Tok::AmpAmp) any = any || all, all = true;
        if (j >= end) return any;
        s = j + 1;
    }
    bool clean2 = true;
    return value(at, end, &clean2);
}

bool Parser::check_constraints_uncached(TemplateDef* td, const Vec<TArg>& args, DeduceWhy* why) {
    auto in_template_scope = [&](auto&& body) {
        push_floor_scope();
        Type* sv_cls = cur_class_;
        Var* sv_this = this_var_;
        auto sv_ns = cur_ns_;
        cur_ns_ = td->ns;
        if (td->owner) enter_class_scope(td->owner);
        cur_class_ = td->owner;
        this_var_ = nullptr;
        bind_params(td->params, args);
        bool r = body();
        cur_ns_ = sv_ns;
        cur_class_ = sv_cls;
        this_var_ = sv_this;
        pop_scope();
        return r;
    };
    auto declare_params = [&] {
        Vec<Var*> fps;
        Type* fty = reparse_params(td, fps);
        for (Var* p : fps)
            if (p->name) declare(p->name, EntryKind::Var, p, 0, {});
        declare_packs(packs_of(fty));
    };
    for (usize i = 0; i < td->params.size() && i < args.size(); ++i) {
        if (!td->params[i].constraint_pos) continue;
        usize at = td->params[i].constraint_pos;
        bool ok = softly([&] {
            return in_template_scope([&] {
                bool abbreviated = !td->is_class && at > td->pos;
                usize e = at;
                while (abbreviated && toks_[e].kind != Tok::KwAuto && toks_[e].kind != Tok::Eof) ++e;
                if (abbreviated && names_param(td, at, e)) declare_params();
                pos_ = at;
                const TArg& a = args[i];
                Type* vt = value_arg_type(a) ? value_arg_type(a) : int_type;
                return type_constraint(td->params[i].is_type || a.ty ? a : TArg{vt, 0});
            });
        });
        if (!ok) {
            if (why) why->kind = DeduceWhy::Constraint, why->param = i, why->pos = at, why->a = args[i].ty;
            return false;
        }
    }
    for (usize rp : {td->head_req_pos, td->trailing_req_pos}) {
        if (!rp) continue;
        bool ok = softly([&] {
            return in_template_scope([&] {
                usize end = requires_clause_end(rp);
                if (rp == td->trailing_req_pos && !td->is_class) {
                    bool np = trailing_names_param(td);
                    if (np) declare_params();
                    if (td->owner && td->owner->is_struct() && !td->is_static && !td->xobj
                        && (np || std::any_of(toks_.begin() + rp, toks_.begin() + end,
                                              [](const Token& t) { return t.kind == Tok::Ident && t.sym == S_this; }))) {
                        Vec<Var*> fps;
                        if (!np) reparse_params(td, fps);
                        declare_this(td->owner, (last_const_qual_ ? Type::cv_const : 0) | (last_vol_qual_ ? Type::cv_volatile : 0));
                    }
                }
                return constraint_value(rp, end);
            });
        });
        if (!ok) {
            if (why) why->kind = DeduceWhy::Requires, why->pos = rp;
            return false;
        }
    }
    return true;
}

u32 Parser::qualifier_ns(usize k, u32 ns) const {
    if (k < 2 || toks_[k - 1].kind != Tok::ColonColon || toks_[k - 2].kind != Tok::Ident) return ns;
    u32 sym = toks_[k - 2].sym;
    auto as_ns = [](const Entry* e) { return e && e->kind == EntryKind::Namespace; };
#if FTLC_CUDA
    if (k >= 4 && toks_[k - 3].kind == Tok::ColonColon && toks_[k - 4].kind == Tok::Ident
        && toks_[k - 4].sym != S_requires) {
#else
    if (k >= 4 && toks_[k - 3].kind == Tok::ColonColon && toks_[k - 4].kind == Tok::Ident) {
#endif
        const Entry* e = lookup_in(qualifier_ns(k - 2, ns), sym);
        return as_ns(e) ? u32(e->value) : ns;
    }
#if FTLC_CUDA
    const bool global = k >= 4 && toks_[k - 3].kind == Tok::ColonColon && toks_[k - 4].kind != Tok::Gt;
    for (u32 n = global ? 0 : ns;; n = nss_[n].parent) {
#else
    for (u32 n = ns;; n = nss_[n].parent) {
#endif
        if (const Entry* e = lookup_in(n, sym); as_ns(e)) return u32(e->value);
        if (!n) break;
    }
    const Entry* e = lookup(sym);
    return as_ns(e) ? u32(e->value) : ns;
}

#if FTLC_CUDA
bool Parser::template_of_class_at(usize k) const {
    if (k < 4 || toks_[k + 1].kind != Tok::Lt || toks_[k - 1].kind != Tok::ColonColon) return false;
    auto after_list = [&](usize q) { return toks_[q].kind == Tok::Gt || toks_[q].kind == Tok::Shr; };
    if (toks_[k - 2].kind != Tok::Ident) return after_list(k - 2);
    if (toks_[k - 3].kind == Tok::ColonColon && after_list(k - 4)) return true;
    const Entry* e = lookup(toks_[k - 2].sym);
    return e && e->kind == EntryKind::Type;
}

bool Parser::names_template_param(const TemplateDef* td, u32 sym) {
    if (any_of(td->params, [&](const TParamDef& p) { return p.is_template && p.sym == sym; })) return true;
    for (const Type* c = td->owner; c && c->is_struct(); c = c->sd->outer)
        if (any_of(c->sd->bindings, [&](const auto& b) { return b.first == sym; })) return true;
    return false;
}

const TemplateDef* Parser::member_template_of(const Type* owner, u32 sym) {
    for (const Type* c = owner; c && c->is_struct(); c = c->sd->outer)
        for (auto& [n, m] : c->sd->nested_templates)
            if (n == sym) return m;
    return nullptr;
}

#endif
const Type* Parser::qualifier_class(usize k, u32 ns, const Type* owner) const {
    if (k < 2 || toks_[k - 1].kind != Tok::ColonColon || toks_[k - 2].kind != Tok::Ident) return owner;
    u32 sym = toks_[k - 2].sym, n = qualifier_ns(k - 2, ns);
    const Entry* e = lookup_in(n, sym);
    while (!e && n) e = lookup_in(n = nss_[n].parent, sym);
    if (!e) e = lookup(sym);
    return e && e->kind == EntryKind::Type ? static_cast<const Type*>(e->p) : owner;
}

bool Parser::alias_may_fail(u32 sym, u32 ns, int depth, const Type* owner) {
    if (depth > 3) return false;
    const Entry* e = lookup(sym);
#if FTLC_CUDA
#endif
    if (!e || e->kind != EntryKind::Template) e = lookup_in(ns, sym);
#if FTLC_CUDA
    const bool found = e && e->kind == EntryKind::Template;
    const TemplateDef* a = found ? static_cast<const TemplateDef*>(e->p) : member_template_of(owner, sym);
#else
    const TemplateDef* a = e && e->kind == EntryKind::Template ? static_cast<const TemplateDef*>(e->p) : nullptr;
    for (const Type* c = owner; !a && c && c->is_struct(); c = c->sd->outer)
        for (auto& [n, m] : c->sd->nested_templates)
            if (n == sym) a = m;
#endif
    if (!a || !a->is_alias) return false;
    if (!a->may_fail) a->may_fail = alias_body_may_fail(a, sym, depth) ? 2 : 1;
    return a->may_fail == 2;
}

#if FTLC_CUDA
bool Parser::drops_param(const TemplateDef* a) const {
    if (!a->is_alias) return false;
    return any_of(a->params, [&](const TParamDef& p) {
        usize k = a->pos;
        while (toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof && !word_at(k, p.sym)) ++k;
        return toks_[k].kind != Tok::Ident;
    });
}

bool Parser::member_type_may_fail(const TemplateDef* a, usize at) {
    const u32 sym = toks_[at].sym;
    const Entry* e = lookup_in(qualifier_ns(at, a->ns), sym);
    const bool found = e && e->kind == EntryKind::Template;
    const TemplateDef* c = found ? static_cast<const TemplateDef*>(e->p) : member_template_of(a->owner, sym);
    if (!c) return true;
    if (!c->is_class || c->is_alias) return false;
    auto head_end = [&](usize k) {
        while (toks_[k].kind != Tok::Eof && toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi) ++k;
        return k;
    };
    auto names_enable_if = [&](usize k) {
        for (const usize end = head_end(k); k < end; ++k)
            if (toks_[k].kind == Tok::Ident)
                if (StringView n = interner().name(toks_[k].sym); n == "enable_if" || n == "enable_if_t") return true;
        return false;
    };
    if (names_enable_if(c->pos)) return true;
    if (usize args_end = angle_end(at + 1); args_end && toks_[args_end].kind == Tok::ColonColon
        && toks_[args_end + 1].kind == Tok::Ident) {
        usize k = head_end(c->pos);
        if (toks_[k].kind != Tok::LBrace) return true;
        bool has_member = false;
        for (int d = 0; toks_[k].kind != Tok::Eof && !has_member; ++k) {
            if ((d += nesting(toks_[k].kind)) == 0) break;
            has_member = word_at(k, toks_[args_end + 1].sym);
        }
        if (!has_member) return true;
    }
    if (any_of(c->partials, [&](const TemplateDef* ps) { return ps->body_pos && names_enable_if(ps->body_pos); }))
        return true;
    for (const auto& [key, t] : c->class_inst)
        if (t && t->is_struct() && t->sd->spec_of == c) return true;
    return false;
}

#endif
bool Parser::alias_body_may_fail(const TemplateDef* a, u32 sym, int depth) {
    auto dflt_may_fail = [&](const TParamDef& q) {
        if (!q.dflt_pos) return false;
        if (!simple_tokens(q.dflt_pos, true)) return true;
        int d = 0;
        for (usize k = q.dflt_pos; toks_[k].kind != Tok::Eof; ++k) {
            Tok t = toks_[k].kind;
            if (t == Tok::KwTypename) return true;
            if (t == Tok::Ident)
                if (StringView n = interner().name(toks_[k].sym); n == "enable_if" || n == "enable_if_t" || n == "void_t"
                    || (toks_[k + 1].kind == Tok::Lt && toks_[k].sym != sym
                        && alias_may_fail(toks_[k].sym, qualifier_ns(k, a->ns), depth + 1, qualifier_class(k, a->ns, a->owner))))
                    return true;
            if (d == 0 && (t == Tok::Comma || t == Tok::Gt || t == Tok::Shr)) return false;
            d += angle_nesting(t);
        }
        return false;
    };
    if (any_of(a->params, dflt_may_fail)) return true;
#if FTLC_CUDA
    for (usize i = 0; i < a->params.size(); ++i)
        if (a->params[i].type_pos && nttp_type_names_earlier_param(a, i)) return true;
#endif
    int d = 0;
    for (usize k = a->pos; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        d += nesting(t);
        if (d <= 0 && t == Tok::Semi) break;
        if (t == Tok::KwTypename && toks_[k + 1].kind == Tok::Ident && toks_[k + 2].kind == Tok::ColonColon
            && any_of(a->params, [&](const TParamDef& q) { return q.is_type && q.sym == toks_[k + 1].sym; }))
            return true;
        if (t == Tok::KwTypename && toks_[k + 1].kind == Tok::Ident) {
            usize j = past_qualifier_ids(k + 1);
#if FTLC_CUDA
#else
            if (toks_[j].kind == Tok::Ident && toks_[j + 1].kind == Tok::Lt)
                if (const Entry* ce = lookup_in(qualifier_ns(j, a->ns), toks_[j].sym); ce && ce->kind == EntryKind::Template) {
                    const TemplateDef* c = static_cast<const TemplateDef*>(ce->p);
                    if (c->is_class && !c->is_alias) {
                        auto names_enable_if = [&](usize q) {
                            for (; toks_[q].kind != Tok::Eof && toks_[q].kind != Tok::LBrace && toks_[q].kind != Tok::Semi; ++q)
                                if (toks_[q].kind == Tok::Ident
                                    && (interner().name(toks_[q].sym) == "enable_if"
                                        || interner().name(toks_[q].sym) == "enable_if_t"))
                                    return true;
                            return false;
                        };
                        if (names_enable_if(c->pos)) return true;
#endif
#if !FTLC_CUDA
                        if (usize e = angle_end(j + 1);
                            e && toks_[e].kind == Tok::ColonColon && toks_[e + 1].kind == Tok::Ident) {
                            usize q = c->pos;
                            while (toks_[q].kind != Tok::Eof && toks_[q].kind != Tok::LBrace
                                   && toks_[q].kind != Tok::Semi)
                                ++q;
                            if (toks_[q].kind != Tok::LBrace) return true;
                            bool has = false;
                            for (int bd = 0; toks_[q].kind != Tok::Eof && !has; ++q) {
                                if ((bd += nesting(toks_[q].kind)) == 0) break;
                                has = toks_[q].kind == Tok::Ident && toks_[q].sym == toks_[e + 1].sym;
                            }
                            if (!has) return true;
                        }
#endif
#if !FTLC_CUDA
                        for (const TemplateDef* ps : c->partials)
                            if (ps->body_pos && names_enable_if(ps->body_pos)) return true;
#endif
#if FTLC_CUDA
            if (toks_[j].kind == Tok::Ident && toks_[j + 1].kind == Tok::Lt && member_type_may_fail(a, j)) return true;
#else
                        for (const auto& [key, it] : c->class_inst)
                            if (it && it->is_struct() && it->sd->spec_of == c) return true;
                    }
                }
#endif
        }
        if (t == Tok::Ident) {
            StringView n = interner().name(toks_[k].sym);
            if (n == "enable_if" || n == "enable_if_t" || n == "void_t" || n == "decltype" || n == "__underlying_type") return true;
#if FTLC_CUDA
            if (template_of_class_at(k)) return true;
            if (toks_[k + 1].kind == Tok::Lt && names_template_param(a, toks_[k].sym)) return true;
#endif
            if (toks_[k + 1].kind == Tok::Lt && toks_[k].sym != sym && alias_may_fail(toks_[k].sym, qualifier_ns(k, a->ns), depth + 1, qualifier_class(k, a->ns, a->owner))) return true;
        }
    }
    return false;
}

bool Parser::signature_may_fail(TemplateDef* td, const Vec<TArg>* args) {
    auto abominable = [](const Type* t) { return t->kind == TypeKind::Func && (t->fn_const || t->fn_vol || t->mref); };
    auto result = [&] {
        if (td->probe == 1) return true;
        for (usize i = 0; td->probe_scalar && args && i < args->size() && i < 32; ++i)
            if (const Type* t = (*args)[i].ty; t && (td->probe_scalar >> i & 1)
                && !t->is_struct())
                return true;
        for (usize i = 0; td->probe_ref && args && i < args->size() && i < 32; ++i)
            if (const Type* t = (*args)[i].ty; t && (td->probe_ref >> i & 1) && (t->kind == TypeKind::Ref || abominable(t)))
                return true;
        for (usize i = 0; td->probe_void && args && i < args->size() && i < 32; ++i)
            if (const Type* t = (*args)[i].ty; t && (td->probe_void >> i & 1)
                && (t->kind == TypeKind::Void || abominable(t)
                    || (is_arg_pack(t) && any_of(t->params, [](const Type* e) {
                           return e && e->kind == TypeKind::Void;
                       }))))
                return true;
#if FTLC_CUDA
        for (usize i = 0; td->probe_ret && args && i < args->size() && i < 32; ++i)
            if (const Type* t = (*args)[i].ty;
                t && (td->probe_ret >> i & 1) && (t->kind == TypeKind::Array || t->kind == TypeKind::Func))
                return true;
#endif
        for (usize i = 0; td->probe_arr && args && i < args->size() && i < 16; ++i)
            if (const Type* t = (*args)[i].ty; t && (td->probe_arr >> i & 1)
                && (t->kind == TypeKind::Ref || t->kind == TypeKind::Void || t->kind == TypeKind::Func
                    || t->kind == TypeKind::Array))
                return true;
        for (usize i = 0; td->probe_bound && args && i < args->size() && i < 16; ++i)
            if ((td->probe_bound >> i & 1) && !(*args)[i].ty && !(*args)[i].vph && (*args)[i].value <= 0)
                return true;
        return false;
    };
    if (td->probe >= 0) return result();
    td->probe = 0;
    if (td->lambda_sig) return false;
    bool packs2 = count_if(td->params, [](const TParamDef& p) { return p.is_pack; }) > 1;
    for (const TParamDef& p : td->params) {
        if (!p.type_pos) continue;
        if (toks_[p.type_pos - 1].kind == Tok::KwTypename) {
            td->probe = 1;
            return true;
        }
        for (usize k = p.type_pos; toks_[k].kind == Tok::Ident || toks_[k].kind == Tok::ColonColon; ++k)
            if (toks_[k].kind == Tok::Ident
                && (interner().name(toks_[k].sym) == "enable_if_t" || interner().name(toks_[k].sym) == "enable_if"
                    || toks_[k].sym == S_decltype
                    || (toks_[k + 1].kind == Tok::Lt && alias_may_fail(toks_[k].sym, qualifier_ns(k, td->ns), 0, qualifier_class(k, td->ns, td->owner)))))
            {
                td->probe = 1;
                return true;
            }
    }
    int d = 0;
    for (usize k = td->pos; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::LParen) ++d;
        else if (t == Tok::RParen) --d;
        else if (d == 0 && (t == Tok::LBrace || t == Tok::Semi)) break;
        if (t == Tok::KwTypename) {
            td->probe = 1;
            break;
        }
        if (packs2 && t == Tok::Ellipsis && (toks_[k - 1].kind == Tok::Gt || toks_[k - 1].kind == Tok::RParen)) {
            td->probe = 1;
            break;
        }
        if (t == Tok::LBrack && toks_[k + 1].kind == Tok::Ident && toks_[k + 2].kind == Tok::RBrack)
            for (usize i = 0; i < td->params.size() && i < 16; ++i)
                if (td->params[i].sym == toks_[k + 1].sym && !td->params[i].is_type && !td->params[i].is_pack)
                    td->probe_bound |= u16(1u << i);
        if (t == Tok::LBrack && toks_[k + 1].kind != Tok::RBrack && toks_[k + 1].kind != Tok::LBrack
            && toks_[k + 2].kind != Tok::RBrack) {
            td->probe = 1;
            break;
        }
        if (t == Tok::Ident) {
            StringView n = interner().name(toks_[k].sym);
            if (n == "enable_if_t" || n == "enable_if" || n == "void_t" || n == "decltype" || n == "declval"
                || toks_[k].sym == S_new
                || (n == "type" && k > 0 && toks_[k - 1].kind == Tok::ColonColon)
                || (k > 1 && toks_[k - 1].kind == Tok::ColonColon
                    && (toks_[k - 2].kind == Tok::Gt || toks_[k - 2].kind == Tok::Shr))) {
                td->probe = 1;
                break;
            }
            i64 rg = -1;
            if (toks_[k + 1].kind == Tok::Lt && k > 1 && toks_[k - 1].kind == Tok::ColonColon && toks_[k - 2].sym == S_ranges)
                rg = interner().find(String("__ranges_") + String(n));
            if ((rg >= 0 && alias_may_fail(u32(rg), qualifier_ns(k - 2, td->ns), 0, td->owner))
#if FTLC_CUDA
                || template_of_class_at(k) || (toks_[k + 1].kind == Tok::Lt && names_template_param(td, toks_[k].sym))
#endif
                || (toks_[k + 1].kind == Tok::Lt && alias_may_fail(toks_[k].sym, qualifier_ns(k, td->ns), 0, qualifier_class(k, td->ns, td->owner)))
                || (toks_[k + 1].kind == Tok::ColonColon && toks_[k + 2].kind == Tok::Ident
                    && any_of(td->params, [&](const TParamDef& p) {
                           return p.is_type && p.sym == toks_[k].sym;
                       }))) {
                td->probe = 1;
                break;
            }
#if FTLC_CUDA
            bool param_arg = false;
#else
            bool tp_arg = false;
#endif
            int ad = 0;
#if FTLC_CUDA
            for (usize a = k + 2; toks_[k + 1].kind == Tok::Lt && !param_arg; ++a) {
#else
            for (usize a = k + 2; toks_[k + 1].kind == Tok::Lt && !tp_arg; ++a) {
#endif
                Tok ta = toks_[a].kind;
                ad += ta == Tok::Lt ? 1 : ta == Tok::Gt ? -1 : ta == Tok::Shr ? -2 : 0;
                if (ad < 0 || ta == Tok::Eof || ta == Tok::Semi || ta == Tok::LBrace) break;
#if FTLC_CUDA
                param_arg = ta == Tok::Ident && tparam_index(td, toks_[a].sym) != SIZE_MAX;
#else
                tp_arg = ta == Tok::Ident && any_of(td->params, [&](const TParamDef& p) {
                             return p.is_type && p.sym == toks_[a].sym;
                         });
#endif
            }
#if FTLC_CUDA
            if (param_arg) {
#else
            if (tp_arg) {
#endif
                const Entry* e = lookup_in(qualifier_ns(k, td->ns), toks_[k].sym);
                const auto* ct = e && e->kind == EntryKind::Template ? static_cast<const TemplateDef*>(e->p) : nullptr;
#if FTLC_CUDA
                if (ct && ct->constraints()) {
                    td->probe = 1;
                    break;
                }
#endif
                Vec<usize> starts{k + 2};
                int d = 0;
                for (usize a = k + 2, arg = 0; ct && !ct->params.empty() && td->probe != 1; ++a) {
                    Tok ta = toks_[a].kind;
                    if (ta == Tok::Eof || ta == Tok::Semi || (d == 0 && (ta == Tok::Gt || ta == Tok::Shr))) break;
                    if (d == 0 && ta == Tok::Ellipsis)
                        for (usize r = arg; r < ct->params.size(); ++r)
                            if (!ct->params[r].is_pack && !ct->params[r].dflt_pos) td->probe = 1;
                    if (d == 0 && ta == Tok::Comma) {
                        starts.push_back(a + 1), ++arg;
                        continue;
                    }
                    d += ta == Tok::Lt || ta == Tok::LParen ? 1
                        : ta == Tok::Gt || ta == Tok::RParen ? -1
                        : ta == Tok::Shr                     ? -2
                                                             : 0;
                    if (d < 0 || ta == Tok::LBrace) break;
                    usize ci = min<usize>(arg, ct->params.size() - 1);
                    if (ct->params[ci].is_type || !nttp_type_names_earlier_param(ct, ci) || ta == Tok::Ellipsis) continue;
                    usize tj = 0;
                    while (tj < ci && ct->params[tj].sym != toks_[ct->params[ci].type_pos].sym) ++tj;
                    bool dep = false;
                    for (usize y = tj < starts.size() ? starts[tj] : a; y < a && !dep; ++y)
                        dep = toks_[y].kind == Tok::Ident && any_of(td->params, [&](const TParamDef& p) {
                                  return p.is_type && p.sym == toks_[y].sym;
                              });
                    if (!dep) continue;
                    td->probe = 1;
                    if (ta != Tok::Ident || a != starts.back()) continue;
                    for (const TParamDef& p : td->params)
                        if (!p.is_type && p.sym == toks_[a].sym && p.type_pos && tj < starts.size()) {
                            usize x = p.type_pos, y = starts[tj];
                            while (toks_[x].kind == toks_[y].kind && toks_[x].sym == toks_[y].sym && toks_[x].sym != p.sym)
                                ++x, ++y;
                            Tok ex = toks_[x].kind, ey = toks_[y].kind;
                            if ((ex == Tok::Ident || ex == Tok::Ellipsis) && (ey == Tok::Comma || ey == Tok::Gt))
                                td->probe = 0;
                        }
                }
#if FTLC_CUDA
                for (usize i = starts.size(); ct && i < ct->params.size(); ++i)
                    if (ct->params[i].type_pos && nttp_type_names_earlier_param(ct, i)) td->probe = 1;
#endif
                if (td->probe == 1) break;
            }
            if (k > 2 && toks_[k - 1].kind == Tok::ColonColon && toks_[k - 2].kind == Tok::Ident
                && toks_[k - 3].kind == Tok::KwTypename)
                for (usize i = 0; i < td->params.size() && i < 32; ++i)
                    if (td->params[i].sym == toks_[k - 2].sym) td->probe_scalar |= 1u << i;
            if (toks_[k + 1].kind == Tok::ColonColon && toks_[k + 2].kind == Tok::Star)
                for (usize i = 0; i < td->params.size() && i < 32; ++i)
                    if (td->params[i].sym == toks_[k].sym && td->params[i].is_type) td->probe_scalar |= 1u << i;
            if (!td->runtime
                && (toks_[k + 1].kind == Tok::Star || (toks_[k + 1].kind == Tok::KwConst && toks_[k + 2].kind == Tok::Star)))
                for (usize i = 0; i < td->params.size() && i < 32; ++i)
                    if (td->params[i].sym == toks_[k].sym && !td->params[i].type_pos) td->probe_ref |= 1u << i;
            Tok nx = toks_[k + 1].kind, pv = k ? toks_[k - 1].kind : Tok::Eof;
            if (nx == Tok::Amp || nx == Tok::AmpAmp
                || (d > 0 && (pv == Tok::LParen || pv == Tok::Comma || pv == Tok::KwConst)
                    && (nx == Tok::Ident || nx == Tok::Comma || nx == Tok::RParen || nx == Tok::Ellipsis)))
                for (usize i = 0; i < td->params.size() && i < 32; ++i)
                    if (td->params[i].sym == toks_[k].sym && !td->params[i].type_pos) td->probe_void |= 1u << i;
#if FTLC_CUDA
            if (d == 0 && (nx == Tok::Ident || pv == Tok::Arrow))
                for (usize i = 0; i < td->params.size() && i < 32; ++i)
                    if (td->params[i].sym == toks_[k].sym && td->params[i].is_type) td->probe_ret |= 1u << i;
#endif
            if (!td->runtime) {
                usize a = k + 1, grp = 0;
                if (toks_[a].kind == Tok::LParen && (toks_[a + 1].kind == Tok::Amp || toks_[a + 1].kind == Tok::AmpAmp
                                                     || toks_[a + 1].kind == Tok::Star)) {
                    a += 2;
                    if (toks_[a].kind == Tok::Ident) ++a;
                    a = grp = toks_[a].kind == Tok::RParen ? a + 1 : 0;
                }
                if (a && (toks_[a].kind == Tok::LBrack || (grp && toks_[a].kind == Tok::LParen)))
                    for (usize i = 0; i < td->params.size() && i < 16; ++i)
                        if (td->params[i].sym == toks_[k].sym && td->params[i].is_type)
                            td->probe_arr |= u16(1u << i);
            }
        }
    }
    return result();
}

bool Parser::written_for_instance(const TemplateDef* m, const TemplateDef* outer, Type* inst, Type* owner) {
    TemplateDef* ct = inst->sd->tmpl;
    const auto& pa = inst->sd->primary_args;
    if (!ct || !outer) return true;
    usize q = decl_qual_at(m->pos, ct->name);
    if (!q) return true;
    bool same = true;
    SavedState s = enter_template(m->ns);
    if (owner)
        bind_params(m->outer->params, owner->sd->bindings);
    auto& cb = inst->sd->bindings;
    bind_params(outer->params, cb);
    pos_ = q + 1;
    Vec<TArg> written;
    if (softly([&] {
            written = template_args(ct, parse_template_arg_list(ct));
            return true;
        })
        && written.size() <= (pa.empty() ? cb : pa).size()) {
        Vec<TArg> have;
        for (usize i = 0; i < written.size(); ++i) have.push_back((pa.empty() ? cb : pa)[i].second);
        same = targ_key(written) == targ_key(have);
    }
    pop_scope();
    restore(s);
    return same;
}

bool Parser::own_member_defs_of(const TemplateDef* td) {
    return td->owner->is_struct() && td->owner->sd && td->owner->sd->tmpl && td->owner->sd->tmpl->own_member_defs;
}

void Parser::attach_member_template_def(TemplateDef* td) {
    Vec<u32> path;
    Type* inst = enclosing_instance(td->owner, &path);
    TemplateDef* ct = inst ? inst->sd->tmpl : nullptr;
    if (!ct) return;
    usize want = SIZE_MAX;
    TemplateDef* pick = nullptr;
    int best = -1;
    Vec<Type*> encls;
    for (Type* o = path.empty() ? ct->owner : nullptr; o && o->is_struct() && o->sd->tmpl; o = o->sd->tmpl->owner)
        encls.push_back(o);
    Type* encl = encls.empty() ? nullptr : encls.back();
    u32 name = td->is_ctor ? (path.empty() ? ct->name : path.back()) : td->name;
    int td_cv = -1;
    Vec<TemplateDef*> tied;
    for (TemplateDef* m : encl ? encl->sd->tmpl->members : ct->members) {
        if (!m->outer || m->name != name || m->params.size() != td->params.size()) continue;
        if (!td->fwd_decl && !m->outer->params.empty()) continue;
        if (!m->outer->outer != !encl) continue;
        if (!equal(m->params, td->params, [](const TParamDef& x, const TParamDef& y) {
                return x.is_type == y.is_type && x.is_pack == y.is_pack && x.is_template == y.is_template;
            }))
            continue;
        if (encl) {
            const TemplateDef* o = m->outer->outer;
            bool fits = m->outer->params.size() == td->owner->sd->bindings.size();
            for (Type* x : encls) fits = fits && o && o->params.size() == x->sd->bindings.size(), o = o ? o->outer : nullptr;
            if (!fits || o) continue;
            usize q = decl_qual_at(m->pos, encl->sd->tmpl->name), e = q ? angle_end(q + 1) : 0;
            for (usize x = encls.size() - 1; x-- > 0 && e;)
                e = toks_[e + 1].sym == encls[x]->sd->tmpl->name && toks_[e + 2].kind == Tok::Lt ? angle_end(e + 2) : 0;
            if (!e || toks_[e + 1].sym != ct->name) continue;
        } else if (!written_for_instance(m, m->outer, inst)) {
            continue;
        } else if (!ct->partials.empty() && !m->outer->params.empty()
                   && (m->outer->params.size() != inst->sd->bindings.size()
                       || heads_another_spec(m->outer, decl_qual_at(m->pos, ct->name),
                                             inst->sd->partial ? inst->sd->partial : ct, ct))) {
            continue;
        }
        if (!path.empty() ? m->outer->params.size() != inst->sd->bindings.size()
                                || !member_path_written(m->pos, ct->name, path, name)
                          : !encl && member_class_member_def(m->pos, ct->name, name))
            continue;
        if (want == SIZE_MAX) want = fn_params_at(td->pos, name);
        if (fn_params_at(m->pos, name) != want) continue;
        if (td_cv < 0) td_cv = cv_after_params(td->pos, name);
        if (cv_after_params(m->pos, name) != td_cv) continue;
        usize ml = decl_lparen(m->pos, name), tl = decl_lparen(td->pos, name);
        if (ml && tl && ref_qual_at(ml) != ref_qual_at(tl)) continue;
        if (!same_requires_tokens(td->trailing_req_pos, m->trailing_req_pos, td, m)) continue;
        bool exact = same_param_tokens(td->pos, m->pos, name, td, m);
        if (exact && m->outer->params.empty()) {
            td->def = m;
            return;
        }
        int score = same_head(td, m, name) * 2 + exact;
        if (score > best) pick = m, best = score, tied.clear();
        if (score == best) tied.push_back(m);
    }
    if (tied.size() > 1 && !encl && path.empty()) {
        signature_pattern(td);
        TemplateDef* hit = nullptr;
        bool parsed = true;
        for (TemplateDef* m : tied) {
            int r = def_params_match(td, m, inst, name);
            parsed = parsed && r >= 0;
            if (r > 0 && hit) {
                diag_secondary(toks_[hit->pos].loc(), 0, "previous definition here");
                fatal(toks_[m->pos].loc(), "redefinition of member template '{}'", String(interner().name(name)));
            }
            if (r > 0) hit = m;
        }
        if (!hit && parsed && td->fwd_decl) {
            for (TemplateDef* m : tied) diag_secondary(toks_[m->pos].loc(), 0, "the definition of another overload");
            fatal(toks_[td->pos].loc(), "no out-of-class definition of member template '{}' matches its declaration",
                  String(interner().name(name)));
        }
        pick = hit ? hit : td->fwd_decl ? pick : nullptr;
    } else if (pick && !td->fwd_decl) {
        signature_pattern(td);
        if (encl || !path.empty() || def_params_match(td, pick, inst, name) <= 0) pick = nullptr;
    }
    td->def = pick;
}

int Parser::def_params_match(TemplateDef* td, const TemplateDef* m, Type* inst, u32 name) {
    usize lp = decl_lparen(m->pos, name);
    if (!lp || !td->pattern || td->pattern->kind != TypeKind::Func) return -1;
    SavedState s = enter_template(m->ns);
    bind_params(m->outer->params, inst->sd->bindings);
    push_scope();
    enter_class_scope(inst);
    push_scope();
    bind_placeholders(m);
    pos_ = lp + 1;
    Vec<Type*> pts;
    bool parsed = softly([&] {
        while (!is(Tok::RParen) && !is(Tok::Eof)) {
            DeclSpec ds = decl_spec();
            u32 pn = 0;
            pts.push_back(declarator(ds, &pn, nullptr));
            if (accept(Tok::Assign))
                while (!is(Tok::Comma) && !is(Tok::RParen) && !is(Tok::Eof))
                    if (is(Tok::LParen)) skip_parens();
                    else next();
            if (!accept(Tok::Comma)) break;
        }
        return is(Tok::RParen);
    });
    pop_scope();
    pop_scope();
    pop_scope();
    restore(s);
    if (!parsed) return -1;
    if (pts.size() != td->pattern->params.size()) return 0;
    auto by_value = [](Type* t) { return t->kind == TypeKind::Ref && t->copy_in ? t->base : t; };
    for (usize i = 0; i < pts.size(); ++i)
        if (Type *a = by_value(pts[i]), *b = by_value(td->pattern->params[i]); !Deduction::same(a, b) && type_key(a) != type_key(b))
            return 0;
    return 1;
}

usize Parser::decl_lparen(usize k, u32 name) const {
    bool is_op = interner().name(name).starts_with("operator");
    for (; toks_[k].kind != Tok::Eof && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::LBrace; ++k) {
#if FTLC_CUDA
        if (word_at(k, name)) {
            if (toks_[k + 1].kind == Tok::LParen) return k + 1;
            if (toks_[k + 1].kind == Tok::RParen && toks_[k + 2].kind == Tok::LParen) return k + 2;
        }
#else
        if (toks_[k].kind == Tok::Ident && toks_[k].sym == name && toks_[k + 1].kind == Tok::LParen) return k + 1;
        if (toks_[k].kind == Tok::Ident && toks_[k].sym == name && toks_[k - 1].kind == Tok::ColonColon
            && toks_[k + 1].kind == Tok::RParen && toks_[k + 2].kind == Tok::LParen)
            return k + 2;
#endif
        if (is_op && toks_[k].kind == Tok::Ident && toks_[k].sym == S_operator) {
            usize j = toks_[k + 1].kind == Tok::LParen ? k + 3 : k + 2;
            while (toks_[j].kind != Tok::LParen && toks_[j].kind != Tok::Eof && toks_[j].kind != Tok::Semi) ++j;
            return toks_[j].kind == Tok::LParen ? j : 0;
        }
    }
    return 0;
}

bool Parser::same_param_tokens(usize a, usize b, u32 name, const TemplateDef* ta, const TemplateDef* tb) const {
    static const Token sep{};
    auto spelled = [&](usize k, const TemplateDef* t, Vec<const Token*>& out) {
        signature_tokens(toks_, k, t, [&](usize, usize j) { out.push_back(j == SIZE_MAX ? &sep : &toks_[j]); });
    };
    usize i = decl_lparen(a, name), j = decl_lparen(b, name);
    if (!i || !j) return false;
    Vec<const Token*> x, y;
    spelled(i, ta, x), spelled(j, tb, y);
    return same_spelling(x, y, ta, tb);
}

bool Parser::same_spelling(const Vec<const Token*>& x, const Vec<const Token*>& y, const TemplateDef* ta,
                           const TemplateDef* tb) const {
    return equal(x, y,
                              [&](const Token* a, const Token* b) { return same_token(*a, *b, ta, tb, *prog_.strings); });
}

int Parser::cv_after_params(usize k, u32 name) const {
    usize lp = decl_lparen(k, name);
    int cv = 0;
    for (usize j = lp ? skip_group(toks_, lp) : 0; j && (toks_[j].kind == Tok::KwConst || toks_[j].kind == Tok::KwVolatile);
         ++j)
        cv |= toks_[j].kind == Tok::KwConst ? 1 : 2;
    return cv;
}

usize Parser::fn_params_at(usize k, u32 name) {
    usize lp = decl_lparen(k, name);
    return lp ? param_ranges(toks_, lp).size() : 0;
}

static SmallVec<u32, 8> params_before_requires(const Vec<Token>& toks, usize at) {
    SmallVec<u32, 8> names;
    usize close = at;
    for (usize left = 64; close && left; --close, --left) {
        Tok t = toks[close - 1].kind;
        if (t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace || t == Tok::Gt) return names;
        if (t == Tok::RParen) break;
    }
    if (!close) return names;
    usize open = close - 1;
    for (int depth = 0;; --open) {
        Tok t = toks[open].kind;
        if (t == Tok::RParen) ++depth;
        if ((t == Tok::LParen && --depth == 0) || !open || t == Tok::Semi) break;
    }
    if (toks[open].kind != Tok::LParen || !open || toks[open - 1].kind == Tok::KwNoexcept) return names;
    bool dflt = false;
    u32 last = 0;
    for (usize k = open + 1, depth = 0; k < close; ++k) {
        Tok t = toks[k].kind;
        if (t == Tok::LParen || t == Tok::LBrace || t == Tok::LBrack || t == Tok::Lt) ++depth;
        else if (depth && (t == Tok::RParen || t == Tok::RBrace || t == Tok::RBrack || t == Tok::Gt)) --depth;
        else if (depth) continue;
        else if (t == Tok::Assign) dflt = true;
        else if (t == Tok::Comma || k + 1 == close) names.push_back(exchange(last, 0u)), dflt = false;
        else if (!dflt) last = t == Tok::Ident ? toks[k].sym : 0;
    }
    return names;
}

bool Parser::same_requires_tokens(usize a, usize b, const TemplateDef* ta, const TemplateDef* tb) {
    if (!a || !b) return !a && !b;
    Vec<const Token*> x, y;
    for (usize k = a, e = requires_clause_end(a); k < e; ++k) x.push_back(&toks_[k]);
    for (usize k = b, e = requires_clause_end(b); k < e; ++k) y.push_back(&toks_[k]);
    if (same_spelling(x, y, ta, tb)) return true;
    if (x.size() != y.size()) return false;
    SmallVec<u32, 8> px = params_before_requires(toks_, a), py = params_before_requires(toks_, b);
    if (px.empty() || px.size() != py.size()) return false;
    Vec<Token> renamed;
    renamed.reserve(y.size());
    for (const Token*& t : y) {
        if (t->kind != Tok::Ident) continue;
        for (usize i = 0; i < py.size(); ++i)
            if (py[i] && px[i] && t->sym == py[i]) {
                renamed.push_back(*t);
                renamed.back().sym = px[i];
                t = &renamed.back();
                break;
            }
    }
    return same_spelling(x, y, ta, tb);
}

#if FTLC_CUDA
bool Parser::less_than(const TemplateDef* td, usize at) const {
    if (toks_[at].kind != Tok::Lt || toks_[at - 1].kind != Tok::Ident) return false;
    usize i = tparam_index(td, toks_[at - 1].sym);
    return i != SIZE_MAX && !td->params[i].is_type && !td->params[i].is_template;
}

#endif
void Parser::head_tokens(const TemplateDef* td, u32 name, Vec<const Token*>& out, Vec<const Token*>& ret) {
    static const Token sep{}, gt{Tok::Gt};
    static const Token kind_mark[4] = {Token{Tok::KwClass}, Token{Tok::KwInt}, Token{Tok::KwTemplate}, Token{Tok::Ellipsis}};
    for (const TParamDef& p : td->params) {
        out.push_back(&sep);
        out.push_back(&kind_mark[p.is_template ? 2 : p.is_type ? 0 : 1]);
        if (p.is_pack) out.push_back(&kind_mark[3]);
        if (usize c = p.constraint_pos) {
            c = past_qualifier_ids(c);
            usize e = toks_[c + 1].kind == Tok::Lt ? angle_end(c + 1) : c + 1;
            for (usize j = c; j < e; ++j) out.push_back(&toks_[j]);
        }
        for (usize j = p.is_type || p.is_template ? 0 : p.type_pos, d = 0; j && toks_[j].kind != Tok::Eof; ++j) {
            Tok tk = toks_[j].kind;
            if (d == 0 && (tk == Tok::Comma || tk == Tok::Gt || tk == Tok::Shr || tk == Tok::Assign || tk == Tok::Ellipsis))
                break;
            if (d == 0 && tk == Tok::Ident && toks_[j].sym == p.sym) break;
            if (tk == Tok::Shr && d == 1) {
                out.push_back(&gt);
                break;
            }
#if FTLC_CUDA
            if (tk == Tok::LParen)
                for (usize e = closer(j); j < e; ++j) out.push_back(&toks_[j]);
            else if (!less_than(td, j)) d += angle_nesting(tk);
#else
            d += tk == Tok::Lt || tk == Tok::LParen ? 1 : tk == Tok::Gt || tk == Tok::RParen ? -1 : tk == Tok::Shr ? -2 : 0;
#endif
            out.push_back(&toks_[j]);
        }
    }
    out.push_back(&sep);
    usize lp = decl_lparen(td->pos, name);
    if (!lp) return;
    usize nm = lp - 1;
    for (usize j = td->pos; j < lp; ++j)
        if (toks_[j].kind == Tok::Ident && toks_[j].sym == S_operator) {
            nm = j;
            break;
        }
    auto tparam = [&](usize j) { return any_of(td->params, [&](const TParamDef& q) { return q.sym == toks_[j].sym; }); };
    for (usize j = td->pos; j < nm; ++j) {
        Tok tk = toks_[j].kind;
        if (tk == Tok::KwInline || tk == Tok::KwConstexpr || tk == Tok::KwStatic || tk == Tok::KwExtern
            || tk == Tok::KwTypename
            || (tk == Tok::Ident
                && (toks_[j].sym == S_consteval || toks_[j].sym == S_virtual || toks_[j].sym == S_friend
                    || toks_[j].sym == S_explicit))
            || (tk == Tok::ColonColon && (j == td->pos || toks_[j - 1].kind != Tok::Ident)))
            continue;
        if (tk == Tok::LBrack && toks_[j + 1].kind == Tok::LBrack) {
            j = skip_group(toks_, j) - 1;
            continue;
        }
        if (tk == Tok::Ident && !tparam(j)) {
            usize q = toks_[j + 1].kind == Tok::Lt ? angle_end(j + 1) : j + 1;
#if FTLC_CUDA
            bool own_args = false;
            for (usize i = j + 2; i < q; ++i) own_args |= toks_[i].kind == Tok::Ident && tparam(i);
            if (q && q < nm && toks_[q].kind == Tok::ColonColon && !own_args) {
#else
            if (q && q < nm && toks_[q].kind == Tok::ColonColon) {
#endif
                j = q;
                continue;
            }
        }
        ret.push_back(&toks_[j]);
    }
    static Vec<Token> pnames;
    Vec<u32> names;
    for (auto [first, end] : param_ranges(toks_, lp)) {
        out.push_back(&sep);
        usize nm = param_name(toks_, first, end);
        names.push_back(nm ? toks_[nm].sym : 0);
        for (usize j = first; j < end; ++j)
            if (j != nm) out.push_back(&toks_[j]);
    }
    auto named = [&](usize j) {
        if (toks_[j].kind == Tok::Ident && toks_[j].sym)
            for (usize i = 0; i < names.size(); ++i)
                if (names[i] == toks_[j].sym && i < 64) {
                    if (pnames.empty()) {
                        pnames.resize(64);
                        for (usize q = 0; q < 64; ++q)
                            pnames[q].kind = Tok::Ident, pnames[q].sym = interner().intern("$param" + std::to_string(q));
                    }
                    return out.push_back(&pnames[i]);
                }
        out.push_back(&toks_[j]);
    };
    auto clause = [&](usize r) {
        for (usize e = requires_clause_end(r + 1); r < e; ++r) named(r);
    };
    usize j = skip_group(toks_, lp);
    for (; toks_[j].kind != Tok::Arrow;
         j = toks_[j].kind == Tok::LParen || toks_[j].kind == Tok::LBrack ? skip_group(toks_, j) : j + 1) {
        Tok tk = toks_[j].kind;
        if (tk == Tok::Ident && toks_[j].sym == S_requires) return clause(j);
        if (tk == Tok::Eof || tk == Tok::LBrace || tk == Tok::Semi || tk == Tok::Assign || tk == Tok::Colon) return;
    }
    for (int d = 0; toks_[j].kind != Tok::Eof; ++j) {
        Tok tk = toks_[j].kind;
        if (d == 0 && tk == Tok::Ident && toks_[j].sym == S_requires) return clause(j);
        if (d == 0 && (tk == Tok::LBrace || tk == Tok::Semi || tk == Tok::Assign || tk == Tok::Colon)) return;
        d += tk == Tok::LParen || tk == Tok::LBrack ? 1 : tk == Tok::RParen || tk == Tok::RBrack ? -1 : 0;
        named(j);
    }
}

int Parser::same_head(const TemplateDef* a, const TemplateDef* b, u32 name) {
    if (a->params.size() != b->params.size() || !same_requires_tokens(a->head_req_pos, b->head_req_pos, a, b)) return 0;
    Vec<const Token*> x, y, rx, ry;
    head_tokens(a, name, x, rx), head_tokens(b, name, y, ry);
    return !same_spelling(x, y, a, b) ? 0 : same_spelling(rx, ry, a, b) ? 2 : 1;
}

Type* Parser::enclosing_instance(Type* c, Vec<u32>* path) {
    while (c && c->is_struct() && c->sd && !c->sd->tmpl && c->sd->outer) {
        Type* o = c->sd->outer;
        u32 n = 0;
        if (o->is_struct() && o->sd)
            for (auto& [sym, t] : o->sd->nested)
                if (t == c && !n) n = sym;
        if (!n) return nullptr;
        path->insert(path->begin(), n);
        c = o;
    }
    return c && c->is_struct() && c->sd && c->sd->tmpl ? c : nullptr;
}

const ThinVec<PlainPair<u32, TArg>>& Parser::instance_bindings(Type* c) {
    while (c->is_struct() && c->sd && !c->sd->tmpl && c->sd->outer) c = c->sd->outer;
    return c->sd->bindings;
}

usize Parser::decl_qual_at(usize k, u32 cname, usize* start) const {
    for (; toks_[k].kind != Tok::Eof && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::LBrace; ++k) {
        if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_decltype && toks_[k + 1].kind == Tok::LParen) {
            k = closer(k + 1);
            continue;
        }
        if (toks_[k].kind != Tok::Ident || toks_[k].sym != cname || toks_[k + 1].kind != Tok::Lt) continue;
        usize j = k, nj = 0;
        bool named = false;
        for (;;) {
            if (toks_[j].kind == Tok::Tilde || (toks_[j].kind == Tok::Ident && toks_[j].sym == S_operator)) {
                named = j != k;
                break;
            }
            if (!(nj = toks_[j + 1].kind == Tok::Lt ? angle_end(j + 1) : j + 1) || toks_[nj].kind != Tok::ColonColon) break;
            j = nj + 1 + (toks_[nj + 1].kind == Tok::KwTemplate), nj = 0;
            if (toks_[j].kind != Tok::Ident && toks_[j].kind != Tok::Tilde) break;
        }
        Tok n = nj && j != k ? toks_[nj].kind : Tok::Eof;
        if (!named && n != Tok::LParen && n != Tok::Assign && n != Tok::Semi && n != Tok::LBrace && n != Tok::LBrack
            && n != Tok::RParen)
            continue;
        if (start) {
            usize q = k;
            while (q >= 2 && toks_[q - 1].kind == Tok::ColonColon && toks_[q - 2].kind == Tok::Ident) q -= 2;
#if FTLC_CUDA
            q -= q > 0 && toks_[q - 1].kind == Tok::ColonColon;
            *start = q - (q > 0 && toks_[q - 1].kind == Tok::LParen);
#else
            *start = q - (q > 0 && toks_[q - 1].kind == Tok::ColonColon);
#endif
        }
        return k;
    }
    return 0;
}

bool Parser::member_path_written(usize k, u32 cname, const Vec<u32>& path, u32 name) {
    usize j = decl_qual_at(k, cname);
    if (!j) return false;
    j = past_injected_name(angle_end(j + 1) + 1, cname);
    for (u32 n : path) {
        if (toks_[j].kind != Tok::Ident || toks_[j].sym != n || toks_[j + 1].kind != Tok::ColonColon) return false;
        j += 2;
    }
    return toks_[j].kind == Tok::Ident && toks_[j].sym == name;
}

bool Parser::member_class_member_def(usize k, u32 cname, u32 name) {
    usize j = decl_qual_at(k, cname);
    if (!j) return false;
    j = past_injected_name(angle_end(j + 1) + 1, cname);
    if (toks_[j].kind != Tok::Ident || toks_[j + 1].kind != Tok::ColonColon) return false;
    j = past_qualifier_ids(j);
    return toks_[j].kind == Tok::Tilde || (toks_[j].kind == Tok::Ident && (toks_[j].sym == name || toks_[j].sym == S_operator));
}

bool Parser::same_visible_params(const Func* f, Type* fty) {
    auto val = [](Type* t) { return t->kind == TypeKind::Ref && t->copy_in ? t->base : t; };
    return equal(std::span(f->ty->params).subspan(f->hidden), fty->params,
                              [&](Type* a, Type* b) { return same_type(val(a), val(b)); });
}

Type* Parser::out_of_line_return(usize start, bool& is_inline) {
    for (; is(Tok::KwInline) || is(Tok::KwConstexpr) || is_ident(S_consteval); next()) is_inline |= is(Tok::KwInline);
    Type* ret = pos_ < start ? decl_spec().ty : void_type;
    for (;;) {
        if (accept(Tok::Star)) ret = ptr(ret);
        else if (!accept(Tok::KwConst)) break;
    }
    if (accept(Tok::Amp)) ret = ref(ret);
    else if (accept(Tok::AmpAmp)) ret = ref(ret), ret->rref = true;
    return ret;
}

u32 Parser::out_of_line_name(Type*& conv_to, bool* deduced) {
    bool dtor = accept(Tok::Tilde);
    u32 name;
    if (is_ident(S_operator) && (is_type_start(1) || peek(1).kind == Tok::KwBool)) {
        next();
        DeclSpec cds;
        conv_to = conversion_type_id(&cds);
        name = conversion_name(conv_to, cds);
        if (deduced) *deduced = cds.is_auto;
    } else if (is_ident(S_operator)) {
        next();
        name = operator_name();
    } else {
        name = expect(Tok::Ident).sym;
    }
#if FTLC_CUDA
    accept(Tok::RParen);
#endif
    return dtor ? S_dtor : name;
}

void Parser::attach_lazy_body(Func* f, Vec<Var*>& params, ThinVec<PlainPair<u32, TArg>>& b, bool is_inline) {
    add_hidden_params(params, f->is_static ? nullptr : f->cls, f->ty->base);
    f->default_assign |= default_body_at() && !f->is_ctor && f->method == S_assign;
    f->lazy = arena().make<LazyBody>(default_body_at() ? 0 : pos_, params, std::move(b));
    f->declared_inline |= is_inline;
}

bool Parser::attach_out_of_line(Func* f) {
    Vec<u32> path;
    Type* inst = enclosing_instance(f->cls, &path);
    TemplateDef* td = inst ? inst->sd->tmpl : nullptr;
    if (!td) return false;
    bool f_conv = interner().name(f->method).starts_with("operator ");
    static const u32 conv = interner().intern("operator ");
    for (TemplateDef* m : td->members) {
        if (m->outer || (!unit_sees(m->pos) && none_of(m->also_at, [&](u32 at) { return unit_sees(at); }))) continue;
        if (m->name != f->method && !(f->is_ctor && m->name == td->name) && !(f->method == S_dtor)
            && !(f_conv && m->name == conv))
            continue;
        if (m->sig_exact && m->sig_params != f->ty->params.size() - f->hidden) continue;
        if (m->sig_const >= 0 && !f->is_ctor && !f->is_static && f->method != S_dtor && m->sig_const != f->const_method)
            continue;
        usize start = 0, q = decl_qual_at(m->pos, td->name, &start);
        if (!q || !static_def_for(m, inst)) continue;
        SavedState s = save();
        split_pos_ = SIZE_MAX;
        push_floor_scope();
        fn_ = nullptr;
        cur_ns_ = m->ns;
        ThinVec<PlainPair<u32, TArg>> b;
        auto& cb = inst->sd->bindings;
        pair_params(m->params, cb, b);
        bind_template_params(b);
        declare(td->name, EntryKind::Type, inst, 0, {});
        pos_ = m->pos;
        bool is_inline = false;
        Type* ret = out_of_line_return(start, is_inline);
        pos_ = q;
        expect(Tok::Ident);
        Vec<TArg> written = template_args(td, parse_template_arg_list(td));
        bool same_owner = true;
        if (const auto& h = inst->sd->primary_args.empty() ? cb : inst->sd->primary_args; written.size() <= h.size()) {
            Vec<TArg> have;
            for (usize i = 0; i < written.size(); ++i) have.push_back(h[i].second);
            same_owner = targ_key(written) == targ_key(have);
        }
        expect(Tok::ColonColon);
        pos_ = past_injected_name(pos_, td->name);
        for (u32 n : path) {
            same_owner = same_owner && is(Tok::Ident) && peek().sym == n && peek(1).kind == Tok::ColonColon;
            if (!same_owner) break;
            next(), next();
        }
        if (!same_owner) {
            pop_scope();
            restore(s);
            continue;
        }
        Type* conv_to = nullptr;
        bool deduced = false;
        push_scope();
        if (is_ident(S_operator)) enter_class_scope(f->cls);
        u32 name = out_of_line_name(conv_to, &deduced);
        pop_scope();
        if (deduced) conv_to = nullptr;
        bool dtor = name == S_dtor;
        if (path.empty() ? name == td->name : name == path.back()) name = f->cls->sd->name;
        Vec<Var*> params;
        cur_ns_ = f->cls->sd->ns;
        push_scope();
        if (!path.empty()) enter_class_scope(inst);
        enter_class_scope(f->cls);
        push_scope();
        bind_template_params(b);
        usize sv_req = last_requires_;
        last_requires_ = 0;
        Type* cls_sv = exchange(cur_class_, f->cls);
        Type* fty = declarator(conv_to ? conv_to : ret, nullptr, &params);
        cur_class_ = cls_sv;
        bool def_obj = same_object_param(f);
        usize def_req = last_requires_;
        last_requires_ = sv_req;
        pop_scope();
        pop_scope();
        bool same_name = name == f->method || (f->is_ctor && name == f->cls->sd->name);
        if (same_name && conv_to && f->ty->base) same_name = same_type(unref(conv_to), unref(f->ty->base));
        bool ok = same_name
            && (f->is_ctor || f->is_static || dtor || def_obj)
            && same_requires_tokens(f->req_pos, def_req, td, m);
        ok = ok && same_visible_params(f, fty);
        if (ok) f->set_pack_syms(packs_of(fty)), attach_lazy_body(f, params, b, is_inline);
        pop_scope();
        restore(s);
        if (ok) return true;
    }
    if (td->owner && td->owner->is_struct() && td->owner->sd->tmpl) return attach_nested_out_of_line(f, inst, path);
    return false;
}

bool Parser::attach_nested_out_of_line(Func* f, Type* inst, const Vec<u32>& path) {
    TemplateDef* mt = inst->sd->tmpl;
    Type* owner = mt->owner;
    TemplateDef* ct = owner->sd->tmpl;
    Type* top = ct->owner && ct->owner->is_struct() && ct->owner->sd->tmpl ? ct->owner : nullptr;
    if (top && (top->sd->tmpl->owner || inst->sd->partial || owner->sd->partial || top->sd->partial)) return false;
    static const u32 conv = interner().intern("operator ");
    for (TemplateDef* m : (top ? top->sd->tmpl : ct)->members) {
        const TemplateDef* mo = !m->outer ? nullptr : top ? m->outer->outer : m->outer;
        if (!mo || m->static_data || mo->params.size() != (top ? top : owner)->sd->bindings.size()
            || (top && m->outer->params.size() != owner->sd->bindings.size())
            || m->params.size() != inst->sd->bindings.size())
            continue;
        u32 cls_name = path.empty() ? mt->name : path.back();
        bool ctor_def = f->is_ctor && m->name == cls_name;
        if (m->name != f->method && !ctor_def && f->method != S_dtor
            && !(m->name == conv && interner().name(f->method).starts_with("operator ")))
            continue;
        usize start = 0, q = decl_qual_at(m->pos, (top ? top->sd->tmpl : ct)->name, &start);
        usize e = q ? angle_end(q + 1) : 0;
        if (top && e) e = toks_[e + 1].sym == ct->name && toks_[e + 2].kind == Tok::Lt ? angle_end(e + 2) : 0;
        if (!e || toks_[e + 1].sym != mt->name || toks_[e + 2].kind != Tok::Lt
            || (!top && (!written_for_instance(m, m, inst, owner) || !written_for_instance(m, m->outer, owner))))
            continue;
        usize j = angle_end(e + 2) + 1;
        for (u32 n : path) j = j && toks_[j].sym == n && toks_[j + 1].kind == Tok::ColonColon ? j + 2 : 0;
        if (!j) continue;
        SavedState s = save();
        split_pos_ = SIZE_MAX;
        push_floor_scope();
        fn_ = nullptr;
        cur_ns_ = m->ns;
        ThinVec<PlainPair<u32, TArg>> b;
        if (top) pair_params(mo->params, top->sd->bindings, b);
        pair_params(m->outer->params, owner->sd->bindings, b);
        pair_params(m->params, inst->sd->bindings, b);
        push_scope();
        if (!path.empty()) enter_class_scope(inst);
        enter_class_scope(f->cls);
        bind_template_params(b);
        pos_ = m->pos;
        bool is_inline = false;
        Type* ret = out_of_line_return(start, is_inline);
        bool ok = pos_ == start;
        u32 name = 0;
        usize def_req = 0;
        Vec<Var*> params;
        Type* fty = nullptr;
        if (ok) {
            pos_ = j;
            Type* conv_to = nullptr;
            name = out_of_line_name(conv_to);
            if (name == cls_name) name = f->cls->sd->name;
            usize sv_req = exchange(last_requires_, 0);
            fty = declarator(conv_to ? conv_to : ret, nullptr, &params);
            def_req = exchange(last_requires_, sv_req);
        }
        ok = ok && fty && fty->kind == TypeKind::Func && (name == f->method || (f->is_ctor && name == f->cls->sd->name))
            && (f->is_ctor || f->is_static || name == S_dtor || same_object_param(f))
            && same_requires_tokens(f->req_pos, def_req, mt, m);
        ok = ok && same_visible_params(f, fty);
        pop_scope();
        if (ok) f->set_pack_syms(packs_of(fty)), attach_lazy_body(f, params, b, is_inline);
        pop_scope();
        restore(s);
        if (ok) return true;
    }
    return false;
}

void Parser::define_member_template_statics(Type* inst) {
    TemplateDef* mt = inst->sd->tmpl;
    Type* owner = mt->owner;
    TemplateDef* ct = owner->sd->tmpl;
    Type* top = ct->owner && ct->owner->is_struct() && ct->owner->sd->tmpl ? ct->owner : nullptr;
    if (top && (top->sd->tmpl->owner || inst->sd->partial || owner->sd->partial || top->sd->partial)) return;
    for (TemplateDef* m : (top ? top->sd->tmpl : ct)->members) {
        const TemplateDef* mo = !m->outer ? nullptr : top ? m->outer->outer : m->outer;
        if (!m->static_data || !mo || mo->params.size() != (top ? top : owner)->sd->bindings.size()
            || (top && m->outer->params.size() != owner->sd->bindings.size())
            || m->params.size() != inst->sd->bindings.size())
            continue;
        usize q = decl_qual_at(m->pos, (top ? top->sd->tmpl : ct)->name), k = q ? angle_end(q + 1) : 0;
        if (top && k) k = toks_[k + 1].sym == ct->name && toks_[k + 2].kind == Tok::Lt ? angle_end(k + 2) : 0;
        if (!k || toks_[k + 1].sym != mt->name
            || (!top && (!written_for_instance(m, m, inst, owner) || !written_for_instance(m, m->outer, owner))))
            continue;
        usize j = angle_end(k + 2) + 1;
        Type* holder = member_class_at(inst, &j);
        Var* g = nullptr;
        for (auto& [sym, v] : holder ? holder->sd->statics : ThinVec<PlainPair<u32, Var*>>{})
            if (sym == m->name) g = v;
        if (!g || g->spec_def) continue;
        SavedState s = save();
        split_pos_ = SIZE_MAX;
        no_gt_ = false;
        push_floor_scope();
        enter_class_scope(owner);
        if (top) bind_params(mo->params, top->sd->bindings);
        bind_params(m->outer->params, owner->sd->bindings);
        bind_params(m->params, inst->sd->bindings);
        push_scope();
        declare(mt->name, EntryKind::Type, inst, 0, {});
        if (holder != inst) enter_class_scope(holder);
        for (pos_ = j + 1; is(Tok::LBrack) || is(Tok::RParen) || (is(Tok::LParen) && toks_[pos_ - 1].kind == Tok::RParen);)
            pos_ = is(Tok::RParen) ? pos_ + 1 : closer(pos_) + 1;
        static_member_definition(g, g->loc, implicit_instance(inst->sd));
        pop_scope();
        pop_scope();
        restore(s);
    }
}

Type* Parser::member_class_at(Type* inst, usize* j) {
    Type* holder = inst;
    for (; holder && toks_[*j].kind == Tok::Ident && toks_[*j + 1].kind == Tok::ColonColon; *j += 2) {
        Type* n = holder->sd->nested_named(toks_[*j].sym);
        holder = n && n->is_struct() && n->sd && n->sd->complete ? n : nullptr;
    }
    return holder;
}

TemplateDef* Parser::instance_partial(Type* inst) {
    StructDef* sd = inst->sd;
    TemplateDef* ct = sd->tmpl;
    if (!ct || sd->primary_args.empty() || ct->partials.empty()) return nullptr;
    if (sd->partial) return sd->partial;
    Vec<TArg> args;
    for (const auto& [sym, a] : sd->primary_args) args.push_back(a);
    Vec<TArg> out;
    return pick_partial(ct, args, out);
}

bool Parser::static_def_for(const TemplateDef* m, Type* inst) {
    TemplateDef* ct = inst->sd->tmpl;
    if (!ct || ct->partials.empty() || m->outer) return true;
    usize q = decl_qual_at(m->pos, ct->name), e = q ? angle_end(q + 1) : 0;
    if (!q) return true;
    TemplateDef* ps = instance_partial(inst);
    if (ps ? m->params.size() != ps->params.size() || !same_args_tokens_at(q + 1, m, ps->args_pos, ps)
           : m->params.size() != ct->params.size() || !names_own_params(m, q + 1, e))
        return false;
    return !heads_another_spec(m, q, ps ? ps : ct, ct);
}

bool Parser::names_own_params(const TemplateDef* m, usize lt, usize end) const {
    usize k = lt + 1;
    for (usize i = 0; i < m->params.size(); ++i) {
        if (i && toks_[k++].kind != Tok::Comma) return false;
        if (toks_[k].kind != Tok::Ident || toks_[k].sym != m->params[i].sym) return false;
        k += toks_[k + 1].kind == Tok::Ellipsis ? 2 : 1;
    }
    return k + 1 == end;
}

bool Parser::heads_another_spec(const TemplateDef* m, usize q, const TemplateDef* own, const TemplateDef* ct) {
    if (!q) return false;
    usize lt = q + 1;
    auto other = [&](const TemplateDef* s) {
        return s != own && s->params.size() == m->params.size()
            && (s == ct ? names_own_params(m, lt, angle_end(lt)) : same_args_tokens_at(lt, m, s->args_pos, s))
            && same_head(m, s, 0);
    };
    return !same_head(m, own, 0) && (other(ct) || any_of(ct->partials, other));
}

void Parser::define_static_members(Type* inst, const TemplateDef* only, const Type* in_member) {
    TemplateDef* td = inst->sd->tmpl;
    for (TemplateDef* m : td->members) {
        if (!m->static_data || (only && m != only) || !static_def_for(m, inst)) continue;
        usize q = decl_qual_at(m->pos, td->name), j = q ? angle_end(q + 1) + 1 : 0;
        if (!q) continue;
        Type* holder = member_class_at(inst, &j);
        if (!holder || (in_member && holder != in_member)) continue;
        Var* g = nullptr;
        for (auto& [sym, v] : holder->sd->statics)
            if (sym == m->name) g = v;
        if (!g || g->spec_def) continue;
        if (StructDef* o = holder == inst ? defining_argument(inst->sd) : nullptr) {
            deferred_static_inits_.push_back({g, inst, 0, o, g->loc, m});
            continue;
        }
        SavedState s = save();
        split_pos_ = SIZE_MAX;
        no_gt_ = false;
        push_floor_scope();
        cur_ns_ = m->ns;
        auto& cb = inst->sd->bindings;
        Type* sv_cls = cur_class_;
        enter_class_scope(inst);
        if (holder != inst) enter_class_scope(holder);
        cur_class_ = holder;
        push_scope();
        auto member = [&](u32 p) {
            const StructDef* sd = holder->sd;
            return any_of(sd->nested, [&](const auto& n) { return n.first == p; })
                || any_of(sd->nested_templates, [&](const auto& n) { return n.first == p; })
                || any_of(sd->statics, [&](const auto& n) { return n.first == p; })
                || any_of(sd->fields, [&](const Field& f) { return f.name == p; })
                || any_of(sd->enumerators, [&](const auto& n) { return n.sym == p; });
        };
        for (usize i = 0; i < m->params.size() && i < cb.size(); ++i)
            if (!member(m->params[i].sym)) bind_template_param(m->params[i].sym, cb[i].second);
        declare(td->name, EntryKind::Type, inst, 0, {});
        if (toks_[m->pos].kind == Tok::Ident && (toks_[m->pos].sym == S_alignas || toks_[m->pos].sym == S__Alignas)) {
            pos_ = m->pos;
            g->align = u16(max<u32>(g->align, decl_spec().align));
        }
        for (pos_ = j + 1; is(Tok::LBrack) || is(Tok::RParen) || (is(Tok::LParen) && toks_[pos_ - 1].kind == Tok::RParen);)
            pos_ = is(Tok::RParen) ? pos_ + 1 : closer(pos_) + 1;
        note_section(g, m->pos, pos_);
        static_member_definition(g, g->loc, implicit_instance(inst->sd));
        cur_class_ = sv_cls;
        pop_scope();
        pop_scope();
        restore(s);
    }
}

void Parser::add_member_templates(Type* cls, u32 name, Vec<Expr*>& args, Vec<Func*>& out, bool with_obj) {
    if (!cls->is_struct()) return;
    complete_lazy(cls);
    const Vec<TemplateDef*>& named = member_templates_named(cls->sd, name);
    Vec<TemplateDef*> tds;
    if (!named.empty()) tds = named;
#if FTLC_CUDA
    if (with_obj) erase_if(tds, [&](TemplateDef* td) { return friend_tmpls_.contains(td); });
#endif
    if (!tds.empty() && !out.empty()) {
        u32 mark = ++cand_mark_;
        for (TemplateDef* td : tds) td->cand_mark = mark;
        erase_if(out, [&](Func* f) { return f->inst_of && f->inst_of->cand_mark == mark; });
    }
    Vec<Expr*> forms[2];
    bool built[2] = {false, false};
    int obj = -1;
    for (TemplateDef* td : tds) {
        usize skip = with_obj && !td->xobj ? 1 : 0;
        if (skip && !td->is_static && td->obj_quals < 0) {
            usize j = decl_lparen(td->pos, td->name);
            int q = 0;
            for (j = j ? skip_group(toks_, j) : 0; j && (toks_[j].kind == Tok::KwConst || toks_[j].kind == Tok::KwVolatile); ++j)
                q |= toks_[j].kind == Tok::KwConst ? 1 : 2;
            td->obj_quals = i8(q | (!j ? 0 : toks_[j].kind == Tok::Amp ? 4 : toks_[j].kind == Tok::AmpAmp ? 8 : 0));
        }
        if (skip && !td->is_static && (td->obj_quals & 12)) {
            if (obj < 0) {
                bool rv = false;
                ref_qual_viable({}, args[0], &rv);
                obj = obj_const(args[0]) | rv << 1;
            }
            if (((obj & 1) && !(td->obj_quals & 1)) || (td->obj_quals & 8 ? !(obj & 2) : (obj & 2) && (td->obj_quals & 3) != 1))
                continue;
        }
        if (!built[skip]) forms[skip].assign(args.begin() + skip, args.end()), built[skip] = true;
        Vec<Expr*>& a = forms[skip];
        if (ruled_out(td, a)) continue;
        Vec<TArg> bound;
        if (deduce(td, a, bound))
            if (Func* fi = instantiate_func(td, bound)) out.push_back(fi);
    }
    auto deleted_here = [&] {
        auto it = deleted_fns_.find(name);
        return it != deleted_fns_.end() && any_of(it->second, [&](const Func* f) { return f->cls && f->cls->sd == cls->sd; });
    };
    if ((!tds.empty() || any_of(methods_named(cls->sd, name), [&](Func* f) { return !f->inst_of; })
         || contains(cls->sd->unsat_names, name) || deleted_here())
        && !contains(cls->sd->using_members, name))
        return;
    auto named_from = [&](const PlainPair<u32, Type*>& u) { return u.first == name; };
    if (any_of(cls->sd->using_from, named_from)
        && std::ranges::count(cls->sd->using_members, name) == count_if(cls->sd->using_from, named_from)) {
        for (const auto& [n, b] : cls->sd->using_from)
            if (n == name) add_member_templates(b, name, args, out, with_obj);
        return;
    }
    for (const BaseSpec& b : cls->sd->bases) add_member_templates(b.ty, name, args, out, with_obj);
}

void Parser::attach_late_template_definition(Func* f, bool same_params) {
    TemplateDef* td = f->inst_of;
    if (!td) return;
    if (td->owner && !td->def && (td->fwd_decl || own_member_defs_of(td))) attach_member_template_def(td);
    if (!td->def || f->lazy->bindings.size() < td->def->params.size()) return;
    if (!td->owner && f->lazy->bindings.size() != td->def->params.size()) return;
    if (!td->owner)
        for (usize i = 0; i < td->def->params.size(); ++i)
            if (!arg_kind_fits(td->def->params[i], f->lazy->bindings[i].second)) return;
    if (td->owner && !td->member_specs.empty()) {
        Vec<TArg> args;
        for (usize i = 0; i < td->params.size(); ++i) args.push_back(f->lazy->bindings[i].second);
        String key = targ_key(args);
        if (any_of(td->member_specs, [&](const auto& sp) { return sp.first == key; })) return;
    }
    SavedState s = enter_template(td->def->ns);
    ThinVec<PlainPair<u32, TArg>> b;
    pair_params(td->def->params, f->lazy->bindings, b);
    if (td->owner && td->def->outer) pair_params(td->def->outer->params, instance_bindings(td->owner), b);
    if (td->owner) push_scope(), enter_class_scope(td->owner), push_scope(), cur_class_ = td->owner;
    bind_template_params(b);
    pos_ = td->def->pos;
    Type* sv_qual = qual_class_;
    u32 name;
    Vec<Var*> params;
    Type* dty;
    bool explicit_conv;
    if (td->owner && conversion_template_head(td, &explicit_conv)) {
        dty = conversion_declarator(&name, &params);
    } else if (td->owner && td->is_ctor) {
        skip_to_ctor_name(true), next();
        dty = declarator(void_type, nullptr, &params);
    } else {
        DeclSpec ds = decl_spec();
        sv_qual = qual_class_;
        dty = declarator(ds, &name, &params);
    }
    qual_class_ = sv_qual;
    trailing_ret_ = false;
    while (is_ident(S_override) || is_ident(S_final)) next();
    usize at = pos_;
    if (td->owner) pop_scope(), pop_scope();
    pop_scope();
    restore(s);
    if (dty->kind != TypeKind::Func
        || (toks_[at].kind != Tok::LBrace && toks_[at].kind != Tok::Colon && toks_[at].kind != Tok::LazyBody))
        return;
    if (same_params && !std::equal(dty->params.begin(), dty->params.end(), f->ty->params.begin() + f->hidden, f->ty->params.end(),
                                   [&](Type* x, Type* y) { return type_key(x) == type_key(y); }))
        return;
    add_hidden_params(params, f->is_static || !td->owner ? nullptr : f->cls, f->ty->base);
    f->lazy->pos = u32(at);
    f->lazy->bindings = std::move(b);
    f->lazy->params = params;
    f->set_pack_syms(packs_of(dty));
}

void Parser::parse_lazy(Func* f) {
    struct KeepCount {
        u32& c;
        u32 v;
        ~KeepCount() { c = v; }
    } keep{not_noexcept_, not_noexcept_};
    u32 sv_decltype = exchange(decltype_depth_, 0);
    bool sv_check = exchange(no_exc_check_, false);
    bool sv_sfinae = exchange(sfinae_, false);
    parse_lazy_body(f);
    sfinae_ = sv_sfinae;
    decltype_depth_ = sv_decltype;
    no_exc_check_ = sv_check;
}

void Parser::parse_lazy_body(Func* f) {
    settle_nx(f);
    if (auto it = late_lambdas_.find(f); it != late_lambdas_.end()) {
        Function<void()> body = std::move(it->second);
        late_lambdas_.erase(it);
        body();
        return;
    }
    if (!f->lazy && !(f->cls && !f->spec_declared && attach_out_of_line(f))) {
        if (tu_main_lines_ && f->cls && f->cls->is_struct() && (f->cls->sd->tmpl || f->spec_declared) && !f->body && !f->link)
            f->queued = false, decl_only_members_.push_back({f, tu_count_});
        return;
    }
    if (!lazy_insts_.empty() || !nested_pending_.empty()) {
        complete_grown(f->ty->base);
        for (Type* p : f->ty->params) complete_grown(p);
    }
    if (f->lazy && f->inst_of && !f->inst_of->owner && f->lazy->pos < tu_start_ && toks_[f->lazy->pos].kind != Tok::Semi
        && link_earlier_unit_instance(f))
        return;
    if (f->lazy && toks_[f->lazy->pos].kind == Tok::Semi) attach_late_template_definition(f);
    if (f->lazy && toks_[f->lazy->pos].kind == Tok::Semi && (f->inst_of != nullptr)) {
        if (any_of(f->defaults, [](u32 d) { return d != 0; })) lambda_dflt_bindings_[f] = f->lazy->bindings;
        decl_only_insts_.push_back({f, f->lazy});
        f->lazy = nullptr;
        return;
    }
    if (f->ty && f->ty->kind == TypeKind::Func) {
        complete_grown(f->ty->base);
        for (Type* p : f->ty->params) complete_grown(p);
    }
    SavedState s = save();
    bool saved_cxx = prog_.cxx;
    if (unit_langs_) set_lang(lang_at(f->lazy->pos));
    usize saved_user_pos = user_pos_;
    if (f->use_pos) user_pos_ = f->use_pos;
    split_pos_ = SIZE_MAX;
    rename_pos_ = SIZE_MAX;
    no_gt_ = false;
    decl_types_lazy_ = in_type_arg_ = false;
    Vec<LambdaCtx*> sv_lambdas = std::move(lambdas_);
    lambdas_.clear();
    live_floor_ = exc_boundary_ = live_.size();
    push_floor_scope();
    cur_ns_ = f->ns;
    body_class_ = nullptr;
    bind_template_params(f->lazy->bindings);
    if (toks_[f->lazy->pos].kind == Tok::LazyBody) f->lazy->pos = u32(materialize_lazy(f->lazy->pos));
    pos_ = f->lazy->pos;
    Vec<Var*> params = f->lazy->params.vec();
    usize n_queue = lazy_queue_.size();
    int sv_body_soft = body_soft_;
    body_soft_ = soft_depth;
    if (f->cls) method_body(f, params, f->cls);
    else if (f->friend_of()) {
        enter_class_scope(f->friend_of());
        friend_class_ = f->friend_of();
        function_body(f, params);
        friend_class_ = nullptr;
    } else function_body(f, params);
    for (usize i = n_queue; i < lazy_queue_.size(); ++i) lazy_queue_[i]->body_use = true;
    body_soft_ = sv_body_soft;
    pop_scope();
    lambdas_ = std::move(sv_lambdas);
    restore(s);
    user_pos_ = saved_user_pos;
    if (unit_langs_) set_lang(saved_cxx);
}

void Parser::drain_lazy() {
    do {
        while (!lazy_queue_.empty()) {
            Func* f = lazy_queue_.back();
            lazy_queue_.pop_back();
            if (!f->body) parse_lazy(f);
        }
        finish_polymorphism();
        if (big_zero_fill_ && !prog_.memset) prog_.memset = rt("memset");
    } while (!lazy_queue_.empty() || build_fn_dispatchers() || run_static_inits() || use_crtp_members());
}

bool Parser::wrapper_accepts(Type* w, Type* arg) {
    Type* a = Types::unqual(unref(arg));
    Type* sig = w->base;
    bool lvalue = arg->kind == TypeKind::Ref && !arg->rref;
    if (a->is_struct() && a->sd == w->sd)
        return !move_only_wrappers_.contains(w->sd) || (!lvalue && !(unref(arg)->cv & Type::cv_const));
    if (a->kind == TypeKind::Ptr && a->nullp) return true;
    bool rv_too = sig->mref == 0 && move_only_wrappers_.contains(w->sd);
    auto result_ok = [&](Type* r) {
        if (sig->base->kind == TypeKind::Ref && !sig->base->copy_in) {
            Type* want = Types::unqual(sig->base->base);
            Type* got = Types::unqual(unref(r));
            if (r->kind == TypeKind::Ref ? !got->is_class() && !same_type(got, want)
                                         : !(got->is_class() && probe_convertible(r, Types::ref(want))))
                return false;
        }
        return sig->base->kind == TypeKind::Void || probe_convertible(r, sig->base)
            || (r->kind != TypeKind::Ref && same_type(Types::unqual(r), Types::unqual(sig->base)));
    };
    auto result_nx = [&](Type* r) {
        if (!sig->nx || sig->base->kind == TypeKind::Void || same_type(Types::unqual(unref(r)), Types::unqual(sig->base)))
            return true;
        Expr* e = nullptr;
        return softly([&] { return (e = probe_copy_init(sig->base, declval_of(r))) != nullptr; }) && no_throw(e);
    };
    auto passes = [&](Type* sp, Type* p) {
        bool val = sp->kind != TypeKind::Ref || sp->copy_in;
        Type* from = val ? Types::ref(sp->kind == TypeKind::Ref ? sp->base : sp) : sp;
        if (val) from->rref = true;
        return probe_convertible(from, p);
    };
    auto params_ok = [&](Type* ft, usize skip) {
        if (ft->params.size() - skip != sig->params.size() && !ft->variadic) return false;
        if (ft->params.size() - skip > sig->params.size()) return false;
        for (usize i = 0; i < sig->params.size() && i + skip < ft->params.size(); ++i)
            if (!passes(sig->params[i], ft->params[i + skip])) return false;
        return true;
    };
    if (a->kind == TypeKind::Func || (a->kind == TypeKind::Ptr && a->base->kind == TypeKind::Func && !a->mem_of)) {
        Type* ft = a->kind == TypeKind::Func ? a : a->base;
        if (sig->nx && !ft->nx) return false;
        return params_ok(ft, 0) && result_ok(ft->base);
    }
    if (a->mem_of) {
        if (sig->params.empty()) return false;
        Type* sp0 = sig->params[0];
        Type* ob = unref(sp0);
        bool ptr = ob->kind == TypeKind::Ptr;
        bool cobj = ((ptr ? ob->pcv : ob->cv | ref_cv(sp0)) & Type::cv_const) != 0;
        bool robj = !ptr && (sp0->kind != TypeKind::Ref || sp0->rref || sp0->copy_in);
        if (ptr) ob = ob->base;
        ob = Types::unqual(ob);
        if (!ob->is_class()) return false;
        if (ob->sd != a->mem_of->sd && !is_base_of(a->mem_of, ob, nullptr)) {
            Expr* d = nullptr;
            softly([&] { return !ptr && (d = user_operator("operator*", {declval_of(sp0)}, {})) != nullptr; });
            cobj = d && ((unref(d->ty)->cv | ref_cv(d->ty)) & Type::cv_const), robj = false;
        }
        if (a->kind == TypeKind::Ptr && a->base->kind == TypeKind::Func) {
            Type* ft = a->base;
            Type* self = ft->params.empty() ? nullptr : ft->params[0];
            bool fconst = (a->pcv & Type::cv_const) || ft->fn_const
                || (self && self->kind == TypeKind::Ptr && (self->pcv & Type::cv_const));
            if (sig->nx && !ft->nx) return false;
            if (cobj && !fconst) return false;
            if ((a->mref == 1 && robj && !fconst) || (a->mref == 2 && !robj)) return false;
            if (ft->params.size() != sig->params.size()) return false;
            for (usize i = 1; i < sig->params.size(); ++i)
                if (!passes(sig->params[i], ft->params[i])) return false;
            return result_ok(ft->base);
        }
        if (sig->params.size() != 1) return false;
        Type* m = Types::ref(cobj ? Types::qual(a->base, Type::cv_const) : a->base);
        if (robj) m->rref = true;
        return result_ok(m);
    }
    if (!a->is_struct() || !a->sd) return false;
    if (is_function_wrapper(a)) {
        Type* ft = a->base;
        bool mo = move_only_wrappers_.contains(a->sd), cft = !mo || ft->fn_const;
        auto as = [&](bool rv) { return !mo || ft->mref == 0 || (ft->mref == 1 ? !rv || cft : rv); };
        return !(mo && lvalue) && (!sig->fn_const || cft) && (!sig->nx || ft->nx) && params_ok(ft, 0)
            && result_ok(ft->base) && (sig->mref == 2 ? as(true) : as(false) && (!rv_too || as(true)));
    }
    Type* ot = sig->fn_const ? Types::qual(a, Type::cv_const) : a;
    auto trial = [&](bool rv) {
        Expr* obj = lvalue_of(ot);
        obj->xvalue = rv;
        Vec<Expr*> es;
        for (Type* sp : sig->params)
            es.push_back(declval_of(sp->kind == TypeKind::Ref && sp->copy_in ? sp->base : sp, ref_const(sp)));
        Expr* r = nullptr;
        ++decltype_depth_;
        bool ok = softly([&] { return (r = method_call(obj, S_operator_call, es, SrcLoc{})) != nullptr; });
        --decltype_depth_;
        if (!ok) return false;
        Type* rt = r->ty;
        if (r->ty->kind != TypeKind::Ref && r->is_lvalue()) {
            rt = Types::ref(r->ty);
            if (r->xvalue) rt->rref = true;
        }
        return result_ok(rt) && (!sig->nx || no_throw(r)) && result_nx(rt);
    };
    return sig->mref == 2 ? trial(true) : trial(false) && (!rv_too || trial(true));
}

bool Parser::generic_closure_converts(Type* cls, Type* fty) {
    const GenericLambda* g = generic_lambdas_.at(cls->sd);
    if (toks_[g->param_pos + 1].kind == Tok::Ident && toks_[g->param_pos + 1].sym == S_this) return true;
    Vec<Expr*> es;
    for (Type* p : fty->params) es.push_back(declval_of(p, ref_const(p)));
    Func* f = nullptr;
    ++decltype_depth_;
    softly([&] { return (f = instantiate_generic_lambda(cls, es, SrcLoc{}, nullptr, nullptr)) != nullptr; });
    --decltype_depth_;
    if (f) deduce_ret_now(f);
    return f && func_has_type(f, fty);
}

Func* Parser::deleted_assign_chosen(Type* t, Type* u) {
    Type* x = unref(t);
    auto it = in_deleted_check_ || deleted_fns_.empty() ? deleted_fns_.end() : deleted_fns_.find(S_assign);
    if (it == deleted_fns_.end()) return nullptr;
    bool to_const = (ref_cv(t) | x->cv) & Type::cv_const;
    Vec<Func*> cands;
    for (Func* d : it->second)
        if (d->cls && d->cls->is_struct() && d->cls->sd == x->sd && (!to_const || d->const_method)) cands.push_back(d);
    usize n = cands.size();
    if (!n) return nullptr;
    for (Func* m : x->sd->methods.all())
        if (m->method == S_assign && m->access == 0) cands.push_back(m);
    Vec<Expr*> es{lvalue_of(to_const ? Types::qual(x, Type::cv_const) : x), declval_of(u, ref_const(u))};
    Func* g = nullptr;
    in_deleted_check_ = true;
    bool ok = softly([&] { return (g = pick_overload(cands, es, SrcLoc{}, nullptr, S_assign)) != nullptr; });
    in_deleted_check_ = false;
    auto del_end = cands.begin() + n;
    return ok && std::find(cands.begin(), del_end, g) != del_end ? g : nullptr;
}

bool Parser::trivially_destructible(Type* t) {
    t = t->elem();
    if (!t->is_class()) return !t->is_owning();
    for (const BaseSpec& b : t->sd->bases)
        if (b.ty->is_struct() && !b.ty->sd->complete) return false;
    for (const Field& f : t->sd->fields)
        if ((t->sd->is_union || f.variant) && !trivially_destructible(f.ty)) return false;
    if (!full_dtor(t)) return !t->is_owning();
    StructDef* sd = t->sd;
    if (sd->dtor && (!sd->dtor->defaulted || sd->dtor->is_virtual)) return false;
    for (const BaseSpec& b : sd->bases)
        if (!trivially_destructible(b.ty)) return false;
    for (const Field& f : sd->fields)
        if (!f.variant && !trivially_destructible(f.ty)) return false;
    return sd->vbases.empty();
}

bool Parser::public_base(Type* base, Type* derived) {
    if (Type* lb = base->is_owning() && derived->sd->lib_base ? lib_base_type(derived) : nullptr; lb && lb->sd == base->sd) {
        static const u32 sym_lib_acc = interner().intern("__ftl_lib_base_access");
        return !contains(derived->sd->nonpub, sym_lib_acc, &PlainPair<u32, u8>::first);
    }
    return any_of(derived->sd->bases, [&](const BaseSpec& b) {
        return b.is_public && (b.ty->sd == base->sd || public_base(base, b.ty));
    });
}

static bool takes_no_args(const Func* m) {
    if (!m->is_ctor || m->access != 0 || (m->tmpl_inst && m->inst_of) || !m->ty || m->ty->kind != TypeKind::Func) return false;
    return m->defaults_from(0);
}

bool Parser::trivially_default_constructible(Type* t, bool deleted_ok, bool with_dtor) {
    if (t->kind == TypeKind::Ref || t->kind == TypeKind::Void || t->kind == TypeKind::Func) return false;
    if (t->kind == TypeKind::Array && t->count < 0) return false;
    t = t->elem();
    if (t->is_owning()) return false;
    if (!t->is_struct()) return trivial_copy_type(t) && (!with_dtor || trivially_destructible(t));
    complete_lazy(t);
    StructDef* sd = t->sd;
    if (sd->polymorphic || !sd->vbases.empty() || sd->inherit_ctors || sd->lib_base
        || (deleted_default_ctors_.contains(sd) && !deleted_ok) || (sd->const_fields && !deleted_ok)
        || (with_dtor && !trivially_destructible(t)))
        return false;
    bool any = deleted_ctor_classes_.contains(sd), dflt = false;
    for (Func* m : sd->methods.all()) {
        if (!m->is_ctor) continue;
        any = true;
        if (!takes_no_args(m) || outranked_ctor(m)) continue;
        if (!m->defaulted) return false;
        dflt = true;
    }
    if (!dflt)
        for (TemplateDef* td : sd->member_templates) {
            Vec<Expr*> none;
            Vec<TArg> bound;
            if (td->is_ctor && !td->deleted && softly([&] { return deduce(td, none, bound); })) return false;
        }
    if (any && !dflt && !(deleted_ok && deleted_default_ctors_.contains(sd))) return false;
    for (const BaseSpec& b : sd->bases)
        if (!trivially_default_constructible(b.ty, deleted_ok, with_dtor)) return false;
    for (const Field& f : sd->fields) {
        if (f.init || f.init_pos) return false;
        if (f.variant) continue;
        if (!f.ty || (f.ty->kind == TypeKind::Ref ? !deleted_ok : !trivially_default_constructible(f.ty, deleted_ok, with_dtor)))
            return false;
    }
    return true;
}

bool Parser::implicit_move_suppressed(StructDef* sd) {
    if (fn_wrapper_types_.contains(sd)) return sd->dtor && !sd->dtor->implicit;
    return !has_implicit_move_ctor(sd);
}

bool Parser::default_init_ill_formed(Type* t, bool c) {
    c |= (t->cv & Type::cv_const) != 0;
    while (t->kind == TypeKind::Array) {
        if (t->count == 0) return false;
        t = t->base, c |= (t->cv & Type::cv_const) != 0;
    }
    if (t->kind == TypeKind::Ref) return true;
    if (!t->is_struct()) return c && t->kind != TypeKind::Void && t->kind != TypeKind::Func;
    StructDef* sd = t->sd;
    if (sd->std_vector || sd->std_string || sd->vec_members || sd->str_view || sd->is_closure) return false;
    complete_lazy(t);
    bool any_ctor = false;
    for (Func* m : sd->methods.all())
        if (m->is_ctor) {
            if (m->defaults_from(0) && !m->defaulted) return false;
            any_ctor = true;
        }
#if FTLC_CUDA
    auto default_ctor = [](const TemplateDef* m) { return m->is_ctor && !m->sig_required && !m->deleted; };
    if (any_of(sd->member_templates, default_ctor)) return false;
#endif
    if (any_ctor && !c) return false;
    if (sd->is_union)
        return c && !sd->fields.empty()
               && none_of(sd->fields, [](const Field& f) { return f.init || f.init_pos; });
    for (const BaseSpec& b : sd->bases)
        if (default_init_ill_formed(b.ty, c)) return true;
    auto inited_union = [](const Field& f) {
        return f.anon_of && f.anon_of->is_union
            && any_of(f.anon_of->fields, [](const Field& g) { return g.init || g.init_pos; });
    };
    for (const Field& f : sd->fields)
        if (!f.variant && f.ty && !f.init && !f.init_pos && f.name
            && default_init_ill_formed(f.ty, (c && !inited_union(f)) || f.is_const))
            return true;
    return false;
}

bool Parser::implicit_assign_deleted(Type* t, bool move, bool raw) {
    if (move && !raw) {
        if (!implicit_assign_deleted(t, true, true)) return false;
        Type* e = t->elem();
        return (e->is_struct() && e->sd->sm.del(SmMoveAssign)) || implicit_assign_deleted(t, false);
    }
    t = t->elem();
    if (t->kind == TypeKind::Ref) return true;
    if (!t->is_struct()) return (t->cv & Type::cv_const) != 0;
    complete_lazy(t);
    StructDef* sd = t->sd;
    if (sd->sm.del(SmCopyAssign) && !move) return true;
    if (sd->sm.del(SmMoveAssign) && (move || sd->is_closure)) return true;
    bool move_assign = false;
    for (Func* m : sd->methods.all())
        if (m->ty && m->ty->kind == TypeKind::Func && !m->is_ctor && !m->tmpl_inst
            && m->ty->params.size() == m->hidden + 1u && m->method == S_assign && m->ref_qual != 2) {
            Type* p = m->ty->params[m->hidden];
            bool rref = p && p->kind == TypeKind::Ref && p->rref, by_value = p && p->kind != TypeKind::Ref;
            if (p && p->kind == TypeKind::Ref) p = p->base;
            if (p && p->is_struct() && p->sd == sd && move && (rref || by_value)) move_assign = true;
            if (!m->defaulted && p && p->is_struct() && p->sd == sd && !(move && !rref && !by_value && sd->sm.del(SmCopyAssign)))
                return (t->cv & Type::cv_const) && !m->const_method;
        }
    if (sd->sm.del(SmCopyAssign) && move && !move_assign && !is_function_wrapper(t)) return true;
    if ((t->cv & Type::cv_const) || sd->const_fields) return true;
    for (const Field& f : sd->fields)
        if ((sd->is_union || f.variant) && f.ty && (!trivial_special_type(f.ty, move ? 4 : 3) || implicit_assign_deleted(f.ty, move)))
            return true;
    for (const BaseSpec& b : sd->bases)
        if (implicit_assign_deleted(b.ty, move) && !(move && template_assigns(b.ty))) return true;
    bool through = lib_tmpl(t, "pair");
    const Type* checked = nullptr;
    for (const Field& f : sd->fields) {
        if (through && f.ty && f.ty->kind == TypeKind::Ref) {
            Type* e = pointee(f.ty);
            if (e->is_struct() && !e->sd->complete && !e->sd->is_closure) return true;
            Type* from = ref(e);
            from->rref = move && f.ty->rref;
            if (!probe_assignable(ref(e), from)) return true;
            continue;
        }
        if (f.variant || !f.ty || f.ty == checked) continue;
        if (implicit_assign_deleted(f.ty, move) && !(move && template_assigns(f.ty))) return true;
        checked = f.ty;
    }
    return false;
}

bool Parser::nothrow_special(Type* t, int which, bool base) {
    t = t->elem();
    if (t->is_owning()) return which != 1;
    if (!t->is_struct()) return true;
    complete_lazy(t);
    Vec<Type*> args;
    if (which == 1) args.push_back(Types::ref(Types::qual(t, Type::cv_const)));
    else if (which == 2) args.push_back(Types::unqual(t));
    if (!base && !first_pure(t) && !probe_constructible(Types::unqual(t), args, nullptr)) return false;
    StructDef* sd = t->sd;
    Func* found[3] = {nullptr, nullptr, nullptr};
    bool user[3] = {false, false, false};
    for (Func* m : sd->methods) {
        if (!m->is_ctor || !m->ty || m->ty->kind != TypeKind::Func || m->tmpl_inst) continue;
        usize n = m->ty->params.size() - m->hidden;
        Type* p = n == 1 ? m->ty->params[m->hidden] : nullptr;
        int k = n == 0                                                                  ? 0
            : p && p->kind == TypeKind::Ref && p->base->is_struct() && p->base->sd == sd ? (p->rref ? 2 : 1)
                                                                                        : -1;
        if (k < 0) continue;
        if (k == 2 && user[2] && ((p->pcv | p->base->cv) & Type::cv_const)) continue;
        if (k == 2) found[2] = nullptr;
        user[k] = true;
        if (!m->defaulted || m->noexcept_false || m->is_noexcept) found[k] = m;
    }
    if (which == 2 && !user[2] && found[1]) return found[1]->is_noexcept;
    if (which == 2 && !user[2] && !sd->sm.del(SmMoveCtor) && implicit_move_suppressed(sd))
        which = 1;
    if (found[which]) return found[which]->is_noexcept;
    if (which == 0 && !user[0]) {
        for (Func* m : sd->methods.all())
            if (m->is_ctor && !m->defaulted && takes_no_args(m)) return m->is_noexcept;
    }
    for (const BaseSpec& b : sd->bases)
        if (!nothrow_special(b.ty, which, true)) return false;
    const Field* checked = nullptr;
    for (const Field& f : sd->fields) {
        if (which == 0 && (f.init_throws || (f.init && !no_throw(f.init)))) return false;
        if (which == 0 && f.init_pos && sd->user_class) continue;
        if (f.variant || !f.ty || f.ty->kind == TypeKind::Ref) continue;
        if (checked && f.ty == checked->ty && f.is_const == checked->is_const) continue;
        if (!nothrow_special(f.ty, which == 2 && f.is_const ? 1 : which))
            return false;
        checked = &f;
    }
    return true;
}

bool Parser::nothrow_assign(Type* t, bool move) {
    t = t->elem();
    if (t->is_owning()) return move;
    if (!t->is_struct()) return true;
    complete_lazy(t);
    StructDef* sd = t->sd;
    Func* by[3] = {nullptr, nullptr, nullptr};
    for (Func* m : sd->methods.all()) {
        if (!m->method || m->is_ctor || m->tmpl_inst || !m->ty || m->ty->kind != TypeKind::Func
            || m->ty->params.size() != m->hidden + 1 || m->method != S_assign)
            continue;
        Type* p = m->ty->params[m->hidden];
        Type* q = unref(p);
        if (!q->is_struct() || q->sd != sd) continue;
        int k = p->kind != TypeKind::Ref ? 2 : p->rref ? 1 : 0;
        if (k == 0 && !(q->cv & Type::cv_const) && by[0]) continue;
        by[k] = m;
    }
    if (move && !by[1] && !by[2] && sd->user_class && implicit_move_suppressed(sd))
        move = false;
    Func* m = move ? (by[1] ? by[1] : by[2] ? by[2] : by[0]) : (by[2] ? by[2] : by[0]);
    if (m && (!m->defaulted || m->noexcept_false))
        return m->is_noexcept && (m != by[2] || nothrow_special(t, move ? 2 : 1));
    for (const BaseSpec& b : sd->bases)
        if (!nothrow_assign(b.ty, move)) return false;
    const Type* checked = nullptr;
    for (const Field& f : sd->fields) {
        if (f.variant || !f.ty || f.ty->kind == TypeKind::Ref || f.ty == checked) continue;
        if (!nothrow_assign(f.ty, move)) return false;
        checked = f.ty;
    }
    return true;
}

bool Parser::trait_probe(char kind, ListRef<Type*> ts, const Function<Expr*()>& build, bool* nx) {
    String key(1, kind);
    for (Type* t : ts) type_key_to(t, key), key += ',';
    if (contains(probing_, key)) {
        if (nx) *nx = false;
        return ++access_asked_, false;
    }
    key += char('0' + (in_runtime() | in_pattern_ << 1 | decl_types_lazy_ << 2));
    if (auto it = probe_memo_.find(key); it != probe_memo_.end() && (!nx || it->second & 2) && !verify_memos()) {
        if (nx) *nx = it->second & 4;
        return it->second & 1;
    }
    bool keep = none_of(ts, [&](Type* t) { return incomplete_class_in(t, 2); });
    String memo_key = keep ? key : String();
    key.pop_back();
    u32 access_before = access_asked_;
    Expr* r = nullptr;
    if (!trait_fn_) {
        trait_fn_ = arena().make<Func>();
        trait_fn_->name = interner().intern("__ftl_trait_probe");
        trait_fn_->ty = func(void_type, {}, false);
    }
    usize n_locals = trait_fn_->locals.size();
    if (probing_.size() > 64) return ++access_asked_, false;
    probing_.push_back(std::move(key));
    ProbeContext outer = exchange(probe_ctx_, {});
    if (exchange(trait_in_context_, false)) probe_ctx_ = {true, fn_ == global_init_ ? nullptr : fn_, cur_class_, body_class_, friend_class_};
    Func* sv_ctor = last_ctor_;
    Vec<LiveObj> live = std::move(live_);
    live_.clear();
    auto inst_depth = exchange(class_inst_depth_, 0);
    bool ok = softly([&] {
        enter_template(0);
        if (pos_ < toks_.size() && in_runtime() && user_start_ < toks_.size()) pos_ = user_start_;
        fn_ = trait_fn_;
        cur_class_ = body_class_ = init_class_ = nullptr;
        this_var_ = nullptr;
        ++decltype_depth_;
        return (r = build()) != nullptr;
    });
    probing_.pop_back();
    probe_ctx_ = outer;
    class_inst_depth_ = inst_depth;
    last_ctor_ = sv_ctor;
    live_ = std::move(live);
    if (nx) *nx = ok && no_throw(r);
    trait_fn_->locals.resize(n_locals);
    if (keep && access_asked_ == access_before) {
        u8 m = u8(ok) | (nx ? 2 | (*nx ? 4 : 0) : 0);
        auto [it, fresh] = probe_memo_.try_emplace(std::move(memo_key), m);
        if (!fresh && verify_memos() && ((it->second ^ m) & 1 || (it->second & m & 2 && (it->second ^ m) & 4))) [[unlikely]]
            fatal(peek().loc(), "internal: stale trait probe memo");
        if (!fresh) it->second |= m;
    }
    return ok;
}

Expr* Parser::declval_expr(Type* a) { return declval_of(a, ref_cv(a)); }

Expr* Parser::probe_copy_init(Type* to, Expr* e, bool direct) {
    Type* a = e->is_lvalue() && !e->xvalue ? ref_cv(Types::unqual(e->ty), e->ty->cv) : Types::ref(e->ty);
    a->rref = e->xvalue;
    if (to->kind == TypeKind::Void || to->kind == TypeKind::Func || to->kind == TypeKind::Array || fp_down(e->ty, to)) return nullptr;
#if !FTLC_CUDA
    if (to->kind != TypeKind::Ref && !to->is_struct() && direct && e->ty->is_class()) {
#endif
#if FTLC_CUDA
    if (to->kind != TypeKind::Ref && (!to->is_struct() || is_i128(to)) && direct && e->ty->is_class()) {
#endif
        return check_init(to, explicit_cast(e, to), InitKind::Direct);
    }
    if (to->is_struct() && first_pure(to)) return nullptr;
    if (to->is_class() && to->kind != TypeKind::Ref) {
        if (dtor_unusable(to)) return nullptr;
        Expr* r = init_object(new_temp(to, SrcLoc{}), e, SrcLoc{});
        if (r && to->sd->user_class && e->ty->is_class() && e->ty->sd == to->sd) {
            Vec<Expr*> es{e};
            last_ctor_ = nullptr;
            if (construct(to, lvalue_of(to), es, SrcLoc{}, InitKind::Copy) && last_ctor_ && last_ctor_->cls && last_ctor_->cls->sd == to->sd)
                check_func_access(to, last_ctor_, SrcLoc{});
        }
        return r;
    }
    Type* p = to;
    if (p->kind == TypeKind::Struct) {
        p = ref(p);
        p->copy_in = true;
    }
    Func* sink = arena().make<Func>();
    static const u32 sink_sym = interner().intern("__ftl_trait_sink");
    sink->name = sink_sym;
    sink->ty = func(void_type, {p}, false);
    sink->is_noexcept = true;
    sink->loc.line = 1;
    sink->params.push_back(new_var(0, p));
    Vec<Expr*> es{e};
    Func* g = pick_overload({sink}, es, SrcLoc{}, "function", sink->name);
    return g ? call_func(g, es, SrcLoc{}) : nullptr;
}

Expr* Parser::probe_direct_init(Type* t, Vec<Expr*>& es) {
    if (t->kind == TypeKind::Void || t->kind == TypeKind::Func || (es.size() == 1 && fp_down(es[0]->ty, t))) return nullptr;
    if (t->kind == TypeKind::Ref) {
        if (es.empty()) return nullptr;
        Expr* r = nullptr;
        if (es.size() == 1 && softly([&] { return (r = probe_copy_init(t, es[0], true)) != nullptr; }, true)) return r;
        if (Expr* c = es.size() == 1 && es[0]->ty->is_class() ? ref_user_conversion(es[0], t, true) : nullptr) return c;
        Type* u = Types::pointee(t);
        bool binds = t->rref || ((ref_cv(t) & Type::cv_const) && !(ref_cv(t) & Type::cv_volatile));
        if (!binds || !u->is_struct() || (es.size() == 1 && unref(es[0]->ty)->is_class())) return nullptr;
        complete_lazy(u);
        return aggregate_class(u->sd) ? probe_direct_init(Types::unqual(u), es) : nullptr;
    }
    if (t->kind == TypeKind::Array) {
        if (t->count < 0 || i64(es.size()) > t->count) return nullptr;
        Expr* r = int_lit(0, int_type);
        for (Expr* e : es)
            if (!probe_copy_init(t->base, e)) return nullptr;
        Vec<Expr*> none;
        return i64(es.size()) == t->count || probe_direct_init(t->base, none) ? r : nullptr;
    }
    if (t->is_owning() && !es.empty()) {
        return comma(owning_ctor(new_temp(t, SrcLoc{}), es, SrcLoc{}), lvalue_of(t));
    }
#if FTLC_CUDA
    if (t->is_struct() && !is_i128(t)) {
#else
    if (t->is_struct()) {
#endif
        if (dtor_unusable(t) || first_pure(t)) return nullptr;
        Expr* obj = lvalue_of(t);
        if (es.empty() && !t->is_class()) return obj;
        if (es.empty() && default_ctor_deleted(Types::unqual(t))) return nullptr;
        if (!es.empty() && deleted_ctor_classes_.contains(t->sd) && !has_member_templates_in(t)) {
            Vec<Func*> all, dels;
            for (Func* m : t->sd->methods)
                if (m->is_ctor) all.push_back(m);
            if (auto it = all.empty() ? deleted_fns_.end() : deleted_fns_.find(all[0]->method); it != deleted_fns_.end())
                for (Func* d : it->second)
                    if (d->is_ctor && d->cls && d->cls->is_struct() && d->cls->sd == t->sd) dels.push_back(d);
            if (!dels.empty()) {
                all.insert(all.begin(), dels.begin(), dels.end());
                Vec<Expr*> a{obj};
                a.insert(a.end(), es.begin(), es.end());
                Func* g = nullptr;
                in_deleted_check_ = true;
                bool picked = softly([&] { return (g = pick_overload(all, a, SrcLoc{}, nullptr, 0)) != nullptr; });
                in_deleted_check_ = false;
                if (picked && contains(dels, g)) return nullptr;
            }
        }
        last_ctor_ = nullptr;
        Expr* r = construct(t, obj, es, SrcLoc{});
        if (last_ctor_ && last_ctor_->cls && last_ctor_->cls->sd == t->sd) check_func_access(t, last_ctor_, SrcLoc{});
#if FTLC_CUDA
        if (!r && !es.empty() && diag_cxx_std() >= 2020 && !t->sd->is_closure && !has_user_ctor(t)
            && !deleted_ctor_classes_.contains(t->sd))
#else
        if (!r && !es.empty() && !t->sd->is_closure && !has_user_ctor(t) && !deleted_ctor_classes_.contains(t->sd))
#endif
            r = aggregate_init(obj, paren_list(es, SrcLoc{}));
        return r;
    }
    if (es.empty()) return int_lit(0, int_type);
    if (es.size() == 1 && t->kind == TypeKind::Bool && es[0]->ty->nullp) return es[0];
    return es.size() == 1 ? probe_copy_init(t, es[0], true) : nullptr;
}

bool Parser::probe_constructible(Type* t, ListRef<Type*> args, bool* nx) {
    if (t->kind == TypeKind::Array && t->count > 0 && args.empty()) return probe_constructible(t->elem(), args, nx);
    Vec<Type*> ts{t};
    ts.insert(ts.end(), args.begin(), args.end());
    bool ok = trait_probe('c', ts, [&] {
        Vec<Expr*> es;
        for (Type* a : args) es.push_back(declval_expr(a));
        return probe_direct_init(t, es);
    }, nx);
    if (nx && *nx && t->kind != TypeKind::Ref && t->elem()->is_struct() && dtor_may_throw(t->elem(), true)) *nx = false;
    if (nx && *nx && t->is_owning() && !args.empty()
        && (args.size() > 1 || Types::unqual(unref(args[0])) != Types::unqual(t) || (args[0]->kind == TypeKind::Ref && !args[0]->rref)))
        *nx = false;
    bool moves = args.size() == 1 && (args[0]->kind != TypeKind::Ref || args[0]->rref)
        && !((ref_cv(args[0]) | unref(args[0])->cv) & Type::cv_const);
    if (nx != nullptr && ok && moves && t->is_class() && unref(args[0])->is_struct() && unref(args[0])->sd == t->sd
        && any_of(t->sd->member_templates, [](const TemplateDef* m) { return m->is_ctor && !m->runtime; })
        && any_of(t->sd->methods, [&](const Func* m) {
               return !m->implicit && special_member_kind(t->sd, m) == SpecialMember::CopyCtor;
           })
        && none_of(t->sd->methods, [&](const Func* m) { return special_member_kind(t->sd, m) == SpecialMember::MoveCtor; }))
        return ok;
    if (nx && *nx && ok && args.size() == 1 && t->is_struct() && unref(args[0])->is_struct() && unref(args[0])->sd == t->sd)
        *nx = nothrow_special(Types::unqual(t), args[0]->kind == TypeKind::Ref && !args[0]->rref ? 1
                                              : (ref_cv(args[0]) | unref(args[0])->cv) & Type::cv_const ? 1 : 2);
    return ok;
}

bool Parser::probe_convertible(Type* from, Type* to, bool* nx) {
    if (unref(from)->kind == TypeKind::Void || unref(to)->kind == TypeKind::Void) {
        if (nx) *nx = true;
        return from->kind == TypeKind::Void && to->kind == TypeKind::Void;
    }
    return trait_probe('v', {from, to}, [&] { return probe_copy_init(to, declval_expr(from)); }, nx);
}

bool Parser::probe_assignable(Type* t, Type* u, bool* nx) {
    if (t->kind == TypeKind::Void || u->kind == TypeKind::Void || is_rt_scalar(t)) return false;
    if (Type* x = unref(t); x->is_struct()) complete_lazy(x);
#if FTLC_CUDA
    return trait_probe('a', {t, u}, [&]() -> Expr* {
#else
    return trait_probe('a', {t, u}, [&] {
#endif
        Expr* l = declval_expr(t);
        check_read_only(l);
#if FTLC_CUDA
        if (Type* x = Types::unqual(unref(t)); (x->is_scalar() || x->mem_of) && !probe_copy_init(x, declval_expr(u)))
            return nullptr;
#endif
        return assign_expr(l, declval_expr(u), SrcLoc{});
    }, nx);
}

int Parser::probe_trait(StringView base, ListRef<Type*> ts) {
    bool nothrow = base.starts_with("is_nothrow_");
    StringView b = nothrow ? base.substr(11) : base.substr(3);
    Type* t = ts[0];
    auto refd = [&](bool rv, u8 cv) -> Type* {
        if (t->kind == TypeKind::Void || t->kind == TypeKind::Func) return t->kind == TypeKind::Func && !rv && !cv ? Types::ref(t) : nullptr;
        if (t->kind == TypeKind::Ref) return t;
        Type* r = ref_cv(t, cv);
        r->rref = rv;
        return r;
    };
    bool nx = false, *pnx = nothrow ? &nx : nullptr;
    int r = -1;
    if (b == "constructible") r = probe_constructible(t, Vec<Type*>(ts.begin() + 1, ts.end()), pnx);
    else if (b == "default_constructible") r = probe_constructible(t, {}, pnx);
    else if (b == "copy_constructible" || b == "move_constructible") {
        Type* a = b == "copy_constructible" ? refd(false, Type::cv_const) : refd(true, 0);
        if (a && a == t && b == "copy_constructible") a = ref_cv(unref(t), ref_cv(t));
        r = a && probe_constructible(t, {a}, pnx);
    } else if (b == "convertible" && ts.size() == 2) r = probe_convertible(t, ts[1], pnx);
    else if (b == "assignable" && ts.size() == 2) r = probe_assignable(t, ts[1], pnx);
    else if (b == "copy_assignable" || b == "move_assignable") {
        Type* l = refd(false, 0);
        if (l && l->kind == TypeKind::Ref && l->rref) l = ref_cv(unref(t), ref_cv(t));
        Type* a = b == "copy_assignable" ? refd(false, Type::cv_const) : refd(true, 0);
        if (a && a == t && b == "copy_assignable") a = ref_cv(unref(t), ref_cv(t));
        r = l && a && probe_assignable(l, a, pnx);
    }
    if (r == 1 && nothrow) r = nx;
    return r;
}

bool Parser::dtor_unusable(Type* x) {
    if (!x->sd->dtor_hidden) return false;
    if (!x->sd->dtor || !x->sd->dtor->access) return true;
    if (!trait_in_context_ && !(fn_ == trait_fn_ && probe_ctx_.own)) return ++access_asked_, true;
    return !softly([&] {
        check_func_access(x, x->sd->dtor, SrcLoc{});
        return true;
    });
}

bool Parser::type_trait_name(StringView base) {
    //@names-reported
    static constexpr StringView traits[] = {"is_same", "is_integral", "is_floating_point", "is_arithmetic", "is_pointer",
        "is_class", "is_signed", "is_unsigned", "is_void", "is_enum", "is_reference", "is_array", "is_const",
        "is_fundamental", "is_scalar", "is_lvalue_reference", "is_rvalue_reference", "is_base_of", "is_convertible",
        "is_trivially_copyable", "is_trivially_copy_constructible", "is_trivially_move_constructible",
        "is_trivially_copy_assignable", "is_trivially_move_assignable", "is_trivial", "is_trivially_destructible",
        "is_trivially_default_constructible", "is_trivially_relocatable", "is_nothrow_move_constructible",
        "is_nothrow_copy_constructible", "is_nothrow_default_constructible", "is_nothrow_destructible",
        "is_nothrow_move_assignable", "is_nothrow_copy_assignable", "is_nothrow_constructible",
        "is_nothrow_assignable", "is_nothrow_convertible",
        "is_default_constructible", "is_copy_constructible", "is_move_constructible",
        "is_destructible", "is_copy_assignable", "is_move_assignable", "is_empty", "is_polymorphic", "is_union",
        "is_object", "is_member_pointer", "is_member_object_pointer", "is_member_function_pointer", "is_function",
        "is_standard_layout", "is_final", "is_abstract", "is_null_pointer", "is_compound", "is_bounded_array",
        "is_unbounded_array", "is_volatile", "has_unique_object_representations", "has_virtual_destructor",
        "is_aggregate", "is_assignable", "is_constructible", "is_scoped_enum", "is_layout_compatible",
        "is_implicit_lifetime", "__ftl_zero_default", "__ftl_conv_xref"};
    //@end
    return contains(traits, base);
}

Expr* Parser::type_trait(StringView name, SrcLoc loc, bool known_only) {
    bool v = name.ends_with("_v");
    StringView base = v ? name.substr(0, name.size() - 2) : name;
    if (!type_trait_name(base)) return nullptr;
    usize start = pos_;
    next();
    expect(Tok::Lt);
    Scratch<Type*> type_buf(type_scratch_);
    Vec<Type*>& ts = type_buf.v;
    do {
        if (Vec<TArg> pv; expand_pattern_arg(pv)) {
            for (const TArg& a : pv) ts.push_back(a.ty);
            continue;
        }
        bool sv_targ = exchange(in_type_arg_, true);
        bool sv_lazy = exchange(decl_types_lazy_, decl_types_lazy_ || !in_runtime());
        Type* x = type_name();
        decl_types_lazy_ = sv_lazy, in_type_arg_ = sv_targ;
        if (Type* y = x && x->kind == TypeKind::Ref ? x->base : x; y && base != "is_same" && base != "is_const" && base != "is_volatile") {
            complete_lazy(y->kind == TypeKind::Array ? y->elem() : y);
            if (y->mem_of) complete_lazy(y->mem_of);
        }
        accept(Tok::Ellipsis);
        if (is_arg_pack(x))
            for (Type* e : x->params) ts.push_back(e);
        else ts.push_back(x);
    } while (accept(Tok::Comma));
    close_angle();
    if (ts.empty()) fatal(loc, "type trait needs a type argument");
    if (!v) {
        if (accept(Tok::ColonColon)) {
            if (!is_ident(S_value)) fatal(loc, "expected 'value' after '::'");
            next();
        } else if (is(Tok::LParen) || is(Tok::LBrace)) {
            Tok close = is(Tok::LParen) ? Tok::RParen : Tok::RBrace;
            next();
            expect(close);
        }
    }
    for (Type* x : ts)
#if FTLC_CUDA
        if (is_dependent(x)) {
            if (known_only) return pos_ = start, peek_lim_ = 0, nullptr;
            if (in_pattern_) return dependent_value_ref(loc);
            tree_lossy_ = true;
            return int_lit(0, bool_type, loc);
        }
#else
        if (is_dependent(x))
            return known_only ? (pos_ = start, peek_lim_ = 0, nullptr) : (tree_lossy_ = true, int_lit(0, bool_type, loc));
#endif
    Expr* r = int_lit(trait_value(base, ts), bool_type, loc);
    if (!v || in_runtime()) return r;
    vtmpl_const_key_ = name;
    for (Type* x : ts) type_key_to(x, vtmpl_const_key_ += ',');
    return vtmpl_const_expr_ = r;
}

bool Parser::trait_value(StringView base, ListRef<Type*> ts) {
    if (int p = probe_trait(base, ts); p >= 0) return p;
    Type* t = ts[0];
    if (base == "__ftl_zero_default") return t->is_struct() && (complete_lazy(t), zero_default_ctor(t));
    if (base == "__ftl_conv_xref") {
        Type* b = Types::unqual(unref(t));
        Func* m = ts.size() == 2 && unref(ts[1])->is_class() && b->is_class() ? conv_op_to(declval_of(ts[1]), b, false) : nullptr;
        return m && m->ty->base->kind == TypeKind::Ref && m->ty->base->rref;
    }
    Type* u = unref(t);
    bool r = false;
    if (base == "is_same")
        r = ts.size() == 2 && same_type_exact(ts[0], ts[1]);
    else if (t->is_enum && (base == "is_integral" || base == "is_arithmetic" || base == "is_fundamental"
                            || base == "is_signed" || base == "is_unsigned"))
        r = false;
    else if (is_i128(t) && (base == "is_integral" || base == "is_arithmetic" || base == "is_fundamental" || base == "is_scalar"
                          || base == "is_signed" || base == "is_unsigned" || base == "is_compound"))
        r = base == "is_signed" ? !i128_unsigned(t) : base == "is_unsigned" ? i128_unsigned(t) : base != "is_compound";
    else if (base == "is_integral")
        r = t->is_integer() && !t->mem_of;
    else if (is_sf(t) && (base == "is_floating_point" || base == "is_arithmetic" || base == "is_fundamental"
                          || base == "is_scalar" || base == "is_signed" || base == "is_class" || base == "is_compound"))
        r = base != "is_class" && base != "is_compound";
    else if (base == "is_floating_point") r = t->kind == TypeKind::Double || t->kind == TypeKind::Float;
    else if (base == "is_arithmetic" || base == "is_fundamental")
        r = (t->is_arith() && !t->mem_of) || (base == "is_fundamental" && (t->kind == TypeKind::Void || t->nullp));
    else if (base == "is_scalar") r = t->is_scalar();
    else if (base == "is_pointer") r = t->kind == TypeKind::Ptr && !t->nullp && !t->mem_of;
    else if (base == "is_null_pointer") r = t->nullp;
    else if (base == "is_class")
        r = t->is_struct() && !t->sd->is_union && !is_i128(t) && !is_cplx(t);
    else if (base == "is_scoped_enum")
        r = scoped_enum(Types::unqual(t));
    else if (base == "is_layout_compatible") {
        Function<bool(Type*, Type*)> compat = [&](Type* x, Type* y) -> bool {
            if (same_type(Types::unqual(x), Types::unqual(y))) return true;
            if (x->is_enum && y->is_enum) return x->kind == y->kind && x->is_unsigned() == y->is_unsigned();
            if (!x->is_class() || !y->is_class()) return false;
            complete_lazy(x);
            complete_lazy(y);
            const StructDef *a = x->sd, *b = y->sd;
            if (a->is_union != b->is_union || a->polymorphic || b->polymorphic || !a->bases.empty() || !b->bases.empty()
                || !a->vbases.empty() || !b->vbases.empty() || a->fields.size() != b->fields.size())
                return false;
            auto same = [&](usize i, usize j) {
                return a->fields[i].bit_width == b->fields[j].bit_width && a->fields[i].align == b->fields[j].align
                    && compat(a->fields[i].ty, b->fields[j].ty);
            };
            Vec<bool> used(b->fields.size(), false);
            for (usize i = 0; i < a->fields.size(); ++i) {
                usize j = a->is_union ? 0 : i;
                while (a->is_union && j < used.size() && (used[j] || !same(i, j))) ++j;
                if (j == used.size() || !same(i, j)) return false;
                used[j] = true;
            }
            return true;
        };
        r = ts.size() == 2 && ts[0]->kind != TypeKind::Ref && ts[1]->kind != TypeKind::Ref && compat(ts[0], ts[1]);
    } else if (base == "is_signed") r = t->is_arith() && !t->mem_of && !t->is_unsigned() && t->kind != TypeKind::Bool;
    else if (base == "is_unsigned") r = t->is_integer() && !t->mem_of && (t->is_unsigned() || t->kind == TypeKind::Bool);
    else if (base.contains("constructible") && t->is_struct() && (first_pure(t) || dtor_unusable(t)))
        r = false;
    else if (t->kind == TypeKind::Array
             && (base.contains("copy_constructible") || base.contains("move_constructible")
                 || base.contains("copy_assignable") || base.contains("move_assignable")))
        r = false;
    else if (base == "is_void") r = t->kind == TypeKind::Void;
    else if (base == "is_enum") r = t->is_enum;
    else if (base == "is_reference") r = t->kind == TypeKind::Ref;
    else if (base == "is_lvalue_reference") r = t->kind == TypeKind::Ref && !t->rref;
    else if (base == "is_rvalue_reference") r = t->kind == TypeKind::Ref && t->rref;
    else if (base == "is_array") r = t->kind == TypeKind::Array && t->count != 0;
    else if (base == "is_base_of")
        r = ts.size() == 2 && (complete_lazy(ts[1]), true)
            && ((ts[0]->is_struct() && ts[1]->is_struct() && !is_rt_scalar(ts[0]) && !ts[0]->sd->is_union
                 && !ts[1]->sd->is_union
                 && (ts[0]->sd == ts[1]->sd || is_base_of(ts[0], ts[1], nullptr)
                     || (ts[0]->is_owning() && lib_base_type(ts[1]) && lib_base_type(ts[1])->sd == ts[0]->sd))));
    else if (base == "is_trivially_relocatable") {
        Type* x = u->elem();
        r = t->kind != TypeKind::Ref && x->kind != TypeKind::Void && x->kind != TypeKind::Func && !observable_reloc(x);
    } else if (base.starts_with("is_trivially") || base == "is_trivial") {
        Type* x = u->elem();
        bool dtor_free = trivially_destructible(x);
        int which = base == "is_trivially_copy_constructible"   ? 1
                    : base == "is_trivially_move_constructible" ? 2
                    : base == "is_trivially_copy_assignable"    ? 3
                    : base == "is_trivially_move_assignable"    ? 4
                                                                : 0;
        bool copy_ok = (which ? trivial_special_type(x, which) : trivial_copy_type(x)) && x->kind != TypeKind::Func
                       && x->kind != TypeKind::Void && t->kind != TypeKind::Ref;
        bool ctor = which == 1 || which == 2;
        if (base == "is_trivially_destructible")
            r = (dtor_free || t->kind == TypeKind::Ref) && trait_value("is_destructible", {t});
        else if (base == "is_trivially_default_constructible")
            r = trivially_default_constructible(t) && trait_value("is_default_constructible", {t});
        else if (base == "is_trivial")
            r = copy_ok && dtor_free && trivially_default_constructible(t, diag_cxx_std() < 2011);
        else if (ctor && t->kind == TypeKind::Ref) r = which == 2 || !t->rref;
        else if (base.ends_with("_assignable") && t->kind == TypeKind::Ref)
            r = trivial_copy_type(x) && x->kind != TypeKind::Func && u->kind != TypeKind::Array
                && !((t->pcv | x->cv) & Type::cv_const);
        else if (base.ends_with("_assignable") && (t->cv & Type::cv_const)) r = false;
        else r = copy_ok && (dtor_free || which >= 3);
        bool via = false;
#if !FTLC_CUDA
        if (r && x->is_struct() && which == 1) r = !deleted_copy_in(x, true, &via) && !special_deleted(x, true, false);
        else if (r && x->is_struct() && which == 3) r = !deleted_copy_in(x, false, &via);
        else if (r && x->is_struct() && which == 2) r = !x->sd->sm.del(SmMoveCtor);
#endif
#if FTLC_CUDA
        if (!r || !x->is_struct() || (ctor && t->kind == TypeKind::Ref)) {}
        else if (ctor && (t->cv & Type::cv_volatile))
            r = trait_value(which == 1 ? "is_copy_constructible" : "is_move_constructible", {t});
        else if (which == 1) r = !deleted_copy_in(x, true, &via) && !special_deleted(x, true, false);
        else if (which == 3) r = !deleted_copy_in(x, false, &via);
        else if (which == 2) r = !x->sd->sm.del(SmMoveCtor);
#endif
        if (r && x->is_struct() && (which == 3 || which == 4))
            r = trait_value(which == 3 ? "is_copy_assignable" : "is_move_assignable", {t});
    } else if (base == "is_nothrow_destructible" || base == "is_destructible" || base == "is_standard_layout") {
        r = t->kind != TypeKind::Void && t->kind != TypeKind::Func;
        if (base == "is_standard_layout" && t->kind == TypeKind::Ref) r = false;
        Type* x = u->elem();
        if ((base == "is_destructible" || base == "is_nothrow_destructible") && t->kind != TypeKind::Ref
            && ((x->is_struct() && dtor_unusable(x))
                || (t->kind == TypeKind::Array && t->count == Type::unknown_count)))
            r = false;
        if (base == "is_nothrow_destructible" && r && t->kind != TypeKind::Ref && dtor_may_throw(x, true))
            r = false;
        if (base == "is_standard_layout" && r && x->is_struct()) {
            const StructDef* sd = x->sd;
            r = !sd->polymorphic && sd->vbases.empty();
            if (r && sd->user_class && sd->fields.size() > 1) {
                auto access = [&](u32 name) -> u8 {
                    for (auto& [n, a] : sd->nonpub)
                        if (n == name) return a;
                    return 0;
                };
                u8 first = access(sd->fields[0].name);
                for (const Field& f : sd->fields)
                    if (access(f.name) != first) r = false;
            }
            if (r && sd->user_class) {
                for (const Field& f : sd->fields) {
                    Type* ft = f.ty->elem();
                    if (ft->kind == TypeKind::Ref) r = false;
                    else if (r && ft->is_struct() && ft->sd != sd && ft->sd->user_class)
                        r = trait_value("is_standard_layout", {ft});
                }
                for (const BaseSpec& bs : sd->bases)
                    if (r && bs.ty->is_struct() && bs.ty->sd->user_class)
                        r = trait_value("is_standard_layout", {bs.ty});
            }
            if (r && sd->fields.size() > 1 && lib_base_type(x)) r = false;
            if (r && !sd->fields.empty() && !sd->bases.empty()) {
                Type* f0 = sd->fields[0].ty->elem();
                r = !(f0->is_struct() && f0->sd != sd && is_base_of(f0, x, nullptr));
            }
            if (r && !sd->bases.empty()) {
                int with_fields = 0;
                Function<void(const StructDef*)> count = [&](const StructDef* c) {
                    with_fields += !c->fields.empty();
                    for (const BaseSpec& bs : c->bases)
                        if (bs.ty->is_struct() && bs.ty->sd) count(bs.ty->sd);
                };
                count(sd);
                r = with_fields <= 1;
            }
        }
    } else if (base == "is_empty") {
        struct E {
            static bool empty(StructDef* sd) {
                if (sd->polymorphic) return false;
                for (const auto& [i, w] : sd->unnamed_bits)
                    if (w) return false;
                for (const Field& f : sd->fields)
                    if (!f.zero_size) return false;
                return std::ranges::all_of(sd->bases, [](const BaseSpec& b) { return empty(b.ty->sd); });
            }
        };
        r = t->is_struct() && !t->sd->is_union && E::empty(t->sd);
    } else if (base == "is_polymorphic") r = t->is_struct() && t->sd->virtual_fns;
    else if (base == "has_virtual_destructor") {
        Function<bool(const StructDef*)> vd = [&](const StructDef* c) {
            if (c->dtor && c->dtor->is_virtual) return true;
            for (const BaseSpec& b : c->bases)
                if (b.ty->is_struct() && b.ty->sd && vd(b.ty->sd)) return true;
            return false;
        };
        r = t->is_struct() && t->sd->polymorphic && vd(t->sd);
    }
    else if (base == "is_union") r = t->is_struct() && t->sd->is_union;
    else if (base == "is_object")
        r = t->kind != TypeKind::Ref && t->kind != TypeKind::Func && t->kind != TypeKind::Void;
    else if (base == "is_member_pointer") r = t->mem_of != nullptr;
    else if (base == "is_member_object_pointer") r = t->mem_of != nullptr && t->kind != TypeKind::Ptr;
    else if (base == "is_member_function_pointer") r = t->mem_of != nullptr && t->kind == TypeKind::Ptr;
    else if (base == "is_function") r = t->kind == TypeKind::Func;
    else if (base == "is_const" || base == "is_volatile") {
        Type* x = t->elem();
        r = x->cv & (base == "is_const" ? Type::cv_const : Type::cv_volatile);
    } else if (base == "is_final") r = t->is_struct() && t->sd->is_final;
    else if (base == "is_abstract") r = t->is_struct() && first_pure(t);
    else if (base == "is_compound")
        r = !((t->is_arith() && !t->is_enum && !t->mem_of) || t->kind == TypeKind::Void || t->nullp);
    else if (base == "is_bounded_array") r = t->kind == TypeKind::Array && t->count >= 0;
    else if (base == "is_unbounded_array") r = t->kind == TypeKind::Array && t->count < 0;
    else if (base == "has_unique_object_representations")
        r = unique_object_reps(t, 0);
    else if (base == "is_aggregate") {
        r = t->kind == TypeKind::Array;
        if (t->is_struct() && !is_rt_scalar(t)) {
            complete_lazy(t);
            r = aggregate_class(t->sd) && !is_init_list(t);
        }
    } else if (base == "is_implicit_lifetime") {
        r = t->kind == TypeKind::Array || (t->kind != TypeKind::Ref && trait_value("is_scalar", ts));
        if (!r && t->is_class()) {
            complete_lazy(t);
            const Func* d = t->sd->dtor;
            r = (aggregate_class(t->sd) && (!d || d->implicit || d->defaulted))
                || (trivially_destructible(t) && !t->sd->dtor_hidden
                    && (trait_value("is_trivially_default_constructible", ts)
                        || trait_value("is_trivially_copy_constructible", ts)
                        || trait_value("is_trivially_move_constructible", ts)));
        }
    }
    return r;
}

bool Parser::aggregate_class(const StructDef* sd) {
#if FTLC_CUDA
    const bool defaults_allowed = diag_cxx_std() < 2020 || (Cuda::on() && !diag_cxx_std_given());
#endif
    bool r = !sd->polymorphic && !sd->hidden_fields && !sd->inherit_ctors && !sd->is_closure
#if FTLC_CUDA
        && (defaults_allowed || !deleted_ctor_classes_.contains(sd)) && !(sd->sm.constraint & SmCtor);
    for (Func* m : sd->methods) r &= !m->is_ctor || (defaults_allowed && m->defaulted && !m->is_explicit);
#else
        && !deleted_ctor_classes_.contains(sd) && !(sd->sm.constraint & SmCtor);
    for (Func* m : sd->methods) r &= !m->is_ctor;
#endif
    for (TemplateDef* td : sd->member_templates) r &= !td->is_ctor;
    for (const BaseSpec& b : sd->bases) r &= b.is_public && !b.is_virtual;
    return r;
}

Expr* Parser::gnu_type_trait(StringView name, SrcLoc loc) {
#if FTLC_CUDA
    if (name == "__is_ftl_device_callable") return device_callable(loc);
#endif
    if (!gnu_type_trait_name(name)) return nullptr;
    StringView base = name == "__builtin_is_implicit_lifetime" ? "is_implicit_lifetime" : name.substr(2);
    next();
    expect(Tok::LParen);
    Vec<Type*> ts;
#if FTLC_CUDA
    bool sv_lazy = exchange(decl_types_lazy_, decl_types_lazy_ || (base.starts_with("is_same") && !in_runtime()));
#endif
    if (!is(Tok::RParen)) do {
            if (Vec<TArg> pv; expand_pattern_arg(pv, false, nullptr, true)) {
                for (const TArg& a : pv) ts.push_back(a.ty);
                accept(Tok::Ellipsis);
                continue;
            }
            Type* x = type_name();
            accept(Tok::Ellipsis);
            if (is_arg_pack(x))
                for (Type* e : x->params) ts.push_back(e);
            else ts.push_back(x);
        } while (accept(Tok::Comma));
#if FTLC_CUDA
    decl_types_lazy_ = sv_lazy;
#endif
    expect(Tok::RParen);
    if (ts.empty()) fatal(loc, "type trait needs a type argument");
    for (Type* x : ts)
#if FTLC_CUDA
        if (is_dependent(x)) return in_pattern_ ? dependent_value_ref(loc) : int_lit(0, bool_type, loc);
#else
        if (is_dependent(x)) return int_lit(0, bool_type, loc);
#endif
    trait_in_context_ = !in_runtime();
    if (Type* c = Types::unqual(ts[0]); base.contains("constructible") && c->is_struct() && !c->sd->complete
        && !c->sd->lazy && trait_in_context_)
        fatal(loc, "invalid use of incomplete type '{}'", Types::display(c));
    if (base == "is_same_as") base = "is_same";
    else if (base == "is_convertible_to") base = "is_convertible";
    if (base == "is_same") return int_lit(ts.size() == 2 && same_type_exact(ts[0], ts[1]), bool_type, loc);
    auto trivially_from = [&](bool ctor) {
        Type *to = ts[0], *from = ts[1];
        Expr* e = nullptr;
        softly([&] {
            Vec<Expr*> es;
            for (usize i = 1; i < ts.size(); ++i) es.push_back(declval_expr(ts[i]));
            return (e = ctor ? probe_direct_init(to, es) : assign_expr(declval_expr(to), es[0], SrcLoc{})) != nullptr;
        });
        static const u32 sink = interner().intern("__ftl_trait_sink");
        Function<bool(Expr*)> plain = [&](Expr* x) {
            if (!x) return true;
            Func* f = x->kind == ExprKind::Call ? x->fn : nullptr;
            bool special = f && (f->is_ctor || f->default_assign || f->method == S_dtor);
            if (f && f->name != sink && !f->c_runtime && (f->tmpl_inst || (f->loc.line && !f->defaulted) || !special))
                return false;
            return plain(x->a) && (x->kind == ExprKind::Call || plain(x->b))
                && plain(x->third()) && std::ranges::all_of(x->args(), plain);
        };
        Type *a = Types::unqual(unref(from)), *t = Types::unqual(unref(to));
        auto cls = [&](Type* x) { return x->is_class() && !is_rt_scalar(x); };
        if (!e || !plain(e) || (cls(a) && !cls(t))) return false;
        if (ctor && to->kind == TypeKind::Ref) return true;
        if (!t->is_struct()) return true;
        bool copy = (from->kind == TypeKind::Ref && !from->rref) || ((ref_cv(from) | unref(from)->cv) & Type::cv_const);
        if (ts.size() == 2 && a->is_struct() && (a->sd == t->sd || is_base_of(t, a, nullptr)))
            return trait_value(ctor ? copy ? "is_trivially_copy_constructible" : "is_trivially_move_constructible"
                                    : copy ? "is_trivially_copy_assignable" : "is_trivially_move_assignable", {t});
        return trait_value("is_trivially_copyable", {t});
    };
    if (base == "is_trivially_assignable" && ts.size() == 2)
        return int_lit(trait_value("is_assignable", ts) && trivially_from(false), bool_type, loc);
    if (base == "is_trivially_constructible" && ts.size() >= 2)
        return int_lit(trait_value("is_constructible", ts) && trivially_from(true), bool_type, loc);
    if (base == "is_trivially_constructible") base = "is_trivially_default_constructible";
    if ((!base.starts_with("has_") || base == "has_unique_object_representations") && base != "is_pod" && base != "is_literal_type")
        return int_lit(trait_value(base, ts), bool_type, loc);
    Type* t = ts[0];
    if (base == "has_virtual_destructor") return int_lit(trait_value(base, ts), bool_type, loc);
    Type* x = t->elem();
    bool ref = x->kind == TypeKind::Ref, cls = x->is_struct();
    if (cls) complete_lazy(x);
    auto one = [&](const char* trait, Type* y) { return trait_value(trait, {y}); };
    auto trivial = [&](Type* y) {
        return !ref && y->kind != TypeKind::Void && y->kind != TypeKind::Func && (y->is_scalar() || one("is_trivial", y));
    };
    auto user_copy = [&](Type* y, bool assign) {
        int saw = 0;
        for (Func* m : y->sd->methods.all()) {
            if (assign ? m->is_ctor || m->method != S_assign : !m->is_ctor) continue;
            if (m->ty->params.size() < m->hidden + 1) continue;
            Type* p = m->ty->params[m->hidden];
            bool by_ref = p->kind == TypeKind::Ref && !p->rref;
            Type* q = by_ref ? p->base : p;
            if (!q->is_struct() || q->sd != y->sd || (!by_ref && !assign)) continue;
            if (p->kind == TypeKind::Ref && p->rref) continue;
            if (!m->defaults_from(1)) continue;
            saw = max(saw, m->is_noexcept ? 1 : 2);
        }
        return saw;
    };
    bool via = false;
    auto trivial_copy_ctor = [&](Type* y) { return trivial_copy_type(y) && !deleted_copy_in(y, true, &via); };
    auto trivial_assign = [&](Type* y) { return trivial_copy_type(y) && !deleted_copy_in(y, false, &via); };
    bool r = false;
    if (base == "is_pod")
        r = x->kind != TypeKind::Void && x->kind != TypeKind::Func && !ref
            && (x->is_scalar() || (one("is_trivial", x) && one("is_standard_layout", x)));
    else if (base == "is_literal_type")
        r = !cls || (one("is_trivially_destructible", x)
                     && (one("is_aggregate", x) || x->sd->is_closure || any_of(x->sd->methods.vec, [&](const Func* m) {
                             SpecialMember k = m->is_ctor && m->constexpr_kind ? special_member_kind(x->sd, m) : SpecialMember::CopyCtor;
                             return k != SpecialMember::CopyCtor && k != SpecialMember::MoveCtor;
                         })));
    else if (base == "has_trivial_assign")
        r = !ref && !(x->cv & Type::cv_const) && (trivial(x) || (cls && trivial_assign(x)));
    else if (base == "has_trivial_constructor")
        r = trivial(x) || (cls && one("is_trivially_default_constructible", x));
    else if (base == "has_trivial_copy")
        r = trivial(x) || ref || (cls && trivial_copy_ctor(x));
    else if (base == "has_trivial_destructor")
        r = trivial(x) || ref || (cls && one("is_trivially_destructible", x));
    else if (base == "has_nothrow_assign") {
        r = !ref && !(x->cv & Type::cv_const)
            && (trivial(x) || (cls && trivial_assign(x)));
        if (!r && cls && !(x->cv & Type::cv_const)) {
            int u = user_copy(x, true);
            r = u ? u == 1 : one("is_nothrow_copy_assignable", x);
        }
    } else if (base == "has_nothrow_copy") {
        r = trivial(x) || ref || (cls && trivial_copy_ctor(x));
        if (!r && cls) {
            int u = user_copy(x, false);
            r = u ? u == 1 : one("is_nothrow_copy_constructible", x);
        }
    } else if (base == "has_nothrow_constructor") {
        r = trivial(x) || (cls && one("is_trivially_default_constructible", x));
        if (!r && cls) r = one("is_nothrow_default_constructible", x);
    }
    return int_lit(r, bool_type, loc);
}

Expr* Parser::member_pointer_trait(StringView name, SrcLoc loc) {
    bool corr = name == "__builtin_is_corresponding_member";
    next();
    Vec<Expr*> a = parse_args();
    if (a.size() != (corr ? 2u : 1u))
        fatal(loc, corr ? "__builtin_is_corresponding_member expects 2 arguments"
                        : "__builtin_is_pointer_interconvertible_with_class expects 1 argument");
    for (Expr*& e : a) e = rvalue(e);
    for (Expr* e : a)
        if (is_dependent(e->ty)) return int_lit(0, bool_type, loc);
    for (Expr* e : a)
        if (e->ty->mem_of && e->ty->kind == TypeKind::Ptr && e->ty->base && e->ty->base->kind == TypeKind::Func) {
            Expr* r = int_lit(0, bool_type, loc);
            for (Expr* x : a) r = comma(cast(x, void_type), r);
            return r;
        }
    for (Expr* e : a)
        if (!e->ty->mem_of || e->ty->kind == TypeKind::Ptr || !e->ty->mem_of->is_struct())
            fatal(e->loc, "the argument must be a pointer to a data member");
    auto value = [&](Expr* e) { return un(ExprKind::Cast, long_type, e); };
    auto std_layout = [&](Type* c) {
        complete_lazy(c);
        return trait_value("is_standard_layout", {c});
    };
    Function<const StructDef*(const StructDef*, int)> holder_in = [&](const StructDef* sd, int depth) {
        if (!sd->fields.empty() || depth > 32) return sd;
        for (const BaseSpec& b : sd->bases)
            if (b.ty->is_struct() && !b.is_virtual)
                if (const StructDef* h = holder_in(b.ty->sd, depth + 1); !h->fields.empty()) return h;
        return sd;
    };
    auto holder = [&](Type* c) { return holder_in(c->sd, 0); };
    Expr* r = int_lit(0, bool_type, loc);
    auto any = [&](Expr* c) { r = binary(ExprKind::LogOr, r, c, loc); };
    if (!corr) {
        Type* c = a[0]->ty->mem_of;
        if (!c->sd->is_union && !std_layout(c)) return comma(comma(a[0], int_lit(0, int_type, loc)), r);
        const StructDef* h = holder(c);
        const auto& fs = h->fields;
        Type* mt = Types::unqual(a[0]->ty->base);
        auto first_with = [&](auto same) -> const Field* {
            for (const Field& g : fs)
                if (same(g)) return &g;
            return nullptr;
        };
        bool can = false;
        for (const Field& f : fs) {
            if (f.bit_width || f.offset != 0 || !same_type(Types::unqual(f.ty), mt)) continue;
            bool ok = h->is_union || &f == fs.data();
            if (Type* top = f.top_anon) {
                ok = h->is_union || fs[0].top_anon == top;
                if (top->is_struct() && !top->sd->is_union)
                    ok = ok && std_layout(top) && &f == first_with([&](const Field& g) { return g.top_anon == top; });
                else if (f.anon_of && f.anon_of != top->sd && !f.anon_of->is_union)
                    ok = ok && &f == first_with([&](const Field& g) { return g.anon_of == f.anon_of; })
                        && none_of(fs, [&](const Field& g) {
                               return g.anon_of == f.anon_of && g.ty->is_struct() && !std_layout(g.ty);
                           });
            }
            can |= ok;
        }
        if (can) any(binary(ExprKind::Eq, value(a[0]), int_lit(1, long_type, loc), loc));
        return comma(comma(a[0], int_lit(0, int_type, loc)), r);
    }
    Type *c1 = a[0]->ty->mem_of, *c2 = a[1]->ty->mem_of;
    if (!std_layout(c1) || !std_layout(c2) || c1->sd->is_union || c2->sd->is_union)
        return comma(comma(a[0], a[1]), r);
    Function<bool(Type*, Type*)> compat = [&](Type* x, Type* y) -> bool {
        x = Types::unqual(x), y = Types::unqual(y);
        if (x->is_struct() && y->is_struct() && x->sd->is_union && y->sd->is_union) {
            complete_lazy(x), complete_lazy(y);
            if (x->sd->fields.size() != y->sd->fields.size() || x->align != y->align) return false;
            Vec<bool> used(y->sd->fields.size());
            for (const Field& f : x->sd->fields) {
                bool found = false;
                for (usize k = 0; k < used.size() && !found; ++k)
                    if (!used[k] && f.bit_width == y->sd->fields[k].bit_width && compat(f.ty, y->sd->fields[k].ty))
                        used[k] = found = true;
                if (!found) return false;
            }
            return true;
        }
        return trait_value("is_layout_compatible", {x, y}) && x->align == y->align;
    };
    struct Member {
        Type* ty;
        const Field* f;
    };
    auto members = [&](const StructDef* sd) {
        Vec<Member> v;
        for (usize k = 0; k < sd->fields.size(); ++k) {
            const Field& f = sd->fields[k];
            if (f.top_anon && f.top_anon->is_struct() && f.top_anon->sd->is_union) {
                if (v.empty() || v.back().f || v.back().ty != f.top_anon) v.push_back({f.top_anon, nullptr});
                continue;
            }
            v.push_back({f.ty, &f});
        }
        return v;
    };
    const StructDef *h1 = holder(c1), *h2 = holder(c2);
    Vec<Member> m1 = members(h1), m2 = members(h2);
    auto unnamed_before = [](const StructDef* sd, const Field* f) {
        Vec<u32> w;
        u32 at = u32(f - sd->fields.data());
        for (const auto& [i, bw] : sd->unnamed_bits)
            if (i == at) w.push_back(bw);
        return w;
    };
    for (usize k = 0; k < m1.size() && k < m2.size(); ++k) {
        const Field *f = m1[k].f, *g = m2[k].f;
        if (f && g && unnamed_before(h1, f) != unnamed_before(h2, g)) break;
        if (!f || !g) {
            if (f || g || !compat(m1[k].ty, m2[k].ty)) break;
            continue;
        }
        if (f->bit_width != g->bit_width || f->zero_size != g->zero_size || f->no_unique != g->no_unique
            || f->align != g->align
            || f->offset != g->offset || f->bit_offset != g->bit_offset || !compat(f->ty, g->ty))
            break;
        if (f->bit_width) continue;
        any(binary(ExprKind::LogAnd, binary(ExprKind::Eq, value(a[0]), int_lit(i64{f->offset} + 1, long_type, loc), loc),
                   binary(ExprKind::Eq, value(a[1]), int_lit(i64{g->offset} + 1, long_type, loc), loc), loc));
    }
    return r;
}

Type* Parser::partial_nttp_type(TemplateDef* ps, usize j) {
    Type* r = nullptr;
    SavedState st = save();
    split_pos_ = SIZE_MAX;
    push_floor_scope();
    cur_ns_ = ps->ns;
#if FTLC_CUDA
    cur_class_ = ps->owner && ps->owner->is_struct() ? ps->owner : nullptr, body_class_ = nullptr;
#endif
    if (ps->owner && ps->owner->is_struct()) partial_owner_scope(ps);
    bind_placeholders(ps);
    pos_ = ps->params[j].type_pos;
    bool sv = in_pattern_;
    in_pattern_ = true;
    softly([&] {
        bool sv_gt = exchange(no_gt_, true);
        DeclSpec ds = decl_spec();
        u32 name = 0;
        r = declarator(ds, &name, nullptr);
        no_gt_ = sv_gt;
        return true;
    });
    in_pattern_ = sv;
    if (ps->owner && ps->owner->is_struct()) pop_scope();
    pop_scope();
    restore(st);
    return r;
}

u64 Parser::fixed_partial_args(const TemplateDef* td, const TemplateDef* ps, const Vec<TArg>& pat) const {
    if (ps->owner || pat.size() > td->params.size() || pat.size() > 64) return 0;
    auto names_param = [&](const TemplateDef* t, u32 sym) {
        return any_of(t->params, [&](const TParamDef& p) { return p.sym == sym; });
    };
    auto known_type = [&](usize k) {
        while (toks_[k].kind == Tok::KwConst) ++k;
        Tok t = toks_[k].kind, n = toks_[k + 1].kind;
        if (n == Tok::Ident) n = toks_[k + 2].kind;
        return (n == Tok::Comma || n == Tok::Gt || n == Tok::Assign)
            && ((t >= Tok::KwInt && t <= Tok::KwFloat) || t == Tok::KwBool || (t == Tok::Ident && !names_param(td, toks_[k].sym)));
    };
    u64 fixed = 0;
    usize k = ps->args_pos + (toks_[ps->args_pos].kind == Tok::Lt);
    for (usize i = 0; i < pat.size(); ++i, ++k) {
        const TParamDef& p = td->params[i];
        if (p.is_pack || p.is_template) return fixed;
        Tok t = toks_[k].kind, end = toks_[k + 1].kind;
        if (end != Tok::Comma && end != Tok::Gt) {
            for (int d = 0; d > 0 || (toks_[k].kind != Tok::Comma && toks_[k].kind != Tok::Gt); ++k) {
                t = toks_[k].kind;
                if (t == Tok::Eof || t == Tok::Shr || t == Tok::Semi || t == Tok::LBrace) return fixed;
                d += t == Tok::Lt || t == Tok::LParen || t == Tok::LBrack ? 1 : t == Tok::Gt || t == Tok::RParen || t == Tok::RBrack ? -1 : 0;
            }
            --k;
        } else if (p.is_type) {
            const Type* pt = pat[i].ty;
            if (pt && (t == Tok::Ident ? pt->is_class() && !names_param(ps, toks_[k].sym)
                                       : t >= Tok::KwInt && t <= Tok::KwFloat && pt->is_arith()))
                fixed |= u64{1} << i;
        } else if ((t == Tok::IntLit || t == Tok::CharLit || t == Tok::KwTrue || t == Tok::KwFalse) && p.type_pos
                   && known_type(p.type_pos)) {
            fixed |= u64{1} << i;
        }
        if (toks_[++k].kind != Tok::Comma) return fixed;
    }
    return fixed;
}

const Vec<TArg>* Parser::partial_pattern(TemplateDef* td, TemplateDef* ps, usize nargs) {
    if (PartialPattern* pm = ps->pattern_memo;
        pm && pm->primary == td && pm->seq == decl_seq_ && pm->rt == in_runtime())
        return &pm->pat;
    Vec<TArg> pat;
    {
        SavedState st = save();
        split_pos_ = SIZE_MAX;
        push_floor_scope();
        cur_ns_ = ps->ns;
        cur_class_ = ps->owner && ps->owner->is_struct() ? ps->owner : nullptr, body_class_ = nullptr;
        if (ps->owner && ps->owner->is_struct()) partial_owner_scope(ps);
        bind_placeholders(ps);
        pos_ = ps->args_pos;
        bool sv = in_pattern_, sv_f = sfinae_fail_;
        in_pattern_ = true;
        pat = parse_template_arg_list(td);
        sfinae_fail_ = sv_f;
        collapse_pack(td, pat);
        if (pat.size() < nargs && pat.size() < td->params.size()) {
            Vec<TArg> full;
            if (softly([&] { return (full = template_args(td, pat)), true; }, true)) pat = std::move(full);
        }
        in_pattern_ = sv;
        if (ps->owner && ps->owner->is_struct()) pop_scope();
        pop_scope();
        restore(st);
#if !FTLC_CUDA
        bool written_decltype = false;
        for (usize k = ps->args_pos, e = angle_end(k); k < e; ++k) written_decltype |= toks_[k].kind == Tok::Ident && toks_[k].sym == S_decltype;
#endif
#if FTLC_CUDA
        bool verify = false;
        for (usize k = ps->args_pos, e = angle_end(k); k < e && !verify; ++k) {
            verify = word_at(k, S_decltype);
            if (toks_[k].kind != Tok::Ident || toks_[k + 1].kind != Tok::Lt || verify) continue;
            const Entry* a = lookup_in(qualifier_ns(k, ps->ns), toks_[k].sym);
            verify = a && a->kind == EntryKind::Template && drops_param(static_cast<const TemplateDef*>(a->p));
        }
        PartialPattern pattern{td, decl_seq_, in_runtime(), verify, std::move(pat)};
        ps->pattern_memo = arena().make<PartialPattern>(std::move(pattern));
#else
        ps->pattern_memo = arena().make<PartialPattern>(PartialPattern{td, decl_seq_, in_runtime(), written_decltype, std::move(pat)});
#endif
        ps->pattern_memo->fixed = fixed_partial_args(td, ps, ps->pattern_memo->pat);
    }
    return &ps->pattern_memo->pat;
}

bool Parser::names_type_param(const TemplateDef* ps, usize pos) const {
    while (toks_[pos].kind == Tok::KwConst) ++pos;
    if (toks_[pos].kind != Tok::Ident) return false;
    return any_of(ps->params,
                       [&](const TParamDef& q) { return q.is_type && !q.is_pack && q.sym == toks_[pos].sym; });
}

bool Parser::match_partial(TemplateDef* td, TemplateDef* ps, const Vec<TArg>& args, Vec<TArg>& result) {
    auto pack_dependent = [&](Type* x) {
        if (x->kind != TypeKind::TParam || !x->pack || x->count != Type::unknown_count) return false;
        for (Type* e : x->params)
            if (e && (is_dependent(e) || (e->kind == TypeKind::TParam && e->count >= 0)
                      || (e->ntv && e->vph == 1)
                      || (e->kind == TypeKind::Void && e->tmpl && e->tmpl->ttp_index >= 0)))
                return true;
        return false;
    };
    const Vec<TArg>& pat = *partial_pattern(td, ps, args.size());
    if (pat.size() != args.size()) return false;
    bool other_args = false;
    auto plain = [](const TArg& x) { return !x.ty && !x.tt() && !x.obj() && !x.fn() && !x.vph; };
    for (usize i = 0; i < pat.size(); ++i) {
        Type *p = pat[i].ty, *a = args[i].ty;
        other_args |= p && a && p->kind == TypeKind::Dep && p->tmpl && p->tmpl->ttp_index < 0 && !p->tmpl->runtime
            && !p->mem_of && !p->ntv && a->is_class() && a->sd
            && a->sd->tmpl != p->tmpl && (a->sd->spec_of ? a->sd->spec_of : a->sd->tmpl) != p->tmpl;
        bool fixed = i < 64 && ps->pattern_memo->fixed >> i & 1;
        other_args |= (fixed || ps->params.empty()) && plain(pat[i]) && plain(args[i]) && pat[i].value != args[i].value;
        other_args |= fixed && p && a && (a->is_arith() || a->kind == TypeKind::Struct)
            && (a->kind != p->kind || (a->kind == TypeKind::Struct && a->sd != p->sd));
    }
    if (other_args && !verify_memos()) return false;
    Deduction d(*this, ps->params.size());
    deduce_tables(ps);
    d.value_packs = &ps->value_packs, d.value_type_of = &ps->value_type_of;
    Vec<TArg>& out = d.out;
    TBound& bound = d.bound;
#if FTLC_CUDA
    bool ok = true, verify = ps->pattern_memo->verify;
#else
    bool ok = true, verify = ps->pattern_memo->written_decltype;
#endif
    for (usize i = 0; i < pat.size() && ok; ++i) {
        if (pat[i].tt()) {
            i32 j = pat[i].tt()->ttp_index;
            if (j < 0) {
                ok = pat[i].tt() == args[i].tt();
            } else {
                if (bound[j]) ok = out[j].tt() == args[i].tt();
                out[j] = args[i];
                bound[j] = true;
                ok = ok && args[i].tt();
            }
        } else if (pat[i].ty
                   && ((!is_dependent(pat[i].ty) && !pack_dependent(pat[i].ty)
                        && !(is_function_wrapper(pat[i].ty) && is_dependent(pat[i].ty->base)))
                       || (pat[i].ty->kind == TypeKind::Dep && !pat[i].ty->tmpl))) {
            verify = true;
        } else if (pat[i].ty) {
            ok = d.type(pat[i].ty, args[i].ty);
            if (const Type* x = pat[i].ty; x->kind == TypeKind::TParam && x->pack && x->count == Type::unknown_count)
                verify |= any_of(x->params, [](const Type* e) { return e && e->kind != TypeKind::TParam && !e->ntv; });
        } else if (pat[i].vph == 1) {
            usize j = value_param_index(pat[i].value);
            if (bound[j]) ok = same_value_targ(out[j], args[i]);
            out[j] = args[i];
            bound[j] = true;
            Type* vt = args[i].vty;
            if (!vt && args[i].obj() && !args[i].ref && args[i].obj()->ty->is_ptr()) vt = args[i].obj()->ty;
            bool by_auto = false;
            if (j < ps->params.size() && ps->params[j].type_pos && !td->params.empty() && !args[i].fn()) {
                usize k = min(i, td->params.size() - 1);
                by_auto = (k == i || td->params[k].is_pack) && td->params[k].type_pos
                    && toks_[td->params[k].type_pos].kind == Tok::KwAuto;
                if (!vt && !args[i].vph && by_auto) vt = int_type;
            }
            auto mentions_type_param = [&](usize q) {
                for (int d = 0; toks_[q].kind != Tok::Eof; ++q) {
                    Tok t = toks_[q].kind;
                    if (d == 0 && (t == Tok::Comma || t == Tok::Gt)) break;
                    d += t == Tok::LParen || t == Tok::Lt ? 1 : t == Tok::RParen || t == Tok::Gt ? -1 : 0;
                    if (t == Tok::Ident && any_of(ps->params, [&](const TParamDef& p) {
                            return p.is_type && p.sym == toks_[q].sym;
                        }))
                        return true;
                }
                return false;
            };
            if (by_auto && args[i].obj() && (args[i].ref || args[i].obj()->ty->kind == TypeKind::Ref))
                if (Type* pt = partial_nttp_type(ps, j); pt && pt->kind == TypeKind::Ref && !is_dependent(pt))
                    ok = ok && same_type(Types::unqual(pt->base), Types::unqual(unref(args[i].obj()->ty)));
            if (args[i].fn() && !vt && j < ps->params.size() && ps->params[j].type_pos
                && mentions_type_param(ps->params[j].type_pos)) {
                Type* pt = partial_nttp_type(ps, j);
                Type* ft = visible_func_type(args[i].fn());
                if (ft->nx && args[i].fn_throws) ft = func(ft->base, ft->params, ft->variadic);
                ok = ok && pt && d.type(pt, ptr(ft));
            } else if (args[i].fn() && !vt && j < ps->params.size() && ps->params[j].type_pos
                       && toks_[ps->params[j].type_pos].kind != Tok::KwAuto) {
                Type* pt = partial_nttp_type(ps, j);
                Type* f = pt ? unref(pt) : nullptr;
                if (f && f->is_ptr()) f = f->base;
                bool member = args[i].fn()->cls && !args[i].fn()->is_static;
                if (f && !is_dependent(pt))
                    ok = ok && (pt->mem_of ? member : !member && f->kind == TypeKind::Func
                                                         && same_type(visible_func_type(args[i].fn()), f));
            } else if (vt && j < ps->params.size() && ps->params[j].type_pos) {
                usize tp = ps->params[j].type_pos;
                if ((vt->mem_of && toks_[tp].kind != Tok::KwAuto) || names_type_param(ps, tp)) {
                    out[j].vty = vt;
                    Type* pt = partial_nttp_type(ps, j);
                    ok = ok && pt && d.type(pt, vt);
                } else if (toks_[tp].kind == Tok::KwAuto) {
                    for (usize q = tp + 1; ok && toks_[q].kind != Tok::Comma && toks_[q].kind != Tok::Gt
                                           && toks_[q].sym != ps->params[j].sym; ++q)
                        if (toks_[q].kind == Tok::Star && toks_[q - 1].kind == Tok::ColonColon) ok = vt->mem_of != nullptr;
                } else if (by_auto) {
                    Type* pt = partial_nttp_type(ps, j);
                    if (pt && pt->is_scalar() && vt->is_scalar() && !is_dependent(pt))
                        ok = ok && same_type(Types::unqual(pt), Types::unqual(vt));
                }
            }
        } else {
            verify = true;
        }
    }
    for (usize i = 0; ok && i < pat.size(); ++i)
        if (pat[i].ty && !is_dependent(pat[i].ty) && args[i].ty && same_type(pat[i].ty, args[i].ty)
            && (pat[i].ty->is_string()
                || (pat[i].ty->is_struct() && interner().name(pat[i].ty->sd->name) == "string_view")))
            for (usize j = 0; j < bound.size(); ++j)
                if (!bound[j] && ps->params[j].is_type) {
                    out[j] = {char_type, 0};
                    bound[j] = true;
                }
    for (bool b : bound) ok &= b;
    for (usize j = 0; ok && j < ps->params.size(); ++j) {
        const TParamDef& p = ps->params[j];
        if (p.is_type || p.is_template || !p.type_pos || !out[j].vty || !out[j].vty->is_integer()
            || toks_[p.type_pos].kind == Tok::KwAuto || names_type_param(ps, p.type_pos))
            continue;
        Type* pt = partial_nttp_type(ps, j);
        if (pt && pt->is_integer() && !is_dependent(pt)) ok = same_type(Types::unqual(pt), Types::unqual(out[j].vty));
    }
    verify |= d.nondeduced;
    for (usize j = 0; ok && j < ps->params.size(); ++j)
        if (!ps->params[j].is_type && !ps->params[j].is_pack) type_value_arg(ps, &ps->params[j], out[j]);
    if (ok && ps->constraints() && !check_constraints(ps, out)) ok = false;
    if (ok && verify) {
        SavedState s3 = save();
        split_pos_ = SIZE_MAX;
        push_floor_scope();
        cur_ns_ = ps->ns;
        cur_class_ = ps->owner && ps->owner->is_struct() ? ps->owner : nullptr, body_class_ = nullptr;
        if (ps->owner && ps->owner->is_struct()) partial_owner_scope(ps);
        bind_params(ps->params, out);
        pos_ = ps->args_pos;
        Vec<TArg> sub;
        ok = softly([&] {
            sub = parse_template_arg_list(td);
            collapse_pack(td, sub);
            if (sub.size() < args.size()) sub = template_args(td, std::move(sub));
            return true;
        });
        ok = ok && sub.size() == args.size();
        auto vtype = [&](const TArg& a) { return a.vty ? Types::unqual(a.vty) : int_type; };
        for (usize i = 0; ok && i < sub.size(); ++i) {
            ok = (sub[i].ty != nullptr) == (args[i].ty != nullptr) && sub[i].tt() == args[i].tt()
                && (sub[i].ty ? type_key(sub[i].ty) == type_key(args[i].ty) : same_value_targ(sub[i], args[i]));
            usize k = min(i, td->params.size() - 1);
            if (ok && !sub[i].ty && !sub[i].tt() && !sub[i].fn() && k < td->params.size()
                && (k == i || td->params[k].is_pack) && td->params[k].type_pos && toks_[td->params[k].type_pos].kind == Tok::KwAuto
                && (sub[i].vty || args[i].vty))
                ok = same_type(vtype(sub[i]), vtype(args[i]));
        }
        if (ps->owner && ps->owner->is_struct()) pop_scope();
        pop_scope();
        restore(s3);
    }
    if (ok && other_args) fatal(peek().loc(), "internal: match_partial's pre-filter rejected a match");
    result = std::move(out);
    return ok;
}

void Parser::partial_owner_scope(TemplateDef* ps) {
    enter_class_scope(ps->owner);
    push_scope();
    if (!ps->outer) return;
    bind_params(ps->outer->params, ps->owner->sd->bindings);
}

void Parser::member_partial_of(TemplateDef* ct, TemplateDef* ps, usize args_at) {
    if (ps->outer && ps->outer->params.empty()) {
        usize sv = pos_;
        pos_ = args_at;
        Type* inst = instantiate_class(ct, template_args(ct, parse_template_arg_list(ct)));
        pos_ = sv;
        complete_lazy(inst);
        if (inst->is_struct())
            for (auto& [sym, m] : inst->sd->nested_templates)
                if (sym == ps->name && (m->is_class || m->is_var)) add_member_partial(m, ps, inst);
        return;
    }
    ct->member_partials.push_back(ps);
    for (auto& [key, inst] : ct->class_inst)
        if (inst && inst->is_struct() && inst->sd->tmpl == ct)
            for (auto& [sym, m] : inst->sd->nested_templates)
                if (sym == ps->name && (m->is_class || m->is_var)) add_member_partial(m, ps, inst);
}

void Parser::add_member_partial(TemplateDef* m, TemplateDef* ps, Type* owner) {
    if (!written_for_instance(ps, ps->outer, owner)) return;
    TemplateDef* c = arena().make<TemplateDef>();
    *c = *ps;
    c->owner = owner;
    m->partials.push_back(c);
}

TemplateDef* Parser::pick_partial(TemplateDef* td, const Vec<TArg>& args, Vec<TArg>& out) {
    Vec<Pair<TemplateDef*, Vec<TArg>>> m;
    for (TemplateDef* ps : td->partials)
#if FTLC_CUDA
        if (Vec<TArg> o; !partial_hidden(ps) && match_partial(td, ps, args, o)) m.push_back({ps, std::move(o)});
#else
        if (Vec<TArg> o; match_partial(td, ps, args, o)) m.push_back({ps, std::move(o)});
#endif
    if (m.empty()) {
        auto exact = [](const TArg& a) { return a.fn() && a.fn()->is_noexcept && !a.fn_throws; };
        if (none_of(args, exact)) return nullptr;
        Vec<TArg> plain = args;
        for (TArg& a : plain) a.fn_throws |= exact(a);
        return pick_partial(td, plain, out);
    }
    usize best = 0;
    auto order = [&](usize i, usize j) {
        int o = 0;
        softly([&] { return o = partial_spec_order(td, m[i].first, m[j].first), true; });
        return o;
    };
    for (usize i = 1; i < m.size(); ++i)
        if (order(i, best) > 0) best = i;
    for (usize i = 0; i < m.size(); ++i)
        if (i != best && order(best, i) <= 0) {
            for (usize k : {best, i})
                if (!soft_depth) diag_secondary(toks_[m[k].first->pos].loc(), 0, "partial specialization matches");
            fatal(peek().loc(), "ambiguous partial specializations of '{}'", interner().name(td->name));
        }
    out = std::move(m[best].second);
    return m[best].first;
}

#if FTLC_CUDA
void Parser::forget_instances() {
    for (InstHit& h : inst_hits_) h.td = nullptr;
}

void Parser::use_partial(TemplateDef* primary, TemplateDef* ps) {
    auto& aside = other_specs_[primary];
    Vec<Pair<String, Type*>> own, others;
    for (const auto& x : aside)
        if (x.second->sd->partial == ps) own.push_back(x);
    for (const auto& [key, t] : primary->class_inst) {
        const TemplateDef* p = t && t->is_struct() ? t->sd->partial : nullptr;
        if (p && p != ps && same_head(p, ps, 0) && same_args_tokens(p, ps)) others.push_back({key, t});
    }
    if (own.empty() && others.empty()) return;
    for (const auto& [key, t] : others) primary->class_inst.erase_key(key);
    erase_if(aside, [&](const auto& x) { return x.second->sd->partial == ps; });
    aside.insert(aside.end(), others.begin(), others.end());
    for (const auto& [key, t] : own) primary->class_inst[key] = t;
    forget_instances();
}

#endif
Type* Parser::instantiate_partial(TemplateDef* td, const Vec<TArg>& args, const String& key, Type* t) {
    Vec<TArg> out;
    TemplateDef* ps = pick_partial(td, args, out);
    if (!ps) return nullptr;
    if (!t) {
        t = arena().make<Type>();
        t->kind = TypeKind::Struct;
        t->sd = arena().make<StructDef>();
        t->sd->name = instance_name(td, key);
        if (td->owner && td->is_class) t->sd->outer = td->owner;
#if FTLC_CUDA
        if (td->file_own || ps->file_own) t->sd->local_id = ++local_classes_;
#endif
        td->class_inst.emplace(key, t);
    }
    if (!ps->body_pos) {
        t->sd->tmpl = td;
        t->sd->ns = td->ns;
        t->sd->bindings.clear();
        pair_params(td->params, args, t->sd->bindings);
        td->pending.push_back(t);
        return t;
    }
    build_instance(td, args, key, t, [&] { partial_body(td, ps, out, args, t); });
    return t;
}

void Parser::partial_body(TemplateDef* td, TemplateDef* ps, const Vec<TArg>& out, const Vec<TArg>& args, Type* t) {
    StructDef* sd = t->sd;
    sd->tmpl = td;
    sd->ns = td->ns;
    sd->partial = ps;
    sd->bindings.reserve(out.size()), sd->primary_args.reserve(args.size());
    pair_params(ps->params, out, sd->bindings);
    pair_params(td->params, args, sd->primary_args);
    instance_body(td, ps, t);
    for (TemplateDef* def : td->nested_defs)
        if (!def->outer && def->params.size() == ps->params.size() && same_args_tokens(def, ps))
            for (auto& [sym, nt] : sd->nested)
                if (sym == def->name && nt->is_struct() && nt->sd && !nt->sd->complete && !nt->sd->lazy) {
                    nt->sd->lazy = true;
                    nested_pending_[nt] = {t, def};
                }
}

void Parser::declare_pack_elem(u32 sym, Type* el) {
    if (el->nt_obj()) declare(sym, EntryKind::Var, el->nt_obj(), el->nt_ref, {});
#if FTLC_CUDA
    else if (el->nt_fn()) declare(sym, EntryKind::Func, el->nt_fn(), el->nt_ref ? fn_nttp_ref : fn_nttp_ptr, {});
#else
    else if (el->nt_fn()) declare(sym, EntryKind::Func, el->nt_fn(), 0, {});
#endif
    else if (el->ntv) declare(sym, EntryKind::EnumConst, vph_entry_p(el->vph, el->base), el->count, {});
    else if (el->kind == TypeKind::Void && el->tmpl) declare(sym, EntryKind::Template, el->tmpl, 0, {});
    else declare(sym, EntryKind::Type, el, 0, {});
}

Type* Parser::tt_marker(TemplateDef* t) {
    Type* v = arena().make<Type>();
    v->kind = TypeKind::Void;
    v->tmpl = t;
    return v;
}

Type* Parser::ntv_type(i64 v, Type* vty, u8 vph) {
    Type* t = arena().make<Type>();
    *t = *long_type;
    t->ntv = true;
    t->count = v;
    t->vph = vph;
    t->base = vty;
    t->ptr_cache = nullptr;
    t->unq = t->quals = nullptr;
    return t;
}

Type* Parser::pack_elem(const TArg& a) {
    if (a.ty) return a.ty;
    if (a.tt()) return tt_marker(a.tt());
    Type* t = ntv_type(a.value, a.vty, a.vph);
    t->set_nt(a.obj(), a.fn(), a.ref_param);
    return t;
}

Type* Parser::value_pack(u32 sym) {
    const Entry* e = lookup(sym);
    if (!e || e->kind != EntryKind::Type) return nullptr;
    Type* t = static_cast<Type*>(e->p);
    if (t->kind != TypeKind::TParam || !t->pack) return nullptr;
    if (t->count == Type::unknown_count)
        for (Type* el : t->params)
            if (!el->ntv && !is_pack_param(el)) return nullptr;
    return t;
}

Type* Parser::tparam_type(usize i, bool pack) {
    Type* t = arena().make<Type>();
    t->kind = TypeKind::TParam;
    t->count = i64(i);
    t->pack = pack;
    return t;
}

Type* Parser::make_pack(ThinVec<Type*> elems) {
    Type* t = arena().make<Type>();
    t->kind = TypeKind::TParam;
    t->pack = true;
    t->count = Type::unknown_count;
    t->params = std::move(elems);
    return t;
}

Type* Parser::find_pack(Type* t) {
    if (t && t->kind == TypeKind::Dep && !t->tmpl && t->count == pattern_pack_marker) return t->base;
    for (; t; t = t->base) {
        if (t->kind == TypeKind::TParam && t->pack) return t;
        if (t->kind != TypeKind::Ref && t->kind != TypeKind::Ptr && t->kind != TypeKind::Array) return nullptr;
    }
    return nullptr;
}

Type* Parser::subst_pack(Type* t, Type* pack, Type* elem) {
    if (t == pack) return elem;
    switch (t->kind) {
        case TypeKind::Ref: {
            Type* b = subst_pack(t->base, pack, elem);
            if (b->kind == TypeKind::Ref) {
                if (b->rref && !t->rref) {
                    Type* r = ref(b->base);
                    r->pcv = b->pcv;
                    return r;
                }
                return b;
            }
            Type* r = ref(Types::qual(b, t->pcv));
            r->rref = t->rref;
            return r;
        }
        case TypeKind::Ptr: return ptr(Types::qual(subst_pack(t->base, pack, elem), t->pcv));
        case TypeKind::Array: return array(subst_pack(t->base, pack, elem), t->count);
        default: return t;
    }
}

usize Parser::expr_end(usize from, bool* ellipsis) {
    int angle = 0;
    usize k = from;
    for (;; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof) break;
        if (opens(t)) {
            k = closer(k);
            if (toks_[k].kind == Tok::Eof) break;
        } else if (closes(t)) {
            break;
        } else if (t == Tok::Lt && k > from && toks_[k - 1].kind == Tok::Ident) {
            bool qual = k >= from + 3 && toks_[k - 2].kind == Tok::ColonColon && toks_[k - 3].kind == Tok::Ident;
            const Entry* e = qual ? nullptr : lookup(toks_[k - 1].sym);
            bool tmpl = e ? entry_names_template(e, toks_[k - 1].sym)
                          : (k >= from + 2 && !(k >= from + 3 && lt_compares(k, nullptr))
                             && (toks_[k - 2].kind == Tok::ColonColon || toks_[k - 2].kind == Tok::KwTemplate))
#if FTLC_CUDA
#else
                    || named_cast(toks_[k - 1].sym);
#endif
#if FTLC_CUDA
                    || named_cast(toks_[k - 1].sym) || (!e && is_concept_sym(toks_[k - 1].sym));
#endif
            auto named = [&](auto& self, Type* c) -> bool {
                if (!member_templates_named(c->sd, toks_[k - 1].sym).empty()) return true;
                for (const BaseSpec& b : c->sd->bases)
                    if (b.ty && b.ty->is_struct() && b.ty->sd && self(self, b.ty)) return true;
                return false;
            };
            for (Type* c = cur_class_; !tmpl && (!e || e->kind == EntryKind::Func) && c && c->is_struct() && c->sd; c = c->sd->outer)
                tmpl = named(named, c);
            if (tmpl) ++angle;
        } else if (angle > 0 && (t == Tok::Gt || t == Tok::Shr)) {
            angle = max(0, angle - (t == Tok::Shr ? 2 : 1));
        } else if (angle == 0 && t == Tok::Comma) {
            break;
        }
    }
    *ellipsis = k > from && toks_[k - 1].kind == Tok::Ellipsis;
    return k;
}

u32 Parser::pack_elem_sym(u32 sym, int i) {
    u32& r = pack_elem_syms_[u64{sym} << 32 | u32(i)];
    if (!r) r = interner().intern(String(interner().name(sym)) + "#" + std::to_string(i)) + 1;
    return r - 1;
}

void Parser::declare_pack(u32 sym, bool here) {
    pack_names_.insert(sym);
    u32 m = pack_elem_sym(sym, -1);
    if (const Entry* e = lookup(m); !e || (here && e->depth < depth())) declare(m, EntryKind::EnumConst, nullptr, 0, {});
}
void Parser::declare_packs(ListRef<u32> packs) {
    for (u32 s : packs) declare_pack(s);
}

bool Parser::is_param_pack(u32 sym) {
    const Entry* pack = pack_names_.contains(sym) ? lookup(pack_elem_sym(sym, -1)) : nullptr;
    if (!pack) return false;
    const Entry* e = lookup(sym);
    return !e || e->depth <= pack->depth;
}

int Parser::pack_index(usize size) {
    SrcLoc loc = peek().loc();
    expect(Tok::Ellipsis);
    expect(Tok::LBrack);
    Override gt(no_gt_, false);
    Override ice(ice_, true);
    i64 i = const_int(conditional());
    expect(Tok::RBrack);
    if (i < 0 || usize(i) >= size) fatal(loc, "pack index {} is out of bounds for a pack of size {}", i, size);
    return int(i);
}

int Parser::param_pack_size(u32 sym) {
    if (!is_param_pack(sym)) return -1;
    u32 marker = pack_elem_sym(sym, -1);
    const Entry* pack = lookup(marker);
    const Entry* first = lookup(pack_elem_sym(sym, 0));
    if (!first || first->depth < pack->depth) return 0;
    u32 d = first->depth;
    bool local = d == pack->depth && first->kind == EntryKind::Var && pack == &table_[marker].back();
    if (local && pack->value && !verify_memos()) return int(pack->value);
    int n = 1;
    for (; ; ++n) {
        const Entry* e = lookup(pack_elem_sym(sym, n));
        if (!e || e->depth != d) break;
    }
    if (local) {
        if (verify_memos() && pack->value && pack->value != n) fatal("internal: stale parameter pack size");
        table_[marker].back().value = n;
    }
    return n;
}

void Parser::inner_expansions(usize from, usize to, Vec<Pair<usize, usize>>& out) {
    auto fold_op = [](Tok t) {
        return (t >= Tok::Plus && t <= Tok::Caret) || t == Tok::Assign || t == Tok::Lt
            || (t >= Tok::Le && t <= Tok::Shl) || (t >= Tok::PlusEq && t <= Tok::ShrEq) || t == Tok::Comma;
    };
    auto add = [&](usize a, usize b) {
        while (!out.empty() && out.back().first >= a) out.pop_back();
        out.push_back({a, b});
    };
    for (usize e = from + 1; e < to; ++e) {
        if (toks_[e].kind != Tok::Ellipsis) continue;
        Tok p = toks_[e - 1].kind;
        if (lex_options.cxx26 && p == Tok::Ident && toks_[e + 1].kind == Tok::LBrack) {
            add(e - 1, e);
            continue;
        }
        if (p == Tok::KwSizeof || p == Tok::KwClass || p == Tok::KwTypename || p == Tok::KwAuto) continue;
        if (p == Tok::LParen || fold_op(p)) {
            usize lp = e;
            for (int d = 0; lp > from;) {
                Tok t = toks_[--lp].kind;
                if (closes(t)) ++d;
                else if (opens(t) && d-- == 0) break;
            }
            Tok before = lp > 0 ? toks_[lp - 1].kind : Tok::Eof;
            if (toks_[lp].kind == Tok::LParen && before != Tok::Ident && before != Tok::RParen
                && before != Tok::RBrack && before != Tok::Gt) {
                usize rp = e;
                for (int d = 0; rp < to; ++rp) {
                    Tok t = toks_[rp].kind;
                    if (opens(t)) ++d;
                    else if (closes(t) && d-- == 0) break;
                }
                add(lp, rp);
                e = rp;
            }
            continue;
        }
        usize s = e;
        for (int d = 0, angle = 0; s > from; --s) {
            Tok t = toks_[s - 1].kind;
            if (closes(t)) ++d;
            else if (t == Tok::Gt || t == Tok::Shr) angle += d == 0 ? (t == Tok::Shr ? 2 : 1) : 0;
            else if (opens(t) && d-- == 0) break;
            else if (t == Tok::Lt && d == 0 && angle-- == 0) break;
            else if ((t == Tok::Comma || t == Tok::Semi) && d == 0 && angle == 0) break;
        }
        add(s, e);
    }
}

static bool qualified_name(const Vec<Token>& toks, usize k, bool fn_pack) {
    Tok before = k > 0 ? toks[k - 1].kind : Tok::Eof;
    bool scope = toks[k + 1].kind == Tok::ColonColon;
    return before == Tok::ColonColon || (fn_pack && scope)
        || ((before == Tok::Dot || before == Tok::Arrow) && (fn_pack || !scope));
}

int Parser::pack_size(usize from, usize to) {
    int n = -1, m;
    Vec<Pair<usize, usize>> inner;
    inner_expansions(from, to, inner);
    usize ii = 0;
    for (usize k = from; k < to; ++k) {
        if (ii < inner.size() && k >= inner[ii].first) {
            k = inner[ii++].second;
            continue;
        }
        if (toks_[k].kind == Tok::KwSizeof && k + 1 < to && toks_[k + 1].kind == Tok::Ellipsis) {
            while (k + 1 < to && toks_[k].kind != Tok::RParen) ++k;
            continue;
        }
        if (toks_[k].kind != Tok::Ident) continue;
        if ((k > 0 && toks_[k - 1].kind == Tok::Ellipsis) || qualified_name(toks_, k, false)) continue;
        const Entry* e = lookup(toks_[k].sym);
        if (e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->kind == TypeKind::TParam
            && static_cast<Type*>(e->p)->pack)
            m = int(static_cast<Type*>(e->p)->params.size());
        else
            m = qualified_name(toks_, k, true) ? -1 : param_pack_size(toks_[k].sym);
        if (m >= 0 && n >= 0 && m != n && !in_pattern_)
            fatal(toks_[k].loc(), "packs expanded together have different lengths (%d and %d)", n, m);
        if (m >= 0) n = m;
    }
    return n;
}

void Parser::pack_slots(usize from, usize to, PackSlots& out) {
    Vec<Pair<usize, usize>> inner;
    inner_expansions(from, to, inner);
    usize ii = 0;
    for (usize k = from; k < to; ++k) {
        Token t = toks_[k];
        if (ii < inner.size() && k >= inner[ii].first) {
            k = inner[ii++].second;
            continue;
        }
        if (t.kind == Tok::KwSizeof && k + 3 < to && toks_[k + 1].kind == Tok::Ellipsis) {
            while (k + 1 < to && toks_[k].kind != Tok::RParen) ++k;
            continue;
        }
        if (t.kind != Tok::Ident) continue;
        if (!(k > 0 && toks_[k - 1].kind == Tok::Ellipsis) && !qualified_name(toks_, k, true) && is_param_pack(t.sym)) {
            out.push_back({k, nullptr});
            continue;
        }
        if (qualified_name(toks_, k, false)) continue;
        const Entry* e = lookup(t.sym);
        if (e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->kind == TypeKind::TParam
            && static_cast<Type*>(e->p)->pack && static_cast<Type*>(e->p)->count == Type::unknown_count)
            out.push_back({k, static_cast<Type*>(e->p)});
    }
}

void Parser::pack_tokens(usize from, usize to, int i, Vec<Token>& out, const PackSlots& slots) {
    if (copied_attrs_.first != &out || out.empty()) copied_attrs_ = {&out, {}};
    for (auto r = std::ranges::lower_bound(lx_.attrs, from, {}, &LexResult::AttrRec::at); r != lx_.attrs.end() && r->at < to; ++r)
        copied_attrs_.second.push_back(*r), copied_attrs_.second.back().at = u32(out.size() + (r->at - from));
    for (auto [at, pack] : slots) {
        out.insert(out.end(), toks_.begin() + from, toks_.begin() + at);
        from = at + 1;
        Token t = toks_[at];
        if (!pack) {
            t.sym = pack_elem_sym(t.sym, i);
        } else if (i < int(pack->params.size())) {
            Type* el = pack->params[i];
            t.sym = pack_elem_sym(t.sym, i);
            const Entry* x = lookup(t.sym);
            bool ntv = el->ntv && !el->nt_obj() && !el->nt_fn();
            const void* p = el->nt_obj() ? static_cast<const void*>(el->nt_obj())
                : el->nt_fn()            ? static_cast<const void*>(el->nt_fn())
                : ntv                  ? vph_entry_p(el->vph, el->base)
                : el->kind == TypeKind::Void && el->tmpl ? static_cast<const void*>(el->tmpl) : el;
            if (!x || x->p != p || (ntv && (x->kind != EntryKind::EnumConst || x->value != el->count)))
                declare_pack_elem(t.sym, el);
        }
        out.push_back(t);
    }
    out.insert(out.end(), toks_.begin() + from, toks_.begin() + to);
}

usize Parser::push_synthetic(const Vec<Token>& tk) { return append_tokens(tk, tk.empty() ? Token() : tk.back()); }

void Parser::grow_tokens(usize n) {
    usize need = toks_.size() + n + n / 8 + 1 + token_room_;
    if (need <= toks_.capacity()) return;
    if (need > UINT32_MAX) fatal("too many tokens: a compile holds at most 4G (token positions are 32-bit)");
    toks_.reserve(min<usize>(max(need, toks_.capacity() + toks_.capacity() / 2), UINT32_MAX));
    straight_tok_ = nullptr;
}

usize Parser::append_tokens(const Vec<Token>& tk, Token end) {
    if (toks_.size() + tk.size() + 2 > toks_.capacity())
        fatal(peek().loc(), "out of room for the tokens templates produce: {} reserved (a limit on address space may "
                            "allow no more)", toks_.capacity());
    usize start = toks_.size();
    while (!copies_.empty() && copies_.back().first >= start) copies_.pop_back();
    copies_.push_back({start, copied_from(pos_)});
    end.kind = Tok::Eof;
    toks_.append(tk.begin(), tk.end());
    toks_.push_back(end);
    toks_.push_back(end);
    link_brackets(&toks_[start], toks_.size() - start);
    if (copied_attrs_.first == &tk)
        for (LexResult::AttrRec r : exchange(copied_attrs_, {}).second)
            r.at += u32(start), lx_.attrs.push_back(r);
    return start;
}

void Parser::drop_synthetic(usize start, usize n) {
    if (toks_.size() != start + ++n) return;
    for (usize k = start; k < start + n; ++k)
        if (toks_[k].kind == Tok::LBrace) return;
    toks_.resize(start);
    while (!lx_.attrs.empty() && lx_.attrs.back().at >= start) lx_.attrs.pop_back();
    peek_lim_ = 0;
    no_fold_at_.forget(start, start + n), no_pattern_at_.forget(start, start + n);
    if (trial_span_.second > start) trial_span_ = {SIZE_MAX, 0};
}

usize Parser::pattern_pos() const {
    const Token& t = toks_[min(pos_, toks_.size() - 1)];
    usize from = synth_.second > 2048 ? synth_.second - 2048 : 0, to = min(synth_.second + 2048, synth_.first);
    bool lib = synth_.second < user_start_ || runtime_at(synth_.second);
    if (!lib) from = max(from, user_start_);
    for (usize k = from; k < to; ++k)
        if (toks_[k].line == t.line && toks_[k].col == t.col && (k < user_start_ || runtime_at(k)) == lib) return k;
    return synth_.second;
}

Expr* Parser::parse_synthetic(Vec<Token>& tk, bool comma_expr) {
    usize origin = user_tok_pos(), start = push_synthetic(tk), saved = exchange(pos_, start);
    Pair<usize, usize> sv_synth = exchange(synth_, {start, origin});
    Expr* e = comma_expr ? expression() : cxx() && is(Tok::LBrace) ? initializer() : assignment();
    if (!is(Tok::Eof)) fatal(peek().loc(), "this pack expansion is not supported by FTLC yet");
    pos_ = saved;
    synth_ = sv_synth;
    drop_synthetic(start, tk.size() + 1);
    return e;
}

bool Parser::expand_pack(Vec<Expr*>& out) {
    if (pack_names_.empty() && !pack_types_) return false;
    if (Tok c = toks_[pos_].kind; c != Tok::Eof && !opens(c) && c != Tok::Ellipsis)
        if (Tok n = toks_[pos_ + 1].kind; n == Tok::Comma || closes(n)) return false;
    bool ell = false;
    usize end = expr_end(pos_, &ell);
    if (!ell) return false;
    int n = pack_size(pos_, end - 1);
    if (n < 0) fatal(peek().loc(), "pack expansion without a parameter pack");
    PackSlots slots;
    pack_slots(pos_, end - 1, slots);
    Vec<Token> tk;
    for (int i = 0; i < n; ++i) {
        tk.clear();
        pack_tokens(pos_, end - 1, i, tk, slots);
        out.push_back(parse_synthetic(tk, false));
    }
    pos_ = end;
    return true;
}

bool Parser::fold_ahead() {
    bool closed_angle = false;
    for (usize k = pos_ + 1, d = 0, angles = 0, targs = 0; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        bool closes_angle = false;
        if (usize e = lambda_tparams_end(k)) {
            k = e - 1;
        } else if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace) {
            ++d;
        } else if (t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) {
            if (d-- == 0) return false;
        } else if (t == Tok::Lt && toks_[k - 1].kind == Tok::Ident) {
            ++angles;
            if (d == 0 && names_template(toks_[k - 1].sym)) ++targs;
        } else if ((t == Tok::Gt || t == Tok::Shr) && angles > 0) {
            angles = t == Tok::Shr && angles > 1 ? angles - 2 : angles - 1;
            targs = min(targs, angles);
            closes_angle = true;
        } else if (t == Tok::Ellipsis && d == 0 && !targs) {
            Tok p = toks_[k - 1].kind, after = toks_[k + 1].kind;
            if ((p == Tok::Amp || p == Tok::AmpAmp || p == Tok::Star) && after != p && (after == Tok::Gt || after == Tok::Shr || after == Tok::Comma)) continue;
            if (p != Tok::KwSizeof && p != Tok::Ident && p != Tok::RParen && p != Tok::RBrack && p != Tok::RBrace
                && !closed_angle)
                return true;
        }
        closed_angle = closes_angle;
    }
    return false;
}

Expr* Parser::fold_expr(SrcLoc loc) {
    next();
    usize open = pos_, close = pos_, dots = 0;
    int d = 0, targs = 0;
    for (;; ++close) {
        Tok t = toks_[close].kind;
        if (t == Tok::Eof) fatal(loc, "unterminated fold expression");
        if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace) ++d;
        else if (t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) {
            if (d == 0) break;
            --d;
        } else if (t == Tok::Lt && d == 0 && toks_[close - 1].kind == Tok::Ident
                   && names_template(toks_[close - 1].sym)) {
            ++targs;
        } else if ((t == Tok::Gt || t == Tok::Shr) && d == 0 && targs > 0) {
            targs = max(0, targs - (t == Tok::Shr ? 2 : 1));
        } else if (t == Tok::Ellipsis && d == 0 && !targs && toks_[close - 1].kind != Tok::KwSizeof) {
            dots = close;
        }
    }
    usize l_from = open, l_to, r_from, r_to = close;
    Token op{};
    usize op2 = 0;
    auto member_ptr_op = [&](usize at) {
        return toks_[at].kind == Tok::Star && (toks_[at - 1].kind == Tok::Arrow || toks_[at - 1].kind == Tok::Dot);
    };
    if (dots == open) {
        bool two = member_ptr_op(dots + 2);
        op = toks_[dots + 1 + two];
        op2 = two ? dots + 1 : 0;
        l_to = open;
        r_from = dots + 2 + two;
    } else {
        bool two = member_ptr_op(dots - 1);
        op = toks_[dots - 1];
        op2 = two ? dots - 2 : 0;
        l_to = dots - 1 - two;
        r_from = dots + 1 < close ? dots + 2 + member_ptr_op(dots + 2) : close;
    }
    if (usize at = op.kind == Tok::Gt ? dots - 2 : dots + 1; toks_[at].kind == Tok::Le && toks_[at + 1].kind == Tok::Gt)
        fatal(toks_[at].loc(), "expected ')' before '<=>' token");
    int nl = pack_size(l_from, l_to);
    bool pack_left = nl >= 0;
    if (pack_left && r_from < r_to && pack_size(r_from, r_to) >= 0)
        fatal(loc, "both operands of the binary fold contain unexpanded parameter packs");
    usize p_from = pack_left ? l_from : r_from, p_to = pack_left ? l_to : r_to;
    usize i_from = pack_left ? r_from : l_from, i_to = pack_left ? r_to : l_to;
    int n = pack_left ? nl : pack_size(r_from, r_to);
    if (n < 0) fatal(loc, "fold expression without a parameter pack");
    bool has_init = i_from < i_to;
    pos_ = close + 1;
    Token lp = op, rp = op;
    lp.kind = Tok::LParen;
    rp.kind = Tok::RParen;
    Vec<Token> tk;
    PackSlots slots;
    pack_slots(p_from, p_to, slots);
    auto push_op = [&] {
        if (op2) tk.push_back(toks_[op2]);
        tk.push_back(op);
    };
    auto elem = [&](int i) {
        tk.push_back(lp);
        pack_tokens(p_from, p_to, i, tk, slots);
        tk.push_back(rp);
    };
    auto init = [&] { tk.insert(tk.end(), toks_.begin() + i_from, toks_.begin() + i_to); };
    if (n == 0) {
        if (has_init) {
            init();
            return parse_synthetic(tk, true);
        }
        if (op.kind == Tok::Comma) return un(ExprKind::Cast, void_type, int_lit(0, int_type, loc));
        if (op.kind == Tok::AmpAmp) return int_lit(1, bool_type, loc);
        if (op.kind == Tok::PipePipe) return int_lit(0, bool_type, loc);
        fatal(loc, "empty fold expression");
    }
    ExprKind kind;
    if (int p = op2 ? -1 : precedence(op.kind, kind); p >= 0) {
        Vec<usize> ops;
        auto fold_op = [&] { ops.push_back(tk.size()), tk.push_back(op); };
        if (has_init && !pack_left) init(), fold_op();
        for (int i = 0; i < n; ++i) {
            if (i) fold_op();
            pack_tokens(p_from, p_to, i, tk, slots);
        }
        if (has_init && pack_left) fold_op(), init();
        usize origin = user_tok_pos(), start = push_synthetic(tk), saved = exchange(pos_, start);
        Pair<usize, usize> sv_synth = exchange(synth_, {start, origin});
        for (usize& k : ops) k += start;
        bool sv_gt = exchange(no_gt_, false);
#if FTLC_CUDA
        Override fold_ops(fold_ops_, static_cast<const Vec<usize>*>(&ops));
        Override fold_at(fold_at_, 0);
        Expr* e = plain_value_fold(pos_, pos_ + tk.size(), ops) ? plain_binary(p, pack_left ? 2 : 1)
#else
        Vec<usize> sv_ops = exchange(fold_ops_, std::move(ops));
        usize sv_at = exchange(fold_at_, 0);
        Expr* e = plain_value_fold(pos_, pos_ + tk.size(), fold_ops_) ? plain_binary(p, pack_left ? 2 : 1)
#endif
                                                                       : binary_expr(p, false, pack_left ? 2 : 1);
        if (!is(Tok::Eof)) fatal(peek().loc(), "binary expression in operand of fold-expression");
#if !FTLC_CUDA
        fold_ops_ = std::move(sv_ops), fold_at_ = sv_at;
#endif
        no_gt_ = sv_gt;
        pos_ = saved;
        synth_ = sv_synth;
        drop_synthetic(start, tk.size() + 1);
        return e;
    }
    if (pack_left) {
        int opens = 0;
        for (int i = 0; i < n; ++i) {
            if (i) {
                push_op();
                if (i + 1 < n || has_init) {
                    tk.push_back(lp);
                    ++opens;
                }
            }
            elem(i);
        }
        if (has_init) push_op(), init();
        for (; opens; --opens) tk.push_back(rp);
    } else {
        int terms = n + (has_init ? 1 : 0);
        for (int k = 0; k + 1 < terms; ++k)
            tk.push_back(lp);
        bool first = true;
        if (has_init) init(), first = false;
        for (int i = 0; i < n; ++i) {
            if (!first) push_op();
            elem(i);
            if (!first) tk.push_back(rp);
            first = false;
        }
    }
    return parse_synthetic(tk, true);
}

bool Parser::plain_value_fold(usize from, usize to, const Vec<usize>& ops) {
    bool operand = true;
    int d = 0;
    usize oi = 0;
    for (usize k = from; k < to; ++k) {
        Tok t = toks_[k].kind;
        ExprKind op;
        if (operand) {
            if (t == Tok::LParen) {
                if (++d > 32) return false;
                continue;
            }
            if (t == Tok::Ident) {
                const Entry* e = lookup(toks_[k].sym);
                if (!e || e->kind != EntryKind::EnumConst || e->p == &vph_entry || e->p == &vph_dep_entry
                    || (e->p && !static_cast<Type*>(e->p)->is_integer()) || (e->p && static_cast<Type*>(e->p)->is_enum))
                    return false;
            } else if (t != Tok::KwTrue && t != Tok::KwFalse && t != Tok::IntLit && t != Tok::CharLit) {
                return false;
            }
            operand = false;
        } else if (t == Tok::RParen) {
            if (--d < 0) return false;
        } else if (precedence(t, op) >= 0 && !(t == Tok::Le && toks_[k + 1].kind == Tok::Gt)) {
            if (d == 0 && (oi >= ops.size() || ops[oi++] != k)) return false;
            operand = true;
        } else {
            return false;
        }
    }
    return !operand && d == 0 && oi == ops.size();
}

Expr* Parser::plain_operand() {
    if (accept(Tok::LParen)) {
        Expr* e = plain_binary(0, 0);
        next();
        return e;
    }
    Tok t = peek().kind;
    if (t == Tok::IntLit || t == Tok::CharLit) return number_literal();
    if (t == Tok::KwTrue || t == Tok::KwFalse) return int_lit(t == Tok::KwTrue, bool_type, next().loc());
    Entry e = *lookup(peek().sym);
    SrcLoc loc = next().loc();
    return enum_const_lit(e, loc);
}

Expr* Parser::plain_binary(int min_prec, int fold) {
    usize l_start = pos_;
    Expr* l = plain_operand();
    for (;;) {
        ExprKind op;
        int p = precedence(peek().kind, op);
        if (p < 0 || p < min_prec) return l;
        if (fold) ++fold_at_;
        usize op_at = pos_;
        SrcLoc loc = next().loc();
        Expr* r = fold == 2 ? plain_binary(p, 2) : fold ? plain_operand() : plain_binary(p + 1, 0);
        operand_warnings(op, l, r, l_start, op_at);
        redundant_warning(op, l, r, l_start, op_at);
        l = binary(op, l, r, loc);
    }
}

bool Parser::declared_late(u32 sym, const Entry* e, bool probe) {
    if (pos_ >= first_pass_end_ || (soft_depth > 0 && !probe) || e->depth != 0 || e->rt || e->member || e->seq == 0) return false;
    u32 at = seq_at(pos_);
#if FTLC_CUDA
    if (at == UINT32_MAX || e->seq <= at || stands_for_later_file(e->seq)) return false;
    for (const Entry& o : table_[sym]) {
        if (o.depth != 0 || (o.seq > at && !o.rt)) continue;
        const bool out_of_reach = probe && !o.rt && !encloses(ns_effective(o.ns), cur_ns_)
            && nss_[cur_ns_].usings.empty();
        if (!out_of_reach) return false;
    }
#else
    if (at == UINT32_MAX || e->seq <= at) return false;
    for (const Entry& o : table_[sym])
        if (o.depth == 0 && (o.seq <= at || o.rt)) return false;
#endif
    return !pending(sym) && !runtime_.contains(interner().name(sym));
}

void Parser::check_declared_slow(u32 sym, const Entry* e, SrcLoc loc) {
    if (!declared_late(sym, e)) return;
    SrcLoc decl = e->kind == EntryKind::Func ? static_cast<Func*>(e->p)->loc
        : e->kind == EntryKind::Var          ? static_cast<Var*>(e->p)->loc
                                             : SrcLoc{};
    if (!diag_quiet() && decl.line) diag_secondary(decl, 0, "declared here, later");
    StringView n = interner().name(sym);
    fatal(loc, "use of undeclared identifier '{}'", n);
}

}
}
