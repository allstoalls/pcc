// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if !defined(__wasm__)
#include <sys/wait.h>
#ifdef __linux__
#include <sys/inotify.h>
#endif
namespace Watching {
struct Shared {
    static constexpr usize capacity = usize(1) << 30;
    usize size;
    char bytes[1];
};

static void status(Io::Writer& out, bool pretty, Message* message, Slice<Any> args = nullptr) {
    char now[32];
    time_t t = time(nullptr);
    strftime(now, sizeof now, "%I:%M:%S %p", localtime(&t));
    out.write_string(Fmt::sprintf(pretty ? Str("[\033[90m%s\033[0m] %s\n\n") : Str("%s - %s\n\n"),
                                  Args(Str(now, int(strlen(now))), message->localize(args))));
}

#ifdef __linux__
struct Events {
    int fd = inotify_init1(IN_CLOEXEC);
    bool is_complete = fd >= 0;
    Collections::Set<Str> folders, names;
    Collections::Set<int> listed;
    Collections::Set<Str> unfinished;
    void add(Str folder, Str name) {
        for (;; name = get_base_file_name(folder), folder = get_directory_path(folder)) {
            if (name.n) names.add(name);
            if (name.n && folders.has(folder)) return;
            folders.add(folder);
            int id = inotify_add_watch(fd, OsFS::z(folder),
                                       IN_CLOSE_WRITE | IN_MODIFY | IN_CREATE | IN_DELETE | IN_MOVE | IN_DELETE_SELF
                                           | IN_MOVE_SELF | IN_ONLYDIR);
            if (id >= 0 && !name.n) listed.add(id);
            is_complete &= id >= 0 || errno == ENOENT || errno == ENOTDIR || errno == EACCES;
            if (id >= 0 || folder.n <= 1) return;
        }
    }
    void add_all(Saved::FS& fs) {
        char buf[PATH_MAX];
        for (auto& [question, path, _] : fs.asked) {
            if (question == Saved::Listing) add(path, "");
            else add(get_directory_path(path), get_base_file_name(path));
            if (question == Saved::Content && readlink(OsFS::z(path), buf, sizeof buf) > 0) {
                Str target = fs.of.realpath(RootedPath(path));
                add(get_directory_path(target), get_base_file_name(target));
            }
        }
    }
    bool read() {
        alignas(inotify_event) char buf[1 << 14];
        auto n = ::read(fd, buf, sizeof buf);
        bool matters = false;
        for (char *p = buf, *end = buf + n; p < end;) {
            auto e = reinterpret_cast<inotify_event*>(p);
            p += sizeof *e + e->len;
            Str name(e->name, e->len ? int(strlen(e->name)) : 0), key = Strconv::itoa(e -> wd) + "/" + name;
            if (e->mask & (IN_CREATE | IN_MODIFY)) unfinished.add(key);
            if (e->mask & (IN_CLOSE_WRITE | IN_DELETE | IN_MOVED_FROM)) unfinished.delete_(key);
            matters |= !name.n || listed.has(e->wd) || names.has(name);
        }
        return matters;
    }
    int pause() { return len(unfinished.m) ? 12 : int(Saved::FS::same_time() / 1000000) + 2; }
};
#else
struct Events {
    int fd = -1;
    bool is_complete = false;
    void add_all(Saved::FS&) {}
    bool read() { return false; }
    int pause() { return 12; }
};
#endif
static void wait(Events& events, int parent, bool has_news) {
    double began = has_news ? Compiler::seconds() : 0;
    for (;;) {
        pollfd p[]{{parent, POLLIN, 0}, {events.fd, POLLIN, 0}};
        int n = poll(p, 2, began ? events.pause() : events.is_complete ? -1 : 500);
        if (p[0].revents) _exit(0);
        if (!n || began && Compiler::seconds() - began > 1) return;
        if (p[1].revents && events.read() && !began) began = Compiler::seconds();
    }
}

static int run(Vfs::FS& disk, FdWriter& out, CompilerOptions* options, bool pretty, Func<int(Saved::FS&)> check) {
    auto shared = static_cast<Shared*>(
        mmap(nullptr, Shared::capacity, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0));
    int alive[2];
    if (shared == MAP_FAILED || pipe(alive)) fail("--watch: no memory or no files left");
    bool clears = options->preserve_watch_output != TSTrue && options->extended_diagnostics != TSTrue
        && options->diagnostics != TSTrue;
    auto cycle = [&] {
        Saved::FS fs(disk);
        bool is_first = !shared->size;
        if (!is_first) {
            fs.load(Str(shared->bytes, int(shared->size)));
            Events events;
            events.add_all(fs);
            bool has_news = fs.changed();
            wait(events, alive[0], has_news);
            if (!has_news && !fs.changed()) return 0;
        }
        fs.is_watched = true;
        fs.on_start = own([&, is_first] {
            if (clears) out.write_string("\033[2J\033[3J\033[H");
            status(
                out, pretty,
                is_first ? Starting_compilation_in_watch_mode : File_change_detected_Starting_incremental_compilation);
            shared->size = 1;
        });
        int code = check(fs);
        if (!shared->size) return code;
        if (fs.errors == 1) status(out, pretty, Found_1_error_Watching_for_file_changes);
        else status(out, pretty, Found_0_errors_Watching_for_file_changes, Args(fs.errors));
        out.flush();
        fs.learn_all();
        auto bytes = fs.bytes();
        if (usize(bytes.n) > Shared::capacity - sizeof(Shared)) fail("--watch: the project is too large");
        memcpy(shared->bytes, bytes.p, usize(bytes.n));
        shared->size = usize(bytes.n);
        return code;
    };
    for (;;) {
        int state = 0;
        pid_t child = fork();
        if (child < 0) fail("--watch: cannot start another process");
        if (!child) {
            close(alive[1]);
            _exit(cycle());
        }
        while (waitpid(child, &state, 0) < 0 && errno == EINTR) {}
        int code = WIFEXITED(state) ? WEXITSTATUS(state) : failed_exit_code;
        if (!shared->size || code == failed_exit_code || out.error) return code;
    }
}

}
#endif
