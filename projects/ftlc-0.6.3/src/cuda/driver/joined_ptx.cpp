// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct JoinedPtx {
    Vec<StringView> parts;
    UnorderedSet<String> names;
    Vec<String> host_names;
    UnorderedMap<String, StringView> file_kernels;
    Vec<String> renamed;
    Vec<StringView> files;
    bool several = false;
    static constexpr const char* off = "FTLC_CUDA_TOGETHER";
};
JoinedPtx joined_ptx;

void say_compiled_again(StringView files, StringView why) {
    if (link_warns())
        Ftl::diag_driver_message(false, std::format("the link compiles the device code of {} again: {}", files, why));
}

struct PtxJoiner {
    using Pieces = UnorderedMap<StringView, StringView>;
    using PieceView = Ftl::Ptx::PieceView;

    struct File {
        const Unit& unit;
        UnorderedSet<StringView> own;
        StringView mark;
        Pieces pieces;
        Pieces marked;
    };

    JoinedPtx joined;
    u32 version = 0;
    Vec<Vec<PieceView>> texts;
    UnorderedSet<StringView> own;
    UnorderedMap<String, u32> first_file;
    Pieces constants, before;
    UnorderedSet<String> shared;
    UnorderedSet<StringView> once;

    static StringView first_line(StringView ptx) { return ptx.substr(0, ptx.find('\n')); }
    static StringView head_of(StringView text) { return text.substr(0, text.find('(')); }
    static bool is_kernel(StringView text) { return head_of(text).contains(".entry"); }
    static bool is_function(StringView text) { return head_of(text).contains(".func"); }
    static bool is_constant(StringView text) { return text.ends_with("// const\n"); }

    static bool cannot_join(const Unit& u, StringView why) {
        Ftl::Cuda::explain_link(std::format("compiles the device code of all files again: '{}': {}", u.path, why));
        return false;
    }

    static void each_name(StringView text, auto&& f) {
        auto in_name = [](char c) { return std::isalnum(static_cast<unsigned char>(c)) || c == '_' || c == '$'; };
        for (usize from = 0, end; from < text.size(); from = end + 1) {
            for (end = from; end < text.size() && in_name(text[end]);) ++end;
            const char before = from ? text[from - 1] : ' ', behind = end < text.size() ? text[end] : ' ';
            if (end != from && before != '.' && before != '%' && behind != '.') f(from, text.substr(from, end - from));
        }
    }
    static bool same_kernel(StringView name, const Pieces& placed, const Pieces& own) {
        UnorderedSet<StringView> reached{name};
        Vec<StringView> open{name};
        while (!open.empty()) {
            const auto there = placed.find(open.back()), here = own.find(open.back());
            open.pop_back();
            if (there == placed.end() || here == own.end() || here->second != there->second) return false;
            const StringView text = there->second;
            if (!is_kernel(text) && !is_function(text) && !is_constant(text)) return false;
            each_name(text, [&](usize, StringView word) {
                if (placed.contains(word) && reached.insert(word).second) open.push_back(word);
            });
        }
        return true;
    }

    static bool can_answer(StringView asked, StringView given) {
        if (!asked.starts_with('?') || !given.starts_with('=')) return false;
        asked.remove_prefix(1), given.remove_prefix(1);
        if (asked == given) return true;
        return asked != "function" && given != "function" && (asked == "class" || given == "class");
    }
    static bool stands_for_itself(const Unit& u, const Vec<const Unit*>& units) {
        const StringView words = first_line(u.ptx);
        if (words[0] == '-') return cannot_join(u, "its device code needs that of other files");
        if (!words.contains(" ?")) return true;
        const Vec<StringView> asked = Ftl::split(words, ' ');
        for (const Unit* other : units) {
            if (other == &u) continue;
            for (StringView given : Ftl::split(first_line(other->ptx), ' '))
                if (std::ranges::any_of(asked, [&](StringView a) { return can_answer(a, given); }))
                    return cannot_join(u, std::format("it can meet a {} of '{}'",
                                                      given == "=function" ? "function" : "class", other->path));
        }
        return true;
    }

    bool read_first_line(File& file) {
        for (StringView word : Ftl::split(first_line(file.unit.ptx).substr(1), ' ')) {
            if (word.starts_with('#') || word.starts_with('$')) {
                if (!once.insert(word).second)
                    return cannot_join(file.unit, std::format("another file has '{}' too", word));
                if (word[0] == '$') file.mark = word;
            } else if (!word.empty() && word[0] != '?' && word[0] != '=') {
                file.own.insert(word);
            }
        }
        return true;
    }
    bool add_file_of(const String& name, const File& file) {
        const u32 key = Ftl::Cuda::file_key(file.unit.path);
        Vec<u32>& files = Ftl::Cuda::named_by_file[name];
        if (files.empty()) files.push_back(first_file[name]);
        if (contains(files, key)) return false;
        files.push_back(key);
        return true;
    }
    bool rename(StringView name, File& file) {
        static std::deque<String> made;
        for (StringView w : {"call", "ret", "exit", "trap", "brkpt", "generic", "nounroll"})
            if (name == w) return false;
        const String old(name);
        if (!add_file_of(old, file)) return false;
        const String& to = made.emplace_back(Ftl::Cuda::kernel_of_file(old, Ftl::Cuda::file_key(file.unit.path)));
        file.marked[name] = to;
        joined.names.emplace(to), joined.host_names.emplace_back(to), joined.renamed.emplace_back(to);
        return true;
    }
    static void write_marked_names(Vec<PieceView>& pieces, const Pieces& marked) {
        static std::deque<String> made;
        if (marked.empty()) return;
        for (PieceView& p : pieces) {
            if (auto to = marked.find(p.name); to != marked.end()) p.name = to->second;
            String text;
            usize done = 0;
            each_name(p.text, [&](usize at, StringView word) {
                const auto to = marked.find(word);
                if (to == marked.end()) return;
                text.append(p.text.substr(done, at - done)).append(to->second);
                done = at + word.size();
            });
            if (done) p.text = made.emplace_back(std::move(text.append(p.text.substr(done))));
        }
    }

    bool equals_shared_constant(const PieceView& p) const {
        const auto same = constants.find(p.name);
        return same != constants.end() && same->second == p.text;
    }
    bool equals_placed_kernel(const PieceView& p, File& file) {
        if (!is_kernel(p.text)) return false;
        if (file.pieces.empty())
            for (const PieceView& q : texts.back())
                if (!file.marked.contains(q.name)) file.pieces.try_emplace(q.name, q.text);
        return same_kernel(p.name, before, file.pieces);
    }
    bool add_piece(const PieceView& p, File& file) {
        const bool files_own = file.own.contains(p.name);
        if (own.contains(p.name) || (files_own && joined.names.contains(String(p.name)))) {
            if (!equals_shared_constant(p)) {
                if (equals_placed_kernel(p, file))
                    return add_file_of(String(p.name), file) || cannot_join(file.unit, "two objects of one source");
                file.pieces.erase(p.name);
                return rename(p.name, file)
                    || cannot_join(file.unit, std::format("two objects of one source, or its '{}' differs from that of "
                                                          "another file", p.name));
            }
            shared.emplace(p.name);
        } else if (files_own && is_constant(p.text)) {
            constants[p.name] = p.text;
        }
        if (joined.names.emplace(p.name).second && !is_function(p.text)) joined.host_names.emplace_back(p.name);
        return true;
    }
    void read_pieces(const Unit& u) {
        auto [needs, pieces] = Ftl::Ptx::pieces_of(u.ptx.substr(u.ptx.find('\n') + 1));
        version = max(version, needs), texts.push_back(std::move(pieces));
    }
    bool add_file(const Unit& u) {
        read_pieces(u);
        File file{.unit = u};
        if (!read_first_line(file)) return false;
        for (const PieceView& p : texts.back()) {
            const bool has_mark = !file.mark.empty() && p.name.contains(file.mark);
            if (p.name.empty() || has_mark || file.marked.contains(p.name)) continue;
            if (!add_piece(p, file)) return false;
        }
        write_marked_names(texts.back(), file.marked);
        for (const PieceView& p : texts.back())
            if (!p.name.empty()) before.try_emplace(p.name, p.text);
        for (StringView n : file.own) first_file.try_emplace(String(n), Ftl::Cuda::file_key(u.path));
        own.insert(file.own.begin(), file.own.end());
        return true;
    }

    void place_pieces(const Vec<const Unit*>& units) {
        Pieces placed;
        for (usize k = 0; k < texts.size(); ++k) {
            Vec<StringView> again;
            for (const PieceView& p : texts[k])
                if (p.name.empty() || placed.try_emplace(p.name, p.text).second) joined.parts.push_back(p.text);
                else if (is_kernel(p.text)) again.push_back(p.name);
            if (again.empty()) continue;
            Pieces pieces;
            for (const PieceView& p : texts[k]) pieces.try_emplace(p.name, p.text);
            const u32 key = Ftl::Cuda::file_key(units[k]->path);
            for (StringView n : again) {
                const StringView there = same_kernel(n, placed, pieces) ? n : StringView();
                auto [at, added] = joined.file_kernels.try_emplace(Ftl::Cuda::kernel_of_file(n, key), there);
                if (!added && there.empty()) at->second = there;
            }
        }
    }
    void fit_constant_memory() {
        using namespace Ftl;
        u64 bytes = 0;
        for (StringView p : joined.parts) bytes += Ptx::constant_bytes(p);
        if (bytes <= Ptx::constant_memory) return;
        static String text;
        text.clear();
        for (StringView p : joined.parts) text += p;
        Ptx::leave_constant_memory(text), joined.parts = {text};
    }
    bool join(const Vec<const Unit*>& units) {
        using namespace Ftl;
        joined.several = units.size() > 1;
        if (!joined.several) {
            read_pieces(*units[0]);
        } else {
            if (std::getenv(JoinedPtx::off)) return false;
            for (const Unit* u : units)
                if (!stands_for_itself(*u, units)) return false;
            for (const Unit* u : units)
                if (!add_file(*u)) return false;
        }
        auto has_second = [&](const String& n) { return joined.names.contains(n + "$1"); };
        if (std::ranges::any_of(shared, has_second))
            return cannot_join(*units[0], "a file has two constants of one name");
        Cuda::shared_constants = std::move(shared);
        static String heading;
        heading = Ptx::heading(version), joined.parts.push_back(heading);
        place_pieces(units);
        fit_constant_memory();
        joined.parts.push_back(StringView("", 1));
        for (const Unit* u : units) joined.files.push_back(u->path);
        return true;
    }
};
bool join_ptx(const Vec<const Unit*>& units) {
    PtxJoiner joiner;
    const bool can_join = joiner.join(units);
    joined_ptx = can_join ? std::move(joiner.joined) : JoinedPtx();
    return can_join;
}
