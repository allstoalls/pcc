// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

void Emitter::changed_value(AsmOp k, const String& bits, const String& to, const String& from, const String& v) {
    switch (k) {
        case AsmOp::AtomicXchg: return line("mov.b" + bits + to + ", " + v);
        case AsmOp::AtomicXadd: return line("add.u" + bits + to + ", " + from + ", " + v);
        case AsmOp::AtomicOr: return line("or.b" + bits + to + ", " + from + ", " + v);
        case AsmOp::AtomicXor: return line("xor.b" + bits + to + ", " + from + ", " + v);
        case AsmOp::AtomicAnd: return line("and.b" + bits + to + ", " + from + ", " + v);
        default:
            line("and.b" + bits + to + ", " + from + ", " + v);
            return line("not.b" + bits + to + ", " + to);
    }
}

void Emitter::return_old(const Inst* i, const String& old, i64 w) {
    if (i->ty == Ty::I64 && w < 8) line("cvt.u64.u32 " + reg(i) + ", " + old);
    else if (i->ty != Ty::None) line(String("mov.b") + (w == 8 ? "64 " : "32 ") + reg(i) + ", " + old);
}

void Emitter::atomic_on_stack(const Inst* i, AsmOp k, i64 w) {
    const Address a = address(i->ops[1]);
    const String size = std::to_string(w * 8) + " ", bits = w == 8 ? "64 " : "32 ";
    if (k == AsmOp::AtomicStore) return line("st.local.b" + size + a.text + ", " + narrow_value(i->ops[2], w));
    if (k == AsmOp::AtomicLoad && is_float(i->ty))
        return line("ld.local.f" + size + reg(i) + ", " + a.text);
    const Ty t = w == 8 ? Ty::I64 : Ty::I32;
    const String old = fresh(t);
    line("ld.local.u" + size + old + ", " + a.text);
    if (k == AsmOp::AtomicCas) {
        String want = narrow_value(i->ops[0], w);
        const String same = fresh_predicate();
        if (w < 4) {
            const String low = fresh(t);
            line("and.b32 " + low + ", " + want + (w == 1 ? ", 255" : ", 65535")), want = low;
        }
        line("setp.eq.b" + bits + same + ", " + old + ", " + want);
        line("@" + same + " st.local.b" + size + a.text + ", " + narrow_value(i->ops[2], w));
    } else if (k != AsmOp::AtomicLoad) {
        const String next = fresh(t);
        changed_value(k, bits, next, old, narrow_value(i->ops[2], w));
        line("st.local.b" + size + a.text + ", " + next);
    }
    return_old(i, old, w);
}

void Emitter::atomic_loop(const Inst* i, AsmOp k, i64 w) {
    const bool part = w < 4, swap_if_equal = k == AsmOp::AtomicCas;
    const Ty t = w == 8 ? Ty::I64 : Ty::I32;
    const String bits = w == 8 ? "64 " : "32 ", mask = w == 1 ? "255" : "65535";
    const String loop = "$L_atom" + std::to_string(++label_count_);
    auto value = [&](const Inst* v) {
        String r = as_register(v), n;
        if (w == 8) return r;
        if (v->ty == Ty::I64) n = fresh(Ty::I32), line("cvt.u32.u64 " + n + ", " + r), r = n;
        if (part) n = fresh(Ty::I32), line("and.b32 " + n + ", " + r + ", " + mask), r = n;
        return r;
    };
    const String v = value(i->ops[2]), want = swap_if_equal ? value(i->ops[0]) : "";
    String word_at = as_register(i->ops[1]);
    const String old = fresh(t), found = fresh(t), current = part ? fresh(t) : old, next = fresh(t);
    const String differs = fresh_predicate();
    String next_word = next, shift, hole;
    if (part) {
        const String base = fresh(Ty::I64), low = fresh(Ty::I32);
        shift = fresh(Ty::I32), hole = fresh(Ty::I32), next_word = fresh(t);
        line("and.b64 " + base + ", " + word_at + ", -4");
        line("cvt.u32.u64 " + low + ", " + word_at);
        line("shl.b32 " + low + ", " + low + ", 3");
        line("and.b32 " + shift + ", " + low + ", 24");
        line("shl.b32 " + hole + ", " + mask + ", " + shift);
        line("not.b32 " + hole + ", " + hole);
        word_at = base;
    }
    fence_before(i);
    line(String(ordered(i) ? "ld.acquire.sys.b" : "ld.volatile.b") + bits + old + ", [" + word_at + "]");
    out_ += loop + ":\n";
    if (part) {
        line("shr.u32 " + current + ", " + old + ", " + shift);
        line("and.b32 " + current + ", " + current + ", " + mask);
    }
    if (swap_if_equal) {
        line("setp.ne.b32 " + differs + ", " + current + ", " + want);
        line("@" + differs + " bra " + loop + "_end");
        line("mov.b32 " + next + ", " + v);
    } else changed_value(k, bits, next, current, v);
    if (part) {
        const String placed = fresh(t), others = fresh(t);
        line("and.b32 " + placed + ", " + next + ", " + mask);
        line("shl.b32 " + placed + ", " + placed + ", " + shift);
        line("and.b32 " + others + ", " + old + ", " + hole);
        line("or.b32 " + next_word + ", " + placed + ", " + others);
    }
    line("atom" + String(ordered(i) ? ".acq_rel" : "") + ".sys.cas.b" + bits + found + ", [" + word_at + "], " + old
        + ", " + next_word);
    const String again = fresh_predicate();
    line("setp.ne.b" + bits + again + ", " + found + ", " + old);
    line("mov.b" + bits + old + ", " + found);
    line("@" + again + " bra " + loop);
    if (swap_if_equal) out_ += loop + "_end:\n";
    return_old(i, current, w);
}

constexpr i64 sequentially_consistent = 5;

i64 Emitter::memory_order(const Inst* i) {
    const usize at = asm_kind(i) == AsmOp::AtomicLoad ? 2 : 3;
    return i->ops.size() <= at ? -1 : i->ops[at]->is_const() ? i->ops[at]->imm : sequentially_consistent;
}

void Emitter::fence_before(const Inst* i) {
    const i64 o = memory_order(i), on_failure = o >> 3;
    if (o > 0 && ((o & 7) == sequentially_consistent || on_failure == sequentially_consistent)) line("fence.sc.sys");
}

String Emitter::narrow_value(const Inst* v, i64 w) {
    if (w == 8) return as_register(v);
    if (v->is_const()) return std::to_string(i32(v->imm));
    if (v->ty != Ty::I64) return use(v);
    String r = fresh(Ty::I32);
    line("cvt.u32.u64 " + r + ", " + use(v));
    return r;
}

void Emitter::read_modify_write(const Inst* i, AsmOp k) {
    const i64 w = asm_arg(i);
    if (w < 4 || k == AsmOp::AtomicNand) return atomic_loop(i, k, w);
    fence_before(i);
    const String v = narrow_value(i->ops[2], w), old = w == 8 || i->ty == Ty::I32 ? reg(i) : fresh(Ty::I32);
    const char* op = k == AsmOp::AtomicXchg ? "exch.b" : k == AsmOp::AtomicXadd ? "add.u"
        : k == AsmOp::AtomicAnd ? "and.b" : k == AsmOp::AtomicOr ? "or.b" : k == AsmOp::AtomicXor ? "xor.b" : "cas.b";
    const String want = k == AsmOp::AtomicCas ? narrow_value(i->ops[0], w) + ", " : "";
    const Address a = address(i->ops[1]);
    line("atom" + String(ordered(i) ? ".acq_rel" : "") + scope_suffix(a.space) + space_suffix(a.space) + "." + op
        + std::to_string(w * 8) + " " + old + ", " + a.text + ", " + want + v);
    if (i->ty == Ty::I64 && w < 8) line("cvt.u64.u32 " + reg(i) + ", " + old);
}

String Emitter::access_opcode(const Inst* i, const char* op, const char* ordered_op, Space s, Ty value) {
    const String opcode = ordered(i) ? ordered_op + String(scope_suffix(s)) + space_suffix(s)
        : op + String(space_suffix(s)) + volatile_suffix(s);
    return opcode + (is_float(value) ? ".f" : ".u") + std::to_string(asm_arg(i) * 8) + " ";
}

void Emitter::atomic_load(const Inst* i) {
    fence_before(i);
    const Address a = address(i->ops[1]);
    line(access_opcode(i, "ld", "ld.acquire", a.space, i->ty) + reg(i) + ", " + a.text);
}

void Emitter::atomic_store(const Inst* i) {
    const Inst* to = i->ops[1];
    if (memory_order(i) >= 0 && (known_space(to) == Space::Generic || known_space(to) == Space::Shared))
        return read_modify_write(i, AsmOp::AtomicXchg);
    const String v = narrow_value(i->ops[2], asm_arg(i));
    const Address a = address(to, 0, true);
    line(access_opcode(i, "st", "st.release", a.space, i->ops[2]->ty) + a.text + ", " + v);
}

void Emitter::emit_atomic(const Inst* i) {
    const AsmOp k = asm_kind(i);
    auto on_stack = [&] { return memory_order(i) >= 0 && known_space(i->ops[1]) == Space::Local; };
    switch (k) {
        case AsmOp::Barrier: case AsmOp::Pause: return;
        case AsmOp::Mfence:
            if (!i->ops.empty() && i->ops[0]->is_const(0)) return;
            [[fallthrough]];
        case AsmOp::Lfence: case AsmOp::Sfence: return line("membar.sys");
        case AsmOp::AtomicLoad: return on_stack() ? atomic_on_stack(i, k, asm_arg(i)) : atomic_load(i);
        case AsmOp::AtomicStore: return on_stack() ? atomic_on_stack(i, k, asm_arg(i)) : atomic_store(i);
        case AsmOp::AtomicXchg: case AsmOp::AtomicXadd: case AsmOp::AtomicCas: case AsmOp::AtomicAnd:
        case AsmOp::AtomicOr: case AsmOp::AtomicXor: case AsmOp::AtomicNand:
            return on_stack() ? atomic_on_stack(i, k, asm_arg(i)) : read_modify_write(i, k);
        default:
            unsupported(i,
                        "this operation (a system call, memory of the host's library, or an x86 instruction) does not "
                        "exist on the device");
    }
}

}
