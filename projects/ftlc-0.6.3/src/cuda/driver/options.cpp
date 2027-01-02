// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

void cuda_arch(const char* arg, String list) {
    using namespace Ftl;
    if (list.empty()) option_error("'%s': expected a GPU architecture, such as sm_100", arg);
    while (!list.empty()) {
        const usize comma = list.find(',');
        String v = list.substr(0, comma);
        list = comma == String::npos ? String() : list.substr(comma + 1);
        if (v == "all" || v == "all-major") Cuda::one_of_several = true;
        if (v == "native") v = "sm_" + std::to_string(Cuda::Arch{}.sm);
        if (v == "all") v = "sm_75";
        if (v == "all-major") v = "sm_80";
        const int sm = Nvcc::architecture_number(v);
        if (sm > 0 && sm < 70 && !list.empty()) {
            Cuda::one_of_several = true;
            continue;
        }
        if (sm < 70 || sm > 130)
            option_error("'%s': expected a GPU architecture from sm_70 to sm_121, such as sm_100", arg);
        if (Cuda::arch_given && v.substr(v.find('_') + 1) != Cuda::target_name().substr(3)) Cuda::one_of_several = true;
        if (Cuda::arch_given && static_cast<unsigned>(sm) >= Cuda::arch.sm) continue;
        const bool runs_on_one = (sm >= 90 && v.ends_with('a')) || (sm >= 100 && v.ends_with('f'));
        Cuda::arch.sm = static_cast<unsigned>(sm);
        Cuda::arch.only = runs_on_one ? v.back() : '\0';
        Cuda::arch_given = true;
    }
}

void print_cuda_version() {
    std::puts("CUDA support: experimental");
    std::puts("Cuda compilation tools (nvcc options), release 13.0, V13.0.88");
}
bool takes_nvcc_link_words(StringView a, int argc, char** argv) { return a[2] == 'l' && Ftl::Nvcc::nvcc_command(argc, argv); }
bool nvcc_link_word(StringView flag) { return !Ftl::Nvcc::changes_the_link(flag); }

bool cuda_library(StringView n) {
    for (StringView kind : {"_nocallback", "_static"})
        if (n.ends_with(kind)) n.remove_suffix(kind.size());
    static constexpr StringView others[] = {
        "cudart", "cudadevrt", "culibos", "cuda", "cupti", "cufile", "cufile_rdma", "cufilt", "cuinj64",
        "cusolver_lapack", "cusolver_metis", "cudla", "nvrtc", "nvrtc-builtins", "nvJitLink", "nvptxcompiler",
        "nvfatbin", "nvToolsExt", "nvtx3interop", "nvblas", "nvidia-ptxjitcompiler", "nvperf_host", "nvperf_target",
        "npp", "nvcuvid", "nvidia-encode", "nvidia-opticalflow", "nvcomp", "cudss", "nvvm",
    };
    return std::ranges::contains(Ftl::Cuda::toolkit_libraries, n) || std::ranges::contains(others, n);
}
StringView provided_library(StringView path) {
    StringView n = path.substr(path.rfind('/') + 1);
    n = n.substr(0, n.ends_with(".a") ? n.size() - 2 : n.find(".so"));
    if (!n.starts_with("lib")) return {};
    n.remove_prefix(3);
    return runtime_library(n) || cuda_library(n) ? n : StringView();
}

void explain_missing_library(Ftl::Diagnostic& g) {
    static bool said = false;
    const usize from = g.message.find('\'') + 1, to = from ? g.message.find_first_of("'(", from) : String::npos;
    if (said || to == String::npos) return;
    const StringView name = StringView(g.message).substr(from, to - from);
    if (!Ftl::Cuda::library_name(name)) return;
    bool missing = false;
    for (StringView reason : {"file not found", "undeclared identifier", "does not name a type", "never defined"})
        missing |= g.message.contains(reason);
    if (!missing) return;
    said = true;
    const String lacks = Ftl::Cuda::lacks(name);
    String note = "it is a part of NVIDIA's CUDA toolkit; ";
    if (Ftl::Cuda::from_nvidia(name))
        note += "the toolkit in " + Ftl::Cuda::toolkit + (lacks.empty() ? " does not have it" : " " + lacks);
    else note += Ftl::Cuda::not_taken_because[std::countr_zero(Ftl::Cuda::library_group(name))];
    note += ": install a toolkit that has it, or name its folder with --nvidia-libs=<dir>";
    g.notes.push_back({Ftl::DiagNote::Plain, {}, std::move(note), {}});
}
void check_cuda_version() {
    using namespace Ftl;
    if (Cuda::arch.ptx_version() > Cuda::newest_ptx())
        option_error("CUDA %u.%u does not know -arch=%s%s", Cuda::cuda_version / 10, Cuda::cuda_version % 10,
                     Cuda::target_name().c_str(),
                     Cuda::arch_given ? "" : ", the default: name your GPU, such as -arch=sm_90");
}
int print_libraries();

struct CudaOptions {
    bool print_libraries = false;
    bool separate_images = false;
    bool per_thread_stream = false;
    bool device_c = false, device_w = false, rdc_given = false;
    bool keep_denormals = false;
    String division, square_root;

    static bool names_gpu(StringView a) {
        return a.starts_with("-arch=") || a.starts_with("--gpu-architecture=") || a.starts_with("--cuda-gpu-arch=")
            || a.starts_with("--offload-arch=");
    }
    static bool is_gencode(StringView a) {
        return a == "-gencode" || a == "--generate-code" || a.starts_with("-gencode=")
            || a.starts_with("--generate-code=");
    }
    static bool links_cuda(StringView a) {
        return a.starts_with("-lcuda") || a == "-lnvrtc"
            || (a.starts_with("-l")
                && std::ranges::contains(Ftl::Cuda::toolkit_libraries, a.substr(2, a.find("_static") - 2)));
    }
    static void cuda_version(const String& a) {
        const String v = a.substr(a.find('=') + 1);
        if (v != "13.0" && !(v.size() == 4 && v.starts_with("12.") && v[3] >= '0' && v[3] <= '9'))
            option_error("'%s': expected a version from 12.0 to 13.0, such as 12.8", a.c_str());
        Ftl::Cuda::cuda_version_given = true;
        Ftl::Cuda::cuda_version = v == "13.0" ? 130 : 120 + static_cast<u32>(v[3] - '0');
    }
    static void max_registers(const String& a) {
        const char* const value = a.c_str() + StringView("-maxrregcount=").size();
        char* end = nullptr;
        const unsigned long n = std::strtoul(value, &end, 10);
        if (!*value || *end || n > UINT32_MAX || *value == '-')
            option_error("'%s': expected a non-negative number of registers", a.c_str());
        Ftl::Cuda::max_registers = static_cast<u32>(n);
    }

    bool option(Options& o, const String& a, int& i, int argc, char** argv, auto&& note_no_effect) {
        using namespace Ftl;
        if (a == "-dc") o.compile_only = device_c = true;
        else if (a == "-dw") o.compile_only = device_w = true;
        else if (a == "--cuda-device-only" || a == "-ptx" || a == "--ptx" || a == "-fatbin" || a == "-cubin") {
            const StringView extension = a == "-fatbin" ? ".fatbin" : a == "-cubin" ? ".cubin" : ".ptx";
            if (o.cuda_device_only && o.ptx_extension != extension)
                option_error("choose one of -ptx, -cubin or -fatbin");
            o.cuda_device_only = o.cuda = true;
            separate_images |= a != "--cuda-device-only";
            o.ptx_extension = extension;
            o.cuda_binary = extension != ".ptx";
        }
        else if (a == "--archive") o.archive = true;
        else if (a.starts_with("--output-directory=")) output_directory = a.substr(19) + "/";
        else if (a.starts_with("--default-stream=")) {
            per_thread_stream = a == "--default-stream=per-thread";
            if (!per_thread_stream && a != "--default-stream=legacy" && a != "--default-stream=null")
                option_error("'%s': expected legacy, null or per-thread", a.c_str());
        }
        else if (a.starts_with("-no-effect=")) note_no_effect(a.substr(11));
        else if (a == "-keep")
            note_no_effect("-keep has no effect: FTLC makes no intermediate files (-ptx writes the PTX)");
        else if (a == "--list-gpu-code" || a == "--list-gpu-arch") {
            const char* const kind = a == "--list-gpu-code" ? "sm" : "compute";
            for (int sm : Nvcc::architectures) std::printf("%s_%d\n", kind, sm);
            std::exit(0);
        }
        else if (names_gpu(a)) {
            if (a.ends_with("=native"))
                note_no_effect("'" + a + "' takes the default, sm_" + std::to_string(Cuda::Arch{}.sm)
                               + ": FTLC does not look for a GPU. Name yours, such as -arch=sm_90");
            if (!a.starts_with("--offload-arch=") || std::exchange(o.default_arch, false))
                Cuda::arch_given = Cuda::one_of_several = false;
            cuda_arch(a.c_str(), a.substr(a.find('=') + 1));
        }
        else if (a.starts_with("--default-arch=")) {
            if (!Cuda::arch_given) cuda_arch(a.c_str(), a.substr(a.find('=') + 1)), o.default_arch = true;
        }
        else if (is_gencode(a)) {
            String v = a.find('=') != String::npos ? a.substr(a.find('=') + 1) : i + 1 < argc ? argv[++i] : "";
            for (usize at = 0; (at = v.find("arch=", at)) != String::npos; at += 5)
                if (at == 0 || v[at - 1] == ',' || v[at - 1] == ' ')
                    cuda_arch(v.c_str(), v.substr(at + 5, v.find_first_of(", ", at) - at - 5));
        }
        else if (a.starts_with("--cuda-version=")) cuda_version(a);
        else if (a == "--nvidia-libs=") option_error("'--nvidia-libs=': expected the folder of a CUDA toolkit");
        else if (a.starts_with("--nvidia-libs=")) {
            Cuda::asked_libraries = (a[14] == '/' ? "" : current_dir() + "/") + a.substr(14);
            o.cuda = true;
        }
        else if (a == "--print-libs") print_libraries = true;
        else if (a == "-use_fast_math" || a == "--use_fast_math") Cuda::rules.fast_math = Cuda::rules.ftz = true;
        else if (a.starts_with("-prec-div=")) division = a;
        else if (a.starts_with("-prec-sqrt=")) square_root = a;
        else if (a.starts_with("-ftz=")) Cuda::rules.ftz = a.ends_with("true"), keep_denormals = !Cuda::rules.ftz;
        else if (a.starts_with("-fmad=") || a.starts_with("--fmad=")) Cuda::rules.contract = a.ends_with("true");
        else if (a == "-restrict") Cuda::restrict_kernels = true;
        else if (a == "--device-as-default-execution-space") Cuda::default_device = true;
        else if (a.starts_with("-maxrregcount=")) max_registers(a);
        else if (a == "-extended-lambda") o.predefs += "#define __CUDACC_EXTENDED_LAMBDA__ 1\n";
        else if (a == "-expt-relaxed-constexpr") o.predefs += "#define __CUDACC_RELAXED_CONSTEXPR__ 1\n";
        else if (a.starts_with("-rdc=")) rdc_given = true, Cuda::separate = a.ends_with("true");
        else if (a == "-xcuda" || a == "-xcu"
                 || (a == "-x" && i + 1 < argc
                     && (StringView(argv[i + 1]) == "cuda" || StringView(argv[i + 1]) == "cu")))
            o.cuda = o.cuda_lang = true, o.lang = Options::Lang::Cxx, i += a == "-x";
        else if (a == "--cuda-host") o.cuda = true;
        else if (a.starts_with("--cuda-image=")) {
#if defined(FTL_ARCH_X64) && defined(FTL_OS_LINUX)
            Backend::set_image_base(std::strtoull(a.c_str() + 13, nullptr, 0));
#endif
            o.cuda = o.cuda_image = true;
            Cuda::without_toolkit = true;
        }
        else if (links_cuda(a)) o.cuda = true;
        else return false;

        return true;
    }

    void finish(Options& o) const {
        using namespace Ftl;
        if (per_thread_stream) o.predefs += "#define CUDA_API_PER_THREAD_DEFAULT_STREAM 1\n";
        if (device_c && device_w) option_error("cannot combine -dc and -dw");
        if (rdc_given && device_c && !Cuda::separate) option_error("cannot combine -dc and -rdc=false");
        if (rdc_given && device_w && Cuda::separate) option_error("cannot combine -dw and -rdc=true");
        Cuda::separate |= device_c;
        if (Cuda::separate) o.predefs += "#define __CUDACC_RDC__ 1\n";
        for (const String* precision : {&division, &square_root})
            if (precision->ends_with("true") && Cuda::rules.fast_math)
                option_error("'%s': FTLC cannot keep division or square root exact with -use_fast_math",
                             precision->c_str());
        if (keep_denormals && Cuda::rules.fast_math)
            option_error("'-ftz=false': FTLC cannot preserve denormals with -use_fast_math");
    }

    void finish_outputs(Options& o) const {
        if (o.cuda_device_only) o.compile_only = false;
        if (!o.output_set && !output_directory.empty()) o.output = output_directory + o.output;
        if (o.cuda_inputs.empty() && std::ranges::none_of(o.inputs, is_cuda_path)) return;
        if (separate_images && !o.preprocess && o.inputs.size() > 1)
            option_error("FTLC needs one CUDA source at a time for -ptx, -cubin or -fatbin");
        if (!o.deps && !o.dep_file.empty()) option_error("'-MF' requires -M, -MM, -MD or -MMD");
        if (o.deps && o.preprocess && !o.deps_only) option_error("'-E' cannot be combined with -MD or -MMD");
        if (o.deps && !o.preprocess && !o.compile_only && o.inputs.size() > 1 && !o.output_set)
            option_error("FTLC needs one source at a time to write separate CUDA dependency files");
    }
};
