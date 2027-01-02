// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <dirent.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#if !defined(__wasi__)
#include <sys/utsname.h>
#endif

#include <unistd.h>

#include <algorithm>
#include <atomic>
#if defined(FTLC_UPGRADE_DIRECT) && __has_include(<ftl/web.h>)
#include <ftl/web.h>
#endif

#include "driver/cache.cpp"
#include "driver/semver.h"
#include "support/diag.h"
#include "support/sha256.h"
#include "version.h"

namespace Ftl {

inline String experimental_host(bool color) {
    return String(color ? "\x1b[1;33m" : "") + "experimental:" + (color ? "\x1b[0m" : "") + " FTLC on "
           + experimental_host_name + " is not yet tested like x86-64 Linux; see https://rysana.com/ftlc\n";
}

}

namespace Ftl::Upgrade {

inline constexpr const char* site = "https://rysana.com/ftlc/";

struct Style {
    const char *bold, *dim, *head, *good, *red, *reset;
};
inline Style style() {
    if (diag_color() && !diag_json()) return {"\x1b[1m", "\x1b[2m", "\x1b[1;36m", "\x1b[1;32m", "\x1b[1;31m", "\x1b[0m"};
    return {"", "", "", "", "", ""};
}

inline const char* command = "upgrade";
inline String unchanged = "ftlc is unchanged";

inline int fail(const char* fmt, const String& a = {}, const String& b = {}, const String& c = {},
                const String& d = {}, const String& e = {}) {
    char buf[2048];
    std::snprintf(buf, sizeof buf, fmt, a.c_str(), b.c_str(), c.c_str(), d.c_str(), e.c_str());
    String m = buf;
    if (!unchanged.empty() && !m.contains(unchanged)) m.insert(min(m.find('\n'), m.size()), ": " + unchanged);
    Style s = style();
    std::fprintf(stderr, "%sftlc:%s %serror:%s %s: %s\n", s.bold, s.reset, s.red, s.reset, command, m.c_str());
    return 1;
}

struct Tool {
    const char *name, *program, *prefix, *about;
    const char* only = nullptr;
};
inline constexpr Tool tools[] = {
    {"ts", "ftl-ts", "ftl-ts-", "FTL TS, a TypeScript compiler and type checker"},
    {"cuda", "ftlc-cuda", "ftlc-cuda-", "FTLC with CUDA and OpenMP support (experimental, x86-64 Linux)", "x64-linux"},
};
inline bool builds_from_source(const Tool& t) { return !std::strcmp(t.name, "ts"); }
inline int not_from_source(const Tool& t) {
    return fail("%s cannot be built from source yet (`ftlc install %s` without --from-source installs the release's)",
                t.program, t.name);
}
inline const Tool* tool_named(StringView name) {
    for (const Tool& t : tools)
        if (name == t.name) return &t;
    return nullptr;
}
inline String tool_names() {
    String all;
    for (const Tool& t : tools) all += (all.empty() ? "" : ", ") + String(t.name);
    return all;
}
inline String source_archive(const String& version) { return "ftlc-" + version + "-src.tar.gz"; }

inline constexpr const char* install_usage = "ftlc install [<tool>...] [--from-source]";

inline int install_help() {
    Style s = style();
    std::printf("%sUsage:  %s%s\n"
                "  install tools beside ftlc, of ftlc's own version (no <tool>: list them)\n"
                "  (downloads them with curl or wget; Linux and macOS)\n"
                "  --from-source   %sbuild them from the release's source with this ftlc%s\n"
                "%sUsage:  %sftlc uninstall <tool>...\n"
                "  remove them (ftlc upgrade keeps installed tools at ftlc's version)\n",
                s.head, s.reset, install_usage, s.dim, s.reset, s.head, s.reset);
    return 0;
}

inline constexpr const char* usage_args = "ftlc upgrade [<version>] [--check] [--force] [--from-source]";

inline int help() {
    Style s = style();
    std::printf("%sUsage:  %s%s\n"
                "  install the newest release, or <version> (newer or older), and the\n"
                "  same version of each installed tool (ftlc install)\n"
                "  (downloads them with curl or wget; Linux and macOS)\n"
                "  --check         %ssay whether a newer version exists; change nothing%s\n"
                "  --force         %sreinstall this version (or, with no <version>, a\n"
                "                  latest release older than this one)%s\n"
                "  --from-source   %sbuild it from the release's source (and check that\n"
                "                  it builds itself to the same bytes)%s\n",
                s.head, s.reset, usage_args, s.dim, s.reset, s.dim, s.reset, s.dim, s.reset);
    return 0;
}

inline int usage_error(const char* arg, const char* what = "unknown argument", const String& after = {}) {
    Style s = style();
    bool up = !std::strcmp(command, "upgrade");
    String quoted = *arg ? String(" '") + arg + "'" : "";
    std::fprintf(stderr, "%sftlc:%s %serror:%s %s: %s%s%s\n\n%sUsage:%s  %s   (see %sftlc %s --help%s)\n", s.bold,
                 s.reset, s.red, s.reset, command, what, quoted.c_str(), after.c_str(), s.bold, s.reset,
                 up ? usage_args : !std::strcmp(command, "install") ? install_usage : "ftlc uninstall <tool>...",
                 s.bold, command, s.reset);
    return 2;
}

inline bool release_version(StringView v) {
    return Semver::valid(v) && !v.contains('+') && v.find_first_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == StringView::npos;
}

inline int parse(int argc, char** argv, bool& check, bool& force, bool& source, const char*& wanted) {
    for (int i = 2; i < argc; ++i)
        if (!std::strcmp(argv[i], "--check")) check = true;
        else if (!std::strcmp(argv[i], "--force")) force = true;
        else if (!std::strcmp(argv[i], "--from-source")) source = true;
        else if (argv[i][0] == '-' || wanted) return usage_error(argv[i]);
        else if (!release_version(argv[i])) return usage_error(argv[i], "not a version (for example 0.4.0):");
        else wanted = argv[i];
    return 0;
}

inline int parse_tools(int argc, char** argv, bool& source, Vec<const Tool*>& wanted) {
    for (int i = 2; i < argc; ++i) {
        const Tool* t = tool_named(argv[i]);
        if (!std::strcmp(argv[i], "--from-source") && !std::strcmp(command, "install")) source = true;
        else if (argv[i][0] == '-') return usage_error(argv[i]);
        else if (!t) return usage_error(argv[i], "unknown tool", " (tools: " + tool_names() + ")");
        else if (std::find(wanted.begin(), wanted.end(), t) == wanted.end()) wanted.push_back(t);
    }
    return 0;
}

#if !defined(__wasi__) && !defined(__ftl_windows__)
inline char pending[16][4096];
inline volatile pid_t child = 0;
inline void on_signal(int s) {
    if (pid_t c = child; c > 0) kill(c, SIGKILL), waitpid(c, nullptr, 0);
    for (char* p : pending)
        if (p[0]) unlink(p);
    signal(s, SIG_DFL);
    raise(s);
}
inline void track(const String& file) {
    for (char* p : pending)
        if (!p[0] && !file.empty()) {
            usize n = min(file.size(), sizeof pending[0] - 1);
            p[n] = 0, file.copy(p + 1, n - 1, 1);
            std::atomic_signal_fence(std::memory_order_seq_cst);
            return void(p[0] = file[0]);
        }
}
inline void forget(const String& file) {
    for (char* p : pending)
        if (file == p) p[0] = 0;
}
inline void drop(const String& file) { unlink(file.c_str()), forget(file); }

inline String find_tool(const char* name) {
    const char* path = std::getenv("PATH");
    for (StringView d : split(path ? path : "", ':'))
        if (String f = String(d) + "/" + name; d.starts_with('/') && access(f.c_str(), X_OK) == 0) return f;
    return {};
}

inline int run_child(const String& file, const Vec<String>& args, String* out = nullptr, const String& cwd = {},
                     const Vec<String>& env = {}, unsigned limit = 600) {
    int pipe_fd[2] = {-1, -1};
    if (out && pipe(pipe_fd) != 0) out = nullptr;
    Vec<char*> av;
    for (const String& a : args) av.push_back(const_cast<char*>(a.c_str()));
    av.push_back(nullptr);
    sigset_t both, old;
    sigemptyset(&both), sigaddset(&both, SIGINT), sigaddset(&both, SIGTERM);
    sigprocmask(SIG_BLOCK, &both, &old);
    std::fflush(nullptr);
    pid_t pid = fork();
    if (pid == 0) {
        signal(SIGINT, SIG_DFL), signal(SIGTERM, SIG_DFL);
        if (out) dup2(pipe_fd[1], 1), close(pipe_fd[0]), close(pipe_fd[1]);
        sigprocmask(SIG_SETMASK, &old, nullptr);
        if (!cwd.empty() && chdir(cwd.c_str()) != 0) _exit(127);
        for (const String& e : env) putenv(const_cast<char*>(e.c_str()));
        alarm(limit);
        execv(file.c_str(), av.data());
        _exit(127);
    }
    child = pid;
    sigprocmask(SIG_SETMASK, &old, nullptr);
    if (out) close(pipe_fd[1]);
    int ws = 0;
    while (pid > 0 && waitpid(pid, &ws, 0) < 0)
        if (errno != EINTR) break;
    child = 0;
    if (out) {
        char buf[64];
        for (ssize_t n; (n = read(pipe_fd[0], buf, sizeof buf)) > 0;) out->append(buf, usize(n));
        close(pipe_fd[0]);
    }
    return pid > 0 ? ws : -1;
}

inline int http_status = 0;
#if defined(FTLC_UPGRADE_DIRECT) && __has_include(<ftl/web.h>)
inline std::optional<int> fetch_directly(const String& url, const String& file, usize max) {
    std::ofstream out(file, std::ios::binary | std::ios::trunc);
    bool full = !out;
    ftl::web::options o;
    o.max_body = max, o.timeout = std::chrono::minutes(10);
    o.sink = [&](StringView piece) { return !(full = !out.write(piece.data(), std::streamsize(piece.size()))); };
    auto r = ftl::web::fetch(url, o);
    out.close();
    if (full || (r && r->ok() && !out)) return 23;
    if (!r) return r.error() == "the answer is too long" ? std::optional(63) : std::nullopt;
    http_status = r->status;
    return r->ok() ? 0 : 22;
}
#endif
inline int fetch(const String& url, const String& file, usize max, const char*& tool, bool redirects = false) {
    int ws = -1;
    String code;
    http_status = 0;
#if defined(FTLC_UPGRADE_DIRECT) && __has_include(<ftl/web.h>)
    if (auto done = fetch_directly(url, file, max)) return tool = "c", *done;
#endif
    if (String curl = find_tool(tool = "curl"); !curl.empty())
        ws = run_child(curl, {"curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https", "--max-redirs",
                              "5", "--max-filesize", std::to_string(max), "--connect-timeout", "10", "--speed-limit",
                              "1", "--speed-time", "30", "-w", "%{http_code}", "-o", file, url},
                       &code);
    else if (String wget = find_tool(tool = "wget"); !wget.empty())
        ws = run_child(wget, {"wget", "--no-config", "-q", redirects ? "--max-redirect=5" : "--max-redirect=0",
                              "--timeout=30", "--tries=2", "-O", file, url});
    else return -1;
    if (code.size() == 3 && code.find_first_not_of("0123456789") == String::npos) http_status = std::stoi(code);
    struct stat st{};
    if (WIFEXITED(ws) && WEXITSTATUS(ws) == 0 && stat(file.c_str(), &st) == 0 && usize(st.st_size) > max) return 63;
    return WIFEXITED(ws) ? WEXITSTATUS(ws) : 128 + WTERMSIG(ws);
}
inline bool not_found(int status, const char* tool) { return status == (tool[0] == 'c' ? 22 : 8); }
inline int fetch_failed(int status, const char* tool, const String& url) {
    if (status < 0) return fail("needs curl or wget on PATH");
    if (status == 63) return fail("%s is larger than expected", url);
    if ((status == 23 && tool[0] == 'c') || (status == 3 && tool[0] == 'w'))
        return fail("cannot write the download of %s (a full disk?)", url);
    if (not_found(status, tool) && http_status == 404)
        return fail(url.ends_with("/latest.txt") ? "the server has no release list at %s" : "the server has no %s", url);
    if (not_found(status, tool))
        return fail(("the server returned an error for %s: " + unchanged + "; try again later").c_str(), url);
    bool connection = tool[0] == 'c' ? status == 6 || status == 7 || status == 28 : status == 4;
    return fail(connection ? "cannot reach %s (no network?)" : "cannot download %s", url);
}

inline String listed(StringView sums, StringView file) {
    String want;
    for (StringView rest = sums; !rest.empty();) {
        usize e = min(rest.find('\n'), rest.size());
        StringView line = rest.substr(0, e);
        if (line.size() == 66 + file.size() && line.substr(64, 2) == "  " && line.substr(66) == file
            && line.substr(0, 64).find_first_not_of("0123456789abcdef") == StringView::npos)
            want = want.empty() ? String(line.substr(0, 64)) : "-";
        rest.remove_prefix(min(e + 1, rest.size()));
    }
    return want;
}

struct Session {
    String host, self, dir;
    const char* tool = "";
};

inline int start(Session& ss) {
    utsname u{};
    uname(&u);
    StringView machine = u.machine, system = u.sysname;
    ss.host = String(machine == "x86_64" ? "x64" : machine == "aarch64" || machine == "arm64" ? "a64" : machine) + "-"
              + (system == "Linux" ? "linux" : system == "Darwin" ? "macos" : String(system));
    if (ss.host != target_name())
        return fail("this ftlc compiles for %s but runs on %s: see https://rysana.com/ftlc", target_name(), ss.host);
    signal(SIGINT, on_signal), signal(SIGTERM, on_signal);
    char exe[4096];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof exe - 1);
    ss.self.assign(exe, usize(std::max<ssize_t>(n, 0)));
    if (ss.self.ends_with(" (deleted)")) ss.self.clear();
    ss.dir = ss.self.substr(0, ss.self.rfind('/'));
    return 0;
}

inline int writable(const Session& ss) {
    constexpr const char* reinstall = "  curl -fsSL https://ftlc.sh | bash";
    if (ss.self.empty()) return fail("cannot find the running compiler's file: %s; reinstall with\n%s", unchanged, reinstall);
    if (access(ss.dir.c_str(), W_OK) != 0)
        return fail("cannot write to %s: %s; reinstall without sudo:\n%s", ss.dir, unchanged, reinstall);
    return 0;
}

inline int get(Session& ss, const String& url, String& text) {
    String file = temp_root() + "/ftlc-upgrade-XXXXXX";
    int fd = mkstemp(file.data());
    if (fd < 0) return fail("cannot create a temporary file in %s", temp_root()), -2;
    close(fd), track(file);
    int got = fetch(url, file, 64 << 10, ss.tool);
    if (got == 0) read_regular_file(file, text);
    drop(file);
    return got;
}

inline int release_list(Session& ss, const String& version, String& sums) {
    String url = String(site) + "releases/" + version + "/checksums.txt";
    int got = get(ss, url, sums);
    if (got == -2) return 1;
    if (got && not_found(got, ss.tool) && http_status == 404) return fail("no release %s", version);
    if (got && not_found(got, ss.tool) && !http_status) return fail("no release %s, or the server returned an error", version);
    if (got) return fetch_failed(got, ss.tool, url);
    return 0;
}

inline int lookup(const String& sums, const String& version, const String& file, const String& what, String& want,
                  const String& host) {
    want = listed(sums, file);
    if (want == "-")
        return fail("%s is not a checksum list (two lines for %s)", String(site) + "releases/" + version + "/checksums.txt",
                    file);
    if (want.empty()) return fail("%s has no %s for %s", version, what, host);
    return 0;
}

inline int download(Session& ss, const String& version, const String& file, const String& want, const String& into,
                    String& temp, usize max = usize{256} << 20) {
    temp = into + "/.ftlc-upgrade-XXXXXX";
    int fd = mkstemp(temp.data());
    if (fd < 0) return fail("cannot create a temporary file in %s", into);
    close(fd), track(temp);
    String url = String(site) + "releases/" + version + "/" + file, bytes;
    int got = fetch(url, temp, max, ss.tool, true);
    if (got != 0 || !read_regular_file(temp, bytes)) return drop(temp), fetch_failed(got ? got : 23, ss.tool, url);
    if (String sum = sha256_hex(bytes); sum != want)
        return drop(temp), fail("the download of %s: its SHA-256 is %s, not %s as listed", file, sum, want);
    return 0;
}

inline bool place(const String& temp, const String& path, mode_t mode, String& error) {
    if (chmod(temp.c_str(), mode & 07777) == 0 && rename(temp.c_str(), path.c_str()) == 0) return forget(temp), true;
    error = std::strerror(errno);
    drop(temp);
    return false;
}

inline bool installed(const Session& ss, const Tool& t) {
    struct stat st{};
    return stat((ss.dir + "/" + t.program).c_str(), &st) == 0 && S_ISREG(st.st_mode);
}

inline void remove_all(const String& path) {
    struct stat st{};
    if (lstat(path.c_str(), &st) != 0) return;
    if (S_ISDIR(st.st_mode))
        if (DIR* d = opendir(path.c_str())) {
            Vec<String> names;
            while (struct dirent* e = readdir(d))
                if (std::strcmp(e->d_name, ".") && std::strcmp(e->d_name, "..")) names.push_back(e->d_name);
            closedir(d);
            for (const String& n : names) remove_all(path + "/" + n);
            rmdir(path.c_str());
            return;
        }
    unlink(path.c_str());
}
struct Tree {
    String path;
    ~Tree() {
        if (!path.empty()) remove_all(path);
    }
};

inline int step(const String& cwd, Vec<String> argv, const String& what, Vec<String> env = {}) {
    env.push_back("FTLC_NOCACHE=1");
    String file = argv[0];
    int ws = run_child(file, argv, nullptr, cwd, env, 3600);
    if (WIFEXITED(ws) && WEXITSTATUS(ws) == 0) return 0;
    String cmd;
    for (const String& a : argv) cmd += (cmd.empty() ? "" : " ") + a;
    return fail("building %s from source: `%s` failed (%s)", what, cmd,
                WIFEXITED(ws) ? "exit " + std::to_string(WEXITSTATUS(ws)) : "signal " + std::to_string(WTERMSIG(ws)));
}

inline String version_of(const String& program) {
    String out;
    int ws = run_child(program, {program, "--version"}, &out, {}, {}, 60);
    if (!WIFEXITED(ws) || WEXITSTATUS(ws) != 0) return {};
    return out.substr(0, min(out.find('\n'), out.size()));
}

inline int unpack_source(Session& ss, const String& version, const String& sums, Tree& tree, String& top) {
    String file = source_archive(version), want = listed(sums, file);
    if (want == "-") return fail("checksums.txt of %s is not a checksum list (two lines for %s)", version, file);
    if (want.empty()) return fail("%s has no source archive (%s): --from-source needs a release from 0.5.9 on", version, file);
    String tar = find_tool("tar");
    if (tar.empty()) return fail("--from-source needs tar on PATH (to unpack %s)", file);
    tree.path = temp_root() + "/ftlc-source-XXXXXX";
    if (!mkdtemp(tree.path.data())) return tree.path.clear(), fail("cannot create a temporary directory in %s", temp_root());
    String archive;
    if (int e = download(ss, version, file, want, tree.path, archive)) return e;
    String into = tree.path + "/tree";
    if (mkdir(into.c_str(), 0700) != 0) return fail("cannot create a temporary directory in %s", tree.path);
    int ws = run_child(tar, {"tar", "-xzf", archive, "-C", into});
    drop(archive);
    if (!WIFEXITED(ws) || WEXITSTATUS(ws) != 0) return fail("tar cannot unpack %s", file);
    top = into + "/ftlc-" + version;
    struct stat st{};
    if (stat((top + "/src/unity.cpp").c_str(), &st) != 0) return fail("%s has no ftlc-%s/src/unity.cpp", file, version);
    return 0;
}

inline int stage(const String& built, const String& into, String& temp) {
    String bytes;
    if (!read_regular_file(built, bytes)) return fail("building from source made no %s", built);
    temp = into + "/.ftlc-upgrade-XXXXXX";
    int fd = mkstemp(temp.data());
    if (fd < 0) return fail("cannot create a temporary file in %s", into);
    track(temp);
    bool ok = true;
    for (usize at = 0; ok && at < bytes.size();) {
        ssize_t n = write(fd, bytes.data() + at, bytes.size() - at);
        ok = n > 0, at += usize(std::max<ssize_t>(n, 0));
    }
    close(fd);
    if (!ok) return drop(temp), fail("cannot write %s (a full disk?)", temp);
    return 0;
}

inline int build_compiler(const String& ftlc, const String& top, const String& version, const String& want,
                          String& built) {
    if (target_name() != "x64-linux")
        return fail("building the compiler from source by ftlc works on x64-linux only for now; for %s follow "
                    "docs/build.md of the source (Other targets)", target_name());
    bool a64_linux = target_name() == "a64-linux", macos = target_name().ends_with("-macos");
    Vec<String> sc = a64_linux ? Vec<String>{"-fsigned-char"} : Vec<String>{};
    auto cmd = [&](const String& exe, Vec<String> args, bool flags = true, bool link_static = false) {
        Vec<String> v = {exe};
        if (flags) v.insert(v.end(), {"-std=c++23", "-O3", "-Wall", "-Wextra", "-Wno-unused-parameter"});
        v.insert(v.end(), sc.begin(), sc.end());
        v.insert(v.end(), args.begin(), args.end());
        if (link_static && !macos) v.insert(v.end() - 2, "-static");
        return v;
    };
    String what = "ftlc " + version;
    mkdir((top + "/build").c_str(), 0755), mkdir((top + "/build/gen").c_str(), 0755);
    if (int e = step(top, cmd(ftlc, {"-std=c++23", "-O3", "src/tools/mkembed.cpp", "-o", "build/mkembed"}, false), what))
        return e;
    if (int e = step(top, {top + "/build/mkembed", "src", "build/gen"}, what)) return e;
    if (int e = step(top, cmd(ftlc, {"-std=c++23", "-O3", "-Isrc", "-Ibuild/gen", "src/tools/mkimage.cpp", "-o",
                                     "build/mkimage"}, false), what))
        return e;
    if (int e = step(top, {top + "/build/mkimage", "build/gen/libimage.bin", "build/gen/libimage_embed.cpp"}, what))
        return e;
    if (int e = step(top, cmd(ftlc, {"-Isrc", "-Ibuild/gen", "src/unity.cpp", "-o", "build/stage1"}, true, true), what))
        return e;
    Vec<String> train;
    if (DIR* d = opendir((top + "/src/tools/train").c_str())) {
        while (struct dirent* e = readdir(d))
            if (StringView n = e->d_name; n.ends_with(".c")) train.push_back(String(n));
        rewinddir(d);
        Vec<String> cpp;
        while (struct dirent* e = readdir(d))
            if (StringView n = e->d_name; n.ends_with(".cpp")) cpp.push_back(String(n));
        closedir(d);
        std::sort(train.begin(), train.end()), std::sort(cpp.begin(), cpp.end());
        train.insert(train.end(), cpp.begin(), cpp.end());
    }
    String memo_dir = top + "/build/rtmemo";
    mkdir(memo_dir.c_str(), 0755);
    int n = 0;
    for (const String& f : train)
        for (const char* o : {"-O0", "-O3"}) {
            String dir = memo_dir + "/" + std::to_string(++n);
            mkdir(dir.c_str(), 0755);
            Vec<String> args = {top + "/build/stage1", o};
            args.insert(args.end(), sc.begin(), sc.end());
            args.insert(args.end(), {top + "/src/tools/train/" + f, "-o", "/dev/null"});
            if (int e = step(memo_dir, args, what, {"FTLC_RTMEMO_RECORD=" + dir})) return e;
        }
    if (int e = step(top, {top + "/build/mkembed", "--rtmemo", "build/rtmemo", "build/gen"}, what)) return e;
    String inc;
    if (!read_regular_file(top + "/build/gen/rtmemo.inc", inc)) return fail("building %s from source made no rtmemo.inc", what);
    String memo = "-DFTLC_RTMEMO_IMAGE=" + sha256_hex(inc);
    for (const char* s : {"stage2", "stage3"}) {
        String by = top + (s[5] == '2' ? "/build/stage1" : "/build/stage2");
        if (int e = step(top, cmd(by, {memo, "-Isrc", "-Ibuild/gen", "src/unity.cpp", "-o", String("build/") + s}, true, true), what))
            return e;
    }
    String two, three;
    read_regular_file(top + "/build/stage2", two), read_regular_file(top + "/build/stage3", three);
    if (two.empty() || two != three)
        return fail("building %s from source: stage 2 built itself to different bytes (stage 3): not installed", what);
    built = top + "/build/stage2";
    if (String v = version_of(built); !v.starts_with("ftlc " + version + " ") && v != "ftlc " + version)
        return fail("the ftlc built from source says '%s', not ftlc %s", v, version);
    Style s = style();
    const char* release = want.size() != 64             ? ""
                          : sha256_hex(two) == want ? "; the same bytes as the released binary"
                                                    : "; not the bytes of the released binary";
    std::printf("  ftlc %s built from source: %sit builds itself to the same bytes%s%s\n", version.c_str(), s.good,
                s.reset, release);
    return 0;
}

inline int build_tool(const Tool& t, const String& ftlc, const String& top, const String& version, String& built) {
    String what = String(t.program) + " " + version;
    if (!std::strcmp(t.name, "ts")) {
        String ts = top + "/ts", b = ts + "/build";
        struct stat st{};
        if (stat((ts + "/src/cli/main.cpp").c_str(), &st) != 0) return fail("the source of %s has no ts/src/cli/main.cpp", version);
        mkdir(b.c_str(), 0755);
        if (int e = step(ts, {ftlc, "-w", "-O3", "-Isrc", "src/cli/main.cpp", "-o", "build/bare"}, what)) return e;
        if (target_name().ends_with("-macos")) built = b + "/bare";
        else if (target_name() == "x64-linux") {
            if (int e = step(ts, {ftlc, "-O3", "src/tools/layout.cpp", "-o", "build/layout"}, what)) return e;
            if (int e = step(ts, {b + "/layout", "apply", "build/bare", "src/tools/order.bin", "build/moved"}, what)) return e;
            if (int e = step(ts, {b + "/moved", "--embed-libs", b + "/" + t.program}, what)) return e;
            built = b + "/ftl-ts";
        } else {
            if (int e = step(ts, {b + "/bare", "--embed-libs", b + "/" + t.program}, what)) return e;
            built = b + "/ftl-ts";
        }
    } else return fail("no recipe to build %s from source", t.program);
    if (version_of(built).empty()) return fail("the %s built from source does not run (%s --version)", t.program, built);
    return 0;
}

struct Change {
    String temp, path, name;
};
inline int place_all(Vec<Change>& changes, const String& version) {
    usize i = 0;
    for (; i < changes.size(); ++i) {
        struct stat st{};
        mode_t mode = stat(changes[i].path.c_str(), &st) == 0 ? st.st_mode : 0755;
        String error;
        if (!place(changes[i].temp, changes[i].path, mode, error)) {
            String done, rest;
            for (usize j = 0; j < i; ++j) done += (done.empty() ? "" : ", ") + changes[j].name;
            for (usize j = i; j < changes.size(); ++j)
                for (const Tool& t : tools)
                    if (changes[j].name == t.program) rest += String(" ") + t.name;
            for (usize j = i + 1; j < changes.size(); ++j) drop(changes[j].temp);
            if (done.empty()) return fail("cannot replace %s: %s", changes[i].path, error);
            unchanged = "";
            return fail("cannot replace %s: %s (%s of release %s in place; `ftlc install%s` installs the rest)",
                        changes[i].path, error, done, version, rest);
        }
    }
    return 0;
}
inline void say_tools(const Vec<Change>& changes, const String& version, const char* done) {
    Style s = style();
    for (const Change& c : changes)
        if (c.name != "ftlc")
            std::printf("%s of release %s%s%s %s%s%s: %s\n", c.name.c_str(), s.bold, version.c_str(), s.reset, s.good,
                        done, s.reset, c.path.c_str());
}

inline int main(int argc, char** argv) {
    bool check = false, force = false, source = false;
    const char* wanted = nullptr;
    if (int e = parse(argc, argv, check, force, source, wanted)) return e;
    Session ss;
    if (int e = start(ss)) return e;
    String version = wanted ? wanted : "", now = ftlc_public_version;
    Style s = style();
    if (!wanted) {
        String url = String(site) + "latest.txt", text;
        int got = get(ss, url, text);
        if (got == -2) return 1;
        if (got) return fetch_failed(got, ss.tool, url);
        version = text.ends_with('\n') ? text.substr(0, text.size() - 1) : text;
        if (!release_version(version)) return fail("%s is not a version", url);
        int order = Semver::compare(version, now);
        if (order == 0 && !force)
            return std::printf("ftlc %s%s%s is up to date\n", s.bold, now.c_str(), s.reset), 0;
        if (order < 0 && !force)
            return std::printf("ftlc %s%s%s is newer than the latest release, %s%s%s: nothing to do "
                               "(ftlc upgrade %s installs it)\n",
                               s.bold, now.c_str(), s.reset, s.dim, version.c_str(), s.reset, version.c_str()), 0;
    } else if (version == now && !force && !check)
        return std::printf("ftlc %s%s%s %sis installed%s already (--force installs it again)\n", s.bold, now.c_str(),
                           s.reset, s.good, s.reset), 0;
    String sums, want, asset = "ftlc-" + ss.host;
    if (int e = release_list(ss, version, sums)) return e;
    if (!source) {
        if (int e = lookup(sums, version, asset, "ftlc", want, ss.host)) return e;
    } else want = listed(sums, asset);
    Vec<Pair<const Tool*, String>> carried;
    for (const Tool& t : tools)
        if (!ss.self.empty() && installed(ss, t)) {
            if (source && !builds_from_source(t)) return not_from_source(t);
            String w = listed(sums, t.prefix + ss.host);
            if (source && w != "-") w = "";
            else if (w == "-" || w.empty()) {
                unchanged = "";
                return fail(w == "-" ? "checksums.txt of %s is not a checksum list (two lines for %s)"
                                     : "%s has no %s for %s: ftlc and its tools are unchanged (`ftlc uninstall %s` "
                                       "first upgrades without it)",
                            version, w == "-" ? t.prefix + ss.host : String(t.program), ss.host, t.name);
            }
            carried.push_back({&t, w});
        }
    if (check) {
        std::printf("ftlc %s%s%s %sis available%s for %s %s(this is %s)%s\n", s.bold, version.c_str(), s.reset, s.good,
                    s.reset, ss.host.c_str(), s.dim, now.c_str(), s.reset);
        for (auto& [t, w] : carried)
            std::printf("  and %s of the same release (installed beside ftlc)\n", t->program);
        if (source && listed(sums, source_archive(version)).size() != 64)
            std::printf("  %s(%s has no source archive: --from-source needs a release from 0.5.9 on)%s\n", s.dim,
                        version.c_str(), s.reset);
        if constexpr (host_is_experimental) std::fputs(experimental_host(*s.bold).c_str(), stdout);
        return 0;
    }
    if (int e = writable(ss)) return e;
    Vec<Change> changes;
    auto discard = [&](int e) {
        for (const Change& c : changes) drop(c.temp);
        return e;
    };
    if (!source) {
        String temp;
        if (int e = download(ss, version, asset, want, ss.dir, temp)) return e;
        changes.push_back({temp, ss.self, "ftlc"});
        for (auto& [t, w] : carried) {
            if (int e = download(ss, version, t->prefix + ss.host, w, ss.dir, temp)) return discard(e);
            changes.push_back({temp, ss.dir + "/" + t->program, t->program});
        }
    } else {
        Tree tree;
        String top, built, temp;
        if (int e = unpack_source(ss, version, sums, tree, top)) return e;
        std::printf("building ftlc %s from source (a minute or so)\n", version.c_str());
        if (int e = build_compiler(ss.self, top, version, want, built)) return e;
        if (int e = stage(built, ss.dir, temp)) return e;
        changes.push_back({temp, ss.self, "ftlc"});
        for (auto& [t, w] : carried) {
            String program;
            if (int e = build_tool(*t, built, top, version, program)) return discard(e);
            if (int e = stage(program, ss.dir, temp)) return discard(e);
            changes.push_back({temp, ss.dir + "/" + t->program, t->program});
        }
    }
    if (int e = place_all(changes, version)) return e;
    std::printf("ftlc %s%s%s %sinstalled%s %s(was %s)%s\n", s.bold, version.c_str(), s.reset, s.good,
                s.reset, s.dim, now.c_str(), s.reset);
    say_tools(changes, version, source ? "built from source and installed" : "installed");
    std::printf("\nWhat changed:   %shttps://rysana.com/ftlc/news%s\n", s.head, s.reset);
    if constexpr (host_is_experimental) std::fputs(experimental_host(*s.bold).c_str(), stdout);
    return 0;
}

inline int install_main(int argc, char** argv) {
    command = "install", unchanged = "nothing installed";
    bool source = false;
    Vec<const Tool*> wanted;
    if (int e = parse_tools(argc, argv, source, wanted)) return e;
    Session ss;
    if (int e = start(ss)) return e;
    Style s = style();
    if (wanted.empty()) {
        std::printf("%sTools%s (ftlc install <tool>; each of ftlc's version, beside it):\n", s.head, s.reset);
        for (const Tool& t : tools)
            std::printf("  %-6s%s%-9s%s %s%s\n", t.name, s.bold, t.program, s.reset, t.about,
                        !ss.self.empty() && installed(ss, t) ? (String(" (") + s.good + "installed" + s.reset + ")").c_str()
                                                             : "");
        return 0;
    }
    for (const Tool* t : wanted) {
        if (t->only && ss.host != t->only) return fail("%s is not available for %s (only for %s)", t->program, ss.host, t->only);
        if (source && !builds_from_source(*t)) return not_from_source(*t);
    }
    if (int e = writable(ss)) return e;
    String version = ftlc_public_version, sums;
    if (int e = release_list(ss, version, sums)) return e;
    Vec<String> want(wanted.size());
    for (usize i = 0; i < wanted.size() && !source; ++i)
        if (int e = lookup(sums, version, wanted[i]->prefix + ss.host, wanted[i]->program, want[i], ss.host)) return e;
    Vec<Change> changes;
    auto discard = [&](int e) {
        for (const Change& c : changes) drop(c.temp);
        return e;
    };
    Tree tree;
    String top;
    if (source) {
        if (int e = unpack_source(ss, version, sums, tree, top)) return e;
        std::printf("building from source with ftlc %s\n", version.c_str());
    }
    for (usize i = 0; i < wanted.size(); ++i) {
        const Tool& t = *wanted[i];
        String temp, built;
        if (!source) {
            if (int e = download(ss, version, t.prefix + ss.host, want[i], ss.dir, temp)) return discard(e);
        } else if (int e = build_tool(t, ss.self, top, version, built)) return discard(e);
        else if (int e = stage(built, ss.dir, temp)) return discard(e);
        changes.push_back({temp, ss.dir + "/" + t.program, t.program});
    }
    if (int e = place_all(changes, version)) return e;
    say_tools(changes, version, source ? "built from source and installed" : "installed");
    return 0;
}

inline int uninstall_main(int argc, char** argv) {
    command = "uninstall", unchanged = "";
    bool source = false;
    Vec<const Tool*> wanted;
    if (int e = parse_tools(argc, argv, source, wanted)) return e;
    if (wanted.empty()) return usage_error("", "which tool?", " (tools: " + tool_names() + ")");
    Session ss;
    if (int e = start(ss)) return e;
    Style s = style();
    for (const Tool* t : wanted) {
        String path = ss.dir + "/" + t->program;
        if (ss.self.empty() || !installed(ss, *t)) {
            std::printf("%s is not installed: nothing to do\n", t->program);
            continue;
        }
        if (unlink(path.c_str()) != 0) return fail("cannot remove %s: %s", path, std::strerror(errno));
        std::printf("%s %sremoved%s: %s\n", t->program, s.good, s.reset, path.c_str());
    }
    return 0;
}
#else
inline int install_main(int argc, char** argv) {
    command = "install", unchanged = "nothing installed";
    bool source = false;
    Vec<const Tool*> wanted;
    if (int e = parse_tools(argc, argv, source, wanted)) return e;
#if defined(__wasi__)
    return fail("is not available in the WebAssembly ftlc");
#else
    return fail("is not available on Windows yet: see https://rysana.com/ftlc");
#endif
}
inline int uninstall_main(int argc, char** argv) {
    command = "uninstall", unchanged = "";
    bool source = false;
    Vec<const Tool*> wanted;
    if (int e = parse_tools(argc, argv, source, wanted)) return e;
#if defined(__wasi__)
    return fail("is not available in the WebAssembly ftlc");
#else
    return fail("is not available on Windows yet: see https://rysana.com/ftlc");
#endif
}
inline int main(int argc, char** argv) {
    bool check = false, force = false, source = false;
    const char* wanted = nullptr;
    if (int e = parse(argc, argv, check, force, source, wanted)) return e;
#if defined(__wasi__)
    return fail("is not available in the WebAssembly ftlc: download the new ftlc from https://rysana.com/ftlc");
#else
    return fail("is not available on Windows yet: download the new ftlc from https://rysana.com/ftlc");
#endif
}
#endif

}
