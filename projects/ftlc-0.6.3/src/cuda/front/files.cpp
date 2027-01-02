// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/front/cuda.h"
#include "front/parser_impl.h"

namespace Ftl {

bool Parser::host_file(u32 unit) const {
    const auto* device_files = Cuda::on() ? parse_setup.unit_cuda : nullptr;
    return device_files && unit < device_files->size() && !(*device_files)[unit];
}

bool Parser::in_cuda_library(u32 ns) const {
    static const u32 roots[] = {interner().intern("cuda"), interner().intern("thrust"), interner().intern("cub")};
    while (ns && nss_[ns].parent) ns = nss_[ns].parent;
    return ns && std::ranges::contains(roots, nss_[ns].sym);
}

Cuda::BodyRules Parser::rules_here() const {
    if (in_runtime()) return {.own = Cuda::rules};
    const Vec<Cuda::FloatRules>& files = Cuda::file_rules;
    const u32 read = read_of_line(toks_[pos_].line);
    auto has_text = [&](usize unit) {
        return read && parse_setup.unit_reads && unit < parse_setup.unit_reads->size()
            && reads_have((*parse_setup.unit_reads)[unit], read);
    };
    const u32 unit = !foreign_pos() || has_text(tu_count_) ? u32(tu_count_) : unit_of(copied_from(pos_));
    Cuda::BodyRules r{.own = unit < files.size() ? files[unit] : Cuda::rules};
    r.files = u8(1u << r.own.number());
    for (usize k = 0; k < files.size(); ++k)
        if (has_text(k)) r.files |= u8(1u << files[k].number());
    return r;
}

bool Parser::device_code_differs(usize first, usize again, u32 cls) const {
    if (!Cuda::on() || in_cuda_library(cur_ns_)) return false;
    for (usize* k : {&first, &again})
        while (toks_[*k].kind != Tok::LBrace && toks_[*k].kind != Tok::Semi && toks_[*k].kind != Tok::Eof) ++*k;
    if (toks_[first].kind != Tok::LBrace || toks_[again].kind != Tok::LBrace) return false;
    auto on_device = [&](const MemberText& m) {
        for (usize k = m.from; k < m.to; ++k) {
            const bool body = toks_[k].kind == Tok::LBrace;
            if (!body && (toks_[k].kind != Tok::Ident || toks_[k + 1].kind != Tok::LParen)) continue;
            const StringView name = body ? "operator" : interner().name(toks_[k].sym);
            if (const u8* side = Cuda::function_at(toks_[k].loc(), name)) return (*side & Cuda::DeviceSide) != 0;
            if (body) return false;
        }
        return false;
    };
    const Vec<MemberText> known = member_texts(first, cls);
    return any_of(member_texts(again, cls), [&](const MemberText& m) {
        if (m.kind != MemberText::Function) return false;
        const auto same = std::ranges::find(known, m.key, &MemberText::key);
        return same != known.end() && tu_first_difference(same->from, m.from, true) != SIZE_MAX && on_device(*same)
            && on_device(m);
    });
}

u8 Parser::template_side(const TemplateDef* td) const {
    u8 side = 0;
    for (usize from : {td->pos, td->def ? td->def->pos : td->pos})
        for (usize k = from; k < toks_.size() && toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi; ++k)
            if (word_at(k, td->name) || word_at(k, S_operator))
                if (const u8* said = Cuda::function_at(toks_[k].loc(), interner().name(toks_[k].sym))) side |= *said;
    return side;
}

const u8* Parser::side_at(usize k) const {
    const StringView name = toks_[k].kind == Tok::Ident ? interner().name(toks_[k].sym) : StringView{};
    return Cuda::function_at(toks_[k].loc(), name);
}

u8 Parser::side_said(usize from) const {
    for (usize k = from; k < pos_ && toks_[k].kind != Tok::LBrace; ++k)
        if (const u8* said = side_at(k)) return *said;
    return 0;
}

u8 Parser::callable_side(StructDef* sd) {
    constexpr u8 Callable = 16;
    if (sd->is_closure) {
        auto it = Cuda::closure_sides.find(sd);
        return static_cast<u8>(Callable | (it == Cuda::closure_sides.end() ? 0 : it->second.side));
    }
    u8 r = 0;
    bool found = false;
    for (const Func* m : methods_named(sd, S_operator_call)) {
        found = true;
        r |= m->runtime || m->constexpr_kind >= 2 ? Cuda::HostSide | Cuda::DeviceSide : Cuda::side_of(m);
    }
    for (const TemplateDef* td : member_templates_named(sd, S_operator_call)) {
        found = true;
        if (td->runtime) r |= Cuda::HostSide | Cuda::DeviceSide;
        for (usize k = td->pos; k < toks_.size() && toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi; ++k) {
            if (toks_[k].kind == Tok::KwConstexpr) r |= Cuda::HostSide | Cuda::DeviceSide;
            if (const u8* said = side_at(k)) r |= *said;
        }
    }
    if (!found)
        for (const BaseSpec& b : sd->bases)
            if (b.ty->is_struct() && b.ty->sd) complete_lazy(b.ty), r |= callable_side(b.ty->sd);
    if (found) r |= Callable;
    return r;
}

Type* Parser::trait_operand() {
    next();
    expect(Tok::LParen);
    Type* t = type_name();
    expect(Tok::RParen);
    return t;
}

Expr* Parser::extended_lambda_trait(StringView name, SrcLoc loc) {
    const bool host = name == "__nv_is_extended_host_device_lambda_closure_type";
    const bool written_return = name == "__nv_is_extended_device_lambda_with_preserved_return_type";
    if (!host && !written_return && name != "__nv_is_extended_device_lambda_closure_type") return nullptr;
    Type* t = trait_operand();
    if (is_dependent(t)) return in_pattern_ ? dependent_value_ref(loc) : int_lit(0, bool_type, loc);
    const auto it = t->is_struct() ? Cuda::closure_sides.find(t->sd) : Cuda::closure_sides.end();
    if (it == Cuda::closure_sides.end()) return int_lit(0, bool_type, loc);
    const u8 around = t->sd->closure_of ? Cuda::side_of(t->sd->closure_of) : 0;
    const bool extended = !around || (around & Cuda::HostSide);
    const u8 wanted = host ? Cuda::HostSide | Cuda::DeviceSide : Cuda::DeviceSide;
    const bool holds = extended && it->second.side == wanted && (!written_return || it->second.written_return);
    return int_lit(holds, bool_type, loc);
}

Expr* Parser::cuda_trait(StringView name, SrcLoc loc) {
    if (name == "__builtin_ftlc_callable_side") {
        Type* t = trait_operand();
        if (is_dependent(t) || !t->is_struct() || !t->sd) return int_lit(0, int_type, loc);
        t = Types::unqual(t);
        complete_lazy(t);
        return int_lit(callable_side(t->sd), int_type, loc);
    }
    if (name.starts_with("__nv_is_extended_")) return extended_lambda_trait(name, loc);
    if (name != "__builtin_ftlc_device_ok") return nullptr;
    next();
    next();
    usize mark = temps_.size();
    Override unevaluated(no_exc_check_, true);
    Override no_capture(no_capture_fn_, fn_);
    Override no_odr_use(no_odr_use_fn_, fn_);
    ++decltype_depth_;
    Expr* x = expression();
    --decltype_depth_;
    expect(Tok::RParen);
    temps_.resize(mark);
    auto host_only = [](const Func* f) {
        return !f->runtime && !f->cls && !f->implicit && f->constexpr_kind < 2 && f->loc.line
            && !(Cuda::side_of(f) & Cuda::DeviceSide);
    };
    Function<bool(Expr*)> ok = [&](Expr* e) {
        if (!e) return true;
        if (e->kind == ExprKind::Call && e->fn && host_only(e->fn)) return false;
        return ok(e->a) && (e->kind == ExprKind::Call || ok(e->b)) && ok(e->third())
            && std::ranges::all_of(e->args(), ok);
    };
    return int_lit(ok(x), bool_type, loc);
}

bool Parser::of_cuda_header(usize pos) const {
    if (!Cuda::on() || pos < user_start_) return false;
    u32 end;
    const LineMapEntry* e = line_map_entry(toks_[pos].line, &end);
    return e && StringView(e->file).starts_with(Cuda::embedded_root);
}

bool Parser::in_cuda_header() {
    const u32 line = toks_[pos_].line;
    if (line < cuda_header_from_ || line >= cuda_header_to_) {
        const LineMapEntry* e = line_map_entry(line, &cuda_header_to_);
        if (!e) return false;
        cuda_header_from_ = e->first;
        cuda_header_ = StringView(e->file).starts_with(Cuda::embedded_root) && StringView(e->file).ends_with(".h");
    }
    return cuda_header_;
}

bool Parser::defer_cuda_extern() {
    if (toks_[pos_].kind != Tok::KwExtern || toks_[pos_ + 1].kind != Tok::StrLit) return false;
    static const u32 sym_attr = interner().intern("__attribute__");
    u32 name = 0;
    bool is_inline = false;
    usize k = pos_ + 2;
    for (;; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Semi) break;
        if (t == Tok::KwInline) is_inline = true;
        if (name && is_inline && t == Tok::LBrace) {
            k = closer(k);
            break;
        }
        if (t == Tok::Eof || t == Tok::LBrace || t == Tok::RBrace || t == Tok::LazyBody || t == Tok::Assign)
            return false;
        if (t != Tok::LParen && t != Tok::LBrack) continue;
        if (!name && t == Tok::LParen && toks_[k - 1].kind == Tok::Ident && toks_[k - 1].sym != sym_attr)
            name = toks_[k - 1].sym;
        k = closer(k);
    }
    const bool declared = name < table_.size() && !table_[name].empty();
    if (!name || (declared && !(pending(name) && (decl_pending_[name] & 1)))) return false;
    defer_decl(name, k + 1);
    decl_pending_[name] |= 8;
    return true;
}

bool Parser::read_when_called(Func* f, const Vec<Var*>& params, SrcLoc loc, bool weak) {
    if (!cxx() || !is(Tok::LBrace) || f->body || (f->lazy && !f->runtime) || in_runtime() || !in_cuda_header())
        return false;
    f->def_loc = loc;
    if (tu_main_lines_) tu_defs_.try_emplace(f, TuDef{tu_count_, pos_, loc, false, weak});
    f->lazy = arena().make<LazyBody>(pos_, params);
    const usize body = pos_;
    const Type* r = f->ty->base;
    if (r == auto_ret_ || r == auto_ref_ret_ || r == decltype_auto_ret_) parse_lazy(f);
    pos_ = body;
    skip_braces();
    return true;
}

void Parser::check_kernel_result(const Func* f) {
    auto kernel_head = [&] {
        usize parens = 0;
        for (usize k = pos_; k-- > 0;) {
            const Tok t = toks_[k].kind;
            if (has_mark(toks_[k], SufKernel)) return true;
            if (!parens && (t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace)) break;
            if (t == Tok::RParen) ++parens;
            else if (t == Tok::LParen && parens) --parens;
        }
        return false;
    };
    if (const Type* r = f->ty->base;
        r->kind != TypeKind::Void && r != auto_ret_ && r != decltype_auto_ret_ && kernel_head())
        error(f->loc, "a '__global__' function must return void, but '{}' returns {}",
              interner().name(f->name), Types::display(r));
}

void Parser::unhide_c_variable(u32 name, SrcLoc loc) {
    const Entry* f = cxx() || in_runtime() ? nullptr : lookup(name);
    if (!f || f->kind != EntryKind::Func) return;
    auto global_variable = [](const Entry& e) { return e.kind == EntryKind::Var && !e.depth && !e.ns && !e.rt; };
    if (auto v = std::ranges::find_if(table_[name], global_variable); v != table_[name].end())
        declare(name, EntryKind::Var, v->p, 0, loc);
}

void Parser::name_numbers() {
    for (const auto& [number, f] : func_of_number_) {
        const bool own = (f->attrs & FnAttr::Internal) && !f->inst_of;
        const u64 name = fnv1a(own ? Cuda::own_names + std::to_string(number) : cuda_symbol(f));
        prog_.fn_by_number[number] = {f, name, numbers_folded_.contains(number)};
    }
}

void Parser::place_stubs() {
    if (cuda_stubs_) place_cuda_stubs();
    if (Cuda::read_libraries) place_library_stubs();
}

void Parser::place_device_instance(const TemplateDef* td, Var* g, const Vec<TArg>& targs) {
    const StringView name = interner().name(td->name);
    usize k = td->pos;
    while (k < toks_.size() && toks_[k].kind != Tok::Semi && toks_[k].kind != Tok::LBrace
           && !(word_at(k, td->name) && Cuda::variable_at(toks_[k].loc(), name)))
        ++k;
    if (k < toks_.size() && word_at(k, td->name))
        g->loc = toks_[k].loc(), g->name = interner().intern(instance_spelling(name, targs));
}

String Parser::mangle_template(TemplateDef* t) {
    String n(interner().name(t->name)), scope = mangle_scope(t);
    if (usize c = n.rfind("::"); c != String::npos) n = n.substr(c + 2);
    n = std::to_string(n.size()) + n;
    return scope.empty() || scope == "St" ? scope + n : "N" + scope + n + "E";
}

void Parser::note_device_instance(Func* f, TemplateDef* td, const Vec<TArg>& args) {
    f->cuda_side |= template_side(td);
    Cuda::instance_args[f] = args, f->inst_of = td;
    if ((f->cuda_side & Cuda::KernelSide) && !any_dependent(args))
        Cuda::kernel_symbols[f] = cuda_symbol(f), Cuda::kernel_units[f] = static_cast<u32>(tu_count_);
}

void Parser::note_lambda_side(StructDef* closure) {
    usize k = pos_;
    for (int depth = is(Tok::Lt); depth > 0 && toks_[k].kind != Tok::Eof;) depth += angle_nesting(toks_[++k].kind);
    if (is(Tok::Lt) && toks_[k].kind != Tok::Eof) ++k;
    if (const u8* side = Cuda::function_at(toks_[k].loc(), "operator")) {
        usize end = toks_[k].kind == Tok::LParen ? closer(k) + 1 : k;
        while (toks_[end].kind != Tok::LBrace && toks_[end].kind != Tok::Arrow && toks_[end].kind != Tok::Eof)
            ++end;
        Cuda::closure_sides[closure] = {*side, toks_[end].kind == Tok::Arrow};
    }
}

Expr* Parser::device_alloca(Expr* size, i64 al, SrcLoc loc) {
    if (fn_ && Cuda::side_of(fn_) != Cuda::KernelSide) fn_->attrs |= FnAttr::NoInline;
    Func* f = class_id_func("__ftl_device_asm" + std::to_string(static_counter_++), ulong_type, {ulong_type});
    f->ptx_label = interner().intern("ptx:alloca.u64 %{0}, %{G1}, " + std::to_string(al)
                                     + "; cvta.local.u64 %{0}, %{0};");
    return cast(call(f, {cast(rvalue(size), ulong_type)}, loc), ptr(void_type));
}

Expr* Parser::device_callable(SrcLoc loc) {
    Type* t = trait_operand();
    if (is_dependent(t) || !t->is_struct()) return int_lit(0, bool_type, loc);
    complete_lazy(t);
    auto device = [](const Func* f) { return (Cuda::side_of(f) & Cuda::DeviceSide) != 0; };
    return int_lit(std::ranges::any_of(methods_named(t->sd, S_operator_call), device), bool_type, loc);
}

void Parser::refuse_callbacks(const Func* f, SrcLoc loc) {
    static const u32 set_callback = interner().intern("cufftXtSetCallback");
    if (f->name == set_callback && Cuda::in_toolkit_header(f->loc, "cufft"))
        fatal(loc, "cufftXtSetCallback: NVIDIA's shared cuFFT does not take callbacks (its static library does, but FTLC "
                   "cannot link that one)");
}

void Parser::note_stream(const Func* f, Expr* e) {
    static const u32 per_thread = interner().intern(Cuda::per_thread_macro);
    const bool own_streams = pragma_weak(per_thread) && Cuda::pass == Cuda::Pass::Host;
    if (own_streams && Cuda::runtime_function(interner().name(f->name))) [[unlikely]] {
        static const u32 default_stream = interner().intern("__ftl_cuda_default_stream");
        if (const Entry* s = lookup(default_stream); s && s->kind == EntryKind::Func)
            prog_.default_stream = static_cast<Func*>(s->p), use(prog_.default_stream), e->own_stream = true;
    }
}

bool Parser::launched_by_address(const Func* f) {
    const bool kernel = Cuda::side_of(f) & Cuda::KernelSide;
    return (f->tmpl_inst && (kernel || !Cuda::own_names.empty())) || Cuda::launches_for_host(f);
}
bool Parser::not_in_this_pass(Func* f) {
    if (!Cuda::device()) return Cuda::absent_on_host(f);
    if (!Cuda::launches_for_host(f)) return false;
    return use(f), true;
}

}
