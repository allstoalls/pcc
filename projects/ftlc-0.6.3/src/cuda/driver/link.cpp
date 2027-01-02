// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

int open_temporary(String& path, const char* name) {
    path = Ftl::temp_root() + "/" + name + "-XXXXXX";
    const int fd = mkstemp(path.data());
    if (fd < 0) Ftl::fatal("cannot create a temporary file: %s", std::strerror(errno));
    return fd;
}
void stop_device_pass() {
    if (device_pass.child > 0) kill(device_pass.child, SIGKILL), waitpid(device_pass.child, nullptr, 0);
}
void start_over_with_cuda() {
    Vec<char*> argv(main_argv, main_argv + main_argc);
    static char flag[] = "--cuda-host";
    if (std::ranges::any_of(argv, [](const char* a) { return !std::strcmp(a, flag); })) return;
    argv.insert(argv.begin() + (argv.size() > 1 && !std::strcmp(argv[1], "run") ? 2 : 1), flag);
    argv.push_back(nullptr);
    std::fflush(nullptr);
    replace_process(argv);
}
void start_over_with_whole_headers() {
    if (in_device_pass) _exit(whole_headers_status);
    stop_device_pass();
    run_again_with(Ftl::Cuda::whole_headers);
    Ftl::Cuda::left_out = false;
}
void start_over_with_library_gate() { stop_device_pass(), run_again_with(library_gate); }
void leave_out_unnamed(const Options& opt) {
    auto can_read_again = [](const char* in) {
        struct stat st;
        return stat(in, &st) == 0 && S_ISREG(st.st_mode);
    };
    if (opt.cuda_image || !std::ranges::all_of(opt.inputs, can_read_again)) return;
    Ftl::Cuda::start_over = start_over_with_whole_headers;
}

void open_device_files(bool with_ptx) {
    auto unnamed = [] {
        String path;
        const int fd = open_temporary(path, "ftlc-ptx");
        unlink(path.c_str());
        return fd;
    };
    if (with_ptx) device_pass.ptx = unnamed();
    device_pass.errors = unnamed(), device_pass.inputs = unnamed();
}
bool fork_device_pass() {
    std::fflush(nullptr);
    const bool color = isatty(2);
    if ((device_pass.child = Ftl::Run::fork_child()) != 0) return false;
    if (color && !std::getenv("NO_COLOR")) Ftl::diag_set_color(Ftl::ColorMode::Always);
    dup2(device_pass.errors, 2), in_device_pass = Ftl::Cuda::beside_host = true;
    return true;
}
void read_as_device(Vec<Unit>& units) {
    using namespace Ftl;
    Cuda::start_pass(Cuda::Pass::Device);
    fp_to_int_saturates = true;
    warn_host_variables = warn_requested(Warn::HostVariable);
    diag_set_no_warnings(true);
    for (Unit& u : units) u.predefs += device_macros(cuda_file(u) ? u.device : Cuda::DeviceOptions());
}
int compile_device(Options& opt, Vec<Unit>& units) {
    opt.opt_level = std::max(opt.opt_level, 3);
    for (Unit& u : units) u.opt_level = opt.opt_level;
    if (std::ranges::any_of(units, may_have_kernels))
        std::erase_if(units, [](const Unit& u) { return !may_have_kernels(u); });
    std::ranges::stable_partition(units, cuda_file);
    read_as_device(units);
    return compile(opt, &units, nullptr);
}
void compile_device_beside_host(Options opt, Vec<Unit>& units) {
    if (!fork_device_pass()) return;
    const int status = compile_device(opt, units);
    std::fflush(nullptr);
    _exit(status);
}

void start_dependency_pass(Options& opt, Vec<Unit>& units) {
    constexpr bool with_ptx = false;
    open_device_files(with_ptx);
    if (!fork_device_pass()) return;
    if (opt.deps_only) read_as_device(units);
    else Ftl::Cuda::start_pass(Ftl::Cuda::Pass::Host);
    opt.preprocess = true;
    _exit(compile(opt, &units, nullptr));
}
String device_settings(const Options& opt, const Unit& u) {
    using namespace Ftl;
    const auto& rules = u.device.rules;
    const u32 registers = cuda_file(u) ? u.device.max_registers : Cuda::max_registers;
    String out = std::format(FTLC_SRC_DIGEST " {} {:d}{:d}{:d}{:d} {} {} {} {} {:d}{:d}", Cuda::target_name(),
                             rules.fast_math, rules.ftz, rules.contract, Cuda::restrict_kernels, registers,
                             chosen_libraries(), sanitize.checks, sanitize.abort, sanitize.trap, sanitize.cxx20_shift);
    const LinkFlags defaults;
    for (const LinkFlagField& f : link_flag_fields)
        out += u.link.*f.flag != defaults.*f.flag || opt.link.*f.flag != defaults.*f.flag ? '1' : '0';
    if (const char* own = std::getenv("FTLC_CUDA_DIR")) out += own;
    return out;
}
void start_device_pass(const Options& opt, Vec<Unit>& units) {
    if (!may_have_kernels(units[0])) return;
    constexpr bool with_ptx = true;
    open_device_files(with_ptx);
    device_object = true;
    units[0].ptx_made_with = device_settings(opt, units[0]);
    const u64 file_hash = Ftl::fnv1a(units[0].path + units[0].predefs + units[0].src);
    Ftl::Cuda::own_names = std::format("${:08x}", static_cast<u32>(file_hash));
    compile_device_beside_host(opt, units);
}

void start_host_pass(Options& opt) {
    opt.cuda = true, opt.include_dirs.push_back(cuda_dir() + "include");
    Ftl::Cuda::start_pass(Ftl::Cuda::Pass::Host);
    choose_libraries();
}
int compile_cuda_object(Options& opt, const char* in, const char* object, bool only_source) {
    start_host_pass(opt);
    if (only_source) leave_out_unnamed(opt);
    Vec<Unit> units{unit_from_source(opt, in)};
    define_cuda(opt, units[0]), opt.predefs = units[0].predefs;
    opt.input = in;
    if (!only_source) catch_crashes({in});
    if (!opt.syntax_only) start_device_pass(opt, units);
    return compile(opt, &units, object);
}
int write_cuda_dependencies(Options& opt, const char* in) {
    start_host_pass(opt);
    Ftl::Cuda::parts_named = ~0u;
    Vec<Unit> units{unit_from_source(opt, in)};
    define_cuda(opt, units[0]);
    start_dependency_pass(opt, units);
    return compile(opt, &units, nullptr);
}

bool has_usable_ptx(const Options& opt, const Unit& u) {
    return !u.ptx.empty() && u.ptx_made_with == device_settings(opt, u);
}
const char* unusable_ptx(const Unit& u) { return u.ptx.empty() ? "no PTX" : "PTX for other settings"; }
bool made_by_another_version(const Unit& u) {
    return !u.ptx.empty() && !u.ptx_made_with.starts_with(FTLC_SRC_DIGEST " ");
}
void say_made_by_another_version(StringView files, const Unit& u) {
    if (!std::getenv(Ftl::Cuda::whole_headers))
        say_compiled_again(files, std::format("another version of FTLC made the object of '{}'", u.path));
}
void compile_device_code(const Options& opt, std::span<Unit* const> files) {
    using namespace Ftl;
    struct Pass {
        Vec<Unit> unit;
        DevicePass process;
    };
    const u32 programs_registers = Cuda::max_registers;
    Vec<Pass> passes;
    for (const Unit* u : files) {
        Cuda::explain_link(std::format("compiles the device code of '{}': its object has {}", u->path,
                                       unusable_ptx(*u)));
        Vec<Unit> one{*u};
        Cuda::rules = one[0].device.rules;
        Cuda::max_registers = cuda_file(one[0]) ? one[0].device.max_registers : programs_registers;
        start_device_pass(opt, one);
        passes.push_back({std::move(one), device_pass});
    }
    Cuda::max_registers = programs_registers;
    for (usize k = 0; k < files.size(); ++k) {
        Unit& made = passes[k].unit[0];
        device_pass = passes[k].process;
        Vec<String> deps;
        StringSet system;
        made.ptx = {};
        join_device_pass(deps, system, made);
        files[k]->ptx = made.ptx, files[k]->ptx_made_with = made.ptx_made_with;
        for (int fd : {device_pass.ptx, device_pass.errors, device_pass.inputs}) close(fd);
    }
}
bool compiled_missing_ptx = false;
void compile_missing_ptx(const Options& opt, Vec<Unit>& units) {
    using namespace Ftl;
    if (std::getenv(JoinedPtx::off)) return;
    Vec<Unit*> missing;
    usize usable = 0;
    for (Unit& u : units) {
        if (!has_kernels(u)) continue;
        if (has_usable_ptx(opt, u)) ++usable;
        else missing.push_back(&u);
    }
    if (missing.size() > max<usize>(usable, 4)) return;
    if (!usable && std::ranges::any_of(missing, [](const Unit* u) { return u->fresh; })) return;
    const auto older = std::ranges::find_if(missing, [](const Unit* u) { return made_by_another_version(*u); });
    if (older != missing.end()) say_made_by_another_version("some files", **older);
    compiled_missing_ptx = !missing.empty();
    const auto programs_rules = std::exchange(Cuda::rules, {});
    const auto each_files_rules = std::exchange(Cuda::file_rules, {});
    const auto each_files_registers = std::exchange(Cuda::file_registers, {});
    const usize at_once = static_cast<usize>(jobs());
    for (usize from = 0; from < missing.size(); from += at_once)
        compile_device_code(opt, std::span(missing).subspan(from, min(at_once, missing.size() - from)));
    Cuda::rules = programs_rules, Cuda::file_rules = each_files_rules, Cuda::file_registers = each_files_registers;
    device_object = false, Cuda::own_names.clear();
}

[[noreturn]] void renew_summary(const Options& opt, const Unit& u, const char* path) {
    using namespace Ftl;
    if (const int none = open("/dev/null", O_WRONLY); none >= 0) dup2(none, 2);
    diag_set_no_warnings(true);
    Options own = opt;
    own.deps = own.deps_only = own.assembly = own.cuda_device_only = own.emit_ir = false;
    Vec<Unit> units{u};
    Cuda::separate = true;
    Cuda::start_pass(Cuda::Pass::Host);
    cache_session = nullptr, Track::recorder = nullptr;
    units[0].defs.clear(), units[0].undefs.clear(), units[0].ptx = {};
    define_cuda(own, units[0]);
    start_device_pass(own, units);
    std::exit(compile(own, &units, path));
}
struct SummaryPass {
    Unit* unit = nullptr;
    String path;
    pid_t pid = 0;

    void start(const Options& opt, Unit& u) {
        unit = &u;
        close(open_temporary(path, "ftlc-summary"));
        std::fflush(nullptr);
        pid = Ftl::Run::fork_child();
        if (pid == 0) renew_summary(opt, u, path.c_str());
    }
    void finish() const {
        int status = 0;
        Unit now;
        unit->libraries_read.clear();
        if (waitpid(pid, &status, 0) == pid && status == 0)
            if (const String object = read_file(path.c_str());
                deserialize_unit(Ftl::Backend::object_unit_section(object), now)) {
                unit->defs = std::move(now.defs), unit->undefs = std::move(now.undefs);
                unit->libraries_read = std::move(now.libraries_read);
            }
        unlink(path.c_str());
    }
};
bool renew_summaries(const Options& opt, Vec<Unit>& units) {
    using namespace Ftl;
    if (none_of(units, &Unit::member)) return false;
    choose_arch(units), choose_libraries(units);
    auto still_right = [](const String& read) {
        return read == Cuda::headers_of_groups(static_cast<u32>(std::strtoul(read.c_str(), nullptr, 10)));
    };
    std::deque<SummaryPass> passes;
    auto finish_first = [&] { passes.front().finish(), passes.pop_front(); };
    bool any = false;
    for (Unit& u : units) {
        if (u.libraries_read.empty() || still_right(u.libraries_read)) continue;
        any = true;
        if (passes.size() == static_cast<usize>(jobs())) finish_first();
        passes.emplace_back().start(opt, u);
    }
    while (!passes.empty()) finish_first();
    return any;
}

void add_joined_names(Ftl::Hasher& h) {
    using namespace Ftl;
    Vec<String> names = joined_ptx.host_names;
    Vec<String> constants(Cuda::shared_constants.begin(), Cuda::shared_constants.end());
    for (const auto& [name, files] : Cuda::named_by_file)
        for (u32 key : files) constants.push_back(Cuda::kernel_of_file(name, key));
    Vec<String> same_kernels;
    for (const auto& [marked, there] : joined_ptx.file_kernels)
        if (!there.empty()) same_kernels.push_back(marked);
    for (Vec<String>* list : {&names, &constants, &same_kernels}) {
        std::ranges::sort(*list);
        h.add_u64(list->size());
        for (const String& n : *list) h.field(n);
    }
}
bool makes_more(const Options& opt) {
    return opt.emit_ir || opt.syntax_only || opt.preprocess || opt.assembly || opt.time_phases || opt.time_json
        || opt.plugin_trace || !opt.facts.empty() || opt.pgo != Options::Pgo::None || !opt.pgo_train.empty()
        || opt.fix != Ftl::FixMode::Off
        || std::ranges::any_of(opt.inputs, [](const char* in) { return in[0] == '-' && !in[1]; });
}
void add_words(int argc, char** argv, Ftl::Hasher& h) {
    for (int i = 1; i < argc; ++i) {
        const StringView a(argv[i]);
        if (a == "--") {
            for (; i < argc; ++i) h.field(argv[i]);
            break;
        }
        if (a == "-j") ++i;
        if (a.starts_with("--cache") || a == "-v" || a.starts_with("-j")) continue;
        h.field(a);
        if (a == "-o" && i + 1 < argc) h.field(argv[++i]);
        if (a.starts_with("-m") && a.ends_with("=native")) h.add_u64(isa_native());
    }
}
Ftl::Hash128 host_key(const Options& opt, const Vec<Unit>& units) {
    using namespace Ftl;
    Hasher h;
    const String cwd = current_dir();
    auto no_key = [](StringView why) {
        Cuda::explain_link(std::format("the program does not keep the CPU's part: {}", why));
        return Hash128{};
    };
    if (opt.deps || !opt.plugin_out.empty() || cwd.empty() || makes_more(opt))
        return no_key("the command makes more than a program");
    if (const StringView v = uncached_variable(); !v.empty()) return no_key(std::format("{} is set", v));
    for (const char* in : opt.inputs)
        if (!is_object_path(in)) return no_key(std::format("'{}' is no object", in));
    h.field(FTLC_SRC_DIGEST).field(cwd).field(chosen_libraries()).field(Cuda::asked_libraries);
    if (compiled_missing_ptx)
        for (const char* v : {Cuda::whole_headers, library_gate})
            if (std::getenv(v)) h.field(v);
    for (const Plugin::Plugin* p : Plugin::all()) h.field(p->name);
    add_words(main_argc, main_argv, h);
    if (const char* sde = std::getenv("SOURCE_DATE_EPOCH")) h.field("SOURCE_DATE_EPOCH").field(sde);
    StringSet looked_for;
    for (const Unit& u : units) {
        h.field(serialize_unit(u, true));
        for (const auto* paths : {&u.asked, &u.absent})
            for (const String& path : *paths)
                if (looked_for.insert(path).second)
                    if (const String file = real_path(path.c_str()); !file.empty())
                        h.field(path).field(file);
    }
    add_joined_names(h);
    return h.finish();
}

void make_device_code(const Options& opt, Vec<Unit>& units) {
    using namespace Ftl;
    compile_missing_ptx(opt, units);
    constexpr bool with_ptx = true;
    open_device_files(with_ptx);
    Vec<const Unit*> kernels;
    for (const Unit& u : units)
        if (has_kernels(u)) kernels.push_back(&u);
    if (kernels.empty()) {
        const u32 v = Cuda::arch.ptx_version();
        hand_over(device_pass.ptx, std::format(".version {}.{}\n.target {}\n.address_size 64\n", v / 10, v % 10,
                                               Cuda::target_name()));
        return;
    }
    const auto unusable = std::ranges::find_if(kernels, [&](const Unit* u) { return !has_usable_ptx(opt, *u); });
    if (unusable != kernels.end()) {
        Cuda::explain_link(std::format("compiles the device code of all files again: '{}' has {}", (*unusable)->path,
                                       unusable_ptx(**unusable)));
    } else if (join_ptx(kernels)) {
        if (Track::on())
            for (const Unit* u : kernels)
                for (const String& h : u->headers) Track::read(h.substr(17), read_file(h.c_str() + 17));
        return;
    }
    Cuda::named_by_file.clear();
    const auto other = std::ranges::find_if(kernels, [](const Unit* u) { return made_by_another_version(*u); });
    if (other != kernels.end() && !std::getenv(JoinedPtx::off)) say_made_by_another_version("all files", **other);
    compile_device_beside_host(opt, units);
}
void add_runtime(const Options& opt, Vec<Unit>& units, bool library_functions) {
    Vec<const char*> parts{"runtime.cpp", "tables.cpp", "entry_points.cpp"};
    if (!cuda_image().empty()) parts = {"gate.cpp", "tables.cpp", "entry_points.cpp"};
    if (library_functions) parts.push_back("library_gate.cpp");
    for (const char* name : parts)
        add_own_file(opt, units, name).predefs =
            "#define __CUDACC__ 1\n" + String(cuda_words) + "#define __FTLC_CUDA__ 1\n";
}
int link_cuda(Options& opt, Vec<Unit>& units) {
    using namespace Ftl;
    const bool openmp = uses_openmp(opt, units);
    for (Unit& u : units) define_cuda(opt, u);
    if (openmp) declare_openmp_library(units);
    join_device_options(units);
    check_cuda_version();
    if (Cuda::one_of_several && link_warns() && !std::getenv(Cuda::whole_headers))
        diag_driver_message(
            false, std::format("of the GPUs that the command names, the program is built for {} alone: {}",
                               Cuda::target_name(),
                               Cuda::arch.only ? "it runs on no other"
                                               : "it runs on later ones too, but not on older ones"));
    choose_libraries(units);
    leave_out_unnamed(opt);
    if (opt.cuda_device_only || opt.assembly) {
        Cuda::one_file = opt.inputs.size() == 1;
        Cuda::relocatable = Cuda::separate;
        opt.ptx_file = opt.output_set ? opt.output : source_stem(opt.inputs[0]) + String(opt.ptx_extension);
        if (opt.cuda_device_only && opt.deps) start_dependency_pass(opt, units);
        return compile_device(opt, units);
    }
    if (opt.emit_ir && std::getenv("FTLC_CUDA_DEVICE_IR")) return compile_device(opt, units);
    if (opt.cuda_image) {
        Cuda::start_pass(Cuda::Pass::Host);
        return compile(opt, &units, nullptr);
    }
    const bool gate = names_library(units) || !Cuda::start_over || std::getenv(library_gate);
    if (gate) Cuda::settle_toolkit();
    Cuda::has_curand = std::ranges::any_of(units, [](const Unit& u) { return u.src.contains("curand"); });
    make_device_code(opt, units);
    if (!joined_ptx.parts.empty()) {
        leave_out_bodies(units);
        opt.host_key = host_key(opt, units);
        if (opt.host_key != Hash128{} && !cache_session
            && Backend::exchange_last(opt.output.c_str(), opt.host_key, joined_ptx.parts))
            return 0;
        Cuda::explain_link("compiles the CPU's part, which is new or differs from that of the program that is there");
    }
    Cuda::start_pass(Cuda::Pass::Host);
    Cuda::read_libraries = gate ? read_toolkit : start_over_with_library_gate;
    if (openmp) add_openmp_library(opt, units);
    add_runtime(opt, units, gate && Cuda::from_toolkit);
    return compile(opt, &units, nullptr);
}

String library_archive(const Options& opt, const String& name) {
    for (const String& dir : opt.lib_dirs)
        if (String path = dir + "/" + (name.starts_with(':') ? name.substr(1) : "lib" + name + ".a"); file_exists(path))
            return path;
    return {};
}
int compile_cuda(Options& opt) {
    using namespace Ftl;
    opt.include_dirs.push_back(cuda_dir() + "include");
    Vec<Unit> units;
    Vec<String> dirs;
    for (const String& d : opt.include_dirs) dirs.push_back(canonical_path(d));
    for (usize k = 0; k < opt.inputs.size(); ++k) {
        const char* in = opt.inputs[k];
        if (!is_object_path(in)) units.push_back(unit_from_source(opt, in, &dirs, k)), units.back().fresh = true;
        else read_objects(in, units, !provided_library(in).empty(), opt.whole_input(k));
    }
    for (usize l = 0; l < opt.libs.size(); ++l) {
        const String& name = opt.libs[l].second;
        const String path = library_archive(opt, name);
        const bool provided = runtime_library(name) || cuda_library(name);
        if (!path.empty()) read_objects(path.c_str(), units, provided, opt.whole_lib(l));
        else if (!provided && name != "gomp")
            fatal("-l%s: no lib%s.a in the -L directories (FTLC does not link shared libraries)", name.c_str(),
                  name.c_str());
    }
    for (Unit& u : units)
        if (u.fresh) define_cuda(opt, u);
        else if (cuda_unit(u) && u.libraries_read.empty())
            u.libraries_read = "not known";
    do mark_members(units);
    while (renew_summaries(opt, units));
    drop_members(units);
    for (const Unit& u : units)
        if (!u.object.empty()) check_headers(u);
    silence_objects(units);
    return link_cuda(opt, units);
}
