// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "backend/backend.h"

namespace Ftl::Backend::Wasm {

enum class ValType : u8 { I32 = 0x7F, I64 = 0x7E, F32 = 0x7D, F64 = 0x7C, V128 = 0x7B };
constexpr ValType addr_type = target_ptr_size == 8 ? ValType::I64 : ValType::I32;

namespace Opc {
constexpr u8 Unreachable = 0x00, Block = 0x02, Loop = 0x03, If = 0x04, Else = 0x05, End = 0x0B, Br = 0x0C,
             BrIf = 0x0D, BrTable = 0x0E, Return = 0x0F, Call = 0x10, Drop = 0x1A, Select = 0x1B, LocalGet = 0x20,
             LocalSet = 0x21, LocalTee = 0x22, CallIndirect = 0x11, GlobalGet = 0x23, GlobalSet = 0x24,
             ReturnCall = 0x12, ReturnCallIndirect = 0x13;
constexpr u8 I32Load = 0x28, I64Load = 0x29, F32Load = 0x2A, F64Load = 0x2B, I32Load8S = 0x2C, I32Load8U = 0x2D,
             I32Load16S = 0x2E, I32Load16U = 0x2F, I64Load8S = 0x30, I64Load8U = 0x31, I64Load16S = 0x32,
             I64Load16U = 0x33, I64Load32S = 0x34, I64Load32U = 0x35;
constexpr u8 I32Store = 0x36, I64Store = 0x37, F32Store = 0x38, F64Store = 0x39, I32Store8 = 0x3A, I32Store16 = 0x3B,
             I64Store8 = 0x3C, I64Store16 = 0x3D, I64Store32 = 0x3E, MemorySize = 0x3F, MemoryGrow = 0x40;
constexpr u8 I32Const = 0x41, I64Const = 0x42, F32Const = 0x43, F64Const = 0x44;
constexpr u8 I32Eqz = 0x45, I32Eq = 0x46, I32Ne = 0x47, I32LtS = 0x48, I32LtU = 0x49, I32GtS = 0x4A, I32GtU = 0x4B,
             I32LeS = 0x4C, I32LeU = 0x4D, I32GeS = 0x4E, I32GeU = 0x4F, I64Cmp = 0x0B;
constexpr u8 F32Eq = 0x5B, F32Ne = 0x5C, F32Lt = 0x5D, F32Gt = 0x5E, F32Le = 0x5F, F32Ge = 0x60, F64Cmp = 6;
constexpr u8 I32Clz = 0x67, I32Ctz = 0x68, I32Popcnt = 0x69, I32Add = 0x6A, I32Sub = 0x6B, I32Mul = 0x6C,
             I32DivS = 0x6D, I32DivU = 0x6E, I32RemS = 0x6F, I32RemU = 0x70, I32And = 0x71, I32Or = 0x72,
             I32Xor = 0x73, I32Shl = 0x74, I32ShrS = 0x75, I32ShrU = 0x76, I32Rotl = 0x77, I32Rotr = 0x78,
             I64Arith = 0x12;
constexpr u8 F32Abs = 0x8B, F32Neg = 0x8C, F32Ceil = 0x8D, F32Floor = 0x8E, F32Trunc = 0x8F, F32Nearest = 0x90,
             F32Sqrt = 0x91, F32Add = 0x92, F32Sub = 0x93, F32Mul = 0x94, F32Div = 0x95, F32Copysign = 0x98,
             F64Arith = 0x0E;
constexpr u8 I32WrapI64 = 0xA7, I64ExtendI32S = 0xAC, I64ExtendI32U = 0xAD;
constexpr u8 F32ConvertI32S = 0xB2, F32DemoteF64 = 0xB6, F64ConvertI32S = 0xB7, F64PromoteF32 = 0xBB;
constexpr u8 I32ReinterpretF32 = 0xBC, I64ReinterpretF64 = 0xBD, F32ReinterpretI32 = 0xBE, F64ReinterpretI64 = 0xBF;
constexpr u8 I32Extend8S = 0xC0, I32Extend16S = 0xC1, I64Extend8S = 0xC2, I64Extend16S = 0xC3;
constexpr u8 SimdPrefix = 0xFD;
constexpr u8 Prefix = 0xFC;
constexpr u8 I32TruncF32S = 0xA8;
constexpr u32 TruncSatI32F32S = 0, MemoryCopy = 10, MemoryFill = 11;
constexpr u8 EmptyType = 0x40;
constexpr u32 Simd = 0x100, V128Load = Simd + 0x00, V128Store = Simd + 0x0B, V128Const = Simd + 0x0C,
              F64x2Splat = Simd + 0x14, F64x2Sqrt = Simd + 0xEF, F64x2Add = Simd + 0xF0, F64x2Sub = Simd + 0xF1,
              F64x2Mul = Simd + 0xF2, F64x2Div = Simd + 0xF3, F32x4Splat = Simd + 0x13, F32x4Sqrt = Simd + 0xE3,
              F32x4Add = Simd + 0xE4, F32x4Sub = Simd + 0xE5, F32x4Mul = Simd + 0xE6, F32x4Div = Simd + 0xE7;
}

constexpr u32 fixed_width = 5;

struct Fix {
    enum Kind : u8 { Func, Addr, TlsOff, HeapBase, Type, TableBase };
    u32 at;
    Kind kind;
    bool is_string = false;
    i32 index = -1;
    i64 addend = 0;
    IR::Function* func = nullptr;
};

struct Sig {
    SmallVec<ValType, 4> params, results;
    bool operator==(const Sig& o) const {
        return equal(params, o.params) && equal(results, o.results);
    }
};

struct FuncCode {
    Sig sig;
    Vec<u8> body;
    Vec<Fix> fixes;
};

struct Image {
    Vec<Pair<IR::Function*, FuncCode*>> funcs;
    i32 tcb = -1;
};

constexpr u32 global_stack_pointer = 0, global_thread_pointer = 1, global_stack_limit = 2;
constexpr u64 stack_floor = 0x10000, stack_size = 8 << 20, stack_top = stack_floor + stack_size;

Sig sig_of(const IR::Function& f);
void write_module(const char* path, Image& img, IR::Module& m);
Pair<StringView, StringView> host_import(StringView name);

}
