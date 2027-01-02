// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Saved {
enum Question { IsDirectory, IsFile, Listing, RealPath, Content, Output, QuestionCount };

struct Writer : Strings::Builder {
    template <class T> void put(T v) { write_string({reinterpret_cast<const char*>(&v), int(sizeof v)}); }
    void text(Str s) {
        put(s.n);
        write_string(s);
    }
};

struct Reader {
    Str rest;
    Str take(int n) {
        Str s = rest.to(n);
        rest = rest.from(n);
        return s;
    }
    template <class T> T get() {
        T v;
        memcpy(&v, take(sizeof v).p, sizeof v);
        return v;
    }
    Str text() { return take(get<int>()); }
};

static const Slice<Str> extensions =
    slice_of<Str>("ts", "js", "tsx", "jsx", "json");
struct FS : Vfs::FS {
    Vfs::FS& of;
    Str file, name, key;
    Collections::SyncMap<Str, u64> seen[QuestionCount];
    Collections::SyncMap<Str, Vfs::Entries> listings;
    Slice<Str> output_folders;
    Collections::Set<Str> outputs;
    Slice<Xxh3::Uint128> known;
    Collections::Set<Xxh3::Uint128> clean;
    Slice<Xxh3::Uint128> keys;
    struct Shape {
        Xxh3::Uint128 outside, id;
        Xxh3::Uint128 declarations{}, context{};
    };
    HashMap<Str, Shape> shapes = make_map<Str, Shape>();
    struct Written {
        Xxh3::Uint128 outside, context, declarations;
    };
    Slice<Written> written;
    Compiler::KeyMaker* maker{};
    u64 others = 0;
    Slice<int> assumed;
    HashMap<Xxh3::Uint128, Str> failed = make_map<Xxh3::Uint128, Str>();
    struct Asked {
        Question q;
        Str path;
        u64 answer;
    };
    Slice<Asked> asked;
    Str old_key, output;
    int errors = 0;
    int code = 0;
    bool is_build = false, is_forced = false;
    bool is_watched = false;
    Func<void()> on_start;
    FS(Vfs::FS& of) : of(of) {}
    void open(Str config, Slice<Str> args, bool pretty) {
        static const Str self = FTL_TS_VERSION + Str(" ") + Strconv::format_uint(stamp_of(own_path()), 16);
        name = Strings::trim_suffix(get_base_file_name(config), ".json") + ".ftl.tsbuildinfo";
        file = get_directory_path(config) + Str("/") + name;
        key = Strings::join(slice_of<Str>(self, pretty ? Str("pretty") : Str(), Strings::join(args, "\n")), "\n");
    }
    template <class T> T note(Question q, Str path, T answer, u64 hash) {
        if (!OsFS::bundled(path)) seen[q].store(path, hash);
        return answer;
    }
    u64 hash_of_listing(Str folder, const Vfs::Entries& e) {
        u64 h = 1;
        auto matters = [&](Str f) {
            return f != name && !outputs.has(folder + "/" + f)
                && Core::some(extensions, [&](Str e) { return Strings::has_suffix(f, e); });
        };
        for (auto& f : e.files)
            if (matters(f)) h = hash_all(h, f, e.symlinks.has(f));
        for (auto& d : e.directories)
            if (!Slices::contains(output_folders, folder + "/" + d)) h = hash_all(h, d, 2, e.symlinks.has(d));
        return h;
    }
    static i64 same_time() {
        static const i64 tick = [] {
            timespec t{.tv_sec = 0, .tv_nsec = 10000000};
#ifdef CLOCK_REALTIME_COARSE
            clock_getres(CLOCK_REALTIME_COARSE, &t);
#endif
            return i64(t.tv_nsec) + 500000;
        }();
        return tick;
    }
    static u64 stamp_of(Str path) {
        struct stat st;
        if (is_network_path(path) || stat(OsFS::z(path), &st)) return 0;
        timespec now;
        clock_gettime(CLOCK_REALTIME, &now);
        auto ns = [](const timespec& t) { return i64(t.tv_sec) * 1000000000 + t.tv_nsec; };
        if (ns(st.st_ctim) > ns(now) - same_time()) return u64(ns(now)) | 1;
        return hash_all(i64(st.st_size), ns(st.st_mtim), ns(st.st_ctim), u64(st.st_ino), u64(st.st_dev)) & ~u64(1);
    }
    bool directory_exists(RootedDirectoryPath p) override {
        bool is = of.directory_exists(p);
        return note(IsDirectory, p, is, is);
    }
    bool file_exists(RootedFilePath p) override {
        bool is = of.file_exists(p);
        return note(IsFile, p, is, is);
    }
    Vfs::Entries get_accessible_entries(RootedDirectoryPath p) override {
        auto entries = of.get_accessible_entries(p);
        note(Listing, p, 0, 0);
        listings.store(p, entries);
        return entries;
    }
    RootedPath realpath(RootedPath p) override {
        auto path = of.realpath(p);
        return note(RealPath, p, path, hash_of(Str(path)));
    }
    Tup2<Str, bool> read_file(RootedFilePath p) override {
        auto stamp = stamp_of(p);
        return note(Content, p, of.read_file(p), stamp);
    }
    void expect(RootedFilePath p) override { of.expect(p); }
    u64 ask(Question q, Str path) {
        switch (q) {
            case IsDirectory: return of.directory_exists(RootedDirectoryPath(path));
            case IsFile: case Output: return of.file_exists(RootedFilePath(path));
            case Listing: return hash_of_listing(path, of.get_accessible_entries(RootedDirectoryPath(path)));
            case RealPath: return hash_of(Str(of.realpath(RootedPath(path)))); default: return stamp_of(path);
        }
    }
    bool load(Str bytes) {
        Reader r{bytes};
        if (r.rest.n < 32) return false;
        if (auto hash = r.get<Xxh3::Uint128>(); !(Xxh3::hash_string128(r.rest) == hash)) return false;
        known = make_slice<Xxh3::Uint128>(r.get<int>());
        for (auto& k : known) clean.add(k = r.get<Xxh3::Uint128>());
        for (int n = r.get<int>(); n > 0; --n) {
            auto k = r.get<Xxh3::Uint128>();
            failed.set(k, r.text());
        }
        old_key = r.text();
        if (Str folders = r.text(); folders.n) output_folders = Strings::split(folders, "\n");
        code = r.get<int>();
        output = r.text();
        asked = make_slice<Asked>(r.get<int>());
        Str last;
        for (auto& a : asked) {
            a.q = r.get<Question>();
            a.answer = r.get<u64>();
            Str same = last.to(r.get<int>());
            last = a.path = same + r.text();
            if (a.q == Output) outputs.add(last);
        }
        for (int n = r.rest.n ? r.get<int>() : 0; n > 0; --n) {
            auto path = r.text();
            shapes.set(path, r.get<Shape>());
        }
        for (int n = r.rest.n ? r.get<int>() : 0; n > 0; --n) written.push(r.get<Written>());
        return true;
    }
    bool changed() {
        std::atomic<bool> differs{false};
        auto wg = new_work_group(0);
        static constexpr int part = 500;
        auto compare = [&](int from) {
            for (int i = from; i < min(from + part, len(asked)) && !differs; ++i)
                if (ask(asked[i].q, asked[i].path) != asked[i].answer) differs = true;
        };
        for (int i = 0; i < len(asked); i += part) wg->queue(own([&compare, i] { compare(i); }));
        wg->run_and_wait();
        return differs;
    }
    static Xxh3::Uint128 with_declarations(Xxh3::Uint128 key) { return {.hi = key.hi ^ 1, .lo = key.lo}; }
    static void put(Writer& w, SourceFile* file, Diagnostic* error) {
        auto at = error->file();
        w.text(at && at != file ? Str(at->file_name()) : Str());
        if (at && at != file) w.put(Xxh3::hash_string128(at->text()));
        w.put(error->loc());
        w.put(error->code());
        w.put(error->category());
        w.text(error->localize());
        for (auto& more : {error->message_chain(), error->related_information()}) {
            w.put(len(more));
            for (auto e : more) put(w, file, e);
        }
    }
    static Diagnostic* get(Reader& r, SourceFile* file, Compiler::Program* program) {
        auto at = file;
        if (Str other = r.text(); other.n) {
            auto hash = r.get<Xxh3::Uint128>();
            at = program->get_source_file(RootedFilePath(other));
            if (!at || !(Xxh3::hash_string128(at->text()) == hash)) return nullptr;
        }
        auto loc = r.get<TextRange>();
        auto message = create(Message{.code_ = r.get<i32>(), .category_ = r.get<Category>()});
        message->text = r.text();
        auto error = new_diagnostic(at, loc, message, nullptr);
        for (auto more : {&error->message_chain_, &error->related_information_})
            for (int n = r.get<int>(); n > 0; --n)
                if (auto e = get(r, file, program)) more->push(e);
                else return nullptr;
        return error;
    }
    void skip_known(Compiler::Program* program) {
        others = hash_of(key);
        seen[Content].range([&](Str path, u64 stamp) {
            if (!program->get_source_file(RootedFilePath(path))) others += hash_all(path, stamp);
            return true;
        });
        maker =
            create<Compiler::KeyMaker>(Compiler::KeyMaker{.program = program, .files = program->get_source_files()});
        maker->read_files();
        for (auto [i, file] : enumerate(maker->files)) {
            auto [last, ok] = shapes.find(file->file_name());
            if (!ok || !can_compare(file)) continue;
            if (!(last.outside == maker->outside[i])) {
                if (last.declarations == Xxh3::Uint128{}) continue;
                assumed.push(i);
            }
            maker->shape[i] = last.id;
        }
        make_keys();
        mark_known(program);
        if (len(asked) || is_watched) program->find_more_to_check = own([this, program] { return find_more(program); });
    }
    static bool can_compare(SourceFile* file) {
        return !file->is_declaration_file && !file->is_js() && !is_json_source_file(file) && !file->has_expandos
            && !Compiler::KeyMaker::concerns_all(file);
    }
    void make_keys() {
        for (bool is_settled = false; !is_settled;) {
            keys = maker->make(others);
            auto left = Core::filter(
                assumed, [&](int i) { return shapes[maker->files[i]->file_name()].context == maker->all[i]; });
            for (int i : assumed)
                if (!Slices::contains(left, i)) maker->shape[i] = maker->outside[i];
            is_settled = len(left) == len(assumed);
            assumed = left;
        }
    }
    Xxh3::Uint128 declarations_of(Compiler::Program* program, int i) {
        auto& outside = maker->outside[i];
        auto& context = maker->all[i];
        for (auto& w : written)
            if (w.outside == outside && w.context == context) return w.declarations;
        auto declarations = write_declarations(program, i);
        written.push({outside, context, declarations});
        return declarations;
    }
    Xxh3::Uint128 write_declarations(Compiler::Program* program, int i) {
        auto file = maker->files[i];
        Str text = Emit::declarations_of(program->checker_pool->file_associations[file], file);
        return text.n ? Xxh3::hash_string128(text) : Xxh3::Uint128{};
    }
    bool find_more(Compiler::Program* program) {
        int count = len(assumed);
        assumed = Core::filter(assumed, [&](int i) {
            auto last = shapes[maker->files[i]->file_name()];
            bool is_same = last.declarations == declarations_of(program, i);
            if (!is_same) maker->shape[i] = maker->outside[i];
            return is_same;
        });
        if (len(assumed) == count) return false;
        make_keys();
        for (auto file : maker->files) file->is_checked = file->is_checked || !file->is_known;
        mark_known(program);
        return true;
    }
    void mark_known(Compiler::Program* program) {
        bool declarations = program->options()->get_emit_declarations();
        for (auto [i, file] : enumerate(maker->files)) {
            if (file->is_checked) {
                file->is_known = true;
                continue;
            }
            file->errors = nullptr;
            file->is_known = clean.has(keys[i]);
            file->known_declarations = file->is_known && (!declarations || clean.has(with_declarations(keys[i])));
            if (Reader r{failed[keys[i]]}; r.rest.n) {
                while (r.rest.n)
                    if (auto error = get(r, file, program)) file->errors.push(error);
                    else break;
                file->is_known = !r.rest.n;
                if (r.rest.n) file->errors = nullptr;
            }
        }
    }
    void learn(Compiler::Program* program, Slice<Diagnostic*> found) {
        auto options = program->options();
        output_folders = nullptr;
        for (Str folder : {Str(options->out_dir), Str(options->declaration_dir)})
            if (folder.n > 1 && !Strings::has_prefix(file, folder + "/")) output_folders.push(folder);
        Slice<Xxh3::Uint128> good;
        failed = make_map<Xxh3::Uint128, Str>();
        for (auto [i, file] : enumerate(program->get_source_files())) {
            if (!file->is_known && (!program->types_checked || program->skip_type_checking(file))) continue;
            if (len(file->errors)) {
                Writer w;
                for (auto error : file->errors) put(w, file, error);
                failed.set(keys[i], copy_str(w.view()));
                continue;
            }
            good.push(keys[i]);
            if (file->known_declarations || !len(found)) good.push(with_declarations(keys[i]));
        }
        Collections::Set<Xxh3::Uint128> is_new;
        for (auto& k : good) is_new.add(k);
        learn_shapes(program);
        for (auto& k : known)
            if (len(good) < 8 * len(keys) && !is_new.has(k)) good.push(k);
        known = good;
    }
    void learn_shapes(Compiler::Program* program) {
        if (!program->types_checked || !len(asked)) return;
        constexpr int many = 16;
        Collections::Set<Str> edited;
        for (auto& a : asked)
            if (a.q == Content && seen[Content].load(a.path).a != a.answer) edited.add(a.path);
        Slice<int> is_new;
        for (auto [i, file] : enumerate(maker->files)) {
            auto [last, ok] = shapes.find(file->file_name());
            if (can_compare(file) && (ok ? !(last.context == maker->all[i]) : edited.has(file->file_name())))
                is_new.push(i);
        }
        for (int i : assumed) {
            auto shape = shapes[maker->files[i]->file_name()];
            written.push({shape.outside, shape.context, shape.declarations});
            shape.outside = maker->outside[i];
        }
        for (int i : is_new) {
            Shape shape{.outside = maker->outside[i], .id = maker->shape[i], .context = maker->all[i]};
            if (len(is_new) <= many && !is_watched) shape.declarations = declarations_of(program, i);
            shapes.set(maker->files[i]->file_name(), shape);
        }
    }
    void learn_all() {
        if (!maker || !maker->program->types_checked) return;
        auto is_missing = Core::map<SourceFile*, bool>(maker->files, [&](SourceFile* file) {
            auto [last, ok] = shapes.find(file->file_name());
            return can_compare(file) && (!ok || last.declarations == Xxh3::Uint128{});
        });
        auto found = make_slice<Xxh3::Uint128>(len(maker->files));
        auto pool = maker->program->checker_pool;
        pool->for_each_checker_parallel([&](int, Checker::Checker* c) {
            for (auto [i, file] : enumerate(maker->files))
                if (is_missing[i] && pool->file_associations[file] == c)
                    found[i] = write_declarations(maker->program, i);
        });
        for (auto [i, file] : enumerate(maker->files))
            if (is_missing[i])
                shapes.set(file->file_name(), {maker->outside[i], maker->shape[i], found[i], maker->all[i]});
    }
    static constexpr int parts = 8;
    void write_answers(Question q, int part, Writer& w) {
        Slice<Str> paths;
        seen[q].range([&](Str path, u64) {
            if (int(hash_of(Str(get_directory_path(path))) % parts) == part) paths.push(path);
            return true;
        });
        Slices::sort(paths);
        Str last;
        for (auto path : paths) {
            int same = 0;
            while (same < min(last.n, path.n) && last[same] == path[same]) same++;
            w.put(q);
            w.put(q == Listing ? hash_of_listing(path, listings.load(path).a) : seen[q].load(path).a);
            w.put(same);
            w.text(path.from(same));
            last = path;
        }
    }
    Str bytes() {
        Writer w;
        w.put(len(known));
        for (auto& k : known) w.put(k);
        w.put(len(failed));
        for (auto [k, errors_of_file] : failed) {
            w.put(k);
            w.text(errors_of_file);
        }
        w.text(key);
        w.text(Strings::join(output_folders, "\n"));
        w.put(code);
        w.text(output);
        int count = 0;
        Writer answers[QuestionCount][parts];
        auto wg = new_work_group(0);
        for (int q = 0; q < QuestionCount; ++q) {
            count += seen[q].size();
            for (int part = 0; part < parts; ++part)
                wg->queue(own([this, q, part, &to = answers[q][part]] { write_answers(Question(q), part, to); }));
        }
        wg->run_and_wait();
        w.put(count);
        for (auto& of_question : answers)
            for (auto& part : of_question) w.write_string(part.view());
        w.put(len(shapes));
        for (auto [path, shape] : shapes) {
            w.text(path);
            w.put(shape);
        }
        if (len(written) > 64) written = written.from(len(written) - 64);
        w.put(len(written));
        for (auto& declarations : written) w.put(declarations);
        auto hash = Xxh3::hash_string128(w.view());
        return Str(reinterpret_cast<const char*>(&hash), int(sizeof hash)) + w.view();
    }
    void save() {
        int fd = ::open(OsFS::z(file), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
        if (fd < 0) return;
        FdWriter to(fd);
        to.is_text = false;
        to.write_string(bytes());
        to.flush();
        close(fd);
    }
};

}
