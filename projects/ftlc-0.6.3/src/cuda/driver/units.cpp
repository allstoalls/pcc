// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

constexpr StringView cuda_words =
    "#define __global__ __global__\n#define __device__ __device__\n#define __host__ __host__\n"
    "#define __shared__ __shared__\n#define __constant__ __constant__\n#define __managed__ __managed__\n"
    "#define __forceinline__ __forceinline__\n#define __launch_bounds__(...) __launch_bounds__(__VA_ARGS__)\n"
    "#define __maxnreg__(...) __maxnreg__(__VA_ARGS__)\n";

String compiler_path() {
    String path(4096, '\0');
    const ssize_t n = readlink("/proc/self/exe", path.data(), path.size());
    path.resize(n > 0 ? static_cast<usize>(n) : 0);
    return path;
}

bool cuda_unit(const Unit& u) { return u.predefs.contains("#define __FTLC_CUDA__ 1"); }
void define_cuda(const Options& opt, Unit& u) {
    if (!own_cuda_file(u.path)) Ftl::Cuda::note_names(u.src);
    if (cuda_unit(u)) return;
    u.predefs += String(cuda_words) + "#define __FTLC_CUDA__ 1\n";
    const u32 version = Ftl::Cuda::cuda_version;
    const u32 major = version / 10, minor = version % 10;
    if (version != 130) u.predefs += std::format("#define __FTL_CUDA_VERSION__ {}\n", major * 1000 + minor * 10);
    static const String self = compiler_path();
    const bool can_quote = self.find_first_of("\"\\\n") == String::npos;
    if (!opt.cuda_image) u.predefs += "#define __FTL_COMPILER__ \"" + (can_quote ? self : String()) + "\"\n";
    if (opt.cuda_image || cuda_input(opt, u.path.c_str()) || cuda_input(opt, u.shown.c_str()))
        u.predefs += std::format("#define __CUDACC__ 1\n#define __NVCC__ 1\n#define __CUDA_ARCH_LIST__ {}\n"
                                 "#define __CUDACC_VER_MAJOR__ {}\n#define __CUDACC_VER_MINOR__ {}\n"
                                 "#define __CUDACC_VER_BUILD__ 88\n",
                                 Ftl::Cuda::arch.sm * 10, major, minor);
    else
        u.predefs += "#ifndef CCCL_DISABLE_LONG_DOUBLE_SUPPORT\n#define CCCL_DISABLE_LONG_DOUBLE_SUPPORT\n#endif\n";
}
void define_cuda_in_text(Options& opt, const char* in) {
    Ftl::Cuda::start_pass(Ftl::Cuda::Pass::Host);
    choose_libraries();
    Unit words;
    words.path = in;
    define_cuda(opt, words);
    Ftl::Cuda::parts_named = ~0u;
    opt.predefs = words.predefs + opt.predefs, opt.include_dirs.push_back(cuda_dir() + "include");
}

String device_macros(const Ftl::Cuda::DeviceOptions& d) {
    const Ftl::Cuda::Arch arch = d.sm ? Ftl::Cuda::Arch{d.sm, d.only} : Ftl::Cuda::arch;
    String s = std::format("#define __CUDA_ARCH__ {}0\n", arch.sm);
    if (arch.only == 'a')
        s += std::format("#define __CUDA_ARCH_FEAT_SM{0}_ALL\n#define __CUDA_ARCH_SPECIFIC__ {0}0\n", arch.sm);
    else if (arch.only) s += std::format("#define __CUDA_ARCH_FAMILY_SPECIFIC__ {}0\n", arch.sm);
    return s;
}
void choose_arch(const Vec<Unit>& units) {
    using namespace Ftl;
    Vec<const Cuda::DeviceOptions*> cuda, others;
    for (const Unit& u : units)
        if (u.needed) (cuda_file(u) ? cuda : others).push_back(&u.device);
    Cuda::Arch arch{0, 0};
    for (const auto* files : {&cuda, &others})
        if (!arch.sm)
            for (const Cuda::DeviceOptions* d : *files)
                if (d->sm >= arch.sm) arch = {d->sm, d->only || d->sm != arch.sm ? d->only : arch.only};
    if (!arch.sm) return;
    Cuda::arch = arch;
    Cuda::one_of_several = std::ranges::any_of(units, [&](const Unit& u) {
        return u.needed && u.device.one_of_several && u.device.sm == arch.sm;
    });
}
void separate_static_kernels(Vec<Unit>& units) {
    using Set = Pair<u32, String>;
    auto set_of = [](const Unit& u) { return Set{u.device.rules.number(), device_macros(u.device)}; };
    Vec<Set> sets;
    for (const Unit& u : units)
        if (cuda_file(u) && !std::ranges::contains(sets, set_of(u))) sets.push_back(set_of(u));
    if (sets.size() < 2) return;
    for (Unit& u : units) {
        constexpr StringView word = "#define __global__ ";
        const usize at = cuda_file(u) ? u.predefs.find(word) : String::npos;
        if (at == String::npos) continue;
        const auto set = std::ranges::find(sets, set_of(u));
        for (isize k = set - sets.begin(); k >= 0; --k) u.predefs.insert(at + word.size(), "__attribute__(()) ");
    }
}
void join_device_options(Vec<Unit>& units) {
    using namespace Ftl;
    choose_arch(units);
    Vec<const Cuda::DeviceOptions*> cuda;
    for (const Unit& u : units)
        if (cuda_file(u)) cuda.push_back(&u.device);
    if (cuda.empty()) return;
    auto all = [&](auto&& option) {
        return std::ranges::all_of(cuda, [&](const Cuda::DeviceOptions* d) { return option(*d); });
    };
    Cuda::rules = {all([](auto& d) { return d.rules.fast_math; }), all([](auto& d) { return d.rules.ftz; }),
                   all([](auto& d) { return d.rules.contract; })};
    Cuda::restrict_kernels = all([](auto& d) { return d.restrict_kernels; });
    Cuda::file_rules.clear();
    if (!all([&](auto& d) { return d.rules == cuda[0]->rules; }))
        for (const Cuda::DeviceOptions* d : cuda) Cuda::file_rules.push_back(d->rules);
    Cuda::max_registers = cuda[0]->max_registers;
    Cuda::file_registers.clear();
    if (!all([](auto& d) { return d.max_registers == Cuda::max_registers; })) {
        Cuda::max_registers = 0;
        for (const Cuda::DeviceOptions* d : cuda) Cuda::file_registers.push_back(d->max_registers);
    }
    separate_static_kernels(units);
}

Unit& add_own_file(const Options& opt, Vec<Unit>& units, const char* name) {
    const Vec<String> dirs{cuda_dir() + "include"};
    Unit& u = units.emplace_back(unit_from_source(opt, (cuda_dir() + name).c_str(), &dirs));
    u.no_warnings = true;
    u.quote_count = 0;
    u.link.unsigned_char = units[0].link.unsigned_char;
    return u;
}
void leave_out_bodies(Vec<Unit>& units) {
    using namespace Ftl;
    UnorderedMap<StringView, Vec<u64>> of_name;
    for (Unit& u : units) {
        const StringView text = u.src;
        String out;
        usize from = 0;
        for (const Cuda::BodyText& b : u.bodies) {
            Vec<u64>& known = of_name[b.name];
            const usize n = static_cast<usize>(std::ranges::find(known, b.tokens) - known.begin());
            if (n == known.size()) known.push_back(b.tokens);
            const StringView body = text.substr(b.from, b.to - b.from);
            out.append(text.substr(from, b.from - from));
            if (n) out += std::to_string(n);
            out.append(static_cast<usize>(std::ranges::count(body, '\n')), '\n');
            if (const usize next = text.find_first_not_of(" \t\r", b.to + 1);
                next != StringView::npos && text[next] != '\n')
                out.append(body.size() - (body.rfind('\n') + 1), ' ');
            from = b.to;
        }
        if (from) u.src = out.append(text.substr(from));
    }
    Cuda::parts_named = 0;
    for (const Unit& u : units)
        if (!own_cuda_file(u.path)) Cuda::note_names(u.src);
}
