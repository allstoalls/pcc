// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl::A64 {

constexpr u32 SP = 31, ZR = 31, FP = 29, LR = 30;

enum Cond : u32 { EQ = 0, NE, HS, LO, MI, PL, VS, VC, HI, LS, GE, LT, GT, LE, AL };
inline Cond invert(Cond c) { return static_cast<Cond>(c ^ 1); }

inline u32 add_imm(u32 sf, u32 rd, u32 rn, u32 imm12, u32 lsl12 = 0) {
    return 0x11000000u | sf << 31 | lsl12 << 22 | (imm12 & 0xFFF) << 10 | rn << 5 | rd;
}
inline u32 sub_imm(u32 sf, u32 rd, u32 rn, u32 imm12, u32 lsl12 = 0) {
    return 0x51000000u | sf << 31 | lsl12 << 22 | (imm12 & 0xFFF) << 10 | rn << 5 | rd;
}
inline u32 subs_imm(u32 sf, u32 rd, u32 rn, u32 imm12) { return 0x71000000u | sf << 31 | (imm12 & 0xFFF) << 10 | rn << 5 | rd; }
inline u32 cmp_imm(u32 sf, u32 rn, u32 imm12) { return subs_imm(sf, ZR, rn, imm12); }
inline u32 cmn_imm(u32 sf, u32 rn, u32 imm12) { return 0x31000000u | sf << 31 | (imm12 & 0xFFF) << 10 | rn << 5 | ZR; }
inline u32 add_reg(u32 sf, u32 rd, u32 rn, u32 rm, u32 shift = 0, u32 amt = 0) {
    return 0x0B000000u | sf << 31 | shift << 22 | rm << 16 | amt << 10 | rn << 5 | rd;
}
inline u32 sub_reg(u32 sf, u32 rd, u32 rn, u32 rm, u32 shift = 0, u32 amt = 0) {
    return 0x4B000000u | sf << 31 | shift << 22 | rm << 16 | amt << 10 | rn << 5 | rd;
}
inline u32 add_ext(bool sub, u32 rd, u32 rn, u32 rm, u32 option, u32 imm3, u32 sf = 1) {
    return (sub ? 0x4B200000u : 0x0B200000u) | sf << 31 | rm << 16 | option << 13 | imm3 << 10 | rn << 5 | rd;
}
inline u32 subs_reg(u32 sf, u32 rd, u32 rn, u32 rm) { return 0x6B000000u | sf << 31 | rm << 16 | rn << 5 | rd; }
inline u32 cmp_reg(u32 sf, u32 rn, u32 rm) { return subs_reg(sf, ZR, rn, rm); }
inline u32 mov_sp(u32 rd, u32 rn) { return add_imm(1, rd, rn, 0); }

enum class Logic : u32 { And = 0x0A000000, Orr = 0x2A000000, Eor = 0x4A000000, Ands = 0x6A000000 };
inline u32 logic_reg(Logic op, u32 sf, u32 rd, u32 rn, u32 rm, bool invert_rm = false, u32 shift = 0, u32 amt = 0) {
    return u32(op) | sf << 31 | shift << 22 | u32{invert_rm} << 21 | rm << 16 | amt << 10 | rn << 5 | rd;
}
inline u32 mov_reg(u32 sf, u32 rd, u32 rm) { return logic_reg(Logic::Orr, sf, rd, ZR, rm); }
inline u32 mvn(u32 sf, u32 rd, u32 rm) { return logic_reg(Logic::Orr, sf, rd, ZR, rm, true); }
inline i32 bitmask_imm(u64 v, u32 sf) {
    if (!sf) v = (v & 0xFFFFFFFFu) | v << 32;
    if (v == 0 || v == ~u64{0}) return -1;
    u32 r = u32(std::countr_zero(v & ~std::rotl(v, 1)));
    u64 run = std::rotr(v, int(r));
    u32 size = u32(std::countr_zero(run & (run + 1)));
    if (!std::has_single_bit(size) || std::rotr(v, int(size)) != v) return -1;
    u32 immr = (0u - r) & (size - 1), imms = (0u - 2 * size) & 63;
    return i32(u32(size == 64) << 12 | immr << 6 | imms | (u32(std::countr_one(run)) - 1));
}
inline u32 logic_imm(Logic op, u32 sf, u32 rd, u32 rn, u32 nimm) {
    u32 opc = u32(op) >> 29;
    return 0x12000000u | sf << 31 | opc << 29 | nimm << 10 | rn << 5 | rd;
}

inline u32 movz(u32 sf, u32 rd, u32 imm16, u32 hw = 0) { return 0x52800000u | sf << 31 | hw << 21 | (imm16 & 0xFFFF) << 5 | rd; }
inline u32 movn(u32 sf, u32 rd, u32 imm16, u32 hw = 0) { return 0x12800000u | sf << 31 | hw << 21 | (imm16 & 0xFFFF) << 5 | rd; }
inline u32 movk(u32 sf, u32 rd, u32 imm16, u32 hw = 0) { return 0x72800000u | sf << 31 | hw << 21 | (imm16 & 0xFFFF) << 5 | rd; }

inline u32 madd(u32 sf, u32 rd, u32 rn, u32 rm, u32 ra) { return 0x1B000000u | sf << 31 | rm << 16 | ra << 10 | rn << 5 | rd; }
inline u32 msub(u32 sf, u32 rd, u32 rn, u32 rm, u32 ra) {
    return 0x1B008000u | sf << 31 | rm << 16 | ra << 10 | rn << 5 | rd;
}
inline u32 mul(u32 sf, u32 rd, u32 rn, u32 rm) { return madd(sf, rd, rn, rm, ZR); }
inline u32 smulh(u32 rd, u32 rn, u32 rm) { return 0x9B407C00u | rm << 16 | rn << 5 | rd; }
inline u32 umulh(u32 rd, u32 rn, u32 rm) { return 0x9BC07C00u | rm << 16 | rn << 5 | rd; }
inline u32 sdiv(u32 sf, u32 rd, u32 rn, u32 rm) { return 0x1AC00C00u | sf << 31 | rm << 16 | rn << 5 | rd; }
inline u32 udiv(u32 sf, u32 rd, u32 rn, u32 rm) { return 0x1AC00800u | sf << 31 | rm << 16 | rn << 5 | rd; }
inline u32 lslv(u32 sf, u32 rd, u32 rn, u32 rm) { return 0x1AC02000u | sf << 31 | rm << 16 | rn << 5 | rd; }
inline u32 lsrv(u32 sf, u32 rd, u32 rn, u32 rm) { return 0x1AC02400u | sf << 31 | rm << 16 | rn << 5 | rd; }
inline u32 asrv(u32 sf, u32 rd, u32 rn, u32 rm) { return 0x1AC02800u | sf << 31 | rm << 16 | rn << 5 | rd; }
inline u32 rorv(u32 sf, u32 rd, u32 rn, u32 rm) { return 0x1AC02C00u | sf << 31 | rm << 16 | rn << 5 | rd; }
inline u32 rbit(u32 sf, u32 rd, u32 rn) { return 0x5AC00000u | sf << 31 | rn << 5 | rd; }
inline u32 rev(u32 sf, u32 rd, u32 rn) { return (sf ? 0xDAC00C00u : 0x5AC00800u) | rn << 5 | rd; }
inline u32 rev16(u32 sf, u32 rd, u32 rn) { return 0x5AC00400u | sf << 31 | rn << 5 | rd; }
inline u32 clz(u32 sf, u32 rd, u32 rn) { return 0x5AC01000u | sf << 31 | rn << 5 | rd; }
inline u32 sbfm(u32 sf, u32 rd, u32 rn, u32 immr, u32 imms) {
    return 0x13000000u | sf << 31 | sf << 22 | immr << 16 | imms << 10 | rn << 5 | rd;
}
inline u32 bfm(u32 sf, u32 rd, u32 rn, u32 immr, u32 imms) {
    return 0x33000000u | sf << 31 | sf << 22 | immr << 16 | imms << 10 | rn << 5 | rd;
}
inline u32 ubfm(u32 sf, u32 rd, u32 rn, u32 immr, u32 imms) {
    return 0x53000000u | sf << 31 | sf << 22 | immr << 16 | imms << 10 | rn << 5 | rd;
}
inline u32 extr(u32 sf, u32 rd, u32 rn, u32 rm, u32 s) {
    return 0x13800000u | sf << 31 | sf << 22 | rm << 16 | s << 10 | rn << 5 | rd;
}
inline u32 lsl_imm(u32 sf, u32 rd, u32 rn, u32 s) {
    u32 w = sf ? 64 : 32;
    return ubfm(sf, rd, rn, (w - s) % w, w - 1 - s);
}
inline u32 lsr_imm(u32 sf, u32 rd, u32 rn, u32 s) { return ubfm(sf, rd, rn, s, sf ? 63 : 31); }
inline u32 asr_imm(u32 sf, u32 rd, u32 rn, u32 s) { return sbfm(sf, rd, rn, s, sf ? 63 : 31); }
inline u32 ror_imm(u32 sf, u32 rd, u32 rn, u32 s) {
    return (sf ? 0x93C00000u : 0x13800000u) | rn << 16 | s << 10 | rn << 5 | rd;
}
inline u32 sxtb(u32 sf, u32 rd, u32 rn) { return sbfm(sf, rd, rn, 0, 7); }
inline u32 sxth(u32 sf, u32 rd, u32 rn) { return sbfm(sf, rd, rn, 0, 15); }
inline u32 sxtw(u32 rd, u32 rn) { return sbfm(1, rd, rn, 0, 31); }
inline u32 uxtb(u32 rd, u32 rn) { return ubfm(0, rd, rn, 0, 7); }
inline u32 uxth(u32 rd, u32 rn) { return ubfm(0, rd, rn, 0, 15); }
inline u32 csel(u32 sf, u32 rd, u32 rn, u32 rm, Cond c) { return 0x1A800000u | sf << 31 | rm << 16 | c << 12 | rn << 5 | rd; }
inline u32 csinc(u32 sf, u32 rd, u32 rn, u32 rm, Cond c) {
    return 0x1A800400u | sf << 31 | rm << 16 | c << 12 | rn << 5 | rd;
}
inline u32 cset(u32 sf, u32 rd, Cond c) { return csinc(sf, rd, ZR, ZR, invert(c)); }
inline u32 csinv(u32 sf, u32 rd, u32 rn, u32 rm, Cond c) { return 0x5A800000u | sf << 31 | rm << 16 | c << 12 | rn << 5 | rd; }
inline u32 csneg(u32 sf, u32 rd, u32 rn, u32 rm, Cond c) { return 0x5A800400u | sf << 31 | rm << 16 | c << 12 | rn << 5 | rd; }
inline u32 ccmp_reg(u32 sf, u32 rn, u32 rm, u32 nzcv, Cond c) { return 0x7A400000u | sf << 31 | rm << 16 | c << 12 | rn << 5 | nzcv; }
inline u32 ccmp_imm(u32 sf, u32 rn, u32 imm5, u32 nzcv, Cond c) { return ccmp_reg(sf, rn, imm5, nzcv, c) | 1u << 11; }
inline u32 ccmn_imm(u32 sf, u32 rn, u32 imm5, u32 nzcv, Cond c) { return ccmp_imm(sf, rn, imm5, nzcv, c) & ~(1u << 30); }
inline u32 nzcv_failing(Cond c) {
    static constexpr u32 f[] = {0b0000, 0b0100, 0b0000, 0b0010, 0b0000, 0b1000, 0b0000, 0b0001,
                                0b0000, 0b0010, 0b1000, 0b0000, 0b0100, 0b0000};
    return f[c];
}

inline u32 b(i64 off) { return 0x14000000u | (u32(off >> 2) & 0x3FFFFFF); }
inline u32 bl(i64 off) { return 0x94000000u | (u32(off >> 2) & 0x3FFFFFF); }
inline u32 b_cond(Cond c, i64 off) { return 0x54000000u | (u32(off >> 2) & 0x7FFFF) << 5 | c; }
inline u32 cbz(u32 sf, u32 rt, i64 off) { return 0x34000000u | sf << 31 | (u32(off >> 2) & 0x7FFFF) << 5 | rt; }
inline u32 tbz(u32 rt, u32 bit, i64 off) {
    return 0x36000000u | (bit >> 5) << 31 | (bit & 31) << 19 | (u32(off >> 2) & 0x3FFF) << 5 | rt;
}
inline u32 tbnz(u32 rt, u32 bit, i64 off) { return tbz(rt, bit, off) | 1u << 24; }
inline u32 cbnz(u32 sf, u32 rt, i64 off) {
    return 0x35000000u | sf << 31 | (u32(off >> 2) & 0x7FFFF) << 5 | rt;
}
inline u32 br(u32 rn) { return 0xD61F0000u | rn << 5; }
inline u32 ret() { return 0xD65F03C0u; }
inline u32 adr(u32 rd, i64 off) {
    auto o = u32(off);
    return 0x10000000u | (o & 3) << 29 | ((o >> 2) & 0x7FFFF) << 5 | rd;
}

inline u32 ldst_size(u32 size, u32 opc) { return (size & 3) << 30 | (opc | (size >> 2) << 1) << 22; }
inline u32 ldst_uimm(u32 size, u32 opc, bool fp, u32 rt, u32 rn, u32 byte_off) {
    return ldst_size(size, opc) | 0x39000000u | u32{fp} << 26 | ((byte_off >> size) & 0xFFF) << 10 | rn << 5 | rt;
}
inline u32 prfm(u32 op, u32 rn) { return 0xF9800000u | rn << 5 | op; }
inline u32 ldst_unscaled(u32 size, u32 opc, bool fp, u32 rt, u32 rn, i32 off) {
    return ldst_size(size, opc) | 0x38000000u | u32{fp} << 26 | (u32(off) & 0x1FF) << 12 | rn << 5 | rt;
}
inline u32 ldst_post(u32 size, u32 opc, bool fp, u32 rt, u32 rn, i32 off) {
    return ldst_unscaled(size, opc, fp, rt, rn, off) | 0x400;
}
inline u32 ldst_pre(u32 size, u32 opc, bool fp, u32 rt, u32 rn, i32 off) {
    return ldst_unscaled(size, opc, fp, rt, rn, off) | 0xC00;
}
inline u32 ldst_reg(u32 size, u32 opc, bool fp, u32 rt, u32 rn, u32 rm, bool scaled = false, u32 option = 3) {
    return ldst_size(size, opc) | 0x38200800u | u32{fp} << 26 | rm << 16 | option << 13 | u32{scaled} << 12 | rn << 5 | rt;
}
inline u32 ldstp(bool load, bool fp, u32 mode, u32 rt, u32 rt2, u32 rn, i32 off) {
    return (fp ? 0x6C000000u : 0xA8000000u) | mode << 23 | u32{load} << 22 | (u32(off / 8) & 0x7F) << 15
        | rt2 << 10 | rn << 5 | rt;
}
inline u32 ldstp_w(bool load, bool fp, u32 rt, u32 rt2, u32 rn, i32 off) {
    return (fp ? 0x2D000000u : 0x29000000u) | u32{load} << 22 | (u32(off / 4) & 0x7F) << 15 | rt2 << 10 | rn << 5 | rt;
}
inline u32 ldpsw(u32 rt, u32 rt2, u32 rn, i32 off) {
    return 0x69400000u | (u32(off / 4) & 0x7F) << 15 | rt2 << 10 | rn << 5 | rt;
}
inline u32 ldstp_q(bool load, u32 mode, u32 rt, u32 rt2, u32 rn, i32 off) {
    return 0xAC000000u | mode << 23 | u32{load} << 22 | (u32(off / 16) & 0x7F) << 15 | rt2 << 10 | rn << 5 | rt;
}
inline i32 fp_imm8(u64 bits, bool dbl) {
    u32 low = dbl ? 48 : 19, rep = dbl ? 8 : 5;
    if (bits & ((u64{1} << low) - 1)) return -1;
    if (!dbl && bits >> 32) return -1;
    u32 top = dbl ? 63 : 31, b = u32(bits >> (top - 2)) & 1;
    u64 bs = (bits >> (low + 6)) & ((u64{1} << rep) - 1);
    if (((bits >> (top - 1)) & 1) == b || bs != (b ? (u64{1} << rep) - 1 : 0)) return -1;
    return i32((bits >> top) << 7 | b << 6 | ((bits >> low) & 0x3F));
}
inline u32 fmov_imm(u32 dbl, u32 rd, u32 imm8) { return 0x1E201000u | dbl << 22 | imm8 << 13 | rd; }
inline u32 ldar(u32 size, u32 rt, u32 rn) { return size << 30 | 0x08DFFC00u | rn << 5 | rt; }
inline u32 stlr(u32 size, u32 rt, u32 rn) { return size << 30 | 0x089FFC00u | rn << 5 | rt; }
inline u32 ldaxr(u32 size, u32 rt, u32 rn) { return size << 30 | 0x085FFC00u | rn << 5 | rt; }
inline u32 stlxr(u32 size, u32 rs, u32 rt, u32 rn) { return size << 30 | 0x0800FC00u | rs << 16 | rn << 5 | rt; }
inline u32 ldaxp(u32 rt, u32 rt2, u32 rn) { return 0xC87F8000u | rt2 << 10 | rn << 5 | rt; }
inline u32 stlxp(u32 rs, u32 rt, u32 rt2, u32 rn) { return 0xC8208000u | rs << 16 | rt2 << 10 | rn << 5 | rt; }
inline u32 casal(u32 size, u32 rs, u32 rt, u32 rn) { return size << 30 | 0x08E0FC00u | rs << 16 | rn << 5 | rt; }
inline u32 caspal(u32 rs, u32 rt, u32 rn) { return 0x4860FC00u | rs << 16 | rn << 5 | rt; }
inline u32 swpal(u32 size, u32 rs, u32 rt, u32 rn) { return size << 30 | 0x38E08000u | rs << 16 | rn << 5 | rt; }
enum class LdOp : u32 { Add = 0, Clr = 1, Eor = 2, Set = 3 };
inline u32 ldopal(LdOp op, u32 size, u32 rs, u32 rt, u32 rn) {
    return size << 30 | 0x38E00000u | rs << 16 | u32(op) << 12 | rn << 5 | rt;
}
inline u32 svc0() { return 0xD4000001u; }
inline u32 nop() { return 0xD503201Fu; }
inline u32 yield() { return 0xD503203Fu; }
inline u32 dmb_ish() { return 0xD5033BBFu; }
inline u32 dsb_ish() { return 0xD5033B9Fu; }
inline u32 isb() { return 0xD5033FDFu; }
inline u32 dc_cvau(u32 rt) { return 0xD50B7B20u | rt; }
inline u32 ic_ivau(u32 rt) { return 0xD50B7520u | rt; }
inline u32 mrs_ctr(u32 rt) { return 0xD53B0020u | rt; }
inline u32 dmb_ishld() { return 0xD50339BFu; }
inline u32 brk0() { return 0xD4200000u; }
inline u32 mrs_tpidr(u32 rt) { return 0xD53BD040u | rt; }
inline u32 msr_tpidr(u32 rt) { return 0xD51BD040u | rt; }
inline u32 mrs_tpidrro(u32 rt) { return 0xD53BD060u | rt; }
inline u32 mrs_fpcr(u32 rt) { return 0xD53B4400u | rt; }
inline u32 msr_fpcr(u32 rt) { return 0xD51B4400u | rt; }
inline u32 mrs_fpsr(u32 rt) { return 0xD53B4420u | rt; }
inline u32 msr_fpsr(u32 rt) { return 0xD51B4420u | rt; }

enum class FBin : u32 { Mul = 0x0800, Div = 0x1800, Add = 0x2800, Sub = 0x3800, Max = 0x4800, Min = 0x5800 };
inline u32 fbin(FBin op, u32 dbl, u32 rd, u32 rn, u32 rm) {
    return 0x1E200000u | dbl << 22 | rm << 16 | u32(op) | rn << 5 | rd;
}
enum class FpUnary : u32 { Mov = 0x4000, Abs = 0xC000, Neg = 0x14000, Sqrt = 0x1C000, RintN = 0x44000, RintP = 0x4C000,
    RintM = 0x54000, RintZ = 0x5C000, RintA = 0x64000, RintX = 0x74000, RintI = 0x7C000 };
inline u32 fp_unary(FpUnary op, u32 dbl, u32 rd, u32 rn) {
    return 0x1E200000u | dbl << 22 | u32(op) | rn << 5 | rd;
}
inline u32 fcvt_d_s(u32 rd, u32 rn) { return 0x1E22C000u | rn << 5 | rd; }
inline u32 fcvt_s_d(u32 rd, u32 rn) { return 0x1E624000u | rn << 5 | rd; }
inline u32 fcmp(u32 dbl, u32 rn, u32 rm) { return 0x1E202000u | dbl << 22 | rm << 16 | rn << 5; }
inline u32 fcmpe(u32 dbl, u32 rn, u32 rm) { return fcmp(dbl, rn, rm) | 0x10; }
inline u32 fccmp(u32 dbl, u32 rn, u32 rm, u32 nzcv, Cond c, bool signals) {
    return 0x1E200400u | dbl << 22 | rm << 16 | c << 12 | rn << 5 | u32{signals} << 4 | nzcv;
}
inline u32 fcsel(u32 dbl, u32 rd, u32 rn, u32 rm, Cond c) {
    return 0x1E200C00u | dbl << 22 | rm << 16 | c << 12 | rn << 5 | rd;
}
inline u32 fmadd(u32 dbl, u32 rd, u32 rn, u32 rm, u32 ra) {
    return 0x1F000000u | dbl << 22 | rm << 16 | ra << 10 | rn << 5 | rd;
}
inline u32 fmadd_form(bool negate, bool sub, u32 w) { return w | u32{negate} << 21 | u32{sub} << 15; }
inline u32 scvtf(u32 sf, u32 dbl, u32 rd, u32 rn) { return 0x1E220000u | sf << 31 | dbl << 22 | rn << 5 | rd; }
inline u32 ucvtf(u32 sf, u32 dbl, u32 rd, u32 rn) { return 0x1E230000u | sf << 31 | dbl << 22 | rn << 5 | rd; }
inline u32 fcvtzs(u32 sf, u32 dbl, u32 rd, u32 rn) { return 0x1E380000u | sf << 31 | dbl << 22 | rn << 5 | rd; }
inline u32 fcvtzu(u32 sf, u32 dbl, u32 rd, u32 rn) { return 0x1E390000u | sf << 31 | dbl << 22 | rn << 5 | rd; }
inline u32 fmov_to_gpr(u32 sf, u32 rd, u32 vn) { return (sf ? 0x9E660000u : 0x1E260000u) | vn << 5 | rd; }
inline u32 fmov_from_gpr(u32 sf, u32 vd, u32 rn) { return (sf ? 0x9E670000u : 0x1E270000u) | rn << 5 | vd; }
enum class VOp3 : u32 { FAdd = 0x4E20D400, FSub = 0x4EA0D400, FMul = 0x6E20DC00, FDiv = 0x6E20FC00, Orr = 0x4EA01C00 };
inline u32 vop3(VOp3 op, u32 dbl, u32 rd, u32 rn, u32 rm) { return u32(op) | dbl << 22 | rm << 16 | rn << 5 | rd; }
inline u32 vfsqrt(u32 dbl, u32 rd, u32 rn) { return 0x6EA1F800u | dbl << 22 | rn << 5 | rd; }
inline u32 vfmisc(u32 word, u32 dbl, u32 rd, u32 rn) { return word | dbl << 22 | rn << 5 | rd; }
constexpr u32 vfabs = 0x4EA0F800, vfneg = 0x6EA0F800, vscvtf = 0x4E21D800, vfcvtzs = 0x4EA1B800;
constexpr u32 vfmla = 0x4E20CC00, vfcmgt = 0x6EA0E400, vfcmge = 0x6E20E400, vfcmeq = 0x4E20E400;
inline u32 vf3(u32 word, u32 dbl, u32 rd, u32 rn, u32 rm) { return word | dbl << 22 | rm << 16 | rn << 5 | rd; }
inline u32 vfmul_lane0(u32 dbl, u32 rd, u32 rn, u32 rm) { return 0x4F809000u | dbl << 22 | rm << 16 | rn << 5 | rd; }
inline u32 vmov(u32 rd, u32 rn) { return vop3(VOp3::Orr, 0, rd, rn, rn); }
inline u32 vdup_lane0(u32 dbl, u32 rd, u32 rn) { return (dbl ? 0x4E080400u : 0x4E040400u) | rn << 5 | rd; }
inline u32 vdup_byte(u32 rd, u32 rn) { return 0x4E010C00u | rn << 5 | rd; }
inline u32 vmovi_zero(u32 rd) { return 0x6F00E400u | rd; }
inline u32 vins_d1(u32 rd, u32 rn) { return 0x4E181C00u | rn << 5 | rd; }
inline u32 vreg3(u32 word, u32 rd, u32 rn, u32 rm) { return word | rm << 16 | rn << 5 | rd; }
inline u32 vsame(u32 u, u32 size, u32 opc, u32 rd, u32 rn, u32 rm) {
    return vreg3(0x4E200400u | u << 29 | size << 22 | opc << 11, rd, rn, rm);
}
inline u32 vlong(bool high, u32 u, u32 size, u32 opc, u32 rd, u32 rn, u32 rm) {
    return vreg3(0x0E200000u | u32{high} << 30 | u << 29 | size << 22 | opc << 12, rd, rn, rm);
}
inline u32 vmull(bool high, bool uns, u32 size, u32 rd, u32 rn, u32 rm) { return vlong(high, uns, size, 12, rd, rn, rm); }
inline u32 vmisc(bool q, u32 u, u32 size, u32 opc, u32 rd, u32 rn) {
    return 0x0E200800u | u32{q} << 30 | u << 29 | size << 22 | opc << 12 | rn << 5 | rd;
}
inline u32 vneg(u32 size, u32 rd, u32 rn) { return vmisc(true, 1, size, 11, rd, rn); }
inline u32 vabs(u32 size, u32 rd, u32 rn) { return vmisc(true, 0, size, 11, rd, rn); }
inline u32 vnot(u32 rd, u32 rn) { return vmisc(true, 1, 0, 5, rd, rn); }
inline u32 vsign(u32 size, u32 rd, u32 rn) { return vmisc(true, 0, size, 10, rd, rn); }
inline u32 vxtn(u32 size, u32 rd, u32 rn) { return vmisc(false, 0, size, 18, rd, rn); }
inline u32 vrev64(u32 size, u32 rd, u32 rn) { return vmisc(true, 0, size, 0, rd, rn); }
inline u32 vaddlp(u32 size, u32 rd, u32 rn) { return vmisc(true, 1, size, 2, rd, rn); }
inline u32 vadalp(u32 size, u32 rd, u32 rn) { return vmisc(true, 1, size, 6, rd, rn); }
inline u32 vpermute(u32 size, u32 opc, u32 rd, u32 rn, u32 rm) { return vreg3(0x4E000800u | size << 22 | opc << 12, rd, rn, rm); }
inline u32 vext(u32 rd, u32 rn, u32 rm, u32 bytes) { return vreg3(0x6E000000u | bytes << 11, rd, rn, rm); }
inline u32 vtbl(u32 rd, u32 rn, u32 rm) { return vreg3(0x4E000000u, rd, rn, rm); }
inline u32 vshift(bool q, u32 u, u32 opc, u32 immhb, u32 rd, u32 rn) {
    return 0x0F000400u | u32{q} << 30 | u << 29 | immhb << 16 | opc << 11 | rn << 5 | rd;
}
inline u32 vshr(bool uns, u32 size, u32 rd, u32 rn, u32 n) { return vshift(true, uns, 0, (16u << size) - n, rd, rn); }
inline u32 vshl(u32 size, u32 rd, u32 rn, u32 n) { return vshift(true, 0, 10, (8u << size) + n, rd, rn); }
inline u32 vsri(u32 size, u32 rd, u32 rn, u32 n) { return vshift(true, 1, 8, (16u << size) - n, rd, rn); }
inline u32 vxtl(bool uns, u32 size, u32 rd, u32 rn, bool high = false) { return vshift(high, uns, 20, 8u << size, rd, rn); }
inline u32 vdup_lane(u32 size, u32 rd, u32 rn, u32 lane) { return 0x4E000400u | (2 * lane + 1) << (16 + size) | rn << 5 | rd; }
inline u32 vdup_gpr(u32 size, u32 rd, u32 rn) { return 0x4E000C00u | 1u << (16 + size) | rn << 5 | rd; }
inline u32 vins_lane(u32 size, u32 rd, u32 to, u32 rn, u32 from) {
    return 0x6E000400u | (2 * to + 1) << (16 + size) | from << (11 + size) | rn << 5 | rd;
}
inline u32 vins_gpr(u32 size, u32 rd, u32 to, u32 rn) { return 0x4E001C00u | (2 * to + 1) << (16 + size) | rn << 5 | rd; }
inline u32 vumov(u32 size, u32 rd, u32 rn, u32 lane) {
    return 0x0E003C00u | u32{size == 3} << 30 | (2 * lane + 1) << (16 + size) | rn << 5 | rd;
}
inline u32 vlogic(u32 u, u32 size, u32 rd, u32 rn, u32 rm) { return vsame(u, size, 3, rd, rn, rm); }
inline u32 vbsl(u32 rd, u32 rn, u32 rm) { return vlogic(1, 1, rd, rn, rm); }
inline u32 vbit(u32 rd, u32 rn, u32 rm) { return vlogic(1, 2, rd, rn, rm); }
inline u32 vbif(u32 rd, u32 rn, u32 rm) { return vlogic(1, 3, rd, rn, rm); }
inline u32 vmovi(u32 op, u32 cmode, u32 imm8, u32 rd) {
    return 0x4F000400u | op << 29 | (imm8 >> 5) << 16 | cmode << 12 | (imm8 & 31) << 5 | rd;
}
inline u32 vmovi_for(u64 v, u32 rd) {
    bool mask = true;
    u32 bits = 0;
    for (u32 k = 0; k < 8; ++k) {
        u32 b = u32(v >> (8 * k)) & 255;
        mask &= b == 0 || b == 255, bits |= (b & 1) << k;
    }
    if (mask) return vmovi(1, 14, bits, rd);
    if (v == (v & 255) * 0x0101010101010101u) return vmovi(0, 14, u32(v & 255), rd);
    if (u32(v) != v >> 32) return 0;
    for (u32 inv = 0; inv < 2; ++inv) {
        u32 w = inv ? ~u32(v) : u32(v);
        for (u32 k = 0; k < 4; ++k)
            if ((w & ~(255u << (8 * k))) == 0) return vmovi(inv, 2 * k, w >> (8 * k), rd);
        if ((w & 0xFFFF) == w >> 16)
            for (u32 k = 0; k < 2; ++k)
                if ((w & 0xFFFF & ~(255u << (8 * k))) == 0) return vmovi(inv, 8 + 2 * k, (w & 0xFFFF) >> (8 * k), rd);
        if ((w & 0xFFFF00FF) == 0xFF) return vmovi(inv, 12, w >> 8 & 255, rd);
        if ((w & 0xFF00FFFF) == 0xFFFF) return vmovi(inv, 13, w >> 16 & 255, rd);
    }
    return 0;
}
inline u32 vushr_d(u32 rd, u32 rn, u32 s) { return 0x7F000400u | (128 - s) << 16 | rn << 5 | rd; }
inline u32 vsli_d(u32 rd, u32 rn, u32 s) { return 0x7F005400u | (64 + s) << 16 | rn << 5 | rd; }
inline u32 vushr_2s(u32 rd, u32 rn, u32 s) { return 0x2F000400u | (64 - s) << 16 | rn << 5 | rd; }
inline u32 vsli_2s(u32 rd, u32 rn, u32 s) { return 0x2F005400u | (32 + s) << 16 | rn << 5 | rd; }
inline u32 fabd(u32 dbl, u32 rd, u32 rn, u32 rm) { return 0x7EA0D400u | dbl << 22 | rm << 16 | rn << 5 | rd; }
inline u32 cnt8b(u32 vd, u32 vn) { return 0x0E205800u | vn << 5 | vd; }
inline u32 addv8b(u32 vd, u32 vn) { return 0x0E31B800u | vn << 5 | vd; }

inline bool keeps_flags(u32 w) {
    if ((w & 0x0A000000) == 0x08000000) return true;
    if ((w & 0x1C000000) == 0x10000000)
        return !((w & 0x1F000000) == 0x11000000 && w >> 29 & 1) && (w & 0x7F800000) != 0x72000000;
    if ((w & 0x1F000000) == 0x0A000000) return (w >> 29 & 3) != 3;
    if ((w & 0x1F000000) == 0x0B000000) return !(w >> 29 & 1);
    if ((w & 0x1F000000) == 0x1B000000 || (w & 0x3FE00000) == 0x1AC00000) return true;
    if ((w & 0x0E000000) != 0x0E000000) return false;
    return (w & 0x5F200000) != 0x1E200000 || !((w >> 10 & 3) == 1 || (w >> 10 & 3) == 3 || (w >> 10 & 15) == 8);
}

inline bool selects(u32 w) { return (w & 0x1FE00000) == 0x1A800000 || (w & 0x5F200C00) == 0x1E200C00; }

struct A64Asm {
    static_assert(std::endian::native == std::endian::little, "the linker writes the words' host bytes");
    Vec<u32> code;
    [[nodiscard]] usize pos() const { return code.size() * 4; }
    void ins(u32 w) { code.push_back(w); }
    void set(usize p, u32 w) { code[p / 4] = w; }
    [[nodiscard]] u32 at(usize p) const { return code[p / 4]; }
    [[nodiscard]] bool flags_kept(usize from, bool readers = true) const {
        if (from > pos() || pos() - from > 64) return false;
        for (usize p = from; p < pos(); p += 4)
            if (!keeps_flags(at(p)) && !(readers && selects(at(p)))) return false;
        return true;
    }
    void mov_imm(u32 sf, u32 rd, u64 v) {
        if (!(v >> 32)) sf = 0;
        u32 n = sf ? 4 : 2;
        if (!sf) v &= 0xFFFFFFFFu;
        u64 all = sf ? ~u64{0} : 0xFFFFFFFFu;
        int zeros = 0, ones = 0;
        for (u32 k = 0; k < n; ++k) {
            u32 h = (v >> (16 * k)) & 0xFFFF;
            zeros += h == 0, ones += h == 0xFFFF;
        }
        if (zeros < int(n) - 1 && ones < int(n) - 1)
            if (i32 m = bitmask_imm(v, sf); m >= 0) return ins(logic_imm(Logic::Orr, sf, rd, 31, u32(m)));
        for (u32 k = 0; sf && zeros < 2 && ones < 2 && k < 4; ++k) {
            u64 near = (v & ~(u64{0xFFFF} << (16 * k))) | (v >> (16 * (k ^ 2)) & 0xFFFF) << (16 * k);
            if (i32 m = bitmask_imm(near, 1); m >= 0) return ins(logic_imm(Logic::Orr, 1, rd, 31, u32(m))), ins(movk(1, rd, v >> (16 * k) & 0xFFFF, k));
        }
        bool inv = ones > zeros;
        u64 base = inv ? all : 0;
        bool first = true;
        for (u32 k = 0; k < n; ++k) {
            u32 h = (v >> (16 * k)) & 0xFFFF;
            if (h == ((base >> (16 * k)) & 0xFFFF)) continue;
            if (first) ins(inv ? movn(sf, rd, ~h & 0xFFFF, k) : movz(sf, rd, h, k));
            else ins(movk(sf, rd, h, k));
            first = false;
        }
        if (first) ins(inv ? movn(sf, rd, 0, 0) : movz(sf, rd, 0, 0));
    }
};

}
