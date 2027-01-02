// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/front/cuda.h"
#include "front/parser_impl.h"

namespace Ftl {

static void set_stub_id(Expr* e, i64 id) {
    if (!e) return;
    if (e->kind == ExprKind::Int && e->ival == Cuda::open_stub_id) e->ival = id;
    if (e->kind == ExprKind::Int || e->kind == ExprKind::Var) return;
    set_stub_id(e->a, id), set_stub_id(e->b, id);
    for (Expr* x : e->cargs()) set_stub_id(x, id);
}
static void set_stub_id(Stmt* s, i64 id) {
    if (!s) return;
    set_stub_id(s->expr, id);
    set_stub_id(s->init, id), set_stub_id(s->body, id);
    for (Stmt* c : s->clist()) set_stub_id(c, id);
}

bool Parser::needs_other_files() {
    auto ours = [](SrcLoc l) {
        u32 end;
        const LineMapEntry* e = line_map_entry(l.line, &end);
        return e && StringView(e->file).starts_with(Cuda::embedded_root);
    };
    auto elsewhere = [&](const Var* v) {
        if (!v->undefined || !v->referenced) return false;
        const Cuda::Space s = Cuda::space_of(v);
        return s != Cuda::Space::None && s != Cuda::Space::Shared && s != Cuda::Space::SharedDynamic && !ours(v->loc);
    };
    return std::ranges::any_of(prog_.globals, elsewhere);
}

void Parser::note_classes() {
    for (const auto& [f, d] : dispatchers_)
        Cuda::class_of_asker.emplace(interner().name(d->name), interner().name(f->cls->sd->name));
    Vec<const StructDef*> open(object_classes_.begin(), object_classes_.end());
    while (!open.empty()) {
        const StructDef* sd = take_back(open);
        if (!Cuda::numbers_given.insert(Cuda::class_word(interner().name(sd->name))).second) continue;
        for (const BaseSpec& b : sd->bases)
            if (b.ty->sd->polymorphic) open.push_back(b.ty->sd);
    }
}

void Parser::finish_cuda() {
    place_stubs();
    if (Cuda::device() && !Cuda::own_names.empty()) {
        Cuda::needs_others |= needs_other_files();
        note_classes();
    }
    UnorderedMap<String, int> used;
    UnorderedMap<String, u32> units;
    auto unique = [&](String n) {
        if (int k = used[n]++) n += "$" + std::to_string(k);
        return n;
    };
    auto of_file = [&](String n, const void* p) {
        auto files = Cuda::named_by_file.find(n);
        auto unit = Cuda::own_units.find(p);
        if (auto it = Cuda::kernel_units.find(static_cast<const Func*>(p)); it != Cuda::kernel_units.end())
            unit = Cuda::own_units.try_emplace(p, it->second).first;
        const bool has_key = unit != Cuda::own_units.end() && unit->second < Cuda::file_keys.size();
        if (files == Cuda::named_by_file.end() || !has_key) return unique(std::move(n));
        const u32 key = Cuda::file_keys[unit->second];
        return unique(key == files->second[0] ? std::move(n) : Cuda::kernel_of_file(n, key));
    };
    auto named = [](const Var* v) {
        auto it = Cuda::variable_symbols.find(v);
        return it != Cuda::variable_symbols.end() && !it->second.empty();
    };
    if (Cuda::device()) prog_.main = nullptr, prog_.roots.clear();
    if (Cuda::device())
        for (Func* f : prog_.funcs)
            if (StringView n = interner().name(f->name); f->body && !f->runtime && n.starts_with("__ftl_dev_"))
                prog_.device_math[interner().intern(n.substr(10))] = f;
    if (Cuda::device() && Cuda::rules.fast_math)
        for (Func* f : prog_.funcs)
            if (StringView n = interner().name(f->name); f->body && !f->runtime && n.starts_with("__ftl_fast_"))
                prog_.device_math[interner().intern(n.substr(11))] = f;
    i64 next = i64{1} << 40;
    auto symbol = [&](Func* f) {
        auto known = Cuda::kernel_symbols.find(f);
        String n = known != Cuda::kernel_symbols.end() ? known->second : cuda_symbol(f);
        if (!n.empty()) return n;
        for (Type* p : f->ty->params) n += mangle(p);
        return Cuda::kernel_name(f, n);
    };
    auto library_table = [](const Var* v) {
        return Cuda::in_toolkit_header(v->loc, "curand") && Cuda::from_nvidia("curand");
    };
    auto own = [](StringView n, bool instance) {
        //@names-reported
        if (Cuda::own_names.empty()) return;
        const bool of_the_file = n.contains("_GLOBAL__N") || n.contains("Ul") || n.contains("Ut");
        if (!of_the_file && (instance || n.contains("__ftl_"))) return;
        //@end
        Cuda::own_symbols.emplace(n);
    };
    if (Cuda::device() && Cuda::relocatable)
        for (Func* f : prog_.funcs) {
            const u8 side = f->runtime || f->link ? 0 : Cuda::side_of(f);
            const bool shared = f->declared_inline || f->in_class || f->tmpl_inst || f->constexpr_kind > 1;
            const bool internal = (f->attrs & FnAttr::Internal) || interner().name(f->name).contains("(anonymous");
            const bool unneeded = f->body ? shared : !f->referenced;
            if (!(side & Cuda::DeviceSide) || (side & Cuda::KernelSide) || internal || unneeded) continue;
            prog_.device_links.push_back({f, symbol(f)});
            if (f->body) prog_.roots.push_back(f);
        }
    for (Func* f : prog_.funcs) {
        if (!Cuda::is_kernel(f) || f->link) continue;
        String n = symbol(f);
        if (auto unit = Cuda::kernel_units.find(f);
            unit != Cuda::kernel_units.end() && !Cuda::named_by_file.contains(n))
            if (auto [first, fresh] = units.try_emplace(n, unit->second); !fresh) {
                const u32 file = unit->second;
                const u32 key = file < Cuda::file_keys.size() ? Cuda::file_keys[file] : file;
                const String own = Cuda::kernel_of_file(n, key);
                if (first->second == unit->second || !units.try_emplace(own, unit->second).second)
                    fatal(f->loc, "two kernels have the name '{}': FTLC cannot tell their template arguments apart", n);
                n = own;
            }
        n = of_file(std::move(n), f);
        if (Cuda::device()) {
            prog_.kernels[f] = n;
            own(n, f->tmpl_inst && !(f->attrs & FnAttr::Internal));
            if (auto it = func_ids_.find(f); it != func_ids_.end()) prog_.kernel_ids[f] = it->second;
            prog_.roots.push_back(f);
            continue;
        }
        auto it = func_ids_.find(f);
        i64 id = it != func_ids_.end() ? it->second : next++;
        set_stub_id(f->body, id);
        Cuda::host_symbols.push_back({id, nullptr, std::move(n), 0, 0});
    }
    for (Var* v : prog_.globals) {
        const Cuda::Space s = Cuda::space_of(v);
        if (s == Cuda::Space::None || s == Cuda::Space::Shared || s == Cuda::Space::SharedDynamic) continue;
        if (v->undefined && !(Cuda::device() && Cuda::relocatable)) continue;
        if (Cuda::file_variables.contains(v) || library_table(v)) continue;
        String n = named(v) ? Cuda::variable_symbols[v] : Cuda::variable_name(interner().name(v->name));
        if (!Cuda::shared_constants.contains(n))
            n = Cuda::named_by_file.contains(n) ? of_file(std::move(n), v) : unique("$v." + n).substr(3);
        if (Cuda::device()) {
            prog_.device_vars[v] = n;
            own(n, false);
        } else {
            const u32 kind = s == Cuda::Space::Const ? 2 : s == Cuda::Space::Managed ? 3 : 1;
            Cuda::host_symbols.push_back({0, v, n, kind, v->ty->size});
        }
    }
    if (const Entry* e = Cuda::device() ? lookup(interner().intern("__ftl_rtc_name")) : nullptr;
        e && e->kind == EntryKind::Template)
        for (const auto& [key, t] : static_cast<TemplateDef*>(e->p)->class_inst) {
            if (!t || !t->sd || t->sd->bindings.size() < 2) continue;
            const TArg& a = t->sd->bindings[1].second;
            String n;
            if (auto it = prog_.kernels.find(a.fn()); a.fn() && it != prog_.kernels.end()) n = it->second;
            const Var* v = a.obj() && !a.obj()->crelocs().empty() ? a.obj()->crelocs()[0].target : a.obj();
            if (auto it = prog_.device_vars.find(v); v && it != prog_.device_vars.end()) n = it->second;
            const String number = std::to_string(t->sd->bindings[0].second.value);
            if (!n.empty()) Cuda::lowered_names += "// name " + number + " " + n + "\n";
        }
}

void Parser::point_to_managed() {
    for (usize k = 0, n = prog_.globals.size(); k < n; ++k) {
        Var* v = prog_.globals[k];
        if (!v || !Cuda::placed_later(v)) continue;
        const u32 name = interner().intern("__ftl_managed_" + std::to_string(k));
        Var* at = prog_.managed[v] = new_var(name, Types::ptr(Types::void_type));
        at->global = true;
        at->data().assign(target_ptr_size, 0);
        prog_.globals.push_back(at);
    }
    if (prog_.managed.empty()) return;
    const Entry* e = lookup(interner().intern("__ftl_managed_at"));
    prog_.managed_at = static_cast<Func*>(e->p);
    use(prog_.managed_at);
    if (!Cuda::part_named("__FTL_RESETS__")) prog_.managed_at->attrs |= FnAttr::Const | FnAttr::NoInline;
    drain_lazy();
}

void Parser::use_device_math() {
    Vec<u8> seen;
    for (bool more = true; more;) {
        more = false;
        for (auto [f, same] : asm_same_func_)
            for (auto [a, b] : {Pair<Func*, Func*>{f, same}, Pair<Func*, Func*>{same, f}})
                if (a->referenced && !a->body && !a->link && b->lazy && !b->body) a->link = b, use(b), more = true;
        seen.resize(prog_.funcs.size(), 0);
        for (usize k = 0; k < seen.size(); ++k) {
            Func* f = prog_.funcs[k];
            if (seen[k] || !f->runtime || !f->referenced) continue;
            seen[k] = 1;
            StringView n = interner().name(f->name);
            if (n.starts_with("std::")) n.remove_prefix(5);
            for (const char* prefix : {"__ftl_dev_", "__ftl_fast_"})
                for (const char* suffix : {"", "f"}) {
                    if (prefix[6] == 'f' && !Cuda::rules.fast_math) continue;
                    const String wanted = String(prefix) + String(n) + suffix;
                    const i64 sym = interner().find(wanted);
                    const Entry* e = sym < 0 ? nullptr : lookup(static_cast<u32>(sym));
                    if (!e) Cuda::want(wanted);
                    if (Func* g = e && e->kind == EntryKind::Func ? static_cast<Func*>(e->p) : nullptr; g && !g->body) {
                        use(g);
                        more = true;
                    }
                }
        }
        drain_lazy();
    }
}

void Parser::use_runtime_compiled_names() {
    const Entry* e = lookup(interner().intern("__ftl_rtc_name"));
    if (!e || e->kind != EntryKind::Template) return;
    for (const auto& [key, t] : static_cast<TemplateDef*>(e->p)->class_inst)
        if (t && t->sd && t->sd->bindings.size() > 1)
            if (Func* f = t->sd->bindings[1].second.fn()) use(f);
}

void Parser::note_folded_number(const Expr* e, const Type* to) {
    auto to_function = [](const Type* t) { return t->is_ptr() && t->base->kind == TypeKind::Func; };
    if (e->kind == ExprKind::Int && to_function(e->ty) && to->kind != TypeKind::Void && to->kind != TypeKind::Bool
        && !to_function(to))
        numbers_folded_.insert(e->ival);
}

void Parser::check_shared_start(usize dpos, u32 name, SrcLoc dloc) {
    if (!is(Tok::Assign) && !is(Tok::LBrace) && !is(Tok::LParen)) return;
    auto shared_name = [&](const Token& t) { return t.sym == name && has_mark(t, SufShared); };
    if (std::any_of(toks_.begin() + isize(dpos), toks_.begin() + isize(pos_), shared_name))
        error(dloc, "the '__shared__' variable '{}' cannot have a start value: assign to it in the kernel",
              interner().name(name));
}

}
