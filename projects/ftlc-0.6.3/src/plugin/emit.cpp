// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include "plugin/emit.h"
#include "support/diag.h"

namespace Ftl::Plugin {

namespace {

constexpr StringView manifest_name = ".ftlc-outputs";
constexpr StringView manifest_header = "ftlc-outputs 1";

const char* bad_output_path(StringView p) {
    if (p.empty()) return "an empty path";
    if (p[0] == '/') return "an absolute path";
    for (char c : p)
        if (u8(c) < 0x20 || c == 0x7f) return "a control character in the path";
    for (usize at = 0; at <= p.size();) {
        usize slash = min(p.find('/', at), p.size());
        StringView c = p.substr(at, slash - at);
        if (c.empty()) return "an empty path component";
        if (c == "..") return "a `..` component";
        if (c == ".") return "a `.` component";
        if (c.size() > 255) return "a path component longer than 255 bytes";
        at = slash + 1;
    }
    if (p == manifest_name) return "the manifest's name";
    return nullptr;
}

String hex_hash(StringView bytes) {
    u64 h = fnv1a(bytes);
    char buf[17];
    for (int i = 15; i >= 0; --i, h >>= 4) buf[i] = "0123456789abcdef"[h & 15];
    buf[16] = 0;
    return buf;
}

const char* why(int e) { return e == ELOOP ? "a symlink is in the way" : std::strerror(e); }

bool read_file(const String& path, String& out) { return read_regular_file(path, out, O_NOFOLLOW | O_NONBLOCK); }

bool is_symlink(const String& path) {
    struct stat st;
    return lstat(path.c_str(), &st) == 0 && S_ISLNK(st.st_mode);
}

bool through_symlink(const String& dir, StringView rel) {
    for (usize at = 0;;) {
        usize slash = rel.find('/', at);
        if (is_symlink(dir + "/" + String(rel.substr(0, slash)))) return true;
        if (slash == StringView::npos) return false;
        at = slash + 1;
    }
}

SrcLoc loc_of(const Pos& p) { return p ? SrcLoc{p.loc_line, p.col} : SrcLoc{}; }

void report(DiagSeverity sev, String msg, const Pos& at = {}) {
    Diagnostic g;
    g.loc = loc_of(at);
    g.message = std::move(msg);
    g.severity = sev;
    diag_report(std::move(g));
}

bool make_dirs(const String& dir) {
    for (usize at = 1; at <= dir.size(); ++at) {
        if (at < dir.size() && dir[at] != '/') continue;
        String d = dir.substr(0, at);
        struct stat st;
        String problem;
        if (stat(d.c_str(), &st) == 0) {
            if (!S_ISDIR(st.st_mode)) problem = "'" + d + "' is not a directory";
        } else if (mkdir(d.c_str(), 0777) != 0 && errno != EEXIST) {
            problem = std::strerror(errno);
        }
        if (!problem.empty()) {
            report(DiagSeverity::Error, "cannot create the plugin output directory '" + dir + "': " + problem);
            return false;
        }
    }
    return true;
}

bool make_parents(const String& dir, StringView rel) {
    for (usize slash = rel.find('/'); slash != StringView::npos; slash = rel.find('/', slash + 1)) {
        String d = dir + "/" + String(rel.substr(0, slash));
        struct stat st;
        String problem;
        if (lstat(d.c_str(), &st) == 0) {
            if (S_ISLNK(st.st_mode)) problem = "'" + d + "' is a symlink";
            else if (!S_ISDIR(st.st_mode)) problem = "'" + d + "' is not a directory";
        } else if (mkdir(d.c_str(), 0777) != 0) {
            problem = "cannot create '" + d + "': " + std::strerror(errno);
        }
        if (!problem.empty()) {
            report(DiagSeverity::Error, "cannot write '" + dir + "/" + String(rel) + "': " + problem);
            return false;
        }
    }
    return true;
}

struct Entry {
    String hash, path;
};

bool read_manifest(const String& file, Vec<Entry>& entries) {
    String text;
    if (!read_file(file, text)) return false;
    StringView s = text;
    usize nl = s.find('\n');
    if (nl == StringView::npos || s.substr(0, nl) != manifest_header) return false;
    s.remove_prefix(nl + 1);
    while (!s.empty()) {
        nl = s.find('\n');
        if (nl == StringView::npos) return false;
        StringView line = s.substr(0, nl);
        s.remove_prefix(nl + 1);
        if (line.size() < 18 || line[16] != ' ') return false;
        for (char c : line.substr(0, 16))
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
        entries.push_back({String(line.substr(0, 16)), String(line.substr(17))});
    }
    return true;
}

}

void run_emitters(const Vec<const Plugin*>& emitters, const Program& p, Vec<Emitted>& out) {
    for (const Plugin* pl : emitters) {
        Files f;
        f.plugin = pl;
        pl->emit(p, f);
        for (Message& m : f.messages)
            if (m.severity != Severity::Note)
                m.text = "plugin " + String(pl->name) + ": emitter: " + m.text, m.fixit.clear(), m.len = 0;
        report(pl, f.messages, {});
        for (Files::File& file : f.files) {
            if (const char* bad = bad_output_path(file.path)) {
                report(DiagSeverity::Error,
                       "plugin " + String(pl->name) + ": emitter: refused output path '" + file.path + "' (" + bad + ")",
                       file.at);
                continue;
            }
            out.push_back({pl, std::move(file.path), std::move(file.bytes), file.at});
        }
    }
    auto begin = out.begin();
    std::stable_sort(begin, out.end(), [](const Emitted& a, const Emitted& b) { return a.path < b.path; });
    auto by = [](const Emitted& e) { return "plugin " + String(e.plugin->name); };
    for (auto it = begin; it != out.end(); ++it) {
        if (it != begin && it->path == it[-1].path)
            report(DiagSeverity::Error, "output file '" + it->path + "' is written twice (by " + by(it[-1])
                                            + (it->plugin == it[-1].plugin ? "" : " and " + by(*it)) + ")",
                   it->at);
        for (usize slash = it->path.find('/'); slash != String::npos; slash = it->path.find('/', slash + 1)) {
            StringView dir = StringView(it->path).substr(0, slash);
            auto d = std::lower_bound(begin, out.end(), dir, [](const Emitted& e, StringView k) { return e.path < k; });
            if (d != out.end() && d->path == dir) {
                report(DiagSeverity::Error,
                       "output file '" + d->path + "' is also the directory of '" + it->path + "' (" + by(*it) + ")",
                       it->at);
                break;
            }
        }
    }
}

void write_outputs(const String& dir, const Vec<Emitted>& files, bool trace, Vec<String>& written) {
    String manifest = dir + "/" + String(manifest_name);
    Vec<Entry> old, now;
    bool have_old = read_manifest(manifest, old);
    if (files.empty() && !have_old) return;
    if (!files.empty() && !make_dirs(dir)) return;

    auto emitted = [&](const String& p) {
        auto it = std::lower_bound(files.begin(), files.end(), p,
                                   [](const Emitted& f, const String& k) { return f.path < k; });
        return it != files.end() && it->path == p;
    };
    for (const Entry& e : old) {
        if (bad_output_path(e.path) || emitted(e.path) || through_symlink(dir, e.path)) continue;
        String path = dir + "/" + e.path, bytes;
        if (!read_file(path, bytes)) continue;
        if (hex_hash(bytes) != e.hash) {
            report(DiagSeverity::Warning, "'" + path
                                              + "' was edited after FTLC wrote it, so it is kept, though no plugin writes "
                                                "it now");
            continue;
        }
        if (unlink(path.c_str()) != 0) {
            report(DiagSeverity::Warning, "cannot remove '" + path + "', which no plugin writes now: "
                                              + std::strerror(errno) + " (still listed: the next build tries again)");
            now.push_back(e);
            continue;
        }
        if (trace) std::fprintf(stderr, "plugin output removed: %s\n", path.c_str());
        for (usize slash = e.path.rfind('/'); slash != String::npos && slash > 0; slash = e.path.rfind('/', slash - 1))
            if (rmdir((dir + "/" + e.path.substr(0, slash)).c_str()) != 0) break;
    }

    for (const Emitted& f : files) {
        String path = dir + "/" + f.path, bytes;
        bool parents = make_parents(dir, f.path);
        bool same = parents && read_file(path, bytes) && bytes == f.bytes;
        if (int err = same ? 0 : parents ? write_file_atomically(path, f.bytes) : -1) {
            if (err > 0) report(DiagSeverity::Error, "cannot write '" + path + "': " + why(err));
            for (const Entry& e : old)
                if (e.path == f.path) now.push_back(e);
            continue;
        }
        if (trace) std::fprintf(stderr, "plugin %s: emit %s%s\n", f.plugin->name, path.c_str(), same ? " (unchanged)" : "");
        now.push_back({hex_hash(f.bytes), f.path});
        written.push_back(std::move(path));
    }

    sort(now, [](const Entry& a, const Entry& b) { return a.path < b.path; });
    String text = String(manifest_header) + "\n", bytes;
    for (const Entry& e : now) text += e.hash + " " + e.path + "\n";
    if (now.empty()) {
        unlink(manifest.c_str());
    } else if (!(read_file(manifest, bytes) && bytes == text)) {
        if (int err = write_file_atomically(manifest, text))
            report(DiagSeverity::Error, "cannot write '" + manifest + "': " + why(err));
    }
}

}
