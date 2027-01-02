// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Compiler {
struct KeyMaker {
    Program* program;
    Slice<SourceFile*> files;
    HashMap<SourceFile*, int> indices = make_map<SourceFile*, int>(len(files));
    Slice<Xxh3::Uint128> own_text = make_slice<Xxh3::Uint128>(len(files));
    Slice<Xxh3::Uint128> outside = make_slice<Xxh3::Uint128>(len(files));
    Slice<Xxh3::Uint128> shape{};
    Slice<Xxh3::Uint128> all = make_slice<Xxh3::Uint128>(len(files));
    struct References {
        Xxh3::Uint128 names{};
        Slice<int> files{};
    };
    Slice<References> references = make_slice<References>(len(files));
    Slice<int> number = make_slice<int>(len(files)), low = make_slice<int>(len(files));
    Slice<bool> done = make_slice<bool>(len(files));
    Slice<int> stack{};
    int count = 0;
    static void add(Xxh3::Uint128& to, const Xxh3::Uint128& h) { to.hi += h.hi, to.lo += h.lo; }
    template <class... A> static Xxh3::Uint128 mix(const A&... a) {
        return {.hi = hash_all(a..., 1), .lo = hash_all(a..., 2)};
    }
    template <class F> void for_each_reference(SourceFile* file, const F& use) {
        for (auto [key, to] : program->result_of(file->path_key()).resolutions_in_file) {
            auto ok = to && Module::ResolvedModule::is_resolved(to);
            use(ok ? program->get_source_file_for_resolved_module(to) : nullptr,
                ok ? mix(key, to->resolved_file_name, to->extension, to->is_external_library_import,
                         to->alternate_result)
                   : mix(key));
        }
        for (auto [key, to] : program->result_of(file->path_key()).type_resolutions_in_file)
            use(to ? program->get_source_file(to->resolved_file_name) : nullptr,
                to ? mix(key, to->resolved_file_name) : mix(key));
        for (auto ref : file->referenced_files) {
            auto path = resolve_path(get_directory_path(file->file_name()), slice_of<Str>(ref->file_name));
            use(program->get_source_file(RootedFilePath(path)), mix(Str(path)));
        }
    }
    template <class F> static void for_each_hidden_body(Node* node, const F& use) {
        switch (node->kind) {
            case KindFunctionDeclaration: case KindFunctionExpression: case KindArrowFunction:
            case KindMethodDeclaration: case KindGetAccessor:
                if (node->type() && node->body()) use(node->body());
                return;
            case KindPropertyDeclaration: case KindVariableDeclaration:
                if (auto value = node->initializer()) for_each_hidden_body(value, use);
                return;
            case KindVariableStatement:
                for (auto d : node->as_variable_statement()
                                  ->declaration_list->as_variable_declaration_list()
                                  ->declarations->nodes)
                    for_each_hidden_body(d, use);
                return;
            case KindClassDeclaration:
                for (auto member : node->members()) for_each_hidden_body(member, use);
                return;
            case KindModuleDeclaration:
                if (auto body = node->body()) for_each_hidden_body(body, use);
                return;
            case KindModuleBlock:
                for (auto statement : node->statements()) for_each_hidden_body(statement, use);
                return;
            default: return;
        }
    }
    static Xxh3::Uint128 hash_of_outside(SourceFile* file) {
        Xxh3::Uint128 sum{};
        int from = 0;
        auto until = [&](int end) {
            auto part = Xxh3::hash_string128(file->text().to(end).from(from));
            sum = mix(sum.hi, sum.lo, part.hi, part.lo);
        };
        if (!file->is_declaration_file && !is_source_file_js(file) && !file->has_expandos)
            for (auto statement : file->statements->nodes)
                for_each_hidden_body(statement, [&](Node* body) {
                    until(body->pos());
                    from = body->end();
                });
        until(len(file->text()));
        return sum;
    }
    Xxh3::Uint128 hash_of_file(SourceFile* file, Xxh3::Uint128 text) {
        auto meta = program->get_source_file_meta_data(file->path_key());
        return mix(text.hi, text.lo, file->file_name(), file->path_key(), meta.package_json_type,
                   meta.implied_node_format, program->is_source_file_from_external_library(file));
    }
    void visit(int i) {
        number[i] = low[i] = ++count;
        int from = len(stack);
        stack.push(i);
        Xxh3::Uint128 sum = shape[i];
        add(sum, references[i].names);
        for (int to : references[i].files) {
            if (!number[to]) visit(to);
            if (done[to]) add(sum, mix(all[to].hi, all[to].lo));
            else low[i] = min(low[i], low[to]);
        }
        all[i] = sum;
        if (low[i] != number[i]) return;
        sum = {};
        for (int member : stack.from(from)) add(sum, all[member]);
        for (int member : stack.from(from)) all[member] = mix(sum.hi, sum.lo), done[member] = true;
        stack = stack.to(from);
    }
    void read_files() {
        auto wg = new_work_group(work_group_concurrency(program->single_threaded()));
        for (int i = 0; i < len(files); ++i) indices.set(files[i], i);
        for (int i = 0; i < len(files); ++i) {
            wg->queue(::own([this, i] {
                for_each_reference(files[i], [&](SourceFile* file, Xxh3::Uint128 name) {
                    add(references[i].names, name);
                    if (auto [to, ok] = indices.find(file); file && ok) references[i].files.push(to);
                });
                own_text[i] = hash_of_file(files[i], Xxh3::hash_string128(files[i]->text()));
                outside[i] = hash_of_file(files[i], hash_of_outside(files[i]));
            }));
        }
        wg->run_and_wait();
        shape = Slices::clone(outside);
    }
    static bool concerns_all(SourceFile* f) {
        return !is_external_or_commonjs_module(f) || len(f->module_augmentations) || f->global_exports
            || len(f->ambient_module_names);
    }
    Slice<Xxh3::Uint128> make(u64 environment) {
        std::fill(number.begin(), number.end(), 0);
        std::fill(done.begin(), done.end(), false);
        Xxh3::Uint128 global = mix(environment);
        for (int i = 0; i < len(files); ++i) {
            if (!number[i]) visit(i);
            if (concerns_all(files[i])) add(global, mix(i, all[i].hi, all[i].lo));
        }
        auto keys = make_slice<Xxh3::Uint128>(len(files));
        for (int i = 0; i < len(files); ++i)
            keys[i] = mix(own_text[i].hi, own_text[i].lo, all[i].hi, all[i].lo, global.hi, global.lo);
        return keys;
    }
};

}
