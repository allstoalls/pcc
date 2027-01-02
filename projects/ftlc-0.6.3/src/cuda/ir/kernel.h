// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct KernelParam {
    u32 size = 0, align = 1;
    Ty mem = Ty::None;
    bool pointer = false;
    bool by_ref = false;
    bool grid_constant = false;
    bool sign = false;
    bool by_call = false;
    Vec<u32> pointers{};
};
struct KernelInfo {
    String name;
    i64 id = 0;
    u32 file = 0;
    u32 max_registers = 0;
    Vec<KernelParam> params;
    u32 result_size = 0, result_align = 1;
};
struct CudaModule {
    struct HostUse {
        const Function* function;
        i64 global;
        String warning;
    };
    Vec<HostUse> host_uses;
    Hash128 key;
    UnorderedMap<const Function*, KernelInfo*> device_links;
};
