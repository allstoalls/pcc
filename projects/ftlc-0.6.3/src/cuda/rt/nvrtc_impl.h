// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "include/nvrtc.h"
#include <errno.h>
#include <fcntl.h>
#include <spawn.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#include <algorithm>

struct _nvrtcProgram {
    string source, name, log, ptx;
    std::vector<std::pair<string, string>> headers;
    std::vector<string> expressions, lowered;
    bool compiled = false, ok = false, virtual_gpu = true;
};
extern "C" {
extern char** environ;
}
namespace {
string rtc_compiler;
string rtc_libraries;
bool rtc_executable(const string& p) {
    struct stat st;
    return !p.empty() && stat(p.c_str(), &st) == 0 && S_ISREG(st.st_mode) && access(p.c_str(), X_OK) == 0;
}
string rtc_find_compiler(string& why) {
    if (const char* e = getenv("FTLC"); e && *e) {
        if (rtc_executable(e)) return e;
        why = string("FTLC=") + e + " is not an executable file";
        return {};
    }
    if (rtc_executable(rtc_compiler)) return rtc_compiler;
    const char* path = getenv("PATH");
    for (string p = path ? path : ""; !p.empty();) {
        size_t e = p.find(':');
        string f = p.substr(0, e) + "/ftlc";
        if (rtc_executable(f)) return f;
        p = e == string::npos ? string() : p.substr(e + 1);
    }
    why = "runtime compilation needs the compiler: there is no ftlc in PATH, and FTLC does not name one";
    return {};
}
bool rtc_write(const string& path, const string& text) {
    for (size_t at = path.find('/', 1); at != string::npos; at = path.find('/', at + 1))
        mkdir(path.substr(0, at).c_str(), 0700);
    FILE* f = fopen(path.c_str(), "wb");
    if (!f) return false;
    bool ok = fwrite(text.data(), 1, text.size(), f) == text.size();
    return fclose(f) == 0 && ok;
}
string rtc_text(const _nvrtcProgram& p) {
    string shown;
    for (char c : p.name) shown += c == '"' || c == '\\' || c == '\n' ? '_' : c;
    string text = "#define __CUDACC_RTC__ 1\n#include <cuda_runtime.h>\n#line 1 \"" + shown + "\"\n" + p.source + "\n";
    if (!p.expressions.empty())
        text += "#line 1 \"name_expression\"\ntemplate <int I, auto P> struct __ftl_rtc_name {};\n";
    for (size_t i = 0; i < p.expressions.size(); ++i) {
        const string& e = p.expressions[i];
        size_t at = e.find_first_not_of(" \t\n");
        const bool pointer = at != string::npos
            && (e[at] == '&' || e[at] == '(' || e.compare(at, 12, "static_cast<") == 0);
        text += "#line " + std::to_string(i + 1) + "\ntemplate struct __ftl_rtc_name<" + std::to_string(i) + ", "
            + (pointer ? "" : "&") + e + ">;\n";
    }
    return text;
}
bool rtc_take_names(_nvrtcProgram& p) {
    const string mark = "// name ";
    for (size_t at = 0; (at = p.ptx.find(mark, at)) != string::npos;) {
        const size_t i = strtoul(p.ptx.c_str() + at + mark.size(), nullptr, 10);
        const size_t name = p.ptx.find(' ', at + mark.size()) + 1, end = p.ptx.find('\n', at);
        if (i < p.lowered.size()) p.lowered[i] = p.ptx.substr(name, end - name);
        p.ptx.erase(at, end + 1 - at);
    }
    for (size_t i = 0; i < p.lowered.size(); ++i)
        if (p.lowered[i].empty()) {
            p.log += "nvrtc: '" + p.expressions[i] + "' does not name a kernel or a device variable\n";
            return false;
        }
    return true;
}
string rtc_one_value(const string& v) {
    string r;
    for (char c : v) {
        if (c == ',' || c == '"' || c == '\\') r += '\\';
        r += c;
    }
    return r;
}
bool rtc_options(int n, const char* const* options, std::vector<string>& out, bool& virtual_gpu) {
    for (int i = 0; i < n; ++i) {
        string a = options[i] ? options[i] : "", v;
        while (!a.empty() && a.back() == ' ') a.pop_back();
        while (!a.empty() && a[0] == ' ') a.erase(0, 1);
        if (a.empty()) continue;
        auto is = [&](std::initializer_list<const char*> names) {
            for (string x : names) {
                if (a == x && i + 1 < n) return v = options[++i], true;
                if (a.rfind(x + "=", 0) == 0) return v = a.substr(x.size() + 1), true;
                if (a.rfind(x + " ", 0) == 0) return v = a.substr(x.size() + 1), true;
            }
            return false;
        };
        auto one_of = [&](std::initializer_list<const char*> names) {
            for (const char* x : names) if (a == x) return true;
            return false;
        };
        if (is({"-arch", "--gpu-architecture"})) out.push_back("-arch=" + v), virtual_gpu = v.rfind("compute_", 0) == 0;
        else if (is({"-std", "--std"})) out.push_back("-std=" + v);
        else if (is({"-ftz", "--ftz"})) out.push_back("-ftz=" + v);
        else if (is({"-fmad", "--fmad"})) out.push_back("-fmad=" + v);
        else if (is({"-rdc", "--relocatable-device-code"})) out.push_back("-rdc=" + v);
        else if (one_of({"-dc", "--device-c"})) out.push_back("-rdc=true");
        else if (one_of({"-use_fast_math", "--use_fast_math", "-ffast-math"})) out.push_back("-use_fast_math");
        else if (one_of({"-restrict", "--restrict"})) out.push_back("-restrict");
        else if (one_of({"-default-device", "--device-as-default-execution-space"}))
            out.push_back("--device-as-default-execution-space");
        else if (is({"-maxrregcount", "--maxrregcount"})) out.push_back("-maxrregcount=" + v);
        else if (is({"--include-path"})) out.push_back("-I" + rtc_one_value(v));
        else if (is({"--define-macro"})) out.push_back("-D" + rtc_one_value(v));
        else if (is({"--undefine-macro"})) out.push_back("-U" + rtc_one_value(v));
        else if (is({"--pre-include", "-include"})) out.push_back("-include"), out.push_back(rtc_one_value(v));
        else if (a[0] == '-' && a.size() > 1 && (a[1] == 'I' || a[1] == 'D' || a[1] == 'U')) {
            if (a.size() == 2 && i + 1 < n) a += options[++i];
            size_t at = 2;
            while (at < a.size() && a[at] == ' ') ++at;
            out.push_back(a.substr(0, 2) + rtc_one_value(a.substr(at)));
        } else if (one_of({"-w", "--disable-warnings"})) out.push_back("-w");
        else if (is({"-prec-div", "--prec-div", "-prec-sqrt", "--prec-sqrt", "-Xptxas", "--ptxas-options",
                     "-Ofast-compile", "--Ofast-compile", "-diag-suppress", "--diag-suppress", "-diag-error",
                     "--diag-error", "-diag-warn", "--diag-warn", "-opt-info", "--opt-info", "-time", "--time",
                     "-jump-table-density", "--jump-table-density", "-split-compile", "--split-compile",
                     "-device-syntax-only", "-brief-diagnostics", "--brief-diagnostics", "-ptx-opt-level",
                     "-pch-dir", "--pch-dir"})) {}
        else if (one_of({"-g", "-G", "--device-debug", "-lineinfo", "--generate-line-info", "-dopt", "--dopt",
                         "-dopt=on", "--device-optimization", "-dw", "--device-w", "-extra-device-vectorization",
                         "--extra-device-vectorization", "-no-source-include", "--no-source-include",
                         "-builtin-move-forward=true", "-stack-size", "--display-error-number", "-err-no",
                         "--no-display-error-number", "-no-err-no", "-inline-info", "--inline-info",
                         "-fast-compile", "--minimal", "-minimal", "-no-cache", "--no-cache", "-pch", "--pch",
                         "-device-float128", "--device-float128", "-disable-stl-inclusion", "-hls",
                         "-extended-lambda", "--extended-lambda", "-dlto", "--dlink-time-opt"})
                 || a.rfind("--builtin-", 0) == 0 || a.rfind("-O", 0) == 0) {}
        else return out.assign(1, options[i]), false;
    }
    return true;
}
int rtc_run(const std::vector<string>& args, const string& log) {
    std::vector<char*> argv;
    for (const string& a : args) argv.push_back((char*)a.c_str());
    argv.push_back(nullptr);
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 2, log.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0600);
    posix_spawn_file_actions_adddup2(&fa, 2, 1);
    pid_t pid = 0;
    int e = posix_spawn(&pid, argv[0], &fa, nullptr, argv.data(), environ), status = -1;
    posix_spawn_file_actions_destroy(&fa);
    if (e) return -1;
    while (waitpid(pid, &status, 0) < 0)
        if (errno != EINTR) return -1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}
void rtc_remove(const string& dir, const std::vector<string>& files) {
    for (const string& f : files) {
        unlink(f.c_str());
        for (size_t at = f.rfind('/'); at != string::npos && at > dir.size(); at = f.rfind('/', at - 1))
            rmdir(f.substr(0, at).c_str());
    }
    rmdir(dir.c_str());
}
nvrtcResult rtc_copy(nvrtcProgram p, const string& text, char* to, size_t* size) {
    if (!p) return NVRTC_ERROR_INVALID_PROGRAM;
    if (!to && !size) return NVRTC_ERROR_INVALID_INPUT;
    if (size) *size = text.size() + 1;
    if (to) memcpy(to, text.c_str(), text.size() + 1);
    return NVRTC_SUCCESS;
}
}
extern "C" {
void __ftl_rtc_use(const char* compiler) { rtc_compiler = compiler ? compiler : ""; }
void __ftl_rtc_use_libraries(const char* option) { rtc_libraries = option; }
const char* nvrtcGetErrorString(nvrtcResult r) {
    switch (r) {
#define RTC_NAME(X) case X: return #X;
        RTC_NAME(NVRTC_SUCCESS) RTC_NAME(NVRTC_ERROR_OUT_OF_MEMORY) RTC_NAME(NVRTC_ERROR_PROGRAM_CREATION_FAILURE)
        RTC_NAME(NVRTC_ERROR_INVALID_INPUT) RTC_NAME(NVRTC_ERROR_INVALID_PROGRAM) RTC_NAME(NVRTC_ERROR_INVALID_OPTION)
        RTC_NAME(NVRTC_ERROR_COMPILATION) RTC_NAME(NVRTC_ERROR_BUILTIN_OPERATION_FAILURE)
        RTC_NAME(NVRTC_ERROR_NO_NAME_EXPRESSIONS_AFTER_COMPILATION)
        RTC_NAME(NVRTC_ERROR_NO_LOWERED_NAMES_BEFORE_COMPILATION) RTC_NAME(NVRTC_ERROR_NAME_EXPRESSION_NOT_VALID)
        RTC_NAME(NVRTC_ERROR_INTERNAL_ERROR) RTC_NAME(NVRTC_ERROR_TIME_FILE_WRITE_FAILED)
        RTC_NAME(NVRTC_ERROR_NO_PCH_CREATE_ATTEMPTED) RTC_NAME(NVRTC_ERROR_PCH_CREATE_HEAP_EXHAUSTED)
        RTC_NAME(NVRTC_ERROR_PCH_CREATE) RTC_NAME(NVRTC_ERROR_CANCELLED)
        RTC_NAME(NVRTC_ERROR_TIME_TRACE_FILE_WRITE_FAILED)
#undef RTC_NAME
    }
    return "unknown nvrtcResult";
}
nvrtcResult nvrtcVersion(int* major, int* minor) {
    if (!major || !minor) return NVRTC_ERROR_INVALID_INPUT;
    return *major = 13, *minor = 0, NVRTC_SUCCESS;
}
static const int rtc_archs[] = {70, 72, 75, 80, 86, 87, 88, 89, 90, 100, 101, 103, 120, 121};
nvrtcResult nvrtcGetNumSupportedArchs(int* n) {
    return n ? (*n = int(sizeof rtc_archs / sizeof *rtc_archs), NVRTC_SUCCESS) : NVRTC_ERROR_INVALID_INPUT;
}
nvrtcResult nvrtcGetSupportedArchs(int* to) {
    return to ? (memcpy(to, rtc_archs, sizeof rtc_archs), NVRTC_SUCCESS) : NVRTC_ERROR_INVALID_INPUT;
}

nvrtcResult nvrtcCreateProgram(nvrtcProgram* prog, const char* src, const char* name, int n, const char* const* headers,
                               const char* const* names) {
    if (!prog || !src || n < 0 || (n && (!headers || !names))) return NVRTC_ERROR_INVALID_INPUT;
    for (int i = 0; i < n; ++i)
        if (!headers[i] || !names[i]) return NVRTC_ERROR_INVALID_INPUT;
    auto* p = new _nvrtcProgram;
    p->source = src, p->name = name && *name ? name : "default_program";
    for (int i = 0; i < n; ++i) p->headers.push_back({names[i], headers[i]});
    *prog = p;
    return NVRTC_SUCCESS;
}
nvrtcResult nvrtcDestroyProgram(nvrtcProgram* prog) {
    if (!prog || !*prog) return NVRTC_ERROR_INVALID_PROGRAM;
    delete *prog;
    *prog = nullptr;
    return NVRTC_SUCCESS;
}
nvrtcResult nvrtcAddNameExpression(nvrtcProgram p, const char* const e) {
    if (!p) return NVRTC_ERROR_INVALID_PROGRAM;
    if (!e || !*e) return NVRTC_ERROR_INVALID_INPUT;
    if (p->compiled) return NVRTC_ERROR_NO_NAME_EXPRESSIONS_AFTER_COMPILATION;
    if (std::find(p->expressions.begin(), p->expressions.end(), e) == p->expressions.end()) p->expressions.push_back(e);
    return NVRTC_SUCCESS;
}
nvrtcResult nvrtcGetLoweredName(nvrtcProgram p, const char* const e, const char** to) {
    if (!p) return NVRTC_ERROR_INVALID_PROGRAM;
    if (!e || !to) return NVRTC_ERROR_INVALID_INPUT;
    if (!p->ok) return NVRTC_ERROR_NO_LOWERED_NAMES_BEFORE_COMPILATION;
    for (size_t i = 0; i < p->expressions.size(); ++i)
        if (p->expressions[i] == e && !p->lowered[i].empty()) return *to = p->lowered[i].c_str(), NVRTC_SUCCESS;
    return NVRTC_ERROR_NAME_EXPRESSION_NOT_VALID;
}
nvrtcResult nvrtcCompileProgram(nvrtcProgram p, int n, const char* const* options) {
    if (!p) return NVRTC_ERROR_INVALID_PROGRAM;
    if (n < 0 || (n && !options)) return NVRTC_ERROR_INVALID_INPUT;
    p->compiled = true, p->ok = false, p->log.clear(), p->ptx.clear(), p->lowered.assign(p->expressions.size(), {});
    std::vector<string> given;
    if (p->virtual_gpu = true; !rtc_options(n, options, given, p->virtual_gpu))
        return p->log = "nvrtc: unrecognized option " + given[0] + "\n", NVRTC_ERROR_INVALID_OPTION;
    string why, compiler = rtc_find_compiler(why);
    if (compiler.empty()) {
        p->log = "nvrtc: " + why + "\n";
        fprintf(stderr, "ftlc: nvrtcCompileProgram: %s\n", why.c_str());
        return NVRTC_ERROR_BUILTIN_OPERATION_FAILURE;
    }
    const char* tmp = getenv("TMPDIR");
    string dir = string(tmp && *tmp ? tmp : "/tmp") + "/ftlc-rtc-XXXXXX";
    if (!mkdtemp(dir.data()))
        return p->log = "nvrtc: cannot create the directory " + dir + "\n", NVRTC_ERROR_PROGRAM_CREATION_FAILURE;
    std::vector<string> files{dir + "/program.cu", dir + "/program.ptx", dir + "/log"};
    bool wrote = rtc_write(files[0], rtc_text(*p));
    for (auto& [name, body] : p->headers) {
        if (name.empty() || ("/" + name + "/").find("/../") != string::npos) {
            p->log = "nvrtc: the header name '" + name + "' leaves the program's directory\n";
            rtc_remove(dir, files);
            return NVRTC_ERROR_INVALID_INPUT;
        }
        files.push_back(dir + "/include/" + name);
        wrote &= rtc_write(files.back(), body);
    }
    std::vector<string> args{compiler, "--cuda-device-only", "-arch=sm_75", "-std=c++17", "-I" + dir + "/include"};
    if (!rtc_libraries.empty()) args.push_back(rtc_libraries);
    for (string& a : given) args.push_back(std::move(a));
    args.push_back(files[0]), args.push_back("-o"), args.push_back(files[1]);
    int status = wrote ? rtc_run(args, files[2]) : -1;
    if (wrote) read_file(files[2].c_str(), p->log);
    bool read = status == 0 && read_file(files[1].c_str(), p->ptx);
    rtc_remove(dir, files);
    const string include = dir + "/include/";
    for (size_t at; (at = p->log.find(include)) != string::npos;) p->log.erase(at, include.size());
    if (!wrote) return p->log = "nvrtc: cannot write to " + dir + "\n", NVRTC_ERROR_PROGRAM_CREATION_FAILURE;
    if (status < 0 || status == 127)
        return p->log += "nvrtc: cannot run " + compiler + "\n", NVRTC_ERROR_BUILTIN_OPERATION_FAILURE;
    if (status) {
        if (!p->log.empty()) return NVRTC_ERROR_COMPILATION;
        p->log = "nvrtc: " + compiler + " failed with status " + std::to_string(status) + "\n";
        return NVRTC_ERROR_INTERNAL_ERROR;
    }
    if (!read) return NVRTC_ERROR_INTERNAL_ERROR;
    if (!rtc_take_names(*p)) return NVRTC_ERROR_NAME_EXPRESSION_NOT_VALID;
    p->ok = true;
    return NVRTC_SUCCESS;
}
nvrtcResult nvrtcGetPTXSize(nvrtcProgram p, size_t* n) {
    return p && !p->ok ? NVRTC_ERROR_INVALID_PROGRAM : rtc_copy(p, p ? p->ptx : string(), nullptr, n);
}
nvrtcResult nvrtcGetPTX(nvrtcProgram p, char* to) {
    return p && !p->ok ? NVRTC_ERROR_INVALID_PROGRAM : rtc_copy(p, p ? p->ptx : string(), to, nullptr);
}
nvrtcResult nvrtcGetCUBINSize(nvrtcProgram p, size_t* n) {
    return p && p->ok && p->virtual_gpu && n ? (*n = 0, NVRTC_SUCCESS) : nvrtcGetPTXSize(p, n);
}
nvrtcResult nvrtcGetCUBIN(nvrtcProgram p, char* to) {
    return p && p->ok && p->virtual_gpu && to ? NVRTC_SUCCESS : nvrtcGetPTX(p, to);
}
nvrtcResult nvrtcGetLTOIRSize(nvrtcProgram p, size_t*) {
    return p ? NVRTC_ERROR_INVALID_INPUT : NVRTC_ERROR_INVALID_PROGRAM;
}
nvrtcResult nvrtcGetLTOIR(nvrtcProgram p, char*) { return p ? NVRTC_ERROR_INVALID_INPUT : NVRTC_ERROR_INVALID_PROGRAM; }
nvrtcResult nvrtcGetOptiXIRSize(nvrtcProgram p, size_t*) {
    return p ? NVRTC_ERROR_INVALID_INPUT : NVRTC_ERROR_INVALID_PROGRAM;
}
nvrtcResult nvrtcGetOptiXIR(nvrtcProgram p, char*) {
    return p ? NVRTC_ERROR_INVALID_INPUT : NVRTC_ERROR_INVALID_PROGRAM;
}
nvrtcResult nvrtcGetProgramLogSize(nvrtcProgram p, size_t* n) { return rtc_copy(p, p ? p->log : string(), nullptr, n); }
nvrtcResult nvrtcGetProgramLog(nvrtcProgram p, char* to) { return rtc_copy(p, p ? p->log : string(), to, nullptr); }
}
