"""Closed-world source/import dependency discovery for the Python frontend."""

from __future__ import annotations

import os
import re
import sys
import zlib
from typing import Optional

from pcc.frontends.python import module_lookup as _module_lookup
from pcc.frontends.python import pipeline_exports as _pipeline_exports
from pcc.frontends.python import pipeline_codec_links as _pipeline_codec_links
from pcc.frontends.python import pipeline_import_links as _pipeline_import_links
from pcc.frontends.python import pipeline_os_links as _pipeline_os_links
from pcc.frontends.python import pipeline_import_policy as _pipeline_import_policy
from pcc.frontends.python import pipeline_import_scan as _pipeline_import_scan
from pcc.frontends.python import pipeline_libpython as _pipeline_libpython
from pcc.frontends.python import pipeline_packages as _pipeline_packages
from pcc.frontends.python import pipeline_rare_links as _pipeline_rare_links
from pcc.frontends.python import source_question as _source_question
from pcc.frontends.python.pipeline_unsafe_imports import (
    source_has_only_consumed_unsafe_imports,
)
from pcc.frontends.python.pipeline_freestanding import source_declares_runtime_port_module
from pcc.frontends.python.provider_platform import (
    provider_exists, provider_file_name, without_other_platforms_imports,
)
from pcc.driver import paths as _pipeline_paths
from pcc.frontends.python.pipeline_modes import PyPipelineError
from pcc.frontends.python.pipeline_memory import coordinator_memory_phase
from pcc.frontends.python.pipeline_profile import profile_begin as _profile_begin, profile_end as _profile_end
from pcc.frontends.python.program_annotations import program_question

_entry_module_name_from_src = _pipeline_paths.entry_module_name_from_src
_module_root_from_src = _pipeline_paths.module_root_from_src
_package_parts_for_module = _pipeline_paths.package_parts_for_module
_join_dotted_parts = _pipeline_paths.join_dotted_parts
_resolve_module_src = _pipeline_paths.resolve_module_src

_package_site_roots = _pipeline_packages.package_site_roots
_resolve_module_src_for_import = _pipeline_packages.resolve_module_src_for_import
_package_site_package_root_for_src = _pipeline_packages.package_site_package_root_for_src
_package_site_package_root_for_module_name = _pipeline_packages.package_site_package_root_for_module_name
_package_root_no_libpython_diagnostic = _pipeline_packages.package_root_no_libpython_diagnostic
_resolve_pcc_native_extension_path = _pipeline_packages.resolve_pcc_native_extension_path

_source_module_scope_lines = _pipeline_import_scan._source_module_scope_lines
_iter_source_import_specs = _pipeline_import_scan._iter_source_import_specs
_iter_source_importlib_literal_specs = _pipeline_import_scan._iter_source_importlib_literal_specs
_iter_source_importlib_resource_literal_specs = _pipeline_import_scan._iter_source_importlib_resource_literal_specs
_iter_source_import_from_specs = _pipeline_import_scan._iter_source_import_from_specs
_INIT_IMPORT_SPECS = _iter_source_import_specs
_INIT_IMPORT_FROM_SPECS = _iter_source_import_from_specs
_without_attribute_error_handler_imports = _pipeline_import_scan._without_attribute_error_handler_imports
_source_import_discovery_text = _pipeline_import_scan._source_import_discovery_text
_source_module_attribute_names = _pipeline_import_scan._source_module_attribute_names
_source_defines_module_getattr = _pipeline_import_scan._source_defines_module_getattr
_without_type_checking_imports = _pipeline_import_scan._without_type_checking_imports
_without_inactive_runtime_imports = _pipeline_import_scan._without_inactive_runtime_imports
_OWNED_IMPORT_SCAN_MODULE = _pipeline_import_scan
_OWNED_ATTRIBUTE_MASK_READER = _without_attribute_error_handler_imports
_OWNED_RUNTIME_MASK_READER = _without_inactive_runtime_imports
_OWNED_DISCOVERY_MASK_READER = _source_import_discovery_text
_OWNED_LITERAL_IMPORT_READER = _iter_source_importlib_literal_specs
_OWNED_LITERAL_RESOURCE_READER = _iter_source_importlib_resource_literal_specs

_COMPILE_TIME_ONLY_IMPORT_FROMS = _pipeline_import_policy.COMPILE_TIME_ONLY_IMPORT_FROMS
_COMPILE_TIME_ONLY_IMPORT_MODULES = _pipeline_import_policy.COMPILE_TIME_ONLY_IMPORT_MODULES
_UNLINKED_COMPILE_TIME_PROVIDERS = _pipeline_import_policy.UNLINKED_COMPILE_TIME_PROVIDERS
_RUNTIME_IMPORTED_DIRECTIVE_MODULES = (
    _pipeline_import_policy.RUNTIME_IMPORTED_DIRECTIVE_MODULES
)
_TEST_FACADE_IMPORT_MODULES = _pipeline_import_policy.TEST_FACADE_IMPORT_MODULES
_NATIVE_BUILTIN_IMPORTS = _pipeline_import_policy.NATIVE_BUILTIN_IMPORTS
_NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER = _pipeline_import_policy.NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER
_REQUIRED_COMPILED_STDLIB_PROVIDERS = (
    _pipeline_import_policy.REQUIRED_COMPILED_STDLIB_PROVIDERS
)
_SCAFFOLD_IMPORT_MODULES = _pipeline_import_policy.SCAFFOLD_IMPORT_MODULES

_closed_world_is_node = _pipeline_exports._closed_world_is_node
_py_ast_field_value = _pipeline_libpython.ast_field_value

(
    _PCC_DIR,
    _PIPELINE_DIR,
    _PY_RUNTIME_DIR,
    _PY_RUNTIME_DIR_CANDIDATES,
) = _pipeline_paths.resolve_runtime_paths(__file__)


def _ask(question: str, source, make):
    """``make()``, which follows from the text of a source file and from
    whether the program reads annotations, or what an earlier compile kept.
    The passes ask about the text of the file, not about one made from it:
    a kept answer then needs nothing but the file's digest."""
    return _source_question.answer(question + program_question(), source, make)


def _source_text(path: str) -> str:
    """The text of a source file. While a compile looks for its modules it
    reads a file of pcc's library once."""
    if _native_stdlib_root_for_path(path) is None:
        return _read_text(path)
    return _module_lookup.look("text", path, _read_text)


def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as stream:
        return stream.read()


def _validate_package_site_native_abi(src_paths: list[str]) -> None:
    """Reject installed packages that a native compile cannot satisfy.

    The package installer records pcc-native metadata, but older installs may
    have been produced before the CPython-extension-ABI gate existed. Re-scan
    installed package roots here so a compile fails at the package boundary
    instead of generating opaque ``py_cpy_*`` calls later in codegen.
    """
    roots: list[str] = []
    seen: set[str] = set()
    for src in src_paths:
        root = _package_site_package_root_for_src(src)
        if root is None or root in seen:
            pass
        else:
            seen.add(root)
            roots.append(root)
        try:
            source = _source_text(src)
        except OSError:
            source = ""
        for top in _imported_top_names(source):
            root = _package_site_package_root_for_module_name(top)
            if root is None or root in seen:
                continue
            seen.add(root)
            roots.append(root)
    if not roots:
        return
    for root in roots:
        diagnostic = _package_root_no_libpython_diagnostic(root)
        if diagnostic is None:
            continue
        code, path = diagnostic
        raise PyPipelineError(
            code
            + ": installed package cannot be used by pcc-native no-libpython import: "
            + path
            + "; reinstall with --abi=pcc-native from source, or choose an explicit "
            + "--abi=cpython-compat mode"
        )


def _imported_top_names(source: str) -> list[str]:
    """The packages, or modules outside packages, that a source imports."""
    return _ask("top names imported", source, lambda: _find_imported_top_names(source))


def _find_imported_top_names(source: str) -> list[str]:
    source = _without_inactive_runtime_imports(source)
    names = _iter_source_import_specs(source, top_level_only=False)
    for module_spec, _imported_names in _iter_source_import_from_specs(source, top_level_only=False):
        names.append(module_spec)
    found: list[str] = []
    for name in names:
        top = name.split(".", 1)[0]
        if top and top not in found:
            found.append(top)
    return found


def _prepare_multi_source_compile_closure(
    src_paths: list[str],
    module_names: list[str],
    *,
    recursive_stdlib: bool,
    ir_scaffold_mode: str,
    profile: Optional[dict] = None,
    entry_module: Optional[str] = None,
) -> tuple[list[str], list[str]]:
    """Build the admitted multi-file closure in dependency-pass order.

    Compile-time scaffold modules must be removed before recursive stdlib
    discovery. Otherwise a rejected provider can leak its own host-only
    dependencies into the final no-libpython closure.
    """
    t = _profile_begin(profile)
    src_paths, module_names = _collect_multi_source_relative_closure(
        src_paths,
        module_names,
        recursive_stdlib=False,
        entry_module=entry_module,
    )
    _profile_end(profile, "collect_multi_source_relative_closure", t)

    t = _profile_begin(profile)
    src_paths, module_names = _filter_ir_scaffold_closure(
        src_paths,
        module_names,
        ir_scaffold_mode=ir_scaffold_mode,
    )
    _profile_end(profile, "filter_ir_scaffold_closure", t)

    seen = {
        mod_name: src_path for src_path, mod_name in zip(src_paths, module_names)
    }
    t = _profile_begin(profile)
    _expand_required_native_builtin_providers(src_paths, module_names, seen)
    _profile_end(profile, "expand_required_native_builtin_providers", t)

    if recursive_stdlib:
        t = _profile_begin(profile)
        _expand_recursive_stdlib(src_paths, module_names, seen)
        # Recursive providers can themselves name installed pcc-native object
        # ports; admit those only after the provider closure is final.
        _expand_native_extension_module_object_ports(
            src_paths,
            module_names,
            seen,
        )
        _profile_end(profile, "expand_recursive_stdlib", t)
    coordinator_memory_phase("closure-multi-returned")
    return src_paths, module_names


def _without_attribute_and_inactive_runtime_imports(source):
    # The private composition consumes content, not the intermediate public
    # attribute filter's string identity. Keep the original call sequence for
    # every custom reader or cache (and for a real AttributeError handler).
    use_noop = False
    try:
        use_noop = (
            _pipeline_import_scan is _OWNED_IMPORT_SCAN_MODULE
            and _without_attribute_error_handler_imports is _OWNED_ATTRIBUTE_MASK_READER
            and _without_inactive_runtime_imports is _OWNED_RUNTIME_MASK_READER
            and _source_import_discovery_text is _OWNED_DISCOVERY_MASK_READER
            and _iter_source_import_specs is _INIT_IMPORT_SPECS
            and _iter_source_import_from_specs is _INIT_IMPORT_FROM_SPECS
            and _iter_source_importlib_literal_specs is _OWNED_LITERAL_IMPORT_READER
            and _iter_source_importlib_resource_literal_specs is _OWNED_LITERAL_RESOURCE_READER
            and _pipeline_import_scan._owned_attribute_mask_noop_available(source)
        )
    except NameError:
        pass
    if use_noop:
        return _without_inactive_runtime_imports(source)
    return _without_inactive_runtime_imports(_without_attribute_error_handler_imports(source))


def _script_search_dir(entry_src: str, entry_mod: str) -> Optional[str]:
    """The directory a program's absolute imports search first, as CPython's
    ``sys.path[0]``, when the entry's own package root is another directory."""
    if "." not in entry_mod or os.path.basename(entry_src) in ("__main__.py", "__init__.py"):
        return None
    return str(os.path.dirname(os.path.abspath(entry_src)))


def _top_level_import_targets(
    root_dir: str,
    source: str,
    *,
    top_level_only: bool,
    consumed_unsafe_imports: bool = False,
    script_dir: Optional[str] = None,
    importer_src: Optional[str] = None,
    include_declared: bool = False,
    sibling_package: str = "",
) -> list[tuple[str, str]]:
    targets: list[tuple[str, str]] = []
    seen: set[str] = set()
    # A runtime port takes markers and constants from pcc's modules and never
    # runs the initializer of the package, which is the compiler's own.
    modules, from_modules, attributes, runtime_port = _ask(
        "modules named" if top_level_only else "modules named in any scope", source,
        lambda: _find_named_modules(source, top_level_only),
    )

    def resolve(module_name: str) -> Optional[str]:
        if script_dir is not None:
            src = _resolve_module_src(script_dir, module_name)
            if src is not None:
                return src
        return _resolve_module_src_for_import(root_dir, module_name)

    def add_parents(module_name: str) -> None:
        # Importing a leaf executes its regular parent packages too. Their
        # exports must be present before class bases and module aliases are
        # resolved; the leaf cannot stand in for the parent package object.
        parts = module_name.split(".")
        for index in range(1, len(parts)):
            parent_name = ".".join(parts[:index])
            if parent_name in seen or (runtime_port and parent_name == "pcc"):
                continue
            parent_src = resolve(parent_name)
            if parent_src is None:
                parent_src = _locate_pcc_owned_component_source(parent_name)
            if parent_src is not None and os.path.basename(parent_src) == "__init__.py":
                seen.add(parent_name)
                targets.append((parent_src, parent_name))

    def add_candidate(module_name: str) -> None:
        if not module_name or module_name.startswith(".") or module_name in seen:
            return
        src = resolve(module_name)
        if src is None:
            src = _locate_pcc_owned_component_source(module_name)
        if src is None:
            src = _locate_ir_scaffold_interface_source(module_name)
        if src is None:
            # A C extension has no source, but its import runs the packages around it.
            if "." in module_name and _resolve_pcc_native_extension_path(module_name) is not None:
                add_parents(module_name)
            return
        if (module_name == "pcc.extern" and importer_src is not None
                and _is_foreign_extern_import(src, importer_src)):
            seen.add(module_name)
            return
        # A library module uses extern declarations and owned components even
        # when an enclosing checkout makes the compiler package visible.
        # ``from pcc.stdlib import _structseq`` names a component, never the
        # package around it, whose initializer would run the compiler's own.
        # Match recursive stdlib discovery without changing local shadow packages.
        if importer_src is not None and module_name.startswith("pcc."):
            is_component = _pipeline_import_policy.is_pcc_owned_component(module_name)
            library_root = _pcc_dir_of_library_importer(importer_src, is_component)
            if library_root is not None:
                owned = _resolve_module_src(library_root, module_name[4:])
                if owned is not None and os.path.realpath(owned) == os.path.realpath(src):
                    seen.add(module_name)
                    if is_component:
                        parent_name = module_name.rpartition(".")[0]
                        if _pipeline_import_policy.is_pcc_owned_component(parent_name):
                            add_candidate(parent_name)
                        targets.append((src, module_name))
                    return
        add_parents(module_name)
        seen.add(module_name)
        targets.append((src, module_name))

    for target_mod in modules:
        add_candidate(target_mod)

    for module_spec, imported_names in from_modules:
        if module_spec.startswith("."):
            continue
        if (consumed_unsafe_imports and module_spec == "pcc.unsafe"
                and _resolves_owned_unsafe_provider(root_dir)):
            continue
        add_candidate(module_spec)
        # ``from pkg import submodule`` — also try each imported name as a
        # SUBMODULE of the package, so the submodule file is discovered and
        # compiled natively.  Without this, ``from p import sub`` fell back to
        # ``py_cpy_import`` (``p.sub`` was never added to the compile set, so
        # the from-import lowering's ``_native_import_from_submodule`` lookup
        # missed it), even though ``import p.sub`` and ``from p.sub import W``
        # already work.  ``add_candidate`` only adds names that resolve to a
        # real module file, so an imported name that is actually a
        # function/class/constant export of the package (not a submodule) is
        # correctly skipped.
        for imported_name in imported_names:
            if imported_name and imported_name != "*":
                add_candidate(module_spec + "." + imported_name)
    # ``np.ma`` runs the ``__getattr__`` of the package ``numpy``, which
    # imports ``numpy.ma`` on the first use. No import statement at module
    # scope names that submodule, so the attribute that reads it does.
    lazy_packages: dict[str, bool] = {}
    for package, attribute_name in attributes:
        for part in attribute_name.split("."):
            if package not in lazy_packages:
                lazy_packages[package] = _package_defines_getattr(resolve(package))
            submodule = package + "." + part
            if lazy_packages[package]:
                add_candidate(submodule)
            if submodule not in seen:
                break
            package = submodule
    # An absolute reference to a direct sibling needs the same source as
    # its relative spelling, even in a method body. Only admit immediate
    # children here. Imported packages outside the current package and
    # optional subtrees retain their module-scope admission rules. The
    # runtime import still controls the first execution of the module.
    if top_level_only and sibling_package and sibling_package in source:
        for name in _ask(
            "siblings named in " + sibling_package, source,
            lambda: _find_named_siblings(source, sibling_package),
        ):
            add_candidate(name)
    if include_declared:
        # Templates and other non-Python resources can hold imports that
        # have no literal in the entry's AST. Resolve requested source names
        # through the same search, parent admission and deduplication as a
        # literal import. Never synthesize an eager import in the program.
        declarations = str(os.environ.get("PCC_PYTHON_INCLUDE_MODULES", "") or "")
        if declarations.strip():
            for item in declarations.split(","):
                name = item.strip()
                for component in name.split("."):
                    if not component.isidentifier():
                        raise PyPipelineError(
                            "invalid module name in PCC_PYTHON_INCLUDE_MODULES: " + repr(name)
                        )
                add_candidate(name)
                if name not in seen:
                    raise PyPipelineError(
                        "source not found for PCC_PYTHON_INCLUDE_MODULES: " + name
                    )
    return targets


def _find_named_modules(source: str, top_level_only: bool) -> tuple:
    """What ``_top_level_import_targets`` reads in a source: the modules it
    imports, those it imports names from with the names, the attributes it
    reads of modules, and whether it is a port of a runtime module."""
    source = _without_attribute_and_inactive_runtime_imports(source)
    masked_source = _source_import_discovery_text(source)
    modules = _iter_source_import_specs(
        masked_source,
        top_level_only=top_level_only,
    ) + _pipeline_import_scan.typing_decorator_modules(source) + _pipeline_import_scan.typing_namespace_modules(
        source,
    ) + _iter_source_importlib_literal_specs(
        source,
        top_level_only=top_level_only,
    ) + _iter_source_importlib_resource_literal_specs(
        source,
        # Resource packages are data dependencies of compiled function bodies,
        # not imports that execute while the containing module initializes.
        # A canonical literal anchor is finite and resolves only to a real
        # local source package, so retain it even when optional lazy imports
        # stay masked by the ordinary module-scope policy.
        top_level_only=False,
    ) + _literal_dunder_import_names(
        # ``m = __import__('genapi')`` imports a sibling module as surely as
        # ``import genapi`` (NumPy's verify_c_api_version.py does this).
        source,
        masked_source,
        not top_level_only,
    )
    return (
        modules,
        _iter_source_import_from_specs(masked_source, top_level_only=top_level_only),
        _source_module_attribute_names(masked_source),
        source_declares_runtime_port_module(source),
    )


def _find_named_siblings(source: str, package: str) -> list[str]:
    """The modules directly in ``package`` that a source names in any scope."""
    source = _without_attribute_and_inactive_runtime_imports(source)
    masked_source = _source_import_discovery_text(source)
    found: list[str] = []
    if package not in masked_source:
        return found
    prefix = package + "."
    for name in _iter_source_import_specs(masked_source, top_level_only=False):
        if name.startswith(prefix) and "." not in name[len(prefix):]:
            found.append(name)
    for name, items in _iter_source_import_from_specs(masked_source, top_level_only=False):
        if name == package:
            for item in items:
                if item and item != "*" and "." not in item:
                    found.append(prefix + item)
        elif name.startswith(prefix) and "." not in name[len(prefix):]:
            found.append(name)
    return found


def _is_foreign_extern_import(src: str, importer_src: str) -> bool:
    """Whether a file outside the compiler package imports its pcc.extern.

    The compiler consumes these declarations, so a program elsewhere never
    compiles the module. A script below a pcc checkout resolved it there, and
    compiled the compiler package, os and re with it: a three-line program
    took 522 s on a CI runner. Modules of the compiler package keep the edge.
    """
    package = os.path.dirname(os.path.realpath(src))
    if os.path.basename(src) == "__init__.py":
        package = os.path.dirname(package)
    importer = os.path.realpath(importer_src)
    if importer.startswith(package + os.sep):
        return False
    for candidate in _pcc_package_dir_candidates():
        if os.path.realpath(candidate) == package:
            return True
    return False


def _package_defines_getattr(path: Optional[str]) -> bool:
    if path is None or os.path.basename(path) != "__init__.py":
        return False
    with open(path, "r", encoding="utf-8") as stream:
        source = stream.read()
    return ("__getattr__" in source
            and _source_defines_module_getattr(_source_import_discovery_text(source)))


def _resolves_owned_unsafe_provider(root_dir: str) -> bool:
    """Preserve alternate providers after ordinary nearest-first resolution."""
    try:
        resolved = _resolve_module_src_for_import(root_dir, "pcc.unsafe")
        if resolved is None:
            return False
        owned = os.path.join(_PCC_DIR, "unsafe", "__init__.py")
        return os.path.realpath(resolved) == os.path.realpath(owned)
    except Exception:
        # An optional proof must not introduce a new compilation failure.
        return False


def _package_import_targets(
    src_path: str,
    mod_name: str,
    *,
    root_dir: Optional[str] = None,
    top_level_only: bool = False,
    include_relative: bool = True,
    include_same_package_absolute: bool = True,
    consumed_unsafe_imports: bool = False,
) -> list[tuple[str, str]]:
    """Return package-local import targets for ``src_path``.

    This includes:
    - relative imports such as ``from .foo import bar``
    - absolute same-package imports such as ``from pcc.driver.cli_core import cli_main``

    The second form is kept intentionally narrow: only imports whose module path
    starts with the current package root are considered, so stdlib / third-party
    absolute imports still stay out of the native source closure.
    """
    if "." not in mod_name and os.path.basename(src_path) != "__init__.py":
        return []
    if root_dir is None:
        root_dir = _module_root_from_src(src_path, mod_name)

    source = _source_text(src_path)

    current_pkg = _package_parts_for_module(src_path, mod_name)
    package_root = mod_name.split(".")[0]
    targets: list[tuple[str, str]] = []
    seen_targets: set[str] = set()
    import_specs = _ask(
        "names imported by a package" if top_level_only else "names imported by a package in any scope",
        source, lambda: _find_package_import_specs(source, top_level_only),
    )
    for module_spec, imported_names in import_specs:
        if (consumed_unsafe_imports and module_spec == "pcc.unsafe"
                and _resolves_owned_unsafe_provider(root_dir)):
            continue
        candidate_mods: list[str] = []
        level = 0
        while level < len(module_spec) and module_spec[level] == ".":
            level += 1
        module_name = module_spec[level:]
        if level > 0 and include_relative:
            up = level - 1
            if up > len(current_pkg):
                continue
            base_pkg = current_pkg[: len(current_pkg) - up]
            if module_name:
                # ``from .sub.deep import x`` executes ``sub`` before
                # ``sub.deep``. The packages above the dots already hold the
                # importer; those between the dots and the leaf are named here.
                spec_parts = module_name.split(".")
                for index in range(1, len(spec_parts)):
                    parent_mod = _join_dotted_parts(base_pkg + spec_parts[:index])
                    parent_src = _resolve_module_src_for_import(root_dir, parent_mod)
                    if parent_src is not None and os.path.basename(parent_src) == "__init__.py":
                        candidate_mods.append(parent_mod)
                candidate_mods.append(
                    _join_dotted_parts(base_pkg + spec_parts)
                )
                for imported_name in imported_names:
                    candidate_mods.append(
                        _join_dotted_parts(
                            base_pkg + module_name.split(".") + imported_name.split(".")
                        )
                    )
            else:
                # ``from . import name`` may bind an attribute exported by the
                # package ``__init__.py`` rather than a sibling module.  Add
                # the package only when at least one imported name does not
                # resolve as a real module; otherwise preserve the bounded
                # sibling-only closure used by bootstrap.
                package_attribute_needed = not imported_names
                for imported_name in imported_names:
                    imported_mod = _join_dotted_parts(
                        base_pkg + imported_name.split(".")
                    )
                    candidate_mods.append(imported_mod)
                    if _resolve_module_src_for_import(root_dir, imported_mod) is None:
                        package_attribute_needed = True
                if package_attribute_needed:
                    candidate_mods.insert(0, _join_dotted_parts(base_pkg))
        elif module_name and include_same_package_absolute:
            if module_name == "pcc.extern" and _native_stdlib_root_for_path(src_path) is not None:
                # The compiler consumes a stdlib port's extern declarations,
                # as _top_level_import_targets does. pcc.stdlib._structseq
                # shares the compiler's package, so every program importing
                # time compiled pcc.extern, and with it types, re and os.
                continue
            mod_parts = module_name.split(".")
            if mod_parts and mod_parts[0] == package_root:
                candidate_mods.append(module_name)
                for imported_name in imported_names:
                    candidate_mods.append(
                        _join_dotted_parts(mod_parts + imported_name.split("."))
                    )
        for target_mod in candidate_mods:
            if not target_mod or target_mod in seen_targets:
                continue
            if not provider_exists(target_mod) and _native_stdlib_root_for_path(src_path) is not None:
                continue
            target_src = _resolve_module_src_for_import(root_dir, target_mod)
            if target_src is None:
                continue
            seen_targets.add(target_mod)
            targets.append((target_src, target_mod))
    return targets


def _find_package_import_specs(source: str, top_level_only: bool) -> list[tuple[str, list[str]]]:
    return _iter_source_import_from_specs(
        _source_import_discovery_text(_without_attribute_and_inactive_runtime_imports(source)),
        top_level_only=top_level_only,
    )


def _program_owns_module(script_dir: str, src_path: str, mod_name: str) -> bool:
    """Whether a script's program brings this module itself: its file is the
    one its name finds beside the script, and no installed package holds it.

    The command line lists the script's own directory as a package site, so
    being below a site says nothing here; a package's manifest does.
    """
    if mod_name == "pcc" or mod_name.startswith("pcc."):
        return False
    own_src = _resolve_module_src(script_dir, mod_name)
    if own_src is None:
        return False
    return (
        str(os.path.abspath(own_src)) == str(os.path.abspath(src_path))
        and _package_site_package_root_for_src(src_path) is None
    )


def _program_function_import_targets(
    script_dir: str,
    src_path: str,
    mod_name: str,
    source: str,
) -> list[tuple[str, str]]:
    """The program's own modules that its module ``mod_name`` names anywhere,
    function and class bodies included.

    A function-local import runs when the function does, and a module the
    closure left out raised ``ModuleNotFoundError`` there. Installed packages
    and the pcc-owned stdlib keep the module-scope boundary on both ends:
    their functions import optional subtrees the program never reaches.
    """
    if not _program_owns_module(script_dir, src_path, mod_name):
        return []
    targets = _top_level_import_targets(
        script_dir,
        source,
        top_level_only=False,
        importer_src=src_path,
    )
    targets.extend(
        _package_import_targets(
            src_path,
            mod_name,
            root_dir=_module_root_from_src(src_path, mod_name),
        )
    )
    return [
        (target_src, target_mod) for target_src, target_mod in targets
        if _program_owns_module(script_dir, target_src, target_mod)
    ]


# What CPython has imported before it puts the script's directory on sys.path:
# a file of the program with one of these names is never what an import finds.
_STARTUP_MODULES = (
    "_abc", "_codecs", "_collections_abc", "_io", "_sitebuiltins", "_stat", "_thread", "_warnings", "_weakref",
    "abc", "builtins", "codecs", "encodings", "errno", "genericpath", "io", "linecache", "marshal", "os",
    "posixpath", "site", "stat", "sys", "time", "zipimport",
)


def _collect_relative_module_closure(
    entry_src: str,
    *,
    include_same_package_absolute: bool = False,
    recurse_same_package_absolute: bool = False,
) -> tuple[list[str], list[str]]:
    """Return ``([src...], [module_name...])`` for a package entry plus
    recursively imported relative siblings and, optionally, a one-hop
    same-package absolute-import leaf set."""
    entry_src = str(os.path.abspath(entry_src))
    entry_mod = _entry_module_name_from_src(entry_src)
    with open(entry_src, "r", encoding="utf-8") as f:
        entry_source = f.read()
    # Only a single entry with no other imports can make this local proof.
    # Do not apply it to discovered providers or multiple source roots: their
    # lazy runtime obligations may be outside the module-scope import scan.
    consumed_unsafe_imports = source_has_only_consumed_unsafe_imports(entry_source)
    if "." not in entry_mod:
        root_dir = str(os.path.dirname(entry_src))
        ordered_srcs = [entry_src]
        ordered_mods = [entry_mod]
        seen = {entry_mod: entry_src}
        queue = [(entry_src, entry_mod)]
        # Whether a module of the closure (the entry included) imports the
        # entry script by its own name. CPython runs the script as
        # ``__main__``; that import finds no ``sys.modules`` entry under the
        # script's name, so it executes the same file again as a second,
        # separate module named after the file (Cython's ``cython.py`` and
        # its ``Cython.Utils``'s ``import cython``).
        entry_imported = False
        program = _native_stdlib_root_for_path(entry_src) is None
        while queue:
            src_path, mod_name = queue.pop(0)
            with open(src_path, "r", encoding="utf-8") as f:
                source = f.read()
            # The ENTRY module's imports are scanned INCLUDING indented ones
            # (module-level ``try:``/``if:`` blocks and lazy function-level
            # imports), so e.g. ``try: from p import real`` / ``if cond: import
            # p.sub`` is discovered and compiled natively instead of tripping
            # the no-libpython gate ("imports still lower through CPython
            # fallback").  ``add_candidate`` only adds names that resolve to a
            # real module file under the source root, so a missing / optional
            # C-extension import inside a ``try`` is still left to
            # ``py_cpy_import`` (its runtime ImportError is caught as usual).
            # The entry retains its existing all-indentation scan for lazy
            # imports.  Discovered dependencies use the module-scope scanner:
            # it includes eager imports nested in try/if/else suites while
            # excluding function/class-body lazy imports that are outside the
            # initialization claim, except those between the program's own
            # modules.  Resolution remains bounded to real files under
            # root_dir / PCC_PACKAGE_SITE.
            is_entry = mod_name == entry_mod
            targets = _top_level_import_targets(
                root_dir,
                source,
                top_level_only=not is_entry,
                consumed_unsafe_imports=consumed_unsafe_imports and is_entry,
                importer_src=src_path,
                include_declared=is_entry and recurse_same_package_absolute,
            )
            local_root = _module_root_from_src(src_path, mod_name)
            targets.extend(
                _package_import_targets(
                    src_path,
                    mod_name,
                    root_dir=local_root,
                    top_level_only=not is_entry,
                    include_relative=True,
                    include_same_package_absolute=True,
                    consumed_unsafe_imports=consumed_unsafe_imports and is_entry,
                )
            )
            if not is_entry:
                targets.extend(
                    _program_function_import_targets(root_dir, src_path, mod_name, source)
                )
            for target_src, target_mod in targets:
                if (program and target_mod in _STARTUP_MODULES
                        and _native_stdlib_root_for_path(target_src) is None):
                    continue
                if target_mod == entry_mod and entry_mod != "__main__":
                    entry_imported = True
                if target_mod in seen:
                    continue
                target_src = str(os.path.abspath(target_src))
                seen[target_mod] = target_src
                ordered_srcs.append(target_src)
                ordered_mods.append(target_mod)
                queue.append((target_src, target_mod))
        if entry_imported:
            # The program's entry becomes ``__main__``, as a script beside a
            # package of its name does (entry_module_name_from_src), and the
            # file is compiled once more under its own name for the import.
            # That copy's imports are a subset of the entry's (which were
            # scanned at every indentation), so the closure is complete.
            ordered_mods[0] = "__main__"
            ordered_srcs.append(entry_src)
            ordered_mods.append(entry_mod)
        elif program and entry_mod in _STARTUP_MODULES:
            ordered_mods[0] = "__main__"
        return ordered_srcs, ordered_mods

    root_dir = _module_root_from_src(entry_src, entry_mod)
    script_dir = _script_search_dir(entry_src, entry_mod)
    ordered_srcs = [entry_src]
    ordered_mods = [entry_mod]
    seen = {entry_mod: entry_src}
    queue = [(entry_src, entry_mod)]

    if include_same_package_absolute:
        for target_src, target_mod in _package_import_targets(
            entry_src,
            entry_mod,
            root_dir=root_dir,
            include_relative=False,
            include_same_package_absolute=True,
            consumed_unsafe_imports=consumed_unsafe_imports,
        ):
            if target_mod in seen:
                continue
            target_src = str(os.path.abspath(target_src))
            seen[target_mod] = target_src
            ordered_srcs.append(target_src)
            ordered_mods.append(target_mod)
            if recurse_same_package_absolute:
                queue.append((target_src, target_mod))

    while queue:
        src_path, mod_name = queue.pop(0)
        local_root = _module_root_from_src(src_path, mod_name)
        targets = _package_import_targets(
            src_path,
            mod_name,
            root_dir=local_root,
            top_level_only=src_path != entry_src and "." not in mod_name,
            include_relative=True,
            include_same_package_absolute=False,
            consumed_unsafe_imports=consumed_unsafe_imports and src_path == entry_src,
        )
        if recurse_same_package_absolute:
            # Keep historical same-package lazy edges; absolute resolution uses
            # the entry's stable search root, independent of importer location.
            targets.extend(
                _package_import_targets(
                    src_path,
                    mod_name,
                    root_dir=root_dir,
                    top_level_only=src_path != entry_src and "." not in mod_name,
                    include_relative=False,
                    include_same_package_absolute=True,
                    consumed_unsafe_imports=(
                        consumed_unsafe_imports and src_path == entry_src
                    ),
                )
            )
            # Executable package entries need the same locally resolved eager
            # absolute-import edges as plain script entries. A dependency can
            # import a sibling package solely to retain its native ABI exports.
            with open(src_path, "r", encoding="utf-8") as stream:
                source = stream.read()
            targets.extend(
                _top_level_import_targets(
                    root_dir,
                    source,
                    top_level_only=src_path != entry_src,
                    importer_src=src_path,
                    consumed_unsafe_imports=(
                        consumed_unsafe_imports and src_path == entry_src
                    ),
                    script_dir=script_dir,
                    include_declared=src_path == entry_src,
                )
            )
        for target_src, target_mod in targets:
            if target_mod in seen:
                continue
            target_src = str(os.path.abspath(target_src))
            seen[target_mod] = target_src
            ordered_srcs.append(target_src)
            ordered_mods.append(target_mod)
            queue.append((target_src, target_mod))

    return ordered_srcs, ordered_mods


def _collect_multi_source_relative_closure(
    src_paths: list[str],
    module_names: list[str],
    *,
    recursive_stdlib: bool = False,
    entry_module: Optional[str] = None,
) -> tuple[list[str], list[str]]:
    """Return explicit sources plus their package-local source closure.

    Relative imports retain the historical recursive scan used by the
    bootstrap compiler closure, including top-level package initializers.
    Module-scope absolute imports follow ordinary local/project/package-site
    resolution, including other packages that provide native ABI exports.
    Explicit modules also retain function-local references to their direct
    siblings, and a plain script's own modules retain them to one another.
    Other discovered modules retain their original lazy absolute-import
    boundary. With recursive_stdlib, the second walk adds reachable PCC
    standard library providers. Unresolved imports stay in the program so
    they raise at the original execution point.
    """
    ordered_srcs: list[str] = []
    ordered_mods: list[str] = []
    for p in src_paths:
        ordered_srcs.append(str(os.path.abspath(p)))
    for m in module_names:
        ordered_mods.append(str(m))
    seen = {
        mod_name: src_path for src_path, mod_name in zip(ordered_srcs, ordered_mods)
    }
    queue = list(zip(ordered_srcs, ordered_mods))
    absolute_root = _module_root_from_src(queue[0][0], queue[0][1]) if queue else ""
    # Absolute imports search the entry's directory first. Another listed
    # source is an ordinary module, whose neighbours must not shadow stdlib.
    script = 0
    if entry_module in ordered_mods:
        script = ordered_mods.index(entry_module)
    script_dir = _script_search_dir(queue[script][0], queue[script][1]) if queue else None
    # A plain script's directory holds the modules its program owns; an entry
    # inside a package keeps the package's own rules below.
    program_dir = ""
    if queue and "." not in queue[script][1]:
        program_dir = str(os.path.dirname(queue[script][0]))
    queue_i = 0
    while queue_i < len(queue):
        src_path, mod_name = queue[queue_i]
        queue_i += 1
        root_dir = _module_root_from_src(src_path, mod_name)
        source = _source_text(src_path)
        # Multi-file admission also serves single-entry direct-indexed builds.
        # Re-prove the sole original root before rediscovering its imports;
        # multiple roots and discovered providers keep their ordinary edges.
        consumed_unsafe_imports = (
            len(src_paths) == 1
            and len(module_names) == 1
            and queue_i == 1
            and source_has_only_consumed_unsafe_imports(source)
        )
        targets = _top_level_import_targets(
            absolute_root,
            source,
            top_level_only=True,
            consumed_unsafe_imports=consumed_unsafe_imports,
            script_dir=script_dir,
            importer_src=src_path,
            sibling_package=(
                _join_dotted_parts(_package_parts_for_module(src_path, mod_name))
                if queue_i <= len(src_paths) and "." in mod_name and not consumed_unsafe_imports
                else ""
            ),
        )
        targets.extend(
            _package_import_targets(
                src_path,
                mod_name,
                root_dir=root_dir,
                top_level_only="." not in mod_name,
                include_relative=True,
                include_same_package_absolute=False,
                consumed_unsafe_imports=consumed_unsafe_imports,
            )
        )
        targets.extend(
            _package_import_targets(
                src_path,
                mod_name,
                root_dir=root_dir,
                top_level_only=True,
                include_relative=False,
                include_same_package_absolute=True,
                consumed_unsafe_imports=consumed_unsafe_imports,
            )
        )
        if program_dir:
            targets.extend(
                _program_function_import_targets(program_dir, src_path, mod_name, source)
            )
        unlinked = ()
        if _native_stdlib_root_for_path(src_path) is not None:
            unlinked = _unlinked_imports(mod_name)
        for target_src, target_mod in targets:
            if target_mod in seen:
                continue
            if ((target_mod in unlinked or not provider_exists(target_mod))
                    and _native_stdlib_root_for_path(target_src) is not None):
                # The passes for library modules add an unlinked one where a
                # program can reach it. Another platform's stays out.
                continue
            target_src = str(os.path.abspath(target_src))
            seen[target_mod] = target_src
            ordered_srcs.append(target_src)
            ordered_mods.append(target_mod)
            queue.append((target_src, target_mod))

    if recursive_stdlib:
        _expand_recursive_stdlib(ordered_srcs, ordered_mods, seen)

    _expand_native_extension_module_object_ports(
        ordered_srcs,
        ordered_mods,
        seen,
    )

    return ordered_srcs, ordered_mods


def _filter_ir_scaffold_closure(
    src_paths: list[str],
    module_names: list[str],
    *,
    ir_scaffold_mode: str,
    link_providers: bool = True,
) -> tuple[list[str], list[str]]:
    """Map ON-mode IR scaffold imports to their real link provider.

    ``from pcc.ir.compat import ir`` is a compile-time scaffold
    import in ON mode. The linked stage binary needs definitions from
    ``pcc.ir.ir`` for the emitted ``user_pcc_ir_ir_*``
    calls, but it does not need ``compat.py`` or the LLVM-C/JIT
    ``binding.py`` module. Keeping those in the source closure is what
    drags libpython back into the self backend path.

    ``link_providers=False`` is for a per-module request that does not link:
    pipeline/codegen modules then keep their provider calls external instead
    of adding ``pcc.ir.ir`` as a second source.
    """
    if ir_scaffold_mode != "on":
        return src_paths, module_names
    skip = {"pcc.ir.compat"}
    saw_compat = False
    need_ir_provider = False
    out_srcs: list[str] = []
    out_mods: list[str] = []
    seen: set[str] = set()
    root_dir = None

    limit = len(src_paths)
    if len(module_names) < limit:
        limit = len(module_names)
    i = 0
    while i < limit:
        src = src_paths[i]
        mod = module_names[i]
        if root_dir is None and (mod == "pcc" or mod.startswith("pcc.")):
            root_dir = _module_root_from_src(src, mod)
        if link_providers and (
            mod == "pcc.frontends.python.pipeline"
            or mod.startswith("pcc.frontends.python.codegen")
        ):
            need_ir_provider = True
        if mod == "pcc.ir.compat":
            saw_compat = True
            need_ir_provider = True
            if "pcc.ir.ir" not in seen and root_dir is not None:
                ir_src = _resolve_module_src(root_dir, "pcc.ir.ir")
                if ir_src is not None:
                    out_srcs.append(str(os.path.abspath(ir_src)))
                    out_mods.append("pcc.ir.ir")
                    seen.add("pcc.ir.ir")
            i += 1
            continue
        if mod in skip:
            i += 1
            continue
        if mod in seen:
            i += 1
            continue
        out_srcs.append(src)
        out_mods.append(mod)
        seen.add(mod)
        i += 1
    if saw_compat or need_ir_provider:
        if "pcc.ir.ir" not in seen and root_dir is not None:
            ir_src = _resolve_module_src(root_dir, "pcc.ir.ir")
            if ir_src is not None:
                out_srcs.append(str(os.path.abspath(ir_src)))
                out_mods.append("pcc.ir.ir")
                seen.add("pcc.ir.ir")
    return out_srcs, out_mods


def _append_unique_path(paths: list[str], path: Optional[str]) -> None:
    if path is None:
        return
    path = str(path or "").strip()
    if not path:
        return
    path = os.path.abspath(path)
    for existing in paths:
        if existing == path:
            return
    paths.append(path)


def _path_is_under(path: str, root: str) -> bool:
    if not path or not root:
        return False
    normalized = os.path.realpath(os.path.abspath(path))
    normalized_root = os.path.realpath(os.path.abspath(root))
    try:
        return os.path.commonpath([normalized_root, normalized]) == normalized_root
    except ValueError:
        return False


def _path_is_under_any(path: str, roots: list[str]) -> bool:
    for root in roots:
        if _path_is_under(path, root):
            return True
    return False


def _append_pcc_package_dir_candidate(paths: list[str], path: Optional[str]) -> None:
    if path is None:
        return
    path = str(path or "").strip()
    if not path:
        return
    path = os.path.abspath(path)
    _append_pcc_package_dir_candidate_absolute(paths, path)


def _append_pcc_package_dir_candidate_absolute(paths: list[str], path: str) -> None:
    _append_unique_path(paths, path)
    _append_unique_path(paths, os.path.join(path, "pcc"))
    if os.path.basename(path) == "stdlib":
        _append_unique_path(paths, os.path.dirname(path))


def _append_pcc_package_dir_ancestors(paths: list[str], path: Optional[str]) -> None:
    if path is None:
        return
    path = str(path or "").strip()
    if not path:
        return
    cur = os.path.abspath(path)
    if os.path.isfile(cur):
        cur = os.path.dirname(cur)
    while cur:
        _append_pcc_package_dir_candidate(paths, cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent


def _pcc_package_dir_has_native_stdlib(path: str) -> bool:
    return os.path.isfile(os.path.join(path, "stdlib", "__init__.py"))


def _pcc_package_dir_candidates_uncached() -> list[str]:
    candidates: list[str] = []
    _append_pcc_package_dir_candidate(
        candidates,
        os.environ.get("PCC_PY_STDLIB_ROOT"),
    )
    _append_pcc_package_dir_candidate(
        candidates,
        os.environ.get("PCC_SOURCE_ROOT"),
    )
    _append_pcc_package_dir_candidate(
        candidates,
        os.environ.get("PCC_REPO_ROOT"),
    )
    _append_pcc_package_dir_candidate(candidates, _PCC_DIR)
    _append_pcc_package_dir_candidate(candidates, _PIPELINE_DIR)
    _append_pcc_package_dir_candidate(candidates, os.path.dirname(_PY_RUNTIME_DIR))
    try:
        if len(sys.argv) > 0:
            _append_pcc_package_dir_ancestors(candidates, sys.argv[0])
    except Exception:
        pass
    try:
        _append_pcc_package_dir_ancestors(candidates, sys.executable)
    except Exception:
        pass
    _append_pcc_package_dir_ancestors(candidates, os.getcwd())
    out: list[str] = []
    for candidate in candidates:
        if _pcc_package_dir_has_native_stdlib(candidate):
            _append_unique_path(out, candidate)
    return out


# Cache only bounded lexical path work, never a filesystem observation or a
# provider answer. Normalize every dynamic anchor and recheck each initial
# ancestor's file-versus-directory status on EVERY call. Every candidate's
# stdlib/__init__.py existence is also checked on EVERY call. This makes a
# cwd, environment, argv, executable, drive-relative spelling, or file/status
# change visible without a process-wide filesystem snapshot or mtime heuristic.
_PCC_PACKAGE_PATH_JOIN = os.path.join
_PCC_PACKAGE_PATH_ABSPATH = os.path.abspath
_PCC_PACKAGE_PATH_BASENAME = os.path.basename
_PCC_PACKAGE_PATH_DIRNAME = os.path.dirname
_PCC_PACKAGE_PATH_ISFILE = os.path.isfile
_PCC_PACKAGE_APPEND_CANDIDATE = _append_pcc_package_dir_candidate
_PCC_PACKAGE_APPEND_ABSOLUTE = _append_pcc_package_dir_candidate_absolute
_PCC_PACKAGE_APPEND_ANCESTORS = _append_pcc_package_dir_ancestors
_PCC_PACKAGE_APPEND_UNIQUE = _append_unique_path
_PCC_PACKAGE_HAS_STDLIB = _pcc_package_dir_has_native_stdlib


def _pcc_package_lexical_anchor(path: Optional[str], ancestor: bool = False) -> str:
    if path is None:
        return ""
    path = str(path or "").strip()
    if not path:
        return ""
    path = os.path.abspath(path)
    if ancestor and os.path.isfile(path):
        path = os.path.dirname(path)
    return path


def _pcc_package_lexical_key() -> list[str]:
    key = [
        _pcc_package_lexical_anchor(os.environ.get("PCC_PY_STDLIB_ROOT")),
        _pcc_package_lexical_anchor(os.environ.get("PCC_SOURCE_ROOT")),
        _pcc_package_lexical_anchor(os.environ.get("PCC_REPO_ROOT")),
        _pcc_package_lexical_anchor(_PCC_DIR),
        _pcc_package_lexical_anchor(_PIPELINE_DIR),
        _pcc_package_lexical_anchor(os.path.dirname(_PY_RUNTIME_DIR)),
    ]
    argv = ""
    try:
        if len(sys.argv) > 0:
            argv = _pcc_package_lexical_anchor(sys.argv[0], ancestor=True)
    except Exception:
        pass
    executable = ""
    try:
        executable = _pcc_package_lexical_anchor(sys.executable, ancestor=True)
    except Exception:
        pass
    key.append(argv)
    key.append(executable)
    key.append(_pcc_package_lexical_anchor(os.getcwd(), ancestor=True))
    return key


def _build_pcc_package_lexical_plan(key: list[str]) -> tuple[list[str], list[str]]:
    candidates: list[str] = []
    for index in range(6):
        if key[index]:
            _append_pcc_package_dir_candidate_absolute(candidates, key[index])
    for index in range(6, len(key)):
        cur = key[index]
        while cur:
            _append_pcc_package_dir_candidate(candidates, cur)
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
    probes: list[str] = []
    for candidate in candidates:
        probes.append(os.path.join(candidate, "stdlib", "__init__.py"))
    return candidates, probes


def _pcc_package_dir_candidates() -> list[str]:
    return _module_lookup.look("pcc package directories", "", _find_pcc_package_dir_candidates)


def _find_pcc_package_dir_candidates(_name: str) -> list[str]:
    # Preserve private hook/custom path implementations and their ordering.
    if (os.path.join is not _PCC_PACKAGE_PATH_JOIN
            or os.path.abspath is not _PCC_PACKAGE_PATH_ABSPATH
            or os.path.basename is not _PCC_PACKAGE_PATH_BASENAME
            or os.path.dirname is not _PCC_PACKAGE_PATH_DIRNAME
            or os.path.isfile is not _PCC_PACKAGE_PATH_ISFILE
            or _append_pcc_package_dir_candidate is not _PCC_PACKAGE_APPEND_CANDIDATE
            or _append_pcc_package_dir_candidate_absolute is not _PCC_PACKAGE_APPEND_ABSOLUTE
            or _append_pcc_package_dir_ancestors is not _PCC_PACKAGE_APPEND_ANCESTORS
            or _append_unique_path is not _PCC_PACKAGE_APPEND_UNIQUE
            or _pcc_package_dir_has_native_stdlib is not _PCC_PACKAGE_HAS_STDLIB):
        return _pcc_package_dir_candidates_uncached()
    key = _pcc_package_lexical_key()
    # The plan's three pieces must be observed as one immutable local value
    # even if another compiler thread refreshes the bounded cache.
    # Publish as one tuple rather than separately assigning parallel globals.
    return _pcc_package_dir_candidates_from_key(key)


_PCC_PACKAGE_LEXICAL_PLAN: Optional[tuple[list[str], list[str], list[str]]] = None


def _pcc_package_dir_candidates_from_key(key: list[str]) -> list[str]:
    global _PCC_PACKAGE_LEXICAL_PLAN
    plan = _PCC_PACKAGE_LEXICAL_PLAN
    if plan is None or plan[0] != key:
        try:
            candidates, probes = _build_pcc_package_lexical_plan(key)
        except Exception:
            # The old argv/executable ancestor probes swallow their own
            # discovery errors. Do not retain a partial or exceptional plan.
            return _pcc_package_dir_candidates_uncached()
        plan = (key, candidates, probes)
        _PCC_PACKAGE_LEXICAL_PLAN = plan
    out: list[str] = []
    candidates = plan[1]
    probes = plan[2]
    for index in range(len(candidates)):
        if os.path.isfile(probes[index]):
            _append_unique_path(out, candidates[index])
    return out


def _pcc_dir_of_library_importer(importer_src: str, imports_component: bool) -> Optional[str]:
    """The ``pcc`` directory whose library ``importer_src`` belongs to: that of
    a stdlib port, and for the import of an owned component also that of
    another one. None for a program's own source."""
    stdlib_root = _native_stdlib_root_for_path(importer_src)
    if stdlib_root is not None:
        return str(os.path.dirname(stdlib_root))
    if not imports_component:
        return None
    normalized = str(os.path.abspath(importer_src))
    for pcc_package_dir in _pcc_package_dir_candidates():
        prefix = str(os.path.abspath(pcc_package_dir)) + os.sep
        if normalized.startswith(prefix) and normalized.endswith(".py"):
            parts = normalized[len(prefix):-3].split(os.sep)
            if parts[-1] == "__init__":
                parts.pop()
            if _pipeline_import_policy.is_pcc_owned_component("pcc." + ".".join(parts)):
                return pcc_package_dir
    return None


def _locate_pcc_owned_component_source(mod_name: str) -> Optional[str]:
    """Resolve an allow-listed first-party component from the pcc tree.

    This is intentionally separate from stdlib discovery. The allow-list names
    runtime components shared with providers, such as the semantic target, and
    the Python parser that eval and exec use;
    arbitrary pcc compiler internals are never admitted through this route.
    """
    if not _pipeline_import_policy.is_pcc_owned_component(mod_name):
        return None
    relative_parts = mod_name.split(".")[1:]
    if not relative_parts:
        return None
    for pcc_package_dir in _pcc_package_dir_candidates():
        source = _resolve_module_src(pcc_package_dir, ".".join(relative_parts))
        if source is not None:
            return source
    return None


# Programs build IR through this interface. In ON mode
# _filter_ir_scaffold_closure replaces it with its link provider, pcc.ir.ir.
_IR_SCAFFOLD_INTERFACE_MODULE = "pcc.ir.compat"


def _locate_ir_scaffold_interface_source(mod_name: str) -> Optional[str]:
    """Resolve the IR scaffold interface from the pcc tree for any program.

    A program inside the pcc tree resolves ``pcc.ir.compat`` like any other
    module of its project. A program elsewhere did not, so its closure held
    neither the interface nor the modules it imports. In ON mode the closure
    then had no ``pcc.ir.ir`` provider, and the link failed on every emitted
    ``user_pcc_ir_ir_*`` call. Resolving it here gives both programs the same
    closure. Other pcc modules are not admitted through this route.
    """
    if mod_name != _IR_SCAFFOLD_INTERFACE_MODULE:
        return None
    for pcc_package_dir in _pcc_package_dir_candidates():
        source = _resolve_module_src(pcc_package_dir, "ir.compat")
        if source is not None:
            return source
    return None


def _locate_native_stdlib_module_source(mod_name: str) -> Optional[str]:
    """Resolve only pcc-owned stdlib providers, without a host probe. A module
    that the target platform does not have is not there."""
    if not provider_exists(mod_name):
        return None
    return _module_lookup.look("provider", mod_name, _find_native_stdlib_module_source)


def _find_native_stdlib_module_source(mod_name: str) -> Optional[str]:
    rel = provider_file_name(mod_name).replace(".", os.sep)
    for pcc_package_dir in _pcc_package_dir_candidates():
        for dirname in ("stdlib",):
            root = os.path.join(pcc_package_dir, dirname)
            for pcc_port in (
                os.path.join(root, f"{rel}.py"),
                os.path.join(root, rel, "__init__.py"),
                # Legacy flat dotted filename form.
                os.path.join(root, f"{mod_name}.py"),
            ):
                if os.path.isfile(pcc_port):
                    return pcc_port
    return None


def _native_stdlib_parent_package_sources(mod_name: str) -> list[tuple[str, str]]:
    """Return pcc-owned ``__init__.py`` ancestors for a dotted provider.

    A leaf provider is not a substitute for its package object.  Admitting the
    real parents keeps initialization order and runtime module identity intact
    for generic package providers such as ``urllib.parse`` and
    ``importlib.resources``.
    """
    parts = mod_name.split(".")
    out: list[tuple[str, str]] = []
    index = 1
    while index < len(parts):
        parent_name = ".".join(parts[:index])
        parent_source = _locate_native_stdlib_module_source(parent_name)
        if (
            parent_source is not None
            and os.path.basename(parent_source) == "__init__.py"
        ):
            out.append((parent_name, parent_source))
        index += 1
    return out


def _native_stdlib_root_for_path(path: str) -> Optional[str]:
    return _module_lookup.look("provider root", path, _find_native_stdlib_root_for_path)


def _find_native_stdlib_root_for_path(path: str) -> Optional[str]:
    normalized = os.path.abspath(path)
    candidates = _pcc_package_dir_candidates()
    for pcc_package_dir in candidates:
        root = os.path.abspath(os.path.join(pcc_package_dir, "stdlib"))
        try:
            common = os.path.commonpath([root, normalized])
        except ValueError:
            continue
        if common == root:
            return root
    # Retained ASTs can name a port via a checkout symlink while a worker
    # sees the physical checkout. Keep the spelling used by the importer.
    parent = os.path.dirname(normalized)
    if os.path.basename(parent) == "stdlib":
        for pcc_package_dir in candidates:
            try:
                root = os.path.join(pcc_package_dir, "stdlib")
                if os.path.realpath(parent) == os.path.realpath(root):
                    return parent
            except (OSError, ValueError):
                continue
    return None


def _pcc_log_channel_enabled(channel: str) -> bool:
    raw = str(os.environ.get("PCC_LOG", "") or "").strip()
    if not raw:
        return False
    normalized = raw.lower()
    if normalized in ("1", "true", "yes", "on", "all"):
        return True
    for part in normalized.replace(";", ",").split(","):
        item = part.strip()
        if item == channel or item == "all":
            return True
    return False


def _pcc_json_escape(value: object) -> str:
    text = str(value or "")
    out = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            out += "\\\\"
        elif ch == '"':
            out += '\\"'
        elif ch == "\n":
            out += "\\n"
        elif ch == "\r":
            out += "\\r"
        elif ch == "\t":
            out += "\\t"
        else:
            out += ch
        i += 1
    return out


def _pcc_import_log_line(
    *,
    module: str,
    classification: str,
    source: str,
    provider: Optional[str] = None,
) -> str:
    top = module.split(".")[0] if module else ""
    provider_text = "" if provider is None else provider
    native = classification in (
        "compile_time_only",
        "native_user_module",
        "builtin_native_dispatch",
        "native_stdlib",
    )
    return (
        "{"
        '"schema":"pcc.import_log.v1",'
        '"category":"import",'
        '"event":"route",'
        '"module":"' + _pcc_json_escape(module) + '",'
        '"top":"' + _pcc_json_escape(top) + '",'
        '"classification":"' + _pcc_json_escape(classification) + '",'
        '"native":' + ("true" if native else "false") + ","
        '"provider":"' + _pcc_json_escape(provider_text) + '",'
        '"source":"' + _pcc_json_escape(source) + '"'
        "}"
    )


def _pcc_emit_import_log(
    *,
    module: str,
    classification: str,
    source: str,
    provider: Optional[str] = None,
) -> None:
    if not _pcc_log_channel_enabled("import"):
        return
    line = _pcc_import_log_line(
        module=module,
        classification=classification,
        source=source,
        provider=provider,
    )
    target = str(os.environ.get("PCC_LOG_FILE", "") or "")
    if target and target != "-":
        with open(target, "a", encoding="utf-8") as f:
            f.write(line)
            f.write("\n")
        return
    sys.stderr.write(line + "\n")


def _record_import_classification(
    mod_name: str,
    classification: str,
    *,
    source: str = "classify",
    provider: Optional[str] = None,
) -> str:
    _pcc_emit_import_log(
        module=mod_name,
        classification=classification,
        source=source,
        provider=provider,
    )
    return classification


def _classify_python_import(
    mod_name: str,
    *,
    native_modules: Optional[set[str]] = None,
) -> str:
    """Classify an import without changing the public CPython spelling.

    Return values are deliberately stable strings so tests and bootstrap
    diagnostics can assert the routing boundary:

    - ``compile_time_only``
    - ``native_user_module``
    - ``builtin_native_dispatch``
    - ``native_stdlib``
    - ``cpython_fallback``
    """
    if not mod_name:
        return _record_import_classification(
            mod_name,
            "cpython_fallback",
            source="empty",
        )
    if mod_name in _TEST_FACADE_IMPORT_MODULES:
        return _record_import_classification(
            mod_name,
            "compile_time_only",
            source="test_facade",
        )
    top = mod_name.split(".")[0]
    if top in _COMPILE_TIME_ONLY_IMPORT_MODULES:
        return _record_import_classification(
            mod_name,
            "compile_time_only",
            source="compile_time_only",
        )
    if native_modules is not None and mod_name in native_modules:
        return _record_import_classification(
            mod_name,
            "native_user_module",
            source="native_modules",
        )
    if mod_name in _NATIVE_BUILTIN_IMPORTS or top in _NATIVE_BUILTIN_IMPORTS:
        return _record_import_classification(
            mod_name,
            "builtin_native_dispatch",
            source="builtin_native_dispatch",
        )
    located = _locate_native_stdlib_module_source(mod_name)
    if located is not None and _native_stdlib_root_for_path(located) is not None:
        return _record_import_classification(
            mod_name,
            "native_stdlib",
            source="native_stdlib",
            provider=located,
        )
    return _record_import_classification(
        mod_name,
        "cpython_fallback",
        source="missing_native_provider",
        provider=located,
    )


def _source_uses_native_stdlib(src_path: str) -> bool:
    # A package can call a small factory during module initialization whose
    # body imports a pcc-owned stdlib port (simplejson's OrderedDict chooser is
    # one real shape).  This is dependency discovery, so do not run the full
    # parser a second time for every module before the content cache can be
    # queried.  The bootstrap-safe import scanner preserves statement
    # boundaries while masking strings and comments.
    try:
        source = _source_text(src_path)
    except OSError:
        return False
    for mod_name in _source_absolute_imports_for_discovery(source):
        if _locate_native_stdlib_module_source(mod_name) is not None:
            return True
    return False


def _sources_use_native_stdlib(src_paths: list[str]) -> bool:
    for src_path in src_paths:
        if _source_uses_native_stdlib(src_path):
            return True
    return False




def _absolute_import_scan_source(masked_source, include_function_bodies, canonical):
    # The owned mask emits one LF after every source.splitlines() row.
    # The full-body legacy transform emits exactly that same LF sequence.
    # Preserve the original row scan for custom readers and the eager path.
    if include_function_bodies and canonical:
        return masked_source.replace(":", "\n").replace(";", "\n")
    if include_function_bodies:
        lines = [(line, True) for line in masked_source.splitlines()]
    else:
        lines = _source_module_scope_lines(
            masked_source,
            include_class_bodies=True,
        )
    scan_parts: list[str] = []
    for raw_line, active in lines:
        if active:
            # Both tokens delimit simple statements in valid Python source.
            # Splitting them also covers ``if cond: import mod`` without
            # admitting deferred ``def f(): import mod`` lines, which were
            # marked inactive above.
            scan_parts.append(raw_line.replace(":", "\n").replace(";", "\n"))
        scan_parts.append("\n")
    return "".join(scan_parts)


# Several closures ask this about the same source, and each answer costs a
# complete parse. compile_python_multi drops the dict before codegen.
_FIELD_RUNTIME_USE: dict[str, bool] = {}


# A source without another mention of ``dataclass`` or ``replace`` uses neither
# as a value, and without ``field`` it needs no parse to know.
_DATACLASSES_IMPORT = re.compile(r"^[ \t]*from\s+dataclasses\s+import\s*(?:\(([^)]*)\)|([^\n]*))", re.M)
_DATACLASS_VALUE = re.compile(r"(?<![\w.@])(?:dataclass\b|replace\b(?!\s*\())")


def _may_use_dataclasses_values(source, imported_names) -> bool:
    if "field" in imported_names:
        return True
    for match in _DATACLASSES_IMPORT.finditer(source):
        if re.search(r"\bas\b", match[1] or match[2] or ""):
            return True
    return _DATACLASS_VALUE.search(_DATACLASSES_IMPORT.sub("", source)) is not None


def _dataclass_field_has_runtime_use(source) -> bool:
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.pipeline_import_policy import dataclasses_field_runtime_names

    original = _field_discovery_readers_are_original(source, [])
    if original and source in _FIELD_RUNTIME_USE:
        return _FIELD_RUNTIME_USE[source]
    field_module = parse_and_lift(source, "<field-import-scan>", "<scan>")
    used = bool(dataclasses_field_runtime_names(field_module))
    if original:
        _FIELD_RUNTIME_USE[source] = used
    return used


def release_field_discovery_cache() -> None:
    _FIELD_RUNTIME_USE.clear()


def _source_absolute_imports_for_discovery_with_field_state(
    source: str,
    *,
    include_function_bodies: bool = True,
    field_state=None,
) -> list[str]:
    """Return absolute import module names without constructing an AST.

    Class bodies remain part of module initialization.  Function bodies are
    included only for the narrower pcc-owned-provider decision.
    """
    question = ("modules imported in any scope" if include_function_bodies else "modules imported") + program_question()
    return list(_source_question.answer(
        question, source,
        lambda: _find_absolute_imports(source, include_function_bodies, field_state),
    ))


def _find_absolute_imports(source: str, include_function_bodies: bool, field_state) -> list[str]:
    ordinary_source = type(source) is str
    source = _without_inactive_runtime_imports(source)
    masked_source = _source_import_discovery_text(source)
    canonical = False
    if include_function_bodies and ordinary_source and type(masked_source) is str:
        try:
            canonical = (
                _pipeline_import_scan is _OWNED_IMPORT_SCAN_MODULE
                and _without_inactive_runtime_imports is _OWNED_RUNTIME_MASK_READER
                and _source_import_discovery_text is _OWNED_DISCOVERY_MASK_READER
                and _pipeline_import_scan._owned_attribute_mask_noop_available("")
                and (not masked_source or masked_source.endswith("\n"))
            )
        except NameError:
            pass
    scan_source = _absolute_import_scan_source(
        masked_source, include_function_bodies, canonical,
    )
    out: list[str] = []
    seen: set[str] = set()
    for mod_name in (_iter_source_import_specs(scan_source, top_level_only=False)
                     + _pipeline_import_scan.typing_decorator_modules(source)
                     + _pipeline_import_scan.typing_namespace_modules(source)):
        if mod_name and not mod_name.startswith(".") and mod_name not in seen:
            seen.add(mod_name)
            out.append(mod_name)
    if (include_function_bodies and "_pcc_eval" not in seen
            and _pipeline_import_scan._formatted_source_needs_evaluator(source)):
        seen.add("_pcc_eval")
        out.append("_pcc_eval")
    if (include_function_bodies and "_templatelib" not in seen
            and _pipeline_import_scan._source_uses_template_strings(source)):
        for name in ("_templatelib", "string.templatelib"):
            seen.add(name)
            out.append(name)
    # object.__reduce_ex__() and object.__reduce__() are functions of this
    # provider; a call through super() or of an instance may reach them.
    if (include_function_bodies and "_pcc_reduce" not in seen
            and (".__reduce_ex__(" in masked_source or ".__reduce__(" in masked_source)):
        seen.add("_pcc_reduce")
        out.append("_pcc_reduce")
    # getattr(cls, "__class_getitem__") may reach the member of a builtin type,
    # whose aliases this provider makes.
    if (include_function_bodies and "_pcc_type_alias" not in seen
            and ('"__class_getitem__"' in source or "'__class_getitem__'" in source)):
        seen.add("_pcc_type_alias")
        out.append("_pcc_type_alias")
    # ``__import__(name)`` with a name made at run time can ask for builtins,
    # which every program has in sys.modules.
    if (include_function_bodies and "builtins" not in seen
            and _computed_dunder_import(source, masked_source)):
        seen.add("builtins")
        out.append("builtins")
    for mod_name, imported_names in _iter_source_import_from_specs(
        scan_source,
        top_level_only=False,
    ):
        if mod_name in _RUNTIME_IMPORTED_DIRECTIVE_MODULES:
            # A directive; only ``import __future__`` needs the provider.
            continue
        compile_only = _COMPILE_TIME_ONLY_IMPORT_FROMS.get(mod_name)
        if compile_only is not None and imported_names:
            compile_only_only = True
            for imported_name in imported_names:
                if imported_name not in compile_only:
                    compile_only_only = False
                    break
            if compile_only_only and mod_name == "dataclasses" and _may_use_dataclasses_values(source, imported_names):
                try:
                    if field_state is None:
                        if _dataclass_field_has_runtime_use(source):
                            compile_only_only = False
                    else:
                        reusable = _field_discovery_readers_are_original(source, field_state)
                        if reusable and len(field_state) == 2 and field_state[0] == source:
                            has_runtime_use = field_state[1]
                        else:
                            has_runtime_use = _dataclass_field_has_runtime_use(source)
                            if reusable:
                                field_state.clear()
                                field_state.append(source)
                                field_state.append(has_runtime_use)
                        if has_runtime_use:
                            compile_only_only = False
                except Exception:
                    # An uncertain runtime binding must keep its real owner.
                    compile_only_only = False
            if compile_only_only:
                continue
        if mod_name and not mod_name.startswith(".") and mod_name not in seen:
            seen.add(mod_name)
            out.append(mod_name)
        # ``from package import child`` can name a real child module rather
        # than an attribute exported by ``package``.  Record both finite
        # candidates here; the caller still admits the child only when the
        # stdlib/provider registry resolves an actual source file.  This keeps
        # ordinary exports such as ``from pathlib import Path`` harmless while
        # allowing explicit siblings such as ``unittest.mock`` into the
        # recursive no-libpython closure.
        if (
            mod_name
            and not mod_name.startswith(".")
            and mod_name not in _COMPILE_TIME_ONLY_IMPORT_MODULES
        ):
            for imported_name in imported_names:
                if not imported_name or imported_name == "*":
                    continue
                child_name = mod_name + "." + imported_name
                if child_name not in seen:
                    seen.add(child_name)
                    out.append(child_name)
    if ordinary_source:
        for mod_name in _literal_dunder_import_names(
            source, masked_source, include_function_bodies,
        ):
            if mod_name not in seen:
                seen.add(mod_name)
                out.append(mod_name)
    return out


def _literal_dunder_import_name_at(line: str, start: int) -> str:
    """The module a ``__import__("name"`` call at ``start`` names, or "".

    Only a first argument that is one plain string literal of a dotted
    identifier counts; a computed name is not a dependency anyone can see.
    """
    index = start + len("__import__(")
    while index < len(line) and line[index] in " \t":
        index += 1
    if index >= len(line) or line[index] not in "'\"":
        return ""
    quote = line[index]
    end = line.find(quote, index + 1)
    if end < 0:
        return ""
    name = line[index + 1:end]
    after = end + 1
    while after < len(line) and line[after] in " \t":
        after += 1
    if after >= len(line) or line[after] not in "),":
        return ""
    for part in name.split("."):
        if not part or not (part[0].isalpha() or part[0] == "_"):
            return ""
        for ch in part:
            if not (ch.isalnum() or ch == "_"):
                return ""
    return name


def _literal_dunder_import_names(
    source: str, masked_source: str, include_function_bodies: bool,
) -> list[str]:
    """Modules named by a literal ``__import__("name", ...)`` call.

    ``__import__('pkgutil').extend_path(__path__, __name__)`` (namespace
    package boilerplate, protobuf's google/__init__.py) is an import as real
    as ``import pkgutil``; a native build that leaves the module out makes
    the call raise ModuleNotFoundError.  The masked text keeps lines but not
    columns, so a line counts when its masked form still holds the call and
    its source spells the literal.  Lines follow the same module-scope rule
    as the import statements.
    """
    if "__import__(" not in masked_source:
        return []
    source_lines = source.splitlines()
    masked_lines = masked_source.splitlines()
    active: list[bool] = []
    if include_function_bodies:
        active = [True] * len(masked_lines)
    else:
        for _line, line_active in _source_module_scope_lines(
            masked_source, include_class_bodies=True,
        ):
            active.append(line_active)
    names: list[str] = []
    index = 0
    while index < len(masked_lines) and index < len(source_lines) and index < len(active):
        if active[index] and "__import__(" in masked_lines[index]:
            line = source_lines[index]
            start = line.find("__import__(")
            while start >= 0:
                name = _literal_dunder_import_name_at(line, start)
                if name and name not in names:
                    names.append(name)
                start = line.find("__import__(", start + 1)
        index += 1
    return names


def _imports_below_a_package(line: str, start: int) -> bool:
    """Whether the ``__import__`` call at ``start`` has a name that begins with
    a package, as in ``__import__('encodings.' + name)``."""
    index = start + len("__import__(")
    while index < len(line) and line[index] in " \t":
        index += 1
    if index >= len(line) or line[index] not in "'\"":
        return False
    begin = index + 1
    while index + 1 < len(line) and (line[index + 1].isalnum() or line[index + 1] == "_"):
        index += 1
    return index >= begin and index + 1 < len(line) and line[index + 1] == "."


def _computed_dunder_import(source: str, masked_source: str) -> bool:
    """Whether ``__import__`` is called with a name that is no plain literal
    and that may be the name of a module outside packages."""
    if type(source) is not str or type(masked_source) is not str or "__import__(" not in masked_source:
        return False
    source_lines = source.splitlines()
    masked_lines = masked_source.splitlines()
    index = 0
    while index < len(masked_lines) and index < len(source_lines):
        if "__import__(" in masked_lines[index]:
            line = source_lines[index]
            start = line.find("__import__(")
            while start >= 0:
                if not _literal_dunder_import_name_at(line, start) and not _imports_below_a_package(line, start):
                    return True
                start = line.find("__import__(", start + 1)
        index += 1
    return False


def _field_discovery_readers_are_original(source, field_state):
    if type(source) is not str or type(field_state) is not list:
        return False
    try:
        # Check identities in the defining modules, not by materializing local
        # cross-module function values (which may acquire native adapters).
        from pcc.frontends.python.py_lift import _field_discovery_parser_is_original
        from pcc.frontends.python.pipeline_import_policy import _field_discovery_classifier_is_original
        return _field_discovery_parser_is_original() and _field_discovery_classifier_is_original()
    except Exception:
        return False


def _source_absolute_imports_for_discovery(
    source: str,
    *,
    include_function_bodies: bool = True,
) -> list[str]:
    """Return absolute import module names without constructing an AST.

    Class bodies remain part of module initialization.  Function bodies are
    included only for the narrower pcc-owned-provider decision.
    """
    # Direct callers retain the original uncached reader and failure behavior.
    return _source_absolute_imports_for_discovery_with_field_state(
        source, include_function_bodies=include_function_bodies,
    )


_SOURCE_ABSOLUTE_IMPORTS_FOR_DISCOVERY = _source_absolute_imports_for_discovery


def _source_absolute_import_discovery_pair(source):
    if (type(source) is str and _source_absolute_imports_for_discovery
            is _SOURCE_ABSOLUTE_IMPORTS_FOR_DISCOVERY):
        field_state = []
        eager = _source_absolute_imports_for_discovery_with_field_state(
            source, include_function_bodies=False, field_state=field_state,
        )
        if _source_absolute_imports_for_discovery is _SOURCE_ABSOLUTE_IMPORTS_FOR_DISCOVERY:
            lazy = _source_absolute_imports_for_discovery_with_field_state(
                source, include_function_bodies=True, field_state=field_state,
            )
        else:
            lazy = _source_absolute_imports_for_discovery(source, include_function_bodies=True)
        return eager, lazy
    # Re-read the public hook for the second call, as the original caller did.
    eager = _source_absolute_imports_for_discovery(source, include_function_bodies=False)
    lazy = _source_absolute_imports_for_discovery(source, include_function_bodies=True)
    return eager, lazy


def _source_pcc_native_extension_paths(src_path: str, own_name: str = "") -> list[str]:
    """Installed pcc-native extension artifacts named by one source file.

    ``own_name`` is the module the file defines; without it the file's
    relative imports are left out.
    """
    try:
        source = _source_text(src_path)
    except OSError:
        return []
    package = own_name.split(".") if own_name else []
    if package and os.path.basename(src_path) != "__init__.py":
        package.pop()
    out: list[str] = []
    for module_name in _ask(
        "every name imported in " + ".".join(package), source,
        lambda: _find_every_imported_name(source, package),
    ):
        path = _resolve_pcc_native_extension_path(module_name)
        if path is not None and path not in out:
            out.append(path)
    return out


def _find_every_imported_name(source: str, package: list[str]) -> list[str]:
    """The full names a module of ``package`` imports, each once."""
    source = _without_inactive_runtime_imports(source)
    seen: dict[str, bool] = {}
    for module_name in _iter_source_import_specs(
        source,
        top_level_only=False,
    ):
        seen[module_name] = True
    for module_name, imported_names in _iter_source_import_from_specs(
        source,
        top_level_only=False,
    ):
        if module_name.startswith("."):
            below = module_name.lstrip(".")
            above = len(module_name) - len(below) - 1
            if above >= len(package):
                continue
            parts = package[:len(package) - above]
            if below:
                parts.append(below)
            module_name = ".".join(parts)
        seen[module_name] = True
        for imported_name in imported_names:
            seen[module_name + "." + imported_name] = True
    return list(seen)


# An artifact can have a hundred megabytes, so its bytes are only searched by
# compiled patterns.
_NAME_TOKEN = re.compile(rb"[A-Za-z0-9_.]+")
_C_STRING_NAME = re.compile(rb"\x00([A-Za-z_][A-Za-z0-9_.]{0,511})(?=\x00)")
_MODULE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


def _is_ascii_module_candidate(text: str) -> bool:
    return len(text) <= 512 and _MODULE_NAME.fullmatch(text) is not None


def _packed_string_table_names(data: bytes) -> list[str]:
    """Identifier strings of the packed string tables in a native artifact.

    Cython 3.2 keeps a module's strings, the names of its imports among them,
    as one zlib stream without separators, and their lengths in an array of
    32-bit words. An array fits a stream when its words add up to the size of
    the text and split it into strings with ``__name__`` among them, which
    every Cython module has. Cython 3.3 compresses with its own LZSS code by
    default, and keeps the lengths of str and bytes in two arrays.
    """
    out: list[str] = []
    if _LZSS_MESSAGE in data:
        for entry in _lzss_table_entries(data):
            name = entry.decode("latin-1")
            if _is_ascii_module_candidate(name):
                out.append(name)
    at = data.find(b"x\xda")
    while at >= 0:
        text = b""
        try:
            stream = zlib.decompressobj()
            text = stream.decompress(data[at:at + 4096])
            if not stream.eof:
                text += stream.decompress(data[at + 4096:at + 4194304])
            if not stream.eof:
                text = b""
        except zlib.error:
            text = b""
        if b"__name__" in text:
            for entry in _split_at_known_names(data, text) or _split_by_length_words(data, text):
                name = entry.decode("latin-1")
                if _is_ascii_module_candidate(name):
                    out.append(name)
        at = data.find(b"x\xda", at + 2)
    return out


# The error text of Cython's decompressor, in every module that has one.
_LZSS_MESSAGE = b"LZSS string data decompression failed"


def _lzss_table_entries(data: bytes) -> list[bytes]:
    """The strings of a table that Cython 3.3 compressed. Nothing marks the
    stream, but a reference repeats at least three bytes of the text before
    it: the flag byte at the start has as many literals first."""
    at = 0
    end = len(data) - 32
    while at < end:
        flags = data[at]
        if flags & 7 == 7:
            literals = 3
            while literals < 8 and flags >> literals & 1:
                literals += 1
            # The first reference, 0 <= start of _lzss_text, cannot be long.
            if (literals == 8 or data[at + literals + 1] + data[at + literals + 2] + 3 <= literals) and _is_text(
                    data[at + 1:at + literals + 1]) and _is_text(_lzss_text(data, at, 32)[:32]):
                entries = _split_at_known_names(data, _lzss_text(data, at))
                if entries:
                    return entries
        at += 1
    return []


def _is_text(data: bytes) -> bool:
    """Whether at most one byte in eight is no character of an ASCII text."""
    other = 0
    for byte in data:
        if (byte < 32 and byte not in (9, 10, 13)) or byte > 126:
            other += 1
    return other * 8 <= len(data) if len(data) > 8 else other <= 1


def _lzss_text(data: bytes, at: int, limit: int = 4194304) -> bytes:
    """What Cython's ``__pyx_lzss_decompress`` makes of the bytes at ``at``,
    up to a reference before the start of the text. The size of the text is
    not known here, so other data can follow it."""
    out = bytearray()
    end = len(data) - 32
    while at < end and len(out) < limit:
        flags = data[at]
        at += 1
        for _ in range(8):
            if flags & 1:
                out.append(data[at])
                at += 1
            else:
                low = data[at]
                high = data[at + 1]
                at += 2
                if low < 128:
                    distance = low
                    length = high
                elif high < 128:
                    distance = 128 + (((high << 2) & 0x180) | (low & 0x7F))
                    length = high & 0x1F
                else:
                    distance = 128 + ((high & 0x7F) << 7 | (low & 0x7F))
                    length = data[at]
                    at += 1
                length += 3
                start = len(out) - distance - length
                if start < 0:
                    return bytes(out)
                out += out[start:start + length]
            flags >>= 1
    return bytes(out)


def _split_at_known_names(data: bytes, text: bytes) -> list[bytes]:
    """``text`` cut by the run of 32-bit lengths in ``data`` for which
    ``__name__`` and ``__test__``, which every Cython module has, are entries.
    What follows the run in ``data`` can add entries at the end."""
    before = text.find(b"__name__")
    if before < 0:
        return []
    at = data.find(b"\x08\x00\x00\x00")
    while at >= 0:
        # The lengths ahead of the eight of ``__name__`` add up to its offset.
        first = at
        covered = 0
        while at % 4 == 0 and covered < before and first >= 4:
            first -= 4
            covered += int.from_bytes(data[first:first + 4], "little")
        if at % 4 == 0 and covered == before:
            entries: list[bytes] = []
            start = 0
            while start < len(text) and first + 4 <= len(data):
                size = int.from_bytes(data[first:first + 4], "little")
                if start + size > len(text):
                    break
                entries.append(text[start:start + size])
                start += size
                first += 4
            if b"__name__" in entries and b"__test__" in entries:
                return entries
        at = data.find(b"\x08\x00\x00\x00", at + 1)
    return []


def _split_by_length_words(data: bytes, text: bytes) -> list[bytes]:
    """``text`` cut by the run of 32-bit lengths in ``data`` that fits it, or
    nothing without such a run."""
    total = len(text)
    lengths: list[int] = []
    first = 0
    covered = 0
    at = 0
    end = len(data) - 3
    while at < end:
        length = data[at] | data[at + 1] << 8 | data[at + 2] << 16 | data[at + 3] << 24
        at += 4
        if length > total:
            lengths = []
            first = 0
            covered = 0
            continue
        lengths.append(length)
        covered += length
        while covered > total:
            covered -= lengths[first]
            first += 1
        if covered == total:
            entries: list[bytes] = []
            start = 0
            for size in lengths[first:]:
                entries.append(text[start:start + size])
                start += size
            if b"__name__" in entries:
                return entries
    return []


def _native_extension_literal_module_candidates(path: str) -> list[str]:
    """Extract bounded ASCII identifier tokens from a native artifact.

    The result is only a candidate set. The closure caller requires a real
    Python source provider under a configured package root before accepting a
    token, which filters C symbols, source filenames, diagnostics, and other
    binary strings without relying on an external ``strings`` process.
    """
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return []

    out: list[str] = []
    seen: set[str] = set()
    tokens: set[bytes] = set()
    for match in _NAME_TOKEN.finditer(data):
        token = match.group()
        if token in tokens:
            continue
        tokens.add(token)
        candidate = token.decode("ascii")
        if _is_ascii_module_candidate(candidate):
            seen.add(candidate)
            out.append(candidate)
    for candidate in _packed_string_table_names(data):
        if candidate not in seen:
            seen.add(candidate)
            out.append(candidate)
    return out


def _native_extension_c_string_names(path: str) -> set[str]:
    """Return identifier strings that make up a whole NUL-terminated C
    string in a native artifact, such as the ``"collections"`` a C extension
    passes to ``PyImport_ImportModule``, or a whole entry of a packed string
    table.  A word inside a message (``"expected string"``) is not one."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return set()
    out: set[str] = set()
    for piece in set(_C_STRING_NAME.findall(b"\0" + data)):
        text = piece.decode("ascii")
        if _is_ascii_module_candidate(text):
            out.add(text)
    out.update(_packed_string_table_names(data))
    return out


def _c_string_names_of_extension(path: str) -> set[str]:
    return set(_module_lookup.look("strings of an extension", path, _native_extension_c_string_names))


def _path_spelled_exactly(path: str, root: str) -> bool:
    """True when every component of ``path`` below ``root`` exists with
    exactly this spelling, which a case-insensitive file system does not
    check."""
    path = os.path.abspath(path)
    root = os.path.abspath(root)
    while path != root:
        parent = os.path.dirname(path)
        if parent == path:
            return False
        try:
            entries = os.listdir(parent)
        except OSError:
            return False
        if os.path.basename(path) not in entries:
            return False
        path = parent
    return True


def _admit_native_extension_stdlib_port(
    module_name: str,
    ordered_srcs: list[str],
    ordered_mods: list[str],
    seen: dict[str, str],
) -> bool:
    """Add the pcc stdlib port a C extension imports by name, with its
    package parents.  Modules the compiler lowers itself (sys, os, enum, ...)
    are left to the explicit-import rule below."""
    if module_name.split(".", 1)[0] in _NATIVE_BUILTIN_IMPORTS:
        return False
    top = provider_file_name(module_name).split(".", 1)[0]
    for folder in _pcc_package_dir_candidates():
        if top in _module_names_in(os.path.join(folder, "stdlib")):
            break
    else:
        return False
    provider = _locate_native_stdlib_module_source(module_name)
    stdlib_root = None if provider is None else _native_stdlib_root_for_path(provider)
    if stdlib_root is None or not _path_spelled_exactly(provider, stdlib_root):
        # A case-insensitive file system finds io.py for a binary's "IO".
        return False
    for parent_name, parent_source in _native_stdlib_parent_package_sources(module_name):
        if parent_name in seen:
            continue
        parent_source = str(os.path.abspath(parent_source))
        seen[parent_name] = parent_source
        ordered_srcs.append(parent_source)
        ordered_mods.append(parent_name)
    provider = str(os.path.abspath(provider))
    seen[module_name] = provider
    ordered_srcs.append(provider)
    ordered_mods.append(module_name)
    return True


def _admit_builtin_module_port(
    module_name: str,
    ordered_srcs: list[str],
    ordered_mods: list[str],
    seen: dict[str, str],
) -> None:
    """Add the port of a module that the compiler otherwise lowers by name."""
    provider = _locate_native_stdlib_module_source(module_name)
    if provider is None:
        return
    provider = str(os.path.abspath(provider))
    seen[module_name] = provider
    ordered_srcs.append(provider)
    ordered_mods.append(module_name)


def _sys_providers_of_names(names: set[str]) -> list[str]:
    """The modules that hold the ``sys`` attributes among ``names``, which an
    extension passes to PySys_GetObject: ``sys`` itself, and those that its
    ``__getattr__`` reads."""
    provider = _locate_native_stdlib_module_source("sys")
    if provider is None:
        return []
    targets: list[str] = []
    for owner, name, target in _NAMED_PROVIDER_EDGES:
        if owner == "sys" and name.lstrip(".") in names and target not in targets:
            targets.append(target)
    if targets or not names.isdisjoint(_module_lookup.look("bound names", provider, _names_bound_at_the_margin)):
        return ["sys"] + targets
    return []


def _names_bound_at_the_margin(path: str) -> frozenset[str]:
    """What the unindented statements of a source file define or assign."""
    names: list[str] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            words = line.split()
            if len(words) < 2 or line[0].isspace():
                continue
            if words[0] in ("def", "class"):
                names.append(words[1].split("(")[0].rstrip(":"))
            elif words[1] == "=" or words[0].endswith(":"):
                names.append(words[0].rstrip(":"))
    return frozenset(names)


def _module_names_in(folder: str) -> frozenset[str]:
    """The names that the files and folders of ``folder`` can give a module.
    An extension can have a quarter of a million names, nearly all of them of
    no module, which a look at the files of each would find out slowly."""
    return _module_lookup.look("module names in a folder", folder, _list_module_names)


def _list_module_names(folder: str) -> frozenset[str]:
    try:
        entries = os.listdir(folder)
    except OSError:
        return frozenset()
    return frozenset([entry.split(".", 1)[0] for entry in entries])


def _sibling_of_extension(extension_path: str, name: str) -> Optional[tuple[str, str]]:
    """The module ``name`` of the package that contains an extension, as its
    dotted name and its source or artifact, or None.

    The binary of ``from . import name`` has the undotted name alone."""
    if name not in _module_names_in(str(os.path.dirname(extension_path))):
        return None
    for site_root in _package_site_roots():
        root = str(os.path.abspath(site_root))
        if not extension_path.startswith(root + os.sep):
            continue
        folder = str(os.path.dirname(extension_path))
        if folder == root:
            return None
        module_name = folder[len(root) + 1:].replace(os.sep, ".") + "." + name
        path = _resolve_module_src(root, module_name) or _resolve_pcc_native_extension_path(module_name)
        if path is None:
            return None
        path = str(os.path.abspath(path))
        # The strings of an extension are mostly attribute names: ``Loop`` is
        # not the module ``loop`` on a file system that ignores case.
        if path == extension_path or not path.startswith(root + os.sep) or not _path_spelled_exactly(path, root):
            return None
        return module_name, path
    return None


def _expand_native_extension_module_object_ports(
    ordered_srcs: list[str],
    ordered_mods: list[str],
    seen: dict[str, str],
) -> None:
    """Publish explicitly imported builtin ports beside native extensions.

    Compiler-recognized builtins normally lower directly and therefore do not
    need runtime module objects.  A pcc-native C extension can observe them via
    ``PyImport_ImportModule``, though.  When such an extension is in the source
    graph, add only builtin modules explicitly imported by that graph and only
    when a pcc-Python port exists.  They then use the ordinary compiled-sibling
    registry; no requesting-package dispatch or C semantic module is added.
    """
    extension_paths: list[str] = []
    seen_extension_paths: set[str] = set()
    for index, src in enumerate(ordered_srcs):
        own_name = ordered_mods[index] if index < len(ordered_mods) else ""
        for path in _source_pcc_native_extension_paths(src, own_name):
            if path in seen_extension_paths:
                continue
            seen_extension_paths.add(path)
            extension_paths.append(path)
    if not extension_paths:
        return

    package_queue: list[tuple[str, str]] = []
    scanned = 0
    while scanned < len(extension_paths):
        extension_path = extension_paths[scanned]
        scanned += 1
        c_string_names: Optional[set[str]] = None
        candidates = list(_module_lookup.look(
            "words of an extension", extension_path, _native_extension_literal_module_candidates))
        if "PyCapsule_Import" in candidates or "_PyCapsule_Import" in candidates:
            # Its argument, such as "datetime.datetime_CAPI", names an
            # attribute of the module that it imports.
            c_string_names = _c_string_names_of_extension(extension_path)
            owners = {name.rpartition(".")[0] for name in c_string_names if "." in name}
            c_string_names |= owners
            candidates.extend(sorted(owners.difference(candidates)))
        for module_name in candidates:
            if module_name.split(".")[-1] in ("__init__", "__main__"):
                continue
            # These C API entry points call the same compiled warnings
            # module as Python code, even without a literal module import.
            if module_name in ("PyErr_WarnEx", "_PyErr_WarnEx", "PyErr_WarnFormat", "_PyErr_WarnFormat"):
                if "warnings" not in seen:
                    _admit_native_extension_stdlib_port("warnings", ordered_srcs, ordered_mods, seen)
                continue
            if module_name in ("Py_GenericAlias", "_Py_GenericAlias"):
                if "_pcc_type_alias" not in seen:
                    _admit_native_extension_stdlib_port("_pcc_type_alias", ordered_srcs, ordered_mods, seen)
                continue
            if module_name.lstrip("_") == "PyExc_BaseExceptionGroup":
                if "_pcc_exception_groups" not in seen:
                    _admit_native_extension_stdlib_port("_pcc_exception_groups", ordered_srcs, ordered_mods, seen)
                continue
            if module_name.lstrip("_") in ("PyFrozenDict_Type", "PyFrozenDict_New"):
                if "_pcc_frozendict" not in seen:
                    _admit_native_extension_stdlib_port("_pcc_frozendict", ordered_srcs, ordered_mods, seen)
                continue
            if module_name.lstrip("_") in ("PyOS_BeforeFork", "PyOS_AfterFork_Parent", "PyOS_AfterFork_Child"):
                if "_posix_programs" not in seen:
                    _admit_native_extension_stdlib_port("_posix_programs", ordered_srcs, ordered_mods, seen)
                continue
            if module_name.lstrip("_") in ("PyContextVar_New", "PyContext_New", "PyContext_CopyCurrent"):
                if "_contextvars" not in seen:
                    _admit_native_extension_stdlib_port("_contextvars", ordered_srcs, ordered_mods, seen)
                continue
            if module_name.lstrip("_") == "PyImport_ReloadModule":
                if "importlib" not in seen:
                    _admit_native_extension_stdlib_port("importlib", ordered_srcs, ordered_mods, seen)
                continue
            # PyEval_GetBuiltins and PyImport_AddModule("builtins") give the
            # compiled builtins module, which the compiler otherwise lowers
            # by name.
            if module_name == "builtins" or module_name.lstrip("_") in ("PyEval_GetBuiltins", "PyEval_GetFrameBuiltins"):
                if "builtins" not in seen:
                    if module_name == "builtins":
                        if c_string_names is None:
                            c_string_names = _c_string_names_of_extension(extension_path)
                        if module_name not in c_string_names:
                            continue
                    _admit_builtin_module_port("builtins", ordered_srcs, ordered_mods, seen)
                continue
            # An extension can compile source without a Python eval/exec
            # expression in its importer. Include the same owned parser.
            if module_name in ("Py_CompileString", "_Py_CompileString",
                               "PyEval_EvalCode", "_PyEval_EvalCode",
                               "PySys_GetObject", "_PySys_GetObject"):
                if module_name in ("PySys_GetObject", "_PySys_GetObject"):
                    if c_string_names is None:
                        c_string_names = _c_string_names_of_extension(extension_path)
                    for provider_name in _sys_providers_of_names(c_string_names):
                        if provider_name not in seen:
                            _admit_builtin_module_port(provider_name, ordered_srcs, ordered_mods, seen)
                    if "_getframe" not in c_string_names:
                        continue
                if "_pcc_eval" not in seen:
                    _admit_native_extension_stdlib_port("_pcc_eval", ordered_srcs, ordered_mods, seen)
                continue
            # A dotted spelling plus a source provider under an explicit
            # package root is the minimum evidence that a binary token is a
            # module dependency rather than a C symbol or diagnostic word.
            # A pcc stdlib port qualifies the same way (``collections.abc``),
            # and so does an undotted port name that is a whole C string
            # (``PyImport_ImportModule("collections")``).
            if "." not in module_name:
                if c_string_names is None:
                    c_string_names = _c_string_names_of_extension(extension_path)
                sibling = _sibling_of_extension(extension_path, module_name) if module_name in c_string_names else None
                if sibling is not None:
                    sibling_name, sibling_path = sibling
                    if not sibling_path.endswith(".py"):
                        if sibling_path not in seen_extension_paths:
                            seen_extension_paths.add(sibling_path)
                            extension_paths.append(sibling_path)
                    elif sibling_name not in seen:
                        seen[sibling_name] = sibling_path
                        ordered_srcs.append(sibling_path)
                        ordered_mods.append(sibling_name)
                        package_queue.append((sibling_path, sibling_name))
            # The runtime itself provides abc.
            if module_name in seen or module_name == "abc":
                continue
            if "." not in module_name:
                if module_name in c_string_names:
                    _admit_native_extension_stdlib_port(
                        module_name, ordered_srcs, ordered_mods, seen
                    )
                continue
            provider = None
            top = module_name.split(".", 1)[0]
            site_roots = [site_root for site_root in _package_site_roots() if top in _module_names_in(site_root)]
            for site_root in site_roots:
                provider = _resolve_module_src(site_root, module_name)
                if provider is not None:
                    break
            if provider is None:
                # An extension that only another extension imports.
                imported = _resolve_pcc_native_extension_path(module_name) if site_roots else None
                if imported is not None:
                    if imported not in seen_extension_paths:
                        seen_extension_paths.add(imported)
                        extension_paths.append(imported)
                    continue
                _admit_native_extension_stdlib_port(
                    module_name, ordered_srcs, ordered_mods, seen
                )
                continue
            provider = str(os.path.abspath(provider))
            seen[module_name] = provider
            ordered_srcs.append(provider)
            ordered_mods.append(module_name)
            package_queue.append((provider, module_name))

    queue_i = 0
    while queue_i < len(package_queue):
        src_path, mod_name = package_queue[queue_i]
        queue_i += 1
        root_dir = _module_root_from_src(src_path, mod_name)
        for target_src, target_mod in _package_import_targets(
            src_path,
            mod_name,
            root_dir=root_dir,
            top_level_only=True,
            include_relative=True,
            include_same_package_absolute=True,
        ):
            if target_mod in seen:
                continue
            target_src = str(os.path.abspath(target_src))
            seen[target_mod] = target_src
            ordered_srcs.append(target_src)
            ordered_mods.append(target_mod)
            package_queue.append((target_src, target_mod))

    mentions = _import_of_absent_builtin_port(seen)
    if mentions is None:
        return
    seed_srcs = list(ordered_srcs)
    for src_path in seed_srcs:
        if mentions.search(_source_text(src_path)) is None:
            continue
        for module_name in _stdlib_absolute_imports_in(src_path):
            top = module_name.split(".", 1)[0]
            if module_name in seen or top not in _NATIVE_BUILTIN_IMPORTS:
                continue
            provider = _locate_native_stdlib_module_source(module_name)
            if provider is None or _native_stdlib_root_for_path(provider) is None:
                continue
            provider = str(os.path.abspath(provider))
            seen[module_name] = provider
            ordered_srcs.append(provider)
            ordered_mods.append(module_name)
            mentions = _import_of_absent_builtin_port(seen)
        if mentions is None:
            return


def _import_of_absent_builtin_port(seen: dict[str, str]):
    """A pattern that each import of a builtin module's port, or of a module
    in it, matches if ``seen`` has not got it yet; None if it has them all.

    Few sources match it, and only what a parser makes of one tells what
    runs when the module is imported."""
    names: list[str] = []
    for name in sorted(_NATIVE_BUILTIN_IMPORTS):
        provider = _locate_native_stdlib_module_source(name)
        if provider is None:
            continue
        if name not in seen:
            names.append(re.escape(name) + r"\b")
        elif os.path.basename(provider) == "__init__.py":
            names.append(re.escape(name) + r"\s*\.")
    if not names:
        return None
    return re.compile(r"\b(?:import|from)\b[^\n]*(?:\\\r?\n[^\n]*)*\b(?:" + "|".join(names) + ")")


def _stdlib_absolute_imports_in(
    src_path: str,
    *,
    include_function_bodies: bool = False,
) -> list[str]:
    """Return absolute imports reachable during module initialization.

    Function bodies are normally excluded because eagerly pulling every lazy
    import turns a small package into the transitive closure of optional
    helpers (for example pydoc -> http.server -> email).  Callers may request
    them for the narrower scan of PCC providers.
    """
    # The extension pass runs again when the graph gains providers. Keep only
    # import names for that discovery, never a lifted tree or a cross-build
    # answer. Reading annotations can change the imports that survive lifting.
    kind = ("lifted imports" if include_function_bodies else "lifted imports at initialization") + program_question()
    found = _module_lookup.look(
        kind, str(src_path),
        lambda path: _lifted_absolute_imports(path, include_function_bodies),
    )
    return list(found)


def _lifted_absolute_imports(src_path: str, include_function_bodies: bool) -> list[str]:
    from pcc.frontends.python.py_ast import ClassDef as _ClassDef
    from pcc.frontends.python.py_ast import ExceptHandler as _ExceptHandler
    from pcc.frontends.python.py_ast import For as _For
    from pcc.frontends.python.py_ast import FuncDef as _FuncDef
    from pcc.frontends.python.py_ast import If as _If
    from pcc.frontends.python.py_ast import Import as _Import
    from pcc.frontends.python.py_ast import ImportFrom as _ImportFrom
    from pcc.frontends.python.py_ast import Try as _Try
    from pcc.frontends.python.py_ast import While as _While
    from pcc.frontends.python.py_ast import With as _With
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.class_body_statements import run_call_parts

    with open(src_path, "r", encoding="utf-8") as f:
        text = f.read()
    text = _without_inactive_runtime_imports(text)
    try:
        ast_mod = parse_and_lift(text, src_path, "<scan>")
    except Exception:
        return []
    out: list[str] = []

    pending = [_py_ast_field_value(ast_mod, "body", ())]
    while pending:
        stmts = pending.pop()
        for stmt in stmts:
            if _closed_world_is_node(stmt, _Import):
                for mod_name, _ in _py_ast_field_value(stmt, "names", ()):
                    out.append(mod_name)
            elif _closed_world_is_node(stmt, _ImportFrom):
                module = _py_ast_field_value(stmt, "module", None)
                level = _py_ast_field_value(stmt, "level", 0)
                names = _py_ast_field_value(stmt, "names", ())
                if module is not None and level == 0:
                    # `from X import a, b` where every name is in
                    # _COMPILE_TIME_ONLY_IMPORT_FROMS[X] is a compile-time
                    # macro / decorator import (e.g. `from dataclasses import
                    # dataclass, field`). Don't treat it as evidence that the
                    # source uses module X at runtime — otherwise the native
                    # stdlib closure pulls in pcc/stdlib/X.py and forces
                    # libpython through any py_cpy_* fallbacks in that port.
                    compile_only = _COMPILE_TIME_ONLY_IMPORT_FROMS.get(module)
                    if compile_only is not None:
                        compile_only_only = True
                        for alias_name, _ in names:
                            if alias_name not in compile_only:
                                compile_only_only = False
                                break
                        if module == "dataclasses":
                            from pcc.frontends.python.pipeline_import_policy import dataclasses_field_runtime_names
                            if dataclasses_field_runtime_names(ast_mod):
                                compile_only_only = False
                        if compile_only_only:
                            pass
                        else:
                            out.append(module)
                    else:
                        out.append(module)
            if _closed_world_is_node(stmt, _ClassDef):
                body = _py_ast_field_value(stmt, "body", ())
                pending.append(body)
                # The lifter moves a class body's imports and compound
                # statements into hidden functions that run when the class
                # is created; their imports are initialization imports.
                runners = set()
                for item in body:
                    parts = run_call_parts(item)
                    if parts is not None:
                        runners.add(parts[0])
                for item in body:
                    if (_closed_world_is_node(item, _FuncDef)
                            and _py_ast_field_value(item, "name", "") in runners):
                        pending.append(_py_ast_field_value(item, "body", ()))
            elif _closed_world_is_node(stmt, (_With, _ExceptHandler)) or (
                include_function_bodies and _closed_world_is_node(stmt, _FuncDef)
            ):
                pending.append(_py_ast_field_value(stmt, "body", ()))
            elif _closed_world_is_node(stmt, (_If, _While, _For)):
                pending.append(_py_ast_field_value(stmt, "else_body", ()))
                pending.append(_py_ast_field_value(stmt, "body", ()))
            elif _closed_world_is_node(stmt, _Try):
                pending.append(_py_ast_field_value(stmt, "finally_body", ()))
                pending.append(_py_ast_field_value(stmt, "else_body", ()))
                pending.append(_py_ast_field_value(stmt, "handlers", ()))
                pending.append(_py_ast_field_value(stmt, "body", ()))
    return out


def _require_owned_provider(src_path: str, mod_name: str) -> None:
    """Both discovery walks must admit only providers belonging to PCC."""
    if _native_stdlib_root_for_path(src_path) is not None:
        return
    component = _locate_pcc_owned_component_source(mod_name)
    if component is None or os.path.abspath(component) != os.path.abspath(src_path):
        raise PyPipelineError("unowned standard library provider for " + mod_name + ": " + src_path)


def _application_can_import(paths, source_path) -> bool:
    """Whether ``source_path`` is an application module other than the entry,
    whose names other application modules import."""
    return source_path != paths[0] and _native_stdlib_root_for_path(source_path) is None


def _entry_uses_native_projections(paths, modules, source_path, source, provider):
    # A second application module can inspect the first one's globals,
    # including an otherwise unused module binding, through an import.
    if not paths or source_path != paths[0]:
        return False
    for index in range(1, len(paths)):
        if (not _pipeline_import_policy.is_pcc_owned_component(modules[index])
                and _native_stdlib_root_for_path(paths[index]) is None):
            return False
    return _pipeline_import_policy.native_projections_only(source, provider, False)


_TYPING_MODULES = (
    "_typing", "_typing_aliases", "_typing_cache", "_typing_collections", "_typing_contexts", "_typing_dicts",
    "_typing_forms", "_typing_hints", "_typing_params", "_typing_patterns", "_typing_protocols", "_typing_tuples",
)
# Imports that a library module makes in code which a linked program does not
# reach, or that pipeline_codec_links or pipeline_os_links adds when it can.
# The imports that pipeline_rare_links decides are not repeated here.
_UNLINKED_PROVIDER_EDGES = {
    "_ast_parser": ("_pcc_tree",),  # its text names what brings the module
    "_pcc_compile": ("_pcc_tree",),
    "_pcc_symbols": ("_pcc_tree",),
    # sys.settrace and the like; compile() of a tree; only the reference
    # interpreter needs types.
    "_pcc_eval": ("_pcc_tree", "_pcc_watch", "types"),
    "_pcc_frames": ("_pcc_watch",),
    "_pcc_jumps": ("_pcc_compile",),
    "_pcc_watch": ("_pcc_eval", "_pcc_frames"),  # a program that runs source has them
    # It has no async generator, only a coroutine and, elsewhere, loops.
    "_py_warnings": ("_pcc_async", "builtins", "functools", "inspect", "re", "traceback", "tracemalloc", "types"),
    # The alias a source with a generic ``type`` statement links; ForwardRef.evaluate.
    "_typing": ("_pcc_eval", "_pcc_type_alias", "annotationlib", "builtins"),
    "_typing_forms": ("_pcc_eval", "annotationlib", "builtins"),
    "annotationlib": ("_ast_unparse", "_pcc_eval", "_pcc_tree", "annotationlib", "builtins"),  # a text evaluated
    "ast": ("_ast_unparse", "_colorize", "_pcc_tree", "argparse", "inspect", "re"),
    # TLS, which brings ssl. These modules spell the names of the edges below.
    "asyncio": ("asyncio.sslproto",),
    "asyncio.base_events": ("asyncio.sslproto",),
    "asyncio.constants": ("asyncio.sslproto",),
    "asyncio.events": ("asyncio.sslproto",),
    "asyncio.selector_events": ("asyncio.sslproto",),
    "asyncio.streams": ("asyncio.sslproto",),
    "asyncio.unix_events": ("asyncio.sslproto",),
    "base64": ("getopt", "io", "sys"),  # its command line
    "builtins": ("_pcc_breakpoint", "_pyrepl", "pydoc"),
    "calendar": ("_colorize", "argparse"),  # its command line
    "codecs": ("encodings", "warnings"),  # ``if _false:``; codecs.open
    "collections": ("copy",),
    # Its command line; workers.
    "compileall": ("argparse", "concurrent.futures", "concurrent.futures.process", "multiprocessing", "re"),
    "concurrent.futures": (  # each kind of executor
        "concurrent.futures.interpreter", "concurrent.futures.process", "concurrent.futures.thread"),
    "concurrent.futures._base": ("concurrent.futures.process", "concurrent.futures.thread"),  # its texts
    "contextlib": ("os",),
    "datetime": ("_strptime",),
    # A member whose value is a dataclass has the module; __signature__, which inspect reads.
    "enum": ("dataclasses", "inspect"),
    "functools": ("collections", "threading"),  # RLock() and get_ident(), which the compiler lowers
    "gettext": ("_pcc_eval", "builtins"),  # catalogs with plural forms, install()
    "gzip": ("argparse", "runpy"),  # its command line
    # A source file is run or read, a package's data is read, metadata.
    "_frozen_importlib": ("_pcc_eval", "builtins"),
    "_frozen_importlib_external": (
        "_pcc_eval", "_pcc_frozendict", "builtins", "csv", "importlib", "json", "struct", "tokenize",
    ),
    "importlib": ("builtins",),  # import_module of a computed name
    "importlib.abc": ("_pcc_eval",),  # a loader of the program calls it
    # RECORD, direct_url.json, distributions in a zip file, the metadata template of a caller
    "importlib.metadata": ("csv", "inspect", "json", "zipfile"),
    "importlib.util": ("_pcc_eval", "builtins", "threading", "tokenize"),  # LazyLoader, decode_source
    # HTTPHandler, SMTPHandler
    "logging.handlers": (
        "email", "email.message", "email.utils", "http", "http.client", "smtplib", "ssl"),
    "inspect": ("_pcc_eval", "builtins", "tokenize"),  # signature(eval_str=True); a block of source
    # Code objects are for a program that runs source, which has _pcc_compile;
    # no import needs frozendict or the floats that need struct.
    "marshal": ("_pcc_compile", "_pcc_frozendict", "struct"),
    "operator": ("functools",),
    "pathlib": ("urllib", "warnings"),  # as_uri, from_uri
    "os": ("_os_fwalk", "_os_generic", "_os_programs"),
    "_posix_programs": ("resource",),  # wait3 and wait4
    "posix": ("_os_generic", "_posix_programs", "_posix_system"),
    "pkgutil": ("builtins", "inspect", "zipimport"),  # iter_modules; modules in a zip file
    "pdb": ("pydoc",),  # its prompt has its own help
    # The server for a browser, which its command line starts; the address of a source file.
    "pydoc": ("email", "getopt", "http", "plistlib", "select", "threading", "urllib", "webbrowser"),
    "platform": ("_ios_support", "argparse", "ctypes", "plistlib", "socket", "struct", "subprocess", "warnings"),
    "sysconfig": ("warnings",),  # expand_makefile_vars
    "posixpath": ("pwd",),  # expanduser
    "py_compile": ("argparse",),  # its command line
    "random": ("hashlib",),  # the alternative to _sha2
    "_sitebuiltins": ("_pyrepl", "os", "pydoc"),  # license; help
    "shutil": ("bz2", "compression", "lzma", "tarfile", "zipfile", "zlib"),
    # The interactive prompt; its command line.
    "site": ("_pyrepl", "atexit", "pydoc", "readline", "rlcompleter", "textwrap"),
    # sys lists all modules.
    "sys": ("_imp", "_pcc_breakpoint", "_pcc_watch", "_sys_tools", "_sys_windows", "asyncio.sslproto"),
    "tarfile": ("argparse", "runpy"),  # its command line
    "_templatelib": ("string",),  # a template to copy or pickle; its literal links it
    "_thread": ("_pcc_site",),  # its exit is its own function
    "threading": ("_pcc_watch",),
    "time": ("_strptime",),
    "tokenize": ("_colorize", "argparse"),  # its command line
    "trace": ("runpy",),  # its command line, for a module
    # Colours, FrameSummary with columns, the corrected keyword of a
    # SyntaxError, wide characters, the names near that of a missing module.
    "traceback": (
        "_ast", "_ast_parser", "_colorize", "_pcc_tree", "codeop", "difflib", "importlib", "io", "keyword", "tokenize",
        "unicodedata",
    ),
    "types": ("functools", "_collections_abc"),
    # Only source that runs reads the module, or a computed getattr.
    "typing": _TYPING_MODULES + ("_pcc_type_alias", "sys"),
    "_typing_dicts": ("_pcc_eval", "annotationlib", "builtins"),
    "_typing_tuples": ("_pcc_eval", "annotationlib", "builtins"),
    "weakref": ("atexit", "copy"),
    "zipapp": ("argparse",),  # its command line
    "zipfile": ("argparse", "py_compile", "runpy"),  # PyZipFile; its command line
    "zipimport": ("importlib",),  # its get_resource_reader
    "xml.sax": ("builtins", "xml.sax.expatreader"),  # make_parser, which imports by name
    "xml.sax.saxutils": ("urllib",),  # prepare_input_source, for a source that is no file
    "xml.sax.xmlreader": ("xml.sax.saxutils",),  # IncrementalParser.parse
    "xmlrpc.server": ("urllib.request",),  # its pages are never those of a module
}

# What sys.__getattr__ takes from _sys_tools.
_SYS_TOOL_NAMES = (
    "_base_executable", "_clear_internal_caches", "_clear_type_cache", "_framework", "_get_cpu_count_config",
    "_git", "_home", "_is_gil_enabled", "abi_info", "activate_stack_trampoline",
    "deactivate_stack_trampoline", "get_asyncgen_hooks", "get_coroutine_origin_tracking_depth",
    "get_lazy_imports", "get_lazy_imports_filter", "getallocatedblocks", "is_remote_debug_enabled",
    "is_stack_trampoline_active", "lazy_modules", "remote_exec", "set_asyncgen_hooks",
    "set_coroutine_origin_tracking_depth", "set_lazy_imports", "set_lazy_imports_filter",
)

# (library module, a name that a program writes to reach the import, the module
# imported): these edges of the table above come back when it does. A name
# with a dot must be read from the module or imported from it, and "import"
# stands for any import of it; another counts wherever it is a whole word.
# Whoever calls copy.deepcopy links copy already.
_NAMED_PROVIDER_EDGES = tuple([
    ("traceback", name, target)
    for name in ("SyntaxError", "exec")
    for target in ("codeop", "difflib", "io", "keyword", "tokenize", "unicodedata")
]) + tuple([
    (provider, name, target)
    for provider, name in (
        ("annotationlib", "evaluate"), ("annotationlib", "call_evaluate_function"),
        ("annotationlib", "FORWARDREF"), ("annotationlib", "eval_str"), ("inspect", "eval_str"),
        ("typing", "evaluate"), ("typing", "evaluate_forward_ref"), ("typing", "get_type_hints"),
    )
    for target in ("annotationlib", "_pcc_eval", "builtins")
]) + tuple([
    ("xml.sax", name, "xml.sax.expatreader") for name in ("make_parser", "parse", "parseString", "expatreader")
]) + tuple([
    (provider, name, target)
    for provider, name, targets in (
        ("xml.sax.saxutils", "prepare_input_source", ("urllib.parse", "urllib.request")),
        ("xml.sax.xmlreader", "IncrementalParser", ("urllib.parse", "urllib.request", "xml.sax.saxutils")),
    )
    for target in targets
]) + (
    ("ast", ".main", "argparse"),
    ("ast", ".dump", "_colorize"),
    ("ast", "get_docstring", "inspect"),
    ("ast", "get_source_segment", "re"),
    ("ast", ".unparse", "_ast_unparse"),
    # A tree that compile() gets, or changes for ast.parse(optimize=...).
    ("ast", "compile", "_pcc_tree"),
    ("ast", "optimize", "_pcc_tree"),
    ("_ast", "compile", "_pcc_tree"),
    ("_ast", "optimize", "_pcc_tree"),
    ("compile", "PyCF_ONLY_AST", "_pcc_tree"),
    ("asyncio", "ssl", "asyncio.sslproto"),
    ("asyncio", "sslproto", "asyncio.sslproto"),
    ("asyncio", "start_tls", "asyncio.sslproto"),
    ("builtins", ".copyright", "_pyrepl.pager"),
    ("builtins", ".credits", "_pyrepl.pager"),
    ("builtins", ".help", "pydoc"),
    ("builtins", ".license", "_pyrepl.pager"),
    ("code", "import", "pydoc"),  # help() at the prompt
    ("collections", "UserDict", "copy"),
    ("compileall", ".main", "argparse"),
    ("compileall", ".main", "re"),
    ("compileall", "workers", "concurrent.futures.process"),
    ("compileall", "workers", "multiprocessing"),
    ("concurrent", "InterpreterPoolExecutor", "concurrent.futures.interpreter"),
    ("concurrent", "ProcessPoolExecutor", "concurrent.futures.process"),
    ("concurrent", "ThreadPoolExecutor", "concurrent.futures.thread"),
    ("contextlib", "chdir", "os"),
    # The attribute's value is made by the module; the word itself holds "dataclass".
    ("dataclass", "__dataclass_fields__", "dataclasses"),
    ("datetime", "strptime", "_strptime"),
    ("functools", "cache_info", "collections"),
    ("gettext", "GNUTranslations", "_pcc_eval"),
    ("gettext", "bindtextdomain", "_pcc_eval"),
    ("gettext", "textdomain", "_pcc_eval"),
    ("gettext", "install", "builtins"),
    ("gettext", "translation", "_pcc_eval"),
    ("gzip", ".main", "argparse"),
    ("gzip", ".main", "runpy"),
    ("importlib.metadata", "files", "csv"),
    ("importlib.metadata", "load", "_pcc_eval"),
    ("importlib.metadata", "origin", "json"),
    ("importlib.metadata", "packages_distributions", "csv"),
    ("inspect", "BlockFinder", "tokenize"),
    ("inspect", "getblock", "tokenize"),
    ("inspect", "getsource", "tokenize"),
    ("inspect", "getsourcelines", "tokenize"),
    ("logging", "HTTPHandler", "http.client"),
    ("logging", "SMTPHandler", "email.message"),
    ("logging", "SMTPHandler", "email.utils"),
    ("logging", "SMTPHandler", "smtplib"),
    ("marshal", "import", "_pcc_frozendict"),
    ("marshal", "import", "struct"),
    ("operator", "methodcaller", "functools"),
    ("pathlib", "as_uri", "urllib.parse"),
    ("pathlib", "as_uri", "urllib.request"),
    ("sysconfig", "expand_makefile_vars", "warnings"),
    ("pathlib", "as_uri", "warnings"),
    ("pathlib", "from_uri", "urllib.error"),
    ("pathlib", "from_uri", "urllib.request"),
    ("platform", ".architecture", "subprocess"),
    ("platform", ".architecture", "struct"),
    ("platform", ".ios_ver", "_ios_support"),
    ("platform", ".mac_ver", "plistlib"),
    ("platform", ".node", "socket"),
    ("platform", ".platform", "plistlib"),
    ("platform", ".platform", "subprocess"),
    ("platform", ".processor", "subprocess"),
    ("platform", ".uname", "socket"),
    ("platform", ".uname", "subprocess"),
    ("pkgutil", "iter_modules", "inspect"),
    ("pkgutil", "walk_packages", "inspect"),
    ("py_compile", ".main", "argparse"),
    ("py_compile", ".compile", "_pcc_eval"),
    ("pydoc", ".html", "urllib.request"),
    ("pydoc", ".HTMLDoc", "urllib.request"),
    ("pydoc", ".writedoc", "urllib.request"),
    ("pydoc", ".writedocs", "urllib.request"),
    ("shutil", "make_archive", "tarfile"),
    ("shutil", "make_archive", "zipfile"),
    ("shutil", "unpack_archive", "tarfile"),
    ("shutil", "unpack_archive", "zipfile"),
    ("shutil", "get_archive_formats", "tarfile"),
    ("shutil", "get_unpack_formats", "tarfile"),
    ("shutil", "register_unpack_format", "tarfile"),
    ("shutil", "unregister_archive_format", "tarfile"),
    ("shutil", "unregister_unpack_format", "tarfile"),
    ("tarfile", ".main", "argparse"),
    ("tarfile", ".main", "runpy"),
    ("sys", "breakpointhook", "_pcc_breakpoint"),
    ("sys", ".getwindowsversion", "_sys_windows"),
    ("sys", ".call_tracing", "_pcc_watch"),
    ("sys", ".monitoring", "_pcc_watch"),
    ("sys", ".setprofile", "_pcc_watch"),
    ("sys", ".settrace", "_pcc_watch"),
    ("threading", ".setprofile", "_pcc_watch"),
    ("threading", ".setprofile_all_threads", "_pcc_watch"),
    ("threading", ".settrace", "_pcc_watch"),
    ("threading", ".settrace_all_threads", "_pcc_watch"),
    ("sys", ".meta_path", "_imp"),
    ("sys", ".path_hooks", "_imp"),
    ("sys", ".path_importer_cache", "_imp"),
    ("time", "strptime", "_strptime"),
    ("tokenize", "._main", "argparse"),
    ("tokenize", "._main", "_colorize"),
    ("trace", ".main", "runpy"),
    ("traceback", "colorize", "_colorize"),
    ("traceback", "colorize", "unicodedata"),
    ("traceback", "end_colno", "_ast"),
    ("traceback", "end_colno", "_ast_parser"),
    ("traceback", "end_colno", "unicodedata"),
    ("types", ".coroutine", "functools"),
    ("types", ".coroutine", "_collections_abc"),
    ("warnings", "_setoption", "builtins"),
    ("warnings", "filterwarnings", "re"),
    ("warnings", ".deprecated", "functools"),
    ("warnings", ".deprecated", "inspect"),
    ("warnings", ".deprecated", "types"),
    ("weakref", "finalize", "atexit"),
    ("weakref", "__deepcopy__", "copy"),
    ("zipapp", ".main", "argparse"),
    ("zipfile", ".main", "argparse"),
    ("zipfile", "PyZipFile", "_pcc_eval"),
    ("zipfile", "PyZipFile", "py_compile"),
    ("zipfile", ".main", "runpy"),
) + tuple([("sys", "." + name, "_sys_tools") for name in _SYS_TOOL_NAMES]) + tuple([
    ("pydoc", name, target)
    for name in (".browse", ".cli")
    for target in ("email.message", "getopt", "http.server", "plistlib", "select", "threading",
                   "urllib.request", "webbrowser")
])


# Modules that a provider imports by a name it computes, or that importlib
# imports in what the provider calls.
_COMPUTED_PROVIDER_EDGES = {
    "dbm": ("dbm.dumb", "dbm.ndbm"),
    "importlib.resources": ("importlib.readers",),  # the reader of a loader, which it asks
    "pyclbr": ("tokenize",),  # get_source; without it a module has no classes
}


# Library modules that are only text, much of it about code.
_TEXT_PROVIDERS = ("pydoc_data.module_docs", "pydoc_data.topics")


def _library_scan_text(module_name, source, imported):
    """What of a library module's source the search for imports reads."""
    if module_name in _TEXT_PROVIDERS:
        return ""
    scanned = without_other_platforms_imports(source, imported)
    _pipeline_import_scan.keep_library_enums(source, scanned)
    return scanned


def _unlinked_imports(module_name) -> tuple:
    return _UNLINKED_PROVIDER_EDGES.get(module_name, ()) + tuple(_pipeline_rare_links.rare_imports(module_name))


def _linked_provider_edges(module_name, names):
    skipped = _unlinked_imports(module_name)
    if skipped:
        names = [name for name in names if name not in skipped and name.split(".", 1)[0] not in skipped]
    return list(names) + list(_COMPUTED_PROVIDER_EDGES.get(module_name, ()))


def _named_provider_edges(module_name, source):
    source = _without_inactive_runtime_imports(source)
    found = []
    leaf = module_name.rsplit(".", 1)[-1]
    unlinked = _unlinked_imports(module_name)
    # __weakref__ in __slots__ is not a use of the module.
    named_in = source.replace("__weakref__", "")
    named = {}
    for provider, name, target in _NAMED_PROVIDER_EDGES:
        if module_name == provider or leaf in ("_" + provider, "_py_" + provider) or target in unlinked:
            continue
        if provider not in named:
            named[provider] = _names_module(named_in, provider)
        if not named[provider]:
            continue
        if name[0] == ".":
            used = _reads_module_member(source, provider, name[1:])
        elif name == "import":
            used = _imports_module(source, provider)
        else:
            used = _has_word(source, name)
        # A library module that only writes about the other does not use it.
        if used and (_locate_native_stdlib_module_source(module_name) is None or _imports_module(source, provider)):
            found.append(target)
    if (_imports_module(source, "typing")
            and (_pipeline_import_scan._source_names_builtin(source, _pipeline_import_scan._EVALUATOR_BUILTINS)
                 or _pipeline_import_scan._source_reads_typing_module(source))):
        # The source it runs, which may import typing, or getattr() can read
        # any name of typing.
        found.extend(("typing",) + _TYPING_MODULES + ("annotationlib", "sys"))
    return found


def _may_invert_a_bool(source):
    """Whether a ``~`` in the code stands before something that is no number."""
    code = _source_import_discovery_text(source) if "~" in source else ""
    return any(part.lstrip()[:1] not in "0123456789" for part in code.split("~")[1:])


def _names_module(source, module):
    package, _dot, name = module.rpartition(".")
    return _has_word(source, module) or (
        package != "" and "from " + package + " import " in source and _has_word(source, name))


def _imports_module(source, module):
    package, _dot, name = module.rpartition(".")
    for line in source.splitlines():
        line = line.strip()
        if line.startswith(("import ", "from ")) and (
                _has_word(line, module)
                or package != "" and line.startswith("from " + package + " import ") and _has_word(line, name)):
            return True
    return False


def _reads_module_member(source, module, name):
    if _has_word(source, module + "." + name):
        return True
    if "import " + module + " as " in source and _has_word(source, "." + name):
        return True
    start = source.find("from " + module + " import ")
    while start >= 0:
        opening = start + len("from " + module + " import ")
        closing = source.find(")" if source.startswith("(", opening) else "\n", opening)
        names = source[opening:closing if closing >= 0 else len(source)]
        if _has_word(names, name) or names.startswith("*"):
            return True
        start = source.find("from " + module + " import ", opening)
    return False


def _has_word(text, word):
    """Whether ``text`` has ``word`` where no longer name continues it."""
    at = text.find(word)
    while at >= 0:
        end = at + len(word)
        if ((at == 0 or not (text[at - 1].isalnum() or text[at - 1] == "_") or word[0] == ".")
                and (end == len(text) or not (text[end].isalnum() or text[end] == "_"))):
            return True
        at = text.find(word, end)
    return False


class _ScannedModule:
    """A module of the program, for the two passes that add library modules.

    What they ask of a library module follows from its text and is kept under
    the module's name, so a compile that finds the answers reads the text and
    scans nothing. The text of a module of the application is scanned.
    """

    def __init__(self, name, path, entry_path):
        self.name = name
        self.library = _native_stdlib_root_for_path(path) is not None
        self.compiler = not self.library and name.split(".", 1)[0] == "pcc"
        self._source = _source_text(path)
        self._scanned = None if self.library else self._source
        # A library module that is the program runs as the main program too.
        self._imported = path != entry_path
        self._of = " of " + name + ("" if self._imported else " as the program")

    def text(self):
        """The part of the source that the search reads."""
        if self._scanned is None:
            self._scanned = _library_scan_text(self.name, self._source, self._imported)
        return self._scanned

    def _kept(self, question, make):
        return _ask(question + self._of, self._source, make) if self.library else make()

    def imports(self):
        """``(names imported with the module, names imported in any scope)``."""
        eager, lazy = self._kept("imports", lambda: _source_absolute_import_discovery_pair(self.text()))
        return list(eager), list(lazy)

    def named_edges(self):
        edges = self._kept("named links", lambda: _named_provider_edges(self.name, self._code()))
        if not self.library and not self.compiler and _may_invert_a_bool(self.text()):
            # py_obj_invert warns through it.
            edges = [*edges, "_pcc_warn"]
        return edges

    def _code(self):
        """The text that names what the module uses. The compiler's tables
        hold names of library modules in strings, and use none of them."""
        if not self.compiler:
            return self.text()
        return _source_import_discovery_text(_without_inactive_runtime_imports(self.text()))

    def codec_modules(self):
        """The modules that the encodings used in the module need. Those of
        the compiler's own files have native code."""
        return [] if self.compiler else _pipeline_codec_links.linked_codec_modules(self.text())

    def os_names(self):
        return self._kept(
            "names of os", lambda: _pipeline_os_links.os_names_used(self.name, self.text(), self.library))

    def rare_rows(self):
        return _pipeline_rare_links.rare_rows_used(self.name, "" if self.library else self.text(), self.library)

    def sys_needs_module(self):
        return self._kept("sys", lambda: _pipeline_import_scan.sys_import_needs_module(self.text()))

    def uses_only_native_projections(self, paths, modules, path, provider):
        if self.library:
            return self._kept(
                "native " + provider,
                lambda: _pipeline_import_policy.native_projections_only(self.text(), provider, True))
        return _entry_uses_native_projections(paths, modules, path, self.text(), provider)

    def uses_only_native_dispatch(self, paths, path, provider):
        if self.library:
            return self._kept(
                "native calls of " + provider,
                lambda: _pipeline_import_policy.uses_only_native_dispatch(self.text(), provider, False))
        return _pipeline_import_policy.uses_only_native_dispatch(
            self.text(), provider, _application_can_import(paths, path))


def _own_import_system_modules(module_name, source, import_names, seen):
    """What a module of the program's own, not of a library, needs of the
    import system (pipeline_import_links.py)."""
    if module_name.split(".", 1)[0] == "pcc":
        return []
    found = _pipeline_import_links.linked_import_modules(source)
    if "importlib" in source:
        for name in _pipeline_import_links.looked_up_names(source):
            if _locate_native_stdlib_module_source(name) is not None:
                found.append(name)
    if "__import__" in source and "builtins" in source:
        # A replaced builtins.__import__ sees the import of a module whose
        # names the compiler knows, and may import it.
        for name in sorted(_NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER):
            if name not in import_names and _imports_module(source, name):
                found.append(name)
    if _pipeline_import_links.changes_sys_path(source):
        for name in import_names:
            top = name.split(".", 1)[0]
            if (top not in seen and top != "pcc" and top not in _NATIVE_BUILTIN_IMPORTS
                    and top not in _COMPILE_TIME_ONLY_IMPORT_MODULES
                    and _locate_native_stdlib_module_source(top) is None
                    and _resolve_pcc_native_extension_path(name) is None):
                found.extend(_pipeline_import_links.linked_path_modules(source))
                break
    return found


def _library_source(module_name):
    path = _locate_native_stdlib_module_source(module_name)
    if path is None:
        return None
    try:
        return _source_text(path)
    except OSError:
        return None


def _admit_program_parts(os_links, rare_links, seen, admit, dispatched=()) -> bool:
    """Add the parts of os and the rare imports that the program needs;
    whether there was a new one."""
    before = len(seen)
    names = os_links.modules() if "os" in seen or "posix" in seen else []
    # A compiled caller may need only the intrinsic. A later exec can
    # import the same explicitly requested module as a first-class value.
    # Decide after discovery so an imported runner can appear in any order.
    if "_pcc_eval" in seen:
        names = list(names) + sorted(dispatched)
    for module_name in names + rare_links.modules(seen):
        path = _locate_native_stdlib_module_source(module_name)
        if path is not None:
            for parent_name, parent_path in _native_stdlib_parent_package_sources(module_name):
                admit(parent_name, parent_path)
            admit(module_name, path)
    return len(seen) > before


def _admit_namespace_packages(seen, admit) -> bool:
    """Add the import system when the program uses the module of a package
    without a file, which nothing else makes; whether that is new."""
    provider = None if "_imp" in seen else _locate_native_stdlib_module_source("_imp")
    if provider is None:
        return False
    packages = {name for name in _pipeline_import_links.namespace_packages(seen)
                if name.split(".", 1)[0] != "pcc" and _locate_native_stdlib_module_source(name) is None}
    if not packages:
        return False
    for path in list(seen.values()):
        if (_native_stdlib_root_for_path(path) is None
                and _pipeline_import_links.binds_namespace_package(_source_text(path), packages, seen)):
            admit("_imp", provider)
            return True
    return False


def _admit_dataclasses(paths, modules, seen, admit) -> bool:
    """Add the dataclasses module when a dataclass of the program gets its
    methods from it (dataclass_bases.py); whether that is new."""
    provider = None if "dataclasses" in seen else _locate_native_stdlib_module_source("dataclasses")
    if provider is None:
        return False
    from pcc.frontends.python.dataclass_bases import program_completes_dataclasses
    from pcc.frontends.python.py_parse import parse

    def read_module(name):
        path = seen.get(name)
        if path is None:
            return None
        try:
            return parse(_source_text(path), filename=path), os.path.basename(path) == "__init__.py"
        except Exception:
            return None  # reported when the module is compiled

    sources = []
    for path, name in zip(paths, modules):
        if _native_stdlib_root_for_path(path) is None:
            sources.append((name, _source_text(path), os.path.basename(path) == "__init__.py"))
    if not program_completes_dataclasses(sources, read_module):
        return False
    admit("dataclasses", provider)
    return True


def _expand_recursive_stdlib(
    ordered_srcs: list[str],
    ordered_mods: list[str],
    seen: dict[str, str],
) -> None:
    """Append reachable PCC providers to the compile set in discovery order.

    Compile admitted sources normally so errors reach the caller. An absent
    module must raise ModuleNotFoundError at the import site, including inside
    a try block or a function whose body might never run.
    """
    queue = []
    for mod_name in ordered_mods:
        queue.append(mod_name)


    def admit_provider(module_name: str, source_path: str) -> None:
        if module_name in seen:
            return
        _require_owned_provider(source_path, module_name)
        source_path = str(os.path.abspath(source_path))
        seen[module_name] = source_path
        ordered_srcs.append(source_path)
        ordered_mods.append(module_name)
        queue.append(module_name)

    os_links = _pipeline_os_links.OsLinks(_library_source)
    rare_links = _pipeline_rare_links.RareLinks()
    dispatched = set()
    while (queue or _admit_program_parts(os_links, rare_links, seen, admit_provider, dispatched)
           or _admit_dataclasses(ordered_srcs, ordered_mods, seen, admit_provider)
           or _admit_namespace_packages(seen, admit_provider)):
        cur_mod = queue.pop(0)
        cur_src = seen.get(cur_mod)
        if cur_src is None:
            continue
        try:
            current = _ScannedModule(cur_mod, cur_src, ordered_srcs[0])
        except OSError:
            continue
        if current.library:
            # Providers are ordinary packages too.  Pull their relative and
            # same-package imports after recursive stdlib admission; the first
            # relative-closure pass necessarily ran before these files were
            # known.  Keep the edge bounded to pcc-owned provider sources.
            root_dir = _module_root_from_src(cur_src, cur_mod)
            for relative_src, relative_mod in _package_import_targets(
                cur_src,
                cur_mod,
                root_dir=root_dir,
                include_relative=True,
                include_same_package_absolute=True,
            ):
                if (_native_stdlib_root_for_path(relative_src) is None
                        or relative_mod in _unlinked_imports(cur_mod)):
                    continue
                for parent_mod, parent_src in _native_stdlib_parent_package_sources(
                    relative_mod
                ):
                    admit_provider(parent_mod, parent_src)
                admit_provider(relative_mod, relative_src)
        os_links.add(current.os_names())
        rare_links.add(current.rare_rows())
        import_names, lazy_import_names = current.imports()
        if not current.library:
            source = current.text()
            import_names.extend(current.codec_modules())
            import_names.extend(_own_import_system_modules(cur_mod, source, import_names + lazy_import_names, seen))
        elif "sys" in import_names and "sys" not in seen and not current.sys_needs_module():
            import_names.remove("sys")
        # Include lazy imports only for first-class pcc-owned stdlib providers.
        # This covers module-init factories without admitting arbitrary host
        # stdlib/optional dependency trees into the no-libpython closure.
        for lazy_name in lazy_import_names:
            if (lazy_name == "sys" and lazy_name not in seen and lazy_name not in import_names
                    and not current.sys_needs_module()):
                continue
            if _pipeline_import_policy.is_pcc_owned_component(lazy_name) and _pipeline_import_policy.is_pcc_owned_component(cur_mod):
                import_names.append(lazy_name)  # the parser's own except*
                continue
            lazy_provider = _locate_native_stdlib_module_source(lazy_name)
            if (
                lazy_provider is not None
                and _native_stdlib_root_for_path(lazy_provider) is not None
            ):
                import_names.append(lazy_name)
        if current.library:
            import_names = _linked_provider_edges(cur_mod, import_names)
        import_names.extend(current.named_edges())
        import_names.extend(_pipeline_codec_links.needed_codec_modules(cur_mod))
        for import_name in import_names:
            top = import_name.split(".")[0]
            if (import_name in ("builtins", "weakref") and import_name not in seen
                    and current.uses_only_native_projections(ordered_srcs, ordered_mods, cur_src, import_name)):
                continue
            if (import_name in ("threading", "gc") and import_name not in seen
                    and current.uses_only_native_dispatch(ordered_srcs, cur_src, import_name)):
                if not current.library:
                    dispatched.add(import_name)
                continue
            if top == "pcc" and _pipeline_import_policy.is_pcc_owned_component(import_name):
                component_source = _locate_pcc_owned_component_source(import_name)
                if component_source is not None:
                    admit_provider(import_name, component_source)
                continue
            if (
                import_name in seen
                or import_name in _TEST_FACADE_IMPORT_MODULES
                or (
                    top in _COMPILE_TIME_ONLY_IMPORT_MODULES
                    and import_name not in _RUNTIME_IMPORTED_DIRECTIVE_MODULES
                    and (top in _UNLINKED_COMPILE_TIME_PROVIDERS
                         or not current.library)
                )
                or (
                    top in _NATIVE_BUILTIN_IMPORTS
                    and import_name
                    not in _NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER
                )
                or import_name in _SCAFFOLD_IMPORT_MODULES
            ):
                continue
            # Skip pcc internals UNLESS we're pulling pcc.ir.support (the
            # port registry — Issue 11.C.1). Other pcc.* modules are
            # already handled by the relative-import walker for the
            # bootstrap closure.
            if top == "pcc" and not import_name.startswith("pcc.ir.support."):
                continue
            target_src = _locate_native_stdlib_module_source(import_name)
            if target_src is None:
                continue
            for parent_mod, parent_src in _native_stdlib_parent_package_sources(import_name):
                admit_provider(parent_mod, parent_src)
            admit_provider(import_name, target_src)


def _expand_required_native_builtin_providers(
    ordered_srcs: list[str],
    ordered_mods: list[str],
    seen: dict[str, str],
) -> None:
    """Add finite semantic providers required by a shallow multi build.

    ``recursive_stdlib=False`` keeps optional stdlib discovery shallow, but it
    cannot omit a directly imported pcc-owned module required at runtime, nor
    one that defines symbols emitted directly by native lowering.  Keep these
    mandatory roots separate from the opt-in recursive stdlib closure; this
    pass admits only the named provider, not its transitive stdlib graph. The
    modules of the provider's own package are part of that provider.
    """
    queue = list(zip(ordered_srcs, ordered_mods))

    def admit(name: str, path: str) -> None:
        if name in seen:
            return
        _require_owned_provider(path, name)
        path = str(os.path.abspath(path))
        seen[name] = path
        ordered_srcs.append(path)
        ordered_mods.append(name)
        queue.append((path, name))

    queue_i = 0
    os_links = _pipeline_os_links.OsLinks(_library_source)
    rare_links = _pipeline_rare_links.RareLinks()
    dispatched = set()
    while (queue_i < len(queue) or _admit_program_parts(os_links, rare_links, seen, admit, dispatched)
           or _admit_namespace_packages(seen, admit)):
        src_path, mod_name = queue[queue_i]
        queue_i += 1
        try:
            current = _ScannedModule(mod_name, src_path, ordered_srcs[0])
        except OSError:
            continue
        if current.library:
            for local_src, local_mod in _package_import_targets(src_path, mod_name):
                if (_native_stdlib_root_for_path(local_src) is not None
                        and local_mod not in _unlinked_imports(mod_name)):
                    admit(local_mod, local_src)
        os_links.add(current.os_names())
        rare_links.add(current.rare_rows())
        projected = {}
        import_names = current.imports()[1]
        if not current.library:
            source = current.text()
            import_names.extend(current.codec_modules())
            import_names.extend(_own_import_system_modules(mod_name, source, import_names, seen))
        else:
            import_names = _linked_provider_edges(mod_name, import_names)
        import_names.extend(current.named_edges())
        import_names.extend(_pipeline_codec_links.needed_codec_modules(mod_name))
        for import_name in import_names:
            provider_name = import_name.split(".", 1)[0]
            component = (
                _locate_pcc_owned_component_source(import_name)
                if provider_name == "pcc"
                else None
            )
            if component is not None:
                provider_name = import_name
            elif "." in import_name and provider_name not in _UNLINKED_COMPILE_TIME_PROVIDERS:
                # The package object alone does not define urllib.parse.
                submodule = _locate_native_stdlib_module_source(import_name)
                if submodule is not None:
                    for parent_name, parent_source in _native_stdlib_parent_package_sources(import_name):
                        admit(parent_name, parent_source)
                    admit(import_name, submodule)
            if provider_name in seen or provider_name in _UNLINKED_COMPILE_TIME_PROVIDERS:
                continue
            if provider_name in ("builtins", "weakref"):
                if provider_name not in projected:
                    projected[provider_name] = current.uses_only_native_projections(
                        ordered_srcs, ordered_mods, src_path, provider_name,
                    )
                if projected[provider_name]:
                    continue
            if (provider_name in ("threading", "gc")
                    and current.uses_only_native_dispatch(ordered_srcs, src_path, provider_name)):
                if not current.library:
                    dispatched.add(provider_name)
                continue
            provider = component
            if provider is None:
                provider = _locate_native_stdlib_module_source(provider_name)
                if provider is None:
                    continue
                if provider_name == "sys":
                    # An explicit module list can itself contain providers
                    # that pass sys as a value, even without recursive stdlib.
                    if not current.sys_needs_module():
                        continue
                elif (provider_name in _NATIVE_BUILTIN_IMPORTS
                      and provider_name not in _REQUIRED_COMPILED_STDLIB_PROVIDERS):
                    continue
            admit(provider_name, provider)


def _relative_import_targets(
    src_path: str,
    mod_name: str,
    *,
    root_dir: Optional[str] = None,
    top_level_only: bool = False,
) -> list[tuple[str, str]]:
    """Return package-local import targets for init ordering."""
    return _package_import_targets(
        src_path,
        mod_name,
        root_dir=root_dir,
        top_level_only=top_level_only,
    )


def _order_module_init_deps_for(
    mod_name: str,
    module_to_src,
    module_set,
    dep_cache,
) -> list[str]:
    cached = dep_cache.get(mod_name)
    if cached is not None:
        return cached
    src_path = module_to_src[mod_name]
    deps: list[str] = []
    try:
        with open(src_path, "r", encoding="utf-8") as f:
            source = f.read()
    except OSError:
        source = ""

    def add_dep(dep_mod: str) -> None:
        if dep_mod in module_set and dep_mod != mod_name and dep_mod not in deps:
            deps.append(dep_mod)

    for dep_mod in _iter_source_import_specs(source, top_level_only=True):
        add_dep(dep_mod)
        top_mod = dep_mod.split(".", 1)[0]
        add_dep(top_mod)
    for module_spec, imported_names in _iter_source_import_from_specs(source, top_level_only=True):
        if module_spec.startswith("."):
            continue
        add_dep(module_spec)
        for imported_name in imported_names:
            if imported_name and imported_name != "*":
                add_dep(module_spec + "." + imported_name)

    for _dep_src, dep_mod in _relative_import_targets(
        src_path,
        mod_name,
        top_level_only=True,
    ):
        resolved_dep = dep_mod
        if (
            dep_mod == "pcc.ir.compat"
            and dep_mod not in module_set
            and "pcc.ir.ir" in module_set
        ):
            # ON-mode scaffold filtering replaces compat with the real
            # pcc.ir.ir provider. Preserve the top-init dependency
            # so IR type class objects exist before runtime_abi/layer1 use
            # VoidType(), IntType(), FunctionType(), etc.
            resolved_dep = "pcc.ir.ir"
        if resolved_dep in module_set and resolved_dep != mod_name:
            deps.append(resolved_dep)
    dep_cache[mod_name] = deps
    return deps


def _order_module_inits(
    src_paths: list[str],
    module_names: list[str],
    entry_module: str,
) -> list[str]:
    """Return a dependency-first order for sibling module top-inits."""
    if len(module_names) <= 1:
        return []
    module_to_src = {
        mod_name: str(os.path.abspath(src_path))
        for src_path, mod_name in zip(src_paths, module_names)
    }
    module_set = set(module_names)
    dep_cache: dict[str, list[str]] = {}
    ordered: list[str] = []
    visiting: set[str] = set()
    emitted: set[str] = set()

    roots = [entry_module]
    for mod_name in module_names:
        if mod_name != entry_module:
            roots.append(mod_name)
    for root in roots:
        stack = [(root, False)]
        while stack:
            mod_name, expanded = stack.pop()
            if mod_name in emitted:
                continue
            if expanded:
                visiting.discard(mod_name)
                emitted.add(mod_name)
                if mod_name != entry_module:
                    ordered.append(mod_name)
                continue
            if mod_name in visiting:
                continue
            visiting.add(mod_name)
            stack.append((mod_name, True))
            deps = _order_module_init_deps_for(
                mod_name,
                module_to_src,
                module_set,
                dep_cache,
            )
            dep_i = len(deps) - 1
            while dep_i >= 0:
                dep_mod = deps[dep_i]
                if dep_mod != entry_module and dep_mod not in emitted:
                    stack.append((dep_mod, False))
                dep_i -= 1
    return ordered
