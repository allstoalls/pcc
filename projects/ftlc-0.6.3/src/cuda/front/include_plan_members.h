// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

    void leave_out_unnamed() {
        using namespace Ftl;
        if (!Cuda::on() || !Cuda::start_over || std::getenv(Cuda::whole_headers)) return;
        usize n = 0;
        const Cuda::EmbeddedFile* fs = Cuda::embedded_files(&n);
        Vec<Cuda::HeaderText> files_in;
        bool any = false;
        for (usize f = 0; f < begin.size(); ++f) {
            i32 own = -1;
            if (const Cuda::EmbeddedFile* e = Cuda::embedded_file(paths[f])) own = static_cast<i32>(e - fs);
            else if (paths[f].starts_with(Cuda::embedded_root)) own = -2;
            const usize end = file_end(f);
            any |= own >= 0;
            files_in.push_back({begin[f], end, own});
        }
        if (!any) return;
        const Vec<Cuda::Unnamed> out = Cuda::unnamed_pieces(text.data(), files_in);
        String kept;
        kept.reserve(text.size() + 64);
        usize done = 0, f = 0;
        auto copy = [&](usize to) {
            for (; f < begin.size() && begin[f] <= to; ++f) begin[f] = kept.size() + (begin[f] - done);
            kept.append(text, done, to - done);
        };
        for (const Cuda::Unnamed& u : out) copy(u.from), done = u.to, kept.append(u.lines, '\n');
        copy(text.size());
        text = std::move(kept);
    }
    static bool mark_pieces(StringView t, StringView path, Marks& r) {
        using namespace Ftl;
        const Cuda::EmbeddedFile* e = Cuda::embedded_file(path);
        if (!e) return false;
        const auto pieces = Cuda::pieces_of(*e);
        if (pieces.empty()) return false;
        usize at = 0;
        for (const Cuda::HeaderPiece& p : pieces) {
            if (at < p.from) r.lines += u32(count_byte(t.data() + at, t.data() + p.from, '\n'));
            if (p.always && t[p.from] == '#') mark_directives(t, p.from, p.to, false, r);
            else r.lines += p.lines;
            at = p.to;
        }
        r.lines += u32(count_byte(t.data() + at, t.data() + t.size(), '\n'));
        return true;
    }
