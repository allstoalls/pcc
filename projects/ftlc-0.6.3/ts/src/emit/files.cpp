// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Emit {
static Str folder_in_map_root(Compiler::Program* program, SourceFile* file) {
    auto sources = program->common_source_directory();
    auto [inside, ok] = relative_path_within_directory(sources, file->file_name());
    Str root = normalize_slashes(program->options()->map_root),
        folder = get_directory_path(ok ? combine_paths(root, slice_of<Str>(inside)) : Str(file->file_name()));
    return get_root_length(folder) ? folder : combine_paths(sources, slice_of<Str>(folder));
}

static Str url_from(Str folder, Str path) {
    return get_relative_path_to_directory_or_url(get_path_components_relative_to(folder, path), true);
}

static Str encoded_uri(Str url) {
    Strings::Builder b;
    for (int i = 0; i < url.n; ++i) {
        u8 c = url[i];
        bool is_plain = c < 128 && isalnum(c) || Strings::index_byte("-_.!~*'();/?:@&=+$,#", c) >= 0;
        if (is_plain) b.write_byte(c);
        else b.write_string("%"), b.write_byte("0123456789ABCDEF"[c >> 4]), b.write_byte("0123456789ABCDEF"[c & 15]);
    }
    return b.string();
}

static Str finished(Output& out, Compiler::Program* program, SourceFile* file, RootedFilePath path,
                    RootedFilePath map_path, const auto& write) {
    auto options = program->options();
    Str text = out.text.string();
    if (len(out.lines)) {
        Str root = options->map_root, folder = root == "" ? Str(path.directory()) : folder_in_map_root(program, file),
            url;
        Str map = source_map(
            out, options, path,
            url_from(options->source_root == "" ? folder : Str(program->common_source_directory()), file->file_name()));
        if (map_path == "") url = "data:application/json;base64," + base64(map);
        else {
            write(map_path, map);
            url = combine_paths(folder, slice_of<Str>(map_path.base_name()));
            url = encoded_uri(get_root_length(root) ? url : url_from(path.directory(), url));
        }
        text = text + (Strings::has_suffix(text, "\n") ? Str("") : Str("\n")) + "//# sourceMappingURL=" + url;
    }
    if (Strings::contains(text, "\r")) text = Strings::replace_all(text, "\r\n", "\n");
    if (options->new_line == NewLineKindCRLF) text = Strings::replace_all(text, "\n", "\r\n");
    return options->emit_bom == TSTrue ? "\xEF\xBB\xBF" + text : text;
}

static void add_private_types(Checker::Checker* c, Slice<Ast::Node*> statements, Strings::Builder& to) {
    for (auto n : statements)
        if (is_module_declaration(n)) {
            if (n->body() && is_module_block(n->body())) add_private_types(c, n->body()->statements(), to);
        } else if (is_class_declaration(n)) {
            auto add = [&](Ast::Node* member) {
                bool is_private = has_syntactic_modifier(member, ModifierFlagsPrivate)
                    || member->name() && is_private_identifier(member->name());
                if (is_private && member->symbol())
                    to.write_string(c->type_to_string_ex(c->get_type_of_symbol(member->symbol()), nullptr,
                                                         Nodebuilder::FlagsNoTruncation)
                                    + "\n");
            };
            for (auto member : n->members()) {
                add(member);
                if (is_constructor_declaration(member))
                    for (auto parameter : member->parameters()) add(parameter);
            }
        }
}

Str declarations_of(Checker::Checker* c, SourceFile* file) {
    auto& checker = *alloc<::Declarations::DeclarationChecker>(::Declarations::DeclarationChecker(c, file));
    checker.findings = create<::Declarations::Findings>();
    checker.strip_internal = false;
    checker.check_source_file();
    if (len(checker.diagnostics)) return Str();
    Output out{file->text()};
    auto& declarations = *alloc<Declarations>(Declarations(c, file, checker));
    declarations.drops_comments = true;
    declarations.write(out);
    Str text = out.text.string() + "\n";
    Strings::Builder lines;
    add_private_types(c, file->statements->nodes, lines);
    if (Strings::contains(text, "`")) return lines.string() + text;
    for (Str line : Strings::split(text, "\n"))
        if (line = Strings::trim_space(line); line.n) lines.write_string(line + "\n");
    return lines.string() + "\n";
}

void write_files(Compiler::Program* program, WriteFile to_disk, Written& written) {
    auto options = program->options();
    auto write = [&](RootedFilePath path, Str text) {
        auto key = to_path_key(Str(path));
        bool is_taken = program->get_source_file_by_path(key) || program->contested_outputs.has(key),
             is_written = !is_taken && to_disk(path, text);
        std::lock_guard lock(written.mu);
        if (is_taken) written.is_incomplete = true;
        else if (is_written) written.files.push(path);
        else written.problems.push("cannot write " + path);
    };
    auto files = program->get_source_files_to_emit();
    bool is_inline = options->inline_source_map == TSTrue;
    auto write_file = [&](Checker::Checker* c, SourceFile* file) {
        auto refuse = [&](Ast::Node* n, Str reason) {
            auto [line, column] = Scanner::get_ecma_line_and_utf16_character_of_position(
                file, n ? Scanner::skip_trivia(file->text(), n->pos()) : 0);
            std::lock_guard lock(written.mu);
            written.problems.push(file->file_name() + "(" + Strconv::itoa(line + 1) + ","
                                  + Strconv::itoa(int(column) + 1) + "): not written, for ftl-ts has no " + reason);
        };
        auto paths = OutputPaths::get_output_paths_for(file, options, program, {});
        if (auto path = paths->js_file_path(); path != "") {
            Output out{file->text()};
            if (is_json_source_file(file)) return write(path, file->text());
            if (paths->source_map_file_path() != "" || is_inline) out.lines = file->ecma_line_map();
            auto& js = *alloc<JavaScript>(JavaScript(program, c, file));
            if (js.write(out)) write(path, finished(out, program, file, path, paths->source_map_file_path(), write));
            else refuse(js.unsupported, Str(js.reason, int(strlen(js.reason))));
        }
        auto path = paths->declaration_file_path();
        if (path == "") return;
        auto is_other = [](Ast::Node* n) {
            return !SourceEdits::is_written(n)
                && !is_any<KindJSImportDeclaration, KindJSTypeAliasDeclaration, KindFunctionDeclaration>(n->kind);
        };
        bool has_other = Core::some<Ast::Node*>(file->statements->nodes, [&](Ast::Node* n) {
            return is_other(n) || is_class_declaration(n) && Core::some(n->members(), is_other);
        });
        if (file->is_js() && (file->commonjs_module_indicator || has_other))
            return refuse(nullptr,
                          "declarations of JavaScript files that are CommonJS or have a method with @overload");
        auto& checker = *alloc<::Declarations::DeclarationChecker>(::Declarations::DeclarationChecker(c, file));
        checker.findings = create<::Declarations::Findings>();
        checker.check_source_file();
        if (len(checker.diagnostics)) {
            std::lock_guard lock(written.mu);
            written.diagnostics.push_all(checker.diagnostics);
            written.is_incomplete = true;
            return;
        }
        Output out{file->text()};
        if (paths->declaration_map_path() != "") out.lines = file->ecma_line_map();
        auto& declarations = *alloc<Declarations>(Declarations(c, file, checker));
        declarations.write(out);
        write(path, finished(out, program, file, path, paths->declaration_map_path(), write));
    };
    auto pool = program->checker_pool;
    pool->for_each_checker_parallel([&](int, Checker::Checker* c) {
        for (auto file : files)
            if (pool->file_associations[file] == c) write_file(c, file);
    });
}

}
