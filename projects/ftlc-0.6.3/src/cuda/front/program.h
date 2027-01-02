// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct CudaProgram {
    struct Numbered {
        Func* f;
        u64 name;
        bool used;
    };
    UnorderedMap<i64, Numbered> fn_by_number;
    UnorderedMap<const Func*, String> kernels;
    UnorderedMap<const Func*, i64> kernel_ids;
    UnorderedMap<u32, Func*> device_math;
    UnorderedMap<const Var*, String> device_vars;
    Vec<Pair<Func*, String>> device_links;
    UnorderedMap<const Var*, Var*> managed;
    Func* managed_at = nullptr;
    Func* default_stream = nullptr;
};
