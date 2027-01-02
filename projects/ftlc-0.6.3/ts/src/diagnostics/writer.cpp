// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace DiagnosticWriter {
static Str relative_file_name(SourceFile* file, RootedDirectoryPath cwd) {
    auto file_name = file->file_name();
    if (auto [relative_path, ok] = relative_path_from_directory(cwd, file_name); ok) return relative_path.as_string();
    return file_name.as_string();
}

static Str get_category_format(Category category) {
    switch (category) {
        case CategoryError: return foreground_color_escape_red;
        case CategoryWarning: return foreground_color_escape_yellow;
        case CategorySuggestion: return foreground_color_escape_grey;
        case CategoryMessage: return foreground_color_escape_blue;
    }
    panic(Str("Unhandled diagnostic category"));
}

static void write_with_style_and_reset(Io::Writer* output, Str text, Str format_style) {
    output->write_string(format_style);
    output->write_string(text);
    output->write_string(reset_escape_sequence);
}

static void write_location(Io::Writer* output, Diagnostic* diagnostic, RootedDirectoryPath cwd) {
    auto [line, character] =
        Scanner::get_ecma_line_and_utf16_character_of_position(diagnostic->file(), diagnostic->pos());
    write_with_style_and_reset(output, relative_file_name(diagnostic->file(), cwd), foreground_color_escape_cyan);
    output->write_string(":");
    write_with_style_and_reset(output, Strconv::itoa(line + 1), foreground_color_escape_yellow);
    output->write_string(":");
    write_with_style_and_reset(output, Strconv::itoa(int(character) + 1), foreground_color_escape_yellow);
    output->write_string(" - ");
}

static void write_code_snippet(Io::Writer* output, Diagnostic* diagnostic, Str squiggle_color, Str indent) {
    auto source_file = diagnostic->file();
    int start = diagnostic->pos(), length = diagnostic->len();
    auto [first_line, first_line_char] = Scanner::get_ecma_line_and_utf16_character_of_position(source_file, start);
    auto [last_line, last_line_char] =
        Scanner::get_ecma_line_and_utf16_character_of_position(source_file, start + length);
    if (length == 0) last_line_char++;
    auto last_line_of_file = Scanner::get_ecma_line_of_position(source_file, len(source_file->text()));
    auto has_more_than_five_lines = last_line - first_line >= 4;
    auto gutter_width = len(Strconv::itoa(last_line + 1));
    if (has_more_than_five_lines) gutter_width = max<int>(3, gutter_width);
    auto gutter = [&](Str text) {
        output->write_string(indent);
        output->write_string(gutter_style_sequence);
        output->write_string(Strings::repeat(" ", gutter_width - len(text)));
        output->write_string(text);
        output->write_string(reset_escape_sequence);
        output->write_string(" ");
    };
    for (auto i = first_line; i <= last_line; ++i) {
        output->write_string("\n");
        if (has_more_than_five_lines && first_line + 1 < i && i < last_line - 1) {
            gutter("...");
            output->write_string("\n");
            i = last_line - 1;
        }
        auto line_start = Scanner::get_ecma_position_of_line_and_byte_offset(source_file, i, 0);
        auto line_end = i < last_line_of_file
            ? Scanner::get_ecma_position_of_line_and_byte_offset(source_file, i + 1, 0)
            : len(source_file->text());
        auto line_content = Strings::trim_right_func(source_file->text().sub(line_start, line_end), Unicode::is_space);
        line_content = Strings::replace_all(line_content, "\t", " ");
        gutter(Strconv::itoa(i + 1));
        output->write_string(line_content);
        output->write_string("\n");
        gutter("");
        int from = i == first_line ? int(first_line_char) : 0;
        int to = i == last_line ? int(last_line_char) : int(utf16_len(line_content));
        write_with_style_and_reset(output, Strings::repeat(" ", from) + Strings::repeat("~", to - from),
                                   squiggle_color);
    }
}

static void write_message(Io::Writer* output, Diagnostic* diagnostic, int level = 0) {
    if (level) output->write_string("\n");
    for (int i = 0; i < level; ++i) output->write_string("  ");
    output->write_string(diagnostic->localize());
    for (auto child : diagnostic->message_chain()) write_message(output, child, level + 1);
}

static void write_with_color_and_context(Io::Writer* output, Diagnostic* diagnostic, RootedDirectoryPath cwd) {
    if (diagnostic->file()) write_location(output, diagnostic, cwd);
    auto color = get_category_format(diagnostic->category());
    write_with_style_and_reset(output, category_name(diagnostic->category()), color);
    Fmt::fprintf(output, "%s TS%d: %s", Args{foreground_color_escape_grey, diagnostic->code(), reset_escape_sequence});
    write_message(output, diagnostic);
    if (diagnostic->file() && diagnostic->code() != File_appears_to_be_binary->code()) {
        output->write_string("\n");
        write_code_snippet(output, diagnostic, color, "");
        output->write_string("\n");
    }
    for (auto related : diagnostic->related_information()) {
        if (related->file()) {
            output->write_string("\n  ");
            write_location(output, related, cwd);
            write_message(output, related);
            write_code_snippet(output, related, foreground_color_escape_cyan, "    ");
        }
        output->write_string("\n");
    }
}

void format_diagnostics_with_color_and_context(Io::Writer* output, Slice<Diagnostic*> diags, RootedDirectoryPath cwd) {
    for (auto [i, diagnostic] : enumerate(diags)) {
        if (i > 0) output->write_string("\n");
        write_with_color_and_context(output, diagnostic, cwd);
    }
}

void write_error_summary_text(Io::Writer* output, Slice<Diagnostic*> diags, RootedDirectoryPath cwd) {
    int errors = 0, global_errors = 0;
    auto errors_by_file = make_map<SourceFile*, Slice<Diagnostic*>>();
    for (auto diagnostic : diags) {
        if (diagnostic->category() != CategoryError) continue;
        ++errors;
        if (diagnostic->file()) errors_by_file.ref(diagnostic->file()).push(diagnostic);
        else global_errors++;
    }
    if (errors == 0) return;
    auto files = Slices::sorted_func(Maps::keys(errors_by_file), [&](SourceFile* a, SourceFile* b) -> int {
        return a->file_name().compare(b->file_name());
    });
    auto position = [&](SourceFile* file) {
        auto line = Scanner::get_ecma_line_of_position(file, errors_by_file[file][0]->pos());
        return Fmt::sprintf(
            "%s%s:%d%s",
            Args(relative_file_name(file, cwd), foreground_color_escape_grey, line + 1, reset_escape_sequence));
    };
    Str message{};
    if (errors == 1 && global_errors) message = Found_1_error->localize(nullptr);
    else if (errors == 1) message = Found_1_error_in_0->localize(Args(position(files[0])));
    else if (len(files) == 0) message = Found_0_errors->localize(Args(errors));
    else if (len(files) == 1)
        message = Found_0_errors_in_the_same_file_starting_at_Colon_1->localize(Args(errors, position(files[0])));
    else message = Found_0_errors_in_1_files->localize(Args(errors, len(files)));
    Fmt::fprintf(output, "\n%s\n\n", Args(message));
    if (len(files) < 2) return;
    int max_errors = 0;
    for (auto [_, errors_for_file] : errors_by_file) max_errors = max<int>(max_errors, len(errors_for_file));
    auto header_row = Errors_Files->localize(nullptr);
    auto heading_length = len(Strings::split(header_row, " ")[0]), count_length = len(Strconv::itoa(max_errors));
    output->write_string(Strings::repeat(" ", max<int>(count_length - heading_length, 0)));
    output->write_string(header_row);
    output->write_string("\n");
    for (auto file : files) {
        auto count = Strconv::itoa(len(errors_by_file[file]));
        output->write_string(Strings::repeat(" ", max<int>(heading_length, count_length) - len(count)));
        Fmt::fprintf(output, "%s  %s\n", Args(count, position(file)));
    }
    output->write_string("\n");
}

void write_format_diagnostics(Io::Writer* output, Slice<Diagnostic*> diags, RootedDirectoryPath cwd) {
    for (auto diagnostic : diags) {
        if (auto file = diagnostic->file(); file) {
            auto [line, character] = Scanner::get_ecma_line_and_utf16_character_of_position(file, diagnostic->pos());
            Fmt::fprintf(output, "%s(%d,%d): ", Args(relative_file_name(file, cwd), line + 1, int(character) + 1));
        }
        Fmt::fprintf(output, "%s TS%d: ", Args{category_name(diagnostic->category()), diagnostic->code()});
        write_message(output, diagnostic);
        output->write_string("\n");
    }
}

}
