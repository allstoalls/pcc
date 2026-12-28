// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cmath>
#include <cstdarg>

#include "front/parser_impl.h"

namespace Ftl {
String float_text(f64 d, bool single);
namespace {

String cfmt(const char* f, ...) __attribute__((format(printf, 1, 2)));
String cfmt(const char* f, ...) {
    va_list ap;
    va_start(ap, f);
    String text = vformat(f, ap);
    va_end(ap);
    return text;
}

String where(SrcLoc loc) {
    String w = diag_where(loc);
    usize slash = w.rfind('/');
    return slash == String::npos ? w : w.substr(slash + 1);
}

constexpr long max_steps = 1L << 27;
constexpr usize eval_max_blocks = 1000000;
constexpr usize eval_max_block_bytes = usize{64} << 20;
constexpr int eval_max_call_depth = 512;
constexpr usize eval_hit_slots = 64;
inline usize eval_hit_slot(const void* p) { return (reinterpret_cast<uptr>(p) >> 4) & (eval_hit_slots - 1); }

bool bit_cast_opaque(const Type* t) {
    t = t->elem();
    if ((t->is_ptr() && !t->nullp) || t->mem_of || (t->cv & Type::cv_volatile) || t->vol || t->kind == TypeKind::Ref)
        return true;
    if (!t->is_struct() || !t->sd) return false;
    if (t->sd->is_union || t->sd->has_volatile) return true;
    for (const BaseSpec& b : t->sd->bases)
        if (bit_cast_opaque(b.ty)) return true;
    for (const Field& f : t->sd->fields)
        if (bit_cast_opaque(f.ty)) return true;
    return false;
}

struct ConstEval {
    Parser* p;
    struct Blk {
        u32 off = 0, size = 0;
        u32 filled = 0;
        bool check_init = false;
        bool written = false;
        bool opaque = false;
        bool is_const = false;
        bool mutable_global = false;
        bool frozen = false;
        bool dead = false;
        bool heap = false;
        bool lasting = false;
        bool named = false;
        bool partial = false;
        bool referent = false;
        u8 ended = 0;
        u8 new_kind = 0;
    };
    Vec<Blk> mem{};
    Vec<u8> heap{};
    Vec<u64> weak{};
    bool weak_addr(i64 v) const { return !weak.empty() && find(weak, blk_of(v)) != weak.end(); }
    bool may_be_same(i64 a, i64 b) const {
        auto unknown = [&](i64 v) { return blk_of(v) < mem.size() && mem[blk_of(v)].referent; };
        return a != b && a && b && (unknown(a) || unknown(b));
    }
    [[gnu::noinline]] i64 weak_test() {
        if (trace) stop(here(), "a test of the address of an undefined weak object, null at run time");
        return hard_fail(), 0;
    }
    Vec<u8> inited{};
    bool raw_read = false;
    bool addr_ints = false;
    bool no_reads = false;
    bool identity = false;
    u32 hit_gen = ++p->ce_hit_gen_;
    usize top = 0;
    u8* data(u64 b) { return heap.data() + mem[b].off; }
    struct Slot { Var* v; u32 b; i64 val = 0; };
    static constexpr u32 reg = ~0u;
    Vec<Slot> env{};
    usize env_base = 0;
    Slot* env_slot(Var* v) {
        if (usize h = v->ce_slot; h >= env_base && h < env.size() && env[h].v == v) return &env[h];
        if (v->ce_slot == ~0u) return nullptr;
        for (usize k = env.size(); k-- > env_base;)
            if (env[k].v == v) return v->ce_slot = u32(k), &env[k];
        return nullptr;
    }
    void env_push(Var* v, u32 b, i64 val = 0) {
        v->ce_slot = u32(env.size());
        env.push_back({v, b, val});
    }
    u32* env_find(Var* v) {
        Slot* s = env_slot(v);
        if (!s || (s->b == reg && !demote(s))) return nullptr;
        if (mem[s->b].ended == 3) [[unlikely]] revive(mem[s->b]);
        return &s->b;
    }
    [[gnu::noinline]] bool demote(Slot* s) {
        Var* v = s->v;
        i64 val = s->val;
        usize n = width(v->ty);
        u32 b = new_block(n);
        if (!ok) return false;
        temps_seen += v->is_temp != 0;
        mem[b].written = true;
        put(data(b), n, v->ty, val);
        s->b = b;
        return true;
    }
    static bool reg_type(const Type* t) {
        if (long_double_width(t)) return true;
        return (t->is_arith() && scalar_width(t->size) && !t->is_enum) || t->is_ptr();
    }
    [[gnu::always_inline]] static i64 norm(Type* t, i64 v) { return t->is_float() ? fval(dbl(v), t) : wrap(v, t); }
    void reg_set(Var* v, i64 val) {
        val = norm(v->ty, val);
        if (Slot* s = env_slot(v)) *s = {v, reg, val};
        else env_push(v, reg, val);
    }
    void env_set(Var* v, u32 b) {
        if (u32* slot = env_find(v)) *slot = b;
        else env_push(v, b);
    }
    UnorderedMap<Var*, u32> globals{};
    UnorderedMap<i64, u32> strs{};
    UnorderedMap<i64, u32> fn_blocks{};
    UnorderedMap<u64, Pair<i64, u32>> str_contents{};
    long steps = 0;
    enum Flow { Next, Ret, Brk, Cont };
    i64 ret = 0;
    int depth = 0;
    u32 temps_seen = 0;
    bool ok = true;
    bool hard = false;
    bool off_end = false;
    bool trace = false;
    bool recorded = false;
    const bool cxx = p->cxx() || p->rt_folding_;
    Stmt* seek = nullptr;

    Expr* cur = nullptr;
    [[gnu::noinline]] bool fail() {
        steps = max_steps;
        return ok = false;
    }
    [[gnu::noinline]] bool hard_fail() {
        if (ok) hard = true;
        return fail();
    }

    struct Frame {
        Func* f;
        Expr* call;
        Vec<i64> vals;
        Stmt* loop = nullptr;
        i64 iter = 0;
    };
    Vec<Frame> frames{};
    Expr* acc = nullptr;
    String why{};
    SrcLoc why_loc{};
    Vec<String> why_stack{};
    [[gnu::noinline]] void stop(SrcLoc loc, String msg) {
        if (!trace || !ok || recorded) return;
        recorded = true;
        why = std::move(msg);
        why_loc = loc;
        for (usize k = 0; k < frames.size(); ++k)
            if (frames[k].f && frames[k].f->runtime) {
                why_loc = callee_loc(frames[k].call, frames[k].f);
                String sig = Types::signature(frames[k].f);
                why += sig.starts_with("__ftl_ld_to_") ? String(" (in the conversion of a long double to an integer)")
                       : sig.contains("__") || sig.contains("ftl_") ? String(" (inside the standard library)")
                                                                     : " (inside '" + sig + "')";
                break;
            }
        auto line = [&](const String& text) {
            usize n = why_stack.size();
            why_stack.push_back(n ? String(3 * (n - 1), ' ') + "\u2514\u2500 " + text : text);
        };
        for (usize k = 0; k < frames.size(); ++k) {
            const Frame& fr = frames[k];
            if (fr.f && fr.f->runtime) break;
            if (fr.f) {
                if (frames.size() > 12 && k == 4) {
                    line(cfmt("... %zu more calls ...", frames.size() - 10));
                    k = frames.size() - 7;
                    continue;
                }
                line(call_text(fr));
            }
            if (fr.loop) {
                String it = cfmt("after %lld iterations", static_cast<long long>(fr.iter));
                Var* lv = fr.loop->kind == StmtKind::For ? loop_var(fr.loop->init) : nullptr;
                if (lv && lv->ty->is_integer() && lv->name)
                    if (u32* b = env_find_any(lv); b && mem[*b].size >= lv->ty->size) {
                        i64 v = 0;
                        std::memcpy(&v, data(*b), min<usize>(8, lv->ty->size));
                        it = cfmt("%s = %lld", String(interner().name(lv->name)).c_str(),
                                  static_cast<long long>(wrap(v, lv->ty)));
                    }
                line("loop iteration " + it + "  " + where(fr.loop->loc));
            }
        }
    }
    u32* env_find_any(Var* v) {
        for (usize k = env.size(); k-- > 0;)
            if (env[k].v == v) return env[k].b == reg && !demote(&env[k]) ? nullptr : &env[k].b;
        return nullptr;
    }
    static Expr* strip(Expr* a) {
        while (a && (a->kind == ExprKind::Cast || a->kind == ExprKind::AddrOf)) a = a->a;
        return a;
    }
    static String source_name(const Var* v) {
        StringView s = interner().name(v->name);
        return String(s.substr(0, s.find('.')));
    }
    static String value_text(i64 v, Type* t) {
        if (t->kind == TypeKind::Bool) return v ? "true" : "false";
        if (t->is_float()) return float_text(dbl(v), t->kind == TypeKind::Float);
        if (t->is_integer()) return t->is_unsigned() && t->size == 8 ? cfmt("%llu", static_cast<unsigned long long>(v))
                                                                     : cfmt("%lld", static_cast<long long>(v));
        return "";
    }
    String call_text(const Frame& fr) {
        Func* f = fr.f;
        String s(interner().name(f->name));
        s += '(';
        String named;
        usize first = f->hidden;
        for (usize i = first; i < fr.vals.size() && i < f->params.size(); ++i) {
            if (i > first) s += ", ";
            Var* pv = f->params[i];
            Expr* a = fr.call && i < fr.call->args().size() ? strip(fr.call->args()[i]) : nullptr;
            String val = pv->ty->is_arith() ? value_text(fr.vals[i], pv->ty) : String();
            String text = a && a->kind != ExprKind::Int ? expr_text(a) : String();
            s += !text.empty() ? text : val.empty() ? String("\u2026") : val;
            if (!val.empty() && pv->name && !(a && a->kind == ExprKind::Int))
                named += (named.empty() ? "" : ", ") + String(interner().name(pv->name)) + " = " + val;
        }
        s += ")  " + (fr.call ? where(fr.call->loc) : String());
        if (!named.empty()) s += "  \u2190 " + named;
        return s;
    }
    Var* block_var(u64 blk) {
        for (const Slot& sl : env)
            if (sl.b == blk && sl.v->name) return sl.v;
        for (auto& [v, b] : globals)
            if (b == blk) return v;
        return nullptr;
    }
    bool pointer_value(Expr* x, i64* out) {
        while (x->kind == ExprKind::Cast || (x->kind == ExprKind::AddrOf && x->a->ty->kind == TypeKind::Array))
            x = x->a;
        if (x->kind != ExprKind::Var) return false;
        u32 b;
        if (u32* slot = env_find_any(x->var)) b = *slot;
        else if (auto it = globals.find(x->var); it != globals.end()) b = it->second;
        else return false;
        if (x->var->ty->kind == TypeKind::Array) return *out = ptr_of(b, 0), true;
        if (!x->var->ty->is_ptr() || mem[b].size < target_ptr_size) return false;
        *out = get_ptr(data(b));
        return true;
    }
    static String expr_text(Expr* x) {
        while (x->kind == ExprKind::Cast || (x->kind == ExprKind::AddrOf && x->a->ty->kind == TypeKind::Array))
            x = x->a;
        switch (x->kind) {
            case ExprKind::Var: return x->var->name ? String(interner().name(x->var->name)) : String();
            case ExprKind::Int: return value_text(x->ival, x->ty);
            case ExprKind::Member: {
                Expr* base = x->a;
                Type* st = base->ty;
                if (!st || !st->is_struct() || !st->sd) return "";
                String field;
                for (const Field& f : st->sd->fields)
                    if (i64(f.offset) == x->ival && f.ty == x->ty && f.name) field = interner().name(f.name);
                if (field.empty()) return "";
                if (base->kind == ExprKind::Deref) {
                    Expr* pb = base->a;
                    while (pb->kind == ExprKind::Cast) pb = pb->a;
                    if (pb->kind == ExprKind::Var && pb->var->name == S_this) return field;
                    String b = expr_text(base->a);
                    return b.empty() ? b : b + "->" + field;
                }
                String b = expr_text(base);
                return b.empty() ? b : b + "." + field;
            }
            case ExprKind::Deref: {
                Expr* pe = x->a;
                if (pe->kind == ExprKind::Add && pe->a->ty->is_ptr()) {
                    String b = expr_text(pe->a), k = expr_text(pe->b);
                    return b.empty() || k.empty() ? String() : b + "[" + k + "]";
                }
                String b = expr_text(pe);
                return b.empty() ? b : "*" + b;
            }
            default: return "";
        }
    }
    String access_text(u64 blk, i64 off, usize n) {
        usize size = mem[blk].size;
        if (acc && acc->kind == ExprKind::Deref && n) {
            Expr* base = acc->a;
            if (base->kind == ExprKind::Add && base->a->ty->is_ptr()) base = base->a;
            i64 p0;
            String name = expr_text(base);
            if (!name.empty() && pointer_value(base, &p0) && blk_of(p0) == blk) {
                i64 b0 = i32(p0), d = off - b0, nn = i64(n);
                return cfmt("'%s[%lld]', out of bounds (size %lld)", name.c_str(),
                            static_cast<long long>(d >= 0 ? d / nn : -1 - (-d - 1) / nn),
                            static_cast<long long>((i64(size) - b0) / nn));
            }
        }
        Var* v = block_var(blk);
        if (v && v->ty->kind == TypeKind::Array && v->ty->base->size) {
            i64 es = v->ty->base->size;
            return cfmt("'%s[%lld]', out of bounds (size %lld)", String(interner().name(v->name)).c_str(),
                          static_cast<long long>(off >= 0 ? off / es : -1 - (-off - 1) / es),
                          static_cast<long long>(v->ty->count));
        }
        String what = acc ? expr_text(acc) : String();
        if (what.empty() && v && !v->is_temp) what = interner().name(v->name);
        if (!what.empty())
            return cfmt("'%s', out of bounds (%zu bytes at offset %lld of a %zu-byte object)", what.c_str(), n,
                        static_cast<long long>(off), size);
        return cfmt("%zu bytes at offset %lld of a %zu-byte object, out of bounds", n, static_cast<long long>(off), size);
    }
    static Var* loop_var(Stmt* s) {
        if (!s) return nullptr;
        if (s->kind == StmtKind::Decl && s->var) return s->var;
        if ((s->kind == StmtKind::Decl || s->kind == StmtKind::Block) && !s->list().empty()) return loop_var(s->list()[0]);
        return nullptr;
    }
    [[gnu::noinline]] bool step_limit() {
        if (trace && ok) {
            const Frame* fr = nullptr;
            for (usize k = frames.size(); k-- > 0 && !fr;)
                if (frames[k].loop) fr = &frames[k];
            if (fr) stop(fr->loop->loc, "step limit (2^27) exceeded in this loop");
            else stop(here(), "step limit (2^27) exceeded");
        }
        return hard_fail();
    }
    static SrcLoc callee_loc(Expr* call, Func* f) {
        SrcLoc l = call ? call->loc : SrcLoc{};
        String name(last_name(interner().name(f->method ? f->method : f->name)));
        if (l.line && diag_source_ends_with_at(l.line, l.col, name.c_str())) l.col -= u32(name.size());
        return l;
    }
    SrcLoc here() const { return acc ? acc->loc : cur ? cur->loc : SrcLoc{}; }
    [[gnu::always_inline]] static bool uns(const Type* t) {
        constexpr u32 m = 1u << u32(TypeKind::Bool) | 1u << u32(TypeKind::UChar) | 1u << u32(TypeKind::UShort)
            | 1u << u32(TypeKind::UInt) | 1u << u32(TypeKind::ULong) | 1u << u32(TypeKind::Ptr);
        u32 k = u32(t->kind);
        return k < 32 ? ((m >> k) & 1) || (t->kind == TypeKind::Char && t->is_unsigned()) : t->is_unsigned();
    }
    [[gnu::always_inline]] static i64 wrap(i64 v, Type* t) {
        if (!t || t->size >= 8 || !t->is_integer()) return v;
        switch (t->size) {
            case 1: return t->kind == TypeKind::Bool ? v != 0 : uns(t) ? u8(v) : i8(v);
            case 2: return uns(t) ? u16(v) : i16(v);
            case 4: return uns(t) ? i64{u32(v)} : i64{i32(v)};
            default: return v;
        }
    }
    static f64 dbl(i64 v) {
        f64 d;
        std::memcpy(&d, &v, 8);
        return d;
    }
    static i64 bits(f64 d) {
        i64 v;
        std::memcpy(&v, &d, 8);
        return v;
    }
    static i64 fval(f64 d, Type* t) {
        return bits(t && t->kind == TypeKind::Float ? f32_as_f64(f32_value(d)) : d);
    }

    [[gnu::noinline]] bool limit(const char* what) {
        if (trace) stop(here(), String("constant evaluation exceeds FTLC's limit: ") + what);
        return hard_fail();
    }
    usize freed = 0;
    u32 new_block(usize n) {
        if (mem.size() > eval_max_blocks + freed) return limit("1,000,000 live objects"), 0;
        if (n > eval_max_block_bytes) return limit("an object of 64 MiB"), 0;
        if (!n) n = 1;
        if (top + n > (u64{1} << 32) - 1) return limit("4 GiB of objects"), 0;
        if (top + n > heap.size()) heap.resize(std::max({top + n, 2 * heap.size(), usize{64}}));
        Blk& B = mem.emplace_back();
        B.off = u32(top);
        B.size = u32(n);
        std::memset(heap.data() + top, 0, n);
        top += n;
        return u32(mem.size() - 1);
    }
    usize keep_floor = 0;
    u32 new_lasting_block(usize n) {
        u32 b = new_block(n);
        keep_floor = mem.size();
        if (ok) mem[b].lasting = true;
        return b;
    }
    u32 new_heap_block(usize n) {
        u32 b = new_lasting_block(n);
        if (ok) mem[b].heap = true;
        return b;
    }
    bool free_block(i64 p) {
        if (!p) return true;
        u64 b = blk_of(p);
        if (b < mem.size() && !mem[b].heap && user_ub()) {
            if (trace) stop(here(), "deallocation of storage not from new");
            return hard_fail();
        }
        if (b >= mem.size() || !mem[b].heap) return true;
        if (mem[b].ended == 2 || u32(p) != 0) {
            if (trace) stop(here(), mem[b].ended == 2 ? "storage deallocated twice" : "deallocation of a pointer into an object");
            return hard_fail();
        }
        mem[b].opaque = mem[b].dead = true;
        mem[b].ended = 2;
        ++freed;
        return true;
    }
    [[gnu::noinline]] bool delete_matches(i64 p, i64 kind) {
        u64 b = blk_of(p);
        if (!p || b >= mem.size() || !mem[b].heap || !mem[b].new_kind || mem[b].new_kind == kind || !user_ub()) return true;
        if (trace)
            stop(here(), kind == 1 ? "non-array deallocation of storage allocated with array allocation"
                                   : "array deallocation of storage allocated with non-array allocation");
        return hard_fail();
    }
    bool no_leak(SrcLoc loc) {
        if (!ok) return false;
        auto unfreed = [&](u64 b) { return b < mem.size() && mem[b].heap && mem[b].ended != 2; };
        bool any = false;
        for (usize b = 0; b < mem.size() && !any; ++b) any = unfreed(b);
        if (!any) return true;
        Vec<u8> reached(mem.size(), 0);
        Vec<u32> work;
        for (usize b = 0; b < mem.size(); ++b)
            if (!mem[b].heap && !mem[b].dead && !mem[b].opaque) work.push_back(u32(b));
        while (!work.empty()) {
            u32 b = take_back(work);
            for (u32 at = 0; at + target_ptr_size <= mem[b].size; at += target_ptr_size) {
                i64 w = get_ptr(data(b) + at);
                u64 t = blk_of(w);
                if (unfreed(t) && !reached[t]) reached[t] = 1, work.push_back(u32(t));
            }
        }
        for (usize b = 0; b < mem.size(); ++b)
            if (unfreed(b) && !reached[b]) {
                if (trace) stop(loc, cfmt("allocated storage (%u bytes) is not deallocated", mem[b].size));
                return hard_fail();
            }
        return true;
    }
    void end_scope(const Stmt* blk, bool decls = false) {
        if (!decls && !blk->is_default) return;
        for (const Stmt* c : blk->clist()) {
            if (c->kind == StmtKind::Block && !c->is_default) end_scope(c, true);
            if (c->kind != StmtKind::Decl) continue;
            if (c->var && !c->var->global && !elided(c->var))
                if (Slot* sl = env_slot(c->var); sl && sl->b < mem.size()) {
                    u32* b = &sl->b;
                    mem[*b].opaque = mem[*b].dead = true;
                    mem[*b].ended = 1;
                }
            if (!c->clist().empty()) end_scope(c, true);
        }
    }
    static bool extended(const Expr* x, const Var* t) {
        while (x) switch (x->kind) {
            case ExprKind::Var: return x->var == t;
            case ExprKind::Cast: case ExprKind::AddrOf: case ExprKind::Deref: case ExprKind::Member: case ExprKind::Desig: x = x->a; break;
            case ExprKind::Comma: case ExprKind::Assign:
                if (extended(x->a, t)) return true;
                x = x->b;
                break;
            case ExprKind::Cond: return extended(x->b, t) || extended(x->c, t);
            case ExprKind::InitList: return any_of(x->args(), [&](const Expr* a) { return extended(a, t); });
            default: return false;
        }
        return false;
    }
    bool frame_temps(usize mark, const Stmt* s) const {
        return env.size() > mark + (env.size() > mark && env[mark].v == s->var && s->var);
    }
    [[gnu::noinline]] void end_temps(usize mark, const Stmt* s) {
        for (usize k = mark; k < env.size(); ++k) {
            Slot& sl = env[k];
            if (!sl.v || !sl.v->is_temp || sl.b == reg || sl.b >= mem.size() || sl.v == s->var) continue;
            Blk& B = mem[sl.b];
            if (B.opaque || B.lasting || (s->expr && extended(s->expr, sl.v))) continue;
            B.opaque = B.dead = true;
            B.ended = 3;
        }
    }
    void revive(Blk& B) { B.opaque = B.dead = false, B.ended = 0, ++temps_seen; }
    static constexpr u64 ptr_tag = 0x10000;
    static i64 ptr_of(u32 blk, i64 off = 0) { return i64((u64(blk) + ptr_tag) << 32) + off; }
    static u64 blk_of(i64 ptr) { return ((u64(ptr) + (u64{1} << 31)) >> 32) - ptr_tag; }
    static bool fits(u64 off, usize n, u64 size) { return n <= size && off <= size - n; }
    u8* at(i64 ptr, usize n, bool write) {
        u64 blk = blk_of(ptr);
        u64 off = u32(ptr);
        if (blk < mem.size()) {
            Blk& B = mem[blk];
            if (fits(off, n, B.size) && !B.opaque && !(write && B.frozen)
                && ((write && !B.partial) || !B.check_init || B.written)) {
                if (write) B.written = true;
                return heap.data() + B.off + off;
            }
        }
        return at_slow(ptr, n, write);
    }
    [[gnu::noinline]] u8* at_slow(i64 ptr, usize n, bool write) {
        u64 blk = blk_of(ptr);
        u64 off = u32(ptr);
        if (blk < mem.size() && !fits(off, n, mem[blk].size) && !mem[blk].opaque) {
            if (depth > 0 && cur_fn && cur_fn->constexpr_kind == 0) return fail(), nullptr;
            if (trace)
                stop(here(), String(write ? "write to " : "read of ") + access_text(blk, i32(off), n));
            return hard_fail(), nullptr;
        }
        if (write && blk < mem.size() && mem[blk].frozen) return fail(), nullptr;
        if (blk == 0 - ptr_tag &&!(depth > 0 && cur_fn && cur_fn->constexpr_kind == 0)) {
            if (trace) stop(here(), "dereferencing a null pointer");
            return hard_fail(), nullptr;
        }
        if (blk >= mem.size() || !fits(off, n, mem[blk].size)) {
            return fail(), nullptr;
        }
        Blk& B = mem[blk];
        if (B.opaque) {
            if (B.dead) {
                if (trace)
                    stop(here(), B.ended == 2 ? "access to deallocated storage (outside its lifetime)"
                                 : B.ended == 1 ? "access to a variable whose scope has ended (outside its lifetime)"
                                 : B.ended == 3 ? "access to a temporary whose full-expression has ended (outside its lifetime)"
                                                : "access to a local of a call that has returned (outside its lifetime)");
                return hard_fail(), nullptr;
            }
            if (!B.mutable_global || (cur_fn ? cur_fn->constexpr_kind < 2 : !cxx || !block_var(blk) || block_var(blk)->ty->kind == TypeKind::Ref))
                return fail(), nullptr;
            if (trace) {
                Var* v = block_var(blk);
                String n = v ? source_name(v) : String("a global");
                stop(here(), v && v == p->exc_obj_ ? String("a throw expression (not a constant expression)")
                             : write ? "write to '" + n + "', a global variable"
                                   : cfmt("read of '%s', whose value is not known at compile time (declared at %s)",
                                          n.c_str(), v ? where(v->loc).c_str() : "?"));
            }
            return hard_fail(), nullptr;
        }
        if (B.partial) {
            if (inited.size() < heap.size()) inited.resize(heap.size());
            u8* bits = inited.data() + B.off;
            if (write) {
                for (usize i = off; i < off + n; ++i) B.filled += !bits[i], bits[i] = 1;
                if (B.filled == B.size) B.partial = false, B.written = true;
            } else if (!raw_read && !std::all_of(bits + off, bits + off + n, [](u8 x) { return x; })) {
                if (trace) {
                    Var* v = block_var(blk);
                    stop(here(), v ? "read of an uninitialized part of '" + String(interner().name(v->name)) + "'"
                                   : String("read of an uninitialized value"));
                }
                return hard_fail(), nullptr;
            }
            return heap.data() + B.off + off;
        }
        if (write) B.written = true;
        else if (B.check_init && !B.written) {
            if (B.is_const) return fail(), nullptr;
            if (trace) {
                Var* v = block_var(blk);
                String n = v ? source_name(v) : String();
                stop(here(), !v ? String("read of a value not known at compile time")
                        : v->loc.line ? cfmt("read of '%s', whose value is not known at compile time (declared at %s)",
                                             n.c_str(), where(v->loc).c_str())
                                      : "read of '" + n + "', whose value is not known at compile time");
            }
            return hard_fail(), nullptr;
        }
        return heap.data() + B.off + off;
    }
    static usize width(Type* t) { return t->kind == TypeKind::Ref ? target_ptr_size : t->size; }
    struct PtrHandles {
        Vec<i64> ptrs;
        UnorderedMap<i64, u32> of;
    };
    [[maybe_unused]] static PtrHandles& ptr_handles() {
        static thread_local PtrHandles h;
        return h;
    }
    static constexpr u32 handle_bit = u32{1} << 31;
    [[maybe_unused]] static bool handled(Type* t) { return t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref; }
    [[maybe_unused]] static u32 ptr_handle(i64 v) {
        if (u64(v) < handle_bit) return u32(v);
        PtrHandles& t = ptr_handles();
        auto [it, fresh] = t.of.try_emplace(v, u32(t.ptrs.size()) | handle_bit);
        if (fresh) t.ptrs.push_back(v);
        return it->second;
    }
    static i64 get_ptr(const u8* q) {
        if constexpr (target_ptr_size == 8) {
            i64 v;
            std::memcpy(&v, q, 8);
            return v;
        } else {
            u32 h;
            std::memcpy(&h, q, 4);
            if (!(h & handle_bit)) return h;
            const Vec<i64>& ptrs = ptr_handles().ptrs;
            return (h & ~handle_bit) < ptrs.size() ? ptrs[h & ~handle_bit] : 0;
        }
    }
    static void put_ptr(u8* q, i64 v) {
        if constexpr (target_ptr_size == 8) {
            std::memcpy(q, &v, 8);
        } else {
            u32 h = ptr_handle(v);
            std::memcpy(q, &h, 4);
        }
    }
    static bool scalar_width(usize n) { return n == 1 || n == 2 || n == 4 || n == 8; }
    static usize long_double_width(const Type* t) {
        return target_long_double == LongDouble::Double && t->kind == TypeKind::Double ? 8 : 0;
    }
    i64 load(i64 ptr, Type* t) {
        usize n = width(t);
        if (!scalar_width(n) && !(n = long_double_width(t))) return fail(), 0;
        u8* q = at(ptr, n, false);
        return q ? get(q, n, t) : 0;
    }
    static i64 get(const u8* q, usize n, Type* t) {
        if constexpr (target_ptr_size == 4)
            if (handled(t)) return get_ptr(q);
        if (t->kind == TypeKind::Float) {
            f32 f;
            std::memcpy(&f, q, 4);
            return bits(f32_as_f64(f));
        }
        if (t->kind == TypeKind::Double) {
            i64 v;
            std::memcpy(&v, q, 8);
            return v;
        }
        u64 raw;
        switch (n) {
            case 1: raw = q[0]; break;
            case 2: {
                u16 x;
                std::memcpy(&x, q, 2);
                raw = x;
                break;
            }
            case 4: {
                u32 x;
                std::memcpy(&x, q, 4);
                raw = x;
                break;
            }
            default: std::memcpy(&raw, q, 8); break;
        }
        return wrap(i64(raw), t);
    }
    void store(i64 ptr, Type* t, i64 v) {
        usize n = width(t);
        if (!scalar_width(n) && !(n = long_double_width(t))) return (void)fail();
        if (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref) note_escape(ptr, v);
        if (u8* q = at(ptr, n, true)) put(q, n, t, v);
    }
    usize frame_start = 0;
    i64 escaped = -1;
    void note_escape(i64 dst, i64 v) {
        u64 vb = blk_of(v), db = blk_of(dst);
        if (vb < mem.size() && vb >= frame_start && db < frame_start) escaped = std::max(escaped, i64(vb));
    }
    static void put(u8* q, usize n, Type* t, i64 v) {
        if constexpr (target_ptr_size == 4)
            if (handled(t)) return put_ptr(q, v);
        if (t->kind == TypeKind::Float) {
            f32 f = f32_value(dbl(v));
            std::memcpy(q, &f, 4);
            return;
        }
        switch (n) {
            case 1: *q = u8(v); break;
            case 2: {
                auto x = u16(v);
                std::memcpy(q, &x, 2);
                break;
            }
            case 4: {
                auto x = u32(v);
                std::memcpy(q, &x, 4);
                break;
            }
            default: std::memcpy(q, &v, 8); break;
        }
    }
    void copy(i64 dst, i64 src, usize n) {
        if (!n) return;
        raw_read = true;
        u8* s = at(src, n, false);
        raw_read = false;
        if (!s) return;
        u8* d = at(dst, n, true);
        if (!d) return;
        if (blk_of(dst) < frame_start)
            for (usize i = 0; i + target_ptr_size <= n; i += target_ptr_size) {
                i64 w = get_ptr(s + i);
                note_escape(dst, w);
            }
        std::memmove(d, s, n);
    }
    void zero(i64 dst, usize n) {
        if (!n) return;
        if (u8* d = at(dst, n, true)) std::memset(d, 0, n);
    }
    i64 str_addr(i64 idx) {
        auto it = strs.find(idx);
        if (it != strs.end()) return ptr_of(it->second, 0);
        const String& s = (*p->prog_.strings)[idx];
        u64 h = std::hash<StringView>{}(StringView(s));
        if (auto same = str_contents.find(h);
            same != str_contents.end() && (*p->prog_.strings)[same->second.first] == s)
            return strs[idx] = same->second.second, ptr_of(same->second.second, 0);
        u32 b = new_lasting_block(s.size() + 1);
        if (!ok) return 0;
        std::memcpy(data(b), s.data(), s.size());
        mem[b].written = true;
        mem[b].named = true;
        strs[idx] = b;
        str_contents[h] = {idx, b};
        return ptr_of(b, 0);
    }
    bool relocate(Var* v, u32 b) {
        for (const Var::Reloc& r : v->relocs) {
            if (r.string_index < 0 && (!r.target || (r.target == v && !v->global))) return fail(), false;
            i64 s = (r.string_index >= 0 ? str_addr(r.string_index) : var_addr(r.target)) + r.addend;
            if (!ok) return false;
            put_ptr(data(b) + r.offset, s);
        }
        return true;
    }
    i64 var_addr(Var* v) {
        if (v->global) {
            Parser::CeHit& hit = p->ce_hits_[eval_hit_slot(v)];
            if (hit.v == v && hit.gen == hit_gen) return ptr_of(hit.b, 0);
            auto it = globals.find(v);
            if (it != globals.end()) return hit = {v, it->second, hit_gen}, ptr_of(it->second, 0);
            if (v->fold_only && p->ce_wrap_) {
                u32 b = new_lasting_block(v->ty->size);
                if (!ok) return 0;
                std::memcpy(data(b), &v->const_value, min<usize>(8, v->ty->size));
                mem[b].written = mem[b].named = true;
                globals[v] = b;
                return ptr_of(b, 0);
            }
            if (!(v->is_const || v->const_init || v->const_agg || v->ty->kind == TypeKind::Ref) || v->data.size() < v->ty->size
                || (!v->has_init && !v->const_agg)) {
                u32 b = new_lasting_block(v->ty->size);
                if (!ok) return 0;
                mem[b].opaque = true;
                mem[b].mutable_global = !v->is_const && !(v->cv & Var::obj_const);
                mem[b].named = true;
                if (v->weak_undef) [[unlikely]] weak.push_back(b);
                globals[v] = b;
                return ptr_of(b, 0);
            }
            u32 b = new_lasting_block(v->ty->size);
            if (!ok) return 0;
            if (v->ty->size) std::memcpy(data(b), v->data.data(), v->ty->size);
            mem[b].written = true;
            mem[b].named = true;
            mem[b].frozen = true;
            globals[v] = b;
            if (!relocate(v, b)) return 0;
            return ptr_of(b, 0);
        }
        if (!v->alias && !v->in_return_slot)
            if (u32* slot = env_find(v)) return ptr_of(*slot, 0);
        if (v->at_ptr) return load(var_addr(v->at_ptr), v->at_ptr->ty);
        if (Var* a = elided(v)) return a == v ? ret_slot() : var_addr(a);
        u32 b = new_block(width(v->ty));
        if (!ok) return 0;
        if (v->const_agg && v->data.size() >= v->ty->size) {
            if (v->ty->size) std::memcpy(data(b), v->data.data(), v->ty->size);
            mem[b].written = true;
            if (!relocate(v, b)) return 0;
        } else if (v->const_init && v->ty->is_integer()) {
            i64 c = v->const_value;
            std::memcpy(data(b), &c, min<usize>(8, v->ty->size));
            mem[b].written = true;
        } else if (v->ty->needs_zero_init() && (depth > 0 || v->is_temp)) {
            mem[b].written = true;
        } else if (depth == 0 && v->ty->kind == TypeKind::Ref && v->ty->base->size) {
            u32 rb = new_lasting_block(v->ty->base->size);
            if (!ok) return 0;
            mem[rb].check_init = mem[rb].frozen = mem[rb].referent = true;
            mem[rb].is_const = v->is_const;
            put_ptr(data(b), ptr_of(rb, 0));
            mem[b].written = true;
        } else if (depth == 0 && valueless(v->ty)) {
            mem[b].written = true;
        } else if (depth == 0) {
            mem[b].check_init = true;
            mem[b].is_const = v->is_const;
            mem[b].frozen = !v->is_temp;
        }
        temps_seen += v->is_temp != 0;
        env_set(v, b);
        return ptr_of(b, 0);
    }

    static Var* elided(Var* v) {
        Var* a = v;
        while (a->alias) a = a->alias;
        if (a->in_return_slot) return v;
        return a != v ? a : nullptr;
    }
    Func* cur_fn = nullptr;
    i64 ret_slot() {
        if (!cur_fn || cur_fn->params.empty()) return fail(), 0;
        return load(var_addr(cur_fn->params[0]), cur_fn->params[0]->ty);
    }

    i64 addr(Expr* e) {
        if (!ok) return 0;
        switch (e->kind) {
            case ExprKind::Var: return var_addr(e->var);
            case ExprKind::Deref:
                if (e->in_union && e->a->kind == ExprKind::Cast && e->a->a->ty->is_ptr()
                    && (bit_cast_opaque(e->ty) || bit_cast_opaque(e->a->a->ty->base))) {
                    if (trace)
                        stop(here(), "std::bit_cast of a pointer, a union, a volatile or a class holding one is not a "
                                     "constant expression ([bit.cast])");
                    return hard_fail(), 0;
                }
                return eval(e->a);
            case ExprKind::Member:
                if (e->bit_width) return fail(), 0;
                return addr(e->a) + e->ival;
            case ExprKind::Comma: eval(e->a); return addr(e->b);
            case ExprKind::Str: return str_addr(e->ival);
            default:
                if (e->ty->is_aggregate()) return eval(e);
                return fail(), 0;
        }
    }
    static Type* bf_unit(Type* ty) {
        return ty->size == 1   ? Types::uchar_type
            : ty->size == 2 ? Types::ushort_type
            : ty->size == 4 ? Types::uint_type
                            : Types::ulong_type;
    }
    usize bf_bytes(i64 unit, Type* ty) {
        u64 blk = blk_of(unit), off = u32(unit);
        usize n = bf_unit(ty)->size;
        return blk < mem.size() && off < mem[blk].size && mem[blk].size - off < n ? mem[blk].size - off : n;
    }
    u64 bf_raw(i64 unit, Type* ty) {
        usize n = bf_bytes(unit, ty);
        if (n == bf_unit(ty)->size) return u64(load(unit, bf_unit(ty)));
        u64 r = 0;
        if (const u8* q = at(unit, n, false))
            for (usize i = 0; i < n; ++i) r |= u64(q[i]) << (8 * i);
        return r;
    }
    i64 bf_load(i64 unit, Type* ty, u32 width, u32 off) {
        u64 v = bf_raw(unit, ty) >> off << (64 - width);
        return ty->bit_unsigned() ? i64(v >> (64 - width)) : i64(v) >> (64 - width);
    }
    i64 bf_store(i64 unit, Type* ty, u32 width, u32 off, i64 v) {
        u64 mask = (~0ull >> (64 - width)) << off;
        u64 blk = blk_of(unit);
        bool fresh = blk < mem.size() && mem[blk].check_init && !mem[blk].written && !mem[blk].partial;
        raw_read = true;
        u64 old = fresh ? 0 : bf_raw(unit, ty);
        raw_read = false;
        u64 nv = (old & ~mask) | ((u64(v) << off) & mask);
        if (usize n = bf_bytes(unit, ty); n != bf_unit(ty)->size) {
            if (u8* q = at(unit, n, true))
                for (usize i = 0; i < n; ++i) q[i] = u8(nv >> (8 * i));
        } else {
            store(unit, bf_unit(ty), i64(nv));
        }
        return bf_load(unit, ty, width, off);
    }
    void init_list(i64 base, Type* ty, Expr* list) {
        const Vec<Expr*>& items = list->cargs();
        for (usize i = 0; i < items.size() && ok; ++i) {
            Type* et;
            i64 off;
            if (ty->kind == TypeKind::Array) {
                et = ty->base;
                off = i64(i) * et->size;
            } else if (ty->fields_are_members() && i < ty->sd->fields.size()) {
                et = ty->sd->fields[i].ty;
                off = ty->sd->fields[i].offset;
                if (const Field& f = ty->sd->fields[i]; f.bit_width) {
                    if (items[i]->kind == ExprKind::InitList) return (void)fail();
                    i64 v = eval(items[i]);
                    if (ok) bf_store(base + off, et, f.bit_width, f.bit_offset, v);
                    continue;
                }
            } else {
                return (void)fail();
            }
            Expr* a = items[i];
            if (a->kind == ExprKind::InitList) init_list(base + off, et, a);
            else if (a->kind == ExprKind::Str && et->kind == TypeKind::Array) {
                const String& s = (*p->prog_.strings)[a->ival];
                for (usize k = 0; k < s.size() && k < et->size; ++k)
                    store(base + off + i64(k), Types::char_type, s[k]);
            } else if (et->is_aggregate() && overlapped_empty(ty, off, et)) {
                eval(a);
            } else if (et->is_aggregate()) copy(base + off, eval(a), et->size);
            else store(base + off, et, eval(a));
        }
    }
    bool overlapped_empty(Type* outer, i64 off, Type* et) const {
        if (!cxx || !et->is_struct() || !outer || !outer->is_struct() || !outer->sd || !p->empty_class(et))
            return false;
        for (const Field& f : outer->sd->fields)
            if (f.ty && f.ty->size && !(f.ty->is_struct() && p->empty_class(f.ty)) && i64(f.offset) <= off
                && off < i64(f.offset) + i64(f.ty->size))
                return true;
        return false;
    }
    i64 eval(Expr* e) {
        cur = e;
        if (++steps > max_steps) return step_limit(), 0;
        if (e->kind >= ExprKind::Add && e->kind <= ExprKind::Ge) return binary(e);
        switch (e->kind) {
            case ExprKind::Int:
                if (!e->ty->is_float()) return e->ival;
                break;
            case ExprKind::Var:
                if (!e->var->global && !e->ty->is_aggregate() && !no_reads)
                    if (Slot* s = env_slot(e->var)) {
                        if (s->b == reg) {
                            if (e->ty->kind == e->var->ty->kind) return s->val;
                            break;
                        }
                        const Blk& B = mem[s->b];
                        usize n = width(e->ty);
                        if (scalar_width(n) && n <= B.size && !B.opaque && (!B.check_init || B.written))
                            return get(heap.data() + B.off, n, e->ty);
                    }
                break;
            case ExprKind::LogAnd: return truth(e->a) ? truth(e->b) : 0;
            case ExprKind::LogOr: return truth(e->a) ? 1 : truth(e->b);
            case ExprKind::Cond: return truth(e->a) ? eval(e->b) : eval(e->c);
            case ExprKind::Call: return call(e);
            case ExprKind::Cast:
                if (e->ty->is_integer() && e->a->ty->is_integer() && e->ty->kind != TypeKind::Bool) {
                    i64 v = eval(e->a);
                    return addr_ints ? convert(e, v) : wrap(v, e->ty);
                }
                break;
            case ExprKind::Assign:
                if (Slot* r = e->a->kind == ExprKind::Var && cxx ? env_slot(e->a->var) : nullptr; r && r->b == reg
                    && e->a->ty->kind == r->v->ty->kind && e->b->kind != ExprKind::InitList) {
                    usize k = usize(r - env.data());
                    i64 v = eval(e->b);
                    if (!ok) return 0;
                    r = &env[k];
                    if (r->b == reg) return r->val = norm(r->v->ty, v), v;
                    store(ptr_of(r->b, 0), e->a->ty, v);
                    return ok ? norm(e->a->ty, v) : 0;
                }
                break;
            case ExprKind::PreInc:
            case ExprKind::PostInc:
                if (Slot* r = e->a->kind == ExprKind::Var && cxx ? env_slot(e->a->var) : nullptr; r && r->b == reg
                    && e->ty == e->a->ty && e->a->ty->kind == r->v->ty->kind) {
                    i64 old = r->val, nv = incremented(e, old);
                    if (ok) r->val = norm(r->v->ty, nv);
                    return e->kind == ExprKind::PreInc ? nv : old;
                }
                break;
            default: break;
        }
        return eval_rest(e);
    }
    [[gnu::noinline]] i64 eval_rest(Expr* e) {
        switch (e->kind) {
            case ExprKind::Int:
                return e->ty->is_float() ? fval(f64(e->ival), e->ty) : e->ival;
            case ExprKind::Float: return fval(e->fval, e->ty);
            case ExprKind::Str: return str_addr(e->ival);
            case ExprKind::Var:
                if (no_reads && !e->ty->is_aggregate()) return fail(), 0;
                if (!e->var->global && !e->ty->is_aggregate())
                    if (u32* slot = env_find(e->var)) return load_of(e, ptr_of(*slot, 0));
                [[fallthrough]];
            case ExprKind::Deref:
            case ExprKind::Member: {
                if (e->kind == ExprKind::Member && e->bit_width) {
                    i64 unit = addr(e->a) + e->ival;
                    return ok ? bf_load(unit, e->ty, e->bit_width, e->bit_offset) : 0;
                }
                i64 a = addr(e);
                if (e->ty->is_aggregate() || !ok) return a;
                if (no_reads) return fail(), 0;
                return load_of(e, a);
            }
            case ExprKind::AddrOf: return addr(e->a);
            case ExprKind::Cast: {
                if (e->ty->kind == TypeKind::Void) {
                    eval(e->a);
                    return 0;
                }
                if (ptr_to_int(e)) return fail(), 0;
                return convert(e, eval(e->a));
            }
            case ExprKind::Neg: {
                i64 v = eval(e->a);
                if (addr_ints && blk_of(v) < mem.size()) [[unlikely]]
                    return fail(), 0;
                return negated(e, v);
            }
            case ExprKind::BitNot: {
                i64 v = eval(e->a);
                if (addr_ints && blk_of(v) < mem.size()) [[unlikely]]
                    return fail(), 0;
                return wrap(~v, e->ty);
            }
            case ExprKind::LogNot: {
                i64 v = eval(e->a);
                if (e->a->ty->is_ptr() && weak_addr(v)) [[unlikely]]
                    return weak_test();
                return e->a->ty->is_float() ? dbl(v) == 0 : v == 0;
            }
            case ExprKind::Comma: eval(e->a); return eval(e->b);
            case ExprKind::StmtExpr: {
                Flow f = e->stmt->kind == StmtKind::Block ? exec_items(e->stmt) : exec(e->stmt);
                if (f != Next) return fail(), 0;
                return e->a ? eval(e->a) : 0;
            }
            case ExprKind::Assign: {
                if (!cxx) return fail(), 0;
                if (e->b->kind == ExprKind::InitList) {
                    i64 dst = addr(e->a);
                    if (e->a->kind == ExprKind::Member && overlapped_empty(e->a->a->ty, e->a->ival, e->a->ty)) return dst;
                    zero(dst, e->a->ty->size);
                    init_list(dst, e->a->ty, e->b);
                    return dst;
                }
                if (e->ty->is_aggregate()) {
                    i64 src = eval(e->b);
                    i64 dst = addr(e->a);
                    if (!(e->a->kind == ExprKind::Member && overlapped_empty(e->a->a->ty, e->a->ival, e->ty)))
                        copy(dst, src, e->ty->size);
                    return dst;
                }
                if (e->a->kind == ExprKind::Member && e->a->bit_width) {
                    i64 v = eval(e->b);
                    i64 unit = addr(e->a->a) + e->a->ival;
                    return ok ? bf_store(unit, e->a->ty, e->a->bit_width, e->a->bit_offset, v) : 0;
                }
                i64 v = eval(e->b);
                Slot* r = nullptr;
                if (Blk* B = ok ? local_block(e->a, width(e->a->ty), &r) : nullptr) {
                    B->written = true;
                    put(heap.data() + B->off, width(e->a->ty), e->a->ty, v);
                    return v;
                }
                if (r) return r->val = norm(r->v->ty, v), v;
                i64 a = addr(e->a);
                acc = e->a;
                store(a, e->a->ty, v);
                acc = nullptr;
                return v;
            }
            case ExprKind::PreInc:
            case ExprKind::PostInc: {
                if (!cxx) return fail(), 0;
                if (e->a->kind == ExprKind::Member && e->a->bit_width) {
                    i64 unit = addr(e->a->a) + e->a->ival;
                    if (!ok) return 0;
                    i64 old = bf_load(unit, e->ty, e->a->bit_width, e->a->bit_offset);
                    i64 nv = bf_store(unit, e->ty, e->a->bit_width, e->a->bit_offset, old + e->ival);
                    return e->kind == ExprKind::PreInc ? nv : old;
                }
                usize n = width(e->ty);
                if (Blk* B = e->ty == e->a->ty ? local_block(e->a, n) : nullptr; B && (!B->check_init || B->written)) {
                    u8* q = heap.data() + B->off;
                    i64 old = get(q, n, e->ty), nv = incremented(e, old);
                    if (ok) put(q, n, e->ty, nv);
                    return e->kind == ExprKind::PreInc ? nv : old;
                }
                i64 a = addr(e->a);
                i64 old = load(a, e->ty);
                i64 nv = incremented(e, old);
                store(a, e->ty, nv);
                return e->kind == ExprKind::PreInc ? nv : old;
            }
            case ExprKind::Sqrt: return bits(std::sqrt(dbl(eval(e->a))));
            case ExprKind::Fma: {
                f64 x = dbl(eval(e->args()[0])), y = dbl(eval(e->args()[1]));
                return bits(std::fma(x, y, dbl(eval(e->args()[2]))));
            }
            case ExprKind::FRound: {
                f64 x = dbl(eval(e->a));
                int m = int(e->ival & 7);
                return bits(m == 1 ? std::floor(x) : m == 2 ? std::ceil(x) : m == 3 ? std::trunc(x) : std::nearbyint(x));
            }
            case ExprKind::Ovf: {
                i64 x = eval(e->a), y = eval(e->b);
                if (!ok) return 0;
                bool wide = e->a->ty->size == 8, uns = e->a->ty->is_unsigned();
                int op = int(e->ival & 3);
                if (uns) {
                    u64 a = wide ? u64(x) : u32(x), b = wide ? u64(y) : u32(y), r;
                    bool o = op == 0 ? __builtin_add_overflow(a, b, &r) : op == 1 ? __builtin_sub_overflow(a, b, &r)
                                                                                  : __builtin_mul_overflow(a, b, &r);
                    return o || (!wide && r > 0xffffffffu);
                }
                if (!wide) x = i32(x), y = i32(y);
                i64 r;
                bool o = op == 0 ? __builtin_add_overflow(x, y, &r) : op == 1 ? __builtin_sub_overflow(x, y, &r)
                                                                              : __builtin_mul_overflow(x, y, &r);
                return o || (!wide && (r < INT32_MIN || r > INT32_MAX));
            }
            case ExprKind::Syscall:
                if (asm_kind(e) == AsmOp::X87 && e->args().size() == 4) return x87(e);
                if (asm_imm_kind(e->ival) == AsmOp::ConstantP) return 0;
                if (asm_imm_kind(e->ival) == AsmOp::AsmStmt) {
                    if (trace) stop(e->loc, "inline assembly is not a constant expression");
                    return hard_fail(), 0;
                }
                return fail(), 0;
            default: return fail(), 0;
        }
    }
    i64 x87(Expr* e) {
        auto op = static_cast<X87Op>(asm_arg(e));
        i64 pa = eval(e->args()[1]), pb = eval(e->args()[2]), pr = eval(e->args()[3]);
        if (!ok) return 0;
        auto get = [&](i64 p, X87Bits* v) {
            const u8* q = at(p, 10, false);
            if (!q) return false;
            std::memcpy(&v->m, q, 8);
            std::memcpy(&v->se, q + 8, 2);
            return true;
        };
        auto put = [&](X87Bits v) {
            u8* q = at(pr, 10, true);
            if (!q) return fail(), i64{0};
            std::memcpy(q, &v.m, 8);
            std::memcpy(q + 8, &v.se, 2);
            return i64{0};
        };
        auto to_fp = [&](const X87Bits& v, f64 max, const SfFormat& f, f64* out) {
            if (v.top_exponent()) return *out = x87_to_f64(v), !v.nan() || p->rt_folding_;
            u64 m = sf_round(false, v.m, 0, std::max<i64>(v.se & 0x7FFF, 1) - 16383 - 127, false, f).lo;
            f64 d;
            if (f.p == 24) d = std::bit_cast<float>(u32(m));
            else d = std::bit_cast<f64>(m);
            return *out = v.se & 0x8000 ? -d : d, d <= max || p->rt_folding_;
        };
        X87Bits a, b, r;
        switch (op) {
            case X87Op::Add:
            case X87Op::Sub:
            case X87Op::Mul:
            case X87Op::Div: {
                if (!get(pa, &a) || !get(pb, &b)) return 0;
                char c = op == X87Op::Add ? '+' : op == X87Op::Sub ? '-' : op == X87Op::Mul ? '*' : '/';
                if (!x87_fold(c, a, b, &r)) return fail(), 0;
                auto top = [](X87Bits v) { return v.top_exponent(); };
                bool by_zero = c == '/' && !b.m && !(b.se & 0x7FFF);
                if (top(r) && !p->rt_folding_ && (r.m != u64{1} << 63 || (!top(a) && !top(b) && !by_zero))) return fail(), 0;
                return put(r);
            }
            case X87Op::Neg:
                if (!get(pa, &a)) return 0;
                a.se ^= 0x8000;
                return put(a);
            case X87Op::Cmp:
            case X87Op::CmpSig: {
                if (!get(pa, &a) || !get(pb, &b)) return 0;
                return x87_cmp(a, b);
            }
            case X87Op::FromI64: {
                const u8* q = at(pa, 8, false);
                if (!q) return 0;
                i64 v;
                std::memcpy(&v, q, 8);
                return put(x87_from_u64(v < 0 ? 0 - u64(v) : u64(v), v < 0));
            }
            case X87Op::FromF64:
            case X87Op::FromF32: {
                const u8* q = at(pa, op == X87Op::FromF64 ? 8 : 4, false);
                if (!q) return 0;
                f64 d;
                if (op == X87Op::FromF64) {
                    std::memcpy(&d, q, 8);
                } else {
                    float f;
                    std::memcpy(&f, q, 4);
                    d = f;
                }
                return put(x87_from_double(d));
            }
            case X87Op::ToF64:
            case X87Op::ToF32: {
                if (!get(pa, &a)) return 0;
                f64 d;
                bool f64r = op == X87Op::ToF64;
                if (!(f64r ? to_fp(a, 0x1.fffffffffffffp1023, {53, 1023}, &d) : to_fp(a, 0x1.fffffep127, {24, 127}, &d)))
                    return fail(), 0;
                u8* q = at(pr, f64r ? 8 : 4, true);
                if (!q) return 0;
                if (f64r) {
                    std::memcpy(q, &d, 8);
                } else {
                    float f = float(d);
                    std::memcpy(q, &f, 4);
                }
                return 0;
            }
            case X87Op::ToI64: {
                if (!get(pa, &a)) return 0;
                i64 ex = (a.se & 0x7FFF) - 16383;
                bool neg = a.se & 0x8000;
                if ((a.se & 0x7FFF) == 0x7FFF || ex > 63 || (ex == 63 && !(neg && a.m == u64{1} << 63))) {
                    if (trace) stop(here(), "the value is out of the integer type's range");
                    return hard_fail(), 0;
                }
                u64 v = ex < 0 ? 0 : a.m >> (63 - ex);
                u8* q = at(pr, 8, true);
                if (!q) return 0;
                i64 w = i64(neg ? 0 - v : v);
                std::memcpy(q, &w, 8);
                return 0;
            }
            default: return fail(), 0;
        }
    }
    bool truth(Expr* e) {
        i64 v = eval(e);
        if (e->ty->is_ptr() && weak_addr(v)) [[unlikely]]
            return weak_test();
        return e->ty->is_float() ? dbl(v) != 0 : v != 0;
    }
    i64 convert(Expr* e, i64 v) {
        Type* from = e->a->ty;
        if (e->ty->is_float())
            return fval(
                from->is_float() ? dbl(v) : int_to_fp(v, from->is_unsigned() && from->size == 8, e->ty->kind == TypeKind::Float),
                e->ty
            );
        if (from->is_float()) {
            f64 d = dbl(v);
            if (e->ty->kind == TypeKind::Bool) return d != 0;
            if (e->ty->is_integer() && user_ub()
                && !fp_fits_int(d, e->ty->bitw ? e->ty->bitw : e->ty->size * 8, e->ty->is_unsigned()))
                return undefined(e, cfmt("%g is out of the range of '%s'", d, Types::str(e->ty).c_str()));
            if (!(d > -9.3e18 && d < 1.85e19) && cxx) return fail(), 0;
            return wrap(fp_to_int(d, e->ty->size, e->ty->is_unsigned()), e->ty);
        }
        if (e->ty->kind == TypeKind::Bool) return from->is_ptr() && weak_addr(v) ? weak_test() : v != 0;
        if (from->is_ptr() != e->ty->is_ptr()) [[unlikely]] {
            if (from->is_ptr() && from->base->kind == TypeKind::Func) v = fn_block(v);
            if (from->is_ptr() && blk_of(v) < mem.size() && mem[blk_of(v)].named && depth == 0) {
                if (e->ty->size < target_ptr_size) return fail(), 0;
                addr_ints = true;
            }
        }
        if (addr_ints && e->ty->size < target_ptr_size && blk_of(v) < mem.size()) return fail(), 0;
        return wrap(v, e->ty);
    }
    i64 fn_block(i64 id) {
        if (id == 0) return 0;
        if (auto it = fn_blocks.find(id); it != fn_blocks.end()) return ptr_of(it->second, 0);
        u32 b = new_lasting_block(0);
        if (!ok) return 0;
        mem[b].opaque = true;
        mem[b].named = true;
        fn_blocks[id] = b;
        return ptr_of(b, 0);
    }
    [[gnu::noinline]] bool int_addr_ok(const Expr* e, i64 a, i64 b) const {
        u64 ba = blk_of(a), bb = blk_of(b);
        bool A = ba < mem.size(), B = bb < mem.size();
        if (!A && !B) return true;
        switch (e->kind) {
            case ExprKind::Add: return !(A && B);
            case ExprKind::Sub: return !B || ba == bb;
            case ExprKind::Eq:
            case ExprKind::Ne: return true;
            case ExprKind::Lt:
            case ExprKind::Le:
            case ExprKind::Gt:
            case ExprKind::Ge: return ba == bb || (cur_fn && cur_fn->runtime);
            case ExprKind::BitAnd: return !(A && B) && ((A ? b : a) == 0 || (A ? b : a) == -1);
            case ExprKind::BitOr: return !(A && B) && (A ? b : a) == 0;
            default: return false;
        }
    }
    i64 operand(Expr* x) {
        if (steps >= max_steps) return eval(x);
        if (x->kind == ExprKind::Int && !x->ty->is_float()) return ++steps, x->ival;
        if (x->kind == ExprKind::Var && !x->var->global && !x->ty->is_aggregate() && !no_reads)
            if (Slot* s = env_slot(x->var); s && (s->b != reg || x->ty->kind == x->var->ty->kind)) {
                if (s->b == reg) return ++steps, cur = x, s->val;
                const Blk& B = mem[s->b];
                usize n = width(x->ty);
                if (scalar_width(n) && n <= B.size && !B.opaque && (!B.check_init || B.written))
                    return ++steps, cur = x, get(heap.data() + B.off, n, x->ty);
            }
        return eval(x);
    }
    i64 binary(Expr* e) {
        bool cmp = e->kind >= ExprKind::Eq && e->kind <= ExprKind::Ge;
        Type* ot = cmp ? e->a->ty : e->ty;
        auto side = [&](Expr* x) {
            return cmp && from_ptr(x) && x->ty->size >= target_ptr_size && x->a->ty->base->kind != TypeKind::Func
                ? operand(x->a) : operand(x);
        };
        i64 a = side(e->a), b = side(count_or_b(e));
        if (!ok) return 0;
        if (!ot->is_float() && !ot->is_ptr() && !e->a->ty->is_ptr() && !e->b->ty->is_ptr()
            && !(((cmp && e->kind >= ExprKind::Lt) || e->kind == ExprKind::Sub) && from_ptr(e->a)))
            return binop_int(e, a, b);
        return binop(e, ot, a, b);
    }
    static Expr* count_or_b(Expr* e) {
        Expr* c = e->b;
        if ((e->kind == ExprKind::Shl || e->kind == ExprKind::Shr) && c->kind == ExprKind::Cast && c->in_union && c->a
            && c->a->ty->is_integer() && c->a->ty->size > c->ty->size)
            return c->a;
        return c;
    }
    i64 binop(Expr* e, Type* ot, i64 a, i64 b) {
        if (ot->is_float()) {
            f64 x = dbl(a), y = dbl(b), r;
            switch (e->kind) {
                case ExprKind::Add: r = x + y; break;
                case ExprKind::Sub: r = x - y; break;
                case ExprKind::Mul: r = x * y; break;
                case ExprKind::Div:
                    if (y == 0 && user_ub()) return div_zero(e), 0;
                    r = x / y;
                    break;
                case ExprKind::Eq: return x == y;
                case ExprKind::Ne: return x != y;
                case ExprKind::Lt: return x < y;
                case ExprKind::Le: return x <= y;
                case ExprKind::Gt: return x > y;
                case ExprKind::Ge: return x >= y;
                default: return fail(), 0;
            }
            if (std::isnan(r) && !std::isnan(x) && !std::isnan(y)) {
                bool neg = (e->kind == ExprKind::Mul || e->kind == ExprKind::Div) && std::signbit(x) != std::signbit(y);
                r = neg ? -__builtin_nan("") : __builtin_nan("");
            }
            return fval(r, e->ty);
        }
        if (ot->is_ptr() || e->a->ty->is_ptr() || e->b->ty->is_ptr()) {
            i64 sum = i64(u64(a) + u64(b));
            i64 diff = i64(u64(a) - u64(b));
            switch (e->kind) {
                case ExprKind::Add: return in_object(e, e->a->ty->is_ptr() ? a : b, sum);
                case ExprKind::Sub:
                    if (e->a->ty->is_ptr() && e->b->ty->is_ptr()) return ((a ^ b) >> 32) ? (fail(), 0) : diff;
                    return in_object(e, a, diff);
                case ExprKind::Eq:
                case ExprKind::Ne:
                    if (may_be_same(a, b)) return fail(), 0;
                    identity |= addresses(a, b);
                    if (weak_addr(a) != weak_addr(b)) [[unlikely]]
                        return weak_test();
                    return (a == b) == (e->kind == ExprKind::Eq);
                case ExprKind::Lt:
                case ExprKind::Le:
                case ExprKind::Gt:
                case ExprKind::Ge:
                    if (((a ^ b) >> 32) && user_ub()) return undefined(e, "comparison of pointers to different objects");
                    identity |= addresses(a, b);
                    return e->kind == ExprKind::Lt ? a < b : e->kind == ExprKind::Le ? a <= b
                         : e->kind == ExprKind::Gt ? a > b : a >= b;
                default: return fail(), 0;
            }
        }
        if (e->kind >= ExprKind::Lt && e->kind <= ExprKind::Ge && ((a ^ b) >> 32) && from_ptr(e->a) && from_ptr(e->b)
            && user_ub())
            return undefined(e, "comparison of pointers to different objects");
        if (e->kind == ExprKind::Sub && ((a ^ b) >> 32) && from_ptr(e->a) && from_ptr(e->b))
            return user_ub() ? undefined(e, "subtraction of pointers to different objects") : (fail(), 0);
        return binop_int(e, a, b);
    }
    i64 in_object(Expr* e, i64 base, i64 r) {
        u64 blk = blk_of(base);
        if (blk >= mem.size() || !mem[blk].size || !user_ub()) return r;
        i64 off = i64(u64(r) - u64(ptr_of(u32(blk), 0)));
        if (blk_of(r) == blk && off >= 0 && off <= i64(mem[blk].size)) return r;
        usize elem = e->ty->is_ptr() && e->ty->base->size ? e->ty->base->size : 1;
        return undefined(e, "pointer arithmetic to " + access_text(blk, off, elem));
    }
    bool addresses(i64 a, i64 b) const {
        u64 ba = blk_of(a), bb = blk_of(b);
        return a && b && ba < mem.size() && bb < mem.size() && (ba != bb || mem[ba].named);
    }
    static bool from_ptr(const Expr* x) { return x->kind == ExprKind::Cast && x->a->ty->is_ptr(); }
    i64 binop_int(Expr* e, i64 a, i64 b) {
        if (addr_ints && !int_addr_ok(e, a, b)) [[unlikely]]
            return fail(), 0;
        switch (e->kind) {
            case ExprKind::BitAnd: return wrap(a & b, e->ty);
            case ExprKind::BitOr: return wrap(a | b, e->ty);
            case ExprKind::BitXor: return wrap(a ^ b, e->ty);
            case ExprKind::Eq:
            case ExprKind::Ne:
                if (may_be_same(a, b)) return fail(), 0;
                identity |= addresses(a, b);
                if (weak_addr(a) != weak_addr(b)) [[unlikely]]
                    return weak_test();
                return (a == b) == (e->kind == ExprKind::Eq);
            default: break;
        }
        Type *ta = e->a->ty, *tb = e->b->ty;
        bool u = uns(ta) || (tb != ta && uns(tb));
        u64 ua = u64(a), ub = u64(b);
        if (ta->size == 4 && u) ua = u32(a), ub = u32(b);
        switch (e->kind) {
            case ExprKind::Add:
            case ExprKind::Sub:
            case ExprKind::Mul: {
                IntOp r = int_op(e->kind == ExprKind::Add ? '+' : e->kind == ExprKind::Sub ? '-' : '*', i64(ua),
                                 i64(ub), u, e->ty->bitw ? e->ty->bitw : e->ty->size * 8);
                if (r.ub && e->ty->is_integer() && (e->ty->size == 4 || e->ty->size == 8 || e->ty->bitw) && !uns(e->ty)
                    && user_ub())
                    return overflowed(e, a, b), 0;
                return wrap(r.v, e->ty);
            }
            case ExprKind::Lt: return u ? ua < ub : a < b;
            case ExprKind::Le: return u ? ua <= ub : a <= b;
            case ExprKind::Gt: return u ? ua > ub : a > b;
            case ExprKind::Ge: return u ? ua >= ub : a >= b;
            default: return binop_div_shift(e, a, b, u, ua, ub);
        }
    }
    [[gnu::noinline]] i64 binop_div_shift(Expr* e, i64 a, i64 b, bool u, u64 ua, u64 ub) {
        ExprKind k = e->kind;
        bool div = k == ExprKind::Div || k == ExprKind::Rem, neg = b < 0 && !count_or_b(e)->ty->is_unsigned();
        u32 w = e->ty->bitw ? e->ty->bitw : e->ty->size * 8;
        IntOp r = int_op(k == ExprKind::Div ? '/' : k == ExprKind::Rem ? '%' : k == ExprKind::Shl ? 'l' : 'r',
                         u ? i64(ua) : a, u && div ? i64(ub) : b, u, w, neg);
        if (!r.ub) return wrap(r.v, e->ty);
        if (div && !b) return div_zero(e), 0;
        if ((!user_ub() && (div || (cur_fn && cur_fn->runtime) || !(p->ice_ub_ |= p->ice_))) || !e->ty->is_integer())
            return k == ExprKind::Div && a == INT64_MIN ? (fail(), 0) : wrap(r.v, e->ty);
        String ty = e->ty->bitw ? cfmt("%s_BitInt(%u)", e->ty->is_unsigned() ? "unsigned " : "", w) : Types::str(e->ty);
        if (div)
            return undefined(e, cfmt("signed overflow: %lld %s -1 does not fit in '%s'", static_cast<long long>(a),
                                     k == ExprKind::Div ? "/" : "%", ty.c_str()));
        return undefined(e, cfmt("shift count %s is %s",
                                 neg ? cfmt("%lld", static_cast<long long>(b)).c_str()
                                     : cfmt("%llu", static_cast<unsigned long long>(b)).c_str(),
                                 neg ? "negative" : cfmt("not less than the width %u of '%s'", w, ty.c_str()).c_str()));
    }
    bool user_ub() const { return (cxx || p->c_constexpr_init_) && !p->ce_wrap_ && (!cur_fn || !cur_fn->runtime); }
    static bool is_min(const Type* t, i64 v) {
        return t->is_integer() && !t->is_unsigned() && (t->size == 4 ? v == INT32_MIN : t->size == 8 && v == INT64_MIN);
    }
    [[gnu::noinline]] i64 undefined(Expr* e, const String& what) {
        if (trace) stop(e->loc, what);
        return hard_fail(), 0;
    }
    [[gnu::noinline]] bool div_zero(Expr* e) {
        if (trace) {
            String d = expr_text(e->b);
            stop(e->loc, d.empty() || e->b->kind == ExprKind::Int ? String("division by zero")
                                                                  : "division by zero ('" + d + "' is 0)");
        }
        return hard_fail();
    }
    [[gnu::noinline]] bool overflowed(Expr* e, i64 a, i64 b) {
        if (trace) {
            const char* op = e->kind == ExprKind::Add ? "+" : e->kind == ExprKind::Sub ? "-" : "*";
            stop(e->loc, cfmt("signed overflow: %lld %s %lld does not fit in '%s'", static_cast<long long>(a), op,
                                static_cast<long long>(b),
                              (e->ty->bitw ? cfmt("_BitInt(%u)", e->ty->bitw) : Types::str(e->ty)).c_str()));
        }
        return hard_fail();
    }
    struct Args {
        i64* p;
        usize n;
        usize size() const { return n; }
        i64& operator[](usize k) const { return p[k]; }
    };
    Vec<i64> argstack{};
    bool native(Func* f, Args v, i64* out) {
        StringView n = interner().name(f->name);
        if (n.empty()) return false;
        switch (n[0]) {
            case '_': case 'm': case 'c': case 'f': case 'r': case 's': case 'i': break;
            case 'o':
                if (n.starts_with("operator new") || n.starts_with("operator delete")) break;
                return f->ce_plain = !f->ty->variadic, false;
            default: return f->ce_plain = !f->ty->variadic, false;
        }
        if (n == "__builtin_trap" || n == "__builtin_unreachable") {
            if (trace) stop(here(), "'" + String(n) + "()' is not a constant expression");
            return hard_fail();
        }
        if (n == "malloc" || n == "__ftl_alloc" || n == "__ftl_alloc_exc" || n == "__ftl_alloc_raw"
            || n == "__ftl_malloc_slow" || n == "operator new" || n == "operator new[]") {
            if (v.size() != 1 && !(v.size() == 2 && n.starts_with("operator new"))) return fail();
            if (v[0] < 0) return limit("an allocation of a negative size");
            *out = ptr_of(new_heap_block(usize(v[0])), 0);
            return true;
        }
        if (n == "calloc") {
            i64 size = 0;
            if (v.size() != 2 || v[0] < 0 || v[1] < 0 || __builtin_mul_overflow(v[0], v[1], &size)) return fail();
            *out = ptr_of(new_heap_block(usize(size)), 0);
            return true;
        }
        bool regrow = f->name == p->hook(HookId::rt_vec_regrow);
        if ((regrow || f->name == p->hook(HookId::rt_vec_reserve)) && v.size() == 3) {
            i64 data_off = p->vec_off(HookId::vec_data), cap_off = p->vec_off(HookId::vec_cap);
            i64 cap = load(v[0] + cap_off, Types::long_type);
            i64 cnt = load(v[0] + p->vec_off(HookId::vec_size), Types::long_type);
            *out = 0;
            if (!ok || v[1] <= cap) return ok;
            i64 c = regrow ? v[1] : std::max(cnt * 2, v[1]);
            i64 bytes;
            if (c < 0 || v[2] <= 0 || __builtin_mul_overflow(c, v[2], &bytes)) return fail();
            u32 b = new_heap_block(usize(bytes));
            if (!ok) return false;
            mem[b].written = true;
            i64 np = ptr_of(b, 0), op = load(v[0] + data_off, Types::char_ptr_type);
            if (op && cnt) copy(np, op, usize(cnt * v[2]));
            if (!free_block(op)) return false;
            store(v[0] + data_off, Types::char_ptr_type, np);
            store(v[0] + cap_off, Types::long_type, c);
            return ok;
        }
        if (n == "free" || n == "__ftl_free_later" || n == "operator delete" || n == "operator delete[]") {
            *out = 0;
            return v.size() == 0 || free_block(v[0]);
        }
        //@names-reported (called by the software floating types' functions only)
        if (n == "fegetround" || n == "fegetexcept" || n == "feraiseexcept") return *out = 0, true;
        //@end
        if (n == "__ftl_divlu" && v.size() == 4) {
            u64 hi = u64(v[0]), d = u64(v[2]);
            if (!d || hi >= d) return fail();
            unsigned __int128 num = u128(hi) << 64 | u64(v[1]);
            store(v[3], Types::ulong_type, i64(u64(num % d)));
            *out = i64(u64(num / d));
            return ok;
        }
        if ((n == "__ftl_str_usable" || n == "malloc_usable_size") && v.size() == 1) {
            u64 b = blk_of(v[0]);
            if (b >= mem.size() || u32(v[0]) > mem[b].size) return fail();
            *out = mem[b].size - u32(v[0]);
            return true;
        }
        if (n == "realloc") {
            if (v.size() != 2) return fail();
            u32 b = new_heap_block(usize(v[1]));
            if (!ok) return false;
            if (v[0]) {
                u64 ob = blk_of(v[0]);
                if (ob >= mem.size()) return fail();
                usize n2 = min<usize>(mem[ob].size - u32(v[0]), usize(v[1]));
                copy(ptr_of(b, 0), v[0], n2);
                if (!free_block(v[0])) return false;
            }
            *out = ptr_of(b, 0);
            return true;
        }
        if ((n == "memcpy" || n == "memmove") && v.size() == 3) {
            copy(v[0], v[1], usize(v[2]));
            *out = v[0];
            return true;
        }
        if (n == "memset" && v.size() == 3) {
            if (v[2]) {
                u8* d = at(v[0], usize(v[2]), true);
                if (d) std::memset(d, int(v[1]), usize(v[2]));
            }
            *out = v[0];
            return true;
        }
        auto byte = [&](i64 p) -> int {
            u8* c = at(p, 1, false);
            return c ? *c : -1;
        };
        auto first_diff = [&](i64 x, i64 y, i64 len, i64& k) {
            for (k = 0; k < len; ++k) {
                int a = byte(x + k), b = a < 0 ? -1 : byte(y + k);
                if (b < 0) return false;
                if (a != b) break;
            }
            return true;
        };
        auto in_set = [&](int c, i64 set, i64 m, bool& hit) {
            for (i64 k = 0; k < m; ++k) {
                int d = byte(set + k);
                if (d < 0) return false;
                if (c == d) return hit = true;
            }
            return hit = false, true;
        };
        if (n == "strlen" && v.size() == 1) {
            i64 k = 0;
            for (int c; (c = byte(v[0] + k)); ++k)
                if (c < 0) return false;
            *out = k;
            return true;
        }
        if ((n == "memchr" || n == "__ftl_memchr_long") && v.size() == 3) {
            *out = 0;
            for (i64 k = 0; k < v[2]; ++k) {
                int c = byte(v[0] + k);
                if (c < 0) return false;
                if (c == u8(v[1])) return *out = v[0] + k, true;
            }
            return true;
        }
        if (n == "memcmp" && v.size() == 3) {
            i64 k;
            if (!first_diff(v[0], v[1], v[2], k)) return false;
            *out = k < v[2] ? byte(v[0] + k) - byte(v[1] + k) : 0;
            return true;
        }
        if ((n == "__ftl_mismatch32" || n == "__ftl_mismatch16" || n == "__ftl_memeq32") && v.size() == 3) {
            i64 k;
            if (!first_diff(v[0], v[1], v[2], k)) return false;
            *out = n == "__ftl_memeq32" ? k == v[2] : k;
            return true;
        }
        if ((n == "__ftl_find_any32" && v.size() == 5) || (n == "__ftl_rfind_any32" && v.size() == 4)) {
            bool forward = v.size() == 5;
            for (i64 i = v[1]; forward ? i < v[2] : i >= 0; i += forward ? 1 : -1) {
                int c = byte(v[0] + i);
                bool hit;
                if (c < 0 || !in_set(c, v[forward ? 3 : 2], v[forward ? 4 : 3], hit)) return false;
                if (hit) return *out = i, true;
                if (++steps > max_steps) return step_limit();
            }
            return *out = -1, true;
        }
        if (n == "__ftl_find_swar" && v.size() == 5) {
            for (i64 i = v[3]; i <= v[4]; ++i) {
                i64 k;
                if (!first_diff(v[0] + i, v[1], v[2], k)) return false;
                if (k == v[2]) return *out = i, true;
                if (++steps > max_steps) return step_limit();
            }
            return *out = -1, true;
        }
        if (f->name == p->hook(HookId::rt_contract_violation) && v.size() == 6) {
            if (((v[5] >> 4) & 15) == ContractObserve) return *out = 0, true;
            static constexpr const char* what[] = {"", "precondition", "postcondition", "assertion"};
            if (trace) stop(here(), cfmt("contract %s is false in a constant expression", what[v[5] & 3]));
            return hard_fail();
        }
        if (f->name == p->hook(HookId::rt_contract_stop)) {
            if (trace) stop(here(), "a contract is false in a constant expression");
            return hard_fail();
        }
        if (n == "__builtin_is_constant_evaluated" || n == "is_constant_evaluated") {
            *out = 1;
            return true;
        }
        return f->ce_plain = !f->ty->variadic, false;
    }
    u32 decl_block(Var* v) {
        if (u32* slot = env_find(v); slot && mem[*slot].size == std::max<usize>(width(v->ty), 1)) {
            u32 b = *slot;
            mem[b] = Blk{mem[b].off, mem[b].size};
            std::memset(data(b), 0, mem[b].size);
            return b;
        }
        u32 b = new_block(width(v->ty));
        if (ok) env_set(v, b);
        return b;
    }
    u32 start(u8 kind, Expr* e, Type* t, Var* v) {
        u32 b = kind ? new_block(kind == 1 ? t->size : v->ty->size) : 0;
        if (!ok) return 0;
        if (kind == 1) {
            if (e->kind == ExprKind::InitList) init_list(ptr_of(b, 0), t, e);
            else copy(ptr_of(b, 0), eval(e), t->size);
            return b;
        }
        if (kind == 2) {
            mem[b].written = true;
            if (v->global) globals[v] = b;
            else env_set(v, b);
        }
        eval(e);
        return b;
    }
    bool program_data(Type* t) {
        while (t->kind == TypeKind::Array) t = t->base;
        if (t->is_arith() || t->is_ptr()) return true;
        if (!t->is_struct() || !t->sd || !t->sd->def_pos || p->runtime_at(t->sd->def_pos) || t->needs_zero_init()
            || !t->sd->bases.empty() || t->sd->class_id >= 0)
            return false;
        return std::ranges::all_of(t->sd->fields, [&](const Field& f) { return program_data(f.ty); });
    }
    static bool valueless(Type* t) {
        while (t->kind == TypeKind::Array) t = t->base;
        if (!t->is_struct() || !t->sd || t->sd->polymorphic || !t->sd->vbases.empty() || t->needs_zero_init()) return false;
        return std::ranges::all_of(t->sd->fields, [](const Field& f) { return valueless(f.ty); })
            && std::ranges::all_of(t->sd->bases, [](const auto& x) { return valueless(x.ty); });
    }
    void uninit_check(u32 b, Stmt* s) {
        Type* t = s->var->ty;
        if (!s->clist().empty()) return;
        if (!s->expr && (t->is_arith() || t->is_ptr())) mem[b].check_init = true;
        else if ((!s->expr || s->expr->kind == ExprKind::Int) && t->is_aggregate() && user_ub() && mem[b].size
                 && program_data(t)) {
            mem[b].check_init = mem[b].partial = true;
            if (inited.size() < heap.size()) inited.resize(heap.size());
            std::memset(inited.data() + mem[b].off, 0, mem[b].size);
        }
    }
    bool ptr_to_int(const Expr* e) const {
        return p->ce_no_ptr_int_ && e->ty->is_integer() && e->ty->kind != TypeKind::Bool
            && e->a->ty->kind == TypeKind::Ptr && !e->a->ty->nullp && !e->a->ty->mem_of;
    }
    i64 negated(Expr* e, i64 v) {
        if (e->ty->is_float()) return fval(-dbl(v), e->ty);
        if (is_min(e->ty, v) && user_ub())
            return undefined(e, cfmt("signed overflow: -(%lld) does not fit in '%s'", static_cast<long long>(v),
                                     Types::str(e->ty).c_str()));
        return wrap(i64(0 - u64(v)), e->ty);
    }
    Blk* local_block(const Expr* x, usize n, Slot** r = nullptr) {
        if (x->kind != ExprKind::Var || x->var->global || x->ty->is_ptr() || x->ty->kind == TypeKind::Ref) return nullptr;
        Slot* s = env_slot(x->var);
        if (!s) return nullptr;
        if (s->b == reg) {
            if (r && x->ty->kind == x->var->ty->kind) *r = s;
            return nullptr;
        }
        Blk& B = mem[s->b];
        return scalar_width(n) && n <= B.size && !B.opaque && !B.partial ? &B : nullptr;
    }
    i64 load_of(Expr* e, i64 a) {
        acc = e;
        i64 r = load(a, e->ty);
        acc = nullptr;
        return r;
    }
    i64 incremented(const Expr* e, i64 old) {
        if (e->ty->is_float()) return fval(dbl(old) + e->fval, e->ty);
        if (e->ty->is_ptr()) return in_object(const_cast<Expr*>(e), old, old + e->ival);
        if ((e->ty->kind == TypeKind::Int || e->ty->kind == TypeKind::Long) && !e->ty->is_enum && user_ub()) {
            i64 r;
            bool o = __builtin_add_overflow(old, e->ival, &r) || (e->ty->size == 4 && r != i32(r));
            if (o) return inc_overflow(e, old);
        }
        return wrap(i64(u64(old) + u64(e->ival)), e->ty);
    }
    [[gnu::noinline]] i64 inc_overflow(const Expr* e, i64 old) {
        return undefined(const_cast<Expr*>(e), cfmt("signed overflow: %s of %lld does not fit in '%s'",
                                                    e->ival > 0 ? "increment" : "decrement",
                                                    static_cast<long long>(old), Types::str(e->ty).c_str()));
    }
    Func* constexpr_impl(Func* impl) {
        if (impl->constexpr_kind != 1) return impl;
        if (trace) stop(cur ? cur->loc : SrcLoc{}, "call to non-constexpr function '" + Types::signature(impl) + "'");
        return hard_fail(), nullptr;
    }
    Func* devirtualize(Func* f, Args vals) {
        Type* base = f->cls;
        if (!base || !base->sd || !f->hidden || vals.size() < f->hidden) return nullptr;
        i64& self = vals[f->hidden - 1];
        i64 cid = load(self + base->sd->cid_offset, Types::int_type);
        if (!ok) return nullptr;
        bool known = cid >= 1 && u64(cid) <= p->poly_classes_.size();
        if (cid < -1 || (known && p->poly_classes_[cid - 1]->sd->poly_repeat)) [[unlikely]] {
            Type* c = known ? p->poly_classes_[cid - 1] : nullptr;
            for (const Parser::SubId& s : p->sub_ids_)
                if (s.id == cid) c = s.cls;
            if (!c || (c->sd != base->sd && !p->is_base_of(base, c, nullptr))) return nullptr;
            Vec<Pair<i32, u32>> views;
            p->class_views(c, base, views);
            for (auto& [id, at] : views)
                if (id == cid) {
                    u32 io = 0;
                    Func* impl = p->subobject_overrider(c, at, f, &io);
                    if (!impl || impl->is_pure) return nullptr;
                    self += i64(io) - i64(at);
                    return constexpr_impl(impl);
                }
            return nullptr;
        }
        if (cid < 1 || u64(cid) > p->poly_classes_.size()) return nullptr;
        Type* c = p->poly_classes_[cid - 1];
        if (c->sd->class_id != cid || (c->sd != base->sd && !p->is_base_of(base, c, nullptr))) return nullptr;
        Func* impl = p->final_overrider(c, f);
        if (!impl || impl->is_pure) return nullptr;
        u32 off_f = 0, off_i = 0;
        if (c->sd != base->sd) p->is_base_of(base, c, &off_f);
        if (c->sd != impl->cls->sd) p->is_base_of(impl->cls, c, &off_i);
        self += i64(off_i) - i64(off_f);
        return constexpr_impl(impl);
    }
    void reclaim(usize start, Type* rt, i64 result) {
        if (mem.size() <= start) return;
        auto inside = [&](i64 p) {
            u64 blk = blk_of(p);
            return blk >= start && blk < mem.size();
        };
        if (rt->is_aggregate()) {
            u64 blk = blk_of(result), off = u32(result);
            if (blk >= mem.size() || inside(result)) return;
            const u8* bytes = data(blk);
            for (u64 at = off; at + target_ptr_size <= min<u64>(mem[blk].size, off + rt->size); at += target_ptr_size) {
                i64 word = get_ptr(bytes + at);
                if (inside(word)) {
                    escaped = std::max(escaped, i64(start));
                    break;
                }
            }
        } else if (rt->kind != TypeKind::Void && !rt->is_arith() && inside(result)) {
            escaped = std::max(escaped, i64(start));
        }
        if (keep_floor > start) {
            for (usize b = start; b < mem.size(); ++b)
                if (!mem[b].lasting && !mem[b].dead) mem[b].opaque = mem[b].dead = true, mem[b].ended = 0;
            if (escaped >= i64(start)) escaped = i64(start) - 1;
            return;
        }
        if (escaped >= i64(start)) [[unlikely]] {
            for (usize b = start; b < mem.size(); ++b)
                if (mem[b].ended != 2) mem[b].opaque = mem[b].dead = true, mem[b].ended = 0;
            escaped = i64(start) - 1;
            return;
        }
        top = mem[start].off;
        mem.resize(start);
    }

    static bool replaced_alloc(const Func* f) {
        return f->constexpr_kind == 1 && !f->cls && f->runtime == false
            && (interner().name(f->name) == "operator new" || interner().name(f->name) == "operator delete");
    }
    i64 call(Expr* e) {
        Func* f = e->fn;
        if (!f || !cxx) return fail(), 0;
        if (depth >= eval_max_call_depth)
            return limit("calls nested 512 deep (the limit is fixed: -fconstexpr-depth= has no effect)"), 0;
        if (stack_low()) return limit("the compiler's stack"), 0;
        bool replaced = replaced_alloc(f);
        if (f->constexpr_kind == 1 && !replaced && (!f->is_ctor || p->ce_strict_)) {
            if (trace) stop(callee_loc(e, f), "call to non-constexpr function '" + Types::signature(f) + "'");
            return hard_fail(), 0;
        }
        const Vec<Expr*>& args = e->cargs();
        usize na = args.size(), base = argstack.size();
        for (usize i = 0; i < na; ++i) {
            bool va_tail = f->va && i + 1 == na && ok, sv_hard = hard;
            long sv_steps = steps;
            i64 v = eval(args[i]);
            if (va_tail && !ok) ok = true, hard = sv_hard, steps = sv_steps, v = 0;
            argstack.push_back(v);
        }
        i64 r = 0;
        if (e->lv_comma && ok && user_ub() && argstack.size() >= base + 2) [[unlikely]]
            if (!s128_fits(e, f, argstack[argstack.size() - 2], argstack.back())) return argstack.resize(base), 0;
        if (f64 d; ok && na >= 2 && f->runtime && user_ub() && interner().name(f->name) == "__ftl_u128_from_f64"
            && !fp_fits_int(d = dbl(argstack[base + na - 2]), 128, !argstack.back())) [[unlikely]]
            return argstack.resize(base), undefined(e, cfmt("%g is out of the range of a 128-bit integer", d));
        if (e->ival) [[unlikely]]
            r = alloc_call(e, f, base, replaced);
        else if (replaced) {
            if (ok && !native(f, Args{argstack.data() + base, argstack.size() - base}, &r)) fail();
        } else if (ok)
            r = call_with(e, f, base);
        argstack.resize(base);
        return r;
    }
    [[gnu::noinline]] i64 alloc_call(Expr* e, Func* f, usize base, bool replaced) {
        if (!ok) return 0;
        if (e->ival >= 5 && argstack.size() > base && !delete_matches(argstack[base], e->ival - 4)) return 0;
        i64 r = 0;
        if (!replaced) r = call_with(e, f, base);
        else if (!native(f, Args{argstack.data() + base, argstack.size() - base}, &r)) fail();
        if (e->ival < 5 && ok)
            if (u64 b = blk_of(r); r && u32(r) == 0 && b < mem.size() && mem[b].heap && !mem[b].new_kind)
                mem[b].new_kind = u8(e->ival);
        return r;
    }
    [[gnu::noinline]] bool s128_fits(Expr* e, Func* f, i64 pa, i64 pb) {
        auto val = [&](i64 q) {
            u64 lo = u64(load(q, Types::ulong_type)), hi = u64(load(q + 8, Types::ulong_type));
            return static_cast<__int128>(u128(hi) << 64 | lo);
        };
        __int128 a = val(pa), b = val(pb), r;
        if (!ok) return false;
        StringView n = interner().name(f->name);
        bool div = n.ends_with("_sdiv") || n.ends_with("_srem");
        bool o = div ? b == -1 && a == static_cast<__int128>(u128(1) << 127)
            : n.ends_with("_add") ? __builtin_add_overflow(a, b, &r)
            : n.ends_with("_sub") ? __builtin_sub_overflow(a, b, &r)
                                  : __builtin_mul_overflow(a, b, &r);
        if (!o) return true;
        const char* what = div ? "division" : n.ends_with("_add") ? "addition"
            : n.ends_with("_sub") ? "subtraction" : "multiplication";
        if (trace) stop(e->loc, cfmt("signed overflow: __int128 %s does not fit", what));
        return hard_fail();
    }
    [[gnu::noinline]] Func* fnptr_target(Func* d, usize base) {
        usize at = base + d->fp_id;
        if (at >= argstack.size() || !interner().name(d->name).starts_with("__ftl_fnptr_call<")) return nullptr;
        i64 id = argstack[at];
        if (u64 b = blk_of(id); b < mem.size())
            for (auto& [fid, fb] : fn_blocks)
                if (fb == b) {
                    id = fid;
                    break;
                }
        Func* t = p->func_of_id(id);
        if (!t || t->dispatcher) return nullptr;
        argstack.erase(argstack.begin() + at);
        return t;
    }
    i64 call_with(Expr* e, Func* f, usize base) {
        if (f->dispatcher) [[unlikely]] {
            if (!(f = fnptr_target(f, base))) return fail(), 0;
            if (f->constexpr_kind == 1) {
                if (trace) stop(here(), "call to non-constexpr function '" + Types::signature(f) + "'");
                return hard_fail(), 0;
            }
        }
        auto vals = [&] { return Args{argstack.data() + base, argstack.size() - base}; };
        i64 nv;
        if ((f->runtime || !f->body) && !f->ce_plain && native(f, vals(), &nv)) return nv;
        if (!ok) return 0;
        if (!f->body && f->dispatch_of && !(f = devirtualize(f->dispatch_of, vals()))) return fail(), 0;
        if (!f->body && f->constexpr_kind == 1 && !p->defining_.empty()) return fail(), 0;
        if (!f->body) p->parse_lazy_for_eval(f);
        usize nargs = argstack.size() - base;
        if (!f->body && !f->runtime && f->constexpr_kind >= 2) [[unlikely]] {
            if (trace) stop(here(), "'" + Types::signature(f) + "' used before its definition");
            return hard_fail(), 0;
        }
        if (!f->body || f->params.size() != nargs) return fail(), 0;
        if (f->body_errors) [[unlikely]] return fail(), 0;
        usize saved_base = env_base, frame = env.size(), start = mem.size(), saved_start = frame_start;
        env_base = frame;
        frame_start = start;
        for (usize i = 0; i < nargs && ok; ++i) {
            Var* pv = f->params[i];
            if (reg_type(pv->ty)) {
                env_push(pv, reg, norm(pv->ty, argstack[base + i]));
                continue;
            }
            usize n = width(pv->ty);
            u32 b = new_block(n);
            if (!ok) break;
            env_push(pv, b);
            if (pv->ty->is_aggregate() || !scalar_width(n)) {
                store(ptr_of(b, 0), pv->ty->is_aggregate() ? Types::long_type : pv->ty, argstack[base + i]);
            } else {
                mem[b].written = true;
                put(data(b), n, pv->ty, argstack[base + i]);
            }
        }
        ++depth;
        Func* saved_fn = cur_fn;
        cur_fn = f;
        if (trace) frames.push_back({f, e, Vec<i64>(argstack.begin() + base, argstack.end())});
        Flow fl = Next;
        if (ok) fl = exec(f->body);
        if (trace) frames.pop_back();
        cur_fn = saved_fn;
        frame_start = saved_start;
        --depth;
        i64 r = ret;
        env.resize(frame);
        env_base = saved_base;
        if (!ok) return 0;
        Type* rt = f->ty->base;
        i64 slot = nargs ? argstack[base] : 0;
        reclaim(start, rt, rt->is_aggregate() ? slot : r);
        if (rt->is_aggregate()) return nargs ? slot : (fail(), 0);
        if (rt->kind == TypeKind::Void) return 0;
        if (fl != Ret) return off_end = true, fail(), 0;
        return rt->is_float() ? fval(dbl(r), rt) : rt->is_integer() ? wrap(r, rt) : r;
    }

    static bool contains(Stmt* s, Stmt* target) {
        if (!s) return false;
        if (s == target) return true;
        if (s->kind == StmtKind::Switch || !(s->body || s->items || s->init || s->else_stmt())) return false;
        if (contains(s->body, target) || contains(s->else_stmt(), target) || contains(s->init, target)) return true;
        return any_of(s->clist(), [&](Stmt* c) { return contains(c, target); });
    }
    void jumped_past(Stmt* s) {
        if (s->kind == StmtKind::Block && !s->is_default)
            for (Stmt* c : s->clist()) jumped_past(c);
        if (Var* v = s->kind == StmtKind::Decl ? s->var : nullptr; v && !v->global && !v->at_ptr && !v->in_return_slot
            && !elided(v) && (!s->expr || s->expr->kind == ExprKind::Int) && s->clist().empty())
            if (u32 b = decl_block(v); ok) uninit_check(b, s);
    }
    Flow exec_items(Stmt* s) {
        for (Stmt* c : s->clist()) {
            Flow f = exec(c);
            if (f != Next || !ok) return f;
        }
        return Next;
    }
    Flow exec(Stmt* s) {
        if (!ok || !s) return Next;
        if (seek) {
            if (s == seek) {
                seek = nullptr;
                return Next;
            }
            if (!contains(s, seek)) return jumped_past(s), Next;
            if (s->kind == StmtKind::If) return exec(contains(s->body, seek) ? s->body : s->else_stmt());
            if (s->kind != StmtKind::Block && s->kind != StmtKind::While && s->kind != StmtKind::For
                && s->kind != StmtKind::DoWhile)
                return fail(), Next;
        }
        if (++steps > max_steps) return step_limit(), Next;
        switch (s->kind) {
            case StmtKind::Empty:
            case StmtKind::Case:
            case StmtKind::Label: return Next;
            case StmtKind::Block:
                for (Stmt* c : s->clist()) {
                    Flow f = exec(c);
                    if (!ok || f == Ret) return f;
                    if (f != Next) return end_scope(s), f;
                }
                return end_scope(s), Next;
            case StmtKind::Expr:
                if (s->expr) {
                    usize mark = env.size();
                    u32 t0 = temps_seen;
                    eval(s->expr);
                    if (temps_seen != t0 && frame_temps(mark, s) && ok && user_ub()) end_temps(mark, s);
                }
                return Next;
            case StmtKind::Decl: {
                usize mark = env.size();
                u32 t0 = temps_seen;
                auto end = [&] {
                    if (temps_seen != t0 && frame_temps(mark, s) && ok && user_ub()) end_temps(mark, s);
                    return Next;
                };
                if (s->var && elided(s->var)) {
                    if (s->expr && (s->expr->kind == ExprKind::InitList || s->expr->kind == ExprKind::Str))
                        return fail(), Next;
                    if (s->expr && s->var->ty->is_aggregate()) {
                        i64 a = var_addr(s->var);
                        u64 blk = blk_of(a);
                        if (ok && blk < mem.size()) mem[blk].written = true;
                    }
                } else if (s->var) {
                    Var* v = s->var;
                    Expr* x = s->expr;
                    if (x && x->kind == ExprKind::Assign && x->a->kind == ExprKind::Var && x->a->var == v
                        && reg_type(v->ty) && x->a->ty->kind == v->ty->kind && s->clist().empty()) {
                        i64 val = eval(x->b);
                        if (ok) reg_set(v, val);
                        return end();
                    }
                    u32 b = decl_block(v);
                    if (!ok) return Next;
                    uninit_check(b, s);
                    if (x && x->kind == ExprKind::InitList) {
                        init_list(ptr_of(b, 0), v->ty, x);
                        return end();
                    }
                    if (x && x->kind == ExprKind::Str && v->ty->kind == TypeKind::Array) {
                        const String& str = (*p->prog_.strings)[x->ival];
                        for (usize k = 0; k < str.size() && k < v->ty->size; ++k)
                            store(ptr_of(b, i64(k)), Types::char_type, str[k]);
                        return Next;
                    }
                }
                if (s->expr) eval(s->expr);
                for (Stmt* c : s->clist()) exec(c);
                return end();
            }
            case StmtKind::Return: ret = s->expr ? eval(s->expr) : 0; return Ret;
            case StmtKind::If: return truth(s->expr) ? exec(s->body) : exec(s->els);
            case StmtKind::While:
            case StmtKind::For:
            case StmtKind::DoWhile: {
                if (s->kind == StmtKind::For && !seek) exec(s->init);
                bool first = seek || s->kind == StmtKind::DoWhile;
                Stmt* outer_loop = nullptr;
                i64 outer_iter = 0;
                if (trace && !frames.empty()) {
                    outer_loop = frames.back().loop, outer_iter = frames.back().iter;
                    frames.back().loop = s, frames.back().iter = -1;
                }
                while (ok) {
                    if (trace && !frames.empty()) ++frames.back().iter;
                    if (!first && s->expr && !truth(s->expr)) break;
                    first = false;
                    Flow f = exec(s->body);
                    if (f == Ret) return f;
                    if (f == Brk) break;
                    if (s->step) eval(s->step);
                    if (++steps > max_steps) return step_limit(), Next;
                }
                if (trace && !frames.empty() && ok) frames.back().loop = outer_loop, frames.back().iter = outer_iter;
                return Next;
            }
            case StmtKind::Switch: {
                i64 v = eval(s->expr);
                if (!ok) return Next;
                u64 mask = s->expr->ty->size == 8 ? ~0ull : 0xffffffffull;
                u64 uv = u64(v) & mask;
                auto holds = [mask, uv](const Stmt* c) {
                    u64 lo = u64(c->case_value) & mask;
                    return !c->expr ? lo == uv : ((uv - lo) & mask) <= ((u64(c->expr->ival) - lo) & mask);
                };
                Stmt* target = nullptr;
                for (Stmt* c : s->clist())
                    if (c->is_default ? !target : holds(c)) target = c;
                if (!target) return Next;
                seek = target;
                Flow f = exec(s->body);
                if (seek) return fail(), Next;
                return f == Brk ? Next : f;
            }
            case StmtKind::Break: return Brk;
            case StmtKind::Continue: return Cont;
            case StmtKind::Try:
                for (usize i = 4; i < s->body->clist().size(); ++i)
                    if (Flow f = exec(s->body->clist()[i]); f != Next || !ok) return f;
                return Next;
            default:
                fail();
                return Next;
        }
    }
};

bool Parser::int_binop(Expr* e, i64* out) {
    if (e->kind < ExprKind::Add || e->kind > ExprKind::Ge) return false;
    i64 a = e->a->ival, b = e->b->ival;
    if (e->kind == ExprKind::Div && b == -1 && a == INT64_MIN && !e->ty->is_unsigned() && !cxx() && !c_constexpr_init_)
        return *out = a, true;
    if (!fold_ev_) fold_ev_ = new ConstEval{this};
    ConstEval& ev = *fold_ev_;
    ev.ok = true;
    Override sv(ce_wrap_, false);
    i64 v = ev.binop_int(e, a, b);
    return ev.ok && (*out = wrap_int(v, e->ty), true);
}

bool Parser::const_eval(Expr* e, i64* out, bool fp) {
    ce_hard_ = ce_off_end_ = false;
    ce_last_ = {0, e, nullptr, nullptr};
    if ((!cxx() && !c_constexpr_) || (fp && !e->ty->is_float())) return false;
    ConstEval ev{this};
    i64 v = ev.eval(e);
    ev.no_leak(e->loc);
    ce_hard_ = ev.hard, ce_off_end_ = ev.off_end;
    if (!ev.ok) return false;
    if (fp) return *out = v, true;
    bool fn_ptr = e->ty->is_ptr() && e->ty->base && e->ty->base->kind == TypeKind::Func
        && ConstEval::blk_of(v) >= ev.mem.size();
    if (e->ty->is_float() || (e->ty->is_ptr() && !fn_ptr) || e->ty->is_aggregate()) return false;
    *out = ConstEval::wrap(v, e->ty);
    return true;
}

static bool reads_object(const Expr* e) {
    if (!e || e->kind == ExprKind::AddrOf) return false;
    if (e->kind == ExprKind::Var) return !e->ty->is_aggregate();
    return reads_object(e->a) || ((e->kind >= ExprKind::Add && e->kind <= ExprKind::Ge) && reads_object(e->b));
}

Parser::ConstVal Parser::const_value(Expr* e, ConstVal::Mode mode) {
    bool no_reads = mode == ConstVal::Ice && (!cxx() || (fn_ && fn_->c_runtime));
    if (no_reads && reads_object(e)) return {};
    ConstEval ev{this};
    ev.no_reads = no_reads;
    bool lvalue = mode == ConstVal::Address;
    bool sv = exchange(ce_no_ptr_int_, false);
    i64 v = lvalue ? ev.addr(e) : ev.eval(e);
    ce_no_ptr_int_ = sv;
    ev.no_leak(e->loc);
    ConstVal r;
    Type* t = lvalue ? nullptr : e->ty;
    if (!ev.ok || (t && (t->is_aggregate() || is_sf(t)))) return r;
    if (t && t->is_float()) return r.kind = ConstVal::Float, r.f = ConstEval::dbl(v), r;
    u64 b = ConstEval::blk_of(v);
    if (b >= ev.mem.size() || (t && !t->is_ptr() && t->kind != TypeKind::Ref && !ev.addr_ints)) {
        if constexpr (target_ptr_size == 4)
            if (t && t->kind == TypeKind::Ptr) v = u32(v);
        return r.kind = ConstVal::Int, r.i = t ? ConstEval::wrap(v, t) : v, r;
    }
    if (t && (t->size < target_ptr_size || t->size > 8)) return r;
    r.i = v - ConstEval::ptr_of(u32(b), 0);
    for (auto& [si, sb] : ev.strs)
        if (sb == b && (r.kind != ConstVal::Sym || si < r.str)) r.kind = ConstVal::Sym, r.str = si;
    if (r.kind == ConstVal::Sym) return r;
    for (auto& [id, fb] : ev.fn_blocks)
        if (fb == b) return r.kind = ConstVal::Int, r.i += id, r;
    for (auto& [gv, gb] : ev.globals)
        if (gb == b && !ev.mem[gb].dead) return r.kind = ConstVal::Sym, r.var = gv, r;
    return r;
}

bool Parser::const_eval_data(Expr* e, Type* t, Vec<u8>& out, Vec<Var::Reloc>* relocs_out) {
    ce_hard_ = ce_off_end_ = false;
    ce_last_ = {1, e, t, nullptr};
    if ((!cxx() && !c_constexpr_) || !t->is_aggregate() || t->is_string() || t->is_vector()) return false;
    ConstEval ev{this};
    u32 b = ev.start(1, e, t, nullptr);
    ev.no_leak(e->loc);
    ce_hard_ = ev.hard, ce_off_end_ = ev.off_end;
    if (!ev.ok || !ev.mem[b].written) return false;
    Vec<u32> ptrs;
    if (relocs_out && pointer_offsets(t, 0, ptrs)) return image_relocs(ev, b, t, nullptr, ptrs, out, *relocs_out);
    if (!plain_data(t)) return false;
    if constexpr (target_ptr_size == 4) {
        Vec<Var::Reloc> none;
        ptrs.clear();
        return pointer_offsets(t, 0, ptrs) && image_relocs(ev, b, t, nullptr, ptrs, out, none);
    }
    out.assign(ev.data(b), ev.data(b) + t->size);
    return true;
}

bool Parser::const_eval_into(Var* v, Expr* init, Vec<u8>& out, Vec<Var::Reloc>* relocs_out) {
    ce_hard_ = ce_off_end_ = false;
    ce_last_ = {2, init, nullptr, v};
    if (!cxx()) return false;
    Vec<u32> ptrs;
    bool relocatable = (&out == &v->data || relocs_out) && pointer_offsets(v->ty, 0, ptrs);
    if (!relocatable && !plain_data(v->ty)) return false;
    if constexpr (target_ptr_size == 4)
        if (!relocatable && (ptrs.clear(), !pointer_offsets(v->ty, 0, ptrs))) return false;
    ConstEval ev{this};
    u32 b = ev.start(2, init, nullptr, v);
    ev.no_leak(init->loc);
    ce_hard_ = ev.hard, ce_off_end_ = ev.off_end;
    ce_identity_ = ev.identity || ev.addr_ints;
    if (!ev.ok) return false;
    Vec<Var::Reloc> relocs;
    if (!image_relocs(ev, b, v->ty, v, ptrs, out, relocs)) return false;
    if (relocs_out) *relocs_out = std::move(relocs);
    else if (relocatable) v->relocs = std::move(relocs);
    return true;
}

bool Parser::image_relocs(ConstEval& ev, u32 b, Type* t, Var* self, const Vec<u32>& ptrs, Vec<u8>& out,
                          Vec<Var::Reloc>& relocs) {
    Vec<u8> img(ev.data(b), ev.data(b) + t->size);
    UnorderedMap<u64, i64> str_of;
    UnorderedMap<u64, Var*> global_of;
    bool indexed = false;
    for (u32 off : ptrs) {
        i64 ptr;
        bool null_only = off & null_only_offset, in_union = off & union_offset;
        if constexpr (target_ptr_size == 4)
            if (off & fn_offset) {
                off &= ~(union_offset | fn_offset);
                if (in_union || off + 4 > img.size()) continue;
                ptr = ConstEval::get_ptr(img.data() + off);
                if (ConstEval::blk_of(ptr) < ev.mem.size()) return false;
                u32 id = u32(ptr);
                std::memcpy(img.data() + off, &id, 4);
                continue;
            }
        off &= ~(null_only_offset | union_offset);
        if (off + target_ptr_size > img.size()) return false;
        ptr = ConstEval::get_ptr(img.data() + off);
        if (!ptr) continue;
        if (null_only) return false;
        if (in_union && ConstEval::blk_of(ptr) >= ev.mem.size()) continue;
        u64 blk = ConstEval::blk_of(ptr);
        if (!indexed) {
            indexed = true;
            for (auto& [si, sb] : ev.strs)
                if (auto [it, fresh] = str_of.try_emplace(sb, si); !fresh) it->second = min(it->second, si);
            for (auto& [gv, gb] : ev.globals)
                if (gv != self && !ev.mem[gb].dead && !gv->tls) global_of[gb] = gv;
        }
        auto s = str_of.find(blk);
        i64 idx = s == str_of.end() ? -1 : s->second;
        Var* target = nullptr;
        if (auto g = global_of.find(blk); idx < 0 && g != global_of.end()) target = g->second;
        if (idx < 0 && !target) return false;
        Var::Reloc r{off, i32(idx)};
        r.target = target;
        r.addend = u32(ptr);
        relocs.push_back(r);
        std::memset(img.data() + off, 0, target_ptr_size);
    }
    out = std::move(img);
    return true;
}

bool Parser::pointer_offsets(Type* t, u32 base, Vec<u32>& out) {
    switch (t->vkind()) {
        case TypeKind::Array:
            for (i64 i = 0; i < t->count; ++i) {
                usize n = out.size();
                if (!pointer_offsets(t->base, base + u32(i) * t->base->size, out)) return false;
                if (out.size() == n) break;
            }
            return t->count >= 0;
        case TypeKind::Struct:
            if (t->is_vector()) {
                for (u32 k = 0; k < t->size / 8; ++k) out.push_back((base + 8 * k) | null_only_offset);
                return t->size % 8 == 0;
            }
            if (!t->sd || (t->sd->polymorphic && !t->sd->vbases.empty())) return false;
            for (const Field& f : t->sd->fields) {
                usize n = out.size();
                if (!pointer_offsets(f.ty, base + f.offset, out)) return false;
                if (t->sd->is_union || f.in_union)
                    for (; n < out.size(); ++n) out[n] |= union_offset;
            }
            for (const BaseSpec& b : t->sd->bases)
                if (!pointer_offsets(b.ty, base + b.offset, out)) return false;
            return true;
        case TypeKind::Ptr:
        case TypeKind::Ref:
            if (t->base->kind != TypeKind::Func) out.push_back(base);
            else if constexpr (target_ptr_size == 4) out.push_back(base | fn_offset);
            return true;
        case TypeKind::String:
            for (u32 k = 0; k < t->size / 8; ++k) out.push_back((base + 8 * k) | null_only_offset);
            return t->size % 8 == 0;
        default: return t->is_arith();
    }
}

bool Parser::plain_data(Type* t) {
    switch (t->vkind()) {
        case TypeKind::Array: return plain_data(t->base);
        case TypeKind::Struct:
            if (!t->sd) return false;
            for (const Field& f : t->sd->fields)
                if (!plain_data(f.ty)) return false;
            for (const BaseSpec& b : t->sd->bases)
                if (!plain_data(b.ty)) return false;
            return !t->sd->polymorphic || t->sd->vbases.empty();
        default: return t->is_arith() || (t->kind == TypeKind::Ptr && t->base->kind == TypeKind::Func);
    }
}

void Parser::explain_const_failure() {
    CeLast last = ce_last_;
    if (!last.e || diag_quiet()) return;
    ConstEval ev{this};
    ev.trace = true;
    ev.frames.push_back({nullptr, nullptr, {}});
    ev.start(last.kind, last.e, last.t, last.v);
    ev.no_leak(last.e->loc);
    ce_hard_ = ev.hard, ce_off_end_ = ev.off_end;
    if (!ev.recorded) return;
    diag_note_at(ev.why_loc, "evaluation stopped: {}", ev.why);
    if (ev.why_stack.empty()) return;
    String st = "call stack:";
    for (const String& l : ev.why_stack) st += "\n  " + l;
    diag_note_at(SrcLoc{}, "{}", st);
}

void Parser::parse_lazy_for_eval(Func* f) {
    if (f->body || in_lazy_.contains(f)) return;
    in_lazy_.insert(f);
    lazy_busy_.push_back({f, f->ty->base, nullptr});
    parse_lazy(f);
    if (sfinae_fail_ && soft_depth > 0) bail();
    lazy_busy_.pop_back();
}

}
}
