// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {
bool never_returns(const Function* callee) {
    if (callee->attrs & FnAttr::NoReturn) return true;
    if (!callee->is_runtime) return false;
    const String& n = callee->name;
    switch (n.size()) {
        case 4: return n == "exit";
        case 5: return n == "abort" || n == "_Exit" || n == "_exit";
        case 10: return n == "quick_exit";
        case 13: return n == "__assert_fail";
        case 14: return n == "__ftl_uncaught";
        case 17: return n == "__ftl_assert_fail";
        default: return false;
    }
}

static bool is_exit_call(const Function* g) {
    return g->is_runtime && (g->name == "exit" || g->name == "_exit" || g->name == "_Exit" || g->name == "quick_exit");
}

namespace {

bool is_backend_builtin(const Function& f) {
    return f.params.size() == 3 && (f.name == "memset" || f.name == "memcpy" || f.name == "memmove");
}
static bool pins_frame(const Inst* i) {
    AsmOp k = asm_kind(i);
    return k == AsmOp::Syscall || k == AsmOp::FrameAddr || k == AsmOp::NakedBlob;
}
static inline bool is_noreturn_call(const Inst* i) {
    return i && i->op == Op::Call && never_returns(i->callee);
}
constexpr auto noreturn_call = [](const Inst* i) { return is_noreturn_call(i); };
static u64 frame_bytes(const Function& g) {
    u64 bytes = 0;
    if (!g.blocks.empty())
        for (const Inst* i : g.blocks[0]->insts) bytes += i->op == Op::Alloca ? u64(i->imm) : 0;
    return bytes;
}
static const Inst* local_base(const Inst* a) {
    if (a->op == Op::Add && a->ops[0]->op == Op::Alloca && a->ops[1]->is_const()) a = a->ops[0];
    return a->op == Op::Alloca ? a : nullptr;
}
static bool big_local_address(const Inst* a) {
    const Inst* l = local_base(a);
    return l && l->imm > 8;
}

static Vec<u8> register_locals(const Function& f) {
    Vec<u8> kind;
    u32 live = 0;
    for (const Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca && i->imm > 0 && i->imm <= 32) {
            if (kind.empty()) kind.assign(usize(f.next_id), 0);
            kind[i->id] = 1, ++live;
        } else if (!i->is_const() && i->op != Op::Arg && i->op != Op::Alloca) break;
    if (!live) return kind;
    for (const Block* b : f.blocks)
        for (const Inst* i : b->insts) {
            usize k = 0;
            switch (i->op) {
                case Op::Load:
                    if (ty_size(i->mem) <= 8) continue;
                    break;
                case Op::Store: k = ty_size(i->mem) <= 8 ? 1 : 0; break;
                case Op::Call:
                case Op::Phi:
                case Op::Select:
                case Op::Ret: break;
                default: continue;
            }
            for (; k < i->ops.size(); ++k) {
                if (const Inst* a = local_base(i->ops[k]); a && kind[a->id] == 1) {
                    kind[a->id] = 2;
                    if (--live == 0) return {};
                }
            }
        }
    return kind;
}

static const Inst* field_arg(const Function& g, const Inst* a) {
    if (g.in_class && a->op == Op::Add && a->ops[1]->is_const() && a->ops[0]->op == Op::Arg && a->ops[0]->imm == 0)
        a = a->ops[0];
    return a->op == Op::Arg ? a : nullptr;
}
static u64 param_accesses(const Function& g) {
    u64 n = 0;
    for (const Inst* i : insts_of(g))
        if (const Inst* a = i->op == Op::Load || i->op == Op::Store ? field_arg(g, i->ops[0]) : nullptr;
            a && a->imm < 16 && ty_size(i->mem) <= 8) {
            u32 sh = u32(a->imm) * 4;
            if ((n >> sh & 15) < 15) n += u64{1} << sh;
        }
    return n;
}
static u32 local_arg_credit(const Inst* c, u64 accesses, bool member) {
    u32 credit = 0;
    for (usize k = 0; accesses && k < c->ops.size() && k < 16; ++k)
        if (const Inst* a = c->ops[k]; a->op == Op::Alloca && a->imm > 0 && a->imm <= (member && k == 0 ? split_local_max : 8))
            credit += u32(accesses >> (4 * k) & 15);
    return credit;
}

template <bool Registers> static u32 size_walk(const Function& f, const Vec<u8>& local, bool& copies, u32& mem) {
    auto in_local = [&](const Inst* a) {
        const Inst* l = local_base(a);
        return l && local[l->id] == 1;
    };
    u32 n = 0;
    bool nr_fn = never_returns(&f);
    for (Block* b : f.blocks) {
        if (b->dispatch && b != f.blocks[0] && std::all_of(b->preds.begin(), b->preds.end(), [](const Block* p) {
                return p->dispatch || p->insts.back()->op == Op::Switch;
            }))
            continue;
        u32 nb = 0;
        bool noreturn = false;
        for (Inst* i : b->insts) {
            switch (i->op) {
                case Op::Load:
                case Op::Store:
                    if constexpr (Registers) {
                        if (in_local(i->ops[0])) continue;
                    } else {
                        ++mem;
                    }
                    break;
                case Op::Add:
                    if constexpr (Registers) {
                        if (in_local(i)) continue;
                    } else {
                        ++mem;
                    }
                    break;
                case Op::MemCopy:
                    if constexpr (Registers) {
                        bool d = in_local(i->ops[0]), s = in_local(i->ops[1]);
                        if (d || s) {
                            if (!d || !s) nb += u32((i->imm + 7) / 8);
                            continue;
                        }
                    } else if (++mem, !copies) {
                        const Inst* d = local_base(i->ops[0]);
                        const Inst* s = local_base(i->ops[1]);
                        copies = (d && d->imm <= 32) || (s && s->imm <= 32);
                    }
                    break;
                case Op::Const:
                case Op::FConst:
                case Op::Arg:
                case Op::Alloca:
                case Op::Phi: continue;
                case Op::Syscall:
                    if (pins_frame(i))
                        return 1u << 20;
                    break;
                case Op::Switch:
                    nb += b->dispatch || b->succs[0]->dispatch ? 1 : switch_tree_size(f, i) - 1;
                    break;
                case Op::Call:
                    noreturn |= is_noreturn_call(i), nb += u32(i->ops.size());
                    if (const Function* g = i->callee; (g->attrs & FnAttr::Cold) && g->is_runtime
                        && (g->name == "__ftl_ubsan" || g->name == "__ftl_fnptr_raw")) [[unlikely]]
                        noreturn = true;
                    break;
                default: break;
            }
            ++nb;
        }
        n += noreturn && !nr_fn ? 2 : nb;
    }
    return n;
}

struct LocalDominators {
    const Function& f;
    Vec<u32> num;
    Vec<const Block*> order;
    Vec<u32> idom;
    Vec<u32> pfirst, pred;
    UnorderedMap<const Block*, u32> moved;
    u32 pos(const Block* b) {
        if (u32 i = u32(b->id); i < f.blocks.size() && f.blocks[i] == b) return i;
        if (moved.empty())
            for (u32 k = 0; k < f.blocks.size(); ++k) moved[f.blocks[k]] = k;
        auto it = moved.find(b);
        return it == moved.end() ? ~0u : it->second;
    }
    u32 rpo(const Block* b) {
        u32 p = pos(b);
        return p == ~0u ? ~0u : num[p];
    }
    bool dominates(const Block* a, const Block* b) {
        if (a == b) return true;
        if (order.empty()) compute([](const Block*, const Block*) { return true; });
        u32 ia = rpo(a), ib = rpo(b);
        return ia != ~0u && ib != ~0u && dom(ia, ib);
    }
    bool dom(u32 a, u32 b) const {
        while (b > a && idom[b] != ~0u) b = idom[b];
        return a == b;
    }
    template <class Edge>
    void compute(Edge edge) {
        num.assign(f.blocks.size(), ~0u);
        BlockMap<u8> seen(f);
        Vec<Pair<const Block*, u32>> stack{{f.blocks[0], 0}};
        seen[pos(f.blocks[0])] = 1;
        while (!stack.empty()) {
            auto& [b, k] = stack.back();
            if (k < b->succs.size()) {
                const Block* s = b->succs[k++];
                if (!edge(b, s)) continue;
                if (u32 p = pos(s); p != ~0u && !seen[p]) seen[p] = 1, stack.push_back({s, 0});
            } else {
                order.push_back(b);
                stack.pop_back();
            }
        }
        reverse(order);
        for (u32 k = 0; k < order.size(); ++k) num[pos(order[k])] = k;
        pfirst.assign(order.size() + 1, 0);
        for (u32 k = 0; k < order.size(); ++k) {
            for (const Block* p : order[k]->preds)
                if (u32 x = rpo(p); x != ~0u && edge(p, order[k])) pred.push_back(x);
            pfirst[k + 1] = u32(pred.size());
        }
        idom.assign(order.size(), ~0u);
        idom[0] = 0;
        for (bool changed = true; changed;) {
            changed = false;
            for (u32 k = 1; k < order.size(); ++k) {
                u32 d = ~0u;
                for (u32 j = pfirst[k]; j < pfirst[k + 1]; ++j) {
                    u32 x = pred[j];
                    if (idom[x] == ~0u) continue;
                    if (d == ~0u) d = x;
                    while (x != d)
                        if (x > d) x = idom[x];
                        else d = idom[d];
                }
                if (d != idom[k]) idom[k] = d, changed = true;
            }
        }
    }
};

static u32 repeated_values(const Function& f) {
    for (const Block* b : f.blocks)
        for (const Inst* i : b->insts)
            if (i != b->insts.back() && has_side_effects(i->op) && !is_noreturn_call(i)) return 0;
    InstMap<i32> rep(f, -1);
    UnorderedMap<u64, const Inst*> seen;
    LocalDominators doms{f};
    auto r = [&](const Inst* o) { return rep[o] >= 0 ? rep[o] : o->id; };
    auto same = [&](const Inst* a, const Inst* b) {
        if (a->op != b->op || a->ty != b->ty || a->mem != b->mem || a->tbaa != b->tbaa || a->imm != b->imm
            || a->mem_signed != b->mem_signed || a->ops.size() != b->ops.size())
            return false;
        for (usize k = 0; k < a->ops.size(); ++k) {
            const Inst *x = a->ops[k], *y = b->ops[k];
            if (x->is_const() && y->is_const() ? x->imm != y->imm || x->ty != y->ty : r(x) != r(y)) return false;
        }
        return true;
    };
    u32 n = 0;
    for (const Block* b : f.blocks) {
        bool cold = any_of(b->insts, noreturn_call);
        for (const Inst* i : b->insts) {
            bool load = i->op == Op::Load && !local_base(i->ops[0]);
            if (!(load || is_pure(i->op)) || i->ops.size() > 3 || (i->op == Op::Add && local_base(i))) continue;
            u64 h = (u64(i->op) * 0x9e3779b97f4a7c15ull) ^ u64(i->imm)
                ^ (u64(i->mem) << 56);
            for (const Inst* o : i->ops) h = (h ^ u64(o->is_const() ? o->imm : r(o))) * 0x100000001b3ull;
            auto [it, fresh] = seen.try_emplace(h, i);
            if (fresh || !same(it->second, i)) continue;
            if (!doms.dominates(it->second->block, b)) {
                it->second = i;
                continue;
            }
            rep[i] = it->second->id;
            n += !cold && !i->is_const() && i->op != Op::FConst;
        }
    }
    return n;
}

u32 code_size(const Function& f, bool registers = true) {
    bool copies = false;
    u32 mem = 0;
    u32 n = size_walk<false>(f, {}, copies, mem);
    u32 rep = registers && n > 40 && n <= 400 ? repeated_values(f) : 0;
    if (!registers || !copies || n >= (1u << 20) || n > mem + 200) return n - min(n, rep);
    Vec<u8> local = register_locals(f);
    u32 r = local.empty() ? n : size_walk<true>(f, local, copies, mem);
    return r - min(r, rep);
}

static bool may_copy_body(const Function& g) {
    return !(g.attrs & FnAttr::NoInline);
}
static bool inlining_callee(const Function* g) {
    return may_copy_body(*g) && (!never_returns(g) || g->always_inline);
}
static bool inlining_edge(const Inst* call, const Function* caller = nullptr) {
    const Function* g = call->callee;
    if (call->ops.size() < g->params.size() || call->musttail) return false;
    if (caller && !g->fnptr_table.empty() && !call->ops[g->dispatch_arg]->is_const()) return false;
    if (caller && g->fnptr_thunk && !caller->fnptr_table.empty()) return false;
    const Vec<Inst*>& in = call->block->insts;
    if (!g->always_inline && in.size() >= 2 && in.back()->op == Op::Unreachable && in[in.size() - 2] == call)
        return false;
    return inlining_callee(g);
}
static bool shared_callee(const Function* g) {
    return g->profiled && g->is_runtime && (g->attrs & FnAttr::NoInline) && !(g->attrs & FnAttr::Cold)
        && g->fnptr_table.empty() && !never_returns(g);
}
static bool shared_edge(const Inst* call) {
    return shared_callee(call->callee) && call->ops.size() >= call->callee->params.size();
}

class CallLists {
   public:
    explicit CallLists(Module& m) : lists_(m.funcs.size()) {
        const Vec<Function*>& funcs = m.funcs;
        const bool profiled = m.profiled;
        for (usize k = 0; k < funcs.size(); ++k) pos_.emplace(funcs[k], u32(k));
        for_each_function(m, funcs, [&](Function& f, usize k) {
            check_calls(f);
            for (const Inst* i : f.calls)
                if (inlining_edge(i) || (profiled && shared_edge(i))) lists_[k].push_back(i->callee);
        });
    }
    CallLists(Module& m, Vec<Vec<Function*>>&& every) : lists_(m.funcs.size()), every_(std::move(every)) {
        const Vec<Function*>& funcs = m.funcs;
        const bool profiled = m.profiled;
        for (usize k = 0; k < funcs.size(); ++k) pos_.emplace(funcs[k], u32(k));
        for_each_function(m, funcs, [&](Function&, usize k) {
            for (Function* g : every_[k])
                if (inlining_callee(g) || (profiled && shared_callee(g))) lists_[k].push_back(g);
        });
    }
    Vec<Function*>& every_listed(usize k) { return every_[k]; }
    const Vec<Function*>& of_listed(usize k) const { return lists_[k]; }
    const UnorderedMap<const Function*, u32>& positions() const { return pos_; }
    u32 position(const Function* f) const {
        auto it = pos_.find(f);
        return it == pos_.end() ? ~u32{0} : it->second;
    }
    const Vec<Function*>& of(Function* f) {
        if (auto it = pos_.find(f); it != pos_.end()) return lists_[it->second];
        auto [it, fresh] = extra_.try_emplace(f);
        if (fresh) it->second = scan(f);
        return it->second;
    }

   private:
    static Vec<Function*> scan(const Function* f) {
        Vec<Function*> out;
        for (Inst* i : insts_of(*f))
            if (i->op == Op::Call && inlining_edge(i)) out.push_back(i->callee);
        return out;
    }
    UnorderedMap<const Function*, u32> pos_;
    Vec<Vec<Function*>> lists_, every_;
    UnorderedMap<const Function*, Vec<Function*>> extra_;
};

Vec<Vec<Function*>> call_graph_sccs(Module& m, CallLists& calls, const Vec<u8>* keep = nullptr) {
    Vec<Function*> node(m.funcs.begin(), m.funcs.end());
    Vec<Vec<u32>> succ(node.size());
    constexpr u32 outside = ~u32{0};
    for_each_function(m, m.funcs, [&](Function&, usize k) {
        if (keep && !(*keep)[k]) return;
        for (Function* g : calls.of_listed(k))
            if (u32 p = calls.position(g); !keep || (*keep)[p]) succ[k].push_back(p);
    });
    UnorderedMap<Function*, u32> extra;
    auto number = [&](Function* g) {
        auto [it, fresh] = extra.try_emplace(g, u32(node.size()));
        if (fresh) {
            node.push_back(g);
            succ.emplace_back();
            for (Function* h : calls.of(g)) succ.back().push_back(calls.position(h));
        }
        return it->second;
    };
    Vec<i32> index, low;
    Vec<u8> on_stack;
    auto grow = [&] {
        index.resize(node.size(), -1);
        low.resize(node.size(), 0);
        on_stack.resize(node.size(), 0);
    };
    grow();
    Vec<u32> stack;
    Vec<Vec<Function*>> sccs;
    i32 counter = 0;
    struct Frame {
        u32 f;
        usize next;
    };
    Vec<Frame> dfs;
    for (u32 root = 0; root < m.funcs.size(); ++root) {
        if (index[root] >= 0 || (keep && !(*keep)[root])) continue;
        auto push = [&](u32 f) {
            index[f] = low[f] = counter++;
            stack.push_back(f);
            on_stack[f] = 1;
            dfs.push_back({f, 0});
        };
        push(root);
        while (!dfs.empty()) {
            Frame& fr = dfs.back();
            u32 f = fr.f;
            if (fr.next < succ[f].size()) {
                u32 g = succ[f][fr.next];
                if (g == outside) {
                    g = number(calls.of(node[f])[fr.next]);
                    succ[f][fr.next] = g;
                    grow();
                }
                ++fr.next;
                if (index[g] < 0) push(g);
                else if (on_stack[g]) low[f] = min(low[f], index[g]);
                continue;
            }
            dfs.pop_back();
            if (!dfs.empty()) low[dfs.back().f] = min(low[dfs.back().f], low[f]);
            if (low[f] == index[f]) {
                Vec<Function*> scc;
                u32 x;
                do {
                    x = take_back(stack);
                    on_stack[x] = 0;
                    scc.push_back(node[x]);
                } while (x != f);
                sccs.push_back(std::move(scc));
            }
        }
    }
    return sccs;
}

bool straight(const Function& g) {
    if (g.blocks.size() != 1) return false;
    const Vec<Inst*>& gi = g.blocks[0]->insts;
    return !gi.empty() && gi.back()->op == Op::Ret
        && std::none_of(gi.begin(), gi.end() - 1, [](const Inst* i) { return i->op == Op::Call || is_terminator(i->op); });
}

static bool small_o0(const Function& g) {
    return function_size(g) <= 32;
}

class Inliner {
   public:
    explicit Inliner(Function& caller) : f_(caller), repl_(caller) {}
    bool size_dispatch_as_call = false;
    bool splice = false;

    static void truncate_block(Block* b, Vec<Inst*>::iterator pos) {
        usize keep = usize(pos - b->insts.begin());
        if (b->insts.capacity() > 2 * keep + 64) {
            b->set_insts(Vec<Inst*>(b->insts.begin(), pos));
        } else {
            b->truncate(keep);
        }
    }
    void copy_lines(const Function& g, const Vec<Block*>& gblocks, const Vec<Vec<Inst*>>* ginsts,
                    const Vec<Inst*>& vmap, const Inst* call) {
        u32 at_call = usize(call->id) < f_.lines.size() ? f_.lines[call->id] : 0;
        for (usize k = 0; k < gblocks.size(); ++k)
            for (Inst* gi : ginsts ? (*ginsts)[k] : gblocks[k]->insts) {
                if (gi->op == Op::Arg) continue;
                Inst* ni = vmap[gi->id];
                u32 l = usize(gi->id) < g.lines.size() ? g.lines[gi->id] : 0;
                if (ni->id < 0) continue;
                if (usize(ni->id) >= f_.lines.size()) f_.lines.resize(usize(ni->id) + 1, 0);
                f_.lines[ni->id] = l ? l : at_call;
            }
    }

    bool inline_straight(Inst* call) {
        const Function& g = *call->callee;
        if (&g == &f_ || !straight(g)) return false;
        const Vec<Inst*>& gi = g.blocks[0]->insts;
        InstMap<Inst*> vmap(g);
        auto begin = u32(spliced_.size());
        InstMap<Inst*> held(g);
        for (const Inst* i : gi)
            if (i->op == Op::Store && i->ops[0]->op == Op::Alloca && i->ops[1]->op == Op::Arg && i->mem == i->ops[1]->ty)
                held[i->ops[0]] = held[i->ops[0]] ? i->ops[0] : i->ops[1];
        for (const Inst* i : gi)
            for (usize k = 0; k < i->ops.size(); ++k)
                if (Inst* a = i->ops[k]; a->op == Op::Alloca && held[a] && held[a] != a
                    && !(k == 0 && ((i->op == Op::Load && i->mem == held[a]->ty && i->ty == i->mem)
                                    || (i->op == Op::Store && i->ops[1] == held[a]))))
                    held[a] = a;
        auto param = [&](const Inst* a) { return a->op == Op::Alloca && held[a] && held[a] != a; };
        u32 at_call = usize(call->id) < f_.lines.size() ? f_.lines[call->id] : 0;
        for (Inst* i : gi) {
            if (i->op == Op::Arg) {
                vmap[i] = call->ops[i->imm];
                continue;
            }
            if (i->op == Op::Ret) break;
            if (param(i) || (i->op == Op::Store && param(i->ops[0]))) continue;
            if (i->op == Op::Load && param(i->ops[0])) {
                vmap[i] = call->ops[held[i->ops[0]]->imm];
                continue;
            }
            Inst* ni = clone_inst(f_, i);
            ni->ops = i->ops;
            for (Inst*& o : ni->ops) o = vmap[o];
            vmap[i] = ni;
            ni->block = i->op == Op::Alloca ? f_.blocks[0] : call->block;
            (i->op == Op::Alloca ? spliced_allocas_ : spliced_).push_back(ni);
            if (!f_.lines.empty()) [[unlikely]] {
                u32 l = usize(i->id) < g.lines.size() ? g.lines[i->id] : 0;
                if (usize(ni->id) >= f_.lines.size()) f_.lines.resize(usize(ni->id) + 1, 0);
                f_.lines[ni->id] = l ? l : at_call;
            }
        }
        take_flags(g);
        set_imm(call, i64(splices_.size()));
        splices_.push_back({call, begin, u32(spliced_.size()) - begin});
        last_head_ = call->block;
        if (call->ty != Ty::None && !gi.back()->ops.empty()) {
            repl_.set(call, vmap[gi.back()->ops[0]->id]);
        }
        return true;
    }
    void flush_splices() {
        if (splices_.empty()) return;
        thread_local Vec<Inst*> out;
        auto pending = [&](const Inst* i) {
            return i->op == Op::Call && u64(i->imm) < splices_.size()
                && splices_[i->imm].call == i;
        };
        for (const Splice& p : splices_) {
            if (!pending(p.call)) continue;
            Block* b = p.call->block;
            out.clear();
            for (Inst* i : b->insts)
                if (!pending(i)) {
                    out.push_back(i);
                } else {
                    const Splice& s = splices_[i->imm];
                    out.insert(out.end(), spliced_.begin() + s.begin, spliced_.begin() + s.begin + s.n);
                    set_imm(i, -1);
                }
            b->edit_insts([&](Vec<Inst*>& v) { v.assign(out.begin(), out.end()); });
        }
        Block* entry = f_.blocks[0];
        usize alloca_pos = alloca_end();
        if (!spliced_allocas_.empty())
            entry->edit_insts([&](Vec<Inst*>& v) {
                v.insert(v.begin() + alloca_pos, spliced_allocas_.begin(), spliced_allocas_.end());
            });
        alloca_end_ += spliced_allocas_.size();
        splices_.clear(), spliced_.clear(), spliced_allocas_.clear();
    }

#if FTLC_CUDA
    static constexpr usize long_rest = 4096, piece = 512;
    void cut_long_rest(Inst* call) {
        if (call->block->insts.size() <= long_rest) [[likely]] return;
        if (splice && call->callee != &f_ && straight(*call->callee)) return;
        flush_splices();
        Block* b = call->block;
        usize at = static_cast<usize>(std::find(b->insts.begin(), b->insts.end(), call) - b->insts.begin()) + 1;
        if (b->insts.size() - at <= long_rest) return;
        while (at < b->insts.size() && b->insts[at]->op == Op::Phi) ++at;
        const Vec<Inst*> rest(b->insts.begin() + static_cast<long>(at), b->insts.end());
        truncate_block(b, b->insts.begin() + static_cast<long>(at));
        const Vec<Block*> succs(b->succs.begin(), b->succs.end());
        b->succs.clear();
        Block* last = b;
        for (usize from = 0; from < rest.size(); from += piece) {
            Block* n = f_.new_block();
            n->count = b->count, n->cold = b->cold, n->hint_cold = b->hint_cold;
            n->in_handler = b->in_handler, n->loop_depth = b->loop_depth;
            const auto first = rest.begin() + static_cast<long>(from);
            const auto end = rest.begin() + static_cast<long>(std::min(from + piece, rest.size()));
            n->set_insts(Vec<Inst*>(first, end));
            for (Inst* i : n->insts) i->block = n;
            IRBuilder(f_, last).branch(nullptr, n);
            last = n;
        }
        for (Block* s : succs) last->succs.push_back(s), s->preds.replace(b, last);
    }

#endif
    void inline_call(Inst* call) {
        Function& g = *call->callee;
        if (Facts::on) [[unlikely]] Facts::inlined(f_, g, call);
        if (splice && inline_straight(call)) return;
        flush_splices();
        take_flags(g);
        bool self = &g == &f_;
        Vec<Block*> gblocks_copy;
        Vec<Vec<Inst*>> ginsts;
        Vec<Vec<Block*>> gpreds, gsuccs;
        if (self) {
            gblocks_copy = g.blocks;
            number_blocks(g);
            ginsts.reserve(gblocks_copy.size());
            gpreds.reserve(gblocks_copy.size());
            gsuccs.reserve(gblocks_copy.size());
            for (Block* gb : gblocks_copy) {
                ginsts.push_back(gb->insts);
                gpreds.emplace_back(gb->preds.begin(), gb->preds.end());
                gsuccs.emplace_back(gb->succs.begin(), gb->succs.end());
            }
        }
        const Vec<Block*>& gblocks = self ? gblocks_copy : g.blocks;
        InstMap<Inst*> vmap(g);
        BlockMap<Block*> bmap(gblocks.size());
        bool dispatch = exchange(size_dispatch_as_call, false) && g.dispatch_targets >= 3
            && usize(g.dispatch_arg) < call->ops.size()
            && !call->ops[g.dispatch_arg]->is_const();
        for (usize k = 0; k < gblocks.size(); ++k) {
            bmap[k] = f_.new_block();
            bmap[k]->dispatch = dispatch || gblocks[k]->dispatch;
            bmap[k]->hint_cold = gblocks[k]->cold || gblocks[k]->hint_cold;
            bmap[k]->in_handler = gblocks[k]->in_handler || call->block->in_handler || g.name.starts_with("__ftl_exc_");
        }
        bool idle = false;
        if (f_.profiled || g.profiled) [[unlikely]] {
            f64 scale = f_.profiled && g.profiled && g.blocks[0]->count
                ? f64(call->block->count) / f64(g.blocks[0]->count)
                : 0;
            idle = f_.profiled && call->block->cold && !call->block->count;
            for (usize k = 0; k < gblocks.size(); ++k) {
                if (scale && gblocks[k]->count) bmap[k]->count = max<u64>(to_count(f64(gblocks[k]->count) * scale), 1);
                else if (f_.profiled && !g.profiled && gblocks.size() == 1) bmap[k]->count = call->block->count;
                bmap[k]->cold = (g.profiled && gblocks[k]->cold && gblocks[k]->count == 0) || idle;
            }
        }
        Block* head = f_.new_block();
        head->count = call->block->count, head->cold = idle;
        Block* entry = f_.blocks[0];
        usize alloca_pos = alloca_end();
        Vec<Inst*> allocas;
        Vec<Pair<Block*, Inst*>> rets;
        for (usize k = 0; k < gblocks.size(); ++k) {
            Block* nb = bmap[k];
            const Vec<Inst*>& g_insts = self ? ginsts[k] : gblocks[k]->insts;
            Block* const* g_preds = self ? gpreds[k].data() : gblocks[k]->preds.data();
            Block* const* g_succs = self ? gsuccs[k].data() : gblocks[k]->succs.data();
            usize n_preds = self ? gpreds[k].size() : gblocks[k]->preds.size();
            usize n_succs = self ? gsuccs[k].size() : gblocks[k]->succs.size();
            nb->edit_insts([&](Vec<Inst*>& v) { v.reserve(g_insts.size()); });
            for (usize j = 0; j < n_preds; ++j) nb->preds.push_back(bmap[g_preds[j]]);
            for (usize j = 0; j < n_succs; ++j) nb->succs.push_back(bmap[g_succs[j]]);
            for (Inst* gi : g_insts) {
                if (gi->op == Op::Arg) {
                    vmap[gi] = call->ops[gi->imm];
                    continue;
                }
                Inst* ni = clone_inst(f_, gi);
                ni->ops = gi->ops;
                vmap[gi] = ni;
                if (gi->op == Op::Switch && !self) {
                    const SwitchTable& sw = g.switches[gi->imm];
                    auto begin = u32(f_.switch_cases.size());
                    f_.switch_cases.insert(f_.switch_cases.end(), g.switch_cases.begin() + sw.begin,
                                           g.switch_cases.begin() + sw.end);
                    ni->imm = i64(f_.switches.size());
                    f_.switches.push_back({begin, u32(f_.switch_cases.size()), sw.in_range, ~0u});
                }
                if (gi->op == Op::Alloca) {
                    ni->block = entry;
                    allocas.push_back(ni);
                    continue;
                }
                if (gi->op == Op::Ret) {
                    rets.push_back({nb, gi->ops.empty() ? nullptr : gi->ops[0]});
                    ni->op = Op::Br;
                    ni->ty = Ty::None;
                    ni->ops.clear();
                }
                nb->append(ni);
            }
        }
        if (!f_.lines.empty()) [[unlikely]]
            copy_lines(g, gblocks, self ? &ginsts : nullptr, vmap, call);
        entry->edit_insts([&](Vec<Inst*>& v) {
            v.insert(v.begin() + alloca_pos, allocas.begin(), allocas.end());
        });
        alloca_end_ += allocas.size();
        for (Block* nb : bmap)
            for (Inst* ni : nb->insts) edit_ops(ni, [&](OpList& ops) { for (Inst*& o : ops) o = vmap[o]; });
        Block* b = call->block;
        Block* cont = b;
        auto pos = find(b->insts, call);
        head->set_insts(Vec<Inst*>(b->insts.begin(), pos));
        for (Inst* i : head->insts) i->block = head;
        b->erase_range(0, usize(pos - b->insts.begin()) + 1);
        usize at = usize(b->id) < f_.blocks.size() && f_.blocks[b->id] == b
            ? usize(b->id)
            : usize(find(f_.blocks, b) - f_.blocks.begin());
        swap(f_.blocks[at], f_.blocks.back());
        swap(head->id, b->id);
        swap(head->idom, b->idom);
        swap(head->rpo, b->rpo);
        swap(head->loop_depth, b->loop_depth);
        swap(head->last_kid, b->last_kid);
        head->preds = b->preds;
        b->preds.clear();
        for (Block* p : head->preds)
            p->succs.replace(b, head);
        if (entry == b) entry = alloca_block_ = head;
        last_head_ = head;
        b = head;
        for (auto& [rb, v] : rets) {
            rb->succs.push_back(cont);
            cont->preds.push_back(rb);
        }
        IRBuilder(f_, b).make(Op::Br, Ty::None);
        b->succs.push_back(bmap[0]);
        bmap[0]->preds.push_back(b);
        if (call->ty != Ty::None) {
            Inst* result = nullptr;
            if (rets.size() == 1) {
                result = vmap[rets[0].second];
            } else if (rets.empty()) {
                result = f_.new_inst(call->ty == Ty::F64 ? Op::FConst : Op::Const, call->ty);
                cont->insert_at(0, result);
            } else {
                result = f_.new_inst(Op::Phi, call->ty);
                for (auto& [rb, v] : rets) result->ops.push_back(vmap[v]);
                cont->insert_at(0, result);
            }
            if (g.allocator > 0 && !result->is_const() && result->op != Op::Arg)
                result->fresh = true, touch(result);
            repl_.set(call, result);
        }
    }

    struct GuardPlan {
        struct Mapped {
            Inst* v = nullptr;
            bool own = false;
        };
        Vec<Pair<const Inst*, Mapped>> vmap;
        Mapped operator[](const Inst* v) const {
            for (usize k = vmap.size(); k-- > 0;)
                if (vmap[k].first == v) return vmap[k].second;
            return {};
        }
        Vec<Inst*> guard_code, fast_code;
        Inst* term = nullptr;
        int fast_side = -1;
        Inst* fast_val = nullptr;
    };
    static bool plan_guard(Inst* call, usize max_clone, GuardPlan& plan) {
        using Mapped = GuardPlan::Mapped;
        Function& g = *call->callee;
        plan.vmap.clear();
        auto map = [&](const Inst* i, Mapped to) { plan.vmap.push_back({i, to}); };
        auto known = [&](Inst* v) { return v->op == Op::Const || v->op == Op::FConst || plan[v].v; };
        Vec<Inst*>& guard_code = plan.guard_code;
        Vec<Inst*>& fast_code = plan.fast_code;
        auto walk = [&](Block* from, Block* blk, Vec<Inst*>& code, int steps) -> Inst* {
            for (; steps > 0; --steps) {
                for (Inst* i : blk->insts) {
                    if (i->op == Op::Phi) {
                        if (!from) return nullptr;
                        Inst* o = i->ops[pred_index(blk, from)];
                        if (!known(o)) return nullptr;
                        map(i, o->op == Op::Const || o->op == Op::FConst ? Mapped{o, true} : plan[o]);
                        continue;
                    }
                    if (i->op == Op::Arg) {
                        map(i, {call->ops[i->imm], false});
                        continue;
                    }
                    if (i->op == Op::Const || i->op == Op::FConst) continue;
                    if (is_terminator(i->op)) {
                        if (i->op == Op::Br) break;
                        return i;
                    }
                    if (!is_guard_safe(i->op) || guard_code.size() + code.size() >= max_clone) return nullptr;
                    for (Inst* o : i->ops)
                        if (!known(o)) return nullptr;
                    code.push_back(i);
                    map(i, {i, true});
                }
                Inst* t = blk->terminator();
                if (t->op != Op::Br) return nullptr;
                from = blk;
                blk = blk->succs[0];
            }
            return nullptr;
        };
        Inst* term = plan.term = walk(nullptr, g.blocks[0], guard_code, 4);
        if (!term || term->op != Op::CondBr) return false;
        Block* gb = term->block;
        int& fast_side = plan.fast_side;
        Inst*& fast_val = plan.fast_val;
        for (int side = 0; side < 2 && fast_side < 0; ++side) {
            usize saved = plan.vmap.size();
            fast_code.clear();
            Inst* rt = walk(gb, gb->succs[side], fast_code, 4);
            if (rt && rt->op == Op::Ret && (rt->ops.empty() || known(rt->ops[0]))) {
                fast_side = side;
                fast_val = rt->ops.empty() ? nullptr : rt->ops[0];
            } else {
                plan.vmap.resize(saved);
            }
        }
        return fast_side >= 0;
    }
    bool guard_inline(Inst* call, usize max_clone) {
        flush_splices();
        GuardPlan plan;
        if (!plan_guard(call, max_clone, plan)) return false;
        using Mapped = GuardPlan::Mapped;
        Function& g = *call->callee;
        take_flags(g);
        const Vec<Inst*>& guard_code = plan.guard_code;
        const Vec<Inst*>& fast_code = plan.fast_code;
        Inst* term = plan.term;
        int fast_side = plan.fast_side;
        Inst* fast_val = plan.fast_val;
        Block* b = call->block;
        auto pos = find(b->insts, call);
        Block* cont = f_.new_block();
        Block* fast = f_.new_block();
        Block* slow = f_.new_block();
        cont->count = b->count;
        if (f_.profiled && g.profiled && b->count)
            if (f32 m = measured_share(g, term->block, term->block->succs[fast_side]); m >= 0) {
                fast->count = max<u64>(to_count(f64(b->count) * m), 1);
                slow->count = b->count - min(b->count, fast->count);
                slow->cold = slow->count == 0;
            }
        cont->set_insts(Vec<Inst*>(pos + 1, b->insts.end()));
        for (Inst* i : cont->insts) i->block = cont;
        truncate_block(b, pos);
        cont->succs = b->succs;
        b->succs.clear();
        for (Block* sx : cont->succs)
            sx->preds.replace(b, cont);
        Vec<Pair<const Inst*, Inst*>> clones;
        Vec<Inst*> consts;
        auto at = [&](Inst* v) -> Inst* {
            Mapped m = v->op == Op::Const || v->op == Op::FConst ? Mapped{v, true} : plan[v];
            if (!m.own) return m.v;
            if (m.v->op == Op::Const || m.v->op == Op::FConst) {
                Inst* c = f_.new_inst(m.v->op, m.v->ty);
                c->imm = m.v->imm;
                c->block = f_.blocks[0];
                consts.push_back(c);
                return c;
            }
            for (auto [from, to] : clones)
                if (from == m.v) return to;
            return nullptr;
        };
        auto emit_clones = [&](Block* blk, const Vec<Inst*>& code) {
            for (Inst* gi : code) {
                Inst* ni = clone_inst(f_, gi);
                for (Inst* o : gi->ops) ni->ops.push_back(at(o));
                blk->append(ni);
                clones.push_back({gi, ni});
            }
        };
        emit_clones(b, guard_code);
        IRBuilder(f_, b).end(at(term->ops[0]), fast_side == 0 ? fast : slow, fast_side == 0 ? slow : fast);
        fast->preds = {b};
        slow->preds = {b};
        emit_clones(fast, fast_code);
        Inst* fv = fast_val ? at(fast_val) : nullptr;
        f_.blocks[0]->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), consts.rbegin(), consts.rend()); });
        alloca_block_ = nullptr;
        slow->append(call);
        for (Block* x : {fast, slow}) IRBuilder(f_, x).branch(nullptr, cont);
        if (call->ty != Ty::None) {
            Inst* phi = f_.new_inst(Op::Phi, call->ty);
            phi->ops = {fv, call};
            cont->insert_at(0, phi);
            pending_phis_.push_back({call, phi});
        }
        return true;
    }

    void finish() {
        flush_splices();
        if (!pending_phis_.empty()) {
            InstMap<Inst*> phi_of(f_);
            for (auto& [call, phi] : pending_phis_) phi_of[call] = phi;
            for (Inst* i : insts_of(f_))
                map_operands(i, [&](Inst* o) { Inst* phi = phi_of[o]; return phi && phi != i ? phi : o; });
        }
        pending_phis_.clear();
        repl_.apply(f_);
    }

    const Function& f() const { return f_; }
    Block* last_head() const { return last_head_; }
    const Inst* resolved(const Inst* v) const {
        while (usize(v->id) < repl_.to.size() && repl_.to[v->id]) v = repl_.to[v->id];
        return v;
    }

   private:
    Function& f_;
    Block* last_head_ = nullptr;
    Block* alloca_block_ = nullptr;
    usize alloca_end_ = 0;
    usize alloca_end() {
        if (Block* e = f_.blocks[0]; e != alloca_block_) alloca_block_ = e, alloca_end_ = e->count_leading(Op::Alloca);
        return alloca_end_;
    }
    Replacer repl_;
    Vec<Pair<Inst*, Inst*>> pending_phis_;
    struct Splice {
        Inst* call;
        u32 begin, n;
    };
    Vec<Splice> splices_;
    Vec<Inst*> spliced_, spliced_allocas_;

    void take_flags(const Function& g) {
        f_.calls_vec_alloc |= g.calls_vec_alloc, f_.stack_vectors |= g.stack_vectors;
        f_.may_div |= g.may_div;
        f_.constant_p |= g.constant_p;
    }
    static bool is_guard_safe(Op op) { return is_int_alu(op) || op == Op::Mul || op == Op::Select; }
};

}

static bool one_value_case(const Function& f, const Inst* t, const Block* x, bool nonzero) {
    const SwitchCase* only = nullptr;
    for (auto [c, end] = switch_cases(f, t); c != end; ++c)
        if (t->block->succs[c->succ] == x) {
            if (only) return false;
            only = c;
        }
    return only && only->lo == only->hi && !(nonzero && only->lo == 0);
}

static bool decided_entry(const Inst* call, const Inliner& inl) {
    const Block* b = call->block;
    if (b->preds.size() != 1) return false;
    const Inst* t = b->preds[0]->terminator();
    if (t && t->op == Op::Switch) return inl.resolved(t->ops[0])->is_const();
    if (!t || t->op != Op::CondBr) return false;
    const Inst* c = inl.resolved(t->ops[0]);
    return c->ops.size() == 2 && is_int_compare(c->op) && inl.resolved(c->ops[0])->is_const()
        && inl.resolved(c->ops[1])->is_const();
}

static bool is_cold_call(
    const Inst* call, const Inliner& inl, bool in_loop, bool& by_opcode, bool& case_arm) {
    const Block* b = call->block;
    if (b->preds.size() != 1) return false;
    const Block* p = b->preds[0];
    const Inst* t = p->terminator();
    if (t && t->op == Op::Switch) {
        return case_arm = one_value_case(inl.f(), t, b, true);
    }
    if (!t || t->op != Op::CondBr || p->succs[0] == p->succs[1]) return false;
    const Block* other = p->succs[0] == b ? p->succs[1] : p->succs[0];
    const Inst* c = t->ops[0];
    bool on_true = p->succs[0] == b;
    if (in_loop && !call->callee->is_runtime) {
        const Inst* e = inl.resolved(c);
        bool likely = on_true;
        for (int k = 0; k < 4 && (e->op == Op::Ne || e->op == Op::Eq) && e->ops[1]->is_const(0)
                        && is_int_compare(inl.resolved(e->ops[0])->op);
             ++k)
            likely ^= e->op == Op::Eq, e = inl.resolved(e->ops[0]);
        if (((e->op == Op::Ne && likely) || (e->op == Op::Eq && !likely)) && !inl.resolved(e->ops[0])->is_const()
            && !inl.resolved(e->ops[1])->is_const())
            return false;
    }
    if (b->succs.size() == 1 && b->succs[0] == other) {
        usize extra = 0;
        bool simple = true;
        for (const Inst* i : b->insts)
            if (i != call && !is_terminator(i->op) && i->op != Op::Const) {
                if (has_side_effects(i->op)) simple = false;
                ++extra;
            }
        if (simple && extra <= 3) return true;
    }
    if ((c->op == Op::Eq || c->op == Op::Ne) && !call->callee->is_runtime && !inl.resolved(c->ops[0])->is_const()
        && !inl.resolved(c->ops[1])->is_const())
        return false;
    if (c->op == Op::Eq && on_true && c->ops[1]->is_const() && c->ops[1]->imm != 0) {
        auto tests = [&](const Block* x) {
            const Inst* e = x->terminator();
            e = e && e->op == Op::CondBr ? e->ops[0] : nullptr;
            return e && e->op == Op::Eq && e->ops[1]->is_const() && inl.resolved(e->ops[0]) == inl.resolved(c->ops[0]);
        };
        if (tests(other) || (p->preds.size() == 1 && tests(p->preds[0]))) return case_arm = true;
    }
    return by_opcode = (c->op == Op::Eq && !(c->ops[1]->op == Op::Const && c->ops[1]->imm == 0) && on_true)
        || (c->op == Op::Ne && !(c->ops[1]->op == Op::Const && c->ops[1]->imm == 0) && !on_true);
}

static bool decided_entry_arg(const Function& g, const Inst* call) {
    const Inst* t = g.blocks[0]->terminator();
    const Inst* c = t && t->op == Op::CondBr ? t->ops[0] : nullptr;
    if (!c || c->ops.size() != 2 || !is_int_compare(c->op) || c->ops[0]->op != Op::Arg || !c->ops[1]->is_const())
        return false;
    usize k = usize(c->ops[0]->imm);
    return k < call->ops.size() && call->ops[k]->is_const();
}

static u32 selected_size(const Function& g, i64 k) {
    const Block* b = g.blocks[0];
    for (usize steps = 0; steps < g.blocks.size(); ++steps) {
        const Inst* t = b->terminator();
        if (t && t->op == Op::Switch && t->ops[0]->op == Op::Arg && t->ops[0]->imm == g.dispatch_arg) {
            b = b->succs[switch_succ(g, t, k)];
            continue;
        }
        if (!t || t->op != Op::CondBr) break;
        const Inst* c = t->ops[0];
        if (c->ops.size() != 2 || c->ops[0]->op != Op::Arg || c->ops[0]->imm != g.dispatch_arg
            || c->ops[1]->op != Op::Const)
            break;
        if (!is_int_compare(c->op)) return code_size(g);
        bool v = eval_compare(c->op, k, c->ops[1]->imm, true);
        b = b->succs[v ? 0 : 1];
    }
    UnorderedSet<const Block*> seen{b};
    Vec<const Block*> work{b};
    u32 n = 0;
    while (!work.empty()) {
        const Block* x = take_back(work);
        n += u32(x->insts.size());
        for (const Block* s : x->succs)
            if (seen.insert(s).second) work.push_back(s);
    }
    return n;
}

static bool is_strlen(const Function* g) { return g->is_runtime && g->name == "strlen"; }
static i64 literal_length(const Module& m, const Inst* a) {
    if (a->op != Op::StrAddr || a->imm < 0 || usize(a->imm) >= m.strings.size()) return -1;
    const String& t = m.strings[a->imm];
    usize k = 0;
    while (k < t.size() && t[k] != 0) ++k;
    return i64(k);
}

struct ArgBytes {
    usize arg = 0;
    u64 known = 0;
    u8 bytes[64] = {};
};
using ArgMem = SmallVec<ArgBytes, 2>;
static ArgMem constant_arg_bytes(const Inst* call) {
    ArgMem r;
    for (usize a = 0; a < call->ops.size(); ++a) {
        const Inst* l = call->ops[a];
        if (l->op != Op::Alloca || l->imm <= 0 || l->imm > 64) continue;
        ArgBytes x{a};
        u64 seen = 0;
        const Vec<Inst*>& in = call->block->insts;
        for (usize j = usize(find(in, call) - in.begin()); j-- > 0;) {
            const Inst* s = in[j];
            if (!has_side_effects(s->op)) continue;
            if (s->op != Op::Store) break;
            const Inst* base = local_base(s->ops[0]);
            if (base != l) {
                if (local_base(s->ops[0])) continue;
                break;
            }
            i64 off = s->ops[0] == l ? 0 : s->ops[0]->ops[1]->imm;
            u32 w = ty_size(s->mem);
            if (off < 0 || w == 0 || w > 8 || u64(off) + w > u64(l->imm)) break;
            for (u32 k = 0; k < w; ++k) {
                u64 bit = u64{1} << (u64(off) + k);
                if (!(seen & bit) && s->ops[1]->op == Op::Const)
                    x.known |= bit, x.bytes[off + k] = u8(u64(s->ops[1]->imm) >> (8 * k));
                seen |= bit;
            }
        }
        if (x.known) r.push_back(x);
    }
    return r;
}
struct ArgReads {
    const ArgMem* mem = nullptr;
    InstMap<i32> from;
    InstMap<i32> off;
    InstMap<u8> entry_only;
};
static bool read_only_uses(const Function& g, const Inst* p, const Inst* copy) {
    for (const Block* b : g.blocks)
        for (const Inst* i : b->insts)
            for (usize k = 0; k < i->ops.size(); ++k) {
                if (i->ops[k] != p) continue;
                if (i->op == Op::Load && k == 0) continue;
                if (i == copy) continue;
                if (i->op == Op::MemCopy && k == 1 && p->op == Op::Arg) continue;
                if (i->op == Op::Add && k == 0 && i->ops[1]->is_const() && read_only_uses(g, i, nullptr)) continue;
                return false;
            }
    return true;
}
static void find_arg_reads(const Function& g, const Inst* call, ArgReads& r) {
    r.from = InstMap<i32>(g), r.off = InstMap<i32>(g), r.entry_only = InstMap<u8>(g);
    auto mark = [&](const Inst* p, i32 e, bool entry) {
        r.from[p] = e + 1, r.entry_only[p] = entry;
        for (const Block* b : g.blocks)
            for (const Inst* i : b->insts)
                if (i->op == Op::Add && i->ops[0] == p && i->ops[1]->is_const() && i->ops[1]->imm >= 0
                    && i->ops[1]->imm < 64)
                    r.from[i] = e + 1, r.off[i] = i32(i->ops[1]->imm), r.entry_only[i] = entry;
    };
    for (usize e = 0; e < r.mem->size(); ++e) {
        const Inst* arg = nullptr;
        for (const Inst* i : g.blocks[0]->insts)
            if (i->op == Op::Arg && usize(i->imm) == (*r.mem)[e].arg && i->ty == ptr_ty) arg = i;
        if (!arg || arg->imm >= i64(call->ops.size()) || !read_only_uses(g, arg, nullptr)) continue;
        mark(arg, i32(e), true);
        for (const Inst* i : g.blocks[0]->insts) {
            if (!has_side_effects(i->op)) continue;
            if (i->op == Op::MemCopy && i->ops[1] == arg && i->ops[0]->op == Op::Alloca && i->imm > 0
                && i->imm <= i->ops[0]->imm && read_only_uses(g, i->ops[0], i))
                mark(i->ops[0], i32(e), false);
            break;
        }
    }
}

static u32 specialized_size(
    const Module& m, const Function& g, const Inst* call, u32 limit, bool* loops, bool* ranged = nullptr,
    const ArgReads* reads = nullptr, BlockMap<u8>* reach = nullptr, InstMap<u8>* folded = nullptr
) {
    InstMap<i64> val(g);
    InstMap<u8> known_own;
    if (!folded) known_own = InstMap<u8>(g);
    InstMap<u8>& known = folded ? (*folded = InstMap<u8>(g)) : known_own;
    BlockMap<u8> state(g);
    if (reach) *reach = BlockMap<u8>(g);
    bool entry_clean = true;
    InstMap<u64> umax(g, ~u64{0});
    struct Visit {
        const Block* b;
        usize next, taken;
    };
    Vec<Visit> path;
    u32 n = 0;
    bool nr_fn = never_returns(&g);
    for (const Block* b = g.blocks[0]; b && n <= limit;) {
        state[b] = 1;
        u32 nb = 0;
        bool noreturn = false;
        const Inst* decided = nullptr;
        for (const Inst* i : b->insts) {
            auto set = [&](i64 v) { val[i] = wrap_to(i->ty, v), known[i] = 1; };
            bool all = !i->ops.empty();
            for (const Inst* o : i->ops) all &= o->op == Op::Const || known[o];
            auto at = [&](usize k) { return i->ops[k]->op == Op::Const ? i->ops[k]->imm : val[i->ops[k]]; };
            switch (i->op) {
                case Op::Const:
                case Op::FConst:
                case Op::Alloca:
                case Op::Phi: continue;
                case Op::Arg:
                    if (usize(i->imm) < call->ops.size() && call->ops[i->imm]->op == Op::Const)
                        set(call->ops[i->imm]->imm);
                    else if (usize(i->imm) < call->ops.size() && i->ty == call->ops[i->imm]->ty)
                        umax[i] = known_umax(call->ops[i->imm]);
                    continue;
                case Op::Call:
                    if (is_strlen(i->callee) && i->ops.size() == 1 && i->ops[0]->op == Op::Arg
                        && usize(i->ops[0]->imm) < call->ops.size()) {
                        if (i64 len = literal_length(m, call->ops[i->ops[0]->imm]); len >= 0) {
                            set(len);
                            continue;
                        }
                    }
                    noreturn |= is_noreturn_call(i), nb += u32(i->ops.size());
                    break;
                case Op::Syscall:
                    if (pins_frame(i)) return limit + 1;
                    break;
                case Op::Load:
                    if (const Inst* p = i->ops[0]; reads && reads->from[p] && (entry_clean || !reads->entry_only[p])
                        && (i->ty == Ty::I32 || i->ty == Ty::I64)) {
                        const ArgBytes& x = (*reads->mem)[usize(reads->from[p] - 1)];
                        u32 w = ty_size(i->mem), o = u32(reads->off[p]);
                        u64 need = w >= 1 && w <= 8 && o + w <= 64 ? (~u64{0} >> (64 - w)) << o : 0;
                        if (need && (x.known & need) == need) {
                            u64 v = 0;
                            for (u32 k = 0; k < w; ++k) v |= u64{x.bytes[o + k]} << (8 * k);
                            i64 r = i64(v);
                            if (w < 8 && i->mem_signed) r = i64(v << (64 - 8 * w)) >> (64 - 8 * w);
                            set(r);
                            continue;
                        }
                    }
                    break;
                case Op::CondBr:
                    if (all) decided = i;
                    break;
                case Op::Switch:
                    if (all) decided = i;
                    else nb += switch_tree_size(g, i) - 1;
                    break;
                case Op::Select:
                    if (known[i->ops[0]] || i->ops[0]->op == Op::Const) {
                        const Inst* o = i->ops[at(0) ? 1 : 2];
                        if (o->op == Op::Const || known[o]) {
                            set(o->op == Op::Const ? o->imm : val[o]);
                            continue;
                        }
                    }
                    break;
                case Op::SExt:
                case Op::ZExt:
                case Op::Trunc:
                case Op::SExt8:
                case Op::ZExt8:
                case Op::SExt16:
                case Op::ZExt16:
                    if (i->op == Op::ZExt && !all) umax[i] = umax[i->ops[0]] & 0xFFFFFFFFu;
                    if (!all) break;
                    set(fold_int_unary(i->op, at(0)));
                    continue;
                default: {
                    if (!all && is_int_compare(i->op) && i->ops[1]->op == Op::Const && !known[i->ops[0]]
                        && (i->ops[0]->ty == Ty::I32 || i->ops[0]->ty == Ty::I64)) {
                        u64 m = umax[i->ops[0]];
                        bool wide = i->ops[0]->ty == Ty::I64;
                        int r = m < (wide ? ~u64{0} : 0xFFFFFFFFu) ? compare_in_range(i->op, m, i->ops[1]->imm, wide) : -1;
                        if (r >= 0) {
                            set(r);
                            if (ranged) *ranged = true;
                            continue;
                        }
                    }
                    if (!all || i->ops.size() != 2 || i->ops[0]->ty == Ty::F64 || i->ops[0]->ty == Ty::F32) break;
                    if (i64 r; fold_int_binary(i->op, at(0), at(1), i->ops[0]->ty == Ty::I64, r)) {
                        set(r);
                        continue;
                    }
                    break;
                }
            }
            entry_clean &= !has_side_effects(i->op);
            ++nb;
        }
        entry_clean = false;
        n += noreturn && !nr_fn ? 2 : nb;
        usize taken = ~usize{0};
        if (decided) {
            const Inst* x = decided->ops[0];
            i64 v = x->op == Op::Const ? x->imm : val[x];
            taken = decided->op == Op::Switch ? switch_succ(g, decided, v) : v ? 0 : 1;
        }
        if (reach) (*reach)[b] = u8(taken < 254 ? taken + 1 : 255);
        path.push_back({b, 0, taken});
        b = nullptr;
        while (!b && !path.empty()) {
            Visit& v = path.back();
            if (v.next >= v.b->succs.size()) {
                state[v.b] = 2;
                path.pop_back();
                continue;
            }
            usize k = v.next++;
            if (v.taken != ~usize{0} && k != v.taken) continue;
            const Block* x = v.b->succs[k];
            u8 st = state[x];
            *loops |= st == 1;
            if (!st) b = x;
        }
    }
    return n;
}

static bool makes_non_cold_call(const Function& g) {
    return any_inst(g, [](const Inst* i) {
        return i->op == Op::Call && !never_returns(i->callee) && !(i->callee->attrs & FnAttr::Cold);
    });
}
static bool unlikely_edge(const Function& f, const Block* p, const Block* x) {
    const Inst* t = p->terminator();
    if (t && t->op == Op::Switch) return one_value_case(f, t, x, false);
    if (!t || t->op != Op::CondBr || p->succs.size() != 2 || p->succs[0] == p->succs[1]) return false;
    const Inst* c = t->ops[0];
    if ((c->op != Op::Eq && c->op != Op::Ne) || !(c->ops[0]->is_const() || c->ops[1]->is_const())) return false;
    return x == p->succs[c->op == Op::Eq ? 0 : 1];
}
static bool every_iteration(const Function& f, const Block* cb, bool likely) {
    auto edge = [&](const Block* p, const Block* x) { return !likely || !unlikely_edge(f, p, x); };
    LocalDominators ld{f};
    ld.compute(edge);
    auto& idom = ld.idom;
    auto& order = ld.order;
    u32 c = ld.rpo(cb);
    if (c == ~0u) return false;
    auto dom = [&](u32 a, u32 b) { return ld.dom(a, b); };
    usize best = ~usize{0};
    Vec<u32> best_latches, latches;
    Vec<u32> body(order.size(), 0), work;
    u32 turn = 0;
    Vec<u32> headers;
    for (u32 h = c; h != 0; h = idom[h]) headers.push_back(h);
    headers.push_back(0);
    reverse(headers);
    for (u32 h : headers) {
        latches.clear();
        for (u32 j = ld.pfirst[h]; j < ld.pfirst[h + 1]; ++j)
            if (dom(h, ld.pred[j])) latches.push_back(ld.pred[j]);
        if (latches.empty()) continue;
        usize size = 0;
        auto insert = [&](u32 y) { return body[y] != turn && (body[y] = turn, ++size); };
        ++turn;
        insert(h);
        work.clear();
        for (u32 l : latches)
            if (insert(l)) work.push_back(l);
        while (!work.empty()) {
            u32 x = take_back(work);
            for (u32 j = ld.pfirst[x]; j < ld.pfirst[x + 1]; ++j)
                if (insert(ld.pred[j])) work.push_back(ld.pred[j]);
        }
        if (body[c] == turn && size < best) best = size, best_latches = latches;
    }
    if (best_latches.empty()) return false;
    for (u32 l : best_latches)
        if (!dom(c, l)) return false;
    return true;
}
static bool on_cycle(const Function& f, const Block* cb) {
    BlockMap<u8> seen(f);
    Vec<const Block*> work(cb->succs.begin(), cb->succs.end());
    while (!work.empty()) {
        const Block* b = take_back(work);
        usize x = usize(b->id);
        if (b == cb || x >= seen.size() || f.blocks[x] != b) return true;
        if (!seen[x]) seen[x] = 1, work.insert(work.end(), b->succs.begin(), b->succs.end());
    }
    return false;
}
static bool runs_every_iteration(const Function& f, const Block* cb) {
    bool off = !on_cycle(f, cb);
    if (off && !verify_memos()) return false;
    bool r = every_iteration(f, cb, true) || every_iteration(f, cb, false);
    if (off && r) fatal("internal: runs_every_iteration in {}: true off every cycle", f.name);
    return r;
}
static i64 constant_trips(const Block* cb, const Block*& exit) {
    const Block* h = cb;
    auto latch = [&](const Block* p) { return dominates(h, p); };
    while (h && !(h->loop_depth == cb->loop_depth && any_of(h->preds, latch)))
        h = h->idom == h ? nullptr : h->idom;
    auto offset = [](const Inst* v, const Inst*& base) -> i64 {
        if (v->is_const()) return base = nullptr, v->imm;
        base = local_base(v);
        return base && v != base ? v->ops[1]->imm : 0;
    };
    auto exit_trips = [&](const Block* x) -> i64 {
        const Inst* t = x->terminator();
        if (!t || t->op != Op::CondBr || t->ops[0]->op < Op::Eq || t->ops[0]->op > Op::Uge) return 0;
        for (int s = 0; s < 2; ++s) {
            const Inst* v = t->ops[0]->ops[s];
            const Inst* p = v->op == Op::Add && v->ops[0]->op == Op::Phi ? v->ops[0] : v;
            if (p->op != Op::Phi || p->block != h || p->ops.size() != 2) continue;
            int in = latch(h->preds[0]) ? 1 : 0;
            const Inst* step = p->ops[1 - in];
            if (latch(h->preds[in]) || step->op != Op::Add || step->ops[0] != p || !step->ops[1]->is_const()
                || step->ops[1]->imm == 0)
                continue;
            const Inst *b0 = nullptr, *b1 = nullptr;
            i64 from = offset(p->ops[in], b0), to = offset(t->ops[0]->ops[1 - s], b1), d = step->ops[1]->imm, n = 0;
            if (b0 != b1 || (!b0 && !p->ops[in]->is_const()) || (!b1 && !t->ops[0]->ops[1 - s]->is_const())
                || __builtin_sub_overflow(to, from, &n) || (d == -1 && n == INT64_MIN) || n % d)
                continue;
            for (const Block* o : x->succs)
                if (o->loop_depth < cb->loop_depth) exit = o;
            return max<i64>(n / d, 0);
        }
        return 0;
    };
    if (!h) return 0;
    i64 n = exit_trips(h);
    for (const Block* p : h->preds)
        if (!n && latch(p)) n = exit_trips(p);
    return n;
}
static Vec<u8> cycle_blocks(const Function& g) {
    usize n = g.blocks.size();
    Vec<u8> cyc(n, 0), seen(n);
    Vec<const Block*> work;
    for (usize k = 0; k < n; ++k) {
        std::fill(seen.begin(), seen.end(), 0);
        work.assign(g.blocks[k]->succs.begin(), g.blocks[k]->succs.end());
        while (!work.empty() && !cyc[k]) {
            const Block* b = take_back(work);
            usize x = usize(b->id);
            if (x == k) cyc[k] = 1;
            else if (!seen[x]) seen[x] = 1, work.insert(work.end(), b->succs.begin(), b->succs.end());
        }
    }
    return cyc;
}
static u32 live_across(
    const Function& f, const Inst* c, const BlockMap<u8>* reach = nullptr, const InstMap<u8>* folded = nullptr
) {
    constexpr u32 none = ~0u;
    InstMap<u32> num(f, none);
    u32 n_vals = 0;
    for (const Inst* i : insts_of(f))
        if (i->op != Op::Const && i->op != Op::FConst && i->op != Op::Alloca && i->op != Op::GlobalAddr
            && i->op != Op::StrAddr && i->ty != Ty::None && !(folded && (*folded)[i]))
            num[i] = n_vals++;
    usize words = (n_vals + 63) / 64;
    if (!words) return 0;
    UnorderedMap<const Block*, usize> bi;
    for (usize k = 0; k < f.blocks.size(); ++k) bi[f.blocks[k]] = k;
    Vec<u64> live_in(f.blocks.size() * words, 0), live_out(f.blocks.size() * words, 0), cur(words);
    auto set = [&](u64* bits, const Inst* v) {
        if (u32 x = num[v]; x != none) bits[x / 64] |= u64{1} << (x % 64);
    };
    auto clear = [&](u64* bits, const Inst* v) {
        if (u32 x = num[v]; x != none) bits[x / 64] &= ~(u64{1} << (x % 64));
    };
    auto walk = [&](const Block* b, const Inst* stop) {
        usize k = bi[b];
        std::copy_n(&live_out[k * words], words, cur.data());
        for (usize j = b->insts.size(); j-- > 0;) {
            const Inst* i = b->insts[j];
            if (i == stop) return;
            clear(cur.data(), i);
            if (i->op == Op::Phi) continue;
            for (const Inst* o : i->ops) set(cur.data(), o);
        }
    };
    for (bool changed = true; changed;) {
        changed = false;
        for (usize k = f.blocks.size(); k-- > 0;) {
            const Block* b = f.blocks[k];
            if (reach && !(*reach)[b]) continue;
            u64* out = &live_out[k * words];
            for (usize j = 0; j < b->succs.size(); ++j) {
                const Block* s = b->succs[j];
                if (reach && (!(*reach)[s] || ((*reach)[b] != 255 && j + 1 != (*reach)[b]))) continue;
                usize sk = bi[s];
                for (usize w = 0; w < words; ++w) {
                    u64 n = out[w] | live_in[sk * words + w];
                    changed |= n != out[w];
                    out[w] = n;
                }
                usize p = pred_index(s, b);
                for (const Inst* i : s->phis()) {
                    if (p < i->ops.size()) {
                        if (u32 x = num[i->ops[p]]; x != none) {
                            u64& w = out[x / 64];
                            u64 n = w | (u64{1} << (x % 64));
                            changed |= n != w;
                            w = n;
                        }
                    }
                }
            }
            walk(b, nullptr);
            std::copy_n(cur.data(), words, &live_in[k * words]);
        }
    }
    if (!c) {
        Vec<u8> cyc = cycle_blocks(f);
        u32 most = 0;
        for (usize k = 0; k < f.blocks.size(); ++k)
            if (cyc[k]) {
                u32 n = 0;
                for (usize w = 0; w < words; ++w) n += u32(std::popcount(live_in[k * words + w]));
                most = max(most, n);
            }
        return most;
    }
    walk(c->block, c);
    clear(cur.data(), c);
    u32 n = 0;
    for (u64 w : cur) n += u32(std::popcount(w));
    return n;
}

static u64 branch_params(const Function& f) {
    InstMap<u64> mask(f);
    u64 out = 0;
    InstMap<u8> done(f);
    bool fwd = false;
    for (int round = 0; round < 1 + fwd; ++round)
        for (Block* b : f.blocks)
            for (Inst* i : b->insts) {
                auto at = [&](const Inst* o) {
                    fwd |= !done[o];
                    return mask[o];
                };
                switch (i->op) {
                    case Op::Arg:
                        if (i->imm >= 0 && i->imm < 64) mask[i] = u64{1} << i->imm;
                        break;
                    case Op::CondBr:
                    case Op::Switch:
                    case Op::Select: out |= at(i->ops[0]); break;
                    case Op::Call:
                        if (is_strlen(i->callee) && i->ops.size() == 1) mask[i] |= at(i->ops[0]);
                        break;
                    case Op::Load:
                    case Op::Store:
                    case Op::Phi:
                    case Op::MemCopy: break;
                    default:
                        for (Inst* o : i->ops) mask[i] |= at(o);
                }
                done[i] = 1;
            }
    return out;
}

static u64 loop_bound_params(const Function& f) {
    InstMap<u64> mask(f);
    auto phi_based = [](const Inst* x) {
        if (x->op == Op::Add && x->ops[1]->is_const()) x = x->ops[0];
        if (x->op == Op::SExt || x->op == Op::ZExt) x = x->ops[0];
        return x->op == Op::Phi;
    };
    u64 out = 0;
    for (Inst* i : insts_of(f)) {
        if (i->op == Op::Arg && i->imm >= 0 && i->imm < 64) mask[i] = u64{1} << i->imm;
        else if (i->op == Op::SExt || i->op == Op::ZExt || i->op == Op::Trunc) mask[i] = mask[i->ops[0]];
        else if (is_int_compare(i->op) && i->ops.size() == 2) {
            if (phi_based(i->ops[1])) out |= mask[i->ops[0]];
            if (phi_based(i->ops[0])) out |= mask[i->ops[1]];
        }
    }
    return out;
}

namespace {
bool inline_notes_on = false;
Mutex inline_notes_mu;
Vec<InlineNote> inline_notes;
bool target_mismatch(const Function& g, const Function& f) {
    if (!g.raises_isa) return false;
    return !f.raises_isa || !g.target_isa || !f.target_isa || (g.target_isa & ~f.target_isa) != 0;
}
}
void collect_inline_notes(bool on) { inline_notes_on = on; }
Vec<InlineNote> take_inline_notes() {
    Guard lock(inline_notes_mu);
    return std::move(inline_notes);
}

u8 scan_calls(const Function& f, Vec<Function*>& callees, u8& vector_insts) {
    bool vec = false;
    u8 lower = 0;
    for (const Inst* i : insts_of(f)) {
        if (i->op == Op::Call) {
            callees.push_back(i->callee);
            if (i->callee->is_runtime) {
                const String& n = i->callee->name;
                if (i->ops.size() == 3 && (n == "memcpy" || n == "memset" || n == "memmove")) {
                    if (i->ops[2]->is_const()) lower |= scan_mem_calls;
                    else if (i->ops[2]->op == Op::Load) lower |= scan_mem_size_load;
                } else if (i->ops.size() == 2 && n[0] == 'p' && n.starts_with("pow")) {
                    lower |= scan_mem_calls;
                } else if (n.starts_with("__builtin_"))
                    lower |= scan_bit_calls;
            }
        }
        vec |= is_ivec_ty(i->ty) || is_ivec_ty(i->mem);
    }
    vector_insts = vec;
    return lower;
}

static bool zmm_inst(const Inst* i) {
    if (!target_has_x86_vector_ops) return false;
    return i->ty == Ty::V512 || i->mem == Ty::V512
        || (i->op == Op::VMem && i->ops.size() > 1 && !is_vec_ty(i->ops[1]->ty))
        || (i->op == Op::VOp && x86_vop_is_evex(i->imm));
}
template <bool Uses>
static void list_calls_impl(Function& f, usize n) {
    f.calls.clear();
    bool vec = false, zmm = false, names_global = false;
    GlobalUses u;
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            Op op = i->op;
            if (op == Op::Call) f.calls.push_back(i);
            else if constexpr (Uses) {
                if (op == Op::GlobalAddr) names_global = true;
                else if (op == Op::Load && fold_candidate(i)) u.loads.push_back({b, i});
            }
            bool wide = is_ivec_ty(i->ty) || is_ivec_ty(i->mem);
            if (wide || op == Op::VMem || op == Op::VOp) vec |= wide, zmm |= zmm_inst(i);
        }
    f.wide_insts = u8((vec ? wide_vector : 0) | (zmm ? wide_zmm : 0));
    if constexpr (Uses) {
        if (names_global) finish_global_uses(f, n, u);
        f.global_uses = std::move(u);
    }
}
void list_calls(Function& f) { list_calls_impl<false>(f, 0); }
void list_calls_and_global_uses(Function& f, usize n) { list_calls_impl<true>(f, n); }
void check_calls([[maybe_unused]] const Function& f) {
#ifdef FTL_CHECKED
    usize k = 0;
    for (const Inst* i : insts_of(f))
        if (i->op == Op::Call && (k == f.calls.size() || f.calls[k++] != i))
            fatal("internal: {}: its list of calls is stale", f.name);
    if (k != f.calls.size()) fatal("internal: {}: its list of calls is stale", f.name);
#endif
}
static void check_wide_insts([[maybe_unused]] const Function& f) {
#ifdef FTL_CHECKED
    bool vec = false, zmm = false;
    for (const Inst* i : insts_of(f)) vec |= is_ivec_ty(i->ty) || is_ivec_ty(i->mem), zmm |= zmm_inst(i);
    if (f.wide_insts != u8((vec ? wide_vector : 0) | (zmm ? wide_zmm : 0)))
        fatal("internal: {}: its wide_insts is stale", f.name);
#endif
}

static void mark_reachable(Module& m, const Vec<Vec<Function*>>& callees, const FuncPositions* known_pos = nullptr);
void inline_call_sites(Function& f, const Vec<Inst*>& calls) {
    Inliner inl(f);
    for (Inst* c : calls) inl.inline_call(c);
    inl.finish();
}
bool splice_into_coroutine(const Function& g) {
    if (g.blocks.empty() || g.naked_asm || g.undefined || !straight(g) || is_backend_builtin(g) || !may_copy_body(g))
        return false;
    for (const Inst* i : g.blocks[0]->insts)
        if (i->op == Op::Syscall && pins_frame(i)) return false;
    return true;
}

static bool entered(const Function& f) {
    return any_of(f.blocks, [](const Block* b) { return b->count != 0; });
}
static u32 busy_size(const Function& g, u32 size) {
    if (!g.profiled || !g.blocks[0]->count) return size;
    u64 busy = 0, all = 0;
    for (const Block* b : g.blocks) {
        all += b->insts.size();
        if (b->count >= g.blocks[0]->count / 64 && (b->count || !b->cold)) busy += b->insts.size();
    }
    return u32(size * busy / max<u64>(all, 1));
}
static Pair<u64, u64> profile_thresholds(const Module& m) {
    constexpr usize steps = 4;
    f64 spent[64 * steps] = {}, total = 0;
    auto bucket = [](u64 n) {
        usize w = usize(std::bit_width(n));
        return w <= 3 ? usize(n) : (w - 1) * steps + usize(n >> (w - 3) & 3) - 4;
    };
    auto floor_of = [](usize k) { return k < 8 ? u64(k) : (u64{4} + k % steps) << (k / steps - 1); };
    for (const Function* f : m.funcs)
        if (f->profiled)
            for (const Block* b : f->blocks)
                if (b->count) {
                    f64 n = f64(b->count) * f64(b->insts.size());
                    spent[bucket(b->count)] += n, total += n;
                }
    if (total == 0) return {~u64{0}, 0};
    u64 hot = ~u64{0}, cold = 0;
    f64 sum = 0;
    for (usize k = std::size(spent); k-- > 1;) {
        if (sum < total * 0.99) hot = floor_of(k);
        if (sum < total * 0.9999) cold = floor_of(k);
        sum += spent[k];
    }
    return {hot, cold};
}

bool inline_calls(Module& m, bool vector_only, CallScan* scan) {
    constexpr u32 always_inline_cost = 12;
    constexpr u32 cold_inline_cost = 32;
    constexpr u32 inline_limit = 60;
    constexpr u32 hinted_limit = 120;
    constexpr u32 template_limit = 100;
    constexpr u32 single_site_limit = 400;
    constexpr u32 single_site_loop_limit = 1200;
    constexpr u32 loop_callee_live_limit = 14;
    constexpr u32 loop_callee_pressure_limit = 18;
    constexpr u32 caller_cap = 4000;
    constexpr u32 loop_caller_cap = caller_cap * 2;
    constexpr u32 flat_limit = 2000;
    constexpr u32 self_inline_limit = 110;
    constexpr int self_inline_rounds = 4;
    constexpr int self_inline_rounds_any = 2;
    constexpr u32 self_inline_grown = 64;
    constexpr u32 self_inline_grown_one = 128;
    constexpr usize guard_clone = 6;
    constexpr u32 const_arg_inline_limit = 2000;
    constexpr u32 folded_limit = 70;
    constexpr u32 cold_folded_limit = 50;
    constexpr u32 folded_loop_limit = 100;
    auto constant_args = [](const Inst* c) {
        u64 k = 0;
        for (usize a = 0; a < c->ops.size() && a < 64; ++a)
            if (c->ops[a]->op == Op::Const || c->ops[a]->op == Op::StrAddr) k |= u64{1} << a;
        return k;
    };
    auto ranged_args = [&](const Inst* c) {
        u64 k = constant_args(c);
        for (usize a = 0; a < c->ops.size() && a < 64; ++a)
            if (Ty t = c->ops[a]->ty; (t == Ty::I32 || t == Ty::I64) && c->ops[a]->op != Op::Const
                && known_umax(c->ops[a]) < (t == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu))
                k |= u64{1} << a;
        return k;
    };
    constexpr u32 vector_limit = 600;
    constexpr u32 loop_hinted_limit = 200;
    constexpr u32 few_trips_limit = 300;
    constexpr i64 few_trips = 4;
    constexpr u32 float_leaf_loop_limit = 100;
    constexpr u32 loop_plain_limit = 100;
    constexpr u32 two_site_loop_limit = 250;
    constexpr u32 two_site_caller_cap = 1250;
    constexpr u32 local_array_loop_limit = 1300;
    constexpr u32 local_array_caller_cap = 120;
    constexpr u32 member_loop_limit = 120;
    constexpr i64 member_sites = 24;
    constexpr u32 member_few_limit = 150;
    constexpr i64 member_few_sites = 4;
    constexpr u32 local_copies = 2;
    constexpr u32 always_attr_limit = 6000;
    constexpr u32 always_attr_caller_cap = 25 * caller_cap;
    constexpr u32 ai_wrapper_limit = 250;
    constexpr i64 scc_sites = 6;
    constexpr usize split_scc = 1536;
    constexpr u32 scc_loop_cap = 1000;
    constexpr u32 scc_always_limit = 32, scc_wrapper_budget = 16;
    constexpr u32 scc_wrapper_limit = 12;
    constexpr u64 frame_limit = 65536, recursive_frame_limit = 1024, small_frame = 128;
    constexpr u32 hot_limit = 300, hot_scc_limit = 120, hot_small = 40, hot_shared_limit = 120, hot_total_limit = 800;
    constexpr u32 hot_caller_cap = 2 * caller_cap, hot_small_caller_cap = 6 * caller_cap;
    constexpr usize hot_scc_depth = 4;
    const auto [hot_count, cold_count] = m.profiled ? profile_thresholds(m) : Pair<u64, u64>{~u64{0}, 0};
    struct HotSites {
        const Module& m;
        const Function& f;
        const Vec<u8>& recursive;
        const Vec<u32>& size_of;
        const UnorderedMap<const Function*, u32>& member_pos;
        u32 n;
        usize scc_size;
        u64 hot_count, cold_count;
        bool vector_only, idle;
        UnorderedMap<const Inst*, SmallVec<const Function*, 4>> chain;
        usize id(const Function* g) const { return min(g->inline_id, n); }
        bool hot(const Inst* c) const { return c->block->count >= hot_count; }
        bool shared(const Inst* i) const {
            const Function* g = i->callee;
            return !vector_only && !m.optimize_size && hot(i) && shared_edge(i) && !recursive[id(g)]
                && !(scc_size > 1 && member_pos.contains(g)) && size_of[id(g)] <= hot_total_limit
                && busy_size(*g, size_of[id(g)]) <= hot_shared_limit
                && !any_inst(*g, [](const Inst* x) { return x->op == Op::Syscall && pins_frame(x); });
        }
        bool fits(const Inst* c, u32 gs, u32 limit, u32 size) const {
            if (!hot(c) || gs > hot_total_limit || m.optimize_size) return false;
            u32 run = busy_size(*c->callee, gs);
            return size < (run <= hot_small ? hot_small_caller_cap : run <= limit ? hot_caller_cap : 0);
        }
        bool unrolls_no_cycle(const Inst* c, const Function* g) const {
            auto it = chain.find(c);
            return it != chain.end() && it->second.size() < hot_scc_depth && !contains(it->second, g);
        }
        void extend_chain(const Inst* c, const Function* g, const Inst* i) {
            SmallVec<const Function*, 4> to;
            if (auto it = chain.find(c); it != chain.end())
                for (const Function* x : it->second) to.push_back(x);
            to.push_back(g);
            chain[i] = to;
        }
        bool measured_cold(const Inst* c) const {
            return idle || c->block->count ? c->block->count < cold_count : c->block->cold;
        }
    };
    auto zmm_code = [&](const Function* g) {
        if (g->avx512_target) return true;
        for (Inst* i : insts_of(*g))
            if (zmm_inst(i)) return true;
        return false;
    };
    Atomic<bool> any_zmm = m.avx512 || scan;
    auto has_vector_insts = [&](const Function* g) {
        bool vec = false, z = g->avx512_target;
        for (Inst* i : insts_of(*g)) vec |= is_ivec_ty(i->ty) || is_ivec_ty(i->mem), z |= zmm_inst(i);
        if (z) any_zmm.store(true, std::memory_order_relaxed);
        return vec;
    };
    Vec<u8> vector_insts;
    if (scan) {
        vector_insts = std::move(scan->vector_insts);
    } else {
        vector_insts.assign(m.funcs.size(), 0);
        for (usize k = 0; k < m.funcs.size(); ++k) {
            const Function& f = *m.funcs[k];
            check_wide_insts(f);
            vector_insts[k] = f.wide_insts & wide_vector;
            if (f.avx512_target || (f.wide_insts & wide_zmm)) any_zmm = true;
        }
    }
    UnorderedSet<const Function*> forced_set;
    Atomic<bool> vector_inlined = false;
    if (vector_only) {
        UnorderedMap<const Function*, i64> spliced;
        auto spliced_size = [&](const Function& g) -> i64 {
            if (g.blocks.size() != 1 || g.blocks[0]->insts.empty() || g.blocks[0]->insts.back()->op != Op::Ret) return -1;
            i64 n = 0;
            for (const Inst* i : g.blocks[0]->insts) {
                if (i->op == Op::Syscall || (is_terminator(i->op) && i != g.blocks[0]->insts.back())) return -1;
                if (i->op != Op::Call) ++n;
                else if (auto it = spliced.find(i->callee); it != spliced.end()) n += it->second;
                else return -1;
            }
            return n;
        };
        auto qualifies = [&](usize k) {
            const Function* g = m.funcs[k];
            return !vector_insts[k] && !(g->attrs & FnAttr::NoInline) && !g->blocks.empty() && !forced_set.contains(g);
        };
        bool program_vectors = false;
        for (usize k = 0; k < m.funcs.size(); ++k) {
            Function* g = m.funcs[k];
            g->o0_vector = vector_insts[k];
            program_vectors |= vector_insts[k] && (!g->is_runtime || g->declared_inline);
            if (!qualifies(k)) continue;
            i64 n = g->is_runtime && straight(*g) ? spliced_size(*g) : -1;
            if (g->is_runtime ? n >= 0 && n <= 24 : g->always_inline && (straight(*g) || small_o0(*g))) {
                forced_set.insert(g);
                if (g->is_runtime) spliced[g] = n;
            }
        }
        for (int round = 0; round < 2; ++round)
            for (usize k = 0; k < m.funcs.size(); ++k)
                if (Function* g = m.funcs[k]; g->is_runtime && qualifies(k))
                    if (i64 n = spliced_size(*g); n >= 0 && n <= 64) forced_set.insert(g), spliced[g] = n;
        if (!program_vectors && forced_set.empty()) return false;
    }
    auto forced = [&](const Function* g) { return forced_set.contains(g); };
    CallLists calls = scan ? CallLists(m, std::move(scan->callees)) : CallLists(m);
    Vec<u8> keep;
    if (vector_only) {
        usize nf = m.funcs.size();
        Vec<u32> start(nf + 1, 0);
        bool outside = false;
        for (usize k = 0; k < nf && !outside; ++k)
            for (Function* g : calls.of_listed(k))
                if (u32 p = calls.position(g); p == ~u32{0}) outside = true;
                else ++start[p];
        if (!outside) {
            for (usize p = 0; p < nf; ++p) start[p + 1] += start[p];
            Vec<u32> caller(start[nf]);
            for (usize k = nf; k-- > 0;)
                for (Function* g : calls.of_listed(k)) caller[--start[calls.position(g)]] = u32(k);
            keep.assign(nf, 0);
            Vec<u32> work;
            for (usize k = 0; k < nf; ++k)
                if (vector_insts[k] && !(m.funcs[k]->is_runtime && !m.funcs[k]->declared_inline))
                    keep[k] = 1, work.push_back(u32(k));
            while (!work.empty()) {
                u32 p = take_back(work);
                for (u32 e = start[p]; e < start[p + 1]; ++e)
                    if (!keep[caller[e]]) keep[caller[e]] = 1, work.push_back(caller[e]);
            }
            for (usize k = 0; k < nf; ++k)
                if (forced(m.funcs[k])) {
                    keep[k] = 1;
                    for (u32 e = start[k]; e < start[k + 1]; ++e) keep[caller[e]] = 1;
                }
        }
    }
    auto sccs = call_graph_sccs(m, calls, keep.empty() ? nullptr : &keep);
    u32 n = 0;
    for (auto& scc : sccs)
        for (Function* f : scc)
            if (f->inline_id == ~0u) f->inline_id = n++;
    struct ClearIds {
        decltype(sccs)& s;
        ~ClearIds() { for (auto& scc : s) for (Function* f : scc) f->inline_id = ~0u; }
    } clear_ids{sccs};
    auto id = [&](const Function* g) -> usize { return min(g->inline_id, n); };
    Vec<u32> call_sites(n + 1, 0), size_of(n + 1, 0);
    Vec<u64> branchy(n + 1, 0);
    Vec<u64> loop_bounds(n + 1, 0);
    Vec<u8> leaf(n + 1, 0);
    auto call_cost = [&](const Inst* c, const Function* g) {
        if (!leaf[id(g)]) return always_inline_cost;
        return always_inline_cost + u32(c->ops.size()) + 2 * u32(g->arg_pieces.size())
            + (g->reg_ret ? 2 * u32(g->ret_pieces.size()) : 0);
    };
    Vec<u8> zmm(n + 1, 0);
    Vec<u8> intrinsic(n + 1, 0), runtime_vector(n + 1, 0), scanned(n + 1, 0);
    for (usize k = 0; k < m.funcs.size(); ++k) {
        Function* f = m.funcs[k];
        if (!keep.empty() && !keep[k]) continue;
        scanned[id(f)] = 1;
        if (vector_insts[k]) (f->is_runtime && !f->declared_inline ? runtime_vector : intrinsic)[id(f)] = 1;
    }
    Vec<Function*> all;
    for (auto& scc : sccs)
        for (Function* f : scc) {
            all.push_back(f);
            if (!scanned[id(f)] && has_vector_insts(f))
                (f->is_runtime && !f->declared_inline ? runtime_vector : intrinsic)[id(f)] = 1;
        }
    auto vector_code = [&](Function* g, bool loop) {
        usize k = id(g);
        return intrinsic[k] || (!vector_only && loop && runtime_vector[k]);
    };
    Vec<u8> sized(n + 1, 0);
    Vec<u64> frame_of(n + 1, 0);
    Vec<u64> param_mem(n + 1, 0);
    Vec<u8> loopy(n + 1, 0);
    Vec<u8> float_leaf(n + 1, 0);
    auto compute_float_leaf = [&](Function* f) {
        usize k = id(f);
        if (size_of[k] > float_leaf_loop_limit) return;
        u32 fops = 0;
        bool calls = false;
        for (const Inst* i : insts_of(*f)) {
            bool fl = i->op == Op::Call && inlining_edge(i) && float_leaf[id(i->callee)];
            fl |= i->op == Op::Call && i->callee->is_runtime && !f->is_runtime
                  && (i->ty == Ty::F64 || i->ty == Ty::F32);
            calls |= (i->op == Op::Call && !fl)
                     || (i->op == Op::Syscall && !is_asm(i, AsmOp::AtomicLoad) && !is_asm(i, AsmOp::AtomicStore));
            fops += fl ? 4 : 0;
            fops += i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul || i->op == Op::FDiv;
        }
        float_leaf[k] = !calls && fops >= 4 && !has_cycle(*f);
    };
    UnorderedSet<const Inst*> late_calls;
    Mutex late_mu;
    auto finish_function = [&](Function* f, bool leaf_flags = true) {
        number_blocks(*f);
        usize k = id(f);
        sized[k] = 1;
        frame_of[k] = frame_bytes(*f);
        auto kept_strlen = [&] {
            u32 extra = 0;
            if (!vector_only && f->is_runtime)
                for (const Inst* i : insts_of(*f))
                    if (i->op == Op::Call && is_strlen(i->callee) && i->ops.size() == 1
                        && i->ops[0]->op == Op::Arg && may_copy_body(*i->callee))
                        extra += size_of[id(i->callee)];
            return extra;
        };
        size_of[k] = code_size(*f, !vector_only) + kept_strlen() + f->late_size;
        if (!vector_only && size_of[k] > inline_limit
            && size_of[k] <= (f->declared_inline ? const_arg_inline_limit : single_site_limit)
            && scalarize_small_locals(*f)) {
            number_blocks(*f);
            size_of[k] = code_size(*f) + kept_strlen() + f->late_size;
        }
        if (!m.avx512 && any_zmm.load(std::memory_order_relaxed)) zmm[k] = zmm_code(f);
        if (!vector_only && size_of[k] > inline_limit && size_of[k] <= loop_hinted_limit) param_mem[k] = param_accesses(*f);
        loopy[k] = size_of[k] > single_site_limit && size_of[k] <= vector_limit && has_cycle(*f);
        if (!vector_only && size_of[k] > inline_limit && (f->declared_inline || size_of[k] <= const_arg_inline_limit))
            branchy[k] = branch_params(*f);
        if (!vector_only && size_of[k] > inline_limit && size_of[k] <= loop_hinted_limit)
            loop_bounds[k] = loop_bound_params(*f);
        if (leaf_flags && !vector_only) compute_float_leaf(f);
        if (size_of[k] <= cold_inline_cost) {
            leaf[k] = 1;
            for (const Inst* i : insts_of(*f)) leaf[k] &= i->op != Op::Call;
        }
    };
    Vec<Vec<u32>> callee_ids(n);
    Function* strlen_fn = nullptr;
    if (!vector_only)
        for (Function* f : all)
            if (is_strlen(f)) finish_function(strlen_fn = f, false);
    for_each_function(m, all, [&](Function& f, usize k) {
        if ((!vector_only || intrinsic[k] || forced(&f)) && &f != strlen_fn) finish_function(&f, false);
        if (u32 p = calls.position(&f); p != ~u32{0})
            for (Function* g : calls.of_listed(p)) callee_ids[k].push_back(u32(id(g)));
    });
    for (usize k = 0; k < n; ++k)
        if (calls.position(all[k]) == ~u32{0})
            for (Function* g : calls.of(all[k])) callee_ids[k].push_back(u32(id(g)));
    for (const Vec<u32>& c : callee_ids)
        for (u32 g : c) ++call_sites[g];
    Vec<u32> local_sites(n + 1, 0);
    for (usize k = 0; k < n && !vector_only; ++k)
        if (size_of[k] <= inline_limit && any_of(callee_ids[k], [&](u32 g) { return param_mem[g] != 0; }))
            for (const Inst* i : insts_of(*all[k]))
                if (u32 g = i->op == Op::Call ? u32(id(i->callee)) : n; g < n && param_mem[g]
                    && local_arg_credit(i, param_mem[g], all[g]->in_class))
                    ++local_sites[g];
    Vec<u8> recursive(n + 1, 0);
    Vec<u8> ai_wrapper(n + 1, 0);
    for (auto& scc : sccs) {
        for (Function* f : scc)
            if (scc.size() > 1) recursive[id(f)] = 1;
        usize f0 = id(scc[0]);
        for (u32 g : callee_ids[f0])
            if (g == f0) recursive[g] = 1;
    }
    Vec<u32> level(sccs.size(), 0), scc_of(n + 1, 0);
    u32 levels = 0;
    for (usize s = 0, k = 0; s < sccs.size(); k += sccs[s].size(), ++s) {
        for (usize j = 0; j < sccs[s].size(); ++j) scc_of[k + j] = u32(s);
        for (usize j = 0; j < sccs[s].size(); ++j)
            for (u32 g : callee_ids[k + j])
                if (scc_of[g] != s && g < n) level[s] = max(level[s], level[scc_of[g]] + 1);
        levels = max(levels, level[s] + 1);
    }
    Vec<UnorderedMap<u32, i32>> site_delta(sccs.size());
    UnorderedMap<u32, i64> dead_sites;
    Vec<Vec<u32>> dead_delta(sccs.size());
    Vec<u8> scc_changed(sccs.size(), 0);
    auto calls_itself = [](const Function* g) {
        return any_inst(*g, [g](const Inst* i) { return i->op == Op::Call && i->callee == g; });
    };
    auto flat_entry = [&](const Vec<Function*>& scc, const UnorderedMap<const Function*, u32>& pos) -> Function* {
        Vec<u32> inside(scc.size(), 0);
        for (Function* f : scc) {
            if (size_of[id(f)] > single_site_loop_limit || f->calls_setjmp) return nullptr;
            for (u32 g : callee_ids[id(f)])
                if (auto it = g < n ? pos.find(all[g]) : pos.end(); it != pos.end()) ++inside[it->second];
        }
        Function* entry = nullptr;
        for (usize k = 0; k < scc.size(); ++k)
            if (call_sites[id(scc[k])] > inside[k]) {
                if (entry) return nullptr;
                entry = scc[k];
            }
        if (!entry || entry->is_runtime || entry->dispatch_arg >= 0 || entry->name.ends_with(".dispatch"))
            return nullptr;
        Vec<u8> state(scc.size(), 0);
        Vec<u64> total(scc.size(), 0);
        auto acyclic = [&](auto& self, usize k) -> bool {
            state[k] = 1;
            total[k] = size_of[id(scc[k])];
            for (u32 g : callee_ids[id(scc[k])])
                if (auto it = g < n ? pos.find(all[g]) : pos.end(); it != pos.end() && all[g] != entry) {
                    usize j = it->second;
                    if (state[j] == 1 || (!state[j] && !self(self, j))) return false;
                    total[k] = min<u64>(total[k] + total[j], u64{1} << 40);
                }
            state[k] = 2;
            return true;
        };
        usize e = pos.find(entry)->second;
        for (usize k = 0; k < scc.size(); ++k)
            if (!state[k] && !acyclic(acyclic, k)) return nullptr;
        if (total[e] > flat_limit) return nullptr;
        for (Function* g : scc) {
            if (g == entry) continue;
            Vec<u8> cyc;
            for (const Block* b : g->blocks)
                for (const Inst* i : b->insts)
                    if (i->op == Op::Call && i->callee == entry) {
                        if (cyc.empty()) cyc = cycle_blocks(*g);
                        if (cyc[b->id]) return nullptr;
                    }
        }
        return entry;
    };
    auto process = [&](usize s, TaskQueue& helpers) {
        const Vec<Function*>& scc = sccs[s];
        if (!vector_only)
            for (Function* f : scc) compute_float_leaf(f);
        UnorderedMap<const Function*, u32> member_pos;
        Vec<u32> member_size;
        bool split = !vector_only && scc.size() >= split_scc;
        bool members = !vector_only && scc.size() > 1 && !split;
        if (scc.size() > 1)
            for (Function* g : scc) member_pos.emplace(g, u32(member_pos.size()));
        if (members)
            for (Function* g : scc) member_size.push_back(calls_itself(g) ? 0 : size_of[id(g)]);
        Vec<DeferredTask*> cleanups(members ? scc.size() : 0, nullptr);
        Function* flat = members ? flat_entry(scc, member_pos) : nullptr;
        Vec<u8> member_intrinsic((vector_only || split) && scc.size() > 1 ? scc.size() : 0, 0);
        Vec<u8> member_wrap(members || split ? scc.size() : 0, 0);
        for (usize k = 0; k < member_wrap.size(); ++k) {
            const Function* g = scc[k];
            u32 sz = size_of[id(g)];
            if (sz == 0 || sz > max(scc_wrapper_limit, scc_always_limit) || calls_itself(g)) continue;
            if (g->always_inline && sz <= scc_always_limit) member_wrap[k] = 1;
            else if (sz <= scc_wrapper_limit) {
                usize ncalls = 0;
                for (const Inst* i : insts_of(*g)) ncalls += i->op == Op::Call;
                member_wrap[k] = ncalls <= 1;
            }
        }
        Vec<u8> late(split ? scc.size() : 0, 0);
        for (usize k = 0; k < late.size(); ++k)
            if (u32 sz = size_of[id(scc[k])]; member_wrap[k]) late[k] = 5;
            else if (!calls_itself(scc[k]) && sz <= single_site_limit)
                late[k] = 1 + (sz <= member_few_limit) + (sz <= inline_limit) + (sz <= cold_inline_cost);
        UnorderedMap<u32, i32>& scc_delta = site_delta[s];
        Vec<u32>& scc_dead = dead_delta[s];
        auto sites = [&](Function* g) {
            usize k = id(g);
            auto it = scc_delta.find(u32(k));
            return i64(call_sites[k]) + (it == scc_delta.end() ? 0 : it->second);
        };
        auto live_sites = [&](Function* g) {
            usize k = id(g);
            auto it = dead_sites.find(u32(k));
            return sites(g) - (it == dead_sites.end() ? 0 : it->second) - std::count(scc_dead.begin(), scc_dead.end(), u32(k));
        };
        Vec<u32> member_dead;
        UnorderedSet<const Function*> members_gone;
        auto member_live_sites = [&](Function* g) {
            return live_sites(g) - std::count(member_dead.begin(), member_dead.end(), u32(id(g)));
        };
        auto process_member = [&](Function* f, UnorderedMap<u32, i32>& delta, u8& any_change) {
            if (vector_only) {
                bool any_vector = false, any_forced = false;
                for (u32 g : callee_ids[id(f)])
                    if (g < n && !(scc.size() > 1 && member_pos.contains(all[g])))
                        any_vector |= intrinsic[g], any_forced |= forced(all[g]);
                if (!any_vector && !any_forced) return;
                if (!sized[id(f)] && (any_vector || forced(f))) finish_function(f);
                else if (!sized[id(f)])
                    for (const Block* b : f->blocks) size_of[id(f)] += u32(b->insts.size());
            }
            bool changed = false;
            bool keep_o0 = vector_only;
            u32 size = size_of[id(f)];
            const bool grown_only = size < caller_cap;
            u32 once_grown = 0;
            u32 wrap_grown = 0;
            u64 frame_grown = 0;
            auto frame_fits = [&](const Function* g, u64 bytes) {
                return g->always_inline || bytes <= small_frame
                    || frame_grown + bytes <= (recursive[id(f)] ? recursive_frame_limit : frame_limit);
            };
            Inliner inl(*f);
            inl.splice = vector_only;
            Vec<Inst*> calls;
            UnorderedSet<Inst*> cloned_from_recursive;
            UnorderedSet<Inst*> in_scc_clone;
            UnorderedSet<Inst*> forced_exposed;
            UnorderedMap<Inst*, i32> in_loop;
            UnorderedSet<const Inst*> few_trip_calls;
            UnorderedMap<const Block*, i32> depth_at;
            UnorderedSet<const Block*> noreturn_blocks;
            bool depth_known = false;
            std::unique_ptr<HotSites> hot;
            if (f->profiled)
                hot.reset(new HotSites{m, *f, recursive, size_of, member_pos, n, scc.size(), hot_count, cold_count,
                                       vector_only, !vector_only && !entered(*f), {}});
            for (Block* b : f->blocks) {
                bool cold_block = !vector_only
                    && ((b->cold && !(f->profiled && b->count == 0)) || b->insts.back()->op == Op::Unreachable);
                for (Inst* i : b->insts) {
                    if (i->op != Op::Call) continue;
                    if (!vector_only && !cold_block
                        && (never_returns(i->callee) || (i->callee->attrs & FnAttr::Cold)))
                        cold_block = true;
                    if (!inlining_edge(i, f) && !(hot && hot->shared(i))) continue;
                    calls.push_back(i);
                    if (!vector_only
                        && (i->callee->declared_inline || i->callee->in_class || float_leaf[id(i->callee)]
                            || (runtime_vector[id(i->callee)] && !(split && member_pos.contains(i->callee)))))
                        depth_known = true;
                }
                if (cold_block) noreturn_blocks.insert(b);
            }
            {
                Vec<const Block*> work;
                for (const Block* b : noreturn_blocks)
                    if (b->cold || none_of(b->insts, [](const Inst* i) {
                            return i->op == Op::Call && is_exit_call(i->callee);
                        }))
                        work.push_back(b);
                UnorderedSet<const Block*> doomed(work.begin(), work.end());
                while (!work.empty()) {
                    const Block* d = take_back(work);
                    for (const Block* p : d->preds)
                        if (!doomed.contains(p) && std::all_of(p->succs.begin(), p->succs.end(), [&](const Block* s) {
                                return doomed.contains(s);
                            }))
                            doomed.insert(p), work.push_back(p), noreturn_blocks.insert(p);
                }
            }
            UnorderedSet<const Inst*> cold_clones;
            const bool cold_caller = never_returns(f) || (f->attrs & FnAttr::Cold);
            auto guess_ignored = [&](const Inst* c) {
                return c->callee->tmpl_inst && !c->callee->is_runtime && size_of[id(c->callee)] <= template_limit;
            };
            auto arm_ignored = [&](const Inst* c) {
                const Function* g = c->callee;
                return !g->tmpl_inst && (g->in_class || g->declared_inline) && !g->is_runtime
                    && size_of[id(g)] <= inline_limit;
            };
            auto steady_arm = [&](Inst* c) {
#if FTLC_CUDA
                if (!machine.tuned_for_cpus) return false;
#endif
                const Function* g = c->callee;
                auto depth = in_loop.find(c);
                if (depth == in_loop.end() || !depth_known || !g->declared_inline || g->is_runtime) return false;
                const Block* b = c->block;
                const Inst* t = b->preds.size() == 1 ? b->preds[0]->terminator() : nullptr;
                if (!t || t->op != Op::CondBr) return false;
                const Inst* test = inl.resolved(t->ops[0]);
                return is_int_compare(test->op) && std::all_of(test->ops.begin(), test->ops.end(), [&](Inst* o) {
                    const Inst* x = inl.resolved(o);
                    if (x->is_const() || x->op == Op::Arg) return true;
                    auto d = depth_at.find(x->block);
                    return d != depth_at.end() && d->second < depth->second;
                });
            };
            auto cold = [&](Inst* c) {
                if (hot) {
                    if (hot->measured_cold(c)) return true;
                    if (c->block->count && !noreturn_blocks.contains(c->block)) return false;
                }
                return (cold_caller && !in_loop.contains(c)) || noreturn_blocks.contains(c->block) || cold_clones.contains(c)
                    || [&] {
                           bool guessed = false, arm = false;
                           return is_cold_call(c, inl, in_loop.contains(c), guessed, arm)
                               && !(guessed && guess_ignored(c)) && !(arm && arm_ignored(c)) && !steady_arm(c);
                       }();
            };
            if (!vector_only && !depth_known && size < caller_cap)
                for (Inst* i : calls)
                    if (Function* g = i->callee; size_of[id(g)] > folded_limit
                        && size_of[id(g)] <= const_arg_inline_limit && (ranged_args(i) & branchy[id(g)])) {
                        depth_known = true;
                        break;
                    }
            if (!vector_only && !depth_known && size < caller_cap)
                for (Inst* i : calls)
                    if (Function* g = i->callee; size_of[id(g)] > single_site_limit
                        && size_of[id(g)] <= single_site_loop_limit && sites(g) == 1 && !g->is_runtime
                        && !(scc.size() > 1 && member_pos.contains(g)) && !has_cycle(*g)) {
                        depth_known = true;
                        break;
                    }
            bool members_only = false;
            if (!vector_only && !depth_known && scc.size() > 1 && size <= scc_loop_cap)
                for (Inst* i : calls)
                    if (i->callee != f && member_pos.contains(i->callee)) {
                        members_only = true;
                        break;
                    }
            UnorderedMap<const Block*, usize> at;
            Vec<Pair<usize, usize>> back;
            auto order_back_edges = [&] {
                if (!at.empty()) return;
                for (usize k = 0; k < f->blocks.size(); ++k) at[f->blocks[k]] = k;
                for (usize k = 0; k < f->blocks.size(); ++k)
                    for (Block* t : f->blocks[k]->succs)
                        if (auto it = at.find(t); it != at.end() && it->second <= k) back.push_back({it->second, k});
            };
            auto in_loop_by_order = [&](const Inst* c) {
                order_back_edges();
                auto it = at.find(c->block);
                return it != at.end()
                    && any_of(back, [&](auto e) { return e.first <= it->second && it->second <= e.second; });
            };
            if (members_only)
                for (Inst* i : calls)
                    if (member_pos.contains(i->callee) && in_loop_by_order(i)) in_loop[i] = 1;
            if (depth_known) {
                compute_rpo(*f);
                compute_dominators(*f);
                compute_loop_depth(*f);
                for (Inst* i : calls)
                    if (i->block->loop_depth > 0) {
                        in_loop[i] = i->block->loop_depth;
                        const Block* exit = nullptr;
                        if (i->block->loop_depth == 1 && !cold_caller && i->callee->declared_inline
                            && size_of[id(i->callee)] > loop_hinted_limit && size_of[id(i->callee)] <= few_trips_limit
                            && u64(constant_trips(i->block, exit) - 1) < few_trips
                            && !(exit && noreturn_blocks.contains(exit)))
                            few_trip_calls.insert(i);
                    }
                for (const Block* b : f->blocks) depth_at[b] = b->loop_depth;
            }
            UnorderedSet<const Inst*> note_loop;
            UnorderedMap<const Inst*, const Function*> note_via;
            if (inline_notes_on && !vector_only && !f->is_runtime && !depth_known) [[unlikely]]
                for (Inst* i : calls)
                    if (in_loop_by_order(i)) note_loop.insert(i);
            for (usize k = 0; k < calls.size(); ++k) {
                Inst* c = calls[k];
                Function* g = c->callee;
                i8 cold_memo = -1;
                auto site_cold = [&] { return (cold_memo < 0 ? cold_memo = cold(c) : cold_memo) != 0; };
                usize gi = id(g);
                if (g->calls_setjmp || g->undefined) continue;
                if (scc.size() == 1 ? g == f : member_pos.contains(g)) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "in the caller's call cycle (only small members, once)");
                    if (vector_only || g == f || scc.size() < 2) continue;
                    if (flat && (f != flat || g == flat)) continue;
                    u32 gp = member_pos.find(g)->second;
                    if (split && late[gp] <= late[member_pos.find(f)->second]) continue;
                    if (!split) helpers.wait(cleanups[gp]);
                    u32 gsz = split ? size_of[id(g)] : member_size[gp];
                    if (member_wrap[member_pos.find(f)->second] && f->always_inline && size + gsz > scc_always_limit) continue;
                    auto usual = [&] {
                        if (flat) return true;
                        if (forced_exposed.contains(c)) return false;
                        if (hot && gsz && !g->is_runtime && !never_returns(g) && !site_cold()
                            && hot->fits(c, gsz, hot_scc_limit, size)
                            && (!in_scc_clone.contains(c) || hot->unrolls_no_cycle(c, g)))
                            return true;
                        if (size >= caller_cap
                            && (in_scc_clone.contains(c) || gsz > call_cost(c, g)))
                            return false;
                        bool loop_site = in_scc_clone.contains(c) && !site_cold() && in_loop.contains(c)
                            && size <= scc_loop_cap && !g->is_runtime && !g->in_class && g->dispatch_arg < 0
                            && !g->name.ends_with(".dispatch");
                        if (in_scc_clone.contains(c) && !loop_site) return false;
                        bool loop_small = loop_site && gsz && gsz <= loop_hinted_limit && size + gsz <= scc_loop_cap
                            && !has_cycle(*g);
                        if (in_scc_clone.contains(c) && !loop_small) return false;
                        if (!gsz) return false;
                        i64 live = member_live_sites(g);
                        return gsz <= max(always_inline_cost, size >= caller_cap ? call_cost(c, g) : 0u)
                            || (gsz <= cold_inline_cost && !site_cold())
                            || (!site_cold()
                                && gsz <= (live == 1     ? single_site_limit
                                               : g->declared_inline ? hinted_limit
                                               : live <= member_few_sites && g->in_class ? member_few_limit
                                               : sites(g) <= scc_sites ? inline_limit
                                                                      : cold_inline_cost))
                            || loop_small;
                    };
                    bool forced = !usual();
                    if (forced
                        && !(member_wrap[gp] && g->always_inline && gsz && gsz <= scc_always_limit && size < caller_cap
                             && (!in_scc_clone.contains(c) || wrap_grown + gsz <= scc_wrapper_budget)))
                        continue;
                    u64 gframe = split ? frame_of[id(g)] : frame_bytes(*g);
                    if (!frame_fits(g, gframe)) continue;
                    if (forced && gframe > small_frame && frame_grown + gframe > recursive_frame_limit) continue;
#if FTLC_CUDA
                    inl.cut_long_rest(c);
#endif
                    usize before = f->blocks.size();
                    bool cold_site = site_cold();
                    Block* call_block = c->block;
                    if (forced && in_scc_clone.contains(c)) wrap_grown += gsz;
                    inl.size_dispatch_as_call = g->dispatch_targets >= 3 && !runs_every_iteration(*f, c->block);
                    inl.inline_call(c);
                    if (noreturn_blocks.contains(call_block)) noreturn_blocks.insert(inl.last_head());
                    size += gsz;
                    frame_grown += gframe;
                    --delta[u32(gi)];
                    changed = true;
                    if (sites(g) == 0 && members_gone.insert(g).second)
                        for (const Inst* i : insts_of(*g))
                            if (i->op == Op::Call && inlining_edge(i) && i->callee != g
                                && member_pos.contains(i->callee))
                                member_dead.push_back(u32(id(i->callee)));
                    for (usize bi = before; bi + 1 < f->blocks.size(); ++bi) {
                        Block* nb = f->blocks[bi];
                        if (!vector_only && any_of(nb->insts, noreturn_call)) noreturn_blocks.insert(nb);
                        for (Inst* i : nb->insts)
                            if (i->op == Op::Call && inlining_edge(i)) {
                                if (cold_site) cold_clones.insert(i);
                                calls.push_back(i);
                                ++delta[u32(id(i->callee))];
                                in_scc_clone.insert(i);
                                if (hot) hot->extend_chain(c, g, i);
                                if (forced) forced_exposed.insert(i);
                                if (in_loop.contains(c)) in_loop[i] = 1;
                            }
                    }
                    continue;
                }
                bool from_recursive_clone = cloned_from_recursive.contains(c);
                if (recursive[gi] && from_recursive_clone
                    && !(hot && hot->fits(c, size_of[gi], hot_scc_limit, size) && hot->unrolls_no_cycle(c, g))) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "recursive, exposed by inlining a recursive callee (one level)");
                    continue;
                }
                if (recursive[gi] && !g->always_inline && !g->writes_other && g->written_params == 0
                    && (in_loop.contains(c) || in_loop_by_order(c))) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "recursive, in a loop (a call writing nothing stays a candidate for hoisting)");
                    continue;
                }
                if (!vector_only && is_strlen(g) && c->ops.size() == 1) {
                    if (i64 len = literal_length(m, c->ops[0]); len >= 0) {
                        become_const(c, len);
                        --delta[u32(gi)];
                        changed = true;
                        continue;
                    }
                    if (c->ops[0]->op == Op::Arg && (f->in_class || f->declared_inline || f->is_runtime)) {
                        if (f->is_runtime && !f->declared_inline && runtime_vector[gi]) runtime_vector[id(f)] = 1;
                        continue;
                    }
                }
                if (!vector_only && g->is_runtime
                    && (g->name == "strcmp" || g->name == "strncmp" || g->name == "strcpy" || g->name == "stpcpy")) {
                    if (lowers_with_literal(m, c)) continue;
                    if ((f->in_class || f->declared_inline || f->is_runtime)
                        && any_of(c->ops, [](const Inst* o) { return o->op == Op::Arg; }))
                        continue;
                }
                if (is_backend_builtin(*g)) continue;
                if (!frame_fits(g, frame_of[gi])) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "its locals would add too much to the caller's stack frame");
                    continue;
                }
                u32 gs = size_of[gi];
                u32 local_args = param_mem[gi] ? local_arg_credit(c, param_mem[gi], g->in_class) : 0;
                gs -= min(gs / 2, local_args);
                u32 cap = grown_only && in_loop.contains(c) && gs <= loop_hinted_limit && !g->is_runtime
                    ? loop_caller_cap
                    : caller_cap;
                if (grown_only && in_loop.contains(c) && !g->is_runtime)
                    cap = max(cap, min(caller_cap + once_grown, loop_caller_cap));
                if ((g->attrs & FnAttr::Cold) && gs > always_inline_cost && !g->always_inline) {
                    if (Facts::on && !vector_only) [[unlikely]] Facts::not_inlined(*f, *g, c, "callee is cold");
                    continue;
                }
                if (!m.avx512 && !f->avx512_target && !f->is_runtime && zmm[gi]) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "its AVX-512 code would move into a caller without that target");
                    continue;
                }
                if (f->no_popcnt && any_inst(*g, [](const Inst* i) { return i->op == Op::Popcnt; })) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "its popcnt would move into a caller without that target");
                    continue;
                }
                if (f->low_isa && fma_of(m.isa, *g) && !fma_of(m.isa, *f)
                    && any_inst(*g, [](const Inst* i) { return i->op == Op::FFma; })) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "its FMA would move into a caller without that target");
                    continue;
                }
                if (target_mismatch(*g, *f)) {
                    if (Facts::on && !vector_only) [[unlikely]]
                        Facts::not_inlined(*f, *g, c, "its target(...) code would move into a caller without that target");
                    continue;
                }
                bool vector =gs <= vector_limit && size < 2 * caller_cap
                    && vector_code(g, f->is_runtime || in_loop.contains(c))
                    && !(recursive[id(f)] && loopy[gi]);
                u32 live_f = 0;
                auto loop_callee_fits = [&](const Inst* call) {
                    return !recursive[id(f)] && runs_every_iteration(*f, call->block)
                        && (live_f = live_across(*f, call)) <= loop_callee_live_limit;
                };
                bool ok = vector_only ? (vector || (forced(g) && gs <= always_attr_limit && size < always_attr_caller_cap))
                                            && !recursive[gi]
                                      : (gs <= max(always_inline_cost, size >= cap ? call_cost(c, g) : 0u)
                                         && !never_returns(g))
                        || (size < cap && gs <= cold_inline_cost && !recursive[gi] && !never_returns(g))
                        || (size < cap && !site_cold()
                            && (gs <= (g->declared_inline && !g->weak_inline ? hinted_limit
                                       : g->tmpl_inst || (float_leaf[gi] && !g->is_runtime) ? template_limit
                                                                                     : inline_limit)
#if FTLC_CUDA
                                || (live_sites(g) == 1 && !f->always_inline
#else
                                || (sites(g) == 1 && !f->always_inline
#endif
                                    && (gs <= single_site_limit
                                        || (gs <= single_site_loop_limit && !g->is_runtime
                                            && (!has_cycle(*g) ? in_loop.contains(c)
                                                              : (!depth_known || in_loop.contains(c))
                                                                    && loop_callee_fits(c)))))))
                        || vector
                        || (!vector_only && size < cap && !site_cold() && !f->always_inline && sites(g) > 1
                            && live_sites(g) == 1 && gs > single_site_limit && gs <= single_site_loop_limit
                            && !g->is_runtime && has_cycle(*g) && loop_callee_fits(c)
                            && live_f + live_across(*g, nullptr) <= loop_callee_pressure_limit);
                if (!ok && !vector_only && size < cap && !site_cold() && !f->always_inline && live_sites(g) == 1
                    && gs > single_site_limit && gs <= const_arg_inline_limit && !g->is_runtime && !recursive[gi]
                    && in_loop.contains(c)) {
                    ArgMem mem = constant_arg_bytes(c);
                    if ((constant_args(c) & branchy[gi]) || !mem.empty()) {
                        ArgReads reads{&mem};
                        if (!mem.empty()) find_arg_reads(*g, c, reads);
                        bool loops = false;
                        BlockMap<u8> reach;
                        InstMap<u8> folded;
                        u32 kept = specialized_size(m, *g, c, single_site_loop_limit, &loops, nullptr,
                                                    mem.empty() ? nullptr : &reads, &reach, &folded);
                        for (const Inst* i : g->blocks[0]->insts)
                            if (i->op == Op::Arg && usize(i->imm) < c->ops.size()
                                && (c->ops[i->imm]->op == Op::Alloca || c->ops[i->imm]->op == Op::GlobalAddr
                                    || c->ops[i->imm]->op == Op::StrAddr))
                                folded[i] = 1;
                        if (kept <= single_site_loop_limit
                            && (!loops
                                || (loop_callee_fits(c)
                                    && live_f + live_across(*g, nullptr, &reach, &folded) <= loop_callee_pressure_limit)))
                            ok = true, gs = kept;
                    }
                }
                bool ai_chain = ai_wrapper[gi] && f->always_inline && gs <= ai_wrapper_limit;
#if FTLC_CUDA
                auto is_alloca = [](const Inst* o) { return o->op == Op::Alloca; };
                const bool only_here = g->always_inline && machine.calls_use_memory
                    && (live_sites(g) == 1 || (live_sites(g) == 2 && any_of(c->ops, is_alloca)));
                const auto attr_limit = only_here ? 8 * always_attr_limit : always_attr_limit;
                const auto attr_cap = only_here ? 2 * always_attr_caller_cap : always_attr_caller_cap;
                if (!ok && !vector_only && (g->always_inline || ai_chain) && !recursive[gi] && gs <= attr_limit
                    && size < attr_cap)
#else
                if (!ok && !vector_only && (g->always_inline || ai_chain) && !recursive[gi] && gs <= always_attr_limit
                    && size < always_attr_caller_cap)
#endif
                    ok = true;
                if (!ok && !vector_only && g->in_class
                    && gs <= (sites(g) <= member_few_sites ? member_few_limit : member_loop_limit)
                    && sites(g) <= member_sites && size < cap && !recursive[gi] && in_loop.contains(c)
                    && !site_cold())
                    ok = true;
                if (!ok && !vector_only && local_args && gs <= loop_hinted_limit && size <= inline_limit
                    && local_sites[gi] <= local_copies && !g->tmpl_inst && !g->in_class && !recursive[gi] && !g->is_runtime
                    && !site_cold())
                    ok = true;
                if (!ok && !vector_only && (g->declared_inline || vector_code(g, true))
                    && gs <= (few_trip_calls.contains(c) ? few_trips_limit : loop_hinted_limit) && size < cap
                    && !recursive[gi] && in_loop.contains(c) && !site_cold())
                    ok = true;
                if (!ok && !vector_only && gs <= loop_hinted_limit && size < cap && !recursive[gi] && !g->is_runtime
                    && in_loop.contains(c) && !site_cold()) {
                    int hints = 0;
                    for (usize a = 0; a < c->ops.size() && a < 64; ++a) {
                        const Inst* x = c->ops[a];
                        auto d = depth_at.find(x->block);
                        hints += ((branchy[gi] & ~loop_bounds[gi]) >> a & 1)
                            && (x->op == Op::Arg || (d != depth_at.end() && d->second < in_loop[c]));
                    }
                    ok = hints >= 2;
                }
                if (!ok && !vector_only && hot && hot->fits(c, gs, recursive[gi] ? hot_scc_limit : hot_limit, size)
                    && !never_returns(g) && !site_cold())
                    ok = true;
                if (!ok && !vector_only && gs <= loop_plain_limit && !g->is_runtime && size < cap && !recursive[gi]
                    && !site_cold() && !makes_non_cold_call(*g)
                    && none_of(c->ops, big_local_address)
                    && runs_every_iteration(*f, c->block))
                    ok = true;
                if (!ok && !vector_only && gs <= two_site_loop_limit && size + gs <= two_site_caller_cap
                    && !(g->is_runtime && f->is_runtime) && !recursive[gi] && !site_cold() && !f->always_inline && live_sites(g) == 2
                    && has_cycle(*g) && makes_non_cold_call(*g) && loop_callee_fits(c))
                    ok = true;
#if FTLC_CUDA
                if (!ok && !vector_only && g->in_class && gs <= single_site_limit && size < cap && live_sites(g) == 2
                    && in_loop.contains(c) && !recursive[gi] && !site_cold() && !f->always_inline && !has_cycle(*g)
                    && !makes_non_cold_call(*g))
                    ok = true;
#endif
                if (!ok && !vector_only && gs <= local_array_loop_limit && size <= local_array_caller_cap
                    && in_loop.contains(c) && !site_cold() && !g->is_runtime && !recursive[gi]
                    && any_of(c->ops, big_local_address)
                    && !makes_non_cold_call(*g) && !has_cycle(*g) && runs_every_iteration(*f, c->block))
                    ok = true;
                if (!ok && !vector_only && float_leaf[gi] && gs <= float_leaf_loop_limit && size < cap
                    && !recursive[gi] && in_loop.contains(c)
                    && (!site_cold() || (decided_entry(c, inl) && !noreturn_blocks.contains(c->block))))
                    ok = true;
                if (!ok && !vector_only && g->declared_inline && !g->weak_inline && gs <= const_arg_inline_limit
                    && size < cap && !recursive[gi] && !site_cold()) {
                    ok = (constant_args(c) & branchy[gi]) != 0;
                }
                if (!ok && !vector_only && gs <= const_arg_inline_limit && size < cap && !recursive[gi]
                    && !site_cold() && (ranged_args(c) & branchy[gi]) && !(f->is_runtime && g->is_runtime)) {
                    bool loop = in_loop.contains(c), loops = false, ranged = false;
                    u32 kept = specialized_size(m, *g, c, loop ? folded_loop_limit : folded_limit, &loops, &ranged);
                    if (kept <= (!loop ? folded_limit : loops ? inline_limit : folded_loop_limit)
                        && ((constant_args(c) & branchy[gi]) || ranged))
                        ok = true, gs = kept;
                }
#if FTLC_CUDA
                if (machine.tuned_for_cpus && !ok && !vector_only && site_cold() && gs <= const_arg_inline_limit
                    && size < cap && !recursive[gi]
#else
                if (!ok && !vector_only && site_cold() && gs <= const_arg_inline_limit && size < cap && !recursive[gi]
#endif
                    && decided_entry_arg(*g, c) && !(f->is_runtime && g->is_runtime) && !never_returns(g)
                    && !noreturn_blocks.contains(c->block)) {
                    bool loops = false;
                    u32 kept = specialized_size(m, *g, c, cold_folded_limit, &loops);
                    if (kept <= cold_folded_limit && !loops) ok = true, gs = kept;
                }
                if (!ok && !vector_only && (constant_args(c) & loop_bounds[gi]) && gs <= loop_hinted_limit
                    && sites(g) <= member_few_sites && size < cap && !recursive[gi] && !site_cold() && in_loop.contains(c))
                    ok = true;
                if (!ok && !vector_only && g->dispatch_arg >= 0 && size < cap && !recursive[gi] && !site_cold()
                    && usize(g->dispatch_arg) < c->ops.size()
                    && c->ops[g->dispatch_arg]->op == Op::Const) {
                    u32 kept = selected_size(*g, c->ops[g->dispatch_arg]->imm);
                    if (kept <= inline_limit) ok = true, gs = kept;
                }
                if (!ok && inline_notes_on && !vector_only && (in_loop.contains(c) || note_loop.contains(c))
                    && !site_cold() && !g->is_runtime && !f->is_runtime && !recursive[gi] && size < caller_cap)
                    [[unlikely]] {
                    Guard lock(inline_notes_mu);
                    auto via = note_via.find(c);
                    inline_notes.push_back({f->name, g->name, gs, g->declared_inline ? loop_hinted_limit : inline_limit,
                                            nullptr, via == note_via.end() ? String() : via->second->name});
                }
                if (!ok && Facts::on && !vector_only) [[unlikely]] {
                    bool loop = in_loop.contains(c);
                    u32 limit = g->declared_inline && !g->weak_inline ? hinted_limit
                        : g->tmpl_inst || (float_leaf[gi] && !g->is_runtime) ? template_limit
                                                                             : inline_limit;
                    if (sites(g) == 1 && !f->always_inline) limit = max(limit, single_site_limit);
                    if (loop && g->declared_inline)
                        limit = max(limit, few_trip_calls.contains(c) ? few_trips_limit : loop_hinted_limit);
                    if (loop && g->in_class && sites(g) <= member_sites)
                        limit = max(limit, sites(g) <= member_few_sites ? member_few_limit : member_loop_limit);
                    Facts::not_inlined(*f, *g, c, {gs, size, cap, limit, cold_inline_cost, recursive[gi] != 0, site_cold(), loop});
                }
                if (ok && !vector_only && m.optimize_size && !g->always_inline && !ai_chain && !vector
                    && !intrinsic[gi]
                    && gs > cold_inline_cost && !(live_sites(g) == 1 && !recursive[gi]))
                    ok = false;
                if (!ok) continue;
                if (!f->is_runtime && (g->attrs & FnAttr::Const) && g->is_runtime && !vector_only) {
                    Guard lock(late_mu);
                    late_calls.insert(c), f->late_size += gs;
                    continue;
                }
                bool cold_site = !vector_only && site_cold();
                if (!vector_only && g->always_inline && size <= 2 * always_inline_cost
                    && !f->is_runtime && !recursive[id(f)] && !f->always_inline)
                    ai_wrapper[id(f)] = 1;
#if FTLC_CUDA
                inl.cut_long_rest(c);
#endif
                usize before = f->blocks.size();
                Block* call_block = c->block;
                inl.size_dispatch_as_call = g->dispatch_targets >= 3 && !runs_every_iteration(*f, c->block);
                inl.inline_call(c);
                if (noreturn_blocks.contains(call_block)) noreturn_blocks.insert(inl.last_head());
                if (auto d = depth_at.find(call_block); d != depth_at.end()) {
                    i32 depth = d->second;
                    depth_at[inl.last_head()] = depth;
                }
                keep_o0 &= !vector;
                if (intrinsic[gi]) {
                    if (member_intrinsic.empty()) intrinsic[id(f)] = 1;
                    else member_intrinsic[member_pos.find(f)->second] = 1;
                }
                else if (runtime_vector[gi] && f->is_runtime && !f->declared_inline) runtime_vector[id(f)] = 1;
                size += gs;
                if (!in_loop.contains(c)) once_grown += gs;
                frame_grown += frame_of[gi];
                --delta[u32(gi)];
                changed = true;
                if (!vector_only && sites(g) == 0 && !recursive[gi])
                    for (const Inst* i : insts_of(*g))
#if FTLC_CUDA
                        if (i->op == Op::Call && inlining_edge(i) && size_of[id(i->callee)] > inline_limit)
#else
                        if (i->op == Op::Call && inlining_edge(i) && size_of[id(i->callee)] > single_site_limit)
#endif
                            scc_dead.push_back(u32(id(i->callee)));
                for (usize bi = before; bi + 1 < f->blocks.size(); ++bi) {
                    Block* nb = f->blocks[bi];
                    if (!vector_only && any_of(nb->insts, noreturn_call)) noreturn_blocks.insert(nb);
                    for (Inst* i : nb->insts)
                        if (i->op == Op::Call && (inlining_edge(i, f) || (hot && hot->shared(i)))) {
                            if (g->late_size && !f->is_runtime && !vector_only && !m.optimize_size
                                && i->callee->is_runtime
                                && (i->callee->attrs & FnAttr::Const)
                                && any_of(i->ops,
                                                       [](const Inst* o) { return o && (o->is_const() || o->op == Op::FConst); })) {
                                Guard lock(late_mu);
                                late_calls.insert(i), f->late_size += size_of[id(i->callee)];
                                continue;
                            }
                            if (cold_site) cold_clones.insert(i);
                            calls.push_back(i);
                            ++delta[u32(id(i->callee))];
                            if (recursive[gi] || from_recursive_clone) {
                                cloned_from_recursive.insert(i);
                                if (hot) hot->extend_chain(c, g, i);
                            }
                            if (auto d = in_loop.find(c); d != in_loop.end()) in_loop[i] = d->second;
                            if (inline_notes_on && (note_loop.contains(c) || in_loop.contains(c))) [[unlikely]] {
                                if (note_loop.contains(c)) note_loop.insert(i);
                                auto via = note_via.find(c);
                                note_via[i] = via == note_via.end() ? g : via->second;
                            }
                        }
                }
            }
            if (inline_notes_on && !vector_only && !f->is_runtime) [[unlikely]] {
                for (Inst* i : insts_of(*f)) {
                    Function* g = i->op == Op::Call ? i->callee : nullptr;
                    if (!g || !g->always_inline || g->is_runtime) continue;
                    bool member = scc.size() > 1 && member_pos.contains(g);
                    if (!member && g->blocks.empty()) continue;
                    usize gi = id(g);
                    u32 gs = size_of[gi];
                    const char* why = recursive[gi] || g == f || member
                        ? "it is recursive (in a call cycle with the caller)"
                        : (g->attrs & FnAttr::NoInline) ? "it is also declared noinline"
                        : !m.avx512 && !f->avx512_target && zmm[gi]
                        ? "its AVX-512 code would move into a caller without that target"
                        : target_mismatch(*g, *f) ? "its target(...) code would move into a caller without that target"
                        : gs > always_attr_limit ? "callee too large"
                        : size >= always_attr_caller_cap ? "caller too large"
                                                         : "not inlined by the inliner";
                    Guard lock(inline_notes_mu);
                    inline_notes.push_back({f->name, g->name, gs, always_attr_limit, why});
                }
            }
            if (changed) {
                any_change = 1;
                inl.finish();
                if (members) {
                    u32 fp = member_pos[f];
                    cleanups[fp] = helpers.defer([&, f, fp] {
                        cleanup_function(m, *f);
                        member_size[fp] = calls_itself(f) ? 0 : code_size(*f);
                        number_blocks(*f);
                    });
                } else if (!keep_o0) {
                    cleanup_function(m, *f);
                    vector_inlined = true;
                    if (vector_only) f->o0_vector = true;
                }
            } else if (members) {
                number_blocks(*f);
            }
            u32 self_size = vector_only || scc.size() != 1 || !recursive[id(f)] ? 0 : code_size(*f);
            for (int round = 0;
                 self_size && round < self_inline_rounds && !(f->attrs & FnAttr::NoInline) && !f->calls_setjmp
                 && (round ? code_size(*f) <= self_inline_grown_one : self_size <= self_inline_limit);
                 ++round) {
                Vec<Inst*> self;
                bool others = false, memory = false;
                for (Inst* i : insts_of(*f)) {
                    if (i->op == Op::Call) {
                        if (i->callee == f) self.push_back(i);
                        else others = true;
                    }
                    memory |= i->op == Op::Load || i->op == Op::Store;
                }
                if (self.empty() || self.size() > 2 || (round >= self_inline_rounds_any && others)
                    || (round && (self.size() > 1 || others || memory) && code_size(*f) > self_inline_grown))
                    break;
                {
                    for (Inst* c : self) {
                        Inliner rec(*f);
                        rec.inline_call(c);
                        rec.finish();
                    }
                    cleanup_function(m, *f);
                    any_change = 1;
                }
            }
        };
        if ((vector_only || split) && scc.size() > 1) {
            Vec<UnorderedMap<u32, i32>> deltas(scc.size());
            Vec<u8> changed(scc.size(), 0);
            for (u8 round = 0; round < 6; ++round) {
                Vec<DeferredTask*> tasks;
                for (usize k = 0; k < scc.size(); ++k)
                    if ((late.empty() ? 0 : late[k]) == round)
                        tasks.push_back(helpers.defer([&, k] { process_member(scc[k], deltas[k], changed[k]); }));
                for (DeferredTask* t : tasks) helpers.wait(t);
            }
            for (usize k = 0; k < scc.size(); ++k) {
                if (member_intrinsic[k]) intrinsic[id(scc[k])] = 1;
                for (auto [key, d] : deltas[k]) scc_delta[key] += d;
                scc_changed[s] |= changed[k];
            }
        } else {
            for (Function* f : scc)
                if (f != flat) process_member(f, scc_delta, scc_changed[s]);
            if (flat) process_member(flat, scc_delta, scc_changed[s]);
        }

        for (DeferredTask* t : cleanups) helpers.wait(t);
        if (!scc_changed[s]) return;
        if (vector_only && none_of(scc, [&](Function* f) { return intrinsic[id(f)] || forced(f); }))
            return;
        if (scc.size() == 1) return finish_function(scc[0]);
        Vec<DeferredTask*> finish;
        for (Function* f : scc) finish.push_back(helpers.defer([&, f] { finish_function(f, false); }));
        for (DeferredTask* t : finish) helpers.wait(t);
        if (!vector_only)
            for (Function* f : scc) compute_float_leaf(f);
    };
    auto list_uses = [&m](Function& f) {
        list_calls_and_global_uses(f, m.globals.size());
    };
    auto process_and_list = [&](usize s, TaskQueue& helpers) {
        process(s, helpers);
        if (vector_only) return;
        const Vec<Function*>& scc = sccs[s];
        if (scc.size() == 1) return list_uses(*scc[0]);
        Vec<DeferredTask*> lists;
        for (Function* f : scc) lists.push_back(helpers.defer([&, f] { list_uses(*f); }));
        for (DeferredTask* t : lists) helpers.wait(t);
    };
    Vec<Vec<u32>> waves(levels);
    for (usize s = 0; s < sccs.size(); ++s) waves[level[s]].push_back(u32(s));
    for (Vec<u32>& wave : waves) {
        u64 work = 0;
        Vec<u32> order = largest_first(
            wave.size(),
            [&](usize k) {
                u64 w = 0;
                for (Function* f : sccs[wave[k]]) {
                    w += vector_only || size_of[id(f)] >= 1u << 20 ? function_size(*f) : size_of[id(f)];
                    for (u32 g : callee_ids[id(f)]) w += min(size_of[g], hinted_limit);
                }
                return w;
            },
            work
        );
        for (u32& k : order) k = wave[k];
        usize tasks = 0;
        for (u32 s : wave)
            if (sccs[s].size() > 1) tasks += sccs[s].size();
        parallel_for_with_tasks(order, work * work_ns, tasks, process_and_list);
        for (u32 s : wave) {
            for (auto [k, d] : site_delta[s]) call_sites[k] = u32(i64(call_sites[k]) + d);
            site_delta[s] = {};
            for (u32 k : dead_delta[s]) ++dead_sites[k];
            dead_delta[s] = {};
        }
    }
    bool any = any_of(scc_changed, [](u8 c) { return c != 0; });
    if (vector_only && !any) return false;
    Vec<Vec<Inst*>> guard_calls(vector_only ? 0 : m.funcs.size());
    Vec<Vec<Function*>> callees(m.funcs.size());
    Vec<u8> may_guard(guard_calls.size(), 0);
    auto guarded = [&](usize k) { return !guard_calls[k].empty() && guard_calls[k].size() <= 8; };
    Vec<u8> changed_at;
    if (vector_only) {
        changed_at.assign(m.funcs.size(), 0);
        for (usize s = 0; s < sccs.size(); ++s)
            if (scc_changed[s])
                for (Function* f : sccs[s])
                    if (u32 p = calls.position(f); p < changed_at.size()) changed_at[p] = 1;
                    else changed_at.clear();
    }
    for_each_function(m, m.funcs, [&](Function& f, usize k) {
        if (!changed_at.empty() && !changed_at[k] && calls.position(&f) == k) {
            callees[k] = std::move(calls.every_listed(k));
            return;
        }
        if (vector_only) {
            for (Inst* i : insts_of(f))
                if (i->op == Op::Call) callees[k].push_back(i->callee);
            return;
        }
        check_calls(f);
        for (Inst* i : f.calls) {
            callees[k].push_back(i->callee);
            if (recursive[id(i->callee)] && i->callee->blocks.size() > 1 && !(i->callee->attrs & FnAttr::NoInline)
                && !i->callee->calls_setjmp && inlining_edge(i, &f))
                guard_calls[k].push_back(i);
        }
        if (!guarded(k)) return;
        Inliner::GuardPlan plan;
        for (Inst* c : guard_calls[k])
            if (Inliner::plan_guard(c, guard_clone, plan)) {
                may_guard[k] = 1;
                break;
            }
    });
    UnorderedSet<const Function*> changed_here;
    Vec<u32> last_read(n + 1, 0);
    for (usize k = 0; k < guard_calls.size(); ++k)
        if (guarded(k))
            for (Inst* c : guard_calls[k]) last_read[id(c->callee)] = u32(k);
    Vec<Function*> later;
    Vec<u8> no_plan(n + 1, 0);
    for (usize k = 0; k < guard_calls.size(); ++k) {
        Function* f = m.funcs[k];
        if (!guarded(k)) continue;
        if (!may_guard[k] && (changed_here.empty() || none_of(guard_calls[k], [&](const Inst* c) {
                return changed_here.contains(c->callee);
            })))
            continue;
        Inliner guard_inl(*f);
        bool did = false;
        for (Inst* c : guard_calls[k]) {
            u8& failed = no_plan[id(c->callee)];
            if (failed && c->callee != f) continue;
            failed = !guard_inl.guard_inline(c, guard_clone);
            did |= !failed;
        }
        if (did) {
            guard_inl.finish();
            changed_here.insert(f);
            no_plan[id(f)] = 0;
            if (last_read[id(f)] > k) cleanup_function(m, *f);
            else later.push_back(f);
            any = true;
        }
    }
    for_each_function(m, later, [&](Function& f) { cleanup_function(m, f); });
    auto rescan = [&](usize k) {
        callees[k].clear();
        list_uses(*m.funcs[k]);
        for (Inst* i : m.funcs[k]->calls) callees[k].push_back(i->callee);
    };
    if (!changed_here.empty())
        parallel_runs(m.funcs.size(), 64, m.funcs.size() * 8 * work_ns, [&](usize, usize begin, usize end) {
            for (usize k = begin; k < end; ++k)
                if (changed_here.contains(m.funcs[k])) rescan(k);
        });
    if (!vector_only) {
        auto deferred = [&](const Inst* c) {
            const Function* g = c->callee;
            if (!g || !g->is_runtime || g->blocks.empty()) return false;
            bool arg = any_of(c->ops, [](const Inst* o) { return o->op == Op::Arg; });
            if (is_strlen(g)) return may_copy_body(*g) && c->ops.size() == 1 && arg;
            return arg && !lowers_with_literal(m, c)
                && (g->name == "strcmp" || g->name == "strncmp" || g->name == "strcpy" || g->name == "stpcpy");
        };
        mark_reachable(m, callees, &calls.positions());
        Vec<Function*> kept;
        Vec<Vec<Inst*>> kept_calls;
        UnorderedMap<const Function*, u32> kept_pos;
        Vec<usize> kept_at;
        for (usize k = 0; k < m.funcs.size(); ++k) {
            Function* f = m.funcs[k];
            Vec<Inst*> cs;
            if (f->is_runtime && f->reachable) {
                check_calls(*f);
                for (Inst* i : f->calls)
                    if (deferred(i)) cs.push_back(i);
            }
            if (cs.empty()) continue;
            kept_pos.emplace(f, u32(kept.size()));
            kept.push_back(f);
            kept_at.push_back(k);
            kept_calls.push_back(std::move(cs));
        }
        Vec<u8> done(kept.size(), 0);
        for (usize left = kept.size(); left;) {
            Vec<Function*> wave;
            for (usize k = 0; k < kept.size(); ++k)
                if (!done[k] && none_of(kept_calls[k], [&](const Inst* c) {
                        auto it = kept_pos.find(c->callee);
                        return it != kept_pos.end() && it->second != k && !done[it->second];
                    }))
                    wave.push_back(kept[k]);
            if (wave.empty())
                for (usize k = 0; k < kept.size() && wave.empty(); ++k)
                    if (!done[k]) wave.push_back(kept[k]);
            for_each_function(m, wave, [&](Function& f) {
                Inliner inl(f);
                for (Inst* c : kept_calls[kept_pos.find(&f)->second]) inl.inline_call(c);
                inl.finish();
                cleanup_function(m, f);
            });
            for (Function* f : wave) done[kept_pos.find(f)->second] = 1;
            left -= wave.size();
        }
        for (usize k : kept_at) rescan(k);
        any |= !kept.empty();
    }
    if (!late_calls.empty()) {
        Vec<Function*> lates;
        for (Function* f : m.funcs)
            if (f->late_size) lates.push_back(f);
        for_each_function(m, lates, [&](Function& f) {
            Vec<Inst*> cs;
            auto collect = [&] {
                cs.clear();
                for (Inst* i : insts_of(f))
                    if (i->op == Op::Call && late_calls.contains(i) && i->callee->is_runtime
                        && (i->callee->attrs & FnAttr::Const))
                        cs.push_back(i);
            };
            collect();
            bool twice = any_of(cs, [&](const Inst* c) {
                return count_if(cs, [&](const Inst* d) { return d->callee == c->callee; }) > 1;
            });
            number_blocks(f);
            bool loop = any_of(cs, [&](const Inst* c) { return on_cycle(f, c->block); });
            if (twice || loop) {
                local_value_numbering(m, f);
                if (loop && hoist_loop_invariants(m, f)) simplify_cfg(f);
                collect();
            }
            inline_call_sites(f, cs);
        });
        for (usize k = 0; k < m.funcs.size(); ++k)
            if (m.funcs[k]->late_size) rescan(k), m.funcs[k]->late_size = 0;
        any |= !lates.empty();
    }
    if (!any) return false;
    drop_uncalled_functions(m, callees, &calls.positions());
    m.global_uses_ready = !vector_only;
    return !vector_only || vector_inlined;
}

static void mark_reachable(Module& m, const Vec<Vec<Function*>>& callees, const FuncPositions* known_pos) {
    FuncPositions own;
    if (!known_pos)
        for (usize k = 0; k < m.funcs.size(); ++k) own.emplace(m.funcs[k], u32(k));
    const FuncPositions& pos = known_pos ? *known_pos : own;
    Vec<Function*> work;
    for (Function* f : m.funcs) {
#if FTLC_CUDA
        f->reachable = f == m.main || f->kernel || m.device_links.contains(f)
            || (f->name == "__ftl_exit" && machine.has_exit)
#else
        f->reachable = f == m.main || f->name == "__ftl_exit"
#endif
            || (!target_start_hook.empty() && f->name == target_start_hook)
            || (stack_protector && (f->name == "__stack_chk_fail" || f->name == "__ftl_ssp_init"))
            || (glibc_bridge && f->name == "__ftl_glibc_bridge_start")
            || (!m.main && !f->is_runtime && !(f->attrs & FnAttr::Internal));
        if (f->reachable) work.push_back(f);
    }
    auto visit = [&](Function* g) {
        if (g->reachable) return;
        g->reachable = true;
        work.push_back(g);
    };
    for (const auto& [w, name] : m.host_exports) visit(w);
    for (const auto& [address, f] : m.callbacks) visit(f);
  again:
    while (!work.empty()) {
        Function* f = take_back(work);
        for (Function* g : f->fnptr_table) visit(g);
        if (auto it = pos.find(f); it != pos.end()) {
            for (Function* g : callees[it->second]) visit(g);
        } else {
            for (Inst* i : insts_of(*f))
                if (i->op == Op::Call) visit(i->callee);
        }
    }
    if (m.asm_fixes) {
        for (const auto& [f, fixes] : *m.asm_fixes)
            if (f->reachable)
                for (const AsmFix& x : fixes)
                    if (x.fn) visit(x.fn);
        if (!work.empty()) goto again;
    }
}

void drop_uncalled_functions(Module& m, const Vec<Vec<Function*>>& callees, const FuncPositions* known_pos) {
    mark_reachable(m, callees, known_pos);
    Vec<Function*> dropped;
    for (Function* f : m.funcs)
        if (!f->reachable) dropped.push_back(f);
    for_each_function(m, dropped, [](Function& f) { release_body(f); });
    erase_if(m.funcs, [](Function* f) { return !f->reachable; });
}

}
