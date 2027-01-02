// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
struct Diagnostic {
    P<SourceFile> file_{};
    TextRange loc_{};
    i32 code_{};
    Category category_{};
    Message* message{};
    Slice<Str> message_args_{};
    Slice<Diagnostic*> message_chain_{};
    Slice<Diagnostic*> related_information_{};
    bool skipped_on_no_emit_{};
    SourceFile* file() { return file_; }
    TextRange loc() { return loc_; }
    i32 code() { return code_; }
    Category category() { return category_; }
    Slice<Str> message_args() { return message_args_; }
    Slice<Diagnostic*> message_chain() { return message_chain_; }
    Slice<Diagnostic*> related_information() { return related_information_; }
    bool skipped_on_no_emit() { return skipped_on_no_emit_; }
    Str localize() { return format(message->text, message_args_); }
    int pos() { return loc_.pos(); }

    int len() { return loc_.len(); }

    void set_file(SourceFile* file) { this->file_ = file; }

    void set_skipped_on_no_emit() { skipped_on_no_emit_ = true; }

    Diagnostic* set_message_chain(Slice<Diagnostic*> message_chain) {
        this->message_chain_ = message_chain;
        return this;
    }

    Diagnostic* add_message_chain(Diagnostic* message_chain) {
        if (message_chain) this->message_chain_.push(message_chain);
        return this;
    }

    Diagnostic* set_related_info(Slice<Diagnostic*> related_information) {
        this->related_information_ = related_information;
        return this;
    }

    Diagnostic* add_related_info(Diagnostic* related_information) {
        if (related_information) this->related_information_.push(related_information);
        return this;
    }

    Diagnostic* clone() {
        Diagnostic& result = *alloc<Diagnostic>(*this);
        return &result;
    }
};

COLD Diagnostic* new_diagnostic(SourceFile* file, TextRange loc, Message* message, Slice<Any> args) {
    return create(Diagnostic{
        .file_ = file, .loc_ = loc, .code_ = message->code(), .category_ = message->category(), .message = message,
        .message_args_ = stringify_args(args)});
}

COLD Diagnostic* new_diagnostic_chain(Diagnostic* chain, Message* message, Slice<Any> args) {
    if (chain)
        return new_diagnostic(chain->file_, chain->loc_, message, args)
            ->add_message_chain(chain)
            ->set_related_info(chain->related_information_);
    return new_diagnostic(nullptr, TextRange{}, message, args);
}

COLD Diagnostic* new_compiler_diagnostic(Message* message, Slice<Any> args) {
    return new_diagnostic(nullptr, undefined_text_range(), message, args);
}

DiagnosticLocationKey get_diagnostic_location_key(Diagnostic* diagnostic) {
    PathKey path{};
    if (diagnostic->file()) path = diagnostic->file()->path_key();
    return DiagnosticLocationKey{.path = path, .loc = diagnostic->loc(), .code = diagnostic->code()};
}

struct DiagnosticsCollection {
    Sync_::Mutex mu{};
    int count{};
    HashMap<PathKey, Slice<Diagnostic*>> file_diagnostics{};
    Collections::Set<PathKey> file_diagnostics_sorted{};
    Slice<Diagnostic*> non_file_diagnostics{};
    bool non_file_diagnostics_sorted{};
    HashMap<DiagnosticLocationKey, Diagnostic*> diagnostic_index{};
    HashMap<DiagnosticLocationKey, Slice<Diagnostic*>> diagnostic_collisions{};
    COLD Diagnostic* add(Diagnostic* diagnostic) {
        mu.lock();
        Defer unlock([&] { mu.unlock(); });
        auto key = get_diagnostic_location_key(diagnostic);
        if (auto existing = diagnostic_index[key]; existing) {
            if (equal_diagnostics(existing, diagnostic)) return existing;
            for (auto collision : diagnostic_collisions[key])
                if (equal_diagnostics(collision, diagnostic)) return collision;
        }
        if (diagnostic_index == nullptr) diagnostic_index = make_map<DiagnosticLocationKey, Diagnostic*>();
        if (!diagnostic_index[key]) {
            diagnostic_index.set(key, diagnostic);
        } else {
            if (diagnostic_collisions == nullptr)
                diagnostic_collisions = make_map<DiagnosticLocationKey, Slice<Diagnostic*>>();
            diagnostic_collisions.ref(key).push(diagnostic);
        }
        ++count;
        if (diagnostic->file()) {
            auto path = diagnostic->file()->path_key();
            if (file_diagnostics == nullptr) file_diagnostics = make_map<PathKey, Slice<Diagnostic*>>();
            file_diagnostics.ref(path).push(diagnostic);
            file_diagnostics_sorted.delete_(path);
        } else {
            non_file_diagnostics.push(diagnostic);
            non_file_diagnostics_sorted = false;
        }
        return diagnostic;
    }

    Slice<Diagnostic*> get_global_diagnostics() {
        mu.lock();
        Defer unlock([&] { mu.unlock(); });
        return get_global_diagnostics_locked();
    }

    Slice<Diagnostic*> get_global_diagnostics_locked() {
        if (!non_file_diagnostics_sorted) {
            Slices::sort_stable_func(non_file_diagnostics, compare_diagnostics);
            non_file_diagnostics_sorted = true;
        }
        return Slices::clone(non_file_diagnostics);
    }

    Slice<Diagnostic*> get_diagnostics_for_file(SourceFile* file) {
        mu.lock();
        Defer unlock([&] { mu.unlock(); });
        return get_diagnostics_for_file_locked(file);
    }

    Slice<Diagnostic*> get_diagnostics_for_file_locked(SourceFile* file) {
        auto path = file->path_key();
        if (!file_diagnostics_sorted.has(path)) {
            Slices::sort_stable_func(file_diagnostics[path], compare_diagnostics);
            file_diagnostics_sorted.add(path);
        }
        return Slices::clone(file_diagnostics[path]);
    }
};

Str get_diagnostic_path(Diagnostic* d) {
    if (d->file()) return d->file()->file_name().as_string();
    return "";
}

bool equal_diagnostics(Diagnostic* d1, Diagnostic* d2) {
    if (d1 == d2) return true;
    return equal_diagnostics_no_related_info(d1, d2)
        && Slices::equal_func(d1->related_information(), d2->related_information(), equal_diagnostics);
}

bool equal_diagnostics_no_related_info(Diagnostic* d1, Diagnostic* d2) {
    if (d1 == d2) return true;
    return get_diagnostic_path(d1) == get_diagnostic_path(d2) && d1->loc() == d2->loc() && d1->code() == d2->code()
        && d1->category() == d2->category() && d1->message->text == d2->message->text
        && Slices::equal(d1->message_args(), d2->message_args())
        && Slices::equal_func(d1->message_chain(), d2->message_chain(), equal_message_chain);
}

bool equal_message_chain(Diagnostic* c1, Diagnostic* c2) {
    if (c1 == c2) return true;
    return c1->code() == c2->code() && Slices::equal(c1->message_args(), c2->message_args())
        && Slices::equal_func(c1->message_chain(), c2->message_chain(), equal_message_chain);
}

int compare_message_chain_size(Slice<Diagnostic*> c1, Slice<Diagnostic*> c2) {
    auto c = len(c2) - len(c1);
    if (c != 0) return c;
    for (int i = 0; i < len(c1); ++i) {
        c = compare_message_chain_size(c1[i]->message_chain(), c2[i]->message_chain());
        if (c != 0) return c;
    }
    return 0;
}

int compare_message_chain_content(Slice<Diagnostic*> c1, Slice<Diagnostic*> c2) {
    for (int i = 0; i < len(c1); ++i) {
        auto c = Slices::compare(c1[i]->message_args(), c2[i]->message_args());
        if (c != 0) return c;
        if (c1[i]->message_chain() != nullptr) {
            c = compare_message_chain_content(c1[i]->message_chain(), c2[i]->message_chain());
            if (c != 0) return c;
        }
    }
    return 0;
}

int compare_related_info(Slice<Diagnostic*> r1, Slice<Diagnostic*> r2) {
    auto c = len(r2) - len(r1);
    if (c != 0) return c;
    for (int i = 0; i < len(r1); ++i) {
        c = compare_diagnostics(r1[i], r2[i]);
        if (c != 0) return c;
    }
    return 0;
}

int compare_diagnostics(Diagnostic* d1, Diagnostic* d2) {
    if (d1 == d2) return 0;
    auto c = Strings::compare(get_diagnostic_path(d1), get_diagnostic_path(d2));
    if (c != 0) return c;
    c = d1->loc().pos() - d2->loc().pos();
    if (c != 0) return c;
    c = d1->loc().end() - d2->loc().end();
    if (c != 0) return c;
    c = int(d1->code()) - int(d2->code());
    if (c != 0) return c;
    c = int(d1->category()) - int(d2->category());
    if (c != 0) return c;
    c = Strings::compare(d1->message->text, d2->message->text);
    if (c != 0) return c;
    c = Slices::compare(d1->message_args(), d2->message_args());
    if (c != 0) return c;
    c = compare_message_chain_size(d1->message_chain(), d2->message_chain());
    if (c != 0) return c;
    c = compare_message_chain_content(d1->message_chain(), d2->message_chain());
    if (c != 0) return c;
    return compare_related_info(d1->related_information(), d2->related_information());
}

}
