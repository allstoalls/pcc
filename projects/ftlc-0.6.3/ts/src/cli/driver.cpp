// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cerrno>
#include <climits>
#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#if !defined(__wasm__)
#include <poll.h>
#include <sys/mman.h>
#include <sys/resource.h>
#ifdef __linux__
#include <sys/syscall.h>
#include <sys/uio.h>
#endif
#endif
#ifdef __APPLE__
#include <mach-o/dyld.h>
#define st_mtim st_mtimespec
#define st_ctim st_ctimespec
#endif
static constexpr Str lib_prefix = "bundled:///libs";

static const char lib_text[] = {
#embed "../lib/libs.txt"
};

struct LibFile {
    Str name, text;
};

static const Slice<LibFile> lib_files = [] {
    Str all(lib_text, sizeof lib_text);
    Slice<LibFile> files;
    int at = Strings::index(all, "\n\n") + 2;
    for (Str line : Strings::split(all.to(at - 2), "\n")) {
        int space = Strings::index_byte(line, ' '), size = Strconv::atoi(line.from(space + 1)).a;
        files.push({line.to(space), all.sub(at, at + size)});
        at += size;
    }
    return files;
}();
#ifdef __APPLE__
static constexpr bool is_mac = true;

static Str own_path() {
    static char path[PATH_MAX];
    u32 size = sizeof path;
    return _NSGetExecutablePath(path, &size) ? Str() : Str(path, int(strlen(path)));
}
#else
static constexpr bool is_mac = false;
static Str own_path() { return "/proc/self/exe"; }
#endif
struct OsFS : Vfs::FS {
    static const char* z(Str s) {
        static thread_local char p[PATH_MAX + 1];
        auto n = s.n < PATH_MAX ? usize(s.n) : PATH_MAX;
        if (memchr(s.p, 0, n)) n = 0;
        memcpy(p, s.p, n);
        p[n] = 0;
        return p;
    }
    template <class F> static auto opened(const F& open) {
        for (int tries = 0;; ++tries) {
            errno = 0;
            auto r = open();
            if (errno != EMFILE && errno != ENFILE && errno != EINTR) return r;
            if (tries == 5000) fail("too many open files: raise the limit (ulimit -n)");
            if (errno != EINTR) usleep(1000);
        }
    }
    static bool bundled(Str p) { return Strings::has_prefix(p, "bundled:///"); }
    static const Str* lib_file(Str p) {
        if (Strings::has_prefix(p, lib_prefix) && p.n > lib_prefix.n)
            for (auto& f : lib_files)
                if (f.name == p.from(lib_prefix.n + 1)) return &f.text;
        return nullptr;
    }
    static int kind(Str p) {
        struct stat st;
        if (TsPath::is_network_path(p) || stat(z(p), &st)) return 0;
        return S_ISDIR(st.st_mode) ? 2 : S_ISREG(st.st_mode) ? 1 : 3;
    }
    bool directory_exists(TsPath::RootedDirectoryPath p) override {
        return bundled(p) ? p == lib_prefix : kind(p) == 2;
    }
    bool file_exists(TsPath::RootedFilePath p) override {
        if (bundled(p)) return lib_file(p);
        int k = kind(p);
        return k && k != 2;
    }
    Vfs::Entries get_accessible_entries(TsPath::RootedDirectoryPath p) override {
        Vfs::Entries r{};
        r.symlinks = make_map<Str, Unit>();
        DIR* d = opened([&] { return opendir(z(p)); });
        if (!d) return r;
        while (dirent* e = readdir(d)) {
            if (e->d_name[0] == '.' && (!e->d_name[1] || e->d_name[1] == '.' && !e->d_name[2])) continue;
            Str name = copy_str({e->d_name, int(strlen(e->d_name))});
            int k = e->d_type == DT_DIR ? 2 : e->d_type == DT_REG ? 1 : kind(Str(p) + Str("/") + name);
            if (k == 2) r.directories.push(name);
            else if (k == 1) r.files.push(name);
            if (e->d_type == DT_LNK) r.symlinks.set(name, {});
        }
        closedir(d);
        Slices::sort(r.files);
        Slices::sort(r.directories);
        return r;
    }
    Tup2<Str, bool> read_file(TsPath::RootedFilePath p) override {
        if (bundled(p)) {
            auto* t = lib_file(p);
            return t ? Tup2<Str, bool>{*t, true} : Tup2<Str, bool>{};
        }
        auto [bytes, ok] = bytes_of(p);
        return {ok ? decode(bytes.p, bytes.n) : Str(), ok};
    }
    void expect(TsPath::RootedFilePath p) override {
#ifdef __linux__
        constexpr int no_wait = 8;
        static std::atomic<int> asked{0};
        static std::atomic<bool> is_cold{false};
        if (int n = asked++; bundled(p) || !is_cold && n > 8 && n % 16) return;
        int fd = open(z(p), O_RDONLY | O_CLOEXEC);
        if (fd < 0) return;
        char byte;
        iovec to{&byte, 1};
        if (!is_cold && syscall(SYS_preadv2, fd, &to, 1, 0L, 0L, no_wait) < 0 && errno == EAGAIN) is_cold = true;
        if (is_cold) posix_fadvise(fd, 0, 0, POSIX_FADV_WILLNEED);
        close(fd);
#endif
    }
    static Tup2<Str, bool> bytes_of(Str p) {
        int fd = opened([&] { return open(z(p), O_RDONLY | O_CLOEXEC); });
        if (fd < 0) return {};
        struct stat st;
        if (fstat(fd, &st) || S_ISDIR(st.st_mode)) {
            close(fd);
            return {};
        }
        usize cap = usize(st.st_size) + 1, n = 0;
        if (cap > usize(1) << 29) fail("a file is larger than 512 MB: " + Str(p));
        char* b = alloc_n<char>(cap);
        for (ssize_t k; (k = read(fd, b + n, cap - n)) != 0;) {
            if (k < 0 && errno == EINTR) continue;
            if (k < 0) {
                close(fd);
                return {};
            }
            n += usize(k);
            if (n == usize(st.st_size)) break;
            if (n == cap) {
                char* c = alloc_n<char>(cap * 2);
                memcpy(c, b, n);
                b = c;
                cap *= 2;
            }
        }
        close(fd);
        b[n] = 0;
        return {Str(b, int(n)), true};
    }
    static Str decode(const char* b, int n) {
        auto u = [&](int i) { return u8(b[i]); };
        if (n >= 3 && u(0) == 0xEF && u(1) == 0xBB && u(2) == 0xBF) return {b + 3, n - 3};
        if (n >= 2 && (u(0) == 0xFF && u(1) == 0xFE || u(0) == 0xFE && u(1) == 0xFF)) {
            bool be = u(0) == 0xFE;
            Strings::Builder o;
            auto unit = [&](int i) { return be ? u(i) << 8 | u(i + 1) : u(i + 1) << 8 | u(i); };
            for (int i = 2; i + 1 < n; i += 2) {
                rune r = unit(i);
                if (rune pair = i + 3 < n ? Utf16::decode_rune(r, unit(i + 2)) : 0xFFFD; pair != 0xFFFD) {
                    r = pair;
                    i += 2;
                }
                o.write_rune(Utf16::is_surrogate(r) ? 0xFFFD : r);
            }
            o.write_byte(0);
            return o.string().to(o.len() - 1);
        }
        return {b, n};
    }
    virtual bool write(Str path, Str text) {
        struct stat st;
        if (!stat(z(path), &st) && st.st_size == text.n && bytes_of(path).a == text) return true;
        int fd = opened([&] { return open(z(path), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0666); });
        if (fd < 0 && errno == ENOENT) {
            for (int i = 1; i < path.n; ++i)
                if (path[i] == '/') mkdir(z(path.to(i)), 0777);
            fd = opened([&] { return open(z(path), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0666); });
        }
        if (fd < 0) return false;
        ssize_t k = 1;
        while (text.n && (k = ::write(fd, text.p, usize(text.n))) > 0) text = text.from(int(k));
        return !close(fd) && k > 0;
    }
    TsPath::RootedPath realpath(TsPath::RootedPath p) override {
        if (bundled(p)) return p;
        char buf[PATH_MAX];
#if defined(__APPLE__)
        return opened([&] { return ::realpath(z(p), buf); }) ? TsPath::RootedPath(copy_str({buf, int(strlen(buf))}))
                                                             : p;
#elif !defined(__wasm__)
        static const bool has_proc = !access("/proc/thread-self/fd", F_OK);
        if (has_proc) {
            int fd = opened([&] { return open(z(p), O_PATH | O_CLOEXEC); });
            if (fd < 0) return p;
            char link[64];
            snprintf(link, sizeof link, "/proc/thread-self/fd/%d", fd);
            auto n = readlink(link, buf, sizeof buf);
            close(fd);
            return n > 0 && usize(n) < sizeof buf ? TsPath::RootedPath(copy_str({buf, int(n)})) : p;
        }
#endif
        Str done = "", rest = p;
        for (int links = 0; rest.n && links < 40;) {
            int slash = Strings::index_byte(rest, '/');
            Str part = slash < 0 ? rest : rest.to(slash);
            rest = slash < 0 ? Str() : rest.from(slash + 1);
            if (part == "" || part == ".") continue;
            if (part == "..") {
                done = done.to(max(Strings::last_index(done, "/"), 0));
                continue;
            }
            Str next = done + "/" + part;
            if (auto n = readlink(z(next), buf, sizeof buf); n > 0) {
                Str to = copy_str({buf, int(n)});
                rest = to + "/" + rest;
                ++links;
                if (to[0] == '/') done = "";
            } else done = next;
        }
        return TsPath::RootedPath(done);
    }
};

struct FdWriter : Io::Writer {
    int fd, error = 0;
    bool is_text = true;
    Strings::Builder b;
    Strings::Builder* copy = nullptr;
    explicit FdWriter(int fd) : fd(fd) {}
    void write_string(Str s) override {
        b.write_string(s);
        if (copy) copy->write_string(s);
        if (b.len() > 1 << 16) flush();
    }
    void flush() {
        if (is_text) fix_half_characters();
        for (int i = 0; i < b.b.n;) {
            ssize_t k = write(fd, b.b.p + i, usize(b.b.n - i));
            if (k > 0) i += int(k);
            else if (errno == EAGAIN) wait();
            else if (errno != EINTR) {
                error = errno;
                break;
            }
        }
        b.b.n = 0;
    }
    void fix_half_characters() {
        char* end = b.b.p + b.b.n;
        for (char* p = b.b.p; (p = static_cast<char*>(memchr(p, 0xED, usize(end - p)))); ++p)
            if (end - p > 2 && u8(p[1]) >= 0xA0) memcpy(p, "\xEF\xBF\xBD", 3);
    }
    void wait() {
#if !defined(__wasm__)
        pollfd p{fd, POLLOUT, 0};
        poll(&p, 1, -1);
#endif
    }
};

struct ExtendedConfigs : TsOptions::ExtendedConfigCache {
    Collections::SyncMap<TsPath::PathKey, TsOptions::ExtendedConfigCacheEntry*> m;
    TsOptions::ExtendedConfigCacheEntry* get_extended_config(TsPath::RootedFilePath file, TsPath::PathKey path,
                                                             Slice<TsPath::PathKey> stack, Vfs::FS* fs) override {
        if (auto [e, ok] = m.load(path); ok) return e;
        return m.load_or_store(path, TsOptions::parse_extended_config(file, path, stack, fs, this)).a;
    }
};

struct ReadyLibs {
    virtual void start_loading() {}
    virtual Compiler::CompilerHost* under(Compiler::CompilerHost* host) { return host; }
};

struct LibHost : Compiler::CompilerHost {
    Compiler::CompilerHost* in;
    using Lib = Func<Ast::SourceFile*(Compiler::CompilerHost*, Ast::SourceFileParseOptions&)>;
    Lib lib;
    LibHost(Compiler::CompilerHost* in, Lib lib) : in(in), lib(lib) {}
    TsPath::RootedDirectoryPath default_library_path() override { return in->default_library_path(); }
    Vfs::FS* fs() override { return in->fs(); }
    TsOptions::ParsedCommandLine* get_resolved_project_reference(TsPath::RootedFilePath f, TsPath::PathKey p) override {
        return in->get_resolved_project_reference(f, p);
    }
    Ast::SourceFile* get_source_file(Ast::SourceFileParseOptions o) override {
        return OsFS::bundled(o.file_name) ? lib(in, o) : in->get_source_file(o);
    }
    void trace(Diagnostics::Message* m, Slice<Any> a) override { in->trace(m, a); }
};

#include "cli/saved.cpp"
#include "cli/watch.cpp"
#include "cli/build.cpp"
using Compiler::seconds;

static bool default_is_pretty(int fd) {
    if (const char* force = getenv("FORCE_COLOR")) {
        Str v{force, int(strlen(force))};
        return v == "" || v == "1" || v == "2" || v == "3" || v == "true";
    }
    if (const char* no = getenv("NO_COLOR"); no && *no) return false;
    if (const char* term = getenv("TERM"); term && !strcmp(term, "dumb")) return false;
    return isatty(fd);
}

static constexpr Str help_text = R"(

Usage:  ftl-ts [options]            check and write the project of this folder
        ftl-ts -p <path>            the project of that config file or folder
        ftl-ts [options] <file>...  these files, without a config
        ftl-ts --build [<path>...]  projects and all that they refer to

Examples:
  ftl-ts --noEmit --watch
  ftl-ts --noEmit --incremental -p packages/app
  ftl-ts --target es2020 --outDir dist --declaration --sourceMap

Common options:
  -p, --project <path>  a config file, or a folder with a tsconfig.json
  --noEmit              only check: write no files
  --outDir <path>       where to write files, and not next to the source
  -d, --declaration     write .d.ts files too
  --sourceMap           write .js.map files too
  -w, --watch           check again whenever a file changes
  --incremental         save the results: the next run checks what changed
  --init                write a tsconfig.json with recommended options
  --ignoreConfig        check the named files although there is a config
  --pretty [false]      colors and source lines (default: in a terminal)
  -q, --quiet           print no errors, only return the exit code
  --locale <language>   messages in de, fr, ja, zh-cn and 9 other languages
  --threads <n>         use at most <n> threads (default: one per CPU)
  --checkers <n>        split the work in <n> parts (default: by its size)
  --showConfig          print the config with all that it extends
  --explainFiles        print which files are checked, and why
  --extendedDiagnostics
                        print how much there was to check, and the time
  --all                 explain all options of TypeScript
  --licenses            print the licenses of ftl-ts and of what it is made from
  @<file>               read more arguments from a file

Exit code:      0 no errors, 2 errors, 1 not all written, 70 ftl-ts failed
Not supported:  some new syntax for old targets, --runExternalCode, traces)";

static void print_help(Io::Writer& out, bool pretty) {
    auto print = [&](Str style, Str text) {
        bool is_styled = pretty && text.n;
        if (is_styled) out.write_string(style);
        out.write_string(text);
        if (is_styled) out.write_string("\033[0m");
    };
    print("\033[1m", "FTL TS is a compiler and type checker for TypeScript");
    print("\033[2m", " (" FTL_TS_VERSION ")");
    for (Str line : Strings::split(help_text, "\n")) {
        int title = Strings::has_prefix(line, " ") ? 0 : Strings::index_byte(line, ':') + 1;
        int gap = Strings::last_index(line, "  ");
        if (gap < 20) gap = line.n;
        print("\033[1;36m", line.to(title));
        out.write_string(line.sub(title, gap));
        print("\033[2m", line.from(gap));
        out.write_string("\n");
    }
}

static const char licenses[] = {
#embed "../../LICENSE"
    , '\n', '\n',
#embed "../../NOTICE.md"
    , '\n', '\n',
#embed "../licenses/TypeScript-LICENSE.txt"
    , '\n', '\n',
#embed "../licenses/TypeScript-NOTICE.txt"
    , '\n', '\n',
#embed "../licenses/tsrs-LICENSE.txt"
    , '\n', '\n',
#embed "../licenses/tsrs-NOTICE.txt"
    , '\n', '\n',
#embed "../licenses/tsc-rs-LICENSE.txt"
    , '\n', '\n',
#embed "../licenses/Go-LICENSE.txt"
    , '\n', '\n',
#embed "../licenses/Unicode-LICENSE.txt"
};

static const char all_options[] = {
#embed "../lib/options.txt"
};

static const char* unsupported(Core::CompilerOptions* options) {
#if defined(__wasm__)
    if (options->watch == Core::TSTrue) return "--watch is not supported in WebAssembly";
#endif
    if (options->run_external_code == Core::TSTrue)
        return "--runExternalCode is not supported: content mappers cannot run";
    if (options->generate_trace != "" || options->generate_cpu_profile != "" || options->pprof_dir != "")
        return "profiles and traces are not supported (--generateTrace, --generateCpuProfile, --pprofDir)";
    return nullptr;
}

static int run(Slice<Str> args, OsFS& disk, Str cwd_str, FdWriter& out, ReadyLibs& libs, Saved::FS* given = nullptr) {
    Defer flush_at_end([&] {
        out.copy = nullptr;
        out.flush();
    });
    double t0 = seconds();
    Saved::FS own(disk);
    auto& fs = given ? *given : own;
    bool is_watched = given && !given->is_build;
    auto cwd = TsPath::RootedDirectoryPath(cwd_str);
    bool pretty = default_is_pretty(out.fd), quiet = false;
    auto report = [&](Slice<Ast::Diagnostic*> ds) {
        fs.errors = len(ds);
        if (quiet) return;
        if (pretty) {
            DiagnosticWriter::format_diagnostics_with_color_and_context(&out, ds, cwd);
            if (len(ds)) out.write_string("\n");
        } else DiagnosticWriter::write_format_diagnostics(&out, ds, cwd);
    };
    auto fail = [&](Diagnostics::Message* m, Slice<Any> a) {
        report(slice_of<Ast::Diagnostic*>(Ast::new_compiler_diagnostic(m, a)));
        return 1;
    };
    auto refuse = [&](const char* why) {
        out.flush();
        fprintf(stderr, "ftl-ts: %s. See --help.\n", why);
        fs.errors = 1;
        return 1;
    };
    Str first = len(args) ? Strings::to_lower(args[0]) : Str();
    if (first == "--licenses") return out.write_string(Str(licenses, sizeof licenses)), 0;
    bool builds = first == "-b" || first == "--b" || first == "-build" || first == "--build";
    auto* cmd = TsOptions::parse_command_line(builds ? args.from(1) : args, &fs, cwd, builds);
    if (builds) cmd->errors = Building::errors_of(cmd);
    auto* opts = TsOptions::ParsedCommandLine::compiler_options(cmd);
    if (opts->pretty != Core::TSUnknown) pretty = opts->pretty == Core::TSTrue;
    quiet = opts->quiet == Core::TSTrue;
    if (opts->locale != "" && !Diagnostics::set_locale(opts->locale))
        return fail(Diagnostics::Locale_must_be_an_IETF_BCP_47_language_tag_Examples_Colon_0_1, Args("en", "ja-jp"));
    if (len(cmd->errors)) {
        report(cmd->errors);
        return 1;
    }
    if (opts->version == Core::TSTrue || opts->help == Core::TSTrue || opts->all == Core::TSTrue) {
        if (opts->version != Core::TSTrue && opts->all != Core::TSTrue) return print_help(out, pretty), 0;
        out.write_string("ftl-ts " FTL_TS_VERSION " (TypeScript " + Core::version_of_port + ")\n");
        if (opts->all == Core::TSTrue) out.write_string(Str(all_options, sizeof all_options));
        return 0;
    }
    if (auto why = unsupported(opts)) return refuse(why);
    if (builds && opts->watch == Core::TSTrue) return refuse("--build --watch is not supported");
    if (builds)
        return Building::run(cmd, cwd_str, pretty, disk, out, ::own([&](Saved::FS& project, Slice<Str> args) {
                                 return run(args, disk, cwd_str, out, libs, &project);
                             }));
    if (opts->init == Core::TSTrue) {
        auto file = TsPath::RootedFilePath(cwd_str + (cwd_str.n > 1 ? Str("/tsconfig.json") : Str("tsconfig.json")));
        if (fs.file_exists(file))
            return fail(Diagnostics::A_tsconfig_json_file_is_already_defined_at_Colon_0, Args(Str(file))), 0;
        FdWriter to(open(OsFS::z(file), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0644));
        to.write_string(TsOptions::initial_config(cmd, file));
        to.flush();
        if (to.error) return refuse("cannot write tsconfig.json here");
        out.write_string("\nCreated a new tsconfig.json\n\nYou can learn more at https://aka.ms/tsconfig\n");
        return 0;
    }
#if !defined(__wasm__)
    if (opts->watch == Core::TSTrue && !is_watched)
        return Watching::run(disk, out, opts, pretty,
                             ::own([&](Saved::FS& last) { return run(args, disk, cwd_str, out, libs, &last); }));
#endif
    TsPath::RootedFilePath config;
    if (opts->project != "") {
        if (len(cmd->file_names()))
            return fail(Diagnostics::Option_project_cannot_be_mixed_with_source_files_on_a_command_line, nullptr);
        if (Str p = opts->project; fs.directory_exists(TsPath::RootedDirectoryPath(p))) {
            config = TsPath::RootedFilePath(p.n > 1 ? p + Str("/tsconfig.json") : Str("/tsconfig.json"));
            if (!fs.file_exists(config))
                return fail(Diagnostics::Cannot_find_a_tsconfig_json_file_at_the_current_directory_Colon_0,
                            slice_of<Any>(Any(Str(config))));
        } else {
            config = TsPath::RootedFilePath(p);
            if (!fs.file_exists(config))
                return fail(Diagnostics::The_specified_path_does_not_exist_Colon_0, slice_of<Any>(Any(p)));
        }
    } else if (opts->ignore_config != Core::TSTrue || !len(cmd->file_names())) {
        for (Str d = cwd;;) {
            Str c = d + (d.n > 1 ? Str("/tsconfig.json") : Str("tsconfig.json"));
            if (fs.file_exists(TsPath::RootedFilePath(c))) {
                config = TsPath::RootedFilePath(c);
                break;
            }
            int i = Strings::last_index_byte(d, '/');
            if (d.n <= 1 || i < 0) break;
            d = i ? d.to(i) : Str("/");
        }
        if (len(cmd->file_names())) {
            if (config != "")
                return fail(
                    Diagnostics::
                        X_tsconfig_json_is_present_but_will_not_be_loaded_if_files_are_specified_on_commandline_Use_ignoreConfig_to_skip_this_error,
                    nullptr);
        } else if (config == "") {
            if (opts->show_config == Core::TSTrue)
                return fail(Diagnostics::Cannot_find_a_tsconfig_json_file_at_the_current_directory_Colon_0,
                            slice_of<Any>(Any(cwd_str)));
            out.write_string(pretty ? Str("\033[1mftl-ts:\033[0m \033[1;31merror:\033[0m ") : Str("ftl-ts: error: "));
            out.write_string("there is no tsconfig.json here or in a folder above\n\n");
            print_help(out, pretty);
            fs.errors = 1;
            return 1;
        }
    }
    if (is_watched) fs.on_start();
    if (config != "" && opts->single_threaded != Core::TSTrue) {
        Core::start_helpers();
        libs.start_loading();
    }
    ExtendedConfigs cache;
    Strings::Builder output;
    Collections::OrderedMap<Str, Any>* raw = nullptr;
    if (config != "") {
        if (!fs.is_build) args.push(cwd_str);
        fs.open(config, args, pretty);
        if (opts->incremental != Core::TSFalse && !len(fs.asked) && !fs.is_forced
            && fs.load(disk.read_file(TsPath::RootedFilePath(fs.file)).a))
            if (!is_watched && fs.old_key == fs.key && !fs.changed()) {
                out.write_string(fs.output);
                return fs.code;
            }
        out.copy = &output;
        if (auto [r, ok] = as_ok<Collections::OrderedMap<Str, Any>*>(cmd->raw); ok) {
            raw = create<Collections::OrderedMap<Str, Any>>();
            raw->set("compilerOptions", Any(r));
        }
        auto [c, errs] = TsOptions::get_parsed_command_line_of_config_file_path(
            config, TsPath::to_path_key(Str(config)), opts, raw, &fs, &cache);
        if (len(errs)) {
            report(errs);
            return 2;
        }
        cmd = c;
    }
    if (opts->show_config == Core::TSTrue) {
        report(cmd->errors);
        if (!len(cmd->errors))
            out.write_string(TsOptions::show_config(
                cmd, config != "" ? config : TsPath::RootedFilePath(cwd_str + "/tsconfig.json")));
        return len(cmd->errors) ? 1 : 0;
    }
    if (auto why = unsupported(TsOptions::ParsedCommandLine::compiler_options(cmd))) return refuse(why);
    bool saves = config != "" && (TsOptions::ParsedCommandLine::compiler_options(cmd)->is_incremental() || fs.is_build);
    auto& reader = saves || is_watched ? static_cast<Vfs::FS&>(fs) : disk;
    auto* disk_host = Compiler::new_cached_fs_compiler_host(&reader, TsPath::RootedDirectoryPath(lib_prefix), &cache,
                                                            ::own([&out](Diagnostics::Message* m, Slice<Any> a) {
                                                                out.write_string(m->localize(a));
                                                                out.write_string("\n");
                                                            }));
    if (fs.is_build) disk_host->build_options = opts, disk_host->raw_build_options = raw;
    Compiler::CompilerHost* host = libs.under(disk_host);
    double t1 = seconds();
    Compiler::ProgramOptions po{};
    po.config = cmd;
    po.host = host;
    auto* prog = Compiler::new_program(po);
    if (saves || is_watched) fs.skip_known(prog);
    double t2 = seconds();
    usize m2 = arena_bytes();
    prog->bind_source_files();
    double t3 = seconds();
    usize m3 = arena_bytes();
    auto diags = prog->get_diagnostics();
    Emit::Written written;
    if (auto* o = prog->options(); o->no_emit != Core::TSTrue && o->list_files_only != Core::TSTrue
        && !(len(diags) && o->no_emit_on_error == Core::TSTrue)) {
        Emit::write_files(prog, ::own([&](TsPath::RootedFilePath path, Str text) { return disk.write(path, text); }),
                          written);
        diags.push_all(written.diagnostics);
        diags = Compiler::sort_and_deduplicate_diagnostics(diags);
    }
    report(diags);
    if (prog->options()->list_emitted_files == Core::TSTrue)
        for (auto file : written.files) out.write_string("TSFILE: " + file + "\n");
    if (auto* o = prog->options(); o->explain_files == Core::TSTrue) prog->explain_files(&out, cwd);
    else if (o->list_files == Core::TSTrue || o->list_files_only == Core::TSTrue)
        for (auto f : prog->get_source_files()) {
            out.write_string(f->file_name());
            out.write_string("\n");
        }
    auto pretty_summary = prog->options()->pretty;
    if (pretty_summary == Core::TSUnknown ? default_is_pretty(out.fd) : pretty_summary == Core::TSTrue)
        DiagnosticWriter::write_error_summary_text(&out, diags, cwd);
    GC(dump(prog));
    if (auto* o = TsOptions::ParsedCommandLine::compiler_options(cmd);
        o->diagnostics == Core::TSTrue || o->extended_diagnostics == Core::TSTrue) {
        double t4 = seconds();
        i64 types = 0, symbols = 0, inst = 0, lines = 0, memory = 0;
        int checkers = 0;
        double busiest = 0;
        auto files = prog->get_source_files();
        for (auto f : files) {
            symbols += f->symbol_count;
            lines += len(f->ecma_line_map());
        }
        std::mutex mu;
        if (auto* pool = prog->checker_pool)
            checkers = len(pool->checkers), busiest = pool->busiest,
            pool->for_each_checker_parallel([&](int, Checker::Checker* c) {
                std::lock_guard l(mu);
                types += c->type_count;
                symbols += c->symbol_count;
                inst += c->total_instantiation_count;
            });
#if !defined(__wasm__)
        rusage u;
        getrusage(RUSAGE_SELF, &u);
        memory = i64(u.ru_maxrss) / (is_mac ? 1024 : 1);
#endif
        char b[512];
        out.write_string(copy_str(
            {b,
             snprintf(
                 b, sizeof b,
                 "Files: %15d\nLines: %15lld\nSymbols: %13lld\nTypes: %15lld\nInstantiations: %6lld\nMemory: %13lldK "
                 "(parsed %zuK, bound %zuK)\n"
                 "Config time: %8.3fs\nParse time: %9.3fs\nBind time: %10.3fs\nCheck time: %9.3fs (%d checkers, the busiest "
                 "%.3fs)\nTotal time: %9.3fs\n",
                 len(files), (long long)lines, (long long)symbols, (long long)types, (long long)inst, (long long)memory,
                 m2 >> 10, m3 >> 10, t1 - t0, t2 - t1, t3 - t2, t4 - t3, checkers, busiest, t4 - t0)}));
    }
    if (saves || is_watched) {
        for (auto file : written.files) fs.note(Saved::Output, file, true, 1);
        fs.learn(prog, diags);
        fs.output = copy_str(output.view());
    }
    if (len(written.problems)) {
        fs.errors += len(written.problems);
        out.flush();
        for (auto why : written.problems) fprintf(stderr, "ftl-ts: %.*s\n", why.n, why.p);
        return 1;
    }
    bool is_all_written = !written.is_incomplete
        && (prog->options()->no_emit == Core::TSTrue || prog->options()->no_emit_on_error != Core::TSTrue);
    fs.code = !len(diags) ? 0 : is_all_written ? 2 : 1;
    if (auto* o = prog->options(); saves && o->diagnostics != Core::TSTrue && o->extended_diagnostics != Core::TSTrue)
        fs.save();
    return fs.code;
}
