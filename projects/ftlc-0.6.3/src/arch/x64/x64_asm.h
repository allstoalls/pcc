// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl::X64 {

enum Reg : i8 {
    RAX, RCX, RDX, RBX, RSP, RBP, RSI, RDI, R8, R9, R10, R11, R12, R13, R14, R15,
    XMM0 = 16, XMM1, XMM2, XMM3, XMM4, XMM5, XMM6, XMM7, XMM8, XMM9, XMM10, XMM11, XMM12, XMM13, XMM14, XMM15,
    ZMM16 = 32, ZMM17,
    NoReg = -1,
};

inline bool is_xmm(i8 r) { return r >= XMM0; }
inline bool fits8(i64 v) { return v >= -128 && v <= 127; }

struct Mem {
    i8 base = NoReg, index = NoReg;
    u8 scale = 1;
    i32 disp = 0;
    bool operator==(const Mem&) const = default;
};

enum Cond : u8 { CO = 0, CNO, CB, CAE, CE, CNE, CBE, CA, CS, CNS, CP, CNP, CL, CGE, CLE, CG };
enum class Alu : u8 { Add = 0, Or = 1, Adc = 2, Sbb = 3, And = 4, Sub = 5, Xor = 6, Cmp = 7 };
enum class Unary : u8 { Not = 2, Neg = 3, Mul = 4, Imul = 5, Div = 6, Idiv = 7 };
enum class Shift : u8 { Rol = 0, Ror = 1, Shl = 4, Shr = 5, Sar = 7 };
inline Cond invert(Cond c) { return static_cast<Cond>(c ^ 1); }

class CodeBuf {
   public:
    CodeBuf() = default;
    CodeBuf(const CodeBuf& o) { append(o.p_, o.n_); }
    CodeBuf(CodeBuf&& o) noexcept : p_(o.p_), n_(o.n_), cap_(o.cap_) { o.p_ = nullptr, o.n_ = o.cap_ = 0; }
    CodeBuf& operator=(const CodeBuf& o) {
        if (this != &o) n_ = 0, append(o.p_, o.n_);
        return *this;
    }
    CodeBuf& operator=(CodeBuf&& o) noexcept {
        if (this != &o) {
            std::free(p_);
            p_ = o.p_, n_ = o.n_, cap_ = o.cap_;
            o.p_ = nullptr, o.n_ = o.cap_ = 0;
        }
        return *this;
    }
    ~CodeBuf() { std::free(p_); }
    [[nodiscard]] usize size() const { return n_; }
    [[nodiscard]] bool empty() const { return n_ == 0; }
    [[nodiscard]] usize capacity() const { return cap_; }
    u8* data() { return p_; }
    [[nodiscard]] const u8* data() const { return p_; }
    u8& operator[](usize k) { return p_[k]; }
    [[nodiscard]] u8 operator[](usize k) const { return p_[k]; }
    [[nodiscard]] u8 back() const { return p_[n_ - 1]; }
    void pop_back() { --n_; }
    void push_back(u8 b) {
        if (n_ == cap_) grow(n_ + 1);
        p_[n_++] = b;
    }
    void reserve(usize c) {
        if (c > cap_) set_capacity(c);
    }
    void resize(usize n) {
        if (n > cap_) grow(n);
        if (n > n_) std::memset(p_ + n_, 0, n - n_);
        n_ = n;
    }
    u8* tail(usize k) {
        if (cap_ - n_ < k) grow(n_ + k);
        return p_ + n_;
    }
    void commit(usize k) { n_ += k; }

   private:
    void append(const u8* from, usize k) {
        if (!k) return;
        std::memcpy(tail(k), from, k);
        n_ += k;
    }
    void grow(usize need) { set_capacity(max({need, cap_ * 2, usize{256}})); }
    void set_capacity(usize c) {
        void* p = std::realloc(p_, c);
        if (!p) std::abort();
        p_ = static_cast<u8*>(p), cap_ = c;
    }
    u8* p_ = nullptr;
    usize n_ = 0, cap_ = 0;
};

class Asm {
   public:
    CodeBuf code;
    usize last_abs_disp = SIZE_MAX;
    bool rip_rel = false;
    bool last_abs_rip = false;
    bool keep_flags = false;
    usize moves_from = 0, moves_to = SIZE_MAX;
    void note_move(u8 op, usize at) {
        if ((op & 0xFC) != 0x88 && op != 0x8D) return;
        if (moves_to != at) moves_from = at;
        moves_to = here();
    }
    [[nodiscard]] bool flags_held(usize end) const { return end == here() || (moves_to == here() && moves_from <= end); }
    Mem stored;
    usize stored_end = SIZE_MAX;
    Mem xstored;
    usize xstored_end = SIZE_MAX;
    usize anded_end = SIZE_MAX;
    usize unparked_end = SIZE_MAX;
    i32 anded_imm = 0;
    Reg stored_reg = NoReg, xstored_reg = NoReg, anded = NoReg;

    usize pos() {
        forget_last();
        return code.size();
    }
    void forget_last() { stored_end = xstored_end = anded_end = unparked_end = SIZE_MAX; }
    [[nodiscard]] usize here() const { return code.size(); }
    void byte(u8 b) { code.push_back(b); }
    void u32le(u32 v) {
        u8* w = code.tail(4);
        for (int i = 0; i < 4; ++i) w[i] = u8(v >> (i * 8));
        code.commit(4);
    }
    void u64le(u64 v) {
        u8* w = code.tail(8);
        for (int i = 0; i < 8; ++i) w[i] = u8(v >> (i * 8));
        code.commit(8);
    }
    void patch64(usize at, u64 v) { patch32(at, u32(v)), patch32(at + 4, u32(v >> 32)); }
    void patch32(usize at, u32 v) {
        for (int i = 0; i < 4; ++i) code[at + i] = u8(v >> (i * 8));
    }

    void rr(InitList<u8> opcode, int reg, int rm, bool w, bool byte_rm = false, int prefix = -1) {
        reg &= 15;
        rm &= 15;
        u8* out = code.tail(3 + opcode.size());
        usize n = 0;
        if (prefix >= 0) out[n++] = u8(prefix);
        u8 rex = u8(0x40 | int(w) << 3 | (reg >> 1 & 4) | rm >> 3);
        if (rex != 0x40 || (byte_rm && rm >= 4)) out[n++] = rex;
        for (u8 o : opcode) out[n++] = o;
        out[n++] = u8(0xC0 | ((reg & 7) << 3) | (rm & 7));
        code.commit(n);
        note_move(*opcode.begin(), here() - n);
    }
    void rm(InitList<u8> opcode, int reg, const Mem& m, bool w, bool byte_reg = false, int prefix = -1) {
        if (opcode.size() == 1 && (*opcode.begin() | 1) == 0x87) [[unlikely]]
            fatal("internal: xchg with a memory operand outside an atomic");
        usize at = here();
        rm_any(opcode, reg, m, w, byte_reg, prefix);
        note_move(*opcode.begin(), at);
    }
    void atomic_xchg(int reg, const Mem& m, int size) {
        rm_any({u8(size == 1 ? 0x86 : 0x87)}, reg, m, size == 8, size == 1, size == 2 ? 0x66 : -1);
    }
    void segment(const Mem& m) {
        if (target_os_windows && !m.scale) byte(0x65);
    }
    void rm_any(InitList<u8> opcode, int reg, const Mem& m, bool w, bool byte_reg, int prefix) {
        segment(m);
        reg &= 15;
        usize k = opcode.size();
        u8* out = code.tail(k + 8);
        usize n = 0;
        if (prefix >= 0) out[n++] = u8(prefix);
        int b = m.base, x = m.index;
        u8 rex = u8(0x40 | int(w) << 3 | (reg >> 1 & 4) | ext_bit(x) << 1 | ext_bit(b));
        if (rex != 0x40 || (byte_reg && reg >= 4)) out[n++] = rex;
        const u8* p = opcode.begin();
        out[n++] = p[0];
        if (k > 1) [[unlikely]] {
            out[n++] = p[1];
            if (k > 2) out[n++] = p[2];
        }
        if (x == NoReg && b != NoReg && !rip_rel) {
            bool sib = (b & 7) == 4;
            int mod = (m.disp == 0 && (b & 7) != 5) ? 0 : fits8(m.disp) ? 1 : 2;
            out[n++] = u8(mod << 6 | (reg & 7) << 3 | (b & 7));
            out[n] = 0x24;
            n += sib;
            std::memcpy(out + n, &m.disp, 4);
            code.commit(n + (mod == 2 ? 4 : mod));
            return;
        }
        code.commit(n);
        modrm_mem(reg, m);
    }
    static int ext_bit(int r) { return (r & ~(r >> 31)) >> 3 & 1; }
    void frame_rm(u8 op, int reg, const Mem& m, bool w) {
        u8* out = code.tail(8);
        u8 rex = u8(0x40 | int(w) << 3 | (reg >> 1 & 4));
        out[0] = rex;
        usize n = rex != 0x40;
        out[n] = op;
        bool sib = m.base == RSP;
        int mod = (m.disp == 0 && sib) ? 0 : fits8(m.disp) ? 1 : 2;
        out[n + 1] = u8(mod << 6 | (reg & 7) << 3 | m.base);
        out[n + 2] = 0x24;
        n += 2 + sib;
        std::memcpy(out + n, &m.disp, 4);
        code.commit(n + (mod == 2 ? 4 : mod));
        note_move(op, here() - n - (mod == 2 ? 4 : mod));
    }
    void modrm_mem(int reg, const Mem& m) {
        int b = m.base, x = m.index;
        int r3 = (reg & 7) << 3;
        u8* out = code.tail(3);
        usize n = 0;
        if (b == NoReg) {
            last_abs_rip = rip_rel && x == NoReg;
            if (last_abs_rip) {
                out[n++] = u8(0x05 | r3);
            } else if (m.scale == 1 && x >= 0 && x < 8 && x != RSP) {
                out[n++] = u8(0x80 | r3 | x);
            } else {
                out[n++] = u8(0x04 | r3);
                out[n++] = x == NoReg ? u8{0x25} : u8(sc(m.scale) << 6 | (x & 7) << 3 | 5);
            }
            code.commit(n);
            last_abs_disp = here();
            u32le(u32(m.disp));
            return;
        }
        int mod = rip_rel ? 2 : (m.disp == 0 && (b & 7) != 5) ? 0 : fits8(m.disp) ? 1 : 2;
        if (x != NoReg || (b & 7) == 4) {
            out[n++] = u8(mod << 6 | r3 | 4);
            out[n++] = u8(sc(m.scale) << 6 | ((x == NoReg ? 4 : x) & 7) << 3 | (b & 7));
        } else {
            out[n++] = u8(mod << 6 | r3 | (b & 7));
        }
        if (mod == 1) out[n++] = u8(m.disp);
        code.commit(n);
        if (mod != 2) return;
        if (rip_rel) last_abs_rip = false, last_abs_disp = here();
        u32le(u32(m.disp));
    }
    static int sc(u8 s) { return s == 8 ? 3 : s == 4 ? 2 : s == 2 ? 1 : 0; }

    void mov_rr(Reg d, Reg s, bool w) {
        if (d != s || !w) rr({0x89}, s, d, w);
    }
    void mov_rm(Reg d, const Mem& m, bool w) {
        if (code.size() == stored_end && m == stored && !is_xmm(d) && !is_xmm(stored_reg)) {
            mov_rr(d, stored_reg, w);
            return;
        }
        rm({0x8B}, d, m, w);
    }
    void mov_mr(const Mem& m, Reg s, int size) {
        switch (size) {
            case 1: rm({0x88}, s, m, false, true); break;
            case 2: rm({0x89}, s, m, false, false, 0x66); break;
            case 4: rm({0x89}, s, m, false); break;
            default:
                rm({0x89}, s, m, true);
                if (m.base != NoReg) stored = m, stored_reg = s, stored_end = code.size();
                break;
        }
    }
    void mov_mi(const Mem& m, i32 imm, int size) {
        switch (size) {
            case 1:
                rm({0xC6}, 0, m, false);
                byte(u8(imm));
                break;
            case 2:
                rm({0xC7}, 0, m, false, false, 0x66);
                byte(u8(imm));
                byte(u8(imm >> 8));
                break;
            case 4:
                rm({0xC7}, 0, m, false);
                u32le(u32(imm));
                break;
            default:
                rm({0xC7}, 0, m, true);
                u32le(u32(imm));
                break;
        }
    }
    void mov_ri(Reg d, i64 imm, bool w) {
        if (!w || (imm >= 0 && imm <= 0xffffffffLL)) {
            if (imm == 0 && !keep_flags) {
                rr({0x31}, d, d, false);
                return;
            }
            mov_r_i32(d, u32(imm));
        } else if (fits_i32(imm)) {
            rr({0xC7}, 0, d, true);
            u32le(u32(imm));
        } else {
            byte(u8(0x48 | (d >= 8 ? 1 : 0)));
            byte(u8(0xB8 + (d & 7)));
            u64le(u64(imm));
        }
    }
    void mov_r_i32(Reg d, u32 imm) {
        if (d >= 8) byte(0x41);
        byte(u8(0xB8 + (d & 7)));
        u32le(imm);
    }
    void lea(Reg d, const Mem& m, bool w = true) { rm({0x8D}, d, m, w); }
    void movsx8(Reg d, Reg s, bool w = false) { rr({0x0F, 0xBE}, d, s, w, true); }
    void movzx8(Reg d, Reg s) { rr({0x0F, 0xB6}, d, s, false, true); }
    void movsx16(Reg d, Reg s, bool w = false) { rr({0x0F, 0xBF}, d, s, w); }
    void movzx16(Reg d, Reg s) { rr({0x0F, 0xB7}, d, s, false); }
    void movsxd(Reg d, Reg s) {
        if (d == RAX && s == RAX) byte(0x48), byte(0x98);
        else rr({0x63}, d, s, true);
    }
    void load_ext(Reg d, const Mem& m, int size, bool sign, bool w) {
        switch (size) {
            case 1: rm({0x0F, u8(sign ? 0xBE : 0xB6)}, d, m, w && sign); break;
            case 2: rm({0x0F, u8(sign ? 0xBF : 0xB7)}, d, m, w && sign); break;
            case 4:
                if (w && sign) rm({0x63}, d, m, true);
                else rm({0x8B}, d, m, false);
                break;
            default: rm({0x8B}, d, m, true); break;
        }
    }

    void alu_rr(Alu op, Reg d, Reg s, bool w) { rr({u8(int(op) * 8 + 1)}, s, d, w); }
    void alu_rm(Alu op, Reg d, const Mem& m, bool w) {
        if (code.size() == stored_end && m == stored && !is_xmm(stored_reg)) return alu_rr(op, d, stored_reg, w);
        rm({u8(int(op) * 8 + 3)}, d, m, w);
    }
    void alu_ri(Alu a, Reg d, i32 imm, bool w) {
        int op = int(a);
        if (a == Alu::And && imm >= 0) w = false;
        if (a == Alu::Cmp && imm == 0) {
            rr({0x85}, d, d, w);
            return;
        }
        if (fits8(imm)) {
            rr({0x83}, op, d, w);
            byte(u8(imm));
        } else if (d == RAX) {
            if (w) byte(0x48);
            byte(u8(op * 8 + 5));
            u32le(u32(imm));
        } else {
            rr({0x81}, op, d, w);
            u32le(u32(imm));
        }
        if (a == Alu::And && !w) anded = d, anded_imm = imm, anded_end = code.size();
    }
    void alu_mi(Alu a, const Mem& m, i32 imm, bool w) {
        int op = int(a);
        if (fits8(imm)) {
            rm({0x83}, op, m, w);
            byte(u8(imm));
        } else {
            rm({0x81}, op, m, w);
            u32le(u32(imm));
        }
    }
    void alu_mr(Alu op, const Mem& m, Reg s, bool w) { rm({u8(int(op) * 8 + 1)}, s, m, w); }
    void test_rr(Reg a, Reg b, bool w) { rr({0x85}, b, a, w); }
    void test_ri(Reg r, i32 imm) {
        if (code.size() == anded_end && r == anded && imm == anded_imm) return;
        if (imm >= 0 && imm <= 255) {
            if (r == RAX) byte(0xA8);
            else rr({0xF6}, 0, r, false, true);
            byte(u8(imm));
            return;
        }
        if (r == RAX) byte(0xA9);
        else rr({0xF7}, 0, r, false);
        u32le(u32(imm));
    }
    void imul_rr(Reg d, Reg s, bool w) { rr({0x0F, 0xAF}, d, s, w); }
    void bsr(Reg d, Reg s, bool w) { rr({0x0F, 0xBD}, d, s, w); }
    void bsf(Reg d, Reg s, bool w) { rr({0x0F, 0xBC}, d, s, w); }
    void bswap(Reg r, bool w) {
        u8 rex = 0x40 | (w ? 8 : 0) | (r >= 8 ? 1 : 0);
        if (rex != 0x40) byte(rex);
        byte(0x0F);
        byte(u8(0xC8 + (r & 7)));
    }
    void imul_rm(Reg d, const Mem& m, bool w) { rm({0x0F, 0xAF}, d, m, w); }
    void imul_rri(Reg d, Reg s, i32 imm, bool w) {
        if (fits8(imm)) {
            rr({0x6B}, d, s, w);
            byte(u8(imm));
        } else {
            rr({0x69}, d, s, w);
            u32le(u32(imm));
        }
    }
    void imul_rmi(Reg d, const Mem& m, i32 imm, bool w) {
        if (fits8(imm)) {
            rm({0x6B}, d, m, w);
            byte(u8(imm));
        } else {
            rm({0x69}, d, m, w);
            u32le(u32(imm));
        }
    }
    void unary(Unary op, Reg r, bool w) { rr({0xF7}, int(op), r, w); }
    void unary_m(Unary op, const Mem& m, bool w) { rm({0xF7}, int(op), m, w); }
    void cqo(bool w) {
        if (w) byte(0x48);
        byte(0x99);
    }
    void shift_cl(Shift op, Reg r, bool w) { rr({0xD3}, int(op), r, w); }
    void shift_i(Shift op, Reg r, u8 n, bool w) {
        if (n == 1) return rr({0xD1}, int(op), r, w);
        rr({0xC1}, int(op), r, w);
        byte(n);
    }
    void alu8_rr(u8 op, Reg d, Reg s) {
        u8 rex = u8(0x40 | ((s & 15) >= 8 ? 4 : 0) | ((d & 15) >= 8 ? 1 : 0));
        if (rex != 0x40 || (s & 15) >= 4 || (d & 15) >= 4) byte(rex);
        byte(op);
        byte(u8(0xC0 | ((s & 7) << 3) | (d & 7)));
    }
    void setcc(Cond c, Reg r) { rr({0x0F, u8(0x90 + c)}, 0, r, false, true); }
    void cmov(Cond c, Reg d, Reg s, bool w) { rr({0x0F, u8(0x40 + c)}, d, s, w); }
    void cmov_rm(Cond c, Reg d, const Mem& m, bool w) { rm({0x0F, u8(0x40 + c)}, d, m, w); }
    void xchg(Reg a, Reg b) { rr({0x87}, a, b, true); }

    usize jcc(Cond c) {
        byte(0x0F);
        byte(u8(0x80 + c));
        u32le(0);
        return pos() - 4;
    }
    usize jmp() {
        byte(0xE9);
        u32le(0);
        return pos() - 4;
    }
    usize call() {
        byte(0xE8);
        u32le(0);
        return pos() - 4;
    }
    void ret() { byte(0xC3); }
    void push(Reg r) {
        if (r >= 8) byte(0x41);
        byte(u8(0x50 + (r & 7)));
    }
    void push_imm(i32 v) {
        if (fits8(v)) byte(0x6A), byte(u8(v));
        else byte(0x68), u32le(u32(v));
    }
    void push_m(const Mem& m) { rm({0xFF}, 6, m, false); }
    void pop(Reg r) {
        if (r >= 8) byte(0x41);
        byte(u8(0x58 + (r & 7)));
    }
    void syscall() {
        byte(0x0F);
        byte(0x05);
    }
    void ud2() {
        byte(0x0F);
        byte(0x0B);
    }

    bool vex_mode = false;
    static int vex_pp(int prefix) { return prefix == 0x66 ? 1 : prefix == 0xF3 ? 2 : prefix == 0xF2 ? 3 : 0; }
    static bool vex_no_src(int prefix, u8 op, bool mem) {
        switch (op) {
            case 0x10:
            case 0x11: return mem || prefix == 0x66 || prefix == 0;
            case 0x51:
            case 0x5A: return prefix == 0x66 || prefix == 0;
            case 0x28: case 0x29: case 0x2C: case 0x2D: case 0x2E: case 0x2F: case 0x50: case 0x5B: case 0x6E:
            case 0x6F: case 0x70: case 0x7E: case 0x7F: case 0xD6: case 0xD7: case 0xE6: return true;
            default: return false;
        }
    }
    void sse_rr(u8 prefix, u8 op, int d, int s, bool w = false) {
        if (!vex_mode) {
            rr({0x0F, op}, d, s, w, false, prefix ? prefix : -1);
        } else if (op >= 0x71 && op <= 0x73) {
            vex_rr(1, vex_pp(prefix), op, d, s, s, false, w);
        } else {
            vex_rr(1, vex_pp(prefix), op, d, vex_no_src(prefix, op, false) ? 0 : d, s, false, w);
        }
    }
    void sse_rm(u8 prefix, u8 op, int d, const Mem& m, bool w = false) {
        if (vex_mode) vex_rm(1, vex_pp(prefix), op, d, vex_no_src(prefix, op, true) ? 0 : d, m, false, w);
        else rm({0x0F, op}, d, m, w, false, prefix ? prefix : -1);
    }
    void movaps_rr(Reg d, Reg s) {
        if (d != s) sse_rr(0, 0x28, d, s);
    }
    void movsd_rm(Reg d, const Mem& m) { sse_rm(0xF2, 0x10, d, m); }

    void fma_sd_rr(u8 op, int d, int v, int s, bool w = true) { vex_rr(2, 1, op, d, v, s, false, w); }
    void fma_sd_rm(u8 op, int d, int v, const Mem& m, bool w = true) { vex_rm(2, 1, op, d, v, m, false, w); }
    void movsd_mr(const Mem& m, Reg s) { sse_rm(0xF2, 0x11, s, m); }
    void movups_rm(Reg d, const Mem& m) { sse_rm(0, 0x10, d, m); }
    void movups_mr(const Mem& m, Reg s) { sse_rm(0, 0x11, s, m); }
    void movq_xr(Reg x, Reg r) { sse_rr(0x66, 0x6E, x, r, true); }
    void movq_rx(Reg r, Reg x) { sse_rr(0x66, 0x7E, x, r, true); }
    void xorpd(Reg d, Reg s) { sse_rr(0x66, 0x57, d, s); }

    template <class Put>
    static void vex_prefix(Put&& put, int map, int pp, bool w, bool l, int reg, int vvvv, int x, int b) {
        int r = reg & 8, xx = x & 8, bb = b & 8, v = ~vvvv & 15;
        if (map == 1 && !w && !xx && !bb) {
            put(0xC5);
            put(u8((r ? 0 : 0x80) | v << 3 | (l ? 4 : 0) | pp));
            return;
        }
        put(0xC4);
        put(u8((r ? 0 : 0x80) | (xx ? 0 : 0x40) | (bb ? 0 : 0x20) | map));
        put(u8((w ? 0x80 : 0) | v << 3 | (l ? 4 : 0) | pp));
    }
    void vex_prefix(int map, int pp, bool w, bool l, int reg, int vvvv, int x, int b) {
        vex_prefix([&](u8 c) { byte(c); }, map, pp, w, l, reg, vvvv, x, b);
    }
    void vex_rr(int map, int pp, u8 op, int reg, int vvvv, int rm, bool l, bool w = false) {
        vex_prefix(map, pp, w, l, reg, vvvv, 0, rm);
        byte(op);
        byte(u8(0xC0 | (reg & 7) << 3 | (rm & 7)));
    }
    void vex_rm(int map, int pp, u8 op, int reg, int vvvv, const Mem& m, bool l, bool w = false) {
        segment(m);
        vex_prefix(map, pp, w, l, reg, vvvv, m.index == NoReg ? 0 : m.index, m.base == NoReg ? 0 : m.base);
        byte(op);
        modrm_mem(reg, m);
    }
    void vmovdqu_rm(Reg d, const Mem& m, bool l) {
        if (d >= ZMM16) evex_rm(1, 2, 0x6F, d, 0, m, l, true, l ? 32 : 16);
        else vex_rm(1, 2, 0x6F, d, 0, m, l);
    }
    void vmovdqu_mr(const Mem& m, Reg s, bool l) {
        if (s >= ZMM16) evex_rm(1, 2, 0x7F, s, 0, m, l, true, l ? 32 : 16);
        else vex_rm(1, 2, 0x7F, s, 0, m, l);
    }
#if FTLC_CUDA
    void vmovntdq_mr(const Mem& m, Reg s) { vex_rm(1, 1, 0xE7, s, 0, m, true); }
#endif
    void vmovaps_rr(Reg d, Reg s, bool l) {
        if (d == s) return;
        if ((s & 8) && !(d & 8)) vex_rr(1, 0, 0x29, s, 0, d, l);
        else vex_rr(1, 0, 0x28, d, 0, s, l);
    }
    static int hi4(int r) { return r >= ZMM16 ? 1 : 0; }
    template <class Put>
    static void evex_prefix(Put&& put, int map, int pp, bool w, int ll, int reg, int vvvv, bool x, int b, int aaa,
                            bool z, bool bc) {
        put(0x62);
        put(u8((reg & 8 ? 0 : 0x80) | (x ? 0 : 0x40) | (b & 8 ? 0 : 0x20) | (hi4(reg) ? 0 : 0x10) | map));
        put(u8((w ? 0x80 : 0) | (~vvvv & 15) << 3 | 4 | pp));
        put(u8((z ? 0x80 : 0) | ll << 5 | (bc ? 0x10 : 0) | (hi4(vvvv) ? 0 : 8) | (aaa & 7)));
    }
    void evex_prefix(int map, int pp, bool w, int ll, int reg, int vvvv, bool x, int b, int aaa = 0, bool z = false,
                     bool bc = false) {
        evex_prefix([&](u8 c) { byte(c); }, map, pp, w, ll, reg, vvvv, x, b, aaa, z, bc);
    }
    void evex_rr(int map, int pp, u8 op, int reg, int vvvv, int rm, int ll, bool w = false, int aaa = 0,
                 bool z = false, bool bc = false) {
        evex_prefix(map, pp, w, ll, reg, vvvv, hi4(rm), rm, aaa, z, bc);
        byte(op);
        byte(u8(0xC0 | (reg & 7) << 3 | (rm & 7)));
    }
    void evex_rm(int map, int pp, u8 op, int reg, int vvvv, const Mem& m, int ll, bool w, int n, int aaa = 0,
                 bool z = false) {
        segment(m);
        evex_prefix(map, pp, w, ll, reg, vvvv, m.index != NoReg && (m.index & 8), m.base == NoReg ? 0 : m.base, aaa,
                    z);
        byte(op);
        if (m.base == NoReg || rip_rel || m.disp == 0 || m.disp % n || m.disp / n < -128 || m.disp / n > 127) {
            modrm_mem(reg, m);
            if (m.base != NoReg && !rip_rel && m.disp != 0 && fits8(m.disp)) {
                u8 d8 = code.back();
                code.pop_back();
                usize mo = code.size() - ((m.index != NoReg || (m.base & 7) == 4) ? 2 : 1);
                code[mo] = u8((code[mo] & 0x3F) | 0x80);
                u32le(u32(i32(i8(d8))));
            }
            return;
        }
        Mem s = m;
        s.disp = m.disp / n;
        modrm_mem(reg, s);
    }
    void vmovdqu64_rm(Reg d, const Mem& m) { evex_rm(1, 2, 0x6F, d, 0, m, 2, true, 64); }
    void vmovdqu64_mr(const Mem& m, Reg s) { evex_rm(1, 2, 0x7F, s, 0, m, 2, true, 64); }
    void vmovdqa64_rr(Reg d, Reg s) {
        if (d != s) evex_rr(1, 1, 0x6F, d, 0, s, 2, true);
    }
    void kmovq_kr(int k, Reg r) { vex_rr(1, 3, 0x92, k, 0, r, false, true); }
    void kmovq_rk(Reg r, int k) { vex_rr(1, 3, 0x93, r, 0, k, false, true); }
    void kortestq(int a, int b) { vex_rr(1, 0, 0x98, a, 0, b, false, true); }

    void vzeroupper() {
        byte(0xC5);
        byte(0xF8);
        byte(0x77);
    }
};

}
