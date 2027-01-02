// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

Emitter::Place Emitter::place(const Inst* a) const {
    i64 off = 0;
    const Inst* b = without_offset(a, off);
    if (is_literal(b) || space_[id(a)] != space_[id(b)]) return {a, 0};
    return {b, off};
}

const Inst* Emitter::variable_of(const Inst* v) {
    for (int depth = 0; depth < 8; ++depth) {
        if (v->op == Op::Alloca || v->op == Op::GlobalAddr) return v;
        if (v->op == Op::Copy || v->op == Op::ZExt) { v = v->ops[0]; continue; }
        if (v->op != Op::Add) return nullptr;
        auto number = [](const Inst* x) {
            return x->is_const() || x->op == Op::Shl || x->op == Op::Mul || x->op == Op::SExt;
        };
        if (number(v->ops[0]) == number(v->ops[1])) return nullptr;
        v = v->ops[number(v->ops[0])];
    }
    return nullptr;
}

bool Emitter::vector_element(const Inst* i) {
    Ty v = i->op == Op::Load ? i->ty : i->ops[1]->ty;
    switch (i->mem) {
        case Ty::F32: case Ty::F64: case Ty::I64: case Ty::I32: return v == i->mem;
        case Ty::I8: case Ty::I16: return v == Ty::I32;
        default: return false;
    }
}

u64 Emitter::value_align(const Inst* v, int depth) const {
    constexpr int most_bits = 20;
    constexpr u64 most = 1 << most_bits;
    if (v->op == Op::Phi) {
        if (contains(phis_in_progress_, v)) return most;
        if (depth > 6 || phis_in_progress_.size() > 3 || v->ops.size() > 4 || v->ops.empty()) return 1;
        phis_in_progress_.push_back(v);
        u64 all = most;
        for (const Inst* o : v->ops)
            if (all > 1) all = min(all, value_align(o, depth + 1));
        phis_in_progress_.pop_back();
        return all;
    }
    if (v->is_const()) return v->imm ? u64(v->imm) & (0 - u64(v->imm)) : most;
    if (depth > 10) return 1;
    switch (v->op) {
        case Op::GlobalAddr: return global_align(m_.globals[usize(v->imm)]);
        case Op::Alloca: return slot_align(v);
        case Op::Add: case Op::Sub:
            return min(value_align(v->ops[0], depth + 1), value_align(v->ops[1], depth + 1));
        case Op::Mul:
            return min(value_align(v->ops[0], depth + 1) * value_align(v->ops[1], depth + 1), most);
        case Op::Shl:
            if (!v->ops[1]->is_const() || v->ops[1]->imm < 0 || v->ops[1]->imm >= most_bits) return 1;
            return min(value_align(v->ops[0], depth + 1) << v->ops[1]->imm, most);
        case Op::SExt: case Op::ZExt: case Op::Trunc: case Op::Copy: return value_align(v->ops[0], depth + 1);
        default: return 1;
    }
}

u64 Emitter::known_align(const Inst* i, const Place& p, const Residues& facts) const {
    const bool variable = p.base->op == Op::Alloca || p.base->op == Op::GlobalAddr;
    u64 a = max<u64>(variable ? 1 : i->align(), ty_size(i->mem)), whole = value_align(p.base, 0);
    if (!variable) a = max(a, facts.align_of(p.base, p.off));
    u64 off = u64(p.off);
    if (off) whole = min(whole, off & (0 - off));
    return max(a, whole);
}

bool Emitter::apart(const Access& a, const Access& b, const Residues& facts) const {
    const Space s = known_space(a.p.base), t = known_space(b.p.base);
    if (t != s && t > Space::Generic && s > Space::Generic) return true;
    const Inst *x = variable_of(a.p.base), *y = variable_of(b.p.base);
    if (x && y && x != y && x->op == y->op) {
        if (x->op == Op::Alloca) return true;
        auto sized = [&](const Inst* v) { return v->imm >= 0 && m_.globals[usize(v->imm)].size; };
        if (x->imm != y->imm && sized(x) && sized(y)) return true;
    }
    return facts.apart(a.p.base, a.p.off, ty_size(a.i->mem), b.p.base, b.p.off, ty_size(b.i->mem));
}

void Emitter::plan_vectors() {
    Vec<Access> loads, stores, passed;
    Residues facts;
    auto join_all = [&] { join_accesses(loads, true), join_accesses(stores, false); };
    for (Block* b : order_) {
        passed.clear(), facts.facts.clear();
        for (const Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && i->align() >= 8 && !is_literal(i->ops[0])) {
                const Place p = place(i->ops[0]);
                facts.note(p.base, p.off, i->align());
            }
        for (usize at = 0; at < b->insts.size(); ++at) {
            const Inst* i = b->insts[at];
            const bool load = i->op == Op::Load;
            if ((load && !needed_[id(i)]) || (i->op == Op::Store && i->lifetime)) continue;
            if (!load && i->op != Op::Store) {
                if (has_side_effects(i->op) && !pure_text(i)) join_all(), passed.clear();
                continue;
            }
            Access access{i, is_literal(i->ops[0]) ? Place{i->ops[0], 0} : place(i->ops[0]), at, 0};
            const bool known = !is_literal(access.p.base);
            auto apart_from = [&](const Access& other) { return apart(access, other, facts); };
            const bool anew = load && !std::ranges::all_of(passed, apart_from);
            if (anew) join_accesses(loads, true);
            if (!std::ranges::all_of(stores, apart_from)) join_accesses(stores, false);
            if (anew) passed = stores;
            if (!known || loads.size() + passed.size() > 256) join_all(), passed.clear();
            if (!load && known) passed.push_back(access);
            if (!known || space_[id(access.p.base)] == Space::Param || !vector_element(i)) continue;
            access.align = known_align(i, access.p, facts);
            (load ? loads : stores).push_back(access);
        }
        join_all();
    }
}

void Emitter::join_accesses(Vec<Access>& v, bool load) {
    if (v.size() > 1) {
        stable_sort(v, [](const Access& a, const Access& b) {
            if (a.p.base != b.p.base) return a.p.base->id < b.p.base->id;
            if (a.i->mem != b.i->mem) return a.i->mem < b.i->mem;
            if (a.p.off != b.p.off) return a.p.off < b.p.off;
            return a.at < b.at;
        });
        for (usize k = 0; k < v.size();) {
            usize n = ty_size(v[k].i->mem) == 2 ? join_at(v, k, 8, load) : 0;
            if (!n) n = join_at(v, k, 4, load);
            if (!n) n = join_at(v, k, 2, load);
            k += n ? n : 1;
        }
    }
    v.clear();
}

usize Emitter::join_at(const Vec<Access>& v, usize k, u32 lanes, bool load) {
    const Access& a = v[k];
    i64 w = ty_size(a.i->mem);
    if (w * lanes > 16) return 0;
    Vector g;
    g.lane.assign(lanes, nullptr);
    usize n = 0, have = 0;
    bool aligned = false;
    for (; k + n < v.size(); ++n) {
        const Access& x = v[k + n];
        i64 d = x.p.off - a.p.off;
        if (x.p.base != a.p.base || x.i->mem != a.i->mem || (load && x.i->mem_signed != a.i->mem_signed)
            || d >= w * lanes)
            break;
        if (d % w || g.lane[usize(d / w)]) return 0;
        g.lane[usize(d / w)] = x.i, ++have;
        u64 all = u64(w * lanes);
        aligned |= x.align >= all && d % i64(all) == 0;
        if (!g.at || (load ? x.at < g.pos : x.at > g.pos)) g.at = x.i, g.pos = x.at;
    }
    if (!aligned || have < (load ? lanes / 2 + 1 : lanes)) return 0;
    g.address = a.i->ops[0];
    i32 index = i32(vectors_.size());
    if (vector_of_.empty()) vector_of_.assign(usize(f_.next_id), -1);
    for (const Inst* i : g.lane)
        if (i) vector_of_[id(i)] = index;
    if (!load && w == 2) fuse_conversions(g);
    vectors_.push_back(std::move(g));
    return n;
}

StringView Emitter::conversion_to_half(const Inst* v) {
    static constexpr StringView head = "ptx:{ .reg .b16 h; ", tail = " h, %1; mov.b32 %0, {h, 0}; }";
    if (v->op != Op::Call || !v->callee || !v->callee->ptx || v->ops.size() != 1) return {};
    const StringView t = v->callee->ptx;
    return t.starts_with(head) && t.ends_with(tail) ? t.substr(head.size(), t.size() - head.size() - tail.size())
        : StringView();
}

void Emitter::fuse_conversions(const Vector& g) {
    for (usize k = 0; k < g.lane.size(); k += 2) {
        const Inst *x = g.lane[k]->ops[1], *y = g.lane[k + 1]->ops[1];
        if (x == y || conversion_to_half(x).empty() || conversion_to_half(y).empty()) continue;
        if (x->block != g.at->block || y->block != g.at->block) continue;
        if (operand_uses(x) != 1 || operand_uses(y) != 1) continue;
        for (const Inst* v : {x, y}) mark(fused_, v), needed_[id(v)] = 0;
    }
}

const Inst* Emitter::whole_value(const Vector& g) {
    const i64 w = ty_size(g.at->mem) * 8, low_bits = (i64{1} << w) - 1;
    if (w * i64(g.lane.size()) != 32) return nullptr;
    auto keeps_low_bits = [&](const Inst* x) {
        return x->op == Op::And && x->ops[1]->is_const() && (x->ops[1]->imm & low_bits) == low_bits;
    };
    const Inst* v = g.lane[0]->ops[1];
    while (keeps_low_bits(v)) v = v->ops[0];
    if (v->ty != Ty::I32 || is_literal(v)) return nullptr;
    for (usize k = 1; k < g.lane.size(); ++k) {
        const Inst* x = g.lane[k]->ops[1];
        if (k + 1 < g.lane.size() && keeps_low_bits(x)) x = x->ops[0];
        if ((x->op != Op::Shr && x->op != Op::Sar) || x->ops[0] != v || !x->ops[1]->is_const(i64(k) * w))
            return nullptr;
    }
    return v;
}

String Emitter::braced_list(const Vec<String>& names) {
    String list;
    for (const String& x : names) list += (list.empty() ? "{" : ", ") + x;
    return list + "}";
}

void Emitter::store_halves(const Vector& g, Vec<String>& values, const Address& to) {
    Vec<String> pairs;
    for (usize k = 0; k < values.size(); k += 2) {
        const String &low = values[k], &high = values[k + 1], both = fresh(Ty::I32);
        if (const Inst *x = g.lane[k]->ops[1], *y = g.lane[k + 1]->ops[1]; fused(x))
            out_ += "\t{ .reg .b16 a, b; " + String(conversion_to_half(x)) + " a, " + low + "; "
                + String(conversion_to_half(y)) + " b, " + high + "; mov.b32 " + both + ", {a, b}; }\n";
        else line("prmt.b32 " + both + ", " + low + ", " + high + ", 0x5410");
        pairs.push_back(both);
    }
    const String st = "st" + String(space_suffix(to.space));
    if (pairs.size() == 1) return line(st + ".b32 " + to.text + ", " + pairs[0]);
    line(st + ".v" + std::to_string(pairs.size()) + ".b32 " + to.text + ", " + braced_list(pairs));
}

void Emitter::load_halves(const Vector& g, const Vec<String>& results, const Address& from) {
    Vec<String> words;
    for (usize k = 0; k < results.size() / 2; ++k) words.push_back(fresh(Ty::I32));
    line("ld" + load_suffixes(g.at, from.space) + ".v4.b32 " + braced_list(words) + ", " + from.text);
    const String type = g.at->mem_signed ? "s32 " : "u32 ";
    for (usize k = 0; k < results.size(); ++k) {
        if (!g.lane[k]) continue;
        const String& word = words[k / 2];
        if (k % 2) line("shr." + type + results[k] + ", " + word + ", 16");
        else if (g.at->mem_signed) line("cvt.s32.s16 " + results[k] + ", " + word);
        else line("bfe." + type + results[k] + ", " + word + ", 0, 16");
    }
}

void Emitter::vector_access(const Vector& g) {
    const bool load = g.at->op == Op::Load;
    if (const Inst* v = load ? nullptr : whole_value(g)) {
        const Address a = address(g.address);
        return line("st" + String(space_suffix(a.space)) + ".b32 " + a.text + ", " + as_register(v));
    }
    Vec<String> values;
    for (const Inst* i : g.lane) {
        if (load) values.push_back(i ? reg(i) : fresh(g.at->ty));
        else values.push_back(as_register(fused(i->ops[1]) ? i->ops[1]->ops[0] : i->ops[1]));
    }
    const Address a = address(g.address);
    if (!load && g.at->mem == Ty::I16) return store_halves(g, values, a);
    if (values.size() == 8) return load_halves(g, values, a);
    const String type = ".v" + std::to_string(values.size()) + "."
        + memory_type(g.at->mem, load && g.at->mem_signed && g.at->mem != Ty::I32) + " ";
    if (load) return line("ld" + load_suffixes(g.at, a.space) + type + braced_list(values) + ", " + a.text);
    line("st" + String(space_suffix(a.space)) + streaming_suffix(g.at, a.space) + type + a.text + ", "
        + braced_list(values));
}

}
