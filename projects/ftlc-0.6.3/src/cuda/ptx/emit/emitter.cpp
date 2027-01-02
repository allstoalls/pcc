// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

String Emitter::run() {
    prepare();
    String head = f_.kernel ? kernel_signature() + "\n" + kernel_limits() : function_signature() + "\n";
    if (names_.to_recursion.contains(&f_)) find_hidden_tests();
    for (usize b = 0; b < order_.size(); ++b) emit_block(b);
    if (copies_) Coalescer(out_, register_count_).run();
    while (Coalescer(out_, register_count_).set_sums_early()) {}
    const bool halves = HalfRegisters(out_, register_count_[0]).run();
    String s = doubles_pool() + head + "{\n";
    if (stack_size_)
        s += "\t.local .align " + std::to_string(stack_align_) + " .b8 __local_depot[" + std::to_string(stack_size_)
            + "];\n";
    if (halves) s += "\t.reg .b16 %h<" + std::to_string(register_count_[0] + 1) + ">;\n";
    s += registers() + "\n";
    s += needed_addresses();
    s += out_;
    s += "}\n";
    return s;
}

String Emitter::kernel_limits() const {
    u32 registers = f_.kernel->max_registers;
    String limits;
    for (const Block* b : order_)
        for (const Inst* i : b->insts) {
            if (i->op != Op::Call || !i->callee->ptx || !StringView(i->callee->ptx).starts_with(limit_label)) continue;
            limits += kernel_limit(i, registers);
            if (limits.contains(".maxclusterrank") && limits.contains(".explicitcluster"))
                unsupported(i, "a kernel has '__cluster_dims__' or a third number in '__launch_bounds__', not both");
        }
    if (registers) limits += ".maxnreg " + std::to_string(registers) + "\n";
    return limits;
}

String Emitter::doubles_pool() const {
    if (pooled_doubles_.empty()) return {};
    String list;
    for (u64 bits : pooled_doubles_) list += std::format("{}0d{:016X}", list.empty() ? "" : ", ", bits);
    return ".const .align 16 .f64 " + pool_name(names_.funcs.at(&f_)) + "[" + std::to_string(pooled_doubles_.size())
        + "] = {" + list + "};  // const\n";
}

String Emitter::needed_addresses() {
    String names;
    UnorderedSet<i64> listed;
    for (const Block* b : order_)
        for (const Inst* i : b->insts)
            if (i->op == Op::GlobalAddr && m_.globals[usize(i->imm)].readonly && !listed.contains(i->imm)) {
                if (!needs_address(f_, users(), i)) continue;
                listed.insert(i->imm);
                names += " " + names_.globals[usize(i->imm)];
            }
    return names.empty() ? names : "\t// addresses:" + names + "\n";
}

String Emitter::registers() const {
    static constexpr struct {
        Ty t;
        const char* type;
    } classes[] = {{Ty::I32, ".b32"}, {Ty::I64, ".b64"}, {Ty::F32, ".f32"}, {Ty::F64, ".f64"}};
    String s;
    if (register_count_[predicates]) s += "\t.reg .pred %p<" + std::to_string(register_count_[predicates] + 1) + ">;\n";
    for (int c = 0; c < 4; ++c)
        if (register_count_[c])
            s += String("\t.reg ") + classes[c].type + " " + register_prefix(classes[c].t) + "<"
                + std::to_string(register_count_[c] + 1) + ">;\n";
    return s;
}

String Emitter::kernel_signature() {
    const KernelInfo* k = f_.kernel;
    String head = ".visible .entry " + names_.funcs[&f_] + "(";
    u32 bytes = 0;
    for (usize i = 0; i < k->params.size(); ++i) {
        const KernelParam& p = k->params[i];
        const u32 align = max(p.align, 1u);
        bytes = (bytes + align - 1) / align * align + p.size;
        head += i ? ",\n\t" : "\n\t";
        String n = param(i);
        if (p.by_ref || p.mem == Ty::None)
            head += ".param .align " + std::to_string(align) + " .b8 " + n + "["
                + std::to_string(max(p.size, 1u)) + "]";
        else head += ".param ." + String(memory_type(p.mem, false)) + " " + n;
    }
    if (bytes > 4352) need_version(81);
    return head + "\n)";
}

String Emitter::function_signature() {
    String s = public_itself(m_, f_) ? ".visible .func " : ".func ";
    if (f_.ret_ty != Ty::None) s += String("(.param .b") + bits_suffix(f_.ret_ty) + " func_retval0) ";
    s += names_.funcs[&f_] + "(";
    for (usize i = 0; i < f_.params.size(); ++i)
        s += String(i ? ",\n\t" : "\n\t") + ".param .b" + bits_suffix(f_.params[i]) + " " + param(i);
    return s + (f_.params.empty() ? ")" : "\n)");
}

bool Emitter::public_itself(const Module& m, const Function& f) {
    const KernelInfo* l = link_of(m, &f);
    return l && !l->result_size && none_of(l->params, &KernelParam::by_ref);
}

String Emitter::linked_signature() const {
    const KernelInfo& l = *link_of(m_, &f_);
    String s = ".func ";
    if (l.result_size) s += "(" + class_parameter(l.result_size, l.result_align, "func_retval0") + ") ";
    else if (f_.ret_ty != Ty::None) s += String("(.param .b") + bits_suffix(f_.ret_ty) + " func_retval0) ";
    s += l.name + "(";
    for (usize k = 0; k < l.params.size(); ++k)
        s += (k ? ",\n\t" : "\n\t") + parameter(l.params[k], f_.params[k + (l.result_size > 0)],
            l.name + "_param_" + std::to_string(k));
    return s + (l.params.empty() ? ")" : "\n)");
}

String Emitter::export_text() {
    const KernelInfo& l = *link_of(m_, &f_);
    Vec<Pair<String, String>> args;
    auto memory = [&](u32 size, u32 align) {
        const String name = "__class" + std::to_string(args.size()), near = fresh(Ty::I64), generic = fresh(Ty::I64);
        line(".local .align " + std::to_string(align) + " .b8 " + name + "[" + std::to_string(max(size, 1u)) + "]");
        line("mov.u64 " + near + ", " + name);
        line("cvta.local.u64 " + generic + ", " + near);
        args.push_back({"64", generic});
        return name;
    };
    const String result = l.result_size ? memory(l.result_size, l.result_align) : String();
    for (usize k = 0; k < l.params.size(); ++k) {
        const KernelParam& p = l.params[k];
        const String from = l.name + "_param_" + std::to_string(k);
        const Ty ty = f_.params[args.size()];
        if (p.by_ref) copy_class(p.size, p.align, "ld.param.b", from, "st.local.b", memory(p.size, p.align));
        else {
            args.push_back({bits_suffix(ty), fresh(ty)});
            line("ld.param.b" + args.back().first + " " + args.back().second + ", [" + from + "]");
        }
    }
    out_ += "\t{\n";
    String list;
    for (usize k = 0; k < args.size(); ++k) {
        const String n = "param" + std::to_string(k);
        line(".param .b" + args[k].first + " " + n);
        line("st.param.b" + args[k].first + " [" + n + "+0], " + args[k].second);
        list += (k ? ", " : "") + n;
    }
    const bool value = f_.ret_ty != Ty::None;
    const String bits = value ? bits_suffix(f_.ret_ty) : "", r = value ? fresh(f_.ret_ty) : "";
    if (value) line(".param .b" + bits + " retval0");
    line("call.uni " + String(value ? "(retval0), " : "") + names_.funcs[&f_] + ", (" + list + ")");
    if (value) line("ld.param.b" + bits + " " + r + ", [retval0+0]");
    out_ += "\t}\n";
    if (l.result_size) copy_class(l.result_size, l.result_align, "ld.local.b", result, "st.param.b", "func_retval0");
    else if (value) line("st.param.b" + bits + " [func_retval0+0], " + r);
    line("ret");
    return ".visible " + linked_signature() + "\n{\n" + registers() + out_ + "}\n";
}

String Emitter::class_parameter(u32 size, u32 align, const String& name) {
    return ".param .align " + std::to_string(align) + " .b8 " + name + "[" + std::to_string(max(size, 1u)) + "]";
}

String Emitter::parameter(const KernelParam& p, Ty ty, const String& name) {
    return p.by_ref ? class_parameter(p.size, p.align, name) : String(".param .b") + bits_suffix(ty) + " " + name;
}

void Emitter::copy_class(u32 size, u32 align, StringView load, const String& from, StringView store, const String& to) {
    for (u32 at = 0; at < size;) {
        u32 w = min(align, 8u);
        while (at + w > size) w /= 2;
        const String r = fresh(w == 8 ? Ty::I64 : Ty::I32), where = "+" + std::to_string(at) + "]";
        const String bits = std::to_string(w * 8);
        line(String(load) + bits + " " + r + ", [" + from + where);
        line(String(store) + bits + " [" + to + where + ", " + r);
        at += w;
    }
}

String Emitter::kernel_limit(const Inst* i, u32& registers) const {
    i64 n[3] = {};
    for (usize k = 0; k < i->ops.size(); ++k) {
        if (!i->ops[k]->is_const()) unsupported(i, "the limits of a kernel need constants");
        n[k] = i->ops[k]->imm;
    }
    const StringView kind = StringView(i->callee->ptx).substr(limit_label.size());
    String s;
    auto line = [&](const char* directive, i64 v) {
        if (v > 0) s += directive + std::to_string(v) + "\n";
    };
    if (kind == "launch") {
        line(".maxntid ", n[0]);
        line(".minnctapersm ", n[1]);
        if (Cuda::arch.sm >= 90) line(".maxclusterrank ", n[2]);
    } else if (kind == "registers") {
        registers = u32(n[0]);
    } else if (Cuda::arch.sm < 90) {
        unsupported(i, "'__cluster_dims__' needs -arch=sm_90 or a later GPU");
    } else if (n[0] > 0) {
        s = ".explicitcluster\n.reqnctapercluster " + std::to_string(n[0]) + ", " + std::to_string(n[1]) + ", "
            + std::to_string(n[2]) + "\n";
    }
    return s;
}

void Emitter::prepare() {
    number_blocks(f_);
    compute_rpo(f_);
    order_blocks();
    const usize n = usize(f_.next_id);
    space_.assign(n, Space::Unknown), widened_.assign(n, 0);
    register_.assign(n, 0), predicate_.assign(n, 0);
    boolean_.assign(n, 0), wants_predicate_.assign(n, 0), wants_register_.assign(n, 0);
    for (Block* b : order_)
        for (Inst* i : b->insts) boolean_[id(i)] = makes_boolean(i, boolean_);
    plan_stack();
    plan_params();
    infer_spaces();
    if (Cuda::arch.sm == 86) hide_shared_scales();
    plan_fusion();
    spell_negations();
    part_extremes();
    mark_needed();
    plan_vectors();
    plan_booleans();
    count_switch_tests();
    flip_twins();
    share_loop_registers();
    join_phi_registers();
}

u32 Emitter::reserve_stack(u32 size, u32 align) {
    const u32 at = (stack_size_ + align - 1) / align * align;
    stack_size_ = at + size, stack_align_ = max(stack_align_, align);
    return at;
}

void Emitter::plan_stack() {
    stack_offset_.assign(usize(f_.next_id), 0);
    for (Block* b : order_)
        for (Inst* i : b->insts)
            if (i->op == Op::Alloca)
                stack_offset_[id(i)] = reserve_stack(u32(i->imm), max(slot_align(i), i->imm >= 4 ? 4u : 1u));
}

void Emitter::plan_params() {
    param_stack_offset_.assign(f_.params.size(), -1), param_read_in_place_.assign(f_.params.size(), 0);
    if (!f_.kernel) return;
    const auto& ps = f_.kernel->params;
    Vec<u8> seen(ps.size(), 0);
    const Vec<u8> only_read = read_only_params(f_);
    for (Block* b : order_)
        for (Inst* i : b->insts)
            if (i->op == Op::Arg) seen[usize(i->imm)] = 1;
    for (usize k = 0; k < ps.size(); ++k) {
        if (!ps[k].by_ref || !seen[k]) continue;
        param_read_in_place_[k] = only_read[k];
        if (!only_read[k]) param_stack_offset_[k] = i32(reserve_stack(ps[k].size, max(ps[k].align, 1u)));
    }
}

void Emitter::copy_params_to_stack() {
    if (!f_.kernel) return;
    const auto& ps = f_.kernel->params;
    for (usize k = 0; k < ps.size(); ++k) {
        if (param_stack_offset_[k] < 0) continue;
        u32 step = min(max(ps[k].align, 1u), 8u);
        for (u32 at = 0; at < ps[k].size;) {
            u32 w = step;
            while (w > ps[k].size - at) w >>= 1;
            String v = fresh(w == 8 ? Ty::I64 : Ty::I32), t = ".u" + std::to_string(w * 8) + " ";
            line("ld.param" + t + v + ", [" + param(k) + plus_offset(at) + "]");
            line("st.local" + t + "[__local_depot" + plus_offset(i64(at) + param_stack_offset_[k]) + "], " + v);
            at += w;
        }
    }
}

bool Emitter::in_loop(const Block* b, i32 loop) const {
    for (i32 x = loop_of_[usize(b->id)]; x >= 0; x = loop_parent_[usize(x)])
        if (x == loop) return true;
    return false;
}

Vec<Block*> Emitter::reverse_post_order() const {
    auto ends_round = [&](const Block* b) {
        return b->preds.size() == 1 && b->succs.size() == 1 && b->succs[0]->rpo <= b->rpo && dominates(b->succs[0], b);
    };
    auto brief = [&](const Block* b) {
        if (b->preds.size() != 1 || b->succs.size() != 1 || b->insts.size() > 5) return false;
        return none_of(b->insts, [](const Inst* i) {
            return i->op == Op::Load || i->op == Op::Store || i->op == Op::Call || i->op == Op::MemCopy
                || is_div(i->op) || i->op == Op::FDiv;
        });
    };
    auto turned = [&](const Block* b) {
        if (b->succs.size() != 2) return false;
        const Block *x = b->succs[0], *y = b->succs[1];
        if (ends_round(x) != ends_round(y)) return ends_round(x);
        return !b->loop_depth && brief(x) && !brief(y) && y->succs.size() == 1;
    };
    Vec<Block*> rpo;
    Vec<u8> seen(f_.blocks.size(), 0);
    Vec<Pair<Block*, usize>> stack{{f_.blocks[0], 0}};
    seen[usize(f_.blocks[0]->id)] = 1;
    while (!stack.empty()) {
        auto& [b, k] = stack.back();
        if (k == b->succs.size()) {
            rpo.push_back(b), stack.pop_back();
            continue;
        }
        Block* s = b->succs[turned(b) ? 1 - k : k];
        ++k;
        if (!seen[usize(s->id)]) seen[usize(s->id)] = 1, stack.push_back({s, 0});
    }
    reverse(rpo);
    return rpo;
}

void Emitter::find_loops(const Vec<Block*>& rpo) {
    const usize n = f_.blocks.size();
    loop_of_.assign(n, -1), loop_parent_.clear();
    for (Block* h : rpo) {
        Vec<Block*> latches;
        for (Block* p : h->preds)
            if (p->rpo >= h->rpo && dominates(h, p)) latches.push_back(p);
        if (latches.empty()) continue;
        Vec<u8> mark(n, 0);
        Vec<Block*> body;
        loop_body(h, latches, body, mark);
        const i32 loop = i32(loop_parent_.size());
        loop_parent_.push_back(loop_of_[usize(h->id)]);
        for (Block* b : body) loop_of_[usize(b->id)] = loop;
    }
}

void Emitter::order_blocks() {
    compute_dominators(f_);
    compute_loop_depth(f_);
    number_blocks(f_);
    const Vec<Block*> rpo = reverse_post_order();
    find_loops(rpo);
    Vec<u8> done(f_.blocks.size(), 0);
    std::function<void(i32)> place_loop = [&](i32 loop) {
        for (Block* b : rpo) {
            if (done[usize(b->id)] || (loop >= 0 && !in_loop(b, loop))) continue;
            i32 inner = loop_of_[usize(b->id)];
            if (inner != loop) {
                while (inner >= 0 && loop_parent_[usize(inner)] != loop) inner = loop_parent_[usize(inner)];
                if (inner >= 0) {
                    place_loop(inner);
                    continue;
                }
            }
            done[usize(b->id)] = 1;
            order_.push_back(b);
        }
    };
    place_loop(-1);
}

bool Emitter::keeps_its_rounds(const Block* b) const {
    return any_of(b->preds, [&](const Block* p) {
        const Inst* t = p->terminator();
        if (p->rpo < b->rpo || (t->op != Op::CondBr && t->op != Op::Br) || !dominates(b, p)) return false;
        const bool has_enough_copies = p != b || moves_shared(b);
        return t->imm == keep_loop || (t->imm == unrolled_some && has_enough_copies);
    });
}

void Emitter::emit_block(usize at) {
    const Block* b = order_[at];
    const Block* next = at + 1 < order_.size() ? order_[at + 1] : nullptr;
    pooled_registers_.clear(), byte_pick_registers_.clear();
    if (at) out_ += label(b) + ":\n";
    else {
        copy_params_to_stack();
        if (!parted_.empty()) parting_zero_ = hidden_zero();
    }
    if (keeps_its_rounds(b)) line(".pragma \"nounroll\"");
    for (const Inst* i : b->insts) {
        if (i->op == Op::Phi) {
            if (boolean_[id(i)]) fatal("internal: ptx: boolean phi");
            continue;
        }
        if (is_terminator(i->op)) {
            emit_terminator(b, i, next);
            moved_early_.clear();
            break;
        }
        if (needed_[id(i)] || has_side_effects(i->op)) {
            if (i32 v = vector_index(i); v >= 0) {
                if (vectors_[usize(v)].at == i) vector_access(vectors_[usize(v)]);
            } else if (needed_[id(i)]) {
                auto parameter = [](const Inst* o) { return o->op == Op::Arg && o->ty == Ty::F64; };
                const Inst* m = fused_product(i);
                may_take_pooled_ = !f_.kernel || !(any_of(i->ops, parameter) || (m && any_of(m->ops, parameter)));
                emit(i);
                if (!parted_.empty() && parted_[id(i)]) part_extreme(i);
                may_take_pooled_ = true;
            }
        }
    }
}

}
