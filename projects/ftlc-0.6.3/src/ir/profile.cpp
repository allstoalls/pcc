// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "support/hash.h"

namespace Ftl::IR {

namespace {

bool counted(const Function* f) {
    if (f->blocks.empty() || f->naked_asm) return false;
    if (!f->c_runtime) return true;
    if ((f->attrs & FnAttr::Const) || f->blocks.size() == 1) return false;
    //@names-reported (parts of names, compared)
    for (StringView part : {"_prof_", "exit", "thread", "tls", "tcb", "host", "init", "start", "clone", "lock", "signal",
                            "jmp", "auxval", "fork", "mutex", "futex", "stack", "unwind", "statics", "me_get"})
        if (f->name.find(part) != String::npos) return false;
    //@end
    return true;
}

constexpr char magic[] = "FTLPROF3";
struct Header {
    char magic[8];
    u64 functions, blocks, counters, names, flow;
};
struct Record {
    u64 shape;
    u32 blocks, counters, name, flow;
};
static_assert(sizeof(Header) == 48 && sizeof(Record) == 24);

u32 compare_order(const Inst* c) {
    auto source = [](const Inst* o) {
        for (int k = 0; k < 4 && !o->ops.empty() && !is_compare(o->op) && o->op != Op::Phi && o->op != Op::Call; ++k) o = o->ops[0];
        return o;
    };
    const Inst *x = source(c->ops[0]), *y = source(c->ops[1]);
    if (x->op != y->op) return u32(x->op) << 8 | u32(y->op);
    bool named = x->op == Op::GlobalAddr || x->op == Op::Arg;
    return x->op == Op::Const ? 0 : named ? 1 + (x->imm > y->imm) : 1 + (x->id > y->id);
}

u64 shape_of(const Function& f) {
    Hasher h;
    h.add_u64(f.blocks.size());
    for (const Block* b : f.blocks) {
        const Inst* t = b->terminator();
        const Inst* c = t && t->op == Op::CondBr && !t->ops.empty() ? t->ops[0] : nullptr;
        h.add_u64(u64(t ? t->op : Op::Unreachable) | u64(b->succs.size()) << 16
                  | u64(c && is_compare(c->op) ? (u32(c->op) + 1) | compare_order(c) << 8 : 0) << 40);
        for (const Block* s : b->succs) h.add_u64(u64(s->id));
    }
    return h.finish().lo;
}

u32 block_mark(const Block* b) {
    u64 h = b->succs.size() + 1;
    auto put = [&](u64 v) { h = std::rotl((h ^ v) * 0x9e3779b97f4a7c15ull, 29); };
    for (const Inst* i : b->insts) {
        if (i->op == Op::Const) continue;
        put(u64(i->op) | u64(i->ty) << 8 | u64(i->mem) << 16 | u64(is_compare(i->op) ? compare_order(i) : 0) << 24);
        if (i->op == Op::Call && i->callee)
            for (usize k = 0; k < i->callee->name.size(); k += 8) {
                u64 w = 0;
                std::memcpy(&w, i->callee->name.data() + k, min<usize>(8, i->callee->name.size() - k));
                put(w);
            }
    }
    return u32(h ^ h >> 32);
}

struct Flow {
    Vec<u32> first, to;
    Vec<u8> multi;
    usize blocks() const { return multi.size(); }
};

Flow flow_of(const Function& f) {
    Flow w;
    w.first.push_back(0);
    for (const Block* b : f.blocks) {
        const auto& s = b->succs;
        bool two = s.size() == 2 && b->terminator()->op == Op::CondBr;
        w.multi.push_back(s.size() > 1 && !two);
        usize at = w.to.size();
        for (const Block* x : s) w.to.push_back(u32(x->id));
        std::sort(w.to.begin() + (two ? w.to.size() : at), w.to.end());
        w.to.resize(usize(std::unique(w.to.begin() + at, w.to.end()) - w.to.begin()));
        w.first.push_back(u32(w.to.size()));
    }
    return w;
}

struct Arc {
    u32 from, to, edge, depth;
    bool counted;
};

struct Plan {
    Vec<u32> measured;
    Vec<Arc> arcs;
    usize counters = 0;
};

Plan plan_counters(const Flow& w) {
    const u32 n = u32(w.blocks()), none = ~0u;
    Plan p;
    Vec<u8> measured(n, 0), entered(n, 0);
    Vec<i32> depth(n + 1, 0);
    for (u32 b = 0; b < n; ++b)
        for (u32 e = w.first[b]; e < w.first[b + 1]; ++e) {
            u32 s = w.to[e];
            entered[s] = 1, measured[s] |= w.multi[b];
            if (s <= b) ++depth[s], --depth[b + 1];
        }
    for (u32 b = 0; b < n; ++b) {
        if (b) depth[b] += depth[b - 1];
        measured[b] |= !b || !entered[b];
        if (measured[b]) p.measured.push_back(b);
    }
    for (u32 b = 0; b < n; ++b) {
        u32 lo = w.first[b], hi = w.first[b + 1];
        if (w.multi[b] || lo == hi) {
            p.arcs.push_back({b, n, none, u32(depth[b]) * 2, false});
            continue;
        }
        for (u32 e = lo; e < hi; ++e) {
            u32 s = w.to[e];
            p.arcs.push_back({b, measured[s] ? n : s, e, u32(min(depth[b], depth[s])) * 2 + (hi - lo > 1), false});
        }
    }
    Vec<u32> order(p.arcs.size()), up(n + 1);
    for (u32 k = 0; k < order.size(); ++k) order[k] = k;
    for (u32 k = 0; k <= n; ++k) up[k] = k;
    stable_sort(order, [&](u32 a, u32 b) { return p.arcs[a].depth > p.arcs[b].depth; });
    auto root = [&](u32 x) {
        while (up[x] != x) x = up[x] = up[up[x]];
        return x;
    };
    for (u32 k : order) {
        u32 x = root(p.arcs[k].from), y = root(p.arcs[k].to);
        if (x == y) p.arcs[k].counted = true;
        else up[x] = y;
    }
    p.counters = p.measured.size();
    for (const Arc& a : p.arcs) p.counters += a.counted;
    return p;
}

template <class Count>
void solve(const Flow& w, const Plan& p, Count count, Vec<u64>& block, Vec<u64>& edge) {
    const u32 n = u32(w.blocks());
    usize k = 0, m = p.arcs.size();
    block.assign(n, 0), edge.assign(w.to.size(), 0);
    Vec<u64> in(n + 1, 0), out(n + 1, 0), value(m, 0);
    Vec<u32> open(n + 1, 0), first(n + 2, 0), at(2 * m), work;
    for (u32 b : p.measured) in[b] = count(k++);
    for (const Arc& a : p.arcs) ++first[a.from + 1], ++first[a.to + 1];
    for (u32 b = 0; b <= n; ++b) first[b + 1] += first[b];
    Vec<u32> fill(first.begin(), first.end() - 1);
    for (u32 a = 0; a < m; ++a) {
        const Arc& x = p.arcs[a];
        at[fill[x.from]++] = a, at[fill[x.to]++] = a;
        if (!x.counted) ++open[x.from], ++open[x.to];
        else value[a] = count(k++), out[x.from] += value[a], in[x.to] += value[a];
    }
    Vec<u8> done(m, 0);
    for (u32 b = 0; b < n; ++b)
        if (open[b] == 1) work.push_back(b);
    while (!work.empty()) {
        u32 b = take_back(work);
        if (open[b] != 1) continue;
        u32 e = first[b];
        while (p.arcs[at[e]].counted || done[at[e]]) ++e;
        const Arc& x = p.arcs[at[e]];
        u64 v = x.from == b ? in[b] - min(in[b], out[b]) : out[b] - min(out[b], in[b]);
        done[at[e]] = 1, value[at[e]] = v, out[x.from] += v, in[x.to] += v;
        --open[b];
        if (u32 o = x.from == b ? x.to : x.from; --open[o] == 1 && o != n) work.push_back(o);
    }
    for (u32 b = 0; b < n; ++b) block[b] = in[b];
    for (u32 a = 0; a < m; ++a)
        if (p.arcs[a].edge != ~0u) edge[p.arcs[a].edge] = value[a];
}

void set_shares(Function& f, const Flow& w, const Vec<u64>& value) {
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || b->succs.size() != 2 || b->succs[0] == b->succs[1]) continue;
        u64 x = value[w.first[b->id]], y = value[w.first[b->id] + 1];
        if (x | y) set_taken_share(t, f32(f64(x) / (f64(x) + f64(y))));
    }
}

String describe(const Module& m, u64& counters) {
    Header h = {};
    std::memcpy(h.magic, magic, 8);
    String records, marks, flow, names;
    for (Function* f : m.funcs) {
        if (!counted(f)) continue;
        number_blocks(*f);
        Flow w = flow_of(*f);
        usize width = w.blocks() < 0x7fff ? 2 : 4, start = flow.size();
        auto put = [&](u32 v) { flow.append(reinterpret_cast<const char*>(&v), width); };
        for (usize b = 0; b < w.blocks(); ++b) {
            put((w.first[b + 1] - w.first[b]) << 1 | w.multi[b]);
            for (u32 e = w.first[b]; e < w.first[b + 1]; ++e) put(w.to[e]);
        }
        Record r = {shape_of(*f), u32(f->blocks.size()), u32(plan_counters(w).counters), u32(f->name.size()),
                    u32(flow.size() - start)};
        records.append(reinterpret_cast<const char*>(&r), sizeof r);
        for (const Block* b : f->blocks) {
            u32 k = block_mark(b);
            marks.append(reinterpret_cast<const char*>(&k), 4);
        }
        names += f->name;
        h.functions++, h.blocks += r.blocks, h.counters += r.counters;
    }
    if (h.blocks & 1) marks.append(4, '\0');
    names.resize((names.size() + 7) / 8 * 8, ' ');
    flow.resize((flow.size() + 7) / 8 * 8, '\0');
    h.names = names.size(), h.flow = flow.size(), counters = h.counters;
    return String(reinterpret_cast<const char*>(&h), sizeof h) + records + marks + flow + names;
}

struct Recorded {
    u64 shape;
    const char *marks, *counts, *flow;
    u32 blocks, counters, flow_size;
    bool taken = false;
    bool read_flow(Flow& w) const {
        const char *p = flow, *end = p + flow_size;
        usize width = blocks < 0x7fff ? 2 : 4;
        u32 v = 0;
        auto get = [&] {
            if (usize(end - p) < width) return false;
            v = 0, std::memcpy(&v, p, width), p += width;
            return true;
        };
        w.first.push_back(0);
        for (u32 b = 0; b < blocks; ++b) {
            if (!get()) return false;
            u32 k = v >> 1;
            w.multi.push_back(v & 1);
            if (!(v & 1) && k > 2) return false;
            for (; k; --k) {
                if (!get() || v >= blocks) return false;
                w.to.push_back(v);
            }
            w.first.push_back(u32(w.to.size()));
        }
        return p == end;
    }
    u32 mark(usize k) const {
        u32 v;
        std::memcpy(&v, marks + 4 * k, 4);
        return v;
    }
    u64 count(usize k) const {
        u64 v;
        std::memcpy(&v, counts + 8 * k, 8);
        return v;
    }
};

bool parse(const String& file, UnorderedMap<StringView, Vec<Recorded>>& out) {
    Header h;
    if (file.size() < sizeof h) return false;
    std::memcpy(&h, file.data(), sizeof h);
    usize left = file.size() - sizeof h;
    if (std::memcmp(h.magic, magic, 8) != 0 || h.functions > left / sizeof(Record) || h.blocks > left / 12
        || h.counters > left / 8 || h.names > left || h.flow > left) return false;
    usize records = h.functions * sizeof(Record), marks = (h.blocks + 1) / 2 * 8;
    if (records + marks + h.flow + h.names + 8 * h.counters != left) return false;
    const char *r = file.data() + sizeof h, *k = r + records, *w = k + marks, *n = w + h.flow, *c = n + h.names;
    u64 blocks = 0, counters = 0, names = 0, flow = 0;
    for (u64 i = 0; i < h.functions; ++i) {
        Record x;
        std::memcpy(&x, r + i * sizeof x, sizeof x);
        if (x.blocks > h.blocks - blocks || x.counters > h.counters - counters || x.name > h.names - names
            || x.flow > h.flow - flow) return false;
        out[StringView(n + names, x.name)].push_back({x.shape, k + 4 * blocks, c + 8 * counters, w + flow, x.blocks, x.counters, x.flow});
        blocks += x.blocks, counters += x.counters, names += x.name, flow += x.flow;
    }
    return blocks == h.blocks && counters == h.counters;
}

bool align(Function& f, const Recorded& r) {
    usize n = f.blocks.size(), o = r.blocks, lo = 0, tail = 0, hits = 0;
    if (!o) return false;
    Flow w;
    if (!r.read_flow(w)) return false;
    Plan plan = plan_counters(w);
    if (plan.counters != r.counters) return false;
    Vec<u64> old, edge;
    solve(w, plan, [&](usize k) { return r.count(k); }, old, edge);
    Vec<u32> mark(n);
    Vec<i32> from(n, -1);
    for (usize k = 0; k < n; ++k) mark[k] = block_mark(f.blocks[k]);
    auto same = [&](usize a, usize b) { return mark[a] == r.mark(b); };
    while (lo < min(n, o) && same(lo, lo)) from[lo] = i32(lo), ++lo;
    while (tail < min(n, o) - lo && same(n - 1 - tail, o - 1 - tail)) ++tail, from[n - tail] = i32(o - tail);
    usize a = n - lo - tail, b = o - lo - tail;
    if (a && b && a * b <= usize{1} << 20) {
        Vec<u16> best((a + 1) * (b + 1), 0);
        auto at = [&](usize x, usize y) -> u16& { return best[x * (b + 1) + y]; };
        for (usize x = a; x-- > 0;)
            for (usize y = b; y-- > 0;)
                at(x, y) = same(lo + x, lo + y) ? u16(at(x + 1, y + 1) + 1) : max(at(x + 1, y), at(x, y + 1));
        for (usize x = 0, y = 0; x < a && y < b;)
            if (same(lo + x, lo + y)) from[lo + x++] = i32(lo + y++);
            else if (at(x + 1, y) >= at(x, y + 1)) ++x;
            else ++y;
    }
    for (i32 k : from) hits += k >= 0;
    if (hits * 2 < n) return false;
    from[0] = 0;
    for (usize k = 0; k < n; ++k) f.blocks[k]->count = from[k] >= 0 ? old[from[k]] : 0;
    if (!f.blocks[0]->count) return true;
    auto known = [&](const Block* x) { return from[x->id] != -1; };
    for (int round = 0; round < 4; ++round)
        for (Block* x : f.blocks) {
            if (from[x->id] >= 0) continue;
            u64 sum = 0;
            bool any = false;
            for (const Block* p : x->preds) {
                if (!known(p)) continue;
                u64 rest = p->count, open = 0;
                for (const Block* s : p->succs)
                    if (s == x || from[s->id] < 0) ++open;
                    else if (s->preds.size() == 1) rest -= min(rest, s->count);
                sum += rest / max<u64>(open, 1), any = true;
            }
            if (any) x->count = max<u64>(sum, 1), from[x->id] = -2;
        }
    for (Block* x : f.blocks)
        if (from[x->id] == -1) x->count = 1;
    return true;
}

}

void instrument_profile(Module& m, const String& path) {
    m.global_uses_ready = false;
    for (Function* f : m.funcs) f->lowered_scan = 0;
    UnorderedMap<StringView, Function*> rt;
    for (Function* f : m.funcs)
        if (f->is_runtime && !f->blocks.empty()) rt[f->name] = f;
    Function* flush = rt["__ftl_prof_flush"];
    if (!flush || !rt["__ftl_exit"] || !m.main) return;
    u64 n = 0;
    String d = describe(m, n);
    auto global = [&](const char* name, u64 size) {
        Global g;
        g.name = name;
        g.size = u32(size);
        m.globals.push_back(std::move(g));
        return i64(m.globals.size() - 1);
    };
    i64 counts = global("__ftl_prof_counts", 8 * (n + 1)), total = global("__ftl_prof_total", 8 * (n + 1));
    i64 desc = global("__ftl_prof_desc", d.size()), str = i64(m.strings.size());
    m.globals[counts].tls = true;
    m.globals.back().data.assign(d.begin(), d.end());
    m.globals.back().zero = false, m.globals.back().readonly = true;
    m.strings.push_back(path);
    m.string_used.push_back(true);
    auto addr = [](IRBuilder& B, Op op, i64 index) {
        Inst* a = B.make(op, ptr_ty);
        set_imm(a, index);
        return a;
    };
    auto start = [](Block* b) {
        usize at = 0;
        while (at < b->insts.size() && (b->insts[at]->op == Op::Phi || b->insts[at]->op == Op::Alloca)) ++at;
        for (usize i = at; i < b->insts.size(); ++i)
            if (b->insts[i]->op == Op::Arg) at = i + 1;
        return at;
    };
    auto call = [&](Function* f, Inst* before, Function* callee, StringView args) {
        if (!f || !callee) return;
        IRBuilder B = before ? IRBuilder(*f).before(before) : IRBuilder(*f).at_index(f->blocks[0], start(f->blocks[0]));
        Vec<Inst*> ops;
        for (char a : args)
            if (a == 'a') ops.push_back(*find_if(f->blocks[0]->insts, [](const Inst* i) { return i->op == Op::Arg; }));
            else ops.push_back(a == 'c'   ? addr(B, Op::GlobalAddr, counts)
                             : a == 't' ? addr(B, Op::GlobalAddr, total)
                             : a == 'd' ? addr(B, Op::GlobalAddr, desc)
                             : a == 'p' ? addr(B, Op::StrAddr, str)
                                        : B.constant(callee->params[ops.size()], i64(a == 'n' ? n : d.size())));
        Inst* c = B.make(Op::Call, Ty::None);
        c->callee = callee;
        set_operands(c, ops.begin(), ops.end());
    };
    u64 k = 0;
    for (Function* f : m.funcs) {
        if (!counted(f)) continue;
        number_blocks(*f);
        Flow w = flow_of(*f);
        Plan plan = plan_counters(w);
        Vec<Block*> blocks = f->blocks, places;
        for (u32 b : plan.measured) places.push_back(blocks[b]);
        for (const Arc& a : plan.arcs) {
            if (!a.counted) continue;
            Block* b = blocks[a.from];
            if (a.edge == ~0u || w.first[a.from + 1] - w.first[a.from] == 1) places.push_back(b);
            else if (Block* s = blocks[w.to[a.edge]]; s->preds.size() == 1) places.push_back(s);
            else places.push_back(split_edge(*f, b, a.edge - w.first[a.from]));
        }
        for (Block* b : places) {
            IRBuilder B = IRBuilder(*f).at_index(b, start(b));
            Inst* p = B.offset(addr(B, Op::GlobalAddr, counts), i64(8 * k++));
            B.store(Ty::I64, p, B.make(Op::Add, Ty::I64, {B.load(Ty::I64, Ty::I64, p), B.constant(Ty::I64, 1)}));
        }
    }
    call(m.main, nullptr, rt["__ftl_prof_thread"], "cn");
    call(rt["__ftl_thread_main"], nullptr, rt["__ftl_prof_thread"], "cn");
    auto before = [&](const char* name, auto&& at, Function* callee, StringView args) {
        Function* f = rt[name];
        if (!f) return;
        Vec<Inst*> found;
        for (Inst* i : insts_of(*f))
            if (at(i)) found.push_back(i);
        for (Inst* i : found) call(f, i, callee, args);
    };
    auto calls = [](const Inst* i, StringView name) { return i->op == Op::Call && i->callee && i->callee->name == name; };
    //@names-reported
    constexpr StringView owner_exit = "__ftl_owner_exit", fork_after = "__ftl_fork_after";
    constexpr StringView exec_nr = "__FTL_NR_execve", syscall = "__ftl_syscall", wasi_exit = "__ftl_wasi_exit";
    constexpr const char* exits[] = {"quick_exit", "_exit", "_Exit", "execve", "fexecve"};
    //@end
    before("__ftl_thread_exit", [&](const Inst* i) { return calls(i, owner_exit); }, rt["__ftl_prof_thread_exit"],
           "ctn");
    call(rt[fork_after], nullptr, rt["__ftl_prof_fork"], "ctna");
    auto exits_here = [&](const Inst* i) {
        return i->op == Op::Syscall || calls(i, "__FTL_NR_exit_group") || calls(i, exec_nr) || calls(i, syscall)
            || calls(i, wasi_exit);
    };
    before("__ftl_exit", exits_here, flush, "dstnp");
    for (const char* name : exits) before(name, exits_here, flush, "dstnp");
}

ProfileUse attach_profile(Module& m, const String& path) {
    ProfileUse use;
    String file;
    read_regular_file(path, file);
    UnorderedMap<StringView, Vec<Recorded>> recorded;
    use.state = file.empty()            ? ProfileUse::Absent
              : parse(file, recorded)   ? ProfileUse::Used
              : file.starts_with("FTLPROF") ? ProfileUse::Old
                                          : ProfileUse::Unreadable;
    if (use.state == ProfileUse::Used) {
        Vec<Function*> changed;
        for (Function* f : m.funcs) {
            if (!counted(f)) continue;
            number_blocks(*f);
            auto it = recorded.find(f->name);
            if (it == recorded.end()) {
                ++use.fresh;
                continue;
            }
            u64 shape = shape_of(*f);
            Flow w = flow_of(*f);
            Plan plan = plan_counters(w);
            auto r = find_if(it->second, [&](const Recorded& x) {
                return !x.taken && x.shape == shape && x.blocks == f->blocks.size() && x.counters == plan.counters;
            });
            if (r == it->second.end()) {
                changed.push_back(f);
                continue;
            }
            r->taken = f->profiled = true;
            Vec<u64> block, edge;
            solve(w, plan, [&](usize k) { return r->count(k); }, block, edge);
            for (usize k = 0; k < f->blocks.size(); ++k) f->blocks[k]->count = block[k];
            set_shares(*f, w, edge);
            ++use.exact;
        }
        for (Function* f : changed) {
            Vec<Recorded>& v = recorded.find(f->name)->second;
            auto r = find_if(v, [](const Recorded& x) { return !x.taken; });
            if (r != v.end() && align(*f, *r)) r->taken = f->profiled = true, ++use.close;
            else ++use.lost;
        }
        if (!use.exact && !use.close) use.state = ProfileUse::Foreign;
        m.profiled = use.exact || use.close;
        f64 all = 0;
        auto weight = [](const Function* f) {
            f64 w = 0;
            for (const Block* b : f->blocks) w += f64(b->count) * f64(b->insts.size());
            return w;
        };
        for (const Function* f : m.funcs)
            if (f->profiled) all += weight(f);
        for (Function* f : m.funcs)
            if (f->profiled && f->c_runtime && weight(f) < all / 256) {
                f->profiled = false;
                for (Block* b : f->blocks) {
                    b->count = 0;
                    if (Inst* t = b->terminator(); t && t->op == Op::CondBr) set_taken_share(t, -1);
                }
            }
        for (Function* f : m.funcs)
            if (f->profiled)
                for (Block* b : f->blocks) {
                    if (!b->count || (!b->cold && !b->hint_cold)) continue;
                    u64 from = 0;
                    for (const Block* p : b->preds) from = max(from, p->count);
                    if (b->count > from / 8) b->cold = b->hint_cold = false;
                }
    }
    if (const char* e = std::getenv("FTLC_PGO_DEBUG"); e && *e)
        std::fprintf(stderr, "ftlc: profile %s: %s: %u functions unchanged, %u changed, %u lost, %u new\n", path.c_str(),
                     use.state == ProfileUse::Absent ? "absent" : use.state == ProfileUse::Used ? "used" : "ignored",
                     use.exact, use.close, use.lost, use.fresh);
    return use;
}

}
