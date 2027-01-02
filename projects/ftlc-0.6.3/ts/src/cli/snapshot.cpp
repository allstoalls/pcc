// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if !defined(__wasm__) && !defined(FTL_WIDE)
namespace Snapshot {
struct Entry {
    Str name;
    SourceFile* file;
};

struct Tail {
    char magic[8] = {'F', 'T', 'L', 'l', 'i', 'b', 's', '1'};
    u64 at = 0, size = 0, start = 0;
    Entry* files = nullptr;
    u32 ids[3] = {};
};

static constexpr u32 symbol_ids = u32(1) << 30;
static constexpr u64 page_size = 1 << 16;
static constexpr uptr room = uptr(64) << 20, base = (uptr(1) << 34) - room;
static Atomic::Uint32* const counters[] = {&next_node_block_id, &next_node_id, &next_symbol_block_id};
static char* place() { return reinterpret_cast<char*>(base); }

static int embed(const char* self, const char* to) {
    Tail tail;
    tail.start = start_of_arena;
    Parser::put_parser(
        Parser::get_parser());
    if (mmap(place(), room, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0) != place())
        return 1;
    use_arena(place(), room);
    tail.files = alloc_n<Entry>(usize(len(lib_files)));
    for (int i = 0; i < len(lib_files); ++i) {
        auto path = Str(lib_prefix) + "/" + lib_files[i].name;
        SourceFileParseOptions o{.file_name = RootedFilePath(path), .path_key = to_path_key(path)};
        tail.files[i] = {lib_files[i].name, Parser::parse_source_file(o, lib_files[i].text, ScriptKindTS)};
        tail.files[i].file->unchecked = true;
    }
    next_symbol_id.store(symbol_ids);
    for (int i = 0; i < len(lib_files); ++i)
        Binder::bind_source_file(tail.files[i].file);
    for (int i = 0; i < 3; ++i) tail.ids[i] = counters[i]->load();
    tail.size = (u64(tls_arena.cur - place()) + page_size - 1) & ~(page_size - 1);
    int in = open(self, O_RDONLY), out = open(to, O_WRONLY | O_CREAT | O_TRUNC, 0755);
    struct stat st;
    if (in < 0 || out < 0 || fstat(in, &st)) return 1;
    Slice<char> program = make_slice<char>(int((u64(st.st_size) + page_size - 1) & ~(page_size - 1)));
    memset(program.p, 0, usize(program.n));
    if (read(in, program.p, usize(st.st_size)) != st.st_size) return 1;
    tail.at = u64(program.n);
    auto put = [&](const void* p, usize n) { return write(out, p, n) == ssize_t(n); };
    return put(program.p, usize(program.n)) && put(place(), tail.size) && put(&tail, sizeof tail) && !close(out) ? 0
                                                                                                                 : 1;
}

static int open_program() { return open("/proc/self/exe", O_RDONLY | O_CLOEXEC); }

struct Libs : ReadyLibs {
    Tail tail;
    bool is_found = false;
    std::atomic<bool> is_loaded{false}, is_broken{false};
    BigThread loader;
    void find(bool shares) {
        Tail want;
        int fd = open_program();
        struct stat st;
        if (fd < 0) return;
        bool is_ours = !fstat(fd, &st)
            && pread(fd, &tail, sizeof tail, st.st_size - off_t(sizeof tail)) == ssize_t(sizeof tail)
            && !memcmp(tail.magic, want.magic, sizeof want.magic) && tail.start == start_of_arena;
        int flags = MAP_PRIVATE | MAP_FIXED | (shares ? 0 : MAP_ANONYMOUS);
        is_found = is_ours
            && mmap(place(), tail.size, PROT_READ | PROT_WRITE, flags, shares ? fd : -1, shares ? off_t(tail.at) : 0)
                == place();
        close(fd);
        if (!is_found) return;
        for (int i = 0; i < 3; ++i) counters[i]->add(tail.ids[i]);
        if (shares) is_loaded = true;
        else madvise(place(), tail.size, MADV_HUGEPAGE);
    }
    void read() {
        constexpr u64 part = u64(2) << 20;
        auto wg = new_work_group(0);
        for (u64 at = 0; at < tail.size; at += part)
            wg->queue(own([this, at] {
                auto n = min(part, tail.size - at);
                int fd = open_program();
                if (fd < 0 || pread(fd, place() + at, n, off_t(tail.at + at)) != ssize_t(n)) is_broken = true;
                close(fd);
            }));
        wg->run_and_wait();
        is_loaded = true;
    }
    void start_loading() override {
        if (thread_count() < 6) return;
        find(false);
        if (is_found && !loader.start(own([this] { read(); }))) read();
    }
    SourceFile* get(RootedFilePath name) {
        while (!is_loaded) std::this_thread::yield();
        for (int i = 0; i < len(lib_files) && !is_broken; ++i)
            if (tail.files[i].file->file_name() == name) return tail.files[i].file;
        return nullptr;
    }
    Compiler::CompilerHost* under(Compiler::CompilerHost* host) override {
        if (!is_found) find(true);
        if (!is_found) return host;
        return create(LibHost(host, own([this](auto* host, auto& options) -> SourceFile* {
                                  auto file = get(options.file_name);
                                  return file ? file : host->get_source_file(options);
                              })));
    }
};

static Libs libs;

}
#endif
