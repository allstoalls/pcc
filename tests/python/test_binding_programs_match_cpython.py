"""Programs about binding, classes, generators, coroutines, buffers and compile() print what CPython prints."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline import compile_python


PROGRAMS = Path(__file__).resolve().parents[1] / "fixtures" / "native"


@pytest.mark.integration
@pytest.mark.parametrize("name", [
    "allocators_beside_builtin_bases",
    "assignment_targets",
    "async_comprehensions",
    "async_context_managers",
    "async_generators",
    "async_iteration",
    "attribute_store_hooks",
    "breakpoint_hook",
    "bytearray_members",
    "bound_method_members",
    "class_alias_shadowing",
    "class_bases_assignment",
    "class_bases_rules",
    "class_layout_descriptors",
    "class_receivers",
    "class_relations",
    "closure_context_managers",
    "collections_abc_checks",
    "collections_abc_mixins",
    "compile_modes",
    "coroutine_conditions_and_close",
    "coroutine_and_proxy_types",
    "dataclass_annotation_formats",
    "dataclass_fields_attribute",
    "dataclass_inherited_fields",
    "dataclass_init_annotations",
    "decorated_definitions",
    "definitions_in_module_blocks",
    "deleted_unpacked_names",
    "descriptor_accessors",
    "dataclass_parameters",
    "deprecated_definitions",
    "dict_subclass_attributes",
    "dict_subclass_order",
    "dir_of_objects",
    "evaluated_annotations",
    "evaluated_events",
    "evaluated_functions",
    "evaluated_generator_frames",
    "evaluated_generators",
    "evaluated_templates",
    "evaluated_traceback_reading",
    "evaluated_tracebacks",
    "evaluated_type_parameters",
    "evaluated_typing",
    "exception_printing",
    "exception_subclass_members",
    "frozendict_classes",
    "frozendict_objects",
    "generator_assigned_results",
    "generator_loop_ownership",
    "generator_saved_bindings",
    "generator_unbound_locals",
    "global_definitions",
    "instance_callback_results",
    "hash_members",
    "isinstance_builtin_classes",
    "isinstance_operands",
    "lambda_globals_and_yields",
    "lambda_none_results",
    "late_imports",
    "local_dataclass_hash_options",
    "refused_class_bases",
    "threading_names",
    "library_star_imports",
    "local_class_scopes",
    "local_class_values",
    "loop_else_in_generators",
    "match_abstract_collections",
    "match_patterns",
    "memoryview_objects",
    "metaclass_instance_checks",
    "module_renames_itself",
    "nested_generator_expressions",
    "nested_starred_unpacking",
    "new_returns_subclass",
    "none_special_members",
    "nested_unpacking",
    "percent_format_mappings",
    "replaced_class_bindings",
    "run_time_base_metaclasses",
    "run_time_class_layouts",
    "site_builtins",
    "slice_targets",
    "slot_read_in_try",
    "slots_outside_dict",
    "stop_iteration_in_context_managers",
    "stored_field_types",
    "stop_iteration_in_generators",
    "subscripted_class_bases",
    "super_as_value",
    "thread_conditions",
    "thread_local_objects",
    "thread_object_classes",
    "thread_objects",
    "traceback_frame_globals",
    "type_names_in_errors",
    "typing_module",
    "unhashable_classes",
    "unpacked_store_ownership",
    "yield_from_delegation",
    # CPython has no resource module on Windows.
    pytest.param("cpu_clocks_and_resource", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
    pytest.param("os_programs", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
    pytest.param("path_join_ownership", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
    "zlib_streams",
])
def test_program_matches_cpython(name, tmp_path, threaded_pcc_runtime_archive):
    source = PROGRAMS / (name + ".py")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    executable = tmp_path / name
    compile_python(str(source), str(executable), backend="self",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=120,
                         env=dict(os.environ, PATH="/nonexistent"))
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")
