// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace OutputPaths {
struct OutputPaths {
    RootedFilePath js_file_path_{};
    RootedFilePath source_map_file_path_{};
    RootedFilePath declaration_file_path_{};
    RootedFilePath declaration_map_path_{};
    RootedFilePath declaration_file_path() { return declaration_file_path_; }
    RootedFilePath js_file_path() { return js_file_path_; }
    RootedFilePath source_map_file_path() { return source_map_file_path_; }
    RootedFilePath declaration_map_path() { return declaration_map_path_; }
};

struct ForceEmitPaths {
    bool dts{};
    bool js{};
    bool declaration_map{};
};

Str get_output_extension_for_file_name(RootedFilePath file_name, JsxEmit jsx);
RootedFilePath get_declaration_emit_output_file_path_for_file_name(RootedFilePath file, CompilerOptions* options,
                                                                   OutputPathsHost* host);
RootedFilePath change_to_declaration_extension(RootedFilePath path);
RootedFilePath get_output_file_name_without_changing_extension(RootedFilePath input_file_name,
                                                               RootedDirectoryPath output_directory,
                                                               OutputPathsHost* host);
RootedFilePath get_source_file_name_in_new_dir(RootedFilePath file_name, RootedDirectoryPath new_dir_path,
                                               RootedDirectoryPath common_source_directory);
RootedFilePath get_own_emit_output_file_path_for_file_name(RootedFilePath file_name, CompilerOptions* options,
                                                           OutputPathsHost* host, Str extension);
RootedFilePath get_source_map_file_path(RootedFilePath js_file_path, CompilerOptions* options);

}
