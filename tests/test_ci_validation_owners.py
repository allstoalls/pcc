"""Authored platform coverage models. These never invoke PCC or pytest children."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import ci_validation_owners as owners
from scripts import ci_validation_run as run
from scripts import ci_validation_tools as tools
from scripts.ci_validation_inventory import classify

MODULE = "tests/cpp/test_headers.py"
LINUX = "linux-x86_64"
MAC = "macos-arm64"
ROOT = Path(__file__).resolve().parents[1]
# The owned Darwin executions of each C++ feature module, by test_cpp_<name>.py.
# A module with 0 only compares its sources with the reference compiler.
CPP_DARWIN_FEATURES = {
    "addresses_of_overloaded_members": 1, "admitted_forms": 0, "aggregate_and_string_arrays": 6,
    "aggregate_class_members": 1, "aggregate_construction": 5, "aggregates_with_bases": 3, "algorithm_header": 3,
    "alias_substitution": 0, "alias_substitution_failures": 2, "alias_templates": 2, "allocation_functions": 4,
    "allocator_traits": 2, "anonymous_structures": 2, "anonymous_union_defaults": 2, "arm_neon_header": 2,
    "array_and_swap_traits": 4, "array_argument_lists": 5, "array_members": 3, "array_references": 4,
    "array_results": 4, "array_types_in_template_headers": 0, "asm_statements": 4, "assignment_functions": 5,
    "assignment_lvalues": 5, "assignment_operands": 11, "assignment_order": 6, "atomic_header": 11,
    "awaited_classes": 2, "base_class_chains": 1, "base_tail_padding": 1, "bit_fields": 11, "bit_header": 2,
    "bitset_header": 6, "block_alignment": 4, "block_function_declarations": 1, "block_thread_local": 6,
    "block_types": 34, "bound_reference_members": 3, "braced_default_arguments": 5, "braced_lists": 23,
    "c_compatibility_headers": 1, "c_header_declarations": 4, "c_library_additions": 3,
    "call_and_initialization_gaps": 4, "callback_template_signatures": 3, "calls_of_dependent_objects": 0,
    "chrono_header": 2, "class_arrays": 2, "class_assignment_operands": 2, "class_casts_and_queries": 5,
    "class_conversions": 16, "class_key_types": 2, "class_layouts": 10, "class_member_constants_and_conversions": 8,
    "class_parameter_packs": 5, "class_parameters": 9, "class_prvalues": 4, "class_result_objects": 7,
    "class_result_register": 3, "class_rvalue_receivers": 2, "class_template_deduction": 1, "class_template_forms": 5,
    "class_temporaries": 10, "class_values": 18, "closure_pointers": 10, "comma_expressions": 1, "common_type": 1,
    "completed_lifetime_rows": 7, "complex_functions": 6, "condition_declarations": 1, "conditional_class_values": 2,
    "constant_block_objects": 4, "constant_calls": 3, "constant_evaluation": 5, "constant_namespace_objects": 1,
    "constant_packs": 2, "constant_static_members": 10, "constant_tables": 2, "constexpr_member_functions": 14,
    "constexpr_objects": 10, "constinit": 11, "constructed_static_arrays": 21, "constructor_template_definitions": 2,
    "constructor_templates": 11, "conversion_functions": 18, "conversion_templates": 2, "converting_queries": 1,
    "copy_members": 5, "cstdlib_callbacks": 3, "data_member_pointers": 14, "declarator_forms": 16,
    "declarator_lists": 6, "declared_lists": 37, "decltype_and_ellipsis_forms": 21, "deduced_results": 3,
    "deduction_from_lists": 2, "default_lambdas": 1, "default_member_initializer_classes": 1,
    "definitions_in_other_units": 3, "deleted_functions": 1, "deleting_destructors": 1, "demangled_names": 3,
    "dependent_alias_templates": 1, "dependent_member_types": 1, "dependent_named_types": 0,
    "dependent_signatures": 4, "dependent_template_bases": 2, "dependent_value_parameters": 2,
    "deque_and_adapters": 7, "derived_class_values": 4, "dollar_identifiers": 1, "dynamic_initialization": 3,
    "dynamic_types": 3, "empty_class_conversions": 1, "empty_class_values": 4, "enclosed_callees": 2,
    "enum_casts_and_inline_functions": 2, "enumeration_operators": 1, "exceptions": 38,
    "explicit_destructor_names": 1, "explicit_template_declarations": 2, "extension_queries": 1,
    "external_variable_templates": 3, "formerly_unimplemented_forms": 0, "friend_functions": 2,
    "friend_functions_in_parentheses": 0, "function_class_arguments": 9, "function_parameter_packs": 4,
    "function_pointers": 12, "function_references": 1, "function_results": 3, "function_template_arguments": 4,
    "function_template_definitions": 22, "function_template_ordering": 4, "function_template_specializations": 1,
    "function_try_blocks": 4, "function_type_qualifiers": 4, "functional_header": 5, "getter_properties": 1,
    "gnu_aligned_classes": 1, "gnu_attributes": 9, "gnu_attributes_in_declarations": 0, "gnu_constant_p": 2,
    "gnu_declaration_words": 3, "gnu_sync_builtins": 1, "gnu_weak_functions": 4, "goto": 2, "half_storage": 8,
    "hidden_class_names": 17, "hint_attributes": 1, "implicit_members": 21, "incomplete_class_signatures": 12,
    "indirect_class_calls": 2, "inherited_constructor_templates": 1, "inherited_constructors": 2,
    "inherited_reference_members": 3, "injected_base_names": 0, "injected_class_names": 11,
    "inline_functions_across_units": 2, "inline_members_after_class": 1, "inline_objects": 7, "inline_variables": 5,
    "instantiated_thread_objects": 2, "integer_formats": 1, "internal_objects": 5, "iterator_concept_constants": 4,
    "iterator_header": 8, "jump_and_context_headers": 3, "jumps_and_lifetimes": 2, "lambda_expressions": 49,
    "later_member_classes": 1, "lazy_member_instantiation": 14, "library_deduction_guides": 2,
    "library_header_forms": 5, "library_values": 8, "limits_headers": 2, "list_header": 5, "local_constant_tables": 1,
    "local_pointer_arrays": 1, "local_static_objects": 5, "logical_operator_candidates": 1,
    "logical_operator_functions": 1, "max_alignment": 2, "mem_initializers": 3, "member_and_explicit_templates": 4,
    "member_class_definitions": 2, "member_class_template_packs": 8, "member_class_templates": 4,
    "member_function_template_instances": 22, "member_offsets": 2, "member_pointers": 3,
    "member_template_definitions": 19, "member_template_results": 1, "member_templates_by_target": 0,
    "member_using_declarations": 1, "members_from_braced_lists": 2, "members_with_only_a_destructor": 1,
    "memory_builtins": 1, "minmax": 6, "multiple_inheritance": 6, "mutex_and_vector_headers": 5,
    "named_class_specializations": 6, "names_after_class_keys": 1, "names_in_open_classes": 1,
    "names_in_specializations": 0, "namespace_class_objects": 7, "namespace_references": 1,
    "nested_casts_and_array_parameters": 3, "network_headers": 6, "new_initializers": 6, "noexcept_operator": 3,
    "nondeduced_specializations": 1, "null_macro": 1, "numeric_header": 2, "object_alignment": 2,
    "object_template_arguments": 5, "optional_values": 1, "order_of_formed_arguments": 1, "ordered_containers": 14,
    "ordering_of_member_templates": 1, "outer_specializations": 1, "outside_definitions": 5,
    "outside_member_classes": 2, "outside_members": 3, "outside_template_members": 5, "overload_sets": 1,
    "pack_scopes": 3, "parameter_member_types": 5, "partial_template_ids": 4, "pending_signatures": 2,
    "placeholder_parameters": 1, "pointer_constants": 1, "pointer_slot_builtin": 1, "pointer_templates": 1,
    "posix_headers": 6, "pragma_pack": 2, "pytorch_c10_script": 1, "qualified_member_access": 2,
    "qualified_template_types": 3, "random_header": 6, "range_loops": 13, "ranges_header": 4, "ratio_header": 1,
    "raw_strings": 4, "record_alignment": 1, "ref_qualifiers": 2, "reference_casts": 1, "reference_members": 17,
    "regex_header": 11, "restricted_pointers": 1, "result_paths": 2, "retained_class_templates": 11,
    "returned_lists_and_function_names": 7, "rvalue_references": 35, "same_object_initialization": 18,
    "scalar_list_initialization": 1, "shared_definitions": 2, "sign_traits": 1, "signature_expressions": 11,
    "signature_symbols": 0, "smart_pointers": 3, "source_positions": 1, "specialization_bodies": 7,
    "specialization_bound_templates": 6, "specialization_order": 0, "specialized_special_members": 1,
    "static_cast_objects": 14, "static_class_arrays": 2, "static_members_in_templates": 8,
    "static_tables_and_instantiations": 7, "static_variable_templates": 1, "std_function": 7, "stream_headers": 8,
    "string_class": 2, "string_conversions": 1, "string_literal_operators": 1, "structured_bindings": 8,
    "subscript_operators": 1, "system_error_header": 1, "tag_dispatch_templates": 2, "template_addresses": 3,
    "template_argument_lanes": 17, "template_class_results": 7, "template_defaults": 3,
    "template_parameter_bases": 21, "template_redeclarations": 2, "template_static_assertions": 2,
    "template_template_parameters": 7, "temporary_lifetimes": 11, "thread_and_system_headers": 9,
    "thread_local_scalars": 2, "thread_objects": 16, "three_way_comparison": 6, "tinyxml2_upstream": 1,
    "trivial_destructors": 7, "tuple_header": 3, "tuple_language_forms": 4, "type_traits": 7,
    "types_of_overloaded_functions": 0, "undefined_templates": 0, "union_functions": 15, "union_lists": 4,
    "unions_with_derived_members": 3, "unit_local_classes": 9, "unit_local_specializations": 1,
    "unordered_containers": 13, "user_defined_literals": 1, "utility_header": 19, "variable_template_objects": 0,
    "variable_template_objects_and_symbols": 10, "variable_template_partials": 1, "variable_template_signatures": 1,
    "variadic_class_results": 2, "variadic_virtuals": 2, "variant_header": 3, "vector_header": 2, "vector_types": 3,
    "virtual_base_tables": 2, "virtual_function_instantiation": 1, "virtual_operators_and_member_pointers": 27,
    "volatile_classes": 1, "volatile_objects": 1, "volatile_placeholders": 0, "wide_integers": 8,
    "wide_string_literals": 1,
}
# Other shared modules with tests for a Darwin host or its tools, by tests/<name>.py: how many
# tests macOS owns for each set of tools they take from PATH.
SHARED_DARWIN_MODULES = {
    "c/test_owned_shared_api": {(): 17}, "c/test_self_backend_aarch64_regalloc": {(): 3},
    "c/test_self_backend_exception_labels": {(): 1}, "c/test_self_backend_tail_relocations": {(): 1},
    "python/test_aarch64_frame_slot_pairs": {(): 1}, "python/test_aarch64_frameless_forwarding": {(): 12},
    "python/test_aarch64_sp_relative_frame_slots": {(): 1}, "python/test_arm64_asm_driver": {("cc",): 11},
    "python/test_arm64_encode": {("cc",): 4}, "python/test_darwin_tls_leaf_protection": {(): 4},
    "python/test_freestanding_zlib": {("cc",): 21},
    "python/test_macho_archive": {("cc",): 6}, "python/test_macho_codesign": {("cc",): 9},
    "python/test_macho_exec_link": {("cc",): 28}, "python/test_macho_link_cc_objects": {("cc",): 5},
    "python/test_macho_link_relocatable": {("cc",): 10}, "python/test_macho_obj_data_section": {("cc",): 5},
    "python/test_macho_obj_full_sections": {("cc",): 5}, "python/test_macho_obj_minimal": {("cc",): 5},
    "python/test_macho_obj_reloc": {("cc",): 8}, "python/test_macho_obj_reloc_remaining": {("cc",): 5},
    "python/test_macho_obj_remaining_sections": {("as",): 1, ("as", "cc"): 1},
    "python/test_macho_spec": {("cc",): 5}, "python/test_macho_text_chunking": {(): 1},
    "python/test_macho_undefined_symbols": {(): 2}, "python/test_owned_dwarf": {(): 8},
    "python/test_owned_dwarf_exec": {(): 5}, "python/test_owned_dwarf_link": {(): 5},
    "python/test_owned_link_driver": {(): 2}, "python/test_owned_structured_object_boundary": {(): 1},
    "python/test_pipeline_self_backend_link_owner": {(): 4}, "python/test_self_backend_frame_address_fold": {(): 1},
    "python/test_self_backend_implicit_entry": {(): 3}, "python/test_self_obj_pcc_route": {("cc",): 3}}


def cpp_case_suffixes(tree, mark):
    ids = [keyword.value for keyword in mark.keywords if keyword.arg == "ids" and isinstance(keyword.value, ast.Tuple)]
    if ids:
        names = ast.literal_eval(ids[0])
        assert names and len(names) == len(set(names))
        return [f"[{name}]" for name in names]
    """Use literal dictionary keys or the declared name in each program tuple."""
    table = ast.unparse(mark.args[1])
    assert table in {"PROGRAMS", "CASES", "ROWS"}
    values, = [node.value for node in tree.body if isinstance(node, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == table for t in node.targets)]
    keys = values.keys if isinstance(values, ast.Dict) else [program.elts[0] for program in values.elts]
    names = [ast.literal_eval(key) for key in keys]
    assert names and len(names) == len(set(names))
    return [f"[{name}]" for name in names]


def cpp_darwin_feature_rows():
    """Rows of the feature modules, and the macOS nodes that also run clang++.

    A node that only macOS can run is in the owned source group; a reference
    test that Linux can run too keeps the original group. Reference tests are
    one row each, because their parameters do not change who owns them.
    """
    registry = json.loads(run.REFERENCES.read_text())["functions"]
    rows, with_reference = [], set()
    for stem, count in CPP_DARWIN_FEATURES.items():
        module = f"tests/cpp/test_cpp_{stem}.py"
        tree = ast.parse((ROOT / module).read_text())
        native = 0
        for function in (node for node in tree.body if isinstance(node, ast.FunctionDef)
                         and node.name.startswith("test_")):
            marks = {ast.unparse(mark.func): mark for mark in function.decorator_list if isinstance(mark, ast.Call)}
            assert "pytest.mark.skipif" not in marks
            gate = ""
            if "pytest.mark.pcc_gate" in marks:
                declared = marks["pytest.mark.pcc_gate"].keywords
                if [keyword.arg for keyword in declared][:2] == ["platforms", "machines"]:
                    # The default platform runs these programs, as it runs an ungated test.
                    # A probe asks whether the runtime archive is there.
                    assert all(keyword.arg == "probe" for keyword in declared[2:])
                    assert [ast.literal_eval(keyword.value) for keyword in declared[:2]] == [
                        ("linux",), ("x86_64", "amd64")]
                else:
                    if declared[0].arg == "platforms":
                        # A reference library that only macOS has.
                        assert ast.literal_eval(declared[0].value) == ("darwin",)
                        declared = declared[1:]
                    gate = ast.unparse(declared[0].value)
            assert gate in {"", "UNAVAILABLE", "REFERENCE_UNAVAILABLE", "UNAVAILABLE or REFERENCE_UNAVAILABLE"}
            owned = gate.startswith("UNAVAILABLE")
            assert ("pytest.mark.pcc_source_group" in marks) == owned
            assert ("pytest.mark.xdist_group" in marks) == bool(gate)
            if gate:
                assert ast.unparse(marks["pytest.mark.xdist_group"]) == (
                    "pytest.mark.xdist_group(name='cpp-darwin-native')")
            suffixes = [""]
            if owned:
                assert ast.unparse(marks["pytest.mark.pcc_source_group"]) == (
                    "pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')")
                if "pytest.mark.parametrize" in marks:
                    suffixes = cpp_case_suffixes(tree, marks["pytest.mark.parametrize"])
                native += len(suffixes)
            for suffix in suffixes:
                node = module + "::" + function.name + suffix
                if gate == "UNAVAILABLE or REFERENCE_UNAVAILABLE":
                    with_reference.add(node)
                rows.append({"file": module, "function": function.name, "nodeid": node, "canonical_nodeid": node,
                             "lane": classify(module, function.name, False, registry),
                             "groups": ["cpp-darwin-owned"] if owned else ["cpp-darwin-native"] if gate else [],
                             "gates": [{"unavailable": "Darwin required"}] if owned else [],
                             "selected_by_repository": not owned,
                             "reference_activity": registry.get(module, {}).get(function.name, "unknown")})
        assert native == count, module
    # The stdint comparison reads the Apple SDK headers, so it stands alone.
    module = "tests/cpp/test_cpp_stdint_header.py"
    name = "test_apple_functions_have_the_names_of_the_sdk_types"
    tree = ast.parse((ROOT / module).read_text())
    function, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    assert [ast.unparse(mark) for mark in function.decorator_list] == [
        "pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)"]
    node = module + "::" + name
    with_reference.add(node)
    rows.append({"file": module, "function": name, "nodeid": node, "canonical_nodeid": node,
                 "lane": classify(module, name, False, registry), "groups": [],
                 "gates": [{"unavailable": "Darwin required"}], "selected_by_repository": False,
                 "reference_activity": registry.get(module, {}).get(name, "unknown")})
    return rows, with_reference


def cpp_darwin_rows():
    """Read source declarations, never import the native fixtures or run PCC."""
    registry = json.loads(run.REFERENCES.read_text())["functions"]
    rows = []
    counts = {"deferred_construction_proofs": 3, "mixed_static_overloads": 4,
              "protected_base_constructors": 5, "static_data_members": 11, "static_member_arrays": 7}
    native_name = "test_programs_run_natively_with_owned_compile_assemble_and_link"
    assert {path.relative_to(ROOT).as_posix() for path in (ROOT / "tests/cpp").glob("test_*.py")
            if "cpp-darwin-native" in path.read_text()} == {
                f"tests/cpp/test_cpp_{stem}.py" for stem in (*counts, *CPP_DARWIN_FEATURES, "filesystem")} | {"tests/cpp/test_cpp23_dialect.py"}
    for stem, count in counts.items():
        module = f"tests/cpp/test_cpp_{stem}.py"
        tree = ast.parse((ROOT / module).read_text())
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        programs = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == "PROGRAMS" for target in node.targets))
        assert len(programs) == count
        grouped = set()
        for function in functions.values():
            marks = {ast.unparse(mark.func): mark for mark in function.decorator_list if isinstance(mark, ast.Call)}
            if function.name == native_name:
                declaration = marks["pytest.mark.pcc_source_group"]
                assert not declaration.args
                assert {keyword.arg: ast.literal_eval(keyword.value) for keyword in declaration.keywords} == {
                    "legacy": "cpp-darwin-native", "name": "cpp-darwin-owned"}
                assert ast.unparse(marks["pytest.mark.pcc_gate"].keywords[0].value) == "UNAVAILABLE"
            else:
                assert "pytest.mark.pcc_source_group" not in marks
            if "pytest.mark.xdist_group" in marks:
                grouped.add(function.name)
                group = marks["pytest.mark.xdist_group"]
                assert not group.args
                assert {keyword.arg: ast.literal_eval(keyword.value) for keyword in group.keywords} == {
                    "name": "cpp-darwin-native"}
        assert grouped == {native_name, "test_reference_compiler_returns_the_same_value"} | (
            {"test_reference_compiler_rejects_the_same_sources"}
            if "test_reference_compiler_rejects_the_same_sources" in functions else set())
        for name in (native_name, "test_reference_compiler_returns_the_same_value",
                     "test_programs_compile_to_stable_linux_artifacts", "test_reference_compiler_rejects_the_same_sources"):
            if name not in functions:
                continue
            assert not any(ast.unparse(mark) == "pytest.mark.integration" for mark in functions[name].decorator_list)
            suffixes = [f"[{program[0]}]" for program in programs] if name != "test_reference_compiler_rejects_the_same_sources" else [""]
            for suffix in suffixes:
                node = module + "::" + name + suffix
                is_native = name == native_name
                rows.append({"file": module, "function": name, "nodeid": node, "canonical_nodeid": node,
                             "lane": classify(module, name, False, registry),
                             "groups": ["cpp-darwin-owned"] if is_native else
                                       ["cpp-darwin-native"] if name.startswith("test_reference") else [],
                             "gates": [{"unavailable": "Darwin required"}] if is_native else [],
                             "selected_by_repository": not is_native,
                             "reference_activity": registry.get(module, {}).get(name, "unknown")})
    # Standalone Darwin executions can use dictionary keys as pytest IDs.
    # Their Linux reference counterparts remain on the default platform.
    for stem, count in {
        "iosfwd": 1, "optional": 3, "ostream": 6, "stdexcept": 4, "streambuf_dispatch": 4, "string_storage": 7,
        "string_streams": 5, "string_view": 3, "target_conditionals": 1, "unique_ptr": 3,
    }.items():
        module = f"tests/cpp/test_cpp_{stem}.py"
        tree = ast.parse((ROOT / module).read_text())
        native = 0
        for function in (node for node in tree.body if isinstance(node, ast.FunctionDef)):
            marks = {ast.unparse(mark.func): mark for mark in function.decorator_list if isinstance(mark, ast.Call)}
            gate = marks.get("pytest.mark.pcc_gate")
            if not gate or ast.unparse(gate.keywords[0].value) != "UNAVAILABLE":
                continue
            assert all(ast.unparse(mark).startswith(("pytest.mark.parametrize(", "pytest.mark.pcc_gate("))
                       for mark in function.decorator_list)
            parameter = marks.get("pytest.mark.parametrize")
            suffixes = cpp_case_suffixes(tree, parameter) if parameter else [""]
            native += len(suffixes)
            for suffix in suffixes:
                node = f"{module}::{function.name}{suffix}"
                rows.append({"file": module, "function": function.name, "nodeid": node, "canonical_nodeid": node,
                             "lane": classify(module, function.name, False, registry), "groups": [],
                             "gates": [{"unavailable": "requires an arm64 Darwin host for owned Mach-O execution"}],
                             "selected_by_repository": False,
                             "reference_activity": registry.get(module, {}).get(function.name, "unknown")})
        assert native == count, module
    # New standalone owned Darwin executions use the same split resource
    # group, with their reference and Linux IR checks left on Linux.
    for filename, names in {
        "test_cpp23_dialect.py": {"test_cpp23_string_contains"},
        "test_cpp_filesystem.py": {"test_posix_filesystem_program", "test_recursive_walk_program"},
    }.items():
        module = f"tests/cpp/{filename}"
        tree = ast.parse((ROOT / module).read_text())
        grouped = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)
                   and any(ast.unparse(m).startswith("pytest.mark.xdist_group(")
                           for m in n.decorator_list)}
        assert set(grouped) == names
        for name, function in grouped.items():
            assert {ast.unparse(m) for m in function.decorator_list} == {
                "pytest.mark.xdist_group(name='cpp-darwin-native')",
                "pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')",
                "pytest.mark.pcc_gate(unavailable=UNAVAILABLE)",
            }
            node = module + "::" + name
            rows.append({"file": module, "function": name, "nodeid": node, "canonical_nodeid": node,
                         "lane": classify(module, name, False, registry), "groups": ["cpp-darwin-owned"],
                         "gates": [{"unavailable": "requires an arm64 Darwin host for owned Mach-O execution"}],
                         "selected_by_repository": False,
                         "reference_activity": registry.get(module, {}).get(name, "unknown")})
    # These standalone Darwin variadic executions carry one pcc_gate and no
    # pcc_source_group. On the Linux inventory they are deselected with the
    # gate's reason; parse/error probes remain ordinary obligations.
    module = "tests/cpp/test_cpp_darwin_varargs.py"
    tree = ast.parse((ROOT / module).read_text())
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    source_tree = ast.parse((ROOT / "tests/cpp/test_cpp_cstdarg.py").read_text())
    programs = next(node.value for node in source_tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "PROGRAMS" for target in node.targets))
    names = [ast.literal_eval(program.elts[0]) for program in programs.elts]
    assert len(names) == len(set(names)) == 14
    execute = "test_cstdarg_originals_execute_through_the_cli_on_apple_arm64"
    hello = "test_cstdio_printf_hello_world_executes_on_apple_arm64"
    for name in (execute, hello):
        marks = {ast.unparse(mark.func): mark for mark in functions[name].decorator_list if isinstance(mark, ast.Call)}
        assert "pytest.mark.skipif" not in marks
        assert ast.unparse(marks["pytest.mark.pcc_gate"]) == "pytest.mark.pcc_gate(unavailable=DARWIN_ARM64_UNAVAILABLE)"
        assert "pytest.mark.pcc_source_group" not in marks
        for suffix in ([f"[{program}]" for program in names] if name == execute else [""]):
            node = module + "::" + name + suffix
            rows.append({"file": module, "function": name, "nodeid": node, "canonical_nodeid": node,
                         "lane": classify(module, name, False, registry), "groups": [],
                         "gates": [{"unavailable": "requires an arm64 Darwin host for owned Mach-O execution"}],
                         "selected_by_repository": False,
                         "reference_activity": registry.get(module, {}).get(name, "unknown")})
    return sorted(rows, key=lambda entry: entry["canonical_nodeid"])


def go_darwin_rows():
    """Exact shared Go group from source literals; no Go test module import."""
    registry = json.loads(run.REFERENCES.read_text())["functions"]
    native_functions = {
        "tests/go/test_elided_composite_literals.py":
            "test_fixture_runs_natively_with_owned_compile_assemble_and_link",
        "tests/go/test_floating_types.py": "test_program_runs_with_owned_compile_assemble_and_link",
    }
    grouped_functions = {
        "test_defer_statements": {"test_reference_accepts_and_rejects_the_same_sources"},
        "test_elided_composite_literals": {
            "test_fixture_runs_natively_with_owned_compile_assemble_and_link",
            "test_reference_toolchain_computes_the_same_values",
            "test_reference_rejects_the_same_sources_at_the_same_positions"},
        "test_floating_types": {"test_program_runs_with_owned_compile_assemble_and_link",
            "test_reference_returns_the_same_value", "test_reference_accepts_and_rejects_the_same_sources"},
        "test_function_literal_syntax": {"test_reference_accepts_the_same_sources"},
        "test_owned_runtime_package": {"test_reference_gives_the_same_verdicts"},
        "test_type_assertions": {"test_reference_accepts_and_rejects_the_same_sources"},
    }
    modules = {f"tests/go/{stem}.py" for stem in grouped_functions}
    assert {path.relative_to(ROOT).as_posix() for path in (ROOT / "tests/go").glob("test_*.py")
            if "go-darwin-native" in path.read_text()} == modules
    rows = []
    for module in sorted(modules):
        tree = ast.parse((ROOT / module).read_text())
        expected = next((ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                         and any(isinstance(target, ast.Name) and target.id == "EXPECTED"
                                 for target in node.targets)), None)
        found = set()
        for function in (node for node in tree.body if isinstance(node, ast.FunctionDef)):
            marks = {ast.unparse(mark.func): mark for mark in function.decorator_list if isinstance(mark, ast.Call)}
            is_native = function.name == native_functions.get(module)
            if is_native:
                declaration = marks["pytest.mark.pcc_source_group"]
                assert not declaration.args
                assert {keyword.arg: ast.literal_eval(keyword.value) for keyword in declaration.keywords} == {
                    "legacy": "go-darwin-native", "name": "go-darwin-owned"}
            else:
                assert "pytest.mark.pcc_source_group" not in marks
            if "pytest.mark.xdist_group" not in marks:
                continue
            found.add(function.name)
            group = marks["pytest.mark.xdist_group"]
            assert not group.args and {keyword.arg: ast.literal_eval(keyword.value)
                for keyword in group.keywords} == {"name": "go-darwin-native"}
            gate = marks["pytest.mark.pcc_gate"]
            assert not gate.args and len(gate.keywords) == 1 and gate.keywords[0].arg == "unavailable"
            assert ast.unparse(gate.keywords[0].value) == ("UNAVAILABLE" if is_native else "REFERENCE_UNAVAILABLE")
            assert not any(ast.unparse(mark) == "pytest.mark.integration" for mark in function.decorator_list)
            suffixes = [""]
            if "pytest.mark.parametrize" in marks:
                param = marks["pytest.mark.parametrize"]
                assert not param.keywords and len(param.args) == 2
                assert ast.literal_eval(param.args[0]) == "function,expected" and ast.unparse(param.args[1]) == "EXPECTED"
                assert expected == (("Rows", 254), ("Anonymous", 270480), ("Indexed", 9478), ("Nested", 123546))
                suffixes = [f"[{name}-{value}]" for name, value in expected]
            for suffix in suffixes:
                node = module + "::" + function.name + suffix
                rows.append({"file": module, "function": function.name, "nodeid": node, "canonical_nodeid": node,
                    "lane": classify(module, function.name, False, registry),
                    "groups": ["go-darwin-owned" if is_native else "go-darwin-native"],
                    "gates": [{"unavailable": "Darwin required" if is_native else None}],
                    "selected_by_repository": not is_native,
                    "reference_activity": registry.get(module, {}).get(function.name, "unknown")})
        assert found == grouped_functions[Path(module).stem]
    assert len(rows) == 16
    assert sum(row["groups"] == ["go-darwin-owned"] for row in rows) == 5
    assert sum(row["groups"] == ["go-darwin-native"] and row["lane"] == "ordinary" for row in rows) == 9
    assert sum(row["lane"] == "reference" for row in rows) == 2
    return sorted(rows, key=lambda row: row["canonical_nodeid"])


def row(name, *, selected=True, lane="reference", groups=()):
    return {"file": MODULE, "function": name, "nodeid": MODULE + "::" + name,
            "canonical_nodeid": MODULE + "::" + name, "lane": lane,
            "selected_by_repository": selected, "groups": list(groups),
            "gates": [], "reference_activity": "external-reference"}


def manifest(platforms=None):
    platforms = platforms or [MAC]
    return {"schema": 1, "default_platform": LINUX, "overrides": [
        {"domain": "cpp", "lane": "reference", "nodeid": row("darwin")["nodeid"],
         "platforms": platforms, "tools": {platform: ["clang"] for platform in platforms}}]}


def test_mixed_module_partition_preserves_raw_gate_metadata():
    rows = [row("linux"), row("darwin", selected=False)]
    frozen = copy.deepcopy(rows)
    linux = owners.partition(rows, manifest(), "cpp", "reference", LINUX)
    assert linux["local_nodeids"] == [row("linux")["nodeid"]]
    assert linux["transfers"] == [dict(domain="cpp", lane="reference", nodeid=row("darwin")["nodeid"],
                                      platform=MAC, tools=["clang"])]
    mac = owners.partition(rows, manifest(), "cpp", "reference", MAC, complete=False)
    assert mac["local_nodeids"] == [row("darwin")["nodeid"]]
    assert rows == frozen
    assert not rows[1]["selected_by_repository"]  # A missing owner gate remains UNRUN.
    assert owners.owner_modules(manifest(), "cpp", "reference", MAC) == [MODULE]
    assert owners.additional_campaigns(["cpp"], manifest()) == [
        {"domain": "cpp", "lane": "reference", "platform": MAC, "runner": "macos-15"}]

    actual, _ = owners.read_manifest(ROOT)
    feature_rows, with_reference = cpp_darwin_feature_rows()
    cpp_rows = sorted([*cpp_darwin_rows(), *feature_rows], key=lambda entry: entry["canonical_nodeid"])
    grouped_native = [entry for entry in cpp_rows if entry["groups"] == ["cpp-darwin-owned"]]
    vararg_native = [entry for entry in cpp_rows if entry["file"] == "tests/cpp/test_cpp_darwin_varargs.py"]
    sdk_native = [entry for entry in cpp_rows if entry["file"] == "tests/cpp/test_cpp_stdint_header.py"]
    library_native = [entry for entry in cpp_rows if not entry["groups"] and entry["gates"]
                      and entry not in vararg_native and entry not in sdk_native]
    assert len(library_native) == 37
    native = [entry for entry in cpp_rows if entry in grouped_native or entry in vararg_native
              or entry in sdk_native or entry in library_native]
    reference = [entry for entry in cpp_rows if entry["groups"] == ["cpp-darwin-native"]]
    assert len(grouped_native) == 1702 and len(vararg_native) == 15 and len(sdk_native) == 1
    assert len(native) == 1755 and all(entry["lane"] == "ordinary" for entry in native)
    assert sum(entry["lane"] == "ordinary" for entry in reference) == 666
    assert sum(entry["lane"] == "reference" for entry in reference) == 20
    # These independently reviewed external syntax-only functions add one
    # model row each; their original parametrizations and gates stay intact.
    reviewed_reference_ids = sorted((
        "tests/cpp/test_cpp_unit_local_classes.py::test_original_local_get_is_valid_cxx17_reference_only",
        "tests/cpp/test_cpp_qualified_member_access.py::test_class_head_reference_syntax_only",
    ))
    reviewed_reference_rows = [entry for entry in reference
                               if entry["canonical_nodeid"] in reviewed_reference_ids]
    assert sorted(entry["canonical_nodeid"] for entry in reviewed_reference_rows) == reviewed_reference_ids
    assert all(entry["lane"] == "reference" and entry["reference_activity"]["activity"] == "external-reference"
               for entry in reviewed_reference_rows)
    native_ids = [entry["canonical_nodeid"] for entry in native]
    required = {node: ["clang++"] if node in with_reference else [] for node in native_ids}
    assert len(with_reference) == 12
    assert [rule for rule in actual["overrides"] if rule["domain"] == "cpp" and rule["lane"] == "ordinary"
            and MAC in rule["platforms"]] == [
        {"domain": "cpp", "lane": "ordinary", "nodeid": node, "platforms": [MAC], "tools": {MAC: required[node]}}
        for node in native_ids]
    # Full-domain partition also checks the existing, independent SDK rule.
    sdk, = [rule for rule in actual["overrides"] if rule["domain"] == "cpp" and rule["lane"] == "reference"]
    sdk_file, sdk_function = sdk["nodeid"].split("::")
    all_rows = [*cpp_rows, {"file": sdk_file, "function": sdk_function, "nodeid": sdk["nodeid"],
                          "canonical_nodeid": sdk["nodeid"], "lane": "reference", "groups": [], "gates": [],
                          "selected_by_repository": False, "reference_activity": "external-reference"}]
    integration = []
    for module, name, gate in (
        ("tests/cpp/test_cpp_cfenv_header.py", "test_darwin_exception_flags_match_cpp17_reference",
         "platforms=('darwin',), machines=('arm64', 'aarch64')"),
        ("tests/cpp/test_cpp_target_conditionals.py", "test_conditionals_agree_with_the_installed_macos_sdk",
         "unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE"),
    ):
        tree = ast.parse((ROOT / module).read_text())
        case, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
        assert [ast.unparse(m) for m in case.decorator_list] == [
            "pytest.mark.integration", f"pytest.mark.pcc_gate({gate})"]
        node = module + "::" + name
        integration.append(dict(row(name, lane="integration", selected=False), file=module,
                                nodeid=node, canonical_nodeid=node))
    all_rows.extend(integration)
    # The Linux arm64 programs belong to that platform's complete pytest.
    elsewhere = [rule["nodeid"] for rule in actual["overrides"]
                 if rule["domain"] == "cpp" and rule["platforms"] == ["linux-aarch64"]]
    assert len(elsewhere) == 15
    all_rows.extend(dict(row("", lane="ordinary", selected=False), file=node.split("::")[0],
                         function=node.split("::")[1].split("[")[0], nodeid=node, canonical_nodeid=node)
                    for node in elsewhere)
    frozen = copy.deepcopy(all_rows)
    sdk_owner = owners.partition(all_rows, actual, "cpp", "integration", LINUX)
    assert sdk_owner["transfers"] == [
        dict(domain="cpp", lane="integration", nodeid=case["nodeid"], platform=MAC, tools=["clang++"])
        for case in integration]
    integration_modules = {entry["file"] for entry in integration}
    integration_rows = [entry for entry in all_rows if entry["file"] in integration_modules]
    mac_integration = owners.partition(integration_rows, actual, "cpp", "integration", MAC, complete=False)
    assert mac_integration["local_nodeids"] == [case["nodeid"] for case in integration]
    linux = owners.partition(all_rows, actual, "cpp", "ordinary", LINUX)
    assert linux["local_nodeids"] == sorted(entry["canonical_nodeid"] for entry in cpp_rows
                                           if entry["lane"] == "ordinary" and entry not in native)
    assert [entry for entry in linux["transfers"] if entry["platform"] == MAC] == [
        dict(domain="cpp", lane="ordinary", nodeid=node, platform=MAC, tools=required[node]) for node in native_ids]
    assert [entry for entry in linux["transfers"] if entry["platform"] != MAC] == [
        dict(domain="cpp", lane="ordinary", nodeid=node, platform="linux-aarch64", tools=[]) for node in elsewhere]
    # Both reference-only functions must retain their default Linux owner and
    # may not disappear from the union by being relabelled or transferred.
    assert not set(reviewed_reference_ids) & {entry["nodeid"] for entry in linux["obligations"]}
    reference_owner = owners.partition(all_rows, actual, "cpp", "reference", LINUX)
    assert [entry for entry in reference_owner["obligations"] if entry["nodeid"] in reviewed_reference_ids] == [
        dict(domain="cpp", lane="reference", nodeid=node, platform=LINUX, tools=[])
        for node in reviewed_reference_ids]
    assert set(reviewed_reference_ids) <= set(reference_owner["local_nodeids"])
    assert all_rows == frozen
    # Collect every node of each owned module, including other lanes.
    ordinary_modules = {entry["file"] for entry in native}
    mixed_rows = [entry for entry in all_rows if entry["file"] in ordinary_modules]
    mac_rows = copy.deepcopy(mixed_rows)
    for entry in mac_rows:
        if entry in native:
            entry.update(selected_by_repository=True, gates=[{"unavailable": None}])
    mac = owners.partition(mac_rows, actual, "cpp", "ordinary", MAC, complete=False)
    assert mac["local_nodeids"] == native_ids
    # A module without a program for macOS alone has nothing to transfer.
    assert {entry["nodeid"] for entry in mac["transfers"]} == {
        node for node in linux["local_nodeids"] if node.split("::")[0] in ordinary_modules}
    assert owners.owner_modules(actual, "cpp", "ordinary", MAC) == sorted({entry["file"] for entry in native})

    # The routing declaration never satisfies an unavailable prerequisite.
    unavailable = owners.partition(mixed_rows, actual, "cpp", "ordinary", MAC, complete=False)
    unrun = [dict(entry, status="UNRUN_PREREQUISITE") for entry in cpp_rows
             if entry["canonical_nodeid"] in unavailable["local_nodeids"] and not entry["selected_by_repository"]]
    assert len(unrun) == len(native_ids) and [entry["canonical_nodeid"] for entry in unrun] == native_ids
    assert run.campaign_status({"batches": [], "unrun": unrun, "lane_count": len(native_ids),
                                "coverage": unavailable}) == "INCOMPLETE_UNRUN"

    # Neither an omitted/wrong owner nor bypassing the explicit source-only
    # declaration can silently split the serial native group.
    for wrong in ("missing", "linux"):
        bad = copy.deepcopy(actual)
        target = next(rule for rule in bad["overrides"] if rule["nodeid"] == grouped_native[0]["canonical_nodeid"])
        if wrong == "missing":
            bad["overrides"].remove(target)
        else:
            target.update(platforms=[LINUX], tools={LINUX: []})
        with pytest.raises(ValueError, match="splits xdist group"):
            owners.partition(all_rows, bad, "cpp", "ordinary", LINUX)
    legacy_rows = copy.deepcopy(all_rows)
    for entry in legacy_rows:
        if entry["canonical_nodeid"] in {row["canonical_nodeid"] for row in grouped_native}:
            entry["groups"] = ["cpp-darwin-native"]
    with pytest.raises(ValueError, match="splits xdist group"):
        owners.partition(legacy_rows, actual, "cpp", "ordinary", LINUX)


    # Go has the same mixed legacy mutex, with five owned nodes and eleven
    # untouched host-native Go oracles across the original two lanes.
    go_rows = go_darwin_rows()
    frozen_go = copy.deepcopy(go_rows)
    grouped_native_ids = [entry["canonical_nodeid"] for entry in go_rows if entry["groups"] == ["go-darwin-owned"]]
    assert len(grouped_native_ids) == 5
    native_ids = sorted(grouped_native_ids)
    expected_rules = [{"domain": "go", "lane": "ordinary", "nodeid": node,
                       "platforms": [MAC], "tools": {MAC: []}} for node in native_ids]
    assert [rule for rule in actual["overrides"] if rule["domain"] == "go"] == expected_rules
    linux = owners.partition(go_rows, actual, "go", "ordinary", LINUX)
    assert len(linux["local_nodeids"]) == 9
    assert linux["transfers"] == [dict(domain="go", lane="ordinary", nodeid=node, platform=MAC, tools=[])
                                  for node in native_ids]
    reference = owners.partition(go_rows, actual, "go", "reference", LINUX)
    assert len(reference["local_nodeids"]) == 2 and reference["transfers"] == []
    assert owners.additional_campaigns(["go"], actual) == [
        dict(domain="go", lane="ordinary", platform=MAC, runner="macos-15")]
    modules = owners.owner_modules(actual, "go", "ordinary", MAC)
    assert modules == ["tests/go/test_elided_composite_literals.py", "tests/go/test_floating_types.py"]
    mac_rows = [copy.deepcopy(entry) for entry in go_rows if entry["file"] in modules]
    unavailable = owners.partition(mac_rows, actual, "go", "ordinary", MAC, complete=False)
    assert unavailable["local_nodeids"] == native_ids
    unrun = [dict(entry, status="UNRUN_PREREQUISITE") for entry in mac_rows
             if entry["canonical_nodeid"] in native_ids and not entry["selected_by_repository"]]
    assert len(unrun) == 5
    assert run.campaign_status({"batches": [], "unrun": unrun, "lane_count": 5,
                               "coverage": unavailable}) == "INCOMPLETE_UNRUN"
    for entry in mac_rows:
        if entry["canonical_nodeid"] in native_ids:
            entry.update(selected_by_repository=True, gates=[{"unavailable": None}])
    mac = owners.partition(mac_rows, actual, "go", "ordinary", MAC, complete=False)
    assert mac["local_nodeids"] == native_ids and len(mac["transfers"]) == 7
    assert owners.required_tool_bindings(mac["obligations"], MAC,
        {"go": {"status": "UNRUN_PREREQUISITE"}}) == {"platform": MAC, "bindings": []}
    assert go_rows == frozen_go
    for wrong in ("missing", "linux", "both"):
        bad = copy.deepcopy(actual)
        target = next(rule for rule in bad["overrides"] if rule["nodeid"] == grouped_native_ids[0])
        if wrong == "missing":
            bad["overrides"].remove(target)
        else:
            platforms = [LINUX] if wrong == "linux" else [LINUX, MAC]
            target.update(platforms=platforms, tools={platform: [] for platform in platforms})
        with pytest.raises(ValueError, match="splits xdist group"):
            owners.partition(go_rows, bad, "go", "ordinary", LINUX)
    legacy_rows = copy.deepcopy(go_rows)
    for entry in legacy_rows:
        entry["groups"] = ["go-darwin-native"]
    with pytest.raises(ValueError, match="splits xdist group"):
        owners.partition(legacy_rows, actual, "go", "ordinary", LINUX)


def test_all_of_owners_never_becomes_fallback():
    result = owners.partition([row("darwin")], manifest([LINUX, MAC]), "cpp", "reference", LINUX)
    assert len(result["obligations"]) == 2
    assert result["local_nodeids"] == [row("darwin")["nodeid"]]
    assert result["transfers"][0]["platform"] == MAC


@pytest.mark.parametrize("change", [
    lambda m: m.update(schema=True),
    lambda m: m.update(extra="unknown"),
    lambda m: m["overrides"].append(copy.deepcopy(m["overrides"][0])),
    lambda m: m["overrides"][0].update(platforms=[MAC, MAC]),
    lambda m: m["overrides"][0].update(platforms=["windows-x86_64"]),
    lambda m: m["overrides"][0].update(lane="fallback"),
    lambda m: m["overrides"][0].update(nodeid="../test.py::test_bad"),
    lambda m: m["overrides"][0].update(tools={}),
    lambda m: m["overrides"][0].update(tools={MAC: ["clang", "clang"]}),
])
def test_malformed_or_duplicate_rules_fail_closed(change):
    value = manifest()
    change(value)
    with pytest.raises(ValueError):
        owners.validate_manifest(value)


@pytest.mark.parametrize("rows,match", [
    ([row("linux")], "stale"),
    ([row("darwin", lane="ordinary")], "lane mismatch"),
    ([row("darwin"), row("darwin")], "duplicate"),
    ([row("linux", groups=["dependency"]), row("darwin", groups=["dependency"])], "splits"),
])
def test_inventory_rules_fail_closed(rows, match):
    with pytest.raises(ValueError, match=match):
        owners.partition(rows, manifest(), "cpp", "reference", LINUX)


def test_stale_rules_checked_across_lanes_but_not_uncollected_mac_modules():
    value = manifest()
    other = copy.deepcopy(value["overrides"][0])
    other.update(nodeid="tests/cpp/test_other.py::test_other", lane="ordinary")
    value["overrides"].append(other)
    with pytest.raises(ValueError, match="stale"):
        owners.partition([row("darwin")], value, "cpp", "reference", LINUX)
    assert owners.partition([row("darwin")], value, "cpp", "reference", MAC,
                            complete=False)["local_nodeids"] == [row("darwin")["nodeid"]]


def test_parameterized_exact_ids_are_distinct():
    value = manifest()
    value["overrides"][0]["nodeid"] = row("darwin[a]")["nodeid"]
    result = owners.partition([row("darwin[a]"), row("darwin[b]")], value, "cpp", "reference", LINUX)
    assert result["local_nodeids"] == [row("darwin[b]")["nodeid"]]


def test_manifest_digest_is_exact_bytes_and_duplicate_keys_rejected(tmp_path):
    path = tmp_path / owners.MANIFEST
    path.parent.mkdir(parents=True)
    data = json.dumps(manifest()).encode() + b"\n"
    path.write_bytes(data)
    assert owners.read_manifest(tmp_path) == (manifest(), hashlib.sha256(data).hexdigest())
    path.write_text('{"schema":1,"schema":1}')
    with pytest.raises(ValueError, match="duplicate"):
        owners.read_manifest(tmp_path)


def context(monkeypatch):
    for name, value in {"GITHUB_REPOSITORY": "owner/repo", "GITHUB_SHA": "a" * 40,
                        "GITHUB_RUN_ID": "12", "GITHUB_RUN_ATTEMPT": "2"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(owners.host_platform, "system", lambda: "Linux")
    monkeypatch.setattr(owners.host_platform, "machine", lambda: "x86_64")


@pytest.mark.parametrize("key,value", [("GITHUB_SHA", "main"), ("GITHUB_RUN_ID", "0"),
                                        ("GITHUB_RUN_ATTEMPT", "-1"), ("GITHUB_REPOSITORY", "repo")])
def test_invalid_context_rejected(monkeypatch, key, value):
    context(monkeypatch)
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match="context"):
        owners.host_context(LINUX)


def test_actual_host_cannot_be_relabelled(monkeypatch):
    context(monkeypatch)
    assert owners.host_context(LINUX)[1] == {"platform": LINUX, "system": "Linux", "machine": "x86_64"}
    with pytest.raises(ValueError, match="actual host"):
        owners.host_context(MAC)
    monkeypatch.setattr(owners.host_platform, "machine", lambda: "aarch64")
    with pytest.raises(ValueError, match="actual host"):
        owners.host_context(LINUX)


def test_required_tools_bind_actual_path_and_available_receipt(tmp_path, monkeypatch):
    path = tmp_path / "clang"
    path.write_bytes(b"audited fixture")
    monkeypatch.setattr(owners.shutil, "which", lambda _: str(path))
    obligation = {"platform": MAC, "tools": ["clang"]}
    receipt = {"clang": {"status": "AVAILABLE", "invocation": str(path), "resolved": str(path.resolve()),
                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}}
    before = owners.required_tool_bindings([obligation], MAC, receipt)
    assert before["bindings"][0]["tool"] == "clang"
    for key, value in [("status", "UNRUN_PREREQUISITE"), ("invocation", "/other/clang"),
                       ("resolved", "/other/clang"), ("sha256", "0" * 64)]:
        bad = copy.deepcopy(receipt)
        bad["clang"][key] = value
        with pytest.raises(ValueError):
            owners.required_tool_bindings([obligation], MAC, bad)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        owners.required_tool_bindings([obligation], MAC, receipt)


@pytest.mark.parametrize("platform", [LINUX, MAC])
@pytest.mark.parametrize("failure", [None, "missing_gate", "interrupt", "tool_closure", "manifest_closure", "path_closure"])
def test_mocked_campaign_transfers_never_pass_or_mask_local_failures(tmp_path, monkeypatch, failure, platform):
    root = tmp_path / "source"
    root.mkdir()
    (root / "pyproject.toml").write_text("# mocked configuration\n")
    # Use parsed configuration directly: this is a runner model, not a TOML test.
    monkeypatch.setattr(run.tomllib, "loads", lambda _: {"tool": {"pytest": {"ini_options": {
        "addopts": '-n 6 --dist=loadgroup -m "not integration"'}}}})
    path = root / owners.MANIFEST
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest()))
    frozen, digest = owners.read_manifest(root)
    identity = {"sha": "a" * 40, "files": {}, "sparse_omissions": [],
                "ownership_manifest": frozen, "ownership_manifest_sha256": digest}
    context(monkeypatch)
    if platform == MAC:
        monkeypatch.setattr(owners.host_platform, "system", lambda: "Darwin")
        monkeypatch.setattr(owners.host_platform, "machine", lambda: "arm64")
    monkeypatch.setattr(run, "ROOT", root)
    monkeypatch.setattr(run, "identity", lambda: identity)
    monkeypatch.setattr(run, "modules", lambda _: [MODULE])
    # This authored one-module fixture has no real compiler-owner modules.
    # Keep the fixture's closed owner registry consistent with its mocked
    # inventory; the production exact-owner guards remain unchanged and
    # independently tested for missing/extra/deselected/wrong-width rows.
    monkeypatch.setattr(run, "CPP_REFERENCE_EXACT_OWNERS", ())
    tool_path = tmp_path / "tools.json"
    executable = tmp_path / "clang"
    executable.write_bytes(b"audited tool fixture")
    monkeypatch.setattr(owners.shutil, "which", lambda _: str(executable))
    tool_path.write_text(json.dumps({"clang": {"status": "AVAILABLE", "invocation": str(executable),
        "resolved": str(executable.resolve()), "sha256": hashlib.sha256(executable.read_bytes()).hexdigest()}}))
    monkeypatch.setenv("PCC_CI_TOOL_RECEIPT", str(tool_path))
    monkeypatch.delenv("PCC_RUSTC_INSTALL_RECEIPT", raising=False)
    checks = []
    def verify(_):
        checks.append(True)
        if failure == "tool_closure" and len(checks) == 2:
            raise ValueError("changed tool")
        return {"verified": []}
    monkeypatch.setattr(tools, "verify_tool_receipt", verify)
    rows = [row("linux", selected=platform == LINUX and failure != "missing_gate"),
            row("darwin", selected=platform == MAC and failure != "missing_gate")]
    monkeypatch.setattr(run, "summarize_collection", lambda *_: {
        "modules": [MODULE], "rows": rows, "selected_count": 1, "status": "COLLECTED_NOT_EXECUTED"})
    selections = []
    def guard(directory, command, env, original):
        if directory.name.startswith("batch"):
            selections.append(json.loads((directory / "selection.json").read_text()))
            if failure == "interrupt":
                raise KeyboardInterrupt("fixture")
            if failure == "manifest_closure":
                path.write_text(json.dumps(manifest()) + "\n")
            if failure == "path_closure":
                monkeypatch.setattr(owners.shutil, "which", lambda _: "/changed/clang")
        return 0
    monkeypatch.setattr(run, "run_guard", guard)
    def summarize(directory, expected, raw, workers=6):
        assert raw == rows  # Planner partition must not contaminate raw witnesses.
        return {"outcomes": [{"nodeid": node, "status": "PASS", "terminal_node": True} for node in expected],
                "pytest_exitstatus": 0, "pytest_testsfailed": 0, "session_events": [],
                "evidence_errors": [], "unattributed_reports": []}
    monkeypatch.setattr(run, "summarize_batch", summarize)
    out = tmp_path / "out"
    args = SimpleNamespace(domain="cpp", lane="reference", platform=platform, out=out)
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            run.run(args)
    else:
        assert run.run(args) == (0 if failure is None or (failure == "path_closure" and platform == LINUX) else 1)
    receipt = json.loads((out / "receipt.json").read_text())
    assert receipt["status"] == {None: "PLATFORM_COVERAGE_PENDING", "missing_gate": "INCOMPLETE_UNRUN",
                                  "interrupt": "INTERRUPTED", "tool_closure": "INFRASTRUCTURE_OR_RESOURCE_FAILURE",
                                  "manifest_closure": "INFRASTRUCTURE_OR_RESOURCE_FAILURE",
                                  "path_closure": "PLATFORM_COVERAGE_PENDING" if platform == LINUX else
                                  "INFRASTRUCTURE_OR_RESOURCE_FAILURE"}[failure]
    assert receipt["transfers"][0]["status"] == "TRANSFER_PENDING"
    nonlocal_name = "darwin" if platform == LINUX else "linux"
    assert all(row(nonlocal_name)["nodeid"] not in selected for selected in selections)
    assert len(checks) == 2


def test_rust_transfers_only_the_two_certified_darwin_executions():
    modules = ["tests/rust/test_rust_data_outlives_bounds.py", "tests/rust/test_rust_match_guards.py"]
    owned = "test_checked_program_runs_with_owned_compile_assemble_and_link"
    native_ids = [f"{module}::{owned}" for module in modules]
    registry = json.loads(run.REFERENCES.read_text())["functions"]
    manifest, _ = owners.read_manifest(ROOT)
    rows = []
    for module in modules:
        for func in ast.parse((ROOT / module).read_text()).body:
            if not isinstance(func, ast.FunctionDef) or not func.name.startswith("test_"):
                continue
            marks = {ast.unparse(mark.func): mark for mark in func.decorator_list if isinstance(mark, ast.Call)}
            if func.name != owned:
                assert "pytest.mark.pcc_source_group" not in marks
                if func.name != "test_program_runs_without_an_actual_rustc_check":
                    continue
            legacy = marks["pytest.mark.xdist_group"]
            assert not legacy.args and {kw.arg: ast.literal_eval(kw.value) for kw in legacy.keywords} == {
                "name": "rust-native-reference"}
            group = "rust-native-reference"
            if func.name == owned:
                override = marks["pytest.mark.pcc_source_group"]
                assert not override.args
                assert {kw.arg: ast.literal_eval(kw.value) for kw in override.keywords} == {
                    "legacy": group, "name": "rust-darwin-owned"}
                group = "rust-darwin-owned"
            assert "pytest.mark.pcc_gate" in marks
            assert classify(module, func.name, False, registry) == "ordinary"
            node = f"{module}::{func.name}"
            rows.append(dict(file=module, function=func.name, canonical_nodeid=node, nodeid=node,
                             lane="ordinary", groups=[group], gates=[{"unavailable": "Darwin" if func.name == owned else None}],
                             selected_by_repository=func.name != owned, reference_activity=registry.get(module, {}).get(func.name, "unknown")))
    original = copy.deepcopy(rows)
    assert [rule for rule in manifest["overrides"] if rule["domain"] == "rust"] == [
        dict(domain="rust", lane="ordinary", nodeid=node, platforms=[MAC], tools={MAC: ["rustc"]})
        for node in native_ids]
    assert owners.owner_modules(manifest, "rust", "ordinary", MAC) == modules
    linux = owners.partition(rows, manifest, "rust", "ordinary", LINUX)
    assert linux["local_nodeids"] == [f"{modules[1]}::test_program_runs_without_an_actual_rustc_check"]
    assert linux["transfers"] == [dict(domain="rust", lane="ordinary", nodeid=node, platform=MAC, tools=["rustc"])
                                  for node in native_ids]
    mac = owners.partition(rows, manifest, "rust", "ordinary", MAC, complete=False)
    assert mac["local_nodeids"] == native_ids
    unrun = [dict(item, status="UNRUN_PREREQUISITE") for item in rows
             if item["canonical_nodeid"] in mac["local_nodeids"] and not item["selected_by_repository"]]
    assert len(unrun) == 2
    assert run.campaign_status(dict(batches=[], unrun=unrun, lane_count=2, coverage=mac)) == "INCOMPLETE_UNRUN"
    with pytest.raises(ValueError, match="required owner tool unavailable: rustc"):
        owners.required_tool_bindings(mac["obligations"], MAC, {})
    assert rows == original
    for item in rows:
        item["groups"] = ["rust-native-reference"]
    with pytest.raises(ValueError, match="splits xdist group"):
        owners.partition(rows, manifest, "rust", "ordinary", LINUX)


def test_darwin_backend_execution_has_exact_host_ownership_not_skip():
    """Darwin executables require the actual Darwin assembler and ABI.
    Cross-target pure IR tests stay in the default Linux campaign.
    """
    actual, _ = owners.read_manifest(ROOT)
    files = ("tests/c/test_self_backend.py", "tests/c/test_self_backend_aarch64_callee_saved.py")
    nodes = []
    portable = []
    required_tools = {}
    for file in files:
        tree = ast.parse((ROOT / file).read_text())
        for function in tree.body:
            if not isinstance(function, ast.FunctionDef) or not function.name.startswith("test_"):
                continue
            calls = {node.func.id for node in ast.walk(function)
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
            native = bool(calls & {"_assemble_and_run", "_compile_native_helper", "_build_and_run"})
            native |= function.name in {
                "test_self_backend_small_zero_memset_preserves_every_byte_and_guards",
                "test_self_backend_aarch64_float_cycle_after_ready_copies_keeps_direct_records",
                "test_floating_point_functions_keep_the_callers_d8_to_d15",
            }
            name = file + "::" + function.name
            if not native:
                if "_link_object_and_run" in calls:
                    portable.append(name)
                continue
            gates = [mark for mark in function.decorator_list
                     if isinstance(mark, ast.Call) and ast.unparse(mark.func) == "pytest.mark.pcc_gate"]
            assert len(gates) == 1 and {kw.arg: ast.literal_eval(kw.value) for kw in gates[0].keywords} == {
                "platforms": ("darwin",), "machines": ("arm64",)}
            suffixes = [""]
            for mark in function.decorator_list:
                if isinstance(mark, ast.Call) and ast.unparse(mark.func) == "pytest.mark.parametrize":
                    suffixes = [f"[{value}]" for value in ast.literal_eval(mark.args[1])]
            nodes.extend(name + suffix for suffix in suffixes)
            compiles = bool(calls & {"_assemble_and_run", "_compile_native_helper", "_build_and_run"}) or any(
                isinstance(node, ast.List) and node.elts and ast.unparse(node.elts[0]) == "'cc'"
                for node in ast.walk(function))
            required_tools.update({name + suffix: ["cc"] if compiles else [] for suffix in suffixes})
    assert len(nodes) == 55 and len(portable) == 3
    expected = [{"domain": "shared", "lane": "ordinary", "nodeid": node,
                 "platforms": [MAC], "tools": {MAC: required_tools[node]}} for node in sorted(nodes)]
    rules = [r for r in actual["overrides"] if r["domain"] == "shared"
             and r["nodeid"].split("::")[0] in files]
    assert rules == expected
    rows = []
    for node in sorted(nodes + portable):
        file, function = node.split("::", 1)
        rows.append({**row(function.split("[", 1)[0], selected=node in portable, lane="ordinary"),
                     "file": file, "function": function.split("[", 1)[0],
                     "nodeid": node, "canonical_nodeid": node})
    # Restrict this model to the two tested files: the full campaign checks
    # all other exact manifest nodes as well.
    scoped = {**actual, "overrides": rules}
    linux = owners.partition(rows, scoped, "shared", "ordinary", LINUX)
    assert linux["local_nodeids"] == sorted(portable)
    assert [r["nodeid"] for r in linux["transfers"]] == sorted(nodes)
    for entry in rows:
        entry["selected_by_repository"] = True
    mac = owners.partition(rows, scoped, "shared", "ordinary", MAC, complete=False)
    assert mac["local_nodeids"] == sorted(nodes)
    assert owners.additional_campaigns(["shared"], scoped) == [
        dict(domain="shared", lane="ordinary", platform=MAC, runner="macos-15")]


def test_shared_darwin_modules_are_owned_by_macos_with_their_tools():
    """Tests gated on Darwin or its tools would stay unrun in the Linux lane."""
    actual, _ = owners.read_manifest(ROOT)
    other = {"tests/c/test_self_backend.py", "tests/c/test_self_backend_aarch64_callee_saved.py", HANDOFF_MODULE}
    rules = [rule for rule in actual["overrides"] if rule["domain"] == "shared" and rule["lane"] == "ordinary"
             and rule["nodeid"].split("::")[0] not in other]
    counts = {}
    for rule in rules:
        assert rule["platforms"] == [MAC]
        file, name = rule["nodeid"].split("::", 1)
        tree = ast.parse((ROOT / file).read_text())
        function, = [node for node in tree.body
                     if isinstance(node, ast.FunctionDef) and node.name == name.split("[")[0]]
        # The gate is on the test, or on the module for all of its tests. It is
        # written out there, or a constant of this or another test module.
        gates = [ast.unparse(mark) for mark in function.decorator_list] + [
            ast.unparse(node.value) for node in tree.body if isinstance(node, ast.Assign)
            and ast.unparse(node.targets[0]) == "pytestmark"]
        named = {ast.unparse(node.targets[0]) for node in tree.body
                 if isinstance(node, ast.Assign) and "pcc_gate" in ast.unparse(node.value)}
        named |= {alias.name for node in tree.body if isinstance(node, ast.ImportFrom)
                  and node.module.startswith("tests.") for alias in node.names if alias.name.startswith("NEEDS_")}
        assert any("pcc_gate" in gate or gate in named for gate in gates), rule["nodeid"]
        module = counts.setdefault(file.removeprefix("tests/").removesuffix(".py"), {})
        tools_of_test = tuple(rule["tools"][MAC])
        module[tools_of_test] = module.get(tools_of_test, 0) + 1
    assert counts == SHARED_DARWIN_MODULES
    # The macOS runner's receipt has cc and as; its ld does not report a
    # version, so a rule that names ld would stop the lane before collection.
    assert {name for rule in rules for name in rule["tools"][MAC]} == {"cc", "as"}
    campaign = dict(domain="shared", lane="ordinary", platform=MAC, runner="macos-15")
    assert campaign in owners.additional_campaigns(["shared"], actual)


# Tests that no source lane can run: the module, its gated test and its cases.
COMPLETE_PYTEST_TESTS = {
    ("cpp", "ordinary", "linux-aarch64"): (
        "tests/cpp/test_cpp_linux_arm64_varargs.py", "test_originals_execute_through_the_cli_on_linux_arm64", 15),
    ("shared", "integration", "linux-aarch64"): (
        "tests/python/test_linux_aarch64_transport_native.py",
        "test_linux_aarch64_transport_executes_tls_varargs_and_managed_reload", 1),
    ("shared", "integration", "windows-x86_64"): (
        "tests/python/test_windows_direct_scalar_call_args.py", "test_native_win64_home_space_and_rooted_callback", 1),
}


def test_complete_pytest_owns_only_the_tests_gated_to_its_platform():
    actual, _ = owners.read_manifest(ROOT)
    rules = [rule for rule in actual["overrides"] if set(rule["platforms"]) - set(owners.PLATFORMS)]
    found = {}
    for rule in rules:
        platform, = rule["platforms"]
        assert rule["tools"] == {platform: []}
        found.setdefault((rule["domain"], rule["lane"], platform), []).append(rule["nodeid"])
    assert found.keys() == COMPLETE_PYTEST_TESTS.keys()
    gates = {"linux-aarch64": ("aarch64", "linux"), "windows-x86_64": ("win32", "amd64")}
    for key, nodes in found.items():
        _, lane, platform = key
        module, name, count = COMPLETE_PYTEST_TESTS[key]
        assert len(nodes) == count and {node.split("[")[0] for node in nodes} == {module + "::" + name}
        text = (ROOT / module).read_text()
        function, = [node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef) and node.name == name]
        marks = " ".join(ast.unparse(mark) for mark in function.decorator_list)
        assert "pcc_gate" in marks and ("pytest.mark.integration" in marks) == (lane == "integration")
        constants = " ".join(ast.unparse(node) for node in ast.parse(text).body if isinstance(node, ast.Assign)
                             and ast.unparse(node.targets[0]) in marks)
        assert all(word in marks.lower() + constants.lower() for word in gates[platform])
    # No source job is planned for them, so none can report them.
    assert {row["platform"] for row in owners.additional_campaigns(sorted(owners.DOMAINS), actual)} == {MAC}


def complete_pytest_manifest(node, platform="linux-aarch64", **change):
    rule = {"domain": "cpp", "lane": "ordinary", "nodeid": node, "platforms": [platform], "tools": {platform: []}}
    return dict(schema=1, default_platform=LINUX, overrides=[dict(rule, **change)])


@pytest.mark.parametrize("platform", owners.COMPLETE_PYTEST_PLATFORMS)
def test_complete_pytest_owner_transfers_a_test_and_a_gap_without_owner_stays_unrun(platform):
    rows = [row("here"), row("foreign", selected=False), row("unowned", selected=False)]
    for entry in rows:
        entry["lane"] = "ordinary"
    here, foreign, unowned = (entry["canonical_nodeid"] for entry in rows)
    partition = owners.partition(rows, complete_pytest_manifest(foreign, platform), "cpp", "ordinary", LINUX)
    transfer = dict(domain="cpp", lane="ordinary", nodeid=foreign, platform=platform, tools=[])
    assert partition["transfers"] == [transfer] and partition["local_nodeids"] == sorted([here, unowned])
    # The receipt names the job that must run it and calls it pending, not passed.
    assert owners.transfer_records(partition["transfers"]) == [
        dict(transfer, status="TRANSFER_PENDING", owner="complete pytest on " + platform)]
    passed = [dict(returncode=0, pytest_exitstatus=0, pytest_testsfailed=0,
                   outcomes=[dict(nodeid=here, status="PASS")])]
    unrun = [entry for entry in rows if entry["canonical_nodeid"] in partition["local_nodeids"]
             and not entry["selected_by_repository"]]
    assert [entry["canonical_nodeid"] for entry in unrun] == [unowned]
    receipt = dict(batches=passed, unrun=unrun, lane_count=2, coverage=partition)
    assert run.campaign_status(receipt) == "INCOMPLETE_UNRUN"
    assert run.campaign_status(dict(receipt, unrun=[], lane_count=1)) == "PLATFORM_COVERAGE_PENDING"


def test_a_declared_unfinished_project_does_not_fail_its_source_job():
    from scripts.ci_pytest_coverage import NOT_RUN_IN_CI, UNFINISHED
    projects = [node for node, reason in NOT_RUN_IN_CI.items() if reason == UNFINISHED]
    assert projects
    passed = [dict(returncode=0, pytest_exitstatus=0, pytest_testsfailed=0, outcomes=[dict(nodeid="a", status="PASS")])]
    receipt = dict(batches=passed, unrun=[dict(nodeid=node) for node in projects], lane_count=2, coverage={})
    assert run.campaign_status(receipt) == "PASS"
    assert run.campaign_status(dict(receipt, unrun=[dict(nodeid="tests/other.py::test")])) == "INCOMPLETE_UNRUN"


def test_complete_pytest_owner_cannot_take_a_test_this_lane_runs():
    rows = [dict(row("here"), lane="ordinary")]
    with pytest.raises(ValueError, match="complete pytest owner of a test this lane can run"):
        owners.partition(rows, complete_pytest_manifest(rows[0]["canonical_nodeid"]), "cpp", "ordinary", LINUX)


@pytest.mark.parametrize("change,message", [
    ({"platforms": [LINUX, "linux-aarch64"], "tools": {LINUX: [], "linux-aarch64": []}}, "complete pytest owner"),
    ({"tools": {"linux-aarch64": ["cc"]}}, "complete pytest owner"),
    ({"lane": "reference"}, "complete pytest owner"),
    ({"platforms": ["windows-arm64"], "tools": {"windows-arm64": []}}, "ownership platform"),
])
def test_complete_pytest_owner_is_the_only_owner_and_names_no_tools(change, message):
    with pytest.raises(ValueError, match=message):
        owners.validate_manifest(complete_pytest_manifest(MODULE + "::test_a", **change))


def test_native_host_backend_builds_share_one_worker_without_changing_darwin_owner():
    """Each compiler subprocess must not create an independent cold build tree."""
    source = (ROOT / "tests/c/test_self_backend.py").read_text()
    grouped = 0
    for function in ast.parse(source).body:
        if not isinstance(function, ast.FunctionDef) or not function.name.startswith("test_"):
            continue
        marks = {ast.unparse(mark.func): mark for mark in function.decorator_list if isinstance(mark, ast.Call)}
        calls = {ast.unparse(node.func) for node in ast.walk(function) if isinstance(node, ast.Call)}
        native = bool(calls & {"_compile_units", "_compile_multi_units", "_link_object_and_run", "CEvaluator"})
        native |= any(call.endswith(".evaluate") or call.endswith(".emit_compiled_units") for call in calls)
        if native and "pytest.mark.pcc_gate" not in marks:
            mark = marks["pytest.mark.xdist_group"]
            assert {kw.arg: ast.literal_eval(kw.value) for kw in mark.keywords} == {
                "name": "self-backend-host-native"}
            grouped += 1
        else:
            assert "pytest.mark.xdist_group" not in marks or (
                {kw.arg: ast.literal_eval(kw.value) for kw in marks["pytest.mark.xdist_group"].keywords}
                != {"name": "self-backend-host-native"})
    assert grouped == 29


HANDOFF_MODULE = "tests/python/test_indexed_handoff_closed_world.py"
HANDOFF_NODE = HANDOFF_MODULE + "::test_handoff_provider_closed_world_aarch64"


def handoff_darwin_rows():
    """Real source node declarations; model Linux collection, not execution."""
    registry = json.loads(run.REFERENCES.read_text())["functions"]
    tree = ast.parse((ROOT / HANDOFF_MODULE).read_text())
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
    assert {function.name for function in functions} == {
        "test_handoff_owned_import_census_source_policy", "test_handoff_provider_closed_world_aarch64",
    }
    rows = []
    for function in functions:
        node = HANDOFF_MODULE + "::" + function.name
        marks = [mark for mark in function.decorator_list
                 if isinstance(mark, ast.Call) and ast.unparse(mark.func) == "pytest.mark.pcc_gate"]
        if node == HANDOFF_NODE:
            assert len(marks) == 1
            declaration = {kw.arg: list(ast.literal_eval(kw.value)) for kw in marks[0].keywords}
            assert declaration == {"platforms": ["darwin"], "machines": ["arm64"]}
            gates = [declaration]
        else:
            assert not marks
            gates = []
        rows.append(dict(file=HANDOFF_MODULE, function=function.name, nodeid=node,
                         canonical_nodeid=node, lane=classify(HANDOFF_MODULE, function.name, False, registry),
                         groups=[], gates=gates, selected_by_repository=node != HANDOFF_NODE,
                         reference_activity=registry.get(HANDOFF_MODULE, {}).get(function.name)
                         or "reference-classification-unknown; retained in original marker lane"))
    assert all(entry["lane"] == "ordinary" for entry in rows)
    return sorted(rows, key=lambda entry: entry["canonical_nodeid"])


def test_exact_handoff_source_owner_transfers_only_the_darwin_closure():
    actual, _ = owners.read_manifest(ROOT)
    rules = [rule for rule in actual["overrides"]
             if rule["nodeid"].split("::", 1)[0] == HANDOFF_MODULE]
    assert rules == [{"domain": "shared", "lane": "ordinary", "nodeid": HANDOFF_NODE,
                      "platforms": [MAC], "tools": {MAC: []}}]
    assert HANDOFF_MODULE in owners.owner_modules(actual, "shared", "ordinary", MAC)
    assert {"domain": "shared", "lane": "ordinary", "platform": MAC, "runner": "macos-15"} in owners.additional_campaigns(["shared"], actual)
    scoped = {**actual, "overrides": rules}
    rows = handoff_darwin_rows()
    frozen = copy.deepcopy(rows)
    linux = owners.partition(rows, scoped, "shared", "ordinary", LINUX)
    assert linux["local_nodeids"] == [HANDOFF_MODULE + "::test_handoff_owned_import_census_source_policy"]
    assert linux["transfers"] == [dict(domain="shared", lane="ordinary", nodeid=HANDOFF_NODE, platform=MAC, tools=[])]
    assert rows == frozen and not next(entry for entry in rows if entry["nodeid"] == HANDOFF_NODE)["selected_by_repository"]
    mac_rows = [dict(entry, selected_by_repository=True) for entry in rows]
    mac = owners.partition(mac_rows, scoped, "shared", "ordinary", MAC, complete=False)
    assert mac["local_nodeids"] == [HANDOFF_NODE]
    assert owners.additional_campaigns(["shared"], scoped) == [
        dict(domain="shared", lane="ordinary", platform=MAC, runner="macos-15")]
    from scripts.ci_validation_plan import requires_native_inputs
    assert requires_native_inputs("shared", "ordinary", platform=LINUX)
    assert not requires_native_inputs("shared", "ordinary", platform=MAC)


def test_packed_link_dual_owner_preserves_real_native_test_nodes():
    actual, _ = owners.read_manifest(ROOT)
    nodes = run.SHARED_MACOS_PACKED_LINK_NODES
    module, function = nodes[0].split("::")
    function = function.split("[")[0]
    assert nodes == tuple(module + "::" + function + "[" + route + "]" for route in ("pcc0", "pcc1"))
    source = ast.parse((ROOT / module).read_text())
    witness = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == function)
    assert [ast.unparse(mark) for mark in witness.decorator_list] == ["pytest.mark.integration"]
    integration = [rule for rule in actual["overrides"] if rule["domain"] == "shared" and rule["lane"] == "integration"]
    rules = [rule for rule in integration if rule["nodeid"] in nodes]
    assert rules == [{"domain": "shared", "lane": "integration", "nodeid": node,
                      "platforms": [LINUX, MAC], "tools": {LINUX: [], MAC: []}} for node in nodes]
    # The rest of the lane's macOS tests run the owned Mach-O linker itself or
    # read the pcc runtime archive.
    assert [rule for rule in integration if rule not in rules and MAC in rule["platforms"]] == [
        {"domain": "shared", "lane": "integration", "nodeid": node, "platforms": [MAC],
         "tools": {MAC: ["cc"] if "test_macho_archive" in node else []}}
        for node in sorted(run.SHARED_MACOS_INTEGRATION_NODES) if node not in nodes]
    scoped = dict(actual, overrides=rules)
    authored = [dict(row(function, lane="integration"), file=module, nodeid=node, canonical_nodeid=node,
                     reference_activity="internal") for node in nodes]
    sibling = module + "::test_other"
    authored.append(dict(row("test_other", lane="integration"), file=module, nodeid=sibling, canonical_nodeid=sibling))
    frozen = copy.deepcopy(authored)
    linux = owners.partition(authored, scoped, "shared", "integration", LINUX)
    mac = owners.partition(authored, scoped, "shared", "integration", MAC, complete=False)
    assert linux["local_nodeids"] == sorted([*nodes, sibling])
    assert mac["local_nodeids"] == sorted(nodes)
    assert authored == frozen
