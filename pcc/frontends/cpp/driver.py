"""Owned C++ translation-unit selection and preprocessing.

Reuse the owned token preprocessor, never the C extension cleanup layer or an
external C++ tool. Unsupported language and library features remain diagnostics.
"""


# Keep the selected mode in the text consumed by both parser and caches.
CPP20_MARK = "#pragma pcc c++20\n"
CPP23_MARK = "#pragma pcc c++23\n"
_DIALECTS = {
    "-std=c++17": ("201703L", ""),
    "-std=c++20": ("202002L", CPP20_MARK),
    "-std=c++23": ("202302L", CPP23_MARK),
}


def is_cpp_path(path):
    return path.endswith((".cc", ".cpp", ".cxx", ".c++", ".C"))


def preprocess_cpp(source, base_dir=None, include_dirs=None, cpp_args=None,
                   target_triple=None, source_name=None, *, line_markers=True, dependencies=None):
    import os

    from pcc.backend.definition_linkage import supports_external_odr_function_definitions
    from pcc.backend.self_backend_target_match import (
        is_aarch64_darwin_triple,
        is_aarch64_linux_triple,
        is_wasm64_triple,
        is_x86_64_linux_triple,
        is_x86_64_windows_triple,
    )
    from pcc.frontends.c.c_abi_layout import c_target_triple
    from pcc.driver.paths import resolve_pcc_dir_from_environment
    from pcc.frontends.c.preprocessor import preprocess
    from pcc.frontends.cpp.exception_runtime import available as exceptions_available

    # The C compatibility headers are not C++ standard-library implementations.
    # Select only the owned C++ headers, not host or fake-libc headers. They may
    # declare runtime operations whose definitions are not yet available: an
    # include is not a promise of a complete C++ library or successful linking.
    # A caller's later -nostdinc still disables this default search directory.
    directory = os.path.join(resolve_pcc_dir_from_environment(__file__), "frontends", "cpp")
    defaults = [os.path.join(directory, "include")]
    target = c_target_triple(target_triple)
    if is_aarch64_darwin_triple(target):
        # Keep __has_include and include lookup on the same target surface.
        defaults.append(os.path.join(directory, "include-darwin"))
    elif (is_x86_64_linux_triple(target) or is_aarch64_linux_triple(target) or is_wasm64_triple(target)
          or is_x86_64_windows_triple(target)):
        # The owned Windows C library has the record layouts of the Linux one.
        defaults.append(os.path.join(directory, "include-linux"))
    values = list(cpp_args or ())
    standards = [argument for argument in values if argument.startswith("-std=") or argument == "-ansi"]
    for argument in standards:
        if argument not in _DIALECTS:
            raise ValueError("owned C++ frontend requires -std=c++17, -std=c++20 or -std=c++23: " + argument)
    version, marker = _DIALECTS[standards[-1] if standards else "-std=c++17"]
    arguments = ["-U__STDC__",
                 "-U__STDC_VERSION__", "-D__cplusplus=" + version,
                 # [cpp.predefined]: malloc of each target aligns to 16 bytes.
                 "-D__STDCPP_DEFAULT_NEW_ALIGNMENT__=16" + ("ULL" if is_x86_64_windows_triple(target) else "UL")]
    # C++ headers select GNU extension spellings for attributes, builtins
    # and the Itanium ABI. Report a conservative compatibility level on
    # those targets. Exact builtin availability comes from the parser.
    arguments.append("-D__PCC_CXX__=1")
    if (is_x86_64_linux_triple(target) or is_aarch64_linux_triple(target) or is_aarch64_darwin_triple(target)
            or is_wasm64_triple(target) or is_x86_64_windows_triple(target)):
        arguments.extend((
            "-D__GNUG__=4", "-D__GNUC__=4", "-D__GNUC_MINOR__=2", "-D__GNUC_PATCHLEVEL__=0",
        ))
    # Keep declarations available to targets whose own object/linker has no
    # weak-ODR definitions. Do not use host architecture as a capability.
    if not supports_external_odr_function_definitions(target):
        arguments.append("-D__PCC_CXX_NO_EXTERNAL_ODR=1")
    if exceptions_available(target):
        arguments.append("-D__cpp_exceptions=199711L")
    index = 0
    while index < len(values):
        argument = values[index]
        index += 1
        if argument in ("-D", "-U", "-I", "-isystem", "-include"):
            arguments.append(argument)
            if index < len(values):
                arguments.append(values[index])
                index += 1
            continue
        if argument not in standards:
            arguments.append(argument)
    # Line markers keep included and skipped text at its presumed coordinate
    # for C++ diagnostics; source_name names the main file in them.
    text = preprocess(source, base_dir=base_dir, include_dirs=include_dirs,
                      cpp_args=arguments, target_triple=target_triple, language="c++17",
                      line_markers=line_markers, source_name=source_name, default_system_dirs=defaults,
                      dependencies=dependencies)
    return marker + text
