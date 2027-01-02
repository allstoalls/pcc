// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <signal.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cstdio>

#include "driver/cache.cpp"
#include "support/hash.h"

namespace Ftl::Run {

inline void evict_runs(const String& run_dir, const String& keep) {
    const char* env = std::getenv("FTLC_RUN_CACHE_MAX");
    char* end = nullptr;
    long max = env && *env ? std::strtol(env, &end, 10) : 256;
    if (end && (end == env || *end)) max = 256;
    if (max <= 0) return;
    struct Exe {
        String path;
        i64 sec, nsec;
    };
    Vec<Exe> exes;
    DIR* d = opendir(run_dir.c_str());
    if (!d) return;
    while (struct dirent* e = readdir(d)) {
        if (std::strchr(e->d_name, '.')) continue;
        String p = run_dir + "/" + e->d_name;
        struct stat st;
        if (p != keep && lstat(p.c_str(), &st) == 0 && S_ISREG(st.st_mode))
            exes.push_back({p, st.st_mtim.tv_sec, st.st_mtim.tv_nsec});
    }
    closedir(d);
    if (exes.size() < usize(max)) return;
    sort(exes, [](const Exe& a, const Exe& b) {
        return a.sec != b.sec ? a.sec < b.sec : a.nsec != b.nsec ? a.nsec < b.nsec : a.path < b.path;
    });
    for (usize i = 0; i + usize(max) <= exes.size(); ++i) {
        int lock = open((exes[i].path + ".lock").c_str(), O_RDWR | O_CLOEXEC);
        if (lock >= 0 && !BuildCache::record_lock(lock, 1, false)) {
            close(lock);
            continue;
        }
        unlink(exes[i].path.c_str());
        unlink((exes[i].path + ".lock").c_str());
        if (lock >= 0) close(lock);
    }
}

inline int exit_status(int ws) {
    if (ws < 0) return 127;
    return WIFEXITED(ws) ? WEXITSTATUS(ws) : 128 + WTERMSIG(ws);
}

inline String first_difference(StringView what, StringView a, StringView b, StringView la, StringView lb) {
    usize i = 0, line = 1, ls = 0;
    while (i < a.size() && i < b.size() && a[i] == b[i]) {
        if (a[i] == '\n') ++line, ls = i + 1;
        ++i;
    }
    auto line_at = [&](StringView s) {
        if (ls >= s.size()) return String("<end of output>");
        usize e = s.find('\n', ls);
        String l(s.substr(ls, (e == StringView::npos ? s.size() : e) - ls));
        if (l.size() > 200) l.resize(200), l += "...";
        return l;
    };
    String r = String("  ") + String(what) + " differs at line " + std::to_string(line) + " (" + std::to_string(a.size())
        + " vs " + std::to_string(b.size()) + " bytes):\n";
    r += "    " + String(la) + ": " + line_at(a) + "\n";
    r += "    " + String(lb) + ": " + line_at(b) + "\n";
    return r;
}

inline int help(bool diff) {
    String n = program_name(), out;
    bool color = diag_color() && !diag_json();
    const char* H = color ? "\x1b[1;36m" : "", *D = color ? "\x1b[2m" : "", *R = color ? "\x1b[0m" : "";
    auto line = [&](StringView head, const String& form, StringView what) {
        out += H + String(head) + R + form + String(form.size() < 43 ? 43 - form.size() : 1, ' ') + D + String(what) + R + "\n";
    };
    auto option = [&](StringView name, StringView what) { out += "  " + String(name) + D + String(what) + R + "\n"; };
    if (diff) line("Usage:  ", n + " --diff-opt [options] <file> [args]...", "compare -O0 and -O3 runs");
    else {
        line("Usage:  ", n + " run [options] <file> [args]...", "compile and run (cached)");
        line("        ", n + " run [options] <files>... -- [args]...", "several source files");
        line("        ", "#!/usr/bin/env -S " + n + " run", "a script's first line");
        option("--cache=off   ", "compile again even if nothing changed");
        option("<options>     ", "compile options (-O0, -std=..., -D..., -Wall)");
    }
    std::fwrite(out.data(), 1, out.size(), stdout);
    return 0;
}

inline int main(int argc, char** argv, int first, bool diff) {
    for (int k = first; k < argc && argv[k][0] == '-'; ++k)
        if (!std::strcmp(argv[k], "--help") || !std::strcmp(argv[k], "-h")) return help(diff);
    if constexpr (!Ftl::target_runs_here)
        fatal(
            "{}: not available for {}: compile with -o and run the {}", diff ? "--diff-opt" : "run",
            Ftl::target_name(), Ftl::target_os_unix ? "executable there" : "module with wasmtime");
    Vec<String> opts;
    String opt_level = "-O3";
    bool json = false;
    int cache_flag = -1;
    int i = first;
    for (; i < argc; ++i) {
        StringView a(argv[i]);
        if (a == "--") {
            ++i;
            break;
        }
        if (a == "--diff-opt") diff = true;
        else if (a == "--cache" || a == "--cache=on") cache_flag = 1;
        else if (a == "--cache=off") cache_flag = 0;
        else if (a.starts_with("--cache=")) option_error("'%s': expected on or off", argv[i]);
        else if (a.starts_with("-o") || a == "-c" || a == "-S" || a == "-E" || a == "-M" || a == "-MM"
                 || a == "-fsyntax-only" || a == "--emit-ir" || a == "--version" || a == "-V" || a == "--fix"
                 || a == "--fix-dry-run")
            option_error("'%s' cannot be used with '%s'", argv[i], diff ? "--diff-opt" : "ftlc run");
        else if (diff && a.starts_with("-O")) opt_level = String(a);
        else if (takes_value(a) && i + 1 < argc) opts.push_back(String(a)), opts.push_back(argv[++i]);
        else if (a[0] == '-' && a.size() > 1) json |= a == "--diagnostics-format=json", opts.push_back(String(a));
        else break;
    }
    if (json) Ftl::diag_set_format(Ftl::DiagFormat::Json);
    if (i >= argc)
        option_error(diff ? "'--diff-opt' needs a source file: ftlc --diff-opt <file> [args]..."
                          : "'ftlc run' needs a source file: ftlc run <file> [args]...");
    String script = argv[i];
    Vec<String> units;
    auto is_source = [](StringView f) {
#if FTLC_CUDA
        for (const char* x : {".c", ".cu", ".i", ".cpp", ".cc", ".cxx", ".C", ".c++", ".s", ".S", ".sx"})
#else
        for (const char* x : {".c", ".i", ".cpp", ".cc", ".cxx", ".C", ".c++", ".s", ".S", ".sx"})
#endif
            if (f.ends_with(x)) return true;
        return false;
    };
    int k = i + 1;
    for (struct stat st; k < argc && (is_source(argv[k]) || is_object_path(argv[k])) && ::stat(argv[k], &st) == 0 && S_ISREG(st.st_mode); ++k)
        units.push_back(argv[k]);
    usize sources_after = units.size();
    if (k < argc && StringView(argv[k]) == "--") ++k;
    else if (!(diff && k == argc)) units.clear(), k = i + 1;
    Vec<String> prog_args;
    for (; k < argc; ++k) prog_args.push_back(argv[k]);
    bool has_x = false;
    for (const String& o : opts) has_x = has_x || StringView(o).starts_with("-x");
    const bool script_cxx = !has_x && !is_source(script);
    if (script_cxx) opts.push_back("-x"), opts.push_back("c++");
    const String self = "/proc/self/exe";
    auto compile = [&](const Vec<String>& extra, const String& out, bool cache) {
        Vec<String> av{self};
        for (const String& o : opts) av.push_back(o);
        for (const String& o : extra) av.push_back(o);
        av.push_back(cache ? "--cache=on" : "--cache=off");
        av.push_back("-o");
        av.push_back(out);
        av.push_back(script);
        if (script_cxx && !units.empty()) av.push_back("-x"), av.push_back("none");
        for (const String& u : units) av.push_back(u);
        int s = exit_status(spawn(av, -1, -1, -1, 0));
        if (s == 1 && units.empty() && sources_after && !Ftl::diag_json()) {
            String files;
            for (int f = i; f <= i + int(sources_after); ++f) files += String(" ") + argv[f];
            std::fprintf(stderr, "ftlc: note: only %s was compiled; to compile the other source files with it, "
                         "end them with --: %s%s%s --%s\n", script.c_str(), program_name().c_str(),
                         diff ? " --diff-opt" : " run", files.c_str(),
                         i + 1 + int(sources_after) < argc ? " [args]..." : "");
        }
        return s;
    };

    if (diff) {
        char tmpl[4096];
        std::snprintf(tmpl, sizeof tmpl, "%s/ftlc-diff-opt-XXXXXX", temp_root().c_str());
        if (int e = mkdtemp(tmpl) ? 0 : errno)
            fatal("cannot create a temporary directory in '{}': {}", temp_root(), std::strerror(e));
        String dir = tmpl;
        String e0 = dir + (Ftl::target_os_windows ? "/O0.exe" : "/O0"), e1 = dir + (Ftl::target_os_windows ? "/opt.exe" : "/opt");
        auto cleanup = [&] {
            unlink(e0.c_str());
            unlink(e1.c_str());
            rmdir(dir.c_str());
        };
        if (int s = compile({"-O0"}, e0, false); s != 0) return cleanup(), s;
        if (int s = compile({opt_level, "-w"}, e1, false); s != 0) return cleanup(), s;
        if (access(e0.c_str(), X_OK) != 0 || access(e1.c_str(), X_OK) != 0)
            cleanup(), fatal("--diff-opt: the compiles made no executable to run");
        auto no_temp = [&] {
            int e = errno;
            cleanup(), fatal("cannot create a temporary file in {}: {}", dir, std::strerror(e));
        };
        int in = temp_fd(dir);
        if (in < 0) no_temp();
        if (!isatty(0)) {
            char buf[65536];
            for (long got; (got = read(0, buf, sizeof buf)) > 0;)
                if (write(in, buf, usize(got)) != got) break;
        }
        unsigned timeout = 10;
        if (const char* t = std::getenv("FTLC_DIFF_TIMEOUT"); t && std::atoi(t) > 0)
            timeout = u32(std::atoi(t));
        struct Res {
            String out, err;
            int status;
        };
        auto run = [&](const String& exe) {
            Vec<String> av{script};
            for (const String& a : prog_args) av.push_back(a);
            int o = temp_fd(dir), e = temp_fd(dir);
            if (o < 0 || e < 0) no_temp();
            lseek(in, 0, SEEK_SET);
            Res r;
            r.status = spawn(av, in, o, e, timeout, exe.c_str());
            r.out = read_whole_fd(o);
            r.err = read_whole_fd(e);
            close(o);
            close(e);
            return r;
        };
        Res a = run(e0), b = run(e1);
        close(in);
        cleanup();
        String la = "-O0", lb = opt_level;
        auto describe = [](int ws) {
            if (ws < 0) return String("not run");
            if (WIFEXITED(ws)) return "exit " + std::to_string(WEXITSTATUS(ws));
            return WTERMSIG(ws) == SIGALRM ? String("timed out") : "signal " + std::to_string(WTERMSIG(ws));
        };
        String report;
        if (a.status != b.status)
            report += "  exit status differs: " + la + ": " + describe(a.status) + ", " + lb + ": " + describe(b.status)
                + "\n";
        if (a.out != b.out) report += first_difference("standard output", a.out, b.out, la, lb);
        if (a.err != b.err) report += first_difference("standard error", a.err, b.err, la, lb);
        auto timed_out = [](int ws) { return ws >= 0 && WIFSIGNALED(ws) && WTERMSIG(ws) == SIGALRM; };
        if (timed_out(a.status) || timed_out(b.status)) {
            Ftl::diag_driver_message(true, "diff-opt: timed out after " + std::to_string(timeout)
                                               + " s (FTLC_DIFF_TIMEOUT): not compared");
            return 2;
        }
        if (report.empty()) {
            if (json) return 0;
            std::fprintf(stderr, "diff-opt: %s and %s agree (%zu bytes of output, %s)\n", la.c_str(), lb.c_str(),
                         a.out.size() + a.err.size(), describe(a.status).c_str());
            return 0;
        }
        String differ = "diff-opt: " + la + " and " + lb + " differ (usually undefined behavior in the program):";
        if (json) Ftl::diag_driver_message(true, differ + "\n" + report);
        else std::fprintf(stderr, "%s\n%s", differ.c_str(), report.c_str());
        return 1;
    }

    BuildCache::Config cfg = BuildCache::config(cache_flag < 0 ? 1 : cache_flag);
    if (cfg.enabled) {
        String real = real_path(script.c_str());
        Hasher h;
        h.field("ftlc run 1").field(current_dir()).field(real.empty() ? script : real);
        for (const String& o : opts) h.field(o);
        for (const String& u : units) {
            String r = real_path(u.c_str());
            h.field(r.empty() ? u : r);
        }
        String run_dir = cfg.dir + "/run";
        BuildCache::mark(cfg);
        for (usize at = 1; at <= run_dir.size(); ++at)
            if (at == run_dir.size() || run_dir[at] == '/') mkdir(run_dir.substr(0, at).c_str(), 0777);
        String exe = run_dir + "/" + h.finish().hex();
        int lock = -1;
        for (struct stat mine, now;;) {
            lock = open((exe + ".lock").c_str(), O_RDWR | O_CREAT | O_CLOEXEC, 0666);
            if (lock < 0) break;
            BuildCache::record_lock(lock, 1, true);
            if (fstat(lock, &mine) != 0 || (stat((exe + ".lock").c_str(), &now) == 0 && now.st_ino == mine.st_ino))
                break;
            close(lock);
        }
        if (lock >= 0) {
            String tmp = exe + ".build";
            auto unchanged = [&] {
                if (const char* verify = std::getenv("FTLC_CACHE_VERIFY"); verify && std::strcmp(verify, "full") == 0)
                    return false;
                if (!opts.empty() || !units.empty() || !is_source(script) || script[0] == '-'
                    || access(exe.c_str(), Ftl::target_os_windows ? F_OK : X_OK) != 0)
                    return false;
                String flag = "--cache=on", output = "-o";
                char* cmd[] = {const_cast<char*>(self.c_str()), flag.data(), output.data(), tmp.data(), script.data(),
                               nullptr};
                Options plain;
                plain.inputs.push_back(script.c_str());
                Hash128 key, pack;
                BuildCache::Result hit;
                if (!cache_key(plain, 5, cmd, cfg, key, pack) || !BuildCache::lookup(cfg, key, hit) || !hit.err.empty()
                    || hit.outputs.size() != 1)
                    return false;
                struct stat st;
                if (hit.emitters && (lstat(hit.plugin_dir.c_str(), &st) == 0 || errno != ENOENT)) return false;
                const BuildCache::Output& x = hit.outputs[0];
                String bytes;
                if (x.kind != 'x' || x.path != tmp || !read_regular_file(exe, bytes) || bytes != x.bytes) return false;
                BuildCache::count_outcome(cfg, 0);
                return true;
            };
            bool reuse = unchanged();
            if (!reuse) {
                int s = compile({}, tmp, true);
                if (s != 0) return unlink((exe + ".lock").c_str()), s;
                if (rename(tmp.c_str(), exe.c_str()) != 0)
                    fatal("cannot write '{}': {}", exe, std::strerror(errno));
            }
            utimensat(AT_FDCWD, exe.c_str(), nullptr, 0);
            if (!reuse && BuildCache::marked(cfg)) evict_runs(run_dir, exe);
            Vec<char*> av{script.data()};
            for (String& a : prog_args) av.push_back(a.data());
            av.push_back(nullptr);
            std::fflush(nullptr);
            execv(exe.c_str(), av.data());
            fatal("cannot run '{}': {}", exe, std::strerror(errno));
        }
    }
    char tmpl[4096];
    std::snprintf(tmpl, sizeof tmpl, "%s/ftlc-run-XXXXXX", temp_root().c_str());
    if (int e = mkdtemp(tmpl) ? 0 : errno)
        fatal("cannot create a temporary directory in '{}': {}", temp_root(), std::strerror(e));
    String dir = tmpl, exe = dir + "/a.out";
    int s = compile({}, exe, false);
    if (s == 0) {
        Vec<String> av{script};
        for (const String& a : prog_args) av.push_back(a);
        s = exit_status(spawn(av, -1, -1, -1, 0, exe.c_str()));
    }
    unlink(exe.c_str());
    rmdir(dir.c_str());
    return s;
}

}
