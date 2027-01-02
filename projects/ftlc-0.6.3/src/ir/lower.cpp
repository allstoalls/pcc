// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if FTLC_CUDA

#include "cuda/front/cuda.h"
#endif
#include "ir/lower.h"

#include "front/unsupported.h"
#include "ir/alias.h"
#include "ir/passes.h"
#if FTLC_CUDA
#include "ir/util.h"
#endif
#include "ir/x86_vops.h"

#include <atomic>
#include <deque>
#include <mutex>

#include "support/parallel.h"

namespace Ftl::IR {
namespace {

bool has_mutable(const Type* t) {
    while (t->kind == TypeKind::Array) t = t->base;
    if (!t->is_struct() || !t->sd) return false;
    for (const BaseSpec& b : t->sd->bases)
        if (has_mutable(b.ty)) return true;
    for (const Field& f : t->sd->fields)
        if (f.is_mutable || (f.ty != t && has_mutable(f.ty))) return true;
    return false;
}

constexpr Ty value_tys[] = {Ty::None, Ty::I32, Ty::I32, Ty::I32, Ty::I32, Ty::I32, Ty::I32, Ty::I32, Ty::I64, Ty::I64,
                            Ty::F64,  Ty::F64, Ty::I64, Ty::I64, Ty::None, Ty::I64, Ty::I64, Ty::I64, Ty::None, Ty::None};
constexpr Ty mem_tys[] = {Ty::I64, Ty::I8,  Ty::I8,  Ty::I8,  Ty::I16, Ty::I16, Ty::I32, Ty::I32, Ty::I64, Ty::I64,
                          Ty::F32, Ty::F64, ptr_mem_ty, Ty::I64, Ty::I64, Ty::I64, ptr_mem_ty, Ty::I64, Ty::I64, Ty::I64};
static_assert(std::size(value_tys) == usize(TypeKind::Dep) + 1);
static_assert(std::size(mem_tys) == std::size(value_tys));
Ty value_ty(const Type* t) { return value_tys[usize(t->kind)]; }

Ty abi_ty(const Type* t) { return t->kind == TypeKind::Float ? Ty::F32 : value_ty(t); }

Ty mem_ty(const Type* t) { return mem_tys[usize(t->kind)]; }
static const Type* ref_word() { return target_ptr_size == 8 ? Types::long_type : Types::char_ptr_type; }

[[gnu::noinline]] static void mark_musttail(Function& f, Inst* c, SrcLoc at) {
    c->musttail = true;
    musttail_of(f, true)->push_back({u64(at.line) << 24 | min<u32>(at.col, 0xffffff), c, {}});
}

static Inst* mark_narrow(Inst* v, const Type* t) {
    if (t->is_integer() && t->size < 4) v->mem = mem_ty(t), v->mem_signed = !t->is_unsigned();
    return v;
}

struct UnionScalar {
    Ty mem = Ty::None;
    bool sign = false, mixed = false;
    void add(const Type* t, bool bit_field, u32 len) {
        bool scalar = t->is_scalar() && !t->bitw && !bit_field && t->size == len;
        Ty m = scalar ? mem_ty(t) : Ty::None;
        if (!scalar || (mem != Ty::None && (mem != m || sign != !t->is_unsigned()))) mixed = true;
        mem = m, sign = scalar && !t->is_unsigned();
    }
};
bool flatten_bytes(
    u32 off, u32 len, SmallVec<Function::RetPiece, 2>& out, const UnionScalar& one, u32 limit
) {
    if (!one.mixed && one.mem != Ty::None) {
        if (out.size() >= limit / 2 || off >= limit || off % len) return false;
        out.push_back({static_cast<u8>(off), one.mem, one.sign});
        return true;
    }
    while (len) {
        u32 c = off % 8 == 0 && len >= 8 ? 8 : 4;
        if (out.size() >= limit / 2 || off >= limit || off % c || len < c) return false;
        out.push_back({static_cast<u8>(off), c == 8 ? Ty::I64 : Ty::I32, false});
        off += c, len -= c;
    }
    return true;
}

static StringView vector_lanes(const StructDef* sd) {
    StringView n = sd && !sd->fields.empty() ? interner().name(sd->fields[0].name) : StringView{};
    return n.starts_with("__ftl_v") ? n : StringView{};
}

static u32 vector_object_align(const Type* t, u64 isa = target_isa_bits, int depth = 0) {
    if (!t->is_struct() || !t->sd || t->size % 16 || depth > 4) return 0;
    const StructDef* sd = t->sd;
    if (StringView n = vector_lanes(sd); !n.empty()) {
        if (n == "__ftl_vz" && t->size % 64 == 0) return 64;
        if (n == "__ftl_vlanes" || n == "__ftl_vg") {
            u32 w = isa & Avx512 ? 64 : isa & (sd->fields[0].ty->base->is_float() ? Avx : Avx2) ? 32 : 16;
            return std::min(t->size, w);
        }
        return n == "__ftl_vy" && t->size % 32 == 0 ? 32 : 16;
    }
    if (!sd->vbases.empty() || sd->lib_base) return 0;
    if (!sd->is_union && sd->fields.size() > 1 && sd->bases.empty()) {
        u32 least = ~0u;
        for (const Field& fd : sd->fields) {
            const Type* p = fd.ty;
            while (p && p->kind == TypeKind::Array) p = p->base;
            u32 a = p && !fd.bit_width ? vector_object_align(p, isa, depth + 1) : 0;
            if (!a || fd.offset % a) return 0;
            least = std::min(least, a);
        }
        return least;
    }
    u32 best = 0;
    auto part = [&](const Type* p, bool at_zero) {
        if (!at_zero) return false;
        if (p->size != t->size) return true;
        while (p->kind == TypeKind::Array) p = p->base;
        best = max(best, vector_object_align(p, isa, depth + 1));
        return true;
    };
    for (const Field& fd : sd->fields)
        if (fd.ty && fd.ty->size && !part(fd.ty, fd.offset == 0 && !fd.bit_width)) return 0;
    for (const BaseSpec& bs : sd->bases)
        if (bs.ty && bs.ty->size && !(bs.ty->sd && bs.ty->sd->fields.empty() && bs.ty->sd->bases.empty())
            && !part(bs.ty, bs.offset == 0 && !bs.is_virtual))
            return 0;
    return best;
}

bool flatten_ret(Type* t, u32 off, SmallVec<Function::RetPiece, 2>& out, u32 limit) {
    if (t->is_struct()) {
        const StructDef* sd = t->sd;
        if (!sd || sd->polymorphic || !sd->vbases.empty()) return false;
        if ((sd->dtor && !sd->dtor->defaulted) || sd->sm.del(SmCopyCtor)) return false;
        if (sd->is_union) {
            UnionScalar one;
            for (const Field& fl : sd->fields) {
                if (fl.is_volatile) return false;
                one.add(fl.ty, fl.bit_width, t->size);
            }
            return flatten_bytes(off, t->size, out, one, limit);
        }
        for (const BaseSpec& b : sd->bases)
            if (b.is_virtual || !flatten_ret(b.ty, off + b.offset, out, limit)) return false;
        struct Range {
            u32 lo, hi;
            UnionScalar one;
            bool bits_apart;
        };
        SmallVec<Range, 4> unions;
        for (const Field& fl : sd->fields) {
            if (fl.is_volatile) return false;
            if (fl.in_union || fl.variant || fl.bit_width) {
                u32 lo = fl.offset, hi = fl.offset + fl.ty->size;
                usize at = 0;
                while (at < unions.size() && unions[at].hi <= lo) ++at;
                if (at == unions.size() || unions[at].lo >= hi) {
                    unions.push_back({lo, hi, {}, false});
                    std::rotate(unions.begin() + at, unions.end() - 1, unions.end());
                }
                Range& r = unions[at];
                while (at + 1 < unions.size() && unions[at + 1].lo < hi) {
                    r.hi = unions[at + 1].hi, r.one.mixed = true;
                    r.bits_apart |= unions[at + 1].bits_apart;
                    unions.erase(unions.begin() + at + 1);
                }
                if (fl.bit_width && (r.lo != lo || r.hi != hi)) r.bits_apart = true;
                r.hi = max(r.hi, hi);
                r.one.add(fl.ty, fl.bit_width, r.lo == lo ? hi - lo : 0);
                if (r.hi != hi || r.lo != lo) r.one.mixed = true;
                r.lo = std::min(r.lo, lo);
                continue;
            }
            if (!flatten_ret(fl.ty, off + fl.offset, out, limit)) return false;
        }
        for (const Range& r : unions)
            if (r.bits_apart || !flatten_bytes(off + r.lo, r.hi - r.lo, out, r.one, limit)) return false;
        return true;
    }
    if (t->kind == TypeKind::Array) {
        if (t->count < 0 || t->count > 16) return false;
        for (i64 k = 0; k < t->count; ++k)
            if (!flatten_ret(t->base, off + u32(k) * t->base->size, out, limit)) return false;
        return true;
    }
    if ((!t->is_scalar() && t->kind != TypeKind::Ref) || t->bitw) return false;
    if (out.size() >= limit / 2 || off >= limit) return false;
    out.push_back({static_cast<u8>(off), mem_ty(t), !t->is_unsigned()});
    return true;
}

enum class SysvClass : u8 { None, Integer, Sse, SseUp, X87, Memory };
void sysv_merge(SysvClass& a, SysvClass b) {
    using enum SysvClass;
    if (a == b || b == None) return;
    if (a == None) a = b;
    else if (a == Memory || b == Memory) a = Memory;
    else if (a == Integer || b == Integer) a = Integer;
    else if (a == X87 || b == X87) a = Memory;
    else a = Sse;
}
void sysv_classify(const Type* t, u32 off, SysvClass* cls) {
    using enum SysvClass;
    u32 first = off / 8, last = t->size ? (off + t->size - 1) / 8 : first;
    if (!t->size || last > 1) return;
    if (t->kind == TypeKind::Array) {
        for (i64 k = 0; k < t->count; ++k) sysv_classify(t->base, off + u32(k) * t->base->size, cls);
        return;
    }
    if (!t->is_struct()) {
        Ty m = mem_ty(t);
        for (u32 w = first; w <= last; ++w) sysv_merge(cls[w], m == Ty::F32 || m == Ty::F64 ? Sse : Integer);
        return;
    }
    const StructDef* sd = t->sd;
    bool vec = !vector_lanes(sd).empty();
    bool ld = sd && interner().name(sd->name) == "__ftl_ld";
    if (vec || ld || (sd && interner().name(sd->name) == "__ftl_f128")) {
        for (u32 w = first; w <= last; ++w) sysv_merge(cls[w], ld ? X87 : w == first ? Sse : SseUp);
        return;
    }
    if (!sd) return sysv_merge(cls[first], Memory);
    for (const BaseSpec& b : sd->bases)
        if (!b.ty) continue;
        else if (b.is_virtual) sysv_merge(cls[first], Memory);
        else sysv_classify(b.ty, off + b.offset, cls);
    for (const Field& fd : sd->fields)
        if (!fd.ty || !fd.ty->size) continue;
        else if (!fd.bit_width && fd.offset % max<u32>(fd.ty->align, 1)) sysv_merge(cls[first], Memory);
        else sysv_classify(fd.ty, off + fd.offset, cls);
}
bool sysv_ret_pieces(Type* t, SmallVec<Function::RetPiece, 2>& out) {
    using enum SysvClass;
    if (!t->is_struct() || !t->size || t->size > 16 || !trivially_copyable(t)) return false;
    SysvClass cls[2] = {None, None};
    sysv_classify(t, 0, cls);
    if (cls[0] == SseUp) cls[0] = Sse;
    if (cls[1] == SseUp && cls[0] == Sse) {
        out.push_back({0, Ty::V128, false});
        return true;
    }
    for (u32 w = 0; w * 8 < t->size; ++w) {
        u32 at = w * 8, len = std::min<u32>(8, t->size - at);
        if (cls[w] == Sse || cls[w] == SseUp) {
            if (len != 8 && len != 4) return false;
            out.push_back({static_cast<u8>(at), len == 8 ? Ty::F64 : Ty::F32, false});
        } else if (cls[w] == Integer) {
            for (u32 c = 8; len; c /= 2)
                for (; len >= c; at += c, len -= c)
                    out.push_back({static_cast<u8>(at), c == 8 ? Ty::I64 : c == 4 ? Ty::I32 : c == 2 ? Ty::I16 : Ty::I8, false});
        } else {
            return false;
        }
    }
    return true;
}

bool reg_ret_pieces(Type* t, SmallVec<Function::RetPiece, 2>& out, u32 limit) {
    if (!t->is_struct() || t->size > limit || !trivially_copyable(t)) return false;
    if (target_has_vec128_int && t->size == 16 && vector_object_align(t) == 16) {
        out.push_back({0, Ty::V128, false});
        return true;
    }
    if (!flatten_ret(t, 0, out, limit)) return false;
    std::ranges::sort(out, {}, &Function::RetPiece::offset);
    for (usize k = 0; k < out.size(); ++k) {
        u32 at = out[k].offset, n = ty_size(out[k].mem);
        if (at + n > t->size || at % 8 + n > 8 || (k + 1 < out.size() && at + n > out[k + 1].offset)) return false;
    }
    return true;
}

struct LoweredRefs {
    Vec<u32> nodes;
    Vec<i32> strings;
    Vec<const Var*> undefined;
};

struct LowerShared {
    Program& prog;
    LowerOptions opts;
    Module mod{};
    Mutex mu{};
    UnorderedMap<const Type*, i32> dbg_types{};
    struct Node {
        Function* irf;
        u32 index;
    };
    struct NodeInfo {
        Func* f;
        Function* irf;
        LoweredRefs* refs;
    };
    Vec<NodeInfo> node{};
    Vec<Func*> created{};
    std::deque<LoweredRefs> ref_store{};
    UnorderedMap<Function*, Vec<Pair<Inst*, String>>> ub_sites{};
    Atomic<TaskQueue*> helpers{nullptr};
    static const Node& node_of(const Func* f) { return *static_cast<const Node*>(f->lower_node); }
    LoweredRefs* new_refs(Func* f) {
        LoweredRefs* r = &ref_store.emplace_back();
        node[node_of(f).index].refs = r;
        return r;
    }
    UnorderedMap<const Var*, i64> section_at{};
};

static Vec<Pair<Var*, u32>> section_bounds(Program& prog) {
    UnorderedMap<StringView, u32> named;
    for (auto [v, s] : prog.section_vars)
        if (!v->undefined && !v->weak_undef) named.try_emplace(interner().name(s), s);
    Vec<Pair<Var*, u32>> bounds;
    for (Var* v : prog.globals) {
        StringView n = interner().name(v->name);
        bool stop = n.starts_with("__stop_");
        if (v->has_init || !(stop || n.starts_with("__start_"))) continue;
        if (auto it = named.find(n.substr(stop ? 7 : 8)); it != named.end()) {
            v->undefined = v->weak_undef = false;
            bounds.push_back({v, it->second << 1 | stop});
        }
    }
    return bounds;
}
static void place_sections(LowerShared& sh, const Vec<Pair<Var*, u32>>& bounds) {
    Vec<Global>& gs = sh.mod.globals;
    UnorderedMap<u32, i32> object;
    Vec<Pair<i32, i64>> moved(gs.size(), {-1, 0});
    UnorderedSet<const Var*> seen;
    for (auto [v, s] : sh.prog.section_vars) {
        if (v->undefined || v->weak_undef || !seen.insert(v).second) continue;
        auto [it, first] = object.try_emplace(s, v->id);
        Global &g = gs[v->id], &obj = gs[it->second];
        bool agg = v->ty->kind == TypeKind::Array
                || (v->ty->is_struct() && !interner().name(v->ty->sd->name).starts_with("__ftl_"));
        u32 by_size = !agg ? 1
                    : target_aggregates_word_aligned ? 8
                                                     : g.size >= 32 ? 32 : g.size >= 16 ? 16 : g.size >= 8 ? 8 : 1;
        u32 al = max<u32>(v->ty->align, v->align ? v->align : by_size);
        if (first) {
            obj.name = "__start_" + String(interner().name(s));
            obj.align = al;
            continue;
        }
        u32 at = (obj.size + al - 1) / al * al;
        obj.data.resize(at, 0);
        obj.data.insert(obj.data.end(), g.data.begin(), g.data.end());
        obj.size = at + g.size;
        obj.data.resize(obj.size, 0);
        obj.align = max(obj.align, al);
        obj.zero &= g.zero, obj.readonly &= g.readonly;
        for (const Global::Reloc& r : g.relocs) obj.relocs.push_back({r.offset + at, r.string_index, r.global_index, r.addend});
        g.relocs.clear();
        moved[v->id] = {it->second, at};
        sh.section_at[v] = at;
        v->id = it->second;
    }
    for (auto [v, key] : bounds) {
        i32 obj = object.at(key >> 1);
        moved[v->id] = {obj, key & 1 ? gs[obj].size : 0};
        sh.section_at[v] = moved[v->id].second;
        v->id = obj;
    }
    for (Global& g : gs)
        for (Global::Reloc& r : g.relocs)
            if (r.global_index >= 0 && moved[r.global_index].first >= 0)
                r.addend += moved[r.global_index].second,
                    r.global_index = moved[r.global_index].first;
}

class Lowerer {
   public:
    Lowerer(LowerShared& sh, LoweredRefs& refs) : sh_(sh), prog_(sh.prog), opts_(sh.opts), refs_(refs) {}

    static Module run(Program& prog, const LowerOptions& opts) {
        LowerShared sh{prog, opts};
        Module& mod = sh.mod;
        mod.strings = std::move(*prog.strings);
        mod.string_used.assign(mod.strings.size(), false);
        mod.global_uses_ready = true;
        for (usize k = 0; k < prog.globals.size(); ++k) prog.globals[k]->id = i32(k);
        for (Var* v : prog.global_aliases) {
            Var* t = v->alias;
            while (t->alias) t = t->alias;
            v->id = t->id;
        }
        auto weak_undef = [](const Func* f) {
            while (f->link) f = f->link;
            return !f->body;
        };
        for (auto& [f, g] : prog.weak_addrs)
            if (weak_undef(f)) std::fill(g->data().begin(), g->data().end(), 0);
        for (auto& [g, off, f] : prog.weak_inits)
            if (weak_undef(f)) std::fill_n(g->data().begin() + off, target_ptr_size, 0);
        Vec<Pair<Var*, u32>> bounds = prog.section_vars.empty() ? Vec<Pair<Var*, u32>>{} : section_bounds(prog);
        mod.globals.reserve(prog.globals.size());
        for (Var* g : prog.globals) {
            Global& gl = mod.globals.emplace_back();
            gl.name = String(interner().name(g->name));
            if (g->own_name && gl.name == "environ") gl.name += '.';
            if (!g->cdata().empty()) gl.data = std::move(g->data());
            gl.size = u32(max<usize>(g->ty->size, gl.data.size()));
            u32 by_size = gl.size >= 64 ? 64 : gl.size >= 16 ? 16 : 1;
            gl.align = max<u32>(max<u32>(g->ty->align, g->align), by_size);
            gl.zero = g->crelocs().empty()
                && (!g->has_init || std::all_of(gl.data.begin(), gl.data.end(), [](u8 b) { return b == 0; }));
            gl.tls = g->tls;
#if FTLC_CUDA
            const bool device_const = Cuda::on() && cuda_global(prog, g, gl);
#endif
            gl.lazy_guard = g->lazy_guard;
#if FTLC_CUDA
            gl.readonly = (g->ro_image || device_const) && !g->tls && !g->lazy_guard && !has_mutable(g->ty);
#else
            gl.readonly = g->ro_image && !g->tls && !g->lazy_guard && !has_mutable(g->ty);
#endif
            mod.lazy_guards |= g->lazy_guard;
            for (auto& r : g->crelocs()) {
                if (r.target && r.target->weak_undef) [[unlikely]] {
                    u64 v = u64(r.addend);
                    std::memcpy(gl.data.data() + r.offset, &v, target_ptr_size);
                    continue;
                }
                gl.relocs.push_back(
                    {r.offset, r.target ? -1 : r.string_index, r.target ? r.target->id : -1, r.addend}
                );
                if (!r.target) mod.string_used[r.string_index] = true;
            }
        }
        if (!prog.section_vars.empty()) place_sections(sh, bounds);
        LoweredRefs top;
        u64 bodies = 0;
        for (Func* f : prog.funcs) bodies += f->body ? (16 + 8 * f->locals.size()) * work_ns : 0;
        state_program(bodies);
        {
            Lowerer l(sh, top);
            if (prog.main) l.func_of(prog.main);
            for (Func* r : prog.roots) l.func_of(r);
        }
        for (usize done = 0; done < sh.created.size();) {
            Vec<Func*> wave(sh.created.begin() + done, sh.created.end());
            Vec<LoweredRefs*> out;
            Vec<Function*> irf;
            for (Func* f : wave) out.push_back(sh.new_refs(f)), irf.push_back(LowerShared::node_of(f).irf);
            u64 work = 0;
            Vec<u32> order =
                largest_first(wave.size(), [&](usize k) { return (16 + 8 * wave[k]->locals.size()) * work_ns; }, work);
            u64 min_work = small_unit_rule(work) ? 0 : min_parallel_work();
            usize helpers = work >= min_work ? usize(jobs()) : 0;
            u64 threads_work = max<u64>(work, helpers * (min_work / 2 + work_ns));
            Atomic<bool> dynamic{false};
            parallel_for_with_tasks(order, threads_work, helpers, [&](u32 k, TaskQueue& h) {
                if (h.threaded()) sh.helpers.store(&h, std::memory_order_relaxed), dynamic.store(true);
                Lowerer l(sh, *out[k]);
                l.lower_func(wave[k], irf[k]);
            });
            sh.helpers.store(nullptr, std::memory_order_relaxed);
            done = dynamic ? sh.created.size() : done + wave.size();
        }
        Vec<u8> seen(sh.node.size(), 0);
        Vec<u32> work;
        Vec<Pair<Func*, Func*>> undefined;
        Vec<Pair<const Var*, Func*>> undefined_vars;
        Func* user = prog.main;
        auto reach = [&](const LoweredRefs& r) {
            for (const Var* v : r.undefined) undefined_vars.push_back({v, user});
            for (u32 nd : r.nodes) {
                if (seen[nd]) continue;
                seen[nd] = 1;
                if (!sh.node[nd].f->body) {
                    undefined.push_back({sh.node[nd].f, user});
                    continue;
                }
                mod.funcs.push_back(sh.node[nd].irf);
                work.push_back(nd);
            }
            for (i32 k : r.strings) mod.string_used[k] = true;
        };
        reach(top);
        while (!work.empty()) {
            u32 nd = take_back(work);
            user = sh.node[nd].f;
            reach(*sh.node[nd].refs);
        }
#if !defined(FTL_OS_LINUX)
        lower_host_names(prog, mod,
                         [](const Func* f) { return f->lower_node ? LowerShared::node_of(f).irf : nullptr; });
#endif
        for (auto [address, f] : prog.callbacks)
            if (address->lower_node && f->lower_node)
                mod.callbacks.push_back({LowerShared::node_of(address).irf, LowerShared::node_of(f).irf});
        auto elsewhere = [&](const Function* f) {
            return mod.host_imports.contains(f) || any_of(mod.callbacks, [&](const auto& c) { return c.first == f; });
        };
        if (prog.large_strings) [[unlikely]]
            for (usize k = 0; k < mod.strings.size(); ++k)
                if (mod.strings[k].capacity() >= Program::large_string && !mod.string_used[k])
                    String().swap(mod.strings[k]);
#if FTLC_CUDA
        if (Cuda::device()) add_device_links(prog, mod);
#endif
        if (!undefined_vars.empty() && opts.link) report_undefined_vars(undefined_vars);
        UnorderedSet<const Func*> uncallable;
        if (!undefined.empty()) uncallable = never_taken(sh, mod, seen, undefined);
        for (auto [g, u] : undefined) {
            Function* irf = LowerShared::node_of(g).irf;
            if (uncallable.contains(g) && !elsewhere(irf)) {
                trap_body(irf);
                mod.funcs.push_back(irf);
                continue;
            }
            irf->undefined = true;
            if (g->runtime && target_host_function(irf->name)) continue;
            if (elsewhere(irf)) continue;
            opts.undefined->push_back({g, u, irf});
        }
        if (opts.debug) {
            Lowerer l(sh, top);
            for (Function* f : mod.funcs)
                for (DebugVar& v : f->debug_vars) v.type = l.debug_type(static_cast<const Type*>(v.src_type));
            for (usize k = 0; k < prog.globals.size(); ++k) {
                const Var* g = prog.globals[k];
                StringView n = interner().name(g->name);
                if (g->tls || n.empty() || n.starts_with("__") || n.find_first_of(".<> ") != StringView::npos
                    || g->id != i32(k))
                    continue;
                if (i32 t = l.debug_type(g->ty); t >= 0) mod.debug_globals.push_back({static_cast<i32>(k), t});
            }
        }
        if (!sh.ub_sites.empty())
            for (Function* f : mod.funcs)
                if (auto it = sh.ub_sites.find(f); it != sh.ub_sites.end()) {
                    UnorderedMap<String, i64> same;
                    for (auto& [at, text] : it->second) {
                        auto [s, fresh] = same.try_emplace(text, i64(mod.strings.size()));
                        at->imm = s->second;
                        if (!fresh) continue;
                        mod.strings.push_back(std::move(text));
                        mod.string_used.push_back(true);
                    }
                }
        mod.main = prog.main ? LowerShared::node_of(prog.main).irf : nullptr;
        if (prog.exc_active) mod.exc_flag = prog.exc_active->id;
        mod.fn_ids = prog.fn_ids;
#if FTLC_CUDA
        if (!prog.fn_by_number.empty()) find_used_numbers(prog, mod);
#endif
        mod.coroutines = prog.has_coroutines;
        mod.gnu_vectors = prog.gnu_vectors;
        if (opts.reached)
            for (const LowerShared::NodeInfo& n : sh.node) opts.reached->insert(n.f);
        return std::move(mod);
    }

    static const Expr* use_in(const Stmt* s, const Func* g) {
        if (!s) return nullptr;
        for (const Expr* e : {s->expr, s->step_expr()})
            if (const Expr* u = use_in(e, g)) return u;
        for (const Stmt* c : {s->init, s->body, s->else_stmt()})
            if (const Expr* u = use_in(c, g)) return u;
        for (const Stmt* c : s->clist())
            if (const Expr* u = use_in(c, g)) return u;
        return nullptr;
    }
    static const Expr* use_in(const Expr* e, const Func* g) {
        if (!e) return nullptr;
        if ((e->kind == ExprKind::Call || e->kind == ExprKind::FuncRef) && e->fn == g) return e;
        for (const Expr* c : {e->a, e->b, e->third()})
            if (const Expr* u = use_in(c, g)) return u;
        for (const Expr* c : e->cargs())
            if (const Expr* u = use_in(c, g)) return u;
        return use_in(e->body_stmt(), g);
    }
    static SrcLoc name_loc(SrcLoc l, const Func* f) {
        StringView ln;
        if (!l.line || !l.col || !diag_source_line(l.line, &ln) || l.col > ln.size()) return l;
        StringView n = interner().name(f->method ? f->method : f->name);
        if (usize c = n.rfind("::"); c != StringView::npos) n = n.substr(c + 2);
        usize at = l.col - 1;
        if (ln.substr(at).starts_with(".")) return ln.substr(at + 1).starts_with(n) ? SrcLoc{l.line, l.col + 1} : l;
        if (ln.substr(at).starts_with("->")) return ln.substr(at + 2).starts_with(n) ? SrcLoc{l.line, l.col + 2} : l;
        usize k = ln.substr(0, at + 1).rfind(n);
        if (k == StringView::npos
            || ln.substr(k + n.size(), at - k - n.size()).find_first_of(";{}") != StringView::npos)
            return l;
        return SrcLoc{l.line, u32(k + 1)};
    }
    static bool calls_by_id(const Func* f) { return f->dispatcher || f->fp_thunk || f->fp_wide; }

    static UnorderedSet<const Func*> never_taken(LowerShared& sh, const Module& mod, const Vec<u8>& seen,
                                                 const Vec<Pair<Func*, Func*>>& undefined) {
        UnorderedSet<const Func*> out;
        UnorderedMap<i64, const Func*> ids;
        const Program& prog = sh.prog;
        for (auto [g, u] : undefined)
            if (!g->runtime && !g->hidden && !(g->attrs & FnAttr::Weak) && u && calls_by_id(u))
                out.insert(g);
        if (out.empty()) return out;
        UnorderedSet<const Func*> reached;
        for (usize nd = 0; nd < seen.size(); ++nd)
            if (const Func* f = sh.node[nd].f; seen[nd] && f->body && !calls_by_id(f)) {
                reached.insert(f);
                for (u32 to : sh.node[nd].refs->nodes) out.erase(sh.node[to].f);
            }
        auto idle = [&](const Func* g) {
            auto it = prog.fn_takers.find(g);
            return it != prog.fn_takers.end() && std::all_of(it->second.begin(), it->second.end(), [&](const Func* f) {
                return f && f->body && !f->referenced && !f->address_used && !reached.contains(f);
            });
        };
        for (usize k = 0; k < prog.fn_by_id.size(); ++k)
            if (out.contains(prog.fn_by_id[k]) && !idle(prog.fn_by_id[k])) ids[prog.first_fn_id + i64(k)] = prog.fn_by_id[k];
#if FTLC_CUDA
        for (const auto& [number, g] : prog.fn_by_number)
            if (out.contains(g.f) && !idle(g.f)) ids[number] = g.f;
#endif
        auto taken = [&](i64 v) {
            if (auto it = ids.find(v); it != ids.end()) out.erase(it->second), ids.erase(it);
        };
        for (const Function* f : mod.funcs) {
            if (ids.empty()) break;
            if (f->dispatch_arg >= 0 || f->fnptr_thunk) continue;
            for (const Inst* i : insts_of(*f))
                if (i->op == Op::Const) taken(i->imm);
        }
        auto scan = [&](const auto& data) {
            for (usize at = 0; at + 4 <= data.size() && !ids.empty(); ++at) {
                u32 v;
                std::memcpy(&v, data.data() + at, 4);
                taken(i64(v));
            }
        };
        for (const Var* g : prog.globals) scan(g->cdata());
        for (const auto& g : mod.globals) scan(g.data);
        for (const String& s : mod.strings) scan(s);
        return out;
    }

    static void trap_body(Function* f) {
        Block* b = f->new_block();
        auto add = [&](Op op, Ty ty) {
            Inst* i = f->new_inst(op, ty);
            i->block = b;
            b->insts.push_back(i);
            return i;
        };
        add(Op::Syscall, Ty::I64)->imm = asm_imm(AsmOp::Trap);
        add(Op::Unreachable, Ty::None);
    }

    [[noreturn]] static void report_undefined_vars(const Vec<Pair<const Var*, Func*>>& uses) {
        if (undefined_vars_hook) undefined_vars_hook();
        UnorderedSet<const Var*> said;
        for (auto [v, user] : uses) {
            if (diag_error_limit_reached()) break;
            if (!said.insert(v).second) continue;
            if (user && !user->runtime && user->loc.line)
                diag_secondary(user->loc, 0, "used in '{}'", Types::signature(user));
            StringView n = interner().name(v->name);
            error(v->loc, "'{}' is declared but never defined", n);
        }
        diag_finish();
    }
    static void report_one_undefined(Program& prog, Func* g, Func* user, const Vec<String>* units) {
        if (diag_error_limit_reached()) return;
        String sig = Types::signature(g, true);
        StringView name = interner().name(g->name);
        const Expr* use = user && !user->runtime ? use_in(user->body, g) : nullptr;
        if (use && !use->loc.line) use = nullptr;
        if (const AbsentFacility* what = g->runtime || !g->cls ? absent_facility(name) : nullptr)
            fatal_absent(use ? name_loc(use->loc, g) : SrcLoc{}, name, *what,
                         user && user->runtime ? Types::signature(user, true).c_str() : nullptr);
        Func* best = nullptr;
        auto dist = [&](const Func* f) {
            return std::abs(long(f->ty->params.size()) - long(g->ty->params.size()));
        };
        for (Func* f : prog.funcs)
            if (f != g && f->body && !f->runtime && f->name == g->name && (!best || dist(f) < dist(best)))
                best = f;
        if (!best) {
            Suggester sg(name.data(), name.size());
            for (Func* f : prog.funcs)
                if (f->body && !f->runtime && f->loc.line && !f->dispatch_of()) {
                    StringView n = interner().name(f->name);
                    sg.consider(n.data(), n.size());
                }
            if (sg.found())
                for (Func* f : prog.funcs)
                    if (f->body && !f->runtime && f->loc.line && interner().name(f->name) == sg.best()) {
                        best = f;
                        break;
                    }
        }
        if (best) {
            String bsig = Types::signature(best, true);
            SrcLoc def = best->def_loc.line ? best->def_loc : best->loc;
            if (bsig == sig)
                diag_help(
                    "'{}' is defined at {}, but its parameter types are classes that file defines differently",
                    bsig, diag_where(def));
            else diag_help("did you mean '{}' (defined at {})?", bsig, diag_where(def));
        }
        String where = diag_where(g->loc);
        StringView file = StringView(where).substr(0, where.rfind(':'));
        file = file.substr(file.rfind('/') + 1);
        usize dot = file.rfind('.');
        if (!best && !g->runtime && dot != StringView::npos && file.substr(dot + 1).starts_with('h'))
            diag_help("if a library defines it, add the library's sources to the command (FTLC does not link prebuilt "
                      "libraries)");
        if (use) diag_secondary(name_loc(use->loc, g), 0, "used here, in '{}'", Types::signature(user, true));
        if (units && !units->empty()) {
            String list;
            for (usize k = 0; k < units->size() && k < 4; ++k) list += (k ? ", " : "") + (*units)[k];
            if (units->size() > 4) list += ", and " + std::to_string(units->size() - 4) + " more";
            diag_note("defined by none of the %zu units linked: %s", units->size(), list.c_str());
        }
        error(name_loc(g->loc, g), "'{}' is declared but never defined", sig);
    }

   private:
    LowerShared& sh_;
    Program& prog_;
    bool is_main(const Func* s) const { return s == prog_.main || interner().name(s->name) == "main.user"; }
    const LowerOptions& opts_;
    LoweredRefs& refs_;

    Function* f_ = nullptr;
    Func* src_ = nullptr;
    Vec<Pair<Inst*, String>> ub_sites_;
    SrcLoc ub_stmt_loc_{};
    bool ub_ = false;
    bool dbg_ = false;
    bool dbg_body_ = false;
    u32 dbg_line_ = 0;
    Vec<Pair<i32, u32>> dbg_marks_;
    void mark_line(u32 line) {
        if (!line) return;
        if (dbg_body_) line |= body_line_flag, dbg_body_ = false;
        if (!dbg_marks_.empty() && dbg_marks_.back().first == f_->next_id) {
            if ((dbg_marks_.back().second & ~body_line_flag) == line) line = dbg_marks_.back().second;
            dbg_marks_.back().second = dbg_line_ = line;
            return;
        }
        if (line != dbg_line_) dbg_line_ = line, dbg_marks_.push_back({f_->next_id, line});
    }
    void finish_lines() {
        ThinVec<u32>& lines = f_->lines;
        lines.assign(usize(max(f_->next_id, 1)), 0);
        for (usize k = 0; k < dbg_marks_.size(); ++k) {
            usize from = usize(dbg_marks_[k].first),
                  to = k + 1 < dbg_marks_.size() ? usize(dbg_marks_[k + 1].first) : lines.size();
            for (usize id = from; id < to && id < lines.size(); ++id) lines[id] = dbg_marks_[k].second;
        }
        dbg_marks_.clear();
    }
    bool vol_objs_ = false;
    bool tbaa_ = false;
    bool vec_tbaa_ = false;
    bool saw_goto_ = false;
    bool names_addr_ = false;
    bool in_loop_cond_ = false;
    u32 alloca_count_ = 0;
    Block* cur_ = nullptr;
    Block* entry_ = nullptr;
    Vec<Inst*> slots_;
    Vec<u8> decl_lowered_;
    Vec<u8> pun_ptr_;
    struct JumpScope {
        Block* brk;
        Block* cont;
    };
    Vec<JumpScope> jump_scopes_;
    UnorderedMap<Stmt*, Block*> case_blocks_;
    Vec<Inst*> setjmps_;
    Vec<Inst*> setjmp_marks_;

#if FTLC_CUDA

#endif
    Function* make_ir_function(Func* f) {
        Function* irf = arena().make<Function>();
        irf->name = String(interner().name(f->name));
        irf->ret_ty = f->ty->base->is_aggregate() ? Ty::None : abi_ty(f->ty->base);
        irf->ret_bool = f->ty->base->kind == TypeKind::Bool;
        for (Type* p : f->ty->params) irf->params.push_back(abi_ty(p));
        if (f->body && f->ty->base->is_aggregate() && !f->ty->params.empty()
            && f->ty->params[0]->kind == TypeKind::Ptr) {
            irf->reg_ret = target_is_x64 && (f->attrs & FnAttr::Naked) ? sysv_ret_pieces(f->ty->base, irf->ret_pieces)
                                                                         : reg_ret_pieces(f->ty->base, irf->ret_pieces, 16);
            if (!irf->reg_ret) irf->ret_pieces.clear();
            irf->ret_align = u8(std::min<u32>(f->ty->base->align, 16));
            irf->sret_size = f->ty->base->size;
        }
#if FTLC_CUDA
        if (f->body && !f->va && !f->dispatcher && (!f->runtime || (target_has_neon && f->tmpl_inst)) && !(f->attrs & FnAttr::Naked))
#else
        if (f->body && !f->va && !f->dispatcher && (!f->runtime || (target_has_neon && f->tmpl_inst)))
#endif
            for (usize i = f->hidden; i < f->ty->params.size(); ++i) {
                Type* p = f->ty->params[i];
                SmallVec<Function::RetPiece, 2> ps;
                if (p->kind != TypeKind::Ref || !p->copy_in || i > 250 || !reg_ret_pieces(p->base, ps, 32)) continue;
                p = p->base;
                for (const Function::RetPiece& rp : ps)
                    irf->arg_pieces.push_back(
                        {static_cast<u8>(i), u8(max<u32>(p->align, 8)), rp});
            }
        if (f->va) irf->params.push_back(Ty::I64);
#if FTLC_CUDA
        if (Cuda::device()) [[unlikely]] device_function(f, irf);
#endif
        irf->is_runtime = f->runtime;
        irf->c_runtime = f->c_runtime;
        irf->grows = f->runtime && f->name && (f->name == prog_.vec_grow[0] || f->name == prog_.vec_grow[1]);
        irf->vec_alloc = f->runtime && irf->name == "__ftl_vec_regrow_zeroed";
        irf->declared_inline = f->declared_inline;
        irf->tmpl_inst = f->tmpl_inst;
        irf->in_class = f->in_class || f->constexpr_kind == 2;
        irf->weak_inline = f->inline_out_of_class;
        irf->exc_entry_clear = f->may_throw || f->exc_checks;
#if FTLC_CUDA
        irf->keeps_exc_flag = f == prog_.throw_point || (!f->may_throw && (f->body || !f->exc_checks));
#else
        irf->keeps_exc_flag = !f->may_throw && (f->body || !f->exc_checks);
#endif
        if (f->dispatcher) irf->dispatch_arg = i8(f->fp_id);
        irf->fnptr_thunk = f->fp_thunk;
        if (f->dispatcher && f->body && !f->body->clist().empty() && f->body->clist()[0]->kind == StmtKind::Switch)
            irf->dispatch_targets =
                u16(std::min<usize>(0xffff, f->body->clist()[0]->clist().size()));
        irf->always_inline = f->always_inline;
        irf->avx512_target = (f->attrs & FnAttr::Avx512) != 0;
        irf->raises_isa = (f->attrs & FnAttr::RaisesIsa) != 0;
        irf->no_popcnt = (f->attrs & FnAttr::NoPopcnt) != 0;
        if (!prog_.fn_align.empty())
            if (auto it = prog_.fn_align.find(f); it != prog_.fn_align.end()) irf->align = it->second;
        if (!prog_.fn_isa.empty())
            if (auto it = prog_.fn_isa.find(f); it != prog_.fn_isa.end()) irf->target_isa = it->second;
        if (!prog_.fn_low_isa.empty())
            if (auto it = prog_.fn_low_isa.find(f); it != prog_.fn_low_isa.end()) irf->low_isa = it->second;
        if (f->runtime && !prog_.rt_fn_attrs.empty()) {
            auto it = prog_.rt_fn_attrs.find(f->name);
            if (it != prog_.rt_fn_attrs.end()) {
                irf->attrs = it->second & u16(~FnAttr::AlwaysInline);
                u16 drop = f->user_def ? FnAttr::Const | FnAttr::Pure : rounding_math ? FnAttr::Const : 0;
                irf->attrs &= u16(~drop);
                irf->always_inline |= (it->second & FnAttr::AlwaysInline) != 0;
            }
        } else if (!f->runtime) {
            irf->attrs = f->attrs & u16(~(FnAttr::Avx512 | FnAttr::NoPopcnt | FnAttr::RaisesIsa));
            irf->exc_always = f->may_throw && (irf->attrs & FnAttr::NoReturn);
            if (f->may_throw) irf->attrs &= u16(~(FnAttr::NoReturn | FnAttr::Pure | FnAttr::Const));
        }
        return irf;
    }
    Function* func_of(Func* f) {
        while (f->link) f = f->link;
#if FTLC_CUDA
        if (f->runtime && !prog_.device_math.empty()) [[unlikely]]
            if (Func* d = device_version(f)) f = d;
#endif
        std::atomic_ref<void*> slot(f->lower_node);
        if (auto* n = static_cast<const LowerShared::Node*>(slot.load(std::memory_order_acquire))) {
            refs_.nodes.push_back(n->index);
            return n->irf;
        }
        Function* irf = make_ir_function(f);
        std::unique_lock<Mutex> lock(sh_.mu);
        if (auto* n = static_cast<const LowerShared::Node*>(slot.load(std::memory_order_relaxed))) {
            lock.unlock();
            std::destroy_at(irf);
            refs_.nodes.push_back(n->index);
            return n->irf;
        }
        u32 index = u32(sh_.node.size());
        sh_.node.push_back({f, irf, nullptr});
        refs_.nodes.push_back(index);
        slot.store(arena().make<LowerShared::Node>(LowerShared::Node{irf, index}), std::memory_order_release);
        if (!f->body) return irf;
        sh_.created.push_back(f);
        if (TaskQueue* h = sh_.helpers.load(std::memory_order_relaxed)) {
            LoweredRefs* out = sh_.new_refs(f);
            lock.unlock();
            LowerShared* sh = &sh_;
            h->defer([sh, f, irf, out] {
                Lowerer l(*sh, *out);
                l.lower_func(f, irf);
            });
        }
        return irf;
    }

    [[gnu::always_inline]] Inst* emit(Op op, Ty ty, InitList<Inst*> ops = {}) {
        Inst* i = f_->new_lowered_inst(op, ty);
        if (ops.size() <= 2) [[likely]]
            i->ops.init_inline(ops.begin(), ops.size());
        else
            i->ops.assign(ops.begin(), ops.end());
        i->block = cur_;
        cur_->insts.push_back(i);
        return i;
    }
    static bool fresh_temporary(const Expr* a) {
        if (a->kind != ExprKind::AddrOf || a->a->kind != ExprKind::Var) return false;
        const Var* v = a->a->var;
        return v->prvalue && !v->global && !v->at_ptr;
    }
    Inst* iconst(i64 v, Ty ty) {
        Inst* i = emit(Op::Const, ty);
        i->imm = ty == Ty::I32 ? i32(v) : v;
        return i;
    }
    Inst* global_addr(i64 id) {
        names_addr_ = true;
        Inst* g = emit(Op::GlobalAddr, ptr_ty);
        g->imm = id;
        return g;
    }
    Inst* var_addr(const Var* v) {
#if FTLC_CUDA
        if (!prog_.managed.empty()) [[unlikely]]
            if (Inst* at = managed_addr(v)) return at;
#endif
        return sh_.section_at.empty() ? global_addr(v->id) : section_addr(v);
    }
    [[gnu::noinline, gnu::cold]] Inst* section_addr(const Var* v) {
        auto it = sh_.section_at.find(v);
        return offset(global_addr(v->id), it == sh_.section_at.end() ? 0 : it->second);
    }
    void store_string(Inst* at, i64 idx, u64 size) {
        const String& str = sh_.mod.strings[idx];
        for (usize i = 0; i < str.size() && i < size; ++i)
            store_imm(Types::char_type, at, i64(i), i8(str[i]));
    }
    void ret_default() {
        if (f_->ret_ty == Ty::None) emit(Op::Ret, Ty::None);
        else emit(Op::Ret, Ty::None, {zero_of(f_->ret_ty)});
    }
    Inst* fconst(f64 v) {
        Inst* i = emit(Op::FConst, Ty::F64);
        i->fimm = v;
        return i;
    }
    Inst* to_f32(Inst* v) {
        if (v->op != Op::FConst || !std::isnan(v->fimm)) return emit(Op::FTrunc, Ty::F32, {v});
        Inst* i = emit(Op::FConst, Ty::F32);
        i->fimm = f32_as_f64(f32_value(v->fimm));
        return i;
    }
    Inst* zero_of(Ty t) {
        if (t != Ty::F64 && t != Ty::F32) return iconst(0, t);
        Inst* z = fconst(0);
        z->ty = t;
        return z;
    }
    Inst* zero_test(Inst* v, bool eq = false) {
        bool f = v->ty == Ty::F64 || v->ty == Ty::F32;
        return emit(f ? (eq ? Op::FEq : Op::FNe) : (eq ? Op::Eq : Op::Ne), Ty::I32, {v, zero_of(v->ty)});
    }
    bool terminated() const { return !cur_->insts.empty() && is_terminator(cur_->insts.back()->op); }
    void br(Block* to) {
        if (terminated()) return;
        emit(Op::Br, Ty::None);
        link(cur_, to);
    }
    void cond_br(Inst* c, Block* t, Block* f) {
        emit(Op::CondBr, Ty::None, {c});
        link(cur_, t);
        link(cur_, f);
    }
    static void link(Block* from, Block* to) {
        from->succs.push_back(to);
        to->preds.push_back(from);
    }
    void set_block(Block* b) { cur_ = b; }
    Block* new_block() { Block* b = f_->new_block(); b->insts.reserve(16); return b; }

    Inst* new_alloca(u32 size, u32 align) {
        Inst* a = f_->new_inst(Op::Alloca, ptr_ty);
        a->imm = size ? size : 1;
        a->set_align(align ? align : 1);
        entry_->insert_at(alloca_count_++, a);
        return a;
    }

    [[gnu::always_inline]] bool vol_lvalue(const Expr* e) const {
        if (vol_objs_) return obj_vol(e);
        if (!prog_.volatile_seen) return false;
        while (e->kind == ExprKind::Member) e = e->a;
        if (e->kind != ExprKind::Deref) return false;
        const Expr* p = e->a;
        if (p->ty->kind == TypeKind::Ptr && (p->ty->pcv & Type::cv_volatile)) return true;
        const Type* r = p->kind == ExprKind::Var ? p->var->ty : p->ty;
        return r->kind == TypeKind::Ref && ((r->pcv | r->base->cv) & Type::cv_volatile);
    }
    bool barrier_access(const Type* t, bool vol = false) const {
        return (t->atomic || t->vol || vol) && (t->is_integer() || t->is_ptr() || t->is_float()) && t->size <= 8;
    }
    static constexpr AsmOp atomic_store_op = arch_info.arch == Arch::A64 ? AsmOp::AtomicStore : AsmOp::AtomicXchg;
    static u32 access_width(const Type* t) {
        return u32(t->size) | (arch_info.arch == Arch::A64 && !t->atomic ? asm_plain_access : 0);
    }
    static bool atomic_word_struct(const Type* t) {
        return t->atomic && t->is_struct() && t->size <= 8 && std::has_single_bit(t->size);
    }
    static const Type* word_type(u32 n) {
        return n == 1 ? Types::uchar_type : n == 2 ? Types::ushort_type : n == 4 ? Types::uint_type : Types::ulong_type;
    }
    Inst* atomic_struct_copy(const Type* t, Inst* src) {
        Inst* w = asm_op(AsmOp::AtomicLoad, t->size, {iconst(0, Ty::I64), src});
        Inst* tmp = new_alloca(t->size, t->align);
        store(word_type(t->size), tmp, w);
        return tmp;
    }
    Inst* asm_op(AsmOp k, u32 width, InitList<Inst*> ops, Ty ty = Ty::I64) {
        Inst* c = emit(Op::Syscall, ty, ops);
        c->imm = asm_imm(k, i64(width));
        return c;
    }
    u8 tbaa_of(const Expr* e, const Type* t) const {
        if (t->atomic || t->vol) return TbaaAny;
        if (!tbaa_) return vec_tbaa_ && vec_header(e) && t->size == 8 ? TbaaHdr : TbaaAny;
        if (vec_header(e))
            return t->size == 8 || (t->size == 1 && e->ival + 1 == e->a->ty->size && !vec_header(e, false)) ? TbaaHdr
                                                                                                            : TbaaAny;
        return class_path(e, true) && !pun_path(e) ? scalar_tbaa(t) : TbaaAny;
    }
    static bool pun_addr(const Expr* p) {
        if (p->kind != ExprKind::Cast || p->ty->kind != TypeKind::Ptr) return false;
        const Expr* a = p->a;
        while (a->kind == ExprKind::Cast && a->ty->kind == TypeKind::Ptr) a = a->a;
        return a->kind == ExprKind::AddrOf && uniform_tbaa(p->ty->base) != uniform_tbaa(a->a->ty);
    }
    bool pun_path(const Expr* e) const {
        while (e->kind == ExprKind::Member) e = e->a;
        if (e->kind != ExprKind::Deref) return false;
        const Expr* p = e->a;
        if (p->kind == ExprKind::Add || p->kind == ExprKind::Sub) p = p->a->ty->kind == TypeKind::Ptr ? p->a : p->b;
        if (p->kind == ExprKind::Var)
            return !p->var->global && usize(p->var->id) < pun_ptr_.size() && pun_ptr_[p->var->id];
        return pun_addr(p);
    }
    static u8 scalar_tbaa(const Type* t) {
        switch (t->kind) {
            case TypeKind::Short:
            case TypeKind::UShort: return TbaaI16;
            case TypeKind::Int:
            case TypeKind::UInt: return TbaaI32;
            case TypeKind::Long:
            case TypeKind::ULong: return TbaaI64;
            case TypeKind::Float: return TbaaF32;
            case TypeKind::Double: return TbaaF64;
            case TypeKind::Ptr:
            case TypeKind::Ref: return TbaaPtr;
            default: return TbaaAny;
        }
    }
    static bool class_path(const Expr* e, bool bits) {
        for (const Expr* x = e;;) {
            if (x->in_union) return false;
            if (x->kind == ExprKind::Member) {
                if (bits && x->bit_width && (x != e || !bit_unit_alone(x))) return false;
                x = x->a;
            } else if (x->kind == ExprKind::Deref && (x->a->kind == ExprKind::Add || x->a->kind == ExprKind::Sub)) {
                const Expr* p = x->a->a->kind == ExprKind::AddrOf ? x->a->a : x->a->b;
                if (p->kind != ExprKind::AddrOf || p->a->ty->kind != TypeKind::Array) return true;
                x = p->a;
            } else if (x->kind == ExprKind::Deref && x->a->kind == ExprKind::AddrOf) {
                x = x->a->a;
            } else {
                return true;
            }
        }
    }
    static u8 uniform_tbaa(const Type* t, int depth = 0) {
        if (t->vol || t->atomic || depth > 4) return TbaaAny;
        if (t->kind == TypeKind::Array) return t->count > 0 ? uniform_tbaa(t->base, depth + 1) : TbaaAny;
        if (!t->is_struct()) return scalar_tbaa(t);
        const StructDef* sd = t->sd;
        if (!sd || sd->is_union || sd->polymorphic || !sd->bases.empty() || !sd->vbases.empty() || sd->has_volatile
            || sd->std_vector || sd->vec_members || sd->fields.empty())
            return TbaaAny;
        StringView n = interner().name(sd->fields[0].name);
        if (n == "__ftl_m" || n == "__ftl_v" || n == "__ftl_vy" || n == "__ftl_vz" || n == "__ftl_vlanes"
            || n == "__ftl_vg")
            return TbaaAny;
        u8 c = TbaaAny;
        u64 bytes = 0;
        for (const Field& f : sd->fields) {
            if (f.bit_width || f.in_union || f.zero_size || !f.ty) return TbaaAny;
            u8 fc = uniform_tbaa(f.ty, depth + 1);
            if (fc == TbaaAny || (c != TbaaAny && fc != c)) return TbaaAny;
            c = fc, bytes += f.ty->size;
        }
        return bytes == t->size ? c : TbaaAny;
    }
    static bool bit_unit_alone(const Expr* m) {
        if (!m->a || !m->a->ty->is_struct() || !m->a->ty->sd || m->ival < 0) return false;
        const StructDef* sd = m->a->ty->sd;
        const Type* u = bit_unit(m->ty);
        u8 c = scalar_tbaa(u);
        if (sd->is_union || c == TbaaAny || m->ty->vol || m->ty->atomic || u->vol || u->atomic) return false;
        u64 lo = u64(m->ival), hi = lo + u->size;
        auto overlaps = [&](u64 at, u64 size) { return at < hi && lo < at + size; };
        for (const BaseSpec& b : sd->bases)
            if (b.is_virtual || overlaps(b.offset, b.ty->size)) return false;
        bool self = false;
        for (const Field& f : sd->fields) {
            if (f.in_union || f.zero_size) {
                if (overlaps(f.offset, f.ty->size)) return false;
                continue;
            }
            if (f.bit_width) {
                const Type* fu = bit_unit(f.ty);
                if (!overlaps(f.offset, fu->size)) continue;
                if (f.offset == lo && f.bit_offset == m->bit_offset && f.bit_width == m->bit_width) self = true;
                if (fu->vol || fu->atomic || f.ty->vol || f.ty->atomic || scalar_tbaa(fu) != c) return false;
            } else if (overlaps(f.offset, f.ty->size)) {
                TypeKind k = f.ty->kind;
                if (f.ty->size != 1 || f.ty->vol || f.ty->atomic
                    || (k != TypeKind::Char && k != TypeKind::UChar && k != TypeKind::Bool))
                    return false;
            }
        }
        return self;
    }
    bool vec_header(const Expr* e, bool strings = true) const {
        if (e->kind != ExprKind::Member || e->in_union || e->bit_width || !e->a->ty->is_struct() || !e->a->ty->sd)
            return false;
        const StructDef* sd = e->a->ty->sd;
        return sd->std_vector || sd->vec_members || (prog_.vec_layout && sd->name == prog_.vec_layout)
            || (strings && (sd->std_string || (prog_.str_layout && sd->name == prog_.str_layout)));
    }
#if FTLC_CUDA
#include "cuda/ir/lower_members.h"
#endif
    Inst* load(const Type* t, Inst* addr, u8 tb = TbaaAny, bool vol = false) {
#if FTLC_CUDA
        if (!packed_at_.empty()) [[unlikely]]
            if (Inst* l = packed_load(t, addr, tb, vol)) return l;
#endif
        if (barrier_access(t, vol)) {
            Ty ft = t->kind == TypeKind::Double ? Ty::F64 : t->kind == TypeKind::Float ? Ty::F32 : Ty::I64;
            Inst* r = asm_op(AsmOp::AtomicLoad, access_width(t), {iconst(0, Ty::I64), addr}, ft);
            if (ft == Ty::F64) return r;
            if (ft == Ty::F32) return emit(Op::FExt, Ty::F64, {r});
            return value_ty(t) == Ty::I32 ? narrow(emit(Op::Trunc, Ty::I32, {r}), t) : r;
        }
        if (t->vol || vol) asm_barrier({addr});
        Inst* l = emit(Op::Load, value_ty(t), {addr});
        l->mem = mem_ty(t);
        l->mem_signed = !t->is_unsigned() && !(target_ptr_size == 4 && t->kind == TypeKind::Ref);
        l->tbaa = tb;
        l->boolean = t->kind == TypeKind::Bool;
#if FTLC_CUDA
        l->pointer = Cuda::device() && (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref)
            && t->base->kind != TypeKind::Func;
#endif
        return l;
    }
    void store_imm(const Type* t, Inst* base, i64 off, i64 v) {
        Inst* c = iconst(v, Ty::I32);
        store(t, offset(base, off), c);
    }
    void store(const Type* t, Inst* addr, Inst* v, u8 tb = TbaaAny, bool vol = false) {
#if FTLC_CUDA
        if (!packed_at_.empty() && packed_store(t, addr, v, tb, vol)) [[unlikely]] return;
#endif
        if (barrier_access(t, vol)) {
            if (t->kind == TypeKind::Float) v = to_f32(v);
            if (t->atomic && (v->ty == Ty::F32 || v->ty == Ty::F64)) v = emit(Op::Bitcast, v->ty == Ty::F32 ? Ty::I32 : Ty::I64, {v});
            if (v->ty == Ty::I32) v = emit(Op::ZExt, Ty::I64, {v});
            asm_op(t->atomic ? atomic_store_op : AsmOp::AtomicStore, access_width(t), {iconst(0, Ty::I64), addr, v});
            return;
        }
        Inst* s = emit(Op::Store, Ty::None, {addr, v});
        s->mem = mem_ty(t);
        s->tbaa = tb;
        if (t->vol || vol) asm_barrier({addr});
    }
    Inst* narrow_bitint(Inst* v, const Type* t) {
        return t->bitw && t->bitw < 64 && !t->is_struct() && !t->is_float() ? narrow(v, t) : v;
    }
    Inst* narrow(Inst* v, const Type* t) {
        if (t->bitw && t->bitw < 64 && !t->is_struct()) {
            Ty ty = v->ty;
            u32 bits = ty == Ty::I64 ? 64 : 32, sh = bits - t->bitw;
            if (t->is_unsigned()) return emit(Op::And, ty, {v, iconst(i64(~0ULL >> (64 - t->bitw)), ty)});
            return emit(Op::Sar, ty, {emit(Op::Shl, ty, {v, iconst(sh, ty)}), iconst(sh, ty)});
        }
        switch (t->kind) {
            case TypeKind::Char: return emit(t->is_unsigned() ? Op::ZExt8 : Op::SExt8, Ty::I32, {v});
            case TypeKind::UChar: return emit(Op::ZExt8, Ty::I32, {v});
            case TypeKind::Short: return emit(Op::SExt16, Ty::I32, {v});
            case TypeKind::UShort: return emit(Op::ZExt16, Ty::I32, {v});
            case TypeKind::Bool: return emit(Op::Ne, Ty::I32, {v, iconst(0, Ty::I32)});
            default: return v;
        }
    }

    void lower_func(Func* src, Function* f) {
#if FTLC_CUDA
        if (Cuda::device() && src->runtime && !src->user_def) [[unlikely]]
            if (Cuda::replaced_function(f->name) || Cuda::trapping_function(f->name)) return;
#endif
        f_ = f;
        src_ = src;
        ub_ = prog_.ubsan && !src->runtime;
        dbg_ = opts_.debug && !src->runtime;
        if (dbg_) [[unlikely]] {
            u32 decl = (src->def_loc.line ? src->def_loc : src->loc).line;
            f->decl_line = decl;
            mark_line(decl);
        }
        if (!src->rare.get().fp_table.empty()) {
            i64 top = 0;
            for (auto [id, t] : src->rare.get().fp_table) top = max(top, id);
            f->fnptr_table.assign(usize(top) + 1, func_of(src->rare.get().fp_table[0].second));
            for (auto [id, t] : src->rare.get().fp_table) f->fnptr_table[id] = func_of(t);
        }
        vol_objs_ = prog_.has_volatile || src->vol_locals
            || (src->c_runtime && prog_.cxx && (src->rt_vol || prog_.rt_vol_global));
        f->user_body = src->user_def;
#if FTLC_CUDA
        tbaa_ = opts_.strict_aliasing && !src->c_runtime && !Cuda::device();
#else
        tbaa_ = opts_.strict_aliasing && !src->c_runtime;
#endif
        vec_tbaa_ = opts_.strict_aliasing && src->c_runtime;
        entry_ = cur_ = new_block();
        i32 id = 0;
        for (Var* v : src->locals) v->id = id++;
        slots_.resize(id, nullptr);
        for (Var* v : src->locals)
            if (!v->alias && !v->in_return_slot && !v->at_ptr) {
#if FTLC_CUDA
                u32 align = max<u32>(v->ty->align, v->align);
                if (Cuda::pass == Cuda::Pass::Host && v->ty->is_aggregate() && v->ty->size >= 16)
                    align = max<u32>(align, 16);
                slots_[v->id] = new_alloca(v->ty->size, align);
#else
                slots_[v->id] = new_alloca(v->ty->size, max<u32>(v->ty->align, v->align));
#endif
                if (v->is_temp == Var::call_copy) [[unlikely]] slots_[v->id]->call_copy = true;
            }
        Vec<Inst*> args;
        for (usize i = 0; i < src->params.size(); ++i) {
#if FTLC_CUDA
            const Type* param = src->params[i]->ty;
            const bool in_place = f->kernel && f->kernel->params[i].grid_constant && param->kind != TypeKind::Ref;
            Inst* a = in_place ? emit(Op::Arg, ptr_ty) : mark_narrow(emit(Op::Arg, abi_ty(param)), param);
#else
            Inst* a = mark_narrow(emit(Op::Arg, abi_ty(src->params[i]->ty)), src->params[i]->ty);
#endif
            a->imm = i64(i);
            args.push_back(a);
#if FTLC_CUDA
            if (in_place) {
                slots_[src->params[i]->id] = a, f->params[i] = ptr_ty;
                continue;
            }
            if (src->params[i]->restrict_ptr
                || (Cuda::restrict_kernels && prog_.kernels.contains(src) && param->is_ptr())) {
#else
            if (src->params[i]->restrict_ptr) {
#endif
                f->restrict_params.resize(src->params.size(), 0);
#if FTLC_CUDA
                const Type* p = src->params[i]->ty;
                f->restrict_params[i] = (Types::pointee_cv(p) & Type::cv_const) ? 2 : 1;
#else
                f->restrict_params[i] = 1;
#endif
            }
            if (const Type* t = src->params[i]->ty; t->kind == TypeKind::Ref && t->base && t->base->size) {
                f->deref_params.resize(src->params.size(), 0);
                f->deref_params[i] = t->base->size;
            }
            if (!prog_.param_extents.empty() && opts_.nonnull) [[unlikely]]
                if (auto it = prog_.param_extents.find(src->params[i]); it != prog_.param_extents.end()) {
                    f->deref_params.resize(src->params.size(), 0);
                    f->deref_params[i] = it->second;
                }
        }
        for (Inst*& a : args)
            if (a->ty == Ty::F32) a = emit(Op::FExt, Ty::F64, {a});
        for (Var* v : src->locals) {
            Var* a = v;
            while (a->alias) a = a->alias;
            if (a != v && a->global) {
                slots_[v->id] = var_addr(a);
            } else if (a != v && !a->in_return_slot) {
                slots_[v->id] = slots_[a->id];
            }
            if (a->in_return_slot) slots_[v->id] = args.at(0);
        }
        Block* entry = cur_;
        usize zero_at = entry->insts.size();
        decl_lowered_.assign(slots_.size(), 0);
        pun_ptr_.clear();
        for (usize i = 0; i < src->params.size(); ++i) {
            Var* p = src->params[i];
#if FTLC_CUDA
            if (slots_[p->id] != args[i])
                store(p->ty->kind == TypeKind::Ref ? ref_word() : p->ty, slots_[p->id], args[i]);
#else
            store(p->ty->kind == TypeKind::Ref ? ref_word() : p->ty, slots_[p->id], args[i]);
#endif
        }
        Inst* alloca_mark = nullptr;
        if (src->uses_alloca && prog_.alloca_mark) {
            alloca_mark = emit(Op::Call, Ty::I64);
            alloca_mark->callee = func_of(prog_.alloca_mark);
        }
        dbg_body_ = dbg_;
        stmt(src->body);
        const Pair<i64, SrcLoc>* missing = nullptr;
        for (const Pair<i64, SrcLoc>& u : label_uses_)
            if (!labels_defined_.contains(u.first)
                && (!missing || u.second.line < missing->second.line
                    || (u.second.line == missing->second.line && u.second.col < missing->second.col)))
                missing = &u;
        if (missing)
            fatal(
                missing->second, "internal: label '{}' used but not defined",
                String(interner().name(u32(missing->first))));
        if (!terminated()) {
            if (f->ret_ty != Ty::None && src->constexpr_kind != 0 && !is_main(src)) {
                if (san(SanReturn)) ub_report(UbReturn, src->loc, nullptr, nullptr, nullptr);
                emit(Op::Unreachable, Ty::None);
            } else {
                ret_default();
            }
        }
        if (alloca_mark)
            for (Block* b : f_->blocks)
                if (!b->insts.empty() && b->insts.back()->op == Op::Ret) {
                    Inst* c = f_->new_inst(Op::Call, Ty::None);
                    c->callee = func_of(prog_.alloca_release);
                    c->ops.push_back(alloca_mark);
                    b->insert_before_terminator(c);
                }
        pin_locals_after_setjmp();
        if (dbg_) [[unlikely]]
            dbg_line_ = 0, mark_line(f->decl_line);
        Block* last = cur_;
        Vec<Var*> zeroed;
        for (Var* v : src->locals)
            if (v->ty->needs_zero_init() && !v->alias && !v->in_return_slot && !v->at_ptr
                && (saw_goto_ || !decl_lowered_[v->id])
                && !contains(src->params, v))
                zeroed.push_back(v);
        Vec<Block*> fill_block;
        zero_points(zeroed, entry, fill_block);
        cur_ = entry;
        usize before = entry->insts.size();
        for (usize k = 0; k < zeroed.size(); ++k)
            if (fill_block[k] == entry) zero_owning(slots_[zeroed[k]->id], zeroed[k]->ty);
        entry->edit_insts([&](Vec<Inst*>& v) {
            std::rotate(v.begin() + zero_at, v.begin() + before, v.end());
        });
        Vec<Pair<i32, u32>> elsewhere;
        for (usize k = 0; k < zeroed.size(); ++k)
            if (fill_block[k] && fill_block[k] != entry) elsewhere.push_back({fill_block[k]->id, u32(k)});
        sort(elsewhere);
        for (usize g = 0; g < elsewhere.size();) {
            Block* b = f->blocks[elsewhere[g].first];
            if (dbg_) [[unlikely]] {
                i32 first = b->insts.front()->id;
                auto it = std::upper_bound(
                    dbg_marks_.begin(), dbg_marks_.end(), first,
                    [](i32 id, const Pair<i32, u32>& m) { return id < m.first; }
                );
                if (it != dbg_marks_.begin()) mark_line((it - 1)->second & ~body_line_flag);
            }
            cur_ = b;
            usize n0 = b->insts.size();
            for (; g < elsewhere.size() && elsewhere[g].first == b->id; ++g)
                zero_owning(slots_[zeroed[elsewhere[g].second]->id], zeroed[elsewhere[g].second]->ty);
            b->edit_insts([&](Vec<Inst*>& v) { std::rotate(v.begin(), v.begin() + n0, v.end()); });
        }
        cur_ = last;
        if (names_addr_) f->global_uses = scan_global_uses(*f, prog_.globals.size());
        if (opts_.call_scan) {
            u8 vec = 0, s = scan_calls(*f, f->lowered_callees, vec);
            f->lowered_scan = s & scan_mem_size_load ? 0 : s | (vec ? scan_vector_insts : 0) | scan_taken;
        }
        if (!ub_sites_.empty()) [[unlikely]]
            ub_hand_over(f);
        if (dbg_) [[unlikely]] {
            finish_lines();
            if (opts_.debug_vars) debug_vars(src, f);
            const Type* rt = src->ty ? src->ty->base : nullptr;
            if (rt && f->ret_ty != Ty::None && (rt->is_scalar() || rt->kind == TypeKind::Ref))
                f->debug_vars.push_back({String(), nullptr, rt, -1, 0, 0, false, false});
        }
    }

    void debug_vars(Func* src, Function* f) {
        auto add = [&](Var* v, bool param) {
            StringView n = v->name ? interner().name(v->name) : StringView();
            if (n.empty() || n.starts_with("__") || !std::isalpha(u8(n[0])) && n[0] != '_')
                return;
            if (v->id < 0 || usize(v->id) >= slots_.size()) return;
            Inst* slot = slots_[v->id];
            if (!slot || slot->op != Op::Alloca) return;
            const Type* t = v->ty;
            bool indirect = t && t->kind == TypeKind::Ref && t->copy_in;
            if (indirect) t = t->base;
            f->debug_vars.push_back({String(n), slot, t, -1, 0, 0, param, indirect});
        };
        Vec<u8> is_param(slots_.size(), 0);
        for (Var* p : src->params) {
            add(p, true);
            if (p->id >= 0 && usize(p->id) < is_param.size()) is_param[p->id] = 1;
        }
        for (Var* v : src->locals)
            if (v->id < 0 || usize(v->id) >= is_param.size() || !is_param[v->id])
                add(v, false);
    }
    i32 debug_type(const Type* t) {
        while (t && t->cv && t->unq) t = t->unq;
        if (!t || t->kind == TypeKind::Void || t->kind == TypeKind::Func || t->kind == TypeKind::TParam
            || t->kind == TypeKind::Dep)
            return -1;
        if (auto it = sh_.dbg_types.find(t); it != sh_.dbg_types.end()) return it->second;
        Vec<DebugType>& all = sh_.mod.debug_types;
        i32 index = i32(all.size());
        sh_.dbg_types[t] = index;
        all.emplace_back();
        DebugType d;
        d.size = t->size;
        switch (t->kind) {
            case TypeKind::Ptr: d.kind = DebugType::Pointer, d.elem = debug_type(t->base); break;
            case TypeKind::Ref:
                d.kind = t->base->kind == TypeKind::Func ? DebugType::Pointer : DebugType::Reference;
                d.size = target_ptr_size;
                d.elem = debug_type(t->base);
                break;
            case TypeKind::Array:
                d.kind = DebugType::Array, d.elem = debug_type(t->base), d.count = t->count >= 0 ? t->count : -1;
                break;
            case TypeKind::Struct:
                d.name = t->sd ? String(interner().name(t->sd->name)) : Types::str(t);
                if (!t->sd || !t->size) {
                    d.kind = DebugType::Opaque;
                    break;
                }
                d.kind = t->sd->is_union ? DebugType::Union : DebugType::Struct;
                d.lib_string = t->is_string();
                for (const BaseSpec& b : t->sd->bases)
                    if (!b.is_virtual) d.members.push_back({"", debug_type(b.ty), b.offset, 0, 0, true});
                for (const Field& fl : t->sd->fields) {
                    StringView fn = fl.name ? interner().name(fl.name) : StringView();
                    if (fn.empty()) continue;
                    d.members.push_back({String(fn), debug_type(fl.ty), fl.offset, fl.bit_width, fl.bit_offset, false});
                }
                break;
            default:
                if (t->is_arith()) {
                    d.name = Types::str(t);
                    switch (t->kind) {
                        case TypeKind::Bool: d.encoding = 0x02; break;
                        case TypeKind::Char: d.encoding = 0x06; break;
                        case TypeKind::UChar: d.encoding = 0x08; break;
                        case TypeKind::Float:
                        case TypeKind::Double: d.encoding = 0x04; break;
                        case TypeKind::UShort:
                        case TypeKind::UInt:
                        case TypeKind::ULong: d.encoding = 0x07; break;
                        default: d.encoding = 0x05; break;
                    }
                } else {
                    d.kind = DebugType::Opaque, d.name = Types::str(t);
                }
        }
        all[index] = std::move(d);
        return index;
    }

    void zero_points(const Vec<Var*>& vs, Block* entry, Vec<Block*>& fill_block) {
        fill_block.assign(vs.size(), entry);
        const Vec<Block*>& blocks = f_->blocks;
        usize n = blocks.size();
        if (vs.empty() || n < 2 || saw_goto_ || f_->calls_setjmp) return;
        for (usize i = 0; i < n; ++i)
            if (blocks[i]->id != i32(i)) return;
        InstMap<i32> slot_of(*f_, -1);
        bool any = false;
        for (usize k = 0; k < vs.size(); ++k) {
            Inst* s = slots_[vs[k]->id];
            if (s->op != Op::Alloca || s->block != entry) continue;
            i32& so = slot_of[s];
            if (so != -1) {
                if (so >= 0) fill_block[so] = entry;
                so = -2;
                continue;
            }
            so = i32(k);
            fill_block[k] = nullptr;
            any = true;
        }
        if (!any) return;
        Vec<i32> rpo(n, -1);
        Vec<Block*> order;
        Vec<u8> state(n, 0);
        Vec<Pair<Block*, Block*>> retreating;
        Vec<Pair<Block*, u32>> stack;
        stack.push_back({entry, 0});
        state[entry->id] = 1;
        while (!stack.empty()) {
            auto& [b, next] = stack.back();
            if (next < b->succs.size()) {
                Block* s = b->succs[next++];
                u8& st = state[s->id];
                if (st == 1) retreating.push_back({b, s});
                else if (st == 0) st = 1, stack.push_back({s, 0});
                continue;
            }
            state[b->id] = 2;
            order.push_back(b);
            stack.pop_back();
        }
        reverse(order);
        for (usize i = 0; i < order.size(); ++i) rpo[order[i]->id] = i32(i);
        Vec<i32> idom(order.size(), -1);
        idom[0] = 0;
        auto meet = [&](i32 a, i32 b) {
            while (a != b) {
                while (a > b) a = idom[a];
                while (b > a) b = idom[b];
            }
            return a;
        };
        for (bool changed = true; changed;) {
            changed = false;
            for (usize i = 1; i < order.size(); ++i) {
                i32 d = -1;
                for (Block* p : order[i]->preds) {
                    i32 pi = rpo[p->id];
                    if (pi < 0 || idom[pi] < 0) continue;
                    d = d < 0 ? pi : meet(d, pi);
                }
                if (d != idom[i]) idom[i] = d, changed = true;
            }
        }
        Vec<i32> outer(order.size(), -1);
        Vec<u32> seen(order.size(), 0);
        Vec<i32> work;
        u32 stamp = 0;
        for (auto [u, h] : retreating) {
            i32 hi = rpo[h->id], ui = rpo[u->id];
            if (meet(hi, ui) != hi) {
                fill_block.assign(vs.size(), entry);
                return;
            }
            ++stamp;
            seen[hi] = stamp;
            work.assign(1, hi);
            if (ui != hi) seen[ui] = stamp, work.push_back(ui);
            while (!work.empty()) {
                i32 x = take_back(work);
                i32& o = outer[x];
                if (o < 0 || hi < o) o = hi;
                if (x == hi) continue;
                for (Block* p : order[x]->preds) {
                    i32 pi = rpo[p->id];
                    if (pi >= 0 && seen[pi] != stamp)
                        seen[pi] = stamp, work.push_back(pi);
                }
            }
        }
        Vec<i32> d(vs.size(), -1);
        const i32* so = slot_of.data();
        for (usize i = 0; i < order.size(); ++i)
            for (Inst* x : order[i]->insts)
                for (Inst* o : x->ops)
                    if (i32 k = so[o->id]; k >= 0) {
                        i32& dk = d[k];
                        dk = dk < 0 ? i32(i) : meet(dk, i32(i));
                    }
        for (usize k = 0; k < vs.size(); ++k) {
            i32 dk = d[k];
            if (dk < 0) continue;
            while (dk != 0 && outer[dk] >= 0) dk = idom[outer[dk]];
            fill_block[k] = order[dk];
        }
    }

    void pin_locals_after_setjmp() {
        if (setjmps_.empty()) return;
        f_->calls_setjmp = true;
        UnorderedSet<const Block*> after;
        Vec<const Block*> work;
        for (const Inst* call : setjmps_) work.push_back(call->block);
        while (!work.empty()) {
            const Block* b = take_back(work);
            for (const Block* s : b->succs)
                if (after.insert(s).second) work.push_back(s);
        }
        UnorderedSet<const Inst*> pinned(setjmp_marks_.begin(), setjmp_marks_.end());
        setjmp_marks_.clear();
        for (const Block* b : f_->blocks) {
            bool later = after.contains(b);
            for (const Inst* i : b->insts) {
                for (usize k = 0; k < i->ops.size(); ++k)
                    if (i->ops[k]->op == Op::Alloca
                        && !(k == 0 && (i->op == Op::Load || (i->op == Op::Store && !later))))
                        pinned.insert(i->ops[k]);
                later = later || (i->op == Op::Call && contains(setjmps_, i));
            }
        }
        Vec<Inst*> locals;
        for (Inst* i : entry_->insts)
            if (pinned.contains(i)) locals.push_back(i);
        for (Inst* call : setjmps_) {
            const Vec<Inst*>& insts = call->block->insts;
            auto at = usize(find(insts, call) - insts.begin()) + 1;
            for (usize k = 0; k < locals.size(); k += 6) {
                Inst* bar = f_->new_inst(Op::Syscall, Ty::I64);
                bar->imm = asm_imm(AsmOp::Barrier);
                bar->ops.assign(
                    locals.begin() + k,
                    locals.begin() + (std::min(k + 6, locals.size()))
                );
                call->block->insert_at(at++, bar);
            }
        }
        setjmps_.clear();
    }

    void stmt(Stmt* s) {
        if (stack_low()) stack_overflow(src_ ? src_->loc : s->loc);
        if (dbg_) [[unlikely]] mark_line(s->loc.line);
        if (ub_ && s->kind != StmtKind::Decl) [[unlikely]]
            ub_stmt_loc_ = s->loc;
        if (s->likely < 0 && !case_marks_.empty() && case_marks_.back().head == cur_) [[unlikely]]
            case_marks_.back().cold = true;
        if (terminated() && s->kind != StmtKind::Case && s->kind != StmtKind::Label) {
            set_block(new_block());
        }
        switch (s->kind) {
            case StmtKind::Block:
                for (Stmt* c : s->clist()) stmt(c);
                break;
            case StmtKind::Empty: break;
#if FTLC_CUDA
            case StmtKind::Expr: {
                const auto outer = landings_.end() - s->tries_left;
                const Vec<Block*> left(outer, landings_.end());
                landings_.erase(outer, landings_.end());
                value(s->expr);
                landings_.insert(landings_.end(), left.begin(), left.end());
                break;
            }
#else
            case StmtKind::Expr: value(s->expr); break;
#endif
            case StmtKind::Decl: decl(s); break;
            case StmtKind::If: {
                Block* t = new_block();
                Block* e = s->els ? new_block() : nullptr;
                Block* join = new_block();
                cond(s->expr, t, e ? e : join);
                int hint = expected_branch_direction(s->expr);
                if (s->body->likely) hint = s->body->likely;
                if (s->els && s->els->likely) hint = -s->els->likely;
                usize first = f_->blocks.size();
                set_block(t);
                stmt(s->body);
                br(join);
                if (hint < 0) mark_cold(t, first);
                if (e) {
                    first = f_->blocks.size();
                    set_block(e);
                    stmt(s->els);
                    br(join);
                    if (hint > 0) mark_cold(e, first);
                }
                set_block(join);
                break;
            }
            case StmtKind::While: loop(s->unroll, s->expr, nullptr, s->body, false); break;
            case StmtKind::For:
                if (s->init) stmt(s->init);
                loop(s->unroll, s->expr, s->step, s->body, false);
                break;
            case StmtKind::DoWhile: loop(s->unroll, s->expr, nullptr, s->body, true); break;
            case StmtKind::Return:
                if (s->expr && s->expr->ty->kind != TypeKind::Void && f_->ret_ty != Ty::None) {
                    Inst* v = value(s->expr);
                    if (ub_ && s->expr->ty->kind == TypeKind::Ptr && san(SanReturnsNonnull)
                        && (nonnull_of(src_) >> 63)) [[unlikely]]
                        ub_check(emit(Op::Eq, Ty::I32, {v, iconst(0, ptr_ty)}), UbNonnullRet, s->expr->loc, nullptr,
                                 nullptr, nullptr);
                    if (f_->ret_ty == Ty::F32) v = to_f32(v);
                    emit(Op::Ret, Ty::None, {v});
                } else {
                    if (s->expr) value(s->expr);
                    ret_default();
                }
                break;
            case StmtKind::Break:
                if (jump_scopes_.empty()) fatal(s->loc, "internal: break outside loop or switch");
                br(jump_scopes_.back().brk);
                break;
            case StmtKind::Continue: {
                auto it = std::find_if(jump_scopes_.rbegin(), jump_scopes_.rend(), [](const JumpScope& l) { return l.cont; });
                if (it == jump_scopes_.rend()) fatal(s->loc, "internal: continue outside loop");
                br(it->cont);
                break;
            }
            case StmtKind::Switch: switch_stmt(s); break;
            case StmtKind::Case: {
                Block* b = case_blocks_.at(s);
                br(b);
                set_block(b);
                case_marks_.push_back({s, b, f_->blocks.size(), s->likely < 0});
                break;
            }
            case StmtKind::Try: try_stmt(s); break;
            case StmtKind::Goto:
                saw_goto_ = true;
                if (s->expr) {
                    computed_goto(s);
                    break;
                }
                label_uses_.push_back({s->label, s->loc});
                br(label_block(s->label));
                break;
            case StmtKind::Label: {
                labels_defined_.insert(s->label);
                Block* b = label_block(s->label);
                br(b);
                set_block(b);
                break;
            }
        }
    }
    struct Dispatch {
        const Var* table;
        Block* block;
        Inst* slot;
    };
    Vec<Dispatch> dispatches_;
    void computed_goto(Stmt* s) {
        Inst* v = value(s->expr);
        const auto& ls = src_->rare.get().label_addrs;
        if (ls.empty()) fatal(s->loc, "computed goto in a function without label addresses");
        Inst* k = const_table_index(v);
        const Var* table = k ? prog_.globals[v->ops[0]->ops[0]->imm] : nullptr;
        if (!k) k = v;
        auto it = find(dispatches_, table, &Dispatch::table);
        if (it == dispatches_.end()) {
            for (u32 l : ls) label_uses_.push_back({l, s->loc});
            Block* from = cur_;
            Dispatch d{table, new_block(), new_alloca(8, 8)};
            set_block(d.block);
            Inst* x = load(Types::long_type, d.slot);
            Block* dflt = label_block(ls[0]);
            Vec<SwitchCase> cases;
            const Vec<u8>* image = table ? &sh_.mod.globals[table->id].data : nullptr;
            for (usize i = 0; table ? i * target_ptr_size < image->size() : i < ls.size(); ++i) {
                u64 l = table ? 0 : i + 1;
                if (table) std::memcpy(&l, image->data() + i * target_ptr_size, target_ptr_size);
                u64 key = table ? i : l;
                cases.push_back({key, key, l >= 1 && l <= ls.size() ? label_block(ls[l - 1]) : dflt});
            }
            switch_term(x, cases, dflt);
            set_block(from);
            it = dispatches_.insert(dispatches_.end(), d);
        }
        store(Types::long_type, it->slot, k);
        br(it->block);
    }
    Inst* const_table_index(Inst* v) {
        if (v->op != Op::Load || v->mem != ptr_mem_ty || v->ops[0]->op != Op::Add) return nullptr;
        Inst* g = v->ops[0]->ops[0];
        Inst* m = v->ops[0]->ops[1];
        if (g->op != Op::GlobalAddr || m->op != Op::Mul || !m->ops[1]->is_const(target_ptr_size))
            return nullptr;
        const Var* gv = prog_.globals[g->imm];
        usize bytes = sh_.mod.globals[g->imm].data.size();
        if (!gv->const_image || !gv->crelocs().empty() || bytes % target_ptr_size || bytes > 1024 * target_ptr_size)
            return nullptr;
        return m->ops[0];
    }
    UnorderedMap<i64, Block*> labels_;
    UnorderedSet<i64> labels_defined_;
    Vec<Pair<i64, SrcLoc>> label_uses_;
    Block* label_block(i64 sym) {
        Block*& b = labels_[sym];
        if (!b) b = new_block();
        return b;
    }

    void loop_cond(Expr* c, Block* t, Block* f) {
        bool was = in_loop_cond_;
        in_loop_cond_ = true;
        cond(c, t, f);
        in_loop_cond_ = was;
    }
    void loop(u8 unroll, Expr* c, Expr* step, Stmt* body, bool is_do) {
        Block* body_b = new_block();
        Block* latch = new_block();
        Block* exit = new_block();
#if FTLC_CUDA
        Block* top = nullptr;
        if (c && !is_do) {
            if (Cuda::device()) br(top = new_block()), set_block(top);
            const usize rest = f_->blocks.size();
            loop_cond(c, body_b, exit);
            if (top && !polls(rest)) top = nullptr;
        } else br(body_b);
#else
        if (c && !is_do) loop_cond(c, body_b, exit);
        else br(body_b);
#endif
        jump_scopes_.push_back({exit, latch});
        int hint = body->likely ? body->likely : c && !is_do ? expected_branch_direction(c) : 0;
        usize first = f_->blocks.size();
        set_block(body_b);
        stmt(body);
        br(latch);
        if (hint < 0) mark_cold(body_b, first), latch->cold = true;
        jump_scopes_.pop_back();
        set_block(latch);
        if (step) {
            if (dbg_) [[unlikely]] mark_line(step->loc.line);
            value(step);
        }
#if FTLC_CUDA
        if (top) br(top);
        else if (c) loop_cond(c, body_b, exit);
#else
        if (c) loop_cond(c, body_b, exit);
#endif
        else br(body_b);
        if (Inst* t = cur_->terminator(); unroll && t && t->op == Op::CondBr) set_imm(t, unroll);
        set_block(exit);
    }

    struct SwitchCase {
        u64 lo, hi;
        Block* b;
    };
    void switch_term(Inst* v, const Vec<SwitchCase>& cases, Block* dflt) {
        Inst* t = emit(Op::Switch, Ty::None, {v});
        t->imm = i64(f_->switches.size());
        ThinVec<IR::SwitchCase>& table = f_->switch_cases;
        auto begin = u32(table.size());
        link(cur_, dflt);
        for (const SwitchCase& c : cases) {
            usize k = cur_->succs.size();
            if (c.b->preds.empty() || c.b->preds.back() != cur_) link(cur_, c.b);
            else
                while (cur_->succs[--k] != c.b) {}
            table.push_back({c.lo, c.hi, u32(k)});
        }
        f_->switches.push_back({begin, u32(table.size()), false, ~0u});
    }
    struct CaseHints {
        Block* hot = nullptr;
        bool many = false;
        Vec<const Block*> rare;
        void add(Block* b, int l) {
            if (l < 0) rare.push_back(b);
            else if (hot && hot != b) many = true;
            else hot = b;
        }
    };
    void case_reps(Stmt* s, Block*& pending, UnorderedMap<Stmt*, Block*>& rep, CaseHints& h) {
        if (pending && s->likely > 0 && s->kind != StmtKind::Case) h.add(pending, 1);
        if (s->kind == StmtKind::Case) {
            if (!pending) pending = case_blocks_.at(s);
            if (s->likely) h.add(pending, s->likely);
            rep[s] = pending;
        } else if (s->kind == StmtKind::Block) {
            for (Stmt* c : s->clist()) case_reps(c, pending, rep, h);
        } else if (s->kind != StmtKind::Empty) {
            pending = nullptr;
        }
    }

    void switch_stmt(Stmt* s) {
        Inst* v = value(s->expr);
        Block* exit = new_block();
        Block* dflt = exit;
        for (Stmt* c : s->clist()) {
            Block* b = new_block();
            case_blocks_[c] = b;
            if (c->is_default) dflt = b;
        }
        UnorderedMap<Stmt*, Block*> rep;
        Block* pending = nullptr;
        CaseHints hints;
        case_reps(s->body, pending, rep, hints);
        auto target = [&](Stmt* c) {
            auto it = rep.find(c);
            return it != rep.end() ? it->second : case_blocks_[c];
        };
        Vec<SwitchCase> cases;
        u64 mask = v->ty == Ty::I64 ? ~0ull : 0xffffffffull;
        for (Stmt* c : s->clist()) {
            if (c->is_default) continue;
            u64 lo = u64(c->case_value) & mask, hi = u64(c->case_hi()) & mask;
            if (lo > hi) {
                cases.push_back({lo, mask, target(c)});
                lo = 0;
            }
            cases.push_back({lo, hi, target(c)});
        }
        std::ranges::stable_sort(cases, {}, &SwitchCase::lo);
        i64 key = 0;
        bool rare = false, known = expected_key(s->expr, key, rare);
        if (known && !rare) {
            u64 k = u64(key) & mask;
            Block* b = dflt;
            for (const SwitchCase& c : cases)
                if (k >= c.lo && k <= c.hi) b = c.b;
            if (hints.hot && hints.hot != b) hints.many = true;
            hints.hot = b;
        }
        if (Block* b = hints.hot; b && !hints.many && b != dflt && !contains(hints.rare, b)) {
            b->likely_case = true;
            std::atomic_ref<bool>(sh_.mod.switch_hints).store(true, std::memory_order_relaxed);
        }
        switch_term(v, cases, dflt);
        set_block(new_block());
        jump_scopes_.push_back({exit, nullptr});
        usize marks = case_marks_.size();
        stmt(s->body);
        jump_scopes_.pop_back();
        br(exit);
        mark_cold_cases(known ? &key : nullptr, rare, case_marks_.data() + marks, case_marks_.size() - marks);
        case_marks_.resize(marks);
        set_block(exit);
    }
    struct CaseMark {
        Stmt* c;
        Block* head;
        usize first;
        bool cold;
    };
    Vec<CaseMark> case_marks_;
    void mark_cold_cases(const i64* key, bool rare, CaseMark* ms, usize n) {
        if (key) {
            auto hit = [&](const Stmt* c) { return !c->is_default && *key >= c->case_value && *key <= c->case_hi(); };
            bool any = std::any_of(ms, ms + n, [&](const CaseMark& m) { return hit(m.c); });
            for (usize i = 0; i < n; ++i) {
                const Stmt* c = ms[i].c;
                ms[i].cold |= rare ? hit(c) && c->case_value == c->case_hi() : c->is_default ? any : !hit(c);
            }
        }
        if (std::none_of(ms, ms + n, [](const CaseMark& m) { return m.cold; })) return;
        auto end = [&](usize i) { return i + 1 < n ? ms[i + 1].first : f_->blocks.size(); };
        for (usize i = n - 1; i-- > 0;)
            if (end(i) == ms[i].first && !ms[i + 1].cold) ms[i].cold = false;
        for (usize i = 0; i + 1 < n; ++i)
            if (end(i) == ms[i].first && !ms[i].cold) ms[i + 1].cold = false;
        for (usize i = 0; i < n; ++i)
            if (ms[i].cold) {
                ms[i].head->cold = true;
                for (usize b = ms[i].first; b < end(i); ++b) f_->blocks[b]->cold = true;
            }
    }

    void decl(Stmt* s) {
        Var* v = s->var;
        Expr* e = s->expr;
        Inst* slot = var_slot(v);
        if (usize(v->id) < decl_lowered_.size()) decl_lowered_[v->id] = 1;
        if (!e) {
            if (v->ty->needs_zero_init()) {
                zero_owning(slot, v->ty);
            } else if (opts_.lifetime_marks && slot && slot->op == Op::Alloca && !jump_scopes_.empty()
                       && !barrier_access(v->ty)) {
                Ty vt = value_ty(v->ty);
                TypeKind k = v->ty->kind;
                if (vt != Ty::None && k != TypeKind::Array && k != TypeKind::Struct && !v->ty->is_string()
                    && !v->ty->is_vector()) {
                    Inst* z = iconst(0, vt);
                    store(v->ty, slot, z);
                    cur_->insts.back()->lifetime = true;
                }
            }
            return;
        }
        if (e->kind == ExprKind::InitList) {
            if (!whole_elements(v->ty, e) && (v->ty->needs_zero_init() || !zero_padding(slot, v->ty, e)))
#if FTLC_CUDA
                zero_object(slot, v->ty);
#else
                zero_fill(slot, v->ty->size);
#endif
            init_list(slot, v->ty, e);
            return;
        }
        if (e->kind == ExprKind::Str && v->ty->kind == TypeKind::Array) {
#if FTLC_CUDA
            zero_object(slot, v->ty);
#else
            zero_fill(slot, v->ty->size);
#endif
            store_string(slot, e->ival, v->ty->size);
            return;
        }
        if (v->ty->needs_zero_init()) zero_owning(slot, v->ty);
        value(e);
    }

    Vec<Block*> landings_;
    Block* fn_landing_ = nullptr;
    bool handlers() const { return prog_.has_handlers || !prog_.uncaught; }
    Inst* exc_flag_addr() { return global_addr(prog_.exc_active->id); }
    Block* landing() {
        if (!landings_.empty()) return landings_.back();
        if (!fn_landing_) {
            Block* saved = cur_;
            fn_landing_ = new_block();
            set_block(fn_landing_);
            if ((is_main(src_) || src_->strict_noexcept)
                && prog_.uncaught) {
                emit(Op::Call, Ty::None)->callee = func_of(prog_.uncaught);
            }
            ret_default();
            set_block(saved);
        }
        return fn_landing_;
    }
    static bool cleanup_tests_pending_exception(const Expr* e) {
        if (!e) return false;
        if (e->kind == ExprKind::Call) {
            if (e->fn->may_throw || e->fn->exc_checks) return true;
        } else if (cleanup_tests_pending_exception(e->third()) || cleanup_tests_pending_exception(e->b)) {
            return true;
        }
        if (cleanup_tests_pending_exception(e->a)) return true;
        for (const Expr* a : e->cargs())
            if (cleanup_tests_pending_exception(a)) return true;
        return false;
    }
    void unwind(Expr* cleanup) {
        bool park = prog_.exc_parked && cleanup_tests_pending_exception(cleanup);
        Inst* parked = nullptr;
        Inst* obj_addr = nullptr;
        Inst* type_addr = nullptr;
        Inst* obj = nullptr;
        Inst* type = nullptr;
        if (park && prog_.exc_obj && prog_.exc_type) {
            obj_addr = global_addr(prog_.exc_obj->id);
            type_addr = global_addr(prog_.exc_type->id);
            obj = load(prog_.exc_obj->ty, obj_addr);
            type = load(prog_.exc_type->ty, type_addr);
        }
        if (park) {
            store(Types::int_type, exc_flag_addr(), iconst(0, Ty::I32));
            parked = global_addr(prog_.exc_parked->id);
            store(
                Types::int_type, parked, emit(Op::Add, Ty::I32, {load(Types::int_type, parked), iconst(1, Ty::I32)})
            );
        }
        value(cleanup);
        if (!park) return;
        store(Types::int_type, parked, emit(Op::Sub, Ty::I32, {load(Types::int_type, parked), iconst(1, Ty::I32)}));
        if (prog_.uncaught) {
            Block* second = new_block();
            Block* cont = new_block();
            cond_br(emit(Op::Ne, Ty::I32, {load(Types::int_type, exc_flag_addr()), iconst(0, Ty::I32)}), second, cont);
            set_block(second);
            emit(Op::Call, Ty::None)->callee = func_of(prog_.uncaught);
            br(cont);
            set_block(cont);
        }
        if (obj) {
            store(prog_.exc_obj->ty, obj_addr, obj);
            store(prog_.exc_type->ty, type_addr, type);
        }
        store(Types::int_type, exc_flag_addr(), iconst(1, Ty::I32));
    }
    void exc_check(Expr* cleanup, bool always = false) {
#if FTLC_CUDA
        if (Cuda::device()) return;
#endif
        Block* l = new_block();
        Block* cont = new_block();
        if (always) {
            br(l);
        } else {
            Inst* flag = load(Types::int_type, exc_flag_addr());
            cond_br(emit(Op::Ne, Ty::I32, {flag, iconst(0, Ty::I32)}), l, cont);
        }
        set_block(l);
        bool terminate = landings_.empty() && src_->strict_noexcept && prog_.uncaught;
        if (cleanup->kind != ExprKind::Int && !terminate) unwind(cleanup);
        br(landing());
        set_block(cont);
    }
    void try_stmt(Stmt* s) {
        Block* handler = new_block();
        Block* after = new_block();
        landings_.push_back(handler);
        stmt(s->body);
        landings_.pop_back();
        br(after);
        set_block(handler);
        handler->in_handler = true;
        for (Stmt* h : s->clist()) {
            Block* match = new_block();
            Block* next = new_block();
            match->in_handler = next->in_handler = true;
            usize first = f_->blocks.size();
            if (h->expr) cond(h->expr, match, next);
            else br(match);
            set_block(match);
            store(Types::int_type, exc_flag_addr(), iconst(0, Ty::I32));
            if (h->init) stmt(h->init);
            stmt(h->body);
            for (usize k = first; k < f_->blocks.size(); ++k) f_->blocks[k]->in_handler = true;
            br(after);
            set_block(next);
        }
        if (Expr* cleanup = s->try_cleanup(); cleanup && cleanup->kind != ExprKind::Int) unwind(cleanup);
        br(landing());
        set_block(after);
    }

    bool zero_padding(Inst* addr, const Type* ty, const Expr* list) {
        if (!ty->fields_are_members() || !ty->sd->bases.empty() || ty->sd->fields.empty()
            || list->cargs().size() != ty->sd->fields.size())
            return false;
        u32 end = 0;
        for (usize i = 0; i < list->cargs().size(); ++i) {
            const Field& fl = ty->sd->fields[i];
            ExprKind k = list->cargs()[i]->kind;
            if (fl.bit_width || fl.ty->kind == TypeKind::Array || k == ExprKind::InitList || k == ExprKind::Desig
                || fl.offset < end)
                return false;
            end = u32(fl.offset + fl.ty->size);
        }
        end = 0;
        for (const Field& fl : ty->sd->fields) {
            if (u32(fl.offset) > end) zero_fill(offset(addr, end), u32(fl.offset) - end);
            end = u32(fl.offset + fl.ty->size);
        }
        if (ty->size > end) zero_fill(offset(addr, end), ty->size - end);
        return true;
    }
    static bool whole_elements(const Type* ty, const Expr* list) {
        if (ty->kind != TypeKind::Array || ty->count <= 0 || list->cargs().size() != usize(ty->count))
            return false;
        for (const Expr* a : list->cargs())
            if (!a || a->kind == ExprKind::InitList || a->kind == ExprKind::Desig || a->ty->kind == TypeKind::Array)
                return false;
        return true;
    }
    void zero_fill(Inst* addr, u32 size) {
        if (size > 4096 && prog_.memset) {
            emit(Op::Call, Ty::None, {addr, iconst(0, Ty::I32), iconst(size, Ty::I64)})->callee = func_of(prog_.memset);
            return;
        }
        u32 o = 0;
        Inst* z = nullptr;
#if FTLC_CUDA
        if (Cuda::device()) return device_fill(addr, size);
#endif
        for (; o + 8 <= size; o += 8) {
            if (!z) z = iconst(0, Ty::I64);
            store(Types::long_type, offset(addr, o), z);
        }
        if (o + 4 <= size) store_imm(Types::int_type, addr, o, 0), o += 4;
        if (o + 2 <= size) store_imm(Types::short_type, addr, o, 0), o += 2;
        if (o < size) store_imm(Types::char_type, addr, o, 0);
    }

    void zero_owning(Inst* addr, const Type* t) {
#if FTLC_CUDA
        if (!t->zero_parts()) return zero_object(addr, t);
#else
        if (!t->zero_parts()) return zero_fill(addr, t->size);
#endif
        for (const BaseSpec& b : t->sd->bases)
            if (b.ty->needs_zero_init()) zero_owning(offset(addr, b.offset), b.ty);
        for (const Field& f : t->sd->fields)
            if (f.ty->needs_zero_init()) {
#if FTLC_CUDA
                if (f.variant) zero_object(offset(addr, f.offset), f.ty);
#else
                if (f.variant) zero_fill(offset(addr, f.offset), f.ty->size);
#endif
                else zero_owning(offset(addr, f.offset), f.ty);
            }
    }

    static Type* bit_unit(Type* t) {
        if (t->bitw) switch (t->kind) {
                case TypeKind::Char: return Types::char_type;
                case TypeKind::UChar: return Types::uchar_type;
                case TypeKind::Short: return Types::short_type;
                case TypeKind::UShort: return Types::ushort_type;
                case TypeKind::Int: return Types::int_type;
                case TypeKind::UInt: return Types::uint_type;
                case TypeKind::Long: return Types::long_type;
                case TypeKind::ULong: return Types::ulong_type;
                default: break;
            }
        return t->kind == TypeKind::Bool ? Types::uchar_type : t;
    }
    Inst* bit_extract(Inst* unit, const Expr* m, int off) {
        Ty t = unit->ty;
        int W = t == Ty::I64 ? 64 : 32;
        int w = m->bit_width;
        bool uns = m->ty->bit_unsigned();
        Inst* r;
        if (uns) {
            r = off ? emit(Op::Shr, t, {unit, iconst(off, t)}) : unit;
            if (w < W) r = emit(Op::And, t, {r, iconst(i64((1ULL << w) - 1), t)});
        } else {
            Inst* v = W - off - w ? emit(Op::Shl, t, {unit, iconst(W - off - w, t)}) : unit;
            r = W - w ? emit(Op::Sar, t, {v, iconst(W - w, t)}) : v;
        }
        if (t == Ty::I32 && value_ty(m->ty) == Ty::I64) r = emit(uns ? Op::ZExt : Op::SExt, Ty::I64, {r});
        return r;
    }
    static u32 bit_room(const Expr* m) {
        u32 n = bit_unit(m->ty)->size;
        if (!m->a || !m->a->ty->is_struct() || m->ival < 0) return n;
        u64 end = m->a->ty->size;
        return u64(m->ival) < end && end - u64(m->ival) < n ? u32(end - m->ival) : n;
    }
    static Type* bit_part(const Expr* m, u32 room) {
        const Type* u = bit_unit(m->ty);
        int w = m->bit_width, off = m->bit_offset;
        if (u->size > 4 || room < u->size || u32(w) >= u->size * 8 || (w != 8 && w != 16) || off % w)
            return nullptr;
        if (m->ty->vol || m->ty->atomic || u->vol || u->atomic || m->ty->kind == TypeKind::Bool) return nullptr;
        bool uns = m->ty->bit_unsigned();
        return w == 8 ? (uns ? Types::uchar_type : Types::schar_type) : (uns ? Types::ushort_type : Types::short_type);
    }
    struct BitSpan {
        u32 lo, hi, room;
    };
    static BitSpan bit_span(const Expr* m) { return bit_span(m->a ? m->a->ty : nullptr, m->ival, m, bit_room(m)); }
    static BitSpan bit_span(const Type* agg, i64 at, const Expr* m, u32 room) {
        BitSpan own{u32(m->bit_offset / 8),
                    std::min<u32>(room, u32((m->bit_offset + m->bit_width + 7) / 8)), room};
        if (!agg || !agg->is_struct() || !agg->sd || at < 0) return own;
        const StructDef* sd = agg->sd;
        if (sd->is_union) return {0, room, room};
        u64 lo = u64(at), hi = lo + room;
        auto overlaps = [&](u64 off, u64 size) { return off < hi && lo < off + size; };
        if (!sd->pod_layout && sd->dsize && hi > sd->dsize) return own;
        for (const BaseSpec& b : sd->bases)
            if (b.is_virtual || overlaps(b.offset, b.ty->size)) return own;
        bool self = false;
        u8 g_lo = 255, g_hi = 0;
        for (const Field& f : sd->fields) {
            if (f.zero_size) continue;
            if (f.bit_width && !f.in_union) {
                self |= f.offset == lo && f.bit_offset == m->bit_offset && f.bit_width == m->bit_width;
                if (overlaps(f.offset + f.bit_offset / 8, (f.bit_offset % 8 + f.bit_width + 7) / 8))
                    g_lo = std::min(g_lo, f.bit_group), g_hi = max(g_hi, f.bit_group);
                continue;
            }
            if (overlaps(f.offset, f.ty->size)) return own;
        }
        return self && g_lo == g_hi ? BitSpan{0, room, room} : own;
    }
    struct BitWord {
        const Type* u;
        Inst* addr;
        int off;
        BitSpan s;
        bool vol;
    };
    BitWord bit_word(const Expr* m, Inst* addr, BitSpan s) {
        const Type* u = bit_unit(m->ty);
        u32 n = s.hi - s.lo;
        bool vol = m->ty->vol || (m->a && vol_lvalue(m));
        if (s.lo == 0 && s.hi >= u->size) return {u, addr, m->bit_offset, {0, u->size, s.room}, vol};
        if (n == 1 || n == 2 || n == 4)
#if FTLC_CUDA
            return {word_type(n), bit_at(addr, s.lo, n), m->bit_offset - 8 * static_cast<int>(s.lo), {0, n, n}, vol};
#else
            return {word_type(n), offset(addr, s.lo), m->bit_offset - 8 * int(s.lo), {0, n, n}, vol};
#endif
        return {u, addr, m->bit_offset, s, vol};
    }
    u8 bit_tbaa(const Expr* m, const BitWord& w) const { return w.u == bit_unit(m->ty) ? tbaa_of(m, w.u) : TbaaAny; }
    Inst* bit_read(const Expr* m, Inst* addr) {
        BitSpan s = bit_span(m);
        if (Type* part = bit_part(m, s.room))
#if FTLC_CUDA
            return load(part, bit_at(addr, m->bit_offset / 8, part->size), tbaa_of(m, bit_unit(m->ty)),
                        m->a && vol_lvalue(m));
#else
            return load(part, offset(addr, m->bit_offset / 8), tbaa_of(m, bit_unit(m->ty)), m->a && vol_lvalue(m));
#endif
        BitWord w = bit_word(m, addr, s);
        return bit_extract(bit_load(m, w), m, w.off);
    }
#if FTLC_CUDA
    static u32 bit_piece(u32 off, u32 hi) {
        u32 p = 4;
        while (hi - off < p || (!machine.any_alignment && off % p)) p /= 2;
        return p;
    }
#endif
    Inst* bit_load(const Expr* m, const BitWord& w) {
        if (w.s.lo == 0 && w.s.hi >= w.u->size) return load(w.u, w.addr, bit_tbaa(m, w), w.vol);
        Ty t = value_ty(w.u);
        Inst* r = nullptr;
#if FTLC_CUDA
        for (u32 off = w.s.lo, p; off < w.s.hi; off += p) {
            p = bit_piece(off, w.s.hi);
            Inst* x = load(word_type(p), bit_at(w.addr, off, p), TbaaAny, w.vol);
#else
        for (u32 off = w.s.lo, p = 4; p; p /= 2) {
            if (w.s.hi - off < p) continue;
            Inst* x = load(word_type(p), offset(w.addr, off), TbaaAny, w.vol);
#endif
            if (t == Ty::I64) x = emit(Op::ZExt, Ty::I64, {x});
            if (off) x = emit(Op::Shl, t, {x, iconst(8 * off, t)});
            r = r ? emit(Op::Or, t, {r, x}) : x;
#if !FTLC_CUDA
            off += p;
#endif
        }
        return r;
    }
    Inst* bit_store(const Expr* m, Inst* addr, Inst* v) { return bit_store(m, addr, v, bit_span(m)); }
    Inst* bit_store(const Expr* m, Inst* addr, Inst* v, BitSpan s) {
        u64 mask = m->bit_width >= 64 ? ~0ULL : ((1ULL << m->bit_width) - 1);
        if (Type* part = bit_part(m, s.room)) {
            Inst* nv = narrow(v, part);
#if FTLC_CUDA
            store(part, bit_at(addr, m->bit_offset / 8, part->size), nv, tbaa_of(m, bit_unit(m->ty)),
                  m->a && vol_lvalue(m));
#else
            store(part, offset(addr, m->bit_offset / 8), nv, tbaa_of(m, bit_unit(m->ty)), m->a && vol_lvalue(m));
#endif
            return nv;
        }
        BitWord w = bit_word(m, addr, s);
        Ty t = value_ty(w.u);
        if (v->ty == Ty::I64 && t == Ty::I32) v = emit(Op::Trunc, Ty::I32, {v});
        Inst* old = bit_load(m, w);
        Inst* keep = emit(Op::And, t, {old, iconst(i64(~(mask << w.off)), t)});
        Inst* bits = emit(Op::And, t, {v, iconst(i64(mask), t)});
        if (w.off) bits = emit(Op::Shl, t, {bits, iconst(w.off, t)});
        Inst* nu = narrow(emit(Op::Or, t, {keep, bits}), w.u);
        if (w.s.lo == 0 && w.s.hi >= w.u->size) {
            store(w.u, w.addr, nu, bit_tbaa(m, w), w.vol);
        } else {
#if FTLC_CUDA
            for (u32 off = w.s.lo, p; off < w.s.hi; off += p) {
                p = bit_piece(off, w.s.hi);
#else
            for (u32 off = w.s.lo, p = 4; p; p /= 2) {
                if (w.s.hi - off < p) continue;
#endif
                Inst* x = off ? emit(Op::Shr, t, {nu, iconst(8 * off, t)}) : nu;
                if (x->ty == Ty::I64) x = emit(Op::Trunc, Ty::I32, {x});
#if FTLC_CUDA
                store(word_type(p), bit_at(w.addr, off, p), narrow(x, word_type(p)), TbaaAny, w.vol);
#else
                store(word_type(p), offset(w.addr, off), narrow(x, word_type(p)), TbaaAny, w.vol);
                off += p;
#endif
            }
        }
        return bit_extract(nu, m, w.off);
    }
    void init_list(Inst* base, Type* ty, Expr* list) {
#if FTLC_CUDA
        const u32 align = !machine.any_alignment ? align_at(base, ty) : 0;
#endif
        for (usize i = 0; i < list->cargs().size(); ++i) {
            Type* et;
            i64 off;
            if (ty->kind == TypeKind::Array) {
                et = ty->base;
                off = i64(i) * et->size;
            } else {
                et = ty->sd->fields[i].ty;
                off = ty->sd->fields[i].offset;
            }
            Expr* a = list->cargs()[i];
            Inst* addr = offset(base, off);
#if FTLC_CUDA
            if (align) [[unlikely]] limit_align(addr, et->bitw ? bit_unit(et) : et, align_after(align, off));
#endif
            if (ty->is_struct() && ty->sd->fields[i].bit_width) {
                if (a->kind == ExprKind::InitList) continue;
                Expr m;
                m.kind = ExprKind::Member;
                m.ty = et;
                m.bit_width = ty->sd->fields[i].bit_width;
                m.bit_offset = ty->sd->fields[i].bit_offset;
                u32 room = u32(std::min<u64>(bit_unit(et)->size, u64(ty->size - off)));
                bit_store(&m, addr, value(a), bit_span(ty, off, &m, room));
                continue;
            }
            if (a->kind == ExprKind::InitList) {
                init_list(addr, et, a);
            } else if (a->kind == ExprKind::Str && et->kind == TypeKind::Array) {
                store_string(addr, a->ival, et->size);
            } else if (et->is_class()) {
                copy(addr, value(a), et);
            } else {
                store(et, addr, value(a));
            }
        }
    }

    Inst* offset(Inst* base, i64 off) {
        if (off == 0) return base;
        return emit(Op::Add, Ty::I64, {base, iconst(off, Ty::I64)});
    }
    void asm_barrier(InitList<Inst*> addrs) {
        Inst* bar = emit(Op::Syscall, Ty::I64, addrs);
        bar->imm = asm_imm(AsmOp::Barrier);
    }
    Inst* copy(Inst* dst, Inst* src, const Type* t, u32 bytes = 0) {
        if (!bytes) bytes = t->size;
        if (t->empty_class() || !bytes) return nullptr;
#if FTLC_CUDA
        if (Cuda::device()) [[unlikely]] return copy_on_device(dst, src, t, bytes);
#endif
        Inst* m = emit(Op::MemCopy, Ty::None, {dst, src});
        m->imm = bytes;
        u64 isa = f_ && f_->low_isa ? f_->low_isa : target_isa_bits;
        if (f_ && f_->is_runtime)
            for (const auto& [g, low] : prog_.fn_low_isa) isa &= low;
        m->set_align(vector_object_align(t, isa));
        return m;
    }

    Inst* vector_builtin(Expr* e) {
        if (!e->fn->runtime) return nullptr;
        StringView n = interner().name(e->fn->name);
        if (n.size() < 15 || n[0] != '_' || (n[14] != 'v' && n[14] != 'y' && n[14] != 'z')
            || !n.starts_with("__builtin_ftl_"))
            return nullptr;
        auto constant = [&](Expr* a) {
            Inst* c = value(a);
            if (!c->is_const())
                fatal(e->loc, "the intrinsic's immediate argument (a predicate, shift, selector or scale) must be an "
                              "integer constant");
            return c->imm;
        };
        if constexpr (!target_has_x86_vector_ops) {
            if (((n == "__builtin_ftl_vop" || n == "__builtin_ftl_vop3") && !target_has_neon) || n == "__builtin_ftl_vopk"
                || n == "__builtin_ftl_vmload" || n == "__builtin_ftl_vmstore" || n == "__builtin_ftl_vmaskload"
                || n == "__builtin_ftl_vmaskstore" || (n == "__builtin_ftl_vtoint" && !target_has_neon) || n == "__builtin_ftl_vgop"
                || n == "__builtin_ftl_vtest"
                || n == "__builtin_ftl_vstr")
                fatal(e->loc, "'{}': x86 vector intrinsics are not available on {}", n,
                      target_name());
        }
        auto vload_t = [&](Inst* p, Ty t) {
            Inst* l = emit(Op::Load, t, {p});
            l->mem = t;
            return l;
        };
        auto vload = [&](Inst* p, bool wide = false, bool zmm = false) {
            return vload_t(p, zmm ? Ty::V512 : wide ? Ty::V256 : Ty::V128);
        };
        auto vstore = [&](Inst* p, Inst* v) {
            Inst* st = emit(Op::Store, Ty::None, {p, v});
            st->mem = v->ty;
        };
        if ((n == "__builtin_ftl_vop" && e->cargs().size() == 4)
            || (n == "__builtin_ftl_vop3" && e->cargs().size() == 5)) {
            i64 enc = constant(e->cargs()[0]);
            Inst* d = value(e->cargs()[1]);
            Inst* x = enc & vop_ksrc ? vload_t(value(e->cargs()[2]), Ty::I64)
                                     : vload(value(e->cargs()[2]), enc & vop_x256, enc & vop_x512);
            bool one = (enc & (vop_ext_form | vop_unary | vop_ksrc)) != 0;
            Inst* y = one ? nullptr : vload(value(e->cargs()[3]), enc & vop_y256, enc & vop_y512);
            if (one) value(e->cargs()[3]);
            Inst* z = e->cargs().size() == 5 ? vload(value(e->cargs()[4]), enc & vop_y256) : nullptr;
            Ty rt = enc & vop_kdst ? Ty::I64 : enc & vop_d512 ? Ty::V512 : enc & vop_d256 ? Ty::V256 : Ty::V128;
            Inst* r = one ? emit(Op::VOp, rt, {x}) : z ? emit(Op::VOp, rt, {x, y, z}) : emit(Op::VOp, rt, {x, y});
            r->imm = enc;
            vstore(d, r);
            return d;
        }
        if (n == "__builtin_ftl_vstr" && e->cargs().size() == 6) {
            i64 enc = constant(e->cargs()[0]);
            Inst* d = value(e->cargs()[1]);
            Inst* x = vload(value(e->cargs()[2]));
            Inst* y = vload(value(e->cargs()[3]));
            Inst* la = value(e->cargs()[4]);
            Inst* lb = value(e->cargs()[5]);
            bool mask = !(u8(enc) & 1) && !(enc >> vop_str_cc_shift & 31), lengths = u8(enc) < 0x62;
            Ty rt = mask ? Ty::V128 : Ty::I64;
            Inst* r = lengths ? emit(Op::VOp, rt, {x, y, la, lb}) : emit(Op::VOp, rt, {x, y});
            r->imm = enc | vop_strcmp;
            if (!mask) return r;
            vstore(d, r);
            return d;
        }
        if (n == "__builtin_ftl_vopk" && e->cargs().size() == 7) {
            i64 enc = constant(e->cargs()[0]);
            Inst* d = value(e->cargs()[1]);
            auto vty = [&](i64 b512, i64 b256) { return enc & b512 ? Ty::V512 : enc & b256 ? Ty::V256 : Ty::V128; };
            Inst* a = value(e->cargs()[2]);
            Inst* b = value(e->cargs()[3]);
            Inst* c = value(e->cargs()[4]);
            Inst* k = value(e->cargs()[5]);
            Inst* src = value(e->cargs()[6]);
            Vec<Inst*> ops;
            ops.push_back(vload_t(a, enc & vop_ksrc ? Ty::I64 : vty(vop_x512, vop_x256)));
            if (!(enc & (vop_ext_form | vop_unary | vop_rev | vop_ksrc)))
                ops.push_back(vload_t(b, vty(vop_y512, vop_y256)));
            if (enc & vop_dst_src) ops.push_back(vload_t(c, vty(vop_y512, vop_y256)));
            if (enc & vop_kmask) ops.push_back(k);
            if ((enc & vop_kmask) && !(enc & (vop_kzero | vop_kdst)))
                ops.push_back(vload_t(src, vty(vop_d512, vop_d256)));
            Inst* r = emit(Op::VOp, enc & vop_kdst ? Ty::I64 : vty(vop_d512, vop_d256), {});
            r->ops.assign(ops.begin(), ops.end());
            r->imm = enc;
            if (enc & vop_kdst) return r;
            vstore(d, r);
            return d;
        }
        if (n == "__builtin_ftl_vprefetch" && e->cargs().size() == 2) {
            Inst* p = value(e->cargs()[0]);
#if FTLC_CUDA
            if (Cuda::device()) return p;
#endif
            Inst* r = emit(Op::VMem, Ty::None, {p});
            r->imm = constant(e->cargs()[1]) & 7;
            return r;
        }
        bool vmask = n == "__builtin_ftl_vmaskload";
        if ((n == "__builtin_ftl_vmload" || n == "__builtin_ftl_vmstore" || vmask) && e->cargs().size() == 4) {
            i64 enc = constant(e->cargs()[0]);
            Ty t = enc & vop_l512 ? Ty::V512 : enc & vop_l256 ? Ty::V256 : Ty::V128, it = t;
            bool vsib = ((enc >> vop_map_shift) & 3) == 1 && ((enc & 0xF0) == 0x90 || (enc & 0xF0) == 0xA0);
            if (vsib && (enc & 1) && !(enc & vop_w)) t = t == Ty::V512 ? Ty::V256 : Ty::V128;
            if (vsib && !(enc & 1) && (enc & vop_w)) it = it == Ty::V512 ? Ty::V256 : Ty::V128;
            i64 at = max(ty_size(t), ty_size(it));
            if (vmask ? vsib : n == "__builtin_ftl_vmload") {
                Inst* d = value(e->cargs()[1]);
                Inst* p = value(e->cargs()[2]);
                Inst* k = value(e->cargs()[3]);
                if (vmask) k = vload_t(k, t);
                Inst* r = !vsib ? emit(Op::VMem, t, {p, k})
                                : emit(Op::VMem, t, {p, k, vload_t(offset(d, at), it), vload_t(d, t)});
                r->imm = enc;
                vstore(d, r);
                return d;
            }
            if (!vmask) {
                Inst* p = value(e->cargs()[1]);
                Inst* k = value(e->cargs()[2]);
                Inst* s = value(e->cargs()[3]);
                Inst* r = !vsib ? emit(Op::VMem, Ty::None, {p, k, vload_t(s, t)})
                                : emit(Op::VMem, Ty::None, {p, k, vload_t(s, t), vload_t(offset(s, at), it)});
                r->imm = enc;
                return p;
            }
        }
        if ((n == "__builtin_ftl_vmaskload" || n == "__builtin_ftl_vmaskstore") && e->cargs().size() == 4) {
            i64 enc = constant(e->cargs()[0]);
            bool wide = enc & vop_l256;
            if (n == "__builtin_ftl_vmaskload") {
                Inst* d = value(e->cargs()[1]);
                Inst* p = value(e->cargs()[2]);
                Inst* r = emit(Op::VMem, wide ? Ty::V256 : Ty::V128, {p, vload(value(e->cargs()[3]), wide)});
                r->imm = enc;
                vstore(d, r);
                return d;
            }
            Inst* p = value(e->cargs()[1]);
            Inst* k = vload(value(e->cargs()[2]), wide);
            Inst* r = emit(Op::VMem, Ty::None, {p, k, vload(value(e->cargs()[3]), wide)});
            r->imm = enc;
            return p;
        }
        if (n == "__builtin_ftl_vtoint" && e->cargs().size() == 2) {
            i64 kind = constant(e->cargs()[0]);
            Inst* x = vload(value(e->cargs()[1]), kind & 16);
            if ((kind & 15) == i64(VToIntKind::Extract)) {
                i64 bytes = kind >> 16 & 15, lane = kind >> 8 & 255;
                if (bytes != 1 && bytes != 2 && bytes != 4 && bytes != 8)
                    fatal(e->loc, "internal: '{}': bad lane size", n);
                Inst* r = emit(Op::VToInt, bytes == 8 ? Ty::I64 : Ty::I32, {x});
                if (lane == 0 && bytes >= 4)
                    r->imm = i64(bytes == 8 ? VToIntKind::Low64 : VToIntKind::Low32);
                else r->imm = i64(VToIntKind::Extract) | (lane & (16 / bytes - 1)) << 8 | bytes << 16;
                return bytes == 8 ? r : emit(Op::ZExt, Ty::I64, {r});
            }
            kind &= 15;
            Ty t = kind == i64(VToIntKind::Low64) || kind == i64(VToIntKind::CvtSs64)
                    || kind == i64(VToIntKind::CvtSd64)
                ? Ty::I64
                : Ty::I32;
            Inst* r = emit(Op::VToInt, t, {x});
            r->imm = kind;
            if (t == Ty::I64) return r;
            return emit(kind <= i64(VToIntKind::MoveMaskPd) ? Op::ZExt : Op::SExt, Ty::I64, {r});
        }
        if ((n == "__builtin_ftl_vsplat" || n == "__builtin_ftl_vsplatf") && e->cargs().size() == 3) {
            bool fp = n.back() == 'f';
            i64 lanes = constant(e->cargs()[0]);
            Inst* d = value(e->cargs()[1]);
            Inst* x = value(e->cargs()[2]);
            bool four = (lanes & 255) == 4;
            if (four && fp) x = emit(Op::FTrunc, Ty::F32, {x});
            else if (four)
                x = (x->op == Op::SExt || x->op == Op::ZExt) && x->ops[0]->ty == Ty::I32
                    ? x->ops[0]
                    : emit(Op::Trunc, Ty::I32, {x});
            Inst* r = emit(Op::Splat, lanes & 256 ? Ty::V256 : Ty::V128, {x});
            r->mem = fp ? (four ? Ty::F32 : Ty::F64) : (four ? Ty::I32 : Ty::I64);
            r->imm = lanes >> 9 & 3;
            vstore(d, r);
            return d;
        }
        if (n == "__builtin_ftl_vtest" && e->cargs().size() == 3) {
            i64 kind = constant(e->cargs()[0]);
            if ((kind & 15) < i64(VToIntKind::PTestZ) || (kind & 15) > i64(VToIntKind::PTestNzc)
                || (kind & ~i64{31}) > vtest_pd || kind < 0)
                fatal(e->loc, "internal: '{}': bad kind", n);
            Inst* a = vload(value(e->cargs()[1]), kind & 16);
            Inst* r = emit(Op::VToInt, Ty::I32, {a, vload(value(e->cargs()[2]), kind & 16)});
            r->imm = kind & ~i64{16};
            return emit(Op::ZExt, Ty::I64, {r});
        }
        if (n == "__builtin_ftl_vgop" && e->cargs().size() == 3) {
            i64 enc = constant(e->cargs()[0]);
            Inst* x = value(e->cargs()[1]);
            Inst* r = emit(Op::GOp, Ty::I64, {x, value(e->cargs()[2])});
            r->imm = enc;
            return r;
        }
        if (n == "__builtin_ftl_vtof" && e->cargs().size() == 2) {
            bool f32 = constant(e->cargs()[0]) == 4;
            Inst* r = emit(Op::VToInt, f32 ? Ty::F32 : Ty::F64, {vload(value(e->cargs()[1]))});
            r->imm = i64(f32 ? VToIntKind::LowF32 : VToIntKind::LowF64);
            return f32 ? emit(Op::FExt, Ty::F64, {r}) : r;
        }
        if ((n == "__builtin_ftl_vmov" || n == "__builtin_ftl_ymov" || n == "__builtin_ftl_zmov")
            && e->cargs().size() == 2) {
            Inst* d = value(e->cargs()[0]);
            vstore(d, vload(value(e->cargs()[1]), n[14] == 'y', n[14] == 'z'));
            return d;
        }
        return nullptr;
    }

    static Op cmp_op(ExprKind k, const Type* t) {
        bool f = t->is_float(), u = t->is_unsigned();
        switch (k) {
            case ExprKind::Eq: return f ? Op::FEq : Op::Eq;
            case ExprKind::Ne: return f ? Op::FNe : Op::Ne;
            case ExprKind::Lt: return f ? Op::FLt : u ? Op::Ult : Op::Slt;
            case ExprKind::Le: return f ? Op::FLe : u ? Op::Ule : Op::Sle;
            case ExprKind::Gt: return f ? Op::FGt : u ? Op::Ugt : Op::Sgt;
            case ExprKind::Ge: return f ? Op::FGe : u ? Op::Uge : Op::Sge;
            default: return Op::Eq;
        }
    }

    static i64 fit_int(i64 v, const Type* t) {
        if (t->kind == TypeKind::Bool) return v != 0;
        if (t->size >= 8) return v;
        u32 pad = 64 - 8 * u32(t->size);
        return t->is_unsigned() ? i64(u64(v) << pad >> pad) : i64(u64(v) << pad) >> pad;
    }
    static bool expected_key(const Expr* e, i64& k, bool& rare) {
        if (e->kind == ExprKind::Cast) {
            const Type *to = e->ty, *from = e->a->ty;
            if (!to->is_integer() || !from->is_integer() || to->bitw || to->kind == TypeKind::Bool
                || !expected_key(e->a, k, rare) || (rare && to->size < from->size))
                return false;
            k = fit_int(k, to);
            return true;
        }
        if (e->kind != ExprKind::Call || !e->fn || !e->fn->runtime || e->cargs().size() < 2) return false;
        StringView n = interner().name(e->fn->name);
        rare = false;
        if (n == "__builtin_expect_with_probability") {
            const Expr* p = e->cargs().size() == 3 ? e->cargs()[2] : nullptr;
            while (p && p->kind == ExprKind::Cast) p = p->a;
            if (!p || (p->kind != ExprKind::Float && p->kind != ExprKind::Int)) return false;
            f64 share = p->kind == ExprKind::Int ? f64(p->ival) : p->fval;
            rare = share <= 0.1;
            if (!rare && !(share >= 0.9)) return false;
        } else if (n != "__builtin_expect") {
            return false;
        }
        const Expr* c = e->cargs()[1];
        while (c->kind == ExprKind::Cast && c->a->ty->is_integer()) c = c->a;
        if (c->kind != ExprKind::Int || !e->ty->is_integer()) return false;
        k = fit_int(c->ival, e->ty);
        return true;
    }
    int expected_branch_direction(const Expr* e) {
        int sign = 1;
        for (;;) {
            if (e->kind == ExprKind::Cast) {
                e = e->a;
            } else if (e->kind == ExprKind::LogNot) {
                e = e->a;
                sign = -sign;
            } else if ((e->kind == ExprKind::Ne || e->kind == ExprKind::Eq) && e->b->kind == ExprKind::Int
                       && e->b->ival == 0) {
                if (e->kind == ExprKind::Eq) sign = -sign;
                e = e->a;
            } else {
                break;
            }
        }
        if (e->kind == ExprKind::LogAnd || e->kind == ExprKind::LogOr) {
            int a = expected_branch_direction(e->a), b = expected_branch_direction(e->b);
            int d = e->kind == ExprKind::LogAnd ? 1 : -1;
            return sign * (a == -d || b == -d ? -d : a == d && b == d ? d : 0);
        }
        if (e->kind != ExprKind::Call || !e->fn || !e->fn->runtime || e->cargs().size() < 2) return 0;
        StringView n = interner().name(e->fn->name);
        if (n != "__builtin_expect" && n != "__builtin_expect_with_probability") return 0;
        const Expr* k = e->cargs()[1];
        while (k->kind == ExprKind::Cast) k = k->a;
        if (k->kind != ExprKind::Int) return 0;
        if (n == "__builtin_expect_with_probability") {
            const Expr* p = e->cargs().size() > 2 ? e->cargs()[2] : nullptr;
            while (p && p->kind == ExprKind::Cast) p = p->a;
            if (!p || p->kind != ExprKind::Float || (p->fval > 0.1 && p->fval < 0.9)) return 0;
            if (p->fval <= 0.1) return k->ival ? -sign : sign;
        }
        return k->ival ? sign : -sign;
    }
    void mark_cold(Block* head, usize first) {
        head->cold = true;
        for (usize k = first; k < f_->blocks.size(); ++k) f_->blocks[k]->cold = true;
    }
    void cond(Expr* e, Block* t, Block* f) {
        if (dbg_) [[unlikely]] mark_line(e->loc.line);
        switch (e->kind) {
            case ExprKind::LogAnd: {
                Block* mid = new_block();
                cond(e->a, mid, f);
                set_block(mid);
                cond(e->b, t, f);
                return;
            }
            case ExprKind::LogOr: {
                Block* mid = new_block();
                cond(e->a, t, mid);
                set_block(mid);
                cond(e->b, t, f);
                return;
            }
            case ExprKind::Eq:
                if (e->b->kind == ExprKind::Int && e->b->ival == 0 && is_condition_like(e->a)) {
                    cond(e->a, f, t);
                    return;
                }
                break;
            case ExprKind::Int: br(e->ival ? t : f); return;
            case ExprKind::Comma:
                value(e->a);
                cond(e->b, t, f);
                return;
            default: break;
        }
        if (bool neg = false; Expr* x = expect_short_circuit_arg(e, neg)) {
            neg ? cond(x, f, t) : cond(x, t, f);
            return;
        }
        if (Expr* u = unpredictable_arg(e)) {
            Block* from = cur_;
            usize first = f_->blocks.size();
            cond(u, t, f);
            auto mark = [](Block* b) {
                if (Inst* br = b->terminator(); br && br->op == Op::CondBr) br->unpredictable = true, touch(br);
            };
            mark(from);
            for (usize k = first; k < f_->blocks.size(); ++k) mark(f_->blocks[k]);
            return;
        }
        Inst* v = value(e);
        if (!is_compare(v->op)) v = zero_test(v);
        cond_br(v, t, f);
    }
    static Expr* peel_truth(Expr* e, bool& neg) {
        for (;;) {
            if (e->kind == ExprKind::Cast && e->a->ty->is_integer() && e->ty->is_integer() && !e->ty->bitw
                && (e->ty->kind == TypeKind::Bool || e->ty->size >= e->a->ty->size))
                e = e->a;
            else if ((e->kind == ExprKind::Ne || e->kind == ExprKind::Eq) && e->b->kind == ExprKind::Int
                     && e->b->ival == 0)
                neg ^= e->kind == ExprKind::Eq, e = e->a;
            else if (e->kind == ExprKind::LogNot) e = e->a, neg = !neg;
            else return e;
        }
    }
    Expr* expect_short_circuit_arg(Expr* e, bool& neg) {
        bool n = false;
        Expr* c = peel_truth(e, n);
        if (c->kind != ExprKind::Call || !c->fn || !c->fn->runtime || c->cargs().size() < 2) return nullptr;
        StringView name = interner().name(c->fn->name);
        if (name != "__builtin_expect" && name != "__builtin_expect_with_probability") return nullptr;
        for (usize k = 1; k < c->cargs().size(); ++k) {
            const Expr* a = c->cargs()[k];
            while (a->kind == ExprKind::Cast) a = a->a;
            if (a->kind != ExprKind::Int && a->kind != ExprKind::Float) return nullptr;
        }
        Expr* x = peel_truth(c->cargs()[0], n);
        if (x->kind != ExprKind::LogAnd && x->kind != ExprKind::LogOr) return nullptr;
        return neg = n, x;
    }
    static Expr* unpredictable_arg(Expr* e) {
        for (;;) {
            if (e->kind == ExprKind::Cast && (e->ty->kind == TypeKind::Bool || e->ty->size >= 8)) e = e->a;
            else if (e->kind == ExprKind::Ne && e->b->kind == ExprKind::Int && e->b->ival == 0) e = e->a;
            else break;
        }
        if (e->kind != ExprKind::Call || !e->fn || !e->fn->runtime || e->cargs().size() != 1) return nullptr;
        if (interner().name(e->fn->name) != "__builtin_unpredictable") return nullptr;
        Expr* x = e->cargs()[0];
        while (x->kind == ExprKind::Cast && x->a->ty->is_integer() && x->ty->is_integer()
               && x->ty->size >= x->a->ty->size && !x->ty->bitw)
            x = x->a;
        return x;
    }
    static bool is_condition_like(Expr* e) {
        return e->kind == ExprKind::LogAnd || e->kind == ExprKind::LogOr
            || (e->kind >= ExprKind::Eq && e->kind <= ExprKind::Ge);
    }

    static bool names_statics(const Type* t) {
        while (t->kind == TypeKind::Array) t = t->base;
        return t->is_struct() && t->sd && !t->sd->statics.empty();
    }
    Inst* var_slot(Var* v) {
#ifdef FTL_CHECKED
        if (usize(v->id) >= slots_.size() || src_->locals[usize(v->id)] != v) [[unlikely]]
            fatal(src_->def_loc.line ? src_->def_loc : src_->loc, "internal: '{}' is not a local of '{}'",
                  String(interner().name(v->name)), String(interner().name(src_->name)));
#endif
        Var* a = v;
        while (a->alias) a = a->alias;
        if (a->at_ptr) return load(a->at_ptr->ty, slots_[a->at_ptr->id]);
        return slots_[v->id];
    }
    Inst* addr(Expr* e) {
        switch (e->kind) {
            case ExprKind::Var:
                if (e->var->weak_undef) [[unlikely]]
                    return iconst(0, ptr_ty);
                if (e->var->undefined && !names_statics(e->var->ty)) [[unlikely]]
                    refs_.undefined.push_back(e->var);
#if FTLC_CUDA
                if (Cuda::device() && e->var->global) [[unlikely]] note_host_variable(e);
#endif
                return e->var->global ? var_addr(e->var) : var_slot(e->var);
#if FTLC_CUDA
            case ExprKind::Deref:
            case ExprKind::Member: {
                bool member = e->kind == ExprKind::Member;
                if (member && ub_ && e->a->kind == ExprKind::Deref && san(SanNull | SanAlignment)) [[unlikely]]
#else
            case ExprKind::Deref: return value(e->a);
            case ExprKind::Member:
                if (ub_ && e->a->kind == ExprKind::Deref && san(SanNull | SanAlignment)) [[unlikely]]
#endif
                    return ub_member_addr(e);
#if FTLC_CUDA
                Inst* address = member ? offset(addr(e->a), e->ival) : value(e->a);
                if (Cuda::device()) [[unlikely]]
                    limit_align(address, e->bit_width ? bit_unit(e->ty) : e->ty, known_align(e));
                return address;
            }
#else
                return offset(addr(e->a), e->ival);
#endif
            case ExprKind::Comma: value(e->a); return addr(e->b);
            case ExprKind::Str: {
                refs_.strings.push_back(i32(e->ival));
                names_addr_ = true;
                Inst* s = emit(Op::StrAddr, ptr_ty);
                s->imm = e->ival;
                return s;
            }
            default:
                if (e->ty->is_aggregate()) return value(e);
                fatal(e->loc, "internal: not an lvalue");
        }
    }

    enum UbKind : u32 {
        UbAdd, UbSub, UbMul, UbNeg, UbDivZero, UbDivOvf, UbShiftExp, UbShlNeg, UbShlOvf, UbNullLoad, UbNullStore,
        UbNullMember, UbIndex, UbVla, UbReturn, UbUnreachable, UbBool, UbBuiltin, UbFloatCast, UbPtrOverflow,
        UbNonnullArg, UbNonnullRet, UbEnum, UbMisLoad, UbMisStore, UbMisMember, UbNullRef,
    };
    static u32 ub_check_of(u32 k) {
        static constexpr u32 of[] = {SanSignedOverflow, SanSignedOverflow, SanSignedOverflow, SanSignedOverflow,
            SanDivZero, SanSignedOverflow, SanShiftExponent, SanShiftBase, SanShiftBase, SanNull, SanNull, SanNull,
            SanBounds, SanVlaBound, SanReturn, SanUnreachable, SanBool, SanBuiltin, SanFloatCast, SanPointerOverflow,
            SanNonnull, SanReturnsNonnull, SanEnum, SanAlignment, SanAlignment, SanAlignment, SanNull};
        return of[k];
    }
    bool san(u32 check) const { return ub_ && (sanitize.checks & check); }
    Inst* ub_wide(Inst* v, bool is_unsigned) {
        if (!v) return iconst(0, Ty::I64);
        if (v->ty == Ty::I32) return emit(is_unsigned ? Op::ZExt : Op::SExt, Ty::I64, {v});
        return v;
    }
    bool ub_aborts(u32 kind) const {
        return kind == UbReturn || kind == UbUnreachable || (sanitize.abort & ub_check_of(kind));
    }
    void ub_report(u32 kind, SrcLoc loc, const Type* t, Inst* a, Inst* b, u32 flags = 0, u32 type_name = 0) {
        bool u = t && t->is_unsigned();
        u32 how = kind | flags | (u ? 0x200u : 0u);
        if (ub_aborts(kind)) how |= 0x100;
        if (sanitize.trap) how |= 0x400;
        if (t && t->is_integer()) how |= t->size * 8 << 16;
        String text = diag_where(loc) + ":" + std::to_string(loc.col) + '\x1f';
        if (type_name) text += interner().name(type_name).substr(0, 400);
        else if (t) text += ubsan_type_name(t, prog_.cxx).substr(0, 400);
        text += "\x1f" + std::to_string(kind);
        names_addr_ = true;
        Inst* at = emit(Op::StrAddr, ptr_ty);
        ub_sites_.push_back({at, std::move(text)});
        Function* callee = func_of(prog_.ubsan);
        Inst* c = f_->new_inst(Op::Call, callee->ret_ty);
        c->ops = {iconst(how, Ty::I64), at, ub_wide(a, u), ub_wide(b, (flags & 0x800) || (u && kind != UbShiftExp))};
        c->callee = callee;
        c->block = cur_;
        cur_->insts.push_back(c);
    }
    Block* ub_cold(Inst* bad) {
        Block* fail = new_block();
        Block* ok = new_block();
        cond_br(bad, fail, ok);
        set_block(fail);
        fail->cold = true;
        return ok;
    }
    void ub_resume(u32 kind, Block* ok) {
        if (sanitize.trap || ub_aborts(kind)) emit(Op::Unreachable, Ty::None);
        else br(ok);
        set_block(ok);
    }
    void ub_check(Inst* bad, u32 kind, SrcLoc loc, const Type* t, Inst* a, Inst* b, u32 flags = 0, u32 type_name = 0) {
        if (bad->is_const(0)) return;
        Block* ok = ub_cold(bad);
        ub_report(kind, loc, t, a, b, flags, type_name);
        ub_resume(kind, ok);
    }
    static SrcLoc ub_at_name(SrcLoc paren, usize name_len) {
        if (paren.col > name_len) paren.col -= u32(name_len);
        return paren;
    }
    [[gnu::noinline]] Inst* ub_member_addr(Expr* e) {
        Inst* p = value(e->a->a);
        ub_null(p, UbNullMember, e->loc, e->a->ty);
        return offset(p, e->ival);
    }
    [[gnu::noinline]] Inst* ub_load(Expr* e, Inst* a) {
        if (e->kind == ExprKind::Deref && !array_element(e) && san(SanNull | SanAlignment))
            ub_null(a, UbNullLoad, e->loc, e->ty);
        Inst* v = load(e->ty, a, tbaa_of(e, e->ty), vol_lvalue(e));
        if (e->kind == ExprKind::Var && !e->var->global && !e->var->addr_taken) return v;
        if (e->ty->kind == TypeKind::Bool && !e->in_union && !bit_field_unit(e) && san(SanBool))
            ub_check(emit(Op::Ugt, Ty::I32, {v, iconst(1, v->ty)}), UbBool, e->loc, e->ty, v, nullptr);
        if (e->ty->is_enum && !prog_.enum_ranges.empty() && !e->in_union && san(SanEnum)) {
            const Type* et = e->ty->cv ? e->ty->unq : e->ty;
            auto it = prog_.enum_ranges.find(et);
            if (it != prog_.enum_ranges.end() && (v->ty == Ty::I32 || v->ty == Ty::I64)) {
                Inst* w = ub_wide(v, e->ty->is_unsigned());
                Inst* bad = emit(Op::Or, Ty::I32, {emit(Op::Slt, Ty::I32, {w, iconst(it->second.lo, Ty::I64)}),
                                                   emit(Op::Sgt, Ty::I32, {w, iconst(it->second.hi, Ty::I64)})});
                ub_check(bad, UbEnum, e->loc, e->ty, v, nullptr, 0, it->second.name);
            }
        }
        return v;
    }
    [[gnu::noinline]] Inst* ub_neg(Expr* e) {
        Inst* a = value(e->a);
        Ty ty = value_ty(e->ty);
        ub_check(emit(Op::Eq, Ty::I32, {a, iconst(ty == Ty::I32 ? INT32_MIN : INT64_MIN, ty)}), UbNeg, e->loc, e->ty, a,
                 nullptr);
        return emit(Op::Neg, ty, {a});
    }
    [[gnu::noinline]] Inst* ub_inc(Expr* e, Inst* old) {
        Op op = e->ival < 0 ? Op::Sub : Op::Add;
        Inst* d = iconst(e->ival < 0 ? -e->ival : e->ival, old->ty);
        Inst* r = emit(op, old->ty, {old, d});
        ub_overflow(op, old, d, r, e->loc, e->ty);
        return r;
    }
    [[gnu::noinline]] void ub_builtin_call(Expr* e, Inst* c) {
        StringView n = c->callee->name;
        bool clz = n.starts_with("__builtin_clz");
        if (!clz && !n.starts_with("__builtin_ctz")) return;
        StringView rest = n.substr(13);
        if (!(rest.empty() || rest == "l" || rest == "ll") || c->ops.size() != 1) return;
        Inst* x = c->ops[0];
        ub_check(emit(Op::Eq, Ty::I32, {x, iconst(0, x->ty)}), UbBuiltin, ub_at_name(e->loc, n.size()), nullptr,
                 nullptr, nullptr, clz ? 0x800u : 0u);
    }
    [[gnu::noinline]] void ub_lane_overflow(Expr* e, Inst* v) {
        if ((v->op != Op::Add && v->op != Op::Sub && v->op != Op::Mul) || v->ops.size() != 2 || v->ty != Ty::I32)
            return;
        Inst* r = convert(v, e->a->ty, e->ty);
        ub_check(emit(Op::Ne, Ty::I32, {r, v}), v->op == Op::Add ? UbAdd : v->op == Op::Sub ? UbSub : UbMul, e->a->loc,
                 e->ty, v->ops[0], v->ops[1]);
    }
    [[gnu::noinline]] void ub_float_cast(Expr* e, Inst* v) {
        const Type* t = e->ty;
        if (t->kind == TypeKind::Bool || t->bitw) return;
        f64 bits = t->size * 8.0;
        f64 lo = t->is_unsigned() ? -1.0 : -std::ldexp(1.0, int(bits) - 1) - 1.0;
        f64 hi = t->is_unsigned() ? std::ldexp(1.0, int(bits)) : std::ldexp(1.0, int(bits) - 1);
        Op lo_op = t->size == 8 && !t->is_unsigned() ? Op::FGe : Op::FGt;
        if (lo_op == Op::FGe) lo = -std::ldexp(1.0, 63);
        Inst* in = emit(Op::And, Ty::I32, {emit(lo_op, Ty::I32, {v, fconst(lo)}), emit(Op::FLt, Ty::I32, {v, fconst(hi)})});
        Inst* bad = emit(Op::Eq, Ty::I32, {in, iconst(0, Ty::I32)});
        Block* ok = ub_cold(bad);
        ub_report(UbFloatCast, ub_stmt_loc_.line ? ub_stmt_loc_ : e->loc, t, emit(Op::Bitcast, Ty::I64, {v}), nullptr);
        ub_resume(UbFloatCast, ok);
    }
    [[gnu::noinline]] void ub_pointer_overflow(bool sub, Inst* p, Inst* off, Inst* r, SrcLoc loc) {
        if (off->is_const(0)) return;
        Inst* neg = emit(sub ? Op::Sgt : Op::Slt, Ty::I32, {off, iconst(0, off->ty)});
        Inst* below = emit(Op::Ult, Ty::I32, {r, p});
        ub_check(emit(Op::Ne, Ty::I32, {neg, below}), UbPtrOverflow, loc, nullptr, p, r);
    }
    u64 nonnull_of(const Func* f) const {
        auto it = prog_.fn_nonnull.find(f);
        return it == prog_.fn_nonnull.end() ? 0 : it->second;
    }
    static usize first_numbered(const Func* f) {
        return f->hidden - (f->hidden > u8(f->ty->base->is_aggregate()) ? 1 : 0);
    }
    [[gnu::noinline]] void ub_nonnull_args(Expr* e, Inst* c) {
        u64 bits = nonnull_of(e->fn);
        if (!bits) return;
        SrcLoc at = ub_at_name(e->loc, interner().name(e->fn->name).size());
        const Vec<Expr*>& args = e->cargs();
        for (usize first = first_numbered(e->fn), k = first; k < args.size() && k < c->ops.size(); ++k) {
            usize param = k - first;
            if (param >= 63 || !(bits >> param & 1) || args[k]->ty->kind != TypeKind::Ptr) continue;
            Inst* v = c->ops[k];
            if (v->ty != ptr_ty) continue;
            ub_check(emit(Op::Eq, Ty::I32, {v, iconst(0, ptr_ty)}), UbNonnullArg, at, nullptr,
                     iconst(i64(param + 1), Ty::I64), nullptr);
        }
    }
    [[gnu::noinline]] void ub_hand_over(Function* f) {
        Guard lock(sh_.mu);
        sh_.ub_sites[f] = std::move(ub_sites_);
    }
    void ub_null(Inst* p, u32 kind, SrcLoc loc, const Type* t) {
        if (p->is_const()) return;
        u32 align = t->is_struct() ? t->align : std::min(t->align, max<u32>(t->size, 1));
        if (p->op == Op::Alloca && p->align() >= align) return;
        bool null = san(SanNull), mis = align > 1 && san(SanAlignment) && kind != UbNullRef;
        Inst* is_null = null ? emit(Op::Eq, Ty::I32, {p, iconst(0, ptr_ty)}) : nullptr;
        Inst* is_mis = mis ? emit(Op::Ne, Ty::I32, {emit(Op::And, ptr_ty, {p, iconst(align - 1, ptr_ty)}),
                                                    iconst(0, ptr_ty)})
                           : nullptr;
        if (!is_null || !is_mis) {
            if (is_null) ub_check(is_null, kind, loc, t, nullptr, nullptr);
            if (is_mis) ub_check(is_mis, kind - UbNullLoad + UbMisLoad, loc, t, p, iconst(align, Ty::I64));
            return;
        }
        Block* ok = ub_cold(emit(Op::Or, Ty::I32, {is_null, is_mis}));
        ub_check(is_null, kind, loc, t, nullptr, nullptr);
        ub_check(is_mis, kind - UbNullLoad + UbMisLoad, loc, t, p, iconst(align, Ty::I64));
        cur_->cold = true;
        br(ok);
        set_block(ok);
    }
    void ub_overflow(Op op, Inst* a, Inst* b, Inst* r, SrcLoc loc, const Type* t) {
        Ty ty = r->ty;
        Inst* bad;
        i64 mx = ty == Ty::I32 ? INT32_MAX : INT64_MAX, mn = ty == Ty::I32 ? INT32_MIN : INT64_MIN;
        Inst* x = op == Op::Add && a->is_const() ? b : a;
        Inst* c = op == Op::Add && a->is_const() ? a : b;
        if ((op == Op::Add || op == Op::Sub) && c->is_const() && c->imm != mn) {
            i64 k = op == Op::Add ? c->imm : -c->imm;
            if (k == 0) return;
            bad = k > 0 ? emit(Op::Sgt, Ty::I32, {x, iconst(mx - k, ty)}) : emit(Op::Slt, Ty::I32, {x, iconst(mn - k, ty)});
        } else if (op == Op::Sub && a->is_const()) {
            i64 k = a->imm;
            bad = k >= 0 ? emit(Op::Slt, Ty::I32, {b, iconst(k - mx, ty)}) : emit(Op::Sgt, Ty::I32, {b, iconst(k - mn, ty)});
        } else {
            bad = emit(Op::Ovf, Ty::I32, {a, b});
            bad->imm = op == Op::Add ? ovf_add : op == Op::Sub ? ovf_sub : ovf_mul;
        }
        ub_check(bad, op == Op::Add ? UbAdd : op == Op::Sub ? UbSub : UbMul, loc, t, a, b);
    }
    static bool array_element(const Expr* deref) { return deref->a->kind == ExprKind::Add && deref->a->vec_elem; }
    static void mark_array_extent(const Expr* e, Inst* r) {
        const Expr* arr = e->a->kind == ExprKind::AddrOf ? e->a->a : nullptr;
        if (!arr || arr->kind != ExprKind::Member || arr->ty->kind != TypeKind::Array || arr->bit_width) return;
        i64 n = arr->ty->size, o = 0;
        if (n <= 0 || !arr->a->ty->is_struct() || arr->ival + n + arr->a->ty->align > arr->a->ty->size) return;
        for (const Expr* x = arr; x->kind == ExprKind::Member; x = x->a) o += x->ival;
        if (o < 0 || o + n >= INT32_MAX) return;
        r->extent = true, r->imm = o << 32 | n;
    }
    static bool bit_field_unit(const Expr* e) {
        if (e->kind != ExprKind::Member || !e->a->ty->is_struct() || !e->a->ty->sd) return false;
        for (const Field& f : e->a->ty->sd->fields)
            if (f.bit_width && f.offset == u32(e->ival)) return true;
        return false;
    }
    static bool ub_signed_int(const Type* t) {
        return t->is_integer() && !t->is_unsigned() && !t->bitw && t->kind != TypeKind::Bool && t->size >= 4;
    }
    static Expr* ub_operand(Expr* e) {
        Expr* c = e->b;
        bool shift_count = (e->kind == ExprKind::Shl || e->kind == ExprKind::Shr) && c->kind == ExprKind::Cast && c->in_union;
        return shift_count && c->a->ty->is_integer() && !c->a->ty->bitw && c->a->ty->size <= 8 ? c->a : c;
    }
    void ub_binary(Expr* e, Inst* a, Inst* b, const Type* bt) {
        const Type* t = e->ty;
        if (!t->is_integer() || t->bitw || t->size < 4) return;
        Ty ty = value_ty(t);
        bool sgn = !t->is_unsigned();
        if ((e->kind == ExprKind::Div || e->kind == ExprKind::Rem)) {
            if (san(SanDivZero) && b->ty == ty)
                ub_check(emit(Op::Eq, Ty::I32, {b, iconst(0, ty)}), UbDivZero, e->loc, t, a, b);
            if (sgn && san(SanSignedOverflow) && b->ty == ty) {
                i64 min = ty == Ty::I32 ? INT32_MIN : INT64_MIN;
                Inst* bad = emit(Op::And, Ty::I32, {emit(Op::Eq, Ty::I32, {a, iconst(min, ty)}),
                                                    emit(Op::Eq, Ty::I32, {b, iconst(-1, ty)})});
                ub_check(bad, UbDivOvf, e->loc, t, a, b);
            }
            return;
        }
        if (e->kind != ExprKind::Shl && e->kind != ExprKind::Shr) return;
        if (!bt->is_integer() || bt->bitw) return;
        i64 w = t->size * 8;
        Inst* valid = nullptr;
        if (san(SanShiftExponent) || san(SanShiftBase)) valid = emit(Op::Ult, Ty::I32, {b, iconst(w, b->ty)});
        if (san(SanShiftExponent)) {
            Inst* bad = emit(Op::Eq, Ty::I32, {valid, iconst(0, Ty::I32)});
            ub_check(bad, UbShiftExp, e->loc, t, a, b, bt->is_unsigned() ? 0x800u : 0u);
        }
        if (e->kind != ExprKind::Shl || !sgn || !san(SanShiftBase) || (prog_.cxx && sanitize.cxx20_shift)) return;
        ub_check(emit(Op::And, Ty::I32, {valid, emit(Op::Slt, Ty::I32, {a, iconst(0, ty)})}), UbShlNeg, e->loc, t,
                 a, b);
        Inst* n = b->ty == ty ? b : convert(b, bt, t);
        Inst* sh = emit(Op::Sub, ty, {iconst(prog_.cxx ? w : w - 1, ty), emit(Op::And, ty, {n, iconst(w - 1, ty)})});
        Inst* out = prog_.cxx ? emit(Op::Shr, ty, {emit(Op::Shr, ty, {a, emit(Op::Sub, ty, {sh, iconst(1, ty)})}),
                                                   iconst(1, ty)})
                              : emit(Op::Shr, ty, {a, sh});
        Inst* bad = emit(Op::And, Ty::I32, {valid, emit(Op::Ne, Ty::I32, {out, iconst(0, ty)})});
        bad = emit(Op::And, Ty::I32, {bad, emit(Op::Sge, Ty::I32, {a, iconst(0, ty)})});
        ub_check(bad, UbShlOvf, e->loc, t, a, b, bt->is_unsigned() ? 0x800u : 0u);
    }

    Inst* convert(Inst* v, const Type* from, const Type* to) {
        if constexpr (target_ptr_size == 4)
            if (to->kind == TypeKind::Ptr && from->is_integer()) {
                Inst* lo = value_ty(from) == Ty::I32 ? v : emit(Op::Trunc, Ty::I32, {v});
                return emit(Op::ZExt, Ty::I64, {lo});
            }
        if (to->kind == TypeKind::Float && from->kind != TypeKind::Float) {
            Ty ft = value_ty(from);
            if (ft == Ty::I32 || ft == Ty::I64) {
                Inst* f;
                if (!from->is_unsigned()) f = emit(Op::SIToF, Ty::F32, {v});
                else if (ft == Ty::I32) f = emit(Op::SIToF, Ty::F32, {emit(Op::ZExt, Ty::I64, {v})});
                else f = emit(Op::UIToF, Ty::F32, {v});
                return emit(Op::FExt, Ty::F64, {f});
            }
            Inst* d = convert(v, from, Types::double_type);
            return emit(Op::FRound32, Ty::F64, {d});
        }
        Ty ft = value_ty(from), tt = value_ty(to);
        if (to->kind == TypeKind::Bool) return from->kind == TypeKind::Bool ? v : zero_test(v);
        if (tt == Ty::F64) {
            if (ft == Ty::F64) return v;
            if (from->is_unsigned()) {
                if (ft == Ty::I32) return emit(Op::SIToF, Ty::F64, {emit(Op::ZExt, Ty::I64, {v})});
                return emit(Op::UIToF, Ty::F64, {v});
            }
            return emit(Op::SIToF, Ty::F64, {v});
        }
        if (ft == Ty::F64) {
#if FTLC_CUDA
            if (tt == Ty::I32 && (!to->is_unsigned() || (to->size < 4 && !Cuda::device())))
                return narrow(emit(Op::FToSI, Ty::I32, {v}), to);
#else
            if (tt == Ty::I32 && (!to->is_unsigned() || to->size < 4)) return narrow(emit(Op::FToSI, Ty::I32, {v}), to);
#endif
            Inst* i = emit(Op::FToSI, Ty::I64, {v});
#if FTLC_CUDA
            if (Cuda::device() && to->is_unsigned()) {
                if (tt == Ty::I32) return i->imm = fp_to_u32_saturated, narrow(emit(Op::Trunc, Ty::I32, {i}), to);
                return i->imm = fp_to_u64_saturated, i;
            }
#endif
            i->nsw = tt == Ty::I32;
            if (tt == Ty::I64 && to->is_unsigned()) {
                Inst* hi = emit(Op::FToSI, Ty::I64, {emit(Op::FSub, Ty::F64, {v, fconst(9223372036854775808.0)})});
                Inst* big = emit(Op::Sar, Ty::I64, {i, iconst(63, Ty::I64)});
                i = emit(Op::Or, Ty::I64, {i, emit(Op::And, Ty::I64, {hi, big})});
            }
            if constexpr (target_fp_to_unsigned_negative_zero)
                if (to->is_unsigned() && to->size >= 4)
                    i = emit(Op::Select, Ty::I64, {emit(Op::FLt, Ty::I32, {v, fconst(0)}), iconst(0, Ty::I64), i});
            if (tt == Ty::I32) i = narrow(emit(Op::Trunc, Ty::I32, {i}), to);
            return i;
        }
        if (ft == tt)
            return (tt == Ty::I32 && to->size < from->size)
                    || (to->size < 4 && to->is_unsigned() != from->is_unsigned())
                ? narrow(v, to)
                : v;
        if (tt == Ty::I64) return emit(from->is_unsigned() ? Op::ZExt : Op::SExt, Ty::I64, {v});
        return narrow(emit(Op::Trunc, Ty::I32, {v}), to);
    }

    static Op arith_op(ExprKind k, const Type* t) {
        bool f = t->is_float(), u = t->is_unsigned();
        switch (k) {
            case ExprKind::Add: return f ? Op::FAdd : Op::Add;
            case ExprKind::Sub: return f ? Op::FSub : Op::Sub;
            case ExprKind::Mul: return f ? Op::FMul : Op::Mul;
            case ExprKind::Div: return f ? Op::FDiv : u ? Op::UDiv : Op::SDiv;
            case ExprKind::Rem: return u ? Op::URem : Op::SRem;
            case ExprKind::Shl: return Op::Shl;
            case ExprKind::Shr: return u ? Op::Shr : Op::Sar;
            case ExprKind::BitAnd: return Op::And;
            case ExprKind::BitOr: return Op::Or;
            case ExprKind::BitXor: return Op::Xor;
            default: return Op::Add;
        }
    }

    Inst* comma_chain(Expr* e) {
        Vec<Expr*> rest;
        for (; e->kind == ExprKind::Comma; e = e->a) rest.push_back(e->b);
        value(e);
        for (usize k = rest.size(); k-- > 1;) value(rest[k]);
        return value(rest[0]);
    }
    Inst* value(Expr* e) {
        if (stack_low()) stack_overflow(src_ ? src_->loc : e->loc);
        switch (e->kind) {
            case ExprKind::Int: {
                Ty t = value_ty(e->ty);
                if constexpr (target_ptr_size == 4)
                    if (e->ty->kind == TypeKind::Ptr) return iconst(i64(u32(e->ival)), Ty::I64);
                return iconst(e->ival, t == Ty::None ? Ty::I32 : t);
            }
            case ExprKind::Float: return fconst(e->fval);
            case ExprKind::Str: return addr(e);
            case ExprKind::Var:
            case ExprKind::Deref:
            case ExprKind::Member: {
                Inst* a = addr(e);
                if (e->ty->is_aggregate()) return a;
                if (e->kind == ExprKind::Member && e->bit_width) return bit_read(e, a);
                if (ub_) [[unlikely]]
                    return ub_load(e, a);
#if FTLC_CUDA
                Inst* l = load(e->ty, a, tbaa_of(e, e->ty), vol_lvalue(e));
                if (Cuda::device()) [[unlikely]] note_member_align(e);
                return l;
#else
                return load(e->ty, a, tbaa_of(e, e->ty), vol_lvalue(e));
#endif
            }
            case ExprKind::AddrOf:
                if (e->vec_elem && ub_ && e->a->kind == ExprKind::Deref && !array_element(e->a) && san(SanNull))
                    [[unlikely]] {
                    Inst* p = addr(e->a);
                    ub_null(p, UbNullRef, e->loc, e->ty->base);
                    return p;
                }
                return addr(e->a);
            case ExprKind::Neg:
                if (e->ty->is_float()) return emit(Op::FNeg, Ty::F64, {value(e->a)});
                if (ub_ && ub_signed_int(e->ty) && san(SanSignedOverflow)) [[unlikely]]
                    return ub_neg(e);
                return narrow_bitint(emit(Op::Neg, value_ty(e->ty), {value(e->a)}), e->ty);
            case ExprKind::BitNot: return narrow_bitint(emit(Op::Not, value_ty(e->ty), {value(e->a)}), e->ty);
            case ExprKind::LogNot: return zero_test(value(e->a), true);
            case ExprKind::Add: case ExprKind::Sub: case ExprKind::Mul: case ExprKind::Div:
            case ExprKind::Rem: case ExprKind::Shl: case ExprKind::Shr:
            case ExprKind::BitAnd: case ExprKind::BitOr: case ExprKind::BitXor: {
                bool ub = ub_ && !e->vec_elem;
                Expr* rhs = ub ? ub_operand(e) : e->b;
#if FTLC_CUDA
                Inst* first = e == update_ ? value(rhs) : nullptr;
#endif
                Inst* a = value(e->a);
#if FTLC_CUDA
                Inst* b = first ? first : value(rhs);
#else
                Inst* b = value(rhs);
#endif
                Ty ty = value_ty(e->ty);
                if (ub) [[unlikely]]
                    ub_binary(e, a, b, rhs->ty);
                if ((e->kind == ExprKind::Shl || e->kind == ExprKind::Shr) && b->ty != ty)
                    b = convert(b, rhs->ty, e->a->ty);
                if (e->kind == ExprKind::Rem && !e->ty->is_unsigned() && b->is_const(-1)) return iconst(0, ty);
                Inst* r = emit(arith_op(e->kind, e->ty), ty, {a, b});
                f_->may_rem |= e->kind == ExprKind::Rem;
                f_->may_div |= (e->kind == ExprKind::Div || e->kind == ExprKind::Rem) && !b->is_const();
                bool add_sub_mul = e->kind == ExprKind::Add || e->kind == ExprKind::Sub || e->kind == ExprKind::Mul;
                r->nsw = !signed_wrap && ty == Ty::I32 && !e->ty->is_float() && !e->ty->is_unsigned() && add_sub_mul;
                if (e->kind == ExprKind::Div && e->lv_comma && r->op == Op::SDiv) r->nsw = true;
                r->inbounds = e->kind == ExprKind::Add && e->ty->kind == TypeKind::Ptr && r->op == Op::Add;
                if (r->inbounds && r->ops[0] == a && !b->is_const()) mark_array_extent(e, r);
                if (ty == Ty::I64 && add_sub_mul && !e->ty->is_ptr()) r->int_addr = true;
                if (ub && e->ty->kind == TypeKind::Ptr && (e->kind == ExprKind::Add || e->kind == ExprKind::Sub)
                    && san(SanPointerOverflow)) [[unlikely]]
                    ub_pointer_overflow(e->kind == ExprKind::Sub, a, b, r, e->loc);
                if (ub && add_sub_mul && ub_signed_int(e->ty) && san(SanSignedOverflow)) [[unlikely]] {
                    r->nsw = false;
                    ub_overflow(r->op, a, b, r, e->loc, e->ty);
                }
                if (e->ty->kind == TypeKind::Float) r = emit(Op::FRound32, Ty::F64, {r});
                return narrow_bitint(r, e->ty);
            }
            case ExprKind::Eq:
            case ExprKind::Ne:
            case ExprKind::Lt:
            case ExprKind::Le:
            case ExprKind::Gt:
            case ExprKind::Ge: {
                Inst* a = value(e->a);
                if ((e->kind == ExprKind::Eq || e->kind == ExprKind::Ne) && e->b->kind == ExprKind::Int
                    && !e->b->ival && (a->ty == Ty::F64 || a->ty == Ty::F32))
                    return zero_test(a, e->kind == ExprKind::Eq);
                Inst* b = value(e->b);
                return emit(cmp_op(e->kind, e->a->ty), Ty::I32, {a, b});
            }
            case ExprKind::LogAnd:
            case ExprKind::LogOr:
            case ExprKind::Cond: return conditional_value(e);
            case ExprKind::Assign: {
                if (e->b->kind == ExprKind::InitList) {
                    Inst* dst = addr(e->a);
#if FTLC_CUDA
                    if (!e->a->ty->empty_class() && !zero_padding(dst, e->a->ty, e->b)) zero_object(dst, e->a->ty);
#else
                    if (!e->a->ty->empty_class() && !zero_padding(dst, e->a->ty, e->b)) zero_fill(dst, e->a->ty->size);
#endif
                    init_list(dst, e->a->ty, e->b);
                    return dst;
                }
                if (e->ty->kind == TypeKind::Struct || e->ty->kind == TypeKind::Array) {
                    Inst* src = value(e->b);
                    Inst* dst = addr(e->a);
                    bool vol_src = e->b->ty->vol && e->b->kind != ExprKind::Call, vol_dst = e->a->ty->vol;
                    if (u32 n = e->ty->size; (e->a->ty->atomic || e->b->ty->atomic) && n <= 8 && std::has_single_bit(n)) {
                        const Type* word = word_type(n);
                        Inst* w = e->b->ty->atomic && e->b->kind != ExprKind::Call
                            ? asm_op(AsmOp::AtomicLoad, n, {iconst(0, Ty::I64), src})
                            : load(word, src);
                        if (e->a->ty->atomic) {
                            if (w->ty == Ty::I32) w = emit(Op::ZExt, Ty::I64, {w});
                            asm_op(atomic_store_op, n, {iconst(0, Ty::I64), dst, w});
                        } else {
                            store(word, dst, w);
                        }
                        return dst;
                    }
                    if (vol_src) asm_barrier({src});
                    const StructDef* sd = e->ty->is_struct() ? e->ty->sd : nullptr;
                    if (sd && !sd->pod_layout && sd->vbases.empty() && sd->dsize && sd->dsize < e->ty->size) {
                        copy(dst, src, e->ty, sd->dsize);
                    } else {
                        Inst* m = copy(dst, src, e->ty);
                        if (u8 c = tbaa_ && m ? uniform_tbaa(e->ty) : TbaaAny; c != TbaaAny && class_path(e->a, false) && class_path(e->b, false))
                            m->tbaa = c;
                    }
                    if (vol_dst) asm_barrier({dst});
                    return dst;
                }
#if FTLC_CUDA
                if (Cuda::device()) [[unlikely]] note_update(e);
#endif
                Inst* v = value(e->b);
                Inst* a = addr(e->a);
#if FTLC_CUDA
                if (Cuda::device()) [[unlikely]] note_packed_pointer(e);
#endif
                if (tbaa_ && e->a->kind == ExprKind::Var && !e->a->var->global && e->b->kind == ExprKind::Cast
                    && usize(e->a->var->id) < slots_.size() && pun_addr(e->b)) [[unlikely]] {
                    if (pun_ptr_.size() <= usize(e->a->var->id)) pun_ptr_.resize(slots_.size(), 0);
                    pun_ptr_[e->a->var->id] = 1;
                }
                if (ub_ && e->a->kind == ExprKind::Deref && !array_element(e->a) && san(SanNull | SanAlignment))
                    [[unlikely]]
                    ub_null(a, UbNullStore, e->loc, e->a->ty);
                if (e->a->kind == ExprKind::Member && e->a->bit_width) return bit_store(e->a, a, v);
                if (e->a->ty->kind == TypeKind::Ref) {
                    store(ref_word(), a, v);
                    return v;
                }
                store(e->a->ty, a, v, tbaa_of(e->a, e->a->ty), vol_lvalue(e->a));
#if FTLC_CUDA
                if (Cuda::device()) [[unlikely]] note_member_align(e->a);
#endif
                return v;
            }
            case ExprKind::Cast: {
                Inst* v = value(e->a);
                if (e->ty->kind == TypeKind::Void) return v;
                if (ub_ && e->a->ty->is_float() && e->ty->is_integer() && san(SanFloatCast)) [[unlikely]]
                    ub_float_cast(e, v);
                if (ub_ && e->vec_elem && san(SanSignedOverflow)) [[unlikely]]
                    ub_lane_overflow(e, v);
                Inst* r = convert(v, e->a->ty, e->ty);
                return e->a->ty->bitw == e->ty->bitw && e->a->ty->kind == e->ty->kind ? r : narrow_bitint(r, e->ty);
            }
#if FTLC_CUDA
            case ExprKind::Comma: {
                if (e->a->kind == ExprKind::Comma) return comma_chain(e);
                Inst* first = value(e->a);
                if (Cuda::device() && first && first->op == Op::Call
                    && first->callee->name == "__cudaPushCallConfiguration") [[unlikely]]
                    return device_launch(first, e->b);
                return value(e->b);
            }
#else
            case ExprKind::Comma: return e->a->kind == ExprKind::Comma ? comma_chain(e) : (value(e->a), value(e->b));
#endif
            case ExprKind::StmtExpr:
                stmt(e->stmt);
                if (terminated()) set_block(new_block());
                if (!e->a) return nullptr;
                return value(e->a);
            case ExprKind::PreInc:
            case ExprKind::PostInc: {
                Inst* a = addr(e->a);
                if (e->a->kind == ExprKind::Member && e->a->bit_width) {
                    Inst* old = bit_read(e->a, a);
                    bool full = e->a->bit_width == e->a->ty->size * 8;
                    Inst* sum = ub_ && full && ub_signed_int(e->a->ty) && san(SanSignedOverflow) ? ub_inc(e, old)
                                : emit(Op::Add, old->ty, {old, iconst(e->ival, old->ty)});
                    Inst* nv = bit_store(e->a, a, e->a->ty->kind == TypeKind::Bool ? zero_test(sum) : sum);
                    return e->kind == ExprKind::PreInc ? nv : old;
                }
                u8 tb = tbaa_of(e->a, e->ty);
                bool vol = vol_lvalue(e->a);
                if (ub_ && e->a->kind == ExprKind::Deref && !array_element(e->a) && san(SanNull | SanAlignment))
                    [[unlikely]]
                    ub_null(a, UbNullLoad, e->a->loc, e->ty);
                Inst* old = load(e->ty, a, tb, vol);
                Inst* nv;
                if (e->ty->is_float()) {
                    nv = emit(Op::FAdd, Ty::F64, {old, fconst(e->fval)});
                    if (e->ty->kind == TypeKind::Float) nv = emit(Op::FRound32, Ty::F64, {nv});
                } else {
                    if (ub_ && ub_signed_int(e->ty) && san(SanSignedOverflow)) [[unlikely]] {
                        nv = ub_inc(e, old);
                    } else {
                        Inst* add = emit(Op::Add, old->ty, {old, iconst(e->ival, old->ty)});
                        add->nsw = !signed_wrap && old->ty == Ty::I32 && !e->ty->is_unsigned() && e->ty->kind != TypeKind::Ptr;
                        nv = narrow(add, e->ty);
                    }
                }
                store(e->ty, a, nv, tb, vol);
                return e->kind == ExprKind::PreInc ? nv : old;
            }
            case ExprKind::Call: {
                if (e->fn->runtime && interner().name(e->fn->name) == "__builtin_trap") {
                    emit(Op::Syscall, Ty::I64)->imm = asm_imm(AsmOp::Trap);
                    emit(Op::Unreachable, Ty::None);
                    set_block(new_block());
                    return iconst(0, Ty::I64);
                }
                if (ub_ && e->fn->runtime && san(SanUnreachable)) [[unlikely]]
                    if (interner().name(e->fn->name) == "__builtin_unreachable") {
                        ub_report(UbUnreachable, ub_at_name(e->loc, 21), nullptr, nullptr, nullptr);
                        emit(Op::Unreachable, Ty::None);
                        set_block(new_block());
                        return iconst(0, Ty::I64);
                    }
                if (Inst* v = vector_builtin(e)) return v;
#if FTLC_CUDA
                if (Cuda::on()) [[unlikely]]
                    if (Inst* v = cuda_call(e)) return v;
#endif
                if (!e->fn->body && !e->fn->link && !e->fn->ty->base->is_aggregate()
                    && (e->fn->attrs & FnAttr::Weak)) {
                    for (Expr* a : e->cargs()) value(a);
                    if (e->fn->ty->base->is_float()) return fconst(0);
                    return iconst(0, e->fn->ty->base->kind == TypeKind::Void ? Ty::I64 : abi_ty(e->fn->ty->base));
                }
                bool terminate = e->fn == prog_.throw_point && !handlers();
                Function* callee = func_of(terminate ? prog_.uncaught : e->fn);
                f_->calls_vec_alloc |= callee->vec_alloc;
                Inst* c = mark_narrow(f_->new_inst(Op::Call, callee->ret_ty), e->fn->ty->base);
                if (e->bit_offset == Expr::musttail_call) [[unlikely]] mark_musttail(*f_, c, e->loc);
                bool raw_call = callee->is_runtime && callee->name.starts_with("__ftl_fnptr_raw");
                if (raw_call)
                    c->ty = e->ty->kind == TypeKind::Void ? Ty::None : abi_ty(e->ty);
                bool checked = e->b && prog_.exc_active && e->fn->may_throw && handlers();
                Inst *ret_dst = nullptr, *ret_tmp = nullptr;
                const Vec<Expr*>& args = e->cargs();
                Vec<Inst*> early;
                bool id_first = e->fn->dispatcher && e->fn->fp_id == e->fn->hidden;
                if (e->fn->wrapper_dispatch && args.size() > usize(e->fn->hidden) + 2) {
                    usize id = e->fn->hidden, first = id + 2;
                    early.resize(args.size());
                    if (id) early[0] = value(args[0]);
                    early[id + 1] = value(args[id + 1]);
#if FTLC_CUDA
                    if (args_right_to_left() && !src_->runtime && effects_need_order(args, first)
#else
                    if (target_args_right_to_left && !src_->runtime && effects_need_order(args, first)
#endif
                        && std::all_of(args.begin() + first, args.end(), scalar_temporaries_only)) {
                        for (usize i = args.size(); i-- > first;) early[i] = value(args[i]);
                    } else {
                        for (usize i = first; i < args.size(); ++i) early[i] = value(args[i]);
                    }
                    early[id] = value(args[id]);
                } else if (src_->runtime) {
#if FTLC_CUDA
                } else if (args_before_object(e, args)) {
                    early.assign(args.size(), nullptr);
                    const usize first = e->fn->hidden + id_first;
                    for (usize i = first; i < args.size(); ++i) early[i] = value(args[i]);
                    for (usize i = 0; i < first; ++i) early[i] = value(args[i]);
#endif
                } else if (((e->fn->hidden && args.size() == e->fn->hidden + 1u && e->fn->method && !e->op_by_name
                                && is_assign_op(interner().name(e->fn->method)))
                               || (!e->fn->method && args.size() == e->fn->hidden + 2u
                                   && is_assign_op(operator_name(interner().name(e->fn->name)))))
                           && (!builds_from_object(args.back())
                               || (!builds_from_object(args.back(), true)
                                   && std::any_of(args.begin(), args.end() - 1,
                                                   [](const Expr* a) { return has_side_effects(a); })))) {
                    early.assign(args.size(), nullptr);
                    early.back() = value(args.back());
                    for (usize i = 0; i + 1 < args.size(); ++i) early[i] = value(args[i]);
#if FTLC_CUDA
                } else if (usize first = e->fn->hidden + id_first; args_right_to_left() && args.size() >= first + 2
                           && !(e->fn->is_ctor && e->braced) && effects_need_order(args, first)
#else
                } else if (usize first = e->fn->hidden + id_first; target_args_right_to_left && args.size() >= first + 2
                           && !e->fn->is_ctor && effects_need_order(args, first)
#endif
                           && !is_left_first_op(operator_name(interner().name(e->fn->name)))) {
                    bool scalar = true;
                    for (usize i = first; i < args.size() && scalar; ++i) scalar = scalar_temporaries_only(args[i]);
                    if (scalar) {
                        early.assign(args.size(), nullptr);
                        for (usize i = 0; i < first; ++i) early[i] = value(args[i]);
                        for (usize i = args.size(); i-- > first;) early[i] = value(args[i]);
                    }
                }
                for (usize ai = 0; ai < args.size(); ++ai) {
                    Expr* a = args[ai];
                    Inst* v = early.empty() ? value(a) : early[ai];
                    if (atomic_word_struct(a->ty) && a->kind != ExprKind::Call) v = atomic_struct_copy(a->ty, v);
                    usize k = c->ops.size();
                    if (k == 0 && checked && callee->reg_ret && !fresh_temporary(a)) {
                        ret_dst = v;
                        v = ret_tmp = new_alloca(e->fn->ty->base->size, e->fn->ty->base->align);
                    }
                    bool f32 = k < callee->params.size() ? callee->params[k] == Ty::F32
                        : a->ty->kind == TypeKind::Float && callee->is_runtime && callee->name == "__ftl_fnptr_raw";
                    if (f32 && v->ty == Ty::F64)
                        v = to_f32(v);
                    if (raw_call && k && v->ty == Ty::F64 && a->ty->is_float() && a->ty->size == 4) v = to_f32(v);
                    c->ops.push_back(v);
                }
                for (usize k = c->ops.size(); e->fn->link && k < callee->params.size(); ++k)
                    c->ops.push_back(zero_of(callee->params[k]));
                if constexpr (target_has_host_names)
                    if (e->fn->ty->variadic && !e->fn->body && args.size() > e->fn->ty->params.size()
                        && args.back()->kind == ExprKind::Comma && prog_.host_names.contains(e->fn)) {
                        StringView n = interner().name(e->fn->name);
                        fatal(e->loc, "'{}' is imported from the host, which cannot receive variadic arguments: pass only "
                              "its fixed parameters", n);
                    }
                if (ub_ && san(SanNonnull) && !prog_.fn_nonnull.empty()) [[unlikely]]
                    ub_nonnull_args(e, c);
                c->callee = callee;
                bool sj = callee->is_runtime && (callee->name == "setjmp" || callee->name == "sigsetjmp");
                Inst* sj_slot = nullptr;
                if (sj && prog_.alloca_mark && prog_.alloca_release) {
                    Inst* mark = emit(Op::Call, Ty::I64);
                    mark->callee = func_of(prog_.alloca_mark);
                    sj_slot = new_alloca(8, 8);
                    emit(Op::Store, Ty::None, {sj_slot, mark})->mem = Ty::I64;
                    setjmp_marks_.push_back(sj_slot);
                }
#if FTLC_CUDA
                if (e->own_stream)
                    emit(Op::Call, Ty::None, {iconst(1, Ty::I32)})->callee = func_of(prog_.default_stream);
#endif
                c->block = cur_;
                cur_->insts.push_back(c);
#if FTLC_CUDA
                if (e->own_stream)
                    emit(Op::Call, Ty::None, {iconst(0, Ty::I32)})->callee = func_of(prog_.default_stream);
#endif
                if (sj_slot) {
                    Inst* top = emit(Op::Load, Ty::I64, {sj_slot});
                    top->mem = Ty::I64;
                    emit(Op::Call, Ty::None, {top})->callee = func_of(prog_.alloca_release);
                }
                if (ub_ && callee->is_runtime && san(SanBuiltin)) [[unlikely]]
                    ub_builtin_call(e, c);
                if (sj) setjmps_.push_back(c);
                if (checked)
                    exc_check(e->b, (e->fn->attrs & FnAttr::NoReturn) && !e->fn->is_virtual && !terminate);
                if (ret_tmp) copy(ret_dst, ret_tmp, e->fn->ty->base);
                if (c->ty == Ty::None && e->fn->link && e->fn->ty->base->kind != TypeKind::Void
                    && !e->fn->ty->base->is_aggregate())
                    return zero_of(abi_ty(e->fn->ty->base) == Ty::F32 ? Ty::F64 : abi_ty(e->fn->ty->base));
                if (c->ty == Ty::F32) return emit(Op::FExt, Ty::F64, {c});
                return c;
            }
            case ExprKind::Syscall: {
                if (asm_imm_kind(e->ival) == AsmOp::AsmStmt) return iconst(0, Ty::I64);
                if (asm_imm_kind(e->ival) == AsmOp::Blob || asm_imm_kind(e->ival) == AsmOp::NakedBlob)
                    refs_.strings.push_back(i32(asm_imm_arg(e->ival) & ~asm_blob_dual));
                if constexpr (!target_is_x64)
                    if (asm_op_is_x86_only(asm_imm_kind(e->ival)))
                        fatal(e->loc, "this x86 instruction (cpuid, rdtsc, xgetbv, lfence, sfence, x87) "
                                      "has no equivalent on {}", target_name());
                Inst* c = f_->new_inst(Op::Syscall, Ty::I64);
                c->imm = e->ival;
                f_->constant_p |= asm_imm_kind(e->ival) == AsmOp::ConstantP;
                f_->naked_asm |= asm_imm_kind(e->ival) == AsmOp::NakedBlob;
                if (asm_imm_kind(e->ival) == AsmOp::NakedBlob && !sh_.prog.asm_refs.empty())
                    if (auto it = sh_.prog.asm_refs.find(asm_imm_arg(e->ival)); it != sh_.prog.asm_refs.end()) {
                        Vec<AsmFix> fixes;
                        for (const Program::AsmRef& r : it->second) {
                            Function* fn = r.fn ? func_of(r.fn) : nullptr;
                            if (r.var) c->ops.push_back(global_addr(r.var->id));
                            fixes.push_back({fn, r.addend, r.at, r.var ? r.var->id : -1, r.kind});
                        }
                        Guard lock(sh_.mu);
                        auto& all = sh_.mod.asm_fixes;
                        if (!all) all = std::make_unique<decltype(sh_.mod.asm_fixes)::element_type>();
                        (*all)[f_] = std::move(fixes);
                    }
                for (Expr* a : e->cargs()) c->ops.push_back(value(a));
                c->block = cur_;
                cur_->insts.push_back(c);
                return c;
            }
            case ExprKind::Sqrt: return emit(Op::FSqrt, Ty::F64, {value(e->a)});
            case ExprKind::FRound: {
                Inst* r = emit(Op::FRound, Ty::F64, {value(e->a)});
                r->imm = e->ival;
                return r;
            }
            case ExprKind::Ovf: {
                Inst* a = value(e->a);
                Inst* b = value(e->b);
                if (e->ival == (ovf_mul | ovf_unsigned)) {
                    Inst* hi = a->ty == Ty::I64
                        ? emit(Op::MulHU, Ty::I64, {a, b})
                        : emit(Op::Shr, Ty::I64, {emit(Op::Mul, Ty::I64, {emit(Op::ZExt, Ty::I64, {a}),
                                                                         emit(Op::ZExt, Ty::I64, {b})}),
                                                  iconst(32, Ty::I64)});
                    return emit(Op::Ne, Ty::I32, {hi, iconst(0, Ty::I64)});
                }
                Inst* r = emit(Op::Ovf, Ty::I32, {a, b});
                r->imm = e->ival;
                return r;
            }
            case ExprKind::Fma: {
                Inst* a = value(e->cargs()[0]);
                Inst* b = value(e->cargs()[1]);
                return emit(Op::FFma, Ty::F64, {a, b, value(e->cargs()[2])});
            }
            case ExprKind::FuncRef: fatal(e->loc, "this use of a function pointer is not supported by FTLC yet");
            case ExprKind::InitList:
            case ExprKind::Desig: fatal(e->loc, "internal: unexpected initializer list");
        }
        fatal(e->loc, "internal: unhandled expression");
    }

    static StringView operator_name(StringView n) {
        usize p = n.rfind("operator");
        if (p == StringView::npos) return n;
        n = n.substr(p);
        if (n.ends_with('>'))
            for (usize i = n.size(), depth = 0; i-- > 9;) {
                if (n[i] == '>') depth++;
                else if (n[i] == '<' && --depth == 0) return n.substr(0, i);
            }
        return n;
    }
    static bool is_left_first_op(StringView n) {
        if (!n.starts_with("operator")) return false;
        StringView op = n.substr(8);
        return op == "<<" || op == ">>" || op == "," || op == "&&" || op == "||" || op == "->*";
    }
    static bool is_assign_op(StringView n) {
        if (!n.starts_with("operator") || n.size() < 9 || n.back() != '=') return false;
        StringView op = n.substr(8);
        return op == "=" || op == "+=" || op == "-=" || op == "*=" || op == "/=" || op == "%=" || op == "&="
            || op == "|=" || op == "^=" || op == "<<=" || op == ">>=";
    }
    static bool builds_from_object(const Expr* e, bool moving = false) {
        if (!e) return false;
        if (e->kind == ExprKind::Call && e->fn && e->fn->is_ctor)
            for (usize i = e->fn->hidden; i < e->cargs().size(); ++i) {
                const Type* t = e->cargs()[i]->ty;
                const auto& ps = e->fn->ty->params;
                if (t && (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref) && t->base
                    && t->base->is_aggregate()
                    && (!moving || (i < ps.size() && ps[i]->kind == TypeKind::Ref && ps[i]->rref)))
                    return true;
            }
        for (const Expr* x : e->cargs())
            if (builds_from_object(x, moving)) return true;
        return builds_from_object(e->a, moving) || (e->kind != ExprKind::Call && builds_from_object(e->b, moving))
            || builds_from_object(e->third(), moving);
    }
    static bool loads_memory(const Expr* e) {
        if (!e) return false;
        if (e->kind == ExprKind::Var) return e->var->global || e->var->addr_taken;
        if (e->kind == ExprKind::Deref && e->a && e->a->kind != ExprKind::AddrOf) return true;
        if (e->kind == ExprKind::AddrOf) return false;
        for (const Expr* x : e->cargs())
            if (loads_memory(x)) return true;
        return loads_memory(e->a) || loads_memory(e->b) || loads_memory(e->third());
    }
    static bool effects_need_order(const Vec<Expr*>& args, usize first) {
        usize effects = 0;
        bool loads = false;
        for (usize i = first; i < args.size(); ++i) {
            if (has_side_effects(args[i])) {
                if (++effects == 2) return true;
            } else if (loads_memory(args[i])) {
                loads = true;
            }
            if (effects && loads) return true;
        }
        return false;
    }
    static bool has_side_effects(const Expr* e) {
        if (!e) return false;
        switch (e->kind) {
            case ExprKind::Call:
            case ExprKind::Assign:
            case ExprKind::PreInc:
            case ExprKind::PostInc:
            case ExprKind::Syscall:
            case ExprKind::StmtExpr: return true;
            default: break;
        }
        for (const Expr* x : e->cargs())
            if (has_side_effects(x)) return true;
        return has_side_effects(e->a) || has_side_effects(e->b) || has_side_effects(e->third());
    }

    Inst* conditional_value(Expr* e) {
        Ty ty = value_ty(e->ty);
        if (e->ty->kind == TypeKind::Void) ty = Ty::None;
        if (e->kind == ExprKind::Cond && e->eager_select)
            return emit(Op::Select, ty, {value(e->a), value(e->b), value(e->c)});
        if (e->kind == ExprKind::Cond && (ty == Ty::I32 || ty == Ty::I64) && e->b->kind == ExprKind::Int
            && e->c->kind == ExprKind::Int && e->a->kind == ExprKind::Var && !e->a->ty->is_float() && in_loop_cond_) {
            return emit(Op::Select, ty, {zero_test(value(e->a)),iconst(e->b->ival, ty), iconst(e->c->ival, ty)});
        }
        Inst* slot = ty == Ty::None ? nullptr : new_alloca(8, 8);
        const Type* st = e->ty->is_float() ? Types::double_type : ty == Ty::I64 ? Types::long_type : Types::int_type;
        Block* t = new_block();
        Block* f = new_block();
        Block* join = new_block();
        if (e->kind == ExprKind::Cond) {
            cond(e->a, t, f);
            int hint = expected_branch_direction(e->a);
            usize first = f_->blocks.size();
            set_block(t);
            Inst* a = value(e->b);
            if (slot) store(st, slot, a);
            br(join);
            if (hint < 0) mark_cold(t, first);
            first = f_->blocks.size();
            set_block(f);
            Inst* b = value(e->c);
            if (slot) store(st, slot, b);
            br(join);
            if (hint > 0) mark_cold(f, first);
        } else {
            cond(e, t, f);
            set_block(t);
            store(st, slot, iconst(1, Ty::I32));
            br(join);
            set_block(f);
            store(st, slot, iconst(0, Ty::I32));
            br(join);
        }
        set_block(join);
        if (!slot) return iconst(0, Ty::I32);
        return load(st, slot);
    }
};

}

Module lower(Program& prog, const LowerOptions& opts) { return Lowerer::run(prog, opts); }

void report_undefined(Program& prog, const Vec<UndefinedUse>& undefined, const Vec<String>* units) {
    for (const UndefinedUse& u : undefined) Lowerer::report_one_undefined(prog, u.fn, u.user, units);
    diag_finish();
}

int sysv_words(Type* t, char* w) {
    using enum SysvClass;
    if (!t->is_struct() || !t->size) return -1;
    if (t->size > 16) return t->align > 16 ? -1 : 0;
    SysvClass cls[2] = {None, None};
    sysv_classify(t, 0, cls);
    int n = t->size > 8 ? 2 : 1;
    for (int k = 0; k < n; ++k)
        if (cls[k] == Memory) return 0;
    for (int k = 0; k < n; ++k) {
        if (cls[k] != Integer && cls[k] != Sse) return -1;
        w[k] = cls[k] == Integer ? 'i' : 's';
    }
    return n;
}

}
