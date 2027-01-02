// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsPath {
Slice<Str> supported_declaration_extensions = slice_of<Str>(extension_dts, extension_dcts, extension_dmts);
Slice<Str> supported_ts_implementation_extensions =
    slice_of<Str>(extension_ts, extension_tsx, extension_mts, extension_cts);
Slice<Str> supported_ts_extensions_for_extract_extension = slice_of<Str>(
    extension_dts, extension_dcts, extension_dmts, extension_ts, extension_tsx, extension_mts, extension_cts);
Slice<Slice<Str>> all_supported_extensions =
    slice_of<Slice<Str>>(slice_of<Str>(extension_ts, extension_tsx, extension_dts, extension_js, extension_jsx),
                         slice_of<Str>(extension_cts, extension_dcts, extension_cjs),
                         slice_of<Str>(extension_mts, extension_dmts, extension_mjs));
Slice<Slice<Str>> supported_ts_extensions =
    slice_of<Slice<Str>>(slice_of<Str>(extension_ts, extension_tsx, extension_dts),
                         slice_of<Str>(extension_cts, extension_dcts), slice_of<Str>(extension_mts, extension_dmts));
Slice<Str> supported_ts_extensions_flat = slice_of<Str>(extension_ts, extension_tsx, extension_dts, extension_cts,
                                                        extension_dcts, extension_mts, extension_dmts);
Slice<Str> supported_js_extensions_flat = slice_of<Str>(extension_js, extension_jsx, extension_mjs, extension_cjs);
Slice<Slice<Str>> all_supported_extensions_with_json = Slices::concat(
    slice_of<Slice<Slice<Str>>>(all_supported_extensions, slice_of<Slice<Str>>(slice_of<Str>(extension_json))));
Slice<Slice<Str>> supported_ts_extensions_with_json = Slices::concat(
    slice_of<Slice<Slice<Str>>>(supported_ts_extensions, slice_of<Slice<Str>>(slice_of<Str>(extension_json))));
Slice<Str> supported_ts_extensions_with_json_flat =
    Slices::concat(slice_of<Slice<Str>>(supported_ts_extensions_flat, slice_of<Str>(extension_json)));
Slice<Str> extensions_not_supporting_extensionless_resolution =
    slice_of<Str>(extension_mts, extension_dmts, extension_mjs, extension_cts, extension_dcts, extension_cjs);
Slice<Str> extensions_to_remove =
    slice_of<Str>(extension_dts, extension_dmts, extension_dcts, extension_mjs, extension_mts, extension_cjs,
                  extension_cts, extension_ts, extension_js, extension_tsx, extension_jsx, extension_json);
Slice<Str> ignored_paths = slice_of<Str>("/node_modules/.", "/.git", ".#");

}
