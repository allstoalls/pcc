// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include <cstring>
#include <mutex>

#include "backend/backend.h"
#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/passes.h"
#include "plugin/plugin.h"
#include "support/diag.h"

namespace Ftl::IR::Facts {

bool on = false;

namespace {

u32 line_of(const Function& f, const Inst* i) {
    auto id = usize(i->id);
    return i->id >= 0 && id < f.lines.size() ? f.lines[id] & ~body_line_flag : 0;
}

struct Site {
    String callee;
    u32 line = 0;
    String why;
};
struct Refusal {
    const char* by;
    const char* why;
    const char* op;
    u32 line;
};
struct Loop {
    const Block* header;
    String why;
    const char* how = nullptr;
    Vec<Refusal> refused;
    u32 line = 0;
    bool floats = false;
};
enum Effect : u8 { Throws, Allocates, Syscalls, NumEffects };
constexpr const char* effect_names[NumEffects] = {"may_throw", "allocates", "syscall"};
struct Witness {
    bool set = false;
    u32 line = 0;
    String callee;
    String what;
};
struct Record {
    Vec<Site> inlined;
    UnorderedMap<String, String> refused;
    Vec<Loop> loops;
    bool optimized = false;
    u32 ir_after = 0;
    Vec<Site> calls;
    Vec<const Function*> callees;
    Array<Witness, NumEffects> direct;
};
Mutex mu;
UnorderedMap<const Function*, Record> records;
UnorderedMap<const Function*, u32> ir_before;

String key(const String& callee, u32 line) { return callee + "\n" + std::to_string(line); }

u32 loop_line(const Function& f, const Block* h, const Vec<const Block*>& body) {
    if (const Inst* t = h->terminator()) {
        if (t->op == Op::CondBr)
            if (u32 l = line_of(f, t->ops[0])) return l;
        if (u32 l = line_of(f, t)) return l;
    }
    for (const Block* x : body)
        for (const Inst* i : x->insts)
            if (u32 l = i->op == Op::Phi ? 0 : line_of(f, i)) return l;
    return 0;
}

String counted_loop_reason(const Block* h, const CountedLoop& c) {
    if (c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < 8)
        return "fewer than 8 iterations (left to full unrolling)";
    for (const Inst* i : h->insts) {
        if (i->op == Op::Phi && i != c.iv && (i->ty == Ty::F64 || i->ty == Ty::F32))
            return "a floating-point value carried across iterations (lanes would reorder its rounding)";
        if (i->op == Op::SDiv || i->op == Op::UDiv || i->op == Op::SRem || i->op == Op::URem)
            return "an integer division in its body (kept scalar)";
    }
    if (c.step != 1) return "its counter steps by " + std::to_string(c.step);
    return "no vectorizer takes its operations, types or dependences";
}

constexpr const char* never_returns_why = "never returns (its call is the cold path's cost)";
String fallback_reason(const Function& f, const Function* g, int level) {
    if (!g) return "indirect call";
    if (g->undefined) return "no definition in the program";
    if (level == 0) return "-O0 inlines only vector code and always_inline functions";
    if (g->attrs & FnAttr::NoInline) return "declared noinline";
    if (g->calls_setjmp) return "calls setjmp";
    if (never_returns(g) && !g->always_inline) return never_returns_why;
    if (g == &f) return "recursive (calls itself)";
    if (!g->fnptr_table.empty()) return "function-pointer dispatcher (target not known at the call)";
    if (g->fnptr_thunk) return "an arm of a function-pointer table";
    if (g->is_runtime && (g->name == "memset" || g->name == "memcpy" || g->name == "memmove"))
        return "a block copy or fill the code generator expands";
    return "not considered by the inliner (a library string call it leaves to a later rewrite, or a call made "
           "after inlining)";
}

}

void inlined(const Function& f, const Function& g, const Inst* c) {
    Guard lock(mu);
    records[&f].inlined.push_back({g.name, line_of(f, c), {}});
}

void not_inlined(const Function& f, const Function& g, const Inst* c, const char* why) {
    String k = key(g.name, line_of(f, c));
    Guard lock(mu);
    records[&f].refused[k] = why;
}

void not_inlined(const Function& f, const Function& g, const Inst* c, const SizeRefusal& r) {
    auto n = [](u32 v) { return std::to_string(v); };
    String why = r.callee >= 1u << 20 ? String("its asm pins its own frame (a system call or the stack pointer)")
        : r.recursive                 ? String("recursive (in a call cycle)")
        : never_returns(&g)           ? String(never_returns_why)
        : r.caller >= r.caller_cap ? "caller too large (" + n(r.caller) + " >= " + n(r.caller_cap) + " IR instructions)"
        : r.cold_site ? "cold call site (callee " + n(r.callee) + " > " + n(r.cold_limit) + " IR instructions)"
                      : "callee too large (" + n(r.callee) + " > " + n(r.limit) + " IR instructions"
                + (r.in_loop ? ", in a loop)" : ")");
    String k = key(g.name, line_of(f, c));
    Guard lock(mu);
    records[&f].refused[k] = std::move(why);
}

void loops_seen(const Function& f) {
    if (f.blocks.empty()) return;
    UnorderedMap<const Block*, u8> state;
    Vec<Pair<const Block*, usize>> stack{{f.blocks[0], 0}};
    Vec<const Block*> headers;
    UnorderedMap<const Block*, Vec<const Block*>> latches;
    state[f.blocks[0]] = 1;
    while (!stack.empty()) {
        auto& [b, k] = stack.back();
        if (k == b->succs.size()) {
            state[b] = 2;
            stack.pop_back();
            continue;
        }
        const Block* s = b->succs[k++];
        u8& st = state[s];
        if (st == 1) {
            Vec<const Block*>& incoming = latches[s];
            if (incoming.empty()) headers.push_back(s);
            incoming.push_back(b);
        } else if (st == 0) {
            st = 1;
            stack.push_back({s, 0});
        }
    }
    Vec<Loop> loops;
    for (const Block* h : headers) {
        UnorderedSet<const Block*> in{h};
        Vec<const Block*> body{h}, work = std::move(latches[h]);
        while (!work.empty()) {
            const Block* x = take_back(work);
            if (!in.insert(x).second) continue;
            body.push_back(x);
            for (const Block* p : x->preds) work.push_back(p);
        }
        u32 line = loop_line(f, h, body);
        String why;
        for (usize k = 0; k < body.size() && why.empty(); ++k)
            for (const Inst* i : body[k]->insts)
                if (i->op == Op::Call) {
                    why = "calls '" + (i->callee ? i->callee->name : String("?")) + "' in its body";
                    break;
                }
        CountedLoop c;
        if (!why.empty()) {
        } else if (body.size() > 1) why = "control flow in its body (" + std::to_string(body.size())
                + " blocks; the vectorizers take one block, or one if under AVX2)";
        else if (!counted_loop(const_cast<Block*>(h), c))
            why = "not a counted loop (no counter compared with a bound set before the loop)";
        else why = counted_loop_reason(h, c);
        bool floats = false;
        for (const Block* x : body)
            for (const Inst* i : x->insts)
                floats |= (i->op == Op::Load || i->op == Op::Store) && (i->mem == Ty::F32 || i->mem == Ty::F64);
        loops.push_back({h, std::move(why), nullptr, {}, line, floats});
    }
    Guard lock(mu);
    Vec<Loop>& r = records[&f].loops;
    for (Loop& l : loops)
        if (none_of(r, [&](const Loop& o) { return o.header == l.header; }))
            r.push_back(std::move(l));
}

void vectorized(const Function& f, const Block* header, const char* how) {
    u32 line = loop_line(f, header, {header});
    Guard lock(mu);
    Vec<Loop>& r = records[&f].loops;
    for (Loop& l : r)
        if (l.header == header) {
            l.how = how;
            return;
        }
    r.push_back({header, {}, how, {}, line});
}

void not_vectorized(const Function& f, const Block* header, const char* by, const char* why, const Inst* at) {
    Refusal r{by, why, at ? op_name(at->op) : nullptr, at ? line_of(f, at) : 0};
    bool float_lanes = std::strcmp(by, "float lanes") == 0;
    Guard lock(mu);
    for (Loop& l : records[&f].loops)
        if (l.header == header) {
            if (float_lanes != l.floats) return;
            erase_if(l.refused, [&](const Refusal& o) { return o.by == by; });
            l.refused.push_back(r);
            return;
        }
}

void optimized(const Module& m, const Function& f) {
    Record r;
    r.ir_after = u32(function_size(f));
    auto note = [&](Effect e, const Inst* i, String callee, String what) {
        if (u32 l = line_of(f, i); !r.direct[e].set || (!r.direct[e].line && l))
            r.direct[e] = {true, l, std::move(callee), std::move(what)};
    };
    if (f.allocator > 0) r.direct[Allocates] = {true, f.decl_line, {}, "an allocation function"};
    for (const Inst* i : insts_of(f)) {
        if (i->op == Op::Call) {
            const Vec<Inst*>& in = i->block->insts;
            bool ends = in.size() >= 2 && in.back()->op == Op::Unreachable && in[in.size() - 2] == i;
            r.calls.push_back({i->callee ? i->callee->name : String(), line_of(f, i),
                               ends ? "never returns (__builtin_unreachable follows it)" : String()});
            r.callees.push_back(i->callee);
            if (i->callee && i->callee->allocator > 0) note(Allocates, i, i->callee->name, {});
        } else if (i->op == Op::Store && m.exc_flag >= 0 && i->ops[0]->op == Op::GlobalAddr
                   && i->ops[0]->imm == m.exc_flag && i->ops[1]->is_const() && i->ops[1]->imm) {
            note(Throws, i, {}, "throw");
        } else if (i->fresh) {
            note(Allocates, i, {}, "inlined allocation");
        } else if (is_asm(i, AsmOp::Syscall)) {
            note(Syscalls, i, {},
                 !i->ops.empty() && i->ops[0]->is_const() ? "syscall " + std::to_string(i->ops[0]->imm) : "syscall");
        }
    }
    Guard lock(mu);
    Record& to = records[&f];
    to.optimized = true;
    to.ir_after = r.ir_after;
    for (Site& s : r.calls)
        if (auto it = to.refused.find(key(s.callee, s.line)); it != to.refused.end()) s.why = it->second;
    to.calls = std::move(r.calls);
    to.callees = std::move(r.callees);
    to.direct = std::move(r.direct);
}

void begin(const Module& m) {
    for (const Function* f : m.funcs) ir_before[f] = u32(function_size(*f));
}

namespace {
void put_at(String& out, u32 line) {
    const char* file;
    u32 l;
    if (!line || !diag_source_line_has(line, "") || !diag_line_file(line, &file, &l)) return;
    out += ", \"at\": ";
    out += Plugin::json_string(String(file) + ":" + std::to_string(l));
}
}

void write(const String& path, const Module& m, int level) {
    Guard lock(mu);
    usize n = m.funcs.size();
    UnorderedMap<const Function*, usize> pos;
    Vec<Record*> recs(n, nullptr);
    for (usize k = 0; k < n; ++k)
        if (auto it = records.find(m.funcs[k]); it != records.end() && it->second.optimized) {
            recs[k] = &it->second;
            pos.emplace(m.funcs[k], k);
        }
    Vec<Array<Witness, NumEffects>> eff(n);
    for (usize k = 0; k < n; ++k)
        if (recs[k]) eff[k] = recs[k]->direct;
    struct Reached {
        Witness& to;
        Witness now;
    };
    for (Vec<Reached> next;; next.clear()) {
        for (usize k = 0; k < n; ++k) {
            if (!recs[k]) continue;
            for (u8 e = 0; e < NumEffects; ++e) {
                if (eff[k][e].set) continue;
                const Record& r = *recs[k];
                for (usize c = 0; c < r.calls.size(); ++c) {
                    auto it = pos.find(r.callees[c]);
                    if (it == pos.end() || !eff[it->second][e].set) continue;
                    if (e == Throws && r.callees[c]->keeps_exc_flag) continue;
                    next.push_back({eff[k][e], {true, r.calls[c].line, r.calls[c].callee, {}}});
                    break;
                }
            }
        }
        if (next.empty()) break;
        for (Reached& x : next) x.to = std::move(x.now);
    }
    String out = "{\"ftlc_facts\": 1, \"opt\": " + std::to_string(level) + ", \"functions\": [";
    bool first_fn = true;
    for (usize k = 0; k < n; ++k) {
        if (!recs[k]) continue;
        const Function& f = *m.funcs[k];
        const Record& r = *recs[k];
        out += first_fn ? "\n" : ",\n";
        first_fn = false;
        out += "{\"name\": ";
        out += Plugin::json_string(f.name);
        String shown;
        append_shown_name(shown, f.name);
        out += ", \"shown\": ";
        out += Plugin::json_string(shown);
        put_at(out, f.decl_line);
        out += f.is_runtime ? ", \"runtime\": true" : ", \"runtime\": false";
        if (auto it = ir_before.find(&f); it != ir_before.end())
            out += ", \"ir_before\": " + std::to_string(it->second);
        Backend::Executable::CodeFacts code = Backend::Executable::code_facts(f);
        out += ", \"ir_after\": " + std::to_string(r.ir_after) + ", \"code_bytes\": " + std::to_string(code.bytes)
            + ", \"frame_bytes\": " + std::to_string(code.frame) + ", \"spill_slots\": " + std::to_string(code.spills);
        out += ",\n  \"inlined\": [";
        for (usize j = 0; j < r.inlined.size(); ++j) {
            out += j ? ", {\"callee\": " : "{\"callee\": ";
            out += Plugin::json_string(r.inlined[j].callee);
            put_at(out, r.inlined[j].line);
            out += "}";
        }
        out += "],\n  \"calls\": [";
        for (usize j = 0; j < r.calls.size(); ++j) {
            const Site& s = r.calls[j];
            out += j ? ", {\"callee\": " : "{\"callee\": ";
            out += Plugin::json_string(s.callee);
            put_at(out, s.line);
            out += ", \"why\": ";
            out += Plugin::json_string(s.why.empty() ? fallback_reason(f, r.callees[j], level) : s.why);
            out += "}";
        }
        out += "],\n  \"loops\": [";
        for (usize j = 0; j < r.loops.size(); ++j) {
            const Loop& l = r.loops[j];
            out += j ? ", {" : "{";
            out += l.how ? "\"vectorized\": true, \"how\": " : "\"vectorized\": false, \"why\": ";
            out += Plugin::json_string(l.how ? StringView(l.how) : StringView(l.why));
            put_at(out, l.line);
            if (!l.how && !l.refused.empty()) {
                out += ", \"refused\": [";
                for (usize q = 0; q < l.refused.size(); ++q) {
                    const Refusal& x = l.refused[q];
                    out += q ? ", {\"by\": " : "{\"by\": ";
                    out += Plugin::json_string(x.by);
                    out += ", \"why\": ";
                    out += Plugin::json_string(x.why);
                    if (x.op) out += ", \"op\": ", out += Plugin::json_string(x.op);
                    put_at(out, x.line);
                    out += "}";
                }
                out += "]";
            }
            out += "}";
        }
        out += "]";
        for (u8 e = 0; e < NumEffects; ++e) {
            out += ",\n  \"" + String(effect_names[e]) + "\": ";
            bool has = e == Throws ? m.exc_flag >= 0 && !f.keeps_exc_flag : eff[k][e].set;
            if (!has) {
                out += "null";
                continue;
            }
            const Witness& w = eff[k][e];
            out += "{";
            if (!w.set) out += "\"what\": \"inlined code\"";
            else if (!w.callee.empty()) out += "\"callee\": ", out += Plugin::json_string(w.callee);
            else out += "\"what\": ", out += Plugin::json_string(w.what);
            put_at(out, w.line);
            out += "}";
        }
        out += "}";
    }
    out += "\n]}\n";
    write_output_file(path.c_str(), {out}, false);
    records.clear();
    ir_before.clear();
}

}
