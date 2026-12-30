"""Bounded premerge phases using the existing platform watchdogs and pytest."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Stage1 watchdog for every platform. Measured and projected completions
# (docs/status.md, 2026-10-14): Linux aarch64 ~2360 s; Linux x86_64
# ~2600 s on fast runners and ~4900 s on slow ones (1.8-1.9x per module);
# Windows x86_64 ~3850-4500 s; macOS arm64 ~4500-5000 s at the 1.3-1.7
# workers its memory admission allows. Stage1 now has an explicit two-hour
# allowance; this does not extend native canaries or later-stage compiles.
STAGE1_TIMEOUT_S = 7200
PLATFORM_COMPILE_TIMEOUT_S = 6000
# Prior-worker native gate: one compile of the fixture plus both policy
# cases on the single collector, under one watchdog. 400 s by the maintainer's
# decision (2026-10-20, was 300 s): pass first, then keep optimizing.
NATIVE_GATE_TIMEOUT_S = 400
# The 45-minute macOS job target. Recorded in the Stage1 receipt; not met
# while memory admission keeps the 3-core runner near one worker.
DARWIN_TARGET_WALL_S = 1800
DARWIN_TARGET_AVERAGE_WORKERS = 2
PROCESS_TEST = "tests/python/test_worker_size_prior_processes.py"
CLOSURE_TEST = "tests/integration/test_worker_size_prior_closed_world.py"
EXIT_TEST = "tests/python/test_owned_windows_exit.py"
WIN64_DIRECT_SCALAR_TEST = "tests/python/test_windows_direct_scalar_call_args.py"
WIN64_DIRECT_SCALAR_INPUTS = (
    WIN64_DIRECT_SCALAR_TEST, "pcc/backend/self_backend_win64_abi.py",
)
CONSUMED_UNSAFE_TEST = "tests/python/test_consumed_unsafe_dependency.py"
CONSUMED_UNSAFE_INPUTS = (
    CONSUMED_UNSAFE_TEST,
    "pcc/frontends/python/pipeline_dependency_closure.py",
    "pcc/frontends/python/pipeline_unsafe_imports.py",
    "pcc/frontends/python/unsafe_intrinsic_policy.py",
    "pcc/frontends/python/codegen/unsafe_lowering.py",
    "pcc/frontends/python/type_infer.py",
    "pcc/frontends/python/py_parse.py",
    "pcc/frontends/python/pipeline_import_scan.py",
    "pcc/unsafe/__init__.py",
    "scripts/bootstrap_platform.py",
    "tests/owned_ir_validation.py",
)
TAR_ATTRIBUTES_TEST = "tests/python/test_windows_tar_attributes.py"
TAR_STRICT_ORACLE_TEST = "tests/test_tar_attribute_strict_oracle.py"
IR_BUILDER_CALL9_TEST = "tests/test_ir_builder_call9.py"
TAR_ATTRIBUTES_INPUTS = (
    TAR_ATTRIBUTES_TEST, TAR_STRICT_ORACLE_TEST, "tests/tar_attribute_strict_oracle.py",
    "pcc/backend/pe_x86_64.py",
    "pcc/frontends/python/codegen/platform_machine_abis.py",
    "pcc/frontends/python/codegen/unsafe_lowering.py",
    "pcc/frontends/python/codegen/windows_platform.py",
    "pcc/frontends/python/pipeline_freestanding.py",
    "pcc/frontends/python/type_infer.py",
    "pcc/runtime/py/freestanding_windows.py", "pcc/stdlib/tarfile.py",
    "pcc/unsafe/__init__.py", "tests/python/owned_regression_support.py",
    "tests/python/process_timeout.py",
)
EXIT_INPUTS = (EXIT_TEST, "tests/c/test_owned_linux_c_exports.py",
               "tests/c/fixtures/owned_linux_c_exports/exit_lifecycle.c",
               "tests/c/fixtures/owned_linux_c_exports/immediate_bypass.c")
ARM_TRANSPORT_TEST = "tests/python/test_linux_aarch64_worker_transport.py"
ARM_TRANSPORT_NATIVE_TEST = "tests/python/test_linux_aarch64_transport_native.py"
ARM_TRANSPORT_INPUTS = (ARM_TRANSPORT_TEST, ARM_TRANSPORT_NATIVE_TEST)
ELF_FORMAT_TEST = "tests/python/test_elf_x86_64.py"
ELF_STAGING_TEST = "tests/python/test_owned_elf_staging.py"
ELF_OWNER_TEST = "tests/python/test_pipeline_self_backend_link_owner.py"
ELF_RELOCATION_CONTEXT_TEST = "tests/python/test_aarch64_relocation_error_context.py"
ARM_CALL_VENEERS_TEST = "tests/python/test_aarch64_elf_call_veneers.py"
ELF_PACKED_TEST = "tests/python/test_elf_packed_link_classification.py"
ELF_PACKED_SOURCE_TEST = "tests/test_elf_packed_classification_source_controls.py"
ELF_NEGATIVE_TEST = "tests/python/test_elf_negative_classification_summary.py"
ELF_NEGATIVE_SOURCE_TEST = "tests/test_elf_negative_classification_source_controls.py"
ELF_PROGRESS_TEST = "tests/python/test_elf_relocation_progress.py"
ELF_PROGRESS_SOURCE_TEST = "tests/test_elf_relocation_progress_source_controls.py"
ELF_APPLICATION_TEST = "tests/python/test_elf_packed_application.py"
ELF_APPLICATION_SOURCE_TEST = "tests/test_elf_packed_application_source_controls.py"
ELF_X86_CLASSIFICATION_TEST = "tests/python/test_elf_x86_packed_classification.py"
ELF_X86_APPLICATION_TEST = "tests/python/test_elf_x86_packed_application.py"
ELF_STAGED_CACHE_TEST = "tests/python/test_elf_staged_symbol_address_cache.py"
ELF_OWNER_NODE = ELF_OWNER_TEST + "::test_linux_pcc_link_route_uses_owned_elf_driver_and_internal_assembly"
ELF_INPUTS = (ELF_FORMAT_TEST, ELF_STAGING_TEST, ELF_OWNER_TEST,
              "pcc/backend/owned_elf_inputs.py", "pcc/backend/elf_x86_64.py",
              "pcc/backend/elf_aarch64_relocations.py", "tests/elf_validate_object_preimage.py",
              ELF_RELOCATION_CONTEXT_TEST, ARM_CALL_VENEERS_TEST,
              ELF_PACKED_TEST, ELF_PACKED_SOURCE_TEST, "tests/elf_link_image_preimage.py",
              "pcc/backend/owned_elf_link.py", "pcc/backend/indexed_phase_timing.py",
              ELF_NEGATIVE_TEST, ELF_NEGATIVE_SOURCE_TEST,
              "tests/elf_negative_classification_preimage.py",
              "scripts/pcc_record_inventory.py", ELF_PROGRESS_TEST, ELF_PROGRESS_SOURCE_TEST,
              "tests/elf_relocation_progress_preimage.py",
              ELF_APPLICATION_TEST, ELF_APPLICATION_SOURCE_TEST,
              "tests/elf_packed_application_preimage.py",
              ELF_X86_CLASSIFICATION_TEST, ELF_X86_APPLICATION_TEST, ELF_STAGED_CACHE_TEST,
              "tests/elf_x86_packed_classification_reference.py",
              "tests/elf_arm_branch_slot_reference.py",
              "tests/elf_x86_packed_application_reference.py")
REGALLOC_TEST = "tests/c/test_self_backend_aarch64_regalloc.py"
REGALLOC_FACTS_TEST = "tests/python/test_aarch64_regalloc_single_seed.py"
FACTS_STRUCTURE_TEST = "tests/python/test_aarch64_facts_structure.py"
FACTS_NATIVE_BOUNDARY_TEST = "tests/python/test_aarch64_facts_native_boundary.py"
HOME_SUMMARY_CI_TEST = "tests/python/test_aarch64_home_summary_ci.py"
SCALAR_PROJECTION_TEST = "tests/python/test_scalar_arena_projections.py"
MANAGED_SCRATCH_TEST = "tests/python/test_managed_scratch_retirement.py"
MANAGED_MEMORY_TEST = "tests/python/test_managed_scratch_host_memory.py"
MANAGED_PHI_TEST = "tests/python/test_managed_phi_liveness.py"
MANAGED_DIRTY_ROWS_TEST = "tests/python/test_managed_liveness_dirty_rows.py"
CALLEE_SAVED_TEST = "tests/c/test_self_backend_aarch64_callee_saved.py"
BRANCH_PARITY_TEST = "tests/python/test_aarch64_branch_layout_parity.py"
REGALLOC_INPUTS = (REGALLOC_TEST, CALLEE_SAVED_TEST, BRANCH_PARITY_TEST,
                  "tests/aarch64_regalloc_scan_reference.py",
                  "tests/aarch64_regalloc_facts_reference.py", REGALLOC_FACTS_TEST,
                  FACTS_STRUCTURE_TEST, FACTS_NATIVE_BOUNDARY_TEST, HOME_SUMMARY_CI_TEST,
                  SCALAR_PROJECTION_TEST, "tests/scalar_arena_projection_reference.json",
                  "tests/scalar_arena_projection_ci_reference.py",
                  "tests/python/test_precise_stackmap_abi.py",
                  "tests/python/test_unsafe_syscall6.py",
                  MANAGED_SCRATCH_TEST, MANAGED_MEMORY_TEST, MANAGED_PHI_TEST,
                  "tests/managed_scratch_retirement_reference.json",
                  MANAGED_DIRTY_ROWS_TEST,
                  "tests/managed_liveness_dirty_rows_reference.json",
                  "tests/managed_liveness_dirty_rows_reference.py",
                  "tests/managed_liveness_dirty_rows_ci_reference.py")
REGALLOC_MODES = ("default", "function", "local")
REGALLOC_SHAPES = ("safe", "call", "loop", "empty", "syscall", "inline-error",
                  "madd", "reload", "vararg", "invalid-low", "invalid-high")
REGALLOC_HOST_NODES = (
    *(REGALLOC_TEST + "::test_aarch64_regalloc_reuses_function_facts_without_changing_state["
      + calls + "-" + mode + "-" + shape + "]"
      for calls in ("0", "1") for mode in REGALLOC_MODES for shape in REGALLOC_SHAPES),
    *(REGALLOC_TEST + "::test_aarch64_regalloc_scan_reuse_preserves_syscall_failure[" + mode + "]"
      for mode in REGALLOC_MODES),
    *(CALLEE_SAVED_TEST + "::test_scan_reuse_preserves_callee_saved_assembly_and_frames[" + mode + "]"
      for mode in REGALLOC_MODES),
    *(BRANCH_PARITY_TEST + "::test_regalloc_scan_reuse_preserves_assembly_native_sections_and_stackmaps["
      + mode + "-" + shape + "]" for mode in REGALLOC_MODES for shape in ("branches", "root-reloads")),
    CALLEE_SAVED_TEST + "::test_callee_saved_registers_are_saved_and_restored_on_every_exit",
    CALLEE_SAVED_TEST + "::test_mode_off_emits_no_callee_saved_registers",
    *(MANAGED_PHI_TEST + "::test_phi_liveness_matches_set_oracle_without_repeated_fixpoint_scans["
      + selection + "-" + loop + "-" + fanin + "]"
      for selection in ("all", "alternating", "none")
      for loop in ("False", "True") for fanin in ("2", "9", "65")),
    BRANCH_PARITY_TEST + "::test_no_suffix_parts_are_not_sliced_or_extended_twice",
)
REGALLOC_NATIVE_NODES = tuple(
    REGALLOC_TEST + "::test_aarch64_call_result_executes_through_indexed_emission[" + mode + "]"
    for mode in REGALLOC_MODES
)
X87_PREFIX_TEST = "tests/python/test_x86_64_x87_table_prefix.py"
X87_ENCODING_TEST = "tests/python/test_x86_64_x87_table_encoding.py"
X87_NATIVE_TEST = "tests/python/test_x86_64_x87_table_native.py"
X87_INPUTS = (X87_PREFIX_TEST, X87_ENCODING_TEST, X87_NATIVE_TEST,
              "tests/x86_64_x87_reference.py", "tests/x86_64_x87_source.py",
              "tests/x86_64_operand_whitespace.py",
              "pcc/backend/x86_64_encode.py", "pcc/backend/x86_64_asm_driver.py",
              "tests/python/owned_regression_support.py")
ASSEMBLY_PROFILE_TEST = "tests/python/test_host_assembly_profile.py"
ASSEMBLY_PROFILE_INPUTS = (ASSEMBLY_PROFILE_TEST, "scripts/host_assembly_profile.py")
RSS_READER_TEST = "tests/python/test_worker_resource_reader.py"
RSS_PUBLICATION_TEST = "tests/python/test_worker_resource_publication.py"
RSS_PUBLISHER_TEST = "tests/python/test_worker_resource_publisher.py"
RSS_NATIVE_TEST = "tests/python/test_worker_resource_native_windows.py"
RSS_FILESYSTEM_TEST = "tests/python/test_worker_resource_windows_filesystem.py"
RSS_READER_INPUTS = (RSS_READER_TEST, RSS_PUBLICATION_TEST, RSS_PUBLISHER_TEST,
                     RSS_NATIVE_TEST, RSS_FILESYSTEM_TEST,
                     "pcc/frontends/python/worker_resource_plan.py",
                     "pcc/frontends/python/worker_resource_host_windows.py",
                     "pcc/runtime/py/freestanding_windows_rss.py",
                     "pcc/runtime/py/freestanding_windows_directory.py",
                     "pcc/frontends/python/pipeline_import_scan.py")
STACKMAP_BUDGET_TEST = 'tests/python/test_compact_stackmap_processing_budget.py'
STACKMAP_HOST_BUDGET_TEST = 'tests/python/test_stackmap_host_budget.py'
PE_IMAGE_STACKMAP_PARTITION_TEST = 'tests/python/test_pe_image_stackmap_partition.py'
PE_IMAGE_STACKMAP_PARTITION_INPUTS = (
    PE_IMAGE_STACKMAP_PARTITION_TEST,
    'pcc/backend/pe_x86_64.py',
    'pcc/backend/pe_host_budget.py',
    'pcc/backend/coff_x86_64.py',
    'pcc/backend/precise_stackmap.py',
)
MACHO_HOST_RELOCATIONS_TEST = 'tests/python/test_macho_host_relocations.py'
MACHO_ARCHIVE_SYMBOL_STATE_TEST = 'tests/python/test_macho_archive_symbol_state.py'
MACHO_SECTION_PLACEMENT_TEST = 'tests/python/test_macho_section_placement.py'
MACHO_ARCHIVE_FRAMING_TEST = 'tests/python/test_macho_archive_framing.py'
MACHO_WINDOWED_PREPARE_TEST = 'tests/python/test_macho_windowed_prepare.py'
MACHO_WINDOWED_PARITY_TEST = 'tests/python/test_macho_windowed_parity.py'
MACHO_SECTION_TARGET_INDEX_TEST = 'tests/python/test_macho_section_target_index.py'
MACHO_ARCHIVE_RETIREMENT_TEST = 'tests/python/test_macho_archive_retirement.py'
STACKMAP_BUDGET_INPUTS = (
    'tests/python/test_compact_stackmap_processing_budget.py',
    'tests/python/test_stackmap_host_budget.py',
    'tests/python/test_macho_host_relocations.py',
    'tests/python/test_macho_archive_symbol_state.py',
    'tests/python/test_macho_section_placement.py',
    'tests/python/test_macho_archive_framing.py',
    'tests/python/test_macho_windowed_prepare.py',
    'tests/python/test_macho_windowed_parity.py',
    'tests/python/test_macho_section_target_index.py',
    'tests/python/test_macho_archive_retirement.py',
    'pcc/backend/precise_stackmap.py',
    'pcc/backend/macho_link.py',
    'pcc/backend/macho_exec.py',
    'pcc/backend/native_object.py',
    'pcc/backend/macho_obj.py',
    'pcc/backend/macho_archive.py',
    'pcc/frontends/python/pipeline_self_backend_link.py',
    'pcc/backend/stackmap_host_budget.py',
    'pcc/backend/macho_host_relocations.py',
    'pcc/backend/macho_host_prepare.py',
    'pcc/backend/macho_spec.py',
    'pcc/backend/macho_parallel.py',
    'pcc/frontends/python/pipeline_dependency_closure.py',
)
PARSE_BUFFER_TEST = 'tests/python/test_x86_64_parse_buffer_publication.py'
PARSE_BUFFER_OBJECT_TEST = 'tests/python/test_x86_64_parse_buffer_objects.py'
PARSE_BUFFER_INPUTS = (
    'tests/python/test_x86_64_parse_buffer_publication.py',
    'tests/python/test_x86_64_parse_buffer_objects.py',
    'tests/python/test_x86_64_assembler_lifetime.py',
    'tests/python/test_x86_64_numeric_data_batching.py',
    'tests/python/data/x86_64_parse_buffer_before_81776.py.txt',
    'tests/python/data/x86_64_asm_driver_two_pass.py.txt',
    'pcc/backend/x86_64_asm_driver.py',
)
TREE_RECOVERY_TEST = 'tests/python/test_worker_current_rss.py'
TREE_RECOVERY_NATIVE_NODE = ("tests/python/test_worker_guard_cadence.py"
                             "::test_tree_recovery_envelope_in_compiled_worker[pcc0]")
TREE_RECOVERY_GUARD_TEST = 'tests/python/test_worker_tree_recovery_guard.py'
TREE_RECOVERY_INPUTS = (
    'tests/python/test_worker_current_rss.py',
    'tests/python/test_worker_tree_recovery_guard.py',
    'tests/python/test_process_tree_sample_tool.py',
    'tests/python/test_worker_guard_cadence.py',
    'pcc/frontends/python/worker_resource_plan.py',
    'pcc/frontends/python/worker_process_pool.py',
    'pcc/frontends/python/worker_resource_host_recovery.py',
    'scripts/run_process_tree_sample.py',
    'scripts/run_pcc_stage1_build.py',
)
TWO_ROOT_CLEANUP_TESTS = (
    "tests/python/test_owned_cleanup_helpers.py",
    "tests/python/test_owned_cleanup_helper_ir.py",
    "tests/python/test_slot_call_cleanup_reuse.py",
    "tests/python/test_slot_call_exception_cleanup.py",
)
TWO_ROOT_CLEANUP_INPUTS = (
    *TWO_ROOT_CLEANUP_TESTS,
    "pcc/frontends/python/codegen/call_object_lowering.py",
    "pcc/frontends/python/codegen/runtime_abi.py",
    "pcc/runtime/py/py_cleanup_runtime.py",
    "pcc/runtime/include/py_runtime.h",
    "tests/python/test_foreign_address_leases.py",
    "tests/python/test_slot_call_lexical_roots.py",
    "tests/python/test_shared_call_binding.py",
    "tests/owned_ir_validation.py",
    "tests/python/owned_regression_support.py",
    "tests/python/process_timeout.py",
    "tests/python/two_root_lifecycle_support.py",
    "tests/python/two_root_cleanup_slots.ll.in",
    "tests/python/test_two_root_lifecycle_support.py",
)
RUNTIME_ABI_CHUNK_TEST = "tests/python/test_runtime_abi_chunking.py"
STAGE1_INPUT_INVENTORY_TEST = "tests/test_ci_stage1_input_inventory.py"
GC_MARK_COLOR_ATOMIC_TEST = "tests/python/test_gc_mark_color_atomic.py"
TUPLE_OWNED_ROOT_HOST_TESTS = (
    "tests/python/test_tuple_owned_root_factory.py",
    "tests/python/test_fixed_tuple_literal.py",
    "tests/python/test_fixed_call_argument_tuple.py",
    "tests/python/test_dict_materialization_owners.py",
    "tests/python/test_slot_call_operand_roots.py",
)
AARCH64_STACKMAP_RETIREMENT_HOST_TESTS = (
    "tests/python/test_aarch64_stackmap_emission_retirement.py",
    "tests/python/test_aarch64_stackmap_plan_ownership.py",
)
HOST_CONTRACT_DATA_INPUTS = (
    "scripts/regen_l1_codegen_static_methods.py",
    "tests/python/test_native_float_callback_movement.py",
    "scripts/ci_native_find_protocol.py",
    "tests/python/test_set_call_slot_roots.py",
)
HOST_FILES = ("tests/python/test_worker_size_priors.py", PROCESS_TEST,
              "tests/test_ci_worker_size_prior_gate.py", CLOSURE_TEST,
              "tests/python/test_worker_guard_cadence.py",
              "tests/c/test_self_backend_function_body_lines.py",
              "tests/python/test_compiled_default_pass_tier.py",
              "tests/python/test_owned_mem2reg_frontiers.py",
              "tests/c/test_self_backend_text_index.py",
              "tests/c/test_self_backend_type_parser.py",
              "tests/python/test_host_indexed_process_split.py",
              "tests/python/test_dynamic_handoff_slots.py",
              "tests/python/test_indexed_phase_timing.py",
              "tests/python/test_x86_64_windows_packed_stackmaps.py",
              X87_PREFIX_TEST, X87_ENCODING_TEST, ASSEMBLY_PROFILE_TEST, REGALLOC_FACTS_TEST,
              RSS_READER_TEST, RSS_PUBLICATION_TEST, SCALAR_PROJECTION_TEST, RSS_PUBLISHER_TEST,
              ELF_RELOCATION_CONTEXT_TEST, STACKMAP_BUDGET_TEST, STACKMAP_HOST_BUDGET_TEST,
              PARSE_BUFFER_TEST, PARSE_BUFFER_OBJECT_TEST, ARM_CALL_VENEERS_TEST,
              TREE_RECOVERY_TEST, TREE_RECOVERY_GUARD_TEST,
              TAR_ATTRIBUTES_TEST, TAR_STRICT_ORACLE_TEST,
              MANAGED_SCRATCH_TEST, MANAGED_MEMORY_TEST,
              ELF_PACKED_TEST, ELF_PACKED_SOURCE_TEST,
              ELF_NEGATIVE_TEST, ELF_NEGATIVE_SOURCE_TEST,
              ELF_PROGRESS_TEST, ELF_PROGRESS_SOURCE_TEST,
              ELF_APPLICATION_TEST, ELF_APPLICATION_SOURCE_TEST,
              MANAGED_DIRTY_ROWS_TEST, FACTS_STRUCTURE_TEST, FACTS_NATIVE_BOUNDARY_TEST,
              HOME_SUMMARY_CI_TEST, MACHO_HOST_RELOCATIONS_TEST,
              MACHO_ARCHIVE_SYMBOL_STATE_TEST, MACHO_SECTION_PLACEMENT_TEST,
              MACHO_ARCHIVE_FRAMING_TEST, MACHO_WINDOWED_PREPARE_TEST,
              MACHO_WINDOWED_PARITY_TEST, PE_IMAGE_STACKMAP_PARTITION_TEST,
              *TWO_ROOT_CLEANUP_TESTS, RUNTIME_ABI_CHUNK_TEST, STAGE1_INPUT_INVENTORY_TEST,
              MACHO_SECTION_TARGET_INDEX_TEST, WIN64_DIRECT_SCALAR_TEST, CONSUMED_UNSAFE_TEST,
              IR_BUILDER_CALL9_TEST, MACHO_ARCHIVE_RETIREMENT_TEST, GC_MARK_COLOR_ATOMIC_TEST,
              *TUPLE_OWNED_ROOT_HOST_TESTS, *AARCH64_STACKMAP_RETIREMENT_HOST_TESTS,
              'tests/python/test_worker_estimate_ratio_fold.py',
              'tests/python/test_root_leave_identity_ledger.py',
              'tests/python/test_float_callback_movement_protocol.py',
              'tests/python/test_shared_pinned_return_cleanup.py',
              'tests/python/test_macho_coarse_link_timing.py',
              'tests/python/test_macho_sign_phase_timing.py',
              'tests/python/test_dyn_find_dispatch.py',
              'tests/python/test_find_runtime_slot_adapters.py',
              'tests/python/test_bound_find_protocol.py',
              'tests/python/test_str_method_slot_models.py',
              'tests/test_ci_native_find_protocol.py',
              'tests/python/test_str_len_protocol.py',
              'tests/python/test_worker_observation_scope.py',
              'tests/python/test_lambda_rejection_diagnostics.py',
              'tests/python/test_lambda_scaffold_capture_owner.py')
# The least number of default-marker tests in each HOST_FILES entry. A file that
# collects fewer has lost tests and fails the gate. New tests need no edit here.
# This is the only copy. The tests read it and derive the total from it.
# Run 50565650650: all six Linux arm64 and six Windows x64 witnesses add
# the copy, acquire, callback and release cases for grown find operands.
# All six Linux arm64 and six Darwin arm64 witnesses agree on 117 strict
# tar registry checks. Retain the platform-specific UNRUN accounting.
# Single-collector migration replaces 117 retired relocation tests with one
# live Stage1 input inventory regression. Historical counts below predate it.
# Source-matched 87b58370 AArch64 CI collected all 3957: 3956 passed and
# the existing text-index platform-inapplicable node remained explicit UNRUN.
# 6e7304e adds 11 scalar projection controls (89 -> 100); 4e01251 adds
# five worker deadline cases (84 -> 89). No prior node or path is removed.
# 45844665220 x86-64: all six worker witnesses agree on worker priors
# 106 -> 115, RSS reader 24 -> 26, and one-collector tuple roots 14 -> 11.
# 45915165347: all 24 collection witnesses agree on indexed phase timing
# 447 -> 454 (+7 x86 progress controls) and owned cleanup helper IR
# 18 -> 24 (three-roots replaced by six-roots +6 eligible controls).
# 46209715174: four-platform preflight AST census found worker priors
# expanded from 115 to 133 nodes by backend-v3 model controls (+18).
# CI #708: all six raw witnesses agree on indexed phase timing 454 -> 458.
# Keep the per-file floors, six-worker witnesses and all report checks.
# Reconcile source hashes and node identities before updating this receipt;
# collection is not execution evidence and UNRUN is never counted as PASS.
# CI #53 on all three runners collected 349 worker-gate tests: a6bd2caee
# retired the preload-delta producer and its single module-only test.
HOST_COUNTS = (
    164, 3, 351, 0, 10, 29, 28, 7, 25, 49, 19, 21, 458, 17,
    4, 5, 61, 68, 26, 13, 100, 76, 16, 136, 19, 117, 23, 55,
    92, 12, 32, 122, 34, 1, 17, 1, 8, 1, 9, 1, 8, 1,
    116, 43, 10, 1, 38, 44, 41, 46, 41, 32, 25, 43, 24, 7,
    44, 8, 1, 11, 153, 233, 9, 15, 3, 11, 30, 9, 76, 55,
    35, 29, 36, 36, 5, 41, 11, 23, 28, 69, 7, 92, 20, 2,
    13, 33, 30,
)
PHASES = ("preflight", "stage1", "pcc1")


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


_RELEASE_LEVELS = {"a": "alpha", "b": "beta", "rc": "candidate"}


def python_version_pin(text):
    """sys.version_info named by .python-version ("3.15.0", "3.15.0rc1")."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?", text.strip())
    if match is None:
        raise ValueError(".python-version must name one CPython release: " + text.strip())
    major, minor, micro, level, serial = match.groups()
    if level is None:
        return (int(major), int(minor), int(micro), "final", 0)
    return (int(major), int(minor), int(micro), _RELEASE_LEVELS[level], int(serial))


def source_identity():
    from scripts.bootstrap_platform import source_identity as identity
    value = identity()
    # Every platform runs the one interpreter .python-version names.
    expected_python = python_version_pin((ROOT / ".python-version").read_text())
    assert tuple(sys.version_info) == expected_python, "use the .python-version interpreter"
    import pytest
    import xdist
    assert (pytest.__version__, xdist.__version__) == ("9.0.3", "3.8.0"), "use the frozen development lock"
    value["test_versions"] = {"pytest": pytest.__version__, "xdist": xdist.__version__}
    value["test_inputs"] = {name: sha(ROOT / name) for name in (*HOST_FILES, *EXIT_INPUTS, *ARM_TRANSPORT_INPUTS, *REGALLOC_INPUTS, *ELF_INPUTS, *X87_INPUTS, *ASSEMBLY_PROFILE_INPUTS, *RSS_READER_INPUTS, *STACKMAP_BUDGET_INPUTS, *PARSE_BUFFER_INPUTS, *TREE_RECOVERY_INPUTS, *TAR_ATTRIBUTES_INPUTS,
                           *PE_IMAGE_STACKMAP_PARTITION_INPUTS, *TWO_ROOT_CLEANUP_INPUTS,
                           *WIN64_DIRECT_SCALAR_INPUTS,
                           *CONSUMED_UNSAFE_INPUTS, *HOST_CONTRACT_DATA_INPUTS,
                           "tests/strict_exception_oracle.py", "tests/fixtures/strict_stackmap_catch.ll",
                           "tests/owned_ir_validation.py",
                           "tests/python/codegen_body_model.py",
                           "tests/fixtures/native/worker_size_priors.py", "conftest.py", "scripts/ci_windows_test_temp.py")}
    value["python"] = {"executable": sys.executable, "sha256": sha(sys.executable),
                       "version": sys.version}
    return value


def environment():
    assert not os.environ.get("PYTEST_ADDOPTS"), "default pytest configuration must be unmodified"
    assert os.environ.get("PCC_PYTEST_AUTO_CLEAN", "0").lower() in ("", "0", "false", "off"), "qualification cannot delete source outputs automatically"
    assert os.environ.get("PCC_WITH_THREADS", "1") in ("", "1"), "every runtime is threaded"
    assert os.environ.get("PCC_REFCOUNT_KIND", "atomic") in ("", "atomic")
    assert not os.environ.get("PCC_TEST_COMPILER"), "use the explicit pcc0/pcc1 fixture parameter"
    assert not os.environ.get("PCC_BOOTSTRAP_EXTERNAL_MEMORY_GUARD"), "bootstrap owns its Stage1 guard"
    assert not os.environ.get("PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES"), "explicit cap overrides the required automatic Mac budget"
    value = dict(os.environ)
    if sys.platform == "darwin":
        assert not value.get("UV_PROJECT_ENVIRONMENT"), "use the ordinary project environment"
        assert sha(ROOT / ".venv/bin/python") == sha(sys.executable)
        value.update(UV_PYTHON=sys.executable, UV_NO_SYNC="1")
    value.update(PCC_NO_AUTO_PCC1="1", PCC_TEST_COMPILER_STRICT="1",
                 PCC_PYTEST_AUTO_CLEAN="0", PCC_WITH_THREADS="1", PCC_REFCOUNT_KIND="atomic",
                 PCC_PY_FRONTEND_IR_CACHE="0", PCC_SELF_BACKEND_OBJECT_CACHE="0",
                 PCC_RUNTIME_CC="pcc", PCC_RUNTIME_HIGH="py", PCC_RUNTIME_BUILD="owned",
                 PCC_SELF_LINK="pcc", PCC_SELF_OBJ="pcc", PCC_IR_TO_OBJ_EMITTER="pcc",
                 PCC_PYTHON_IR_PASSES="off")
    value.pop("PCC_GC_BACKEND", None)
    return value


def guarded(command, directory, timeout, env):
    """One existing guard owns the tree and performance lock for this command."""
    directory.mkdir(parents=True, exist_ok=False)
    save(directory / "command.json", {"argv": command, "timeout": timeout})
    if sys.platform == "win32":
        from scripts.file_lock import exclusive_file_lock, performance_lock_path
        from scripts.platform_process_watchdog import run
        child_env = dict(env, PCC_WORKER_TREE_BUDGET_BYTES="17179869184")
        with exclusive_file_lock(performance_lock_path(ROOT), blocking=False):
            result = run(command, cwd=ROOT, env=child_env, log_path=directory / "target.stdout",
                         timeout=timeout, rss_limit=17179869184)
        assert result["command"] == list(command) and 0 <= result["peak_tree_rss"] <= 17179869184
        # The existing watchdog returns only after exit 0 and finally wait();
        # it exposes no independent post-cleanup PID inventory. Keep that limit.
        save(directory / "result.json", {"guard": "platform_process_watchdog.run",
             "return_contract": "normal return after child exit 0 and finally wait",
             "requested_rss_limit": 17179869184, "requested_timeout": timeout, **result})
    else:
        options = (["--auto-tree-rss-ceiling-bytes", "4294967296", "--min-tree-rss-bytes", "2147483648",
                    "--darwin-preflight-reserve-bytes", "536870912"] if sys.platform == "darwin"
                   else ["--max-tree-rss-bytes", "17179869184"])
        argv = [sys.executable, str(ROOT / "scripts/run_process_tree_sample.py"),
                "--result", str(directory / "result.json"), "--samples", str(directory / "samples.tsv"),
                "--stdout", str(directory / "target.stdout"), "--stderr", str(directory / "target.stderr"),
                "--cwd", str(ROOT), "--timeout", str(timeout), *options, "--", *command]
        subprocess.run(argv, cwd=ROOT, env=env, check=True)
        verify_posix_guard(json.loads((directory / "result.json").read_text()), timeout)


def verify_posix_guard(result, timeout):
    assert result["status"] == "COMPLETE" and result["returncode"] == 0
    assert result["timeout_s"] == timeout
    cap = result["max_tree_rss_bytes"]
    if sys.platform == "darwin":
        assert 2147483648 <= cap <= 4294967296
        assert result["darwin_preflight_reserve_bytes"] == 536870912
    else:
        assert cap == 17179869184
    assert 0 <= result["peak_tree_rss_bytes"] <= cap
    assert not result.get("post_exit_cleanup_pids"), "worker exited before its descendants"
    # terminal_processes is the last live sample, not a post-cleanup inventory.
    return {"max_tree_rss_bytes": cap, "peak_tree_rss_bytes": result["peak_tree_rss_bytes"],
            "timeout_s": timeout, "status": result["status"], "returncode": result["returncode"]}


def pytest_command(directory, nodes, integration=False, *, collection_witness=False):
    # In particular, never clear addopts or override -n/--dist.
    command = [sys.executable, "-m", "pytest", "-x", "-vv", "--tb=short",
               "-p", "scripts.pytest_live_report", "--pcc-live-report", str(directory / "live.jsonl"),
               "--junitxml", str(directory / "junit.xml"), "--basetemp", str(directory / "tests")]
    if collection_witness:
        command.append("--pcc-live-collection-witness")
    return command + (["-m", "integration"] if integration else []) + list(nodes)


def _verify_collection_witnesses(rows, start, nodes):
    """Account for platform-inapplicable nodes, never missing prerequisites."""
    assert start["collection_witness"] is True
    assert start["workers"] == 6 and start["dist"] == "loadgroup"
    assert start["markexpr"] == "not integration"
    assert not any(start[name] for name in (
        "keyword", "ignore", "ignore_glob", "deselect", "lf", "stepwise",
        "stepwise_skip", "pyargs", "noconftest", "confcutdir",
    )), "default inventory cannot be filtered"
    assert not any(row["event"] in {"worker_crash", "internalerror", "interrupt", "collection"}
                   for row in rows)
    events = [row for row in rows if row["event"] == "collection_witness"]
    assert len(events) == 6 and {row["worker"] for row in events} == {"gw" + str(i) for i in range(6)}
    assert rows[-1]["event"] == "finish", "all worker witnesses must precede controller finish"
    witness = events[0]["witness"]
    assert isinstance(witness, dict) and all(row["witness"] == witness for row in events)
    assert witness["version"] == 1 and witness["marker"] == "not integration" and not witness["keyword"]
    assert witness["platform"] == start["platform"] and witness["machine"] == start["machine"]
    assert witness["selected"] == nodes
    raw = witness["rows"]
    assert len({row["canonical_nodeid"] for row in raw}) == len(raw)
    assert len({row["nodeid"] for row in raw}) == len(raw)
    assert all(type(row["selected"]) is bool and type(row["integration"]) is bool for row in raw)
    assert {row["nodeid"] for row in raw if row["selected"]} == set(nodes)
    universe, unrun = [], []
    for row in raw:
        canonical = row["canonical_nodeid"]
        assert row["nodeid"] == canonical or row["nodeid"].startswith(canonical + "@")
        if row["integration"]:
            assert not row["selected"], "integration nodes cannot enter the ordinary inventory"
            continue
        universe.append(canonical)
        if row["selected"]:
            continue
        gates = row["gates"]
        assert gates, (canonical, "unexplained deselection")
        blocked = False
        for marker in gates:
            conditions = marker["kwargs"]
            # Every marker must be exclusively declarative. A platform false
            # must not conceal env/dep/unavailable, an opaque callable, extra
            # positional arguments or an unknown prerequisite in any marker.
            assert not marker["args"] and conditions and set(conditions) <= {"platforms", "machines"}, canonical
            for name, allowed in conditions.items():
                assert isinstance(allowed, list) and allowed
                assert all(isinstance(value, str) and value for value in allowed)
                actual = witness["platform" if name == "platforms" else "machine"]
                blocked |= actual not in allowed
        assert blocked, (canonical, "applicable platform node disappeared")
        unrun.append({"nodeid": canonical, "status": "UNRUN", "reason": "platform-inapplicable",
                      "gates": gates, "platform": witness["platform"], "machine": witness["machine"]})
    assert len(universe) == len(nodes) + len(unrun)
    return universe, unrun


def verify_pytest(directory, expected, file_counts=None, *, collection_witness=False):
    rows = [json.loads(line) for line in (directory / "live.jsonl").read_text().splitlines()]
    starts = [r for r in rows if r["event"] == "start"]
    assert len(starts) == 1 and not starts[0]["collect_only"] and not starts[0]["override_ini"]
    collections = [r["nodeids"] for r in rows if r["event"] == "collected"]
    assert len(collections) == 1 and len(set(collections[0])) == len(collections[0])
    nodes = collections[0]
    inventory, unrun = (_verify_collection_witnesses(rows, starts[0], nodes)
                        if collection_witness else (nodes, []))
    if file_counts is None:
        assert inventory == list(expected), (inventory, expected)
    else:
        assert len(expected) == len(file_counts)
        actual = dict.fromkeys(expected, 0)
        for node in inventory:
            path = node.split("::", 1)[0]
            assert path in actual, "collected outside the expected files: " + node
            actual[path] += 1
        wrong = ["%s: expected at least %d, collected %d" % (path, count, actual[path])
                 for path, count in zip(expected, file_counts) if actual[path] < count]
        assert not wrong, "tests are missing: " + "; ".join(wrong)
    reports = [r for r in rows if r["event"] == "report"]
    assert len(reports) == 3 * len(nodes)
    # Preserve report order within each node, including worker interleavings.
    # Ordinary pytest nodeids are exact strings: index them once instead of
    # scanning all 3N reports for each of the N collected nodes. Keep the
    # historical equality path for atypical JSON values in malformed receipts.
    by_node = None
    if all(type(node) is str for node in nodes) and all(type(r["nodeid"]) is str for r in reports):
        by_node = {}
        for report in reports:
            by_node.setdefault(report["nodeid"], []).append(report)
    for node in nodes:
        actual = ([r for r in reports if r["nodeid"] == node]
                  if by_node is None else by_node.get(node, []))
        assert [r["when"] for r in actual] == ["setup", "call", "teardown"]
        assert all(r["outcome"] == "passed" and "wasxfail" not in r for r in actual)
    finish = [r for r in rows if r["event"] == "finish"]
    assert len(finish) == 1 and finish[0]["exitstatus"] == 0
    assert finish[0]["testsfailed"] == 0 and finish[0]["testscollected"] == len(nodes)
    lines = (directory / "target.stdout").read_text().splitlines()
    assert "created: 6/6 workers" in lines
    assert "scheduling tests via LoadGroupScheduling" in lines
    noun = "item" if len(nodes) == 1 else "items"
    assert "6 workers [" + str(len(nodes)) + " " + noun + "]" in lines
    if collection_witness:
        save(directory / "collection-accounting.json", {
            "universe_count": len(inventory), "selected_passed_count": len(nodes),
            "platform_unrun": unrun, "worker_witnesses": 6,
        })
    return nodes


def run_pytest(out, name, nodes, env, *, integration=False, counts=None, timeout=300):
    directory = out / name
    if name == "default-xdist":
        assert not integration and nodes == HOST_FILES and counts == HOST_COUNTS
        command = pytest_command(directory, nodes, collection_witness=True)
        if sys.platform == "win32":
            from scripts.ci_windows_test_temp import TEMP_ENV, owner
            if TEMP_ENV in env:
                raise ValueError("refuse inherited Windows fixture owner")
            with owner(directory, "prior", command) as actual:
                guarded(actual, directory, timeout, env)
        else:
            guarded(command, directory, timeout, env)
        return verify_pytest(directory, nodes, counts, collection_witness=True)
    guarded(pytest_command(directory, nodes, integration), directory, timeout, env)
    return verify_pytest(directory, nodes, counts)


def runtime_identity(archive):
    from tests.runtime_fixture_provenance import _verified_test_runtime_archive
    checked, manifest = _verified_test_runtime_archive(archive)
    assert checked == archive.resolve()
    return {"path": str(checked), "target": manifest["target_triple"],
            "config": dict(manifest["members"][0]["runtime_build_config"]),
            "hashes": {suffix: sha(str(checked) + suffix)
                       for suffix in ("", ".provenance.json", ".capi_syms")}}


def native_gate(out, owner, env):
    node = PROCESS_TEST + "::test_size_prior_native_processes_single_collector[" + owner + "]"
    name = "native-" + owner
    # The small changed-shape program shares the existing pcc0 invocation and
    # watchdog. Give it selection priority; the unchanged xdist scheduler may
    # still run both nodes concurrently and -x may stop in-flight work.
    # Native-pcc1 scope stays the original worker control.
    nodes = ([X87_NATIVE_TEST + "::test_x87_tables_native_five_gc[pcc0]", node]
             if owner == "pcc0" else [node])
    run_pytest(out, name, nodes, env, integration=True, timeout=NATIVE_GATE_TIMEOUT_S)
    files = list((out / name).rglob("native-worker-size-priors.json"))
    assert len(files) == 1
    receipt = json.loads(files[0].read_text())
    assert receipt["status"] == "PASS" and receipt["compiler_parameter"] == owner
    assert receipt["source_sha256"] == sha(ROOT / "tests/fixtures/native/worker_size_priors.py")
    assert receipt["runtime_archive_sha256"] == sha(env["PCC_RUNTIME_ARCHIVE"])
    from scripts.verify_nolibpython import linked_libraries
    binary = files[0].parent / ("prior-worker.exe" if sys.platform == "win32" else "prior-worker.out")
    assert sha(binary) == receipt["binary_sha256"]
    verify_native_prior_executions(receipt["executions"], binary)
    assert not any("python" in name.lower() or "llvm" in name.lower()
                   for name in linked_libraries(binary.read_bytes()))
    # Large literal compilation needs the already-verified native runtime,
    # not the ordinary collection/host preflight's 300 s shared watchdog.
    # Keep the original prior-worker execution and budget independent.
    abi_node = RUNTIME_ABI_CHUNK_TEST + "::test_large_abi_signature_literals_compile_and_preserve_values[" + owner + "]"
    run_pytest(out, "abi-literal-" + owner, [abi_node], env,
               integration=True, timeout=NATIVE_GATE_TIMEOUT_S)
    return receipt["binary_sha256"]


def verify_native_prior_executions(executions, binary):
    assert [row["case"] for row in executions] == ["width", "growth"], (
        "expected one width run and one growth run"
    )
    for row, expected_attempts in zip(executions, (3, 4), strict=True):
        case = row["case"]
        assert type(row["requested_collector"]) is int and row["requested_collector"] == 0
        collectors = row["observed_child_collectors"]
        assert len(collectors) == expected_attempts and all(
            type(collector) is int and collector == 0 for collector in collectors
        ), "child collector witness mismatch"
        pids = row["child_pids"]
        assert len(pids) == len(set(pids)) == expected_attempts
        assert all(type(pid) is int and pid > 0 for pid in pids)
        assert row["command"] == [str(binary), case, str(binary.parent / ("gc0-" + case))]
        assert row["status"] == "PASS" and row["native_execution"] is True
        assert (row["returncode"], row["stdout"], row["stderr"]) == (
            0, "WORKER_SIZE_PRIOR_OK " + case + "\n", "",
        )


def admission_metrics(text, compile_wall, *, dedicated=False):
    """Reduce original coordinator events; worker time is never added to wall."""
    assert compile_wall > 0
    active, cancelled, exports, units, completed = {}, set(), {}, {}, set()
    area, exclusive_intervals, seen, events = 0.0, [], set(), []
    counts = {"start": 0, "calibrate": 0, "cancel": 0, "retire": 0, "exclusive": 0}
    owner = None
    mappings = {}
    record_count = 0
    for line in text.splitlines():
        if dedicated:
            assert line.startswith("pcc frontend admission ") and line not in seen, "foreign or duplicate dedicated admission row"
        if not line.startswith("pcc frontend admission ") or line in seen:
            continue
        seen.add(line)
        row = {}
        for key, value in re.findall(r'(\w+)=(.*?)(?= \w+=|$)', line):
            if dedicated:
                assert key not in row, "duplicate dedicated admission field"
            try:
                row[key] = value if dedicated and key == "class_sha256" else ast.literal_eval(value)
            except (ValueError, SyntaxError):
                row[key] = value
        if dedicated:
            assert set(row) == {"event", "task", "pid", "phase", "indices", "modules",
                                "module_count", "mapping_offset", "reservation_bytes",
                                "available_bytes", "peak_bytes", "monotonic_s",
                                "input_count", "inputs", "class_sha256", "cohort", "owner_pid", "record_seq"}
            assert type(row["record_seq"]) is int and row["record_seq"] == record_count, "missing or reordered dedicated admission record"
            record_count += 1
            assert type(row["owner_pid"]) is int and row["owner_pid"] > 0
            if owner is None:
                owner = row["owner_pid"]
            assert row["owner_pid"] == owner, "mixed dedicated admission owners"
            assert type(row["task"]) is int and row["task"] >= 0
            assert type(row["pid"]) is int and row["pid"] > 0
            assert type(row["phase"]) is str and row["phase"]
            assert type(row["indices"]) is list and all(type(i) is int and i >= 0 for i in row["indices"])
            assert type(row["modules"]) is list and all(type(m) is str for m in row["modules"])
            assert type(row["inputs"]) is list
            assert type(row["input_count"]) is int and row["input_count"] >= len(row["inputs"])
            assert type(row["module_count"]) is int and row["module_count"] >= 0
            assert type(row["mapping_offset"]) is int and row["mapping_offset"] >= 0
            assert re.fullmatch(r"[0-9a-f]{64}", row["class_sha256"])
            assert type(row["monotonic_s"]) in (int, float) and 0 <= row["monotonic_s"] < float("inf")
        offset = row.get("mapping_offset", 0)
        if offset:
            assert events, "orphan mapping continuation"
            first = events[-1]
            repeated = set(row) - {"indices", "modules", "mapping_offset", "monotonic_s", "record_seq"}
            assert all(row[key] == first[key] for key in repeated), "mismatched mapping continuation"
            assert offset == max(len(first["indices"]), len(first.get("modules", []))), "missing or duplicated mapping page"
            first["indices"].extend(row["indices"])
            if "modules" in row:
                first["modules"].extend(row["modules"])
        else:
            events.append(row)
    for row in events:
        if "module_count" in row:
            assert len(row["modules"]) == row["module_count"]
            assert len(row["indices"]) == row["module_count"]
        event, stamp = row["event"], row["monotonic_s"]
        key, task = (row["phase"], row["task"], row["pid"]), (row["phase"], row["task"])
        indices = tuple(row["indices"])
        if dedicated:
            mapping = (indices, tuple(row["modules"]), row["input_count"], tuple(row["inputs"]),
                       row["class_sha256"], row["cohort"])
            if event in ("start", "calibrate"):
                assert key not in mappings
                mappings[key] = mapping
            else:
                assert key in mappings and mappings[key] == mapping, "missing or mismatched dedicated admission start"
                if event in ("retire", "cancel", "failed", "unverified-retire"):
                    del mappings[key]
        if event in counts:
            counts[event] += 1
        if event in ("start", "calibrate"):
            assert key not in active
            active[key] = (stamp, stamp if event == "calibrate" or task in cancelled else None)
            if row["phase"] == "export":
                assert len(row["inputs"]) == 6
                exports[indices] = row["inputs"][0]
            if row["phase"] in ("codegen", "indexed-frontend"):
                assert len(row["inputs"]) == 6
                units[indices] = row["inputs"][0]
        elif event == "exclusive":
            start, exclusive = active[key]
            assert exclusive is None
            active[key] = (start, stamp)
        elif event in ("retire", "cancel", "failed", "unverified-retire"):
            start, exclusive = active.pop(key)
            assert stamp >= start
            area += stamp - start
            if exclusive is not None:
                exclusive_intervals.append((exclusive, stamp))
            if event == "cancel":
                cancelled.add(task)
            elif event == "retire" and row["phase"] in ("codegen", "indexed-backend"):
                completed.update(indices)
        else:
            raise AssertionError("unknown admission event: " + str(event))
    assert exports and units, "missing actual source/admission evidence"
    total_bytes = sum(exports.values())
    completed_bytes = sum(size for indices, size in units.items() if set(indices) <= completed)
    exclusive_wall, end = 0.0, -1.0
    for start, stop in sorted(exclusive_intervals):
        exclusive_wall += max(0.0, stop - max(start, end))
        end = max(end, stop)
    return {"compile_wall_s": compile_wall, "worker_seconds": area,
            "average_workers": area / compile_wall,
            "exclusive_wall_s": exclusive_wall, "events": counts,
            "source_bytes_total": total_bytes, "source_bytes_complete": completed_bytes,
            "source_byte_fraction": completed_bytes / total_bytes,
            "completed_modules": len(completed),
            "planned_modules": len({index for indices in exports for index in indices}),
            "open_attempts": len(active),
            "scope": "original event durations; incomplete attempts excluded from area until terminal; no CPU inference"}



def replay_indexed_priors(text, width=6, *, adaptive_only=False):
    """Screen completed real host split traces, not a wall/RSS qualification.

    This counterfactual freezes each measured duration and peak, the median
    observed worker-space allowance, and the slot/dependency contract. It
    excludes guard polling, launch overhead, contention changes and retries.
    It only replays when every recorded padded peak fits its candidate prior:
    otherwise completed/live growth would change the decisions being modeled.
    """
    import heapq
    import statistics
    from pcc.frontends.python import worker_resource_plan as policy

    if type(width) is not int or not 1 <= width <= 6:
        raise ValueError("indexed replay width must be one through six")
    starts, completed = {}, {}
    phase_classes = {}
    phases = ("indexed-frontend", "indexed-backend")
    prior_models = (
        ("host-indexed-frontend-v1", "host-indexed-backend-v3"),
        ("host-indexed-frontend-v2", "host-indexed-backend-v4"),
    )
    for line in text.splitlines():
        if not line.startswith("pcc frontend admission "):
            continue
        row = {}
        for key, value in re.findall(r'(\w+)=(.*?)(?= \w+=|$)', line):
            if key in row:
                raise ValueError("duplicate admission replay field")
            try:
                row[key] = value if key == "class_sha256" else ast.literal_eval(value)
            except (ValueError, SyntaxError):
                row[key] = value
        phase = row.get("phase")
        if phase not in phases:
            continue
        task, pid, event = row["task"], row["pid"], row["event"]
        indices, modules, inputs = row["indices"], row["modules"], row["inputs"]
        stamp = row["monotonic_s"]
        if (type(task) is not int or task < 0 or type(pid) is not int or pid <= 0
                or type(stamp) not in (int, float) or not 0 <= stamp < float("inf")
                or row["mapping_offset"] != 0 or row["module_count"] != 1
                or type(indices) is not list or type(modules) is not list or type(inputs) is not list
                or not re.fullmatch(r"[0-9a-f]{64}", row["class_sha256"])
                or len(indices) != 1 or type(indices[0]) is not int or indices[0] < 0
                or len(modules) != 1 or type(modules[0]) is not str
                or row["input_count"] != len(inputs)
                or len(inputs) != (6 if phase == phases[0] else 47)
                or any(type(value) is not int or value < 0 for value in inputs)):
            raise ValueError("invalid singleton indexed replay event")
        identity = (pid, phase, indices[0], modules[0], tuple(inputs), row["class_sha256"])
        if phase_classes.setdefault(phase, row["class_sha256"]) != row["class_sha256"]:
            raise ValueError("mixed indexed replay execution classes")
        if event in ("start", "calibrate"):
            available = row["available_bytes"]
            if task in starts or task in completed or type(available) is not int or available <= 0:
                raise ValueError("duplicate or invalid indexed replay start")
            starts[task] = (identity, stamp, available)
        elif event == "exclusive":
            if task not in starts or starts[task][0] != identity:
                raise ValueError("unmatched indexed replay exclusive event")
        elif event == "retire":
            if task not in starts:
                raise ValueError("unmatched indexed replay retirement")
            original, start, available = starts.pop(task)
            peak = row["peak_bytes"]
            if original != identity or stamp <= start or type(peak) is not int or peak <= 0:
                raise ValueError("invalid indexed replay completion")
            completed[task] = (identity, start, stamp, available, peak)
        else:
            raise ValueError("indexed replay requires uncancelled completed attempts")
    count = len(completed)
    if (starts or count == 0 or count % 2
            or set(completed) != set(range(count))):
        raise ValueError("incomplete indexed replay inventory")
    modules = set()
    for task in range(0, count, 2):
        frontend, backend = completed[task], completed[task + 1]
        if (frontend[0][1] != phases[0] or backend[0][1] != phases[1]
                or frontend[0][2:4] != backend[0][2:4]
                or frontend[2] > backend[1] or frontend[0][2] in modules):
            raise ValueError("indexed replay dependency inventory differs")
        modules.add(frontend[0][2])
    if modules != set(range(count // 2)):
        raise ValueError("indexed replay module inventory is incomplete")
    cap = int(statistics.median(row[3] for row in completed.values()))
    actual_span = max(row[2] for row in completed.values()) - min(
        row[1] for row in completed.values())

    def simulate(models, adaptive=False):
        demand, peaks, durations = [], [], []
        low, shapes, classes = [], [], []
        for task in range(count):
            identity, start, end, _available, peak = completed[task]
            model = models[task % 2]
            # These versions use only sealed shape fields; the packed-size
            # positivity check is a witness, not a fitted v1 bytes input.
            entry = {"startup_prior_model": model, "inputs": list(identity[4]),
                     "input_ready": True, "prior_input_bytes": 1}
            reservation = policy.task_startup_prior_bytes(entry)
            if reservation < policy.peak_reservation(peak):
                raise ValueError("indexed replay prior does not cover observed peak: " + identity[3])
            demand.append(reservation)
            peaks.append(peak)
            durations.append(end - start)
            low.append(policy.indexed_adaptive_prior_bytes(model, entry["inputs"]) if adaptive else 0)
            shapes.append(entry["inputs"])
            classes.append(identity[1])  # inventory enforces one class per phase
        cover_count = [0] * count
        bad_classes = set()
        lowered = 0
        padded_misses = 0
        pending = list(range(count))
        active, slots, retired = [], set(), set()
        now = 0.0
        calibrations, max_sum_peaks = 0, 0
        occupancy = {}
        while pending or active:
            while pending and len(active) < width and not any(item[3] for item in active):
                ready = [task for task in pending
                         if ((task % 2 == 1 and task - 1 in retired)
                             or (task % 2 == 0 and len(slots) < width))]
                def current_demand(task):
                    if (adaptive and low[task] > 0 and cover_count[task] >= 2
                            and classes[task] not in bad_classes):
                        return min(demand[task], low[task])
                    return demand[task]
                ready.sort(key=lambda task: (-current_demand(task), task))
                if not ready:
                    break
                exclusive = current_demand(ready[0]) > cap
                if exclusive:
                    if active:
                        break
                    task = ready[0]
                    calibrations += 1
                else:
                    free = cap - sum(item[2] for item in active)
                    task = next((task for task in ready if current_demand(task) <= free), -1)
                    if task < 0:
                        break
                if task % 2 == 0:
                    slots.add(task)
                pending.remove(task)
                reservation = current_demand(task)
                if reservation < demand[task]:
                    lowered += 1
                    if reservation < policy.peak_reservation(peaks[task]):
                        padded_misses += 1
                heapq.heappush(active, (now + durations[task], task, reservation, exclusive))
                max_sum_peaks = max(max_sum_peaks, sum(peaks[item[1]] for item in active))
            if not active:
                raise ValueError("indexed replay cannot make progress")
            end = active[0][0]
            occupancy[len(active)] = occupancy.get(len(active), 0.0) + end - now
            now = end
            while active and active[0][0] <= now:
                _end, task, _reservation, _exclusive = heapq.heappop(active)
                retired.add(task)
                if adaptive and low[task]:
                    if policy.peak_reservation(peaks[task]) > low[task]:
                        bad_classes.add(classes[task])
                    elif classes[task] not in bad_classes:
                        for later in pending:
                            if (classes[later] == classes[task] and cover_count[later] < 2
                                    and policy.input_envelope_covers(shapes[task], shapes[later])):
                                cover_count[later] += 1
                if task % 2:
                    slots.remove(task - 1)
        if max_sum_peaks > cap:
            raise ValueError("indexed replay worker-peak sum exceeds worker space")
        return {"models": list(models), "replayed_s": now,
                "exclusive_calibrations": calibrations,
                "max_sum_observed_worker_peaks": max_sum_peaks,
                "width_seconds": occupancy,
                "lowered_admissions": lowered,
                "lowered_padded_misses": padded_misses,
                "disabled_adaptive_classes": sorted(bad_classes)}

    result = {"schema": "pcc.indexed-prior-replay.v1", "complete_modules": count // 2,
              "log_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
              "actual_observed_span_s": actual_span, "assumed_worker_space_bytes": cap,
              "width": width,
              "scope": "counterfactual using frozen completed durations/peaks; not measured A/B or tree RSS"}
    # Old FEv2 had a held-out miss (#682). Preserve its original failing
    # validation; explicit adaptive-only replay must not pretend it passed.
    if not adaptive_only:
        result.update(baseline=simulate(prior_models[0]), candidate=simulate(prior_models[1]))
    result["adaptive_candidate"] = simulate((prior_models[0][0], prior_models[1][1]), adaptive=True)
    return result


def observe_adaptive_admissions(text):
    """Actual lower reservations in a checked original dedicated log.

    Caller must first run the existing complete dedicated-log validator.
    This experiment receipt never substitutes a simulation for wall/RSS,
    changes admission, or treats a missing witness as a speed qualification.
    """
    from pcc.frontends.python import worker_resource_plan as policy

    models = {"indexed-frontend": "host-indexed-frontend-v1",
              "indexed-backend": "host-indexed-backend-v4"}
    classes, active, done, records, bad = {}, {}, set(), {}, set()
    revoked = False
    lowered = dict.fromkeys(models, 0)
    misses = dict.fromkeys(models, 0)
    attempts = dict.fromkeys(models, 0)
    for line in text.splitlines():
        row = {}
        for key, value in re.findall(r'(\w+)=(.*?)(?= \w+=|$)', line):
            try:
                row[key] = value if key == "class_sha256" else ast.literal_eval(value)
            except (ValueError, SyntaxError):
                row[key] = value
        phase = row.get("phase")
        if phase not in models:
            continue
        assert row["mapping_offset"] == 0 and row["module_count"] == 1
        assert row["input_count"] == len(row["inputs"])
        assert all(type(value) is int and value >= 0 for value in row["inputs"])
        cls = (phase, row["class_sha256"])
        assert classes.setdefault(phase, cls) == cls
        event, identity = row["event"], (phase, row["task"], row["pid"])
        task = {"startup_prior_model": models[phase], "inputs": row["inputs"],
                "input_ready": True, "prior_input_bytes": 1}
        low = policy.indexed_adaptive_prior_bytes(models[phase], row["inputs"])
        raw = policy.task_startup_prior_bytes(task)
        assert low > 0 and raw > 0
        if event in ("start", "calibrate"):
            attempts[phase] += 1
            assert identity not in active
            is_lowered = row["reservation_bytes"] < raw
            if is_lowered:
                assert not revoked and cls not in bad
                assert row["reservation_bytes"] == low
                assert sum(policy.input_envelope_covers(shape, row["inputs"])
                           for shape in records.get(cls, [])) >= 2
                lowered[phase] += 1
            active[identity] = is_lowered
        elif event in ("retire", "cancel", "failed", "unverified-retire"):
            assert identity in active
            is_lowered = active.pop(identity)
            if event != "retire":
                revoked = True
                continue
            assert (phase, row["task"]) not in done and row["peak_bytes"] > 0
            done.add((phase, row["task"]))
            padded_peak = policy.peak_reservation(row["peak_bytes"])
            if padded_peak > low:
                bad.add(cls)
                if is_lowered:
                    misses[phase] += 1
            elif not revoked and cls not in bad:
                records.setdefault(cls, []).append(row["inputs"])
        else:
            assert event == "exclusive" and identity in active
    assert not active and all(attempts.values())
    return {"scope": "actual original indexed worker admission and successful-completion witnesses",
            "attempts": attempts, "lowered_admissions": lowered,
            "lowered_padded_misses": misses,
            "disabled_classes": sorted(phase for phase, _sha in bad),
            "revoked": revoked,
            "qualified_reservation_evidence": bool(sum(lowered.values())) and not any(misses.values()) and not revoked}



def read_stage1_admission(path, compile_wall):
    """Read the fresh Stage1 controller's own complete lines, never stderr."""
    assert path.is_file() and not path.is_symlink(), "missing dedicated Stage1 admission log"
    raw = path.read_bytes()
    assert raw and raw.endswith(b"\n") and b"\r" not in raw, "truncated dedicated Stage1 admission log"
    text = raw.decode("utf-8")
    metrics = admission_metrics(text, compile_wall, dedicated=True)
    first = text.splitlines()[0]
    owner_pid = int(first.rsplit(" owner_pid=", 1)[1].split(" record_seq=", 1)[0])
    return {"metrics": metrics,
            "evidence": {"path": str(path), "size_bytes": len(raw),
                         "sha256": hashlib.sha256(raw).hexdigest(), "owner_pid": owner_pid}}


def prepare_runtime(out, archive, env):
    """Build once per independent job, then verify the complete provenance."""
    build_env = dict(env)
    build_env.pop("PCC_TEST_NO_NATIVE_PROVISIONING", None)
    build_env.pop("PCC_RUNTIME_ARCHIVE", None)
    guarded([sys.executable, "-m", "pcc.frontends.python.owned_runtime_build", "--output", str(archive)],
            out / "runtime-build", 1200, build_env)
    return runtime_identity(archive)



_MAC_PRIOR_REQUEST = "PCC_MAC_STAGE1_PRIOR_V4_REQUESTED"
_MAC_PRIOR_EFFECTIVE = "PCC_HOST_INDEXED_PRIOR_V4"


def _consume_mac_prior_request(env, phase, platform_name, machine):
    requested = env.pop(_MAC_PRIOR_REQUEST, None)
    mac_stage1 = phase == "stage1" and platform_name == "darwin" and machine.lower() == "arm64"
    # No model flag from an ambient environment may impersonate a requested
    # ordinary Mac experiment. Other platforms' default environments are
    # unchanged; a leaked explicit request is rejected before running them.
    if mac_stage1 and _MAC_PRIOR_EFFECTIVE in env:
        raise ValueError("ambient Mac Stage1 prior selector is not an explicit request")
    if requested is None:
        return False
    if not mac_stage1 or requested not in ("0", "1", "backend-only", "adaptive"):
        raise ValueError("Mac Stage1 prior request requires Darwin arm64 stage1 and 0, 1, backend-only or adaptive")
    return requested if requested != "0" else False


def _observe_mac_prior_guard(destination, requested_mode):
    if requested_mode not in ("1", "backend-only", "adaptive"):
        raise ValueError("invalid observed Mac Stage1 prior mode")
    originals = list(destination.glob("stage1.process.*/result.json"))
    if len(originals) != 1:
        return {"guard_selector_status": "unavailable"}
    guard_path = originals[0]
    guard = json.loads(guard_path.read_text())
    actual = guard.get("environment", {}) if type(guard) is dict else {}
    observed = (type(actual) is dict and actual.get(_MAC_PRIOR_EFFECTIVE) == requested_mode
                and actual.get("PCC_HOST_INDEXED_PROCESS_SPLIT") == "1"
                and actual.get("PCC_DIRECT_INDEXED_KERNEL_CAPTURE") == "1"
                and actual.get("PCC_DIRECT_INDEXED_KERNEL_EMIT") == "1"
                and _MAC_PRIOR_REQUEST not in actual)
    return {"guard_selector_status": "observed" if observed else "mismatch",
            "guard_sha256": sha(guard_path)}

def run(out, phase, *, strict_closure_timeout=300, full_chain=False):
    assert phase in PHASES
    assert strict_closure_timeout > 0
    assert ((sys.platform == "darwin" and platform.machine().lower() == "arm64")
            or (sys.platform.startswith("linux") and platform.machine().lower() in ("x86_64", "aarch64", "arm64"))
            or (sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64")))
    out = out.resolve()
    if phase in ("preflight", "stage1"):
        assert not out.exists(), phase + " requires a fresh output root"
    receipt_path = out / (phase + ".json")
    assert not receipt_path.exists(), "refuse stale phase receipt"
    source = source_identity()
    env = environment()
    mac_prior_requested = _consume_mac_prior_request(env, phase, sys.platform, platform.machine())
    env.pop("PCC_BOOTSTRAP_STAGE1_ADMISSION_LOG", None)
    env.pop("PCC_WORKER_ADMISSION_LOG", None)
    archive = out / "runtime/libpy_runtime_pcc_py.a"
    receipt = {"status": "RUNNING", "phase": phase, "source": source}
    if mac_prior_requested:
        receipt["mac_stage1_prior_experiment"] = {
            "requested": True, "configured": False, "mode": mac_prior_requested,
            "models": ["host-indexed-frontend-v1" if mac_prior_requested in ("backend-only", "adaptive")
                       else "host-indexed-frontend-v2", "host-indexed-backend-v4"],
            "guard_selector_status": "unavailable",
            "scope": "configuration receipt only; no performance qualification",
        }
    save(receipt_path, receipt)
    try:
        if phase == "preflight":
            run_pytest(out, "default-xdist", HOST_FILES, env, counts=HOST_COUNTS)
            receipt["runtime"] = prepare_runtime(out, archive, env)
            env.update(PCC_RUNTIME_ARCHIVE=str(archive), PCC_TEST_NO_NATIVE_PROVISIONING="1")
            run_pytest(out, "tree-recovery-native", [TREE_RECOVERY_NATIVE_NODE], env, integration=True)
            if sys.platform == "darwin":
                # Each exact node retains the six-worker default and the 300s
                # tree watchdog. Owned executable probes also have 10s bounds.
                run_pytest(out, "aarch64-regalloc-host", REGALLOC_HOST_NODES, env)
                run_pytest(out, "aarch64-regalloc-native", REGALLOC_NATIVE_NODES, env)
            if sys.platform == "win32":
                run_pytest(out, "windows-exit-host", [EXIT_TEST], env, counts=(9,))
                run_pytest(out, "windows-exit-native", [EXIT_TEST, TAR_ATTRIBUTES_TEST],
                           env, integration=True, counts=(6, 2))
            elif sys.platform.startswith("linux") and platform.machine().lower() in ("aarch64", "arm64"):
                run_pytest(out, "linux-arm-transport-host", [ARM_TRANSPORT_TEST], env, counts=(19,))
                run_pytest(out, "linux-arm-transport-routes", [ARM_TRANSPORT_TEST], env, integration=True, counts=(8,))
                run_pytest(out, "linux-arm-transport-native", [ARM_TRANSPORT_NATIVE_TEST
                           + "::test_linux_aarch64_transport_executes_tls_varargs_and_managed_reload"],
                           env, integration=True)
            if sys.platform.startswith("linux"):
                run_pytest(out, "linux-elf-format", [ELF_FORMAT_TEST], env, counts=(75,))
                # Match the staging test's actual pcc_gate predicate exactly.
                # ARM deselects two x86 executable probes at collection; skips
                # in any selected case still fail verify_pytest.
                staging_count = 70 if platform.machine() in ("x86_64", "amd64") else 68
                run_pytest(out, "linux-elf-staging", [ELF_STAGING_TEST], env,
                           counts=(staging_count,))
                # The whole owner file also contains unmarked Darwin native
                # execution. Select only the affected Linux dispatch contract.
                run_pytest(out, "linux-elf-owner", [ELF_OWNER_NODE], env)
                run_pytest(out, "linux-elf-x86-packed",
                           [ELF_X86_CLASSIFICATION_TEST, ELF_X86_APPLICATION_TEST, ELF_STAGED_CACHE_TEST],
                           env, counts=(26, 35, 6))
            native_gate(out, "pcc0", env)
            if sys.platform == "darwin":
                # The single-process strict closure peaks at ~8.6 GB on Linux;
                # the 7 GB macOS runner admits ~3.1 GB and stops it with
                # MEMORY_LIMIT. Record that instead of a failure it cannot avoid.
                receipt["strict-closure"] = {
                    "status": "NOT_RUN",
                    "reason": "macOS hosted runner memory is below the strict closure's peak RSS",
                }
            else:
                run_pytest(out, "strict-closure", [CLOSURE_TEST + "::test_worker_size_prior_modules_strict_target_emission"],
                           env, integration=True, timeout=strict_closure_timeout)
        else:
            if phase == "stage1":
                # Runtime preparation is a build prerequisite, not a validation
                # gate. Never wait for the independent preflight job/artifact.
                receipt["runtime"] = prepare_runtime(out, archive, env)
            else:
                stage = json.loads((out / "stage1.json").read_text())
                assert stage["status"] == "PASS" and stage["source"] == source
                assert runtime_identity(archive) == stage["runtime"]
                receipt["runtime"] = stage["runtime"]
            env.update(PCC_RUNTIME_ARCHIVE=str(archive), PCC_TEST_NO_NATIVE_PROVISIONING="1",
                       PCC_PY_FRONTEND_WORKER_TIMING="1")
            if phase == "stage1":
                # Bootstrap consumes this opt-in only for host Stage1 workers;
                # do not force the generic switch on later full-chain stages.
                env["PCC_BOOTSTRAP_STAGE1_WORKER_TRACEBACK"] = "1"
                admission_log = out / "stage1.admission.log"
                assert not admission_log.exists() and not admission_log.is_symlink()
                env["PCC_BOOTSTRAP_STAGE1_ADMISSION_LOG"] = str(admission_log)
                destination = ROOT / "build" / ("bootstrap" if sys.platform == "darwin" else "platform-qualification")
                assert not destination.exists()
                if sys.platform == "darwin":
                    env.update(PCC_HOST_INDEXED_PROCESS_SPLIT="1", PCC_BOOTSTRAP_STAGE_TIMEOUT=str(STAGE1_TIMEOUT_S),
                               PCC_BOOTSTRAP_AUTO_TREE_RSS_CEILING_BYTES="4294967296",
                               PCC_BOOTSTRAP_MIN_TREE_RSS_BYTES="2147483648",
                               PCC_BOOTSTRAP_HOST_MEMORY_RESERVE_BYTES="536870912",
                               PCC_BOOTSTRAP_PROFILE_DIR=str(out / "profile"), PCC_BOOTSTRAP_KEEP_PROCESS_SAMPLES="1")
                    if mac_prior_requested:
                        env[_MAC_PRIOR_EFFECTIVE] = mac_prior_requested
                        receipt["mac_stage1_prior_experiment"]["configured"] = True
                    command = [sys.executable, "scripts/bootstrap.py", "--backend", "self", "--stage", "1", "--out-dir", str(destination)]
                    binary = destination / "pcc1"
                else:
                    env["PCC_HOST_INDEXED_PROCESS_SPLIT"] = "0"
                    # One shared Stage1, then the single collector's chain
                    # only for explicit full-chain dispatches.
                    stage_limit = "3" if full_chain else "1"
                    command = [sys.executable, "scripts/bootstrap_platform.py", "--gc", "0", "--stage", stage_limit,
                               "--out-dir", str(destination), "--runtime-archive", str(archive),
                               "--timeout", str(PLATFORM_COMPILE_TIMEOUT_S),
                               "--stage1-timeout", str(STAGE1_TIMEOUT_S),
                               "--rss-limit", "17179869184", "--cpu-budget", "4"]
                    binary = destination / "shared" / ("pcc1.exe" if sys.platform == "win32" else "pcc1")
                # The original bootstrap owns its own lock and tree watchdog.
                # Do not hold an outer copy of that same lock around this call.
                started = time.monotonic()
                with (out / "stage1.log").open("wb") as log:
                    result = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
                entry_wall = time.monotonic() - started
                receipt.update(command=command, returncode=result.returncode, entry_wall_s=entry_wall)
                if mac_prior_requested:
                    try:
                        receipt["mac_stage1_prior_experiment"].update(_observe_mac_prior_guard(destination, mac_prior_requested))
                    except (OSError, ValueError, KeyError, TypeError):
                        # Keep the original failed build/audit status primary.
                        pass
                if result.returncode:
                    try:
                        if admission_log.is_file():
                            evidence = read_stage1_admission(admission_log, entry_wall)
                            receipt["admission_evidence"] = evidence["evidence"]
                            receipt["partial_metrics"] = evidence["metrics"]
                            receipt["partial_metrics"]["scope"] = "closed-attempt lower bounds divided by bootstrap entry wall; includes validation overhead"
                    except (AssertionError, KeyError, ValueError, OSError) as error:
                        receipt["metrics_error"] = str(error)
                    raise subprocess.CalledProcessError(result.returncode, command)
                receipt["compiler"] = {"path": str(binary), "sha256": sha(binary)}
                if sys.platform == "darwin":
                    result = json.loads((out / "profile/stage1.result.json").read_text())
                    wall = result["compile_wall_ms"] / 1000
                    originals = list(destination.glob("stage1.process.*/target.stderr"))
                    assert len(originals) == 1, "use one original stderr, not replayed console tails"
                    guard = json.loads((originals[0].parent / "result.json").read_text())
                    receipt["stage_guard"] = verify_posix_guard(guard, STAGE1_TIMEOUT_S)
                    assert result["returncode"] == result["publish_barrier_returncode"] == 0
                    if mac_prior_requested:
                        assert receipt["mac_stage1_prior_experiment"]["guard_selector_status"] == "observed", "Mac Stage1 prior request did not reach the original guard"
                else:
                    result = json.loads((destination / "shared/receipt.json").read_text())
                    wall = result["stages"][0]["seconds"]
                evidence = read_stage1_admission(admission_log, wall)
                receipt["admission_evidence"] = evidence["evidence"]
                receipt["metrics"] = evidence["metrics"]
                if mac_prior_requested == "adaptive":
                    receipt["mac_stage1_prior_experiment"].update(
                        observe_adaptive_admissions(admission_log.read_bytes().decode("utf-8")))
                    receipt["mac_stage1_prior_experiment"]["matches_691_guard_cap"] = (
                        receipt["stage_guard"]["max_tree_rss_bytes"] == 2826240000)
                    receipt["mac_stage1_prior_experiment"]["same_source_ab_qualified"] = False
                save(receipt_path, receipt)
                assert receipt["metrics"]["open_attempts"] == 0
                assert receipt["metrics"]["source_bytes_complete"] == receipt["metrics"]["source_bytes_total"]
                assert receipt["metrics"]["completed_modules"] == receipt["metrics"]["planned_modules"]
                if sys.platform == "darwin":
                    workers = receipt["metrics"]["average_workers"]
                    receipt["darwin_target"] = {
                        "wall_s": wall, "wall_s_max": DARWIN_TARGET_WALL_S,
                        "average_workers": workers, "average_workers_min": DARWIN_TARGET_AVERAGE_WORKERS,
                        "met": wall < DARWIN_TARGET_WALL_S and workers >= DARWIN_TARGET_AVERAGE_WORKERS,
                    }
            else:
                assert sha(stage["compiler"]["path"]) == stage["compiler"]["sha256"]
                env["PCC_CURRENT_PCC1"] = stage["compiler"]["path"]
                receipt["compiler"] = stage["compiler"]
                native_gate(out, "pcc1", env)
                assert sha(stage["compiler"]["path"]) == stage["compiler"]["sha256"], "pcc1 changed during use"
        assert source_identity() == source
        assert runtime_identity(archive) == receipt["runtime"]
        receipt["status"] = "PASS"
    except BaseException as error:
        receipt.update(status="FAIL", error=type(error).__name__ + ": " + str(error))
        raise
    finally:
        save(receipt_path, receipt)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--replay-indexed-priors"]:
        parser = argparse.ArgumentParser(description="Replay completed indexed host admission priors")
        parser.add_argument("admission_log", type=Path)
        parser.add_argument("--width", type=int, default=6)
        parser.add_argument("--adaptive-only", action="store_true",
                            help="screen adaptive FEv1/BEv4 only; old FEv2 failure is not waived")
        args = parser.parse_args(argv[1:])
        print(json.dumps(replay_indexed_priors(args.admission_log.read_bytes().decode("utf-8"), args.width,
                                              adaptive_only=args.adaptive_only),
                         indent=2, sort_keys=True))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--phase", choices=PHASES, required=True)
    parser.add_argument("--strict-closure-timeout", type=int, default=300,
                        help="strict closure watchdog seconds (local default: 300; CI sets its own budget)")
    parser.add_argument("--full-chain", action="store_true",
                        help="stage1 phase on Linux/Windows: run the single collector's Stage2/Stage3 "
                             "fixed point after Stage1 (default: Stage1 for the single collector)")
    args = parser.parse_args(argv)
    if args.strict_closure_timeout <= 0:
        parser.error("--strict-closure-timeout must be positive")
    run(args.out_dir, args.phase, strict_closure_timeout=args.strict_closure_timeout,
        full_chain=args.full_chain)


if __name__ == "__main__":
    main()
