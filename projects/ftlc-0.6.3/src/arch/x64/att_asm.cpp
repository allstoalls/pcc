// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "arch/x64/att_asm.h"
#include "arch/x64/x64_asm.h"

#include <cctype>

namespace Ftl {

int asm_data_width(StringView d) {
    if (d == ".byte") return 1;
    if (d == ".word" || d == ".short" || d == ".value" || d == ".2byte") return 2;
    if (d == ".long" || d == ".int" || d == ".4byte") return 4;
    return d == ".quad" || d == ".8byte" ? 8 : 0;
}

StringView asm_trim(StringView s) {
    while (!s.empty() && (s.front() == ' ' || s.front() == '\t')) s.remove_prefix(1);
    while (!s.empty() && (s.back() == ' ' || s.back() == '\t' || s.back() == '\r')) s.remove_suffix(1);
    return s;
}
namespace {
using X64::fits8;

constexpr const char* const gpr64[] = {"rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi"};
constexpr const char* const gpr8[] = {"al", "cl", "dl", "bl", "spl", "bpl", "sil", "dil"};
constexpr const char* const shifts[] = {"rol", "ror", "rcl", "rcr", "shl", "shr", "sal", "sar"};
bool is_shift(StringView n) {
    return n == "shld" || n == "shrd" || any_of(shifts, [&](const char* s) { return n == s; });
}
constexpr const char* const cond_names[] = {"o", "no", "b", "nb", "e", "ne", "be", "nbe", "s", "ns", "p", "np", "l",
    "nl", "le", "nle", "c", "nc", "nae", "ae", "z", "nz", "na", "a", "pe", "po", "nge", "ge", "ng", "g"};
constexpr u8 cond_codes[] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 2, 3, 2, 3, 4, 5, 6, 7, 10, 11,
    12, 13, 14, 15};

int cond_code(StringView s) {
    for (usize k = 0; k < std::size(cond_names); ++k)
        if (s == cond_names[k]) return cond_codes[k];
    return -1;
}

struct Operand {
    char kind = 0;
    bool high = false;
    bool star = false;
    bool rip = false;
    bool addr32 = false;
    bool tpoff = false;
    bool got = false;
    u8 seg = 0;
    int cls = 0, reg = 0;
    int base = -1, index = -1, scale = 1;
    int mask = 0, bcst = 0;
    bool zero = false;
    i64 imm = 0;
    String label;
    String sym, minus;
    i64 label_imm = 0;
    bool gpr() const { return kind == 'r' && cls <= 8; }
    bool vec() const { return kind == 'r' && cls >= 16; }
};

struct Fixed { StringView name; const char* bytes; };
constexpr Fixed fixed_ops[] = {
    {"nop", "\x90"}, {"pause", "\xF3\x90"}, {"mfence", "\x0F\xAE\xF0"}, {"lfence", "\x0F\xAE\xE8"},
    {"sfence", "\x0F\xAE\xF8"}, {"cpuid", "\x0F\xA2"}, {"rdtsc", "\x0F\x31"}, {"rdtscp", "\x0F\x01\xF9"},
    {"xgetbv", "\x0F\x01\xD0"}, {"xsetbv", "\x0F\x01\xD1"}, {"syscall", "\x0F\x05"}, {"cld", "\xFC"}, {"std", "\xFD"},
    {"clc", "\xF8"}, {"stc", "\xF9"}, {"cmc", "\xF5"}, {"cltd", "\x99"}, {"cdq", "\x99"}, {"cqto", "\x48\x99"},
    {"cqo", "\x48\x99"}, {"cltq", "\x48\x98"}, {"cdqe", "\x48\x98"}, {"cwtl", "\x98"}, {"cwde", "\x98"},
    {"cbtw", "\x66\x98"}, {"cwtd", "\x66\x99"}, {"leave", "\xC9"}, {"ret", "\xC3"}, {"retq", "\xC3"}, {"hlt", "\xF4"},
    {"ud2", "\x0F\x0B"}, {"int3", "\xCC"}, {"pushfq", "\x9C"}, {"pushf", "\x9C"}, {"popfq", "\x9D"}, {"popf", "\x9D"},
    {"lahf", "\x9F"}, {"sahf", "\x9E"}, {"movsb", "\xA4"}, {"movsw", "\x66\xA5"}, {"movsl", "\xA5"},
    {"movsq", "\x48\xA5"}, {"stosb", "\xAA"}, {"stosw", "\x66\xAB"}, {"stosl", "\xAB"}, {"stosq", "\x48\xAB"},
    {"lodsb", "\xAC"}, {"lodsw", "\x66\xAD"}, {"lodsl", "\xAD"}, {"lodsq", "\x48\xAD"}, {"scasb", "\xAE"},
    {"scasw", "\x66\xAF"}, {"scasl", "\xAF"}, {"scasq", "\x48\xAF"}, {"cmpsb", "\xA6"}, {"cmpsw", "\x66\xA7"},
    {"cmpsl", "\xA7"}, {"cmpsq", "\x48\xA7"}, {"emms", "\x0F\x77"}, {"vzeroupper", "\xC5\xF8\x77"},
    {"vzeroall", "\xC5\xFC\x77"}, {"serialize", "\x0F\x01\xE8"}, {"rdpkru", "\x0F\x01\xEE"},
    {"wrpkru", "\x0F\x01\xEF"}, {"xtest", "\x0F\x01\xD6"}, {"xend", "\x0F\x01\xD5"}, {"endbr64", "\xF3\x0F\x1E\xFA"},
    {"wbnoinvd", "\xF3\x0F\x09"}, {"clui", "\xF3\x0F\x01\xEE"}, {"stui", "\xF3\x0F\x01\xEF"},
    {"testui", "\xF3\x0F\x01\xED"}, {"xsusldtrk", "\xF2\x0F\x01\xE8"}, {"xresldtrk", "\xF2\x0F\x01\xE9"},
    {"fninit", "\xDB\xE3"}, {"fnclex", "\xDB\xE2"}, {"fwait", "\x9B"}, {"lock", "\xF0"}, {"rep", "\xF3"},
    {"repe", "\xF3"}, {"repz", "\xF3"}, {"repne", "\xF2"}, {"repnz", "\xF2"}, {"data16", "\x66"},
    {"saveprevssp", "\xF3\x0F\x01\xEA"}, {"setssbsy", "\xF3\x0F\x01\xE8"}, {"pconfig", "\x0F\x01\xC5"},
    {"finit", "\x9B\xDB\xE3"}, {"fclex", "\x9B\xDB\xE2"}, {"wait", "\x9B"}, {"fld1", "\xD9\xE8"},
    {"fldl2t", "\xD9\xE9"}, {"fldl2e", "\xD9\xEA"}, {"fldpi", "\xD9\xEB"}, {"fldlg2", "\xD9\xEC"},
    {"fldln2", "\xD9\xED"}, {"fldz", "\xD9\xEE"}, {"fchs", "\xD9\xE0"}, {"fabs", "\xD9\xE1"}, {"ftst", "\xD9\xE4"},
    {"fxam", "\xD9\xE5"}, {"f2xm1", "\xD9\xF0"}, {"fyl2x", "\xD9\xF1"}, {"fptan", "\xD9\xF2"},
    {"fpatan", "\xD9\xF3"}, {"fxtract", "\xD9\xF4"}, {"fprem1", "\xD9\xF5"}, {"fdecstp", "\xD9\xF6"},
    {"fincstp", "\xD9\xF7"}, {"fprem", "\xD9\xF8"}, {"fyl2xp1", "\xD9\xF9"}, {"fsqrt", "\xD9\xFA"},
    {"fsincos", "\xD9\xFB"}, {"frndint", "\xD9\xFC"}, {"fscale", "\xD9\xFD"}, {"fsin", "\xD9\xFE"},
    {"fcos", "\xD9\xFF"}, {"fnop", "\xD9\xD0"}, {"fcompp", "\xDE\xD9"}, {"fucompp", "\xDA\xE9"},
    {"cli", "\xFA"}, {"sti", "\xFB"}, {"swapgs", "\x0F\x01\xF8"}, {"wrmsr", "\x0F\x30"}, {"rdmsr", "\x0F\x32"},
    {"rdpmc", "\x0F\x33"}, {"invd", "\x0F\x08"}, {"wbinvd", "\x0F\x09"}, {"clts", "\x0F\x06"}, {"iretq", "\x48\xCF"},
    {"stac", "\x0F\x01\xCB"}, {"clac", "\x0F\x01\xCA"}, {"sysret", "\x0F\x07"}, {"sysretl", "\x0F\x07"}, {"sysretq", "\x48\x0F\x07"},
};

struct ExtOp {
    StringView name;
    StringView opcode;
    u8 prefix, ext, flags;
};
constexpr StringView op_0f00("\x0F\x00", 2);
constexpr ExtOp ext_ops[] = {
    {"fxsave", "\x0F\xAE", 0, 0, 1}, {"fxrstor", "\x0F\xAE", 0, 1, 1}, {"ldmxcsr", "\x0F\xAE", 0, 2, 1},
    {"stmxcsr", "\x0F\xAE", 0, 3, 1}, {"xsave", "\x0F\xAE", 0, 4, 1}, {"xrstor", "\x0F\xAE", 0, 5, 1},
    {"xsaveopt", "\x0F\xAE", 0, 6, 1}, {"clflush", "\x0F\xAE", 0, 7, 1}, {"clflushopt", "\x0F\xAE", 0x66, 7, 1},
    {"clwb", "\x0F\xAE", 0x66, 6, 1}, {"xsavec", "\x0F\xC7", 0, 4, 1}, {"xsaves", "\x0F\xC7", 0, 5, 1},
    {"xrstors", "\x0F\xC7", 0, 3, 1}, {"fxsave64", "\x0F\xAE", 0, 0, 5}, {"fxrstor64", "\x0F\xAE", 0, 1, 5},
    {"xsave64", "\x0F\xAE", 0, 4, 5}, {"xrstor64", "\x0F\xAE", 0, 5, 5}, {"xsaveopt64", "\x0F\xAE", 0, 6, 5},
    {"xsavec64", "\x0F\xC7", 0, 4, 5}, {"xsaves64", "\x0F\xC7", 0, 5, 5}, {"xrstors64", "\x0F\xC7", 0, 3, 5},
    {"prefetchnta", "\x0F\x18", 0, 0, 1}, {"prefetcht0", "\x0F\x18", 0, 1, 1}, {"prefetcht1", "\x0F\x18", 0, 2, 1},
    {"prefetcht2", "\x0F\x18", 0, 3, 1}, {"prefetchw", "\x0F\x0D", 0, 1, 1}, {"prefetchit1", "\x0F\x18", 0, 6, 1},
    {"prefetchit0", "\x0F\x18", 0, 7, 1}, {"cldemote", "\x0F\x1C", 0, 0, 1}, {"cmpxchg8b", "\x0F\xC7", 0, 1, 1},
    {"nop", "\x0F\x1F", 0, 0, 0},
    {"cmpxchg16b", "\x0F\xC7", 0, 1, 5}, {"rdrand", "\x0F\xC7", 0, 6, 2}, {"rdseed", "\x0F\xC7", 0, 7, 2},
    {"rdfsbase", "\x0F\xAE", 0xF3, 0, 2}, {"rdgsbase", "\x0F\xAE", 0xF3, 1, 2}, {"wrfsbase", "\x0F\xAE", 0xF3, 2, 2},
    {"wrgsbase", "\x0F\xAE", 0xF3, 3, 2}, {"rdpid", "\x0F\xC7", 0xF3, 7, 10}, {"fldcw", "\xD9", 0, 5, 1},
    {"fnstcw", "\xD9", 0, 7, 1}, {"fnstenv", "\xD9", 0, 6, 1}, {"fldenv", "\xD9", 0, 4, 1}, {"fnstsw", "\xDD", 0, 7, 1},
    {"umonitor", "\x0F\xAE", 0xF3, 6, 10}, {"umwait", "\x0F\xAE", 0xF2, 6, 2}, {"tpause", "\x0F\xAE", 0x66, 6, 2},
    {"rdsspq", "\x0F\x1E", 0xF3, 1, 2}, {"rdsspd", "\x0F\x1E", 0xF3, 1, 2}, {"incsspq", "\x0F\xAE", 0xF3, 5, 2},
    {"incsspd", "\x0F\xAE", 0xF3, 5, 2}, {"rstorssp", "\x0F\x01", 0xF3, 5, 1}, {"clrssbsy", "\x0F\xAE", 0xF3, 6, 1},
    {"senduipi", "\x0F\xC7", 0xF3, 6, 10},
    {"lgdt", "\x0F\x01", 0, 2, 1}, {"lidt", "\x0F\x01", 0, 3, 1}, {"sgdt", "\x0F\x01", 0, 0, 1},
    {"sidt", "\x0F\x01", 0, 1, 1}, {"invlpg", "\x0F\x01", 0, 7, 1}, {"ltr", op_0f00, 0, 3, 8},
    {"lldt", op_0f00, 0, 2, 8}, {"str", op_0f00, 0, 1, 8}, {"sldt", op_0f00, 0, 0, 8}, {"lmsw", "\x0F\x01", 0, 6, 8},
    {"smsw", "\x0F\x01", 0, 4, 8},
};

struct RegOp {
    StringView name;
    u8 prefix;
    const char* opcode;
};
constexpr RegOp reg_ops[] = {
    {"bsf", 0, "\x0F\xBC"}, {"bsr", 0, "\x0F\xBD"}, {"popcnt", 0xF3, "\x0F\xB8"}, {"lzcnt", 0xF3, "\x0F\xBD"},
    {"tzcnt", 0xF3, "\x0F\xBC"}, {"adcx", 0x66, "\x0F\x38\xF6"}, {"adox", 0xF3, "\x0F\x38\xF6"},
    {"lar", 0, "\x0F\x02"}, {"lsl", 0, "\x0F\x03"},
};

struct X87Form { StringView name; u8 opcode, ext; char form; };
constexpr X87Form x87_ops[] = {
    {"flds", 0xD9, 0, 'm'}, {"fldl", 0xDD, 0, 'm'}, {"fldt", 0xDB, 5, 'm'}, {"fsts", 0xD9, 2, 'm'},
    {"fstl", 0xDD, 2, 'm'}, {"fstps", 0xD9, 3, 'm'}, {"fstpl", 0xDD, 3, 'm'}, {"fstpt", 0xDB, 7, 'm'},
    {"filds", 0xDF, 0, 'm'}, {"fildl", 0xDB, 0, 'm'}, {"fildll", 0xDF, 5, 'm'}, {"fildq", 0xDF, 5, 'm'},
    {"fists", 0xDF, 2, 'm'}, {"fistl", 0xDB, 2, 'm'}, {"fistps", 0xDF, 3, 'm'}, {"fistpl", 0xDB, 3, 'm'},
    {"fistpll", 0xDF, 7, 'm'}, {"fistpq", 0xDF, 7, 'm'}, {"fisttps", 0xDF, 1, 'm'}, {"fisttpl", 0xDB, 1, 'm'},
    {"fisttpll", 0xDD, 1, 'm'}, {"fisttpq", 0xDD, 1, 'm'}, {"fbld", 0xDF, 4, 'm'}, {"fbstp", 0xDF, 6, 'm'},
    {"frstor", 0xDD, 4, 'm'}, {"fnsave", 0xDD, 6, 'm'},
    {"fld", 0xD9, 0, '1'}, {"fst", 0xDD, 2, '1'}, {"fstp", 0xDD, 3, '1'}, {"ffree", 0xDD, 0, '1'},
    {"ffreep", 0xDF, 0, '1'}, {"fxch", 0xD9, 1, '0'}, {"fcom", 0xD8, 2, '0'}, {"fcomp", 0xD8, 3, '0'},
    {"fucom", 0xDD, 4, '0'}, {"fucomp", 0xDD, 5, '0'}, {"fcomi", 0xDB, 6, 'c'}, {"fcomip", 0xDF, 6, 'c'},
    {"fcompi", 0xDF, 6, 'c'}, {"fucomi", 0xDB, 5, 'c'}, {"fucomip", 0xDF, 5, 'c'}, {"fucompi", 0xDF, 5, 'c'},
    {"fcmovb", 0xDA, 0, 'v'}, {"fcmovnae", 0xDA, 0, 'v'}, {"fcmove", 0xDA, 1, 'v'}, {"fcmovbe", 0xDA, 2, 'v'},
    {"fcmovna", 0xDA, 2, 'v'}, {"fcmovu", 0xDA, 3, 'v'}, {"fcmovnb", 0xDB, 0, 'v'}, {"fcmovae", 0xDB, 0, 'v'},
    {"fcmovne", 0xDB, 1, 'v'}, {"fcmovnbe", 0xDB, 2, 'v'}, {"fcmova", 0xDB, 2, 'v'}, {"fcmovnu", 0xDB, 3, 'v'},
    {"fadd", 0xD8, 0, 'a'}, {"fmul", 0xD8, 1, 'a'}, {"fsub", 0xD8, 4, 'a'}, {"fsubr", 0xD8, 5, 'a'},
    {"fdiv", 0xD8, 6, 'a'}, {"fdivr", 0xD8, 7, 'a'}, {"faddp", 0xDE, 0, 'p'}, {"fmulp", 0xDE, 1, 'p'},
    {"fsubp", 0xDE, 4, 'p'}, {"fsubrp", 0xDE, 5, 'p'}, {"fdivp", 0xDE, 6, 'p'}, {"fdivrp", 0xDE, 7, 'p'},
};
constexpr StringView x87_arith[] = {"add", "mul", "com", "comp", "sub", "subr", "div", "divr"};

enum : u8 { VImm = 1, VW = 2, VStore = 4, VGpr = 8, VVexW = 16 };
struct VecOp { StringView name; u8 pp, map, opcode, store, flags; };
constexpr VecOp vec_ops[] = {
    {"movaps", 0, 1, 0x28, 0x29, 0}, {"movups", 0, 1, 0x10, 0x11, 0}, {"movapd", 1, 1, 0x28, 0x29, 0},
    {"movupd", 1, 1, 0x10, 0x11, 0}, {"movdqa", 1, 1, 0x6F, 0x7F, 0}, {"movdqu", 2, 1, 0x6F, 0x7F, 0},
    {"movss", 2, 1, 0x10, 0x11, 0}, {"movsd", 3, 1, 0x10, 0x11, 0}, {"movlps", 0, 1, 0x12, 0x13, 0},
    {"movhps", 0, 1, 0x16, 0x17, 0}, {"movlpd", 1, 1, 0x12, 0x13, 0}, {"movhpd", 1, 1, 0x16, 0x17, 0},
    {"movhlps", 0, 1, 0x12, 0, 0}, {"movlhps", 0, 1, 0x16, 0, 0}, {"movntps", 0, 1, 0x2B, 0x2B, 0},
    {"movntpd", 1, 1, 0x2B, 0x2B, 0}, {"movntdq", 1, 1, 0xE7, 0xE7, 0}, {"movntdqa", 1, 2, 0x2A, 0, 0},
    {"lddqu", 3, 1, 0xF0, 0, 0}, {"movddup", 3, 1, 0x12, 0, 0}, {"movshdup", 2, 1, 0x16, 0, 0},
    {"movsldup", 2, 1, 0x12, 0, 0}, {"ucomiss", 0, 1, 0x2E, 0, 0}, {"ucomisd", 1, 1, 0x2E, 0, 0},
    {"comiss", 0, 1, 0x2F, 0, 0}, {"comisd", 1, 1, 0x2F, 0, 0}, {"shufps", 0, 1, 0xC6, 0, VImm},
    {"shufpd", 1, 1, 0xC6, 0, VImm}, {"cmpps", 0, 1, 0xC2, 0, VImm}, {"cmppd", 1, 1, 0xC2, 0, VImm},
    {"cmpss", 2, 1, 0xC2, 0, VImm}, {"cmpsd", 3, 1, 0xC2, 0, VImm}, {"unpcklps", 0, 1, 0x14, 0, 0},
    {"unpckhps", 0, 1, 0x15, 0, 0}, {"unpcklpd", 1, 1, 0x14, 0, 0}, {"unpckhpd", 1, 1, 0x15, 0, 0},
    {"cvtsi2ss", 2, 1, 0x2A, 0, VGpr}, {"cvtsi2sd", 3, 1, 0x2A, 0, VGpr}, {"cvttss2si", 2, 1, 0x2C, 0, VGpr},
    {"cvttsd2si", 3, 1, 0x2C, 0, VGpr}, {"cvtss2si", 2, 1, 0x2D, 0, VGpr}, {"cvtsd2si", 3, 1, 0x2D, 0, VGpr},
    {"cvtss2sd", 2, 1, 0x5A, 0, 0}, {"cvtsd2ss", 3, 1, 0x5A, 0, 0}, {"cvtps2pd", 0, 1, 0x5A, 0, 0},
    {"cvtpd2ps", 1, 1, 0x5A, 0, 0}, {"cvtdq2ps", 0, 1, 0x5B, 0, 0}, {"cvtps2dq", 1, 1, 0x5B, 0, 0},
    {"cvttps2dq", 2, 1, 0x5B, 0, 0}, {"cvtdq2pd", 2, 1, 0xE6, 0, 0}, {"cvttpd2dq", 1, 1, 0xE6, 0, 0},
    {"cvtpd2dq", 3, 1, 0xE6, 0, 0}, {"movmskps", 0, 1, 0x50, 0, 0}, {"movmskpd", 1, 1, 0x50, 0, 0},
    {"pmovmskb", 1, 1, 0xD7, 0, 0}, {"haddps", 3, 1, 0x7C, 0, 0}, {"haddpd", 1, 1, 0x7C, 0, 0},
    {"hsubps", 3, 1, 0x7D, 0, 0}, {"hsubpd", 1, 1, 0x7D, 0, 0}, {"addsubps", 3, 1, 0xD0, 0, 0},
    {"addsubpd", 1, 1, 0xD0, 0, 0}, {"punpcklbw", 1, 1, 0x60, 0, 0}, {"punpcklwd", 1, 1, 0x61, 0, 0},
    {"punpckldq", 1, 1, 0x62, 0, 0}, {"packsswb", 1, 1, 0x63, 0, 0}, {"pcmpgtb", 1, 1, 0x64, 0, 0},
    {"pcmpgtw", 1, 1, 0x65, 0, 0}, {"pcmpgtd", 1, 1, 0x66, 0, 0}, {"packuswb", 1, 1, 0x67, 0, 0},
    {"punpckhbw", 1, 1, 0x68, 0, 0}, {"punpckhwd", 1, 1, 0x69, 0, 0}, {"punpckhdq", 1, 1, 0x6A, 0, 0},
    {"packssdw", 1, 1, 0x6B, 0, 0}, {"punpcklqdq", 1, 1, 0x6C, 0, 0}, {"punpckhqdq", 1, 1, 0x6D, 0, 0},
    {"pshufd", 1, 1, 0x70, 0, VImm}, {"pshufhw", 2, 1, 0x70, 0, VImm}, {"pshuflw", 3, 1, 0x70, 0, VImm},
    {"pcmpeqb", 1, 1, 0x74, 0, 0}, {"pcmpeqw", 1, 1, 0x75, 0, 0}, {"pcmpeqd", 1, 1, 0x76, 0, 0},
    {"psrlw", 1, 1, 0xD1, 0, 0}, {"psrld", 1, 1, 0xD2, 0, 0}, {"psrlq", 1, 1, 0xD3, 0, 0},
    {"paddq", 1, 1, 0xD4, 0, 0}, {"pmullw", 1, 1, 0xD5, 0, 0}, {"psubusb", 1, 1, 0xD8, 0, 0},
    {"psubusw", 1, 1, 0xD9, 0, 0}, {"pminub", 1, 1, 0xDA, 0, 0}, {"pand", 1, 1, 0xDB, 0, 0},
    {"paddusb", 1, 1, 0xDC, 0, 0}, {"paddusw", 1, 1, 0xDD, 0, 0}, {"pmaxub", 1, 1, 0xDE, 0, 0},
    {"pandn", 1, 1, 0xDF, 0, 0}, {"pavgb", 1, 1, 0xE0, 0, 0}, {"psraw", 1, 1, 0xE1, 0, 0},
    {"psrad", 1, 1, 0xE2, 0, 0}, {"pavgw", 1, 1, 0xE3, 0, 0}, {"pmulhuw", 1, 1, 0xE4, 0, 0},
    {"pmulhw", 1, 1, 0xE5, 0, 0}, {"psubsb", 1, 1, 0xE8, 0, 0}, {"psubsw", 1, 1, 0xE9, 0, 0},
    {"pminsw", 1, 1, 0xEA, 0, 0}, {"por", 1, 1, 0xEB, 0, 0}, {"paddsb", 1, 1, 0xEC, 0, 0},
    {"paddsw", 1, 1, 0xED, 0, 0}, {"pmaxsw", 1, 1, 0xEE, 0, 0}, {"pxor", 1, 1, 0xEF, 0, 0},
    {"psllw", 1, 1, 0xF1, 0, 0}, {"pslld", 1, 1, 0xF2, 0, 0}, {"psllq", 1, 1, 0xF3, 0, 0},
    {"pmuludq", 1, 1, 0xF4, 0, 0}, {"pmaddwd", 1, 1, 0xF5, 0, 0}, {"psadbw", 1, 1, 0xF6, 0, 0},
    {"psubb", 1, 1, 0xF8, 0, 0}, {"psubw", 1, 1, 0xF9, 0, 0}, {"psubd", 1, 1, 0xFA, 0, 0},
    {"psubq", 1, 1, 0xFB, 0, 0}, {"paddb", 1, 1, 0xFC, 0, 0}, {"paddw", 1, 1, 0xFD, 0, 0},
    {"paddd", 1, 1, 0xFE, 0, 0}, {"pinsrw", 1, 1, 0xC4, 0, VImm}, {"pextrw", 1, 1, 0xC5, 0, VImm},
    {"pshufb", 1, 2, 0x00, 0, 0}, {"phaddw", 1, 2, 0x01, 0, 0}, {"phaddd", 1, 2, 0x02, 0, 0},
    {"pmaddubsw", 1, 2, 0x04, 0, 0}, {"phsubw", 1, 2, 0x05, 0, 0}, {"phsubd", 1, 2, 0x06, 0, 0},
    {"psignb", 1, 2, 0x08, 0, 0}, {"psignw", 1, 2, 0x09, 0, 0}, {"psignd", 1, 2, 0x0A, 0, 0},
    {"pmulhrsw", 1, 2, 0x0B, 0, 0}, {"ptest", 1, 2, 0x17, 0, 0}, {"pabsb", 1, 2, 0x1C, 0, 0},
    {"pabsw", 1, 2, 0x1D, 0, 0}, {"pabsd", 1, 2, 0x1E, 0, 0}, {"pmovsxbw", 1, 2, 0x20, 0, 0},
    {"pmovsxbd", 1, 2, 0x21, 0, 0}, {"pmovsxbq", 1, 2, 0x22, 0, 0}, {"pmovsxwd", 1, 2, 0x23, 0, 0},
    {"pmovsxwq", 1, 2, 0x24, 0, 0}, {"pmovsxdq", 1, 2, 0x25, 0, 0}, {"pmuldq", 1, 2, 0x28, 0, 0},
    {"pcmpeqq", 1, 2, 0x29, 0, 0}, {"packusdw", 1, 2, 0x2B, 0, 0}, {"pmovzxbw", 1, 2, 0x30, 0, 0},
    {"pmovzxbd", 1, 2, 0x31, 0, 0}, {"pmovzxbq", 1, 2, 0x32, 0, 0}, {"pmovzxwd", 1, 2, 0x33, 0, 0},
    {"pmovzxwq", 1, 2, 0x34, 0, 0}, {"pmovzxdq", 1, 2, 0x35, 0, 0}, {"pcmpgtq", 1, 2, 0x37, 0, 0},
    {"pminsb", 1, 2, 0x38, 0, 0}, {"pminsd", 1, 2, 0x39, 0, 0}, {"pminuw", 1, 2, 0x3A, 0, 0},
    {"pminud", 1, 2, 0x3B, 0, 0}, {"pmaxsb", 1, 2, 0x3C, 0, 0}, {"pmaxsd", 1, 2, 0x3D, 0, 0},
    {"pmaxuw", 1, 2, 0x3E, 0, 0}, {"pmaxud", 1, 2, 0x3F, 0, 0}, {"pmulld", 1, 2, 0x40, 0, 0},
    {"aesimc", 1, 2, 0xDB, 0, 0}, {"aesenc", 1, 2, 0xDC, 0, 0}, {"aesenclast", 1, 2, 0xDD, 0, 0},
    {"aesdec", 1, 2, 0xDE, 0, 0}, {"aesdeclast", 1, 2, 0xDF, 0, 0}, {"roundps", 1, 3, 0x08, 0, VImm},
    {"roundpd", 1, 3, 0x09, 0, VImm}, {"roundss", 1, 3, 0x0A, 0, VImm}, {"roundsd", 1, 3, 0x0B, 0, VImm},
    {"blendps", 1, 3, 0x0C, 0, VImm}, {"blendpd", 1, 3, 0x0D, 0, VImm}, {"pblendw", 1, 3, 0x0E, 0, VImm},
    {"palignr", 1, 3, 0x0F, 0, VImm}, {"pextrb", 1, 3, 0x14, 0, VImm | VStore}, {"pextrd", 1, 3, 0x16, 0, VImm | VStore},
    {"pextrq", 1, 3, 0x16, 0, VImm | VStore | VW}, {"extractps", 1, 3, 0x17, 0, VImm | VStore},
    {"pinsrb", 1, 3, 0x20, 0, VImm}, {"insertps", 1, 3, 0x21, 0, VImm}, {"pinsrd", 1, 3, 0x22, 0, VImm},
    {"pinsrq", 1, 3, 0x22, 0, VImm | VW}, {"dpps", 1, 3, 0x40, 0, VImm}, {"dppd", 1, 3, 0x41, 0, VImm},
    {"mpsadbw", 1, 3, 0x42, 0, VImm}, {"pclmulqdq", 1, 3, 0x44, 0, VImm}, {"pcmpestrm", 1, 3, 0x60, 0, VImm},
    {"pcmpestri", 1, 3, 0x61, 0, VImm}, {"pcmpistrm", 1, 3, 0x62, 0, VImm}, {"pcmpistri", 1, 3, 0x63, 0, VImm},
    {"aeskeygenassist", 1, 3, 0xDF, 0, VImm},
    {"sha1nexte", 0, 2, 0xC8, 0, 0}, {"sha1msg1", 0, 2, 0xC9, 0, 0}, {"sha1msg2", 0, 2, 0xCA, 0, 0},
    {"sha256rnds2", 0, 2, 0xCB, 0, 0}, {"sha256msg1", 0, 2, 0xCC, 0, 0}, {"sha256msg2", 0, 2, 0xCD, 0, 0},
    {"sha1rnds4", 0, 3, 0xCC, 0, VImm}, {"gf2p8affineqb", 1, 3, 0xCE, 0, VImm | VVexW},
    {"gf2p8affineinvqb", 1, 3, 0xCF, 0, VImm | VVexW}, {"gf2p8mulb", 1, 2, 0xCF, 0, 0},
};
constexpr VecOp vex_ops[] = {
    {"broadcastss", 1, 2, 0x18, 0, 0}, {"broadcastsd", 1, 2, 0x19, 0, 0}, {"broadcastf128", 1, 2, 0x1A, 0, 0},
    {"pbroadcastb", 1, 2, 0x78, 0, 0}, {"pbroadcastw", 1, 2, 0x79, 0, 0}, {"pbroadcastd", 1, 2, 0x58, 0, 0},
    {"pbroadcastq", 1, 2, 0x59, 0, 0}, {"broadcasti128", 1, 2, 0x5A, 0, 0}, {"permd", 1, 2, 0x36, 0, 0},
    {"permps", 1, 2, 0x16, 0, 0}, {"permq", 1, 3, 0x00, 0, VImm | VW}, {"permpd", 1, 3, 0x01, 0, VImm | VW},
    {"pblendd", 1, 3, 0x02, 0, VImm}, {"permilps", 1, 3, 0x04, 0, VImm}, {"permilpd", 1, 3, 0x05, 0, VImm},
    {"perm2f128", 1, 3, 0x06, 0, VImm}, {"insertf128", 1, 3, 0x18, 0, VImm},
    {"extractf128", 1, 3, 0x19, 0, VImm | VStore}, {"inserti128", 1, 3, 0x38, 0, VImm},
    {"extracti128", 1, 3, 0x39, 0, VImm | VStore}, {"perm2i128", 1, 3, 0x46, 0, VImm}, {"psllvd", 1, 2, 0x47, 0, 0},
    {"psllvq", 1, 2, 0x47, 0, VW}, {"psrlvd", 1, 2, 0x45, 0, 0}, {"psrlvq", 1, 2, 0x45, 0, VW},
    {"psravd", 1, 2, 0x46, 0, 0}, {"cvtph2ps", 1, 2, 0x13, 0, 0}, {"cvtps2ph", 1, 3, 0x1D, 0, VImm | VStore},
    {"testps", 1, 2, 0x0E, 0, 0}, {"testpd", 1, 2, 0x0F, 0, 0},
    {"maskmovps", 1, 2, 0x2C, 0x2E, 0}, {"maskmovpd", 1, 2, 0x2D, 0x2F, 0}, {"pmaskmovd", 1, 2, 0x8C, 0x8E, 0},
    {"pmaskmovq", 1, 2, 0x8C, 0x8E, VW},
};
struct EvexPart { StringView name; char form; u8 map, opcode, w, n; bool vex; };
constexpr EvexPart evex_parts[] = {
    {"vbroadcastss", 'B', 2, 0x18, 0, 4, true}, {"vbroadcastsd", 'B', 2, 0x19, 1, 8, true},
    {"vpbroadcastb", 'B', 2, 0x78, 0, 1, true}, {"vpbroadcastw", 'B', 2, 0x79, 0, 2, true},
    {"vpbroadcastd", 'B', 2, 0x58, 0, 4, true}, {"vpbroadcastq", 'B', 2, 0x59, 1, 8, true},
    {"vbroadcasti32x4", 'B', 2, 0x5A, 0, 16, false}, {"vbroadcasti64x2", 'B', 2, 0x5A, 1, 16, false},
    {"vbroadcasti32x8", 'B', 2, 0x5B, 0, 32, false}, {"vbroadcasti64x4", 'B', 2, 0x5B, 1, 32, false},
    {"vbroadcastf32x4", 'B', 2, 0x1A, 0, 16, false}, {"vbroadcastf64x2", 'B', 2, 0x1A, 1, 16, false},
    {"vbroadcastf32x8", 'B', 2, 0x1B, 0, 32, false}, {"vbroadcastf64x4", 'B', 2, 0x1B, 1, 32, false},
    {"vextracti32x4", 'X', 3, 0x39, 0, 16, false}, {"vextracti64x2", 'X', 3, 0x39, 1, 16, false},
    {"vextracti32x8", 'X', 3, 0x3B, 0, 32, false}, {"vextracti64x4", 'X', 3, 0x3B, 1, 32, false},
    {"vextractf32x4", 'X', 3, 0x19, 0, 16, false}, {"vextractf64x2", 'X', 3, 0x19, 1, 16, false},
    {"vextractf32x8", 'X', 3, 0x1B, 0, 32, false}, {"vextractf64x4", 'X', 3, 0x1B, 1, 32, false},
    {"vinserti32x4", 'N', 3, 0x38, 0, 16, false}, {"vinserti64x2", 'N', 3, 0x38, 1, 16, false},
    {"vinserti32x8", 'N', 3, 0x3A, 0, 32, false}, {"vinserti64x4", 'N', 3, 0x3A, 1, 32, false},
    {"vinsertf32x4", 'N', 3, 0x18, 0, 16, false}, {"vinsertf64x2", 'N', 3, 0x18, 1, 16, false},
    {"vinsertf32x8", 'N', 3, 0x1A, 0, 32, false}, {"vinsertf64x4", 'N', 3, 0x1A, 1, 32, false},
};
struct EvexOp { StringView name; u8 form, map, pp, opcode, ext, w, tuple, bc; bool k; u8 vex; };
constexpr EvexOp evex_table[] = {
    {"vaddpd", 'R', 1, 1, 0x58, 0, 1, 0, 8, 0, 1}, {"vaddps", 'R', 1, 0, 0x58, 0, 0, 0, 4, 0, 1},
    {"vaesdec", 'R', 2, 1, 0xDE, 0, 0, 0, 0, 0, 1}, {"vaesdeclast", 'R', 2, 1, 0xDF, 0, 0, 0, 0, 0, 1},
    {"vaesenc", 'R', 2, 1, 0xDC, 0, 0, 0, 0, 0, 1}, {"vaesenclast", 'R', 2, 1, 0xDD, 0, 0, 0, 0, 0, 1},
    {"valignd", 'I', 3, 1, 0x03, 0, 0, 0, 4, 0, 0}, {"valignq", 'I', 3, 1, 0x03, 0, 1, 0, 8, 0, 0},
    {"vandnpd", 'R', 1, 1, 0x55, 0, 1, 0, 8, 0, 1}, {"vandnps", 'R', 1, 0, 0x55, 0, 0, 0, 4, 0, 1},
    {"vandpd", 'R', 1, 1, 0x54, 0, 1, 0, 8, 0, 1}, {"vandps", 'R', 1, 0, 0x54, 0, 0, 0, 4, 0, 1},
    {"vcmppd", 'I', 1, 1, 0xC2, 0, 1, 0, 8, 1, 1}, {"vcmpps", 'I', 1, 0, 0xC2, 0, 0, 0, 4, 1, 1},
    {"vcompresspd", 'S', 2, 1, 0x8A, 0, 1, 8, 0, 0, 0}, {"vcompressps", 'S', 2, 1, 0x8A, 0, 0, 4, 0, 0, 0},
    {"vdivpd", 'R', 1, 1, 0x5E, 0, 1, 0, 8, 0, 1}, {"vdivps", 'R', 1, 0, 0x5E, 0, 0, 0, 4, 0, 1},
    {"vexpandpd", '2', 2, 1, 0x88, 0, 1, 8, 0, 0, 0}, {"vexpandps", '2', 2, 1, 0x88, 0, 0, 4, 0, 0, 0},
    {"vfmadd132pd", 'R', 2, 1, 0x98, 0, 1, 0, 8, 0, 2}, {"vfmadd132ps", 'R', 2, 1, 0x98, 0, 0, 0, 4, 0, 1},
    {"vfmadd213pd", 'R', 2, 1, 0xA8, 0, 1, 0, 8, 0, 2}, {"vfmadd213ps", 'R', 2, 1, 0xA8, 0, 0, 0, 4, 0, 1},
    {"vfmadd231pd", 'R', 2, 1, 0xB8, 0, 1, 0, 8, 0, 2}, {"vfmadd231ps", 'R', 2, 1, 0xB8, 0, 0, 0, 4, 0, 1},
    {"vfmaddsub132pd", 'R', 2, 1, 0x96, 0, 1, 0, 8, 0, 2}, {"vfmaddsub132ps", 'R', 2, 1, 0x96, 0, 0, 0, 4, 0, 1},
    {"vfmaddsub213pd", 'R', 2, 1, 0xA6, 0, 1, 0, 8, 0, 2}, {"vfmaddsub213ps", 'R', 2, 1, 0xA6, 0, 0, 0, 4, 0, 1},
    {"vfmaddsub231pd", 'R', 2, 1, 0xB6, 0, 1, 0, 8, 0, 2}, {"vfmaddsub231ps", 'R', 2, 1, 0xB6, 0, 0, 0, 4, 0, 1},
    {"vfmsub132pd", 'R', 2, 1, 0x9A, 0, 1, 0, 8, 0, 2}, {"vfmsub132ps", 'R', 2, 1, 0x9A, 0, 0, 0, 4, 0, 1},
    {"vfmsub213pd", 'R', 2, 1, 0xAA, 0, 1, 0, 8, 0, 2}, {"vfmsub213ps", 'R', 2, 1, 0xAA, 0, 0, 0, 4, 0, 1},
    {"vfmsub231pd", 'R', 2, 1, 0xBA, 0, 1, 0, 8, 0, 2}, {"vfmsub231ps", 'R', 2, 1, 0xBA, 0, 0, 0, 4, 0, 1},
    {"vfmsubadd132pd", 'R', 2, 1, 0x97, 0, 1, 0, 8, 0, 2}, {"vfmsubadd132ps", 'R', 2, 1, 0x97, 0, 0, 0, 4, 0, 1},
    {"vfmsubadd213pd", 'R', 2, 1, 0xA7, 0, 1, 0, 8, 0, 2}, {"vfmsubadd213ps", 'R', 2, 1, 0xA7, 0, 0, 0, 4, 0, 1},
    {"vfmsubadd231pd", 'R', 2, 1, 0xB7, 0, 1, 0, 8, 0, 2}, {"vfmsubadd231ps", 'R', 2, 1, 0xB7, 0, 0, 0, 4, 0, 1},
    {"vfnmadd132pd", 'R', 2, 1, 0x9C, 0, 1, 0, 8, 0, 2}, {"vfnmadd132ps", 'R', 2, 1, 0x9C, 0, 0, 0, 4, 0, 1},
    {"vfnmadd213pd", 'R', 2, 1, 0xAC, 0, 1, 0, 8, 0, 2}, {"vfnmadd213ps", 'R', 2, 1, 0xAC, 0, 0, 0, 4, 0, 1},
    {"vfnmadd231pd", 'R', 2, 1, 0xBC, 0, 1, 0, 8, 0, 2}, {"vfnmadd231ps", 'R', 2, 1, 0xBC, 0, 0, 0, 4, 0, 1},
    {"vfnmsub132pd", 'R', 2, 1, 0x9E, 0, 1, 0, 8, 0, 2}, {"vfnmsub132ps", 'R', 2, 1, 0x9E, 0, 0, 0, 4, 0, 1},
    {"vfnmsub213pd", 'R', 2, 1, 0xAE, 0, 1, 0, 8, 0, 2}, {"vfnmsub213ps", 'R', 2, 1, 0xAE, 0, 0, 0, 4, 0, 1},
    {"vfnmsub231pd", 'R', 2, 1, 0xBE, 0, 1, 0, 8, 0, 2}, {"vfnmsub231ps", 'R', 2, 1, 0xBE, 0, 0, 0, 4, 0, 1},
    {"vgf2p8affineinvqb", 'I', 3, 1, 0xCF, 0, 1, 0, 8, 0, 2}, {"vgf2p8affineqb", 'I', 3, 1, 0xCE, 0, 1, 0, 8, 0, 2},
    {"vgf2p8mulb", 'R', 2, 1, 0xCF, 0, 0, 0, 0, 0, 1}, {"vmaxpd", 'R', 1, 1, 0x5F, 0, 1, 0, 8, 0, 1},
    {"vmaxps", 'R', 1, 0, 0x5F, 0, 0, 0, 4, 0, 1}, {"vminpd", 'R', 1, 1, 0x5D, 0, 1, 0, 8, 0, 1},
    {"vminps", 'R', 1, 0, 0x5D, 0, 0, 0, 4, 0, 1}, {"vmovapd", '2', 1, 1, 0x28, 0, 1, 0, 0, 0, 1},
    {"vmovapd", 'S', 1, 1, 0x29, 0, 1, 0, 0, 0, 1}, {"vmovaps", '2', 1, 0, 0x28, 0, 0, 0, 0, 0, 1},
    {"vmovaps", 'S', 1, 0, 0x29, 0, 0, 0, 0, 0, 1}, {"vmovdqa32", '2', 1, 1, 0x6F, 0, 0, 0, 0, 0, 0},
    {"vmovdqa32", 'S', 1, 1, 0x7F, 0, 0, 0, 0, 0, 0}, {"vmovdqa64", '2', 1, 1, 0x6F, 0, 1, 0, 0, 0, 0},
    {"vmovdqa64", 'S', 1, 1, 0x7F, 0, 1, 0, 0, 0, 0}, {"vmovdqu16", '2', 1, 3, 0x6F, 0, 1, 0, 0, 0, 0},
    {"vmovdqu16", 'S', 1, 3, 0x7F, 0, 1, 0, 0, 0, 0}, {"vmovdqu32", '2', 1, 2, 0x6F, 0, 0, 0, 0, 0, 0},
    {"vmovdqu32", 'S', 1, 2, 0x7F, 0, 0, 0, 0, 0, 0}, {"vmovdqu64", '2', 1, 2, 0x6F, 0, 1, 0, 0, 0, 0},
    {"vmovdqu64", 'S', 1, 2, 0x7F, 0, 1, 0, 0, 0, 0}, {"vmovdqu8", '2', 1, 3, 0x6F, 0, 0, 0, 0, 0, 0},
    {"vmovdqu8", 'S', 1, 3, 0x7F, 0, 0, 0, 0, 0, 0}, {"vmovupd", '2', 1, 1, 0x10, 0, 1, 0, 0, 0, 1},
    {"vmovupd", 'S', 1, 1, 0x11, 0, 1, 0, 0, 0, 1}, {"vmovups", '2', 1, 0, 0x10, 0, 0, 0, 0, 0, 1},
    {"vmovups", 'S', 1, 0, 0x11, 0, 0, 0, 0, 0, 1}, {"vmulpd", 'R', 1, 1, 0x59, 0, 1, 0, 8, 0, 1},
    {"vmulps", 'R', 1, 0, 0x59, 0, 0, 0, 4, 0, 1}, {"vorpd", 'R', 1, 1, 0x56, 0, 1, 0, 8, 0, 1},
    {"vorps", 'R', 1, 0, 0x56, 0, 0, 0, 4, 0, 1}, {"vpabsb", '2', 2, 1, 0x1C, 0, 0, 0, 0, 0, 1},
    {"vpabsd", '2', 2, 1, 0x1E, 0, 0, 0, 4, 0, 1}, {"vpabsq", '2', 2, 1, 0x1F, 0, 1, 0, 8, 0, 0},
    {"vpabsw", '2', 2, 1, 0x1D, 0, 0, 0, 0, 0, 1}, {"vpackssdw", 'R', 1, 1, 0x6B, 0, 0, 0, 4, 0, 1},
    {"vpacksswb", 'R', 1, 1, 0x63, 0, 0, 0, 0, 0, 1}, {"vpackusdw", 'R', 2, 1, 0x2B, 0, 0, 0, 4, 0, 1},
    {"vpackuswb", 'R', 1, 1, 0x67, 0, 0, 0, 0, 0, 1}, {"vpaddb", 'R', 1, 1, 0xFC, 0, 0, 0, 0, 0, 1},
    {"vpaddd", 'R', 1, 1, 0xFE, 0, 0, 0, 4, 0, 1}, {"vpaddq", 'R', 1, 1, 0xD4, 0, 1, 0, 8, 0, 1},
    {"vpaddsb", 'R', 1, 1, 0xEC, 0, 0, 0, 0, 0, 1}, {"vpaddsw", 'R', 1, 1, 0xED, 0, 0, 0, 0, 0, 1},
    {"vpaddusb", 'R', 1, 1, 0xDC, 0, 0, 0, 0, 0, 1}, {"vpaddusw", 'R', 1, 1, 0xDD, 0, 0, 0, 0, 0, 1},
    {"vpaddw", 'R', 1, 1, 0xFD, 0, 0, 0, 0, 0, 1}, {"vpalignr", 'I', 3, 1, 0x0F, 0, 0, 0, 0, 0, 1},
    {"vpandd", 'R', 1, 1, 0xDB, 0, 0, 0, 4, 0, 0}, {"vpandnd", 'R', 1, 1, 0xDF, 0, 0, 0, 4, 0, 0},
    {"vpandnq", 'R', 1, 1, 0xDF, 0, 1, 0, 8, 0, 0}, {"vpandq", 'R', 1, 1, 0xDB, 0, 1, 0, 8, 0, 0},
    {"vpavgb", 'R', 1, 1, 0xE0, 0, 0, 0, 0, 0, 1}, {"vpavgw", 'R', 1, 1, 0xE3, 0, 0, 0, 0, 0, 1},
    {"vpclmulqdq", 'I', 3, 1, 0x44, 0, 0, 0, 0, 0, 1}, {"vpcmpb", 'I', 3, 1, 0x3F, 0, 0, 0, 0, 1, 0},
    {"vpcmpd", 'I', 3, 1, 0x1F, 0, 0, 0, 4, 1, 0},
    {"vpcmpeqb", 'R', 1, 1, 0x74, 0, 0, 0, 0, 1, 1}, {"vpcmpeqd", 'R', 1, 1, 0x76, 0, 0, 0, 4, 1, 1},
    {"vpcmpeqq", 'R', 2, 1, 0x29, 0, 1, 0, 8, 1, 1}, {"vpcmpeqw", 'R', 1, 1, 0x75, 0, 0, 0, 0, 1, 1},
    {"vpcmpgtb", 'R', 1, 1, 0x64, 0, 0, 0, 0, 1, 1}, {"vpcmpgtd", 'R', 1, 1, 0x66, 0, 0, 0, 4, 1, 1},
    {"vpcmpgtq", 'R', 2, 1, 0x37, 0, 1, 0, 8, 1, 1}, {"vpcmpgtw", 'R', 1, 1, 0x65, 0, 0, 0, 0, 1, 1},
    {"vpcmpq", 'I', 3, 1, 0x1F, 0, 1, 0, 8, 1, 0}, {"vpcmpub", 'I', 3, 1, 0x3E, 0, 0, 0, 0, 1, 0},
    {"vpcmpud", 'I', 3, 1, 0x1E, 0, 0, 0, 4, 1, 0}, {"vpcmpuq", 'I', 3, 1, 0x1E, 0, 1, 0, 8, 1, 0},
    {"vpcmpuw", 'I', 3, 1, 0x3E, 0, 1, 0, 0, 1, 0}, {"vpcmpw", 'I', 3, 1, 0x3F, 0, 1, 0, 0, 1, 0},
    {"vpcompressb", 'S', 2, 1, 0x63, 0, 0, 1, 0, 0, 0}, {"vpcompressd", 'S', 2, 1, 0x8B, 0, 0, 4, 0, 0, 0},
    {"vpcompressq", 'S', 2, 1, 0x8B, 0, 1, 8, 0, 0, 0}, {"vpcompressw", 'S', 2, 1, 0x63, 0, 1, 2, 0, 0, 0},
    {"vpconflictd", '2', 2, 1, 0xC4, 0, 0, 0, 4, 0, 0}, {"vpconflictq", '2', 2, 1, 0xC4, 0, 1, 0, 8, 0, 0},
    {"vpdpbusd", 'R', 2, 1, 0x50, 0, 0, 0, 4, 0, 0}, {"vpdpbusds", 'R', 2, 1, 0x51, 0, 0, 0, 4, 0, 0},
    {"vpdpwssd", 'R', 2, 1, 0x52, 0, 0, 0, 4, 0, 0}, {"vpdpwssds", 'R', 2, 1, 0x53, 0, 0, 0, 4, 0, 0},
    {"vpermb", 'R', 2, 1, 0x8D, 0, 0, 0, 0, 0, 0}, {"vpermd", 'R', 2, 1, 0x36, 0, 0, 0, 4, 0, 1},
    {"vpermi2b", 'R', 2, 1, 0x75, 0, 0, 0, 0, 0, 0}, {"vpermi2d", 'R', 2, 1, 0x76, 0, 0, 0, 4, 0, 0},
    {"vpermi2pd", 'R', 2, 1, 0x77, 0, 1, 0, 8, 0, 0}, {"vpermi2ps", 'R', 2, 1, 0x77, 0, 0, 0, 4, 0, 0},
    {"vpermi2q", 'R', 2, 1, 0x76, 0, 1, 0, 8, 0, 0}, {"vpermi2w", 'R', 2, 1, 0x75, 0, 1, 0, 0, 0, 0},
    {"vpermpd", 'R', 2, 1, 0x16, 0, 1, 0, 8, 0, 0}, {"vpermpd", 'J', 3, 1, 0x01, 0, 1, 0, 8, 0, 2},
    {"vpermps", 'R', 2, 1, 0x16, 0, 0, 0, 4, 0, 1}, {"vpermq", 'R', 2, 1, 0x36, 0, 1, 0, 8, 0, 0},
    {"vpermq", 'J', 3, 1, 0x00, 0, 1, 0, 8, 0, 2}, {"vpermt2b", 'R', 2, 1, 0x7D, 0, 0, 0, 0, 0, 0},
    {"vpermt2d", 'R', 2, 1, 0x7E, 0, 0, 0, 4, 0, 0}, {"vpermt2pd", 'R', 2, 1, 0x7F, 0, 1, 0, 8, 0, 0},
    {"vpermt2ps", 'R', 2, 1, 0x7F, 0, 0, 0, 4, 0, 0}, {"vpermt2q", 'R', 2, 1, 0x7E, 0, 1, 0, 8, 0, 0},
    {"vpermt2w", 'R', 2, 1, 0x7D, 0, 1, 0, 0, 0, 0}, {"vpermw", 'R', 2, 1, 0x8D, 0, 1, 0, 0, 0, 0},
    {"vpexpandb", '2', 2, 1, 0x62, 0, 0, 1, 0, 0, 0}, {"vpexpandd", '2', 2, 1, 0x89, 0, 0, 4, 0, 0, 0},
    {"vpexpandq", '2', 2, 1, 0x89, 0, 1, 8, 0, 0, 0}, {"vpexpandw", '2', 2, 1, 0x62, 0, 1, 2, 0, 0, 0},
    {"vplzcntd", '2', 2, 1, 0x44, 0, 0, 0, 4, 0, 0}, {"vplzcntq", '2', 2, 1, 0x44, 0, 1, 0, 8, 0, 0},
    {"vpmadd52huq", 'R', 2, 1, 0xB5, 0, 1, 0, 8, 0, 0}, {"vpmadd52luq", 'R', 2, 1, 0xB4, 0, 1, 0, 8, 0, 0},
    {"vpmaddubsw", 'R', 2, 1, 0x04, 0, 0, 0, 0, 0, 1}, {"vpmaddwd", 'R', 1, 1, 0xF5, 0, 0, 0, 0, 0, 1},
    {"vpmaxsb", 'R', 2, 1, 0x3C, 0, 0, 0, 0, 0, 1}, {"vpmaxsd", 'R', 2, 1, 0x3D, 0, 0, 0, 4, 0, 1},
    {"vpmaxsq", 'R', 2, 1, 0x3D, 0, 1, 0, 8, 0, 0}, {"vpmaxsw", 'R', 1, 1, 0xEE, 0, 0, 0, 0, 0, 1},
    {"vpmaxub", 'R', 1, 1, 0xDE, 0, 0, 0, 0, 0, 1}, {"vpmaxud", 'R', 2, 1, 0x3F, 0, 0, 0, 4, 0, 1},
    {"vpmaxuq", 'R', 2, 1, 0x3F, 0, 1, 0, 8, 0, 0}, {"vpmaxuw", 'R', 2, 1, 0x3E, 0, 0, 0, 0, 0, 1},
    {"vpminsb", 'R', 2, 1, 0x38, 0, 0, 0, 0, 0, 1}, {"vpminsd", 'R', 2, 1, 0x39, 0, 0, 0, 4, 0, 1},
    {"vpminsq", 'R', 2, 1, 0x39, 0, 1, 0, 8, 0, 0}, {"vpminsw", 'R', 1, 1, 0xEA, 0, 0, 0, 0, 0, 1},
    {"vpminub", 'R', 1, 1, 0xDA, 0, 0, 0, 0, 0, 1}, {"vpminud", 'R', 2, 1, 0x3B, 0, 0, 0, 4, 0, 1},
    {"vpminuq", 'R', 2, 1, 0x3B, 0, 1, 0, 8, 0, 0}, {"vpminuw", 'R', 2, 1, 0x3A, 0, 0, 0, 0, 0, 1},
    {"vpmuldq", 'R', 2, 1, 0x28, 0, 1, 0, 8, 0, 1}, {"vpmulhrsw", 'R', 2, 1, 0x0B, 0, 0, 0, 0, 0, 1},
    {"vpmulhuw", 'R', 1, 1, 0xE4, 0, 0, 0, 0, 0, 1}, {"vpmulhw", 'R', 1, 1, 0xE5, 0, 0, 0, 0, 0, 1},
    {"vpmulld", 'R', 2, 1, 0x40, 0, 0, 0, 4, 0, 1}, {"vpmullq", 'R', 2, 1, 0x40, 0, 1, 0, 8, 0, 0},
    {"vpmullw", 'R', 1, 1, 0xD5, 0, 0, 0, 0, 0, 1}, {"vpmultishiftqb", 'R', 2, 1, 0x83, 0, 1, 0, 8, 0, 0},
    {"vpmuludq", 'R', 1, 1, 0xF4, 0, 1, 0, 8, 0, 1}, {"vpopcntb", '2', 2, 1, 0x54, 0, 0, 0, 0, 0, 0},
    {"vpopcntd", '2', 2, 1, 0x55, 0, 0, 0, 4, 0, 0}, {"vpopcntq", '2', 2, 1, 0x55, 0, 1, 0, 8, 0, 0},
    {"vpopcntw", '2', 2, 1, 0x54, 0, 1, 0, 0, 0, 0}, {"vpord", 'R', 1, 1, 0xEB, 0, 0, 0, 4, 0, 0},
    {"vporq", 'R', 1, 1, 0xEB, 0, 1, 0, 8, 0, 0}, {"vprold", 'H', 1, 1, 0x72, 1, 0, 0, 4, 0, 0},
    {"vprolq", 'H', 1, 1, 0x72, 1, 1, 0, 8, 0, 0}, {"vprolvd", 'R', 2, 1, 0x15, 0, 0, 0, 4, 0, 0},
    {"vprolvq", 'R', 2, 1, 0x15, 0, 1, 0, 8, 0, 0}, {"vprord", 'H', 1, 1, 0x72, 0, 0, 0, 4, 0, 0},
    {"vprorq", 'H', 1, 1, 0x72, 0, 1, 0, 8, 0, 0}, {"vprorvd", 'R', 2, 1, 0x14, 0, 0, 0, 4, 0, 0},
    {"vprorvq", 'R', 2, 1, 0x14, 0, 1, 0, 8, 0, 0}, {"vpshldd", 'I', 3, 1, 0x71, 0, 0, 0, 4, 0, 0},
    {"vpshldq", 'I', 3, 1, 0x71, 0, 1, 0, 8, 0, 0}, {"vpshldvd", 'R', 2, 1, 0x71, 0, 0, 0, 4, 0, 0},
    {"vpshldvq", 'R', 2, 1, 0x71, 0, 1, 0, 8, 0, 0}, {"vpshldvw", 'R', 2, 1, 0x70, 0, 1, 0, 0, 0, 0},
    {"vpshldw", 'I', 3, 1, 0x70, 0, 1, 0, 0, 0, 0}, {"vpshrdd", 'I', 3, 1, 0x73, 0, 0, 0, 4, 0, 0},
    {"vpshrdq", 'I', 3, 1, 0x73, 0, 1, 0, 8, 0, 0}, {"vpshrdvd", 'R', 2, 1, 0x73, 0, 0, 0, 4, 0, 0},
    {"vpshrdvq", 'R', 2, 1, 0x73, 0, 1, 0, 8, 0, 0}, {"vpshrdvw", 'R', 2, 1, 0x72, 0, 1, 0, 0, 0, 0},
    {"vpshrdw", 'I', 3, 1, 0x72, 0, 1, 0, 0, 0, 0}, {"vpshufb", 'R', 2, 1, 0x00, 0, 0, 0, 0, 0, 1},
    {"vpshufd", 'J', 1, 1, 0x70, 0, 0, 0, 4, 0, 1}, {"vpshufhw", 'J', 1, 2, 0x70, 0, 0, 0, 0, 0, 1},
    {"vpshuflw", 'J', 1, 3, 0x70, 0, 0, 0, 0, 0, 1}, {"vpslld", 'R', 1, 1, 0xF2, 0, 0, 16, 0, 0, 1},
    {"vpslld", 'H', 1, 1, 0x72, 6, 0, 0, 4, 0, 1}, {"vpslldq", 'H', 1, 1, 0x73, 7, 0, 0, 0, 0, 1},
    {"vpsllq", 'R', 1, 1, 0xF3, 0, 1, 16, 0, 0, 1}, {"vpsllq", 'H', 1, 1, 0x73, 6, 1, 0, 8, 0, 1},
    {"vpsllvd", 'R', 2, 1, 0x47, 0, 0, 0, 4, 0, 1}, {"vpsllvq", 'R', 2, 1, 0x47, 0, 1, 0, 8, 0, 2},
    {"vpsllvw", 'R', 2, 1, 0x12, 0, 1, 0, 0, 0, 0}, {"vpsllw", 'R', 1, 1, 0xF1, 0, 0, 16, 0, 0, 1},
    {"vpsllw", 'H', 1, 1, 0x71, 6, 0, 0, 0, 0, 1}, {"vpsrad", 'R', 1, 1, 0xE2, 0, 0, 16, 0, 0, 1},
    {"vpsrad", 'H', 1, 1, 0x72, 4, 0, 0, 4, 0, 1}, {"vpsraq", 'R', 1, 1, 0xE2, 0, 1, 16, 0, 0, 0},
    {"vpsraq", 'H', 1, 1, 0x72, 4, 1, 0, 8, 0, 0}, {"vpsravd", 'R', 2, 1, 0x46, 0, 0, 0, 4, 0, 1},
    {"vpsravq", 'R', 2, 1, 0x46, 0, 1, 0, 8, 0, 0}, {"vpsravw", 'R', 2, 1, 0x11, 0, 1, 0, 0, 0, 0},
    {"vpsraw", 'R', 1, 1, 0xE1, 0, 0, 16, 0, 0, 1}, {"vpsraw", 'H', 1, 1, 0x71, 4, 0, 0, 0, 0, 1},
    {"vpsrld", 'R', 1, 1, 0xD2, 0, 0, 16, 0, 0, 1}, {"vpsrld", 'H', 1, 1, 0x72, 2, 0, 0, 4, 0, 1},
    {"vpsrldq", 'H', 1, 1, 0x73, 3, 0, 0, 0, 0, 1}, {"vpsrlq", 'R', 1, 1, 0xD3, 0, 1, 16, 0, 0, 1},
    {"vpsrlq", 'H', 1, 1, 0x73, 2, 1, 0, 8, 0, 1}, {"vpsrlvd", 'R', 2, 1, 0x45, 0, 0, 0, 4, 0, 1},
    {"vpsrlvq", 'R', 2, 1, 0x45, 0, 1, 0, 8, 0, 2}, {"vpsrlvw", 'R', 2, 1, 0x10, 0, 1, 0, 0, 0, 0},
    {"vpsrlw", 'R', 1, 1, 0xD1, 0, 0, 16, 0, 0, 1}, {"vpsrlw", 'H', 1, 1, 0x71, 2, 0, 0, 0, 0, 1},
    {"vpsubb", 'R', 1, 1, 0xF8, 0, 0, 0, 0, 0, 1}, {"vpsubd", 'R', 1, 1, 0xFA, 0, 0, 0, 4, 0, 1},
    {"vpsubq", 'R', 1, 1, 0xFB, 0, 1, 0, 8, 0, 1}, {"vpsubsb", 'R', 1, 1, 0xE8, 0, 0, 0, 0, 0, 1},
    {"vpsubsw", 'R', 1, 1, 0xE9, 0, 0, 0, 0, 0, 1}, {"vpsubusb", 'R', 1, 1, 0xD8, 0, 0, 0, 0, 0, 1},
    {"vpsubusw", 'R', 1, 1, 0xD9, 0, 0, 0, 0, 0, 1}, {"vpsubw", 'R', 1, 1, 0xF9, 0, 0, 0, 0, 0, 1},
    {"vpternlogd", 'I', 3, 1, 0x25, 0, 0, 0, 4, 0, 0}, {"vpternlogq", 'I', 3, 1, 0x25, 0, 1, 0, 8, 0, 0},
    {"vptestmb", 'R', 2, 1, 0x26, 0, 0, 0, 0, 1, 0}, {"vptestmd", 'R', 2, 1, 0x27, 0, 0, 0, 4, 1, 0},
    {"vptestmq", 'R', 2, 1, 0x27, 0, 1, 0, 8, 1, 0}, {"vptestmw", 'R', 2, 1, 0x26, 0, 1, 0, 0, 1, 0},
    {"vptestnmb", 'R', 2, 2, 0x26, 0, 0, 0, 0, 1, 0}, {"vptestnmd", 'R', 2, 2, 0x27, 0, 0, 0, 4, 1, 0},
    {"vptestnmq", 'R', 2, 2, 0x27, 0, 1, 0, 8, 1, 0}, {"vptestnmw", 'R', 2, 2, 0x26, 0, 1, 0, 0, 1, 0},
    {"vpunpckhbw", 'R', 1, 1, 0x68, 0, 0, 0, 0, 0, 1}, {"vpunpckhdq", 'R', 1, 1, 0x6A, 0, 0, 0, 4, 0, 1},
    {"vpunpckhqdq", 'R', 1, 1, 0x6D, 0, 1, 0, 8, 0, 1}, {"vpunpckhwd", 'R', 1, 1, 0x69, 0, 0, 0, 0, 0, 1},
    {"vpunpcklbw", 'R', 1, 1, 0x60, 0, 0, 0, 0, 0, 1}, {"vpunpckldq", 'R', 1, 1, 0x62, 0, 0, 0, 4, 0, 1},
    {"vpunpcklqdq", 'R', 1, 1, 0x6C, 0, 1, 0, 8, 0, 1}, {"vpunpcklwd", 'R', 1, 1, 0x61, 0, 0, 0, 0, 0, 1},
    {"vpxord", 'R', 1, 1, 0xEF, 0, 0, 0, 4, 0, 0}, {"vpxorq", 'R', 1, 1, 0xEF, 0, 1, 0, 8, 0, 0},
    {"vshuff32x4", 'I', 3, 1, 0x23, 0, 0, 0, 4, 0, 0}, {"vshuff64x2", 'I', 3, 1, 0x23, 0, 1, 0, 8, 0, 0},
    {"vshufi32x4", 'I', 3, 1, 0x43, 0, 0, 0, 4, 0, 0}, {"vshufi64x2", 'I', 3, 1, 0x43, 0, 1, 0, 8, 0, 0},
    {"vshufpd", 'I', 1, 1, 0xC6, 0, 1, 0, 8, 0, 1}, {"vshufps", 'I', 1, 0, 0xC6, 0, 0, 0, 4, 0, 1},
    {"vsqrtpd", '2', 1, 1, 0x51, 0, 1, 0, 8, 0, 1}, {"vsqrtps", '2', 1, 0, 0x51, 0, 0, 0, 4, 0, 1},
    {"vsubpd", 'R', 1, 1, 0x5C, 0, 1, 0, 8, 0, 1}, {"vsubps", 'R', 1, 0, 0x5C, 0, 0, 0, 4, 0, 1},
    {"vunpckhpd", 'R', 1, 1, 0x15, 0, 1, 0, 8, 0, 1}, {"vunpckhps", 'R', 1, 0, 0x15, 0, 0, 0, 4, 0, 1},
    {"vunpcklpd", 'R', 1, 1, 0x14, 0, 1, 0, 8, 0, 1}, {"vunpcklps", 'R', 1, 0, 0x14, 0, 0, 0, 4, 0, 1},
    {"vxorpd", 'R', 1, 1, 0x57, 0, 1, 0, 8, 0, 1}, {"vxorps", 'R', 1, 0, 0x57, 0, 0, 0, 4, 0, 1},
};
static_assert(std::ranges::is_sorted(evex_table, {}, &EvexOp::name));
struct VecShift { StringView name; u8 opcode, ext; };
constexpr VecShift vec_shifts[] = {
    {"psrlw", 0x71, 2}, {"psraw", 0x71, 4}, {"psllw", 0x71, 6}, {"psrld", 0x72, 2}, {"psrad", 0x72, 4},
    {"pslld", 0x72, 6}, {"psrlq", 0x73, 2}, {"psrldq", 0x73, 3}, {"psllq", 0x73, 6}, {"pslldq", 0x73, 7},
};
struct VecArith { StringView name; u8 opcode, packed_only; };
constexpr VecArith vec_arith[] = {
    {"sqrt", 0x51, 0}, {"rsqrt", 0x52, 0}, {"rcp", 0x53, 0}, {"and", 0x54, 1}, {"andn", 0x55, 1}, {"or", 0x56, 1},
    {"xor", 0x57, 1}, {"add", 0x58, 0}, {"mul", 0x59, 0}, {"sub", 0x5C, 0}, {"min", 0x5D, 0}, {"div", 0x5E, 0},
    {"max", 0x5F, 0},
};

struct Assembler {
    String& out;
    String err;
    struct Fixup {
        usize at;
        String label;
        usize stmt;
        bool short_ = false;
        char kind = 'j';
        String minus;
        i64 add = 0;
        usize after = 0;
    };
    Vec<AsmSymRef>* ext = nullptr;
    usize max_align = 1;
    struct Label { String name; usize pos, stmt; };
    Vec<Fixup> fixups;
    Vec<Label> labels;
    usize stmt_no = 0;

    explicit Assembler(String& o) : out(o) {}

    usize err_stmt = 0;
    void fail(const String& what) {
        if (err.empty()) err = what, err_stmt = stmt_no;
    }
    void bad_operands(StringView name) { fail("'" + String(name) + "' with these operands is not supported by FTLC yet"); }
    void byte(int b) { out += char(b); }
    void imm(i64 v, int n) {
        for (int k = 0; k < n; ++k) byte(int(v >> (8 * k) & 0xFF));
    }

    struct Expr {
        StringView s;
        usize p = 0;
        bool ok = true;
        void skip() {
            while (p < s.size() && (s[p] == ' ' || s[p] == '\t')) ++p;
        }
        int depth = 0;
        i64 primary() {
            if (depth == 1000) return ok = false, 0;
            ++depth;
            i64 v = unary();
            --depth;
            return v;
        }
        i64 unary() {
            skip();
            if (p >= s.size()) return ok = false, 0;
            char c = s[p];
            if (c == '-') return ++p, i64(0 - u64(primary()));
            if (c == '+') return ++p, primary();
            if (c == '~') return ++p, ~primary();
            if (c == '(') {
                ++p;
                i64 v = logic();
                skip();
                if (p < s.size() && s[p] == ')')
                    ++p;
                else
                    ok = false;
                return v;
            }
            if (c == '\'' && p + 1 < s.size()) {
                char v = s[++p];
                if (v == '\\' && p + 1 < s.size()) {
                    usize k = StringView("bfnrt").find(v = s[++p]);
                    if (k != StringView::npos) v = "\b\f\n\r\t"[k];
                }
                if (++p < s.size() && s[p] == '\'') ++p;
                return v;
            }
            if (c < '0' || c > '9') return ok = false, 0;
            usize e = p;
            while (e < s.size() && (std::isxdigit(u8(s[e])) || s[e] == 'x' || s[e] == 'X')) ++e;
            String num(s.substr(p, e - p));
            char* end = nullptr;
            u64 v = std::strtoull(num.c_str(), &end, 0);
            if (*end) ok = false;
            p = e;
            return i64(v);
        }
        bool two(char c) { return p + 1 < s.size() && s[p] == c && s[p + 1] == c; }
        i64 product() {
            i64 v = primary();
            for (skip(); p < s.size(); skip()) {
                if (s[p] == '*') {
                    ++p, v = i64(u64(v) * u64(primary()));
                } else if (s[p] == '/' || s[p] == '%') {
                    bool div = s[p++] == '/';
                    i64 d = primary();
                    if (d == 0) return ok = false, 0;
                    v = d == -1 ? (div ? i64(0 - u64(v)) : 0) : div ? v / d : v % d;
                } else if (two('<')) {
                    p += 2, v = i64(u64(v) << (primary() & 63));
                } else if (two('>')) {
                    p += 2, v >>= primary() & 63;
                } else {
                    break;
                }
            }
            return v;
        }
        i64 bits() {
            i64 v = product();
            for (skip(); p < s.size() && (s[p] == '|' || s[p] == '&' || s[p] == '^') && !two(s[p]); skip()) {
                char c = s[p++];
                i64 w = product();
                v = c == '|' ? v | w : c == '&' ? v & w : v ^ w;
            }
            return v;
        }
        i64 sum() {
            i64 v = bits();
            for (skip(); p < s.size() && (s[p] == '+' || s[p] == '-'); skip()) {
                bool add = s[p++] == '+';
                u64 w = u64(bits());
                v = i64(add ? u64(v) + w : u64(v) - w);
            }
            return v;
        }
        i64 relation() {
            i64 v = sum();
            for (skip(); p + 1 < s.size(); skip()) {
                StringView op = s.substr(p, 2);
                bool two = op == "==" || op == "!=" || op == "<>" || op == "<=" || op == ">=";
                if (!two && s[p] != '<' && s[p] != '>') break;
                p += two ? 2 : 1;
                i64 w = sum();
                bool r = op == "==" ? v == w
                    : op == "!=" || op == "<>" ? v != w
                    : op == "<=" ? v <= w
                    : op == ">=" ? v >= w
                    : op[0] == '<' ? v < w : v > w;
                v = r ? -1 : 0;
            }
            return v;
        }
        i64 logic() {
            i64 v = relation();
            for (skip(); p + 1 < s.size() && (s.substr(p, 2) == "&&" || s.substr(p, 2) == "||"); skip()) {
                bool a = s[p] == '&';
                p += 2;
                i64 w = relation();
                v = (a ? v && w : v || w) ? 1 : 0;
            }
            return v;
        }
    };
    bool number(StringView s, i64& v) {
        Expr e{s};
        v = e.logic();
        e.skip();
        return e.ok && e.p == s.size();
    }

    bool symbol(StringView s, Operand& o) {
        o.sym.clear(), o.minus.clear(), o.imm = 0;
        if (s.starts_with('(') && s.ends_with(')')) {
            usize k = 0;
            for (int depth = 0; k < s.size() && (depth += s[k] == '(' ? 1 : s[k] == ')' ? -1 : 0) > 0;) ++k;
            if (k + 1 == s.size()) s = s.substr(1, s.size() - 2);
        }
        for (usize b = 0; b < s.size();) {
            bool neg = s[b] == '-';
            if (s[b] == '+' || s[b] == '-') ++b;
            usize e = b;
            for (int depth = 0; e < s.size() && (depth || e == b || (s[e] != '+' && s[e] != '-')); ++e)
                depth += s[e] == '(' ? 1 : s[e] == ')' ? -1 : 0;
            StringView t = asm_trim(s.substr(b, e - b));
            b = e;
            i64 v = 0;
            if (number(t, v)) {
                o.imm += neg ? -v : v;
                continue;
            }
            if (t.ends_with("@tpoff") || t.ends_with("@TPOFF")) o.tpoff = true, t.remove_suffix(6);
            if (t.ends_with("@PLT") || t.ends_with("@plt")) t.remove_suffix(4);
            if (t.ends_with("@GOTPCREL")) o.got = true, t.remove_suffix(9);
            if (t.empty() || t.find_first_not_of(label_chars) != StringView::npos || !(neg ? o.minus : o.sym).empty())
                return false;
            (neg ? o.minus : o.sym) = String(t);
        }
        return !o.sym.empty() && (o.minus.empty() || !o.tpoff);
    }
    static constexpr StringView label_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.$";
    void sym_fixup(const Operand& o, char kind, int bytes = 4) {
        char diff = char('0' + bytes);
        char k = !o.minus.empty() ? diff : o.tpoff ? 't' : kind;
        if (k == '4' && kind == 'r') return fail("a label difference as a rip-relative address");
        fixups.push_back({out.size(), o.sym, stmt_no, false, k, o.minus, o.label_imm});
    }

    bool reg_operand(StringView s, Operand& o) {
        if (s.empty() || s[0] != '%') return false;
        s.remove_prefix(1);
        String lower(s);
        for (char& c : lower) c = char(std::tolower(u8(c)));
        s = lower;
        o.kind = 'r';
        if (s == "ah" || s == "ch" || s == "dh" || s == "bh") {
            o.cls = 1, o.high = true;
            o.reg = s == "ah" ? 4 : s == "ch" ? 5 : s == "dh" ? 6 : 7;
            return true;
        }
        if (s.starts_with("st")) {
            String t;
            for (char c : s.substr(2))
                if (c != ' ' && c != '\t') t += c;
            o.cls = 10;
            if (t.empty()) return o.reg = 0, true;
            return t.size() == 3 && t[0] == '(' && t[1] >= '0' && t[1] <= '7' && t[2] == ')' && (o.reg = t[1] - '0', true);
        }
        if ((s.starts_with("cr") || s.starts_with("db") || s.starts_with("dr")) && s.size() > 2)
            for (int k = 0; k < 16; ++k)
                if (s.substr(2) == std::to_string(k)) return o.reg = k, o.cls = s[0] == 'c' ? 11 : 12, true;
        return att_register(s, o.reg, o.cls);
    }

    Operand operand(StringView s) {
        Operand o;
        s = asm_trim(s);
        for (usize b; s.ends_with('}') && (b = s.rfind('{')) != StringView::npos; s = asm_trim(s.substr(0, b))) {
            StringView d = asm_trim(s.substr(b + 1, s.size() - b - 2));
            i64 n = 0;
            if (d.size() == 3 && d[0] == '%' && d[1] == 'k' && d[2] >= '1' && d[2] <= '7' && !o.mask)
                o.mask = d[2] - '0';
            else if (d == "z" && !o.zero) o.zero = true;
            else if (d.starts_with("1to") && number(d.substr(3), n) && n >= 2 && n <= 16 && !o.bcst)
                o.bcst = int(n);
            else return fail("the decoration '{" + String(d) + "}' is not supported by FTLC yet"), o;
        }
        if (!s.empty() && s[0] == '*') o.star = true, s = asm_trim(s.substr(1));
        if (s.empty()) return fail("missing operand"), o;
        if (s[0] == '$') {
            o.kind = 'i';
            if (!number(s.substr(1), o.imm) && !symbol(s.substr(1), o))
                fail("the immediate '" + String(s) + "' is not supported by FTLC yet");
            if (!o.sym.empty()) o.label_imm = o.imm, o.imm = 0x10000000;
            return o;
        }
        if (s[0] == '%' && s.find(':') == StringView::npos) {
            if (!reg_operand(s, o)) fail("unknown register '" + String(s) + "'");
            return o;
        }
        if (s.size() > 4 && s[0] == '%' && s[3] == ':') {
            String seg(s.substr(1, 2));
            for (char& c : seg) c = char(std::tolower(u8(c)));
            o.seg = seg == "fs" ? 0x64 : seg == "gs" ? 0x65 : 0;
            if (!o.seg) fail("the segment '" + String(s) + "' is not supported by FTLC yet");
            s = asm_trim(s.substr(4));
        }
        usize open = StringView::npos;
        for (usize k = 0; k < s.size(); ++k)
            if (s[k] == '(') {
                usize n = k + 1;
                while (n < s.size() && s[n] == ' ') ++n;
                if (n < s.size() && (s[n] == '%' || s[n] == ',')) {
                    open = k;
                    break;
                }
            }
        StringView disp = asm_trim(s.substr(0, open == StringView::npos ? s.size() : open));
        if (open != StringView::npos && disp.size() > 1 && disp.back() == '+')
            disp = asm_trim(disp.substr(0, disp.size() - 1));
        o.kind = 'm';
        if (open == StringView::npos && o.seg && !number(disp, o.imm)) {
            if (!symbol(disp, o)) fail("the operand '" + String(s) + "' is not supported by FTLC yet");
            o.label_imm = o.imm;
            return o;
        }
        if (open == StringView::npos) {
            o.label = String(disp);
            if (!number(disp, o.imm)) o.kind = 'l';
            return o;
        }
        if (!disp.empty() && !number(disp, o.imm)) {
            if (!symbol(disp, o)) fail("the operand '" + String(s) + "' is not supported by FTLC yet");
            o.label_imm = o.imm;
        }
        if (s.back() != ')') return fail("malformed operand '" + String(s) + "'"), o;
        StringView in = s.substr(open + 1, s.size() - open - 2);
        int part = 0;
        while (true) {
            usize comma = in.find(',');
            StringView f = asm_trim(in.substr(0, comma));
            if (!f.empty()) {
                if (part == 2) {
                    i64 sc = 0;
                    if (!number(f, sc) || (sc != 1 && sc != 2 && sc != 4 && sc != 8)) fail("bad scale in '" + String(s) + "'");
                    o.scale = int(sc);
                } else {
                    Operand r;
                    if (f == "%rip" && part == 0) {
                        o.rip = true;
                    } else if (part == 1 && reg_operand(f, r) && r.vec()) {
                        o.index = r.reg, o.cls = r.cls;
                    } else if (!reg_operand(f, r) || (r.cls != 8 && r.cls != 4) || (part && r.cls != (o.addr32 ? 4 : 8)
                                                                                    && o.base >= 0)) {
                        fail("the address register in '" + String(s) + "' is not supported by FTLC yet");
                    } else {
                        (part == 0 ? o.base : o.index) = r.reg;
                        o.addr32 = r.cls == 4;
                    }
                }
            }
            if (comma == StringView::npos) break;
            in.remove_prefix(comma + 1);
            ++part;
        }
        if (o.rip && part) fail("a rip-relative address cannot have an index register");
        if (o.index == 4 && !o.cls) fail("rsp cannot be an index register");
        return o;
    }

    bool disp32_only = false;
    bool force_vex = false;
    void modrm(int reg, const Operand& rm) {
        reg &= 7;
        if (rm.kind == 'r') return byte(0xC0 | reg << 3 | (rm.reg & 7));
        bool s = !rm.sym.empty();
        auto disp32 = [&](char kind) {
            if (s) sym_fixup(rm, kind);
            imm(s ? 0 : rm.imm, 4);
        };
        if (rm.rip) {
            byte(reg << 3 | 5);
            return disp32('r');
        }
        if (rm.base < 0) {
            if (!s && rm.imm != i32(rm.imm)) fail("displacement out of range");
            byte(reg << 3 | 4);
            byte(X64::Asm::sc(u8(rm.scale)) << 6 | (rm.index < 0 ? 4 : rm.index & 7) << 3 | 5);
            return disp32('a');
        }
        int mod = s ? 2 : rm.imm == 0 && (rm.base & 7) != 5 ? 0 : fits8(rm.imm) && !disp32_only ? 1 : 2;
        bool sib = rm.index >= 0 || (rm.base & 7) == 4;
        byte(mod << 6 | reg << 3 | (sib ? 4 : rm.base & 7));
        if (sib) byte(X64::Asm::sc(u8(rm.scale)) << 6 | (rm.index < 0 ? 4 : rm.index & 7) << 3 | (rm.base & 7));
        if (mod == 2) disp32('a');
        else if (mod) imm(rm.imm, 1);
    }
    static int rex_bits(const Operand& rm) {
        if (rm.kind == 'r') return rm.reg >= 8 ? 1 : 0;
        return (rm.index >= 8 ? 2 : 0) | (rm.base >= 8 ? 1 : 0);
    }
    static bool low8(const Operand& o) { return o.kind == 'r' && o.cls == 1 && !o.high && o.reg >= 4 && o.reg < 8; }
    void legacy(int size, int prefix, StringView opcode, const Operand* reg, int ext, const Operand& rm) {
        if (rm.kind != 'r' && rm.kind != 'm') return fail("this operand combination is not supported by FTLC yet");
        if (rm.kind == 'm' && rm.seg) byte(rm.seg);
        if (rm.kind == 'm' && rm.addr32) byte(0x67);
        if (size == 2) byte(0x66);
        if (prefix) byte(prefix);
        int rex = (size == 8 ? 8 : 0) | (reg && reg->reg >= 8 ? 4 : 0) | rex_bits(rm);
        bool need = low8(rm) || (reg && low8(*reg));
        if (rex || need) {
            if ((rm.kind == 'r' && rm.high) || (reg && reg->high)) fail("ah/bh/ch/dh cannot be used with a REX prefix");
            byte(0x40 | rex);
        }
        out += opcode;
        modrm(reg ? reg->reg : ext, rm);
    }
    void vex(int pp, int map, bool w, bool l, int vvvv, int opcode, int reg, const Operand& rm) {
        if (rm.kind != 'r' && rm.kind != 'm') return fail("this operand combination is not supported by FTLC yet");
        if (rm.kind == 'm' && rm.seg) byte(rm.seg);
        if (rm.kind == 'm' && rm.addr32) byte(0x67);
        int xb = rex_bits(rm);
        X64::Asm::vex_prefix([&](u8 c) { byte(c); }, map, pp, w, l, reg, vvvv, xb & 2 ? 8 : 0, xb & 1 ? 8 : 0);
        byte(opcode);
        modrm(reg, rm);
    }
    void evex(int pp, int map, bool w, int ll, int vvvv, int opcode, int reg, const Operand& rm, const Operand& last,
              int n) {
        if (rm.kind != 'r' && rm.kind != 'm') return fail("this operand combination is not supported by FTLC yet");
        if (rm.kind == 'm' && rm.seg) byte(rm.seg);
        if (rm.kind == 'm' && rm.addr32) byte(0x67);
        auto hi = [](int r) { return r < 16 ? r : r + 16; };
        bool x = rm.kind == 'r' ? rm.reg > 15 : rm.index >= 8;
        X64::Asm::evex_prefix([&](u8 c) { byte(c); }, map, pp, w, ll, hi(reg), hi(vvvv), x,
                              rm.kind == 'r' ? rm.reg : max(rm.base, 0), last.mask, last.zero, rm.bcst != 0);
        byte(opcode);
        Operand m = rm;
        if (rm.kind == 'm' && rm.base >= 0 && !rm.rip && rm.sym.empty() && rm.imm) {
            disp32_only = rm.imm % n || !fits8(rm.imm / n);
            if (!disp32_only) m.imm = rm.imm / n;
        }
        modrm(reg, m);
        disp32_only = false;
    }

    bool fits32(i64 v, int size) {
        if (v >= INT32_MIN && v <= INT32_MAX) return true;
        return size == 4 && v >= 0 && v <= i64(UINT32_MAX);
    }
    void imm8(i64 v) {
        if (v < -128 || v > 255) fail("immediate out of range");
        imm(v, 1);
    }
    const Operand* imm_op = nullptr;
    void imm_sized(i64 v, int size) {
        if (imm_op && v == imm_op->imm && size >= 4) {
            sym_fixup(*imm_op, 'a'), imm_op = nullptr;
            return imm(0, 4);
        }
        if (size == 8 || size == 4) {
            if (!fits32(v, size)) fail("immediate out of range");
            imm(v, 4);
        } else {
            imm(v, size);
        }
    }

    static bool is_label(const Operand& o) {
        return o.kind == 'l' || (o.kind == 'm' && !o.star && !o.rip && !o.seg && o.base < 0 && o.index < 0 && !o.label.empty());
    }
    void jump(const Operand& o, StringView opcode) {
        out += opcode;
        String l = o.label;
        if (l.ends_with("@PLT") || l.ends_with("@plt")) l.resize(l.size() - 4);
        fixups.push_back({out.size(), l, stmt_no});
        imm(0, 4);
    }

    void gather(StringView name, const Vec<Operand>& ops) {
        static constexpr StringView names[] = {"vpgatherdd", "vpgatherqd", "vgatherdps", "vgatherqps",
                                               "vpgatherdq", "vpgatherqq", "vgatherdpd", "vgatherqpd"};
        for (int k = 0; k < 8; ++k)
            if (name == names[k]) {
                bool qi = k & 1, wd = k >= 4;
                int d = ops.size() == 3 ? ops[2].cls : 0, ix = ops.size() == 3 ? ops[1].cls : 0;
                if (ops.size() != 3 || !ops[0].vec() || ops[1].kind != 'm' || !ops[2].vec() || ops[0].cls != d
                    || max(d, ix) > 32 || (qi == wd ? ix != d : qi ? d != 16 : ix != 16)
                    || ops[0].reg == ops[2].reg || ops[1].index == ops[0].reg || ops[1].index == ops[2].reg
                    || max({ops[0].reg, ops[1].index, ops[2].reg}) > 15)
                    return bad_operands(name);
                bool l = (qi && !wd ? ix : d) == 32;
                return vex(1, 2, k >= 4, l, ops[0].reg, 0x90 + (k & 3), ops[2].reg, ops[1]);
            }
        fail("a vector index register outside a gather ('" + String(name) + "')");
    }
    static constexpr int pp_prefix[] = {0, 0x66, 0xF3, 0xF2};
    bool evex_part(StringView name, const Vec<Operand>& ops, bool ev) {
        auto e = find(evex_parts, name, &EvexPart::name);
        if (e == std::end(evex_parts) || (e->vex && !ev)) return false;
        auto bad = [&] { return bad_operands(name), true; };
        bool has_imm = e->form != 'B';
        if (ops.size() != (e->form == 'B' ? 2 : e->form == 'X' ? 3 : 4)) return bad();
        const Operand& dst = ops.back();
        const Operand& part = e->form == 'X' ? dst : ops[has_imm];
        const Operand& whole = e->form == 'X' ? ops[1] : dst;
        int low = e->n <= 8 && e->opcode != 0x19 ? 16 : e->n == 32 ? 64 : 32;
        if (!whole.vec() || whole.cls < low) return bad();
        if (part.kind == 'r' ? !part.vec() || part.cls != max<int>(e->n, 16) || (e->form == 'B' && e->n > 8)
                             : part.kind != 'm')
            return bad();
        if (e->form == 'N' && (!ops[2].vec() || ops[2].cls != whole.cls)) return bad();
        for (const Operand& o : ops)
            if (o.bcst || (&o != &dst && (o.mask || o.zero))) return bad();
        if (dst.zero && (!dst.mask || dst.kind != 'r')) return bad();
        if (has_imm && (ops[0].kind != 'i' || !ops[0].sym.empty() || ops[0].imm < 0 || ops[0].imm > 255)) return bad();
        evex(1, e->map, e->w, whole.cls >> 5, e->form == 'N' ? ops[2].reg : 0, e->opcode, whole.reg, part, dst, e->n);
        if (has_imm) imm8(ops[0].imm);
        return true;
    }
    bool evex_mov(StringView name, const Vec<Operand>& ops, bool ev) {
        bool q = name == "vmovq";
        if (!ev || (!q && name != "vmovd")) return false;
        const Operand none;
        auto xmm = [](const Operand& o) { return o.vec() && o.cls == 16; };
        auto rm = [&](const Operand& o) { return o.kind == 'm' || (o.gpr() && o.cls == (q ? 8 : 4)); };
        for (const Operand& o : ops)
            if (o.mask || o.zero || o.bcst) return bad_operands(name), true;
        if (ops.size() != 2) return bad_operands(name), true;
        const Operand &src = ops[0], &dst = ops[1];
        int n = q ? 8 : 4;
        if (q && xmm(dst) && xmm(src)) evex(2, 1, true, 0, 0, 0x7E, dst.reg, src, none, n);
        else if (xmm(dst) && rm(src)) evex(1, 1, q, 0, 0, 0x6E, dst.reg, src, none, n);
        else if (xmm(src) && rm(dst)) evex(1, 1, q, 0, 0, 0x7E, src.reg, dst, none, n);
        else bad_operands(name);
        return true;
    }
    bool evex_insn(StringView name, const Vec<Operand>& ops, bool ev) {
        const Operand* dm = !ops.empty() ? &ops.back() : nullptr;
        bool has_imm = !ops.empty() && ops[0].kind == 'i';
        const EvexOp* e = nullptr;
        auto same = std::ranges::equal_range(evex_table, name, {}, &EvexOp::name);
        for (const EvexOp& t : same) {
            if ((t.form == 'I' || t.form == 'H' || t.form == 'J') != has_imm) continue;
            bool store = dm && dm->kind == 'm';
            if (!e || (t.form == 'S' && store) || (e->form == 'S' && t.form == '2' && !store)) e = &t;
        }
        if (same.empty()) return false;
        auto bad = [&] { return bad_operands(name), true; };
        if (!e) return bad();
        bool vx = !ev && (e->vex || force_vex) && !(e->form == 'H' && ops.size() == 3 && ops[1].kind == 'm');
        if (force_vex && !e->vex && !name.starts_with("vpmadd52") && !name.starts_with("vpdp"))
            return fail("'" + String(name) + "' has no VEX form"), true;
        bool kd = e->k && !vx;
        usize want = e->form == 'I' ? 4 : e->form == 'R' || e->form == 'H' || e->form == 'J' ? 3 : 2;
        if (ops.size() != want) return bad();
        usize f = has_imm ? 1 : 0;
        const Operand& dst = ops.back();
        const Operand& rm = e->form == 'S' ? dst : ops[f];
        const Operand* src = e->form == 'S' ? &ops[0] : nullptr;
        const Operand* vv = e->form == 'R' || e->form == 'I' ? &ops[f + 1] : nullptr;
        int cls = dst.vec() ? dst.cls : src ? src->cls : vv ? vv->cls : rm.cls;
        if (cls != 16 && cls != 32 && cls != 64) return bad();
        bool lanes = name.starts_with("vshuf") && name[6] != 's' && name[6] != 'd';
        if (cls == 16 && (lanes || name == "vpermd" || name == "vpermps" || name == "vpermq" || name == "vpermpd")) return bad();
        auto vreg = [&](const Operand& o) { return o.vec() && o.cls == cls; };
        for (usize i = 0; i < ops.size(); ++i) {
            const Operand& o = ops[i];
            if ((o.mask || o.zero) && &o != &dst) return bad();
            if (o.bcst && &o != &rm) return bad();
            if (o.kind == 'i' && i != 0) return bad();
        }
        if (has_imm
            && (ops[0].mask || ops[0].zero || ops[0].bcst || !ops[0].sym.empty() || ops[0].imm < 0 || ops[0].imm > 255))
            return bad();
        if (kd ? !(dst.kind == 'r' && dst.cls == 9) : !(vreg(dst) || (e->form == 'S' && dst.kind == 'm'))) return bad();
        if (src && !vreg(*src)) return bad();
        if (vv && !vreg(*vv)) return bad();
        if (rm.kind == 'm') {
            if (rm.bcst && (!e->bc || rm.bcst * e->bc != cls)) return bad();
        } else if (e->tuple == 16 ? !(rm.vec() && rm.cls == 16) : !vreg(rm)) {
            return bad();
        } else if (rm.bcst) {
            return bad();
        }
        if (dst.zero && (!dst.mask || dst.kind != 'r' || kd)) return bad();
        if (dst.mask && (name == "vpslldq" || name == "vpsrldq")) return bad();
        int ll = cls == 64 ? 2 : cls == 32 ? 1 : 0;
        int n = rm.bcst ? e->bc : e->tuple ? e->tuple : cls;
        int reg = e->form == 'H' ? e->ext : src ? src->reg : dst.reg;
        int vvvv = e->form == 'H' ? dst.reg : vv ? vv->reg : 0;
        const EvexOp* st = e->form == '2' && e + 1 < std::end(evex_table) && e[1].name == e->name ? e + 1 : nullptr;
        if (vx && st && rm.kind == 'r' && rm.reg >= 8 && dst.reg < 8)
            vex(e->pp, e->map, false, ll == 1, 0, st->opcode, rm.reg, dst);
        else if (vx) vex(e->pp, e->map, e->vex == 2 || (!e->vex && e->w), ll == 1, vvvv, e->opcode, reg, rm);
        else evex(e->pp, e->map, e->w, ll, vvvv, e->opcode, reg, rm, dst, n);
        if (has_imm) imm8(ops[0].imm);
        return true;
    }
    bool kmask(StringView name, const Vec<Operand>& ops) {
        usize s = name.size() > 3 && name[0] == 'k' ? StringView("bwdq").find(name.back()) : StringView::npos;
        if (s == StringView::npos) return false;
        struct KOp { StringView name; u8 opcode; };
        static constexpr KOp kops[] = {{"and", 0x41}, {"andn", 0x42}, {"or", 0x45}, {"xnor", 0x46}, {"xor", 0x47},
                                       {"add", 0x4A}, {"not", 0x44}, {"ortest", 0x98}, {"test", 0x99}, {"mov", 0x90}};
        StringView stem = name.substr(1, name.size() - 2);
        for (const Operand& o : ops)
            if (o.mask || o.zero || o.bcst) return bad_operands(name), true;
        int pp = s & 1 ? 0 : 1, n = int(ops.size());
        bool w = s >= 2;
        auto k = [&](int i) { return ops[i].kind == 'r' && ops[i].cls == 9; };
        for (const KOp& t : kops) {
            if (stem != t.name) continue;
            if (t.opcode == 0x90 && n != 2) break;
            if (t.opcode == 0x90 && n == 2) {
                bool gpr = ops[0].gpr() || ops[1].gpr();
                int op = (gpr ? 0x92 : 0x90) + (k(0) && !k(1) ? 1 : 0);
                auto other = [&](const Operand& o) {
                    return gpr ? o.gpr() && o.cls == (s == 3 ? 8 : 4) : o.kind == 'm';
                };
                if (!(k(0) && k(1)) && !(k(0) ? other(ops[1]) : k(1) && other(ops[0]))) break;
                if (gpr) pp = s >= 2 ? 3 : pp, w = s == 3;
                const Operand &reg = op & 1 ? ops[0] : ops[1], &rm = op & 1 ? ops[1] : ops[0];
                if (op == 0x93) return vex(pp, 1, w, false, 0, op, rm.reg, reg), true;
                return vex(pp, 1, w, false, 0, op, reg.reg, rm), true;
            }
            if (t.opcode < 0x44 || (t.opcode > 0x44 && t.opcode < 0x98)) {
                if (n != 3 || !k(0) || !k(1) || !k(2)) break;
                return vex(pp, 1, w, true, ops[1].reg, t.opcode, ops[2].reg, ops[0]), true;
            }
            if (n != 2 || !k(0) || !k(1)) break;
            return vex(pp, 1, w, false, 0, t.opcode, ops[1].reg, ops[0]), true;
        }
        return bad_operands(name), true;
    }
    bool vector(const String& name, Vec<Operand>& ops, int size = 0) {
        bool any_vec = false, ymm = false;
        for (const Operand& o : ops) any_vec |= o.vec(), ymm |= o.kind == 'r' && o.cls == 32;
        bool v = name.size() > 1 && name[0] == 'v', ev = false;
        for (const Operand& o : ops)
            ev |= o.cls == 64 || (o.vec() && o.reg > 15)
                  || o.mask || o.zero || o.bcst || (o.kind == 'r' && o.cls == 9);
        if (name.starts_with("vpcmp") && name.size() > 7 && StringView("bwdq").find(name.back()) != StringView::npos) {
            StringView p = StringView(name).substr(5, name.size() - 6);
            bool u = p.ends_with('u');
            if (u) p.remove_suffix(1);
            static constexpr StringView preds[] = {"eq", "lt", "le", "-", "neq", "nlt", "nle"};
            for (int i = u ? 0 : 1; i < 7; ++i)
                if (p == preds[i]) {
                    Operand o;
                    o.kind = 'i', o.imm = i;
                    ops.insert(ops.begin(), o);
                    return evex_insn(String(u ? "vpcmpu" : "vpcmp") + name.back(), ops, true);
                }
        }
        if (name.starts_with("vpbroadcast") && ops.size() == 2 && ops[0].gpr() && ops[1].vec()) {
            usize t = StringView("bwdq").find(name.back());
            if (name.size() != 12 || t == StringView::npos || ops[0].cls != (t == 3 ? 8 : 4))
                return bad_operands(name), true;
            evex(1, 2, t == 3, ops[1].cls >> 5, 0, 0x7A + int(min<usize>(t, 2)), ops[1].reg, ops[0], ops[1], 0);
            return true;
        }
        if (v && (evex_insn(name, ops, ev) || evex_part(name, ops, ev) || evex_mov(name, ops, ev))) return true;
        if (ev) return fail("'" + name + "' in its EVEX form is not supported by FTLC yet"), true;
        StringView base = v ? StringView(name).substr(1) : StringView(name);
        usize n = ops.size();
        if ((base == "movd" || base == "movq") && any_vec && n == 2) {
            const Operand &src = ops[0], &dst = ops[1];
            bool q = base == "movq" || (src.gpr() && src.cls == 8) || (dst.gpr() && dst.cls == 8);
            auto enc = [&](int pp, int opcode, bool w, const Operand& reg, const Operand& rm) {
                if (v) vex(pp, 1, w, false, 0, opcode, reg.reg, rm);
                else legacy(w ? 8 : 0, pp_prefix[pp], "\x0F" + String(1, char(opcode)), &reg, 0, rm);
            };
            if (dst.vec() && (src.gpr() || (src.kind == 'm' && !q))) enc(1, 0x6E, q, dst, src);
            else if (src.vec() && (dst.gpr() || (dst.kind == 'm' && !q))) enc(1, 0x7E, q, src, dst);
            else if (dst.vec()) enc(2, 0x7E, false, dst, src);
            else enc(1, 0xD6, false, src, dst);
            return true;
        }
        if (v && n == 4 && (base == "blendvps" || base == "blendvpd" || base == "pblendvb") && ops[0].vec()
            && ops[2].vec() && ops[3].vec()) {
            int opcode = base == "blendvps" ? 0x4A : base == "blendvpd" ? 0x4B : 0x4C;
            if (ops[0].cls != ops[3].cls || ops[2].cls != ops[3].cls || (ops[1].kind == 'r' && ops[1].cls != ops[3].cls))
                return bad_operands(name), true;
            vex(1, 3, false, ymm, ops[2].reg, opcode, ops[3].reg, ops[1]);
            imm8(ops[0].reg << 4);
            return true;
        }
        if (v && (base == "maskmovps" || base == "maskmovpd" || base == "pmaskmovd" || base == "pmaskmovq")
            && (n != 3 || (ops[0].kind == 'm') == (ops[2].kind == 'm') || ops[1].kind != 'r'
                || ops[1].cls != (ops[0].kind == 'm' ? ops[2] : ops[0]).cls))
            return bad_operands(name), true;
        bool gpr_only = !any_vec && n == 2 && ops[0].kind == 'm' && ops[1].gpr();
        if (!any_vec && !gpr_only) return false;
        bool has_imm = n > 0 && ops[0].kind == 'i';
        if (has_imm)
            for (const VecShift& t : vec_shifts)
                if (base == t.name) {
                    if (n < 2 || ops[1].kind != 'r')
                        return bad_operands(name), true;
                    if (v && n == 3)
                        vex(1, 1, false, ymm, ops[2].reg, t.opcode, t.ext, ops[1]);
                    else if (!v && n == 2)
                        legacy(0, 0x66, "\x0F" + String(1, char(t.opcode)), nullptr, t.ext, ops[1]);
                    else
                        return false;
                    imm8(ops[0].imm);
                    return true;
                }
        VecOp op{};
        bool found = false;
        for (const VecOp& t : vec_ops)
            if (base == t.name) op = t, found = true;
        for (const VecOp& t : vex_ops)
            if (v && base == t.name) op = t, found = true;
        if (!found && base.size() > 2) {
            StringView kind = base.substr(base.size() - 2), stem = base.substr(0, base.size() - 2);
            int pp = kind == "ps" ? 0 : kind == "pd" ? 1 : kind == "ss" ? 2 : kind == "sd" ? 3 : -1;
            if (pp >= 0) {
                for (const VecArith& t : vec_arith)
                    if (stem == t.name && !(t.packed_only && pp >= 2)) op = {"", u8(pp), 1, t.opcode, 0, 0}, found = true;
                static constexpr const char* const fma[] = {"fmadd", "fmsub", "fnmadd", "fnmsub"};
                static constexpr const char* const order[] = {"132", "213", "231"};
                for (int f = 0; f < 4 && v && !found; ++f)
                    for (int k = 0; k < 3; ++k)
                        if (stem == String(fma[f]) + order[k]) {
                            int opcode = 0x98 + k * 0x10 + f * 2 + (pp >= 2 ? 1 : 0);
                            op = {"", 1, 2, u8(opcode), 0, u8(pp & 1 ? VW : 0)};
                            found = true;
                        }
            }
        }
        if (base == "pextrw" && n && ops[n - 1].kind == 'm') op = {"", 1, 3, 0x15, 0, VImm | VStore};
        if (!found || (gpr_only && !(op.flags & VGpr && base.ends_with("2si")))) return false;
        usize first = has_imm ? 1 : 0;
        if ((op.flags & VImm) && !has_imm) return fail("'" + name + "' needs an immediate"), true;
        usize regs = n - first;
        if (regs != 2 && !(v && regs == 3)) return bad_operands(name), true;
        const Operand &src = ops[first], &dst = ops[n - 1];
        if (v && dst.kind == 'r' && dst.cls == 32 && (base == "cvtpd2ps" || base == "cvtpd2dq" || base == "cvttpd2dq"))
            return bad_operands(name), true;
        bool w = (op.flags & VW) != 0;
        if (op.flags & VGpr) {
            w |= size == 8;
            for (const Operand& o : ops)
                if (o.gpr() && (o.cls < 4 || (size && o.cls != size)))
                    return bad_operands(name), true;
            for (const Operand& o : ops) w |= o.gpr() && o.cls == 8;
        }
        bool store = (op.flags & VStore) || (dst.kind == 'm' && op.store);
        if (dst.kind == 'm' && !store) return bad_operands(name), true;
        int opcode = store && op.store ? op.store : op.opcode;
        const Operand& reg = store ? src : dst;
        const Operand& rm = store ? dst : src;
        if (reg.kind != 'r') return bad_operands(name), true;
        bool gpr_rm = (op.flags & VGpr) || base.starts_with("pinsr")
                      || (store && (base.starts_with("pextr") || base == "extractps"));
        bool gpr_reg = (op.flags & VGpr) || (base == "pextrw" && !store) || base == "movmskps" || base == "movmskpd"
                       || base == "pmovmskb";
        if ((rm.gpr() && !gpr_rm) || (reg.gpr() && !gpr_reg)) return bad_operands(name), true;
        if (regs == 3 && !ops[first + 1].vec()) return bad_operands(name), true;
        int vvvv = regs == 3 ? ops[first + 1].reg : 0;
        if (v) {
            vex(op.pp, op.map, w || (op.flags & VVexW), ymm, vvvv, opcode, reg.reg, rm);
        } else {
            String bytes = op.map == 1 ? "\x0F" : op.map == 2 ? "\x0F\x38" : "\x0F\x3A";
            bytes += char(opcode);
            legacy(w ? 8 : 0, pp_prefix[op.pp], bytes, &reg, 0, rm);
        }
        if (has_imm) imm8(ops[0].imm);
        return true;
    }

    void check_sizes(StringView name, int size, const Vec<Operand>& ops) {
        if (is_shift(name) || name == "crc32") return;
        int want = size;
        for (const Operand& o : ops) {
            if (!o.gpr()) continue;
            if (!want) want = o.cls;
            if (o.cls != want) return fail("invalid: operand type mismatch for '" + String(name) + "'");
        }
    }

    bool general(StringView name, int size, Vec<Operand>& ops) {
        usize n = ops.size();
        if (!size) {
            if (n && ops[n - 1].gpr())
                size = ops[n - 1].cls;
            else {
                bool cl_count = n > 1 && ops[0].kind == 'r' && ops[0].cls == 1 && ops[0].reg == 1 && is_shift(name);
                for (usize k = cl_count; k < n; ++k)
                    if (ops[k].gpr() && !size) size = ops[k].cls;
            }
        }
        auto sized = [&] {
            if (!size) fail("operand size of '" + String(name) + "' is not known (add a b/w/l/q suffix)");
            return size != 0;
        };
        auto op1 = [&](int opcode) { return String(1, char(size == 1 ? opcode - 1 : opcode)); };
        auto op0f = [&](int opcode) { return "\x0F" + op1(opcode); };
        static constexpr const char* const alu[] = {"add", "or", "adc", "sbb", "and", "sub", "xor", "cmp"};
        for (int k = 0; k < 8; ++k)
            if (name == alu[k] && n == 2) {
                if (!sized()) return true;
                const Operand &src = ops[0], &dst = ops[1];
                if (src.kind == 'i') {
                    bool b8 = size != 1 && fits8(src.imm);
                    legacy(size, 0, String(1, char(size == 1 ? 0x80 : b8 ? 0x83 : 0x81)), nullptr, k, dst);
                    b8 ? imm(src.imm, 1) : imm_sized(src.imm, size);
                } else if (src.kind == 'r') {
                    legacy(size, 0, op1(k * 8 + 1), &src, 0, dst);
                } else {
                    legacy(size, 0, op1(k * 8 + 3), &dst, 0, src);
                }
                return true;
            }
        if ((name == "mov" || name == "movabs") && n == 2) {
            if (!sized()) return true;
            const Operand &src = ops[0], &dst = ops[1];
            auto moffs = [&](const Operand& m, const Operand& r) {
                return m.kind == 'm' && m.base < 0 && m.index < 0 && m.sym.empty() && !m.rip && r.kind == 'r' &&
                       r.reg == 0 && r.cls <= 8 && (name == "movabs" || m.imm != i32(m.imm));
            };
            if (bool store = moffs(dst, src); store || moffs(src, dst)) {
                const Operand& m = store ? dst : src;
                if (m.seg) byte(m.seg);
                if (size == 2) byte(0x66);
                if (size == 8) byte(0x48);
                byte((store ? 0xA2 : 0xA0) | (size != 1));
                imm(m.imm, 8);
            } else if (src.kind == 'i' && dst.kind == 'r' && (name == "movabs" || (size == 8 && !fits32(src.imm, 8)))) {
                byte(0x48 | (dst.reg >= 8 ? 1 : 0));
                byte(0xB8 | (dst.reg & 7));
                if (imm_op) sym_fixup(*imm_op, 'q', 8), imm_op = nullptr;
                imm(src.sym.empty() ? src.imm : 0, 8);
            } else if (src.kind == 'i' && dst.kind == 'r' && size == 4) {
                if (dst.reg >= 8) byte(0x41);
                byte(0xB8 | (dst.reg & 7));
                imm_sized(src.imm, size);
            } else if (src.kind == 'i') {
                legacy(size, 0, op1(0xC7), nullptr, 0, dst);
                imm_sized(src.imm, size);
            } else if (src.kind == 'r') {
                legacy(size, 0, op1(0x89), &src, 0, dst);
            } else {
                legacy(size, 0, op1(0x8B), &dst, 0, src);
            }
            return true;
        }
        if (name == "test" && n == 2) {
            if (!sized()) return true;
            if (ops[0].kind == 'i') {
                legacy(size, 0, op1(0xF7), nullptr, 0, ops[1]);
                imm_sized(ops[0].imm, size);
            } else if (ops[0].kind == 'r') {
                legacy(size, 0, op1(0x85), ops.data(), 0, ops[1]);
            } else {
                legacy(size, 0, op1(0x85), &ops[1], 0, ops[0]);
            }
            return true;
        }
        static constexpr const char* const unary[] = {"", "", "not", "neg", "mul", "imul", "div", "idiv"};
        for (int k = 2; k < 8; ++k)
            if (name == unary[k] && n == 1) return sized() && (legacy(size, 0, op1(0xF7), nullptr, k, ops[0]), true), true;
        if ((name == "inc" || name == "dec") && n == 1)
            return sized() && (legacy(size, 0, op1(0xFF), nullptr, name == "dec", ops[0]), true), true;
        for (int k = 0; k < 8; ++k)
            if (name == shifts[k] && (n == 1 || n == 2)) {
                if (!sized()) return true;
                int ext = k == 6 ? 4 : k;
                if (n == 1 || (ops[0].kind == 'i' && ops[0].imm == 1)) {
                    legacy(size, 0, op1(0xD1), nullptr, ext, ops[n - 1]);
                } else if (ops[0].kind == 'i') {
                    legacy(size, 0, op1(0xC1), nullptr, ext, ops[1]);
                    imm8(ops[0].imm);
                } else if (ops[0].kind == 'r' && ops[0].cls == 1 && ops[0].reg == 1) {
                    legacy(size, 0, op1(0xD3), nullptr, ext, ops[1]);
                } else {
                    fail("this shift count is not supported by FTLC yet");
                }
                return true;
            }
        if ((name == "shld" || name == "shrd") && n == 3) {
            if (!sized()) return true;
            int opcode = name == "shld" ? 0xA4 : 0xAC;
            bool cl = ops[0].kind == 'r';
            legacy(size, 0, "\x0F" + String(1, char(cl ? opcode + 1 : opcode)), &ops[1], 0, ops[2]);
            if (!cl) imm8(ops[0].imm);
            return true;
        }
        if (name == "imul" && (n == 2 || n == 3)) {
            if (!sized()) return true;
            if (ops[0].kind == 'i') {
                bool b8 = fits8(ops[0].imm);
                legacy(size, 0, b8 ? "\x6B" : "\x69", &ops[n - 1], 0, ops[1]);
                b8 ? imm(ops[0].imm, 1) : imm_sized(ops[0].imm, size);
            } else {
                legacy(size, 0, "\x0F\xAF", &ops[1], 0, ops[0]);
            }
            return true;
        }
        if (name == "lea" && n == 2 && ops[0].kind == 'm' && ops[1].kind == 'r') return legacy(ops[1].cls, 0, "\x8D", &ops[1], 0, ops[0]), true;
        if (name == "int" && n == 1 && ops[0].kind == 'i') {
            if (ops[0].imm == 3) byte(0xCC);
            else byte(0xCD), imm8(ops[0].imm);
            return true;
        }
        if ((name == "push" || name == "pop") && n == 1) {
            const Operand& o = ops[0];
            bool push = name == "push";
            if (size == 1 || size == 4) return fail("invalid: operand type mismatch for '" + String(name) + "'"), true;
            if (o.kind == 'r') {
                if (size == 2) byte(0x66);
                if (o.reg >= 8) byte(0x41);
                byte((push ? 0x50 : 0x58) | (o.reg & 7));
            } else if (o.kind == 'i' && push) {
                if (size == 2) byte(0x66);
                if (fits8(o.imm)) byte(0x6A), imm(o.imm, 1);
                else byte(0x68), imm_sized(o.imm, size == 2 ? 2 : 8);
            } else {
                legacy(size == 2 ? 2 : 0, 0, push ? "\xFF" : "\x8F", nullptr, push ? 6 : 0, o);
            }
            return true;
        }
        if (name == "xchg" && n == 2) {
            if (!sized()) return true;
            bool first = ops[0].kind == 'r';
            return legacy(size, 0, op1(0x87), &ops[first ? 0 : 1], 0, ops[first ? 1 : 0]), true;
        }
        if ((name == "xadd" || name == "cmpxchg") && n == 2 && ops[0].kind == 'r')
            return sized() && (legacy(size, 0, op0f(name == "xadd" ? 0xC1 : 0xB1), ops.data(), 0, ops[1]), true), true;
        static constexpr const char* const bit_tests[] = {"bt", "bts", "btr", "btc"};
        for (int k = 0; k < 4; ++k)
            if (name == bit_tests[k] && n == 2) {
                if (!sized()) return true;
                if (ops[0].kind == 'i') {
                    legacy(size, 0, "\x0F\xBA", nullptr, 4 + k, ops[1]);
                    imm8(ops[0].imm);
                } else {
                    legacy(size, 0, "\x0F" + String(1, char(0xA3 + k * 8)), ops.data(), 0, ops[1]);
                }
                return true;
            }
        for (const RegOp& t : reg_ops)
            if (name == t.name && n == 2 && ops[1].kind == 'r') return sized() && (legacy(size, t.prefix, t.opcode, &ops[1], 0, ops[0]), true), true;
        struct BmiOp { StringView name; u8 pp, map, opcode, form; };
        static constexpr BmiOp bmi_ops[] = {{"shlx", 1, 2, 0xF7, 0}, {"sarx", 2, 2, 0xF7, 0}, {"shrx", 3, 2, 0xF7, 0},
            {"bzhi", 0, 2, 0xF5, 0}, {"bextr", 0, 2, 0xF7, 0}, {"pdep", 3, 2, 0xF5, 1}, {"pext", 2, 2, 0xF5, 1},
            {"andn", 0, 2, 0xF2, 1}, {"mulx", 3, 2, 0xF6, 1}, {"rorx", 3, 3, 0xF0, 2}, {"blsr", 0, 2, 0xF3, 3},
            {"blsmsk", 0, 2, 0xF3, 4}, {"blsi", 0, 2, 0xF3, 5}};
        for (const BmiOp& t : bmi_ops)
            if (name == t.name && n == (t.form >= 3 ? 2u : 3u) && ops[n - 1].kind == 'r') {
                const Operand& dst = ops[n - 1];
                bool w = dst.cls == 8;
                if (dst.cls != 8 && dst.cls != 4) return fail("'" + String(name) + "' needs a 32- or 64-bit register"), true;
                if (t.form == 0 && ops[0].kind == 'r')
                    return vex(t.pp, t.map, w, false, ops[0].reg, t.opcode, dst.reg, ops[1]), true;
                if (t.form == 1 && ops[1].kind == 'r')
                    return vex(t.pp, t.map, w, false, ops[1].reg, t.opcode, dst.reg, ops[0]), true;
                if (t.form == 2 && ops[0].kind == 'i') {
                    vex(t.pp, t.map, w, false, 0, t.opcode, dst.reg, ops[1]);
                    return imm8(ops[0].imm), true;
                }
                if (t.form >= 3)
                    return vex(t.pp, t.map, w, false, dst.reg, t.opcode, t.form - 2, ops[0]), true;
                return fail("this operand combination is not supported by FTLC yet"), true;
            }
        if (name == "crc32" && n == 2 && ops[1].kind == 'r') {
            int src = ops[0].kind == 'r' ? ops[0].cls : size;
            if (!src) return fail("operand size of 'crc32' is not known (add a b/w/l/q suffix)"), true;
            int w = ops[1].cls == 8 ? 8 : src == 2 ? 2 : 0;
            return legacy(w, 0xF2, "\x0F\x38" + String(1, char(src == 1 ? 0xF0 : 0xF1)), &ops[1], 0, ops[0]), true;
        }
        struct MemOp { StringView name; u8 prefix, opcode; };
        static constexpr MemOp mem_ops[] = {{"movdiri", 0, 0xF9}, {"aadd", 0, 0xFC}, {"aand", 0x66, 0xFC},
            {"aor", 0xF2, 0xFC}, {"axor", 0xF3, 0xFC}, {"wrssd", 0, 0xF6}, {"wrssq", 0, 0xF6}, {"wrussd", 0x66, 0xF5},
            {"wrussq", 0x66, 0xF5}};
        for (const MemOp& t : mem_ops)
            if (name == t.name && n == 2 && ops[0].kind == 'r' && ops[1].kind == 'm')
                return legacy(ops[0].cls == 8 || size == 8 ? 8 : 0, t.prefix, "\x0F\x38" + String(1, char(t.opcode)), ops.data(), 0, ops[1]), true;
        if (name == "movnti" && n == 2 && ops[0].gpr() && ops[0].cls >= 4 && ops[1].kind == 'm')
            return legacy(ops[0].cls == 8 ? 8 : 0, 0, "\x0F\xC3", ops.data(), 0, ops[1]), true;
        static constexpr MemOp load_ops[] = {{"movdir64b", 0x66, 0xF8}, {"enqcmd", 0xF2, 0xF8}, {"enqcmds", 0xF3, 0xF8},
            {"invpcid", 0x66, 0x82}};
        for (const MemOp& t : load_ops)
            if (name == t.name && n == 2 && ops[0].kind == 'm' && ops[1].kind == 'r' && (t.opcode != 0x82 || ops[1].cls == 8))
                return legacy(0, t.prefix, "\x0F\x38" + String(1, char(t.opcode)), &ops[1], 0, ops[0]), true;
        if (name == "movbe" && n == 2) {
            if (!sized()) return true;
            bool load = ops[1].kind == 'r';
            return legacy(size, 0, load ? "\x0F\x38\xF0" : "\x0F\x38\xF1", &ops[load ? 1 : 0], 0, ops[load ? 0 : 1]), true;
        }
        if (name == "bswap" && n == 1 && ops[0].kind == 'r') {
            int s = size ? size : ops[0].cls;
            if (s == 8 || ops[0].reg >= 8) byte(0x40 | (s == 8 ? 8 : 0) | (ops[0].reg >= 8 ? 1 : 0));
            byte(0x0F);
            byte(0xC8 | (ops[0].reg & 7));
            return true;
        }
        if (name.starts_with("set") && n == 1 && cond_code(name.substr(3)) >= 0) {
            return legacy(0, 0, "\x0F" + String(1, char(0x90 + cond_code(name.substr(3)))), nullptr, 0, ops[0]), true;
        }
        if (name.starts_with("cmov") && n == 2 && cond_code(name.substr(4)) >= 0 && ops[1].kind == 'r')
            return sized() && (legacy(size, 0, "\x0F" + String(1, char(0x40 + cond_code(name.substr(4)))), &ops[1], 0, ops[0]), true), true;
        if (n == 1 && (name == "jmp" || name == "call")) {
            const Operand& o = ops[0];
            if (o.star) return legacy(0, 0, "\xFF", nullptr, name == "jmp" ? 4 : 2, o), true;
            if (!is_label(o)) return fail("this jump target is not supported by FTLC yet"), true;
            return jump(o, name == "jmp" ? "\xE9" : "\xE8"), true;
        }
        if (n == 1 && name.size() > 1 && name[0] == 'j' && cond_code(name.substr(1)) >= 0 && is_label(ops[0]))
            return jump(ops[0], "\x0F" + String(1, char(0x80 + cond_code(name.substr(1))))), true;
        static constexpr Fixed short_jumps[] = {{"loopne", "\xE0"}, {"loopnz", "\xE0"}, {"loope", "\xE1"},
            {"loopz", "\xE1"}, {"loop", "\xE2"}, {"jrcxz", "\xE3"}, {"jecxz", "\x67\xE3"}};
        for (const Fixed& j : short_jumps)
            if (n == 1 && name == j.name && is_label(ops[0])) {
                out += j.bytes;
                fixups.push_back({out.size(), ops[0].label, stmt_no, true});
                return byte(0), true;
            }
        if (name == "ret" && n == 1 && ops[0].kind == 'i') return byte(0xC2), imm(ops[0].imm, 2), true;
        if (name == "fnstsw" && (n == 0 || (n == 1 && ops[0].kind == 'r'))) {
            if (n && (ops[0].cls != 2 || ops[0].reg)) return fail("invalid: operand type mismatch for 'fnstsw'"), true;
            return out += "\xDF\xE0", true;
        }
        for (const ExtOp& t : ext_ops)
            if (name == t.name && n == 1) {
                const Operand& o = ops[0];
                if ((t.flags & 1) && o.kind != 'm') return fail("'" + String(name) + "' needs a memory operand"), true;
                if ((t.flags & 2) && o.kind != 'r') return fail("'" + String(name) + "' needs a register operand"), true;
                int s = t.flags & 4 ? 8 : o.kind == 'm' ? size : !(t.flags & 8) ? o.cls : 0;
                if (s == 2) byte(0x66), s = 0;
                return legacy(s == 8 ? 8 : 0, t.prefix, t.opcode, nullptr, t.ext, o), true;
            }
        return false;
    }

    bool x87(String& name, const Vec<Operand>& ops) {
        auto st = [](const Operand& o) { return o.kind == 'r' && o.cls == 10; };
        auto invalid = [&] { return fail("invalid: operand type mismatch for '" + name + "'"), true; };
        if (name[0] != 'f') return any_of(ops, st) && invalid();
        for (StringView w : {"fstsw", "fstcw", "fstenv", "fsave"})
            if (name == w) {
                byte(0x9B);
                name = "fn" + name.substr(1);
                break;
            }
        usize n = ops.size();
        auto put = [&](u8 opcode, int ext, int i) { return byte(opcode), byte(u8(0xC0 | ext << 3 | i)), true; };
        if (n == 1 && ops[0].kind == 'm' && name.size() > 2 && (name.back() == 's' || name.back() == 'l')) {
            bool integer = name[1] == 'i', s = name.back() == 's';
            StringView base = StringView(name).substr(integer ? 2 : 1, name.size() - (integer ? 3 : 2));
            for (usize k = 0; k < std::size(x87_arith); ++k)
                if (base == x87_arith[k]) {
                    u8 opcode = integer ? (s ? 0xDE : 0xDA) : (s ? 0xD8 : 0xDC);
                    return legacy(0, 0, String(1, char(opcode)), nullptr, int(k), ops[0]), true;
                }
        }
        for (const X87Form& t : x87_ops) {
            if (name != t.name) continue;
            if (t.form == 'm') {
                if (n != 1 || ops[0].kind != 'm') return invalid();
                return legacy(0, 0, String(1, char(t.opcode)), nullptr, t.ext, ops[0]), true;
            }
            if (any_of(ops, [](const Operand& o) { return o.kind == 'm'; }))
                return fail("operand size of '" + name + "' is not known (add a size suffix)"), true;
            if (n > 2 || !std::ranges::all_of(ops, st)) return invalid();
            int a = n ? ops[0].reg : 1;
            bool to_top = n == 2 && ops[1].reg == 0;
            switch (t.form) {
            case '1': if (n == 1) return put(t.opcode, t.ext, a); break;
            case '0': if (n <= 1) return put(t.opcode, t.ext, a); break;
            case 'c': if (n <= 1 || to_top) return put(t.opcode, t.ext, a); break;
            case 'v': if (to_top) return put(t.opcode, t.ext, a); break;
            case 'a':
                if (n == 1 || to_top) return put(t.opcode, t.ext, a);
                if (n == 2 && a == 0) return put(t.opcode | 4, t.ext, ops[1].reg);
                break;
            case 'p':
                if (n <= 1) return put(t.opcode, t.ext, a);
                if (a == 0) return put(t.opcode, t.ext, ops[1].reg);
                break;
            }
            return invalid();
        }
        return any_of(ops, st) && invalid();
    }

    bool extend(StringView name, Vec<Operand>& ops) {
        if (ops.size() != 2 || ops[1].kind != 'r' || !(name.starts_with("movz") || name.starts_with("movs"))) return false;
        bool sign = name[3] == 's';
        StringView rest = name.substr(4);
        auto size_of = [](char c) { return c == 'b' ? 1 : c == 'w' ? 2 : c == 'l' ? 4 : c == 'q' ? 8 : 0; };
        int from = 0, to = ops[1].cls;
        if (rest == "x" || rest == "xd") {
            from = ops[0].kind == 'r' ? ops[0].cls : rest == "xd" ? 4 : 0;
        } else if (rest.size() == 2 && size_of(rest[0]) && size_of(rest[1])) {
            from = size_of(rest[0]), to = size_of(rest[1]);
        } else if (rest.size() == 1 && size_of(rest[0]) && ops[0].kind == 'm') {
            from = size_of(rest[0]);
        } else if (rest.size() == 1 && size_of(rest[0]) && ops[0].kind == 'r' && ops[0].cls < ops[1].cls) {
            from = ops[0].cls, to = size_of(rest[0]);
            if (from >= to) from = size_of(rest[0]), to = ops[1].cls;
        } else {
            return false;
        }
        if (!from || from >= to || (from == 4 && !sign)) return bad_operands(name), true;
        if (from == 4)
            legacy(to, 0, "\x63", &ops[1], 0, ops[0]);
        else
            legacy(to, 0, "\x0F" + String(1, char((sign ? 0xBE : 0xB6) + (from == 2 ? 1 : 0))), &ops[1], 0, ops[0]);
        return true;
    }

    void directive(StringView name, StringView args) {
        if (int width = asm_data_width(name)) {
            while (true) {
                usize comma = args.find(',');
                i64 v = 0;
                StringView a = asm_trim(args.substr(0, comma));
                Operand o;
                if (number(a, v)) imm(v, width);
                else if (symbol(a, o) && (ext || !o.minus.empty()) && (width >= 4 || !o.minus.empty()))
                    o.label_imm = o.imm, sym_fixup(o, width == 8 ? 'q' : 'a', width), imm(0, width);
                else fail("this value in '" + String(name) + "' is not supported by FTLC yet");
                if (comma == StringView::npos) break;
                args.remove_prefix(comma + 1);
            }
            return;
        }
        if (ext && (name == ".p2align" || name == ".align" || name == ".balign")) {
            Vec<StringView> a = asm_split(args, ',');
            i64 n = 0, fill = 0x90, most = 0;
            auto given = [&](usize k, i64& v) { return a.size() <= k || asm_trim(a[k]).empty() || number(asm_trim(a[k]), v); };
            bool p2 = name == ".p2align";
            if (!number(asm_trim(a[0]), n) || n < 0 || n > 4096 || (!p2 && (n & (n - 1))) || a.size() > 3
                || !given(1, fill) || !given(2, most))
                return fail("bad alignment");
            usize to = p2 ? usize{1} << min<i64>(n, 12) : usize(max<i64>(n, 1));
            max_align = max(max_align, to);
            if (most <= 0 || i64(-out.size() & (to - 1)) <= most)
                while (out.size() % to) byte(u8(fill));
            return;
        }
        if (name == ".p2align" || name == ".align" || name == ".balign" || name == ".att_syntax" || name == ".code64") return;
        fail("the directive '" + String(name) + "' is not supported by FTLC yet");
    }

    void statement(StringView s) {
        force_vex = false;
        while (true) {
            s = asm_trim(s);
            if (s.empty()) return;
            usize k = 0;
            while (k < s.size() && (std::isalnum(u8(s[k])) || s[k] == '_' || s[k] == '.' || s[k] == '$')) ++k;
            if (k && k < s.size() && s[k] == ':') {
                labels.push_back({String(s.substr(0, k)), out.size(), stmt_no});
                s.remove_prefix(k + 1);
                continue;
            }
            String lower(s.substr(0, k));
            for (char& c : lower) c = char(std::tolower(u8(c)));
            StringView name = lower;
            StringView rest = asm_trim(s.substr(k));
            String sized;
            for (usize b = 0, e = 0; b < rest.size() && (name == "stos" || name == "lods" || name == "scas"); b = e + 1) {
                e = min(rest.find(',', b), rest.size());
                static constexpr const char* const acc[] = {"%al", "%ax", "%eax", "%rax"};
                for (usize z = 0; z < 4; ++z)
                    if (asm_trim(rest.substr(b, e - b)) == acc[z]) sized = String(name) + "bwlq"[z];
            }
            if (!sized.empty()) name = sized;
            if (rest.empty() && (name == "movsd" || name == "cmpsd")) name = name == "movsd" ? "movsl" : "cmpsl";
            if (s.starts_with("{vex}") || s.starts_with("{vex3}")) {
                force_vex = true, s = asm_trim(s.substr(s.find('}') + 1));
                continue;
            }
            if (name.empty()) return fail("the statement '" + String(s) + "' is not supported by FTLC yet");
            if (name[0] == '.') return directive(name, rest);
            bool prefix = false;
            for (const Fixed& f : fixed_ops)
                if (name == f.name && (rest.empty() || (name != "nop" && !name.starts_with("ret")))) {
                    out += f.bytes;
                    static constexpr const char* const prefixes[] = {"lock", "rep", "repe", "repz", "repne", "repnz", "data16"};
                    for (const char* p : prefixes) prefix |= name == p;
                    static constexpr const char* const strings[] = {"movs", "cmps", "stos", "lods", "scas"};
                    bool str = false;
                    for (const char* p : strings) str |= name.size() == 5 && name.starts_with(p);
                    String plain(rest);
                    for (StringView seg : {StringView("%ds:(%rsi)"), StringView("%es:(%rdi)")})
                        if (usize at = plain.find(seg); str && at != String::npos) plain.erase(at, 4);
                    usize ds = rest.find("%ds:"), es = rest.find("%es:");
                    bool odd = plain.find(':') != String::npos || plain.find("(%e") != String::npos
                        || (ds != StringView::npos && es != StringView::npos && (ds < es) == name.starts_with("cmps"))
                        || (!rest.empty() && rest.find('(') == StringView::npos);
                    for (usize r = 0; str && (r = plain.find('%', r)) != String::npos; ++r) {
                        static constexpr const char* const acc[] = {"al", "ax", "eax", "rax"};
                        usize e = r + 1;
                        while (e < plain.size() && std::isalnum(u8(plain[e]))) ++e;
                        StringView reg = StringView(plain).substr(r + 1, e - r - 1);
                        bool in_mem = r > 0 && plain[r - 1] == '(';
                        odd |= !in_mem && reg != acc[StringView("bwlq").find(name[4])];
                    }
                    if (!prefix && !rest.empty() && (!str || odd))
                        fail("unexpected operands for '" + String(name) + "'");
                    if (!prefix) return;
                    break;
                }
            if (prefix) {
                s = rest;
                continue;
            }
            Vec<Operand> ops;
            int depth = 0;
            usize start = 0;
            for (usize p = 0; p <= rest.size() && !rest.empty(); ++p) {
                if (p + 2 < rest.size() && rest[p] == '\'' && rest[p + 2] == '\'') p += 2;
                if (p < rest.size() && rest[p] == '(') ++depth;
                if (p < rest.size() && rest[p] == ')') --depth;
                if (p == rest.size() || (rest[p] == ',' && depth == 0)) {
                    ops.push_back(operand(rest.substr(start, p - start)));
                    start = p + 1;
                }
            }
            if (!err.empty()) return;
            if (name == "sha256rnds2" && ops.size() == 3 && ops[0].vec() && ops[0].reg == 0)
                ops.erase(ops.begin());
            imm_op = nullptr;
            for (const Operand& o : ops)
                if (o.kind == 'i' && !o.sym.empty()) imm_op = &o;
            {
                int mems = 0;
                bool vsib = false;
                for (const Operand& o : ops) mems += o.kind == 'm' || o.kind == 'l', vsib |= o.kind == 'm' && o.cls;
                if (mems > 1)
                    return fail("too many memory references for '" + String(name) + "'");
                if (vsib) return gather(name, ops);
            }
            String nm(name);
            if (any_of(ops, [](const Operand& o) { return o.got; })) {
                if ((nm != "mov" && nm != "movq") || ops.size() != 2 || !ops[0].rip || !ops[1].gpr() || ops[1].cls != 8)
                    return fail("@GOTPCREL only in 'movq sym@GOTPCREL(%rip), %reg'");
                nm = "leaq";
            }
            auto sys = [](const Operand& o) { return o.kind == 'r' && (o.cls == 11 || o.cls == 12); };
            if (any_of(ops, sys)) {
                bool load = sys(ops[0]);
                if ((nm != "mov" && nm != "movq") || ops.size() != 2 || !ops[load].gpr() || ops[load].cls != 8)
                    return fail("a control or debug register only in 'mov' with a 64-bit register");
                return legacy(0, 0, "\x0F" + String(1, char((load ? 0x20 : 0x22) + (ops[!load].cls == 12))), &ops[!load], 0, ops[load]);
            }
            if (x87(nm, ops) || kmask(nm, ops) || extend(nm, ops) || vector(nm, ops)) return;
            if (general(nm, 0, ops)) return check_sizes(nm, 0, ops);
            char last = nm.back();
            int size = last == 'b' ? 1 : last == 'w' ? 2 : last == 'l' ? 4 : last == 'q' ? 8 : 0;
            if (size && nm.size() > 1) {
                nm.pop_back();
                bool any_vec = ops.size() == 2 && ops[0].kind == 'm' && ops[1].gpr();
                for (const Operand& o : ops) any_vec |= o.vec();
                if (any_vec && vector(nm, ops, size)) return;
                if (general(nm, size, ops)) return check_sizes(nm, size, ops);
            }
            return fail("the instruction '" + String(name) + "' is not supported by FTLC yet");
        }
    }

    void run(StringView text) {
        String line;
        auto flush = [&] {
            usize from = fixups.size();
            if (err.empty()) statement(line);
            if (err.empty() && imm_op) fail("a symbol as this instruction's immediate is not supported by FTLC yet");
            for (usize k = from; k < fixups.size(); ++k)
                if (fixups[k].kind == 'r') fixups[k].after = out.size() - fixups[k].at - 4;
            line.clear();
            ++stmt_no;
        };
        for (usize p = 0; p < text.size(); ++p) {
            char c = text[p];
            if (c == '\'' && p + 1 < text.size()) {
                line += c, line += text[++p];
                if (text[p] == '\\' && p + 1 < text.size()) line += text[++p];
                if (p + 1 < text.size() && text[p + 1] == '\'') line += text[++p];
            } else if (c == '#' || (c == '/' && p + 1 < text.size() && text[p + 1] == '/')) {
                while (p < text.size() && text[p] != '\n') ++p;
                flush();
            } else if (c == '/' && p + 1 < text.size() && text[p + 1] == '*') {
                usize e = text.find("*/", p + 2);
                p = e == StringView::npos ? text.size() : e + 1;
                line += ' ';
            } else if (c == '"') {
                for (line += c; ++p < text.size() && text[p] != '"';) {
                    line += text[p];
                    if (text[p] == '\\' && p + 1 < text.size()) line += text[++p];
                }
                line += '"';
            } else if (c == '\n' || c == ';') {
                flush();
            } else {
                line += c;
            }
        }
        flush();
        UnorderedMap<StringView, Vec<const Label*>> named;
        for (const Label& l : labels) named[l.name].push_back(&l);
        auto find = [&](StringView name, usize stmt) -> const Label* {
            char dir = name.back();
            bool local = name.size() >= 2 && name[0] >= '0' && name[0] <= '9' && (dir == 'b' || dir == 'f');
            auto it = named.find(local ? name.substr(0, name.size() - 1) : name);
            if (it == named.end()) return nullptr;
            const Vec<const Label*>& defs = it->second;
            if (!local) return defs.back();
            auto next = std::ranges::upper_bound(defs, stmt, {}, &Label::stmt);
            if (dir == 'f') return next == defs.end() ? nullptr : *next;
            return next == defs.begin() ? nullptr : next[-1];
        };
        for (const Fixup& f : fixups) {
            stmt_no = f.stmt;
            const Label* target = find(f.label, f.stmt);
            auto put = [&](i64 v, usize n) {
                for (usize k = 0; k < n; ++k) out[f.at + k] = char(v >> (8 * k) & 0xFF);
            };
            if (f.kind >= '1' && f.kind <= '8') {
                const Label* m = find(f.minus, f.stmt);
                if (!target || !m)
                    return fail("the label difference '" + f.label + "-" + f.minus + "' needs both labels here");
                i64 v = i64(target->pos) - i64(m->pos) + f.add;
                put(v, usize(f.kind - '0'));
                continue;
            }
            usize field = f.short_ ? 1 : 4;
            if (!target) {
                if (!ext || f.short_)
                    return fail("undefined label '" + f.label + "' (symbols are not supported by FTLC yet)");
                i64 add = f.kind == 'r' ? f.add - i64(f.after) : f.add;
                ext->push_back({f.label, add, u32(f.at), u32(f.stmt), f.kind});
                continue;
            }
            if (f.kind == 'a' || f.kind == 'q') {
                if (!ext) return fail("the address of label '" + f.label + "' here is not supported by FTLC yet");
                ext->push_back({"", i64(target->pos) + f.add, u32(f.at), u32(f.stmt), 'c'});
                continue;
            }
            if (f.kind == 't') return fail("'" + f.label + "@tpoff' names a label of this text");
            i64 rel = i64(target->pos) + f.add - i64(f.at + field + f.after);
            if (f.short_) {
                if (rel < -128 || rel > 127) return fail("jump target out of range of '" + f.label + "'");
                out[f.at] = char(rel & 0xFF);
                continue;
            }
            if (rel != i32(rel)) return fail("jump target out of range of '" + f.label + "'");
            put(rel, 4);
        }
    }
};

}

bool att_register(StringView name, int& num, int& cls) {
    StringView s = name;
    if (s.size() == 2 && s[0] == 'k' && s[1] >= '0' && s[1] <= '7') return num = s[1] - '0', cls = 9, true;
    if (s.starts_with("xmm") || s.starts_with("ymm") || s.starts_with("zmm")) {
        cls = s[0] == 'x' ? 16 : s[0] == 'y' ? 32 : 64;
        StringView d = s.substr(3);
        if (d.empty() || d.size() > 2) return false;
        num = 0;
        for (char c : d) {
            if (c < '0' || c > '9') return false;
            num = num * 10 + (c - '0');
        }
        return num < 32;
    }
    for (int k = 0; k < 8; ++k) {
        if (s == gpr64[k]) return num = k, cls = 8, true;
        if (s.size() == 3 && s[0] == 'e' && s.substr(1) == StringView(gpr64[k]).substr(1)) return num = k, cls = 4, true;
        if (s == StringView(gpr64[k]).substr(1)) return num = k, cls = 2, true;
        if (s == gpr8[k]) return num = k, cls = 1, true;
    }
    if (s.size() >= 2 && s[0] == 'r' && s[1] >= '0' && s[1] <= '9') {
        usize p = 1;
        num = 0;
        while (p < 3 && p < s.size() && s[p] >= '0' && s[p] <= '9') num = num * 10 + (s[p++] - '0');
        if (num < 8 || num > 15) return false;
        StringView suffix = s.substr(p);
        cls = suffix.empty() ? 8 : suffix == "d" ? 4 : suffix == "w" ? 2 : suffix == "b" ? 1 : 0;
        return cls != 0;
    }
    return false;
}

String att_register_name(int num, int size) {
    if (num >= 8) return "r" + std::to_string(num) + (size == 8 ? "" : size == 4 ? "d" : size == 2 ? "w" : "b");
    if (size == 8) return gpr64[num];
    if (size == 4) return "e" + String(gpr64[num] + 1);
    if (size == 2) return gpr64[num] + 1;
    return gpr8[num];
}

String assemble_att(StringView text, String& out, Vec<AsmSymRef>* ext, Vec<Pair<String, usize>>* labels, usize* align,
                    usize* failed_line) {
    Assembler a(out);
    a.ext = ext;
    a.run(text);
    if (labels)
        for (const Assembler::Label& l : a.labels)
            if (!l.name.empty() && (l.name[0] < '0' || l.name[0] > '9')) labels->push_back({l.name, l.pos});
    if (align) *align = a.max_align;
    if (failed_line) *failed_line = a.err_stmt;
    return a.err;
}

Vec<StringView> asm_split(StringView s, char c) {
    Vec<StringView> out;
    for (usize at = 0, e; at <= s.size(); at = e + 1)
        out.push_back(s.substr(at, (e = min(s.find(c, at), s.size())) - at));
    return out;
}

bool asm_number(StringView s, i64& v) {
    String unused;
    return Assembler(unused).number(s, v);
}

namespace {

struct GasExpander {
    struct Macro {
        Vec<String> params, defaults, body;
        bool vararg = false;
    };
    UnorderedMap<String, Macro> macros;
    UnorderedMap<String, String> values;
    StringSet labels;
    Vec<char> conds;
    String cur, err;
    int depth = 0;
    String macro_name, irp_param;
    Vec<String> body, irp_values;
    i64 rept = 0;
    usize expansions = 0, counter = 0;
    usize repeated = 0;
    static constexpr usize max_repeated = 16 << 20;

    static bool word_char(char c) {
        return std::isalnum(u8(c)) || c == '_' || c == '.' || c == '$';
    }
    String substitute(StringView s) const {
        String r;
        for (usize k = 0; k < s.size();) {
            if (s[k] == '"') {
                usize e = k + 1;
                while (e < s.size() && s[e] != '"') e += s[e] == '\\' ? 2 : 1;
                r += s.substr(k, e + 1 - k), k = e + 1;
                continue;
            }
            if (s[k] == '\'' && k + 1 < s.size()) {
                usize e = k + (s[k + 1] == '\\' && k + 2 < s.size() ? 3 : 2);
                e += e < s.size() && s[e] == '\'';
                r += s.substr(k, e - k), k = e;
                continue;
            }
            usize e = k;
            while (e < s.size() && word_char(s[e]) && s[e] != '$') ++e;
            if (e == k) {
                r += s[k++];
                continue;
            }
            auto v = values.find(String(s.substr(k, e - k)));
            bool name = v != values.end() && (k == 0 || s[k - 1] != '%') && !std::isdigit(u8(s[k]));
            r += name ? StringView(v->second) : s.substr(k, e - k);
            k = e;
        }
        return r;
    }
    bool taking() const {
        return std::ranges::all_of(conds, [](char c) { return c == 1; });
    }
    bool value_of(StringView s, i64& v) const { return asm_number(substitute(s), v); }
    void fail(const String& why) {
        if (err.empty()) err = why;
    }
    static Vec<String> args_of(StringView s) {
        Vec<String> out;
        bool commas = s.find(',') != StringView::npos;
        for (s = asm_trim(s); !s.empty(); s = asm_trim(s)) {
            usize e = s.find_first_of(commas ? "," : " \t");
            out.emplace_back(asm_trim(s.substr(0, e)));
            s = e == StringView::npos ? StringView() : s.substr(e + 1);
        }
        return out;
    }

    void stmt(StringView s) {
        s = asm_trim(s);
        usize sp = s.find_first_of(" \t");
        String d(s.substr(0, sp));
        StringView arg = sp == StringView::npos ? StringView() : asm_trim(s.substr(sp));
        if (depth) {
            bool m = !macro_name.empty();
            depth += (m ? d == ".macro" : d == ".rept" || d == ".irp") ? 1 : 0;
            if (d == (m ? ".endm" : ".endr") && --depth == 0) return end_body();
            body.emplace_back(s);
            return;
        }
        if (d == ".if" || d == ".ifne" || d == ".ifeq" || d == ".ifdef" || d == ".ifndef" || d == ".ifb" || d == ".ifnb") {
            i64 v = 0;
            bool def = values.contains(String(arg)) || macros.contains(String(arg)) || labels.contains(String(arg));
            if (d == ".ifdef" || d == ".ifndef") v = def == (d == ".ifdef");
            else if (d == ".ifb" || d == ".ifnb") v = arg.empty() == (d == ".ifb");
            else if (taking() && !value_of(arg, v)) fail("cannot evaluate '" + String(arg) + "' in '" + d + "'");
            conds.push_back(!taking() ? 2 : (d == ".ifeq" ? v == 0 : v != 0) ? 1 : 0);
            return;
        }
        if (d == ".else" || d == ".elseif" || d == ".endif") {
            if (conds.empty()) return fail("'" + d + "' without '.if'");
            char& c = conds.back();
            i64 v = 1;
            if (d == ".elseif" && c == 0 && !value_of(arg, v))
                fail("cannot evaluate '" + String(arg) + "' in '.elseif'");
            if (d == ".endif") conds.pop_back();
            else c = c != 0 ? 2 : v ? 1 : 0;
            return;
        }
        if (!taking() || s.empty()) return;
        if (usize c = s.find(':'); c != StringView::npos && c > 0 && std::all_of(s.begin(), s.begin() + c, word_char)
            && !asm_trim(s.substr(c + 1)).empty()) {
            labels.emplace(s.substr(0, c));
            cur += (cur.empty() ? "" : "; ") + String(s.substr(0, c + 1));
            return stmt(s.substr(c + 1));
        }
        if (d == ".macro") {
            usize sp2 = arg.find_first_of(" \t,");
            Vec<String> a = args_of(sp2 == StringView::npos ? StringView() : arg.substr(sp2 + 1));
            a.insert(a.begin(), String(arg.substr(0, sp2)));
            if (a[0].empty()) return fail("'.macro' without a name");
            if (macros.contains(a[0])) return fail("macro '" + a[0] + "' is already defined (.purgem it first)");
            macro_name = a[0], depth = 1, body.clear();
            Macro& m = macros[macro_name] = {};
            for (usize k = 1; k < a.size(); ++k) {
                usize eq = a[k].find('=');
                m.params.push_back(a[k].substr(0, min(eq, a[k].find(':'))));
                m.vararg = a[k].ends_with(":vararg");
                m.defaults.push_back(eq == String::npos ? "" : a[k].substr(eq + 1));
            }
            return;
        }
        if (d == ".purgem") {
            if (!macros.erase(String(arg))) fail("'.purgem' of no macro '" + String(arg) + "'");
            return;
        }
        if (d == ".rept" || d == ".irp") {
            depth = 1, body.clear(), macro_name.clear();
            if (d == ".rept" && !value_of(arg, rept)) fail("cannot evaluate '" + String(arg) + "' in '.rept'");
            else if (d == ".rept" && rept < 0) fail("'.rept' with a negative count '" + String(arg) + "'");
            if (d == ".irp") {
                irp_values = args_of(arg);
                irp_param = irp_values.empty() ? "" : irp_values[0];
                if (!irp_values.empty()) irp_values.erase(irp_values.begin());
                rept = -1;
            }
            return;
        }
        bool assign = sp != StringView::npos && arg.starts_with('=') && !arg.starts_with("==");
        if (d == ".set" || d == ".equ" || d == ".equiv" || assign) {
            usize comma = arg.find(',');
            String name = assign ? d : String(asm_trim(arg.substr(0, comma)));
            StringView v = assign ? arg.substr(1) : comma == StringView::npos ? StringView() : arg.substr(comma + 1);
            i64 n = 0;
            String text = substitute(asm_trim(v));
            bool expr = text.find_first_of("+-*/") != String::npos;
            values[name] = asm_number(text, n) ? std::to_string(n) : expr ? "(" + text + ")" : text;
            return;
        }
        if (auto m = macros.find(d); m != macros.end()) {
            if (++expansions > 100000) return fail("macro '" + d + "' expands without end");
            Vec<String> a = args_of(arg);
            const Macro mac = m->second;
            UnorderedMap<String, String> args{{"@", std::to_string(counter++)}, {"()", ""}};
            for (usize k = 0; k < mac.params.size(); ++k)
                args[mac.params[k]] = k < a.size() && !a[k].empty() ? a[k] : mac.defaults[k];
            for (usize k = mac.params.size(); mac.vararg && k < a.size() && k > 0; ++k)
                args[mac.params.back()] += ", " + a[k];
            for (const String& line : mac.body) stmt(with_args(line, args));
            return;
        }
        if (usize c = s.find(':'); c != StringView::npos && c > 0 && std::all_of(s.begin(), s.begin() + c, word_char))
            labels.emplace(s.substr(0, c));
        if (!cur.empty()) cur += "; ";
        cur += substitute(s);
    }
    static String with_args(StringView l, const UnorderedMap<String, String>& args) {
        String r;
        for (usize k = 0; k < l.size(); ++k) {
            usize e = k + 1;
            while (e < l.size() && word_char(l[e]) && l[e] != '.' && l[e] != '$') ++e;
            if (l[k] == '\\' && e > k + 1)
                if (auto it = args.find(String(l.substr(k + 1, e - k - 1))); it != args.end()) {
                    r += it->second, k = e - 1;
                    continue;
                }
            if (l[k] == '\\' && (l.substr(k + 1).starts_with('@') || l.substr(k + 1).starts_with("()")))
                if (auto it = args.find(l[k + 1] == '@' ? "@" : "()"); it != args.end()) {
                    r += it->second, k += l[k + 1] == '@' ? 1 : 2;
                    continue;
                }
            r += l[k];
        }
        return r;
    }
    void end_body() {
        Vec<String> b = std::move(body), vals = std::move(irp_values);
        String param = irp_param;
        i64 count = rept;
        if (!macro_name.empty()) {
            macros[exchange(macro_name, {})].body = std::move(b);
            return;
        }
        usize each = max(b.size(), usize(1)), times = count >= 0 ? usize(count) : vals.size();
        auto too_many = [&] {
            fail(String(count >= 0 ? "'.rept'" : "'.irp'") + " expands to more than " + std::to_string(max_repeated)
                 + " statements");
        };
        if (repeated > max_repeated || times > (max_repeated - repeated) / each) return too_many();
        for (i64 k = 0; err.empty() && (count >= 0 ? k < count : k < i64(vals.size())); ++k) {
            if ((repeated += each) > max_repeated) return too_many();
            for (const String& l : b)
                stmt(count >= 0 ? l : with_args(l, {{param, vals[k]}}));
        }
    }
};

}

String asm_expand(StringView text, String& out, usize* err_line) {
    GasExpander g;
    usize n = 0;
    for (usize at = 0, e; at <= text.size() && g.err.empty(); at = e + 1, ++n) {
        e = min(text.find('\n', at), text.size());
        StringView line = text.substr(at, e - at);
        for (usize k = 0, q = 0, from = 0; k <= line.size(); ++k)
            if (k == line.size() || (!q && (line[k] == ';' || (line[k] == '#' && (k == 0 || line[k - 1] != '\''))))) {
                g.stmt(line.substr(from, k - from));
                from = k + 1;
                if (k < line.size() && line[k] == '#') break;
            } else if (line[k] == '"' && (k == 0 || line[k - 1] != '\\')) {
                q ^= 1;
            } else if (line[k] == '\'' && !q && k + 1 < line.size()) {
                k += k + 2 < line.size() && line[k + 2] == '\'' ? 2 : 1;
            }
        out += g.cur;
        if (e < text.size()) out += '\n';
        g.cur.clear();
    }
    if (g.err.empty() && (g.depth || !g.conds.empty()))
        g.err = g.depth ? "a '.macro', '.rept' or '.irp' without its end" : "an '.if' without '.endif'";
    if (err_line) *err_line = n - 1;
    return g.err;
}

}
