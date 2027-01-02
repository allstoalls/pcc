// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if FTLC_CUDA

#include "cuda/front/cuda.h"
#include "front/libimage.h"
#endif
#include "front/parser_impl.h"

namespace Ftl {

bool Parser::tgmath() {
    if (tgmath_ < 0)
        tgmath_ = (!cxx() || unit_langs_)
            && contains(lx_.includes, "tgmath.h");
#if FTLC_CUDA
    return tgmath_ && !in_runtime() && !cxx() && library_header("tgmath.h");
#else
    return tgmath_ && !in_runtime() && !cxx();
#endif
}

Expr* Parser::call_overload_set(const Entry* e, Vec<Expr*>& args, Vec<TArg>* explicit_args, SrcLoc loc) {
    if (view_on_) [[unlikely]]
        return call_overload_set_noted(e, args, explicit_args, loc);
    return call_overload_set_impl(e, args, explicit_args, loc);
}

Expr* Parser::user_operator(StringView op, Vec<Expr*> operands, SrcLoc loc, bool exact) {
    if (view_on_) [[unlikely]]
        return user_operator_noted(op, std::move(operands), loc, exact);
    return user_operator_impl(op, std::move(operands), loc, exact);
}

Expr* Parser::method_call(Expr* obj, u32 name, Vec<Expr*>& args, SrcLoc loc, bool user_site) {
    if (view_on_) [[unlikely]]
        return method_call_noted(obj, name, args, loc, user_site);
    return method_call_impl(obj, name, args, loc, user_site);
}

Expr* Parser::construct_subobject(Type* t, Expr* obj, Vec<Expr*>& args, SrcLoc loc) {
    Override sv(vb_sub_cls_, t->is_struct() && !t->sd->vbases.empty() ? t : nullptr);
    return construct(t, obj, args, loc);
}

Var* Parser::new_var(u32 name, Type* ty) {
    Var* v = arena().make<Var>();
    v->name = name;
    v->ty = ty;
    return v;
}

Func* Parser::internal_func(u32 name, Type* ret, ListRef<Type*> ps, InitList<const char*> names) {
    Func* f = arena().make<Func>();
    f->name = name;
    f->ty = func(ret, ps, false);
    prog_.funcs.push_back(f);
    for (usize i = 0; i < ps.size(); ++i)
        f->params.push_back(new_var(names.size() ? interner().intern(names.begin()[i]) : 0, ps[i]));
    f->locals = f->params;
    return f;
}

void Parser::add_hidden_params(Vec<Var*>& params, Type* self_cls, Type* ret) {
    if (self_cls) params.insert(params.begin(), new_var(S_this, ptr(self_cls)));
    if (ret->is_aggregate()) params.insert(params.begin(), new_var(sym_ret_, ptr(ret)));
}

const String& Parser::assert_func_name() {
    if (assert_fn_ != fn_ || !fn_) {
        assert_fn_ = fn_;
        assert_fn_name_ = cxx() ? pretty_name(fn_) : func_name();
    }
    return assert_fn_name_;
}

String Parser::func_name() const {
    if (!fn_) return String();
    String n(interner().name(fn_->name));
    if (n.starts_with("__ftl_")) return String();
    n = String(last_name(n));
    if (usize p = n.find('<'); p != String::npos && !n.starts_with("operator")) n = n.substr(0, p);
    return n;
}

Parser::SavedSite Parser::enter_site(Site kind, usize pos, SrcLoc loc) {
    SavedSite sv{site_pos_, site_kind_, site_loc_, site_fn_};
    if (!site_pos_ || site_fn_ != fn_)
        site_pos_ = u32(pos), site_kind_ = kind, site_loc_ = loc, site_fn_ = fn_;
    return sv;
}

SrcLoc Parser::use_site(SrcLoc loc) const {
    if (!site_pos_ || site_fn_ != fn_) return loc;
    usize p = site_pos_;
    auto at = [&](usize k) { return SrcLoc{toks_[k].line, toks_[k].col}; };
    auto open_of = [&](usize k) {
        for (int d = 0; k > 0; --k) {
            d += closes(toks_[k].kind) ? 1 : opens(toks_[k].kind) ? -1 : 0;
            if (!d) break;
        }
        return k;
    };
    Tok last = toks_[p - 1].kind;
    if (site_kind_ == Site::Member) {
        if (fn_ && fn_->is_ctor && toks_[p].kind == Tok::LBrace && last == Tok::RParen) {
            usize o = open_of(p - 1);
            if (o < 2 || (toks_[o - 2].kind != Tok::Colon && toks_[o - 2].kind != Tok::Comma)) return at(p);
        }
        return at(p - 1);
    }
    if (last != Tok::RParen && !(last == Tok::RBrace && site_kind_ == Site::Ctor)) return site_loc_;
    return at(site_kind_ == Site::Ctor ? p - 1 : open_of(p - 1));
}

namespace {

static bool has_this(const Func* f) { return f->cls && !f->is_static; }
static usize sret_count(const Func* f) { return f->ty->base->is_aggregate() ? 1 : 0; }

void Parser::named_fn(Func* f) {
    if (!w_unused_fn_ || f->runtime || !no_odr_use_fn_ || no_odr_use_fn_ != fn_) return;
    note_user_of(f);
    f->referenced = true;
}

bool Parser::in_class_instance(const Type* c) {
    for (const Type* o = c->sd->outer; o && o->is_struct() && o->sd; o = o->sd->outer)
        if (o->sd->tmpl) return true;
    return false;
}

bool Parser::conversion_fn(const Func* f) {
    if (!f->method) return false;
    StringView n = interner().name(f->method);
    return n.starts_with("operator ") && n != "operator new" && n != "operator new[]" && n != "operator delete"
        && n != "operator delete[]" && n != "operator co_await";
}

void Parser::use(Func* f) {
    if (hard_off_gate_) return;
    if (w_unused_fn_ && !f->runtime) note_user_of(f);
    f->referenced = true;
#if FTLC_CUDA
    if (f->elsewhere) return;
#endif
    if (f->probe_from && !sfinae_)
        if (auto it = probe_callees_.find(f); it != probe_callees_.end()) {
            Vec<Func*> callees = std::move(it->second);
            probe_callees_.erase(it);
            f->probe_from = false;
            for (Func* g : callees) {
                use(g);
                if (g->queued && !g->body) g->queued_by = f;
            }
        }
    if (f->queued && !f->body && !f->body_use && body_soft_ == soft_depth && !decltype_depth_) f->body_use = true;
    Type* c = f->cls ? f->cls : f->friend_of();
    if (unevaluated() && !f->body && !f->queued
        && (f->tmpl_inst
            || (c && !f->is_virtual && (c->sd->tmpl || in_class_instance(c) || (f->lazy && c->sd->is_closure))
                && (conversion_fn(f) || (f->method != S_dtor && (!(f->is_ctor || f->method == S_assign)
                                                                 || !(f->defaulted || f->default_assign || f->implicit))
                                         && f->ty->base != auto_ret_ && f->ty->base != auto_ref_ret_
                                         && f->ty->base != decltype_auto_ret_)))))
        return;
    if (!f->body && !f->queued && !f->on_placeholders && (f->lazy || (f->cls && (f->cls->sd->tmpl || in_class_instance(f->cls))))) {
        f->queued = true;
        f->queued_by = fn_;
        if (!f->use_pos) {
            f->use_pos = u32(!in_runtime() ? user_tok_pos() : fn_ && fn_->use_pos ? fn_->use_pos : user_pos_);
            f->used_from = fn_;
        }
        if (thr_gate_) thr_gated_.push_back(f), f->gated = true;
        else if (!wr_gate_.empty()) wr_gated_.push_back({f, wr_gate_.back()}), f->gated = true;
        else if (ld_gate_) ld_gated_.push_back(f), f->gated = true;
        else lazy_queue_.push_back(f);
    } else if (!f->body && f->queued && f->gated) {
        if (!thr_gate_)
            if (auto it = find(thr_gated_, f); it != thr_gated_.end()) {
                thr_gated_.erase(it);
                f->gated = false;
                lazy_queue_.push_back(f);
                return;
            }
        for (usize i = 0; i < wr_gated_.size(); ++i)
            if (wr_gated_[i].f == f) {
                if (!thr_gate_ && !wr_gate_.empty() && wr_gate_.back() == wr_gated_[i].v) return;
                wr_gated_[i] = wr_gated_.back();
                wr_gated_.pop_back();
                f->gated = false;
                lazy_queue_.push_back(f);
                return;
            }
        if (!ld_gate_ || thr_gate_ || !wr_gate_.empty())
            if (auto it = find(ld_gated_, f); it != ld_gated_.end()) {
                ld_gated_.erase(it);
                f->gated = false;
                lazy_queue_.push_back(f);
            }
    }
}

bool Parser::is_base_of(Type* base, Type* derived, u32* offset) {
    if (!derived || !base || !derived->is_class() || !base->is_class()) return false;
    if (derived->sd->complete && !(base_name_bits(derived->sd) & class_name_bit(base->sd))) return false;
    if (nv_base_offset(base, derived, offset)) return true;
    for (const VBase& v : derived->sd->vbases) {
        u32 o = 0;
        if (v.ty->sd == base->sd || nv_base_offset(base, v.ty, &o)) {
            if (offset) *offset = v.offset + o;
            return true;
        }
    }
    return false;
}

bool Parser::nv_base_offset(Type* base, Type* derived, u32* offset) {
    for (const BaseSpec& b : derived->sd->bases) {
        if (b.is_virtual) continue;
        if (b.ty->sd == base->sd) {
            if (offset) *offset = b.offset;
            return true;
        }
        u32 o = 0;
        if (nv_base_offset(base, b.ty, &o)) {
            if (offset) *offset = b.offset + o;
            return true;
        }
    }
    return false;
}

const VBase* Parser::vbase_path(Type* base, Type* derived, u32* off) {
    if (!derived->is_class() || !base->is_class() || nv_base_offset(base, derived, nullptr)) return nullptr;
    for (const VBase& v : derived->sd->vbases) {
        if (v.ty->sd == base->sd) {
            *off = 0;
            return &v;
        }
        if (nv_base_offset(base, v.ty, off)) return &v;
    }
    return nullptr;
}

Expr* Parser::vbase_lvalue(Expr* obj, const VBase& v) {
    return un(ExprKind::Deref, v.ty, member(obj, v.ptr_offset, ptr(v.ty)));
}

Type* Parser::lib_base_type(Type* t) {
    if (!t->is_class()) return nullptr;
    StructDef* sd = t->sd;
    if (!sd->lib_base && sd->bases.empty() && sd->vbases.empty()) return nullptr;
    auto key = [sd] {
        if (sd->complete) return UINT64_MAX - 1;
        return u64{sd->fields.size()} << 44 | u64{sd->bases.size() + sd->vbases.size()} << 32
            | (sd->methods.size() + sd->statics.size() + sd->using_from.size());
    };
    bool hit = !sd->lazy && sd->lib_base_at == key();
#ifndef FTL_CHECKED
    if (hit) return sd->lib_base_memo;
#endif
    u32 off;
    const Field* fd = find_field(t, S___base, &off);
    Type* lb = fd && fd->intrinsic_base ? fd->ty : nullptr;
    if (hit && lb != sd->lib_base_memo) fatal(peek().loc(), "internal: stale lib_base_type memo");
    if (!sd->lazy) sd->lib_base_memo = lb, sd->lib_base_at = key();
    return lb;
}

Expr* Parser::lib_subobject(Expr* e) {
    u32 off;
    const Field* fd = e->ty->is_class() ? find_field(e->ty, S___base, &off) : nullptr;
    if (!fd || !fd->intrinsic_base) return nullptr;
    bool xv = e->xvalue;
    Expr* m = member(e->is_lvalue() ? e : materialize(e), off, fd->ty);
    return xv || !e->is_lvalue() ? as_xvalue(m) : m;
}

bool Parser::declares_deleted(StructDef* sd, u32 name) {
    auto it = sd->deleted_members ? deleted_fns_.find(name) : deleted_fns_.end();
    return it != deleted_fns_.end() && any_of(it->second, [&](Func* d) { return d->cls && d->cls->sd == sd; });
}

Parser::LibLookup Parser::lib_lookup(Type* cls, u32 name) {
    if (!cls->is_struct() || !cls->sd->user_class || !lib_base_method(cls, name)) return LibLookup::Plain;
    StructDef* sd = cls->sd;
    bool from = any_of(sd->using_from, [&](const auto& u) { return u.first == name; });
    if (sd->lib_base && !from && std::ranges::contains(sd->using_members, name)) return LibLookup::Joined;
    if (from || declares_member(sd, name) || declares_deleted(sd, name)) return LibLookup::Hidden;
    Type* one = nullptr;
    usize n = sd->lib_base ? 1 : 0;
    for (const BaseSpec& b : sd->bases)
        if (b.ty->is_struct() && (lib_base_type(b.ty) || class_declares(b.ty, name))) ++n, one = b.ty;
    if (n > 1) return LibLookup::Ambiguous;
    return one ? lib_lookup(one, name) : LibLookup::Plain;
}

bool Parser::class_declares(Type* cls, u32 name) {
    u32 off;
    if (name == S___base || find_field(cls, name, &off)) return true;
    Scratch<Func*> buf(func_scratch_);
    Vec<Func*>& fs = buf.v;
    collect_methods(cls, name, fs);
    if (!fs.empty()) return true;
    lazy_named(cls->sd, name);
    if (contains(cls->sd->member_templates, name, &TemplateDef::name)) return true;
    if (contains(cls->sd->statics, name, &PlainPair<u32, Var*>::first)) return true;
    if (declares_deleted(cls->sd, name)) return true;
    return any_of(cls->sd->bases, [&](const BaseSpec& b) { return class_declares(b.ty, name); });
}

usize Parser::base_subobjects(Type* base, Type* d) {
    auto nv = [&](auto& self, Type* t) -> usize {
        usize n = t->sd->lib_base && t->sd->lib_base->sd == base->sd;
        for (const BaseSpec& b : t->sd->bases)
            if (!b.is_virtual && b.ty->is_class()) n += (b.ty->sd == base->sd) + self(self, b.ty);
        return n;
    };
    usize n = nv(nv, d);
    for (const VBase& v : d->sd->vbases) n += (v.ty->sd == base->sd) + nv(nv, v.ty);
    return n;
}

bool Parser::mem_ptr_base(Type* base, Type* derived) {
    u32 off;
    return is_base_of(base, derived, nullptr) && base_subobjects(base, derived) == 1 && !vbase_path(base, derived, &off)
        && public_base(base, derived);
}

Expr* Parser::upcast(Expr* p, Type* to_base, bool glvalue) {
    Type* d = p->ty->base;
    u32 off = 0;
    if (!d->is_class() || d->sd == to_base->sd || !(is_base_of(to_base, d, &off) || lib_base_of(to_base, d, &off)))
        return p;
    const StructDef* m = d->sd;
    while (m->bases.size() == 1) m = m->bases[0].ty->sd;
    if (m->bases.size() > 1 && base_subobjects(to_base, d) > 1) [[unlikely]] {
        if (sfinae_fails(true)) return p;
        fatal(p->loc, "'{}' is an ambiguous base of '{}'", Types::display(to_base), Types::display(d));
    }
    const Expr* q = p;
    while (q->kind == ExprKind::Cast || q->kind == ExprKind::Add || q->kind == ExprKind::Comma)
        q = q->kind == ExprKind::Comma ? q->b : q->a;
    bool nonnull = glvalue || q->kind == ExprKind::AddrOf
        || (q->kind == ExprKind::Var && q->var && (q->var->name == S_this || q->var == this_var_));
    SrcLoc loc = p->loc;
    auto guarded = [&](Var* t, Expr* r) {
        Expr* set = assign(var_ref(t, loc), p);
        return comma(set, cond_of({ptr(to_base),
            bin(ExprKind::Ne, int_type, cast(var_ref(t, loc), long_type), int_lit(0, long_type)), r,
            int_lit(0, ptr(to_base), loc)}, loc));
    };
    if (const VBase* v = vbase_path(to_base, d, &off)) {
        Var* t = nonnull ? nullptr : new_temp(p->ty, loc);
        Expr* vb = addr_of(vbase_lvalue(un(ExprKind::Deref, d, t ? var_ref(t, loc) : p), *v));
        Expr* r = off ? bin(ExprKind::Add, ptr(to_base), cast(vb, ptr(char_type)), int_lit(off, long_type)) : vb;
        return t ? guarded(t, cast(r, ptr(to_base))) : cast(r, ptr(to_base));
    }
    if (off == 0) return un(ExprKind::Cast, ptr(to_base), p);
    if (!cxx() || nonnull) return bin(ExprKind::Add, ptr(to_base), p, int_lit(off, long_type));
    Var* t = new_temp(p->ty, loc);
    return guarded(t, bin(ExprKind::Add, ptr(to_base), var_ref(t, loc), int_lit(off, long_type)));
}

bool Parser::same_signature_from(Type* a, usize ai, Type* b, usize bi) {
    if (a->params.size() - ai != b->params.size() - bi || a->variadic != b->variadic) return false;
    for (usize i = 0; i + ai < a->params.size(); ++i) {
        Type* x = a->params[ai + i];
        Type* y = b->params[bi + i];
        if (x->kind == TypeKind::Ref && y->kind == TypeKind::Ref) {
            if (!same_type(x->base, y->base)) return false;
            if (x->copy_in != y->copy_in) return false;
            if (x->rref != y->rref && !x->copy_in && !y->copy_in) return false;
            if (!x->copy_in && !y->copy_in && (x->pcv | x->base->cv) != (y->pcv | y->base->cv)) return false;
        } else if (!same_type(x, y)) {
            return false;
        }
    }
    return true;
}

static u64 signature_digest(const Type* fty) {
    u64 h = fty->params.size() * 2 + fty->variadic;
    auto mix = [&](u64 v) { h = (h ^ v) * 0x9e3779b97f4a7c15, h ^= h >> 29; };
    for (Type* t : fty->params)
        for (bool more = true; more;) {
            t = Types::unqual(t), more = false;
            if (t->is_enum || (t->is_class()))
                mix(reinterpret_cast<uptr>(t->is_enum ? static_cast<void*>(t) : t->sd));
            else if (mix(u64(t->kind)); (t->kind == TypeKind::Ref || t->kind == TypeKind::Ptr) && !t->mem_of && !t->nullp)
                t = t->base, more = true;
        }
    return h;
}

ParamCv Parser::param_cv(Type* fty, ListRef<Var*> params) {
    ParamCv pcv;
    pcv.resize(cxx() && params.size() == fty->params.size() ? params.size() : 0);
    for (usize i = 0; i < pcv.size(); ++i) {
        Type* pt = fty->params[i];
        bool r = pt->kind == TypeKind::Ref && !pt->copy_in;
        u8 c = params[i]->cv & (r ? Var::obj_const : pt->kind == TypeKind::Ptr ? Var::pointee_const : 0);
        if (params[i]->name != sym_ret_ && pt->kind == TypeKind::Ptr && !pt->mem_of && (Types::pointee_cv(pt) & Type::cv_const))
            c |= Var::pointee_const;
        if (r && ((pt->pcv | pt->base->cv) & Type::cv_const)) c |= Var::obj_const;
        if (r && ((pt->pcv | pt->base->cv) & Type::cv_volatile)) c |= Var::obj_vol;
        pcv[i] = c;
    }
    return pcv;
}

void Parser::OverloadIndex::add(Func* f, u64 digest) {
    Row r{f, {}};
    for (usize i = 0; i < 2 && f->hidden + i < f->ty->params.size(); ++i)
        if (Type* p = unref(f->ty->params[f->hidden + i]); p->is_enum) r.enums[i] = Types::unqual(p);
    rows.push_back(r), seen.insert(digest);
}

void Parser::index_overloads(Func* head, Func* last) {
    OverloadIndex ix{last, last->ns, {}, {}};
    auto add = [&](Func* f) {
        Type* r = f->ty->base;
        return f->ns == ix.ns && r != auto_ret_ && r != auto_ref_ret_ && r != decltype_auto_ret_
            && (ix.add(f, signature_digest(f->ty)), true);
    };
    for (Func* f = head; f; f = f->next_overload)
        if (!add(f)) return;
    if (add(last)) overload_index_[head] = std::move(ix);
}

void Parser::set_defaults(Func* f, Vec<Var*>& params) {
    if (params.size() < f->hidden) return;
    usize n = params.size() - f->hidden;
    if (f->defaults.empty() && none_of(params.begin() + f->hidden, params.end(), &Var::dflt_pos))
        return;
    if (f->defaults.size() < n) f->defaults.resize(n, 0);
    bool check = cxx() && !f->runtime && !in_runtime();
    for (usize i = 0; i < n; ++i)
        if (u32 d = params[f->hidden + i]->dflt_pos) {
            if (check && f->defaults[i] && f->defaults[i] != d && f->defaults[i] >= tu_start_)
                fatal(params[f->hidden + i]->loc.line ? params[f->hidden + i]->loc : f->loc,
                      "redefinition of default argument for parameter %zu of '%s'", i + 1,
                      String(interner().name(f->name)).c_str());
            if (!f->defaults[i]) defaults_changed_ = ++overload_revision_;
            f->defaults[i] = d;
        }
    if (!check || f->tmpl_inst || in_template_code() || !instantiating_.empty() || class_inst_depth_) return;
    for (usize i = 1; i < n; ++i)
        if (f->defaults[i - 1] && !f->defaults[i])
            fatal(params[f->hidden + i]->loc.line ? params[f->hidden + i]->loc : f->loc,
                  "default argument missing for parameter %zu of '%s'", i + 1, String(interner().name(f->name)).c_str());
}

void Parser::add_sret_param(Type*& fty, Vec<Var*>& params, const Type* shared) {
    if (!fty->base->is_aggregate()) return;
    if (fty == shared)
        fty = arena().make<Type>(*fty), fty->ptr_cache = fty->unq = fty->quals = nullptr;
    Var* r = new_var(sym_ret_, ptr(fty->base));
    params.insert(params.begin(), r);
    fty->params.insert(fty->params.begin(), r->ty);
}

Func* Parser::declare_func(u32 name, Type* ty, SrcLoc loc, Vec<Var*>& params) {
    Func* f = declare_func_impl(name, ty, loc, params);
    f->set_pack_syms(packs_of(ty));
    return f;
}

void Parser::note_fn_view(Func* f, u32 sym, SrcLoc loc, bool first) {
    note_fn_place(sym, loc);
    if (!view_filter_ || !cxx() || f->cls || in_runtime() || f->runtime) return;
    if ((f->extern_c || f->c_linkage) && !decl_internal_) {
        c_fn_views_[f].push_back({static_cast<u32>(tu_count_), read_of_line(loc.line)});
        return;
    }
    if (first && (depth() != 0 || class_body_depth_ || cur_class_)) return;
    if (FnPlace& p = fn_places_[sym]; p.unit != ~0u) {
        if (first) fn_pending_.push_back({f, p.pending}), p.pending = u32(fn_pending_.size());
        return;
    }
    auto it = first ? tu_view_decls_.try_emplace(f).first : tu_view_decls_.find(f);
    if (it != tu_view_decls_.end())
#if FTLC_CUDA
        it->second.push_back({reading_unit(), read_of_line(loc.line)}), f->view_kept = fn_views_ = cand_filters_ = true;
}

void Parser::note_template_view(TemplateDef* td, SrcLoc loc, bool first) {
    if (!view_filter_ || !cxx() || in_runtime() || td->runtime || depth() != 0 || class_body_depth_) return;
    note_fn_place(td->name, loc);
    if (FnPlace& p = fn_places_[td->name]; p.unit != ~0u) {
        if (first) tmpl_pending_.push_back({td, p.templates}), p.templates = u32(tmpl_pending_.size());
        return;
    }
    tu_view_decls_[td].push_back({reading_unit(), read_of_line(loc.line)}), td->view_kept = true;
}

void Parser::note_partial_view(TemplateDef* ps, usize at) {
    const SrcLoc loc = toks_[at].loc();
    const u32 read = read_of_line(loc.line);
    if (!view_filter_ || !cxx() || in_runtime() || ps->runtime) return;
    if (!read && !in_tu_main(loc)) return;
    tu_view_decls_[ps].push_back({reading_unit(), read}), ps->view_kept = true;
#else
        it->second.push_back({static_cast<u32>(tu_count_), read_of_line(loc.line)}), f->view_kept = fn_views_ = cand_filters_ = true;
#endif
}

void Parser::note_fn_place(u32 sym, SrcLoc loc) {
    if (!view_filter_ || !cxx()) return;
    if (sym >= fn_places_.size()) fn_places_.resize(max<usize>(sym + 64, fn_places_.size() * 2));
    FnPlace& p = fn_places_[sym];
    if (p.unit == ~0u) return;
#if FTLC_CUDA
    u32 read = in_runtime() ? ~0u : read_of_line(loc.line), unit = reading_unit() + 1;
#else
    u32 read = in_runtime() ? ~0u : read_of_line(loc.line), unit = u32(tu_count_ + 1);
#endif
    if (p.unit && (read ? read == p.read : !p.read && unit == p.unit)) return;
    if (!p.unit && !interner().name(sym).starts_with("operator")) {
        p.unit = unit, p.read = read;
        return;
    }
    for (u32 i = p.pending; i; i = fn_pending_[i - 1].second)
        tu_view_decls_[fn_pending_[i - 1].first].push_back({p.unit - 1, p.read}), fn_pending_[i - 1].first->view_kept = true;
#if FTLC_CUDA
    for (u32 i = p.templates; i; i = tmpl_pending_[i - 1].second) {
        TemplateDef* td = tmpl_pending_[i - 1].first;
        tu_view_decls_[td].push_back({p.unit - 1, p.read}), td->view_kept = true;
    }
#endif
    if (p.pending) fn_views_ = cand_filters_ = true;
#if FTLC_CUDA
    if (p.unit && sym < table_.size())
        for (const Entry& e : table_[sym]) {
            if (e.depth || e.rt || e.member) continue;
            const i64 value = e.kind == EntryKind::EnumConst ? e.value : 0;
            name_places_[{sym, e.ns, e.p, value}].push_back({p.unit - 1, p.read});
        }
    p = {~0u, 0, 0, 0};
#else
    p = {~0u, 0, 0};
#endif
}

int Parser::inline_ns_redeclared(const Func* f, u32 sym, u32 ns, SrcLoc loc) {
    bool unnamed = false;
    while (ns != cur_ns_ && ns && nss_[ns].inl) unnamed |= nss_[ns].sym == 0, ns = nss_[ns].parent;
    if (ns != cur_ns_) return 0;
    if (unnamed) return 1;
    StringView name = interner().name(sym);
    diag_note_at(f->loc, "the other '{}'", name);
    error(loc, "'{}' is already declared in an inline namespace inside this one: this declaration is another "
          "function, and calls to it are ambiguous", name);
    return -1;
}

static bool same_register_classes(const Type* a, const Type* b) {
    for (usize i = 0; i < a->params.size() && i < b->params.size(); ++i)
        if (a->params[i]->is_float() != b->params[i]->is_float()) return false;
    return a->base->kind == TypeKind::Void || b->base->kind == TypeKind::Void
        || a->base->is_float() == b->base->is_float();
}

static bool replaces_library(const Type* lib, const Type* own) {
    auto kind = [](const Type* t) { return t->is_float() ? 1 : t->is_integer() ? 2 : t->is_ptr() ? 3 : 4; };
    if (lib->params.size() != own->params.size()) return false;
    for (usize i = 0; i < own->params.size(); ++i)
        if (kind(lib->params[i]) != kind(own->params[i])) return false;
    return lib->base->kind == TypeKind::Void || own->base->kind == TypeKind::Void || kind(lib->base) == kind(own->base);
}

Func* Parser::declare_func_impl(u32 name, Type* ty, SrcLoc loc, Vec<Var*>& params) {
    note_overload_decl(name);
    if (!in_runtime() && ty && ty->kind == TypeKind::Func) {
        static const u32 iter_move = interner().intern("iter_move");
        if (name == iter_move) lib_redirects_ |= 2;
        for (Type* p : ty->params)
            if (unref(p)->is_string()) {
                if (name >= string_funcs_.size()) string_funcs_.resize(name + 1, 0);
                string_funcs_[name] = 1;
                break;
            }
    }
    if (u32 to = decl_alias_ ? decl_alias_ - 1 : 0; to && !in_runtime()
        && !interner().name(name).starts_with("operator")
        && !(!ty->variadic && scalar_signature(ty) && runtime_func(interner().name(name))))
            if (const Entry* te = lookup(to); te && te->kind == EntryKind::Func && to != name
                && !alias_retyped(ty, static_cast<Func*>(te->p)->ty)) {
                Func* target = static_cast<Func*>(te->p);
                if (const Entry* own = lookup(name); !own || own->p != target) {
                    if (Func* g = own && own->kind == EntryKind::Func ? static_cast<Func*>(own->p) : nullptr;
                        g && !g->body && !g->lazy && !g->link && same_signature(g->ty, target->ty))
                        g->link = target;
                    declare(name, EntryKind::Func, target, 0, loc);
                }
                return target;
            }
    const Entry* e =
        (cxx() && block_fn_decl_ && !in_runtime()) || (nss_.size() > 1 && (depth() == 0 || force_global_))
            ? lookup_in(cur_ns_, name, false) : lookup(name);
#if FTLC_CUDA
    if (view_filter_ && e && e->kind == EntryKind::Func && static_cast<Func*>(e->p)->ns != e->ns && !in_runtime()
        && depth() == 0) {
        note_fn_place(name, loc);
        if (entry_hidden(name, *e)) e = nullptr;
    }
#endif
    if (e && c_lib_end_ && in_c_lib()) {
        if (none_of(c_lib_entries_, [&](auto& c) { return c.second.p == e->p; })) e = nullptr;
    }
    u8 hidden = ty->base->is_aggregate() ? 1 : 0;
    ParamCv pcv = param_cv(ty, params);
    auto cv_differs = [&](const Func* f) { return f->param_cv.size() == pcv.size() && f->param_cv != pcv; };
    auto same_redecl_signature = [&](const Func* f) {
        if (same_signature(f->ty, ty)) return true;
        bool placeholder = ty->base == auto_ret_ || ty->base == auto_ref_ret_ || ty->base == decltype_auto_ret_;
        if (!placeholder || f->hidden <= hidden || f->ty->params.size() < f->hidden) return false;
        Type t = *f->ty;
        t.params.erase(t.params.begin(), t.params.begin() + (f->hidden - hidden));
        return same_signature(&t, ty);
    };
    if (e && e->kind == EntryKind::Func && e->depth == 0 && cxx() && !in_runtime() && depth() == 0 && table_[name].size() > 1
        && static_cast<Func*>(e->p)->ns != cur_ns_) {
        auto declares = [&](const Entry& x) {
            TemplateDef* td = x.kind == EntryKind::Template ? static_cast<TemplateDef*>(x.p) : nullptr;
            for (Func* f = td ? (td->is_class ? nullptr : td->plain) : static_cast<Func*>(x.p); f; f = f->next_overload)
                if (f->ns == cur_ns_ && !f->runtime && same_redecl_signature(f) && !cv_differs(f)) return true;
            return false;
        };
        if (!declares(*e))
            for (const Entry& x : table_[name])
                if (&x != e && (x.kind == EntryKind::Func || x.kind == EntryKind::Template) && x.depth == 0 && x.ns == cur_ns_ && declares(x)) {
                    e = &x;
                    break;
                }
    }
    auto make = [&]() {
        Func* f = arena().make<Func>();
        f->name = ns_mangle(name);
        f->ns = cur_ns_;
        f->ty = ty;
        f->loc = loc;
        f->hidden = hidden;
        f->ret_cv = last_ret_cv_;
        f->is_noexcept = last_noexcept_;
        f->strict_noexcept = last_noexcept_strict_;
        f->noexcept_false = last_noexcept_spec_ && !last_noexcept_;
        f->runtime = in_runtime();
        f->c_runtime = runtime_c_pos(pos_);
        f->param_cv = pcv;
        f->extern_c = cxx() && user_extern_c_ && !in_runtime() && !cur_class_;
        if (unit_langs_ && !in_runtime() && !cur_ns_ && c_linkage()) f->c_linkage = cxx() ? 2 : 1;
        prog_.funcs.push_back(f);
        set_defaults(f, params);
        if (tu_main_lines_) in_runtime() ? note_fn_place(name, loc) : (tu_funcs_.insert(f), note_fn_view(f, name, loc, true));
        return f;
    };
    auto declared_anew = [&] {
        Func* nf = make();
        nf->own_entry = true;
        declare(name, EntryKind::Func, nf, 0, loc);
        return nf;
    };
#if !FTLC_CUDA
    auto user_entry = [&](Func* nf) {
        Entry* x = const_cast<Entry*>(e);
#endif
#if FTLC_CUDA
    auto join_symbol = [&](Func* f) {
        if (lx_.asm_labels.empty() && !f->extern_c && !(unit_langs_ && f->c_linkage == 1)) return;
        u32 label = asm_label(name, loc);
        if (label && Cuda::on() && interner().name(label).starts_with("ptx")) f->ptx_label = label, label = 0;
        if (label && pending(label)) declare_pending(label);
        const bool own_symbol = depth() == 0 && !decl_internal_ && (f->extern_c || !cxx());
        if (!label && !own_symbol) return;
        auto [it, fresh] = asm_symbol_funcs_.try_emplace(label ? label : name, f);
        if (fresh) return;
        Func* o = it->second;
        if (f->extern_c && o->extern_c && o->name == f->name && !same_signature(o->ty, f->ty)
            && (!tu_main_lines_ || tu_funcs_.contains(o))) {
            diag_note_at(o->loc, "previous declaration of '{}'", String(interner().name(name)));
            fatal(loc, "conflicting types for '{}' ('{}', declared before as '{}')", String(interner().name(name)),
                  Types::display(f->ty), Types::display(o->ty));
        }
        const bool c_and_cxx = unit_langs_
            && (f->c_linkage == 1 ? o->extern_c : f->extern_c && o->c_linkage == 1);
        if (!alias_retyped(f->ty, o->ty) || (c_and_cxx && same_register_classes(f->ty, o->ty)))
            asm_same_func_.push_back({f, o}), cand_filters_ = true;
        else if (!label && cxx() && tu_main_lines_ && same_registers(f->ty, o->ty)) c_retyped_.push_back({f, o});
    };
    auto user_entry = [&](Func* nf) {
        Entry* x = const_cast<Entry*>(e);
#endif
        if (decl_internal_ || (!cxx() && !replaces_library(static_cast<Func*>(x->p)->ty, ty)))
            return nf->own_entry = true, declare(name, EntryKind::Func, nf, 0, loc), nf;
        x->p = nf, x->rt = false, forget_lookup(name);
        return nf;
    };
    if (cxx() && e && !in_runtime() && name < table_.size()
#if FTLC_CUDA
        && (e->rt ? view_filter_ && !decl_internal_
            : e->ns != cur_ns_ ? e->ns && nss_[e->ns].inl
#else
        && (e->ns != cur_ns_ ? e->ns && nss_[e->ns].inl
#endif
            : e->kind == EntryKind::Func ? static_cast<Func*>(e->p)->ns != cur_ns_
                                         : e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->ns != cur_ns_))
        for (const Entry& o : table_[name])
#if FTLC_CUDA
            if (o.kind == EntryKind::Func && o.ns == cur_ns_ && &o != e && !o.rt && o.depth == e->depth)
#else
            if (o.kind == EntryKind::Func && o.ns == cur_ns_ && &o != e && o.depth == e->depth)
#endif
                for (Func* f = static_cast<Func*>(o.p); f; f = f->next_overload)
#if FTLC_CUDA
                    if (f->ns == cur_ns_ && same_redecl_signature(f) && !cv_differs(f)) {
                        set_defaults(f, params);
                        if (tu_main_lines_) note_fn_view(f, name, loc);
                        return f;
                    }
#else
                    if (f->ns == cur_ns_ && same_redecl_signature(f) && !cv_differs(f)) return set_defaults(f, params), f;
#endif
    Func** chain = nullptr;
    bool used_chain = false;
    bool lib_set = false;
    bool deduced_ret = ty->base == auto_ret_ || ty->base == auto_ref_ret_ || ty->base == decltype_auto_ret_;
    u64 digest = 0;
    OverloadIndex* index = nullptr;
    auto indexed = [&](Func* head) {
        if (overload_index_.empty() || !head) return false;
        auto it = overload_index_.find(head);
        if (it == overload_index_.end()) return false;
        if (it->second.ns != cur_ns_ || deduced_ret || !used_decl_funcs_.empty()) return overload_index_.erase(it), false;
        index = &it->second, digest = signature_digest(ty);
        return !index->seen.contains(digest);
    };
    if (e && e->kind == EntryKind::Func) {
        Func* head = static_cast<Func*>(e->p);
        if (head->runtime && !in_runtime() && tu_main_lines_ && is(Tok::LBrace) && !decl_internal_ && head->body
            && !head->declared_inline && tu_defs_.contains(head) && same_signature(head->ty, ty))
            tu_redefinition(head, false, loc);
        if (head->runtime && !in_runtime()) {
            if (cxx() && !cur_ns_ && !in_user_std_ && !user_extern_c_ && !head->c_runtime && head->declared_inline
                && is(Tok::LBrace) && same_signature(head->ty, ty)) return declared_anew();
            if ((!head->body || !is(Tok::LBrace)) && !decl_internal_) {
                for (Func* f = head; f; f = f->next_overload)
                    if (same_signature(f->ty, ty) && same_type(f->ty->base, ty->base))
                        return c_lib_prototyped_.insert(f), f;
                auto kind = [](const Type* t) { return t->is_float() ? 1 : t->is_integer() ? 2 : t->is_ptr() ? 3 : 4; };
                bool other_kinds = ty->params.size() == head->ty->params.size() && !ty->params.empty()
                    && kind(ty->base) != kind(head->ty->base);
                for (usize i = 0; !other_kinds && i < ty->params.size() && i < head->ty->params.size(); ++i)
                    other_kinds = kind(ty->params[i]) != kind(head->ty->params[i]);
                bool none = ty->params.empty() && ty->noproto && !is(Tok::LBrace)
                    && !(ty->base == char_type && head->ty->base->size != 1);
                if (!cxx() && none && !other_kinds && !head->ty->variadic && !head->ty->base->is_aggregate()) {
                    Func* nf = declared_anew();
                    nf->link = head;
                    return nf;
                }
                if (!cxx() && (none || ty->params.size() == head->ty->params.size())
                    && !(is(Tok::LBrace) && !ty->params.empty()) && !other_kinds) {
                    c_lib_prototyped_.insert(head);
                    if (none) c_lib_noproto_.insert(head);
                    return head;
                }
                if (!cxx() && !is(Tok::LBrace)) return user_entry(make());
            }
            bool overloads = cxx() && head->name == name && !head->is_static;
            for (Func* f = head; f && overloads; f = f->next_overload) overloads = !same_signature(f->ty, ty);
            Func* nf = make();
            if (overloads) nf->next_overload = head, nf->hides_rt = !cur_ns_;
            if (name == S_handle_contract_violation && !overloads) head->link = nf;
            if ((!cxx() || user_extern_c_) && !decl_internal_ && is(Tok::LBrace)
                && ((same_signature(head->ty, ty) && same_type(head->ty->base, ty->base))
                    || (head->c_runtime && replaces_library(head->ty, ty))
                    || (c_lib_prototyped_.contains(head) && ty->params.size() == head->ty->params.size())))
                head->link = nf;
            return user_entry(nf);
        }
        if (unit_langs_ && !cxx() && !cur_ns_) {
            bool cxx_only = true;
            for (Func* f = head; f && cxx_only; f = f->next_overload) cxx_only = !f->c_linkage;
#if FTLC_CUDA
            if (cxx_only) {
                Func* nf = declared_anew();
                return join_symbol(nf), nf;
            }
#else
            if (cxx_only) return declared_anew();
#endif
        }
        if (unit_langs_ && !cur_ns_ && c_linkage() && !decl_internal_) {
            u8 lang = cxx() ? 2 : 1;
            for (Func* f = head; f; f = f->next_overload)
                if (f->c_linkage && f->c_linkage != lang
                    && !(same_signature(f->ty, ty) && !cv_differs(f) && same_type(f->ty->base, ty->base))) {
                    Func* c = f;
                    while (c->link) c = c->link;
                    if (is(Tok::LBrace) && c->body && tu_main_lines_)
                        tu_redefinition(c, decl_inline_ && c->declared_inline, loc);
                    Func* nf = make();
                    if (is(Tok::LBrace) && !c->body) c->link = nf;
                    else nf->link = c;
                    table_[name].back().p = nf;
                    return nf;
                }
        }
        for (Func **at = nullptr, *f = indexed(head) ? nullptr : head; f; at = &f->next_overload, f = f->next_overload)
            if (!cxx() || (same_redecl_signature(f) && !cv_differs(f))) {
                if (cxx() && e->ns != cur_ns_ && depth() == 0 && decl_ns_ < 0 && !force_global_ && !in_runtime()
                    && !f->runtime && !f->extern_c)
                    if (int via = inline_ns_redeclared(f, name, e->ns, loc); via > 0) return declared_anew();
#if !FTLC_CUDA
                if (decl_internal_ && !collecting_ && in_tu_main(loc) && !tu_funcs_.contains(f)
                    && !(view_filter_ && cxx() && in_group_header(loc) && (f->attrs & FnAttr::Internal))) return declared_anew();
#endif
#if !FTLC_CUDA
                if (cxx() && !decl_internal_ && (f->attrs & FnAttr::Internal) && !f->extern_c && !in_runtime())
                    if (note_fn_place(name, loc); fn_hidden(f)) continue;
#endif
#if FTLC_CUDA
                const bool of_other_file = decl_internal_ && !collecting_ && in_tu_main(loc) && !tu_funcs_.contains(f);
                const bool header_again = cxx() && in_group_header(loc);
                if (of_other_file && !header_again) return declared_anew();
                const bool internal = decl_internal_
                    || ((f->attrs & FnAttr::Internal) && !(Cuda::device() && host_file(u32(tu_count_))));
                if (cxx() && internal && tu_main_lines_ && !in_runtime()) {
                    auto d = f->body ? tu_defs_.find(f) : tu_defs_.end();
                    if (of_other_file || (d != tu_defs_.end() && d->second.unit != tu_count_)) {
#else
                if (cxx() && decl_internal_ && tu_main_lines_ && f->body && !in_runtime())
                    if (auto d = tu_defs_.find(f); d != tu_defs_.end() && d->second.unit != tu_count_) {
#endif
                        Func* nf = make();
                        nf->next_overload = f->next_overload;
                        if (read_of_line(f->loc.line)) {
#if !FTLC_CUDA
                            nf->next_overload = f, f->view_exact = f->exact_older = nf->view_exact = true;
#endif
#if FTLC_CUDA
                            nf->next_overload = f;
#endif
                            if (auto v = tu_view_decls_.find(f); v != tu_view_decls_.end())
                                std::erase_if(v->second, [&](const Pair<u32, u32>& s) { return s.first == tu_count_ && !s.second; });
                        }
                        if (at) *at = nf;
                        else const_cast<Entry*>(e)->p = nf, forget_lookup(name);
                        if (!at && in_group_header(loc)) tu_local(name, nf, loc);
                        overload_index_.erase(head);
                        return nf;
                    }
#if FTLC_CUDA
                }
#endif
                if (!cxx() && tu_main_lines_ && !in_runtime() && !ty->noproto && !f->ty->noproto
                    && !ty->variadic && !f->ty->variadic && (f->link || f->ty->params.size() != ty->params.size())
                    && !tu_funcs_.contains(f) && same_register_classes(f->ty, ty)) {
                    Func* c = f;
                    while (c->link) c = c->link;
                    if (is(Tok::LBrace) && c->body) return c;
                    Func* nf = make();
                    if (is(Tok::LBrace)) c->link = nf;
                    else nf->link = c;
                    auto first = c_view_first_.find(f);
                    Func* view = c_view_first_[nf] = first != c_view_first_.end() ? first->second : f;
                    const_cast<Entry*>(e)->p = nf, forget_lookup(name);
                    if (is(Tok::LBrace) && func_ids_.contains(view)) func_id(nf, visible_func_type(nf));
                    return nf;
                }
                if (!cxx() && !f->body && f->ty->params.size() == f->hidden && !f->ty->variadic
                    && ty->params.size() > hidden && same_type(f->ty->base, ty->base))
                    f->ty = ty;
                if (!cxx() && is(Tok::LBrace) && f->link && f->link->runtime) f->link = nullptr;
                auto deduced = [&](Type* r) { return r == auto_ret_ || r == auto_ref_ret_ || r == decltype_auto_ret_; };
                if (cxx() && !in_runtime() && !f->runtime && !deduced(f->ty->base) && !deduced(ty->base)
                    && !same_type(f->ty->base, ty->base)) [[unlikely]] {
                    Type *a = f->ty->base, *b = ty->base;
                    bool by_ptr = false;
                    for (; (a->is_ptr() || a->kind == TypeKind::Ref) && a->kind == b->kind; a = a->base, b = b->base)
                        by_ptr = true;
                    if (by_ptr && a->is_struct() && b->is_struct() && f->extern_c && user_extern_c_ && tu_main_lines_
                        && !tu_funcs_.contains(f) && same_register_classes(f->ty, ty)) {
                        Func* c = f;
                        while (c->link) c = c->link;
                        if (is(Tok::LBrace) && c->body) return c;
                        Func* nf = make();
                        if (is(Tok::LBrace)) c->link = nf;
                        else nf->link = c;
                        auto first = c_view_first_.find(f);
                        c_view_first_[nf] = first != c_view_first_.end() ? first->second : f;
                        nf->next_overload = f->next_overload;
                        if (at) *at = nf;
                        else const_cast<Entry*>(e)->p = nf, forget_lookup(name);
                        overload_index_.erase(head);
                        return nf;
                    }
#if FTLC_CUDA
                    if (f->extern_c && user_extern_c_ && tu_main_lines_ && !tu_funcs_.contains(f)
                        && same_registers(f->ty, ty)) {
                        Func* nf = make();
                        join_symbol(nf);
                        nf->next_overload = f->next_overload;
                        if (at) *at = nf;
                        else const_cast<Entry*>(e)->p = nf, forget_lookup(name);
                        overload_index_.erase(head);
                        return nf;
                    }
#endif
                    fatal(loc, "functions that differ only in their return type cannot be overloaded ('{}' and '{}')",
                          Types::display(f->ty->base), Types::display(ty->base));
                }
                if (!cxx() && !in_runtime() && !f->runtime && !f->c_runtime && (!tu_main_lines_ || tu_funcs_.contains(f))
                    && !c_compatible(f->ty->base, ty->base, 0)) [[unlikely]]
                    fatal(loc, "conflicting types for '{}' (it returns '{}', declared before with '{}')",
                          interner().name(name), Types::display(ty->base), Types::display(f->ty->base));
                set_defaults(f, params);
                if (!force_global_) f->hidden_in = nullptr;
                if (tu_main_lines_ && !in_runtime()) {
                    tu_funcs_.insert(f);
                    if (!in_tu_main(loc)) tu_hdr_redeclared_.insert(f);
                    note_fn_view(f, name, loc);
                }
                return f;
            }
        chain = &head->next_overload;
        if (!index && cxx() && e->ns == cur_ns_ && depth() == 0 && !force_global_ && !in_runtime() && !head->runtime)
            for (Func* g = head; g && !used_chain; g = g->next_overload) used_chain = g->ns != cur_ns_;
    } else if (e && e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class
               && !(cxx() && static_cast<TemplateDef*>(e->p)->runtime && !in_runtime() && !using_std_ && !in_user_std_
                    && !static_cast<TemplateDef*>(e->p)->plain && !interner().name(name).starts_with("operator"))) {
        TemplateDef* td = static_cast<TemplateDef*>(e->p);
        for (Func* f = indexed(td->plain) ? nullptr : td->plain; f; f = f->next_overload)
            if (same_signature(f->ty, ty) && !cv_differs(f)) {
#if FTLC_CUDA
                if (decl_internal_ && f->runtime && !in_runtime()) return declared_anew();
#endif
                set_defaults(f, params);
#if FTLC_CUDA
                if (!force_global_) f->hidden_in = nullptr;
#endif
                if (tu_main_lines_) note_fn_view(f, name, loc);
                return f;
            }
        chain = &td->plain;
        lib_set = cxx() && td->runtime && !in_runtime() && !cur_ns_ && !in_user_std_;
    }
    Func* f = !decl_internal_ && !unit_hidden_funcs_.empty() ? unhide_func(name, ty, pcv) : nullptr;
    if (f && block_fn_decl_) {
        unit_hidden_funcs_[name].push_back(f);
        return set_defaults(f, params), f;
    }
    if (f) set_defaults(f, params), tu_funcs_.insert(f), note_fn_view(f, name, loc);
    else if (f = make(); block_fn_decl_ && cxx() && !in_runtime() && !f->extern_c && !lib_set) {
        unit_hidden_funcs_[name].push_back(f);
        return f;
    }
    if (tu_main_lines_ && cxx() && depth() == 0 && !cur_class_ && !in_runtime() && !collecting_ && !force_global_
        && in_tu_main(loc) && !in_group_header(loc))
        tu_main_funcs_.push_back({name, f});
    f->hides_rt = lib_set;
#if FTLC_CUDA
#else
    if (!lx_.asm_labels.empty() || f->extern_c || (unit_langs_ && f->c_linkage == 1)) [[unlikely]] {
        u32 label = asm_label(name, loc);
        if (u32 sym = label ? label : depth() == 0 && !decl_internal_ && (f->extern_c || !cxx()) ? name : 0) {
            auto [it, fresh] = asm_symbol_funcs_.try_emplace(sym, f);
            if (Func* o = it->second; !fresh && f->extern_c && o->extern_c && o->name == f->name && !same_signature(o->ty, f->ty)
                && (!tu_main_lines_ || tu_funcs_.contains(o))) {
                diag_note_at(o->loc, "previous declaration of '{}'", String(interner().name(name)));
                fatal(loc, "conflicting types for '{}' ('{}', declared before as '{}')", String(interner().name(name)),
                      Types::display(f->ty), Types::display(o->ty));
            }
#endif
#if FTLC_CUDA
    join_symbol(f);
#else
            if (!fresh
                && (!alias_retyped(f->ty, it->second->ty)
                    || (unit_langs_ && (f->c_linkage == 1 ? it->second->extern_c : f->extern_c && it->second->c_linkage == 1)
                        && same_register_classes(f->ty, it->second->ty))))
                asm_same_func_.push_back({f, it->second}), cand_filters_ = true;
        }
    }
#endif
    if (chain) {
        if (used_chain && static_cast<Func*>(e->p)->ns != cur_ns_)
            f->next_overload = static_cast<Func*>(e->p), const_cast<Entry*>(e)->p = f, forget_lookup(name);
        else if (used_chain) {
            while ((*chain)->ns == cur_ns_) chain = &(*chain)->next_overload;
            f->next_overload = *chain, *chain = f;
        } else if (index && f->ns == index->ns && f->ty == ty) {
            index->tail->next_overload = f, index->tail = f;
            index->add(f, digest);
        } else {
            Func* head = e->kind == EntryKind::Func ? static_cast<Func*>(e->p) : static_cast<TemplateDef*>(e->p)->plain;
            if (index) overload_index_.erase(head);
#if FTLC_CUDA
            bool used = used_decl_funcs_.contains(head), any = !used_decl_funcs_.empty();
#else
            bool used = used_decl_funcs_.contains(static_cast<Func*>(e->p)), any = !used_decl_funcs_.empty();
#endif
            usize n = 0;
            for (; *chain; ++n) used |= any && used_decl_funcs_.contains(*chain), chain = &(*chain)->next_overload;
            if (n >= 32 && !(n & (n - 1)) && !used && cxx()) index_overloads(head, f);
#if FTLC_CUDA
            if (!used) *chain = f;
            else f->next_overload = head;
            if (used && e->kind == EntryKind::Template) static_cast<TemplateDef*>(e->p)->plain = f;
            else if (used) const_cast<Entry*>(e)->p = f, forget_lookup(name);
#else
            if (used) f->next_overload = static_cast<Func*>(e->p), const_cast<Entry*>(e)->p = f, forget_lookup(name);
            else *chain = f;
#endif
        }
        if (cxx() && depth() == 0 && !in_runtime() && pos_ >= first_pass_end_)
            f->seq = ++decl_seq_;
        if (view_on_) [[unlikely]]
            note_decl(name, EntryKind::Func, f, loc);
        return f;
    }
    u32 seq = decl_seq_;
    declare(name, EntryKind::Func, f, 0, loc);
    if (decl_seq_ != seq) f->seq = decl_seq_;
    if (f->runtime) runtime_[interner().name(name)] = f;
    return f;
}

bool Parser::wrapper_callable(Type* callee, Type* sig, Type* mfp) {
    bool member = mfp;
    if (!callee || !sig || callee->kind != TypeKind::Func || sig->kind != TypeKind::Func) return true;
    if (is_dependent(callee) || is_dependent(sig)) return true;
    if (sig->nx && !callee->nx) return false;
    if (callee->variadic ? callee->params.size() > sig->params.size() : callee->params.size() != sig->params.size())
        return false;
    if (Type* o = member ? unref(sig->params[0]) : nullptr) {
        if (!o->is_class() && o->kind != TypeKind::Ptr) return false;
        Type* self = Types::unqual(callee->params[0]->base);
        Type* obj = o->kind == TypeKind::Ptr ? o->base : o;
        if (self->is_class() && obj->is_class()) {
            if (Type* u = Types::unqual(obj); u->sd == self->sd || is_base_of(self, u, nullptr)) {
                Type* s0 = sig->params[0];
                u8 cv = s0->kind == TypeKind::Ref && !s0->copy_in ? s0->pcv : o->kind == TypeKind::Ptr ? o->pcv : 0;
                if ((cv & Type::cv_const) && !(mfp->pcv & Type::cv_const))
                    return false;
            } else if (o->kind == TypeKind::Ptr || !declares_operator(u, "operator*")) {
                return false;
            }
        }
    }
    for (usize i = member; i < callee->params.size(); ++i)
        if (Type* sp = sig->params[i]; !converts(declval_of(sp->copy_in ? sp->base : sp), callee->params[i])) return false;
    return sig->base->kind == TypeKind::Void || callee->base->kind == TypeKind::Void
        ? sig->base->kind == TypeKind::Void
        : converts(declval_of(callee->base), sig->base);
}

bool Parser::qual_converts(Type* from, Type* to) {
    bool above_const = true, first = true;
    for (;;) {
        bool was_const = above_const;
        bool member = from->mem_of && to->mem_of && from->kind != TypeKind::Ptr && from->kind == to->kind
            && from->mem_of->sd == to->mem_of->sd;
        if (!member && (from->kind != TypeKind::Ptr || to->kind != TypeKind::Ptr || from->nullp || to->nullp
                        || from->mem_of || to->mem_of))
            return same_type(from, to);
        u8 fcv = member ? from->base->cv : Types::pointee_cv(from), tcv = member ? to->base->cv : Types::pointee_cv(to);
        if (fcv & ~tcv) return false;
        if (fcv != tcv && !above_const) return false;
        above_const = above_const && (tcv & Type::cv_const);
        from = from->base, to = to->base;
        if (from->kind == TypeKind::Array && to->kind == TypeKind::Array) {
            if (to->count == Type::unknown_count && from->count != to->count) {
                if (!was_const) return false;
                from = from->base, to = to->base;
            }
            while (from->kind == TypeKind::Array && to->kind == TypeKind::Array && from->count == to->count)
                from = from->base, to = to->base;
            if ((from->cv & ~to->cv) || (from->cv != to->cv && !was_const)) return false;
            above_const = was_const && (to->cv & Type::cv_const);
            from = Types::unqual(from), to = Types::unqual(to);
            if (from->kind == TypeKind::Ptr && to->kind == TypeKind::Ptr) {
                first = false;
                continue;
            }
            return same_type(from, to);
        }
        if (member) {
            from = Types::unqual(from), to = Types::unqual(to);
            first = false;
            continue;
        }
        if ((from->kind != TypeKind::Ptr || to->kind != TypeKind::Ptr)
            && !(from->mem_of && to->mem_of && from->kind == to->kind))
            return first ? same_or_drops_nx(from, to) : same_type(from, to);
        first = false;
    }
}

bool Parser::binds_rvalue_to_nonconst_ref(Func* f, Type* p, Expr* a, bool exact) {
    return p->kind == TypeKind::Ref && !p->rref && !p->copy_in && !(p->pcv & Type::cv_const)
        && !((p->base->cv | p->base->elem()->cv) & Type::cv_const) && cxx() && f->loc.line
        && ((a->kind == ExprKind::Member && a->bit_width)
            || (is_rvalue(a)
                && p->base->kind != TypeKind::Func && plain_rvalue(a, f)
                && !(a->ty->is_class()
                     && (!p->base->is_class()
                         || (a->ty->sd != p->base->sd && !is_base_of(p->base, a->ty, nullptr) && has_conversion_to(a, p->base))))
                && (((!f->inst_of || exact) && !(f->cls && generic_lambdas_.contains(f->cls->sd)))
                    || (p->base->is_ptr() && p->base->base->kind == TypeKind::Func && !p->pcv && !p->base->cv
                        && a->ty->is_ptr()))));
}

bool Parser::plain_inst_param(const Func* f, usize i, usize first) {
    const TemplateDef* td = f->inst_of;
    usize obj = f->cls && has_this(f);
    if (!td || td->runtime || !td->pattern || td->pattern->kind != TypeKind::Func
        || td->pattern->params.size() + first + obj != f->ty->params.size() || i < obj)
        return false;
    Type* q = td->pattern->params[i - obj];
    if (!is_dependent(q)) return true;
    if (f->cls && !obj) return false;
    if (!obj && q->kind == TypeKind::Ref && !q->rref && ((q->pcv | q->base->cv) & Type::cv_const)) return true;
    if (q->kind == TypeKind::Ref && !q->rref && !q->pcv) q = q->base;
    return (!obj && q->kind == TypeKind::TParam && !q->cv && !q->pack) || (q->kind == TypeKind::Dep && !q->tmpl && !q->cv);
}

bool Parser::plain_rvalue(Expr* a, const Func* f) {
    if (f && !f->runtime && a->kind == ExprKind::Var && a->var->prvalue) return true;
    if (a->xvalue && a->kind != ExprKind::Comma && a->kind != ExprKind::FuncRef) return true;
    if (a->kind == ExprKind::FuncRef || a->kind == ExprKind::InitList || !is_rvalue(a)
        || comma_last(a)->kind == ExprKind::Assign || comma_last(a)->kind == ExprKind::PreInc
        || (a->kind != ExprKind::Comma && designates_lvalue(a))
        || lvalue_behind_comma(a))
        return false;
    return true;
}

usize Parser::rvalue_for_lvalue_ref(Func* f, const Vec<Expr*>& args, usize skip) {
    u32 m = f->drop_mask & ~(1u << 31);
    if (!m) return 0;
    if (has_this(f)) m &= ~1u;
    for (; m; m &= m - 1) {
        usize i = usize(__builtin_ctz(m));
        if (i + skip >= args.size()) break;
        if (!is_rvalue(args[i + skip]) && !args[i + skip]->bit_width) continue;
        usize first = sret_count(f);
        if (first + i < f->ty->params.size()
            && binds_rvalue_to_nonconst_ref(f, f->ty->params[first + i], args[i + skip], plain_inst_param(f, i, first)))
            return i + 1;
    }
    return 0;
}

bool Parser::points_to_const(const Expr* p) const {
    if (p->kind == ExprKind::Var && p->var->ty->kind == TypeKind::Ref)
        return ((p->var->ty->pcv | p->var->ty->base->cv) & Type::cv_const) || (p->var->cv & Var::obj_const);
    if (p->ty->kind == TypeKind::Ptr) return !p->ty->mem_of && !p->ty->nullp && (Types::pointee_cv(p->ty) & Type::cv_const);
    if (p->kind == ExprKind::Member && p->ty->kind == TypeKind::Ref)
        return (p->ty->pcv | (p->ty->base ? p->ty->base->cv : 0)) & Type::cv_const;
    switch (p->kind) {
        case ExprKind::Var: return p->var->ty->kind == TypeKind::Array && (p->var->cv & Var::obj_const);
        case ExprKind::Call: {
            if (!p->fn || !(p->fn->ret_cv & ~Var::obj_vol)) return false;
            const Type* r = p->fn->ty->base;
            if (r && r->kind == TypeKind::Ref && r->base && r->base->is_ptr()) return (r->pcv & Type::cv_const) != 0;
            return true;
        }
        case ExprKind::Comma: return points_to_const(p->b);
        default: return false;
    }
}

bool Parser::obj_const(const Expr* e) const {
    if (!cxx() || !e) return false;
    if (Types::obj_cv(e->ty) & Type::cv_const) return true;
    switch (e->kind) {
        case ExprKind::Str: return true;
        case ExprKind::Int:
            return e->var
                && ((e->var->ty->kind != TypeKind::Ref && e->var->is_const) || (e->var->cv & Var::obj_const));
        case ExprKind::Var: return e->var->is_const && (e->var->const_agg || e->var->global);
        case ExprKind::Cond: return obj_const(e->b) || obj_const(e->c);
        case ExprKind::Comma: return obj_const(e->b);
        case ExprKind::Deref: return e->a->kind == ExprKind::Call && points_to_const(e->a);
        default: return false;
    }
}

int Parser::guide_added_const(const TemplateDef* g, const Vec<Expr*>& args) const {
    const Type* pat = g->pattern;
    if (!pat || pat->kind != TypeKind::Func) return 0;
    int n = 0;
    for (usize j = 0; j < args.size() && j < pat->params.size(); ++j) {
        const Type* p = pat->params[j];
        if (args[j]->kind == ExprKind::InitList || p->copy_in) continue;
        if (p->kind == TypeKind::Ref && !p->rref && !(p->pcv & Type::cv_const) && !lvalue_like(args[j])
            && args[j]->kind != ExprKind::FuncRef && args[j]->kind != ExprKind::Str
            && !(args[j]->kind == ExprKind::Int && args[j]->var))
            return -1;
        if (!(p->pcv & Type::cv_const)) continue;
        if (p->kind == TypeKind::Ref && !p->rref) n += !obj_const(args[j]);
        else if (p->kind == TypeKind::Ptr) n += args[j]->ty->kind == TypeKind::Ptr && !points_to_const(args[j]);
    }
    return n;
}

bool Parser::simple_elem_mismatch(Expr* x, Type* t) {
    if (x->kind == ExprKind::InitList && x->args().size() == 1 && x->args()[0]->kind == ExprKind::Desig) return t->is_scalar();
    if (x->kind == ExprKind::InitList)
        return x->args().size() > 1 && (t->is_scalar() || (t->is_string() && !conv_seq(nullptr, t, x, false).viable()));
    if (x->kind == ExprKind::Desig) return false;
    if (t->is_vector())
        return x->ty->is_vector() ? !same_type(x->ty, t) : !x->ty->is_class();
    if (t->is_ptr() && (x->ty->is_ptr() || x->ty->kind == TypeKind::Array))
        return !converts(x, t);
    if (t->is_ptr() && x->ty->is_arith() && !x->ty->nullp) return !null_ptr_const(x);
    if (x->ty->is_class() || x->ty->is_string())
        return (t->is_ptr() || t->is_arith() || (t->is_class() && x->ty->is_class()))
            && !conv_seq(nullptr, t, x, false).viable();
    if (t->is_class() && x->ty->is_scalar())
        return !conv_seq(nullptr, t, x, false).viable();
    if (!t->is_arith() && !t->is_string()) return false;
    return !converts(x, t);
}

bool Parser::list_fits_aggregate(Expr* a, Type* b) {
    const StructDef* sd = b->sd;
    if (sd->is_union && a->args().size() > 1 && !sd->fields.empty() && a->args()[0]->kind != ExprKind::Desig
        && !sd->fields[0].anon_of && sd->fields[0].ty->is_scalar())
        return false;
    if (!sd->bases.empty() || sd->is_union) return true;
    for (usize i = 0; i < a->args().size() && i < sd->fields.size(); ++i) {
        const Field& f = sd->fields[i];
        Expr* x = a->args()[i];
        if (f.anon_of || f.bit_width || f.ty->is_class()) break;
        if (f.ty->is_scalar() && x->kind == ExprKind::InitList && x->args().size() > 1) return false;
        if (f.ty->kind != TypeKind::Array) continue;
#if FTLC_CUDA
        if (x->kind == ExprKind::InitList && f.ty->base->is_scalar())
            for (Expr* y : x->args())
                if (y->kind == ExprKind::InitList && y->args().size() > 1) return false;
#endif
        if (!x->ty || x->ty->kind != TypeKind::Array) break;
        Type* fe = Types::unqual(f.ty->base);
        if (!fe->is_integer() || fe->size > 4) break;
        if (Types::unqual(x->ty->base)->size != fe->size) return false;
    }
    for (usize i = 0; i < sd->fields.size(); ++i) {
        const Field& f = sd->fields[i];
        if (f.anon_of || f.bit_width || f.ty->kind == TypeKind::Array) return true;
        if (i < a->args().size() && !f.ty->is_class() && a->args()[i]->kind != ExprKind::Desig
            && simple_elem_mismatch(a->args()[i], f.ty))
            return false;
        if (!f.ty->is_class() || i >= a->args().size()) continue;
        Expr* x = a->args()[i];
        if (x->kind == ExprKind::Desig) return true;
        if (x->kind != ExprKind::InitList && !(x->ty && x->ty->is_class() && same_type(x->ty, f.ty))
            && !has_user_ctor(f.ty))
            return true;
    }
    if (a->args().size() > sd->fields.size()) return false;
    for (usize i = 0; i < a->args().size(); ++i)
        if (simple_elem_mismatch(a->args()[i], sd->fields[i].ty)) return false;
    return true;
}

Func* Parser::member_template_for(const Vec<TemplateDef*>& tds, Vec<Expr*>& args, const Vec<TArg>& bound, Expr* obj,
                                  SrcLoc loc) {
    bool want_const = obj && (obj->ty->is_ptr() ? points_to_const(obj) : obj_const(obj));
    Func* pick = nullptr;
    int pick_viable = 0;
    Vec<Func*> viable;
    auto args_convert = [&](Func* f) {
        usize first = sret_count(f) + (has_this(f) && !f->xobj ? 1 : 0) + (f->xobj && obj ? 1 : 0);
        for (usize i = 0; i < args.size() && first + i < f->ty->params.size(); ++i)
            if (!converts(args[i], f->ty->params[first + i])) return false;
        return true;
    };
    for (usize i = tds.size(); i-- > 0;) {
        Vec<TArg> b = bound;
        if (tds[i]->xobj && obj) {
            Vec<Expr*> with_obj{obj};
            with_obj.insert(with_obj.end(), args.begin(), args.end());
            if (ruled_out(tds[i], with_obj) || !deduce(tds[i], with_obj, b)) continue;
        } else if (ruled_out(tds[i], args) || !deduce(tds[i], args, b)) {
            continue;
        }
        Func* f = instantiate_func(tds[i], b);
        if (!f) continue;
        if (f->ref_qual && obj && (obj->ty->is_ptr() ? f->ref_qual == 2 : ref_qual_viable({f}, obj, nullptr).empty()))
            continue;
        bool v = bound.empty() || args_convert(f);
        if (v) viable.push_back(f);
        int r = !v ? 0 : f->ty->variadic ? 1 : 2;
        if (!pick || r > pick_viable
            || (r == pick_viable && f->const_method == want_const && pick->const_method != want_const))
            pick = f, pick_viable = r;
    }
    if (viable.size() > 1 && !bound.empty()) {
        Vec<Expr*> full;
        if (obj) full.push_back(obj);
        full.insert(full.end(), args.begin(), args.end());
        Func* best = nullptr;
        if (softly([&] { return (best = pick_overload(viable, full, {}, "member function", tds[0]->name, obj != nullptr)) != nullptr; }))
            pick = best;
    }
    if (pick && !pick_viable && (sfinae_ || !in_runtime())) return nullptr;
    if (pick && loc.line && deleted_instance(pick))
        deleted_call(pick, loc, has_this(pick) ? "member function" : nullptr);
    return pick;
}

int Parser::ref_init_kind(Type* rt, Expr* init, bool to_const) {
    if (!cxx() || init->kind == ExprKind::InitList || init->kind == ExprKind::FuncRef) return 0;
    Type *b = Types::unqual(rt->base), *at = Types::unqual(init->ty);
    if (at == b || same_type(at, b) || in_runtime()) return 0;
    auto plain = [](const Type* t) {
        return ((t->is_class() && t->sd) || t->is_owning()
                || t->is_arith())
            && !is_dependent(const_cast<Type*>(t));
    };
    bool chars = b->is_string() && (at->kind == TypeKind::Ptr || at->kind == TypeKind::Array)
        && at->base->kind == TypeKind::Char;
    if (!plain(b) || !(plain(at) || chars)) return 0;
    if (b->is_arith() && at->is_arith()) {
        if (b->kind == at->kind && b->size == at->size && !b->is_enum && !at->is_enum
            && (b->kind != TypeKind::Char || b->alt == at->alt))
            return 0;
        return to_const || rt->rref ? 1 : -1;
    }
    if (at->is_class() && (is_base_of(b, at, nullptr) || (lib_base_type(at) && same_type(lib_base_type(at), b))))
        return 0;
    if (at->is_class()) {
        static const u32 conv = interner().intern("operator ");
        for (Type* c = at; c && c->is_class(); c = c->sd->bases.empty() ? nullptr : c->sd->bases[0].ty) {
            complete_lazy(c);
            if (!method_index(c->sd)->conversions.empty() || !member_templates_named(c->sd, conv).empty()) return 0;
        }
    }
    if (!converts(init, rt)) return -1;
    return at->is_class() ? 0 : to_const || rt->rref ? 1 : -1;
}

bool Parser::ref_binds_converted(Type* b, Expr* init) {
    if (!cxx() || !b->is_struct()) return false;
    Type* at = init->ty;
    if (at->is_class() && b->is_class() && at->sd == b->sd) return false;
    if (in_runtime()) {
        if (!at->is_class() || is_dependent(b) || is_dependent(at) || is_base_of(b, at, nullptr)) return false;
        instantiate_conversion(at, b);
        for (Func* m : method_index(at->sd)->conversions)
            if (Type* r = m->ty->base ? unref(m->ty->base) : nullptr;
                r && r->is_struct() && (r->sd == b->sd || (r->is_class() && is_base_of(b, r, nullptr))))
                return true;
        return false;
    }
    if (init->kind == ExprKind::InitList) return true;
    if (is_dependent(b) || is_dependent(at) || at->kind == TypeKind::Void) return false;
    if (b->is_class()) return !(at->is_class() && is_base_of(b, at, nullptr));
    return !same_type(at, b);
}

Expr* Parser::bind_reference(Type* rt, Expr* init, bool direct) {
    Type* b = rt->base;
    if (b->kind == TypeKind::Func) return addr_of(bind_fn_ref(init, rt));
    if (Expr* p = ref_user_conversion(init, rt, false)) return p;
    if (Expr* x = init->kind == ExprKind::InitList && init->args().size() == 1 ? init->args()[0] : nullptr;
        x && x->kind != ExprKind::InitList && b->is_class() && x->ty->is_class() && x->ty->sd != b->sd)
        if (Expr* c = ref_conversion(x, b, rt)) return upcast(addr_of(c), b, true);
    if (Expr* x = init->kind == ExprKind::InitList && init->args().size() == 1 && !init->lv_comma ? init->args()[0] : nullptr;
        x && x->kind != ExprKind::InitList && b->is_class() && x->ty->is_class()
        && (x->ty->sd == b->sd || is_base_of(b, x->ty, nullptr)))
        return bind_reference(rt, x, direct);
    if (!ref_binds_converted(b, init)) {
        Expr* p = ref_bind_addr(init->is_lvalue() || init->kind == ExprKind::Comma || designates_lvalue(init) ? init : materialize(init), rt);
        return b->is_class() ? upcast(p, b, true) : p;
    }
    if (b->is_class() && init->ty->is_class()) {
        if (Expr* p = class_ref_conversion(init, rt, false, direct)) return p;
    } else if (init->ty->is_class()) {
        bool lib_derived = lib_base_of(b, init->ty);
        if (Expr* c = lib_derived ? nullptr : ref_conversion(init, b, rt)) return addr_of(c);
        if (b->is_owning() && !lib_derived && !rt->rref && !in_runtime()
            && ((rt->pcv | b->cv) & (Type::cv_const | Type::cv_volatile)) != Type::cv_const) {
            if (sfinae_fails()) return init;
            fatal(init->loc, "cannot bind non-const lvalue reference of type '{}' to an rvalue of type '{}'",
                  Types::display(rt), Types::display(init->ty));
        }
    }
    return convert_arg(init, rt);
}

Expr* Parser::class_ref_conversion(Expr* e, Type* rt, bool derived_only, bool direct) {
    Type* b = rt->base;
    if (Expr* c = ref_conversion(e, b, rt, direct)) return upcast(addr_of(c), b, true);
    if (!cxx() || in_runtime() || e->kind == ExprKind::InitList || !has_conversion_to(e, b)) return nullptr;
    Func* m = unambiguous_conversion(e, b, false);
    bool lvalue = m && m->ty->base->kind == TypeKind::Ref && !m->ty->base->rref;
    if (!rt->rref && ((rt->pcv | b->cv) & (Type::cv_const | Type::cv_volatile)) != Type::cv_const) {
        if (sfinae_fails()) return e;
        if (lvalue)
            fatal(e->loc, "binding reference of type '{}' to '{}' discards qualifiers", Types::display(rt),
                  Types::display(Types::qual(m->ty->base->base, m->ty->base->pcv)));
        fatal(e->loc, "cannot bind non-const lvalue reference of type '{}' to an rvalue of type '{}'",
              Types::display(rt), Types::display(e->ty));
    }
    if (rt->rref && lvalue) {
        if (sfinae_fails()) return e;
        fatal(e->loc, "cannot bind rvalue reference of type '{}' to an lvalue of type '{}'", Types::display(rt),
              Types::display(m->ty->base->base));
    }
    if (!m || (derived_only && (m->ty->base->kind == TypeKind::Ref || unref(m->ty->base)->sd == b->sd))) return nullptr;
    if (const MethodIndex* bits = conversion_bits(b->sd);
        m->ty->base->kind != TypeKind::Ref && m->ty->base->sd == b->sd && !(bits && bits->closed))
        return nullptr;
    check_func_access(e->ty, m, e->loc);
    Expr* c = conversion_call(m, e, e->loc);
    Expr* p = c->is_lvalue() || c->ty->kind == TypeKind::Ref ? addr_of(c) : addr_of(materialize(c));
    return unref(c->ty)->sd != b->sd ? upcast(p, b, true) : p;
}

void Parser::check_ref_init(Type* rt, Expr* init, bool to_const, SrcLoc loc) {
    if (cxx() && init->kind == ExprKind::InitList && init->args().size() == 1 && !init->lv_comma
        && rt->base->is_scalar())
        init = init->args()[0];
    if (ref_init_kind(rt, init, to_const) >= 0) return;
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, init->ty}, {DiagEntity::Type, rt}});
    fatal(
        init->loc.line ? init->loc : loc, "invalid initialization of reference of type '{}' from expression of type '{}'",
        Types::display(rt), Types::display(Types::unqual(init->ty)));
}

usize Parser::const_dropped(Func* f, const Vec<Expr*>& args, usize skip) {
    constexpr u32 computed = 1u << 31, exact_cls = 1u << 30;
    if (f->drop_mask == computed || !cxx()) return 0;
    bool user = !f->runtime && f->loc.line;
    usize first = sret_count(f);
    const auto& ps = f->ty->params;
    bool obj = has_this(f);
    if (!f->drop_mask) {
        if (f->cls && f->method == S_dtor) {
            f->drop_mask = computed;
            return 0;
        }
        u32 m = computed;
        if ((user || f->runtime) && obj && !(f->const_method && f->vol_method) && !f->is_ctor && !f->xobj && f->cls
            && (!f->cls->sd->is_closure
                || (f->mutable_lambda && !(is_captureless(f->cls) && !generic_lambdas_.contains(f->cls->sd))))
            && f != f->cls->sd->dtor
            && f != f->cls->sd->full_dtor)
            m |= 1;
        if (f->runtime && (m & 1) && f->cls->sd && class_declares(f->cls, interner().intern("__ftl_const_exact")))
            m |= exact_cls;
        for (usize i = obj ? 1 : 0; first + i < ps.size() && i < 30; ++i) {
            Type* p = ps[first + i];
            if (p->kind == TypeKind::Ref && !p->copy_in && !(p->pcv & Type::cv_const)
                && !((p->base->cv | p->base->elem()->cv) & Type::cv_const)
                && (user || p->rref || f->runtime))
                m |= 1u << i;
        }
        f->drop_mask = m;
    }
    usize found = 0, obj_found = 0;
    bool rref = false;
    for (u32 m = f->drop_mask & ~(computed | exact_cls); m && !found; m &= m - 1) {
        usize i = usize(__builtin_ctz(m));
        if (i + skip >= args.size() || first + i >= ps.size()) break;
        const Expr* x = args[i + skip];
        if (i == 0 && obj) {
            bool ptr = x->ty->is_ptr();
            if (ptr && !x->ty->base->is_class()) continue;
            if ((!f->const_method && (ptr ? points_to_const(x) : obj_const(x)))
                || (!f->vol_method && (user || (f->drop_mask & exact_cls)) && (ptr ? points_to_vol(x) : obj_vol(x))))
                obj_found = 1;
            continue;
        }
        Type* p = ps[first + i];
        if (p->rref) x = comma_last(x);
        if (p->kind != TypeKind::Ref || !obj_const(x)
            || (p->rref ? !x->xvalue && !(x->ty->is_struct() && (x->ty->cv & Type::cv_const))
                        : x->xvalue || !(lvalue_like(x) || (x->kind == ExprKind::Int && x->var))))
            continue;
        if ((f->inst_of && !plain_inst_param(f, i, first)) || (f->cls && generic_lambdas_.contains(f->cls->sd))) continue;
        if ((p->base->kind == TypeKind::Array && (p->base->base->cv & Type::cv_const))) continue;
        if (same_type(x->ty, p->base) || is_base_of(p->base, x->ty, nullptr)) found = i + 1, rref = p->rref;
    }
    return !found || !rref ? (obj_found ? obj_found : found) : found;
}

static ConvSeq as_temp(ConvSeq c) {
    c.arg_rvalue = true;
    return c;
}

static bool is_promotion(const Type* a, const Type* t) {
    if (t->is_enum || (t->chr && !(a->is_enum && a->chr == t->chr))) return false;
    if (t->kind == TypeKind::Double && !t->alt) return a->kind == TypeKind::Float && !a->alt;
    if (!a->is_integer() || !t->is_integer()) return false;
    if (t->kind == TypeKind::Int && !t->alt && a->size < 4) return true;
    if (a->is_enum && a->size <= 4 && (t->kind == TypeKind::Int || t->kind == TypeKind::UInt) && !t->alt)
        return a->size < 4 ? t->kind == TypeKind::Int : a->kind == t->kind;
    if (a->is_enum && a->kind == t->kind && a->alt == t->alt && a->chr == t->chr) return true;
    return a->chr && a->size == 4 && t->kind == a->kind;
}

u8 Parser::arg_obj_cv(const Expr* a) const {
    if (a->kind == ExprKind::Cond && cxx() && a->b && a->c && a->ty->is_scalar()) {
        u8 x = arg_obj_cv(a->b), y = arg_obj_cv(a->c);
        if (!(x & ~y) || !(y & ~x)) return u8(x | y);
    }
    return u8((obj_const(a) ? Type::cv_const : 0) | (Types::obj_cv(a->ty) & Type::cv_volatile));
}

bool Parser::object_cv_dropped(const Func* f, const Expr* a) const {
    if (f->is_ctor || f->method == S_dtor) return false;
    const Type* at = unref(a->ty);
    u8 cv = !at->is_ptr() ? arg_obj_cv(a) : !at->mem_of && !at->nullp ? Types::pointee_cv(at) : 0;
    return (!f->const_method && !(f->cls->sd->is_closure && !f->mutable_lambda) && (cv & Type::cv_const))
        || (!f->vol_method && !f->runtime && (cv & Type::cv_volatile));
}

bool Parser::list_converts(Type* b, Expr* a) {
    complete_lazy(b);
    if (!b->sd->complete) return false;
    bool desig = false;
    const Field* last = nullptr;
    for (Expr* x : a->args())
        if (u32 off = 0; x->kind == ExprKind::Desig && is_field_desig(x)) {
            desig = true;
            const Field* fd = find_field_nv(b, u32(x->ival), &off);
            if (!fd && !desig_miss_.e) desig_miss_ = {x, b};
            if (!fd || (last && fd <= last)) return false;
            if (fd >= b->sd->fields.data() && fd < b->sd->fields.data() + b->sd->fields.size()) last = fd;
            else if (any_of(b->sd->bases, [&](const BaseSpec& s) { return find_field_nv(s.ty, u32(x->ival), &off) == fd; })) return false;
        }
    Vec<Func*> cs;
    collect_methods(b, b->sd->name, cs);
    bool user_ctor = deleted_ctor_classes_.contains(b->sd), dflt = user_ctor && deleted_default_ctors_.contains(b->sd);
    bool il_ctor = false;
    for (Func* c : cs) {
        if (!c->is_ctor) continue;
        user_ctor = true;
        usize first = sret_count(c) + 1, np = c->ty->params.size() > first ? c->ty->params.size() - first : 0;
        bool copy_move = np == 1 && c->ty->params[first]->kind == TypeKind::Ref && c->ty->params[first]->base->is_class()
            && c->ty->params[first]->base->sd == b->sd;
        if (desig && !c->defaulted && !copy_move) return false;
        bool all_defaulted = true;
        for (usize i = 0; i < np; ++i) all_defaulted &= i < c->defaults.size() && c->defaults[i];
        dflt |= all_defaulted && !c->is_explicit;
        bool rest = np >= 1;
        for (usize i = 1; i < np; ++i) rest &= i < c->defaults.size() && c->defaults[i];
        il_ctor |= rest && !c->is_explicit && is_init_list(unref(c->ty->params[first]));
    }
    for (TemplateDef* m : b->sd->member_templates)
        if (m->is_ctor) {
            if (desig) return false;
            user_ctor = true;
            dflt |= !m->always_explicit && m->sig_required == 0;
        }
#if !FTLC_CUDA
    if (!user_ctor) return list_fits_aggregate(a, b);
    if (a->args().empty()) return dflt || il_ctor;
#endif
#if FTLC_CUDA
    if (!user_ctor || (!a->args().empty() && aggregate_class(b->sd))) return list_fits_aggregate(a, b);
    if (a->args().empty()) {
        Type* ib = b->sd->inherit_ctors;
        return dflt || il_ctor || (ib && ib->is_struct() && ib->sd != b->sd && list_converts(ib, a));
    }
#endif
    InitKind k = b->sd->user_class || lib_tmpl(b, "pair") ? InitKind::List : InitKind::CopyList;
    bool sv = exchange(ics_list_probe_, true);
    bool ok = probe_list(a, [&] {
        Var* t = new_temp(Types::unqual(b), a->loc);
        return list_init(Types::unqual(b), var_ref(t, a->loc), a, a->loc, k) != nullptr;
    });
    ics_list_probe_ = sv;
    return ok;
}

Expr* Parser::list_ref_elem(Type* p, Expr* a) {
    if (!cxx() || p->kind != TypeKind::Ref || p->copy_in || a->kind != ExprKind::InitList || a->args().size() != 1)
        return nullptr;
    Expr* x = a->args()[0];
    if (!x->ty || x->kind == ExprKind::InitList || x->kind == ExprKind::Desig) return nullptr;
    Type *ux = Types::unqual(unref(x->ty)), *ut = Types::unqual(p->base);
    bool related = same_type(ux, ut) || (ux->is_class() && ut->is_class() && is_base_of(ut, ux, nullptr));
    if (!related && ux->kind == TypeKind::Func && ux->nx && !ut->nx) {
        Type nt = *ux;
        nt.nx = false, related = same_type(&nt, ut);
    }
    return related ? x : nullptr;
}

ConvSeq Parser::conv_seq(Func* f, Type* p, Expr* a, bool is_this, bool std_only, bool strict) {
    if (!is_this && a->ty->kind == p->kind && p->is_scalar() && !p->mem_of && !p->nullp && !a->ty->mem_of
        && Types::unqual(a->ty) == p && a->kind != ExprKind::InitList && a->kind != ExprKind::FuncRef && a->kind != ExprKind::Desig
        && (p->is_arith() ? !p->is_enum || ordering_kind(p) < 0 : a->kind != ExprKind::Str && !string_literal_type(a))
        && !verify_memos()) {
        ConvSeq same;
        same.kind = ConvSeq::Standard;
        return same;
    }
    return conv_seq_full(f, p, a, is_this, std_only, strict);
}

[[gnu::noinline]] ConvSeq Parser::conv_seq_full(Func* f, Type* p, Expr* a, bool is_this, bool std_only, bool strict) {
    static constexpr ConvSeq bad{};
    bool lone = f && !strict;
    strict = strict && f;
    ConvSeq s;
    s.kind = ConvSeq::Standard;
    if (decltype_depth_ && !std_only && a->ty->is_struct() && a->ty->sd->lazy && unref(p)->sd != a->ty->sd)
        complete_grown(a->ty);
    u8 obj_cv = 0;
    Type* uat = unref(a->ty);
    if (is_this) {
        bool derived = !(a->ty->is_struct() && a->ty->sd == p->base->sd);
        if (derived && !is_base_of(p->base, a->ty, nullptr)) return bad;
        bool rv = !uat->is_ptr() && is_rvalue(a);
        s.ref = true, s.implicit_obj = !f->ref_qual, s.rref = f->ref_qual == 2, s.arg_rvalue = rv;
        s.ref_cv = u8((f->const_method ? Type::cv_const : 0) | (f->vol_method ? Type::cv_volatile : 0));
        if (strict && object_cv_dropped(f, a)) return bad;
        if (strict && f->ref_qual == 2 && !rv) return bad;
        if (strict && f->ref_qual == 1 && !const_lref_obj(f) && rv) return bad;
        if (derived) s.rank = ConvSeq::Conversion, s.derived_to_base = true, s.from = uat, s.to = p->base;
        return s;
    }
    if (f && f->runtime && uat->is_class() && uat->sd->user_class && is_str_view(unref(p)) && !string_like_base(uat)
        && (f->inst_of ? f->inst_of->name : f->name) == interner().intern("operator<<"))
        return bad;
    bool verifying = exchange(verifying_unrelated_, false);
    if (!verifying && unrelated_classes(p, a, std_only)) {
        if (verify_memos()) [[unlikely]] {
            verifying_unrelated_ = true;
            if (conv_seq(f, p, a, is_this, std_only, strict).kind != ConvSeq::Bad)
                fatal(a->loc, "internal: unrelated_classes");
        }
        return bad;
    }
    bool byref = p->kind == TypeKind::Ref && !p->copy_in;
    Type* t = unref(p);
    Type *ua = Types::unqual(uat), *ut = Types::unqual(t);
    if (Expr* x = a->kind == ExprKind::InitList ? list_ref_elem(p, a) : nullptr)
        return conv_seq(f, p, x, is_this, std_only, strict);
    if (a->kind != ExprKind::InitList && a->kind != ExprKind::FuncRef && a->kind != ExprKind::Desig && !p->mem_of
        && !a->ty->mem_of && Types::unqual(a->ty) == p
        && (p->is_arith() ? ordering_kind(p) < 0
                          : p->is_ptr() && !p->nullp && a->kind != ExprKind::Str && !string_literal_type(a)))
    {
        static thread_local bool vfast = false;
        if (!vfast) {
            ConvSeq r = s;
            if (verify_memos()) [[unlikely]] {
                vfast = true;
                ConvSeq full = conv_seq(f, p, a, is_this, std_only, strict);
                vfast = false;
                auto key = [](const ConvSeq& c) { return std::tuple(c.kind, c.rank, c.second, c.qual, c.ref, c.rref, c.arg_rvalue, c.implicit_obj, c.func_lvalue, c.ref_cv, c.qual_cv, c.to_init_list, c.arr_unknown, c.ptr_to_bool, c.enum_to_underlying, c.to_void_ptr, bool(c.derived_to_base), bool(c.mem_ptr), bool(c.fp_conv), c.arr_n, c.arr_elem, c.from, c.to, c.user); };
                if (key(full) != key(r)) fatal(a->loc, "internal: identity fast path");
            }
            return r;
        }
    }
    Type* fn_from = nullptr;
    enum Step : u8 { Plain, Arith, Ordering, ToBool, Pointer, Object, ConvFn };
    auto seq = [&](ConvSeq::Kind k, ConvSeq::Rank r, u8 step = 0 ) -> ConvSeq {
        if (k == ConvSeq::Ellipsis && strict) return bad;
        if (byref || ua->kind == TypeKind::Array) obj_cv = arg_obj_cv(a);
        if (byref) {
            s.ref = true, s.rref = p->rref, s.func_lvalue = t->kind == TypeKind::Func;
            s.arg_rvalue = is_rvalue(a) && a->kind != ExprKind::Str;
            s.ref_cv = u8((p->pcv | t->cv) & (Type::cv_const | Type::cv_volatile));
            const Type* elem = t->elem();
            bool const_ref = (s.ref_cv & Type::cv_const)
                || (t->kind == TypeKind::Array && (elem->cv & Type::cv_const));
            if (!lone && !const_ref && !s.rref && !s.arg_rvalue && (obj_cv & Type::cv_const) && same_type(ua, ut)) {
                return bad;
            }
            if (const_ref) s.ref_cv |= Type::cv_const;
            if (!lone && s.rref && !const_ref && s.arg_rvalue && (t->is_struct() || comma_last(a)->xvalue) && obj_const(a)
                && same_type(ua, ut))
                return bad;
            if (t->kind == TypeKind::Array && uat->kind == TypeKind::Array && t->count < 0 && uat->count >= 0)
                s.qual = true, s.rank = ConvSeq::Exact;
            if (!lone && s.rref && !s.arg_rvalue && t->kind == TypeKind::Array && uat->kind == TypeKind::Array) return bad;
        }
        if (strict && byref && !s.rref && (s.ref_cv & (Type::cv_const | Type::cv_volatile)) != Type::cv_const && !s.func_lvalue
            && s.arg_rvalue
            && a->kind != ExprKind::InitList && (plain_rvalue(a, f) || a->xvalue)
            && !(uat->is_class() && (!t->is_class() || (uat->sd != t->sd && !is_base_of(t, uat, nullptr)))))
            return bad;
        if (k == ConvSeq::Ellipsis) {
            s.kind = ConvSeq::Ellipsis;
            return s;
        }
        if (a->kind == ExprKind::InitList) {
            if (cxx() && byref && !s.rref && !(s.ref_cv & Type::cv_const) && t->is_owning() && !(f && f->runtime)) return bad;
            if ((strict && t->is_owning()) || is_init_list(t))
                for (Expr* x : a->args())
                    if (x->kind == ExprKind::Desig) return bad;
            s.to_init_list = is_init_list(t);
            if (t->kind == TypeKind::Array) {
                s.arr_unknown = t->count < 0;
                s.arr_n = i32(t->count < 0 ? i64(a->args().size()) : t->count);
                s.arr_elem = Types::unqual(t->base);
                if (cxx() && !in_runtime()) {
                    if (byref && !s.rref && !(s.ref_cv & Type::cv_const) && !(f && f->runtime)) return bad;
                    if (s.arr_elem->is_arith())
                        for (Expr* x : a->args())
                            if (x->kind != ExprKind::InitList && x->kind != ExprKind::Desig && x->ty->is_arith()
                                && narrows(x, s.arr_elem))
                                return bad;
                }
            }
            if (s.to_init_list && k == ConvSeq::Standard && !t->sd->bindings.empty()) {
                Type* e = t->sd->bindings.at(0).second.ty;
                if (e && (e->is_arith() || e->is_ptr()))
                    for (Expr* x : a->args()) {
                        if (x->kind == ExprKind::InitList || x->kind == ExprKind::Desig
                            || !(x->ty->is_arith() || (e->is_ptr() && x->ty->is_ptr())))
                            continue;
                        if (ConvSeq xs = implicit_seq(x, e); xs.kind == ConvSeq::Standard) r = max(r, xs.rank);
                    }
                if (e && (e->is_class() || e->is_string()) && any_of(a->args(), [&](const Expr* x) {
                        Type* xt = Types::unqual(x->ty);
                        if (x->kind == ExprKind::InitList) return !is_init_list(e);
                        return x->kind != ExprKind::Desig && !same_type(xt, e)
                            && !(xt->is_class() && (xt->sd == e->sd || is_base_of(e, xt, nullptr)));
                    }))
                    k = ConvSeq::User;
            }
            if (k == ConvSeq::User) s.kind = ConvSeq::User, s.to = Types::unqual(t), s.arg_rvalue = true;
            else s.rank = r;
            return s;
        }
        if (k == ConvSeq::User) {
            s.kind = ConvSeq::User, s.rank = s.second = r, s.to = ut, s.arg_rvalue = true;
            bool to_other_class = ut->is_class() && ut->sd != ua->sd && !is_base_of(ut, ua, nullptr);
            if (((ut->is_ptr() && ut->base->kind == TypeKind::Func) || ut->kind == TypeKind::Bool) && is_captureless(ua)
                && !generic_lambdas_.contains(ua->sd)) {
                Vec<Func*> ops;
                collect_methods(ua, S_operator_call, ops);
                s.to = ua;
                s.second = ut->kind == TypeKind::Bool || (ops.size() == 1 && ops[0]->ty->nx && !ut->base->nx) ? ConvSeq::Conversion
                                                                                                             : ConvSeq::Exact;
                return s;
            }
            if (std_only) return s;
            if (ua->is_class() && ua->sd && ((ut->is_scalar() && !ut->is_enum) || to_other_class || step == ConvFn)) {
                Type* to = byref ? t : ut;
                bool amb;
                bool lvalue = false;
                s.user = best_conversion(a, to->is_class() ? to : byref ? p : ut, false, &amb, step == ConvFn,
                                         strict && byref && s.rref ? &lvalue : nullptr);
                if (lvalue || (step == ConvFn && !s.user && !amb)) return bad;
                if (strict && byref && !s.rref && s.user && !to->is_class()
                    && (s.ref_cv & (Type::cv_const | Type::cv_volatile)) != Type::cv_const
                    && !(s.user->ty->base->kind == TypeKind::Ref && !s.user->ty->base->rref))
                    return bad;
                s.second = ConvSeq::Conversion;
                if (s.user && to->is_class()) {
                    Type* rc = unref(s.user->ty->base);
                    if (rc->sd == to->sd) s.second = ConvSeq::Exact;
                    else if (rc->is_class()) s.derived_to_base = true, s.from = rc;
                } else if (s.user) {
                    Expr from;
                    from.kind = ExprKind::Cast, from.ty = unref(s.user->ty->base), from.loc = a->loc, from.lv_comma = true;
                    if (ConvSeq q2 = conv_seq(nullptr, to, &from, false, true); q2.kind == ConvSeq::Standard) {
                        s.second = q2.rank;
                        if (q2.derived_to_base && !q2.mem_ptr) s.derived_to_base = true, s.from = q2.from, s.to = q2.to;
                        s.to_void_ptr = q2.to_void_ptr;
                        s.qual = q2.qual, s.qual_cv = q2.qual_cv;
                    }
                }
                if (s.user && byref && s.user->ty->base->kind == TypeKind::Ref && !s.user->ty->base->rref
                    && same_type(Types::unqual(s.user->ty->base->base), ut))
                    s.arg_rvalue = false;
                if (strict && byref && !s.rref && ut->is_class() && !(s.ref_cv & Type::cv_const) && !amb
                    && (!s.user || s.user->ty->base->kind != TypeKind::Ref || s.user->ty->base->rref
                        || ((s.user->ty->base->pcv | s.user->ty->base->base->cv) & ~s.ref_cv
                            & (Type::cv_const | Type::cv_volatile))))
                    return bad;
                if (!s.user && amb) s.kind = ConvSeq::Ambiguous;
            }
            return s;
        }
        if (step == Plain) {
            s.rank = r;
            return s;
        }
        if (step == Ordering) {
            int ok = ordering_kind(ut), ak = ordering_kind(ua);
            if (ak < 0 && !ua->is_integer() && !lone) return bad;
            if (ak < 0 && ua->kind == TypeKind::Bool) return bad;
            if (ak < 0 && !lone && !in_runtime()) return bad;
#if FTLC_CUDA
            s.rank = ak >= 0 && ok >= 0 && r == ConvSeq::Exact ? ConvSeq::Exact : ConvSeq::Conversion;
#else
            s.rank = (ak < 0 ? ok == 0 : r == ConvSeq::Exact) ? ConvSeq::Exact : ConvSeq::Conversion;
#endif
            return s;
        }
        if (step == Arith) {
            bool same = ua == ut || same_type(ua, ut);
            s.rank = same ? ConvSeq::Exact : is_promotion(ua, ut) ? ConvSeq::Promotion : ConvSeq::Conversion;
            s.enum_to_underlying = s.rank == ConvSeq::Promotion && ua->is_enum && !ut->is_enum && ua->kind == ut->kind
                && ua->alt == ut->alt && ua->chr == ut->chr;
            if (s.rank == ConvSeq::Conversion && ua->is_float()) {
                s.fp_conv = true, s.from = ua, s.to = ut;
                if ((s.fp_down = fp_down(ua, ut)) && sfinae_) return bad;
            }
            if (strict && byref && !same && !(s.ref_cv & Type::cv_const) && !s.rref) return bad;
            if (strict && byref && s.rref && same && !s.arg_rvalue) return bad;
#if !FTLC_CUDA
            if (strict && byref && (s.ref_cv & Type::cv_volatile) && (!same || (s.arg_rvalue && !s.rref))) return bad;
#endif
#if !FTLC_CUDA
            if (strict && byref && same && !s.arg_rvalue && !(s.ref_cv & Type::cv_volatile) && (obj_cv & Type::cv_volatile)) return bad;
            if (byref && !same) s.arg_rvalue = true;
#endif
#if FTLC_CUDA
            if (strict && byref && !s.rref && (s.ref_cv & Type::cv_volatile) && (!same || s.arg_rvalue)) return bad;
            if (strict && byref && same && (!s.arg_rvalue || comma_last(a)->xvalue) && !(s.ref_cv & Type::cv_volatile)
                && (obj_cv & Type::cv_volatile))
                return bad;
            if (byref && !same) s.arg_rvalue = true;
#endif
            if (ua->mem_of && ut->mem_of && ua->mem_of != ut->mem_of && ua->mem_of->is_class() && ut->mem_of->is_class())
                s.rank = ConvSeq::Conversion, s.derived_to_base = s.mem_ptr = true, s.from = ua->mem_of, s.to = ut->mem_of;
            return s;
        }
        if (step == ToBool) {
            s.rank = ConvSeq::Conversion, s.ptr_to_bool = true;
            return s;
        }
        if (step == Pointer) {
            Type* src = fn_from ? ptr(fn_from) : ua->kind == TypeKind::Ptr ? ua : ua->kind == TypeKind::Array ? ptr(ua->base) : ptr(ua);
            if (strict && byref && !s.rref && !(s.ref_cv & Type::cv_const) && !same_type(src, ut)) return bad;
            if (byref) {
                if (ua->kind != TypeKind::Ptr || fn_from || a->kind == ExprKind::Str || !similar_ptr(src, ut)) s.arg_rvalue = true;
                else if (strict && s.rref && !s.arg_rvalue) return bad;
            }
            u8 ac = 0, tc = Types::pointee_cv(ut);
            if (!src->nullp && !src->mem_of) {
                bool arr = ua->kind == TypeKind::Array;
                ac = Types::pointee_cv(src) | (arr ? ua->base->cv : 0);
                ac |= (arr ? obj_cv : 0) | (a->kind == ExprKind::Str ? Type::cv_const : 0);
                ac &= Type::cv_const | Type::cv_volatile;
                if (strict && (ac & ~tc) && !ut->mem_of && !string_to_mutable(a, ut)) return bad;
            } else if (src->mem_of) {
                ac = Types::pointee_cv(src) & (Type::cv_const | Type::cv_volatile);
            }
            tc &= Type::cv_const | Type::cv_volatile;
            if (r == ConvSeq::Exact) {
                s.qual = !src->nullp
                    && ((tc & ~ac) || (!same_type(src, ut) && !same_type(ptr(src->base), ptr(ut->base))));
                if (string_literal_type(a) && same_type(Types::unqual(src->base), Types::unqual(ut->base)))
                    s.qual = (tc & ~ac) || string_to_mutable(a, ut);
                s.qual_cv = u8(tc & ~ac);
                if (s.qual && !s.to) s.to = ut;
                return s;
            }
            s.rank = ConvSeq::Conversion;
            if (!src->nullp && !src->mem_of && !ut->mem_of) s.qual = (tc & ~ac) != 0, s.qual_cv = u8(tc & ~ac);
            if (src->mem_of && ut->mem_of && src->mem_of != ut->mem_of && src->mem_of->is_class() && ut->mem_of->is_class())
                s.derived_to_base = s.mem_ptr = true, s.from = src->mem_of, s.to = ut->mem_of;
            if (src->nullp || ut->mem_of || src->mem_of) return s;
            Type *sb = Types::unqual(src->base), *tb = Types::unqual(ut->base);
            if (tb->kind == TypeKind::Void && sb->is_class()) s.to_void_ptr = true, s.from = sb;
            else if (sb->is_class() && tb->is_struct() && sb->sd != tb->sd) s.derived_to_base = true, s.from = sb, s.to = tb;
            return s;
        }
        if (!ua->is_class() || !ut->is_struct()) return s;
        if (strict && byref && (s.ref_cv & Type::cv_volatile) && !s.rref && s.arg_rvalue) return bad;
        if (strict && byref && (obj_cv & Type::cv_volatile) && !(s.ref_cv & Type::cv_volatile)) return bad;
        if (ua->sd != ut->sd) {
            if (strict && byref && !s.rref && !(s.ref_cv & Type::cv_const) && (obj_cv & Type::cv_const))
                return bad;
            s.rank = ConvSeq::Conversion, s.derived_to_base = true, s.from = ua, s.to = ut;
        }
        return s;
    };
    auto like = [&](const ConvSeq& e) {
        return !e.viable() ? bad : seq(e.kind == ConvSeq::Ambiguous ? ConvSeq::User : e.kind, e.rank);
    };
    Type* q = p;
classify:
    Type* at = a->ty;
    if (q->kind == TypeKind::Ref && at->is_class() && q->base->is_class() && cxx() && a->kind != ExprKind::InitList
        && a->kind != ExprKind::FuncRef && a->kind != ExprKind::Desig && !at->mem_of && !is_function_wrapper(q->base)
        && !is_rt_scalar(at) && !is_rt_scalar(q->base))
        goto class_ref;
    if (q->kind == TypeKind::Ref && q->base->kind == TypeKind::Func && at->is_class() && cxx())
    {
        Func* m = fn_ref_conversion(at, q->base);
        ConvSeq u = m ? seq(ConvSeq::User, ConvSeq::Exact) : bad;
        return u.user = m, u;
    }
    if (q->kind == TypeKind::Ref && q->base->kind == TypeKind::Func) {
        if (a->kind == ExprKind::FuncRef) {
            return target_overload(a, q->base) ? seq(ConvSeq::Standard, ConvSeq::Exact) : bad;
        }
        if (at->kind == TypeKind::Func) return same_or_drops_nx(at, q->base) ? seq(ConvSeq::Standard, ConvSeq::Exact) : bad;
        return bad;
    }
    if (at->kind == TypeKind::Func && a->kind != ExprKind::FuncRef) {
        Type* pt = unref(q);
        if (pt->kind == TypeKind::Ptr && pt->base->kind == TypeKind::Func && !pt->mem_of)
            return same_or_drops_nx(at, pt->base) ? seq(ConvSeq::Standard, ConvSeq::Exact, Pointer) : bad;
        if (is_function_wrapper(pt)) return wrapper_callable(at, pt->base) ? seq(ConvSeq::User, ConvSeq::Exact) : bad;
        if (pt->kind == TypeKind::Bool) return seq(ConvSeq::Standard, ConvSeq::Conversion, ToBool);
        complete_lazy(pt);
        if (!pt->is_class() || !pt->sd->user_class || !cxx()) return bad;
    } else if (a->kind == ExprKind::FuncRef) {
        Type* pt = unref(q);
        if (pt->kind == TypeKind::Ptr && pt->base->kind == TypeKind::Func) {
            Func* f = target_overload(a, pt->base);
            fn_from = f ? visible_func_type(f) : pt->base;
            return f ? seq(ConvSeq::Standard, ConvSeq::Exact, Pointer) : bad;
        }
#if FTLC_CUDA
        auto names_one = [&] {
            return !names_several(a) && !template_refs_.contains(a->fn) && !mixed_refs_.contains(a);
        };
        if (pt->kind == TypeKind::Bool && names_one())
#else
        if (pt->kind == TypeKind::Bool && !a->fn->next_overload && !template_refs_.contains(a->fn) && !mixed_refs_.contains(a))
#endif
            return seq(ConvSeq::Standard, ConvSeq::Conversion, ToBool);
        if (is_function_wrapper(pt))
#if FTLC_CUDA
            return names_one() && wrapper_callable(visible_func_type(a->fn), pt->base)
#else
            return !a->fn->next_overload && !template_refs_.contains(a->fn) && !mixed_refs_.contains(a)
                    && wrapper_callable(visible_func_type(a->fn), pt->base)
#endif
                ? seq(ConvSeq::User, ConvSeq::Exact) : bad;
        complete_lazy(pt);
        if (!pt->is_class() || !pt->sd->user_class || !cxx()) return bad;
    }
    if (!mfp_overloads_.empty() && a->kind == ExprKind::Int && at->mem_of && mfp_overloads_.contains(a)) [[unlikely]] {
        Type* pt = unref(q);
        if (pt->mem_of && pt->kind == TypeKind::Ptr && pt->base->kind == TypeKind::Func)
            return member_fn_overload_for(a, pt) ? seq(ConvSeq::Standard, ConvSeq::Exact, Pointer) : bad;
    }
    if (Type* fp = q->kind == TypeKind::Ref && ((q->pcv & Type::cv_const) || q->rref) ? q->base : q;
        cxx() && fp->kind == TypeKind::Ptr && fp->base->kind == TypeKind::Func && !fp->mem_of && is_captureless(at)) {
        if (!generic_lambdas_.contains(at->sd)) {
            Vec<Func*> ops;
            collect_methods(at, S_operator_call, ops);
            if (ops.size() == 1 && !func_has_type(ops[0], fp->base)) return bad;
        } else if (!generic_closure_converts(at, fp->base)) {
            return bad;
        }
        return seq(ConvSeq::User, ConvSeq::Exact);
    }
    if (cxx() && q->kind == TypeKind::Ptr && q->base->kind == TypeKind::Func && !q->mem_of && at->is_struct()
        && !at->sd->is_closure && !at->sd->bases.empty() && closure_base_to(at, q->base))
        return seq(ConvSeq::User, ConvSeq::Exact);
    if (cxx() && ((at->kind == TypeKind::Ptr && at->nullp) || (at->is_integer() && a->kind == ExprKind::Int && null_ptr_const(a))) && is_function_wrapper(unref(q)))
        return seq(ConvSeq::User, ConvSeq::Exact);
    if (q->kind == TypeKind::Ref && is_function_wrapper(q->base)
        && !(at->is_struct() && (at->sd == q->base->sd || (!q->copy_in && public_base(q->base, at))))
        && a->kind != ExprKind::InitList) {
        Type* callee = at->kind == TypeKind::Ptr ? at->base : is_function_wrapper(at) ? at->base : nullptr;
        if (callee && !wrapper_callable(callee, q->base->base, at->mem_of ? at : nullptr)) return bad;
        auto converts = [&](auto& self, const StructDef* sd) -> bool {
            if (any_of(sd->methods, [&](const Func* f) {
                    Type* r = conversion_fn(f) ? unref(f->ty->base) : nullptr;
                    Type* fn = !r ? nullptr : r->kind == TypeKind::Ptr ? r->base : r;
                    return r && (r->is_class() || (fn->kind == TypeKind::Func && wrapper_callable(fn, q->base->base)));
                })
                || any_of(sd->member_templates, [](const TemplateDef* td) {
                       return interner().name(td->name).starts_with("operator ");
                   }))
                return true;
            return any_of(sd->bases, [&](const BaseSpec& b) { return self(self, b.ty->sd); });
        };
        if (Vec<Func*> ops; at->is_struct() && !is_dependent(q->base->base)
            && (collect_methods(at, S_operator_call, ops), !ops.empty() || generic_lambdas_.contains(at->sd)
                || !member_templates_named(at->sd, S_operator_call).empty()
                    ? !wrapper_accepts(q->base, a->is_lvalue() && !a->xvalue
                                                    ? ref_cv(Types::unqual(at), obj_const(a) ? Type::cv_const : 0) : at)
                    : !at->sd->is_closure && at->sd->complete && !is_function_wrapper(at) && !public_base(q->base, at) && !converts(converts, at->sd)))
            return bad;
        if (at->is_class() || (at->kind == TypeKind::Ptr && at->base->kind == TypeKind::Func)) return seq(ConvSeq::User, ConvSeq::Exact);
        return bad;
    }
    if (Type* pt = unref(q); cxx() && a->kind != ExprKind::InitList && (is_sf(at) || is_sf(pt)) && !same_sf(at, pt)
        && (at->is_arith() || is_rt_scalar(at)) && (pt->is_arith() || is_rt_scalar(pt))) {
        bool by_value = q->kind != TypeKind::Ref || q->copy_in || q->rref || (q->pcv & Type::cv_const);
        if (!by_value || scoped_enum(Types::unqual(at))) return bad;
        ConvSeq s = as_temp(seq(ConvSeq::Standard, ConvSeq::Conversion));
        s.fp_down = fp_down(at, pt);
        if (s.fp_down && sfinae_) return bad;
        if (float_rank(at) && float_rank(pt)) s.fp_conv = true, s.from = at, s.to = pt;
        return s;
    }
    if (Type* pt = unref(q); cxx() && a->kind != ExprKind::InitList && (at->is_struct() || pt->is_struct())) {
        bool by_value = q->kind != TypeKind::Ref || q->copy_in || q->rref || (q->pcv & Type::cv_const);
        bool ai = is_i128(at), pi = is_i128(pt);
        if (ai && !pi && !pt->is_enum && (pt->is_arith() || pt->kind == TypeKind::Bool)) return by_value ? as_temp(seq(ConvSeq::Standard, ConvSeq::Conversion)) : bad;
        if (!ai && pi && (at->is_arith() || at->kind == TypeKind::Bool || at->is_enum) && !scoped_enum(at)) return by_value ? as_temp(seq(ConvSeq::Standard, ConvSeq::Conversion)) : bad;
        if (ai && pi && at->sd != pt->sd) return by_value ? as_temp(seq(ConvSeq::Standard, ConvSeq::Conversion)) : bad;
#if !FTLC_CUDA
        bool ac = is_cplx(at), pc = is_cplx(pt);
        if (ac && !pc && (pt->is_arith() || is_sf(pt) || pt->kind == TypeKind::Bool)) return by_value ? as_temp(seq(ConvSeq::Standard, ConvSeq::Conversion)) : bad;
#endif
#if FTLC_CUDA
        bool ac = is_cplx(at), pc = is_cplx(pt);
        if (ac && !pc && (pt->is_arith() || is_sf(pt) || pt->kind == TypeKind::Bool)) return bad;
#endif
        if (!ac && pc && (at->is_arith() || is_sf(at) || at->kind == TypeKind::Bool || at->is_enum)) return by_value ? seq(ConvSeq::User, ConvSeq::Conversion) : bad;
        if (ac && pc && at->sd != pt->sd) return by_value ? as_temp(seq(ConvSeq::Standard, ConvSeq::Conversion)) : bad;
    }
    if (cxx() && a->kind == ExprKind::InitList && q->kind == TypeKind::Ref && q->base->kind == TypeKind::Array && !q->rref
        && ((Types::pointee_cv(q) | q->base->cv) & (Type::cv_const | Type::cv_volatile)) != Type::cv_const)
        return bad;
    if (cxx() && a->kind == ExprKind::InitList && q->kind == TypeKind::Ref && q->base->kind == TypeKind::Array
        && q->base->base->kind == TypeKind::Array) {
        auto fits = [&](auto& self, const Expr* l, const Type* arr) -> bool {
            if (arr->count >= 0 && arr->count < i64(l->args().size())) return false;
            for (Expr* x : l->args()) {
                if (arr->base->kind == TypeKind::Array) {
                    if (x->kind != ExprKind::InitList || !self(self, x, arr->base)) return false;
                } else if (!arr->base->is_scalar() || x->kind == ExprKind::InitList || !conv_seq(nullptr, arr->base, x, false).viable()) {
                    return false;
                }
            }
            return true;
        };
        return fits(fits, a, q->base) ? seq(ConvSeq::Standard, ConvSeq::Exact) : bad;
    }
    if (cxx() && a->kind == ExprKind::InitList && q->kind == TypeKind::Ref && q->base->kind == TypeKind::Array
        && (q->base->base->is_scalar() || q->base->base->kind == TypeKind::Struct)
        && (q->base->count >= i64(a->args().size())
            || q->base->count < 0)) {
        ConvSeq::Rank worst = ConvSeq::Exact;
        bool user = false;
        for (Expr* x : a->args()) {
            if (x->kind == ExprKind::InitList) {
                if (q->base->base->is_scalar() && x->args().size() > 1) return bad;
                user |= q->base->base->kind == TypeKind::Struct;
                continue;
            }
            ConvSeq e = conv_seq(nullptr, q->base->base, x, false);
            if (!e.viable()) return bad;
            user |= e.kind == ConvSeq::User;
            if (q->base->base->is_arith() && x->ty->is_arith() && e.kind == ConvSeq::Standard) worst = max(worst, e.rank);
        }
        return seq(user ? ConvSeq::User : ConvSeq::Standard, worst);
    }
    if (cxx() && a->kind == ExprKind::InitList && is_init_list(unref(q))) {
        Type* il = unref(q);
        Type* et = il->sd->bindings.empty() ? nullptr : il->sd->bindings.at(0).second.ty;
        bool user = false;
        if (et)
            for (Expr* x : a->args()) {
                if (x->kind == ExprKind::InitList && et->is_scalar() && x->args().size() > 1) return bad;
                if (x->kind == ExprKind::InitList && (et->is_class() || et->is_string())
                    && !conv_seq(nullptr, et, x, false).viable())
                    return bad;
                if (x->kind == ExprKind::InitList || x->kind == ExprKind::Desig) continue;
                if (et->is_class() || et->is_vector() ? !conv_seq(nullptr, et, x, false).viable() : simple_elem_mismatch(x, et)) return bad;
                user |= unref(x->ty)->is_class() && conv_seq(nullptr, et, x, false).kind == ConvSeq::User;
            }
        if (user) return seq(ConvSeq::User, ConvSeq::Exact);
    }
    if (a->kind == ExprKind::InitList && a->args().size() <= 1) {
        Type* t = unref(q);
        if (t->is_scalar() && q->kind == TypeKind::Ref && !q->rref && !q->copy_in
            && !((q->pcv | q->base->cv) & Type::cv_const))
            return bad;
        if (cxx() && t->is_scalar() && a->args().size() == 1 && a->args()[0]->kind == ExprKind::InitList) return bad;
        if (t->is_scalar()) return a->args().empty() ? seq(ConvSeq::Standard, ConvSeq::Exact) : like(conv_seq(nullptr, t, a->args()[0], false));
        if (t->is_string())
            return a->args().empty()
                    || (conv_seq(nullptr, t, a->args()[0], false).viable() && !is_str_view(unref(a->args()[0]->ty)))
                    || (a->args()[0]->ty->is_arith() && narrows(a->args()[0], char_type) == 0
                        && conv_seq(nullptr, char_type, a->args()[0], false).viable())
                ? seq(ConvSeq::User, ConvSeq::Exact) : bad;
    }
class_ref:
    if (q->kind == TypeKind::Ref) {
        Type* b = q->base;
        if (b->is_class()) {
#if FTLC_CUDA
            if (cxx() && !((q->pcv | b->cv) & Type::cv_volatile) && at->is_class() && !is_rt_scalar(at)
#else
            if (cxx() && !((q->pcv | b->cv) & Type::cv_volatile) && at->is_class() && !is_sf(at)
#endif
                && (at->sd == b->sd || is_base_of(b, at, nullptr)) && obj_vol(a)
                && (!q->copy_in || (!in_runtime() && b->is_struct() && none_of(b->sd->methods, [&](Func* m) {
                        usize first = m->hidden;
                        if (!m->is_ctor || m->ty->params.size() <= first) return false;
                        Type* p = m->ty->params[first];
                        return p->kind == TypeKind::Ref && !p->copy_in && ((p->pcv | p->base->cv) & Type::cv_volatile);
                    }))))
                return bad;
            if (q->rref && !q->copy_in) {
                if (!is_rvalue(a) && at->is_class() && (at->sd == b->sd || is_base_of(b, at, nullptr))) return bad;
            }
            if ((at->is_class() && at->sd == b->sd) || is_base_of(b, at, nullptr)) return seq(ConvSeq::Standard, ConvSeq::Exact, Object);
            if (cxx() && !q->rref && !q->copy_in && !((q->pcv | b->cv) & Type::cv_const) && (!at->is_class() || is_sf(at) || is_i128(at) || is_cplx(at))
                && a->kind != ExprKind::InitList)
                return bad;
            if (a->kind == ExprKind::InitList) {
                if (is_init_list(b)) return seq(ConvSeq::Standard, ConvSeq::Exact);
                if (a->args().size() == 1 && a->args()[0]->kind != ExprKind::InitList && a->args()[0]->kind != ExprKind::Desig) {
                    Expr* x = a->args()[0];
                    Type* xt = unref(x->ty);
                    if (xt->is_class() && (xt->sd == b->sd || is_base_of(b, xt, nullptr))) {
                        if (!probe_convertible(collapse_ref(xt, is_rvalue(x) || x->xvalue), Types::unqual(b))) return bad;
                        if (xt->sd == b->sd) return seq(ConvSeq::Standard, ConvSeq::Exact);
                        ConvSeq e = seq(ConvSeq::Standard, ConvSeq::Conversion);
                        if (e.viable()) e.derived_to_base = true, e.from = Types::unqual(xt), e.to = Types::unqual(b);
                        return e;
                    }
                }
                if (!q->rref && !q->copy_in && !((q->pcv | b->cv) & Type::cv_const)) return bad;
                if (!list_converts(b, a)) return bad;
                return seq(ConvSeq::User, ConvSeq::Exact);
            }
            if (std_only) return bad;
            auto conversion_fn = [&] {
                return at->is_class() && has_conversions(at) ? seq(ConvSeq::User, ConvSeq::Exact, ConvFn) : bad;
            };
            if (const MethodIndex* bits = conversion_bits(b->sd); bits && bits->closed && !verifying)
                return conversion_fn();
            complete_lazy(b);
            const Vec<Func*>* ctors = &methods_named(b->sd, b->sd->name);
            for (usize k = 0; k < ctors->size(); ++k) {
                Func* c = (*ctors)[k];
                if (c->is_explicit) continue;
                usize first = (c->ty->base->kind == TypeKind::Void ? 0 : sret_count(c)) + 1;
                if (c->ty->params.size() < first + 1) {
                    if (c->ty->variadic) return seq(ConvSeq::User, ConvSeq::Exact);
                    continue;
                }
                if (c->ty->params.size() > first + 1 && !c->defaults_from(1)) continue;
                Type* cp = c->ty->params[first];
                if (cp->kind == TypeKind::Ref && cp->base->is_class() && cp->base->sd == b->sd) continue;
                if (c->tmpl_inst && !same_type(Types::unqual(unref(cp)), Types::unqual(unref(a->ty)))) continue;
                if (conv_ctor_depth_ > 3) continue;
                ++conv_ctor_depth_;
                bool std = conv_seq(nullptr, cp, a, false, true).kind == ConvSeq::Standard;
                --conv_ctor_depth_;
                if (std) return seq(ConvSeq::User, ConvSeq::Exact);
                ctors = &methods_named(b->sd, b->sd->name);
            }
            Vec<Type*> from;
            if (b->sd->inherit_ctors && b->sd->inherit_ctors->sd != b->sd) from.push_back(b->sd->inherit_ctors);
            from.insert(from.end(), b->sd->inherit_more.begin(), b->sd->inherit_more.end());
            for (Type* ib : from) {
                complete_lazy(ib);
                for (usize k = 0; k < methods_named(ib->sd, ib->sd->name).size(); ++k) {
                    Func* c = methods_named(ib->sd, ib->sd->name)[k];
                    usize first = (c->ty->base->kind == TypeKind::Void ? 0 : sret_count(c)) + 1;
                    if (c->is_explicit || !c->is_ctor || c->ty->params.size() < first + 1 || conv_ctor_depth_ > 3) continue;
                    if (c->ty->params.size() > first + 1 && !c->defaults_from(1)) continue;
                    Type* cp = c->ty->params[first];
                    if (cp->kind == TypeKind::Ref && cp->base->is_class() && cp->base->sd == ib->sd) continue;
                    ++conv_ctor_depth_;
                    bool std = conv_seq(nullptr, cp, a, false, true).kind == ConvSeq::Standard;
                    --conv_ctor_depth_;
                    if (std) return seq(ConvSeq::User, ConvSeq::Exact);
                }
            }
            Vec<Expr*> one;
            Vec<TArg> bound;
            from.insert(from.begin(), b);
            for (Type* owner : from)
            for (TemplateDef* td : owner->sd->member_templates) {
                if (!td->is_ctor || td->always_explicit) continue;
                auto fixed_takes = [&] {
                    if (conv_ctor_depth_ > 3) return false;
                    ++conv_ctor_depth_;
                    bool std = conv_seq(nullptr, td->pattern->params[0], a, false, true).kind == ConvSeq::Standard;
                    --conv_ctor_depth_;
                    return std;
                };
                bool fixed = fixed_param(td, 0);
                if (fixed && !fixed_takes()) continue;
                if (a->ty->kind == TypeKind::Array && td->pattern && td->pattern->kind == TypeKind::Func
                    && !td->pattern->params.empty()) {
                    Type* p0 = td->pattern->params[0];
                    if (p0->kind == TypeKind::Ref) p0 = p0->base;
                    if (p0->kind == TypeKind::Array && !is_dependent(p0->base)
                        && !same_type(Types::unqual(p0->base), Types::unqual(a->ty->base)))
                        continue;
                }
                one.clear();
                one.push_back(a);
                bound.clear();
                if (!deduce(td, one, bound)) continue;
                if (!fixed && fixed_param(td, 0) && !fixed_takes()) continue;
                if (Type* p0 = td->pattern && td->pattern->kind == TypeKind::Func && !td->pattern->params.empty()
                        ? unref(td->pattern->params[0]) : nullptr;
                    p0 && p0->kind == TypeKind::Dep && !p0->tmpl && conv_ctor_depth_ <= 3 && !in_runtime()) {
                    Func* f = nullptr;
                    softly([&] { return (f = instantiate_func(td, bound)) != nullptr; }, true);
                    if (!f) continue;
                    if (f->ty->params.size() > sret_count(f) + 1u) {
                        ++conv_ctor_depth_;
                        bool std = conv_seq(nullptr, f->ty->params[sret_count(f) + 1], a, false, true).kind == ConvSeq::Standard;
                        --conv_ctor_depth_;
                        if (!std) continue;
                    }
                }
                if (td->has_explicit) {
                    Func* f = nullptr;
                    softly([&] { return (f = instantiate_func(td, bound)) != nullptr; }, true);
                    if (!f || f->is_explicit) continue;
                }
                return seq(ConvSeq::User, ConvSeq::Exact);
            }
            return conversion_fn();
        }
        if (Type* lb = lib_base_type(at); lb && b->is_owning() && same_type(lb, b))
            return cxx() && !public_base(lb, at) ? bad : seq(ConvSeq::Standard, ConvSeq::Conversion, Object);
        if (b->is_owning() && q->rref && !q->copy_in && same_type(at, b) && !is_rvalue(a)) return bad;
        if (b->is_string()) {
            if (at->is_string()) return seq(ConvSeq::Standard, ConvSeq::Exact);
            ConvSeq tmp = cxx() && !q->copy_in && !q->rref && !((q->pcv | b->cv) & Type::cv_const) ? bad : seq(ConvSeq::User, ConvSeq::Exact);
            if (a->kind == ExprKind::InitList && a->args().size() == 2 && a->args()[1]->ty && a->args()[1]->ty->is_string())
                return bad;
            auto pair_ctor = [&](Expr* x, Expr* y) {
                return !x->ty || !y->ty || x->kind == ExprKind::InitList || y->kind == ExprKind::InitList
                    || !unref(x->ty)->is_arith() || unref(y->ty)->is_arith();
            };
            if (a->kind == ExprKind::InitList
                && (a->args().size() <= 1 || (a->args().size() == 2 && pair_ctor(a->args()[0], a->args()[1]))
                    || std::all_of(a->args().begin(), a->args().end(), [](Expr* x) { return x->ty && x->ty->is_arith(); })))
                return tmp;
            if (a->kind == ExprKind::Str || (at->kind == TypeKind::Ptr && at->base->kind == TypeKind::Char)
                || (at->kind == TypeKind::Array && at->base->kind == TypeKind::Char))
                return tmp;
            if (at->is_class() && is_init_list(at) && Types::unqual(at->sd->bindings.at(0).second.ty)->kind == TypeKind::Char)
                return tmp;
            if (at->is_class() && has_member_templates_in(at))
                instantiate_conversion(at, Types::unqual(b));
            Vec<Func*> convs, hiders;
            if (at->is_class()) conversion_functions(at, convs, hiders);
            for (Func* m : convs)
                if (Type* rt = m->ty->base; !m->is_explicit && unref(rt)->is_string()
                    && (tmp.kind != ConvSeq::Bad || (rt->kind == TypeKind::Ref && !rt->rref && !((rt->pcv | rt->base->cv) & Type::cv_const))))
                    return seq(ConvSeq::User, ConvSeq::Exact);
            return bad;
        }
        if (b->is_vector()) {
            if (at->is_vector() && same_type(at, b)) return seq(ConvSeq::Standard, ConvSeq::Exact);
            if (a->kind == ExprKind::InitList) {
                const auto& xs = a->args();
                if (xs.size() == 1 && xs[0]->kind != ExprKind::InitList && xs[0]->kind != ExprKind::Desig
                    && same_type(Types::unqual(unref(xs[0]->ty)), Types::unqual(b)) && simple_elem_mismatch(xs[0], b->base))
                    return seq(ConvSeq::Standard, ConvSeq::Exact);
                bool range = xs.size() == 2 && xs[0]->kind != ExprKind::InitList && xs[0]->kind != ExprKind::Desig
                    && xs[1]->kind != ExprKind::InitList && xs[1]->kind != ExprKind::Desig
                    && (xs[0]->ty->is_ptr() || (xs[0]->ty->is_class() && declares_operator(xs[0]->ty, "operator*")))
                    && same_type(Types::unqual(xs[0]->ty), Types::unqual(xs[1]->ty));
                range |= xs.size() == 2 && simple_elem_mismatch(xs[0], b->base) && xs[0]->kind != ExprKind::InitList
                    && xs[0]->ty->is_integer() && !simple_elem_mismatch(xs[1], b->base);
                for (usize i = 0; !range && i < xs.size(); ++i)
                    if (simple_elem_mismatch(xs[i], b->base)) return bad;
                return seq(ConvSeq::User, ConvSeq::Exact);
            }
            if (at->is_class() && is_init_list(at))
                return same_type(Types::unqual(at->sd->bindings.at(0).second.ty), Types::unqual(b->base)) ? seq(ConvSeq::User, ConvSeq::Exact) : bad;
            return at->is_class() && converts_to_vector(at, b) ? seq(ConvSeq::User, ConvSeq::Exact) : bad;
        }
        if (cxx() && q->rref && !q->copy_in && at->kind == TypeKind::Array && b->kind == TypeKind::Array && !a->xvalue && !comma_last(a)->xvalue
            && (a->kind == ExprKind::Str || !is_rvalue(a)))
            return bad;
        if (cxx() && q->rref && !q->copy_in && at->is_scalar() && comma_last(a)->kind != ExprKind::Int
            && same_type(Types::unqual(at), Types::unqual(b)) && !is_rvalue(a))
            return bad;
        if (same_type(at, b))
            return seq(ConvSeq::Standard, ConvSeq::Exact, ordering_kind(b) >= 0 ? Plain : b->is_arith() ? Arith : b->is_ptr() ? Pointer : Plain);
        if (cxx() && b->kind == TypeKind::Array && at->kind == TypeKind::Array) {
            bool unknown = b->count < 0 && at->count >= 0;
            const Type *x = unknown ? b->base : b, *y = unknown ? at->base : at;
            while (x->kind == TypeKind::Array && y->kind == TypeKind::Array && x->count == y->count)
                x = x->base, y = y->base;
            if (x->kind != TypeKind::Array && y->kind != TypeKind::Array && ((x->cv | q->pcv) & y->cv) == y->cv
                && same_type(Types::unqual(const_cast<Type*>(x)), Types::unqual(const_cast<Type*>(y))))
                return seq(ConvSeq::Standard, ConvSeq::Exact);
            if (unknown) return bad;
        }
        if (cxx() && at->is_class() && (b->is_scalar() || b->kind == TypeKind::Array) && !q->copy_in)
            return !std_only && has_conversions(at) ? seq(ConvSeq::User, ConvSeq::Exact, ConvFn) : bad;
#if FTLC_CUDA
        if (cxx() && at->nullp && !b->nullp && (b->is_ptr() || b->mem_of) && !q->rref && !q->copy_in
            && !(q->pcv & Type::cv_const))
            return bad;
#endif
        if (cxx() && b->is_ptr() && at->is_ptr() && !b->nullp && !at->nullp && !q->rref && !q->copy_in
            && !(q->pcv & Type::cv_const)) {
            Type* eff = at->kind == TypeKind::Ptr && !at->pcv && (b->pcv & Type::cv_const) && points_to_const(a)
                ? ptr(Types::qual(at->base, b->pcv)) : at;
            if (eff->pcv != b->pcv || !same_type(eff, b)) return bad;
        }
        q = b;
        goto classify;
    }
    if (at->cv && !at->is_class()) at = Types::unqual(at);
    if (at->kind == TypeKind::Array)
        at = ptr(cxx() && obj_vol(a) ? Types::qual(at->base, at->base->cv | Type::cv_volatile) : at->base);
    if (cxx() && q->mem_of && q->kind != TypeKind::Ptr) {
        if (at->nullp || (zero_literal(a) && !at->mem_of)) return seq(ConvSeq::Standard, ConvSeq::Conversion, at->is_arith() ? Arith : Plain);
        if (at->is_class()) return !std_only && has_conversions(at) ? seq(ConvSeq::User, ConvSeq::Exact, ConvFn) : bad;
        if (!at->mem_of || at->kind == TypeKind::Ptr) return bad;
        if (!same_type(at->base, q->base))
            return at->mem_of->sd == q->mem_of->sd && qual_converts(at, q) ? seq(ConvSeq::Standard, ConvSeq::Exact) : bad;
        return at->mem_of->sd == q->mem_of->sd || mem_ptr_base(at->mem_of, q->mem_of) ? seq(ConvSeq::Standard, ConvSeq::Exact, Arith) : bad;
    }
    if (cxx() && at->mem_of && at->kind != TypeKind::Ptr && q->is_arith())
        return q->kind == TypeKind::Bool && !q->is_enum ? seq(ConvSeq::Standard, ConvSeq::Conversion, ToBool) : bad;
    if (q->is_arith()) {
        if (q->kind == TypeKind::Bool && is_captureless(at) && !generic_lambdas_.contains(at->sd)) return seq(ConvSeq::User, ConvSeq::Exact);
        if (at->is_class()) return !std_only && has_conversions(at) ? seq(ConvSeq::User, ConvSeq::Exact, ConvFn) : bad;
        if (at->is_ptr()) return q->kind == TypeKind::Bool && !q->is_enum && !(at->nullp && cxx()) ? seq(ConvSeq::Standard, ConvSeq::Conversion, ToBool) : bad;
        if (!at->is_arith()) return bad;
        if (ordering_kind(q) >= 0 && ordering_kind(at) >= 0)
            return at == q ? seq(ConvSeq::Standard, ConvSeq::Exact, Ordering) : ordering_kind(at) < ordering_kind(q) ? seq(ConvSeq::Standard, ConvSeq::Conversion, Ordering) : bad;
        if (q->is_enum && cxx() && at != q && at->is_enum) return bad;
        if (ordering_kind(at) >= 0 && ordering_kind(q) < 0 && !in_runtime()) return bad;
        if (q->is_enum && cxx() && at != q && ordering_kind(q) < 0) return seq(ConvSeq::Ellipsis, ConvSeq::Exact);
        if (cxx() && at != q && scoped_enum(Types::unqual(at))) return bad;
        if (ordering_kind(q) < 0 && ordering_kind(at) < 0) return seq(ConvSeq::Standard, ConvSeq::Exact, Arith);
        return seq(ConvSeq::Standard, at->kind == q->kind && at->chr == q->chr && at->alt == q->alt ? ConvSeq::Exact : ConvSeq::Conversion, Ordering);
    }
    if (q->is_ptr()) {
        if (q->nullp)
            return at->nullp ? seq(ConvSeq::Standard, ConvSeq::Exact, Pointer)
                : zero_literal(a)
                    && (at->is_integer() || (at->is_ptr() && at->base->kind == TypeKind::Void))
                ? seq(ConvSeq::Standard, ConvSeq::Conversion, at->is_ptr() ? Pointer : Plain)
                : bad;
        if (at->is_ptr()) {
            if (same_type(at, q)) return seq(ConvSeq::Standard, ConvSeq::Exact, Pointer);
            if (at->nullp) return seq(ConvSeq::Standard, ConvSeq::Conversion, Pointer);
            if (cxx() && at->mem_of && q->mem_of && same_or_drops_nx(at, q)) return seq(ConvSeq::Standard, ConvSeq::Exact, Pointer);
            if (cxx() && at->mem_of && q->mem_of && at->mem_of->is_class() && q->mem_of->is_class()
                && at->mem_of->sd != q->mem_of->sd && mem_ptr_base(at->mem_of, q->mem_of)
                && at->base->kind == TypeKind::Func && q->base->kind == TypeKind::Func
                && at->base->params.size() == q->base->params.size() && !at->base->params.empty()
                && same_type(at->base->base, q->base->base)
                && at->pcv == q->pcv && [&] {
                       for (usize i = 1; i < at->base->params.size(); ++i)
                           if (!same_type(at->base->params[i], q->base->params[i])) return false;
                       return true;
                   }())
                return seq(ConvSeq::Standard, ConvSeq::Conversion, Pointer);
            if (cxx() && !q->mem_of && !at->mem_of) {
                if (qual_converts(at, q)) return seq(ConvSeq::Standard, ConvSeq::Exact, Pointer);
                if (string_to_mutable(a, q)) return seq(ConvSeq::Standard, ConvSeq::Exact, Pointer);
                if (at->pcv & ~q->pcv) return bad;
            }
            if (q->base->kind == TypeKind::Char && at->base->kind == TypeKind::Char)
                return seq(ConvSeq::Standard, !cxx() || q->base->alt == at->base->alt ? ConvSeq::Exact : ConvSeq::Conversion, Pointer);
            if (q->base->kind == TypeKind::Void)
                return cxx() && !at->nullp && (at->mem_of || at->base->kind == TypeKind::Func) ? bad : seq(ConvSeq::Standard, ConvSeq::Conversion, Pointer);
            if (at->base->kind == TypeKind::Void && a->kind == ExprKind::Int) return seq(ConvSeq::Standard, ConvSeq::Conversion, Pointer);
            if (cxx() && q->base->is_class() && at->base->is_class() && q->base->sd != at->base->sd)
                complete_lazy(at->base);
            if (is_base_of(q->base, at->base, nullptr)) return seq(ConvSeq::Standard, ConvSeq::Conversion, Pointer);
            if (Type* lb = at->base->is_class() ? lib_base_type(at->base) : nullptr;
                lb && same_type(lb, Types::unqual(q->base)) && (!(at->base->cv & ~q->base->cv)) && public_base(lb, at->base))
                return seq(ConvSeq::Standard, ConvSeq::Conversion, Pointer);
            if (at->base->kind == TypeKind::Void && !cxx()) return seq(ConvSeq::Standard, ConvSeq::Conversion, Pointer);
            return bad;
        }
        if (at->is_integer() && zero_literal(a)) return seq(ConvSeq::Standard, ConvSeq::Conversion);
        if (cxx() && at->is_class()) return !std_only && has_conversions(at) ? seq(ConvSeq::User, ConvSeq::Exact, ConvFn) : bad;
        return bad;
    }
    if (q->is_struct()) {
        Type* r = ref(q);
        r->copy_in = true;
        q = r;
        goto classify;
    }
    return bad;
}

int Parser::compare_ics(const ConvSeq& x, const ConvSeq& y) {
    auto closer_base = [&] {
        return base_or_lib_base(y.to, x.to) ? 1 : base_or_lib_base(x.to, y.to) ? -1 : 0;
    };
    auto form = [](const ConvSeq& s) { return s.kind == ConvSeq::Standard ? 0 : s.kind == ConvSeq::Ellipsis ? 2 : 1; };
    int fx = form(x), fy = form(y);
    if (fx != fy) return fx < fy ? 1 : -1;
    if (x.to_init_list != y.to_init_list) return x.to_init_list ? 1 : -1;
    if (x.arr_n >= 0 && y.arr_n >= 0 && x.arr_elem && y.arr_elem && same_type(x.arr_elem, y.arr_elem)) {
        if (x.arr_n != y.arr_n) return x.arr_n < y.arr_n ? 1 : -1;
        if (x.arr_unknown != y.arr_unknown) return x.arr_unknown ? -1 : 1;
    }
    if (fx == 2) return 0;
    if (fx == 1) {
        if (x.kind != ConvSeq::User || y.kind != ConvSeq::User) return 0;
        bool same = x.user ? x.user == y.user
                           : !y.user && x.to && y.to && (x.to->is_struct() || x.to->is_scalar())
                               && (x.to == y.to || same_type(x.to, y.to));
        if (!same) return 0;
        if (x.second != y.second) return x.second < y.second ? 1 : -1;
        if (x.derived_to_base && y.derived_to_base && x.to && y.to && x.to->sd != y.to->sd)
            if (int o = closer_base()) return o;
        if (x.ref && y.ref && x.rref != y.rref && x.func_lvalue && y.func_lvalue) return x.rref ? -1 : 1;
        if (x.ref && y.ref && x.rref != y.rref && (x.rref ? x.arg_rvalue : y.arg_rvalue)) return x.rref ? 1 : -1;
        if (x.ref && y.ref && x.rref == y.rref && x.ref_cv != y.ref_cv && x.derived_to_base == y.derived_to_base
            && (!x.derived_to_base || (x.to && y.to && x.to->sd == y.to->sd))) {
            if ((x.ref_cv & y.ref_cv) == x.ref_cv) return 1;
            if ((x.ref_cv & y.ref_cv) == y.ref_cv) return -1;
        }
        if (x.to_void_ptr != y.to_void_ptr && (x.derived_to_base || y.derived_to_base))
            return x.to_void_ptr ? -1 : 1;
        if (x.to_void_ptr == y.to_void_ptr && bool(x.derived_to_base) == bool(y.derived_to_base)
            && (!x.derived_to_base || (x.to && y.to && x.to->sd == y.to->sd))) {
            if (x.qual != y.qual) return x.qual ? -1 : 1;
            if (x.qual && x.qual_cv != y.qual_cv) {
                if ((x.qual_cv & y.qual_cv) == x.qual_cv) return 1;
                if ((x.qual_cv & y.qual_cv) == y.qual_cv) return -1;
            }
        }
        return 0;
    }
    bool ix = x.rank == ConvSeq::Exact && !x.qual, iy = y.rank == ConvSeq::Exact && !y.qual;
    if (ix != iy) return ix ? 1 : -1;
    if (x.rank != y.rank) return x.rank < y.rank ? 1 : -1;
    if (x.enum_to_underlying != y.enum_to_underlying)
        return x.enum_to_underlying ? 1 : -1;
    if (x.qual != y.qual && x.ptr_to_bool == y.ptr_to_bool && x.to_void_ptr == y.to_void_ptr
        && x.derived_to_base == y.derived_to_base && (!x.derived_to_base || (x.to && y.to && x.to->sd == y.to->sd)))
        return x.qual ? -1 : 1;
    if (x.ref && y.ref && x.derived_to_base && y.derived_to_base && !x.mem_ptr && !y.mem_ptr && x.to && y.to
        && x.to->sd != y.to->sd)
        if (int o = closer_base()) return o;
    if (x.ref && y.ref && !x.implicit_obj && !y.implicit_obj && x.rref != y.rref) {
        if (x.func_lvalue) return x.rref ? -1 : 1;
        if (x.arg_rvalue) return x.rref ? 1 : -1;
    }
    if (x.qual && y.qual && !x.derived_to_base && !y.derived_to_base && x.rank == ConvSeq::Exact && x.to && y.to
        && x.to->is_ptr() && y.to->is_ptr() && !same_type(x.to, y.to)) {
        bool xy = qual_converts(x.to, y.to), yx = qual_converts(y.to, x.to);
        if (xy != yx) return xy ? 1 : -1;
    }
    if (x.qual && y.qual && x.qual_cv != y.qual_cv) {
        if ((x.qual_cv & y.qual_cv) == x.qual_cv) return 1;
        if ((x.qual_cv & y.qual_cv) == y.qual_cv) return -1;
    }
    if (x.ref && y.ref && x.ref_cv != y.ref_cv && x.derived_to_base == y.derived_to_base
        && (!x.derived_to_base || (x.to && y.to && x.to->sd == y.to->sd))) {
        if ((x.ref_cv & y.ref_cv) == x.ref_cv) return 1;
        if ((x.ref_cv & y.ref_cv) == y.ref_cv) return -1;
    }
    if (x.rank != ConvSeq::Conversion) return 0;
    if (x.ptr_to_bool != y.ptr_to_bool) return x.ptr_to_bool ? -1 : 1;
    if (x.fp_down != y.fp_down) return x.fp_down ? -1 : 1;
    if (x.fp_conv && y.fp_conv) {
        auto rank = [](const Type* t) { return is_sf(t) ? 4 + int(sf_index(t)) : !t->is_float() ? 0 : t->size == 4 ? 1 : t->alt == 1 ? 3 : 2; };
        auto subrank = [](const Type* t) { return t->is_float() ? (t->alt == 2 ? 2 : t->alt == 3 ? 0 : 1) : 0; };
        auto better = [&](const ConvSeq& p, const ConvSeq& q) {
            int r1 = rank(p.from);
            return rank(p.to) == r1 && (!q.to->is_float() || rank(q.to) != r1 || subrank(p.to) > subrank(q.to));
        };
        if (better(x, y)) return 1;
        if (better(y, x)) return -1;
    }
    if (x.to_void_ptr && y.derived_to_base && y.from == x.from) return -1;
    if (y.to_void_ptr && x.derived_to_base && y.from == x.from) return 1;
    if (x.derived_to_base && y.derived_to_base && x.to && y.to && x.to->sd != y.to->sd) {
        int o = closer_base();
        return x.mem_ptr && y.mem_ptr ? -o : o;
    }
    if ((x.derived_to_base || x.to_void_ptr) && (y.derived_to_base || y.to_void_ptr) && !x.mem_ptr && !y.mem_ptr
        && x.from && y.from && x.from->sd != y.from->sd && x.to_void_ptr == y.to_void_ptr
        && (x.to_void_ptr || (x.to && y.to && x.to->sd == y.to->sd))) {
        if (is_base_of(x.from, y.from, nullptr)) return 1;
        if (is_base_of(y.from, x.from, nullptr)) return -1;
    }
    return 0;
}

static bool static_vs_xobj(const Func* f, usize fskip, const Func* g, usize gskip) {
    const Func *st = fskip ? f : g, *xo = fskip ? g : f;
    return fskip != gskip && xo->xobj && st->is_static && !st->xobj && st->cls;
}

int Parser::tie_break(Func* f, usize fskip, Func* g, usize gskip, usize fargs, usize gargs) {
    bool sx = static_vs_xobj(f, fskip, g, gskip);
    const Func *skipper = fskip > gskip ? f : g, *other = fskip > gskip ? g : f;
    bool st = fskip != gskip && !sx && skipper->is_static && skipper->cls && has_this(other) && !other->xobj;
    if (fskip != gskip && !sx && !st) return !fskip ? 1 : -1;
    auto tmpl = [&](Func* h) {
        return h->tmpl_inst || (h->inst_of != nullptr) || (h->cls && generic_lambdas_.contains(h->cls->sd));
    };
    bool tf = tmpl(f), tg = tmpl(g);
    if (tf != tg) return tf ? -1 : 1;
    if (tf) {
        if (int m = more_specialized(f, g, sx && !fskip, sx && !gskip, fargs, gargs)) return m > 0 ? 1 : -1;
    }
    bool unordered = false;
    int c = constraint_cmp(f, g, &unordered);
    if (c == 0 && tf && tg)
        return unordered || (f->inst_of && g->inst_of && f->inst_of != g->inst_of && f->inst_of->constraints()
                             && g->inst_of->constraints() && (has_this(f) == has_this(g) || (!f->xobj && !g->xobj)))
            ? 0
            : 2;
    return c;
}

static usize call_params(const Func* f, usize skip, usize seqs) {
    usize obj = skip + (has_this(f) ? 1 : 0);
    return seqs >= obj ? seqs - obj : SIZE_MAX;
}

bool Parser::unordered_templates(const IcsCand& x, const IcsCand& y) {
    if (x.seqs.size() != y.seqs.size()) return false;
    for (usize i = 0; i < x.seqs.size(); ++i)
        if (compare_ics(x.seqs[i], y.seqs[i]) != 0) return false;
    if (tie_break(x.f, x.skip, y.f, y.skip, call_params(x.f, x.skip, x.seqs.size()),
                  call_params(y.f, y.skip, y.seqs.size()))
        != 2)
        return false;
    TemplateDef *tx = x.f->inst_of, *ty = y.f->inst_of;
    auto glam = [&](const Func* h) {
        return h->cls && h->cls->is_struct() && h->cls->sd && h->cls->sd->is_closure
            && generic_lambdas_.contains(h->cls->sd);
    };
    if (glam(x.f) && glam(y.f) && x.f->cls->sd != y.f->cls->sd && !x.f->ty->variadic && !y.f->ty->variadic)
        return false;
    bool ell = (x.f->ty->variadic || y.f->ty->variadic) && (x.f->runtime || y.f->runtime);
    if (!tx || !ty || tx == ty || ell || same_pattern(tx, ty)) return true;
    return false;
}

int Parser::better_candidate(const IcsCand& x, const IcsCand& y) {
    bool same_object = !x.skip && !y.skip && has_this(x.f) && has_this(y.f) && x.f->cls && y.f->cls
        && x.f->cls->sd != y.f->cls->sd && !x.seqs.empty() && !y.seqs.empty()
        && (is_base_of(x.f->cls, y.f->cls, nullptr) || is_base_of(y.f->cls, x.f->cls, nullptr));
    bool better = false, worse = false;
    for (usize i = same_object ? 1 : 0; i < x.seqs.size() && i < y.seqs.size(); ++i) {
        const ConvSeq &a = x.seqs[i], &b = y.seqs[i];
        if ((a.implicit_obj && !a.ref) || (b.implicit_obj && !b.ref)) continue;
        int o = compare_ics(a, b);
        better |= o > 0, worse |= o < 0;
    }
    if (same_object && !better && !worse && (x.f->inst_of != nullptr) == (y.f->inst_of != nullptr)) {
        ConvSeq a = x.seqs[0], b = y.seqs[0];
        for (ConvSeq* s : {&a, &b})
            if (s->derived_to_base) s->derived_to_base = false, s->rank = ConvSeq::Exact;
        int o = compare_ics(a, b);
        usize n = x.f->ty->params.size() - x.f->hidden, m = y.f->ty->params.size() - y.f->hidden;
        if (x.f->is_ctor && y.f->is_ctor)
            n = min(n, x.seqs.size() - 1), m = min(m, y.seqs.size() - 1);
        bool same = n == m;
        for (usize i = 0; same && i < n; ++i)
            same = same_type(x.f->ty->params[x.f->hidden + i], y.f->ty->params[y.f->hidden + i]);
        if (same && x.f->inst_of && y.f->inst_of)
            same = hides_template(x.f->inst_of, y.f->inst_of);
        if (!o && same) o = compare_ics(x.seqs[0], y.seqs[0]);
        better = o > 0, worse = o < 0;
    }
    if (!better && !worse && x.f->is_static && y.f->is_static && x.f->inst_of && y.f->inst_of && x.f->cls && y.f->cls
        && x.f->cls->sd != y.f->cls->sd)
        for (int s : {1, -1})
            if (const IcsCand &d = s > 0 ? x : y, &b = s > 0 ? y : x;
                is_base_of(b.f->cls, d.f->cls, nullptr) && hides_template(d.f->inst_of, b.f->inst_of))
                return s;
    if (better != worse) return better ? 1 : -1;
    if (better) return 0;
    int tb = tie_break(x.f, x.skip, y.f, y.skip, call_params(x.f, x.skip, x.seqs.size()),
                       call_params(y.f, y.skip, y.seqs.size()));
#if FTLC_CUDA
    if ((tb && tb != 2) || !view_filter_ || (pos_ >= tu_start_ && reading_unit() == tu_count_)) return tb == 2 ? 0 : tb;
    return nearer_version(x.f, y.f);
}

int Parser::nearer_version(const Func* x, const Func* y) const {
    auto nearer = [&](u32 unit) {
        auto seen = [&](const Func* f) { return f->inst_of ? version_seen(f->inst_of, unit) : version_seen(f, unit); };
        return seen(x) - seen(y);
    };
    if (diag_text_line(x->loc.line) == diag_text_line(y->loc.line))
        if (int here = nearer(u32(tu_count_))) return here;
    return nearer(reading_unit());
#else
    return tb == 2 ? 0 : tb;
#endif
}

Func* Parser::pick_overload(const Vec<Func*>& cands, Vec<Expr*>& args, SrcLoc loc, const char* what, u32 name,
                            bool obj_first, bool copy_init) {
    for (Expr* a : args)
        if (a && unref(a->ty)->is_struct() && unref(a->ty)->sd && unref(a->ty)->sd->lazy) complete_lazy(unref(a->ty));
    desig_miss_ = {};
    if (cand_filters_ && cands.size() > 1) [[unlikely]] {
        if (fn_views_ && any_of(cands, [&](Func* f) { return fn_hidden(f); })) {
            Vec<Func*> seen;
            for (Func* f : cands)
                if (!fn_hidden(f)) seen.push_back(f);
            if (!seen.empty()) return pick_overload(seen, args, loc, what, name, obj_first, copy_init);
        }
        if (!asm_same_func_.empty() && any_of(cands, [](Func* f) { return f->extern_c; })) {
            Vec<Func*> one;
            for (Func* f : cands)
                if (none_of(one, [&](Func* g) { return same_entity(g) == same_entity(f); })) one.push_back(f);
            if (one.size() < cands.size()) return pick_overload(one, args, loc, what, name, obj_first, copy_init);
        }
    }
    if (!friend_tmpls_.empty() && cands.size() > 1
        && any_of(cands, [&](Func* f) { return f->inst_of && friend_tmpls_.contains(f->inst_of); })) {
        auto decl_only = [](const TemplateDef* t) { return t->fwd_decl && !t->def; };
        auto twin = [&](Func* f) {
            bool fr = f->inst_of && friend_tmpls_.contains(f->inst_of);
            return f->inst_of && (!fr || decl_only(f->inst_of)) && any_of(cands, [&](Func* g) {
                       return g != f && g->inst_of && friend_tmpls_.contains(g->inst_of) != fr
                           && (fr || !decl_only(g->inst_of)) && g->inst_of->name == f->inst_of->name
                           && same_signature(g->ty, f->ty);
                   });
        };
        if (any_of(cands, twin)) {
            Vec<Func*> one = cands;
            erase_if(one, twin);
            return pick_overload(one, args, loc, what, name, obj_first, copy_init);
        }
    }
    bool prefer_user = exchange(prefer_user_, false);
    if (cands.size() == 1 && !prefer_user) {
        Func* f = cands[0];
        if (!sole_viable(f, args, what, obj_first)) return pick_ranked(cands, nullptr, args, loc, what, name, obj_first, copy_init);
        if ((!deleted_fns_.empty() || deleted_templates_) && !in_deleted_check_)
            deleted_overload_check(cands, f, args, loc, what, obj_first, copy_init);
        return f;
    }
    if (!in_runtime() && (prefer_user || any_of(cands, [](Func* f) { return f->hides_rt; }))
        && !(name && interner().name(name).starts_with("operator"))) {
        Vec<Func*> user;
        for (Func* f : cands)
            if (!f->runtime) user.push_back(f);
#if FTLC_CUDA
        const bool std_too = math_header() && std_math_name(interner().name(name)) && std_hypot3(name);
        auto of_c = [](const Func* f) {
            return f->c_runtime && f->ty->base->is_arith() && !f->ty->params.empty()
                && std::ranges::all_of(f->ty->params, [](const Type* t) { return t->is_arith(); });
        };
        const Vec<Func*> own = user;
        auto beside = [&](auto wanted) {
            user = own;
            for (Func* f : cands) {
                auto same = [&](const Func* g) { return same_signature(g->ty, f->ty); };
                if (f->runtime && wanted(f) && std::ranges::none_of(user, same)) user.push_back(f);
            }
        };
        Func* ranked = nullptr;
        auto rank = [&](const Vec<Func*>& from, const char* what) {
            return softly([&] {
                ranked = pick_ranked(from, nullptr, args, SrcLoc{}, what, name, obj_first, copy_init);
                return ranked != nullptr;
            });
        };
        if (!own.empty() && !prefer_user && (std_too || math_included())) {
            beside([&](const Func* f) { return std_too || of_c(f); });
            if (std_too && !rank(user, "function")) beside(of_c);
        }
#else

#endif
        if (user.size() < cands.size())
#if FTLC_CUDA
            if (Func* f = pick_overload(user, args, loc, nullptr, name, obj_first, copy_init)) {
                bool exact = f->ty->params.size() == f->hidden + args.size() && !f->ty->variadic;
                for (usize i = 0; i < args.size() && exact; ++i) {
                    Type* p = f->ty->params[f->hidden + i];
                    const ConvSeq to = conv_seq(f, p, args[i], false);
                    exact = to.kind == ConvSeq::Standard && to.rank == ConvSeq::Exact
                        && same_type_cv(Types::unqual(unref(p)), Types::unqual(unref(args[i]->ty)));
                }
                if (exact || obj_first || !std_visible(name) || program_first(name, args)) return f;
                ranked = nullptr;
                rank(cands, nullptr);
                return ranked && ranked->runtime ? ranked : f;
            }
#else
            if (Func* f = pick_overload(user, args, loc, nullptr, name, obj_first, copy_init)) return f;
#endif
    }
    String mkey;
    Vec<Func*> narrowed;
    bool narrow = cands.size() >= 16 && narrow_by_class(cands, args, narrowed);
    const Vec<Func*>& near = narrow ? narrowed : cands;
    if (near.size() < 16 || in_deleted_check_ || block_fn_decl_ || !block_defaults_.empty()
        || !pick_memo_key(near, args, what, obj_first, copy_init, mkey))
        return pick_ranked(cands, narrow ? &narrowed : nullptr, args, loc, what, name, obj_first, copy_init);
    auto it = pick_memo_.find(mkey);
    bool seen = it != pick_memo_.end();
    if (seen && it->second.revision >= (it->second.scalar ? defaults_changed_ : overload_revision_)) {
        Func* best = it->second.best;
        if (verify_memos()) [[unlikely]] {
            Vec<Expr*> again = args;
            if (pick_ranked(cands, narrow ? &narrowed : nullptr, again, loc, what, name, obj_first, copy_init) != best)
                fatal(loc, "internal: stale overload resolution memo");
        }
        if (!deleted_fns_.empty() || deleted_templates_)
            deleted_overload_check(cands, best, args, loc, what == op_what ? nullptr : what, obj_first, copy_init);
        return best;
    }
    u32 access_before = access_asked_;
    int diags_before = diag_errors() + diag_warnings();
    u64 revision = overload_revision_;
    bool scalar = seen && !obj_first && !copy_init
        && std::ranges::all_of(args, [](Expr* a) { return a->ty->is_arith() && !a->ty->mem_of; })
        && std::ranges::all_of(near, [](Func* f) {
               return !f->cls && !f->runtime && !f->hidden && !f->inst_of && !f->tmpl_inst && !f->req_pos
                   && std::ranges::all_of(f->ty->params, [](Type* p) {
                          return !p->mem_of && (p->is_arith() || p->kind == TypeKind::Ptr);
                      });
           });
    Func* best = pick_ranked(cands, narrow ? &narrowed : nullptr, args, loc, what, name, obj_first, copy_init);
    if (best && access_asked_ == access_before && diag_errors() + diag_warnings() == diags_before && revision == overload_revision_)
        pick_memo_[std::move(mkey)] = {best, revision, scalar};
    return best;
}

bool Parser::pick_memo_key(const Vec<Func*>& cands, const Vec<Expr*>& args, const char* what, bool obj_first,
                           bool copy_init, String& key) {
    if (conv_ctor_depth_) return false;
    key.reserve((cands.size() + 2 * args.size() + 1) * sizeof(u64));
    u64 head = u64{what != nullptr} | u64{what == op_what} << 1 | u64{obj_first} << 2 | u64{copy_init} << 3
        | u64{in_runtime()} << 4 | u64{decltype_depth_ != 0} << 5 | u64{args.size()} << 8;
    key.append(reinterpret_cast<const char*>(&head), sizeof head);
    for (Expr* a : args) {
        if (!a || a->kind == ExprKind::InitList || a->kind == ExprKind::FuncRef || a->kind == ExprKind::Str
            || a->kind == ExprKind::Desig || a->kind == ExprKind::Comma)
            return false;
        Type* t = unref(a->ty);
        if (t->is_struct() ? !t->sd || t->sd->lazy || !t->sd->complete
                           : !(t->is_ptr() || t->is_arith()) || t->nullp || t->mem_of)
            return false;
        u64 v[2] = {reinterpret_cast<uptr>(a->ty),
                    u64{is_rvalue(a)} | u64{a->xvalue} << 1 | u64{a->is_lvalue()} << 2 | u64{plain_rvalue(a)} << 3
                        | u64{arg_obj_cv(a)} << 8 | u64{obj_const(a)} << 16 | u64{obj_vol(a)} << 17
                        | u64{a->var != nullptr} << 18 | u64{zero_literal(a)} << 19 | u64{a->bit_width != 0} << 20
                        | u64{t->is_ptr() && points_to_const(a)} << 21 | u64(a->kind) << 24};
        key.append(reinterpret_cast<const char*>(v), sizeof v);
    }
    key.append(reinterpret_cast<const char*>(cands.data()), cands.size() * sizeof(Func*));
    return true;
}

bool Parser::narrow_by_class(const Vec<Func*>& cands, const Vec<Expr*>& args, Vec<Func*>& out) {
    if (!cxx()) return false;
    static Type any_tag;
    Type* any = &any_tag;
    Type* given[2] = {};
    for (usize i = 0; i < 2 && i < args.size(); ++i) {
        if (args[i]->kind == ExprKind::InitList || args[i]->kind == ExprKind::Desig) continue;
        Type* a = unref(args[i]->ty);
        if (a->is_struct() ? lacks_conversions(a) && !is_rt_scalar(a) : a->is_arith() || (a->is_ptr() && !a->nullp && !a->mem_of))
            given[i] = a;
    }
    if (!given[0] && !given[1]) return false;
    auto to_class = [](const Type* t) { return t->is_ptr() && !t->nullp && !t->mem_of && t->base->is_class(); };
    auto closed_param = [&](Func* f, usize i) {
        usize at = sret_count(f) + i;
        Type* p = f->ty->params.size() > at && !(i ? f->is_static && f->cls : has_this(f)) ? f->ty->params[at] : nullptr;
        Type* c = p && !p->mem_of && !p->nullp ? unref(p) : nullptr;
        if (c && !f->runtime && (c->is_enum || to_class(c))) return Types::unqual(c);
        const MethodIndex* bits = c && c->is_class() ? conversion_bits(c->sd) : nullptr;
        return bits && bits->closed && !is_rt_scalar(c) && !is_function_wrapper(c) ? c : any;
    };
    auto takes = [&](Func* f, usize i) {
        Type *a = given[i], *&c = f->arg_class[i];
        if (!a) return true;
        if (!c) c = closed_param(f, i);
        if (c == any || (ctor_defaults_changed_ && c->is_struct() && (!c->sd->method_index || c->sd->method_index->ctor_defaults_changed))) return true;
        if (c->is_enum) return Types::unqual(a) == c;
        if (c->is_ptr())
            return a->is_arith()
                || (a->is_ptr() && (!to_class(a) || a->base->sd->lazy || !a->base->sd->complete || a->base->sd == c->base->sd
                                    || is_base_of(c->base, a->base, nullptr)));
        if (!a->is_struct()) return !c->sd->user_class;
        return c->sd == a->sd || (!a->sd->bases.empty() && is_base_of(c, a, nullptr))
            || (!i && f->is_static && f->cls && (a->sd == f->cls->sd || is_base_of(f->cls, a, nullptr)));
    };
    for (Func* f : cands)
        if (takes(f, 0) && takes(f, 1)) out.push_back(f);
    return true;
}

void Parser::ambiguous_conversion(Func* best, const Vec<Expr*>& args, usize i, usize skip, SrcLoc loc) {
    Type* to = best->ty->params[sret_count(best) + i - (skip ? 1 : 0)];
    fatal(i < args.size() && args[i]->loc.line ? args[i]->loc : loc, "conversion from '{}' to '{}' is ambiguous",
          Types::display(args[i]->ty),
          Types::display(to->kind == TypeKind::Ref && to->copy_in ? to->base : to));
}

void Parser::no_match_error(const Vec<Func*>& cands, Vec<Expr*>& args, SrcLoc loc, const char* what, u32 name,
                            Func* dropped, usize dropped_skip, usize dropped_arg) {
    if (diag_quiet()) fatal(loc, "no matching {}", what);
    if (dropped) const_drop_error(dropped, args, dropped_skip, dropped_arg, loc);
    if (desig_miss_.e) field_index(desig_miss_.cls, u32(desig_miss_.e->ival), desig_miss_.e->loc);
    if (conv_ctx_.e && args.size() == 2 && args[1] == conv_ctx_.e && std::strcmp(what, "constructor") == 0)
        conversion_error(args[1], args[0]->ty);
    StringView n = interner().name(name);
    String arg_tys, cls;
    bool ctor = std::strcmp(what, "constructor") == 0 && !args.empty();
    bool explained = false;
    if (ctor) {
        cls = Types::display(args[0]->ty);
        n = cls;
        if (args.size() == 2) {
            String from = display_canonical(args[1]->ty), to = display_canonical(args[0]->ty);
            diag_type_diff(from.c_str(), to.c_str());
            explained = from != to && std::all_of(cands.begin(), cands.end(), [](Func* f) { return f->runtime; });
        }
    }
    bool member = ctor || std::strcmp(what, "member function") == 0;
    for (usize i = member ? 1 : 0; i < args.size(); ++i)
        arg_tys += (arg_tys.empty() ? "" : ", ") + arg_type_name(args[i]);
    diag_kind(DiagKind::NoMatchingCall);
    diag_candidates(cands);
    for (usize i = member ? 1 : 0; i < args.size(); ++i) diag_entity(DiagEntity::Type, args[i]->ty);
    SrcLoc at = loc;
    String targs_txt;
    if (StringView ln, nm = interner().name(name); !ctor && loc.line && loc.col && diag_source_line(loc.line, &ln)
        && !nm.empty() && loc.col <= ln.size()) {
        if (usize c = nm.rfind("::"); c != StringView::npos) nm.remove_prefix(c + 2);
        usize i = loc.col - 1, k = StringView::npos;
        if (ln.substr(i, nm.size()) == nm) k = i;
        else if (ln[i] == '.' || ln.substr(i, 2) == "->") {
            usize j = i + (ln[i] == '.' ? 1 : 2);
            while (j < ln.size() && ln[j] == ' ') ++j;
            if (ln.substr(j, nm.size()) == nm) k = j;
        } else if (ln[i] == '(') {
            usize j = i;
            while (j > 0 && ln[j - 1] == ' ') --j;
            if (j >= nm.size() && ln.substr(j - nm.size(), nm.size()) == nm) k = j - nm.size();
        }
        if (k != StringView::npos) {
            at.col = u32(k + 1);
            diag_span(at, u32(nm.size()));
            for (usize j = k + nm.size(), d = 0, p = 0; j < ln.size() && ln[k + nm.size()] == '<'; ++j)
                if (p += ln[j] == '(' || ln[j] == '[' || ln[j] == '{' ? 1 : ln[j] == ')' || ln[j] == ']' || ln[j] == '}' ? -1 : 0;
                    p == 0 && (d += ln[j] == '<' ? 1 : ln[j] == '>' ? -1 : 0) == 0) {
                    targs_txt = ln.substr(k + nm.size(), j + 1 - k - nm.size());
                    break;
                }
        }
    }
    if (!sfinae_ && !explained && explain_candidates(cands, args, what, name)) {
        usize given = args.size() - (member && !args.empty() ? 1 : 0);
        String who = member && !ctor && !args.empty() && args[0]->ty
            ? display_canonical(args[0]->ty->kind == TypeKind::Ptr ? args[0]->ty->base : args[0]->ty) + "::"
                + String(interner().name(name))
            : String(n);
        diag_label("called with ({})", arg_tys);
        if (ctor)
            fatal(at, "no matching constructor for initialization of '%.*s' (none takes %zu argument%s)", int(n.size()),
                  n.data(), given, given == 1 ? "" : "s");
        fatal(at, "no overload of '%s' takes %zu argument%s", who.c_str(), given, given == 1 ? "" : "s");
    }
    fatal(at, "no matching {} for call to '{}{}({})'", what, n, targs_txt, arg_tys);
}

bool Parser::sole_viable(Func* f, const Vec<Expr*>& args, const char* what, bool obj_first) {
    if ((f->req_pos && !deferred_constraints_.empty()) || what == op_what) return false;
    usize first = sret_count(f);
    const auto& ps = f->ty->params;
    usize visible = ps.size() - first, skip = 0;
    if (f->is_static && f->cls && !f->xobj && !args.empty() && !hidden_friend(f) && (args.size() > visible || obj_first)
        && args[0]->ty->is_struct())
        skip = args[0]->ty->sd == f->cls->sd || is_base_of(f->cls, args[0]->ty, nullptr);
    usize n = args.size() - skip, self = has_this(f) ? 1 : 0;
    if (n > visible && !f->ty->variadic) return false;
    for (usize i = n; i < visible; ++i)
        if (i < self || i - self >= f->defaults.size() || !f->defaults[i - self]) return false;
    for (usize i = 0; i < n && i < visible; ++i) {
        ConvSeq q = conv_seq(f, ps[first + i], args[i + skip], i < self, false, false);
        if (!q.viable() || (q.kind == ConvSeq::Ellipsis && !in_runtime())) return false;
    }
    return true;
}

Func* Parser::pick_ranked(const Vec<Func*>& cands, Vec<Func*>* narrowed, Vec<Expr*>& args, SrcLoc loc, const char* what,
                          u32 name, bool obj_first, bool copy_init) {
    obj_first = obj_first || what == op_what;
    Func* best = nullptr;
    Func* dropped = nullptr;
    usize dropped_arg = 0, dropped_skip = 0;
    bool rank = cands.size() > 1;
    Scratch<IcsCand> viable_buf(ics_scratch_);
    Vec<IcsCand>& viables = viable_buf.v;
    SmallVec<ConvSeq, 4> seqs;
    Optional<UnorderedMap<u64, ConvSeq>> ranked;
    auto arg_seq = [&](Func* f, usize j, Type* p) {
        if (cands.size() < 8 || j >= 128) return conv_seq(f, p, args[j], false);
        bool by_ref = p->kind == TypeKind::Ref && !p->mem_of && !p->cv && !p->nullp && !p->vol && !p->const_pointee && !p->ntv;
        u64 flags = by_ref ? 1 | p->copy_in << 1 | p->rref << 2 | u64{p->pcv} << 3 : 0;
        u64 key = (reinterpret_cast<uintptr_t>(by_ref ? p->base : p) >> 3) << 20 | flags << 8 | j << 1;
        auto [it, fresh] = (ranked ? *ranked : ranked.emplace()).try_emplace(key);
        if (fresh) it->second = conv_seq(f, p, args[j], false);
        return it->second;
    };
    auto object_of = [&, last = static_cast<Type*>(nullptr), yes = false](Type* c) mutable {
        if (c != last) last = c, yes = args[0]->ty->sd == c->sd || is_base_of(c, args[0]->ty, nullptr);
        return yes;
    };
    const Vec<Func*>* list = narrowed ? narrowed : &cands;
scan:
    for (Func* f : *list) {
        if (f->req_pos && !deferred_constraints_.empty() && !deferred_constraint_holds(f)) [[unlikely]]
            continue;
        usize first = sret_count(f);
        const auto& ps = f->ty->params;
        usize visible = ps.size() - first;
        bool obj_only = f->is_static && f->cls && !f->xobj && !hidden_friend(f);
        usize skip = obj_only && !args.empty() && (args.size() > visible || obj_first) && args[0]->ty->is_struct()
                && object_of(f->cls)
            ? 1
            : 0;
        usize n = args.size() - skip;
        if (n > visible && !f->ty->variadic) continue;
        if (n < visible) {
            usize declared_first = has_this(f) ? 1 : 0;
            bool ok = true;
            for (usize i = n; i < visible; ++i) {
                usize di = i - declared_first;
                if (i < declared_first || di >= f->defaults.size() || !f->defaults[di]) ok = false;
            }
            if (!ok) continue;
        }
        seqs.clear();
        if (rank && skip) {
            ConvSeq o;
            o.kind = ConvSeq::Standard, o.implicit_obj = true;
            seqs.push_back(o);
        }
        if (usize d = rank || what == op_what ? const_dropped(f, args, skip) : 0) {
            if (!dropped) dropped = f, dropped_arg = d, dropped_skip = skip;
            continue;
        }
        bool viable = true;
        for (usize i = 0; i < n && viable; ++i) {
            bool obj = i == 0 && has_this(f);
            if (!rank) {
                ConvSeq q = i < visible ? conv_seq(f, ps[first + i], args[i + skip], obj, false, false) : ConvSeq{};
                viable = i >= visible || (q.viable() && (q.kind != ConvSeq::Ellipsis || (in_runtime() && what != op_what)));
                continue;
            }
            ConvSeq& q = seqs.emplace_back();
#if FTLC_CUDA
            if (i >= visible) q.kind = void_arg(args[i + skip]) ? ConvSeq::Bad : ConvSeq::Ellipsis;
#else
            if (i >= visible) q.kind = ConvSeq::Ellipsis;
#endif
            else q = obj ? conv_seq(f, ps[first + i], args[i + skip], true) : arg_seq(f, i + skip, ps[first + i]);
            viable = q.viable();
            if (!viable && i == 0 && has_this(f) && !dropped && object_cv_dropped(f, args[skip]))
                dropped = f, dropped_arg = 1, dropped_skip = skip;
        }
        if (!viable) continue;
        if (!rank) {
            best = f;
            break;
        }
        viables.push_back(IcsCand{f, skip, seqs});
    }
    if (list != &cands && ((viables.empty() && what && what != op_what) || verify_memos())) {
        narrowed->clear();
        for (const IcsCand& v : viables) narrowed->push_back(v.f);
        viables.clear(), best = dropped = nullptr, list = &cands;
        goto scan;
    }
    if (list == &cands && narrowed && !std::ranges::equal(viables, *narrowed, {}, &IcsCand::f)) [[unlikely]]
        fatal(loc, "internal: narrow_by_class");
    if (!viables.empty()) {
        usize w = 0;
        SmallVec<i8, 8> vs_w;
        vs_w.push_back(0);
        for (usize i = 1; i < viables.size(); ++i) {
            int o = better_candidate(viables[i], viables[w]);
            vs_w.push_back(i8(o));
            if (o > 0) w = i;
        }
        best = viables[w].f;
        if (what)
            for (usize i = 0; i < viables[w].seqs.size(); ++i)
                if (viables[w].seqs[i].kind == ConvSeq::Ambiguous)
                    ambiguous_conversion(best, args, i, viables[w].skip, loc);
        auto lenient = [&](Func* x, Func* y) {
            bool unordered = true;
            return what == op_what
                && ((x->runtime && y->runtime)
                    || (x->inst_of && y->inst_of && has_this(x) != has_this(y)
                        && (!x->inst_of->constraints() || !y->inst_of->constraints()
                            || constraint_cmp(x, y, &unordered) != 0 || unordered)));
        };
        for (usize i = 0; i < viables.size() && what; ++i)
            if (viables[i].f != viables[w].f && !lenient(viables[i].f, viables[w].f)
                && (i > w ? vs_w[i] >= 0 : better_candidate(viables[w], viables[i]) <= 0)
                && !unordered_templates(viables[i], viables[w])) {
                StringView n = interner().name(name);
                if ((!deleted_fns_.empty() || deleted_templates_) && !in_deleted_check_)
                    deleted_overload_check(cands, best, args, loc, what == op_what ? nullptr : what, obj_first, copy_init);
                if (!diag_quiet()) explain_tie(viables[w], viables[i], args);
                if (what == op_what) amb_op_fns_[0] = viables[w].f, amb_op_fns_[1] = viables[i].f;
                fatal(loc, "call to '{}' is ambiguous", n);
            }
    }
    if (!best && what && what != op_what)
        no_match_error(cands, args, loc, what, name, dropped, dropped_skip, dropped_arg);
    if (best && (!deleted_fns_.empty() || deleted_templates_) && !in_deleted_check_)
        deleted_overload_check(cands, best, args, loc, what == op_what ? nullptr : what, obj_first, copy_init);
    return best;
}

bool Parser::deleted_instance(Func* f) {
    if (!deleted_templates_) return false;
    if (deleted_specs_.contains(f)) return true;
    TemplateDef* t = f->inst_of;
    if (!t) return false;
    if (t->deleted) {
        if (kept_specs_.contains(f)) return false;
        for (const auto& [key, inst] : t->func_inst)
            if (inst == f) return none_of(t->member_specs, [&](const auto& sp) { return sp.first == key; });
        return true;
    }
    auto ds = deleted_member_specs_.find(t);
    if (ds == deleted_member_specs_.end()) return false;
    for (const auto& [key, inst] : t->func_inst)
        if (inst == f)
            for (const auto& [spec, reason] : ds->second)
                if (key == spec) {
                    if (reason) delete_reasons_[f] = reason;
                    return true;
                }
    return false;
}

Expr* Parser::soft_error(SrcLoc loc, const char* msg) {
    if (sfinae_fails()) return int_lit(0, int_type, loc);
    fatal(loc, "{}", msg);
}

String Parser::deleted_special_reason(Type* t, u8 bit) {
    if (deleted_special_reasons_.empty() || !t->is_struct()) return {};
    Func* match = nullptr;
    for (auto [f, k] : deleted_special_reasons_)
        if (k == bit && f->cls->sd == t->sd) {
            if (match && match != f) return {};
            match = f;
        }
    return match ? ": " + lx_.strings[delete_reasons_.at(match) - 1] : String();
}

void Parser::deleted_call(Func* f, SrcLoc loc, const char* what) {
    diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Func, f}});
    bool member_spec = f->inst_of && f->cls;
    if (!diag_quiet() && !f->runtime && f->loc.line && !member_spec) diag_secondary(f->loc, 0, "declared deleted here");
    auto reason = delete_reasons_.find(f);
    if (reason == delete_reasons_.end() && f->inst_of && !deleted_specs_.contains(f))
        reason = delete_reasons_.find(f->inst_of);
    if (reason != delete_reasons_.end())
        fatal(loc, "call to deleted {} '{}': {}", what ? what : "function", Types::signature(f, true),
              lx_.strings[reason->second - 1]);
    fatal(loc, "call to deleted {} '{}'", what ? what : "function", Types::signature(f, true));
}

Func* Parser::deleted_repick(const Vec<Func*>& fs, const Vec<Expr*>& args, SrcLoc loc, const char* what, u32 name,
                             bool obj_first, bool* ok) {
    Func* g = nullptr;
    *ok = softly([&] {
        Vec<Expr*> again = args;
        in_deleted_check_ = true;
        g = pick_overload(fs, again, loc, what, name, obj_first);
        return true;
    });
    in_deleted_check_ = false;
    return g;
}

void Parser::deleted_member_check(Type* cls, u32 name, const Vec<Expr*>* operands, SrcLoc loc) {
    auto it = deleted_fns_.find(name);
    if (it == deleted_fns_.end() || !cls->is_struct() || in_deleted_check_) return;
    Vec<Func*> found;
    for (Func* d : it->second) {
        if (!d->cls || !(d->cls->sd == cls->sd || is_base_of(d->cls, cls, nullptr))) continue;
        if (!found.empty() && found[0]->cls->sd != d->cls->sd) {
            if (is_base_of(d->cls, found[0]->cls, nullptr)) continue;
            if (is_base_of(found[0]->cls, d->cls, nullptr)) found.clear();
        }
        found.push_back(d);
    }
    if (found.empty()) return;
    if (!operands) deleted_call(found[0], loc, "member function");
    bool ok;
    Func* g = deleted_repick(found, *operands, loc, "member function", name, false, &ok);
    if (ok && g) deleted_call(g, loc, "member function");
    String n(interner().name(name));
    fatal(loc, "no matching member function for call to '{}' (every '{}' in '{}' is deleted)", n, n,
          Types::display(Types::unqual(cls)));
}

void Parser::deleted_overload_check(const Vec<Func*>& cands, Func* best, const Vec<Expr*>& args, SrcLoc loc,
                                    const char* what, bool obj_first, bool copy_init) {
    if (deleted_specs_.contains(best) || (best->inst_of != nullptr)) {
        if (deleted_instance(best)) deleted_call(best, loc, what);
        if (!best->inst_of) return;
    }
    auto it = deleted_fns_.find(best->cls ? best->method : best->inst_of ? best->inst_of->name : plain_name(best->name));
    if (it == deleted_fns_.end()) return;
    Vec<Func*> all;
    auto arg_ns = [&](u32 ns) {
        for (Expr* x : args)
            if (Type* t = unref(x->ty); best->inst_of && t->is_class() && t->sd && !t->sd->outer && t->sd->ns == ns) return true;
        return false;
    };
    Vec<Func*> near;
    bool narrow = it->second.size() >= 16 && narrow_by_class(it->second, args, near);
    for (Func* d : narrow ? near : it->second)
        if (d->cls == best->cls ? d->cls || d->ns == best->ns || arg_ns(d->ns)
                                : d->cls && (any_of(cands, [&](Func* c) { return c->cls == d->cls; })
                                             || (best->cls && contains(d->cls->sd->using_members, d->method)
                                                 && is_base_of(best->cls, d->cls, nullptr))))
            all.push_back(d);
    if (has_this(best) && !args.empty() && any_of(all, [](Func* d) { return d->ref_qual; })) {
        if (args[0]->ty->is_ptr()) erase_if(all, [](Func* d) { return d->ref_qual == 2; });
        else {
            Vec<Func*> both = all;
            both.insert(both.end(), cands.begin(), cands.end());
            Vec<Func*> kept = ref_qual_viable(both, args[0], nullptr);
            erase_if(all, [&](Func* d) { return !contains(kept, d); });
        }
    }
    if (has_this(best) && !args.empty() && !args[0]->ty->is_ptr() && obj_const(args[0]))
        erase_if(all, [](Func* d) { return !d->const_method; });
    if (copy_init) erase_if(all, [](Func* d) { return d->is_explicit; });
    usize n = all.size();
    if (!n) return;
    all.insert(all.end(), cands.begin(), cands.end());
    bool ok;
    Func* g = deleted_repick(all, args, loc, what ? what : "function", it->first, obj_first, &ok);
    if (!ok) {
        deleted_op_fn_ = nullptr;
        StringView nm = interner().name(it->first);
        fatal(loc, "call to '{}' is ambiguous", nm);
    }
    if (std::find(all.begin(), all.begin() + n, g) != all.begin() + n) {
        deleted_op_fn_ = g;
        deleted_call(g, loc, what);
    }
}

void Parser::deleted_operator_check(u32 sym, const Vec<Expr*>& operands, SrcLoc loc) {
    auto it = deleted_fns_.find(sym);
    if (it == deleted_fns_.end() || in_deleted_check_) return;
    Type* o0 = unref(operands[0]->ty);
    const Vec<u32>& adl = adl_set(operands).nss;
    Vec<Func*> found, near;
    bool narrow = it->second.size() >= 16 && narrow_by_class(it->second, operands, near);
    for (Func* d : narrow ? near : it->second)
        if (d->cls ? o0->is_struct() && (d->cls->sd == o0->sd || is_base_of(d->cls, o0, nullptr))
                   : ns_rank(d->ns) >= 0 || contains(adl, d->ns))
            found.push_back(d);
    erase_if(found, [&](Func* d) {
        usize p = sret_count(d);
        if (p + operands.size() > d->ty->params.size()) return false;
        for (usize i = 0; i < operands.size(); ++i)
            if (conv_seq(d, d->ty->params[p + i], operands[i], i == 0 && has_this(d)).kind == ConvSeq::Bad) return true;
        return false;
    });
    if (found.empty()) return;
    bool ok;
    Func* g = deleted_repick(found, operands, loc, op_what, sym, false, &ok);
    static const u32 sym_ne = interner().intern("operator!=");
    Expr* eq = nullptr;
    if (ok && g && sym == sym_ne && operands.size() == 2
        && softly([&] { return (eq = user_operator("operator==", operands, loc)) != nullptr; })
        && eq->kind == ExprKind::Call && eq->fn && Types::unqual(eq->ty)->kind == TypeKind::Bool
        && operands_better(eq->fn, g, operands[0], operands[1]))
        return;
    if (ok && g) {
        deleted_op_fn_ = g;
        deleted_call(g, loc);
    }
}

bool Parser::operands_better(Func* x, Func* y, Expr* l, Expr* r) {
    auto seq = [&](Func* f, usize i) {
        bool obj = f->cls && !f->is_static;
        usize pi = f->hidden + i - (obj ? 1 : 0);
        ConvSeq exact;
        exact.kind = ConvSeq::Standard;
        return i == 0 && obj ? exact : pi < f->ty->params.size() ? implicit_seq(i ? r : l, f->ty->params[pi]) : ConvSeq{};
    };
    int a = compare_ics(seq(x, 0), seq(y, 0)), b = compare_ics(seq(x, 1), seq(y, 1));
    return a >= 0 && b >= 0 && a + b > 0;
}

Expr* Parser::default_arg(Func* f, u32 pos, SrcLoc use) {
    SavedState st = save();
    SavedSite sv = enter_site(f->is_ctor ? Site::Ctor : Site::Call, st.pos_, use);
    push_floor_scope();
    cur_ns_ = f->ns;
    if (f->lazy && !f->lazy->bindings.empty()) bind_template_params(f->lazy->bindings);
    else if (auto it = lambda_dflt_bindings_.find(f); it != lambda_dflt_bindings_.end())
        bind_template_params(it->second);
    usize end = pos + (toks_[pos].kind == Tok::Minus);
    Tok lit = toks_[end].kind;
    end += lit == Tok::LBrace && toks_[end + 1].kind == Tok::RBrace;
    bool names_nothing = (lit == Tok::IntLit || lit == Tok::FloatLit || lit == Tok::CharLit || lit == Tok::KwTrue
                          || lit == Tok::KwFalse || lit == Tok::KwNullptr || toks_[end].kind == Tok::RBrace)
        && (toks_[end + 1].kind == Tok::Comma || toks_[end + 1].kind == Tok::RParen);
    bool keep = f->cls
        || (!block_defaults_out_ && any_of(block_defaults_, [&](const BlockDefaults& b) { return b.f == f; }));
    Type* lex = f->cls ? f->cls : keep ? nullptr : f->friend_of() ? f->friend_of() : f->hidden_in;
    while (lex && lex->sd->is_closure && lex->sd->closure_of && lex->sd->closure_of->cls) lex = lex->sd->closure_of->cls;
    if (lex) names_nothing ? class_scope_complete(lex) : enter_class_scope(lex);
    if (lex != f->cls && f->cls && !names_nothing)
        for (const StructDef::LocalName& n : f->cls->sd->local_names) declare(n.sym, EntryKind(n.kind), n.p, n.value, {});
    if (lex || !keep) cur_class_ = lex, this_var_ = nullptr;
    if (!keep) body_class_ = nullptr;
    Override sv_fr(friend_class_, keep ? friend_class_ : nullptr), sv_init(init_class_, keep ? init_class_ : nullptr);
    auto it = dflt_params_.find(pos);
    bool params_scope = it != dflt_params_.end() && !f->inst_of && !(f->lazy && !f->lazy->bindings.empty());
    if (params_scope) push_scope();
    for (usize i = 0; params_scope && i < it->second.size(); ++i) declare(it->second[i]->name, EntryKind::Var, it->second[i], 0, {});
    pos_ = pos;
    no_gt_ = false;
    Func* sv_daf = exchange(default_arg_fn_, f);
    Override unqualified(qualified_call_, false);
    Expr* e = is(Tok::LBrace) && cxx() ? initializer() : assignment();
    if (!is(Tok::Comma) && !is(Tok::RParen) && !is(Tok::Ellipsis))
        fatal(peek().loc(), "expected ',' or ')' but found '{}'", token_name(peek().kind));
    default_arg_fn_ = sv_daf;
    if (params_scope) pop_scope();
    pop_scope();
    restore(st);
    leave_site(sv);
    return e;
}

Func* Parser::tgmath_target(Func* f, const Vec<Expr*>& args) {
    StringView n = interner().name(f->name);
    int generic = tgmath_generic(n);
    if (!generic) return f;
    bool cplx_fn = generic == 2;
    bool cplx = false, ld = false, all_float = true;
    const auto& ps = f->ty->params;
    usize off = ps.size() > args.size() ? ps.size() - args.size() : 0;
    bool generic_arg = false;
    for (usize i = 0; i < args.size() && i + off < ps.size(); ++i) {
        Type* p = ps[i + off]->kind == TypeKind::Ref && ps[i + off]->base ? ps[i + off]->base : ps[i + off];
        if (p->kind != TypeKind::Double && !is_cplx(p)) continue;
        generic_arg = true;
        Type* t = args[i]->ty;
        if (is_cplx(t)) cplx = true;
        if (is_ld(t) || t == ldouble_type) ld = true;
        if (t->kind != TypeKind::Float && !is_cplx_f(t) && !(is_sf(t) && t->size == 2)) all_float = false;
    }
    if (!generic_arg) return f;
    String target(n);
    if (cplx && cplx_fn) target = "c" + (target[0] == 'f' ? target.substr(1) : target);
    if (ld) target += 'l';
    else if (all_float) target += 'f';
    Func* g = target == n ? nullptr : runtime_func(target);
    if (!g) return f;
    use(g);
    return g;
}

Func* Parser::x87_math_target(Func* f, const Vec<Expr*>& args) {
    auto layer = [&](StringView name) {
        String target("__ftl_x87_");
        target += name;
        return rt(target);
    };
    //@names-reported
    static constexpr const char* bit_names[] = {"frexpl",      "ldexpl", "scalbnl",    "scalblnl", "logbl",   "ilogbl",  "modfl",   "nextafterl",
                                                "nexttowardl", "rintl",  "nearbyintl", "lrintl",   "llrintl", "lroundl", "llroundl"};
    auto layer_name = [](StringView m) -> StringView {
        if (m == "scalbnl" || m == "scalblnl") return "ldexpl";
        if (m == "nexttowardl") return "nextafterl";
        if (m == "llrintl") return "lrintl";
        if (m == "llroundl") return "lroundl";
        return m;
    };
    //@end
    StringView n = interner().name(f->name);
    const auto& ps = f->ty->params;
    if (is_ld(f->ty->base) || (!ps.empty() && ps[0]->kind == TypeKind::Ref && ps[0]->base && is_ld(ps[0]->base))) {
        for (const char* m : {"sqrtl", "logl", "log2l", "log10l", "expl", "exp2l", "powl", "fabsl", "strtold", "nanl",
                              "sinl", "cosl", "tanl", "atanl", "atan2l", "fmodl", "truncl", "floorl", "ceill", "roundl",
                              "roundevenl", "log1pl", "expm1l", "asinl", "acosl", "sinhl", "coshl", "tanhl", "hypotl",
                              "cbrtl", "copysignl", "fmal", "lgammal", "tgammal", "erfl", "erfcl", "asinhl", "acoshl",
                              "atanhl", "exp10l", "remainderl", "remquol", "fdiml", "lgammal_r", "sincosl"})
            if (n == m) return layer(m);
        for (StringView m : bit_names)
            if (n == m) return layer(layer_name(m));
    }
    if (!args.empty() && is_ld(rvalue(args[0])->ty)) {
        for (const char* m : {"isfinite", "isinf", "isnan", "isnormal", "signbit", "issignaling"})
            if (n == m) return layer(m);
        if (n == "fpclassify") return layer(n);
    }
    if (args.size() == 2 && (is_ld(rvalue(args[0])->ty) || is_ld(rvalue(args[1])->ty)))
        for (const char* m : {"isgreater", "isgreaterequal", "isless", "islessequal", "islessgreater", "isunordered"})
            if (n == m) return layer(m);
    return f;
}

Expr* Parser::sf_math(Type* t, StringView base, const Vec<Expr*>& args, SrcLoc loc) {
    //@names-reported (parts of names)
    static constexpr struct { const char* name; u32 classes; } class_tests[] = {
        {"isnan", 1}, {"isinf", 2}, {"iszero", 4}, {"issubnormal", 8}, {"isnormal", 16}, {"isfinite", 28}};
    static constexpr struct { const char* name; u32 orders; } comparisons[] = {
        {"isgreater", 2}, {"isless", 4}, {"isgreaterequal", 3}, {"islessequal", 5}, {"islessgreater", 6}, {"isunordered", 64}};
    static constexpr struct { const char *name, *same; } aliases[] = {{"scalbn", "ldexp"}, {"scalbln", "ldexp"},
        {"llrint", "lrint"}, {"llround", "lround"}, {"abs", "fabs"}};
    //@end
    auto test = [&](u32 bits, const char* fn, const Vec<Expr*>& a) {
        Expr* r = bin(ExprKind::Shr, int_type, int_lit(bits, int_type), sf_call(t, fn, a, loc));
        r = bin(ExprKind::BitAnd, int_type, r, int_lit(1, int_type));
        return cxx() ? cast(r, bool_type) : r;
    };
    if (base == "isinf" && !cxx()) base = "isinf_sign";
    for (auto& c : class_tests)
        if (base == c.name && args.size() == 1) return test(c.classes, "fpclassify", {to_sf(args[0], t)});
    for (auto& c : comparisons)
        if (base == c.name && args.size() == 2) return test(c.orders, "cmp", {to_sf(args[0], t), to_sf(args[1], t)});
    if (base == "iseqsig" && args.size() == 2) return test(1, "cmps", {to_sf(args[0], t), to_sf(args[1], t)});
    if (base == "hypot" && args.size() == 3) return nullptr;
    String complex;
    if (tgmath() && tgmath_generic(base) == 2 && any_of(args, [&](Expr* a) { return is_cplx(a->ty); }))
        complex = "c" + String(base == "fabs" ? "abs" : base), base = complex;
    Func* d = runtime_func(base);
    StringView own = base;
    for (auto& a : aliases)
        if (base == a.name) own = a.same;
    if (Func* f = runtime_func(String(sf_prefix(t)) + String(own))) {
        if (f->ty->params.size() != args.size() + sret_count(f)) fatal(loc, "wrong number of arguments to '{}'", base);
        Expr* r = call_func(rt(interner().name(f->name)), args, loc);
        return d && r->ty->is_integer() ? cast(r, d->ty->base) : r;
    }
    if (t->size != 2 || !d || (!tgmath_generic(base) && !(base[0] == 'c' && tgmath_generic(base.substr(1))) && base != "cabs"))
        return nullptr;
    use(d);
    Vec<Expr*> wide = args;
    for (Expr*& a : wide)
        if (is_cplx(a->ty)) a = to_cplx(a, cplx_type(double_type));
        else if (is_sf(unref(a->ty))) a = cast(a, double_type);
    Expr* r = call_func(d, wide, loc);
    return is_cplx(r->ty) ? to_cplx(r, cplx_type(t)) : r->ty->is_float() ? to_sf(r, t) : r;
}

Type* Parser::sf_math_type(StringView name, const Vec<Expr*>& args) {
    if (none_of(args, [&](Expr* a) { Type* x = unref(a->ty); return is_sf(x) || is_cplx(x); })) return nullptr;
    if (args.size() > 3 || (!cxx() && !fp_class_name(name) && !tgmath())) return nullptr;
    Type* t = nullptr;
    for (Expr* a : args) {
        Type* x = Types::unqual(unref(a->ty));
        if (x->is_ptr()) continue;
        if (x->is_integer() && t && args.size() == 2 && (name == "ldexp" || name.starts_with("scalb"))) continue;
        if (x->is_integer()) x = double_type;
        if (tgmath() && is_cplx(x)) x = cplx_part(x);
        if (!x->is_float() && !is_sf(x)) return nullptr;
        t = t && float_rank(t) >= float_rank(x) ? t : x;
    }
    return t && is_sf(t) && !is_ld(t) ? t : nullptr;
}

Type* Parser::floatn_suffix(StringView& name) {
    char last = name.back();
    if ((last < '1' || last > '8') && last != 'x' && last != 'q' && last != 'b') return nullptr;
    //@names-reported (suffixes)
    static constexpr struct { StringView suffix; u32 sym; } types[] = {{"f16", S__Float16}, {"f128", S__Float128},
        {"f16b", S___bf16}, {"q", S___float128}, {"f32", S__Float32}, {"f64", S__Float64}, {"f32x", S__Float32x},
        {"f64x", S__Float64x}};
    //@end
    for (auto& [suffix, sym] : types)
        if (name.size() > suffix.size() && name.ends_with(suffix)) {
            name.remove_suffix(suffix.size());
            return floatn_type(sym);
        }
    return nullptr;
}

Expr* Parser::floatn_call(StringView name, SrcLoc loc) {
    bool builtin = name.starts_with("__builtin_");
    if (builtin) name.remove_prefix(10);
    bool reentrant = name.ends_with("_r");
    if (reentrant) name.remove_suffix(2);
    if (name.empty()) return nullptr;
    char last = name.back();
    Type* t = !builtin && (last == 'b' || last == 'q') ? nullptr : floatn_suffix(name);
    if (!t) return nullptr;
    if (peek(1).kind != Tok::LParen) {
        Func* f = runtime_func(is_sf(t) && !is_ld(t) ? String(sf_prefix(t)) + String(name) : String(name) + (last == '2' ? "f" : ""));
        return f && !builtin && (is_sf(t) || tgmath_generic(name)) ? next(), use(f), fn_ref(f, loc) : nullptr;
    }
    String base = String(name) + (reentrant ? "_r" : "");
    name = base;
    usize at = pos_;
    u32 sym = peek().sym;
    next();
    Vec<Expr*> a = parse_args();
    if (cxx() && !builtin && adl_adds_own(sym, a)) return pos_ = at, nullptr;
    if (name == "nan" || (builtin && is_inf_nan_name(name))) return inf_nan_const(name, t, a, loc);
    if (is_sf(t) && !is_ld(t)) {
        if (name == "strfrom" && a.size() == 4)
            return call_func(rt("__ftl_f128_strfrom"), {a[0], a[1], a[2], cast(a[3], sf_type(S___ftl_f128))}, loc);
        if (Expr* r = sf_math(t, name, a, loc)) return r;
    } else if (Func* f = tgmath_generic(name) || name == "modf" || name.starts_with("str")
                   ? runtime_func(String(name) + (last == '2' ? "f" : last == 'x' && is_ld(t) ? "l" : "")) : nullptr) {
        use(f);
        Expr* r = call_func(f, a, loc);
        return r->ty->is_integer() ? r : cast(r, t);
    }
    pos_ = at;
    return nullptr;
}

Expr* Parser::call_func(Func* f, Vec<Expr*> args, SrcLoc loc, bool obj_first) {
#if FTLC_CUDA
    if (Cuda::device() && f->extern_c && !f->body && !f->runtime) [[unlikely]]
        if (Func* g = device_library_target(f)) return cast(call_func(g, std::move(args), loc), f->ty->base);
#endif
    if (fold_wide() && !cxx() && f->c_runtime && !rt_folding_ && !in_runtime() && !unevaluated())
        if (Expr* e = rt_fold(f, args, loc)) return e;
    if (f->attrs & FnAttr::Deprecated) warn_deprecated_call(f, loc);
    if ((f->runtime || !format_attr_.empty()) && warn_on(Warn::Format) && !in_runtime() && !in_template_code())
        check_format_call(f, interner().name(f->name), args, loc);
    if (f->c_runtime && !f->cls) {
        StringView n = interner().name(f->name);
        if (n.starts_with("__builtin_ftl_vop") && !args.empty() && args[0]->kind != ExprKind::Int) {
            i64 enc;
            if (constant_int(args[0], &enc)) args[0] = int_lit(enc, long_type, args[0]->loc);
        }
        if (target_os_windows && !in_runtime() && (n == "fork" || n == "vfork"))
            warning(Warn::Deprecated, loc, "'{}' is not available on {}: it fails with ENOSYS; use posix_spawn",
                    String(n), target_name());
        if (n == "sprintf" || n == "snprintf" || n == "fprintf")
            if (Expr* e = sprintf_call(args, loc, n)) return e;
    }
    if (!deleted_convs_.empty() && deleted_convs_.contains(f)) deleted_call(f, loc, "conversion function");
    if (sf_used_)
        if (StringView n = interner().name(f->name); Type* t = f->c_runtime && !f->cls ? sf_math_type(n, args) : nullptr)
            if (Expr* r = sf_math(t, n, args, loc)) return r;
    if (tgmath_ && f->c_runtime && !args.empty() && tgmath()) f = tgmath_target(f, args);
#if FTLC_CUDA
    if (!x87_ld() && f->runtime && !f->cls && in_runtime())
        if (StringView n = interner().name(f->name), x87 = "__ftl_x87_"; n.starts_with(x87) && n.ends_with('l'))
            if (StringView of = n.substr(x87.size(), n.size() - x87.size() - 1);
                of == "copysign" || of == "nextafter" || of == "ldexp" || of == "frexp" || of == "modf") {
                f = rt(of == "ldexp" ? "ldexp" : of == "frexp" ? "frexp" : of == "modf" ? "modf" : of == "copysign" ? "copysign" : "nextafter");
                if (of == "modf" && args.size() == 2) args[1] = cast(args[1], ptr(double_type));
            }
#endif
    if (x87_ld() && f->runtime && !f->cls) {
        Func* g = x87_math_target(f, args);
        if (g != f && f->ty->base->is_integer() && !same_type(g->ty->base, f->ty->base))
            return cast(call_func(g, std::move(args), loc, obj_first), f->ty->base);
        f = g;
    }
    if (!cxx() && f->c_runtime && args.size() == 1 && !in_runtime()) {
        StringView n = interner().name(f->name);
        if (n == "isinf") f = rt(HookId::rt_isinf_sign);
        else if (n == "__ftl_x87_isinf") f = rt(HookId::rt_x87_isinf_sign);
    }
    if (f->c_runtime && args.size() == 1
        && unref(args[0]->ty)->kind == TypeKind::Float) {
        StringView n = interner().name(f->name);
        if (n == "isnormal") f = rt(HookId::rt_isnormalf);
        else if (n == "fpclassify") f = rt(HookId::rt_fpclassifyf);
        else if (n == "issubnormal") f = rt(HookId::rt_issubnormalf);
        else if (n == "issignaling") f = rt("__ftl_issignalingf");
    }
    if (f->runtime && args.size() == 6 && interner().name(f->name) == "__builtin_fpclassify") {
        const Type* xt = rvalue(args[5])->ty;
        if (xt->kind == TypeKind::Float) f = rt("__ftl_fpclassify6f");
        else if (is_ld(xt)) f = rt("__ftl_x87_fpclassify6");
        else if (is_sf(xt)) f = rt("__ftl_fpclassify6"), args[5] = sf_call(xt, "fpclassify", {rvalue(args[5])}, loc);
    }
    if (f->runtime && args.size() == 1 && is_sf(rvalue(args[0])->ty)
        && interner().name(f->name) == "__builtin_isinf_sign") {
        if (Type* t = rvalue(args[0])->ty; !is_ld(t)) return sf_call(t, "isinf_sign", std::move(args), loc);
        f = rt(HookId::rt_x87_isinf_sign);
    }
    if (!decltype_depth_) complete_grown(f->ty->base);
    if (!f->ty->params.empty() && !decltype_depth_) complete_grown(f->ty->params[0]);
    deduce_ret_now(f);
    const auto& ps = f->ty->params;
    usize sret = sret_count(f);
    Expr* obj_side = nullptr;
    bool drop_obj = !has_this(f) && f->is_static && !f->xobj && f->cls && !hidden_friend(f) && !args.empty()
        && args[0]->ty->is_class()
        && ((args.size() + sret > ps.size() && !f->ty->variadic)
            || ((args[0]->ty->sd == f->cls->sd || is_base_of(f->cls, args[0]->ty, nullptr))
                && (obj_first || args.size() + sret > ps.size())));
    if (f->runtime && has_this(f) && !f->const_method && !drop_obj && !args.empty() && f->cls && cxx()
        && check_lib_const_call(f, args[0], loc, !sfinae_)) {
        sfinae_fail_ = true;
        return int_lit(0, int_type, loc);
    }
    for (usize i = has_this(f) ? 1 : 0, sk = drop_obj ? 1 : 0; i + sk < args.size() && sret + i < ps.size(); ++i)
        if (args[i + sk]->kind == ExprKind::InitList)
            if (Expr* x = list_ref_elem(ps[sret + i], args[i + sk])) args[i + sk] = x;
    if (usize d = const_dropped(f, args, drop_obj ? 1 : 0)) {
        if (sfinae_fails()) return int_lit(0, int_type, loc);
        const_drop_error(f, args, drop_obj ? 1 : 0, d, loc);
    }
    if (usize d = rvalue_for_lvalue_ref(f, args, drop_obj ? 1 : 0)) {
        if (sfinae_fails()) return int_lit(0, int_type, loc);
        const Expr* x = args[d - 1 + (drop_obj ? 1 : 0)];
        if (!diag_quiet()) diag_note_at(f->loc, "candidate '{}'", candidate_sig(f));
        fatal(x->loc.line ? x->loc : loc, "cannot bind non-const lvalue reference of type '{}' to {} of type '{}'",
              Types::display(f->ty->params[sret_count(f) + d - 1]), x->bit_width ? "a bit-field" : "an rvalue",
              Types::display(x->ty));
    }
    if (cxx() && !f->runtime)
        for (usize i = has_this(f) ? 1 : 0, sk = drop_obj ? 1 : 0; i + sk < args.size() && sret + i < ps.size(); ++i) {
            const Type* p = ps[sret + i];
            Expr* x = args[i + sk];
            if (p->kind != TypeKind::Ref || !p->rref || p->copy_in || !x->ty->is_scalar() || is_rvalue(x)
                || !same_type(Types::unqual(x->ty), Types::unqual(p->base)))
                continue;
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            if (!diag_quiet()) diag_note_at(f->loc, "candidate '{}'", candidate_sig(f));
            fatal(x->loc.line ? x->loc : loc, "cannot bind rvalue reference of type '{}' to an lvalue of type '{}'",
                  Types::display(p), Types::display(x->ty));
        }
    if (cxx() && !f->runtime && f->loc.line && !in_runtime() && !(f->cls && generic_lambdas_.contains(f->cls->sd)))
        for (usize i = has_this(f) ? 1 : 0, sk = drop_obj ? 1 : 0; i + sk < args.size() && sret + i < ps.size(); ++i) {
            Type* p = ps[sret + i];
            Expr* x = args[i + sk];
            if (x->kind == ExprKind::InitList || p->kind != TypeKind::Ref || p->copy_in
                || !(((p->pcv | p->base->cv) & Type::cv_volatile) || obj_vol(x)) || conv_seq(f, p, x, false).viable())
                continue;
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            if (!diag_quiet()) diag_note_at(f->loc, "candidate '{}'", candidate_sig(f));
            fatal(x->loc.line ? x->loc : loc, "invalid initialization of reference of type '{}' from expression of type '{}'",
                  Types::display(p), Types::display(x->ty));
        }
    if (has_this(f)) {
        Expr* obj = arg_at(args, 0);
        if (obj->ty->is_ptr()) obj = deref(obj, loc);
        bool assigned = obj->kind == ExprKind::Assign && obj->ty->is_class() && obj->a->is_lvalue() && is_pure(obj->a);
        args[0] = upcast(addr_of(assigned ? comma(obj, obj->a) : materialize(obj)), f->cls, true);
    } else if (drop_obj) {
        if (has_effects(args[0])) obj_side = args[0];
        args.erase(args.begin());
    }
    usize declared_first = has_this(f) ? 1 : 0;
    for (usize i = args.size(); i + sret < ps.size(); ++i) {
        usize di = i - declared_first;
        if (di >= f->defaults.size() || !f->defaults[di]) break;
        args.push_back(default_arg(f, f->defaults[di], loc));
    }
    usize fixed = ps.size() - sret;
    if (!cxx()) {
        if (c_before_c23 && f->ty->noproto && ps.empty() && !args.empty() && f->body && !f->cls) {
            Expr* side = nullptr;
            for (Expr* a : args) side = comma(side, cast(a, void_type));
            Vec<Expr*> none;
            return comma(side, call_func_args(f, none, sret, loc));
        }
        auto noproto_call = [&](bool only_differ) -> Expr* {
            Vec<Type*> want(ps.begin() + sret, ps.end());
            Vec<Expr*> given = args;
            for (Expr*& a : given)
                if (a->ty->kind == TypeKind::Array || a->ty->kind == TypeKind::Func) a = rvalue(a);
            bool differ = want.size() != given.size();
            for (usize i = 0; i < min(want.size(), given.size()); ++i)
                differ |= (given[i]->ty->is_ptr() && want[i]->is_arith())
                || (given[i]->ty->is_arith() && want[i]->is_ptr());
            if (only_differ && !differ) return nullptr;
            Expr* side = nullptr;
            given = noproto_fit(f, want, given, fn_, loc, &side);
            for (usize i = 0; i < min(given.size(), want.size()); ++i)
                if (given[i]->ty != want[i] && given[i]->ty->is_scalar() && want[i]->is_scalar())
                    given[i] = cast(given[i], want[i]);
            return comma(side, call_func_args(f, given, sret, loc));
        };
        if (c_before_c23 && fixed > 0 && !f->ty->variadic && !f->cls && !f->runtime && knr_fns_.contains(f->name)
            && sret <= ps.size())
            if (Expr* r = noproto_call(true)) return r;
        if (f->runtime && !f->cls && sret <= ps.size() && (c_before_c23 || args.empty())
            && (args.size() < fixed || (args.size() > fixed && !f->ty->variadic)) && c_lib_noproto_.contains(f))
            return noproto_call(false);
        if (fixed == 0 && (!args.empty() || f->ty->noproto) && !f->ty->variadic && !f->body && !f->runtime
            && !f->cls) {
            Expr* r = sret ? call_func_args(f, args, sret, loc) : call(f, std::move(args), loc);
            if (f->link) use(f->link);
            noproto_calls_.push_back(sret ? r->a : r);
            noproto_fns_.push_back(fn_);
            return r;
        }
    }
    if (args.size() < fixed || (args.size() > fixed && !f->ty->variadic)) {
        if (sfinae_fails()) return int_lit(0, int_type, loc);
        if (!diag_quiet()) {
            usize given = args.size() - declared_first, want = fixed - declared_first;
            diag_label("expected %zu argument%s, got %zu", want, want == 1 ? "" : "s", given);
            if (!f->runtime && f->loc.line)
                diag_secondary(
                    f->loc, 0, "'{}' is declared here", interner().name(f->name));
        }
        fatal(
            loc, "wrong number of arguments to '{}'", interner().name(f->name));
    }
    Expr* r = call_func_args(f, args, sret, loc);
    if (obj_side) {
        bool lv = r->is_lvalue();
        r = comma(cast(obj_side, void_type), r);
        r->lv_comma = lv;
    }
    if (cxx() && f->c_runtime && f->ty->base == int_type && !in_runtime() && cmath_bool_fn(f)) r = cast(r, bool_type);
    return r;
}

bool Parser::cmath_bool_fn(const Func* f) {
    StringView n = interner().name(f->name);
    if (n.starts_with("__ftl_x87_")) n.remove_prefix(10);
    else if (n.starts_with("__ftl_") && n.ends_with("f")) n = n.substr(6, n.size() - 7);
    for (const char* m : {"isnan", "isinf", "isfinite", "isnormal", "signbit", "isgreater", "isgreaterequal", "isless",
                          "islessequal", "islessgreater", "isunordered"})
        if (n == m) return true;
    return false;
}

Vec<Expr*> Parser::noproto_fit(Func* callee, ListRef<Type*> ps, const Vec<Expr*>& args, Func* in, SrcLoc loc,
                               Expr** side_out) {
    Expr* side = nullptr;
    Vec<Expr*> fit;
    for (usize i = 0; i < max(ps.size(), args.size()); ++i) {
        Expr* a = i < args.size() ? args[i] : nullptr;
        Type* pt = i < ps.size() && ps[i]->kind == TypeKind::Ref ? ps[i]->base : i < ps.size() ? ps[i] : nullptr;
        bool fits = a && pt
            && ((a->ty->is_scalar() && pt->is_scalar())
                || (a->ty->is_struct() && pt->is_struct() && a->ty->sd == pt->sd));
        if (a && i >= ps.size() && callee->ty->variadic) {
            fit.push_back(a);
            continue;
        }
        if (a && !fits) side = comma(side, cast(a, void_type));
        if (i >= ps.size()) continue;
        if (fits) {
            fit.push_back(a);
        } else if (ps[i]->is_scalar()) {
            fit.push_back(cast(int_lit(0, int_type, loc), ps[i]));
        } else if (in) {
            static const u32 tmp_sym = interner().intern("__tmp");
            Var* t = new_var(tmp_sym, pt);
            t->is_temp = true;
            t->loc = loc;
            in->locals.push_back(t);
            fit.push_back(comma(zero_bytes(var_ref(t, loc), loc), var_ref(t, loc)));
        } else {
            fatal(loc, "wrong number of arguments to '{}' (declared without a prototype)",
                  String(interner().name(callee->name)));
        }
    }
    if (side_out) *side_out = side;
    else if (side) fit[0] = comma(side, fit[0]);
    return fit;
}

void Parser::link_alloc_ops() {
    if (!alloc_ops_ || !cxx()) return;
    auto chain = [&](StringView n) -> Func* {
        const Entry* e = lookup(interner().intern(n));
        return e && e->kind == EntryKind::Func ? static_cast<Func*>(e->p)
            : e && e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p)->plain : nullptr;
    };
    auto same = [&](Func* from, const Func* f, bool body) -> Func* {
        for (; from; from = from->next_overload)
            if ((!body || from->body) && !from->cls && same_signature(from->ty, f->ty)) return from;
        return nullptr;
    };
    for (bool del : {false, true})
        for (bool arr : {false, true}) {
            StringView one = del ? "operator delete" : "operator new";
            for (Func* f = chain(arr ? String(one) + "[]" : String(one)); f; f = f->next_overload) {
                if (f->body || f->link || f->runtime || f->cls || f->ns || f->inst_of) continue;
                Func *own = arr ? same(chain(one), f, true) : nullptr, *lib = same(chain(del ? "__ftl_opdel" : "__ftl_opnew"), f, false);
                if (!own && !lib) continue;
                if (!own && del && f->ty->params.size() == 2 && f->ty->params[1]->is_integer() && !f->ty->params[1]->is_enum)
                    for (StringView n : {arr ? StringView("operator delete[]") : one, one})
                        for (Func* g = chain(n); g && !own; g = g->next_overload)
                            if (g->body && !g->cls && g->ty->params.size() == 1) {
                                own = internal_func(interner().intern("__ftl_sized_delete"), void_type, f->ty->params);
                                own->is_noexcept = true;
                                own->body = mk_stmt(StmtKind::Block, f->loc);
                                own->body->list().push_back(expr_stmt(call(g, {var_ref(own->params[0], f->loc)}, f->loc), f->loc));
                                use(g);
                            }
                Func* to = own ? own : lib;
                use(to);
                f->link = to;
            }
        }
}

void Parser::finish_noproto_calls(bool last) {
    usize kept = 0;
    for (usize k = 0; k < noproto_calls_.size(); ++k) {
        Expr* c = noproto_calls_[k];
        usize h = sret_count(c->fn);
        Vec<Type*> ps(c->fn->ty->params.begin() + h, c->fn->ty->params.end());
        Vec<Expr*> args(c->args().begin() + h, c->args().end());
        Func* in = noproto_fns_[k];
        Func* to = c->fn;
        if (ps.empty() && last && to->link) {
            while (to->link) to = to->link;
            ps.assign(to->ty->params.begin() + h, to->ty->params.end());
        }
        if (ps.empty() && !last) {
            noproto_fns_[kept] = in;
            noproto_calls_[kept++] = c;
            continue;
        }
        if (ps.empty()) continue;
        bool made = in && (in->dispatcher || in->fp_thunk);
        if ((c_before_c23 || made) && (ps.size() != args.size() || c->fn->ty->variadic)) {
            args = noproto_fit(to, ps, args, in, c->loc);
        } else if (ps.size() != args.size() || c->fn->ty->variadic)
            fatal(c->loc, "wrong number of arguments to '%s' (declared without a prototype, defined with %zu parameter%s)",
                  String(interner().name(c->fn->name)).c_str(), ps.size(), ps.size() == 1 ? "" : "s");
        for (usize i = 0; i < min(args.size(), ps.size()); ++i)
            if (args[i]->ty != ps[i] && args[i]->ty->is_scalar() && ps[i]->is_scalar()) args[i] = cast(args[i], ps[i]);
        c->args().resize(h);
        c->args().insert(c->args().end(), args.begin(), args.end());
    }
    noproto_calls_.resize(kept);
    noproto_fns_.resize(kept);
}

Expr* Parser::call_func_args(Func* f, Vec<Expr*>& args, usize sret, SrcLoc loc) {
    Type* rt = f->ty->base;
    if (rt->kind == TypeKind::Ref) {
        Expr* c = call(f, std::move(args), loc);
        c->ty = ptr(Types::pointee(rt));
        Expr* d = pointee_obj(rt->base, c);
        return rt->rref ? as_xvalue(d) : d;
    }
    if (!sret) return call(f, std::move(args), loc);
    Var* t = new_temp(rt, loc);
    t->prvalue = true;
    if (cxx() && (f->ret_cv & Var::obj_const)) t->cv = Var::obj_const;
    args.insert(args.begin(), addr_of(var_ref(t, loc)));
    Expr* c = call(f, std::move(args), loc);
    c->ty = void_type;
    temp_dtor(t);
    return comma(c, var_ref(t, loc));
}

MethodIndex* Parser::index_methods(StructDef* sd) {
    MethodIndex*& ix = sd->method_index;
    if (!ix) ix = arena().make<MethodIndex>();
    const auto& ms = sd->methods.vec;
    static const u32 conv_auto = interner().intern("operator auto");
    if (sd->complete)
        for (usize i = ix->n; i < ms.size(); ++i)
            if (Func* m = ms[i]; m->method == conv_auto && (deduce_ret_now(m), m->ty->base != auto_ret_)
                && m->ty->base != auto_ref_ret_ && m->ty->base != decltype_auto_ret_) {
                m->method = interner().intern("operator " + Types::str(unref(m->ty->base)));
                sd->method_names = {};
                ix->n = ms.size() + 1;
            }
    if (ix->n > ms.size() || (ix->n && ms[ix->n - 1] != ix->last)) {
        ix->by_name.clear();
        ix->conversions = ix->deleted_conversions;
        ix->n = 0;
    }
    for (; ix->n < ms.size(); ++ix->n) {
        Func* m = ms[ix->n];
        ix->by_name[m->method].push_back(m);
        if (conversion_fn(m)) ix->conversions.push_back(m);
    }
    ix->last = ix->n ? ms[ix->n - 1] : nullptr;
    return ix;
}

const Vec<Func*>& Parser::methods_named(StructDef* sd, u32 name) {
    lazy_named(sd, name);
    MethodIndex* ix = method_index(sd);
    auto it = ix->by_name.find(name);
    return it == ix->by_name.end() ? no_methods_ : it->second;
}

const Vec<TemplateDef*>& Parser::member_templates_named(StructDef* sd, u32 name) {
    lazy_named(sd, name);
    if (sd->member_templates.empty()) return no_templates_;
    MethodIndex*& ix = sd->method_index;
    if (!ix) ix = arena().make<MethodIndex>();
    const auto& ts = sd->member_templates;
    if (ix->nt > ts.size() || (ix->nt && ts[ix->nt - 1] != ix->last_t)) {
        ix->tmpl_by_name.clear();
        ix->nt = 0;
    }
    for (; ix->nt < ts.size(); ++ix->nt) ix->tmpl_by_name[ts[ix->nt]->name].push_back(ts[ix->nt]);
    ix->last_t = ix->nt ? ts[ix->nt - 1] : nullptr;
    auto it = ix->tmpl_by_name.find(name);
    return it == ix->tmpl_by_name.end() ? no_templates_ : it->second;
}

bool Parser::declares_deleted(Type* cls, u32 name) {
    auto it = deleted_fns_.find(name);
    return it != deleted_fns_.end()
        && any_of(it->second, [&](const Func* d) { return d->cls && d->cls->sd == cls->sd; });
}

void Parser::collect_methods(Type* cls, u32 name, Vec<Func*>& out) {
    if (!cls->is_class()) return;
    complete_lazy(cls);
    const Vec<Func*>& named = methods_named(cls->sd, name);
    if (out.capacity() < out.size() + named.size()) out.reserve(out.size() + named.size() + 4);
#if FTLC_CUDA
    const usize before = out.size();
    for (Func* m : named)
        if (!hidden_friend(m)) out.push_back(m);
#else
    if (named.size() > 4) out.insert(out.end(), named.begin(), named.end());
    else for (Func* m : named) out.push_back(m);
#endif
    if (name == cls->sd->name) return;
#if FTLC_CUDA
    bool hides = out.size() > before || (name == S_assign && cxx())
        || any_of(member_templates_named(cls->sd, name), [&](TemplateDef* td) { return !friend_tmpls_.contains(td); });
#else
    bool hides = !named.empty() || (name == S_assign && cxx()) || !member_templates_named(cls->sd, name).empty();
#endif
    if (!hides && !cls->sd->unsat_names.empty() && contains(cls->sd->unsat_names, name))
        hides = true;
    if (!hides && cls->sd->deleted_members && !cls->sd->bases.empty()) hides = declares_deleted(cls, name);
    static const u32 sym_eq = interner().intern("operator=="), sym_cmp3 = interner().intern("operator<=>");
    if (name == sym_eq && cls->sd->default_cmp == 2 && named.empty() && !methods_named(cls->sd, sym_cmp3).empty()
        && !contains(befrienders_[sym_eq], cls->sd))
        hides = true;
    if (!hides && !cls->sd->bases.empty()
        && ((may_name_nested_type(name) && cls->sd->nested_named(name))
            || (!cls->sd->enumerators.empty() && static_slot(cls->sd, name, true) >= 0)))
        return;
    if (hides) {
        const auto& um = cls->sd->using_members;
        if (!contains(um, name)) return;
    }
    usize from = out.size();
    auto drop_hidden = [&] {
        if (named.empty() || !contains(cls->sd->using_members, name)) return;
        if (std::ranges::all_of(named, [](const Func* m) { return m->tmpl_inst || m->inst_of; })) return;
        Vec<Func*>* memo = nullptr;
        if (cls->sd->complete) {
            auto& per = using_hidden_[cls->sd];
            for (auto& [n, v] : per)
                if (n == name) memo = &v;
            if (memo) {
                if (!memo->empty())
                    out.erase(std::remove_if(out.begin() + from, out.end(),
                                             [&](Func* f) { return contains(*memo, f); }),
                              out.end());
                return;
            }
            per.push_back({name, {}});
            memo = &per.back().second;
        }
        auto same_cv = [](const Func* m, const Func* f) {
            usize n = m->param_cv.size() - min<usize>(m->param_cv.size(), m->hidden);
            if (n != f->param_cv.size() - min<usize>(f->param_cv.size(), f->hidden)) return false;
            for (usize k = 0; k < n; ++k)
                if (m->param_cv[m->param_cv.size() - n + k] != f->param_cv[f->param_cv.size() - n + k]) return false;
            return true;
        };
        usize w = from;
        for (usize i = from; i < out.size(); ++i)
            if (Func* f = out[i]; !f->cls || f->cls->sd == cls->sd || f->tmpl_inst || f->inst_of
                || none_of(named, [&](Func* m) {
                    return !m->tmpl_inst && !m->inst_of && m->const_method == f->const_method && m->ref_qual == f->ref_qual
                        && same_cv(m, f) && same_signature_from(m->ty, m->hidden, f->ty, f->hidden);
                }))
                out[w++] = f;
            else if (memo)
                memo->push_back(out[i]);
        out.resize(w);
    };
    if (any_of(cls->sd->using_from, [&](const PlainPair<u32, Type*>& u) { return u.first == name; })
        && std::ranges::count(cls->sd->using_members, name)
            == count_if(cls->sd->using_from, [&](const PlainPair<u32, Type*>& u) { return u.first == name; })) {
        for (const auto& [n, b] : cls->sd->using_from)
            if (n == name) collect_methods(b, name, out);
        drop_hidden();
        return;
    }
    if (cls->sd->vbases.empty() || cls->sd->bases.size() < 2) {
        for (const BaseSpec& b : cls->sd->bases) collect_methods(b.ty, name, out);
        return drop_hidden();
    }
    Vec<usize> ends;
    for (const BaseSpec& b : cls->sd->bases) collect_methods(b.ty, name, out), ends.push_back(out.size());
    if (out.size() - from < 2) return drop_hidden();
    auto set_of = [&](usize j) { return std::ranges::upper_bound(ends, j) - ends.begin(); };
    auto hidden = [&](usize i) {
        Func* m = out[i];
        for (usize j = from; j < out.size(); ++j)
            if (out[j]->cls && m->cls && out[j]->cls->sd != m->cls->sd && set_of(j) != set_of(i)
                && is_base_of(m->cls, out[j]->cls, nullptr))
                return true;
        return false;
    };
    Vec<Func*> keep;
    for (usize j = from; j < out.size(); ++j)
        if (!hidden(j) && !contains(keep, out[j])) keep.push_back(out[j]);
    out.resize(from);
    out.insert(out.end(), keep.begin(), keep.end());
    drop_hidden();
}

const Parser::AdlSet& Parser::adl_set(const Vec<Expr*>& args) {
    u64 h = fnv_seed;
    for (Expr* a : args) h = (h ^ reinterpret_cast<uptr>(a->ty)) * 1099511628211ULL;
    h ^= args.size();
    const AdlSet* c = nullptr;
    if (auto it = adl_sets_.find(h); it != adl_sets_.end()) c = it->second;
    bool same = c && c->epoch == lk_epoch_ && c->tys.size() == args.size();
    for (usize i = 0; same && i < args.size(); ++i) same = c->tys[i] == args[i]->ty;
#ifndef FTL_CHECKED
    if (same) return *c;
#endif
    AdlSet& fresh = *arena().make<AdlSet>();
    Vec<u32>& nss = fresh.nss;
    Vec<Type*>& work = fresh.classes;
    Vec<bool> base_only;
    Vec<usize> promoted;
    usize completed = 0;
    Optional<UnorderedMap<StructDef*, usize>> class_index;
    auto push_class = [&](Type* t, bool base = false) {
        usize pos;
        if (work.size() < 32) {
            pos = usize(find_if(work, [&](Type* w) { return w->sd == t->sd; }) - work.begin());
        } else {
            if (!class_index) {
                class_index.emplace();
                for (usize i = 0; i < work.size(); ++i) class_index->emplace(work[i]->sd, i);
            }
            pos = class_index->try_emplace(t->sd, work.size()).first->second;
        }
        if (pos == work.size()) return work.push_back(t), base_only.push_back(base);
        if (!base && base_only[pos] && pos < completed) promoted.push_back(pos);
        if (!base) base_only[pos] = false;
    };
    auto add_ns = [&](u32 raw) {
        u32 ns = ns_effective(raw), own = adl_ns(raw);
        if (!contains(nss, ns)) nss.push_back(ns);
        if (!contains(fresh.own, own)) fresh.own.push_back(own);
        fresh.unnamed |= own != ns;
        return ns;
    };
    Vec<Type*> enum_classes;
    Vec<Type*> seen;
    auto add = [&](auto& self, Type* t) -> void {
        while (t && (t->kind == TypeKind::Ref || t->kind == TypeKind::Ptr || t->kind == TypeKind::Array) && !t->mem_of)
            t = t->base;
        if (!t) return;
        if (t->mem_of || t->kind == TypeKind::Func || is_arg_pack(t) || t->is_vector()) {
            if (contains(seen, t)) return;
            seen.push_back(t);
        }
        if (t->mem_of) {
            if (t->mem_of->is_class() && t->mem_of->sd) push_class(t->mem_of);
            if (t->kind == TypeKind::Ptr) self(self, t->base);
            else if (t->base) self(self, t->base);
            return;
        }
        if (t->is_class() && t->sd) {
            push_class(t);
        } else if (t->is_enum) {
            if (const EnumDef* d = enum_def(Types::unqual(t)); d && !d->key.empty()) {
                if (d->cls && !d->anon && d->cls->is_class() && d->cls->sd) enum_classes.push_back(d->cls);
                u32 ns = add_ns(d->ns);
                fresh.global_user |= !ns && !d->lib;
            }
        } else if (t->kind == TypeKind::Func || is_arg_pack(t)) {
            if (t->base) self(self, t->base);
            for (Type* p : t->params) self(self, p);
        } else if (t->is_vector()) {
            fresh.lib_class = true;
            add_ns(0);
            self(self, t->base);
        } else if (t->is_string()) {
            fresh.lib_class = true;
            add_ns(0);
        }
    };
    for (Expr* a : args) add(add, a->ty);
    bool& lib_class = fresh.lib_class;
    auto template_args_of = [&](Type* t) {
#if FTLC_CUDA
        for (auto& [sym, a] : t->sd->primary_args.empty() ? t->sd->bindings : t->sd->primary_args)
#else
        for (auto& [sym, a] : t->sd->bindings)
#endif
            if (a.ty) add(add, a.ty);
            else if (a.tt() && !a.tt()->runtime) {
                u32 tns = add_ns(a.tt()->ns);
                fresh.global_user |= !tns;
                if (Type* o = a.tt()->owner; o && o->is_class() && o->sd) push_class(o);
            }
    };
    for (usize i = 0; i < work.size() || !promoted.empty();) {
        if (!promoted.empty()) {
            usize p = promoted.back();
            promoted.pop_back();
            template_args_of(work[p]);
            continue;
        }
        Type* t = work[i];
        bool base = base_only[i];
        completed = ++i;
        complete_grown(t);
        lib_class |= (t->sd->tmpl && t->sd->tmpl->runtime) || (t->sd->spec_of && t->sd->spec_of->runtime) || t->sd->str_view;
        for (const BaseSpec& b : t->sd->bases)
            if (b.ty->is_class()) push_class(b.ty, true);
        if (!base) template_args_of(t);
        while (t->sd->outer) t = t->sd->outer;
#if !FTLC_CUDA
        u32 ns = add_ns(t->sd->ns);
#endif
#if FTLC_CUDA
        u32 ns = add_ns(t->sd->ns);
        fresh.global_user |= !ns && !of_std(t->sd);
#else
        fresh.global_user |= !ns && (t->sd->user_class || t->sd->is_closure || (!t->sd->complete && !in_runtime()));
#endif
    }
    for (usize i = 0, n = work.size(); i < n; ++i)
        if (Type* o = work[i]->sd->outer; o && o->is_class() && o->sd && !base_only[i]) push_class(o);
    for (Type* c : enum_classes) push_class(c, true);
    bool complete = true;
    for (usize i = 0; i < work.size(); ++i)
        if (work[i]->sd->lazy || !work[i]->sd->complete) complete = false;
#ifdef FTL_CHECKED
    if (same && (c->nss != fresh.nss || c->classes != fresh.classes || c->lib_class != fresh.lib_class
                 || c->global_user != fresh.global_user))
        fatal(peek().loc(), "internal: the memoized associated namespaces and classes differ from a fresh computation");
#endif
    if (!complete) return fresh;
    fresh.epoch = lk_epoch_;
    for (Expr* a : args) fresh.tys.push_back(a->ty);
    adl_sets_[h] = &fresh;
    return fresh;
}

static void append_chain(Vec<Func*>& cands, Func* f, auto keep) {
    usize before = cands.size();
    if (before <= 8) {
        for (; f; f = f->next_overload)
            if (keep(f) && !contains(cands.begin(), cands.begin() + before, f))
                cands.push_back(f);
        return;
    }
    UnorderedSet<Func*> listed(cands.begin(), cands.end());
    for (; f; f = f->next_overload)
        if (keep(f) && !listed.contains(f)) cands.push_back(f);
}

static bool user_in(const Entry& o) {
    if (o.kind != EntryKind::Template) return false;
    for (const Func* f = static_cast<const TemplateDef*>(o.p)->plain; f; f = f->next_overload)
        if (!f->runtime) return true;
    return false;
}

bool Parser::adl_unit_hides(const Func* f, const Vec<Type*>& classes) const {
    if (!view_filter_ || !cxx() || f->cls || f->hidden_in) return false;
    Pair<u32, u32> place;
    const Pair<u32, u32>* at = nullptr;
    usize n = 0;
    if (auto c = c_fn_views_.find(f); c != c_fn_views_.end()) {
        at = c->second.data(), n = c->second.size();
    } else if (auto v = tu_view_decls_.find(f); v != tu_view_decls_.end()) {
        at = v->second.data(), n = v->second.size();
    } else if (f->name < fn_places_.size() && fn_places_[f->name].unit && fn_places_[f->name].unit != ~0u) {
        place = {fn_places_[f->name].unit - 1, fn_places_[f->name].read};
        at = &place, n = 1;
    }
    if (!n || any_of(at, at + n, [](const Pair<u32, u32>& e) { return e.second != 0; })) return false;
    auto declared_in = [&](u32 unit) { return any_of(at, at + n, [&](const Pair<u32, u32>& e) { return e.first == unit; }); };
    for (Type* t : classes) {
        const StructDef* sd = t->sd;
        if (sd->is_closure || sd->local_class) {
            if (!sd->def_pos || tu_starts_.empty() || read_of_line(toks_[sd->def_pos].loc().line)) continue;
            auto it = std::ranges::upper_bound(tu_starts_, usize(sd->def_pos));
            if (usize unit = usize(it - tu_starts_.begin()); sd->def_pos >= user_start_ && !declared_in(u32(unit))) return true;
        } else if (auto v = tu_view_decls_.find(Types::unqual(t)); v != tu_view_decls_.end()) {
            if (none_of(v->second, [&](const Pair<u32, u32>& e) { return e.second || declared_in(e.first); })) return true;
        }
    }
    return false;
}

void Parser::adl_cands(u32 sym, Vec<Expr*>& args, const Entry* seen, Vec<TArg>* explicit_args, Vec<Func*>& cands) {
    const void* seen_p = seen ? seen->p : nullptr;
    const AdlSet& as = adl_set(args);
    const Vec<u32>& nss = as.nss;
    const auto& work = as.classes;
    bool lib_class = as.lib_class;
#if !FTLC_CUDA
    bool only_friends = seen && seen->kind == EntryKind::Func;
    for (const Func* f = only_friends ? static_cast<const Func*>(seen->p) : nullptr; f; f = f->next_overload)
        only_friends &= f->hidden_in && f->hidden_in->is_class();
#endif
#if FTLC_CUDA
    auto own = [&](u32 n) { return (!as.unnamed && (!n || !nss_[n].inl)) || contains(as.own, adl_ns(n)); };
    static const u32 c_structs[] = {interner().intern("__ftl_FILE"), interner().intern("tm"),
                                    interner().intern("timespec"), interner().intern("stat")};
    auto takes_c_struct = [&](const Func* f) {
        return any_of(f->ty->params, [&](const Type* t) {
            return t->kind == TypeKind::Ptr && t->base->is_struct()
                && std::ranges::contains(c_structs, t->base->sd->name) && contains(work, t->base->sd, &Type::sd);
        });
#else
    auto own = [&](u32 n) {
        if (!n && !as.global_user && !only_friends && !in_runtime() && fn_ && !fn_->runtime) return false;
        return (!as.unnamed && (!n || !nss_[n].inl)) || contains(as.own, adl_ns(n));
#endif
    };
    Vec<Pair<usize, bool>> found;
    for (u32 ns : nss) {
        if (!lookup_in(ns, sym, false)) continue;
        const auto& st = table_[sym];
        bool latest = true;
        for (usize i = st.size(); i-- > 0;) {
            if (st[i].depth != 0) continue;
            u32 n = st[i].ns;
            while (n != ns && n && nss_[n].inl) n = nss_[n].parent;
            if (n != ns) continue;
            if (none_of(found, [&](const Pair<usize, bool>& x) { return x.first == i; }))
                found.push_back({i, latest});
            latest = false;
        }
    }
    for (auto [i, latest] : found) {
        const Entry* e = &table_[sym][i];
        u32 ns = e->ns;
        if (seen && e->p == seen_p) continue;
#if FTLC_CUDA
        if (ns == 0 && e->in_std && !e->rt && !lib_class) continue;
        if (ns == 0 && !e->in_std && !e->rt && !as.global_user && !in_runtime()) continue;
#endif
        if (ns == 0 && !(lib_class && e->kind == EntryKind::Template)
            && (e->kind == EntryKind::Func ? static_cast<Func*>(e->p)->runtime
                : e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p)->runtime
                                                 : false)) {
            Func* f = e->kind == EntryKind::Func ? static_cast<Func*>(e->p) : static_cast<TemplateDef*>(e->p)->plain;
            append_chain(cands, f, [&](const Func* f) {
#if FTLC_CUDA
                return (!f->runtime && own(f->ns)) || (f->runtime && takes_c_struct(f))
#else
                return (!f->runtime && own(f->ns))
#endif
                    || (f->hidden_in && contains(work, f->hidden_in->sd, &Type::sd));
            });
            continue;
        }
        if (e->kind == EntryKind::Func && !explicit_args) {
            auto same = [&](const Func* c, const Func* f) {
                return c->own_entry && c->ns == f->ns && same_signature(c->ty, f->ty) && c->param_cv == f->param_cv;
            };
            auto hidden = [&](const Func* f) {
                if (latest) return false;
                if (any_of(cands, [&](const Func* c) { return same(c, f); })) return true;
                if (seen && seen->kind == EntryKind::Func)
                    for (const Func* c = static_cast<const Func*>(seen->p); c; c = c->next_overload)
                        if (same(c, f)) return true;
                return false;
            };
            for (Func* f = static_cast<Func*>(e->p); f; f = f->next_overload)
                if (!hidden(f) && (f->runtime || (own(f->ns) && !adl_unit_hides(f, work)))) cands.push_back(f);
        } else if (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class) {
            TemplateDef* first = static_cast<TemplateDef*>(e->p);
            if (!explicit_args)
                for (Func* f = first->plain; f; f = f->next_overload)
                    if (f->runtime || own(f->ns)) cands.push_back(f);
            for (TemplateDef* td = first; td; td = td->next) {
                if ((!latest && td->fwd_decl && !td->def) || (!td->runtime && !own(td->ns))) continue;
                Vec<TArg> bound = explicit_args ? *explicit_args : Vec<TArg>{};
                if (adl_lib_soft_ && td->runtime) {
                    Func* fi = nullptr;
                    if (softly([&] {
                            if (ruled_out(td, args) || !deduce(td, args, bound) || !(fi = instantiate_func(td, bound)))
                                return false;
                            Type* r = fi->ty->base;
                            return r != auto_ret_ && r != auto_ref_ret_ && r != decltype_auto_ret_;
                        }))
                        cands.push_back(fi);
                    continue;
                }
                if (!ruled_out(td, args) && deduce(td, args, bound))
                    if (Func* fi = instantiate_func(td, bound)) cands.push_back(fi);
            }
        }
    }
    for (usize i = 0; i < work.size(); ++i) {
        if (!work[i]->sd || work[i]->sd->member_templates.empty()) continue;
        lazy_named(work[i]->sd, sym);
        const auto& ts = work[i]->sd->member_templates;
        for (usize k = 0, n = ts.size(); k < n && k < ts.size(); ++k) {
            TemplateDef* td = ts[k];
            if (td->name != sym) continue;
            if (!friend_tmpls_.contains(td)
                && !(toks_[td->pos].kind == Tok::Ident && toks_[td->pos].sym == S_friend))
                continue;
            if (ruled_out(td, args)) continue;
            Vec<TArg> bound = explicit_args ? *explicit_args : Vec<TArg>{};
            if (deduce(td, args, bound))
                if (Func* fi = instantiate_func(td, bound))
                    if (!contains(cands, fi)) cands.push_back(fi);
        }
    }
}

u32 Parser::two_phase_at(const Entry* e, const Vec<Expr*>& args, Func* fs, TemplateDef* ts, usize found, SrcLoc loc) {
    if (pos_ >= first_pass_end_ || e->depth != 0 || e->value || !cxx()) return UINT32_MAX;
    for (Expr* a : args)
        if (a->kind == ExprKind::InitList) return UINT32_MAX;
    u32 at = seq_at(pos_);
    const char* body_file = nullptr;
    u32 body_line = 0, l = 0;
    if (tu_main_lines_ && pos_ < tu_start_ && !diag_line_file(toks_[pos_].line, &body_file, &body_line)) body_file = nullptr;
    auto own_copy = [&](SrcLoc d) {
        const char* f = nullptr;
        return body_file && d.line >= toks_[tu_start_].line && diag_line_file(d.line, &f, &l) && l < body_line && f
            && std::strcmp(f, body_file) == 0;
    };
    usize visible = found, all = found;
    SrcLoc later{};
    for (; fs; fs = fs->next_overload)
        all++, visible += !late_overload(fs->seq, fs->ns, at, args) || own_copy(fs->loc), later = later.line ? later : fs->loc;
    for (; ts; ts = ts->next) all++, visible += !late_overload(ts->seq, ts->ns, at, args) || own_copy(toks_[ts->pos].loc());
    if (visible == all) return UINT32_MAX;
    if (visible > 0) return at;
    if (soft_depth > 0) return UINT32_MAX;
    if (!loc.line) loc = peek().loc();
    StringView n = interner().name(e->kind == EntryKind::Func ? static_cast<Func*>(e->p)->name
                                                              : static_cast<TemplateDef*>(e->p)->name);
    if (!diag_quiet() && later.line) diag_secondary(later, 0, "declared here, later");
    if (!args.empty())
        diag_note("no declarations were found by argument-dependent lookup at the point of instantiation");
    else if (fn_ && (fn_->inst_of || (fn_->cls && fn_->cls->is_struct() && fn_->cls->sd->tmpl)))
        fatal(loc, "there are no arguments to '{}' that depend on a template parameter, so a declaration of "
              "'{}' must be available", n, n);
    fatal(loc, "use of undeclared identifier '{}'", n);
}

bool Parser::late_overload(u32 seq, u32 ns, u32 at, const Vec<Expr*>& args) {
#if FTLC_CUDA
    if (seq <= at || stands_for_later_file(seq)) return false;
#else
    if (seq <= at) return false;
#endif
    const AdlSet& as = adl_set(args);
    u32 n = ns_effective(ns);
    return !contains(as.nss, n) || (!n && !as.global_user && !in_runtime());
}

#if FTLC_CUDA
bool Parser::constants_in_call() const {
    if (pos_ < 3 || toks_[pos_ - 1].kind != Tok::RParen) return false;
    usize k = pos_ - 2;
    for (;; k -= 2) {
        const Token& t = toks_[k];
        const Entry* e = t.kind == Tok::Ident ? lookup(t.sym) : nullptr;
        const bool enumerator = e && e->kind == EntryKind::EnumConst && e->depth == 0 && !e->member;
        if (t.kind != Tok::IntLit && t.kind != Tok::FloatLit && !enumerator) return false;
        if (toks_[k - 1].kind != Tok::Comma) break;
    }
    return toks_[k - 1].kind == Tok::LParen && toks_[k - 2].kind == Tok::Ident;
}

#endif
void Parser::drop_unassociated_friends(Vec<Func*>& cands, const Vec<Expr*>& args) {
    if (none_of(cands, [](Func* f) { return f->hidden_in && f->hidden_in->is_class(); }))
        return;
    for (Expr* a : args) {
        Type* t = a->ty;
        while (t && (t->kind == TypeKind::Ref || t->kind == TypeKind::Ptr || t->kind == TypeKind::Array)) t = t->base;
        if (!t || a->kind == ExprKind::InitList) return;
    }
    const AdlSet& as = adl_set(args);
    auto unassociated = [&](Func* f) {
        if (!f->hidden_in || !f->hidden_in->is_class()) return false;
        return !contains(as.classes, f->hidden_in->sd, &Type::sd);
    };
    erase_if(cands, unassociated);
}

#if FTLC_CUDA
const Entry* Parser::earlier_outer_entry(const Entry& e, u32 ns, u32 sym) {
    const u32 at = seq_at(pos_);
    auto known = [&](const Entry& x) {
        if (x.rt) return true;
        const TemplateDef* t = x.kind == EntryKind::Template ? static_cast<TemplateDef*>(x.p) : nullptr;
        for (const Func* f = t ? t->plain : static_cast<Func*>(x.p); f; f = f->next_overload)
            if (f->runtime || f->seq <= at) return true;
        for (; t; t = t->next)
            if (t->runtime || t->seq <= at) return true;
        return false;
    };
    if (sym >= table_.size() || known(e)) return nullptr;
    const Entry* own = nullptr;
    for (const Entry& x : table_[sym])
        if (x.p == e.p && x.ns == ns && x.depth == 0) own = &x;
    const Entry* o = own ? lookup_ns(table_[sym], sym, nullptr, own) : nullptr;
    if (!o) return nullptr;
    const bool callable = o->kind == EntryKind::Func
        || (o->kind == EntryKind::Template && !static_cast<TemplateDef*>(o->p)->is_class);
    return callable && known(*o) ? o : nullptr;
}

void Parser::drop_undeclared_cands(Vec<Func*>& cands) const {
    const u32 at = seq_at(pos_), file = u32(tu_count_);
    const u32 header = view_filter_ && fn_views_ ? read_of_line(peek().loc().line) : 0;
    auto seen = [&](const auto* decl) {
        auto places = decl->view_kept ? tu_view_decls_.find(decl) : tu_view_decls_.end();
        return places == tu_view_decls_.end() ? -1 : int(places_seen(places->second, file));
    };
    const bool counted = header && parse_setup.exact_reads && file < parse_setup.exact_reads->size();
    const bool reader = counted
        && (reads_have((*parse_setup.exact_reads)[file], header)
            || (fn_ && fn_->inst_of && seen(fn_->inst_of) == 1));
    const bool constants = constants_in_call();
    auto dropped = [&](const Func* f) {
        if (f->runtime || f->inst_of) return false;
        if (constants && f->seq > at && !stands_for_later_file(f->seq)) return true;
        return reader && seen(f) == 0;
    };
    if (!std::ranges::all_of(cands, dropped)) erase_if(cands, dropped);
}

void Parser::prefer_program_cands(Vec<Func*>& cands, Vec<Expr*>& args, u32 name, bool unqualified, SrcLoc loc) {
    auto of_library = [](const Func* g) { return g->runtime; };
    if (none_of(cands, of_library) || std::ranges::all_of(cands, of_library)) return;
    Vec<Func*> own = cands;
    erase_if(own, of_library);
    auto resolves = [&](const Vec<Func*>& set) {
        return softly([&] { return pick_overload(set, args, loc, "function", name) != nullptr; });
    };
    const StringView word = interner().name(name);
    if (!math_header() && std_math_name(word)) {
        const bool std_named = unqualified ? std_visible(interner().intern(word.substr(word.rfind(':') + 1)))
                                           : std::ranges::any_of(own, &Func::ns);
        if (!std_named) erase_if(cands, [&](const Func* g) { return g->runtime && !in_c_math(word, g); });
    }
    if (resolves(own) && (program_first(name, args) || !resolves(cands))) cands = own;
}

#endif
Expr* Parser::call_overload_set_impl(const Entry* e0, Vec<Expr*>& args, Vec<TArg>* explicit_args, SrcLoc loc) {
#if FTLC_CUDA
    const bool std_only = exchange(std_only_, false), global_only = exchange(global_only_, false);
#endif
    Entry ent = *e0;
    const Entry* e = &ent;
    bool using_call = exchange(using_call_, false);
    SrcLoc callee = exchange(callee_loc_, {});
    bool unqualified = adl_;
    if (unqualified && cxx() && e->kind == EntryKind::Func && !e->rt && !e->value) {
        auto friends_only = [](const Entry& o) {
            if (o.kind != EntryKind::Func) return false;
            for (const Func* f = static_cast<const Func*>(o.p); f; f = f->next_overload)
                if (!f->hidden_in || !f->hidden_in->is_class()) return false;
            return true;
        };
        u32 sym = static_cast<Func*>(e->p)->method ? static_cast<Func*>(e->p)->method : adl_sym_;
        for (u32 k = static_cast<Func*>(e->p)->ns; sym && friends_only(ent) && k;) {
            k = nss_[k].parent;
            if (const Entry* o = lookup_in(k, sym, false); o && (o->kind == EntryKind::Func || o->kind == EntryKind::Template))
                ent = *o;
        }
    }
    Scratch<Func*> cand_buf(func_scratch_);
    Vec<Func*>& cands = cand_buf.v;
    u32 name = 0;
    bool user_tmpl = false;
    bool adl = adl_ && (nss_.size() > 1 || !friend_tmpls_.empty() || lazy_unquiet());
    bool adl_lib_soft = false;
    auto adl_name = [&] {
        u32 n = e->kind == EntryKind::Func ? static_cast<Func*>(e->p)->method : static_cast<TemplateDef*>(e->p)->name;
        return n ? n : adl_sym_;
    };
    auto global_entry = [&](auto pred) {
        u32 n = adl_name();
        return n < table_.size()
            && any_of(table_[n], [&](const Entry& o) { return o.ns == 0 && o.depth == 0 && pred(o); });
    };
#if FTLC_CUDA
    const u32 entry_ns = e->kind == EntryKind::Func && !e->ns ? static_cast<Func*>(e->p)->ns : e->ns;
    if (unqualified && cxx() && !e->rt && !e->depth && !e->value && entry_ns && pos_ < first_pass_end_ && !in_runtime()
        && (e->kind == EntryKind::Func || e->kind == EntryKind::Template))
        if (const Entry* o = earlier_outer_entry(*e, entry_ns, adl_name())) ent = *o, adl = true;
#endif
    if (adl_ && !adl && e->rt && in_runtime() && cxx()) {
        adl = global_entry([](const Entry& o) {
            return !o.rt && (o.kind == EntryKind::Func || o.kind == EntryKind::Template);
        });
    } else if (adl_ && !adl && !e->rt && !in_runtime() && cxx()) {
        adl = adl_lib_soft = global_entry([](const Entry& o) { return o.rt && o.kind == EntryKind::Template; });
    }
    if (adl && !e->rt && !in_runtime() && cxx()) adl_lib_soft = true;
    adl_ = false;
    if (adl) {
        {
            Override soft(adl_lib_soft_, adl_lib_soft);
            adl_cands(adl_name(), args, e, explicit_args, cands);
        }
        if (cands.empty()) adl = false;
        auto lib_arg = [](const Expr* a) {
            const Type* t = Types::unqual(a->ty);
            while (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref || t->kind == TypeKind::Array)
                t = Types::unqual(t->base);
            return t->is_owning() || (t->is_struct() && t->sd && !t->sd->user_class);
        };
        if (e->rt && !in_runtime() && cxx() && !using_std_
            && any_of(cands, [](Func* f) { return !f->runtime; }) && none_of(args, lib_arg))
            user_tmpl = true;
    }
    auto encloses = [&](u32 k) {
        for (u32 c = cur_ns_;; c = nss_[c].parent) {
            if (c == k) return true;
            if (!c) return false;
        }
    };
    auto named_eff = [&](u32 k) {
        while (k && nss_[k].inl && (nss_[k].sym || (unqualified && !encloses(k))))
            k = nss_[k].parent;
        return k;
    };
    u32 ens = e->kind == EntryKind::Func ? static_cast<Func*>(e->p)->ns : static_cast<TemplateDef*>(e->p)->ns;
#if FTLC_CUDA
#else
    Vec<u32> nominated;
    auto common = [&](u32 a, u32 b0) {
        for (;; a = nss_[a].parent) {
            for (u32 b = b0;; b = nss_[b].parent) {
                if (a == b) return a;
                if (!b) break;
            }
            if (!a) return 0u;
        }
    };
    auto close = [&](Vec<u32> us) {
        for (usize i = 0; i < us.size(); ++i)
            for (u32 u : nss_[us[i]].usings)
                if (!contains(us, u)) us.push_back(u);
        return us;
    };
    for (u32 k = cur_ns_; unqualified && !e->rt && !e->depth; k = nss_[k].parent) {
        if (k == ens) {
#endif
#if FTLC_CUDA
    const u32 found_in = unqualified && !e->rt && !e->depth && any_using_directive()
        ? shown_in(using_call ? e->ns : entry_ns) : UINT32_MAX;
    bool std_added = false;
    if (e->rt && cxx() && !in_runtime() && !e->depth)
        if (u32 n = adl_name(); n < table_.size() && table_[n].size() > 1)
            for (usize i = 0; i < table_[n].size(); ++i)
                if (const Entry& o = table_[n][i]; o.in_std && !o.rt && !o.depth && o.p != e->p) {
                    std_added = true;
                    if (o.kind == EntryKind::Func && !explicit_args)
                        append_chain(cands, static_cast<Func*>(o.p), [](const Func* f) { return !f->runtime; });
                    if (o.kind == EntryKind::Template)
                        add_template_cands(static_cast<TemplateDef*>(o.p), args, explicit_args, cands);
                }
    const usize before_mates = cands.size();
    StringView q = (!inline_nss_ && found_in == UINT32_MAX) || e->rt ? StringView()
#else
            nominated.clear();
            for (u32 j = cur_ns_;; j = nss_[j].parent) {
                for (usize i = 0; i < nss_[j].usings.size(); ++i)
                    if (u32 u = nss_[j].usings[i]; common(j, u) == ens && using_visible(nss_[j].using_pos[i]))
                        nominated.push_back(u);
                if (j == ens) break;
            }
            for (auto [d, u] : block_usings_)
                if (common(cur_ns_, u) == ens) nominated.push_back(u);
            break;
        }
        Vec<u32> seen;
        for (usize i = 0; i < nss_[k].usings.size(); ++i)
            if (using_visible(nss_[k].using_pos[i])) seen.push_back(nss_[k].usings[i]);
        if (Vec<u32> us = close(std::move(seen)); contains(us, ens)) {
            nominated.insert(nominated.end(), us.begin(), us.end());
            nominated.push_back(common(k, ens));
        }
        if (!k) break;
    }
    if (Vec<u32> bu; !block_usings_.empty() && unqualified && !e->rt && !e->depth) {
        for (auto [d, u] : block_usings_) bu.push_back(u);
        if (bu = close(std::move(bu)); contains(bu, ens)) {
            nominated.insert(nominated.end(), bu.begin(), bu.end());
            nominated.push_back(common(cur_ns_, ens));
        }
    }
    StringView q = (!inline_nss_ && nominated.empty()) || e->rt ? StringView()
#endif
        : interner().name(e->kind == EntryKind::Func ? static_cast<Func*>(e->p)->name : static_cast<TemplateDef*>(e->p)->name);
    if (u32 n = q.empty() ? 0 : interner().intern(q.substr(q.rfind(':') + 1)); n && n < table_.size())
        for (usize i = 0; i < table_[n].size(); ++i)
            if (const Entry& o = table_[n][i]; o.depth == 0 && (!o.rt || user_in(o)) && o.ns != ens
#if FTLC_CUDA
                && (named_eff(o.ns) == named_eff(ens) || (found_in != UINT32_MAX && shown_in(o.ns) == found_in))) {
#else
                && (named_eff(o.ns) == named_eff(ens) || contains(nominated, o.ns))) {
#endif
                if (o.kind == EntryKind::Func && !explicit_args)
                    append_chain(cands, static_cast<Func*>(o.p), [](const Func*) { return true; });
                if (o.kind == EntryKind::Template) add_template_cands(static_cast<TemplateDef*>(o.p), args, explicit_args, cands);
            }
#if FTLC_CUDA
    if (cands.size() > before_mates) {
        const u32 at = seq_at(pos_);
        cands.erase(std::remove_if(cands.begin() + before_mates, cands.end(), [&](const Func* f) {
            const TemplateDef* td = f->inst_of;
            return late_overload(td ? td->seq : f->seq, td ? td->ns : f->ns, at, args);
        }), cands.end());
    }
#endif
    if (e->kind == EntryKind::Func) {
        Func* head = static_cast<Func*>(e->p);
        name = head->name;
        if (!ns_used_lib_.empty() && !e->rt && head->ns && !head->runtime)
            if (auto it = ns_used_lib_.find(name); it != ns_used_lib_.end()) add_used_lib_cands(it->second, args, explicit_args, cands);
#if FTLC_CUDA
        if (using_call) using_overloads(e, head, unqualified, args, cands);
#else
        bool merged = using_call && using_overloads(e, head, args, cands);
#endif
        u32 at = two_phase_at(e, args, head, nullptr, cands.size(), callee);
        if (cxx() && e->value && !block_defaults_.empty()) {
            int scope = -1;
            for (const BlockDefaults& b : block_defaults_)
                if (b.f == head) scope = b.depth;
            if (scope >= 0) {
                cands.clear();
                for (const BlockDefaults& b : block_defaults_)
                    if (b.depth == scope && b.f->name == name) cands.push_back(b.f);
                if (cands.size() > 1) {
                    Func* f = pick_overload(cands, args, loc, "function", name);
                    return call_func(f, std::move(args), loc);
                }
                cands.clear();
            }
        }
        if (!cxx() || e->value
#if FTLC_CUDA
            || (at == UINT32_MAX && !head->next_overload && !adl && cands.empty()
                && !(head->hidden_in && head->hidden_in->is_class()))) {
#else
            || (at == UINT32_MAX && !head->next_overload && !adl && !merged && !(head->hidden_in && head->hidden_in->is_class()))) {
#endif
            if (!cxx()) return call_func(head, std::move(args), loc);
            cands.push_back(head);
            if (Func* f = pick_overload(cands, args, loc, nullptr, name)) return call_func(f, std::move(args), loc);
            return call_func(head, std::move(args), loc);
        }
        for (Func* f = head; f; f = f->next_overload)
            if (!late_overload(f->seq, f->ns, at, args)) cands.push_back(f);
        drop_unassociated_friends(cands, args);
    } else {
        TemplateDef* first = static_cast<TemplateDef*>(e->p);
        name = first->name;
        if (!ns_used_lib_at_.empty() && !e->rt && e->ns && ns_used_lib_at_.contains(u64(e->ns) << 32 | name))
            add_used_lib_cands(name, args, explicit_args, cands);
        u32 at = two_phase_at(e, args, explicit_args ? nullptr : first->plain, first, cands.size(), callee.line ? callee : loc);
        if (!explicit_args) {
            for (Func* f = first->plain; f; f = f->next_overload)
                if (!late_overload(f->seq, f->ns, at, args)) cands.push_back(f);
            if (e->ns != first->ns && first->name < table_.size())
                for (const Entry& o : table_[first->name])
                    if (o.kind == EntryKind::Func && o.ns == e->ns && o.depth == e->depth)
                        append_chain(cands, static_cast<Func*>(o.p), [](const Func*) { return true; });
        }
#if FTLC_CUDA
        const bool std_too = e->in_std || using_std_ || lib_using(first->name)
            || global_lib_usings_.contains(first->name);
#endif
        Vec<TemplateDef*> heads;
        if (!e->rt && first->name < table_.size())
            for (const Entry& o : table_[first->name])
                if (o.kind == EntryKind::Template && !o.rt && o.ns == e->ns && o.depth == e->depth
#if FTLC_CUDA
                    && (std_too || !o.in_std)
#endif
                    && !static_cast<TemplateDef*>(o.p)->is_class && !contains(heads, o.p))
                    heads.push_back(static_cast<TemplateDef*>(o.p));
        if (!contains(heads, first)) heads.insert(heads.begin(), first);
        Vec<TemplateDef*> seen;
        for (usize h = 0; h < heads.size(); ++h) {
            if (heads[h] != first && !explicit_args)
                append_chain(cands, heads[h]->plain, [&](const Func* f) { return !late_overload(f->seq, f->ns, at, args); });
        for (TemplateDef* td = heads[h]; td; td = td->next) {
            if (heads.size() > 1) {
                if (contains(seen, td)) break;
                seen.push_back(td);
            }
            if (late_overload(td->seq, td->ns, at, args)) continue;
#if !FTLC_CUDA
            user_tmpl |= !td->runtime && !td->ns && first->plain && first->plain->runtime && !in_runtime() && !explicit_args;
#endif
            if (ruled_out(td, args)) continue;
            Vec<TArg> bound = explicit_args ? *explicit_args : Vec<TArg>{};
            if (deduce(td, args, bound))
#if FTLC_CUDA
                if (Func* fi = instantiate_func(td, bound)) {
                    cands.push_back(fi);
                    user_tmpl |= !td->runtime && !td->ns && first->plain && first->plain->runtime && !in_runtime()
                        && !explicit_args;
                }
#else
                if (Func* fi = instantiate_func(td, bound)) cands.push_back(fi);
#endif
        }
        }
        drop_unassociated_friends(cands, args);
    }
    if (!unqualified && !in_runtime())
        erase_if(cands, [](Func* f) { return f->hidden_in && f->hidden_in->is_class(); });
#if FTLC_CUDA
    if (unqualified && !in_runtime() && pos_ < first_pass_end_ && cands.size() > 1) drop_undeclared_cands(cands);
    if (std_added && cands.size() > 1)
        erase_if(cands, [&](const Func* f) {
            return !f->runtime && f->inst_of && std::ranges::any_of(cands, [&](const Func* g) {
                return g->runtime && f->ty->params.size() == g->ty->params.size()
                    && std::ranges::equal(f->ty->params, g->ty->params,
                                          [](Type* x, Type* y) { return same_type_cv(x, y); });
            });
        });
#endif
    prefer_user_ = user_tmpl;
#if FTLC_CUDA
    if (std_only) erase_if(cands, [](const Func* f) { return f->hides_rt; });
    if (global_only && std::ranges::any_of(cands, [](const Func* g) { return !g->runtime; })
        && (!c_library_function(*e) || std::ranges::any_of(cands, [](const Func* g) { return g->c_runtime; })))
        erase_if(cands, [](const Func* g) { return g->runtime && !g->c_runtime; });
    auto not_of_std = [](const Expr* a) {
        return !a->ty->is_class() || !a->ty->sd || a->ty->sd->user_class || is_ld(a->ty);
    };
    if (e->rt && (unqualified || global_only) && !std_only
        && c_math_only(interner().intern(last_name(interner().name(name))), global_only)
        && std::ranges::all_of(args, not_of_std)) {
        const StringView word = interner().name(name);
        auto of_c = [&](const Func* g) { return in_c_math(word, g); };
        if (std::ranges::any_of(cands, of_c)) erase_if(cands, [&](const Func* g) { return g->runtime && !of_c(g); });
    }
    if (!in_runtime() && !std_only && cands.size() > 1) prefer_program_cands(cands, args, name, unqualified, loc);
#endif
    Func* f;
    {
        Override tmpls(overload_tmpls_, e->kind == EntryKind::Template ? static_cast<TemplateDef*>(e->p) : nullptr);
        Override explicits(overload_explicit_, explicit_args);
#if FTLC_CUDA
        auto pick = [&] { return (f = pick_overload(cands, args, loc, "function", name)) != nullptr; };
        if (!in_pattern_ || !any_of(args, [](const Expr* a) { return names_value_param(a, 1); })) pick();
        else if (!softly(pick)) return dependent_value_ref(loc);
#else
        f = pick_overload(cands, args, loc, "function", name);
#endif
    }
    return call_func(f, std::move(args), loc);
}

#if FTLC_CUDA
void Parser::add_own_cands(u32 sym, Vec<Expr*>& args, const Vec<TArg>* explicit_args, Vec<Func*>& cands) {
    for (usize i = 0; i < table_[sym].size(); ++i) {
        const Entry o = table_[sym][i];
        if (o.depth || o.member || ns_rank(o.ns) < 0) continue;
        if (view_filter_ && (anon_ns_hides(o.ns) || entry_hidden(sym, o))) continue;
        TemplateDef* first = o.kind == EntryKind::Template ? static_cast<TemplateDef*>(o.p) : nullptr;
        if (first && first->is_class) continue;
        if ((first || o.kind == EntryKind::Func) && !explicit_args)
            append_chain(cands, first ? first->plain : static_cast<Func*>(o.p),
                         [](const Func* f) { return !f->runtime; });
        for (TemplateDef* td = first; td; td = td->next) {
            if (td->runtime || ruled_out(td, args)) continue;
            Vec<TArg> bound = explicit_args ? *explicit_args : Vec<TArg>{};
            if (deduce(td, args, bound))
                if (Func* f = instantiate_func(td, bound); f && !contains(cands, f)) cands.push_back(f);
        }
    }
}

bool Parser::program_first(u32 sym, const Vec<Expr*>& args) {
    const bool list = !args.empty() && args[0]->kind == ExprKind::InitList;
    auto [known, fresh] = program_first_.try_emplace(u64(including_unit()) << 33 | u64(sym) << 1 | u64(list), false);
    if (fresh) known->second = find_program_first(sym, list);
    return known->second;
}

enum class StdGroup : u8 { None, Format, Since20, Since23, Algorithm, Numeric, Utility, Manipulator };

static StdGroup std_group(StringView name) {
    using enum StdGroup;
    static constexpr Pair<StringView, StdGroup> groups[] = {
        {"accumulate", Numeric}, {"adjacent_difference", Numeric}, {"adjacent_find", Algorithm}, {"all_of", Algorithm},
        {"any_of", Algorithm}, {"as_const", Utility}, {"assume_aligned", Since20}, {"binary_search", Algorithm},
        {"bind_back", Since23}, {"bind_front", Since20}, {"bit_cast", Since20}, {"bit_ceil", Since20},
        {"bit_floor", Since20}, {"bit_width", Since20}, {"byteswap", Since23}, {"clamp", Algorithm},
        {"cmp_equal", Since20}, {"cmp_greater", Since20}, {"cmp_greater_equal", Since20}, {"cmp_less", Since20},
        {"cmp_less_equal", Since20}, {"cmp_not_equal", Since20}, {"construct_at", Since20}, {"copy_if", Algorithm},
        {"copy_n", Algorithm}, {"count", Algorithm}, {"count_if", Algorithm}, {"countl_one", Since20},
        {"countl_zero", Since20}, {"countr_one", Since20}, {"countr_zero", Since20}, {"equal_range", Algorithm},
        {"erase", Since20}, {"erase_if", Since20}, {"exchange", Utility}, {"exclusive_scan", Numeric},
        {"find_end", Algorithm}, {"find_first_of", Algorithm}, {"find_if", Algorithm}, {"find_if_not", Algorithm},
        {"for_each", Algorithm}, {"for_each_n", Algorithm}, {"format", Format}, {"format_to", Format},
        {"format_to_n", Format}, {"formatted_size", Format}, {"forward_like", Since23}, {"gcd", Numeric},
        {"generate", Algorithm}, {"generate_n", Algorithm}, {"get_money", Manipulator}, {"get_time", Manipulator},
        {"has_single_bit", Since20}, {"in_range", Since20}, {"includes", Algorithm}, {"inclusive_scan", Numeric},
        {"inner_product", Numeric}, {"inplace_merge", Algorithm}, {"invoke_r", Since23}, {"iota", Numeric},
        {"is_partitioned", Algorithm}, {"is_sorted", Algorithm}, {"is_sorted_until", Algorithm}, {"lcm", Numeric},
        {"lerp", Since20}, {"lexicographical_compare_three_way", Since20}, {"make_shared_for_overwrite", Since20},
        {"make_unique_for_overwrite", Since20}, {"max_element", Algorithm}, {"merge", Algorithm}, {"midpoint", Since20},
        {"min_element", Algorithm}, {"minmax", Algorithm}, {"minmax_element", Algorithm},
        {"next_permutation", Algorithm}, {"none_of", Algorithm}, {"nth_element", Algorithm},
        {"partial_sort", Algorithm}, {"partial_sort_copy", Algorithm}, {"partial_sum", Numeric},
        {"partition", Algorithm}, {"partition_copy", Algorithm}, {"partition_point", Algorithm}, {"popcount", Since20},
        {"prev_permutation", Algorithm}, {"print", Format}, {"println", Format}, {"put_money", Manipulator},
        {"put_time", Manipulator}, {"quoted", Manipulator}, {"reduce", Numeric}, {"remove_copy", Algorithm},
        {"remove_copy_if", Algorithm}, {"remove_if", Algorithm}, {"replace", Algorithm}, {"replace_copy", Algorithm},
        {"replace_copy_if", Algorithm}, {"replace_if", Algorithm}, {"resetiosflags", Manipulator},
        {"reverse", Algorithm}, {"reverse_copy", Algorithm}, {"rotate", Algorithm}, {"rotate_copy", Algorithm},
        {"rotl", Since20}, {"rotr", Since20}, {"sample", Algorithm}, {"search_n", Algorithm},
        {"set_difference", Algorithm}, {"set_intersection", Algorithm}, {"set_symmetric_difference", Algorithm},
        {"set_union", Algorithm}, {"setbase", Manipulator}, {"setfill", Manipulator}, {"setiosflags", Manipulator},
        {"setprecision", Manipulator}, {"setw", Manipulator}, {"shift_left", Since20}, {"shift_right", Since20},
        {"shuffle", Algorithm}, {"sort", Algorithm}, {"ssize", Since20}, {"stable_partition", Algorithm},
        {"stable_sort", Algorithm}, {"start_lifetime_as", Since23}, {"to_address", Since20}, {"to_array", Since20},
        {"to_underlying", Since23}, {"transform", Algorithm}, {"transform_exclusive_scan", Numeric},
        {"transform_inclusive_scan", Numeric}, {"transform_reduce", Numeric}, {"unique", Algorithm},
        {"unique_copy", Algorithm}, {"unreachable", Since23}, {"upper_bound", Algorithm}};
    static_assert(std::ranges::is_sorted(groups, {}, &Pair<StringView, StdGroup>::first));
    const auto* at = std::ranges::lower_bound(groups, name, {}, &Pair<StringView, StdGroup>::first);
    return at != std::end(groups) && at->first == name ? at->second : None;
}

bool Parser::find_program_first(u32 sym, bool list) const {
    using enum StdGroup;
    const StringView name = interner().name(sym);
    const StringView word = name.substr(name.rfind(':') + 1);
    const StdGroup group = std_group(word);
    const int standard = chosen_standard();
    if (group == Format || (group == Since20 && standard < 2020) || (group == Since23 && standard < 2023)) return true;
    const char* headers = group == Numeric ? " numeric random execution "
        : group == Utility                 ? Cuda::on() ? nullptr : " utility execution "
        : group == Manipulator             ? " iomanip filesystem chrono "
        : !Cuda::on() && !math_included() && word != "abs" && std_math_name(name) ? " random valarray "
        : group != Algorithm && !(list && (name == "max" || name == "min")) ? nullptr
        : standard < 2020                  ? " algorithm regex valarray execution "
        : standard < 2023                  ? " algorithm regex valarray execution chrono format "
                                           : " algorithm regex valarray execution barrier chrono complex"
                                             " condition_variable filesystem format fstream future iomanip iostream"
                                             " istream memory ostream print spanstream sstream stacktrace stop_token"
                                             " syncstream thread ";
    auto shows_name = [&](const String& h) {
        return h.starts_with("bits/") || h.starts_with("ext/") || std::strstr(headers, (" " + h + " ").c_str());
    };
    if (headers && std::ranges::none_of(library_headers(), shows_name)) return true;
    return including_unit() != ~0u && library_headers_lack(lx_.lib_load, sym, library_headers());
}

bool Parser::library_chosen(u32 sym, const Entry* lib, Vec<Expr*>& args, const Vec<TArg>* explicit_args) {
    Vec<Func*> cands;
    auto best = [&] {
        Func* f = nullptr;
        const bool found = softly([&] {
            return (f = pick_overload(cands, args, peek().loc(), "function", sym)) != nullptr;
        });
        return found ? f : nullptr;
    };
    softly([&] { return add_own_cands(sym, args, explicit_args, cands), true; });
    if (cands.empty() || !best()) return true;
    if (program_first(sym, args) || (!std_visible(sym) && !c_library_function(*lib))) return false;
    const Entry found = *lib;
    softly([&] {
        if (found.kind == EntryKind::Func && !explicit_args)
            append_chain(cands, static_cast<Func*>(found.p), [](const Func* f) { return f->runtime; });
        if (found.kind == EntryKind::Template)
            add_template_cands(static_cast<TemplateDef*>(found.p), args, explicit_args, cands);
        return true;
    });
    if (const StringView name = interner().name(sym); !math_header() && !std_visible(sym) && std_math_name(name))
        erase_if(cands, [&](const Func* g) { return g->runtime && !in_c_math(name, g); });
    const Func* f = best();
    return f && f->runtime;
}

#endif
void Parser::add_used_lib_cands(u32 f, Vec<Expr*>& args, const Vec<TArg>* explicit_args, Vec<Func*>& cands) {
    const Entry* l = lookup_q(-2, f);
    if (!l || !l->rt) return;
    if (l->kind == EntryKind::Func && !explicit_args)
        append_chain(cands, static_cast<Func*>(l->p), [](const Func* g) { return g->runtime; });
    if (l->kind == EntryKind::Template) add_template_cands(static_cast<TemplateDef*>(l->p), args, explicit_args, cands);
}

void Parser::add_template_cands(TemplateDef* first, Vec<Expr*>& args, const Vec<TArg>* explicit_args, Vec<Func*>& cands) {
    if (first->is_class) return;
    if (!explicit_args)
        append_chain(cands, first->plain, [](const Func*) { return true; });
    usize n = 0;
    for (TemplateDef* td = first; td && n < 4096; td = td->next, ++n) {
        if (ruled_out(td, args)) continue;
        Vec<TArg> bound = explicit_args ? *explicit_args : Vec<TArg>{};
        if (deduce(td, args, bound))
            if (Func* fi = instantiate_func(td, bound); fi && !contains(cands, fi)) cands.push_back(fi);
    }
}

#if FTLC_CUDA
void Parser::using_overloads(const Entry* e, Func* head, bool unqualified, Vec<Expr*>& args, Vec<Func*>& cands) {
#else
bool Parser::using_overloads(const Entry* e, Func* head, Vec<Expr*>& args, Vec<Func*>& cands) {
#endif
    StringView q = interner().name(head->name);
    u32 n = interner().intern(q.substr(q.rfind(':') + 1));
#if FTLC_CUDA
    if (n >= table_.size()) return;
#else
    if (n >= table_.size()) return false;
#endif
    auto known = [&](Func* f) {
        Func* k = same_entity(f);
        for (Func* g = head; g; g = g->next_overload)
            if (same_entity(g) == k) return true;
        return any_of(cands, [&](Func* c) { return same_entity(c) == k; });
    };
#if !FTLC_CUDA
    usize before = cands.size();
#endif
    Vec<TemplateDef*> tmpls;
#if FTLC_CUDA
    const bool library = in_runtime() || (unqualified ? std_visible(n) : global_lib_usings_.contains(n));
#endif
    for (const Entry& o : table_[n])
#if FTLC_CUDA
        if (o.rt && !library && !c_library_function(o)) {
        } else if (o.kind == EntryKind::Func && o.ns == e->ns && o.depth == e->depth && o.p != e->p) {
#else
        if (o.kind == EntryKind::Func && o.ns == e->ns && o.depth == e->depth && o.p != e->p) {
#endif
            for (Func* f = static_cast<Func*>(o.p); f; f = f->next_overload)
                if (!known(f)) cands.push_back(f);
        } else if (o.kind == EntryKind::Template && o.ns == e->ns && o.depth == e->depth) {
            tmpls.push_back(static_cast<TemplateDef*>(o.p));
        }
    for (TemplateDef* td : tmpls) add_template_cands(td, args, nullptr, cands);
#if !FTLC_CUDA
    return cands.size() > before;
#endif
}

bool Parser::has_member_templates(Type* cls) {
    if (!cls->is_class()) return false;
    complete_lazy(cls);
    return has_member_templates_in(cls);
}

bool Parser::has_member_template_named(Type* cls, u32 name, int depth) {
    if (!cls->is_class() || depth > 32) return false;
    complete_lazy(cls);
    lazy_named(cls->sd, name);
    for (TemplateDef* m : cls->sd->member_templates)
        if (m->name == name && !m->is_class && !m->is_ctor) return true;
    return any_of(cls->sd->bases,
                               [&](const BaseSpec& b) { return has_member_template_named(b.ty, name, depth + 1); });
}

Pair<Type*, Type*> Parser::ambiguous_method(Type* cls, u32 name, const Vec<Func*>& cands) {
    const auto& um = cls->sd->using_members;
    if (contains(um, name)) return {};
    for (Func* m : cands)
        if (!m->cls || m->runtime || m->cls->sd == cls->sd) return {};
    for (usize i = 0; i < cands.size(); ++i)
        for (usize j = i + 1; j < cands.size(); ++j) {
            Type *a = cands[i]->cls, *b = cands[j]->cls;
            if (a->sd != b->sd && !is_base_of(a, b, nullptr) && !is_base_of(b, a, nullptr)) return {a, b};
            if (cands[i] == cands[j] && !cands[i]->is_static)
                for (Type* c = cls; c && c->is_class();) {
                    Type *first = nullptr, *next = nullptr;
                    for (const BaseSpec& bs : c->sd->bases)
                        if (bs.ty->sd == a->sd || is_base_of(a, bs.ty, nullptr)) {
                            if (first) return {first, bs.ty};
                            first = next = bs.ty;
                        }
                    c = next;
                }
        }
    return {};
}

bool Parser::implicit_assign_chosen(const Vec<Func*>& cands, Expr* dst, Expr* src) {
    Type* cls = dst->ty;
    if (!cxx() || in_runtime() || !cls->is_struct() || declares_copy_assign(cands, cls) || obj_const(dst) || obj_vol(dst)
        || obj_vol(src) || implicit_assign_deleted(cls, is_rvalue(src)))
        return false;
    Type* rt = unref(src->ty);
    if (!rt->is_struct() || (rt->sd != cls->sd && !is_base_of(cls, rt, nullptr))) return false;
    return none_of(cands, [&](Func* f) {
        if (f->ty->params.size() != f->hidden + 1u) return false;
        Type* x = unref(f->ty->params[f->hidden]);
        return x->is_struct() && x->sd != cls->sd && (x->sd == rt->sd || is_base_of(x, rt, nullptr));
    });
}

Expr* Parser::method_call_impl(Expr* obj, u32 name, Vec<Expr*>& args, SrcLoc loc, bool user_site, Func** resolved) {
    if (obj->ty->is_owning()) return owning_member_call(obj, name, args, loc, nullptr);
    if (name == S_operator_call && obj->ty->is_class() && obj->ty->sd->is_closure
        && generic_lambdas_.contains(obj->ty->sd)) {
        Expr* self = qual_self_.first == obj ? qual_self_.second : obj;
        Func* f = instantiate_generic_lambda(obj->ty, args, loc, nullptr, self);
        if (f->ty->params.size() == f->hidden + args.size())
            for (usize i = 0; i < args.size(); ++i)
                if (Type* p = f->ty->params[f->hidden + i]; !same_type(unref(p), Types::unqual(args[i]->ty))
                    && conv_seq(f, p, args[i], false).kind == ConvSeq::Bad)
                    fatal(loc, "no matching call to the lambda: argument %zu cannot be converted to '%s'", i + 1,
                          Types::display(p).c_str());
        Vec<Expr*> full{self};
        full.insert(full.end(), args.begin(), args.end());
        return call_func(f, std::move(full), loc, true);
    }
    Scratch<Func*> cand_buf(func_scratch_);
    Vec<Func*>& cands = cand_buf.v;
    collect_methods(obj->ty, name, cands);
    if (conv_ref_) [[unlikely]] {
        if (Type* target = exchange(conv_alias_, nullptr)) {
            if (cands.empty()) {
                name = interner().intern("operator " + Types::str(Types::unqual(target->base)));
                collect_methods(obj->ty, name, cands);
            }
            erase_if(cands, [&](Func* m) {
                Type* r = m->ty->base;
                return r->kind != TypeKind::Ref || r->rref != target->rref
                    || (r->pcv | r->base->cv) != (target->pcv | target->base->cv);
            });
        }
        auto kind = [](Func* m) { return m->ty->base->kind != TypeKind::Ref ? 1 : m->ty->base->rref ? 3 : 2; };
        if (any_of(cands, [&](Func* m) { return kind(m) == conv_ref_; }))
            erase_if(cands, [&](Func* m) { return kind(m) != conv_ref_; });
        conv_ref_ = 0;
    }
    if (!deferred_constraints_.empty()) [[unlikely]]
        erase_if(cands, [&](Func* m) { return m->req_pos && !deferred_constraint_holds(m); });
    if (cands.size() > 1 && obj->ty->is_class() && obj->ty->sd->bases.size() > 1)
        if (auto amb = ambiguous_method(obj->ty, name, cands); amb.first && ambiguous_member(obj->ty, name, amb, loc))
            return int_lit(0, int_type, loc);
    Expr* self_obj = qual_self_.first == obj ? qual_self_.second : obj;
    Vec<Expr*> full;
    full.reserve(args.size() + 1);
    if (obj->ty->is_class() && has_member_templates(obj->ty)) {
        full.push_back(self_obj);
        full.insert(full.end(), args.begin(), args.end());
        add_member_templates(obj->ty, name, full, cands, true);
    }
    LibLookup lib_how = obj->ty->is_class() && lib_base_type(obj->ty) ? lib_lookup(obj->ty, name) : LibLookup::Plain;
    if (lib_how == LibLookup::Ambiguous && ambiguous_member(obj->ty, name, {lib_base_type(obj->ty), obj->ty}, loc))
        return int_lit(0, int_type, loc);
    if (lib_how == LibLookup::Joined && (!cands.empty() || declares_deleted(obj->ty->sd, name)))
        owning_candidates(obj, name, args, cands);
    struct Probe {
        Type* t;
        Func* gi;
        usize q0, q1;
    };
    Vec<Probe> probes;
    if (name == S_operator_call && obj->ty->is_class() && !obj->ty->sd->bases.empty()) {
        Vec<Type*> work{obj->ty};
        while (!work.empty()) {
            Type* t = work.back();
            work.pop_back();
            if (t != obj->ty && t->sd->is_closure && generic_lambdas_.contains(t->sd)) {
                GenericLambda* g = generic_lambdas_.at(t->sd);
                erase_if(cands, [&](Func* m) { return m->cls && m->cls->sd == t->sd; });
                usize n_inst = g->inst.size(), q0 = lazy_queue_.size();
                Func* gi = nullptr;
                if (softly(
                        [&] {
                            gi = instantiate_generic_lambda(t, args, loc, nullptr, obj);
                            return true;
                        },
                        true
                    )
                    && gi && (gi->body || late_lambdas_.contains(gi) || g->inst.size() == n_inst)) {
                    cands.push_back(gi);
                    if (g->inst.size() > n_inst) probes.push_back({t, gi, q0, lazy_queue_.size()});
                } else if (g->inst.size() > n_inst) {
                    for (auto& [k, f] : g->inst)
                        if (f == gi || !f->body) {
                            Func* bad = f;
                            t->sd->methods.vec.erase_value(bad);
                            erase_if(g->inst, [&](auto& kv) { return kv.second == bad; });
                            break;
                        }
                }
            }
            for (const BaseSpec& b : t->sd->bases) work.push_back(b.ty);
        }
    }
    if (cands.empty() && lib_how != LibLookup::Hidden && obj->ty->is_class() && lib_base_type(obj->ty)) {
        Expr* lb = lib_subobject(obj);
        return owning_member_call(lb, name, args, loc, nullptr);
    }
    if (cands.empty() && args.size() == 1 && obj->ty->is_class()) {
        StringView n = interner().name(name);
        int want = n == "operator==" ? 1 : n == "operator<=>" ? 2 : 0;
        Type* with = nullptr;
        static const u32 sym_cmp3 = interner().intern("operator<=>");
        auto friend_only = [&](StructDef* sd) {
            return contains(befrienders_[name], sd)
                || (want == 1 && !sd->default_eq && contains(befrienders_[sym_cmp3], sd));
        };
        for (Type* t = want ? obj->ty : nullptr; t && t->is_class() && !with;) {
            if (t->sd->default_cmp >= want && !friend_only(t->sd)) with = t;
            Type* next = nullptr;
            for (const BaseSpec& b : t->sd->bases)
                if (!b.is_virtual && !next) next = b.ty;
            t = next;
        }
        Expr* r = args[0]->ty->kind == TypeKind::Ref ? deref(args[0], loc) : args[0];
        u32 off = 0;
        if (with && r->ty->is_class() && (same_type(r->ty, with) || is_base_of(with, r->ty, &off))) {
            auto as_base = [&](Expr* e) {
                return same_type(e->ty, with) ? e : deref(upcast(addr_of(materialize(e)), with, true), loc);
            };
            if (want == 1)
                if (Expr* dc = defaulted_compare(ExprKind::Eq, as_base(obj), as_base(r), loc)) return dc;
            if (want == 2) return three_way(as_base(obj), as_base(r), loc);
        }
    }
    Type* surr_fty = nullptr;
    SmallVec<ConvSeq, 4> surr_seqs;
    bool surr_amb = false;
    Func* surr = name == S_operator_call && obj->ty->is_class() && !obj->ty->sd->is_closure
        ? surrogate_pick(obj, args, &surr_fty, &surr_seqs, &surr_amb)
        : nullptr;
    if (cands.empty() && surr) {
        if (!deleted_fns_.empty()) {
            Vec<Expr*> full{obj};
            full.insert(full.end(), args.begin(), args.end());
            deleted_operator_check(name, full, loc);
        }
        return surrogate_call(surr, surr_fty, obj, args, surr_amb, loc);
    }
    if (args.size() == 1 && obj->ty->is_class() && name == S_assign
        && ((cands.empty() && member_templates_named(obj->ty->sd, name).empty())
            || implicit_assign_chosen(cands, obj, args[0]))) {
        Var* p = new_temp(ptr(obj->ty), loc);
        Expr* self = un(ExprKind::Deref, obj->ty, var_ref(p, loc));
        Expr* r = args[0]->ty->kind == TypeKind::Ref ? deref(args[0], loc) : args[0];
        return comma(comma(assign(var_ref(p, loc), addr_of(obj)), assign(self, r)),
                     un(ExprKind::Deref, obj->ty, var_ref(p, loc)));
    }
    if (cands.empty() && name == S_operator_call && obj->ty->is_struct()) {
        if (is_function_wrapper(obj->ty)) return call_function(obj, args, loc);
        for (const BaseSpec& b : obj->ty->sd->bases)
            if (is_function_wrapper(b.ty)) return call_function(base_subobject(obj, b), args, loc);
    }
    if (cands.empty()) {
        if (sfinae_fails()) return int_lit(0, int_type, loc);
        StringView n = interner().name(name);
        if (obj->ty->is_class() && !member_templates_named(obj->ty->sd, name).empty()) {
            Vec<Expr*> full{obj};
            full.insert(full.end(), args.begin(), args.end());
            pick_overload(cands, full, loc, "member function", name);
        }
        Vec<Expr*> operands{obj};
        operands.insert(operands.end(), args.begin(), args.end());
        deleted_member_check(obj->ty, name, &operands, loc);
        if (!diag_quiet()) suggest_member(obj->ty, n);
        member_entities(obj->ty, n, loc);
        fatal(loc, "no member function named '{}' in '{}'", n, Types::display(Types::unqual(obj->ty)));
    }
    if (any_of(cands, [](Func* c) { return c->ref_qual != 0; })) {
        bool rv = false;
        Vec<Func*> kept = ref_qual_viable(cands, obj, &rv);
        if (kept.empty()) {
            if (surr) return surrogate_call(surr, surr_fty, obj, args, surr_amb, loc);
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            if (auto it = deleted_fns_.find(name); it != deleted_fns_.end() && !in_deleted_check_) {
                Vec<Func*> del;
                for (Func* d : it->second)
                    if (d->cls && cands[0]->cls && d->cls->sd == cands[0]->cls->sd) del.push_back(d);
                if (Vec<Func*> dk = ref_qual_viable(del, obj, nullptr); !dk.empty()) {
                    Vec<Expr*> operands{obj};
                    operands.insert(operands.end(), args.begin(), args.end());
                    bool ok;
                    Func* g = deleted_repick(dk, operands, loc, "member function", name, false, &ok);
                    if (ok && g) deleted_call(g, loc, "member function");
                }
            }
            StringView n = interner().name(name);
            bool want_rv = cands[0]->ref_qual == 2;
            fatal(loc, "'this' argument to member function '{}' is {}, but the function has {} ref-qualifier",
                  n, rv ? "an rvalue" : "an lvalue", want_rv ? "an '&&'" : "an '&'");
        }
        cands = std::move(kept);
    }
    full.clear();
    full.push_back(any_of(cands, [](const Func* c) { return c->xobj; }) ? self_obj : obj);
    full.insert(full.end(), args.begin(), args.end());
    if (surr) {
        Func* m = nullptr;
        if (!softly([&] { return (m = pick_overload(cands, full, loc, "member function", name, true)) != nullptr; })
            || (has_this(m) && !m->const_method && obj_const(obj)))
            return surrogate_call(surr, surr_fty, obj, args, surr_amb, loc);
        usize p = sret_count(m) + (has_this(m) || m->xobj ? 1 : 0);
        bool worse = false;
        for (usize i = 0; i < args.size() && i < surr_seqs.size(); ++i) {
            ConvSeq e;
            e.kind = ConvSeq::Ellipsis;
            worse |= compare_ics(p + i < m->ty->params.size() ? conv_seq(m, m->ty->params[p + i], args[i], false) : e, surr_seqs[i]) < 0;
        }
        if (worse) return surrogate_call(surr, surr_fty, obj, args, true, loc);
    }
    Func* f = pick_overload(cands, full, loc, "member function", name, true);
    if (f->intrinsic_member)
        return owning_member_call(lib_subobject(obj), name, args, loc, f);
    for (usize k = probes.size(); k-- > 0;) {
        const Probe& pr = probes[k];
        if (pr.gi == f || pr.q1 > lazy_queue_.size() || (f->inst_of != nullptr) || generic_lambdas_.contains(f->cls ? f->cls->sd : nullptr)
            || f->ty->params.size() != pr.gi->ty->params.size())
            continue;
        bool same = true;
        for (usize i = f->hidden; i < f->ty->params.size() && same; ++i)
            same = same_type(f->ty->params[i], pr.gi->ty->params[i]);
        if (!same) continue;
        usize kept = pr.q0;
        for (usize i = pr.q0; i < pr.q1; ++i)
            if (lazy_queue_[i]->queued_by == pr.gi && !lazy_queue_[i]->body) lazy_queue_[i]->queued = false;
            else lazy_queue_[kept++] = lazy_queue_[i];
        lazy_queue_.erase(lazy_queue_.begin() + kept, lazy_queue_.begin() + pr.q1);
        GenericLambda* g = generic_lambdas_.at(pr.t->sd);
        pr.t->sd->methods.vec.erase_value(pr.gi);
        erase_if(g->inst, [&](auto& kv) { return kv.second == pr.gi; });
    }
    if (user_site) check_func_access(obj->ty, f, loc);
    if (resolved) *resolved = f;
    if (f->is_virtual && !qualified_call_) return virtual_call(f, full, loc);
    return call_func(f, std::move(full), loc, true);
}

Func* Parser::surrogate_pick(Expr* obj, const Vec<Expr*>& args, Type** fty_out, SmallVec<ConvSeq, 4>* best_seqs, bool* amb) {
    Func* best = nullptr;
    SmallVec<ConvSeq, 4> seqs;
    *amb = false;
    Vec<Func*> convs, hiders;
    conversion_functions(Types::unqual(obj->ty), convs, hiders);
    for (Func* m : convs) {
        Type* r = m->ty->base;
        if (!r || m->is_explicit || (obj_const(obj) && !m->const_method) || ref_qual_viable({m}, obj, nullptr).empty()) continue;
        if (r->kind == TypeKind::Ref) r = r->base;
        Type* fty = r->kind == TypeKind::Func ? r : r->is_ptr() && r->base->kind == TypeKind::Func ? r->base : nullptr;
        if (!fty || (fty->params.size() != args.size() && !(fty->variadic && fty->params.size() <= args.size())))
            continue;
        seqs.clear();
        for (usize i = 0; i < fty->params.size() && (seqs.empty() || seqs.back().viable()); ++i)
            seqs.push_back(implicit_seq(args[i], fty->params[i]));
        if (!seqs.empty() && !seqs.back().viable()) continue;
        bool better = !best, worse = false;
        for (usize i = 0; best && i < seqs.size() && i < best_seqs->size(); ++i) {
            int o = compare_ics(seqs[i], (*best_seqs)[i]);
            better |= o > 0, worse |= o < 0;
        }
        if (better && !worse) best = m, *fty_out = fty, *best_seqs = seqs, *amb = false;
        else if (better == worse) *amb = true;
    }
    return best;
}

Expr* Parser::surrogate_call(Func* m, Type* fty, Expr* obj, Vec<Expr*>& args, bool amb, SrcLoc loc) {
    if (amb) {
        if (sfinae_fails()) return int_lit(0, int_type, loc);
        fatal(loc, "call to 'operator()' of '{}' is ambiguous", Types::display(Types::unqual(obj->ty)));
    }
    check_func_access(obj->ty, m, loc);
    Expr* fp = conversion_call(m, obj, loc);
    if (fp->ty->kind == TypeKind::Ref) fp = deref(fp, loc);
    if (fp->ty->kind == TypeKind::Func) fp = addr_of(fp);
    return call_through_pointer(fp, fty, args, loc);
}

Vec<Func*> Parser::ref_qual_viable(const Vec<Func*>& cands, const Expr* obj, bool* is_rv) {
    bool rv = false;
    for (const Expr* o = obj;;) {
        const Expr* last = comma_last(o);
        bool lv = lvalue_like(o) || (o->kind == ExprKind::Comma && last->kind != ExprKind::Var && lvalue_like(last));
        if (o->xvalue || last->xvalue || !lv || (last->kind == ExprKind::Var && last->var->prvalue)) {
            rv = true;
            break;
        }
        if (last->kind != ExprKind::Member) break;
        o = last->a;
    }
    if (is_rv) *is_rv = rv;
    bool oc = obj_const(obj);
    Vec<Func*> kept;
    for (Func* c : cands)
        if (c->ref_qual == 2 ? rv : c->ref_qual != 1 || const_lref_obj(c) || !rv) kept.push_back(c);
    bool own = !in_runtime() && none_of(kept, [](Func* c) { return c->runtime; });
    if (rv && !own
        && any_of(kept, [&](Func* c) { return c->ref_qual == 2 && (c->const_method || !oc); }))
        erase_if(kept, [](Func* c) { return c->ref_qual == 1; });
    return kept;
}

u64 Parser::no_user_op_key(u32 sym, const Vec<Expr*>& operands, NoUserOp& k, bool exact, bool any) {
    if (operands.empty() || operands.size() > 2) return 0;
    bool an_enum = any;
    for (const Expr* o : operands) {
        if (any) break;
        const Type* t = o->ty && o->ty->kind == TypeKind::Ref ? o->ty->base : o->ty;
        if (!t || t->is_class() || !(t->is_enum || (t->is_arith() && !null_ptr_const(o)))) return 0;
        an_enum |= t->is_enum;
    }
    if (!an_enum) return 0;
    k = {};
    k.sym = sym;
    u32 flags = 0;
    for (usize i = 0; i < operands.size(); ++i) {
        const Expr* o = operands[i];
        k.ty[i] = o->ty;
        flags |= (lvalue_like(o) | u32(o->xvalue) << 1 | u32(o->bit_width != 0) << 2 | u32(obj_const(o)) << 3) << (4 * i);
        flags |= u32(any && null_ptr_const(o)) << (20 + i);
    }
    k.vis = UINT32_MAX;
    if (!user_using_pos_.empty() && !using_visible(user_using_pos_.back()))
        k.vis = u32(std::upper_bound(user_using_pos_.begin(), user_using_pos_.end(), pos_) - user_using_pos_.begin());
    flags |= u32(in_runtime()) << 8 | u32(exact) << 9 | u32(nss_.size() > 1) << 10 | u32(type_lookup_) << 11
           | u32(pos_ >= demand_from_ && in_demand_range(pos_)) << 12 | u32(operands.size()) << 13;
    k.flags = flags;
    k.ns = cur_ns_;
    k.floor = floor_;
    k.cls = cur_class_;
    k.body = body_class_;
    u64 h = sym * 0x9E3779B97F4A7C15ull ^ flags ^ u64(cur_ns_) << 20 ^ u64(floor_) << 40 ^ u64(k.vis) << 50;
    for (const Type* x : {k.ty[0], k.ty[1], k.cls, k.body}) h = (h ^ reinterpret_cast<uptr>(x)) * 0x100000001B3ull;
    return h | 1;
}

bool Parser::NoUserOp::same(const NoUserOp& o) const {
    return sym == o.sym && ns == o.ns && floor == o.floor && flags == o.flags && vis == o.vis && ty[0] == o.ty[0]
        && ty[1] == o.ty[1] && cls == o.cls && body == o.body;
}

Vec<Entry> Parser::directive_mates(u32 sym, const Entry* e) {
    Vec<Entry> more;
    if (!e || e->rt || !cxx() || in_runtime() || sym >= table_.size()
        || none_of(table_[sym],
                                [&](const Entry& o) { return &o != e && (!o.rt || user_in(o)) && o.p != e->p; }))
        return more;
#if FTLC_CUDA
#else
    Vec<u32> nom;
    for (u32 k = cur_ns_;; k = nss_[k].parent) {
        for (usize i = 0; i < nss_[k].usings.size(); ++i)
            if (using_visible(nss_[k].using_pos[i])) nom.push_back(nss_[k].usings[i]);
        if (!k) break;
    }
    for (auto [d, u] : block_usings_) nom.push_back(u);
    for (usize i = 0; i < nom.size(); ++i)
        for (usize j = 0; j < nss_[nom[i]].usings.size(); ++j)
            if (u32 u = nss_[nom[i]].usings[j]; !contains(nom, u)) nom.push_back(u);
#endif
#if FTLC_CUDA
#else
    auto nominated = [&](u32 n) { return contains(nom, n) || contains(nom, ns_effective(n)); };
    bool via = nominated(e->ns);
#endif
#if !FTLC_CUDA
    u32 at = via ? ns_effective(e->ns) : 0;
    while (at && !encloses(at, cur_ns_)) at = ns_effective(nss_[at].parent);
#endif
#if FTLC_CUDA
    const u32 found_in = e->depth ? UINT32_MAX : shown_in(e->ns);
#else
    auto meet = [&](u32 n) {
        for (n = ns_effective(n); n && !encloses(n, cur_ns_);) n = ns_effective(nss_[n].parent);
        return n;
    };
    u32 en = !via && e->depth == 0 ? ns_effective(e->ns) : UINT32_MAX;
#endif
    for (const Entry& o : table_[sym])
#if FTLC_CUDA
        if (&o != e && (!o.rt || user_in(o)) && o.p != e->p && o.depth == e->depth
            && (o.ns == e->ns || (found_in != UINT32_MAX && shown_in(o.ns) == found_in)))
#else
        if (&o != e && (!o.rt || (via && user_in(o))) && o.p != e->p
            && (((via || o.ns == e->ns)
                 && ((o.depth == 0 && (nominated(o.ns) || (via && ns_effective(o.ns) == at)))
                     || (o.ns == e->ns && o.depth == e->depth)))
                || (en != UINT32_MAX && o.depth == 0 && nominated(o.ns) && meet(o.ns) == en)))
#endif
            more.push_back(o);
    return more;
}

Expr* Parser::user_operator_impl(StringView op, Vec<Expr*> operands, SrcLoc loc, bool exact) {
    u32 sym = interner().intern(op);
    for (Expr* o : operands)
        if (o->ty->is_struct() && o->ty->sd->lazy) [[unlikely]]
            complete_lazy(o->ty);
    if (cxx())
        if (Expr* r = contig_iter_operator(op, operands, loc)) return r;
    if (op == "operator[]" && lib_lookup(operands[0]->ty, sym) == LibLookup::Joined) {
        Expr* obj = operands.front();
        operands.erase(operands.begin());
        return method_call(obj, sym, operands, loc);
    }
    NoUserOp nk;
    u64 nkey = cxx() ? no_user_op_key(sym, operands, nk, exact) : 0;
    if (!nkey) return user_operator_found(sym, std::move(operands), loc, exact);
    u64 gen_before = lookup_gen_;
    u32 access_before = access_asked_;
    int diags_before = diag_errors() + diag_warnings();
    if (auto it = no_user_op_.find(nkey); it != no_user_op_.end() && it->second.gen == lookup_gen_ && it->second.same(nk)) {
        if (verify_memos() && user_operator_found(sym, std::move(operands), loc, exact)) [[unlikely]]
            fatal(loc, "internal: stale negative operator cache ({})", op);
        return nullptr;
    }
    Expr* r = user_operator_found(sym, std::move(operands), loc, exact);
    if (!r && lookup_gen_ == gen_before && access_asked_ == access_before
        && diag_errors() + diag_warnings() == diags_before) {
        nk.gen = lookup_gen_;
        no_user_op_[nkey] = nk;
    }
    return r;
}

Expr* Parser::user_operator_found(u32 sym, Vec<Expr*> operands, SrcLoc loc, bool exact) {
    bool pick_only = exchange(pick_only_, false);
    auto plain_none = [&] {
        return !verify_memos() && std::ranges::all_of(operands, [](Expr* o) {
            Type* t = o->ty->kind == TypeKind::Ref ? o->ty->base : o->ty;
            return t->is_enum ? !Types::unqual(t)->param_named : t->is_arith();
        });
    };
    bool lean = !exchange(no_lean_, false) && plain_none();
    auto full = [&] {
        no_lean_ = true, pick_only_ = pick_only;
        return user_operator_found(sym, std::move(operands), loc, exact);
    };
    Scratch<Func*> cand_buf(func_scratch_);
    Vec<Func*>& cands = cand_buf.v;
    cands.reserve(16);
    if (operands[0]->ty->is_class()) {
        collect_methods(operands[0]->ty, sym, cands);
        if (cands.size() > 1 && operands[0]->ty->sd->bases.size() > 1)
            if (auto [a, b] = ambiguous_method(operands[0]->ty, sym, cands); a) {
                StringView n = interner().name(sym);
                fatal(loc, "member '{}' is ambiguous: found in base classes '{}' and '{}' of '{}'", n, Types::display(a), Types::display(b),
                      Types::display(operands[0]->ty));
            }
        add_member_templates(operands[0]->ty, sym, operands, cands, true);
        if (any_of(cands, [](Func* c) { return c->ref_qual != 0; }))
            cands = ref_qual_viable(cands, operands[0], nullptr);
    }
    const Entry* e = lookup(sym);
    auto add = [&](Func* f) {
        if (!contains(cands, f)) cands.push_back(f);
    };
    bool no_class = none_of(operands, [](Expr* o) { return o->ty->is_struct(); });
    auto add_chain = [&](Func* f) {
        if (lean) return;
        auto ix = no_class && cands.empty() && !overload_index_.empty() ? overload_index_.find(f) : overload_index_.end();
        if (ix != overload_index_.end()) {
            Type* given[2] = {};
            for (usize i = 0; i < 2 && i < operands.size(); ++i)
                if (operands[i]->ty->is_arith()) given[i] = Types::unqual(operands[i]->ty);
            for (const auto& r : ix->second.rows)
                if (!(given[0] && r.enums[0] && r.enums[0] != given[0]) && !(given[1] && r.enums[1] && r.enums[1] != given[1]))
                    cands.push_back(r.f);
            return;
        }
        append_chain(cands, f, [](const Func*) { return true; });
    };
    auto add_entry = [&](const Entry* x) {
        if (x && x->kind == EntryKind::Func) {
            add_chain(static_cast<Func*>(x->p));
        } else if (x && x->kind == EntryKind::Template) {
            TemplateDef* first = static_cast<TemplateDef*>(x->p);
            add_chain(first->plain);
            for (TemplateDef* td = first; td; td = td->next) {
                Vec<TArg> bound;
                if (!ruled_out(td, operands) && deduce(td, operands, bound))
                    if (Func* fi = instantiate_func(td, bound)) add(fi);
            }
        }
    };
    add_entry(e);
    if (!lean)
        for (const Entry& o : directive_mates(sym, e)) add_entry(&o);
    auto library_type = [](Type* t) {
        return t->is_owning() || (t->kind == TypeKind::Struct && t->sd->tmpl && t->sd->tmpl->runtime);
    };
    auto befriends = [&](Expr* o) {
        Type* t = unref(o->ty);
        if (!library_type(t) || !t->sd) return false;
        auto it = befrienders_.find(plain_name(sym));
        return it != befrienders_.end() && contains(it->second, t->sd);
    };
    if (nss_.size() > 1 || !friend_tmpls_.empty() || in_runtime() || (e && !e->rt && any_of(operands, befriends)))
        adl_cands(sym, operands, e, nullptr, cands);
    if (std::all_of(operands.begin(), operands.end(), [&](Expr* o) { return library_type(o->ty); })) {
        if (sym < table_.size())
            for (usize i = table_[sym].size(); i-- > 0;)
                if (const Entry* x = &table_[sym][i]; x != e && x->rt && x->depth == 0) add_entry(x);
        erase_if(cands, [&](Func* f) {
            if (has_this(f)) return false;
            for (usize i = 0; i < operands.size(); ++i) {
                usize pi = f->hidden + i;
                if (pi >= f->ty->params.size()) break;
                Type* p = unref(f->ty->params[pi]);
                Type* o = operands[i]->ty;
                if (p->is_class() && o->is_class() && p->sd->tmpl && p->sd->tmpl == o->sd->tmpl
                    && ns_effective(p->sd->ns)) continue;
                if (p->is_class() && !(o->is_class() && (o->sd == p->sd || is_base_of(p, o, nullptr)))) return true;
            }
            return false;
        });
    }
#if FTLC_CUDA
    if (cands.size() > 1) {
        static const UnorderedSet<StringView> containers = {
            "map", "multimap", "set", "multiset", "unordered_map", "unordered_multimap", "unordered_set",
            "unordered_multiset", "list", "forward_list", "deque", "array", "stack", "queue"};
        std::erase_if(cands, [&](Func* f) {
            if (!f->runtime || has_this(f)) return false;
            for (usize i = 0; i < operands.size() && f->hidden + i < f->ty->params.size(); ++i) {
                Type *p = unref(f->ty->params[f->hidden + i]), *o = unref(operands[i]->ty);
                const TemplateDef* c = p->is_class() ? instance_template(Types::unqual(p)) : nullptr;
                if (!c || !c->runtime || !containers.contains(interner().name(c->name))) continue;
                if (!o->is_class() || (o->sd != p->sd && !is_base_of(p, o, nullptr))) return true;
            }
            return false;
        });
    }
#endif
    auto erase_from = [&](usize from, auto drop) {
        cands.erase(std::remove_if(cands.begin() + from, cands.end(), drop), cands.end());
    };
    auto exact_only = [&](usize from) {
        if (!exact) return;
        erase_from(from, [&](Func* f) {
            for (usize i = has_this(f) ? 1 : 0; i < operands.size(); ++i) {
                usize pi = f->hidden + i - (has_this(f) ? 1 : 0);
                if (pi >= f->ty->params.size()) break;
                Type* p = unref(f->ty->params[pi]);
                Type* o = operands[i]->ty;
                if (!p->is_class() || !(p->sd == o->sd || is_base_of(p, o, nullptr))) return true;
            }
            return false;
        });
    };
    auto drop_hidden = [&](usize from) {
        auto class_friend = [](Func* f) { return f->hidden_in && f->hidden_in->is_class(); };
        if (std::none_of(cands.begin() + from, cands.end(), class_friend)) return;
        const AdlSet& as = adl_set(operands);
        erase_from(from, [&](Func* f) {
            return class_friend(f) && !contains(as.classes, f->hidden_in->sd, &Type::sd);
        });
    };
    Scratch<Func*> viable_buf(func_scratch_);
    Vec<Func*>& viable = viable_buf.v;
    if (lean && !plain_none()) return full();
    if (no_class && !lean) keep_operand_matches(cands, 0, operands, viable);
    if (!no_class || !viable.empty()) {
        viable.clear();
        exact_only(0);
        drop_hidden(0);
        keep_operand_matches(cands, 0, operands, viable);
    }
    auto string_exact = [&](Vec<Func*>& v) {
        static constexpr StringView ops[] = {"operator+", "operator==", "operator!=", "operator<", "operator>",
                                             "operator<=", "operator>="};
        StringView name = interner().name(sym);
        if (operands.size() != 2 || !contains(ops, name)) return;
        bool str = false;
        for (Expr* o : operands) {
            Type* t = Types::unqual(unref(o->ty));
            Type* b = t->kind == TypeKind::Ptr || t->kind == TypeKind::Array ? Types::unqual(t->base) : nullptr;
            str |= t->is_string();
            if (!t->is_string() && !(b && b->kind == TypeKind::Char && b->alt == 0)
                && !(t->kind == TypeKind::Char && t->alt == 0 && name == "operator+"))
                return;
        }
        if (str)
            erase_if(v, [&](Func* f) {
                if (f->runtime || sret_count(f) + 2 > f->ty->params.size()) return false;
                for (usize i = 0; i < 2; ++i)
                    if (conv_seq(f, f->ty->params[sret_count(f) + i], operands[i], i == 0 && has_this(f)).kind
                        != ConvSeq::Standard)
                        return true;
                return false;
            });
    };
    string_exact(viable);
    auto beaten = [&](Vec<Func*>& v) {
        if (v.size() > 1 && none_of(operands, [&](Expr* o) { return lacks_conversions(unref(o->ty)); }))
            erase_if(v, [&](Func* c) { return builtin_vs(c, sym, operands) < 0; });
    };
    beaten(viable);
    bool str_forms = !viable.empty() && operands.size() == 2 && unref(operands[0]->ty)->is_string()
        && operands[1]->kind != ExprKind::InitList && interner().name(sym) == "operator+=";
    if (str_forms) {
        Vec<Expr*> one{operands[1]};
        owning_candidates(operands[0], interner().intern("__ftl_operand"), one, viable);
    }
    Func* f = viable.empty() ? nullptr : pick_overload(viable, operands, loc, op_what, sym);
    if (str_forms && f && f->intrinsic_member) return nullptr;
    if (!f && e && sym < table_.size() && nss_.size() > 1) {
        usize n = cands.size();
        for (usize i = table_[sym].size(); i-- > 0;) {
            const Entry* x = &table_[sym][i];
            if (x != e && x->depth == 0 && ns_rank(x->ns) >= 0 && (x->kind == EntryKind::Template || x->rt)) add_entry(x);
        }
        auto plain = [](const Func* c) { return !c->runtime && !c->inst_of && !c->hidden_in; };
        cands.erase(std::remove_if(cands.begin() + n, cands.end(), plain), cands.end());
        exact_only(n);
        drop_hidden(n);
        if (lean && !plain_none()) return full();
        if (cands.size() > n && !lean) {
            keep_operand_matches(cands, n, operands, viable);
            string_exact(viable);
            beaten(viable);
            if (!viable.empty()) f = pick_overload(viable, operands, loc, op_what, sym);
        }
    }
    if (!f) {
        if (!deleted_fns_.empty()) deleted_operator_check(sym, operands, loc);
        return nullptr;
    }
    if (f->default_cmp_fn && defaulted_cmp_deleted(f, loc))
        fatal(loc, "call to deleted function '{}'", Types::signature(f));
    if (int b = builtin_vs(f, sym, operands); b <= 0) {
        if (b < 0) return nullptr;
        if (sfinae_fails()) return int_lit(0, int_type, loc);
#if FTLC_CUDA
        for (usize i = 0; i < 2; ++i)
            if (conv_seq(f, f->ty->params[sret_count(f) + i], operands[i], i == 0 && has_this(f)).kind == ConvSeq::User)
                fatal(loc, "call to '{}' is ambiguous: the built-in operator matches as well", interner().name(sym));
#else
        StringView n = interner().name(sym);
        fatal(loc, "call to '{}' is ambiguous: the built-in operator matches as well", n);
#endif
    }
    last_op_fn_ = f;
    if (pick_only) return operands[0];
    if (f->cls)
        check_func_access(operands[0]->ty->is_class() ? operands[0]->ty : f->cls, f, loc);
    if (f->is_virtual) return virtual_call(f, operands, loc);
    return call_func(f, std::move(operands), loc, f->cls && f->is_static);
}

int Parser::builtin_vs(Func* f, u32 sym, const Vec<Expr*>& ops) {
    static const u32 arith_ops[] = {
        interner().intern("operator+"),  interner().intern("operator-"),  interner().intern("operator*"),
        interner().intern("operator/"),  interner().intern("operator%"),  interner().intern("operator<"),
        interner().intern("operator>"),  interner().intern("operator<="), interner().intern("operator>="),
        interner().intern("operator=="), interner().intern("operator!="), interner().intern("operator&"),
        interner().intern("operator|"),  interner().intern("operator^")};
    if (ops.size() != 2 || f->runtime || !contains(arith_ops, sym)
        || sret_count(f) + 2 > f->ty->params.size())
        return 1;
    ConvSeq b[2];
    Type* t0 = Types::unqual(unref(ops[0]->ty));
    bool enum_cmp = t0->is_enum && same_type(t0, Types::unqual(unref(ops[1]->ty)))
                    && contains(arith_ops + 5, arith_ops + 11, sym);
    for (int i = 0; i < 2; ++i) {
        Type* t = Types::unqual(unref(ops[i]->ty));
        Vec<Func*> fs, hiders;
        if (t->is_struct() && t->sd && !lacks_conversions(t)) conversion_functions(t, fs, hiders);
        if (any_of(fs, [](Func* c) { return !c->is_explicit && Types::unqual(unref(c->ty->base))->is_arith(); }))
            b[i].kind = ConvSeq::User;
        else if (t->is_arith() && (!scoped_enum(t) || enum_cmp))
            b[i].kind = ConvSeq::Standard,
            b[i].rank = !enum_cmp && (t->kind <= TypeKind::UShort || t->is_enum) ? ConvSeq::Promotion : ConvSeq::Exact;
        else
            return 1;
    }
#if FTLC_CUDA
    bool better = false, worse = false, standard = true;
#else
    bool better = false, worse = false;
#endif
    for (int i = 0; i < 2; ++i) {
#if FTLC_CUDA
        ConvSeq c = conv_seq(f, f->ty->params[sret_count(f) + i], ops[i], i == 0 && has_this(f));
        int o = compare_ics(c, b[i]);
        better |= o > 0, worse |= o < 0, standard &= c.kind == ConvSeq::Standard;
    }
    if (better && worse && standard && !(sfinae_ && soft_depth > 0)) return 1;
    if (!better && !worse && f->inst_of) return -1;
#else
        int o = compare_ics(conv_seq(f, f->ty->params[sret_count(f) + i], ops[i], i == 0 && has_this(f)), b[i]);
        better |= o > 0, worse |= o < 0;
    }
#endif
    return worse ? (better ? 0 : -1) : 1;
}

int Parser::comparison_pick(ExprKind op, Expr* l, Expr* r, SrcLoc loc, Expr** built) {
    bool cmp3 = op == ExprKind::Comma;
    const char* opn = cmp3 ? "operator<=>" : op_name(op);
    bool rel = op != ExprKind::Eq && op != ExprKind::Ne;
    Func* fs[6] = {};
    Func* deleted = nullptr;
    ConvSeq seqs[6][2];
    bool lib = true;
    bool sym = same_type(l->ty, r->ty) && lvalue_like(l) == lvalue_like(r) && l->xvalue == r->xvalue && obj_const(l) == obj_const(r);
    NoUserOp mk;
    u64 mkey = no_user_op_key(interner().intern(opn), {l, r}, mk, false, true), gen = lookup_gen_;
    u32 access = access_asked_;
    int diags = diag_errors() + diag_warnings();
    bool loose = false;
    if (auto it = cmp_memo_.find(mkey); it != cmp_memo_.end() && it->second.first.gen == gen && it->second.first.same(mk))
        return it->second.second;
    auto done = [&](int k) {
        if (!loose && lookup_gen_ == gen && access_asked_ == access && diag_errors() + diag_warnings() == diags)
            mk.gen = gen, cmp_memo_[mkey] = {mk, i8(k)};
        return k;
    };
    bool strict = sfinae_ && !req_plain_;
    static const u32 sym_eq = interner().intern("operator=="), sym_cmp3 = interner().intern("operator<=>");
    auto implicit_eq = [&](Func* f, Expr* a, Expr* b) -> Func* {
        Type* t = Types::unqual(unref(a->ty));
        if (!t->is_struct() || t->sd->default_cmp != 2 || t->sd->default_eq || t->sd->no_implicit_eq || !methods_named(t->sd, sym_eq).empty()
            || !member_templates_named(t->sd, sym_eq).empty() || contains(befrienders_[sym_eq], t->sd))
            return nullptr;
        Func* ie = nullptr;
        for (Func* m : methods_named(t->sd, sym_cmp3))
            if (m->default_cmp_fn == 2 && sret_count(m) + 2 <= m->ty->params.size()) ie = m;
        if (!ie || (f && sret_count(f) + 2 > f->ty->params.size())) return nullptr;
        bool better = !f, worse = false;
        for (int i = 0; i < 2; ++i) {
            ConvSeq x = conv_seq(ie, ie->ty->params[sret_count(ie) + i], i ? b : a, i == 0 && has_this(ie));
            worse |= x.kind == ConvSeq::Bad || x.kind == ConvSeq::Ambiguous;
            int o = f && !worse ? compare_ics(x, conv_seq(f, f->ty->params[sret_count(f) + i], i ? b : a, i == 0 && has_this(f))) : 0;
            better |= o > 0, worse |= o < 0;
        }
        if (!better && !worse) better = tie_break(ie, 0, f, 0) == 1;
        return better && !worse ? ie : nullptr;
    };
    auto friend_beats = [&](Func* f) {
        Type* t = Types::unqual(unref(l->ty));
        if (cmp3 || !f || !f->cls || !t->is_struct() || f->cls->sd == t->sd || !same_type(t, Types::unqual(unref(r->ty))))
            return false;
        u32 s = rel ? sym_cmp3 : sym_eq;
        return t->sd->default_cmp >= (rel ? 2 : 1) && methods_named(t->sd, s).empty() && is_base_of(f->cls, t, nullptr)
            && (contains(befrienders_[s], t->sd) || contains(befrienders_[sym_cmp3], t->sd));
    };
    auto by_friend = [&] { return (*built = defaulted_compare(op, l, r, loc)) ? 0 : -1; };
    bool implicit[6] = {};
    if (op == ExprKind::Eq && sym) {
        last_op_fn_ = nullptr;
        Expr* c = *built = user_operator("operator==", {l, r}, loc);
        Func* f = c ? last_op_fn_ : nullptr;
        if (friend_beats(f)) return by_friend();
        if (f && implicit_eq(f, l, r)) return (*built = defaulted_compare(ExprKind::Eq, l, r, loc)) ? 0 : -1;
        if (f && !f->runtime && sret_count(f) + 2 <= f->ty->params.size()) {
            usize p = sret_count(f);
            ConvSeq a = conv_seq(f, f->ty->params[p], l, has_this(f)), b = conv_seq(f, f->ty->params[p + 1], r, false);
            if (strict && compare_ics(a, b) != 0 && !has_matching_ne(f, r, l, loc))
                fatal(loc, "call to '{}' is ambiguous", opn);
        }
        return c ? 0 : -1;
    }
    for (int k = 0; k < 3; ++k) {
        if (k == 1 && (op == ExprKind::Eq || cmp3)) continue;
        Expr *a = k == 2 ? r : l, *b = k == 2 ? l : r;
        StringView name = k == 0 ? StringView(opn) : rel ? "operator<=>" : "operator==";
        int src = op == ExprKind::Eq || cmp3 ? 0 : 1;
        Func* f = k == 2 && sym ? fs[src] : nullptr;
        Func* twin = nullptr;
        if (!(k == 2 && sym)) {
            last_op_fn_ = deleted_op_fn_ = amb_op_fns_[0] = amb_op_fns_[1] = nullptr, pick_only_ = true;
            if (softly([&] { return user_operator(name, {a, b}, loc) != nullptr; })) f = last_op_fn_;
            else if (k == 0 && deleted_op_fn_ && (deleted_op_fn_->cls ? deleted_op_fn_->method : deleted_op_fn_->name)
                                                       == interner().intern(name))
                f = deleted = deleted_op_fn_;
            else if (Func *p = amb_op_fns_[0], *q = amb_op_fns_[1]; p && q && !p->runtime && !q->runtime
                     && (p->cls ? p->method : p->name) == interner().intern(name)
                     && (q->cls ? q->method : q->name) == interner().intern(name))
                f = p, twin = q;
            pick_only_ = false;
        }
        if (!fs[0] && friend_beats(f)) return by_friend();
        if (Func* ie = name == "operator==" && !(k == 2 && sym) ? implicit_eq(f, a, b) : nullptr) f = ie, implicit[k] = true;
        if (k == 2 && sym) implicit[2] = implicit[src];
        if (!f || (k == 2 && sym && (compare_ics(seqs[src][0], seqs[src][1]) == 0 || (!strict && (loose = true))))) continue;
        usize first = sret_count(f);
        if (first + 2 > f->ty->params.size()) return done(-1);
        if (k && !rel && !(k == 2 && sym && src == 1) && has_matching_ne(f, a, b, loc)) continue;
        for (int i = 0; i < 2; ++i)
            seqs[k][k == 2 ? 1 - i : i] = k == 2 && sym ? seqs[src][i] : conv_seq(f, f->ty->params[first + i], i ? b : a, i == 0 && has_this(f));
        fs[k] = f, lib &= f->runtime;
        if (twin && sret_count(twin) + 2 <= twin->ty->params.size() && !(k && !rel && has_matching_ne(twin, a, b, loc))) {
            for (int i = 0; i < 2; ++i)
                seqs[k + 3][k == 2 ? 1 - i : i] = conv_seq(twin, twin->ty->params[sret_count(twin) + i], i ? b : a, i == 0 && has_this(twin));
            fs[k + 3] = twin;
        }
    }
    if (lib) return done(-1);
    auto better = [&](int i, int j) {
        bool b = false, w = false;
        for (int a = 0; a < 2; ++a) {
            int o = compare_ics(seqs[i][a], seqs[j][a]);
            b |= o > 0, w |= o < 0;
        }
        if (b || w) return b && !w;
        int t = fs[i] == fs[j] ? 0 : tie_break(fs[i], 0, fs[j], 0);
        if (t == 1 || t == -1) return t > 0;
        return (i % 3 == 0) != (j % 3 == 0) ? i % 3 == 0 : i % 3 == 1 && j % 3 == 2;
    };
    for (int i = 0; i < 6; ++i) {
        bool best = fs[i] != nullptr;
        for (int j = 0; j < 6 && best; ++j) best = j == i || !fs[j] || better(i, j);
        if (best && fs[i] == deleted) deleted_call(deleted, loc);
        if (best && implicit[i]) {
            *built = defaulted_compare(ExprKind::Eq, i == 2 ? r : l, i == 2 ? l : r, loc);
            return *built ? i : -1;
        }
        if (best) return done(i % 3);
    }
    for (int i = 3; i < 6; ++i)
        if (fs[i]) return i - 3;
    if (cmp3 && !strict) return done(-1);
    fatal(loc, "call to '{}' is ambiguous", opn);
}

bool Parser::has_matching_ne(Func* f, Expr* a, Expr* b, SrcLoc loc) {
    if (f->runtime || (f->cls && f->cls->sd && !f->cls->sd->user_class)) return false;
    if (!f->inst_of && !f->xobj && !f->hidden_in) {
        static const u32 sym_ne = interner().intern("operator!=");
        auto same = [&](Func* g) {
            usize n = f->ty->params.size() - f->hidden, m = g->ty->params.size() - g->hidden;
            if (g->inst_of || g->xobj || n != m || (f->cls ? !g->cls : g->cls || ns_effective(g->ns) != ns_effective(f->ns))) return false;
            for (usize i = 0; i < n; ++i)
                if (!same_type(f->ty->params[f->hidden + i], g->ty->params[g->hidden + i])) return false;
            return true;
        };
        auto deleted = [&](const StructDef* sd) -> const Vec<Func*>* {
            auto it = deleted_fns_.find(sym_ne);
            if (it == deleted_fns_.end()) return nullptr;
            for (Func* g : it->second) if (g->cls && g->cls->sd == sd) return &it->second;
            return nullptr;
        };
        Type* o = Types::unqual(unref(a->ty));
        if (f->cls && o->is_struct() && o->sd) {
            auto search = [&](auto& self, Type* c) -> int {
                const Vec<Func*>& ms = methods_named(c->sd, sym_ne);
                const Vec<Func*>* ds = deleted(c->sd);
                if (!ms.empty() || ds || !member_templates_named(c->sd, sym_ne).empty()) {
                    for (Func* g : ms) if (same(g)) return 1;
                    if (ds) for (Func* g : *ds) if (g->cls && g->cls->sd == c->sd && same(g)) return 1;
                    return 0;
                }
                int r = -1;
                for (const BaseSpec& bs : c->sd->bases) r = max(r, self(self, bs.ty));
                return r;
            };
            return search(search, o) == 1;
        }
        if (!f->cls) {
            if (auto it = deleted_fns_.find(sym_ne); it != deleted_fns_.end())
                for (Func* g : it->second) if (same(g)) return true;
            if (sym_ne < table_.size())
                for (const Entry& u : table_[sym_ne])
                    for (Func* g = u.kind == EntryKind::Func ? static_cast<Func*>(u.p)
                             : u.kind == EntryKind::Template ? static_cast<TemplateDef*>(u.p)->plain : nullptr; g; g = g->next_overload)
                        if (!g->runtime && !g->hidden_in && same(g) && !fn_hidden(g)) return true;
            if (Types::unqual(f->ty->base)->kind == TypeKind::Bool) return false;
        }
    }
    if (u32 ne = interner().intern("operator!="); !f->cls && !user_function_named(ne, f->ns))
        return false;
    last_op_fn_ = nullptr, pick_only_ = true;
    bool found = softly([&] { return user_operator("operator!=", {a, b}, loc) != nullptr; });
    pick_only_ = false;
    if (!found || !last_op_fn_) return false;
    Func* g = last_op_fn_;
    bool equiv = !f->inst_of;
    if (f->inst_of && g->inst_of) subsumption_order(f->inst_of, g->inst_of, &equiv);
    bool same = equiv && !g->hidden_in && g->cls == f->cls && ns_effective(g->ns) == ns_effective(f->ns)
        && g->ty->params.size() == f->ty->params.size();
    for (usize i = 0; same && i < f->ty->params.size(); ++i) same = same_type(f->ty->params[i], g->ty->params[i]);
    return same;
}

bool Parser::fixed_param(TemplateDef* td, usize i) {
    if (!td->pattern || td->pattern->kind != TypeKind::Func || i >= 31) return false;
    if (!td->fixed_params) {
        td->fixed_params = 1u << 31;
        const auto& ps = td->pattern->params;
        for (usize k = 0; k < ps.size() && k < 31 && !find_pack(ps[k]); ++k) {
            bool array = false;
            for (const Type* t = ps[k]; t && !array; t = t->base) {
                array = t->kind == TypeKind::Array;
                if (t->kind != TypeKind::Ref && t->kind != TypeKind::Ptr) break;
            }
            if (!array && !(td->loose_params >> k & 1) && ps[k]->kind != TypeKind::Void && !is_dependent(ps[k]))
                td->fixed_params |= 1u << k;
        }
    }
    return td->fixed_params >> i & 1;
}

bool Parser::ruled_out(TemplateDef* td, const Vec<Expr*>& args) {
    if (!td->pattern || td->pattern->kind != TypeKind::Func) return false;
    fixed_param(td, 0);
    if (td->fixed_params == 1u << 31) return false;
    const auto& ps = td->pattern->params;
    if (args.size() > ps.size() && !td->pattern->variadic && !(!ps.empty() && find_pack(ps.back()))) return false;
    if (args.size() < ps.size() && (ps.size() > td->pattern_defaults.size() || !td->pattern_defaults[args.size()])
        && !(args.size() + 1 == ps.size() && find_pack(ps.back())))
        return false;
    for (usize i = 0; i < args.size() && i < ps.size(); ++i)
        if (fixed_param(td, i) && !is_dependent(args[i]->ty) && !converts_memoized(td, i, args[i], ps[i]))
            return true;
    return false;
}

bool Parser::converts_memoized(TemplateDef* td, usize i, Expr* a, Type* p) {
    Type* t = unref(a->ty);
    Type* up = unref(p);
    auto unstable = [](Type* c) { return !c->sd || c->sd->lazy || !c->sd->complete; };
    if (conv_ctor_depth_ || td->converts_memo.size() >= 64 || a->kind == ExprKind::InitList
        || a->kind == ExprKind::FuncRef || a->kind == ExprKind::Str || a->kind == ExprKind::Desig
        || (t->is_class() ? unstable(t) : !t->is_ptr() || t->nullp || t->mem_of)
        || (up->is_class() && (unstable(up) || (up->sd->method_index && up->sd->method_index->ctor_defaults_changed))))
        return converts(a, p);
    u64 shape = i | u64{in_runtime()} << 32 | u64{decltype_depth_ != 0} << 33 | u64{is_rvalue(a)} << 34
        | u64{a->xvalue} << 35 | u64{a->is_lvalue()} << 36 | u64{plain_rvalue(a)} << 37 | u64{obj_const(a)} << 38
        | u64{obj_vol(a)} << 39 | u64{arg_obj_cv(a)} << 40;
    for (const TemplateDef::ConvertsMemo& m : td->converts_memo)
        if (m.arg == a->ty && m.shape == shape) {
            if (verify_memos() && converts(a, p) != m.ok) [[unlikely]]
                fatal(a->loc, "internal: converts_memo");
            return m.ok;
        }
    bool ok = converts(a, p);
    td->converts_memo.push_back({a->ty, shape, ok});
    return ok;
}

void Parser::keep_operand_matches(const Vec<Func*>& cands, usize from, const Vec<Expr*>& operands, Vec<Func*>& out) {
    if (any_of(operands, [&](Expr* o) { return o->ty->is_struct(); })) {
        out.insert(out.end(), cands.begin() + from, cands.end());
        return;
    }
    auto mismatch = [&](Func* f) {
        for (usize i = 0; i < operands.size(); ++i) {
            usize pi = f->hidden + i;
            Type* p = pi < f->ty->params.size() ? unref(f->ty->params[pi]) : nullptr;
            if (p && p->is_enum && Types::unqual(operands[i]->ty) != Types::unqual(p) && operands[i]->ty->is_arith())
                return true;
        }
        for (usize i = 0; i < operands.size(); ++i) {
            usize pi = f->hidden + i;
            if (pi >= f->ty->params.size()) break;
            Type* p = f->ty->params[pi];
            if (p->kind == TypeKind::Ref && !p->rref && !p->copy_in && p->base->is_enum
                && !((p->pcv | p->base->cv) & Type::cv_const) && obj_const(operands[i]))
                return true;
            if (p->kind == TypeKind::Ref) p = p->base;
            if (p->is_enum && Types::unqual(operands[i]->ty) == Types::unqual(p)) {
                if (verify_memos() && !Types::unqual(p)->param_named) [[unlikely]]
                    fatal(f->loc, "internal: enumeration parameter not marked ({})", Types::signature(f));
                return false;
            }
            Type* o = operands[i]->ty;
            if (p->is_ptr() && o->is_ptr() && p->base->is_class() && o->base->is_class()
                && (p->base->sd == o->base->sd || is_base_of(p->base, o->base, nullptr)))
                return false;
        }
        return true;
    };
    auto no_conversion = [&](Func* f) {
        for (usize i = 0; i < operands.size(); ++i) {
            usize pi = f->hidden + i;
            if (pi >= f->ty->params.size()) break;
            Type *p = unref(f->ty->params[pi]), *o = operands[i]->ty;
            if (p->is_class() && p->sd && p->sd->user_class && (o->is_arith() || o->is_enum) && !probe_convertible(o, p, nullptr)) return true;
        }
        return false;
    };
    for (usize i = from; i < cands.size(); ++i)
        if (!mismatch(cands[i]) && !no_conversion(cands[i])) out.push_back(cands[i]);
}

void Parser::instantiate_conversion(Type* cls, Type* to, bool by_name, Vec<Func*>* made_out) {
    if (!cxx() || !cls->is_class() || to->kind == TypeKind::Void) return;
    complete_lazy(cls);
    if (!has_member_templates_in(cls)) return;
    if (to->kind != TypeKind::Ref && !by_name) to = Types::unqual(to);
    static const u32 conv = interner().intern("operator ");
    u32 want = interner().intern("operator " + Types::str(to));
    Vec<Type*> todo{cls};
    for (usize ci = 0; ci < todo.size(); ++ci) {
        Type* c = todo[ci];
        for (const BaseSpec& b : c->sd->bases)
            if (b.ty && b.ty->is_class() && !contains(todo, b.ty)) todo.push_back(b.ty);
        if (c->sd->member_templates.empty()) continue;
        bool have = false;
        for (Func* m : methods_named(c->sd, want))
            if (m->inst_of && m->ty && m->ty->base && same_type(unref(m->ty->base), unref(to))) {
                have = true;
                if (made_out && u8(unref(m->ty->base)->cv | ref_cv(m->ty->base)) == u8(unref(to)->cv | ref_cv(to)))
                    made_out->push_back(m);
            }
        if (have) continue;
        for (TemplateDef* td : c->sd->member_templates) {
            if (td->name != conv || td->params.empty()) continue;
            usize k = td->pos;
            while (toks_[k].kind != Tok::Eof && !(toks_[k].kind == Tok::Ident && toks_[k].sym == S_operator))
                ++k;
            Vec<TArg> bound{{to->kind == TypeKind::Ref ? Types::unqual(pointee(to)) : to, 0}};
            bool plain = td->params[0].is_type && toks_[k + 1].kind == Tok::Ident
                && toks_[k + 1].sym == td->params[0].sym && toks_[k + 2].kind == Tok::LParen;
            if (!plain) {
                Vec<TArg> out;
                Vec<Expr*> args;
                bool defaults = softly([&] { return deduce(td, args, out); });
                Type* pat = td->pattern;
                if (!pat || pat->kind != TypeKind::Func || !pat->base) continue;
                TBound got;
                if (!deduce_conv(td, to, bound, got)) continue;
                usize n = 0;
                while (n < got.size() && got[n]) ++n;
                bool rest_dflt = n > 0 && n < got.size();
                for (usize i = n; i < got.size() && rest_dflt; ++i)
                    rest_dflt = !got[i] && td->params[i].dflt_pos && !td->params[i].is_pack;
                if (td->xobj || (rest_dflt && !defaults)) {
                    bound.resize(n);
                } else if (contains(got, false)) {
                    bool all = defaults && out.size() == td->params.size();
                    for (usize i = 0; i < got.size() && bound.size() == got.size(); ++i) {
                        if (got[i]) continue;
                        if (all) { bound[i] = out[i]; continue; }
                        TArg d;
                        Vec<TArg> given(bound.begin(), bound.begin() + i);
                        if (!td->params[i].dflt_pos || td->params[i].is_pack
                            || !softly([&] { return default_targ_memoized(td, given, i, d); }))
                            bound.clear();
                        else
                            bound[i] = d;
                    }
                    if (bound.size() != got.size()) continue;
                }
            }
            Vec<Expr*> none, objs{nullptr};
            Vec<TemplateDef*> one{td};
            if (td->xobj) objs = {declval_of(ref(c), 0), declval_of(c, 0), declval_of(ref(c), Type::cv_const), declval_of(c, Type::cv_const)};
            for (Expr* obj : objs) {
                Func* made = nullptr;
                softly([&] { return (made = member_template_for(one, none, bound, obj)) != nullptr; }, true);
                if (made && by_name && plain && to->kind != TypeKind::Ref && to->cv) made->conv_by_name = true;
                if (made && made_out && !contains(*made_out, made)) made_out->push_back(made);
            }
        }
    }
}

Expr* Parser::ref_conversion(Expr* e, Type* to, const Type* rt, bool direct) {
    if (!e->ty->is_class() || same_type(e->ty, to) || (to->is_class() && is_base_of(to, e->ty, nullptr))
        || lacks_conversions(e->ty))
        return nullptr;
    Type* r = rt ? const_cast<Type*>(rt) : ref(Types::qual(to, Type::cv_const | Type::cv_volatile));
    Func* m = unambiguous_conversion(e, r, direct);
    if (!m || m->ty->base->kind != TypeKind::Ref || (!rt && !same_type(m->ty->base->base, to))) return nullptr;
    check_func_access(e->ty, m, e->loc);
    return conversion_call(m, e, e->loc);
}

Expr* Parser::class_conversion(Expr* e, Type* to, bool direct) {
    if (!cxx() || !e->ty->is_class() || !to->is_class()) return nullptr;
    Func* f = unambiguous_conversion(e, to, direct);
    if (!f) return nullptr;
    Type* r = unref(f->ty->base);
    if (r->sd != to->sd) return nullptr;
    check_func_access(e->ty, f, e->loc);
    return conversion_call(f, e, e->loc);
}

void Parser::conversion_functions(Type* cls, Vec<Func*>& out, Vec<Func*>& hiders) {
#if FTLC_CUDA
    usize mark = hiders.size(), tmark = conv_hiders_.size();
    auto hidden_template = [&](TemplateDef* td) {
        for (usize i = 0; i < tmark; ++i)
            if (hides_conversion(conv_hiders_[i], td)) return true;
        return false;
    };
#else
    usize mark = hiders.size();
#endif
    for (const auto& [n, b] : cls->sd->using_from)
        if (interner().name(n).starts_with("operator ")) {
            Vec<Func*> fs, hs;
            conversion_functions(b, fs, hs);
            for (Func* m : fs)
                if (m->method == n && !contains(out, m)) out.push_back(m), hiders.push_back(m);
        }
    for (Func* m : method_index(cls->sd)->conversions) {
        if (!m->ty || !m->ty->base) continue;
        bool inst = (m->inst_of != nullptr), hidden = false;
        for (usize i = 0; i < mark && !hidden; ++i)
            hidden = hiders[i]->method == m->method && (hiders[i]->inst_of != nullptr) == inst
                && same_type_cv(hiders[i]->ty->base, m->ty->base)
                && hiders[i]->ty->base->pcv == m->ty->base->pcv && hiders[i]->ty->base->rref == m->ty->base->rref;
#if FTLC_CUDA
        if (hidden || (inst && tmark && hidden_template(m->inst_of))) continue;
#else
        if (hidden) continue;
#endif
        if (!contains(out, m)) out.push_back(m);
        hiders.push_back(m);
    }
#if FTLC_CUDA
    static const u32 conv = interner().intern("operator ");
    if (!cls->sd->bases.empty())
        for (TemplateDef* td : cls->sd->member_templates)
            if (td->name == conv) conv_hiders_.push_back(td);
#endif
    for (const BaseSpec& b : cls->sd->bases)
        if (b.ty && b.ty->is_class()) conversion_functions(b.ty, out, hiders);
#if FTLC_CUDA
    hiders.resize(mark), conv_hiders_.resize(tmark);
#else
    hiders.resize(mark);
#endif
    if (cls->sd->vbases.empty() || cls->sd->bases.size() < 2 || out.size() < 2) return;
    auto dominated = [&](Func* m) {
        return m->cls && any_of(cls->sd->vbases, [&](const VBase& v) { return v.ty->sd == m->cls->sd; })
            && any_of(out, [&](Func* g) {
                   return g && g->cls && g->cls->sd != m->cls->sd && g->method == m->method
                       && same_type_cv(g->ty->base, m->ty->base) && is_base_of(m->cls, g->cls, nullptr);
               });
    };
    for (Func*& m : out)
        if (dominated(m)) m = nullptr;
    std::erase(out, nullptr);
}

bool Parser::has_member_templates_in(Type* cls) {
    if (!cls->sd->member_templates.empty() || (cls->sd->lazy_members && cls->sd->lazy_members->has_tmpl)) return true;
    return any_of(cls->sd->bases, [&](const BaseSpec& b) {
        return b.ty && b.ty->is_class() && has_member_templates_in(b.ty);
    });
}

bool Parser::has_conversions(Type* cls) {
    static const u32 conv = interner().intern("operator ");
    const MethodIndex* bits = conversion_bits(cls->sd);
    if (bits && bits->all_known) {
        if (verify_memos()) [[unlikely]] {
            bool slow = bits->own_conversions;
            for (const BaseSpec& b : cls->sd->bases)
                if (b.ty && b.ty->is_class() && has_conversions(b.ty)) slow = true;
            if (slow != bits->all_conversions) fatal(SrcLoc{}, "internal: all_conversions");
        }
        return bits->all_conversions;
    }
    if (bits ? bits->own_conversions
        : !method_index(cls->sd)->conversions.empty()
            || (!cls->sd->member_templates.empty() && !member_templates_named(cls->sd, conv).empty()))
        return true;
    return any_of(cls->sd->bases,
                               [&](const BaseSpec& b) { return b.ty && b.ty->is_class() && has_conversions(b.ty); });
}

const MethodIndex* Parser::conversion_bits(StructDef* sd) {
    if (sd->lazy || !sd->complete || (sd->lazy_members && sd->lazy_members->undeclared)) return nullptr;
    const auto& ms = sd->methods.vec;
    const auto& ts = sd->member_templates;
    Func* last = ms.empty() ? nullptr : ms.back();
    TemplateDef* last_t = ts.empty() ? nullptr : ts.back();
    if (MethodIndex* ix = sd->method_index; ix && ix->bits_n == ms.size() + 1 && ix->bits_last == last
        && ix->bits_nt == ts.size() && ix->bits_last_t == last_t)
        return ix;
    auto converting = [&](const Func* c) {
        if (c->is_explicit) return false;
        usize first = (c->ty->base->kind == TypeKind::Void ? 0 : sret_count(c)) + 1;
        if (c->ty->params.size() < first + 1) return c->ty->variadic;
        if (c->ty->params.size() > first + 1 && !c->defaults_from(1)) return false;
        Type* cp = c->ty->params[first];
        return !(cp->kind == TypeKind::Ref && cp->base->is_class() && cp->base->sd == sd);
    };
    static const u32 conv = interner().intern("operator ");
    MethodIndex* ix = method_index(sd);
    ix->closed = !(sd->inherit_ctors && sd->inherit_ctors->sd != sd) && sd->inherit_more.empty()
        && none_of(ts, [](const TemplateDef* td) { return td->is_ctor && !td->always_explicit; })
        && none_of(methods_named(sd, sd->name), converting);
    ix->own_conversions = !ix->conversions.empty() || (!ts.empty() && !member_templates_named(sd, conv).empty());
    ix->bits_n = ms.size() + 1, ix->bits_last = last, ix->bits_nt = ts.size(), ix->bits_last_t = last_t;
    ix->all_known = true, ix->all_conversions = ix->own_conversions;
    for (const BaseSpec& b : sd->bases)
        if (b.ty && b.ty->is_class()) {
            const MethodIndex* bb = conversion_bits(b.ty->sd);
            if (!bb || !bb->all_known) {
                ix->all_known = false;
                break;
            }
            ix->all_conversions |= bb->all_conversions;
        }
    return ix;
}

bool Parser::unrelated_classes(Type* p, Expr* a, bool std_only) {
    Type* at = a->ty;
    Type* b = p->base;
    if (p->kind != TypeKind::Ref || !at->is_class() || !b->is_class() || at->sd == b->sd || !cxx()
        || a->kind == ExprKind::InitList || a->kind == ExprKind::Desig)
        return false;
    if (!std_only)
        if (const MethodIndex* bits = conversion_bits(b->sd); !bits || !bits->closed) return false;
    return !is_rt_scalar(at) && !is_function_wrapper(b) && !is_rt_scalar(b) && !is_base_of(b, at, nullptr)
        && (std_only || !has_conversions(at));
}

Func* Parser::best_conversion(Expr* e, Type* to, bool direct, bool* ambiguous, bool templates, bool* lvalue_rref) {
    *ambiguous = false;
    if (!cxx() || !e->ty->is_class()) return nullptr;
    Type* target = unref(to);
    bool to_cls = target->is_class();
    bool rv = false;
    ref_qual_viable({}, e, &rv);
    bool oc = obj_const(e), ov = obj_vol(e);
    Vec<Func*> fs, hiders, fresh;
    complete_lazy(e->ty);
    if (target->kind != TypeKind::Void && templates && has_member_templates_in(e->ty)) {
        conversion_functions(e->ty, fs, hiders);
        bool exact = any_of(fs, [&](Func* m) {
            Type* res = m->ty->base;
            Type* r = unref(res);
            return !m->is_explicit && !m->inst_of && m->const_method == oc
                && (m->ref_qual == 0 ? !rv : m->ref_qual == (rv ? 2 : 1)) && !to_cls && to->kind != TypeKind::Ref
                && res->kind != TypeKind::Ref && same_type(Types::unqual(r), Types::unqual(target))
                && (!r->is_ptr() || r->pcv == target->pcv);
        });
        if (!exact) {
            instantiate_conversion(e->ty, to->kind == TypeKind::Ref ? to : Types::unqual(target), false, &fresh);
            fs.clear(), hiders.clear();
        }
    }
    if (fs.empty()) conversion_functions(e->ty, fs, hiders);
    if (fs.empty()) return nullptr;
    struct Cand {
        Func* f;
        ConvSeq second;
        bool lvalue = false;
        ConvSeq self;
    };
    Vec<Cand> cs;
    bool ref = to->kind == TypeKind::Ref;
    bool const_lref = ref && !to->rref && ((to->pcv & Type::cv_const) || (target->cv & Type::cv_const))
        && !(target->cv & Type::cv_volatile);
    u8 tcv = ref ? u8(target->cv | to->pcv) : 0;
    Expr probe;
    probe.kind = ExprKind::Cast, probe.ty = target, probe.loc = e->loc, probe.lv_comma = true;
    for (int phase = ref && !to->rref ? 1 : 3; phase <= 3 && cs.empty(); phase += 2) {
        if (phase == 3 && ref && !to->rref && (to_cls || !const_lref)) break;
        for (Func* m : fs) {
            if (m->conv_by_name) continue;
            Type* res = m->ty->base;
            bool lval = res->kind == TypeKind::Ref && !res->rref;
            Type* r = unref(res);
            ConvSeq self;
            if (m->xobj && m->ty->params.size() > sret_count(m)) {
                if (!(self = conv_seq(m, m->ty->params[sret_count(m)], e, false)).viable()) continue;
            } else if ((oc && !m->const_method) || (ov && !m->vol_method)) {
                continue;
            }
            if (m->inst_of && !to_cls && !(r->is_ptr() && target->is_ptr())
                && (!same_type(Types::unqual(r), Types::unqual(target)) || (ref && res->kind == TypeKind::Ref && u8(r->cv | ref_cv(res)) != tcv)))
                continue;
            if (m->inst_of && !contains(fresh, m)
                && any_of(fresh, [&](Func* f) { return f->inst_of == m->inst_of; }))
                continue;
            if (m->ref_qual == 2 ? !rv : m->ref_qual == 1 && rv && !const_lref_obj(m)) continue;
            ConvSeq second;
            second.kind = ConvSeq::Standard;
            bool lv = false;
            if (ref && to_cls) {
                if (res->kind != TypeKind::Ref || (u8(r->cv | ref_cv(res)) & ~tcv) || (res->rref && !to->rref && tcv != Type::cv_const)
                    || (to->rref && !res->rref) || !r->is_class() || (r->sd != target->sd && !is_base_of(target, r, nullptr)))
                    continue;
                if (r->sd != target->sd)
                    second.rank = ConvSeq::Conversion, second.derived_to_base = true, second.from = r, second.to = target;
            } else if (phase == 1) {
                if (!lval) continue;
                if (!same_type(Types::unqual(r), Types::unqual(target)) || (u8(r->cv | ref_cv(res)) & ~tcv))
                    continue;
            } else if (to_cls) {
                if (!r->is_class() || (r->sd != target->sd && !is_base_of(target, r, nullptr))) continue;
                if (r->sd != target->sd)
                    second.rank = ConvSeq::Conversion, second.derived_to_base = true, second.from = r, second.to = target;
                lv = lval && lvalue_rref;
            } else {
#if FTLC_CUDA
                if (r->is_class() && !is_sf(r) && !is_i128(r)) continue;
#else
                if (r->is_class() && !is_sf(r)) continue;
#endif
                lv = ref && same_type(Types::unqual(r), Types::unqual(target)) && lval && to->rref;
                if (lv && !lvalue_rref) continue;
                probe.ty = r;
                second = conv_seq(nullptr, target, &probe, false, true);
                if (second.kind != ConvSeq::Standard) continue;
            }
            if (m->is_explicit && !(direct && (same_type(Types::unqual(r), Types::unqual(target))
                                               || (r->is_ptr() && target->is_ptr() && qual_converts(r, target)))))
                continue;
            cs.push_back({m, second, lv, self});
        }
    }
    if (cs.empty()) return nullptr;
    auto best = [&](const Cand& c) {
        if (c.lvalue) *lvalue_rref = true;
        return c.lvalue ? nullptr : c.f;
    };
    if (cs.size() == 1) return best(cs[0]);
    auto better = [&](const Cand& a, const Cand& b) {
        if (rv && a.f->ref_qual && b.f->ref_qual && (a.f->ref_qual == 2) != (b.f->ref_qual == 2))
            return a.f->ref_qual == 2;
        u8 qa = u8(a.f->const_method | a.f->vol_method << 1), qb = u8(b.f->const_method | b.f->vol_method << 1);
        if (qa != qb && (qa & qb) == qa) return true;
        if (qa != qb && (qa & qb) == qb) return false;
        if (a.f->xobj && b.f->xobj)
            if (int x = compare_ics(a.self, b.self)) return x > 0;
        if (a.lvalue != b.lvalue) return !a.lvalue;
        int o = compare_ics(a.second, b.second);
        if (o) return o > 0;
        if (a.f->inst_of && b.f->inst_of) {
            if (int ms = more_specialized(a.f, b.f)) return ms > 0;
            return constraint_cmp(a.f, b.f) > 0;
        }
        return !a.f->inst_of && (b.f->inst_of != nullptr);
    };
    usize w = 0;
    for (usize i = 1; i < cs.size(); ++i)
        if (!better(cs[w], cs[i])) w = i;
    for (usize i = 0; i < cs.size(); ++i)
        if (i != w && !better(cs[w], cs[i])) {
            *ambiguous = true;
            return nullptr;
        }
    return best(cs[w]);
}

Expr* Parser::ref_user_conversion(Expr* e, Type* rt, bool direct) {
    Type* b = rt->base;
    if (!cxx() || !e->ty->is_class() || b->is_class() || !(b->is_scalar() || b->kind == TypeKind::Array) || is_i128(e->ty))
        return nullptr;
    if (b->is_ptr() && b->base->kind == TypeKind::Func && is_captureless(e->ty)
        && (rt->rref || ((rt->pcv | b->cv) & (Type::cv_const | Type::cv_volatile)) == Type::cv_const)) {
        Var* t = new_temp(Types::unqual(b), e->loc);
        return comma(assign(var_ref(t, e->loc), cast(e, Types::unqual(b))), addr_of(var_ref(t, e->loc)));
    }
    bool amb, lvalue = false;
    Func* f = best_conversion(e, rt, direct, &amb, true, rt->rref ? &lvalue : nullptr);
    if (lvalue)
        fatal(e->loc, "cannot bind rvalue reference of type '{}' to an lvalue of type '{}'", Types::display(rt),
              Types::display(Types::unqual(b)));
    if (f && f->is_explicit && !(f->ty->base->kind == TypeKind::Ref && f->ty->base->rref == rt->rref))
        f = best_conversion(e, rt, false, &amb);
    if (amb)
        fatal(e->loc, "conversion from '{}' to '{}' is ambiguous", Types::display(e->ty),
              Types::display(Types::qual(b, rt->pcv)));
    if (!f) {
        if (rt->rref || (rt->pcv & Type::cv_const))
            fatal(e->loc, "invalid initialization of reference of type '{}' from expression of type '{}'",
                  Types::display(rt), Types::display(Types::unqual(e->ty)));
        fatal(e->loc, "cannot bind non-const lvalue reference of type '{}' to an rvalue of type '{}'",
              Types::display(rt), Types::display(e->ty));
    }
    check_func_access(e->ty, f, e->loc);
    Expr* c = conversion_call(f, e, e->loc);
    Type* res = f->ty->base;
    if (res->kind == TypeKind::Ref && same_type(Types::unqual(res->base), Types::unqual(b))) return addr_of(c);
    if (!rt->rref && ((rt->pcv | b->cv) & (Type::cv_const | Type::cv_volatile)) != Type::cv_const)
        fatal(e->loc, "cannot bind reference of type '{}' to a temporary of type '{}'", Types::display(rt),
              Types::display(Types::unqual(unref(res))));
    Var* t = new_temp(b, e->loc);
    return comma(assign(var_ref(t, e->loc), cast(c, b)), addr_of(var_ref(t, e->loc)));
}

Func* Parser::unambiguous_conversion(Expr* e, Type* to, bool direct) {
    bool amb;
    Func* f = best_conversion(e, to, direct, &amb);
    if (amb)
        fatal(e->loc, "conversion from '{}' to '{}' is ambiguous", Types::display(e->ty),
              Types::display(to));
    return f;
}

Func* Parser::conv_op_to(Expr* e, Type* to, bool direct) {
    bool amb;
    return to->is_class() && !lacks_conversions(e->ty) ? best_conversion(e, to, direct, &amb, false) : nullptr;
}

bool Parser::has_conversion_to(Expr* e, Type* to) {
    bool amb;
    return to->is_class() && !lacks_conversions(e->ty) && (best_conversion(e, to, false, &amb, false) || amb);
}

bool Parser::lacks_conversions(Type* cls) {
    const MethodIndex* bits = cls->is_class() ? conversion_bits(cls->sd) : nullptr;
    return bits && bits->all_known && !has_conversions(cls);
}

Expr* Parser::user_conversion(Expr* e, Type* to, bool direct) {
    if (to->cv && (to->is_enum || to->is_scalar())) to = Types::unqual(to);
    Func* best = unambiguous_conversion(e, to, direct);
    if (best) check_func_access(e->ty, best, e->loc);
    return best ? cast(conversion_call(best, e, e->loc), to) : nullptr;
}

}
}
