// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include <cstring>

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"
#include "ir/neon_vops.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {

static u64 pool_key(const u8* bytes, u32 size) { return fnv1a(StringView(reinterpret_cast<const char*>(bytes), size)); }

static i32 find_pooled(const Module& m, const u8* bytes, u32 size) {
    auto it = m.const_pool_index.find(pool_key(bytes, size));
    if (it == m.const_pool_index.end()) return -1;
    for (i32 g : it->second) {
        const Global& gl = m.globals[g];
        if (gl.size == size && std::memcmp(gl.data.data(), bytes, size) == 0) return g;
    }
    return -1;
}

i32 pool_constant(const Module& m, Function& f, const u8* bytes, u32 size) {
    if (i32 g = find_pooled(m, bytes, size); g >= 0) return g;
    for (usize k = 0; k < f.local_consts.size(); ++k)
        if (f.local_consts[k].size() == size && std::memcmp(f.local_consts[k].data(), bytes, size) == 0)
            return -1 - i32(k);
    f.local_consts.emplace_back(bytes, bytes + size);
    return -i32(f.local_consts.size());
}

const u8* vconst_bytes(const Module& m, const Function& f, const Inst* i) {
    return i->imm < 0 ? f.local_consts[-1 - i->imm].data()
                      : m.globals[i->imm].data.data();
}

void resolve_local_constants(Module& m) {
    Vec<i32> global;
    for (Function* f : m.funcs) {
        f->local_const_globals.clear();
        if (f->local_consts.empty()) continue;
        global.clear();
        for (const Vec<u8>& c : f->local_consts)
            global.push_back(pool_constant(m, c.data(), u32(c.size())));
        for (Inst* i : insts_of(*f))
            if (i->op == Op::VConst && i->imm < 0) set_imm(i, global[-1 - i->imm]);
        f->local_consts.clear();
        f->local_const_globals = global;
    }
}

i32 pool_constant(Module& m, const u8* bytes, u32 size) {
    if (i32 g = find_pooled(m, bytes, size); g >= 0) return g;
    Global g;
    g.name = ".LCV";
    g.data.assign(bytes, bytes + size);
    g.size = size;
    g.align = size <= 64 && std::has_single_bit(size) ? size : 8;
    g.zero = false;
    auto idx = i32(m.globals.size());
    m.const_pool_index[pool_key(bytes, size)].push_back(idx);
    m.globals.push_back(std::move(g));
    m.const_pool.push_back(idx);
    return idx;
}

template <class F> static bool shift_count_immediates(Function& f, F count_of) {
    bool shifts = false;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::VOp || i->ops.size() != 2) continue;
        i64 enc = i->imm, keep = vop_l256 | vop_d256 | vop_x256 | vop_vex;
        if (enc & vop_evex) keep = vop_evex | vop_w | vop_l256 | vop_d256 | vop_x256 | vop_l512 | vop_d512 | vop_x512;
        if (enc & ~(0xFF | keep)) continue;
        int op = int(enc & 0xFF), lane = op & 15, kind = op >> 4;
        if (lane < 1 || lane > 3 || (kind != 0xD && kind != 0xE && kind != 0xF) || (kind == 0xE && lane == 3))
            continue;
        u64 count = 0;
        if (!count_of(i->ops[1], count)) continue;
        i64 ext = kind == 0xD ? 2 : kind == 0xE ? 4 : 6;
        i->imm = (0x70 + lane) | vop_ext_form | ext << vop_ext_shift | vop_has_imm
            | i64(count > 255 ? 255 : count) << vop_imm_shift | (enc & keep);
        truncate_operands(i, 1);
        shifts = true;
    }
    return shifts;
}

bool vector_shift_immediates(const Module& m, Function& f) {
    return shift_count_immediates(f, [&](const Inst* c, u64& count) {
        if (c->op == Op::VConst) {
            std::memcpy(&count, vconst_bytes(m, f, c), 8);
            return true;
        }
        if (c->op != Op::Splat || !c->ops[0]->is_const()) return false;
        u64 v = u64(c->ops[0]->imm);
        if (c->mem == Ty::I64) count = v;
        else if (c->mem == Ty::I32 && c->imm == splat_low_zero) count = u32(v);
        else if (c->mem == Ty::I32 && c->imm == 0) count = u32(v) | u64(u32(v)) << 32;
        else return false;
        return true;
    });
}

bool fold_vector_constants(const Module& m, Function& f) {
    usize n = usize(f.next_id);
    Vec<i32> known(n, -1);
    Vec<u8> bytes;
    Vec<Inst*> found;
    Vec<const u8*> in;
    u8 out[64];
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            if (!is_ivec_ty(i->ty)) continue;
            u32 size = ty_size(i->ty);
            bool ok = false;
            if (i->op == Op::VConst) {
                std::memcpy(out, vconst_bytes(m, f, i), size);
                ok = true;
            } else if (i->op == Op::Splat && (i->mem == Ty::I32 || i->mem == Ty::I64)
                       && (i->ops[0]->is_const()
                           || ((i->ops[0]->op == Op::ZExt || i->ops[0]->op == Op::SExt || i->ops[0]->op == Op::Trunc)
                               && i->ops[0]->ops[0]->is_const()))) {
                const Inst* x = i->ops[0];
                u64 v = u64(x->is_const() ? x->imm : x->ops[0]->imm);
                if (x->op == Op::ZExt) v = u32(v);
                u32 w = i->mem == Ty::I64 ? 8 : 4;
                for (u32 k = 0; k < size; ++k) out[k] = i->imm && k >= w ? u8{0} : u8(v >> (8 * (k % w)));
                ok = true;
            } else if (i->op == Op::Splat && (i->mem == Ty::F32 || i->mem == Ty::F64) && i->ops[0]->op == Op::FConst) {
                u32 w = i->mem == Ty::F64 ? 8 : 4;
                f64 c = i->ops[0]->fimm;
                u64 v = w == 8 ? std::bit_cast<u64>(c) : std::bit_cast<u32>(f32_value(c));
                for (u32 k = 0; k < size; ++k) out[k] = i->imm && k >= w ? u8{0} : u8(v >> (8 * (k % w)));
                ok = true;
            } else if (target_has_vec128_int && i->op == Op::VOp && !i->ops.empty()) {
                in.clear();
                ok = true;
                for (Inst* o : i->ops) {
                    if (!is_ivec_ty(o->ty) || known[o->id] < 0) {
                        ok = false;
                        break;
                    }
                    in.push_back(bytes.data() + known[o->id]);
                }
                bool two = i->ops.size() == 2 && !x86_vop_is_unary(i->imm);
                ok = ok
                    && x86_vop_fold(i->imm, size, ty_size(i->ops[0]->ty), two ? ty_size(i->ops[1]->ty) : 0,
                                    i->ops.size(), in[0], two ? in[1] : nullptr, out);
            }
            if (!ok) continue;
            known[i->id] = i32(bytes.size());
            bytes.insert(bytes.end(), out, out + size);
            found.push_back(i);
        }
    bool shifts = target_has_vec128_int && shift_count_immediates(f, [&](const Inst* c, u64& count) {
        if (usize(c->id) >= n || known[c->id] < 0) return false;
        std::memcpy(&count, bytes.data() + known[c->id], 8);
        return true;
    });
    if (found.empty()) return shifts;
    bool to_int = false;
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            if (i->op != Op::VToInt || i->ops.size() != 1 || usize(i->ops[0]->id) >= n
                || known[i->ops[0]->id] < 0 || (i->ty != Ty::I32 && i->ty != Ty::I64))
                continue;
            const u8* v = bytes.data() + known[i->ops[0]->id];
            u32 size = ty_size(i->ops[0]->ty);
            u64 r = 0;
            auto mask = [&](u32 w) {
                for (u32 k = 0; k * w < size; ++k) r |= u64{(v[k * w + w - 1] >> 7) & 1u} << k;
            };
            switch (static_cast<VToIntKind>(i->imm)) {
                case VToIntKind::MoveMaskB: mask(1); break;
                case VToIntKind::MoveMaskPs: mask(4); break;
                case VToIntKind::MoveMaskPd: mask(8); break;
                case VToIntKind::Low32: std::memcpy(&r, v, 4); break;
                case VToIntKind::Low64: std::memcpy(&r, v, 8); break;
                default: continue;
            }
            become_const(i, const_imm(i->ty, i64(r)));
            to_int = true;
        }
    Vec<u8> needed(n, 0);
    for (Inst* i : insts_of(f))
        if (known[i->id] < 0)
            for (Inst* o : i->ops)
                if (usize(o->id) < n && known[o->id] >= 0) needed[o->id] = 1;
    bool changed = false;
    for (Inst* i : found) {
        if (!needed[i->id] || i->op == Op::VConst) continue;
        const u8* v = bytes.data() + known[i->id];
        u32 size = ty_size(i->ty);
        bool zero = true, ones = true;
        for (u32 k = 0; k < size; ++k) zero &= v[k] == 0, ones &= v[k] == 0xFF;
        if (i->op == Op::Splat && (zero || ones)) continue;
        i->op = Op::VConst;
        i->imm = pool_constant(m, f, v, size);
        i->mem = Ty::None;
        truncate_operands(i, 0);
        changed = true;
    }
    return changed || shifts || to_int;
}

static i64 init_value(const Global& gl, u64 off, u32 w, bool sign) {
    u64 v = 0;
    for (u32 q = 0; q < w; ++q) {
#if FTLC_CUDA
        usize at = static_cast<usize>(off + q);
        v |= u64{gl.zero                 ? u8{0}
                 : at < gl.data.size() ? gl.data[at]
                 : at < gl.lent.size() ? static_cast<u8>(gl.lent[at])
                                       : u8{0}} << (8 * q);
#else
        usize at = usize(off + q);
        v |= u64{!gl.zero && at < gl.data.size() ? gl.data[at] : u8{0}} << (8 * q);
#endif
    }
    return sign && w < 8 ? i64(v << (64 - 8 * w)) >> (64 - 8 * w) : i64(v);
}

static bool fold_bitscan_load(Function& f, Block* b, usize& k, Inst* i, const Global& gl) {
    Inst* a = i->ops[0];
    if (a->op != Op::Add || i->ty != Ty::I32) return false;
    Inst* sh = a->ops[0]->op == Op::GlobalAddr ? a->ops[1] : a->ops[0];
    u32 w = ty_size(i->mem);
    if (w > 1 && sh->ops.size() == 2 && sh->ops[1]->is_const()
        && ((sh->op == Op::Shl && sh->ops[1]->imm < 4 && (u32{1} << sh->ops[1]->imm) == w)
            || (sh->op == Op::Mul && sh->ops[1]->imm == w)))
        sh = sh->ops[0];
    else if (w > 1) return false;
    if (sh->op != Op::ZExt) return false;
    Inst* idx = sh->ops[0];
    if (idx->op != Op::Shr || idx->ty != Ty::I32 || !idx->ops[1]->is_const(27)) return false;
    Inst* mul = idx->ops[0];
    if (mul->op != Op::Mul || !mul->ops[1]->is_const()) return false;
    u32 magic = u32(mul->ops[1]->imm);
    Inst* v = mul->ops[0];
    Inst* x = nullptr;
    bool lowest = false;
    if (v->op == Op::And)
        for (int s = 0; s < 2 && !x; ++s) {
            Inst* n = v->ops[1 - s];
            bool neg = (n->op == Op::Neg && n->ops[0] == v->ops[s])
                || (n->op == Op::Sub && n->ops[0]->is_const(0) && n->ops[1] == v->ops[s]);
            if (neg) x = v->ops[s], lowest = true;
        }
    if (!x) {
        Inst* y = v;
        for (i64 sft = 16; sft >= 1 && y; sft /= 2) {
            Inst* next = nullptr;
            if (y->op == Op::Or)
                for (int s = 0; s < 2; ++s) {
                    Inst* r = y->ops[1 - s];
                    if (r->op == Op::Shr && r->ops[0] == y->ops[s] && r->ops[1]->is_const(sft))
                        next = y->ops[s];
                }
            y = next;
        }
        x = y;
    }
    if (!x || x->ty != Ty::I32) return false;
    auto entry = [&](u32 e, i64* out) {
        u64 off = u64(e) * w;
        if (off + w > gl.size) return false;
        for (const Global::Reloc& r : gl.relocs)
            if (r.offset < off + w && off < r.offset + target_ptr_size) return false;
        *out = i32(u32(init_value(gl, off, w, i->mem_signed)));
        return true;
    };
    bool up = true, down = true;
    for (u32 bit = 0; bit < 32; ++bit) {
        u32 key = lowest ? u32{1} << bit : (bit == 31 ? ~u32{0} : (u32{1} << (bit + 1)) - 1);
        i64 t;
        if (!entry((key * magic) >> 27, &t)) return false;
        up &= t == bit;
        down &= t == 31 - bit;
    }
    i64 t0;
    if ((!up && !down) || !entry(0, &t0)) return false;
    auto ib = IRBuilder(f).at(b, k);
    Inst* r = ib.make(lowest ? Op::Ctz : Op::Clz, Ty::I32, {x});
    if (!lowest && up) r = ib.make(Op::Xor, Ty::I32, {r, ib.constant(Ty::I32, 31)});
    if (lowest && down) r = ib.make(Op::Xor, Ty::I32, {r, ib.constant(Ty::I32, 31)});
    Inst* z = ib.make(Op::Eq, Ty::I32, {x, ib.constant(Ty::I32, 0)});
    Inst* c0 = ib.constant(Ty::I32, t0);
    i->set_op(Op::Select);
    i->mem = Ty::None;
    set_operands(i, {z, c0, r});
    return true;
}

static const Inst* address_root(const Inst* a, i64& off, Op want) {
    off = 0;
    while (a->op == Op::Add && a->ops[1]->is_const()) {
        if (__builtin_add_overflow(off, a->ops[1]->imm, &off)) return nullptr;
        a = a->ops[0];
    }
    return a->op == want ? a : nullptr;
}

static bool foldable_load_type(const Inst* i, bool& vec, bool& flt) {
    vec = is_ivec_ty(i->ty) && i->mem == i->ty;
#if FTLC_CUDA
    flt = (i->ty == Ty::F32 || i->ty == Ty::F64) && (i->mem == i->ty || (i->mem == Ty::F32 && machine.loads_convert));
#else
    flt = (i->ty == Ty::F32 || i->ty == Ty::F64) && i->mem == i->ty;
#endif
    return vec || flt
        || ((i->ty == Ty::I32 || i->ty == Ty::I64)
            && (i->mem == Ty::I8 || i->mem == Ty::I16 || i->mem == Ty::I32 || i->mem == Ty::I64));
}
static bool may_fold_to_address(const Inst* a) {
    int depth = 0;
    while (++depth < 64
           && ((a->op == Op::Add && (a->ops[1]->is_const() || a->ops[1]->op == Op::Load))
               || (a->op == Op::Load && a->ty == ptr_ty && a->mem == ptr_mem_ty)))
        a = a->ops[0];
    return depth == 64 || a->op == Op::GlobalAddr || a->op == Op::StrAddr;
}
bool fold_candidate(const Inst* i) {
    const Inst* a = i->ops[0];
    bool vec, flt;
    return (may_fold_to_address(a)
            || (a->op == Op::Add && (may_fold_to_address(a->ops[0]) || may_fold_to_address(a->ops[1]))))
        && foldable_load_type(i, vec, flt);
}
static bool fold_unwritten_load(const Module& m, Function& f, Block* b, usize& ki, Inst* i) {
    const Vec<u8>& written = m.written_globals;
    usize n = written.size();
    bool vec, flt;
    if (i->op != Op::Load || !foldable_load_type(i, vec, flt)) return false;
    i64 off;
    const Inst* g = address_root(i->ops[0], off, Op::GlobalAddr);
    const Global* gl = nullptr;
    const String* str = nullptr;
    const Vec<u8>* local = nullptr;
    if (!g) {
        const Inst* sa = address_root(i->ops[0], off, Op::StrAddr);
        if (sa && sa->imm >= 0 && usize(sa->imm) < m.strings.size())
            str = &m.strings[sa->imm];
    }
    if (!g && !str && i->ops[0]->op == Op::Add) {
        Inst* ga = i->ops[0]->ops[0]->op == Op::GlobalAddr ? i->ops[0]->ops[0] : i->ops[0]->ops[1];
        if (!flt && ga->op == Op::GlobalAddr && ga->imm >= 0 && usize(ga->imm) < n
            && !written[ga->imm] && i->mem != Ty::I64)
            return fold_bitscan_load(f, b, ki, i, m.globals[ga->imm]);
        return false;
    }
    if (g && g->imm < 0) {
        if (usize(-1 - g->imm) >= f.local_consts.size()) return false;
        local = &f.local_consts[-1 - g->imm];
    } else if (g) {
        if (usize(g->imm) >= n || written[g->imm]) return false;
        gl = &m.globals[g->imm];
    } else if (!str) return false;
    u32 w = ty_size(i->mem);
    u64 size = gl ? gl->size : local ? local->size() : str->size() + 1;
    if (off < 0 || u64(off) + w > size) return false;
    auto byte_at = [&](u64 at) -> u8 {
        if (local) return (*local)[at];
        if (str) return at < str->size() ? u8((*str)[at]) : u8{0};
        return u8(init_value(*gl, at, 1, false));
    };
    const Global::Reloc* reloc = nullptr;
    if (gl)
        for (const Global::Reloc& r : gl->relocs)
            if (r.offset < u64(off) + w && u64(off) < r.offset + target_ptr_size)
                reloc = &r;
    if (reloc) {
        bool to_global = reloc->global_index >= 0 && usize(reloc->global_index) < n
            && !m.globals[reloc->global_index].tls;
        bool to_string = reloc->global_index < 0 && reloc->string_index >= 0
            && usize(reloc->string_index) < m.strings.size();
        if (reloc->offset != u64(off) || w != target_ptr_size || i->ty != ptr_ty
            || i->mem != ptr_mem_ty || !(to_global || to_string))
            return false;
        auto ib = IRBuilder(f).at(b, ki);
        Inst* base = i;
        if (reloc->addend) base = ib.make(to_global ? Op::GlobalAddr : Op::StrAddr, ptr_ty);
        base->op = to_global ? Op::GlobalAddr : Op::StrAddr;
        base->imm = to_global ? reloc->global_index : reloc->string_index;
        truncate_operands(base, 0);
        if (reloc->addend) {
            Inst* c = ib.constant(ptr_ty, reloc->addend);
            i->set_op(Op::Add);
            set_operands(i, {base, c});
        }
        i->mem = Ty::None;
        i->mem_signed = false;
        touch(i);
        return true;
    }
    if (vec) {
        u8 bytes[64] = {};
        for (u32 k = 0; k < w; ++k) bytes[k] = byte_at(u64(off) + k);
        i->op = Op::VConst;
        i->imm = pool_constant(m, f, bytes, w);
        i->mem = Ty::None;
        truncate_operands(i, 0);
        return true;
    }
    u64 v = 0;
    for (u32 k = 0; k < w; ++k) v |= u64{byte_at(u64(off) + k)} << (8 * k);
    if (flt) {
        f64 d;
        if (w == 4) d = f32_as_f64(std::bit_cast<f32>(u32(v)));
        else d = std::bit_cast<f64>(v);
        if (d != d) return false;
        i->mem = Ty::None;
        become_fconst(i, d);
        return true;
    }
    i64 x = i64(v);
    if (w < 8 && i->mem_signed) x = i64(v << (64 - 8 * w)) >> (64 - 8 * w);
    if (i->ty == Ty::I32) x = i32(u32(x));
    i->mem = Ty::None;
    i->mem_signed = false;
    become_const(i, x);
    return true;
}

bool fold_unwritten_loads(const Module& m, Function& f) {
    bool changed = false;
    for (Block* b : f.blocks)
        for (usize ki = 0; ki < b->insts.size(); ++ki)
            if (b->insts[ki]->op == Op::Load) changed |= fold_unwritten_load(m, f, b, ki, b->insts[ki]);
    return changed;
}

GlobalUses scan_global_uses(const Function& f, usize n) {
    GlobalUses u;
    bool names_global = false;
    for (Block* b : f.blocks)
        for (Inst* i : b->insts)
            if (i->op == Op::GlobalAddr) names_global = true;
            else if (i->op == Op::Load && fold_candidate(i)) u.loads.push_back({b, i});
    if (names_global) finish_global_uses(f, n, u);
    return u;
}
void finish_global_uses(const Function& f, usize n, GlobalUses& u) {
    InstMap<i32> indexed(f, -1);
    bool any_indexed = false;
    for (Inst* i : insts_of(f)) {
        Inst* const* iops = i->ops.data();
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            const Inst* o = iops[k];
            if (o->op != Op::GlobalAddr && !(o->op == Op::Add && o->ops[1]->is_const())) continue;
            i64 off;
            const Inst* g = address_root(o, off, Op::GlobalAddr);
            if (!g || g->imm < 0 || usize(g->imm) >= n) continue;
            bool read = (i->op == Op::Load && k == 0) || (i->op == Op::Add && k == 0 && i->ops[1]->is_const());
            if (!read && !(i->op == Op::Store && k == 0)) u.taken_in.push_back(u32(g->imm));
            if (!read && o == g && i->op == Op::Add && i->ops.size() == 2 && !i->ops[1 - k]->is_const()
                && i->ops[1 - k] != g && indexed.has(i)) {
                indexed[i] = i32(g->imm);
                any_indexed = true;
                continue;
            }
            if (!read) u.escaped.push_back(u32(g->imm));
        }
    }
    if (!any_indexed) return;
    auto field = [&](const Inst* i) {
        return i->op == Op::Add && i->ops[1]->is_const() && indexed.has(i)
            && indexed.has(i->ops[0]) && indexed[i->ops[0]] >= 0;
    };
    for (bool grew = true; grew;) {
        grew = false;
        for (Inst* i : insts_of(f))
            if (field(i) && indexed[i] < 0) indexed[i] = indexed[i->ops[0]], grew = true;
    }
    for (Inst* i : insts_of(f)) {
        Inst* const* iops = i->ops.data();
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            const Inst* o = iops[k];
            if (!indexed.has(o) || indexed[o] < 0) continue;
            if (!(i->op == Op::Load && k == 0) && !(k == 0 && field(i)))
                u.escaped.push_back(u32(indexed[o]));
        }
    }
}

#if defined(FTL_ARCH_A64)
#include "arch/a64/string_lengths.h"
#endif

void fold_unwritten_globals(Module& m) {
    usize n = m.globals.size();
    if (!m.global_uses_ready)
        for_each_function(m, m.funcs, [&](Function& f) { f.global_uses = scan_global_uses(f, n); });
#ifdef FTL_CHECKED
    else
        for (const Function* f : m.funcs)
            if (!(scan_global_uses(*f, n) == f->global_uses))
                fatal("internal: fold_unwritten_globals: {} changed after lowering's scan", f->name);
#endif
    m.global_uses_ready = false;
    Vec<u8> written(n, 0), taken(n, 0);
    for (const Global& g : m.globals)
        for (const Global::Reloc& r : g.relocs)
            if (r.global_index >= 0 && usize(r.global_index) < n)
                written[r.global_index] = taken[r.global_index] = 1;
    for (const Function* f : m.funcs) {
        for (u32 g : f->global_uses.escaped) written[g] = 1;
        for (u32 g : f->global_uses.taken_in) taken[g] = 1;
    }
    for (usize g = 0; g < n; ++g) {
        const auto& name = m.globals[g].name;
        if (name == "environ" || name == "__ftl_envp" || name == "__ftl_tls_info") written[g] = taken[g] = 1;
        if (glibc_bridge && name == "__ftl_glibc_bridge_dlsym") written[g] = taken[g] = 1;
        if (m.globals[g].readonly) written[g] = 0;
        if (m.globals[g].tls) taken[g] = 1;
#if FTLC_CUDA
        if (m.globals[g].space != Cuda::Space::None
            && !(m.globals[g].readonly && m.globals[g].space != Cuda::Space::Shared))
            written[g] = taken[g] = 1;
#endif
    }
    m.address_taken_globals = std::move(taken);
    m.written_globals = std::move(written);
    for_each_function(m, m.funcs, [&](Function& f) {
        Block* b = nullptr;
        usize ki = 0;
        for (auto [lb, i] : f.global_uses.loads) {
            if (lb != b) b = lb, ki = 0;
            while (b->insts[ki] != i) ++ki;
            fold_unwritten_load(m, f, b, ki, i);
        }
        f.global_uses = {};
    });
#if defined(FTL_ARCH_A64)
    tabulate_string_lengths(m);
#endif
    resolve_local_constants(m);
}

[[gnu::noinline]] bool reciprocal_invariant_divisions(Function& f) {
    auto candidate = [](const Inst* i) {
        return is_div(i->op) && i->ty == Ty::I32 && !i->ops[1]->is_const() && !(target_has_neon && (i->op == Op::SDiv || i->op == Op::SRem));
    };
    if (!f.may_div) return false;
    if (none_of(f.blocks, [&](const Block* b) { return !b->cold && any_of(b->insts, candidate); })) return false;
    compute_rpo(f);
    compute_dominators(f);
    if (!any_single_entry_loop(f)) return false;
    struct Use {
        Inst* div;
        Block* header;
        Block* outside;
    };
    Vec<Use> found;
    BlockMap<u8> in_loop(f.blocks.size() + 1);
    InstMap<u8> taken(usize(f.next_id) + 1);
    Vec<Block*> latches, outside, body;
    BlockMap<Pair<u32, u32>> inner(f.blocks.size() + 1);
    usize nb = f.blocks.size();
    for (usize hi = 0; hi < nb; ++hi) {
        Block* h = f.blocks[hi];
        loop_entries(h, latches, outside);
        if (latches.empty() || outside.size() != 1 || h->cold) continue;
        loop_body(h, latches, body, in_loop);
        u32 size = 0, sdivs = 0;
        for (Block* x : body)
            for (const Inst* i : x->insts) {
                size += i->op != Op::Phi;
                sdivs += i->op == Op::SDiv || i->op == Op::SRem;
            }
        for (Block* x : body) inner[x] = {size, sdivs};
        for (Block* x : body) {
            if (x->cold) continue;
            for (Inst* i : x->insts) {
                if (!candidate(i) || taken[i]) continue;
                const Block* db = i->ops[1]->block;
                if (db && db->id < i32(in_loop.size()) && in_loop[db]) continue;
                taken[i] = 1;
                found.push_back({i, h, outside[0]});
            }
        }
        for (Block* x : body) in_loop[x] = 0;
    }
    erase_if(found, [&](const Use& u) {
        if (u.div->op != Op::SDiv && u.div->op != Op::SRem) return false;
        auto [size, sdivs] = inner[u.div->block];
        return size > 20 * sdivs;
    });
    if (found.empty()) return false;
    struct Recip {
        Block* header;
        Inst* d;
        bool sgn;
        Inst *d64, *m, *one_mask;
    };
    Vec<Recip> recips;
    Vec<Pair<Block*, Block*>> preheader_of;
    for (const Use& u : found) {
        Inst* i = u.div;
        bool sgn = i->op == Op::SDiv || i->op == Op::SRem;
        bool quot = i->op == Op::UDiv || i->op == Op::SDiv;
        Inst* d = i->ops[1];
        Recip* r = nullptr;
        for (Recip& c : recips)
            if (c.header == u.header && c.d == d && c.sgn == sgn) r = &c;
        if (!r) {
            Block* pre = nullptr;
            for (auto& [h, p] : preheader_of)
                if (h == u.header) pre = p;
            if (!pre) {
                pre = dedicated_preheader(f, u.header, u.outside);
                preheader_of.push_back({u.header, pre});
            }
            auto pb = IRBuilder(f).before_terminator(pre);
            Inst* ad = d;
            if (sgn) {
                Inst* neg = pb.make(Op::Slt, Ty::I32, {d, pb.constant(Ty::I32, 0)});
                ad = pb.select(neg, pb.make(Op::Neg, Ty::I32, {d}), d);
            }
            Inst* d64 = pb.make(Op::ZExt, Ty::I64, {ad});
            Inst* zero = pb.make(Op::Eq, Ty::I32, {ad, pb.constant(Ty::I32, 0)});
            Inst* safe = pb.make(Op::Or, Ty::I64, {d64, pb.make(Op::ZExt, Ty::I64, {zero})});
            Inst* m = pb.make(Op::Add, Ty::I64,
                              {pb.make(Op::UDiv, Ty::I64, {pb.constant(Ty::I64, -1), safe}), pb.constant(Ty::I64, 1)});
            recips.push_back({u.header, d, sgn, d64, m, nullptr});
            r = &recips.back();
        }
        if (quot && !r->one_mask) {
            auto pb = IRBuilder(f).before_terminator(r->m->block);
            Inst* one = pb.cmp(Op::Eq, r->d64, pb.constant(Ty::I64, 1));
            r->one_mask = pb.make(Op::Neg, Ty::I32, {one});
        }
        usize k = 0;
        while (i->block->insts[k] != i) ++k;
        auto ib = IRBuilder(f).at_index(i->block, k);
        Inst* x = i->ops[0];
        Inst* xneg = nullptr;
        Inst* ax = x;
        if (sgn) {
            xneg = ib.make(Op::Slt, Ty::I32, {x, ib.constant(Ty::I32, 0)});
            ax = ib.select(xneg, ib.make(Op::Neg, Ty::I32, {x}), x);
        }
        Inst* x64 = ib.make(Op::ZExt, Ty::I64, {ax});
        Inst* v;
        if (quot) {
            Inst* hi = ib.make(Op::Trunc, Ty::I32, {ib.make(Op::MulHU, Ty::I64, {r->m, x64})});
            v = ib.make(Op::Add, Ty::I32, {hi, ib.make(Op::And, Ty::I32, {ax, r->one_mask})});
            if (sgn) xneg = ib.make(Op::Slt, Ty::I32, {ib.make(Op::Xor, Ty::I32, {x, d}), ib.constant(Ty::I32, 0)});
        } else {
            Inst* lo = ib.make(Op::Mul, Ty::I64, {r->m, x64});
            v = ib.make(Op::Trunc, Ty::I32, {ib.make(Op::MulHU, Ty::I64, {lo, r->d64})});
        }
        if (sgn) {
            i->set_op(Op::Select);
            set_operands(i, {xneg, ib.make(Op::Neg, Ty::I32, {v}), v});
        } else {
            i->set_op(Op::Add);
            set_operands(i, {v, ib.constant(Ty::I32, 0)});
        }
    }
    return true;
}

static Inst* dense_index(const Module& m, Function& f, IRBuilder& ib, Inst* x, Ty vt, i64 first, u64 span,
                         const Vec<u8>& map, u32 ew, Ty it, Inst** in) {
    Inst* d = ib.make(Op::Sub, vt, {x, ib.constant(vt, first)});
    *in = ib.cmp(Op::Ule, d, ib.constant(vt, i64(span)));
    Inst* di = ib.select(*in, d, ib.constant(vt, 0));
    if (vt == Ty::I32) di = ib.make(Op::ZExt, Ty::I64, {di});
    if (ew > 1) di = ib.make(Op::Shl, Ty::I64, {di, ib.constant(Ty::I64, 1)});
    Inst* ga = ib.make(Op::GlobalAddr, Ty::I64);
    set_imm(ga, pool_constant(m, f, map.data(), u32(map.size())));
    return ib.load(it, ew == 1 ? Ty::I8 : Ty::I16, ib.make(Op::Add, Ty::I64, {ga, di}));
}

bool search_sorted_tables(const Module& m, Function& f) {
    bool changed = false;
    usize nb = f.blocks.size();
    for (usize bi = 0; bi < nb; ++bi) {
        Block* h = f.blocks[bi];
        if (h->preds.size() != 2 || h->insts.size() < 4) continue;
        Inst* phi = h->insts[0];
        if (phi->op != Op::Phi || h->insts[1]->op == Op::Phi || (phi->ty != Ty::I64 && phi->ty != Ty::I32)) continue;
        int latch_pred = -1;
        for (int k = 0; k < 2; ++k) {
            Block* l = h->preds[k];
            if (l != h && l->preds.size() == 1 && l->preds[0] == h && l->insts.size() == 3) latch_pred = k;
        }
        if (latch_pred < 0 || !phi->ops[1 - latch_pred]->is_const() || phi->ops[1 - latch_pred]->imm)
            continue;
        Block* l = h->preds[latch_pred];
        Inst* inc = l->insts[0];
        Inst* lc = l->insts[1];
        Inst* lt = l->insts[2];
        if (phi->ops[latch_pred] != inc || inc->op != Op::Add || inc->ops[0] != phi
            || !inc->ops[1]->is_const(1) || lt->op != Op::CondBr || lt->ops[0] != lc
            || (lc->op != Op::Ult && lc->op != Op::Slt && lc->op != Op::Ne) || lc->ops[0] != inc
            || !lc->ops[1]->is_const() || l->succs[0] != h)
            continue;
        i64 n = lc->ops[1]->imm;
        Block* e = l->succs[1];
        Inst* t = h->terminator();
        if (n < 8 || n > 4096 || !t || t->op != Op::CondBr || e == h) continue;
        Inst* c = t->ops[0];
        bool eq = c->op == Op::Eq;
        if ((!eq && c->op != Op::Ne) || h->succs[eq ? 1 : 0] != l) continue;
        Block* found = h->succs[eq ? 0 : 1];
        if (found == e || found == l || found == h) continue;
        Inst* v = c->ops[0]->op == Op::Load && c->ops[0]->block == h ? c->ops[0] : c->ops[1];
        Inst* x = v == c->ops[0] ? c->ops[1] : c->ops[0];
        if (v->op != Op::Load || v->block != h || x->block == h || x->block == l) continue;
        auto cast = [&](const Inst* i) { return (i->op == Op::Trunc || i->op == Op::ZExt || i->op == Op::SExt) && i->ops[0] == phi; };
        auto index = [&](const Inst* i) { return i == phi || (cast(i) && i->ty == Ty::I64); };
        usize casts = usize(count_if(h->insts, cast));
        Inst* a = v->ops[0];
        if (a->op != Op::Add || a->block != h) continue;
        Inst* g = a->ops[0]->op == Op::GlobalAddr ? a->ops[0] : a->ops[1];
        Inst* s = g == a->ops[0] ? a->ops[1] : a->ops[0];
        u32 w = ty_size(v->mem);
        bool scaled = index(s) ? w == 1
                               : s->block == h && s->ops.size() == 2 && index(s->ops[0]) && s->ops[1]->is_const()
                && ((s->op == Op::Shl && s->ops[1]->imm < 4 && (1u << s->ops[1]->imm) == w)
                    || (s->op == Op::Mul && s->ops[1]->imm == w));
        if (g->op != Op::GlobalAddr || !scaled || g->imm < 0 || usize(g->imm) >= m.written_globals.size()
            || m.written_globals[g->imm] || h->insts.size() != (index(s) ? 5u : 6u) + casts)
            continue;
        const Global& gl = m.globals[g->imm];
        if (gl.tls || gl.size < u64(n) * w || !gl.relocs.empty()) continue;
        bool sorted_s = true, sorted_u = true;
        i64 prev = 0;
        Vec<i64> vals;
        for (i64 k = 0; k < n; ++k) {
            i64 val = init_value(gl, u64(k) * w, w, v->mem_signed);
            if (v->ty == Ty::I32) val = i32(u32(val));
            if (k) {
                sorted_s &= prev < val;
                sorted_u &= v->ty == Ty::I32 ? u32(prev) < u32(val)
                                             : u64(prev) < u64(val);
            }
            prev = val;
            vals.push_back(val);
        }
        if (!sorted_s && !sorted_u) continue;
        i32 max_id = 0;
        for (const Block* x : f.blocks) max_id = std::max(max_id, x->id);
        Vec<u8> reach(usize(max_id) + 1, 0);
        Vec<Block*> todo{e};
        reach[e->id] = 1;
        while (!todo.empty()) {
            Block* b = take_back(todo);
            for (Block* q : b->succs)
                if (q != h && !reach[q->id]) reach[q->id] = 1, todo.push_back(q);
        }
        bool ok = true;
        for (Block* b : f.blocks) {
            if (b == l || b == h) continue;
            bool on_e = reach[b->id];
            for (Inst* i : b->insts)
                for (usize k = 0; k < i->ops.size(); ++k) {
                    Inst* o = i->ops[k];
                    if (o->block != l && o->block != h) continue;
                    if (i->op == Op::Phi) {
                        Block* from = b->preds[k];
                        if (from == l) ok &= b == e && o == inc;
                        else ok &= o->block == h && !reach[from->id];
                    } else {
                        ok &= o->block == h && !on_e;
                    }
                }
        }
        if (!ok) continue;
        IRBuilder ib = IRBuilder(f).at_index(h, 1);
        Ty it = phi->ty;
        Inst* base = ib.constant(it, 0);
        Op le = sorted_s ? Op::Sle : Op::Ule;
        u64 span = sorted_s ? u64(vals.back()) - u64(vals[0])
                            : (v->ty == Ty::I32 ? u64(u32(vals.back()) - u32(vals[0]))
                                                : u64(vals.back()) - u64(vals[0]));
        if (n <= 65535 && span < u64(max<i64>(256, 4 * n))) {
            u32 ew = n <= 256 ? 1 : 2;
            Vec<u8> map((span + 1) * ew, 0);
            for (i64 k = 0; k < n; ++k) {
                u64 at = (u64(vals[k]) - u64(vals[0])) & (v->ty == Ty::I32 ? 0xFFFFFFFFu : ~u64{0});
                for (u32 j = 0; j < ew; ++j) map[at * ew + j] = u8(u64(k) >> (8 * j));
            }
            Inst* in;
            base = dense_index(m, f, ib, x, v->ty, vals[0], span, map, ew, it, &in);
        }
        for (i64 left = base->is_const() ? n : 1; left > 1;) {
            i64 half = left / 2;
            Inst* idx = base->is_const() ? ib.constant(it, half) : ib.make(Op::Add, it, {base, ib.constant(it, half)});
            Inst* off = idx;
            if (it == Ty::I32) off = ib.make(Op::ZExt, Ty::I64, {off});
            if (w > 1) off = ib.make(Op::Mul, Ty::I64, {off, ib.constant(Ty::I64, w)});
            Inst* ga = ib.make(Op::GlobalAddr, Ty::I64);
            set_imm(ga, g->imm);
            Inst* ld = ib.load(v->ty, v->mem, ib.make(Op::Add, Ty::I64, {ga, off}), v->mem_signed);
            ld->tbaa = v->tbaa;
            base = ib.select(ib.cmp(le, ld, x), idx, base);
            left -= half;
        }
        for (Block* b : f.blocks)
            if (b != l)
                for (Inst* i : b->insts)
                    if (i != phi) replace_operand(i, phi, base);
        for (Inst* p : e->phis())
            for (usize k = 0; k < e->preds.size(); ++k)
                if (e->preds[k] == l) add_operand(p, p->ops[k] == inc ? IRBuilder(f).entry_const(it, n) : p->ops[k]);
        e->preds.push_back(h);
        h->succs.replace(l, e);
        changed = true;
    }
    if (changed) remove_unreachable(f);
    return changed;
}

bool scan_sorted_tables(const Module& m, Function& f) {
    bool changed = false;
    for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
        Block* h = f.blocks[bi];
        if (h->preds.size() != 2 || h->succs.size() != 2 || h->insts.size() < 4) continue;
        Inst* phi = h->insts[0];
        if (phi->op != Op::Phi || h->insts[1]->op == Op::Phi || (phi->ty != Ty::I64 && phi->ty != Ty::I32)) continue;
        Inst* t = h->terminator();
        if (!t || t->op != Op::CondBr || h->succs[0] == h->succs[1]) continue;
        int li = -1, ci = -1;
        for (int k = 0; k < 2; ++k) {
            Block* p = h->preds[k];
            if (p == h || (p->preds.size() == 1 && p->preds[0] == h && p->succs.size() == 1 && p->insts.size() == 2))
                li = k;
        }
        if (li < 0) continue;
        Block* l = h->preds[li];
        for (int k = 0; k < 2; ++k)
            if (h->succs[k] == l) ci = k;
        Inst* start = phi->ops[1 - li];
        Inst* inc = phi->ops[li];
        if (ci < 0 || !start->is_const(0) || inc->op != Op::Add || inc->ops[0] != phi
            || !inc->ops[1]->is_const(1) || inc->block != l || (l != h && l->insts[0] != inc))
            continue;
        Block* e = h->succs[1 - ci];
        Inst* c = t->ops[0];
        if (!is_int_compare(c->op) || c->op == Op::Eq || c->op == Op::Ne || c->ops.size() != 2 || c->block != h)
            continue;
        int yi = c->ops[0]->block == h ? 0 : 1;
        Inst* y = c->ops[yi];
        Inst* x = c->ops[1 - yi];
        if (y->block != h || (!x->is_const() && x->block == h)) continue;
        Op cont = yi == 0 ? c->op : mirrored_compare(c->op);
        if (ci != 0) cont = inverted_compare(cont);
        bool sgn = cont == Op::Slt || cont == Op::Sle;
        if (!sgn && cont != Op::Ult && cont != Op::Ule) continue;
        i64 kadd = 0;
        Inst* v = y;
        if (y->op == Op::Add && y->ops[1]->is_const()) kadd = y->ops[1]->imm, v = y->ops[0];
        if (v->op != Op::Load || v->block != h || (v->ty != Ty::I32 && v->ty != Ty::I64)) continue;
        if (v->ty == Ty::I64 && kadd) continue;
        Vec<const Inst*> mine{phi, v, c, t};
        if (y != v) mine.push_back(y);
        if (l == h) mine.push_back(inc);
        Inst* g = nullptr;
        i64 off = 0, w = 0;
        bool ok = true;
        auto walk = [&](auto& self, Inst* a, i64 mult, int depth) -> void {
            if (!ok) return;
            if (depth > 6 || std::abs(mult) > 64) { ok = false; return; }
            Inst* u = (a->op == Op::SExt || a->op == Op::ZExt || a->op == Op::Trunc) ? a->ops[0] : a;
            if (a->block == h && a != phi) mine.push_back(a);
            if (u == phi) w += mult;
            else if (u == inc && l == h) w += mult, off += mult;
            else if (a->is_const())
                ok = !__builtin_mul_overflow(mult, a->imm, &mult) && !__builtin_add_overflow(off, mult, &off);
            else if (a->op == Op::GlobalAddr && mult == 1 && !g) g = a;
            else if (a->op == Op::Add && a->ty == Ty::I64) self(self, a->ops[0], mult, depth + 1), self(self, a->ops[1], mult, depth + 1);
            else if (a->op == Op::Shl && a->ty == Ty::I64 && a->ops[1]->is_const() && a->ops[1]->imm >= 0 && a->ops[1]->imm < 4)
                self(self, a->ops[0], mult << a->ops[1]->imm, depth + 1);
            else if (a->op == Op::Mul && a->ty == Ty::I64 && a->ops[1]->is_const() && std::abs(a->ops[1]->imm) <= 64)
                self(self, a->ops[0], mult * a->ops[1]->imm, depth + 1);
            else ok = false;
        };
        walk(walk, v->ops[0], 1, 0);
        if (!ok || !g || w <= 0 || off < 0 || g->imm < 0 || usize(g->imm) >= m.written_globals.size()
            || m.written_globals[g->imm])
            continue;
        for (const Inst* i : h->insts)
            ok &= contains(mine, i)
                || ((i->op == Op::SExt || i->op == Op::ZExt || i->op == Op::Trunc) && (i->ops[0] == phi || i->ops[0] == inc));
        if (!ok) continue;
        const Global& gl = m.globals[g->imm];
        u32 width = ty_size(v->mem);
        if (gl.tls || !gl.relocs.empty() || gl.size < u64(off) + width) continue;
        i64 n = i64((gl.size - u64(off) - width) / u64(w)) + 1;
        if (n < 8 || n > 4096) continue;
        Vec<i64> ys;
        for (i64 k = 0; k < n && ok; ++k) {
            i64 val = init_value(gl, u64(off + k * w), width, v->mem_signed);
            if (v->ty == Ty::I32) {
                val = sgn || v->mem_signed ? i64(i32(u32(val)))
                                           : i64(u32(val));
                i64 s = val + kadd;
                ok &= sgn ? s >= INT32_MIN && s <= INT32_MAX : s >= 0 && s <= i64(UINT32_MAX);
                val = s;
            }
            if (k) ok &= sgn ? ys.back() <= val : u64(ys.back()) <= u64(val);
            ys.push_back(val);
        }
        if (!ok) continue;
        IRBuilder ib = IRBuilder(f).at_index(h, 1);
        Ty it = phi->ty, vt = v->ty;
        Inst* jv;
        u64 span = u64(ys.back()) - u64(ys[0]);
        if (vt == Ty::I32) span &= 0xFFFFFFFFu;
        bool dense = span < u64(max<i64>(256, 4 * n)) && n <= 65535;
        if (!dense && n < 16) continue;
        if (dense) {
            u32 ew = n < 256 ? 1 : 2;
            Vec<u8> map((span + 1) * ew, 0);
            for (u64 d = 0, cnt = 0; d <= span; ++d) {
                i64 xv = i64(u64(ys[0]) + d);
                while (cnt < ys.size() && eval_compare(cont, ys[cnt], xv, true)) ++cnt;
                for (u32 j = 0; j < ew; ++j) map[d * ew + j] = u8(cnt >> (8 * j));
            }
            Inst *in, *lut = dense_index(m, f, ib, x, vt, ys[0], span, map, ew, it, &in);
            Op below = sgn ? Op::Slt : Op::Ult;
            Inst* lo = ib.cmp(below, x, ib.constant(vt, ys[0]));
            Inst* out = ib.select(lo, ib.constant(it, 0), ib.constant(it, n));
            jv = ib.select(in, lut, out);
        } else {
            Inst* b = ib.constant(it, 0);
            auto entry = [&](Inst* idx) {
                Inst* o = it == Ty::I32 ? ib.make(Op::ZExt, Ty::I64, {idx}) : idx;
                if (w > 1) o = ib.make(Op::Mul, Ty::I64, {o, ib.constant(Ty::I64, w)});
                Inst* ga = ib.make(Op::GlobalAddr, Ty::I64);
                set_imm(ga, g->imm);
                Inst* ld = ib.load(vt, v->mem, ib.make(Op::Add, Ty::I64, {ib.make(Op::Add, Ty::I64, {ga, ib.constant(Ty::I64, off)}), o}), v->mem_signed);
                ld->tbaa = v->tbaa;
                return kadd ? ib.make(Op::Add, vt, {ld, ib.constant(vt, kadd)}) : ld;
            };
            for (i64 left = n; left > 1;) {
                i64 half = left / 2;
                Inst* idx = b->is_const() ? ib.constant(it, half) : ib.make(Op::Add, it, {b, ib.constant(it, half)});
                b = ib.select(ib.cmp(cont, entry(idx), x), idx, b);
                left -= half;
            }
            Inst* last = ib.cmp(cont, entry(b), x);
            jv = ib.make(Op::Add, it, {b, it == Ty::I32 ? last : ib.make(Op::ZExt, Ty::I64, {last})});
        }
        for (Inst* i : insts_of(f))
            if (i != phi) replace_operand(i, phi, jv);
        remove_pred(l, h);
        set_form(t, Op::Br, {});
        h->succs = BlockList{e};
        changed = true;
    }
    if (changed) remove_unreachable(f);
    return changed;
}

static bool recurs(const Inst* v, const Inst* phi, int depth) {
    static thread_local Vec<const Inst*> cur, next;
    static thread_local UnorderedSet<const Inst*> seen;
    cur.clear(), seen.clear();
    cur.push_back(v);
    for (;; --depth) {
        next.clear();
        for (const Inst* x : cur) {
            if (x == phi) return true;
            if (depth == 0 || (x->op != Op::Phi && !is_pure(x->op))) continue;
            for (const Inst* o : x->ops)
                if (!o->is_const() && seen.insert(o).second) next.push_back(o);
        }
        if (next.empty()) return false;
        swap(cur, next);
    }
}

bool propagate_loop_constants(Function& f) {
    auto const_phi = [](const Block* b) {
        for (const Inst* i : b->phis()) {
            if (i->ty != Ty::I32 && i->ty != Ty::I64) continue;
            if (none_of(i->ops, [](const Inst* o) { return o->is_const(); })) continue;
            for (const Inst* o : i->ops) {
                if (o->is_const()) continue;
                bool step = (o->op == Op::Add || o->op == Op::Sub) && o->ops[0] == i && o->ops[1]->is_const()
                    && o->ops[1]->imm != 0;
                if (o != i && !step && recurs(o, i, 6)) return true;
            }
        }
        return false;
    };
    constexpr usize max_blocks = 100;
    constexpr int max_rounds = 12;
    if (f.blocks.size() > max_blocks || !any_of(f.blocks, const_phi)) return false;
    Vec<Block*> order;
    UnorderedMap<const Block*, u32> pos;
    {
        Vec<Pair<Block*, usize>> stack{{f.blocks[0], 0}};
        pos.emplace(f.blocks[0], 0);
        while (!stack.empty()) {
            auto& [b, k] = stack.back();
            if (k < b->succs.size()) {
                Block* s = b->succs[k++];
                if (pos.emplace(s, 0).second) stack.push_back({s, 0});
                continue;
            }
            order.push_back(b);
            stack.pop_back();
        }
        reverse(order);
        for (usize k = 0; k < order.size(); ++k) pos[order[k]] = u32(k);
    }
    auto rpo = [&](const Block* b) -> i64 {
        auto it = pos.find(b);
        return it == pos.end() ? -1 : i64(it->second);
    };
    bool any = false;
    for (const Block* b : order) {
        if (!const_phi(b)) continue;
        i64 at = rpo(b);
        if (any_of(b->preds, [&](const Block* p) { return rpo(p) >= at; })) {
            any = true;
            break;
        }
    }
    if (!any) return false;
    enum : u8 { Top, Known, Bottom };
    usize n = usize(f.next_id);
    Vec<u8> state(n, Top);
    Vec<i64> val(n, 0);
    Vec<u8> reached(order.size(), 0);
    auto is_int = [](Ty t) { return t == Ty::I32 || t == Ty::I64; };
    auto edge = [&](const Block* p, const Block* b) {
        if (i64 r = rpo(p); r < 0 || !reached[r]) return false;
        const Inst* t = p->terminator();
        if (!t || t->op != Op::CondBr) return true;
        const Inst* c = t->ops[0];
        u8 s = c->is_const() ? Known : state[c->id];
        if (s == Top) return false;
        if (s == Bottom) return true;
        i64 v = c->is_const() ? c->imm : val[c->id];
        return p->succs[v ? 0 : 1] == b;
    };
    reached[0] = 1;
    int rounds = 0;
    for (bool changed = true; changed;) {
        if (++rounds > max_rounds) return false;
        changed = false;
        for (Block* b : order) {
            auto r = usize(rpo(b));
            if (!reached[r]) {
                if (none_of(b->preds, [&](const Block* p) { return edge(p, b); })) continue;
                reached[r] = 1;
                changed = true;
            }
            for (Inst* i : b->insts) {
                auto id = usize(i->id);
                if (id >= n || state[id] == Bottom) continue;
                auto get = [&](const Inst* o, i64& v) -> u8 {
                    if (o->is_const()) {
                        v = o->imm;
                        return Known;
                    }
                    if (usize(o->id) >= n || !is_int(o->ty)) return Bottom;
                    v = val[o->id];
                    return state[o->id];
                };
                u8 s = Bottom;
                i64 v = 0;
                if (!is_int(i->ty)) {
                } else if (i->op == Op::Const) {
                    s = Known, v = i->imm;
                } else if (i->op == Op::Phi) {
                    s = Top;
                    for (usize k = 0; k < i->ops.size() && k < b->preds.size() && s != Bottom; ++k) {
                        if (!edge(b->preds[k], b)) continue;
                        i64 x;
                        u8 t = get(i->ops[k], x);
                        if (t == Top) continue;
                        if (t == Bottom || (s == Known && x != v)) s = Bottom;
                        else s = Known, v = x;
                    }
                } else if (i->op == Op::Select) {
                    i64 c, x, y;
                    u8 sc = get(i->ops[0], c);
                    if (sc == Known) {
                        s = get(i->ops[c ? 1 : 2], v);
                    } else if (sc == Top) {
                        s = Top;
                    } else {
                        u8 sx = get(i->ops[1], x), sy = get(i->ops[2], y);
                        s = sx == Bottom || sy == Bottom ? Bottom : sx == Top || sy == Top ? Top : x == y ? Known : Bottom;
                        v = x;
                    }
                } else if (i->ops.size() == 1 && is_int(i->ops[0]->ty)
                           && (i->op == Op::SExt || i->op == Op::ZExt || i->op == Op::Trunc || i->op == Op::SExt8
                               || i->op == Op::ZExt8 || i->op == Op::SExt16 || i->op == Op::ZExt16 || i->op == Op::Neg
                               || i->op == Op::Not)) {
                    i64 x;
                    s = get(i->ops[0], x);
                    v = fold_int_unary(i->op, x);
                } else if (i->ops.size() == 2 && is_int(i->ops[0]->ty) && is_int(i->ops[1]->ty)
                           && ((i->op >= Op::Add && i->op <= Op::Rotl) || is_int_compare(i->op))) {
                    i64 x, y;
                    u8 sx = get(i->ops[0], x), sy = get(i->ops[1], y);
                    s = sx == Bottom || sy == Bottom ? Bottom : sx == Top || sy == Top ? Top : Known;
                    if (s == Known && !fold_int_binary(i->op, x, y, i->ops[0]->ty == Ty::I64, v)) s = Bottom;
                }
                if (s == Known) v = const_imm(i->ty, v);
                if (s == Top || (s == state[id] && (s != Known || v == val[id]))) continue;
                if (state[id] == Known && s == Known) s = Bottom;
                state[id] = s, val[id] = v;
                changed = true;
            }
        }
    }
    Vec<Inst*> phis;
    for (Block* b : order)
        if (reached[rpo(b)])
            for (Inst* i : b->phis())
                if (usize(i->id) < n && state[i->id] == Known) phis.push_back(i);
    if (phis.empty()) return false;
    bool did = false;
    Vec<Inst*> made(n, nullptr);
    IRBuilder ib(f);
    for (Inst* i : phis) made[i->id] = ib.entry_const(i->ty, val[i->id]);
    for (Block* b : order) {
        if (!reached[rpo(b)]) continue;
        for (Inst* i : b->insts)
            did |= map_operands(i, [&](Inst* o) {
                auto id = usize(o->id);
                return o->op != Op::Phi || id >= n || !made[id] ? o : made[id];
            });
    }
    if (!did)
        for (Inst* i : phis) f.blocks[0]->erase_inst(made[i->id]);
    return did;
}

#if FTLC_CUDA
static bool shrinks_interval(Block* body) {
    const Inst* branch = body->terminator();
    if (branch->op != Op::CondBr || branch->ops[0]->op != Op::Slt) return false;
    const Inst* test = branch->ops[0];
    const Inst *left = test->ops[0], *right = test->ops[1];
    if (left->op != Op::Select || right->op != Op::Select || left->ops[0] != right->ops[0]) return false;
    CountedLoop loop;
    if (!self_loop(body, loop, false)) return false;
    const int arm = left->ops[1]->op == Op::Phi ? 1 : 2;
    const Inst *lower = left->ops[arm], *upper = right->ops[3 - arm];
    const auto carried = [&](const Inst* phi, const Inst* next) {
        return phi->op == Op::Phi && phi->block == body && phi->ops[loop.back_idx] == next;
    };
    if (!carried(lower, left) || !carried(upper, right)) return false;
    const Inst* start = lower->ops[loop.pre_idx];
    if (!start->is_const() || start->imm < 0) return false;
    const Inst *middle = right->ops[arm], *next = left->ops[3 - arm];
    if (next->op != Op::Add || next->ops[0] != middle || !next->ops[1]->is_const(1)) return false;
    if (middle->op != Op::Sar || !middle->ops[1]->is_const(1)) return false;
    const Inst* sum = middle->ops[0];
    if (sum->op != Op::Add) return false;
    const Inst* bias = sum->ops[1];
    if (bias->op == Op::Shr && bias->ops[0] == sum->ops[0] && bias->ops[1]->is_const(ty_size(sum->ty) * 8 - 1))
        sum = sum->ops[0];
    if (sum->op != Op::Add || !sum->nsw) return false;
    return (sum->ops[0] == lower && sum->ops[1] == upper) || (sum->ops[1] == lower && sum->ops[0] == upper);
}

static bool read_only_in_loop(const Inst* local, const Block* body, const UseLists& users) {
    const auto safe = [body](const Inst* use, const Inst* address) {
        if (use->op == Op::Load) return use->block == body;
        return use->op == Op::Store && use->ops[0] == address && use->ops[1] != address;
    };
    for (const Inst* use : users.of(local)) {
        if (safe(use, local)) continue;
        if (use->op != Op::Add || use->int_addr || use->ops[0] != local || use->ops[1] == local) return false;
        for (const Inst* access : users.of(use))
            if (!safe(access, use)) return false;
    }
    return true;
}

static bool bounded_step(const Inst* cmp, const Block* head, const Block* tail) {
    if (!(op_bit_lo(cmp->op) & counted_cmps)) return false;
    const Inst *next = cmp->ops[0], *bound = cmp->ops[1];
    if (next->op != Op::Add || !next->ops[1]->is_const() || (next->ty != Ty::I32 && next->ty != Ty::I64)) return false;
    if (!bound->is_const() && (bound->block == head || bound->block == tail)) return false;
    const Inst* counter = next->ops[0];
    if (counter->op != Op::Phi || counter->block != head || counter->ops[pred_index(head, tail)] != next) return false;
    const i64 step = next->ops[1]->imm;
    return step == 1 || (cmp->op == Op::Ne && (step & 1)) || (cmp->op == Op::Slt && step > 0 && next->nsw);
}

#endif
bool remove_empty_counted_loops(Function& f) {
    bool did = false;
#if FTLC_CUDA
    UseLists users;
#else
    Vec<u8> read_outside;
#endif
    for (Block* b : f.blocks) {
#if FTLC_CUDA
        if (b->succs.size() != 2 || b->preds.size() != 2 || b->insts[0]->op != Op::Phi
            || b->terminator()->op != Op::CondBr || b->succs[1] == b)
            continue;
        const Inst* cond = b->terminator()->ops[0];
        Block* tail = b;
        int side = 0;
        if (b->succs[0] == b) {
            if (!bounded_step(cond, b, b) && !shrinks_interval(b)
                && !(cond->op == Op::And && (bounded_step(cond->ops[0], b, b) || bounded_step(cond->ops[1], b, b))))
                continue;
        } else {
            side = b->succs[0]->preds.size() == 1 ? 0 : 1;
            tail = b->succs[side];
            const Block* exit = b->succs[1 - side];
            if (tail->preds.size() != 1 || tail->succs.size() != 2 || tail->succs[0] != b || tail->succs[1] != exit
                || exit->count_leading(Op::Phi) || tail->terminator()->op != Op::CondBr)
                continue;
            if (!(side == 0 && bounded_step(cond, b, tail)) && !bounded_step(tail->terminator()->ops[0], b, tail))
                continue;
        }
        const Inst* local = nullptr;
        const auto effect = [&](const Block* block) {
            for (const Inst* i : block->insts) {
                if (!has_side_effects(i->op) || i == block->terminator()) continue;
                if (i->op != Op::Store || b != tail) return true;
                const Inst* base = i->ops[0];
                if (base->op == Op::Add && !base->int_addr) base = base->ops[0];
                if (base->op != Op::Alloca || (local && local != base)) return true;
                local = base;
            }
            return false;
        };
        if (effect(b) || (tail != b && effect(tail))) continue;
        if (users.empty()) {
            if (any_of(b->succs[1 - side]->insts, [=](const Inst* i) {
                    return any_of(i->ops, [=](const Inst* x) { return x->block == b || x->block == tail; });
                }))
                continue;
            users.build(f);
        }
        const auto escapes = [&](const Block* block) {
            for (const Inst* i : block->insts)
                for (const Inst* use : users.of(i))
                    if (use->block != b && use->block != tail) return true;
            return false;
        };
        if (escapes(b) || (tail != b && escapes(tail))) continue;
        if (local) {
            if (!read_only_in_loop(local, b, users)) continue;
            b->erase_if([](Inst* i) { return i->op == Op::Store; });
#else
        CountedLoop c;
        if (!counted_loop(b, c, counted_cmps, false, true) || (c.next->ty != Ty::I32 && c.next->ty != Ty::I64)) continue;
        const Inst *cmp = c.cmp, *next = c.next;
        i64 step = c.step;
        bool ends = step == 1 || (cmp->op == Op::Ne && (step & 1)) || (cmp->op == Op::Slt && step > 0 && next->nsw);
        if (!ends) continue;
        bool pure = true;
        for (const Inst* i : b->insts)
            if (i != b->terminator() && i->op != Op::Phi && !is_pure(i->op)) {
                pure = false;
                break;
            }
        if (!pure) continue;
        if (read_outside.empty()) {
            read_outside.assign(usize(f.next_id), 0);
            for (const Block* o : f.blocks)
                for (const Inst* i : o->insts)
                    for (const Inst* x : i->ops) read_outside[x->id] |= x->block != o;
#endif
        }
#if FTLC_CUDA
        set_operand(b->terminator(), 0, IRBuilder(f).entry_const(Ty::I32, side));
#else
        if (any_of(b->insts, [&](const Inst* x) { return read_outside[x->id] != 0; })) continue;
        set_operand(b->terminator(), 0, IRBuilder(f).entry_const(Ty::I32, 0));
#endif
        did = true;
    }
    return did;
}

bool evaluate_constant_loops(Function& f) {
    constexpr int max_trips = 256;
    constexpr usize max_steps = 8192;
    auto is_int = [](Ty t) { return t == Ty::I32 || t == Ty::I64; };
    bool did = false;
    Vec<i64> val;
    Vec<i64> next;
    UseLists users;
    Vec<u32> pos;
    Vec<Inst*> readers;
    for (Block* b : f.blocks) {
        if (b->preds.size() != 2 || b->succs.size() != 2 || (b->succs[0] == b) == (b->succs[1] == b)) continue;
        usize back = b->preds[0] == b ? 0 : 1;
        if (b->preds[1 - back] == b) continue;
        Inst* term = b->terminator();
        if (!term || term->op != Op::CondBr || term->ops[0]->is_const() || term->ops[0]->block != b) continue;
        usize np = 0, n = b->insts.size() - 1;
        bool ok = b->insts[n] == term;
        for (usize k = 0; k < n && ok; ++k) {
            const Inst* i = b->insts[k];
            auto inside = [&](const Inst* o) { return o->is_const() || (o->block == b && is_int(o->ty) && o != term); };
            if (!is_int(i->ty)) ok = false;
            else if (i->op == Op::Phi)
                ok = np++ == k && i->ops.size() == 2 && i->ops[1 - back]->is_const() && inside(i->ops[back]);
            else if (i->op == Op::Select || (i->ops.size() == 1 && (i->op == Op::SExt || i->op == Op::ZExt
                         || i->op == Op::Trunc || i->op == Op::Neg || i->op == Op::Not))
                     || (i->ops.size() == 2 && ((i->op >= Op::Add && i->op <= Op::Rotl) || is_int_compare(i->op))))
                for (const Inst* o : i->ops) ok &= inside(o);
            else ok = false;
        }
        if (!ok || np == 0) continue;
        auto index = [&](const Inst* o) {
            for (usize k = 0; k < n; ++k)
                if (b->insts[k] == o) return k;
            return n;
        };
        Vec<Vec<usize>> at(n);
        for (usize k = 0; k < n; ++k)
            for (const Inst* o : b->insts[k]->ops) at[k].push_back(o->is_const() ? n : index(o));
        val.assign(n, 0);
        for (usize k = 0; k < np; ++k) val[k] = b->insts[k]->ops[1 - back]->imm;
        auto get = [&](usize k, usize j) { return at[k][j] == n ? b->insts[k]->ops[j]->imm : val[at[k][j]]; };
        bool stays = b->succs[0] == b;
        usize steps = 0;
        int trip = 0;
        usize cond_at = index(term->ops[0]);
        bool ended = false, failed = false;
        for (; trip < max_trips && !failed; ++trip) {
            for (usize k = np; k < n && !failed; ++k) {
                Inst* i = b->insts[k];
                i64 v = 0;
                if (i->op == Op::Select) v = get(k, 0) ? get(k, 1) : get(k, 2);
                else if (i->ops.size() == 1) v = fold_int_unary(i->op, get(k, 0));
                else if (!fold_int_binary(i->op, get(k, 0), get(k, 1), i->ops[0]->ty == Ty::I64, v))
                    failed = true;
                val[k] = const_imm(i->ty, v);
            }
            steps += n;
            if (failed || steps > max_steps) break;
            if ((val[cond_at] != 0) != stays) {
                ended = true;
                break;
            }
            next.resize(np);
            for (usize k = 0; k < np; ++k) next[k] = get(k, back);
            for (usize k = 0; k < np; ++k) val[k] = next[k];
        }
        if (!ended) continue;
        IRBuilder ib(f);
        if (users.empty()) {
            users.build(f);
            pos.assign(usize(f.next_id), 0);
            u32 at_inst = 0;
            for (const Inst* i : insts_of(f)) pos[i->id] = at_inst++;
        }
        readers.clear();
        for (usize k = 0; k < n; ++k)
            for (Inst* i : users.of(b->insts[k]))
                if (i->block != b) readers.push_back(i);
        sort(readers, [&](const Inst* x, const Inst* y) {
            return pos[x->id] < pos[y->id];
        });
        readers.erase(std::unique(readers.begin(), readers.end()), readers.end());
        for (Inst* i : readers)
            map_operands(i, [&](Inst* x) {
                usize k = x->block == b && x != term ? index(x) : n;
                return k < n ? ib.entry_const(x->ty, val[k]) : x;
            });
        set_operand(term, 0, ib.entry_const(Ty::I32, stays ? 0 : 1));
        did = true;
    }
    return did;
}

bool fold_counting_loops(Function& f) {
    bool did = false;
    Vec<Vec<Inst*>> used_by;
    Vec<Block*> owner;
    bool scanned = false;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!counted_loop(b, c, counted_cmps, false, true) || c.pre->terminator() == nullptr
            || (c.next->ty != Ty::I32 && c.next->ty != Ty::I64))
            continue;
        Inst *term = b->terminator(), *cmp = c.cmp, *n = c.bound, *iv = c.iv;
        Block* pre = c.pre;
        usize back = c.back_idx;
        i64 step = c.step;
        if (step != 1 && !(cmp->op == Op::Ne && step == -1)) continue;
        bool pure = true;
        for (const Inst* i : b->insts)
            pure &= i == term || i->op == Op::Phi || is_pure(i->op);
        if (!pure) continue;
        struct Rec {
            Inst *p, *a, *c, *cond;
            Op op;
            bool on_true, int_addr;
        };
        auto invariant = [&](this auto& self, const Inst* x, int depth = 8) -> bool {
            if (x->is_const() || x->block != b) return true;
            if (depth == 0 || x->op == Op::Phi || !is_pure(x->op)) return false;
            for (const Inst* o : x->ops)
                if (!self(o, depth - 1)) return false;
            return true;
        };
        auto hoist = [&](this auto& self, Inst* x) -> void {
            if (x->block != b) return;
            for (Inst* o : x->ops) self(o);
            b->erase_inst(x);
            pre->insert_before_terminator(x);
        };
        Inst* gate = pre->terminator();
        bool entered = false;
        if (cmp->op != Op::Ne && gate->op == Op::CondBr && pre->succs[0] == b && pre->succs[1] != b) {
            Inst* test = gate->ops[0];
            entered = (test->op == cmp->op && same_value(test->ops[0], c.start) && same_value(test->ops[1], n))
                      || (test->op == mirrored_compare(cmp->op) && same_value(test->ops[0], n)
                          && same_value(test->ops[1], c.start));
        }
        auto index_step = [&](const Inst* x) -> const Inst* {
            if (entered && iv->ty == Ty::I32 && x->ty == Ty::I64 && x->op == (cmp->op == Op::Slt ? Op::SExt : Op::ZExt))
                x = x->ops[0];
            if (x == iv || x == c.next) return x;
            if (x->op == Op::Add && x->ty == iv->ty && x->ops[0] == iv && x->ops[1]->is_const(step)) return c.next;
            return nullptr;
        };
        auto step_of = [&](const Inst* u, const Inst* p, Rec& r) {
            if ((u->op != Op::Add && u->op != Op::Sub) || u->block != b || u->ty != p->ty || u->ops[0] != p)
                return false;
            Inst* delta = u->ops[1];
            if (index_step(delta)) {
                if (r.cond || delta->ty != p->ty) return false;
            } else if (!invariant(delta)) return false;
            r.op = u->op, r.c = delta, r.int_addr = u->int_addr;
            return true;
        };
        auto recurrence = [&](Inst* v, Rec& r) {
            Inst* p = v->op == Op::Phi ? v : v->ops.empty() ? nullptr : v->ops[0];
            if (v->op == Op::Select) p = v->ops[1]->op == Op::Phi ? v->ops[1] : v->ops[2];
            if (!p || p->op != Op::Phi || p->block != b || (p->ty != Ty::I32 && p->ty != Ty::I64) || p->ops.size() != 2)
                return false;
            Inst* a = p->ops[back];
            r = {p, a, nullptr, nullptr, Op::Add, false, false};
            if (a->op == Op::Select) {
                if (a->block != b || !invariant(a->ops[0])) return false;
                r.cond = a->ops[0];
                r.on_true = a->ops[2] == p;
                if (!r.on_true && a->ops[1] != p) return false;
                if (!step_of(a->ops[r.on_true ? 1 : 2], p, r)) return false;
                if (v != p && v != a) return false;
            } else {
                if (!step_of(a, p, r)) return false;
                auto same = [](const Inst* x, const Inst* y) {
                    return x == y || (x->is_const() && y->is_const() && x->imm == y->imm);
                };
                if (v != p && v != a && (v->op != a->op || v->ops[0] != p || !same(v->ops[1], a->ops[1]))) return false;
            }
            return true;
        };
        if (!scanned) {
            scanned = true;
            usize top = 0;
            for (Block* o : f.blocks) top = max(top, usize(o->id) + 1);
            owner.assign(top, nullptr);
            used_by.assign(top, {});
            for (Block* o : f.blocks) owner[o->id] = o;
            for (Block* o : f.blocks)
                for (Inst* i : o->insts)
                    for (Inst* x : i->ops) {
                        Block* xb = x->block;
                        if (xb == o || usize(xb->id) >= top || owner[xb->id] != xb
                            || !contains(xb->succs, xb))
                            continue;
                        Vec<Inst*>& u = used_by[xb->id];
                        if (!contains(u, x)) u.push_back(x);
                    }
        }
        Vec<Inst*> own;
        bool alone = usize(b->id) >= owner.size() || owner[b->id] != b
                     || !contains(b->succs, b);
        if (alone)
            for (Block* o : f.blocks)
                if (o != b)
                    for (Inst* i : o->insts)
                        for (Inst* x : i->ops)
                            if (x->block == b && !contains(own, x)) own.push_back(x);
        const Vec<Inst*>& used = alone ? own : used_by[b->id];
        bool ok = !used.empty();
        Vec<Rec> recs(used.size());
        for (usize q = 0; q < used.size() && ok; ++q) ok = recurrence(used[q], recs[q]);
        if (!ok) continue;
        for (const Rec& r : recs) {
            if (!index_step(r.c)) hoist(r.c);
            if (r.cond) hoist(r.cond);
        }
        hoist(n);
        IRBuilder ib = IRBuilder(f).before_terminator(pre);
        Inst* s = iv->ops[1 - back];
        Inst* k;
        if (cmp->op == Op::Ne || entered) {
            k = step == 1 ? ib.make(Op::Sub, iv->ty, {n, s}) : ib.make(Op::Sub, iv->ty, {s, n});
        } else {
            Inst* first = ib.cmp(cmp->op, ib.make(Op::Add, iv->ty, {s, ib.constant(iv->ty, 1)}), n);
            k = ib.select(first, ib.make(Op::Sub, iv->ty, {n, s}), ib.constant(iv->ty, 1));
        }
        Vec<Pair<Inst*, Inst*>> exit_value;
        for (usize q = 0; q < used.size(); ++q) {
            Inst* v = used[q];
            const Rec& r = recs[q];
            Ty t = r.p->ty;
            Inst* kx = k;
            if (ty_size(t) > ty_size(k->ty)) {
                if (entered) kx = ib.make(Op::ZExt, t, {k});
                else {
                    Inst* prev = ib.make(Op::Sub, k->ty, {k, ib.constant(k->ty, 1)});
                    kx = ib.make(Op::Add, t, {ib.make(Op::ZExt, t, {prev}), ib.constant(t, 1)});
                }
            } else if (ty_size(t) < ty_size(k->ty)) kx = ib.make(Op::Trunc, t, {k});
            Inst* c = r.c;
            if (r.cond) c = r.on_true ? ib.select(r.cond, c, ib.constant(t, 0)) : ib.select(r.cond, ib.constant(t, 0), c);
            Inst* total;
            if (const Inst* index = index_step(c)) {
                Inst* one = ib.constant(t, 1);
                Inst* m = ib.make(Op::Sub, t, {kx, one});
                Inst* half = entered ? ib.make(Op::Shr, t, {kx, one})
                                     : ib.make(Op::Add, t, {ib.make(Op::Shr, t, {m, one}), ib.make(Op::And, t, {m, one})});
                Inst* tri = ib.make(Op::Mul, t, {half, ib.make(Op::Or, t, {m, one})});
                Op dir = step == 1 ? Op::Add : Op::Sub;
                Inst* start = t == iv->ty ? s : ib.make(c->op, t, {s});
                Inst* first = index == iv ? start : ib.make(dir, t, {start, one});
                total = ib.make(dir, t, {ib.make(Op::Mul, t, {kx, first}), tri});
                if (v == r.p) c = ib.make(dir, t, {first, m});
            } else {
                total = ib.make(Op::Mul, t, {kx, c});
            }
            Inst* last = ib.make(r.op, t, {r.p->ops[1 - back], total});
            last->int_addr = r.int_addr;
            exit_value.emplace_back(v, v != r.p ? last : ib.make(r.op == Op::Add ? Op::Sub : Op::Add, t, {last, c}));
            exit_value.back().second->int_addr = r.int_addr;
        }
        for (Block* o : f.blocks) {
            if (o == b) continue;
            for (Inst* i : o->insts)
                map_operands(i, [&](Inst* x) {
                    if (x->block == b)
                        for (auto& [v, w] : exit_value)
                            if (x == v) x = w;
                    return x;
                });
        }
        set_operand(term, 0, IRBuilder(f).entry_const(Ty::I32, 0));
        did = true;
        scanned = false;
    }
    return did;
}

static bool same_address(const Inst* a, const Inst* b, int depth) {
    if (a == b) return true;
    return depth && a->op == b->op && (a->op == Op::Add || a->op == Op::Shl) && a->ty == b->ty && same_address(a->ops[0], b->ops[0], depth - 1)
        && (a->ops[1]->is_const() && b->ops[1]->is_const() ? a->ops[1]->imm == b->ops[1]->imm
                                                          : same_address(a->ops[1], b->ops[1], depth - 1));
}

bool count_up_loops(Function& f) {
    auto above_min = [](const Inst* x) {
        return (x->is_const() && x->imm != std::numeric_limits<i64>::min()) || x->op == Op::SExt;
    };
    bool did = false;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!counted_loop(b, c, op_bit_lo(Op::Sge) | op_bit_lo(Op::Sgt), true, true) || c.next->ty != Ty::I64
            || c.step != -1 || (c.cmp->op == Op::Sge && !c.next->nsw && !above_min(c.bound)))
            continue;
        Inst *term = b->terminator(), *cmp = c.cmp, *next = c.next, *bound = c.bound, *iv = c.iv;
        Block* pre = c.pre;
        usize back = c.back_idx;
        auto root = [&](this auto& self, Inst* a) -> Inst* {
            if (a->op != Op::Add || a->block != b) return a;
            return a->ops[1]->is_const() || a->ops[1]->block == b ? self(a->ops[0]) : self(a->ops[1]);
        };
        bool shift = false, below = target_has_neon;
        for (Inst* x : b->insts)
            if (x->op == Op::Store)
                for (Inst* l : b->insts)
                    if (l->op == Op::Load && root(x->ops[0]) == root(l->ops[0]) && x->ops[0] != l->ops[0]) {
                        shift = true;
                        auto [xb, xo] = base_offset(x->ops[0], false);
                        auto [lb, lo] = base_offset(l->ops[0], false);
                        below &= same_address(xb, lb, 3) && lo < xo && x->mem == l->mem && b->index_of(l) < b->index_of(x);
                    }
        if (shift && !below) continue;
        auto users = [&](const Inst* v, Vec<Inst*>& out) {
            out.clear();
            for (Inst* x : insts_of(f))
                if (contains(x->ops, v)) out.push_back(x);
        };
        Vec<Inst*> us, vs;
        auto address = [&](const Inst* x, const Inst* v) {
            if (x->op != Op::Add || x->block != b || x->ty != Ty::I64) return false;
            const Inst* o = x->ops[0] == v ? x->ops[1] : x->ops[0];
            return (x->ops[0] == v || x->ops[1] == v) && !o->is_const() && o->block != b;
        };
        auto index_only = [&](this auto& self, const Inst* v, int depth) -> bool {
            users(v, us);
            Vec<Inst*> mine = us;
            for (Inst* u : mine) {
                if (u == next || u == iv || u == cmp || address(u, v)) continue;
                bool shl = u->op == Op::Shl && u->ops[0] == v && u->ops[1]->is_const() && u->ops[1]->imm >= 0
                    && u->ops[1]->imm <= 3;
                bool plus = u->op == Op::Add && u->ops[0] == v && u->ops[1]->is_const() && depth > 0;
                if (u->block != b || !(shl || plus)) return false;
                if (shl) {
                    users(u, vs);
                    if (!std::ranges::all_of(vs, [&](const Inst* x) { return address(x, u); })) return false;
                } else if (!self(u, depth - 1)) return false;
            }
            return true;
        };
        if (!index_only(iv, 1) || !index_only(next, 1)) continue;
        Inst* s = iv->ops[1 - back];
        IRBuilder ib = IRBuilder(f).before_terminator(pre);
        Inst* span = ib.make(Op::Sub, Ty::I64, {s, bound});
        if (cmp->op == Op::Sge) span = ib.make(Op::Add, Ty::I64, {span, ib.constant(Ty::I64, 1)});
        Inst* first = next->nsw || above_min(s) ? s : ib.make(Op::Add, Ty::I64, {s, ib.constant(Ty::I64, -1)});
        Inst* k = ib.select(ib.cmp(cmp->op, first, bound), span, ib.constant(Ty::I64, 1));
        Inst* j = f.new_inst(Op::Phi, Ty::I64);
        b->insert_at(0, j);
        usize pos = b->count_leading(Op::Phi);
        IRBuilder at = IRBuilder(f).at(b, pos);
        Inst* i = at.make(Op::Sub, Ty::I64, {s, j});
        for (Inst* x : insts_of(f))
            if (x != iv && x != i) replace_operand(x, iv, i);
        Inst* jsh[4] = {j, nullptr, nullptr, nullptr};
        struct Start {
            const Inst* base;
            i64 c, d;
            Inst* at;
        };
        Vec<Start> starts;
        for (usize q = pos + 1; q < b->insts.size(); ++q) {
            Inst* a = b->insts[q];
            if (a->op != Op::Add || a->ty != Ty::I64) continue;
            for (int side = 0; side < 2; ++side) {
                Inst* base = a->ops[side];
                Inst* x = a->ops[1 - side];
                i64 c = 0, d = 0;
                if (x->op == Op::Shl && x->ops[1]->is_const()) c = x->ops[1]->imm, x = x->ops[0];
                if (x->op == Op::Add && x->ops[0] == i && x->ops[1]->is_const()) d = x->ops[1]->imm, x = i;
                if (x != i || c < 0 || c > 3 || (!base->is_const() && base->block == b)) continue;
                if (!jsh[c]) jsh[c] = IRBuilder(f).at_index(b, pos + 1).make(Op::Shl, Ty::I64, {j, ib.constant(Ty::I64, c)});
                Inst* start = nullptr;
                for (const Start& k : starts)
                    if (shift && k.base == base && k.c == c && k.d == d) start = k.at;
                if (start) {
                    a->set_op(Op::Sub);
                    set_operands(a, {start, jsh[c]});
                    break;
                }
                Inst* sc = d ? ib.make(Op::Add, Ty::I64, {s, ib.constant(Ty::I64, d)}) : s;
                if (c) sc = ib.make(Op::Shl, Ty::I64, {sc, ib.constant(Ty::I64, c)});
                a->set_op(Op::Sub);
                start = ib.make(Op::Add, Ty::I64, {base, sc});
                starts.push_back({base, c, d, start});
                set_operands(a, {start, jsh[c]});
                break;
            }
        }
        for (usize q = pos + 1; shift && q < b->insts.size(); ++q) {
            Inst *a = b->insts[q], *p = a->ops.empty() ? nullptr : a->ops[0];
            if (a->op != Op::Add || a->ty != Ty::I64 || !a->ops[1]->is_const() || p->op != Op::Sub || p->block != b
                || p->ops[0]->block == b)
                continue;
            Inst* moved = ib.make(Op::Add, Ty::I64, {p->ops[0], a->ops[1]});
            a->set_op(Op::Sub);
            set_operands(a, {moved, p->ops[1]});
        }
        Inst* jn = IRBuilder(f).before_terminator(b).make(Op::Add, Ty::I64, {j, IRBuilder(f).entry_const(Ty::I64, 1)});
        jn->nsw = true;
        truncate_operands(j, 2);
        set_operand(j, back, jn);
        set_operand(j, 1 - back, IRBuilder(f).entry_const(Ty::I64, 0));
        set_operand(term, 0, IRBuilder(f).before_terminator(b).cmp(Op::Ult, jn, k));
        did = true;
    }
    return did;
}

namespace {
struct ConstImage {
    u8 v[64] = {}, known[64] = {};
};
struct Addressed {
    Vec<const Inst*> root;
    Vec<i64> offset;
    Vec<u32> pos;
    UnorderedMap<const Inst*, Vec<Pair<Inst*, i64>>> uses;
    const Inst* of(const Inst* a) const { return usize(a->id) < root.size() ? root[a->id] : nullptr; }
    Addressed(const Function& f, auto is_root) : root(usize(f.next_id), nullptr), offset(root.size(), 0) {
        bool any = false;
        for (const Inst* i : insts_of(f))
            if (is_root(i)) root[i->id] = i, any = true;
        if (!any) return;
        pos.resize(root.size(), 0);
        for (const Block* b : f.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) pos[b->insts[k]->id] = u32(k);
        for (bool grew = true; grew;) {
            grew = false;
            for (const Inst* i : insts_of(f))
                if (i64 o = 0; i->op == Op::Add && !root[i->id] && i->ops[1]->is_const())
                    if (const Inst* r = of(i->ops[0]);
                        r && !__builtin_add_overflow(offset[i->ops[0]->id], i->ops[1]->imm, &o) && o >= 0)
                        root[i->id] = r, offset[i->id] = o, grew = true;
        }
        for (Inst* i : insts_of(f))
            for (usize j = 0; j < i->ops.size(); ++j)
                if (const Inst* r = of(i->ops[j]); r && !(i->op == Op::Add && j == 0 && root[i->id]))
                    uses[r].push_back({i, offset[i->ops[j]->id]});
    }
};
usize access_bytes(Ty t) {
    return t == Ty::I8 ? 1 : t == Ty::I16 ? 2 : t == Ty::I32 ? 4 : t == Ty::I64 ? 8 : 0;
}
bool image_before(Addressed& ad, const Inst* x, const Inst* at, const Inst* consumer, ConstImage& img, int depth) {
    if (x->op != Op::Alloca || x->imm <= 0 || x->imm > 64) return false;
    for (usize q = 0; q < 64; ++q) img.v[q] = 0, img.known[q] = 1;
    auto it = ad.uses.find(x);
    if (it == ad.uses.end()) return true;
    const Block* b = at->block;
    auto before = [&](const Inst* u, const Inst* end) {
        return u->block == b && ad.pos[u->id] < ad.pos[end->id] ? ad.pos[u->id] : b->insts.size();
    };
    if (std::ranges::count_if(it->second, [&](const auto& u) { return u.first == consumer; }) > 1) return false;
    Vec<Pair<usize, Pair<Inst*, i64>>> events;
    bool consumed = false;
    for (auto [u, off] : it->second) {
        if (u == consumer && exchange(consumed, true)) return false;
        if (u == consumer || (u->op == Op::Load && ad.of(u->ops[0]))) continue;
        usize p = before(u, at);
        if (p >= b->insts.size()) return false;
        events.push_back({p, {u, off}});
    }
    stable_sort(events, [](const auto& l, const auto& r) { return l.first < r.first; });
    for (auto& [k, e] : events) {
        auto [u, off] = e;
        if (u->op == Op::Store && ad.of(u->ops[0]) == x && !ad.of(u->ops[1])) {
            usize w = access_bytes(u->mem);
            if (!w || !within(off, i64(w), 0, x->imm)) return false;
            const Inst* v = u->ops[1];
            if (v->op == Op::Const && !u->lifetime) {
                for (usize q = 0; q < w; ++q)
                    img.v[off + q] = u8(u64(v->imm) >> (8 * q)), img.known[off + q] = 1;
                continue;
            }
            const Inst* src = v->op == Op::Load && v->mem == u->mem ? ad.of(v->ops[0]) : nullptr;
            i64 so = src ? ad.offset[v->ops[0]->id] : 0;
            ConstImage from;
            if (src && src != x && depth < 2 && v->block == b && before(v, u) < b->insts.size()
                && within(so, i64(w), 0, 64) && image_before(ad, src, v, v, from, depth + 1)) {
                for (usize q = 0; q < w; ++q) img.v[off + q] = from.v[so + q], img.known[off + q] = from.known[so + q];
                continue;
            }
            for (usize q = 0; q < w; ++q) img.known[off + q] = 0;
        } else if (u->op == Op::MemCopy && u->ops[0] == x && u->ops[1] != x && depth < 2 && u->imm == x->imm) {
            if (!image_before(ad, u->ops[1], u, u, img, depth + 1)) return false;
        } else {
            return false;
        }
    }
    return true;
}
}

namespace {
struct CallSite {
    Inst* call;
    u32 callee, caller, at;
};
struct KnownParam {
    u8 s = 0;
    i64 v = 0;
};
struct CopyLoads {
    usize param;
    Vec<Pair<Inst*, i64>> loads;
};
Vec<CopyLoads> loads_of_copies(const Function& g, std::span<const CallSite> sites) {
    Vec<CopyLoads> found;
    if (g.is_runtime) return found;
    u64 cand = 0;
    for (usize k = 0; k < g.params.size() && k < 64; ++k)
        if (g.params[k] == ptr_ty && std::ranges::all_of(sites, [&](const CallSite& cs) {
                const Inst* a = k < cs.call->ops.size() ? cs.call->ops[k] : nullptr;
                if (!a || a->op != Op::Alloca || a->imm <= 0 || a->imm > 64
                    || std::count(cs.call->ops.begin(), cs.call->ops.end(), a) != 1)
                    return false;
                const Vec<Inst*>& in = cs.call->block->insts;
                for (usize q = cs.at; q-- > 0 && cs.at - q <= 16;)
                    if (const Inst* w = in[q]; (w->op == Op::Store || w->op == Op::MemCopy)
                        && (w->ops[0] == a || (w->ops[0]->op == Op::Add && w->ops[0]->ops[0] == a)))
                        return true;
                return false;
            }))
            cand |= u64{1} << k;
    if (!cand) return found;
    Addressed arg(g, [&](const Inst* i) { return i->op == Op::Arg && i->imm >= 0 && i->imm < 64 && (cand >> i->imm & 1); });
    Unique<Addressed> locals;
    auto read_only_copy = [&](const Inst* u, i64 off) {
        const Inst* d = u->ops[0];
        if (u->op != Op::MemCopy || off != 0 || !arg.of(u->ops[1]) || arg.offset[u->ops[1]->id] != 0 || arg.of(d)
            || d->op != Op::Alloca || d->imm != u->imm || d->imm <= 0 || d->imm > 64)
            return false;
        if (!locals) locals = std::make_unique<Addressed>(g, [](const Inst* i) { return i->op == Op::Alloca; });
        auto lu = locals->uses.find(d);
        if (lu == locals->uses.end()) return false;
        for (auto [v, voff] : lu->second)
            if (v != u && !(v->op == Op::Load && (v->ty == Ty::I32 || v->ty == Ty::I64) && access_bytes(v->mem)
                            && voff >= 0 && voff + i64(access_bytes(v->mem)) <= d->imm))
                return false;
        return true;
    };
    u64 bad = 0;
    for (auto& [r, us] : arg.uses) {
        CopyLoads c{usize(r->imm), {}};
        Vec<const Inst*> copies;
        for (auto [u, off] : us)
            if (read_only_copy(u, off)) copies.push_back(u->ops[0]);
            else if (u->op == Op::Load && (u->ty == Ty::I32 || u->ty == Ty::I64) && access_bytes(u->mem)
                     && off + i64(access_bytes(u->mem)) <= 64)
                c.loads.push_back({u, off});
            else bad |= u64{1} << c.param;
        for (const Inst* d : copies)
            for (auto [v, voff] : locals->uses.find(d)->second)
                if (v->op == Op::Load) c.loads.push_back({v, voff});
        if (!c.loads.empty()) found.push_back(std::move(c));
    }
    erase_if(found, [&](const CopyLoads& c) { return (bad >> c.param & 1) != 0; });
    std::ranges::sort(found, {}, &CopyLoads::param);
    return found;
}
}

static void propagate_constant_copies(Module& m, const Vec<u32>& start, const Vec<CallSite>& sites,
                                      const Vec<Vec<CopyLoads>>& copies) {
    auto is_alloca = [](const Inst* i) { return i->op == Op::Alloca; };
    Vec<Unique<Addressed>> callers(m.funcs.size());
    for (usize g = 0; g < copies.size(); ++g) {
        if (copies[g].empty()) continue;
        UnorderedMap<const Inst*, Inst*> repl;
        IRBuilder ib(*m.funcs[g]);
        for (const auto& [k, loads] : copies[g]) {
            ConstImage all;
            for (usize q = 0; q < 64; ++q) all.known[q] = 1;
            bool ok = true, first = true;
            for (u32 s = start[g]; s < start[g + 1] && ok; ++s) {
                const Inst* c = sites[s].call;
                Unique<Addressed>& ad = callers[sites[s].caller];
                if (!ad) ad = std::make_unique<Addressed>(*m.funcs[sites[s].caller], is_alloca);
                ConstImage img;
                ok = image_before(*ad, c->ops[k], c, c, img, 0);
                for (usize q = 0; q < 64; ++q)
                    all.known[q] = all.known[q] && img.known[q] && (first || all.v[q] == img.v[q]), all.v[q] = img.v[q];
                first = false;
            }
            if (!ok) continue;
            for (auto [ld, off] : loads) {
                usize w = access_bytes(ld->mem);
                u64 v = 0;
                bool known = true;
                for (usize q = 0; q < w; ++q) known &= all.known[off + q] != 0, v |= u64{all.v[off + q]} << (8 * q);
                if (!known) continue;
                if (ld->mem_signed && w < 8) v = u64(i64(v << (64 - 8 * w)) >> (64 - 8 * w));
                repl[ld] = ib.entry_const(ld->ty, ld->ty == Ty::I32 ? i64(i32(v)) : i64(v));
            }
        }
        if (repl.empty()) continue;
        for (Inst* i : insts_of(*m.funcs[g]))
            map_operands(i, [&](Inst* o) {
                auto r = repl.find(o);
                return r != repl.end() ? r->second : o;
            });
    }
}

void propagate_constant_arguments(Module& m) {
    if (!m.main) return;
    UnorderedSet<const Function*> from_asm;
    if (m.asm_fixes)
        for (const auto& [f, fixes] : *m.asm_fixes)
            for (const AsmFix& x : fixes)
                if (x.fn) from_asm.insert(x.fn);
    usize n = m.funcs.size();
    UnorderedMap<const Function*, u32> pos;
    pos.reserve(n);
    for (usize k = 0; k < n; ++k)
        if (const Function* f = m.funcs[k]; !f->is_runtime && f != m.main && !f->params.empty() && !f->blocks.empty()
            && !from_asm.contains(f))
            pos.emplace(f, u32(k));
    Vec<Vec<CallSite>> calls(n);
    for_each_function(m, m.funcs, [&](Function& f, usize k) {
        check_calls(f);
        const Block* b = nullptr;
        u32 at = 0;
        for (Inst* i : f.calls) {
            if (i->block != b) b = i->block, at = 0;
            while (b->insts[at] != i) ++at;
            if (i->callee && !i->callee->is_runtime)
                if (auto g = pos.find(i->callee); g != pos.end()) calls[k].push_back({i, g->second, u32(k), at});
        }
    });
    Vec<u32> start(n + 1, 0);
    for (const Vec<CallSite>& cs : calls)
        for (const CallSite& c : cs) ++start[c.callee + 1];
    for (usize g = 0; g < n; ++g) start[g + 1] += start[g];
    Vec<CallSite> sites(start[n]);
    Vec<u32> fill(start.begin(), start.end() - 1);
    for (const Vec<CallSite>& cs : calls)
        for (const CallSite& c : cs) sites[fill[c.callee]++] = c;
    Vec<Vec<KnownParam>> seen(n);
    Vec<Vec<CopyLoads>> copies(n);
    Vec<u32> called;
    u64 work = 0;
    for (usize g = 0; g < n; ++g)
        if (u32 count = start[g + 1] - start[g]) called.push_back(u32(g)), work += count + m.funcs[g]->next_id;
    parallel_for(called, work * work_ns, [&](u32 k) {
        const Function& g = *m.funcs[k];
        std::span<const CallSite> to(sites.data() + start[k], start[k + 1] - start[k]);
        Vec<KnownParam> ps(g.params.size());
        for (usize a = 0; a < ps.size(); ++a)
            for (const CallSite& c : to) {
                const Inst* o = a < c.call->ops.size() ? c.call->ops[a] : nullptr;
                if (o && o->op == Op::Arg && o->imm == i64(a) && c.caller == k) continue;
                if (!o || !o->is_const() || (o->ty != Ty::I32 && o->ty != Ty::I64) || o->ty != g.params[a]
                    || (ps[a].s == 1 && ps[a].v != o->imm)) {
                    ps[a].s = 2;
                    break;
                }
                ps[a] = {1, o->imm};
            }
        if (any_of(ps, [](const KnownParam& p) { return p.s == 1; })) seen[k] = std::move(ps);
        copies[k] = loads_of_copies(g, to);
    });
    propagate_constant_copies(m, start, sites, copies);
    Vec<Function*> targets;
    Vec<Vec<KnownParam>> known;
    for (usize k = 0; k < n; ++k)
        if (!seen[k].empty()) targets.push_back(m.funcs[k]), known.push_back(std::move(seen[k]));
    if (targets.empty()) return;
    for_each_function(m, targets, [&](Function& g, usize k) {
        const Vec<KnownParam>& ps = known[k];
        Vec<Inst*> made(ps.size(), nullptr);
        IRBuilder ib(g);
        for (usize a = 0; a < ps.size(); ++a)
            if (ps[a].s == 1) made[a] = ib.entry_const(g.params[a], ps[a].v);
        for (Inst* i : insts_of(g))
            map_operands(i, [&](Inst* o) {
                if (o->op == Op::Arg && o->imm >= 0 && usize(o->imm) < ps.size()
                    && ps[o->imm].s == 1 && o->ty == g.params[o->imm])
                    return made[o->imm];
                return o;
            });
    });
}

namespace {
struct ValueTree {
    Inst* v = nullptr;
    i64 lo = 0, hi = 0;
    Vec<Block*> nodes, leaves;
    Vec<u8> in_tree;
    i64 x = 0;
    Vec<u32> pure_at, eval_at;
    Vec<u8> pure_memo;
    Vec<i64> eval_memo;
    u32 pure_stamp = 0, eval_stamp = 0;
    void reset(const Function& f) {
        usize n = usize(f.next_id);
        if (pure_at.size() < n) pure_at.resize(n, 0), eval_at.resize(n, 0), pure_memo.resize(n), eval_memo.resize(n);
    }
    bool eval(const Inst* i, i64& r, int depth = 0) {
        if (i == v) return r = x, true;
        if (i->op == Op::Const) return r = i->imm, true;
        auto id = usize(i->id);
        if (id < eval_at.size() && eval_at[id] == eval_stamp) return r = eval_memo[id], true;
        if (!eval_raw(i, r, depth)) return false;
        if (id < eval_at.size()) eval_at[id] = eval_stamp, eval_memo[id] = r;
        return true;
    }
    bool eval_raw(const Inst* i, i64& r, int depth) {
        if (depth > 12 || (i->ty != Ty::I32 && i->ty != Ty::I64)) return false;
        i64 a = 0, b = 0, c = 0;
        switch (i->op) {
            case Op::Select:
                if (!eval(i->ops[0], c, depth + 1)) return false;
                return eval(i->ops[c ? 1 : 2], r, depth + 1);
            case Op::ZExt: case Op::SExt: case Op::Trunc: case Op::ZExt8: case Op::SExt8: case Op::ZExt16:
            case Op::SExt16:
                if (!eval(i->ops[0], a, depth + 1)) return false;
                r = wrap_to(i->ty, fold_int_unary(i->op, a));
                return true;
            case Op::Add: case Op::Sub: case Op::Mul: case Op::And: case Op::Or: case Op::Xor: case Op::Shl:
            case Op::Shr: case Op::Sar:
                break;
            default:
                if (!is_int_compare(i->op)) return false;
        }
        if (i->ops.size() != 2 || !eval(i->ops[0], a, depth + 1) || !eval(i->ops[1], b, depth + 1)) return false;
        if (!fold_int_binary(i->op, a, b, i->ops[0]->ty == Ty::I64, r)) return false;
        r = wrap_to(i->ty, r);
        return true;
    }
    bool pure(const Inst* i, int depth = 0) {
        if (i == v || i->op == Op::Const) return true;
        auto id = usize(i->id);
        if (id >= pure_at.size()) return false;
        if (pure_at[id] == pure_stamp) return pure_memo[id];
        bool r = pure_raw(i, depth);
        pure_at[id] = pure_stamp, pure_memo[id] = r;
        return r;
    }
    bool pure_raw(const Inst* i, int depth) {
        if (depth > 12 || (i->ty != Ty::I32 && i->ty != Ty::I64)) return false;
        switch (i->op) {
            case Op::Select: case Op::ZExt: case Op::SExt: case Op::Trunc: case Op::ZExt8: case Op::SExt8:
            case Op::ZExt16: case Op::SExt16: case Op::Add: case Op::Sub: case Op::Mul: case Op::And: case Op::Or:
            case Op::Xor: case Op::Shl: case Op::Shr: case Op::Sar:
                break;
            default:
                if (!is_int_compare(i->op)) return false;
        }
        return std::all_of(i->ops.begin(), i->ops.end(), [&](const Inst* o) { return pure(o, depth + 1); });
    }
};
bool small_domain(const Inst* v, i64& lo, i64& hi) {
    if (v->ty != Ty::I32 && v->ty != Ty::I64) return false;
    bool byte = (v->op == Op::Load && v->mem == Ty::I8) || v->op == Op::ZExt8 || v->op == Op::SExt8;
    if (byte) {
        bool s = v->op == Op::SExt8 || (v->op == Op::Load && v->mem_signed);
        lo = s ? -128 : 0, hi = s ? 127 : 255;
        return true;
    }
    if (v->op == Op::And && v->ops[1]->is_const() && v->ops[1]->imm >= 0 && v->ops[1]->imm < 1024) {
        lo = 0, hi = v->ops[1]->imm;
        return true;
    }
    return false;
}
}

bool form_value_tables(const Module& m, Function& f) {
    bool changed = false;
    usize nb = f.blocks.size();
    ValueTree t;
    Vec<Block*> work;
    auto size_marks = [&] {
        i32 ids = 0;
        for (const Block* b : f.blocks) ids = max(ids, b->id + 1);
        t.in_tree.assign(usize(ids), 0);
        t.nodes.clear(), t.leaves.clear();
    };
    size_marks();
    for (usize ri = 0; ri < nb; ++ri) {
        Block* root = f.blocks[ri];
        Inst* term = root->terminator();
        if (!term || term->op != Op::CondBr || !is_int_compare(term->ops[0]->op)) continue;
        Inst* v = nullptr;
        Inst* a = term->ops[0]->ops[0];
        for (int d = 0; d < 3 && !v && a->op != Op::Phi; ++d, a = a->ops.empty() || a->op == Op::Load ? a : a->ops[0])
            if (small_domain(a, t.lo, t.hi)) v = a;
        if (!v) continue;
        t.v = v;
        t.reset(f);
        ++t.pure_stamp;
        if (!t.pure(term->ops[0])) continue;
        for (const Block* b : t.nodes) t.in_tree[b->id] = 0;
        for (const Block* b : t.leaves) t.in_tree[b->id] = 0;
        t.nodes.clear(), t.leaves.clear(), work.clear();
        t.nodes.push_back(root);
        Block* join = nullptr;
        bool ok = true;
        for (Block* s : root->succs) work.push_back(s);
        Vec<Block*> tree_preds;
        while (ok && !work.empty()) {
            Block* b = take_back(work);
            if (b == root) {
                ok = false;
                break;
            }
            if (t.in_tree[b->id]) continue;
            if (!b->insts.empty() && b->insts[0]->op == Op::Phi) {
                if (join && join != b) ok = false;
                join = b;
                continue;
            }
            Inst* bt = b->terminator();
            if (!bt || t.nodes.size() + t.leaves.size() > 96) {
                ok = false;
                break;
            }
            for (usize k = 0; k + 1 < b->insts.size() && ok; ++k) ok = t.pure(b->insts[k]);
            if (!ok) break;
            if (bt->op == Op::CondBr && t.pure(bt->ops[0])) {
                t.in_tree[b->id] = 1;
                t.nodes.push_back(b);
                for (Block* s : b->succs) work.push_back(s);
            } else if (bt->op == Op::Br) {
                t.in_tree[b->id] = 2;
                t.leaves.push_back(b);
                work.push_back(b->succs[0]);
            } else {
                ok = false;
            }
        }
        for (usize k = 1; k < t.nodes.size() && ok; ++k)
            for (Block* p : t.nodes[k]->preds) ok &= p == root || t.in_tree[p->id] == 1;
        for (Block* l : t.leaves)
            for (Block* p : l->preds) ok &= p == root || t.in_tree[p->id] == 1;
        if (!ok || !join || join == root || t.nodes.size() < 4) continue;
        for (Block* p : join->preds) {
            bool from_tree = p == root || t.in_tree[p->id];
            if (!from_tree) continue;
            if (std::ranges::count(join->preds, p) != 1) ok = false;
            tree_preds.push_back(p);
        }
        for (Block* l : t.leaves) ok &= l->succs[0] == join;
        if (!ok || tree_preds.size() < 4) continue;
        for (Block* b : f.blocks) {
            if (t.in_tree[b->id] || !ok) continue;
            for (Inst* i : b->insts) {
                for (usize k = 0; k < i->ops.size(); ++k) {
                    const Inst* o = i->ops[k];
                    if (!o->block || o->block == root || !t.in_tree[o->block->id]) continue;
                    if (!(b == join && i->op == Op::Phi
                          && (join->preds[k] == root || t.in_tree[join->preds[k]->id])))
                        ok = false;
                }
            }
        }
        if (!ok) continue;
        struct PhiPlan {
            Inst* phi;
            Inst* same;
            Vec<i64> vals;
        };
        Vec<PhiPlan> plans;
        for (Inst* phi : join->phis()) {
            PhiPlan pl{phi, nullptr, {}};
            Inst* first = nullptr;
            bool same = true, all_pure = phi->ty == Ty::I32 || phi->ty == Ty::I64;
            for (usize k = 0; k < join->preds.size(); ++k) {
                Block* p = join->preds[k];
                if (p != root && !t.in_tree[p->id]) continue;
                Inst* o = phi->ops[k];
                if (!first) first = o;
                same &= o == first;
                all_pure = all_pure && t.pure(o);
            }
            if (same) pl.same = first;
            else if (!all_pure) ok = false;
            plans.push_back(std::move(pl));
        }
        if (!ok || std::ranges::all_of(plans, [](const PhiPlan& p) { return p.same != nullptr; })) continue;
        for (i64 x = t.lo; x <= t.hi && ok; ++x) {
            t.x = x;
            ++t.eval_stamp;
            Block* b = root;
            for (int steps = 0; steps < 200; ++steps) {
                if (b == join) break;
                Inst* bt = b->terminator();
                Block* next;
                if (bt->op == Op::CondBr) {
                    i64 c = 0;
                    if (!t.eval(bt->ops[0], c)) { ok = false; break; }
                    next = b->succs[c ? 0 : 1];
                } else {
                    next = b->succs[0];
                }
                if (next == join) {
                    usize k = pred_index(join, b);
                    for (PhiPlan& pl : plans) {
                        if (pl.same) continue;
                        i64 r = 0;
                        if (!t.eval(pl.phi->ops[k], r)) ok = false;
                        pl.vals.push_back(r);
                    }
                }
                b = next;
            }
            if (b != join) ok = false;
        }
        if (!ok) continue;
        IRBuilder ib = IRBuilder(f).before_terminator(root);
        Inst* idx = t.lo ? ib.make(Op::Add, v->ty, {v, ib.constant(v->ty, -t.lo)}) : v;
        if (v->ty == Ty::I32) idx = ib.make(Op::ZExt, Ty::I64, {idx});
        usize n = usize(t.hi - t.lo + 1);
        Vec<Inst*> loaded;
        for (PhiPlan& pl : plans) {
            if (pl.same) {
                loaded.push_back(pl.same);
                continue;
            }
            bool w64 = pl.phi->ty == Ty::I64;
            auto fits = [&](int bits, bool sgn) {
                return std::ranges::all_of(pl.vals, [&](i64 r) {
                    if (!w64) r = i32(r);
                    i64 u = w64 ? r : i64(u32(r));
                    return sgn ? r >= -(i64{1} << (bits - 1)) && r < (i64{1} << (bits - 1))
                               : u >= 0 && u < (i64{1} << bits);
                });
            };
            int bytes = 8;
            bool sgn = false;
            for (int b : {1, 2, 4})
                if (b < (w64 ? 8 : 4)) {
                    if (fits(8 * b, false)) { bytes = b, sgn = false; break; }
                    if (fits(8 * b, true)) { bytes = b, sgn = true; break; }
                }
            if (bytes == 8 && !w64) bytes = 4;
            Vec<u8> data(n * usize(bytes));
            for (usize e = 0; e < n; ++e)
                for (int j = 0; j < bytes; ++j)
                    data[e * usize(bytes) + usize(j)] =
                        u8(u64(pl.vals[e]) >> (8 * j));
            Inst* ga = ib.make(Op::GlobalAddr, Ty::I64);
            set_imm(ga, pool_constant(m, f, data.data(), u32(data.size())));
            Inst* off = bytes == 1 ? idx : ib.make(Op::Shl, Ty::I64, {idx, ib.constant(Ty::I64, std::countr_zero(u32(bytes)))});
            Ty mem = bytes == 1 ? Ty::I8 : bytes == 2 ? Ty::I16 : bytes == 4 ? Ty::I32 : Ty::I64;
            loaded.push_back(ib.load(pl.phi->ty, mem, ib.make(Op::Add, Ty::I64, {ga, off}), sgn));
        }
        usize rk = pred_index(join, root);
        if (rk == SIZE_MAX) {
            join->preds.push_back(root);
            for (usize p = 0; p < plans.size(); ++p) add_operand(plans[p].phi, loaded[p]);
        } else {
            for (usize p = 0; p < plans.size(); ++p) set_operand(plans[p].phi, rk, loaded[p]);
        }
        for (Block* s : root->succs)
            if (s != join) remove_pred(s, root);
        set_form(term, Op::Br, {});
        root->succs = BlockList{join};
        changed = true;
        remove_unreachable(f);
        size_marks();
        nb = f.blocks.size();
        ri = usize(-1);
    }
    return changed;
}

bool reload_constant_loads(const Module& m, Function& f) {
    auto unwritten = [&](const Inst* a) {
        for (int d = 0; d < 4 && a->op == Op::Add; ++d)
            a = a->ops[0]->op == Op::GlobalAddr || a->ops[0]->op == Op::Add ? a->ops[0] : a->ops[1];
        if (a->op != Op::GlobalAddr || a->imm < 0 || usize(a->imm) >= m.globals.size()) return false;
        auto g = usize(a->imm);
        return !m.globals[g].tls && (m.globals[g].readonly || (g < m.written_globals.size() && !m.written_globals[g]));
    };
    auto branch = [](const Block* b) {
        const Inst* t = b->terminator();
        return t && t->op == Op::CondBr && b->succs[0] != b->succs[1];
    };
    auto candidate = [&](const Inst* i) { return i->op == Op::Load && unwritten(i->ops[0]); };
    if (none_of(f.blocks, [&](const Block* b) { return branch(b) && any_of(b->insts, candidate); })) return false;
    compute_rpo(f);
    compute_dominators(f);
    bool changed = false;
    Vec<Inst*> uses;
    UseLists ul;
    ul.build(f);
    auto arm = [](Block* b, Block* s) {
        if (s->preds.size() != 1 || s == b) return false;
        if (s->cold) return true;
        Block* o = b->succs[0] == s ? b->succs[1] : b->succs[0];
        if (dominates(o, b)) return true;
        for (Block* q : o->succs)
            if (dominates(q, b)) return true;
        return false;
    };
    for (Block* b : f.blocks) {
        if (!branch(b)) continue;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* ld = b->insts[k];
            if (ld->op != Op::Load || !unwritten(ld->ops[0])) continue;
            u32 here = 0, behind = 0, all = 0;
            if (usize(ld->id) + 1 >= ul.start.size()) ul.build(f);
            for (Inst* i : ul.of(ld)) {
                Block* u = i->block;
                ++all;
                here += u == b && i->op != Op::Phi ? 1 + (i != b->terminator()->ops[0] || !is_int_compare(i->op)) : 0;
                for (Block* s : b->succs)
                    behind += arm(b, s) && i->op != Op::Phi && dominates(s, u);
            }
            if (behind == 0 || here > 1 || here + behind != all) continue;
            for (Block* s : b->succs) {
                if (!arm(b, s)) continue;
                uses.clear();
                for (Inst* i : ul.of(ld))
                    if (i->op != Op::Phi && i->block != b && dominates(s, i->block)) uses.push_back(i);
                if (uses.empty()) continue;
                Inst* c = IRBuilder(f).after_phis(s).load(ld->ty, ld->mem, ld->ops[0], ld->mem_signed);
                c->tbaa = ld->tbaa;
                c->boolean = ld->boolean;
                for (Inst* u : uses) replace_operand(u, ld, c);
                changed = true;
            }
        }
    }
    return changed;
}

bool constant_local_tables(const Module& m, Function& f) {
    constexpr i64 var = INT64_MIN, max_size = 4096;
    Vec<Inst*> allocas;
    for (Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca && i->imm > 0 && i->imm <= max_size) allocas.push_back(i);
    if (allocas.empty()) return false;
    usize n = usize(f.next_id);
    Vec<Inst*> root(n, nullptr);
    Vec<i64> off(n, 0);
    auto rt = [&](const Inst* x) { return usize(x->id) < n ? root[x->id] : nullptr; };
    for (Inst* i : allocas) root[i->id] = i;
    Vec<u8> bad(n, 0);
    bool any_var = false;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Add || i->ty != Ty::I64) continue;
        Inst *a = rt(i->ops[0]), *b = rt(i->ops[1]);
        if (a && b) bad[a->id] = bad[b->id] = 1;
        if (!a && !b) continue;
        Inst* base = a ? i->ops[0] : i->ops[1];
        const Inst* k = a ? i->ops[1] : i->ops[0];
        root[i->id] = root[base->id];
        i64 o = var;
        if (off[base->id] != var && k->op == Op::Const && __builtin_add_overflow(off[base->id], k->imm, &o)) o = var;
        off[i->id] = o;
        any_var |= o == var;
    }
    if (!any_var) return false;
    Vec<u8> var_load(n, 0);
    struct Fill {
        Inst* st;
        i64 at;
    };
    Vec<Fill> fills;
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k) {
            Inst* a = rt(i->ops[k]);
            if (!a) continue;
            if (i->op == Op::Add && i->ty == Ty::I64) {
                if (!rt(i)) bad[a->id] = 1;
                continue;
            }
            i64 o = off[i->ops[k]->id];
            if (i->op == Op::Load && !is_vec_ty(i->ty)) {
                if (o == var) var_load[a->id] = 1;
                else if (!within(o, ty_size(i->mem), 0, a->imm)) bad[a->id] = 1;
            } else if (i->op == Op::Store && k == 0 && !rt(i->ops[1]) && !is_vec_ty(i->mem)
                       && (i->lifetime || (within(o, ty_size(i->mem), 0, a->imm)
                                           && (i->ops[1]->op == Op::Const || i->ops[1]->op == Op::FConst)))) {
                fills.push_back({i, o});
            } else bad[a->id] = 1;
        }
    bool changed = false;
    Vec<u8> image, set;
    for (Inst* a : allocas) {
        if (bad[a->id] || !var_load[a->id]) continue;
        image.assign(usize(a->imm), 0);
        set.assign(usize(a->imm), 0);
        bool ok = true, any = false;
        for (const Fill& fl : fills) {
            if (rt(fl.st->ops[0]) != a || fl.st->lifetime) continue;
            const Inst* v = fl.st->ops[1];
            u64 bits = v->op == Op::FConst && fl.st->mem == Ty::F32 ? std::bit_cast<u32>(f32_value(v->fimm))
                                                                    : u64(v->imm);
            for (u32 j = 0; j < ty_size(fl.st->mem); ++j) {
                auto at = usize(fl.at) + j;
                auto byte = u8(bits >> (8 * j));
                if (set[at] && image[at] != byte) ok = false;
                image[at] = byte, set[at] = 1;
            }
            any = true;
        }
        if (!ok || !any) continue;
        Inst* ga = f.new_inst(Op::GlobalAddr, Ty::I64);
        ga->imm = pool_constant(m, f, image.data(), u32(image.size()));
        Block* b = a->block;
        b->insert_at(b->index_of(a) + 1, ga);
        for (const Fill& fl : fills)
            if (rt(fl.st->ops[0]) == a) kill(fl.st);
        for (Inst* i : insts_of(f)) replace_operand(i, a, ga);
        changed = true;
    }
    if (changed)
        drop_dead(f);
    return changed;
}

}
