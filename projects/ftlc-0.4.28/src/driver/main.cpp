// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cctype>
#include <cstdlib>
#include <chrono>
#include <cstring>
#include <glob.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include "backend/backend.h"
#include "front/libimage.h"
#include "plugin/emit.h"
#include "plugin/load.h"
#include "front/parser.h"
#include "ir/lower.h"
#include "support/parallel.h"
#include "support/scan.h"
#include "support/track.h"
#include "ir/passes.h"
#include "version.h"

extern char** environ;

namespace Ftl {
extern const char* const runtime_source;
extern const char* const prelude_source;
extern const char lib_image[];
extern const unsigned long lib_image_size;
}

namespace {

using Clock = std::chrono::steady_clock;

String drop_ext(StringView path) {
    usize sl = path.rfind('/'), dot = path.rfind('.');
    if (dot != StringView::npos && dot > (sl == StringView::npos ? 0 : sl + 1)) path = path.substr(0, dot);
    return String(path);
}
String source_stem(StringView path) { return drop_ext(path.substr(path.rfind('/') + 1)); }

String make_quote(StringView s) {
    String r;
    for (usize i = 0; i < s.size(); ++i) {
        char c = s[i];
        if (c == ' ' || c == '\t') {
            for (usize k = i; k > 0 && s[k - 1] == '\\'; --k) r += '\\';
            r += '\\';
        } else if (c == '$') {
            r += '$';
        } else if (c == '#') {
            r += '\\';
        }
        r += c;
    }
    return r;
}
String (*plan_find)(void*, u32, StringView, bool) = nullptr;
Vec<String> embed_deps;
Vec<String> embed_dirs;
String find_noting_embeds(void* plan, u32 file, StringView name, bool angled) {
    String path = plan_find(plan, file, name, angled);
    if (path.empty() && !name.starts_with("/"))
        for (const String& d : embed_dirs)
            if (struct stat st; stat((d + "/" + String(name)).c_str(), &st) == 0 && !S_ISDIR(st.st_mode)) {
                path = d + "/" + String(name);
                break;
            }
    if (!path.empty()) embed_deps.push_back(path);
    return path;
}

void dep_list(String& d, const Vec<String>& includes, const Vec<String>& loads, String* phony) {
    UnorderedSet<StringView> seen;
    for (const Vec<String>* v : {&includes, &loads})
        for (const String& f : *v)
            if (seen.insert(f).second) {
                String q = make_quote(f);
                d += " \\\n " + q;
                if (phony) *phony += "\n" + q + ":\n";
            }
}

[[noreturn]] void usage(const char* problem, const char* arg, bool usage_line = false);
[[noreturn]] __attribute__((format(printf, 1, 2))) void option_error(const char* fmt, ...);

struct WpArgs {
    char** argv = nullptr;
    int argc = 0;
    bool source_dep_target = false;
};

void response_args(const char* a, Vec<char*>& out, int depth) {
    String text;
    if (a[0] == '@' && a[1] && depth >= 16) Ftl::fatal("too many nested @-files (a loop?): '%s'", a + 1);
    if (a[0] == '@' && a[1]) {
        if (Ftl::read_regular_file(a + 1, text, 0, true)) {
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
            for (const String& x : words) response_args(strdup(x.c_str()), out, depth + 1);
            return;
        }
        if (errno == EISDIR) Ftl::fatal("@-file refers to a directory: '%s'", a + 1);
    }
    out.push_back(const_cast<char*>(a));
}
bool takes_value(StringView a);
Pair<int, char**> expand_response_files(int argc, char** argv) {
    bool any = false;
    for (int i = 1; i < argc; ++i) any |= argv[i][0] == '@';
    if (!any) return {argc, argv};
    Vec<char*> out;
    out.push_back(argv[0]);
    usize at = 1;
    bool running = false, settled = false;
    for (int i = 1; i < argc; ++i) {
        if (settled && running) {
            out.push_back(argv[i]);
            continue;
        }
        response_args(argv[i], out, 0);
        for (; !settled && at < out.size(); ++at) {
            StringView a = out[at];
            if ((at == 1 && a == "run") || a == "--diff-opt") running = true;
            else if (a.empty() || a[0] != '-' || a == "-" || a == "--") settled = true;
            else if (takes_value(a)) ++at;
        }
    }
    char** v = new char*[out.size() + 1];
    std::copy(out.begin(), out.end(), v);
    v[out.size()] = nullptr;
    return {int(out.size()), v};
}

WpArgs expand_wp_options(int argc, char** argv) {
    if (std::none_of(argv, argv + argc, [](const char* a) { return std::strncmp(a, "-Wp,", 4) == 0; }))
        return {argv, argc, false};
    Vec<char*> head, tail, rest;
    WpArgs r;
    bool target_given = false;
    for (int i = 0; i < argc; ++i) {
        StringView a = argv[i];
        if (a == "--") {
            rest.insert(rest.end(), argv + i, argv + argc);
            break;
        }
        target_given |= a.starts_with("-MT") || a.starts_with("-MQ");
        if (!a.starts_with("-Wp,")) {
            head.push_back(argv[i]);
            if (i > 0 && takes_value(a) && i + 1 < argc) head.push_back(argv[++i]);
            continue;
        }
        Vec<String> p;
        for (StringView s : Ftl::split(a.substr(4), ',')) p.push_back(String(s));
        auto keep = [&](const String& s) { tail.push_back(strdup(s.c_str())); };
        for (usize k = 0; k < p.size(); ++k) {
            const String& q = p[k];
            static constexpr StringView joinable[] = {"-D", "-U", "-I", "-iquote", "-isystem", "-idirafter"};
            bool joined =
                any_of(joinable, [&](StringView o) { return q.size() > o.size() && q.starts_with(o); });
            bool with_arg = contains(joinable, q) || q == "-MF" || q == "-MT" || q == "-MQ" || q == "-MD"
                         || q == "-MMD";
            if (!joined && !with_arg && q != "-MP" && q != "-P" && q != "-nostdinc" && q != "-nostdinc++")
                option_error("'-Wp,%s': not an option FTLC knows (FTLC accepts in -Wp, the preprocessor options it "
                           "implements: -D -U -I -iquote -isystem -idirafter -MD -MMD -MF -MT -MQ -MP -P -nostdinc "
                           "-nostdinc++)",
                           q.c_str());
            if (!with_arg) {
                keep(q);
                continue;
            }
            if (k + 1 == p.size()) option_error("'-Wp,%s': missing argument", q.c_str());
            target_given |= q == "-MT" || q == "-MQ";
            if (q == "-MD" || q == "-MMD") keep(q), keep("-MF"), r.source_dep_target = true;
            else keep(q);
            keep(p[++k]);
        }
    }
    r.source_dep_target &= !target_given;
    head.insert(head.end(), tail.begin(), tail.end());
    head.insert(head.end(), rest.begin(), rest.end());
    r.argc = int(head.size());
    r.argv = new char*[head.size() + 1];
    std::copy(head.begin(), head.end(), r.argv);
    r.argv[head.size()] = nullptr;
    return r;
}

struct LinkFlags {
    bool strict_aliasing = true;
    bool delete_null_checks = true;
    bool wrapv = false;
    bool rounding_math = false;
    bool unsigned_char = !Ftl::arch_info.char_signed;
    bool debug = false;
    bool ssp = false, ssp_strong = false, ssp_all = false;
    bool hardened = false;
    bool common = false;
    bool frame_pointer = false;
};

struct Options {
    const char* input = nullptr;
    Vec<const char*> inputs;
    Vec<String> lib_dirs;
    Vec<String> exports;
    Vec<Pair<usize, String>> libs;
    String dep_file, dep_target;
    String output = Ftl::target_os_windows ? "a.exe" : "a.out";
    Vec<String> include_dirs;
    Vec<String> quote_dirs, system_dirs, after_dirs;
    String predefs;
    Vec<Pair<String, String>> macro_prefix_map;
    u64 isa = 0;
    u64 max_memory = 0;
    i64 c_stdc_version = 202311;
    enum class Lang : i8 { ByExtension, C, Cxx, Asm, AsmCpp };
    Vec<Lang> input_langs;
    String facts;
    String p1689_file, p1689_target;
    String plugin_out;
    String profile, pgo_train;
    int opt_level = 0;
    u32 quote_count = 0;
    u32 system_from = 0;
    bool level_default = false;
    bool deps_only = false;
    Lang lang = Lang::ByExtension;
    bool cxx26 = false;
    Ftl::FixMode fix = Ftl::FixMode::Off;
    enum class Tri : i8 { Default, Off, On };
    Tri contracts_on = Tri::Default;
    u8 contracts = Ftl::ContractEnforce;
    Tri x87_long_double = Tri::Default;
    u8 pic = 0, pie = 0;
    bool reactor = false;
    bool c_before_c23 = false;
    bool gnu89_inline = false;
    bool compile_only = false;
    bool syntax_only = false;
    u8 test_crash = 0;
    bool preprocess = false;
    bool linemarkers = true;
    bool dump_macros = false;
    bool assembly = false;
    bool output_set = false;
    bool deps = false;
    bool user_deps = false;
    bool dep_phony = false;
    u8 strict_ansi = 0;
    bool emit_ir = false;
    bool time_phases = false;
    bool time_json = false;
    bool strict_std = false;
    LinkFlags link;
    bool zmm = false;
    bool plugin_trace = false;
    enum class Pgo : u8 { None, Generate, Use } pgo = Pgo::None;
};

static void wasm_link_options(Options& o, const String& a, Vec<String>& warnings) {
    Vec<String> w;
    for (usize at = 4, e; at < a.size(); at = e + 1) e = min(a.find(',', at), a.size()), w.push_back(a.substr(at, e - at));
    for (usize k = 0; k < w.size(); ++k)
        if (w[k].starts_with("--export=")) o.exports.push_back(w[k].substr(9));
        else if (w[k].starts_with("--max-memory=")) {
            char* end = nullptr;
            o.max_memory = std::strtoull(w[k].c_str() + 13, &end, 10);
            if (*end || end == w[k].c_str() + 13 || !o.max_memory || o.max_memory % 65536
                || (Ftl::target_ptr_size == 4 && o.max_memory > 1ull << 32))
                Ftl::fatal("'%s': the size must be a multiple of 65536 bytes%s", a.c_str(),
                           Ftl::target_ptr_size == 4 ? ", at most 4 GiB" : "");
        } else if (w[k] == "-z" && k + 1 < w.size() && w[k + 1].starts_with("stack-size=")) {
            char* end = nullptr;
            if (std::strtoull(w[++k].c_str() + 11, &end, 10) > 8u << 20 || *end || end == w[k].c_str() + 11)
                Ftl::fatal("'%s': the stack of FTLC's WebAssembly modules is a fixed 8 MiB",
                           a.c_str());
        } else if (!w[k].starts_with("-l") && !w[k].starts_with("-L")) {
            String word = w[k];
            if (word == "-z" && k + 1 < w.size()) word += " " + w[++k];
            warnings.push_back("'" + word + "' in " + a + " is ignored: FTLC's WebAssembly linker acts on -l, -L, "
                               "--export=NAME, --max-memory=N and -z stack-size=N");
        }
}
static bool wasm_feature_option(StringView a) {
    static constexpr StringView used[] = {"simd128", "bulk-memory", "bulk-memory-opt", "sign-ext", "nontrapping-fptoint",
                                          "multivalue", "tail-call", "exception-handling", "mutable-globals"};
    static constexpr StringView unused[] = {"relaxed-simd", "reference-types", "extended-const", "multimemory",
                                            "atomics", "fp16", "gc", "wide-arithmetic", "call-indirect-overlong"};
    if (!a.starts_with("-m")) return false;
    bool off = a.starts_with("-mno-");
    StringView f = a.substr(off ? 5 : 2);
    bool is_used = contains(used, f) || (f == "memory64" && Ftl::target_ptr_size == 8);
    if (!is_used && f != "memory64" && !contains(unused, f)) return false;
    if (!is_used && off) return true;
    if (!is_used)
        Ftl::fatal("'%.*s': FTLC's WebAssembly modules do not use %.*s", int(a.size()), a.data(), int(f.size()), f.data());
    if (off)
        Ftl::fatal("'%.*s': FTLC's WebAssembly modules may use %.*s: it cannot be turned off", int(a.size()), a.data(),
                   int(f.size()), f.data());
    return true;
}

#include "arch/x64/isa.h"

static u64 target_attr_isa_x64(StringView spec) {
    IsaState s;
    s.base = Ftl::target_isa_bits;
    for (StringView t : Ftl::split(spec, ',')) {
        while (!t.empty() && t.front() == ' ') t.remove_prefix(1);
        while (!t.empty() && t.back() == ' ') t.remove_suffix(1);
        if (t.starts_with("arch=")) s.apply(String("-march=") + String(t.substr(5)));
        else if (!t.empty() && t != "default" && !t.starts_with("tune=")) s.apply(String("-m") + String(t));
    }
    return s.bits();
}

#if __has_include("ftlc_version.h")
#include "ftlc_version.h"
#else
#define FTLC_VERSION_FULL ""
#endif

String target_triple() {
    const char* wasm = Ftl::target_ptr_size == 8 ? "wasm64" : "wasm32";
    String arch = Ftl::per_arch<const char*>("x86_64", Ftl::target_os_macos ? "arm64" : "aarch64", wasm);
    const char* os = Ftl::target_os_linux ? "-linux-gnu" : Ftl::target_os_macos ? "-apple-darwin" : "-wasi";
    return arch + (Ftl::target_os_windows ? "-w64-mingw32" : os);
}

void print_version(FILE* to) {
    const char* stamp = std::getenv("FTLC_BUILD_STAMP") && *FTLC_VERSION_FULL ? FTLC_VERSION_FULL : nullptr;
    std::fprintf(to, "ftlc %s (%s%s)%s%s\n", ftlc_public_version, Ftl::target_name().c_str(),
                 !(Ftl::target_is_x64 && Ftl::target_os_linux) ? ", experimental" : "", stamp ? ", build " : "",
                 stamp ? stamp : "");
}

void list_plugins() {
    using Ftl::Plugin::Plugin;
    int width = 8;
    for (const Plugin* p : Ftl::Plugin::all()) width = max(width, int(std::strlen(p->name)));
    for (const Plugin* p : Ftl::Plugin::all()) {
        String row;
        auto hook = [&](const String& h) { row += (row.empty() ? "" : " · ") + h; };
        auto names = [](const char* const* v, usize n) {
            String s;
            for (usize i = 0; i < n; ++i)
                if (v[i]) s += String(s.empty() ? "" : " ") + v[i];
            return s;
        };
        if (p->literal) hook("literal " + names(p->literals, std::size(p->literals)));
        if (p->load) hook("loader " + names(p->loaders, std::size(p->loaders)));
        if (p->provide) hook("provider " + names(p->providers, std::size(p->providers)));
        if (p->derive) hook("derive " + names(p->derives, std::size(p->derives)));
        if (p->collect) hook("collector " + names(p->collects, std::size(p->collects)));
        if (p->check) hook("check");
        if (p->emit) hook("emitter");
        if (p->explain) hook("explainer");
        std::printf("%-*s %s\n", width, p->name, row.c_str());
    }
}

#if defined(__x86_64__)
constexpr bool cross_compiler = !(Ftl::target_is_x64 && Ftl::target_runs_here);
#elif defined(__aarch64__)
constexpr bool cross_compiler = !(Ftl::arch_info.arch == Ftl::Arch::A64 && Ftl::target_runs_here);
#else
constexpr bool cross_compiler = true;
#endif
String program_name() { return cross_compiler ? "ftlc-" + Ftl::target_name() : String("ftlc"); }

constexpr Pair<const char*, const char*> help_topics[] = {
    {"output",
     "-o <file>\twrite the program to <file> (default: a.out)\n"
     "-c\tcompile only: one .o file per source file\n"
     "-S\twrite an assembly listing (.s)\n"
     "-g\tadd debug information (-O0 unless -O is given)\n"
     "-E\tpreprocess only, to standard output\n"
     "-P\twith -E: no line markers\n"
     "-dM\twith -E: print the macros defined at the end\n"
     "-fsyntax-only\tcheck the program, write nothing\n"
     "-MD, -MMD\talso write make dependencies (.d), as gcc does\n"
     "-MF -MT -MQ -MP\tthe dependency file's name, targets, phony rules\n"
     "-l<name>, -L<dir>\tlink lib<name>.a, made by ftlc, from <dir>; -lm,\n"
     "\t-lpthread, -lstdc++ need nothing\n"
     "-Wl,<options>\tlinker options: only -l and -L have an effect\n"
     "-static, -s\thave no effect: FTLC's programs are static\n"
     "--cache\treuse the results of unchanged compiles\n"
     "\t(FTLC_CACHE=1: always)\n"
     "--cache=off\tdo not use the cache (wins over FTLC_CACHE=1)\n"
     "--cache=stats\tshow where the cache is and how large\n"
     "--cache=clear\tempty the cache\n"
     "--version, -V\tprint the version\n"},
    {"language",
     "-x <lang>\ttreat the next inputs as c, c++, assembler or\n"
     "\tassembler-with-cpp (default: by extension)\n"
     "-std=<std>\tlanguage standard (default: gnu23, gnu++23)\n"
     "-ansi\tC90 in C; __STRICT_ANSI__ in both languages\n"
     "-I <dir>\tsearch <dir> for #include files\n"
     "-isystem <dir>\tsearch <dir> for system headers\n"
     "-iquote <dir>\tsearch <dir> for #include \"...\" files only\n"
     "-idirafter <dir>\tsearch <dir> after the system headers\n"
     "-include <file>\tinclude <file> before the source\n"
     "-D <name>[=<value>]\tdefine a macro (default value: 1)\n"
     "-U <name>\tundefine a macro\n"
     "-funsigned-char\tplain char is unsigned\n"
     "-fwrapv\tsigned overflow wraps around\n"
     "-fno-strict-aliasing\taccesses through other types may alias\n"
     "-fstrict-std\tgive libstdc++'s hash values and glibc's random\n"
     "\tnumber sequence (the standard leaves both open)\n"
     "-fno-gnuc-macros\tdo not define __GNUC__ and the other GCC macros\n"
     "-fcontracts\tC++26 contracts (experimental)\n"
     "-pthread\tdefine _REENTRANT (threads need nothing else)\n"},
    {"warnings",
     "-Wall\tmore warnings\n"
     "-Wextra\t-Wunused-parameter (C: also -Wsign-compare)\n"
     "-Wunused\tthe unused-... warnings\n"
     "-Wperf\twarnings on slow code (copies, calls not inlined)\n"
     "-Winclude\t#include lines not needed, or headers used\n"
     "\twithout one\n"
     "-Weverything\tevery warning but -Wperf and -Winclude\n"
     "-W<name>, -Wno-<name>\tturn one warning on or off (its name is shown\n"
     "\tafter it: [-W<name>])\n"
     "-Werror\tmake warnings errors\n"
     "-Werror=<name>\tmake one warning an error\n"
     "-w\tno warnings\n"
     "--all-warnings\tshow every warning (by default 3 of each kind\n"
     "\tonce there are more than 20)\n"
     "#pragma\tGCC diagnostic ignored, warning, error, push and\n"
     "\tpop, as gcc does\n"},
    {"diagnostics",
     "--color=<when>\tcolors: auto (the default: on a terminal),\n"
     "\talways, never (also -fdiagnostics-color=<when>;\n"
     "\tNO_COLOR and FORCE_COLOR are honored)\n"
     "--diagnostics-format=json\n"
     "\tprint diagnostics as JSON, one object per line\n"
     "-ferror-limit=<n>\tstop after <n> errors (default: 20; 0: no limit;\n"
     "\talso -fmax-errors=<n>)\n"
     "--fix\tapply the fixes the diagnostics suggest\n"
     "--fix-dry-run\tprint those fixes as a diff\n"
     "--all-candidates\tlist every overload candidate in errors\n"
     "--lib-frames\tshow the standard library's frames in errors\n"
     "--raw-diagnostics\tshow errors as first reported, without the\n"
     "\trewrites that explain library and plugin errors\n"
     "@Exit status\n"
     "0\tsuccess (warnings allowed)\n"
     "1\terrors in the program (compile, link, -Werror)\n"
     "2\ta wrong command line\n"
     "4\tan internal compiler error: please report it\n"},
    {"speed",
     "-O0\tno optimization: the fastest build\n"
     "-O3\tfull optimization (the default; -O1, -O2, -Ofast\n"
     "\tand -Og are -O3)\n"
     "-Os, -Oz\toptimize for size: -O3 without loop unrolling,\n"
     "\tlarge inlining or alignment padding\n"
     "-j <n>\tuse <n> threads (default: one per core)\n"
     "--pgo-train=<cmd>\tprofile-guided build: build, run <cmd> ({exe}\n"
     "\tis the program), rebuild with what it measured\n"
     "-fprofile-generate\tbuild a program that records its profile\n"
     "-fprofile-use\tbuild with the recorded profile\n"
     "--time\tprint how long each phase took\n"
     "--diff-opt <file> [args]\n"
     "\tbuild at -O0 and -O3, run both, compare their\n"
     "\toutput (different output usually means undefined\n"
     "\tbehavior)\n"
     "--facts=<file>\twrite the optimizer's decisions (inlining,\n"
     "\tvectorizing) to <file> as JSON\n"},
    {"target", nullptr},
    {"plugins",
     "--plugins\tlist the plugins built into this ftlc\n"
     "--plugin-trace\tprint what each plugin generates\n"
     "--plugin-out=<dir>\twhere plugins write their files\n"
     "\t(default: <output>.out)\n"
     "-Wplugin-<name>\tturn on a plugin's warnings (-Wno-plugin-<name>:\n"
     "\toff)\n"
     "--emit-vscode=<dir>\twrite VS Code grammars for the plugins' syntax\n"},
    {"env",
     "NO_COLOR, FORCE_COLOR\tcolors off, or on through a pipe\n"
     "FTLC_CACHE=1\tuse the cache for every compile\n"
     "FTLC_CACHE_DIR\tthe cache's directory (default: ~/.cache/ftlc,\n"
     "\tor under $XDG_CACHE_HOME)\n"
     "FTLC_CACHE_SIZE\tthe cache's largest size (default: 2G)\n"
     "FTLC_JOBS\tthe default thread count (as -j)\n"
     "FTLC_RUN_CACHE_MAX\thow many programs 'ftlc run' keeps (default: 256)\n"
     "FTLC_DIFF_TIMEOUT\tseconds each --diff-opt run may take\n"
     "SOURCE_DATE_EPOCH\tsets __DATE__ and __TIME__\n"
     "TMPDIR\twhere temporary files go\n"
     "@Read by the programs FTLC builds\n"
     "FTLC_THREADS\tthe most threads the parallel algorithms use\n"
     "FTLC_PROFILE\twhere -fprofile-generate's profile goes\n"},
};

String target_topic() {
    String t = Ftl::per_arch<String>(
        "-march=<cpu>\tthe CPU to compile for (default: haswell;\n"
        "\tnative: this machine)\n"
        "-m<ext>, -mno-<ext>\tturn one x86 extension on or off (any -mavx512\n"
        "\toption turns on F, BW, DQ and VL)\n"
        "-mprefer-vector-width=<n>\n"
        "\tthe widest vectors the optimizer uses\n"
        "-fx87-long-double\tlong double is the x87 80-bit type\n",
        "-march=<cpu>\taccepted and ignored: the code is for ARMv8.1\n"
        "\twith LSE atomics\n",
        String("-mexec-model=reactor\tbuild a module without main: the host calls\n"
               "\t_initialize, then the exports\n"
               "-Wl,--max-memory=<bytes>\tthe most memory the module may grow to\n"
               "-Wl,--export=<name>\texport the function <name> from the module\n") +
            (Ftl::target_ptr_size == 8 ? "\tthe engine needs memory64, simd128 and (-O3) tail calls\n"
                                       : "\tthe engine needs simd128 and (-O3) tail calls\n"));
    t += "-fsanitize=undefined\tcheck for undefined behavior while the program\n"
         "\truns (gcc's checks and names)\n"
         "-ftrapv\tsigned overflow ends the program\n"
         "-fstack-protector\tadd stack canaries as gcc does (also -strong, -all)\n"
         "-fhardened\tgcc's hardening: -fstack-protector-strong and\n"
         "\tthe library's checks\n"
         "@Targets\n"
         "x86-64 Linux\tftlc (stable)\n"
         "arm64 Linux\tftlc-a64-linux (experimental)\n"
         "arm64 macOS\tftlc-a64-macos (experimental)\n"
         "x86-64 Windows\tftlc-x64-windows (experimental)\n"
         "WebAssembly\tftlc-wasm64-wasi, ftlc-wasm32-wasi (experimental)\n";
    return t;
}

String warning_groups_text() {
    using namespace Ftl;
    struct Row {
        const char* name;
        u16 groups;
    };
    static constexpr Row rows[] = {
#define FTL_HELP_WARN(id, name, groups) {name, groups},
        FTL_WARNINGS(FTL_HELP_WARN)
#undef FTL_HELP_WARN
    };
    static constexpr Pair<const char*, u16> sets[] = {{"On by default", Ftl::WDefault},
        {"-Wall adds", Ftl::WAll | Ftl::WAllCxx}, {"-Wextra adds", Ftl::WExtra | Ftl::WExtraC}, {"-Wperf adds", Ftl::WPerf},
        {"By name only", 0}};
    String out;
    Vec<StringView> seen;
    for (usize s = 0; s < std::size(sets); ++s) {
        String line = String("@") + sets[s].first + "\n", cur;
        for (const Row& r : rows) {
            bool earlier = false;
            for (usize p = 0; p < s; ++p) earlier |= sets[p].second && (r.groups & sets[p].second);
            bool in = sets[s].second ? (r.groups & sets[s].second) != 0 : !earlier;
            if (!in || earlier || contains(seen, StringView(r.name)) || StringView(r.name) == "perf") continue;
            seen.push_back(r.name);
            if (cur.size() + std::strlen(r.name) + 1 > 71) line += "  " + cur + "\n", cur.clear();
            cur += (cur.empty() ? "" : " ") + String(r.name);
        }
        if (!cur.empty()) line += "  " + cur + "\n";
        out += line;
    }
    return out;
}

String help_lines(StringView text, bool c) {
    const char* D = c ? "\x1b[2m" : "";
    const char* H = c ? "\x1b[1;36m" : "";
    const char* R = c ? "\x1b[0m" : "";
    String out;
    for (usize at = 0, e; at < text.size(); at = e + 1) {
        e = min(text.find('\n', at), text.size());
        StringView line = text.substr(at, e - at), flag = line, desc;
        if (line.starts_with('@')) {
            out += String("\n") + H + String(line.substr(1)) + ":" + R + "\n";
            continue;
        }
        if (usize tab = line.find('\t'); tab != StringView::npos) flag = line.substr(0, tab), desc = line.substr(tab + 1);
        if (desc.empty()) out += "  " + String(flag) + "\n";
        else out += "  " + String(flag) + String(flag.size() < 22 ? 22 - flag.size() : 1, ' ') + D + String(desc) + R + "\n";
    }
    return out;
}

[[noreturn]] void help(const char* topic = nullptr) {
    bool c = Ftl::diag_color();
    const char* B = c ? "\x1b[1m" : "";
    const char* D = c ? "\x1b[2m" : "";
    const char* H = c ? "\x1b[1;36m" : "";
    const char* R = c ? "\x1b[0m" : "";
    String name = program_name(), out;
    auto topic_text = [&](const char* t) -> String {
        if (StringView(t) == "target") return target_topic();
        if (StringView(t) == "warnings") return String(help_topics[2].second) + warning_groups_text();
        for (auto [n, text] : help_topics)
            if (n == StringView(t)) return text;
        return {};
    };
    if (topic && (StringView(topic) == "--help" || StringView(topic) == "-h")) {
        out = String(H) + "Usage:  " + R + name + " help [<topic>]   " + D + "a topic's options and details" + R + "\n";
        out += String(H) + "Topics: " + R;
        for (auto [n, text] : help_topics) out += String(n) + " ";
        out += "all\n";
        if constexpr (Ftl::host_is_experimental) out = Ftl::experimental_host(c) + out;
        std::fwrite(out.data(), 1, out.size(), stdout);
        std::exit(0);
    }
    if (topic) {
        bool all = StringView(topic) == "all", found = all;
        for (auto [n, text] : help_topics) {
            if (!all && n != StringView(topic)) continue;
            found = true;
            String head = n;
            head = StringView(n) == "env" ? "Environment" : String(1, char(head[0] - 'a' + 'A')) + head.substr(1);
            out += String(out.empty() ? "" : "\n") + H + head + ":" + R + "\n" + help_lines(topic_text(n), c);
        }
        if (!found) {
            String topics;
            for (auto [n, text] : help_topics) topics += (topics.empty() ? "" : ", ") + String(n);
            usage(("no help topic '" + String(topic) + "' (topics: " + topics + ", all)").c_str(), nullptr);
        }
        if constexpr (Ftl::host_is_experimental) out = Ftl::experimental_host(c) + out;
        std::fwrite(out.data(), 1, out.size(), stdout);
        std::exit(0);
    }
    const char* what = Ftl::target_is_x64 && Ftl::target_os_linux ? "a C and C++ compiler"
                       : Ftl::target_os_windows                   ? "a C and C++ compiler for Windows x64 (experimental)"
                       : Ftl::target_os_macos                     ? "a C and C++ compiler for arm64 macOS (experimental)"
                       : Ftl::target_os_unix                      ? "a C and C++ compiler for arm64 Linux (experimental)"
                                                                  : "a C and C++ compiler for WebAssembly (experimental)";
    const char* exe = Ftl::target_os_windows ? "a.exe" : "a.out";
    out += String(B) + "FTLC is " + what + R + " " + D + "(" + ftlc_public_version + ")" + R + "\n\n";
    auto use = [&](const char* first, const char* args, const char* desc) {
        String a = name + " " + args;
        out += String(H) + first + R + a + String(a.size() < 30 ? 30 - a.size() : 2, ' ') + D + desc + R + "\n";
    };
    use("Usage:  ", "[options] <files>...", Ftl::target_os_windows ? "compile and link a program (a.exe)"
                                                                     : "compile and link a program (a.out)");
    use("        ", "run <file> [args]...", "compile and run it (also a #! script)");
    use("        ", "help [<topic>]", "more options and details");
    use("        ", "upgrade [<version>]", "get the newest version, or <version>");
    String run_it = Ftl::target_os_windows ? " && a.exe"
                    : Ftl::target_os_macos ? ""
                    : !Ftl::target_os_unix ? ""
                                           : " && ./a.out";
    String first = !Ftl::target_os_unix && !Ftl::target_os_windows
                       ? name + " -o hello.wasm hello.c && wasmtime run hello.wasm"
                       : name + " hello.c" + run_it;
    out += String("\n") + H + "Examples:" + R + "\n  " + first + "\n  " + name + " -Wall -o app main.cpp util.cpp\n";
    out += String("\n") + H + "Common options:" + R + "\n";
    out += help_lines(String("-o <file>\twrite the program to <file> (default: ") + exe + ")\n"
                          "-c\tcompile only: one .o file per source file\n"
                          "-O0\tno optimization: the fastest build\n"
                          "-O3\tfull optimization (the default)\n"
                          "-g\tadd debug information (-O0 unless -O is given)\n"
                          "-std=<std>\tlanguage standard (default: gnu23, gnu++23)\n"
                          "-I <dir>\tsearch <dir> for #include files\n"
                          "-D <name>[=<value>]\tdefine a macro\n"
                          "-Wall\tmore warnings; -Werror makes warnings errors\n"
                          "--fix\tapply the fixes the diagnostics suggest\n"
                          "-j <n>\tuse <n> threads (default: one per core)\n",
                      c);
    out += String("\n") + H + "Topics" + R + " (" + name + " help <topic>):\n  ";
    for (auto [n, text] : help_topics) out += String(D) + n + R + "  ";
    out += String(D) + "all" + R + "\n\n";
    out += String("Learn more:     ") + H + "https://rysana.com/ftlc" + R + "\n";
    out += String("Stay updated:   ") + H + "https://rysana.com/ftlc/news" + R + "\n";
    if constexpr (Ftl::host_is_experimental) out = Ftl::experimental_host(c) + out;
    std::fwrite(out.data(), 1, out.size(), stdout);
    std::exit(0);
}

[[noreturn]] void usage(const char* problem, const char* arg, bool usage_line) {
    bool c = Ftl::diag_color();
    const char* B = c ? "\x1b[1m" : "";
    const char* R = c ? "\x1b[0m" : "";
    std::fprintf(
        stderr, "%sftlc:%s %serror:%s %s%s%s\n", B, R, c ? "\x1b[1;31m" : "", R, problem, arg ? " " : "",
        arg ? arg : ""
    );
    if (!usage_line) std::exit(2);
    String p = program_name();
    std::fprintf(stderr, "\n%sUsage:%s %s [options] <file.c|file.cpp|file.o>...   (see %s%s --help%s)\n", B, R, p.c_str(), B,
                 p.c_str(), R);
    std::exit(2);
}

[[noreturn]] __attribute__((format(printf, 1, 2))) void option_error(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    String text = Ftl::vformat(fmt, ap);
    va_end(ap);
    usage(text.c_str(), nullptr);
}

int std_version(StringView v) {
    static constexpr Pair<StringView, int> iso[] = {{"1990", 0}, {"199409", 199409}, {"1999", 199901}, {"199x", 199901},
        {"2011", 201112}, {"2017", 201710}, {"2018", 201710}, {"2024", 202311}};
    static constexpr Pair<StringView, int> c[] = {{"89", 0}, {"90", 0}, {"99", 199901}, {"9x", 199901},
        {"11", 201112}, {"1x", 201112}, {"17", 201710}, {"18", 201710}, {"2x", 202311}, {"23", 202311}, {"2y", 202500}};
    static constexpr Pair<StringView, int> cxx[] = {{"98", 1998}, {"03", 2003}, {"0x", 2011}, {"11", 2011},
        {"1y", 2014}, {"14", 2014}, {"1z", 2017}, {"17", 2017}, {"2a", 2020}, {"20", 2020}, {"2b", 2023},
        {"23", 2023}, {"2c", 2026}, {"26", 2026}};
    auto find = [&](const auto& table, usize skip) {
        for (auto [n, y] : table)
            if (v.substr(skip) == n) return y;
        return -1;
    };
    if (v.starts_with("iso9899:")) return find(iso, 8);
    if (v.starts_with("c++") || v.starts_with("gnu++")) return find(cxx, v.find("++") + 2);
    if (v.starts_with("gnu")) return find(c, 3);
    return v.starts_with("c") ? find(c, 1) : -1;
}

bool is_utf8_charset(StringView v) {
    String l(v);
    for (char& c : l) c = char(c >= 'a' && c <= 'z' ? c - 'a' + 'A' : c);
    return l == "UTF-8" || l == "UTF8";
}

void sanitize_option(StringView a) {
    using namespace Ftl;
    if (a == "-fsanitize-undefined-trap-on-error") {
        sanitize.trap = true;
        return;
    }
    bool off = a.starts_with("-fno-");
    StringView opt = a.substr(off ? 5 : 2);
    usize eq = opt.find('=');
    StringView name = opt.substr(0, eq), list = eq == StringView::npos ? StringView("all") : opt.substr(eq + 1);
    constexpr u32 all_checks = SanSignedOverflow | SanShiftBase | SanShiftExponent | SanDivZero | SanNull | SanBounds
        | SanVlaBound | SanReturn | SanUnreachable | SanBool | SanBuiltin | SanPointerOverflow | SanNonnull
        | SanReturnsNonnull | SanEnum | SanAlignment;
    u32 bits = 0;
    for (StringView c : Ftl::split(list, ',')) {
        static constexpr Pair<StringView, u32> named_checks[] = {{"undefined", all_checks},
            {"all", all_checks | SanFloatCast}, {"signed-integer-overflow", SanSignedOverflow},
            {"shift", SanShiftBase | SanShiftExponent}, {"shift-base", SanShiftBase}, {"shift-exponent", SanShiftExponent},
            {"integer-divide-by-zero", SanDivZero}, {"null", SanNull}, {"bounds", SanBounds}, {"bounds-strict", SanBounds},
            {"vla-bound", SanVlaBound}, {"return", SanReturn}, {"unreachable", SanUnreachable}, {"bool", SanBool},
            {"builtin", SanBuiltin}, {"float-cast-overflow", SanFloatCast}, {"pointer-overflow", SanPointerOverflow},
            {"nonnull-attribute", SanNonnull}, {"returns-nonnull-attribute", SanReturnsNonnull}, {"enum", SanEnum},
            {"alignment", SanAlignment}};
        auto named = std::ranges::find(named_checks, c, &Pair<StringView, u32>::first);
        if (named != std::end(named_checks)) bits |= named->second;
        else if (c == "vptr" && !off && name == "sanitize")
            option_error("FTLC does not support '-fsanitize=vptr' (it has -fsanitize=undefined)");
        else if (c == "object-size" || c == "vptr" || c == "float-divide-by-zero" || c.empty() || off
                 || name == "sanitize-recover") {
        } else {
            String s = "-f" + String(name) + "=" + String(c);
            if (c == "address" || c == "thread" || c == "leak" || c == "hwaddress")
                option_error("FTLC does not support '%s' (it has -fsanitize=undefined)", s.c_str());
            option_error("'%s' is not supported by FTLC yet (FTLC has the -fsanitize=undefined checks)", s.c_str());
        }
    }
    if (name == "sanitize") {
        if (off) sanitize.checks &= ~bits;
        else sanitize.checks |= bits;
    } else if (name == "sanitize-recover") {
        if (off) sanitize.abort |= bits;
        else sanitize.abort &= ~bits;
    } else if (name == "sanitize-trap") {
        sanitize.trap = !off;
    } else {
        String s(a);
        option_error("unrecognized command-line option '%s'", s.c_str());
    }
}

struct AcceptedOption {
    const char* name;
    bool warn = false;
};
constexpr AcceptedOption accepted_f_options[] = {
    {"-flto"}, {"-flto=*"}, {"-fno-lto"}, {"-f[no-]fat-lto-objects"}, {"-fuse-linker-plugin"}, {"-f[no-]PIC"},
    {"-f[no-]pic"}, {"-f[no-]PIE"}, {"-f[no-]pie"}, {"-fvisibility=*"}, {"-fvisibility-inlines-hidden"}, {"-fno-plt"},
    {"-f[no-]semantic-interposition"}, {"-f[no-]function-sections"}, {"-f[no-]data-sections"}, {"-fuse-ld=*"},
    {"-flto-partition=*"}, {"-fno-gnu-unique"},
    {"-funroll-loops"}, {"-funroll-all-loops"}, {"-f[no-]tree-vectorize"}, {"-f[no-]tree-loop-vectorize"},
    {"-f[no-]tree-slp-vectorize"}, {"-f[no-]inline"}, {"-f[no-]inline-*"}, {"-f[no-]ipa-*"},
    {"-f[no-]omit-frame-pointer"}, {"-f[no-]optimize-sibling-calls"}, {"-fstrength-reduce"},
    {"-f[no-]tree-loop-distribute-patterns"}, {"-f[no-]schedule-insns"}, {"-f[no-]schedule-insns2"},
    {"-f[no-]prefetch-loop-arrays"}, {"-f[no-]peel-loops"}, {"-fvect-cost-model=*"}, {"-fsimd-cost-model=*"},
    {"-ftemplate-depth=*"}, {"-fconstexpr-depth=*"}, {"-fconstexpr-ops-limit=*"},
    {"-f[no-]fast-math"}, {"-f[no-]finite-math-only"}, {"-f[no-]signed-zeros"}, {"-f[no-]associative-math"},
    {"-f[no-]reciprocal-math"}, {"-f[no-]unsafe-math-optimizations"}, {"-f[no-]math-errno"}, {"-ffp-contract=*"},
    {"-f[no-]trapping-math"}, {"-fexcess-precision=*"},
    {"-f[no-]exceptions"}, {"-f[no-]rtti"}, {"-f[no-]asynchronous-unwind-tables"}, {"-f[no-]unwind-tables"},
    {"-f[no-]threadsafe-statics"}, {"-fconcepts"}, {"-fcoroutines"}, {"-fno-short-enums"}, {"-fhosted"},
    {"-fcontracts-client-check=none"}, {"-fcontracts-definition-check=on"}, {"-f[no-]contract-checks-outlined"},
    {"-f[no-]contract-disable-optimized-checks"}, {"-f[no-]contracts-conservative-ipa"},
    {"-fstrong-eval-order"}, {"-fstrong-eval-order=all"}, {"-fsigned-bitfields"}, {"-fuse-cxa-atexit"},
    {"-fsized-deallocation"}, {"-faligned-new"}, {"-fextended-identifiers"},
    {"-f[no-]diagnostics-*"}, {"-f[no-]color-diagnostics"}, {"-fmessage-length=*"}, {"-fdebug-prefix-map=*"},
    {"-fprofile-prefix-map=*"}, {"-fcanon-prefix-map"}, {"-f[no-]working-directory"}, {"-ftrack-macro-expansion*"},
    {"-f[no-]canonical-system-headers"}, {"-fno-ident"}, {"-f[no-]verbose-asm"}, {"-frecord-gcc-switches"},
    {"-fstack-usage"}, {"-f[no-]show-column"}, {"-f[no-]var-tracking"}, {"-f[no-]var-tracking-assignments"},
    {"-f[no-]debug-types-section"}, {"-f[no-]eliminate-unused-debug-types"}, {"-f[no-]dwarf2-cfi-asm"},
    {"-f[no-]stack-clash-protection"}, {"-f[no-]stack-check"}, {"-fstack-check=*"},
    {"-fstack-protector*", true}, {"-fcf-protection=none"}, {"-fcf-protection*", true},
    {"-ftrivial-auto-var-init=uninitialized"}, {"-ftrivial-auto-var-init=*", true}, {"-fzero-call-used-regs=skip"},
    {"-fzero-call-used-regs=*", true},
};

const AcceptedOption* accepted_f_option(StringView a) {
    for (const AcceptedOption& e : accepted_f_options) {
        StringView p = e.name;
        bool no = p.starts_with("-f[no-]"), prefix = p.ends_with('*');
        StringView rest = a.substr(2);
        if (no) {
            p.remove_prefix(7);
            if (rest.starts_with("no-")) rest.remove_prefix(3);
        } else p.remove_prefix(2);
        if (prefix ? rest.starts_with(p.substr(0, p.size() - 1)) : rest == p) return &e;
    }
    return nullptr;
}

bool takes_value(StringView a) {
    return a == "-o" || a == "-x" || a == "-I" || a == "-j" || a == "-l" || a == "-L" || a == "-MF" || a == "-MT" || a == "-MQ"
        || a == "-isystem" || a == "-iquote" || a == "-idirafter" || a == "-D" || a == "-U" || a == "-include"
        || a == "--color" || a == "--colour" || a == "-Xlinker" || a == "-Xassembler" || a == "--param"
        || a == "--pgo-train" || a == "--embed-directory"
        || (Ftl::target_os_macos && (a == "-arch" || a == "-isysroot"));
}

int asm_extension(StringView path) {
    return path.ends_with(".s") ? 1 : path.ends_with(".S") || path.ends_with(".sx") ? 2 : 0;
}

Vec<Pair<String, String>> dropped_members;
Vec<String> link_want;
constexpr StringView link_want_flag = "-fftl-link-want=";
int main_argc;
char** main_argv;

bool is_object_path(StringView p) {
    return p.ends_with(".o") || p.ends_with(".a") || p.ends_with(".obj") || p.ends_with(".lo");
}

Options parse_args(int argc, char** argv) {
    Options o;
    IsaState isa;
    if (argc < 2) help();
    bool raw_diagnostics = false;
    Vec<String> ignored_hardening;
    Vec<String> no_effect;
    auto note_no_effect = [&](const String& w) {
        if (!contains(no_effect, w)) no_effect.push_back(w);
    };
    Vec<String> link_warnings;
    Vec<String> unknown_warnings;
    bool unknown_warning_off = false;
    bool verbose = false;
    bool level_given = false;
    bool ssp_given = false;
    i64 cxx_year = 0;
    for (int i = 1; i < argc; ++i) {
        String a = argv[i];
        bool gnu = a.starts_with("-fdiagnostics-color=");
        if (a.starts_with("--color") || a.starts_with("--colour") || gnu) {
            usize eq = a.find('=');
            String v = eq == String::npos ? (i + 1 < argc ? argv[++i] : "") : a.substr(eq + 1);
            if (v == "always") Ftl::diag_set_color(Ftl::ColorMode::Always);
            else if (v == "never") Ftl::diag_set_color(Ftl::ColorMode::Never);
            else if (v == "auto") Ftl::diag_set_color(Ftl::ColorMode::Auto);
            else usage(gnu ? "-fdiagnostics-color expects auto, always or never, not"
                           : "--color expects auto, always or never, not", v.c_str());
        } else if (a == "-fdiagnostics-color" || a == "-fcolor-diagnostics" || a == "-fno-diagnostics-color"
                   || a == "-fno-color-diagnostics")
            Ftl::diag_set_color(a[2] == 'n' ? Ftl::ColorMode::Never : Ftl::ColorMode::Always);
        else if (a.starts_with("--diagnostics-format=")) {
            String v = a.substr(21);
            if (v == "json") Ftl::diag_set_format(Ftl::DiagFormat::Json);
            else if (v != "text") option_error("'%s': expected text or json", a.c_str());
        } else if (a == "--raw-diagnostics") raw_diagnostics = true;
        else if (takes_value(a)) ++i;
    }
    if (!raw_diagnostics) Ftl::Plugin::install_explainers();
    for (int i = 1; i < argc; ++i) {
        if (std::strncmp(argv[i], "--std=", 6) == 0) ++argv[i];
        if (argv[i][0] != '-') {
            o.inputs.push_back(argv[i]), o.input_langs.push_back(o.lang);
            continue;
        }
        String a = argv[i];
        if (!Ftl::target_os_unix && a == "-Xlinker" && i + 1 < argc) a = "-Wl," + String(argv[++i]);
        auto f_switch = [&a](StringView name, bool& flag, bool on = true) {
            StringView r = StringView(a).substr(min<usize>(2, a.size()));
            bool no = r.starts_with("no-");
            if (!a.starts_with("-f") || r.substr(no ? 3 : 0) != name) return false;
            flag = on != no;
            return true;
        };
        if (a == "-Os" || a == "-Oz") o.opt_level = 2, level_given = true;
        else if (a == "-O" || a == "-Ofast" || a == "-Og") o.opt_level = 3, level_given = true;
        else if (a.size() > 2 && a[0] == '-' && a[1] == 'O' && a.find_first_not_of("0123456789", 2) == String::npos)
            o.opt_level = a.find_first_not_of('0', 2) == String::npos ? 0 : 3, level_given = true;
        else if (a == "-o" && i + 1 < argc) o.output = argv[++i], o.output_set = true;
        else if (a.starts_with("-o") && a.size() > 2) o.output = a.substr(2), o.output_set = true;
        else if (a == "-c") o.compile_only = true;
        else if (a == "-E") o.preprocess = true;
        else if (a == "-P") o.linemarkers = false;
        else if (a == "-dM") o.dump_macros = true;
        else if (a == "-S") o.assembly = true;
        else if (a == "-fsyntax-only") o.syntax_only = true;
        else if (a.starts_with("-j") && (a.size() > 2 || i + 1 < argc)) {
            const char* n = a.size() > 2 ? a.c_str() + 2 : argv[++i];
            if (!*n || !std::all_of(n, n + std::strlen(n), [](char ch) { return ch >= '0' && ch <= '9'; }))
                option_error("'-j %s': expected a number of threads", n);
            Ftl::set_jobs(std::atoi(n));
        } else if (a == "-MD" || a == "-MMD") o.deps = true, o.user_deps = a == "-MMD";
        else if ((a.starts_with("-MF") || a.starts_with("-MT") || a.starts_with("-MQ")) && (a.size() > 3 || i + 1 < argc)) {
            String v = a.size() > 3 ? a.substr(3) : String(argv[++i]);
            if (a[2] == 'F') o.dep_file = v;
            else o.dep_target += (o.dep_target.empty() ? "" : " ") + (a[2] == 'Q' ? make_quote(v) : v);
        } else if (a == "-MP") o.dep_phony = true;
        else if (a == "-M" || a == "-MM")
            o.preprocess = o.deps = o.deps_only = true, o.user_deps = a == "-MM";
        else if (a.starts_with("-fdeps-file=")) o.p1689_file = a.substr(12);
        else if (a.starts_with("-fdeps-target=")) o.p1689_target = a.substr(14);
        else if (a == "-fmodules-ts" || a.starts_with("-fdeps-format=") || a.starts_with("-fmodule-mapper="))
            continue;
        else if (Ftl::target_os_macos && a == "-arch" && i + 1 < argc) {
            if (StringView(argv[++i]) != "arm64")
                option_error("'-arch %s': this ftlc builds arm64 programs only", argv[i]);
        } else if (Ftl::target_os_macos && a == "-isysroot" && i + 1 < argc) ++i;
        else if (Ftl::target_os_macos && a.starts_with("-mmacosx-version-min=")) continue;
        else if (!Ftl::target_is_x64 && a.starts_with("-mbranch-protection=")) {
            if (a != "-mbranch-protection=none" && !contains(ignored_hardening, a)) ignored_hardening.push_back(a);
        } else if (a == "-dumpmachine" || a == "-dumpversion" || a == "-dumpfullversion") {
            if (a == "-dumpmachine") std::puts(target_triple().c_str());
            else std::puts(a == "-dumpversion" ? "16" : "16.2.0");
            std::exit(0);
        } else if (a.starts_with("-print-prog-name=") || a.starts_with("-print-file-name=")) {
            std::puts(a.c_str() + 17);
            std::exit(0);
        } else if (a == "-print-search-dirs") {
            std::puts("install: \nprograms: \nlibraries: ");
            std::exit(0);
        }
        else if (a == "-include" && i + 1 < argc) {
            String f = argv[++i];
            if (struct stat st; stat(f.c_str(), &st) == 0 && S_ISREG(st.st_mode) && f[0] != '/')
                f = Ftl::current_dir() + "/" + f;
            o.predefs += "#include \"" + f + "\"\n";
        } else if (usize n = a.starts_with("-isystem") ? 8 : a.starts_with("-iquote") ? 7 : a.starts_with("-idirafter") ? 10 : 0;
                   n && (a.size() > n || i + 1 < argc)) {
            (n == 7 ? o.quote_dirs : n == 8 ? o.system_dirs : o.after_dirs)
                .push_back(a.size() > n ? a.substr(n) : String(argv[++i]));
        }
        else if (a.starts_with("-Wl,") || a.starts_with("-Wa,")) {
            for (usize at = 4, e, v; a[2] == 'l' && at < a.size(); at = e + 1) {
                e = min(a.find(',', at), a.size()), v = at + 2;
                if (e == v && e < a.size()) v = e + 1, e = min(a.find(',', v), a.size());
                if (e > v && a.compare(at, 2, "-l") == 0) o.libs.push_back({o.inputs.size(), a.substr(v, e - v)});
                if (e > v && a.compare(at, 2, "-L") == 0) o.lib_dirs.push_back(a.substr(v, e - v));
            }
            if (!Ftl::target_os_unix) {
                if (a[2] == 'l') wasm_link_options(o, a, link_warnings);
            } else if (a.contains(",--export=")) {
                option_error("'%s' is a WebAssembly option: this ftlc does not write WebAssembly", a.c_str());
            } else if (a.contains(",stack-size=")) {
                option_error("FTLC does not support '%s': the main thread's stack size comes from the "
                             "system (ulimit -s)", a.c_str());
            }
        }
        else if (!Ftl::target_os_unix && wasm_feature_option(a)) continue;
        else if ((a == "-Xlinker" || a == "-Xassembler") && i + 1 < argc) ++i;
        else if (a == "-nostdinc" || a == "-nostdinc++" || a == "-save-temps") continue;
        else if ((a.starts_with("-l") || a.starts_with("-L")) && (a.size() > 2 || i + 1 < argc)) {
            String v = a.size() > 2 ? a.substr(2) : String(argv[++i]);
            if (a[1] == 'L') o.lib_dirs.push_back(std::move(v));
            else o.libs.push_back({o.inputs.size(), std::move(v)});
        }
        else if (a.starts_with(link_want_flag)) link_want.push_back(a.substr(link_want_flag.size()));
        else if (a == "-fno-gnuc-macros")
            o.predefs += "#undef __GNUC__\n#undef __GNUC_MINOR__\n#undef __GNUC_PATCHLEVEL__\n#undef __GNUG__\n"
                         "#undef __GXX_ABI_VERSION\n#undef __GNUC_STDC_INLINE__\n#undef __GNUC_GNU_INLINE__\n";
        else if (f_switch("strict-aliasing", o.link.strict_aliasing)
                 || f_switch("delete-null-pointer-checks", o.link.delete_null_checks) || f_switch("wrapv", o.link.wrapv)
                 || f_switch("strict-overflow", o.link.wrapv, false) || f_switch("rounding-math", o.link.rounding_math)
                 || f_switch("unsigned-char", o.link.unsigned_char) || f_switch("signed-char", o.link.unsigned_char, false)
                 || f_switch("gnu89-inline", o.gnu89_inline)
                 || f_switch("common", o.link.common)) {
        } else if (a == "-fstack-protector" || a == "-fstack-protector-strong" || a == "-fstack-protector-all"
                   || a == "-fno-stack-protector") {
            ssp_given = true;
            o.link.ssp = a == "-fstack-protector", o.link.ssp_strong = a == "-fstack-protector-strong";
            o.link.ssp_all = a == "-fstack-protector-all";
            if (!Ftl::target_has_stack_protector && a[2] != 'n' && !contains(ignored_hardening, a))
                ignored_hardening.push_back(a);
        } else if (a == "-fhardened") o.link.hardened = true;
        else if (a.starts_with("-fsanitize") || a.starts_with("-fno-sanitize"))
            sanitize_option(a);
        else if (a == "-ftrapv") {
            Ftl::sanitize.checks |= Ftl::SanSignedOverflow;
            Ftl::sanitize.abort |= Ftl::SanSignedOverflow;
        } else if (a == "-fshort-enums" || a == "-fpack-struct" || a.starts_with("-fpack-struct="))
            option_error("FTLC does not support '%s'", a.c_str());
        else if (a.starts_with("-fexec-charset=") || a.starts_with("-finput-charset=")) {
            if (!is_utf8_charset(StringView(a).substr(a.find('=') + 1)))
                option_error("FTLC does not support '%s'", a.c_str());
        } else if (a == "-mexec-model=reactor" || a == "-mexec-model=command") {
            if (Ftl::target_os_unix)
                option_error("'%s' is a WebAssembly option: this ftlc does not write WebAssembly", a.c_str());
            o.reactor = a.ends_with("reactor");
        } else if (Ftl::target_os_windows && (a == "-mwindows" || a == "-mconsole"))
            Ftl::Backend::windows_gui = a == "-mwindows";
        else if (a == "-fx87-long-double" || a == "-fno-x87-long-double")
            o.x87_long_double = a == "-fx87-long-double" ? Options::Tri::On : Options::Tri::Off;
        else if (a == "-fcontracts" || a == "-fno-contracts")
            o.contracts_on = a == "-fcontracts" ? Options::Tri::On : Options::Tri::Off;
        else if (constexpr StringView flag = "-fcontract-evaluation-semantic="; a.starts_with(flag)) {
            static constexpr StringView names[] = {"ignore", "observe", "enforce", "quick_enforce"};
            auto n = std::ranges::find(names, StringView(a).substr(flag.size()));
            if (n == std::end(names)) option_error("'%s': unknown contract evaluation semantic", a.c_str());
            o.contracts = u8(Ftl::ContractIgnore + (n - names));
        } else if (a == "-fstrict-std") Ftl::lex_options.strict_std = true, o.strict_std = true;
        else if (a.starts_with("-ferror-limit=") || a.starts_with("-fmax-errors=")) {
            const char* n = a.c_str() + a.find('=') + 1;
            if (!*n || !std::all_of(n, n + std::strlen(n), [](char ch) { return ch >= '0' && ch <= '9'; }))
                option_error("'%s': expected a number of errors", a.c_str());
            Ftl::diag_set_error_limit(std::atoi(n));
        } else if (a.starts_with("-fmacro-prefix-map=") || a.starts_with("-ffile-prefix-map=")) {
            String m = a.substr(a.find('=') + 1);
            usize eq = m.find('=');
            if (eq == String::npos) option_error("'%s': expected OLD=NEW", a.c_str());
            o.macro_prefix_map.push_back({m.substr(0, eq), m.substr(eq + 1)});
        } else if (a.starts_with("-fprofile-generate") || a.starts_with("-fprofile-use")) {
            o.pgo = a[10] == 'g' ? Options::Pgo::Generate : Options::Pgo::Use;
            usize n = a[10] == 'g' ? 18 : 13;
            if (a.size() > n && a[n] != '=') option_error("unrecognized command-line option '%s'", a.c_str());
            o.profile = a.size() > n ? a.substr(n + 1) : String();
        } else if (a.starts_with("-f")) {
            if (a == "-fno-omit-frame-pointer" || a == "-fomit-frame-pointer") o.link.frame_pointer = a[2] == 'n';
            const AcceptedOption* e = accepted_f_option(a);
            if (StringView p = StringView(a).substr(a.starts_with("-fno-") ? 5 : 2);
                p == "pic" || p == "PIC" || p == "pie" || p == "PIE") {
                o.pic = a[2] == 'n' ? 0 : p[1] == 'I' ? 2 : 1, o.pie = p[2] == 'e' || p[2] == 'E' ? o.pic : 0;
                if (o.pic) note_no_effect(a + " has no effect: FTLC's executables load at a fixed address");
            }
            if (a == "-fopenmp-simd" || a == "-fno-openmp-simd") continue;
            if (a == "-fopenmp" || a == "-fopenacc" || a.starts_with("-fopenmp-"))
                option_error("'%s': FTLC does not support OpenMP or OpenACC", a.c_str());
            if (!e)
                option_error("'%s': not an option FTLC knows (FTLC accepts the -f options it implements and those that "
                             "change nothing in its output)", a.c_str());
            if (e->warn && !contains(ignored_hardening, a)) ignored_hardening.push_back(a);
        }
        else if (a.starts_with("-g") && !a.starts_with("-gz") && !a.starts_with("-gsplit") && !a.starts_with("-gcolumn")
                 && !a.starts_with("-gno-") && !a.starts_with("-grecord") && !a.starts_with("-gstrict")
                 && a != "-gpubnames")
            o.link.debug = a != "-g0";
        else if (a.starts_with("-mtls-dialect=") || a == "-momit-leaf-frame-pointer"
                 || a == "-mno-omit-leaf-frame-pointer"
                 || (Ftl::target_is_x64 && (a == "-mavx256-split-unaligned-load" || a == "-mavx256-split-unaligned-store"
                                            || a == "-mno-avx256-split-unaligned-load"
                                            || a == "-mno-avx256-split-unaligned-store")))
            continue;
        else if (a == "-pie" || a == "-static-pie")
            note_no_effect(a + " has no effect: FTLC's executables load at a fixed address");
        else if (a.starts_with("-g") || a == "-pipe" || a.starts_with("-pedantic") || a == "-m64" || a == "-rdynamic"
                 || a == "-no-pie" || a.starts_with("-static"))
            continue;
        else if (a.starts_with("-x") && (a.size() > 2 || i + 1 < argc)) {
            String l = a.size() > 2 ? a.substr(2) : String(argv[++i]);
            if (l == "c" || l == "c-header" || l == "cpp-output") o.lang = Options::Lang::C;
            else if (l == "c++" || l == "c++-header" || l == "c++-cpp-output") o.lang = Options::Lang::Cxx;
            else if (l == "none") o.lang = Options::Lang::ByExtension;
            else if (l == "assembler") o.lang = Options::Lang::Asm;
            else if (l == "assembler-with-cpp") o.lang = Options::Lang::AsmCpp;
            else option_error("'-x %s': expected c, c++, assembler or assembler-with-cpp", l.c_str());
        } else if (a == "--emit-ir") o.emit_ir = true;
        else if (a.starts_with("-I") && (a.size() > 2 || i + 1 < argc))
            o.include_dirs.push_back(a.size() > 2 ? a.substr(2) : String(argv[++i]));
        else if (a.starts_with("--embed-dir=") || a.starts_with("--embed-directory=")
                 || (a == "--embed-directory" && i + 1 < argc)) {
            String d = a.find('=') != String::npos ? a.substr(a.find('=') + 1) : String(argv[++i]);
            if (!d.empty() && !contains(embed_dirs, canonical_path(d))) embed_dirs.push_back(canonical_path(d));
        } else if (a.starts_with("-D") || a.starts_with("-U")) {
            String d = a.size() > 2 ? a.substr(2) : (i + 1 < argc ? argv[++i] : "");
            if (d.empty()) option_error("'%s': missing macro name", a.c_str());
            {
                usize end = d.find_first_of(a[1] == 'D' ? "=(" : "");
                StringView name = StringView(d).substr(0, end);
                bool ident = !name.empty() && !(name[0] >= '0' && name[0] <= '9');
                for (char ch : name)
                    ident &= Ftl::is_ident_char(ch) || u8(ch) >= 0x80;
                if (!ident) option_error("'%s': macro names must be identifiers", a.c_str());
            }
            if (StringView name = StringView(d).substr(0, d.find('=')); a[1] == 'D' && name == "_FORTIFY_SOURCE" && d != "_FORTIFY_SOURCE=0")
                note_no_effect("-D" + d + " has no effect: FTLC's C library has no fortified functions");
            else if (a[1] == 'D' && name == "_GLIBCXX_ASSERTIONS")
                note_no_effect("-D" + d + " has no effect: FTLC's C++ library has no assertion mode");
            if (a[1] == 'U') {
                o.predefs += "#undef " + d + "\n";
                continue;
            }
            usize eq = d.find('=');
            String name = d.substr(0, eq), val = eq == String::npos ? "1" : d.substr(eq + 1);
            for (char& ch : val)
                if (ch == '\n' || ch == '\r') ch = ' ';
            o.predefs += "#define " + name + " " + val + (val.ends_with('\\') ? "\n\n" : "\n");
        } else if (a == "--time") o.time_phases = true;
        else if (a == "--time=json") o.time_json = true;
        else if (a.starts_with("--facts=")) o.facts = a.substr(8);
        else if (a.starts_with("--pgo-train=")) o.pgo_train = a.substr(12);
        else if (a == "--pgo-train" && i + 1 < argc) o.pgo_train = argv[++i];
        else if (a == "-h" || a == "--help") help();
        else if (a.starts_with("--help=")) {
            static constexpr Pair<StringView, const char*> gcc_topics[] = {{"optimizers", "speed"},
                {"common", "all"}, {"params", "all"}, {"others", "all"}, {"c", "language"}, {"c++", "language"}};
            const char* t = argv[i] + 7;
            for (auto [g, f] : gcc_topics)
                if (g == t) t = f;
            help(t);
        }
        else if (a == "--version" || a == "-V") {
            print_version(stdout);
            if constexpr (Ftl::host_is_experimental)
                std::fputs(Ftl::experimental_host(Ftl::diag_color()).c_str(), stdout);
            std::exit(0);
        } else if (a == "-v") {
            verbose = true;
        } else if (a == "--plugins") {
            list_plugins();
            std::exit(0);
        } else if (a.starts_with("--emit-vscode=")) {
            Ftl::Vscode::emit(a.substr(14));
        } else if (a == "--plugin-trace") Ftl::lex_options.plugin_trace = true, o.plugin_trace = true;
        else if (a.starts_with("--plugin-out=")) o.plugin_out = a.substr(13);
        else if (a == "--cache" || a == "--cache=on" || a == "--cache=off") continue;
        else if (a.starts_with("--color") || a.starts_with("--colour")) {
            if (a.find('=') == String::npos) ++i;
        } else if (a.starts_with("--diagnostics-format=") || a == "--raw-diagnostics") {
        } else if (a == "--all-candidates") Ftl::diag_all_candidates = true;
        else if (a == "--lib-frames") Ftl::diag_lib_frames = true;
        else if (a == "--test-crash" || a == "--test-crash=internal") o.test_crash = a.size() > 12 ? 2 : 1;
        else if (a == "-w") Ftl::diag_set_no_warnings(true);
        else if (a == "--all-warnings") Ftl::diag_set_all_warnings(true);
        else if (a == "--fix" || a == "--fix-dry-run")
            o.fix = a == "--fix" ? Ftl::FixMode::Apply : Ftl::FixMode::DryRun;
        else if (a == "-Wno-implicit-function-declaration" || a == "-Wno-error=implicit-function-declaration")
            Ftl::implicit_decl_off = true;
        else if (a == "-Werror") Ftl::diag_set_werror(true);
        else if (a == "-Wno-error") Ftl::diag_set_werror(false);
        else if (a.starts_with("-Werror=") || a.starts_with("-Wno-error=")) {
            bool on = a[2] == 'e';
            String name = a.substr(on ? 8 : 11);
            if (!Ftl::diag_set_werror(name.c_str(), on) && on) {
                String s = Ftl::diag_warning_suggestion(name.c_str());
                unknown_warnings.push_back("unknown warning option '" + a + "'"
                                           + (s.empty() ? String() : "; did you mean '-Werror=" + s + "'?"));
            }
        }
        else if (a == "-Wfatal-errors") Ftl::diag_set_error_limit(1);
        else if (a == "-Wextra")
            Ftl::diag_set_warning("extra", true);
        else if (a.starts_with("-Wno-plugin-") && Ftl::Plugin::set_warnings(StringView(a).substr(12), false)) {
        } else if (a.starts_with("-Wplugin-") && Ftl::Plugin::set_warnings(StringView(a).substr(9), true)) {
        } else if (a == "-Wno-int-conversion") Ftl::int_conversion_off = true;
        else if (a == "-Wno-unknown-warning-option" || a == "-Wno-unknown-warning" || a == "-Wunknown-warning-option"
                 || a == "-Wunknown-warning")
            unknown_warning_off = a[2] == 'n';
        else if (a.starts_with("-Wno-")) Ftl::diag_set_warning(a.c_str() + 5, false);
        else if (a.starts_with("-W") && !Ftl::diag_set_warning(a.c_str() + 2, true) && a.size() > 2
                 && !Ftl::diag_warning_known(a.c_str() + 2)) {
            String s = Ftl::diag_warning_suggestion(a.c_str() + 2);
            unknown_warnings.push_back("unknown warning option '" + a + "'"
                                    + (s.empty() ? String() : "; did you mean '-W" + s + "'?"));
        } else if (a.starts_with("-W")) continue;
        else if (isa.apply(a)) continue;
        else if (Ftl::target_is_x64 && a.starts_with("-march="))
            option_error("'%s': unknown CPU (for example haswell, x86-64-v3, znver4, native)", a.c_str());
        else if (Ftl::arch_info.arch == Ftl::Arch::A64
                 && (a.starts_with("-march=") || a.starts_with("-mcpu=") || a.ends_with("outline-atomics")))
            continue;
        else if (a.starts_with("-mprefer-vector-width="))
            o.zmm = a == "-mprefer-vector-width=512";
        else if (a.starts_with("-std=") && std_version(a.substr(5)) < 0)
            option_error("'%s': unknown language standard (for example c17, c23, c++20, c++23)", a.c_str());
        else if (a == "-ansi") o.strict_ansi = 3, o.c_before_c23 = true, o.c_stdc_version = 0;
        else if (a.starts_with("-std=")) {
            bool cxx = a.contains("++"), strict = !a.starts_with("-std=gnu");
            o.strict_ansi = cxx ? (o.strict_ansi & 1) | (strict ? 2 : 0) : (o.strict_ansi & 2) | (strict ? 1 : 0);
            (cxx ? cxx_year : o.c_stdc_version) = std_version(a.substr(5));
            o.c_before_c23 = o.c_stdc_version < 202311;
        } else if (a == "-s") continue;
        else if (a == "-pthread") o.predefs.insert(0, "#define _REENTRANT 1\n");
        else if (Ftl::target_is_x64 && a == "-mfpmath=sse") continue;
        else if (takes_value(a) && i + 1 == argc)
            option_error("'%s': missing argument", a.c_str());
        else if (a == "--")
            while (++i < argc) o.inputs.push_back(argv[i]), o.input_langs.push_back(o.lang);
        else if (a == "--param" && i + 1 < argc) ++i;
        else if (a.starts_with("--param=")) continue;
        else if (a == "-shared")
            option_error("'%s': FTLC does not support shared libraries (it writes static executables)",
                         a.c_str());
        else if (a == "-pg" || a == "--coverage")
            option_error("'%s': FTLC does not support profiling or coverage",
                       a.c_str());
        else if (a == "-m32" || a == "-mx32" || a == "-m16")
            option_error("'%s': this ftlc writes %d-bit programs only", a.c_str(), Ftl::arch_info.ptr_size * 8);
        else if (a == "-nostdlib" || a == "-nostdlib++" || a == "-nodefaultlibs" || a == "-nostartfiles")
            option_error("'%s': FTLC does not support it: every program gets FTLC's own C and C++ runtime",
                       a.c_str());
        else if (a[0] == '-' && a.size() > 1) {
            static constexpr StringView known[] = {"--help", "--version", "--fix", "--fix-dry-run", "--time",
                "--diff-opt", "--cache", "--color", "--diagnostics-format", "--facts", "--emit-ir", "--plugins",
                "--plugin-trace", "--plugin-out", "--raw-diagnostics", "--all-candidates", "--lib-frames",
                "--all-warnings", "--pgo-train", "-Wall", "-Wextra", "-Werror", "-Weverything", "-Wperf", "-Winclude",
                "-ferror-limit", "-fstrict-std", "-march", "-std", "-include", "-pthread"};
            String name = a.substr(0, a.find('='));
            Ftl::Suggester s(name.c_str(), name.size());
            for (StringView k : known) s.consider(k.data(), k.size());
            if (s.unique())
                option_error("unrecognized command-line option '%s'; did you mean '%s'?", a.c_str(), s.best());
            option_error("unrecognized command-line option '%s'", a.c_str());
        }
        else o.inputs.push_back(argv[i]), o.input_langs.push_back(o.lang);
    }
    if (o.link.hardened && !ssp_given) o.link.ssp_strong = true;
    if (o.link.hardened && !ssp_given && !Ftl::target_has_stack_protector)
        ignored_hardening.push_back("-fstack-protector-strong (from -fhardened)");
    if (!Ftl::diag_no_warnings()) {
        for (const String& w : link_warnings) Ftl::diag_driver_message(false, w);
        if (!unknown_warning_off)
            for (const String& w : unknown_warnings) Ftl::diag_driver_message(false, w);
        for (const String& h : ignored_hardening)
            Ftl::diag_driver_message(false, h + " is ignored: "
                                                + (!Ftl::target_has_stack_protector && h.starts_with("-fstack-protector")
                                                       ? "stack canaries are not implemented for " + Ftl::target_name()
                                                       : String("FTLC does not implement this hardening")));
        for (const String& w : no_effect) Ftl::diag_driver_message(false, w);
    }
    if (verbose && !getenv("FTLC_LINK_AGAIN")) {
        print_version(o.inputs.empty() ? stdout : stderr);
        if (o.inputs.empty()) std::exit(0);
    }
    if (o.inputs.empty()) usage("no input files", nullptr, true);
    for (usize k = 0; k < o.inputs.size(); ++k) {
        StringView in = o.inputs[k];
        usize slash = in.rfind('/');
        StringView base = slash == StringView::npos ? in : in.substr(slash + 1);
        bool by_ext = o.input_langs[k] == Options::Lang::ByExtension;
        if (!Ftl::target_is_x64 && (o.input_langs[k] >= Options::Lang::Asm || (by_ext && asm_extension(base))))
            Ftl::fatal("'%s': assembly source files are supported on x86-64 only (this ftlc targets %s)", o.inputs[k],
                       Ftl::target_name().c_str());
        if (by_ext && (base.ends_with(".so") || base.contains(".so.") || base.ends_with(".dylib")))
            Ftl::fatal("'%s': FTLC does not support shared libraries", o.inputs[k]);
    }
    for (const String* out : {&o.output, &o.dep_file, &o.facts})
        if (struct stat os{}; (out != &o.output || o.output_set) && *out != "-" && !out->empty()
                              && stat(out->c_str(), &os) == 0 && !S_ISCHR(os.st_mode))
            for (const char* in : o.inputs)
                if (struct stat is{}; stat(in, &is) == 0 && is.st_dev == os.st_dev && is.st_ino == os.st_ino)
                    Ftl::fatal("input file '%s' is the same as output file", in);
    o.quote_count = u32(o.quote_dirs.size());
    o.include_dirs.insert(o.include_dirs.begin(), o.quote_dirs.begin(), o.quote_dirs.end());
    o.include_dirs.insert(o.include_dirs.end(), o.system_dirs.begin(), o.system_dirs.end());
    o.include_dirs.insert(o.include_dirs.end(), o.after_dirs.begin(), o.after_dirs.end());
    {
        auto id = [](const String& d) {
            struct stat s{};
            return stat(d.c_str(), &s) == 0 ? Pair<u64, u64>{s.st_dev, s.st_ino} : Pair<u64, u64>{~0ull, 0};
        };
        usize sys_at = o.include_dirs.size() - o.system_dirs.size() - o.after_dirs.size();
        Vec<Pair<u64, u64>> ids, seen;
        for (const String& d : o.include_dirs) ids.push_back(id(d));
        usize nq = o.quote_count;
        Vec<String> kept;
        for (usize k = 0; k < nq; ++k)
            if (ids[k].first == ~0ull || (std::find(ids.begin() + sys_at, ids.end(), ids[k]) == ids.end()
                                          && !(k + 1 == nq && nq < ids.size() && ids[k] == ids[nq])))
                kept.push_back(std::move(o.include_dirs[k]));
        o.quote_count = u32(kept.size()), o.system_from = o.quote_count;
        for (usize k = nq; k < o.include_dirs.size(); ++k) {
            bool none = ids[k].first == ~0ull;
            if (!none && (contains(seen, ids[k])
                          || (k < sys_at && std::find(ids.begin() + sys_at, ids.end(), ids[k]) != ids.end())))
                continue;
            seen.push_back(ids[k]), kept.push_back(std::move(o.include_dirs[k]));
            if (k < sys_at) o.system_from = u32(kept.size());
        }
        o.include_dirs = std::move(kept);
    }
    Ftl::sanitize.cxx20_shift = true;
    if (cxx_year) {
        if (Ftl::sanitize.checks) Ftl::sanitize.cxx20_shift = cxx_year >= 2020;
        Ftl::diag_set_cxx_std(cxx_year), o.cxx26 = cxx_year >= 2026;
    }
    if (o.contracts_on == Options::Tri::Off || (o.contracts_on == Options::Tri::Default && !o.cxx26)) o.contracts = 0;
    for (usize k = 0; k < o.inputs.size(); ++k)
        if (const char* in = o.inputs[k]; in[0] == '-' && !in[1] && o.input_langs[k] == Options::Lang::ByExtension) {
            if (!o.preprocess) usage("-x c or -x c++ is required when the input is standard input ('-')", nullptr);
            o.input_langs[k] = Options::Lang::C;
        }
    if (!o.inputs.empty()) o.input = o.inputs[0];
    if (o.fix != Ftl::FixMode::Off) Ftl::diag_fix_set_mode(o.fix, o.inputs);
    if constexpr (Ftl::target_is_x64) {
        o.isa = isa.bits();
        o.predefs += isa.extra_predefs();
    }
    if (!level_given && !o.link.debug) {
        bool sources = false, compiled = false;
        for (usize k = 0; k < o.inputs.size(); ++k) {
            Options::Lang l = o.input_langs[k];
            bool source = !is_object_path(o.inputs[k]);
            sources |= source;
            compiled |= source && l != Options::Lang::Asm
                        && (l != Options::Lang::ByExtension || !StringView(o.inputs[k]).ends_with(".s"));
        }
        if (const char* req = getenv("FTLC_REQUIRE_LEVEL"); compiled && req && *req)
            usage("no -O flag (FTLC_REQUIRE_LEVEL is set): add -O0 or -O3", nullptr);
        if (sources) o.opt_level = 3, o.level_default = true;
    }
    if (Ftl::target_has_stack_protector && (o.link.ssp || o.link.ssp_strong || o.link.ssp_all))
        o.predefs.insert(0, o.link.ssp_all ? "#define __SSP_ALL__ 2\n"
                            : o.link.ssp ? "#define __SSP__ 1\n" : "#define __SSP_STRONG__ 3\n");
    if (o.pic)
        o.predefs.insert(0, std::format("#define __pic__ {0}\n#define __PIC__ {0}\n", int(o.pic))
                                + (o.pie ? std::format("#define __pie__ {0}\n#define __PIE__ {0}\n", int(o.pie)) : ""));
    if (o.link.unsigned_char != !Ftl::arch_info.char_signed)
        o.predefs = (o.link.unsigned_char ? "#define __CHAR_UNSIGNED__ 1\n" : "#undef __CHAR_UNSIGNED__\n") + o.predefs;
    return o;
}

struct TextScan {
    Vec<usize> includes;
    Vec<const Ftl::Plugin::Plugin*> scoped, ticked;
    bool unsure = false;
};
TextScan scan_text(StringView src, bool plugins = true) {
    struct Names {
        Vec<const Ftl::Plugin::Plugin*> cands;
        u64 last[4] = {};
        u64 lengths = 0;
    };
    static const Names names = [] {
        Names r;
        for (const Ftl::Plugin::Plugin* p : Ftl::Plugin::all())
            if (p->support_headers[0] || p->collects[0] || p->uses[0] || p->derives[0] || p->attributes[0]
                || p->named_use) {
                usize n = std::strlen(p->name);
                auto c = u8(p->name[n - 1]);
                r.cands.push_back(p);
                r.last[c >> 6] |= u64{1} << (c & 63);
                r.lengths |= u64{1} << min<usize>(n, 63);
            }
        return r;
    }();
    static constexpr auto ident = [] {
        Array<bool, 256> r{};
        for (usize ch = 0; ch < 256; ++ch)
            r[ch] = (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9') || ch == '_'
                || ch == '$' || ch == '\\' || ch >= 0x80;
        return r;
    }();
    plugins = plugins && !names.cands.empty();
    const char* b = src.data();
    usize n = src.size();
    const char* e = b + n;
    usize nc = names.cands.size();
    struct Part {
        Vec<usize> includes;
        Vec<u8> spelled;
        bool unsure = false;
    };
    auto scan = [&](usize from, usize to, Part& r) {
        if (plugins) r.spelled.resize(nc);
        for (const char* q = b + from;
             (q = plugins ? Ftl::find_byte(q, b + to, '#', ':', '`') : Ftl::find_byte(q, b + to, '#')) < b + to; ++q) {
            if (*q == '#') {
                const char* d = q + 1;
                while (d < e && (*d == ' ' || *d == '\t')) ++d;
                if (usize(e - d) >= 7 && std::memcmp(d, "include", 7) == 0)
                    r.includes.push_back(usize(d - 1 - b));
                continue;
            }
            bool tick = *q == '`';
            if (!tick && (q + 1 == e || q[1] != ':')) continue;
            const char* end = q;
            bool newline = false;
            if (!tick)
                for (; end > b; --end) {
                    char ch = end[-1];
                    if (ch == '\n') newline = true;
                    else if (ch != ' ' && ch != '\t' && ch != '\r' && ch != '\f' && ch != '\v' && ch != '\\') break;
                }
            q += !tick && q + 1 < b + to;
            if (end == b) continue;
            auto c = u8(end[-1]);
            if (!tick && c == '/' && end - b >= 2 && end[-2] == '*') r.unsure = true;
            if (newline && !r.unsure) {
                const char* line = end;
                while (line > b && line[-1] != '\n')
                    --line;
                if (StringView(line, usize(end - line)).find("//") != StringView::npos) r.unsure = true;
            }
            if (!(names.last[c >> 6] >> (c & 63) & 1)) continue;
            const char* w = end - 1;
            while (w > b && end - w < 63 && ident[u8(w[-1])])
                --w;
            auto len = usize(end - w);
            if (len >= 63 || !(names.lengths >> len & 1)) continue;
            StringView word(w, len);
            if (word.find('\\') != StringView::npos) r.unsure = true;
            for (usize i = 0; i < nc; ++i)
                if (word == names.cands[i]->name) r.spelled[i] |= tick ? 2 : 1;
        }
    };
    constexpr usize chunk = usize{256} << 10;
    Vec<Part> parts(1);
    if (n < 4 * chunk || Ftl::jobs() <= 1) {
        scan(0, n, parts[0]);
    } else {
        usize k = (n + chunk - 1) / chunk;
        parts.resize(k);
        Vec<u32> order = Ftl::iota_order(k);
        Ftl::parallel_for(order, n / 64 * Ftl::work_ns, [&](u32 i) { scan(i * chunk, min(n, (i + 1) * chunk), parts[i]); });
    }
    TextScan r;
    for (const Part& part : parts) r.includes.insert(r.includes.end(), part.includes.begin(), part.includes.end());
    for (usize i = 0; plugins && i < nc; ++i) {
        u8 any = 0;
        for (const Part& part : parts) any |= part.spelled[i];
        if (any & 1) r.scoped.push_back(names.cands[i]);
        if (any & 2) r.ticked.push_back(names.cands[i]);
    }
    for (const Part& part : parts) r.unsure |= part.unsure;
    return r;
}
Vec<usize> include_offsets(StringView src) { return scan_text(src, false).includes; }

bool includes_intrinsics(StringView src, const Vec<usize>& offsets) {
    if constexpr (!Ftl::target_has_x86_vector_ops) return false;
    static const char* const headers[] = {"immintrin.h", "x86intrin.h", "emmintrin.h", "xmmintrin.h", "pmmintrin.h",
        "tmmintrin.h", "smmintrin.h", "nmmintrin.h", "wmmintrin.h", "cpuid.h", "x86gprintrin.h", "mmintrin.h"};
    for (usize i : offsets) {
        usize a = src.find_first_of("<\"\n", i + 8);
        if (a == StringView::npos || src[a] == '\n') continue;
        StringView h = src.substr(a + 1, src.find(src[a] == '<' ? '>' : '"', a + 1) - a - 1);
        for (const char* x : headers)
            if (h == x) return true;
    }
    return false;
}
bool has_quoted_include(StringView src, const Vec<usize>& offsets) {
    if (src.find("embed") != StringView::npos || src.find("__has_include") != StringView::npos) return true;
    for (usize i : offsets) {
        usize k = i + 8;
        if (src.substr(k, 5) == "_next") k += 5;
        while (k < src.size() && (src[k] == ' ' || src[k] == '\t')) ++k;
        if (k < src.size() && src[k] != '<') return true;
    }
    return false;
}
bool may_include_intrinsics(StringView src, bool include_dirs, StringView predefs) {
    if (include_dirs || predefs.find("#include \"") != StringView::npos) return true;
    Vec<usize> offsets = include_offsets(src);
    return includes_intrinsics(src, offsets) || has_quoted_include(src, offsets);
}

struct PreludeSelection {
    Vec<StringView> headers;
    TextScan scan;
    bool all = false;
};
void add_implied_algorithm_header(StringView src, Vec<StringView>& headers) {
    static constexpr StringView via[] = {"iostream", "ostream", "istream", "sstream", "fstream", "format", "print",
        "iomanip", "syncstream", "spanstream", "chrono", "thread", "regex", "complex", "valarray", "filesystem"};
    bool streams = false;
    for (StringView h : headers) {
        if (h == "algorithm") return;
        streams = streams || contains(via, h);
    }
    if (!streams) return;
    static constexpr StringView algos[] = {"adjacent_find", "all_of", "any_of", "binary_search", "clamp", "copy_if",
        "count", "count_if", "equal_range", "find", "find_end", "find_first_of", "find_if", "find_if_not", "for_each",
        "generate", "generate_n", "includes", "inplace_merge", "is_heap", "is_heap_until", "is_partitioned",
        "is_permutation", "is_sorted", "is_sorted_until", "lexicographical_compare_three_way", "lower_bound",
        "make_heap", "max_element", "merge", "min_element", "minmax", "minmax_element", "next_permutation", "none_of",
        "nth_element", "partial_sort", "partial_sort_copy", "partition_copy", "partition_point", "pop_heap",
        "prev_permutation", "push_heap", "remove", "remove_copy", "remove_copy_if", "remove_if", "replace",
        "replace_copy", "replace_copy_if", "replace_if", "reverse_copy", "rotate", "rotate_copy", "sample", "search",
        "search_n", "set_difference", "set_intersection", "set_symmetric_difference", "set_union", "shuffle",
        "sort_heap", "transform", "unique", "unique_copy", "upper_bound"};
    static_assert(std::is_sorted(std::begin(algos), std::end(algos)));
    static constexpr auto sig = [](StringView w) { return (w.size() * 5 + u8(w[0]) * 3 + u8(w.back())) & 63; };
    static constexpr u64 sig_mask = [] {
        u64 m = 0;
        for (StringView w : algos) m |= u64{1} << sig(w);
        return m;
    }();
    auto named = [&](usize at, usize e) {
        StringView w = src.substr(at, e - at);
        return w.size() >= 4 && ((sig_mask >> sig(w)) & 1) && std::binary_search(std::begin(algos), std::end(algos), w);
    };
    bool found = false;
    const char* b = src.data();
    const char* e = b + src.size();
    for (const char* q = b; !found && (q = Ftl::find_byte(q, e, ':')) + 1 < e; q += 2)
        if (q[1] == ':') {
            const char *s = q, *n = q + 2;
            while (s > b && std::isspace(u8(s[-1]))) --s;
            if (s - b < 3 || s[-1] != 'd' || s[-2] != 't' || s[-3] != 's') continue;
            while (n < e && std::isspace(u8(*n))) ++n;
            const char* w = n;
            while (w < e && Ftl::is_ident_char(*w)) ++w;
            found = named(n - b, w - b);
        }
    if (!found && src.find("using namespace std") != StringView::npos)
        for (usize at = 0; !found && (at = src.find('(', at)) != StringView::npos; ++at) {
            usize w_end = at;
            while (w_end > 0 && (src[w_end - 1] == ' ' || src[w_end - 1] == '\t')) --w_end;
            usize s = w_end;
            while (s > 0 && Ftl::is_ident_char(src[s - 1])) --s;
            if (s == w_end || (s > 0 && (src[s - 1] == '.' || src[s - 1] == '>' || src[s - 1] == ':'))) continue;
            found = named(s, w_end);
        }
    if (found) headers.push_back("algorithm");
}

[[gnu::noinline]] void headers_through(StringView src, const Vec<usize>& includes, Vec<StringView>& headers) {
    //@names-reported
    static constexpr struct {
        StringView h, from[5], words[10];
    } vias[] = {{"deque", {"regex"}, {"deque"}},
        {"@wregex", {"regex"},
         {"basic_regex", "wregex", "regex_iterator", "wcregex_iterator", "wsregex_iterator", "regex_token_iterator",
          "wcregex_token_iterator", "wsregex_token_iterator", "wcmatch", "wsmatch"}},
        {"@wregex", {"regex"}, {"wcsub_match", "wssub_match", "match_results", "pmr"}},
        {"memory", {"thread", "barrier", "stop_token"}, {"unique_ptr", "make_unique", "make_unique_for_overwrite"}},
        {"memory", {"future", "condition_variable", "chrono", "filesystem", "regex"},
         {"unique_ptr", "make_unique", "shared_ptr", "make_shared", "weak_ptr", "shared_from_this", "enable_shared_from_this",
          "make_unique_for_overwrite", "make_shared_for_overwrite", "allocate_shared"}}};
    //@end
    static constexpr u32 lengths = [] {
        u32 m = 0;
        for (const auto& v : vias)
            for (StringView f : v.from) m |= f.empty() ? 0 : 1u << f.size();
        return m;
    }();
    if (none_of(headers, [](StringView i) { return i.size() < 32 && (lengths >> i.size() & 1); })) return;
    StringView text = src.substr(includes.empty() ? 0 : includes[0]);
    auto named = [&](StringView w) {
        for (usize at = w.empty() ? StringView::npos : text.find(w); at != StringView::npos; at = text.find(w, at + 1))
            if ((at == 0 || !Ftl::is_ident_char(text[at - 1]))
                && (at + w.size() == text.size() || !Ftl::is_ident_char(text[at + w.size()])))
                return true;
        return false;
    };
    for (const auto& v : vias) {
        bool via = false, has = false;
        for (StringView i : headers) {
            has |= i.size() == v.h.size() && i == v.h;
            for (StringView f : v.from) via |= !f.empty() && f.size() == i.size() && f == i;
        }
        if (via && !has && any_of(v.words, named)) headers.push_back(v.h);
    }
}

[[gnu::noinline]] bool names_contracts(StringView src) {
    if (src.find("##") != StringView::npos) return true;
    auto part = [&](usize i) { return i < src.size() && Ftl::is_ident_char(src[i]); };
    for (StringView w : {"pre", "post", "contract_assert"})
        for (usize at = src.find(w); at != StringView::npos; at = src.find(w, at + 1))
            if (!part(at - 1) && !part(at + w.size())) return true;
    return false;
}
[[gnu::noinline]] void name_wide_streams(StringView src, Vec<StringView>& headers) {
    //@names-reported
    static constexpr StringView files[] = {"ofstream", "ifstream", "fstream", "filebuf"},
                                objects[] = {"cout", "cin", "cerr", "clog"},
                                streams[] = {"ostream",   "istream",       "iostream",      "ios",
                                             "stream",    "ostringstream", "istringstream", "stringstream",
                                             "stringbuf", "osync",         "syncbuf",       "span",
                                             "ospan",     "ispan",         "buffer_convert"};
    //@end
    const char *b = src.data(), *e = b + src.size();
    auto starts = [&](const char* q) { return q == b || !Ftl::is_ident_char(q[-1]); };
    bool wide = false, file = false, object = false, prim = false;
    auto makes_stream = [&](const char* q) {
        while (q < e && Ftl::is_ident_char(*q)) ++q;
        if (q == e || *q != '<') return 1;
        int depth = 0;
        String args;
        for (; q < e && *q != ';' && *q != '{'; ++q)
            if (*q == '<') ++depth, args += *q;
            else if (*q == '>' && --depth == 0) break;
            else if (*q != ' ') args += *q;
        if (args == "<char" || args == "<char,char_traits<char>" || args == "<char,std::char_traits<char>") return 1;
        while (++q < e && *q == ' ') {}
        return q >= e || (*q != '&' && *q != '*' && !StringView(q, usize(e - q)).starts_with("::sentry"))
                   ? 2 : 0;
    };
    auto look = [&](const char* q, bool w) {
        StringView name(q, usize(e - q));
        auto in = [&](const auto& list) {
            return any_of(list, [&](StringView s) { return name.starts_with(s); });
        };
        const bool pasted = name.starts_with("##") || name.starts_with(" ##");
        if (!w && !pasted) {
            int m = name.starts_with("string<") || name.starts_with("string_view") ? 0 : makes_stream(q);
            if (m < 2) return void(prim |= m && in(streams));
        }
        file |= pasted || in(files);
        object |= w && (pasted || in(objects));
        wide = wide || file || object || in(streams);
    };
    for (usize i = src.find("basic_"); i != StringView::npos; i = src.find("basic_", i + 1))
        if (starts(b + i)) look(b + i + 6, false);
    for (const char* q = b; (q = Ftl::find_byte(q, e, 'w')) < e; ++q)
        if (starts(q)) look(q + 1, true);
    if (wide || prim) headers.push_back("&wprim");
    if (wide) headers.push_back("&wide");
    if (file) headers.push_back("&wfile");
    if (object) headers.push_back("&wcio");
}
[[gnu::noinline]] bool names_wide_text(StringView src) {
    //@names-reported
    static constexpr StringView words[] = {"char_t",      "string",      "format_",   "ostream", "istream",
                                           "iostream",    "ios",         "cout",      "cerr",    "clog",
                                           "cin",         "ofstream",    "ifstream",  "fstream", "osyncstream",
                                           "ospanstream", "ispanstream", "spanstream"},
                                literals[] = {"\"", "'", "R\"", "##", " ##", ","};
    if (src.contains("make_wformat_args")) return true;
    //@end
    const char *b = src.data(), *e = b + src.size();
    auto named = [&](char first, Span<const StringView> after) {
        for (const char* q = b; (q = Ftl::find_byte(q, e, first)) < e; ++q)
            if (q == b || !Ftl::is_ident_char(q[-1]))
                for (StringView rest(q + 1, usize(e - q - 1)); StringView w : after)
                    if (rest.starts_with(w)) return true;
        return false;
    };
    return named('w', words) || named('L', std::span(literals, src.contains("##") ? 6 : 5));
}

PreludeSelection prelude_selection(StringView src, TextScan* scanned, bool cxx) {
    PreludeSelection sel;
    sel.scan = scanned ? std::move(*scanned) : scan_text(src);
    UnorderedSet<StringView> seen;
    for (usize i : sel.scan.includes) {
        usize a = src.find_first_of("<\"\n", i + 8);
        if (a == StringView::npos) break;
        if (src[a] == '\n') continue;
        usize b = src.find_first_of(">\"\n", a + 1);
        if (b == StringView::npos) break;
        StringView h = src.substr(a + 1, b - a - 1);
        if (h == "bits/stdc++.h") sel.all = true;
        if (seen.insert(h).second) sel.headers.push_back(h);
        bool tg = h == "tgmath.h" || h == "ctgmath";
        if ((tg || h == "complex.h" || h == "ccomplex") && seen.insert("complex").second) sel.headers.push_back("complex");
        if (tg && seen.insert("cmath").second) sel.headers.push_back("cmath");
        if (h == "ftl/debug.h")
            for (StringView d : {"format", "sstream", "cstring", "cstdio"})
                if (seen.insert(d).second) sel.headers.push_back(d);
        if (h == "ftl/sha256.h")
            for (StringView d : {"array", "string", "string_view"})
                if (seen.insert(d).second) sel.headers.push_back(d);
    }
    bool dunder_import = false;
    bool look = cxx || !Ftl::Plugin::all().empty();
    for (usize i = 0; look && !sel.all && (i = src.find("import", i)) != StringView::npos;) {
        dunder_import |= i >= 2 && src[i - 1] == '_' && src[i - 2] == '_';
        usize b = i;
        while (b > 0 && (src[b - 1] == ' ' || src[b - 1] == '\t')) --b;
        i = src.find_first_not_of(" \t", i + 6);
        if (i == StringView::npos) break;
        if ((b == 0 || src[b - 1] == '\n') && src.substr(i, 3) == "std") sel.all = true;
    }
    if (!sel.all && cxx && src.find("__load") != StringView::npos)
        for (StringView h : {"string_view", "array", "optional", "span"})
            if (seen.insert(h).second) sel.headers.push_back(h);
    if (!sel.all && dunder_import)
        for (const Ftl::Plugin::Plugin* p : Ftl::Plugin::all())
            if (p->providers[0])
                for (const char* h : p->support_headers)
                    if (h && seen.insert(h).second) sel.headers.push_back(h);
    i8 attrs = -1;
    for (const Ftl::Plugin::Plugin* p : Ftl::Plugin::all()) {
        if (sel.all || !(p->support_headers[0] || p->collects[0] || p->uses[0])) continue;
        bool used = contains(sel.scan.ticked, p);
        if (!used && contains(sel.scan.scoped, p)) {
            if (attrs < 0)
                attrs = src.find("[[") != StringView::npos || src.find("__collect") != StringView::npos;
            used = attrs || p->named_use;
        }
        if (!used) continue;
        Vec<const Ftl::Plugin::Plugin*> with{p};
        Ftl::Plugin::add_uses(with);
        for (const Ftl::Plugin::Plugin* q : with)
            for (const char* h : q->support_headers)
                if (h && seen.insert(h).second) sel.headers.push_back(h);
        if (p->collects[0] && seen.insert("span").second) sel.headers.push_back("span");
    }
    if (!cxx) return sel;
    if (Ftl::lex_options.contracts && names_contracts(src) && seen.insert("contracts").second) sel.headers.push_back("contracts");
    if (!sel.all) add_implied_algorithm_header(src, sel.headers);
    if (!sel.all && !seen.contains("unordered_map") && !seen.contains("unordered_set") && seen.contains("functional")
        && (src.find("unordered_") != StringView::npos || src.find("boyer_moore") != StringView::npos))
        sel.headers.push_back("unordered_map");
    if (!sel.all) headers_through(src, sel.scan.includes, sel.headers);
    if (!sel.all && seen.contains("codecvt")) sel.headers.push_back("locale");
    if (!sel.all && !seen.contains("ranges")
        && any_of(sel.headers, [](StringView h) {
               for (StringView c : {"string_view", "span", "iterator", "memory", "generator", "vector", "string", "deque", "list",
                                    "forward_list", "map", "set", "unordered_map", "unordered_set"})
                   if (h == c) return true;
               return false;
           })
        && (src.find("ranges::") != StringView::npos || src.find("std::ranges;") != StringView::npos))
        sel.headers.push_back("ranges");
    if (!sel.all && !seen.contains("streambuf")
        && (seen.contains("iostream") || seen.contains("istream") || seen.contains("ostream"))
        && src.find("rdbuf") != StringView::npos)
        sel.headers.push_back("streambuf");
    if (!sel.all && !seen.contains("system_error")
        && any_of(sel.headers, [](StringView h) {
               return h == "ios" || h == "iostream" || h == "istream" || h == "ostream" || h == "sstream" || h == "streambuf";
           })
        && (src.find("error_c") != StringView::npos || src.find("io_errc") != StringView::npos
            || src.find("iostream_category") != StringView::npos))
        sel.headers.push_back("system_error");
    if (!sel.all && seen.contains("memory") && !seen.contains("atomic") && src.find("atomic") != StringView::npos)
        sel.headers.push_back("atomic");
    if (!sel.all && seen.contains("chrono") && !seen.contains("format") && !seen.contains("print")
        && (src.find("format(") != StringView::npos || src.find("formatter<") != StringView::npos))
        sel.headers.push_back("format");
    bool alloc = false, call = false;
    for (usize i = src.find("allocat"); !alloc && i != StringView::npos; i = src.find("allocat", i + 1)) {
        StringView before = src.substr(0, i), w = src.substr(i);
        usize j = i + 8;
        while (j < src.size() && (src[j] == ' ' || src[j] == '\t')) ++j;
        alloc = w.starts_with("allocator_arg")
            || (w.starts_with("allocator") && (before.ends_with("uses_") || before.ends_with("using_")));
        if (w.starts_with("allocator<")) {
            auto trim = [](StringView s) {
                while (!s.empty() && (s.back() == ' ' || s.back() == '\t' || s.back() == '\n' || s.back() == '\r')) s.remove_suffix(1);
                return s;
            };
            auto word = [](StringView s) {
                usize k = s.size();
                while (k > 0 && Ftl::is_ident_char(s[k - 1])) --k;
                return s.substr(k);
            };
            auto drop = [&](StringView s, StringView x) { return trim(s.substr(0, s.size() - x.size())); };
            StringView b = trim(before.ends_with("std::") ? before.substr(0, before.size() - 5) : before);
            if (before.ends_with("std::") && b.ends_with("::")) b = trim(b.substr(0, b.size() - 2));
            for (StringView x = word(b); x == "public" || x == "private" || x == "protected" || x == "virtual"; x = word(b))
                b = drop(b, x);
            if (b.ends_with(':') && !b.ends_with("::")) {
                StringView n = word(b = drop(b, ":"));
                if (n == "final") n = word(b = drop(b, n));
                StringView k = word(drop(b, n));
                alloc |= !n.empty() && (k == "struct" || k == "class");
            }
        }
        if (!call && w.starts_with("allocate") && j < src.size() && src[j] == '(')
            call = true, alloc |= src.find("value_type") != StringView::npos || src.find("allocator<") != StringView::npos;
    }
    if (alloc || src.find("pmr::") != StringView::npos) sel.headers.push_back("@alloc");
    bool streams = sel.all;
    //@names-reported
    for (StringView h : {"iostream", "sstream", "fstream", "iomanip", "ostream", "istream", "ios", "streambuf", "locale", "iterator",
                         "filesystem", "syncstream", "spanstream"})
        streams = streams || contains(sel.headers, h);
    //@end
    if (streams) name_wide_streams(src, sel.headers);
    if (contains(sel.headers, "&wprim") && !contains(sel.headers, "locale"))
        sel.headers.push_back("locale");
    bool fmt = sel.all;
    for (StringView h : {"format", "print", "chrono"}) fmt = fmt || contains(sel.headers, h);
    if (fmt && names_wide_text(src)) sel.headers.push_back("&wfmt");
    return sel;
}

void lex_prelude(const PreludeSelection& sel, bool cxx, Ftl::LexResult& lx) {
    for (auto [names, text] : Ftl::prelude_sections())
        if ((cxx || names.starts_with("-c")) && Ftl::prelude_section_wanted(names, sel.headers, cxx && sel.all))
            Ftl::lex(text, lx);
}

Pair<const void*, usize> library_image() {
    const char* path = Ftl::debug_env().libimage;
    if (!path) return {Ftl::lib_image, Ftl::lib_image_size};
    if (!*path) return {nullptr, 0};
    auto* img = new String;
    if (!Ftl::read_regular_file(path, *img)) return {nullptr, 0};
    return {img->data(), img->size()};
}

struct Unit {
    String path;
    String shown;
    String src;
    String target = Ftl::target_name();
    String predefs;
    Vec<String> include_dirs;
    u64 isa = 0;
    i64 c_stdc_version = 202311;
    Vec<Pair<String, String>> macro_prefix_map;
    Vec<String> headers;
    String defs, undefs;
    bool c_before_c23 = false, gnu89_inline = false, zmm = false;
    u8 contracts = 0;
    u32 quote_count = 0;
    int opt_level = 0;
    bool fresh = false;
    i8 x87_long_double = 0;
    bool cxx = true;
    bool strict_std = false;
    bool cxx26 = false;
    bool no_warnings = false;
    LinkFlags link;
    bool summarized = false;
    bool member = false;
};

struct LinkFlagField {
    const char* key;
    bool LinkFlags::*flag;
    bool inverted;
};
constexpr LinkFlagField link_flag_fields[] = {
    {"nosa", &LinkFlags::strict_aliasing, true}, {"nonull", &LinkFlags::delete_null_checks, true},
    {"wrapv", &LinkFlags::wrapv, false},         {"frm", &LinkFlags::rounding_math, false},
    {"uchar", &LinkFlags::unsigned_char, false}, {"debug", &LinkFlags::debug, false},
    {"ssp", &LinkFlags::ssp, false},             {"sspstrong", &LinkFlags::ssp_strong, false},
    {"sspall", &LinkFlags::ssp_all, false},      {"hardened", &LinkFlags::hardened, false},
    {"common", &LinkFlags::common, false},
    {"fp", &LinkFlags::frame_pointer, false},
};

void code_flags(const Options& opt) {
    const LinkFlags& l = opt.link;
    Ftl::lex_options.optimize = opt.opt_level > 0, Ftl::lex_options.optimize_size = opt.opt_level == 2, Ftl::lex_options.hardened = l.hardened;
    Ftl::stack_protector = Ftl::target_has_stack_protector ? (l.ssp_all ? 3 : l.ssp_strong ? 2 : l.ssp ? 1 : 0) : 0;
    Ftl::plain_char_signed = !l.unsigned_char, Ftl::signed_wrap = l.wrapv;
    Ftl::rounding_math = l.rounding_math;
}

bool runtime_library(StringView n) {
    if (n.starts_with(':')) {
        n.remove_prefix(n.starts_with(":lib") ? 4 : 1);
        if (usize so = n.find(".so"); so != StringView::npos) n = n.substr(0, so);
        else if (n.ends_with(".a")) n.remove_suffix(2);
    }
    for (StringView r : {"c", "m", "pthread", "dl", "rt", "util", "anl", "resolv", "mvec", "c_nonshared",
                         "pthread_nonshared", "stdc++", "supc++", "stdc++fs", "stdc++exp", "c++", "c++abi", "atomic",
                         "gcc", "gcc_s", "gcc_eh", "ssp", "ssp_nonshared", "gcov", "ubsan"})
        if (n == r) return true;
    return false;
}

Options::Lang input_lang(const Options& opt, StringView path, usize k = 0) {
    for (; k < opt.inputs.size(); ++k)
        if (StringView(opt.inputs[k]) == path) {
            if (opt.input_langs[k] != Options::Lang::ByExtension) return opt.input_langs[k];
            break;
        }
    if (int a = asm_extension(path)) return a == 1 ? Options::Lang::Asm : Options::Lang::AsmCpp;
    bool c = path.ends_with(".c") || path.ends_with(".i") || path.ends_with(".h");
    return c ? Options::Lang::C : Options::Lang::Cxx;
}

}
int compile(Options& opt, Vec<Unit>* units, const char* object);
namespace {

String asm_for_cpp(StringView s) {
    static constexpr StringView directives[] = {"include", "include_next", "define", "undef", "if", "ifdef", "ifndef",
        "elif", "elifdef", "elifndef", "else", "endif", "error", "warning", "line", "pragma", ""};
    String out;
    bool directive = false, comment = false;
    for (StringView line : Ftl::split(s, '\n')) {
        StringView t = Ftl::asm_trim(line);
        if (!directive && !comment && t.starts_with('#')) {
            StringView w = Ftl::asm_trim(t.substr(1));
            w = w.substr(0, w.find_first_not_of("abcdefghijklmnopqrstuvwxyz_"));
            directive = contains(directives, w) && !(w.empty() && t.size() > 1);
            if (!directive) line = {};
        }
        char quote = 0;
        for (usize k = 0; k < line.size(); ++k) {
            char c = line[k];
            if (comment) comment = !(c == '/' && k > 0 && line[k - 1] == '*');
            else if (quote && c == '\\' && k + 1 < line.size()) out += c, ++k;
            else if (quote) quote = c == quote ? 0 : quote;
            else if (c == '"') quote = c;
            else if (c == '/' && k + 1 < line.size() && (line[k + 1] == '/' || line[k + 1] == '*')) {
                if (line[k + 1] == '/') k = line.size();
                else comment = true, out += c, c = line[++k];
            } else if (c == '#' && !directive) break;
            else if (c == '$') {
                out += "__FTL_DOLLAR__ ";
                continue;
            }
            if (k < line.size()) out += line[k];
        }
        directive = directive && line.ends_with('\\');
        out += '\n';
    }
    return out;
}

String asm_main_lines(StringView pp, StringView path) {
    String out;
    u32 line = 1;
    for (StringView l : Ftl::split(pp, '\n')) {
        if (l.starts_with("# ") && l.size() > 2 && l[2] >= '0' && l[2] <= '9') {
            u32 n = u32(std::strtoul(String(l.substr(2)).c_str(), nullptr, 10));
            usize q = l.find('"');
            if (q != StringView::npos && l.substr(q + 1).starts_with(path)
                && l.substr(q + 1 + path.size()).starts_with('"'))
                for (; line < n; ++line) out += '\n';
            continue;
        }
        out += l, out += '\n', ++line;
    }
    return out;
}

String asm_as_c(StringView s) {
    String out = "__asm__(\".ftl_assembly_file;\"";
    for (StringView line : Ftl::split(s, '\n')) {
        out += '"';
        for (char c : line)
            if (c == '"' || c == '\\') out += '\\', out += c;
            else if (u8(c) < ' ' && c != '\t')
                out += "\\0", out += char('0' + (c >> 3)), out += char('0' + (c & 7));
            else out += c;
        out += "\\n\"\n";
    }
    return out + ");\n";
}

Vec<String> asm_reads;

String asm_preprocess(const Options& opt, const char* path, StringView text, bool markers) {
#if defined(__wasi__)
    static_cast<void>(opt), static_cast<void>(text), static_cast<void>(markers);
    Ftl::fatal("'%s': .S files are not available in the WebAssembly ftlc", path);
#else
    String tmp = Ftl::temp_root() + "/ftlc-asm-XXXXXX";
    int fd = mkstemp(tmp.data());
    if (fd < 0) Ftl::fatal("'%s': cannot create a temporary file: %s", path, std::strerror(errno));
    close(fd);
    String reads = tmp + ".reads", out;
    pid_t pid = Ftl::Run::fork_child();
    if (pid == 0) {
        Options c = opt;
        c.preprocess = true, c.linemarkers = markers, c.deps = c.compile_only = c.syntax_only = c.assembly = false;
        c.output = tmp, c.output_set = true, c.input = path;
        c.predefs += "#define __ASSEMBLER__ 1\n";
        Vec<Unit> units(1);
        units[0].path = path, units[0].src = asm_for_cpp(text);
        included_text_filter = asm_for_cpp;
        String said;
        Ftl::diag_capture(&said);
        Ftl::Track::Recorder own;
        if (!Ftl::Track::recorder) Ftl::Track::recorder = &own;
        int status = compile(c, &units, tmp.c_str());
        if (Ftl::Track::Recorder* r = Ftl::Track::recorder; status == 0) {
            String rec = std::to_string(said.size()) + '\n' + said;
            for (const Ftl::Track::Entry& e : r->entries) rec += String(1, e.kind) + e.path + '\0' + e.value + '\0';
            if (FILE* f = std::fopen(reads.c_str(), "wb")) std::fwrite(rec.data(), 1, rec.size(), f), std::fclose(f);
        }
        std::fflush(nullptr);
        _exit(status);
    }
    int ws = 0;
    bool ok = pid > 0 && waitpid(pid, &ws, 0) == pid && WIFEXITED(ws) && WEXITSTATUS(ws) == 0;
    ok = ok && Ftl::read_regular_file(tmp, out);
    if (String rec; ok && Ftl::read_regular_file(reads, rec)) {
        usize said = std::strtoull(rec.c_str(), nullptr, 10), from = rec.find('\n') + 1;
        Ftl::diag_captured(StringView(rec).substr(from, said));
        rec.erase(0, from + said);
        for (usize at = 0, z; at < rec.size(); at = z + 1) {
            usize p = rec.find('\0', at);
            z = rec.find('\0', p + 1);
            if (rec[at] == Ftl::Track::Read) asm_reads.emplace_back(StringView(rec).substr(at + 1, p - at - 1));
            Ftl::Track::add(static_cast<Ftl::Track::Kind>(rec[at]), StringView(rec).substr(at + 1, p - at - 1),
                            rec.substr(p + 1, z - p - 1));
        }
    }
    unlink(tmp.c_str()), unlink(reads.c_str());
    if (!ok) std::exit(1);
    String result;
    usize from = 0;
    for (usize at; (at = out.find("__FTL_DOLLAR__ ", from)) != String::npos; from = at + 15)
        result.append(out, from, at - from) += '$';
    result.append(out, from);
    return result;
#endif
}

Unit unit_from_source(const Options& opt, const char* path, const Vec<String>* dirs = nullptr, usize k = 0) {
    Unit u;
    StringView in(path);
    u.no_warnings = Ftl::diag_no_warnings();
    u.path = canonical_path(path);
    u.shown = std::strcmp(path, "-") == 0 ? "<stdin>" : path;
    u.src = read_source(path);
    u.predefs = opt.predefs;
    if (dirs) u.include_dirs = *dirs;
    else
        for (const String& d : opt.include_dirs) u.include_dirs.push_back(canonical_path(d));
    u.quote_count = opt.quote_count;
    Options::Lang lang = input_lang(opt, in, k);
    u.cxx = lang == Options::Lang::Cxx;
    if (lang >= Options::Lang::Asm)
        u.src = asm_as_c(lang == Options::Lang::Asm ? u.src
                                                    : asm_main_lines(asm_preprocess(opt, path, u.src, true), path));
    if (opt.strict_ansi & (u.cxx ? 2 : 1)) u.predefs.insert(0, "#define __STRICT_ANSI__ 1\n");
    u.c_stdc_version = opt.c_stdc_version, u.c_before_c23 = opt.c_before_c23, u.gnu89_inline = opt.gnu89_inline;
    u.x87_long_double = i8(opt.x87_long_double), u.zmm = opt.zmm, u.macro_prefix_map = opt.macro_prefix_map;
    u.strict_std = opt.strict_std;
    u.cxx26 = opt.cxx26, u.contracts = u.cxx ? opt.contracts : 0;
    u.opt_level = opt.opt_level;
    u.isa = opt.isa;
    u.link = opt.link;
    return u;
}

void put_field(String& out, const char* key, StringView v) {
    out += String(key) + " " + std::to_string(v.size()) + "\n";
    out.append(v);
    out += '\n';
}

String serialize_unit(const Unit& u) {
    String out = "ftlc-unit 1\n";
    put_field(out, "path", u.path);
    if (!u.shown.empty() && u.shown != u.path) put_field(out, "file", u.shown);
    put_field(out, "target", u.target);
    put_field(out, "lang", u.cxx ? "c++" : "c");
    put_field(out, "opt", std::to_string(u.opt_level));
    put_field(out, "isa", std::to_string(u.isa));
    put_field(out, "strict", u.strict_std ? "1" : "0");
    if (u.no_warnings) put_field(out, "nowarn", "1");
    if (u.cxx26) put_field(out, "cxx26", "1");
    if (u.contracts) put_field(out, "contracts", std::to_string(u.contracts));
    for (const LinkFlagField& f : link_flag_fields)
        if (u.link.*f.flag != LinkFlags{}.*f.flag) put_field(out, f.key, u.link.*f.flag != f.inverted ? "1" : "0");
    if (Ftl::sanitize.checks)
        put_field(out, "san", std::to_string(Ftl::sanitize.checks) + " " + std::to_string(Ftl::sanitize.abort) + " "
                                  + (Ftl::sanitize.trap ? "1" : "0") + (Ftl::sanitize.cxx20_shift ? "1" : "0"));
    for (const String& d : u.include_dirs) put_field(out, "incdir", d);
    for (const String& d : embed_dirs) put_field(out, "embeddir", d);
    put_field(out, "mode", std::to_string(u.c_stdc_version) + " " + (u.c_before_c23 ? "1" : "0") + (u.gnu89_inline ? "1" : "0")
                               + std::to_string(u.x87_long_double) + (u.zmm ? "1" : "0"));
    for (const auto& [from, to] : u.macro_prefix_map) put_field(out, "pmfrom", from), put_field(out, "pmto", to);
    if (u.quote_count) put_field(out, "quotedirs", std::to_string(u.quote_count));
    put_field(out, "predefs", u.predefs);
    for (const String& h : u.headers) put_field(out, "header", h);
    put_field(out, "defs", u.defs), put_field(out, "undefs", u.undefs);
    put_field(out, "source", u.src);
    return out;
}

bool deserialize_unit(StringView in, Unit& u) {
    if (!in.starts_with("ftlc-unit 1\n")) return false;
    u.target = "x64-linux";
    in.remove_prefix(12);
    while (!in.empty()) {
        usize sp = in.find(' '), nl = in.find('\n');
        if (sp == StringView::npos || nl == StringView::npos || sp > nl) return false;
        StringView key = in.substr(0, sp);
        usize n = std::strtoull(String(in.substr(sp + 1, nl - sp - 1)).c_str(), nullptr, 10);
        if (n >= in.size() - nl - 1) return false;
        String v(in.substr(nl + 1, n));
        in.remove_prefix(nl + 1 + n + 1);
        if (key == "path") u.path = std::move(v);
        else if (key == "file") u.shown = std::move(v);
        else if (key == "target") u.target = std::move(v);
        else if (key == "lang") u.cxx = v == "c++";
        else if (key == "opt") u.opt_level = std::atoi(v.c_str());
        else if (key == "isa") u.isa = std::strtoull(v.c_str(), nullptr, 10);
        else if (key == "strict") u.strict_std = v == "1";
        else if (key == "nowarn") u.no_warnings = v == "1";
        else if (key == "cxx26") u.cxx26 = v == "1";
        else if (key == "contracts") u.contracts = u8(std::atoi(v.c_str()));
        else if (auto f = std::ranges::find(link_flag_fields, key, &LinkFlagField::key); f != std::end(link_flag_fields))
            u.link.*f->flag = (v == "1") != f->inverted;
        else if (key == "san") {
            char* end = nullptr;
            Ftl::sanitize.checks |= u32(std::strtoul(v.c_str(), &end, 10));
            Ftl::sanitize.abort |= u32(std::strtoul(end, &end, 10));
            if (*end == ' ' && end[1]) Ftl::sanitize.trap |= end[1] == '1', Ftl::sanitize.cxx20_shift |= end[2] == '1';
        }
        else if (key == "incdir") u.include_dirs.push_back(std::move(v));
        else if (key == "embeddir") {
            if (!contains(embed_dirs, v)) embed_dirs.push_back(std::move(v));
        }
        else if (key == "mode") {
            char* end = nullptr;
            u.c_stdc_version = std::strtoll(v.c_str(), &end, 10);
            if (std::strlen(end) == 5)
                u.c_before_c23 = end[1] == '1', u.gnu89_inline = end[2] == '1',
                u.x87_long_double = i8(end[3] - '0'), u.zmm = end[4] == '1';
        } else if (key == "pmfrom") u.macro_prefix_map.push_back({std::move(v), ""});
        else if (key == "pmto" && !u.macro_prefix_map.empty()) u.macro_prefix_map.back().second = std::move(v);
        else if (key == "quotedirs") u.quote_count = u32(std::atoi(v.c_str()));
        else if (key == "predefs") u.predefs = std::move(v);
        else if (key == "source") u.src = std::move(v);
        else if (key == "header") u.headers.push_back(std::move(v));
        else if (key == "defs") u.defs = std::move(v), u.summarized = true;
        else if (key == "undefs") u.undefs = std::move(v);
    }
    return true;
}

void link_summary(const Ftl::Program& prog, bool cxx, Unit& u) {
    auto add = [](String& to, StringView n) { to.append(n), to += '\n'; };
    for (const Ftl::Func* f : prog.funcs) {
        if (f->runtime && !f->user_def && !f->referenced) continue;
        if (f->attrs & Ftl::FnAttr::Internal) continue;
        bool def = f->body && (!f->runtime || f->user_def);
        bool library_use = !def && f->runtime && f->referenced && (!cxx || f->c_linkage || f->extern_c);
        if (!def && !library_use
            && (f->body || !(f->referenced || f->is_virtual) || (f->attrs & Ftl::FnAttr::Weak)))
            continue;
        StringView n = Ftl::interner().name(f->name);
        if (f->extern_c)
            if (usize pos = n.rfind("::"); pos != StringView::npos) n.remove_prefix(pos + 2);
        String& names = def ? u.defs : u.undefs;
        if (!cxx || f->c_linkage || f->extern_c || n == "main") add(names, n);
        else add(names, Ftl::Types::signature(f));
    }
    for (const Ftl::Var* g : prog.globals)
        if (!g->weak_undef) add(g->undefined ? u.undefs : u.defs, Ftl::interner().name(g->name));
    u.summarized = true;
}

void lines(StringView t, auto&& each) {
    for (usize a = 0, b; a < t.size(); a = b + 1) b = min(t.find('\n', a), t.size()), each(t.substr(a, b - a));
}

void select_members(Vec<Unit>& units) {
    if (none_of(units, &Unit::member)
        || any_of(units, [](const Unit& u) { return !u.summarized; }))
        return;
    UnorderedSet<StringView> defined, wanted;
    Vec<u8> taken(units.size());
    auto take = [&](usize k) {
        taken[k] = 1;
        lines(units[k].defs, [&](StringView n) { defined.insert(n), wanted.erase(n); });
        lines(units[k].undefs, [&](StringView n) {
            if (!defined.contains(n)) wanted.insert(n);
        });
    };
    for (usize k = 0; k < units.size(); ++k)
        if (!units[k].member) take(k);
    if (!defined.contains("main")) wanted.insert("main");
    for (const String& w : link_want)
        if (!defined.contains(w)) wanted.insert(w);
    for (bool more = true; more;) {
        more = false;
        for (usize k = 0; k < units.size(); ++k) {
            if (taken[k]) continue;
            bool needed = false;
            lines(units[k].defs, [&](StringView n) { needed |= wanted.contains(n); });
            if (needed) take(k), more = true;
        }
    }
    usize w = 0;
    for (usize k = 0; k < units.size(); ++k) {
        if (!taken[k]) {
            dropped_members.push_back({std::move(units[k].defs), std::move(units[k].undefs)});
            continue;
        }
        if (w != k) units[w] = std::move(units[k]);
        ++w;
    }
    units.resize(w);
}

void read_objects(const char* path, Vec<Unit>& units, bool runtime = false) {
    usize first = units.size();
    String foreign;
    String data = read_file(path);
    StringView d(data);
    bool thin = d.starts_with("!<thin>\n");
    if (runtime && !thin && !d.starts_with("!<arch>\n")) return;
    auto one = [&](StringView o, const String& what) {
        Unit u;
        if (runtime && Ftl::Backend::object_unit_section(o).empty()) {
            if (foreign.empty()) foreign = what;
            return;
        }
        if (!deserialize_unit(Ftl::Backend::object_unit_section(o), u))
            Ftl::fatal(
                "'%s' is not an object file produced by ftlc -c for %s (FTLC does not link prebuilt objects or libraries: "
                "compile their sources with it)", what.c_str(), Ftl::target_name().c_str()
            );
        if (u.target != Ftl::target_name())
            Ftl::fatal(
                "'%s' was compiled for %s: this ftlc links %s objects only", what.c_str(), u.target.c_str(),
                Ftl::target_name().c_str()
            );
        static UnorderedMap<String, u64> hashes;
        for (const String& h : u.headers) {
            String file = h.substr(h.find(' ') + 1);
            auto [it, fresh] = hashes.try_emplace(file, 0);
            if (fresh && !file_exists(file))
                Ftl::fatal("'%s' was compiled with '%s', which is gone: compile it again", what.c_str(), file.c_str());
            if (fresh) it->second = Ftl::fnv1a(read_file(file.c_str()));
            if (std::strtoull(h.c_str(), nullptr, 16) != it->second)
                Ftl::fatal("'%s' changed after '%s' was compiled: compile it again", file.c_str(), what.c_str());
        }
        u.member = d.starts_with("!<");
        units.push_back(std::move(u));
    };
    if (!thin && !d.starts_with("!<arch>\n")) return one(d, path);
    StringView long_names;
    for (usize at = 8; at + 60 <= d.size();) {
        StringView name = d.substr(at, 16);
        usize size = std::strtoull(String(d.substr(at + 48, 10)).c_str(), nullptr, 10);
        StringView body = d.substr(at + 60, min(size, d.size() - at - 60));
        bool table = name.starts_with("/ ") || name.starts_with("// ") || name.starts_with("/SYM64/");
        if (name.starts_with("// ")) long_names = body;
        usize off = name[0] == '/' && !table ? std::strtoull(String(name.substr(1)).c_str(), nullptr, 10) : ~usize{0};
        StringView m = off < long_names.size() ? long_names.substr(off) : name;
        String member(m.substr(0, m.find(off < long_names.size() ? "/\n" : "/")));
        if (thin && !table) {
            StringView dir = StringView(path).substr(0, StringView(path).rfind('/') + 1);
            String file = member.starts_with('/') ? member : String(dir) + member;
            one(read_file(file.c_str()), file);
            at += 60;
            continue;
        }
        if (!table) one(body, String(path) + "(" + member + ")");
        if (size >= d.size() - at - 60) break;
        at += 60 + size + (size & 1);
    }
    if (units.size() > first && !foreign.empty())
        Ftl::fatal("'%s' is not an object file produced by ftlc -c for %s (FTLC does not link prebuilt objects or "
                   "libraries: compile their sources with it)", foreign.c_str(), Ftl::target_name().c_str());
}

void write_stdout(StringView data) {
    if (std::fwrite(data.data(), 1, data.size(), stdout) != data.size() || std::fflush(stdout) != 0)
        Ftl::fatal("cannot write output file '-': %s", std::strerror(errno));
}

void write_whole(const String& path, StringView data) {
    Ftl::write_output_file(path.c_str(), {data}, false);
}

String take_forced_includes(String& predefs) {
    if (predefs.find("#include \"") == String::npos) return {};
    String rest, forced;
    for (usize at = 0; at < predefs.size();) {
        usize e = predefs.find('\n', at);
        e = e == String::npos ? predefs.size() : e + 1;
        StringView ln = StringView(predefs).substr(at, e - at);
        (ln.starts_with("#include \"") ? forced : rest) += ln;
        at = e;
    }
    predefs = std::move(rest);
    return forced;
}
void resolve_forced(String& forced, IncludeFiles& inc, bool cxx) {
    for (usize q = 0; (q = forced.find('"', q)) != String::npos;) {
        usize e = forced.find('"', ++q);
        String name = forced.substr(q, e - q), found = inc.resolve_include(name, false, "");
        struct stat st;
        if (found.empty() && Ftl::builtin_header(name, cxx)) {
            q = forced.find('\n', e) + 1;
            continue;
        }
        if (found.empty() || stat(found.c_str(), &st) != 0 || !S_ISREG(st.st_mode))
            Ftl::fatal("-include: '%s' file not found", name.c_str());
        found = canonical_path(found);
        forced.replace(q, e - q, found);
        q = forced.find('\n', q) + 1;
    }
}
bool pull_units(const Vec<Unit>& units, IncludePlan& plan, Vec<u8>& main_lines) {
    auto cxx_units = usize(count_if(units, [](const Unit& u) { return u.cxx; }));
    Vec<String> own(units.size()), targets;
    Vec<Ftl::ProgramFiles::UnitFiles> us;
    Vec<Pair<StringView, StringView>> roots;
    Vec<u32> unit_search;
    for (usize k = 0; k < units.size(); ++k) {
        const Unit& u = units[k];
        own[k] = u.predefs;
        Pair<Vec<String>, usize> search{u.include_dirs, u.quote_count};
        usize s = 0;
        while (s < plan.searches.size() && (plan.searches[s] != search || plan.search_cxx[s] != u.cxx)) ++s;
        unit_search.push_back(u32(s));
        if (s == plan.searches.size()) plan.searches.push_back(std::move(search)), plan.search_cxx.push_back(u.cxx);
        String forced = take_forced_includes(own[k]);
        IncludeFiles inc{u.include_dirs, u.quote_count};
        resolve_forced(forced, inc, u.cxx);
        own[k] += forced;
        String target = isa_predefs(pragma_target_isa(u.src, u.isa));
        auto t = std::ranges::find(targets, target);
        if (t == targets.end()) targets.push_back(std::move(target)), t = targets.end() - 1;
        us.push_back({u32(t - targets.begin()), 0, 0,
                      may_include_intrinsics(u.src, !u.include_dirs.empty(), u.predefs), u.shown.empty() ? u.path : u.shown,
                      !u.fresh && !u.shown.empty() && canonical_path(u.shown) != u.path ? u.path : String()});
    }
    for (usize k = 0; k < units.size(); ++k) {
        us[k].root = u32(targets.size() + k);
        roots.push_back({own[k], units[k].src});
    }
    plan.main_lines = &main_lines;
    plan.share = cxx_units > 1;
    std::tie(plan.lib_image, plan.lib_image_size) = library_image();
    return plan.build_units(targets, us, roots, unit_search);
}

struct ProviderPass {
    IncludeFiles* x = nullptr;
    Vec<String>* deps = nullptr;
    UnorderedMap<String, String> texts;
    const Vec<Unit>* units = nullptr;
    const Vec<Ftl::LineMapEntry>* map = nullptr;
    String input;
    const PreludeSelection* sel = nullptr;
    Ftl::LexResult* lx = nullptr;
    struct Provided {
        String name;
        bool failed = false;
    };
    Vec<Provided> provided;
    UnorderedMap<String, usize> provided_at;
    UnorderedMap<String, String> file_ns;
    StringSet ns_taken;
    struct FileOut {
        Vec<Ftl::Token> sub;
        String type;
        u32 first = 0;
        bool failed = false;
    };
    UnorderedMap<String, FileOut> outs;
    Vec<u8>* main_lines = nullptr;
    Vec<u8>* foreign_main = nullptr;
    Vec<Pair<u32, u32>> foreign_reads;
    bool main_line(u32 line) const {
        if (line < main_lines->size()) return (*main_lines)[line] == 1;
        u32 f = line - Ftl::diag_foreign_base;
        return line >= Ftl::diag_foreign_base && f < foreign_main->size() && (*foreign_main)[f] == 1;
    }
    String scope;
    const Vec<String>* dirs = nullptr;
    Vec<const Ftl::Plugin::Plugin*> unit_plugins;
    bool errors = false;
    u32 sym_import = 0, sym_type = 0, sym_done = 0, sym_tu_end = 0;
    u32 unit = 0;

    static void run(void* self, Ftl::LexResult& lx, usize base) { static_cast<ProviderPass*>(self)->pass(lx, base); }

    usize call_at(const Vec<Ftl::Token>& v, usize k, usize end, u32 sym) const {
        using Ftl::Tok;
        if (k + 3 >= end || v[k].kind != Tok::Ident || v[k].sym != sym || v[k + 1].kind != Tok::LParen
            || v[k + 2].kind != Tok::StrLit)
            return 0;
        usize e = k + 3;
        while (e < end && v[e].kind == Tok::StrLit) ++e;
        return e < end && v[e].kind == Tok::RParen ? e + 1 : 0;
    }
    String path_at(const Vec<Ftl::Token>& v, usize k) const {
        String p;
        for (usize j = k + 2; v[j].kind == Ftl::Tok::StrLit; ++j) p += lx->strings[v[j].str];
        return p;
    }
    void error(Ftl::SrcLoc at, String msg) {
        Ftl::Diagnostic g;
        g.loc = at;
        g.message = std::move(msg);
        g.severity = Ftl::DiagSeverity::Error;
        Ftl::diag_report(std::move(g));
        errors = true;
    }
    static String dir_of(StringView path) {
        usize sl = path.rfind('/');
        return sl == StringView::npos ? String() : String(path.substr(0, sl + 1));
    }
    void code(StringView text, Ftl::SrcLoc at, Vec<Ftl::Token>& dst) const { Ftl::lex_code(text, at, *lx, dst); }

    void pass(Ftl::LexResult& l, usize base) {
        using Ftl::Tok;
        lx = &l;
        Vec<Ftl::Token>& t = l.tokens;
        sym_import = Ftl::interner().intern("__import");
        sym_type = Ftl::interner().intern("__import_type");
        bool any = false;
        for (usize k = base; k < t.size() && !any; ++k)
            any = t[k].kind == Tok::Ident && (t[k].sym == sym_import || t[k].sym == sym_type);
        if (!any) return;
        sym_done = Ftl::interner().intern("__ftlimp");
        sym_tu_end = Ftl::interner().intern("__ftl_tu_end");
        Vec<Ftl::Token> res;
        res.reserve(t.size() - base + 4096);
        unit = 0;
        for (usize ub = base; ub < t.size(); ++unit) {
            usize ue = ub;
            while (ue < t.size() && !(t[ue].kind == Tok::Ident && t[ue].sym == sym_tu_end)) ++ue;
            if (ue < t.size()) ++ue;
            if (units && unit < units->size() && !(*units)[unit].cxx) {
                res.insert(res.end(), t.begin() + ub, t.begin() + ue);
                ub = ue;
                continue;
            }
            dirs = units && unit < units->size() ? &(*units)[unit].include_dirs : &x->dirs;
            unit_plugins.clear();
            usize lits = l.plugin_uses.size();
            Vec<Ftl::Token> head, body;
            Vec<Pair<usize, String>> named;
            for (usize k = ub; k < ue; ++k)
                if (call_at(t, k, ue, sym_type)) {
                    scope.clear();
                    named.push_back({k, provide(path_at(t, k), t[k + 2].loc(), nullptr, true, head)});
                }
            scope.clear();
            emit(t, ub, ue, nullptr, body, &named);
            for (usize u = lits; u < l.plugin_uses.size(); ++u)
                if (!contains(unit_plugins, l.plugin_uses[u].plugin))
                    unit_plugins.push_back(l.plugin_uses[u].plugin);
            Ftl::Plugin::add_uses(unit_plugins);
            Vec<Ftl::Token> sup;
            for (const Ftl::Plugin::Plugin* pl : unit_plugins) {
                if (!contains(l.plugins_used, pl))
                    l.plugins_used.push_back(pl);
                bool given = false;
                for (const auto& [u, p] : l.support_given) given |= u == unit && p == pl;
                if (given) continue;
                l.support_given.push_back({unit, pl});
                Ftl::provider_support_tokens(pl, ub < t.size() ? t[ub].loc() : Ftl::SrcLoc{}, l, sup);
            }
            res.insert(res.end(), sup.begin(), sup.end());
            res.insert(res.end(), head.begin(), head.end());
            res.insert(res.end(), body.begin(), body.end());
            ub = ue;
        }
        t.resize(base);
        t.insert(t.end(), res.begin(), res.end());
        l.pasted_name = true;
        if (errors) Ftl::diag_finish();
    }

    void emit(const Vec<Ftl::Token>& v, usize from, usize to, const String* dir, Vec<Ftl::Token>& dst,
              const Vec<Pair<usize, String>>* named) {
        using Ftl::Tok;
        usize next_named = 0;
        for (usize k = from; k < to; ++k) {
            const Ftl::Token& c = v[k];
            usize e = c.kind == Tok::Ident && c.sym == sym_import ? call_at(v, k, to, sym_import) : 0;
            if (e) {
                if (e < to && v[e].kind == Tok::Semi) ++e;
                for (usize j = k; j < e; ++j) {
                    dst.push_back(v[j]);
                    if (j == k) dst.back().sym = sym_done;
                }
                provide(path_at(v, k), v[k + 2].loc(), dir, false, dst);
                k = e - 1;
                continue;
            }
            if (c.kind == Tok::Ident && c.sym == sym_type && named) {
                while (next_named < named->size() && (*named)[next_named].first < k) ++next_named;
                if (next_named < named->size() && (*named)[next_named].first == k) {
                    const String* name = &(*named)[next_named].second;
                    code(name->empty() ? StringView("int") : StringView(*name), c.loc(), dst);
                    k = call_at(v, k, to, sym_type) - 1;
                    continue;
                }
            }
            dst.push_back(c);
        }
    }

    String provide(const String& rel, Ftl::SrcLoc at, const String* dir, bool type, Vec<Ftl::Token>& dst) {
        Vec<String> bases;
        if (!rel.empty() && rel[0] == '/') {
            bases.push_back("");
        } else {
            if (dir) {
                bases.push_back(*dir);
            } else {
                const Ftl::LineMapEntry* e = map ? Ftl::line_map_find(map, at.line) : nullptr;
                bases.push_back(dir_of(e ? StringView(e->file) : StringView(input)));
            }
            for (const String& d : *dirs) bases.push_back(d + "/");
        }
        if (Ftl::is_load_pattern(rel)) {
            if (type) {
                error(at, "'__import_type' names one file: '" + rel + "' is a path pattern");
                return "";
            }
            Vec<String> files, searched;
            for (const String& b : bases) {
                files = Ftl::glob_pattern(b, rel, searched);
                if (!files.empty()) break;
            }
            for (const String& d : searched) deps->push_back(d);
            if (files.empty()) error(at, "'" + rel + "' matches no file");
            for (const String& f : files) provide_file(f, at, false, dst);
            return "";
        }
        String found;
        for (const String& b : bases)
            if (found.empty() && x->exists(b + rel)) found = b + rel;
        if (found.empty()) {
            error(at, "'" + rel + "' file not found");
            return "";
        }
        return provide_file(found, at, type, dst);
    }

    String provide_file(const String& found, Ftl::SrcLoc at, bool type, Vec<Ftl::Token>& dst) {
        const Ftl::Plugin::Plugin* pl = Ftl::Plugin::find_provider(found);
        if (!pl) {
            String list;
            for (const Ftl::Plugin::Plugin* p : Ftl::Plugin::all())
                for (const char* e : p->providers)
                    if (e) list += String(list.empty() ? "" : ", ") + e;
            if (list.empty()) list = "none: this ftlc is built without plugins; ftlc-plugins has them";
            error(at, "no plugin provides declarations for '" + found + "' (providers: " + list + ")");
            return "";
        }
        if (!contains(unit_plugins, pl)) unit_plugins.push_back(pl);
        const String fid = x->canonical(found);
        String fdir = dir_of(found), ns;
        if (type) {
            if (auto it = file_ns.find(fid); it != file_ns.end()) {
                ns = it->second;
            } else {
                String base = "__ftl_import_";
                for (char c : StringView(found).substr(fdir.size())) base += is_ident_char(c) ? c : '_';
                ns = base;
                for (u32 n = 2; ns_taken.contains(ns); ++n) ns = base + "_" + std::to_string(n);
                ns_taken.insert(ns);
                file_ns.emplace(fid, ns);
            }
        }
        bool hdr = main_lines && !main_line(at.line);
        String rest = "\n" + (type ? ns : scope) + "\n" + fid;
        String hkey = "h" + rest, ukey = std::to_string(unit) + rest, key = hdr ? hkey : ukey;
        usize first = SIZE_MAX;
        for (const String* k : {&hkey, &ukey})
            if (auto it = provided_at.find(*k); it != provided_at.end()) first = min(first, it->second);
        if (first != SIZE_MAX) {
            if (auto o = outs.find("h" + fid); hdr && o != outs.end()) foreign_reads.push_back({o->second.first, at.line});
            return provided[first].failed ? String() : provided[first].name;
        }
        usize me = provided.size();
        provided.push_back({});
        provided_at.emplace(key, me);
        auto [fo, run] = outs.try_emplace(hdr ? "h" + fid : fid);
        if (run) produce(found, fid, at, pl, !hdr, fo->second);
        if (hdr) foreign_reads.push_back({fo->second.first, at.line});
        if (fo->second.failed) {
            provided[me].failed = true;
            return "";
        }
        const Vec<Ftl::Token>& sub = fo->second.sub;
        for (usize k = 0; k + 3 < sub.size(); ++k) {
            if (sub[k].kind != Ftl::Tok::LBrack || sub[k + 1].kind != Ftl::Tok::LBrack) continue;
            for (usize j = k + 2; j + 1 < sub.size() && sub[j].kind != Ftl::Tok::RBrack; ++j)
                if (sub[j].kind == Ftl::Tok::Ident && sub[j + 1].kind == Ftl::Tok::ColonColon
                    && (sub[j - 1].kind == Ftl::Tok::LBrack || sub[j - 1].kind == Ftl::Tok::Comma))
                    if (const Ftl::Plugin::Plugin* ap = Ftl::Plugin::find(Ftl::interner().name(sub[j].sym));
                        ap && (ap->derives[0] || ap->attributes[0])
                        && !contains(unit_plugins, ap))
                        unit_plugins.push_back(ap);
        }
        Ftl::SrcLoc top{fo->second.first, 1};
        if (!type) {
            emit(sub, 0, sub.size(), &fdir, dst, nullptr);
            return "";
        }
        if (fo->second.type.empty()) {
            error(at, String("plugin ") + pl->name + " names no type for '" + found + "'");
            provided[me].failed = true;
            return "";
        }
        String outer = scope;
        scope = ns;
        code("namespace " + ns + " {", top, dst);
        emit(sub, 0, sub.size(), &fdir, dst, nullptr);
        code("}", top, dst);
        scope = outer;
        return provided[me].name = "::" + ns + "::" + fo->second.type;
    }

    void produce(const String& found, const String& fid, Ftl::SrcLoc at, const Ftl::Plugin::Plugin* pl, bool main,
                 FileOut& out) {
        using Ftl::Plugin::Out;
        using Ftl::Plugin::Severity;
        deps->push_back(found);
        auto [cached, fresh] = texts.try_emplace(fid);
        if (fresh) {
            String owned;
            StringView body = read_included(found.c_str(), owned);
            cached->second = owned.empty() ? String(body) : std::move(owned);
        }
        StringView bytes = cached->second;
        Out o;
        Ftl::Plugin::FileIn in{.path = found, .bytes = bytes, .diags = &o};
        pl->provide(in, o);
        if (Ftl::lex_options.plugin_trace) {
            String tr;
            for (const Out::Piece& pc : o.pieces) {
                if (pc.kind == Out::Kind::Source) tr += bytes.substr(pc.at, pc.end - pc.at);
                else if (pc.kind == Out::Kind::String) tr += " \"" + pc.text + "\" ";
                else tr += pc.text;
                tr += ' ';
            }
            std::fprintf(stderr, "%s:%u: plugin %s: provider %s -> %s\n", Ftl::diag_where(at).c_str(), at.col, pl->name,
                         found.c_str(), tr.c_str());
        }
        Vec<u32> starts{0};
        for (usize i = 0; i < bytes.size(); ++i)
            if (bytes[i] == '\n') starts.push_back(u32(i + 1));
        {
            Vec<String> line_texts;
            for (usize l = 0; l < starts.size(); ++l) {
                usize b = starts[l], e = l + 1 < starts.size() ? starts[l + 1] - 1 : bytes.size();
                if (e > b && bytes[e - 1] == '\r') --e;
                String s(bytes.substr(b, e - b));
                for (char& c : s)
                    if (c == '\t') c = ' ';
                line_texts.push_back(std::move(s));
            }
            out.first = Ftl::diag_foreign_file(found, line_texts);
            if (main && main_lines) {
                usize b = out.first - Ftl::diag_foreign_base, end = b + line_texts.size();
                if (foreign_main->size() < end) foreign_main->resize(end, 0);
                for (usize n = b; n < end; ++n) (*foreign_main)[n] = 1;
            }
        }
        u32 first = out.first;
        auto pos = [&](u32 off) -> Ftl::SrcLoc {
            off = min(off, u32(bytes.size()));
            usize i = usize(std::upper_bound(starts.begin(), starts.end(), off) - starts.begin()) - 1;
            return {first + u32(i), off - starts[i] + 1};
        };
        for (usize i = 0; i < o.messages.size(); ++i) {
            const Ftl::Plugin::Message& m = o.messages[i];
            if (m.severity == Severity::Note) continue;
            if (m.severity != Severity::Error && !Ftl::Plugin::warnings_on(pl)) continue;
            Ftl::Diagnostic g;
            g.loc = pos(m.at);
            g.message = m.text;
            g.severity = m.severity == Severity::Error ? Ftl::DiagSeverity::Error : Ftl::DiagSeverity::Warning;
            if (m.severity == Severity::Warning) g.flag = Ftl::Plugin::warning_flag(pl);
            for (usize k = i + 1; k < o.messages.size() && o.messages[k].severity == Severity::Note; ++k)
                g.notes.push_back({Ftl::DiagNote::Plain, pos(o.messages[k].at), o.messages[k].text, {}});
            g.notes.push_back({Ftl::DiagNote::PluginExpansion, at, String("in expansion of provider from plugin ") + pl->name, {}});
            errors |= m.severity == Severity::Error;
            out.failed |= m.severity == Severity::Error;
            Ftl::diag_report(std::move(g));
        }
        if (out.failed) return;
        Ftl::diag_add_expansion({first, 0}, {first + u32(starts.size()) - 1, ~0u}, "provider", pl->name,
                                at);
        Vec<Ftl::Token>& sub = out.sub;
        for (const Out::Piece& pc : o.pieces) {
            Ftl::SrcLoc p = pos(pc.at);
            if (pc.kind == Out::Kind::Code) {
                StringView text = pc.text;
                usize h = text.find_first_not_of(" \t");
                if (h != StringView::npos && text[h] == '#') {
                    StringView d = text.substr(h + 1);
                    usize w = d.find_first_not_of(" \t");
                    d = w == StringView::npos ? StringView() : d.substr(w);
                    usize lt = d.find('<'), gt = d.find('>');
                    if (!d.starts_with("include") || lt == StringView::npos || gt == StringView::npos || gt < lt) {
                        error(p, String("plugin ") + pl->name + ": a provider's output is declarations, not '"
                                     + String(text.substr(h)) + "'");
                        continue;
                    }
                    StringView hdr = d.substr(lt + 1, gt - lt - 1);
                    bool loaded = sel->all;
                    for (StringView s : sel->headers) loaded |= s == hdr;
                    if (!loaded)
                        error(at, "the declarations of '" + found + "' use <" + String(hdr) + ">: include it (plugin "
                                      + pl->name + " does not list it in its support_headers)");
                    continue;
                }
                Ftl::lex_code(text, p, *lx, sub);
            } else if (pc.kind == Out::Kind::Source) {
                Ftl::lex_source(bytes.data() + pc.at, bytes.data() + pc.end, p, *lx, sub);
            } else {
                Ftl::Token s{};
                s.kind = Ftl::Tok::StrLit;
                s.line = p.line, s.col = p.col;
                s.str = u32(lx->strings.size());
                lx->strings.push_back(pc.text);
                sub.push_back(s);
            }
        }
        out.type = std::move(o.type);
    }
};

struct MixedLibrary {
    Ftl::LibraryLoad* load;
    StringView runtime;
    usize extras = 0;
};
void place_mixed_library(void* arg, const Ftl::Token* unit, usize n, Ftl::LexResult& lx) {
    using namespace Ftl;
    MixedLibrary& m = *static_cast<MixedLibrary*>(arg);
    Vec<Token> extras;
    lex_c_runtime_extras(m.runtime, lx, extras);
    if (lx.unit_syms.empty()) {
        Vec<Token> all(extras);
        all.insert(all.end(), unit, unit + n);
        place_library_tokens(m.load, all.data(), all.size(), lx);
    } else {
        for (const Token& t : extras)
            if (t.kind == Tok::Ident) lx.unit_syms.push_back(t.sym);
        place_library_tokens(m.load, unit, n, lx);
    }
    Token eof = take_back(lx.tokens);
    lx.tokens.insert(lx.tokens.end(), extras.begin(), extras.end());
    lx.tokens.push_back(eof);
    m.extras = extras.size();
}

const Ftl::Plugin::Program& typed_view(const Ftl::Program& prog) {
    static const Ftl::Plugin::Program none;
    return prog.view ? *prog.view : none;
}
}

namespace Ftl::Backend {
FuncCodeCache* func_code_cache = nullptr;
}

struct CacheSession {
    Ftl::Backend::FuncCodeCache funcs;
    String pack;
    Ftl::Hash128 key;
    Ftl::Track::Recorder rec;
    Ftl::BuildCache::Result result;
    bool storable = true;
    void inputs_done() { Ftl::Track::recorder = nullptr; }
    void wrote(char kind, const String& path, String&& bytes) {
        if (kind == 'x') {
            struct stat st;
            if (lstat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode)) {
                storable = false;
                return;
            }
        }
        result.outputs.push_back({kind, path, std::move(bytes), {}});
    }
};
CacheSession* cache_session = nullptr;

void link_again(const Ftl::Program& prog, const Vec<Ftl::IR::UndefinedUse>& undefined) {
    if (dropped_members.empty()) return;
    UnorderedMap<StringView, usize> member_of;
    for (usize m = 0; m < dropped_members.size(); ++m)
        lines(dropped_members[m].first, [&](StringView n) { member_of.try_emplace(n, m); });
    StringSet defined;
    for (const Ftl::Func* f : prog.funcs)
        if (f->body) defined.insert(String(Ftl::interner().name(f->name))), defined.insert(Ftl::Types::signature(f));
    Vec<String> args;
    Vec<usize> work;
    UnorderedSet<usize> pulled;
    auto want = [&](StringView k) {
        auto it = member_of.find(k);
        if (it == member_of.end() || defined.contains(String(k)) || contains(link_want, k)) return;
        if (pulled.insert(it->second).second)
            args.push_back(String(link_want_flag) + String(k)), work.push_back(it->second);
    };
    for (const Ftl::IR::UndefinedUse& u : undefined)
        want(Ftl::interner().name(u.fn->name)), want(Ftl::Types::signature(u.fn));
    while (!work.empty()) lines(dropped_members[take_back(work)].second, want);
    if (args.empty()) return;
    Vec<char*> argv(main_argv, main_argv + main_argc);
    usize at = 1;
    while (at < argv.size() && StringView(argv[at]) != "--") ++at;
    for (String& a : args) argv.insert(argv.begin() + at++, a.data());
    argv.push_back(nullptr);
    std::fflush(nullptr);
#if defined(__wasi__)
    errno = ENOSYS;
#else
    setenv("FTLC_LINK_AGAIN", "1", 1);
    execv("/proc/self/exe", argv.data());
    execvp(main_argv[0], argv.data());
#endif
    Ftl::diag_note("an archive member the link left out defines '%s', but the link could not run again with it: %s",
                   args[0].c_str() + link_want_flag.size(), std::strerror(errno));
}

int compile(Options& opt, Vec<Unit>* units, const char* object) {
    Vec<Unit>* front_units = object && units && units->size() == 1 ? nullptr : units;
    using namespace Ftl;
    Ftl::loop_stats_on = opt.time_phases;
    auto stamp = [timed = opt.time_phases || opt.time_json] { return timed ? Clock::now() : Clock::time_point{}; };
    auto loops = [&opt] { return opt.time_phases ? Ftl::loop_stats() : Ftl::LoopStats{}; };
    Ftl::LoopStats l0 = loops();
    auto t0 = stamp();
    profiling = opt.pgo != Options::Pgo::None;
    enable_arena_chunk_prefault();
    front_end_cache_group(true);
    Vec<u8> main_lines, foreign_main_lines;
    IncludeFiles inc{opt.include_dirs, opt.quote_count};
    diag_set_system_dirs(Vec<String>(opt.include_dirs.begin() + opt.system_from, opt.include_dirs.end()));
    Vec<String> deps;
    StringSet system_deps;
    IncludePlan plan;
    if (opt.user_deps)
        plan.system_from = opt.system_from;
    plan.files = &inc;
    String src;
    TextScan spliced;
    bool spliced_known = false;
    const Vec<LineMapEntry>* user_map = nullptr;
    bool cxx = false;
    bool mixed = false;
    bool deferred = false;
    Vec<u8> unit_langs, unit_common, unit_contracts;
    String main_text;
    bool hygiene = false;
    bool every_header = false;
    Ftl::unit_base_files.clear();
    if (front_units) {
        opt.isa = 0;
        for (const Unit& u : *units) mixed |= u.cxx != (*units)[0].cxx;
        if (mixed) {
            Vec<Unit> by_lang;
            for (int c = 1; c >= 0; --c)
                for (Unit& u : *units)
                    if (u.cxx == (c == 1)) by_lang.push_back(std::move(u));
            units->swap(by_lang);
        }
        const Unit* first_c = nullptr;
        for (const Unit& u : *units)
            if (!u.cxx && !first_c) first_c = &u;
        const Unit& u0 = (*units)[0];
        opt.x87_long_double = static_cast<Options::Tri>(u0.x87_long_double), opt.zmm = u0.zmm;
        opt.macro_prefix_map = u0.macro_prefix_map;
        if (first_c) {
            opt.c_stdc_version = first_c->c_stdc_version, opt.c_before_c23 = first_c->c_before_c23;
            opt.gnu89_inline = first_c->gnu89_inline;
        }
        for (bool LinkFlags::*l : {&LinkFlags::strict_aliasing, &LinkFlags::delete_null_checks, &LinkFlags::wrapv,
                                   &LinkFlags::rounding_math, &LinkFlags::unsigned_char, &LinkFlags::common})
            opt.link.*l = LinkFlags{}.*l;
        for (const Unit& u : *units) {
            auto name = [](const Unit& v) { return (v.shown.empty() ? v.path : v.shown).c_str(); };
            if (u.link.unsigned_char != (*units)[0].link.unsigned_char)
                Ftl::fatal("'%s' was compiled with -funsigned-char, '%s' without: FTLC links all units with one "
                           "char signedness", name(u.link.unsigned_char ? u : (*units)[0]),
                           name(u.link.unsigned_char ? (*units)[0] : u));
            if (!u.cxx && u.gnu89_inline != first_c->gnu89_inline)
                Ftl::fatal("'%s' and '%s' disagree on -fgnu89-inline: FTLC links all C units with one inline rule",
                           name(u), name(*first_c));
            unit_langs.push_back(u.cxx), unit_common.push_back(u.link.common), unit_contracts.push_back(u.contracts);
            cxx |= u.cxx;
            opt.opt_level = max(opt.opt_level, u.opt_level);
            opt.isa |= pragma_program_isa(u.src, u.isa);
            if (u.strict_std) Ftl::lex_options.strict_std = true, opt.strict_std = true;
            if (u.cxx26) Ftl::lex_options.cxx26 = true;
            Ftl::lex_options.contracts = max(Ftl::lex_options.contracts, u.contracts);
            for (const LinkFlagField& f : link_flag_fields)
                if (u.link.*f.flag != LinkFlags{}.*f.flag) opt.link.*f.flag = u.link.*f.flag;
        }
        code_flags(opt);
        opt.input = (u0.shown.empty() ? u0.path : u0.shown).c_str();
        every_header = !pull_units(*units, plan, main_lines);
        bool may = any_of(plan.units, [](const auto& u) { return u.intrinsics; });
        if (may && (every_header || includes_intrinsics(plan.text, include_offsets(plan.text)))) {
            if (!plan.text.empty() && plan.text.back() != '\n') plan.text += '\n', ++plan.next_line;
            StringView m = all_intrinsic_macros();
            plan.text += m;
            Ftl::lex_options.defer_line = plan.next_line;
            plan.next_line += u32(std::ranges::count(m, '\n'));
            deferred = true;
        }
        src = std::move(plan.text);
        plan.text_moved = src;
        user_map = &plan.map;
        diag_set_line_alias(&plan.line_alias);
        if (plan.share) {
            parse_setup.line_reads = &plan.line_reads;
            parse_setup.unit_reads = &plan.unit_read_sets;
            parse_setup.exact_reads = &plan.unit_exact_reads;
            spliced = scan_text(src), spliced_known = true;
            u32 line = 1;
            usize at = 0;
            erase_if(spliced.includes, [&](usize i) {
                line += u32(std::count(src.begin() + at, src.begin() + i, '\n'));
                at = i;
                return plan.target(line) >= 0
                    || std::ranges::binary_search(plan.other_reads, line, {}, &Pair<u32, u32>::first);
            });
        }
        Ftl::set_line_map(user_map);
        parse_setup.main_lines = &main_lines;
        parse_setup.foreign_lines = &foreign_main_lines;
    } else {
        src = units ? (*units)[0].src : read_source(opt.input);
        Ftl::lex_options.cxx26 = opt.cxx26, Ftl::lex_options.contracts = opt.contracts;
        if (warn_requested(Warn::Include)) main_text = src, hygiene = true;
        code_flags(opt);
        cxx = input_lang(opt, opt.input) == Options::Lang::Cxx;
        u64 macro_isa = pragma_target_isa(src, opt.isa);
        opt.isa &= macro_isa;
        if (opt.strict_ansi & (cxx ? 2 : 1)) opt.predefs.insert(0, "#define __STRICT_ANSI__ 1\n");
        if constexpr (Ftl::target_is_x64) opt.predefs.insert(0, isa_predefs(macro_isa));
        Vec<usize> offsets = include_offsets(src);
        bool macros = includes_intrinsics(src, offsets);
        if (macros) opt.predefs = all_intrinsic_macros() + opt.predefs;
        deferred = macros;
        String forced = take_forced_includes(opt.predefs);
        resolve_forced(forced, inc, cxx);
        if (!opt.predefs.empty() || !opt.include_dirs.empty() || has_quoted_include(src, offsets)
            || !forced.empty()) {
            plan.search_cxx = {cxx};
            every_header = !plan.build(opt.input, opt.predefs + forced, src);
            String out = hygiene ? plan.text : std::move(plan.text);
            Vec<LineMapEntry>* map = &plan.map;
            spliced = scan_text(out);
            spliced_known = true;
            if (!macros && includes_intrinsics(out, spliced.includes)) {
                StringView macros_text = all_intrinsic_macros();
                deferred = true;
                opt.predefs = String(macros_text) + opt.predefs;
                out.insert(0, macros_text);
                u32 shift = u32(std::ranges::count(macros_text, '\n'));
                for (LineMapEntry& m : *map) m.first += shift;
                for (u32& l : plan.first_line) l += shift;
                for (auto& [l, f] : plan.includes) l += shift;
                for (u32& l : plan.end_lines) l += shift;
                plan.next_line += shift;
                TextScan moved = scan_text(macros_text);
                for (usize at : spliced.includes) moved.includes.push_back(at + macros_text.size());
                spliced.includes = std::move(moved.includes);
                auto add_new = [](auto& to, const auto& from) {
                    for (const Ftl::Plugin::Plugin* p : from)
                        if (!contains(to, p)) to.push_back(p);
                };
                add_new(spliced.scoped, moved.scoped);
                add_new(spliced.ticked, moved.ticked);
                spliced.unsure |= moved.unsure;
            }
            src = std::move(out);
            Ftl::set_line_map(map);
            user_map = map;
        }
    }
    x87_long_double = opt.x87_long_double == Options::Tri::Default ? Ftl::target_long_double == Ftl::LongDouble::X87
                                                                    : opt.x87_long_double == Options::Tri::On;
    Ftl::c_before_c23 = opt.c_before_c23;
    Ftl::c_stdc_version = opt.c_stdc_version;
    Ftl::gnu89_inline = opt.gnu89_inline;
    Ftl::fcommon = opt.link.common, Ftl::unit_common = unit_common.empty() ? nullptr : &unit_common;
    Ftl::unit_contracts = unit_contracts.empty() ? nullptr : &unit_contracts;
    Ftl::macro_prefix_map = opt.macro_prefix_map;
    if (!Ftl::target_is_x64 && x87_long_double) Ftl::fatal("-fx87-long-double: the x87 80-bit type exists on x86-64 only");

    LexResult lx;
    PreludeSelection sel = prelude_selection(src, spliced_known ? &spliced : nullptr, cxx || mixed);
    sel.all |= every_header;
    auto [img, img_size] = library_image();
    const char* lib_from = Ftl::debug_env().libimage ? "image (FTLC_LIBIMAGE)" : "image (embedded)";
    LibraryLoad load;
    bool from_image = load_library_image(img, img_size, cxx, opt.strict_std, sel.headers, sel.all, lx, load,
                                         !Ftl::debug_env().libimage);
    if (!from_image) {
        lib_from = "source (no usable image)";
        if (img && !Ftl::debug_env().libimage && !library_image_current(img, img_size) && !Ftl::diag_no_warnings())
            Ftl::diag_driver_message(false, "the embedded library image is stale or corrupt (another library source or "
                                            "layout); the library is lexed from source: rebuild ftlc");
        init_keywords();
        lex_options.cxx = cxx;
        set_diag_file("<ftlc runtime>");
        lex(StringView(runtime_source), lx, true);
        lx.runtime_end = lx.tokens.size() - 1;
        set_diag_file("<ftlc prelude>");
        lex_prelude(sel, cxx, lx);
    }
    lex_options.cxx = cxx;
    MixedLibrary mixed_lib{&load, {}};
    if (mixed) mixed_lib.runtime = StringView(runtime_source);
    if (mixed && !from_image) {
        Token eof = take_back(lx.tokens);
        usize at = lx.tokens.size();
        lex_c_runtime_extras(mixed_lib.runtime, lx, lx.tokens);
        mixed_lib.extras = lx.tokens.size() - at;
        lx.tokens.push_back(eof);
    }
    usize user_start = from_image ? 0 : lx.tokens.size() - 1;
    set_diag_file(std::strcmp(opt.input, "-") == 0 ? "<stdin>" : opt.input);
    diag_set_source(src.data(), src.size());
    diag_resolve_warning_groups(cxx);
    lex_options.line_map = user_map;
    lex_options.spellings = true;
    if (mixed) {
        Vec<Pair<const char*, const char*>> c_ranges;
        for (usize f = 0; f < plan.begin.size(); ++f) {
            usize end = f + 1 < plan.begin.size() ? plan.begin[f + 1] : src.size();
            if (!plan.search_cxx[plan.search_of[f]]) c_ranges.push_back({src.data() + plan.begin[f], src.data() + end});
        }
        lex_options.unit_langs = &unit_langs;
        lex_options.c_ranges = std::move(c_ranges);
    }
    ProviderPass prov;
    prov.x = &inc, prov.deps = &deps;
    prov.units = front_units;
    prov.main_lines = front_units ? &main_lines : nullptr;
    prov.foreign_main = &foreign_main_lines;
    parse_setup.foreign_reads = front_units ? &prov.foreign_reads : nullptr;
    prov.map = user_map;
    prov.input = opt.input;
    prov.sel = &sel;
    lx.providers = &ProviderPass::run;
    lx.providers_arg = &prov;
    lx.scoped_plugins = sel.scan.unsure ? nullptr : &sel.scan.scoped;
    PreprocessedText pp_text;
    if (opt.preprocess) {
        pp_text.input = std::strcmp(opt.input, "-") == 0 ? "<stdin>" : opt.input;
        pp_text.map = user_map, pp_text.markers = opt.linemarkers, pp_text.text = src;
        lx.preprocessed = [](void* arg, LexResult& l, usize base) {
            static_cast<PreprocessedText*>(arg)->write(l, base);
            return true;
        };
        lx.preprocessed_arg = &pp_text;
    }
    lex_options.files = !plan.first_line.empty() ? &plan : nullptr;
    lex_options.defer_macros = deferred ? StringView(all_intrinsic_macros()) : StringView();
    if ((opt.deps || object || !embed_dirs.empty()) && lex_options.files)
        plan_find = exchange(plan.find, &find_noting_embeds);
    if (lex_options.files) diag_set_end_lines(&plan.end_lines);
    struct LineMarks {
        explicit LineMarks(const Vec<Ftl::LineMark>* m) { Ftl::diag_set_line_marks(m); }
        ~LineMarks() { Ftl::diag_set_line_marks(nullptr); }
    } line_marks_guard(&lx.line_marks);
    if (mixed && from_image) lex(src, lx, false, place_mixed_library, &mixed_lib);
    else lex(src, lx, false, from_image ? place_library_tokens : nullptr, &load);
    if (lex_options.files) {
        lex_options.files = nullptr;
        if (opt.deps || object) {
            for (u32 f : plan.pushed) {
                deps.push_back(plan.paths[f]);
                if (opt.user_deps && plan.system[f]) system_deps.insert(plan.paths[f]);
            }
            deps.insert(deps.end(), embed_deps.begin(), embed_deps.end());
        }
        diag_set_line_order(&plan.order);
    }
    auto write_deps = [&](String rule, Vec<String> includes, StringView named) {
        String phony;
        erase_if(includes, [&](const String& h) { return system_deps.contains(h); });
        includes.insert(includes.end(), asm_reads.begin(), asm_reads.end());
        dep_list(rule, includes, load_deps, opt.dep_phony ? &phony : nullptr);
        rule += "\n" + phony;
        String to = opt.dep_file.empty() ? drop_ext(named) + ".d" : opt.dep_file;
        if (to == "-") return write_stdout(rule);
        write_whole(to, rule);
        if (cache_session) cache_session->wrote('f', to, std::move(rule));
    };
    if (opt.preprocess) {
        if (opt.dump_macros) pp_text.out = macro_definitions(lx);
        if (opt.deps_only) {
            if (opt.dep_file.empty()) opt.dep_file = opt.output_set ? opt.output : "-";
        } else if (opt.output_set && opt.output != "-") write_whole(opt.output, pp_text.out);
        else write_stdout(pp_text.out);
        if (opt.deps) {
            String obj = source_stem(opt.input) + ".o";
            write_deps((opt.dep_target.empty() ? make_quote(obj) : opt.dep_target) + ": " + make_quote(opt.input), deps,
                       opt.output_set && opt.output != "-" ? StringView(opt.output) : StringView(obj));
        }
        if (!opt.p1689_file.empty()) {
            String t;
            for (char ch : opt.p1689_target) {
                if (ch == '"' || ch == '\\') t += '\\';
                t += ch;
            }
            write_whole(opt.p1689_file,
                        "{\"rules\":[{\"primary-output\":\"" + t + "\"}],\"version\":0,\"revision\":0}\n");
        }
        diag_summary();
        return diag_errors() ? 1 : 0;
    }
    lx.scoped_plugins = nullptr;
    lx.providers = nullptr;
    if (from_image) user_start = reload_library_for_pasted_names(load, lx) + mixed_lib.extras;
    if (mixed) {
        lex_options.unit_langs = nullptr;
        lex_options.c_ranges.clear();
        parse_setup.unit_langs = &unit_langs;
        parse_setup.c_lib_begin = user_start - mixed_lib.extras;
        parse_setup.c_lib_end = user_start;
    }
    lex_options.spellings = false;
    lex_options.line_map = nullptr;
    struct MacroStarts {
        explicit MacroStarts(const Vec<SrcLoc>* s) { diag_fix_set_macro_starts(s); }
        ~MacroStarts() { diag_fix_set_macro_starts(nullptr); }
        MacroStarts(const MacroStarts&) = delete;
        MacroStarts& operator=(const MacroStarts&) = delete;
    } macro_starts_guard(&lx.macro_at);
    auto t1 = stamp();
    Ftl::LoopStats l1 = loops();

    set_target_vector_bytes(opt.isa & Avx2 ? 32 : 16);
    if constexpr (Ftl::target_fma_is_baseline) opt.isa |= Fma;
    target_isa_bits = opt.isa;
    target_attr_isa = Ftl::target_is_x64 ? target_attr_isa_x64 : nullptr;
    load_dirs = front_units ? (*units)[0].include_dirs : opt.quote_dirs;
    load_unit_dirs.clear();
    if (units && units->size() > 1)
        for (const Unit& u : *units) load_unit_dirs.push_back(u.include_dirs);
    if (!front_units)
        for (const String& d : opt.include_dirs)
            if (!contains(load_dirs, d)) load_dirs.push_back(d);
    Vec<const Plugin::Plugin*> emitters;
    if (!object && !lx.plugins_used.empty())
        emitters = Plugin::with_hook(lx.plugins_used, true);
    Plugin::whole_program = !object;
    parse_setup.main_optional = opt.assembly || object || opt.reactor;
    Program prog = parse(lx, user_start, cxx);
    if (opt.test_crash == 1) raise(SIGSEGV);
    if (opt.test_crash == 2) Ftl::fatal("internal: a check failed (--test-crash=internal)");
    Vec<Token>().swap(lx.tokens);
    lx.user_raw_owner.reset(), lx.user_raw = nullptr, lx.user_raw_n = 0;
    if (!object && !lx.plugins_used.empty() && !diag_errors()) [[unlikely]] {
        Vec<const Plugin::Plugin*> checks = Plugin::with_hook(lx.plugins_used, false);
        if (!checks.empty()) Plugin::run_checks(checks, typed_view(prog));
    }
    if (diag_errors() || diag_fix_mode() != FixMode::Off) diag_finish();
    if (hygiene && warn_on(Warn::Include)) {
        Vec<IncludeFile> h_files;
        Vec<IncludeEdge> h_edges;
        if (!plan.taken.empty()) plan.include_graph(main_text, h_files, h_edges);
        if (h_files.empty()) h_files.push_back({opt.input, std::move(main_text), false});
        include_report(h_files, h_edges, user_map, cxx);
    }
    front_end_cache_group(false);
    auto t2 = stamp();
    Ftl::LoopStats l2 = loops();
    auto object_deps = [&] {
        if (opt.dep_file.empty() && drop_ext(object) + ".d" == object) return;
        write_deps((opt.dep_target.empty() ? make_quote(object) : opt.dep_target) + ": " + make_quote(opt.input), deps,
                   object);
    };
    if (opt.syntax_only) {
        if (opt.deps && object) object_deps();
        diag_summary();
        return 0;
    }
    if (object) {
        if (cache_session) cache_session->inputs_done();
        Unit& u = (*units)[0];
        UnorderedSet<StringView> seen;
        char hex[24];
        for (const Vec<String>* list : {&deps, &load_deps})
            for (const String& h : *list)
                if (struct stat st; seen.insert(h).second && stat(h.c_str(), &st) == 0
                    && S_ISREG(st.st_mode)) {
                    std::snprintf(hex, sizeof hex, "%016llx ", static_cast<unsigned long long>(Ftl::fnv1a(read_file(h.c_str()))));
                    u.headers.push_back(hex + canonical_path(h));
                }
        link_summary(prog, cxx, u);
        String obj = Ftl::Backend::object_file(serialize_unit(u));
        write_whole(object, obj);
        if (cache_session) cache_session->wrote('f', object, std::move(obj));
        if (opt.deps) object_deps();
        diag_summary();
        return 0;
    }
    if constexpr (Ftl::target_has_host_names)
        for (const String& name : opt.exports) {
            auto it = find_if(prog.funcs, [&](const Func* f) {
                return f->body && !(f->attrs & Ftl::FnAttr::Internal) && interner().name(f->name) == name;
            });
            if (it == prog.funcs.end()) fatal("-Wl,--export={}: no function '{}' is defined", name, name);
            prog.host_names[*it][2] = interner().intern(name) + 1;
            if (!contains(prog.roots, *it)) prog.roots.push_back(*it);
        }
    if (!prog.main && !opt.assembly && !opt.reactor) fatal("undefined reference to 'main'");
    if (!prog.main)
        for (Func* f : prog.funcs)
            if (f->body && !f->runtime && !f->lazy && !f->dispatcher && !f->implicit) prog.roots.push_back(f);
    Vec<Plugin::Emitted> emitted;
    if (!emitters.empty() && !opt.emit_ir) {
        bool lift = Plugin::link_warnings && diag_no_warnings();
        if (lift) diag_set_no_warnings(false);
        Plugin::run_emitters(emitters, typed_view(prog), emitted);
        if (lift) diag_set_no_warnings(true);
        if (diag_errors()) diag_finish();
    }

    IR::LowerOptions lo;
    lo.lifetime_marks = opt.opt_level > 0;
    lo.strict_aliasing = opt.link.strict_aliasing && !lx.may_alias;
    lo.debug = opt.link.debug || !opt.facts.empty();
    lo.debug_vars = opt.link.debug && opt.opt_level == 0;
    lo.call_scan = opt.opt_level == 0;
    Vec<String> unit_names;
    if (units && units->size() > 1) {
        String cwd = current_dir();
        cwd += cwd.empty() ? "//" : "/";
        for (const Unit& u : *units) {
            String n = u.shown.empty() ? u.path : u.shown;
            unit_names.push_back(n.starts_with(cwd) ? n.substr(cwd.size()) : n);
        }
        lo.units = &unit_names;
    }
    UnorderedSet<const Func*> reached;
    if (warn_on(Warn::UnusedFunction)) lo.reached = &reached;
    Vec<IR::UndefinedUse> undefined_uses;
    lo.undefined = &undefined_uses;
    lo.link = !opt.assembly;
    IR::Module mod = IR::lower(prog, lo);
    if (opt.pgo != Options::Pgo::None) {
        String path = opt.profile.empty() ? opt.output + ".ftlprof" : opt.profile;
        if (String cwd = current_dir(); !path.starts_with("/") && !cwd.empty()) path = cwd + "/" + path;
#include "ftlc_src_digest.h"
#ifdef FTLC_PLUGINS
        String id = FTLC_SRC_DIGEST "+plugins";
#else
        String id = FTLC_SRC_DIGEST;
#endif
        if (opt.pgo == Options::Pgo::Generate) IR::instrument_profile(mod, path, id);
        else if (int got = IR::attach_profile(mod, path, id); got && !Ftl::diag_no_warnings()) {
            String shown = opt.profile.empty() ? opt.output + ".ftlprof" : opt.profile;
            Ftl::diag_driver_message(false, "-fprofile-use: " + shown
                                                + (got == 1 ? ": no profile: the result is the plain build"
                                                            : ": the profile does not match this program (its source "
                                                              "or the compiler changed since it was recorded): "
                                                              "ignored; record it again with -fprofile-generate"));
        }
    }
    if (lo.reached) report_unused_functions(prog, reached);
    if (undefined_uses.empty()) release_ast();
    auto t3 = stamp();
    Ftl::LoopStats l3 = loops();

    mod.avx2 = (opt.isa & Avx2) != 0;
    mod.reactor = opt.reactor;
    mod.max_memory = opt.max_memory;
    mod.null_checks = !opt.link.delete_null_checks || (Ftl::sanitize.checks & Ftl::SanNull);
    mod.zmm = opt.zmm && (opt.isa & Avx512);
    mod.avx512 = (opt.isa & Avx512) != 0;
    mod.popcnt = (opt.isa & Popcnt) != 0 || Ftl::target_popcnt_is_baseline;
    Ftl::popcnt_insn = mod.popcnt;
    mod.isa = opt.isa | (mod.popcnt ? Popcnt : 0);
    mod.fma = (opt.isa & Fma) != 0;
    Backend::CodegenOptions co;
    co.optimize = opt.opt_level > 0;
    co.isa = opt.isa;
    co.debug = opt.link.debug, co.input = opt.input, co.cxx = cxx;
    co.symbols = opt.assembly;
    co.stack_protector = Ftl::stack_protector;
    co.frame_pointer = opt.link.frame_pointer;
    Backend::Executable exe(co);
    bool inline_notes = opt.opt_level > 0 && warn_on(Warn::Perf);
    if (inline_notes) IR::collect_inline_notes(true);
    bool facts = !opt.facts.empty() && !opt.emit_ir;
    static Backend::FuncMemo memo;
    if (Ftl::target_is_x64 && !opt.emit_ir && !inline_notes && !facts && opt.pgo == Options::Pgo::None && !co.debug
        && !co.symbols && !debug_env().syms) {
#if defined(FTL_ARCH_X64)
        exe.copies = true;
#endif
        memo.init();
        Backend::func_memo = &memo;
        bool pack = Backend::func_code_cache && opt.opt_level > 0;
        exe.memo_on = memo.image || !memo.record.empty() || !memo.disk.empty() || pack;
        exe.memo_all = !memo.disk.empty() || pack;
    }
    if (facts) IR::Facts::on = true, IR::Facts::begin(mod);
    IR::optimize(mod, opt.opt_level, opt.emit_ir ? nullptr : &exe);
    if (exe.memo_on && memo.verify)
        std::fprintf(stderr, "ftlc: runtime memo: %zu functions verified\n", memo.hits.load());
    if (facts) IR::Facts::write(opt.facts, mod, opt.opt_level);
    if (inline_notes) report_inline_notes(prog, IR::take_inline_notes());
    for (const IR::Function* f : mod.funcs)
        if (u64 at = f->asm_impossible_at)
            error(SrcLoc{u32(at >> 24), u32(at & 0xffffff)}, "{}", asm_invalid_message(at));
    if (diag_errors()) diag_finish();
    if (!undefined_uses.empty()) {
        erase_if(undefined_uses, [](const IR::UndefinedUse& u) { return !u.irf->undefined_called; });
        if (!undefined_uses.empty() && !opt.assembly) {
            link_again(prog, undefined_uses);
            IR::report_undefined(prog, undefined_uses, lo.units);
        }
        release_ast();
    }
    auto t4 = stamp();
    Ftl::LoopStats l4 = loops();
    if (opt.emit_ir) {
        IR::print(mod, stdout);
        diag_summary();
        return 0;
    }
    if (opt.assembly) {
        if constexpr (Ftl::arch_info.elf_machine == 0
                      || Ftl::target_os_windows)
            fatal(
                "-S: no listing for target {} yet ({})", Ftl::target_name(),
                Ftl::target_os_unix ? "objdump -d shows an executable's code; -g adds a symbol table"
                                    : "wasm2wat prints the module ftlc writes");
        String tmpl_s = Ftl::temp_root() + "/ftlc-S-exe-XXXXXX";
        char* tmpl = tmpl_s.data();
        int fd = mkstemp(tmpl);
        if (fd < 0) fatal("-S: cannot create a temporary file: {}", std::strerror(errno));
        close(fd);
        exe.write(tmpl);
        StringSet names;
        for (const IR::Function* f : mod.funcs)
            if (!f->is_runtime && !f->name.starts_with("__ftl_")) {
                String n;
                append_shown_name(n, f->name);
                names.insert(n);
            }
        String header = "# " + String(opt.input) + ": FTLC " + String(ftlc_public_version) + (opt.opt_level == 2 ? " -Os" : opt.opt_level ? " -O3" : " -O0")
            + ", the machine code of the program's functions (decoded by objdump; not meant to be re-assembled)\n";
        String error, listing = AsmListing().make(tmpl, names, header, error);
        unlink(tmpl);
        if (!error.empty()) fatal("{}", error);
        if (opt.output == "-") write_stdout(listing);
        else write_whole(opt.output, listing);
        if (opt.deps) {
            String named = opt.output_set && opt.output != "-" ? opt.output : source_stem(opt.input) + ".o";
            write_deps((!opt.dep_target.empty() ? opt.dep_target : make_quote(named)) + ": " + make_quote(opt.input), deps,
                       named);
        }
        diag_summary();
        return 0;
    }
    if (cache_session) cache_session->inputs_done();
    String exe_bytes;
    if (cache_session) Ftl::output_copy = &exe_bytes;
    exe.write(opt.output.c_str());
    Ftl::output_copy = nullptr;
    if (cache_session) cache_session->wrote('x', opt.output, std::move(exe_bytes));
    {
        Vec<String> outputs;
        if (opt.output != "/dev/null" || !opt.plugin_out.empty()) {
            int errors = diag_errors();
            String dir = opt.plugin_out.empty() ? opt.output + ".out" : opt.plugin_out;
            usize said = cache_session ? cache_session->result.err.size() : 0;
            Plugin::write_outputs(dir, emitted, opt.plugin_trace, outputs);
            if (cache_session) {
                cache_session->storable &= cache_session->result.err.size() == said;
                cache_session->result.emitters = true;
                cache_session->result.plugin_dir = dir;
                for (const Plugin::Emitted& f : emitted)
                    cache_session->result.outputs.push_back({'p', f.path, f.bytes, f.plugin ? f.plugin->name : ""});
            }
            if (diag_errors() > errors) {
                struct stat st;
                if (lstat(opt.output.c_str(), &st) == 0 && S_ISREG(st.st_mode)) unlink(opt.output.c_str());
                diag_finish();
            }
        }
        if (opt.deps) {
            String d = opt.dep_target.empty() ? make_quote(opt.output) : opt.dep_target;
            for (const String& f : outputs) d += " \\\n " + make_quote(f);
            d += ":";
            if (units)
                for (const Unit& u : *units) d += " \\\n " + make_quote(u.shown.empty() ? u.path : u.shown);
            else d += " \\\n " + make_quote(opt.input);
            write_deps(std::move(d), deps, opt.output);
        }
    }
    auto t5 = stamp();
    Ftl::LoopStats l5 = loops();
    if (opt.time_json) {
        auto s = [](Clock::time_point a, Clock::time_point b) { return std::chrono::duration<f64>(b - a).count(); };
        std::fprintf(
            stderr, "{\"lex\": %.6f, \"parse\": %.6f, \"lower\": %.6f, \"optimize\": %.6f, \"codegen\": %.6f, \"total\": %.6f}\n",
            s(t0, t1), s(t1, t2), s(t2, t3), s(t3, t4), s(t4, t5), s(t0, t5)
        );
    }

    if (opt.time_phases) {
        auto us = [](Clock::time_point a, Clock::time_point b) {
            return std::chrono::duration<f64, std::micro>(b - a).count();
        };
        bool c = diag_color();
        const char* D = c ? "\x1b[2m" : "";
        const char* B = c ? "\x1b[1m" : "";
        const char* G = c ? "\x1b[36m" : "";
        const char* R = c ? "\x1b[0m" : "";
        f64 total = us(t0, t5);
        struct Phase {
            const char* name;
            f64 t;
            Ftl::LoopStats a, b;
        } phases[] = {
            {"lex + preprocess", us(t0, t1), l0, l1},
            {"parse + sema", us(t1, t2), l1, l2},
            {"lower to IR", us(t2, t3), l2, l3},
            {"optimize + codegen", us(t3, t4), l3, l4},
            {"write object", us(t4, t5), l4, l5}
        };
        std::fprintf(
            stderr, "%sftlc --time%s  %s%s, -O%s, library from %s%s\n", B, R, D, opt.input, opt.opt_level == 2 ? "s" : opt.opt_level ? "3" : "0", lib_from, R
        );
        for (const Phase& p : phases) {
            f64 frac = total > 0 ? p.t / total : 0;
            int bar = int(frac * 24 + 0.5);
            String bars;
            for (int k = 0; k < bar; ++k) bars += "\xe2\x96\x88";
            std::fprintf(
                stderr, "  %-18s %9.1f us  %s%5.1f%%%s  %s%s%s\n", p.name, p.t, D, frac * 100, R, G, bars.c_str(), R
            );
            if (u64 loops = p.b.loops - p.a.loops)
                std::fprintf(stderr, "  %s  %llu parallel loops, %llu threaded: work %.1f us, took %.1f us%s\n", D,
                             static_cast<unsigned long long>(loops),
                             static_cast<unsigned long long>(p.b.threaded - p.a.threaded),
                             f64(p.b.work - p.a.work) / 1000, f64(p.b.took - p.a.took) / 1000, R);
        }
        std::fprintf(stderr, "  %s%-18s %9.1f us%s\n", B, "total", total, R);
    }
    diag_summary();
    if (skip_teardown && !cache_session && !std::getenv("FTLC_PROFILE")) {
        std::fflush(nullptr);
        _exit(0);
    }
    return 0;
}

int compile_main(Options& opt);

int replay(const Ftl::BuildCache::Result& r) {
    using namespace Ftl;
    std::fwrite(r.err.data(), 1, r.err.size(), stderr);
    for (const BuildCache::Output& o : r.outputs) {
        if (o.kind != 'x') continue;
        Ftl::write_output_file(o.path.c_str(), {StringView(o.bytes)}, true);
    }
    if (r.emitters) {
        Vec<Plugin::Emitted> files;
        for (const BuildCache::Output& o : r.outputs)
            if (o.kind == 'p') {
                const Plugin::Plugin* pl = nullptr;
                for (const Plugin::Plugin* p : Plugin::all())
                    if (o.plugin == p->name) pl = p;
                files.push_back({pl, o.path, o.bytes, {}});
            }
        Vec<String> written;
        Plugin::write_outputs(r.plugin_dir, files, false, written);
        if (diag_errors()) {
            for (const BuildCache::Output& o : r.outputs) {
                struct stat st;
                if (o.kind == 'x' && lstat(o.path.c_str(), &st) == 0 && S_ISREG(st.st_mode)) unlink(o.path.c_str());
            }
            diag_finish();
        }
    }
    for (const BuildCache::Output& o : r.outputs)
        if (o.kind == 'f') write_whole(o.path, o.bytes);
    diag_summary();
    return 0;
}

StringView uncached_variable() {
    static constexpr StringView same_output[] = {"FTLC_CACHE=", "FTLC_CACHE_DIR=", "FTLC_CACHE_SIZE=",
        "FTLC_CACHE_VERIFY=", "FTLC_NOCACHE=", "FTLC_JOBS=", "FTLC_MIN_PARALLEL_WORK=",
        "FTLC_VERIFY_IR=", "FTLC_RUN_CACHE_MAX=", "FTLC_DIFF_TIMEOUT=", "FTLC_REQUIRE_LEVEL=",
        "FTLC_LINK_AGAIN="};
    for (char** e = environ; *e; ++e) {
        StringView v(*e);
        if (v.starts_with("FTLC_") && none_of(same_output, [&](StringView a) { return v.starts_with(a); }))
            return v.substr(0, v.find('='));
    }
    return {};
}

bool cache_key(const Options& opt, int argc, char** argv, const Ftl::BuildCache::Config& cfg, Ftl::Hash128& key,
               Ftl::Hash128& pack) {
    if (opt.emit_ir || opt.syntax_only || opt.preprocess || opt.assembly || opt.time_phases
        || opt.time_json || opt.plugin_trace || !opt.facts.empty()
        || opt.pgo != Options::Pgo::None || !opt.pgo_train.empty()
        || opt.fix != Ftl::FixMode::Off)
        return false;
    usize sources = 0;
    for (const char* in : opt.inputs) {
        if (in[0] == '-' && !in[1]) return false;
        sources += !is_object_path(in);
    }
    if (opt.compile_only && sources != 1) return false;
    if (!uncached_variable().empty()) return Ftl::BuildCache::count_outcome(cfg, 2), false;
    String id = Ftl::BuildCache::build_id(cfg);
    if (id.empty()) return false;
    String cwd = Ftl::current_dir();
    if (cwd.empty()) return false;
    Ftl::Hasher h;
    h.field("ftlc build cache 1").field(id).field(Ftl::target_name()).field(cwd);
    h.add_u64(Ftl::diag_color());
    for (const Ftl::Plugin::Plugin* p : Ftl::Plugin::all()) h.field(p->name);
    Ftl::Hasher p;
    p.field("ftlc function code pack 1").field(id).field(Ftl::target_name()).field(cwd);
    for (int i = 1; i < argc; ++i) {
        StringView a(argv[i]);
        if (a.starts_with("--cache")) continue;
        if (a == "-j" && i + 1 < argc) {
            ++i;
            continue;
        }
        if (a.starts_with("-j") && a.size() > 2) continue;
        h.field(a);
        if (a == "-o" && i + 1 < argc) h.field(argv[++i]);
        else if (!a.starts_with("-o") && !a.starts_with(link_want_flag)) p.field(a);
        if (a.starts_with("-m") && a.ends_with("=native")) h.add_u64(isa_native()), p.add_u64(isa_native());
    }
    if (const char* sde = std::getenv("SOURCE_DATE_EPOCH")) h.field("SOURCE_DATE_EPOCH"), h.field(sde);
    key = h.finish();
    pack = p.finish();
    return true;
}

#include "driver/run.cpp"

static char crash_line[1024];
static usize crash_at = 0, crash_len = 0;
static void on_crash(int sig) {
    char line[sizeof crash_line + 4];
    usize n = crash_at;
    std::memcpy(line, crash_line, n);
    if (sig >= 10) line[n++] = char('0' + sig / 10 % 10);
    line[n++] = char('0' + sig % 10);
    std::memcpy(line + n, crash_line + crash_at, crash_len - crash_at);
    (void)!write(2, line, n + crash_len - crash_at);
    signal(SIGALRM, [](int) { _exit(4); });
    for (int s : {SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGFPE}) signal(s, [](int) { _exit(4); });
#if !defined(__wasi__)
    alarm(2);
#endif
    Ftl::diag_drain_held();
    _exit(4);
}
static void catch_crashes(const Vec<const char*>& inputs) {
#if !defined(__SANITIZE_ADDRESS__)
    String s = "ftlc: internal compiler error (signal ";
    crash_at = s.size();
    s += ")";
    for (usize k = 0; k < inputs.size(); ++k) s += (k ? ", " : " while compiling "), s += inputs[k];
    s += "\nThis is a bug in FTLC. Report it: https://rysana.com/ftlc/issues\n";
    if constexpr (Ftl::host_is_experimental) s += Ftl::experimental_host(false);
    crash_len = min(s.size(), sizeof crash_line);
    std::memcpy(crash_line, s.data(), crash_len);
    Ftl::alternate_signal_stack();
    struct sigaction sa{};
    sa.sa_handler = on_crash;
    sa.sa_flags = SA_ONSTACK | SA_NODEFER;
    for (int s : {SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGFPE}) sigaction(s, &sa, nullptr);
#endif
}

int main_on_large_stack(int argc, char** argv) {
    using namespace Ftl;
    auto [rsp_argc, rsp_argv] = expand_response_files(argc, argv);
    argc = rsp_argc, argv = rsp_argv;
    if (argc >= 2 && std::strcmp(argv[1], "help") == 0) help(argc > 2 ? argv[2] : nullptr);
    if (argc >= 2 && std::strcmp(argv[1], "run") == 0) return Run::main(argc, argv, 2, false);
    if (argc >= 2 && std::strcmp(argv[1], "upgrade") == 0)
        return argc > 2 && (!std::strcmp(argv[2], "--help") || !std::strcmp(argv[2], "-h")) ? Upgrade::help()
                                                                                         : Upgrade::main(argc, argv);
    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--diff-opt") == 0) return Run::main(argc, argv, 1, true);
        if (argv[i][0] != '-') break;
        if (takes_value(argv[i])) ++i;
    }
    int cache_flag = -1;
    for (int i = 1; i < argc; ++i) {
        StringView a(argv[i]);
        if (a == "--cache" || a == "--cache=on") cache_flag = 1;
        else if (a == "--cache=off") cache_flag = 0;
        else if (a == "--cache=stats" || a == "--cache=clear")
            return BuildCache::stats_or_clear_command(BuildCache::config(cache_flag, true), a.substr(8),
                                                     uncached_variable());
        else if (a.starts_with("--cache=")) option_error("'%s': expected on, off, stats or clear", argv[i]);
        else if (takes_value(a)) ++i;
    }
    WpArgs wp = expand_wp_options(argc, argv);
    Options opt = parse_args(wp.argc, wp.argv);
#if defined(__ftl_windows__)
    if (opt.output_set && !opt.compile_only && !opt.assembly && !opt.preprocess && !opt.syntax_only
        && opt.output.find('.', opt.output.rfind('/') + 1) == String::npos && !opt.output.starts_with("/dev/")
        && opt.output != "NUL")
        opt.output += ".exe";
#endif
    catch_crashes(opt.inputs);
    if (wp.source_dep_target && opt.deps && opt.input)
        opt.dep_target = make_quote(source_stem(opt.input) + ".o");
    BuildCache::Config cache_cfg = BuildCache::config(cache_flag);
    Hash128 key, pack_key;
    if (cache_cfg.enabled && cache_key(opt, argc, argv, cache_cfg, key, pack_key)) {
        static CacheSession session;
        session.key = key;
        BuildCache::Result hit;
        if (BuildCache::lookup(cache_cfg, session.key, hit)) {
            BuildCache::count_outcome(cache_cfg, 0);
            return replay(hit);
        }
        cache_session = &session;
        String pack_path = BuildCache::entry_path(cache_cfg, 'p', pack_key);
        if (Ftl::read_regular_file(pack_path, session.pack)
            && !BuildCache::decode_pack(session.pack, session.funcs.old)) {
            session.funcs.old.clear();
            unlink(pack_path.c_str());
        } else if (!session.pack.empty()) {
            BuildCache::touch(pack_path);
        }
        session.funcs.salt = BuildCache::build_id(cache_cfg);
        const char* verify = std::getenv("FTLC_CACHE_VERIFY");
        session.funcs.verify = verify && *verify && std::strcmp(verify, "0") != 0;
        Backend::func_code_cache = &session.funcs;
        Track::recorder = &session.rec;
        diag_capture(&session.result.err);
        int status = compile_main(opt);
        diag_capture(nullptr);
        Track::recorder = nullptr;
        Backend::func_code_cache = nullptr;
        if (status == 0 && !session.funcs.fresh.empty()) {
            if (session.funcs.misses.load() || session.funcs.old.empty())
                BuildCache::put_atomic(pack_path, BuildCache::encode_pack(session.funcs.fresh));
            if (session.funcs.verify)
                std::fprintf(stderr, "function code cache: %zu reused (verified), %zu generated\n",
                             session.funcs.hits.load(), session.funcs.misses.load());
        }
        if (status == 0 && session.storable && !session.rec.uncacheable) {
            BuildCache::store(cache_cfg, session.key, std::move(session.rec.entries), session.result);
            BuildCache::count_outcome(cache_cfg, 1);
        } else {
            BuildCache::count_outcome(cache_cfg, 2);
        }
        return status;
    }
    return compile_main(opt);
}

int compile_main(Options& opt) {
    using namespace Ftl;
    if (opt.assembly && !opt.preprocess && !opt.syntax_only) {
        if (opt.inputs.size() > 1 && opt.output_set && opt.output != "-"
            && any_of(opt.inputs, [&](const char* in) { return asm_extension(in) == 2; }))
            usage("cannot specify '-o' with '-S' and several files when one is a .S file", nullptr);
        Vec<const char*> rest;
        Vec<Options::Lang> langs;
        for (usize k = 0; k < opt.inputs.size(); ++k) {
            Options::Lang l = input_lang(opt, opt.inputs[k], k);
            if (l < Options::Lang::Asm) {
                rest.push_back(opt.inputs[k]), langs.push_back(opt.input_langs[k]);
            } else if (l == Options::Lang::AsmCpp) {
                String t = asm_preprocess(opt, opt.inputs[k], read_source(opt.inputs[k]), opt.linemarkers);
                if (opt.output_set && opt.output != "-") write_whole(opt.output, t);
                else write_stdout(t);
            }
        }
        if (rest.empty()) return 0;
        opt.inputs = std::move(rest), opt.input_langs = std::move(langs), opt.input = opt.inputs[0];
        opt.compile_only = false;
        if (!opt.output_set && !opt.inputs.empty()) opt.output = source_stem(opt.inputs[0]) + ".s";
    }
    auto forked = [](const char* what, auto&& fn) {
#if defined(__wasi__)
        static_cast<void>(fn);
        return (Ftl::fatal("%s is not available in the WebAssembly ftlc", what), 1);
#else
        static_cast<void>(what);
        pid_t pid = Ftl::Run::fork_child();
        if (pid == 0) std::exit(fn());
        int ws = 0;
        return Ftl::Run::exit_status(waitpid(pid, &ws, 0) < 0 ? -1 : ws);
#endif
    };
    if (!opt.pgo_train.empty()) {
        String dir_s = Ftl::temp_root() + "/ftlc-pgo-XXXXXX";
        char* dir = dir_s.data();
        if (!mkdtemp(dir)) fatal("--pgo-train: cannot create a temporary directory: {}", std::strerror(errno));
        String exe = String(dir) + "/exe", prof = exe + ".ftlprof", cmd = opt.pgo_train, quoted = "'";
        for (char c : exe) {
            if (c == '\'') quoted += "'\\''";
            else quoted += c;
        }
        quoted += '\'';
        for (usize at = 0; (at = cmd.find("{exe}", at)) != String::npos; at += quoted.size())
            cmd.replace(at, 5, quoted);
        Options gen = opt, use = opt;
        gen.pgo_train.clear(), use.pgo_train.clear();
        gen.time_phases = gen.time_json = use.time_phases = use.time_json = gen.deps = false;
        gen.pgo = Options::Pgo::Generate, use.pgo = Options::Pgo::Use;
        gen.profile = use.profile = prof, gen.output = exe;
        auto t0 = Clock::now();
        int failed = forked("--pgo-train", [&] { return compile_main(gen); });
        auto t1 = Clock::now();
        if (!failed) {
            setenv("FTLC_PROFILE", prof.c_str(), 1);
            int status = Run::exit_status(Run::spawn({"/bin/sh", "-c", cmd}, -1, -1, -1, 0));
            unsetenv("FTLC_PROFILE");
            if (access(prof.c_str(), F_OK) != 0) use.pgo = Options::Pgo::None;
            if (access(prof.c_str(), F_OK) != 0 && !Ftl::diag_no_warnings())
                Ftl::diag_driver_message(false, "--pgo-train: the training run wrote no profile (exit " + std::to_string(status)
                                                    + "; did the program end with _exit?): the result is the plain build");
        }
        auto t2 = Clock::now();
        if (!failed) failed = forked("--pgo-train", [&] { return compile_main(use); });
        auto t3 = Clock::now();
        unlink(exe.c_str()), unlink(prof.c_str()), rmdir(dir);
        auto s = [](Clock::time_point a, Clock::time_point b) { return std::chrono::duration<f64>(b - a).count(); };
        if (opt.time_phases)
            std::fprintf(stderr, "ftlc --pgo-train  instrumented compile %.3f s, training run %.3f s, final compile "
                         "%.3f s, total %.3f s\n", s(t0, t1), s(t1, t2), s(t2, t3), s(t0, t3));
        if (opt.time_json)
            std::fprintf(stderr, "{\"pgo_gen\": %.6f, \"pgo_train\": %.6f, \"pgo_use\": %.6f, \"pgo_total\": %.6f}\n",
                         s(t0, t1), s(t1, t2), s(t2, t3), s(t0, t3));
        return failed;
    }
    if (opt.preprocess) {
        if (opt.output_set && opt.inputs.size() > 1) usage("cannot specify '-o' with '-E' and several files", nullptr);
        int status = 0;
        for (const char* in : opt.inputs) {
            if (is_object_path(in)) usage("-E: not a source file:", in);
            if (Options::Lang l = input_lang(opt, in); l >= Options::Lang::Asm) {
                String t = read_source(in);
                if (l == Options::Lang::AsmCpp) t = asm_preprocess(opt, in, t, opt.linemarkers);
                if (opt.output_set && opt.output != "-") write_whole(opt.output, t);
                else write_stdout(t);
                continue;
            }
            opt.input = in;
            if (opt.inputs.size() == 1) return compile(opt, nullptr, nullptr);
            status = max(status, forked("-E of several sources", [&] { return compile(opt, nullptr, nullptr); }));
        }
        return status;
    }
    if (opt.compile_only || opt.syntax_only) {
        if (!opt.facts.empty() && opt.compile_only && !Ftl::diag_no_warnings())
            Ftl::diag_driver_message(false, "--facts is written by the link: an object leaves optimization to it");
        Vec<const char*> sources;
        for (const char* in : opt.inputs)
            if (!is_object_path(in)) sources.push_back(in);
            else if (!Ftl::diag_no_warnings())
                Ftl::diag_driver_message(false, String(in) + ": linker input file unused because linking not done");
        if (opt.output_set && sources.size() > 1 && !opt.syntax_only)
            usage("cannot specify '-o' with '-c' and several files", nullptr);
        int status = 0;
        for (const char* in : sources) {
            String out = opt.output_set ? opt.output : source_stem(in) + ".o";
            auto one = [&] {
                Vec<Unit> units;
                units.push_back(unit_from_source(opt, in));
                opt.input = in;
                if (sources.size() > 1) catch_crashes({in});
                return compile(opt, &units, out.c_str());
            };
            if (sources.size() == 1) return one();
            const char* what = opt.syntax_only ? "-fsyntax-only of several sources" : "-c of several sources";
            status = max(status, forked(what, one));
        }
        return status;
    }
    Vec<Vec<Unit>> lib_units(opt.libs.size());
    Vec<String> lib_paths(opt.libs.size());
    bool libs_linked = false;
    for (usize l = 0; l < opt.libs.size() && !opt.assembly; ++l) {
        const String& name = opt.libs[l].second;
        for (const String& dir : opt.lib_dirs)
            if (String p = dir + "/" + (name.starts_with(':') ? name.substr(1) : "lib" + name + ".a"); file_exists(p)) {
                if (!contains(lib_paths.begin(), lib_paths.begin() + l, p))
                    read_objects(p.c_str(), lib_units[l], runtime_library(name));
                lib_paths[l] = std::move(p);
                break;
            }
        if (lib_paths[l].empty() && !runtime_library(name))
            Ftl::fatal(
                "-l%s: FTLC does not link prebuilt libraries (it builds a program and its dependencies from source): "
                "add the library's sources to the command", name.c_str()
            );
        libs_linked |= !lib_units[l].empty();
    }
    if (opt.inputs.size() == 1 && !is_object_path(opt.input) && !libs_linked
        && input_lang(opt, opt.input) < Options::Lang::Asm)
        return compile(opt, nullptr, nullptr);
    Vec<Unit> units;
    bool sources = false;
    StringSet archives;
    auto first_mention = [&](const String& p) {
        return !p.ends_with(".a") || archives.insert(canonical_path(p)).second;
    };
    Vec<String> dirs;
    for (const String& d : opt.include_dirs) dirs.push_back(canonical_path(d));
    for (usize k = 0; k <= opt.inputs.size(); ++k) {
        for (usize l = 0; l < opt.libs.size(); ++l)
            if (opt.libs[l].first == k && !lib_units[l].empty() && first_mention(lib_paths[l]))
                std::ranges::move(lib_units[l], std::back_inserter(units));
        if (k == opt.inputs.size()) break;
        const char* in = opt.inputs[k];
        if (!is_object_path(in)) units.push_back(unit_from_source(opt, in, &dirs, k)), units.back().fresh = sources = true;
        else if (first_mention(in)) read_objects(in, units);
    }
    select_members(units);
    if (opt.level_default) {
        int objects = -1;
        for (const Unit& u : units) objects = u.fresh ? objects : max(objects, u.opt_level);
        if (objects >= 0) {
            opt.opt_level = objects;
            for (Unit& u : units) u.opt_level = u.fresh ? objects : u.opt_level;
        }
    }
    if (units.empty()) Ftl::fatal("undefined reference to 'main'");
    bool all_w = std::all_of(units.begin(), units.end(), [](const Unit& u) { return u.no_warnings; });
    if (!sources || all_w) {
        Ftl::diag_set_no_warnings(true);
        Ftl::Plugin::link_warnings = !all_w;
    } else {
        Vec<String> quiet;
        for (const Unit& u : units)
            if (!u.fresh) quiet.push_back(u.shown.empty() ? u.path : u.shown);
        Ftl::diag_set_quiet_files(std::move(quiet));
    }
    return compile(opt, &units, nullptr);
}

#if defined(__FTLC__) && defined(__x86_64__) && defined(__linux__)
#if defined(__AVX2__) && defined(__BMI2__)
#define FTL_GATE_HEAD "ftlc: this build needs a CPU with AVX2 and BMI2 (Intel Haswell, 2013, or newer); missing:"
#else
#define FTL_GATE_HEAD "ftlc: this build needs a newer CPU; missing:"
#endif
#define FTL_CPUID(leaf, a, b, c, d) __asm__ volatile("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(leaf), "c"(sub))
__attribute__((target("arch=x86-64"), noinline)) static void gate_say(const char* s, long n) {
    long r;
    __asm__ volatile("syscall" : "=a"(r) : "a"(1L), "D"(2L), "S"(s), "d"(n) : "rcx", "r11", "memory");
}
extern "C" __attribute__((target("arch=x86-64"), noinline)) void __ftl_cpu_gate() {
    unsigned max, b0, c0, d0, a1, b1, c1, d1, a7 = 0, b7 = 0, c7, d7, ad = 0, bd, cd, dd, ae, be, ce = 0, de;
    unsigned sub = 0, xcr = 0, xd;
    FTL_CPUID(0u, max, b0, c0, d0);
    FTL_CPUID(1u, a1, b1, c1, d1);
    if (max >= 7) FTL_CPUID(7u, a7, b7, c7, d7);
    sub = 1;
    if (max >= 13) FTL_CPUID(13u, ad, bd, cd, dd);
    sub = 0;
    FTL_CPUID(0x80000001u, ae, be, ce, de);
    if (c1 >> 27 & 1) __asm__ volatile("xgetbv" : "=a"(xcr), "=d"(xd) : "c"(0));
    constexpr unsigned need_c1 = 0
#if defined(__SSSE3__)
        | 1u << 9
#endif
#if defined(__SSE4_1__)
        | 1u << 19
#endif
#if defined(__SSE4_2__)
        | 1u << 20
#endif
#if defined(__POPCNT__)
        | 1u << 23
#endif
#if defined(__PCLMUL__)
        | 1u << 1
#endif
#if defined(__MOVBE__)
        | 1u << 22
#endif
#if defined(__XSAVE__)
        | 1u << 26
#endif
#if defined(__AVX__)
        | 1u << 28
#endif
#if defined(__F16C__)
        | 1u << 29
#endif
#if defined(__RDRND__)
        | 1u << 30
#endif
#if defined(__FMA__)
        | 1u << 12
#endif
        ;
    constexpr unsigned need_b7 = 0
#if defined(__AVX2__)
        | 1u << 5
#endif
#if defined(__BMI__)
        | 1u << 3
#endif
#if defined(__BMI2__)
        | 1u << 8
#endif
#if defined(__AVX512F__)
        | 1u << 16
#endif
        ;
    constexpr unsigned need_ce = 0
#if defined(__LZCNT__)
        | 1u << 5
#endif
        ;
    constexpr unsigned need_ad = 0
#if defined(__XSAVEOPT__)
        | 1u
#endif
        ;
    constexpr unsigned need_xcr = 0
#if defined(__AVX__)
        | 6u
#endif
#if defined(__AVX512F__)
        | 0xE6u
#endif
        ;
    if ((c1 & need_c1) == need_c1 && (b7 & need_b7) == need_b7 && (ce & need_ce) == need_ce
        && (ad & need_ad) == need_ad && (xcr & need_xcr) == need_xcr)
        return;
    bool bad = false;
#define FTL_GATE(have, name)                                       \
    if (!(have)) {                                                 \
        if (!bad) gate_say(FTL_GATE_HEAD, sizeof FTL_GATE_HEAD - 1); \
        bad = true;                                                \
        gate_say(" " name, sizeof name);                           \
    }
#if defined(__SSSE3__)
    FTL_GATE(c1 >> 9 & 1, "SSSE3")
#endif
#if defined(__SSE4_1__)
    FTL_GATE(c1 >> 19 & 1, "SSE4.1")
#endif
#if defined(__SSE4_2__)
    FTL_GATE(c1 >> 20 & 1, "SSE4.2")
#endif
#if defined(__POPCNT__)
    FTL_GATE(c1 >> 23 & 1, "POPCNT")
#endif
#if defined(__PCLMUL__)
    FTL_GATE(c1 >> 1 & 1, "PCLMUL")
#endif
#if defined(__MOVBE__)
    FTL_GATE(c1 >> 22 & 1, "MOVBE")
#endif
#if defined(__XSAVE__)
    FTL_GATE(c1 >> 26 & 1, "XSAVE")
#endif
#if defined(__XSAVEOPT__)
    FTL_GATE(ad & 1, "XSAVEOPT")
#endif
#if defined(__AVX__)
    FTL_GATE((c1 >> 28 & 1) && (xcr & 6) == 6, "AVX")
#endif
#if defined(__F16C__)
    FTL_GATE(c1 >> 29 & 1, "F16C")
#endif
#if defined(__RDRND__)
    FTL_GATE(c1 >> 30 & 1, "RDRND")
#endif
#if defined(__FMA__)
    FTL_GATE(c1 >> 12 & 1, "FMA")
#endif
#if defined(__AVX2__)
    FTL_GATE(b7 >> 5 & 1, "AVX2")
#endif
#if defined(__BMI__)
    FTL_GATE(b7 >> 3 & 1, "BMI")
#endif
#if defined(__BMI2__)
    FTL_GATE(b7 >> 8 & 1, "BMI2")
#endif
#if defined(__LZCNT__)
    FTL_GATE(ce >> 5 & 1, "LZCNT")
#endif
#if defined(__AVX512F__)
    FTL_GATE((b7 >> 16 & 1) && (xcr & 0xE6) == 0xE6, "AVX512F")
#endif
#undef FTL_GATE
    if (!bad) return;
    gate_say("\n", 1);
    __asm__ volatile("syscall" : : "a"(231L), "D"(1L));
    __builtin_unreachable();
}
#undef FTL_CPUID
#undef FTL_GATE_HEAD
#endif
#if defined(__FTLC__) && defined(__aarch64__) && defined(__linux__)
#define FTL_GATE_MSG                                                                                                  \
    "ftlc: this build needs an arm64 CPU with LSE atomics (ARMv8.1: Cortex-A55, A76, Neoverse N1, Graviton2, "      \
    "Raspberry Pi 5, or newer); missing: LSE\n"
extern "C" __attribute__((noinline)) void __ftl_cpu_gate(const long* sp) {
    if (!sp) return;
    const long* p = sp + sp[0] + 2;
    while (*p) ++p;
    for (++p; p[0]; p += 2)
        if (p[0] == 16 && (p[1] >> 8 & 1)) return;
    __builtin_syscall(64, 2L, (long)FTL_GATE_MSG, long(sizeof FTL_GATE_MSG - 1));
    __builtin_syscall(94, 1L);
    __builtin_unreachable();
}
#undef FTL_GATE_MSG
#endif
#if defined(__FTLC__)
extern "C" long __ftl_chunks_all;
extern "C" __attribute__((weak)) long __ftl_vec_floor;
#endif
int main(int argc, char** argv) {
#if defined(__ftl_windows__)
    static Vec<char*> words;
    for (int i = 0; i < argc; ++i) {
        StringView a = argv[i];
        bool own = i > 0 && !a.starts_with('-');
        if (i > 0 && (own || a.starts_with("-I") || a.starts_with("-L") || a.starts_with("-o")))
            std::ranges::replace(argv[i], argv[i] + a.size(), '\\', '/');
        glob_t found = {};
        if (own && a.find_first_of("*?") != StringView::npos && !glob(argv[i], 0, nullptr, &found))
            words.insert(words.end(), found.gl_pathv, found.gl_pathv + found.gl_pathc);
        else words.push_back(argv[i]);
        if (own && i > 1 && std::strcmp(argv[1], "run") == 0) {
            words.insert(words.end(), argv + i + 1, argv + argc);
            break;
        }
    }
    argc = int(words.size());
    words.push_back(nullptr), argv = words.data();
#endif
    main_argc = argc, main_argv = argv;
#if defined(__FTLC__)
#if defined(__x86_64__) && defined(__linux__)
    if (argc < 0) __ftl_cpu_gate();
#elif defined(__aarch64__) && defined(__linux__)
    if (argc < 0) __ftl_cpu_gate(reinterpret_cast<const long*>(argv));
#endif
    __ftl_chunks_all = 16;
    if (&__ftl_vec_floor) __ftl_vec_floor = 128;
#endif
    struct Args {
        int argc;
        char** argv;
    } args{argc, argv};
    return Ftl::run_with_large_stack(usize{256} << 20, [](void* p) {
        Args* a = static_cast<Args*>(p);
        return main_on_large_stack(a->argc, a->argv);
    }, &args);
}
