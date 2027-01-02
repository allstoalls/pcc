// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"
#include "support/track.h"
#include "support/parallel.h"

namespace Ftl {

[[gnu::noinline]] void Parser::note_lib_entry(u32 sym, const Entry& e) {
    if (depth() != 0 || pos_ >= user_start_) return;
    if (in_c_lib()) {
        c_lib_entries_.push_back({sym, e});
    } else if (in_cxx_lib() && !in_ranges(lx_.c_shared_lib, pos_)
               && !e.member) {
        cxx_lib_entries_.push_back({sym, e});
        if (e.kind == EntryKind::Type && !cur_ns_ && class_body_depth_ == 0)
            if (auto it = tags_.find(sym); it != tags_.end() && it->second == e.p)
                cxx_lib_tags_.push_back({sym, it->second});
    }
}

[[gnu::noinline]] void Parser::mixed_step() {
    if (!units_started_ && (pos_ >= user_start_ || in_c_lib())) {
        units_started_ = pos_ >= user_start_;
        set_lang(lang_at(pos_));
    }
}

bool Parser::char_array_from_string(Type* t, Expr* e) {
    if (t->kind != TypeKind::Array || !t->base->is_integer() || t->base->size != 1 || t->count <= 0) return false;
    if (e->kind == ExprKind::InitList && e->args().size() == 1) e = e->args()[0];
    return e->kind == ExprKind::Str;
}

namespace {

static Type* builtin_int_typedef(StringView n) {
    return n == "size_t" || n == "uint64_t" ? ulong_type
        : n == "int64_t" || n == "ptrdiff_t" ? long_type
        : n == "int32_t"                     ? int_type
        : n == "uint32_t"                    ? uint_type
        : n == "uint16_t"                    ? ushort_type
        : n == "int16_t"                     ? short_type
        : n == "uint8_t"                     ? uchar_type
        : n == "int8_t"                      ? char_type
                                             : nullptr;
}

static TemplateDef* nested_class_template(const Type* cls, u32 sym) {
    TemplateDef* last = nullptr;
    for (auto& [ms, nt] : cls->sd->nested_templates)
        if (ms == sym && nt->is_class && !nt->is_alias) last = nt;
    return last;
}

bool Parser::own_member_named(StructDef* sd, u32 sym) {
    if (has_method_named(sd, sym)) return true;
    if (own_field(sd, sym)) return true;
    if (contains(sd->enumerators, sym, &StructDef::Enumerator::sym)) return true;
    for (const TemplateDef* m : sd->member_templates)
        if (m->name == sym && !m->is_ctor) return true;
    return contains(sd->statics, sym, &PlainPair<u32, Var*>::first);
}

static bool method_hides_types(const Type* cls, u32 sym) {
    if (!cls->is_struct()) return false;
    if (has_method_named(cls->sd, sym)) return true;
    if (cls->sd->nested_named(sym) || contains(cls->sd->nested_templates, sym, &PlainPair<u32, TemplateDef*>::first))
        return false;
    return any_of(cls->sd->bases, [&](const BaseSpec& b) { return method_hides_types(b.ty, sym); });
}

bool Parser::class_member_named(Type* cls, u32 sym) const {
    if (!cls->is_struct()) return false;
    const_cast<Parser*>(this)->lazy_named(cls->sd, sym);
    if (own_member_named(cls->sd, sym)) return true;
    return any_of(cls->sd->bases, [&](const BaseSpec& b) { return class_member_named(b.ty, sym); });
}

bool Parser::only_in_dependent_base(Type* cls, u32 sym) const {
    if (cls->is_struct()) const_cast<Parser*>(this)->lazy_named(cls->sd, sym);
    if (!cls->is_struct() || own_member_named(cls->sd, sym)) return false;
    for (u32 u : cls->sd->using_members)
        if (u == sym) return false;
    bool dep = false;
    for (const BaseSpec& b : cls->sd->bases)
        if (class_member_named(b.ty, sym)) {
            if (!unsearched_base(cls->sd, b)) return false;
            dep = true;
        }
    return dep;
}

bool Parser::member_hides_base_type(const Entry* e, u32 sym) const {
    if (!e || !cur_class_ || (e->kind != EntryKind::Type && e->kind != EntryKind::Template)) return false;
#if FTLC_CUDA
    if (cur_class_ == member_fn_class_ && e->depth > member_fn_depth_) return false;
#else
    if (block_type_in_method(e)) return false;
#endif
    const Type* t = e->kind == EntryKind::Type ? static_cast<const Type*>(e->p) : nullptr;
    const StructDef* outer = t && t->is_struct() && t->sd->outer ? t->sd->outer->sd : nullptr;
    auto nesting = [&](auto& self, const Type* c) -> const StructDef* {
        if (!c->is_struct()) return nullptr;
        for (auto& [nm, nt] : c->sd->nested)
            if (t && nt == t) return c->sd;
        for (auto& [nm, td] : c->sd->nested_templates)
            if (!t && td == e->p) return c->sd;
        for (const BaseSpec& b : c->sd->bases)
            if (const StructDef* o = self(self, b.ty)) return o;
        return nullptr;
    };
    if (!e->rt && cur_class_->is_struct() && cur_class_->sd->outer && !cur_class_->sd->nested_named(sym)
        && own_member_named(cur_class_->sd, sym))
        for (const Type* c = cur_class_->sd->outer; c && c->is_struct() && c->sd; c = c->sd->outer) {
            if (t ? t == c : c->sd->tmpl == e->p) return true;
            for (auto& [nm, nt] : c->sd->nested)
                if (t && nm == sym && nt == t) return true;
            for (auto& [nm, td] : c->sd->nested_templates)
                if (!t && nm == sym && td == e->p) return true;
        }
    if (!outer && (!t || t->is_enum)) outer = nesting(nesting, cur_class_);
    if (member_name(sym))
        if (int h = const_cast<Parser*>(this)->type_hidden_branched(cur_class_, sym, nullptr); h >= 0) return h;
    if (!outer) return false;
    auto derives = [&](auto& self, const Type* c) -> bool {
        for (const BaseSpec& b : c->sd->bases)
            if (b.ty->sd == outer || self(self, b.ty)) return true;
        return false;
    };
    auto hides = [&](auto& self, const Type* c) -> bool {
        if (!c->is_struct() || c->sd == outer) return false;
        if (own_member_named(c->sd, sym)) return derives(derives, c);
        for (const BaseSpec& b : c->sd->bases)
            if (self(self, b.ty)) return true;
        return false;
    };
    return hides(hides, cur_class_);
}

bool Parser::member_hides_outer_name(const Entry* e, u32 sym) const {
    if (e && cxx() && !cur_class_ && body_class_ && body_class_->is_struct() && body_class_->sd && e->depth == 0
        && (e->kind == EntryKind::Type || e->kind == EntryKind::Template) && !in_runtime())
        return any_of(body_class_->sd->fields, [&](const Field& f) { return f.name == sym; });
    if (!e || !cxx() || !cur_class_ || !cur_class_->is_struct()) return false;
    if (e->rt) return class_member_named(cur_class_, sym);
    if ((e->kind != EntryKind::Type && e->kind != EntryKind::Template) || e->depth != 0) return false;
    auto object_named = [&](auto& self, const Type* c) -> bool {
        if (!c || !c->is_struct()) return false;
        for (auto& [n, v] : c->sd->statics)
            if (n == sym) return true;
        for (auto& [n, v, ety] : c->sd->enumerators)
            if (n == sym) return true;
        for (const BaseSpec& b : c->sd->bases)
            if (self(self, b.ty)) return true;
        return false;
    };
    auto function_named = [&](auto& self, const Type* c) -> bool {
        if (!c || !c->is_struct() || !c->sd) return false;
        for (TemplateDef* td : c->sd->member_templates)
            if (td->name == sym && !td->is_class && !td->is_alias && !td->is_var && !td->is_ctor) return true;
        for (const BaseSpec& b : c->sd->bases)
            if (self(self, b.ty)) return true;
        return false;
    };
    if (e->kind == EntryKind::Template && !e->rt && function_named(function_named, cur_class_)) return true;
    return const_cast<Parser*>(this)->find_field_any(cur_class_, sym) || object_named(object_named, cur_class_);
}

void Parser::check_placeholder_constraint(const DeclSpec& ds, Type* t) {
    if (!ds.constraint_at || !cxx() || in_runtime() || in_pattern_ || is_dependent(t)) return;
    usize c = past_qualifier_ids(ds.constraint_at);
    auto cd = concept_defs_.find(toks_[c].sym);
    if (cd == concept_defs_.end() || runtime_at(cd->second->expr_pos) || (cd->second->td && cd->second->td->runtime)) return;
    usize resume = pos_;
    pos_ = ds.constraint_at;
    bool ok = true;
    softly([&] { return ok = type_constraint({t, 0}), true; });
    pos_ = resume;
    if (!ok)
        fatal(toks_[ds.constraint_at].loc(), "deduced type '{}' does not satisfy '{}'", Types::display(t),
              interner().name(toks_[c].sym));
}

bool Parser::is_type_start(usize k) const {
    const Token& t = peek(k);
    switch (t.kind) {
        case Tok::KwStruct:
        case Tok::KwEnum:
        case Tok::KwAuto:
        case Tok::KwTypedef:
        case Tok::KwTypename: return true;
        case Tok::KwClass: return cxx();
        case Tok::ColonColon:
            if (!cxx() || peek(k + 1).kind != Tok::Ident) return false;
            {
                usize qe;
                int q = qual_chain(k, &qe);
                if (q < 0 || peek(qe).kind != Tok::Ident) return false;
                if (peek(qe + 1).kind == Tok::KwAuto || decltype_auto_at(qe + 1)) return true;
                if (peek(qe + 1).kind == Tok::Lt && is_concept_sym(peek(qe).sym))
                    if (usize e = concept_args_end(pos_ + qe + 1);
                        e && (peek(e - pos_).kind == Tok::KwAuto || decltype_auto_at(e - pos_)))
                        return true;
                return names_type(lookup_in(u32(q), peek(qe).sym));
            }
        case Tok::Ident: {
            const Entry* e;
            usize rlen;
            bool qual = peek(k + 1).kind == Tok::ColonColon;
            if (cxx() && qual)
                if (u32 r = ranges_name(k, &rlen)) return names_type(lookup(r));
            if (cxx()) {
                usize j = k;
                while (peek(j).kind == Tok::Ident && peek(j + 1).kind == Tok::ColonColon) j += 2;
                if (peek(j).kind == Tok::Ident && (peek(j + 1).kind == Tok::KwAuto || decltype_auto_at(j + 1))
                    && (j > k || !lookup(peek(j).sym)))
                    return true;
                if (peek(j).kind == Tok::Ident && peek(j + 1).kind == Tok::Lt && is_concept_sym(peek(j).sym))
                    if (usize e = concept_args_end(pos_ + j + 1); e && (peek(e - pos_).kind == Tok::KwAuto || decltype_auto_at(e - pos_)))
                        return true;
            }
            if (qual) {
                usize qe;
                int q = qual_chain(k, &qe);
                if (q == -2 && ranges_name(qe, &rlen)) return is_type_start(qe);
                if (q == -2 && peek(qe).kind == Tok::Ident) {
                    e = lookup_q(-2, peek(qe).sym);
                    if (e) return names_type(e) && !owning_value_member(e, qe);
                    if (nss_.size() <= 1) return is_type_start(qe);
                    StringView n = interner().name(peek(qe).sym);
                    return builtin_int_typedef(n) || is_ordering_name(peek(qe), qual_std)
                        || (is_function_wrapper_name(n) && peek(qe + 1).kind == Tok::Lt)
                        || (n == "function" && peek(qe + 1).kind == Tok::Ident);
                }
                if (q == -2) return is_type_start(qe);
                if (q >= 0) {
                    return peek(qe).kind == Tok::Ident && names_type(lookup_in(u32(q), peek(qe).sym));
                }
            }
            e = lookup(t.sym);
            if (!cxx() && !type_lookup_) tok_lookup_ = {pos_ + k, t.sym, floor_, e};
            if (cxx() && e && peek(k + 1).kind == Tok::ColonColon
                && (e->kind == EntryKind::Var || e->kind == EntryKind::Func || e->kind == EntryKind::EnumConst)) {
                type_lookup_ = true;
                const Entry* te = lookup(t.sym);
                type_lookup_ = false;
                if (te && (te->kind == EntryKind::Type || te->kind == EntryKind::Template)) e = te;
            }
            if (e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->ntv) return false;
            if (member_hides_outer_name(e, t.sym)) return false;
            if (member_hides_base_type(e, t.sym)) return false;
            if (e && (e->kind == EntryKind::Type || e->kind == EntryKind::Template) && cxx() && cur_class_
                && peek(k + 1).kind == Tok::LParen && !block_type_in_method(e) && method_hides_types(cur_class_, t.sym))
                return false;
            if (e && e->kind == EntryKind::Type && cxx() && peek(k + 1).kind == Tok::ColonColon && peek(k + 2).kind == Tok::Ident
                && peek(k + 2).sym == t.sym && peek(k + 3).kind == Tok::ColonColon && static_cast<Type*>(e->p)->is_struct()
                && static_cast<Type*>(e->p)->sd->name == t.sym && !static_cast<Type*>(e->p)->sd->nested_named(t.sym))
                return is_type_start(k + 2);
            if (e && e->kind == EntryKind::Type && cxx() && peek(k + 1).kind == Tok::ColonColon
                && peek(k + 2).kind == Tok::Ident && class_member_named(static_cast<Type*>(e->p), peek(k + 2).sym)) {
                Pair<Type*, Type*> amb{};
                Type* c = static_cast<Type*>(e->p);
                Type* d = c->is_struct() ? const_cast<Parser*>(this)->member_class(c, peek(k + 2).sym, &amb, 0) : nullptr;
                if (!d || !d->sd->nested_named(peek(k + 2).sym)) return false;
            }
            if (e && !e->rt && peek(k + 1).kind == Tok::Lt && is_concept_sym(t.sym) && in_runtime()) return false;
            if (e) return names_type(e) && !owning_value_member(e, k);
            if (!spec_name(t.sym)) return false;
            switch (t.sym) {
                case S_union: case S___int128: case S___int128_t: case S___uint128_t: case S__Float32: case S__Float64:
                case S__Float32x: case S__Float64x: case S__Float16: case S__Float128: case S___float128: case S___bf16:
                case S___ftl_packed_field: case S_alignas: case S__Alignas: case S___ftl_cleanup:
                case S___ftl_vector_size: case S___ftl_gvec_size: case S___ftl_mode: case S__Complex:
                case S___complex__: case S___thread: case S___typeof: return true;
                case S__Thread_local: case S__Atomic: case S__BitInt: case S___auto_type: case S__Noreturn: return !cxx();
                case S___remove_cv: case S___remove_reference: case S___remove_cvref: case S___remove_pointer:
                    return cxx() && peek(k + 1).kind == Tok::LParen;
                case S_consteval: case S_constinit: case S_thread_local: case S_decltype: case S___underlying_type:
                    return cxx();
                case S___typeof__: return cxx() || peek(k + 1).kind == Tok::LParen;
                case S_typeof: case S_typeof_unqual: return peek(k + 1).kind == Tok::LParen;
                case S_function:
                    return cxx()
                        && (peek(k + 1).kind == Tok::Lt || peek(k + 1).kind == Tok::Ident || wrapper_base_name(t.sym));
                case S_move_only_function: case S_copyable_function:
                    return cxx() && (peek(k + 1).kind == Tok::Lt || wrapper_base_name(t.sym));
                default: return cxx() && (is_ordering_name(t) || builtin_int_typedef(interner().name(t.sym)));
            }
        }
        default: return t.kind >= Tok::KwInt && t.kind <= Tok::KwConstexpr;
    }
}

bool Parser::owning_value_member(const Entry* e, usize k) const {
    if (!e || e->kind != EntryKind::Type || peek(k + 1).kind != Tok::ColonColon || peek(k + 2).kind != Tok::Ident)
        return false;
    Type* t = static_cast<Type*>(e->p);
    return t->is_owning() && !const_cast<Parser*>(this)->lib_member_type(t, peek(k + 2).sym);
}

Type* Parser::nested_type_full(Type* base) {
    if ((base->kind == TypeKind::TParam || (base->kind == TypeKind::Dep && base->count != Type::ctad_count))
        && is(Tok::ColonColon) && peek(1).kind == Tok::Ident) {
        while (tree_mode_ && is(Tok::ColonColon) && peek(1).kind == Tok::Ident && peek(2).kind != Tok::Lt) {
            auto* n = arena().make<DepNode>();
            n->op = DepOp::Member, n->sym = peek(1).sym, n->pos = u32(pos_), n->qual = base;
            base = dep_type();
            base->set_dep(n);
            pos_ += 2;
        }
        if (tree_mode_ && !(is(Tok::ColonColon) && peek(1).kind == Tok::Ident)) return base;
        tree_lossy_ |= tree_mode_;
        while (is(Tok::ColonColon) && peek(1).kind == Tok::Ident) {
            pos_ += 2;
            if (is(Tok::Lt) && cxx()) {
                usize end = 0, split = 0;
                Token gt{};
                if (softly([&] {
                        parse_template_arg_list(nullptr);
                        end = pos_, split = split_pos_, gt = gt_tok_;
                        return true;
                    })) {
                    pos_ = end;
                    if (split == end) split_pos_ = split, gt_tok_ = gt, peek_lim_ = 0;
                }
            }
        }
        return dep_type();
    }
    if (sfinae_ && base->is_enum && is(Tok::ColonColon) && peek(1).kind == Tok::Ident) {
        const EnumDef* d = enum_def(base);
        if (d && d->defined && !enumerator_value(*d, peek(1).sym)) {
            while (is(Tok::ColonColon) && peek(1).kind == Tok::Ident) pos_ += 2;
            sfinae_fails();
            return base;
        }
    }
    while (is(Tok::ColonColon) && peek(1).kind == Tok::Ident && !base->is_enum) {
        TemplateDef* tmpl = nullptr;
        Type* found = member_type(base, peek(1).sym, peek(1).loc(), tmpl);
        if (found && peek(2).kind == Tok::Lt && found->is_struct() && found->sd->tmpl
            && found->sd->tmpl->name == peek(1).sym)
            tmpl = found->sd->tmpl;
        if (tmpl) {
            pos_ += 2;
            if (!is(Tok::Lt) && !is(Tok::LBrace) && !is(Tok::LParen) && sfinae_fails()) return base;
            if (!is(Tok::Lt) && tmpl->is_class) {
                return ctad_type(tmpl);
            }
            return nested_type(instantiate_class(tmpl, parse_template_arg_list(tmpl)));
        }
        if (!found) {
            if (sfinae_ && (base->is_scalar() || base->is_ptr() || base->kind == TypeKind::Array)) {
                while (is(Tok::ColonColon) && peek(1).kind == Tok::Ident) pos_ += 2;
                sfinae_fails();
            }
            break;
        }
        base = found;
        pos_ += 2;
    }
    return base;
}

Type* Parser::member_type(Type* base, u32 n, SrcLoc loc, TemplateDef*& tmpl) {
    Type* found = nullptr;
    if (base->has_own_nested()) {
        complete_lazy(base);
        TemplateDef* mt = nullptr;
        bool amb = false;
        class_or_base(base, [&](Type* c) {
            mt = nullptr;
            if ((found = c->sd->nested_named(n))) return true;
            if (cxx())
                for (auto& [sym, td] : c->sd->nested_templates)
                    if (sym == n && !td->is_var) return mt = td, true;
            return false;
        }, &amb);
        if (amb) found = nullptr, mt = nullptr;
        if (mt) {
            check_member_access(base, n, loc);
            tmpl = mt;
            return nullptr;
        }
        if (!found && base->is_struct() && !base->sd->bases.empty())
            if (!(found = base_member_type(base, n, 0)) && (found = named_base(base, n)) && found->sd->tmpl) {
                auto other = [&](auto& self, Type* c) -> bool {
                    for (const BaseSpec& b : c->sd->bases)
                        if ((b.ty->sd->tmpl ? b.ty->sd->tmpl->name : b.ty->sd->name) == n ? b.ty->sd != found->sd
                                                                                          : self(self, b.ty))
                            return true;
                    return false;
                };
                if (other(other, base)) {
                    tmpl = found->sd->tmpl;
                    return nullptr;
                }
            }
        if (Type* lb = found ? nullptr : lib_base_type(base))
            found = lib_member_type(lb, n);
        if (found && cxx() && base->is_struct() && !base->sd->nested_named(n) && (member_name(n) || branches(base->sd))) {
            Pair<Type*, Type*> amb{};
            Type* d = member_class(base, n, &amb, 0);
            if (amb.first) {
                ambiguous_member(base, n, amb, loc);
                return nullptr;
            }
            if (d && !d->sd->nested_named(n) && !contains(d->sd->using_members, n)) found = nullptr;
        }
    } else if (base->is_owning()) {
        found = lib_member_type(base, n);
    } else if (base->is_ptr() && cxx() && !sfinae_ && base->base->kind != TypeKind::Func) {
        StringView nm = interner().name(n);
        found = nm == "difference_type" ? long_type
            : nm == "value_type"        ? Types::unqual(base->base)
            : nm == "pointer"           ? base
            : nm == "reference"         ? ref(base->base)
                                        : nullptr;
    }
    if (!found) {
        auto any_member = [&](Type* c) {
            for (; c; c = c->sd->bases.empty() ? nullptr : c->sd->bases[0].ty) {
                if (class_member_named(c, n)) return true;
                for (TemplateDef* m : c->sd->member_templates)
                    if (m->name == n) return true;
                for (auto& [sym, t] : c->sd->nested_templates)
                    if (sym == n) return true;
            }
            return false;
        };
#if FTLC_CUDA
        if (base->is_class() && !base->sd->complete) ++access_asked_, ++circular_;
#endif
        if (sfinae_ && base->is_class()
            && (base->sd->complete ? !any_member(base)
                                   : !base->sd->lazy
                                       && !contains(defining_, base->sd)))
            sfinae_fail_ = true;
        if (sfinae_ && (base->is_scalar() || base->is_ptr() || base->is_owning())) sfinae_fail_ = true;
        return nullptr;
    }
    if (base->has_own_nested() || (base->is_struct() && base->sd && !base->sd->bases.empty()))
        check_member_access(base, n, loc);
    if (found != base && found->is_struct() && found->sd->name == n && base->is_struct() && is_base_of(found, base, nullptr))
        check_base_access(found, base, loc);
    return found;
}

usize Parser::concept_args_end(usize k) const {
    for (int d = 0, p = 0; k < toks_.size(); ++k) {
        Tok t = toks_[k].kind;
#if FTLC_CUDA
        if (t == Tok::Eof || t == Tok::Semi) return 0;
        p += t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace ? 1
            : t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace ? -1 : 0;
        if (p < 0) return 0;
#else
        if (t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace) return 0;
        p += t == Tok::LParen || t == Tok::LBrack ? 1 : t == Tok::RParen || t == Tok::RBrack ? -1 : 0;
#endif
        if (p == 0 && (d += angle_nesting(t)) <= 0) return d == 0 ? k + 1 : 0;
    }
    return 0;
}

bool Parser::constrained_placeholder_end(usize* end) const {
    usize k = 0;
    while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) k += 2;
    usize k2 = k + 1;
    if (peek(k2).kind == Tok::Lt && !is_concept_sym(peek(k).sym) && !pending(peek(k).sym)) return false;
    if (peek(k2).kind == Tok::Lt) {
        usize e = concept_args_end(pos_ + k2);
        if (!e) return false;
        k2 = e - pos_;
    }
    *end = k2;
    if (peek(k).kind != Tok::Ident || !(peek(k2).kind == Tok::KwAuto || decltype_auto_at(k2))) return false;
    StringView n = k2 == 1 ? interner().name(peek(k).sym) : "";
    return n != "consteval" && n != "constinit" && n != "thread_local" && n != "__thread";
}

void Parser::warn_deprecated_use(Type* ty, usize start) {
    if (in_runtime() || !warn_on(Warn::Deprecated) || in_base_clause_ || in_template_code()) return;
    for (Type* c = body_class_; c && c->is_struct(); c = c->sd->outer)
        if (c->sd == ty->sd) return;
    for (Type* c = cur_class_; c && c->is_struct(); c = c->sd->outer)
        if (c->sd == ty->sd) return;
    for (usize k = start; k < pos_ && k < toks_.size(); ++k)
        if (toks_[k].kind == Tok::Ident && toks_[k].sym == ty->sd->name) {
            if (k > 0 && (toks_[k - 1].kind == Tok::KwStruct || toks_[k - 1].kind == Tok::KwClass))
                if (Tok n = toks_[k + 1].kind; n == Tok::Semi || n == Tok::LBrace || n == Tok::Colon) return;
            if (k + 1 < toks_.size() && toks_[k + 1].kind == Tok::ColonColon) continue;
            if (k + 1 < toks_.size() && (toks_[k + 1].kind == Tok::LParen || toks_[k + 1].kind == Tok::LBrace))
                return;
            warn_deprecated_class(ty, toks_[k].loc());
            return;
        }
}

DeclSpec Parser::decl_spec() {
    usize start = pos_;
    bool param = exchange(param_spec_, false);
    auto ends_spec = [&](usize k) {
        Tok f = peek(k).kind;
        return f == Tok::Comma || f == Tok::Gt || f == Tok::Shr || f == Tok::RParen || f == Tok::Semi || f == Tok::Star
            || f == Tok::Amp || f == Tok::AmpAmp || f == Tok::Ellipsis || f == Tok::ColonColon || f == Tok::LParen
            || f == Tok::LBrace || f == Tok::LBrack || f == Tok::Assign || f == Tok::Colon || (f == Tok::Ident && !(name_class(peek(k).sym) & NameSpec));
    };
    auto finish = [&](DeclSpec& ds, Type* base, bool is_const) {
        ds.ty = base;
        ds.is_const = ds.const_kw = is_const;
        if (spec_cv_ = 0; cxx() && (is_const || base->cv)) spec_qualifiers(ds, false);
        ds.cv = spec_cv_, spec_const_ = ds.is_const, spec_const_kw_ = ds.const_kw;
        return true;
    };
    auto lone_keyword = [&](DeclSpec& ds) {
        const usize k = peek().kind == Tok::KwConst;
        Type* base;
        switch (peek(k).kind) {
            case Tok::KwInt: base = int_type; break;
            case Tok::KwBool:
            case Tok::KwBool2: base = bool_type; break;
            case Tok::KwChar: base = char_type; break;
            case Tok::KwVoid: base = void_type; break;
            case Tok::KwDouble: base = double_type; break;
            case Tok::KwFloat: base = float_type; break;
            case Tok::KwAuto:
                if (!cxx()) return false;
                base = void_type;
                break;
            default: return false;
        }
        if (!ends_spec(k + 1)) return false;
        ds.is_auto = peek(k).kind == Tok::KwAuto;
        pos_ += k + 1;
        return finish(ds, base, k);
    };
    auto lone_type_name = [&](DeclSpec& ds) {
        const usize k = peek().kind == Tok::KwConst;
        const Token& t = peek(k);
        if (!cxx() || t.kind != Tok::Ident || name_class(t.sym) & NameSpec || peek(k + 1).kind == Tok::ColonColon)
            return false;
        bool tid = peek(k + 1).kind == Tok::Lt;
        const Entry* e = lookup_here(t.sym);
        if (!e || (tid ? e->kind != EntryKind::Template || !static_cast<TemplateDef*>(e->p)->is_class
                       : e->kind != EntryKind::Type))
            return false;
        pos_ += k;
        maybe_check_std_prefix();
        Type* base;
        if (tid) {
            TemplateDef* td = static_cast<TemplateDef*>(e->p);
            next();
            if ((base = instantiate_class(td, parse_template_arg_list(td)))) base = nested_type(base);
            if (!base) [[unlikely]]
                fatal(t.loc(), "'{}' does not name a type", String(interner().name(t.sym)));
        } else {
            if (!(pos_ > 0 && toks_[pos_ - 1].kind == Tok::ColonColon)) check_declared(t.sym, e, t.loc());
            base = static_cast<Type*>(e->p);
            next();
        }
        if (!ends_spec(0)) return ds = decl_spec_impl(base, k), true;
        return finish(ds, base, k);
    };
    DeclSpec ds;
    if (!lone_keyword(ds) && !lone_type_name(ds)) ds = decl_spec_impl();
    if (is(Tok::Ellipsis) && peek(1).kind == Tok::LBrack && ds.ty && ds.ty->kind == TypeKind::TParam
        && ds.ty->pack && ds.ty->count == Type::unknown_count && !ds.ty->ntv) {
        if (!lex_options.cxx26) fatal(peek().loc(), "an index into a parameter pack needs `-std=c++26`");
        Type* pack = ds.ty;
        ds.ty = pack->params[pack_index(pack->params.size())];
        spec_qualifiers(ds, ds.cv & Type::cv_volatile);
        ds.cv = spec_cv_, spec_const_ = ds.is_const, spec_const_kw_ = ds.const_kw;
    }
    ds.from = u32(start);
    if (ds.ty && ds.ty->is_struct() && ds.ty->sd->deprecated) [[unlikely]]
        warn_deprecated_use(ds.ty, start);
    auto function_declarator = [&] {
        return param || (is(Tok::Ident) && peek(1).kind == Tok::LParen
            && (peek(2).kind == Tok::RParen || (is_type_start(2) && !starts_with_functional_cast(2))));
    };
    if (!decl_types_lazy_ && !in_type_arg_ && ds.ty && (!lazy_insts_.empty() || !nested_pending_.empty())
        && !is(Tok::Star) && !is(Tok::Amp) && !is(Tok::AmpAmp) && !function_declarator()) {
        u8 cv = spec_cv_;
        bool c = spec_const_, ck = spec_const_kw_;
        complete_grown(ds.ty);
        spec_cv_ = cv, spec_const_ = c, spec_const_kw_ = ck;
    }
    return ds;
}

i64 Parser::vector_size_bytes(Type* base) {
    Expr* bytes = conditional();
    if (!in_pattern_) return const_int(bytes);
    i64 n = 0;
    if (!constant_int(bytes, &n) || n < 0 || (base && is_dependent(base))) return dependent_vector_bytes;
    return n;
}

DeclSpec Parser::decl_spec_impl(Type* base, bool is_const) {
    DeclSpec ds;
    ds.is_const = ds.const_kw = is_const;
    auto placeholder = [&] {
        usize k2;
        if (!constrained_placeholder_end(&k2)) return false;
        ds.constraint_at = u32(pos_);
        pos_ += k2;
        return true;
    };
    int longs = 0, ints = 0;
    bool is_unsigned = false, is_signed = false, saw_short = false, int128 = false;
    i64 align_as = 0, vector_bytes = 0, mode_bytes = 0;
    bool gvec = false;
    bool saw_complex = false, saw_atomic = false, saw_volatile = false;
    SrcLoc complex_at{};
    int qual_ns = -1;
    auto skip_qualifier = [&] {
        usize qe;
        int q = qual_chain(0, &qe, qual_ns);
        if (q == -1 || qe == 0) return false;
        pos_ += qe;
        if (q >= 0 || q == -2) qual_ns = q;
        return true;
    };
    i64 bitint_w = -1;
    SrcLoc bitint_loc{};
    int kw_bases = 0;
    bool c_auto = false;
    for (;;) {
        const Token& t = peek();
        if (c_auto && base == void_type
            && ((t.kind >= Tok::KwInt && t.kind <= Tok::KwFloat) || t.kind == Tok::KwStruct || t.kind == Tok::KwEnum
                || (t.kind == Tok::Ident && peek(1).kind != Tok::Assign && is_type_start(0))))
            base = nullptr, ds.is_auto = c_auto = false;
        switch (t.kind) {
            case Tok::KwConst:
                ds.is_const = ds.const_kw = true;
                next();
                continue;
            case Tok::KwConstexpr:
                ds.is_const = ds.is_constexpr = true;
                c_constexpr_ |= !cxx();
                next();
                continue;
            case Tok::KwInline:
                ds.is_inline = true;
                next();
                continue;
            case Tok::KwVolatile:
                saw_volatile = true;
                next();
                continue;
            case Tok::KwRegister:
            case Tok::KwTypename: next(); continue;
            case Tok::ColonColon:
                if (cxx() && !base && qual_ns == -1 && peek(1).kind == Tok::Ident
                    && !(longs | ints | saw_short | is_unsigned | is_signed | int128)) {
                    ++pos_;
                    if (placeholder()) continue;
                    --pos_;
                    usize qe;
                    int q = qual_chain(0, &qe);
                    if (q >= 0 && peek(qe).kind == Tok::Ident) {
                        pos_ += qe;
                        qual_ns = q;
                        continue;
                    }
                }
                break;
            case Tok::KwStatic:
                ds.is_static = ds.static_kw = true;
                next();
                continue;
            case Tok::KwExtern:
                ds.is_extern = true;
                next();
                continue;
            case Tok::KwTypedef:
                ds.is_typedef = true;
                next();
                continue;
            case Tok::KwUnsigned:
                is_unsigned = true;
                next();
                continue;
            case Tok::KwSigned:
                is_signed = true;
                next();
                continue;
            case Tok::KwLong:
                ++longs;
                next();
                continue;
            case Tok::KwShort:
                saw_short = true;
                next();
                continue;
            case Tok::KwInt:
                ++ints;
                next();
                continue;
            case Tok::KwChar:
            case Tok::KwBool:
            case Tok::KwBool2:
            case Tok::KwVoid:
            case Tok::KwDouble:
            case Tok::KwFloat:
                base = t.kind == Tok::KwChar ? char_type
                    : t.kind == Tok::KwVoid  ? void_type
                    : t.kind == Tok::KwDouble ? double_type
                    : t.kind == Tok::KwFloat ? float_type
                                             : bool_type;
                ++kw_bases;
                next();
                continue;
            case Tok::KwAuto:
                next();
                if (!cxx() && (base || longs || ints || is_unsigned || is_signed || saw_short)) continue;
                ds.is_auto = true, c_auto = !cxx();
                if (cxx() && !in_runtime()
                    && (is(Tok::KwStruct) || is(Tok::KwClass) || is(Tok::KwEnum) || is_ident(S_union)))
                    fatal(peek().loc(), "'auto' and a class or enumeration type in one declaration");
                base = void_type;
                continue;
            case Tok::KwStruct:
            case Tok::KwClass:
                if (elaborated_template_id(pos_)) {
                    next();
                    continue;
                }
                base = struct_spec();
                continue;
            case Tok::KwEnum: {
                if (cxx() && peek(1).kind == Tok::ColonColon) {
                    next();
                    continue;
                }
                StructDef* owner = enum_owner_;
                enum_owner_ = nullptr;
                if (Type* t = enum_spec(owner)) base = t;
                continue;
            }
            case Tok::Ident: {
                StringView n = interner().name(t.sym);
                const Entry* e;
                if (!(name_class(t.sym) & NameSpec)) {
                    const Entry* le = nullptr;
                    bool looked = cxx() ? !base : !(base || longs || ints || is_unsigned || is_signed || saw_short);
                    if (looked) le = lookup_here(t.sym);
                    if (!base && cxx() && !le && (placeholder() || range_type_renamed())) continue;
                    if (base || longs || ints || is_unsigned || is_signed || saw_short) break;
                    bool scoped = peek(1).kind == Tok::ColonColon;
                    if (scoped && skip_qualifier()) continue;
                    if (cxx() && scoped && ranges_rename()) continue;
                    if (qual_ns == -1 && !scoped) maybe_check_std_prefix();
                    e = qual_ns == -1 && looked && !scoped ? le : lookup_q(qual_ns, t.sym);
                    if (cxx() && scoped && e
                        && (e->kind == EntryKind::Var || e->kind == EntryKind::Func || e->kind == EntryKind::EnumConst)) {
                        type_lookup_ = true;
                        const Entry* te = lookup_q(qual_ns, t.sym);
                        type_lookup_ = false;
                        if (te && (te->kind == EntryKind::Type || te->kind == EntryKind::Template)) e = te;
                    }
                } else {
                if (n == "union" && !base && !lookup(t.sym)) {
                    base = struct_spec();
                    continue;
                }
                if (!base && cxx() && !(longs | ints | saw_short | is_unsigned | is_signed | int128) && is_ordering_name(t, qual_ns)) {
                    base = ordering_named(n);
                    next();
                    continue;
                }
                if (!base && cxx() && !lookup(t.sym) && placeholder()) continue;
                if (cxx() && (n == "thread_local" || n == "__thread") && !lookup(t.sym)) {
                    ds.is_static = true;
                    ds.is_tls = true;
                    next();
                    continue;
                }
                if (cxx() && (n == "consteval" || n == "constinit") && !lookup(t.sym)) {
                    Tok after = peek(1).kind;
                    if (after == Tok::Assign || after == Tok::Semi || after == Tok::Comma || after == Tok::LBrack)
                        fatal(t.loc(), "expected unqualified-id before '{}'", n);
                    if (n == "constinit") ds.is_constexpr = ds.is_constinit = true;
                    if (n == "consteval") ds.is_consteval = true;
                    next();
                    continue;
                }
                if ((n == "__ftl_vector_size" || n == "__ftl_gvec_size") && peek(1).kind == Tok::LParen) {
                    gvec = n == "__ftl_gvec_size";
                    next();
                    next();
                    vector_bytes = vector_size_bytes(base);
                    if (!vector_bytes) fatal(peek().loc(), "zero vector size");
                    expect(Tok::RParen);
                    continue;
                }
                if (n == "__ftl_mode" && peek(1).kind == Tok::LParen) {
                    next();
                    next();
                    mode_bytes = expect(Tok::IntLit).ival;
                    expect(Tok::RParen);
                    continue;
                }
                if ((!cxx() && n == "__ftl_packed") || n == "__ftl_packed_field") {
                    ds.packed |= n == "__ftl_packed_field";
                    next();
                    continue;
                }
                if (n == "__ftl_cleanup" && peek(1).kind == Tok::LParen) {
                    ds.cleanup = cleanup_marker();
                    continue;
                }
                if ((n == "alignas" || n == "_Alignas") && peek(1).kind == Tok::LParen && !lookup(t.sym)) {
                    const usize at = pos_;
                    next();
                    next();
                    i64 al = alignas_operand();
                    expect(Tok::RParen);
                    if (al == 0 && cxx()) continue;
                    if (!(t.suffix & SufGnuAligned)) alignas_tok_ = at;
                    check_alignment(al, t.loc());
                    if (al > ds.align) ds.align = u32(al);
                    if (!cxx() && al > align_as) align_as = al;
                    continue;
                }
                if ((n == "_Complex" || n == "__complex__") && !lookup(t.sym)) {
                    saw_complex = true;
                    complex_at = t.loc();
                    next();
                    continue;
                }
                if (!cxx() && !lookup(t.sym)) {
                    if (n == "_Thread_local" || n == "__thread"
                        || (n == "_Atomic" && peek(1).kind != Tok::LParen) || n == "_Noreturn" || n == "__restrict"
                        || n == "_Imaginary") {
                        if (n == "_Imaginary" && !in_runtime()) fatal(t.loc(), "FTLC does not support imaginary "
                                                                      "types");
                        if (n == "_Thread_local" || n == "__thread") ds.is_tls = true;
                        if (n == "_Atomic") saw_atomic = true;
                        next();
                        continue;
                    }
                    if (!base && n == "_Atomic") {
                        next();
                        next();
                        base = type_name();
                        saw_atomic = true;
                        expect(Tok::RParen);
                        continue;
                    }
                    if (!base && n == "__auto_type") {
                        ds.is_auto = true;
                        base = void_type;
                        next();
                        continue;
                    }
                    if (!base && n == "_BitInt" && peek(1).kind == Tok::LParen) {
                        next();
                        next();
                        bitint_loc = t.loc();
                        bitint_w = const_int(conditional());
                        expect(Tok::RParen);
                        base = int_type;
                        continue;
                    }
                }
                if (!base && (n == "typeof" || n == "__typeof__" || n == "__typeof" || n == "typeof_unqual")
                    && !lookup(t.sym) && peek(1).kind == Tok::LParen) {
                    next();
                    next();
                    usize at = pos_;
                    if (is_type_start(0) && (base = type_name(), !cxx() || is(Tok::RParen))) {
                        if (!cxx() && n == "typeof_unqual") base = unqualified_type(Types::unqual(base), false);
                        else if (!cxx() && type_name_const_) ds.is_const = ds.const_kw = true;
                    } else {
                        pos_ = at;
                        usize k = 0, r = 1;
                        while (peek(k).kind == Tok::LParen) ++k;
                        while (r <= k && peek(k + r).kind == Tok::RParen) ++r;
                        if (!cxx() && n != "typeof_unqual" && peek(k).kind == Tok::Ident && r > k
                            && peek(k + r).kind == Tok::RParen)
                            if (const Entry* en = lookup(peek(k).sym);
                                en && en->kind == EntryKind::Var && static_cast<Var*>(en->p)->is_const)
                                ds.is_const = ds.const_kw = true;
                        Func* sv_op = exchange(no_odr_use_fn_, fn_);
                        Override uneval(decltype_depth_, decltype_depth_ + 1);
                        Expr* e = expression();
                        no_odr_use_fn_ = sv_op;
                        if (!cxx() && n != "typeof_unqual" && c_const_obj(e)) ds.is_const = ds.const_kw = true;
                        base = !cxx() && n == "typeof_unqual" ? unqualified_type(e->ty, false) : e->ty;
                        if (e->kind == ExprKind::FuncRef && e->fn && base->kind == TypeKind::Func)
#if FTLC_CUDA
#else
                            base = visible_func_type(e->fn);
                        if (e->kind == ExprKind::Var && !vla_types_.empty())
                            if (auto it = vla_types_.find(e->var); it != vla_types_.end()) base = it->second;
#endif
#if FTLC_CUDA
                            base = visible_func_type(e->fn);
                        if (Type* vla = vla_type_of(e)) base = vla;
                        if (t.suffix & OpenMP::SufElement) [[unlikely]] base = base->elem();
                        if ((t.suffix & OpenMP::SufSource) && copy_takes_const(base, true))
                            base = Types::qual(base, Type::cv_const);
#endif
                        if (!cxx() && (base->kind == TypeKind::Array || base->is_ptr()) && has_effects(e)) {
                            Type* top = nullptr;
                            Type** link = &top;
                            for (Type* t = base; t->kind == TypeKind::Array || (t->is_ptr() && !t->cv); t = t->base) {
                                Type* c = arena().make<Type>();
                                *c = *t;
                                c->ptr_cache = c->quals = nullptr;
                                *link = c, link = &c->base;
                                if (t->kind == TypeKind::Array && t->vla()) {
                                    c->set_vla(comma(e, t->vla()));
                                    base = top;
                                    break;
                                }
                            }
                        }
                    }
                    expect(Tok::RParen);
                    continue;
                }
                if (!base && cxx() && (n == "__typeof__" || n == "__typeof") && !lookup(t.sym)) {
                    next();
                    base = unary()->ty;
                    continue;
                }
                if (!base && is_int128_name(n) && !lookup(t.sym)) {
                    if (n == "__uint128_t") is_unsigned = true;
                    base = int128_type(is_unsigned);
                    is_unsigned = false;
                    int128 = true;
                    next();
                    continue;
                }
                if (cxx() && n == "virtual") {
                    ds.is_virtual = true;
                    next();
                    continue;
                }
                if (cxx() && !base && n == "explicit") {
                    ds.is_explicit = explicit_spec();
                    continue;
                }
                if (cxx() && t.sym == S_friend && (!base || class_body_depth_ > 0)) {
                    ds.is_friend = true;
                    next();
                    continue;
                }
                if (cxx() && n == "mutable") {
                    ds.is_mutable = true;
                    next();
                    continue;
                }
                if (base || longs || ints || is_unsigned || is_signed || saw_short) break;
                if (skip_qualifier()) continue;
                if (cxx() && ranges_rename()) continue;
                if (qual_ns == -1) maybe_check_std_prefix();
                e = lookup_q(qual_ns, t.sym);
                }
                if (e && e->kind == EntryKind::Type && cxx() && qual_ns == -1
                    && !(pos_ > 0 && toks_[pos_ - 1].kind == Tok::ColonColon))
                    check_declared(t.sym, e, t.loc());
                qual_ns = -1;
                if (t.sym == S___ftl_gvec && !cxx() && !base && peek(1).kind == Tok::Lt) [[unlikely]] {
                    SrcLoc vloc = next().loc();
                    next();
                    Type* elem = type_name();
                    expect(Tok::Comma);
                    bool sv_gt = exchange(no_gt_, true);
                    i64 bytes = const_int(conditional());
                    no_gt_ = sv_gt;
                    expect(Tok::Gt);
                    base = gnu_vector(elem, bytes, vloc);
                    continue;
                }
                if (Type* ft = e ? nullptr : floatn_type(t.sym)) {
                    base = ft;
                    next();
                    continue;
                }
                if (e && e->kind == EntryKind::Type) {
                    base = static_cast<Type*>(e->p);
                    if (!cxx() && e->value == Entry::c_const_typedef) ds.is_const = ds.const_kw = true;
                    next();
                    if (TemplateDef* it = base->is_struct() ? base->sd->tmpl ? base->sd->tmpl : base->sd->spec_of
                                          : ctor_guide_ && base->kind == TypeKind::Dep && base->tmpl ? base->tmpl
                                                                                                                : nullptr;
                        it && is(Tok::Lt))
                        base = instantiate_class(it, parse_template_arg_list(it));
                    if (base) base = nested_type(base);
                    continue;
                }
                if (e && e->kind == EntryKind::Template && cxx() && peek(1).kind != Tok::Lt
                    && static_cast<TemplateDef*>(e->p)->is_alias) {
                    Type* pattern;
                    if (TemplateDef* target = alias_ctad_target(static_cast<TemplateDef*>(e->p), &pattern)) {
                        next();
                        base = ctad_type(target);
                        base->base = pattern;
                        if (pattern && static_cast<TemplateDef*>(e->p)->constraints()) [[unlikely]]
                            ctad_alias_[base] = static_cast<TemplateDef*>(e->p);
                        continue;
                    }
                }
                if (e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class) {
                    TemplateDef* td = static_cast<TemplateDef*>(e->p);
                    next();
                    Type* self = nullptr;
                    for (Type* c : {body_class_, cur_class_, qual_class_})
                        for (; c && !self && c->is_struct(); c = c->sd->outer)
                            if (c->sd->spec_of == td) self = c;
                    if (!is(Tok::Lt) && cxx() && !self && !(pos_ >= 2 && toks_[pos_ - 2].kind == Tok::ColonColon)) {
                        Vec<Type*> todo;
                        bool lib_named = td->runtime && !in_runtime()
                            && (is_hook(td->name, HookId::lib_vector) || is_hook(td->name, HookId::lib_basic_string));
                        for (Type* c : {body_class_, cur_class_})
                            for (; c && c->is_struct(); c = c->sd->outer) todo.push_back(c);
                        for (usize i = 0; i < todo.size() && !self && i < 256; ++i) {
                            if (Type* lb = lib_named ? lib_base_type(todo[i]) : nullptr; lb && instance_of(lb, td))
                                self = lb;
                            for (const BaseSpec& b : todo[i]->sd->bases)
                                if (b.ty && b.ty->is_struct()) {
                                    if (b.ty->sd->tmpl == td && !is_dependent(b.ty)) self = b.ty;
                                    todo.push_back(b.ty);
                                }
                        }
                    }
                    if (!is(Tok::Lt) && cxx() && self) {
                        base = nested_type(self);
                        continue;
                    }
                    if (!is(Tok::Lt) && cxx()) {
                        base = ctad_type(td);
                        continue;
                    }
                    base = instantiate_class(td, parse_template_arg_list(td));
                    if (base) base = nested_type(base);
                    continue;
                }
                if (!spec_name(t.sym)) break;
                if (Type* fixed = builtin_int_typedef(n)) {
                    base = fixed;
                    next();
                    continue;
                }
                if (is_function_wrapper_name(n) && cxx() && peek(1).kind != Tok::Lt)
                    if (const Entry* w = wrapper_base_name(t.sym)) {
                        next();
                        base = static_cast<Type*>(w->p);
                        continue;
                    }
                if (n == "function" && cxx()
                    && (peek(1).kind == Tok::Ident || peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace)) {
                    next();
                    base = fn_ctad_placeholder(n);
                    continue;
                }
                if (is_function_wrapper_name(n) && cxx() && peek(1).kind == Tok::Lt) {
                    next();
                    next();
                    Type* sig = type_name();
                    if (sig->kind == TypeKind::Func && last_ref_qual_ == 2 && n == "move_only_function") {
                        Type* rs = arena().make<Type>();
                        *rs = *sig;
                        rs->mref = 2;
                        sig = rs;
                    }
                    close_angle();
                    if ((sig->kind != TypeKind::Func && sig->kind != TypeKind::TParam && !is_dependent(sig))
                        || (sig->kind == TypeKind::Func && n == "function" && (sig->fn_const || sig->mref || sig->nx))) {
                        base = undefined_function_wrapper(sig, n);
                        continue;
                    }
                    base = function_wrapper(sig, n == "move_only_function");
                    if (is(Tok::ColonColon) && peek(1).kind == Tok::Ident) base = nested_type(base);
                    continue;
                }
                if (n == "decltype" && cxx() && peek(1).kind == Tok::LParen && peek(2).kind == Tok::KwAuto
                    && peek(3).kind == Tok::RParen) {
                    ds.is_auto = ds.decltype_auto = true;
                    base = void_type;
                    pos_ += 4;
                    continue;
                }
                if (n == "decltype" && cxx() && peek(1).kind == Tok::LParen && in_pattern_) {
                    next();
                    bool dep = false;
                    for (usize j = pos_, e = paren_close(0) + pos_; j < e; ++j)
                        if (const Entry* v = toks_[j].kind == Tok::Ident ? lookup(toks_[j].sym) : nullptr)
                            dep |= v->kind == EntryKind::EnumConst && is_value_param(v->value);
                    usize at = pos_ - 1;
#if FTLC_CUDA
                    const bool only_name = peek(1).kind == Tok::Ident && peek(2).kind == Tok::RParen;
                    if (Type* known = only_name ? value_param_type(peek(1).sym) : nullptr) {
                        skip_parens();
                        base = known;
                        continue;
                    }
#endif
                    skip_parens();
                    base = void_type;
#if !FTLC_CUDA
                    usize last = 0;
                    while (peek(last).kind == Tok::Gt || peek(last).kind == Tok::Shr) ++last;
#endif
#if !FTLC_CUDA
                    dep |= (toks_[at - 1].kind == Tok::Lt || toks_[at - 1].kind == Tok::Comma) && last
                        && (peek(last).kind == Tok::ColonColon || peek(last).kind == Tok::LBrace || peek(last).kind == Tok::Semi
                            || peek(last).kind == Tok::LazyBody);
#endif
#if FTLC_CUDA
                    auto in_angles = [&](usize k) {
                        for (int angles = 0, parens = 0;; --k) {
                            const Tok t = toks_[k].kind;
                            if (t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) ++parens;
                            else if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace || t == Tok::Semi || !k) {
                                if (--parens < 0) return false;
                            } else if (!parens && (angles += angle_nesting(t)) > 0) return true;
#else
                    usize close = 0;
                    for (int lvl = 0; lvl < 4 && !dep && (toks_[at - 1].kind == Tok::Lt || toks_[at - 1].kind == Tok::Comma);
                         ++lvl, ++close) {
                        for (int d = 0; peek(close).kind != Tok::Eof && peek(close).kind != Tok::Semi; ++close) {
                            Tok tk = peek(close).kind;
                            if ((tk == Tok::Gt || tk == Tok::Shr) && d == 0) break;
                            d += tk == Tok::Lt || tk == Tok::LParen ? 1 : tk == Tok::Gt || tk == Tok::RParen ? -1 : 0;
                            if (d < 0) break;
#endif
                        }
#if !FTLC_CUDA
                        if (peek(close).kind != Tok::Gt && peek(close).kind != Tok::Shr) break;
                        Tok next_tk = peek(close + 1).kind;
                        dep = next_tk == Tok::ColonColon;
#endif
#if FTLC_CUDA
                    };
                    dep |= toks_[at - 1].kind == Tok::Lt || (toks_[at - 1].kind == Tok::Comma && in_angles(at - 1));
#else
                        if (next_tk != Tok::Gt && next_tk != Tok::Shr && next_tk != Tok::Comma) break;
                    }
#endif
                    if (dep || (is(Tok::ColonColon) && peek(1).kind == Tok::Ident)) {
                        while (is(Tok::ColonColon) && peek(1).kind == Tok::Ident) pos_ += 2;
                        base = dep_type();
                    }
                    continue;
                }
                if (n == "decltype" && cxx() && peek(1).kind == Tok::LParen) {
                    next();
                    next();
                    Override gt(no_gt_, false);
                    usize tmark = temps_.size();
                    bool parens = false;
                    if (is(Tok::LParen))
                        for (usize j = 1, d = 0; peek(j).kind != Tok::Eof; ++j) {
                            Tok t = peek(j).kind;
                            if (t == Tok::LParen) {
                                ++d;
                            } else if (t == Tok::RParen && d-- == 0) {
                                parens = peek(j + 1).kind == Tok::RParen;
                                break;
                            }
                        }
                    Func* sv_fn = fn_;
                    if (!fn_) fn_ = global_init_func();
                    const Entry* ref_param = !parens && is(Tok::Ident) && peek(1).kind == Tok::RParen ? lookup(peek().sym)
                                                                                                    : nullptr;
                    Entry ref_copy{};
                    if (ref_param) ref_copy = *ref_param, ref_param = &ref_copy;
                    i64 ref_nttp = ref_param && ref_param->kind == EntryKind::Var ? ref_param->value
                        : ref_param && ref_param->kind == EntryKind::Func && (ref_param->value & ~fn_nttp_throws) == fn_nttp_ref ? ref_nttp_mark : 0;
                    bool deref_op = !parens && is(Tok::Star);
                    bool cast_op = !parens && is(Tok::Ident)
                        && ((peek().sym == S_static_cast) || (peek().sym == S_const_cast)
                            || (peek().sym == S_reinterpret_cast));
                    ++decltype_depth_;
                    Func* sv_uneval = no_capture_fn_;
                    bool paren_id = parens && peek(1).kind == Tok::Ident && peek(2).kind == Tok::RParen;
                    if (!paren_id) no_capture_fn_ = fn_;
                    SmallVec<CaptureMark, 2> cap_marks;
                    if (paren_id) cap_marks = capture_marks();
                    bool sv_ell = saw_ellipsis_;
                    Func* sv_op = exchange(no_odr_use_fn_, fn_);
#if FTLC_CUDA
                    SrcLoc e_at = peek().loc();
                    Expr* e = expression();
                    if (cxx() && !in_runtime() && !in_pattern_ && overload_set_value(e)
                        && !(e->fn && e->fn->runtime) && !sfinae_fails())
                        fatal(e_at, "decltype cannot resolve the address of an overloaded function");
#else
Expr* e = expression();
#endif
                    undo_captures(cap_marks);
                    bool member_access_end = pos_ >= 2 && toks_[pos_ - 1].kind == Tok::Ident
                        && (toks_[pos_ - 2].kind == Tok::Dot || toks_[pos_ - 2].kind == Tok::Arrow);
                    saw_ellipsis_ = sv_ell;
                    no_odr_use_fn_ = sv_op;
                    no_capture_fn_ = sv_uneval;
                    --decltype_depth_;
                    fn_ = sv_fn;
                    if (temps_.size() > tmark) temps_.resize(tmark);
                    expect(Tok::RParen);
                    if (cxx() && !in_runtime() && program_overload_set(e))
                        soft_error(e->loc, "'decltype' cannot name the type of an overloaded function");
                    if (e->kind == ExprKind::Comma && e->b->kind == ExprKind::Var && (e->b->var->tls_dyn || e->b->var->tls_undef))
                        e = e->b;
#if FTLC_CUDA
                    if (cxx() && e->kind == ExprKind::FuncRef && e->fn && e->ty == e->fn->ty
                        && (e->ty->base == auto_ret_ || e->ty->base == auto_ref_ret_
                            || e->ty->base == decltype_auto_ret_))
                        deduce_ret_now(e->fn), e->ty = e->fn->ty;
#endif
                    base = e->ty;
                    auto wide_temp = [&](const Expr* x) {
                        if (x->kind != ExprKind::Deref || !is_i128(x->ty)) return false;
                        for (x = x->a; x->kind == ExprKind::Cast;) x = x->a;
                        for (x = comma_last(x); x->kind == ExprKind::Cast;) x = x->a;
                        return x->kind == ExprKind::AddrOf && x->a->kind == ExprKind::Var && (x->a->var->prvalue || x->a->var->is_temp);
                    };
                    if (e->kind == ExprKind::FuncRef && e->fn && e->fn->hidden && e->ty == e->fn->ty
                        && (!e->fn->cls || e->fn->is_static))
                        base = visible_func_type(e->fn);
                    const Var* dv = e->kind == ExprKind::Var || e->kind == ExprKind::Int ? e->var : nullptr;
                    u8 ecv = obj_const(e) || (dv && dv->ty->kind != TypeKind::Ref && (dv->is_const || (dv->cv & Var::obj_const)))
                            || (e == vtmpl_const_expr_ && e->ty->kind != TypeKind::Ref)
                        ? Type::cv_const
                        : 0;
                    if ((dv && dv->ty->kind != TypeKind::Ref && (dv->cv & Var::obj_vol)) || obj_vol(e))
                        ecv |= Type::cv_volatile;
                    bool cond_gl = e->kind == ExprKind::Cond && lvalue_like(e->b) && lvalue_like(e->c)
                        && same_type(e->b->ty, e->c->ty);
                    if (cond_gl) {
                        if (obj_const(e->b) || obj_const(e->c)) ecv |= Type::cv_const;
                        if (obj_vol(e->b) || obj_vol(e->c)) ecv |= Type::cv_volatile;
                    }
                    u32 cond_xv = cond_gl ? comma_last(e->b)->xvalue + comma_last(e->c)->xvalue : 0;
                    if (cond_xv == 2) e->xvalue = true;
                    bool lv = is_lvalue_expr(e);
                    if (dv && dv->nttp && e != vtmpl_const_expr_) ecv = 0, lv = false;
                    if (const Var* o = ref_nttp == 0 && ref_param && ref_param->kind == EntryKind::Var
                            ? static_cast<const Var*>(ref_param->p) : nullptr;
                        o && o->ty->is_class() && interner().name(o->name).starts_with("__nttp"))
                        ecv &= u8(~Type::cv_const);
                    if (e->ty->kind == TypeKind::Func && (e->kind == ExprKind::FuncRef || e->kind == ExprKind::Deref)
                        && !in_runtime()) {
                        const Expr* q = e->kind == ExprKind::Deref ? e->a : nullptr;
                        if (!parens && q && q->kind == ExprKind::Var && q->var->ty->kind == TypeKind::Ref)
                            base = q->var->ty;
                        else if (!parens && q && q->kind == ExprKind::Member && q->ty->kind == TypeKind::Ref)
                            base = q->ty;
                        else if (parens || e->kind == ExprKind::Deref)
#if FTLC_CUDA
                            base = ref(base);
#else
                            base = ref(e->ty);
#endif
                    }
                    if (parens && (lv || e == vtmpl_const_expr_) && !e->xvalue && e->ty->kind != TypeKind::Ref
                        && e->ty->kind != TypeKind::Func) {
                        const Expr* last = comma_last(e);
                        while (last->kind == ExprKind::Member) last = last->a;
                        if (e == vtmpl_const_expr_ || !((last->kind == ExprKind::Var && (last->var->prvalue || last->var->is_temp)) || wide_temp(last)))
                            base = ref(Types::qual(e->ty, ecv));
                    }
                    if (parens && e == vtmpl_const_expr_ && !in_runtime() && e->ty->kind != TypeKind::Ref)
                        base = ref(Types::qual(e->ty, ecv));
                    if (parens && !in_runtime() && e->ty->kind != TypeKind::Ref && e->ty->kind != TypeKind::Func) {
                        const Expr* last = comma_last(e);
                        const Expr* root = last;
                        bool mem = false;
                        while (root->kind == ExprKind::Member) root = comma_last(root->a), mem = true;
                        bool temp_root = (root->kind == ExprKind::Var && (root->var->prvalue || root->var->is_temp))
                            || (mem && root->kind == ExprKind::Call && root->ty->is_class());
                        bool xv = mem ? root->xvalue || temp_root : (e->xvalue || last->xvalue) && !temp_root;
                        if (xv) {
                            base = ref(Types::qual(e->ty, ecv));
                            base->rref = true;
                        }
                    }
                    if (!parens && e->ty->kind != TypeKind::Ref && e->ty->kind != TypeKind::Func) {
                        bool ref_var = e->kind == ExprKind::Deref && e->a && e->a->kind == ExprKind::Var
                            && e->a->var->ty->kind == TypeKind::Ref && !e->xvalue;
                        const Expr* last = comma_last(e);
                        bool temp = (last->kind == ExprKind::Var && (last->var->prvalue || last->var->is_temp))
                            || wide_temp(last);
                        const Var* rv = ref_var ? e->a->var : nullptr;
                        if (ref_var && rv->ty->copy_in) {
                            base = Types::qual(rv->ty->base, rv->cv & Var::obj_const ? Type::cv_const : 0);
                        } else if (ref_var) {
                            base = rv->sb_decl_ty() ? rv->sb_decl_ty() : rv->ty;
                        } else if ((e->xvalue || last->xvalue) && !temp
                                   && !(e->kind == ExprKind::Member && member_access_end)) {
                            const Expr* c = last->kind == ExprKind::Deref ? last->a : last;
                            while (c && c->kind == ExprKind::Cast) c = c->a;
                            bool rc = (c && c->kind == ExprKind::Call && c->fn && (c->fn->ret_cv & Var::obj_const))
                                || obj_const(e);
                            u8 xcv = (rc ? Type::cv_const : 0) | (ecv & Type::cv_volatile);
                            base = ref(xcv ? Types::qual(e->ty, xcv) : e->ty);
                            base->rref = true;
                        } else if (((e->kind != ExprKind::Var && !member_access_end) || last->kind != ExprKind::Var
                                    || as_wide_string_var(e) || deref_op)
                                   && e->kind != ExprKind::Member && !(e->kind == ExprKind::Int && dv) && lv && !temp) {
                            base = ref(Types::qual(e->ty, ecv));
                        } else if ((dv || e == vtmpl_const_expr_) && ecv) {
                            base = Types::qual(e->ty, ecv);
                        } else if (e->kind == ExprKind::Member && e->a && e->a->ty->is_struct() && e->a->ty->sd) {
                            auto elems = [](const Type* t) { return Types::unqual(const_cast<Type*>(t->elem())); };
                            for (const Field& f : e->a->ty->sd->fields)
                                if (f.offset == u32(e->ival) && f.name && f.bit_width == e->bit_width && f.bit_offset == e->bit_offset) {
                                    u8 fcv = u8(f.ty->cv | (f.is_const ? Type::cv_const : 0) | (f.is_volatile ? Type::cv_volatile : 0));
                                    if (same_type(f.ty, e->ty)) base = Types::qual(Types::unqual(e->ty), fcv);
                                    else if (f.ty->kind == TypeKind::Array && e->ty->kind == TypeKind::Array && f.ty->count == e->ty->count
                                             && same_type(elems(f.ty), elems(e->ty)))
                                        base = fcv ? Types::qual(f.ty, fcv) : f.ty;
                                }
                        }
                    }
#if FTLC_CUDA
#else
                    if (!parens && e == vtmpl_ref_.first) base = vtmpl_ref_.second;
#endif
                    if (ref_nttp && e->ty->kind != TypeKind::Ref) {
                        base = ref(e->ty);
                        if (ref_nttp == ref_nttp_const) base->pcv |= Type::cv_const;
                    }
#if FTLC_CUDA
#endif
                    if (!parens && e->kind == ExprKind::Deref && e->a && e->a->kind == ExprKind::Member
#if FTLC_CUDA
                        && e->a->ty->kind == TypeKind::Ref && toks_[pos_ - 2].kind == Tok::Ident)
#else
                        && e->a->ty->kind == TypeKind::Ref)
#endif
                        base = e->a->ty;
                    if (Var* cv = ref_param && ref_param->kind == EntryKind::Var ? static_cast<Var*>(ref_param->p)
                                                                                 : nullptr;
                        cv && cv->sb_decl_ty())
                        base = cv->sb_decl_ty();
                    else if (cv && !cv->global && !lambdas_.empty() && fn_ && !contains(fn_->locals, cv)
                             && !cv->bf() && !cv->ty->copy_in && !cv->is_temp
                             && cv->name != S_this)
                        base = cv->ty->kind == TypeKind::Ref
                            ? cv->ty
                            : Types::qual(cv->ty, (cv->is_const || (cv->cv & Var::obj_const) ? Type::cv_const : 0)
                                                      | (cv->cv & Var::obj_vol ? Type::cv_volatile : 0));
                    if (!decltype_types_.empty())
                        if (auto it = decltype_types_.find(e); it != decltype_types_.end()) {
                            if (e != vtmpl_const_expr_) base = it->second;
                            decltype_types_.erase(it);
                        }
                    if (cast_op && pos_ >= 2 && toks_[pos_ - 2].kind == Tok::RParen && base->kind != TypeKind::Ref
                        && !base->is_class() && base->kind != TypeKind::Array)
                        base = Types::unqual(base);
                    if (is(Tok::ColonColon) && peek(1).kind == Tok::Ident)
                        base = nested_type(unref(base));
                    continue;
                }
                if (n.starts_with("__remove_") && cxx() && peek(1).kind == Tok::LParen
                    && (n == "__remove_cv" || n == "__remove_reference" || n == "__remove_cvref" || n == "__remove_pointer")) {
                    pos_ += 2;
                    Type* t = type_name();
                    expect(Tok::RParen);
                    if (n != "__remove_cv" && n != "__remove_pointer" && t->kind == TypeKind::Ref)
                        t = t->pcv ? Types::qual(t->base, t->pcv) : t->base;
                    if (n == "__remove_pointer") t = t->kind == TypeKind::Ptr && !t->mem_of ? pointee(t) : t;
                    auto plain = [](auto& self, Type* x) -> Type* {
                        if (x->kind != TypeKind::Array) return Types::unqual(x);
                        Type* b = self(self, x->base);
                        return b == x->base ? x : array(b, x->count);
                    };
                    base = n == "__remove_cv" || n == "__remove_cvref" ? plain(plain, t) : t;
                    continue;
                }
                if (n == "__underlying_type" && cxx() && peek(1).kind == Tok::LParen) {
                    next();
                    next();
                    Type* t = type_name();
                    expect(Tok::RParen);
                    base = t;
                    if (sfinae_ && !in_pattern_ && !t->is_enum && (t->is_scalar() || t->is_class() || t->kind == TypeKind::Void))
                        sfinae_fail_ = true;
                    if (t->is_enum)
                        for (Type* c :
                             {bool_type, char_type, uchar_type, short_type, ushort_type, int_type, uint_type,
                              long_type, ulong_type, schar_type, llong_type, ullong_type, char8_type, char16_type,
                              char32_type, wchar_type})
                            if (c && c->kind == t->kind && c->alt == t->alt && c->chr == t->chr) base = c;
                    if (t->is_enum && unsigned_enums_.contains(Types::unqual(t))) base = t->size == 8 ? ulong_type : uint_type;
                    continue;
                }
                break;
            }
            default: break;
        }
        break;
    }
    if ((longs || ints || is_unsigned || is_signed || saw_short || kw_bases > 1)
        && (longs > 2 || (is_unsigned && is_signed) || (saw_short && longs) || kw_bases > 1 || ints > 1
         || (ints && base && !bitint_loc.line)
         || ((base == char_type || base == bool_type || base == void_type) && (longs || saw_short))
         || ((base == bool_type || base == void_type) && (is_unsigned || is_signed))
         || (base && base->is_float() && (is_unsigned || is_signed || saw_short || longs > (base == double_type))))
        && !in_runtime())
        fatal(peek().loc(), "invalid combination of type specifiers");
    if (bitint_loc.line) {
        if (bitint_w < (is_unsigned ? 1 : 2) || bitint_w > 128)
            fatal_printf(bitint_loc,
                  bitint_w > 128 ? "FTLC does not support _BitInt(%lld): the widest _BitInt is 128 bits "
                                   "(BITINT_MAXWIDTH)"
                                 : "_BitInt(%lld): the width must be %s..128 (BITINT_MAXWIDTH)",
                  static_cast<long long>(bitint_w), is_unsigned ? "1" : "2");
        base = bitint_type(u32(bitint_w), is_unsigned);
        is_unsigned = is_signed = false;
    }
    if (!base) {
        if (saw_short)
            base = is_unsigned ? ushort_type : short_type;
        else if (longs)
            base = longs > 1 ? (is_unsigned ? ullong_type : llong_type) : is_unsigned ? ulong_type : long_type;
        else if (ints || is_unsigned || is_signed)
            base = is_unsigned ? uint_type : int_type;
        else if (saw_complex)
            base = double_type;
        else if (is(Tok::Ident) && (peek().sym == sym_imported_ || peek().sym == sym_import_))
            fatal(peek().loc(), "'__import' can only appear at namespace scope");
        else if (const UnsupportedFeature* np = is(Tok::Ident) && !diag_quiet() ? unsupported_name(interner().name(peek().sym)) : nullptr)
            fatal_unsupported(peek().loc(), *np);
        else if (String why = not_a_type_name(); !why.empty())
            fatal(peek().loc(), "{}", why);
        else
            fatal(peek().loc(), "expected a type");
    } else if (base == double_type && longs) {
        base = x87_ld() ? ld_type() : ldouble_type;
    } else if (base == char_type && is_unsigned) {
        base = uchar_type;
    } else if (base == char_type && is_signed) {
        base = schar_type;
    } else if (int128 && is_unsigned) {
        base = int128_type(true);
    }
    if (mode_bytes || saw_complex || saw_atomic || saw_volatile || vector_bytes || align_as) {
        if (mode_bytes > 32) {
            i64 m = mode_bytes & 31;
            saw_complex |= mode_bytes > 64;
            base = m == 4 ? float_type : m == 8 ? double_type
                : floatn_type(m == 2 ? S__Float16 : m == 3 ? S___bf16 : m == 10 ? S__Float64x : S__Float128);
        } else if (mode_bytes && base->is_integer() && base->kind != TypeKind::Bool) {
            bool u = base->is_unsigned();
            base = mode_bytes == 1 ? (u ? uchar_type : schar_type) : mode_bytes == 2 ? (u ? ushort_type : short_type)
                : mode_bytes == 4 ? (u ? uint_type : int_type) : mode_bytes == 8 ? (u ? ulong_type : long_type)
                : int128_type(u);
        }
        if (saw_complex && base->is_integer() && !in_runtime() && !diag_quiet())
            warning(Warn::IntegerComplex, complex_at,
                    "integer complex types are not supported; treated as double _Complex");
        if (saw_complex) base = cplx_type(base);
        if (!sf_used_ && is_sf(base) && !is_ld(base) && !in_runtime()) sf_used_ = true;
        if (saw_atomic && !cxx()) {
            if (ds.is_auto && base == void_type) ds.atomic_auto = true;
            else base = c_atomic_type(base);
        }
        Type* el = base->elem();
        if (saw_volatile && !cxx() && !(base->kind == TypeKind::Array && base->vla())
            && (el->is_scalar() || el->kind == TypeKind::Void || (el->is_struct() && !is_cplx(el)))) {
            if (base != void_type) base = qualified_type(base, false);
            else base = volatile_void_ ? volatile_void_ : (volatile_void_ = qualified_type(base, false));
        }
        if (vector_bytes) base = gvec ? cxx_gvec(base, vector_bytes, peek().loc()) : gnu_vector(base, vector_bytes, peek().loc());
        if (align_as > base->align && base->kind != TypeKind::Void) base = aligned_type(base, u32(align_as));
    }
    ds.ty = base;
    spec_cv_ = 0;
    if ((ds.const_kw || saw_volatile || base->cv) && cxx()) spec_qualifiers(ds, saw_volatile);
    ds.cv = spec_cv_;
    spec_const_ = ds.is_const;
    spec_const_kw_ = ds.const_kw;
    return ds;
}

void Parser::spec_qualifiers(DeclSpec& ds, bool vol) {
    u8 cv = u8((ds.const_kw ? Type::cv_const : 0) | (vol ? Type::cv_volatile : 0));
    if (vol) note_volatile();
    if (Type* t = ds.ty; t->cv) {
        cv |= t->cv;
        if (t->cv & Type::cv_const) ds.is_const = ds.const_kw = true;
        ds.ty = t->unq;
    }
    spec_cv_ = cv;
}

i64 Parser::alignas_operand() {
    ScopeConstTemps st(*this);
    const Entry* pe = is(Tok::Ident) && peek(1).kind == Tok::Ellipsis && peek(2).kind == Tok::RParen ? lookup(peek().sym)
                                                                                                    : nullptr;
    Type* pack = pe && pe->kind == EntryKind::Type ? static_cast<Type*>(pe->p) : nullptr;
    if (pack && pack->kind == TypeKind::TParam && pack->pack && pack->count == Type::unknown_count) {
        i64 al = 0;
        for (Type* x : pack->params) al = max<i64>(al, x->ntv ? x->count : x->align);
        pos_ += 2;
        return al;
    }
    if (!is_type_start(0)) {
        Override sv(ice_, true);
        return const_int(conditional());
    }
    usize at = pos_;
    Type* aty = type_name();
    if (!(cxx() && aty->is_class() && is(Tok::ColonColon))) return complete_lazy(aty->elem()), i64(aty->align);
    pos_ = at;
    return const_int(conditional());
}

void Parser::check_alignment(i64 al, SrcLoc loc) {
    if (al < 0 || al & (al - 1)) fatal(loc, "requested alignment %lld is not a power of 2", static_cast<long long>(al));
    if (al > 32768) fatal(loc, "requested alignment %lld is too large", static_cast<long long>(al));
}

bool Parser::elaborated_template_id(usize k) const {
    if (!cxx()) return false;
    k = past_qualifier_ids(k + 1 + (toks_[k + 1].kind == Tok::ColonColon));
    if (toks_[k].kind != Tok::Ident || toks_[k + 1].kind != Tok::Lt) return false;
    usize e = k + 1;
    for (int d = 0, p = 0;; ++e) {
        Tok t = toks_[e].kind;
        if (t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace) return false;
        p += t == Tok::LParen ? 1 : t == Tok::RParen ? -1 : 0;
        if (p <= 0 && (d += angle_nesting(t)) <= 0) {
            if (d < 0) return d == -1 && t == Tok::Shr;
            break;
        }
    }
    Tok t = toks_[++e].kind;
    if (t == Tok::Ident) return toks_[e].sym != S_final;
    return t == Tok::Star || t == Tok::Amp || t == Tok::AmpAmp || t == Tok::LParen || t == Tok::RParen
        || t == Tok::Comma || t == Tok::Gt;
}

Type* Parser::struct_spec() {
    bool is_union = is_ident(S_union);
    u32 pragma_pack = peek().suffix;
    SrcLoc loc = next().loc();
    bool packed = false;
    while (!cxx() && is_ident(S___ftl_packed)) next(), packed = true;
    if (cxx() && ((is(Tok::Ident) && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident)
                  || (is(Tok::ColonColon) && peek(1).kind == Tok::Ident)))
        if (Type* t = out_of_class_nested()) return t;
    if (cxx() && is(Tok::Ident) && peek(1).kind == Tok::Lt)
        if (const Entry* e = lookup(peek().sym); e && e->kind == EntryKind::Template
            && static_cast<TemplateDef*>(e->p)->is_class)
            if (usize j = angle_end(pos_ + 1); j && toks_[j].kind == Tok::ColonColon && toks_[j + 1].kind == Tok::Ident
                && (j = past_qualifier_ids(j + 1) - 1, true)
                && (toks_[j + 2].kind == Tok::LBrace || toks_[j + 2].kind == Tok::Colon
                    || (toks_[j + 2].kind == Tok::Ident && toks_[j + 2].sym == S_final))) {
                TemplateDef* td = static_cast<TemplateDef*>(e->p);
                next();
                Type* cls = instantiate_class(td, template_args(td, parse_template_arg_list(td)));
                complete_lazy(cls);
                while (peek(2).kind == Tok::ColonColon && peek(3).kind == Tok::Ident && cls && cls->is_struct() && cls->sd) {
                    cls = cls->sd->nested_named(peek(1).sym), pos_ += 2;
                    if (cls) complete_lazy(cls);
                }
                Type* in = cls && cls->is_struct() && cls->sd ? cls->sd->nested_named(peek(1).sym) : nullptr;
                if (!in || !in->is_struct() || !in->sd) fatal(peek(1).loc(), "no member class of that name");
                if (in->sd->complete) fatal(peek(1).loc(), "redefinition of '{}'", Types::str(in));
                u32 nm = peek(1).sym;
                pos_ += 2;
                class_body(in, nm);
                return in;
            }
    bool anon = !is(Tok::Ident);
    SrcLoc name_at = peek().loc();
    usize name_pos = pos_;
    u32 name = anon ? interner().intern("__anon_struct") : next().sym;
    if (is_ident(S_final) && (peek(1).kind == Tok::LBrace || peek(1).kind == Tok::Colon))
        next(), final_pending_ = true;
    Type* anon_slot = nullptr;
    u32 key = cxx() ? ns_mangle(name) : name;
    bool nest = cxx() && nested_outer_;
    if (nest) {
        String k = String(interner().name(key));
        for (Type* o = nested_outer_; o && o->is_struct() && o->sd; o = o->sd->outer)
            k = String(interner().name(o->sd->name)) + "::" + k;
        u32 nk = interner().intern(k);
        if (tags_.contains(nk) || is(Tok::LBrace) || is(Tok::Colon) || is(Tok::Semi)) key = nk;
        else nest = false;
    }
    bool fwd_decl = is(Tok::Semi) && !(name_pos >= 2 && toks_[name_pos - 2].kind == Tok::Assign)
        && !exchange(new_type_, false);
    if (cxx() && !anon && !nest && cur_class_ && !is(Tok::LBrace) && !is(Tok::Colon) && !fwd_decl
        && none_of(block_tags_, [&](const BlockTag& b) { return b.key == key; }))
        for (Type* o = cur_class_; o && o->is_struct() && o->sd; o = o->sd->outer)
            if (Type* in = o->sd->nested_named(name); in && in->is_struct() && in->sd->is_union == is_union) return in;
    if (cxx() && !anon && !nest && !is(Tok::LBrace) && !is(Tok::Colon) && !fwd_decl
        && !tags_.contains(key))
        if (const Entry* e = lookup(name); e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_struct()
                                           && static_cast<Type*>(e->p)->sd->is_union == is_union
                                           && (!e->rt || in_runtime() || static_cast<Type*>(e->p)->sd->name == name))
            return static_cast<Type*>(e->p);
    if (cxx() && !anon && cur_ns_ && !nest && !is(Tok::LBrace) && !is(Tok::Colon) && !fwd_decl
        && !tags_.contains(key)) {
        for (u32 ns = nss_[cur_ns_].parent;; ns = nss_[ns].parent) {
            u32 k2 = ns ? interner().intern(ns_prefix(ns) + String(interner().name(name))) : name;
            auto it = tags_.find(k2);
            auto in_library = [&] {
                const StructDef* sd = it->second->sd;
                return sd && sd->def_pos && sd->def_pos < user_start_;
            };
            if (it != tags_.end() && (!view_filter_ || in_library() || !view_hides(it->second))) {
                key = k2;
                break;
            }
            if (!ns) break;
        }
    }
    bool td_anon = false;
    usize kw = pos_ ? pos_ - 1 : 0;
    while (kw && toks_[kw].kind == Tok::Ident && toks_[kw].sym == S___ftl_packed) --kw;
    if (anon && !cxx() && tu_main_lines_ && depth() == 0 && !nested_outer_ && is(Tok::LBrace) && kw >= 1
        && toks_[kw - 1].kind == Tok::KwTypedef && in_tu_main(loc)) {
        usize k = typedef_name_after(closer(pos_));
        if (k) key = interner().intern("typedef " + String(interner().name(toks_[k].sym))), td_anon = true;
    }
    u32 cxx_td_key = 0;
    if (anon && (cxx() || unit_langs_) && depth() == 0 && !nested_outer_ && class_body_depth_ == 0 && is(Tok::LBrace)
        && pos_ >= 2 && toks_[pos_ - 2].kind == Tok::KwTypedef && !in_runtime()) {
        if (usize k = typedef_name_after(closer(pos_))) {
            if (cxx()) anon_td_ = u64{pos_} << 32 | toks_[k].sym;
            cxx_td_key = interner().intern("typedef " + ns_prefix(cur_ns_) + String(interner().name(toks_[k].sym)));
            bool c_tags = false;
            for (usize j = pos_ + 1, e = cxx() ? pos_ : closer(pos_); j < e && !c_tags; ++j)
                c_tags = toks_[j].kind == Tok::KwStruct || toks_[j].kind == Tok::KwEnum
                    || (toks_[j].kind == Tok::Ident && toks_[j].sym == S_union);
            if (auto it = tags_.find(cxx_td_key); !c_tags && it != tags_.end() && it->second->sd->complete
#if FTLC_CUDA
                && it->second->sd->def_unit != tu_count_
                && tu_first_difference(it->second->sd->def_pos, pos_) == SIZE_MAX
                && !tu_means_other(it->second->sd->def_pos, pos_, toks_[k].sym)) {
#else
                && it->second->sd->def_unit != tu_count_ && tu_first_difference(it->second->sd->def_pos, pos_) == SIZE_MAX) {
#endif
                skip_class_body();
                return it->second;
            }
        }
    }
    Type** rt_slot = nullptr;
    if (!cxx() && !anon && !runtime_tags_.empty() && in_runtime())
        if (auto it = runtime_tags_.find(key); it != runtime_tags_.end()) rt_slot = &it->second;
    Type*& slot = rt_slot ? *rt_slot : anon && !td_anon ? anon_slot : tags_[key];
    if (!cxx() && slot && !anon && !rt_slot && depth() == 0 && !nested_outer_ && slot->is_struct()
        && slot->sd->complete && slot->sd->def_pos && slot->sd->def_pos < user_start_ && !in_runtime()
        && (is(Tok::LBrace) || (is(Tok::Semi) && unit_defines_tag(name)))) {
        runtime_tags_.try_emplace(key, slot);
        slot = nullptr;
    }
#if !FTLC_CUDA
    if (td_anon && slot) slot = nullptr;
#endif
#if FTLC_CUDA
    if (td_anon && slot) slot = nullptr;
    if (nest && slot && slot->sd->outer != nested_outer_) slot = nullptr;
    if (cxx() && slot && !anon && depth() == 0 && class_body_depth_ == 0 && !nested_outer_
        && (is(Tok::LBrace) || (is(Tok::Colon) && peek(1).kind != Tok::Colon) || (is(Tok::Semi) && header_unnamed(loc)))
        && slot->is_struct() && slot->sd->complete && slot->sd->def_pos >= user_start_
        && slot->sd->def_unit != tu_count_)
        if (header_unnamed(loc)) {
            slot = nullptr;
            tu_distinct_tags_.insert(key);
        } else if (usize k = tu_first_difference(slot->sd->def_pos, pos_); k == SIZE_MAX) {
            if (tu_means_other(slot->sd->def_pos, pos_, name, 0, !named_here(slot))) {
                slot = nullptr;
                tu_distinct_tags_.insert(key);
            }
        } else {
            Vec<MemberText> added;
            const bool one = (named_here(slot) || !device_code_differs(slot->sd->def_pos, pos_, name))
                && (tu_same_but_bodies(slot->sd->def_pos, pos_)
                    || members_of_other_text(slot->sd->def_pos, pos_, name, added));
            if (!one || !Cuda::on()) odr_differs(slot->sd->def_pos, k, name, loc);
            if (one) {
                add_members(slot, added);
                skip_class_body();
                return slot;
            }
#else
    if (cxx() && slot && !anon && depth() == 0 && class_body_depth_ == 0 && !nested_outer_ && is(Tok::LBrace)
        && slot->is_struct() && slot->sd->complete && slot->sd->def_pos >= user_start_ && slot->sd->def_unit != tu_count_
        && !(tu_main_lines_ && in_tu_main(loc)))
        if (usize at = SIZE_MAX, k = tu_first_difference(slot->sd->def_pos, pos_, false, view_hides(slot) ? nullptr : &at);
            k != SIZE_MAX) {
            odr_differs(slot->sd->def_pos, k, name, loc);
#endif
            slot = nullptr;
#if FTLC_CUDA
            tu_distinct_tags_.insert(key);
#endif
        }
    if (view_filter_ && slot && cxx() && !anon && depth() == 0 && class_body_depth_ == 0 && !in_runtime())
        tu_view_decls_[slot].push_back({static_cast<u32>(tu_count_), read_of_line(loc.line)});
    bool in_main = in_tu_main(loc);
#if FTLC_CUDA
    const bool file_tag = depth() == 0 || (!cxx() && !fn_ && !is(Tok::LBrace));
#else
    bool file_tag = depth() == 0 || (!cxx() && !fn_ && !is(Tok::LBrace));
#endif
    if (tu_main_lines_ && (!anon || td_anon) && file_tag && !nested_outer_
#if !FTLC_CUDA
        && (in_main || (cxx() && !anon && !in_runtime() && !tu_prev_tags_.empty())))
        if (auto prev = tu_prev_tags_.find(key); prev != tu_prev_tags_.end() && (!slot || slot == prev->second.t)) {
            bool def = is(Tok::LBrace) || (cxx() && is(Tok::Colon) && peek(1).kind != Tok::Colon);
            if (def && prev->second.pos != SIZE_MAX) {
#endif
#if FTLC_CUDA
        && (in_main || (cxx() && !anon && !in_runtime() && !tu_prev_tags_.empty())) && !header_unnamed(loc)) {
        const bool def = is(Tok::LBrace) || (cxx() && is(Tok::Colon) && peek(1).kind != Tok::Colon);
        if (const TagVersion* prev = tu_prev_tag(key, name, def); prev && (!slot || slot == prev->t)) {
            if (def && prev->pos != SIZE_MAX) {
                const bool may_be_same = in_main || tu_first_difference(prev->pos, pos_) == SIZE_MAX;
                if (Type* same = may_be_same ? tu_same_class(*prev, name, loc) : nullptr) {
#else
                if (Type* same = in_main || tu_first_difference(prev->second.pos, pos_) == SIZE_MAX ? tu_same_class(key, name, loc) : nullptr) {
#endif
                    if (!slot && cxx()) declare(name, EntryKind::Type, same, 0, loc);
                    if (!slot && in_main) tu_tag(key, same, loc);
                    slot = same;
                    return same;
                }
                if (in_main) slot = nullptr, tu_distinct_tags_.insert(key);
#if FTLC_CUDA
            } else if (!slot && (def ? !prev->t->sd->complete
                                     : prev->pos == SIZE_MAX || tu_unit_defines_same(name, prev->pos))) {
                slot = prev->t;
#else
            } else if (!slot && (def ? !prev->second.t->sd->complete
                                     : prev->second.pos == SIZE_MAX || tu_unit_defines_same(name, prev->second.pos))) {
                slot = prev->second.t;
#endif
                if (cxx()) declare(name, EntryKind::Type, slot, 0, loc);
                if (in_main) tu_tag(key, slot, loc);
            } else if (!slot && !def && in_main) {
                tu_distinct_tags_.insert(key);
            }
        }
#if FTLC_CUDA
    }
#endif
    bool own_class = cxx() && slot && !anon && !in_runtime() && slot->is_struct() && slot->sd->complete
        && !slot->sd->user_class && !slot->sd->tmpl && !nested_outer_ && depth() == 0
        && (is(Tok::LBrace) || (is(Tok::Colon) && peek(1).kind != Tok::Colon));
    if (own_class && unit_langs_ && slot->sd->def_pos && slot->sd->def_pos < user_start_) runtime_tags_.try_emplace(key, slot);
    bool shadow = !anon && fn_ && depth() > 0 && slot
        && (is(Tok::LBrace) || (cxx() ? fwd_decl || (is(Tok::Colon) && peek(1).kind != Tok::Colon) : is(Tok::Semi)))
        && none_of(block_tags_, [&](const BlockTag& b) { return b.depth == depth() && b.key == key; });
    if (!slot || own_class || shadow || (cxx() && depth() == 0 && slot->sd->local_fn && !anon)
        || (slot->sd->complete && (is(Tok::LBrace) || (cxx() && is(Tok::Colon))) && depth() > 0)) {
        if (!anon && fn_ && depth() > 0) block_tags_.push_back({depth(), key, slot});
        StructDef* sd = arena().make<StructDef>();
        sd->name = name;
        sd->ns = cur_ns_;
        sd->outer = nest ? nested_outer_ : nullptr;
        if (cxx() && fn_ && depth() > 0 && !anon) {
            sd->local_id = ++local_classes_, sd->local_fn = fn_;
            if (u32 n = local_names_[{fn_, name}]++) local_disc_[sd] = n;
        }
#if FTLC_CUDA
        else if (cxx() && !anon && tu_distinct_tags_.contains(key)) sd->local_id = ++local_classes_;
#endif
        if (cxx() && fn_ && depth() > 0 && !sd->outer) {
            Func* in = fn_;
            while (in->cls && in->cls->is_struct() && in->cls->sd->is_closure && in->cls->sd->closure_of)
                in = in->cls->sd->closure_of;
            if (in->cls && in->cls->is_struct()) sd->local_in = in->cls;
        }
        nested_outer_ = nullptr;
        slot = arena().make<Type>();
        slot->kind = TypeKind::Struct;
        slot->sd = sd;
        sd->is_union = is_union;
        sd->shadows_lib = own_class
            || (cxx() && !anon && !in_runtime() && !cur_ns_ && !sd->outer && depth() == 0 && interner().name(name) == "string");
        sd->str_view = cxx() && in_runtime() && !cur_ns_ && !sd->outer && interner().name(name) == "string_view";
        if (cxx() && !anon) {
            bool names = depth() == 0 && class_body_depth_ > 0 && !sd->outer && !is(Tok::LBrace) && !is(Tok::Colon) && !fwd_decl;
            Override<int> outside(class_body_depth_, names ? 0 : class_body_depth_);
            declare(name, EntryKind::Type, slot, 0, loc);
        } else if (anon_td_ >> 32 == pos_) sd->linkage_name = u32(anon_td_);
        if (cxx() && !anon && sd->outer && depth() == 0 && class_body_depth_ > 0)
            member_shadows_.push_back({name, slot});
        if ((!anon || td_anon) && file_tag && in_main) tu_tag(key, slot, loc);
    }
    Type* st = slot;
    if (view_filter_ && cxx() && !anon && class_body_depth_ > 0 && !st->sd->outer && !fn_ && !in_runtime())
        tu_view_decls_[st].push_back({static_cast<u32>(tu_count_), read_of_line(loc.line)});
    if (!anon && !lx_.attrs.empty()) {
        auto it = std::ranges::lower_bound(lx_.attrs, name_pos, {}, &LexResult::AttrRec::at);
        if (it != lx_.attrs.end() && it->at == name_pos && it->cls) {
            st->sd->deprecated |= (it->fn & FnAttr::Deprecated) != 0;
            st->sd->nodiscard |= (it->fn & FnAttr::NoDiscard) != 0;
            if (it->msg) class_msg_[st->sd] = &lx_.attr_texts[it->msg - 1];
        }
    }
    if (Type* o = is(Tok::Semi) && cxx() && !anon && !st->sd->complete && !st->sd->lazy ? st->sd->outer : nullptr;
        o && o->is_struct() && o->sd && o->sd->tmpl && !o->sd->complete && contains(instantiating_, o->sd)) [[unlikely]]
        for (TemplateDef* def : o->sd->tmpl->nested_defs)
            if (!def->outer && def->name == name && primary_args_written(def) && nested_def_owner(o, def) == o) {
                if (o->sd->nested_named(name) != st) o->sd->add_nested(name, st);
                st->sd->lazy = true;
                nested_pending_[st] = {o, def};
                break;
            }
    if (is(Tok::LBrace) || (cxx() && is(Tok::Colon) && peek(1).kind != Tok::Colon)) {
        if (cxx() && !anon && st->sd->outer && st->sd->outer->is_struct() && st->sd->outer->sd->nested_named(name) != st)
            st->sd->outer->sd->add_nested(name, st);
        if (tu_main_lines_ && (!anon || td_anon) && depth() == 0 && !st->sd->complete && in_tu_main(loc))
            tu_tag_pos_[st] = pos_;
        if (is(Tok::LBrace)) {
            usize k = closer(pos_) - pos_;
            for (usize j = k + 1;;) {
                if (is_ident(S___ftl_packed, j)) {
                    packed = true;
                    break;
                }
                if (!is_ident(sym_ftl_alignas_, j) || peek(j + 1).kind != Tok::LParen) break;
                j += 2;
                for (int d = 1; d > 0 && peek(j).kind != Tok::Eof; ++j)
                    d += peek(j).kind == Tok::LParen ? 1 : peek(j).kind == Tok::RParen ? -1 : 0;
            }
        }
        if (st->sd->complete && st->sd->def_pos && st->sd->def_pos >= user_start_ && !anon && class_redefined(st, name_at)) return st;
        st->sd->def_pos = u32(pos_), st->sd->def_unit = u32(tu_count_);
        if (!cxx() && !anon && tu_main_lines_) c_tag_at_[u32(pos_)] = st;
        if (cxx_td_key && cxx()) tags_.try_emplace(cxx_td_key, st);
        packed_body_ = packed ? packed_attr : pragma_pack;
#if FTLC_CUDA
        if (cxx() && !anon && !packed_body_ && defer_nested_class(st)) return st;
#else
        if (cxx() && is(Tok::Colon) && !anon && !packed && defer_nested_class(st)) return st;
#endif
        class_body(st, name);
        for (;;) {
            while (is_ident(S___ftl_packed)) next();
            if (!is_ident(sym_ftl_alignas_) || peek(1).kind != Tok::LParen) break;
            next();
            next();
            SrcLoc aloc = peek().loc();
            i64 a = const_int(conditional());
            expect(Tok::RParen);
            check_alignment(a, aloc);
            if (a > st->align) {
                st->align = u32(a);
                st->size = (st->size + st->align - 1) / st->align * st->align;
            }
        }
        if (!in_runtime() && type_word_after_body()) {
            String what = anon ? String("the class") : "'" + Types::display(st) + "'";
            fatal(toks_[pos_ - 1].loc(), "expected ';' after the definition of {}", what);
        }
    }
    return st;
}

#if FTLC_CUDA
#endif
bool Parser::defer_nested_class(Type* st) {
    Type* in = st->sd->outer;
    const TemplateDef* td = in && in->is_struct() ? in->sd->tmpl : nullptr;
    if (!td || in->sd->complete || in_pattern_ || in_runtime()) return false;
    if (in->sd->partial) td = in->sd->partial;
    if (in->sd->bindings.size() != td->params.size()) return false;
#if FTLC_CUDA
    const usize body = pos_;
    skip_class_body();
    if (is_ident(sym_ftl_alignas_)) return pos_ = body, false;
#else
    bool wait = false;
    int angle = 0;
    for (usize k = pos_ + 1; toks_[k].kind != Tok::LBrace && !wait; ++k) {
        if (toks_[k].kind == Tok::Eof || toks_[k].kind == Tok::Semi) return false;
        angle += angle_nesting(toks_[k].kind);
        Tok after = toks_[k + 1].kind;
        if (angle || toks_[k].kind != Tok::Ident || toks_[k - 1].kind == Tok::ColonColon || (after != Tok::LBrace && after != Tok::Comma)) continue;
        const Entry* e = lookup(toks_[k].sym);
        const Type* b = e && e->kind == EntryKind::Type ? static_cast<const Type*>(e->p) : nullptr;
        wait = b && b->is_struct() && !b->sd->complete && !b->sd->lazy && b != st;
    }
    if (!wait) return false;
#endif
    auto* def = arena().make<TemplateDef>();
    def->name = st->sd->name;
    def->params = td->params;
    def->ns = in->sd->ns;
#if FTLC_CUDA
    def->body_pos = body;
#else
    def->body_pos = pos_;
#endif
    st->sd->lazy = true;
#if FTLC_CUDA
    st->sd->is_final |= exchange(final_pending_, false);
#endif
    nested_pending_[st] = {in, def};
#if !FTLC_CUDA
    skip_class_body();
#endif
    return true;
}

Type* Parser::out_of_class_nested() {
    usize qe;
    int q = qual_chain(0, &qe);
    Type* cls = nullptr;
    if (q >= 0) {
        const Entry* ce = peek(qe).kind == Tok::Ident ? lookup_in(u32(q), peek(qe).sym) : nullptr;
        if (ce && ce->kind == EntryKind::Type) cls = static_cast<Type*>(ce->p);
        else if (peek(qe).kind == Tok::Ident) {
            u32 n = peek(qe).sym, k = q ? interner().intern(ns_prefix(u32(q)) + String(interner().name(n))) : n;
            if (auto it = tags_.find(k); it != tags_.end()) cls = it->second;
        }
    } else if (q == -2) {
        const Entry* ce = peek(qe).kind == Tok::Ident ? lookup_q(-2, peek(qe).sym) : nullptr;
        if (ce && ce->kind == EntryKind::Type) cls = static_cast<Type*>(ce->p);
        else if (peek(qe).kind == Tok::Ident)
            if (auto it = tags_.find(peek(qe).sym); it != tags_.end()) cls = it->second;
    } else if (q == -1) {
        const Entry* ce = lookup(peek().sym);
        if (ce && ce->kind == EntryKind::Type) cls = static_cast<Type*>(ce->p);
        else if (ce && peek().kind == Tok::Ident)
            if (auto it = tags_.find(ns_mangle(peek().sym)); it != tags_.end()) cls = it->second;
    }
    usize off = q == -1 ? 0 : qe;
    Type* in = nullptr;
    while (cls && cls->is_struct() && cls->sd && peek(off + 1).kind == Tok::ColonColon
           && peek(off + 2).kind == Tok::Ident) {
        if (peek(off + 2).sym == cls->sd->name && peek(off + 3).kind == Tok::ColonColon) {
            off += 2;
            continue;
        }
        in = cls->sd->nested_named(peek(off + 2).sym);
        for (usize b = 0; !in && b < cls->sd->bases.size(); ++b)
            if (Type* bt = cls->sd->bases[b].ty; bt->is_struct() && bt->sd) in = bt->sd->nested_named(peek(off + 2).sym);
        if (!in || !in->is_struct()) return nullptr;
        cls = in;
        off += 2;
    }
    Tok after = peek(off + 1).kind;
    bool fin = is_ident(S_final, off + 1) && (peek(off + 2).kind == Tok::LBrace || peek(off + 2).kind == Tok::Colon);
    if (fin) after = peek(off + 2).kind;
    bool def = after == Tok::LBrace || (after == Tok::Colon && peek(off + 2 + fin).kind != Tok::Colon);
    if (!def && cls && cls->is_struct() && cls->sd && (in || q != -1)) {
        pos_ += off + 1;
        return cls;
    }
    if (!in && def && q >= 0 && cls && cls->is_struct() && cls->sd) in = cls;
    if (!in || !def) return nullptr;
    bool again = in->sd->complete && in->sd->def_pos >= user_start_ && in->sd->def_unit != tu_count_;
    if (in->sd->complete && !again) fatal(peek(off).loc(), "redefinition of '{}'", Types::str(in));
    u32 name = peek(off).sym;
    pos_ += off + 1;
    if (again) return class_redefined(in, toks_[pos_ - 1].loc()), in;
    if (tu_main_lines_) in->sd->def_pos = u32(pos_), in->sd->def_unit = u32(tu_count_);
    Override sv_ns(cur_ns_, cur_ns_);
    if (q >= 0) cur_ns_ = u32(q);
    class_body(in, name);
    return in;
}

void Parser::skip_to_class_body(const TemplateDef* td) {
    usize k = pos_;
    for (int angles = 0, nested = 0, count = 1;; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof) {
            if (!count) break;
            k = pos_ - 1, angles = nested = count = 0;
            continue;
        }
        if (t == Tok::LParen) {
            ++nested;
        } else if (t == Tok::RParen || t == Tok::RBrace) {
            --nested;
        } else if (t == Tok::LBrace) {
            if (nested <= 0 && angles <= 0) break;
            ++nested;
        } else if (nested <= 0) {
            if (t == Tok::Semi && angles <= 0) break;
            if (t != Tok::Lt || angles <= 0 || !lt_compares(k, td)) angles += count * angle_nesting(t);
        }
    }
    pos_ = k;
}

void Parser::skip_braces() {
    usize e = is(Tok::LBrace) ? closer(pos_) : pos_;
    if (toks_[e].kind == Tok::Eof) fatal(toks_[e].loc(), "unterminated body");
    skip_to(e);
}

void Parser::skip_method_body() {
    bool inits = false;
    for (;;) {
        if (is(Tok::LBrace)) {
            Tok prev = toks_[pos_ - 1].kind;
            if (!(inits && (prev == Tok::Ident || prev == Tok::Gt || prev == Tok::Shr))) break;
            skip_braces();
            continue;
        }
        if (is(Tok::Colon)) inits = true;
        if (is(Tok::Eof)) fatal(peek().loc(), "unterminated member function");
        if (is(Tok::LParen)) {
            skip_parens();
            continue;
        }
        next();
    }
    skip_braces();
    while (is_ident(S_catch)) {
        next();
        skip_parens();
        skip_braces();
    }
}

void Parser::skip_declaration() {
    while (!is(Tok::LBrace) && !is(Tok::Semi) && !is(Tok::Eof)) {
        if (is(Tok::LParen)) skip_parens();
        else next();
    }
    if (is(Tok::LBrace)) skip_method_body();
    else next();
}

Type* Parser::enum_spec(StructDef* owner) {
    usize enum_at = pos_;
    next();
    bool scoped = accept(Tok::KwClass) || accept(Tok::KwStruct);
    bool packed = false;
    while (is_ident(S___ftl_packed)) next(), packed = true;
    Type* qual = nullptr;
    u32 sv_ns = cur_ns_;
    bool member_def = false;
    Type* member_cls = nullptr;
    if (enum_out_of_class_.t) [[unlikely]] {
        qual = enum_out_of_class_.t, member_cls = enum_out_of_class_.cls, owner = member_cls->sd, member_def = true;
        pos_ = enum_out_of_class_.name_at;
        enum_out_of_class_ = {};
    } else if (cxx() && is(Tok::Ident) && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident) {
        usize off = 0;
        int q = qual_chain(0, &off);
        type_lookup_ = true;
        const Entry* e = lookup_q(q, peek(q == -1 ? 0 : off).sym);
        type_lookup_ = false;
        qual = e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
        StructDef* in = nullptr;
        for (off = q == -1 ? 0 : off; qual && qual->is_struct() && peek(off + 1).kind == Tok::ColonColon; off += 2)
            if (member_cls = qual, in = qual->sd, qual = qual->sd->nested_named(peek(off + 2).sym); !qual)
                qual = base_member_type(member_cls, peek(off + 2).sym, 0);
        if (qual && qual->is_enum && peek(off + 1).kind != Tok::ColonColon) {
            pos_ += off;
            if (in) owner = in, member_def = true;
            else if (q >= 0) cur_ns_ = u32(q);
        } else return nullptr;
    }
    SrcLoc name_at = peek().loc();
    u32 name = is(Tok::Ident) ? next().sym : 0;
    Type* underlying = int_type;
    bool fixed = false;
    if (is(Tok::Colon) && (cxx() || is_type_start(1)) && accept(Tok::Colon)) {
        SrcLoc under_at = peek().loc();
        underlying = decl_spec().ty, fixed = true;
        if (!Types::unqual(underlying)->is_integer() && !is_dependent(underlying))
            fatal(under_at, "underlying type '{}' of an enumeration must be an integral type",
                  Types::display(underlying));
    }
    Type* enum_ty = int_type;
    if (!cxx() && fixed) enum_ty = underlying;
    auto retype = [](Type* t, const Type* from, bool is_enum) {
        *t = *from;
        t->ptr_cache = nullptr;
        t->unq = t->quals = nullptr;
        t->is_enum = is_enum;
    };
    auto scope_prefix = [&] { return owner ? String(interner().name(owner->name)) + "::" : ns_prefix(cur_ns_); };
    auto new_enum = [&](String key) {
        Type* t = arena().make<Type>();
        retype(t, underlying, true);
        enum_key_used_.insert(key);
        EnumDef& d = enums_[t];
        d.key = std::move(key), d.ns = owner ? owner->ns : cur_ns_, d.lib = in_runtime(), ++enum_count_;
        for (Type* c : {cur_class_, body_class_})
            if (owner && !d.cls && c && c->is_struct() && c->sd == owner) d.cls = c;
        return t;
    };
    auto c_tag = [&](Type* t) {
        if (auto tag = c_enum_tags_.find(name); !cxx() && t && tag != c_enum_tags_.end() && t != tag->second)
            for (const Entry& e : table_[name])
                if (e.kind == EntryKind::Type && e.p == tag->second) t = static_cast<Type*>(e.p);
        return t;
    };
    Type* c_forward = nullptr;
    if (!cxx() && name && !fixed && !is(Tok::LBrace)) {
        type_lookup_ = true;
        Type* prior = c_tag(typedef_named(name));
        type_lookup_ = false;
        if (prior) {
            enum_ty = prior;
        } else if (!in_runtime()) {
            enum_ty = arena().make<Type>();
            retype(enum_ty, int_type, false);
            enums_[enum_ty].c_fwd = true;
            enums_[enum_ty].c_fwd_packed = packed;
        }
    } else if (!cxx() && name && !fixed && !in_runtime()) {
        if (Type* prior = typedef_named(name); prior && enum_is(prior, &EnumDef::c_fwd) && !table_[name].empty()
            && table_[name].back().depth == depth())
            c_forward = prior, packed |= enum_is(prior, &EnumDef::c_fwd_packed);
    }
    bool same_as_prev = false;
    u32 anon_key = 0;
    if (name && cxx()) {
        type_lookup_ = true;
        Type* prior = qual ? qual : typedef_named(name);
        type_lookup_ = false;
#if FTLC_CUDA
        auto of_name = [&](Type* t) {
            const EnumDef* d = enum_def(t);
            String k = scope_prefix().append(interner().name(name));
            return d && (d->key == k || (d->key.size() > k.size() && d->key.starts_with(k) && d->key[k.size()] == '#'));
        };
        if (const EnumDef* pd = prior ? enum_def(prior) : nullptr; prior && (!pd || pd->key.empty()
                || ((is(Tok::LBrace) || (!qual && (scoped || fixed) && is(Tok::Semi))) && !of_name(prior))))
            prior = nullptr;
        if (!prior && !qual && view_filter_ && is(Tok::LBrace) && !in_runtime() && depth() == 0
            && class_body_depth_ == 0)
            for (const Entry& e : table_[name])
                if (e.kind == EntryKind::Type && !e.rt && !e.depth && e.ns == cur_ns_
                    && of_name(static_cast<Type*>(e.p)))
                    prior = static_cast<Type*>(e.p);
        if (const EnumDef* d = prior ? enum_def(prior) : nullptr;
            d && d->at.second != tu_count_ && is(Tok::LBrace) && enum_scope(prior) && header_unnamed(name_at))
#else
        if (const EnumDef* pd = prior ? enum_def(prior) : nullptr; prior && (!pd || pd->key.empty()))
#endif
            prior = nullptr;
#if !FTLC_CUDA
        else if (prior && (is(Tok::LBrace) || (!qual && (scoped || fixed) && is(Tok::Semi)))) {
            String k0 = scope_prefix().append(interner().name(name));
            const String& ok = pd->key;
            if (!(ok == k0 || (ok.size() > k0.size() && ok.starts_with(k0) && ok[k0.size()] == '#')))
                prior = nullptr;
        }
#endif
        u32 tkey = 0;
        bool in_main = in_tu_main(name_at);
        if (tu_main_lines_ && !owner && depth() == 0 && class_body_depth_ == 0
#if FTLC_CUDA
            && (in_main || (cxx() && !in_runtime() && !tu_prev_enums_.empty())) && !header_unnamed(name_at)) {
#else
            && (in_main || (cxx() && !in_runtime() && !tu_prev_enums_.empty()))) {
#endif
            tkey = interner().intern(ns_prefix(cur_ns_) + String(interner().name(name)));
            auto prev = tu_prev_enums_.find(tkey);
            if (prev != tu_prev_enums_.end() && (!prior || prior == prev->second.t)) {
                bool done = enum_scope(prev->second.t);
                if (!is(Tok::LBrace) || !done) prior = prev->second.t;
#if FTLC_CUDA
                else if (prev->second.pos != SIZE_MAX && tu_first_difference(prev->second.pos, enum_at) == SIZE_MAX
                         && !(cxx() && tu_means_other(prev->second.pos, enum_at, name)))
#else
                else if (prev->second.pos != SIZE_MAX && tu_first_difference(prev->second.pos, enum_at) == SIZE_MAX)
#endif
                    prior = prev->second.t, same_as_prev = true;
                else if (in_main) prior = nullptr;
            }
            if (!in_main) tkey = 0;
        }
        if (!same_as_prev && prior && prior->is_enum && is(Tok::LBrace) && enum_scope(prior) && !owner
            && depth() == 0 && class_body_depth_ == 0)
#if FTLC_CUDA
            if (EnumDef& d = enums_[prior]; d.at.first != SIZE_MAX && d.at.second != tu_count_) {
                const bool same_text = tu_first_difference(d.at.first, enum_at) == SIZE_MAX;
                if (same_text && !(cxx() && tu_means_other(d.at.first, enum_at, name))) same_as_prev = true;
                else if (main_line(name_at.line) != 1) d.scope.clear(), d.defined = false, d.at.first = SIZE_MAX;
            }
#else
            if (const EnumDef* d = enum_def(prior); d->at.first != SIZE_MAX && d->at.second != tu_count_
                && (tu_first_difference(d->at.first, enum_at) == SIZE_MAX || main_line(name_at.line) != 1))
                same_as_prev = true;
#endif
        if (same_as_prev) enum_ty = prior;
        else if (prior && prior->is_enum && (!is(Tok::LBrace) || !enum_scope(prior))) {
            enum_ty = prior;
            if (const EnumDef* pd = enum_def(prior); pd && pd->fixed && (fixed || scoped || is(Tok::LBrace))
                && !in_runtime() && !is_dependent(underlying) && !is_dependent(prior)) {
                const Type* u = Types::unqual(underlying);
                if (u->kind != prior->kind || u->alt != prior->alt || u->chr != prior->chr || u->bitw != prior->bitw) {
                    const Type* was = prior;
                    for (const Type* c : {bool_type, char_type, uchar_type, schar_type, short_type, ushort_type,
                                          int_type, uint_type, long_type, ulong_type, llong_type, ullong_type,
                                          char8_type, char16_type, char32_type, wchar_type})
                        if (c && c->kind == prior->kind && c->alt == prior->alt && c->chr == prior->chr) {
                            was = c;
                            break;
                        }
                    if (fixed || scoped)
                        fatal(name_at, "enumeration '{}' redeclared with a different underlying type ('{}', not '{}')",
                              interner().name(name), Types::display(underlying), Types::display(was));
                    else
                        fatal(name_at, "enumeration '{}' redeclared without its underlying type '{}'",
                              interner().name(name), Types::display(was));
                }
            }
        } else {
            String k = scope_prefix() + String(interner().name(name));
            enum_ty = new_enum(enum_key_used_.contains(k) ? k + "#" + std::to_string(enum_count_) : k);
        }
        if (EnumDef& d = enums_[enum_ty]; (scoped || fixed) && enum_ty->is_enum)
            d.scoped |= scoped, d.user_scoped |= scoped && !in_runtime(), d.fixed = true;
        if (tkey && enum_ty->is_enum) tu_enums_.push_back({tkey, enum_ty, is(Tok::LBrace) ? enum_at : SIZE_MAX});
    } else if (cxx()) {
        if (!owner && depth() == 0 && class_body_depth_ == 0 && is(Tok::LBrace) && peek(1).kind == Tok::Ident) {
            anon_key = interner().intern(ns_prefix(cur_ns_) + "#" + String(interner().name(peek(1).sym)));
            if (auto it = anon_enum_defs_.find(anon_key); it != anon_enum_defs_.end())
                if (const EnumDef* d = enum_def(it->second); d && d->at.first != SIZE_MAX && d->at.second != tu_count_
#if FTLC_CUDA
                    && tu_first_difference(d->at.first, enum_at) == SIZE_MAX
                    && !tu_means_other(d->at.first, enum_at, 0))
#else
                    && tu_first_difference(d->at.first, enum_at) == SIZE_MAX)
#endif
                    enum_ty = it->second, same_as_prev = true;
        }
    }
    if (cxx() && !name && !same_as_prev) {
        enum_ty = new_enum(scope_prefix() + "#" + std::to_string(enum_count_));
        EnumDef& d = enums_[enum_ty];
        d.anon = true, d.scoped = scoped, d.fixed = scoped || fixed;
        if (anon_key) anon_enum_defs_.try_emplace(anon_key, enum_ty);
    }
    if (same_as_prev) {
        skip_class_body();
        if (!scoped)
            for (auto& [sym, v] : enums_[enum_ty].scope) declare(sym, EntryKind::EnumConst, enum_ty, v, name_at);
        if (name && typedef_named(name) != enum_ty) declare(name, EntryKind::Type, enum_ty, 0, name_at);
        return cur_ns_ = sv_ns, enum_ty;
    }
    if (cxx() && name && !qual && is(Tok::LBrace) && enum_ty->is_enum && typedef_named(name) != enum_ty) {
        declare(name, EntryKind::Type, enum_ty, 0, name_at);
        if (owner) owner->add_nested(name, enum_ty);
    }
    bool defined = is(Tok::LBrace);
    if (defined && name && !cxx() && name < table_.size() && !in_runtime())
        for (const Entry& e : table_[name])
            if (e.kind == EntryKind::Type && e.value == 1 && e.depth == depth())
                fatal(name_at, "redefinition of 'enum {}'", interner().name(name));
    if (accept(Tok::LBrace)) {
        i64 v = 0, lo = 0, hi = 0;
        bool any_negative = false, big = false;
        bool vhuge = false, huge_any = false;
        bool wrapped = false;
        Vec<u32> consts;
        const usize first_shadow = member_shadows_.size(), first_tu = tu_local_.size(), first_group = group_local_.size();
        usize owner_from = owner ? owner->enumerators.size() : 0;
        Vec<i64> c_enum_values;
        EnumDef& def = enums_[enum_ty];
        if (cxx() && !owner && depth() == 0 && class_body_depth_ == 0 && enum_ty->is_enum && def.at.first == SIZE_MAX)
            def.at = {enum_at, tu_count_};
        def.defined = true;
        auto& scope = def.scope;
        bool own_scope = (scoped || member_def) && cxx();
        Type* sv_cls = cur_class_;
        if (member_def && member_cls) push_scope(), enter_class_scope(member_cls), cur_class_ = member_cls;
        if (own_scope) push_scope();
        while (is_ident(S___ftl_packed)) next(), packed = true;
        Type* body_ty = int_type;
        while (!accept(Tok::RBrace)) {
            const Token& id = expect(Tok::Ident);
            if (wrapped && fixed && !is(Tok::Assign) && !in_runtime() && !in_pattern_)
                fatal(id.loc(), "overflow in enumeration values");
            bool given = accept(Tok::Assign);
            if (given) {
                Override sv_fn(fn_, fn_);
                usize tmark = temps_.size();
                Override sv_od(temp_fn_on_demand_, !fn_ && cxx());
                Override sv_open(enum_open_, enum_ty);
                Override sv_fixed(enum_fixed_, fixed ? underlying : nullptr);
                Expr* ve = conditional();
                if (ve->ty->is_integer()) body_ty = Types::unqual(ve->ty);
                v = const_int(ve);
                vhuge = v < 0 && ve->ty->is_unsigned() && ve->ty->size == 8;
                if (temps_.size() > tmark) temps_.resize(tmark);
            }
            if (fixed && underlying->is_integer() && !in_runtime() && !in_pattern_
                && (vhuge ? !(underlying->size == 8 && underlying->is_unsigned())
                          : wrap_int(v, underlying) != v || (v < 0 && underlying->is_unsigned()))) {
                String val = vhuge ? std::to_string(u64(v)) : std::to_string(v);
                fatal(id.loc(), "enumerator value {} is outside the range of underlying type '{}'", val,
                      Types::display(underlying));
            }
            i64 lv = vhuge ? INT64_MAX : v;
            huge_any |= vhuge;
            any_negative |= lv < 0;
            lo = consts.empty() ? lv : min(lo, lv);
            hi = consts.empty() ? lv : max(hi, lv);
            big |= lv > 0x7fffffffLL || lv < -0x80000000LL;
            if (!cxx() && !fixed && big) enum_ty = lo < 0 ? long_type : hi <= 0xffffffffLL ? uint_type : ulong_type;
            consts.push_back(id.sym);
            if (!cxx()) c_enum_values.push_back(v);
            if (cxx()) scope.push_back({id.sym, v});
            if (scoped && cxx()) declare(id.sym, EntryKind::EnumConst, underlying, v, id.loc());
            if (!scoped) {
                Type* ety = cxx() && enum_ty->is_enum ? enum_ty : nullptr;
                if (!cxx()) ety = fixed ? underlying : ety;
                if (!cxx() && !fixed && enum_ty != int_type && !enum_ty->is_enum) {
                    auto fits = [&](Type* t) {
                        return vhuge ? t->size == 8 && t->is_unsigned()
                                     : wrap_int(v, t) == v && !(v < 0 && t->is_unsigned());
                    };
                    Type* prev = given ? nullptr : static_cast<Type*>(table_[consts[consts.size() - 2]].back().p);
                    if (!prev) prev = int_type;
                    ety = given ? (fits(int_type) ? int_type : body_ty)
                        : fits(prev) ? prev
                        : prev->is_unsigned() || vhuge ? ulong_type
                                                       : long_type;
                }
                bool in_body = cxx() && ety && !in_runtime();
                declare(id.sym, EntryKind::EnumConst, in_body ? (fixed ? underlying : body_ty) : ety, v, id.loc());
                if (owner)
                    owner->enumerators.push_back({id.sym, v, in_body ? (fixed ? underlying : body_ty) : ety}),
                        mark_member_name(id.sym);
            }
            wrapped = vhuge && v == -1;
            vhuge = (vhuge || v == INT64_MAX) && v != -1;
            v = i64(u64(v) + 1);
            if (body_ty->size < 4 && cxx() && wrap_int(v, body_ty) != v) [[unlikely]]
                body_ty = int_type;
            if (!accept(Tok::Comma)) {
                expect(Tok::RBrace);
                break;
            }
        }
        if (owner && cxx() && !scoped && enum_ty->is_enum && !in_runtime())
            for (usize i = owner_from; i < owner->enumerators.size(); ++i) owner->enumerators[i].ty = enum_ty;
        if (own_scope) pop_scope();
        if (member_def && member_cls) pop_scope(), cur_class_ = sv_cls;
        if (view_filter_ && cxx() && !name && !scoped && !member_def && enum_ty->is_enum && !in_runtime()
            && depth() == 0 && class_body_depth_ == 0)
            tu_view_enums_[enum_ty].push_back({static_cast<u32>(tu_count_), read_of_line(name_at.line)});
        if (cxx() && !scoped && !member_def && enum_ty->is_enum && !in_runtime()) {
            auto own = [&](u32 sym) {
                return sym < table_.size() && !table_[sym].empty() && table_[sym].back().kind == EntryKind::EnumConst;
            };
            bool many = consts.size() > 8;
            if (many) sort(consts);
            for (auto [l, from] : {Pair{&member_shadows_, first_shadow}, Pair{&tu_local_, first_tu}, Pair{&group_local_, first_group}})
                for (usize i = from; i < l->size(); ++i)
                    if (auto& [s, p] = (*l)[i]; (many ? std::ranges::binary_search(consts, s) : contains(consts, s)) && own(s)
                                                && p == table_[s].back().p)
                        p = enum_ty;
            for (u32 sym : consts)
#if FTLC_CUDA
                if (own(sym)) {
                    table_[sym].back().p = enum_ty, forget_lookup(sym);
                    if (view_filter_ && depth() == 0 && class_body_depth_ == 0)
                        note_name(sym, cur_ns_, enum_ty, table_[sym].back().value, name_at);
                }
#else
                if (own(sym)) table_[sym].back().p = enum_ty, forget_lookup(sym);
#endif
        }
        if (!cxx() && !fixed && big) {
            Vec<u32> sorted = consts;
            sort(sorted);
            auto own = [&](u32 sym) {
                return std::ranges::binary_search(sorted, sym) && sym < table_.size() && !table_[sym].empty()
                    && table_[sym].back().kind == EntryKind::EnumConst;
            };
            for (auto* l : {&tu_local_, &group_local_})
                for (auto& [s, p] : *l)
                    if (own(s) && p == table_[s].back().p) p = enum_ty;
            for (u32 sym : consts)
                if (own(sym)) table_[sym].back().p = enum_ty;
            if (owner)
                for (auto& en : owner->enumerators)
                    if (std::ranges::binary_search(sorted, en.sym)) en.ty = enum_ty;
        }
        if (cxx() && !fixed && !scoped && big && enum_ty->is_enum && enum_ty->kind == int_type->kind) {
            Type* wide = lo >= 0 && hi <= 0xffffffffLL ? uint_type : huge_any && lo >= 0 ? ulong_type : long_type;
            retype(enum_ty, wide, true);
        }
        while (is_ident(S___ftl_packed)) next(), packed = true;
        if (!in_runtime() && type_word_after_body()) {
            StringView nm = name ? interner().name(name) : StringView();
            fatal(toks_[pos_ - 1].loc(), "expected ';' after the definition of {}{}{}",
                  name ? "enumeration '" : "the enumeration", nm, name ? "'" : "");
        }
        if (packed && !fixed && enum_ty->is_enum == cxx() && !consts.empty()) {
            Type* small = any_negative
                ? (lo >= -128 && hi <= 127 ? schar_type : lo >= -32768 && hi <= 32767 ? short_type
                   : lo >= -0x80000000LL && hi <= 0x7fffffffLL ? int_type : long_type)
                : (hi <= 0xff ? uchar_type : hi <= 0xffff ? ushort_type : hi <= 0xffffffffLL ? uint_type : ulong_type);
            if (cxx()) {
                retype(enum_ty, small, true);
            } else {
                enum_ty = small;
            }
        }
        if (cxx() && !fixed && !scoped && enum_ty->is_enum && !any_negative
            && (enum_ty->kind == int_type->kind || enum_ty->kind == long_type->kind)) {
            unsigned_enums_.insert(enum_ty);
            for (Type* q = enum_ty; q; q = q->quals) q->enum_uns = true;
        }
        if ((sanitize.checks & SanEnum) && cxx() && !fixed && !scoped && name && enum_ty->is_enum && !consts.empty())
            [[unlikely]] {
            i64 rlo = 0, rhi = 0;
            if (lo >= 0) {
                while (rhi < hi) rhi = rhi * 2 + 1;
            } else {
                int w = 1;
                while (w < 64 && (lo < -(i64{1} << (w - 1)) || hi > (i64{1} << (w - 1)) - 1)) ++w;
                rlo = w < 64 ? -(i64{1} << (w - 1)) : INT64_MIN, rhi = w < 64 ? (i64{1} << (w - 1)) - 1 : INT64_MAX;
            }
            prog_.enum_ranges[enum_ty] = {rlo, rhi, name};
        }
#if FTLC_CUDA
        if (Cuda::on() && !name && enum_at > 0 && toks_[enum_at - 1].kind == Tok::KwTypedef && is(Tok::Ident))
            enums_[enum_ty].typedef_name = scope_prefix().append(interner().name(peek().sym));
#endif
        if (!cxx() && !fixed && enum_ty == int_type && !any_negative) enum_ty = uint_type;
        if (!cxx() && !fixed && !in_runtime() && !consts.empty()) {
            Type* d = c_forward ? c_forward : arena().make<Type>();
            Type *pc = c_forward ? c_forward->ptr_cache : nullptr, *uq = c_forward ? c_forward->unq : nullptr;
            Type* qs = c_forward ? c_forward->quals : nullptr;
            *d = *enum_ty;
            d->ptr_cache = pc;
            d->unq = uq;
            d->quals = qs;
            EnumDef& dd = enums_[d];
            dd.c_fwd = false, dd.c = dd.defined = true;
            for (usize i = 0; i < consts.size(); ++i) dd.scope.push_back({consts[i], c_enum_values[i]});
            if (name) dd.c_name = "enum " + String(interner().name(name));
            else if (enum_at > 0 && toks_[enum_at - 1].kind == Tok::KwTypedef && is(Tok::Ident))
                dd.c_name = String(interner().name(peek().sym));
            enum_ty = d;
        }
    }
    type_lookup_ = true;
    Type* named = name ? c_tag(typedef_named(name)) : nullptr;
    type_lookup_ = false;
    if (c_forward && named == enum_ty) table_[name].back().value = 1;
    if (name && !qual && named != enum_ty) {
        if (!cxx()) c_enum_tags_[name] = enum_ty;
        declare(name, EntryKind::Type, enum_ty, !cxx() && defined, name_at);
        if (owner) owner->add_nested(name, enum_ty);
    }
    cur_ns_ = sv_ns;
    return enum_ty;
}

bool Parser::constant_int(Expr* e, i64* out) {
    e = fold(e);
    if (e->kind == ExprKind::Cast && e->a->kind == ExprKind::Int) return *out = wrap_int(e->a->ival, e->ty), true;
    if (e->kind == ExprKind::Int) return *out = e->ival, true;
    if (const_eval(e, out) || c_address_int(e, out)) return true;
    const Expr* x = e;
    while (x->kind == ExprKind::Cast) x = x->a;
    return !cxx() && x->kind == ExprKind::Call && x->fn && interner().name(x->fn->name).starts_with("__ftl_") && rt_const(e, out);
}

bool Parser::rt_const(Expr* e, i64* out) {
    Override folding(rt_folding_, true), c23(c_constexpr_, true), any(ce_strict_, false);
    ConstVal c = const_value(e);
    return c.kind == ConstVal::Int && (*out = c.i, true);
}

#if FTLC_CUDA
const char* Parser::c_function_headers(StringView function) {
#else
void Parser::c_undeclared_library_function(Func* f, SrcLoc loc) {
#endif
    struct Hdr {
        const char* headers;
        const char* names;
    };
    //@names-reported
    static const Hdr table[] = {
        {"string.h memory.h", " memcpy memmove memset memcmp memchr strlen strcpy strncpy strcat strncat strcmp strncmp"
                              " strchr strrchr strstr strspn strcspn strpbrk strtok strerror strdup strndup strcoll"
                              " strxfrm strnlen "},
        {"stdlib.h malloc.h", " malloc calloc realloc free "},
        {"stdlib.h", " abort exit atexit atoi atol atoll atof strtol strtoll strtoul strtoull"
                     " strtod strtof strtold qsort bsearch abs labs llabs div ldiv rand srand getenv system"
                     " aligned_alloc at_quick_exit quick_exit _Exit "},
        {"stdio.h", " printf fprintf sprintf snprintf vprintf vfprintf vsprintf vsnprintf puts fputs putchar fputc"
                    " putc getchar fgetc getc fgets scanf fscanf sscanf fopen fclose fflush fread fwrite fseek ftell"
                    " rewind feof ferror clearerr perror remove rename tmpfile setvbuf setbuf ungetc "},
        {"math.h tgmath.h", " sqrt sqrtf pow powf exp expf log logf log10 log2 sin sinf cos cosf tan atan atan2 asin"
                            " acos sinh cosh tanh floor floorf ceil ceilf fabs fabsf fmod round roundf trunc hypot"
                            " cbrt fmin fmax lround llround exp2 log1p expm1 frexp ldexp modf "},
        {"ctype.h", " isalpha isdigit isalnum isspace isupper islower isxdigit ispunct isprint isgraph iscntrl"
                    " isblank toupper tolower "},
        {"stdlib.h", " mkstemp mkdtemp mkostemp setenv unsetenv putenv realpath posix_memalign random srandom drand48"
                     " srand48 lrand48 "},
        {"unistd.h sys/unistd.h", " read write close lseek getpid getppid fork execv execvp execve pipe dup dup2 unlink"
                     " access sleep usleep getcwd chdir rmdir isatty sysconf fsync ftruncate getuid geteuid "},
        {"fcntl.h sys/fcntl.h", " open creat fcntl "},
        {"strings.h string.h memory.h", " strcasecmp strncasecmp "},
    };
    //@end
#if FTLC_CUDA
    const String name = String(function) + " ";
    for (const Hdr& h : table)
        for (const char* at = h.names + 1; (at = std::strstr(at, name.c_str())); ++at)
            if (at[-1] == ' ') return h.headers;
    return nullptr;
}

bool Parser::math_function(StringView name) {
    const char* headers = c_function_headers(name.substr(name.rfind(':') + 1));
    return headers && std::strstr(headers, "math.h");
}

bool Parser::std_math_name(StringView name) {
    static constexpr StringView more[] = {
        "abs", "isnan", "isinf", "isfinite", "isnormal", "signbit", "fpclassify", "copysign", "fma", "rint",
        "nearbyint", "remainder", "remquo", "erf", "erfc", "lgamma", "tgamma", "fdim", "logb", "ilogb", "scalbn",
        "scalbln", "nextafter", "nexttoward", "asinh", "acosh", "atanh", "lrint", "llrint"};
    return math_function(name) || std::ranges::contains(more, name.substr(name.rfind(':') + 1));
}

bool Parser::in_c_math(StringView name, const Func* f) {
    static constexpr StringView macros[] = {"isnan", "isinf", "isfinite", "isnormal", "signbit", "fpclassify"};
    name = name.substr(name.rfind(':') + 1);
    const bool of_float = name.ends_with('f') && name != "erf" && name != "modf";
    const TypeKind floating = of_float ? TypeKind::Float : TypeKind::Double;
    return !std::ranges::contains(macros, name) && std::ranges::all_of(f->ty->params, [&](const Type* t) {
        const Type* value = t->kind == TypeKind::Ref ? t->base : t;
        if (is_ld(value) || (t->kind == TypeKind::Double && t->alt))
            return name == "nexttoward" && t == f->ty->params.back();
        return name == "abs" ? !t->is_float() && t->kind != TypeKind::Long : !t->is_float() || t->kind == floating;
    });
}

void Parser::c_undeclared_library_function(Func* f, SrcLoc loc) {
#endif
    if (c_stdc_version < 199901 || implicit_decl_off || !c_lib_checked_.insert(f).second) return;
#if FTLC_CUDA
    const StringView name = interner().name(f->name);
    const char* headers = c_function_headers(name);
    if (!headers || c_lib_prototyped_.contains(f)) return;
    StringView hs(headers);
    for (const String& inc : lx_.includes)
        for (StringView rest = hs; !rest.empty();) {
            usize sp = rest.find(' ');
            if (inc == rest.substr(0, sp)) return;
            rest = sp == StringView::npos ? StringView() : rest.substr(sp + 1);
        }
    c_lib_checked_.erase(f);
    diag_note("include '<{}>' or provide a declaration of '{}'", String(hs.substr(0, hs.find(' '))), name);
    fatal(loc, "implicit declaration of function '{}'", name);
#else
    String name = " " + String(interner().name(f->name)) + " ";
    for (const Hdr& h : table) {
        if (!std::strstr(h.names, name.c_str())) continue;
        if (c_lib_prototyped_.contains(f)) return;
        StringView hs(h.headers);
        for (const String& inc : lx_.includes)
            for (StringView rest = hs; !rest.empty();) {
                usize sp = rest.find(' ');
                if (inc == rest.substr(0, sp)) return;
                rest = sp == StringView::npos ? StringView() : rest.substr(sp + 1);
            }
        c_lib_checked_.erase(f);
        String first(hs.substr(0, hs.find(' ')));
        diag_note("include '<{}>' or provide a declaration of '{}'", first, name.substr(1, name.size() - 2));
        fatal(loc, "implicit declaration of function '{}'", name.substr(1, name.size() - 2));
    }
#endif
}

bool Parser::c_address_int(Expr* e, i64* out) {
    if (cxx() || e->kind == ExprKind::Int) return false;
    ConstVal c = const_value(e, ConstVal::Ice);
    return c.kind == ConstVal::Int && (*out = c.i, true);
}

i64 Parser::const_int(Expr* e) {
    if (cxx() && e->ty->is_struct() && !is_i128(e->ty))
        if (Expr* c = user_conversion(e, long_type)) e = c;
    Override strict(ce_strict_, true);
    if (i64 v; constant_int(e, &v)) return v;
    if (ce_hard_) explain_const_failure();
    fatal(e->loc, "expression is not an integer constant");
}

void Parser::static_assertion() {
    SrcLoc loc = next().loc();
    usize start = pos_;
    i64 v = 1;
    String msg;
    bool non_constant = false, off_end = false;
    SrcLoc cloc = loc;
    CeLast failed{};
    Expr* cond = nullptr;
    usize tmark = temps_.size();
    Func* sv_fn = fn_;
    if (!fn_ && cxx()) fn_ = global_init_func();
    sure_fail_ = false;
    bool sv_ice = exchange(ice_, true);
    Override wide(static_init_, static_init_ || !cxx());
    usize cond_end = 0, extra = 0;
    auto parse_cond = [&] {
        Expr* e = fold(conditional());
        if (cxx() && e->ty->is_class() && !is_i128(e->ty))
            if (Expr* c = user_conversion(e, bool_type, true)) e = fold(c);
        if (!is(Tok::Comma) && !is(Tok::RParen)) return extra = pos_, false;
        cond_end = pos_;
        if (sfinae_fail_ && diag_hard_errors()) return false;
        if (peek().kind == Tok::Comma && peek(1).kind == Tok::StrLit && !lx_.strings[peek(1).str].empty())
            msg = ": " + lx_.strings[peek(1).str];
        cond = e;
        if (constant_int(e, &v)) return true;
        non_constant = ce_hard_, off_end = ce_off_end_;
        failed = ce_last_;
        cloc = e->loc;
        return false;
    };
    bool known = !in_pattern_ && accept(Tok::LParen) && softly(parse_cond, true);
    auto errs = diag_errors();
    if (!known && !in_pattern_ && (sure_fail_ || (cxx() && !in_template_code() && !in_runtime()))) {
        pos_ = start;
        next();
        if (known = parse_cond(); !cond_end) expect(Tok::RParen);
    }
    fn_ = sv_fn, ice_ = sv_ice;
    if (temps_.size() > tmark) temps_.resize(tmark);
    if (extra && !in_runtime()) pos_ = extra, expect(Tok::RParen);
    pos_ = cond_end ? cond_end : start;
    bool closed = false;
    for (int d = cond_end ? 1 : 0; !closed && !is(Tok::Eof); next()) {
        if (is(Tok::LParen) || is(Tok::LBrace) || is(Tok::LBrack)) ++d;
        closed = (is(Tok::RParen) || is(Tok::RBrace) || is(Tok::RBrack)) && --d <= 0;
    }
    if (!closed) expect(Tok::RParen);
    usize text_end = cond_end ? cond_end : pos_ - 1;
    if (in_runtime())
        while (!is(Tok::Semi) && !is(Tok::Eof)) next();
    expect(Tok::Semi);
    if (!lx_.collect_uses.empty()) [[unlikely]]
        collect_in_constant(start, pos_);
    if (non_constant) {
        ce_last_ = failed;
        explain_const_failure();
        fatal(cloc, "non-constant condition for static assertion");
    }
    if (!known && !cxx() && cond && !in_runtime()) fatal(cloc, "expression in static assertion is not constant");
    if (!known && cond && off_end && !in_pattern_) {
        Override back(ce_off_end_, true);
        constexpr_off_end(cloc);
    }
    else if (!known && !in_pattern_ && !in_runtime() && !diag_quiet() && warn_on(Warn::StaticAssertUnchecked)
        && diag_errors() == errs && !diag_line_in_system_header(toks_[start + 1].loc().line))
        unchecked_assertion(start + 1, text_end, failed);
    if (known && v == 0 && msg.empty() && cond_end && cxx() && toks_[cond_end].kind == Tok::Comma && toks_[cond_end + 1].kind != Tok::StrLit) {
        usize end = pos_, mark = temps_.size();
        Func* sv = fn_;
        if (!fn_) fn_ = global_init_func();
        String text;
        bool read = softly([&] {
            auto part = [&](const char* name) {
                pos_ = cond_end + 1;
                Expr* m = conditional();
                Vec<Expr*> none;
                return method_call(m, interner().intern(name), none, loc);
            };
            i64 n = 0;
            if (!constant_int(cast(rvalue(part("size")), long_type), &n) || n < 0 || n > 4096) return false;
            for (i64 k = 0; k < n; ++k) {
                i64 c = 0;
                if (!constant_int(rvalue(index(part("data"), int_lit(k, long_type, loc), loc)), &c)) return false;
                text += char(c);
            }
            return true;
        });
        if (read && !text.empty()) msg = ": " + text;
        pos_ = end, fn_ = sv;
        if (temps_.size() > mark) temps_.resize(mark);
    }
    if (known && v == 0) {
        if (cond_end > start + 1 && !in_runtime() && toks_[start + 1].line == toks_[cond_end - 1].line) {
            loc = toks_[start + 1].loc();
            diag_span_to(loc, toks_[cond_end - 1].loc());
            String values = cond && !diag_quiet() ? failed_comparison(cond) : String();
            diag_label("false{}{}", values.empty() ? "" : ": ", values);
        }
        if (!instantiating_.empty() && !class_inst_depth_)
            diag_note_kind(DiagNote::Instantiation, SrcLoc{}, "in instantiation of '{}'",
                           String(interner().name(instantiating_.back()->name)));
        diag_kind(DiagKind::StaticAssertFailure);
        fatal(loc, "static assertion failed{}", msg);
    }
}

void Parser::unchecked_assertion(usize from, usize to, const CeLast& failed) {
    ce_last_ = failed;
    explain_const_failure();
    SrcLoc at = toks_[from].loc();
    String text = diag_source_text(at, toks_[to - 1].loc());
    if (u32 n = diag_span_len(at, toks_[to - 1].loc())) diag_span(at, n);
    warning(Warn::StaticAssertUnchecked, at, "static assertion not checked: FTLC cannot evaluate '{}'", text);
}

String float_text(f64 d, bool single) {
    char r[64];
    for (int prec = single ? 6 : 15; prec <= (single ? 9 : 17); ++prec) {
        std::snprintf(r, sizeof r, "%.*g", prec, d);
        if (single ? std::strtof(r, nullptr) == f32(d) : std::strtod(r, nullptr) == d) break;
    }
    return std::strpbrk(r, ".en") ? String(r) : String(r) + ".0";
}

String Parser::failed_comparison(Expr* e) {
    while (e->kind == ExprKind::Cast && e->ty->kind == TypeKind::Bool) e = e->a;
    const char* op = e->kind == ExprKind::Eq ? "==" : e->kind == ExprKind::Ne ? "!=" : e->kind == ExprKind::Lt ? "<"
        : e->kind == ExprKind::Le ? "<=" : e->kind == ExprKind::Gt ? ">" : e->kind == ExprKind::Ge ? ">=" : nullptr;
    if (!op) return {};
    auto value = [&](Expr* x, String& out) {
        Expr* bare = x;
        while (bare->kind == ExprKind::Cast && bare->a->ty->is_arith()) bare = bare->a;
        if (bare->ty->is_float()) {
            f64 d;
            if (!const_eval_float(x, &d)) return false;
            out = float_text(d, x->ty->kind == TypeKind::Float);
            return true;
        }
        i64 v;
        if (!x->ty->is_integer() && x->ty->kind != TypeKind::Bool) return false;
        if (x->kind == ExprKind::Int) v = x->ival;
        else if (!const_eval(x, &v)) return false;
        if (bare->ty->kind == TypeKind::Bool) out = v ? "true" : "false";
        else if (bare->ty->is_unsigned() && bare->ty->size == 8) out = std::to_string(u64(v));
        else out = std::to_string(v);
        return true;
    };
    String a, b;
    return value(e->a, a) && value(e->b, b) ? a + " " + op + " " + b : String();
}

bool Parser::knr_definition(usize open) {
    Vec<Token>& t = toks_;
    Vec<u32> names;
    usize i = open + 1;
    for (; t[i].kind == Tok::Ident; i += 2) {
        names.push_back(t[i].sym);
        if (t[i + 1].kind != Tok::Comma) break;
    }
    if (names.empty() || t[i].kind != Tok::Ident || t[i + 1].kind != Tok::RParen) return false;
    if (open > 0 && t[open - 1].kind == Tok::Ident) knr_fns_.insert(t[open - 1].sym);
    ++i;
    auto param = [&](const Token& x) -> int {
        if (x.kind == Tok::Ident)
            for (usize q = 0; q < names.size(); ++q)
                if (names[q] == x.sym) return int(q);
        return -1;
    };
    Vec<Vec<Token>> decls(names.size());
    usize p = i + 1;
    auto ends = [](Tok x) { return x == Tok::Eof || x == Tok::LBrace || x == Tok::RBrace; };
    while (t[p].kind != Tok::LBrace) {
        usize s = p;
        while (!ends(t[s].kind) && t[s].kind != Tok::Semi && t[s].kind != Tok::Star && t[s].kind != Tok::LParen
               && param(t[s]) < 0)
            ++s;
        if (s == p || ends(t[s].kind) || t[s].kind == Tok::Semi) return false;
        for (usize q = s;;) {
            usize first = q;
            int nest = 0, which = -1;
            for (; !ends(t[q].kind) && !(nest == 0 && (t[q].kind == Tok::Comma || t[q].kind == Tok::Semi)); ++q) {
                if (t[q].kind == Tok::LParen || t[q].kind == Tok::LBrack) ++nest;
                if (t[q].kind == Tok::RParen || t[q].kind == Tok::RBrack) --nest;
                if (which < 0) which = param(t[q]);
            }
            if (ends(t[q].kind) || which < 0 || !decls[which].empty()) return false;
            Vec<Token>& d = decls[which];
            d.assign(t.begin() + p, t.begin() + s);
            d.insert(d.end(), t.begin() + first, t.begin() + q);
            bool last = t[q].kind == Tok::Semi;
            ++q;
            if (last) {
                p = q;
                break;
            }
        }
    }
    Vec<Token> out, locals;
    Token x = t[open];
    x.line_start = false;
    const Entry* pe = open > 0 && t[open - 1].kind == Tok::Ident ? lookup(t[open - 1].sym) : nullptr;
    const Type* proto = pe && pe->kind == EntryKind::Func ? static_cast<Func*>(pe->p)->ty : nullptr;
    for (usize q = 0; q < names.size(); ++q) {
        if (q) {
            x.kind = Tok::Comma;
            out.push_back(x);
        }
        Vec<Token>& d = decls[q];
        bool is_float = false;
        for (usize c = 0; c + 1 < d.size(); ++c) is_float |= d[c].kind == Tok::KwFloat;
        if (proto && proto->params.size() == names.size() && proto->params[q] == float_type) is_float = false;
        if (is_float && d.back().kind == Tok::Ident && d.back().sym == names[q]
            && (d.size() < 2 || (d[d.size() - 2].kind != Tok::Star && d[d.size() - 2].kind != Tok::LParen))) {
            u32 wide = interner().intern("__knr_" + String(interner().name(names[q])));
            knr_float_ = true;
            locals.insert(locals.end(), d.begin(), d.end());
            x.kind = Tok::Assign;
            locals.push_back(x);
            x.kind = Tok::Ident;
            x.sym = wide;
            locals.push_back(x);
            x.kind = Tok::Semi;
            locals.push_back(x);
            for (Token& c : d)
                if (c.kind == Tok::KwFloat) c.kind = Tok::KwDouble;
            d.back().sym = wide;
        }
        if (d.empty()) {
            x.kind = Tok::KwInt;
            out.push_back(x);
            x.kind = Tok::Ident;
            x.sym = names[q];
            out.push_back(x);
        }
        out.insert(out.end(), d.begin(), d.end());
    }
    out.push_back(t[i]);
    out.push_back(t[p]);
    out.insert(out.end(), locals.begin(), locals.end());
    for (Token& c : out) c.line_start = false;
    usize room = p - open;
    x.kind = Tok::Semi;
    if (out.size() < room) out.resize(room, x);
    std::copy(out.begin(), out.begin() + room, t.begin() + open + 1);
    usize grow = out.size() - room, cap = t.capacity();
    if (!grow) return true;
    t.insert(t.begin() + p + 1, out.begin() + room, out.end());
    shift_token_tables(p, isize(grow));
    for (auto& [lo, hi] : runtime_ranges_)
        if (lo > p) lo += grow, hi += grow;
    for (Func* f : prog_.funcs)
        if (f->lazy && f->lazy->pos > p) f->lazy->pos += grow;
    rt_memo_len_ = 0;
    if (t.capacity() != cap) fatal(t[open].loc(), "internal: token stream capacity exceeded");
    return true;
}

Type* Parser::type_name() {
    if (Type* t = lone_type_id()) return t;
    named_type_id_ = 0;
    DeclSpec ds = decl_spec();
    usize decl_at = pos_;
    Type* t = declarator(ds.ty, nullptr, nullptr);
    if (u32 at = named_type_id_) [[unlikely]] {
        named_type_id_ = 0;
        if (!cxx()) fatal(toks_[at].loc(), "expected ')' before '{}'", String(interner().name(toks_[at].sym)));
        pos_ = at;
    }
    if (cxx() && ds.align && ds.align != t->align && t->kind != TypeKind::Void && t->kind != TypeKind::Func)
        t = aligned_type(t, ds.align);
    type_name_const_ = !cxx() && toks_[decl_at].kind == Tok::Star ? c_declares_const(decl_at, false) : ds.is_const && t->elem() == ds.ty;
    return cxx() && top_cv_ ? Types::qual(t, top_cv_) : t;
}

Type* Parser::lone_type_id() {
    const Token& t = peek();
    Tok f = peek(1).kind;
    if (!cxx() || t.kind != Tok::Ident || !(f == Tok::Comma || f == Tok::Gt || f == Tok::Shr || f == Tok::RParen)
        || name_class(t.sym) & NameSpec || !(decl_types_lazy_ || in_type_arg_ || (lazy_insts_.empty() && nested_pending_.empty())))
        return nullptr;
    const Entry* e = lookup_here(t.sym);
    Type* b = e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
#if FTLC_CUDA
    if (!b || b->cv || has_vla(b) || (b->is_struct() && b->sd->deprecated)) return nullptr;
#else
    if (!b || b->cv || (b->is_struct() && b->sd->deprecated)) return nullptr;
#endif
    usize at = pos_;
    param_spec_ = false;
    maybe_check_std_prefix();
    if (!(pos_ > 0 && toks_[pos_ - 1].kind == Tok::ColonColon)) check_declared(t.sym, e, t.loc());
    next();
    spec_cv_ = 0, spec_const_ = spec_const_kw_ = false;
    decl_cv_ = 0, param_declarator_ = false, top_cv_ = 0, type_name_const_ = false;
    if (verify_memos()) [[unlikely]] {
        usize end = pos_;
        pos_ = at, peek_lim_ = 0;
        DeclSpec ds = decl_spec();
        Type* g = declarator(ds.ty, nullptr, nullptr);
        if (g != b || pos_ != end || ds.align || ds.is_const || spec_cv_ || spec_const_kw_ || top_cv_ || decl_cv_)
            fatal(toks_[at].loc(), "internal: lone_type_id differs from the type-id's parse");
    }
    return b;
}

Expr* Parser::operator_by_name(int qns, SrcLoc loc) {
    usize at = pos_;
    next();
    usize op_from = pos_;
    u32 op = operator_name();
    usize op_to = pos_;
    const Entry* fe = qns == -2 && !interner().name(op).starts_with("operator\"\"") ? nullptr : lookup_q(qns, op);
    if (fe && (fe->kind == EntryKind::Func || fe->kind == EntryKind::Template)) {
        pos_ = op_to - 1;
        Token t = toks_[pos_];
        t.kind = Tok::Ident;
        rename_here(t, op);
        return nullptr;
    }
    StringView n = interner().name(op).substr(8);
    if (!is(Tok::LParen) || n == "()" || n == "[]") return rewound(at);
    usize open = pos_, close = closer(pos_), from = open + 1;
    if (toks_[close].kind == Tok::Eof) fatal(loc, "unterminated operator call");
    Vec<Pair<usize, usize>> args;
    for (usize k = from; k < close; k = top_next(k))
        if (toks_[k].kind == Tok::Comma) args.push_back({from, k}), from = k + 1;
    if (close > from || !args.empty()) args.push_back({from, close});
    if (args.empty() || args.size() > 2) return rewound(at);
    if (qns == qual_none) {
        Vec<Expr*> a;
        Vec<Func*> cands;
        if (softly([&] { return (a = parse_args()), true; })) adl_cands(op, a, nullptr, nullptr, cands);
        pos_ = open;
        if (any_of(cands, [](const Func* f) { return !f->cls && f->constexpr_kind; })) {
            a = parse_args();
            if (Expr* c = adl_call(op, a, nullptr, loc)) return c;
            pos_ = open;
        }
    }
    Vec<Token> tk{toks_[open]};
    auto add = [&](usize a, usize b, bool paren) {
        if (paren) tk.push_back(toks_[open]);
        for (usize k = a; k < b; ++k) tk.push_back(toks_[k]);
        if (paren) tk.push_back(toks_[close]);
    };
    bool postfix_op = args.size() == 2 && (n == "++" || n == "--");
    if (args.size() == 1 || postfix_op) {
        if (!postfix_op) add(op_from, op_to, false);
        add(args[0].first, args[0].second, true);
        if (postfix_op) add(op_from, op_to, false);
    } else {
        add(args[0].first, args[0].second, true);
        add(op_from, op_to, false);
        add(args[1].first, args[1].second, true);
    }
    tk.push_back(toks_[close]);
    pos_ = close + 1;
    u32 sv_ns = cur_ns_;
    if (qns == qual_std) cur_ns_ = 0;
    Expr* r = parse_synthetic(tk, false);
    cur_ns_ = sv_ns;
    return r;
}

u32 Parser::operator_name() {
    Tok k = peek().kind;
    String n = "operator";
    if (k == Tok::LParen) {
        next();
        expect(Tok::RParen);
        n += "()";
    } else if (k == Tok::LBrack) {
        next();
        expect(Tok::RBrack);
        n += "[]";
    } else if (k == Tok::Le && peek(1).kind == Tok::Gt) {
        next();
        next();
        n += "<=>";
    } else if (k == Tok::Arrow && peek(1).kind == Tok::Star) {
        next();
        next();
        n += "->*";
    } else if (k >= Tok::LParen && k <= Tok::Ellipsis) {
        next();
        n += token_name(k);
        if (k == Tok::Comma) comma_op_ = true;
        if (k == Tok::Amp && is(Tok::LParen)) {
            usize j = 1;
            for (int d = 0; peek(j).kind != Tok::Eof && (d > 0 || peek(j).kind != Tok::RParen); ++j) {
                Tok t = peek(j).kind;
                if (t == Tok::Comma && d == 0) break;
                d += (opens(t) || t == Tok::Lt) - (closes(t) || t == Tok::Gt);
            }
            bool member = cur_class_ || (pos_ >= 3 && toks_[pos_ - 3].kind == Tok::ColonColon);
            if (peek(j).kind == Tok::RParen && (j == 1) == member) amp_op_ = true;
        }
    } else if (k == Tok::StrLit && peek(1).kind == Tok::Ident) {
        next();
        StringView id = interner().name(next().sym);
        if (id.starts_with("operator\"\"")) return interner().intern(id);
        n += "\"\"";
        n += id;
    } else if (k == Tok::StrLit && peek(1).kind == Tok::KwIf) {
        next();
        next();
        n += "\"\"if";
    } else if (is_ident(S_new) || is_ident(S_delete)) {
        n += " ";
        n += interner().name(next().sym);
        if (accept(Tok::LBrack)) {
            expect(Tok::RBrack);
            n += "[]";
        }
        if (!in_runtime()) alloc_ops_ = true;
    } else {
        fatal(peek().loc(), "expected an operator after 'operator'");
    }
    return interner().intern(n);
}

bool Parser::later_arg_is_value(usize k) const {
    if (!cxx()) return false;
    int d = 0;
    bool dflt = false;
    bool any_dflt = false;
    int lt = 0;
    for (usize j = k;; ++j) {
        Tok t = peek(j).kind;
        if (t == Tok::LBrace && lt == 0) return d == 0 && !any_dflt;
        if (t == Tok::Eof || t == Tok::Semi) return false;
        if (t == Tok::Assign && d == 0) dflt = any_dflt = true;
        if (d == 0 && !dflt && (t == Tok::Lt || t == Tok::Gt || t == Tok::Shr)) lt = max(0, lt + angle_nesting(t));
        if (t == Tok::LParen || t == Tok::LBrack) ++d;
        else if ((t == Tok::RParen || t == Tok::RBrack) && d-- == 0) return false;
        else if (t == Tok::Comma && d == 0 && lt == 0) {
            dflt = false;
            Tok n = peek(j + 1).kind, after = peek(j + 2).kind;
            if (n != Tok::Ellipsis && n != Tok::LBrack && !is_type_start(j + 1)) {
                if (n == Tok::LParen || peek(j + 1).sym == S_new) return true;
                if (n == Tok::Ident) {
                    if (named_cast(peek(j + 1).sym)) return true;
                    const Entry* e = lookup(peek(j + 1).sym);
                    if (e && (e->kind == EntryKind::Func
                              || (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class
                                  && !static_cast<TemplateDef*>(e->p)->is_alias)))
                        return true;
                }
                bool angle = false;
                for (usize i = j + 1, e = 0;; ++i) {
                    Tok a = peek(i).kind;
                    if (a == Tok::Eof || a == Tok::Semi || a == Tok::LBrace) break;
                    if (a == Tok::LParen || a == Tok::LBrack) ++e;
                    else if (a == Tok::RParen || a == Tok::RBrack) {
                        if (e-- == 0) break;
                    } else if (e == 0 && a == Tok::Comma) break;
                    else if (e == 0 && (a == Tok::Gt || a == Tok::Shr)) angle = true;
                }
                if (!angle) return true;
            }
            if (after != Tok::Comma && after != Tok::RParen) continue;
            if (n == Tok::IntLit || n == Tok::FloatLit || n == Tok::CharLit || n == Tok::StrLit) return true;
            if (n == Tok::Ident) {
                const Entry* e = lookup(peek(j + 1).sym);
                if (e && (e->kind == EntryKind::Var || e->kind == EntryKind::EnumConst)) return true;
            }
        }
    }
}

bool Parser::later_arg_is_cast(usize k) {
    int d = 0;
    for (usize j = k;; ++j) {
        Tok t = peek(j).kind;
        if (t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace) return false;
        if (t == Tok::LParen || t == Tok::LBrack) ++d;
        else if ((t == Tok::RParen || t == Tok::RBrack) && d-- == 0) return false;
        else if (t == Tok::Assign && d == 0) return false;
        else if (t == Tok::Comma && d == 0 && is_type_start(j + 1) && starts_with_functional_cast(j + 1)) {
            usize p = j + 1;
            while (peek(p).kind == Tok::Ident || peek(p).kind == Tok::ColonColon) ++p;
            Tok after = peek(p + 3).kind;
            if (!(p > j + 1 && peek(p).kind == Tok::LParen && peek(p + 1).kind == Tok::Ident
                  && peek(p + 2).kind == Tok::RParen
                  && (after == Tok::Comma || after == Tok::RParen || after == Tok::Assign)))
                return true;
        }
    }
}

bool Parser::an_arg_is_member_value(usize k) {
    if (!cxx()) return false;
    auto member_value = [&](usize i) {
#if FTLC_CUDA
        if (peek(i).kind != Tok::Ident && peek(i).kind != Tok::ColonColon) return false;
#else
        if (peek(i).kind != Tok::Ident) return false;
#endif
        if (is_ident(S_decltype, i) && peek(i + 1).kind == Tok::LParen) {
            if (peek(paren_close(i + 1) + 1).kind != Tok::ColonColon) return false;
        } else {
#if FTLC_CUDA
            usize last = i + (peek(i).kind == Tok::ColonColon);
            while (peek(last).kind == Tok::Ident && peek(last + 1).kind == Tok::ColonColon) last += 2;
            if (peek(last).kind != Tok::Ident || peek(last + 1).kind != Tok::Lt) return false;
            const Entry* e = last == i ? lookup(peek(i).sym) : nullptr;
#else
            if (peek(i + 1).kind != Tok::Lt) return false;
            const Entry* e = lookup(peek(i).sym);
#endif
#if FTLC_CUDA
            if (last == i && (!e || !(e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p)->is_class
                                                                      : e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_class())))
#else
            if (!e || !(e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p)->is_class
                                                        : e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_class()))
#endif
                return false;
        }
        usize at = pos_;
        pos_ += i;
        bool member = false;
        softly([&] {
            decl_spec();
            member = is(Tok::ColonColon) && peek(1).kind == Tok::Ident;
            return true;
        });
        pos_ = at;
        return member;
    };
    for (usize j = k;; ++j) {
        if (member_value(j)) return true;
        for (int d = 0, lt = 0;; ++j) {
            Tok t = peek(j).kind;
            if (t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace) return false;
            if (t == Tok::LParen || t == Tok::LBrack) ++d;
            else if ((t == Tok::RParen || t == Tok::RBrack) && d-- == 0) return false;
            else if (d == 0 && (t == Tok::Lt || t == Tok::Gt || t == Tok::Shr)) lt = max(0, lt + angle_nesting(t));
            else if (d == 0 && lt == 0 && t == Tok::Comma) break;
        }
    }
}

bool Parser::base_names_type(Type* cls, u32 name) {
    if (cls->sd->bases.empty() && !cls->sd->lib_base) return false;
    if (base_member_type(cls, name, 0)) return true;
    Type* lb = lib_base_type(cls);
    return lb && lib_member_type(lb, name);
}

bool Parser::list_is_parameter_decls(usize k) {
    if (!cxx()) return false;
    usize j = k;
    auto ptr_ops = [&] {
        while (peek(j).kind == Tok::Star || peek(j).kind == Tok::Amp || peek(j).kind == Tok::AmpAmp
               || peek(j).kind == Tok::KwConst || peek(j).kind == Tok::KwVolatile)
            ++j;
    };
    for (;;) {
        if (!is_type_start(j)) return false;
        bool named = false;
        Type* cls = nullptr;
        bool known = true;
        for (;;) {
            Tok t = peek(j).kind;
            if (t == Tok::ColonColon) {
                ++j;
                continue;
            }
            if (t == Tok::Ident) {
                if (named) break;
                u32 sym = peek(j).sym;
                if (peek(j + 1).kind == Tok::ColonColon) {
                    Type* nt = nullptr;
                    if (cls && cls->has_own_nested()) {
                        nt = cls->sd->nested_named(sym);
                    } else if (known) {
                        const Entry* e = lookup(sym);
                        if (e && e->kind == EntryKind::Type) nt = static_cast<Type*>(e->p);
                    }
                    if (nt && (nt->is_enum || (nt->is_struct() && nt->sd->tmpl))) return false;
                    if (nt && !nt->is_class()) return false;
                    if (!nt && !known) return false;
                    known = nt != nullptr;
                    cls = nt;
                } else if (cls) {
                    auto is_sym = [&](const PlainPair<u32, Type*>& n) { return n.first == sym; };
                    if (none_of(cls->sd->nested, is_sym)
                        && !base_names_type(cls, sym))
                        return false;
                }
                ++j;
                if (peek(j).kind == Tok::Lt) {
                    int d = 0;
                    do {
                        Tok a = peek(j).kind;
                        if (a == Tok::Lt) ++d;
                        else if (a == Tok::Gt) --d;
                        else if (a == Tok::Shr) d -= 2;
                        else if (a == Tok::Semi || a == Tok::Eof || a == Tok::LBrace) return false;
                        ++j;
                    } while (d > 0);
                }
                if (peek(j).kind == Tok::ColonColon) {
                    if (peek(j - 1).kind == Tok::Gt || peek(j - 1).kind == Tok::Shr) return false;
                    continue;
                }
                named = true;
                continue;
            }
            if (t == Tok::KwConst || t == Tok::KwVolatile || t == Tok::KwTypename) {
                ++j;
                continue;
            }
            if (t >= Tok::KwInt && t <= Tok::KwFloat && t != Tok::KwBool2) {
                ++j;
                named = true;
                continue;
            }
            break;
        }
        auto suffixes = [&](bool fn) {
            for (;;) {
                if (peek(j).kind == Tok::LBrack) {
                    int d = 0;
                    do {
                        Tok a = peek(j).kind;
                        if (a == Tok::LBrack) ++d;
                        else if (a == Tok::RBrack) --d;
                        else if (a == Tok::Semi || a == Tok::Eof || a == Tok::LBrace) return false;
                        else if (!fn && a == Tok::Ident)
                            if (const Entry* e = lookup(peek(j).sym); !e || e->kind == EntryKind::Var) return false;
                        ++j;
                    } while (d > 0);
                } else if (fn && peek(j).kind == Tok::LParen && peek(j + 1).kind == Tok::RParen) {
                    j += 2;
                } else {
                    return true;
                }
            }
        };
        auto paren_declarator = [&](auto& self) -> bool {
            ++j;
            ptr_ops();
            if (StringView n = peek(j).kind == Tok::Ident ? interner().name(peek(j).sym) : StringView();
                !n.empty() && pp_header_name(n) && n != "INFINITY" && !n.starts_with("HUGE_VAL") && !lookup(peek(j).sym))
                return false;
            if (peek(j).kind == Tok::Ident) ++j;
            else if (peek(j).kind == Tok::LParen && peek(j + 1).kind != Tok::RParen && !self(self)) return false;
            if (!suffixes(false) || peek(j).kind != Tok::RParen) return false;
            ++j;
            return true;
        };
        ptr_ops();
        if (peek(j).kind == Tok::Ident) {
            ++j;
        } else if (peek(j).kind == Tok::LParen && !paren_declarator(paren_declarator)) {
            return false;
        }
        if (!suffixes(true)) return false;
        if (peek(j).kind == Tok::Comma) {
            ++j;
            continue;
        }
        if (peek(j).kind != Tok::RParen) return false;
        Tok after = peek(j + 1).kind;
        return after == Tok::Semi || after == Tok::Comma;
    }
}

bool Parser::starts_with_functional_cast(usize k) {
    if (!cxx()) return false;
    usize j = k;
    while (peek(j).kind == Tok::KwConst || peek(j).kind == Tok::KwTypename) ++j;
    if (vector_size_marker(j)) return false;
    {
        usize b = j;
        while (peek(b).kind == Tok::KwUnsigned || peek(b).kind == Tok::KwSigned || peek(b).kind == Tok::KwLong
               || peek(b).kind == Tok::KwShort || peek(b).kind == Tok::KwInt || peek(b).kind == Tok::KwChar
               || peek(b).kind == Tok::KwDouble || peek(b).kind == Tok::KwFloat || peek(b).kind == Tok::KwBool)
            ++b;
        if (b == j && is_ident(S_decltype, j) && peek(j + 1).kind == Tok::LParen)
            b = paren_close(j + 1) + 1;
        if (b > j && peek(b).kind == Tok::LParen) {
            while (peek(b + 1).kind == Tok::LParen && peek(paren_close(b + 1) + 1).kind == Tok::RParen) ++b;
            Tok t1 = peek(b + 1).kind, t2 = peek(b + 2).kind;
#if FTLC_CUDA
            auto operates = [&](usize at) {
                Tok a = peek(at).kind;
                return (a >= Tok::Dot && a <= Tok::Question) || (a >= Tok::Plus && a <= Tok::Caret)
                    || (a >= Tok::Lt && a <= Tok::Shr);
            };
            if (operates(closer(pos_ + b) - pos_ + 1)) return true;
            if (t1 >= Tok::KwInt && t1 <= Tok::KwFloat && starts_with_functional_cast(b + 1)) return true;
#endif
            if (t1 == Tok::LParen) {
                Tok after = peek(paren_close(b + 1) + 1).kind;
                return after != Tok::LParen && after != Tok::LBrack;
            }
            if (t1 == Tok::Ident && t2 == Tok::LParen) {
                Tok arg = peek(b + 3).kind;
                return peek(paren_close(b + 2) + 1).kind != Tok::RParen
#if FTLC_CUDA
                    || (arg != Tok::RParen && arg != Tok::Ellipsis
                        && (!is_type_start(b + 3) || starts_with_functional_cast(b + 3)));
#else
                    || (arg != Tok::RParen && arg != Tok::Ellipsis && !is_type_start(b + 3));
#endif
            }
            if (t1 == Tok::Ident || (t1 == Tok::ColonColon && t2 == Tok::Ident)) {
                usize m = b + 1 + (t1 == Tok::ColonColon);
                m = past_name_qualifiers(m);
                if (peek(m - 1).kind == Tok::ColonColon && peek(m).kind == Tok::Star) return false;
#if FTLC_CUDA
#endif
                if (t1 == Tok::ColonColon) return true;
#if FTLC_CUDA
                if (t2 == Tok::RParen) return false;
#else
                if (t2 == Tok::RParen) {
                    Tok a = peek(b + 3).kind;
                    return (a >= Tok::Dot && a <= Tok::Question) || (a >= Tok::Plus && a <= Tok::Caret)
                        || (a >= Tok::Lt && a <= Tok::Shr);
                }
#endif
                if (t2 == Tok::LBrack) {
                    usize e = m + 1;
                    while (peek(e).kind == Tok::LBrack) e = closer(pos_ + e) + 1 - pos_;
#if FTLC_CUDA
                    return operates(e);
#else
                    Tok a = peek(e).kind;
                    return a == Tok::Dot || a == Tok::Arrow || (a >= Tok::Plus && a <= Tok::Caret);
#endif
                }
#if FTLC_CUDA
                return true;
#else
                return t2 != Tok::LBrack;
#endif
            }
            if (t1 == Tok::Star && (t2 == Tok::Ident || t2 == Tok::ColonColon)) {
                usize m = b + 2 + (t2 == Tok::ColonColon);
                while (peek(m).kind == Tok::Ident && peek(m + 1).kind == Tok::ColonColon) m += 2;
                Tok a = peek(m + 1).kind;
                return peek(m).kind == Tok::Ident && a != Tok::RParen && a != Tok::LParen && a != Tok::LBrack;
            }
            return t1 == Tok::IntLit || t1 == Tok::FloatLit || t1 == Tok::CharLit || t1 == Tok::StrLit
                || t1 == Tok::ColonColon || t1 == Tok::Minus || t1 == Tok::Bang || t1 == Tok::Tilde;
        }
    }
    usize name_start = j;
    usize qe;
    int q = qual_chain(j, &qe);
    if (q != -1 && qe > j) j = qe;
    if (peek(j).kind == Tok::ColonColon) ++j;
    usize first = j;
    Type* cls = nullptr;
    bool known = true;
    if (q != -1 && peek(j).kind == Tok::Ident && peek(j + 1).kind != Tok::ColonColon) {
        const Entry* e = lookup_q(q, peek(j).sym);
        if (e && (e->kind == EntryKind::Var || e->kind == EntryKind::EnumConst)) return true;
    }
    while (peek(j).kind == Tok::Ident && peek(j + 1).kind == Tok::ColonColon) {
        Type* next = nullptr;
        if (cls && cls->has_own_nested()) {
            if (cls->is_struct() && cls->sd->lazy && !in_pattern_ && !is_dependent(cls)) complete_lazy(cls);
            next = cls->sd->nested_named(peek(j).sym);
        } else if (known) {
            const Entry* e = q != -1 && !cls ? lookup_q(q, peek(j).sym) : lookup(peek(j).sym);
            if (e && e->kind == EntryKind::Type) next = static_cast<Type*>(e->p);
        }
        known = next != nullptr;
        cls = next;
        j += 2;
    }
    if (peek(j).kind != Tok::Ident) return false;
    if (j == first) {
        StringView n = interner().name(peek(j).sym);
        if (n == "decltype" || n == "typeof" || n == "__typeof__" || n == "__typeof")
            return peek(j + 1).kind == Tok::LParen && peek(paren_close(j + 1) + 1).kind == Tok::LBrace;
    }
    if (cls && cls->is_enum) return true;
    if (cls && cls->has_own_nested() && !cls->sd->tmpl) {
        auto is_sym = [&](const auto& n) { return n.first == peek(j).sym; };
        if (none_of(cls->sd->nested, is_sym)
            && none_of(cls->sd->nested_templates, is_sym)
            && !base_names_type(cls, peek(j).sym))
            return true;
    } else if (cls && cls->has_own_nested() && !in_pattern_ && !is_dependent(cls)) {
        complete_lazy(cls);
        u32 m = peek(j).sym;
        auto is_sym = [&](const auto& n) { return n.first == m; };
        if (cls->sd->complete && !cls->sd->nested_named(m) && !base_names_type(cls, m)
            && none_of(cls->sd->nested_templates, is_sym))
            return true;
    }
    ++j;
    switch (peek(j).kind) {
        case Tok::Pipe:    case Tok::Plus:  case Tok::Minus: case Tok::Slash:
        case Tok::Percent: case Tok::Caret: case Tok::Dot:   case Tok::Arrow: return true;
        default: break;
    }
    if (peek(j).kind == Tok::Lt) {
        int d = 0;
        do {
            d += angle_nesting(peek(j).kind);
            if (peek(j).kind == Tok::Semi || peek(j).kind == Tok::Eof)
                return false;
            ++j;
        } while (d > 0);
        auto declarator = [&] {
            Tok after = peek(j + 3).kind == Tok::Star || peek(j + 3).kind == Tok::Amp ? peek(paren_close(j + 2) + 1).kind : Tok::Eof;
            return after == Tok::LParen || after == Tok::LBrack;
        };
        if (peek(j).kind == Tok::ColonColon && peek(j + 1).kind == Tok::Ident && peek(j + 2).kind == Tok::LParen && !declarator()) {
            int kind = member_names_type(pos_ + name_start, pos_ + j, peek(j + 1).sym);
            if (kind == 0) return true;
            if (kind < 0) {
                StringView m = interner().name(peek(j + 1).sym);
                if (m != "type" && !m.ends_with("_type")) return true;
            }
        }
    }
    if (peek(j).kind == Tok::LBrace) return true;
    if (peek(j).kind == Tok::LParen
        && (peek(j + 1).kind == Tok::Star || peek(j + 1).kind == Tok::Amp || peek(j + 1).kind == Tok::AmpAmp)) {
        Tok a = peek(j + 2).kind, b = peek(j + 3).kind;
        if (a == Tok::Ident) return b != Tok::RParen;
        return a != Tok::RParen && a != Tok::KwConst && a != Tok::Star && a != Tok::Amp && a != Tok::Ident;
    }
    if (peek(j).kind == Tok::LParen) {
        usize m = j + 1 + (peek(j + 1).kind == Tok::ColonColon);
        m = past_name_qualifiers(m);
        if (peek(m - 1).kind == Tok::ColonColon && peek(m).kind == Tok::Star) return false;
    }
    if (peek(j).kind == Tok::LParen && peek(j + 1).kind == Tok::RParen
        && (peek(j + 2).kind == Tok::Dot || peek(j + 2).kind == Tok::Arrow))
        return true;
    if (cxx() && peek(j).kind == Tok::LParen && peek(j + 1).kind == Tok::Ident && peek(j + 2).kind == Tok::RParen
        && peek(j + 3).kind == Tok::LBrack && !lookup(peek(j + 1).sym))
        return false;
    return peek(j).kind == Tok::LParen && peek(j + 1).kind != Tok::RParen
        && !paren_array_declarator(j);
}

int Parser::member_names_type(usize from, usize colon, u32 m) {
    if (in_pattern_ || toks_[colon].kind != Tok::ColonColon) return -1;
    Type* cls = nullptr;
    usize sv = pos_;
    bool ok = softly([&] {
        pos_ = from;
        cls = type_name_before(colon);
        return pos_ == colon;
    }, true);
    pos_ = sv;
    if (!ok || !cls || !cls->is_class() || is_dependent(cls)) return -1;
    complete_lazy(cls);
    if (!cls->sd || !cls->sd->complete) return -1;
    if (cls->sd->nested_named(m) || base_names_type(cls, m)) return 1;
    for (auto& [n, t] : cls->sd->nested_templates)
        if (n == m) return 1;
    return 0;
}

Type* Parser::array_suffix_slow(Type* base) {
    if (cxx() && qual_class_ && qual_class_->is_struct() && qual_class_->sd && is(Tok::LBrack)) {
        Type* q = exchange(qual_class_, nullptr);
        Override sv_cls(cur_class_, q);
        push_scope();
        enter_class_scope(q);
        Type* r = array_suffix(base);
        pop_scope();
        qual_class_ = q;
        return r;
    }
    Vec<i64> dims;
    Vec<Expr*> vdims;
    bool in_fn = fn_;
    ScopeConstTemps st(*this);
    u8 sv_dcv = decl_cv_;
    while (accept(Tok::LBrack)) {
        while (accept(Tok::KwStatic) || accept(Tok::KwConst) || accept(Tok::KwVolatile)) {}
        if (!cxx() && is(Tok::Star) && peek(1).kind == Tok::RBrack) next();
        Type* vp = in_pattern_ && is(Tok::Ident) && peek(1).kind == Tok::RBrack ? value_pack(peek().sym) : nullptr;
        if (vp && vp->ntv && vp->count >= 0) next();
        if (accept(Tok::RBrack)) {
            dims.push_back(vp ? value_param(usize(vp->count)) : -1);
            vdims.push_back(nullptr);
            continue;
        }
        bool sv_ice = exchange(ice_, true);
        ice_ub_ = false;
        usize size_at = pos_;
        Expr* d = conditional();
        if (!cxx() && !is(Tok::RBrack)) pos_ = size_at, d = assignment();
#if FTLC_CUDA
        const bool open = in_pattern_ && names_value_param(d);
#endif
        d = fold(d);
        if (d->kind == ExprKind::Cast && d->a->kind == ExprKind::Int) d = cast(d->a, d->ty);
        if (d->kind != ExprKind::Int
            && !cxx()) {
            i64 iv;
            if (ConstVal c = const_value(d, ConstVal::Ice); c.kind == ConstVal::Int) d = int_lit(c.i, d->ty, d->loc);
            else if (c_constexpr_ && const_eval(d, &iv)) d = int_lit(iv, d->ty, d->loc);
        }
        i64 cn = 0;
        bool cxx_vla = cxx() && in_fn && !in_pattern_ && d->kind != ExprKind::Int && d->ty->is_integer()
            && !constant_int(d, &cn);
        if ((d->kind == ExprKind::Int || cxx()) && !cxx_vla) {
            i64 n = 0;
            if (in_pattern_) {
#if FTLC_CUDA
                if (open || !constant_int(d, &n))
                    n = !in_fn && is(Tok::RBrack) && peek(1).kind != Tok::Semi ? nondeduced_bound : 1;
#else
                if (!constant_int(d, &n)) n = 1;
#endif
            } else if (cxx() && in_fn && d->kind != ExprKind::Int && d->ty->is_integer()) {
                n = cn;
            } else if (!cxx() || d->kind == ExprKind::Int || !constant_int(d, &n)) {
                bool sv = exchange(ce_wrap_, true);
                bool folded = cxx() && d->kind != ExprKind::Int && const_eval(d, &n);
                ce_wrap_ = sv;
                if (!folded) n = const_int(d);
            }
            dims.push_back(n);
            if (sfinae_ && n <= 0 && !in_pattern_ && !is_value_param(n) && cxx())
                sfinae_fail_ = true;
            else if (n < 0 && n > value_param_base && !in_pattern_)
                fatal(d->loc, "size of array is negative");
            vdims.push_back(nullptr);
        } else {
            dims.push_back(0);
            vdims.push_back(rvalue(d));
        }
        ice_ = sv_ice;
        if (ice_ub_ && !cxx() && !fn_) fatal(d->loc, "expression is not an integer constant");
        expect(Tok::RBrack);
    }
    for (usize i = dims.size(); i-- > 0;) {
#if FTLC_CUDA
        if (dims[i] != -1 || !waits_for_argument(base)) complete_lazy(base);
#else
        complete_lazy(base);
#endif
        base = declared_array(base, dims[i]);
        if (vdims[i]) base->set_vla(vdims[i]);
    }
    decl_cv_ = sv_dcv;
    return base;
}

Type* Parser::memptr_qualified_class() {
    if (is_ident(S_decltype) && peek(1).kind == Tok::LParen) {
        usize at = pos_, colon = closer(pos_ + 1) + 1;
        if (toks_[colon].kind != Tok::ColonColon || toks_[colon + 1].kind != Tok::Star) return nullptr;
        Type* t = nullptr;
        if (!softly([&] { return (t = decl_spec().ty) && pos_ == colon && t->is_struct(); })) return rewound(at);
        pos_ = colon - 1;
        return t;
    }
    usize k = is(Tok::ColonColon) ? 1 : 0;
    bool plain = !k;
    for (int comps = 0;; ++comps) {
        if (peek(k).kind != Tok::Ident) return nullptr;
        ++k;
        if (peek(k).kind == Tok::Lt) {
            plain = false;
            if (usize e = angle_end(pos_ + k)) k = e - pos_;
            else return nullptr;
        }
        if (peek(k).kind != Tok::ColonColon) return nullptr;
        ++k;
        if (peek(k).kind == Tok::Star) {
            if (plain && comps == 0) return nullptr;
            break;
        }
    }
    usize at = pos_, colon = pos_ + k - 1;
    Type* t = nullptr;
    if (!softly([&] {
            t = decl_spec().ty;
            return pos_ == colon && t
                && (t->is_struct() || t->kind == TypeKind::TParam || t->kind == TypeKind::Dep);
        })) return rewound(at);
    pos_ = colon - 1;
    return t;
}

Type* Parser::paren_declarator(Type* base, Type* refd, u32* name, Vec<Var*>* params, bool direct_init) {
    paren_ptr_cv_ = 0;
    struct MemberScope {
        Parser* p = nullptr;
        Type* cls = nullptr;
        ~MemberScope() {
            if (p) p->pop_scope(), p->cur_class_ = cls;
        }
    } member_scope;
    auto qualified_id = [&](u32 inner) {
        Type* qcls = nullptr;
        for (int qns = -1; cxx() && inner && is(Tok::ColonColon) && peek(1).kind == Tok::Ident;) {
            Type* cls = qual_class_ && qual_class_->is_struct() ? qual_class_->sd->nested_named(inner) : nullptr;
            const Entry* qe = cls ? nullptr : lookup_q(qns, inner);
            if (qe && qe->kind == EntryKind::Namespace) qns = decl_ns_ = int(qe->value);
            else {
                if (!cls && qe && qe->kind == EntryKind::Type) cls = static_cast<Type*>(qe->p);
                if (!cls || !cls->is_class()) break;
                qual_class_ = qcls = cls;
            }
            next();
            inner = next().sym;
        }
        if (qcls && !member_scope.p) {
            member_scope.p = this, member_scope.cls = exchange(cur_class_, qcls);
            push_scope();
            enter_class_scope(qcls);
        }
        return inner;
    };
    Type* mp_cls = nullptr;
    if (cxx() && is(Tok::LParen) && (peek(1).kind == Tok::Ident || peek(1).kind == Tok::ColonColon)
        && !(peek(2).kind == Tok::ColonColon && peek(3).kind == Tok::Star)) {
        usize at = pos_;
        next();
        if ((mp_cls = memptr_qualified_class())) pos_ += 3;
        else pos_ = at;
    }
    if (mp_cls) {
    } else if (cxx() && is(Tok::LParen) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::ColonColon
        && peek(3).kind == Tok::Star) {
        const Entry* ce = class_entry(peek(1).sym);
        if (ce && ce->kind == EntryKind::Type
            && (static_cast<Type*>(ce->p)->is_struct() || static_cast<Type*>(ce->p)->kind == TypeKind::TParam)) {
            mp_cls = static_cast<Type*>(ce->p);
            pos_ += 4;
        }
    } else if (cxx() && is(Tok::LParen) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::Lt) {
        const Entry* te = lookup(peek(1).sym);
        usize k = angle_end(pos_ + 2);
        if (te && te->kind == EntryKind::Template && k && toks_[k].kind == Tok::ColonColon && toks_[k + 1].kind == Tok::Star) {
            TemplateDef* td = static_cast<TemplateDef*>(te->p);
            pos_ += 2;
            mp_cls = instantiate_class(td, template_args(td, parse_template_arg_list(td)));
            expect(Tok::ColonColon);
            expect(Tok::Star);
        }
    }
    {
        if (Type* cls = mp_cls) {
            u8 cq = 0;
            while (is(Tok::KwConst) || is(Tok::KwVolatile)) cq |= next().kind == Tok::KwConst ? Type::cv_const : Type::cv_volatile;
            bool cq_ptr = cq & Type::cv_const;
            int as_ref = accept(Tok::Amp) ? 1 : accept(Tok::AmpAmp) ? 2 : 0;
            if (accept(Tok::Ellipsis)) saw_ellipsis_ = pack_types_;
            usize q = 0;
            while (peek(q).kind == Tok::Ident && peek(q + 1).kind == Tok::ColonColon) q += 2;
            usize nested = is(Tok::Star) || (q && peek(q).kind == Tok::Star) ? pos_ : 0;
            u32 inner = nested ? 0 : qualified_id(declarator_id(name));
            usize dims_at = 0;
            usize fn_at = 0;
            if (nested) {
                for (int d = 0; toks_[pos_].kind != Tok::LParen || d-- > 0;)
                    d += toks_[pos_--].kind == Tok::RParen;
                skip_parens();
            } else if (is(Tok::LBrack) || is(Tok::LParen)) {
                (is(Tok::LBrack) ? dims_at : fn_at) = pos_;
                for (int d = 0; !(d == 0 && is(Tok::RParen)) && !is(Tok::Eof); next())
                    d += is(Tok::LBrack) || is(Tok::LParen) ? 1 : is(Tok::RBrack) || is(Tok::RParen) ? -1 : 0;
            }
            if (!nested) expect(Tok::RParen);
            last_const_qual_ = false;
            last_ref_qual_ = 0;
            bool pack = saw_ellipsis_;
            Type* fty = declarator(refd, nullptr, nullptr);
            saw_ellipsis_ = pack;
            bool const_fn = last_const_qual_;
            u8 mref = last_ref_qual_;
            while (accept(Tok::KwConst) || is_ident(S_noexcept))
                if (is_ident(S_noexcept)) next(), void();
                else const_fn = true;
            if (name) *name = inner;
            Type* mt = member_ptr_type(cls, fty, const_fn);
            if (mt->kind == TypeKind::Ptr) mt->mref = mref;
            if (nested) {
                Override after(pos_, nested);
                mt = declarator(cq_ptr ? Types::qual(mt, Type::cv_const) : mt, name, params);
                expect(Tok::RParen);
                return mt;
            }
            if (dims_at || fn_at) {
                Override resume(pos_, dims_at ? dims_at : fn_at);
                mt = dims_at ? array_suffix(mt) : declarator(mt, inner ? nullptr : name, params);
            }
            if (as_ref) {
                mt = ref(cq_ptr ? Types::qual(mt, Type::cv_const) : mt);
                mt->rref = as_ref == 2;
            }
            if (!as_ref) paren_ptr_cv_ = cq;
            return mt;
        }
    }
    if (is(Tok::LParen) && (peek(1).kind == Tok::Amp || peek(1).kind == Tok::AmpAmp) && cxx()
        && ((peek(2).kind == Tok::Ident && (peek(3).kind == Tok::LParen || peek(2).sym == S_operator)) || qualified_declarator_at(2, false)
            || (peek(2).kind == Tok::LParen && (peek(paren_close(0) + 1).kind == Tok::LBrack
                    || (peek(paren_close(0) + 1).kind == Tok::LParen && (peek(3).kind == Tok::RParen || is_type_start(3))))))) {
        usize open = pos_;
        skip_parens();
        Type* outer = is(Tok::LParen) ? declarator(refd, nullptr, nullptr) : array_suffix(base);
        Override after(pos_, open + 1);
        Type* t = declarator(outer, name, params, direct_init);
        expect(Tok::RParen);
        return t;
    }
    usize o = peek(2).kind == Tok::Ellipsis ? 3 : 2, c = peek(o).kind == Tok::RParen ? o + 1 : o + 2;
    if (is(Tok::LParen) && cxx()
        && (peek(1).kind == Tok::Amp
            || (peek(1).kind == Tok::AmpAmp && (peek(o).kind == Tok::RParen || (peek(o).kind == Tok::Ident && peek(o + 1).kind == Tok::RParen))
                && (peek(c).kind == Tok::LBrack || peek(c).kind == Tok::LParen)))) {
        bool rr = peek(1).kind == Tok::AmpAmp;
        next();
        next();
        if (accept(Tok::Ellipsis)) saw_ellipsis_ = pack_types_;
        u32 inner = declarator_id(name);
        expect(Tok::RParen);
        Vec<Var*> ps;
        bool pack = saw_ellipsis_;
        Type* r = ref(is(Tok::LParen) ? declarator(refd, nullptr, &ps, direct_init) : array_suffix(base));
        saw_ellipsis_ = pack;
        if (name) *name = inner;
        r->rref = rr;
        return r;
    }
    auto const_before = [&, spec = spec_const_](usize k) {
        bool pc = spec;
        for (bool c = false; k > 0; --k) {
            Tok q = toks_[k - 1].kind;
            if (q == Tok::Star) pc = c;
            if (q != Tok::KwConst && q != Tok::KwVolatile) break;
            c |= q == Tok::KwConst;
        }
        return pc;
    };
    if (is(Tok::LParen) && (peek(1).kind == Tok::Star || nested_declarator())) {
        usize k = 2;
        while (peek(k).kind == Tok::KwConst || peek(k).kind == Tok::KwVolatile) ++k;
        if (peek(1).kind != Tok::Star || peek(k).kind == Tok::LParen || peek(k).kind == Tok::Star
            || ((peek(k).kind == Tok::Amp || peek(k).kind == Tok::AmpAmp) && cxx())
            || (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::LParen)
            || qualified_declarator_at(k)
            || ((peek(k).kind == Tok::LBrack || (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::LBrack))
                && peek(paren_close(0) + 1).kind == Tok::LBrack)) {
            if (peek(1).kind == Tok::Star && peek(k).kind == Tok::Ident && qualified_declarator_at(k)) {
                Type* sv_qual = qual_class_;
                auto sv_ns = decl_ns_;
                {
                    Override at(pos_, pos_ + k);
                    u32 slot = 0;
                    qualified_id(declarator_id(&slot));
                }
                qual_class_ = sv_qual, decl_ns_ = sv_ns;
            }
            usize open = pos_;
            skip_parens();
            Type* outer = refd;
            bool suffix = is(Tok::LParen);
            if (suffix) {
                Override c_params(c_fnptr_params_, !cxx());
                outer = declarator(outer, nullptr, nullptr);
            }
            outer = array_suffix(outer);
            Override pointee(spec_const_, cxx() ? spec_const_ : !suffix && const_before(open));
            Override after(pos_, open + 1);
            Type* t = declarator(outer, name, params, direct_init && !suffix);
            paren_ptr_cv_ = top_cv_;
            expect(Tok::RParen);
            return t;
        }
    }
    if (is(Tok::LParen) && peek(1).kind == Tok::Star) {
        usize open_at = pos_;
        next();
        next();
        bool vol = false, atom = false;
        u8 cptr = 0;
        while (is(Tok::KwConst) || is(Tok::KwVolatile) || (!cxx() && is_ident(S__Atomic) && peek(1).kind != Tok::LParen))
            if (!cxx() && !is(Tok::KwConst) && !is(Tok::KwVolatile)) next(), atom = true;
            else if (!cxx()) vol |= next().kind == Tok::KwVolatile;
            else if (accept(Tok::KwVolatile)) cptr |= Type::cv_volatile, note_volatile();
            else next(), cptr |= Type::cv_const;
        if (cxx() && accept(Tok::Ellipsis)) saw_ellipsis_ = pack_types_;
        u32 inner = qualified_id(declarator_id(name));
        Vec<i64> dims;
        while (accept(Tok::LBrack)) {
            if (accept(Tok::RBrack)) {
                dims.push_back(-1);
                continue;
            }
            dims.push_back(const_int(conditional()));
            expect(Tok::RBrack);
        }
        expect(Tok::RParen);
        Type* qbase = cxx() && spec_cv_ ? Types::qual(base, spec_cv_) : base;
        if (is(Tok::LBrack) && dims.empty()) {
            Type* at = array_suffix(qbase);
            if (name) *name = inner;
            paren_ptr_cv_ = cptr;
            if (cxx()) return ptr(at);
            Type* pt = const_before(open_at) ? const_ptr(at) : ptr(at);
            return atom ? qualified_type(pt, true) : pt;
        }
        if (!is(Tok::LParen)) {
            Type* t = ptr(qbase);
            if (vol || atom) t = qualified_type(t, atom);
            for (usize i = dims.size(); i-- > 0;) t = declared_array(t, dims[i]);
            if (name) *name = inner;
            paren_ptr_cv_ = cptr;
            return t;
        }
        bool pack = saw_ellipsis_;
        bool sv_fp = exchange(c_fnptr_params_, !cxx());
        Type* fty = declarator(refd, nullptr, nullptr);
        c_fnptr_params_ = sv_fp;
        saw_ellipsis_ = pack;
        Type* t = ptr(fty);
        if (vol || atom) t = qualified_type(t, atom);
        for (usize i = dims.size(); i-- > 0;) complete_lazy(t), t = declared_array(t, dims[i]);
        if (name) *name = inner;
        paren_ptr_cv_ = cptr;
        return t;
    }
    return nullptr;
}

Type* Parser::conversion_type_id(DeclSpec* out) {
    DeclSpec ds = decl_spec();
    if (out) *out = ds;
    Type* t = ds.ty;
    if (!cxx()) return t;
    usize at = pos_;
    u8 tcv = spec_cv_;
    t = ptr_operators(t, &tcv);
    if (pos_ != at) spec_cv_ = tcv;
    conv_cv_ = is(Tok::Amp) || is(Tok::AmpAmp) ? 0 : spec_cv_;
    return t;
}

bool Parser::auto_trailing_return(usize k) const {
    for (; toks_[k].kind != Tok::Eof && !closes(toks_[k].kind); k = top_next(k))
        if (toks_[k].kind == Tok::Comma || toks_[k].kind == Tok::Assign) return false;
        else if (toks_[k].kind == Tok::Arrow) return toks_[k + 1].kind != Tok::KwAuto;
    return false;
}

Type* Parser::ptr_operators(Type* t, u8* cv) {
    for (;;) {
        Type* cls = nullptr;
        if (is(Tok::Ident) && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Star) {
            const Entry* e = lookup(peek().sym);
            Type* c = e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
            cls = c && (c->is_struct() || c->kind == TypeKind::TParam) ? c : nullptr;
        } else if (is(Tok::ColonColon) || (is(Tok::Ident) && (peek(1).kind == Tok::ColonColon || peek(1).kind == Tok::Lt))) {
            cls = memptr_qualified_class();
        }
        if (cls) pos_ += 2;
        else if (!is(Tok::Star)) return t;
        next();
        Type* q = *cv ? Types::qual(t, *cv) : t;
        t = cls ? member_ptr_type(cls, q) : ptr(q);
        *cv = 0;
        while (is(Tok::KwConst) || is(Tok::KwVolatile))
            *cv |= next().kind == Tok::KwConst ? Type::cv_const : Type::cv_volatile;
    }
}

bool Parser::noexcept_operand(Vec<Var*>* params, ListRef<u32> packs, bool& ne) {
    bool evaluated = false;
    softly([&] {
        next();
        no_gt_ = false;
        push_scope();
        if (params)
            for (Var* p : *params)
                if (p->name) declare(p->name, EntryKind::Var, p, 0, {});
        declare_packs(packs);
        Var* saved_this = this_var_;
        if (!this_var_ && cur_class_ && cur_class_->is_struct() && class_body_depth_ == 0)
            declare_this(cur_class_, (last_const_qual_ ? Type::cv_const : 0) | (last_vol_qual_ ? Type::cv_volatile : 0));
        i64 v = 0;
        Expr* e = conditional();
        if (e->ty->is_class()) e = condition(e);
        if (is(Tok::RParen) && (const_eval(e, &v) || (e->kind == ExprKind::Int && ((v = e->ival), true))))
            ne = v != 0, evaluated = true;
        this_var_ = saved_this;
        pop_scope();
        return true;
    });
    return evaluated;
}

bool Parser::nx_names_later_member(const LateNx& l, StructDef* sd, const UnorderedMap<u32, usize>* last) {
    auto later = [](const auto& v, u32 from, u32 s, auto proj) {
        return contains(v.begin() + min<usize>(from, v.size()), v.end(), s, proj);
    };
    for (usize k = l.at + 1, e = closer(l.at); k < e; ++k) {
        if (toks_[k].kind != Tok::Ident) continue;
        u32 s = toks_[k].sym;
        auto it = last ? last->find(s) : UnorderedMap<u32, usize>::const_iterator{};
        if ((last && it != last->end() && it->second >= l.methods_at)
            || (last && any_of(sd->member_templates, [&](const TemplateDef* t) { return t->name == s; }))
            || later(sd->fields, l.data_at[0], s, &Field::name)
            || later(sd->nested, l.data_at[1], s, &PlainPair<u32, Type*>::first)
            || later(sd->statics, l.data_at[2], s, &PlainPair<u32, Var*>::first)
            || later(sd->enumerators, l.data_at[3], s, &StructDef::Enumerator::sym))
            return true;
    }
    return false;
}

u8 Parser::nx_names_member(usize at) {
    if (defining_.empty()) return 0;
    StructDef* sd = defining_.back();
    u8 r = 0;
    for (usize k = at + 1, e = closer(at); k < e; ++k) {
        if (toks_[k].kind != Tok::Ident) continue;
        u32 s = toks_[k].sym;
        Tok p = toks_[k - 1].kind;
        if (p == Tok::Dot || p == Tok::Arrow
            || (p == Tok::ColonColon && toks_[k - 2].kind == Tok::Ident && toks_[k - 2].sym == sd->name)
            || any_of(sd->methods, [&](const Func* m) { return m->method == s && !m->is_ctor; })
            || any_of(sd->member_templates, [&](const TemplateDef* t) { return t->name == s; }))
            return 1;
        if (r == 0 && s < table_.size())
            for (const Entry& o : table_[s])
                if (!o.rt && o.depth == 0
                    && (o.kind == EntryKind::Var || o.kind == EntryKind::Type || o.kind == EntryKind::EnumConst))
                    r = 2;
    }
    return r;
}

bool Parser::nx_operand_at(Vec<Var*>* params, ListRef<u32> packs, bool& ne) {
    bool sv_c = last_const_qual_, sv_v = last_vol_qual_;
    u8 sv_r = last_ref_qual_, sv_cv = last_ret_cv_;
    Override sv_req(last_requires_, last_requires_);
    Override sv_con(last_contracts_, last_contracts_);
    Override sv_fn(fn_, fn_);
    if (!fn_) {
        fn_ = arena().make<Func>();
        fn_->ty = Types::func(void_type, {}, false);
    }
    bool evaluated = noexcept_operand(params, packs, ne);
    last_const_qual_ = sv_c, last_vol_qual_ = sv_v, last_ref_qual_ = sv_r, last_ret_cv_ = sv_cv;
    return evaluated;
}

void Parser::declare_this(Type* cls, u8 cv) {
    this_var_ = arena().make<Var>();
    this_var_->name = S_this;
    this_var_->ty = ptr(cv ? Types::qual(cls, cv) : cls);
    if (cv & Type::cv_const) this_var_->cv = Var::pointee_const;
    declare(S_this, EntryKind::Var, this_var_, 0, {});
}

Type* Parser::declarator(Type* base, u32* name, Vec<Var*>* params, bool direct_init) {
    if (stack_low()) stack_overflow(nesting_loc());
    if (base->kind == TypeKind::Func) last_noexcept_ = last_noexcept_strict_ = last_noexcept_spec_ = base->nx;
    auto volatile_object = [this] {
        decl_cv_ |= Var::obj_vol;
        if (fn_ && fn_ != trailing_fn_ && !param_declarator_) fn_->vol_locals = true;
        else if (!in_runtime()) prog_.has_volatile = true;
        else prog_.rt_vol_global = true;
    };
    if (Tok k = peek().kind; !name && (k == Tok::Comma || k == Tok::Gt || k == Tok::RParen || k == Tok::Shr || k == Tok::Semi)) {
        decl_cv_ = cxx() && spec_const_kw_ ? Var::obj_const : 0;
        if (cxx() && (spec_cv_ & Type::cv_volatile)) volatile_object();
        if (cxx() && base->kind == TypeKind::Ref) decl_cv_ &= u8(~(Var::obj_const | Var::obj_vol));
        param_declarator_ = false;
        top_cv_ = cxx() ? spec_cv_ : 0;
        return base;
    }
    if (name && cxx() && is(Tok::Ident) && peek().sym >= S_known_end && !(spec_cv_ & Type::cv_volatile) && !verify_memos())
        if (Tok k1 = peek(1).kind; k1 == Tok::Comma || k1 == Tok::RParen || k1 == Tok::Assign || k1 == Tok::Semi || k1 == Tok::LBrace) {
            *name = next().sym;
            decl_cv_ = spec_const_kw_ && base->kind != TypeKind::Ref ? Var::obj_const : 0;
            param_declarator_ = false, top_cv_ = spec_cv_;
            return base;
        }
    bool c_pointee_const = !cxx() && spec_const_;
    bool spec_has_const_kw = cxx() && spec_const_kw_;
    int stars = 0;
    u8 pending_cv = cxx() ? spec_cv_ : 0;
    Type* base0 = base;
    while (accept(Tok::Star)) {
        if (base->kind == TypeKind::Ref && cxx() && !in_runtime()) [[unlikely]]
            fatal(toks_[pos_ - 1].loc(), "forming pointer to reference type '{}'", Types::display(base));
        base = c_pointee_const ? const_ptr(base) : ptr(pending_cv ? Types::qual(base, pending_cv) : base);
        c_pointee_const = false;
        pending_cv = 0;
        ++stars;
        for (;;) {
            if (is(Tok::KwConst) || is(Tok::KwVolatile)) {
                bool c = next().kind == Tok::KwConst;
                c_pointee_const |= c;
                if (cxx()) pending_cv |= c ? Type::cv_const : Type::cv_volatile;
                if (!c && cxx()) note_volatile();
                if (!c && !cxx()) base = qualified_type(base, false);
            } else if (!cxx() && is_ident(S__Atomic) && peek(1).kind != Tok::LParen) {
                next();
                base = qualified_type(base, true);
            } else {
                break;
            }
        }
        c_pointee_const = c_pointee_const && !cxx();
    }
    u8 cv = !spec_has_const_kw ? 0 : stars == 0 ? Var::obj_const : stars == 1 ? Var::pointee_const : 0;
    bool const_ptr_obj = cxx() && stars > 0 && (pending_cv & Type::cv_const);
    decl_cv_ = cv;
    bool is_ref = false, is_r_ref = false;
    if (accept(Tok::Amp)) is_ref = true;
    else if (accept(Tok::AmpAmp)) is_ref = is_r_ref = true;
    if ((stars || is_ref) && cxx() && fn_ && !cur_class_ && is_ctad_placeholder(Types::unqual(base0)) && !in_runtime() && !in_pattern_) [[unlikely]]
        fatal(toks_[pos_ - 1].loc(), "a class template placeholder declares no {}", stars ? "pointer" : "reference");
    if (is_ref && sfinae_ && base->kind == TypeKind::Void && !base->tmpl && !base->copy_in && stars == 0
        && (toks_[pos_ - 2].kind == Tok::Ident || toks_[pos_ - 2].kind == Tok::Gt)
        && !in_runtime())
        sfinae_fail_ = true;
    if ((stars || is_ref) && base0->kind == TypeKind::Func && (base0->fn_const || base0->fn_vol || base0->mref)) {
        if (sfinae_) sfinae_fail_ = true;
        else if (cxx() && !in_runtime())
            fatal(peek().loc(), "cannot form a {} to qualified function type '{}'", stars ? "pointer" : "reference",
                  Types::display(base0));
    }
    if (const_ptr_obj && !is_ref) decl_cv_ |= Var::obj_const;
    if (cxx() && !is_ref && ((stars ? pending_cv : spec_cv_) & Type::cv_volatile))
        volatile_object(), cv |= Var::obj_vol;
    if (cxx() && stars == 0 && base->kind == TypeKind::Ref) decl_cv_ &= u8(~(Var::obj_const | Var::obj_vol));
    u8 referent_cv = 0;
    if (is_ref && pending_cv) {
        if (is(Tok::LParen) || base->kind == TypeKind::Array) base = Types::qual(base, pending_cv);
        else if (base->kind != TypeKind::Func) referent_cv = pending_cv;
        pending_cv = 0;
    }
    while (is(Tok::KwConst)) {
        if (is_ref && cxx() && !in_runtime() && !in_pattern_)
            fatal(peek().loc(), "'const' qualifiers cannot be applied to '{}'", Types::display(ref(base)));
        next();
    }
    if (pack_types_ && is(Tok::Ellipsis) && find_pack(is_ref ? ref(base) : base)) {
        next();
        saw_ellipsis_ = true;
    }
    if (name) *name = 0;
    bool ends = !name && !params && !is_ref
        && (is(Tok::Comma) || is(Tok::Gt) || is(Tok::Shr) || is(Tok::RParen) || is(Tok::Semi) || is(Tok::Ellipsis)
            || is(Tok::LBrace));
    if (ends && !(verify_memos() && (is(Tok::Ellipsis) || is(Tok::LBrace))))
        return param_declarator_ = false, top_cv_ = pending_cv, base;
    if (Tok k1 = peek(1).kind; name && is(Tok::Ident)
        && (k1 == Tok::Comma || k1 == Tok::RParen || k1 == Tok::Assign || k1 == Tok::Semi || k1 == Tok::LBrace)) {
        u32 s = peek().sym;
        if (s != S_operator && !(cxx() && (s == S_requires || s == S_consteval || s == S_constinit || s == S_decltype))
            && !verify_memos()) {
            next();
            *name = s;
            param_declarator_ = false, top_cv_ = pending_cv;
            if (!is_ref) return base;
            if (base->kind == TypeKind::Ref && cxx()) return collapse_ref(base, is_r_ref);
            Type* r = ref_cv(base, referent_cv);
            r->rref = is_r_ref;
            return r;
        }
    }
    usize ends_at = pos_;
    Type* ends_base = base;
    Type* qcls = nullptr;
    if (cxx()) {
        if (is(Tok::ColonColon)
            || (is(Tok::Ident) && (peek(1).kind == Tok::ColonColon || peek(1).kind == Tok::Lt || is_ident(S_decltype))))
            qcls = memptr_qualified_class();
        else if (is(Tok::Ident) && verify_memos() && memptr_qualified_class()) [[unlikely]]
            fatal(peek().loc(), "internal: memptr_qualified_class's pre-check");
    }
    if (qcls || (cxx() && is(Tok::Ident) && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Star)) {
        const Entry* ce = qcls ? nullptr : class_entry(peek().sym);
        if (qcls || (ce && ce->kind == EntryKind::Type
            && (static_cast<Type*>(ce->p)->is_struct() || static_cast<Type*>(ce->p)->kind == TypeKind::TParam))) {
            Type* cls = qcls ? qcls : static_cast<Type*>(ce->p);
            usize k = 3;
            u8 after = 0;
            for (; peek(k).kind == Tok::KwConst || peek(k).kind == Tok::KwVolatile; ++k)
                after |= peek(k).kind == Tok::KwConst ? Type::cv_const : Type::cv_volatile;
            Vec<u8> stars;
            while (peek(k).kind == Tok::Star) {
                u8 cv = 0;
                for (++k; peek(k).kind == Tok::KwConst || peek(k).kind == Tok::KwVolatile; ++k)
                    cv |= peek(k).kind == Tok::KwConst ? Type::cv_const : Type::cv_volatile;
                stars.push_back(exchange(after, cv));
            }
            if (pending_cv) {
                base = Types::qual(base, pending_cv), decl_cv_ &= u8(~(Var::obj_const | Var::obj_vol));
                memptr_cv_taken_ = true;
            }
            auto qualified_var = [&] {
                usize n = k;
                while (peek(n).kind == Tok::Ident && peek(n + 1).kind == Tok::ColonColon && peek(n + 2).kind == Tok::Ident) n += 2;
                return n > k && peek(n + 1).kind != Tok::LParen;
            };
            if (Tok nk = peek(k).kind; nk == Tok::Star || nk == Tok::LParen
                || (nk == Tok::Ident && peek(k + 1).kind == Tok::ColonColon && peek(k + 2).kind == Tok::Star)
                || qualified_var()) {
                Type* mp = member_ptr_type(cls, base);
                pos_ += k;
                return declarator(after ? Types::qual(mp, after) : mp, name, params, direct_init);
            }
            if (after & Type::cv_const) decl_cv_ |= Var::obj_const;
            if (after & Type::cv_volatile) decl_cv_ |= Var::obj_vol;
            pending_cv = after;
            int mref = peek(k).kind == Tok::Amp ? 1 : peek(k).kind == Tok::AmpAmp ? 2 : 0;
            if (mref) ++k;
            usize n = k;
            while (peek(n).kind == Tok::Ident && peek(n + 1).kind == Tok::ColonColon && peek(n + 2).kind == Tok::Ident) n += 2;
            bool fn_decl = name && peek(n).kind == Tok::Ident && peek(n + 1).kind == Tok::LParen
                && (is_type_start(n + 2) || peek(n + 2).kind == Tok::RParen) && !starts_with_functional_cast(n + 2);
            pos_ += k;
            if (fn_decl) {
                base = member_ptr_type(cls, base);
                if (mref) base = ref(Types::qual(base, pending_cv)), base->rref = mref == 2;
            } else {
                u32 inner = declarator_id(name);
                if (name) *name = inner;
                Type* t = member_ptr_type(cls, base);
                for (u8 cv : stars) t = ptr(Types::qual(t, cv));
                if (mref) {
                    Type* r = ref(Types::qual(t, pending_cv));
                    r->rref = mref == 2;
                    return top_cv_ = 0, r;
                }
                Vec<i64> dims;
                while (accept(Tok::LBrack)) {
                    dims.push_back(is(Tok::RBrack) ? -1 : const_int(conditional()));
                    expect(Tok::RBrack);
                }
                for (usize i = dims.size(); i-- > 0;) t = declared_array(t, dims[i]);
                top_cv_ = pending_cv;
                return t;
            }
        }
    }
    bool paren_fn = cxx() && name && is(Tok::LParen) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::RParen
        && (peek(3).kind == Tok::LParen || peek(3).kind == Tok::LBrack || peek(3).kind == Tok::Assign
            || peek(3).kind == Tok::RParen || peek(3).kind == Tok::Semi || peek(3).kind == Tok::Comma
            || peek(3).kind == Tok::LBrace
            || param_declarator_)
        && (!is_type_start(1)
            || (!param_declarator_
                && (peek(3).kind == Tok::LParen
                    || (depth() == 0 && !class_body_depth_
                        && (peek(3).kind == Tok::LBrack || peek(3).kind == Tok::Semi || peek(3).kind == Tok::RParen)))));
    if (cxx() && name && !paren_fn && is(Tok::LParen)
        && (peek(1).kind == Tok::ColonColon || peek(2).kind == Tok::ColonColon || is_ident(S_operator, 1))) {
        usize k = peek(1).kind == Tok::ColonColon ? 2 : 1;
        while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) k += 2;
        if (is_ident(S_operator, k)) {
            k += peek(k + 1).kind == Tok::LParen && peek(k + 2).kind == Tok::RParen ? 3 : 1;
            while (peek(k).kind != Tok::RParen && peek(k).kind != Tok::LParen && peek(k).kind != Tok::Semi
                   && peek(k).kind != Tok::Eof)
                ++k;
        } else if (peek(k).kind == Tok::Ident) {
            ++k;
        }
        paren_fn = peek(k).kind == Tok::RParen && peek(k + 1).kind == Tok::LParen;
    }
    u8 sv_spec_cv = spec_cv_;
    if (stars) spec_cv_ = pending_cv;
    Type* pd = is(Tok::LParen) && !paren_fn
        ? paren_declarator(base, !is_ref ? base : collapse_ref(base, is_r_ref), name, params, direct_init) : nullptr;
    spec_cv_ = sv_spec_cv;
    if (Type* t = pd) {
        Type* pt = t->elem();
        if (pt->kind == TypeKind::Ptr) decl_cv_ = spec_has_const_kw && unqual(pt->base) == unqual(base) ? Var::pointee_const : 0;
        u8 paren_cv = exchange(paren_ptr_cv_, 0) & (pt->kind == TypeKind::Ptr ? 0xff : 0);
        if (paren_cv & Type::cv_const) decl_cv_ |= Var::obj_const;
        if (paren_cv & Type::cv_volatile) volatile_object();
        if (pending_cv && t->kind == TypeKind::Ref && t->base->kind == TypeKind::Array) {
            bool rr = t->rref;
            t = ref(Types::qual(t->base, pending_cv));
            t->rref = rr;
        }
        return top_cv_ = paren_cv, t;
    }
    bool paren_name = paren_fn
        || (!cxx() && name && is(Tok::LParen) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::RParen
            && (!is_type_start(1) || !param_declarator_));
    if (paren_name) next();
    auto non_scope = [&](const Token& t) {
        const Entry* e = t.kind == Tok::Ident ? lookup(t.sym) : nullptr;
        Type* ty = e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p) : nullptr;
        return t.kind == Tok::Ident ? ty && !ty->is_class() && !ty->is_enum && !is_dependent(ty) : t.kind != Tok::Gt;
    };
    bool global_q = cxx() && is(Tok::ColonColon) && peek(1).kind == Tok::Ident
        && (paren_name || (name && non_scope(toks_[pos_ - 1])));
    if (global_q) next(), decl_ns_ = 0;
    bool tmpl_qual = false;
    auto name_after_scope = [&] {
        if (!accept(Tok::Tilde)) return expect(Tok::Ident).sym;
        if (name)
            fatal(toks_[pos_ - 1].loc(), "return type specification for destructor invalid");
        expect(Tok::Ident);
        return u32{S_dtor};
    };
    if (cxx() && is(Tok::Ident) && peek(1).kind == Tok::Lt
        && (!qual_class_ || skip_decl_t_args_)) {
        const Entry* te = lookup(peek().sym);
        if (te && te->kind == EntryKind::Template && !static_cast<TemplateDef*>(te->p)->is_var
            && (static_cast<TemplateDef*>(te->p)->is_class || static_cast<TemplateDef*>(te->p)->is_alias)) {
            next();
            if (Type* in = scope_instance(static_cast<TemplateDef*>(te->p))) {
                qual_class_ = in;
                next();
                u32 sym = name_after_scope();
                while (is(Tok::Lt) && qual_class_->is_struct() && !skip_decl_t_args_) {
                    TemplateDef* m = nested_class_template(qual_class_, sym);
                    Type* mi = m ? scope_instance(m) : nullptr;
                    if (!mi) break;
                    qual_class_ = mi;
                    next();
                    sym = name_after_scope();
                }
                while (is(Tok::ColonColon) && (peek(1).kind == Tok::Ident || peek(1).kind == Tok::Tilde)
                       && qual_class_->is_struct()) {
                    complete_lazy(qual_class_);
                    Type* in = qual_class_->sd->nested_named(sym);
                    if (!in || !in->is_struct()) break;
                    qual_class_ = in;
                    next();
                    sym = name_after_scope();
                }
                if (sym == S_operator) sym = operator_name();
                if (name) *name = sym;
                if (skip_decl_t_args_ && is(Tok::Lt)) skip_angles();
                tmpl_qual = true;
            } else {
                --pos_;
            }
        }
    }
    if (!tmpl_qual && is(Tok::Ident) && !(cxx() && peek().sym == S_requires)) {
        u32 sym = declarator_id(name);
        if ((sym == S_consteval || sym == S_constinit) && cxx() && !in_runtime())
            fatal(
                toks_[pos_ - 1].loc(), "expected unqualified-id before '{}'",
                sym == S_consteval ? "consteval" : "constinit");
        int qns = global_q ? 0 : -1;
        Type* injected = nullptr;
        auto injected_named = [&](u32 n) -> Type* {
            for (Type* c = cur_class_; c && c->is_struct(); c = c->sd->outer)
                if (c->sd->tmpl && c->sd->tmpl->name == n) return c;
            return nullptr;
        };
        if (cxx() && is(Tok::Lt) && cur_class_ && cur_class_->is_struct())
            if (Type* ic = injected_named(sym)) {
                usize sv = pos_;
                skip_angles();
                if (is(Tok::ColonColon)) injected = ic;
                else pos_ = sv;
            }
        while (accept(Tok::ColonColon)) {
            const Entry* qe = qual_class_ ? nullptr : lookup_q(qns, sym);
            if (qe && qe->kind == EntryKind::Namespace) {
                qns = int(qe->value);
                decl_ns_ = qns;
            } else if (sym != S_std) {
                auto it = tags_.find(sym);
                if (it == tags_.end() && cxx()) it = tags_.find(ns_mangle(sym));
                Type* cls = nullptr;
                if (qual_class_ && qual_class_->is_struct())
                    complete_lazy(qual_class_), cls = qual_class_->sd->nested_named(sym);
                if (qual_class_ && qual_class_->is_struct() && !cls) {
                    const StructDef* in = qual_class_->sd;
                    if (in->name == sym || (in->tmpl && in->tmpl->name == sym)) cls = qual_class_;
                    else if (Type* t = base_member_type(qual_class_, sym, 0); t && t->is_class()) cls = t, complete_lazy(t);
                }
                if (injected) cls = injected, injected = nullptr;
                if (!cls && qe && qe->kind == EntryKind::Type) cls = static_cast<Type*>(qe->p);
                if (!cls && qe && (qe->kind == EntryKind::Func || qe->kind == EntryKind::Var)) {
                    type_lookup_ = true;
                    const Entry* te = lookup_q(qns, sym);
                    type_lookup_ = false;
                    if (te && te->kind == EntryKind::Type) cls = static_cast<Type*>(te->p);
                }
                if (!cls) cls = it != tags_.end() ? it->second : typedef_named(sym);
                if (!cls || !cls->is_class())
                    fatal_printf(toks_[pos_ - 2].loc(), cls ? "'%.*s' is not a class or namespace" : "unknown class or namespace '%.*s'",
                          int(interner().name(sym).size()), interner().name(sym).data());
                qual_class_ = cls;
#if FTLC_CUDA
            } else if (qns <= 0 && !qual_class_) {
                qns = qual_std;
#endif
            }
            sym = name_after_scope();
            if (cxx() && is(Tok::Lt) && !qual_class_)
                if (const Entry* te = lookup_q(qns, sym); te && te->kind == EntryKind::Template) {
                    auto* td = static_cast<TemplateDef*>(te->p);
                    if (td->is_class && !td->is_var && !td->is_alias)
                        if (Type* in = scope_instance(td)) injected = in;
                }
            if (cxx() && is(Tok::Lt) && qual_class_)
                if (Type* ic = injected_named(sym); ic && ic->sd->outer == qual_class_) {
                    usize sv = pos_;
                    skip_angles();
                    if (is(Tok::ColonColon)) injected = ic;
                    else pos_ = sv;
                }
            if (cxx() && is(Tok::Lt) && qual_class_ && qual_class_->is_struct() && !injected)
                if (TemplateDef* m = nested_class_template(qual_class_, sym)) injected = scope_instance(m);
        }
        if (sym == S_operator && cxx()) sym = operator_name();
        if (skip_decl_t_args_ && is(Tok::Lt)) skip_angles();
        if (spec_pending_ && is(Tok::Lt)) {
            const Entry* te = qns >= 0 ? lookup_q(qns, sym) : lookup(sym);
#if FTLC_CUDA
            spec_td_ = te && te->kind == EntryKind::Template ? static_cast<TemplateDef*>(te->p) : nullptr;
            spec_tds_.clear();
            if (Type* c = qual_class_; c && c->is_struct() && c->sd && !c->sd->tmpl)
                member_templates_named(c->sd, sym, spec_tds_);
            if (!spec_tds_.empty()) {
                spec_td_ = spec_tds_[0];
            } else if (!spec_td_ || !spec_td_->is_class) {
                for (TemplateDef* t = spec_td_; t; t = t->next)
                    if (!t->is_class) spec_tds_.push_back(t);
                function_templates_in(qns >= 0 ? u32(qns) : cur_ns_, sym, spec_tds_);
                leave_out_other_files(spec_tds_);
                if (!spec_tds_.empty()) spec_td_ = spec_tds_[0];
            }
            if (spec_td_) {
#else
            if (te && te->kind == EntryKind::Template) {
                spec_td_ = static_cast<TemplateDef*>(te->p);
                spec_tds_.clear();
                if (!spec_td_->is_class)
                    for (TemplateDef* t = spec_td_; t; t = t->next)
                        if (!t->is_class) spec_tds_.push_back(t);
#endif
                spec_args_ = spec_tds_.size() > 1 ? parse_template_arg_list(spec_td_, &spec_tds_)
                                                  : parse_template_arg_list(spec_td_);
                if (spec_args_.empty() && !spec_td_->is_class) collapse_pack(spec_td_, spec_args_);
            }
        }
        if (name) *name = sym;
    }
    if (paren_name) expect(Tok::RParen);
    bool direct = direct_init;
    bool param = param_declarator_;
    param_declarator_ = false;
    auto fn_params_ahead0 = [&] {
        bool pdecls = false;
        bool ambiguous_first = !params
            || (peek(2).kind == Tok::LParen && peek(3).kind == Tok::Ident && peek(4).kind == Tok::RParen);
        return (params && !direct) || peek(1).kind == Tok::RParen || peek(1).kind == Tok::Ellipsis
            || (is_type_start(1) && (!starts_with_functional_cast(1) || (pdecls = name && list_is_parameter_decls(1)))
                && !later_arg_is_value(1) && !(name && ambiguous_first && !pdecls && later_arg_is_cast(1))
                && !an_arg_is_member_value(1))
#if FTLC_CUDA
            || (qual_class_ && is_ident(S_this, 1) && is_type_start(2));
#else
            || (qual_class_ && is_ident(S_this, 1));
#endif
    };
    auto fn_params_ahead = [&] {
        if (!cxx() || !params || !direct || !qual_class_ || !qual_class_->is_struct() || !qual_class_->sd)
            return fn_params_ahead0();
        push_scope();
        enter_class_scope(qual_class_);
        Override sv_cls(cur_class_, cur_class_ ? cur_class_ : qual_class_);
        bool r = fn_params_ahead0();
        pop_scope();
        return r;
    };
    auto in_decl_ns = [&] {
        u32 ns = decl_ns_ >= 0 ? u32(decl_ns_)
            : cxx() && qual_class_ && qual_class_->is_struct() && qual_class_->sd ? qual_class_->sd->ns : cur_ns_;
        if (!cxx() || ns == cur_ns_ || (!qual_class_ && (class_body_depth_ || depth() > 0)))
            return fn_params_ahead();
        Override sv(cur_ns_, ns);
        return fn_params_ahead();
    };
    if (is(Tok::LParen) && in_decl_ns()) {
        if (name && !*name && !param) fatal(peek().loc(), "expected a declarator name");
        next();
        trailing_ret_ = false;
        bool defer_nx = exchange(nx_defer_ok_, false);
        if (defer_nx) nx_defer_at_ = 0, nx_defer_ty_ = nullptr;
        usize deferred_nx_at = 0;
        ThinVec<Type*> ptys;
        if (!is(Tok::RParen)) {
            ptys.reserve(4);
            if (params && params->empty()) params->reserve(4);
        }
        bool variadic = false;
        bool any_ell = cxx() && std::any_of(toks_.begin() + pos_, toks_.begin() + closer(pos_ - 1),
                                            [](const Token& t) { return t.kind == Tok::Ellipsis; });
        int abbrev_idx = 0;
        usize list_at = pos_ - 1;
        Vec<u32> packs;
        auto brackets = [&] {
            for (usize k = pos_, d = 1; d && toks_[k].kind != Tok::Eof; ++k) {
                if (k - pos_ > 256) return true;
                Tok t = toks_[k].kind;
                if (t == Tok::LBrack) return true;
                d += t == Tok::LParen ? 1 : t == Tok::RParen ? -1 : 0;
            }
            return false;
        };
        bool c_fnptr = exchange(c_fnptr_params_, false);
        bool param_scope = params && (!cxx() || decltype_in_parens());
        if (param_scope) push_scope();
        bool member_scope = cxx() && params && qual_class_ && qual_class_->is_struct() && qual_class_->sd;
        u32 member_ns_sv = cur_ns_;
        Type* member_cls_sv = cur_class_;
        if (member_scope) {
            push_scope();
            enter_class_scope(qual_class_);
            if (!cur_class_) cur_class_ = qual_class_;
            cur_ns_ = decl_ns_ >= 0 ? u32(decl_ns_) : qual_class_->sd->ns;
        } else if (cxx() && params && decl_ns_ >= 0 && class_body_depth_ == 0 && depth() == 0) {
            cur_ns_ = u32(decl_ns_);
        }
        bool empty_parens = !cxx() && is(Tok::RParen);
        if (is(Tok::KwVoid) && peek(1).kind == Tok::RParen) next();
        if (!cxx() && params && is(Tok::Ident) && (peek(1).kind == Tok::Comma || peek(1).kind == Tok::RParen)
            && !is_type_start(0))
            knr_definition(pos_ - 1);
        auto pack_elem_param = [&](Type* et, u32 name, usize i, u8 cv) {
            if (sfinae_ && et->kind == TypeKind::Void && !et->copy_in) sfinae_fail_ = true;
            if (et->kind == TypeKind::Array) et = ptr(et->base);
            if (et->kind == TypeKind::Func) et = ptr(et);
            if (et->kind == TypeKind::Struct) {
                et = ref(et);
                et->copy_in = true;
            }
            ptys.push_back(et);
            if (params) {
                Var* v = new_var(name ? pack_elem_sym(name, int(i)) : 0, et);
                v->cv = cv;
                params->push_back(v);
            }
        };
        auto none_of_auto = [&](usize k) {
            for (int d = 0; toks_[k].kind != Tok::Eof; ++k) {
                if (toks_[k].kind == Tok::KwAuto) return false;
                if (d == 0 && (toks_[k].kind == Tok::Comma || toks_[k].kind == Tok::RParen)) break;
                d += opens(toks_[k].kind) || toks_[k].kind == Tok::Lt ? 1 : closes(toks_[k].kind) || toks_[k].kind == Tok::Gt ? -1 : 0;
            }
            return true;
        };
        usize param_from = 0;
        auto reparse_param = [&](const auto& bind, u8* cv) {
            push_scope();
            bind();
            pos_ = param_from;
            DeclSpec eds = decl_spec();
            u32 ignored = 0;
            Type* et = declarator(eds, &ignored, nullptr);
            *cv = decl_cv_;
            pop_scope();
            return et;
        };
        auto more_params = [&] {
            if (cxx() && is(Tok::Ellipsis) && peek(1).kind == Tok::RParen) next(), variadic = true;
            if (accept(Tok::Comma)) return true;
            expect(Tok::RParen);
            return false;
        };
        while (!accept(Tok::RParen)) {
            if (accept(Tok::Ellipsis)) {
                variadic = true;
                continue;
            }
            bool explicit_this =
                cxx() && params && is_ident(S_this) && peek(1).kind != Tok::Comma && peek(1).kind != Tok::RParen;
            if (explicit_this) next();
            param_from = pos_;
            if (any_ell && (!lambda_auto_types_ || none_of_auto(param_from))) {
                auto [ell, e, scan_end] = param_ellipsis();
                if (ell) {
                    PatternPacks pp;
                    int np = pattern_packs(pos_, scan_end, pp);
                    for (auto& [sy, pk] : pp.packs)
                        if (any_of(pk->params, [](Type* x) { return is_pack_param(x); })) np = -1;
                    auto bare = [&] {
                        return pp.packs.size() == 1 && pp.fpacks.empty() && !pp.packs[0].second->params[0]->ntv
                            && std::all_of(toks_.begin() + pos_, toks_.begin() + ell, [&](const Token& x) {
                                   return x.kind == Tok::KwConst || x.kind == Tok::KwVolatile || x.kind == Tok::Amp
                                       || x.kind == Tok::AmpAmp || x.kind == Tok::Star || x.sym == pp.packs[0].first;
                               });
                    };
                    if (np == 0 || (np > 0 && !bare())) {
                        u32 ename = toks_[ell + 1].kind == Tok::Ident ? toks_[ell + 1].sym : 0;
                        if (ename && params) packs.push_back(ename);
                        if (lambda_auto_types_) lambda_auto_index_ += usize(np);
                        Override nested(lambda_auto_types_, nullptr);
                        for (int i = 0; i < np; ++i) {
                            u8 ecv;
                            usize rmark = renamed_toks_.size();
                            Type* et = reparse_param([&] { bind_pattern_elem(pp, usize(i)); }, &ecv);
                            undo_renames(rmark);
                            pack_elem_param(et, ename, usize(i), ecv);
                        }
                        pos_ = e;
                        saw_ellipsis_ = false;
                        if (!more_params()) break;
                        continue;
                    }
                }
            }
            param_spec_ = true;
            DeclSpec ds = decl_spec();
            bool trailing_here = false;
            bool invented = ds.is_auto && !auto_trailing_return(pos_);
            if (invented && !lambda_auto_types_) {
                String invented_name = "__auto_";
                if (!lambda_lists_.empty() && lambda_lists_.contains(list_at)) invented_name += "l" + std::to_string(list_at) + "_";
                if (Type* t = typedef_named(interner().intern(invented_name + std::to_string(abbrev_idx++)))) {
                    ds.ty = t;
                    ds.is_auto = false;
                    for (usize k = pos_, d = 0; toks_[k].kind != Tok::Eof; ++k) {
                        Tok tk = toks_[k].kind;
                        if (tk == Tok::LParen || tk == Tok::LBrack) ++d;
                        else if (tk == Tok::RParen || tk == Tok::RBrack) {
                            if (d-- == 0) break;
                        } else if (d == 0 && tk == Tok::Comma) break;
                        else if (tk == Tok::Arrow && toks_[k + 1].kind == Tok::KwAuto) {
                            abbrev_trailing_ = t;
                            trailing_here = true;
                            break;
                        }
                    }
                }
            }
            if (invented && lambda_auto_types_ && lambda_auto_index_ < lambda_auto_types_->size()) {
                bool forwarding = !ds.is_const && is(Tok::AmpAmp) && lambda_auto_lvalues_;
                auto satisfies = [&](Type* at) {
                    usize c = param_from;
                    while (toks_[c].kind == Tok::KwConst) ++c;
                    if (toks_[c].kind == Tok::Ident && toks_[c + 1].kind != Tok::KwAuto) {
                        usize k = c;
                        while (toks_[k].kind == Tok::Ident && toks_[k + 1].kind == Tok::ColonColon) k += 2;
                        if (toks_[k + 1].kind == Tok::Lt) k = angle_end(k + 1) ? angle_end(k + 1) - 1 : k;
                        if (toks_[k + 1].kind != Tok::KwAuto) c = 0;
                    }
                    if (toks_[c].kind == Tok::Ident && c < pos_) {
                        usize resume = pos_;
                        pos_ = c;
                        bool ok = type_constraint({at, 0});
                        pos_ = resume;
                        usize n = c;
                        while (!ok && toks_[n + 1].kind == Tok::ColonColon) n += 2;
                        if (!ok)
                            fatal(toks_[c].loc(), "deduced type '{}' does not satisfy '{}'", Types::display(at),
                                  interner().name(toks_[n].sym));
                    }
                };
                usize k = pos_;
                usize stars = 0;
                while (peek(k - pos_).kind == Tok::Amp || peek(k - pos_).kind == Tok::AmpAmp
                       || peek(k - pos_).kind == Tok::KwConst || peek(k - pos_).kind == Tok::Star)
                    stars += peek(k - pos_).kind == Tok::Star, ++k;
                if (peek(k - pos_).kind == Tok::Ellipsis) {
                    ThinVec<Type*> rest(
                        lambda_auto_types_->begin() + lambda_auto_index_, lambda_auto_types_->end()
                    );
                    for (Type*& r : rest)
                        for (usize n = 0; n < stars; ++n)
                            if (r->nullp) fatal(peek().loc(), "no matching call to the lambda: 'auto*' of a non-pointer");
                            else if (r->kind == TypeKind::Array || r->is_ptr()) r = r->is_ptr() ? pointee(r) : r->base;
                    bool amp = is(Tok::Amp);
                    for (usize j = 0; j < rest.size(); ++j) {
                        Type* arr = lambda_auto_arrays_ ? (*lambda_auto_arrays_)[lambda_auto_index_ + j] : nullptr;
                        u8 lvf = lambda_auto_lvalues_ ? (*lambda_auto_lvalues_)[lambda_auto_index_ + j] : 0;
                        if (lvf & 8) fatal(peek().loc(), "no matching call to the lambda: 'auto' from a braced list");
                        if ((lvf & 2) && !arr && !ds.is_const && (amp || forwarding))
                            rest[j] = Types::qual(rest[j], rest[j]->cv | Type::cv_const);
                        if ((lvf & 4) && (amp || forwarding))
                            rest[j] = Types::qual(rest[j], rest[j]->cv | Type::cv_volatile);
                        if (arr && (amp || forwarding)) rest[j] = forwarding && !(lvf & 16) ? ref(arr) : arr;
                        else if (forwarding && (lvf & 1)) rest[j] = ref(rest[j]);
                        satisfies(rest[j]);
                    }
                    ds.ty = make_pack(std::move(rest));
                    pack_types_ = true;
                    lambda_auto_index_ = lambda_auto_types_->size() - 1;
                } else {
                    Type* at = (*lambda_auto_types_)[lambda_auto_index_];
                    Type* arr = lambda_auto_arrays_ ? (*lambda_auto_arrays_)[lambda_auto_index_] : nullptr;
                    if (arr && (is(Tok::Amp) || forwarding))
                        at = arr;
                    if (arr && arr->kind == TypeKind::Array && is(Tok::LParen)
                        && (peek(1).kind == Tok::Amp || peek(1).kind == Tok::AmpAmp) && peek(2).kind == Tok::Ident
                        && peek(3).kind == Tok::RParen) {
                        at = arr;
                        for (usize j = pos_ + 4; toks_[j].kind == Tok::LBrack && at->kind == TypeKind::Array; ++j) {
                            at = at->base;
                            for (int d = 0; toks_[j].kind != Tok::Eof && !(toks_[j].kind == Tok::RBrack && --d == 0); ++j)
                                d += toks_[j].kind == Tok::LBrack;
                        }
                    }
                    for (usize j = pos_; toks_[j].kind == Tok::Star || toks_[j].kind == Tok::KwConst; ++j) {
                        if (toks_[j].kind == Tok::Star && at->kind == TypeKind::Array) at = ptr(at->base);
                        if (toks_[j].kind == Tok::Star && (!at->is_ptr() || at->nullp))
                            fatal(toks_[j].loc(), "no matching call to the lambda: 'auto*' of a non-pointer");
                        if (toks_[j].kind == Tok::Star) at = pointee(at);
                    }
                    if (at->mem_of && at->base->kind != TypeKind::Func && is(Tok::Ident)
                        && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Star)
                        at = at->base;
                    u8 lvf = lambda_auto_lvalues_ ? (*lambda_auto_lvalues_)[lambda_auto_index_] : 0;
                    if (lvf & 8) fatal(peek().loc(), "no matching call to the lambda: 'auto' from a braced list");
                    if (is(Tok::Amp) && !ds.is_const && !arr && !(lvf & 3) && at->kind != TypeKind::Ref && (soft_depth || sfinae_))
                        fatal(peek().loc(), "no matching call to the lambda: 'auto&' of an rvalue");
                    if ((lvf & 2) && !arr && !ds.is_const && at == (*lambda_auto_types_)[lambda_auto_index_]
                        && (is(Tok::Amp) || forwarding))
                        at = Types::qual(at, at->cv | Type::cv_const);
                    if ((lvf & 4) && (is(Tok::Amp) || forwarding)) at = Types::qual(at, at->cv | Type::cv_volatile);
                    ds.ty = forwarding && ((lvf & 1) || arr) ? ref(at) : at;
                    if (forwarding && arr && (lvf & 16)) ds.ty->rref = true;
                    satisfies(forwarding ? ds.ty : at);
                }
            } else if (invented && lambda_auto_types_ && lambda_auto_index_ == lambda_auto_types_->size()) {
                usize k = pos_;
                while (peek(k - pos_).kind == Tok::Amp || peek(k - pos_).kind == Tok::AmpAmp
                       || peek(k - pos_).kind == Tok::KwConst || peek(k - pos_).kind == Tok::Star)
                    ++k;
                if (peek(k - pos_).kind == Tok::Ellipsis) {
                    ds.ty = make_pack({});
                    pack_types_ = true;
                    lambda_auto_index_ = lambda_auto_types_->size() - 1;
                }
            }
            if (lambda_auto_types_) ++lambda_auto_index_;
            u32 pname = 0;
            saw_ellipsis_ = false;
            bool c_pconst = !cxx() && c_declares_const(pos_, ds.is_const);
            param_declarator_ = true;
            Type* pt;
            if (!lambda_auto_types_) pt = declarator(ds, &pname, nullptr);
            else {
                Override nested(lambda_auto_types_, nullptr);
                pt = declarator(ds, &pname, nullptr);
            }
            if (trailing_here) abbrev_trailing_ = nullptr;
            param_declarator_ = false;
            if (contract_words_ && last_contracts_) [[unlikely]]
                fatal(toks_[last_contracts_].loc(), "only a function's declaration can have contract specifiers");
            if (sfinae_ && pt->kind == TypeKind::Void && !pt->tmpl && !pt->copy_in && (!pack_types_ || param)
                && !ds.is_auto)
                sfinae_fail_ = true;
            u8 pcv = decl_cv_;
            bool bound_pack = saw_ellipsis_ && !find_pack(pt);
            if (cxx() && pack_types_ && ((!saw_ellipsis_ && is(Tok::Ellipsis)) || bound_pack))
                if (Type* epk = pattern_pack(param_from, pos_)) {
                    u32 ename = bound_pack ? pname : (next(), is(Tok::Ident) ? next().sym : 0);
                    saw_ellipsis_ = false;
                    if (epk->count == Type::unknown_count) {
                        usize after = pos_;
                        if (ename && params) packs.push_back(ename);
                        for (usize i = 0; i < epk->params.size(); ++i) {
                            u8 ecv;
                            auto bind = [&] { declare(pattern_pack_sym_, EntryKind::Type, epk->params[i], 0, {}); };
                            Type* et = reparse_param(bind, &ecv);
                            pack_elem_param(et, ename, i, ecv);
                        }
                        pos_ = after;
                        if (!more_params()) break;
                        continue;
                    }
                    Type* stand = dep_type();
                    stand->base = epk;
                    stand->count = pattern_pack_marker;
                    stand->size = 8;
                    stand->params.push_back(pt);
                    pt = stand;
                    pname = ename;
                }
            Type* pk = saw_ellipsis_ ? find_pack(pt) : nullptr;
            saw_ellipsis_ = false;
            if (pk && pk->count == Type::unknown_count) {
                if (pname && params) packs.push_back(pname);
                for (usize i = 0; i < pk->params.size(); ++i) {
                    Type* et = subst_pack(pt, pk, pk->params[i]);
                    if (et->kind == TypeKind::Ref && et->base->kind == TypeKind::Array) {
                        u8 referent_cv = et->pcv;
                        bool rv = et->rref;
                        et = ref(et->base);
                        et->pcv = referent_cv, et->rref = rv;
                    }
#if FTLC_CUDA
                    u8 ecv = pcv;
                    if (const Type* el = pk->params[i];
                        el->kind == TypeKind::Ref && et->kind == TypeKind::Ref && same_type(el->base, et->base)) {
                        if (et->pcv != el->pcv) et = ref(Types::qual(el->base, el->pcv)), et->rref = false;
                        ecv = static_cast<u8>((el->pcv & Type::cv_const ? Var::obj_const : 0)
                                              | (el->pcv & Type::cv_volatile ? Var::obj_vol : 0));
                    }
                    pack_elem_param(et, pname, i, ecv);
#else
                    pack_elem_param(et, pname, i, pcv);
#endif
                }
                if (!more_params()) break;
                continue;
            }
            Expr* size_effects = !cxx() && params && pt->kind == TypeKind::Array && pt->vla() && has_effects(pt->vla())
                ? pt->vla() : nullptr;
            if (pt->kind == TypeKind::Array && !cxx() && params && pname && static_extent(pos_, pname)) [[unlikely]]
                param_rare_ |= u32(min(max<i64>(pt->vla() ? 1 : pt->count, 1), i64{1} << 16)
                                    * std::clamp<i64>(pt->base->size, 1, 1 << 12));
            if (pt->kind == TypeKind::Array) {
                u8 ecv = (pcv & Var::obj_const ? Type::cv_const : 0) | (pcv & Var::obj_vol ? Type::cv_volatile : 0);
                pt = !cxx() && c_pconst ? const_ptr(pt->base)
                                        : ptr(cxx() && ecv ? Types::qual(pt->base, ecv) : pt->base);
                if (cxx()) pcv &= u8(~(Var::obj_const | Var::obj_vol));
                c_pconst = false;
                if (cxx() && (ecv & Type::cv_const)) pcv |= Var::pointee_const;
            }
            if (pt->kind == TypeKind::Func) pt = ptr(pt);
            if (pt->kind == TypeKind::Struct) {
            incomplete_param_decls_ += pt->sd && !pt->sd->complete;
                pt = ref(pt);
                pt->copy_in = true;
            }
            u32 dflt = 0;
            Vec<Var*>* dflt_names = nullptr;
            if (accept(Tok::Assign)) {
                dflt = u32(pos_);
                int d = 0;
                bool uneval = false;
                while (!(d == 0 && (is(Tok::Comma) || is(Tok::RParen)))) {
                    uneval |= is(Tok::KwSizeof) || is_ident(S_decltype) || is_ident(S_alignof) || is_ident(S_noexcept);
                    if (usize ae = cxx() ? template_args_end(pos_) : 0) {
                        pos_ = ae;
                        continue;
                    }
                    d += nesting(peek().kind);
                    if (is(Tok::Eof)) fatal(peek().loc(), "unterminated default argument");
                    next();
                }
                if (uneval && (params || fn_) && cxx()) {
                    Vec<Var*>& before = dflt_params_[dflt];
                    dflt_names = &before;
                    before.clear();
                    for (u32 d = max<u32>(floor_, 1); fn_ && defining_.empty() && d <= depth(); ++d)
                        for (u32 sym : scopes_[d])
                            if (const Entry* e = lookup(sym); e && e->depth == d && e->kind == EntryKind::Var
                                && !static_cast<Var*>(e->p)->global
                                && sym != pname
                                && !(params && any_of(*params, [&](Var* p) { return p->name == sym; })))
                                before.push_back(static_cast<Var*>(e->p));
                    for (usize i = 0; params && i < params->size(); ++i)
                        if ((*params)[i]->name) before.push_back((*params)[i]);
                }
            }
            ptys.push_back(pt);
            if (params) {
                Var* v = new_var(pname, pt);
                v->dflt_pos = dflt;
                v->cv = pcv;
                v->is_const = c_pconst;
                v->restrict_ptr = pname && pt->is_ptr() && pt->base->kind != TypeKind::Func && pos_ > 0
                    && toks_[pos_ - 1].kind == Tok::Ident && toks_[pos_ - 1].sym == pname
                    && (toks_[pos_ - 1].suffix & SufRestrictName);
#if FTLC_CUDA
                if (Cuda::on() && pname && toks_[pos_ - 1].kind == Tok::Ident
                    && (toks_[pos_ - 1].suffix & SufGridConstantName))
                    v->cv |= Var::grid_constant;
#endif
                if (param_rare_) [[unlikely]]
                    rare_param(v, pt, pname, dflt);
                if (explicit_this) explicit_this_ = v;
                if (size_effects) param_size_effects_[v] = size_effects;
                params->push_back(v);
                if (dflt_names && pname) dflt_names->push_back(v);
                if (param_scope && pname) declare(pname, EntryKind::Var, v, 0, peek().loc());
            } else if (pname && (param_scope || (c_fnptr && is(Tok::Comma) && brackets()))) {
                if (!param_scope) push_scope(), param_scope = true;
                declare(pname, EntryKind::Var, new_var(pname, pt), 0, peek().loc());
            }
            if (!more_params()) break;
        }
        if (ptys.size() == 1 && !variadic && ptys[0]->kind == TypeKind::Void && !ptys[0]->cv && !in_pattern_
            && (!params || (params->size() == 1 && !(*params)[0]->name))) {
            ptys.clear();
            if (params) params->clear();
        }
        if (param_scope) pop_scope();
        if (member_scope) pop_scope();
        cur_ns_ = member_ns_sv;
        cur_class_ = member_cls_sv;
        last_noexcept_ = last_noexcept_strict_ = last_noexcept_spec_ = false;
        nx_late_at_ = 0;
        i64 nx_param = 0;
        last_const_qual_ = false;
        last_ref_qual_ = 0;
        last_requires_ = last_contracts_ = 0;
        last_vol_qual_ = false;
        for (;;) {
            if (accept(Tok::KwNoexcept)) {
                last_noexcept_ = last_noexcept_strict_ = last_noexcept_spec_ = true;
                if (is(Tok::LParen)) {
                    bool ne = !(peek(1).kind == Tok::KwFalse);
                    bool lit = peek(2).kind == Tok::RParen && (peek(1).kind == Tok::KwTrue || peek(1).kind == Tok::KwFalse);
                    bool evaluated = false;
                    if (!lit && !in_pattern_ && cxx()) {
                        usize at = pos_;
                        StringView fn = name && *name ? interner().name(*name) : StringView();
                        char c8 = fn.size() > 8 ? fn[8] : ' ';
                        bool op = fn.starts_with("operator") && !std::isalnum(u8(c8)) && c8 != '_';
                        if (defer_nx && name && *name && !op && !fn.starts_with("~"))
                            deferred_nx_at = at;
                        else
                            defer_nx = false;
                        if (!defer_nx) evaluated = nx_operand_at(params, packs, ne);
                        if (!defer_nx && class_body_depth_ > 0 && !in_runtime())
                            if (u8 why = evaluated ? nx_names_member(at) : 1)
                                nx_late_at_ = at, nx_late_always_ = !evaluated, nx_late_methods_ = why == 1;
                        last_noexcept_spec_ = true;
                    }
                    if (cxx() && peek(1).kind == Tok::Ident && peek(2).kind == Tok::RParen)
                        softly([&] {
                            next();
                            Expr* e = conditional();
                            if (const Expr* ph = vph_expr(e); ph && ph->vph() == 1)
                                nx_param = ph->ival;
                            return true;
                        });
                    last_noexcept_ = ne;
                    last_noexcept_strict_ = (peek(1).kind == Tok::KwTrue && peek(2).kind == Tok::RParen) || (evaluated && ne);
                    skip_parens();
                }
                continue;
            }
            if (cxx() && is_ident(S_throw) && peek(1).kind == Tok::LParen) {
                next();
                last_noexcept_ = last_noexcept_strict_ = peek(1).kind == Tok::RParen;
                last_noexcept_spec_ = true;
                for (int d = 0; next().kind != Tok::RParen || --d > 0;)
                    if (toks_[pos_ - 1].kind == Tok::LParen) ++d;
                continue;
            }
            if (cxx() && accept(Tok::KwConst)) {
                last_const_qual_ = true;
                continue;
            }
            if (cxx() && accept(Tok::KwVolatile)) {
                last_vol_qual_ = true;
                continue;
            }
            if (cxx() && (is(Tok::Amp) || is(Tok::AmpAmp))) {
                last_ref_qual_ = next().kind == Tok::Amp ? 1 : 2;
                continue;
            }
            if (cxx() && is_ident(S_requires)) {
                last_requires_ = pos_ + 1;
                skip_requires_clause();
                continue;
            }
            break;
        }
        last_ret_cv_ = decl_cv_ = cv;
        if (cxx() && base->kind == TypeKind::Ref)
            last_ret_cv_ &= u8(~(Var::obj_const | Var::obj_vol));
        bool nx = cxx() && last_noexcept_;
        Type* ret = is_ref && !(base->kind == TypeKind::Ref && cxx()) ? ref_cv(base, referent_cv) : base;
        if (is_ref && cxx() && base->kind == TypeKind::Ref && base->rref && !is_r_ref) {
            ret = ref(base->base);
            ret->pcv = base->pcv;
        }
        if (ret != base) ret->rref = is_r_ref;
        if (cxx() && !is_ref && (cv & (Var::obj_const | Var::obj_vol)) && ret->is_struct() && !ret->cv && !in_runtime()
            && !in_pattern_)
            ret = Types::qual(ret, u8((cv & Var::obj_const ? Type::cv_const : 0) | (cv & Var::obj_vol ? Type::cv_volatile : 0)));
        auto body_next = [&](usize k) {
            return peek(k).kind == Tok::LBrace || peek(k).kind == Tok::Semi
                || (cxx() && (is_ident(S_requires, k) || contract_at(k)));
        };
        trailing_ret_ = false;
        bool arrow = is(Tok::Arrow);
        usize cak = cxx() && is(Tok::Arrow) && (peek(1).kind == Tok::Ident || peek(1).kind == Tok::ColonColon)
            ? constrained_auto_at(pos_ + 1)
            : 0;
        usize lead = is(Tok::Arrow) && peek(1).kind == Tok::KwConst, ak = 0;
        if (cxx() && is(Tok::Arrow))
            if (usize k = pos_ + 1 + lead; (ak = toks_[k].kind == Tok::KwAuto ? k : constrained_auto_at(k)))
                ak = toks_[ak].kind == Tok::KwAuto ? ak : 0;
        usize c = lead ? 1 : ak && toks_[ak + 1].kind == Tok::KwConst ? 2 : 0;
        usize after = ak ? ak + 1 + (c == 2) - pos_ : 0;
        if (cak && body_next(cak + 1 - pos_)) {
            pos_ = cak + 1;
            ret = toks_[cak].kind == Tok::RParen ? decltype_auto_ret_ : auto_ret_;
        } else if (is(Tok::Arrow) && is_ident(S_decltype, 1) && peek(2).kind == Tok::LParen && peek(3).kind == Tok::KwAuto
            && peek(4).kind == Tok::RParen) {
            pos_ += 5;
            ret = decltype_auto_ret_;
        } else if (cxx() && ak
                   && (body_next(after)
                       || ((peek(after).kind == Tok::Amp || peek(after).kind == Tok::AmpAmp
                            || peek(after).kind == Tok::Star)
                           && body_next(after + 1))
                       || (peek(after).kind == Tok::Star && peek(after + 1).kind == Tok::KwConst && body_next(after + 2)))) {
            pos_ += after;
            if (c && (is(Tok::Amp) || is(Tok::AmpAmp))) last_ret_cv_ |= Var::obj_const;
            if (c && accept(Tok::Star)) {
                accept(Tok::KwConst);
                last_ret_cv_ |= Var::pointee_const;
                ret = auto_ret_;
            } else if (is(Tok::Amp) || is(Tok::AmpAmp)) {
                trailing_auto_rref_ = is(Tok::AmpAmp);
                next();
                ret = auto_ref_ret_;
            } else {
                accept(Tok::Star);
                if (toks_[pos_ - 1].kind == Tok::Star) accept(Tok::KwConst);
                ret = auto_ret_;
            }
        } else if (abbrev_trailing_ && is(Tok::Arrow) && peek(1).kind == Tok::KwAuto) {
            pos_ += 2;
            ret = exchange(abbrev_trailing_, nullptr);
        } else if (accept(Tok::Arrow)) {
            if (cxx() && (is(Tok::KwStruct) || is(Tok::KwClass) || is(Tok::KwEnum) || is_ident(S_union)) && peek(1).kind == Tok::Ident
                && peek(2).kind == Tok::LBrace)
                if (const Entry* e = lookup(peek(1).sym); e && e->kind == EntryKind::Type) next();
            bool sv_c = last_const_qual_, sv_v = last_vol_qual_, sv_n = last_noexcept_,
                 sv_ns = last_noexcept_strict_, sv_nsp = last_noexcept_spec_;
            u8 sv_r = last_ref_qual_, sv_cv = last_ret_cv_;
            usize sv_req = last_requires_;
            auto restore_quals = [&] {
                last_const_qual_ = sv_c, last_vol_qual_ = sv_v, last_ref_qual_ = sv_r, last_ret_cv_ = sv_cv;
                last_noexcept_ = sv_n, last_noexcept_strict_ = sv_ns, last_noexcept_spec_ = sv_nsp;
                last_requires_ = sv_req;
            };
            u32 ns_sv = cur_ns_;
            bool ns_scope = cxx() && params && decl_ns_ >= 0 && class_body_depth_ == 0 && depth() == 0;
            push_scope();
            Type* qc = cxx() && params && qual_class_ && qual_class_->is_struct() && qual_class_->sd ? qual_class_ : nullptr;
            if (qc) enter_class_scope(qc), cur_ns_ = decl_ns_ >= 0 ? u32(decl_ns_) : qc->sd->ns;
            else if (ns_scope) cur_ns_ = u32(decl_ns_);
            if (params)
                for (Var* p : *params)
                    if (p->name) declare(p->name, EntryKind::Var, p, 0, {});
            declare_packs(packs);
            restore_quals();
            Func* saved_fn = fn_;
            Var* saved_this = this_var_;
            if (!trailing_fn_) trailing_fn_ = arena().make<Func>();
            if (!fn_) fn_ = trailing_fn_;
            Type* cls = cur_class_ ? cur_class_ : body_class_ ? body_class_ : qc;
            bool other_this = cls && this_var_ && this_var_->name == S_this && this_var_->ty->kind == TypeKind::Ptr
                && this_var_->ty->base->is_struct() && this_var_->ty->base->sd != cls->sd;
            if (cls && (!this_var_ || other_this)) {
                this_var_ = arena().make<Var>();
                this_var_->name = S_this;
                u8 tcv = (last_const_qual_ ? Type::cv_const : 0) | (last_vol_qual_ ? Type::cv_volatile : 0);
                this_var_->ty = ptr(tcv ? Types::qual(cls, tcv) : cls);
                if (last_const_qual_) this_var_->cv = Var::pointee_const;
            }
            if (this_var_ && this_var_->name == S_this && (other_this || !lookup(S_this)))
                declare(S_this, EntryKind::Var, this_var_, 0, {});
            Type* saved_class = cur_class_;
            if (!cur_class_ && this_var_ && this_var_->ty->base == cls) cur_class_ = cls;
            Var* sv_xobj = explicit_this_;
            ret = type_name();
#if FTLC_CUDA
            if (is(Tok::ColonColon) && peek(1).kind == Tok::Ident && !in_pattern_ && !is_dependent(ret)) {
                if (sfinae_) sfinae_fail_ = true;
                else if (!in_runtime() && ret->is_class() && ret->sd->complete && !ret->sd->lazy)
                    fatal(peek(1).loc(), "no type named '%s' in '%s'",
                          String(interner().name(peek(1).sym)).c_str(), Types::display(ret).c_str());
            }
#endif
            if (ret->cv && ret->is_scalar()) ret = Types::unqual(ret);
            explicit_this_ = sv_xobj;
            restore_quals();
            cur_class_ = saved_class;
            fn_ = saved_fn;
            this_var_ = saved_this;
            pop_scope();
            cur_ns_ = ns_sv;
            trailing_ret_ = true;
        }
        if (arrow && cxx() && is_ident(S_requires)) {
            last_requires_ = pos_ + 1;
            skip_requires_clause();
        }
        if (contract_words_ && contract_token(pos_) && cxx()) contract_specs();
        if (cxx() && ret->kind == TypeKind::Ref && (ret->pcv & Type::cv_const)) last_ret_cv_ |= Var::obj_const;
#if FTLC_CUDA
        if ((ret->kind == TypeKind::Array || ret->kind == TypeKind::Func) && (!in_runtime() || soft_depth > 0))
#else
        if ((ret->kind == TypeKind::Array || ret->kind == TypeKind::Func) && !in_runtime())
#endif
            fatal(peek().loc(), "a function cannot return {}", ret->kind == TypeKind::Array ? "an array" : "a function");
        Type* ft = func(ret, std::move(ptys), variadic);
        if (ret == auto_ref_ret_) ft->rref = exchange(trailing_auto_rref_, false);
        ft->nx = nx;
        if (defer_nx && deferred_nx_at) nx_defer_at_ = deferred_nx_at, nx_defer_ty_ = ft;
        ft->fn_const = cxx() && last_const_qual_;
        ft->fn_vol = cxx() && last_vol_qual_;
        if (cxx()) ft->mref = last_ref_qual_;
        ft->noproto = empty_parens;
        ft->count = nx_param;
        if (!packs.empty()) ft->fn_packs = true, fn_packs_[ft] = std::move(packs);
        return ft;
    }
    base = array_suffix(base);
    top_cv_ = pending_cv;
    if (ends && (pos_ != ends_at || base != ends_base)) fatal("internal: declarator's early return differs");
    if (!is_ref) return base;
    if (base->kind == TypeKind::Ref && cxx()) return collapse_ref(base, is_r_ref);
    Type* r = ref_cv(base, referent_cv);
    r->rref = is_r_ref;
    return r;
}

Type* Parser::scope_instance(TemplateDef* td) {
    usize at = pos_;
    Vec<TArg> args = template_args(td, parse_template_arg_list(td));
    if (is(Tok::ColonColon) && (peek(1).kind == Tok::Ident || peek(1).kind == Tok::Tilde) && !any_dependent(args))
        return instantiate_class(td, args);
    pos_ = at;
    return nullptr;
}

Type* Parser::collapse_ref(Type* base, bool rref) {
    if (base->kind == TypeKind::Ref && cxx()) {
        if (!base->rref || rref) return base;
        Type* r = ref(base->base);
        r->pcv = base->pcv;
        return r;
    }
    Type* r = ref(base);
    r->rref = rref;
    return r;
}

void Parser::using_directive() {
    if (cxx()) {
        usize k = is_ident(S_std) && peek(1).kind == Tok::ColonColon ? 2 : 0;
        const Entry* own = lookup(peek(k).sym);
        bool lib = !own || (own->kind == EntryKind::Namespace && std_child_ns(u32(own->value)));
        const char* pre = nullptr;
        if (is_ident(S_views, k) && peek(k + 1).kind == Tok::Semi) pre = "__views_", k += 2;
        else if (is_ident(S_ranges, k) && peek(k + 1).kind == Tok::Semi) pre = "__ranges_", k += 2;
        else if (is_ident(S_ranges, k) && peek(k + 1).kind == Tok::ColonColon && is_ident(S_views, k + 2)
                 && peek(k + 3).kind == Tok::Semi)
            pre = "__views_", k += 4;
        if (pre && lib) {
            range_usings_.push_back({depth(), pre});
            pos_ += k;
            note_lookup_change();
            return;
        }
    }
    usize end;
    int q = qual_chain(0, &end);
    pos_ += end;
    while (q == -2 && is(Tok::Ident) && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident && !lookup_q(q, peek().sym))
        pos_ += 2;
    u32 sym = expect(Tok::Ident).sym;
    expect(Tok::Semi);
    if (sym == S_std && q < 0) {
        if (cur_ns_ && depth() == 0 && !nss_[cur_ns_].using_std_pos) {
            nss_[cur_ns_].using_std_pos = in_runtime() || pos_ < user_start_ ? SIZE_MAX : pos_;
            forget_all_lookups();
        }
#if FTLC_CUDA
        if (depth() > 0 && !in_runtime()) lib_usings_.push_back({depth(), S_std});
#endif
        return;
    }
    const Entry* e = lookup_q(q, sym);
    if (!e || e->kind != EntryKind::Namespace) return;
    u32 target = u32(e->value);
    note_lookup_change();
    if (depth() == 0) {
        forget_all_lookups();
        usize at = in_runtime() || pos_ < user_start_ ? 0 : pos_;
        if (at && view_filter_)
            using_views_[at] = {static_cast<u32>(tu_count_), read_of_line(toks_[at - 1].loc().line)};
        for (u32 n = cur_ns_;; n = nss_[n].parent) {
            bool known = false;
            for (usize i = 0; i < nss_[n].usings.size() && !known; ++i)
                known = nss_[n].usings[i] == target && nss_[n].using_pos[i] <= at && using_visible(nss_[n].using_pos[i]);
            if (!known) {
                nss_[n].usings.push_back(target);
                nss_[n].using_pos.push_back(at);
            }
            if (!n || !nss_[n].inl) break;
        }
        if (at) user_using_pos_.insert(std::upper_bound(user_using_pos_.begin(), user_using_pos_.end(), at), at);
    } else
        block_usings_.push_back({depth(), target});
}

bool Parser::using_enumerator(StructDef* cls) {
    usize k = pos_;
    while (toks_[k].kind == Tok::Ident || toks_[k].kind == Tok::ColonColon)
        k = toks_[k + 1].kind == Tok::Lt && toks_[k].kind == Tok::Ident && angle_end(k + 1) ? angle_end(k + 1) : k + 1;
    auto names_ns = [&](usize j) {
        const Entry* e = toks_[j].kind == Tok::Ident ? lookup(toks_[j].sym) : nullptr;
        return toks_[j].kind == Tok::Ident && (toks_[j].sym == S_std || (e && e->kind == EntryKind::Namespace));
    };
    bool list = toks_[k].kind == Tok::Comma;
    if (!cxx() || k < pos_ + 3 || (toks_[k].kind != Tok::Semi && !list) || toks_[k - 1].kind != Tok::Ident
        || toks_[k - 2].kind != Tok::ColonColon || names_ns(k - 3))
        return false;
    Type* et = nullptr;
    usize type_end = 0;
    softly([&] { return (et = type_name_before(k - 2)) != nullptr && (type_end = pos_); });
    if (auto* sc = et && et->is_enum && type_end == k - 2 ? enum_scope(et) : nullptr)
        for (auto& [sym, v] : *sc)
            if (sym == toks_[k - 1].sym) {
                if (cls) cls->enumerators.push_back({sym, v, et}), mark_member_name(sym);
                declare(sym, EntryKind::EnumConst, et, v, {});
                pos_ = k + 1;
                if (list && !using_enumerator(cls)) cls ? void(pos_ = k) : using_declaration();
                return true;
            }
    if (!list && et && et->is_struct() && type_end == k - 2)
        for (const StructDef::Enumerator& en : et->sd->enumerators)
            if (en.sym == toks_[k - 1].sym) {
                if (cls) cls->enumerators.push_back(en), mark_member_name(en.sym);
                declare(en.sym, EntryKind::EnumConst, en.ty, en.v, {});
                pos_ = k + 1;
                return true;
            }
    return false;
}

#if FTLC_CUDA
void Parser::join_lib_templates(u32 sym) {
    if (sym && !std::ranges::contains(over_lib_, sym)) return;
    for (u32 name : sym ? Vec<u32>{sym} : over_lib_) {
        const Entry *own = lookup(name), *lib = lookup_q(-2, name);
        if (!own || !lib || own == lib || own->rt) continue;
        if (own->kind != EntryKind::Template || lib->kind != EntryKind::Template) continue;
        TemplateDef *used = static_cast<TemplateDef*>(own->p), *t = static_cast<TemplateDef*>(lib->p);
        if (used->is_class || t->is_class) continue;
        while (t->next && t != used) t = t->next;
        if (t == used) continue;
        t->next = used;
        const_cast<Entry*>(own)->p = lib->p;
    }
    if (sym) std::erase(over_lib_, sym);
    else over_lib_.clear();
    forget_all_lookups();
}

#endif
void Parser::using_declaration() {
    if (using_enumerator(nullptr)) return;
    {
        usize k = is_ident(S_std) && peek(1).kind == Tok::ColonColon ? 2 : 0;
        if (cxx() && is_ident(S_ranges, k) && peek(k + 1).kind == Tok::ColonColon && peek(k + 2).kind == Tok::Ident
            && (peek(k + 3).kind == Tok::Semi || peek(k + 3).kind == Tok::Comma)) {
            bool list = peek(k + 3).kind == Tok::Comma;
            const Entry* own = lookup(peek(k).sym);
            if (!own || (own->kind == EntryKind::Namespace && std_child_ns(u32(own->value)))) {
                u32 sym = peek(k + 2).sym;
                u32 mapped = interner().intern("__ranges_" + String(interner().name(sym)));
                if (!lookup(mapped) && !is_concept_sym(mapped) && decl_open_ && pending(mapped))
                    declare_pending(mapped);
                const Entry* e = lookup(mapped);
                if (e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_var) {
                    Entry copy = *e;
                    pos_ += k + 4;
                    declare(sym, copy.kind, copy.p, copy.value, peek().loc());
                    if (list) using_declaration();
                    return;
                }
                if (!e && is_concept_sym(mapped)) {
                    ConceptDef* alias = arena().make<ConceptDef>(*concept_defs_[mapped]);
                    alias->ns = cur_ns_;
                    add_concept(sym, alias);
                    pos_ += k + 4;
                    if (list) using_declaration();
                    return;
                }
            }
        }
    }
    if (cxx() && !in_runtime()) {
        usize k = is_ident(S_std) && peek(1).kind == Tok::ColonColon ? 2 : 0, len = 0;
        if (u32 mapped = ranges_name(k, &len);
            mapped && (peek(k + len + 1).kind == Tok::Semi || peek(k + len + 1).kind == Tok::Comma)) {
            bool list = peek(k + len + 1).kind == Tok::Comma;
            range_names_.push_back({depth(), peek(k + len).sym, mapped, cur_ns_, ranges_callee(peek(k + len).sym, mapped)});
            pos_ += k + len + 2;
            note_lookup_change();
            if (list) using_declaration();
            return;
        }
    }
    auto bring = [&](u32 sym, const Entry& copy, SrcLoc at) {
        Override b(bringing_, true);
        declare(sym, copy.kind, copy.p, copy.value, peek().loc());
        if (tu_main_lines_ && depth() == 0 && class_body_depth_ == 0 && (copy.kind == EntryKind::Func || copy.kind == EntryKind::Var))
            unit_edit(UnitEdit::Entry, sym, copy.p, cur_ns_, at);
    };
    auto merge = [&](u32 sym, const Entry* e, SrcLoc sym_loc) {
        Entry copy = *e;
        const Entry* own = lookup(sym);
#if FTLC_CUDA
        const bool lib_own = own && own->rt && !in_runtime() && !cur_ns_ && !depth() && using_std_top_.empty()
            && !global_lib_usings_.contains(sym);
        if (lib_own && copy.kind == EntryKind::Template && own->kind == EntryKind::Template) over_lib_.push_back(sym);
#endif
        if (copy.kind == EntryKind::Template && !static_cast<TemplateDef*>(copy.p)->is_class && own && own != e
#if FTLC_CUDA
            && !lib_own && own->kind == EntryKind::Template && !static_cast<TemplateDef*>(own->p)->is_class
            && own->ns == cur_ns_ && own->depth == depth()) {
#else
            && own->kind == EntryKind::Template && !static_cast<TemplateDef*>(own->p)->is_class && own->ns == cur_ns_
            && own->depth == depth()) {
#endif
            TemplateDef* head = static_cast<TemplateDef*>(own->p);
            TemplateDef* used = static_cast<TemplateDef*>(copy.p);
            auto reaches = [](TemplateDef* from, const TemplateDef* to) {
                for (; from; from = from->next)
                    if (from == to) return true;
                return false;
            };
            if (reaches(head, used)) return unit_shared(used, sym_loc);
            TemplateDef* t = head;
            while (t->next && t->next->ns == t->ns) t = t->next;
            if ((head->ns == cur_ns_ || in_runtime()) && !t->next && t->ns != used->ns && !reaches(used, head)) {
                if (tu_main_lines_ && depth() == 0)
                    unit_edit(UnitEdit::Chain, !head->plain, head, reinterpret_cast<u64>(used), sym_loc);
                t->next = used;
                if (!head->plain) head->plain = used->plain;
                return;
            }
            Vec<Entry>& stack = table_[sym];
            stack.push_back({copy.kind, depth(), copy.p, copy.value, in_runtime(), cur_ns_, false, in_user_std_});
            if (depth() == 0 && pos_ >= first_pass_end_ && !demand_reading_) stack.back().seq = ++decl_seq_;
            if (tu_main_lines_ && depth() == 0) unit_edit(UnitEdit::Entry, sym, copy.p, cur_ns_, sym_loc);
            scopes_.back().push_back(sym);
            forget_lookup(sym);
            note_overload_decl(sym);
            return;
        }
        if (own && own != e && own->kind == copy.kind && own->p == copy.p && own->ns == cur_ns_ && own->depth == depth()
            && depth() == 0 && class_body_depth_ == 0)
            return unit_shared(copy.p, sym_loc);
        if (copy.kind == EntryKind::Func && !in_runtime() && !cur_class_ && !static_cast<Func*>(copy.p)->cls)
            used_decl_funcs_.insert(static_cast<Func*>(copy.p));
        bring(sym, copy, sym_loc);
    };
    usize end;
    int q = qual_chain(0, &end);
    note_lookup_change();
    bool more = peek(end + 1).kind == Tok::Comma;
    bool lib = q == -2 && cur_ns_ != 0 && depth() == 0 && nss_.size() > 1;
    if (q == -2 && depth() > 0 && peek(end).kind == Tok::Ident)
        lib_usings_.push_back({depth(), peek(end).sym});
    if (q >= 0 && is_ident(S_operator, end)
        && peek(end + 1).kind != Tok::Semi) {
        pos_ += end + 1;
        SrcLoc at = peek().loc();
        u32 sym = operator_name();
        bool list = accept(Tok::Comma);
        if (!list) expect(Tok::Semi);
        if (const Entry* e = lookup_in(u32(q), sym)) merge(sym, e, at);
        if (list) using_declaration();
        return;
    }
    if ((q < 0 && !lib) || peek(end).kind != Tok::Ident || (peek(end + 1).kind != Tok::Semi && !more)) {
        if (q == -2 && cxx() && !in_runtime() && peek(end).kind == Tok::Ident && (peek(end + 1).kind == Tok::Semi || more))
            if (u32 sym = peek(end).sym; !interner().in_base(sym) && !name_class(sym)
                && !lookup_q(-2, sym) && !is_concept_sym(sym) && !unsupported_name(interner().name(sym)))
                error(peek(end).loc(), "no member '{}' in namespace 'std'", interner().name(sym));
#if FTLC_CUDA
        if (q == -2 && depth() == 0 && !cur_ns_ && peek(end).kind == Tok::Ident) {
            use_lib_name(peek(end).sym);
            if (!over_lib_.empty()) join_lib_templates(peek(end).sym);
        }
#else
        if (q == -2 && depth() == 0 && !cur_ns_ && peek(end).kind == Tok::Ident) global_lib_usings_.insert(peek(end).sym);
#endif
        if (q == -2 && more && peek(end).kind == Tok::Ident) {
            pos_ += end + 2;
            return using_declaration();
        }
        while (!accept(Tok::Semi)) next();
        return;
    }
    pos_ += end;
    SrcLoc sym_loc = peek().loc();
    u32 sym = next().sym;
    if (more) {
        next();
        using_declaration();
    } else {
        expect(Tok::Semi);
    }
    const Entry* e = lib ? lookup_q(-2, sym) : lookup_in(u32(q), sym);
#if FTLC_CUDA
    if (!e && q > 0 && ns_lib_funcs_.contains(u64(q) << 32 | sym)) {
        if (depth() > 0) return void(lib_usings_.push_back({depth(), sym}));
        if (!cur_ns_) return use_lib_name(sym);
        lib = true, e = lookup_q(-2, sym);
    }
    if (e && q > 0 && ns_used_lib_at_.contains(u64(q) << 32 | sym)) {
        if (depth() > 0) lib_usings_.push_back({depth(), sym});
        else if (!cur_ns_) use_lib_name(sym);
        else if (const u64 place = u64(cur_ns_) << 32 | sym; ns_used_lib_at_.insert(place).second)
            unit_edit(UnitEdit::NsUsedAt, 0, nullptr, place, sym_loc);
    }
    if (q == 0 && cur_ns_ && depth() == 0 && cxx() && e && e->rt && e->kind == EntryKind::Template
        && !static_cast<TemplateDef*>(e->p)->is_class)
        lib = true;
#endif
    if (lib && cxx() && !in_runtime()
        && (e ? e->kind == EntryKind::Func || e->kind == EntryKind::Template : builtin_name(sym)))
    {
        if (ns_used_lib_.try_emplace(ns_mangle(sym), sym).second) unit_edit(UnitEdit::NsUsed, ns_mangle(sym), nullptr, 0, sym_loc);
        if (ns_used_lib_at_.insert(u64(cur_ns_) << 32 | sym).second)
            unit_edit(UnitEdit::NsUsedAt, 0, nullptr, u64(cur_ns_) << 32 | sym, sym_loc);
    }
    if (lib && (!e || e->kind == EntryKind::Func)) {
        if (e) {
            if (ns_lib_funcs_.insert(u64(cur_ns_) << 32 | sym).second)
                unit_edit(UnitEdit::NsLibFunc, 0, nullptr, u64(cur_ns_) << 32 | sym, sym_loc);
            forget_all_lookups();
            if (sym >= ns_lib_syms_.size()) ns_lib_syms_.resize(sym + 64, 0);
            ns_lib_syms_[sym] = 1;
            const Entry* own = lookup(sym);
            if (own && own->kind == EntryKind::Template && own->ns == cur_ns_ && own->depth == depth()
                && !static_cast<TemplateDef*>(own->p)->is_class && !static_cast<TemplateDef*>(own->p)->plain)
                static_cast<TemplateDef*>(own->p)->plain = static_cast<Func*>(e->p);
        }
        return;
    }
    if (!e && is_concept_sym(sym)) {
        ConceptDef* c = concept_defs_[sym];
        while (c->other && ns_effective(c->ns) != ns_effective(u32(q))) c = c->other;
        if (ns_effective(c->ns) == ns_effective(cur_ns_)) return;
        ConceptDef* alias = arena().make<ConceptDef>(*c);
        alias->ns = cur_ns_;
        add_concept(sym, alias);
        return;
    }
    if (!e)
        fatal(sym_loc, "'{}{}' has not been declared", ns_prefix(u32(q)),
              interner().name(sym));
    merge(sym, e, sym_loc);
}

bool Parser::defer_runtime_decl() {
    auto plain = [&](Tok t) {
        return t == Tok::Ident || t == Tok::Star || (t >= Tok::KwInt && t <= Tok::KwVolatile);
    };
    auto known_struct = [&](usize at) {
        return toks_[at].kind == Tok::KwStruct && toks_[at + 1].kind == Tok::Ident
            && tags_.contains(toks_[at + 1].sym);
    };
    usize k = pos_;
    while ((plain(toks_[k].kind) && !(toks_[k].kind == Tok::Ident && toks_[k].sym == S_union)) || known_struct(k)) ++k;
    if (k < pos_ + 2 || toks_[k - 1].kind != Tok::Ident) return false;
    u32 name = toks_[k - 1].sym;
    if (toks_[k].kind == Tok::LBrack) return defer_runtime_table(name, k);
    if (toks_[k].kind != Tok::LParen) return false;
    StringView n = interner().name(name);
    if (n.starts_with("__attribute") || n.starts_with("__asm") || n == "asm" || n.starts_with("__typeof")
        || n == "typeof" || n == "_Alignas" || n == "alignas" || n == "__declspec" || n == "_Static_assert"
        || n == "static_assert" || n == "__extension__" || n == "operator")
        return false;
    if (!pending(name) && name < table_.size() && !table_[name].empty()) return false;
    for (int d = 0;; ++k) {
        const Token& t = toks_[k];
        switch (t.kind) {
            case Tok::LParen: ++d; continue;
            case Tok::RParen:
                if (--d == 0) break;
                continue;
            case Tok::Ident:
                if (t.sym == S_union) return false;
                continue;
            case Tok::KwStruct:
                if (!known_struct(k)) return false;
                continue;
            case Tok::Eof:
            case Tok::LBrace:
            case Tok::RBrace:
            case Tok::Semi:
            case Tok::KwEnum:
            case Tok::KwClass: return false;
            default: continue;
        }
        break;
    }
    ++k;
    if (toks_[k].kind == Tok::LBrace) {
        k = closer(k);
        if (toks_[k].kind == Tok::Eof) return false;
    } else if (toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::LazyBody)
        return false;
    defer_decl(name, k + 1);
    return true;
}

void Parser::defer_decl(u32 name, usize end) {
    if (name >= decl_pending_.size()) decl_pending_.resize(max<usize>(name + 1, table_.size()));
    if (name >= decl_at_.size()) decl_at_.resize(decl_pending_.size(), 0);
    decl_open_ += !decl_pending_[name];
    decl_pending_[name] |= 1;
    ++pending_marks_;
    if (!decl_at_[name]) decl_at_[name] = u32(pos_ + 1);
    else decl_more_[name].push_back(pos_);
#if FTLC_CUDA
    if (pos_ >= user_start_) group_deferred_.push_back(name);
#endif
    pos_ = end;
}

#if FTLC_CUDA
void Parser::drop_group_deferred() {
    for (u32 name : exchange(group_deferred_, {})) {
        if (!(decl_pending_[name] & 1)) continue;
        if (decl_at_[name] <= user_start_) {
            erase_if(decl_more_[name], [&](usize p) { return p >= user_start_; });
            continue;
        }
        decl_at_[name] = 0;
        decl_more_.erase(name);
        decl_pending_[name] &= u8(~9);
        decl_open_ -= !decl_pending_[name];
    }
}

#endif
bool Parser::defer_runtime_table(u32 name, usize k) {
    if (pending(name) || (name < table_.size() && !table_[name].empty())) return false;
    while (toks_[k].kind == Tok::LBrack) {
        while (toks_[k].kind != Tok::RBrack) {
            Tok t = toks_[k].kind;
            if (t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace || t == Tok::KwSizeof)
                return false;
            ++k;
        }
        ++k;
    }
    if (toks_[k].kind != Tok::Assign || toks_[k + 1].kind != Tok::LBrace) return false;
    ++k;
    for (int d = 0;; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof || t == Tok::Semi) return false;
        if (t == Tok::LBrace) ++d;
        else if (t == Tok::RBrace && --d == 0) break;
    }
    if (toks_[k + 1].kind != Tok::Semi) return false;
    table_slot_[pos_] = prog_.globals.size();
    prog_.globals.push_back(nullptr);
    defer_decl(name, k + 2);
    return true;
}

bool Parser::defer_prelude_alias() {
    if (toks_[pos_].kind != Tok::KwUsing || toks_[pos_ + 1].kind != Tok::Ident || toks_[pos_ + 2].kind != Tok::Assign)
        return false;
    u32 name = toks_[pos_ + 1].sym;
    if (pending(name) || (name < table_.size() && !table_[name].empty())) return false;
    usize k = pos_ + 3;
    for (int d = 0;; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof || t == Tok::LBrace || t == Tok::RBrace || t == Tok::LazyBody || k >= user_start_) return false;
        if (t == Tok::LParen || t == Tok::LBrack) ++d;
        else if (t == Tok::RParen || t == Tok::RBrack) --d;
        else if (t == Tok::Semi && d == 0) break;
    }
    defer_decl(name, k + 1);
    return true;
}

#if FTLC_CUDA
void Parser::member_templates_named(StructDef* sd, u32 sym, Vec<TemplateDef*>& out) {
    lazy_named(sd, sym);
    for (TemplateDef* m : sd->member_templates)
        if (m->name == sym && !m->is_class) out.push_back(m);
}

void Parser::leave_out_other_files(Vec<TemplateDef*>& tds) {
    auto hidden = [&](TemplateDef* t) { return fn_hidden(t); };
    if (!in_cuda_header() || !std::ranges::all_of(tds, hidden)) erase_if(tds, hidden);
}

bool Parser::defer_prelude_function(bool header) {
    const Tok first = toks_[pos_].kind;
    bool tmpl = first == Tok::KwTemplate;
#else
bool Parser::defer_prelude_function() {
    bool tmpl = toks_[pos_].kind == Tok::KwTemplate;
#endif
    if (tmpl ? toks_[pos_ + 1].kind != Tok::Lt || toks_[pos_ + 2].kind == Tok::Gt
#if FTLC_CUDA
             : first != Tok::Ident && first != Tok::KwInline && first != Tok::KwConstexpr
                 && !(header && first == Tok::KwStatic))
#else
             : toks_[pos_].kind != Tok::Ident && toks_[pos_].kind != Tok::KwInline && toks_[pos_].kind != Tok::KwConstexpr)
#endif
        return false;
    auto stop = [](Tok t) {
        return t == Tok::Eof || t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace || t == Tok::LazyBody;
    };
    usize k = tmpl ? pos_ + 2 : pos_;
    for (int a = tmpl, d = 0; a > 0; ++k) {
        Tok t = toks_[k].kind;
        if (stop(t)) return false;
        if (t == Tok::LParen || t == Tok::LBrack) ++d;
        else if (t == Tok::RParen || t == Tok::RBrack) --d;
        else if (d == 0) a += angle_nesting(t);
    }
    if (tmpl && (toks_[k].kind == Tok::KwStruct || toks_[k].kind == Tok::KwClass) && toks_[k + 1].kind == Tok::Ident) {
        u32 cname = toks_[k + 1].sym;
        usize j = k + 2 + (toks_[k + 2].kind == Tok::Ident && toks_[k + 2].sym == S_final);
        if (toks_[j].kind != Tok::LBrace && toks_[j].kind != Tok::Colon && toks_[j].kind != Tok::Semi) return false;
        if (pending(cname) ? !(decl_pending_[cname] & 1) && cname < table_.size() && !table_[cname].empty()
                           : cname < table_.size() && !table_[cname].empty())
            return false;
        while (toks_[j].kind != Tok::LBrace && toks_[j].kind != Tok::Semi) {
            Tok t = toks_[j].kind;
            if (t == Tok::Eof || t == Tok::RBrace || t == Tok::LazyBody) return false;
            if (t == Tok::LParen) j = closer(j);
            ++j;
        }
        if (toks_[j].kind == Tok::LBrace) {
            j = closer(j);
            if (toks_[j + 1].kind != Tok::Semi) return false;
            ++j;
        }
        defer_decl(cname, j + 1);
        decl_pending_[cname] |= 8;
        return true;
    }
    static const u32 sym_decltype = interner().intern("decltype"), sym_attr = interner().intern("__attribute__");
    u32 name = 0;
    usize m = 0;
    for (int a = 0; !name; ++k) {
        Tok t = toks_[k].kind;
        if (stop(t) || t == Tok::Assign || (t == Tok::Ident && toks_[k].sym == S_operator)) return false;
        if (t == Tok::LParen || t == Tok::LBrack) {
            k = closer(k);
            continue;
        }
        a += angle_nesting(t);
        if (a != 0 || t != Tok::Ident || toks_[k + 1].kind != Tok::LParen) continue;
        u32 s = toks_[k].sym;
        Tok before = toks_[k - 1].kind;
        if (s == S_requires || s == sym_decltype || s == sym_attr || before == Tok::ColonColon || before == Tok::Tilde
            || interner().name(s).starts_with("operator"))
            continue;
        usize e = closer(k + 1);
        Tok after = toks_[e + 1].kind;
        bool req = after == Tok::Ident && toks_[e + 1].sym == S_requires;
        if (((after == Tok::Semi || after == Tok::Assign) && tmpl) || after == Tok::LBrace || after == Tok::LazyBody
            || after == Tok::KwNoexcept || after == Tok::Arrow || req)
            name = s, m = e + 1;
        else k = e;
    }
    if (pending(name) ? !(decl_pending_[name] & 1) && name < table_.size() && !table_[name].empty()
                      : name < table_.size() && !table_[name].empty())
        return false;
    for (k = m;; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof || t == Tok::RBrace || (t == Tok::Semi && !tmpl)) return false;
        if (t == Tok::Semi || t == Tok::LazyBody) break;
        if (t == Tok::LParen || t == Tok::LBrack) {
            k = closer(k);
            continue;
        }
        if (t != Tok::LBrace) continue;
        usize open = k;
        k = closer(k);
        if (toks_[k].kind == Tok::Eof) return false;
        auto is_requires = [&](usize i) {
            Tok p = toks_[i - 1].kind;
            return toks_[i].kind == Tok::Ident && toks_[i].sym == S_requires
                && ((p == Tok::Ident && toks_[i - 1].sym == S_requires) || p == Tok::AmpAmp || p == Tok::PipePipe
                    || p == Tok::LParen || p == Tok::Bang || p == Tok::Comma);
        };
        bool req_expr = is_requires(open - 1);
        if (!req_expr && toks_[open - 1].kind == Tok::RParen)
            for (usize i = open - 1, d = 0; i > m; --i) {
                if (toks_[i].kind == Tok::RParen) ++d;
                else if (toks_[i].kind == Tok::LParen && --d == 0) {
                    req_expr = is_requires(i - 1);
                    break;
                }
            }
        if (!req_expr) break;
    }
    defer_decl(name, k + 1);
    decl_pending_[name] |= 8;
    return true;
}

void Parser::declare_pending(u32 sym, int demand) {
    u8 how = decl_pending_[sym];
    if (demand == 0 || (demand == 1 && lib_prefix_ && !(how & 4))) how &= 1;
    how &= 3;
    if (!how) return;
#if FTLC_CUDA
    if (how == 3 && decl_at_[sym] > user_start_) {
        const u8 later = decl_pending_[sym] & 6;
        decl_pending_[sym] &= static_cast<u8>(~6);
        declare_pending(sym, demand);
        decl_open_ += !decl_pending_[sym];
        decl_pending_[sym] |= later;
        return declare_pending(sym, demand);
    }
#endif
    bool tmpl = how & 1 && decl_pending_[sym] & 8;
    decl_pending_[sym] &= u8(~(how | (how & 2 ? 4 : 0) | (how & 1 ? 8 : 0)));
    decl_open_ -= !decl_pending_[sym];
    if (how & 2) demand_records(sym);
    if (!(how & 1)) return;
    Vec<Pair<usize, u32>> at = {{decl_at_[sym] - 1, sym}};
    decl_at_[sym] = 0;
    if (auto it = decl_more_.find(sym); it != decl_more_.end()) {
        for (usize p : it->second) at.push_back({p, sym});
        decl_more_.erase(it);
    }
    parse_library_at(at, false, tmpl);
}

void Parser::parse_library_at(const Vec<Pair<usize, u32>>& at, bool to_next, bool proper) {
    SavedState st = save();
    int sv_decl_ns = decl_ns_;
    Type* sv_qual = qual_class_;
    bool sv_trailing = trailing_ret_, sv_noexcept = last_noexcept_, sv_user_std = in_user_std_,
         sv_noexcept_strict = last_noexcept_strict_;
    u8 sv_ret_cv = last_ret_cv_;
    Type* sv_friend = friend_class_;
    u32 sv_sym = lazy_decl_sym_;
    bool sv_force = force_global_, sv_sfinae = sfinae_, sv_sfinae_fail = sfinae_fail_, sv_pattern = in_pattern_;
    bool sv_internal = exchange(decl_internal_, false), sv_inline = exchange(decl_inline_, false);
#if FTLC_CUDA
    bool sv_user_c = exchange(user_extern_c_, false), sv_c = exchange(extern_c_, false);
#endif
    SpecAside sv_spec;
    if (spec_pending_) [[unlikely]] spec_aside(sv_spec);
    fn_ = nullptr;
    cur_class_ = body_class_ = friend_class_ = nullptr;
    this_var_ = ret_slot_ = nullptr;
    class_body_depth_ = 0;
    cur_ns_ = 0;
    no_gt_ = false;
    split_pos_ = SIZE_MAX;
    in_user_std_ = false;
#if FTLC_CUDA
    force_global_ = decl_types_lazy_ = in_type_arg_ = ref_return_ctx_ = false;
    template_text_ = sfinae_ = sfinae_fail_ = in_pattern_ = false;
#else
    force_global_ = decl_types_lazy_ = in_type_arg_ = ref_return_ctx_ = sfinae_ = sfinae_fail_ = in_pattern_ = false;
#endif
    decltype_depth_ = 0;
    no_odr_use_fn_ = nullptr;
    bool nested = depth() > 0;
    usize sv_scopes = scopes_.n;
    Vec<Vec<u32>> sv_scope_names;
    Vec<Pair<u32, Entry>> sv_locals;
    Vec<ClassFrame> sv_frames;
    Vec<Pair<u32, u32>> sv_block_usings;
    Vec<Pair<u32, const char*>> sv_range_usings;
    Vec<RangeName> sv_range_names;
    Vec<Pair<u32, u32>> sv_lib_usings;
    Vec<LocalLabel> sv_labels;
    Vec<BlockDefaults> sv_defaults;
    Vec<BlockTag> sv_tags;
    u32 sv_floor = floor_, sv_cond_body = cond_body_depth_, sv_cond_decl = cond_decl_depth_;
    bool sv_demand_reading = demand_reading_;
#if FTLC_CUDA
    Vec<LiveObj> sv_live = std::move(live_);
    live_.clear();
#endif
    if (nested && (to_next || proper)) {
        cond_body_depth_ = cond_decl_depth_ = 0;
        for (usize d = scopes_.n - 1; d >= 1; --d)
            for (u32 sym : scopes_.v[d])
                for (Vec<Entry>& stk = table_[sym]; !stk.empty() && stk.back().depth == d; stk.pop_back())
                    sv_locals.push_back({sym, stk.back()}), forget_lookup(sym);
        for (usize d = 1; d < scopes_.n; ++d) sv_scope_names.push_back(std::move(scopes_.v[d])), scopes_.v[d].clear();
        scopes_.n = 1;
        floor_ = 0;
        sv_frames.swap(class_frames_);
        sv_block_usings.swap(block_usings_);
        sv_range_usings.swap(range_usings_);
        sv_range_names.swap(range_names_);
        sv_lib_usings.swap(lib_usings_);
        sv_labels.swap(local_labels_);
        sv_defaults.swap(block_defaults_);
        sv_tags.swap(block_tags_);
        nested = false;
    } else if (nested) {
        push_floor_scope();
    }
    bool sv_cxx = prog_.cxx;
    for (usize k = 0; k < at.size(); ++k) {
        auto [p, sym] = at[k];
        pos_ = p;
#if FTLC_CUDA
        Override unit(tu_count_, p >= user_start_ && view_filter_ ? usize{unit_of(p)} : tu_count_);
        lazy_decl_sym_ = p >= user_start_ ? 0 : sym ? sym : declared_operator(p);
#else
        lazy_decl_sym_ = sym ? sym : declared_operator(p);
#endif
        usize n = prog_.globals.size();
        if (unit_langs_) set_lang(to_next || lang_at(p));
        if (to_next) {
            demand_reading_ = true;
            usize end = k + 1 < at.size() ? at[k + 1].first : SIZE_MAX;
            while (pos_ < end && !is(Tok::Eof))
                if (!lib_attr_ahead() || !lib_fn_attributes()) top_level();
            continue;
        }
        top_level();
        auto slot = table_slot_.find(p);
        if (slot != table_slot_.end() && prog_.globals.size() == n + 1) {
            prog_.globals[slot->second] = prog_.globals.back();
            prog_.globals.pop_back();
        }
    }
    if (unit_langs_) set_lang(sv_cxx);
    if (nested) pop_scope();
#if FTLC_CUDA
    live_ = std::move(sv_live);
#endif
    if (sv_scopes > scopes_.n) {
        if (scopes_.n != 1) fatal("internal: unbalanced scopes reading library records");
        for (usize d = 1; d < sv_scopes; ++d) {
            if (d >= scopes_.v.size()) scopes_.v.emplace_back();
            scopes_.v[d] = std::move(sv_scope_names[d - 1]);
        }
        scopes_.n = sv_scopes;
        for (usize i = sv_locals.size(); i-- > 0;)
            table_[sv_locals[i].first].push_back(sv_locals[i].second), forget_lookup(sv_locals[i].first);
        class_frames_.swap(sv_frames);
        block_usings_.swap(sv_block_usings);
        range_usings_.swap(sv_range_usings);
        range_names_.swap(sv_range_names);
        lib_usings_.swap(sv_lib_usings);
        local_labels_.swap(sv_labels);
        block_defaults_.swap(sv_defaults);
        block_tags_.swap(sv_tags);
        floor_ = sv_floor;
        cond_body_depth_ = sv_cond_body;
        cond_decl_depth_ = sv_cond_decl;
    }
    lazy_decl_sym_ = sv_sym;
    force_global_ = sv_force;
    decl_internal_ = sv_internal, decl_inline_ = sv_inline;
#if FTLC_CUDA
    user_extern_c_ = sv_user_c, extern_c_ = sv_c;
#endif
    if (sv_spec.pending) [[unlikely]] spec_back(sv_spec);
    sfinae_ = sv_sfinae;
    sfinae_fail_ = sv_sfinae_fail;
    in_pattern_ = sv_pattern;
    demand_reading_ = sv_demand_reading;
    friend_class_ = sv_friend;
    last_ret_cv_ = sv_ret_cv;
    in_user_std_ = sv_user_std;
    last_noexcept_ = sv_noexcept;
    last_noexcept_strict_ = sv_noexcept_strict;
    trailing_ret_ = sv_trailing;
    qual_class_ = sv_qual;
    decl_ns_ = sv_decl_ns;
    restore(st);
}

u32 Parser::declared_operator(usize p) const {
    for (int d = 0; toks_[p].kind != Tok::Eof; ++p) {
        Tok k = toks_[p].kind;
        if (d == 0 && (k == Tok::LParen || k == Tok::LBrace || k == Tok::Semi)) return 0;
        if (k == Tok::Lt) ++d;
        else if (k == Tok::Gt) --d;
        else if (k == Tok::Shr) d -= 2;
        if (k != Tok::Ident || toks_[p].sym != S_operator) continue;
        Tok o = toks_[p + 1].kind;
        String n = "operator";
        if ((o == Tok::LParen && toks_[p + 2].kind == Tok::RParen) || (o == Tok::LBrack && toks_[p + 2].kind == Tok::RBrack))
            n += o == Tok::LParen ? "()" : "[]";
        else if (o == Tok::Le && toks_[p + 2].kind == Tok::Gt)
            n += "<=>";
        else if (o > Tok::LParen && o <= Tok::Ellipsis)
            n += token_name(o);
        else
            return 0;
        return interner().intern(n);
    }
    return 0;
}

void Parser::file_scope_asm() {
    SrcLoc loc = next().loc();
    expect(Tok::LParen);
    String text;
    while (is(Tok::StrLit)) text += lx_.strings[next().str];
    bool by_line = peek().line - loc.line == u32(std::ranges::count(text, '\n'));
    expect(Tok::RParen);
    expect(Tok::Semi);
#if FTLC_CUDA
    if (Cuda::on() && text.starts_with("# ftl stubs\n")) {
        cuda_stubs_ = true, cuda_stubs_loc_ = loc;
        return;
    }
    assemble_file_scope(std::move(text), loc, by_line);
}

UnorderedMap<StringView, const Func*> Parser::missing_c_functions() const {
    UnorderedMap<StringView, const Func*> used;
    for (const Func* f : prog_.funcs)
        if (f->referenced && !f->body && !f->runtime && (f->extern_c || f->c_linkage == 1))
            used.emplace(interner().name(f->name), f);
    return used;
}

void Parser::assemble_file_scope(String text, SrcLoc loc, bool by_line) {
#endif
    if (by_line) {
        u32 n = loc.line;
        for (StringView l : asm_split(text, '\n')) diag_set_line_text(n++, String(l));
    }
    usize bad = 0;
    if (String expanded, err = asm_expand(text, expanded, &bad); err.empty()) text = std::move(expanded);
    else fatal(SrcLoc{by_line ? loc.line + u32(bad) : loc.line, 1}, "file-scope asm: {}", err);
    for (usize i = 0, open = 0; i + 1 < text.size(); ++i) {
        if (!open && text[i] == '"' && (i == 0 || text[i - 1] != '\\')) open = 2;
        else if (open == 2 && text[i] == '"' && text[i - 1] != '\\') open = 0;
        else if (!open && text[i] == '#' && (i == 0 || text[i - 1] != '\''))
            while (i + 1 < text.size() && text[i + 1] != '\n') ++i;
        else if (!open && text[i] == '/' && text[i + 1] == '*') open = 1, text[i] = text[i + 1] = ' ', ++i;
        else if (open == 1 && text[i] == '*' && text[i + 1] == '/') open = 0, text[i] = text[i + 1] = ' ', ++i;
        else if (open == 1 && text[i] != '\n') text[i] = ' ';
    }
    usize file = asm_files_.size();
    asm_files_.emplace_back().loc = loc;
    AsmFile& af = asm_files_.back();
    auto trim = asm_trim;
    bool own_labels = text.starts_with(".ftl_assembly_file");
    af.own_labels = own_labels;
    StringSet globals, weaks, objects, functions, addressed;
    for (StringView l : asm_split(text, '\n'))
        for (StringView st : asm_split(l, ';')) {
            usize sp = (st = trim(st)).find_first_of(" \t");
            StringView d = st.substr(0, sp);
            if (sp != StringView::npos && d == ".type")
                if (Vec<StringView> a = asm_split(trim(st.substr(sp)), ','); a.size() == 2 && trim(a[1]).ends_with("object"))
                    objects.emplace(trim(a[0]));
                else if (a.size() == 2 && trim(a[1]).ends_with("function")) functions.emplace(trim(a[0]));
            if (d.starts_with("lea"))
                if (usize at = st.find("(%rip)"); at != StringView::npos)
                    addressed.emplace(trim(st.substr(sp, at - sp)));
            if (sp != StringView::npos && (d == ".globl" || d == ".global" || d == ".weak"))
                for (StringView n : asm_split(trim(st.substr(sp, st.find('#') - sp)), ','))
                    if (!trim(n).empty()) {
                        globals.emplace(trim(n));
                        if (d == ".weak") weaks.emplace(trim(n));
                    }
        }
    auto visible = [&](const String& n) {
        return !n.starts_with(".L") && (n[0] < '0' || n[0] > '9') && (!own_labels || globals.contains(n));
    };
    String name, code;
    Vec<u32>& code_lines = af.lines;
    Vec<Pair<String, usize>> block_labels;
    usize refs_from = 0;
    Vec<u8> bytes;
    u32 align = 1, pending_align = 1;
    bool blob = false;
    enum Sec : u8 { Unset, Text, Data, Skip } sec = Unset, prev = Unset, unset_as = Unset;
    bool tls = false;
    Vec<Sec> pushed;
    Vec<String> unset_labels;
    auto flush = [&] {
        if (block_labels.empty()) return name.clear(), bytes.clear(), af.data_refs.resize(refs_from);
        bool after_blob = exchange(blob, blob || !bytes.empty()) && bytes.empty();
        Var* g = nullptr;
        u32 sym = visible(name) ? interner().intern(name) : 0;
        if (sym && !unit_hidden_vars_.empty() && !lookup(sym))
            if (Var* h = unhide_var(sym)) declare(sym, EntryKind::Var, h, 0, loc);
        const Entry* e = sym ? lookup(sym) : nullptr;
        if (e && e->kind == EntryKind::Var) {
            if (after_blob)
                fatal(loc, "file-scope asm: label '{}' marks the end of the data before it: not supported by FTLC yet",
                      name);
            Var* v = static_cast<Var*>(e->p);
            if (Type* t = v->ty; t->kind == TypeKind::Array && t->count < 0 && t->base->size > 0 && !v->has_init)
                v->ty = Types::array(t->base, i64((bytes.size() + t->base->size - 1) / t->base->size));
            if (v->has_init && weaks.contains(name)) {
                name += ".weak" + std::to_string(file);
                e = nullptr;
            } else if (v->has_init && !asm_weak_vars_.erase(v)) {
                fatal(loc, "file-scope asm: multiple definition of '{}'", name);
            } else if (v->has_init) {
                v->has_init = false;
            }
        }
        if (e && e->kind == EntryKind::Var) {
            Var* v = static_cast<Var*>(e->p);
            {
                v->data() = std::move(bytes);
                v->data().resize(max<usize>(v->cdata().size(), v->ty->size));
                v->has_init = true;
                v->undefined = false;
                v->align = u16(max<u32>(v->align, align));
                g = v;
            }
        }
        if (!g) {
            bool vis = visible(name);
            Type* ty = Types::array(char_type, i64(bytes.size()));
            g = new_global(vis ? name : name + ".asm" + std::to_string(file), ty);
            if (after_blob) asm_end_labels_.push_back(g);
            asm_blobs_.insert(g);
            g->tls = tls;
            g->data() = std::move(bytes);
            g->has_init = true;
            if (align > 1) {
                Type* et = arena().make<Type>();
                *et = *char_type;
                et->align = align;
                g->ty = Types::array(et, i64(g->cdata().size()));
            }
            if (vis) declare(interner().intern(name), EntryKind::Var, g, 0, loc);
        }
        if (weaks.contains(name)) asm_weak_vars_.insert(g);
        for (auto& [l, off] : block_labels) af.data[l] = {g, off};
        for (usize k = refs_from; k < af.data_refs.size(); ++k) af.data_refs[k].in = g;
        refs_from = af.data_refs.size();
        block_labels.clear();
        name.clear();
        bytes = {};
    };
    auto quoted = [&](StringView& v) {
        String r;
        usize i = 1;
        for (; i < v.size() && v[i] != '"'; ++i) {
            char c = v[i];
            if (c == '\\' && i + 1 < v.size()) {
                c = v[++i];
                u32 n = 0;
                if (c >= '0' && c <= '7') {
                    for (usize k = 0; k < 3 && i < v.size() && v[i] >= '0' && v[i] <= '7'; ++k)
                        n = n * 8 + u32(v[i++] - '0');
                    c = char(n), --i;
                } else if (c == 'x' || c == 'X') {
                    for (char d; i + 1 < v.size() && std::isxdigit(u8(d = v[i + 1])); ++i)
                        n = n * 16 + u32(d <= '9' ? d - '0' : (d | 32) - 'a' + 10);
                    c = char(n);
                } else {
                    if (usize k = StringView("ntrbfv").find(c); k != StringView::npos) c = "\n\t\r\b\f\v"[k];
                }
            }
            r += c;
        }
        if (v.empty() || v[0] != '"' || i >= v.size())
            fatal(loc, "file-scope asm: '{}' is not a string", v);
        v.remove_prefix(i + 1);
        return r;
    };
    StringView dir_name;
    auto number = [&](StringView v) {
        i64 x = 0;
        if (!asm_number(trim(v), x))
            fatal(loc, "file-scope asm: '{}' in '{}' is not a number", trim(v),
                  dir_name);
        return u64(x);
    };
    auto size_arg = [&](StringView v) {
        u64 n = number(v);
        if (n > u64{1} << 32)
            fatal(loc, "file-scope asm: '%.*s' of %lld bytes", int(dir_name.size()), dir_name.data(), (long long)n);
        return n;
    };
    auto numbers = [&](StringView v, int width) {
        while (!(v = trim(v)).empty()) {
            usize e = v.find(',');
            StringView one = trim(v.substr(0, e));
            i64 x = 0;
            if (!asm_number(one, x)) {
                AsmFile::DataRef r{nullptr, bytes.size(), "", "", 0, width, loc.line};
                usize m = one.find('-', 1), p = one.find('+', 1);
                r.sym = String(trim(one.substr(0, min(m, p))));
                if (m < p) {
                    StringView after = one.substr(m + 1);
                    usize q = after.find_first_of("+-");
                    r.minus = String(trim(after.substr(0, q)));
                    if (q != StringView::npos) after = after.substr(q);
                    else after = {};
                    if (!after.empty() && !asm_number(after, r.addend)) number(one);
                } else if (p != StringView::npos && !asm_number(one.substr(p + 1), r.addend)) {
                    number(one);
                }
                if (r.sym.empty() || r.sym.find_first_not_of(
                        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.$") != String::npos)
                    number(one);
                af.data_refs.push_back(std::move(r));
            }
            for (int b = 0; b < width; ++b) bytes.push_back(u8(u64(x) >> (8 * b)));
            if (e == StringView::npos) break;
            v.remove_prefix(e + 1);
        }
    };
    auto text_line = [&](StringView l) {
        auto op = [&](StringView m) {
            return l.size() >= m.size() && std::equal(m.begin(), m.end(), l.begin(), [](char a, char b) { return a == (b | 0x20); });
        };
        af.indirect |= (op("call") || op("jmp")) && l.contains('*');
        code += l, code += '\n';
        code_lines.push_back(loc.line);
    };
    auto data_label = [&](const String& l) {
        if (!name.empty() && bytes.empty() && visible(l)) {
            if (visible(name) && !globals.contains(l)) {
                block_labels.push_back({l, 0});
                return;
            }
            if (visible(name))
                fatal(loc, "file-scope asm: labels '{}' and '{}' name one address: not supported by FTLC yet",
                      name, l);
            name = l;
        } else if (name.empty() || visible(l)) {
            flush();
            name = l;
            align = pending_align;
            pending_align = 1;
        }
        block_labels.push_back({l, bytes.size()});
    };
    auto is_data = [](StringView d) {
        return asm_data_width(d) || d == ".zero" || d == ".space" || d == ".skip" || d == ".ascii" || d == ".asciz"
            || d == ".string" || d == ".incbin" || d == ".fill" || d == ".comm" || d == ".lcomm" || d == ".double" || d == ".float";
    };
    String code_object;
    u32 code_align_seen = 1;
    auto end_code_object = [&] {
        flush();
        sec = Text, code_object.clear();
    };
    Vec<String> init_parts;
    bool in_init = false;
    auto set_section = [&](Sec s) {
        flush();
        if (exchange(in_init, false)) text_line("addq $8, %rsp"), text_line("ret");
        prev = sec, sec = s, unset_as = Unset, tls = false;
    };
    StringView all(text);
    for (usize counted = 0; !all.empty();) {
        if (by_line)
            for (usize at = usize(all.data() - text.data()); counted < at; ++counted)
                loc.line += text[counted] == '\n';
        usize e = 0, cut = StringView::npos;
        for (bool quote = false; e < all.size() && all[e] != '\n'; ++e) {
            if (all[e] == '\'' && !quote && cut == StringView::npos && e + 1 < all.size()) {
                e += e + 2 < all.size() && all[e + 2] == '\'' ? 2 : 1;
                continue;
            }
            if (all[e] == ';' && !quote && cut == StringView::npos) break;
            if (quote && all[e] == '\\' && e + 1 < all.size() && all[e + 1] != '\n') ++e;
            else if (all[e] == '"' && cut == StringView::npos && (quote || e == 0 || all[e - 1] != '\\')) quote = !quote;
            else if (all[e] == '#' && !quote && cut == StringView::npos && (e == 0 || all[e - 1] != '\'')) cut = e;
        }
        StringView line = trim(all.substr(0, min(e, cut)));
        all = e == all.size() ? StringView() : all.substr(e + 1);
        if (line.empty()) continue;
        static constexpr StringView label_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.$";
    for (const AsmFile::DataRef& r : af.data_refs) addressed.insert(r.sym);
    asm_code_addrs_ |= any_of(addressed, [&](const String& n) { return functions.contains(n); });
        for (usize c; (c = line.find(':')) > 0 && c != StringView::npos
                      && line.substr(0, c).find_first_not_of(label_chars) == StringView::npos;
             line = trim(line.substr(c + 1))) {
            String l(line.substr(0, c));
            if (!code_object.empty() && !l.starts_with(".L") && !objects.contains(l)) end_code_object();
            if (sec == Unset) {
                if (unset_as != Unset && (l[0] < '0' || l[0] > '9') && !l.starts_with(".L")) flush(), unset_as = Unset;
                if (unset_as == Unset) unset_labels.push_back(l);
                else if (unset_as == Text) text_line(l + ":");
                else data_label(l);
            } else if (sec == Text && code_object.empty() && objects.contains(l) && globals.contains(l)) {
                sec = Data, code_object = l, pending_align = max(pending_align, code_align_seen);
                data_label(l);
            } else if (sec == Text) {
                text_line(l + ":");
            } else if (sec == Data) {
                data_label(l);
            }
        }
        if (line.empty()) continue;
        usize sp = line.find_first_of(" \t");
        StringView dir = line.substr(0, sp), arg = sp == StringView::npos ? StringView() : trim(line.substr(sp));
        dir_name = dir;
        bool of_code = !code_object.empty() && !is_data(dir) && dir != ".align" && dir != ".balign" && dir != ".p2align";
        if (of_code && (dir[0] != '.' || dir == ".size" || dir == ".text" || dir.ends_with("section") || dir == ".previous"))
            end_code_object();
        if (dir == ".text") {
            set_section(Text);
            continue;
        }
        if (dir == ".data" || dir == ".rodata" || dir == ".bss") {
            set_section(Data);
            continue;
        }
        if (dir == ".section" || dir == ".pushsection") {
            if (dir == ".pushsection") pushed.push_back(sec);
            StringView sn = trim(arg.substr(0, arg.find(',')));
            usize quote = arg.find('"');
            StringView flags = quote != StringView::npos ? arg.substr(quote) : StringView();
            flags = flags.substr(0, flags.find('"', 1));
            auto defines_label = [&](StringView b) {
                for (usize at = 0, e; at < b.size(); at = e + 1) {
                    e = min(b.find('\n', at), b.size());
                    StringView l = trim(b.substr(at, e - at));
                    if (usize c = l.find(':'); c > 0 && c != StringView::npos
                        && l.substr(0, c).find_first_not_of(label_chars) == StringView::npos)
                        return true;
                }
                return false;
            };
            set_section(sn.starts_with(".note") || sn.starts_with(".comment") || sn.starts_with(".debug") || sn.starts_with(".eh_frame")
                                || (sn.starts_with(".gnu") && !sn.starts_with(".gnu.linkonce"))
                                || (sn == ".discard" && !defines_label(all.substr(0, all.find(".popsection"))))
                            ? Skip
                        : sn.starts_with(".text") || flags.contains('x') ? Text : Data);
            tls = sn.starts_with(".tdata") || sn.starts_with(".tbss") || flags.contains('T');
            if (sn == ".init") {
                sec = Text, in_init = true;
                init_parts.push_back("__ftl_asm_init" + std::to_string(file) + "_" + std::to_string(init_parts.size()));
                globals.insert(init_parts.back());
                text_line(init_parts.back() + ":");
                text_line("subq $8, %rsp");
            }
            continue;
        }
        if (dir == ".previous" || dir == ".popsection") {
            Sec to = dir == ".previous" ? prev : pushed.empty() ? Text : pushed.back();
            if (dir == ".popsection" && !pushed.empty()) pushed.pop_back();
            set_section(to);
            continue;
        }
        if (dir == ".end") break;
        if (dir == ".intel_syntax") fatal_unsupported(loc, Unsupported::intel_syntax);
        if (dir == ".ftl_assembly_file" || dir == ".global" || dir == ".globl" || dir == ".type" || dir == ".size"
            || dir == ".local" || dir == ".symver" || dir.starts_with(".cfi_") || dir == ".file" || dir == ".loc"
            || dir == ".ident" || dir == ".hidden" || dir == ".internal" || dir == ".protected" || dir == ".weak"
            || dir == ".extern" || dir == ".att_syntax" || dir == ".code64" || sec == Skip) {
            continue;
        }
        bool aligning = dir == ".balign" || dir == ".p2align" || dir == ".align";
        if (sec == Unset && unset_as == Unset && !(aligning && unset_labels.empty())) {
            unset_as = is_data(dir) || aligning ? Data : Text;
            for (const String& l : exchange(unset_labels, {}))
                if (unset_as == Text) text_line(l + ":");
                else data_label(l);
        }
        Sec now = sec == Unset ? unset_as : sec;
        bool code_bytes = now == Text && is_data(dir) && !asm_data_width(dir) && dir != ".incbin" && dir != ".comm"
                       && dir != ".lcomm";
        if (now == Text && aligning) {
            i64 n = 0;
            if (asm_number(trim(arg.substr(0, arg.find(','))), n) && n >= 0)
                code_align_seen = dir == ".p2align" ? 1u << min<i64>(n, 12) : u32(min<i64>(max<i64>(n, 1), 4096));
        } else if (now == Text) {
            code_align_seen = 1;
        }
        if (now == Text && !code_bytes && dir != ".comm" && dir != ".lcomm") {
            if (dir == ".incbin")
                fatal(loc, "file-scope asm: '{}' in a code section is not supported by FTLC yet", dir);
            text_line(line);
            continue;
        }
        if (now == Data && name.empty() && is_data(dir)) name = ".Lunnamed", align = pending_align;
        Vec<u8> data_bytes = code_bytes ? exchange(bytes, {}) : Vec<u8>{};
        if (aligning) {
            Vec<StringView> f = asm_split(arg, ',');
            u64 n = number(f[0]);
            if (dir != ".p2align" && (n & (n - 1)))
                fatal(loc, "file-scope asm: alignment not a power of 2 in '{}'", line);
            u32 a = dir == ".p2align" ? u32{1} << min<u64>(n, 12) : max<u32>(u32(n), 1);
            if (name.empty() || !bytes.empty()) {
                if (!name.empty()) {
                    u8 fill = f.size() > 1 && !trim(f[1]).empty() ? u8(number(f[1])) : 0;
                    i64 most = f.size() > 2 && !trim(f[2]).empty() ? i64(number(f[2])) : 0;
                    if (most <= 0 || i64(-bytes.size() & (a - 1)) <= most)
                        while (bytes.size() % a) bytes.push_back(fill);
                    align = max(align, a);
                } else {
                    pending_align = max(pending_align, a);
                }
            } else {
                align = max(align, a);
            }
        } else if (dir == ".comm" || dir == ".lcomm") {
            Vec<StringView> a = asm_split(arg, ',');
            if (a.size() < 2)
                fatal(loc, "file-scope asm: '{}' needs a name and a size", dir);
            flush();
            name = String(trim(a[0]));
            if (dir == ".comm") globals.insert(name);
            align = a.size() > 2 ? max<u32>(u32(number(a[2])), 1) : 1;
            block_labels.push_back({name, 0});
            bytes.resize(size_arg(a[1]));
            flush();
        } else if (dir == ".incbin") {
            String path = quoted(arg);
            int fd = ::open(path.c_str(), O_RDONLY | O_CLOEXEC | O_NONBLOCK);
            struct stat st = {};
            if (fd < 0 || ::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode))
                fatal(loc, "asm .incbin: cannot read '{}': {}", path,
                      fd < 0 ? std::strerror(errno) : S_ISDIR(st.st_mode) ? "it is a directory" : "not a regular file");
            String stamp = Track::read_stamp(st);
            usize from = bytes.size(), n = from;
            bytes.resize(from + usize(st.st_size));
            for (ssize_t k; n < bytes.size() && (k = ::read(fd, bytes.data() + n, bytes.size() - n)) != 0;)
                if (k > 0) n += usize(k);
                else if (errno != EINTR) fatal(loc, "asm .incbin: cannot read '{}': {}", path, std::strerror(errno));
            ::close(fd);
            bytes.resize(n);
#if FTLC_CUDA
            Track::other_inputs = true;
#endif
            if (Track::on())
                Track::read(path, StringView(reinterpret_cast<const char*>(bytes.data()) + from, n - from), stamp);
            Vec<StringView> sc = asm_split(trim(arg), ',');
            u64 skip = sc.size() > 1 ? number(sc[1]) : 0, count = sc.size() > 2 ? number(sc[2]) : 0;
            if (skip <= n - from && count == 0) count = n - from - skip;
            if (skip > n - from || count > n - from - skip)
                fatal(loc, "asm .incbin: skip or count beyond the end of '{}'", path);
            bytes.erase(bytes.begin() + from, bytes.begin() + (from + skip));
            bytes.resize(from + count);
        } else if (dir == ".double" || dir == ".float") {
            for (StringView v : asm_split(arg, ',')) {
                String s(trim(v));
                char* end = nullptr;
                f64 x = std::strtod(s.c_str(), &end);
                if (s.empty() || *end) number(v);
                f32 y = f32(x);
                const u8* p = dir == ".double" ? reinterpret_cast<const u8*>(&x) : reinterpret_cast<const u8*>(&y);
                bytes.insert(bytes.end(), p, p + (dir == ".double" ? 8 : 4));
            }
        } else if (int width = asm_data_width(dir)) {
            numbers(arg, width);
        } else if (dir == ".zero" || dir == ".space" || dir == ".skip" || dir == ".fill") {
            Vec<StringView> a = asm_split(arg, ',');
            bool fill = dir == ".fill";
            u64 n = size_arg(a[0]), size = fill && a.size() > 1 ? min<u64>(number(a[1]), 8) : 1;
            u64 v = a.size() > (fill ? 2u : 1u) ? number(a[fill ? 2 : 1]) : 0;
            for (u64 k = 0; k < n; ++k)
                for (u64 b = 0; b < size; ++b) bytes.push_back(u8(v >> (8 * b)));
        } else if (dir == ".ascii" || dir == ".asciz" || dir == ".string") {
            for (StringView rest = arg;;) {
                String str = quoted(rest);
                bytes.insert(bytes.end(), str.begin(), str.end());
                if (dir != ".ascii") bytes.push_back(0);
                if ((rest = trim(rest)).empty()) break;
                if (rest[0] != ',')
                    fatal(loc, "file-scope asm: '{}' after a string", rest);
                rest = trim(rest.substr(1));
            }
        } else {
            fatal(loc, "file-scope asm directive '{}' is not supported by FTLC yet", dir);
        }
        if (code_bytes) {
            String b = ".byte ";
            for (u8 x : bytes) b += std::to_string(x) + ",";
            if (!bytes.empty()) b.pop_back(), text_line(b);
            bytes = std::move(data_bytes);
        }
    }
    set_section(sec);
    for (const String& l : unset_labels) text_line(l + ":");
    for (const String& l : init_parts) {
        Func* f = internal_func(interner().intern(l), void_type, {});
        f->loc = loc, f->referenced = true;
        init_fns_.push_back({f, false, 0});
    }
    if (code_lines.empty()) return;
    if constexpr (!target_is_x64)
        fatal(loc, "file-scope asm functions for target {} are not supported by FTLC yet", target_name());
    String out;
    Vec<Pair<String, usize>> labels;
    usize code_align = 1, failed = 0;
    if (String err = assemble_att(code, out, &af.ext, &labels, &code_align, &failed); !err.empty())
        fatal(SrcLoc{code_lines[min(failed, code_lines.size() - 1)], 1},
              "cannot assemble this file-scope asm: {}", err);
    out += "\x0F\x0B";
    lx_.strings.push_back(std::move(out));
    af.code = lx_.strings.size() - 1;
    af.host = arena().make<Func>();
    af.host->name = interner().intern("__ftl_asm_code" + std::to_string(file));
    af.host->ty = func(void_type, {}, false);
    af.host->loc = loc;
    prog_.funcs.push_back(af.host);
    if (code_align > 16) prog_.fn_align[af.host] = u32(code_align);
    for (const auto& [l, pos] : labels)
        if (visible(l)) {
            u32 s = interner().intern(l);
            auto [it, fresh] = asm_funcs_.try_emplace(s, file, pos);
            if (fresh) prog_.asm_defs.push_back(s);
            bool weak = weaks.contains(l);
            if (!fresh && !weak) {
                if (!asm_weak_.erase(s)) fatal(loc, "file-scope asm: multiple definition of '{}'", l);
                it->second = {file, pos};
            }
            if (fresh && weak) asm_weak_.insert(s);
        }
}

bool Parser::import_std() {
    bool import = is_ident(sym_import_kw_);
    if (!import && !is_ident(sym_export_) && !is_ident(sym_module_)) return false;
    if (lookup(peek().sym)) return false;
    Tok k = peek(1).kind;
    if (import && k == Tok::Ident && peek(1).sym == S_std) {
        usize n = peek(2).kind == Tok::Dot && is_ident(sym_compat_, 3) ? 4 : 2;
        if (peek(n).kind == Tok::Semi) {
            pos_ += n + 1;
            return true;
        }
    }
    bool name_next = k == Tok::Ident || k == Tok::Colon;
    if (import ? !name_next && k != Tok::Lt && k != Tok::StrLit : is_ident(sym_module_) && !name_next && k != Tok::Semi) return false;
    fatal_unsupported(peek().loc(), Unsupported::modules);
}

bool Parser::import_decl() {
    if (peek(1).kind != Tok::LParen) return false;
    SrcLoc at = peek().loc();
    if (!cxx()) fatal(at, "'__import' is C++ only");
    if (class_body_depth_) fatal(at, "'__import' can only appear at namespace scope");
    if (peek().sym == sym_import_)
        fatal(at, "'__import' takes one string literal: the file's path");
    pos_ += 2;
    if (!is(Tok::StrLit)) fatal(peek().loc(), "'__import' takes one string literal: the file's path");
    while (is(Tok::StrLit)) next();
    expect(Tok::RParen);
    expect(Tok::Semi);
    return true;
}

int Parser::namespace_alias_target() {
    accept(Tok::ColonColon);
    usize end;
    int target = qual_chain(0, &end);
    const Entry* t = nullptr;
    if (end == 0 || !is(Tok::Ident)) {
        t = is(Tok::Ident) ? lookup(peek().sym) : nullptr;
    } else {
        pos_ += end;
        t = lookup_q(target, peek().sym);
    }
    while (!accept(Tok::Semi)) next();
    return t && t->kind == EntryKind::Namespace ? int(t->value) : -1;
}

bool Parser::guide_decl(TemplateDef* td) {
    usize off = !is_ident(S_explicit) ? 0 : peek(1).kind == Tok::LParen ? closer(pos_ + 1) - pos_ + 1 : 1;
    bool expl = off == 1;
    if (!cxx() || peek(off).kind != Tok::Ident || peek(off + 1).kind != Tok::LParen) return false;
    usize k = closer(pos_ + 1 + off);
    const Entry* e = toks_[k + 1].kind == Tok::Arrow ? lookup(peek(off).sym) : nullptr;
    if (!e || e->kind != EntryKind::Template || !static_cast<TemplateDef*>(e->p)->is_class) return false;
    pos_ += off;
    TemplateDef* g = td ? td : arena().make<TemplateDef>();
    if (!td) g->ns = cur_ns_, g->owner = static_cast<TemplateDef*>(e->p)->owner;
    g->name = peek().sym;
    g->is_ctor = true;
    g->always_explicit = expl;
    g->pos = pos_;
    g->guide_ret = k + 2;
    add_guide(static_cast<TemplateDef*>(e->p), g);
    while (!is(Tok::Semi) && !is(Tok::Eof)) next();
    next();
    return true;
}

[[gnu::noinline]] Type* Parser::alias_named_ctor(usize k) {
    if (peek(k + 2).kind != Tok::Ident || peek(k + 3).kind != Tok::LParen || peek(k).sym == peek(k + 2).sym)
        return nullptr;
    const Entry* e = lookup(peek(k).sym);
    if (!e || e->kind != EntryKind::Type) return nullptr;
    Type* cls = static_cast<Type*>(e->p);
    if (!cls->is_struct() || !cls->sd || !cls->sd->tmpl || cls->sd->tmpl->name != peek(k + 2).sym) return nullptr;
    complete_lazy(cls);
    pos_ += k + 3;
    return cls;
}

[[gnu::noinline]] bool Parser::member_type_access() {
    usize j = pos_, last = 0, quals = 0;
    for (; toks_[j].kind != Tok::Eof && toks_[j].kind != Tok::Semi && toks_[j].kind != Tok::Assign
           && toks_[j].kind != Tok::LBrace && toks_[j].kind != Tok::LParen; ++j)
        if (toks_[j].kind == Tok::ColonColon) last = j, ++quals;
    if (quals > 1 && last > pos_ + 1 && toks_[last - 1].kind == Tok::Ident && toks_[last - 2].kind != Tok::ColonColon)
        if (const Entry* e = lookup(toks_[last - 1].sym); e && e->kind == EntryKind::Type)
            if (Type* c = static_cast<Type*>(e->p); c->is_struct() && c->sd) {
                derive_access_.push_back({pos_, last, c->sd});
                return true;
            }
    return false;
}

void Parser::top_level() {
    struct NsRestore {
        Parser* p;
        u32 ns;
        ~NsRestore() {
            p->cur_ns_ = ns;
            p->decl_ns_ = -1;
        }
    } ns_restore{this, cur_ns_};
    struct RangeRecord {
        Parser* p;
        usize start;
        bool on;
        ~RangeRecord() {
            if (!on || p->pos_ <= start) return;
            p->decl_ranges_.push_back({start, p->pos_, p->decl_seq_});
            p->first_pass_end_ = p->pos_;
        }
    } range_record{this, pos_,
                   cxx() && depth() == 0 && class_body_depth_ == 0 && pos_ >= first_pass_end_ && !in_runtime()
                       && !is(Tok::KwNamespace) && !(is(Tok::KwInline) && peek(1).kind == Tok::KwNamespace)
                       && !(is(Tok::KwExtern) && peek(1).kind == Tok::StrLit && peek(2).kind == Tok::LBrace)};
    if (pos_ < user_start_ && lib_attr_ahead()) lib_fn_attributes();
    decl_ns_ = -1;
    if (accept(Tok::Semi)) return;
    if (sym_support_mark_ && is(Tok::Ident)) [[unlikely]] {
        if (sym_derive_mark_ && peek().sym == sym_derive_mark_) {
            run_derive();
            return;
        }
        if (peek().sym == sym_support_mark_) {
            next();
            in_support_ = !in_support_;
            return;
        }
    }
    if (is(Tok::Ident) && pos_ >= user_start_) {
        u32 sym = peek().sym;
        if ((sym == sym_imported_ || sym == sym_import_) && import_decl()) return;
        if (cxx() && import_std()) return;
    }
    if ((is_ident(S_asm) || is_ident(S___asm__) || is_ident(S___asm)) && peek(1).kind == Tok::LParen
        && peek(2).kind == Tok::StrLit) {
        file_scope_asm();
        return;
    }
    struct RestoreExternC {
        Parser* p;
        bool v;
        bool on = false;
        ~RestoreExternC() {
            if (on) p->user_extern_c_ = v;
        }
    } restore_extern_c{this, user_extern_c_};
    if (cxx() && is(Tok::KwExtern) && peek(1).kind == Tok::StrLit) {
        bool saved = extern_c_, c_link = unit_langs_ && lx_.strings[peek(1).str] == "C";
        restore_extern_c.on = true;
        user_extern_c_ = lx_.strings[peek(1).str] == "C";
        pos_ += 2;
        if (accept(Tok::LBrace)) {
            if (unit_langs_) extern_c_ = c_link;
            while (!accept(Tok::RBrace)) {
                if (is(Tok::Eof)) fatal(peek().loc(), "unterminated linkage specification");
                top_level();
            }
            extern_c_ = saved;
            return;
        }
        if (unit_langs_) {
            extern_c_ = c_link;
            toks_[--pos_].kind = Tok::KwExtern;
            top_level();
            extern_c_ = saved;
            return;
        }
        if (!is(Tok::KwTypedef) && !is(Tok::KwTemplate) && !is(Tok::KwUsing) && !is(Tok::KwNamespace)
            && !is(Tok::KwExtern))
            toks_[--pos_].kind = Tok::KwExtern;
    }
    if (is(Tok::KwUsing)) {
        next();
        if (accept(Tok::KwNamespace)) {
#if FTLC_CUDA
            if (!in_runtime() && peek().kind == Tok::Ident && peek().sym == S_std && peek(1).kind == Tok::Semi) {
#else
            if (!in_runtime() && peek().kind == Tok::Ident && peek().sym == S_std)
#endif
                using_std_ = true, using_std_at_.push_back(pos_);
#if FTLC_CUDA
                if (!cur_ns_) using_std_top_.push_back(pos_), join_lib_templates(0);
            }
#endif
            using_directive();
            return;
        }
        if (peek().kind == Tok::Ident && peek(1).kind == Tok::Assign) {
            SrcLoc loc = peek().loc();
            u32 name = next().sym;
            next();
            decl_types_lazy_ = !in_runtime();
            Override naming(naming_alias_, !in_runtime() && depth() == 0);
            Type* t = alias_type();
            decl_types_lazy_ = false;
            expect(Tok::Semi);
            declare(name, EntryKind::Type, t, 0, loc);
            return;
        }
        if (cxx() && accept(Tok::KwEnum)) {
            Type* et;
            if (auto* sc = using_enum_scope(et))
                for (auto& [sym, v] : *sc) declare(sym, EntryKind::EnumConst, et, v, {});
            expect(Tok::Semi);
            return;
        }
        using_declaration();
        return;
    }
    if (cxx() && ((is(Tok::KwTemplate) && peek(1).kind != Tok::Lt) || (is(Tok::KwExtern) && peek(1).kind == Tok::KwTemplate))) {
        usize k = is(Tok::KwExtern) ? 2 : 1, n = k + 1;
        if (peek(n).kind == Tok::ColonColon) ++n;
        while (peek(n).kind == Tok::Ident && peek(n + 1).kind == Tok::ColonColon && peek(n + 2).kind == Tok::Ident) n += 2;
        if ((peek(k).kind == Tok::KwClass || peek(k).kind == Tok::KwStruct) && peek(n).kind == Tok::Ident
            && peek(n + 1).kind == Tok::Lt && !in_runtime()) {
            const Entry* e = n == k + 1 ? lookup(peek(k + 1).sym) : nullptr;
            if (n == k + 1 && (!e || e->kind != EntryKind::Template || !static_cast<TemplateDef*>(e->p)->is_class))
                fatal(peek(k + 1).loc(), "explicit instantiation of '{}', which is not a class template",
                      String(interner().name(peek(k + 1).sym)));
            if (k == 1) {
                pos_ += k + 1;
                bool sv = exchange(explicit_inst_, true);
                Type* t = type_name();
                explicit_inst_ = sv;
                complete_lazy(t);
                if (t->is_struct() && t->sd && t->sd->tmpl)
                    for (auto& [sym, g] : t->sd->statics) g->referenced = true;
                auto make = [&](auto& self, Type* c) -> void {
                    complete_lazy(c);
                    for (Func* m : c->sd->methods) {
                        if (m->cls != c || m->body || m->tmpl_inst || m->implicit || m->defaulted || m->req_unsat
                            || !deferred_constraint_holds(m))
                            continue;
#if FTLC_CUDA
#else
                        if (m->lazy) continue;
#endif
                        if (m->queued) lazy_queue_.push_back(m);
                        else use(m);
                    }
                    for (auto& [sym, n] : c->sd->nested)
                        if (n->is_struct() && n->sd && n->sd->outer == c) self(self, n);
                };
#if FTLC_CUDA
                const bool own = t->is_struct() && t->sd && t->sd->tmpl && !t->sd->tmpl->runtime;
                if (own && (unit_base_files.size() > 1 || parse_setup.main_optional)) make(make, t);
#else
                if ((unit_base_files.size() > 1 || parse_setup.main_optional) && t->is_struct() && t->sd && t->sd->tmpl) make(make, t);
#endif
            }
#if FTLC_CUDA
        } else if ((k == 1 || Cuda::one_file) && !in_runtime()) {
            pos_ += k - 1;
            auto instance = [&](Func* f) {
                const bool on_device = Cuda::side_of(f) & (Cuda::DeviceSide | Cuda::KernelSide);
                f->elsewhere = k == 2 && !f->declared_inline && f->constexpr_kind < 2 && !on_device;
                if (k == 1 && !deleted_instance(f)) use(f);
            };
            const bool several = unit_base_files.size() > 1 || parse_setup.main_optional;
            auto make_member = [&](Type* c, u32 name, Type* ty) {
                Vec<u32> path;
                if (k != 1 || !several || !enclosing_instance(c, &path)) return false;
                complete_lazy(c);
                lazy_named(c->sd, name);
                for (Func* m : c->sd->methods) {
                    const bool same_qualifiers = m->const_method == ty->fn_const && m->vol_method == ty->fn_vol
                        && m->ref_qual == ty->mref;
                    if (m->cls != c || m->method != name || !same_qualifiers || !same_visible_params(m, ty)) continue;
                    if (m->body || m->tmpl_inst || m->implicit || m->defaulted || m->req_unsat) continue;
                    if (!deferred_constraint_holds(m)) continue;
                    if (m->queued) lazy_queue_.push_back(m);
                    else use(m);
                    return true;
                }
                return false;
            };
            const usize at = pos_;
            auto class_until = [&](usize from, usize to) {
                pos_ = from;
                Type* c = decl_spec().ty;
                return pos_ == to && c->is_struct() && c->sd ? c : nullptr;
            };
            auto instance_until = [&](usize to) {
                Type* c = nullptr;
                for (usize s = at + 1; s < to && !c; ++s) {
                    if (toks_[s].kind != Tok::Ident || toks_[s + 1].kind != Tok::Lt || angle_end(s + 1) != to) continue;
                    while (toks_[s - 1].kind == Tok::ColonColon && toks_[s - 2].kind == Tok::Ident) s -= 2;
                    softly([&] { return (c = class_until(s, to)) != nullptr; });
                    break;
                }
                return c;
#else
        } else if (k == 1 && !in_runtime()) {
            auto define = [&](Func* f) {
                if (!deleted_instance(f)) use(f);
#endif
            };
            bool made = false;
            auto param_type = [&] {
                DeclSpec pd = decl_spec();
                u32 nm = 0;
                return declarator(pd, &nm, nullptr);
            };
#if FTLC_CUDA
            auto instance_by_params = [&](TemplateDef* td, usize lt) {
                pos_ = lt;
                Vec<TArg> given = parse_template_arg_list(td);
                pos_ = at + 1;
                DeclSpec ds = decl_spec();
                ThinVec<Type*> pts;
                pos_ = angle_end(lt);
                if (!is(Tok::LParen)) ++pos_;
                expect(Tok::LParen);
                if (!is(Tok::RParen) && !(is(Tok::KwVoid) && peek(1).kind == Tok::RParen))
                    for (pts.push_back(param_type()); accept(Tok::Comma);) pts.push_back(param_type());
                Type* ty = func(ds.ty, std::move(pts), false);
                deduce_spec_rest(td, given, ty);
                Func* f = given.size() == td->params.size() && !any_dependent(given)
                    ? instantiate_func(td, template_args(td, given)) : nullptr;
                return f && same_visible_params(f, ty) ? f : nullptr;
            };
#else
            usize at = pos_;
            TemplateDef* overloaded = nullptr;
            Vec<TArg> overloaded_args;
            usize ov_end = 0;
#endif
            for (usize j = pos_ + 1; toks_[j].kind != Tok::Semi && toks_[j].kind != Tok::Eof && toks_[j].kind != Tok::LParen; ++j) {
                if (toks_[j].kind == Tok::Ident && toks_[j + 1].kind == Tok::Lt && toks_[j - 1].kind == Tok::ColonColon
#if FTLC_CUDA
                    && (toks_[j - 2].kind == Tok::Ident ? several || Cuda::device() : several && k == 1))
                    if (Type* c = toks_[j - 2].kind == Tok::Ident ? qualified_class_before(j - 2)
                                                                  : instance_until(j - 1);
                        c && c->is_struct() && c->sd && (!c->sd->tmpl || toks_[j - 2].kind != Tok::Ident)) {
                        Vec<TemplateDef*> overloads;
                        member_templates_named(c->sd, toks_[j].sym, overloads);
                        if (overloads.size() != 1) break;
                        TemplateDef* mt = overloads[0];
#else
                    && toks_[j - 2].kind == Tok::Ident && (unit_base_files.size() > 1 || parse_setup.main_optional))
                    if (Type* c = qualified_class_before(j - 2); c && c->is_struct() && c->sd && !c->sd->tmpl) {
                        TemplateDef* mt = nullptr;
                        lazy_named(c->sd, toks_[j].sym);
                        for (TemplateDef* m : c->sd->member_templates)
                            if (m->name == toks_[j].sym && !m->is_class) mt = mt ? nullptr : m;
                        if (!mt) break;
#endif
                        pos_ = j + 1;
#if FTLC_CUDA
                        Vec<TArg> args;
                        Func* f = nullptr;
                        if (softly([&] { return args = template_args(mt, parse_template_arg_list(mt)), true; }))
                            f = any_dependent(args) ? nullptr : instantiate_func(mt, args);
                        else
                            softly([&] { return (f = instance_by_params(mt, j + 1)) != nullptr; });
                        if (f) instance(f), made = true;
#else
                        Vec<TArg> args = template_args(mt, parse_template_arg_list(mt));
                        if (Func* f = any_dependent(args) ? nullptr : instantiate_func(mt, args)) define(f), made = true;
#endif
                        break;
                    }
                if (toks_[j].kind != Tok::Ident || toks_[j + 1].kind != Tok::Lt) continue;
                bool qualified = toks_[j - 1].kind == Tok::ColonColon;
                usize end = 0;
                int q = qualified ? qual_chain(1, &end) : -1;
                if (qualified && (q < 0 || at + end != j)) continue;
                const Entry* e = qualified ? lookup_in(u32(q), toks_[j].sym) : lookup(toks_[j].sym);
                if (!e || e->kind != EntryKind::Template) continue;
                auto* td = static_cast<TemplateDef*>(e->p);
                if (qualified && !td->is_class) continue;
                if (td->is_var && td->var_init) {
                    pos_ = j + 1;
                    Override sf(fn_, global_init_func());
                    if (Expr* r = var_template_ref(td, toks_[j].loc()); r && r->kind == ExprKind::Var) {
                        r->var->referenced = true;
                        explicit_vtmpls_.push_back(r->var);
                    }
                    made = true;
                    break;
                }
                if (usize e = td->is_class ? angle_end(j + 1) : 0; e && toks_[e].kind == Tok::ColonColon && !made
                    && (unit_base_files.size() > 1 || parse_setup.main_optional)) {
                    bool dtor = toks_[e + 1].kind == Tok::Tilde;
                    if (toks_[e + 1 + dtor].sym != toks_[j].sym || toks_[e + 2 + dtor].kind != Tok::LParen) continue;
                    pos_ = j + 1;
                    Type* c = instantiate_class(td, template_args(td, parse_template_arg_list(td)));
                    complete_lazy(c);
                    lazy_named(c->sd, c->sd->name);
                    pos_ = e + 3 + dtor;
                    ThinVec<Type*> pts;
                    if (!is(Tok::RParen))
                        for (pts.push_back(param_type()); accept(Tok::Comma);) pts.push_back(param_type());
                    Type* ty = func(void_type, std::move(pts), false);
                    for (Func* m : c->sd->methods)
#if FTLC_CUDA
                        if (dtor ? m->method == S_dtor : m->is_ctor && same_visible_params(m, ty))
                            instance(m), made = true;
#else
                        if (dtor ? m->method == S_dtor : m->is_ctor && same_visible_params(m, ty)) define(m), made = true;
#endif
                    break;
                }
                if (td->is_class || td->is_var || td->is_alias) continue;
                int n = 0;
                for (TemplateDef* t = td; t; t = t->next) n += !t->fwd_decl || t->def;
                for (TemplateDef* t = td; t && n == 1; t = t->next)
                    if (!t->fwd_decl || t->def) td = t;
#if !FTLC_CUDA
                if (n > 1 && (unit_base_files.size() > 1 || parse_setup.main_optional))
                    softly([&] {
                        pos_ = j + 1;
                        overloaded_args = template_args(td, parse_template_arg_list(td));
                        overloaded = td;
                        ov_end = angle_end(j + 1);
                        return true;
                    });
#endif
                if (n > 1 || (n == 0 && td->next)) break;
                pos_ = j + 1;
                Vec<TArg> args;
                if (!softly([&] { return args = template_args(td, parse_template_arg_list(td)), true; })) {
#if FTLC_CUDA
                    Func* f = instance_by_params(td, j + 1);
                    if (!f)
#else
                    pos_ = j + 1;
                    Vec<TArg> given = parse_template_arg_list(td);
                    pos_ = at + 1;
                    DeclSpec ds = decl_spec();
                    ThinVec<Type*> pts;
                    pos_ = angle_end(j + 1);
                    if (!is(Tok::LParen)) ++pos_;
                    expect(Tok::LParen);
                    if (!is(Tok::RParen) && !(is(Tok::KwVoid) && peek(1).kind == Tok::RParen))
                        for (pts.push_back(param_type()); accept(Tok::Comma);) pts.push_back(param_type());
                    Type* ty = func(ds.ty, std::move(pts), false);
                    deduce_spec_rest(td, given, ty);
                    Func* f = given.size() == td->params.size() && !any_dependent(given)
                        ? instantiate_func(td, template_args(td, given)) : nullptr;
                    if (!f || !same_visible_params(f, ty))
#endif
                        fatal(toks_[j].loc(), "explicit instantiation of '{}' does not match any declaration",
                              String(interner().name(td->name)));
#if FTLC_CUDA
                    instance(f);
#else
                    define(f);
#endif
                    pos_ = at;
                    while (!is(Tok::Semi) && !is(Tok::Eof)) next();
                    made = true;
                    break;
                }
#if FTLC_CUDA
                if (Func* f = any_dependent(args) ? nullptr : instantiate_func(td, args)) instance(f);
#else
                if (Func* f = any_dependent(args) ? nullptr : instantiate_func(td, args)) define(f);
#endif
                made = true;
                break;
            }
#if FTLC_CUDA
            usize ctor_at = at + 1, class_at = 0;
            while (!made) {
                if (toks_[ctor_at].kind == Tok::ColonColon) ++ctor_at;
                const usize end = toks_[ctor_at + 1].kind == Tok::Lt ? angle_end(ctor_at + 1) : ctor_at + 1;
                if (toks_[ctor_at].kind != Tok::Ident || !end || toks_[end].kind != Tok::ColonColon) break;
                class_at = ctor_at, ctor_at = end + 1;
            }
            Type *ctor_type = nullptr, *c = nullptr;
            if (class_at && toks_[ctor_at].kind == Tok::Ident && toks_[ctor_at].sym == toks_[class_at].sym
                && toks_[ctor_at + 1].kind == Tok::LParen)
                softly([&] {
                    pos_ = at + 1, qual_class_ = nullptr;
                    DeclSpec ds;
                    ds.ty = void_type;
                    u32 name = 0;
                    Vec<Var*> ps;
                    ctor_type = declarator(ds, &name, &ps);
                    c = exchange(qual_class_, nullptr);
                    return true;
                });
            if (c && c->is_struct() && ctor_type->kind == TypeKind::Func) {
#else
            if (const Entry* ce = !made && toks_[at + 1].kind == Tok::Ident && toks_[at + 2].kind == Tok::ColonColon
                    && toks_[at + 3].kind == Tok::Ident && toks_[at + 3].sym == toks_[at + 1].sym
                    && toks_[at + 4].kind == Tok::LParen ? lookup(toks_[at + 1].sym) : nullptr;
                ce && ce->kind == EntryKind::Type && static_cast<Type*>(ce->p)->is_struct()) {
                Type* c = static_cast<Type*>(ce->p);
#endif
                complete_lazy(c);
                lazy_named(c->sd, c->sd->name);
#if !FTLC_CUDA
                pos_ = at + 5;
                ThinVec<Type*> pts;
                if (!is(Tok::RParen))
                    for (pts.push_back(param_type()); accept(Tok::Comma);) pts.push_back(param_type());
                Type* ty = func(void_type, std::move(pts), false);
#endif
                for (TemplateDef* td : c->sd->member_templates) {
                    if (!td->is_ctor || made) continue;
                    Vec<TArg> got;
#if FTLC_CUDA
                    deduce_spec_rest(td, got, ctor_type);
#else
                    deduce_spec_rest(td, got, ty);
#endif
                    if (got.size() != td->params.size() || any_dependent(got)) continue;
                    if (Func* f = instantiate_func(td, template_args(td, got)))
#if FTLC_CUDA
                        instance(f), made = true;
#else
                        define(f), made = true;
#endif
                }
#if FTLC_CUDA
                if (!made) made = make_member(c, c->sd->name, ctor_type);
            }
            const bool conversion = toks_[ctor_at].kind == Tok::Ident && toks_[ctor_at].sym == S_operator;
            if (!made && class_at && (toks_[ctor_at].kind == Tok::Tilde || conversion)) {
                const bool dtor = toks_[ctor_at].kind == Tok::Tilde;
                u32 name = S_dtor;
                softly([&] {
                    pos_ = at + 1, qual_class_ = nullptr;
                    Vec<Var*> ps;
                    if (!dtor) {
                        if (!(c = class_until(at + 1, ctor_at - 1))) return false;
                        pos_ = ctor_at + 1;
                        DeclSpec ds;
                        Type* to = conversion_type_id(&ds);
                        name = conversion_name(to, ds);
                        ctor_type = declarator(to, nullptr, &ps);
                        return true;
                    }
                    ctor_type = declarator(void_type, nullptr, &ps);
                    c = exchange(qual_class_, nullptr);
                    return true;
                });
                if (c && c->is_struct() && ctor_type->kind == TypeKind::Func) made = make_member(c, name, ctor_type);
#endif
            }
#if FTLC_CUDA
            if (!made && (several || Cuda::device())) {
#else
            if (!made && (unit_base_files.size() > 1 || parse_setup.main_optional)) {
#endif
                pos_ = at + 1;
#if FTLC_CUDA
#endif
                Vec<Pair<TemplateDef*, Vec<TArg>>> picks;
#if FTLC_CUDA
                Type *ty = nullptr, *member_of = nullptr;
                u32 member_name = 0;
#else
                Type* ty = nullptr;
                Func* member = nullptr;
#endif
                softly([&] {
                    DeclSpec ds = decl_spec();
                    u32 name = 0;
                    Vec<Var*> ps;
                    qual_class_ = nullptr;
#if FTLC_CUDA
                    Override pending(spec_pending_, true);
                    spec_td_ = nullptr, spec_args_.clear(), spec_tds_.clear();
#endif
                    ty = declarator(ds, &name, &ps);
#if FTLC_CUDA
                    if (ty->kind != TypeKind::Func) return false;
                    const Vec<TArg> given = std::move(spec_args_);
                    const Entry* te = name && !qual_class_ && !spec_td_ ? lookup(name) : nullptr;
                    Vec<TemplateDef*> tds = std::move(spec_tds_);
                    spec_td_ = nullptr, spec_args_.clear(), spec_tds_.clear();
                    if (Type* c = qual_class_; tds.empty() && name && c && c->is_struct() && c->sd) {
                        member_of = c, member_name = name;
                        if (!c->sd->tmpl || (k == 1 && several)) member_templates_named(c->sd, name, tds);
#else
                    const Entry* te = name && !qual_class_ && ty->kind == TypeKind::Func ? lookup(name) : nullptr;
                    Vec<TemplateDef*> tds;
                    if (Type* c = qual_class_; name && c && c->is_struct() && c->sd && !c->sd->tmpl && ty->kind == TypeKind::Func) {
                        lazy_named(c->sd, name);
                        for (TemplateDef* m : c->sd->member_templates)
                            if (m->name == name && !m->is_class) tds.push_back(m);
                    }
                    else if (name && c && c->is_struct() && c->sd && ty->kind == TypeKind::Func) {
                        complete_lazy(c);
                        lazy_named(c->sd, name);
                        for (Func* m : c->sd->methods)
                            if (m->method == name && same_visible_params(m, ty) && m->const_method == ty->fn_const) member = m;
#endif
                    }
                    qual_class_ = nullptr;
                    if (te && te->kind == EntryKind::Template)
                        for (auto* td = static_cast<TemplateDef*>(te->p); td; td = td->next) tds.push_back(td);
#if FTLC_CUDA
                    if (tds.empty()) return false;
#else
                    if (tds.empty()) return member != nullptr;
#endif
                    for (TemplateDef* td : tds) {
#if FTLC_CUDA
                        const bool only_declared = td->fwd_decl && !td->def && !(member_of && member_of->sd->tmpl);
                        if (td->is_class || td->is_var || td->is_alias || only_declared) continue;
                        if (given.size() > td->params.size() || !given_args_fit(td, given)) continue;
                        Vec<TArg> got = given;
#else
                        if (td->is_class || td->is_var || td->is_alias || (td->fwd_decl && !td->def)) continue;
                        Vec<TArg> got;
#endif
                        deduce_spec_rest(td, got, ty);
                        if (got.size() == td->params.size() && !any_dependent(got)) picks.push_back({td, std::move(got)});
                    }
                    return true;
                });
                if (picks.size() > 1 && any_of(picks, [&](auto& p) { return p.first->pattern && spec_sig_matches(p.first, p.second, ty); }))
                    erase_if(picks, [&](auto& p) { return !p.first->pattern || !spec_sig_matches(p.first, p.second, ty); });
                Func* best = nullptr;
                for (auto& [td, got] : picks)
                    if (Func* f = instantiate_func(td, template_args(td, got));
                        f && same_visible_params(f, ty) && (!best || more_specialized(f, best) > 0))
                        best = f;
#if FTLC_CUDA
                if (best) instance(best);
                else if (member_of) make_member(member_of, member_name, ty);
#else
                if (best) define(best);
                if (member) define(member);
                if (overloaded && picks.empty()) {
                    usize lp = ov_end ? ov_end : at, params = 0;
                    while (toks_[lp].kind != Tok::LParen && toks_[lp].kind != Tok::Semi && toks_[lp].kind != Tok::Eof) ++lp;
                    if (toks_[lp].kind == Tok::LParen && toks_[lp + 1].kind != Tok::RParen
                        && !(toks_[lp + 1].kind == Tok::KwVoid && toks_[lp + 2].kind == Tok::RParen))
                        for (usize k = lp + 1, d = 0; toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof; ++k) {
                            Tok t = toks_[k].kind;
                            if (d == 0 && (t == Tok::Comma || t == Tok::RParen)) ++params;
                            if (d == 0 && t == Tok::RParen) break;
                            d += t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace ? 1 : 0;
                            d -= d && (t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) ? 1 : 0;
                        }
                    Func* one = nullptr;
                    usize n = 0;
                    for (TemplateDef* td = overloaded; td && toks_[lp].kind == Tok::LParen; td = td->next)
                        if (!td->is_class && (!td->fwd_decl || td->def) && td->params.size() == overloaded_args.size()
                            && std::equal(td->params.begin(), td->params.end(), overloaded_args.begin(), arg_kind_fits))
                            if (Func* f = instantiate_func(td, overloaded_args); f && f->ty->params.size() - f->hidden == params)
                                one = f, ++n;
                    if (n == 1) define(one);
                }
#endif
            }
        }
        while (!is(Tok::Semi) && !is(Tok::Eof)) next();
        expect(Tok::Semi);
        return;
    }
    if (is(Tok::KwTemplate)) {
        note_template_at();
        template_decl();
        return;
    }
    if (cxx() && !is(Tok::KwUsing) && !is(Tok::KwNamespace) && !is(Tok::KwTypedef))
        if (TemplateDef* ab = abbreviated_template()) {
            template_decl(ab);
            return;
        }
    if (is(Tok::Ident) && guide_decl(nullptr)) return;
    if (is_ident(S_static_assert) || is_ident(S__Static_assert)) {
        static_assertion();
        return;
    }
    if (is(Tok::KwNamespace) || (is(Tok::KwInline) && peek(1).kind == Tok::KwNamespace)) {
        bool inl = accept(Tok::KwInline);
        next();
        u32 saved = cur_ns_;
        bool saved_std = in_user_std_, in_user_std = false;
#if !FTLC_CUDA
        if (!is(Tok::Ident)) {
#endif
#if FTLC_CUDA
        Vec<u32> opened_aliases;
        if (!is(Tok::Ident)) {
#endif
            bool header = tu_main_lines_ && !in_runtime() && (!in_tu_main(peek().loc()) || in_group_header(peek().loc()));
            u32 found = 0;
            for (u32 k = 1; k < nss_.size() && !found; ++k)
                if (nss_[k].sym == 0 && nss_[k].parent == cur_ns_ && (cur_ns_ || nss_[k].header == header)) found = k;
            if (!found) {
#if FTLC_CUDA
                nss_.push_back({0, cur_ns_, true, false, 0, {}, {}, toks_[pos_ - 1].loc()});
#else
                nss_.push_back({0, cur_ns_, true, false, {}, {}, toks_[pos_ - 1].loc()});
#endif
                found = u32(nss_.size() - 1);
                inline_nss_ |= cur_ns_ != 0;
            }
            if (header) nss_[found].header = true;
            cur_ns_ = found;
        }
        while (is(Tok::Ident)) {
            u32 n = next().sym;
            if (n == S_std && cur_ns_ == 0 && is(Tok::LBrace)) {
                in_user_std = true;
                break;
            }
            if (n == S_std && cur_ns_ == 0 && accept(Tok::ColonColon)) {
                in_user_std = true;
                continue;
            }
            SrcLoc name_at = toks_[pos_ - 1].loc();
            if (accept(Tok::Assign)) {
                if (std_alias(n, false) || ranges_alias(n)) return;
                int target = namespace_alias_target();
                if (target >= 0)
                    declare(n, EntryKind::Namespace, arena().make<u8>(), target, name_at);
                cur_ns_ = saved;
                return;
            }
            const Entry* e = lookup_in(cur_ns_, n);
            auto member_here = [&](u32 id) {
                for (u32 p = nss_[id].parent;; p = nss_[p].parent) {
                    if (p == cur_ns_) return true;
                    if (!p || !nss_[p].inl) return false;
                }
            };
            u32 here = 0;
            if (e && e->kind == EntryKind::Namespace && e->depth == 0 && member_here(u32(e->value)))
                here = u32(e->value);
            else if (e && e->kind == EntryKind::Namespace)
                for (u32 k = 1; k < nss_.size() && !here; ++k)
                    if (nss_[k].sym == n && member_here(k)) here = k;
            if (here) {
                cur_ns_ = here;
#if FTLC_CUDA
                for (auto [ns, alias, unit] : std_aliases_)
                    if (ns == here) opened_aliases.push_back(alias);
#endif
            } else {
                if (e && !e->rt && !e->member && e->depth == 0 && e->ns == cur_ns_ && e->kind != EntryKind::Namespace
                    && !in_runtime())
                    error(toks_[pos_ - 1].loc(), "redefinition of '{}' as a different kind of entity: a namespace",
                          interner().name(n));
                auto is_ns = [](const Entry& x) { return x.kind == EntryKind::Namespace; };
                if (n < table_.size() && any_of(table_[n], is_ns))
                    ns_dup_syms_.resize(max<usize>(ns_dup_syms_.size(), n + 1)), ns_dup_syms_[n] = true;
#if FTLC_CUDA
                nss_.push_back({n, cur_ns_, inl, false, 0, {}, {}, toks_[pos_ - 1].loc()});
                nss_.back().at = static_cast<u32>(pos_);
#else
                nss_.push_back({n, cur_ns_, inl, false, {}, {}, toks_[pos_ - 1].loc()});
#endif
                inline_nss_ |= inl;
                u32 id = u32(nss_.size() - 1);
                if ((in_user_std || in_user_std_) && cur_ns_ == 0
                    && (interner().name(n) == "ranges" || interner().name(n) == "views"))
                    std_ranges_ns_.push_back(id);
                declare(n, EntryKind::Namespace, nullptr, id, peek().loc());
                cur_ns_ = id;
            }
            if (view_filter_ && !in_runtime() && cxx()) {
                auto& v = tu_view_decls_[ns_view_key(cur_ns_)];
                Pair<u32, u32> at = {static_cast<u32>(tu_count_), read_of_line(peek().loc().line)};
                if (v.empty() || v.back() != at) v.push_back(at);
            }
            if (!accept(Tok::ColonColon)) break;
            inl = accept(Tok::KwInline);
        }
        expect(Tok::LBrace);
#if FTLC_CUDA
        for (u32 alias : opened_aliases) rename_std_alias(alias, true);
#endif
        in_user_std_ = in_user_std_ || in_user_std;
        while (!accept(Tok::RBrace)) {
            if (is(Tok::Eof)) fatal(peek().loc(), "unterminated namespace");
            if (recoverable()) guarded_top_level();
            else top_level();
        }
        cur_ns_ = saved;
        in_user_std_ = saved_std;
        return;
    }
    auto lead_spec = [&](usize k) {
        return peek(k).kind == Tok::KwInline || peek(k).kind == Tok::KwConstexpr
            || (peek(k).kind == Tok::Ident && peek(k).sym == S_consteval);
    };
    bool lead_inline = false;
    usize lead_at = pos_;
    usize nl = 0;
    for (; cxx() && lead_spec(nl); ++nl)
        lead_inline |= peek(nl).kind == Tok::KwInline;
    if (nl && peek(nl).kind == Tok::Ident && peek(nl + 1).kind == Tok::Lt) {
        const Entry* te = lookup(peek(nl).sym);
        if (te && te->kind == EntryKind::Template) {
            usize e = angle_end(pos_ + nl + 1), k = e - pos_;
            if (e && peek(k).kind == Tok::ColonColon
                && ((peek(k + 1).kind == Tok::Ident && peek(k + 1).sym == peek(nl).sym
                     && peek(k + 2).kind == Tok::LParen)
                    || peek(k + 1).kind == Tok::Tilde))
                pos_ += nl, nl = 0;
        }
    }
    if (nl && peek(nl).kind == Tok::Ident && peek(nl + 1).kind == Tok::ColonColon) {
        usize k = nl;
        while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) k += 2;
        if (k > nl
            && (peek(k).kind == Tok::Tilde
                || (peek(k).kind == Tok::Ident && peek(k).sym == peek(k - 2).sym && peek(k + 1).kind == Tok::LParen)
                || (is_ident(S_operator, k)
                    && (is_type_start(k + 1) || peek(k + 1).kind == Tok::KwBool || peek(k + 1).kind == Tok::Ident))))
            pos_ += nl;
    }
    auto conversion_out_of_class = [&](Type* cls) {
        DeclSpec cds;
        push_scope();
        enter_class_scope(cls);
        Type* to = conversion_type_id(&cds);
        pop_scope();
        u32 name = conversion_name(to, cds);
        Vec<Var*> params;
        qual_class_ = cls;
        Type* fty = declarator(to, nullptr, &params);
        qual_class_ = nullptr;
        deduced_return(cds, fty);
        out_of_class_body(cls, name, fty, params, lead_at, lead_inline);
    };
    auto ctor_out_of_class = [&](Type* cls, bool ctor) {
        Vec<Var*> params;
        qual_class_ = cls;
        Type* fty = declarator(void_type, nullptr, &params);
        qual_class_ = nullptr;
        out_of_class_body(cls, ctor ? cls->sd->name : S_dtor, fty, params, lead_at, lead_inline);
    };
    enum Special { NotSpecial, CtorAt, DtorAt, ConversionAt };
    auto special_member_at = [&](usize k, u32 cls_name) {
        if (peek(k).kind == Tok::Ident && peek(k).sym == cls_name && peek(k + 1).kind == Tok::LParen) return CtorAt;
        if (peek(k).kind == Tok::Tilde && peek(k + 1).kind == Tok::Ident && peek(k + 2).kind == Tok::LParen) return DtorAt;
        if (is_ident(S_operator, k)
            && (peek(k + 1).kind == Tok::Ident || peek(k + 1).kind == Tok::KwBool || is_type_start(k + 1)))
            return ConversionAt;
        return NotSpecial;
    };
    usize b0 = pos_ == lead_at ? nl : 0;
    TemplateDef* qual_td = nullptr;
    if (usize k = b0; cxx() && peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) {
        if (Type* cls = alias_named_ctor(k)) return ctor_out_of_class(cls, true);
        int q = -1;
        Type* qc = nullptr;
        for (; peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon; k += 2) {
            const Entry* e = qc ? nullptr : q >= 0 ? lookup_q(q, peek(k).sym) : lookup(peek(k).sym);
            if (e && e->kind == EntryKind::Namespace) q = int(e->value);
            else if (Type* c = e && e->kind == EntryKind::Type ? static_cast<Type*>(e->p)
                               : qc && qc->is_struct()     ? qc->sd->nested_named(peek(k).sym)
                                                           : nullptr;
                     c && c->is_struct())
                qc = c;
            else break;
        }
        if (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::Lt && (q >= 0 || qc)) {
            if (qc) {
                if (TemplateDef* m = nested_class_template(qc, peek(k).sym)) qual_td = m;
            } else if (const Entry* e = lookup_q(q, peek(k).sym); e && e->kind == EntryKind::Template) {
                qual_td = static_cast<TemplateDef*>(e->p);
            }
            if (qual_td) b0 = k;
        }
    }
    if (cxx() && peek(b0).kind == Tok::Ident && peek(b0 + 1).kind == Tok::Lt) {
        const Entry* te = qual_td ? nullptr : lookup(peek(b0).sym);
        if (qual_td || (te && te->kind == EntryKind::Template && !static_cast<TemplateDef*>(te->p)->is_var)) {
            usize e = angle_end(pos_ + b0 + 1), k = e - pos_;
            u32 cls_name = peek(b0).sym;
            while (e && peek(k).kind == Tok::ColonColon && peek(k + 1).kind == Tok::Ident) {
                usize after = peek(k + 2).kind == Tok::Lt ? angle_end(pos_ + k + 2) : pos_ + k + 2;
                if (!after || toks_[after].kind != Tok::ColonColon || special_member_at(k + 1, cls_name)) break;
                cls_name = peek(k + 1).sym, k = after - pos_;
            }
            if (e && peek(k).kind == Tok::ColonColon) {
                if (Special special = special_member_at(k + 1, cls_name)) {
                    TemplateDef* td = qual_td ? qual_td : static_cast<TemplateDef*>(te->p);
                    usize end = pos_ + k;
                    pos_ += b0;
                    next();
                    Type* cls = instantiate_class(td, template_args(td, parse_template_arg_list(td)));
                    expect(Tok::ColonColon);
                    while (pos_ < end) {
                        u32 nm = expect(Tok::Ident).sym;
                        TemplateDef* m = is(Tok::Lt) && cls->is_struct() ? nested_class_template(cls, nm) : nullptr;
                        if (m) cls = instantiate_class(m, template_args(m, parse_template_arg_list(m)));
                        else if (cls->is_struct()) complete_lazy(cls), cls = cls->sd->nested_named(nm);
                        if (!cls || !cls->is_struct())
                            fatal(toks_[pos_ - 1].loc(), "unknown class '{}' in qualified name",
                                  interner().name(nm));
                        expect(Tok::ColonColon);
                    }
                    if (special == ConversionAt) {
                        next();
                        return conversion_out_of_class(cls);
                    }
                    if (special == DtorAt) next();
                    next();
                    return ctor_out_of_class(cls, special == CtorAt);
                }
            }
        }
    }
    if (cxx() && peek().kind == Tok::Ident && peek(1).kind == Tok::ColonColon) {
        usize qe;
        int q = qual_chain(0, &qe);
        Type* cls = nullptr;
        usize off = 0;
        if (q >= 0 && peek(qe).kind == Tok::Ident && peek(qe + 1).kind == Tok::ColonColon) {
            const Entry* ce = lookup_in(u32(q), peek(qe).sym);
            if (ce && ce->kind == EntryKind::Type) {
                cls = static_cast<Type*>(ce->p);
                off = qe;
            }
        } else if (q < 0) {
            const Entry* ce = lookup(peek().sym);
            if (ce && ce->kind == EntryKind::Type) cls = static_cast<Type*>(ce->p);
            else if (auto it = tags_.find(peek().sym); it != tags_.end()) cls = it->second;
        }
        while (cls && cls->is_struct() && cls->sd && peek(off + 1).kind == Tok::ColonColon &&
               peek(off + 2).kind == Tok::Ident && peek(off + 3).kind == Tok::ColonColon) {
            if (peek(off + 2).sym == cls->sd->name) {
                off += 2;
                continue;
            }
            Type* in = cls->sd->nested_named(peek(off + 2).sym);
            if (!in && !cls->sd->lazy) in = base_member_type(cls, peek(off + 2).sym, 0);
            if (!in || !in->is_struct()) break;
            cls = in;
            off += 2;
        }
        Special special = cls && cls->is_class() ? special_member_at(off + 2, peek(off).sym) : NotSpecial;
        if (!special && cls && cls->is_class() && cls->sd && !cls->sd->tmpl && cls->sd->name != peek(off).sym)
            special = special_member_at(off + 2, cls->sd->name);
        if (special) {
            if (q >= 0 && off) cur_ns_ = u32(q);
            if (special == ConversionAt) {
                pos_ += off + 3;
                return conversion_out_of_class(cls);
            }
            pos_ += off + (special == CtorAt ? 3 : 4);
            return ctor_out_of_class(cls, special == CtorAt);
        }
    }
    decl_types_lazy_ = cxx() && is(Tok::KwTypedef) && !in_runtime();
    decl_ptr_lazy_ = cxx() && !in_runtime();
    usize spec_from = pos_;
    const bool program_cxx = cxx() && !in_runtime();
    bool member_of = false, names_only = false;
    if (program_cxx) [[unlikely]] {
        member_of = !is(Tok::KwTypedef) && member_type_access();
        names_only = exchange(naming_alias_, decl_types_lazy_ && depth() == 0);
    }
    DeclSpec ds = decl_spec();
    if (program_cxx) [[unlikely]] {
        naming_alias_ = names_only;
        if (member_of) derive_access_.pop_back();
    }
    decl_types_lazy_ = false;
    decl_ptr_lazy_ = false;
    if (cxx() && ds.is_auto) {
        usize at = pos_ + (is(Tok::Amp) || is(Tok::AmpAmp) ? 1 : 0);
        if (const Vec<u32>* sb = static_binding(at)) {
            Vec<u32> names = *sb;
            SrcLoc loc = toks_[at].loc();
            pos_ = spec_from;
            sb_inner_ = true;
            top_level();
            const Entry* e = lookup(interner().intern("__sb." + std::to_string(at)));
            if (!e || e->kind != EntryKind::Var) fatal(loc, "invalid structured binding declaration");
            Override sv(fn_, global_init_func());
            decl_internal_ = ds.is_static;
            bind_names(static_cast<Var*>(e->p), names, global_init_->body->list(), loc, true);
            decl_internal_ = false;
            return;
        }
    }
    u32 anon_u = anon_union_name(ds);
    if (!anon_u && accept(Tok::Semi)) return;
    for (;;) {
        u32 name;
        Vec<Var*> params;
        SrcLoc dloc = peek().loc();
        qual_class_ = nullptr;
        cur_ns_ = ns_restore.ns, decl_ns_ = -1;
        c_decl_const_ = !cxx() && c_declares_const(pos_, ds.is_const);
        Type* ty = declarator(ds, &name, &params, cxx() && !ds.is_typedef);
        if (anon_u) name = anon_decl_name_ = anon_u, anon_u = 0;
        u8 gcv = decl_cv_;
        if (cxx() && ds.is_constexpr && !ds.is_constinit && !ds.is_auto
            && (!in_runtime() || (ty->is_class() && ty->sd && ty->sd->fields.empty())) && ty->kind != TypeKind::Ref
            && ty->kind != TypeKind::Func && !(ty->is_class() && ty->sd && ty->sd->is_closure))
            gcv |= Var::obj_const;
        if (decl_ns_ >= 0) cur_ns_ = u32(decl_ns_);
        if (const Entry* e = decl_ns_ >= 0 && ty->kind != TypeKind::Func ? lookup_in(cur_ns_, name, false) : nullptr;
            e && e->kind == EntryKind::Var && e->ns != cur_ns_)
            cur_ns_ = e->ns;
        if (qual_class_ && ty->kind == TypeKind::Func) {
            Type* cls = qual_class_;
            qual_class_ = nullptr;
            out_of_class_body(cls, name, ty, params, ds.from, ds.is_inline);
            return;
        }
        if (qual_class_) {
            Type* cls = qual_class_;
            qual_class_ = nullptr;
            Var* g = nullptr;
            complete_lazy(cls);
            for (auto& [sym, v] : cls->sd->statics)
                if (sym == name) g = v;
            if (!g)
                fatal(dloc, "'{}' is not a static data member of '{}'", interner().name(name), Types::display(cls));
            if (cxx()) {
                Type *dt = ty, *mt = g->ty;
                if (Types::unqual(dt)->kind == TypeKind::Array && Types::unqual(mt)->kind == TypeKind::Array)
                    dt = Types::unqual(dt)->base, mt = Types::unqual(mt)->base;
                if (!same_type(dt, mt))
                    fatal(dloc, "redefinition of '{}' with a different type: '{}' vs '{}'",
                          String(interner().name(name)), Types::display(ty), Types::display(g->ty));
                if (g->ty->kind == TypeKind::Array && g->ty->count < 0 && ty->kind == TypeKind::Array && ty->count > 0)
                    g->ty = ty;
                if (g->ty->kind == TypeKind::Array && ty->kind == TypeKind::Array && ty->count < 0 && !g->spec_def
                    && cls->sd->tmpl)
                    g->ty = ty;
            }
            Type* sv_cls = cur_class_;
            push_scope();
            enter_class_scope(cls);
            cur_class_ = cls;
            if (!g->spec_def && cls->sd->tmpl)
                for (const LazyStatic& ls : lazy_statics_)
                    if (ls.var == g) ls.fn->body->list()[ls.index] = mk_stmt(StmtKind::Empty, g->loc);
            g->spec_def = true;
            if (cls->sd->tmpl && is(Tok::Semi) && ds.from >= 3 && toks_[ds.from - 1].kind == Tok::Gt
                && toks_[ds.from - 2].kind == Tok::Lt && toks_[ds.from - 3].kind == Tok::KwTemplate) {
                pop_scope();
                cur_class_ = sv_cls;
                next();
                return;
            }
            if (ds.is_constinit) constinit_vars_.insert(g);
            g->align = u16(max<u32>(g->align, ds.align));
            LexResult::AttrRec attrs = in_runtime() || lx_.attrs.empty() ? LexResult::AttrRec{} : attrs_in(ds.from, pos_);
            usize code = global_init_ ? global_init_->body->list().size() : 0;
            note_section(g, ds.from, pos_);
            static_member_definition(g, dloc);
            if (attrs.init_prio && global_init_)
                if (usize end = global_init_->body->list().size(); end > code) init_prio_code_.push_back({attrs.init_prio, code, end});
            pop_scope();
            cur_class_ = sv_cls;
            fn_ = nullptr;
            if (accept(Tok::Comma)) continue;
            expect(Tok::Semi);
            return;
        }
        if (ds.is_typedef) {
            if (ds.align && ds.align != ty->align && ty->kind != TypeKind::Void && ty->kind != TypeKind::Func) {
                Type* plain = ty;
                ty = aligned_type(ty, ds.align);
                typedef_aligned_[ty] = plain;
            }
            if (cxx() && in_runtime() && ty->is_integer() && !ty->chr) {
                StringView n = interner().name(name);
                if (n == "char8_t") ty = char8_type;
                else if (n == "char16_t") ty = char16_type;
                else if (n == "char32_t") ty = char32_type;
                else if (n == "wchar_t") ty = wchar_type;
            }
            declare(name, EntryKind::Type, typedef_type(ty), c_decl_const_ ? Entry::c_const_typedef : 0, dloc);
        } else if (ty->kind == TypeKind::Func) {
            bool cv = ty->fn_const || (cxx() && last_vol_qual_);
            if ((cv || ty->mref) && !in_runtime())
                fatal(dloc, "non-member function '{}' cannot have {}", String(interner().name(name)),
                      cv ? "cv-qualifier" : "ref-qualifier");
            deduced_return(ds, ty);
            bool deduced_spec = false;
            if (spec_pending_ && !spec_td_ && spec_args_.empty() && cxx()) {
                const Entry* te = nss_.size() > 1 ? lookup_in(cur_ns_, name, false) : lookup(name);
                if (te && te->kind == EntryKind::Template && !static_cast<TemplateDef*>(te->p)->is_class) {
                    for (TemplateDef* td = static_cast<TemplateDef*>(te->p); td; td = td->next)
                        if (!td->is_class) spec_tds_.push_back(td);
#if FTLC_CUDA
                    leave_out_other_files(spec_tds_);
#endif
                    for (TemplateDef* td = static_cast<TemplateDef*>(te->p); td && !spec_td_; td = td->next) {
                        Vec<TArg> got;
                        deduce_spec_rest(td, got, ty);
                        if (!got.empty() && got.size() == td->params.size()) spec_td_ = td, spec_args_ = std::move(got);
                    }
                    deduced_spec = spec_td_ && spec_tds_.size() > 1;
                }
            }
            if (spec_pending_ && spec_td_ && !spec_args_.empty() && spec_tds_.size() > 1) {
                TemplateDef* best = nullptr;
                Vec<TArg> best_args;
                Func* best_f = nullptr;
                Vec<Func*> stand_ins;
                Vec<TArg> given;
                if (!deduced_spec) given = spec_args_;
                const Vec<TemplateDef*> cands = spec_tds_;
                for (int exact = 1; exact >= 0 && !best; --exact)
                    for (TemplateDef* td : cands) {
#if FTLC_CUDA
                        if (given.size() > td->params.size() || !given_args_fit(td, given)) continue;
#else
                        if (given.size() > td->params.size()) continue;
#endif
                        Vec<Expr*> none;
                        Vec<TArg> tmp;
                        if (!td->pattern) deduce(td, none, tmp);
                        if (!td->pattern || td->pattern->kind != TypeKind::Func
                            || td->pattern->params.size() != ty->params.size())
                            continue;
                        Vec<TArg> got = given;
                        deduce_spec_rest(td, got, ty);
                        bool full = got.size() == td->params.size();
                        for (usize i = got.size(); !full && i < td->params.size() && td->params[i].dflt_pos; ++i)
                            full = i + 1 == td->params.size();
#if FTLC_CUDA
                        for (usize i = got.size(); full && i < td->params.size(); ++i)
                            full = nttp_type_ok(td, got, i);
#endif
                        if (!full || (exact && !spec_sig_matches(td, got, ty))) continue;
                        if (got.size() == td->params.size() && !check_constraints(td, got)) continue;
#if FTLC_CUDA
                        if (exact && signature_may_fail(td, &got) && !instantiate_func(td, got)) continue;
#endif
                        if (!exact) {
                            best = td, best_args = std::move(got);
                            break;
                        }
                        Func* sf = arena().make<Func>();
                        sf->ty = ty;
                        sf->inst_of = td;
                        stand_ins.push_back(sf);
                        int o = best ? more_specialized(sf, best_f) : 1;
                        if (o == 0) o = constraint_cmp(sf, best_f);
                        if (o > 0) best = td, best_args = std::move(got), best_f = sf;
                    }
                for (Func* sf : stand_ins) sf->inst_of = nullptr;
                if (best) spec_td_ = best, spec_args_ = std::move(best_args);
            }
            spec_tds_.clear();
            if (spec_pending_ && spec_td_ && !spec_args_.empty()) {
                deduce_spec_rest(spec_td_, spec_args_, ty);
                if (!in_runtime()) decl_defaults(spec_td_, spec_args_, params);
            }
            add_sret_param(ty, params, ds.ty);
            u32 decl_name = name;
            if (spec_pending_ && spec_td_ && !spec_args_.empty())
                decl_name = interner().intern(
                    String(interner().name(name)) + "<" + targ_key(template_args(spec_td_, spec_args_)) + ">"
                );
            if (cxx() && is(Tok::Assign) && is_ident(S_delete, 1)) {
                if (last_contracts_) fatal(toks_[last_contracts_].loc(), "a deleted function cannot have contract specifiers");
                pos_ += 2;
                u32 reason = delete_reason();
                if (!spec_pending_ && !in_runtime() && depth() == 0 && !lookup_in(cur_ns_, name, false)
                    && interner().name(name) != "swap") {
                    Func* f = declare_func(decl_name, ty, dloc, params);
                    if (reason) delete_reasons_[f] = reason;
                    deleted_specs_.insert(f);
                    deleted_templates_ = true;
                }
                if (!spec_pending_ && !in_runtime()) {
                    Func* d = arena().make<Func>();
                    d->name = name;
                    d->ns = cur_ns_;
                    d->ty = ty;
                    if (reason) delete_reasons_[d] = reason, d->loc = dloc;
                    deleted_fns_[name].push_back(d);
                    if (tu_main_lines_ && depth() == 0) unit_edit(UnitEdit::Deleted, name, d, 0, dloc);
                } else if (spec_pending_ && !in_runtime()) {
                    TemplateDef* td = spec_td_;
                    if (!td)
                        if (const Entry* te = lookup(name); te && te->kind == EntryKind::Template)
                            td = static_cast<TemplateDef*>(te->p);
                    if (td && !spec_args_.empty()) {
                        Func* f = declare_func(decl_name, ty, dloc, params);
                        td->func_inst[targ_key(template_args(td, spec_args_))] = f, ++td->func_epoch, forget_func_hits();
                        f->tmpl_inst = true;
                        if (reason) delete_reasons_[f] = reason;
                        deleted_specs_.insert(f);
                        deleted_templates_ = true;
                    }
                }
                spec_pending_ = false;
                spec_td_ = nullptr;
                spec_args_.clear();
                if (accept(Tok::Comma)) continue;
                expect(Tok::Semi);
                return;
            }
            if (Type* c = ty->params.empty() ? nullptr : Types::unqual(unref(ty->params[0]));
                cxx() && c && c->is_struct() && is(Tok::Assign) && peek(1).kind == Tok::KwDefault
                && (interner().name(name) == "operator==" || interner().name(name) == "operator<=>")) {
                if (!contains(befrienders_[plain_name(name)], c->sd))
                    fatal(dloc, "a defaulted comparison that is not a member must be a friend of '{}'",
                          Types::display(c));
                if (params.size() < 2)
                    fatal(dloc, "a defaulted comparison that is not a member takes two parameters, not %zu", params.size());
                defaulted_cmp(ty, nullptr, c->sd, interner().name(name));
                Func* f = declare_func(decl_name, ty, dloc, params);
                InFunc in_f(*this, f);
                Override ret_slot(ret_slot_, nullptr);
                Func* saved_label_fn = enter_body(f, params);
                declare_params(f, params);
                u8 cmp = interner().name(name) == "operator<=>" ? 2 : 1;
                Expr *l = var_ref(params[params.size() - 2], dloc), *r = var_ref(params.back(), dloc);
                f->body = block_of({defaulted_cmp_return(cmp, l, r, ty->base, dloc)}, dloc);
                pop_scope();
                label_fn_ = saved_label_fn;
                pos_ += 2;
                expect(Tok::Semi);
                return;
            }
#if FTLC_CUDA
            const bool is_static = ds.is_static
                || (spec_pending_ && spec_td_ && !spec_args_.empty() && static_template(spec_td_));
            decl_internal_ = (is_static || (cur_ns_ && !user_extern_c_ && header_unnamed(dloc))) && depth() == 0;
#else
            decl_internal_ = (ds.is_static || (cur_ns_ && header_unnamed(dloc))) && depth() == 0;
#endif
            decl_inline_ = ds.is_inline;
            Func* f;
            {
                LexResult::AttrRec a = lx_.attrs.empty() ? LexResult::AttrRec{} : attrs_in(ds.from, pos_);
                Override alias(decl_alias_, a.fn & FnAttr::Weak ? 0 : a.alias);
                f = declare_func(decl_name, ty, dloc, params);
            }
            if (last_contracts_) [[unlikely]]
                declare_contracts(f, last_contracts_, params, redeclares(f, dloc));
            decl_internal_ = decl_inline_ = false;
#if FTLC_CUDA
            if (is_static && depth() == 0) f->attrs |= FnAttr::Internal;
            if (Cuda::on() && !in_runtime() && depth() == 0 && !spec_pending_) [[unlikely]]
                if (is_static || (cur_ns_ && header_unnamed(dloc))) Cuda::own_units[f] = u32(tu_count_);
#else
            if (ds.is_static && depth() == 0) f->attrs |= FnAttr::Internal;
#endif
            if (ds.is_inline) f->declared_inline = true, f->inline_unit = u32(tu_count_ + 1);
            if (!cxx() && (!ds.is_inline || ds.is_extern)) {
                f->rare.own().c_ext_unit = u32(tu_count_ + 1);
                auto it = tu_main_lines_ ? tu_defs_.find(f) : tu_defs_.end();
                if (it != tu_defs_.end() && it->second.unit == tu_count_) it->second.weak = weak_in_unit(f);
            }
            if (!cxx() && ds.is_static) c_static_fns_.insert(f);
            if (cxx() && !in_runtime())
                f->constexpr_kind = max<u8>(f->constexpr_kind, ds.is_consteval ? 3 : ds.is_constexpr ? 2 : 1);
            declaration_attrs(f, ds.from);
            bool weak_here = weak_in_unit(f);
            if (spec_pending_) {
                spec_pending_ = false;
                TemplateDef* td = spec_td_;
                if (!td) {
                    const Entry* te = lookup(name);
                    if (te && te->kind == EntryKind::Template) td = static_cast<TemplateDef*>(te->p);
                }
                if (td && !spec_args_.empty()) {
                    Func*& inst = td->func_inst[targ_key(template_args(td, spec_args_))];
                    if (inst && inst != f && !inst->body && !inst->lazy && !inst->link && inst->tmpl_inst) inst->link = f;
                    inst = f, ++td->func_epoch, forget_func_hits();
                    f->tmpl_inst = true;
                    f->inst_of = td;
#if FTLC_CUDA
                    if (Cuda::on() && !td->runtime) [[unlikely]] {
                        Cuda::instance_args[f] = template_args(td, spec_args_);
                        Cuda::kernel_symbols[f] = cuda_symbol(f), Cuda::kernel_units[f] = static_cast<u32>(tu_count_);
                    }
#endif
                    if (td->deleted) kept_specs_.insert(f);
                    if (any_of(f->defaults, [](u32 d) { return d != 0; })) {
                        ThinVec<PlainPair<u32, TArg>> b;
                        Vec<TArg> a = template_args(td, spec_args_);
                        pair_params(td->params, a, b);
                        lambda_dflt_bindings_[f] = std::move(b);
                    }
                }
                spec_td_ = nullptr;
                spec_args_.clear();
            }
            bool fn_try = cxx() && is_ident(S_try) && peek(1).kind == Tok::LBrace;
            if (is(Tok::LBrace) || is(Tok::LazyBody) || fn_try) {
                if (!cxx() && !in_runtime()) [[unlikely]] {
                    bool gnu_only =
                        ds.is_inline && ds.is_extern && (gnu89_inline || (f->attrs & FnAttr::GnuInline));
                    if (!gnu_inline_only_.empty() && gnu_inline_only_.contains(f) && !gnu_only) {
                        gnu_inline_only_.erase(f);
                        f->body = nullptr;
                        f->lazy = nullptr;
                        tu_defs_.erase(f);
                        forget_labels(f);
                    } else if (gnu_only && !f->body && !f->lazy) {
                        gnu_inline_only_.insert(f);
                    }
                }
                if (f->body && tu_main_lines_) {
                    auto it = tu_defs_.find(f);
                    if (it != tu_defs_.end() && it->second.unit != tu_count_) {
                        if (weak_here) {
                            skip_braces();
                            return;
                        }
                        if (it->second.weak) {
                            f->body = nullptr;
                            f->lazy = nullptr;
                            tu_defs_.erase(it);
                            forget_labels(f);
                        } else if (!ds.is_inline && !ds.is_constexpr && !ds.is_consteval && weak_attr_ahead()) {
                            tu_weak_later_.push_back({f, dloc, Types::signature(f)});
                            skip_braces();
                            return;
                        }
                    }
                }
                if (f->body || (f->lazy && !cxx() && !f->runtime)) {
                    bool inl = ds.is_inline || f->inline_friend
                        || (cxx() && (ds.is_constexpr || ds.is_consteval || f->inline_unit == tu_count_ + 1));
                    if (tu_main_lines_) tu_redefinition(f, inl, dloc);
#if FTLC_CUDA
                    const bool may_repeat = (inl && (f->declared_inline || f->constexpr_kind >= 2))
                        || (Cuda::on() && (inl || f->declared_inline));
                    if (!(tu_main_lines_ && may_repeat)) {
#else
                    if (!(tu_main_lines_ && inl && (f->declared_inline || f->constexpr_kind >= 2))) {
#endif
                        if (!diag_quiet() && f->loc.line) diag_secondary(f->loc, 0, "first defined here");
                        fatal(dloc, "redefinition of '{}'", interner().name(f->name));
                    }
                    skip_braces();
                    return;
                }
                if (incomplete_param_decls_ && cxx() && !f->runtime && !in_runtime() && !in_template_code()
                    && warn_on(Warn::IncompleteParameter))
                    incomplete_params(f, dloc);
                if (!fn_try && in_runtime() && f->runtime && f->ty->base != auto_ret_) {
                    f->lazy = arena().make<LazyBody>(pos_, params);
                    skip_braces();
                    return;
                }
                if (tu_main_lines_ && !unit_langs_ && !cxx() && !in_runtime() && ds.static_kw && is(Tok::LBrace) && !f->runtime
                    && !f->referenced && !(f->attrs & FnAttr::Naked)
                    && !header_statics_parsed_.insert(u64{diag_text_line(dloc.line)} << 32 | f->name).second) {
                    f->def_loc = dloc;
                    f->lazy = arena().make<LazyBody>(pos_, params);
                    skip_braces();
                    return;
                }
#if FTLC_CUDA
                if (Cuda::on() && !fn_try && (ds.is_inline || ds.is_constexpr) && read_when_called(f, params, dloc, weak_here))
                    return;
#endif
                if (is(Tok::LazyBody)) {
                    usize after = pos_ + 1;
                    pos_ = materialize_lazy(pos_);
                    function_body(f, params);
                    pos_ = after;
                    return;
                }
                if (f->extern_c && !weak_here && !ds.is_inline && !asm_same_func_.empty()) [[unlikely]]
                    for (auto& [a, b] : asm_same_func_)
                        if (Func* o = a == f ? b : b == f ? a : nullptr; o && o->body && o->ns != f->ns && o->extern_c
                            && !o->declared_inline && same_type(o->ty, f->ty)) {
                            if (!diag_quiet() && o->loc.line) diag_secondary(o->loc, 0, "first defined here");
                            fatal(dloc, "redefinition of 'extern \"C\"' function '{}'", interner().name(f->name));
                        }
                f->def_loc = dloc;
                bool c_inline = !cxx() && ds.is_inline && !ds.is_extern && !ds.is_static && !gnu89_inline
                    && f->c_ext_unit() != tu_count_ + 1;
                if (tu_main_lines_) tu_defs_.try_emplace(f, TuDef{tu_count_, pos_, dloc, false, weak_here || c_inline});
                function_body(f, params);
                return;
            }
        } else {
            auto declared_extern = [&] {
                const Entry* e = lookup(name);
                return e && e->kind == EntryKind::Var && e->depth == 0 && e->ns == cur_ns_ && !e->rt
                    && !static_cast<Var*>(e->p)->has_init && !static_cast<Var*>(e->p)->header_static
                    && !extern_reads_elsewhere(name);
            };
            decl_internal_ = depth() == 0
                && ((ds.is_static && (ds.static_kw || !ds.is_tls)) || (cur_ns_ && !ds.is_extern && header_unnamed(dloc))
                    || (!cxx() && ds.is_constexpr)
                    || (cxx() && !ds.is_extern && !ds.is_inline && ty->kind != TypeKind::Ref
                        && (ty->elem()->is_ptr() ? (ds.is_constexpr && !ds.is_constinit) || (gcv & Var::obj_const)
                                         : ds.is_const && !((spec_cv_ | ty->cv) & Type::cv_volatile))
                        && !declared_extern()));
            global_var(name, ty, ds, dloc);
            decl_internal_ = false;
            if (const Entry* e = lookup(name); gcv && cxx() && e && e->kind == EntryKind::Var)
                static_cast<Var*>(e->p)->cv = gcv;
        }
        if (accept(Tok::Comma)) continue;
        expect(Tok::Semi);
        return;
    }
}

void Parser::tu_redefinition(Func* f, bool is_inline, SrcLoc loc) {
    auto it = tu_defs_.find(f);
    if (it == tu_defs_.end() || it->second.unit == tu_count_ || diag_quiet()) return;
    const TuDef& first = it->second;
    String sig = Types::signature(f);
    if (is_inline && (f->declared_inline || f->constexpr_kind >= 2)) {
        usize k = cxx() ? tu_first_difference(first.pos, pos_) : SIZE_MAX;
        if (k != SIZE_MAX && warn_on(Warn::Odr)) {
            diag_note_at(toks_[first.pos + k].loc(), "the definition in {} differs here",
                         diag_where(toks_[first.pos + k].loc()));
            diag_label("the definitions differ here");
            diag_span(toks_[pos_ + k].loc(), 0);
            warning(Warn::Odr, loc, "inline function '{}' is defined differently in two files (the one-definition rule)", sig);
        }
        return;
    }
#if FTLC_CUDA
    if (Cuda::on() && (is_inline || f->declared_inline)) return;
#endif
    diag_note_at(first.loc, "first defined in {}", diag_where(first.loc));
    fatal(loc, "multiple definition of '{}'", sig);
}

static bool one_file_spelled_twice(const String& a, const String& b) {
    if (a.find('/') == String::npos && b.find('/') == String::npos) return false;
    String r = Ftl::real_path(a.c_str());
    return !r.empty() && r == Ftl::real_path(b.c_str());
}

#if !FTLC_CUDA
usize Parser::tu_first_difference(usize a, usize b, bool to_semi, usize* in_body) const {
    if (a == SIZE_MAX || b == SIZE_MAX) return 0;
#endif
#if FTLC_CUDA
bool Parser::one_place(usize a, usize b) const {
    const String x = diag_where(toks_[a].loc()), y = diag_where(toks_[b].loc());
    const usize i = x.rfind(':'), j = y.rfind(':');
    return x == y || (x.substr(i) == y.substr(j) && one_file_spelled_twice(x.substr(0, i), y.substr(0, j)));
}

usize Parser::tu_first_difference(usize a, usize b, bool to_semi) const {
    if (a == SIZE_MAX || b == SIZE_MAX) return 0;
#endif
    auto names_own_file = [&](const Token& t) {
        const char* file = nullptr;
        u32 line;
        return diag_line_file(t.line, &file, &line, true) && file && lx_.strings[t.str] == file;
    };
    auto equal = [&](const Token& x, const Token& y) {
        bool same = x.kind == y.kind
            && (x.suffix == y.suffix || (x.kind == Tok::Ident && x.sym != S_union && ((x.suffix ^ y.suffix) & ~(SufGlobalStd | SufGlobalGap)) == 0));
        if (same && (x.kind == Tok::StrLit || x.kind == Tok::PPNumber))
            same = lx_.strings[x.str] == lx_.strings[y.str]
                || (x.kind == Tok::StrLit && one_file_spelled_twice(lx_.strings[x.str], lx_.strings[y.str]))
                || (cxx() && x.kind == Tok::StrLit && names_own_file(x) && names_own_file(y));
        else if (same && (x.kind == Tok::Ident || x.kind == Tok::IntLit || x.kind == Tok::FloatLit || x.kind == Tok::CharLit))
            same = x.ival == y.ival || (x.kind == Tok::Ident && std_bind_renamed(x.sym, y.sym));
        return same;
    };
#if !FTLC_CUDA
    usize body_a = 0, body_b = 0, body_depth = 0;
    bool params = false, tag = false;
#endif
    for (usize k = 0, depth = 0;; ++k) {
        const Token &x = toks_[a + k], &y = toks_[b + k];
#if !FTLC_CUDA
        if (body_a && !equal(x, y)) {
            if (*in_body == SIZE_MAX) *in_body = k;
            a = closer(body_a) - k - 1, b = closer(body_b) - k - 1, depth = body_depth + 1, body_a = 0;
            continue;
        }
#endif
        if (!equal(x, y)) {
            if (x.kind == Tok::Eof || y.kind == Tok::Eof) return k;
            const Token &x1 = toks_[a + k + 1], &y1 = toks_[b + k + 1];
            auto extra = [](const Token& t, const Token& t1, const Token& other) {
                return (t.kind == Tok::Comma || t.kind == Tok::Semi) && t1.kind == Tok::RBrace && other.kind == Tok::RBrace;
            };
            if (bool in_x = extra(x, x1, y); cxx() && (in_x || extra(y, y1, x))) {
                ++(in_x ? a : b), --k;
                continue;
            }
            auto moves = [](const Token& t) { return t.kind == Tok::Ident && (t.sym == S_friend || t.sym == S_thread_local); };
            bool swapped = (moves(x) || moves(y)) && equal(x, y1) && equal(x1, y);
            if (!swapped) return k;
            ++k;
            continue;
        }
        if (x.kind == Tok::Eof || (to_semi && depth == 0 && x.kind == Tok::Semi)) return SIZE_MAX;
#if !FTLC_CUDA
        if (in_body && !body_a) {
            if (x.kind == Tok::LBrace && depth && params && !tag) body_a = a + k, body_b = b + k, body_depth = depth;
            if (x.kind == Tok::Semi || x.kind == Tok::LBrace || x.kind == Tok::RBrace) params = tag = false;
            params |= x.kind == Tok::RParen;
            tag |= x.kind == Tok::KwStruct || x.kind == Tok::KwEnum || (x.kind == Tok::Ident && x.sym == S_union)
                || (x.kind == Tok::KwClass && toks_[a + k - 1].kind != Tok::Lt && toks_[a + k - 1].kind != Tok::Comma);
        }
#endif
        if (x.kind == Tok::LBrace) ++depth;
#if FTLC_CUDA
        if (x.kind == Tok::RBrace && depth && --depth == 0)
            switch (toks_[a + k + 1].kind) {
                case Tok::Comma: case Tok::Gt: case Tok::Shr: case Tok::RParen:
                case Tok::LBrace: case Tok::AmpAmp: case Tok::PipePipe:
                    break;
                default: return SIZE_MAX;
            }
#else
        if (x.kind == Tok::RBrace && depth && --depth == 0) return SIZE_MAX;
        if (body_a && depth == body_depth) body_a = 0;
#endif
    }
}

#if FTLC_CUDA
bool Parser::tu_same_but_bodies(usize a, usize b) const {
    if (toks_[a].kind != Tok::LBrace || !one_place(a, b)) return false;
    usize e = closer(a), f = closer(b);
    bool params = false, cls = false;
    for (++a, ++b; a < e && b < f; ++a, ++b) {
        const Token &x = toks_[a], &y = toks_[b];
        if (x.kind == Tok::LBrace && y.kind == Tok::LBrace && params && !cls) {
            a = closer(a), b = closer(b), params = false;
            continue;
        }
        bool same = x.kind == y.kind && x.suffix == y.suffix;
        if (same && (x.kind == Tok::StrLit || x.kind == Tok::PPNumber))
            same = lx_.strings[x.str] == lx_.strings[y.str];
        else if (same && (x.kind == Tok::Ident || x.kind == Tok::IntLit || x.kind == Tok::FloatLit
                          || x.kind == Tok::CharLit))
            same = x.ival == y.ival;
        if (!same) return false;
        if (x.kind == Tok::Semi || x.kind == Tok::RBrace || x.kind == Tok::LBrace) params = cls = false;
        else if (x.kind == Tok::LParen) params = true;
        else if (!params && (x.kind == Tok::KwStruct || x.kind == Tok::KwClass || x.kind == Tok::KwEnum)) cls = true;
    }
    return a == e && b == f;
}

bool Parser::tu_means_other(usize then, usize here, u32 self, usize template_end, bool bodies) {
    const bool library_class = !template_end && in_cuda_library(cur_ns_);
    if (!bodies || library_class || host_file(unit_of(then)) || host_file(unit_of_text(here)))
        return tu_names_differ(then, here, self, template_end, false);
    if (const auto [known, fresh] = tu_meanings_.try_emplace({then, here}, false); !fresh) return known->second;
    const bool other = tu_names_differ(then, here, self, template_end, template_end || Cuda::on());
    tu_meanings_[{then, here}] = other;
    return other;
}

bool Parser::same_in_c(Type* there, Type* now) {
    if (there == now || same_type(there, now)) return true;
    if (there->is_enum != now->is_enum && there->is_integer() && now->is_integer()) return there->size == now->size;
    if (there->kind != now->kind || there->is_arith() || there->is_struct()) return false;
    if (there->count != now->count || there->variadic != now->variadic) return false;
    if (!there->base != !now->base || there->params.size() != now->params.size()) return false;
    for (usize i = 0; i < now->params.size(); ++i)
        if (!same_in_c(there->params[i], now->params[i])) return false;
    return !now->base || same_in_c(there->base, now->base);
}

u32 Parser::unit_of_text(usize pos) const { return pos >= tu_start_ ? u32(tu_count_) : unit_of(pos); }

bool Parser::ns_reaches_here(u32 ns) const {
    auto unnamed = [&](u32 n) { return !nss_[n].sym || interner().name(nss_[n].sym).starts_with("("); };
    while (ns && unnamed(ns)) ns = nss_[ns].parent;
    return encloses(ns_effective(ns), cur_ns_);
}

const Entry* Parser::known_there(const TextPair& texts, u32 sym, int ns) {
    auto in_scope = [&](const Entry& e) {
        return ns < 0 ? ns_reaches_here(e.ns) : ns_effective(e.ns) == ns_effective(u32(ns));
    };
    if (auto it = tu_prev_names_.find(sym); it != tu_prev_names_.end())
        for (usize i = it->second.size(); i--;) {
            const EarlierName& n = it->second[i];
            if (n.first <= texts.unit && texts.unit <= n.last && n.entry.seq <= texts.last_seq && in_scope(n.entry))
                return &n.entry;
        }
    Override text(pos_, texts.then);
    const Entry* e = ns < 0 ? lookup(sym) : lookup_in(u32(ns), sym);
    if (!e || e->depth || e->rt || e->member) return nullptr;
    for (const Entry& x : table_[sym]) {
        const bool global = x.kind == EntryKind::Var && !x.depth && !x.rt && !x.member;
        if (e->seq > texts.last_seq && global && x.seq <= texts.last_seq && ns_reaches_here(x.ns)) e = &x;
    }
    return e->seq <= texts.last_seq ? e : nullptr;
}

const Entry* Parser::known_here(u32 sym, int ns) {
    const Entry* e = ns < 0 ? lookup(sym) : lookup_in(u32(ns), sym);
    return e && !e->depth && !e->rt && !e->member ? e : nullptr;
}

usize Parser::declaration_place(SrcLoc loc, u32 sym, usize before) {
    const Pair<usize, usize> nothing{user_start_, SIZE_MAX};
    auto& [searched, known] = tu_places_.try_emplace(u64(loc.line) << 32 | sym, nothing).first->second;
    if (before <= searched && (known == SIZE_MAX || known < before)) return known;
    const usize stop = before > searched ? searched : user_start_;
    usize found = SIZE_MAX;
    for (usize k = before; k-- > user_start_ && (found == SIZE_MAX ? k >= stop : toks_[k].line == loc.line);)
        if (toks_[k].line == loc.line && toks_[k].kind == Tok::Ident && toks_[k].sym == sym) found = k;
    if (found == SIZE_MAX && before > searched) found = known;
    searched = before;
    known = found;
    return found;
}

bool Parser::declarations_differ(const TextPair& texts, SrcLoc there, SrcLoc now, u32 sym) {
    const usize was = declaration_place(there, sym, texts.then), is = declaration_place(now, sym, texts.here);
    return tu_first_difference(was, is, true) != SIZE_MAX;
}

bool Parser::functions_differ(const TextPair& texts, const Func* there, const Func* now) {
    auto body_of = [&](const Func* f, u32 unit) -> usize {
        auto it = f->ns == now->ns ? tu_defs_.find(const_cast<Func*>(f)) : tu_defs_.end();
        if (it == tu_defs_.end() || it->second.unit != unit) return 0;
        return toks_[it->second.pos].kind == Tok::LBrace ? it->second.pos : 0;
    };
    for (const Func* f = now; f; f = f->next_overload) {
        const usize at = body_of(f, texts.here_unit);
        for (const Func* g = at ? there : nullptr; g; g = g->next_overload) {
            const usize was = body_of(g, texts.unit);
            if (!was || !same_signature(f->ty, g->ty)) continue;
            if (tu_first_difference(was, at) != SIZE_MAX || tu_means_other(was, at, f->name, closer(at))) return true;
        }
    }
    return false;
}

bool Parser::templates_differ(const TextPair& texts, const TemplateDef* there, const TemplateDef* now) {
    auto same_text = [&](const TemplateDef* a, const TemplateDef* b) {
        const bool to_semi = b->is_alias || b->is_var;
        usize last = b->pos;
        while (toks_[last].kind != Tok::Semi && (to_semi || toks_[last].kind != Tok::LBrace))
            last = toks_[last].kind == Tok::LBrace ? closer(last) + 1 : last + 1;
        return same_template_text(a, b, toks_[last].kind == Tok::LBrace ? closer(last) : last);
    };
    if (now->is_class || now->is_var) {
        const bool alike = now->is_alias ? there->is_alias : now->is_var && there->is_var;
        return there != now && !(alike && (in_cuda_library(now->ns) || same_text(there, now)));
    }
    auto text_of = [](const TemplateDef* t) { return t->def ? t->def : t; };
    auto alike = [&](const TemplateDef* a, const TemplateDef* b) {
        return text_of(a)->fwd_decl == text_of(b)->fwd_decl && a->params.size() == b->params.size()
            && a->sig_params == b->sig_params && a->sig_shape == b->sig_shape;
    };
    const TemplateDef* const all = now;
    bool one_list = false;
    for (const TemplateDef* t = all; t; t = t->next) one_list |= t == there;
    for (; now; now = now->next) {
        if (internal_template(now)) {
            bool version = false, same = false;
            for (const TemplateDef* t = unit_of_text(now->pos) == texts.here_unit ? there : nullptr; t && !same;
                 t = t->next)
                if (unit_of_text(t->pos) == texts.unit && internal_template(t) && alike(t, now)) {
                    version = true;
                    same = same_text(text_of(t), text_of(now));
                }
            if (version && !same) return true;
        } else if (!one_list) {
            for (const TemplateDef* t = there; t; t = t->next)
                if (alike(t, now) && !same_text(text_of(t), text_of(now))) return true;
        } else if (now->file_own && now->view_kept) {
            auto sees = [&](u32 file, const TemplateDef* t) { return places_seen(tu_view_decls_[t], file); };
            const bool first = sees(texts.unit, now);
            if (first == sees(texts.here_unit, now)) continue;
            const u32 other_unit = first ? texts.here_unit : texts.unit;
            bool same = false;
            for (const TemplateDef* t = all; t && !same; t = t->next)
                same = t != now && t->view_kept && sees(other_unit, t) && alike(t, now)
                    && (first ? same_text(text_of(now), text_of(t)) : same_text(text_of(t), text_of(now)));
            if (!same) return true;
        }
    }
    return false;
}

bool Parser::shared_types_differ(Type* there, Type* now, bool bodies) const {
    const bool same = same_type(there, now);
    if ((is_number(there) && now->is_struct()) || (there->is_struct() && is_number(now))) return !same;
    if (!same && bodies && !(there->is_enum && now->is_enum)) return true;
    if (!same && there->is_arith() && now->is_arith()) return true;
    return there->size && now->size && there->size != now->size;
}

bool Parser::entries_differ(const TextPair& texts, const Entry& there, const Entry& now, u32 sym) {
    auto both = [&](EntryKind kind) { return there.kind == kind && now.kind == kind; };
    auto either = [&](EntryKind kind) { return there.kind == kind || now.kind == kind; };
    if (!cxx() && both(EntryKind::Type)) return !same_in_c(static_cast<Type*>(there.p), static_cast<Type*>(now.p));
    if (texts.shared) {
        if (texts.bodies && both(EntryKind::Template) && !static_cast<TemplateDef*>(there.p)->plain)
            return templates_differ(texts, static_cast<TemplateDef*>(there.p), static_cast<TemplateDef*>(now.p));
        if (texts.bodies && both(EntryKind::Func))
            return functions_differ(texts, static_cast<Func*>(there.p), static_cast<Func*>(now.p));
        if (both(EntryKind::Type))
            return shared_types_differ(static_cast<Type*>(there.p), static_cast<Type*>(now.p), texts.bodies);
        if (either(EntryKind::Func) || either(EntryKind::Template)) return false;
    }
    if (there.kind != now.kind || there.value != now.value) return true;
    if (there.p == now.p) return false;
    switch (there.kind) {
        case EntryKind::Type: return !same_type(static_cast<Type*>(there.p), static_cast<Type*>(now.p));
        case EntryKind::Func: {
            const Func *f = static_cast<Func*>(there.p), *g = static_cast<Func*>(now.p);
            return declarations_differ(texts, f->loc, g->loc, sym) || (texts.bodies && functions_differ(texts, f, g));
        }
        case EntryKind::Var: {
            const Var *v = static_cast<Var*>(there.p), *w = static_cast<Var*>(now.p);
            return v->cdata() != w->cdata()
                || (v->loc.line != w->loc.line && declarations_differ(texts, v->loc, w->loc, sym));
        }
        case EntryKind::Template: {
            const TemplateDef *t = static_cast<TemplateDef*>(there.p), *u = static_cast<TemplateDef*>(now.p);
            return tu_first_difference(t->pos, u->pos, true) != SIZE_MAX;
        }
        default: return false;
    }
}

bool Parser::name_differs(const TextPair& texts, usize k) {
    const u32 sym = toks_[k].sym;
    const Tok before = toks_[k - 1].kind;
    int ns = -1;
    if (before == Tok::ColonColon) {
        usize head = k;
        while (toks_[head - 1].kind == Tok::ColonColon) head -= toks_[head - 2].kind == Tok::Ident ? 2 : 1;
        Override text(pos_, head);
        if (ns = qual_chain(0, &head); ns < 0 || pos_ + head != k) return false;
    }
    if (!cxx() && before == Tok::KwEnum) return false;
    const Entry* there = known_there(texts, sym, ns);
    const Entry* now = there ? known_here(sym, ns) : nullptr;
    if (!now) return false;
    if (there->kind != EntryKind::Namespace || now->kind != EntryKind::Namespace)
        return entries_differ(texts, *there, *now, sym);
    if (there->value == now->value || toks_[k + 2].kind != Tok::Ident) return false;
    const u32 member = toks_[k + 2].sym;
    const int ns_there = int(there->value), ns_now = int(now->value);
    const Entry* x = member ? known_there(texts, member, ns_there) : nullptr;
    const Entry* y = x ? known_here(member, ns_now) : nullptr;
    return y && entries_differ(texts, *x, *y, member);
}

bool Parser::tu_names_differ(usize then, usize here, u32 self, usize template_end, bool bodies) {
    const bool shared = !in_tu_main(toks_[here].loc());
    const TextPair texts{then, here, unit_of(then), unit_of_text(here), seq_at(then), shared, bodies};
    usize end = template_end ? template_end : here;
    if (!template_end) {
        while (toks_[end].kind != Tok::LBrace) ++end;
        end = closer(end);
    }
    auto counts = [&](const Entry& e) {
        const bool function = e.kind == EntryKind::Func || e.kind == EntryKind::Template;
        return !e.depth && !e.rt && !e.member && !(function && shared && !bodies);
    };
    auto one_meaning = [&](u32 sym) {
        if (sym >= table_.size() || std::ranges::none_of(table_[sym], counts)) return true;
        if (table_[sym].size() != 1 || tu_prev_names_.contains(sym)) return false;
        const Entry& e = table_[sym][0];
        if (e.kind == EntryKind::Func) return !static_cast<Func*>(e.p)->next_overload;
        const auto* t = e.kind == EntryKind::Template ? static_cast<TemplateDef*>(e.p) : nullptr;
        return !t || (!t->next && !t->plain);
    };
    static const u32 sym_operator = interner().intern("operator");
    auto on_device = [&](usize at, u32 name) {
        const u8* side = Cuda::on() ? Cuda::function_at(toks_[at].loc(), interner().name(name)) : nullptr;
        return side && *side & Cuda::DeviceSide;
    };
    bool device = false;
    usize body = template_end ? end : 0;
    for (usize k = here; k < end; ++k) {
        const Tok before = toks_[k - 1].kind, kind = toks_[k].kind;
        const u32 sym = toks_[k].sym;
        if (k >= body && kind == Tok::Ident && toks_[k + 1].kind == Tok::LParen) device |= on_device(k, sym);
        const bool behind_params = before == Tok::RParen
            && (kind == Tok::Colon || kind == Tok::KwConst || kind == Tok::LBrace);
        if (shared && k >= body && behind_params) {
            usize brace = k;
            while (brace < end && toks_[brace].kind != Tok::LBrace && toks_[brace].kind != Tok::Semi) ++brace;
            const bool defined = toks_[brace].kind == Tok::LBrace;
            const bool body_counts = bodies && defined && (device || on_device(brace, sym_operator));
            body = defined ? closer(brace) : brace;
            if (!body_counts) k = body;
            device = false;
            continue;
        }
        if (kind != Tok::Ident || sym == self || before == Tok::Dot || before == Tok::Arrow) continue;
        if (before >= Tok::KwInt && before <= Tok::KwFloat) continue;
        if (!one_meaning(sym) && name_differs(texts, k)) return true;
    }
    return false;
}

u32 Parser::names_tag(usize k) const {
    const Token& t = toks_[k];
    if (t.kind != Tok::Ident || t.sym == S_union) return 0;
    const Tok before = toks_[k - 1].kind;
    const bool begins = before == Tok::KwStruct || before == Tok::LBrace || before == Tok::Semi
        || before == Tok::KwConst || (before == Tok::Ident && toks_[k - 1].sym == S_union);
    return begins ? t.sym : 0;
}

bool Parser::same_tags(const TagVersion& v, u32 name) const {
    for (usize i = pos_, e = closer(pos_); i < e; ++i) {
        const u32 tag = names_tag(i);
        auto now = tags_.find(tag);
        auto known = tu_prev_tags_.find(tag);
        if (!tag || tag == name || now == tags_.end() || known == tu_prev_tags_.end()) continue;
        auto same = std::ranges::find(known->second, now->second, &TagVersion::t);
        auto has_file = [&](u32 unit) { return std::ranges::contains(v.units, unit); };
        if (same == known->second.end() || std::ranges::none_of(same->units, has_file)) return false;
    }
    return true;
}

const Parser::TagVersion* Parser::tu_prev_tag(u32 key, u32 name, bool def) {
#else
Type* Parser::tu_same_class(u32 key, u32 name, SrcLoc loc) {
#endif
    auto it = tu_prev_tags_.find(key);
    if (it == tu_prev_tags_.end()) return nullptr;
#if !FTLC_CUDA
    usize k = tu_first_difference(it->second.pos, pos_);
#endif
#if FTLC_CUDA
    const Vec<TagVersion>& versions = it->second;
    auto same_class = [&](const TagVersion& v) {
        if (v.pos == SIZE_MAX) return false;
        if (!def) return tu_unit_defines_same(name, v.pos);
        if (tu_first_difference(v.pos, pos_) != SIZE_MAX) return false;
        return cxx() ? !tu_means_other(v.pos, pos_, name) : same_tags(v, name);
    };
    if (versions.size() > 1)
        for (const TagVersion& v : versions)
            if (same_class(v)) return &v;
    return versions.data();
}

bool Parser::names_distinct_type(u32 name) const {
    if (tu_distinct_tags_.empty() && tu_distinct_typedefs_.empty()) return false;
    for (usize i = pos_, depth = 0; i + 1 < toks_.size(); ++i) {
        const Token& t = toks_[i];
        if (t.kind == Tok::LBrace) ++depth;
        if (t.kind == Tok::Eof || (t.kind == Tok::RBrace && depth && --depth == 0)) return false;
        if (t.kind == Tok::Ident && tu_distinct_typedefs_.contains(t.sym)) return true;
        if (const u32 tag = names_tag(i); tag && tag != name && tu_distinct_tags_.contains(tag)) return true;
    }
    return false;
}

Type* Parser::tu_same_class(const TagVersion& prev, u32 name, SrcLoc loc) {
    usize k = tu_first_difference(prev.pos, pos_);
#endif
    auto layout = [&](usize at) {
        u64 h = 0;
        if (toks_[at].kind == Tok::LBrace)
            for (usize j = closer(at) + 1; j < toks_.size() && toks_[j].kind == Tok::Ident; ++j)
                if (toks_[j].sym == S___ftl_packed) {
                    h = h * 31 + 1;
                } else if (toks_[j].sym == sym_ftl_alignas_ && j + 1 < toks_.size() && toks_[j + 1].kind == Tok::LParen) {
                    for (usize e = closer(j + 1); j < e;)
                        ++j, h = h * 31 + u64(toks_[j].kind) * 7 + u64(toks_[j].kind == Tok::Ident ? toks_[j].sym : toks_[j].ival);
                } else {
                    break;
                }
        for (usize n = 0; at > 0 && n < 6; --at, ++n)
            if (toks_[at].kind == Tok::Ident && toks_[at].sym == S___ftl_packed)
                h = h * 31 + 2;
            else if (toks_[at].kind == Tok::KwStruct || toks_[at].kind == Tok::KwClass
                     || (toks_[at].kind == Tok::Ident && toks_[at].sym == S_union))
                return h * 31 + toks_[at].suffix;
        return h;
    };
#if !FTLC_CUDA
    if (k == SIZE_MAX && layout(it->second.pos) != layout(pos_)) return nullptr;
#endif
#if !FTLC_CUDA
    for (usize i = pos_, depth = 0; k == SIZE_MAX && !cxx() && !(tu_distinct_tags_.empty() && tu_distinct_typedefs_.empty()) && i + 1 < toks_.size(); ++i) {
        const Token& t = toks_[i];
        if (t.kind == Tok::LBrace) ++depth;
        if (t.kind == Tok::Eof || (t.kind == Tok::RBrace && depth && --depth == 0)) break;
        if (t.kind == Tok::Ident && tu_distinct_typedefs_.contains(t.sym)) return nullptr;
        if ((t.kind == Tok::KwStruct || (t.kind == Tok::Ident && t.sym == S_union))
            && toks_[i + 1].kind == Tok::Ident && toks_[i + 1].sym != name && tu_distinct_tags_.contains(toks_[i + 1].sym))
            return nullptr;
    }
#endif
    if (k == SIZE_MAX) {
#if FTLC_CUDA
        if (layout(prev.pos) != layout(pos_) || (!cxx() && !same_tags(prev, name))) return nullptr;
        if (tu_means_other(prev.pos, pos_, name) || (!cxx() && names_distinct_type(name))) return nullptr;
#endif
        usize from = pos_;
        skip_class_body();
#if FTLC_CUDA
        if (!cxx() && unit_langs_ && lang_at(prev.pos)) c_nested_tags(prev.t, loc);
#else
        if (!cxx() && unit_langs_ && lang_at(it->second.pos)) c_nested_tags(it->second.t, loc);
#endif
        else if (!cxx())
            for (usize i = from; i + 2 < pos_; ++i)
                if ((toks_[i].kind == Tok::KwStruct || (toks_[i].kind == Tok::Ident && toks_[i].sym == S_union))
                    && toks_[i + 1].kind == Tok::Ident && toks_[i + 2].kind == Tok::LBrace) {
                    u32 nk = toks_[i + 1].sym;
#if FTLC_CUDA
                    auto nested = c_tag_at_.find(u32(prev.pos + (i + 2 - from)));
#else
                    auto nested = c_tag_at_.find(u32(it->second.pos + (i + 2 - from)));
#endif
                    if (nested != c_tag_at_.end() && !tags_.contains(nk)) {
                        tags_[nk] = nested->second;
                        tu_tag(nk, nested->second, loc);
                    }
                }
#if FTLC_CUDA
        return prev.t;
    }
    if (cxx()) odr_differs(prev.pos, k, name, loc);
    if (cxx() && !device_code_differs(prev.pos, pos_, name) && tu_same_but_bodies(prev.pos, pos_)) {
        skip_class_body();
        return prev.t;
#else
        return it->second.t;
#endif
    }
#if FTLC_CUDA
#else
    if (cxx()) odr_differs(it->second.pos, k, name, loc);
#endif
    return nullptr;
}

void Parser::odr_differs(usize prev, usize k, u32 name, SrcLoc loc) {
#if FTLC_CUDA
    if (diag_quiet()) return;
    const Cuda::LinkWarnings said;
    if (warn_on(Warn::Odr)) {
        SrcLoc there = toks_[prev + k].loc();
        diag_note_at(there, "the definition in {} differs here", diag_where(there));
        diag_label("the definitions differ here");
        diag_span(toks_[pos_ + k].loc(), 0);
        warning(Warn::Odr, loc, "class '{}' is defined differently in two files (the one-definition rule)",
                String(interner().name(name)));
    }
#else
    if (!warn_on(Warn::Odr) || diag_quiet()) return;
    SrcLoc there = toks_[prev + k].loc();
    diag_note_at(there, "the definition in {} differs here", diag_where(there));
    diag_label("the definitions differ here");
    diag_span(toks_[pos_ + k].loc(), 0);
    warning(Warn::Odr, loc, "class '{}' is defined differently in two files (the one-definition rule)", String(interner().name(name)));
#endif
}

void Parser::skip_class_body() {
#if FTLC_CUDA
    skip_to_class_body(nullptr);
#else
    while (!is(Tok::LBrace) && !is(Tok::Eof)) next();
#endif
    if (usize e = is(Tok::LBrace) ? closer(pos_) : pos_; toks_[e].kind != Tok::Eof) skip_to(e);
    else skip_to(e - 1);
    for (;;) {
        while (is_ident(S___ftl_packed)) next();
        if (!is_ident(sym_ftl_alignas_) || peek(1).kind != Tok::LParen) break;
        skip_to(closer(pos_ + 1));
    }
}

bool Parser::class_redefined(Type* st, SrcLoc loc) {
    StructDef* sd = st->sd;
    if (sd->def_pos == pos_) return false;
#if FTLC_CUDA
    Vec<MemberText> added;
    const bool other_text = cxx() && sd->def_unit != tu_count_ && tu_first_difference(sd->def_pos, pos_) != SIZE_MAX;
    if (other_text && (tu_same_but_bodies(sd->def_pos, pos_)
                       || members_of_other_text(sd->def_pos, pos_, sd->name, added))) {
        add_members(st, added);
        skip_class_body();
        return true;
    }
    if ((sd->def_unit == tu_count_ && (cxx() || c_before_c23)) || tu_first_difference(sd->def_pos, pos_) != SIZE_MAX) {
#else
    usize in_body = SIZE_MAX;
    if ((sd->def_unit == tu_count_ && (cxx() || c_before_c23))
        || tu_first_difference(sd->def_pos, pos_, false, cxx() ? &in_body : nullptr) != SIZE_MAX) {
#endif
        usize at = sd->def_pos;
        for (usize k = at; k-- > 0 && k + 16 > sd->def_pos;)
            if (toks_[k].kind == Tok::Ident && toks_[k].sym == sd->name) {
                at = k;
                break;
            }
        diag_secondary(toks_[at].loc(), 0, "previous definition here");
        error(loc, "redefinition of '{} {}'", sd->is_union ? "union" : sd->declared_as_class ? "class" : "struct",
              (cxx() ? Types::display(st) : String(interner().name(sd->name))));
#if FTLC_CUDA
    }
#else
    } else if (in_body != SIZE_MAX) odr_differs(sd->def_pos, in_body, sd->name, loc);
#endif
    final_pending_ = false;
    skip_class_body();
    return true;
}

bool Parser::unit_defines_tag(u32 name) {
    if (!tu_unit_defs_built_) {
        tu_unit_defs_built_ = true;
        Vec<String> scopes(1);
        for (usize i = cxx() ? tu_start_ : pos_; i + 2 < toks_.size(); ++i) {
            const Token& t = toks_[i];
            if (t.kind == Tok::Eof || (t.kind == Tok::Ident && t.sym == sym_tu_end_)) break;
            if (cxx() && t.kind == Tok::KwNamespace) {
                usize k = i + 1;
                String path = scopes.back();
                for (; toks_[k].kind == Tok::Ident || toks_[k].kind == Tok::ColonColon || toks_[k].kind == Tok::KwInline; ++k)
                    if (toks_[k].kind == Tok::Ident) path.append(interner().name(toks_[k].sym)).append("::");
                if (toks_[k].kind == Tok::LBrace) scopes.push_back(std::move(path)), i = k;
                continue;
            }
            if (cxx() && t.kind == Tok::LBrace) {
                bool linkage = i >= 2 && toks_[i - 1].kind == Tok::StrLit && toks_[i - 2].kind == Tok::KwExtern;
                scopes.push_back(linkage ? scopes.back() : String("{"));
                continue;
            }
            if (cxx() && t.kind == Tok::RBrace && scopes.size() > 1) scopes.pop_back();
            if (t.kind != Tok::KwStruct && t.kind != Tok::KwClass && !(t.kind == Tok::Ident && t.sym == S_union))
                continue;
            if (toks_[i + 1].kind != Tok::Ident || i < pos_) continue;
            usize k = i + 2;
            if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_final) ++k;
            if (toks_[k].kind == Tok::LBrace || (toks_[k].kind == Tok::Colon && toks_[k + 1].kind != Tok::Colon))
                tu_unit_defs_.push_back({toks_[i + 1].sym, k, scopes.back()});
        }
    }
    return any_of(tu_unit_defs_, [&](const UnitTagDef& d) { return d.name == name; });
}

bool Parser::tu_unit_defines_same(u32 name, usize pos) {
    unit_defines_tag(name);
    String here = ns_prefix(cur_ns_);
#if FTLC_CUDA
    auto same = [&](usize at) {
        if (tu_first_difference(pos, at) != SIZE_MAX) return false;
        return cxx() || !(tu_means_other(pos, at, name) || c_names_differ(pos, at, closer(at)));
    };
#endif
    for (const UnitTagDef& d : tu_unit_defs_)
#if FTLC_CUDA
        if (d.name == name && (!cxx() || d.scope == here) && !same(d.pos)) return false;
#else
        if (d.name == name && (!cxx() || d.scope == here) && tu_first_difference(pos, d.pos) != SIZE_MAX) return false;
#endif
    return true;
}

#if FTLC_CUDA
void Parser::list_c_declarations() {
    for (usize i = user_start_; i < prog_end_; ++i) {
        const bool names_class = toks_[i].kind == Tok::KwStruct
            || (toks_[i].kind == Tok::Ident && toks_[i].sym == S_union);
        if (toks_[i].kind == Tok::KwTypedef) {
            usize k = i;
            while (k < prog_end_ && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::Eof) k = past_group(k);
            while (toks_[k - 1].kind == Tok::RBrack) k = bracket_open(toks_.data(), k - 1);
            if (toks_[k - 1].kind == Tok::Ident) c_declared_[toks_[k - 1].sym].push_back(i);
        } else if (names_class && toks_[i + 1].kind == Tok::Ident && toks_[i + 2].kind == Tok::LBrace) {
            c_declared_[toks_[i + 1].sym].push_back(i);
        } else if (toks_[i].kind == Tok::KwEnum) {
            const usize open = toks_[i + 1].kind == Tok::Ident ? i + 2 : i + 1;
            if (toks_[open].kind != Tok::LBrace) continue;
            for (usize k = open; k < closer(open); k = k > open ? past_group(k) : k + 1)
                if ((toks_[k].kind == Tok::LBrace || toks_[k].kind == Tok::Comma) && toks_[k + 1].kind == Tok::Ident)
                    c_declared_[toks_[k + 1].sym].push_back(i);
        }
    }
}

bool Parser::c_names_differ(usize then, usize here, usize end) {
    if (c_declared_.empty()) list_c_declarations();
    auto declaration = [&](u32 sym, usize before) {
        const auto it = c_declared_.find(sym);
        if (it == c_declared_.end()) return usize(0);
        const auto next = std::ranges::lower_bound(it->second, before);
        const usize at = next == it->second.begin() ? 0 : *std::prev(next);
        if (unit_langs_ && lang_at(before)) return at;
        const auto start = std::ranges::upper_bound(tu_starts_, before);
        return start == tu_starts_.begin() || *std::prev(start) <= at ? at : 0;
    };
    for (usize k = here; k < end; ++k) {
        if (toks_[k].kind != Tok::Ident) continue;
        const usize now = declaration(toks_[k].sym, here), was = now ? declaration(toks_[k].sym, then) : 0;
        if (!was || was == now) continue;
        if (const auto [known, fresh] = tu_meanings_.try_emplace({was, now}, false); !fresh) {
            if (known->second) return true;
            continue;
        }
        usize semi = now;
        while (toks_[semi].kind != Tok::Semi && toks_[semi].kind != Tok::Eof) semi = past_group(semi);
        if (tu_first_difference(was, now, true) != SIZE_MAX
            || tu_names_differ(was, now, toks_[k].sym, semi, Cuda::on()) || c_names_differ(was, now, semi))
            return tu_meanings_[{was, now}] = true;
    }
    return false;
}

#endif
bool Parser::weak_definition() const { return var_attrs_ && (var_attrs_->fn & FnAttr::Weak); }
void Parser::add_section(Var* g, u32 s) {
    if (!s || g->tls) return;
    StringView n = interner().name(s - 1);
    for (StringView startup : {".init_array", ".fini_array", ".preinit_array", ".ctors", ".dtors"})
        if (n.starts_with(startup)) fatal_unsupported(g->loc, Unsupported::startup_sections);
    prog_.section_vars.push_back({g, s - 1});
}
bool Parser::weak_attr_ahead() const {
    for (const LexResult::AttrRec& r : lx_.attrs)
        if ((r.fn & FnAttr::Weak) && r.at > pos_
            && none_of(toks_.begin() + pos_, toks_.begin() + r.at,
                                    [&](const Token& t) { return t.kind == Tok::Ident && t.sym == sym_tu_end_; }))
            return true;
    return false;
}

static void clear_initializer(Var* g) {
    g->data().assign(g->cdata().size(), 0);
    g->relocs().clear();
    g->has_init = g->const_init = g->ro_image = g->const_agg = false;
    g->const_value = 0;
}

bool Parser::tu_var_definition(Var* g, SrcLoc loc, bool no_init) {
    bool common = unit_common && tu_count_ < unit_common->size() ? (*unit_common)[tu_count_] : fcommon;
    bool tentative = no_init && !cxx() && common;
    bool weak = weak_definition() || weak_in_unit(g) || pragma_weak(g->name);
    bool lib = in_runtime() && interner().name(g->name) != "errno";
    auto [it, fresh] = tu_defs_.try_emplace(g, TuDef{tu_count_, pos_, loc, tentative, weak || lib});
    if (fresh || diag_quiet() || tentative) return true;
    TuDef& first = it->second;
    if (first.unit != tu_count_ && (weak || first.weak)) {
        if (weak) return false;
        clear_initializer(g);
    }
    if (first.tentative || first.weak || first.unit == tu_count_) {
        first = TuDef{tu_count_, pos_, loc, false, weak};
        return true;
    }
    if (weak_attr_ahead()) {
        tu_weak_later_.push_back({g, loc, String(interner().name(g->name))});
        return false;
    }
    diag_note_at(first.loc, "first defined in {}", diag_where(first.loc));
    fatal(loc, "multiple definition of '{}'", String(interner().name(g->name)));
}

void Parser::add_va_param(Func* f, Vec<Var*>& params) {
    if (!packs_varargs(f)) return;
    f->va = new_var(interner().intern("__ftl_va"), ptr(char_type));
    params.push_back(f->va);
}

Func* Parser::enter_body(Func* f, Vec<Var*>& params) {
    fn_ = f;
    Func* saved_label_fn = exchange(label_fn_, f);
    add_va_param(f, params);
    f->params = params;
    f->locals.clear();
    push_scope();
    return saved_label_fn;
}

void Parser::declare_params(Func* f, ListRef<Var*> params, const Var* lambda_self) {
    ret_slot_ = nullptr;
    for (Var* p : params) {
        f->locals.push_back(p);
        if (p->name == sym_ret_) ret_slot_ = p;
        else if (p->name && p != lambda_self) declare(p->name, EntryKind::Var, p, 0, f->loc);
    }
    declare_packs(f->pack_syms());
}

void Parser::function_body(Func* f, Vec<Var*>& params) {
    if (!f->def_loc.line) f->def_loc = peek().loc();
    if (f->runtime && !in_runtime()) f->user_def = true;
    if (!f->cls && !in_runtime() && interner().name(f->name) == "malloc") user_malloc_ = true;
    if (!cxx()) f->constexpr_kind = 0;
    Override saved_class(cur_class_, cur_class_);
    Override saved_this(this_var_, this_var_);
    cur_class_ = nullptr;
    this_var_ = nullptr;
    Func* saved_label_fn = enter_body(f, params);
    declare_params(f, params);
    Vec<Stmt*> pre;
    if (!cxx())
        for (Var* p : params) {
            if (!param_size_effects_.empty())
                if (auto it = param_size_effects_.find(p); it != param_size_effects_.end()) {
                    pre.push_back(expr_stmt(cast(it->second, void_type), it->second->loc));
                    param_size_effects_.erase(it);
                }
            if (p->ty->is_ptr() && has_vla(p->ty->base))
                if (Expr* e = freeze_vla_bounds(p->ty, f->loc)) pre.push_back(expr_stmt(e, f->loc));
        }
    if (wall_ && cxx() && !f->lazy && !in_runtime() && warn_on(Warn::UseAfterMove)) body_at_[f] = pos_;
#if FTLC_CUDA
    if (Cuda::on()) [[unlikely]] check_kernel_result(f);
#endif
    f->body = f->attrs & FnAttr::Naked ? naked_body(f) : function_block(depth());
#if FTLC_CUDA
    if (Cuda::device() && Cuda::is_kernel(f)) Cuda::files_of[f] = {.file = u32(tu_count_ + 1)};
#endif
    if (!pre.empty()) {
        if (f->body->kind == StmtKind::Block)
            f->body->list().insert(f->body->list().begin(), pre.begin(), pre.end());
    }
    if (f->ty->base == auto_ret_ || f->ty->base == auto_ref_ret_ || f->ty->base == decltype_auto_ret_)
        f->ty->base = void_type;
    pop_scope();
    fn_ = nullptr;
    label_fn_ = saved_label_fn;
}

Stmt* Parser::function_block(u32 fn_depth) {
#if FTLC_CUDA
    if (Cuda::device() && !Cuda::file_rules.empty()) Cuda::body_rules[fn_] = rules_here();
#endif
    usize diag_body_start = pos_;
    int diag_errs = diag_error_events();
    outer_bodies_.push_back({nrvo_var_, exchange(nrvo_flag_, nullptr), std::move(nrvo_stmts_),
                             std::move(break_depth_), std::move(cont_depth_), std::move(switches_),
                             std::move(body_labels_), std::move(body_label_uses_), label_fn_, exc_boundary_,
#if FTLC_CUDA
                             fn_depth_, nrvo_ok_, member_fn_depth_, member_fn_class_, member_fn_,
                             exchange(open_tries_, {})});
#else
                             fn_depth_, nrvo_ok_, member_fn_depth_, member_fn_class_});
#endif
    label_fn_ = fn_;
    fn_depth_ = fn_depth;
    if (fn_ && fn_->cls && fn_->cls->is_struct() && !fn_->cls->sd->is_closure)
#if FTLC_CUDA
        member_fn_depth_ = fn_depth, member_fn_class_ = fn_->cls, member_fn_ = fn_;
#else
        member_fn_depth_ = fn_depth, member_fn_class_ = fn_->cls;
#endif
    exc_boundary_ = ctor_live_mark_ != SIZE_MAX ? ctor_live_mark_ : live_.size();
    ctor_live_mark_ = SIZE_MAX;
    nrvo_var_ = nullptr;
    nrvo_ok_ = true;
    Stmt* b;
    usize after;
    ContractBody* checked = contracts_of(fn_) ? contract_body_begin() : nullptr;
    if (!fn_try_pending_ && has_coro_ && !in_runtime() && coroutine_body(&after)) {
        b = body_block();
        pos_ = after;
    } else if (fn_try_pending_ || (cxx() && is_ident(S_try) && peek(1).kind == Tok::LBrace)) {
        SrcLoc tl = peek().loc();
        if (!fn_try_pending_) next();
        Vec<Stmt*> prefix = std::move(fn_try_prefix_);
        bool rethrow = fn_try_rethrow_
            || (fn_ && fn_->cls && fn_->cls->sd && (fn_ == fn_->cls->sd->dtor || fn_ == fn_->cls->sd->full_dtor));
        fn_try_pending_ = fn_try_rethrow_ = false;
        fn_try_prefix_.clear();
        b = block_of({try_stmt(tl, &prefix, rethrow)}, tl);
    } else {
        b = body_block();
    }
    if (fn_ && !in_runtime()) {
        UnorderedSet<u32> known;
        if (!body_label_uses_.empty()) known.insert(body_labels_.begin(), body_labels_.end());
        for (auto [l, at] : body_label_uses_)
            if (known.insert(l).second) {
                StringView n = interner().name(l);
                error(at, "label '{}' used but not defined", n);
            }
        if (diag_error_events() != diag_errs) fn_->body_errors = true;
        finish_function_warnings(fn_, b, diag_body_start, diag_errs);
    }
    bool nrvo = nrvo_var_ && nrvo_ok_;
    if (nrvo) {
        nrvo_var_->in_return_slot = true;
        for (Stmt* s : nrvo_stmts_) s->kind = StmtKind::Empty;
    }
    if (nrvo_flag_)
        b->list().insert(b->list().begin(), expr_stmt(assign(var_ref(nrvo_flag_, {}), int_lit(nrvo ? 1 : 0, int_type)), {}));
    if (checked) [[unlikely]] b = contract_body_end(checked, b);
    leave_bodies(outer_bodies_.size() - 1);
    return b;
}

void Parser::leave_bodies(usize n) {
    OuterBody& o = outer_bodies_[n];
    fn_depth_ = o.fn_depth, nrvo_var_ = o.nrvo_var, nrvo_flag_ = o.nrvo_flag, nrvo_ok_ = o.nrvo_ok;
#if FTLC_CUDA
    member_fn_depth_ = o.member_fn_depth, member_fn_class_ = o.member_fn_class, member_fn_ = o.member_fn;
#else
    member_fn_depth_ = o.member_fn_depth, member_fn_class_ = o.member_fn_class;
#endif
    nrvo_stmts_ = std::move(o.nrvo_stmts);
    break_depth_ = std::move(o.break_depth), cont_depth_ = std::move(o.cont_depth), switches_ = std::move(o.switches);
    body_labels_ = std::move(o.labels), body_label_uses_ = std::move(o.label_uses);
#if FTLC_CUDA
    label_fn_ = o.label_fn, exc_boundary_ = o.exc_boundary, open_tries_ = std::move(o.open_tries);
#else
    label_fn_ = o.label_fn, exc_boundary_ = o.exc_boundary;
#endif
    outer_bodies_.resize(n);
}

Func* Parser::global_init_func() {
    if (!global_init_) {
        global_init_ = arena().make<Func>();
        global_init_->name = interner().intern("__ftl_global_init");
        global_init_->ty = func(void_type, {}, false);
        global_init_->body = mk_stmt(StmtKind::Block, {});
        global_init_->is_noexcept = global_init_->strict_noexcept = cxx();
        prog_.funcs.push_back(global_init_);
    }
    return global_init_;
}

void Parser::static_member_definition(Var* g, SrcLoc dloc, bool lazy) {
    g->undefined = false;
    bool was_ref = g->referenced;
    usize n_objs = static_objs_.size();
    Override defer(constinit_lazy_, lazy);
    struct TlsRedirect {
        Parser* p;
        Var* g;
        bool on;
        Func* saved;
        usize before;
        ~TlsRedirect() {
            if (!on) return;
            if (p->global_init_->body->list().size() > before) g->tls_dyn = true;
            p->global_init_ = saved;
        }
    } redirect{this, g, g->tls && cxx() && !in_runtime(), global_init_, 0};
    if (redirect.on) global_init_ = tls_lazy_func(dloc), redirect.before = global_init_->body->list().size();
    usize tm = temps_.size();
    Expr* init = nullptr;
    Override saved_fn(fn_, global_init_func());
    Vec<Expr*> args;
    bool paren = false;
    if (g->ty->kind == TypeKind::Array && g->ty->size == 0 && g->ty->count > 0 && g->ty->base->is_class()
        && g->ty->base->size)
        g->ty = array(g->ty->base, g->ty->count);
    if ((g->ty->is_class() || g->ty->kind == TypeKind::Array) && g->cdata().size() < g->ty->size)
        g->data().resize(g->ty->size, 0);
    if (at_load()) {
        load_variable(g->name, g->ty, false, g->is_const, dloc, g);
        return;
    }
    if (cxx() && g->has_init && is(Tok::Semi)) return;
    if (accept(Tok::Assign)) init = initializer();
    else if (is(Tok::LBrace)) init = initializer(), enum_direct_list(g->ty, init);
    else if (is(Tok::LParen)) args = parse_args(), paren = true, drop_string_allocator(g->ty, args);
    if (paren && args.size() == 1 && g->ty->kind == TypeKind::Ref) init = args[0], paren = false;
    bool dflt = !init && !paren && (init = default_class_array_init(g->ty, dloc));
    complete_static_array(g, init);
    if (init && g->ty->kind == TypeKind::Ref) {
        if (Expr* c = static_ref_init(g, init, dloc)) global_init_->body->list().push_back(expr_stmt(c, dloc));
        init = nullptr;
    } else if (cxx() && g->ty->is_class()
               && (paren || (init && !constant_init(init)) || (!init && needs_construction(g->ty))
                   || (init && (needs_construction(g->ty) || g->ty->needs_zero_init()))
                   || (init && init->kind == ExprKind::InitList && !g->ty->sd->bases.empty()))) {
        Vec<Expr*> none;
        Expr* c = paren ? construct(g->ty, var_ref(g, dloc), args, dloc)
            : init      ? init_object(g, init, dloc)
                        : construct(g->ty, var_ref(g, dloc), none, dloc);
        if (!c && paren) c = aggregate_init(var_ref(g, dloc), paren_list(args, dloc));
        if (!c) fatal(dloc, "cannot initialize the static member '{}'", String(interner().name(g->name)));
        if (constinit_dynamic(g, c, dloc); !constant_initialization(g, c))
            push_static_init(g, register_static_dtor(g, c, dloc), dloc, lazy, was_ref);
        init = nullptr;
    } else if (cxx() && g->ty->is_owning()) {
        if (init && !paren) check_owning_init(g->ty, init, OwnInit::Copy);
        if (Expr* c = paren ? owning_ctor(g, args, dloc) : init ? assign(var_ref(g, dloc), init) : nullptr)
            push_static_init(g, c, dloc, lazy, was_ref);
        init = nullptr;
    } else if (cxx() && is_ctor_class_array(g->ty, init)) {
        Expr* c = constinit_dynamic(g, class_array_init(var_ref(g, dloc), init, dloc, dflt), dloc);
#if FTLC_CUDA
        if (!constant_initialization(g, c))
            push_static_init(g, register_static_dtor(g, c, dloc), dloc, lazy, was_ref);
#else
        push_static_init(g, register_static_dtor(g, c, dloc), dloc, lazy, was_ref);
        init = nullptr;
    } else if (init && !paren && cxx() && g->ty->kind == TypeKind::Array && g->ty->elem()->is_owning()) {
        Expr* c = check_init(g->ty, init);
        Expr* seq = elementwise_init(var_ref(g, dloc), c, dloc);
        if (!seq) fatal(dloc, "cannot initialize the static member '{}'", String(interner().name(g->name)));
        push_static_init(g, seq, dloc, lazy, was_ref);
#endif
        init = nullptr;
    } else if (paren) {
        init = arg_at(args, 0);
    }
    if (init) {
        Expr* c = check_init(g->ty, init);
#if FTLC_CUDA
        if (constant_init(c) && !g->ty->elem()->is_owning()) {
#else
        if (constant_init(c)) {
#endif
            write_const(g, g->ty, c, 0);
            g->has_init = true;
        } else if (cxx() && (g->ty->is_ptr() || (g->ty->is_arith() && !is_sf(g->ty) && !is_i128(g->ty)))
                   && const_eval_into(g, assign(var_ref(g, dloc), c), g->data())) {
            g->has_init = true;
        } else if (cxx() && g->ty->kind == TypeKind::Array && c->kind == ExprKind::InitList) {
            Expr* seq = elementwise_init(var_ref(g, dloc), c, dloc);
            if (seq && const_eval_into(g, seq, g->data())) g->has_init = true;
            else if (seq) push_static_init(g, constinit_dynamic(g, seq, dloc), dloc, lazy, was_ref);
        } else {
            push_static_init(g, constinit_dynamic(g, assign(var_ref(g, dloc), c), dloc), dloc, lazy, was_ref);
        }
    }
    global_temps(tm, dloc);
    static_dtor_only(g, n_objs, dloc, lazy, was_ref);
}

bool Parser::constant_initialization(Var* g, Expr*& c) {
#if FTLC_CUDA
    Type* ty = g->ty->elem();
#else
    Type* ty = g->ty;
#endif
    bool dtor = ty->is_class() && destroy_runs_code(ty);
    if (!cxx() || !ty->is_class() || !ty->sd || (dtor && g->tls) || !ty->sd->vbases.empty())
        return false;
    ce_no_ptr_int_ = true;
    bool ok = !never_constant(c, g) && const_eval_into(g, c, g->data());
    ce_no_ptr_int_ = false;
    if (!ok) return false;
    g->has_init = true;
    if (dtor) c = int_lit(0, int_type, g->loc);
    return !dtor;
}

Expr* Parser::constinit_dynamic(Var* g, Expr* c, SrcLoc loc) {
    if (constinit_vars_.empty() || !constinit_vars_.contains(g) || in_runtime() || in_pattern_) return c;
    if (constinit_lazy_) return constinit_later_.push_back({g, c}), c;
    Vec<u8> img = g->data();
    Vec<Var::Reloc> relocs;
    Override npi(ce_no_ptr_int_, false);
    Override strict(ce_strict_, true);
    if ((c && const_eval_into(g, c, img, &relocs)) || !ce_hard_) return c;
    explain_const_failure();
    StringView name = interner().name(g->name);
    name = name.substr(0, name.find('.'));
    fatal(loc, "'constinit' variable '{}' does not have a constant initializer", name);
}

Expr* Parser::register_static_dtor(Var* g, Expr* c, SrcLoc loc) {
    Type* et = g->ty->elem();
    if (!destroy_runs_code(g->ty)) return c;
    if (in_runtime() && et->is_class() && (derives_from_named(et, "ios_base") || derives_from_named(et, "basic_streambuf")))
        return c;
    if (!static_seq_) static_seq_ = new_global("__ftl_static_seq", long_type);
    Var* guard = new_global(String(interner().name(g->name)) + ".guard", long_type);
    c = comma(
        c,
        assign(
            var_ref(static_seq_, loc), binary(ExprKind::Add, var_ref(static_seq_, loc), int_lit(1, long_type), loc)
        )
    );
    c = comma(c, assign(var_ref(guard, loc), var_ref(static_seq_, loc)));
    static_objs_.push_back({g, guard});
    if (g->tls) {
        guard->tls = true;
        tls_objs_.push_back({g, guard});
    }
    return c;
}

bool Parser::constant_init(Expr* e) {
    switch (e->kind) {
        case ExprKind::Int:
        case ExprKind::Float:
        case ExprKind::Str: return true;
        case ExprKind::Cast:
        case ExprKind::AddrOf: return e->a->kind == ExprKind::Str;
        case ExprKind::InitList:
            for (Expr* a : e->args())
                if (!constant_init(a)) return false;
            return true;
        default: return false;
    }
}

void Parser::static_dtor_only(Var* g, usize n_objs, SrcLoc loc, bool lazy, bool was_ref) {
    if (!cxx() || in_runtime() || !g || !g->global || g->alias || g->const_agg || static_objs_.size() > n_objs) return;
    Type* et = g->ty->elem();
    if (!et->is_struct()) return;
    for (const StaticObj& so : static_objs_)
        if (so.obj == g) return;
    if (!destroy_runs_code(g->ty)) return;
    Override saved(fn_, global_init_func());
    push_static_init(g, register_static_dtor(g, cast(int_lit(0, int_type, loc), void_type), loc), loc, lazy, was_ref);
}

void Parser::to_static(Var* v, Func* f, const String& prefix) {
    f->locals.erase_value(v), std::erase(temps_, v);
    v->name = interner().intern(prefix + "." + std::to_string(static_counter_++));
    v->global = true, v->is_temp = false, v->data().assign(v->ty->size, 0);
    prog_.globals.push_back(v);
}

Expr* Parser::static_ref_temps(usize rb, usize tm, Func* f, SrcLoc loc) {
    Expr* seq = nullptr;
    for (usize k = rb; k < ref_bound_.size(); ++k)
        if (Expr* x = temp_root(ref_bound_[k], tm); x && x->kind == ExprKind::Var && x->var->is_temp
            && (std::find(temps_.begin() + tm, temps_.end(), x->var) != temps_.end()
                || (!x->var->global && contains(f->locals, x->var)))) {
            to_static(x->var, f, "__ref");
            Expr* r = register_static_dtor(x->var, cast(int_lit(0, int_type, loc), void_type), loc);
            seq = comma(seq, r);
        }
    ref_bound_.resize(min(ref_bound_.size(), rb));
    return seq;
}

void Parser::global_var(u32 name, Type* ty, DeclSpec& ds, SrcLoc loc) {
    if (tu_main_lines_ && ds.is_extern && cxx()) [[unlikely]]
        if (u32 r = parse_setup.line_reads ? read_of_line(loc.line) : 0) extern_reads_[u64{cur_ns_} << 32 | name].push_back(r);
    LexResult::AttrRec attrs = in_runtime() ? LexResult::AttrRec{} : attrs_in(ds.from, pos_);
    Override attrs_of(var_attrs_, &attrs);
#if FTLC_CUDA
    if (ds.is_constinit && (!ds.const_kw || ty->elem()->is_ptr())) ds.is_constexpr = false;
#else
    if (ds.is_constinit && !ds.const_kw) ds.is_constexpr = false;
#endif
    if (cxx() && !ds.is_extern && ty->is_struct() && !ty->sd->complete && !ty->sd->lazy)
        diag_kind(DiagKind::IncompleteType, {{DiagEntity::Type, ty}}),
            fatal(loc, "variable has incomplete type '{}'", Types::display(ty));
    usize tm = temps_.size();
    usize n_objs = static_objs_.size();
    if (!ds.is_tls || !cxx() || in_runtime()) {
        usize code = global_init_ ? global_init_->body->list().size() : 0, rb = ref_bound_.size();
        Var* outer_il = exchange(last_il_array_, nullptr);
        bool braced = is(Tok::LBrace) || (is(Tok::Assign) && toks_[pos_ + 1].kind == Tok::LBrace);
        global_var_init(name, ty, ds, loc);
        if (exchange(init_abandoned_, false)) temps_.resize(tm), ref_bound_.resize(rb);
        if (Expr* e = global_init_ ? static_ref_temps(rb, tm, global_init_, loc) : nullptr)
            if (Stmt* s = global_init_->body->list().size() > code ? global_init_->body->list().back() : nullptr;
                s && s->kind == StmtKind::Expr)
                s->expr = comma(s->expr, e);
        if (Var* g = global_named(name); cxx() && g && braced && last_il_array_ && is_init_list(Types::unqual(unref(g->ty))))
            for (Var* a : with_nested_lists({last_il_array_})) {
                to_static(a, global_init_, "__il");
                Expr* r = register_static_dtor(a, cast(int_lit(0, int_type, loc), void_type), loc);
                if (Stmt* s = global_init_->body->list().empty() ? nullptr : global_init_->body->list().back();
                    s && s->kind == StmtKind::Expr)
                    s->expr = comma(s->expr, r);
            }
        last_il_array_ = outer_il;
        global_temps(tm, loc);
        if (!ds.is_extern) static_dtor_only(global_named(name), n_objs, loc);
        if (attrs.init_prio && cxx() && global_init_)
            if (usize end = global_init_->body->list().size(); end > code)
                init_prio_code_.push_back({attrs.init_prio, code, end});
        return;
    }
    Func* ti = tls_lazy_func(loc);
    usize before = ti->body->list().size();
    Override saved(global_init_, ti);
    global_var_init(name, ty, ds, loc);
    if (exchange(init_abandoned_, false)) temps_.resize(tm);
    global_temps(tm, loc);
    if (!ds.is_extern) static_dtor_only(global_named(name), n_objs, loc);
    if (ti->body->list().size() > before)
        if (const Entry* e = lookup(name); e && e->kind == EntryKind::Var) static_cast<Var*>(e->p)->tls_dyn = true;
}

void Parser::global_temps(usize mark, SrcLoc loc) {
    if (temps_.size() <= mark) return;
    Override saved_fn(fn_, global_init_func());
    if (Expr* d = flush_temps(mark)) {
        Vec<Stmt*>& list = global_init_->body->list();
        if (!lazy_statics_.empty() && lazy_statics_.back().fn == global_init_ && lazy_statics_.back().index + 1 == list.size()
            && list.back()->kind == StmtKind::Expr)
            list.back()->expr = comma(list.back()->expr, d);
        else
            list.push_back(expr_stmt(d, loc));
    }
}

static bool holds_reference(const Type* ty) {
    while (ty->kind == TypeKind::Array) ty = ty->base;
    return ty->is_class() && ty->sd && any_of(ty->sd->fields, [](const Field& f) {
               return f.ty->kind == TypeKind::Ref || holds_reference(f.ty);
           });
}

bool Parser::decl_const(const Type* ty, const DeclSpec& ds) {
    if (ds.is_constexpr) return true;
    while (ty->kind == TypeKind::Array) ty = ty->base;
    return ds.is_const && ty->kind != TypeKind::Ptr && ty->kind != TypeKind::Ref && !ty->mem_of;
}

bool Parser::const_object(Type* ty, const DeclSpec& ds) const {
    Type* et = ty->elem();
    if (et->vol || et->atomic || ((et->cv | ds.cv) & Type::cv_volatile) || (et->is_struct() && et->sd && et->sd->has_volatile))
        return false;
    return (et->cv & Type::cv_const) || (ds.is_const && et->kind != TypeKind::Ptr && et->kind != TypeKind::Ref && !et->mem_of);
}

void Parser::check_global_redecl(u32 name, Type* ty, DeclSpec& ds, SrcLoc loc) {
    bool init = is(Tok::Assign) || (cxx() && (is(Tok::LBrace) || is(Tok::LParen)));
    bool defines = init || (cxx() && !ds.is_extern && !ds.is_inline);
    bool is_const = cxx() ? ds.is_const : c_decl_const_;
    GlobalDecl now{tu_count_, ty, loc, init, defines, is_const, ds.static_kw, pos_};
    bool one_ns = !cxx() || (user_extern_c_ && !decl_internal_);
    auto [it, fresh] = global_decls_.try_emplace(u64{one_ns ? 0 : cur_ns_} << 32 | name, now);
    GlobalDecl& d = it->second;
    if (fresh || d.unit != tu_count_) {
        d = now;
        return;
    }
    if (d.pos == pos_) return;
    String n(interner().name(name));
    Type *a = Types::unqual(d.ty), *b = Types::unqual(ty);
    bool placeholder = ds.is_auto || is_ctad_placeholder(ty) || is_fn_ctad(ty) || is_ctad_placeholder(d.ty)
        || is_fn_ctad(d.ty) || d.ty->kind == TypeKind::Void || ty->kind == TypeKind::Void;
    if (a->kind == TypeKind::Array && b->kind == TypeKind::Array && (a->count < 0 || b->count < 0))
        a = Types::unqual(a->base), b = Types::unqual(b->base);
    if (!placeholder && (!same_type(a, b) || (d.is_const != is_const && a->kind != TypeKind::Array))) {
        diag_note_at(d.loc, "previous declaration of '{}'", n);
        auto shown = [](Type* t, bool c) { return String(c && !(t->cv & Type::cv_const) ? "const " : "") + Types::display(t); };
        fatal(loc, "conflicting types for '{}' ('{}', declared before as '{}')", n,
              shown(ty, is_const), shown(d.ty, d.is_const));
    }
    if (ds.static_kw && !d.is_static) {
        diag_note_at(d.loc, "previous declaration of '{}'", n);
        fatal(loc, "static declaration of '{}' follows non-static declaration", n);
    }
    if (!cxx() && d.is_static && !ds.static_kw && !ds.is_extern) {
        diag_note_at(d.loc, "previous declaration of '{}'", n);
        fatal(loc, "non-static declaration of '{}' follows static declaration", n);
    }
    if (defines && (cxx() ? d.defined : d.init && init)) {
        diag_note_at(d.loc, "previous definition of '{}'", n);
        fatal(loc, "redefinition of '{}'", n);
    }
    if (ty->kind != TypeKind::Array || ty->count >= 0) d.ty = ty;
    if (!d.defined || (cxx() ? defines : init)) d.loc = loc;
    d.init |= init;
    d.defined |= defines;
    d.pos = pos_;
}

void Parser::global_var_init(u32 name, Type* ty, DeclSpec& ds, SrcLoc loc) {
    Override cx_init(c_constexpr_init_, !cxx() && ds.is_constexpr);
    if (!unit_hidden_vars_.empty() && !lx_.asm_labels.empty() && !asm_label_target(name, loc))
        if (u32 label = asm_label(name, loc); label && unit_hidden_vars_.contains(label))
            outer_var(label, 0, ty, ds.is_tls, false, loc);
    if (const Entry* te = asm_label_target(name, loc))
        if (const Entry* own = lookup(name); !own || own->depth != 0 || own->ns != cur_ns_)
            declare(name, EntryKind::Var, te->p, 0, loc);
    if (!in_runtime() && (cxx() ? user_extern_c_ : !extern_c_vars_.empty())) [[unlikely]]
        if (auto [it, fresh] = extern_c_vars_.try_emplace(name, cur_ns_);
            (fresh && cur_ns_ ? 0 : it->second) != cur_ns_ && !lookup_in(cur_ns_, name, false)
            && !unit_hidden_vars_.contains(u64{cur_ns_} << 32 | name)) {
            u32 ns = fresh ? 0 : it->second;
            const Entry* te = lookup_in(ns, name, false);
            if (Var* v = !te                                        ? unhide_var(name, ns)
                         : te->kind == EntryKind::Var && te->depth == 0 ? static_cast<Var*>(te->p)
                                                                        : nullptr)
                declare(name, EntryKind::Var, v, 0, loc);
        }
#if FTLC_CUDA
    if (Cuda::on()) [[unlikely]] unhide_c_variable(name, loc);
#endif
    if (u32 to = var_attrs_ && var_attrs_->alias ? var_attrs_->alias - 1 : name; to != name && !in_runtime()) {
        const Entry* te = lookup(to);
        StringView n = interner().name(name), tn = interner().name(to);
        if (!te)
            for (const auto& [key, label] : lx_.asm_labels)
                if (label == to) te = lookup(u32(key >> 32));
        if (!te || te->kind != EntryKind::Var || te->depth != 0 || !static_cast<Var*>(te->p)->global)
            fatal(loc, "'{}' aliased to undefined variable '{}' (the alias target must be defined before)",
                  n, tn);
        if (is(Tok::Assign)) fatal(loc, "'{}' defined both normally and as an alias", n);
        void* target = te->p;
        if (const Entry* own = lookup(name); own && own->kind == EntryKind::Var && own->depth == 0) {
            if (own->p == target) return;
            if (Var* ov = static_cast<Var*>(own->p); !ov->has_init && !ov->alias && ov->global
                && same_type(Types::unqual(ov->ty), Types::unqual(static_cast<Var*>(target)->ty))) {
                ov->alias = static_cast<Var*>(target), ov->undefined = false;
                std::erase(prog_.globals, ov);
                prog_.global_aliases.push_back(ov);
                return;
            }
            fatal(loc, "'{}' was declared before its alias attribute: declare it as an alias first",
                  n);
        }
        Var* tv = static_cast<Var*>(target);
        if (!same_type(Types::unqual(ty), Types::unqual(tv->ty))) {
            Var* g = new_var(name, ty);
            g->loc = loc;
            g->global = true;
            g->alias = tv;
            g->is_const = cxx() ? decl_const(ty, ds) : c_decl_const_;
            tv->referenced = tv->addr_taken = tv->written = true;
            tv->const_init = tv->ro_image = false;
            prog_.global_aliases.push_back(g);
            target = g;
        }
        declare(name, EntryKind::Var, target, 0, loc);
        return;
    }
    bool own = decl_internal_ && !collecting_ && in_tu_main(loc);
    if (own)
        if (auto it = global_decls_.find(u64{cxx() ? cur_ns_ : 0} << 32 | name); it != global_decls_.end())
            own = it->second.unit != tu_count_;
    own |= !own && decl_internal_ && tu_main_lines_ && header_static_again(lookup(name), loc);
    if (!in_runtime()) {
        if (!unit_hidden_vars_.empty() && !decl_internal_
            && unit_hidden_vars_.contains(u64{cxx() ? cur_ns_ : 0} << 32 | name))
            if (const Entry* o = lookup(name);
                !(o && o->depth == 0 && o->kind == EntryKind::Var && o->ns == cur_ns_) || header_static_unseen(o))
                if (Var* h = unhide_var(name)) declare(name, EntryKind::Var, h, 0, loc);
        own |= !decl_internal_ && header_static_unseen(lookup(name));
        check_global_redecl(name, ty, ds, loc);
    }
    bool dynamic = cxx()
        && (!in_runtime()
            || (ds.is_constexpr && ty->is_class() && ty->sd && !ty->sd->fields.empty()
                && ((is(Tok::LBrace) && peek(1).kind == Tok::RBrace) || is(Tok::Semi)))
            || (ds.is_constexpr && ty->is_class() && is(Tok::Assign) && peek(1).kind != Tok::LBrace)
            || (ds.is_inline && ty->is_class() && ty->sd && ty->sd->polymorphic));
    bool c_const = c_decl_const_;
    if (dynamic) fn_ = global_init_func();
    auto declare_global = [&] {
        Var* g = new_var(name, ty);
        g->loc = loc;
        g->global = true;
        g->tls = ds.is_tls;
        g->is_const = cxx() ? decl_const(ty, ds) : c_const;
        g->own_name = !in_runtime() && (decl_internal_ || (cur_ns_ && !user_extern_c_));
        g->data().assign(ty->size, 0);
        declare(name, EntryKind::Var, g, 0, loc);
        prog_.globals.push_back(g);
#if FTLC_CUDA
        if (Cuda::on() && !in_runtime() && cur_ns_ && !user_extern_c_) [[unlikely]]
            Cuda::variable_symbols[g] = cuda_symbol(g, nullptr);
        if (Cuda::on() && !in_runtime()) [[unlikely]] Cuda::own_units[g] = static_cast<u32>(tu_count_);
        if (Cuda::relocatable && (ds.is_static || (cur_ns_ && !nss_[cur_ns_].sym))) Cuda::file_variables.insert(g);
#endif
        return g;
    };
    struct DynamicInit {
        Parser* p;
        usize statics, code;
        ~DynamicInit() {
            if (p->header_statics_.size() <= statics) return;
            if (p->global_init_ && p->global_init_->body->list().size() > code) p->header_statics_.resize(statics);
            else
                for (usize i = statics; i < p->header_statics_.size(); ++i)
                    p->header_statics_[i].second->header_code_use = false;
        }
    } dynamic_init{this, header_statics_.size(), global_init_ ? global_init_->body->list().size() : 0};
    struct LeaveInit {
        Parser* p;
        ~LeaveInit() { p->fn_ = nullptr; }
    } leave_init{this};
    Expr* init = nullptr;
    Vec<Expr*> args;
    bool paren = false;
    if (at_load()) {
        const Entry* prev = own || ds.is_auto ? nullptr : lookup(name);
        Var* into = prev && !prev->rt && prev->kind == EntryKind::Var && prev->depth == 0 && (!cxx() || prev->ns == cur_ns_)
            ? static_cast<Var*>(prev->p)
            : nullptr;
        if (into && (into->has_init || !(into->undefined || into->weak_undef))) into = nullptr;
        if (into) {
            unit_shared(into, loc);
            if (tu_main_lines_ && !ds.is_inline && !decl_internal_) tu_var_definition(into, loc, false);
        }
        if (Var* g = load_variable(name, ty, ds.is_auto, ds.is_const || ds.is_constexpr, loc, into)) {
            if (into) g->undefined = g->weak_undef = g->tls_undef = false;
            g->tls = ds.is_tls;
            g->align = u16(max<u32>(g->align, ds.align));
            if (!into) declare(name, EntryKind::Var, g, 0, loc);
        }
        return;
    }
    if (!ds.is_auto && (cxx() ? (is(Tok::Assign) || is(Tok::LBrace)) && !ds.is_inline && !in_runtime()
                                    && ty->kind != TypeKind::Ref && !is_fn_ctad(ty) && !is_ctad_placeholder(ty)
                              : is(Tok::Assign))) {
        const Entry* prev = own ? nullptr : lookup(name);
        if (!(prev && prev->kind == EntryKind::Var && prev->depth == 0 && (!cxx() || prev->ns == cur_ns_)))
            own = false, declare_global();
    }
    usize cfrom = pos_;
    bool init_last = false, init_parens = false;
    if (accept(Tok::Assign)) {
        init_parens = paren_init(ds.decltype_auto);
        init = initializer();
        init_last = true;
    } else if (cxx() && is(Tok::LBrace))
        init = initializer(), enum_direct_list(ty, init);
    else if (cxx() && is(Tok::LParen)) {
        args = parse_args();
        drop_string_allocator(ty, args);
        paren = true;
        if (ty->kind == TypeKind::Array) {
            init = paren_list(std::move(args), loc);
            paren_array_elems(ty, init);
            args.clear();
            paren = false;
        }
    }
    if (ds.is_constexpr && !lx_.collect_uses.empty()) [[unlikely]]
        collect_in_constant(cfrom, pos_);
    if (is_ctad_placeholder(ty) && init && init->kind != ExprKind::InitList && init->ty->is_struct() && init->ty->sd
        && (init->ty->sd->tmpl == ty->tmpl || ty->tmpl->runtime)) {
        u32 tname = ty->tmpl->name;
        ty = init->ty;
        if (cxx()) same_deduced(ds.auto_first, ty, loc, interner().name(tname));
    }
    placeholder_declarator(ty, loc);
    if (ds.is_auto || ty->kind == TypeKind::Dep) {
        u8 dcv = 0;
        declared_type(ds, ty, dcv, init, args, paren, ds.auto_first, name, loc, init_last, init_parens);
    }
    ty = complete_array(ty, init);
    if (cxx() && !ds.is_typedef) check_abstract(ty, name, loc);
    const Entry* prev = own ? nullptr : lookup(name);
    if (prev && prev->rt && !in_runtime() && prev->kind == EntryKind::Var
        && !same_type(Types::unqual(static_cast<Var*>(prev->p)->ty), Types::unqual(ty)))
        prev = nullptr;
    Var* g;
    bool fresh = false;
    if (prev && prev->kind == EntryKind::Var && prev->depth == 0 && prev->ns == cur_ns_) {
        g = static_cast<Var*>(prev->p);
        unit_shared(g, loc);
        if (cxx() && tu_main_lines_ && ds.is_extern && !in_runtime() && !in_tu_main(loc)
            && any_of(tu_local_, [&](const Pair<u32, void*>& l) { return l.second == g; }))
            tu_hdr_externs_.push_back({name, cur_ns_, ty, ds.is_tls, decl_const(ty, ds)});
        if (tu_main_lines_ && (!ds.is_extern || init || paren) && !ds.is_inline && !decl_internal_
            && !tu_var_definition(g, loc, !init && !paren)) {
            init_abandoned_ = true;
            return;
        }
        if (!ds.is_extern || init || paren) g->tls_undef = false;
        if (!asm_blobs_.empty() && (init || paren) && asm_blobs_.contains(g))
            fatal(loc, "multiple definition of '{}' (file-scope asm defines it too)",
                  interner().name(name));
        if (!asm_blobs_.empty()) retype_asm_data(g, ty);
        if (g->ty->kind == TypeKind::Array && ty->kind == TypeKind::Array
            && (g->cdata().size() < ty->size || (g->ty->count < 0 && ty->count >= 0))) {
            g->ty = ty;
            g->data().resize(ty->size, 0);
        } else if (g->cdata().size() < ty->size && ty->is_struct() && Types::unqual(g->ty)->sd == ty->sd) {
            g->data().resize(ty->size, 0);
        }
        if (tu_main_lines_ && ds.is_inline && cxx() && inline_var_defined_.contains(g)) {
            init_abandoned_ = true;
            return;
        }
    } else {
        g = declare_global();
        fresh = true;
        if (tu_main_lines_ && (!ds.is_extern || init || paren) && !ds.is_inline && !decl_internal_) tu_var_definition(g, loc, !init && !paren);
    }
    if (g->header_static && g->has_init && (init || paren)) clear_initializer(g);
    g->align = u16(max<u32>(g->align, ds.align));
    if (lx_.sections) [[unlikely]]
        add_section(g, var_attrs_->section);
    if (ds.is_constinit) constinit_vars_.insert(g);
    if (!ds.is_extern || init || paren) g->undefined = g->weak_undef = false;
    else if (fresh && !in_runtime()) (weak_definition() || pragma_weak(name) ? g->weak_undef : g->undefined) = true;
    else if (g->undefined && weak_definition()) g->undefined = false, g->weak_undef = true;
    if (weak_definition() || pragma_weak(name)) made_weak(g);
    if (tu_main_lines_ && ds.is_inline && cxx() && (!ds.is_extern || init || paren)) inline_var_defined_.insert(g);
    if (cxx() && ty->kind == TypeKind::Ref) {
        if (paren && args.size() == 1) init = args[0];
        else if (paren && args.size() > 1) {
            init = paren_list(args, loc);
        }
        if (!init && ds.is_extern) {
            g->tls_undef = fresh && g->tls && !in_runtime();
            return;
        }
        if (!init) fatal(loc, "reference must be initialized");
        ref_array_elems(ty, init);
        if (ty->rref && !in_runtime() && init->kind == ExprKind::Var && !init->xvalue && !init->var->prvalue
            && !init->var->is_temp && same_type(init->ty, ty->base))
            warning(Warn::RvalueRefToLvalue, init->loc, "cannot bind rvalue reference of type '{}' to an lvalue of type '{}'",
                    Types::display(ty), Types::display(init->ty));
        if (Expr* c = static_ref_init(g, init, loc)) {
            if (!dynamic) fatal(loc, "global reference needs dynamic initialization");
            global_init_->body->list().push_back(expr_stmt(c, loc));
        }
        return;
    }
    if (cxx() && ds.is_extern && !init && !paren) {
        g->tls_undef = fresh && g->tls && !in_runtime();
        return;
    }
    if (cxx() && !init && !paren && ty->is_class() && !in_runtime() && implicit_default_ctor_deleted(ty)) [[unlikely]] {
        diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Type, ty}});
        fatal(loc, "call to deleted default constructor of '{}'{}", Types::display(ty), deleted_special_reason(ty, SmCtor));
    }
    if (dynamic && cxx()) flex_storage(g, ty, init);
    auto based = [&](auto& self, Type* t) -> bool {
        while (t->kind == TypeKind::Array) t = t->base;
        if (!t->is_class() || !t->sd || has_user_ctor(t)) return false;
        return !t->sd->bases.empty() || any_of(t->sd->fields, [&](const Field& f) { return self(self, f.ty); });
    };
    if (dynamic && ty->is_class()
        && (needs_construction(ty) || paren || (init && !constant_init(init)) || ty->needs_zero_init()
            || (cxx() && init && init->kind == ExprKind::InitList && ty->sd && (!ty->sd->bases.empty() || based(based, ty)))
            || (init && holds_reference(ty)))) {
        Expr* c;
        if (paren) {
            c = construct(ty, var_ref(g, loc), args, loc);
            if (!c) {
                Expr* list = paren_list(args, loc);
                c = aggregate_init(var_ref(g, loc), list);
            }
        } else if (init)
            c = init_object(g, init, loc);
        else {
            Vec<Expr*> none;
            c = construct(ty, var_ref(g, loc), none, loc);
        }
        if (!c) fatal(loc, "cannot initialize the global '{}'", String(interner().name(g->name)));
        bool observable = full_dtor(ty) && ty->sd->dtor_observable;
        if (ds.is_constexpr && const_eval_into(g, c, g->data())) {
            g->has_init = true;
            g->const_agg = true;
            g->ro_image = const_object(ty, ds);
            return;
        }
        if (ds.is_constexpr && !observable) constexpr_failed(name, loc);
        if (!ds.is_constexpr) {
            bool had = g->has_init;
            constinit_dynamic(g, c, loc);
            if (constant_initialization(g, c)) return;
            if (!had && g->has_init) {
                global_init_->body->list().push_back(expr_stmt(register_static_dtor(g, c, loc), loc));
                return;
            }
        }
        if (!observable && !lx_.collect_uses.empty() && first_collect(cfrom, pos_) != pos_) [[unlikely]] {
            collect_inits_.push_back({g, c, global_init_});
            return;
        }
        global_init_->body->list().push_back(expr_stmt(register_static_dtor(g, c, loc), loc));
        return;
    }
    if (paren && !args.empty()) init = args[0];
    if (dynamic && cxx() && init && init->kind == ExprKind::InitList && ty->kind == TypeKind::Array)
        init = elide_elements(ty, init);
    bool dflt = dynamic && !init && !ds.is_extern && (init = default_class_array_init(ty, loc));
    bool based_arr = dynamic && cxx() && init && init->kind == ExprKind::InitList && ty->kind == TypeKind::Array
        && based(based, ty) && !is_ctor_class_array(ty, init);
    if (Expr* el = based_arr && ty->count >= 0 ? elide_elements(ty, init) : nullptr;
        el && el->args().size() > usize(ty->count))
        fatal(el->args()[ty->count]->loc, "too many initializers");
    if (dynamic && (is_ctor_class_array(ty, init) || based_arr)) {
        Expr* c = class_array_init(var_ref(g, loc), init, loc, dflt);
        Type* et = ty->elem();
        if (based_arr && !ds.is_constexpr && !full_dtor(et)) {
            Override sv(ce_no_ptr_int_, true);
            if (const_eval_into(g, c, g->data())) return void(g->has_init = true);
        }
        if (ds.is_constexpr && const_eval_into(g, c, g->data())) {
            g->has_init = true;
            g->const_agg = true;
            g->ro_image = const_object(ty, ds);
            return;
        }
        if (ds.is_constexpr && !(full_dtor(et) && et->sd->dtor_observable)) constexpr_failed(name, loc);
        constinit_dynamic(g, c, loc);
#if FTLC_CUDA
        if (constant_initialization(g, c)) return;
#endif
        global_init_->body->list().push_back(expr_stmt(register_static_dtor(g, c, loc), loc));
        return;
    }
    if (dynamic && ty->kind == TypeKind::Array && init && init->kind == ExprKind::InitList && cxx()
        && holds_reference(ty)) {
        Expr* c = elementwise_init(var_ref(g, loc), init, loc);
#if FTLC_CUDA
        if (ds.is_constexpr && const_eval_into(g, c, g->data())) {
            g->has_init = true;
            g->const_agg = true;
            g->ro_image = const_object(ty, ds);
            return;
        }
        if (ds.is_constexpr) constexpr_failed(name, loc);
#endif
        constinit_dynamic(g, c, loc);
#if FTLC_CUDA
        if (constant_initialization(g, c)) return;
#endif
        global_init_->body->list().push_back(expr_stmt(c, loc));
        return;
    }
    if (dynamic && ty->kind == TypeKind::Array && init && init->kind == ExprKind::InitList
        && (ty->base->needs_zero_init()
            || (ty->base->is_scalar() && !constant_init(init) && !constant_init(check_init(ty, init))))) {
        Vec<u8> img;
        Vec<Var::Reloc> relocs;
        bool sv = exchange(ce_no_ptr_int_, !ds.is_constexpr);
        Expr* chk = ty->base->needs_zero_init() ? nullptr : check_init(ty, init);
        bool evaluated = chk && (ds.is_constexpr || ds.is_constinit || !never_constant(chk, g))
                         && const_eval_data(chk, ty, img, &relocs);
        ce_no_ptr_int_ = sv;
        if (evaluated) {
            g->data() = std::move(img);
            g->relocs() = std::move(relocs);
            g->has_init = true;
            g->const_agg = ds.is_constexpr;
            g->ro_image = const_object(ty, ds);
            return;
        }
        if (ds.is_constexpr && !ty->base->needs_zero_init()) constexpr_failed(name, loc);
        if (!ty->base->needs_zero_init()) constinit_dynamic(g, nullptr, loc);
        for (usize k = 0; k < init->args().size(); ++k)
            global_init_->body->list().push_back(expr_stmt(
                assign(index(var_ref(g, loc), int_lit(i64(k), long_type), loc), init->args()[k]), loc
            ));
        return;
    }
    if (ty->is_owning()) {
        if (!dynamic) fatal(loc, "a global std::string or std::vector is not supported in the runtime");
        if (init && !paren) check_owning_init(ty, init, OwnInit::Copy);
        if (Expr* c = paren ? owning_ctor(g, args, loc) : init ? assign(var_ref(g, loc), init) : nullptr)
            global_init_->body->list().push_back(expr_stmt(c, loc));
        if (Expr* d = ty->is_vector() && !g->tls ? register_static_dtor(g, nullptr, loc) : nullptr)
            global_init_->body->list().push_back(expr_stmt(d, loc));
        return;
    }
    if (init) {
        if (c_constexpr_init_) c_constexpr_overflow_check(init);
        Expr* c = check_init(ty, init);
        i64 cv;
        auto no_ptr_int = [&](auto&& f) {
            Override sv(ce_no_ptr_int_, !ds.is_constexpr);
            return f();
        };
        bool runtime = !ds.is_constexpr && dynamic && never_constant(c, g);
        if (ds.is_const && ty->is_integer() && c->kind != ExprKind::Int && !runtime) {
            if (no_ptr_int([&] { return const_eval(c, &cv); })) {
                c = int_lit(cv, ty, loc);
            } else if (ds.is_constexpr) {
                constexpr_failed(name, loc);
            } else if (runtime = ce_hard_; ce_unread_) {
            } else if (bool sv = exchange(ce_wrap_, true); ce_hard_ && const_eval(c, &cv)) {
                g->fold_only = true;
                g->const_value = cv;
                ce_wrap_ = sv;
            } else {
                ce_wrap_ = sv;
            }
        }
        if (ds.is_constexpr && dynamic && ty->is_float() && !constant_init(c)) {
            f64 dv;
            if (const_eval_float(cast(c, ty), &dv)) {
                c = mk(ExprKind::Float, ty, loc);
                c->fval = dv;
            } else {
                constexpr_failed(name, loc);
            }
        }
        Vec<u8> img;
        Vec<Var::Reloc> relocs;
        auto scalar_array = [&](Type* t) {
            while (t->kind == TypeKind::Array) t = t->base;
#if FTLC_CUDA
            return (t->is_scalar() || (t->is_class() && !full_dtor(t))) && !is_sf(t);
#else
            return (t->is_scalar() || (t->is_class() && !full_dtor(t))) && !is_sf(t) && !is_i128(t);
#endif
        };
        bool computed = dynamic && !constant_init(c);
        if (computed && ds.is_constexpr && ty->is_aggregate() && const_eval_data(c, ty, img)) {
            g->data() = std::move(img);
            g->has_init = true;
            g->const_agg = true;
            g->ro_image = const_object(ty, ds);
        } else if (computed && ds.is_constexpr && ty->is_ptr()
                   && const_eval_into(g, assign(var_ref(g, loc), c), g->data())) {
            g->has_init = true;
            g->const_agg = true;
            g->ro_image = const_object(ty, ds);
#if FTLC_CUDA
        } else if (computed && cxx() && ((ty->is_arith() && !is_sf(ty)) || ty->is_ptr())
#else
        } else if (computed && cxx() && ((ty->is_arith() && !is_sf(ty) && !is_i128(ty)) || ty->is_ptr())
#endif
                   && !runtime && no_ptr_int([&] { return const_eval_into(g, assign(var_ref(g, loc), c), g->data()); })) {
            g->has_init = true;
            g->ro_image = const_object(ty, ds);
        } else if (computed && cxx() && ty->kind == TypeKind::Array && scalar_array(ty)
                   && !runtime && no_ptr_int([&] { return const_eval_data(c, ty, img, &relocs); })) {
            g->data() = std::move(img);
            g->relocs() = std::move(relocs);
            g->has_init = true;
            g->ro_image = const_object(ty, ds);
        } else if (computed) {
            if (ds.is_constexpr && ty->is_ptr()) constexpr_failed(name, loc);
            if (ds.is_constexpr && ty->is_aggregate()) constexpr_failed(name, loc);
            constinit_dynamic(g, ty->kind == TypeKind::Array ? nullptr : assign(var_ref(g, loc), c), loc);
            auto init_at = [&](auto& self, Expr* dst, Expr* src) -> void {
                if (dst->ty->kind == TypeKind::Array && src->kind == ExprKind::InitList) {
                    for (usize k = 0; k < src->args().size(); ++k)
                        self(self, index(dst, int_lit(i64(k), long_type), loc), src->args()[k]);
                    return;
                }
                Expr* set = !cxx() || !dst->ty->is_struct() ? nullptr
                    : src->kind == ExprKind::InitList ? list_init(dst->ty, dst, src, loc) : copy_into(dst, src, loc, true);
                global_init_->body->list().push_back(expr_stmt(set ? set : assign(dst, src), loc));
            };
            init_at(init_at, var_ref(g, loc), c);
        } else {
            write_const(g, ty, c, 0);
            g->has_init = true;
            g->ro_image = const_object(ty, ds);
            if (ds.is_const && !(ds.cv & Type::cv_volatile) && !ty->vol && ty->is_integer() && c->kind == ExprKind::Int
                && !(tu_main_lines_ && weak_definition())) {
                g->const_init = true;
                g->const_value = c->ival;
            } else if (!cxx() && ds.is_constexpr
                       && (is_i128(ty) || ty->bitw > 64 || is_sf(ty) || is_cplx(ty) || ty->is_struct())
                       && c->kind == ExprKind::InitList) {
                g->const_agg = true;
            }
        }
    }
}

Expr* Parser::qualified_member(Type* cls, SrcLoc loc) {
    if (!is(Tok::Ident)) return nullptr;
    complete_lazy(cls);
    auto in_member = [&] {
        return this_var_ && cur_class_ && (cur_class_->sd == cls->sd || is_base_of(cls, cur_class_, nullptr));
    };
    auto designator = [&](u32 name) -> Expr* {
        Vec<Func*> cands;
        collect_methods(cls, name, cands);
        Vec<TemplateDef*> tds;
        class_or_base(cls, [&](Type* c) { return lazy_named(c->sd, name), static_member_templates(c, name, tds), false; });
        bool plain = tds.empty();
        Expr* r = static_fn_ref(cands, tds, loc);
        if (r && plain && !overload_refs_.contains(r)) check_func_access(cls, r->fn, loc);
        return r;
    };
    u32 name = peek().sym;
    if (cxx() && cls->is_class() && name == S_operator) {
        usize save = pos_;
        next();
        if (is_type_start(0) || is(Tok::KwBool)) {
            Type* to = conversion_type_id();
            if ((is(Tok::Amp) || is(Tok::AmpAmp)) && peek(1).kind == Tok::LParen) next();
            name = conversion_name(to);
        } else {
            name = operator_name();
        }
        --pos_;
        if (peek(1).kind != Tok::LParen && peek(1).kind != Tok::Lt) {
            if (Expr* r = designator(name)) return r;
            return rewound(save);
        }
        Vec<Func*> declared;
        collect_methods(cls, name, declared);
        if (declared.empty() && name == S_assign && cur_class_ && this_var_
            && (cur_class_->sd == cls->sd || is_base_of(cls, cur_class_, nullptr))) {
            next();
            Vec<Expr*> args = parse_args();
            if (args.size() != 1) fatal(loc, "operator= takes one argument");
            Expr* src = args[0];
            if (src->ty->is_struct() && src->ty->sd != cls->sd && is_base_of(cls, src->ty, nullptr) && src->is_lvalue()) {
                bool xv = src->xvalue && !obj_const(src);
                src = deref(upcast(addr_of(src), cls, true), loc);
                if (xv) src = as_xvalue(src);
            }
            Expr* dst = cur_class_->sd == cls->sd ? this_object(loc) : this_base_obj(cls, loc);
            return comma(assign(dst, src), dst);
        }
    }
    if (const EnumDef* es = enum_def(cls))
        if (const i64* v = enumerator_value(*es, name)) {
            next();
            if (cls == enum_open_)
                if (const Entry* e = lookup(name); e && e->kind == EntryKind::EnumConst) return enum_const_lit(*e, loc);
            return int_lit(*v, cls, loc);
        }
    if (cls->is_owning() && name == S_npos)
        if (Expr* v = static_member(cls, name, loc)) {
            next();
            return v;
        }
    if (cls->is_owning() && peek(1).kind == Tok::ColonColon)
        if (Type* inner = lib_member_type(cls, name); inner && inner->is_struct()) {
            usize save = pos_;
            pos_ += 2;
            if (Expr* q = qualified_member(inner, loc)) return q;
            pos_ = save;
        }
    if (Type* lb = cls->is_owning() && cur_class_ && this_var_ ? lib_base_type(cur_class_) : nullptr;
        lb && same_type(lb, cls)) {
        auto own = [&](Expr* a) {
            Type* b = a->ty->is_struct() ? lib_base_type(a->ty) : nullptr;
            return b && same_type(b, cls) ? lib_subobject(a) : a;
        };
        if (name == S_operator && peek(1).kind == Tok::LBrack && peek(2).kind == Tok::RBrack
            && peek(3).kind == Tok::LParen) {
            pos_ += 3;
            Vec<Expr*> args = parse_args();
            if (args.size() == 1) return index(lib_subobject(this_object(loc)), args[0], loc);
        } else if (name == S_operator && peek(1).kind == Tok::Assign && peek(2).kind == Tok::LParen) {
            pos_ += 2;
            Vec<Expr*> args = parse_args();
            if (args.size() == 1) return assign(lib_subobject(this_object(loc)), own(args[0]));
        } else if (peek(1).kind == Tok::LParen && lib_base_method(cur_class_, name)) {
            next();
            Vec<Expr*> args = parse_args();
            for (Expr*& a : args) a = own(a);
            Expr* self = lib_subobject(this_object(loc));
            return method_call(self, name, args, loc);
        }
    }
    if (!cls->has_declared_members()) return nullptr;
    if (peek(1).kind == Tok::ColonColon && cls->is_struct() && name == cls->sd->name && !cls->sd->nested_named(name)) {
        usize save = pos_;
        pos_ += 2;
        if (Expr* q = qualified_member(cls, loc)) return q;
        pos_ = save;
    }
    if (peek(1).kind == Tok::ColonColon)
        for (auto& [n, t] : cls->sd->nested)
            if (n == name && (t->is_enum || t->is_class())) {
                usize save = pos_;
                pos_ += 2;
                if (Expr* q = qualified_member(t, loc)) return q;
                if (Expr* m = no_qualified_member(t, loc)) return m;
                pos_ = save;
                break;
            }
    if (peek(1).kind == Tok::ColonColon) {
        usize save = pos_;
        --pos_;
        Type* inner = nested_type(cls);
#if FTLC_CUDA
        if (pos_ > save && is(Tok::ColonColon)) {
#else
        if (inner != cls && is(Tok::ColonColon)) {
#endif
            next();
            if (Expr* q = qualified_member(inner, loc)) return q;
        }
        return rewound(save);
    }
    auto class_tmpl = [&](auto& self, Type* c) -> bool {
        if (any_of(c->sd->nested_templates, [&](auto& p) { return p.first == name && p.second->is_class; }))
            return true;
        lazy_named(c->sd, name);
        return !own_member_named(c->sd, name) && !c->sd->nested_named(name)
            && any_of(c->sd->bases, [&](auto& b) { return b.ty->is_class() && self(self, b.ty); });
    };
    if (Type* nb = peek(1).kind == Tok::Lt ? named_base(cls, name) : nullptr;
        peek(1).kind == Tok::Lt && ((nb && nb->sd->tmpl) || class_tmpl(class_tmpl, cls))) {
        usize save = pos_;
        --pos_;
        Type* inner = nested_type(cls);
        if (inner != cls && is_dependent(inner) && !is(Tok::ColonColon) && !is(Tok::LParen) && !is(Tok::LBrace))
            return dependent_value_ref(loc);
#if FTLC_CUDA
        if (pos_ > save && is(Tok::ColonColon)) {
#else
        if (inner != cls && is(Tok::ColonColon)) {
#endif
            next();
            if (Expr* q = qualified_member(inner, loc)) return q;
        }
        pos_ = save;
    }
    bool amb_vt = false;
    if (TemplateDef* vt = nullptr; peek(1).kind == Tok::Lt
        && class_or_base(cls, [&](Type* c) {
               for (auto& [n, td] : c->sd->nested_templates)
                   if (n == name && td->is_var) return vt = td, true;
               return false;
           }, &amb_vt))
        return next(), var_template_ref(vt, loc);
    if (peek(1).kind == Tok::Lt) {
#if !FTLC_CUDA
        TemplateDef* td = nullptr;
#endif
        Vec<TemplateDef*> tds;
#if FTLC_CUDA
        member_templates_of(cls, name, false, tds);
        if (!tds.empty()) {
#else
        Vec<Type*> todo{cls};
        for (usize i = 0; i < todo.size() && !td; ++i) {
            lazy_named(todo[i]->sd, name);
            for (TemplateDef* m : todo[i]->sd->member_templates)
                if (m->name == name) td = m, tds.push_back(m);
            if (td) using_member_templates(todo[i], name, tds);
            for (const BaseSpec& b : todo[i]->sd->bases)
                if (b.ty->is_struct()) todo.push_back(b.ty);
        }
        if (td) {
#endif
            next();
#if FTLC_CUDA
            Vec<TArg> targs = parse_template_arg_list(tds.back(), &tds);
#else
            Vec<TArg> targs = parse_template_arg_list(td, &tds);
#endif
            if (!is(Tok::LParen))
                if (Expr* r = static_member_template_ref(tds, targs, loc)) return r;
            auto args = parse_args();
            bool member = in_member();
            Func* f = member_template_for(tds, args, targs, member ? this_object(loc) : nullptr, loc);
            if (!f) fatal(loc, "no matching member template");
            if (view_on_) [[unlikely]]
                note_call(f, {}, nullptr, args, loc);
            if (member && f->cls && !f->is_static) args.insert(args.begin(), this_object(loc));
            return call_func(f, std::move(args), loc);
        }
        if (auto gl = name == S_operator_call && cls->sd->is_closure ? generic_lambdas_.find(cls->sd)
                                                                        : generic_lambdas_.end();
            gl != generic_lambdas_.end() && gl->second->is_static) {
            if (TemplateDef* lt = gl->second->tmpl ? gl->second->tmpl : lambda_sig_of(gl->second)) {
                next();
                Vec<TArg> given = parse_template_arg_list(lt);
                return finish_lambda_template_call(var_ref(new_temp(cls, loc), loc), given, parse_args(), loc);
            }
        }
    }
    u32 fp_off;
    const VBase* fp_via = nullptr;
    const Field* fp = peek(1).kind == Tok::LParen && in_member() ? find_field(cls, name, &fp_off, &fp_via) : nullptr;
    if (peek(1).kind == Tok::LParen && !fp) {
        Vec<Func*> cands;
        collect_methods(cls, name, cands);
        bool tmpl = has_member_template_named(cls, name);
        if (name == S_operator_call) {
            auto gl = generic_lambdas_.find(cls->sd);
            bool generic_static = gl != generic_lambdas_.end() && gl->second->is_static;
            if (generic_static
                || (!cands.empty()
                    && std::all_of(cands.begin(), cands.end(), [](Func* m) { return m->static_lambda; }))) {
                auto args = call_args();
                return method_call(var_ref(new_temp(cls, loc), loc), name, args, loc);
            }
            if (gl != generic_lambdas_.end() && in_member()) {
                auto args = call_args();
                Expr* obj = this_base_obj(cls, loc);
                qual_self_ = {obj, this_object(loc)};
                return method_call(obj, name, args, loc);
            }
        }
        if (cands.empty() && !tmpl) {
            Expr* sm = static_member(cls, name, loc);
            if (sm) check_member_access(cls, name, loc), next();
            else if (in_member() && lib_base_method(cls, name)) {
                auto args = call_args();
                return method_call(this_base_obj(cls, loc), name, args, loc);
            }
            return sm;
        }
        auto args = call_args();
        auto no_object = [](Func* m) { return m->is_static && !m->xobj; };
        bool member = in_member() && (tmpl || !std::ranges::all_of(cands, no_object));
        if (!member && any_of(cands, [](Func* m) { return m->is_static; }))
            erase_if(cands, [](Func* m) { return !m->is_static; });
        if (member) {
            Vec<Expr*> full{cur_class_->sd == cls->sd || base_subobjects(cls, cur_class_) != 1
                                ? this_object(loc)
                                : this_base_obj(cls, loc)};
            full.insert(full.end(), args.begin(), args.end());
            Vec<Expr*> self = full;
            self[0] = this_object(loc);
            if (tmpl) add_member_templates(cls, name, self, cands, true);
            Vec<Func*> statics;
            for (Func* m : cands)
                if (m->is_static && !m->xobj) statics.push_back(m);
            if (!statics.empty()) {
                erase_if(cands, [](Func* m) { return m->is_static && !m->xobj; });
                if (cands.empty() || !pick_overload(cands, tmpl ? self : full, loc, nullptr, name)) {
                    Func* sf = pick_overload(statics, args, loc, "function", name);
                    check_func_access(cls, sf, loc, cur_class_);
                    return call_func(sf, std::move(args), loc);
                }
            }
            if (name == S_assign && args.size() == 1 && full[0]->ty->is_struct() && full[0]->ty->sd == cls->sd
                && implicit_assign_chosen(cands, full[0], args[0])) {
                Expr* src = args[0]->ty->kind == TypeKind::Ref ? deref(args[0], loc) : args[0];
                if (src->ty->is_struct() && src->ty->sd != cls->sd && src->is_lvalue()) {
                    bool xv = src->xvalue && !obj_const(src);
                    src = deref(upcast(addr_of(src), cls, true), loc);
                    if (xv) src = as_xvalue(src);
                }
                return comma(assign(full[0], src), full[0]);
            }
            Func* f = pick_overload(cands, tmpl ? self : full, loc, "member function", name);
            if (f->xobj) full = self;
            check_func_access(cls, f, loc, cur_class_);
            return call_func(f, std::move(full), loc);
        }
        if (tmpl) add_member_templates(cls, name, args, cands, false);
        Func* f = pick_overload(cands, args, loc, "function", name);
        check_func_access(cls, f, loc);
        if (view_on_) [[unlikely]]
            note_call(f, {}, nullptr, args, loc);
        return call_func(f, std::move(args), loc);
    }
    if (Expr* sm = static_member(cls, name, loc)) {
        check_member_access(cls, name, loc);
        next();
        return sm;
    }
    if (in_member()) {
        u32 off;
        const VBase* via = nullptr;
        if (const Field* fd = find_field(cls, name, &off, &via); fd && !via && !fd->bit_width) {
            check_member_access(cls, name, loc, cur_class_);
            next();
            Expr* e = member(this_base_obj(cls, loc), *fd, off);
            return fd->ty->kind == TypeKind::Ref ? un(ExprKind::Deref, Types::pointee(fd->ty), e) : e;
        }
    }
    if (Expr* r = designator(name)) return r;
    u32 off;
    const VBase* via = nullptr;
    if (const Field* fd = find_field(cls, name, &off, &via)) {
        check_member_access(cls, name, loc,
                            this_var_ && cur_class_ && is_base_of(cls, cur_class_, nullptr) ? cur_class_ : nullptr);
        next();
        Expr* obj;
        if (in_member()) {
            obj = this_base_obj(cls, loc);
            if (via) {
                obj = vbase_lvalue(obj, *via);
                off -= via->offset;
            }
        } else {
            if (fn_ && !unevaluated() && !no_exc_check_ && !sfinae_ && !in_template_code() && !in_runtime()) [[unlikely]]
                fatal(loc, "invalid use of non-static data member '{}::{}'", Types::display(cls),
                      String(interner().name(name)));
            obj = un(ExprKind::Deref, cls, cast(int_lit(0, long_type, loc), ptr(cls)));
        }
        Expr* e = member(obj, *fd, off);
        return fd->ty->kind == TypeKind::Ref ? un(ExprKind::Deref, Types::pointee(fd->ty), e) : e;
    }
    return nullptr;
}

Expr* Parser::no_qualified_member(Type* cls, SrcLoc loc) {
    if (!is(Tok::Ident) || in_runtime()) return nullptr;
    u32 name = peek().sym;
    bool enumerator = cls->is_enum && !cls->is_class();
    const EnumDef* es = enumerator ? enum_def(cls) : nullptr;
    if (enumerator) {
        if (!es || !es->defined || peek(1).kind == Tok::ColonColon || peek(1).kind == Tok::Lt
            || enumerator_value(*es, name))
            return nullptr;
    } else if (!cls->is_class() || !cls->sd->complete || cls->sd->lazy || names_member(cls, name)) {
        return nullptr;
    }
    if (sfinae_fails(true)) {
        next();
        return int_lit(0, int_type, loc);
    }
    if (name == S_operator && peek(1).kind == Tok::LParen && peek(2).kind == Tok::RParen && is_function_wrapper(cls)
        && unevaluated() && !move_only_wrappers_.contains(cls->sd)) {
        pos_ += 3;
        Type* sig = cls->base;
        return int_lit(0, member_ptr_type(cls, func(sig->base, sig->params, sig->variadic), true), loc);
    }
    if (name == S_operator && peek(1).kind == Tok::LParen && peek(2).kind == Tok::RParen && is_function_wrapper(cls))
        fatal(peek().loc(), "{}", fn_call_address(cls));
    if (!enumerator) deleted_member_check(cls, name, nullptr, peek().loc());
    StringView nm = interner().name(name);
    if (!diag_quiet() && !enumerator) suggest_member(cls, nm, true);
    if (!diag_quiet() && enumerator) {
        span_name(nm);
        Suggester sg(nm.data(), nm.size());
        for (auto& [sym, v] : es->scope) {
            StringView n = interner().name(sym);
            sg.consider(n.data(), n.size());
        }
        if (sg.found()) diag_label("did you mean '%.*s'?", sg.best_len(), sg.best());
        diag_fix_typo(sg);
    }
    fatal(peek().loc(), "no member named '{}' in '{}'", nm, Types::display(cls));
}

bool Parser::names_member(Type* cls, u32 name) {
    Function<bool(const Type*)> declares = [&](const Type* c) {
        lazy_named(c->sd, name);
        const StructDef* sd = c->sd;
        if (sd->tmpl ? sd->tmpl->name == name : sd->name == name) return true;
        for (const auto& [n, t] : sd->nested)
            if (n == name) return true;
        for (const auto& [n, t] : sd->nested_templates)
            if (n == name) return true;
        for (const TemplateDef* m : sd->member_templates)
            if (m->name == name) return true;
        for (const auto& [n, v] : sd->statics)
            if (n == name) return true;
        for (const BaseSpec& b : sd->bases)
            if (!b.ty->is_struct() || !b.ty->sd->complete || declares(b.ty)) return true;
        return false;
    };
    return class_member_named(cls, name) || declares(cls);
}

Expr* Parser::array_rest(Expr* m, Type* at, i64 given, SrcLoc loc) {
    Type* et = at->base;
    if (given >= at->count) return nullptr;
    if (et->is_struct() && needs_construction(et)) {
        array_helper(et, false);
        return value_construct_elems(et, addr_of(index(m, int_lit(given, long_type), loc)), at->count - given, loc);
    }
    if (Type* e = at->elem(); !given && (e->is_scalar() || (e->is_struct() && !needs_construction(e))))
        return bin(ExprKind::Assign, at, m, mk(ExprKind::InitList, at, loc));
    Expr* seq = nullptr;
    for (i64 k = given; k < at->count; ++k) {
        Expr* el = index(m, int_lit(k, long_type), loc);
        if (et->is_class()) seq = comma(seq, aggregate_init(el, mk(ExprKind::InitList, void_type, loc)));
        else if (et->is_scalar()) seq = comma(seq, assign(el, scalar_zero(et, loc)));
        else if (et->kind == TypeKind::Array) seq = comma(seq, array_rest(el, et, 0, loc));
    }
    return seq;
}

bool Parser::lref_member_binds(Type* t, Expr* a) {
    if (t->kind == TypeKind::Ref && !t->rref && !t->copy_in && cxx() && !in_runtime()
        && !((t->pcv | t->base->cv) & Type::cv_const) && t->base->kind != TypeKind::Func
        && t->base->kind != TypeKind::Array && a->ty->kind != TypeKind::Array
        && a->kind != ExprKind::InitList && a->kind != ExprKind::Desig && !in_template_code()
        && (!a->ty->is_class() || (a->ty->is_struct() && t->base->is_struct() && (a->ty->sd == t->base->sd
                                       || is_base_of(t->base, a->ty, nullptr))))) {
        bool same = a->ty->is_class() || same_type(Types::unqual(a->ty), Types::unqual(t->base));
        const char* why = !same ? "a value" : is_rvalue(a) ? "an rvalue" : nullptr;
        if (why || obj_const(a)) {
            if (sfinae_fails()) return false;
            if (why)
                fatal(a->loc, "cannot bind non-const lvalue reference of type '{}' to {} of type '{}'",
                      Types::display(t), why, Types::display(a->ty));
            fatal(a->loc, "binding reference of type '{}' to 'const {}' discards qualifiers", Types::display(t),
                  Types::display(Types::unqual(a->ty)));
        }
    }
    return true;
}

Expr* Parser::init_array(Expr* m, Type* at, Expr* a, SrcLoc loc, bool copy_init, bool lv_comma) {
    if (char_array_from_string(at, a)) return init_member(m, a, loc);
    Type* et = at->base;
    if (et->kind == TypeKind::Array && at->elem()->is_scalar())
        return bin(ExprKind::Assign, at, m, check_init(at, a));
    if (et->kind == TypeKind::Array && is_ctor_class_array(at, a))
        return class_array_init(m, a, loc);
    a = elide_elements(at, a);
    if (at->count > 0 && a->args().size() > usize(at->count)) {
        if (sfinae_fails()) return nullptr;
        fatal(a->args()[at->count]->loc, "too many initializers for '{}'", Types::display(at));
    }
    bool zero_rest = (et->is_scalar() || (et->is_struct() && !needs_construction(et)))
        && at->count > i64(a->args().size());
    Expr* seq = zero_rest ? bin(ExprKind::Assign, at, m, mk(ExprKind::InitList, at, loc)) : nullptr;
    usize el_mark = live_.size();
    for (usize k = 0; k < a->args().size(); ++k) {
        Expr* el = index(m, int_lit(i64(k), long_type), loc);
        Expr* v = a->args()[k];
        if (k) {
            track_constructed(seq, index(m, int_lit(i64(k - 1), long_type), loc), et, loc);
            if (live_.size() > el_mark) add_elem_cleanup(v, el_mark);
        }
        if (et->is_class() && v->kind == ExprKind::InitList) {
            InitKind ek = copy_init && !lv_comma ? InitKind::CopyList : InitKind::List;
            seq = comma(seq, needs_construction(et) ? list_init(et, el, v, loc, ek) : aggregate_init(el, v));
        } else if (et->kind == TypeKind::Array && v->kind == ExprKind::InitList) {
            seq = comma(seq, init_array(el, et, v, loc, copy_init, lv_comma));
        } else if (et->is_struct() && needs_construction(et) && !(v->ty->is_struct() && v->ty->sd == et->sd)) {
            Vec<Expr*> one{v};
            Expr* c = construct(et, el, one, loc, copy_init ? InitKind::Copy : InitKind::Direct);
            seq = comma(seq, c ? c : assign(el, v));
        } else if (et->is_struct() && needs_construction(et)) {
            Expr* c = elide_into(el, v);
            Vec<Expr*> one{v};
            if (!c) c = construct(et, el, one, loc);
            seq = comma(seq, c ? c : assign(el, v));
        } else if (Expr* c = et->is_class() ? elide_into(el, v) : nullptr) {
            seq = comma(seq, c);
        } else if (copy_init && et->is_string() && is_str_view(v->ty) && !lv_comma) {
            if (sfinae_fails()) return nullptr;
            cannot_convert(v->loc.line ? v->loc : loc, v->ty, et);
#if FTLC_CUDA
        } else if (et->is_class() && v->ty->is_struct() && v->ty->sd == et->sd) {
            seq = comma(seq, copy_into(el, v, loc, true));
#endif
        } else {
            brace_narrowing(v, et);
            seq = comma(seq, assign(el, v));
        }
    }
    if (!a->args().empty() && at->count > i64(a->args().size()))
        track_constructed(seq, index(m, int_lit(i64(a->args().size() - 1), long_type), loc), et, loc);
    if (at->count > i64(a->args().size()) && !lv_comma) no_explicit_default(at->elem(), loc);
    if (!zero_rest) seq = comma(seq, array_rest(m, at, i64(a->args().size()), loc));
    live_.resize(min(live_.size(), el_mark));
    return seq;
}

void Parser::paren_subaggregate(Type* t, Expr* a, Expr* list) {
    if (list->lv_comma && cxx() && t->is_class() && t->sd->user_class && !has_user_ctor(t) && a->kind != ExprKind::InitList
        && !a->ty->is_struct() && !is_rt_scalar(t))
        cannot_convert(a->loc, a->ty, t);
}

bool Parser::elision_aggregate(Type* t) {
#if FTLC_CUDA
    return (t->fields_are_members() && t->sd && (!has_user_ctor(t) || aggregate_class(t->sd)) && !t->is_owning()
#else
    return (t->fields_are_members() && t->sd && !has_user_ctor(t) && !t->is_owning()
#endif
            && !is_rt_scalar(t))
        || (t->kind == TypeKind::Array && t->count > 0);
}

Expr* Parser::elided_init(Type* t, Expr* list, usize& i) {
    Expr* a = list->args()[i];
    if (list->lv_comma && cxx() && !a->ty->is_struct() && a->kind != ExprKind::InitList && t->is_struct()
        && t->sd->user_class)
        return ++i, a;
    if (!elision_aggregate(t) || a->kind == ExprKind::InitList || a->kind == ExprKind::Desig
        || ((a->kind == ExprKind::Str || as_wide_string_var(a)) && t->kind == TypeKind::Array && t->base->is_integer())
        || (a->ty->is_struct() && t->is_struct() && (a->ty->sd == t->sd || is_base_of(t, a->ty, nullptr)))
        || (cxx() && a->ty->is_struct() && a->ty->sd && t->is_class() && a->ty->sd != t->sd
            && converts_by_function(a, t))) {
        ++i;
        return a;
    }
    Expr* il = mk(ExprKind::InitList, void_type, a->loc);
    if (t->kind == TypeKind::Array) {
        for (i64 k = 0; k < t->count && i < list->args().size(); ++k) il->args().push_back(elided_init(t->base, list, i));
        return il;
    }
    for (const BaseSpec& b : t->sd->bases)
        if (i < list->args().size()) il->args().push_back(elided_init(b.ty, list, i));
    for (const Field& f : t->sd->fields) {
        if (i < list->args().size()) il->args().push_back(elided_init(f.ty, list, i));
        if (t->sd->is_union) break;
    }
    if (il->args().empty() && cxx() && !in_runtime() && !sfinae_fails())
        error(a->loc, "initializer for empty class '{}' must be '{{}}'", Types::display(t));
    return il;
}

Expr* Parser::elide_elements(Type* at, Expr* list) {
    if (!list || list->kind != ExprKind::InitList || at->kind != TypeKind::Array) return list;
    Type* et = at->base;
    if (!elision_aggregate(et) || is_function_wrapper(et)) return list;
    Vec<Expr*> out;
    bool changed = false;
    for (usize i = 0; i < list->args().size();) {
        usize first = i;
        Expr* a = elided_init(et, list, i);
        if (i == first) return list;
        changed |= a != list->args()[i - 1];
        out.push_back(a);
    }
    if (!changed) return list;
    Expr* r = mk(ExprKind::InitList, list->ty, list->loc);
    r->set_args(std::move(out));
    return r;
}

Expr* Parser::aggregate_init(Expr* obj, Expr* list) {
    if (sfinae_ && obj->ty->is_struct()
        && (((list->lv_comma || !in_runtime()) && !list->args().empty()
             && (obj->ty->sd->hidden_fields || obj->ty->sd->polymorphic || obj->ty->sd->inherit_ctors
                 || (obj->ty->sd->user_class && !aggregate_class(obj->ty->sd))))
            || (!list->lv_comma && obj->ty->sd->user_class
                && (list->args().empty() ? deleted_default_ctors_.contains(obj->ty->sd) : !aggregate_class(obj->ty->sd))))) {
        sfinae_fail_ = true;
        return int_lit(0, int_type, list->loc);
    }
    if (cxx() && obj->ty->is_struct() && obj->ty->sd->inherit_ctors && obj->ty->sd->user_class && !list->args().empty())
        fatal(list->loc, "no matching constructor for initialization of '{}'", Types::display(obj->ty));
    Type* ty = obj->ty;
    bool copy_init = cxx() && (!in_runtime() || (ty->is_struct() && ty->sd->user_class));
    if (!list->lv_comma && ty->sd->fields.size() == 1 && ty->sd->bases.empty() && ty->sd->fields[0].ty->kind == TypeKind::Array
        && !list->args().empty() && list->args()[0]->kind != ExprKind::Desig
        && !(list->args().size() == 1 && list->args()[0]->kind == ExprKind::InitList)) {
        if (list->args()[0]->kind == ExprKind::InitList && !list->lv_comma && sfinae_fails())
            return int_lit(0, int_type, list->loc);
        Expr* inner = mk(ExprKind::InitList, void_type, list->loc);
        inner->args() = list->args();
        Expr* nl = mk(ExprKind::InitList, void_type, list->loc);
        nl->args() = {inner};
        list = nl;
    }
    bool simple = !needs_construction(ty) && !ty->needs_zero_init() && ty->sd->bases.empty();
    auto ref_in = [](auto& self, const Type* t) -> bool {
        return t->kind == TypeKind::Ref
            || (t->is_struct() && t->sd && any_of(t->sd->fields, [&](const Field& g) { return self(self, g.ty->elem()); }));
    };
    for (const Field& f : ty->sd->fields) {
        Type* ft = f.ty->elem();
        simple &= (!ft->is_struct() || (!needs_construction(ft) && (!ft->sd || ft->sd->bases.empty())))
            && (ft == f.ty || !ft->needs_zero_init())
            && !ref_in(ref_in, ft) && !is_function_wrapper(ft);
        simple &= !(cxx() && fn_ && ft->is_class() && elem_needs_dtor(ft));
    }
    if (simple) return bin(ExprKind::Assign, ty, obj, check_init(ty, list));
    SrcLoc loc = list->loc;
    Expr* seq = raw_storage(obj, loc);
    usize i = 0;
    usize elems_mark = live_.size();
    const BaseSpec* prev_base = nullptr;
    for (const BaseSpec& b : ty->sd->bases) {
        if (prev_base) track_constructed(seq, member(obj, prev_base->offset, prev_base->ty), prev_base->ty, loc, true);
        prev_base = &b;
        Expr* m = member(obj, b.offset, b.ty);
        if (i < list->args().size() && list->args()[i]->kind != ExprKind::Desig) {
            Expr* a = elided_init(b.ty, list, i);
            paren_subaggregate(b.ty, a, list);
            if (a->kind == ExprKind::InitList && a->args().empty() && empty_class(b.ty) && !needs_construction(b.ty)) continue;
            if (live_.size() > elems_mark) add_elem_cleanup(a, elems_mark, a);
            seq = comma(seq, a->kind != ExprKind::InitList ? copy_into(m, a, loc, true)
                             : needs_construction(b.ty) ? list_init(b.ty, m, a, loc)
                                                        : aggregate_init(m, a));
        } else if (needs_construction(b.ty)) {
            last_ctor_ = nullptr;
            Type *sv_cur = cur_class_, *sv_inh = inheriting_cls_;
            if (list->lv_comma && list->args().empty()) cur_class_ = inheriting_cls_ = Types::unqual(obj->ty);
            Expr* c = value_construct(b.ty, m, loc);
            cur_class_ = sv_cur, inheriting_cls_ = sv_inh;
#if FTLC_CUDA
#else
            if (last_ctor_ && (!last_ctor_->cls || last_ctor_->cls->sd != b.ty->sd)) last_ctor_ = nullptr;
#endif
            seq = comma(seq, copy_init && !list->lv_comma ? no_explicit_ctor(c, b.ty, loc) : c);
        } else {
            seq = comma(seq, aggregate_init(m, mk(ExprKind::InitList, void_type, loc)));
        }
    }
    Vec<Expr*> fa(ty->sd->fields.size(), nullptr);
    for (usize k = 0; i < list->args().size();) {
        k = after_union_member(ty, k);
        if (k >= fa.size()) break;
        Expr* a = list->args()[i];
        if (a->kind == ExprKind::Desig) break;
        if (!ty->sd->pos_init.line) ty->sd->pos_init = a->loc;
        if (Type* gt = ty->sd->fields[k].top_anon;
            gt && a->kind == ExprKind::InitList && (k == 0 || ty->sd->fields[k - 1].top_anon != gt)) {
            Expr* sub = mk(ExprKind::InitList, gt, a->loc);
            usize si = 0;
            fill_aggregate(gt, sub, a->args(), si, true);
            for (usize j = 0; j < sub->args().size(); ++j)
                if (sub->args()[j]) fa[k + j] = sub->args()[j];
            k += gt->sd->fields.size(), ++i;
            continue;
        }
        fa[k] = elided_init(ty->sd->fields[k].ty, list, i);
        paren_subaggregate(ty->sd->fields[k].ty, fa[k], list);
        ++k;
    }
    for (usize d0 = i; i < list->args().size(); ++i) {
        Expr* d = list->args()[i];
        if (i > d0 && !ty->sd->pos_init.line) ty->sd->pos_init = d->loc, ty->sd->desig_init = true;
        if (d->kind != ExprKind::Desig || !is_field_desig(d) || d->a->kind == ExprKind::Desig)
            fatal(d->loc, "this designated initializer is not supported by FTLC yet");
        usize fi = field_index(ty, u32(d->ival), d->loc);
        if (sfinae_ && !in_runtime() && !ty->sd->is_union && std::any_of(fa.begin() + fi, fa.end(), [](Expr* x) { return x; }))
            sfinae_fail_ = true;
        fa[fi] = d->a;
    }
    usize fk = 0;
    Vec<bool> skip;
    auto mark = [&](auto& self, const StructDef* g, usize base) -> void {
        usize n = g->fields.size(), act = n;
        if (g->is_union) {
            for (usize k = 0; k < n && act == n; ++k)
                if (fa[base + k]) act = k;
            for (usize k = 0; k < n && act == n; ++k)
                if (ty->sd->fields[base + k].init || ty->sd->fields[base + k].init_pos) act = k;
            if (act == n) act = 0;
        }
        for (usize k = 0, j; k < n; k = j) {
            const Type* t = g->fields[k].top_anon;
            for (j = k + 1; t && j < n && g->fields[j].top_anon == t;) ++j;
            if (g->is_union && (act < k || act >= j))
                for (usize m = k; m < j; ++m) skip[base + m] = true;
            else if (t) self(self, t->sd, base + k);
        }
    };
    bool anon = any_of(ty->sd->fields, [](const Field& f) {
        return f.anon_of && f.anon_of->is_union;
    });
    if (ty->sd->is_union || anon) {
        skip.resize(fa.size(), false);
        mark(mark, ty->sd, 0);
    }
    if (prev_base && !ty->sd->fields.empty())
        track_constructed(seq, member(obj, prev_base->offset, prev_base->ty), prev_base->ty, loc, true);
    const Field* prev = nullptr;
    for (const Field& f : ty->sd->fields) {
        usize k = fk++;
        if (!skip.empty() && skip[k]) continue;
        if (prev) track_constructed(seq, member(obj, *prev), prev->ty, loc);
        prev = &f;
        Expr* m = member(obj, f);
        if (Expr* a = fa[k]) {
            if (live_.size() > elems_mark)
                add_elem_cleanup(a, elems_mark, a);
            if (!lref_member_binds(f.ty, a)) return int_lit(0, int_type, loc);
            if (f.ty->kind == TypeKind::Ref && f.ty->rref && cxx() && !in_runtime() && !in_template_code()
                && a->kind != ExprKind::InitList && a->kind != ExprKind::Desig && a->ty->is_scalar()
                && same_type(Types::unqual(a->ty), Types::unqual(f.ty->base)) && !is_rvalue(a)) {
                if (sfinae_fails()) return int_lit(0, int_type, loc);
                fatal(a->loc, "cannot bind rvalue reference of type '{}' to an lvalue of type '{}'",
                      Types::display(f.ty), Types::display(a->ty));
            }
            if (f.ty->kind == TypeKind::Ref && f.ty->base->kind == TypeKind::Func) {
                seq = comma(seq, bin(ExprKind::Assign, f.ty, m, addr_of(bind_fn_ref(a, f.ty))));
            } else if (Expr* rc = f.ty->kind == TypeKind::Ref && cxx() && a->kind != ExprKind::InitList
                       && a->ty->is_class() && f.ty->base->is_struct() ? ref_conversion(a, f.ty->base) : nullptr) {
                seq = comma(seq, bin(ExprKind::Assign, f.ty, m, addr_of(rc)));
            } else if (f.ty->kind == TypeKind::Ref && cxx() && a->kind != ExprKind::InitList
                       && a->ty->is_class() && f.ty->base->is_scalar()) {
                seq = comma(seq, bin(ExprKind::Assign, f.ty, m, bind_reference(f.ty, a)));
            } else if (f.ty->kind == TypeKind::Ref && cxx() && a->ty->is_arith() && f.ty->base->is_arith()
                       && !same_type(Types::unqual(a->ty), Types::unqual(f.ty->base))) {
                if (!list->lv_comma) brace_narrowing(a, Types::unqual(f.ty->base));
                Expr* t = materialize(cast(rvalue(a), Types::unqual(f.ty->base)));
                ref_bound_.push_back(t);
                note_ref_bound(obj, t);
                seq = comma(seq, bin(ExprKind::Assign, f.ty, m, addr_of(t)));
            } else if (f.ty->kind == TypeKind::Ref) {
                if (a->kind == ExprKind::InitList && cxx()) {
                    Type* bt = f.ty->base;
                    Var* tmp = new_temp(bt, loc);
                    last_il_array_ = nullptr;
                    Expr* in = bt->is_class() ? list_init(bt, var_ref(tmp, loc), a, loc)
                        : bt->is_owning()     ? init_member(var_ref(tmp, loc), a, loc)
                        : a->args().empty()   ? assign(var_ref(tmp, loc), cast(int_lit(0, int_type, loc), bt))
                                              : assign(var_ref(tmp, loc), cast(a->args()[0], bt));
                    if (bt->is_struct()) temp_dtor(tmp);
                    note_list_backing(bt, loc);
                    a = comma(in, var_ref(tmp, loc));
                    a->lv_comma = true;
                } else if (Type* bt = Types::unqual(f.ty->base); cxx()
                           && (bt->is_string() || bt->is_class())
                           && !(bt->is_string() ? a->ty->is_string() : a->ty->is_class() && a->ty->sd == bt->sd)
                           && !base_or_lib_base(bt, a->ty)) {
                    Var* tmp = new_temp(bt, loc);
                    temp_dtor(tmp);
                    Vec<Expr*> one{a};
                    Expr* in = !f.ty->rref && !((f.ty->pcv | f.ty->base->cv) & Type::cv_const) ? nullptr
                        : bt->is_string() ? (is_str_view(a->ty) ? nullptr : copy_owning(var_ref(tmp, loc), a, loc, true))
                                          : construct(bt, var_ref(tmp, loc), one, loc, InitKind::Copy);
                    if (!in && sfinae_fails()) return obj;
                    if (!in) cannot_convert(a->loc.line ? a->loc : loc, a->ty, f.ty);
                    a = comma(in, var_ref(tmp, loc));
                    a->lv_comma = true;
                }
                Expr* t = a->is_lvalue() || designates_lvalue(a) ? a : materialize(a);
                ref_bound_.push_back(t);
                note_ref_bound(obj, t);
                Expr* p = ref_bind_addr(t, nullptr);
                seq = comma(seq, bin(ExprKind::Assign, f.ty, m, f.ty->base->is_class() ? upcast(p, f.ty->base, true) : p));
            } else if (f.ty->is_class() && a->kind == ExprKind::InitList) {
                last_il_array_ = nullptr;
                seq = comma(seq, list_init(f.ty, m, a, loc, copy_init && !a->direct_list() ? InitKind::CopyList : InitKind::List));
                note_list_backing(f.ty, loc);
            } else if (f.ty->is_string() && a->kind == ExprKind::InitList) {
                if (Expr* si = init_member(m, a, loc)) seq = comma(seq, si);
            } else if (f.ty->is_class() && !is_i128(f.ty) && !is_sf(f.ty) && !is_cplx(f.ty)) {
                Vec<Expr*> one{a};
                Expr* el = elide_into(m, a);
                Expr* c = el ? el : construct(f.ty, m, one, loc, copy_init ? InitKind::Copy : InitKind::Direct);
                if (!c) {
                    if (sfinae_fails()) return obj;
                    cannot_convert(a->loc.line ? a->loc : loc, a->ty, f.ty);
                }
                seq = comma(seq, c);
            } else if (f.ty->kind == TypeKind::Array && (a->kind == ExprKind::InitList || char_array_from_string(f.ty, a))) {
                Expr* in = init_array(m, f.ty, a, loc, copy_init, list->lv_comma);
                if (sfinae_ && sfinae_fail_) return obj;
                seq = comma(seq, in);
            } else {
                if (!list->lv_comma) brace_narrowing(a, f.ty);
                if ((f.ty->is_owning())
                    && (simple_elem_mismatch(a, f.ty) || (copy_init && is_str_view(a->ty)))) {
                    if (sfinae_fails()) return obj;
                    fatal(a->loc, "cannot convert from '{}' to '{}' in the initialization of a member",
                          Types::display(a->ty), Types::display(f.ty));
                }
                seq = comma(seq, copy_owning(m, a, loc, true));
            }
        } else if (Expr* fi = f.uses_this && fn_ ? field_init_on(f, ty, obj, seq, loc)
                                                  : field_init(f, ty)) {
            bool by_member = f.ty->kind == TypeKind::Ref || f.ty->kind == TypeKind::Array || f.ty->copies_by_ctor();
            if (f.ty->kind == TypeKind::Ref && cxx() && fi->ty->is_class() && fi->kind != ExprKind::InitList
                && is_rvalue(fi) && fi->ty->sd == Types::unqual(f.ty->base)->sd) {
                Expr* t = materialize(fi);
                ref_bound_.push_back(t);
                note_ref_bound(obj, t);
                seq = comma(seq, bin(ExprKind::Assign, f.ty, m, ref_bind_addr(t, nullptr)));
            } else
                seq = comma(seq, by_member ? init_member(m, fi, loc) : assign(m, fi));
        } else if (f.ty->kind == TypeKind::Ref && cxx() && !in_runtime() && !f.variant) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(loc, "reference member '{}' of '{}' must be initialized", String(interner().name(f.name)),
                  Types::display(ty));
        } else if (f.ty->is_scalar()) {
            seq = comma(seq, assign(m, scalar_zero(f.ty, loc)));
        } else if (f.ty->copies_by_ctor()) {
            last_ctor_ = nullptr;
            Expr* c = value_construct(f.ty, m, loc);
            seq = comma(seq, copy_init && !list->lv_comma ? no_explicit_ctor(c, f.ty, loc) : c);
        } else if (f.ty->kind == TypeKind::Array) {
            Expr* e0 = m;
            i64 n = 1;
            for (; e0->ty->kind == TypeKind::Array; e0 = index(e0, int_lit(0, long_type), loc)) n *= e0->ty->count;
            if (!list->lv_comma && n > 0) no_explicit_default(e0->ty, loc);
            seq = comma(seq, array_rest(m, f.ty, 0, loc));
        }
    }
    live_.resize(elems_mark);
    return seq ? seq : int_lit(0, int_type, loc);
}

void Parser::note_list_backing(Type* t, SrcLoc loc) {
    if (!is_init_list(t) || !last_il_array_) return;
    for (Var* a : with_nested_lists({last_il_array_})) ref_bound_.push_back(var_ref(a, loc));
}

Vec<Var*> Parser::with_nested_lists(Vec<Var*> arrays) {
    for (usize k = 0; k < arrays.size(); ++k)
        for (auto& [outer, inner] : il_nested_)
            if (outer == arrays[k]) arrays.push_back(inner);
    return arrays;
}

void Parser::extend_il_arrays(Vec<Var*> arrays, usize tmark) {
    for (Var* a : with_nested_lists(std::move(arrays)))
        for (usize ti = temps_.size(); ti-- > tmark;)
            if (temps_[ti] == a) {
                temps_.erase(temps_.begin() + ti);
                register_live(a);
                if (exc_active_) il_extended_.push_back(a);
                break;
            }
}

void Parser::note_ref_bound(Expr* obj, Expr* t) {
    while (obj && obj->kind == ExprKind::Cast) obj = obj->a;
    obj = obj ? temp_root(obj, temps_.size()) : nullptr;
    if (obj && obj->kind == ExprKind::Var && obj->var->is_temp) ref_bound_prv_.push_back({obj->var, t});
}

void Parser::extend_prvalue_refs(Expr* x, usize from, usize tmark) {
    while (x && x->kind == ExprKind::Comma) x = x->b;
    if (!x || x->kind != ExprKind::Var) return;
    for (usize k = from; k < ref_bound_prv_.size(); ++k)
        if (ref_bound_prv_[k].first == x->var) {
            extend_temp(ref_bound_prv_[k].second, tmark);
            extend_prvalue_refs(ref_bound_prv_[k].second, from, tmark);
        }
}

Expr* Parser::init_object(Var* v, Expr* init, SrcLoc loc, InitKind list_kind) {
    Type* ty = v->ty;
    if (init->kind == ExprKind::Comma && init->b->kind == ExprKind::Var && init->b->var->prvalue
        && init->b->ty->is_struct() && init->b->ty->sd == ty->sd && init->b->var != v) {
        init->b->var->alias = v;
        return init;
    }
    if (v->global && init->kind == ExprKind::Comma)
        if (Expr* e = elide_into(var_ref(v, loc), init)) return e;
    if (init->kind == ExprKind::InitList) return list_init(ty, var_ref(v, loc), init, loc, list_kind);
    if (init->ty->is_class() && init->ty->bitw == ty->bitw
        && (init->ty->sd == ty->sd || is_base_of(ty, init->ty, nullptr))) {
        if (init->ty->sd == ty->sd) check_elem_copy(init, true);
        if (init->ty->sd == ty->sd && cxx() && !ty->sd->member_templates.empty() && !in_runtime()
            && (any_of(ty->sd->methods, [&](Func* m) {
                    return m->is_ctor && m->is_explicit && m->ty->params.size() == 2
                        && m->ty->params[1]->kind == TypeKind::Ref && m->ty->params[1]->base->is_struct()
                        && m->ty->params[1]->base->sd == ty->sd;
                })
                || (ty->sd->user_class
                    && (init->xvalue ? obj_const(init) : init->is_lvalue() && !obj_const(init))
                    && any_of(ty->sd->member_templates, [](const TemplateDef* td) {
                           const Type* p = td->is_ctor && td->pattern && td->pattern->kind == TypeKind::Func
                                   && !td->pattern->params.empty() ? td->pattern->params[0] : nullptr;
                           return p && p->kind == TypeKind::Ref && !(p->pcv & Type::cv_const) && p->base
                               && p->base->kind == TypeKind::TParam && !p->base->pack;
                       })))) {
            Vec<Expr*> a{init};
            if (Expr* c = construct(ty, var_ref(v, loc), a, loc, InitKind::Copy)) return c;
        }
        if (init->ty->sd != ty->sd && has_user_ctor(ty)) {
            Vec<Expr*> a{init};
            if (Expr* c = construct(ty, var_ref(v, loc), a, loc, InitKind::Copy)) return c;
        }
        return copy_into(var_ref(v, loc), init, loc, true, init->is_lvalue() || init->xvalue ? InitKind::Copy : InitKind::Direct);
    }
    if (is_i128(ty) && (init->ty->is_arith() || is_i128(init->ty) || is_sf(init->ty)))
        return copy_into(var_ref(v, loc), to_i128(init, ty), loc, true);
    if (is_sf(ty) && !same_sf(init->ty, ty) && (init->ty->is_arith() || is_i128(init->ty) || is_sf(init->ty)))
        return copy_into(var_ref(v, loc), to_sf(init, ty), loc, true);
    if (is_cplx(ty) && (init->ty->is_arith() || is_cplx(init->ty)))
        return copy_into(var_ref(v, loc), to_cplx(init, ty), loc, true);
    Vec<Expr*> a{init};
    InitKind k = (init->ty->is_struct() || init->ty->is_scalar() || init->ty->kind == TypeKind::Array) && cxx() && !in_runtime()
        ? InitKind::Copy : InitKind::Direct;
    bool dep = false;
    if (fn_ && init->loc.line) {
        const ThinVec<PlainPair<u32, TArg>>* b = fn_->lazy ? &fn_->lazy->bindings
            : fn_->cls && fn_->cls->is_struct() && fn_->cls->sd->tmpl ? &instance_bindings(fn_->cls) : nullptr;
        for (usize k = pos_; b && !dep && k-- > 0 && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::LBrace
             && (toks_[k].line > init->loc.line || (toks_[k].line == init->loc.line && toks_[k].col >= init->loc.col));)
            dep = toks_[k].kind == Tok::Ident && any_of(*b, [&](const auto& x) { return x.first == toks_[k].sym; });
    }
    Expr* c = construct(ty, var_ref(v, loc), a, init->loc.line && !dep ? init->loc : loc, k);
    if (!c)
        if (Expr* conv = class_conversion(init, ty, !cxx() || in_runtime()))
            return copy_into(var_ref(v, loc), conv, loc, true);
    if (!c && is_sf(ty) && init->ty->is_class())
        return copy_into(var_ref(v, loc), to_sf(init, ty), loc, true);
    if (!c) {
        if (!diag_quiet()) diag_type_diff(Types::display(init->ty).c_str(), Types::display(ty).c_str());
        fatal(loc, "cannot convert '{}' to '{}' in initialization", Types::display(init->ty), Types::display(ty));
    }
    return c;
}

Func* Parser::array_helper(Type* cls, bool destroy_it, bool fwd) {
    String n = (cls->is_class() ? type_key(cls) : "__ftl_arr<" + type_key(cls) + ">")
        + (destroy_it ? "::__dtor_array" : fwd ? "::__ctor_array_fwd" : "::__ctor_array");
    HelperFn h(*this, n, void_type, {ptr(cls), long_type}, {"p", "n"});
    if (!h.made) return h.f;
    h.f->is_noexcept = destroy_it ? !cls->is_class() || !dtor_may_throw(cls, true) : cxx() && nothrow_special(cls, 0);
    Var *p = h[0], *cnt = h[1];
    SrcLoc loc{};
    Var* i = new_temp(long_type, loc);
    Stmt* loop = count_loop(i, cnt, loc);
    Expr* elem = index(var_ref(p, loc), var_ref(i, loc), loc);
    if (destroy_it) {
        loop->init = expr_stmt(assign(var_ref(i, loc), var_ref(cnt, loc)), loc);
        loop->expr = binary(ExprKind::Gt, var_ref(i, loc), int_lit(0, long_type), loc);
        loop->step = nullptr;
        Stmt* dec = expr_stmt(incdec(var_ref(i, loc), false, false, loc), loc);
        usize mark = live_.size();
        if (has_exc_ && cxx() && cls->is_class() && dtor_may_throw(cls, true)) live_.push_back({p, depth(), true, false, false, i});
        loop->body = block_of({dec, expr_stmt(cls->is_class() ? destroy(elem, false) : destroy_any(elem), loc)}, loc);
        live_.resize(mark);
    } else if (zero_default_ctor(cls)) {
        Expr* bytes = binary(ExprKind::Mul, var_ref(cnt, loc), int_lit(cls->size, long_type), loc);
        Expr* fill = rt_call("memset", {cast(var_ref(p, loc), ptr(void_type)), int_lit(0, int_type), bytes}, loc);
        h.f->body = block_of({expr_stmt(fill, loc)}, loc);
        return h.f;
    } else {
        usize tm = temps_.size();
        usize mark = live_.size();
        if (has_exc_ && cxx() && elem_needs_dtor(cls)) {
            array_helper(cls, true);
            live_.push_back({p, depth(), true, false, fwd, i});
        }
        loop->step = nullptr;
        Vec<Expr*> none;
        loop->body = expr_stmt(
            with_temps(tm, comma(cast(construct(cls, elem, none, loc), void_type), incdec(var_ref(i, loc), true, false, loc))),
            loc
        );
        live_.resize(mark);
    }
    h.f->body = block_of({loop}, loc);
    return h.f;
}

Func* Parser::copy_array_helper(Type* cls, bool construct, bool move, bool src_const) {
#if FTLC_CUDA
    String n = (cls->is_class() ? type_key(cls) : "__ftl_arr<" + type_key(cls) + ">")
#else
    String n = type_key(cls)
#endif
        + (construct ? (move ? "::__move_array" : "::__copy_array") : (move ? "::__move_assign_array" : "::__assign_array"))
        + (src_const ? "_c" : "");
    Type* st = src_const ? Types::qual(cls, Type::cv_const) : cls;
    HelperFn h(*this, n, void_type, {ptr(cls), ptr(st), long_type}, {"d", "s", "n"});
    if (!h.made) return h.f;
    Var *d = h[0], *sv = h[1];
    SrcLoc loc{};
    Var* i = new_temp(long_type, loc);
    Stmt* loop = count_loop(i, h[2], loc);
    usize tm = temps_.size();
    usize mark = live_.size();
    if (construct && has_exc_ && elem_needs_dtor(cls)) {
        array_helper(cls, true);
        live_.push_back({d, depth(), true, false, false, i});
    }
    Expr* de = index(var_ref(d, loc), var_ref(i, loc), loc);
    Expr* se = index(var_ref(sv, loc), var_ref(i, loc), loc);
    se->xvalue = move;
#if FTLC_CUDA
    Expr* element = cls->is_class() ? copy_into(de, se, loc, construct) : copy_owning(de, se, loc, construct);
    loop->body = expr_stmt(with_temps(tm, cast(element, void_type)), loc);
#else
    loop->body = expr_stmt(with_temps(tm, cast(copy_into(de, se, loc, construct), void_type)), loc);
#endif
    live_.resize(mark);
    h.f->body = block_of({loop}, loc);
    return h.f;
}

Func* Parser::compare_array_helper(Type* et) {
    String n = (et->is_class() ? type_key(et) : "__ftl_arr<" + type_key(et) + ">") + "::__cmp_eq_array";
    HelperFn h(*this, n, int_type, {ptr(et), ptr(et), long_type}, {"a", "b", "n"});
    if (!h.made) return h.f;
    SrcLoc loc{};
    Var* i = new_temp(long_type, loc);
    Stmt* loop = count_loop(i, h[2], loc);
    auto el = [&](Var* p) { return index(var_ref(p, loc), var_ref(i, loc), loc); };
    usize tm = temps_.size();
    Stmt* s = mk_stmt(StmtKind::If, loc);
    s->expr = with_temps(tm, bin(ExprKind::Eq, int_type, condition(binary(ExprKind::Eq, el(h[0]), el(h[1]), loc)), int_lit(0, int_type)));
    s->body = return_of(int_lit(2, int_type, loc), loc);
    loop->body = s;
    h.f->body = block_of({loop, return_of(int_lit(0, int_type, loc), loc)}, loc);
    return h.f;
}

Func* Parser::three_way_array_helper(Type* et, int* category) {
    String n = (et->is_class() ? type_key(et) : "__ftl_arr<" + type_key(et) + ">") + "::__cmp3_array";
    HelperFn h(*this, n, int_type, {ptr(et), ptr(et), long_type}, {"a", "b", "n"});
    if (!h.made) {
        *category = three_way_cats_[h.f];
        return h.f;
    }
    Var *a = h[0], *b = h[1];
    SrcLoc loc{};
    Var* i = new_temp(long_type, loc);
    Var* t = new_temp(int_type, loc);
    Stmt* loop = count_loop(i, h[2], loc);
    usize tm = temps_.size();
    Expr* c = three_way(index(var_ref(a, loc), var_ref(i, loc), loc), index(var_ref(b, loc), var_ref(i, loc), loc), loc);
    *category = max(0, ordering_kind(c->ty));
    three_way_cats_[h.f] = *category;
    Stmt* set = expr_stmt(with_temps(tm, assign(var_ref(t, loc), cast(c, int_type))), loc);
    Stmt* s = mk_stmt(StmtKind::If, loc);
    s->expr = bin(ExprKind::Ne, cmp_type(), var_ref(t, loc), int_lit(0, int_type));
    s->body = return_of(var_ref(t, loc), loc);
    loop->body = block_of({set, s}, loc);
    h.f->body = block_of({loop, return_of(int_lit(0, int_type, loc), loc)}, loc);
    return h.f;
}

Expr* Parser::nothrow_via(Expr* call, Expr* size, SrcLoc loc) {
    Func* f = last_user_alloc_;
    if (!f || f->is_noexcept || f->cls || f->ty->params.size() != 1 || f->ty->variadic || !call) return nullptr;
    return lib_call("__ftl_new_nothrow_via", {func_address(f, loc), size}, loc);
}

Expr* Parser::user_alloc(Type* t, const char* op, Vec<Expr*> args, SrcLoc loc, bool global) {
    if (!alloc_ops_) return nullptr;
    u32 sym = interner().intern(op);
    Vec<Func*> cands;
    if (!global && t && t->is_struct() && t->sd) {
        collect_methods(t, sym, cands);
        add_member_templates(t, sym, args, cands, false);
        if (cands.empty() && !deleted_fns_.empty())
            if (auto it = deleted_fns_.find(sym); it != deleted_fns_.end())
                for (Func* d : it->second)
                    if (d->cls && d->cls->is_struct() && (d->cls->sd == t->sd || is_base_of(d->cls, t, nullptr))
                        && d->ty->params.size() - d->hidden == args.size())
                        deleted_call(d, loc);
    }
    if (cands.empty() && !(t && t->align > 16 && !aligned_alloc_lookup_)) global_cands(sym, cands);
    erase_if(cands, [&](Func* f) {
        usize skip = f->cls ? f->hidden : 0, np = f->ty->params.size() - skip, n = args.size();
        if (np < n || (np > n && !(n < f->defaults.size() && f->defaults[n]))) return true;
        for (usize i = 0; i < args.size(); ++i)
            if (Type* p = f->ty->params[skip + i]; p->is_enum && !same_type(unqual(args[i]->ty), unqual(p)))
                return true;
        return false;
    });
    if (cands.empty()) return nullptr;
    Func* f = pick_overload(cands, args, loc, nullptr, sym);
    if (f) last_user_alloc_ = f;
    if (f && op[9] == 'n') check_func_access(t, f, loc);
    return f ? call_func(f, std::move(args), loc) : nullptr;
}

void Parser::predeclare_alloc_ops() {
    if (alloc_scan_done_ || alloc_ops_ || !cxx() || in_runtime() || !fn_) return;
    alloc_scan_done_ = true;
    if (!lx_.alloc_op && lx_.plugins_used.empty() && lx_.plugin_attrs.empty()) return;
    static const u32 sym_new = interner().intern("new"), sym_delete = interner().intern("delete");
    auto named_op = [&](usize k) {
        return toks_[k].kind == Tok::Ident && toks_[k].sym == S_operator && toks_[k + 1].kind == Tok::Ident
            && (toks_[k + 1].sym == sym_new || toks_[k + 1].sym == sym_delete);
    };
    usize resume = pos_;
    int d = 0, low = 0;
    int top = depth() == 0 ? 0 : -1;
    u32 linkage = 0;
    for (usize k = pos_; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::LBrace) {
            if (toks_[k - 1].kind == Tok::StrLit && toks_[k - 2].kind == Tok::KwExtern) ++linkage;
            else if (k = closer(k); toks_[k].kind == Tok::Eof) break;
        } else if (t == Tok::RBrace) {
            if (linkage) --linkage;
            else low = min(low, --d);
        }
        if (t != Tok::Ident || d > top || d != low || !named_op(k) || toks_[k - 1].kind == Tok::ColonColon) continue;
        usize j = k;
        while (toks_[j - 1].kind != Tok::Semi && toks_[j - 1].kind != Tok::RBrace && toks_[j - 1].kind != Tok::LBrace)
            --j;
        softly([&] {
            pos_ = j;
            DeclSpec ds = decl_spec();
            u32 name;
            SrcLoc dloc = peek().loc();
            Type* ty = declarator(ds, &name, nullptr);
            if (ty->kind != TypeKind::Func) return false;
            Vec<Var*> fparams;
            Override sv(force_global_, true);
            add_sret_param(ty, fparams, ds.ty);
            declare_func(name, ty, dloc, fparams);
            return true;
        });
        pos_ = resume;
    }
}

Expr* Parser::user_alloc_aligned(Type* t, const char* op, Vec<Expr*> args, SrcLoc loc, bool global) {
    if (!alloc_ops_ || t->align <= 16) return nullptr;
    const Entry* e = lookup_q(-2, interner().intern("align_val_t"));
    if (!e || e->kind != EntryKind::Type) return nullptr;
    args.push_back(cast(int_lit(t->align, ulong_type, loc), static_cast<Type*>(e->p)));
    aligned_alloc_lookup_ = true;
    Expr* r = user_alloc(t, op, std::move(args), loc, global);
    aligned_alloc_lookup_ = false;
    return r;
}

void Parser::dealloc_cands(Type* t, bool global, const char* op, Vec<Func*>& cands) {
    u32 sym = interner().intern(op);
    if (!global && t->is_struct() && t->sd) collect_methods(t, sym, cands);
    if (cands.empty()) global_cands(sym, cands);
}

void Parser::global_cands(u32 sym, Vec<Func*>& cands) {
    const Entry* e = lookup_in(0, sym);
    Func* f = !e ? nullptr : e->kind == EntryKind::Func ? static_cast<Func*>(e->p)
            : e->kind == EntryKind::Template            ? static_cast<TemplateDef*>(e->p)->plain
                                                        : nullptr;
    for (; f; f = f->next_overload)
        if (!f->runtime) cands.push_back(f);
    if (auto it = cands.empty() ? unit_hidden_funcs_.find(sym) : unit_hidden_funcs_.end(); it != unit_hidden_funcs_.end())
        for (Func* g : it->second)
            if (!g->cls && g->ns == 0 && !g->runtime) cands.push_back(g);
}

Func* Parser::placement_delete(Type* t, bool global, Func* alloc, const char* op, const Vec<Expr*>& pargs) {
    Vec<Func*> cands;
    u32 sym = interner().intern(op);
    Vec<Expr*> dargs = pargs;
    dargs[0] = int_lit(0, ptr(void_type), dargs[0]->loc);
    if (!global && t->is_struct() && t->sd) collect_methods(t, sym, cands), add_member_templates(t, sym, dargs, cands, false);
    if (cands.empty()) {
        global_cands(sym, cands);
        if (const Entry* e = lookup_in(0, sym); e && e->kind == EntryKind::Template)
            add_template_cands(static_cast<TemplateDef*>(e->p), dargs, nullptr, cands);
    }
    auto params = [](Func* f, Vec<Type*>& ps) {
        ps.clear();
        for (usize i = f->cls ? f->hidden : 0; i < f->ty->params.size(); ++i) ps.push_back(f->ty->params[i]);
    };
    Vec<Type*> want, have;
    params(alloc, want);
    for (Func* f : cands) {
        params(f, have);
        if (f->ty->variadic != alloc->ty->variadic || have.size() != want.size()) continue;
        bool same = true;
        for (usize i = 1; same && i < have.size(); ++i) same = same_type_cv(have[i], want[i]);
        if (same) return f;
    }
    return nullptr;
}

Expr* Parser::new_unwind_release(Type* t, Expr* mem, Expr* size, const char* op, bool global, SrcLoc loc,
                                 bool nothrow, bool sized_first) {
    mem = cast(mem, ptr(void_type));
    if (!alloc_ops_) return rt_call("free", {mem}, loc);
    if (t->align > 16) {
        for (const char* aop : {op, "operator delete"}) {
            if (Expr* u = user_alloc_aligned(t, aop, {mem}, loc, global)) return u;
            if (Expr* u = user_alloc_aligned(t, aop, {mem, size}, loc, global)) return u;
        }
        return rt_call("free", {mem}, loc);
    }
    Vec<Func*> cands;
    dealloc_cands(t, global, op, cands);
    if (cands.empty() && op[15] == '[')
        sized_first = false, dealloc_cands(t, true, "operator delete", cands);
    if (nothrow) {
        for (Func* f : cands) {
            usize n = f->ty->params.size() - (f->cls ? f->hidden : 0);
            Type* tag = f->ty->params.back();
            if (tag->kind == TypeKind::Ref) tag = tag->base;
            if (n == 2 && class_named(tag, "nothrow_t"))
                return call_func(f, {mem, var_ref(new_temp(Types::unqual(tag), loc), loc)}, loc);
        }
        for (const char* uop : {op, "operator delete"}) {
            Vec<Func*> plain;
            dealloc_cands(t, true, uop, plain);
            for (Func* f : plain)
                if (f->ty->params.size() == 1 && !f->ty->variadic) return call_func(f, {mem}, loc);
        }
        return rt_call("free", {mem}, loc);
    }
    if (cands.empty()) return rt_call("free", {mem}, loc);
    Func* sized = nullptr;
    Func* unsized = nullptr;
    for (Func* f : cands) {
        usize n = f->ty->params.size() - (f->cls ? f->hidden : 0);
        if (n == 1 && !f->ty->variadic && !unsized) unsized = f;
        if (n == 2 && !sized && same_type(f->ty->params.back(), ulong_type)) sized = f;
        sized_first &= !f->cls;
    }
    if (unsized && !(sized_first && sized)) return call_func(unsized, {mem}, loc);
    return sized ? call_func(sized, {mem, cast(size, ulong_type)}, loc) : nullptr;
}

Expr* Parser::new_release(const NewRelease& r) {
    if (r.rel) return r.rel;
    Expr* mem = cast(var_ref(r.raw ? r.raw : r.p, r.loc), ptr(void_type));
    if (r.del) {
        Vec<Expr*> args{mem};
        usize first = (r.del->cls ? r.del->hidden : 0) + 1;
        for (Var* v : r.args) {
            Type* pt = first + args.size() - 1 < r.del->ty->params.size() ? r.del->ty->params[first + args.size() - 1] : nullptr;
            bool by_addr = pt && pt->kind == TypeKind::Ref && v->ty->is_ptr() && same_type(v->ty->base, pt->base);
            args.push_back(by_addr ? deref(var_ref(v, r.loc), r.loc) : var_ref(v, r.loc));
        }
        return call_func(r.del, std::move(args), r.loc);
    }
    Expr* size = !r.cnt ? int_lit(r.t->size, ulong_type, r.loc)
                        : binary(ExprKind::Add,
                                 binary(ExprKind::Mul, var_ref(r.cnt, r.loc), int_lit(r.elem, long_type), r.loc),
                                 int_lit(r.header, long_type), r.loc);
    return new_unwind_release(r.t, mem, size, r.op, r.global, r.loc, r.nothrow,
                              r.t->is_class() && (r.cnt ? r.header != 0 : r.op[15] != '[' && !r.raw));
}

static Expr* alloc_mark(Expr* e, i64 kind) {
    Expr* c = e;
    while (c && (c->kind == ExprKind::Cast || c->kind == ExprKind::Comma)) c = c->kind == ExprKind::Cast ? c->a : c->b;
    if (c && c->kind == ExprKind::Call && !c->ival) c->ival = kind;
    return e;
}

Expr* Parser::new_expr(SrcLoc loc) {
    bool global = global_alloc_;
    global_alloc_ = false;
    if (!alloc_scan_done_) [[unlikely]] predeclare_alloc_ops();
    Expr* place = nullptr;
    Vec<Expr*> place_args;
    bool nothrow = false;
    Expr* nothrow_tag = nullptr;
    auto or_null = [&](Expr* count, i64 size, Expr* made) {
        return null_or(lib_call(HookId::lib_new_probe, {count, int_lit(size, ulong_type, loc)}, loc), made, loc);
    };
    auto paren_type_id = [&] {
        if (!is(Tok::LParen) || !is_type_start(1)) return false;
        usize at = pos_;
        bool ok = softly([&] {
            next();
            (void)type_name();
            return is(Tok::RParen);
        });
        if (ok) {
            usize k = top_next(pos_) - pos_;
            ok = !is_type_start(k) && peek(k).kind != Tok::KwAuto;
        }
        pos_ = at;
        return ok;
    };
    if (cxx() && is(Tok::LParen) && !paren_type_id()) {
        next();
        do
            if (!expand_pack(place_args)) place_args.push_back(assignment());
        while (accept(Tok::Comma));
        expect(Tok::RParen);
        for (Expr*& x : place_args) x = rvalue(x);
        if (!place_args.empty()) place = place_args[0], place_args.erase(place_args.begin());
        if (place && place_args.empty() && class_named(place->ty, "nothrow_t"))
            nothrow_tag = place, place = nullptr, nothrow = true;
        else if (place_args.size() == 1 && !alloc_ops_ && place->ty->is_enum && class_named(place_args[0]->ty, "nothrow_t"))
            nothrow_tag = place_args[0], place_args.clear(), nothrow = true;
    }
    Type* t;
    DeclSpec nds;
    bool paren_tid = cxx() && paren_type_id();
    if (paren_tid) {
        next();
        t = type_name();
        expect(Tok::RParen);
    } else {
        Override in_new(new_type_, cxx());
        nds = decl_spec();
        t = nds.ty;
    }
    bool new_const = (t->cv & Type::cv_const) || (!paren_tid && (nds.is_const || (nds.cv & Type::cv_const)));
    usize stars = 0;
    while (!paren_tid && nds.is_auto && peek(stars).kind == Tok::Star) ++stars;
    if (!paren_tid && cxx() && nds.is_auto && t->kind == TypeKind::Void
        && (peek(stars).kind == Tok::LParen || peek(stars).kind == Tok::LBrace)) {
        usize at = pos_;
        pos_ += stars;
        Type* dt = nullptr;
        bool str = false;
        softly([&] {
            next();
            Expr* x = assignment();
            if (is(Tok::RParen) || is(Tok::RBrace)) dt = x->ty, str = x->kind == ExprKind::Str;
            return true;
        });
        pos_ = at;
        if (dt && dt->kind == TypeKind::Ref) dt = dt->base;
        if (dt && dt->kind == TypeKind::Array) dt = ptr(str ? Types::qual(dt->base, Type::cv_const) : dt->base);
        else if (dt && dt->kind == TypeKind::Func) dt = ptr(dt);
        for (usize s = 0; dt && s < stars; ++s) dt = dt->kind == TypeKind::Ptr ? Types::pointee(dt) : nullptr;
        if (dt && dt->kind != TypeKind::Void) t = Types::unqual(dt);
    }
    if (cxx() && new_const && !paren_tid) t = Types::qual(t, t->cv | Type::cv_const);
    if (cxx() && !paren_tid && (nds.cv & Type::cv_volatile)) t = Types::qual(t, t->cv | Type::cv_volatile);
    if (usize at = pos_; !paren_tid && cxx()) {
        u8 pcv = 0;
        t = ptr_operators(t, &pcv);
        if (pos_ != at) new_const = pcv & Type::cv_const;
        if (pcv) t = Types::qual(t, pcv);
    }
    if (cxx() && !nds.is_auto && (t->kind == TypeKind::Ref || t->kind == TypeKind::Void || t->kind == TypeKind::Func))
        fatal(loc, "new cannot be applied to type '{}'", Types::display(t));
    if (place && is_ctad_placeholder(t) && (is(Tok::LParen) || is(Tok::LBrace))
        && std::none_of(toks_.begin() + pos_ + 1, toks_.begin() + closer(pos_), [](const Token& k) { return k.kind == Tok::LBrace; })) {
        usize at = pos_;
        softly([&] {
            Expr* l = is(Tok::LBrace) ? initializer() : nullptr;
            Vec<Expr*> a = l ? l->args() : parse_args();
            t = ctad_deduce(t, a, loc, !l);
            return true;
        });
        pos_ = at;
    }
    if (t->kind == TypeKind::Array && t->count == Type::unknown_count && !is(Tok::LBrace) && !is(Tok::LParen)
        && !is(Tok::LBrack)) {
        if (sfinae_fails()) return int_lit(0, ptr(t->base), loc);
        fatal(loc, "an array new without a size needs a braced initializer");
    }
    if (cxx() && t->is_class() && t->sd && !t->sd->complete) {
        complete_lazy(t);
        if (!t->sd->complete)
            fatal(loc, "invalid use of incomplete type '{}' in a new-expression", Types::display(t));
    }
    bool arr = cxx() && (is(Tok::LBrack) || (t->kind == TypeKind::Array && t->count > 0 && !t->vla()));
    static const u32 sym_op_new_1 = interner().intern("operator new"),
                     sym_op_new_arr = interner().intern("operator new[]");
    if (nothrow_tag && alloc_ops_ && !global && t->is_struct() && t->sd) {
        Vec<Func*> own;
        collect_methods(t, is(Tok::LBrack) ? sym_op_new_arr : sym_op_new_1, own);
        if (!own.empty()) place = nothrow_tag, nothrow = false;
    }
    if (nothrow_tag && alloc_ops_ && nothrow) {
        Vec<Func*> g;
        global_cands(arr ? sym_op_new_arr : sym_op_new_1, g);
        usize np = t->align > 16 ? 3 : 2;
        for (Func* f : g)
            if (Type* p1 = f->ty->params.size() == np ? f->ty->params[np - 1] : nullptr) {
                if (p1->kind == TypeKind::Ref) p1 = p1->base;
                if (p1->is_struct() && p1->sd == nothrow_tag->ty->sd) place = nothrow_tag, nothrow = false;
            }
    }
    if (cxx() && t->is_class()) check_abstract(t, 0, loc);
    Func* alloc_fn = nullptr;
    Func* del_fn = nullptr;
    Vec<Var*> del_args;
    Func* arr_fn = nullptr;
    Vec<Expr*> arr_args;
    Expr* arr_head = nullptr;
    Var* arr_raw = nullptr;
    Expr* new_align = nullptr;
    Expr* place_size = nullptr;
    bool lib_aligned = false;
    if (place && (alloc_ops_ || !place_args.empty() || !place->ty->is_ptr())) {
        const u32 sym_op_new = arr ? sym_op_new_arr : sym_op_new_1;
        Vec<Expr*> pargs = place_args;
        pargs.insert(pargs.begin(), place);
        pargs.insert(pargs.begin(), place_size = int_lit(t->size ? t->size : 1, ulong_type, loc));
        Vec<Func*> cands;
        if (alloc_ops_ && !global && t->is_struct() && t->sd) {
            collect_methods(t, sym_op_new, cands);
            add_member_templates(t, sym_op_new, pargs, cands, false);
        }
        if (cands.empty() && alloc_ops_ && !global && t->is_struct() && t->sd && !deleted_fns_.empty())
            if (auto it = deleted_fns_.find(sym_op_new); it != deleted_fns_.end())
                for (Func* d : it->second)
                    if (d->cls && d->cls->is_struct() && (d->cls->sd == t->sd || is_base_of(d->cls, t, nullptr)))
                        deleted_call(d, loc);
        bool own = !cands.empty() && !in_runtime();
        if (cands.empty()) global_cands(sym_op_new, cands);
        bool builtin_ok = place_args.empty() && place->ty->is_ptr();
        if (const Entry* e = own ? nullptr : lookup_in(0, sym_op_new); e && e->kind == EntryKind::Template
            && !(builtin_ok && place->ty->base && place->ty->base->kind == TypeKind::Void))
            add_template_cands(static_cast<TemplateDef*>(e->p), pargs, nullptr, cands);
        if (builtin_ok)
            erase_if(cands, [&](Func* f) { return f->ty->params.size() - (f->cls ? f->hidden : 0) < 2 || !f->defaults_from(2); });
        const Entry* av = place_args.empty() && place->ty->is_enum ? lookup_q(-2, interner().intern("align_val_t")) : nullptr;
        if (av && av->kind == EntryKind::Type && same_type(Types::unqual(place->ty), static_cast<Type*>(av->p))
            && !softly([&] { return !cands.empty() && pick_overload(cands, pargs, loc, nullptr, sym_op_new) != nullptr; })) {
            pargs[1] = cast(rvalue(pargs[1]), ulong_type);
            if (arr) {
                new_align = pargs[1];
                place = nullptr;
                place_args.clear();
            } else {
                swap(pargs[0], pargs[1]);
                place = rt_call("aligned_alloc", pargs, loc);
                lib_aligned = true;
                place_args = pargs;
            }
            cands.clear();
            builtin_ok = true;
        } else if (cands.empty() && (!builtin_ok || own)) {
            fatal(loc, "no placement operator new for these arguments");
        }
        if (const Entry* e = t->align > 16 && !cands.empty() ? lookup_q(-2, interner().intern("align_val_t")) : nullptr;
            e && e->kind == EntryKind::Type) {
            Vec<Expr*> al = pargs;
            al.insert(al.begin() + 1, cast(int_lit(t->align, ulong_type, loc), static_cast<Type*>(e->p)));
            Func* f = nullptr;
            if (softly([&] { return (f = pick_overload(cands, al, loc, nullptr, sym_op_new)) != nullptr; })) {
                alloc_fn = f;
                pargs = std::move(al);
            }
        }
        if (!cands.empty() && !alloc_fn)
            alloc_fn = pick_overload(cands, pargs, loc, builtin_ok && !own ? nullptr : "operator new", sym_op_new);
        if (alloc_fn) {
            check_func_access(t, alloc_fn, loc);
            for (usize i = pargs.size(); i < alloc_fn->defaults.size() && alloc_fn->defaults[i]; ++i)
                pargs.push_back(default_arg(alloc_fn, alloc_fn->defaults[i], loc));
            del_fn =exc_active_ && fn_ ? placement_delete(t, global, alloc_fn, arr ? "operator delete[]" : "operator delete", pargs) : nullptr;
            for (usize i = 1; del_fn && i < pargs.size(); ++i) {
                Expr*& a = pargs[i];
                usize pi = (alloc_fn->cls ? alloc_fn->hidden : 0) + i;
                if (pi < alloc_fn->ty->params.size() && alloc_fn->ty->params[pi]->kind == TypeKind::Ref
                    && a->is_lvalue()) {
                    Var* v = new_temp(ptr(a->ty), loc);
                    a = un(ExprKind::Deref, a->ty, comma(assign(var_ref(v, loc), addr_of(a)), var_ref(v, loc)));
                    del_args.push_back(v);
                    continue;
                }
                if ((a->ty->is_class() && !(a->ty->is_struct() && trivial_copy_type(a->ty)))
                    || a->ty->kind == TypeKind::Array) {
                    del_fn = nullptr;
                    break;
                }
                Var* v = new_temp(a->ty, loc);
                a = comma(assign(var_ref(v, loc), a), var_ref(v, loc));
                del_args.push_back(v);
            }
        }
        if (alloc_fn && arr) {
            arr_fn = alloc_fn;
            arr_args = std::move(pargs);
            place = int_lit(0, ptr(void_type), loc);
        } else if (alloc_fn) {
            place = call_func(alloc_fn, pargs, loc);
            place_args = std::move(pargs);
        }
    }
    if (view_on_ && (!place || nothrow)) note_call(nullptr, "operator new", nullptr, {}, loc);
    bool td_array = cxx() && t->kind == TypeKind::Array && t->count > 0 && !t->vla() && !is(Tok::LBrack);
    if (td_array || accept(Tok::LBrack)) {
        Expr* n = nullptr;
        Vec<i64> dims;
        if (td_array) {
            n = int_lit(t->count, long_type, loc);
            for (Type* d = t->base; d->kind == TypeKind::Array; d = d->base) dims.push_back(d->count);
            while (t->kind == TypeKind::Array) t = t->base;
        } else {
            n = is(Tok::RBrack) ? nullptr : cast(expression(), long_type);
            expect(Tok::RBrack);
            if (i64 v; n && n->kind != ExprKind::Int && !has_effects(n) && const_eval(n, &v)) n = int_lit(v, long_type, loc);
        }
        while (!td_array && cxx() && accept(Tok::LBrack)) {
            dims.push_back(const_int(expression()));
            expect(Tok::RBrack);
        }
        for (usize k = dims.size(); k-- > 0;) t = array(t, dims[k]);
        Type* flat = t;
        i64 per = 1;
        while (flat->kind == TypeKind::Array && flat->count > 0) per *= flat->count, flat = flat->base;
        if (flat == t || flat->kind == TypeKind::Array || !flat->is_class()
            || !(needs_construction(flat) || elem_needs_dtor(flat)))
            flat = nullptr;
        Expr* list = nullptr;
        bool value_init = false;
        if (is(Tok::LParen)) {
            Vec<Expr*> a = parse_args();
            if (a.empty() || !cxx()) value_init = true;
            else {
                list = paren_list(std::move(a), loc);
            }
        } else if (is(Tok::LBrace)) {
            list = initializer();
        }
        if (!list && !value_init && cxx() && (!in_runtime() || soft_depth > 0) && (default_init_ill_formed(t, new_const)
            || (t->is_class() && implicit_default_ctor_deleted(t))))
            [[unlikely]]
            fatal(loc, "default initialization of an object of type '{}' is ill-formed", Types::display(t));
        if (list && list->args().size() == 1 && list->args()[0]->kind == ExprKind::Str && t->is_integer()
            && t->size == 1) {
            const String& text = lx_.strings[list->args()[0]->ival];
            Expr* l = mk(ExprKind::InitList, void_type, loc);
            for (usize k = 0; k <= text.size(); ++k) l->args().push_back(int_lit(k < text.size() ? text[k] : 0, t, loc));
            list = l;
        }
        if (list) {
            Type* elems = array(t, Type::unknown_count);
            list = elide_elements(elems, wide_string_elements(elems, list));
        }
        if (!n) {
            if (!list && !(value_init && cxx())) fatal(loc, "an array new without a size needs a braced initializer");
            n = int_lit(list ? i64(list->args().size()) : 0, long_type, loc);
        }
        if (list && n->kind == ExprKind::Int && n->ival >= 0 && i64(list->args().size()) > n->ival) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(list->args()[n->ival]->loc, "too many initializers for '{}'",
                  Types::display(array(t, n->ival)));
        }
        Type* flat_of = nullptr;
        if (flat && place && (!list || list->args().empty()) && !nothrow) {
            flat_of = t;
            n = array_bytes(n, per, 0, loc);
            t = flat;
            flat = nullptr;
        }
        if (flat) {
            if (place || (list && !list->args().empty()))
                fatal(loc, "an array new of arrays of a class with constructors or a destructor is not supported by "
                      "FTLC yet");
            if (nothrow) {
                Var* count = new_temp(long_type, loc);
                Expr* made;
                {
                    Override nothrow_arr(nothrow_new_, true);
                    made = array_new(flat, array_bytes(var_ref(count, loc), per, 0, loc), loc, nullptr, true, global);
                }
                if (last_user_alloc_ || flat->align > 16)
                    made = or_null(array_bytes(var_ref(count, loc), per, 0, loc), flat->size ? flat->size : 1, made);
                return cast(comma(assign(var_ref(count, loc), n), made), ptr(t));
            }
            return cast(array_new(flat, array_bytes(n, per, 0, loc), loc, nullptr, true, global, new_align), ptr(t));
        }
        Expr* r;
        Var* pcnt = nullptr;
        usize arr_rel_mark = SIZE_MAX;
        bool pctor = false;
        if (place) {
            Var* p = new_temp(ptr(t), loc);
            pcnt = new_temp(long_type, loc);
            pctor = t->is_struct() && needs_construction(t);
            if (arr_fn) {
                u32 cookie = array_cookie(t);
                arr_args[0] = cast(array_bytes(var_ref(pcnt, loc), t->size ? t->size : 1, cookie, loc), ulong_type);
                Var* raw = new_temp(ptr(char_type), loc);
                r = assign(var_ref(pcnt, loc), n);
                if (new_may_throw())
                    r = comma(r, lib_call("__ftl_new_array_length", {var_ref(pcnt, loc), int_lit(t->size ? t->size : 1, ulong_type, loc),
                                                                     int_lit(cookie, ulong_type, loc)}, loc));
                r = comma(r, assign(var_ref(raw, loc), cast(call_func(arr_fn, std::move(arr_args), loc), ptr(char_type))));
                if (arr_fn->is_noexcept) arr_head = r, arr_raw = raw, r = nullptr;
                r = comma(r, assign(var_ref(p, loc), cast(binary(ExprKind::Add, var_ref(raw, loc), int_lit(cookie, long_type), loc), ptr(t))));
                if (cookie) {
                    Expr* at = cast(binary(ExprKind::Sub, cast(var_ref(p, loc), ptr(char_type)), int_lit(8, long_type), loc), ptr(long_type));
                    r = comma(r, assign(deref(at, loc), var_ref(pcnt, loc)));
                }
                if (del_fn) {
                    push_release({.t = t, .p = p, .del = del_fn, .args = std::move(del_args), .op = "operator delete[]", .raw = raw, .loc = loc, .global = global});
                    arr_rel_mark = live_.size() - 1;
                }
            } else {
                r = comma(assign(var_ref(p, loc), cast(place, ptr(t))), assign(var_ref(pcnt, loc), n));
            }
            if ((value_init || list)
                && !(list && !pctor && n->kind == ExprKind::Int && writes_whole(t, u64(n->ival), list->args())))
                r = comma(
                    r, rt_call(
                           "memset",
                           {cast(var_ref(p, loc), ptr(void_type)), int_lit(0, int_type),
                            binary(ExprKind::Mul, var_ref(pcnt, loc), int_lit(t->size ? t->size : 1, long_type), loc)},
                           loc
                       )
                );
            if (pctor && !list) r = comma(r, call(array_helper(t, false), {var_ref(p, loc), var_ref(pcnt, loc)}, loc));
            if (arr_rel_mark != SIZE_MAX && !(list && !list->args().empty())) live_.resize(arr_rel_mark);
            r = comma(r, var_ref(p, loc));
            if (arr_head) r = comma(arr_head, null_or(var_ref(arr_raw, loc), r, loc));
        } else {
            bool uninit_elems = !t->is_struct() || needs_construction(t) || !t->needs_zero_init();
            if (!nothrow) return array_new(t, n, loc, list, value_init || list || !uninit_elems, global, new_align);
            Var* count = n->kind == ExprKind::Int ? nullptr : new_temp(long_type, loc);
            auto cnt = [&] { return count ? var_ref(count, loc) : n; };
            Expr* made;
            {
                Override nothrow_arr(nothrow_new_, true);
                made = array_new(t, cnt(), loc, list, value_init || list || !uninit_elems, global, new_align);
            }
            Expr* set = count ? assign(var_ref(count, loc), n) : nullptr;
            if (!last_user_alloc_ && t->align <= 16) return comma(set, made);
            return comma(set, or_null(cnt(), t->size ? t->size : 1, made));
        }
        if (list && !list->args().empty()) {
            Var* p = new_temp(ptr(t), loc);
            Expr* seq = assign(var_ref(p, loc), r);
            auto elem = [&](usize k) {
                return un(ExprKind::Deref, t, binary(ExprKind::Add, var_ref(p, loc), int_lit(i64(k), long_type), loc));
            };
            usize el_mark = arr_rel_mark != SIZE_MAX ? arr_rel_mark : live_.size();
            for (usize k = 0; k < list->args().size(); ++k) {
                if (k && t->is_class()) track_constructed(seq, elem(k - 1), t, loc);
                Expr* el = elem(k);
                Expr* a = list->args()[k];
                if (exc_active_ && fn_ && !no_exc_check_)
                    add_elem_cleanup(a, el_mark);
                seq = comma(seq, new_list_elem(t, el, a, list, loc, false));
            }
            if (pctor && !(n->kind == ExprKind::Int && n->ival <= i64(list->args().size()))) {
                usize given = list->args().size();
                if (t->is_class()) track_constructed(seq, elem(given - 1), t, loc);
                Expr* more = binary(ExprKind::Gt, var_ref(pcnt, loc), int_lit(i64(given), long_type), loc);
                Expr* rest = call(
                    array_helper(t, false),
                    {binary(ExprKind::Add, var_ref(p, loc), int_lit(i64(given), long_type), loc),
                     binary(ExprKind::Sub, var_ref(pcnt, loc), int_lit(i64(given), long_type), loc)},
                    loc
                );
                seq = comma(seq, when(more, rest, loc));
            }
            live_.resize(el_mark);
            return comma(seq, var_ref(p, loc));
        }
        if (pctor && list) {
            Var* q = new_temp(ptr(t), loc);
            r = comma(
                comma(assign(var_ref(q, loc), r), call(array_helper(t, false), {var_ref(q, loc), var_ref(pcnt, loc)}, loc)),
                var_ref(q, loc)
            );
        }
        return flat_of ? cast(r, ptr(flat_of)) : r;
    }
    bool placed = place && !lib_aligned;
    bool via = false;
    usize rel_mark = live_.size();
    Var* p = nullptr;
    bool null_ok = false;
    auto allocate = [&] {
        last_user_alloc_ = nullptr;
        bool given = place;
        if (!place) place = user_alloc_aligned(t, "operator new", {int_lit(t->size ? t->size : 1, ulong_type, loc)}, loc, global);
        if (!place) place = user_alloc(t, "operator new", {int_lit(t->size ? t->size : 1, ulong_type, loc)}, loc, global);
        if (!given && place) alloc_mark(place, 1);
        if (Vec<Func*> own; !place && alloc_ops_ && !global && !in_runtime() && t->is_struct() && t->sd
            && (collect_methods(t, interner().intern("operator new"), own), !own.empty()))
            fatal(loc, "no matching function for call to '{}::operator new'", Types::display(t));
        null_ok = !placed && place && last_user_alloc_ && last_user_alloc_->is_noexcept;
        if (Expr* v = nothrow && !placed ? nothrow_via(place, int_lit(t->size ? t->size : 1, ulong_type, loc), loc) : nullptr)
            place = v, null_ok = via = true;
        if (!place && t->align > 16)
            place = alloc_mark(rt_call("aligned_alloc", {int_lit(t->align, ulong_type, loc), int_lit(t->size ? t->size : 1, ulong_type, loc)}, loc), 1);
        p = new_temp(ptr(t), loc);
        if (exc_active_ && fn_ && (!placed || del_fn)) {
            push_release({.t = t, .p = p, .del = del_fn, .args = std::move(del_args), .op = "operator delete", .loc = loc, .global = global, .nothrow = nothrow && !del_fn});
            if (!temps_.empty()) live_.back().after_temp = temps_.back();
        }
    };
    bool ctad = is_ctad_placeholder(t);
    if (!ctad) allocate();
    Vec<Expr*> args;
    Expr* list = nullptr;
    bool paren = is(Tok::LParen);
    if (paren)
        args = parse_args();
    else if (is(Tok::LBrace)) {
        list = initializer();
        args = list->args();
    }
    if (ctad) {
        t = ctad_deduce(t, args, loc, !list);
        if (place_size) place_size->ival = t->size ? t->size : 1;
        Vec<Func*> own;
        if (place_size && alloc_ops_ && !global && t->is_struct() && t->sd && place_args.size() > 1 && place_args[0] == place_size)
            collect_methods(t, sym_op_new_1, own), add_member_templates(t, sym_op_new_1, place_args, own, false);
        if (Func* f = own.empty() ? nullptr : pick_overload(own, place_args, loc, "operator new", sym_op_new_1)) {
            place = call_func(f, place_args, loc);
            if (del_fn) del_fn = placement_delete(t, global, f, "operator delete", place_args);
        }
        allocate();
    }
    if (!paren && !list && cxx() && (!in_runtime() || soft_depth > 0) && (default_init_ill_formed(t, new_const)
            || (t->is_class() && implicit_default_ctor_deleted(t)))) [[unlikely]]
        fatal(loc, "default initialization of an object of type '{}' is ill-formed", Types::display(t));
    Expr* obj = un(ExprKind::Deref, t, var_ref(p, loc));
    bool by_ctor = false;
    Expr* init = new_init(t, obj, args, list, loc, &by_ctor);
    live_.resize(rel_mark);
    auto user_default = [&] {
        if (t->is_struct() && t->sd)
            for (Func* m : t->sd->methods)
                if (m->is_ctor && m->ty->params.size() == m->hidden && !outranked_ctor(m)) return !m->defaulted;
        return false;
    };
    bool owning = t->needs_zero_init() && !by_ctor;
    bool zero = !by_ctor || list || owning
        || (args.empty() && (!paren || value_init_zeroes(t) || (!user_default() && !padding_free(t))));
    if (!paren && !list && !owning) zero = false;
    if (t->empty_class()) zero = false;
    if (list && by_ctor && !args.empty() && !owning) zero = false;
    if (zero && !args.empty() && !owning && (args.size() == 1 && t->is_scalar() || writes_whole(t, 0, args)))
        zero = false;
    Expr* seq = !place
        ? assign(
              var_ref(p, loc),
              alloc_mark(cast(
                  nothrow
                      ? rt_call(zero ? "calloc" : "malloc",
                                zero ? Vec<Expr*>{int_lit(1, ulong_type, loc), int_lit(t->size ? t->size : 1, ulong_type, loc)}
                                     : Vec<Expr*>{int_lit(t->size ? t->size : 1, ulong_type, loc)}, loc)
                  : new_may_throw()
                      ? lib_call(HookId::lib_new_zero_or_throw,
                                 {int_lit(t->size ? t->size : 1, ulong_type, loc), int_lit(zero, int_type, loc)}, loc)
                      : rt_call(
                            zero ? "__ftl_alloc" : "__ftl_alloc_raw", {int_lit(t->size ? t->size : 1, long_type)}, loc
                        ),
                  ptr(t)
              ), 1)
          )
        : !zero
        ? assign(var_ref(p, loc), cast(place, ptr(t)))
        : comma(
              assign(var_ref(p, loc), cast(place, ptr(t))),
              rt_call(
                  "memset", {cast(var_ref(p, loc), ptr(void_type)), int_lit(0, int_type), int_lit(t->size, long_type)},
                  loc
              )
          );
    Expr* made = comma(comma(seq, init), var_ref(p, loc));
    bool own_null = nothrow && !place;
    if ((alloc_fn && alloc_fn->is_noexcept) || null_ok || own_null) {
        Expr* c = cond_of({made->ty, var_ref(p, loc),
            comma(seq->kind == ExprKind::Comma ? seq->b : int_lit(0, int_type, loc), comma(init, var_ref(p, loc))),
            cast(int_lit(0, long_type, loc), made->ty)}, loc);
        made = comma(seq->kind == ExprKind::Comma ? seq->a : seq, c);
    }
    return nothrow && !own_null && !via ? or_null(int_lit(1, long_type, loc), t->size ? t->size : 1, made) : made;
}

Expr* Parser::new_init(Type* t, Expr* obj, Vec<Expr*>& args, Expr* list, SrcLoc loc, bool* by_ctor, bool forwarded) {
    if (cxx() && !list && !args.empty() && is_dependent(t)) return nullptr;
    drop_string_allocator(t, args);
    if (list && t->is_string() && char_list(list)) args = {string_from_list(list, loc)}, list = nullptr;
    Expr* init = nullptr;
#if FTLC_CUDA
    bool il_ctor = list && t->is_struct() && !list->args().empty() && has_user_ctor(t) && aggregate_class(t->sd);
#else
    bool il_ctor = false;
#endif
    if (list && t->is_struct() && !list->args().empty())
        for (Type* c = t; c && c->is_struct() && !il_ctor; c = c->sd->inherit_ctors) {
            for (Func* m : c->sd->methods)
                if (m->is_ctor && m->ty->params.size() > m->hidden) il_ctor |= is_init_list(unref(m->ty->params[m->hidden]));
            for (TemplateDef* td : c->sd->member_templates)
                il_ctor |= !il_ctor && td->is_ctor && !td->runtime && template_list_param(td, list);
        }
    if (list && t->is_struct() && t->sd->inherit_ctors && t->sd->inherit_ctors == t->sd->lib_base && !list->args().empty())
        il_ctor |= t->sd->lib_base->is_owning();
    if (il_ctor) {
        init = list_init(t, obj, list, loc);
    } else if (t->is_class()) {
        Expr* same = forwarded ? nullptr : same_class_prvalue(t, list ? list->args() : args, list != nullptr);
        init = same ? elide_into(obj, same) : construct(t, obj, args, loc);
        if (init && by_ctor) *by_ctor = true;
        if (!init) {
            if (!list) {
                list = paren_list(args, loc);
            }
            init = aggregate_init(obj, list);
        }
    } else if (t->is_string() && args.size() >= 2) {
        init = string_ctor_n(obj, args, loc);
    } else if (t->is_vector() && (args.size() > 1 || list || (args.size() == 1 && !args[0]->ty->is_vector()))) {
        Var* tmp = new_temp(Types::unqual(t), loc);
        Expr* vi = vector_init(tmp, args, list, loc);
        init = comma(vi ? vi : int_lit(0, int_type, loc), bin(ExprKind::Assign, t, obj, var_ref(tmp, loc)));
        init = comma(
            init,
            rt_call(
                "memset",
                {cast(addr_of(var_ref(tmp, loc)), ptr(void_type)), int_lit(0, int_type), int_lit(t->size, long_type)},
                loc
            )
        );
    } else if (!args.empty()) {
        if (args.size() > 1 && !t->is_class())
            fatal(args[1]->loc.line ? args[1]->loc : loc, "too many initializers for a new-expression of '{}'",
                  Types::display(t));
        if (list && !t->is_class() && args[0]->kind != ExprKind::InitList) brace_narrowing(args[0], t);
        if (list && cxx() && t->is_enum && list->args().size() == 1) {
            enum_direct_list(t, list);
            check_enum_conv(args[0] = list->args()[0], t);
        }
        if (cxx() && t->is_scalar() && args[0]->ty->is_class())
            args[0] = explicit_cast(args[0], t);
        if (t->kind == TypeKind::Bool && args[0]->ty->kind == TypeKind::Ptr && args[0]->ty->nullp)
            args[0] = cast(args[0], t);
        if (cxx() && t->is_owning() && !list) {
            check_owning_init(t, args[0], OwnInit::Direct);
            args[0] = direct_string_arg(t, args[0]);
        }
        init = copy_owning(obj, args[0], loc, true);
    }
    return init;
}

u32 Parser::array_cookie(Type* t) {
    bool need = elem_needs_dtor(t);
    if (!need && alloc_ops_ && t->is_struct() && t->sd) {
        Vec<Func*> members;
        collect_methods(t, interner().intern("operator delete[]"), members);
        bool unsized = false, sized = false;
        for (Func* f : members) {
            usize np = f->ty->params.size() - (f->cls ? f->hidden : 0);
            if (np == 1 && !f->ty->variadic) unsized = true;
            else if (np == 2 && !f->ty->variadic && same_type(f->ty->params.back(), ulong_type)) sized = true;
        }
        need = sized && !unsized;
    }
    return need ? max<u32>(8, t->align) : 0;
}

Expr* Parser::new_list_elem(Type* t, Expr* el, Expr* a, Expr* list, SrcLoc loc, bool list_ctor) {
    if (t->is_class()) {
        Vec<Expr*> one{a};
        Expr* c = a->kind == ExprKind::InitList ? list_init(t, el, a, loc, InitKind::CopyList) : elide_into(el, a);
        if (!c && (list_ctor || a->kind != ExprKind::InitList))
            c = construct(t, el, one, loc, in_runtime() ? InitKind::Direct : InitKind::Copy);
        return c ? c : assign(el, a);
    }
    if (t->kind == TypeKind::Array && a->kind == ExprKind::InitList)
        return init_array(el, t, a, loc, !in_runtime(), list->lv_comma);
    if (t->kind != TypeKind::Array && !list->lv_comma) brace_narrowing(a, t);
    return t->kind == TypeKind::Array ? bin(ExprKind::Assign, t, el, a) : assign(el, a);
}

Expr* Parser::array_bytes(Expr* n, i64 size, i64 header, SrcLoc loc) {
    auto total = [&](Expr* x) {
        x = binary(ExprKind::Mul, x, int_lit(size, long_type, loc), loc);
        return header ? binary(ExprKind::Add, x, int_lit(header, long_type, loc), loc) : x;
    };
    if (n->kind == ExprKind::Int || (size == 1 && !header)) return total(n);
    Var* v = n->kind == ExprKind::Var && n->ty == long_type ? nullptr : new_temp(long_type, loc);
    auto cnt = [&] { return v ? var_ref(v, loc) : var_ref(n->var, loc); };
    Expr* fits = binary(ExprKind::Le, cast(cnt(), ulong_type), int_lit((INT64_MAX - header) / size, ulong_type, loc), loc);
    Expr* r = cond_of({long_type, fits, total(cnt()), int_lit(-1, long_type, loc)}, loc);
    return v ? comma(assign(var_ref(v, loc), n), r) : r;
}

Expr* Parser::array_new(Type* t, Expr* n, SrcLoc loc, Expr* list, bool zero, bool global, Expr* align) {
    bool cls = t->is_class();
    u32 sz = t->size ? t->size : 1;
    u32 cookie = array_cookie(t);
    Var* cnt = new_temp(long_type, loc);
    Var* p = new_temp(ptr(t), loc);
    bool throws = new_may_throw()
        || (has_exc_ && cxx() && !nothrow_new_ && n->kind != ExprKind::Int
            && lookup(interner().intern("__ftl_new_array_or_throw")));
    bool checked = n->kind != ExprKind::Int && !throws && !nothrow_new_;
    Expr* bytes = checked ? array_bytes(var_ref(cnt, loc), sz, cookie, loc)
                          : binary(ExprKind::Mul, var_ref(cnt, loc), int_lit(sz, long_type), loc);
    if (cookie && !checked) bytes = binary(ExprKind::Add, bytes, int_lit(cookie, long_type), loc);
    Expr* seq = assign(var_ref(cnt, loc), n);
    usize given = list ? list->args().size() : 0;
    if (given && cxx() && n->kind != ExprKind::Int) {
        Expr* least = int_lit(i64(given), long_type, loc);
        seq = comma(seq, throws && !nothrow_new_
                             ? lib_call("__ftl_new_array_init_length", {var_ref(cnt, loc), least}, loc)
                             : when(binary(ExprKind::Lt, var_ref(cnt, loc), least, loc),
                                    assign(var_ref(cnt, loc), int_lit(-1, long_type, loc)), loc));
    }
    Expr* raw = throws
        ? lib_call(
              "__ftl_new_array_or_throw",
              {var_ref(cnt, loc), int_lit(sz, ulong_type, loc), int_lit(cookie, ulong_type, loc),
               int_lit(zero, int_type, loc)},
              loc
          )
        : rt_call(zero ? "__ftl_alloc" : "__ftl_alloc_raw", {bytes}, loc);
    alloc_mark(raw, 2);
    Expr* al = align ? align : int_lit(t->align, ulong_type, loc);
    Expr* over = !align && t->align <= 16 ? nullptr
        : throws && !nothrow_new_
        ? lib_call("__ftl_new_handled", {cast(bytes, ulong_type), cast(al, ulong_type), int_lit(0, bool_type, loc)}, loc)
        : rt_call(nothrow_new_ ? "aligned_alloc" : "__ftl_alloc_aligned", {al, cast(bytes, ulong_type)}, loc);
    if (over) alloc_mark(over, 2);
    last_user_alloc_ = nullptr;
    Expr* u = align ? nullptr : user_alloc_aligned(t, "operator new[]", {cast(bytes, ulong_type)}, loc, global);
    if (!u && !align) u = user_alloc_aligned(t, "operator new", {cast(bytes, ulong_type)}, loc, global);
    if (!u && !align) u = user_alloc(t, "operator new[]", {cast(bytes, ulong_type)}, loc, global);
    if (!u && !align) u = user_alloc(t, "operator new", {cast(bytes, ulong_type)}, loc, true);
    if (u) alloc_mark(u, 2);
    if (u && throws)
        u = comma(lib_call("__ftl_new_array_length",
                           {var_ref(cnt, loc), int_lit(sz, ulong_type, loc), int_lit(cookie, ulong_type, loc)}, loc),
                  u);
    bool null_ok = u && last_user_alloc_ && last_user_alloc_->is_noexcept;
    if (nothrow_new_ && u)
        if (Expr* v = nothrow_via(u, cast(bytes, ulong_type), loc)) u = v, null_ok = true, last_user_alloc_ = nullptr;
    Expr* head = nullptr;
    Var* m = nullptr;
    if (!u && over && throws)
        over = comma(lib_call("__ftl_new_array_length",
                              {var_ref(cnt, loc), int_lit(sz, ulong_type, loc), int_lit(cookie, ulong_type, loc)}, loc),
                     over);
    if (u || over) {
        if (!u) u = over;
        m = new_temp(ptr(void_type), loc);
        Expr* got = assign(var_ref(m, loc), u);
        if (null_ok) head = comma(seq, got), seq = nullptr, got = var_ref(m, loc);
        raw = zero ? comma(got, rt_call("memset", {var_ref(m, loc), int_lit(0, int_type), bytes}, loc)) : got;
    } else if (nothrow_new_) {
        m = new_temp(ptr(void_type), loc);
        Expr* ok = binary(ExprKind::Le, cast(var_ref(cnt, loc), ulong_type),
                          int_lit(i64((0x7fffffffffffffffULL - cookie - 1) / sz), ulong_type, loc), loc);
        Expr* size = cast(binary(ExprKind::Add, bytes, int_lit(1, long_type, loc), loc), ulong_type);
        Expr* a = cond_of({ptr(void_type), ok,
            zero ? rt_call("calloc", {int_lit(1, ulong_type, loc), size}, loc) : rt_call("malloc", {size}, loc),
            cast(int_lit(0, long_type, loc), ptr(void_type))}, loc);
        head = comma(seq, assign(var_ref(m, loc), a)), seq = nullptr;
        raw = var_ref(m, loc);
    }
    Var* h = nullptr;
    if (cookie) {
        h = new_temp(ptr(long_type), loc);
        seq = comma(seq, assign(var_ref(h, loc), cast(raw, ptr(long_type))));
        seq = comma(
            seq,
            assign(
                var_ref(p, loc),
                cast(binary(ExprKind::Add, cast(var_ref(h, loc), ptr(char_type)), int_lit(cookie, long_type), loc), ptr(t))
            )
        );
        Expr* at = cast(binary(ExprKind::Sub, cast(var_ref(p, loc), ptr(char_type)), int_lit(8, long_type), loc), ptr(long_type));
        seq = comma(seq, assign(deref(at, loc), var_ref(cnt, loc)));
    } else {
        seq = comma(seq, assign(var_ref(p, loc), cast(raw, ptr(t))));
    }
    usize rel_mark = live_.size();
    if (exc_active_ && fn_ && (cls || list)) {
        push_release({.t = t, .p = p, .del = nullptr, .args = {}, .op = "operator delete[]", .raw = h, .cnt = cnt, .loc = loc, .elem = sz, .header = cookie, .global = global, .nothrow = nothrow_new_});
    }
    auto elem = [&](usize k) {
        return un(ExprKind::Deref, t, binary(ExprKind::Add, var_ref(p, loc), int_lit(i64(k), long_type), loc));
    };
    for (usize k = 0; k < given; ++k) {
        if (k && cls) track_constructed(seq, elem(k - 1), t, loc);
        Expr* el = elem(k);
        Expr* a = list->args()[k];
        if (exc_active_ && fn_ && !no_exc_check_)
            add_elem_cleanup(a, rel_mark);
        seq = comma(seq, new_list_elem(t, el, a, list, loc, true));
    }
    bool all_given = list && n->kind == ExprKind::Int && n->ival <= i64(given);
    if (list && !all_given && cls) no_explicit_default(t, loc);
    if (cls && list && !all_given && n->kind == ExprKind::Int && n->ival - i64(given) <= 64
        && t->is_struct() && t->sd) {
        bool dflt = false, il = false;
        for (Func* m : t->sd->methods)
            if (m->is_ctor) {
                usize np = m->ty->params.size() - m->hidden;
                if (np == 0 || m->ty->variadic || (!m->defaults.empty() && m->defaults[0])) dflt = true;
                else if (np == 1) {
                    Type* p0 = m->ty->params[m->hidden];
                    il |= is_init_list(unref(p0));
                }
            }
        if (il && !dflt) {
            for (i64 k = i64(given); k < n->ival; ++k) {
                if (k) track_constructed(seq, elem(usize(k - 1)), t, loc);
                Expr* e = mk(ExprKind::InitList, void_type, loc);
                seq = comma(seq, list_init(t, elem(usize(k)), e, loc));
            }
            all_given = true;
        }
    }
    if (cls && needs_construction(t) && !all_given) {
        if (given) track_constructed(seq, elem(given - 1), t, loc);
        Expr* rest = call(
            array_helper(t, false),
            {binary(ExprKind::Add, var_ref(p, loc), int_lit(i64(given), long_type), loc),
             binary(ExprKind::Sub, var_ref(cnt, loc), int_lit(i64(given), long_type), loc)},
            loc
        );
        if (given)
            rest = when(binary(ExprKind::Gt, var_ref(cnt, loc), int_lit(i64(given), long_type), loc),
                        rest, loc);
        seq = comma(seq, rest);
    }
    live_.resize(rel_mark);
    if (head) return comma(head, null_or(var_ref(m, loc), comma(seq, var_ref(p, loc)), loc));
    return comma(seq, var_ref(p, loc));
}

Expr* Parser::null_or(Expr* c, Expr* made, SrcLoc loc) {
    return cond_of({made->ty, c, made, cast(int_lit(0, long_type, loc), made->ty)}, loc);
}

Expr* Parser::destroy_releasing(Var* pv, Var* raw, bool global, SrcLoc loc, Expr* rel) {
    Type* t = pv->ty->base;
    if (!exc_active_ || !fn_) return destroy(deref(var_ref(pv, loc), loc), true);
    push_release({.t = t, .p = pv, .del = nullptr, .args = {}, .op = "operator delete", .raw = raw, .loc = loc, .global = global, .rel = rel});
    Expr* d = destroy(deref(var_ref(pv, loc), loc), true);
    live_.pop_back();
    return d;
}

Expr* Parser::class_release(Type* t, Expr* mem, Expr* dyn_size, bool is_array, bool global, SrcLoc loc) {
    mem = cast(mem, ptr(void_type));
    const char* op = is_array ? "operator delete[]" : "operator delete";
    Vec<Func*> members;
    if (alloc_ops_ && !global && t->is_struct() && t->sd) collect_methods(t, interner().intern(op), members);
    if (members.size() > 1 && t->sd->bases.size() > 1 && ambiguous_method(t, interner().intern(op), members).first)
        fatal(loc, "request for member '{}' is ambiguous in '{}'", op, Types::display(t));
    bool sized_first = (!is_array || dyn_size) && members.empty();
    Expr* size = dyn_size ? dyn_size : int_lit(t->size, ulong_type, loc);
    Expr* u = nullptr;
    for (const char* aop : {op, "operator delete"}) {
        if (!u && sized_first) u = user_alloc_aligned(t, aop, {mem, size}, loc, global);
        if (!u) u = user_alloc_aligned(t, aop, {mem}, loc, global);
        if (!u) u = user_alloc_aligned(t, aop, {mem, size}, loc, global);
    }
    if (!u && sized_first) u = user_alloc(t, op, {mem, size}, loc, global);
    if (!u) u = user_alloc(t, op, {mem}, loc, global);
    if (!u && alloc_ops_ && (!is_array || dyn_size || !members.empty())) u = user_alloc(t, op, {mem, size}, loc, global);
    if (!u && is_array) u = user_alloc(t, "operator delete", {mem}, loc, true);
    return u ? u : rt_call("free", {mem}, loc);
}

Expr* Parser::delete_expr(SrcLoc loc) {
    bool global = global_alloc_;
    global_alloc_ = false;
    if (!alloc_scan_done_) [[unlikely]] predeclare_alloc_ops();
    bool is_array = false;
    if (accept(Tok::LBrack)) {
        expect(Tok::RBrack);
        is_array = true;
    }
    Expr* p = unary();
    if (cxx() && p->ty->is_class() && p->ty->sd) {
        Vec<Func*> fs, hiders;
        conversion_functions(p->ty, fs, hiders);
        Type* to = nullptr;
        bool one = true;
        for (Func* m : fs)
            if (Type* r = Types::unqual(unref(m->ty->base));
                !m->is_explicit && r->is_ptr() && r->base->kind != TypeKind::Func)
                one = one && (!to || same_type(to, r)), to = r;
        if (to && one)
            if (Expr* c = user_conversion(p, to)) p = c;
    }
    p = rvalue(p);
    if (!p->ty->is_ptr())
        fatal(loc, "type '{}' argument given to 'delete', expected pointer", Types::display(p->ty));
    Type* t = p->ty->base;
    complete_lazy(t);
    if (is_array && t->kind == TypeKind::Array) {
        Type* et = t->elem();
        if (et->is_class() && (needs_construction(et) || elem_needs_dtor(et))) {
            t = et;
            p = cast(p, ptr(et));
        }
    }
    if (wall_ && !is_array && t->is_struct() && warn_on(Warn::DeleteNonVirtualDtor)) check_delete_dtor(t, loc);
    Expr* dyn_size = nullptr;
    auto release = [&](Expr* mem) { return alloc_mark(class_release(t, mem, dyn_size, is_array, global, loc), is_array ? 6 : 5); };
    Func* destroying = nullptr;
    Type* destroying_tag = nullptr;
    bool vdtor = t->is_struct() && t->sd && t->sd->polymorphic
        && any_of(t->sd->vtable, [&](Func* v) { return v->method == S_dtor; });
    if (alloc_ops_ && !global && !is_array && t->is_struct() && t->sd && !vdtor) destroying = destroying_delete_of(t, &destroying_tag);
    if (!destroying && t->is_struct() && t->sd && t->sd->dtor) check_func_access(t, t->sd->dtor, loc);
    if (alloc_ops_ && !global && !vdtor && t->is_struct() && t->sd) {
        Vec<Func*> ops{destroying};
        if (!destroying) ops.clear(), collect_methods(t, interner().intern(is_array ? "operator delete[]" : "operator delete"), ops);
        for (Func* f : ops)
            if (f->access && (f == destroying || f->ty->params.size() == f->hidden + 1u)) check_func_access(t, f, loc);
    }
    bool owning = !destroying && !is_array && t->is_owning();
    u32 cookie = is_array && !destroying ? array_cookie(t) : 0;
    if (!destroying && !owning && !cookie && !elem_needs_dtor(t)) {
        if (!alloc_ops_) return cast(release(p), void_type);
        Var* nv = new_temp(p->ty, loc);
        Expr* c = cond_of({void_type, binary(ExprKind::Ne, var_ref(nv, loc), int_lit(0, ptr(void_type)), loc),
            cast(release(var_ref(nv, loc)), void_type), cast(int_lit(0, int_type, loc), void_type)}, loc);
        return comma(assign(var_ref(nv, loc), p), c);
    }
    Var* pv = new_temp(p->ty, loc);
    Expr* set = assign(var_ref(pv, loc), p);
    Expr* body;
    if (destroying) {
        body = destroying_call(destroying, destroying_tag, t, var_ref(pv, loc), loc);
    } else if (is_array && cookie) {
        Var* hv = new_temp(ptr(long_type), loc);
        body = assign(var_ref(hv, loc), cast(binary(ExprKind::Sub, cast(var_ref(pv, loc), ptr(char_type)),
                                                    int_lit(cookie, long_type), loc), ptr(long_type)));
        Expr* count = deref(cast(binary(ExprKind::Sub, cast(var_ref(pv, loc), ptr(char_type)), int_lit(8, long_type), loc),
                                 ptr(long_type)), loc);
        if (elem_needs_dtor(t)) {
            bool track = exc_active_ && fn_;
            if (track) {
                push_release({.t = t, .p = pv, .del = nullptr, .args = {}, .op = "operator delete[]", .raw = hv, .loc = loc, .global = global});
            }
            body = comma(body, call(array_helper(t, true), {var_ref(pv, loc), count}, loc));
            if (track) live_.pop_back();
        }
        if (alloc_ops_ && t->is_class())
            dyn_size = binary(ExprKind::Add, binary(ExprKind::Mul, cast(count, ulong_type), int_lit(t->size, ulong_type, loc), loc),
                              int_lit(cookie, ulong_type, loc), loc);
        body = comma(body, release(var_ref(hv, loc)));
    } else if (owning) {
        body = comma(destroy_any(deref(var_ref(pv, loc), loc)), release(var_ref(pv, loc)));
    } else if (vdtor) {
        Var* cid = new_temp(int_type, loc);
        Expr* get = assign(var_ref(cid, loc), member(deref(var_ref(pv, loc), loc), t->sd->cid_offset, int_type));
        if (alloc_ops_)
            dyn_size = call(id_dispatch_func(dsize_funcs_, t, "::__dsize", ulong_type, {int_type}),
                            {var_ref(cid, loc)}, loc);
        Expr* off =
            call(dynamic_cast_offset_func(t, nullptr), {var_ref(cid, loc), cast(var_ref(pv, loc), long_type)}, loc);
        Expr* top = binary(ExprKind::Add, cast(var_ref(pv, loc), long_type), off, loc);
        Expr* rt_top = cond_of({long_type, call(rt("__builtin_is_constant_evaluated"), {}, loc),
            cast(var_ref(pv, loc), long_type), top}, loc);
        Var* topv = new_temp(ptr(void_type), loc);
        Expr* set_top = assign(var_ref(topv, loc), cast(rt_top, ptr(void_type)));
        Expr* rel = release(var_ref(topv, loc));
        if (alloc_ops_ && !global) {
            Expr* own = call(id_dispatch_func(mdel_funcs_, t, "::__mdel", int_type,
                                              {int_type, ptr(void_type), ulong_type}),
                             {var_ref(cid, loc), var_ref(topv, loc), dyn_size}, loc);
            rel = cond_of({void_type, binary(ExprKind::Ne, own, int_lit(0, int_type, loc), loc),
                cast(int_lit(0, int_type, loc), void_type), cast(rel, void_type)}, loc);
        }
        body = comma(destroy_releasing(pv, topv, global, loc, alloc_ops_ && !global ? rel : nullptr), rel);
        if (alloc_ops_ && !global) {
            Expr* own = call(id_dispatch_func(ddel_funcs_, t, "::__ddel", int_type, {int_type, ptr(void_type)}),
                             {var_ref(cid, loc), var_ref(topv, loc)}, loc);
            body = cond_of({void_type, binary(ExprKind::Ne, own, int_lit(0, int_type, loc), loc),
                cast(int_lit(0, int_type, loc), void_type), cast(body, void_type)}, loc);
        }
        body = comma(comma(get, set_top), body);
    } else {
        body = comma(destroy_releasing(pv, nullptr, global, loc), release(var_ref(pv, loc)));
    }
    Expr* c = cond_of({void_type, binary(ExprKind::Ne, var_ref(pv, loc), int_lit(0, ptr(void_type)), loc),
        cast(body, void_type), cast(int_lit(0, int_type, loc), void_type)}, loc);
    return comma(set, c);
}

usize Parser::targs_end(usize k) const {
    for (int a = 0, p = 0; k < toks_.size(); ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Eof || t == Tok::Semi || (t == Tok::LBrace && p == 0)) return 0;
        if (opens(t)) ++p;
        else if (closes(t) && --p < 0) return 0;
        else if (p == 0 && (a += angle_nesting(t)) <= 0) return a == 0 ? k + 1 : 0;
    }
    return 0;
}

[[gnu::always_inline]] Parser::ParamExtent Parser::param_ellipsis() {
    usize e = pos_;
    for (int d = 0; toks_[e].kind != Tok::Eof; ++e) {
        Tok k = toks_[e].kind;
        if (d == 0 && (k == Tok::Comma || k == Tok::RParen)) break;
        if (usize ae = k == Tok::Lt && e > pos_ && toks_[e - 1].kind == Tok::Ident ? targs_end(e) : 0) e = ae - 1;
        else if (opens(k)) ++d;
        else if (closes(k)) --d;
    }
    usize ell = toks_[e - 1].kind == Tok::Ellipsis ? e - 1
        : e >= 2 && toks_[e - 1].kind == Tok::Ident && toks_[e - 2].kind == Tok::Ellipsis ? e - 2
                                                                                          : 0;
    if (ell) return {ell, e, ell};
    for (usize k = pos_ + 2; k < e; ++k)
        if (Tok b = toks_[k - 1].kind;
            toks_[k].kind == Tok::Ellipsis && (b == Tok::Amp || b == Tok::AmpAmp || b == Tok::Star)
            && toks_[k - 2].kind == Tok::LParen)
            return {k, e, e};
    return {0, e, 0};
}

void Parser::c_nested_tags(Type* c, SrcLoc loc) {
    for (const auto& [ns, nt] : c->sd->nested)
        if (nt->is_struct() && nt->sd->outer == c) {
            if (auto [t, fresh] = tags_.try_emplace(ns, nt); fresh) tu_tag(ns, nt, loc);
            else if (t->second != nt && t->second->is_struct() && t->second->sd->complete)
                error(loc, "redefinition of '{} {}'", nt->sd->is_union ? "union" : "struct",
                      String(interner().name(ns)));
            c_nested_tags(nt, loc);
        } else if (const EnumDef* d = enum_def(nt); d && d->cls == c && typedef_named(ns) != nt) {
            c_enum_tags_[ns] = nt;
            declare(ns, EntryKind::Type, nt, 1, loc);
        }
    for (const StructDef::Enumerator& e : c->sd->enumerators) declare(e.sym, EntryKind::EnumConst, e.ty, e.v, loc);
}

}
}
