// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

    static void find_used_numbers(const Program& prog, const Module& mod) {
        UnorderedSet<i64> used;
        for (const auto& [number, g] : prog.fn_by_number)
            if (g.used) used.insert(number);
        Vec<u8> reached(mod.globals.size(), 0);
        Vec<usize> data;
        auto reach = [&](i64 g) {
            const usize k = static_cast<usize>(g);
            if (g >= 0 && k < reached.size() && !std::exchange(reached[k], 1)) data.push_back(k);
        };
        for (usize g = 0; g < mod.globals.size(); ++g)
            if (mod.globals[g].space != Cuda::Space::None || !mod.globals[g].device_name.empty())
                reach(static_cast<i64>(g));
        UnorderedMap<const Function*, u64> values;
        const auto look_at = [&](const Function* f) {
            UnorderedSet<const Inst*> open;
            auto value_goes = [&](const Inst* i, usize k) {
                if (i->op == Op::Call && i->callee && k < 64) {
                    const Function& g = *i->callee;
                    if (g.dispatch_arg == static_cast<i32>(k)) return false;
                    if (!g.blocks.empty() && k < g.params.size()) return (values[&g] >> k & 1) != 0;
                }
                return !(i->op == Op::Store && k == 1 && i->ops[0]->op == Op::Alloca && !open.contains(i->ops[0]));
            };
            for (bool more = true; std::exchange(more, false);)
                for (const Inst* i : insts_of(*f))
                    for (usize k = 0; k < i->ops.size(); ++k) {
                        const Inst* o = i->ops[k];
                        if (o->op == Op::Load && value_goes(i, k)) o = o->ops[0];
                        else if (k == 0 && (i->op == Op::Load || i->op == Op::Store)) continue;
                        if (o->op == Op::GlobalAddr) reach(o->imm);
                        if (o->op == Op::Alloca) more |= open.insert(o).second;
                    }
            u64 goes = 0;
            for (const Inst* i : insts_of(*f))
                for (usize k = 0; k < i->ops.size(); ++k) {
                    const Inst* o = i->ops[k];
                    if (o->op == Op::Arg && o->imm < 64 && value_goes(i, k)) goes |= u64{1} << o->imm;
                    if (o->op == Op::Const && f->dispatch_arg < 0 && prog.fn_by_number.contains(o->imm)
                        && value_goes(i, k))
                        used.insert(o->imm);
                }
            return std::exchange(values[f], goes) != goes;
        };
        for (bool more = true; std::exchange(more, false);)
            for (const Function* f : mod.funcs) more |= look_at(f);
        while (!data.empty()) {
            const Global& g = mod.globals[take_back(data)];
            for (const Global::Reloc& r : g.relocs) reach(r.global_index);
            for (usize at = 0; at + 4 <= g.data.size(); ++at) {
                u32 v;
                std::memcpy(&v, g.data.data() + at, 4);
                if (prog.fn_by_number.contains(v)) used.insert(v);
            }
        }
        for (i64 v : used) {
            const Program::Numbered& g = prog.fn_by_number.at(v);
            Cuda::function_numbers.push_back({v, g.name});
            if (!Cuda::is_kernel(g.f)) Cuda::numbers_given.insert("function");
        }
    }
    static Vec<u32> pointers_in(const Type* t) {
        Vec<Pair<u32, u32>> all, other;
        auto visit = [&](auto& self, const Type* x, u32 at) -> void {
            if (all.size() + other.size() > 1000) return;
            if (x->kind == TypeKind::Array) {
                for (u64 k = 0; x->base->size && k < static_cast<u64>(x->size / x->base->size); ++k) {
                    if (all.size() + other.size() > 1000) return;
                    self(self, x->base, at + static_cast<u32>(k * x->base->size));
                }
            } else if (x->is_struct() && x->sd) {
                for (const BaseSpec& b : x->sd->bases)
                    if (!b.ty->empty_class()) self(self, b.ty, at + b.offset);
                for (const Field& f : x->sd->fields)
                    if (f.ty && f.ty->size && !f.zero_size) self(self, f.ty, at + f.offset);
            } else if (x->size) {
                const bool data = x->kind == TypeKind::Ptr && x->size == 8 && x->base->kind != TypeKind::Func;
                (data ? all : other).push_back({at, at + static_cast<u32>(x->size)});
            }
        };
        visit(visit, t, 0);
        Vec<u32> out;
        if (all.size() + other.size() > 1000) return out;
        for (auto [from, to] : all) {
            auto overlaps = [&](const Pair<u32, u32>& o) { return o.first < to && from < o.second; };
            if (std::ranges::none_of(other, overlaps)) out.push_back(from);
        }
        return out;
    }
    static KernelInfo* interface_of(const Func* f, const String& name) {
        auto* k = arena().make<KernelInfo>();
        k->name = name;
        const bool result = f->ty->base->is_aggregate() && f->hidden;
        if (result) {
            k->result_size = static_cast<u32>(f->ty->base->size);
            k->result_align = static_cast<u32>(std::max<u64>(f->ty->base->align, 1));
        }
        for (usize n = result; n < f->ty->params.size(); ++n) {
            const Type* p = f->ty->params[n];
            const bool ref = p->kind == TypeKind::Ref && p->copy_in;
            const Type* v = ref ? p->base : p;
            const bool grid_constant = f->body && (f->params[n]->cv & Var::grid_constant);
            const u32 size = static_cast<u32>(v->size), align = static_cast<u32>(std::max<u64>(v->align, 1));
            k->params.push_back({size, align, ref ? Ty::None : mem_ty(v), p->kind == TypeKind::Ptr,
                                 ref || grid_constant, grid_constant, !ref && !v->is_unsigned(), {}});
            if (k->params.back().by_ref && v->size <= 4096) k->params.back().pointers = pointers_in(v);
        }
        return k;
    }
    Func* device_version(const Func* f) const {
        auto same = [&](const Func* d) {
            if (d->ty->params.size() != f->ty->params.size() || d->ty->base->kind != f->ty->base->kind) return false;
            for (usize k = 0; k < d->ty->params.size(); ++k)
                if (d->ty->params[k]->kind != f->ty->params[k]->kind) return false;
            return true;
        };
        const auto& m = prog_.device_math;
        if (auto it = m.find(f->name); it != m.end() && same(it->second)) return it->second;
        if (f->ty->params.empty() || f->ty->params[0]->kind != TypeKind::Float || f->tmpl_inst) return nullptr;
        StringView n = interner().name(f->name);
        if (n.starts_with("std::")) n.remove_prefix(5);
        const i64 single = interner().find(String(n) + "f");
        if (single < 0) return nullptr;
        auto it = m.find(static_cast<u32>(single));
        return it != m.end() && same(it->second) ? it->second : nullptr;
    }
    static bool has_device_value(const Var* v) {
        if (v->tls || v->lazy_guard) return false;
        if (v->ro_image || (v->is_const && v->has_init)) return true;
        const auto& relocs = v->crelocs();
        if (!v->has_init) return false;
        if (v->ty->kind == TypeKind::Ref) {
            const Var* target = relocs.size() == 1 ? relocs[0].target : nullptr;
            return target && target->is_const && has_device_value(target);
        }
        return (v->cv & Var::obj_const) && relocs.empty();
    }
    static bool is_host_only(const Func* g) {
        if (g->runtime || g->implicit || g->dispatcher || g->fp_thunk || g->cls || g->inst_of) return false;
        if (!g->body || !g->loc.line || g->constexpr_kind >= 2) return false;
        return !(Cuda::side_of(g) & (Cuda::DeviceSide | Cuda::KernelSide))
            && !interner().name(g->name).contains("lambda");
    }
    [[gnu::noinline, gnu::cold]] void note_host_variable(const Expr* e) {
        const Var* v = e->var;
        const StringView name = interner().name(v->name);
        const usize number = name.find('.');
        if (src_->runtime || Cuda::space_of(v) != Cuda::Space::None || !v->loc.line) return;
        if (v->ty->empty_class() || has_device_value(v)) return;
        if (number != StringView::npos && !Cuda::host_statics.contains(v)) return;
        String text = diag_where(e->loc) + ": '" + String(name.substr(0, number)) + "' is a host variable: ";
        text += "device code in '" + String(interner().name(src_->name));
        text += "' does not see its value, and nvcc refuses it";
        Guard lock(sh_.mu);
        sh_.mod.host_uses.push_back({f_, v->id, std::move(text)});
    }
    UnorderedMap<const Inst*, u32> packed_at_;
    UnorderedMap<const Var*, u32> packed_behind_;
    u32 known_align(const Expr* e) const {
        const u32 own = std::max(1u, static_cast<u32>(e->ty->align));
        if (e->kind == ExprKind::Deref) return std::min(own, align_behind(e->a, own));
        if (e->kind != ExprKind::Member) return own;
        return align_after(known_align(e->a), e->ival);
    }
    static u32 align_after(u32 align, i64 off) {
        return off ? std::min<u32>(align, 1u << std::min(std::countr_zero(static_cast<u64>(off)), 16)) : align;
    }
    static bool is_or_has_base(const StructDef* cls, const StructDef* base) {
        return cls == base
            || any_of(cls->bases, [&](const BaseSpec& b) { return is_or_has_base(b.ty->sd, base); });
    }
    u32 align_behind(const Expr* pointer, u32 otherwise) const {
        if (pointer->kind == ExprKind::Var) {
            auto it = packed_behind_.find(pointer->var);
            return it == packed_behind_.end() ? otherwise : it->second;
        }
        if (pointer->kind == ExprKind::AddrOf) return known_align(pointer->a);
        if (pointer->kind != ExprKind::Add && pointer->kind != ExprKind::Cast) return otherwise;
        const Expr* from = pointer->kind == ExprKind::Add && !pointer->a->ty->is_ptr() ? pointer->b : pointer->a;
        if (!from->ty->is_ptr()) return otherwise;
        const Type *source = from->ty->base, *target = pointer->ty->base;
        if (source->is_class() && target->is_class() && is_or_has_base(source->sd, target->sd)) {
            const u32 align = align_behind(from, source->align);
            const bool plus_const = pointer->kind == ExprKind::Add && pointer->b->kind == ExprKind::Int;
            return plus_const ? align_after(align, pointer->b->ival) : align;
        }
        return pointer->kind == ExprKind::Add ? align_behind(from, otherwise) : otherwise;
    }
    u32 align_at(const Inst* address, const Type* type) const {
        auto it = packed_at_.find(address);
        return it == packed_at_.end() ? type->align : std::min(type->align, it->second);
    }
    void limit_align(const Inst* address, const Type* type, u32 align) {
        if (align < type->align && (type->size <= 8 || type->is_aggregate())) packed_at_[address] = align;
    }
    Inst* packed_copy(Inst* dst, Inst* src, u64 size, u32 align) {
        Inst* m = emit(Op::MemCopy, Ty::None, {dst, src});
        m->imm = static_cast<i64>(size), m->set_align(align);
        return m;
    }
    void note_member_align(const Expr* e) {
        if (!Cuda::device() || e->kind != ExprKind::Member || !e->a->ty || cur_->insts.empty()) return;
        const u32 a = known_align(e);
        Inst* x = cur_->insts.back();
        if ((x->op == Op::Load || x->op == Op::Store) && a > ty_size(x->mem) && a <= 16) x->set_align(a);
    }
    bool polls(usize first) const {
        return std::any_of(f_->blocks.begin() + first, f_->blocks.end(),
                           [&](const Block* b) { return any_of(b->insts, reads_shared); });
    }
    Inst* bit_at(Inst* unit, i64 off, u32 size) {
        Inst* a = offset(unit, off);
        if (Cuda::device() && a != unit) {
            auto it = packed_at_.find(unit);
            const u32 known = it != packed_at_.end() ? it->second : 8;
            const u32 align = std::min(known, 1u << std::countr_zero(static_cast<u64>(off) | 8));
            if (align < size) packed_at_[a] = align;
        }
        return a;
    }
    struct Part {
        i64 off;
        Ty mem;
        bool sign = false;
    };
    static Ty register_ty(Ty mem) {
        return mem == Ty::F32 || mem == Ty::F64 || mem == Ty::I64 ? mem : Ty::I32;
    }
    static bool parts_of(const Type* t, i64 off, Vec<Part>& out, usize limit) {
        if (out.size() > limit) return false;
        if (t->kind == TypeKind::Array) {
            if (t->count < 0) return false;
            for (i64 k = 0; k < t->count; ++k)
                if (!parts_of(t->base, off + k * static_cast<i64>(t->base->size), out, limit)) return false;
            return true;
        }
        if (!t->is_struct()) {
            const bool scalar = t->is_float() || t->is_integer() || t->kind == TypeKind::Ptr
                || t->kind == TypeKind::Ref;
            if (t->size > 8 || !t->size || !scalar) return false;
            out.push_back({off, mem_ty(t), !t->is_unsigned()});
            return out.size() <= limit;
        }
        const StructDef* sd = t->sd;
        auto raw = [&] {
            u32 step = std::min<u32>(std::max<u32>(static_cast<u32>(t->align), 1), 8);
            for (u64 at = 0; at < t->size;) {
                u32 w = step;
                while (w > t->size - at) w >>= 1;
                const Ty mem = w == 8 ? Ty::I64 : w == 4 ? Ty::I32 : w == 2 ? Ty::I16 : Ty::I8;
                out.push_back({off + static_cast<i64>(at), mem});
                at += w;
                if (out.size() > limit) return false;
            }
            return true;
        };
        if (!sd || sd->is_union || sd->polymorphic || !sd->vbases.empty()) return raw();
        for (const Field& f : sd->fields)
            if (f.bit_width || f.in_union || !f.ty || (f.packed_align && f.packed_align < f.ty->align)) return raw();
        for (const BaseSpec& b : sd->bases)
            if (!b.ty->empty_class() && b.ty->align > t->align) return raw();
        for (const BaseSpec& b : sd->bases)
            if (!b.ty->empty_class() && !parts_of(b.ty, off + b.offset, out, limit)) return false;
        for (const Field& f : sd->fields)
            if (!f.zero_size && !f.ty->empty_class() && !parts_of(f.ty, off + f.offset, out, limit)) return false;
        return true;
    }
    bool device_copy(Inst* dst, Inst* src, const Type* t) {
        Vec<Part> ps;
        if (!parts_of(t, 0, ps, 64)) return false;
        for (usize k = 0; t->align >= 4 && k < ps.size();) {
            usize n = k;
            while (n < ps.size() && ps[n].mem == Ty::I8 && ps[n].off == ps[k].off + static_cast<i64>(n - k)) ++n;
            if (n - k < 8 || ps[k].off % 4) {
                k = n + (n == k);
                continue;
            }
            const usize words = (n - k) / 4;
            for (usize w = 0; w < words; ++w) ps[k + w] = {ps[k].off + static_cast<i64>(4 * w), Ty::I32, true};
            ps.erase(ps.begin() + static_cast<isize>(k + words), ps.begin() + static_cast<isize>(k + 4 * words));
            k += words + (n - k) % 4;
        }
        auto part_align = [&](const Part& p) {
            return align_after(std::min<u32>(t->align, 16), p.off);
        };
        Vec<Inst*> vs;
        for (const Part& p : ps) {
            Inst* l = emit(Op::Load, register_ty(p.mem), {offset(src, p.off)});
            l->mem = p.mem;
            l->mem_signed = p.sign;
            l->set_align(part_align(p));
            vs.push_back(l);
        }
        for (usize k = 0; k < ps.size(); ++k) {
            Inst* s = emit(Op::Store, Ty::None, {offset(dst, ps[k].off), vs[k]});
            s->mem = ps[k].mem;
            s->set_align(part_align(ps[k]));
        }
        return true;
    }
    bool device_zero(Inst* dst, const Type* t) {
        Vec<Part> ps;
        if (!parts_of(t, 0, ps, 64)) return false;
        for (const Part& p : ps)
            emit(Op::Store, Ty::None, {offset(dst, p.off), zero_of(register_ty(p.mem))})->mem = p.mem;
        return true;
    }
    void zero_object(Inst* addr, const Type* t) {
        if (!Cuda::device() || align_at(addr, t) < t->align || !device_zero(addr, t)) zero_fill(addr, t->size);
    }
    Inst* device_launch(Inst* config, Expr* e) {
        Inst* r = value(e);
        auto& at = cur_->insts;
        for (usize k = at.size(); k-- > 0;) {
            if (at[k]->op != Op::Call || !at[k]->callee->kernel) continue;
            Inst* call = at[k];
            std::erase(config->block->insts, config);
            at.insert(std::find(at.begin(), at.end(), call), config);
            config->block = cur_;
            break;
        }
        return r;
    }
    static bool args_before_object(const Expr* e, const Vec<Expr*>& args) {
        const usize first = e->fn->hidden + (e->fn->dispatcher && e->fn->fp_id == e->fn->hidden);
        if (!first || args.size() < first || e->fn->is_ctor) return false;
        const std::span all(args);
        const auto effects = [](const Expr* a) { return has_side_effects(a); };
        return Cuda::arguments_first(all.subspan(first)) && std::ranges::any_of(all, effects);
    }
    static bool cuda_global(const Program& prog, Var* g, Global& gl) {
        gl.space = Cuda::space_of(g);
        const bool constant = Cuda::device() && (g->ro_image || (g->is_const && g->has_init))
            && (gl.space == Cuda::Space::None || gl.space == Cuda::Space::Const || gl.space == Cuda::Space::Global);
        if (gl.space != Cuda::Space::None) {
            g->ro_image = false;
            gl.align = std::max<u32>(g->ty->align, g->align);
        }
        if (auto it = Cuda::files_of.find(g); it != Cuda::files_of.end()) gl.of = it->second;
        if (auto it = prog.device_vars.find(g); it != prog.device_vars.end()) gl.device_name = it->second;
        gl.external = g->undefined && Cuda::device() && Cuda::separate;
        return constant;
    }
    static Function* export_wrapper(Function* f) {
        Function* w = arena().make<Function>();
        w->name = "__ftl_export." + f->name;
        w->params = f->params, w->ret_ty = f->ret_ty, w->ret_bool = f->ret_bool;
        IRBuilder b(*w, w->new_block());
        Inst* call = b.make(Op::Call, f->ret_ty);
        call->callee = f;
        for (usize k = 0; k < f->params.size(); ++k) {
            Inst* arg = w->new_inst(Op::Arg, f->params[k]);
            arg->imm = i64(k);
            w->blocks[0]->insert_at(k, arg);
            call->ops.push_back(arg);
        }
        if (f->ret_ty == Ty::None) b.make(Op::Ret, Ty::None);
        else b.make(Op::Ret, Ty::None, {call});
        return w;
    }
    static void add_device_links(const Program& prog, Module& mod) {
        for (const auto& [f, name] : prog.device_links) {
            Function* irf = f->lower_node ? LowerShared::node_of(f).irf : nullptr;
            if (!irf) continue;
            if (f->body) mod.funcs.push_back(irf = export_wrapper(irf));
            mod.device_links[irf] = Lowerer::interface_of(f, name);
        }
    }
    void device_function(const Func* f, Function* irf) const {
        irf->of_program = Cuda::separate && !f->declared_inline && !f->in_class && !f->tmpl_inst
            && f->constexpr_kind < 2 && !(f->attrs & FnAttr::Internal)
            && !(f->cls && f->cls->sd && !f->cls->sd->bindings.empty()) && !irf->name.contains("anonymous");
        if (f->ptx_label) irf->ptx = interner().name(f->ptx_label).data();
        if (auto r = Cuda::body_rules.find(f); r != Cuda::body_rules.end()) {
            irf->rules = r->second.own;
            irf->rules_of_files = r->second.files;
        }
        if (auto it = prog_.kernels.find(f); it != prog_.kernels.end()) {
            irf->kernel = interface_of(f, it->second);
            if (auto o = Cuda::files_of.find(f); o != Cuda::files_of.end()) irf->kernel->file = o->second.file;
            const u32 file = irf->kernel->file - 1;
            const bool own_limit = file < Cuda::file_registers.size();
            irf->kernel->max_registers = own_limit ? Cuda::file_registers[file] : Cuda::max_registers;
            if (auto n = prog_.kernel_ids.find(f); n != prog_.kernel_ids.end()) irf->kernel->id = n->second;
        }
    }
    Inst* managed_addr(const Var* v) {
        auto it = prog_.managed.find(v);
        if (it == prog_.managed.end()) return nullptr;
        Inst *at = global_addr(it->second->id), *start = global_addr(v->id);
        Inst* call = emit(Op::Call, ptr_ty, {at, start});
        call->callee = func_of(prog_.managed_at);
        return call;
    }
    Inst* packed_load(const Type* t, Inst* addr, u8 tb, bool vol) {
        auto it = packed_at_.find(addr);
        if (it == packed_at_.end()) return nullptr;
        Inst* tmp = new_alloca(8, 8);
        packed_copy(tmp, addr, t->size, it->second);
        return load(t, tmp, tb, vol);
    }
    bool packed_store(const Type* t, Inst* addr, Inst* v, u8 tb, bool vol) {
        auto it = packed_at_.find(addr);
        if (it == packed_at_.end()) return false;
        const u32 k = it->second;
        Inst* tmp = new_alloca(8, 8);
        store(t, tmp, v, tb, vol);
        packed_copy(addr, tmp, t->size, k);
        return true;
    }
    void device_fill(Inst* addr, u32 size) {
        if (size > 64 && prog_.memset) {
            Inst* call = emit(Op::Call, Ty::None, {addr, iconst(0, Ty::I32), iconst(size, Ty::I64)});
            call->callee = func_of(prog_.memset);
            return;
        }
        for (u32 o = 0; o < size; ++o) store_imm(Types::char_type, addr, o, 0);
    }
    Inst* copy_on_device(Inst* dst, Inst* src, const Type* t, u32 bytes) {
        u32 align = t->align;
        for (Inst* address : {dst, src})
            if (auto it = packed_at_.find(address); it != packed_at_.end()) align = std::min(align, it->second);
        if (align < t->align) return packed_copy(dst, src, bytes, align);
        if (bytes == t->size && device_copy(dst, src, t)) return nullptr;
        return packed_copy(dst, src, bytes, std::max<u32>(static_cast<u32>(t->align), 1));
    }
    Inst* cuda_call(Expr* e) {
        if (Cuda::device() && !e->fn->body && e->fn->extern_c && e->args().size() == 1
            && interner().name(e->fn->name).ends_with("__nvvm_reflect")) {
            const Expr* a = e->args()[0];
            while (a->kind == ExprKind::Cast || a->kind == ExprKind::AddrOf) a = a->a;
            if (a->kind != ExprKind::Str) error(e->loc, "the argument of '__nvvm_reflect' is not a string literal");
            return iconst(Cuda::reflected(sh_.mod.strings[static_cast<usize>(a->ival)]), Ty::I32);
        }
        if (Cuda::device() && !src_->runtime && is_host_only(e->fn)) {
            diag_help("mark it '__device__' or '__host__ __device__'");
            error(e->loc, "'%s' is a host function: device code cannot call it", Types::signature(e->fn).c_str());
        }
        if (Cuda::device() || !e->fn->ptx_label) return nullptr;
        for (Expr* a : e->cargs()) value(a);
        if (e->fn->ty->base->kind == TypeKind::Void) return iconst(0, Ty::I64);
        Inst* z = zero_of(abi_ty(e->fn->ty->base));
        return z->ty == Ty::F32 ? emit(Op::FExt, Ty::F64, {z}) : z;
    }
    void note_update(const Expr* e) {
        auto below_casts = [](const Expr* x) { while (x->kind == ExprKind::Cast) x = x->a; return x; };
        const Expr* op = below_casts(e->b);
        const bool binary = op->kind >= ExprKind::Add && op->kind <= ExprKind::BitXor;
        if (binary && below_casts(op->a) == e->a) update_ = op;
    }
    void note_packed_pointer(const Expr* e) {
        if (e->a->kind != ExprKind::Var) return;
        if (!(e->a->var->is_temp ? e->ty->is_ptr() : e->a->ty->kind == TypeKind::Ref)) return;
        if (const u32 own = e->ty->base->align, k = align_behind(e->b, own); k < own) packed_behind_[e->a->var] = k;
    }
    const Expr* update_ = nullptr;
