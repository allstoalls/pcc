// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ftlc_src_digest.h"

constexpr int whole_headers_status = 78;
bool warn_host_variables = false;

void replace_process(Vec<char*>& argv) {
    Ftl::front_end_cache_group(false);
    execv("/proc/self/exe", argv.data());
}
void hand_over(int fd, StringView text) {
    for (usize at = 0; at < text.size();) {
        long n = write(fd, text.data() + at, text.size() - at);
        if (n <= 0) Ftl::fatal("cannot write a temporary file: %s", std::strerror(errno));
        at += static_cast<usize>(n);
    }
}
String handed_over(int fd) {
    String text;
    char buf[65536];
    lseek(fd, 0, SEEK_SET);
    for (long n; (n = read(fd, buf, sizeof buf)) > 0;) text.append(buf, static_cast<usize>(n));
    return text;
}
void hand_over_inputs(const Vec<String>& deps, const StringSet& system, const Unit& names) {
    String text = ".";
    for (const Vec<String>* list : {&deps, &as_const(Ftl::load_deps)})
        for (const String& d : *list) text += (system.contains(d) ? 's' : 'r') + d + '\n';
    lines(names.defs, [&](StringView n) { text.append("d").append(n) += '\n'; });
    lines(names.undefs, [&](StringView n) { text.append("u").append(n) += '\n'; });
    for (const auto& [path, state] : headers_at_first) text += "h" + state + ' ' + path + '\n';
    hand_over(device_pass.inputs, text);
}
void hand_over_warning(const String& warning) { hand_over(device_pass.inputs, "w" + warning + "\n"); }
void take_input(StringView line, Vec<String>& deps, StringSet& system, Unit& names) {
    const char kind = line[0];
    const String text(line.substr(1));
    if (kind == 'd') {
        names.defs += text + '\n';
    } else if (kind == 'u') {
        names.undefs += text + '\n';
    } else if (kind == 'w') {
        Ftl::diag_driver_message(false, text);
    } else if (kind == 'h') {
        const usize space = text.find(' ');
        const String state = text.substr(0, space);
        auto [it, fresh] = headers_at_first.try_emplace(text.substr(space + 1), state);
        if (!fresh && it->second != state) it->second = "changed";
    } else {
        if (kind == 's') system.insert(text);
        if (contains(deps, text)) return;
        deps.push_back(text);
        if (Ftl::Track::on() && file_exists(text)) Ftl::Track::read(text, read_file(text.c_str()));
    }
}

void run_again_with(const char* variable) {
    Ftl::Cuda::explain_link(std::format("starts again with {}", variable));
    setenv(variable, "1", 1);
    Vec<char*> argv(main_argv, main_argv + main_argc);
    argv.push_back(nullptr);
    std::fflush(nullptr);
    replace_process(argv);
}
#include "cuda/driver/libraries.cpp"
#include "cuda/driver/joined_ptx.cpp"

[[noreturn]] void end_with_device_errors(int wait_status) {
    if (WIFEXITED(wait_status) && WEXITSTATUS(wait_status) == whole_headers_status) Ftl::Cuda::start_over();
    const String said = handed_over(device_pass.errors);
    std::fwrite(said.data(), 1, said.size(), stderr);
    if (WIFEXITED(wait_status) && WEXITSTATUS(wait_status) == 1) std::exit(1);
    Ftl::fatal("internal: the device pass failed");
}
void join_device_pass(Vec<String>& deps, StringSet& system, Unit& names) {
    if (device_pass.child <= 0) return;
    int ws = 0;
    const bool failed = waitpid(device_pass.child, &ws, 0) < 0 || !WIFEXITED(ws) || WEXITSTATUS(ws) != 0;
    const String inputs = handed_over(device_pass.inputs);
    static std::deque<String> texts;
    if (!failed && device_object) names.ptx = texts.emplace_back(handed_over(device_pass.ptx));
    const bool left_to_link = device_object && !inputs.empty();
    device_pass.child = failed && !left_to_link ? -1 : 0;
    if (failed && !left_to_link) end_with_device_errors(ws);
    lines(StringView(inputs).substr(1), [&](StringView line) { take_input(line, deps, system, names); });
}
void compile_again_if_headers_changed() {
    static constexpr const char* variable = "FTLC_CUDA_HEADERS_CHANGED";
    const auto changed = std::ranges::find_if(headers_at_first, [](const auto& h) {
        return Ftl::Track::stat_sig(h.first.c_str(), false) != h.second;
    });
    if (changed != headers_at_first.end()) {
        if (Ftl::Cuda::start_over && !std::getenv(variable)) run_again_with(variable);
        Ftl::fatal("'%s' changed while it was compiled: compile again", changed->first.c_str());
    }
    headers_at_first.clear();
}

bool may_have_kernels(const Unit& u) {
    if (cuda_file(u)) return true;
    auto uses = [](StringView text) {
        static constexpr StringView words[] = {"thrust/", "cub/", "mma.h", "__global__"};
        return std::ranges::any_of(words, [&](StringView w) { return text.contains(w); });
    };
    return u.cxx && (uses(u.src) || std::ranges::any_of(u.headers, uses));
}
String kernel_settings() {
    const char* own = std::getenv("FTLC_CUDA_DIR");
    return std::format(FTLC_SRC_DIGEST " {}", own ? own : "");
}
bool has_kernels(const Unit& u) { return may_have_kernels(u) && u.no_kernels != kernel_settings(); }
void note_for_link(Unit& u, const IncludeFiles& inc, const Vec<Ftl::LineMapEntry>* line_map) {
    using namespace Ftl;
    compile_again_if_headers_changed();
    if (Cuda::on()) {
        u.bodies = Cuda::body_texts(u.src, u.shown, line_map);
        u.asked = inc.asked_paths(false), u.absent = inc.asked_paths(true);
        u.libraries_read = Cuda::headers_of_groups(Cuda::groups_read);
    }
    if (Cuda::host_symbols.empty() && !cuda_file(u) && may_have_kernels(u))
        u.no_kernels = kernel_settings();
}

String names_for_link() {
    using namespace Ftl;
    String line = (Cuda::needs_others ? "-" : "+") + Cuda::own_names + " ";
    for (const String& n : Cuda::own_symbols) line += n + " ";
    for (const String& n : Cuda::numbers_asked) line += "?" + n + " ";
    for (const String& n : Cuda::numbers_given) line += "=" + n + " ";
    for (const auto& [number, name] : Cuda::function_numbers) line += std::format("#{} #{:x} ", number, name);
    return line + "\n";
}
int write_ptx(Options& opt, Ftl::IR::Module& mod) {
    using namespace Ftl;
    Vec<Ptx::Text> texts;
    Ptx::use_own_variables(mod);
    if (!opt.emit_ir) texts = Ptx::take_known(mod, opt.opt_level);
    Ptx::optimize_device(mod, opt.opt_level);
    if (warn_host_variables)
        for (const auto& use : mod.host_uses) {
            if (device_pass.inputs >= 0) hand_over_warning(use.warning);
            else diag_driver_message(false, use.warning);
        }
    if (opt.emit_ir) {
        IR::print(mod, stdout);
        return 0;
    }
    texts.insert(texts.begin(), Ptx::generate(mod));
    if (diag_errors()) diag_finish();
    if (device_object) {
        hand_over(device_pass.ptx, names_for_link() + Ptx::to_string(texts));
        return 0;
    }
    String text = Ptx::join(texts);
    if (opt.cuda_binary) text += '\0';
    if (device_pass.ptx >= 0) hand_over(device_pass.ptx, text);
    else if (opt.ptx_file == "-") {
        write_stdout(text);
        if (cache_session) cache_session->storable = false;
    } else {
        write_whole(opt.ptx_file, text);
        if (cache_session) cache_session->wrote('f', opt.ptx_file, std::move(text));
    }
    return 0;
}

#ifdef FTLC_CUDA_PREBUILT
#include "cuda_image.inc"
StringView cuda_image() {
    const char* own = std::getenv("FTLC_CUDA_DIR");
    if ((own && *own) || std::strcmp(cuda_image_digest, FTLC_SRC_DIGEST) != 0) return {};
    return {reinterpret_cast<const char*>(cuda_image_bytes), sizeof cuda_image_bytes};
}
#else
StringView cuda_image() { return {}; }
#endif

void match_host_symbols() {
    using namespace Ftl;
    for (Cuda::HostSymbol& s : Cuda::host_symbols) {
        const auto shared = joined_ptx.file_kernels.find(s.name);
        if (shared != joined_ptx.file_kernels.end() && !shared->second.empty()) s.name = shared->second;
    }
    if (!joined_ptx.renamed.empty()) {
        UnorderedSet<StringView> known;
        for (const Cuda::HostSymbol& s : Cuda::host_symbols) known.insert(s.name);
        for (const String& n : joined_ptx.renamed)
            if (!known.contains(n)) {
                say_compiled_again("all files", std::format("the host code has no '{}'", n));
                run_again_with(JoinedPtx::off);
            }
    }
    if (!joined_ptx.several) return;
    const auto missing = std::ranges::find_if(Cuda::host_symbols, [](const Cuda::HostSymbol& s) {
        return !joined_ptx.names.contains(s.name);
    });
    if (missing == Cuda::host_symbols.end()) return;
    const String& name = missing->name;
    const auto file = std::ranges::find_if(joined_ptx.files, [&](StringView path) {
        return name.ends_with(Cuda::kernel_of_file("", Cuda::file_key(path)));
    });
    say_compiled_again("all files", file == joined_ptx.files.end()
                           ? std::format("no object has '{}'", name)
                           : std::format("'{}' in '{}' differs from that of another file",
                                         name.substr(0, name.rfind("$f")), *file));
    run_again_with(JoinedPtx::off);
}
void write_symbol_table(Ftl::IR::Module& mod, Ftl::IR::Global& table) {
    using namespace Ftl;
    auto word = [&](u64 v) {
        for (int k = 0; k < 8; ++k) table.data.push_back(static_cast<u8>(v >> (8 * k)));
    };
    table.data.clear(), table.relocs.clear();
    for (const Cuda::HostSymbol& s : Cuda::host_symbols) {
        u32 at = static_cast<u32>(table.data.size());
        if (s.var) table.relocs.push_back({at, -1, s.var->id, 0});
        i32 name = static_cast<i32>(mod.strings.size());
        mod.strings.push_back(s.name), mod.string_used.push_back(true);
        table.relocs.push_back({at + 8, name, -1, 0});
        word(static_cast<u64>(s.id)), word(0), word(s.kind), word(s.size);
    }
    for (int k = 0; k < 4; ++k) word(0);
    table.size = static_cast<u32>(table.data.size()), table.zero = false, table.align = 8;
}
void place_cuda_tables(Ftl::IR::Module& mod, Vec<String>& deps, StringSet& system) {
    using namespace Ftl;
    Unit names;
    join_device_pass(deps, system, names);
    compile_again_if_headers_changed();
    static String ptx;
    if (joined_ptx.parts.empty()) ptx = handed_over(device_pass.ptx) + '\0';
    for (StringView part : joined_ptx.parts) ptx += part;
    auto lend = [](IR::Global& g, StringView bytes) {
        g.data.clear(), g.lent = bytes;
        g.size = static_cast<u32>(bytes.size()), g.zero = false;
    };
    IR::Global *text = nullptr, *table = nullptr;
    for (IR::Global& g : mod.globals) {
        if (g.name == "__ftl_cuda_ptx") text = &g;
        if (g.name == "__ftl_cuda_symbols") table = &g;
        if (g.name == "__ftl_cuda_image") lend(g, cuda_image()), g.align = 16;
        if (g.name == "__ftl_cuda_libraries") {
            const String option = nvrtc_libraries_option() + '\0';
            g.data.assign(option.begin(), option.end());
            g.size = static_cast<u32>(option.size()), g.zero = false;
        }
    }
    if (!text || !table) return;
    match_host_symbols();
    lend(*text, ptx), text->last = true;
    write_symbol_table(mod, *table);
}
