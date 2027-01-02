// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/containers.h"

namespace Ftl::Nvcc {

enum class Do : u8 { Drop, Rename, Join, Boolean, Count, List, Host, Assembler, Gencode, Code, Flag, Refuse, Note };
struct Option {
    StringView name, other;
    bool value;
    Do what;
    StringView to = {};
};
constexpr Option options[] = {
    {"compiler-options", "Xcompiler", true, Do::Host},
    {"ptxas-options", "Xptxas", true, Do::Assembler},
    {"nvlink-options", "Xnvlink", true, Do::Note, "FTLC links device code without nvlink"},
    {"cudafe-options", "Xcudafe", true, Do::Drop},
    {"fatbinary-options", "Xfatbin", true, Do::Note, "FTLC does not run fatbinary"},
    {"archive-options", "Xarchive", true, Do::Note, "FTLC writes archives itself"},
    {"linker-options", "Xlinker", true, Do::Join, "-Wl,"},
    {"generate-code", "gencode", true, Do::Gencode},
    {"gpu-architecture", "arch", true, Do::Join, "-arch="},
    {"gpu-code", "code", true, Do::Code},
    {"compiler-bindir", "ccbin", true, Do::Drop},
    {"archiver-binary", "arbin", true, Do::Drop},
    {"machine", "m", true, Do::Join, "-m"},
    {"m64", "", false, Do::Drop},
    {"threads", "t", true, Do::Count},
    {"split-compile", "split-compile", true, Do::Count},
    {"split-compile-extended", "split-compile-extended", true, Do::Count},
    {"maxrregcount", "maxrregcount", true, Do::Join, "-maxrregcount="},
    {"relocatable-device-code", "rdc", true, Do::Boolean, "-rdc="},
    {"prec-div", "prec-div", true, Do::Boolean, "-prec-div="},
    {"prec-sqrt", "prec-sqrt", true, Do::Boolean, "-prec-sqrt="},
    {"ftz", "ftz", true, Do::Boolean, "-ftz="},
    {"fmad", "fmad", true, Do::Boolean, "-fmad="},
    {"diag-suppress", "diag-suppress", true, Do::Drop},
    {"diag_suppress", "diag_suppress", true, Do::Drop},
    {"diag-warning", "diag-warn", true, Do::Drop},
    {"diag_warning", "diag_warn", true, Do::Drop},
    {"diag-error", "diag-error", true, Do::Drop},
    {"diag_error", "diag_error", true, Do::Drop},
    {"optimization-info", "opt-info", true, Do::Drop},
    {"dopt", "dopt", true, Do::Drop},
    {"ofast-compile", "Ofc", true, Do::Drop},
    {"compress-mode", "compress-mode", true, Do::Drop},
    {"keep-dir", "keep-dir", true, Do::Drop},
    {"libdevice-directory", "ldir", true, Do::Drop},
    {"target-directory", "target-dir", true, Do::Drop},
    {"cudart", "cudart", true, Do::Note, "FTLC links its own runtime into the program"},
    {"cudadevrt", "cudadevrt", true, Do::Drop},
    {"dont-use-profile", "noprof", false, Do::Drop},
    {"use-local-env", "use-local-env", false, Do::Drop},
    {"input-drive-prefix", "idp", true, Do::Drop},
    {"dependency-drive-prefix", "ddp", true, Do::Drop},
    {"drive-prefix", "dp", true, Do::Drop},
    {"objdir-as-tempdir", "objtemp", false, Do::Drop},
    {"entries", "e", true, Do::Refuse, "FTLC does not select individual kernel entries"},
    {"jump-table-density", "jtd", true, Do::Drop},
    {"brief-diagnostics", "brief-diag", true, Do::Boolean},
    {"device-entity-has-hidden-visibility", "device-entity-has-hidden-visibility", true, Do::Boolean},
    {"ftemplate-depth", "ftemplate-depth", true, Do::Drop},
    {"ftemplate-backtrace-limit", "ftemplate-backtrace-limit", true, Do::Drop},
    {"extra-device-vectorization", "extra-device-vectorization", false, Do::Drop},
    {"source-in-ptx", "src-in-ptx", false, Do::Note, "FTLC writes no source lines into PTX"},
    {"extensible-whole-program", "ewp", false, Do::Drop},
    {"relocatable-ptx", "reloc-ptx", false, Do::Drop},
    {"dlink-time-opt", "dlto", false, Do::Drop},
    {"lto", "lto", false, Do::Drop},
    {"gen-opt-lto", "gen-opt-lto", false, Do::Drop},
    {"augment-host-linker-script", "aug-hls", false, Do::Drop},
    {"host-linker-script", "hls", true, Do::Refuse, "FTLC does not generate or use host linker scripts"},
    {"qpp-config", "qpp-config", true, Do::Refuse, "FTLC does not use the QNX host compiler"},
    {"frandom-seed", "frandom-seed", true, Do::Drop},
    {"force-cl-env-setup", "force-cl-env-setup", false, Do::Drop},
    {"ptx-version", "ptx-version", true, Do::Drop},
    {"optimize", "", true, Do::Join, "-O"},
    {"std", "std", true, Do::Join, "-std="},
    {"define-macro", "", true, Do::List, "-D"},
    {"undefine-macro", "", true, Do::List, "-U"},
    {"include-path", "", true, Do::List, "-I"},
    {"system-include", "", true, Do::List, "-isystem"},
    {"pre-include", "", true, Do::List, "-include"},
    {"library", "", true, Do::List, "-l"},
    {"library-path", "", true, Do::List, "-L"},
    {"output-file", "", true, Do::Join, "-o"},
    {"output-directory", "odir", true, Do::Join, "--output-directory="},
    {"generate-dependencies", "", false, Do::Rename, "-M"},
    {"generate-nonsystem-dependencies", "", false, Do::Rename, "-MM"},
    {"generate-dependencies-with-compile", "", false, Do::Rename, "-MD"},
    {"generate-nonsystem-dependencies-with-compile", "", false, Do::Rename, "-MMD"},
    {"generate-dependency-targets", "", false, Do::Rename, "-MP"},
    {"dependency-output", "", true, Do::Join, "-MF"},
    {"dependency-target-name", "", true, Do::Join, "-MT"},
    {"default-stream", "default-stream", true, Do::Join, "--default-stream="},
    {"x", "", true, Do::Join, "-x"},
    {"compile", "", false, Do::Rename, "-c"},
    {"device-c", "", false, Do::Rename, "-dc"},
    {"device-w", "dw", false, Do::Rename, "-dw"},
    {"link", "link", false, Do::Drop},
    {"lib", "lib", false, Do::Rename, "--archive"},
    {"device-link", "dlink", false, Do::Flag},
    {"fatbin", "", false, Do::Rename, "-fatbin"},
    {"cubin", "", false, Do::Rename, "-cubin"},
    {"cuda", "cuda", false, Do::Refuse, "FTLC has no intermediate C++ code: '-E' writes the preprocessed source"},
    {"optix-ir", "optix-ir", false, Do::Refuse, "FTLC does not write OptiX IR: '-ptx' writes PTX"},
    {"ltoir", "ltoir", false, Do::Refuse, "FTLC does not write LTO IR: '-ptx' writes PTX"},
    {"compile-as-tools-patch", "astoolspatch", false, Do::Refuse, "FTLC does not compile patches for CUDA's tools"},
    {"run", "run", false, Do::Refuse, "'ftlc run FILE ARGUMENTS' compiles and runs a program"},
    {"dryrun", "dryrun", false, Do::Refuse, "FTLC compiles in one process: there are no commands to list"},
    {"clean-targets", "clean", false, Do::Refuse, "FTLC does not delete its output"},
    {"host-relocatable-link", "r", false, Do::Refuse,
     "FTLC does not join objects into one: 'ftlc -lib' makes an archive"},
    {"device-debug", "G", false, Do::Rename, "-D__CUDACC_DEBUG__"},
    {"restrict", "restrict", false, Do::Rename, "-restrict"},
    {"preprocess", "", false, Do::Rename, "-E"},
    {"debug", "", false, Do::Rename, "-g"},
    {"generate-line-info", "lineinfo", false, Do::Drop},
    {"disable-warnings", "", false, Do::Rename, "-w"},
    {"extended-lambda", "extended-lambda", false, Do::Rename, "-extended-lambda"},
    {"expt-extended-lambda", "expt-extended-lambda", false, Do::Rename, "-extended-lambda"},
    {"expt-relaxed-constexpr", "expt-relaxed-constexpr", false, Do::Rename, "-expt-relaxed-constexpr"},
    {"relocatable-device-code", "fgpu-rdc", false, Do::Rename, "-rdc=true"},
    {"verbose", "", false, Do::Drop},
    {"resource-usage", "res-usage", false, Do::Drop},
    {"display-error-number", "err-no", false, Do::Drop},
    {"no-display-error-number", "no-err-no", false, Do::Drop},
    {"no-align-double", "", false, Do::Drop},
    {"no-compress", "no-compress", false, Do::Drop},
    {"no-device-link", "nodlink", false, Do::Drop},
    {"no-host-device-initializer-list", "nohdinitlist", false, Do::Drop},
    {"no-host-device-move-forward", "nohdmoveforward", false, Do::Drop},
    {"no-exceptions", "noeh", false, Do::Rename, "-fno-exceptions"},
    {"allow-unsupported-compiler", "allow-unsupported-compiler", false, Do::Drop},
    {"forward-unknown-to-host-compiler", "forward-unknown-to-host-compiler", false, Do::Drop},
    {"forward-unknown-opts", "forward-unknown-opts", false, Do::Drop},
    {"forward-unknown-to-host-linker", "forward-unknown-to-host-linker", false, Do::Drop},
    {"forward-slash-prefix-opts", "forward-slash-prefix-opts", false, Do::Drop},
    {"minimal", "minimal", false, Do::Drop},
    {"fdevice-time-trace", "fdevice-time-trace", true, Do::Drop},
    {"fdevice-syntax-only", "fdevice-syntax-only", false, Do::Drop},
    {"list-gpu-code", "code-ls", false, Do::Rename, "--list-gpu-code"},
    {"list-gpu-arch", "arch-ls", false, Do::Rename, "--list-gpu-arch"},
    {"keep-device-functions", "keep-device-functions", false, Do::Note,
     "FTLC leaves out device functions that nothing calls"},
    {"device-stack-protector", "device-stack-protector", true, Do::Boolean},
    {"profile", "", false, Do::Rename, "-pg"},
    {"shared", "", false, Do::Rename, "-shared"},
    {"Wreorder", "Wreorder", false, Do::Drop},
    {"Wdefault-stream-launch", "Wdefault-stream-launch", false, Do::Drop},
    {"Wmissing-launch-bounds", "Wmissing-launch-bounds", false, Do::Drop},
    {"Wext-lambda-captures-this", "Wext-lambda-captures-this", false, Do::Drop},
    {"Wno-deprecated-gpu-targets", "Wno-deprecated-gpu-targets", false, Do::Drop},
    {"Wno-deprecated-declarations", "", false, Do::Rename, "-Wno-deprecated-declarations"},
    {"save-temps", "", false, Do::Rename, "-keep"},
    {"keep", "keep", false, Do::Rename, "-keep"},
    {"static-global-template-stub", "static-global-template-stub", true, Do::Boolean},
    {"cuda-allow-unsupported", "", false, Do::Drop},
};

inline constexpr StringView digits = "0123456789";
inline bool is_number(StringView s) { return !s.empty() && s.find_first_not_of(digits) == StringView::npos; }

inline bool leaves_results_alone(StringView word) {
    const usize dashes = word.find_first_not_of('-');
    if (!dashes) return true;
    if (dashes == StringView::npos) return false;
    word = word.substr(dashes, word.find('=') - dashes);
    if (word.size() == 2 && word[0] == 'O' && word[1] >= '0' && word[1] <= '4') return true;
    for (StringView prefix : {"suppress-", "warn", "Wno-"})
        if (word.starts_with(prefix)) return true;
    for (StringView name :
         {"v", "verbose", "w", "disable-warnings", "Werror", "opt-level", "abi", "dlcm", "def-load-cache", "dscm",
          "def-store-cache", "g", "debug", "lineinfo", "generate-line-info", "allow-expensive-optimizations",
          "override-directive-values", "register-usage-level"})
        if (word == name) return true;
    return false;
}
inline bool changes_the_link(StringView flag) {
    for (StringView option : {"-r", "--relocatable", "-e", "-b"})
        if (flag == option) return true;
    for (StringView prefix : {"-T", "--script", "--entry", "--defsym", "--wrap", "--format", "--section-start"})
        if (flag.starts_with(prefix)) return true;
    return false;
}
inline bool only_for_gcc(StringView option) {
    for (StringView prefix : {"-Wl,", "-Wp,", "-Werror"})
        if (option.starts_with(prefix)) return false;
    for (StringView prefix : {"-W", "-M", "-B", "-Q", "-pedantic", "-fpermissive", "-fabi-version=",
                              "-fbracket-depth=", "-mcmodel=", "-mcpu=", "-save-temps", "-specs=",
                              "--gcc-toolchain=", "-print-", "--param", "-falign-", "-ftree-vectorizer-verbose=",
                              "-ftime-report"})
        if (option.starts_with(prefix)) return true;
    for (StringView flag : {"-c", "-v", "-time", "-H", "-E", "-S", "-P", "-dM", "-rdynamic", "-Xassembler", "--pipe",
                            "--verbose", "-no-canonical-prefixes", "-no-integrated-cpp", "-pass-exit-codes",
                            "-static-libgcc", "-static-libstdc++", "-shared-libgcc"})
        if (option == flag) return true;
    return false;
}

struct LongName { StringView name, option; };
inline constexpr LongName long_names[] = {
    {"--ansi", "-ansi"}, {"--assert", "-A"}, {"--comments", "-C"}, {"--comments-in-macros", "-CC"},
    {"--coverage", "-coverage"}, {"--debug", "-g"}, {"--define-macro", "-D"}, {"--dump", "-d"},
    {"--dumpbase", "-dumpbase"}, {"--dumpbase-ext", "-dumpbase-ext"}, {"--dumpdir", "-dumpdir"},
    {"--extra-warnings", "-Wextra"}, {"--imacros", "-imacros"}, {"--include", "-include"},
    {"--include-directory", "-I"}, {"--include-directory-after", "-idirafter"},
    {"--include-prefix", "-iprefix"}, {"--language", "-x"}, {"--no-line-commands", "-P"},
    {"--no-warnings", "-w"}, {"--optimize", "-O"}, {"--pedantic", "-pedantic"}, {"--preprocess", "-E"},
    {"--profile", "-p"}, {"--sysroot", "-isysroot"}, {"--trace-includes", "-H"},
    {"--traditional-cpp", "-traditional-cpp"}, {"--trigraphs", "-trigraphs"}, {"--undefine-macro", "-U"},
    {"--warn-all", "-Wall"}, {"--write-dependencies", "-MD"}, {"--write-user-dependencies", "-MMD"},
};
inline constexpr StringView idle_with_value[] = {
    "-A", "-F", "-aux-info", "-dumpbase", "-dumpbase-ext", "-dumpdir", "-imultilib", "-iprefix",
};
inline constexpr StringView idle[] = {
    "-C", "-CC", "-Hd", "-Hf", "-Xf", "-coverage", "-fpch-deps", "-p", "-pg", "-remap", "-isysroot/",
};
inline bool without_effect(StringView option) {
    return std::ranges::find(idle, option) != std::end(idle) || (option.size() == 3 && option.starts_with("-d"))
        || std::ranges::any_of(idle_with_value, [&](StringView o) { return option.starts_with(o); })
        || option.starts_with("-J") || option.starts_with("-iplugindir=");
}

inline bool stands_first(StringView option) {
    for (StringView first : {"-D", "-U", "-I", "-isystem", "-iquote", "-idirafter", "-include"})
        if (option.starts_with(first)) return true;
    return false;
}
inline StringView language_of(StringView file) {
    if (file.ends_with(".c")) return "c";
    for (StringView e : {".cu", ".cup", ".cc", ".cpp", ".cxx", ".c++", ".C"})
        if (file.ends_with(e)) return "c++";
    return "";
}

inline bool nvcc_command(int argc, char** argv) {
    bool other_source = false;
    for (int i = 1; i < argc; ++i) {
        const StringView a = argv[i];
        if (a == "cu" || a == "cuda" || a == "-xcu" || a == "-xcuda" || a == "-x=cu" || a == "-x=cuda"
            || a.ends_with(".cu") || a.ends_with(".cup"))
            return true;
        for (StringView e : {".c", ".cc", ".cpp", ".cxx", ".c++", ".C", ".s", ".S"}) other_source |= a.ends_with(e);
        other_source |= a == "-";
    }
    return !other_source;
}
inline Vec<String> list_values(StringView list, bool split_spaces = false) {
    Vec<String> all{""};
    bool quoted = false;
    for (usize k = 0; k < list.size(); ++k) {
        if (list[k] == '\\' && k + 1 < list.size()
            && (list[k + 1] == ',' || list[k + 1] == '"' || list[k + 1] == '\\'))
            all.back() += list[++k];
        else if (!quoted && (list[k] == ',' || (split_spaces && (list[k] == ' ' || list[k] == '\t'))))
            all.emplace_back();
        else all.back() += list[k], quoted ^= list[k] == '"';
    }
    return all;
}

inline bool warning_kinds(StringView list) {
    return std::ranges::all_of(split(list, ','), [](StringView k) {
        return k == "all-warnings" || k == "cross-execution-space-call" || k == "reorder"
            || k == "default-stream-launch" || k == "ext-lambda-captures-this" || k == "deprecated-declarations";
    });
}
inline int program_words(int argc, char** argv, bool takes_value(StringView)) {
    bool runs = false;
    for (int i = 1; i < argc; ++i) {
        const StringView a = argv[i], next = i + 1 < argc ? argv[i + 1] : "";
        if (a == "--") return i;
        if ((i == 1 && a == "run") || a == "--diff-opt") runs = true;
        else if (a.size() > 1 && a[0] == '-') {
            const bool two = a.starts_with("--");
            const StringView name = a.substr(two ? 2 : 1);
            i += takes_value(a) || a == "--options-file" || a == "-optf"
                || ((a == "-Werror" || a == "--Werror") && !next.empty() && warning_kinds(next))
                || (a == "-O" && is_number(next))
                || std::ranges::any_of(options, [&](const Option& o) {
                       return o.value && ((two && name == o.name) || (!o.other.empty() && name == o.other));
                   });
        } else if (runs && !a.starts_with('@')) return i;
    }
    return argc;
}
inline Vec<char*> name_response_files(int argc, char** argv, std::deque<String>& kept, bool takes_value(StringView)) {
    Vec<char*> out;
    const int program = program_words(argc, argv, takes_value);
    for (int i = 0; i < argc; ++i) {
        if (i == program) {
            out.insert(out.end(), argv + i, argv + argc);
            break;
        }
        const StringView a = argv[i], name = a.substr(0, a.find('='));
        const bool joined = name.size() < a.size();
        if (name != "--options-file" && name != "-optf") {
            out.push_back(argv[i]);
            continue;
        }
        if (!joined && i + 1 >= argc) fatal("'%s': missing file name", argv[i]);
        for (const String& file : list_values(joined ? a.substr(name.size() + 1) : StringView(argv[++i]))) {
            if (file.empty()) fatal("'%s': missing file name", String(name).c_str());
            out.push_back(kept.emplace_back("@" + file).data());
        }
    }
    return out;
}

inline constexpr int older_architectures[] = {50, 52, 53, 60, 61, 62};
inline constexpr int architectures[] = {70, 72, 75, 80, 86, 87, 89, 90, 100, 101, 103, 120, 121};

inline constexpr StringView compute_prefix = "compute_", sm_prefix = "sm_";

inline int architecture_number(StringView name) {
    if (name.starts_with(compute_prefix)) name.remove_prefix(compute_prefix.size());
    else if (name.starts_with(sm_prefix)) name.remove_prefix(sm_prefix.size());
    else return 0;
    const bool specific = name.ends_with('a'), family = name.ends_with('f');
    if (specific || family) name.remove_suffix(1);
    if (name.size() < 2 || name.size() > 3 || name.front() == '0' || !is_number(name)) return 0;
    const int number = std::atoi(String(name).c_str());
    if ((specific && number < 90) || (family && number < 100)) return 0;
    using std::ranges::contains;
    return contains(older_architectures, number) || contains(architectures, number) ? number : 0;
}

inline int check_codes(StringView architecture, StringView codes) {
    const int number = architecture_number(architecture);
    if (!number || !architecture.starts_with(compute_prefix))
        fatal("expected a virtual architecture such as compute_90, got '%s'", String(architecture).c_str());
    if (codes.empty() || codes.ends_with(',')) fatal("missing GPU code for '%s'", String(architecture).c_str());
    if (codes.starts_with(',') || codes.contains(",,")) fatal("empty GPU code in '%s'", String(codes).c_str());
    for (StringView code : split(codes, ',')) {
        const bool link_time = code.starts_with("lto_");
        const int target = architecture_number(link_time ? "sm_" + String(code.substr(4)) : String(code));
        if (target < number || (code.starts_with("compute_") && code != architecture)
            || (architecture.ends_with('a') && !code.ends_with(architecture.substr(compute_prefix.size()))))
            fatal("unsupported GPU code '%s' for '%s'", String(code).c_str(), String(architecture).c_str());
    }
    return number;
}

struct Translation {
    int argc, next = 0;
    char** argv;
    std::deque<String>& kept;
    bool (*takes_value)(StringView);
    Vec<char*> out = {};
    Vec<char*> first = {};
    usize words_end = 0;
    bool ptx = false, device_link = false;
    bool register_count = false;
    const bool lists = nvcc_command(argc, argv);

    void put(String s) { out.push_back(kept.emplace_back(std::move(s)).data()); }
    [[nodiscard]] bool has_next() const { return next + 1 < argc; }

    struct Host {
        String word;
        bool needs_argument = false, argument_dropped = false;
        String first_half;
        String language;
    } host;

    struct Targets {
        String only, named;
        String arch;
        Vec<String> codes;
        int lowest = 0;
        bool several = false, generated = false;
    } targets;

    void warnings_as_errors(StringView a) {
        const bool joined = a.contains('=');
        const StringView kinds = joined ? a.substr(a.find('=') + 1) : has_next() ? StringView(argv[next + 1]) : "";
        if (!kinds.empty() && warning_kinds(kinds)) {
            next += !joined;
            for (StringView kind : split(kinds, ','))
                if (kind == "all-warnings") put("-Werror");
                else if (kind == "reorder" || kind == "deprecated-declarations") put("-Werror=" + String(kind));
        } else if (a.starts_with("--")) put("-" + String(a.substr(2)));
        else out.push_back(argv[next]);
    }

    bool short_list(StringView a) {
        static constexpr StringView names[] = {"-D", "-U", "-I", "-L", "-isystem", "-include"};
        const auto* name = std::ranges::find_if(names, [&](StringView n) { return a.starts_with(n); });
        if (name == std::end(names)) return false;
        const bool joined = a.size() > name->size();
        if (!joined && !has_next()) return false;
        StringView values = joined ? a.substr(name->size()) : StringView(argv[++next]);
        if (joined && values[0] == '=') values.remove_prefix(1);
        for (const String& v : list_values(values)) put(String(*name)), put(v);
        return true;
    }
    bool libraries(StringView a) {
        if (!a.starts_with("-l") || (a.size() == 2 && !has_next())) return false;
        StringView names = a.size() > 2 ? a.substr(2) : StringView(argv[++next]);
        if (a.starts_with("-l=")) names.remove_prefix(1);
        for (const String& library : list_values(names)) {
            if (library.empty()) fatal("'-l': missing library name");
            put("-l" + library);
        }
        return true;
    }

    void assembler_options(StringView list) {
        for (const String& word : list_values(list, true)) {
            if (word.empty()) continue;
            if (register_count) {
                put("-maxrregcount=" + word);
                register_count = false;
            } else if (word == "-maxrregcount" || word == "--maxrregcount") register_count = true;
            else if (word.starts_with("-maxrregcount=") || word.starts_with("--maxrregcount="))
                put(word.substr(word.starts_with("--") ? 1 : 0));
            else if (!leaves_results_alone(word)) fatal("'-Xptxas': FTLC does not support '%s'", word.c_str());
        }
    }

    void host_options(StringView list) {
        Vec<String> words;
        for (const String& word : list_values(list, true)) {
            const usize equals = word.find('=');
            const auto* known = std::ranges::find(long_names, StringView(word).substr(0, equals), &LongName::name);
            const String value = equals == String::npos ? String() : word.substr(equals + 1);
            if (host.needs_argument || known == std::end(long_names)) words.push_back(word);
            else if (known->option == "-include" && equals != String::npos)
                words.insert(words.end(), {"-include", value});
            else words.push_back(String(known->option) + value);
        }
        for (const String& word : words) host_option(word);
    }
    void host_option(const String& word) {
        StringView part = word;
        if (part.size() >= 2 && part.front() == '"' && part.back() == '"') part = part.substr(1, part.size() - 2);
        if (part.empty()) return;
        auto is_one_of = [&](std::initializer_list<StringView> names) { return std::ranges::contains(names, part); };
        String joined;
        if (!host.first_half.empty()) {
            joined = std::exchange(host.first_half, "") + String(part);
            part = joined;
        } else if (!host.needs_argument && !host.argument_dropped) {
            const bool for_linker = is_one_of({"-u", "-z"});
            if (for_linker || is_one_of({"-x", "-isysroot"}) || std::ranges::contains(idle_with_value, part)) {
                host.first_half = for_linker ? "-Wl," + String(part) + "," : String(part);
                return;
            }
        }
        if (host.needs_argument) {
            (stands_first(host.word) ? first : out).push_back(kept.emplace_back(part).data());
            host.word = part;
            host.needs_argument = host.argument_dropped = false;
            return;
        }
        if (without_effect(part)) {
            const bool profile = is_one_of({"-p", "-pg", "-coverage"});
            const char* because = profile ? ": no profile is written" : "";
            put("-no-effect=-Xcompiler " + String(part) + " has no effect" + because);
            return;
        }
        if (part.starts_with("-x")) {
            host.language = part.substr(2);
            return;
        }
        const bool is_option = part[0] == '-';
        const bool dropped = only_for_gcc(part)
            || (host.argument_dropped && (!is_option || host.word == "-Xassembler"));
        if (!dropped) {
            if (!is_option || changes_the_link(part))
                fatal("-Xcompiler: unsupported host option '%s'",
                      (is_option || host.word.empty() ? word : host.word + " " + word).c_str());
            (stands_first(part) ? first : out).push_back(kept.emplace_back(part).data());
        }
        host.word = part;
        host.argument_dropped = is_one_of({"--param", "-Xassembler", "-MF", "-MT", "-MQ", "-B"});
        host.needs_argument = !dropped
            && is_one_of({"-D", "-U", "-I", "-isystem", "-iquote", "-idirafter", "-include", "-L", "-l"});
    }
    void check_host_language() {
        if (host.language.empty()) return;
        StringView given;
        for (usize i = 1; i < (words_end ? words_end : out.size()); ++i) {
            const StringView a = out[i];
            if (a.starts_with("-x")) {
                given = a.size() > 2 ? a.substr(2) : i + 1 < out.size() ? StringView(out[++i]) : StringView();
            } else if (takes_value(a)) {
                ++i;
            } else if (!a.starts_with('-')) {
                const StringView language = given.empty() || given == "none" ? language_of(a)
                    : given.starts_with("cu")                                ? "c++"
                                                                             : given;
                if (!language.empty() && language != host.language)
                    fatal("-Xcompiler: unsupported host option '-x %s' for '%s'", host.language.c_str(), out[i]);
            }
        }
    }

    void generate_code(String value) {
        std::erase(value, ' ');
        const StringView specification = value;
        const bool reversed = specification.starts_with("code=");
        const usize separator = specification.find(reversed ? ",arch=" : ",code=");
        if ((!reversed && !specification.starts_with("arch=")) || separator == StringView::npos)
            fatal("'-gencode %s': expected arch=compute_N,code=sm_N", value.c_str());
        StringView architecture = specification.substr(5, separator - 5);
        StringView codes = specification.substr(separator + 6);
        if (reversed) std::swap(architecture, codes);
        const auto unwrap = [](StringView& list, char open, char close) {
            if (list.size() < 2 || list.front() != open || list.back() != close) return false;
            list = list.substr(1, list.size() - 2);
            return true;
        };
        unwrap(architecture, '"', '"');
        if (!unwrap(codes, '[', ']') && !unwrap(codes, '"', '"') && codes.contains(','))
            fatal("'-gencode %s': put multiple codes in brackets or double quotes", value.c_str());
        const int number = check_codes(architecture, codes);
        const StringView name = architecture.substr(compute_prefix.size());
        targets.generated = true;
        targets.named += "sm_" + String(name) + ",";
        if (number < architectures[0]) return;
        if (!targets.lowest || number < targets.lowest) targets.lowest = number;
        if (targets.only.empty()) targets.only = name;
        else if (targets.only != name) targets.several = true;
    }

    void apply(const Option& option, StringView a, const String& value) {
        switch (option.what) {
            case Do::Drop:
                if (option.name == "cudadevrt" && value != "none" && value != "static")
                    fatal("'%s': expected none or static", String(a).c_str());
                break;
            case Do::Flag: device_link = true; break;
            case Do::Rename: put(String(option.to)); break;
            case Do::Count:
                if (!is_number(value)) fatal("'%s': expected a non-negative integer", String(a).c_str());
                break;
            case Do::Boolean:
                if (value != "true" && value != "false") fatal("'%s': expected true or false", String(a).c_str());
                if (option.to.empty()) {
                    if (value == "true" && option.name == "device-stack-protector")
                        fatal("'%s': FTLC cannot enable --%s", String(a).c_str(), String(option.name).c_str());
                    break;
                }
                [[fallthrough]];
            case Do::Join:
                if (option.name == "machine" && value != "64")
                    fatal("'-m %s': FTLC requires a 64-bit host", value.c_str());
                if (option.to == "-arch=") targets.arch = value;
                put(String(option.to) + value);
                break;
            case Do::List:
                for (const String& v : list_values(value))
                    if (option.to == "-include") put("-include"), put(v);
                    else put(String(option.to) + v);
                break;
            case Do::Assembler: assembler_options(value); break;
            case Do::Note:
                if (option.name == "cudart" && value != "none" && value != "shared" && value != "static")
                    fatal("'%s': expected none, shared or static", String(a).c_str());
                if (value != "static" && value != "-compress-all" && value != "--compress-all")
                    put("-no-effect=" + String(a) + " has no effect: " + String(option.to));
                break;
            case Do::Refuse: fatal("'%s': %s", String(a).c_str(), String(option.to).c_str());
            case Do::Host: host_options(value); break;
            case Do::Code: targets.codes.push_back(value); break;
            case Do::Gencode: generate_code(value); break;
        }
    }

    void option() {
        const StringView a = argv[next];
        ptx |= a == "-ptx" || a == "--ptx";
        if (a == "-Werror" || a == "--Werror" || a.starts_with("-Werror=") || a.starts_with("--Werror="))
            return warnings_as_errors(a);
        if (lists && short_list(a)) return;
        const bool two_dashes = a.starts_with("--");
        const StringView body = a.substr(two_dashes ? 2 : 1), name = body.substr(0, body.find('='));
        const bool joined = name.size() < body.size();
        const StringView joined_value = joined ? body.substr(name.size() + 1) : StringView();
        const bool short_name = name == "o" || name == "MF" || name == "MT" || name == "O" || name == "x";
        if (lists && !two_dashes && joined && short_name) {
            if (joined_value.empty()) fatal("'%s': missing argument", argv[next]);
            return put("-" + String(name) + String(joined_value));
        }
        if (lists && a == "-O" && has_next()
            && StringView(argv[next + 1]).find_first_not_of(digits) == StringView::npos)
            return put("-O" + String(argv[++next]));
        const auto* found = std::ranges::find_if(options, [&](const Option& o) {
            const bool same_name = (two_dashes && name == o.name) || (!o.other.empty() && name == o.other);
            return same_name && (o.value || !joined);
        });
        if (found == std::end(options)) {
            if (!two_dashes && a.size() > 2 && a[1] == 't' && is_number(a.substr(2))) return;
            if (!lists || !libraries(a)) out.push_back(argv[next]);
            return;
        }
        if (found->value && !joined && !has_next()) fatal("'%s': missing argument", argv[next]);
        apply(*found, a, !found->value ? String() : joined ? String(joined_value) : String(argv[++next]));
    }

    bool only_device_link() {
        static constexpr StringView directory_option = "--output-directory=";
        Vec<String> inputs;
        String output, directory, image;
        for (usize i = 1; i < out.size(); ++i) {
            const StringView argument = out[i];
            if (takes_value(argument)) {
                if (i + 1 == out.size()) fatal("'%s': missing argument", out[i]);
                ++i;
                if (argument == "-o") output = out[i];
            } else if (argument.starts_with("-o")) output = argument.substr(2);
            else if (argument.starts_with(directory_option))
                directory = String(argument.substr(directory_option.size())) + "/";
            else if (argument == "-fatbin" || argument == "-cubin") image = argument.substr(1);
            else if (!argument.starts_with('-')) inputs.emplace_back(argument);
        }
        if (inputs.empty()) fatal("'-dlink': no input files");
        if (!image.empty()) {
            if (output.empty()) put("-oa_dlink." + image);
            return false;
        }
        if (output.empty()) output = directory + "a_dlink.o";
        const String destination = file_id(output);
        for (const String& input : inputs) {
            const String source = file_id(input);
            if (source.empty()) fatal("'-dlink': cannot open input '%s'", input.c_str());
            if (source == destination) fatal("'-dlink': input '%s' is also the output", input.c_str());
        }
        out.resize(1);
        for (const char* word : {"-c", "-w", "-x", "c", "/dev/null", "-o"}) put(word);
        put(output);
        return true;
    }

    Vec<char*> run() {
        const int program = program_words(argc, argv, takes_value);
        for (; next < argc; ++next) {
            const StringView a = argv[next];
            const bool for_host = a == "-Xcompiler" || a.starts_with("-Xcompiler=") || a == "--compiler-options"
                || a.starts_with("--compiler-options=");
            if (host.needs_argument && !for_host) fatal("-Xcompiler: missing argument for '%s'", host.word.c_str());
            if (next == program) {
                words_end = out.size();
                out.insert(out.end(), argv + next, argv + argc);
                break;
            }
            if (!next || a.size() < 2 || a[0] != '-') out.push_back(argv[next]);
            else option();
        }
        if (register_count) fatal("'-Xptxas': missing value for -maxrregcount");
        if (host.needs_argument || !host.first_half.empty())
            fatal("-Xcompiler: missing argument for '%s'",
                  (host.needs_argument ? host.word : host.first_half).c_str());
        check_host_language();
        const usize start = out.size() > 1 && StringView(out[1]) == "run" ? 2 : 1;
        out.insert(out.begin() + start, first.begin(), first.end());
        for (const String& code : targets.codes) check_codes(targets.arch, code);
        if (targets.generated && !targets.lowest)
            fatal("'-gencode': FTLC needs at least one GPU architecture from compute_70 onwards");
        if (ptx && targets.several) fatal("'-ptx' requires a single virtual GPU architecture");
        if (device_link && only_device_link()) return out;
        if (targets.lowest && targets.arch.empty()) {
            const String oldest = "sm_" + (targets.several ? std::to_string(targets.lowest) : targets.only);
            String arch_option = "-arch=" + oldest + "," + targets.named + oldest;
            out.insert(out.begin() + start, kept.emplace_back(std::move(arch_option)).data());
        }
        return out;
    }
};

inline Vec<char*> translate(int argc, char** argv, std::deque<String>& kept, bool takes_value(StringView)) {
    return Translation{.argc = argc, .argv = argv, .kept = kept, .takes_value = takes_value}.run();
}

}
