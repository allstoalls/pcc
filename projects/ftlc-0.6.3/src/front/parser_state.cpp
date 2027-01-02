// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

void Parser::track_constructed(Expr*& seq, Expr* obj, Type* t, SrcLoc loc, bool sub) {
    if (!has_exc_ || !cxx() || !fn_) return;
    if (t->kind == TypeKind::Array) {
        Type* et = t->elem();
        if (!elem_needs_dtor(et) || !et->size || t->count <= 0) return;
        Var* pv = new_temp(ptr(et), loc);
        Var* cnt = new_temp(long_type, loc);
        seq = comma(seq, assign(var_ref(pv, loc), cast(addr_of(obj), ptr(et))));
        seq = comma(seq, assign(var_ref(cnt, loc), int_lit(t->size / et->size, long_type)));
        LiveObj lo{pv, depth(), true};
        lo.count = cnt;
        live_.push_back(lo);
        return;
    }
    if (!elem_needs_dtor(t)) return;
    Var* pv = new_temp(ptr(t), loc);
    seq = comma(seq, assign(var_ref(pv, loc), addr_of(obj)));
    live_.push_back({pv, depth(), true});
    live_.back().sub = sub;
}

Vec<usize> Parser::elem_temp_starts(const Vec<Expr*>& args) {
    Vec<usize> starts(args.size() + 1, temps_.size());
    if (!has_exc_ || args.size() < 2) return starts;
    UnorderedMap<Var*, usize> at;
    for (usize i = stmt_temp_mark_; i < temps_.size(); ++i) at[temps_[i]] = i;
    for (usize k = args.size(); k-- > 0;) {
        starts[k] = starts[k + 1];
        first_temp(args[k], at, starts[k]);
    }
    return starts;
}

void Parser::first_temp(Expr* e, const UnorderedMap<Var*, usize>& at, usize& m) {
    if (!e) return;
    if (e->kind == ExprKind::Var && e->var)
        if (auto it = at.find(e->var); it != at.end()) m = min(m, it->second);
    first_temp(e->a, at, m);
    if (e->kind != ExprKind::Call) first_temp(e->b, at, m);
    first_temp(e->third(), at, m);
    for (Expr* x : e->cargs()) first_temp(x, at, m);
}

Expr* Parser::build_before_later_temps(usize later, Vec<usize>& starts, const Function<Expr*()>& build) {
    later = min(max(later, temps_floor_), temps_.size());
    Vec<Var*> held(temps_.begin() + later, temps_.end());
    temps_.resize(later);
    usize calls = exc_calls_.size();
    Expr* e = build();
    if (usize made = temps_.size() - later; made && !held.empty()) {
        for (usize c = 0; c < min(calls, exc_calls_.size()); ++c) {
            ExcCall& r = exc_calls_[c];
            if (r.fn != fn_) continue;
            if (r.temps > later) r.temps += made;
            if (r.outer > later) r.outer += made;
        }
        for (usize& f : starts)
            if (f >= later) f += made;
    }
    temps_.insert(temps_.end(), held.begin(), held.end());
    return e;
}

void Parser::calls_in(Expr* e, Vec<Expr*>& out) {
    if (!e) return;
    if (e->kind == ExprKind::Call && e->b) out.push_back(e);
    calls_in(e->a, out);
    if (e->kind != ExprKind::Call) calls_in(e->b, out);
    calls_in(e->third(), out);
    for (Expr* x : e->cargs()) calls_in(x, out);
}

void Parser::add_elem_cleanup(Expr* calls_of, usize mark, Expr* elem) {
    if (live_.size() <= mark) return;
    Vec<Expr*> calls;
    calls_in(calls_of, calls);
    usize first = SIZE_MAX;
    if (elem && !temps_.empty()) {
        UnorderedMap<Var*, usize> at;
        for (usize i = 0; i < temps_.size(); ++i) at[temps_[i]] = i;
        first_temp(elem, at, first);
        if (first == SIZE_MAX) first = temps_.size();
    }
    for (Expr* c : calls) {
        Expr* slot = first && first != SIZE_MAX ? int_lit(0, int_type, c->loc) : nullptr;
        c->b = arm_cleanup(c->b, mark, slot);
        if (slot)
            for (usize k = exc_calls_.size(); k-- > 0;)
                if (exc_calls_[k].call == c) {
                    if (!exc_calls_[k].slot) exc_calls_[k].outer = first, exc_calls_[k].slot = slot;
                    break;
                }
    }
}

void Parser::push_static_init(Var* g, Expr* c, SrcLoc loc, bool lazy, bool was_referenced) {
    global_init_->body->list().push_back(expr_stmt(c, loc));
    if (!lazy) return;
    lazy_statics_.push_back({global_init_, global_init_->body->list().size() - 1, g});
    g->referenced = was_referenced;
}

#if FTLC_CUDA
usize Parser::angle_end(usize k, bool braces, bool half_shr, int d) const {
#else
static bool lambda_body_at(const Vec<Token>& toks, usize k) {
    usize o = k - 1;
    if (toks[o].kind == Tok::RParen)
        for (int p = 0; o > 0; --o)
            if ((p += toks[o].kind == Tok::RParen ? 1 : toks[o].kind == Tok::LParen ? -1 : 0) == 0) {
                --o;
                break;
            }
    return toks[o].kind == Tok::RBrack;
}

usize Parser::angle_end(usize k, bool lambdas, bool half_shr, int d) const {
#endif
    for (; k < toks_.size(); ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace)
#if FTLC_CUDA
            return t == Tok::LBrace && d > 0 && braces ? angle_end(closer(k) + 1, braces, half_shr, d) : 0;
#else
            return t == Tok::LBrace && d > 0 && lambdas && lambda_body_at(toks_, k)
                ? angle_end(closer(k) + 1, lambdas, half_shr, d) : 0;
#endif
        if ((d += angle_nesting(t)) <= 0) return d == 0 ? k + 1 : half_shr && d == -1 && t == Tok::Shr ? k : 0;
    }
    return 0;
}

usize Parser::past_name_qualifiers(usize m) const {
    while (peek(m).kind == Tok::Ident) {
        usize n = m + 1;
        if (peek(n).kind == Tok::Lt) {
            usize e = angle_end(pos_ + n);
            if (!e) break;
            n = e - pos_;
        }
        if (peek(n).kind != Tok::ColonColon) break;
        m = n + 1;
    }
    return m;
}

void Parser::note_user_pos() {
    if (!in_runtime()) user_pos_ = pos_ < synth_.first ? pos_ : synth_.second;
}

Parser::SavedState Parser::save() {
    note_user_pos();
    return *this;
}

Parser::SavedState Parser::enter_template(u32 ns) {
    SavedState s = save();
    split_pos_ = SIZE_MAX;
    rename_pos_ = SIZE_MAX;
    peek_lim_ = 0;
    no_gt_ = false;
    decl_types_lazy_ = false;
    in_type_arg_ = false;
    ref_return_ctx_ = false;
    decltype_depth_ = 0;
    no_odr_use_fn_ = nullptr;
#if FTLC_CUDA
    template_text_ = true;
#endif
    push_floor_scope();
    fn_ = nullptr;
    live_floor_ = exc_boundary_ = live_.size();
    cur_ns_ = ns;
    decl_ns_ = -1;
    qual_class_ = nullptr;
    return s;
}

void Parser::restore(const SavedState& st) {
    static_cast<SavedState&>(*this) = st;
    peek_lim_ = 0;
}

[[gnu::always_inline]] bool Parser::in_runtime() const {
    if (pos_ < user_start_) return true;
    if (pos_ - rt_memo_lo_ < rt_memo_len_) return rt_memo_;
    return in_runtime_slow();
}

[[gnu::noinline]] bool Parser::in_runtime_slow() const {
    auto it = std::upper_bound(
        runtime_ranges_.begin(), runtime_ranges_.end(), pos_,
        [](usize p, const Pair<usize, usize>& r) { return p < r.first; }
    );
    if ((rt_memo_ = it != runtime_ranges_.begin() && pos_ < (it - 1)->second)) {
        rt_memo_lo_ = (it - 1)->first;
        rt_memo_len_ = (it - 1)->second - rt_memo_lo_;
    } else {
        rt_memo_lo_ = it != runtime_ranges_.begin() ? (it - 1)->second : 0;
        rt_memo_len_ = (it != runtime_ranges_.end() ? it->first : SIZE_MAX) - rt_memo_lo_;
    }
    return rt_memo_;
}

usize Parser::materialize_lazy(usize at) {
    usize start = toks_.size(), cap = toks_.capacity();
    SrcLoc loc = toks_[at].loc();
    lex_lazy_body(lx_, u32(toks_[at].ival), toks_);
    Token end = toks_.size() == start ? toks_[at] : toks_.back();
    end.kind = Tok::Eof;
    toks_.push_back(end);
    if (toks_.capacity() != cap) fatal(loc, "internal: token stream capacity exceeded");
    runtime_ranges_.push_back({start, toks_.size()});
    rt_memo_len_ = 0;
    return start;
}

#if FTLC_CUDA
bool Parser::std_alias_in(u32 ns, u32 sym) const {
    auto here = [&](const StdAlias& a) { return a.ns == ns && a.sym == sym; };
    if (none_of(std_aliases_, here)) return false;
    const Entry* own = lookup_in(ns, sym, false);
    return !own || own->kind != EntryKind::Namespace
        || any_of(std_aliases_, [&](const StdAlias& a) { return here(a) && a.unit == tu_count_; });
}
#endif

bool Parser::std_alias(u32 alias, bool block) {
    usize k = peek().kind == Tok::ColonColon ? 1 : 0;
#if FTLC_CUDA
    bool names_std = peek(k).kind == Tok::Ident && peek(k).sym == S_std;
    if (usize end; !names_std && !std_aliases_.empty() && peek(k + 1).kind == Tok::ColonColon)
        if (int ns = qual_chain(0, &end); ns > 0 && std_alias_in(u32(ns), peek(end).sym)) k = end, names_std = true;
    if (!names_std || peek(k + 1).kind != Tok::Semi) return false;
#else
    if (peek(k).kind != Tok::Ident || peek(k).sym != S_std || peek(k + 1).kind != Tok::Semi) return false;
#endif
    pos_ += k + 2;
    if (!in_runtime()) std_prefix_state_ = 1;
#if !FTLC_CUDA
    if (!block && cur_ns_) {
#endif
#if FTLC_CUDA
    if (!block && cur_ns_) std_aliases_.push_back({cur_ns_, alias, int(tu_count_)});
    rename_std_alias(alias, block || cur_ns_);
    return true;
}

void Parser::rename_std_alias(u32 alias, bool scoped) {
#else
        nss_.push_back({alias, cur_ns_, false, false, {}, {}, toks_[pos_ - 1].loc(), SIZE_MAX});
        declare(alias, EntryKind::Namespace, arena().make<u8>(), i64(nss_.size() - 1), toks_[pos_ - 1].loc());
    }
#endif
    int d = 0;
#if !FTLC_CUDA
    bool scoped = block || cur_ns_ != 0;
#endif
    for (usize i = pos_; i + 1 < toks_.size(); ++i) {
        Token& t = toks_[i];
        if (t.kind == Tok::Eof || (t.kind == Tok::Ident && t.sym == sym_tu_end_)) break;
        if (t.kind == Tok::LBrace) ++d;
        else if (t.kind == Tok::RBrace && d-- == 0 && scoped) break;
        if (t.kind == Tok::KwNamespace && toks_[i + 1].kind == Tok::Ident && toks_[i + 1].sym == alias
            && toks_[i + 2].kind == Tok::Assign) {
            for (int e = 0; toks_[i + 1].kind != Tok::Eof && !(toks_[i + 1].kind == Tok::Ident && toks_[i + 1].sym == sym_tu_end_)
                            && !(toks_[i + 1].kind == Tok::RBrace && e-- == 0); ++i)
                if (toks_[i + 1].kind == Tok::LBrace) ++e;
            continue;
        }
        if (t.kind != Tok::Ident || t.sym != alias) continue;
        Tok p = toks_[i - 1].kind;
        if (toks_[i + 1].kind == Tok::Semi
            && ((p == Tok::Assign && toks_[i - 3].kind == Tok::KwNamespace)
                || (p == Tok::KwNamespace && toks_[i - 2].kind == Tok::KwUsing))) {
            t.sym = S_std;
            continue;
        }
        if (toks_[i + 1].kind != Tok::ColonColon) continue;
        if (p == Tok::Dot || p == Tok::Arrow) continue;
        if (p == Tok::ColonColon) {
            Tok pp = toks_[i - 2].kind;
            if (pp == Tok::Ident || pp == Tok::Gt || pp == Tok::Shr || pp == Tok::RParen) continue;
        }
        t.sym = S_std;
    }
#if !FTLC_CUDA
    return true;
#endif
}

bool Parser::ranges_alias(u32 alias) {
    usize k = 0;
    if (is_ident(S_std) && peek(1).kind == Tok::ColonColon) k = 2;
    else if (const Entry* e = is(Tok::Ident) ? lookup(peek().sym) : nullptr;
             e && e->kind == EntryKind::Namespace && !std_child_ns(u32(e->value)))
        return false;
    String pre;
#if FTLC_CUDA
    if (auto known = is(Tok::Ident) && !k ? range_aliases_.find(peek().sym) : range_aliases_.end();
        known != range_aliases_.end()) {
        pre = known->second;
        if (pre == "__ranges_" && peek(1).kind == Tok::ColonColon && is_ident(S_views, 2)) pre = "__views_";
    } else if (is_ident(S_views, k))
#else
    if (is_ident(S_views, k))
#endif
        pre = "__views_";
    else if (is_ident(S_ranges, k)) {
        pre = "__ranges_";
        if (peek(k + 1).kind == Tok::ColonColon && is_ident(S_views, k + 2)) pre = "__views_";
    } else
        return false;
    while (!accept(Tok::Semi)) next();
    range_aliases_[alias] = pre;
    return true;
}

bool Parser::std_child_ns(u32 ns) const {
    return contains(std_ranges_ns_, ns);
}

u32 Parser::ranges_name(usize k, usize* len) const {
    u32 s = peek(k).sym;
    if (peek(k).kind != Tok::Ident || peek(k + 1).kind != Tok::ColonColon) return 0;
    auto alias = range_aliases_.find(s);
    String prefix = alias != range_aliases_.end() ? alias->second
        : is_ident(S_views, k)                    ? "__views_"
        : is_ident(S_ranges, k)                   ? "__ranges_"
                                                  : "";
    if (prefix.empty()) return 0;
    bool after_std = pos_ + k >= 2 && toks_[pos_ + k - 1].kind == Tok::ColonColon && toks_[pos_ + k - 2].sym == S_std
        && toks_[pos_ + k - 2].kind == Tok::Ident;
#if FTLC_CUDA
    if (!after_std && pos_ + k >= 2 && toks_[pos_ + k - 1].kind == Tok::ColonColon
        && toks_[pos_ + k - 2].kind == Tok::Ident)
        return 0;
#endif
    if (const Entry* e = after_std ? nullptr : lookup(s); e && e->kind != EntryKind::Var
        && !(e->kind == EntryKind::Namespace && std_child_ns(u32(e->value))))
        return 0;
    usize j = k + 2;
    if (prefix == "__ranges_" && is_ident(S_views, j) && peek(j + 1).kind == Tok::ColonColon) {
        prefix = "__views_";
        j += 2;
    }
    if (peek(j).kind != Tok::Ident) return 0;
    i64 m = interner().find(prefix + String(interner().name(peek(j).sym)));
    u32 mapped = m < 0 ? 0 : u32(m);
    if (Tok nk = peek(j + 1).kind; prefix == "__ranges_" && nk != Tok::LParen && nk != Tok::Lt && nk != Tok::ColonColon) {
        if (i64 o = interner().find("__ranges_obj_" + String(interner().name(peek(j).sym))); o >= 0) {
            u32 obj = u32(o);
            auto* self = const_cast<Parser*>(this);
            if (!lookup(obj) && self->decl_open_ && self->pending(obj)) self->declare_pending(obj);
            if (lookup(obj)) mapped = obj, m = o;
        }
    }
    if (m < 0) return 0;
    if (!lookup(mapped) && !is_concept_sym(mapped)) {
        auto* self = const_cast<Parser*>(this);
        if (self->decl_open_ && self->pending(mapped)) self->declare_pending(mapped);
        if (!lookup(mapped) && !is_concept_sym(mapped)) return 0;
    }
    *len = j - k;
    return mapped;
}

u32 Parser::ranges_callee(u32 sym, u32 mapped) {
    if (!interner().name(mapped).starts_with("__ranges_obj_")) return mapped;
    i64 m = interner().find("__ranges_" + String(interner().name(sym)));
    if (m < 0) return mapped;
    if (!lookup(u32(m)) && decl_open_ && pending(u32(m))) declare_pending(u32(m));
    return lookup(u32(m)) ? u32(m) : mapped;
}

[[gnu::noinline]] void Parser::range_using_rename() {
    if (!cxx() || in_runtime() || peek().kind != Tok::Ident || peek(1).kind == Tok::ColonColon
        || toks_[pos_ - 1].kind == Tok::ColonColon)
        return;
    if (const Entry* e = lookup(peek().sym); e && !e->rt) return;
    auto names = [&](auto& self, u32 c, u32 ns, int depth) -> bool {
        for (u32 x = ns;; x = nss_[x].parent) {
            if (x == c) return true;
            if (!x || !nss_[x].inl) break;
        }
        if (depth > 8) return false;
        for (u32 u : nss_[c].usings)
            if (u != c && self(self, u, ns, depth + 1)) return true;
        return false;
    };
    auto visible = [&](u32 ns) {
        for (auto& [d, u] : block_usings_)
            if (names(names, u, ns, 0)) return true;
        for (u32 c = cur_ns_;; c = nss_[c].parent) {
            if (names(names, c, ns, 0)) return true;
            if (c == 0) return false;
        }
    };
    auto member = [&] {
        for (Type* c = cur_class_; c && c->is_struct(); c = c->sd->outer)
            if (class_member_named(c, peek().sym) && !only_in_dependent_base(c, peek().sym)) return true;
        return false;
    };
    for (usize i = range_names_.size(); i-- > 0;)
        if (range_names_[i].sym == peek().sym && visible(range_names_[i].ns)
            && !(range_names_[i].depth == 0 && member())) {
            rename_here(peek(), peek(1).kind == Tok::LParen ? range_names_[i].call : range_names_[i].mapped);
            return;
        }
    if (range_usings_.empty() || member()) return;
    StringView n = interner().name(peek().sym);
    for (usize i = range_usings_.size(); i-- > 0;) {
        char buf[256];
        StringView pre = range_usings_[i].second;
        if (pre.size() + n.size() > sizeof buf) continue;
        std::memcpy(buf, pre.data(), pre.size());
        std::memcpy(buf + pre.size(), n.data(), n.size());
        i64 id = interner().find(StringView(buf, pre.size() + n.size()));
        if (id < 0) continue;
        u32 mapped = u32(id);
        if (!lookup(mapped) && decl_open_ && pending(mapped)) declare_pending(mapped);
        if (!lookup(mapped)) continue;
        rename_here(peek(), mapped);
        return;
    }
}

bool Parser::ranges_rename() {
    usize len;
    u32 mapped = ranges_name(0, &len);
    if (!mapped) return false;
    pos_ += len;
    rename_here(peek(), mapped);
    return true;
}

bool Parser::auto_paren_array() const {
    usize k = pos_;
    for (int d = 0; k > 0; --k) {
        Tok t = toks_[k - 1].kind;
        d += t == Tok::RBrack ? 1 : t == Tok::LBrack ? -1 : 0;
        if (d == 0 && t != Tok::RBrack && t != Tok::LBrack) break;
    }
    if (!k || toks_[k - 1].kind != Tok::RParen) return false;
    for (int d = 0; --k > 0;) {
        Tok t = toks_[k].kind;
        d += t == Tok::RParen ? 1 : t == Tok::LParen ? -1 : 0;
        if (d == 0) break;
    }
    if (k > 0 && toks_[k - 1].kind == Tok::KwAuto) return true;
    if (k < 2 || toks_[k - 1].kind != Tok::Comma) return false;
    for (usize j = k - 1, d = 0; j-- > 0;) {
        Tok t = toks_[j].kind;
        if (d == 0 && (t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace || t == Tok::Gt)) return false;
        if (d == 0 && t == Tok::KwAuto) return true;
        if (t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) ++d;
        else if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace) {
            if (d == 0) return false;
            --d;
        }
    }
    return false;
}

Type* Parser::declared_array(Type* base, i64 n) {
    if ((base->kind == TypeKind::Void || base->kind == TypeKind::Ref || base->kind == TypeKind::Func) && !in_runtime()
        && !(base->kind == TypeKind::Void && cxx() && auto_paren_array())) [[unlikely]]
        fatal(peek().loc(), "creating array of '{}'", Types::display(base));
    if (n > 0 && base->size && u64(n) > u64{0xFFFFFFFF} / base->size && !in_runtime())
        fatal(peek().loc(), "array of %lld elements of %u byte%s is too large (FTLC objects must be smaller than 4 GiB)",
              static_cast<long long>(n), base->size, base->size == 1 ? "" : "s");
    return array(base, n);
}

Expr* Parser::arg_at(const Vec<Expr*>& args, usize i) {
    if (i >= args.size())
        fatal(pos_ > 0 ? toks_[pos_ - 1].loc() : peek().loc(), "too few arguments to function call");
    return args[i];
}

[[gnu::always_inline]] const Token& Parser::peek(usize k) const {
    if (pos_ + k >= peek_lim_) [[unlikely]]
        return peek_slow(pos_ + k);
    check_peek_lim();
    return toks_[pos_ + k];
}

void Parser::check_peek_lim() const {
#ifdef FTL_CHECKED
    if (peek_lim_ > peek_limit())
        fatal(toks_[min(pos_, toks_.size() - 1)].loc(), "internal: peek_lim_ beyond a marked token position");
#endif
}

[[gnu::noinline]] const Token& Parser::peek_slow(usize p) const {
    if (p == split_pos_) return gt_tok_;
    if (p == rename_pos_) return rename_tok_;
    peek_lim_ = peek_limit();
    return toks_[min(p, toks_.size() - 1)];
}

[[gnu::always_inline]] const Token& Parser::next() {
    if (pos_ >= peek_lim_) [[unlikely]]
        return next_slow();
    check_peek_lim();
    return toks_[pos_++];
}

[[gnu::noinline]] const Token& Parser::next_slow() {
    if (pos_ == rename_pos_) {
        rename_pos_ = SIZE_MAX;
        ++pos_;
        return rename_tok_;
    }
    if (pos_ == split_pos_) {
        split_pos_ = SIZE_MAX;
        ++pos_;
        return gt_tok_;
    }
    if (pos_ + 1 >= toks_.size()) [[unlikely]]
        fatal(toks_.back().loc(), "unexpected end of file");
    peek_lim_ = peek_limit();
    return toks_[pos_++];
}

[[gnu::always_inline]] bool Parser::accept(Tok k) {
    if (!is(k)) return false;
    ++pos_;
    return true;
}

const Token& Parser::expect(Tok k) {
    if (!is(k)) [[unlikely]]
        return expect_failed(k);
    return next();
}

const Token& Parser::expect_failed(Tok k) {
    if (k == Tok::Semi && pos_ > 0 && toks_[pos_ - 1].line < peek().line && recoverable()
        && !recover_starts_.empty()) {
        diag_insert_after(toks_[pos_ - 1].loc());
        diag_label("add ';' here");
        diag_fix_insert_after(toks_[pos_ - 1].loc(), ";");
        error(peek().loc(), "expected ';'");
        return toks_[pos_ - 1];
    }
    if (String why = missing_member_type(); !why.empty()) fatal(peek(1).loc(), "{}", why);
    fatal(peek().loc(), "expected '{}' but found '{}'", token_name(k), token_name(peek().kind));
}

bool Parser::vector_size_marker(usize k) const {
    return peek(k + 1).kind == Tok::LParen && (is_ident(S___ftl_gvec_size, k) || is_ident(S___ftl_vector_size, k)
                                             || is_ident(S___ftl_mode, k));
}

int Parser::qual_chain_slow(usize k, usize* end, int ns) const {
    if (peek(k).kind == Tok::ColonColon && peek(k + 1).kind == Tok::Ident) {
        ns = 0;
        ++k;
    }
    while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) {
        u32 s = peek(k).sym;
#if FTLC_CUDA
        if (s == S_std && !(ns > 0 && lookup_in(u32(ns), s, false))) {
#else
        const Entry* own_std = s == S_std && ns > 0 ? lookup_in(u32(ns), s) : nullptr;
        if (s == S_std && !(own_std && own_std->kind == EntryKind::Namespace)) {
#endif
            if (ns < 0) ns = -2;
            k += 2;
            continue;
        }
#if FTLC_CUDA
        if (ns > 0 && std_alias_in(u32(ns), s)) {
            ns = qual_std;
            k += 2;
            continue;
        }
#endif
        const Entry* e = ns >= 0 ? lookup_in(u32(ns), s) : lookup(s);
        if (ns == -2 && e && e->kind == EntryKind::Namespace && nss_.size() > 1)
            if (const Entry* g = lookup_in(0, s, false); g && g->kind == EntryKind::Namespace) e = g;
        if (e && ns < 0
            && (e->kind == EntryKind::Var || e->kind == EntryKind::EnumConst || e->kind == EntryKind::Func
                || (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class))) {
            type_lookup_ = true;
            const Entry* t = lookup(s);
            type_lookup_ = false;
            if (t && t->kind == EntryKind::Namespace) e = t;
            else
                for (usize i = table_[s].size(); i-- > 0 && e->kind != EntryKind::Namespace;)
                    if (table_[s][i].kind == EntryKind::Namespace) e = &table_[s][i];
        }
        if (!e && ns == -2 && interner().name(s).ends_with("literals")) {
            k += 2;
            continue;
        }
        if (ns == -2 && e && !e->rt && !e->in_std && s < table_.size())
            for (usize i = table_[s].size(); i-- > 0;)
                if (const Entry& o = table_[s][i]; o.kind == EntryKind::Namespace && (o.rt || o.in_std)) {
                    e = &o;
                    break;
                }
        if (!e || e->kind != EntryKind::Namespace) break;
        if (ns == -2 && !e->rt && !e->in_std) break;
        if (std_child_ns(u32(e->value)) && (is_ident(S_ranges, k) || is_ident(S_views, k))
            && peek(k + 2).kind == Tok::Ident && !lookup_in(u32(e->value), peek(k + 2).sym))
            break;
        ns = int(e->value);
        k += 2;
    }
    *end = k;
    return ns;
}

int Parser::skip_qualifiers(int start) {
    usize end;
    int ns = qual_chain(0, &end, start);
    pos_ += end;
    return ns;
}

bool Parser::std_name_hidden(const Entry* e) const {
    const Entry* u = peek().kind == Tok::Ident ? lookup(peek().sym) : nullptr;
    return u && u != e && !u->rt;
}

const Entry* Parser::lookup_q(int q, u32 sym) const {
    need_decl(sym);
    if (q == -2) {
        if (sym < table_.size())
            for (usize i = table_[sym].size(); i-- > 0;) {
                const Entry& u = table_[sym][i];
                if (!u.rt && u.in_std && u.depth == 0 && !in_runtime()
                    && ((u.kind == EntryKind::Template && static_cast<const TemplateDef*>(u.p)->is_class
                         && !static_cast<const TemplateDef*>(u.p)->class_fwd)
                        || (u.kind == EntryKind::Type
                            && (!class_head_name(static_cast<const Type*>(u.p), sym)
                                || (static_cast<const Type*>(u.p)->is_struct()
                                    && static_cast<const Type*>(u.p)->sd->complete))))
                    || (u.in_std && !u.rt && u.depth == 0 && u.kind == EntryKind::Type
                        && static_cast<Type*>(u.p)->is_struct() && static_cast<Type*>(u.p)->sd->shadows_lib))
                    return &u;
                if (u.rt && u.depth == 0 && !ns_effective(u.ns)) {
                    if (i + 1 == table_[sym].size() && (class_frames_.empty() || !frame_entry(sym, false))) break;
                    return &u;
                }
            }
#if !FTLC_CUDA
        const Entry* e = nss_.size() > 1 ? lookup_in(0, sym, false) : lookup(sym);
#endif
#if !FTLC_CUDA
        if (e && e->depth == 0 && !e->rt && !e->in_std && !in_runtime()) {
#endif
#if FTLC_CUDA
        const Entry* e = lookup_in(0, sym, false);
        if (e && !e->rt && !e->in_std && !in_runtime()) {
            for (const Entry& u : table_[sym])
                if (u.kind == EntryKind::Func && !u.depth && !u.ns && !(view_filter_ && entry_hidden(sym, u)))
                    for (const Func* f = static_cast<const Func*>(u.p); f; f = f->next_overload)
                        if (f->runtime) return &u;
            for (usize i = table_[sym].size(); i-- > 0;)
                if (const Entry& u = table_[sym][i]; u.in_std && !u.rt && !u.depth) return &u;
#else
            if (e->kind == EntryKind::Func)
                for (const Func* f = static_cast<const Func*>(e->p); f; f = f->next_overload)
                    if (f->runtime) return e;
#endif
            return nullptr;
        }
        return e;
    }
    return q >= 0 ? lookup_in(u32(q), sym) : lookup(sym);
}

u32 Parser::ns_effective(u32 n) const {
    while (n && nss_[n].inl) n = nss_[n].parent;
    return n;
}

u32 Parser::ns_depth(u32 n) const {
    u32 d = 0;
    for (; n; n = nss_[n].parent) ++d;
    return d;
}

#if FTLC_CUDA
u32 Parser::shown_in(u32 n) const {
    while (nss_[n].inl && !encloses(n, cur_ns_)) n = nss_[n].parent;
    if (encloses(n, cur_ns_)) return n;
    int up = ns_rank(n);
    if (up < 0) return UINT32_MAX;
    u32 at = cur_ns_;
    while (up-- > 0) at = nss_[at].parent;
    return at;
}

#endif
bool Parser::using_visible(usize at) const {
#if !FTLC_CUDA
    if (at < tu_start_ && !foreign_pos() && !using_views_.empty() && !class_inst_depth_ && !(fn_ && fn_->inst_depth)
        && tu_count_ < parse_setup.unit_reads->size())
        if (auto it = using_views_.find(at); it != using_views_.end() && it->second.first != tu_count_
            && !(it->second.second && reads_have((*parse_setup.unit_reads)[tu_count_], it->second.second)))
            return false;
#endif
#if FTLC_CUDA
    const auto it = using_views_.empty() ? using_views_.end() : using_views_.find(at);
    if (at < tu_start_ && it != using_views_.end() && unseen_here(Places(it->second))) return false;
    if (at && in_runtime()) return false;
    if (at <= pos_) return true;
    return it != using_views_.end() && it->second.second && unit_of(at) != unit_of(pos_);
}

void Parser::note_name(u32 sym, u32 ns, const void* p, i64 value, SrcLoc loc) {
    note_fn_place(sym, loc);
    if (many_places(sym)) name_places_[{sym, ns, p, value}].push_back({reading_unit(), read_of_line(loc.line)});
}

bool Parser::in_place_of_earlier(u32 sym, const Entry& e) const {
    if (pos_ >= tu_start_ || e.seq <= tu_start_seq_) return false;
    const auto it = tu_prev_names_.find(sym);
    if (it == tu_prev_names_.end()) return false;
    const u32 unit = reading_unit(), at = seq_at(pos_);
    return any_of(it->second, [&](const EarlierName& n) {
        return n.first <= unit && unit <= n.last && n.entry.ns == e.ns && n.entry.kind == e.kind && n.entry.seq <= at;
    });
}

bool Parser::entry_hidden(u32 sym, const Entry& e) const {
    if (e.rt || e.depth != 0 || view_reach_ == Reach::All || in_runtime() || !cxx()) return false;
    if (in_place_of_earlier(sym, e)) return false;
    const bool own_class = e.kind == EntryKind::Type && class_head_name(static_cast<const Type*>(e.p), sym);
    if (own_class && !static_cast<const Type*>(e.p)->is_enum) return view_hides(e.p);
    if (!many_places(sym) || e.kind == EntryKind::Namespace || e.kind == EntryKind::Var) return false;
    auto all_hidden = [&](const Func* f) {
        for (; f; f = f->next_overload)
            if (!fn_hidden(f)) return false;
        return true;
    };
    if (e.kind == EntryKind::Func && static_cast<const Func*>(e.p)->ns == e.ns)
        return all_hidden(static_cast<const Func*>(e.p));
    if (const auto* td = e.kind == EntryKind::Template ? static_cast<const TemplateDef*>(e.p) : nullptr;
        td && !td->is_class && !td->is_var && !td->is_alias) {
        for (const TemplateDef* t = td; t; t = t->next)
            if (!fn_hidden(t)) return false;
        return all_hidden(td->plain);
    }
    auto it = name_places_.find({sym, e.ns, e.p, e.kind == EntryKind::EnumConst ? e.value : 0});
    return it != name_places_.end() && unseen_here(it->second, view_reach_ != Reach::Text);
}

const Entry* Parser::entry_of_scope(u32 sym, u32 ns, const Entry* found) const {
    if (!many_places(sym) || sym >= table_.size()) return found;
    if (found && found->depth == 0 && found->ns == ns && !found->rt && !entry_hidden(sym, *found)) return found;
    const Vec<Entry>& st = table_[sym];
    for (usize i = st.size(); i-- > 0;)
        if (st[i].depth == 0 && st[i].ns == ns && !st[i].rt && st[i].kind == EntryKind::Template) return &st[i];
    return found;
}

bool Parser::only_friends(const Entry& e) const {
    if (e.kind == EntryKind::Func) {
        for (const Func* f = static_cast<const Func*>(e.p); f; f = f->next_overload)
            if (!f->hidden_in || !f->hidden_in->is_class()) return false;
        return true;
    }
    if (e.kind != EntryKind::Template || friend_tmpls_.empty()) return false;
    const TemplateDef* td = static_cast<const TemplateDef*>(e.p);
    if (td->plain) return false;
    for (; td; td = td->next)
        if (!friend_tmpls_.contains(td)) return false;
    return true;
}

bool Parser::c_library_function(const Entry& e) const {
    const TemplateDef* td = e.kind == EntryKind::Template ? static_cast<const TemplateDef*>(e.p) : nullptr;
    if (td && td->is_class) td = nullptr;
    const Func* f = e.kind == EntryKind::Func ? static_cast<const Func*>(e.p) : td ? td->plain : nullptr;
    const u32 name = td ? td->name : f ? f->name : 0;
    while (f && !f->c_runtime) f = f->next_overload;
    if (f) return std::ranges::none_of(f->ty->params, [](const Type* t) { return t->is_float(); }) || math_included();
    static const u32 sym_abs = interner().intern("abs");
    return e.rt && name && (name == sym_abs || (math_included() && c_function_headers(interner().name(name))));
#else
    return at <= pos_ || in_runtime();
#endif
}

const Entry* Parser::lookup_in(u32 ns, u32 sym, bool via_using, NsSeen* seen) const {
    return class_before_colons(sym, lookup_in_ns(ns, sym, via_using, seen));
}
const Entry* Parser::lookup_in_ns(u32 ns, u32 sym, bool via_using, NsSeen* seen) const {
    need_decl(sym);
    if (sym >= table_.size()) return nullptr;
    const auto& st = table_[sym];
#if FTLC_CUDA
    const Entry *unnamed = nullptr, *friends = nullptr, *library = nullptr;
    bool hidden = false;
#else
    const Entry *unnamed = nullptr, *unread = nullptr;
#endif
    for (usize i = st.size(); i-- > 0;) {
        if (st[i].depth != 0 || type_lookup_hides(st[i])) continue;
#if !FTLC_CUDA
        if (view_filter_ && st[i].kind == EntryKind::Type && !st[i].rt && view_hides(st[i].p)) [[unlikely]]
            continue;
#endif
        if (st[i].member
            && (st[i].kind != EntryKind::Type || !static_cast<Type*>(st[i].p)->is_struct()
                || static_cast<Type*>(st[i].p)->sd->outer || static_cast<Type*>(st[i].p)->sd->name != sym))
            continue;
        u32 n = st[i].ns;
        bool via_unnamed = false;
        if (view_filter_ && !st[i].rt && n != ns && anon_ns_hides(n)) [[unlikely]]
            continue;
        while (n != ns && n && nss_[n].inl) via_unnamed |= nss_[n].sym == 0, n = nss_[n].parent;
#if FTLC_CUDA
        if (n != ns) continue;
        if (view_filter_ && entry_hidden(sym, st[i])) [[unlikely]] {
            hidden = true;
            continue;
        }
        if (!st[i].rt && only_friends(st[i])) {
            if (!friends) friends = &st[i];
            continue;
        }
        if (via_using && !ns && st[i].rt && cxx() && !in_runtime()
            && ((names_type(unnamed) && !c_function_headers(interner().name(sym))) || !c_library_function(st[i]))) {
            if (!library) library = &st[i];
#else
        if (n != ns || (unread && st[i].kind != EntryKind::Type)) continue;
        if (!unread && view_filter_ && !st[i].rt && (st[i].kind == EntryKind::Func || st[i].kind == EntryKind::Template)
            && fn_name_hidden(sym, st[i])) [[unlikely]] {
            unread = &st[i];
#endif
            continue;
        }
        if (!via_unnamed) return &st[i];
        if (!unnamed) unnamed = &st[i];
    }
#if FTLC_CUDA
    if (unnamed || friends) return unnamed ? unnamed : friends;
#else
    if (unnamed) return unnamed;
    if (unread) return unread;
#endif
    if (via_using && !nss_[ns].usings.empty()) {
        NsSeen local;
        if (!seen) seen = &local, seen->visit(ns);
        for (usize i = 0; i < nss_[ns].usings.size(); ++i) {
            u32 u = nss_[ns].usings[i];
            if (u != ns && using_visible(nss_[ns].using_pos[i]) && !demand_hidden(nss_[ns].using_pos[i]) && seen->visit(u))
                if (const Entry* e = lookup_in(u, sym, true, seen)) return e;
        }
    }
#if FTLC_CUDA
    if (library) return library;
#endif
    if (via_using && ns && nss_[ns].using_std_pos
        && (nss_[ns].using_std_pos == SIZE_MAX || using_visible(nss_[ns].using_std_pos)))
        for (usize i = st.size(); i-- > 0;)
            if (st[i].rt && st[i].depth == 0 && st[i].ns == 0) return &st[i];
    static const u32 sym_pmr = interner().intern("pmr");
    if (ns && !nss_[ns].parent && nss_[ns].sym == sym_pmr && !interner().name(sym).starts_with("__")) {
        String alt = "__ftl_pmr_";
        alt += interner().name(sym);
        i64 f = interner().find(alt);
        u32 a = u32(f);
        if (f >= 0) need_decl(a);
        if (f >= 0 && a < table_.size())
            for (const Entry& x : table_[a])
                if (x.rt && x.depth == 0) return &x;
    }
#if FTLC_CUDA
    if (!hidden) return nullptr;
    Override wider(view_reach_, Reach(int(view_reach_) + 1));
    return lookup_in(ns, sym, false);
#else
    return nullptr;
#endif
}

String Parser::ns_prefix(u32 n) const {
    String s;
    ns_prefix_to(n, s);
    return s;
}

void Parser::ns_prefix_to(u32 n, String& s) const {
    if (!n) return;
    if (n >= ns_prefixes_.size()) ns_prefixes_.resize(nss_.size());
    String& p = ns_prefixes_[n];
    if (p.empty()) {
        ns_prefix_to(nss_[n].parent, p);
        if (nss_[n].sym) {
            p += interner().name(nss_[n].sym);
        } else {
            p += "(anonymous";
            p += std::to_string(n);
            p += ")";
        }
        p += "::";
    }
    s += p;
}

const Entry* Parser::lookup_ns(const Vec<Entry>& st, u32 sym, bool* local, const Entry* skip) const {
    const Entry* best = nullptr;
    int best_rank = 1 << 30;
#if FTLC_CUDA
    bool hidden = false;
#endif
    bool chain_only = st.size() >= 16 && block_usings_.empty();
    for (u32 a = cur_ns_; chain_only; a = nss_[a].parent) {
        chain_only = nss_[a].usings.empty();
        if (!a) break;
    }
    for (usize i = st.size(); i-- > 0;) {
        const Entry& x = st[i];
        if (chain_only && x.ns && x.depth == 0 && !nss_[x.ns].inl && !encloses(x.ns, cur_ns_)) continue;
        if (x.depth != 0 && local) *local = true;
        if (type_lookup_hides(x)) continue;
        if (x.depth != 0) {
            if (x.depth < floor_) continue;
            return &x;
        }
#if !FTLC_CUDA
        if (view_filter_ && !x.rt && (x.kind == EntryKind::Type || class_template_entry(x)) && view_hides(x.p)) [[unlikely]]
            continue;
#endif
        if (view_filter_ && !x.rt && x.kind == EntryKind::Namespace && ns_view_hides(u64(x.value))) [[unlikely]]
            continue;
        if (view_filter_ && !x.rt && anon_ns_hides(x.ns)) [[unlikely]]
            continue;
#if !FTLC_CUDA
        if (skip && (&x == skip || fn_name_hidden(sym, x))) continue;
#endif
#if FTLC_CUDA
        if (view_filter_ && entry_hidden(sym, x)) [[unlikely]] {
            hidden = true;
            continue;
        }
        if (&x == skip) continue;
#endif
        int r = x.rt && !ns_effective(x.ns) ? lib_rank(sym) : ns_rank(x.ns);
#if !FTLC_CUDA
        if (!x.rt && in_runtime() && r >= 0) r += 1 << 20;
#endif
#if FTLC_CUDA
        if (!x.rt && in_runtime() && r >= 0) r += 1 << 20;
        if (x.rt && x.kind == EntryKind::Namespace && !in_runtime() && r >= 0) r += 1 << 20;
#endif
        bool over_member = best && best->member && !x.member && !x.rt;
        bool nearer = best && r == best_rank && x.ns != best->ns && x.member == best->member && encloses(x.ns, cur_ns_)
            && encloses(best->ns, x.ns);
        bool direct = best && r == best_rank && x.kind == EntryKind::Namespace && best->kind == EntryKind::Namespace
            && encloses(x.ns, cur_ns_) && !encloses(best->ns, cur_ns_);
#if FTLC_CUDA
        bool over_friends = best && r == best_rank && x.ns != best->ns && !best->rt && only_friends(*best);
        bool lower = r < best_rank && !(x.member && best && !best->member);
        if (r >= 0 && (over_member || nearer || direct || over_friends || lower)) {
#else
        if (r >= 0 && (over_member || nearer || direct || (r < best_rank && !(x.member && best && !best->member)))) {
#endif
            best = &x;
            best_rank = r;
#if FTLC_CUDA
            if (!r && x.ns == cur_ns_ && !x.member && !only_friends(x)) break;
#else
            if (!r && x.ns == cur_ns_ && !x.member) break;
#endif
        }
    }
    if (view_filter_ && !skip && sym < ns_dup_syms_.size() && ns_dup_syms_[sym] && best && best->kind == EntryKind::Namespace
        && !best->rt && ns_view_hides(u64(best->value)))
        if (const Entry* other = lookup_ns(st, sym, nullptr, best)) return other;
#if !FTLC_CUDA
    if (view_filter_ && !skip && best && st.size() > 1 && (best->kind == EntryKind::Func || best->kind == EntryKind::Template)
        && fn_name_hidden(sym, *best)) [[unlikely]] {
        for (const Entry& x : st)
            if (x.kind == EntryKind::Type && x.depth == 0 && x.ns == best->ns && !x.rt && !view_hides(x.p)) return &x;
#endif
#if FTLC_CUDA
    if (!best && hidden) [[unlikely]] {
        Override wider(view_reach_, Reach(int(view_reach_) + 1));
        return lookup_ns(st, sym, local, skip);
#else
        if (const Entry* other = lookup_ns(st, sym, nullptr, best); other && (fn_ || best->ns != cur_ns_ || other->ns == cur_ns_))
            return other;
#endif
    }
    return best;
}

int Parser::lib_rank(u32 sym) const {
    if (sym < ns_lib_syms_.size() && ns_lib_syms_[sym])
        for (u32 a = cur_ns_, k = 0;; a = nss_[a].parent, ++k) {
            if (ns_lib_funcs_.contains(u64(a) << 32 | sym)) return int(k);
            if (!a) break;
        }
    return int(ns_depth(cur_ns_));
}

u32 Parser::label_sym(u32 sym) const {
    for (usize k = local_labels_.size(); k-- > 0;)
        if (local_labels_[k].sym == sym) return local_labels_[k].own;
    return sym;
}

void Parser::pop_scope() {
    while (!local_labels_.empty() && local_labels_.back().depth >= depth()) local_labels_.pop_back();
    for (u32 sym : scopes_.back()) table_[sym].pop_back(), forget_lookup(sym);
    if (lookup_gen_depth_ >= depth() && depth() > 0) [[unlikely]] {
        ++lookup_gen_;
        lookup_gen_depth_ = depth() - 1;
    }
    while (!block_tags_.empty() && block_tags_.back().depth >= depth()) {
        const BlockTag& b = block_tags_.back();
        if (b.outer) tags_[b.key] = b.outer;
        else tags_.erase(b.key);
        block_tags_.pop_back();
    }
    while (!class_frames_.empty() && class_frames_.back().depth == depth()) {
        --class_frames_.back().snap->users;
        class_frames_.pop_back();
    }
    scopes_.pop_back();
    for (; !block_defaults_.empty() && block_defaults_.back().depth > depth(); block_defaults_.pop_back())
        block_defaults_.back().f->defaults = std::move(block_defaults_.back().outer);
    while (!block_usings_.empty() && block_usings_.back().first > depth()) block_usings_.pop_back();
    while (!range_usings_.empty() && range_usings_.back().first > depth()) range_usings_.pop_back();
    while (!range_names_.empty() && range_names_.back().depth > depth()) range_names_.pop_back();
    while (!lib_usings_.empty() && lib_usings_.back().first > depth()) lib_usings_.pop_back();
}

void Parser::note_overload_decl(u32 sym) {
    if (!cxx()) return;
    if (sym >= op_sym_.size()) op_sym_.resize(max<usize>(sym + 64, op_sym_.size() * 2), 0);
    if (!op_sym_[sym]) op_sym_[sym] = interner().name(sym).starts_with("operator") ? 2 : 1;
    if (op_sym_[sym] == 2) note_lookup_change();
}

void Parser::note_lookup_change() {
    ++lookup_gen_;
    lookup_gen_depth_ = max(lookup_gen_depth_, depth());
}

Type* Parser::pattern_pack(usize from, usize to) {
    usize ell = toks_[to].kind == Tok::Ellipsis ? to + 1 : to;
    while (ell > from && !(toks_[ell - 1].kind == Tok::Ellipsis && (ell > to || toks_[ell].kind == Tok::Ident)))
        --ell;
    Vec<Pair<usize, usize>> inner;
    if (ell > from) inner_expansions(from, ell - 1, inner);
    for (usize k = from, ii = 0; k < to; ++k)
        if (ii < inner.size() && k >= inner[ii].first) k = inner[ii++].second;
        else if (toks_[k].kind == Tok::Ident)
            if (const Entry* e = lookup(toks_[k].sym); e && e->kind == EntryKind::Type) {
                Type* t = static_cast<Type*>(e->p);
                if (t->kind == TypeKind::TParam && t->pack) {
                    pattern_pack_sym_ = toks_[k].sym;
                    return t;
                }
            }
    return nullptr;
}

u32 Parser::delete_reason() {
    if (!is(Tok::LParen)) return 0;
    if (!lex_options.cxx26) fatal(peek().loc(), "a deletion reason requires C++26");
    next();
    if (!is(Tok::StrLit) || (peek().suffix & (SufWide | u8(SufStr8))))
        fatal(peek().loc(), "expected an ordinary string literal as the deletion reason");
    if (peek().suffix & SufUnevalEscape)
        fatal(peek().loc(), "numeric and conditional escapes are not allowed in a deletion reason");
    u32 reason = next().str + 1;
    expect(Tok::RParen);
    return reason;
}

void Parser::note_deleted_template(TemplateDef* td, usize semi) {
    usize after = semi;
    if (semi && toks_[semi - 1].kind == Tok::RParen && !td->static_data && !td->is_var)
        after = opener(semi - 1);
    if (after != SIZE_MAX && after >= 2 && toks_[after - 2].kind == Tok::Assign && toks_[after - 1].kind == Tok::Ident
        && toks_[after - 1].sym == S_delete) {
        if (after != semi) {
            Override saved(pos_, after);
            delete_reasons_[td] = delete_reason();
        }
        td->deleted = deleted_templates_ = true;
#if !FTLC_CUDA
        if (view_filter_) tu_view_decls_[td].push_back({static_cast<u32>(tu_count_), read_of_line(toks_[semi].loc().line)});
#endif
    }
}

bool Parser::hidden_friend(Func* m) const {
    if (m->friend_of()) return true;
    return m->inst_of && friend_tmpls_.contains(m->inst_of);
}

[[noreturn]] void Parser::nesting_exceeded() {
    soft_depth = 0;
    recover_jmp = nullptr;
    fatal(peek().loc(), "expressions or statements nested deeper than %u levels", max_nest_depth);
}

[[gnu::noinline]] u32 Parser::seq_at_search(usize pos) const {
    usize lo = 0, hi = decl_ranges_.size();
    while (lo < hi) {
        usize mid = (lo + hi) / 2;
        if (decl_ranges_[mid].start <= pos) lo = mid + 1;
        else hi = mid;
    }
    if (lo == 0 || pos >= decl_ranges_[lo - 1].end) return UINT32_MAX;
    seq_hit_ = lo;
    return decl_ranges_[lo - 1].seq;
}

[[gnu::noinline]] bool Parser::declare_special(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc) {
    if (!lx_.asm_labels.empty() && kind == EntryKind::Var)
        if (u32 label = asm_label(sym, loc)) {
            lx_.asm_labels.erase(u64{sym} << 32 | loc.line);
            declare(sym, kind, p, value, loc);
            if (!lookup_in(0, label, false)) {
                u32 ns = exchange(cur_ns_, 0);
                declare(label, kind, p, value, loc);
                cur_ns_ = ns;
            }
            return true;
        }
    if (sym == anon_decl_name_ && sym) {
        anon_decl_name_ = 0;
        if (kind == EntryKind::Var) {
            declare(sym, kind, p, value, loc);
            bind_anon_union(static_cast<Var*>(p), loc);
            return true;
        }
    }
    return false;
}

void Parser::declare(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc) {
    if (((!lx_.asm_labels.empty() && kind == EntryKind::Var) || (sym == anon_decl_name_ && sym))
        && declare_special(sym, kind, p, value, loc)) [[unlikely]]
        return;
    if (sym < decl_pending_.size() && (decl_pending_[sym] & 1) && (depth() == 0 || member_loads_pending(sym)))
        declare_pending(sym, 0);
    if (sym < table_.size() && !force_global_ && (sym != lazy_decl_sym_ || !lazy_decl_sym_)) {
        u32 d = u32(scopes_.n - 1);
        Vec<Entry>& stack = table_[sym];
        if (d > 0
            && (stack.empty() || stack.back().depth != d
                || (class_body_depth_ > 0 && stack.back().member && !view_on_
                    && (kind == EntryKind::EnumConst ? stack.back().kind == kind
                                                     : (kind == EntryKind::Type || kind == EntryKind::Template)
                                                           && (stack.back().kind == EntryKind::Type
                                                               || stack.back().kind == EntryKind::Template))))) {
            if (d == cond_body_depth_ && !stack.empty() && stack.back().depth == cond_decl_depth_
                && cond_decl_depth_ >= floor_ && !stack.back().member && stack.back().kind == EntryKind::Var
                && !static_cast<Var*>(stack.back().p)->cap_ref) [[unlikely]]
                redeclared_in_body(sym, loc);
            stack.push_back(
                {kind, d, p, value, in_runtime(), cur_ns_,
                 class_body_depth_ > 0
                     && (kind == EntryKind::Type || kind == EntryKind::EnumConst || kind == EntryKind::Template),
                 in_user_std_}
            );
            scopes_.v[d].push_back(sym);
            forget_lookup(sym);
            if (kind == EntryKind::Func || kind == EntryKind::Template) note_overload_decl(sym);
            return;
        }
    }
    declare_checked(sym, kind, p, value, loc);
}

bool Parser::class_head_name(const Type* t, u32 sym) const {
    if (t->is_enum) {
        const EnumDef* d = enum_def(t);
        StringView n = interner().name(sym);
        return d && d->key.size() >= n.size() && d->key.ends_with(n)
            && (d->key.size() == n.size() || d->key[d->key.size() - n.size() - 1] == ':');
    }
    return t->kind == TypeKind::Struct && t->sd && t->sd->name == sym && !t->sd->tmpl;
}

bool Parser::class_scoped(u32 sym, EntryKind kind, void* p) const {
    return cxx() && (kind == EntryKind::Type || kind == EntryKind::Template || kind == EntryKind::EnumConst)
        && !(kind == EntryKind::Type && class_head_name(static_cast<Type*>(p), sym) && !static_cast<Type*>(p)->is_enum
             && !static_cast<Type*>(p)->sd->outer);
}

[[gnu::noinline]] void Parser::type_below_function(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc) {
    auto& stack = table_[sym];
    if (!view_filter_ || depth() != 0 || class_body_depth_ || in_runtime()
        || any_of(stack, [&](const Entry& x) { return x.kind == EntryKind::Type && x.p == p; }))
        return;
    tu_view_decls_[p].push_back({static_cast<u32>(tu_count_), read_of_line(loc.line ? loc.line : peek().loc().line)});
    stack.insert(stack.end() - 1, {kind, 0, p, value, false, cur_ns_});
    if (SrcLoc at = loc.line ? loc : peek().loc(); in_tu_main(at)) tu_local(sym, p, at);
    scopes_[0].push_back(sym);
}

void Parser::declare_checked(u32 sym, EntryKind kind, void* p, i64 value, SrcLoc loc) {
    if (view_on_) [[unlikely]]
        note_decl(sym, kind, p, loc);
    if (kind == EntryKind::Func || kind == EntryKind::Template) note_overload_decl(sym);
    if (sym >= table_.size()) table_.resize(sym + 64);
    if (is_concept_sym(sym) && depth() == 0 && class_body_depth_ == 0 && !in_runtime()) [[unlikely]]
        for (const ConceptDef* c = concept_defs_.find(sym)->second; c; c = c->other)
            if (c->ns == cur_ns_ && c->unit == tu_count_ && c->expr_pos >= user_start_)
                fatal(loc, "redefinition of concept '{}' as a different kind of entity", interner().name(sym));
    forget_lookup(sym);
    auto& stack = table_[sym];
    if ((force_global_ || (sym == lazy_decl_sym_ && lazy_decl_sym_)) && depth() > 0) {
        usize i = 0;
        while (i < stack.size() && stack[i].depth == 0) ++i;
        stack.insert(stack.begin() + i, {kind, 0, p, value, in_runtime(), cur_ns_});
        if (pos_ >= first_pass_end_) stack[i].seq = ++decl_seq_;
        scopes_[0].push_back(sym);
        return;
    }
    if (demand_reading_ && depth() == 0 && in_runtime() && !stack.empty() && stack.back().depth == 0 && !stack.back().rt) {
        usize i = stack.size();
        while (i > 0 && stack[i - 1].depth == 0 && !stack[i - 1].rt) --i;
        stack.insert(stack.begin() + i, {kind, 0, p, value, true, cur_ns_});
        scopes_[0].push_back(sym);
        return;
    }
    bool shadows_runtime = !stack.empty() && stack.back().rt && (!in_runtime() || in_c_lib());
    bool member_shadow = class_body_depth_ > 0 && body_class_ && depth() == 0
        && (class_scoped(sym, kind, p)
            || ((kind == EntryKind::Type || kind == EntryKind::Template) && !stack.empty() && stack.back().depth == 0
                && !stack.back().member));
    if (cxx() && kind == EntryKind::Type && !stack.empty() && stack.back().depth == depth()
        && stack.back().ns == cur_ns_ && !member_shadow
        && (stack.back().kind == EntryKind::EnumConst || stack.back().kind == EntryKind::Var
            || stack.back().kind == EntryKind::Func)
        && (static_cast<Type*>(p)->is_enum || static_cast<Type*>(p)->is_struct()) && !stack.back().rt)
        return type_below_function(sym, kind, p, value, loc);
    if (cxx() && kind == EntryKind::Type && !stack.empty() && stack.back().depth == depth() && depth() == 0
        && stack.back().ns == cur_ns_ && stack.back().kind == EntryKind::Template && !stack.back().rt
        && !static_cast<TemplateDef*>(stack.back().p)->is_class && !static_cast<TemplateDef*>(stack.back().p)->is_alias
        && static_cast<Type*>(p)->is_struct())
        return type_below_function(sym, kind, p, value, loc);
    if (!cxx() && kind == EntryKind::Type && c_enum(static_cast<Type*>(p)) && !stack.empty()
        && stack.back().depth == depth() && !stack.back().rt
        && (stack.back().kind == EntryKind::Var || stack.back().kind == EntryKind::EnumConst
            || stack.back().kind == EntryKind::Func
            || (stack.back().kind == EntryKind::Type && value == 1 && stack.back().value == 0 && stack.back().p != p))) {
        Entry top = take_back(stack);
        declare_checked(sym, kind, p, value, loc);
        table_[sym].push_back(top);
        return;
    }
    bool no_conflict = cxx() && (kind == EntryKind::Var || kind == EntryKind::EnumConst) && !stack.empty()
        && stack.back().kind == EntryKind::Type && class_body_depth_ == 0 && (!stack.back().rt || in_runtime())
        && class_head_name(static_cast<Type*>(stack.back().p), sym);
#if FTLC_CUDA
    if (cxx() && kind == EntryKind::Var && !stack.empty() && stack.back().kind == EntryKind::Type && depth() > 0) {
        const Type* t = static_cast<Type*>(stack.back().p);
        no_conflict |= t->is_class() && t->sd->tmpl && t->sd->tmpl->name == sym;
    }
#endif
    no_conflict |= !cxx()
        && (kind == EntryKind::Var || kind == EntryKind::EnumConst
            || (kind == EntryKind::Type && value == 0 && !stack.empty() && stack.back().value == 1
                && stack.back().p != p))
        && !stack.empty() && stack.back().kind == EntryKind::Type && !stack.back().rt && c_enum_tags_.contains(sym)
        && c_enum_tags_[sym] == stack.back().p;
    no_conflict |= kind == EntryKind::Var && decl_internal_ && depth() == 0 && !stack.empty()
        && stack.back().kind == EntryKind::Var
        && (in_tu_main(loc.line ? loc : peek().loc())
            || (tu_main_lines_ && header_static_again(&stack.back(), loc.line ? loc : peek().loc())));
#if FTLC_CUDA
    const auto* tmpl = kind == EntryKind::Template ? static_cast<TemplateDef*>(p) : nullptr;
    const bool placed = view_filter_ && depth() == 0 && class_body_depth_ == 0 && !in_runtime() && cxx()
        && kind != EntryKind::Namespace && (kind != EntryKind::Func || static_cast<Func*>(p)->ns != cur_ns_)
        && (!tmpl || tmpl->is_class || tmpl->is_var || tmpl->is_alias);
    if (placed) note_fn_place(sym, loc.line ? loc : peek().loc());
#endif
    no_conflict |= kind == EntryKind::Var && !decl_internal_ && !stack.empty() && header_static_unseen(&stack.back());
    if (!stack.empty() && stack.back().depth == depth() && kind != EntryKind::Func
        && stack.back().kind != EntryKind::Func && !shadows_runtime && kind != EntryKind::Namespace
        && (cxx() || stack.back().kind != EntryKind::Namespace)
        && (depth() > 0 || stack.back().ns == cur_ns_)
#if FTLC_CUDA
        && !(view_filter_ && entry_hidden(sym, stack.back()))
#else
        && !(view_filter_ && !stack.back().rt && (stack.back().kind == EntryKind::Type || class_template_entry(stack.back()))
             && view_hides(stack.back().p))
#endif
        && !(
            (kind == EntryKind::Type || kind == EntryKind::Template || kind == EntryKind::EnumConst)
            && stack.back().kind == kind
            && (stack.back().p == p
                || (kind == EntryKind::Type && same_type_cv(static_cast<Type*>(stack.back().p), static_cast<Type*>(p))))
            && (stack.back().value == value || kind == EntryKind::Type)
        )
        && !(
            kind == EntryKind::Template && stack.back().kind == EntryKind::Type
            && static_cast<Type*>(stack.back().p)->is_class() && static_cast<Type*>(stack.back().p)->sd->tmpl == p
        )
        && !(kind == EntryKind::Type && static_cast<Type*>(p)->is_struct() && static_cast<Type*>(p)->sd->outer)
        && !(
            kind == EntryKind::Type && stack.back().kind == EntryKind::Template
            && static_cast<Type*>(p)->is_class() &&
            static_cast<Type*>(p)->sd->tmpl == stack.back().p
        )
        && !(
            class_body_depth_ > 0
            && (kind == EntryKind::Type || kind == EntryKind::Template)
            && (stack.back().kind == EntryKind::Type || stack.back().kind == EntryKind::Template)
            && stack.back().member
        )
        && !(
            class_body_depth_ > 0 && kind == EntryKind::EnumConst && stack.back().kind == EntryKind::EnumConst
            && stack.back().member
        )
        && !(base_scope_ && kind == EntryKind::EnumConst
             && (stack.back().kind == EntryKind::Type || stack.back().kind == EntryKind::Template))
        && !(class_body_depth_ > 0 && kind == EntryKind::Type && stack.back().kind == EntryKind::EnumConst)
        && !(class_body_depth_ == 0 && stack.back().member)
        && !(view_filter_ && stack.back().kind == EntryKind::EnumConst && view_hides(stack.back().p, true)
             && in_tu_main(loc.line ? loc : peek().loc()))
        && !member_shadow && !no_conflict && !(kind == EntryKind::Var && foreign_outer_auto(stack.back()))
#if FTLC_CUDA
        && !(kind == EntryKind::Template && stack.back().kind == EntryKind::Template
             && stack.back().in_std != in_user_std_ && !static_cast<TemplateDef*>(p)->is_class
             && !static_cast<TemplateDef*>(stack.back().p)->is_class)
#endif
        && !(cxx() && kind == EntryKind::Var && stack.back().kind == EntryKind::Var && depth() > 0
             && sym == sym_placeholder_))
        fatal(loc, "redefinition of '{}'", interner().name(sym));
    if (member_shadow) member_shadows_.push_back({sym, p});
#if FTLC_CUDA
    if (view_filter_ && kind == EntryKind::Type && depth() == 0 && class_body_depth_ == 0 && !in_runtime() && cxx()
        && static_cast<Type*>(p)->is_class()) {
        tu_view_decls_[p].push_back({reading_unit(), read_of_line(loc.line ? loc.line : peek().loc().line)});
    }
    if (placed) note_name(sym, cur_ns_, p, kind == EntryKind::EnumConst ? value : 0, loc.line ? loc : peek().loc());
#else
    if (view_filter_ && depth() == 0 && class_body_depth_ == 0 && !in_runtime() && cxx()
        && (kind == EntryKind::Type ? static_cast<Type*>(p)->is_class()
                                    : kind == EntryKind::Template && static_cast<TemplateDef*>(p)->is_class))
        tu_view_decls_[p].push_back({static_cast<u32>(tu_count_), read_of_line(loc.line ? loc.line : peek().loc().line)});
#endif
    if (tu_main_lines_ && depth() == 0 && class_body_depth_ == 0) {
        SrcLoc at = loc.line ? loc : peek().loc();
        bool header_static = false;
        if ((kind != EntryKind::Namespace || p) && in_tu_main(at)
            && ((kind != EntryKind::Func && kind != EntryKind::Var) || decl_internal_)) {
            tu_local(sym, p, at);
            header_static = kind == EntryKind::Var && cxx() && !bringing_ && in_group_header(at);
            if (Type* ty = cxx() ? nullptr : kind == EntryKind::Type ? static_cast<Type*>(p)
                                   : kind == EntryKind::Var ? static_cast<Var*>(p)->ty
                                   : kind == EntryKind::Func ? static_cast<Func*>(p)->ty : nullptr)
                if (auto [t, fresh] = tu_prev_typedefs_.try_emplace(sym, ty); !fresh && !same_type_cv(t->second, ty))
                    tu_distinct_typedefs_.insert(sym);
            if (!cxx() && kind == EntryKind::EnumConst)
                if (auto [v, fresh] = tu_prev_consts_.try_emplace(sym, value); !fresh && v->second != value)
                    tu_distinct_typedefs_.insert(sym);
        } else if (kind == EntryKind::Var && !in_runtime() && !bringing_
                   && (decl_internal_ || (cur_ns_ && nss_[cur_ns_].sym == 0)))
            header_static = true;
        else if (kind == EntryKind::Var && !in_runtime() && !bringing_ && !user_extern_c_ && !in_group_header(at))
            unit_edit(UnitEdit::Var, sym, p, cur_ns_, at);
        if (header_static) {
            header_statics_.push_back({sym, static_cast<Var*>(p)}), static_cast<Var*>(p)->header_static = 1;
#if FTLC_CUDA
            if (Cuda::device() && Cuda::space_of(static_cast<Var*>(p)) != Cuda::Space::None)
                Cuda::files_of[p] = {.file = u32(tu_count_ + 1), .variable = u64{diag_text_line(at.line)} << 32 | sym};
#endif
            if (Var* o = !stack.empty() && stack.back().depth == 0 && stack.back().ns == cur_ns_
                        && stack.back().kind == EntryKind::Var ? static_cast<Var*>(stack.back().p) : nullptr;
                o && o->header_static)
                o->header_static = static_cast<Var*>(p)->header_static = 2;
        }
    }
    stack.push_back(
        {kind, depth(), p, value, in_runtime(), cur_ns_,
         class_body_depth_ > 0
                     && (kind == EntryKind::Type || kind == EntryKind::EnumConst || kind == EntryKind::Template),
                 in_user_std_}
    );
    if (depth() == 0 && pos_ >= first_pass_end_ && !demand_reading_) stack.back().seq = ++decl_seq_;
    if (unit_langs_) note_lib_entry(sym, stack.back());
    scopes_.back().push_back(sym);
}

#if FTLC_CUDA
void Parser::function_templates_in(u32 ns, u32 sym, Vec<TemplateDef*>& out) const {
    if (sym >= table_.size()) return;
    for (const Entry& e : table_[sym]) {
        if (e.kind != EntryKind::Template || e.depth || e.member || (view_filter_ && entry_hidden(sym, e))) continue;
        u32 n = e.ns;
        while (n != ns && n && nss_[n].inl) n = nss_[n].parent;
        if (n != ns) continue;
        for (auto* t = static_cast<TemplateDef*>(e.p); t; t = t->next)
            if (!t->is_class && !contains(out, t)) out.push_back(t);
    }
}

#endif
const Entry* Parser::class_before_colons_slow(u32 sym, const Entry* e) const {
    if (!e || (e->kind != EntryKind::Func && e->kind != EntryKind::Var) || !cxx() || e->rt || e->member || tags_.empty()
        || toks_[pos_].kind != Tok::Ident || toks_[pos_].sym != sym || toks_[pos_ + 1].kind != Tok::ColonColon)
        return e;
    for (u32 ns = e->depth ? cur_ns_ : e->ns;; ns = nss_[ns].parent) {
        auto it = tags_.find(ns ? interner().intern(ns_prefix(ns) + String(interner().name(sym))) : sym);
        if (it != tags_.end() && it->second->is_struct()) return injected_entry(it->second, EntryKind::Type);
        if (!ns || !e->depth) return e;
    }
}

const Entry* Parser::lookup(u32 sym) const {
    if (const Entry* e = lookup_scopes(sym)) {
        if (e->rt || e->member || !cxx() || (e->depth && toks_[pos_ + 1].kind != Tok::ColonColon)) [[likely]]
            return e;
        return lookup_program_name(sym, e);
    }
    if (sym && sym == hook(HookId::lib_map_btree) && const_cast<Parser*>(this)->demand_hook(HookId::lib_map_btree))
        return lookup_scopes(sym);
    return cxx() ? base_class_name(sym) : nullptr;
}

[[gnu::noinline]] const Entry* Parser::lookup_program_name(u32 sym, const Entry* e) const {
    e = class_before_colons(sym, e);
    if (e->depth != 0 || e->rt || e->member) return e;
    if (e->seq && pos_ < first_pass_end_ && table_[sym].size() > 1 && !in_runtime())
#if FTLC_CUDA
        if (const u32 at = seq_at(pos_); at != UINT32_MAX && e->seq > at && !in_place_of_earlier(sym, *e))
#else
        if (const u32 at = seq_at(pos_); at != UINT32_MAX && e->seq > at)
#endif
            if (const Entry* before = declared_before(sym, e, at)) e = before;
    if (e->kind == EntryKind::Type && (body_class_ || cur_class_) && e->depth == 0 && !e->rt && !e->member)
        if (const Entry* b = base_hides_class(sym, e)) return b;
    return e;
}

[[gnu::noinline]] const Entry* Parser::base_hides_class(u32 sym, const Entry* e) const {
    for (Type* c : {body_class_, cur_class_})
        if (c && c->is_struct() && c->sd && !c->sd->bases.empty() && c->sd->name != sym && !c->sd->nested_named(sym))
            for (const BaseSpec& b : c->sd->bases)
                if (b.ty != e->p && b.ty->is_struct() && b.ty->sd && b.ty->sd->name == sym && !b.ty->sd->tmpl
                    && !b.ty->sd->spec_of && b.ty->sd != c->sd)
                    return injected_entry(b.ty, EntryKind::Type);
    return nullptr;
}

const Entry* Parser::lookup_here(u32 sym) const {
    const TokLookup& m = tok_lookup_;
    if (m.at != pos_ || m.sym != sym || m.floor != floor_ || type_lookup_) return lookup(sym);
#ifdef FTL_CHECKED
    if (lookup(sym) != m.e)
        fatal(peek().loc(), "internal: lookup memo of '{}' differs from a fresh lookup",
              interner().name(sym));
#endif
    return m.e;
}

[[gnu::noinline]] const Entry* Parser::declared_before(u32 sym, const Entry* e, u32 at) const {
    const Entry* best = nullptr;
    int best_rank = 1 << 30;
    for (const Entry& x : table_[sym]) {
        if (x.depth != 0 || x.member || type_lookup_hides(x) || (x.seq > at && !x.rt)) continue;
        if (!x.rt && ns_effective(x.ns) == ns_effective(e->ns)) return nullptr;
        int r = x.rt && !ns_effective(x.ns) ? lib_rank(sym) : ns_rank(x.ns);
        if (r >= 0 && r <= best_rank) best = &x, best_rank = r;
    }
    bool fn = e->kind == EntryKind::Func || (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class
                                             && !static_cast<TemplateDef*>(e->p)->is_alias && !static_cast<TemplateDef*>(e->p)->is_var);
#if FTLC_CUDA
    if (fn && best && (best->rt || interner().name(sym).starts_with("operator"))) return nullptr;
#else
    if (fn && best && ((best->rt && !ns_effective(e->ns)) || interner().name(sym).starts_with("operator"))) return nullptr;
#endif
    return best;
}

const Entry* Parser::class_entry(u32 sym) const {
    const Entry* e = lookup(sym);
    if (!e || e->kind != EntryKind::Template) return e;
    for (Type* c : {body_class_, cur_class_})
        for (; c && c->is_struct() && c->sd; c = c->sd->outer)
            if (c->sd->tmpl == e->p || c->sd->spec_of == e->p) return injected_entry(c, EntryKind::Type);
    return e;
}

const Entry* Parser::injected_entry(const void* p, EntryKind k) const {
    Entry*& e = injected_[p];
    if (!e) e = arena().make<Entry>(), *e = {k, 0, const_cast<void*>(p), 0};
    return e;
}

[[gnu::noinline]] const Entry* Parser::wrapper_base_name(u32 sym) const {
    String lib = "std::" + String(interner().name(sym)) + "<";
    for (Type* c : {cur_class_, body_class_})
        for (; c && c->is_struct(); c = c->sd->outer)
            for (const BaseSpec& b : c->sd->bases)
                if (is_function_wrapper(b.ty) && Types::display(b.ty).starts_with(lib)) return injected_entry(b.ty);
    return nullptr;
}

const Entry* Parser::base_class_name(u32 sym) const {
    for (Type* c : {cur_class_, body_class_})
        if (c && c->is_struct())
            if (Type* b = named_base(c, sym)) return injected_entry(b);
    auto lib_based = [&](Type* c) {
        if (!c || !c->is_class()) return false;
        return c->sd->lib_base || (!c->sd->bases.empty() && const_cast<Parser*>(this)->lib_base_type(c));
    };
    bool may = may_name_nested_type(sym) || lib_based(cur_class_) || lib_based(body_class_);
    if (const Entry* e = may ? base_member_entry(sym, nullptr) : nullptr) return e;
    return sym_bit(nested_template_names, sym) ? base_member_template(sym) : nullptr;
}

[[gnu::noinline]] const Entry* Parser::base_member_template(u32 sym) const {
    auto in_bases = [&](auto& self, Type* c, bool unqual, int depth) -> TemplateDef* {
        for (const BaseSpec& b : c->sd->bases) {
            if (!b.ty->is_struct() || !b.ty->sd || depth > 16 || (unqual && unsearched_base(c->sd, b))) continue;
            for (auto& [n, td] : b.ty->sd->nested_templates)
                if (n == sym) return td;
            if (TemplateDef* td = self(self, b.ty, false, depth + 1)) return td;
        }
        return nullptr;
    };
    for (Type* c0 : {cur_class_, body_class_})
        for (Type* c = c0; c && c->is_struct() && c->sd; c = c->sd->outer) {
            for (auto& [n, td] : c->sd->nested_templates)
                if (n == sym && !td->is_alias) return injected_entry(td, EntryKind::Template);
            if (TemplateDef* td = in_bases(in_bases, c, true, 0)) return injected_entry(td, EntryKind::Template);
        }
    return nullptr;
}

[[gnu::noinline]] const Entry* Parser::class_scope_first(u32 sym, const Entry* e) const {
    if (e->depth != 0 || !cxx()) return e;
    for (Type* c = body_class_; c && c->is_struct() && c->sd; c = c->sd->outer)
        if (c->sd->name == sym && c->sd->outer && !c->sd->tmpl && e->p != c) return injected_entry(c);
    bool tmpl = sym_bit(nested_template_names, sym);
    if (!tmpl && !may_name_nested_type(sym)) return e;
    const Vec<Entry>& st = table_[sym];
    bool in_table = std::less_equal<const Entry*>()(st.data(), e)
        && std::less<const Entry*>()(e, st.data() + st.size());
    usize at = in_table ? usize(e - st.data()) : 0;
    const Entry* b = may_name_nested_type(sym) ? base_member_entry(sym, e->p) : nullptr;
    if (!b && tmpl) {
        if (e->kind == EntryKind::Type)
            for (Type* c0 : {cur_class_, body_class_})
                if (c0 && c0->is_struct() && c0->sd && c0->sd->nested_named(sym) == e->p) return in_table ? &table_[sym][at] : e;
        b = base_member_template(sym);
    }
    if (b) return b;
    return in_table ? &table_[sym][at] : e;
}

const Entry* Parser::base_member_entry(u32 sym, const void* found) const {
    for (Type* c0 : {cur_class_, body_class_})
        for (Type* c = c0; c && c->is_struct() && c->sd; c = c->sd->outer) {
        Type* t = c->sd->nested_named(sym);
        bool own = t;
        if (!t && !(t = base_member_type(c, sym, 0, true)) && c->is_class()) {
            Parser* self = const_cast<Parser*>(this);
            static bool busy = false;
            if (Type* lb = busy ? nullptr : c->sd->lib_base ? c->sd->lib_base : self->lib_base_type(c)) {
                struct Busy { Busy() { busy = true; } ~Busy() { busy = false; } } b;
                t = self->lib_member_type(lb, sym);
            }
        } else if (!own && t && member_name(sym) && const_cast<Parser*>(this)->type_hidden_branched(c, sym, t)) {
            t = nullptr;
        }
        if (t) return found && found == t ? nullptr : injected_entry(t);
        }
    return nullptr;
}

Type* Parser::base_member_type(Type* c, u32 sym, int depth, bool unqual) {
    if (c->sd->bases.empty()) return nullptr;
    BaseSeen seen;
    return base_member_type(c, sym, depth, seen, unqual);
}

Type* Parser::base_member_type(Type* c, u32 sym, int depth, BaseSeen& seen, bool unqual) {
    if (depth > 16) return nullptr;
    for (const BaseSpec& b : c->sd->bases) {
        if (!b.ty->is_struct() || !b.ty->sd || contains(seen, b.ty->sd)
            || (unqual && unsearched_base(c->sd, b)))
            continue;
        seen.push_back(b.ty->sd);
        for (auto& [n, t] : b.ty->sd->nested)
            if (n == sym) return t;
        if (Type* t = base_member_type(b.ty, sym, depth + 1, seen)) return t;
    }
    return nullptr;
}

u64 Parser::base_name_bits(StructDef* sd) {
    if (sd->base_bits_known) return sd->base_bits;
    u64 bits = 0;
    for (const BaseSpec& b : sd->bases) bits |= class_name_bit(b.ty->sd) | base_name_bits(b.ty->sd);
    if (sd->complete) sd->base_bits = bits, sd->base_bits_known = true;
    return bits;
}

Type* Parser::named_base(Type* c, u32 sym) {
    while (!c->sd->bases.empty() && (base_name_bits(c->sd) & name_bit(sym))) {
        if (c->sd->bases.size() > 1) {
            BaseSeen seen;
            return named_base(c, sym, seen);
        }
        c = c->sd->bases[0].ty;
        if ((c->sd->tmpl ? c->sd->tmpl->name : c->sd->name) == sym) return c;
    }
    return nullptr;
}

Type* Parser::named_base(Type* c, u32 sym, BaseSeen& seen) {
    for (const BaseSpec& b : c->sd->bases)
        if ((b.ty->sd->tmpl ? b.ty->sd->tmpl->name : b.ty->sd->name) == sym) return b.ty;
    for (const BaseSpec& b : c->sd->bases) {
        if (!(base_name_bits(b.ty->sd) & name_bit(sym)) || contains(seen, b.ty->sd)) continue;
        seen.push_back(b.ty->sd);
        if (Type* t = named_base(b.ty, sym, seen)) return t;
    }
    return nullptr;
}

const Entry* Parser::lookup_scopes(u32 sym) const {
    if (sym < decl_pending_.size() && decl_pending_[sym] && (!(decl_pending_[sym] & 8) || !hidden_locally(sym)))
        const_cast<Parser*>(this)->declare_pending(sym);
    if (!class_frames_.empty())
        if (const Entry* c = frame_entry(sym, true); c && !type_lookup_hides(*c)) {
            const Entry* e = lookup_table(sym);
            return e && e->depth >= c->depth ? e : c;
        }
    return lookup_table(sym);
}

bool Parser::hidden_locally(u32 sym) const {
    if (!lib_usings_.empty() && lib_using(sym)) return false;
    if (sym < table_.size() && !table_[sym].empty()) {
        const Entry& b = table_[sym].back();
        if (b.depth != 0 && b.depth >= floor_ && !type_lookup_hides(b)) return true;
    }
    return !class_frames_.empty() && frame_entry(sym, true);
}

const Entry* Parser::lookup_table(u32 sym) const {
    if (sym >= table_.size() || table_[sym].empty()) return nullptr;
    const auto& st = table_[sym];
    if (st.back().depth != 0 && st.back().depth >= floor_ && !type_lookup_hides(st.back()))
        return &st.back();
    return lookup_global(st, sym);
}

[[gnu::noinline]] const Entry* Parser::lookup_global(const Vec<Entry>& st, u32 sym) const {
#if FTLC_CUDA
    if (!lib_usings_.empty() && lib_using(sym)) [[unlikely]]
        if (const Entry* l = lookup_q(qual_std, sym)) return l;
    const Entry* e = nss_.size() > 1 || view_filter_ ? lookup_ns_memo(st, sym) : lookup_global_entry(st);
    if (e && e->kind == EntryKind::Namespace && !e->rt && sym < ns_dup_syms_.size() && ns_dup_syms_[sym]
        && static_cast<usize>(e->value) < nss_.size() && nss_[static_cast<usize>(e->value)].at > pos_) [[unlikely]]
        if (const Entry* o = lookup_ns(st, sym, nullptr, e)) e = o;
    if (e && e->ns && st.size() > 1 && e->seq && !e->rt && !e->member && e->kind != EntryKind::Func
        && e->kind != EntryKind::Namespace
        && !(e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class) && pos_ < first_pass_end_
        && !(pos_ < tu_start_ && e->seq > tu_start_seq_) && !in_runtime()) [[unlikely]]
        if (const u32 at = seq_at(pos_); e->seq > at)
            if (const Entry* o = lookup_ns(st, sym, nullptr, e); o && o->seq <= at) e = o;
    const Type* c = cur_class_ ? cur_class_ : body_class_;
    const auto yields = [&] {
        const usize after = pos_ + (toks_[pos_].kind == Tok::Ident && toks_[pos_].sym == sym);
        return e->kind == EntryKind::Namespace || (e->kind == EntryKind::Type && toks_[after].kind == Tok::Lt);
    };
    if ((in_user_std_ || c) && e && yields() && !e->rt && !e->in_std && !e->ns && !in_runtime()) [[unlikely]] {
        while (c && c->is_struct() && c->sd->outer) c = c->sd->outer;
        const TemplateDef* of = !c || !c->is_struct() ? nullptr : c->sd->spec_of ? c->sd->spec_of : c->sd->tmpl;
        if (in_user_std_ || (of && of->runtime))
            if (const Entry* o = lookup_q(qual_std, sym)) e = o;
    }
#else
    const Entry* e = nss_.size() > 1 ? lookup_ns_memo(st, sym) : lookup_global_entry(st);
#endif
    if (e && (cur_class_ || body_class_)) [[unlikely]]
        return class_scope_first(sym, e);
    return e;
}

u32 Parser::usings_before(usize pos) const {
    UsingSpan& s = using_span_;
    if (pos - s.from < s.len && s.of == user_using_pos_.size()) return s.n;
    auto it = std::ranges::upper_bound(user_using_pos_, pos);
    s.n = u32(it - user_using_pos_.begin()), s.of = user_using_pos_.size();
    s.from = it == user_using_pos_.begin() ? 0 : it[-1];
    s.len = (it == user_using_pos_.end() ? SIZE_MAX : *it) - s.from;
    return s.n;
}

const Entry* Parser::lookup_ns_memo(const Vec<Entry>& st, u32 sym) const {
    if (pos_ >= demand_from_ || !block_usings_.empty() || view_filter_) [[unlikely]]
        return lookup_ns(st, sym);
    u32 visible_usings = u32(user_using_pos_.size());
    if (visible_usings && user_using_pos_.back() > pos_ && !using_visible(user_using_pos_.back()))
        visible_usings = usings_before(pos_);
    bool rt = in_runtime();
    u32 flags = 1u | (type_lookup_ ? 2u : 0u) | (rt ? 4u : 0u);
#if FTLC_CUDA
    if (lk_memo_.empty()) lk_memo_.resize(lk_memo_size);
    LkMemo& m = lk_memo_[sym % lk_memo_size];
    if (m.sym == sym && m.ns == cur_ns_ && (m.floor == floor_ || m.floor == UINT32_MAX) && m.flags == flags
        && m.epoch == lk_epoch_ && m.vis == visible_usings) {
#else
    if (sym >= lk_memo_.size()) lk_memo_.resize(max<usize>(sym + 64, lk_memo_.size() * 2));
    LkMemo& m = lk_memo_[sym];
    if (m.ns == cur_ns_ && (m.floor == floor_ || m.floor == UINT32_MAX) && m.flags == flags && m.epoch == lk_epoch_
        && m.vis == visible_usings) {
#endif
#ifdef FTL_CHECKED
        if (const Entry* f = lookup_ns(st, sym); f != m.e)
            fatal(peek().loc(), "internal: lookup memo of '{}' differs from a fresh lookup",
                  interner().name(sym));
#endif
        return m.e;
    }
    bool local = false;
    const Entry* e = lookup_ns(st, sym, &local);
#if FTLC_CUDA
    m = {sym, cur_ns_, local ? floor_ : UINT32_MAX, flags, lk_epoch_, visible_usings, e};
#else
    m = {cur_ns_, local ? floor_ : UINT32_MAX, flags, lk_epoch_, visible_usings, e};
#endif
    return e;
}

const Entry* Parser::lookup_global_entry(const Vec<Entry>& st) const {
    for (usize i = st.size(); i-- > 0;) {
        if ((st[i].depth != 0 && st[i].depth < floor_) || type_lookup_hides(st[i])) continue;
        if (st[i].depth == 0 && !st[i].rt && in_runtime()) {
            for (usize j = i; j-- > 0;)
                if (st[j].depth == 0 && st[j].rt) return &st[j];
        }
        return &st[i];
    }
    return nullptr;
}

Type* Parser::qualified_class_before(usize k) const {
    usize s = k;
    while (s >= pos_ + 2 && toks_[s - 1].kind == Tok::ColonColon && toks_[s - 2].kind == Tok::Ident) s -= 2;
    if (s >= pos_ + 1 && toks_[s - 1].kind == Tok::ColonColon) --s;
    usize end;
    int q = qual_chain(s - pos_, &end);
    if (end < k - pos_ && toks_[pos_ + end].kind == Tok::Ident) {
        usize at = pos_ + end;
        const Entry* e = q >= 0 ? lookup_in(u32(q), toks_[at].sym) : lookup(toks_[at].sym);
        Type* c = e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
        for (; c && c->is_struct() && at + 2 <= k && toks_[at + 1].kind == Tok::ColonColon; at += 2)
            c = c->sd->nested_named(toks_[at + 2].sym);
        if (c && at == k) return c;
    }
    if (q < 0 || end != k - pos_) return typedef_named(toks_[k].sym);
    const Entry* e = lookup_in(u32(q), toks_[k].sym);
    return e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
#if FTLC_CUDA
}

bool Parser::method_of_qualifier(usize k) const {
    if (k < 2 || toks_[k - 1].kind != Tok::ColonColon || toks_[k - 2].kind != Tok::Ident) return false;
    const Type* c = qualified_class_before(k - 2);
    auto named = [&](const TemplateDef* m) { return m->name == toks_[k].sym && !m->is_class; };
    return c && c->is_struct() && c->sd
        && (has_method_named(c->sd, toks_[k].sym) || std::ranges::any_of(c->sd->member_templates, named));
#endif
}

Type* Parser::typedef_named(u32 sym) const {
    const Entry* e = lookup(sym);
    return e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
}

Func* Parser::rt(StringView name) {
    Func* f = runtime_func(name);
    if (!f) fatal("internal: runtime function '{}' missing", name);
    use(f);
    return f;
}

Func* Parser::rt(HookId h) {
    if (!hook(h))
        fatal(
            "internal: runtime function hook '{}' missing", hook_name(usize(h)));
    return rt(interner().name(hook(h)));
}

Func* Parser::runtime_func(StringView name) {
    if (decl_open_)
        if (u32 sym = interner().intern(name); pending(sym)) declare_pending(sym, 2);
    auto it = runtime_.find(name);
    return it == runtime_.end() ? nullptr : it->second;
}

[[gnu::noinline]] bool Parser::demand_hook(HookId h) {
    usize id = usize(h);
    if (!lx_.lib_load || !hook_on_demand(id) || hook_demanded_[id]) return false;
    hook_demanded_[id] = true;
    return demand_records(hook(h));
}

[[gnu::noinline]] bool Parser::demand_records(u32 sym) {
    usize start = toks_.size(), cap = toks_.capacity();
    Vec<Pair<usize, u32>> recs;
    if (!demand_library(lx_.lib_load, sym, lx_, recs)) return false;
    for (auto [p, key] : recs)
        if (key < decl_pending_.size() && (decl_pending_[key] & 2)) {
            decl_open_ -= !(decl_pending_[key] & 1);
            decl_pending_[key] &= 9;
        }
    Token end = toks_.back();
    end.kind = Tok::Eof;
    toks_.push_back(end);
    if (toks_.capacity() != cap) fatal("internal: token stream capacity exceeded");
    runtime_ranges_.push_back({start, toks_.size()});
    rt_memo_len_ = 0;
    demand_ranges_.push_back({start, toks_.size()});
    demand_from_ = min(demand_from_, start);
    parse_library_at(recs, true);
    return true;
}

bool Parser::in_demand_range(usize p) const { return in_ranges(demand_ranges_, p); }

bool Parser::foreign_outer_auto(const Entry& e) const {
    return e.kind == EntryKind::Var && static_cast<Var*>(e.p)->outer_auto
        && !(fn_ && contains(fn_->locals, static_cast<Var*>(e.p)));
}

}
}
