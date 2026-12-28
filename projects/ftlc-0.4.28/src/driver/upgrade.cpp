// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#if !defined(__wasi__)
#include <sys/utsname.h>
#endif

#include <unistd.h>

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

inline int fail(const char* fmt, const String& a = {}, const String& b = {}) {
    char buf[2048];
    std::snprintf(buf, sizeof buf, fmt, a.c_str(), b.c_str());
    String m = buf;
    if (!m.contains("ftlc is unchanged")) m.insert(min(m.find('\n'), m.size()), ": ftlc is unchanged");
    Style s = style();
    std::fprintf(stderr, "%sftlc:%s %serror:%s upgrade: %s\n", s.bold, s.reset, s.red, s.reset, m.c_str());
    return 1;
}

inline constexpr const char* usage_args = "ftlc upgrade [<version>] [--check] [--force]";

inline int help() {
    Style s = style();
    std::printf("%sUsage:  %s%s\n"
                "  install the newest release, or <version> (newer or older)\n"
                "  (downloads it with curl or wget; Linux and macOS)\n"
                "  --check   %ssay whether a newer version exists; change nothing%s\n"
                "  --force   %sreinstall this version (or, with no <version>, a latest\n"
                "            release older than this one)%s\n",
                s.head, s.reset, usage_args, s.dim, s.reset, s.dim, s.reset);
    return 0;
}

inline int usage_error(const char* arg, const char* what = "unknown argument") {
    Style s = style();
    std::fprintf(stderr, "%sftlc:%s %serror:%s upgrade: %s '%s'\n\n%sUsage:%s  %s   (see %sftlc upgrade --help%s)\n",
                 s.bold, s.reset, s.red, s.reset, what, arg, s.bold, s.reset, usage_args, s.bold, s.reset);
    return 2;
}

inline bool release_version(StringView v) {
    return Semver::valid(v) && !v.contains('+') && v.find_first_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == StringView::npos;
}

inline int parse(int argc, char** argv, bool& check, bool& force, const char*& wanted) {
    for (int i = 2; i < argc; ++i)
        if (!std::strcmp(argv[i], "--check")) check = true;
        else if (!std::strcmp(argv[i], "--force")) force = true;
        else if (argv[i][0] == '-' || wanted) return usage_error(argv[i]);
        else if (!release_version(argv[i])) return usage_error(argv[i], "not a version (for example 0.4.0):");
        else wanted = argv[i];
    return 0;
}

#if !defined(__wasi__) && !defined(__ftl_windows__)
inline char pending[4096];
inline volatile pid_t child = 0;
inline void on_signal(int s) {
    if (pid_t c = child; c > 0) kill(c, SIGKILL), waitpid(c, nullptr, 0);
    if (pending[0]) unlink(pending);
    signal(s, SIG_DFL);
    raise(s);
}

inline String find_tool(const char* name) {
    const char* path = std::getenv("PATH");
    for (StringView d : split(path ? path : "", ':'))
        if (String f = String(d) + "/" + name; d.starts_with('/') && access(f.c_str(), X_OK) == 0) return f;
    return {};
}

inline int run_child(const String& file, const Vec<String>& args, String* out = nullptr) {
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
        alarm(600);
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
inline int fetch(const String& url, const String& file, usize max, const char*& tool, bool redirects = false) {
    pending[file.copy(pending, sizeof pending - 1)] = 0;
    int ws = -1;
    String code;
    http_status = 0;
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
        return fail("the server returned an error for %s: ftlc is unchanged; try again later", url);
    bool connection = tool[0] == 'c' ? status == 6 || status == 7 || status == 28 : status == 4;
    return fail(connection ? "cannot reach %s (no network?)" : "cannot download %s", url);
}

inline int main(int argc, char** argv) {
    bool check = false, force = false;
    const char* wanted = nullptr;
    if (int e = parse(argc, argv, check, force, wanted)) return e;
    utsname u{};
    uname(&u);
    StringView machine = u.machine, system = u.sysname;
    String host = String(machine == "x86_64" ? "x64" : machine == "aarch64" || machine == "arm64" ? "a64" : machine)
                  + "-" + (system == "Linux" ? "linux" : system == "Darwin" ? "macos" : String(system));
    if (host != target_name())
        return fail("this ftlc compiles for %s but runs on %s: see https://rysana.com/ftlc", target_name(), host);
    signal(SIGINT, on_signal), signal(SIGTERM, on_signal);
    const char* tool = "";
    auto get = [&](const String& url, String& text) {
        String file = temp_root() + "/ftlc-upgrade-XXXXXX";
        int fd = mkstemp(file.data());
        if (fd < 0) return fail("cannot create a temporary file in %s", temp_root()), -2;
        close(fd);
        int got = fetch(url, file, 64 << 10, tool);
        if (got == 0) read_regular_file(file, text);
        unlink(file.c_str());
        return got;
    };
    String version = wanted ? wanted : "", now = ftlc_public_version;
    Style s = style();
    if (!wanted) {
        String url = String(site) + "latest.txt", text;
        int got = get(url, text);
        if (got == -2) return 1;
        if (got) return fetch_failed(got, tool, url);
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
    String base = String(site) + "releases/" + version + "/", sums, want, asset = "ftlc-" + host;
    int got = get(base + "checksums.txt", sums);
    if (got == -2) return 1;
    if (got && not_found(got, tool) && http_status == 404) return fail("no release %s", version);
    if (got && not_found(got, tool) && !http_status) return fail("no release %s, or the server returned an error", version);
    if (got) return fetch_failed(got, tool, base + "checksums.txt");
    for (StringView rest = sums; !rest.empty();) {
        usize e = min(rest.find('\n'), rest.size());
        StringView line = rest.substr(0, e);
        if (line.size() == 66 + asset.size() && line.substr(64, 2) == "  " && line.substr(66) == asset
            && line.substr(0, 64).find_first_not_of("0123456789abcdef") == StringView::npos)
            want = want.empty() ? String(line.substr(0, 64)) : "-";
        rest.remove_prefix(min(e + 1, rest.size()));
    }
    if (want == "-") return fail("%s is not a checksum list (two lines for %s)", base + "checksums.txt", asset);
    if (want.empty()) return fail("%s has no ftlc for %s", version, host);
    if (check) {
        std::printf("ftlc %s%s%s %sis available%s for %s %s(this is %s)%s\n", s.bold, version.c_str(), s.reset, s.good,
                    s.reset, host.c_str(), s.dim, now.c_str(), s.reset);
        if constexpr (host_is_experimental) std::fputs(experimental_host(*s.bold).c_str(), stdout);
        return 0;
    }
    char exe[4096];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof exe - 1);
    String self(exe, usize(std::max<ssize_t>(n, 0)));
    if (self.ends_with(" (deleted)")) self.clear();
    String dir = self.substr(0, self.rfind('/'));
    constexpr const char* reinstall = "  curl -fsSL https://ftlc.sh | bash";
    if (self.empty())
        return fail("cannot find the running compiler's file: ftlc is unchanged; reinstall with\n%s", reinstall);
    if (access(dir.c_str(), W_OK) != 0)
        return fail("cannot write to %s: ftlc is unchanged; reinstall without sudo:\n%s", dir, reinstall);
    struct stat st{};
    if (stat(self.c_str(), &st) != 0) st.st_mode = 0755;
    String temp = dir + "/.ftlc-upgrade-XXXXXX", bytes, url = base + asset;
    int fd = mkstemp(temp.data());
    if (fd < 0) return fail("cannot create a temporary file in %s", dir);
    close(fd);
    got = fetch(url, temp, usize{256} << 20, tool, true);
    if (got != 0 || !read_regular_file(temp, bytes)) {
        unlink(temp.c_str());
        return fetch_failed(got ? got : 23, tool, url);
    }
    if (String sum = sha256_hex(bytes); sum != want) {
        unlink(temp.c_str());
        return fail("the download's SHA-256 is %s, not %s as listed: ftlc is unchanged", sum, want);
    }
    if (chmod(temp.c_str(), st.st_mode & 07777) != 0 || rename(temp.c_str(), self.c_str()) != 0) {
        String error = std::strerror(errno);
        unlink(temp.c_str());
        return fail("cannot replace %s: %s", self, error);
    }
    std::printf("ftlc %s%s%s %sinstalled%s %s(was %s)%s\n\nWhat changed:   %shttps://rysana.com/ftlc/news%s\n", s.bold,
                version.c_str(), s.reset, s.good, s.reset, s.dim, now.c_str(), s.reset, s.head, s.reset);
    if constexpr (host_is_experimental) std::fputs(experimental_host(*s.bold).c_str(), stdout);
    return 0;
}
#else
inline int main(int argc, char** argv) {
    bool check = false, force = false;
    const char* wanted = nullptr;
    if (int e = parse(argc, argv, check, force, wanted)) return e;
#if defined(__wasi__)
    return fail("is not available in the WebAssembly ftlc: download the new ftlc from https://rysana.com/ftlc");
#else
    return fail("is not available on Windows yet: download the new ftlc from https://rysana.com/ftlc");
#endif
}
#endif

}
