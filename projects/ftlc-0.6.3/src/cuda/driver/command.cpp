// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace {

Vec<String> words_of(StringView text) {
    Vec<String> words;
    String w;
    bool in_word = false;
    char quote = 0;
    for (usize k = 0; k < text.size(); ++k) {
        char c = text[k];
        if (c == '\\' && k + 1 < text.size()) {
            w += text[++k], in_word = true;
        } else if (quote) {
            if (c == quote) quote = 0;
            else w += c;
        } else if (c == '\'' || c == '"') {
            quote = c, in_word = true;
        } else if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v') {
            if (in_word) words.push_back(std::move(w)), w.clear(), in_word = false;
        } else {
            w += c, in_word = true;
        }
    }
    if (in_word) words.push_back(std::move(w));
    return words;
}

Vec<String> nvcc_words(const char* file, Vec<String> words) {
    Vec<char*> arguments{const_cast<char*>(file)};
    for (String& word : words) arguments.push_back(word.data());
    std::deque<String> kept;
    const auto files = Ftl::Nvcc::name_response_files(static_cast<int>(arguments.size()), arguments.data(), kept, takes_value);
    return {files.begin() + 1, files.end()};
}

Vec<char*> add_nvcc_environment(int argc, char** argv, std::deque<String>& kept) {
    Vec<char*> words(argv, argv + argc);
    const char *before = std::getenv("NVCC_PREPEND_FLAGS"), *after = std::getenv("NVCC_APPEND_FLAGS");
    if ((!before && !after) || argc < 2 || !Ftl::Nvcc::nvcc_command(argc, argv)) return words;
    const bool runs = std::strcmp(argv[1], "run") == 0;
    const int first = runs ? 2 : 1;
    words.resize(static_cast<usize>(first));
    auto add = [&](const char* flags) {
        for (String& w : words_of(flags ? flags : "")) words.push_back(kept.emplace_back(std::move(w)).data());
    };
    add(before);
    if (runs) add(after);
    words.insert(words.end(), argv + first, argv + argc);
    if (!runs) add(after);
    return words;
}

void record_other_gpus(int argc, char** argv) {
    constexpr const char* gpus[] = {
        "-arch=sm_75", "-arch=sm_80", "-arch=sm_86", "-arch=sm_89", "-arch=sm_90", "-arch=sm_120",
    };
    for (const char* gpu : gpus) {
        if (const pid_t child = fork(); child > 0) {
            waitpid(child, nullptr, 0);
            continue;
        }
        Vec<char*> words(argv, argv + argc);
        words.insert(words.end(), {const_cast<char*>("--cuda-device-only"), const_cast<char*>(gpu), nullptr});
        execv("/proc/self/exe", words.data());
        _exit(1);
    }
}

bool same_regular_file(const char* a, const char* b) {
    struct stat of_a{}, of_b{};
    return !stat(a, &of_a) && S_ISREG(of_a.st_mode) && !stat(b, &of_b) && of_a.st_dev == of_b.st_dev
        && of_a.st_ino == of_b.st_ino;
}

String dependency_output(const Options& opt, const String& output) {
    if (!opt.output_set && opt.cuda && opt.inputs.size() == 1 && cuda_input(opt, opt.inputs[0]))
        return source_stem(opt.inputs[0]) + ".o";
    return output;
}

void add_file_key(const String& path) {
    using namespace Ftl;
    u32 key = Cuda::file_key(path);
    while (Cuda::on() && std::ranges::contains(Cuda::file_keys, key)) ++key;
    Cuda::file_keys.push_back(key);
}

void take_nvcc_words(int& argc, char**& argv) {
    static std::deque<String> kept;
    Vec<char*> words = add_nvcc_environment(argc, argv, kept);
    words = Ftl::Nvcc::name_response_files(static_cast<int>(words.size()), words.data(), kept, takes_value);
    std::tie(argc, argv) = expand_response_files(static_cast<int>(words.size()), words.data());
    static Vec<char*> args = Ftl::Nvcc::translate(argc, argv, kept, takes_value);
    argc = static_cast<int>(args.size());
    args.push_back(nullptr), argv = args.data();
}

void record_gpus(const Options& opt, int argc, char** argv) {
    const char* record = std::getenv("FTLC_RTMEMO_RECORD");
    if (!record || !*record) return;
    Ftl::set_jobs(1);
    if (!Ftl::Cuda::arch_given && opt.opt_level > 0 && std::ranges::any_of(opt.inputs, is_cuda_path))
        record_other_gpus(argc, argv);
}

void add_libraries(Ftl::Hasher& h) {
    if (Ftl::Cuda::asked_libraries.empty()) choose_libraries(), h.field(chosen_libraries());
}

void check_dependency_file(const Options& opt, const char* object, const String& to) {
    if (to == "-" || !opt.cuda || opt.deps_only) return;
    const char* output = object ? object : opt.cuda_device_only ? opt.ptx_file.c_str() : opt.output.c_str();
    if (same_regular_file(output, to.c_str()))
        Ftl::fatal("dependency file '%s' would overwrite the compiler output", to.c_str());
}

int finish_device_pass(Options& opt, Ftl::IR::Module& mod, auto&& write_deps, const Vec<String>& deps) {
    const int status = write_ptx(opt, mod);
    if (opt.deps && opt.cuda_device_only && !status) {
        const String named = dependency_output(opt, opt.ptx_file);
        const String target = opt.dep_target.empty() ? make_quote(named) : opt.dep_target;
        write_deps(target + ": " + make_quote(opt.inputs[0]), deps, named);
    }
    return status;
}
void finish_host_pass(const Options& opt, Ftl::IR::Module& mod, Vec<String>& deps, StringSet& system_deps, bool plugins) {
    place_cuda_tables(mod, deps, system_deps);
    if (!plugins && !Ftl::Track::other_inputs) mod.key = opt.host_key;
    else if (opt.host_key != Ftl::Hash128{})
        Ftl::Cuda::explain_link("the program does not keep the CPU's part: a plugin or a file's time is part of it");
}

bool summarize_device_pass(const Ftl::Program& prog, bool cxx, const Vec<String>& deps, const StringSet& system) {
    Unit names;
    if (device_object) link_summary(prog, cxx, names);
    hand_over_inputs(deps, system, names);
    if (device_object) Ftl::Cuda::left_out = false;
    return device_object && Ftl::Cuda::separate;
}

}
