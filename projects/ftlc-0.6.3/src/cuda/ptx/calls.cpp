// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static void return_instead_of_throw(Function& f) {
    for (Block* b : f.blocks) {
        const auto thrown = find_if(b->insts, [](const Inst* i) {
            return i->op == Op::Call && i->callee && i->callee->name == "__ftl_alloc_exc";
        });
        if (thrown == b->insts.end()) continue;
        b->truncate(usize(thrown - b->insts.begin()));
        IRBuilder ib(f, b);
        if (f.ret_ty == Ty::None) ib.make(Op::Ret, Ty::None);
        else ib.make(Op::Ret, Ty::None, {ib.constant(f.ret_ty, 0)});
        for (Block* s : b->succs) remove_pred(s, b);
        b->succs.clear();
    }
    remove_unreachable(f);
}

static void one_return(Function& f) {
    Vec<Block*> ends;
    for (Block* b : f.blocks)
        if (const Inst* t = b->terminator(); t && t->op == Op::Ret) ends.push_back(b);
    if (f.kernel || ends.size() < 2) return;
    Block* end = f.new_block();
    IRBuilder ib(f, end);
    Vec<Inst*> values;
    for (Block* b : ends) {
        const Inst* t = b->take_last();
        if (!t->ops.empty()) values.push_back(t->ops[0]);
        IRBuilder(f, b).branch(nullptr, end);
    }
    if (values.empty()) ib.make(Op::Ret, Ty::None);
    else {
        Inst* v = ib.make(Op::Phi, values[0]->ty);
        set_operands(v, values.begin(), values.end());
        ib.make(Op::Ret, Ty::None, {v});
    }
    f.cfg_changed();
}

static bool fold_power(Function& f, Inst* i, Function* const* of_constant) {
    const bool wide = i->ty == Ty::F64;
    Inst *x = i->ops[0], *y = i->ops[1];
    auto number = [&](f64 v) {
        Inst* c = IRBuilder(f).before(i).make(Op::FConst, i->ty);
        c->fimm = v;
        return c;
    };
    auto becomes = [&](Op op, std::initializer_list<Inst*> ops) {
        i->callee = nullptr, set_form(i, op, ops);
        return true;
    };
    if (x->op == Op::FConst && x->fimm > 0 && std::isfinite(x->fimm)) {
        if (x->fimm == 1) return becomes(Op::Copy, {number(1)});
        if (Function* exp2 = of_constant[wide]; x->fimm == 2 && exp2) {
            set_operands(i, {y}), i->callee = exp2;
            return true;
        }
        Function* power = of_constant[2 + wide];
        if (!power) return false;
        using Long = long double;
        const Long log = wide ? std::log(Long(x->fimm)) : std::log2(Long(x->fimm));
        const f64 high = wide ? f64(log) : f64(f32(log)), low = f64(log - Long(high));
        set_operands(i, {y, number(high), number(wide ? low : f64(f32(low)))}), i->callee = power;
        return true;
    }
    if (y->op != Op::FConst) return false;
    const f64 e = y->fimm;
    if (e == 0) return becomes(Op::Copy, {number(1)});
    if (e == 1) return becomes(Op::Copy, {x});
    if (e == 2) return becomes(Op::FMul, {x, x});
    if (e == -1) return becomes(Op::FDiv, {number(1), x});
    if (e != 3 && e != 4) return false;
    Inst* square = IRBuilder(f).before(i).make(Op::FMul, i->ty, {x, x});
    return becomes(Op::FMul, {square, e == 3 ? x : square});
}

static bool fold_math_calls(Function& f, Function* const* of_constant) {
#define FTL_OF_ONE(NAME) {#NAME, [](f64 x) { return std::NAME(x); }}
#define FTL_OF_TWO(NAME) {#NAME, [](f64 x, f64 y) { return std::NAME(x, y); }}
    static const UnorderedMap<StringView, f64 (*)(f64)> of_one = {
        FTL_OF_ONE(exp), FTL_OF_ONE(exp2), FTL_OF_ONE(expm1), FTL_OF_ONE(log), FTL_OF_ONE(log2), FTL_OF_ONE(log10),
        FTL_OF_ONE(log1p), FTL_OF_ONE(sin), FTL_OF_ONE(cos), FTL_OF_ONE(tan), FTL_OF_ONE(asin), FTL_OF_ONE(acos),
        FTL_OF_ONE(atan), FTL_OF_ONE(sinh), FTL_OF_ONE(cosh), FTL_OF_ONE(tanh), FTL_OF_ONE(cbrt), FTL_OF_ONE(sqrt),
        FTL_OF_ONE(fabs), FTL_OF_ONE(floor), FTL_OF_ONE(ceil)};
    static const UnorderedMap<StringView, f64 (*)(f64, f64)> of_two = {
        FTL_OF_TWO(pow), FTL_OF_TWO(atan2), FTL_OF_TWO(fmod), FTL_OF_TWO(hypot)};
#undef FTL_OF_TWO
#undef FTL_OF_ONE
    bool any = false;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Call || !i->callee || i->ops.empty() || i->ops.size() > 2
            || (i->ty != Ty::F32 && i->ty != Ty::F64))
            continue;
        StringView name = i->callee->name;
        constexpr StringView of_device = "__ftl_dev_", of_library = "std::";
        if (name.starts_with(of_device)) name.remove_prefix(of_device.size());
        else if (!i->callee->is_runtime || i->callee->user_body) continue;
        if (name.starts_with(of_library)) name.remove_prefix(of_library.size());
        const bool constant = std::ranges::all_of(i->ops, [&](const Inst* o) {
            return o->op == Op::FConst && o->ty == i->ty;
        });
        if (!constant) {
            if (i->ops.size() == 2 && name == (i->ty == Ty::F32 ? "powf" : "pow")) any |= fold_power(f, i, of_constant);
            continue;
        }
        if (i->ty == Ty::F32) {
            if (!name.ends_with('f')) continue;
            name.remove_suffix(1);
        }
        f64 r;
        if (auto a = of_one.find(name); a != of_one.end() && i->ops.size() == 1) r = a->second(i->ops[0]->fimm);
        else if (auto b = of_two.find(name); b != of_two.end() && i->ops.size() == 2)
            r = b->second(i->ops[0]->fimm, i->ops[1]->fimm);
        else continue;
        if (i->ty == Ty::F32) r = f32(r);
        if (!std::isfinite(r)) continue;
        i->callee = nullptr;
        become_fconst(i, r);
        any = true;
    }
    return any;
}

static bool recursive(const Vec<Function*>& funcs, UnorderedSet<const Function*>& out) {
    UnorderedMap<const Function*, u32> low, number;
    Vec<const Function*> stack;
    UnorderedSet<const Function*> on_stack;
    u32 n = 0;
    std::function<void(const Function*)> visit = [&](const Function* f) {
        low[f] = number[f] = ++n;
        stack.push_back(f), on_stack.insert(f);
        bool calls_itself = false;
        for (const Inst* i : insts_of(*f)) {
            if (i->op != Op::Call || !i->callee || i->callee->blocks.empty()) continue;
            const Function* g = i->callee;
            calls_itself |= g == f;
            if (!number.contains(g)) visit(g), low[f] = min(low[f], low[g]);
            else if (on_stack.contains(g)) low[f] = min(low[f], number[g]);
        }
        if (low[f] != number[f]) return;
        const bool ring = stack.back() != f || calls_itself;
        for (const Function* g = nullptr; g != f;) {
            g = take_back(stack);
            on_stack.erase(g);
            if (ring) out.insert(g);
        }
    };
    for (const Function* f : funcs)
        if (!f->blocks.empty() && !number.contains(f)) visit(f);
    return !out.empty();
}

static void keep_called(Module& m) {
    UnorderedSet<const Function*> live;
    Vec<Function*> work;
    for (Function* f : m.funcs)
        if ((f->kernel || m.device_links.contains(f)) && live.insert(f).second) work.push_back(f);
    while (!work.empty()) {
        Function* f = take_back(work);
        for (Inst* i : insts_of(*f))
            if (i->op == Op::Call && i->callee && !i->callee->blocks.empty() && live.insert(i->callee).second)
                work.push_back(i->callee);
    }
    erase_if(m.funcs, [&](Function* f) { return !live.contains(f); });
}

static Function* copy_of(const Function& f) {
    Function* g = arena().make<Function>(f);
    g->blocks.clear(), g->calls.clear(), g->dom_kids.clear(), g->lowered_callees.clear(), g->cross_users.clear();
    for (usize k = 0; k < f.blocks.size(); ++k) g->new_block();
    Vec<Inst*> made(usize(f.next_id));
    for (const Inst* i : insts_of(f)) {
        Inst* c = made[usize(i->id)] = clone_inst(*g, i);
        c->id = i->id;
    }
    g->next_id = f.next_id;
    for (usize k = 0; k < f.blocks.size(); ++k) {
        const Block* from = f.blocks[k];
        Block* to = g->blocks[k];
        to->count = from->count;
        to->cold = from->cold;
        to->hint_cold = from->hint_cold;
        to->likely_case = from->likely_case;
        for (const Block* p : from->preds) to->preds.push_back(g->blocks[usize(p->id)]);
        for (const Block* s : from->succs) to->succs.push_back(g->blocks[usize(s->id)]);
        for (const Inst* i : from->insts) {
            Inst* c = made[usize(i->id)];
            for (const Inst* o : i->ops) c->ops.push_back(made[usize(o->id)]);
            to->append(c);
        }
    }
    return g;
}

void use_own_variables(Module& m) {
    std::map<Pair<u64, u32>, i32> variable;
    std::set<u32> files;
    for (usize g = 0; g < m.globals.size(); ++g)
        if (const Cuda::FileOf& of = m.globals[g].of; of.variable) variable[{of.variable, of.file}] = i32(g);
    for (const Function* f : m.funcs)
        if (f->kernel && f->kernel->file && !variable.empty()) files.insert(f->kernel->file);
    const Vec<Function*> all = m.funcs;
    for (const u32 file : files) {
        auto own = [&](const Inst* i) {
            const Cuda::FileOf of = i->op == Op::GlobalAddr ? m.globals[usize(i->imm)].of : Cuda::FileOf{};
            const auto it = of.variable && of.file != file ? variable.find({of.variable, file}) : variable.end();
            return it == variable.end() ? i32(-1) : it->second;
        };
        UnorderedMap<const Function*, Vec<Function*>> callers;
        UnorderedSet<const Function*> changes;
        Vec<const Function*> work;
        for (Function* f : all)
            for (const Inst* i : insts_of(*f)) {
                if (i->op == Op::Call && i->callee) callers[i->callee].push_back(f);
                if (own(i) >= 0 && changes.insert(f).second) work.push_back(f);
            }
        while (!work.empty()) {
            const Function* f = take_back(work);
            if (f->kernel || f->of_program) continue;
            for (const Function* c : callers[f])
                if (changes.insert(c).second) work.push_back(c);
        }
        UnorderedMap<const Function*, Function*> copies;
        Vec<Function*> edit;
        for (Function* f : all)
            if (f->kernel && f->kernel->file == file && changes.contains(f)) edit.push_back(f);
        while (!edit.empty())
            for (Inst* i : insts_of(*take_back(edit))) {
                if (const i32 g = own(i); g >= 0) i->imm = g;
                if (i->op != Op::Call || !i->callee || i->callee->kernel || !changes.contains(i->callee)
                    || i->callee->of_program)
                    continue;
                Function*& c = copies[i->callee];
                if (!c) c = copy_of(*i->callee), m.funcs.push_back(c), edit.push_back(c);
                i->callee = c;
            }
    }
}

static void share_rules(Module& m) {
    UnorderedMap<const Function*, Function*> original;
    std::map<Pair<Function*, u32>, Function*> made;
    Vec<Function*> work, all;
    auto with_rules = [&](Function* f, Cuda::FloatRules rules) {
        auto [at, fresh] = made.try_emplace({f, rules.number()}, f);
        if (!fresh) return at->second;
        if (original.contains(f)) at->second = copy_of(*f);
        at->second->rules = rules, original[at->second] = f;
        all.push_back(at->second), work.push_back(at->second);
        return at->second;
    };
    for (Function* f : m.funcs)
        if (f->kernel || m.device_links.contains(f)) with_rules(f, f->rules);
    UnorderedMap<const Function*, Cuda::FloatRules> own;
    for (const Function* f : m.funcs) own[f] = f->rules;
    while (!work.empty()) {
        Function* f = take_back(work);
        for (Inst* i : insts_of(*f)) {
            if (i->op != Op::Call || !i->callee || i->callee->blocks.empty()) continue;
            const auto copied = original.find(i->callee);
            Function* g = copied != original.end() ? copied->second : i->callee;
            i->callee = with_rules(g, g->rules_of_files >> f->rules.number() & 1 ? f->rules : own.at(g));
        }
    }
    m.funcs = std::move(all);
}

static UnorderedSet<const Function*> functions_with_floats(const Module& m) {
    UnorderedMap<const Function*, Vec<const Function*>> callers;
    UnorderedSet<const Function*> found;
    Vec<const Function*> work;
    auto add = [&](const Function* f) {
        if (found.insert(f).second) work.push_back(f);
    };
    auto real = [](const Inst* i) { return is_float(i->ty); };
    auto moves = [](Op op) {
        return op == Op::Load || op == Op::Store || op == Op::FConst || op == Op::Arg || op == Op::Ret || op == Op::Phi
            || op == Op::Copy;
    };
    for (const Function* f : m.funcs)
        for (const Inst* i : insts_of(*f)) {
            if (i->op == Op::Call) {
                const StringView text = i->callee && i->callee->ptx ? StringView(i->callee->ptx) : StringView();
                if (i->callee && text.empty()) callers[i->callee].push_back(f);
                if (text.contains("%{z}") || text.contains("f16")) add(f);
            } else if (!moves(i->op) && (real(i) || any_of(i->ops, real))) add(f);
        }
    while (!work.empty())
        for (const Function* f : callers[take_back(work)]) add(f);
    return found;
}

static void keep_rules_apart(Module& m) {
    const UnorderedSet<const Function*> with_floats = functions_with_floats(m);
    UnorderedMap<const Function*, Function*> apart;
    for (usize k = 0; k < m.funcs.size(); ++k)
        for (Inst* i : insts_of(*m.funcs[k])) {
            const Function* g = i->op == Op::Call ? i->callee : nullptr;
            if (!g || g->blocks.empty() || g->rules == m.funcs[k]->rules || !with_floats.contains(g)
                || ((g->attrs & FnAttr::NoInline) && !g->always_inline))
                continue;
            Function*& c = apart[g];
            if (!c) c = copy_of(*g), c->attrs |= FnAttr::NoInline, c->always_inline = false, m.funcs.push_back(c);
            i->callee = c;
        }
}

class RestrictByCalls {
   public:
    explicit RestrictByCalls(Module& m) : m_(m) {}
    void run() {
        for (int round = 0; round < 4; ++round) {
            bool any = false;
            for (Function* f : m_.funcs)
                if (const Inst* call = only_call(*f)) any |= hand_up(*f, *call);
            if (!any) break;
        }
    }

   private:
    Module& m_;

    static bool own_variable(const Inst* a) {
        for (int d = 0; d < 6 && (a->op == Op::Add || a->op == Op::Copy); ++d) a = a->ops[0];
        return a->op == Op::Alloca;
    }
    static const Inst* parameter_of(const Inst* a) {
        auto is_index = [](const Inst* x) {
            return x->is_const() || x->op == Op::SExt || x->op == Op::ZExt || x->op == Op::Shl || x->op == Op::Mul;
        };
        for (int d = 0; d < 12; ++d) {
            if (a->op == Op::Arg) return a;
            if (a->op == Op::Copy) {
                a = a->ops[0];
                continue;
            }
            if (a->op != Op::Add || is_index(a->ops[0]) == is_index(a->ops[1])) return nullptr;
            a = a->ops[is_index(a->ops[0])];
        }
        return nullptr;
    }
    static bool in_a_loop(const Block* b) {
        Vec<const Block*> work{b};
        for (usize k = 0; k < work.size(); ++k)
            for (const Block* s : work[k]->succs) {
                if (s == b) return true;
                if (!std::ranges::contains(work, s)) work.push_back(s);
            }
        return false;
    }
    static const Inst* only_call(const Function& f) {
        if (f.blocks.empty()) return nullptr;
        const Inst* call = nullptr;
        for (const Inst* i : insts_of(f)) {
            bool fine = true;
            if (i->op == Op::Call && i->callee && i->callee->ptx) fine = !writes(i);
            else if (i->op == Op::Call) fine = i->callee && i->callee != &f && !std::exchange(call, i);
            else if (i->op == Op::Load || i->op == Op::Store) fine = own_variable(i->ops[0]);
            else if (i->op == Op::MemCopy) fine = own_variable(i->ops[0]) && own_variable(i->ops[1]);
            else fine = is_terminator(i->op) || !has_side_effects(i->op);
            if (!fine) return nullptr;
        }
        return call && !call->callee->restrict_params.empty() && !in_a_loop(call->block) ? call : nullptr;
    }
    static bool hand_up(Function& f, const Inst& call) {
        const auto& given = call.callee->restrict_params;
        bool any = false;
        for (usize k = 0; k < call.ops.size() && k < given.size(); ++k) {
            const Inst* p = given[k] && call.ops[k]->ty == Ty::I64 ? parameter_of(call.ops[k]) : nullptr;
            if (!p || p->imm < 0 || usize(p->imm) >= f.params.size()) continue;
            const usize n = usize(p->imm);
            usize times = 0;
            for (const Inst* o : call.ops)
                if (const Inst* q = o->ty == Ty::I64 ? parameter_of(o) : nullptr) times += q->imm == p->imm;
            if (times != 1) continue;
            if (f.kernel && (n >= f.kernel->params.size() || f.kernel->params[n].by_ref)) continue;
            if (f.restrict_params.size() < f.params.size()) f.restrict_params.resize(f.params.size(), 0);
            if (f.restrict_params[n]) continue;
            f.restrict_params[n] = given[k], any = true;
            if (f.kernel) const_cast<KernelInfo*>(f.kernel)->params[n].by_call = true;
        }
        return any;
    }
};

static void inline_device_calls(Module& m) {
    if (!Cuda::file_rules.empty()) keep_rules_apart(m);
    for (Function* f : m.funcs) list_calls(*f);
    inline_calls(m);
    for (Function* f : m.funcs) list_calls(*f);
    UnorderedSet<const Function*> rec;
    recursive(m.funcs, rec);
    for (Function* f : m.funcs)
        if (rec.contains(f)) f->attrs |= FnAttr::NoInline;
}

static const Inst* call_for(const Function& d, i64 id) {
    auto is_id = [&](const Inst* i) {
        if (i->op == Op::Trunc) i = i->ops[0];
        return i->op == Op::Arg && i->imm == d.dispatch_arg;
    };
    const Block* b = d.blocks[0];
    for (usize steps = 0; steps < d.blocks.size(); ++steps) {
        const Inst* t = b->terminator();
        const Inst* c = t && t->op == Op::CondBr ? t->ops[0] : nullptr;
        if (t && t->op == Op::Switch && is_id(t->ops[0])) b = b->succs[switch_succ(d, t, id)];
        else if (c && is_int_compare(c->op) && is_id(c->ops[0]) && c->ops[1]->is_const())
            b = b->succs[eval_compare(c->op, id, c->ops[1]->imm, c->ops[0]->ty == Ty::I64) ? 0 : 1];
        else break;
    }
    const Inst* t = b->terminator();
    const Inst* call = nullptr;
    for (const Inst* i : b->insts) {
        if (i == t || i->op == Op::Arg || i->is_const()) continue;
        if (i->op != Op::Call || call) return nullptr;
        call = i;
    }
    if (!call || !t || t->op != Op::Ret || (!t->ops.empty() && t->ops[0] != call)) return nullptr;
    return std::ranges::all_of(call->ops, [](const Inst* o) { return o->op == Op::Arg; }) ? call : nullptr;
}

static bool call_known_pointers(Module& m, bool& left) {
    bool changed = false;
    left = false;
    for (Function* f : m.funcs)
        for (Inst* i : insts_of(*f)) {
            const Function* d = i->op == Op::Call ? i->callee : nullptr;
            if (!d || d->dispatch_arg < 0 || d->blocks.empty()) continue;
            const Inst* id = i->ops[usize(d->dispatch_arg)];
            const Inst* call = id->is_const() ? call_for(*d, id->imm) : nullptr;
            left |= !call;
            if (!call) continue;
            Vec<Inst*> args;
            for (const Inst* o : call->ops) args.push_back(i->ops[usize(o->imm)]);
            i->callee = call->callee;
            set_operands(i, args.begin(), args.end());
            changed = true;
        }
    return changed;
}

static constexpr u64 inlined_size = 6000;

static Function* with_constants(const Module& m, Function* g, const Vec<Pair<usize, i64>>& known, String name) {
    Function* made = arena().make<Function>();
    made->name = std::move(name);
    made->params = g->params;
    made->ret_ty = g->ret_ty;
    made->ret_bool = g->ret_bool;
    made->attrs = g->attrs;
    made->always_inline = true;
    made->rules = g->rules;
    IRBuilder ib(*made, made->new_block());
    Inst* call = made->new_inst(Op::Call, g->ret_ty);
    call->callee = g;
    for (usize a = 0; a < g->params.size(); ++a) {
        const auto fixed = find(known, a, &Pair<usize, i64>::first);
        Inst* v = made->new_inst(fixed != known.end() ? Op::Const : Op::Arg, g->params[a]);
        v->imm = fixed != known.end() ? fixed->second : i64(a);
        call->ops.push_back(ib.put(v));
    }
    ib.put(call);
    if (g->ret_ty == Ty::None) ib.make(Op::Ret, Ty::None);
    else ib.make(Op::Ret, Ty::None, {call});
    inline_call_sites(*made, {call});
    cleanup_function(m, *made);
    return made;
}

static bool settle_constant_calls(Module& m) {
    std::map<Pair<Function*, Vec<Pair<usize, i64>>>, Function*> made;
    bool any = false;
    for (usize k = 0; k < m.funcs.size(); ++k)
        for (Inst* c : insts_of(*m.funcs[k])) {
            Function* g = c->op == Op::Call ? c->callee : nullptr;
            if (!g || !g->always_inline || g->blocks.empty() || c->ops.size() != g->params.size()
                || function_size(*g) <= inlined_size)
                continue;
            Vec<Pair<usize, i64>> known;
            for (usize a = 0; a < c->ops.size(); ++a)
                if (c->ops[a]->op == Op::Const) known.push_back({a, c->ops[a]->imm});
            if (known.empty()) continue;
            auto [at, fresh] = made.try_emplace({g, known}, g);
            if (fresh) {
                Function* shorter = with_constants(m, g, known, g->name + ".of" + std::to_string(made.size()));
                if (function_size(*shorter) <= inlined_size) at->second = shorter, m.funcs.push_back(shorter);
            }
            any |= at->second != g;
            c->callee = at->second;
        }
    return any;
}

static void join_sine_and_cosine(Function& f, Inst* first, Inst* second, Function* both, StringView cosine) {
    const Ty t = first->ty;
    Inst* slots[2];
    for (Inst*& s : slots) {
        s = IRBuilder(f).at_index(f.blocks[0], 0).make(Op::Alloca, ptr_ty);
        set_imm(s, ty_size(t)), s->set_align(ty_size(t));
    }
    IRBuilder(f).before(first).make(Op::Call, Ty::None, {first->ops[0], slots[0], slots[1]})->callee = both;
    for (Inst* i : {first, second}) {
        Inst* v = IRBuilder(f).before(first).load(t, t, slots[i->callee->name == cosine]);
        i->callee = nullptr, set_form(i, Op::Copy, {v});
    }
}

static void join_sines(Module& m, Function& f) {
    static constexpr const char* names[2][3] = {
        {"__ftl_dev_sinf", "__ftl_dev_cosf", "__ftl_dev_sincosf"},
        {"__ftl_dev_sin", "__ftl_dev_cos", "__ftl_dev_sincos"}};
    auto computes_one = [](const Inst* i) {
        return i->op == Op::Call && i->callee && any_of(names, [&](const auto& n) {
            return i->callee->name == n[0] || i->callee->name == n[1];
        });
    };
    bool any = false;
    for (Block* b : f.blocks) {
        Vec<Inst*> calls;
        for (Inst* i : b->insts)
            if (computes_one(i)) calls.push_back(i);
        for (usize k = 0; k < calls.size(); ++k)
            for (usize j = k + 1; j < calls.size(); ++j) {
                Inst *first = calls[k], *second = calls[j];
                if (first->op != Op::Call || second->op != Op::Call || first->ops[0] != second->ops[0]
                    || first->callee == second->callee)
                    continue;
                const auto& n = names[first->ty == Ty::F64];
                const auto both = find_if(m.funcs, [&](const Function* g) { return g->name == n[2]; });
                if (both == m.funcs.end()) continue;
                join_sine_and_cosine(f, first, second, *both, n[1]);
                any = true;
            }
    }
    if (any) drop_copies(f);
}

static void move_math_calls(Module& m, bool pointers) {
    auto math = [&](const Function* f) {
        return f->name.starts_with("__ftl_dev_") && is_float(f->ret_ty) && !f->params.empty() && f->always_inline
            && std::ranges::all_of(f->params, is_float);
    };
    auto branches = [](this auto&& self, const Function* f) -> bool {
        return f->blocks.size() > 1 || any_inst(*f, [&](const Inst* i) {
            return i->op == Op::Call && i->callee && i->callee->always_inline && self(i->callee);
        });
    };
    Vec<Function*> kept;
    UnorderedMap<const Function*, u32> calls;
    bool wanted = pointers;
    for (Function* f : m.funcs)
        if (!math(f))
            for (Inst* i : insts_of(*f)) {
                if (i->op != Op::Call || !i->callee || !math(i->callee) || !branches(i->callee)) continue;
                wanted |= ++calls[i->callee] > 1 || calls.size() > 1 || !f->kernel || f->blocks.size() > 2;
            }
    if (!wanted) return;
    for (Function* f : m.funcs)
        if (calls.contains(f)) kept.push_back(f);
    Vec<u16> attrs;
    for (Function* f : kept)
        attrs.push_back(f->attrs), f->always_inline = false, f->attrs |= FnAttr::NoInline | FnAttr::Const;
    inline_device_calls(m);
    for (Function* f : kept) f->writes_other = false, f->written_params = 0;
    for (Function* f : m.funcs) {
        if (f->blocks.empty() || !any_inst(*f, [&](const Inst* i) {
            return i->op == Op::Call && i->callee && (calls.contains(i->callee) || i->callee->dispatch_arg >= 0);
        }))
            continue;
        cleanup_function(m, *f);
        if (has_slots(*f)
            && sroa(*f,
                {.vectors = false, .small = true, .fields = true, .promote = true, .largest = device_split_max}))
            clean(*f);
        local_value_numbering(m, *f);
        number_blocks(*f);
        if (has_cycle(*f, true)) hoist_loop_invariants(m, *f);
        join_sines(m, *f);
        cleanup_function(m, *f);
    }
    for (usize k = 0; k < kept.size(); ++k) kept[k]->attrs = attrs[k], kept[k]->always_inline = true;
}

static constexpr usize code_cache = 16000;
static void share_math_functions(Module& m, const UnorderedSet<const Function*>& rec) {
    auto total = [&](auto& self, const Function* f, UnorderedMap<const Function*, usize>& known, auto&& of) -> usize {
        if (rec.contains(f)) return 0;
        if (auto at = known.find(f); at != known.end()) return at->second;
        usize n = 0;
        for (const Inst* i : insts_of(*f))
            n += of(i) + (i->op == Op::Call && i->callee ? self(self, i->callee, known, of) : 0);
        return known[f] = n;
    };
    UnorderedMap<const Function*, usize> length;
    bool longer = false;
    for (const Function* f : m.funcs)
        if (f->kernel)
            longer |= total(total, f, length, [](const Inst* i) -> usize {
                return !i->is_const() && i->op != Op::FConst && i->op != Op::Arg;
            }) > code_cache;
    if (!longer) return;
    for (Function* g : m.funcs) {
        if (!g->name.starts_with("__ftl_dev_") || g->blocks.empty()) continue;
        UnorderedMap<const Function*, usize> calls;
        bool share = false;
        for (const Function* f : m.funcs) {
            if (!f->kernel) continue;
            const usize n = total(total, f, calls, [&](const Inst* i) -> usize {
                return i->op == Op::Call && i->callee == g;
            });
            if (!n) continue;
            share = n >= 16 && length[f] > code_cache && n * length[g] > code_cache / 5;
            if (!share) break;
        }
        if (share) g->attrs |= FnAttr::NoInline;
    }
}

static Inst* low_half_of(Function& f, Inst* argument) {
    Block* entry = f.blocks[0];
    const auto at = find(entry->insts, argument);
    const usize behind = at == entry->insts.end() ? 0 : usize(at - entry->insts.begin()) + 1;
    return IRBuilder(f).at_index(entry, behind).make(Op::Trunc, Ty::I32, {argument});
}

static void compare_low_halves(Function& f) {
    if (f.dispatch_arg < 0 || f.blocks.empty()) return;
    auto compares = [](const Inst* i) {
        if (!is_int_compare(i->op) || !i->ops[1]->is_const()) return false;
        const u64 c = u64(i->ops[1]->imm);
        if (i->op == Op::Eq || i->op == Op::Ne) return c <= INT32_MAX;
        const bool without_sign = i->op == Op::Ult || i->op == Op::Ule || i->op == Op::Ugt || i->op == Op::Uge;
        return without_sign && c < INT32_MAX;
    };
    Inst* low = nullptr;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            const bool compare = compares(i);
            if (!compare && i->op != Op::Switch) continue;
            Inst* pointer = i->ops[0];
            if (pointer->op != Op::Arg || pointer->imm != f.dispatch_arg || pointer->ty != Ty::I64) continue;
            if (!low) low = low_half_of(f, pointer);
            if (compare) {
                Inst* c = IRBuilder(f).before(i).constant(Ty::I32, i->ops[1]->imm);
                set_operands(i, {low, c});
            } else {
                set_operand(i, 0, low);
                const SwitchTable& sw = f.switches[usize(i->imm)];
                for (usize c = sw.begin; c < sw.end; ++c) {
                    SwitchCase& s = f.switch_cases[c];
                    if (c == sw.begin) s.lo = 0;
                    s.hi = c + 1 < sw.end ? f.switch_cases[c + 1].lo - 1 : 0xFFFFFFFFu;
                }
            }
            k = b->index_of(i);
        }
}

static bool counts_together(Function& f) {
    compute_rpo(f);
    UnorderedSet<const Inst*> own;
    const auto differs = [&](const Inst* i) {
        return i->op == Op::Load || (i->op == Op::Arg && !f.kernel)
            || (i->op == Op::Call && i->callee && !i->callee->ptx)
            || any_of(i->ops, [&](const Inst* o) { return own.contains(o); });
    };
    for (bool more = true; exchange(more, false);)
        for (const Inst* i : insts_of(f))
            if (!own.contains(i) && differs(i)) own.insert(i), more = true;
    return any_of(f.blocks, [&](const Block* b) {
        return any_of(b->preds, [&](const Block* p) { return p->rpo >= b->rpo; })
            && any_of(b->insts, [&](const Inst* i) { return i->op == Op::Phi && !own.contains(i); });
    });
}

static void wait_behind(Function& f, Inst* call) {
    static Function* const own = device_function("%lanemask_eq", "ptx:mov.u32 %0, %lanemask_eq;", Ty::I32, {});
    static Function* const active = device_function("__activemask",
        "ptx:{ .reg .pred p; .reg .b32 a; activemask.b32 a; setp.eq.b32 p, %1, 0; selp.b32 %0, 0, a, p; }", Ty::I32,
        {Ty::I32});
    static Function* const wait = device_function("__syncwarp", "ptx:bar.warp.sync %1;", Ty::None, {Ty::I32});
    Block* b = call->block;
    IRBuilder before = IRBuilder(f).before(call);
    Inst* self = before.make(Op::Call, Ty::I32);
    self->callee = own;
    Inst* together = before.make(Op::Call, Ty::I32, {self});
    together->callee = active;
    Inst* yes = before.cmp(Op::Ne, self, before.entry_const(Ty::I32, 0));
    Block *sync = f.new_block(), *rest = f.new_block();
    const usize behind = b->index_of(call) + 1;
    for (usize k = behind; k < b->insts.size(); ++k) rest->append(b->insts[k]);
    b->insts.erase(b->insts.begin() + isize(behind), b->insts.end());
    for (Block* t : b->succs) rest->succs.push_back(t), t->preds.replace(b, rest);
    b->succs.clear();
    IRBuilder(f, b).branch(yes, sync, rest);
    IRBuilder ib(f, sync);
    ib.make(Op::Call, Ty::None, {together})->callee = wait;
    ib.branch(nullptr, rest);
}

static void meet_behind_recursion(Module& m) {
    UnorderedSet<const Function*> itself;
    if (!recursive(m.funcs, itself)) return;
    const auto stays = [](const Inst* i) { return i->op == Op::Call && i->callee && !i->callee->ptx; };
    const auto of_warp = [](const Inst* i) {
        if (i->op != Op::Call || !i->callee || !i->callee->ptx) return false;
        const StringView t = i->callee->ptx;
        return any_of(std::array{"shfl", "vote", "match", "bar.", "activemask", "redux"}, [&](const char* w) {
            return t.contains(w);
        });
    };
    const auto spread_to_callers = [&](UnorderedSet<const Function*>& to) {
        const auto calls = [&](const Inst* i) { return stays(i) && to.contains(i->callee); };
        for (bool more = true; exchange(more, false);)
            for (const Function* f : m.funcs)
                if (!to.contains(f) && any_inst(*f, calls)) to.insert(f), more = true;
    };
    UnorderedSet<const Function*> divides = itself;
    UnorderedSet<const Function*> sensitive;
    for (Function* f : m.funcs)
        if (counts_together(*f) || any_inst(*f, of_warp)) sensitive.insert(f);
    spread_to_callers(divides), spread_to_callers(sensitive);
    for (Function* f : m.funcs) {
        if (itself.contains(f) && !sensitive.contains(f)) continue;
        bool any = false;
        for (usize k = 0; k < f->blocks.size(); ++k) {
            Block* b = f->blocks[k];
            const auto call = find_if(b->insts, [&](const Inst* i) { return stays(i) && divides.contains(i->callee); });
            if (call == b->insts.end()) continue;
            wait_behind(*f, *call);
            any = true;
        }
        if (any) f->cfg_changed(), compact_ids(*f), compute_rpo(*f);
    }
}

static void meet_behind_calls(Module& m) {
    UnorderedSet<const Function*> itself;
    recursive(m.funcs, itself);
    for (Function* f : m.funcs)
        for (Block* b : f->blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                const Inst* i = b->insts[k];
                if (i->op != Op::Call || !i->callee || i->callee->ptx
                    || (itself.contains(f) && itself.contains(i->callee)))
                    continue;
                IRBuilder ib = IRBuilder(*f).before(b->insts[k + 1]);
                wait_for_itself(ib);
            }
}

}
