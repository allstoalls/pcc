// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

constexpr i64 co_state_offset = 24;
constexpr i64 co_frame_align = 16;
constexpr usize max_recipe = 64;

bool rematerializable(const Inst* v) {
    return v->ops.empty() && (v->op == Op::Const || v->op == Op::FConst || v->op == Op::GlobalAddr || v->op == Op::StrAddr);
}

class CoroSplit {
   public:
    CoroSplit(Function& f, const Function* marker, i64 base, bool promote)
        : f_(f), marker_(marker), frame_end_(base), promote_(promote) {}
    i64 run();

   private:
    Function& f_;
    const Function* marker_;
    i64 frame_end_;
    bool promote_;
    Inst* hp_ = nullptr;
    Block* dispatch_ = nullptr;
    Vec<Block*> before_, after_;
    Vec<i32> resumes_after_;
    Vec<u8> is_after_;
    struct Use {
        Inst* user;
        u32 op;
    };

    i64 slot(i64 size, i64 align) {
        align = std::clamp<i64>(align, 1, co_frame_align);
        frame_end_ = (frame_end_ + align - 1) / align * align;
        i64 at = frame_end_;
        frame_end_ += size;
        return at;
    }
    IRBuilder at_use(Inst* user, usize j) {
        if (user->op == Op::Phi) return IRBuilder(f_).before_terminator(user->block->preds[j]);
        return IRBuilder(f_).before(user);
    }
    void make_dispatch_block();
    void cut_at_suspend_points();
    void order_resume_points();
    void drop_unreachable_points();
    void finish_dispatch();
    void index_resume_points();
    void place_locals();
    Vec<u8> cyclic_blocks() const;
    void spill_values();
    IRBuilder after_def(Inst* v) {
        Block* b = v->block;
        return IRBuilder(f_).at_index(b, v->op == Op::Phi ? b->count_leading(Op::Phi) : b->index_of(v) + 1);
    }
};

void CoroSplit::make_dispatch_block() {
    Block* entry = f_.blocks[0];
    dispatch_ = f_.new_block();
    f_.blocks.pop_back();
    f_.blocks.insert(f_.blocks.begin(), dispatch_);
    for (usize k = 0; k < f_.blocks.size(); ++k) f_.blocks[k]->id = i32(k);
    Vec<Inst*> moved;
    for (Block* b : f_.blocks)
        b->erase_if([&](Inst* i) {
            bool m = b == entry ? i->op == Op::Arg || i->op == Op::Alloca || rematerializable(i)
                                : i->op == Op::GlobalAddr;
            if (m) moved.push_back(i);
            return m;
        });
    dispatch_->insert_range(0, moved.begin(), moved.end());
    for (Inst* i : moved)
        if (i->op == Op::Arg && i->imm == 0) hp_ = i;
    if (!hp_) {
        hp_ = f_.new_inst(Op::Arg, ptr_ty);
        dispatch_->append(hp_);
    }
    Inst* br = f_.new_inst(Op::Br, Ty::None);
    dispatch_->append(br);
    dispatch_->succs = {entry};
    entry->preds.push_back(dispatch_);
}

void CoroSplit::cut_at_suspend_points() {
    for (usize bi = 0; bi < f_.blocks.size(); ++bi) {
        Block* b = f_.blocks[bi];
        usize k = 0;
        while (k < b->insts.size() && !(b->insts[k]->op == Op::Call && b->insts[k]->callee == marker_)) ++k;
        if (k == b->insts.size()) continue;
        Block* c = f_.new_block();
        Vec<Inst*> rest(b->insts.begin() + k + 1, b->insts.end());
        b->truncate(k);
        c->insert_range(0, rest.begin(), rest.end());
        c->succs = b->succs;
        for (Block* s : b->succs) s->preds.replace(b, c);
        b->succs.clear();
        IRBuilder(f_, b).branch(nullptr, c);
        before_.push_back(b);
        after_.push_back(c);
    }
}

void CoroSplit::order_resume_points() {
    usize n = before_.size();
    if (n < 2 || n > 64) return;
    Vec<u8> looped(n, 0);
    BlockMap<u32> seen(f_);
    Vec<Block*> work;
    for (usize k = 0; k < n; ++k) {
        work.assign(1, after_[k]);
        while (!work.empty() && !looped[k]) {
            Block* b = take_back(work);
            if (exchange(seen[b], u32(k + 1)) == k + 1) continue;
            looped[k] = b == before_[k];
            if (resumes_after_[b->id] < 0)
                for (Block* s : b->succs) work.push_back(s);
        }
    }
    Vec<usize> order(n);
    for (usize k = 0; k < n; ++k) order[k] = k;
    std::ranges::stable_partition(order, [&](usize k) { return looped[k] != 0; });
    Vec<Block*> before(n), after(n);
    for (usize k = 0; k < n; ++k) before[k] = before_[order[k]], after[k] = after_[order[k]];
    before_ = std::move(before), after_ = std::move(after);
}

void CoroSplit::drop_unreachable_points() {
    BlockMap<u8> reached(f_);
    Vec<Block*> work{dispatch_};
    while (!work.empty()) {
        Block* b = take_back(work);
        if (exchange(reached[b], 1)) continue;
        for (Block* s : b->succs) work.push_back(s);
    }
    usize n = 0;
    for (usize k = 0; k < before_.size(); ++k)
        if (reached[before_[k]]) before_[n] = before_[k], after_[n++] = after_[k];
    before_.resize(n), after_.resize(n);
}

void CoroSplit::finish_dispatch() {
    for (usize k = 0; k < before_.size(); ++k) {
        Block* b = before_[k];
        b->take_last();
        b->succs.clear();
        after_[k]->preds.clear();
        IRBuilder B(f_, b);
        B.store(Ty::I32, B.offset(hp_, co_state_offset), B.constant(Ty::I32, i64(k) + 1));
        B.make(Op::Ret, Ty::None);
    }
    dispatch_->take_last();
    IRBuilder B(f_, dispatch_);
    Inst* st = B.load(Ty::I32, Ty::I32, B.offset(hp_, co_state_offset));
    Inst* sw = f_.new_inst(Op::Switch, Ty::None);
    sw->ops = {st};
    sw->imm = i64(f_.switches.size());
    auto begin = u32(f_.switch_cases.size());
    for (usize k = 0; k < after_.size(); ++k)
        f_.switch_cases.push_back({k + 1, k + 1, u32(k + 1)});
    f_.switches.push_back({begin, u32(f_.switch_cases.size()), false, ~0u});
    dispatch_->append(sw);
    for (Block* a : after_) {
        dispatch_->succs.push_back(a);
        a->preds.push_back(dispatch_);
    }
}

void CoroSplit::index_resume_points() {
    resumes_after_.assign(f_.blocks.size(), -1);
    is_after_.assign(f_.blocks.size(), 0);
    for (usize k = 0; k < before_.size(); ++k) {
        resumes_after_[before_[k]->id] = after_[k]->id;
        is_after_[after_[k]->id] = 1;
    }
}

Vec<u8> CoroSplit::cyclic_blocks() const {
    usize n = f_.blocks.size();
    Vec<i32> order(n, -1), low(n, 0);
    Vec<usize> stack_at(n, 0);
    Vec<u8> on_stack(n, 0), cyclic(n, 0);
    Vec<usize> stack;
    Vec<Pair<usize, usize>> dfs;
    i32 counter = 0;
    auto enter = [&](usize b) {
        order[b] = low[b] = counter++;
        stack_at[b] = stack.size(), stack.push_back(b), on_stack[b] = 1;
        dfs.push_back({b, 0});
    };
    for (usize s = 0; s < n; ++s) {
        if (order[s] >= 0) continue;
        enter(s);
        while (!dfs.empty()) {
            auto [b, next] = dfs.back();
            const Block* blk = f_.blocks[b];
            if (next < (resumes_after_[b] >= 0 ? 0 : blk->succs.size())) {
                ++dfs.back().second;
                auto t = usize(blk->succs[next]->id);
                if (t == b) cyclic[b] = 1;
                if (order[t] < 0) enter(t);
                else if (on_stack[t]) low[b] = min(low[b], order[t]);
                continue;
            }
            dfs.pop_back();
            if (!dfs.empty()) low[dfs.back().first] = min(low[dfs.back().first], low[b]);
            if (low[b] != order[b]) continue;
            usize from = stack_at[b];
            for (usize k = from; k < stack.size(); ++k) {
                on_stack[stack[k]] = 0;
                if (stack.size() - from > 1) cyclic[stack[k]] = 1;
            }
            stack.resize(from);
        }
    }
    return cyclic;
}

void CoroSplit::place_locals() {
    Vec<Inst*> allocas;
    for (Inst* i : dispatch_->insts)
        if (i->op == Op::Alloca) allocas.push_back(i);
    if (allocas.empty()) return;
    usize nb = f_.blocks.size(), na = allocas.size();
    InstMap<i32> index(f_, -1);
    for (usize k = 0; k < na; ++k) index[allocas[k]] = i32(k);
    Vec<i32> resumed_by(nb, -1);
    for (usize k = 0; k < after_.size(); ++k) resumed_by[after_[k]->id] = i32(k);
    Vec<u8> reaches(nb, 0);
    Vec<Block*> work(before_.begin(), before_.end());
    while (!work.empty()) {
        Block* b = take_back(work);
        if (exchange(reaches[b->id], 1)) continue;
        for (Block* p : b->preds) work.push_back(p);
        if (i32 k = resumed_by[b->id]; k >= 0) work.push_back(before_[k]);
    }
    Vec<u8> cyclic = promote_ ? cyclic_blocks() : Vec<u8>(nb, 0);
    Vec<u8> whole(na, 1), frame(na, 0);
    Vec<u8> in_loop(na, 0);
    Vec<const Inst*> access(na, nullptr);
    Vec<Vec<u32>> reads(na), writes(na);
    Vec<u32> written_in(na, ~0u);
    Vec<u8> handler_record(na, 0);
    for (Block* b : f_.blocks) {
        auto r = u32(b->id);
        for (Inst* i : b->insts)
            for (usize j = 0; j < i->ops.size(); ++j) {
                i32 a = i->ops[j]->op == Op::Alloca ? index[i->ops[j]] : -1;
                if (a < 0) continue;
                auto k = usize(a);
                bool load = i->op == Op::Load && j == 0;
                bool store = i->op == Op::Store && j == 0 && i->ops[1] != i->ops[0];
                if (!load && !store) {
                    whole[k] = 0;
                    handler_record[k] |= i->op == Op::Call && i->callee && i->callee->name == "__ftl_exc_end";
                } else if (load && written_in[k] != r) {
                    if (reads[k].empty() || reads[k].back() != r) reads[k].push_back(r);
                } else if (store && i64(ty_size(i->mem)) >= allocas[k]->imm && written_in[k] != r) {
                    written_in[k] = r;
                    writes[k].push_back(r);
                }
                frame[k] |= reaches[r];
                in_loop[k] |= cyclic[r];
                if ((load || store) && !access[k] && i64(ty_size(i->mem)) == allocas[k]->imm) access[k] = i;
            }
    }
    Vec<u32> seen(nb, 0), writes_here(nb, 0);
    Vec<Vec<usize>> live_at(na);
    u32 epoch = 0;
    for (usize k = 0; k < na; ++k) {
        if (!whole[k] || !frame[k]) continue;
        frame[k] = 0;
        ++epoch;
        for (u32 r : writes[k]) writes_here[r] = epoch;
        work.clear();
        for (u32 r : reads[k]) work.push_back(f_.blocks[r]);
        while (!work.empty() && !(frame[k] && !in_loop[k])) {
            Block* b = take_back(work);
            auto r = usize(b->id);
            if (exchange(seen[r], epoch) == epoch) continue;
            if (i32 j = resumed_by[r]; j >= 0) {
                frame[k] = 1;
                live_at[k].push_back(usize(j));
                Block* s = before_[j];
                if (writes_here[s->id] != epoch) work.push_back(s);
            }
            for (Block* p : b->preds)
                if (writes_here[p->id] != epoch) work.push_back(p);
        }
    }
    for (usize k = 0; k < na; ++k) frame[k] &= !handler_record[k];
    Vec<i64> off(na, -1);
    for (usize k = 0; k < na; ++k) {
        if (!frame[k]) continue;
        const Inst* a = allocas[k];
        i64 natural = a->imm >= 16 ? 16 : a->imm >= 8 ? 8 : a->imm >= 4 ? 4 : a->imm >= 2 ? 2 : 1;
        off[k] = slot(a->imm + max<i64>(a->align() - co_frame_align, 0), max<i64>(a->align(), natural));
    }
    Vec<u8> kept(na, 0);
    for (usize k = 0; k < na; ++k) {
        if (off[k] < 0 || !whole[k] || !in_loop[k] || !access[k]) continue;
        kept[k] = 1;
        Inst* a = allocas[k];
        const Inst* x = access[k];
        Ty t = x->op == Op::Load ? x->ty : x->ops[1]->ty;
        bool sign = x->op == Op::Load && x->mem_signed;
        for (usize j : live_at[k]) {
            IRBuilder S = IRBuilder(f_).before_terminator(before_[j]);
            S.store(x->mem, S.offset(hp_, off[k]), S.load(t, x->mem, a, sign));
            IRBuilder R = IRBuilder(f_).at_index(after_[j], 0);
            R.store(x->mem, a, R.load(t, x->mem, R.offset(hp_, off[k]), sign));
        }
    }
    auto frame_off = [&](const Inst* a) {
        i32 k = a->op == Op::Alloca ? index[a] : -1;
        return k < 0 || kept[k] ? i64{-1} : off[k];
    };
    Vec<Pair<Inst*, usize>> uses;
    for (Block* b : f_.blocks)
        for (Inst* i : b->insts)
            for (usize j = 0; j < i->ops.size(); ++j)
                if (frame_off(i->ops[j]) >= 0)
                    uses.push_back({i, j});
    Vec<Pair<const Block*, Inst*>> last(na, {nullptr, nullptr});
    for (auto [user, j] : uses) {
        auto k = usize(index[user->ops[j]]);
        if (user->op != Op::Phi && last[k].first == user->block) {
            set_operand(user, j, last[k].second);
            continue;
        }
        IRBuilder B = at_use(user, j);
        Inst* addr = B.offset(hp_, frame_off(user->ops[j]));
        if (i64 al = user->ops[j]->align(); al > co_frame_align)
            addr = B.make(Op::And, ptr_ty, {B.offset(addr, al - 1), B.constant(ptr_ty, -al)});
        if (user->op != Op::Phi) last[k] = {user->block, addr};
        set_operand(user, j, addr);
    }
    dispatch_->erase_if([&](const Inst* i) { return frame_off(i) >= 0; });
}

void CoroSplit::spill_values() {
    InstMap<Vec<Use>> uses(f_);
    for (Block* b : f_.blocks) {
        if (b == dispatch_) continue;
        for (Inst* i : b->insts) {
            for (usize j = 0; j < i->ops.size(); ++j) {
                Inst* v = i->ops[j];
                if (v->block == dispatch_) continue;
                Block* at = i->op == Op::Phi ? b->preds[j] : b;
                if (at == v->block) continue;
                uses[v].push_back({i, u32(j)});
            }
        }
    }
    BlockMap<u32> seen(f_);
    u32 epoch = 0;
    InstMap<u8> recipe(f_);
    Block* const dispatch = dispatch_;
    Function& fn = f_;
    auto recipe_size = [&](this auto& self, const Inst* v) -> usize {
        if (v->block == dispatch) return 0;
        if (!recipe.has(v) || !is_pure(v->op)) return max_recipe + 1;
        u8& known = recipe[v];
        if (!known) {
            usize n = 1;
            for (const Inst* o : v->ops)
                if (n <= max_recipe) n += self(o);
            known = u8(min(n, max_recipe + 1));
        }
        return known;
    };
    auto remake = [&](this auto& self, Inst* v, IRBuilder& B) -> Inst* {
        if (v->block == dispatch) return v;
        Inst* c = clone_inst(fn, v);
        for (Inst* o : v->ops) c->ops.push_back(self(o, B));
        B.put(c);
        return c;
    };
    Vec<Block*> work;
    auto crosses = [&](const Inst* v, Block* from) {
        ++epoch;
        work.assign(1, from);
        while (!work.empty()) {
            Block* b = take_back(work);
            if (b == v->block || exchange(seen[b], epoch) == epoch) continue;
            if (is_after_[b->id]) return true;
            for (Block* p : b->preds) work.push_back(p);
        }
        return false;
    };
    for (usize id = 0; id < uses.size(); ++id) {
        if (uses[id].empty()) continue;
        Inst* v = uses[id][0].user->ops[uses[id][0].op];
        if (recipe_size(v) <= max_recipe) {
            for (const Use& u : uses[id]) {
                Block* at = u.user->op == Op::Phi ? u.user->block->preds[u.op] : u.user->block;
                if (!crosses(v, at)) continue;
                IRBuilder B = at_use(u.user, u.op);
                set_operand(u.user, u.op, remake(v, B));
            }
            continue;
        }
        i64 off = -1;
        for (const Use& u : uses[id]) {
            Block* at = u.user->op == Op::Phi ? u.user->block->preds[u.op] : u.user->block;
            if (!crosses(v, at)) continue;
            if (off < 0) {
                off = slot(ty_size(v->ty), ty_size(v->ty));
                IRBuilder S = after_def(v);
                S.store(v->ty, S.offset(hp_, off), v);
            }
            IRBuilder B = at_use(u.user, u.op);
            set_operand(u.user, u.op, B.load(v->ty, v->ty, B.offset(hp_, off)));
        }
    }
}

i64 CoroSplit::run() {
    frame_end_ = (frame_end_ + co_frame_align - 1) / co_frame_align * co_frame_align;
    make_dispatch_block();
    cut_at_suspend_points();
    drop_unreachable_points();
    index_resume_points();
    order_resume_points();
    place_locals();
    if (promote_ && promote_allocas(f_)) eliminate_dead_code(f_), index_resume_points();
    finish_dispatch();
    spill_values();
    return (frame_end_ + co_frame_align - 1) / co_frame_align * co_frame_align;
}

void forward_invariant_locals(Function& f) {
    InstMap<i32> index(f, -1);
    Vec<Inst*> allocas;
    for (Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca) index[i] = i32(allocas.size()), allocas.push_back(i);
    if (allocas.empty()) return;
    Vec<Inst*> stored(allocas.size(), nullptr), store_of(allocas.size(), nullptr), loads;
    Vec<const Inst*> first_load(allocas.size(), nullptr);
    Vec<Ty> stored_mem(allocas.size(), Ty::None);
    Vec<u8> ok(allocas.size(), 1);
    for (Inst* i : insts_of(f))
        for (usize j = 0; j < i->ops.size(); ++j) {
            i32 a = i->ops[j]->op == Op::Alloca ? index[i->ops[j]] : -1;
            if (a < 0) continue;
            auto k = usize(a);
            if (i->op == Op::Load && j == 0) {
                const Inst*& l = first_load[k];
                if (l && (l->ty != i->ty || l->mem != i->mem || l->mem_signed != i->mem_signed)) ok[k] = 0;
                if (!l) l = i;
                loads.push_back(i);
                continue;
            }
            if (i->op == Op::Store && j == 0 && !stored[k] && i->ops[1] != i->ops[0]
                && i64(ty_size(i->mem)) == allocas[k]->imm) {
                stored[k] = i->ops[1], store_of[k] = i, stored_mem[k] = i->mem;
                continue;
            }
            ok[k] = 0;
        }
    Vec<u8> state(allocas.size(), 0), recipe(allocas.size(), 0);
    auto forwarded = [&](this auto& self, usize k, int depth) -> bool {
        if (!state[k]) {
            const Inst* l = first_load[k];
            bool same = stored[k] && ty_size(stored_mem[k]) == ty_size(stored[k]->ty)
                && (!l || (l->ty == stored[k]->ty && l->mem == stored_mem[k]));
            state[k] = 2;
            if (ok[k] && same && depth <= 8) {
                usize size = 0;
                auto invariant = [&](this auto& inv, const Inst* v) -> bool {
                    if (v->op == Op::Arg || v->op == Op::Alloca) return true;
                    if (v->op == Op::Load && v->ops[0]->op == Op::Alloca) {
                        i32 a = index[v->ops[0]];
                        return a >= 0 && self(usize(a), depth + 1)
                            && (size += recipe[a]) <= max_recipe;
                    }
                    if (++size > max_recipe) return false;
                    if (v->op == Op::Const || v->op == Op::FConst) return true;
                    return is_pure(v->op) && std::ranges::all_of(v->ops, [&](const Inst* o) { return inv(o); });
                };
                if (invariant(stored[k])) state[k] = 1, recipe[k] = u8(size);
            }
        }
        return state[k] == 1;
    };
    auto local_of = [&](const Inst* load) {
        i32 a = load->ops[0]->op == Op::Alloca ? index[load->ops[0]] : -1;
        return a >= 0 && forwarded(usize(a), 0) ? a : -1;
    };
    Vec<Pair<Inst*, Inst*>> inserts;
    auto make = [&](this auto& self, Inst* v, Inst* at) -> Inst* {
        if (v->op == Op::Arg || v->op == Op::Alloca) return v;
        if (v->op == Op::Load) return self(stored[local_of(v)], at);
        Inst* c = clone_inst(f, v);
        for (Inst* o : v->ops) c->ops.push_back(self(o, at));
        c->block = at->block;
        inserts.push_back({at, c});
        return c;
    };
    Replacer rep(f);
    InstMap<u8> before(f);
    for (Inst* l : loads)
        if (i32 k = local_of(l); k >= 0) {
            usize n = inserts.size();
            rep.set(l, make(stored[k], l));
            before[l] = inserts.size() > n;
            kill(l);
        }
    bool any = !rep.to.empty();
    for (usize k = 0; k < allocas.size(); ++k)
        if (state[k] == 1 || (ok[k] && store_of[k] && !first_load[k])) kill(allocas[k]), kill(store_of[k]), any = true;
    if (!any) return;
    if (!inserts.empty()) {
        usize at = 0;
        Vec<Inst*> out;
        for (Block* b : f.blocks) {
            if (at == inserts.size() || inserts[at].first->block != b) continue;
            out.clear();
            for (Inst* i : b->insts) {
                if (before[i])
                    for (; at < inserts.size() && inserts[at].first == i; ++at) out.push_back(inserts[at].second);
                out.push_back(i);
            }
            b->edit_insts([&](Vec<Inst*>& v) { swap(v, out); });
        }
    }
    rep.apply(f, true);
}

}

bool split_coroutines(Module& m, int level) {
    if (!m.coroutines) return false;
    const Function* marker = nullptr;
    Vec<Pair<Function*, Function*>> coros;
    for (Function* f : m.funcs)
        if (f->is_runtime && f->name == "__ftl_co_suspend_point") marker = f;
    if (!marker) return false;
    UnorderedMap<String, Function*> entries;
    for (Function* f : m.funcs)
        if (f->name.starts_with("__ftl_co_entry<")) entries[f->name.substr(15)] = f;
    for (Function* f : m.funcs)
        if (f->name.starts_with("__ftl_co_fsize<")) {
            auto it = entries.find(f->name.substr(15));
            if (it == entries.end()) fatal("internal: {} without its coroutine", f->name);
            coros.push_back({f, it->second});
        }
    if (coros.empty()) return false;
    UnorderedMap<const Function*, bool> is_entry;
    for (Function* f : m.funcs)
        if (f->name.starts_with("__ftl_co_entry<") || f->name.starts_with("__ftl_co_run<")) is_entry[f] = true;
    Vec<Vec<Function*>> callees(m.funcs.size());
    FuncPositions pos;
    UnorderedMap<const Function*, Vec<Function*>> callers;
    for (usize k = 0; k < m.funcs.size(); ++k) {
        Function* f = m.funcs[k];
        if (level > 0) pos.emplace(f, u32(k));
        if (!(f->lowered_scan & scan_taken))
            for (const Inst* i : insts_of(*f))
                if (i->op == Op::Call && i->callee) callees[k].push_back(i->callee);
        for (const Function* g : f->lowered_scan & scan_taken ? f->lowered_callees : callees[k])
            if (g) callers[g].push_back(f);
    }
    UnorderedMap<const Function*, bool> suspends;
    Vec<const Function*> work{marker};
    while (!work.empty()) {
        const Function* g = take_back(work);
        for (Function* c : callers[g])
            if (!is_entry[c] && !suspends[c]) suspends[c] = true, work.push_back(c);
    }
    for (auto& [size_fn, entry] : coros) {
        Function& f = *entry;
        for (int round = 0;; ++round) {
            Vec<Inst*> calls;
            for (Inst* i : insts_of(f))
                if (i->op == Op::Call && i->callee && i->callee != marker && i->callee != &f
                    && (suspends[i->callee] || (level > 0 && splice_into_coroutine(*i->callee))))
                    calls.push_back(i);
            if (calls.empty()) break;
            if (round == 64) fatal("internal: {}: a recursive suspend point", f.name);
            for (const Inst* i : calls) f.calls_setjmp |= i->callee->calls_setjmp;
            inline_call_sites(f, calls);
        }
        forward_invariant_locals(f);
        Inst* size_call = nullptr;
        for (Inst* i : insts_of(*size_fn))
            if (i->op == Op::Call && i->callee && i->callee->name == "__ftl_co_frame_size") size_call = i;
        if (!size_call || !size_call->ops[0]->is_const()) fatal("internal: {}: no frame base", size_fn->name);
        i64 size = CoroSplit(f, marker, size_call->ops[0]->imm, level > 0).run();
        become_const(size_call, size);
        for (Function* g : {&f, size_fn}) {
            g->lowered_scan = 0, g->lowered_callees = {};
            if (m.global_uses_ready) g->global_uses = scan_global_uses(*g, m.globals.size());
            if (level == 0) continue;
            Vec<Function*>& now = callees[pos[g]];
            now.clear();
            for (const Inst* i : insts_of(*g))
                if (i->op == Op::Call && i->callee) now.push_back(i->callee);
        }
        if (verify_enabled()) verify(f), verify_dominance(f, "split_coroutines");
    }
    if (level > 0) drop_uncalled_functions(m, callees, &pos);
    return true;
}

}
